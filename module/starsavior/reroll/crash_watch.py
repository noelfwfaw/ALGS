"""刷初始运行期间的进程探活与闪退恢复。"""

import threading
import time

import module.config.server as server
from module.base.timer import Timer
from module.logger import logger

# 游戏闪退检测（2026-11-09 真机）：16:58 客户端自己掉到桌面，之后所有段的
# 按钮表一个都认不到、一路空转到 17:01「重置失败」才退出，日志里连一条
# `App stop/start` 都没有 —— 工具是独立进程，没有调度器那套「卡死 → Restart」兜底。
#
# 两种退出都要认（2026-11-09 17:2x 现场 adb 实测）：
#   ① 进程消失 —— `pidof com.studiobside.starMain` 为空；
#   ② **退回桌面但进程还在** —— 前台是 `app.lawnchair/.LawnchairLauncher`，
#      `pidof` 仍能读到 30928。这次用户看到的正是 ②，只看 ① 会完全漏检。
# ❗桌面判据只认「默认 HOME 包名 / 名字里带 launcher」，不认「前台不是游戏」：
#   Google 登录、权限弹窗、输入法都会短时间把游戏压到后台，拿"不是游戏"判
#   会把正常流程误杀。命令输出经 grep 只回一行，比整套 `dumpsys window` 轻。
CRASH_FRONT_CMD = ('dumpsys activity activities | '
                   'grep -E "topResumedActivity|mResumedActivity"')
CRASH_POLL = 3
CRASH_CONFIRM = 2
CRASH_GRACE = 10           # 画面就绪后再给 10 秒，别把刚起来的客户端判死


class GameCrashed(Exception):
    """Internal signal: game is gone or back on the desktop, `run()` restarts it."""

    def __init__(self, message, gone=False):
        super().__init__(message)
        self.gone = gone   # True = 进程没了，False = 只是退回桌面


