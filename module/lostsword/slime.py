"""Lost Sword slime race (史莱姆竞速) task."""

import numpy as np

from module.base.timer import Timer
from module.base.utils import crop
from module.exception import TaskFailed
from module.logger import logger
from module.lostsword.assets import (AFFECTION_TAP,
                                     REWARD_POPUP_TITLE, SLIME_BET_CLOSE,
                                     SLIME_BET_CONFIRM_OK,
                                     SLIME_BET_CONFIRM_TITLE,
                                     SLIME_BET_ROW1_MAX, SLIME_BET_SELECT,
                                     SLIME_BET_TITLE, SLIME_EXIT_BTN,
                                     SLIME_GUIDE_TAG, SLIME_RACE_TALK,
                                     SLIME_RESULT_CLOSE, SLIME_RESULT_TITLE,
                                     SLIME_VILLAGE_OPTION,
                                     SLIME_WEEKLY_DONE,
                                     VILLAGE_BTN_TALK)
from module.lostsword.lostsword_ui import LostswordUI, page_village
from module.ocr.ocr import Ocr

SLIME_VILLAGE_WALL_AREA = (120, 60, 950, 220)
SLIME_WALK_START = (420, 420)
SLIME_WALK_END = (180, 420)
SLIME_WALK_HOLD = 2.0
SLIME_WALK_MAX_DRAGS = 12
SLIME_WALL_STOP_DIFF = 3.0

SLIME_BET_TICKETS_AREA = (1050, 46, 1135, 80)
SLIME_BET_ROW1_AMOUNT_AREA = (520, 222, 700, 260)
SLIME_STATUS_AREA = (575, 20, 705, 58)
SLIME_OCR_LETTER = (235, 230, 220)
# The selected stake is drawn in gold, not the near-white of the ticket count.
SLIME_BET_AMOUNT_LETTER = (229, 203, 96)
SLIME_OCR_THRESHOLD = 128

SLIME_OPEN_BET_TIMEOUT = 180
SLIME_RACE_WAIT_TIMEOUT = 900
SLIME_DIALOGUE_AREA = (40, 600, 600, 645)
SLIME_WEEKLY_DONE_KEYWORDS = ('用光', '下周', '额度')


