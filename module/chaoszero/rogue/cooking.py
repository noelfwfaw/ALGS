# -*- coding: utf-8 -*-
"""Season Chaos (播種進化) cooking system handlers.

Covers bookmarking target dishes, post-battle gathering (`採集行動`), dispatch
support missions (`派遣支援`), rest-point cooking (`製作料理` & `確定要進行製作嗎？`),
priority-based dish assignment (`新增料理` / `信用點數換算`), dish upgrades
(`欲升級的料理卡牌`), and post-clear material saving (`選擇保存材料`).
"""

import json
import os
from difflib import SequenceMatcher

import cv2
import numpy as np

from module.base.timer import Timer
from module.chaoszero.assets import (
    ROGUE_COOK_ASSIGN, ROGUE_COOK_BOOKMARK_TITLE, ROGUE_COOK_CONFIRM, ROGUE_COOK_TITLE,
    ROGUE_COOK_UPGRADE, ROGUE_DISPATCH_TITLE, ROGUE_GATHER_TITLE, ROGUE_MATERIAL_DETAIL,
    ROGUE_REST_COOK, ROGUE_SAVE_MATERIAL,
)
from module.chaoszero.rogue import DATA_DIR, cards as rogue_cards
from module.logger import logger

DISHES_FILE = DATA_DIR / 'rogue_dishes.json'
GATHER_MAG_FILE = './assets/chaoszero/chaoszero/ROGUE_GATHER_MAG.png'
_DISH_NAMES_CACHE = None
_GATHER_MAG_CACHE = None

# Shared bottom-right primary/secondary button regions (1280x720)
BOTTOM_RIGHT_ORANGE_AREA = (1020, 642, 1260, 698)
BOTTOM_LEFT_ORANGE_AREA = (870, 642, 1010, 698)
BOTTOM_ORANGE_MIN = 2000
PRIMARY_CONFIRM_POINT = (1135, 670)
SECONDARY_SKIP_POINT = (900, 670)

# Bookmark screen (`請將以製作為目標的料理加入書籤。`)
BOOKMARK_SLOT_AREAS = ((445, 224, 610, 260), (710, 224, 875, 260))
BOOKMARK_SLOT_POINTS = ((485, 420), (755, 420))
BOOKMARK_DRAWER_ROWS_Y = (185, 291, 397, 503)
BOOKMARK_DRAWER_NAME_X = (1000, 1215)
BOOKMARK_DRAWER_SEL_X = 1020
BOOKMARK_DRAWER_BADGE_X = 1218
BOOKMARK_DRAWER_BTN_AREA = (905, 650, 1245, 692)
BOOKMARK_DRAWER_BTN_POINT = (1075, 670)
BOOKMARK_DRAWER_CLOSE_POINT = (1240, 48)
BOOKMARK_DRAWER_DRAG = ((1075, 540), (1075, 240))
BOOKMARK_MAX_SCROLLS = 4
BOOKMARK_MAX_STEPS = 18

# Gathering screen (`採集行動`)
GATHER_MAG_SEARCH = (250, 140, 1080, 205)
GATHER_MAG_SIMILARITY = 0.85
GATHER_CARD_Y = 340
GATHER_DEFAULT_XS = (354, 632, 910)
GATHER_PREVIEW_BADGE_AREA = (20, 570, 560, 680)
GATHER_PREVIEW_TEXT_AREA = (15, 615, 565, 670)

# Dispatch support screen (`派遣支援`)
DISPATCH_CARD_XS = (260, 640, 1020)
DISPATCH_CARD_Y = 320
DISPATCH_REWARD_AREAS = (
    (105, 425, 415, 515),
    (485, 425, 795, 515),
    (865, 425, 1175, 515),
)
DISPATCH_REROLL_Y = 578
DISPATCH_REROLL_COUNT_XS = (350, 730, 1110)
DISPATCH_REROLL_BRIGHT_MIN = 0.03
DISPATCH_MAX_REROLLS = 8

# Rest point cooking entry (`派遣支援所` -> `製作料理`)
REST_COOK_POINT = (197, 174)
REST_COOK_TRIES = 3

# Cooking page (`製作料理`) & confirm modal (`確定要進行製作嗎？`)
COOK_BACK_POINT = (56, 36)
COOK_FILTER_BOX_AREA = (46, 172, 80, 204)
COOK_FILTER_BOX_POINT = (62, 188)
COOK_ROW_YS = (214, 320, 426, 532)
COOK_ROW_NAME_X = (140, 355)
COOK_ROW_COUNT_X = (320, 390)
COOK_ROW_SEL_X = 160
COOK_ROW_BADGE_X = 360
COOK_ROW_CLICK_X = 215
ROW_SELECTED_GREEN_MIN = 95.0
ROW_BADGE_PIXELS_MIN = 150
COOK_CRAFT_BTN_AREA = (895, 632, 1220, 674)
COOK_CRAFT_BTN_POINT = (1060, 653)
COOK_CRAFT_LIT_MEAN = 180.0
COOK_LIST_DRAG = ((215, 560), (215, 240))
COOK_MAX_SCROLLS = 3
COOK_MAX_CRAFTS_PER_VISIT = 24
COOK_CONFIRM_HIDE_POINT = (538, 594)
COOK_CONFIRM_OK_POINT = (820, 646)

# Assign crafted dish (`新增料理`)
ASSIGN_CARD_NAME_AREA = (195, 175, 410, 212)
ASSIGN_ROW_X = 740
ASSIGN_ROW_YS = (215, 355, 495)
ASSIGN_CREDITS_POINT = (1065, 670)

# Upgrade dish card (`請選擇欲升級的料理卡牌。`)
UPGRADE_ROW_TITLE_YS = (90, 398)
UPGRADE_ROW_CARD_YS = (230, 535)
UPGRADE_COL_LEFTS = (360, 575, 790)
UPGRADE_COL_CENTERS = (455, 670, 885)
UPGRADE_LIST_DRAG = ((600, 560), (600, 220))

# Save materials (`選擇保存材料`) & material detail popup (`可製作的料理`)
SAVE_MATERIAL_AUTO_POINT = (676, 670)
SAVE_MATERIAL_MAX_AUTO = 3
MATERIAL_DETAIL_CLOSE_POINT = (1055, 199)

# Dish rarities (blue -> orange -> purple)
RARITY_NONE = 0
RARITY_RARE = 1
RARITY_LEGEND = 2
RARITY_MYTHIC = 3
RARITY_NAMES = {RARITY_RARE: '稀有', RARITY_LEGEND: '傳說', RARITY_MYTHIC: '神話'}

SLOT_PREF_BOTH = '兩者都要'
SLOT_PREF_DISH1 = '料理1'
SLOT_PREF_DISH2 = '料理2'
SLOT_PREF_NONE = '不要'
DISH_NONE_VALUES = ('無', '无', 'None')
DISH_AUTO_VALUES = ('', '自動', '自动', 'Auto') + DISH_NONE_VALUES
DISH_MATCH_MIN = 0.55


