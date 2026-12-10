"""Limited-time roguelike event 书林迷津 for 雷索纳斯."""

import re

import cv2
import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.base.utils import load_image
from module.exception import GameStuckError, TaskFailed
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.arrest import handle_battle_arrest, new_arrest_state
from module.resonance.clarity import handle_clarity_recovery
from module.resonance.page import page_resonance_activity
from module.resonance.resonance_ui import ResonanceUI, _TransitFreezeGuard
from module.resonance.trade_parse import parse_fraction_text


OFFSET = (5, 5)
SIDEBAR_ROI = (20, 115, 210, 550)
MAZE_NODE_ROI = (220, 110, 1040, 340)
MAZE_MAP_BRIGHT_AREA = (42, 110, 148, 215)
EVENT_RIBBON_ROI = (720, 420, 1160, 640)
BLANK_TAP_BOX = (600, 660, 680, 700)
CLEAR_RECORD_BOX = (80, 320, 160, 400)
CARD_3_FIRST_BOX = (160, 260, 320, 460)
CARD_10_FIRST_BOX = (90, 240, 210, 400)
LANTERN_FIRST_BOX = (490, 300, 590, 430)
DISCARD_BOX = (960, 480, 1140, 690)
FALLBACK_NODE_BOX = (600, 220, 680, 300)
MAZE_BOARD_MAX_ATTEMPTS = 6

ENEMY_CLARITY_OCR = Ocr([], lang='cnocr', threshold=128, alphabet='0123456789/', name='Book maze clarity')
ENEMY_COST_OCR = Ocr([], lang='cnocr', threshold=128, alphabet='0123456789-', name='Book maze clarity cost')


def _box_button(box, name):
    return Button(area=box, color=(), button=box, name=name)


