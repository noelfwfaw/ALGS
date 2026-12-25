"""Fatigue recovery (bento, rest area soda, items) and recovery-time scheduling."""

from datetime import datetime, timedelta
import json
import math
import os

import cv2
import numpy as np

from module.base.timer import Timer
from module.exception import GameStuckError
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.map_nav import _make_point_button
from module.resonance.page import (
    page_resonance_bento, page_resonance_fatigue, page_resonance_rest_area, page_resonance_rest_drink,
)
from module.resonance.profile import ResonanceProfile
from module.resonance.route import _calc_fatigue
from module.resonance.trade import parse_fatigue_text, parse_fraction_text

OFFSET = (5, 5)
FATIGUE_RECOVERY_MIN_PER_POINT = 6
REST_AREA_MIN_FATIGUE = 300
REST_AREA_MAX_DRINKS = 6
SILVER_MAX_DRINKS = 18
SILVER_OFFSET = (10, 10)
BENTO_MIN_FATIGUE = 180
BENTO_LATE_MIN_FATIGUE = 60
REST_AREA_CITIES = ('七号自由港', '澄明数据中心', '修格里城', '岚心城', '海角城', '贡露城')
from module.resonance.state_store import is_default_path, load_section, update_section

_DEFAULT_DAILY_STATE_PATH = os.path.join('config', 'state', 'resonance_daily_state.json')
DAILY_STATE_PATH = _DEFAULT_DAILY_STATE_PATH
BENTO_FATIGUE_AREA = (1185, 23, 1254, 44)
SKIP_NO_PROMPT_INNER = (547, 657, 570, 679)

FATIGUE_ITEM_TIERS = {
    'none': (),
    'lollipop': ('lollipop',),
    'lollipop_gum': ('lollipop', 'gum'),
    'all': ('lollipop', 'gum', 'cactus'),
}

# Only safe consumables are listed; 桦石 (-150) is never auto-spent.
FATIGUE_ITEMS = (
    ('lollipop', 60, (573, 155, 745, 325)),
    ('gum', 100, (814, 155, 986, 325)),
    ('cactus', 900, (573, 412, 745, 582)),
)

FATIGUE_ITEM_BTN = {
    'lollipop': assets.FATIGUE_LOLLIPOP,
    'gum': assets.FATIGUE_GUM,
    'cactus': assets.FATIGUE_CACTUS,
}

FATIGUE_CNT_OCR = Ocr([], lang='azur_lane', threshold=128, alphabet='0123456789', name='Fatigue item count')
BENTO_FATIGUE_OCR = Ocr([], lang='cnocr', threshold=128, alphabet='0123456789/', name='Bento fatigue')
REST_DRINK_FATIGUE_OCR = Ocr(
    (1085, 325, 1185, 358), lang='cnocr', threshold=128, alphabet='0123456789/',
    name='Rest drink fatigue',
)
FATIGUE_CONFIRM_QTY_OCR = Ocr(
    (575, 452, 705, 482), lang='cnocr', threshold=128, alphabet='0123456789/',
    name='Fatigue confirm qty',
)
FATIGUE_CONFIRM_QTY_2X_OCR = Ocr(
    [], lang='cnocr', threshold=128, alphabet='0123456789/',
    name='Fatigue confirm qty 2x',
)
SILVER_STOCK_OCR = Ocr(
    (580, 388, 700, 416), lang='cnocr', letter=(255, 255, 255), threshold=128, alphabet='0123456789/',
    name='Rest silver branch stock',
)


def normalize_fatigue_item_mode(value):
    """Normalize config option (legacy bool or tier name) into one of FATIGUE_ITEM_TIERS keys."""
    if isinstance(value, bool):
        return 'all' if value else 'none'
    text = str(value or 'none').strip().lower()
    if text in ('true', 'yes', '1'):
        return 'all'
    if text in FATIGUE_ITEM_TIERS:
        return text
    return 'none'