def load_dish_names():
    """Return the official ordered tuple of Season Chaos dish names."""
    global _DISH_NAMES_CACHE
    if _DISH_NAMES_CACHE is not None:
        return _DISH_NAMES_CACHE
    names = []
    if os.path.exists(str(DISHES_FILE)):
        with open(str(DISHES_FILE), 'r', encoding='utf-8') as handle:
            payload = json.load(handle)
        for item in payload.get('dishes') or ():
            name = (item.get('name') or '').strip()
            if name and name not in names:
                names.append(name)
    _DISH_NAMES_CACHE = tuple(names)
    return _DISH_NAMES_CACHE


def match_dish_name(text, candidates=None):
    """Fuzzy-match OCR text to one of the known Season Chaos dish names, or None."""
    norm = rogue_cards.normalize(text or '')
    if len(norm) < 2:
        return None
    pool = candidates if candidates is not None else load_dish_names()
    best_name, best_score = None, 0.0
    for dish in pool:
        target = rogue_cards.normalize(dish)
        if not target:
            continue
        if norm == target:
            return dish
        score = SequenceMatcher(None, norm, target).ratio()
        if score > best_score:
            best_name, best_score = dish, score
    return best_name if best_score >= DISH_MATCH_MIN else None


def detect_card_rarity(image, area):
    """Classify a dish card's rarity (`1` Rare blue, `2` Legend orange, `3` Mythic purple) from title RGB."""
    if image is None or image.ndim < 3:
        return RARITY_RARE
    x1, y1, x2, y2 = area
    patch = image[y1:y2, x1:x2]
    if not patch.size:
        return RARITY_RARE
    bright = patch[patch.max(axis=2) > 170]
    if len(bright) < 10:
        return RARITY_RARE
    r, g, b = bright.mean(axis=0)
    if r > g + 25 and b > g + 40:
        return RARITY_MYTHIC
    if r > b + 40 and g > b + 25:
        return RARITY_LEGEND
    return RARITY_RARE


def count_green_badges(image, area):
    """Return list of `(x, y, w, h)` for bright mint-green bookmark badges in `area`."""
    if image is None or image.ndim < 3:
        return []
    x1, y1, x2, y2 = area
    patch = image[y1:y2, x1:x2].astype(int)
    if not patch.size:
        return []
    r, g, b = patch[:, :, 0], patch[:, :, 1], patch[:, :, 2]
    mask = ((g > 200) & (g - r > 45) & (g - b > 30) & (r > 70)).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    found = []
    for i in range(1, count):
        x, y, w, h, area_px = stats[i]
        if 8 <= w <= 34 and 12 <= h <= 36 and area_px >= 80:
            found.append((int(x + x1), int(y + y1), int(w), int(h)))
    found.sort()
    return found


def _orange_pixels(image, area):
    """Count bright orange UI button pixels inside `area`."""
    if image is None or image.ndim < 3:
        return 0
    x1, y1, x2, y2 = area
    patch = image[y1:y2, x1:x2].astype(int)
    if not patch.size:
        return 0
    r, g, b = patch[:, :, 0], patch[:, :, 1], patch[:, :, 2]
    return int(np.count_nonzero((r > 200) & (g > 100) & (g < 190) & (b < 80)))


def _row_selected_green(image, x1, y1):
    """Return mean green intensity of a dish list row interior (`selected >= 95`)."""
    if image is None or image.ndim < 3:
        return 0.0
    patch = image[y1 + 30:y1 + 55, x1:x1 + 180]
    return float(patch[:, :, 1].mean()) if patch.size else 0.0


def _row_has_bookmark_badge(image, x1, y1):
    """Detect the mint-green `1`/`2` bookmark tag on a row, even when the row is highlighted."""
    if image is None or image.ndim < 3:
        return False
    patch = image[y1 + 2:y1 + 30, x1:x1 + 28].astype(int)
    if not patch.size:
        return False
    r, g, b = patch[:, :, 0], patch[:, :, 1], patch[:, :, 2]
    return int(np.count_nonzero((g > 180) & (g - r > 35) & (g - b > 15))) >= ROW_BADGE_PIXELS_MIN


def _gather_mag_template():
    """Load and cache the green magnifier icon template for `採集行動` cards."""
    global _GATHER_MAG_CACHE
    if _GATHER_MAG_CACHE is not None:
        return _GATHER_MAG_CACHE
    if os.path.exists(GATHER_MAG_FILE):
        raw = cv2.imread(GATHER_MAG_FILE)
        if raw is not None:
            _GATHER_MAG_CACHE = cv2.cvtColor(raw, cv2.COLOR_BGR2RGB)
            return _GATHER_MAG_CACHE
    return None


