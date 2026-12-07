"""Dispatch commissions (铁安协同终端 -> 派遣委托) for 雷索纳斯."""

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
from module.resonance.dispatch_stock import (
    DISPATCH_MATERIALS, dispatch_day, dispatch_time, load_dispatch_stock, save_dispatch_stock,
)
from module.resonance.dispatch_vision import (
    PREVIEW_ITEM_BOX, detail_button, item_template, material_slot, read_dispatch_report,
    read_owned_material,
)
from module.resonance.page import page_resonance_dispatch
from module.resonance.resonance_ui import ResonanceUI


OFFSET = (5, 5)
DISPATCH_TASK_KEYS = ('patrol', 'drill', 'collect', 'materialize', 'enhance')
DISPATCH_CARDS = {
    'patrol': (0, (29, 256)),       # 义务巡逻
    'drill': (1, (276, 504)),       # 战斗演习
    'collect': (2, (522, 750)),     # 思维搜集
    'materialize': (3, (769, 997)), # 思维具现
    'enhance': (4, (1016, 1244)),   # 强化材料搜集
}
CARD_XRANGES = (
    (29, 256),
    (276, 504),
    (522, 750),
    (769, 997),
    (1016, 1244),
)
DURATION_BOXES = {
    '4h': (773, 508, 818, 538),
    '8h': (816, 466, 844, 510),
    '12h': (842, 508, 886, 538),
    '20h': (816, 535, 844, 578),
}
DURATION_MINUTES = {
    '4h': 240,
    '8h': 480,
    '12h': 720,
    '20h': 1200,
}
CREW_COLS = ((46, 141), (156, 251), (265, 360), (374, 470), (484, 579))
CREW_ROWS = ((164, 275, 258, 274), (294, 405, 388, 404), (424, 535, 518, 534))
CREW_SLOTS = tuple(
    (r_idx, c_idx, (x1 + 8, y1 + 8, x2 - 8, y2 - 8), (x1 + 4, ny1, x2 - 4, ny2))
    for r_idx, (y1, y2, ny1, ny2) in enumerate(CREW_ROWS)
    for c_idx, (x1, x2) in enumerate(CREW_COLS)
)
ROW0_SLOTS = CREW_SLOTS[:5]
ROW1_SLOTS = CREW_SLOTS[5:10]

def _box_button(box, name):
    return Button(area=box, color=(), button=box, name=name)


PLUS_SLOT_BTN = _box_button((128, 550, 174, 598), 'DISPATCH_PLUS_0')
CLAIM_BTN = _box_button((950, 618, 1150, 658), 'DISPATCH_CLAIM')
MATERIAL_PREVIEW_BTN = _box_button((992, 490, 1046, 544), 'DISPATCH_MATERIAL_PREVIEW')

TEAM_COUNT_OCR = Ocr(
    (555, 42, 625, 75),
    lang='cnocr', threshold=128, alphabet='0123456789/', name='Dispatch teams',
)
CARD_TIME_OCRS = tuple(
    Ocr(
        (cx1 + 51, 215, cx1 + 176, 255),
        lang='cnocr', threshold=128, alphabet='0123456789:', name=f'Dispatch card time {idx}',
    )
    for idx, (cx1, _) in enumerate(CARD_XRANGES)
)


_TASK_TEMPLATE_CACHE = {}


def _load_task_template(task_key):
    """Return cached icon+title RGB patch for one of the 5 dispatch tasks."""
    tpl = _TASK_TEMPLATE_CACHE.get(task_key)
    if tpl is None:
        asset = getattr(assets, f'TEMPLATE_DISPATCH_{task_key.upper()}')
        tpl = load_image(asset.file)
        _TASK_TEMPLATE_CACHE[task_key] = tpl
    return tpl


def classify_card_state(image, card_idx):
    """Classify card header banner as 'idle' (blue), 'active' (orange/yellow), or 'other'."""
    cx1, cx2 = CARD_XRANGES[card_idx]
    mean_rgb = image[86:103, cx1 + 20:cx2 - 20].mean(axis=(0, 1))
    r, g, b = float(mean_rgb[0]), float(mean_rgb[1]), float(mean_rgb[2])
    if b > 190 and b - r > 90:
        return 'idle'
    if r > 190 and g > 130 and b < 90:
        return 'active'
    return 'other'


def count_active_cards(image):
    """Count currently running (orange/yellow header) dispatch cards across slots 0..4."""
    return sum(1 for idx in range(len(CARD_XRANGES)) if classify_card_state(image, idx) == 'active')