def parse_fatigue_qty_text(text, known_max=None):
    """Parse `<cur>/<max>` from confirm dialog, recovering `/` -> `1` misreads when `known_max` is known."""
    frac = parse_fraction_text(text)
    if frac is not None:
        return frac
    if not known_max or int(known_max) <= 0:
        return None
    max_qty = int(known_max)
    digits = ''.join(ch for ch in str(text or '') if ch.isdigit())
    max_str = str(max_qty)
    if digits.endswith(max_str):
        prefix = digits[:-len(max_str)]
        if len(prefix) >= 2 and prefix.endswith('1'):
            cur = int(prefix[:-1])
            if 1 <= cur <= max_qty:
                return cur, max_qty
    return None


def read_fatigue_confirm_qty(image, known_max=None, ocr=None):
    """Read `(cur, max)` from the '请选择补充次数' modal with 2x upscale fallback."""
    primary = ocr or FATIGUE_CONFIRM_QTY_OCR
    raw = primary.ocr(image)
    frac = parse_fraction_text(raw)
    if frac is not None:
        return frac
    raw2 = ''
    if (image is not None and len(getattr(image, 'shape', ())) >= 2
            and image.shape[0] >= 482 and image.shape[1] >= 705):
        up = cv2.resize(image[452:482, 575:705], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        res2 = FATIGUE_CONFIRM_QTY_2X_OCR.ocr([up], direct_ocr=True)
        raw2 = res2[0] if isinstance(res2, list) and res2 else str(res2 or '')
        frac = parse_fraction_text(raw2)
        if frac is not None:
            return frac
    return parse_fatigue_qty_text(raw2 or raw, known_max=known_max)


def server_day_key(now=None):
    """Return YYYY-MM-DD key anchored at 05:00 server reset."""
    now = now or datetime.now()
    return (now - timedelta(hours=5)).strftime('%Y-%m-%d')


def _use_consolidated_daily(path):
    return (path is None or is_default_path(path, _DEFAULT_DAILY_STATE_PATH)) and is_default_path(
        DAILY_STATE_PATH, _DEFAULT_DAILY_STATE_PATH
    )


def _daily_flag_done(key, path, now, config_name=None):
    if _use_consolidated_daily(path):
        data = load_section(
            config_name or 'default', 'daily', {},
            legacy_path=_DEFAULT_DAILY_STATE_PATH,
        )
        return isinstance(data, dict) and data.get(key) == server_day_key(now)
    target = DAILY_STATE_PATH if path is None else path
    if not os.path.exists(target):
        return False
    try:
        with open(target, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return isinstance(data, dict) and data.get(key) == server_day_key(now)
    except (OSError, ValueError):
        return False


def _mark_daily_flag(key, path, now, config_name=None):
    day = server_day_key(now)
    if _use_consolidated_daily(path):
        def _mutate(current):
            data = dict(current) if isinstance(current, dict) else {}
            data[key] = day
            return data, None

        update_section(
            config_name or 'default', 'daily', _mutate, default={},
            legacy_path=_DEFAULT_DAILY_STATE_PATH,
        )
        return
    target = DAILY_STATE_PATH if path is None else path
    folder = os.path.dirname(target)
    if folder:
        os.makedirs(folder, exist_ok=True)
    data = {}
    if os.path.exists(target):
        try:
            with open(target, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            pass
    data[key] = day
    tmp = target + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, target)


def is_rest_area_done_today(path=None, now=None, config_name=None):
    """Return True if rest-area soda quota is already recorded done for today's 05:00 reset."""
    return _daily_flag_done('rest_area_date', path, now, config_name=config_name)


def mark_rest_area_done(path=None, now=None, config_name=None):
    """Record rest-area soda quota as completed for today's 05:00 reset."""
    _mark_daily_flag('rest_area_date', path, now, config_name=config_name)


def is_silver_branch_exhausted_today(path=None, now=None, config_name=None):
    """Return True if 银枝 could not pay for another soda today (stock short or unreadable)."""
    return _daily_flag_done('silver_branch_date', path, now, config_name=config_name)


def mark_silver_branch_exhausted(path=None, now=None, config_name=None):
    """Record that 银枝 sodas are unavailable until the next 05:00 reset."""
    _mark_daily_flag('silver_branch_date', path, now, config_name=config_name)


def bento_slot_key(now=None):
    """Return '<YYYY-MM-DD>:<05|12|18>' key for the 05:00/12:00/18:00 free bento refresh slots."""
    current = now or datetime.now()
    hour = current.hour
    if 5 <= hour < 12:
        slot = '05'
    elif 12 <= hour < 18:
        slot = '12'
    else:
        slot = '18'
    return '%s:%s' % (server_day_key(current), slot)


def bento_min_fatigue(now=None, soda_pending=False):
    """Return minimum used fatigue required before proactively visiting the bento cabinet."""
    current = now or datetime.now()
    if current.hour >= 18 or current.hour < 5:
        return BENTO_LATE_MIN_FATIGUE
    if soda_pending:
        return REST_AREA_MIN_FATIGUE + BENTO_MIN_FATIGUE
    return BENTO_MIN_FATIGUE


def is_bento_done_for_slot(path=None, now=None, config_name=None):
    """Return True if the current refresh slot's free bento check has already been recorded."""
    if _use_consolidated_daily(path):
        data = load_section(
            config_name or 'default', 'daily', {},
            legacy_path=_DEFAULT_DAILY_STATE_PATH,
        )
        return isinstance(data, dict) and data.get('bento_slot') == bento_slot_key(now)
    target = DAILY_STATE_PATH if path is None else path
    if not os.path.exists(target):
        return False
    try:
        with open(target, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return isinstance(data, dict) and data.get('bento_slot') == bento_slot_key(now)
    except (OSError, ValueError):
        return False


def mark_bento_done(path=None, now=None, config_name=None):
    """Record the current refresh slot's free bento check while preserving other daily keys."""
    slot = bento_slot_key(now)
    if _use_consolidated_daily(path):
        def _mutate(current):
            data = dict(current) if isinstance(current, dict) else {}
            data['bento_slot'] = slot
            return data, None

        update_section(
            config_name or 'default', 'daily', _mutate, default={},
            legacy_path=_DEFAULT_DAILY_STATE_PATH,
        )
        return
    target = DAILY_STATE_PATH if path is None else path
    folder = os.path.dirname(target)
    if folder:
        os.makedirs(folder, exist_ok=True)
    data = {}
    if os.path.exists(target):
        try:
            with open(target, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            pass
    data['bento_slot'] = slot
    tmp = target + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, target)


def nearest_rest_area_city(current_city, roles, data):
    """Return (nearest_rest_city, travel_fatigue) among the 6 Rest Area cities."""
    if current_city in REST_AREA_CITIES:
        return current_city, 0
    return min(
        ((city, _calc_fatigue(current_city, city, roles, data)) for city in REST_AREA_CITIES),
        key=lambda x: x[1],
    )


def is_skip_no_prompt_checked(image):
    """Return True when '下次跳过时不再提示' checkbox on the skip modal shows a checkmark."""
    x1, y1, x2, y2 = SKIP_NO_PROMPT_INNER
    return int((image[y1:y2, x1:x2].min(axis=2) > 180).sum()) >= 35


def parse_fatigue_items(image):
    """Parse owned stock of lollipop, gum, and cactus from FATIGUE POINT modal."""
    results = []
    for key, recover, (x1, y1, x2, y2) in FATIGUE_ITEMS:
        pill = image[y1 + 70:y1 + 105, x1 + 30:x2 - 30]
        if int((pill.min(axis=2) > 220).sum()) >= 400:
            results.append({'key': key, 'recover': recover, 'owned': 0})
            continue
        crop = image[y2 - 40:y2 - 4, x2 - 55:x2 - 4]
        min_ch = crop.min(axis=2)
        up = np.repeat(np.repeat(min_ch, 2, axis=0), 2, axis=1)
        rgb = np.stack((up, up, up), axis=2)
        raw = FATIGUE_CNT_OCR.ocr([rgb], direct_ocr=True)
        text = raw[0] if isinstance(raw, list) and raw else ''
        digits = ''.join(ch for ch in str(text) if ch.isdigit())
        results.append({'key': key, 'recover': recover, 'owned': int(digits) if digits else 0})
    return results


def choose_fatigue_item_plan(cur_fatigue, needed_drop, items, allowed_keys=None):
    """Choose highest-priority allowed consumable and count to drop `needed_drop`."""
    if needed_drop <= 0:
        return None
    allowed = None if allowed_keys is None else set(allowed_keys)
    for item in items:
        if allowed is not None and item.get('key') not in allowed:
            continue
        owned = item.get('owned', 0)
        if owned <= 0:
            continue
        recover = item['recover']
        want = max(1, int(math.ceil(needed_drop / float(recover))))
        if cur_fatigue >= recover:
            max_useful = max(cur_fatigue // recover, want if needed_drop <= cur_fatigue else cur_fatigue // recover)
            count = min(owned, want, max(1, max_useful))
        else:
            count = 1
        return item['key'], count
    return None


def compute_fatigue_recovery_minutes(cur_fatigue, max_fatigue, needed_fatigue, buffer_minutes=2):
    """Compute wait minutes until natural fatigue recovery (6 min/pt) allows `needed_fatigue`."""
    remaining = max(0, max_fatigue - cur_fatigue)
    shortfall = needed_fatigue - remaining
    if shortfall <= 0:
        return 0
    return shortfall * FATIGUE_RECOVERY_MIN_PER_POINT + buffer_minutes


def next_fatigue_refresh_minutes(now=None, use_bento=True, margin_minutes=1):
    """Return minutes until the next 05:00 reset (or 05:00/12:00/18:00 bento refresh)."""
    current = now or datetime.now()
    hours = (5, 12, 18) if use_bento else (5,)
    candidates = []
    for day_offset in (0, 1):
        base = (current + timedelta(days=day_offset)).replace(minute=margin_minutes, second=0, microsecond=0)
        for hour in hours:
            dt = base.replace(hour=hour)
            if dt > current:
                candidates.append(dt)
    target = min(candidates)
    return max(1, int(math.ceil((target - current).total_seconds() / 60.0))), target


class ResonanceFatigue(ResonanceProfile):
    """Controller for recovering fatigue via bento, rest area soda, and safe items."""

    def read_bento_fatigue(self):
        """Read (cur, max) fatigue from the bento cabinet top-right bar."""
        x1, y1, x2, y2 = BENTO_FATIGUE_AREA
        crop = self.device.image[y1:y2, x1:x2]
        gray = crop.max(axis=2)
        up = np.repeat(np.repeat(gray, 2, axis=0), 2, axis=1)
        rgb = np.stack((up, up, up), axis=2)
        raw = BENTO_FATIGUE_OCR.ocr([rgb], direct_ocr=True)
        text = raw[0] if isinstance(raw, list) and raw else str(raw or '')
        fatigue = parse_fatigue_text(text, known_max=getattr(self, '_last_max_fatigue', None))
        if fatigue is not None:
            self._last_max_fatigue = fatigue[1]
        return fatigue

    def read_rest_drink_fatigue(self):
        """Read (cur, max) fatigue from the rest-area drink selection bar."""
        fatigue = parse_fatigue_text(REST_DRINK_FATIGUE_OCR.ocr(self.device.image), known_max=getattr(self, '_last_max_fatigue', None))
        if fatigue is not None:
            self._last_max_fatigue = fatigue[1]
        return fatigue

    def use_bento_cabinet(self):
        """Navigate to bento cabinet, use all available bentos, and return latest fatigue."""
        self.ui_ensure(page_resonance_bento, skip_first_screenshot=False)
        before = self.read_bento_fatigue()
        latest = before
        clicks = 0
        ready = Timer(1.5).start()
        self.interval_clear((assets.BENTO_USE_ALL, assets.GARBAGE_CONFIRM_OK, assets.BENTO_RESULT_MODAL))
        for _ in self.loop(skip_first=False, timeout=15):
            if self.handle_reward_popup():
                continue
            if self.appear(assets.BENTO_CONFIRM_MODAL, offset=(60, 10)):
                self.appear_then_click(assets.GARBAGE_CONFIRM_OK, offset=OFFSET, interval=1.5)
                continue
            if self.ui_page_appear(page_resonance_bento, offset=OFFSET):
                now = self.read_bento_fatigue()
                if now is not None:
                    latest = now
                if before is not None and now is not None and now[0] < before[0]:
                    return now
                if self.appear(assets.BENTO_USE_ALL, offset=OFFSET):
                    if clicks >= 2:
                        return latest
                    if self.appear_then_click(assets.BENTO_USE_ALL, offset=OFFSET, interval=2):
                        clicks += 1
                elif clicks > 0 or ready.reached():
                    return latest
        return latest

    def _handle_rest_skip_modal(self, skip_timer, skip_clicks):
        """Tick '下次跳过时不再提示' and click confirm on rest-area skip dialog."""
        if self.appear(assets.REST_AREA_SKIP_MODAL, offset=OFFSET):
            if not is_skip_no_prompt_checked(self.device.image) and skip_clicks < 2:
                if skip_timer.reached():
                    self.device.click(_make_point_button(558, 668, 'REST_AREA_SKIP_NO_PROMPT', radius=6))
                    skip_clicks += 1
                    skip_timer.reset()
                return True, skip_clicks
            self.appear_then_click(assets.REST_AREA_SKIP_CONFIRM, offset=OFFSET, interval=2)
            return True, skip_clicks
        return False, skip_clicks

    def _handle_silver_modal(self, use_silver):
        """Answer the 银枝 prompt: None if absent, True if confirmed, False if declined."""
        if self.appear(assets.REST_AREA_SILVER_MODAL, offset=SILVER_OFFSET):
            stock = parse_fraction_text(SILVER_STOCK_OCR.ocr(self.device.image))
            affordable = bool(stock and stock[1] > 0 and stock[0] >= stock[1])
            if use_silver and affordable:
                if self.appear_then_click(assets.REST_AREA_SILVER_CONFIRM, offset=SILVER_OFFSET, interval=2):
                    self._silver_drinks = getattr(self, '_silver_drinks', 0) + 1
                    logger.info('休息区免费汽水已用完，使用银枝再喝一杯（银枝 %s）', stock)
                return True
            if use_silver:
                logger.warning('银枝不足或无法识别（%s），今日不再使用银枝喝汽水', stock)
                self._silver_exhausted = True
                mark_silver_branch_exhausted(
                    config_name=getattr(getattr(self, 'config', None), 'config_name', None)
                )
            else:
                logger.info('休息区免费汽水已用完，未启用银枝，取消')
            self.appear_then_click(assets.REST_AREA_SILVER_CANCEL, offset=SILVER_OFFSET, interval=2)
            return False
        return None

    def _rest_cup_started(self):
        return any(
            self.appear(button, offset=OFFSET)
            for button in (assets.REST_AREA_SKIP, assets.REST_AREA_DRINK_AGAIN, assets.REST_AREA_SKIP_MODAL)
        )

    def _drink_one_soda(self, before, use_silver=False):
        """Buy one rest-area drink and skip its cutscene; return (succeeded, latest_fatigue, exited_to_lobby)."""
        self.interval_clear((
            assets.REST_AREA_DRINK_BUY, assets.REST_AREA_DRINK_AGAIN,
            assets.REST_AREA_SKIP, assets.REST_AREA_SKIP_CONFIRM,
            assets.REST_AREA_SILVER_CONFIRM, assets.REST_AREA_SILVER_CANCEL,
        ))
        skip_timer = Timer(1.2)
        skip_clicks = 0
        buy_clicks = 0
        saw_action = False
        latest = before
        for _ in self.loop(skip_first=False, timeout=15):
            silver = self._handle_silver_modal(use_silver)
            if silver is False:
                return False, latest, False
            if silver is True:
                saw_action = True
                continue
            if self.appear_then_click(assets.REST_AREA_DRINK_AGAIN, offset=OFFSET, interval=2):
                saw_action = True
                continue
            handled, skip_clicks = self._handle_rest_skip_modal(skip_timer, skip_clicks)
            if handled:
                saw_action = True
                continue
            if self.appear_then_click(assets.REST_AREA_SKIP, offset=OFFSET, interval=1.5):
                saw_action = True
                continue
            if self.handle_reward_popup():
                saw_action = True
                continue
            if (saw_action or buy_clicks > 0) and self.ui_page_appear(page_resonance_rest_area, offset=OFFSET):
                self.ui_current = page_resonance_rest_area
                return True, latest, True
            if self.ui_page_appear(page_resonance_rest_drink, offset=OFFSET):
                now = self.read_rest_drink_fatigue()
                if now is not None:
                    latest = now
                if before is not None and now is not None and now[0] <= before[0] - 20:
                    return True, now, False
                if buy_clicks >= 2 and not saw_action:
                    return False, latest, False
                if self.appear_then_click(assets.REST_AREA_DRINK_BUY, offset=OFFSET, interval=2):
                    buy_clicks += 1
        return False, latest, False

    def _open_rest_drink(self, use_silver=False):
        """Open the drink menu; return 'open', 'done' (silver cup finished in lobby), or False."""
        if self.device.image is not None and self.ui_page_appear(page_resonance_rest_drink, offset=OFFSET):
            return 'open'
        self.ui_ensure(page_resonance_rest_area, skip_first_screenshot=False)
        self.wait_until_still((730, 285, 1195, 530), timeout=4, threshold=1.5, skip_first_screenshot=False)
        self.interval_clear((
            assets.REST_AREA_DRINK_ENTRY, assets.REST_AREA_SILVER_CONFIRM, assets.REST_AREA_SILVER_CANCEL,
        ))
        confirmed = False
        probed = False
        cancelling_probe = False
        lobby_settle = Timer(1.2, count=1)
        for _ in self.loop(skip_first=False, timeout=18):
            if self.ui_page_appear(page_resonance_rest_drink, offset=OFFSET):
                self.ui_current = page_resonance_rest_drink
                return 'open'
            if probed:
                if self.appear(assets.REST_AREA_SILVER_MODAL, offset=SILVER_OFFSET):
                    if not cancelling_probe:
                        stock = parse_fraction_text(SILVER_STOCK_OCR.ocr(self.device.image))
                        if not (stock and stock[1] > 0 and stock[0] >= stock[1]):
                            logger.warning('银枝不足或无法识别（%s），今日不再使用银枝喝汽水', stock)
                            self._silver_exhausted = True
                            mark_silver_branch_exhausted()
                        self._silver_instant_drink = True
                        logger.info('使用银枝后已直接返回休息区并完成本杯，取消重复弹窗')
                    if self.appear_then_click(assets.REST_AREA_SILVER_CANCEL, offset=SILVER_OFFSET, interval=2):
                        cancelling_probe = True
                    continue
                if cancelling_probe and self.ui_page_appear(page_resonance_rest_area, offset=OFFSET):
                    self.ui_current = page_resonance_rest_area
                    return 'done'
                if self._rest_cup_started():
                    return 'open'
                if self.handle_reward_popup():
                    continue
                if not cancelling_probe:
                    self.appear_then_click(assets.REST_AREA_DRINK_ENTRY, offset=OFFSET, interval=1.5)
                continue
            silver = self._handle_silver_modal(use_silver)
            if silver is False:
                return False
            if silver is True:
                confirmed = True
                lobby_settle.clear()
                continue
            if confirmed:
                # Wait for either the drink menu, cutscene, or a settled return to the lobby.
                if self._rest_cup_started():
                    return 'open'
                if self.handle_reward_popup():
                    lobby_settle.clear()
                    continue
                if self.ui_page_appear(page_resonance_rest_area, offset=OFFSET):
                    if not lobby_settle.started():
                        lobby_settle.start()
                    if lobby_settle.reached():
                        if getattr(self, '_silver_instant_drink', False):
                            self.ui_current = page_resonance_rest_area
                            return 'done'
                        self.interval_clear(assets.REST_AREA_DRINK_ENTRY)
                        if self.appear_then_click(assets.REST_AREA_DRINK_ENTRY, offset=OFFSET, interval=1.5):
                            probed = True
                    continue
                lobby_settle.clear()
                continue
            if self.appear_then_click(assets.REST_AREA_DRINK_ENTRY, offset=OFFSET, interval=1.5):
                continue
        raise GameStuckError('Resonance rest area drink page did not open')

    def drink_rest_area_soda(self, max_drinks=REST_AREA_MAX_DRINKS, use_silver=False, start_fatigue=None):
        """Drink up to `max_drinks` free sodas (plus 银枝 ones if allowed); return (count, exhausted, fatigue)."""
        self._silver_drinks = 0
        self._silver_instant_drink = False
        self._silver_exhausted = False

        def silver_allowed(fatigue):
            return bool(use_silver and fatigue is not None and fatigue[0] >= 50)

        opened = self._open_rest_drink(silver_allowed(start_fatigue))
        if not opened:
            logger.info('休息区免费汽水已用完')
            self.ui_goto_main()
            return 0, True, None
        latest = self.read_rest_drink_fatigue() if opened == 'open' else None
        if latest is None:
            latest = start_fatigue
        drinks = 0
        exhausted = False
        limit = max_drinks + (SILVER_MAX_DRINKS if use_silver else 0)
        for _ in range(limit):
            if opened == 'done':
                drinks += 1
                self.device.click_record_clear()
                self.device.stuck_record_clear()
                if latest is not None:
                    latest = (max(0, latest[0] - 50), latest[1])
                if drinks >= limit or self._silver_exhausted or not silver_allowed(latest):
                    exhausted = True
                    break
                opened = self._open_rest_drink(True)
                if not opened:
                    exhausted = True
                    break
                if opened == 'open':
                    fresh = self.read_rest_drink_fatigue()
                    if fresh is not None:
                        latest = fresh
                continue
            if latest is not None and latest[0] < 50:
                break
            ok, now, exited = self._drink_one_soda(latest, silver_allowed(latest))
            if now is not None:
                latest = now
            if not ok:
                exhausted = True
                break
            drinks += 1
            self.device.click_record_clear()
            self.device.stuck_record_clear()
            if exited:
                if not use_silver:
                    exhausted = True
                    break
                # A cup that returns to the lobby drops fatigue by 50 without a fresh reading.
                if latest is not None:
                    latest = (max(0, latest[0] - 50), latest[1])
                if drinks >= limit or self._silver_exhausted or not silver_allowed(latest):
                    exhausted = True
                    break
                opened = self._open_rest_drink(True)
                if not opened:
                    exhausted = True
                    break
                if opened == 'open':
                    fresh = self.read_rest_drink_fatigue()
                    if fresh is not None:
                        latest = fresh
        if self._silver_drinks:
            logger.info('本次使用银枝喝水 %d 杯', self._silver_drinks)
        logger.info('休息区喝汽水完成: 本次 %d 杯, 疲劳 %s', drinks, latest)
        self.ui_goto_main()
        return drinks, exhausted, latest

    def _adjust_and_confirm_fatigue_item(self, count, known_max=None):
        """Set quantity in the open '请选择补充次数' dialog and confirm."""
        self.interval_clear((
            assets.FATIGUE_CONFIRM_MAX, assets.FATIGUE_CONFIRM_PLUS,
            assets.FATIGUE_CONFIRM_MINUS, assets.FATIGUE_CONFIRM_OK,
        ))
        for _ in self.loop(timeout=15):
            if self.appear(assets.FATIGUE_CONFIRM_MODAL, offset=OFFSET) and self.appear(assets.FATIGUE_CONFIRM_OK, offset=OFFSET):
                frac = read_fatigue_confirm_qty(self.device.image, known_max=known_max)
                if frac is None:
                    continue
                cur, max_qty = frac
                cap = min(count, max_qty)
                if cap <= 0:
                    return 0
                if cur == cap:
                    self.device.click(assets.FATIGUE_CONFIRM_OK)
                    if self.wait_until_disappear(assets.FATIGUE_CONFIRM_MODAL, offset=OFFSET, timeout=8):
                        # Confirming an item closes the recovery modal back to the city.
                        return cap
                    raise GameStuckError('Resonance fatigue confirm modal did not close')
                if cur < cap and cap == max_qty:
                    self.appear_then_click(assets.FATIGUE_CONFIRM_MAX, offset=OFFSET, interval=1.5)
                elif cur < cap:
                    self.appear_then_click(assets.FATIGUE_CONFIRM_PLUS, offset=OFFSET, interval=0.8)
                else:
                    self.appear_then_click(assets.FATIGUE_CONFIRM_MINUS, offset=OFFSET, interval=0.8)
        raise GameStuckError('Resonance fatigue quantity adjustment timed out')

    def _use_fatigue_item(self, item_btn, count, known_max=None):
        """Click `item_btn` on page_resonance_fatigue and confirm usage."""
        self.interval_clear(item_btn)
        for _ in self.loop(timeout=12):
            if self.appear(assets.FATIGUE_CONFIRM_MODAL, offset=OFFSET):
                return self._adjust_and_confirm_fatigue_item(count, known_max=known_max)
            if self.ui_page_appear(page_resonance_fatigue, offset=OFFSET):
                self.appear_then_click(item_btn, offset=OFFSET, interval=2)
                continue
        raise GameStuckError('Resonance fatigue item confirm modal did not open')

    def recover_fatigue(self, cur_fatigue, max_fatigue, needed_fatigue, item_mode='all', use_bento=True):
        """Recover fatigue via bento first (if enabled), then allowed consumable items."""
        shortfall = needed_fatigue + cur_fatigue - max_fatigue
        if shortfall <= 0:
            return True

        if use_bento:
            self.ui_ensure(page_resonance_fatigue, skip_first_screenshot=False)
            bento_f = self.use_bento_cabinet()
            if bento_f is not None:
                cur_fatigue, max_fatigue = bento_f
                shortfall = needed_fatigue + cur_fatigue - max_fatigue
                if shortfall <= 0:
                    return True

        mode = normalize_fatigue_item_mode(item_mode)
        allowed_keys = FATIGUE_ITEM_TIERS[mode]
        if not allowed_keys:
            return False

        for _ in range(6):
            self.ui_ensure(page_resonance_fatigue, skip_first_screenshot=False)
            if self.ui_page_appear(page_resonance_fatigue, offset=OFFSET):
                items = parse_fatigue_items(self.device.image)
                plan = choose_fatigue_item_plan(cur_fatigue, shortfall, items, allowed_keys=allowed_keys)
                if plan is None:
                    logger.warning('雷索纳斯疲劳值不足且没有可用的允许恢复道具 (%s)，等待自然恢复', mode)
                    return False
                key, count = plan
                recover_val = next(r for k, r, _ in FATIGUE_ITEMS if k == key)
                owned = next((item.get('owned', 0) for item in items if item.get('key') == key), 0)
                used = self._use_fatigue_item(FATIGUE_ITEM_BTN[key], count, known_max=owned or None)
                if used <= 0:
                    return False
                cur_fatigue = max(0, cur_fatigue - used * recover_val)
                shortfall = needed_fatigue + cur_fatigue - max_fatigue
                if shortfall <= 0:
                    return True
            else:
                raise GameStuckError('Resonance fatigue modal closed unexpectedly')
        return shortfall <= 0
