import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.exception import TaskFailed
from module.resonance.assets import (
    DAILY_HOME, LOGIN_BIRTHDAY, LOGIN_DAILY_CHECK_IN, LOGIN_ENTER, LOGIN_REWARD, LOGIN_START, PASS_CLAIM_ALL,
    PASS_DAILY_SELECTED, PASS_DAILY_TAB, PASS_REWARDS_SELECTED, PASS_REWARDS_TAB, PASS_STANDARD_TRACK,
    PASS_TASKS_SELECTED, PASS_TASKS_TAB, PASS_WEEKLY_SELECTED, PASS_WEEKLY_TAB,
)
from module.resonance.page import page_resonance_pass
from module.resonance.resonance_ui import ResonanceUI


OFFSET = (5, 5)
BOOK_AREAS = ((22, 118, 200, 190), (22, 194, 200, 265), (22, 269, 200, 341))
BOOK_SELECTED_AREAS = (
    ((22, 120, 25, 188), (24, 119, 180, 122)),
    ((22, 196, 25, 264), (24, 194, 180, 197)),
    ((22, 271, 25, 339), (24, 269, 180, 272)),
)
BOOK_EDGE_X = (26, 180)
BOOK_TOP_Y = ((117, 122), (194, 198), (269, 273))
BOOK_BOTTOM_Y = ((187, 191), (262, 266), (337, 342))
BOOK_SELECTED_DX = (-1, 0, 1, 2, 3)
BOOK_SELECTED_DY = (-1, 0, 1, 2, 3)
BOOKS = (
    Button(area=BOOK_AREAS[0], color=(), button=(46, 126, 184, 182), name='PASS_FIRST_BOOK'),
    Button(area=BOOK_AREAS[1], color=(), button=(46, 202, 184, 257), name='PASS_SECOND_BOOK'),
    Button(area=BOOK_AREAS[2], color=(), button=(46, 277, 184, 332), name='PASS_THIRD_BOOK'),
)  # alas-lint: allow R9: coordinate-only hitboxes; old template assets are obsolete


