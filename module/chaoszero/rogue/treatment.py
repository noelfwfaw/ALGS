"""角色精神异常时进入治疗中心并完成治疗。"""

import cv2

from module.base.timer import Timer
from module.chaoszero.assets import (
    ROGUE_BATTLE_COMPLETE, ROGUE_CONSULT, ROGUE_CURE_APPROVE, ROGUE_CURE_NONE,
)
from module.logger import logger

# 治疗中心（角色崩溃后必须先治，一天只会崩一次）
# ❗真正的入口不在方舟都市：角色崩溃时游戏**自己**弹下面两种整屏页，页面上有一颗
# 绿色 `治療中心` 胶囊，点它就直接进 `諮商紀錄`（2026-11-15 实机逐步确认）：
#   ① `觸發精神異常`：绿色胶囊在 (740~990, 632~690)，右边紫色 `下一步`(1002~1253)
#   ② `夢境模式` 说明页（崩到三个人全崩时）：绿色胶囊在 (17~263, 632~690)，
#      右边紫色 `確認`(1005~1255)
# 所以判据是"底部有大块绿色 + 右侧有大块紫色"，绿色胶囊位置不固定，用色块质心点它。
CRASH_GREEN_AREA = (0, 628, 1270, 700)
CRASH_GREEN_WIDTH = (180, 340)
CRASH_GREEN_HEIGHT = (40, 75)
CRASH_PURPLE_AREA = (1000, 628, 1262, 700)
CRASH_PURPLE_MIN = 1500
# 諮商紀錄页：角色卡是 2 列网格（列心 x≈537 / 917，行心 y≈276 / 526），人数变化时
# 卡片会往前补位，所以逐格点、点完看 `消除記憶` 有没有变紫。
CURE_SLOTS = ((537, 276), (917, 276), (537, 526))
# `消除記憶` 按钮：没选人时是灰的（紫色 0 像素），选中后变紫并显示花费（紫色 ~12000）
CURE_ERASE_AREA = (620, 645, 930, 695)
CURE_ERASE_PURPLE = 3000
CURE_ERASE_POINT = (760, 669)
# 确认框（取消 435,505 / 橙色 `消除記憶` 845,505），橙色那颗正好落在 DIALOG_AREA 里
# 治疗过场的 `批准`(618,335,673,367) 和结尾的 ▼(1197,625)
CURE_APPROVE_POINT = (640, 351)
CURE_STORY_POINT = (1197, 625)
# 諮商紀錄/治療中心 左上角返回箭头，两页通用
CURE_BACK_POINT = (45, 37)


