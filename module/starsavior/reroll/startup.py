"""星之救援者启动、登录与热更新画面处理。"""

import time

from module.base.button import Button
from module.logger import logger
from module.starsavior.assets import (
    E_1_1, E_2_1, E_2_3, E_3_1, E_4_2, E_5_1, E_60_2, E_69_1, E_119_1,
    E_135_1, E_139_1, E_171_1, E_176_2, E_180_1, E_193_1, E_202_1, E_202_2,
    E_206_1, E_206_2, E_207_1, E_211_1, E_212_1, E_213_1, E_214_1, E_215_1,
    E_216_1, E_217_1, E_218_1, E_219_1, E_220_1,
)
from module.starsavior.reroll.guide_chain import CHAIN_OFFSET

# Google 账号选择弹窗整块（原图坐标）。列表是从上往下展开的，等它停住再点。
ACCOUNT_DIALOG = (296, 154, 984, 593)

# 账号已在线时点完「Touch to Start」会**直接进开场动画 / 剧情**，不弹 Google 登录页。
# 这四张是 `press()` 里量过的「右上 SKIP 横栏」三套版式（真机 2026-11-06 23:45）：
# 剧情页 0.95 命中，标题页 / 主界面全 0.000，正好当「已经进游戏」的正面判据。
# ❗不收 E_115_1（纯黑过场兜底）：加载黑屏也是黑的，会撞硬约束 163 的假阳性。
STORY_SKIP = (
    E_5_1, E_69_1, E_202_1, E_202_2,
)

# 热更新（客户端热更）。2026-11-13 15:32 真机：游戏在引导中途退回标题，重登后
# 弹出「是否要下载 81.40MB 容量的文件？」，下载完成后又走「正在编译着色器 92.95%」，
# 前后约 3 分钟。这段时间画面既不是标题也不是任何已知状态，旧代码等 180 秒判成
# 闪退，第二次重启带 `App stop` 把下载掐断 —— 2026-11-13 凌晨就是这样把客户端
# 搞成「下载失败 / 完整性检查」的。所以：
#   * 认到这三屏就当「还在启动」，不判闪退、不推进任何状态机；
#   * 等待期限自动往后延，最长 HOT_UPDATE_MAX_WAIT；
#   * 认到过热更新之后 HOT_UPDATE_TTL 秒内，重启一律不强杀。
HOT_UPDATE_TAP = (735, 490)      # 下载确认框蓝「OK」中心（真机点过，能起下载）
HOT_UPDATE_EXTEND = 120          # 每认到一次热更新，等待期限再给这么久
HOT_UPDATE_MAX_WAIT = 900        # 等画面总时长上限（81.40MB 实测约 3 分钟）
HOT_UPDATE_TTL = 900             # 认到过热更新后，这段时间内不许 App stop
HOT_UPDATE_CLICK_GAP = 5         # 两次点「OK」的最小间隔，别连点

# 「NOA指南」帮助弹窗是多页的（实测 5 页，点 X 有时只是翻页/被动画吃掉），
# 要连点到标题消失为止，所以给足次数。
NOA_GUIDE_TRIES = 6


