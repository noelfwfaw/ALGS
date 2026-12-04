import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.exception import GameStuckError, TaskFailed
from module.resonance.assets import (
    PASS_CLAIM_ALL, PASS_DAILY_SELECTED, PASS_DAILY_TAB, PASS_REWARDS_SELECTED, PASS_REWARDS_TAB,
    PASS_TASKS_SELECTED, PASS_TASKS_TAB, PASS_WEEKLY_SELECTED, PASS_WEEKLY_TAB,
)
from module.resonance.page import page_resonance_pass
from module.resonance.resonance_ui import ResonanceUI


OFFSET = (5, 5)
BOOK_AREAS = ((22, 118, 200, 190), (22, 194, 200, 265))
BOOK_SELECTED_AREAS = (
    ((22, 120, 25, 188), (24, 119, 180, 122)),
    ((22, 196, 25, 264), (24, 194, 180, 197)),
)
BOOK_EDGE_X = (26, 180)
BOOK_TOP_Y = ((117, 122), (194, 198))
BOOK_BOTTOM_Y = ((187, 191), (262, 266))
BOOK_SELECTED_DX = (-1, 0, 1, 2, 3)
BOOK_SELECTED_DY = (-1, 0, 1, 2, 3)
BOOKS = (
    Button(area=BOOK_AREAS[0], color=(), button=(46, 126, 184, 182), name='PASS_FIRST_BOOK'),
    Button(area=BOOK_AREAS[1], color=(), button=(46, 202, 184, 257), name='PASS_SECOND_BOOK'),
)  # alas-lint: allow R9: coordinate-only hitboxes; old template assets are obsolete


class ResonancePass(ResonanceUI):
    def run(self):
        self.ui_ensure(page_resonance_pass, skip_first_screenshot=False)
        available = self._detect_books()
        if not available:
            raise GameStuckError('Resonance pass books were not found')
        current = self.selected_book()
        if current is None and self._ensure_rewards_view():
            available = self._detect_books() or available
            current = self.selected_book()
        if len(available) == 1 and current is None and self.appear(PASS_REWARDS_SELECTED, offset=OFFSET):
            # Only one pass book exists on screen; click once as fallback and claim it directly.
            self.device.click(BOOKS[available[0]])
            current = available[0]
        available.sort(key=lambda index: index != current)
        for index in available:
            if index != current and not self.open_book(index):
                self.config.task_delay(success=False)
                raise TaskFailed('Resonance pass book %d could not be selected' % (index + 1))
            self.claim_book()
        self.ui_goto_main()
        self.config.task_delay(server_update=True)

    def _ensure_rewards_view(self):
        if self.appear(PASS_REWARDS_SELECTED, offset=OFFSET):
            return False
        if self.appear(PASS_TASKS_SELECTED, offset=OFFSET):
            self.select_view(PASS_REWARDS_TAB, PASS_REWARDS_SELECTED)
            return True
        if self.appear(PASS_REWARDS_SELECTED, offset=(30, 30)):
            return self.wait_until_appear(PASS_REWARDS_SELECTED, offset=OFFSET, timeout=2, skip_first_screenshot=False)
        return False

    def _detect_books(self):
        available = [index for index in range(len(BOOKS)) if self.book_available(index)]
        if available:
            return available
        if self.appear(PASS_TASKS_SELECTED, offset=OFFSET):
            self.select_view(PASS_REWARDS_TAB, PASS_REWARDS_SELECTED)
        for _ in self.loop(timeout=3, skip_first=False):
            available = [index for index in range(len(BOOKS)) if self.book_available(index)]
            if available:
                return available
        return []

    def _book_edge_ratio(self, y):
        x1, x2 = BOOK_EDGE_X
        above = self.device.image[y - 3:y, x1:x2].astype(np.int16)
        below = self.device.image[y - 1:y + 2, x1:x2].astype(np.int16)
        diff = np.max(np.abs(below - above), axis=(0, 2))
        return float(np.mean(diff > 25))

    def book_available(self, index):
        top_min, top_max = BOOK_TOP_Y[index]
        bot_min, bot_max = BOOK_BOTTOM_Y[index]
        top_ok = any(self._book_edge_ratio(y) >= 0.7 for y in range(top_min, top_max + 1))
        bot_ok = any(self._book_edge_ratio(y) >= 0.7 for y in range(bot_min, bot_max + 1))
        return top_ok and bot_ok

    def _book_selected(self, index):
        if not self.book_available(index):
            return False
        (lx1, ly1, lx2, ly2), (tx1, ty1, tx2, ty2) = BOOK_SELECTED_AREAS[index]
        left_ok = any(
            self.image_color_count((lx1 + dx, ly1, lx2 + dx, ly2), (255, 255, 255), threshold=35, count=90)
            for dx in BOOK_SELECTED_DX
        )
        if not left_ok:
            return False
        return any(
            self.image_color_count((tx1, ty1 + dy, tx2, ty2 + dy), (255, 255, 255), threshold=35, count=120)
            for dy in BOOK_SELECTED_DY
        )

    def selected_book(self):
        selected = [index for index in range(len(BOOKS)) if self._book_selected(index)]
        return selected[0] if len(selected) == 1 else None

    def open_book(self, index):
        self._ensure_rewards_view()
        if not (self.book_available(index) and self.appear(PASS_REWARDS_SELECTED, offset=OFFSET)):
            return False
        confirmed = False
        retry = Timer(2).start()
        for _ in self.loop(timeout=8, skip_first=False):
            if self.appear(PASS_REWARDS_SELECTED, offset=OFFSET) and self.selected_book() == index:
                if confirmed:
                    return True
                confirmed = True
            else:
                confirmed = False
                if self.book_available(index) and self.appear(PASS_REWARDS_SELECTED, offset=OFFSET) and retry.reached():
                    self.device.click(BOOKS[index])
                    retry.reset()
        return False

    def claim_book(self):
        self.select_view(PASS_TASKS_TAB, PASS_TASKS_SELECTED)
        for tab, selected in (
            (PASS_DAILY_TAB, PASS_DAILY_SELECTED),
            (PASS_WEEKLY_TAB, PASS_WEEKLY_SELECTED),
            (PASS_REWARDS_TAB, PASS_REWARDS_SELECTED),
        ):
            self.select_view(tab, selected)
            self.claim_view(selected)

    def select_view(self, tab, selected):
        self.ui_click(tab, selected, additional=self.handle_reward_popup, confirm_wait=0,
                      offset=OFFSET, retry_wait=2, skip_first_screenshot=True)

    def claim_view(self, selected):
        idle = Timer(1.5, count=2).start()
        for _ in self.loop(timeout=25):
            if self.handle_reward_popup():
                idle.reset()
                continue
            if self.appear(selected, offset=OFFSET):
                if self.appear_then_click(PASS_CLAIM_ALL, offset=OFFSET, interval=3):
                    idle.reset()
                    continue
                if self.appear(PASS_CLAIM_ALL, offset=OFFSET):
                    idle.reset()
                    continue
                if idle.reached():
                    return
            else:
                idle.reset()
        raise GameStuckError(f'Resonance pass did not finish claiming on {selected}')
