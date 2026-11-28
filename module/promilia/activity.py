"""Promilia daily and weekly activity reward claiming."""

import cv2
import numpy as np

from module.base.button import Button
from module.base.utils import crop
from module.exception import TaskFailed
from module.logger import logger
from module.promilia.assets import (ACTIVITY_BOX_100, ACTIVITY_BOX_20,
                                     ACTIVITY_BOX_40, ACTIVITY_BOX_60,
                                     ACTIVITY_BOX_80, ACTIVITY_CLOSE,
                                     ACTIVITY_DAILY_ACTIVE, ACTIVITY_DAILY_TAB,
                                     ACTIVITY_TASK_CLAIM,
                                     ACTIVITY_TASK_ONGOING, ACTIVITY_TASK_UPDATED,
                                     ACTIVITY_WEEKLY_ACTIVE)
from module.promilia.page import page_activity, page_main
from module.promilia.promilia_ui import PromiliaUI


ACTIVITY_OFFSET = (20, 20)
ACTIVITY_TIMEOUT = 15
ACTIVITY_EMPTY_FRAMES = 5
ACTIVITY_CLICK_INTERVAL = 1
ACTIVITY_TASK_COLUMN = (1095, 140, 1200, 570)
ACTIVITY_TASK_SIMILARITY = 0.85
ACTIVITY_TASK_ONGOING_SIMILARITY = 0.92
ACTIVITY_TASK_STATE_MARGIN = 0.15
ACTIVITY_BOX_RED_MIN = 8
ACTIVITY_BOXES = (
    (ACTIVITY_BOX_20, (442, 608, 466, 638)),
    (ACTIVITY_BOX_40, (617, 608, 641, 638)),
    (ACTIVITY_BOX_60, (792, 608, 816, 638)),
    (ACTIVITY_BOX_80, (967, 608, 991, 638)),
    (ACTIVITY_BOX_100, (1142, 608, 1166, 638)),
)