class CrashWatch:
    """在 UI 的 loop 上检测闪退。依赖 device、hot_update_state 和 in_hot_update。"""

    # 闪退检测开关。默认关：`--step` 单跑、冷启动画面还没画出来时不查；
    # 只有 `run()` 在 `wait_start_screen()` 之后才 arm。
    crash_watch = False
    crash_missing = 0
    crash_grace_until = 0.0
    _crash_epoch = 0
    _crash_lock = None
    _crash_probe_thread = None
    _crash_probe_result = None

    def _crash_state_lock(self):
        """Return a per-instance lock usable even when `__init__` was bypassed."""
        lock = self.__dict__.get('_crash_lock')
        if lock is None:
            lock = threading.Lock()
            self.__dict__['_crash_lock'] = lock
        return lock

    def disarm_crash_watch(self):
        """停用闪退检测并作废在途的后台探活结果。"""
        with self._crash_state_lock():
            self._crash_epoch += 1
            self._crash_probe_result = None
            self._crash_timer = None
            self.crash_missing = 0
            self.crash_watch = False

    def arm_crash_watch(self):
        """画面已就绪，开始查游戏进程；重启 / 重置之后要重新调一次。"""
        with self._crash_state_lock():
            self._crash_epoch += 1
            self._crash_probe_result = None
            self._crash_timer = None
            self.crash_missing = 0
            self.crash_grace_until = time.time() + CRASH_GRACE
            self.crash_watch = True

    def loop(self, skip_first=True, timeout=None):
        """
        给所有状态循环挂一层闪退检测，其它行为与 `ModuleBase.loop()` 一致。

        这个工具的每一段（guide / journey / settle / claim / gacha / verify /
        reset / wait_start_screen）都走 `self.loop()`，所以挂在这里一处就能覆盖
        全部长循环，不必逐段插检测。`check_game_crash()` 把 `adb_shell` 放进
        后台线程按秒节流，主循环零阻塞；即便 adb 临时卡顿也不拖慢点击和截图。

        Raises:
            GameCrashed: 连续多次查不到游戏进程，交给 `run()` 重启并重走本轮。
        """
        for image in super().loop(skip_first=skip_first, timeout=timeout):
            self.check_game_crash()
            yield image

    def wait_seconds(self, seconds):
        """等待指定秒数，同时保持闪退检测与卡死计数清理。"""
        for _ in self.loop(timeout=seconds):
            self.device.stuck_record_clear()

    def _probe_crash_state(self):
        """单次 `adb_shell` 查询进程和前台界面，供后台探活线程调用。"""
        package = server.to_package('starsavior')
        cmd = (
            f'pids=$(pidof {package}); echo "__PID__:$pids"; '
            f'if [ -n "$pids" ]; then {CRASH_FRONT_CMD}; fi'
        )
        out = self.device.adb_shell(cmd)
        pid_value = ''
        front_lines = []
        found_marker = False
        for line in out.splitlines():
            if not found_marker and line.startswith('__PID__:'):
                pid_value = line[len('__PID__:'):].strip()
                found_marker = True
            else:
                front_lines.append(line)
        if not found_marker:
            raise ValueError('Unexpected crash probe output: %r' % out)
        if not pid_value:
            return 'gone', None
        if self._front_is_desktop('\n'.join(front_lines)):
            return 'desktop', None
        return 'ok', None

    def _run_crash_probe(self, epoch, lock):
        try:
            status, info = self._probe_crash_state()
        except Exception as exc:
            status, info = 'error', exc
        with lock:
            if epoch == self._crash_epoch:
                self._crash_probe_result = (epoch, status, info)
            if self._crash_probe_thread is threading.current_thread():
                self._crash_probe_thread = None

    def _handle_crash_probe(self, status, info):
        if status == 'error':
            logger.warning('闪退检测：adb 查进程失败（%s），跳过本轮' % info)
            self.crash_missing = 0
            return
        if status == 'ok':
            self.crash_missing = 0
            return
        # 热更新 / 编译着色器期间会有一两帧退到桌面（客户端在重建 Activity），
        # 这不是闪退；而且这时重启又要等好几分钟。直接不计数。
        if self.hot_update_state():
            self.crash_missing = 0
            return

        gone = status == 'gone'
        self.crash_missing += 1
        reason = '进程消失' if gone else '退回桌面'
        logger.warning('闪退检测：%s（%d/%d）'
                       % (reason, self.crash_missing, CRASH_CONFIRM))
        if self.crash_missing >= CRASH_CONFIRM:
            self.crash_missing = 0
            raise GameCrashed('%s，连续 %d 次' % (reason, CRASH_CONFIRM),
                              gone=gone)

    def check_game_crash(self):
        """后台异步查闪退，连续多次确认「进程没了 / 退回桌面」才抛 `GameCrashed`。

        `adb_shell` 在后台线程里执行，不阻塞主循环截图与点击；adb 自己掉线时跳过本轮。
        """
        if not self.crash_watch or time.time() < self.crash_grace_until:
            return
        lock = self._crash_state_lock()
        with lock:
            result = self._crash_probe_result
            self._crash_probe_result = None
            epoch = self._crash_epoch
            thread = self._crash_probe_thread
        if result is not None and result[0] == epoch:
            self._handle_crash_probe(result[1], result[2])
            if self._crash_timer is not None:
                self._crash_timer.reset()

        timer = getattr(self, '_crash_timer', None)
        if timer is None:
            self._crash_timer = Timer(CRASH_POLL).start()
            return
        if not timer.reached():
            return
        if thread is not None and thread.is_alive():
            return

        timer.reset()
        worker = threading.Thread(
            target=self._run_crash_probe,
            args=(epoch, lock),
            daemon=True,
        )
        with lock:
            self._crash_probe_thread = worker
        worker.start()

    def desktop_package(self):
        """默认桌面的包名，查一次就缓存（`cmd package resolve-activity`）。"""
        cached = getattr(self, '_desktop_package', None)
        if cached is not None:
            return cached
        cached = ''
        try:
            out = self.device.adb_shell([
                'cmd', 'package', 'resolve-activity', '--brief',
                '-a', 'android.intent.action.MAIN',
                '-c', 'android.intent.category.HOME',
            ])
            for line in out.splitlines():
                if '/' in line:
                    cached = line.split('/')[0].strip()
        except Exception as e:
            logger.warning('闪退检测：查不到桌面包名（%s），只靠进程判据' % e)
        else:
            self._desktop_package = cached
        return cached

    def _front_is_desktop(self, front):
        """Parse `dumpsys activity activities` lines for launcher foreground."""
        # `dumpsys activity activities` 可能给多行（每个 task 一条），
        # 只拿当前 resumed 那一行，别把历史记录里的桌面读成前台。
        line = ''
        for row in front.splitlines():
            if 'topResumedActivity' in row:
                line = row
                break
            if 'mResumedActivity' in row and not line:
                line = row
        if not line:
            return False
        home = self.desktop_package()
        if home and home in line:
            return True
        return 'launcher' in line.lower() or 'lawnchair' in line.lower()

    def game_on_desktop(self):
        """前台是不是桌面。只认「默认 HOME / 名字带 launcher」，不认普通系统弹窗。"""
        try:
            front = self.device.adb_shell(CRASH_FRONT_CMD)
        except Exception as e:
            logger.warning('闪退检测：查前台失败（%s），跳过本轮' % e)
            return False
        return self._front_is_desktop(front)

    def restart_game(self, gone=False, force=False):
        """闪退后把游戏拉回来；等画面交给下一轮的 `wait_start_screen()`。

        Args:
            gone (bool): 进程已经没了（此时 stop 无害）。
            force (bool): 连续重启仍拉不回来，这次强杀冷启动。

        ❗进程还在、只是退回桌面时**先不 force-stop**：`app_start()` 会把已有
          Activity 带回前台，不打断游戏内存里的进度；真拉不回来再强杀。
        ❗不调 `ui_goto_main()` / 任何 UI 的 boot 流程：星之救援者还没量出
          `page_main`（`starsavior_ui.py` 里是留空的），调用会直接
          `GamePageUnknownError`。`device.app_start()` 会作废旧帧并清看门狗。
        """
        logger.hr('游戏闪退，重启', level=1)
        self.disarm_crash_watch()
        try:
            package = server.to_package('starsavior')
            # `dev_tools/run_tool.py --step` 不走 `switch_game()`，
            # `device.package` 还停在 alas.json 里那个游戏上，不修会启动错包。
            if self.device.package != package:
                logger.info('重启：device.package %s -> %s'
                            % (self.device.package, package))
                self.device.package = package
            if gone:
                self.device.app_stop()
            elif force:
                # ❗热更新 / 编译着色器期间强杀会把下载掐断，之后客户端会报
                #   「下载失败 / 加载游戏数据过程中发生问题」，得做完整性检查
                #   （2026-11-13 凌晨就这么搞坏过一次）。这段时间只拉回前台。
                if self.in_hot_update():
                    logger.warning('重启：热更新还没做完，这次不强杀，只把游戏拉回前台')
                else:
                    self.device.app_stop()
            else:
                logger.info('重启：进程还在，先只把游戏拉回前台')
            self.device.app_start()
        finally:
            self._crash_timer = None
