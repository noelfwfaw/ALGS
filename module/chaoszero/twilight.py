"""卡厄思次元黄昏（模擬 → 超空間的流域 → 次元黃昏）.

路径（2026-12-22 截图实测）：

    主界面 --右侧竖排菜单「模擬」--> 模擬（四张卡）
        第二张卡「超空間的流域」下面写着「次元黃昏」和倒计时，点它进模式选择页
    模式选择页（左上标题写着「戰鬥訓練」，不要用 TRAINING_TITLE）
        --右側「次元黃昏」--> 次元黃昏地图（8 个节点 01..08，共 26 星）
    地图 --节点--> 第N流域 详情页 --「存檔資料配置」--> 存檔資料配置 --「進入」-->
        可能弹「確認準備戰鬥說明」（伙伴/等级提示 = 橙色「進入」，记忆碎片提示 = 橙色「確認」）
        --> 自动战斗 --> 结算页（挑戰成功 / 確認）--> 返回地图
    地图左下星标（红点 = 有可领奖励）-->「超空間的產物」弹窗 --> 逐行点紫色 ↓ 并滚动领取
        --> 关闭弹窗 --> 返回大厅

排期：打完 8 关或首次战败即停止，领完已解锁奖励后按地图左上「剩餘X天Y小時」
倒计时排到下次刷新后（+1h5m 缓冲）；倒计时读不到则兜底下周一 05:00。
寻路失败或开战失败（not_started）不排到下期，改 15 分钟后重试。
不配队、不改存档配置、不选支援效果。
"""

import datetime
import re

import numpy as np

from module.base.timer import Timer
from module.chaoszero.assets import (
    BATTLE_AUTO, DIALOG_CONFIRM, DIALOG_ENTER, DIALOG_HIGHER_ENTER, RESULT_CONFIRM,
    ROGUE_CLICK_CLOSE, ROGUE_DEFEAT_TIP, SIM_PAGE, SIM_TITLE, TWILIGHT_ENTER,
    TWILIGHT_MAP_TITLE, TWILIGHT_MODE_ENTRY, TWILIGHT_REWARD_TITLE,
    TWILIGHT_SAVE_TITLE, TWILIGHT_STAGE_CONFIG, TWILIGHT_VICTORY,
)
from module.chaoszero.chaoszero_ui import (
    CHAOSZERO_BACK, CLICK_CLOSE_POINT, TWILIGHT_REWARD_CLOSE_POINT, page_main,
)
from module.chaoszero.ocr import ChaoszeroOcr
from module.chaoszero.simulation import (
    SIM_AUTO_AREA, SIM_AUTO_GOLD, SIM_ENTRY, ChaoszeroSimulation,
)
from module.exception import GameStuckError
from module.logger import logger

# 模擬页第二张卡「超空間的流域」。
SIM_CARD_BASIN = (475, 360)

# 倒计时区：地图与详情页左上角均稳定读出「剩餘6天1小時」。
TWILIGHT_COUNTDOWN_AREA = (55, 174, 196, 202)
TWILIGHT_MODE_COUNTDOWN_AREA = (925, 550, 1052, 574)
TWILIGHT_RESET_MARGIN = datetime.timedelta(hours=1, minutes=5)
TWILIGHT_RESET_FALLBACK_HOUR = 5

# 8 个地图节点：(关号, 圆心x, 圆心y, 第1颗星检测框, 选中▼箭头检测框)。
# 只要最左侧第 1 颗星（完成關卡）亮起就视为已通关（1/2/3/5 星均算）。
TWILIGHT_NODES = (
    (1, 175, 300, (138, 344, 164, 372), (160, 210, 192, 232)),
    (2, 334, 397, (297, 441, 323, 469), (319, 307, 351, 329)),
    (3, 482, 268, (445, 312, 471, 340), (467, 178, 499, 200)),
    (4, 480, 513, (443, 557, 469, 585), (465, 423, 497, 445)),
    (5, 648, 393, (611, 437, 637, 465), (633, 303, 665, 325)),
    (6, 822, 268, (785, 312, 811, 340), (807, 178, 839, 200)),
    (7, 822, 513, (785, 557, 811, 585), (807, 423, 839, 445)),
    (8, 1059, 373, (992, 437, 1020, 478), (1042, 255, 1076, 280)),
)
TWILIGHT_MAP_SETTLE_AREA = (130, 210, 400, 470)