def is_card_selected(image, card_idx):
    """Return True if card_idx displays the white outer selection corner brackets."""
    cx1, cx2 = CARD_XRANGES[card_idx]
    corners = (
        image[72:84, max(0, cx1 - 12):cx1 + 12],
        image[72:84, cx2 - 12:min(image.shape[1], cx2 + 12)],
        image[368:382, max(0, cx1 - 12):cx1 + 12],
        image[368:382, cx2 - 12:min(image.shape[1], cx2 + 12)],
    )
    white = sum(
        int(np.count_nonzero((c[:, :, 0] > 220) & (c[:, :, 1] > 220) & (c[:, :, 2] > 220)))
        for c in corners
    )
    return white >= 80


def find_idle_task_slot(image, task_key):
    """Find the slot index (0..4) of an idle card matching task_key via icon+title template."""
    tpl = _load_task_template(task_key)
    best_slot = None
    best_score = 0.85
    for idx, (cx1, cx2) in enumerate(CARD_XRANGES):
        if classify_card_state(image, idx) != 'idle':
            continue
        roi = image[120:262, cx1 + 45:cx2 - 45]
        score = float(cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED).max())
        if score >= best_score:
            best_score = score
            best_slot = idx
    return best_slot


def is_duration_selected(image, duration):
    """Return True if the requested dispatch duration pill is highlighted yellow/orange."""
    x1, y1, x2, y2 = DURATION_BOXES[duration]
    mean_rgb = image[y1:y2, x1:x2].mean(axis=(0, 1))
    return bool(mean_rgb[0] > 170 and (float(mean_rgb[0]) - float(mean_rgb[2])) > 100)


def is_portrait_selected(image, nameplate_box):
    """Return True if the crew portrait nameplate strip is highlighted blue."""
    x1, y1, x2, y2 = nameplate_box
    mean_rgb = image[y1:y2, x1:x2].mean(axis=(0, 1))
    return bool(mean_rgb[2] > 190 and (float(mean_rgb[2]) - float(mean_rgb[0])) > 70)


def is_recall_red_visible(image):
    """Return True if the red '召回' button is shown in the bottom-right action slot."""
    roi = image[605:665, 930:1220]
    r = roi[:, :, 0].astype(np.int16)
    g = roi[:, :, 1].astype(np.int16)
    b = roi[:, :, 2].astype(np.int16)
    mask = (r > 120) & (g < 100) & (r - g > 80) & (r - b > 80)
    return int(np.count_nonzero(mask)) >= 5000


def is_send_yellow_visible(image):
    """Return True if the bottom-right '派遣' button is active yellow."""
    mean_rgb = image[618:658, 925:1055].mean(axis=(0, 1))
    return bool(mean_rgb[0] > 100 and (float(mean_rgb[0]) - float(mean_rgb[2])) > 60)


def parse_team_count(image):
    """Parse '当前委托队伍 used/total' from the header; return (used, total) or None."""
    text = TEAM_COUNT_OCR.ocr(image)
    match = re.search(r'(\d+)\s*/\s*(\d+)', str(text))
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def parse_card_remaining_minutes(image, card_idx):
    """Parse remaining HH:MM:SS on an active dispatch card into rounded-up minutes."""
    text = CARD_TIME_OCRS[card_idx].ocr(image)
    match = re.search(r'(\d{2}):?(\d{2}):?(\d{2})', str(text))
    if not match:
        return None
    hours, minutes, seconds = int(match.group(1)), int(match.group(2)), int(match.group(3))
    return hours * 60 + minutes + (1 if seconds > 0 else 0)