class ResonancePass(ResonanceUI):
    def run(self):
        self.ui_ensure(page_resonance_pass, skip_first_screenshot=False)
        try:
            self.select_view(PASS_REWARDS_TAB, PASS_REWARDS_SELECTED)
            available = self._detect_books()
            current = self.selected_book()
            for index in sorted(available, key=lambda index: index != current):
                if not self.open_book(index):
                    raise TaskFailed(f'Resonance pass book {index + 1} could not be selected')
                self.claim_book(index)
        except TaskFailed:
            self.config.task_delay(success=False)
            raise
        self.ui_goto_main()
        self.config.task_delay(server_update=True)

    def ui_page_appear(self, page, offset=(30, 30), interval=0):
        if page is page_resonance_pass and not self._pass_view():
            return False
        return super().ui_page_appear(page, offset=offset, interval=interval)

    def ui_additional(self):
        # Only dismiss known rewards and login dialogs while running the pass.
        if self.match_template_color(LOGIN_REWARD, offset=OFFSET, similarity=0.92):
            self.appear_then_click(LOGIN_REWARD, offset=OFFSET, similarity=0.92, interval=2)
            return True
        return self.handle_network_reconnect() or any(
            self.appear_then_click(button, offset=OFFSET, interval=2)
            for button in (LOGIN_BIRTHDAY, LOGIN_DAILY_CHECK_IN, LOGIN_START, LOGIN_ENTER)
        )

    def _pass_view(self):
        if self.match_template_color(DAILY_HOME, offset=OFFSET, threshold=18):
            if self.match_template_color(PASS_TASKS_SELECTED, offset=OFFSET, threshold=18):
                return PASS_TASKS_SELECTED
            if (self.match_template_color(PASS_REWARDS_SELECTED, offset=OFFSET, threshold=18)
                    and self.match_template_color(PASS_STANDARD_TRACK, offset=OFFSET)):
                return PASS_REWARDS_SELECTED
        return None

    def _detect_books(self):
        previous = []
        for _ in self.loop(timeout=3, skip_first=False):
            if self.ui_additional() or self._pass_view() is not PASS_REWARDS_SELECTED:
                previous = []
                continue
            available = [index for index in range(len(BOOKS)) if self.book_available(index)]
            if available and available == previous:
                return available
            previous = available
        raise TaskFailed('Resonance pass books were not found')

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
        if left_ok and any(
            self.image_color_count((tx1, ty1 + dy, tx2, ty2 + dy), (255, 255, 255), threshold=35, count=120)
            for dy in BOOK_SELECTED_DY
        ):
            return True

        # Low resolution blurs the white frame. Require a narrow bright ridge and a horizontal edge.
        edge = self.device.image[ty1 + 6:ty1 + 64, 18:32].min(axis=2)
        peak = edge[:, 3:9].max(axis=1)
        sides = np.maximum(edge[:, :3].mean(axis=1), edge[:, -3:].mean(axis=1))
        if np.mean((peak > 185) & (peak > sides + 20)) < 0.8:
            return False
        return any(
            np.mean(self.device.image[y1:y2, 35:172].min(axis=2).max(axis=0) >= 165) >= 0.8
            for y1, y2 in ((ty1 - 1, ty1 + 5), (ty1 + 66, ty1 + 74))
        )

    def selected_book(self):
        selected = [index for index in range(len(BOOKS)) if self._book_selected(index)]
        return selected[0] if len(selected) == 1 else None

    def open_book(self, index):
        confirmed = False
        retry = Timer(2)
        for _ in self.loop(timeout=8):
            if self.ui_additional() or self._pass_view() is not PASS_REWARDS_SELECTED:
                confirmed = False
                continue
            if self.selected_book() == index:
                if confirmed:
                    return True
                confirmed = True
            else:
                confirmed = False
                if self.book_available(index) and retry.reached_and_reset():
                    self.device.click(BOOKS[index])  # alas-lint: allow R13 - current card edges are checked above.
        return False

    def claim_book(self, index):
        self.select_view(PASS_TASKS_TAB, PASS_TASKS_SELECTED)
        for tab, selected in (
            (PASS_DAILY_TAB, PASS_DAILY_SELECTED),
            (PASS_WEEKLY_TAB, PASS_WEEKLY_SELECTED),
        ):
            self.select_view(tab, selected)
            self.claim_view(selected)
        self.select_view(PASS_REWARDS_TAB, PASS_REWARDS_SELECTED)
        self.claim_view(PASS_REWARDS_SELECTED, book=index)

    def _view_selected(self, view, selected):
        return view is selected or (
            view is PASS_TASKS_SELECTED and selected in (PASS_DAILY_SELECTED, PASS_WEEKLY_SELECTED)
            and self.appear(selected, offset=OFFSET)
        )

    def select_view(self, tab, selected):
        for _ in self.loop(timeout=8):
            if self.ui_additional():
                continue
            view = self._pass_view()
            if self._view_selected(view, selected):
                return
            if view is PASS_TASKS_SELECTED or (view is PASS_REWARDS_SELECTED and tab is PASS_TASKS_TAB):
                self.appear_then_click(tab, offset=OFFSET, interval=2)
        raise TaskFailed(f'Resonance pass could not select {selected}')

    def claim_view(self, selected, book=None):
        idle = Timer(1.5, count=2).start()
        retry = Timer(3)
        for _ in self.loop(timeout=25):
            if self.ui_additional() or not self._view_selected(self._pass_view(), selected):
                idle.reset()
                continue
            if book is not None and self.selected_book() != book:
                idle.reset()
                continue
            if self.match_template_color(PASS_CLAIM_ALL, offset=OFFSET, similarity=0.92, threshold=18):
                if retry.reached_and_reset():
                    self.device.click(PASS_CLAIM_ALL)
                idle.reset()
            elif idle.reached():
                return
        raise TaskFailed(f'Resonance pass did not finish claiming on {selected}')