class LostswordSlime(LostswordUI):
    """Walk left to the slime race guide, bet cheer tickets, wait race end, exit to lobby."""

    @classmethod
    def slime_ocr(cls, image, area, alphabet=None, letter=None):
        """OCR one text/digit strip inside the slime stadium screens."""
        ocr = Ocr([], lang='cnocr', letter=letter or SLIME_OCR_LETTER,
                  threshold=SLIME_OCR_THRESHOLD, alphabet=alphabet)
        ocr.SHOW_LOG = False
        res = ocr.ocr([crop(image, np.array(area))], direct_ocr=True)
        return res[0] if res else ''

    @classmethod
    def slime_read_int(cls, image, area, letter=None):
        """Read integer ticket count or selected stake from `area`, or `None`."""
        text = cls.slime_ocr(image, area, alphabet='0123456789', letter=letter)
        digits = ''.join(ch for ch in (text or '') if ch.isdigit())
        return int(digits) if digits else None

    @classmethod
    def slime_read_status(cls, image):
        """Read the top stadium phase banner (`投注中` / `结果公布`)."""
        return cls.slime_ocr(image, SLIME_STATUS_AREA).strip()

    def slime_walk_left(self):
        """Hold-drag a blank left area to walk towards the left village wall."""
        before = self.image_crop(SLIME_VILLAGE_WALL_AREA, copy=True).astype(np.int16)
        self.device.drag(
            SLIME_WALK_START, SLIME_WALK_END,
            point_random=(-8, -8, 8, 8),
            hold_duration=SLIME_WALK_HOLD,
            name='SLIME_WALK_LEFT',
        )
        self.device.screenshot()
        after = self.image_crop(SLIME_VILLAGE_WALL_AREA, copy=True).astype(np.int16)
        return float(np.abs(after - before).mean())

    def slime_reach_guide(self):
        """Walk left repeatedly until hitting the left air wall next to the race guide."""
        still_count = 0
        for _ in range(SLIME_WALK_MAX_DRAGS):
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            if self.appear(SLIME_EXIT_BTN, offset=30):
                return True
            diff = self.slime_walk_left()
            still_count = still_count + 1 if diff < SLIME_WALL_STOP_DIFF else 0
            if (self.appear(SLIME_GUIDE_TAG, offset=(80, 40)) and diff < SLIME_WALL_STOP_DIFF) or still_count >= 2:
                logger.info('[Slime] reached left air wall')
                return True
        return False

    def slime_enter_race(self):
        """Walk to the air wall and tap the village talk button to enter the race stadium."""
        if not self.slime_reach_guide():
            return False
        for attempt in range(2):
            for _ in self.loop(timeout=12):
                self.device.stuck_record_clear()
                if self.appear(SLIME_EXIT_BTN, offset=30) or self.appear(SLIME_BET_TITLE, offset=30):
                    logger.info('[Slime] entered slime race stadium')
                    return True
                if self.ui_additional():
                    continue
                if self.appear(SLIME_VILLAGE_OPTION, offset=(120, 40)):
                    if self.appear_then_click(SLIME_VILLAGE_OPTION, offset=(120, 40), interval=2):
                        logger.info('[Slime] select 史莱姆竞速 option')
                    continue
                if self.appear_then_click(VILLAGE_BTN_TALK, offset=30, interval=2):
                    continue
            if attempt == 0:
                self.slime_walk_left()
        return False

    def _slime_dismiss_dialogue(self, timeout=8):
        """Tap through NPC dialogue overlay until back at the slime stadium or bet panel."""
        self.interval_clear(AFFECTION_TAP)
        for _ in self.loop(timeout=timeout):
            self.device.stuck_record_clear()
            if self.appear(SLIME_EXIT_BTN, offset=30) or self.appear(SLIME_BET_TITLE, offset=30):
                return True
            if self.appear(SLIME_WEEKLY_DONE, offset=30) or self.appear(AFFECTION_TAP, offset=30):
                self.appear_then_click(AFFECTION_TAP, offset=30, interval=1.5)
                continue
        return False

    def _slime_read_weekly_done_dialogue(self, timeout=2.5):
        """
        Wait for dialogue typewriter text to settle and check if weekly quota is exhausted.

        Does not click `AFFECTION_TAP` while waiting so slow typewriter animation has
        time to render the text before advancing or dismissing the dialogue.
        """
        last_line = ''
        for _ in self.loop(timeout=timeout):
            self.device.stuck_record_clear()
            if self.appear(SLIME_EXIT_BTN, offset=30) or self.appear(SLIME_BET_TITLE, offset=30):
                return False
            if self.appear(SLIME_WEEKLY_DONE, offset=30):
                logger.info('[Slime] weekly quota exhausted dialogue matched')
                return True
            line = self.slime_ocr(self.device.image, SLIME_DIALOGUE_AREA)
            if line:
                last_line = line
            if any(kw in line for kw in SLIME_WEEKLY_DONE_KEYWORDS):
                logger.info(f'[Slime] weekly quota exhausted dialogue ({line})')
                return True
        if last_line:
            logger.info(f'[Slime] dialogue text did not match weekly done: {last_line}')
        return False

    def slime_open_bet_dialog(self, timeout=SLIME_OPEN_BET_TIMEOUT):
        """Open the cheer selection dialog via the stadium talk icon."""
        self.interval_clear(AFFECTION_TAP)
        timer = Timer(timeout).start()
        for _ in self.loop():
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            if self.appear(SLIME_BET_TITLE, offset=30):
                return self.wait_overlay_settle(SLIME_BET_TITLE)
            if self.appear(SLIME_WEEKLY_DONE, offset=30):
                logger.info('[Slime] weekly quota exhausted dialogue detected')
                self._slime_dismiss_dialogue()
                return 'weekly_done'
            if self.appear(AFFECTION_TAP, offset=30):
                if self._slime_read_weekly_done_dialogue():
                    self._slime_dismiss_dialogue()
                    return 'weekly_done'
                self.appear_then_click(AFFECTION_TAP, offset=30, interval=1.5)
                continue
            if self.appear(REWARD_POPUP_TITLE, offset=30):
                self.handle_reward_popup()
                continue
            if self.appear_then_click(SLIME_RESULT_CLOSE, offset=30, interval=2):
                continue
            if self.appear(SLIME_RESULT_TITLE, offset=30):
                continue
            if self.appear_then_click(SLIME_RACE_TALK, offset=30, interval=3):
                continue
            if timer.reached():
                logger.warning('[Slime] timed out opening cheer selection dialog')
                return False

    def _slime_close_bet_dialog(self, timeout=8):
        for _ in self.loop(timeout=timeout):
            self.device.stuck_record_clear()
            if self.appear(SLIME_BET_TITLE, offset=30):
                self.appear_then_click(SLIME_BET_CLOSE, offset=30, interval=2)
                continue
            if self.appear(SLIME_EXIT_BTN, offset=30):
                return self.wait_overlay_gone(SLIME_BET_TITLE, timeout=timeout)
        return False

    def _slime_select_row1_max(self, timeout=6):
        timer = Timer(timeout).start()
        for _ in self.loop():
            self.device.stuck_record_clear()
            amount = self.slime_read_int(
                self.device.image, SLIME_BET_ROW1_AMOUNT_AREA,
                letter=SLIME_BET_AMOUNT_LETTER,
            )
            if amount is not None and amount > 0:
                return True
            if timer.reached():
                return False
            self.appear_then_click(SLIME_BET_ROW1_MAX, offset=30, interval=1.5)

    def _slime_confirm_bet(self, timeout=10):
        select_timer = Timer(timeout).start()
        for _ in self.loop():
            self.device.stuck_record_clear()
            if self.appear(SLIME_BET_CONFIRM_TITLE, offset=30):
                if not self.wait_overlay_settle(SLIME_BET_CONFIRM_TITLE):
                    return False
                break
            if select_timer.reached():
                return False
            self.appear_then_click(SLIME_BET_SELECT, offset=30, interval=2)

        confirm_timer = Timer(timeout).start()
        for _ in self.loop():
            self.device.stuck_record_clear()
            if self.appear(SLIME_BET_CONFIRM_OK, offset=30):
                self.appear_then_click(SLIME_BET_CONFIRM_OK, offset=30, interval=2)
                if confirm_timer.reached():
                    return False
                continue
            if self.appear(SLIME_BET_CLOSE, offset=30):
                if confirm_timer.reached():
                    return False
                continue
            if self.appear(SLIME_EXIT_BTN, offset=30):
                return self.wait_overlay_gone(SLIME_BET_TITLE, timeout=timeout)
            if confirm_timer.reached():
                return False

    def slime_place_bet(self):
        """Open cheer dialog and bet all tickets on slime #1; return `'betted'`, `'no_tickets'`, or `'weekly_done'`."""
        opened = self.slime_open_bet_dialog()
        if opened == 'weekly_done':
            return 'weekly_done'
        if not opened:
            self.slime_fail('[Slime] could not open cheer selection dialog')
        tickets = self.slime_read_int(self.device.image, SLIME_BET_TICKETS_AREA)
        logger.info(f'[Slime] available cheer tickets: {tickets}')
        if tickets == 0:
            self._slime_close_bet_dialog()
            return 'no_tickets'
        if not self._slime_select_row1_max():
            logger.info('[Slime] no cheer tickets could be allocated, skip betting')
            self._slime_close_bet_dialog()
            return 'no_tickets'
        if not self._slime_confirm_bet():
            self.slime_fail('[Slime] could not confirm cheer selection')
        logger.info('[Slime] bet placed on slime #1')
        return 'betted'

    def slime_wait_race_finish(self, timeout=SLIME_RACE_WAIT_TIMEOUT):
        """Wait for the race countdown and race itself to finish and clear its reward popups."""
        timer = Timer(timeout).start()
        min_wait = Timer(10).start()
        seen_reward = False
        seen_result = False
        announce_timer = None
        for _ in self.loop():
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            if self.appear(REWARD_POPUP_TITLE, offset=30):
                self.handle_reward_popup()
                seen_reward = True
                continue
            if self.appear(SLIME_RESULT_TITLE, offset=30):
                seen_result = True
                self.appear_then_click(SLIME_RESULT_CLOSE, offset=30, interval=2)
                continue
            if (seen_reward or seen_result) and self.appear(SLIME_EXIT_BTN, offset=30):
                if self.wait_overlay_settle(SLIME_EXIT_BTN, timeout=5):
                    logger.info('[Slime] race finished and popups dismissed')
                    return True
            if min_wait.reached() and self.appear(SLIME_EXIT_BTN, offset=30):
                if '结果' in self.slime_read_status(self.device.image):
                    if announce_timer is None:
                        announce_timer = Timer(5).start()
                    elif announce_timer.reached():
                        logger.info('[Slime] race result announced, ready to exit')
                        return True
            if timer.reached():
                logger.warning('[Slime] timed out waiting for race finish')
                return False

    def slime_fail(self, message):
        """Postpone failed slime race run without marking success."""
        logger.warning(message)
        self.config.task_delay(success=False)
        raise TaskFailed(message)

    def run(self):
        """
        Pages:
            in: any
            out: page_main
        """
        logger.hr('Slime race', level=2)
        self.ui_ensure(page_village)
        if not self.slime_enter_race():
            self.slime_fail('[Slime] could not enter slime race stadium')
        result = self.slime_place_bet()
        if result == 'betted':
            if not self.slime_wait_race_finish():
                self.slime_fail('[Slime] slime race did not finish in time')
        self.ui_goto_main()
        self.delay_next_week(label='Slime race next reset')