class ResonanceDispatch(ResonanceUI):
    """Claim finished dispatches and send up to 2 squads on configured commissions."""

    _dispatch_stock = None

    def _save_stock(self, record):
        if not save_dispatch_stock(self.config.config_name, self._dispatch_stock, record):
            self.config.task_delay(minute=5)
            raise TaskFailed('Dispatch inventory changed concurrently')
        self._dispatch_stock = record

    def _read_material_detail(self, key):
        button = detail_button(key)
        x1, y1, x2, y2 = PREVIEW_ITEM_BOX
        retry = Timer(1).start()
        previous = amount = None
        for image in self.loop(timeout=8):
            if self.appear(button, offset=OFFSET):
                amount = read_owned_material(image)
                if amount is not None and amount == previous:
                    break
                previous, amount = amount, None
            elif self.ui_page_appear(page_resonance_dispatch, offset=OFFSET):
                previous = None
                if retry.reached() and item_template(key).match(image[y1:y2, x1:x2], similarity=0.85):
                    self.device.click(MATERIAL_PREVIEW_BTN)
                    retry.reset()

        for _ in self.loop(timeout=5):
            if self.appear_then_click(button, offset=OFFSET, interval=1):
                continue
            if self.ui_page_appear(page_resonance_dispatch, offset=OFFSET):
                return amount
        return None

    def _calibrate_stock(self):
        day = dispatch_day()
        if self._dispatch_stock and self._dispatch_stock.get('day') == day:
            return
        stock = {}
        for key in DISPATCH_MATERIALS:
            for image in self.loop(timeout=4):
                slot = material_slot(image, key, CARD_XRANGES)
                if slot is not None and self.ui_page_appear(page_resonance_dispatch, offset=OFFSET):
                    break
            else:
                return
            if not self._select_card(slot):
                return
            amount = self._read_material_detail(key)
            if amount is None:
                return
            stock[key] = amount
        now = dispatch_time()
        if dispatch_day(now) == day:
            timestamp = now.isoformat(timespec='seconds')
            self._save_stock(dict(day=day, stock=stock, calibrated_at=timestamp, updated_at=timestamp))

    def _non_idle_materials(self, image):
        active = set()
        for key in DISPATCH_MATERIALS:
            slot = material_slot(image, key, CARD_XRANGES)
            if slot is None:
                return None
            if classify_card_state(image, slot) != 'idle':
                active.add(key)
        return active

    def _read_claim_report(self):
        previous = None
        for image in self.loop(timeout=2):
            if self.appear(assets.DISPATCH_REPORT, offset=OFFSET):
                rewards = read_dispatch_report(image)
                if rewards is not None and rewards == previous:
                    return rewards
                previous = rewards
            elif self.ui_page_appear(page_resonance_dispatch, offset=OFFSET):
                break
            else:
                previous = None
        return None

    def _finish_stock_claim(self, before, uncertain_before, report):
        after = self._non_idle_materials(self.device.image)
        if before is None or after is None or before - after != report.keys():
            return False
        record = dict(self._dispatch_stock, uncertain=uncertain_before)
        if report:
            record['stock'] = {key: amount + report.get(key, 0) for key, amount in record['stock'].items()}
            record['updated_at'] = dispatch_time().isoformat(timespec='seconds')
        self._save_stock(record)
        return True

    def _select_card(self, card_idx):
        """Tap one of the 5 top dispatch cards and wait until its white selection brackets appear."""
        cx1, cx2 = CARD_XRANGES[card_idx]
        card_btn = _box_button((cx1 + 30, 140, cx2 - 30, 280), f'DISPATCH_CARD_{card_idx}')
        retry = Timer(1.2)
        for _ in self.loop(timeout=8):
            if self.handle_reward_popup() or self.appear_then_click(assets.DISPATCH_REPORT, offset=OFFSET, interval=2):
                # Popups swallow card clicks during transitions; re-click immediately once clear.
                retry = Timer(1.2)
                continue
            if self.ui_page_appear(page_resonance_dispatch, offset=OFFSET):
                if is_card_selected(self.device.image, card_idx):
                    return True
                if retry.reached():
                    self.device.click(card_btn)
                    retry.reset()
        logger.warning('Resonance dispatch card %d was not selected', card_idx)
        return False

    def _inspect_and_claim_card(self, card_idx):
        """Select a non-idle card; return ('running', minutes) or claim it and return ('claimed', None)."""
        if not self._select_card(card_idx):
            return 'idle', None

        settle = Timer(1.2)
        closed_report = False
        clicked_claim = False
        tracking = self._dispatch_stock and self._dispatch_stock.get('day') == dispatch_day()
        before = report = None
        uncertain_before = False
        for _ in self.loop(timeout=12):
            if self.appear(assets.DISPATCH_REPORT, offset=OFFSET):
                if tracking and clicked_claim and not closed_report and report is None:
                    report = self._read_claim_report()
                if self.appear_then_click(assets.DISPATCH_REPORT, offset=OFFSET, interval=2):
                    closed_report = clicked_claim
                    settle.reset()
            elif self.ui_additional():
                continue
            elif self.ui_page_appear(page_resonance_dispatch, offset=OFFSET):
                if closed_report:
                    if not tracking or (report is not None and self._finish_stock_claim(before, uncertain_before, report)):
                        return 'claimed', None
                    if report is None or settle.reached():
                        logger.warning('Dispatch report did not reconcile with the completed cards')
                        return 'claimed', None
                    continue
                if clicked_claim or not is_card_selected(self.device.image, card_idx):
                    # The cards can reset while the report is still opening.
                    continue
                if self.appear(assets.DISPATCH_RECALL, offset=OFFSET) or is_recall_red_visible(self.device.image):
                    return 'running', parse_card_remaining_minutes(self.device.image, card_idx)
                if classify_card_state(self.device.image, card_idx) == 'idle':
                    return 'claimed', None
                if any(is_duration_selected(self.device.image, dur) for dur in DURATION_BOXES):
                    return 'idle', None
                if tracking:
                    before = self._non_idle_materials(self.device.image)
                    uncertain_before = self._dispatch_stock.get('uncertain', False)
                    # Persist uncertainty in case the process stops after the claim takes effect.
                    self._save_stock(dict(self._dispatch_stock, uncertain=True))
                self.device.click(CLAIM_BTN)
                clicked_claim = True
        if clicked_claim:
            self.config.task_delay(minute=5)
            raise TaskFailed('Dispatch report did not open and return to the dispatch page')
        return 'idle', None

    def _next_unseen_non_idle_slot(self, seen):
        """Return first slot index not in seen whose header is non-idle, or None."""
        for card_idx in range(len(CARD_XRANGES)):
            if card_idx not in seen and classify_card_state(self.device.image, card_idx) != 'idle':
                return card_idx
        return None

    def claim_completed_and_scan(self):
        """Inspect non-idle cards cleanly across card shifts, claiming finished ones."""
        seen = set()
        running_by_slot = {}
        for _ in range(10):
            card_idx = self._next_unseen_non_idle_slot(seen)
            if card_idx is None:
                break
            status, mins = self._inspect_and_claim_card(card_idx)
            if status == 'running':
                seen.add(card_idx)
                if mins is not None:
                    running_by_slot[card_idx] = mins
            elif status == 'claimed':
                # Claiming reorders cards back to idle order, so rescan running slots cleanly.
                seen.clear()
                running_by_slot.clear()
            else:
                seen.add(card_idx)
        return list(running_by_slot.values())

    def _select_duration(self, duration):
        """Select desired duration ('4h', '8h', '12h', '20h') on the bottom diamond selector."""
        btn = _box_button(DURATION_BOXES[duration], f'DISPATCH_DUR_{duration}')
        retry = Timer(1.2)
        for _ in self.loop(timeout=8):
            if self.ui_page_appear(page_resonance_dispatch, offset=OFFSET):
                if is_duration_selected(self.device.image, duration):
                    return
                if retry.reached():
                    self.device.click(btn)
                    retry.reset()
        raise GameStuckError(f'Resonance dispatch duration {duration} was not selected')

    def _open_crew_drawer(self):
        """Click the first member '+' slot to expand 选择派遣队员."""
        retry = Timer(1.5)
        for _ in self.loop(timeout=10):
            if self.appear(assets.DISPATCH_CREW_DRAWER, offset=OFFSET):
                return
            if self.ui_page_appear(page_resonance_dispatch, offset=OFFSET) and retry.reached():
                self.device.click(PLUS_SLOT_BTN)
                retry.reset()
        raise GameStuckError('Resonance dispatch crew drawer did not open')

    def _click_crew_row(self, slots):
        """Click unselected crew portraits in one row, wait for highlight, and return selected count."""
        clicked_slots = []
        for row_idx, col_idx, click_box, nameplate_box in slots:
            if not is_portrait_selected(self.device.image, nameplate_box):
                btn = _box_button(click_box, f'DISPATCH_CREW_{row_idx}_{col_idx}')
                if self.appear(assets.DISPATCH_CREW_DRAWER, offset=OFFSET):
                    self.device.click(btn)
                    clicked_slots.append(nameplate_box)
        if not clicked_slots:
            return sum(1 for _, _, _, nb in slots if is_portrait_selected(self.device.image, nb))
        settle = Timer(0.6).start()
        for _ in self.loop(skip_first=False, timeout=2):
            if all(is_portrait_selected(self.device.image, nb) for nb in clicked_slots) or settle.reached():
                break
        return sum(1 for _, _, _, nb in slots if is_portrait_selected(self.device.image, nb))

    def _pick_five_crew(self):
        """Directly select the top 5 available members (Row 0, or Row 1 if Row 0 is all busy)."""
        self._open_crew_drawer()
        picked = self._click_crew_row(ROW0_SLOTS)
        if 0 < picked < 5:
            picked = self._click_crew_row(ROW0_SLOTS)
        elif picked == 0:
            picked = self._click_crew_row(ROW1_SLOTS)
        return picked

    def _close_crew_drawer(self):
        """Close 选择派遣队员 via its '<' handle tab."""
        self.interval_clear(assets.DISPATCH_CREW_DRAWER)
        for _ in self.loop(timeout=8):
            if self.appear(assets.DISPATCH_CREW_DRAWER, offset=OFFSET):
                self.appear_then_click(assets.DISPATCH_CREW_DRAWER, offset=OFFSET, interval=1.5)
            else:
                return
        raise GameStuckError('Resonance dispatch crew drawer did not close')

    def _send_dispatch(self, active_before):
        """Click bright yellow '派遣' until active card count rises or red '召回' appears."""
        self.interval_clear(assets.DISPATCH_SEND_READY)
        for _ in self.loop(timeout=12):
            if self.handle_reward_popup() or self.appear_then_click(assets.DISPATCH_REPORT, offset=OFFSET, interval=2):
                continue
            if self.ui_page_appear(page_resonance_dispatch, offset=OFFSET):
                if (count_active_cards(self.device.image) > active_before
                        or self.appear(assets.DISPATCH_RECALL, offset=OFFSET)
                        or is_recall_red_visible(self.device.image)):
                    return True
                if (self.appear(assets.DISPATCH_SEND_READY, offset=OFFSET)
                        and is_send_yellow_visible(self.device.image)):
                    self.appear_then_click(assets.DISPATCH_SEND_READY, offset=OFFSET, interval=2)
        return False

    def dispatch_task(self, task_key, duration):
        """Locate task_key dynamically, pick 5 crew and duration, and dispatch; return minutes or None."""
        card_idx = find_idle_task_slot(self.device.image, task_key)
        if card_idx is None:
            return None
        active_before = count_active_cards(self.device.image)
        if not self._select_card(card_idx):
            return None
        if classify_card_state(self.device.image, card_idx) != 'idle':
            return None
        self._select_duration(duration)
        picked = self._pick_five_crew()
        self._close_crew_drawer()
        if not is_card_selected(self.device.image, card_idx):
            logger.warning('琐呐派遣委托 %s (槽位%d) 未保持选中状态，放弃派遣', task_key, card_idx)
            return None
        if picked < 1:
            logger.warning('琐呐派遣委托 %s 未选到可用队员，跳过', task_key)
            return None
        if self._send_dispatch(active_before):
            logger.info('琐呐派遣委托已出发: %s (槽位%d, %s, %d人)', task_key, card_idx, duration, picked)
            return DURATION_MINUTES[duration]
        return None

    def run(self):
        """Claim completed dispatches, dispatch up to 2 configured tasks, return to main, and schedule."""
        smart = self.config.ResonanceDispatch_SmartBalance is True
        self._dispatch_stock = load_dispatch_stock(self.config.config_name) if smart else None
        self.ui_ensure(page_resonance_dispatch, skip_first_screenshot=False)
        remaining = self.claim_completed_and_scan()

        tasks = []
        calibration_failed = False
        if smart:
            self._calibrate_stock()
            record = self._dispatch_stock
            calibration_failed = not record or record.get('day') != dispatch_day()
            if not calibration_failed and not record.get('uncertain'):
                tasks = sorted(DISPATCH_MATERIALS, key=record['stock'].get)
            else:
                logger.warning('Dispatch smart balance is waiting for verified inventory')
        else:
            for key in (self.config.ResonanceDispatch_Task1, self.config.ResonanceDispatch_Task2):
                if key in DISPATCH_CARDS and key not in tasks:
                    tasks.append(key)

        duration = self.config.ResonanceDispatch_Duration
        if duration not in DURATION_BOXES:
            duration = '12h'

        team_info = parse_team_count(self.device.image)
        used, total = team_info if team_info is not None else (len(remaining), 2)

        for task_key in tasks:
            if used >= total:
                break
            if find_idle_task_slot(self.device.image, task_key) is None:
                continue
            mins = self.dispatch_task(task_key, duration)
            if mins is not None:
                remaining.append(mins)
                used += 1

        self.ui_goto_main()
        if calibration_failed:
            delay = min(15, max(5, min(remaining) + 1)) if remaining else 15
            self.config.task_delay(minute=delay)
            raise TaskFailed('Dispatch inventory calibration could not be verified')
        if remaining:
            delay = max(5, min(remaining) + 1)
            logger.info('琐呐派遣委托完成，预计 %d 分钟后收取', delay)
            self.config.task_delay(minute=delay)
        else:
            logger.info('琐呐派遣委托完成，当前无进行中队伍')
            self.config.task_delay(server_update=True)