class StarsaviorStartup:
    """复用游戏 UI 的截图、出现判据、点击和等待方法。

    通过 at_journey、in_battle、in_game_screen 和 wait_enter_game 确认登录后落点。
    """

    # 热更新保护：认到过热更新就记一个截止时间，这段时间内不判闪退、不强杀。
    hot_update_until = 0.0

    # 冷启动/换号之后可能先看到的画面：标题页、登录弹窗、账号列表、
    # 主界面四格、开场引导第一屏。看到任意一个就说明游戏画出来了。
    START_SCREENS = (E_1_1, E_3_1, E_2_1, E_171_1, E_4_2, E_60_2)

    def dismiss_game_error(self):
        """点掉启动时偶发的「发生错误 (6 NEC_FAIL_RECONNECT_PRESENCE_NOT_FOUND)」弹窗。

        ❗真机 2026-11-07 14:5x：工具页点 Start 有概率弹一次（冷启动那一会儿
        连不上服务器），弹窗把标题页 / 「Sign in with Google」整块盖住，
        `wait_start_screen` 判不出就绪、`login()` 也点不到按钮。
        **点掉「确认」之后就能正常登录**（用户：「这个点掉后一般就能正常登录
        账号了」）。点完等它真的消失再返回，免得下一帧又读到自己。

        Returns:
            bool: 这一帧看到并点掉了，返回 True。
        """
        if self.appear(E_206_1, offset=(10, 10)):
            logger.info('登录：点掉「发生错误」（NEC_FAIL_RECONNECT_PRESENCE_NOT_FOUND）')
            self.click_button(E_206_2, '确认（开始游戏异常）')
            self.wait_until_disappear(E_206_1, offset=(10, 10), timeout=3)
            return True
        return False

    def dismiss_notice(self):
        """点掉「通知」弹窗：重置完回标题页时必弹一次「与服务器联机中断。」。

        ❗真机 2026-11-09 04:5x 抓的帧：一个白底弹窗，左上角「通知」标题，
        正文「与服务器联机中断。」，下面一颗蓝「确认」。点掉就能继续，
        不点的话它整块盖住「Touch to Start」，`wait_start_screen` 判不出
        就绪、`login()` 也点不到按钮。

        ❗判据是**两条正面条件**：`E_207_1`（那行「通知」标题，走**颜色**快筛）
        + `E_206_2`（那颗蓝「确认」，和「发生错误」弹窗是同一颗，模板实测 1.000）。
        只有标题没有蓝确认的（公告类通知）不点，交给上层继续等 ——
        宁可少点一次，也不要在认错的弹窗上瞎按。

        ❗`E_207_1` **不能用 `offset=(10, 10)`**（那是模板匹配）：它是白底黑字，
          模板块里大片纯色，`TM_CCOEFF_NORMED` 在标题页的蓝白天空上会算出
          1.0 的假阳性（2026-11-09 实测：n2 标题页 match=True，但直接算相似度
          只有 0.044）。用 `offset=0` 走颜色快筛：弹窗上该区域 (206,206,205)，
          标题页是 (175,192,243)，差 38 稳稳分开。
        """
        if self.appear(E_207_1, offset=0, threshold=10):
            if self.appear(E_206_2, offset=(10, 10)):
                logger.info('登录：点掉「通知」弹窗（与服务器联机中断）')
                self.click_button(E_206_2, '确认（通知）')
                self.wait_until_disappear(E_206_2, offset=(10, 10), timeout=5)
                return True
            if self.appear(E_119_1, offset=CHAIN_OFFSET):
                return False
            logger.info('登录：看到「通知」弹窗但没有「确认」按钮，先不动')
        return False

    def dismiss_noa_guide(self):
        """点掉「NOA指南」帮助弹窗（救援者详情页 / 突破极限附近会蹦出来）。

        ❗真机 2026-11-14 19:18：`verify()` 点「突破极限」时弹出这个帮助层，
        整屏被盖住，`list_rows()` 全是空的、`select_row()` 每行都「选不中」，
        最后 `GameStuckError: Wait too long`，整轮验号作废。
        判据用标题 `E_215_1`（实测 1.000，其它 425 张截图最高 0.545），
        命中后点右上角固定的 X (947,116)，X 本身不做判据（别的弹窗也有）。

        ❗**要点不止一次**：这层指南是多页的（首屏「升级」，第二屏「共鸣概要」…），
        实测点一次 X 只是翻页 / 被动画吃掉，要连点到标题消失为止。
        2026-11-14 19:18 就是只点掉了一次，后面整段验号全废。

        Returns:
            bool: True = 点掉过（至少一次有效点击），False = 本来就没有。
        """
        closed = False
        for _ in range(NOA_GUIDE_TRIES):
            if self.appear(E_215_1, offset=(10, 10)):
                logger.info('点掉「NOA指南」帮助弹窗')
                self.device.click(Button(  # alas-lint: allow - 上一行 E_215_1 正面判过这个弹窗，X 没有独立的消退信号
                    area=(935, 102, 962, 130), color=(0, 0, 0),
                    button=(935, 102, 962, 130), name='关闭 NOA 指南'))
                self.wait_until_disappear(E_215_1, offset=(10, 10), timeout=2, settle=1)
                closed = True
            else:
                break
        return closed

    def in_hot_update(self):
        """最近一次认到热更新，说明客户端还在热更/编译着色器。"""
        return time.time() < self.hot_update_until

    def hot_update_state(self):
        """当前是不是热更新画面：`'dialog'` / `'progress'` / `''`。

        - `'dialog'`：下载确认框（`E_212_1` = 左上角「下载」标题）。正文里的
          容量数字每次都不一样，所以只认标题。
        - `'progress'`：右下角「正在下载数据…」或「正在编译着色器」。右边跟着的
          百分比 / 省略号 / 转圈会变，模板只切了文字本身。

        ❗阈值 0.90：225 张历史截图实测，`E_212_1` 真机 1.000 / 其它最高 0.413，
          `E_213_1` 1.000 / 0.601，`E_214_1` 1.000 / 0.642。
        ❗认到就把 `hot_update_until` 推后：这段时间内不判闪退、不强杀。
        """
        if self.appear(E_212_1, offset=30):
            self.hot_update_until = time.time() + HOT_UPDATE_TTL
            return 'dialog'
        if (self.appear(E_213_1, offset=10, similarity=0.90)
                or self.appear(E_214_1, offset=10, similarity=0.90)):
            self.hot_update_until = time.time() + HOT_UPDATE_TTL
            return 'progress'
        return ''

    def hot_update_watch(self):
        """热更新画面出现时点掉下载确认框，返回 True。

        只点蓝「OK」，不点 Cancel：热更是必须下的，Cancel 只会让下一轮再弹一次。
        点完**不**等它消失 —— 下载要几分钟，画面会停在「正在下载数据…」。
        """
        state = self.hot_update_state()
        if not state:
            return False
        now = time.time()
        if state == 'dialog' and now - getattr(self, '_hot_update_click', 0) > HOT_UPDATE_CLICK_GAP:
            self._hot_update_click = now
            x, y = HOT_UPDATE_TAP
            logger.info('热更新：点「OK」开始下载（%d,%d）' % (x, y))
            # 判据在上面的 hot_update_state()（E_212_1 命中才走到这里），
            # 点完不等消失：下载中画面会变成「正在下载数据…」，由下一帧继续判。
            self.device.click(Button(  # alas-lint: allow - 上一行 hot_update_state() 用 E_212_1 正面判过下载确认框，点完进入下载进度态没有可等的消失信号
                area=(x - 2, y - 2, x + 2, y + 2),
                color=(0, 0, 0),
                button=(x - 40, y - 20, x + 40, y + 20),
                name='热更新下载确认',
            ))
        else:
            if now - getattr(self, '_hot_update_log', 0) > 15:
                self._hot_update_log = now
                logger.info('热更新：正在下载 / 编译着色器，继续等')
        return True

    def mid_run_screen(self):
        """已经在游戏里（中途落点）的轻量判据，给 `run()` 决定要不要等启动画面。

        ❗真机 2026-11-16 15:49：断线重进后停在 RANK 版「旅程结束」页，
        `wait_start_screen()` 只认标题页 / 登录弹窗 / 大厅 / 旅程 / 战斗 / 剧情，
        这一屏什么都不认，白等 180 秒后被当成「等不到游戏画面」→ `GameCrashed`，
        接着 `App stop` 把游戏杀掉重启，白白多花一分钟还打断热更新。
        落点表（`resume_stage()`）本来就会处理这些画面，所以这里只要认出
        「不是标题/加载画面」就跳过等待，交给落点表。
        """
        self.device.screenshot()
        if self.in_game_screen():
            return True
        for button in (E_135_1, E_139_1, E_217_1, E_218_1, E_219_1,
                       E_216_1, E_211_1, E_176_2, E_180_1, E_193_1,
                       E_220_1):
            if self.appear(button, offset=CHAIN_OFFSET):
                return True
        return False

    def wait_start_screen(self, timeout=180, settle=3):
        """等游戏真的画出画面再开工。

        ❗必须在 `login()` **之前**。`login()` 第 0 步的判据是「标题页和登录弹窗
        **都看不见** → 当作已登录」，这个判据在**加载画面**上永远成立，于是它
        立刻返回，`guide()` 再空转 40 秒，后面整条链都在加载画面上瞎点。

        真机 2026-11-07 12:43 撞过一次（工具页 `app_keptlive=false`，
        `switch_game()` 的 `app_start()` 先杀再启，冷启动到标题页要 60~90 秒）：
        昵称没输、引导一个都没点到、抽卡进不去观测、验号只读到 1 行。

        ❗要**连续 `settle` 帧**都看到才算就绪：`app_start()` 是"先杀再启"，
        刚启动那一两帧还是**上一个进程留下的标题页**，只判一帧就会在它被杀掉
        之后立刻"就绪"，紧接着 `login()` 在启动动画上误判成已登录
        （真机 12:52:32 实测：等了 0.0s 就"就绪"，下一行就是"不在标题页"）。

        ❗热更新（客户端热更）要走几分钟，`timeout` 会被自动延长，见
          `hot_update_watch()`。这段期间**不返回 False**，否则 `run()` 会把它
          当闪退，`restart_game(gone=True)` 的 `App stop` 会把下载掐断。
        """
        logger.hr('等游戏画面', level=2)
        # ❗`skip_first=False`：工具是 `AlGS.run(command, skip_first_screenshot=True)`
        #   进来的，进程刚起、一张截图都还没拍，`device.image` 是 None。
        #   默认的 `loop()` 会跳过首帧截图，第一下 `appear()` 就
        #   `AttributeError: 'NoneType' object has no attribute 'shape'`
        #   （真机 2026-11-07 13:52，工具页第一次点启动就撞上）。
        start = time.time()
        deadline = start + timeout
        hits = 0
        while True:
            remain = deadline - time.time()
            if remain <= 0:
                # 热更新还没做完：继续等，别让 run() 判成闪退去强杀。
                if self.in_hot_update() and time.time() - start < HOT_UPDATE_MAX_WAIT:
                    deadline = time.time() + HOT_UPDATE_EXTEND
                    logger.info('等游戏画面：热更新还没做完（已等 %.0fs），继续等'
                                % (time.time() - start))
                    continue
                break
            for _ in self.loop(skip_first=False, timeout=remain):
                # 游戏自己在加载，别让看门狗把正常等待判成卡死。
                self.device.stuck_record_clear()
                # 启动阶段偶发的「发生错误」弹窗：点掉再判，别让它把画面判成「没就绪」
                if self.dismiss_game_error():
                    hits = 0
                    continue
                # 重置完回标题页必弹一次「通知 / 与服务器联机中断。」，同样会盖住标题页
                if self.dismiss_notice():
                    hits = 0
                    continue
                # 热更新三屏（下载确认框 / 正在下载 / 编译着色器）：
                # 既不是就绪，也不算卡死，只是要等；顺手把等待期限往后推。
                if self.hot_update_watch():
                    hits = 0
                    deadline = max(deadline, time.time() + HOT_UPDATE_EXTEND)
                    break
                found = False
                for button in self.START_SCREENS:
                    if self.appear(button, offset=CHAIN_OFFSET):
                        found = True
                        break
                # 冷启动也可能不经标题页、直接恢复到教学战 / 旅程 / 剧情页
                # （2026-11-13 逐页强杀实测），只等 START_SCREENS 会白等 180 秒。
                if not found and (self.in_battle() or self.at_journey()
                                  or self.appear(E_119_1, offset=CHAIN_OFFSET)
                                  or any(self.appear(b, offset=CHAIN_OFFSET)
                                         for b in STORY_SKIP)):
                    found = True
                hits = hits + 1 if found else 0
                if hits >= settle:
                    logger.info('游戏已就绪（等了 %.1fs，连续 %d 帧）'
                                % (time.time() - start, hits))
                    return True
        logger.warning('等了 %d 秒还没看到启动画面，直接往下走' % timeout)
        return False

    def login(self):
        """
        标题页 -> Sign in with Google -> 选已有账号。

        ❗这里**故意不用 `press()`**，一步一步走、每步等页面真的画完。
        原因是登录这几个页面全是"弹窗盖在背景上"，`appear()` 在背景上照样成立，
        每帧重扫就会反复点同一个位置，等于反复点"取消"：

            - 「Touch to Start」在登录弹窗背后一直可见 → 反复点它 →「已取消登入。」；
            - 账号列表刚滑出来就点账号行 → 点在还没铺开的地方 → 同样取消登入。

        用户 2026-11-06 19:34：「好像是点太快账号了，就取消了，调下速度看看」。
        所以每一步都 `settle=3`（连续三帧都看到才算到位，约 0.9 秒）。
        """
        self.device.screenshot()
        # 启动时那个「发生错误」弹窗会盖住整个登录页，先点掉再往下判
        self.dismiss_game_error()
        # 重置完回标题页那个「与服务器联机中断。」同理
        self.dismiss_notice()

        # 0. 已经在游戏里（引导 / 剧情 / 主界面）：标题页的「Touch to Start」根本不可见，
        #    这时再点它就是瞎点。直接认作已登录 —— `run()` 里下一段 `guide()` 会接住。
        #
        # ❗但**登录弹窗必须先认出来**：重置完回到标题页之后，游戏 0.5 秒内
        #   就会自动弹出「请选择登入方式」（Sign in with Google / Apple），
        #   它把「Touch to Start」整块盖住（实测 E_1_1 从 1.000 掉到 0.473，
        #   而 E_3_1 正好 1.000）。只判 E_1_1 就会误判成"已登录"，紧接着
        #   `guide()` 在弹窗上瞎点、整轮卡在选账号页 —— 真机 2026-11-07
        #   05:05:07 就是这样：「登录：不在标题页，当作已登录」→ 卡登录。
        on_login = (self.appear(E_3_1, offset=CHAIN_OFFSET)
                    or self.appear(E_2_1, offset=CHAIN_OFFSET))
        # ❗标题页可能只认得出 E_4_2、认不出 E_1_1（2026-11-12 17:02 被踢回
        #   标题时表里点的就是 E_4_2）。只判 E_1_1 会把标题页误判成「已登录」，
        #   紧接着 guide() 又把 E_4_2 当引导页点回登录循环。
        on_title = (self.appear(E_1_1, offset=CHAIN_OFFSET)
                    or self.appear(E_4_2, offset=CHAIN_OFFSET))
        if not on_login and not on_title:
            # ❗读条/转场会短暂把标题盖掉：不能只看“标题不见了”就判已登录
            #   （真机 2026-11-12 17:42：Touch to Start 消失 0.2 秒后又被读条
            #   盖住，1 秒后标题回来）。先等几秒，看到游戏内正面判据才算；
            #   标题/登录页回来就继续走登录。
            for _ in self.loop(timeout=3):
                if self.in_game_screen():
                    logger.info('登录：已在游戏内（正面判据）')
                    return True
                if (self.appear(E_3_1, offset=CHAIN_OFFSET)
                        or self.appear(E_2_1, offset=CHAIN_OFFSET)
                        or self.appear(E_1_1, offset=CHAIN_OFFSET)
                        or self.appear(E_4_2, offset=CHAIN_OFFSET)):
                    break
            else:
                logger.info('登录：不在标题页，当作已登录')
                return True

        # 1. 标题页 → 登录方式页。已经在登录/选账号页就别点「Touch to Start」，
        #    它在弹窗背后一直可见，点了等于取消（真机 19:32 / 19:33 各撞一次）。
        already = (self.appear(E_3_1, offset=CHAIN_OFFSET)
                   or self.appear(E_2_1, offset=CHAIN_OFFSET))
        if not already:  # alas-lint: allow - "已经过了标题页"才是要不要点的答案，且这一步不点任何东西
            # 两个模板是同一个位置的两个取样：重置后是 E_1_1，被踢回标题
            # 的现场是 E_4_2（2026-11-12 17:02）。哪个在就点哪个。
            if self.appear(E_4_2, offset=CHAIN_OFFSET):
                self.click_once(E_4_2, 'Touch to Start', offset=CHAIN_OFFSET, interval=3)
            else:
                self.click_once(E_1_1, 'Touch to Start', offset=CHAIN_OFFSET, interval=3)

        # 2. 还没到选账号页就先点 Google
        #
        # ❗账号仍在线时（闪退重进 / 没重置），点完「Touch to Start」会**直接进游戏**，
        #   根本不会弹 Google 登录页。只等 `E_3_1` 会白等 20 秒再 `return False`，
        #   `run()` 又在游戏内空转整条引导链 —— 真机 2026-11-10 07:31:14
        #   「登录：没等到 Sign in with Google」→ 开场引导/昵称/引导三段连着
        #   「一个页面都没点到」。
        #   所以这里等的其实是「登录弹窗出现」**或**「已经进游戏」，两条都是正面判据，
        #   并且都要连续 3 帧，别被转场帧骗过去。
        #   ❗❗「已经进游戏」不能只认主界面四格：账号在线时进的是**开场动画 / 剧情页**
        #   （右上 LOG / AUTO / SKIP 横栏），四格要等结算走完才出现。v1.42.1 只判
        #   `in_game()`，真机 2026-11-10 17:25 就这样把已登录的号判成
        #   「没等到 Sign in with Google」并整轮 `TaskFailed`。改用 `in_game_screen()`。
        #   ❗闪退重进还可能直接落到**旅程 HUD**（没有四格 / SKIP，只有顶部倍速），
        #   2026-11-12 20:53 因此白等 20 秒；`in_game_screen()` 现在也认旅程。
        if not self.appear(E_2_1, offset=CHAIN_OFFSET):  # alas-lint: allow - same as above, this branch only decides whether to click Google
            login_hits = 0
            in_game_hits = 0
            title_hits = 0
            retouched = False
            # ❗冷启动 + 热更新之后，这一段的等待远不止 20 秒：2026-11-16 03:19 点了
            #   Touch 之后游戏还在下载/编译着色器，20 秒里既没有 Google 弹窗也没有
            #   任何游戏内正面判据，于是 `登录：没等到「Sign in with Google」` 整轮
            #   停掉（其实再等十几秒就进去了）。所以总等待放到 90 秒，热更新每帧
            #   再续 90 秒（上限 300 秒），并且标题页重新出现时补点一次 Touch。
            deadline = time.time() + 90
            started = time.time()
            for _ in self.loop(timeout=300):
                # ❗黑屏加载期间画面一秒都不变，`device.screenshot()` 的卡死检测
                #   60 秒就会抛 `GameStuckError: Wait too long`（真机 2026-11-16
                #   06:59 点完 Touch 后一直黑屏，07:00:08 就是这样把整轮打断的）。
                #   这一段本来就有自己的 deadline，按帧清掉卡死计数，用 deadline 判超时。
                self.device.stuck_record_clear()
                if time.time() > deadline:
                    logger.warning('登录：等 %.0f 秒还没等到登录页或游戏内画面'
                                   % (time.time() - started))
                    return False
                # ❗点完 Touch 后服务器偶发「错误通知 (6 NEC_FAIL_RECONNECT_PRESENCE_NOT_FOUND)」，
                #   弹窗盖住 Google 登录页。2026-11-13 12:32 就是这里白等 20 秒后
                #   报「没等到 Sign in with Google」；启动入口的 dismiss 已经点过，
                #   但这一颗是在点 Touch 之后才弹的，循环里必须再判一次。
                if self.dismiss_game_error() or self.dismiss_notice():
                    login_hits = 0
                    in_game_hits = 0
                    continue
                # 热更新（下载数据 / 编译着色器）期间画面里没有登录也没有游戏内判据，
                # 不能当成登录失败，按帧续期继续等（2026-11-16 03:19 就是等在这里）
                if self.hot_update_watch():
                    deadline = max(deadline, time.time() + 90)
                    continue
                # 第一下 Touch 可能被读条吃掉（点了没反应、标题页还在）：隔 8 秒补点一次。
                # 不每帧重试 —— 登录弹窗背后 Touch 一直可见，连点等于反复取消登入。
                if (self.appear(E_4_2, offset=CHAIN_OFFSET)
                        or self.appear(E_1_1, offset=CHAIN_OFFSET)):
                    title_hits += 1
                    if title_hits >= 3 and not retouched and time.time() - started > 8:
                        retouched = True
                        logger.info('登录：还停在标题页，补点一次 Touch to Start')
                        if self.appear(E_4_2, offset=CHAIN_OFFSET):
                            self.click_once(E_4_2, 'Touch to Start（补点）',
                                            offset=CHAIN_OFFSET, interval=3)
                        else:
                            self.click_once(E_1_1, 'Touch to Start（补点）',
                                            offset=CHAIN_OFFSET, interval=3)
                else:
                    title_hits = 0
                login_hits = login_hits + 1 if self.appear(E_3_1, offset=CHAIN_OFFSET) else 0
                in_game_hits = in_game_hits + 1 if self.in_game_screen() else 0
                if login_hits >= 3:
                    self.click_button(E_3_1, 'Sign in with Google')
                    break
                if in_game_hits >= 3:
                    logger.info('登录：账号已在线，没有 Google 登录页，直接进游戏')
                    return True
            else:
                logger.warning('登录：没等到「Sign in with Google」')
                return False

        # 3. 等账号列表滑出来、**停住**，再点账号行。
        #    列表是从上往下展开的动画，`settle=3`（0.6 秒）不够 —— 真机 19:35
        #    在动画中间点了一次，落在还没铺开的地方，弹窗原地不动。
        for _ in range(3):
            # 点完账号可能已经进游戏：账号列表不会再出现，别把它判成登录失败
            # （真机 2026-11-10 17:10:52「登录：没等到账号列表」就是这么来的）。
            if self.in_game_screen():
                logger.info('登录：已经进游戏，账号列表不用再等')
                return True
            if not self.wait_until_appear(E_2_1, offset=CHAIN_OFFSET, timeout=15, settle=4):
                # 账号已经点过、列表也关掉了：可能正在登录（服务器握手慢的那几秒）。
                # 先正面等一次进游戏，别因为列表没「重新出现」就判登录失败
                # （2026-11-16 17:20 就是这么误报的）。
                if self.wait_enter_game(timeout=45):
                    logger.info('登录：账号列表已经关掉，确认已进入游戏')
                    return True
                # 等账号列表期间也可能弹「发生错误 / 通知」；先点掉再给一次机会
                if self.dismiss_game_error() or self.dismiss_notice():
                    if not self.wait_until_appear(E_2_1, offset=CHAIN_OFFSET,
                                                  timeout=15, settle=4):
                        if self.in_game_screen():
                            logger.info('登录：账号列表没再出现，但已经进游戏')
                            return True
                        logger.warning('登录：没等到账号列表')
                        return False
                elif self.in_game_screen():
                    logger.info('登录：账号列表没再出现，但已经进游戏')
                    return True
                else:
                    logger.warning('登录：没等到账号列表')
                    return False
            self.wait_until_still(ACCOUNT_DIALOG, timeout=3, threshold=3.0)
            self.click_button(E_2_3, '选账号')
            # 弹窗关掉才算真的点中了；没关就再点一次。
            # ❗窗口不能太小：2026-11-16 17:20 实测点完账号 6 秒列表还挂着
            #   （服务器登录握手慢），6 秒判超时 → 下一轮又等列表重现 →
            #   列表刚好在这两个窗口之间关掉，于是误报「没等到账号列表」整轮停掉。
            if self.wait_until_disappear(E_2_1, offset=CHAIN_OFFSET, timeout=20, settle=2):
                # ❗选完账号≠已经进游戏：重置号/被踢回标题的号选完账号会
                #   先落回标题页，再点一次 Touch to Start 才进开场。
                #   2026-11-13 10:25 这里直接 `return True`，guide 在标题页
                #   点了一次 Touch to Start 没进去，居然继续按空表跑完，
                #   最后把半截教学当成旅程。必须等到 `in_game_screen()`。
                #
                # ❗但也不能选完账号 1 秒就判失败：2026-11-13 10:47 实测
                #   03.8s 标题页出现，04.8s 就点 Touch，点击被服务器登录流程
                #   吞掉，`wait_enter_game` 只等 1 秒就判没进游戏。
                #   2026-11-13 11:22 又踩了另一种：选完账号 5 秒时屏幕是
                #   黑的（加载中），既不是标题也不是游戏内，5 秒宽限一到就
                #   判失败。所以这里统一等 30 秒：黑屏/标题都继续等，只有
                #   标题出现超过 6 秒且距上次点击超过 6 秒才补点一次。
                start = time.time()
                last_touch = 0.0
                seen_title = False
                for _ in self.loop(timeout=30):
                    if self.dismiss_game_error() or self.dismiss_notice():
                        continue
                    if self.in_game_screen():
                        logger.info('登录：选完账号已进入游戏')
                        return True
                    if (self.appear(E_3_1, offset=CHAIN_OFFSET)
                            or self.appear(E_2_1, offset=CHAIN_OFFSET)):
                        logger.warning('登录：选完账号又回到登录弹窗')
                        return False
                    if (self.appear(E_4_2, offset=CHAIN_OFFSET)
                            or self.appear(E_1_1, offset=CHAIN_OFFSET)):
                        seen_title = True
                        now = time.time()
                        if now - start >= 6 and now - last_touch >= 6:
                            logger.info(
                                '登录：选完账号回到标题页，再点一次 Touch to Start')
                            if self.appear(E_4_2, offset=CHAIN_OFFSET):
                                self.click_button(E_4_2, 'Touch to Start（选完账号后）')
                            else:
                                self.click_button(E_1_1, 'Touch to Start（选完账号后）')
                            last_touch = now
                if seen_title:
                    logger.warning('登录：选完账号 30 秒还停在标题页，没进游戏')
                else:
                    logger.warning('登录：选完账号 30 秒还在加载/黑屏，没进游戏')
                return False
            # ❗弹窗判据在转场里会闪（17:10 实测 6 秒没凑齐连续 2 帧不可见），
            #   但游戏可能已经登录成功；先问一次「是不是进游戏了」，别直接重试。
            if self.in_game_screen():
                logger.info('登录：账号弹窗没判成消失，但已经进游戏')
                return True
        logger.warning('登录：点了账号但弹窗没关')
        return False
