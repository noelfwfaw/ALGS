from datetime import timedelta
from time import monotonic

import cv2
import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.exception import GameStuckError, TaskFailed
from module.logger import logger
from module.resonance import assets as a
from module.resonance.deep_dive_cube import (
    action_points, cube_actions, cube_size, inspiration_near, nearest_cell, pawn, singularity, singularity_cell,
)
from module.resonance.local_shop import week_reset
from module.resonance.ocr import ResonanceOcr
from module.resonance.page import page_resonance_activity
from module.resonance.resonance_ui import ResonanceUI


DEPTHS = ('I', 'II', 'III', 'IV', 'V', 'VI', 'VII')
TACTICS = {
    'guard': ((522, 185), a.DIVE_TACTIC_GUARD),
    'revive': ((406, 385), a.DIVE_TACTIC_REVIVE),
    'lunar': ((522, 587), a.DIVE_TACTIC_LUNAR),
    'source': ((754, 587), a.DIVE_TACTIC_SOURCE),
}
WEEK_POINTS = ResonanceOcr((333, 392, 430, 418), alphabet='0123456789/', name='Deep dive weekly points')
RUN_POINTS = ResonanceOcr((926, 393, 1002, 423), alphabet='0123456789', name='Deep dive settlement points')
FORMATION_ROWS = (133, 283, 434, 585)
OFFSET = (5, 5)
POINTS_TRACK = (298, 177, 1280, 515)
CUBE_VIEW = (340, 110, 930, 492)


def parse_weekly_points(text):
    parts = text.split('/')
    if len(parts) == 2 and all(part.isascii() and part.isdecimal() for part in parts):
        points, reward_goal = map(int, parts)
        # The denominator is a reward milestone. Weekly points can keep accumulating.
        if reward_goal > 0:
            return points, reward_goal
    return None


def event_choice(image):
    rgb = image[150:613, 805:1125].astype(np.int16)
    red = (rgb[:, :, 0] > 52) & (rgb[:, :, 0] - rgb[:, :, 1] > 28) & (rgb[:, :, 0] - rgb[:, :, 2] > 22)
    rows = np.where(red.sum(axis=1) > 235)[0]
    pairs = [(a, b) for a in rows for b in rows if 111 <= b - a <= 124]
    if pairs:
        first, last = pairs[-1]
        return 930, 150 + int(first + last) // 2
    return None