class RogueCooking:
    """Mixin implementing the Season Chaos cooking system state machines."""

    def rogue_cook_reset_run(self):
        """Reset per-run cooking transient state and restore persisted dish/rarity progress."""
        self.cook_bookmark_done = False
        self.cook_bookmark_steps = 0
        self.cook_bookmark_scrolls = 0
        self.cook_bookmark_skipped = set()
        self.cook_gather_scores = {}
        self.cook_gather_selected = None
        self.cook_dispatch_selected = None
        self.cook_dispatch_rerolls = 0
        self.cook_dispatch_last_frame = None
        self.cook_visited_rest = False
        self.cook_enter_tries = 0
        self.cook_cooldown = Timer(1, count=1)
        self.cook_filter_toggled = False
        self.cook_crafts = 0
        self.cook_done_here = False
        self.cook_scrolls = 0
        self.cook_craft_wait = Timer(0)
        self.cook_last_crafted_dish = None
        self.cook_hide_confirm_clicked = False
        self.cook_assign_card = None
        self.cook_assign_pending_slot = None
        self.cook_assign_tried = set()
        self.cook_upgrade_pending = None
        self.cook_upgrade_scrolled = False
        self.cook_upgrade_tries = 0
        self.cook_save_material_tries = 0
        self.cook_active_dishes = []
        self.cook_slot_dishes = {1: {}, 2: {}, 3: {}}
        self._cook_load_state()

    def rogue_cook_reset_visit(self):
        """Reset per-rest-point cooking flags once we leave the rest point."""
        self.cook_visited_rest = False
        self.cook_enter_tries = 0
        self.cook_filter_toggled = False
        self.cook_crafts = 0
        self.cook_done_here = False
        self.cook_scrolls = 0

    def _cook_load_state(self):
        if not hasattr(self, 'rogue_state_load') or not isinstance(getattr(self.config, 'config_name', None), str):
            return
        active = self.rogue_state_load('cook_active_dishes', None)
        if isinstance(active, list):
            self.cook_active_dishes = [str(d) for d in active if isinstance(d, str) and d][:2]
        saved = self.rogue_state_load('cook_slot_dishes', None)
        if isinstance(saved, dict):
            restored = {1: {}, 2: {}, 3: {}}
            for k, mapping in saved.items():
                try:
                    slot = int(k)
                except (TypeError, ValueError):
                    continue
                if slot in restored and isinstance(mapping, dict):
                    for dish, rarity in mapping.items():
                        try:
                            r = int(rarity)
                        except (TypeError, ValueError):
                            continue
                        if dish and RARITY_RARE <= r <= RARITY_MYTHIC:
                            restored[slot][str(dish)] = r
            self.cook_slot_dishes = restored

    def _cook_save_state(self):
        if not hasattr(self, 'rogue_state_save') or not isinstance(getattr(self.config, 'config_name', None), str):
            return
        self.rogue_state_save(
            cook_active_dishes=list(getattr(self, 'cook_active_dishes', ())),
            cook_slot_dishes={str(k): dict(v) for k, v in getattr(self, 'cook_slot_dishes', {}).items()},
        )

    def _cook_record_slot_rarity(self, slot, dish, rarity):
        """Record that party `slot` (1..3) holds at least `rarity` of `dish`."""
        if slot not in (1, 2, 3) or not dish:
            return
        slots = getattr(self, 'cook_slot_dishes', None)
        if not isinstance(slots, dict):
            slots = {1: {}, 2: {}, 3: {}}
            self.cook_slot_dishes = slots
        cur = int(slots.setdefault(slot, {}).get(dish, 0))
        new_val = max(cur, min(RARITY_MYTHIC, int(rarity)))
        if new_val != cur:
            slots[slot][dish] = new_val
            self._cook_save_state()

    def _cook_set_active_dishes(self, dishes):
        cleaned = [d for d in dishes if d][:2]
        if cleaned and cleaned != getattr(self, 'cook_active_dishes', []):
            self.cook_active_dishes = cleaned
            self._cook_save_state()

    # ---- Config & priority helpers ----

    def rogue_cooking_priority(self):
        """Return party slot priority order as a permutation of `[1, 2, 3]`."""
        raw = str(getattr(self.config, 'ChaoszeroRogue_RogueCookingPriority', '1 > 2 > 3') or '')
        order = []
        for ch in raw:
            if ch in '123' and int(ch) not in order:
                order.append(int(ch))
        for s in (1, 2, 3):
            if s not in order:
                order.append(s)
        return order

    def rogue_cooking_slot_pref(self, slot):
        """Return configured dish preference for party `slot` (`1..3`)."""
        raw = str(getattr(self.config, f'ChaoszeroRogue_RogueCookingSlot{slot}', SLOT_PREF_BOTH) or '').strip()
        if raw in (SLOT_PREF_NONE, '無', '无', 'None'):
            return SLOT_PREF_NONE
        if raw in (SLOT_PREF_DISH1, '目标料理1', '目標料理1', 'Dish1'):
            return SLOT_PREF_DISH1
        if raw in (SLOT_PREF_DISH2, '目标料理2', '目標料理2', 'Dish2'):
            return SLOT_PREF_DISH2
        return SLOT_PREF_BOTH

    def rogue_cooking_any_wanted(self):
        """Whether at least one party slot wants any dish card."""
        return any(self.rogue_cooking_slot_pref(s) != SLOT_PREF_NONE for s in (1, 2, 3))

    def _cook_raw_dish_cfg(self):
        raw1 = str(getattr(self.config, 'ChaoszeroRogue_RogueCookingDish1', '自動') or '自動').strip()
        raw2 = str(getattr(self.config, 'ChaoszeroRogue_RogueCookingDish2', '自動') or '自動').strip()
        return raw1, raw2

    def rogue_cooking_dish_slots(self):
        """Return `(dish1, dish2)` resolved from config and observed bookmarks."""
        raw1, raw2 = self._cook_raw_dish_cfg()
        active = getattr(self, 'cook_active_dishes', []) or []

        if raw1 in DISH_NONE_VALUES:
            d1 = None
        elif raw1 not in DISH_AUTO_VALUES:
            d1 = match_dish_name(raw1) or raw1
        else:
            d1 = active[0] if len(active) >= 1 else None

        if raw2 in DISH_NONE_VALUES:
            d2 = None
        elif raw2 not in DISH_AUTO_VALUES:
            d2 = match_dish_name(raw2) or raw2
        else:
            d2 = next((d for d in active if d != d1), None)

        return d1, d2

    def rogue_cooking_targets(self):
        """Return configured target dishes (up to 2) needed by at least one party slot."""
        raw1, raw2 = self._cook_raw_dish_cfg()
        need1 = any(self.rogue_cooking_slot_pref(s) in (SLOT_PREF_BOTH, SLOT_PREF_DISH1) for s in (1, 2, 3))
        need2 = any(self.rogue_cooking_slot_pref(s) in (SLOT_PREF_BOTH, SLOT_PREF_DISH2) for s in (1, 2, 3))
        targets = []
        for raw, needed in ((raw1, need1), (raw2, need2)):
            if not needed or raw in DISH_AUTO_VALUES:
                continue
            matched = match_dish_name(raw) or raw
            if matched not in targets:
                targets.append(matched)
        return targets

    def rogue_cooking_slot_dishes(self, slot):
        """Return ordered list of canonical dish names wanted by party `slot`."""
        pref = self.rogue_cooking_slot_pref(slot)
        if pref == SLOT_PREF_NONE:
            return []
        d1, d2 = self.rogue_cooking_dish_slots()
        if pref == SLOT_PREF_DISH1:
            return [d1] if d1 else []
        if pref == SLOT_PREF_DISH2:
            return [d2] if d2 else []
        dishes = []
        for d in (d1, d2):
            if d and d not in dishes:
                dishes.append(d)
        return dishes

    def rogue_cooking_slot_wants(self, slot, dish):
        """Return whether party `slot` wants `dish`."""
        pref = self.rogue_cooking_slot_pref(slot)
        if pref == SLOT_PREF_NONE:
            return False
        wanted = self.rogue_cooking_slot_dishes(slot)
        if wanted:
            return True if not dish else (dish in wanted)
        # Fallback before bookmarks are observed when the slot's configured dish is `自動`
        raw1, raw2 = self._cook_raw_dish_cfg()
        if pref == SLOT_PREF_DISH1:
            return raw1 not in DISH_NONE_VALUES
        if pref == SLOT_PREF_DISH2:
            return raw2 not in DISH_NONE_VALUES
        return (raw1 not in DISH_NONE_VALUES) or (raw2 not in DISH_NONE_VALUES)

    def rogue_cooking_needed_dishes(self):
        """Return deduplicated dishes still below Mythic (`3`) on wanted slots, in slot priority order."""
        needed = []
        slots_state = getattr(self, 'cook_slot_dishes', {}) or {}
        for slot in self.rogue_cooking_priority():
            have = slots_state.get(slot, {})
            for dish in self.rogue_cooking_slot_dishes(slot):
                if have.get(dish, 0) < RARITY_MYTHIC and dish not in needed:
                    needed.append(dish)
        return needed

    def _cook_reader(self):
        if getattr(self, 'card_reader', None) is None:
            self.card_reader = rogue_cards.CardReader()
        return self.card_reader

    # ---- Page detectors ----

    def rogue_cook_bookmark_appear(self):
        return self.appear(ROGUE_COOK_BOOKMARK_TITLE, offset=(20, 20), similarity=0.88)

    def rogue_gather_appear(self):
        return self.appear(ROGUE_GATHER_TITLE, offset=(20, 20), similarity=0.88)

    def rogue_dispatch_appear(self):
        return self.appear(ROGUE_DISPATCH_TITLE, offset=(20, 20), similarity=0.88)

    def rogue_rest_cook_appear(self):
        return self.appear(ROGUE_REST_COOK, offset=(20, 20), similarity=0.86)

    def rogue_cook_confirm_appear(self):
        return self.appear(ROGUE_COOK_CONFIRM, offset=(20, 20), similarity=0.88)

    def rogue_cook_page_appear(self):
        return self.appear(ROGUE_COOK_TITLE, offset=(20, 20), similarity=0.88)

    def rogue_cook_assign_appear(self):
        return self.appear(ROGUE_COOK_ASSIGN, offset=(20, 20), similarity=0.88)

    def rogue_cook_upgrade_appear(self):
        return self.appear(ROGUE_COOK_UPGRADE, offset=(20, 20), similarity=0.88)

    def rogue_save_material_appear(self):
        return self.appear(ROGUE_SAVE_MATERIAL, offset=(20, 20), similarity=0.88)

    def rogue_cooking_appear(self):
        """Whether any dedicated cooking-season full screen is currently up."""
        return (self.rogue_cook_bookmark_appear()
                or self.rogue_gather_appear()
                or self.rogue_dispatch_appear()
                or self.rogue_cook_confirm_appear()
                or self.rogue_cook_page_appear()
                or self.rogue_cook_assign_appear()
                or self.rogue_cook_upgrade_appear()
                or self.rogue_save_material_appear())

    # ---- 1. Bookmark screen ----

    def _bookmark_drawer_state(self, image):
        """Return `'closed'`, `'add'`, `'remove'`, or `'disabled'` for the bookmark right drawer."""
        if _orange_pixels(image, BOTTOM_RIGHT_ORANGE_AREA) >= BOTTOM_ORANGE_MIN:
            return 'closed'
        x1, y1, x2, y2 = BOOKMARK_DRAWER_BTN_AREA
        mean = image[y1:y2, x1:x2].mean(axis=(0, 1))
        r, g, b = float(mean[0]), float(mean[1]), float(mean[2])
        if r > 180 and g > 175 and b > 140:
            return 'add'
        if r > 130 and r - g > 40:
            return 'remove'
        if float(image[35:65, 1220:1260].max()) > 160 and float(image[100:600, 900:915].std()) > 5:
            return 'disabled'
        return 'closed'

    def _bookmark_read_slots(self, image):
        """Read currently bookmarked dish names from the two bookmark cards."""
        reader = self._cook_reader()
        slots = []
        for area in BOOKMARK_SLOT_AREAS:
            text = reader.read_name(image, area, scale=2, raw=True)
            dish = match_dish_name(text)
            if dish:
                slots.append(dish)
        return slots

    def handle_rogue_cook_bookmark(self, press):
        """Bookmark configured Season Chaos dishes at run start, then press `決定`."""
        if not self.rogue_cook_bookmark_appear():
            self.cook_bookmark_done = False
            self.cook_bookmark_steps = 0
            self.cook_bookmark_scrolls = 0
            self.cook_bookmark_skipped = set()
            return False
        if not press.reached():
            return True
        press.reset()
        self.device.click_record_clear()

        image = self.device.image
        drawer = self._bookmark_drawer_state(image)
        targets = self.rogue_cooking_targets()
        skipped = getattr(self, 'cook_bookmark_skipped', set())
        steps = getattr(self, 'cook_bookmark_steps', 0) + 1
        self.cook_bookmark_steps = steps

        slots = self._bookmark_read_slots(image)
        remaining = [d for d in targets if d not in slots and d not in skipped]
        extras = [d for d in slots if targets and d not in targets]
        want_auto_fill = (not targets and not slots)
        done = getattr(self, 'cook_bookmark_done', False) or steps >= BOOKMARK_MAX_STEPS

        if done or (not remaining and not extras and not want_auto_fill):
            if drawer != 'closed':
                logger.info('Close cooking bookmark drawer (slots=%s)' % (slots,))
                self.tap_point(*BOOKMARK_DRAWER_CLOSE_POINT, name='ROGUE_COOK_BOOKMARK_CLOSE')
                return True
            if _orange_pixels(image, BOTTOM_RIGHT_ORANGE_AREA) >= BOTTOM_ORANGE_MIN:
                self._cook_set_active_dishes(slots)
                logger.info('Confirm cooking bookmarks %s -> press 決定' % (slots,))
                self.tap_point(*PRIMARY_CONFIRM_POINT, name='ROGUE_COOK_BOOKMARK_OK')
            else:
                logger.info('Bookmark 決定 disabled, open drawer to pick a dish')
                self.tap_point(*BOOKMARK_SLOT_POINTS[0], name='ROGUE_COOK_BOOKMARK_SLOT')
            return True

        if drawer == 'closed':
            logger.info('Open cooking bookmark drawer (current=%s, want=%s)' % (slots, targets or ['自動']))
            self.tap_point(*BOOKMARK_SLOT_POINTS[0], name='ROGUE_COOK_BOOKMARK_SLOT')
            return True

        reader = self._cook_reader()
        raw_rows = []
        for idx, y1 in enumerate(BOOKMARK_DRAWER_ROWS_Y):
            area = (BOOKMARK_DRAWER_NAME_X[0], y1 + 2, BOOKMARK_DRAWER_NAME_X[1], y1 + 38)
            dish = match_dish_name(reader.read_name(image, area, scale=2, raw=True))
            has_badge = _row_has_bookmark_badge(image, BOOKMARK_DRAWER_BADGE_X, y1)
            sel_g = _row_selected_green(image, BOOKMARK_DRAWER_SEL_X, y1)
            raw_rows.append((idx, y1, dish, has_badge, sel_g))
        # Normal undimmed row highlight has sel_g >= 95; dimmed tutorial spotlight falls back to 1.6x brightest.
        sel_idx = next((r[0] for r in raw_rows if r[4] >= ROW_SELECTED_GREEN_MIN), None)
        if sel_idx is None:
            ordered = sorted(raw_rows, key=lambda r: r[4], reverse=True)
            if len(ordered) >= 2 and ordered[0][4] >= 30.0 and ordered[0][4] >= ordered[1][4] * 1.6:
                sel_idx = ordered[0][0]
        visible = [(idx, y1, dish, has_badge, idx == sel_idx) for idx, y1, dish, has_badge, _ in raw_rows]

        sel = next((row for row in visible if row[4]), None)
        if sel is not None:
            _, _, sel_dish, _, _ = sel
            if targets:
                if sel_dish in targets and drawer == 'add':
                    logger.info('Add target dish %s to bookmark' % sel_dish)
                    self.tap_point(*BOOKMARK_DRAWER_BTN_POINT, name='ROGUE_COOK_BOOKMARK_ADD')
                    return True
                if sel_dish and sel_dish not in targets and drawer == 'remove':
                    logger.info('Remove non-target dish %s from bookmark' % sel_dish)
                    self.tap_point(*BOOKMARK_DRAWER_BTN_POINT, name='ROGUE_COOK_BOOKMARK_DEL')
                    return True
                if sel_dish in targets and drawer == 'disabled':
                    logger.info('Target dish %s is locked/unavailable, skip bookmarking it' % sel_dish)
                    skipped.add(sel_dish)
                    self.cook_bookmark_skipped = skipped
            elif drawer == 'add':
                logger.info('Auto-bookmark unlocked dish %s' % (sel_dish or 'row'))
                self.tap_point(*BOOKMARK_DRAWER_BTN_POINT, name='ROGUE_COOK_BOOKMARK_ADD')
                return True

        if targets:
            for idx, y1, dish, has_badge, is_sel in visible:
                if has_badge and dish and dish not in targets and not is_sel:
                    logger.info('Select non-target bookmarked dish %s to unbookmark' % dish)
                    self.tap_point(1075, y1 + 24, name='ROGUE_COOK_BOOKMARK_ROW')
                    return True
            for idx, y1, dish, has_badge, is_sel in visible:
                if dish in targets and dish not in skipped and not has_badge and not is_sel:
                    logger.info('Select target dish %s in bookmark drawer' % dish)
                    self.tap_point(1075, y1 + 24, name='ROGUE_COOK_BOOKMARK_ROW')
                    return True
        else:
            for idx, y1, dish, has_badge, is_sel in visible:
                if dish and not has_badge and not is_sel:
                    self.tap_point(1075, y1 + 24, name='ROGUE_COOK_BOOKMARK_ROW')
                    return True

        scrolls = getattr(self, 'cook_bookmark_scrolls', 0)
        if targets and scrolls < BOOKMARK_MAX_SCROLLS:
            self.cook_bookmark_scrolls = scrolls + 1
            logger.info('Scroll bookmark drawer (%s/%s)' % (self.cook_bookmark_scrolls, BOOKMARK_MAX_SCROLLS))
            self.device.drag(BOOKMARK_DRAWER_DRAG[0], BOOKMARK_DRAWER_DRAG[1],
                             point_random=(0, 0, 0, 0), hold_duration=0.25,
                             name='ROGUE_COOK_BOOKMARK_SCROLL')
            return True

        self.cook_bookmark_done = True
        self.tap_point(*BOOKMARK_DRAWER_CLOSE_POINT, name='ROGUE_COOK_BOOKMARK_CLOSE')
        return True

    # ---- 2. Gathering screen (`採集行動`) ----

    def rogue_gather_card_xs(self, image=None):
        """Detect the 2 or 3 gather card X centers on `採集行動` via the magnifier badge."""
        if image is None:
            image = self.device.image
        tpl = _gather_mag_template()
        if tpl is None or image is None or image.ndim < 3:
            return list(GATHER_DEFAULT_XS)
        x1, y1, x2, y2 = GATHER_MAG_SEARCH
        res = cv2.matchTemplate(image[y1:y2, x1:x2], tpl, cv2.TM_CCOEFF_NORMED)
        _, xs = np.where(res >= GATHER_MAG_SIMILARITY)
        mags = []
        for x in sorted(xs):
            cx = int(x + x1 + tpl.shape[1] // 2)
            if not mags or cx - mags[-1] > 80:
                mags.append(cx)
        if len(mags) in (2, 3):
            return [cx - 95 for cx in mags]
        return list(GATHER_DEFAULT_XS)

    def _gather_score_preview(self, image):
        """Score the currently previewed gather option from bookmarked badges and description."""
        badges = count_green_badges(image, GATHER_PREVIEW_BADGE_AREA)
        if badges:
            return float(len(badges) * 10)
        text = self._cook_reader().read_name(image, GATHER_PREVIEW_TEXT_AREA, scale=2, raw=True) or ''
        if any(word in text for word in ('消耗', '信用點', '信用点')):
            return -1.0
        if any(word in text for word in ('稀有材料', '傳說材料', '传说材料')):
            return 1.0
        return 0.0

    def handle_rogue_gather(self, press):
        """Traverse all `採集行動` cards, score bookmarked ingredients, and confirm the best one."""
        if not self.rogue_gather_appear():
            self.cook_gather_scores = {}
            self.cook_gather_selected = None
            return False
        if not press.reached():
            return True
        press.reset()
        self.device.click_record_clear()

        image = self.device.image
        card_xs = self.rogue_gather_card_xs(image)
        scores = getattr(self, 'cook_gather_scores', {})
        selected = getattr(self, 'cook_gather_selected', None)
        confirm_lit = _orange_pixels(image, BOTTOM_RIGHT_ORANGE_AREA) >= BOTTOM_ORANGE_MIN

        if selected is not None and confirm_lit and selected not in scores and 0 <= selected < len(card_xs):
            sc = self._gather_score_preview(image)
            scores[selected] = sc
            self.cook_gather_scores = scores
            logger.info('Gather card %s/%s preview score=%.1f' % (selected + 1, len(card_xs), sc))

        for idx, cx in enumerate(card_xs):
            if idx not in scores:
                self.cook_gather_selected = idx
                logger.info('Inspect gather card %s/%s at (%s, %s)' % (idx + 1, len(card_xs), cx, GATHER_CARD_Y))
                self.tap_point(cx, GATHER_CARD_Y, name='ROGUE_GATHER_CARD')
                return True

        best = max(range(len(card_xs)), key=lambda i: (scores.get(i, 0.0), -i))
        if selected != best or not confirm_lit:
            self.cook_gather_selected = best
            logger.info('Select best gather card %s/%s (scores=%s)' % (best + 1, len(card_xs), scores))
            self.tap_point(card_xs[best], GATHER_CARD_Y, name='ROGUE_GATHER_CARD')
            return True

        logger.info('Confirm gather card %s/%s (score=%.1f)' % (best + 1, len(card_xs), scores[best]))
        self.cook_gather_scores = {}
        self.cook_gather_selected = None
        self.tap_point(*PRIMARY_CONFIRM_POINT, name='ROGUE_GATHER_OK')
        return True

    # ---- 3. Dispatch support screen (`派遣支援`) ----

    def rogue_dispatch_scores(self, image=None):
        """Count bookmarked ingredient badges for each of the 3 `派遣支援` cards."""
        if image is None:
            image = self.device.image
        return [len(count_green_badges(image, area)) for area in DISPATCH_REWARD_AREAS]

    def rogue_dispatch_can_reroll(self, index, image=None):
        """Return whether dispatch card `index` (0..2) still has `重新探索` charges > 0."""
        if image is None:
            image = self.device.image
        x1 = DISPATCH_REROLL_COUNT_XS[index]
        patch = image[564:594, x1:x1 + 60]
        if not patch.size:
            return False
        bright = float((patch.max(axis=2) > 150).mean())
        if bright < DISPATCH_REROLL_BRIGHT_MIN:
            return False
        text = self._cook_reader().read_name(image, (x1, 560, x1 + 68, 598), scale=3, raw=True) or ''
        digits = [ch for ch in text if ch.isdigit()]
        if digits and digits[0] == '0':
            return False
        return True

    def handle_rogue_dispatch(self, press):
        """Pick a `派遣支援` mission with bookmarked ingredients, or reroll when none match."""
        if not self.rogue_dispatch_appear():
            self.cook_dispatch_selected = None
            self.cook_dispatch_rerolls = 0
            self.cook_dispatch_last_frame = None
            return False
        if not press.reached():
            return True
        press.reset()

        image = self.device.image
        scores = self.rogue_dispatch_scores(image)
        rerolls = getattr(self, 'cook_dispatch_rerolls', 0)

        if max(scores) == 0 and rerolls < DISPATCH_MAX_REROLLS:
            for idx in range(3):
                if self.rogue_dispatch_can_reroll(idx, image):
                    last = getattr(self, 'cook_dispatch_last_frame', None)
                    if last is None or int(np.count_nonzero(
                            np.abs(image[420:600, 90:1190].astype(int) - last.astype(int)).max(axis=2) > 25)) > 80:
                        self.device.click_record_clear()
                    self.cook_dispatch_last_frame = image[420:600, 90:1190].copy()
                    self.cook_dispatch_rerolls = rerolls + 1
                    self.cook_dispatch_selected = None
                    logger.info('Dispatch has no bookmarked ingredients %s -> reroll card %s (%s/%s)'
                                % (scores, idx + 1, self.cook_dispatch_rerolls, DISPATCH_MAX_REROLLS))
                    self.tap_point(DISPATCH_CARD_XS[idx], DISPATCH_REROLL_Y, name='ROGUE_DISPATCH_REROLL')
                    return True

        best = max(range(3), key=lambda i: (scores[i], -i))
        confirm_lit = _orange_pixels(image, BOTTOM_RIGHT_ORANGE_AREA) >= BOTTOM_ORANGE_MIN
        if getattr(self, 'cook_dispatch_selected', None) == best and confirm_lit:
            logger.info('Confirm dispatch mission %s (scores=%s)' % (best + 1, scores))
            self.cook_dispatch_selected = None
            self.cook_dispatch_rerolls = 0
            self.cook_dispatch_last_frame = None
            self.device.click_record_clear()
            self.tap_point(*PRIMARY_CONFIRM_POINT, name='ROGUE_DISPATCH_OK')
            return True

        self.cook_dispatch_selected = best
        self.device.click_record_clear()
        logger.info('Select dispatch mission %s (scores=%s)' % (best + 1, scores))
        self.tap_point(DISPATCH_CARD_XS[best], DISPATCH_CARD_Y, name='ROGUE_DISPATCH_CARD')
        return True

    # ---- 4. Rest point -> Cooking (`派遣支援所` -> `製作料理`) ----

    def rogue_visit_rest_cook(self, press):
        """Open `製作料理` once per `派遣支援所` visit when any wanted slot still needs a Mythic dish."""
        if getattr(self, 'cook_visited_rest', False):
            return False
        if not self.rogue_cooking_any_wanted():
            self.cook_visited_rest = True
            return False
        d1, d2 = self.rogue_cooking_dish_slots()
        if (d1 or d2) and not self.rogue_cooking_needed_dishes():
            self.cook_visited_rest = True
            return False
        if not self.rogue_rest_cook_appear():
            return False
        cooldown = getattr(self, 'cook_cooldown', Timer(0))
        if not cooldown.reached():
            return False
        tries = getattr(self, 'cook_enter_tries', 0)
        if tries >= REST_COOK_TRIES:
            self.cook_visited_rest = True
            return False
        if press.reached():
            press.reset()
            self.cook_enter_tries = tries + 1
            self.cook_cooldown = Timer(2, count=1).start()
            logger.info('Open 製作料理 at 派遣支援所 (%s/%s)' % (self.cook_enter_tries, REST_COOK_TRIES))
            self.tap_point(*REST_COOK_POINT, name='ROGUE_REST_COOK')
        return True

    # ---- 5. Cooking confirm modal (`確定要進行製作嗎？`) ----

    def handle_rogue_cook_confirm(self, press):
        """Confirm crafting on `確定要進行製作嗎？` (ticking `下次登入前不再顯示` once)."""
        if not self.rogue_cook_confirm_appear():
            return False
        if not press.reached():
            return True
        press.reset()
        self.device.click_record_clear()
        if not getattr(self, 'cook_hide_confirm_clicked', False):
            self.cook_hide_confirm_clicked = True
            logger.info('Check 下次登入前不再顯示 on cooking confirm modal')
            self.tap_point(*COOK_CONFIRM_HIDE_POINT, name='ROGUE_COOK_CONFIRM_HIDE')
            return True
        logger.info('Confirm cooking craft')
        self.cook_craft_wait = Timer(3.0, count=1).start()
        self.tap_point(*COOK_CONFIRM_OK_POINT, name='ROGUE_COOK_CONFIRM_OK')
        return True

    # ---- 6. Cooking page (`製作料理`) ----

    def _cook_craft_button_lit(self, image):
        x1, y1, x2, y2 = COOK_CRAFT_BTN_AREA
        return float(image[y1:y2, x1:x2].mean()) >= COOK_CRAFT_LIT_MEAN

    def _cook_scan_rows(self, image):
        """Return list of dicts for the 4 visible dish rows on `製作料理`."""
        reader = self._cook_reader()
        rows = []
        for idx, y1 in enumerate(COOK_ROW_YS):
            name_raw = reader.read_name(
                image, (COOK_ROW_NAME_X[0], y1 + 2, COOK_ROW_NAME_X[1], y1 + 38), scale=2, raw=True
            )
            dish = match_dish_name(name_raw)
            cnt_raw = reader.read_name(
                image, (COOK_ROW_COUNT_X[0], y1 + 54, COOK_ROW_COUNT_X[1], y1 + 90), scale=2, raw=True
            ) or ''
            digits = ''.join(ch for ch in cnt_raw if ch.isdigit())
            count = int(digits) if digits else 0
            selected = _row_selected_green(image, COOK_ROW_SEL_X, y1) >= ROW_SELECTED_GREEN_MIN
            has_badge = _row_has_bookmark_badge(image, COOK_ROW_BADGE_X, y1)
            rows.append({
                'idx': idx,
                'y': y1 + 46,
                'dish': dish,
                'count': count,
                'selected': selected,
                'bookmarked': has_badge,
            })
        return rows

    def _cook_leave_page(self):
        self.cook_visited_rest = True
        self.cook_done_here = True
        self.cook_filter_toggled = False
        logger.info('Finished cooking at this rest point, return to 派遣支援所')
        self.tap_point(*COOK_BACK_POINT, name='ROGUE_COOK_BACK')

    def handle_rogue_cook_page(self, press):
        """Craft target dishes up to Mythic (`3`) in party-slot priority order."""
        if not self.rogue_cook_page_appear():
            return False
        if not press.reached() or not getattr(self, 'cook_craft_wait', Timer(0)).reached():
            return True
        press.reset()
        self.device.click_record_clear()
        self.cook_visited_rest = True

        crafts = getattr(self, 'cook_crafts', 0)
        if getattr(self, 'cook_done_here', False) or crafts >= COOK_MAX_CRAFTS_PER_VISIT or not self.rogue_cooking_any_wanted():
            self._cook_leave_page()
            return True

        image = self.device.image
        # Step 1: Turn on `僅顯示可製作的料理` once so craftable dishes jump to the top rows.
        # shortcut: checked checkbox threshold inferred from unchecked dark fill (G=63), guarded to toggle at most once per visit
        if not getattr(self, 'cook_filter_toggled', False):
            self.cook_filter_toggled = True
            x1, y1, x2, y2 = COOK_FILTER_BOX_AREA
            if float(image[y1:y2, x1:x2, 1].mean()) < 90:
                logger.info('Enable 僅顯示可製作的料理 filter')
                self.tap_point(*COOK_FILTER_BOX_POINT, name='ROGUE_COOK_FILTER')
                return True

        rows = self._cook_scan_rows(image)
        if not getattr(self, 'cook_active_dishes', []):
            bookmarked = [r['dish'] for r in rows if r['dish'] and r['bookmarked']]
            if bookmarked:
                self._cook_set_active_dishes(bookmarked)

        needed = self.rogue_cooking_needed_dishes()
        if not needed:
            logger.info('All wanted slots already hold Mythic target dishes -> leave 製作料理')
            self._cook_leave_page()
            return True

        craftable = [r for r in rows if r['dish'] and r['count'] > 0]
        lit = self._cook_craft_button_lit(image)
        if not craftable and lit:
            sel_any = next((r for r in rows if r['selected'] and r['dish']), None)
            if sel_any:
                sel_any['count'] = 1
                craftable = [sel_any]
        if not craftable:
            self._cook_leave_page()
            return True

        wanted = [r for r in craftable if r['dish'] in needed]
        if not wanted:
            scrolls = getattr(self, 'cook_scrolls', 0)
            if scrolls < COOK_MAX_SCROLLS and len(craftable) >= 4:
                self.cook_scrolls = scrolls + 1
                self.device.drag(COOK_LIST_DRAG[0], COOK_LIST_DRAG[1],
                                 point_random=(0, 0, 0, 0), hold_duration=0.25,
                                 name='ROGUE_COOK_SCROLL')
                return True
            self._cook_leave_page()
            return True

        wanted.sort(key=lambda r: (needed.index(r['dish']), r['idx']))
        pick = wanted[0]
        sel = next((r for r in craftable if r['selected']), None)
        if sel and sel['idx'] == pick['idx'] and lit:
            self.cook_crafts = crafts + 1
            self.cook_last_crafted_dish = pick['dish']
            self.cook_craft_wait = Timer(3.0, count=1).start()
            logger.info('Craft %s toward Mythic (%s/%s, needed=%s)'
                        % (pick['dish'], self.cook_crafts, COOK_MAX_CRAFTS_PER_VISIT, needed))
            self.tap_point(*COOK_CRAFT_BTN_POINT, name='ROGUE_COOK_CRAFT')
            return True

        logger.info('Select craftable dish %s (priority order=%s)' % (pick['dish'], needed))
        self.tap_point(COOK_ROW_CLICK_X, pick['y'], name='ROGUE_COOK_ROW')
        return True

    # ---- 7. Assign crafted dish (`新增料理`) ----

    def _cook_reset_assign(self):
        self.cook_assign_card = None
        self.cook_assign_pending_slot = None
        self.cook_assign_tried = set()
        self.cook_scrolls = 0

    def handle_rogue_cook_assign(self, press):
        """Assign crafted dish card by slot priority & preference, or skip/convert when unneeded."""
        if not self.rogue_cook_assign_appear():
            self.cook_assign_card = None
            self.cook_assign_pending_slot = None
            self.cook_assign_tried = set()
            return False
        if not press.reached():
            return True
        press.reset()
        self.device.click_record_clear()

        image = self.device.image
        # Wait out pot-to-assign fade-in before reading rarity or tapping a combatant row.
        x1, y1, x2, y2 = ASSIGN_CARD_NAME_AREA
        if int(np.count_nonzero(image[y1:y2, x1:x2].max(axis=2) > 170)) < 10:
            return True
        reader = self._cook_reader()
        dish = (match_dish_name(reader.read_name(image, ASSIGN_CARD_NAME_AREA, scale=2, raw=True))
                or getattr(self, 'cook_last_crafted_dish', None))
        rarity = detect_card_rarity(image, ASSIGN_CARD_NAME_AREA)
        card_key = (dish, rarity)
        if getattr(self, 'cook_assign_card', None) != card_key:
            self.cook_assign_card = card_key
            self.cook_assign_pending_slot = None
            self.cook_assign_tried = set()

        # Wide orange pill (`信用點數換算 +30`) when all combatants have >= same rarity dish
        if _orange_pixels(image, BOTTOM_LEFT_ORANGE_AREA) >= BOTTOM_ORANGE_MIN:
            if dish:
                for slot in (1, 2, 3):
                    self._cook_record_slot_rarity(slot, dish, rarity)
            logger.info('No eligible combatant for %s (%s) -> convert to credits'
                        % (dish or '?', RARITY_NAMES.get(rarity, rarity)))
            self._cook_reset_assign()
            self.tap_point(*ASSIGN_CREDITS_POINT, name='ROGUE_COOK_CREDITS')
            return True

        # Orange `確認` lit after selecting an eligible combatant row
        if _orange_pixels(image, BOTTOM_RIGHT_ORANGE_AREA) >= BOTTOM_ORANGE_MIN:
            pending = getattr(self, 'cook_assign_pending_slot', None)
            if pending in (1, 2, 3) and dish:
                self._cook_record_slot_rarity(pending, dish, rarity)
            logger.info('Confirm %s (%s) -> slot %s'
                        % (dish or '?', RARITY_NAMES.get(rarity, rarity), pending or '?'))
            self._cook_reset_assign()
            self.tap_point(*PRIMARY_CONFIRM_POINT, name='ROGUE_COOK_ASSIGN_OK')
            return True

        # Previous tap did not enable `確認` -> that slot already holds >= this rarity (or 2 full slots)
        pending = getattr(self, 'cook_assign_pending_slot', None)
        tried = getattr(self, 'cook_assign_tried', set())
        if pending in (1, 2, 3):
            tried.add(pending)
            self.cook_assign_tried = tried
            if dish:
                self._cook_record_slot_rarity(pending, dish, rarity)
            self.cook_assign_pending_slot = None

        slots_state = getattr(self, 'cook_slot_dishes', {}) or {}
        candidates = [
            slot for slot in self.rogue_cooking_priority()
            if slot not in tried
            and self.rogue_cooking_slot_wants(slot, dish)
            and (not dish or slots_state.get(slot, {}).get(dish, 0) < rarity)
        ]
        if candidates:
            slot = candidates[0]
            self.cook_assign_pending_slot = slot
            logger.info('Assign %s (%s) -> try slot %s (priority=%s)'
                        % (dish or '?', RARITY_NAMES.get(rarity, rarity), slot, candidates))
            self.tap_point(ASSIGN_ROW_X, ASSIGN_ROW_YS[slot - 1], name='ROGUE_COOK_ASSIGN_MEMBER')
            return True

        logger.info('No wanted slot needs %s (%s) -> skip' % (dish or '?', RARITY_NAMES.get(rarity, rarity)))
        self._cook_reset_assign()
        self.tap_point(*SECONDARY_SKIP_POINT, name='ROGUE_COOK_ASSIGN_SKIP')
        return True

    # ---- 8. Upgrade dish card (`請選擇欲升級的料理卡牌。`) ----

    def handle_rogue_cook_upgrade(self, press):
        """Upgrade a dish card on `請選擇欲升級的料理卡牌。` by slot priority & dish preference."""
        if not self.rogue_cook_upgrade_appear():
            self.cook_upgrade_pending = None
            self.cook_upgrade_scrolled = False
            self.cook_upgrade_tries = 0
            return False
        if not press.reached():
            return True
        press.reset()
        self.device.click_record_clear()

        if not self.rogue_cooking_any_wanted():
            logger.info('All slots set to 不要 -> skip dish upgrade')
            self.cook_upgrade_pending = None
            self.tap_point(*SECONDARY_SKIP_POINT, name='ROGUE_COOK_UPGRADE_SKIP')
            return True

        image = self.device.image
        if _orange_pixels(image, BOTTOM_RIGHT_ORANGE_AREA) >= BOTTOM_ORANGE_MIN:
            pending = getattr(self, 'cook_upgrade_pending', None)
            if pending is not None:
                slot, dish, cur_rarity = pending
                self._cook_record_slot_rarity(slot, dish, min(RARITY_MYTHIC, cur_rarity + 1))
            logger.info('Confirm dish card upgrade (pending=%s)' % (pending,))
            self.cook_upgrade_pending = None
            self.cook_upgrade_scrolled = False
            self.cook_upgrade_tries = 0
            self.tap_point(*PRIMARY_CONFIRM_POINT, name='ROGUE_COOK_UPGRADE_OK')
            return True

        reader = self._cook_reader()
        priority = self.rogue_cooking_priority()
        d1, d2 = self.rogue_cooking_dish_slots()
        dish_order = [d for d in (d1, d2) if d]
        slots_state = getattr(self, 'cook_slot_dishes', {}) or {}
        known_upgradable = [
            s for s in (1, 2, 3)
            if any(r < RARITY_MYTHIC for r in slots_state.get(s, {}).values())
        ]

        raw_rows = []
        for r_idx, (ty, cy) in enumerate(zip(UPGRADE_ROW_TITLE_YS, UPGRADE_ROW_CARD_YS)):
            row_cards = []
            for c_idx, (xl, cx) in enumerate(zip(UPGRADE_COL_LEFTS, UPGRADE_COL_CENTERS)):
                card_patch = image[ty:ty + 200, xl:xl + 185]
                if not card_patch.size or float(card_patch.mean()) < 65:
                    continue
                title_area = (xl + 45, ty, xl + 190, ty + 28)
                name = match_dish_name(reader.read_name(image, title_area, scale=2, raw=True))
                if name is None and float(card_patch.std()) < 30.0:
                    continue
                rarity = detect_card_rarity(image, title_area)
                row_cards.append((c_idx, cx, cy, name, rarity))
            if row_cards:
                raw_rows.append((r_idx, row_cards))

        if not raw_rows:
            tries = getattr(self, 'cook_upgrade_tries', 0) + 1
            self.cook_upgrade_tries = tries
            if tries >= 2:
                logger.info('No dish card found to upgrade, skip')
                self.cook_upgrade_tries = 0
                self.tap_point(*SECONDARY_SKIP_POINT, name='ROGUE_COOK_UPGRADE_SKIP')
            return True

        # Map visible rows to party slots (1..3)
        scrolled = getattr(self, 'cook_upgrade_scrolled', False)
        if len(known_upgradable) >= len(raw_rows):
            row_slots = known_upgradable[-len(raw_rows):] if scrolled else known_upgradable[:len(raw_rows)]
        else:
            row_slots = [min(3, r_idx + (2 if scrolled else 1)) for r_idx, _ in raw_rows]

        # If a higher-priority slot is scrolled below the 2 visible rows, scroll down once to check it
        if not scrolled and len(raw_rows) == 2:
            best_visible_rank = min(priority.index(s) for s in row_slots)
            hidden_slots = [s for s in priority[:best_visible_rank] if s not in row_slots]
            need_scroll = any(
                self.rogue_cooking_slot_pref(s) != SLOT_PREF_NONE
                and (not known_upgradable or s in known_upgradable)
                for s in hidden_slots
            )
            if need_scroll:
                self.cook_upgrade_scrolled = True
                logger.info('Scroll dish upgrade list to reach higher-priority slot(s) %s' % hidden_slots)
                self.device.drag(UPGRADE_LIST_DRAG[0], UPGRADE_LIST_DRAG[1],
                                 point_random=(0, 0, 0, 0), hold_duration=0.25,
                                 name='ROGUE_COOK_UPGRADE_SCROLL')
                return True

        cards = []
        for (r_idx, row_cards), slot in zip(raw_rows, row_slots):
            prio_rank = priority.index(slot)
            for c_idx, cx, cy, name, rarity in row_cards:
                wanted_rank = 0 if self.rogue_cooking_slot_wants(slot, name) else 1
                dish_rank = dish_order.index(name) if name in dish_order else len(dish_order)
                cards.append((wanted_rank, prio_rank, -rarity, dish_rank, r_idx, c_idx, slot, cx, cy, name, rarity))

        cards.sort()
        _, _, _, _, r_idx, c_idx, slot, cx, cy, name, rarity = cards[0]
        self.cook_upgrade_pending = (slot, name, rarity)
        self.cook_upgrade_tries = getattr(self, 'cook_upgrade_tries', 0) + 1
        logger.info('Select slot %s dish %s (%s, row %s col %s) to upgrade'
                    % (slot, name or '?', RARITY_NAMES.get(rarity, rarity), r_idx + 1, c_idx + 1))
        self.tap_point(cx, cy, name='ROGUE_COOK_UPGRADE_CARD')
        return True

    # ---- 9. Save materials (`選擇保存材料`) ----

    def handle_rogue_save_material(self, press):
        """Auto-select post-clear materials on `選擇保存材料` and confirm `決定`."""
        if not self.rogue_save_material_appear():
            self.cook_save_material_tries = 0
            return False
        if not press.reached():
            return True
        press.reset()
        self.device.click_record_clear()

        image = self.device.image
        if _orange_pixels(image, BOTTOM_RIGHT_ORANGE_AREA) >= BOTTOM_ORANGE_MIN:
            logger.info('Confirm saved materials -> press 決定')
            self.cook_save_material_tries = 0
            self.tap_point(*PRIMARY_CONFIRM_POINT, name='ROGUE_SAVE_MATERIAL_OK')
            return True

        tries = getattr(self, 'cook_save_material_tries', 0)
        if tries < SAVE_MATERIAL_MAX_AUTO:
            self.cook_save_material_tries = tries + 1
            logger.info('Press 自動選擇 on 選擇保存材料 (%s/%s)'
                        % (self.cook_save_material_tries, SAVE_MATERIAL_MAX_AUTO))
            self.tap_point(*SAVE_MATERIAL_AUTO_POINT, name='ROGUE_SAVE_MATERIAL_AUTO')
            return True

        logger.info('自動選擇 did not enable 決定, press 跳過')
        self.cook_save_material_tries = 0
        self.tap_point(*SECONDARY_SKIP_POINT, name='ROGUE_SAVE_MATERIAL_SKIP')
        return True

    # ---- Master dispatcher ----

    def handle_rogue_cooking(self, press):
        """Handle any active Season Chaos cooking screen before generic rogue actions."""
        if self.appear(ROGUE_MATERIAL_DETAIL, offset=(20, 20), similarity=0.88):
            if press.reached():
                press.reset()
                self.device.click_record_clear()
                logger.info('Close cooking material detail popup')
                self.tap_point(*MATERIAL_DETAIL_CLOSE_POINT, name='ROGUE_MATERIAL_DETAIL_CLOSE')
            return True
        if self.handle_rogue_cook_confirm(press):
            return True
        # Let generic dialog confirmation (`rogue_dialog_point`) handle any modal opened by `跳過`.
        if hasattr(self, 'rogue_dialog_point') and self.rogue_dialog_point():
            return False
        if self.handle_rogue_cook_assign(press):
            return True
        if self.handle_rogue_cook_upgrade(press):
            return True
        if self.handle_rogue_save_material(press):
            return True
        if self.handle_rogue_cook_bookmark(press):
            return True
        if self.handle_rogue_gather(press):
            return True
        if self.handle_rogue_dispatch(press):
            return True
        if self.handle_rogue_cook_page(press):
            return True
        return False