# 地图左下角星标奖励按钮与右上红点区（实测 03/26 红点 40 像素，00/26 为 0）。
TWILIGHT_REWARD_BTN = (173, 645)
TWILIGHT_REWARD_RED_AREA = (185, 645, 218, 678)
TWILIGHT_REWARD_RED_MIN = 15

# 「超空間的產物」弹窗右侧紫色 ↓ 领取按钮列与列表滚动判定带。
TWILIGHT_REWARD_COL_AREA = (1050, 145, 1125, 635)
TWILIGHT_REWARD_CLAIM_X = 1086
TWILIGHT_REWARD_LIST_STRIP = (420, 155, 500, 620)
TWILIGHT_REWARD_MAX_SCROLLS = 4
TWILIGHT_REWARD_MAX_CLAIMS = 12

# 战斗与结算。
TWILIGHT_FIGHT_TIMEOUT = 900
TWILIGHT_RESULT_TITLE_AREA = (520, 135, 760, 205)
TWILIGHT_RESULT_CONFIRM_POINT = (1122, 662)


class ChaoszeroTwilight(ChaoszeroSimulation):
    """
    超空間的流域 · 次元黃昏 of 卡厄思梦境.

    Pages:
        in: page_main
        out: page_main
    """

    # ------------------------------------------------------------------ 倒计时与排期

    @staticmethod
    def _parse_countdown_text(text):
        """Parse `剩餘X天Y小時` (or single unit) into timedelta, else None."""
        text = str(text or '')
        match = re.search(r'(\d+)\s*天\s*(\d+)\s*小時', text)
        if match:
            return datetime.timedelta(days=int(match.group(1)), hours=int(match.group(2)))
        match = re.search(r'(\d+)\s*天', text)
        if match:
            return datetime.timedelta(days=int(match.group(1)))
        match = re.search(r'(\d+)\s*小時', text)
        if match:
            return datetime.timedelta(hours=int(match.group(1)))
        match = re.search(r'(\d+)\s*分', text)
        if match:
            return datetime.timedelta(minutes=int(match.group(1)))
        return None

    def twilight_read_countdown(self):
        """
        Read the season reset countdown from the map (or mode select fallback).

        Returns:
            datetime.timedelta | None: Remaining time, None when unreadable.
        """
        for area in (TWILIGHT_COUNTDOWN_AREA, TWILIGHT_MODE_COUNTDOWN_AREA):
            ocr = ChaoszeroOcr(area, lang='cnocr', scale=3.0, name='CZ_TWILIGHT_COUNTDOWN')
            ocr.SHOW_LOG = False
            delta = self._parse_countdown_text(ocr.ocr(self.device.image))
            if delta is not None:
                return delta
        return None

    def twilight_reset_target(self, now=None):
        """
        Compute the datetime of the next Dimensional Twilight reset.

        Args:
            now (datetime.datetime | None): Injectable clock for tests.

        Returns:
            datetime.datetime: After the next reset.
        """
        now = now or datetime.datetime.now()
        delta = self.twilight_read_countdown()
        if delta is not None:
            target = now + delta + TWILIGHT_RESET_MARGIN
            logger.info(f'Twilight reset countdown: {delta}, schedule at {target:%Y-%m-%d %H:%M:%S}')
            return target
        days_ahead = (7 - now.weekday()) % 7
        target = (now + datetime.timedelta(days=days_ahead)).replace(
            hour=TWILIGHT_RESET_FALLBACK_HOUR, minute=0, second=0, microsecond=0)
        if target <= now:
            target += datetime.timedelta(days=7)
        logger.info(f'Twilight countdown unreadable, fall back to {target:%Y-%m-%d %H:%M:%S}')
        return target

    # ------------------------------------------------------------------ 地图状态

    def twilight_node_unlocked(self, cx, cy):
        """Whether the node circle interior shows the unlocked purple fill."""
        image = self.image_crop((cx - 25, cy - 25, cx + 25, cy + 25)).astype(int)
        r, g, b = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        return float(((b - g > 15) & (r - g > 5)).mean()) > 0.30

    def twilight_node_cleared(self, first_star_box):
        """Whether the leftmost completion star under the node is lit (no dark interior)."""
        image = self.image_crop(first_star_box).astype(int)
        r, g, b = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        return float(((r < 95) & (g < 95) & (b < 95)).mean()) < 0.08

    def twilight_node_focused(self, arrow_box):
        """Whether the active dark ▼ indicator is drawn above the node."""
        image = self.image_crop(arrow_box).astype(int)
        r, g, b = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        return int(((r < 95) & (g < 95) & (b < 95)).sum()) >= 15

    def twilight_pick_node(self):
        """
        Choose the next unlocked & uncleared stage node from the map.

        Returns:
            tuple | str | None: Node tuple, `'done'` when all 8 are cleared,
                or `None` when the map frame is unrecognized.
        """
        unlocked = []
        uncleared = []
        for node in TWILIGHT_NODES:
            _, cx, cy, first_star_box, _ = node
            if self.twilight_node_unlocked(cx, cy):
                unlocked.append(node)
                if not self.twilight_node_cleared(first_star_box):
                    uncleared.append(node)

        if uncleared:
            for node in uncleared:
                if self.twilight_node_focused(node[4]):
                    return node
            return uncleared[0]

        if len(unlocked) == len(TWILIGHT_NODES):
            return 'done'
        return None

    def twilight_reward_red_dot(self):
        """Whether the red diamond badge sits on the bottom-left star reward button."""
        image = self.image_crop(TWILIGHT_REWARD_RED_AREA).astype(int)
        r, g, b = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        return int(((r > 180) & (g < 100) & (b < 110)).sum()) >= TWILIGHT_REWARD_RED_MIN

    # ------------------------------------------------------------------ 寻路与退出

    def twilight_open(self, timeout=60):
        """
        Walk from the lobby to the 次元黃昏 map.

        Pages:
            in: page_main
            out: 次元黃昏 map

        Returns:
            bool: True when the map is open.
        """
        timeout = Timer(timeout, count=3).start()
        tap = Timer(3)
        attempts = 0

        for _ in self.loop(timeout=timeout):
            if self.appear(TWILIGHT_MAP_TITLE, offset=(20, 20)):
                self.wait_until_still(TWILIGHT_MAP_SETTLE_AREA, timeout=2)
                logger.info('次元黃昏 map is open')
                return True

            if self.ui_additional():
                continue

            if self.appear(TWILIGHT_MODE_ENTRY, offset=(20, 20)):
                if tap.reached():
                    tap.reset()
                    self.device.click_record_clear()
                    logger.info('Mode select, open 次元黃昏')
                    self.device.click(TWILIGHT_MODE_ENTRY)
                continue

            if self.appear(SIM_PAGE, offset=(20, 20)) or self.appear(SIM_TITLE, offset=(20, 20)):
                if tap.reached():
                    tap.reset()
                    self.device.click_record_clear()
                    logger.info('模擬 page, open 超空間的流域')
                    self.tap_point(*SIM_CARD_BASIN, name='CHAOSZERO_SIM_CARD_BASIN')
                continue

            if self.ui_page_appear(page_main):
                if tap.reached():
                    tap.reset()
                    attempts += 1
                    if attempts % 3 == 0:
                        logger.info('Three taps without an answer, press back in case a dialog is up')
                        self.device.adb_shell(['input', 'keyevent', '4'])
                        continue
                    self.device.click_record_clear()
                    logger.info('Lobby, open 模擬')
                    self.tap_point(*SIM_ENTRY, name='CHAOSZERO_SIM_ENTRY')
                continue

            if tap.reached():
                tap.reset()
                attempts += 1
                if attempts % 2 == 0:
                    logger.info('Not at lobby or 模擬 page, press back')
                    self.device.adb_shell(['input', 'keyevent', '4'])
        else:
            logger.warning('The 次元黃昏 map did not open')
            return False

    def twilight_open_stage(self, node, timeout=20):
        """Tap the target stage node until the 第N流域 detail page appears."""
        stage, cx, cy, _, _ = node
        press = Timer(2)
        for _ in self.loop(timeout=timeout):
            if self.appear(TWILIGHT_STAGE_CONFIG, offset=(20, 20)):
                logger.info(f'Stage {stage} detail page is open')
                return True
            if self.ui_additional():
                continue
            if press.reached():
                press.reset()
                self.device.click_record_clear()
                logger.info(f'Open stage {stage} at ({cx}, {cy})')
                self.tap_point(cx, cy, name=f'CHAOSZERO_TWILIGHT_STAGE_{stage}')
        logger.warning(f'Can not open stage {stage} detail page')
        return False

    def twilight_enter_save_config(self, timeout=15):
        """From 第N流域 detail page, open 存檔資料配置."""
        press = Timer(2)
        for _ in self.loop(timeout=timeout):
            if self.appear(TWILIGHT_SAVE_TITLE, offset=(20, 20)):
                self.wait_until_appear(TWILIGHT_ENTER, offset=(20, 20), timeout=5, settle=2)
                logger.info('存檔資料配置 is open')
                return True
            if self.ui_additional():
                continue
            if self.appear(TWILIGHT_STAGE_CONFIG, offset=(20, 20)) and press.reached():
                press.reset()
                self.device.click_record_clear()
                self.device.click(TWILIGHT_STAGE_CONFIG)
        logger.warning('Can not open 存檔資料配置')
        return False

    def twilight_return_to_map(self, timeout=20):
        """Walk back from save config / stage detail / result screen to the map."""
        press = Timer(2)
        for _ in self.loop(timeout=timeout):
            if self.appear(TWILIGHT_MAP_TITLE, offset=(20, 20)):
                self.wait_until_still(TWILIGHT_MAP_SETTLE_AREA, timeout=2)
                return True
            if self.appear(RESULT_CONFIRM, offset=(20, 20)):
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.device.click(RESULT_CONFIRM)
                continue
            if self.appear(ROGUE_DEFEAT_TIP, offset=(18, 12), similarity=0.85):
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.device.click(ROGUE_DEFEAT_TIP)
                continue
            if self.ui_additional():
                continue
            if (self.appear(TWILIGHT_SAVE_TITLE, offset=(20, 20))
                    or self.appear(TWILIGHT_STAGE_CONFIG, offset=(20, 20))):
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.device.click(CHAOSZERO_BACK)
                continue
        logger.warning('Did not get back to the 次元黃昏 map')
        return False

    def twilight_quit(self, timeout=30):
        """Walk back from any Twilight / 模擬 screen to page_main."""
        press = Timer(2)
        lost = Timer(3).start()
        for _ in self.loop(timeout=timeout):
            if self.ui_page_appear(page_main):
                logger.info('Back at page_main')
                return True
            if self._reward_popup_appear():
                lost.reset()
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.tap_point(*CLICK_CLOSE_POINT, name='CHAOSZERO_TWILIGHT_REWARD_POPUP_CLOSE')
                continue
            if self.appear(TWILIGHT_REWARD_TITLE, offset=(20, 20)):
                lost.reset()
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.tap_point(*TWILIGHT_REWARD_CLOSE_POINT, name='CHAOSZERO_TWILIGHT_REWARD_CLOSE')
                continue
            if self.appear(RESULT_CONFIRM, offset=(20, 20)):
                lost.reset()
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.device.click(RESULT_CONFIRM)
                continue
            if self.appear(ROGUE_DEFEAT_TIP, offset=(18, 12), similarity=0.85):
                lost.reset()
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.device.click(ROGUE_DEFEAT_TIP)
                continue
            if (self.appear(TWILIGHT_MAP_TITLE, offset=(20, 20))
                    or self.appear(TWILIGHT_STAGE_CONFIG, offset=(20, 20))
                    or self.appear(TWILIGHT_SAVE_TITLE, offset=(20, 20))
                    or self.appear(TWILIGHT_MODE_ENTRY, offset=(20, 20))
                    or self.appear(SIM_PAGE, offset=(20, 20))
                    or self.appear(SIM_TITLE, offset=(20, 20))):
                lost.reset()
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.device.click(CHAOSZERO_BACK)
                continue
            if lost.reached():
                break
        return self.ui_quit_to_main()

    # ------------------------------------------------------------------ 战斗

    def _read_result_title(self):
        """OCR the result banner title as a fallback for victory / defeat."""
        ocr = ChaoszeroOcr(TWILIGHT_RESULT_TITLE_AREA, lang='cnocr', scale=2.0,
                           name='CZ_TWILIGHT_RESULT')
        ocr.SHOW_LOG = False
        return str(ocr.ocr(self.device.image) or '')

    def twilight_fight_once(self, timeout=TWILIGHT_FIGHT_TIMEOUT):
        """
        Start one stage from 存檔資料配置 and wait for victory or defeat.

        Returns:
            str: `'victory'`, `'defeat'`, `'returned'`, or `'not_started'`.
        """
        if not self.wait_until_appear(TWILIGHT_ENTER, offset=(20, 20), timeout=5, settle=2):
            logger.warning('TWILIGHT_ENTER is not on screen, cannot start battle')
            return 'not_started'
        self.wait_until_still(TWILIGHT_ENTER.area, timeout=3)
        self.device.click_record_clear()
        self.device.click(TWILIGHT_ENTER)  # alas-lint: allow - guarded by wait_until_appear above

        timeout_timer = Timer(timeout, count=3).start()
        started = Timer(12).start()
        result_settle = Timer(1.5)
        battle_absent = Timer(5, count=2)
        ocr_check = Timer(3)
        pressed = 1
        in_battle = False
        auto = False

        for _ in self.loop():
            self.device.stuck_record_clear()

            # Pre-battle dialogs: partner/level notice, memory fragment notice, higher diff notice.
            if self.appear(DIALOG_ENTER, offset=(20, 20)):
                started.reset()
                logger.info('Confirm dialog (partner/level), press 進入')
                self.device.click(DIALOG_ENTER)
                continue
            if self.appear(DIALOG_CONFIRM, offset=(20, 20)):
                started.reset()
                logger.info('Confirm dialog (memory fragments), press 確認')
                self.device.click(DIALOG_CONFIRM)
                continue
            if self.appear(DIALOG_HIGHER_ENTER, offset=(20, 20)):
                started.reset()
                logger.info('Higher difficulty dialog, press 進入')
                self.device.click(DIALOG_HIGHER_ENTER)
                continue

            # Victory screen: 挑戰成功 + 確認.
            if self.appear(TWILIGHT_VICTORY, offset=(20, 20)) \
                    and self.appear(RESULT_CONFIRM, offset=(20, 20)):
                logger.info('Twilight battle victory')
                self.device.click_record_clear()
                self.device.click(RESULT_CONFIRM)
                if not self.wait_until_disappear(RESULT_CONFIRM, offset=(20, 20), timeout=15, settle=2):
                    logger.warning('The victory result page did not close')
                return 'victory'

            # Defeat TIP screen (shared layout with rogue: ! TIP + 下一步 -> 选关页).
            if self.appear(ROGUE_DEFEAT_TIP, offset=(18, 12), similarity=0.85):
                logger.info('Twilight battle defeat (TIP screen), press 下一步')
                press = Timer(2)
                for _ in self.loop(timeout=15):
                    self.device.stuck_record_clear()
                    if self.appear(ROGUE_DEFEAT_TIP, offset=(18, 12), similarity=0.85):
                        if press.reached():
                            press.reset()
                            self.device.click_record_clear()
                            self.device.click(ROGUE_DEFEAT_TIP)
                        continue
                    if self.wait_until_disappear(ROGUE_DEFEAT_TIP, offset=(18, 12),
                                                 timeout=2, settle=2):
                        break
                else:
                    logger.warning('The defeat TIP screen did not close')
                return 'defeat'

            # Result button without 挑戰成功: wait briefly for fade-in, then classify by OCR.
            if self.appear(RESULT_CONFIRM, offset=(20, 20)):
                if not result_settle.started():
                    result_settle.start()
                    continue
                if not result_settle.reached():
                    continue
                if self.appear(TWILIGHT_VICTORY, offset=(20, 20)):
                    outcome = 'victory'
                else:
                    title = self._read_result_title()
                    outcome = 'victory' if '成功' in title else 'defeat'
                logger.info(f'Twilight result without victory banner -> {outcome}')
                self.device.click_record_clear()
                self.device.click(RESULT_CONFIRM)
                if not self.wait_until_disappear(RESULT_CONFIRM, offset=(20, 20), timeout=15, settle=2):
                    logger.warning('The result page did not close')
                return outcome
            else:
                result_settle.clear()

            if self.ui_additional():
                started.reset()
                battle_absent.clear()
                continue

            # Battle screen: turn on auto battle once if off.
            if self.ui_battle_appear():
                in_battle = True
                started.reset()
                battle_absent.clear()
                if not auto:
                    auto = True
                    if self.ui_gold_count(SIM_AUTO_AREA) < SIM_AUTO_GOLD:
                        logger.info('Auto battle is off, turn it on')
                        for attempt in range(3):
                            self.device.click_record_clear()
                            self.device.click(BATTLE_AUTO)  # alas-lint: allow - inside ui_battle_appear() branch
                            lit = Timer(5, count=3).start()
                            while not lit.reached():
                                self.device.screenshot()
                                self.device.stuck_record_clear()
                                if self.ui_gold_count(SIM_AUTO_AREA) >= SIM_AUTO_GOLD:
                                    break
                            if self.ui_gold_count(SIM_AUTO_AREA) >= SIM_AUTO_GOLD:
                                logger.info('Auto battle is on')
                                break
                            logger.info(f'Auto battle did not light up, press again ({attempt + 1}/3)')
                        else:
                            logger.info('Auto battle light not detected, the battle decides')
                continue

            # Returned directly after battle without matching a result banner.
            if in_battle and (
                self.appear(TWILIGHT_MAP_TITLE, offset=(20, 20))
                or self.appear(TWILIGHT_STAGE_CONFIG, offset=(20, 20))
                or self.appear(TWILIGHT_SAVE_TITLE, offset=(20, 20))
            ):
                logger.info('Returned from battle directly')
                return 'returned'

            # OCR fallback for an unseen defeat screen whose confirm button differs.
            if in_battle:
                if not battle_absent.started():
                    battle_absent.start()
                elif battle_absent.reached() and ocr_check.reached():
                    ocr_check.reset()
                    title = self._read_result_title()
                    if '失敗' in title or '戰敗' in title:
                        logger.info(f'Twilight battle defeat detected by OCR: {title!r}')
                        self.device.click_record_clear()
                        self.tap_point(*TWILIGHT_RESULT_CONFIRM_POINT,
                                       name='CHAOSZERO_TWILIGHT_DEFEAT_CONFIRM')
                        return 'defeat'

            # Battle never started: retry clicking 進入 up to 3 total presses.
            if not in_battle and started.reached():
                if pressed < 3 and self.appear(TWILIGHT_ENTER, offset=(20, 20)):
                    pressed += 1
                    logger.info('The twilight battle did not start, press 進入 again')
                    self.device.click_record_clear()
                    self.device.click(TWILIGHT_ENTER)  # alas-lint: allow - checked in the line above
                    started.reset()
                    continue
                logger.warning('The twilight battle did not start after retries')
                return 'not_started'

            if timeout_timer.reached():
                logger.warning('The twilight battle did not finish in time')
                raise GameStuckError('次元黄昏战斗超时未结算，可能是自动战斗未开启或画面卡住')

    # ------------------------------------------------------------------ 奖励领取

    def twilight_reward_claim_points(self):
        """
        Locate claimable purple ↓ buttons in the 超空間的產物 modal.

        Returns:
            list[tuple[int, int]]: `(x, y)` click targets from top to bottom.
        """
        x1, y1, x2, y2 = TWILIGHT_REWARD_COL_AREA
        col = self.image_crop(TWILIGHT_REWARD_COL_AREA).astype(int)
        r, g, b = col[:, :, 0], col[:, :, 1], col[:, :, 2]
        purple = (b - g > 20) & (r - g > 10)
        row_counts = purple.sum(axis=1)

        points = []
        start = None
        for i, count in enumerate(row_counts):
            if count >= 4 and start is None:
                start = i
            elif count < 4 and start is not None:
                if i - start >= 18 and int(purple[start:i].sum()) >= 150:
                    points.append((TWILIGHT_REWARD_CLAIM_X, y1 + (start + i) // 2))
                start = None
        if start is not None and len(row_counts) - start >= 18 and int(purple[start:].sum()) >= 150:
            points.append((TWILIGHT_REWARD_CLAIM_X, y1 + (start + len(row_counts)) // 2))
        return points

    def _reward_popup_appear(self):
        """Whether 「獲得道具」 is visible (matches either REWARD_HINT or dark ROGUE_CLICK_CLOSE)."""
        return self.reward_appear() or bool(self.appear(ROGUE_CLICK_CLOSE, offset=(20, 20), similarity=0.88))

    def _dismiss_reward_popup(self, timeout=10):
        """Dismiss 「獲得道具」 by tapping outside its white panel until it disappears."""
        tap = Timer(2)
        clear_frames = 0
        for _ in self.loop(timeout=timeout):
            if self._reward_popup_appear():
                clear_frames = 0
                if tap.reached():
                    tap.reset()
                    self.device.click_record_clear()
                    self.tap_point(*CLICK_CLOSE_POINT, name='CHAOSZERO_TWILIGHT_REWARD_POPUP_CLOSE')
                continue
            clear_frames += 1
            if clear_frames >= 2:
                return True
        logger.warning('The 獲得道具 popup did not close in time')
        return False

    def _claim_reward_row(self, x, y, timeout=4):
        """Tap one claim button and wait for 獲得道具 or button state change."""
        patch_area = (1045, max(145, y - 25), 1130, min(635, y + 25))
        before = self.image_crop(patch_area).astype(int)
        self.device.click_record_clear()
        self.tap_point(x, y, name='CHAOSZERO_TWILIGHT_REWARD_CLAIM')

        wait = Timer(timeout).start()
        for _ in self.loop(timeout=wait):
            if self._reward_popup_appear():
                self._dismiss_reward_popup()
                return True
            after = self.image_crop(patch_area).astype(int)
            changed = int((np.abs(before - after).max(axis=2) > 30).sum())
            if changed >= 150:
                # Reward popup can lag ~0.5s behind the button turning grey.
                for _ in self.loop(timeout=1.5):
                    if self._reward_popup_appear():
                        self._dismiss_reward_popup()
                        break
                return True
        return False

    def twilight_claim_rewards(self):
        """
        Open 超空間的產物, claim every visible purple ↓ row (scrolling to bottom),
        and close the modal.

        Returns:
            int: Number of reward rows claimed.
        """
        # Open modal (check TWILIGHT_REWARD_TITLE before ui_additional so CHECKIN_CLOSE never fires).
        opened = False
        press = Timer(2)
        for _ in self.loop(timeout=15):
            if self.appear(TWILIGHT_REWARD_TITLE, offset=(20, 20)):
                opened = True
                break
            if self.ui_additional():
                continue
            if self.appear(TWILIGHT_MAP_TITLE, offset=(20, 20)) and press.reached():
                press.reset()
                self.device.click_record_clear()
                logger.info('Open 超空間的產物 reward modal')
                self.tap_point(*TWILIGHT_REWARD_BTN, name='CHAOSZERO_TWILIGHT_REWARD_BTN')
        if not opened:
            logger.warning('Can not open the 超空間的產物 reward modal')
            return 0

        self.wait_until_still(TWILIGHT_REWARD_COL_AREA, timeout=2)
        claimed = 0
        stuck_counts = {}
        scrolls = 0

        while claimed < TWILIGHT_REWARD_MAX_CLAIMS:
            if self._reward_popup_appear():
                self._dismiss_reward_popup()
                continue
            if not self.wait_until_appear(TWILIGHT_REWARD_TITLE, offset=(20, 20), timeout=3):
                logger.warning('超空間的產物 closed unexpectedly while claiming')
                break

            targets = [pt for pt in self.twilight_reward_claim_points()
                       if stuck_counts.get(pt[1] // 20, 0) < 2]
            if targets:
                tx, ty = targets[0]
                if self._claim_reward_row(tx, ty):
                    claimed += 1
                    logger.info(f'Claimed twilight reward #{claimed} at ({tx}, {ty})')
                    stuck_counts.pop(ty // 20, None)
                else:
                    bucket = ty // 20
                    stuck_counts[bucket] = stuck_counts.get(bucket, 0) + 1
                    logger.warning(f'Reward row at y={ty} did not react ({stuck_counts[bucket]}/2)')
                continue

            if scrolls >= TWILIGHT_REWARD_MAX_SCROLLS:
                break
            scrolls += 1
            before = self.image_crop(TWILIGHT_REWARD_LIST_STRIP).astype(int)
            self.device.click_record_clear()
            self.device.drag((750, 560), (750, 200),
                             point_random=(0, 0, 0, 0), hold_duration=0.3)
            self.wait_until_still(TWILIGHT_REWARD_LIST_STRIP, timeout=2)
            after = self.image_crop(TWILIGHT_REWARD_LIST_STRIP).astype(int)
            changed = int((np.abs(before - after).max(axis=2) > 30).sum())
            if changed < 200:
                logger.info('Reached the bottom of 超空間的產物')
                break
            stuck_counts.clear()

        # Close modal back to map.
        press = Timer(2)
        for _ in self.loop(timeout=15):
            if self._reward_popup_appear():
                self._dismiss_reward_popup()
                continue
            if self.appear(TWILIGHT_REWARD_TITLE, offset=(20, 20)):
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.tap_point(*TWILIGHT_REWARD_CLOSE_POINT, name='CHAOSZERO_TWILIGHT_REWARD_CLOSE')
                continue
            if self.appear(TWILIGHT_MAP_TITLE, offset=(20, 20)):
                break
        else:
            logger.warning('The 超空間的產物 modal did not close cleanly')

        logger.info(f'Twilight rewards claimed: {claimed}')
        return claimed

    # ------------------------------------------------------------------ 主入口

    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('卡厄思次元黄昏', level=1)

        if not self.ui_page_appear(page_main):  # alas-lint: allow - bounded exit back to lobby before entering
            self.twilight_quit()

        if not self.twilight_open():
            self.twilight_quit()
            self.config.task_delay(minute=15)
            return

        reset_at = self.twilight_reset_target()
        fought = 0
        finished = False

        for _ in range(len(TWILIGHT_NODES)):
            node = None
            for _ in self.loop(timeout=5):
                node = self.twilight_pick_node()
                if node is not None:
                    break
            if node == 'done':
                logger.info('All 8 Dimensional Twilight stages are cleared')
                finished = True
                break
            if node is None:
                logger.warning('Cannot recognize any active node on the 次元黃昏 map')
                break

            stage, _, _, first_star_box, _ = node
            logger.hr(f'Twilight stage {stage}', level=2)
            if not self.twilight_open_stage(node):
                self.twilight_return_to_map()
                break
            if not self.twilight_enter_save_config():
                self.twilight_return_to_map()
                break

            outcome = self.twilight_fight_once()
            if outcome == 'not_started':
                logger.warning(f'Stage {stage} did not start, retry in 15 minutes')
                self.twilight_return_to_map()
                break

            if not self.twilight_return_to_map():
                logger.warning('Cannot return to the 次元黃昏 map after battle')
                if outcome == 'defeat':
                    finished = True
                break

            if outcome == 'defeat':
                logger.info(f'Defeated on stage {stage}, stop and claim rewards')
                finished = True
                break

            if not self.twilight_node_cleared(first_star_box):
                logger.info(f'Stage {stage} still has 0 stars after battle, treat as defeat')
                finished = True
                break

            fought += 1
            logger.info(f'Stage {stage} cleared (total cleared this run: {fought})')

        if self.appear(TWILIGHT_MAP_TITLE, offset=(20, 20)) \
                and (self.twilight_reward_red_dot() or fought > 0):
            self.twilight_claim_rewards()

        self.twilight_quit()
        if finished:
            logger.info(f'Twilight finished, next run after {reset_at:%Y-%m-%d %H:%M:%S}')
            self.config.task_delay(target=reset_at)
        else:
            logger.warning('Twilight did not finish cleanly, retry in 15 minutes')
            self.config.task_delay(minute=15)