class PromiliaActivity(PromiliaUI):
    """
    Claim daily points and boxes, then weekly points and boxes.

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
        self.ui_ensure(page_main)
        self.activity_claim()
        self.config.task_delay(server_update=True)

    def activity_claim(self):
        """Open activity, claim both tabs without scrolling, then close it."""
        logger.hr('Daily activity', level=2)
        self.ui_ensure(page_activity)
        self.activity_ensure_daily()
        self.activity_claim_points()
        self.activity_claim_boxes()
        self.activity_ensure_weekly()
        self.activity_claim_points(weekly=True)
        self.activity_claim_boxes(weekly=True)
        self.activity_close()

    def activity_ensure_daily(self, timeout=ACTIVITY_TIMEOUT):
        """Select the daily tab and wait until its selected state is visible."""
        for _ in self.loop(timeout=timeout):
            if self.appear(ACTIVITY_DAILY_ACTIVE, offset=ACTIVITY_OFFSET):
                return True
            if self.appear(ACTIVITY_WEEKLY_ACTIVE, offset=ACTIVITY_OFFSET):
                self.appear_then_click(ACTIVITY_DAILY_TAB, offset=ACTIVITY_OFFSET,
                                       interval=ACTIVITY_CLICK_INTERVAL)
            if self.handle_activity_reward():
                continue
        self.activity_fail('Promilia daily activity tab was not selected')

    def activity_ensure_weekly(self, timeout=ACTIVITY_TIMEOUT):
        """Select the weekly tab using its fixed position, then verify the active template."""
        for _ in self.loop(timeout=timeout):
            if self.appear(ACTIVITY_WEEKLY_ACTIVE, offset=ACTIVITY_OFFSET):
                return True
            if self.appear(ACTIVITY_DAILY_ACTIVE, offset=ACTIVITY_OFFSET):
                timer = self.get_interval_timer('ACTIVITY_WEEKLY_TAB',
                                                interval=ACTIVITY_CLICK_INTERVAL, renew=True)
                if timer.reached():
                    # The weekly active template does not match the unselected tab.
                    self.device.click(ACTIVITY_WEEKLY_ACTIVE)
                    timer.reset()
            if self.handle_activity_reward():
                continue
        self.activity_fail('Promilia weekly activity tab was not selected')

    def activity_task_states(self):
        """Classify visible rows as 领取, 前往 or 进行中."""
        ACTIVITY_TASK_CLAIM.ensure_template()
        ACTIVITY_TASK_UPDATED.ensure_template()
        ACTIVITY_TASK_ONGOING.ensure_template()
        column = cv2.cvtColor(crop(self.device.image, ACTIVITY_TASK_COLUMN, copy=False),
                              cv2.COLOR_RGB2GRAY)
        claim_template = cv2.cvtColor(ACTIVITY_TASK_CLAIM.image, cv2.COLOR_RGB2GRAY)
        updated_template = cv2.cvtColor(ACTIVITY_TASK_UPDATED.image, cv2.COLOR_RGB2GRAY)
        ongoing_template = cv2.cvtColor(ACTIVITY_TASK_ONGOING.image, cv2.COLOR_RGB2GRAY)
        claim = cv2.matchTemplate(claim_template, column, cv2.TM_CCOEFF_NORMED)
        updated = cv2.matchTemplate(updated_template, column, cv2.TM_CCOEFF_NORMED)
        ongoing = cv2.matchTemplate(ongoing_template, column, cv2.TM_CCOEFF_NORMED)
        scores = (claim, updated, ongoing)
        score_maps = []
        for index, score in enumerate(scores):
            if index == 0:
                valid = (score > ACTIVITY_TASK_SIMILARITY) & ((score - updated) > ACTIVITY_TASK_STATE_MARGIN)
            elif index == 1:
                valid = ((score > ACTIVITY_TASK_SIMILARITY)
                         & ((score - claim) > ACTIVITY_TASK_STATE_MARGIN)
                         & ((score - ongoing) > ACTIVITY_TASK_STATE_MARGIN))
            else:
                valid = ((score > ACTIVITY_TASK_ONGOING_SIMILARITY)
                         & ((score - claim) > ACTIVITY_TASK_STATE_MARGIN)
                         & ((score - updated) > ACTIVITY_TASK_STATE_MARGIN))
            score_maps.append(np.where(valid, score, -1))

        matches = []
        height, width = ACTIVITY_TASK_CLAIM.image.shape[:2]
        for _ in range(6):
            best_value = -1
            best_state = None
            best_point = None
            for state, score in zip(('claim', 'goto', 'ongoing'), score_maps):
                _, value, _, point = cv2.minMaxLoc(score)
                if value > best_value:
                    best_value = value
                    best_state = state
                    best_point = point
            if best_state is None:
                break
            x = ACTIVITY_TASK_COLUMN[0] + best_point[0]
            y = ACTIVITY_TASK_COLUMN[1] + best_point[1]
            matches.append(((x, y, x + width, y + height), best_state))
            for score in score_maps:
                score[max(0, best_point[1] - 25):best_point[1] + 26,
                      max(0, best_point[0] - 20):best_point[0] + 21] = -1
        matches.sort(key=lambda match: match[0][1])
        return matches

    def activity_box_has_badge(self, badge):
        """Return whether the fixed milestone badge region contains red pixels."""
        patch = crop(self.device.image, badge)
        red, green, blue = patch[:, :, 0], patch[:, :, 1], patch[:, :, 2]
        marker = (red > 150) & (red > green * 1.35) & (red > blue * 1.20)
        return np.count_nonzero(marker) >= ACTIVITY_BOX_RED_MIN

    def activity_claim_points(self, timeout=ACTIVITY_TIMEOUT, weekly=False):
        """Claim every visible completed task on the selected tab."""
        selected = ACTIVITY_WEEKLY_ACTIVE if weekly else ACTIVITY_DAILY_ACTIVE
        empty = 0
        for _ in self.loop(timeout=timeout):
            if self.handle_activity_reward():
                empty = 0
                continue
            if not self.appear(selected, offset=ACTIVITY_OFFSET):  # alas-lint: allow R5 -- unknown frames reset readiness without clicking.
                empty = 0
                continue
            states = self.activity_task_states()
            claims = [area for area, state in states if state == 'claim']
            if not states:
                empty = 0
                continue
            if not claims:
                empty += 1
                if empty >= ACTIVITY_EMPTY_FRAMES:
                    return
                continue
            area = claims[0]
            button = Button(area=area, color=ACTIVITY_TASK_CLAIM.color,
                            button=area, name=ACTIVITY_TASK_CLAIM.name)
            timer = self.get_interval_timer((button.name, area[1], weekly),
                                            interval=ACTIVITY_CLICK_INTERVAL, renew=True)
            if timer.reached():
                self.device.click(button)  # alas-lint: allow R13 -- matched this frame; the outer loop verifies or retries.
                timer.reset()
            empty = 0
        self.activity_fail('Promilia activity points did not settle')

    def activity_claim_boxes(self, timeout=ACTIVITY_TIMEOUT, weekly=False):
        """Claim every lit milestone box on the selected tab."""
        selected = ACTIVITY_WEEKLY_ACTIVE if weekly else ACTIVITY_DAILY_ACTIVE
        empty = 0
        for _ in self.loop(timeout=timeout):
            if self.handle_activity_reward():
                empty = 0
                continue
            if not self.appear(selected, offset=ACTIVITY_OFFSET):  # alas-lint: allow R5 -- unknown frames reset readiness without clicking.
                empty = 0
                continue
            button = next((button for button, badge in ACTIVITY_BOXES
                           if self.activity_box_has_badge(badge)), None)
            if button is None:
                empty += 1
                if empty >= ACTIVITY_EMPTY_FRAMES:
                    return
                continue
            timer = self.get_interval_timer(button.name,
                                            interval=ACTIVITY_CLICK_INTERVAL, renew=True)
            if timer.reached():
                self.device.click(button)  # alas-lint: allow R13 -- positive badge evidence was checked in this frame.
                timer.reset()
            empty = 0
        self.activity_fail('Promilia activity boxes did not settle')

    def activity_close(self, timeout=ACTIVITY_TIMEOUT):
        """Close from either tab by position, then verify the lobby page."""
        for _ in self.loop(timeout=timeout):
            if self.is_in_main(offset=ACTIVITY_OFFSET):
                return True
            if self.handle_activity_reward():
                continue
            if (self.appear(ACTIVITY_DAILY_ACTIVE, offset=ACTIVITY_OFFSET)
                    or self.appear(ACTIVITY_WEEKLY_ACTIVE, offset=ACTIVITY_OFFSET)):
                # The close template can miss on the weekly tab's different background.
                timer = self.get_interval_timer(ACTIVITY_CLOSE.name,
                                                interval=ACTIVITY_CLICK_INTERVAL, renew=True)
                if timer.reached():
                    self.device.click(ACTIVITY_CLOSE)
                    timer.reset()
        self.activity_fail('Promilia activity page did not close')

    def activity_fail(self, message):
        """Delay the failed attempt and report it without marking success."""
        logger.warning(message)
        self.config.task_delay(success=False)
        raise TaskFailed(message)
