"""星之救援者账号重置、确认语输入和返回标题页的验收。"""

import subprocess
import time

import numpy as np

from module.logger import logger
from module.starsavior.assets import (
    E_1_1, E_171_1, E_171_3, E_175_2, E_176_2, E_193_1, E_197_1, E_198_1, E_199_1, E_205_1,
)
from module.starsavior.reroll.guide_chain import CHAIN_OFFSET
from module.starsavior.reroll.ocr import read_reset_input

# 弹窗文案是「重置服务器帐号」，实机验证输入「账号」也会通过。
RESET_WORD = '重置服务器账号'


class AccountReset:
    """依赖 UI 的 appear、click_button、loop、tap_at、wait_until_appear 和
    wait_until_still，复用任务的 dismiss_game_error、dismiss_notice。
    """

    def type_text(self, text):
        """把**中文**送进当前聚焦的输入框。

        ❗不能用 `device.adb_shell`：真机 2026-11-07 01:08 逐项测过
          · list 形式 `['input','text','重置服务器账号']` → 中文字全丢；
          · str 形式 `"input text '重置服务器账号'"` → 报
            `/system/bin/sh: no closing quote`，引号被编码弄坏。
          只有 `subprocess` 直接调 adb.exe、把 UTF-8 参数交给 CreateProcess
          才送得出去。

        ❗❗**要等输入法连上这次输入再打**（见 `wait_reset_overlay`）：中文是
          ACTION_MULTIPLE 字符事件，要经过输入法的 InputConnection 才落到
          EditText 上。刚点完框那几十毫秒连接还没建好，字直接没了 ——
          真机 00:22 / 01:10 两轮 8 次全空都是这么来的。
          ❗也不能靠"把输入法禁掉"绕过去：没有输入法就没有 InputConnection，
          中文同样一个字符都不落（2026-11-08 实测 `pm disable-user` 之后
          中文全丢、英数反而照进）。
          `input text` 不论字去哪都返回 0，所以日志的「已输入」不算数 ——
          要靠 `read_reset_input` 回读。
        """
        result = subprocess.run(
            [self.device.adb_binary, '-s', self.device.serial,
             'shell', 'input', 'text', text],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        if result.returncode or result.stderr:
            logger.warning('输入文字返回 %s %r'
                           % (result.returncode, result.stderr[:120]))
        return result

    def wait_reset_overlay(self):
        """点完输入框后，等游戏把自己的输入浮层挂好（约 0.5 秒）。

        ❗**这一步不能省**。真机 2026-11-08 同一屏扫过 0.05 / 0.1 / 0.3 /
          0.6 / 1.2 秒五个值：**≤0.3 秒字全丢**（框里空、屏幕底部那条游戏
          自带的编辑条也空），**≥0.6 秒白字立刻进框**。中文是 ACTION_MULTIPLE
          字符事件，浮层没挂好就没人接 —— 00:22 / 01:10 两轮 8 次全空就是这么来的。
        ❗别拿 `dumpsys input_method` 的 `mBoundToMethod` 当判据：它在弹窗
          第二次打开时**一直是 true**（上一轮的连接还挂着），实测 0.08 秒就
          满足，字照样丢。
        """
        # 不是「sleep 串联点击」：等完只打一次字，而且打完立刻回读验证。
        time.sleep(0.8)

    @staticmethod
    def reset_word_ok(seen):
        """OCR 读出来的确认语对不对。

        ❗容忍 1 个 OCR 错字（cnocr 常把「账」读成「帐」，游戏本身也写成「帐」），
          但**顺序错一律不算对**：游戏那个 bug 就是顺序乱
          （服务器 → 务服器），必须清空重输。
        """
        got = ''.join((seen or '').split())
        want = RESET_WORD
        if got == want:
            return True
        if len(got) != len(want):
            return False
        same = sum(1 for a, b in zip(got, want) if a == b)
        return same >= len(want) - 1

    def finish_reset_input(self):
        """输入确认语 -> 点确认 -> 等回标题页；没过就重输。

        单独一个方法，方便从「输入弹窗」这个状态接着跑（本轮中断时）。

        ❗**脚本不清空输入框**。字不对时点确认后，游戏会自己把框清空
          （用户 2026-11-08 明确要求）。自己按 20 下退格是多余动作，
          还多两次 adb 往返。

        ❗**OCR 回读不当闸门**。00:22 那轮 4 次全卡在「框里读到 '（十)' /
          '重一)》入}'」→ 一次都没点确认，用户看到的就是「一直点黑框，
          不知道在干嘛」。读到内容是乱码也照样点确认：游戏校验不过会自己
          清框，下一轮重输。

        ❗**只有「一个字都读不到」才算这次没输进去**，那种情况点确认没意义，
          直接重来（框是空的，重打不会叠字）。

        ❗**点完框要等游戏的输入浮层挂好再打**（`wait_reset_overlay`），这是
          23:19 / 00:04 / 00:22 / 01:10 四次连丢的共同原因。
        """
        for attempt in range(1, 5):
            # 弹窗还在淡入时点框会点空（00:04 那轮 537ms 抢跑），先等画面静止
            self.wait_until_still((0, 300, 1280, 720), timeout=3, threshold=3.0)
            if self.dismiss_game_error() or self.dismiss_notice():
                logger.info('重置：点掉掉线/异常弹窗，等加载回标题页')
                break
            if self.appear(E_1_1, offset=CHAIN_OFFSET):
                logger.info('重置完成，回到标题页')
                return True
            if attempt > 1 and not self.reset_input_ready(self.device.image):
                logger.info('重置：输入弹窗已经关了，等加载回标题页')
                break

            self.tap_at(640, 401, '点输入框')
            self.wait_reset_overlay()
            self.type_text(RESET_WORD)
            # 回读只为了在日志里留下框里到底是什么：读准了就提前收，
            # 读不准就等满 3 秒再拿最后一帧。
            seen = ''
            interrupted = False
            for _ in self.loop(timeout=3):
                self.device.stuck_record_clear()
                if self.dismiss_game_error() or self.dismiss_notice():
                    logger.info('重置：点掉掉线/异常弹窗，等加载回标题页')
                    interrupted = True
                    break
                if self.appear(E_1_1, offset=CHAIN_OFFSET):
                    logger.info('重置完成，回到标题页')
                    return True
                seen = read_reset_input(self.device.image)
                if self.reset_word_ok(seen):
                    break
            if interrupted:
                break
            if not seen:
                logger.warning('重置：第 %d 次字没进框（框里一片空），重输' % attempt)
                continue
            if self.reset_word_ok(seen):
                logger.info('重置：第 %d 次输入，框里读到 %s' % (attempt, seen))
            else:
                logger.warning('重置：第 %d 次框里读到 %r（要 %r），照样点确认'
                               % (attempt, seen, RESET_WORD))

            self.tap_at(735, 468, '确认')
            # ❗校验不过时游戏**不报错、弹窗不关、只把输入框清空**。
            #   真机 2026-11-07 22:40 现场：点完确认原样干等 120 秒，
            #   弹窗还杵着、框里已经空了。所以「弹窗还在」就是这次没过。
            for _ in self.loop(timeout=10):
                self.device.stuck_record_clear()
                # 回到标题页前可能先弹「与服务器联机中断。」，点掉后直接转去等标题页
                if self.dismiss_game_error() or self.dismiss_notice():
                    logger.info('重置：点掉掉线/异常弹窗，等加载回标题页')
                    interrupted = True
                    break
                if self.appear(E_1_1, offset=CHAIN_OFFSET):
                    logger.info('重置完成，回到标题页')
                    return True
            if interrupted:
                break
            self.device.screenshot()
            if self.dismiss_game_error() or self.dismiss_notice():
                logger.info('重置：点掉掉线/异常弹窗，等加载回标题页')
                break
            if not self.reset_input_ready(self.device.image):
                logger.info('重置：输入弹窗已经关了，等加载回标题页')
                break
            logger.warning('重置：第 %d 次点确认没生效（弹窗还在），重输' % attempt)
        else:
            logger.warning('重置：重输 4 次都没通过校验，停下')
            return False

        # 弹窗已关 = 校验通过，剩下的只是加载，慢一点也值得等。
        for _ in self.loop(timeout=120):
            self.device.stuck_record_clear()
            # 加载完到标题页的这一刻最容易弹「与服务器联机中断。」
            if self.dismiss_game_error() or self.dismiss_notice():
                continue
            if self.appear(E_1_1, offset=CHAIN_OFFSET):
                logger.info('重置完成，回到标题页')
                return True
        logger.warning('重置：输入弹窗关了，但没回到标题页')
        return False

    @staticmethod
    def reset_input_ready(image):
        """输入确认语的弹窗出来没有：白底弹窗顶部 + 中间深灰输入框同时成立。

        只查 (566..676, 380..415) 深灰输入框的话，确认关闭弹窗后的深色背景 /
        加载黑屏也会被误判成弹窗还在（2026-11-30 11:21 实测 10 秒未切屏后
        把黑底当成输入弹窗继续重输，进而撞上掉线「通知」弹窗）。同时要求
        白底弹窗标题区 (600..920, 230..262) 为亮白色 (>80%)：
            输入弹窗  hdr=1.000, box_dark=1.000 -> True
            掉线弹窗  hdr=1.000, box_dark=0.000 -> False
            深色底/黑屏 hdr=0.000, box_dark=1.000 -> False
        """
        if image is None:
            return False
        box = np.asarray(image[380:415, 566:676], dtype=np.int32)
        hdr = np.asarray(image[230:262, 600:920], dtype=np.int32)
        return float((box.mean(axis=2) < 150).mean()) > 0.80 and float((hdr.mean(axis=2) > 180).mean()) > 0.80

    def reset(self):
        """
        重置服务器账号。

        路径（2026-11-06 19:24~19:47 真机**逐步走通**，每一跳都截图确认过）：

            列表页 → 左上返回 → 主界面
            主界面右上四格菜单 `E_171_1` 中心 → 右侧竖排最下的齿轮 `E_205_1` 中心 (1202, 531)
             → 游戏设定页 → 左侧「账号管理」`E_197_1` 中心 (114, 343)
             → 「重置服务器账号」(835, 366) → 警告弹窗「确认」(735, 468)
            → 输入弹窗：点输入框 (640, 401) → 打「重置服务器账号」→「确认」
            → 标题页

        ❗判据：前三个页面用模板 `E_197_1 / E_198_1 / E_199_1`
          （用户 00:52 给的 page_197~199 截图，离线复验各 1.000）；
          只有**输入弹窗**还用 OCR「请输入」。`RESET_DIALOG` 的框
          (390,278,990,322) 正好框住输入弹窗正文，框不到警告弹窗
          y≈355 的「立即初始化」，所以警告弹窗不能用它认。
          `E_200_1` 输入框是纯色，永远不能当判据。

        ❗中文输入走 `type_text()`（`subprocess` 直调 adb.exe 传 UTF-8 参数），
          `adb_shell(['input','text',...])` 的中文字会全丢。而且**点完输入框
          必须等输入法连上**（`wait_ime_connected`）再打 —— 中文要经过输入法的
          InputConnection 才落到 EditText，连接没好字就蒸发了。23:19 / 00:04 /
          00:22 / 01:10 四次连丢都是这个原因。日志写着「已输入」不算数，
          只认 `read_reset_input` 回读。
        """
        logger.hr('重置账号', level=2)

        # 1. 归位到主界面。
        # ❗**不能无条件点左上 (54,45)**：主界面那个位置是左上头像，点它会打开
        #   「账号个人档案」，后面 (1230,45)/(1220,536) 全点空 —— 真机
        #   2026-11-07 00:45 验号失败后抽卡已把人放回主界面，reset 照样点这一下，
        #   结果进了账号详情（用户：「不知道点了什么点到了左上的账号」）。
        #   判据只用**正面条件**：主界面 = 右上四格 `E_171_1` + 左侧观测
        #   `E_171_3` 同时都在。账号详情页 E_171_1=True 但 E_171_3=False，
        #   菜单页 E_171_3=True 但 E_171_1=False，任务面板两个都 False ——
        #   都能区分，且不用 `not appear`（过渡帧会把负面判据骗成真，R5）。
        def at_hall():
            return (self.appear(E_171_1, offset=(10, 10))
                    and self.appear(E_171_3, offset=(10, 10)))

        for _ in self.loop(timeout=12):
            self.device.screenshot()
            if self.dismiss_game_error() or self.dismiss_notice():
                continue
            if at_hall():
                logger.info('重置：已经在主界面')
                break
            if self.appear(E_193_1, offset=(10, 10)):
                self.tap_at(54, 45, '子页面 → 主界面')
                self.wait_until_still((0, 0, 1280, 720), timeout=3, threshold=3.0)
                continue
            if self.appear(E_176_2, offset=(10, 10)):
                gx = (E_171_1.area[0] + E_171_1.area[2]) // 2
                gy = (E_171_1.area[1] + E_171_1.area[3]) // 2
                self.tap_at(gx, gy, '菜单页 收起')
                self.wait_until_still((0, 0, 1280, 720), timeout=3, threshold=3.0)
                continue
            if self.appear(E_175_2, offset=(10, 10)):
                # 游戏设定页 / 任务面板这类全屏面板：右上 ✕ 关掉。
                # 真机 00:49 重置失败后停在设定页，从这里自己归位。
                self.click_button(E_175_2, '面板 → 关闭')
                self.wait_until_still((0, 0, 1280, 720), timeout=3, threshold=3.0)
                continue
            # 认不出的页面：不点，交给下一帧重新判，绝不朝内容乱点
        else:
            logger.warning('重置：12 秒没能归位到主界面')
            return False

        # 2. 主界面 → 系统菜单 → 设定页
        # ❗点 `E_171_1` 的**中心**，不要写死 (1230, 45)：那个位置在四格按钮框的
        #   右下角，实际可点区域比框小，真机 2026-11-07 12:49/12:52 连撞两次
        #   —— (1230,45) 点空、菜单没开，紧接着 (1220,536) 把刚开的面板关掉，
        #   `wait_until_appear(E_197_1)` 白等 10 秒判「进不了设定页」。
        #   (1222, 37) 实测能开（12:53 手点复验）。
        self.tap_at((E_171_1.area[0] + E_171_1.area[2]) // 2,
                    (E_171_1.area[1] + E_171_1.area[3]) // 2, '系统菜单')
        # 等网格展开动画走完；不等的话下一枪会点在菜单还没铺开的地方
        self.wait_until_still((900, 60, 1280, 700), timeout=3, threshold=4.0)
        # ❗齿轮点 **`E_205_1` 的 area 中心 (1202, 531)**，不再写死坐标。
        #   以前写 (1220, 536)，偏右 18 像素、正好落在齿轮右边的空白上，
        #   点完页面纹丝不动（真机 2026-11-07 14:17 整轮重置失败）。
        #   素材是用户 14:18 重新导出的 `E_205_1.png`，图标 bbox 离线量过：
        #   x 1190~1215 / y 518~545。`click_button()` 钉的是 area 中心 ——
        #   用户反复强调的那句「所有的点击都点中间」（00:46、14:18）。
        #
        # ❗**点一下没反应就接着点**，不是点一次干等 10 秒：菜单展开动画、
        #   商店红点 / 活动弹窗都可能把第一下吞掉（用户 14:20：「而且只点了
        #   一次，页面没变的话，应该反复点击」；硬约束 153）。2 秒节流，
        #   15 秒里最多点 7 次。
        clicked = 0
        last_click = 0
        for _ in self.loop(timeout=15):
            if self.appear(E_197_1, offset=(10, 10)):
                break
            # 齿轮露出来了（菜单铺开）才点；还没露出来就只等，不点
            if self.appear(E_205_1, offset=(10, 10)):
                if time.time() - last_click >= 2:
                    self.click_button(E_205_1, '设定')
                    last_click = time.time()
                    clicked += 1
        else:
            # ❗用模板 `E_197_1` 判「进没进设定页」，不用 OCR：暗灰「账号管理」
            #   常被读成「号管理」（首字被左边圆图标吃掉），真机 00:49 明明
            #   在设定页却连读 10 秒判「进不了」。
            logger.warning('重置：进不了游戏设定页（点了 %d 次「设定」）' % clicked)
            return False

        # 3. 左侧「账号管理」——`E_197_1` 就是这个页签（83x28 正好框住四个字），
        #    点它的中心 (114, 343)，别再用写死的 (100, 345)（偏左 14px）。
        self.click_button(E_197_1, '账号管理页签')
        # `E_198_1` 在账号管理页 1.000、设定页 0（00:52 离线复验）；
        # 比 OCR 认「重置服务器账号」稳，且不受按钮亮暗影响。
        if not self.wait_until_appear(E_198_1, offset=(10, 10), timeout=10):
            logger.warning('重置：没进账号管理页')
            return False

        # 4. 「重置服务器账号」→ 警告弹窗 → 确认
        self.tap_at(835, 366, '重置服务器账号')
        # ❗警告弹窗用 `E_199_1`（蓝确认按钮，1.000）认，不用 OCR：
        #   `RESET_DIALOG` 的框 (390,278,990,322) 是为**输入弹窗**的
        #   「请输入…」正文画的，而警告弹窗「立即初始化」在 y≈355，
        #   框里只有空白 → 真机 00:51 连读 10 秒全是噪声 'l'。
        #   输入弹窗那一步继续用 OCR「请输入」（位置正好在框里）。
        if not self.wait_until_appear(E_199_1, offset=(10, 10), timeout=10):
            logger.warning('重置：没有等到警告弹窗')
            return False

        self.tap_at(735, 468, '确认重置')
        # 等输入弹窗的深灰输入框（见 `reset_input_ready`），不用 OCR。
        for _ in self.loop(timeout=10):
            self.device.stuck_record_clear()
            if self.reset_input_ready(self.device.image):
                break
        else:
            logger.warning('重置：没有等到输入确认语的弹窗')
            return False

        # 5~6. 输入确认语（验收字真的进去了才点确认）→ 回标题页
        return self.finish_reset_input()