def claimable_points_card(image):
    left, top, right, bottom = POINTS_TRACK
    # The progress line would connect the red glows of otherwise separate reward cards.
    for y1, y2 in ((top, 335), (347, bottom)):
        r, g, b = image[y1:y2, left:right].astype(np.int16).transpose(2, 0, 1)
        highlight = ((r > 130) & (r - g > 100) & (r - b > 95)).astype(np.uint8)
        highlight = cv2.morphologyEx(highlight, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        _, _, stats, _ = cv2.connectedComponentsWithStats(highlight)
        for x, y, width, height, pixels in stats[1:]:
            if 95 <= width <= 175 and 110 <= height <= 170 and pixels >= 1000:
                return left + int(x + width // 2), y1 + int(y + height // 2)
    return None


def points_track_position(image):
    # White digits move with the cards. Ink counts distinguish repeated milestone spacing.
    left, right = 306, 1274
    labels = []
    for top in (298, 360):
        white = (image[top:top + 20, left:right].min(axis=2) >= 175).sum(axis=0)
        merged = cv2.morphologyEx((white[None] >= 2).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((1, 7), np.uint8))
        edges = np.flatnonzero(np.diff(merged[0], prepend=0, append=0))
        labels.extend((top, left + (start + end) // 2, white[start:end].sum())
                      for start, end in zip(edges[::2], edges[1::2]) if end - start >= 18)
    return tuple(labels) if len(labels) >= 3 else ()


def same_points_position(first, second):
    return len(first) == len(second) and all(
        y1 == y2 and abs(x1 - x2) <= 2 and abs(ink1 - ink2) <= 12
        for (y1, x1, ink1), (y2, x2, ink2) in zip(first, second)
    )


class ResonanceDeepDive(ResonanceUI):
    def _see(self, button, similarity=0.86, offset=OFFSET):
        return self.appear(button, offset=offset, similarity=similarity)

    def _press(self, button, similarity=0.86, offset=OFFSET, interval=1.6):
        return self.appear_then_click(button, offset=offset, similarity=similarity, interval=interval)

    def _tap(self, point, name):
        x, y = point
        area = (x - 3, y - 3, x + 3, y + 3)
        self.device.click(Button(area, (), area, name=name))  # alas-lint: allow callers validate the rendered control

    def _fail(self, reason):
        self.config.task_delay(minute=30)
        raise TaskFailed(reason)

    def run(self):
        target = self.config.ResonanceDeepDive_TargetPoints
        ignore_points = self.config.ResonanceDeepDive_IgnorePoints
        depth = self.config.ResonanceDeepDive_Depth
        strategy = self.config.ResonanceDeepDive_Strategy
        formation = self.config.ResonanceDeepDive_Formation
        if ((not ignore_points and (type(target) is not int or target < 1)) or depth not in DEPTHS
                or strategy not in TACTICS or type(formation) is not int or formation not in range(1, 5)):
            self._fail('识海深潜配置无效，请检查目标积分、深度、策略和编队')

        self.device.screenshot()
        if any(self._see(button) for button in (
                a.DIVE_PLANE, a.DIVE_INTERVAL, a.DIVE_BATTLE_TEAM, a.DIVE_BATTLE_WIN, a.DIVE_BATTLE_LOSE,
                a.DIVE_COMPLETE, a.DIVE_INTERRUPTED, a.DIVE_DICE, a.DIVE_BUFF, a.DIVE_LOSE_BUFF,
                a.DIVE_SHOP, a.DIVE_EVENT, a.DIVE_EVENT_RESULT, a.DIVE_TELEPORT, a.DIVE_LEAVE_TEMPORARILY)):
            logger.info('识海深潜恢复本局')
            self.play_dive()
        self.open_promo()
        points = 0 if ignore_points else self.read_points()[0]
        dry_runs = 0
        while ignore_points or points < target:
            self.prepare_dive(depth, strategy, formation)
            self.play_dive()
            self.open_promo()
            if ignore_points:
                continue
            current, _ = self.read_points()
            logger.info(f'识海深潜周积分 {points} → {current}')
            dry_runs = dry_runs + 1 if current <= points else 0
            if dry_runs >= 2:
                self._fail('识海深潜连续两局未增加打捞积分')
            points = current
        reset = (week_reset() + timedelta(days=7)).astimezone().replace(tzinfo=None)
        self.claim_points()
        self.ui_goto_main()
        self.config.task_delay(target=reset)

    def open_promo(self):
        if self._see(a.DIVE_ENTER):
            return
        if not (self._see(a.DIVE_HUB) or self._see(a.ACTIVITY_LIMITED_TAB)):
            self.ui_ensure(page_resonance_activity, skip_first_screenshot=False)
        for _ in self.loop(timeout=20):
            if self._see(a.DIVE_ENTER):
                return
            if self._see(a.DIVE_HUB) and self._press(a.DIVE_BACK, similarity=0.82, offset=(8, 12)):
                continue
            if self._press(a.DIVE_ACTIVITY, offset=(7, 280)):
                continue
            if self._press(a.DIVE_STORY, offset=(7, 435)):
                continue
            self.ui_additional()
        self._fail('识海深潜活动入口暂不可用')

    def read_points(self):
        previous = None
        stable_since = monotonic()
        for _ in self.loop(timeout=9):
            self.device.stuck_record_clear()
            if self._see(a.DIVE_ENTER):
                points = parse_weekly_points(WEEK_POINTS.ocr(self.device.image))
                now = monotonic()
                if points is not None and points == previous and now - stable_since >= 0.5:
                    return points
                if points != previous:
                    stable_since = now
                previous = points
            else:
                previous = None
        self._fail('未能确认识海深潜本周打捞积分')

    def select_depth(self, depth):
        index = DEPTHS.index(depth)
        left = index < 4
        edge = a.DIVE_DEPTH_LEFT if left else a.DIVE_DEPTH_RIGHT
        shifted = index if left else index - 2
        x = (257 if left else 114) + 220 * shifted
        y = 220 if index % 2 == 0 else 440
        for _ in self.loop(timeout=16):
            if not self._see(a.DIVE_DEPTH):
                if self._see(a.DIVE_STRATEGY):
                    return
                continue
            if not self._see(edge, similarity=0.76, offset=(5, 5)):
                self.device.swipe((370 if left else 1000, 315), (1050 if left else 320, 315),
                                  duration=0.68, name='DIVE_DEPTH_CAROUSEL')
                self.wait_until_still((100, 155, 1160, 530), timeout=3, threshold=3,
                                      skip_first_screenshot=False)
                continue
            dx, dy = x - 993, y - 220
            if self._see(a.DIVE_DEPTH_LOCK, offset=(dx - 8, dy - 8, dx + 8, dy + 8)):
                self._fail(f'识海深潜的深度 {depth} 尚未解锁')
            area = (x - 100, y - 102, x - 42, y - 54)
            r, g, b = self.image_crop(area).transpose(2, 0, 1).astype(np.int16)
            if np.count_nonzero((r > 105) & (r - g > 85) & (r - b > 70)) >= 170:
                if self._press(a.DIVE_DEPTH_START):
                    continue
            else:
                self._tap((x, y), 'DIVE_DEPTH_OPTION')
                self.wait_until_still((x - 88, y - 92, x + 88, y + 92), timeout=2, threshold=3,
                                      skip_first_screenshot=False)
        self._fail(f'未能选中识海深潜深度 {depth}')

    def formation_list_open(self):
        if not self._see(a.DIVE_FORMATION_LIST):
            return False
        r, g, b = self.image_crop((420, 23, 547, 33)).transpose(2, 0, 1).astype(np.int16)
        return np.count_nonzero((r > 98) & (r - g > 53) & (r - b > 45)) >= 100

    def prepare_dive(self, depth, strategy, formation):
        position, chosen = TACTICS[strategy]
        imported = False
        last_action = None
        for _ in self.loop(timeout=75):
            self.device.stuck_record_clear()
            if self._see(a.DIVE_PLANE) or self._see(a.DIVE_LEAVE_TEMPORARILY, similarity=0.90):
                return
            if self._see(a.DIVE_FORMATION):
                if imported:
                    if self.formation_list_open() and not self._see(a.DIVE_FORMATION_EMPTY, similarity=0.90):
                        self._press(a.DIVE_FORMATION_CONFIRM, interval=4)
                elif self.formation_list_open():
                    dy = FORMATION_ROWS[formation - 1] - FORMATION_ROWS[0]
                    if not self._see(a.DIVE_FORMATION_APPLY, offset=(-7, dy - 7, 7, dy + 7), similarity=0.89):
                        continue
                    self._tap((503, FORMATION_ROWS[formation - 1]), f'DIVE_FORMATION_{formation}')
                    imported = True
                    if not self.wait_until_disappear(a.DIVE_FORMATION_EMPTY, offset=OFFSET, timeout=5, settle=2):
                        self._fail(f'识海深潜编队 {formation} 未导入可用队伍')
                else:
                    self._press(a.DIVE_FORMATION_TAB, similarity=0.78)
                continue
            if self._see(a.DIVE_STRATEGY, offset=(248, 8)):
                if self._see(chosen):
                    if self._press(a.DIVE_STRATEGY_CONFIRM):
                        continue
                elif monotonic() - (last_action or 0) > 1.4:
                    x, y = position
                    if self._see(a.DIVE_STRATEGY_CONFIRM):
                        x -= 241
                    if self.image_color_count((x - 28, y - 29, x + 27, y + 28), (255, 255, 255),
                                              threshold=50, count=100):
                        self._tap((x, y), 'DIVE_STRATEGY_OPTION')
                        last_action = monotonic()
                continue
            if self._see(a.DIVE_DEPTH):
                self.select_depth(depth)
                continue
            if self._see(a.DIVE_HUB) and (self._press(a.DIVE_CONTINUE) or self._press(a.DIVE_START)):
                continue
            if self._press(a.DIVE_ENTER):
                continue
            if self.handle_cards() is not None:
                continue
            self.ui_additional()
        raise GameStuckError('识海深潜开局未到达魔方地图')

    def handle_cards(self):
        """Return None outside a card popup, or whether its action advanced."""
        if any(self._see(b) for b in (a.DIVE_DICE, a.DIVE_BUFF, a.DIVE_LOSE_BUFF)):
            centers = (295, 467, 640, 812, 985)
            if any(self.image_color_count((x - 13, 505, x + 13, 532), (255, 255, 255),
                                          threshold=33, count=240) for x in centers):
                return self._press(a.DIVE_CARD_CONFIRM)
            return self._press(a.DIVE_CARD_CHOOSE, offset=(9, 12), similarity=0.88) or self._press(
                a.DIVE_CARD_CHOOSE, offset=(545, 12), similarity=0.88)
        for button in (a.DIVE_DISMISS, a.DIVE_DISMISS_ITEMS, a.DIVE_RECOVERED):
            if self._see(button):
                return self._press(button)
        return None

    def handle_event(self):
        result_timer = self.get_interval_timer('dive_event_result', interval=0.65)
        if self._see(a.DIVE_EVENT_RESULT):
            if result_timer.start().reached() and self._press(a.DIVE_EVENT_RESULT):
                result_timer.clear()
                return True
            return False
        result_timer.clear()
        if self._see(a.DIVE_EVENT_CONFIRM, offset=(60, 325)):
            return self._press(a.DIVE_EVENT_CONFIRM, offset=(60, 325), interval=3)
        point = event_choice(self.device.image)
        timer = self.get_interval_timer(a.DIVE_EVENT, interval=1.5)
        if point and timer.reached():
            self._tap(point, 'DIVE_EVENT_OPTION')
            timer.reset()
            return True
        return False

    def start_battle(self):
        if not self._see(a.DIVE_BATTLE_EMPTY):
            return self._press(a.DIVE_BATTLE_START)
        timer = self.get_interval_timer(a.DIVE_BATTLE_EMPTY, interval=1.8)
        if not timer.reached():
            return False
        assigned = a.DIVE_BATTLE_ASSIGNED
        assigned.ensure_template()
        for x in (113, 230, 348, 467, 585):
            marker = self.image_crop((x - 30, 524, x + 30, 567))
            if cv2.matchTemplate(marker, assigned.image, cv2.TM_CCOEFF_NORMED).max() >= 0.84:
                continue
            r, g, b = self.image_crop((x - 47, 620, x + 47, 669)).transpose(2, 0, 1).astype(np.int16)
            if np.count_nonzero((g > 145) & (g - r > 55) & (g - b > 25)) >= 60:
                self._tap((x, 624), 'DIVE_BATTLE_FILL_CAPTAIN')
                timer.reset()
                return True
        return False

    def play_dive(self):
        if not self._play_dive_until_hub():
            return
        logger.info('识海深潜已暂离，继续本局')
        for _ in self.loop(timeout=15):
            self.device.stuck_record_clear()
            if self._see(a.DIVE_HUB) and self._press(a.DIVE_CONTINUE):
                if self.wait_until_disappear(a.DIVE_HUB, offset=OFFSET, timeout=8, settle=2):
                    if self._play_dive_until_hub():
                        self._fail('识海深潜恢复后再次暂离')
                    return
        self._fail('未能继续已暂离的识海深潜')

    def _play_dive_until_hub(self):
        action_started = monotonic()
        overall_deadline = action_started + 2400
        timeout = 45
        auto_confirmed = False
        auto_off = Timer(0.5, count=2)
        card_settle_until = 0
        self._next_action = None
        self._fallback = {True: 0, False: 0}
        self._scanned = False
        self._scanned_boss = None
        self._resetting_view = False
        self._arrow_wait = Timer(1.5, count=3)
        self._rotation_reopened = False
        self._rejected_options = set()
        self._move_options = {}
        self._node_started = 0
        self._node_map_ready = Timer(1.2, count=2)
        leaving = False
        for _ in self.loop(skip_first=False):
            self.device.stuck_record_clear()
            if self._see(a.DIVE_HUB):
                return leaving
            now = monotonic()
            if now - action_started > timeout or now > overall_deadline:
                raise GameStuckError('识海深潜等待画面推进超时')
            if leaving:
                continue
            if self.handle_dive_leave_dialog():
                leaving = True
                action_started = now
                timeout = 45
                continue
            if self._node_map_ready.started() and not self._see(a.DIVE_PLAYER):
                self._node_map_ready.clear()
            if self._see(a.DIVE_BATTLE_LOADING):
                timeout = 90
                auto_off.clear()
                continue
            if self._see(a.OP_PAUSE):
                timeout = 265
                if not auto_confirmed:
                    if self.image_color_count(a.OP_AUTO_ON, (255, 255, 255), threshold=70, count=240):
                        auto_confirmed = self._see(a.OP_AUTO_ON, similarity=0.76)
                        auto_off.clear()
                    elif (self._see(a.OP_AUTO_OFF, similarity=0.79)
                          and self.image_color_count(a.OP_AUTO_OFF, (130, 130, 130), threshold=18, count=250)):
                        if auto_off.start().reached() and self._press(a.OP_AUTO_OFF, similarity=0.79, interval=4):
                            auto_off.clear()
                    else:
                        auto_off.clear()
                continue
            auto_off.clear()
            if self._see(a.DIVE_SUMMARY_CONTINUE):
                logger.info(f'识海深潜本局打捞积分 {RUN_POINTS.ocr(self.device.image)}')
                handled = self._press(a.DIVE_SUMMARY_CONTINUE)
            elif self._see(a.DIVE_EVENT) or self._see(a.DIVE_EVENT_RESULT):
                handled = self.handle_event()
            elif self._see(a.DIVE_SHOP):
                handled = self._press(a.DIVE_BACK, similarity=0.82, offset=(8, 12))
            elif self._see(a.DIVE_BATTLE_WIN):
                handled = self._press(a.DIVE_BATTLE_NEXT)
                auto_confirmed = False
            elif self._see(a.DIVE_BATTLE_LOSE):
                handled = self._press(a.DIVE_LOSE_NEXT)
                auto_confirmed = False
            elif self._see(a.DIVE_BATTLE_TEAM):
                handled = self.start_battle()
            elif self._see(a.DIVE_INTERVAL):
                handled = self._press(a.DIVE_NEXT_PLANE)
                self._fallback = {True: 0, False: 0}
                self._next_action = None
                self._scanned = False
                self._scanned_boss = None
                self._resetting_view = False
                self._rejected_options.clear()
            elif self._see(a.DIVE_TELEPORT):
                handled = self._press(a.DIVE_TELEPORT_CONFIRM)
            else:
                card_action = self.handle_cards()
                if card_action is not None:
                    card_settle_until = now + 1.25
                    handled = card_action
                elif self._press(a.DIVE_SUMMARY_CONFIRM):
                    handled = True
                elif self._see(a.DIVE_ENEMY):
                    self._next_action = None
                    self._scanned = False
                    self._scanned_boss = None
                    self._resetting_view = False
                    self._arrow_wait.clear()
                    self._rotation_reopened = False
                    self._rejected_options.clear()
                    continue
                elif self._see(a.DIVE_PLANE) and self._see(a.DIVE_PLAYER):
                    handled = now >= card_settle_until and self.play_turn()
                else:
                    handled = self.ui_additional()
            if handled:
                action_started = monotonic()
                timeout = 45

    def wait_for_cube_view(self):
        previous = None
        stable_frames = 0
        for _ in self.loop(skip_first=False, timeout=2):
            self.device.stuck_record_clear()
            # Downsample to ignore the tile shimmer and camera bob after a rotation or swipe.
            gray = cv2.cvtColor(self.image_crop(CUBE_VIEW), cv2.COLOR_RGB2GRAY)
            view = cv2.resize(gray, (16, 10), interpolation=cv2.INTER_AREA).astype(np.int16)
            if previous is not None and np.abs(view - previous).mean() < 5:
                stable_frames += 1
                if stable_frames >= 2:
                    return True
            else:
                stable_frames = 0
            previous = view
        return False

    def play_turn(self):
        if self._see(a.DIVE_NODE_ENTER):
            self._rejected_options.clear()
            self._next_action = None if self._see(a.DIVE_NODE_BOSS) else self._next_action
            if self._press(a.DIVE_NODE_ENTER):
                self._node_started = monotonic()
                self._node_map_ready.clear()
                return True
            return False
        if self._node_started:
            # The cube can flash back before a node's battle, shop or item popup opens.
            if monotonic() - self._node_started < 1.7 or not self._node_map_ready.start().reached():
                return False
            self._node_started = 0
            self._node_map_ready.clear()
        if self._resetting_view:
            self._resetting_view = not self.wait_for_cube_view()
            return not self._resetting_view
        if self._see(a.DIVE_ROTATE_UNDO):
            self._rejected_options.clear()
            # The preview controls appear while the cube is still animating.
            if not self.wait_for_cube_view():
                return False
            if not self._see(a.DIVE_ROTATE_UNDO):
                return False
            if (self._press(a.DIVE_ROTATE_CONFIRM, interval=4)
                    and self.wait_until_disappear(a.DIVE_ROTATE_UNDO, offset=OFFSET, timeout=4, settle=2)):
                self._next_action = None
                self._scanned = False
                self._scanned_boss = None
                self._resetting_view = True
                self._arrow_wait.clear()
                self._rotation_reopened = False
                return True
            return False
        move = not self._see(a.DIVE_MOVE_DONE)
        rotate = not self._see(a.DIVE_ROTATE_DONE)
        if not (move or rotate):
            return False
        teleport = a.TEMPLATE_DIVE_TELEPORT
        bag = (655, 627, 956, 706)
        timer = self.get_interval_timer(a.DIVE_TELEPORT, interval=2)
        if timer.reached():
            score, button = teleport.match_result(self.image_crop(bag))
            if score >= 0.86:
                x1, y1, x2, y2 = button.button
                self._tap((bag[0] + (x1 + x2) // 2, bag[1] + (y1 + y2) // 2), 'DIVE_TELEPORT_SLOT')
                timer.reset()
                return self.wait_until_appear(a.DIVE_TELEPORT, offset=OFFSET, timeout=3)
        moving = self._see(a.DIVE_MOVE_ACTIVE)
        rotating = self._see(a.DIVE_ROTATE_ACTIVE)
        if not moving:
            self._move_options = {}
        if moving or rotating:
            if self.choose_cube_action(moving):
                self._arrow_wait.clear()
                return True
            if rotating and not moving:
                return self.reopen_rotation()
            return False
        self._arrow_wait.clear()
        self._rejected_options.clear()
        size = cube_size(self.device.image)
        player = pawn(self.device.image, zoomed=False)
        boss = singularity(self.device.image)
        self._next_action = None
        player_cell = nearest_cell(size, player) if player else None
        boss_cell = singularity_cell(size, boss) or self._scanned_boss
        if player_cell and boss_cell:
            path = cube_actions(size, player_cell, boss_cell, move, rotate)
            if path:
                self._next_action = path[0]
        if not boss_cell and player_cell and rotate and not self._scanned and self._see(a.DIVE_RESET_VIEW):
            self._scanned = True
            self._scanned_boss = self.look_behind(size, player_cell)
            self._resetting_view = self._press(a.DIVE_RESET_VIEW)
            return self._resetting_view
        if self._next_action is None:
            # Expose a new face while the move is still available.
            self._next_action = ('rotate' if rotate else 'move', -1, 0)
        moving = self._next_action[0] == 'move'
        return (self._press(a.DIVE_MOVE if moving else a.DIVE_ROTATE, interval=3)
                and self.wait_until_appear(a.DIVE_MOVE_ACTIVE if moving else a.DIVE_ROTATE_ACTIVE,
                                           offset=OFFSET, timeout=3, settle=2))

    def look_behind(self, size, player_cell):
        # Each swipe turns the camera about 45°. Stop if a round banner or popup interrupts it.
        for _ in range(4):
            if not self._see(a.DIVE_RESET_VIEW):
                return None
            self.device.swipe((680, 305), (260, 305), duration=0.62, name='DIVE_CUBE_LOOK')
            if not self.wait_for_cube_view():
                return None
        last = size - 1
        looked_pawn = pawn(self.device.image, zoomed=False)
        if not looked_pawn or nearest_cell(size, looked_pawn) != (
                last - player_cell[0], last - player_cell[1], last, 3):
            return None
        cell = singularity_cell(size, singularity(self.device.image))
        if cell and cell[3] != 3:
            row, column, level, face = cell
            return last - row, last - column, level, -face
        return None

    def reopen_rotation(self):
        if (self._rotation_reopened or self._see(a.DIVE_ROTATE_UNDO)
                or not self._arrow_wait.start().reached()):
            return False
        self._rotation_reopened = True
        logger.info('识海深潜旋转选向未出现，重新打开旋转')
        if (self._press(a.DIVE_ROTATE_ACTIVE)
                and self.wait_until_disappear(a.DIVE_ROTATE_ACTIVE, offset=OFFSET, timeout=3, settle=2)):
            return True
        self._resetting_view = self._press(a.DIVE_RESET_VIEW)
        return self._resetting_view

    def choose_cube_action(self, moving):
        image = self.device.image
        player = pawn(image, zoomed=moving)
        options = action_points(image, player, move=moving)
        if moving:
            # The outlines can appear before the move camera finishes zooming.
            previous, self._move_options = self._move_options, options
            if options.keys() != previous.keys() or any(
                    max(abs(x - previous[d][0]), abs(y - previous[d][1])) > 12
                    for d, (x, y) in options.items()):
                return False
        options = {d: point for d, point in options.items() if (moving, d) not in self._rejected_options}
        if not options:
            return False
        action = 'move' if moving else 'rotate'
        direction = self._next_action[1:] if self._next_action and self._next_action[0] == action else ()
        if not moving and direction not in options and player:
            size = cube_size(image)
            player_cell = nearest_cell(size, player)
            boss_cell = singularity_cell(size, singularity(image))
            if player_cell and boss_cell:
                path = cube_actions(size, player_cell, boss_cell, not self._see(a.DIVE_MOVE_DONE), True)
                if path and path[0][0] == action:
                    direction = path[0][1:]
        boss = singularity(image, zoomed=True) if moving else None
        if boss:
            (x, y), _ = boss
            nearest = min(options, key=lambda d: abs(options[d][0] - x) + 2 * abs(options[d][1] - y - 105))
            px, py = options[nearest]
            if abs(px - x) < 58 and abs(py - y - 105) < 50:
                direction = nearest
        if direction not in options:
            direction = sorted(options)[self._fallback[moving] % len(options)]
            self._fallback[moving] += 1
            if moving:
                count, candidate = max((inspiration_near(image, p), d) for d, p in options.items())
                if count >= 75:
                    direction = candidate
        self._tap(options[direction], 'DIVE_MOVE_TILE' if moving else 'DIVE_ROTATE_ARROW')
        next_button = a.DIVE_NODE_ENTER if moving else a.DIVE_ROTATE_UNDO
        if self.wait_until_appear(next_button, offset=OFFSET, timeout=3, settle=1 if moving else 3):
            if moving:
                self._move_options.clear()
            return True
        self._rejected_options.add((moving, direction))
        return False

    def claim_points(self):
        for _ in self.loop(timeout=15):
            self.device.stuck_record_clear()
            if self.ui_additional():
                continue
            if self._see(a.DIVE_POINTS_OVERLAY):
                break
            if self._see(a.DIVE_HUB):
                self._press(a.DIVE_REWARDS)
            elif self._see(a.DIVE_ENTER):
                self._press(a.DIVE_ENTER)
        else:
            self._fail('未能确认识海深潜积分奖励页已打开')

        point = self._find_points_card()
        reward_pending = point is not None
        if point is not None:
            self._tap(point, 'DIVE_POINTS_CLAIM')

        for _ in self.loop(timeout=20):
            self.device.stuck_record_clear()
            reward_popup = self._see(a.LOGIN_REWARD, offset=(30, 140), similarity=0.78)
            if self.ui_additional() or reward_popup:
                if reward_popup and reward_pending:
                    logger.info('识海深潜本周积分奖励已领取')
                    reward_pending = False
                continue
            if reward_pending:
                continue
            if self._see(a.DIVE_POINTS_OVERLAY):
                if point is not None:
                    # Let the confirmed card lose its glow before looking for the next reward.
                    if claimable_points_card(self.device.image) == point:
                        continue
                    point = self._find_points_card()
                    if point is not None:
                        self._tap(point, 'DIVE_POINTS_CLAIM')
                        reward_pending = True
                        continue
                self._press(a.DIVE_DISMISS)
            elif self._see(a.DIVE_HUB) and not self._see(a.DIVE_DISMISS):
                return
        if reward_pending:
            self._fail('未能确认识海深潜积分奖励已领取')
        self._fail('未能确认识海深潜积分奖励页已退出')

    def _wait_points_view(self):
        stable = Timer(0.6, count=2)
        anchor = ()
        point = None
        for _ in self.loop(skip_first=False, timeout=6):
            self.device.stuck_record_clear()
            if self.ui_additional() or not (self._see(a.DIVE_POINTS_OVERLAY) and self._see(a.DIVE_DISMISS)):
                anchor = ()
                continue
            position = points_track_position(self.device.image)
            if not position:
                anchor = ()
                continue
            if not same_points_position(anchor, position):
                anchor = position
                stable.reset()
                point = None
            point = claimable_points_card(self.device.image) or point
            if stable.reached():
                return position, point
        self._fail('未能确认识海深潜积分奖励列表已停止移动')

    def _find_points_card(self):
        position, point = self._wait_points_view()
        for start, end in ((1140, 400), (400, 1140)):
            previous = None
            for step in range(5):
                if point is not None:
                    return point
                if previous is not None and same_points_position(previous, position):
                    break
                if step == 4:
                    self._fail('未能确认识海深潜积分奖励列表已滑到边缘')
                previous = position
                self.device.swipe((start, 341), (end, 341), duration=0.55, name='DIVE_POINTS_SWIPE')
                position, point = self._wait_points_view()
        return None