def find_book_maze_tab(image, threshold=0.80):
    """Locate 书林迷津 in the left activity banner list and return its center `(x, y)` or None."""
    x1, y1, x2, y2 = SIDEBAR_ROI
    roi = image[y1:y2, x1:x2]
    tpl = load_image(assets.TEMPLATE_BOOK_MAZE_TAB.file)
    if roi.shape[0] < tpl.shape[0] or roi.shape[1] < tpl.shape[1]:
        return None
    res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    if max_val < threshold:
        return None
    return int(x1 + max_loc[0] + tpl.shape[1] // 2), int(y1 + max_loc[1] + tpl.shape[0] // 2)


def is_maze_board_bright(image):
    """Distinguish active 书林迷津 map board from dimmed modal overlays like `#03`."""
    x1, y1, x2, y2 = MAZE_MAP_BRIGHT_AREA
    return float(image[y1:y2, x1:x2, 0].mean()) >= 75.0


def is_maze_lantern_buff_modal(image):
    """Detect the centered red-lantern buff showcase overlay (e.g. 迷津之火/渊藏之火)."""
    if image is None or len(getattr(image, 'shape', ())) < 2 or image.shape[0] < 600 or image.shape[1] < 1000:
        return False
    if float(image[10:70, 10:150].mean()) >= 55.0 or float(image[460:540, 340:940].mean()) >= 65.0:
        return False
    banner = image[300:390, 420:860].astype(np.int16)
    red_px = int(((banner[:, :, 0] > 120) & (banner[:, :, 0] - banner[:, :, 1] > 60)
                  & (banner[:, :, 0] - banner[:, :, 2] > 60)).sum())
    if red_px < 3000:
        return False
    desc = image[460:540, 340:940]
    white_px = int(((desc[:, :, 0] > 180) & (desc[:, :, 1] > 180) & (desc[:, :, 2] > 180)).sum())
    return white_px >= 300


def detect_maze_nodes(image):
    """Detect glowing cyan-blue path nodes on the maze board, sorted closest to center `(640, 250)`."""
    x1, y1, x2, y2 = MAZE_NODE_ROI
    roi = image[y1:y2, x1:x2].astype(np.int16)
    r, g, b = roi[:, :, 0], roi[:, :, 1], roi[:, :, 2]
    mask = ((b > 170) & (g > 130) & ((b - r) > 45)).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    merged = cv2.dilate(mask, kernel)
    count, _, stats, centroids = cv2.connectedComponentsWithStats(merged)
    nodes = []
    for idx in range(1, count):
        bx, by, bw, bh = stats[idx, 0], stats[idx, 1], stats[idx, 2], stats[idx, 3]
        raw_px = int(mask[by:by + bh, bx:bx + bw].sum())
        if raw_px < 180:
            continue
        cx = int(round(centroids[idx][0] + x1))
        cy = int(round(centroids[idx][1] + y1))
        nodes.append((cx, cy))
    nodes.sort(key=lambda pt: (pt[0] - 640) ** 2 + (pt[1] - 250) ** 2)
    return nodes


def maze_pawn_surroundings(image):
    # The camera follows the blue pawn. Compare terrain around its resting position,
    # below the glowing nodes, to detect a move even when the pawn stays centered.
    pawn = image[489:512, 627:654]
    if cv2.countNonZero(cv2.inRange(pawn, (45, 60, 195), (90, 105, 235))) < 80:
        return None
    terrain = image[340:590, 230:1050]
    return cv2.resize(terrain, (82, 25), interpolation=cv2.INTER_AREA)


def detect_event_ribbons(image):
    """Detect horizontal red choice ribbons `(y1, y2)` inside the right event dialog."""
    x1, y1, x2, y2 = EVENT_RIBBON_ROI
    roi = image[y1:y2, x1:x2].astype(np.int16)
    red = (roi[:, :, 0] > 140) & (roi[:, :, 0] - roi[:, :, 1] > 80) & (roi[:, :, 0] - roi[:, :, 2] > 80)
    row_frac = red.mean(axis=1)
    spans = []
    start = None
    for idx, frac in enumerate(row_frac):
        if frac > 0.35 and start is None:
            start = y1 + idx
        elif frac <= 0.35 and start is not None:
            if y1 + idx - start >= 15:
                spans.append((start, y1 + idx))
            start = None
    if start is not None and y2 - start >= 15:
        spans.append((start, y2))
    return spans


def read_enemy_clarity(image):
    """Read `(current, capacity)` clarity from enemy detail header, or None."""
    crop = image[34:64, 1105:1205]
    gray = crop.max(axis=2)
    rgb = np.stack((gray, gray, gray), axis=2)
    up = cv2.resize(rgb, (rgb.shape[1] * 2, rgb.shape[0] * 2), interpolation=cv2.INTER_CUBIC)
    raw = ENEMY_CLARITY_OCR.ocr([up], direct_ocr=True)
    text = raw[0] if isinstance(raw, list) and raw else str(raw or '')
    return parse_fraction_text(text)


def read_enemy_clarity_cost(image):
    """Read battle clarity cost on the enemy start button (`5..100`), or None."""
    crop = image[610:648, 1140:1205]
    gray = crop.min(axis=2)
    rgb = np.stack((gray, gray, gray), axis=2)
    up = cv2.resize(rgb, (rgb.shape[1] * 2, rgb.shape[0] * 2), interpolation=cv2.INTER_CUBIC)
    raw = ENEMY_COST_OCR.ocr([up], direct_ocr=True)
    text = raw[0] if isinstance(raw, list) and raw else str(raw or '')
    digits = re.findall(r'\d+', text)
    if not digits:
        return None
    val = int(digits[0])
    return val if 5 <= val <= 100 else None


def compute_clarity_wait_minutes(clarity, cost=20, per_point=6, buffer_minutes=2):
    """Compute minutes until clarity reaches `cost` (`6` min/pt + buffer)."""
    if clarity is not None:
        shortfall = max(1, int(cost) - int(clarity[0]))
    else:
        shortfall = max(1, int(cost))
    return shortfall * per_point + buffer_minutes


class ResonanceBookMaze(ResonanceUI):
    """Run one daily/available expedition in the limited-time 书林迷津 roguelike."""

    def run(self):
        self.ui_ensure(page_resonance_activity, skip_first_screenshot=False)
        if not self._open_book_maze_hub():
            logger.info('书林迷津活动页签未出现，跳过本次任务')
            self.ui_goto_main()
            self.config.task_delay(server_update=True)
            return
        entry = self._enter_maze_run()
        if entry == 'no_ticket':
            logger.info('书林迷津今日许可已用完，结束任务')
            self.ui_goto_main()
            self.config.task_delay(server_update=True)
            return
        result = self._run_maze_loop()
        if isinstance(result, tuple) and result[0] == 'no_clarity':
            logger.info('书林迷津澄明度不足，已暂离保留进度，%d 分钟后继续', result[1])
            self.ui_goto_main()
            self.config.task_delay(minute=result[1])
            return
        self.ui_goto_main()
        if result == 'stalled':
            self.config.task_delay(minute=10)
            raise TaskFailed('书林迷津分岔口无进展，已暂离保留进度')
        self.config.task_delay(server_update=True)

    def _open_book_maze_hub(self):
        """Select 书林迷津 in Activity Center; return False if the event tab is absent."""
        if self.appear(assets.BOOK_MAZE_HUB_CHECK, offset=OFFSET):
            return True
        retry = Timer(2)
        for _ in self.loop(timeout=8, skip_first=True):
            if self.appear(assets.BOOK_MAZE_HUB_CHECK, offset=OFFSET):
                return True
            pos = find_book_maze_tab(self.device.image)
            if self.appear(assets.ACTIVITY_LIMITED_TAB, offset=OFFSET) and pos is not None and retry.reached():
                cx, cy = pos
                self.device.click(_box_button((cx - 40, cy - 15, cx + 40, cy + 15), 'BOOK_MAZE_TAB'))
                retry.reset()
        return self.appear(assets.BOOK_MAZE_HUB_CHECK, offset=OFFSET)

    def _in_maze_page(self):
        return (
            any(
                self.appear(btn, offset=(10, 10))
                for btn in (
                    assets.BOOK_MAZE_START_DOORS,
                    assets.BOOK_MAZE_MAP_BTN,
                    assets.BOOK_MAZE_EVENT_HEADER,
                    assets.BOOK_MAZE_ENEMY_CHECK,
                    assets.BOOK_MAZE_BOOK_SELECT_3,
                    assets.BOOK_MAZE_BOOK_SELECT_10,
                    assets.BOOK_MAZE_LANTERN_COPY,
                    assets.BOOK_MAZE_UPGRADE_CHECK,
                    assets.BOOK_MAZE_SHOP_CHECK,
                    assets.BOOK_MAZE_SHOP_CANCEL,
                    assets.BOOK_MAZE_GATE_UNLOCK,
                    assets.BOOK_MAZE_NEW_LANTERN,
                    assets.BOOK_MAZE_LANTERN_POPUP,
                    assets.BOOK_MAZE_CLEAR_RECORD,
                    assets.BOOK_MAZE_LEAVE_CONFIRM,
                    assets.BOOK_MAZE_NO_AP,
                    assets.BOOK_MAZE_COMPLETE,
                    assets.BOOK_MAZE_ABORTED,
                    assets.BOOK_MAZE_STORY_SKIP,
                    assets.OP_TEAM,
                    assets.OP_PAUSE,
                    assets.OP_WIN,
                    assets.OP_DEFEAT,
                )
            )
            or self.appear(assets.BOOK_MAZE_GATE_DISMISS, offset=OFFSET, similarity=0.90)
            or self.appear(assets.BOOK_MAZE_TAP_EXIT, offset=(15, 30))
            or self.appear(assets.BOOK_MAZE_SELECT_CONFIRM, offset=(15, 55))
            or is_maze_lantern_buff_modal(self.device.image)
        )

    def _enter_maze_run(self):
        """Tap 开启奇妙巡游 (and confirm ticket prompt if shown) until entering the maze or seeing 请先购买许可."""
        retry = Timer(2)
        confirm_retry = Timer(2)
        for _ in self.loop(timeout=20, skip_first=True):
            if self.appear(assets.BOOK_MAZE_NO_TICKET, offset=OFFSET):
                return 'no_ticket'
            if self.appear(assets.BOOK_MAZE_TICKET_CONFIRM, offset=OFFSET):
                if confirm_retry.reached():
                    self.device.click(assets.BOOK_MAZE_TICKET_CONFIRM)
                    confirm_retry.reset()
                continue
            if self._in_maze_page():
                return 'entered'
            if self.appear(assets.BOOK_MAZE_HUB_CHECK, offset=OFFSET) and retry.reached():
                self.device.click(assets.BOOK_MAZE_HUB_CHECK)
                retry.reset()
        raise GameStuckError('Resonance Book Maze did not enter or show ticket prompt')

    def _ensure_auto_battle(self, auto_off, auto_retry):
        if self.image_color_count(assets.OP_PAUSE, (255, 255, 255), threshold=50, count=250):
            if (
                self.appear(assets.OP_AUTO_OFF, offset=OFFSET, similarity=0.74)
                and self.image_color_count(assets.OP_AUTO_OFF, (130, 130, 130), threshold=18, count=250)
            ):
                if auto_off.reached() and auto_retry.reached():
                    self.device.click(assets.OP_AUTO_OFF)
                    auto_off.reset()
                    auto_retry.reset()
                return True
        auto_off.reset()
        return False

    def _click_maze_board(self, tracker):
        scene = maze_pawn_surroundings(self.device.image)
        previous = tracker.get('maze_scene')
        if scene is not None and previous is not None:
            if (cv2.absdiff(scene, previous).max(axis=2) > 24).mean() >= 0.15:
                tracker.update(maze_attempts=0, maze_node_idx=0, maze_same_clicks=0, maze_scene=scene)
                tracker['stall'].reset()
                for name in tracker.pop('maze_clicked_nodes', ()):
                    self.device.click_record_remove(name)
        if tracker.get('maze_attempts', 0) >= MAZE_BOARD_MAX_ATTEMPTS:
            if tracker['action_timer'].reached():
                return 'stalled'
            return 'handled'
        if not is_maze_board_bright(self.device.image):
            if self._step_click('maze_dimmed', _box_button(BLANK_TAP_BOX, 'BOOK_MAZE_BLANK_TAP'), 1.5, tracker):
                tracker['maze_attempts'] = tracker.get('maze_attempts', 0) + 1
            return 'handled'
        nodes = detect_maze_nodes(self.device.image)
        if nodes:
            idx = tracker['maze_node_idx'] % len(nodes)
            cx, cy = nodes[idx]
            btn_name = 'BOOK_MAZE_NODE' if idx == 0 else f'BOOK_MAZE_NODE_{idx}'
            target = _box_button((cx - 28, cy - 28, cx + 28, cy + 28), btn_name)
        else:
            target = _box_button(FALLBACK_NODE_BOX, 'BOOK_MAZE_NODE_CENTER')
        max_same = 1 if len(nodes) > 1 else 2
        if self._step_click('maze_board', target, 2.0, tracker):
            if previous is None and scene is not None:
                tracker['maze_scene'] = scene
            tracker['maze_attempts'] = tracker.get('maze_attempts', 0) + 1
            tracker.setdefault('maze_clicked_nodes', set()).add(target.name)
            tracker['maze_same_clicks'] += 1
            if tracker['maze_same_clicks'] >= max_same:
                tracker['maze_node_idx'] += 1
                tracker['maze_same_clicks'] = 0
        return 'handled'

    def _click_event_dialog(self, tracker):
        ribbons = detect_event_ribbons(self.device.image)
        idx = tracker['event_choice_idx']
        if ribbons and idx < len(ribbons):
            y1, y2 = ribbons[idx]
            target = _box_button((820, y1 + 8, 1100, y2 - 8), f'BOOK_MAZE_EVENT_OPT_{idx}')
            if self._step_click('event_dialog', target, 1.5, tracker):
                tracker['event_same_clicks'] += 1
                if tracker['event_same_clicks'] >= 2:
                    tracker['event_choice_idx'] += 1
                    tracker['event_same_clicks'] = 0
            return True
        if self.appear(assets.BOOK_MAZE_BACK, offset=OFFSET):
            self._step_click('event_back', assets.BOOK_MAZE_BACK, 2.0, tracker)
            return True
        return False

    def _step_click(self, state_key, button, interval, tracker):
        if tracker['last_state'] != state_key:
            tracker['last_state'] = state_key
            tracker['event_choice_idx'] = 0
            tracker['event_same_clicks'] = 0
            tracker['upgrade_attempts'] = 0
            tracker['start_doors_confirm'] = 0
            tracker['action_timer'] = Timer(interval)
        if state_key not in ('maze_board', 'maze_dimmed'):
            tracker['stall'].reset()
        if tracker['action_timer'].reached():
            self.device.click(button)  # alas-lint: allow - callers verify frame via self.appear() before clicking.
            tracker['action_timer'].reset()
            tracker['unknown_tap'].reset()
            return True
        return False

    def _handle_recognized_maze_screen(self, tracker):
        """Dispatch one recognized maze screen; return `'done'` when expedition exits cleanly."""
        if self.appear(assets.BOOK_MAZE_COMPLETE, offset=(10, 10)):
            tracker['completed'] = True
            self._step_click('complete', assets.BOOK_MAZE_COMPLETE, 2.0, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_ABORTED, offset=(10, 10)):
            tracker['completed'] = True
            self._step_click('aborted', assets.BOOK_MAZE_ABORTED, 2.0, tracker)
            return 'handled'
        if tracker['completed'] and (
            self.appear(assets.BOOK_MAZE_HUB_CHECK, offset=OFFSET)
            or self.appear(assets.ACTIVITY_LIMITED_TAB, offset=OFFSET)
        ):
            return 'done'
        if self.appear(assets.BOOK_MAZE_NO_AP, offset=OFFSET):
            logger.info('书林迷津行动点数不足，立即结算退出')
            tracker['completed'] = True
            self._step_click('no_ap', assets.BOOK_MAZE_NO_AP, 2.0, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_LEAVE_CONFIRM, offset=OFFSET):
            self._step_click('leave_confirm', assets.BOOK_MAZE_LEAVE_CONFIRM, 2.0, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_CLEAR_RECORD, offset=OFFSET):
            self._step_click('clear_record', _box_button(CLEAR_RECORD_BOX, 'BOOK_MAZE_RECORD_EXIT'), 1.5, tracker)
            return 'handled'
        if self.appear(assets.OP_TEAM, offset=OFFSET):
            self._step_click('op_team', assets.OP_TEAM_START, 2.0, tracker)
            return 'handled'
        if self.appear(assets.OP_PAUSE, offset=OFFSET):
            if tracker['last_state'] != 'combat':
                tracker['battle_freeze'].reset()
                if tracker.get('arrest'):
                    tracker['arrest'] = new_arrest_state()
            tracker['last_state'] = 'combat'
            if tracker['battle_freeze'].check(self.device.image):
                raise GameStuckError('Resonance Book Maze battle screen frozen')
            self.device.stuck_record_clear()
            tracker['stall'].reset()
            tracker['unknown_tap'].reset()
            self._ensure_auto_battle(tracker['auto_off'], tracker['auto_retry'])
            return 'handled'
        if self.appear(assets.BOOK_MAZE_STORY_SKIP, offset=OFFSET):
            self._step_click('story_skip', assets.BOOK_MAZE_STORY_SKIP, 1.5, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_GATE_UNLOCK, offset=OFFSET):
            self._step_click('gate_unlock', assets.BOOK_MAZE_GATE_UNLOCK, 2.0, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_GATE_DISMISS, offset=OFFSET, similarity=0.90):
            self._step_click('gate_dismiss', assets.BOOK_MAZE_GATE_DISMISS, 2.0, tracker)
            return 'handled'
        if (
            self.handle_reward_popup()
            or self.appear(assets.BOOK_MAZE_TAP_EXIT, offset=(15, 30))
        ):
            self._step_click('popup_exit', _box_button(BLANK_TAP_BOX, 'BOOK_MAZE_BLANK_TAP'), 1.5, tracker)
            return 'handled'
        if is_maze_lantern_buff_modal(self.device.image):
            self._step_click('lantern_buff', _box_button(BLANK_TAP_BOX, 'BOOK_MAZE_BLANK_TAP'), 1.5, tracker)
            return 'handled'
        if (
            self.appear(assets.BOOK_MAZE_NEW_LANTERN, offset=OFFSET)
            or self.appear(assets.BOOK_MAZE_LANTERN_POPUP, offset=OFFSET)
        ):
            # `获得新印章` asks to replace a lantern or drop the new one. The trash
            # card is the last slot: one click selects it, the next confirms.
            self._step_click('lantern_discard', _box_button(DISCARD_BOX, 'BOOK_MAZE_LANTERN_DISCARD'), 1.5, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_START_DOORS, offset=OFFSET):
            self._step_click('start_doors', assets.BOOK_MAZE_START_DOORS, 1.5, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_SELECT_CONFIRM, offset=(15, 55)):
            self._step_click('select_confirm', assets.BOOK_MAZE_SELECT_CONFIRM, 2.0, tracker)
            return 'handled'
        for state_key, check_btn, box, btn_name in (
            ('book_3', assets.BOOK_MAZE_BOOK_SELECT_3, CARD_3_FIRST_BOX, 'BOOK_MAZE_CARD_3_FIRST'),
            ('book_10', assets.BOOK_MAZE_BOOK_SELECT_10, CARD_10_FIRST_BOX, 'BOOK_MAZE_CARD_10_FIRST'),
            ('lantern_copy', assets.BOOK_MAZE_LANTERN_COPY, LANTERN_FIRST_BOX, 'BOOK_MAZE_LANTERN_FIRST'),
        ):
            if self.appear(check_btn, offset=OFFSET):
                self._step_click(state_key, _box_button(box, btn_name), 1.5, tracker)
                return 'handled'
        if self.appear(assets.BOOK_MAZE_ENEMY_CHECK, offset=OFFSET):
            clarity = read_enemy_clarity(self.device.image)
            if clarity is not None:
                tracker['last_clarity'] = clarity
            cost = read_enemy_clarity_cost(self.device.image)
            if cost is not None:
                tracker['last_clarity_cost'] = cost
            self._step_click('enemy', assets.BOOK_MAZE_ENEMY_CHECK, 2.0, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_UPGRADE_CHECK, offset=OFFSET):
            if self.appear(assets.BOOK_MAZE_UPGRADE_BTN, offset=OFFSET) and tracker['upgrade_attempts'] < 2:
                if self._step_click('upgrade', assets.BOOK_MAZE_UPGRADE_BTN, 2.0, tracker):
                    tracker['upgrade_attempts'] += 1
            elif self.appear(assets.BOOK_MAZE_BACK, offset=OFFSET):
                self._step_click('upgrade_back', assets.BOOK_MAZE_BACK, 2.0, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_SHOP_CANCEL, offset=OFFSET):
            # A shop card click opens `是否消耗…购买`; cancel it so the run keeps
            # its currency and the dimmed shop page underneath becomes readable.
            if self._step_click('shop_cancel', assets.BOOK_MAZE_SHOP_CANCEL, 2.0, tracker):
                logger.info('书林迷津商店购买确认，取消购买')
            return 'handled'
        if self.appear(assets.BOOK_MAZE_SHOP_CHECK, offset=OFFSET):
            if self.appear(assets.BOOK_MAZE_BACK, offset=OFFSET):
                self._step_click('shop_back', assets.BOOK_MAZE_BACK, 2.0, tracker)
            return 'handled'
        if self.appear(assets.BOOK_MAZE_EVENT_HEADER, offset=OFFSET):
            if self._click_event_dialog(tracker):
                return 'handled'
        if self.appear(assets.BOOK_MAZE_MAP_BTN, offset=OFFSET):
            return self._click_maze_board(tracker)
        if tracker['last_state'] == 'start_doors' and self.appear(assets.BOOK_MAZE_BACK, offset=OFFSET):
            if tracker['start_doors_confirm'] >= 5:
                raise GameStuckError('Resonance Book Maze did not enter after confirming start door')
            if self._step_click('start_doors', assets.BOOK_MAZE_START_DOORS, 1.5, tracker):
                tracker['start_doors_confirm'] += 1
            return 'handled'
        return 'none'

    def _pause_leave_maze(self):
        """Back out of battle card/board via `保存进度/暂离` (or settle if AP ran out)."""
        for _ in self.loop(timeout=25):
            self.device.stuck_record_clear()
            if self.handle_operation_defeat() or self.handle_book_maze_gate_unlock():
                continue
            if (
                self.appear(assets.BOOK_MAZE_HUB_CHECK, offset=OFFSET)
                or self.appear(assets.ACTIVITY_LIMITED_TAB, offset=OFFSET)
            ):
                return True
            if self.handle_reward_popup():
                continue
            if self.appear(assets.BOOK_MAZE_COMPLETE, offset=(10, 10)):
                self.appear_then_click(assets.BOOK_MAZE_COMPLETE, offset=(10, 10), interval=2.0)
                continue
            if self.appear(assets.BOOK_MAZE_ABORTED, offset=(10, 10)):
                self.appear_then_click(assets.BOOK_MAZE_ABORTED, offset=(10, 10), interval=2.0)
                continue
            if self.appear(assets.BOOK_MAZE_CLEAR_RECORD, offset=OFFSET):
                self.device.click(_box_button(CLEAR_RECORD_BOX, 'BOOK_MAZE_RECORD_EXIT'))
                continue
            if self.appear(assets.BOOK_MAZE_NO_AP, offset=OFFSET):
                self.appear_then_click(assets.BOOK_MAZE_NO_AP, offset=OFFSET, interval=2.0)
                continue
            if self.appear(assets.CLARITY_PROMPT, offset=OFFSET):
                self.appear_then_click(assets.CLARITY_PROMPT_CANCEL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.BOOK_MAZE_PAUSE_LEAVE, offset=OFFSET):
                self.appear_then_click(assets.BOOK_MAZE_PAUSE_LEAVE, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.BOOK_MAZE_FORFEIT_CONFIRM, offset=OFFSET):
                self.appear_then_click(assets.BOOK_MAZE_FORFEIT_CONFIRM, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.BOOK_MAZE_LEAVE_CONFIRM, offset=OFFSET):
                self.appear_then_click(assets.BOOK_MAZE_LEAVE_CONFIRM, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.BOOK_MAZE_BACK, offset=OFFSET):
                self.appear_then_click(assets.BOOK_MAZE_BACK, offset=OFFSET, interval=2.0)
                continue
        raise GameStuckError('Resonance Book Maze did not return to hub on pause-leave')

    def _run_maze_loop(self):
        """Drive one complete 书林迷津 run from entrance doors through final completion."""
        arrest_enabled = getattr(self.config, 'ResonanceBookMaze_ArrestPrisoners', False) is True
        tracker = {
            'arrest': new_arrest_state() if arrest_enabled else None,
            'completed': False,
            'last_state': None,
            'upgrade_attempts': 0,
            'start_doors_confirm': 0,
            'last_clarity': None,
            'last_clarity_cost': 20,
            'event_choice_idx': 0,
            'event_same_clicks': 0,
            'maze_node_idx': 0,
            'maze_same_clicks': 0,
            'stall': Timer(60).start(),
            'unknown_tap': Timer(2.5).start(),
            'action_timer': Timer(0),
            'auto_off': Timer(0.5, count=2).start(),
            'auto_retry': Timer(4),
            'battle_freeze': _TransitFreezeGuard(),
        }
        defeated = False
        for _ in self.loop(timeout=1800, skip_first=True):
            if tracker.get('maze_attempts') and tracker['last_state'] not in ('maze_board', 'maze_dimmed'):
                for name in tracker.pop('maze_clicked_nodes', ()):
                    self.device.click_record_remove(name)
                tracker.update(maze_attempts=0, maze_node_idx=0, maze_same_clicks=0, maze_scene=None)
            if self.handle_operation_defeat():
                defeated = True
                continue
            if defeated:
                self._pause_leave_maze()
                logger.info('书林迷津作战失败，结束本次巡游')
                return 'defeat'
            if (
                self.appear(assets.CLARITY_PROMPT, offset=OFFSET)
                or self.appear(assets.CLARITY_RECOVERY_CHECK, offset=OFFSET)
            ):
                mode = getattr(self.config, 'ResonanceBookMaze_UseClarityItem', 'none')
                needed = tracker['last_clarity_cost'] or 20
                if handle_clarity_recovery(self, mode, needed=needed):
                    tracker['last_state'] = None
                    tracker['stall'].reset()
                    tracker['unknown_tap'].reset()
                    self.device.stuck_record_clear()
                    continue
                wait_min = compute_clarity_wait_minutes(tracker['last_clarity'], cost=needed)
                self._pause_leave_maze()
                return ('no_clarity', wait_min)
            arrest = tracker['arrest']
            if (arrest and handle_battle_arrest(self, arrest, self.operation_victory_ready())) or self.handle_operation_victory():
                tracker['last_state'] = 'victory'
                tracker['stall'].reset()
                tracker['unknown_tap'].reset()
                self.device.stuck_record_clear()
                continue
            status = self._handle_recognized_maze_screen(tracker)
            if status == 'done':
                return
            if status == 'stalled':
                logger.warning('书林迷津分岔口尝试 %s 次后仍无进展，暂离保存进度', tracker['maze_attempts'])
                self._pause_leave_maze()
                return 'stalled'
            if status == 'handled':
                self.device.stuck_record_clear()
                continue
            tracker['auto_off'].reset()
            if tracker['stall'].reached():
                raise GameStuckError('Resonance Book Maze stalled without state progress')
            if tracker['unknown_tap'].reached():
                if self.appear(assets.BOOK_MAZE_BACK, offset=OFFSET):
                    self.device.click(assets.BOOK_MAZE_BACK)
                else:
                    self.device.click(_box_button(BLANK_TAP_BOX, 'BOOK_MAZE_BLANK_TAP'))
                tracker['unknown_tap'].reset()
        raise GameStuckError('Resonance Book Maze exceeded 1800s loop timeout')