class RogueTreatment:
    """治疗中心页面与操作，依赖 UI 的 appear、loop、tap_point，
    以及肉鸽任务的 rogue_count、rogue_dialog_point、rogue_story_appear。
    """

    def rogue_cure_appear(self):
        """
        Whether this is the `諮商紀錄` page (the room list where a crashed operative
        is picked).

        判据是左下角那颗 `諮商紀錄` 胶囊上的文字（115,649,227,681）：实机帧上
        这一页 1.000，治疗中心房间页 0.078、方舟都市 0.055、局内 0.34。
        **不是点击目标**，只用来确认已经进了治疗中心（用户 2026-11-15 明确）。

        Returns:
            bool: If the consult page is on screen.
        """
        return self.appear(ROGUE_CONSULT, offset=(20, 10), similarity=0.9)

    def rogue_crash_cure_point(self):
        """
        The green `治療中心` pill on the crash page, as a click point.

        两种崩溃页的胶囊横坐标完全不同（`觸發精神異常` 在 740~990，`夢境模式` 在
        17~263），所以不写死坐标，按底部那条色带里的绿色连通块找质心
        （实机：宽 246x56 area 9239 / 219x52 area 6258）。

        Returns:
            tuple[int, int] | None: Pill centre, None if there is no such pill.
        """
        image = self.device.image
        x1, y1, x2, y2 = CRASH_GREEN_AREA
        part = image[y1:y2, x1:x2, :3].astype('int32')
        mask = ((part[:, :, 1] > 120) & (part[:, :, 0] < 110) & (part[:, :, 2] < 140)).astype('uint8')
        count, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask, 1)
        best = None
        for index in range(1, count):
            area = stats[index, cv2.CC_STAT_AREA]
            width = stats[index, cv2.CC_STAT_WIDTH]
            height = stats[index, cv2.CC_STAT_HEIGHT]
            if area < 1500:
                continue
            if not CRASH_GREEN_WIDTH[0] <= width <= CRASH_GREEN_WIDTH[1]:
                continue
            if not CRASH_GREEN_HEIGHT[0] <= height <= CRASH_GREEN_HEIGHT[1]:
                continue
            if best is None or area > best[0]:
                best = (area, centroids[index][0], centroids[index][1])
        if best is None:
            return None
        return int(best[1]) + x1, int(best[2]) + y1

    def rogue_crash_appear(self):
        """
        Whether the game is showing a crash page (an operative needs treatment).

        需要治疗时游戏**自己**弹（2026-11-15 用户），所以不用回大厅也不用每局去查：
        底部有大块绿色 `治療中心` + 右侧有大块紫色 `下一步`/`確認` 就是这两种崩溃页。
        `諮商紀錄` 页左下那颗绿胶囊（諮商紀錄）形状一样，所以先用页面判据排掉，
        否则治到一半会被当成崩溃页又去点一次。

        Returns:
            bool: If a crash page is on screen.
        """
        # ❗先排掉「BATTLE COMPLETE」结算大字：那一页底部也有绿/紫元素，
        # 三条判据（绿胶囊 + 右侧紫色 + 不在諮商頁）**全部通过**，于是被当成崩溃页，
        # 点了 (852,660) 进到错误流程，日志 `The treatment chain stopped on an
        # unknown page`（2026-11-16 03:00 实测）。这页是纯展示、会自己过去，什么都不用点。
        if self.appear(ROGUE_BATTLE_COMPLETE, offset=(20, 16), similarity=0.85):
            return False
        if self.rogue_cure_appear():
            return False
        if self.rogue_crash_cure_point() is None:
            return False
        return self.rogue_count(CRASH_PURPLE_AREA, 'purple') >= CRASH_PURPLE_MIN

    def rogue_crash_handle(self):
        """
        Press `治療中心` on the crash page and walk the treatment chain.

        以前这一页只会被当成普通页面，紫色的 `下一步` 被主按钮分支点掉，崩溃的角色
        一直治不了。治完继续刷就行，对产出没有影响（2026-11-15 用户确认）。

        Returns:
            bool: True if the treatment chain was handled.
        """
        point = self.rogue_crash_cure_point()
        logger.info('An operative crashed, open the treatment center at (%s, %s)' % point)
        self.tap_point(point[0], point[1], name='ROGUE_CRASH_CURE')
        return self.cure_run()

    def rogue_cure_none(self):
        """
        Whether the consult page says `等待中… / 無恢復中的幹員。` (nobody crashed).

        Returns:
            bool: If no operative is waiting for treatment.
        """
        return self.appear(ROGUE_CURE_NONE, offset=(20, 20), similarity=0.9)

    def rogue_erase_ready(self):
        """
        Whether the `消除記憶` button is lit (a card was picked).

        没选人时按钮是灰的，紫色像素 **0**；选中后变紫并显示花费，紫色 ~12000
        （实机 2026-11-15：cr_3 灰页 0 / cr_4 选中页 12122）。角色卡位置不固定，
        所以选人只能"点一格 -> 看按钮有没有变紫"，不靠角色卡的模板。

        Returns:
            bool: If the erase button is available.
        """
        image = self.device.image
        x1, y1, x2, y2 = CURE_ERASE_AREA
        part = image[y1:y2, x1:x2, :3].astype('int32')
        mask = ((part[:, :, 2] > 140) & (part[:, :, 0] > 90)
                & (part[:, :, 1] < 130) & (part[:, :, 2] > part[:, :, 1] + 40))
        return bool(mask.sum() > CURE_ERASE_PURPLE)

    def cure_run(self, timeout=600):
        """
        Treat every crashed operative on the `諮商紀錄` page.

        实机链（2026-11-15 逐步确认，从崩溃页点绿色 `治療中心` 进来）：
            諮商紀錄页（角色卡 2 列网格，人数变少会往前补位）
            → 点一格卡（选中后 `消除記憶` 从灰变紫并显示花费）
            → 按 `消除記憶` → 确认框（橙色 `消除記憶` + 花费，落在 DIALOG_AREA 里）
            → 治疗过场（黑色横幅上的 `批准`）→ `已消除記憶。` 的 ▼ → 回到諮商紀錄页
            → 还有人就再来一遍，直到 `等待中… / 無恢復中的幹員。`
            → 左上返回箭头 (45,37) 退出治疗中心

        治疗会销毁该角色的存档（确认框自己写着 `即將消滅的損壞資料 N`），用户已确认
        "治疗后继续刷就是了，没有任何影响"，所以这里不拦。崩溃一天一次，所以整条链
        只会在游戏自己弹出崩溃页时走。

        Args:
            timeout (int): Seconds to spend on the whole treatment.

        Returns:
            bool: True if the page was handled (including "nothing to do").
        """
        logger.hr('Treatment center', level=2)
        # 治过人就说明这一局有角色崩溃了：崩溃角色的存档在治疗后也会被销毁，
        # 等于这一局白打。调用方靠这个标记报警（2026-11-15 用户说明）。
        self.cure_treated = False
        press = Timer(2, count=2)
        # 页与页之间会有一帧黑场/过场，第一次认不出来不能直接放弃。
        # ❗必须 `.start()`：Alas 的 `Timer` 没 start 时 `reached()` 直接返回 True，
        # 于是第一帧就判「unknown page」放弃 —— 实测点完「治療中心」0.16 秒就退出了
        # （2026-11-16 03:06，`The treatment chain stopped on an unknown page`），
        # 崩溃角色一次都没治成。认可页面时会 `unknown.reset()` 重新计时。
        # ❗15 → 30 秒：按完「消除記憶」到「批准」黑横幅出现实测要 **16 秒**
        # （03:08:48 按 erase → 03:09:04 判死，而截图证明那一刻正是「批准」页），
        # 15 秒刚好卡在边界上，每次都会提前放弃。
        unknown = Timer(30, count=1).start()
        slot = 0

        for _ in self.loop(timeout=Timer(timeout, count=1)):
            self.device.stuck_record_clear()

            # ❗还停在崩溃页 = 刚才点「治療中心」没生效（那一下常常被入场动画吃掉）。
            #   这里重试，否则会干等 15 秒后放弃，崩溃角色白崩。
            if self.rogue_crash_appear():
                point = self.rogue_crash_cure_point()
                if point and press.reached():
                    press.reset()
                    logger.info('Still on the crash page, press 治療中心 again at (%s, %s)'
                                % point)
                    self.tap_point(point[0], point[1], name='ROGUE_CRASH_CURE')
                continue

            # 治疗过场：黑色横幅上的 `批准`
            if self.appear(ROGUE_CURE_APPROVE, offset=(12, 12), similarity=0.85):
                unknown.reset()
                if press.reached():
                    press.reset()
                    logger.info('Approve the memory wipe')
                    self.tap_point(*CURE_APPROVE_POINT, name='ROGUE_CURE_APPROVE')
                continue

            if self.rogue_cure_appear():
                unknown.reset()
                if self.rogue_cure_none():
                    logger.info('Nobody is waiting for treatment')
                    self.tap_point(*CURE_BACK_POINT, name='ROGUE_CURE_BACK')
                    return True
                if self.rogue_erase_ready():
                    if press.reached():
                        press.reset()
                        logger.info('Erase the memory of the picked operative')
                        self.cure_treated = True
                        self.tap_point(*CURE_ERASE_POINT, name='ROGUE_CURE_ERASE')
                    continue
                if slot < len(CURE_SLOTS) * 2:
                    if press.reached():
                        press.reset()
                        x, y = CURE_SLOTS[slot % len(CURE_SLOTS)]
                        slot += 1
                        logger.info('Pick the downed operative %s at (%s, %s)' % (slot, x, y))
                        self.tap_point(x, y, name='ROGUE_CURE_CARD')
                    continue
                logger.warning('No operative card could be picked, leave the treatment center')
                self.tap_point(*CURE_BACK_POINT, name='ROGUE_CURE_BACK')
                return False

            # 消除記憶 的确认框：橙色按钮落在 DIALOG_AREA 里
            point = self.rogue_dialog_point()
            if point:
                unknown.reset()
                if press.reached():
                    press.reset()
                    logger.info('Confirm the memory wipe at (%s, %s)' % point)
                    self.tap_point(point[0], point[1], name='ROGUE_CURE_CONFIRM')
                continue

            # 过场对话 / `已消除記憶。` 的 ▼
            if self.rogue_story_appear():
                unknown.reset()
                if press.reached():
                    press.reset()
                    logger.info('Advance the treatment story')
                    self.tap_point(*CURE_STORY_POINT, name='ROGUE_CURE_STORY')
                continue

            if press.reached():
                press.reset()
                if unknown.reached():
                    logger.warning('The treatment chain stopped on an unknown page')
                    return False

        logger.warning('Never finished the treatment center')
        return False
