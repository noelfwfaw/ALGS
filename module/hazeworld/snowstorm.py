"""苍雾世界限时活动「风雪薄明」（扫荡试炼关卡 + 领取预案笔记奖励）。"""

import re

import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.exception import GameStuckError
from module.hazeworld.assets import (BACK_ARROW, CORE_DIALOG_MAX,
                                     CORE_DIALOG_PLUS, CORE_DIALOG_START,
                                     CORE_DIALOG_TITLE, CORE_RESULT_CONFIRM,
                                     E_1_1, SNOW_ACTIVITY_TAB,
                                     SNOW_BTN_NOTES, SNOW_BTN_RUINS,
                                     SNOW_BTN_SWEEP, SNOW_DIFF_EASY,
                                     SNOW_DIFF_HARD, SNOW_DIFF_HELL,
                                     SNOW_DIFF_NIGHTMARE, SNOW_DIFF_NORMAL,
                                     SNOW_ENTER_BTN, SNOW_TASK_CLAIM_ALL,
                                     SNOW_TASK_TAB_ACH)
from module.hazeworld.core import (CORE_INTERVAL, COUNT_INTERVAL,
                                   DIALOG_SETTLE, MAX_INTERVAL, SETTLE_START,
                                   SETTLE_TIMEOUT, STAMINA_READS, SWEEP_TRIES)
from module.hazeworld.hazeworld_ui import (HazeworldUI, SIDEBAR_OFFSET,
                                           page_main, page_snow_hub,
                                           page_snow_task, page_snow_trial)
from module.logger import logger
from module.ocr.ocr import DigitCounter, Ocr

# Config value -> difficulty button on the 「废墟上的方阵 / 试炼章节」 page.
SNOW_DIFFICULTIES = {
    'Easy': SNOW_DIFF_EASY,
    'Normal': SNOW_DIFF_NORMAL,
    'Hard': SNOW_DIFF_HARD,
    'Nightmare': SNOW_DIFF_NIGHTMARE,
    'Hell': SNOW_DIFF_HELL,
}

# Stamina bar on the trial stage list page (`68/261`).
SNOW_STAMINA = DigitCounter(  # alas-lint: allow - OCR region without template
    Button(area=(1110, 18, 1210, 50), color=(), button=(1110, 18, 1210, 50),
           name='SNOW_STAMINA'),
    letter=(240, 240, 240),
    threshold=128,
)

# Stamina / cost ratio printed on the white 「开始」 button (`68/25`).
SNOW_DETAIL_COST = Ocr(
    Button(area=(985, 558, 1075, 598), color=(), button=(985, 558, 1075, 598),  # alas-lint: allow - OCR region without template
           name='SNOW_DETAIL_COST'),
    lang='azur_lane',
    letter=(30, 30, 30),
    threshold=128,
    name='SNOW_DETAIL_COST',
)

# Fallback red-number check inside the sweep dialog when OCR cannot read cost.
SWEEP_STAMINA_AREA = (740, 410, 790, 445)
SWEEP_STAMINA_RED = 0.05
SNOW_DIALOG_CLOSE_TAP = Button(  # alas-lint: allow - blank backdrop beside sweep dialog, no button template
    area=(80, 340, 120, 380), color=(0, 0, 0),
    button=(100, 360, 100, 360), name='SNOW_DIALOG_CLOSE_TAP',
)

# Active blue styling checks on 「活动任务」(预案笔记).
SNOW_ACH_TAB_AREA = (1055, 12, 1245, 52)
SNOW_CLAIM_BTN_AREA = (1045, 634, 1225, 672)
SNOW_BLUE_MIN_RATIO = 0.20

SNOW_ACTIVITY_TAB_OFFSET = (24, 260)


def _blue_ratio(image):
    """Return the fraction of blue pixels in an RGB crop."""
    arr = image.astype(int)
    blue = (arr[:, :, 2] - arr[:, :, 0] > 40) & (arr[:, :, 2] > 120)
    return float(np.count_nonzero(blue)) / blue.size


class HazeworldSnowstorm(HazeworldUI):
    """
    Sweep a cleared difficulty in 「风雪薄明 / 废墟上的方阵」 and claim 「预案笔记」.

    Shares the 12-hour stamina schedule and Command Room stamina-pull mechanism
    with `HazeworldCore` (priority is given to `HazeworldCore` when both run).

    Pages:
        in: page_main
        out: page_main
    """

    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('苍雾活动·风雪薄明', level=1)
        self.ui_goto_main()

        if not self.snow_open_hub():
            logger.info('风雪薄明活动入口未出现，跳过本次任务')
            self.ui_goto_main()
            self.config.task_delay(server_update=True)
            return

        self.snow_sweep_trial()
        self.snow_claim_notes()

        self.ui_goto_main()
        self.snow_delay()

    def snow_delay(self):
        """Run again half a day later, matching `HazeworldCore`."""
        self.config.task_delay(server_update=True, minute=CORE_INTERVAL)

    def snow_open_hub(self):
        """
        Enter 「风雪薄明」 event hub from `page_main`.

        Returns:
            bool: False if the event tab did not show up (ended / absent).
        """
        miss_timer = Timer(8).start()
        for _ in self.loop(timeout=25):
            if not self.ui_wait_loading():
                raise GameStuckError('Snowstorm entry did not finish loading')
            if self.ui_additional():
                miss_timer.reset()
                continue
            if self.appear(SNOW_BTN_RUINS, offset=(20, 20)):
                return True
            if self.appear_then_click(SNOW_ENTER_BTN, offset=(20, 20), interval=2):
                miss_timer.reset()
                continue
            if self.appear_then_click(SNOW_ACTIVITY_TAB, offset=SNOW_ACTIVITY_TAB_OFFSET, interval=2):
                miss_timer.reset()
                continue
            if self.ui_page_appear(page_main):
                miss_timer.reset()
                self.appear_then_click(E_1_1, offset=SIDEBAR_OFFSET, interval=2)
                continue
            if self.appear(BACK_ARROW, offset=(20, 20)) and miss_timer.reached():
                logger.warning('Activity center opened without 风雪薄明 tab')
                self.device.click(BACK_ARROW)
                return False

        logger.warning('Timed out entering 风雪薄明')
        return False

    def snow_read_page_stamina(self):
        """Read stamina from the top-right bar on `page_snow_trial`."""
        left, _, total = SNOW_STAMINA.ocr(self.device.image)
        if total <= 0:
            return None
        return left

    def snow_ocr_detail_stamina(self):
        """Read `(current, cost)` from the 「开始 XX/YY」 button on `page_snow_detail`."""
        text = str(SNOW_DETAIL_COST.ocr(self.device.image))
        match = re.search(r'(\d+)\s*/\s*(\d+)', text)
        if not match:
            return None, None
        return int(match.group(1)), int(match.group(2))

    def snow_detail_stamina(self, fallback=None):
        """Read `(current, cost)` with retry; take the higher reading if truncated."""
        current, cost = None, None
        for _ in range(STAMINA_READS):
            left, price = self.snow_ocr_detail_stamina()
            if left is not None and (current is None or left > current):
                current, cost = left, price
            if current is not None and cost is not None and current >= cost:
                break
            self.device.screenshot()
        if current is None and fallback is not None:
            current = fallback
        return current, cost

    def snow_run_count(self, current=None, cost=None):
        """Compute sweep count clamped by remaining stamina; None if < 1 run."""
        if current is None or cost is None or cost <= 0:
            logger.warning('Cannot read Snowstorm stamina or cost, sweep anyway')
            return int(self.config.HazeworldSnowstorm_SweepCount)
        runs = current // cost
        if runs <= 0:
            logger.info(f'风雪薄明体力不足，跳过扫荡：{current} / {cost}')
            return None
        logger.info(f'风雪薄明体力 {current}，单次消耗 {cost}，最多可扫荡 {runs} 次')
        count = int(self.config.HazeworldSnowstorm_SweepCount)
        if count <= 0:
            return 0
        if count > runs:
            logger.info(f'配置扫荡次数 {count} 超出体力上限，改为扫荡 {runs} 次')
            return runs
        return count

    def _sweep_stamina_short(self):
        """Check whether the sweep dialog painted remaining stamina red."""
        image = self.image_crop(SWEEP_STAMINA_AREA).astype(int)
        r, g, b = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        red = (r > 140) & (r - g > 60) & (r - b > 60) & (g < 150)
        return float(np.count_nonzero(red)) / r.size > SWEEP_STAMINA_RED

    def snow_select_difficulty(self):
        """Open 「废墟上的方阵」 and select the configured difficulty."""
        self.ui_goto(page_snow_trial)
        self.ui_wait_loading()
        fallback = self.snow_read_page_stamina()

        diff = getattr(self.config, 'HazeworldSnowstorm_Difficulty', 'Hell')
        button = SNOW_DIFFICULTIES.get(diff, SNOW_DIFF_HELL)
        logger.hr(f'废墟上的方阵 · {diff}', level=2)

        for _ in self.loop(timeout=12):
            if self.handle_joint_raid():
                continue
            if self.appear(SNOW_BTN_SWEEP, offset=(20, 20)):
                return fallback
            self.appear_then_click(button, offset=(20, 20), interval=2)

        logger.warning(f'Selected difficulty {diff} did not open sweep button (not unlocked/cleared?)')
        return fallback

    def snow_sweep_all(self, fallback_stamina=None):
        """Sweep the opened difficulty stage up to `SWEEP_TRIES` passes."""
        for _ in range(SWEEP_TRIES):
            if self.appear(SNOW_BTN_SWEEP, offset=(20, 20)):
                before, cost = self.snow_detail_stamina(fallback=fallback_stamina)
                count = self.snow_run_count(before, cost)
                if count is None:
                    return False

                result = self.snow_sweep_start(count)
                if result == 'short':
                    logger.info('风雪薄明扫荡弹窗提示体力不足，停止扫荡')
                    return False
                if result != 'started':
                    return False
                if not self.snow_sweep_wait():
                    return False

                if before is None or cost is None or cost <= 0:
                    return True
                after, _ = self.snow_detail_stamina()
                fallback_stamina = after
                if after is None:
                    return True
                spent = before - after
                expect = count * cost if count else (before // cost) * cost
                logger.info(f'风雪薄明体力变化：{before} -> {after}（消耗 {spent}，预期 {expect}）')
                if spent >= expect - cost + 1:
                    return True
                logger.warning('实际消耗体力低于预期，补扫剩余次数')
            else:
                return False
        return True

    def snow_sweep_start(self, count):
        """Open sweep dialog, pick MAX or `+`, and start sweeping."""
        timeout = Timer(15).start()
        interval = Timer(COUNT_INTERVAL)
        clicked = 0
        prepared = False
        settle = Timer(DIALOG_SETTLE)

        for _ in self.loop(timeout=30):
            if self.handle_joint_raid():
                continue
            if self.appear(CORE_DIALOG_TITLE, offset=(20, 20)):
                if not prepared:
                    settle.start()
                    if not settle.reached():
                        continue
                    if count == 0:
                        logger.info('风雪薄明扫荡：点 MAX 拉满次数')
                        self.device.click(CORE_DIALOG_MAX)
                        prepared = True
                        interval = Timer(MAX_INTERVAL).start()
                        continue
                    if clicked < count - 1:
                        if interval.reached():
                            self.device.click(CORE_DIALOG_PLUS)
                            clicked += 1
                            interval.reset()
                        continue
                    logger.info(f'风雪薄明扫荡：{count} 次')
                    prepared = True
                    interval.reset()
                    continue

                if not interval.reached():
                    continue
                if self._sweep_stamina_short():
                    self.device.click(SNOW_DIALOG_CLOSE_TAP)  # alas-lint: allow - blank backdrop beside sweep dialog closes it on insufficient stamina
                    self.wait_until_disappear(CORE_DIALOG_TITLE, offset=(20, 20), timeout=5)
                    return 'short'
                if self.appear(CORE_DIALOG_START, offset=(20, 20)):
                    self.device.click(CORE_DIALOG_START)
                    return 'started'
                continue

            if self.appear_then_click(SNOW_BTN_SWEEP, offset=(20, 20), interval=2):
                timeout.reset()
                continue
            if timeout.reached():
                logger.warning('未弹出扫荡窗口（该难度可能尚未通关或体力不足）')
                return 'failed'

        return 'failed'

    def snow_sweep_wait(self):
        """Wait out sweep settlement animation and press `确认`."""
        logger.hr('扫荡结算', level=2)
        timeout = Timer(SETTLE_TIMEOUT).start()
        start = Timer(SETTLE_START).start()

        while 1:
            self.device.screenshot()
            self.device.stuck_record_clear()

            if self.handle_joint_raid():
                continue
            if self.appear(CORE_RESULT_CONFIRM, offset=(20, 20)):
                self.device.click(CORE_RESULT_CONFIRM)
                self.wait_until_disappear(CORE_RESULT_CONFIRM, offset=(20, 20), timeout=5, settle=2)
                self.handle_joint_raid()
                logger.info('风雪薄明扫荡结算完成')
                return True
            if start.reached() and self.appear(SNOW_BTN_SWEEP, offset=(20, 20)):
                logger.warning('风雪薄明未进入扫荡结算（可能体力不足）')
                return False
            if timeout.reached():
                raise GameStuckError('Snowstorm sweep settlement did not finish')

    def snow_sweep_trial(self):
        """Navigate to 「废墟上的方阵」 and sweep the configured difficulty."""
        fallback = self.snow_select_difficulty()
        if self.appear(SNOW_BTN_SWEEP, offset=(20, 20)):
            self.snow_sweep_all(fallback_stamina=fallback)

    def _claim_current_task_tab(self, tab_name):
        """Click 「一键领取」 while active blue and dismiss the reward popup."""
        if _blue_ratio(self.image_crop(SNOW_CLAIM_BTN_AREA)) < SNOW_BLUE_MIN_RATIO:
            logger.info(f'预案笔记[{tab_name}]无可领取奖励')
            return False

        if self.appear(SNOW_TASK_CLAIM_ALL, offset=(20, 20)):
            logger.info(f'预案笔记[{tab_name}]：一键领取')
            self.device.click(SNOW_TASK_CLAIM_ALL)
        else:
            return False

        reward_seen = False
        timeout = Timer(12).start()
        wait_timer = Timer(4).start()
        while not timeout.reached():
            self.device.screenshot()
            if self.handle_reward():
                reward_seen = True
                wait_timer.reset()
                continue
            if reward_seen:
                self.wait_until_still(SNOW_CLAIM_BTN_AREA, timeout=2)
                return True
            if wait_timer.reached():
                return True
        return True

    def snow_claim_notes(self):
        """Enter 「预案笔记」 and claim both 「每日任务」 and 「成就任务」."""
        logger.hr('预案笔记（每日任务 & 成就任务）', level=2)
        self.ui_goto(page_snow_hub)
        self.ui_goto(page_snow_task)
        self.ui_wait_loading()

        self._claim_current_task_tab('每日任务')

        switched = False
        for _ in self.loop(timeout=8):
            if self.handle_reward():
                continue
            if _blue_ratio(self.image_crop(SNOW_ACH_TAB_AREA)) >= SNOW_BLUE_MIN_RATIO:
                switched = True
                break
            self.appear_then_click(SNOW_TASK_TAB_ACH, offset=(20, 20), interval=2)

        if switched:
            self.wait_until_still(SNOW_CLAIM_BTN_AREA, timeout=2)
            self._claim_current_task_tab('成就任务')
        else:
            logger.warning('未能切换到预案笔记「成就任务」页签')
