"""Reforming Center daily operations."""

import math
import re
import time
from pathlib import Path

import cv2
import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.base.utils import save_image
from module.exception import GameStuckError, TaskFailed
from module.log_retention import prune_diagnostics
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.island import ISLAND_CARD_ROI, SIDEBAR_ROI, find_sidebar_template
from module.resonance.page import (
    page_resonance_prison, page_resonance_prison_admission, page_resonance_prison_daily,
    page_resonance_prison_editor, page_resonance_prison_procure, page_resonance_prison_production,
    page_resonance_prison_transfer, page_resonance_prison_warehouse,
    page_resonance_prison_weekly, page_resonance_prison_workshop, page_resonance_terminal,
)
from module.resonance.prison_data import RAW_RECIPE_DATA
from module.resonance.prison_plan import (
    ADMISSION_TRAITS, ALL_KNOWN_RECIPES, BAD_TRAITS, GOOD_TRAITS, GRADUATE_RECIPES, LEADER_AUTO_ORDER,
    LEADER_ROLE_MAP, LEVELING_FALLBACK_RECIPES, LEVELING_RECIPES, RAW_MATERIALS, RAW_ROOMS, RECIPE_INPUTS,
    LEVELING_STARS, PRODUCTION_RECIPES, RECIPE_IO_RATIOS, WeeklyOrder,
    bad_pair_is_severe, batch_net_warehouse_delta, choose_batch_duration_tier, choose_idle_raw_material,
    choose_needed_raw_material,
    choose_transfer_city, choose_weekly_orders, choose_workshop_leader, compute_intermediate_deficits,
    compute_prison_delay_minutes, compute_raw_target_quantity, estimate_raw_eta_minutes,
    expand_recipe_chain, graduate_recipe_order, grid_violations, is_bad_trait, is_good_trait, is_mild_bad_trait, match_recipe_label,
    material_deficits, max_feasible_workers, move_for_claim, order_prisoner_candidates,
    parse_order_filter, parse_raw_speed, parse_workshop_index, plan_weekly_staging_targets, plan_workshop_grid,
    plan_workshop_recipe_order, product_warehouse_crowded, raw_deposit_slider_x, raw_hourly_rate,
    raw_power_reserve_for_needs, raw_stock_limit, raw_workshop_speed,
    recipe_ingredient_need, recipe_primary_raw_room, recipe_raw_pressure, recipe_unlock_hint,
    remaining_order_deficits, reserve_orders, resolve_raw_needs, select_overloaded_daily_order_indices,
    should_stop_raw_workshop, should_transfer_overflow_products, weekly_quantity,
    workers_for_target_output, workshop_nav_card_box, workshop_role_for_recipes,
)
from module.resonance.prison_state import (
    cached_order_reserves, clear_raw_batch, clear_workshop_batch, empty_prison_state,
    get_owned_recipes, in_flight_recipe_counts, in_flight_recipe_output, load_prison_state,
    prisoner_maintenance_day, prune_stale_entries, record_daily_orders, record_owned_recipes, record_prison_summary,
    raw_pending_output, recent_raw_stock, record_raw_batch, record_raw_stock,
    record_weekly_orders, record_workshop_batch, save_prison_state,
    workshop_keys_for_index,
)
from module.resonance.profile import ResonanceProfile
from module.resonance.profit_log import MAX_SINGLE_PROFIT, record_trade_profit
from module.resonance.trade_parse import parse_fraction_text


OFFSET = (5, 5)
PRISON_CITY = '云岫桥基地'
ADMISSION_BATCH = 6
ADMISSION_VIEW = (24, 72, 1256, 652)
ADMISSION_FILTER_OPTIONS = {
    trait: (361 + 164 * (i % 5), (192, 255, 317)[i // 5])
    for i, trait in enumerate(('全部', '暴戾', '冲动', '胆小', '消极', '叛逆', '执拗', '贪婪',
                               '贪吃', '懒惰', '孤僻', '热情', '细致', '幽默'))
}
PRISON_RELEASE_VIEW = (159, 136, 1122, 575)
TRANSFER_CARD_MIN_Y = PRISON_RELEASE_VIEW[1] + 54
TRANSFER_CARD_MAX_Y = PRISON_RELEASE_VIEW[3] - 29
TRANSFER_CARD_Y_TOLERANCE = 5
TRANSFER_LIST_SCROLL_X = 530
PRISON_TRANSFER_EMPTY_SECONDS = 15 * 60


class GoldMaskedOcr(Ocr):
    """Mask warm yellow/gold coin pixels before grayscale thresholding."""

    def pre_process(self, image):
        if image is not None and getattr(image, 'ndim', 0) == 3 and image.shape[2] >= 3:
            masked = image.copy()
            r = masked[:, :, 0].astype(np.int16)
            b = masked[:, :, 2].astype(np.int16)
            masked[r - b > 35] = (30, 30, 30)
            return super().pre_process(masked)
        return super().pre_process(image)
LEVEL = Ocr((456, 14, 493, 41), lang='cnocr', letter=(255, 193, 45), threshold=100,
            alphabet='0123456789', name='Prison level')
RESIDENTS = Ocr((917, 22, 990, 51), lang='cnocr', alphabet='0123456789/', name='Prison residents')
AVAILABLE = Ocr((170, 669, 259, 699), lang='cnocr', alphabet='0123456789/', name='Prison pending admissions')
ADMISSION_OCCUPANCY = Ocr((445, 669, 550, 699), lang='cnocr', alphabet='0123456789/', name='Admission occupancy')
ADMISSION_SELECTED = Ocr([], lang='cnocr', alphabet='0123456789', name='Admission selection count')
ORDER_AMOUNT = Ocr((927, 267, 1018, 311), lang='cnocr', alphabet='0123456789', name='Prison order quantity')
ORDER_REWARD = Ocr((605, 562, 687, 578), alphabet='0123456789', name='Prison order coin reward')
ORDER_STOCK = Ocr((805, 636, 882, 660), lang='cnocr', letter=(240, 240, 240), threshold=128,
                  alphabet='0123456789', name='Prison order stock', use_preprocess=True)
ORDER_ACTION = Ocr((898, 599, 1034, 649), lang='cnocr', name='Prison order action')
ORDER_ACTION_DARK = Ocr((898, 599, 1034, 649), lang='cnocr', letter=(40, 40, 40), threshold=120,
                        name='Prison order action dark', use_preprocess=True)
ORDER_ACTION_BRIGHT = Ocr((898, 599, 1034, 649), lang='cnocr', letter=(255, 255, 255), threshold=60,
                          name='Prison order action bright')
ORDER_ROW = Ocr([], lang='cnocr', name='Prison order rows')
ORDER_NAMES = Ocr((606, 164, 883, 204), lang='cnocr', letter=(40, 40, 40), threshold=120, name='Prison order name')
RAW_WAREHOUSE = Ocr((939, 18, 1032, 44), lang='cnocr', alphabet='0123456789/', name='Prison raw warehouse')
RAW_AMOUNT = Ocr((215, 332, 335, 360), lang='cnocr', letter=(245, 245, 245), threshold=110,
                 alphabet='0123456789', name='Prison raw amount', use_preprocess=True)
RAW_BONUS = Ocr((215, 332, 335, 360), lang='cnocr', letter=(255, 160, 40), threshold=110,
                alphabet='0123456789+', name='Prison raw bonus', use_preprocess=True)
WORKERS = Ocr((1125, 32, 1255, 60), lang='cnocr', letter=(230, 200, 150), threshold=150,
              name='Prison workshop workers')
SELECTED = Ocr([], lang='cnocr', letter=(220, 150, 150), threshold=150,
               alphabet='0123456789/', name='Prison selected workers')
POWER = Ocr((1118, 25, 1238, 49), lang='cnocr', alphabet='0123456789/', name='Prison power')
POWER_2X = Ocr([], lang='cnocr', letter=(240, 240, 240), threshold=130, alphabet='0123456789/',
               name='Prison power 2x')
PRODUCT_WAREHOUSE = Ocr((900, 19, 1001, 44), lang='cnocr', alphabet='0123456789/', name='Prison product warehouse')
OUTPUT = Ocr((1143, 563, 1227, 612), lang='cnocr', alphabet='0123456789',
             letter=(255, 194, 43), threshold=120, name='Prison estimated output')
BATCH_POWER = Ocr((1165, 614, 1225, 638), lang='cnocr', letter=(220, 220, 220), threshold=120,
                  alphabet='0123456789', name='Prison batch power cost', use_preprocess=True)
MATERIAL = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=130,
               alphabet='0123456789/', name='Prison batch materials')
RECIPE_LABELS = Ocr([], lang='cnocr', name='Prison recipe labels')
WORKSHOP_ACTIONS = Ocr([], lang='cnocr', letter=(240, 240, 240), threshold=120, name='Prison workshop actions')
WEEKLY_PROGRESS = Ocr((945, 160, 1035, 188), lang='cnocr', letter=(0, 0, 0), threshold=128,
                      alphabet='0123456789/', name='Prison weekly progress')
WEEKLY_STOCK = Ocr((805, 507, 882, 532), lang='cnocr', letter=(240, 240, 240), threshold=128,
                   alphabet='0123456789', name='Prison weekly stock', use_preprocess=True)
WEEKLY_STEP = Ocr((830, 326, 1025, 349), lang='cnocr', name='Prison weekly step')
WEEKLY_NAME = Ocr((611, 120, 838, 151), lang='cnocr', name='Prison weekly name')
WEEKLY_SLOTS = Ocr((1131, 127, 1194, 162), lang='cnocr', alphabet='0123456789/', name='Prison weekly slots')
WEEKLY_ACTION = Ocr((911, 480, 1035, 511), lang='cnocr', name='Prison weekly action')
WEEKLY_QUANTITY = Ocr((580, 348, 705, 382), lang='cnocr', alphabet='0123456789/', name='Prison weekly quantity')
WEEKLY_REWARD = GoldMaskedOcr([], letter=(255, 255, 255), threshold=60, alphabet='0123456789',
                             name='Prison weekly coin reward', use_preprocess=True)
WEEKLY_MODAL_TEXT = Ocr((220, 322, 1060, 362), lang='cnocr', letter=(255, 255, 255), threshold=128,
                        name='Prison weekly modal text')
WEEKLY_ACCEPT_CHECK_OFFSET = (220, 40)
PRISON_FIELD = Ocr([], lang='cnocr', name='Prison panel fields')
RAW_WORKERS = Ocr((730, 282, 810, 314), lang='cnocr', letter=(80, 50, 50), threshold=160,
                  alphabet='0123456789/', name='Raw worker count')
RAW_WORKERS_2X = Ocr([], lang='cnocr', letter=(80, 50, 50), threshold=160,
                     alphabet='0123456789/', name='Raw worker count 2x')
RAW_WORKERS_TAB = Ocr((655, 282, 795, 314), lang='cnocr', letter=(80, 50, 50), threshold=160,
                      name='Raw worker tab')
RAW_BACKUP_WORKERS = Ocr((1070, 282, 1140, 314), lang='cnocr', letter=(220, 220, 220), threshold=130,
                         alphabet='0123456789/', name='Raw backup worker count', use_preprocess=True)
RAW_START = Ocr((244, 656, 346, 690), lang='cnocr', letter=(180, 180, 180), threshold=100,
                name='Raw production action')
RAW_DEPOSIT = Ocr((85, 439, 194, 463), lang='cnocr', alphabet='0123456789', name='Raw workshop deposit')
RAW_DEPOSIT_TITLE = Ocr((570, 300, 710, 336), lang='cnocr', letter=(240, 240, 240), threshold=120,
                        name='Raw deposit title')
RAW_DEPOSIT_AMOUNT = Ocr((550, 348, 730, 382), lang='cnocr', letter=(240, 240, 240), threshold=120,
                         alphabet='0123456789/', name='Raw deposit amount')
RAW_POWER_COST = Ocr((355, 468, 480, 498), lang='cnocr', letter=(240, 240, 240), threshold=115,
                     alphabet='0123456789', name='Raw power cost', use_preprocess=True)
RAW_CYCLE_COST = GoldMaskedOcr((330, 536, 480, 568), lang='cnocr', letter=(245, 245, 245), threshold=110,
                               alphabet='0123456789', name='Raw production cycle cost', use_preprocess=True)
RAW_SPEED = Ocr((330, 502, 480, 534), lang='cnocr', letter=(240, 240, 240), threshold=115,
                alphabet='0123456789/', name='Raw speed', use_preprocess=True)
RAW_YIELD = Ocr((355, 572, 480, 606), lang='cnocr', letter=(220, 220, 220), threshold=120,
                alphabet='0123456789', name='Raw estimated output')
RAW_YIELD_2X = Ocr([], lang='cnocr', letter=(220, 220, 220), threshold=120,
                   alphabet='0123456789', name='Raw estimated output 2x')
WORKSHOP_HEADER = Ocr((610, 12, 775, 45), lang='cnocr', letter=(235, 235, 235), threshold=130,
                      name='Prison workshop header')
WORKSHOP_NAV_TITLE = Ocr((580, 250, 705, 286), lang='cnocr', letter=(240, 240, 240), threshold=120,
                         name='Prison workshop nav title')
PROCURE_CAPACITY = Ocr((995, 20, 1108, 44), lang='cnocr', letter=(235, 235, 235), threshold=120,
                       alphabet='0123456789/', name='Procurement warehouse')
PROCURE_TITLE = Ocr([], lang='cnocr', letter=(40, 110, 230), threshold=160, name='Prison procure title')
PROCURE_AMOUNT = Ocr([], lang='cnocr', letter=(40, 40, 40), threshold=120,
                     alphabet='0123456789', name='Prison procure amount')
PROCURE_COUNT = Ocr([], lang='cnocr', letter=(80, 60, 60), threshold=130,
                    alphabet='0123456789/', name='Prison procure material count')
STORE_CAPS = Ocr([], lang='cnocr', alphabet='0123456789/', name='Prison warehouses')
STORE_AMOUNT = Ocr((550, 371, 730, 401), lang='cnocr', letter=(240, 240, 240), threshold=128,
                   alphabet='0123456789/', name='Prison transfer amount', use_preprocess=True)
STORE_AMOUNT_2X = Ocr([], lang='cnocr', letter=(240, 240, 240), threshold=128,
                      alphabet='0123456789/', name='Prison transfer amount 2x', use_preprocess=True)
STORE_NAME = Ocr((553, 252, 741, 280), lang='cnocr', name='Prison transfer item')
PICKED_TEAM = Ocr((173, 654, 256, 686), lang='cnocr', letter=(220, 140, 140), threshold=160,
                  alphabet='0123456789/', name='Prison picked team')
CARD_DAYS = Ocr([], lang='cnocr', letter=(215, 175, 65), threshold=120, alphabet='0123456789', name='Prison card days')
CARD_ROLE = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=110, alphabet='织造剪裁', name='Prison card role')
CARD_TRAIT = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=155,
                 alphabet=''.join(GOOD_TRAITS + BAD_TRAITS + ('懒惰',)), name='Prison card trait')
CARD_TRAIT_HI = Ocr([], lang='cnocr', letter=(255, 255, 255), threshold=215,
                    alphabet=''.join(GOOD_TRAITS + BAD_TRAITS + ('懒惰',)), name='Prison card trait hi')
CARD_JOB = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=160,
               alphabet='安全质量主管包工头人力资源经理', name='Prison card job')
CARD_JOB_HI = Ocr([], lang='cnocr', letter=(255, 255, 255), threshold=215,
                  alphabet='安全质量主管包工头人力资源经理', name='Prison card job hi')
CARD_ID = Ocr([], lang='cnocr', letter=(0, 0, 0), threshold=150, alphabet='0123456789', name='Prison card id')
CARD_RATE = Ocr([], lang='cnocr', letter=(225, 185, 65), threshold=120, alphabet='0123456789%', name='Prison card rate')
CARD_HP = Ocr([], lang='cnocr', letter=(235, 235, 235), threshold=120, alphabet='0123456789', name='Prison card hp')
CARD_STATUS = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=100, name='Prison card status')
EDITOR_LEADER_TOP = Ocr((886, 14, 1060, 44), lang='cnocr', letter=(245, 245, 245), threshold=130,
                        name='Prison editor leader top')
EDITOR_DETAIL_FIELD = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=130, name='Prison editor detail')
EDITOR_LEADER_BTN = Ocr((620, 662, 734, 695), lang='cnocr', letter=(40, 40, 40), threshold=120,
                        name='Prison editor leader button')
EDITOR_CARD_TRAIT = Ocr([], lang='cnocr', letter=(145, 145, 145), threshold=90,
                        alphabet=''.join(GOOD_TRAITS + BAD_TRAITS + ('懒惰',)), name='Prison editor card trait')
TRANSFER_ROUTE_CITY = Ocr([], lang='cnocr', letter=(215, 215, 215), threshold=120, name='Transfer route city')
TRANSFER_ROUTE_CAP = Ocr([], lang='cnocr', letter=(215, 215, 215), threshold=110, alphabet='0123456789/',
                         name='Transfer route cap')
TRANSFER_FIELD = Ocr([], lang='cnocr', letter=(235, 235, 235), threshold=130, name='Transfer field')
TRANSFER_MODAL_CITY_DARK = Ocr([], lang='cnocr', letter=(35, 35, 35), threshold=130,
                               name='Transfer modal city dark')

# Keep 蚕丝 excluded here: Lv36+ 缝纫工具包 -> 蚕丝 consumes scarce sewing kits.
PROCURE_INPUTS = {
    '羽绒': ('鸭',), '羊毛': ('绵羊',), '羊绒': ('山羊',), '纯棉布料': ('棉花',),
    '灯芯绒': ('棉花',), '蕾丝花边': ('亚麻',), '西服面料': ('羊毛',), '丝绸布料': ('蚕丝',),
}
PROCURE_VALUE_ITEMS = frozenset({
    '丝绸布料', '西服面料', '蕾丝花边', '羽绒', '羊绒', '羊毛', '纯棉布料',
})
DURATION_BOXES = {
    'short': (783, 657, 884, 693),
    'medium': (891, 657, 992, 693),
    'long': (999, 657, 1100, 693),
}
DURATION_DELAY_MINUTES = {'short': 125, 'medium': 245, 'long': 485}
WORKSHOP_CRAFT_MINUTES = {'short': 120, 'medium': 240, 'long': 480}
TRANSFER_ROUTE_CITIES = ('修格里城', '海角城', '荒原站', '淘金乐园', '维蒂林场', '岚心城', '黑月游乐城')
TRAIT_NAMES = GOOD_TRAITS + BAD_TRAITS + ('懒惰',)
BAD_TRAIT_CHAR_MAP = {
    '懒': '懒惰', '惰': '懒惰',
    '孤': '孤僻', '僻': '孤僻', '暴': '暴戾', '戾': '暴戾',
    '冲': '冲动', '动': '冲动', '胆': '胆小', '小': '胆小', '消': '消极', '极': '消极',
    '叛': '叛逆', '逆': '叛逆', '执': '执拗', '拗': '执拗', '吃': '贪吃', '婪': '贪婪', '贪': '贪婪',
}
GOOD_TRAIT_CHAR_MAP = {
    '细': '细致', '致': '细致', '热': '热情', '情': '热情', '幽': '幽默', '默': '幽默',
}
TRAIT_CHAR_MAP = dict(GOOD_TRAIT_CHAR_MAP, **BAD_TRAIT_CHAR_MAP)


def _ocr_first(result):
    if isinstance(result, (list, tuple)):
        return str(result[0]) if result else ''
    return str(result) if result is not None else ''


def prison_number(text):
    text = str(text).strip()
    return int(text) if re.fullmatch(r'[0-9]+', text) else None


def prison_fraction(text):
    count = parse_fraction_text(text)
    return count if count is not None and 0 <= count[0] <= count[1] and count[1] > 0 else None


def prison_button(name, box):
    return Button(area=box, color=(), button=box, name=name)


def prisoner_rarity(strip):
    pixels = strip.astype(np.int16)
    left, middle, right = [np.median(part, axis=1) for part in np.array_split(pixels, 3, axis=1)]
    rainbow = ((left[:, 2] - right[:, 2] >= 45) & (middle[:, 1] - middle[:, 0] >= 32)
               & (right[:, 1] - right[:, 2] >= 35))
    if np.count_nonzero(rainbow) >= 2:
        return 'rainbow'
    for rarity, rgb in (('purple', (195, 141, 251)), ('blue', (119, 175, 251))):
        matched = np.max(np.abs(pixels - rgb), axis=2) <= 12
        if np.count_nonzero(matched.mean(axis=1) >= 0.95) >= 2:
            return rarity
    return None


def admission_cards(image):
    cards = []
    for x in (592, 1214):
        for button in assets.TEMPLATE_PRISON_CANDIDATE.match_multi(
                image[72:575, x - 24:x + 24], similarity=0.92, threshold=10):
            button = button.move((x - 24, 72))
            x0, y0, _, _ = button.area
            if y0 < 103:  # The first card may be clipped by the top of the viewport.
                continue
            rarity = prisoner_rarity(image[y0 + 98:y0 + 108, x0 - 512:x0 - 422])
            cards.append((button, rarity))
    return cards


def admission_selected_count(image):
    r, g, b = np.moveaxis(image[674:699, 445:550].astype(np.int16), -1, 0)
    gold = (r > 145) & (g > 95) & (g - b > 50)
    if not gold.any():
        return 0
    # The first gold glyph is the plus sign. Its width scales with the numeric font.
    start = np.where(gold)[1].min() + 11
    digits = cv2.resize(gold[:, start:].astype(np.uint8) * 255, None, fx=2, fy=2)
    return prison_number(_ocr_first(ADMISSION_SELECTED.ocr([digits], direct_ocr=True)))


def admission_filter_selected(image, x, y):
    border = image[y - 22:y - 16, x - 12:x + 12]
    return np.count_nonzero(np.min(border, axis=2) >= 220) >= 15


def _match_release_card(image, offset, similarity):
    """Match the 放TA一马 button in either its old or new-skin look."""
    for card in (assets.PRISON_RELEASE_CARD, assets.PRISON_RELEASE_CARD_NEW):
        # The new-skin button sits at a fractional subpixel offset at the bottom
        # of the left column, scoring ~0.90 there vs 0.91 for the left-column rule.
        limit = similarity if card is assets.PRISON_RELEASE_CARD else min(similarity, 0.88)
        if card.match(image, offset=offset, similarity=limit):
            return card
    return None


def find_common_prisoner_release(image):
    card = assets.PRISON_RELEASE_CARD
    _, base_y, _, _ = card.area
    last_top = TRANSFER_CARD_MAX_Y
    # Each search band is shorter than the 140 px card pitch, including after a scroll.
    for top in range(PRISON_RELEASE_VIEW[1], last_top + 1, 90):
        bottom = min(top + 89, last_top)
        for dx in (0, 485):
            # The left-column template scores lower in the right column after fractional-pixel scrolling.
            similarity = 0.88 if dx else 0.91
            offset = (dx - 5, top - base_y, dx + 5, bottom - base_y)
            matched = _match_release_card(image, offset, similarity)
            if matched is not None:
                x, y, _, _ = matched.button
                # The stripe is visible through y + 28 even at the bottom of the viewport.
                rarity = prisoner_rarity(image[y + 20:min(y + 31, PRISON_RELEASE_VIEW[3]), x - 186:x - 122])
                if rarity == 'blue':
                    return matched
    return None


def _same_release_view(first, second):
    return cv2.absdiff(first, second).mean() < 0.35


def transfer_prisoner_candidates(image):
    """Read selectable elite/BOSS cards from one settled transport viewport."""
    card = assets.PRISON_RELEASE_CARD
    _, base_y, _, _ = card.area
    candidates = []
    for dx in (0, 485):
        # The left-column template scores lower in the right column after fractional-pixel scrolling.
        similarity = 0.88 if dx else 0.91
        for top in range(TRANSFER_CARD_MIN_Y, TRANSFER_CARD_MAX_Y + 1, 90):
            bottom = min(top + 89, TRANSFER_CARD_MAX_Y)
            offset = (dx - 5, top - base_y, dx + 5, bottom - base_y)
            matched = _match_release_card(image, offset, similarity)
            if matched is None:
                continue
            x, y, _, _ = matched.button
            # The stripe is visible through y + 28 even at the bottom of the viewport.
            rarity = prisoner_rarity(image[y + 20:min(y + 31, PRISON_RELEASE_VIEW[3]), x - 186:x - 122])
            if rarity in ('purple', 'rainbow'):
                candidates.append((603 + dx, y, image[y - 35:y - 12, x - 32:x + 9]))
    if not candidates:
        return []
    traits = map(parse_trait, TRANSFER_FIELD.ocr([crop for _, _, crop in candidates], direct_ocr=True))
    return [(x, y, ADMISSION_TRAITS.index(trait))
            for (x, y, _), trait in zip(candidates, traits) if trait in ADMISSION_TRAITS]


def _transfer_mistap(before, after):
    """Locate one newly selected full card on an otherwise stationary list."""
    y1, y2 = PRISON_RELEASE_VIEW[1], PRISON_RELEASE_VIEW[3]
    for x in (180, 665):
        diff = cv2.absdiff(before[y1:y2, x:x+340], after[y1:y2, x:x+340])
        if (diff > 6).mean() > 0.04:
            return None

    def blue_rows(image, x):
        strip = image[y1:y2, x-30:x+26].astype(np.int16)
        return ((strip[:, :, 2] > 155) & (strip[:, :, 2] - strip[:, :, 0] > 80)).sum(axis=1) > 32

    if not np.array_equal(blue_rows(before, 1088), blue_rows(after, 1088)):
        return None
    old, new = blue_rows(before, 603), blue_rows(after, 603)
    rows = np.flatnonzero(new & ~old)
    if (old & ~new).any() or not 125 <= len(rows) <= 135 or rows[-1] - rows[0] > 134:
        return None
    return int(y1 + rows[0] + 56)


def _transfer_scroll_delta(before, after, direction):
    """Measure a single scroll by checking the overlapping card pixels."""
    # Selection glow can spill past the checkbox across the column divider.
    before, after = (np.concatenate((view[:, 30:350], view[:, 515:835]), axis=1) for view in (before, after))
    raw_diff = cv2.absdiff(before[8:-8], after[8:-8])
    if raw_diff.mean() < 1:
        return 0
    if (raw_diff.mean(axis=2) < 3).mean() >= 0.95:
        return None
    # Fractional-pixel scrolls can displace sharp horizontal edges between frames.
    before, after = (cv2.blur(view, (1, 9)) for view in (before, after))
    zero_error = float(cv2.absdiff(before[12:-12], after[12:-12]).mean())
    # Inertia can move the list farther than the gesture. Keep at least one full card row in common.
    limit = before.shape[0] - 156
    top = before.shape[0] - limit - 76 - 8 if direction > 0 else limit + 8
    matches = cv2.matchTemplate(after, before[top:top + 76], cv2.TM_CCOEFF_NORMED).ravel()
    start, stop = (top + 1, top + limit + 1) if direction > 0 else (top - limit, top)

    def overlap_errors(delta):
        old, new = (before[:-delta], after[delta:]) if delta > 0 else (before[-delta:], after[:delta])
        int_err = float(cv2.absdiff(old[12:-12], new[12:-12]).mean())
        # Compare half-pixel shifted overlaps so fractional scrolls do not lose to 140 px repeating-row aliases.
        o = old[12:-12].astype(np.float32)
        n = new[12:-12].astype(np.float32)
        n_m = 0.5 * (new[11:-13].astype(np.float32) + n)
        n_p = 0.5 * (n + new[13:-11].astype(np.float32))
        sub_err = min(int_err, float(np.abs(o - n_m).mean()), float(np.abs(o - n_p).mean()))
        return sub_err, int_err

    best_delta, best_sub, best_int = None, 4.0, 4.0
    for index in np.flatnonzero(matches[start:stop] >= 0.92):
        delta = int(index) + start - top
        sub_err, int_err = overlap_errors(delta)
        # Similar neighboring rows can outscore the true strip match. Compare the whole overlap.
        if sub_err < best_sub or (abs(sub_err - best_sub) < 0.05 and int_err < best_int):
            best_delta, best_sub, best_int = delta, sub_err, int_err
    if best_delta is None:
        return None
    # Refine within +/-1 px using unshifted overlap error so the nearest integer delta wins.
    lo, hi = (1, limit) if direction > 0 else (-limit, -1)
    refined_delta, refined_int = best_delta, best_int
    for cand in range(max(lo, best_delta - 1), min(hi, best_delta + 1) + 1):
        sub_err, int_err = overlap_errors(cand)
        if sub_err <= best_sub + 0.15 and int_err < refined_int:
            refined_delta, refined_int = cand, int_err
    if zero_error <= best_sub:
        return None
    return refined_delta


def prisoner_transport_status(image):
    """Recognize the shared transport/list button and distinguish its two backgrounds."""
    entry = assets.PRISON_RELEASE_ENTRY
    if not entry.match(image, offset=(8, 8), similarity=0.92):
        return None
    x1, y1, x2, y2 = entry.button
    brightness = np.median(image[y1:y2, x1:x2])
    if brightness >= 220:
        return 'enabled'
    if 115 <= brightness <= 150:
        return 'disabled'
    return None


def _find_transfer_modal_city_bands(image):
    """Find visible city card title bands `[(y0, y1, is_blue), ...]` in the transfer goods modal."""
    strip = image[136:574, 350:400]
    active = strip.mean(axis=(1, 2)) > 100.0
    bands = []
    start = None
    for idx, flag in enumerate(active):
        if flag and start is None:
            start = idx
        elif not flag and start is not None:
            if idx - start >= 26:
                y0, y1 = 136 + start, 136 + idx
                band = image[y0:y1, 350:400]
                is_blue = bool(float(band[:, :, 2].mean()) - float(band[:, :, 0].mean()) > 40.0)
                bands.append((y0, y1, is_blue))
            start = None
    if start is not None and len(active) - start >= 26:
        y0, y1 = 136 + start, 136 + len(active)
        band = image[y0:y1, 350:400]
        is_blue = bool(float(band[:, :, 2].mean()) - float(band[:, :, 0].mean()) > 40.0)
        bands.append((y0, y1, is_blue))
    return bands or [(148 + 83 * i, 182 + 83 * i, False) for i in range(5)]


def parse_trait(text):
    cleaned = re.sub(r'[^\u4e00-\u9fff]', '', str(text))
    for trait in TRAIT_NAMES:
        if trait in cleaned:
            return trait
    # 实机中「懒惰/叛逆」偶发前缀错读为好词首字（如「幽惰」「热逆」「消惰」），
    # 单字兜底必须先判懒惰，再判其它负面特征，最后才判正面特征，绝不放过懒惰/恶癖。
    for char in cleaned:
        if char in ('懒', '惰'):
            return '懒惰'
    for char in cleaned:
        if char in BAD_TRAIT_CHAR_MAP:
            return BAD_TRAIT_CHAR_MAP[char]
    for char in cleaned:
        if char in GOOD_TRAIT_CHAR_MAP:
            return GOOD_TRAIT_CHAR_MAP[char]
    return ''


def parse_card_rate(text):
    """Parse prisoner bonus percentage, correcting trailing `%` misread as `0` (e.g. `50` -> `5`)."""
    raw = str(text or '').strip()
    digits = re.sub(r'\D', '', raw)
    val = prison_number(digits) or 0
    if val >= 20 and val % 10 == 0 and '%' not in raw:
        val //= 10
    return val


def parse_leader_job(text):
    cleaned = re.sub(r'[^\u4e00-\u9fff]', '', str(text))
    for job in LEADER_AUTO_ORDER:
        if job in cleaned:
            return job
    patterns = (
        ('包工头', ('包', '工', '头'), 1),
        ('质量主管', ('质', '量'), 1),
        ('安全主管', ('安', '全'), 1),
        ('人力资源经理', ('人', '力', '资', '源', '经', '理'), 2),
    )
    for job, chars, threshold in patterns:
        if sum(ch in cleaned for ch in chars) >= threshold:
            return job
    return ''


def _picker_card_strips(image):
    # Keep the left part of each card, clear of the ID at x+120 even in clipped rows.
    columns = 28 + 207 * np.arange(6)
    return image[72:632, columns[:, None] + np.arange(12, 112), :]


def _picker_edges(strips):
    # Card borders and nameplates have sharp horizontal edges across most of a column.
    gray = strips[:, :, ::4].mean(axis=3)
    return ((np.abs(np.diff(gray, axis=0)) >= 35).mean(axis=2) >= 0.75).astype(np.uint8)


def _picker_edges_match(a, b):
    kernel = np.ones((3, 1), dtype=np.uint8)
    missed = (a > cv2.dilate(b, kernel)).sum() + (b > cv2.dilate(a, kernel)).sum()
    return missed <= (a.sum() + b.sum()) / 4


def _picker_same_view(before, after, edges):
    # Detect a different row landing at the same y, without comparing the animated gaps.
    pixels = np.abs(before[:, :, ::4].astype(np.int16) - after[:, :, ::4]).max(axis=3)
    visible = cv2.dilate(edges, np.ones((31, 1), dtype=np.uint8)).astype(bool)
    changed = ((pixels[1:] >= 26) & visible[:, :, None]).sum(axis=(0, 2))
    return np.all(changed <= visible.sum(axis=0) * pixels.shape[2] * 0.15)


def _card_matches_candidate(entry, target_cand):
    tid = str(target_cand.get('id') or '')
    eid = str(entry.get('id') or '')
    if entry.get('trait', '') != target_cand.get('trait', ''):
        return False
    if len(tid) == 6 and len(eid) == 6:
        return tid == eid
    if entry.get('job', '') != target_cand.get('job', ''):
        return False
    if target_cand.get('days') and entry.get('days') != target_cand.get('days'):
        return False
    if target_cand.get('rate') and entry.get('rate') != target_cand.get('rate'):
        return False
    return True


def parse_transfer_city(text):
    cleaned = re.sub(r'[^\u4e00-\u9fff]', '', str(text))
    for city in TRANSFER_ROUTE_CITIES:
        if city in cleaned or city[:2] in cleaned:
            return city
    for city in TRANSFER_ROUTE_CITIES:
        distinct = [ch for ch in city if ch != '城']
        if len(cleaned) >= 2 and sum(ch in cleaned for ch in distinct) >= max(1, len(distinct) - 1) and sum(
                ch in cleaned for ch in city) >= len(city) - 1:
            return city
    for token, city in (
        ('岚', '岚心城'), ('淘', '淘金乐园'), ('蒂', '维蒂林场'),
        ('修', '修格里城'), ('角', '海角城'), ('荒', '荒原站'), ('黑', '黑月游乐城'),
    ):
        if token in cleaned:
            return city
    return ''


def _read_raw_workers(image, known_max=None):
    """Read `(workers, max_workers)` from a raw workshop, with 2x upscale and slash fallback."""
    raw = _ocr_first(RAW_WORKERS.ocr(image))
    frac = prison_fraction(raw)
    if frac is not None:
        if (frac[1] >= 10 and frac[0] < 10
                and image is not None and len(getattr(image, 'shape', ())) >= 2
                and image.shape[0] >= 314 and image.shape[1] >= 795):
            tab = _ocr_first(RAW_WORKERS_TAB.ocr(image))
            match = re.search(r'(\d+)\s*/\s*(\d+)', str(tab or ''))
            if match:
                alt = (int(match.group(1)), int(match.group(2)))
                if alt[1] == frac[1] and frac[0] < alt[0] <= alt[1] and str(alt[0]).endswith(str(frac[0])):
                    return alt
        return frac
    raw2 = ''
    if (image is not None and len(getattr(image, 'shape', ())) >= 2
            and image.shape[0] >= 314 and image.shape[1] >= 810):
        up = cv2.resize(image[282:314, 730:810], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        raw2 = _ocr_first(RAW_WORKERS_2X.ocr([up], direct_ocr=True))
        frac = prison_fraction(raw2)
        if frac is not None:
            return frac
    if (image is not None and len(getattr(image, 'shape', ())) >= 2
            and image.shape[0] >= 314 and image.shape[1] >= 795):
        tab = _ocr_first(RAW_WORKERS_TAB.ocr(image))
        match = re.search(r'(\d+)\s*/\s*(\d+)', str(tab or ''))
        if match:
            alt = (int(match.group(1)), int(match.group(2)))
            if 0 <= alt[0] <= alt[1] and alt[1] > 0:
                return alt
    digits = re.sub(r'\D', '', str(raw2 or raw or ''))
    if known_max and int(known_max) > 0:
        max_qty = int(known_max)
        max_s = str(max_qty)
        if digits.endswith(max_s):
            prefix = digits[:-len(max_s)]
            if prefix.isdigit() and 0 <= int(prefix) <= max_qty:
                return int(prefix), max_qty
            if len(prefix) >= 2 and prefix.endswith('1') and 0 <= int(prefix[:-1]) <= max_qty:
                return int(prefix[:-1]), max_qty
    elif len(digits) == 2 and digits[0] == digits[1] and int(digits[1]) > 0:
        return int(digits[0]), int(digits[1])
    return None


def _strip_route_cap_icon(crop):
    """Mask the bright cube icon on transfer route capacity rows before OCR."""
    if crop is None or getattr(crop, 'ndim', 0) != 3 or crop.shape[0] < 20 or crop.shape[1] < 24:
        return crop
    cleaned = crop.copy()
    mask = (cleaned.min(axis=2) > 130).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    for k in range(1, count):
        x, _, w, h, _ = stats[k]
        if h >= 18 and w >= 16:
            cleaned[labels == k] = (25, 30, 38)
            cleaned[:, :min(cleaned.shape[1], int(x) + int(w) + 2)] = (25, 30, 38)
    return cleaned


def _read_raw_yield(image):
    """Read estimated raw yield and 2x-verify unusually large (>1500) reads."""
    amount = prison_number(RAW_YIELD.ocr(image))
    if ((amount is None or amount > 1500)
            and image is not None and getattr(image, 'shape', (0, 0))[0] >= 606 and image.shape[1] >= 480):
        up = cv2.resize(image[572:606, 355:480], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        alt = prison_number(_ocr_first(RAW_YIELD_2X.ocr([up], direct_ocr=True)))
        if alt is not None and (amount is None or (amount > 1500 and 0 < alt <= 1500)):
            return alt
    return amount


def _read_raw_speed(image):
    """Read `(qty, hours)` speed from raw workshop '生产速度' row."""
    return parse_raw_speed(RAW_SPEED.ocr(image))


def _raw_is_running(image):
    """Detect running raw workshop state via red 终止 and yellow 加速 bottom buttons."""
    if image is None or getattr(image, 'shape', (0, 0))[0] < 694 or image.shape[1] < 482:
        return False
    stop_btn = image[652:694, 52:255].mean(axis=(0, 1))
    accel_btn = image[652:694, 270:482].mean(axis=(0, 1))
    return bool(
        stop_btn[0] > 175 and stop_btn[0] - stop_btn[1] > 70 and stop_btn[0] - stop_btn[2] > 70
        and accel_btn[0] > 190 and accel_btn[1] > 130 and accel_btn[2] < 60
    )


def _match_raw_material_label(label, outputs):
    """Match a raw workshop recipe label, tolerating single-character OCR drift when unambiguous."""
    cleaned = str(label or '').replace(' ', '')
    if not cleaned or not outputs:
        return None
    for mat in sorted(outputs, key=len, reverse=True):
        if mat in cleaned:
            return mat
    room_mats = []
    out_set = set(outputs)
    for mats in RAW_ROOMS.values():
        if out_set & set(mats):
            room_mats.extend(mats)
    if not room_mats:
        room_mats = list(outputs)
    for mat in sorted(set(room_mats), key=len, reverse=True):
        if mat in cleaned:
            return mat if mat in out_set else None
    stem = re.sub(r'(?:采制法|取制法|制造法|织造法|制法)$', '', cleaned)
    if len(stem) >= 2:
        fuzzy = [
            mat for mat in dict.fromkeys(room_mats)
            if len(mat) == len(stem) and sum(a == b for a, b in zip(mat, stem)) == len(mat) - 1
        ]
        if len(fuzzy) == 1 and fuzzy[0] in out_set:
            return fuzzy[0]
    return None


def _raw_slot_selected(image, idx):
    """Return True if raw workshop WORKTABLE recipe card `idx` (0..3) shows its gold selection border."""
    if image is None or getattr(image, 'shape', (0, 0))[0] < 130 or image.shape[1] < 1180 or not (0 <= idx < 4):
        return False
    x = 576 + 152 * idx
    border = image[120:130, x:x + 142]
    yellow = ((border[:, :, 0] > 180) & (border[:, :, 1] > 150) & (border[:, :, 2] < 80)).mean()
    return float(yellow) >= 0.10


def _read_selected_raw_material(image, outputs):
    """Identify highlighted WORKTABLE raw recipe matching one of `outputs`."""
    if image is None or getattr(image, 'shape', (0, 0))[0] < 262 or image.shape[1] < 1180 or not outputs:
        return None
    for idx in range(4):
        if not _raw_slot_selected(image, idx):
            continue
        x = 576 + 152 * idx
        label = _ocr_first(PRISON_FIELD.ocr([image[236:262, x:x + 142]], direct_ocr=True)).replace(' ', '')
        if not label:
            continue
        matched = _match_raw_material_label(label, outputs)
        if matched is not None:
            return matched
    return None


def _parse_raw_amount_total(text):
    cleaned = str(text or '').replace(' ', '')
    return sum(map(int, cleaned.split('+'))) if re.fullmatch(r'\d+(?:\+\d+)?', cleaned) else 0


def find_picker_rows(image):
    """Return top-y offsets of visible 2x6 card rows on the prisoner picker screen."""
    if image is None or getattr(image, 'shape', (0, 0))[0] < 640:
        return [85, 308]
    gray = image.mean(axis=2)
    # Use the standard top page positions immediately when the header gap above row 0 is clean.
    if gray[72:81, 35:210].mean() < 110 and gray[83:87, 35:210].mean() > 140:
        return [85, 308]
    rows = []
    y = 72
    while y <= 425:
        hits = 0
        for col in range(6):
            x = 28 + 207 * col
            above = float(gray[y - 6:y - 1, x + 20:x + 160].mean())
            border = float(gray[y:y + 3, x + 20:x + 160].mean())
            strip = float(gray[y + 174:y + 196, x + 20:x + 160].mean())
            gap_below = float(gray[y + 209:y + 218, x + 20:x + 160].mean()) if y + 218 < 632 else 40.0
            if border > above + 30 and strip > 135 and gap_below < strip - 35:
                hits += 1
        if hits >= 1:
            rows.append(y)
            y += 180
        else:
            y += 1
    return rows or [85, 308]


def _duration_selected(image, tier):
    box = DURATION_BOXES.get(tier)
    if box is None or image is None or getattr(image, 'shape', (0, 0))[0] <= box[3]:
        return False
    x0, y0, x1, y1 = box
    rgb = image[y0:y1, x0:x1].mean(axis=(0, 1))
    return float(rgb[2] - rgb[0]) > 80.0


def _daily_action_blue(image):
    if image is None or getattr(image, 'shape', (0, 0))[0] < 650:
        return False
    rgb = image[606:648, 885:1028].mean(axis=(0, 1))
    return float(rgb[2] - rgb[0]) > 60.0


def _daily_action_gold(image):
    if image is None or getattr(image, 'shape', (0, 0))[0] < 650:
        return False
    rgb = image[606:648, 885:1028].mean(axis=(0, 1))
    return float(rgb[0] - rgb[2]) > 80.0


def _is_locked_workshop_card(card):
    """Detect tall yellow-black hazard-striped expansion columns in 3x6 workshop grids."""
    if card is None or getattr(card, 'shape', (0, 0))[0] < 85 or card.shape[1] < 20:
        return False
    left = card[:85, :10]
    right = card[:85, -10:]
    left_y = ((left[:, :, 0] > 160) & (left[:, :, 1] > 120) & (left[:, :, 2] < 60)).mean()
    right_y = ((right[:, :, 0] > 160) & (right[:, :, 1] > 120) & (right[:, :, 2] < 60)).mean()
    return float(left_y) >= 0.35 and float(right_y) >= 0.35


def _is_empty_workshop_card(card):
    """Detect unoccupied workshop seats while keeping dark-helmet prisoners with low head contrast."""
    if card is None or getattr(card, 'shape', (0, 0))[0] < 114 or card.shape[1] < 109:
        return True
    empty_score, _ = assets.TEMPLATE_PRISON_MACHINE_EMPTY.match_result(card[40:93, :109])
    if empty_score >= 0.87:
        return True
    if float(card[20:80, 22:76].std()) >= 38.0:
        return False
    portrait = card[15:114, 8:95]
    sat = float((portrait.max(axis=2).astype(np.int16) - portrait.min(axis=2).astype(np.int16)).mean())
    return sat < 8.0


def _is_picker_card_stationed(card):
    """Detect the bottom-right white house+number badge shown on already-stationed idle prisoners."""
    if card is None or getattr(card, 'shape', (0, 0))[0] < 170 or card.shape[1] < 180:
        return False
    badge = card[146:170, 144:180]
    white = ((badge[:, :, 0] > 215) & (badge[:, :, 1] > 215) & (badge[:, :, 2] > 215)).mean()
    dark = (badge.mean(axis=2) < 160).mean()
    return bool(white > 0.04 and dark > 0.40)


def _is_busy_production_card(card):
    """Return True if a non-empty production card is genuinely busy ('生产计划中').

    Resonance's client can leak another workshop's countdown digits onto an idle card's
    bottom-right timer strip without the dark dim veil or '生产计划中' overlay, dropping
    TEMPLATE_PRISON_IDLE below 0.91. Real busy cards dim the timer strip (~68-73 vs idle
    ~101-118) and upper-right card background (~34-44 vs ~57-75).
    """
    badge = card[88:115, 102:191]
    if assets.TEMPLATE_PRISON_IDLE.match_result(badge)[0] >= 0.91:
        return False
    return float(badge.mean()) < 88.0 or float(card[10:35, 110:185].mean()) < 50.0


def _raw_action_startable(text):
    cleaned = str(text or '').replace(' ', '')
    return '开始' in cleaned or '开生产' in cleaned


def _find_transfer_room_box(image):
    """Locate 转运中心 in the right-hand prison column and return a safe interior click box."""
    if image is None or getattr(image, 'shape', (0, 0))[0] < 620:
        return None
    label = assets.PRISON_TRANSFER_ROOM_LABEL
    if label.match(image, offset=(-110, -190, 420, 58), similarity=0.90):
        return tuple(label.button)
    ys = (425, 455, 485, 515, 548, 580)
    crops = [cv2.resize(image[y:y + 36, 675:785], None, fx=2, fy=2) for y in ys]
    labels = TRANSFER_FIELD.ocr(crops, direct_ocr=True)
    power_y = None
    for y, raw in zip(ys, labels):
        text = str(raw or '').replace(' ', '')
        if not text:
            continue
        # 电力中心 can read as "07心". A shared suffix alone cannot identify the room.
        if '转运' in text or (('转' in text or '运' in text) and ('中' in text or '心' in text)):
            return (760, min(645, y + 48), 855, min(680, y + 88))
        if power_y is None and ('电' in text or '力' in text):
            power_y = y
    if power_y is not None and power_y + 170 <= 645:
        return (760, power_y + 170, 855, min(680, power_y + 210))
    return None


def _transfer_open_ready(image):
    """Detect the bright yellow '详情' button popped up beside the zoomed transfer center."""
    if image is None or getattr(image, 'shape', (0, 0))[0] < 350:
        return False
    btn = image[296:344, 710:874]
    yellow = ((btn[:, :, 0] > 215) & (btn[:, :, 1] > 155) & (btn[:, :, 2] < 45)).mean()
    return float(yellow) >= 0.45


_WORKSHOP_MEDICAL_ROI = (310, 600, 384, 670)
_WORKSHOP_INCIDENT_ROI = (405, 600, 479, 670)


def _has_red_alert_in_box(image, box):
    """Return True if a red triangle alert icon occupies at least 6% of ``box``."""
    x0, y0, x1, y1 = box
    if image is None or getattr(image, 'shape', (0, 0))[0] < y1 or image.shape[1] < x1:
        return False
    roi = image[y0:y1, x0:x1]
    red = ((roi[:, :, 0] > 180) & (roi[:, :, 1] < 80) & (roi[:, :, 2] < 80)).mean()
    return float(red) >= 0.06


def _has_medical_event(image):
    """Detect the bottom-left red triangle '医疗处理' alert on the workshop screen."""
    return _has_red_alert_in_box(image, _WORKSHOP_MEDICAL_ROI)


def _has_incident_event(image):
    """Detect the bottom-left red triangle '事件处理' alert on the workshop screen."""
    return _has_red_alert_in_box(image, _WORKSHOP_INCIDENT_ROI)


def _alert_roi_unchanged(before, after, box):
    """Return True when both the alert box and its top-right badge did not change."""
    x0, y0, x1, y1 = box
    if (before is None or after is None
            or getattr(before, 'shape', (0, 0))[0] < y1 or before.shape[1] < x1
            or getattr(after, 'shape', (0, 0))[0] < y1 or after.shape[1] < x1):
        return False
    full_diff = float(np.abs(before[y0:y1, x0:x1].astype(np.int16) - after[y0:y1, x0:x1].astype(np.int16)).mean())
    bx0, by1 = max(x0, x1 - 30), min(y1, y0 + 32)
    badge_diff = float(np.abs(before[y0:by1, bx0:x1].astype(np.int16) - after[y0:by1, bx0:x1].astype(np.int16)).mean())
    return full_diff < 0.5 and badge_diff < 1.0


def order_row_selected(image, y):
    # The empty area below the row title is blue only on the selected row.
    red, _, blue = np.median(image[y + 27:y + 36, 1105:1175], axis=(0, 1))
    return blue >= 200 and blue - red >= 100


def order_is_deliverable(required, stock, action):
    return bool(required and stock is not None and stock >= required and
                any(label in action for label in ('提交', '递交', '交付', '完成订单')))


def _read_power(image):
    power = prison_fraction(POWER.ocr(image))
    if power is not None or image is None or getattr(image, 'shape', (0, 0))[0] < 49 or image.shape[1] < 1238:
        return power
    crop = cv2.resize(image[25:49, 1118:1238], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    return prison_fraction(_ocr_first(POWER_2X.ocr([crop], direct_ocr=True)))


def read_raw_amount(image):
    """Read base raw-workshop yield and append any orange '+bonus' amount."""
    base = RAW_AMOUNT.ocr(image).replace(' ', '')
    crop = image[332:360, 215:335]
    red = crop[:, :, 0].astype(np.int16)
    blue = crop[:, :, 2].astype(np.int16)
    if ((red > 180) & (red - blue > 80)).sum() >= 15:
        bonus = RAW_BONUS.ocr(image).replace(' ', '').lstrip('+')
        if base.isdigit() and bonus.isdigit():
            return f'{base}+{bonus}'
    return base


def raw_fits_warehouse(capacity, amount):
    amount = str(amount).replace(' ', '')
    return bool(capacity and re.fullmatch(r'\d+(?:\+\d+)?', amount)
                and 0 < sum(map(int, amount.split('+'))) <= capacity[1] - capacity[0])


def recipe_priority(level, graduate, wanted):
    if level == 60 and graduate:
        return GRADUATE_RECIPES
    return tuple(dict.fromkeys([name for name in wanted if name in RECIPE_INPUTS] + list(LEVELING_FALLBACK_RECIPES)))


def affordable_materials(counters):
    return bool(counters) and all(count and 0 < count[1] <= count[0] for count in counters)


class ResonancePrison(ResonanceProfile):
    """Run the center independently of caravan cargo and the current docking plan."""

    def load_prison_ledger(self):
        self._state_name = getattr(self.config, 'config_name', '')
        self._prison_state = load_prison_state(self._state_name) if self._state_name else empty_prison_state()

    def _get_prison_state(self):
        state = getattr(self, '_prison_state', None)
        if not isinstance(state, dict):
            state = empty_prison_state()
            self._prison_state = state
        return state

    def _save_prison_state(self):
        name = getattr(self, '_state_name', '')
        if name and getattr(self, '_prison_state_dirty', False):
            save_prison_state(name, self._get_prison_state())
            self._prison_state_dirty = False

    def _invalidate_staff_arrangement(self):
        self._picker_no_good_traits = False
        self._picker_exhausted_mfg = False
        self._picker_exhausted_raw = False
        if self._get_prison_state().pop('staff_arranged', None):
            self._prison_state_dirty = True
            self._save_prison_state()

    def _consume_prison_breakout(self):
        if getattr(self.device, '_prison_breakout_seen', False) is not True:
            return False
        self._invalidate_staff_arrangement()
        self.device._prison_breakout_seen = False
        return True

    def _mark_workshop_idle(self, index, only_expired=False):
        idle = getattr(self, '_idle_workshops', None)
        if idle is None:
            idle = set()
            self._idle_workshops = idle
        idle.add(int(index))
        state = self._get_prison_state()
        workshops = state.get('workshops') or {}
        now_ts = time.time()
        removed_out = 0
        for key in workshop_keys_for_index(state, index):
            entry = workshops.get(key) or {}
            if only_expired:
                try:
                    fin = float(entry.get('finish_at'))
                    if fin > now_ts + 300.0:
                        continue
                except (TypeError, ValueError):
                    pass
            removed_out += int(entry.get('output') or 0)
        if clear_workshop_batch(state, index, only_expired=only_expired, now=now_ts):
            if removed_out:
                self._planned_product = max(0, getattr(self, '_planned_product', 0) - removed_out)
            self._prison_state_dirty = True
            self._save_prison_state()

    def _mark_workshop_started(self, index, recipe, output, tier, raw_inputs=None):
        idle = getattr(self, '_idle_workshops', None)
        if idle is not None:
            idle.discard(int(index))
        duration = WORKSHOP_CRAFT_MINUTES.get(tier, 120)
        if recipe in PRODUCTION_RECIPES:
            duration = duration * PRODUCTION_RECIPES[recipe].hours // 2
        record_workshop_batch(self._get_prison_state(), index, recipe, output, tier, duration,
                              raw_inputs=raw_inputs)
        self._prison_state_dirty = True
        self._save_prison_state()

    def _mark_raw_idle(self, category):
        if not category:
            return
        if hasattr(self, '_active_raw_materials'):
            self._active_raw_materials.pop(category, None)
        state = self._get_prison_state()
        clear_raw_batch(state, category)
        state.setdefault('raw_idle_at', {})[category] = time.time()
        self._prison_state_dirty = True
        self._save_prison_state()

    def _mark_raw_started(self, category, material, output, duration_minutes=60, speed=None,
                          target=None, produced=None, claimed=None, preserve_started=False):
        record_raw_batch(
            self._get_prison_state(), category, material, output,
            duration_minutes=duration_minutes, speed=speed, target=target,
            produced=produced, claimed=claimed, preserve_started=preserve_started,
        )
        self._prison_state_dirty = True
        self._save_prison_state()

    def _record_raw_claimed(self, category, amount_text):
        """Clear ledger after completed raw claim, or accumulate claimed qty if still running."""
        if not _raw_is_running(self.device.image):
            self._mark_raw_idle(category)
            return
        if category and getattr(self, '_prison_state', None) is not None:
            entry = self._get_prison_state().get('raw_workshops', {}).get(str(category))
            if isinstance(entry, dict):
                qty = _parse_raw_amount_total(amount_text)
                if qty > 0:
                    entry['claimed'] = max(0, int(entry.get('claimed') or 0)) + qty
                    self._prison_state_dirty = True
                    self._save_prison_state()

    def _raw_room_category(self, image):
        if image is None or getattr(image, 'shape', (0, 0))[0] < 53 or image.shape[1] < 578:
            return None
        room = PRISON_FIELD.ocr([image[21:53, 355:578]], direct_ocr=True)[0]
        return next((key for key, label in (
            ('plant', '植物纤维'), ('animal', '动物纤维'),
            ('sewing', '缝纫工具'), ('artificial', '人造纤维'),
        ) if label in room), None)

    def _clear_prison_overlay(self):
        for _ in self.loop(skip_first=False, timeout=5):
            if not self.handle_prison_daily_report():
                break
        else:
            return
        if self.appear_then_click(assets.PRISON_OVERFLOW, offset=OFFSET, interval=2):
            self.device.screenshot()
        if self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
            self.interval_clear(assets.PRISON_STORE_CANCEL)
            for _ in self.loop(skip_first=False, timeout=5):
                if self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                    break
                if self.appear_then_click(assets.PRISON_STORE_CANCEL, offset=OFFSET, interval=1):
                    continue
        elif self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
            self.appear_then_click(assets.PRISON_WEEKLY_CANCEL, offset=OFFSET, interval=1)
        elif self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
            self.device.click(prison_button('PRISON_TRANSFER_MODAL_CLOSE', (640, 35, 665, 52)))
            self.device.screenshot()
        elif self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
            self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1)
            self.wait_until_appear(assets.PRISON_EDITOR, offset=OFFSET, timeout=4, skip_first_screenshot=False)
            if self._unsaved_editor_modal(self.device.image):
                self.device.click(prison_button('PRISON_EDITOR_DISCARD', (200, 468, 430, 502)))
                self.device.screenshot()
        elif self._unsaved_editor_modal(self.device.image):
            self.device.click(prison_button('PRISON_EDITOR_DISCARD', (200, 468, 430, 502)))
            self.device.screenshot()
        elif self._unlock_area_modal(self.device.image):
            self.device.click(prison_button('PRISON_UNLOCK_CANCEL', (200, 535, 440, 580)))
            self.device.screenshot()
        elif self.appear(assets.PRISON_CENTER, offset=OFFSET):
            pass
        elif self.appear(assets.PRISON_ORDER_ENTRY, offset=OFFSET):
            self.device.click(prison_button('PRISON_ROOM_DISMISS', (1100, 220, 1200, 300)))
            self.device.screenshot()
        elif self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
            self.device.screenshot()

    @staticmethod
    def _unsaved_editor_modal(image):
        if image is None or getattr(image, 'shape', (0, 0))[0] < 520:
            return False
        left_gray = image[460:506, 200:430].mean(axis=(0, 1))
        right_rgb = image[460:506, 840:1080].mean(axis=(0, 1))
        bar = image[265:345, 420:860].mean()
        return (55 < left_gray.mean() < 120 and abs(float(left_gray[0] - left_gray[2])) < 15
                and float(right_rgb[2] - right_rgb[0]) > 90 and bar < 75)

    @staticmethod
    def _unlock_area_modal(image):
        if image is None or getattr(image, 'shape', (0, 0))[0] < 600:
            return False
        left_gray = image[535:580, 100:450].mean(axis=(0, 1))
        right_rgb = image[535:580, 750:1150].mean(axis=(0, 1))
        bar = image[250:320, 420:650].mean()
        return (60 < left_gray.mean() < 120 and abs(float(left_gray[0] - left_gray[2])) < 15
                and float(right_rgb[2] - right_rgb[0]) > 90 and bar < 90)

    def goto_prison(self):
        self._clear_prison_overlay()
        self.ui_ensure(page_resonance_terminal, skip_first_screenshot=False)
        click = Timer(1.5)
        for _ in self.loop(timeout=15):
            if self.handle_prison_daily_report():
                continue
            if self.appear(assets.PRISON_HUB, offset=OFFSET):
                self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
                for _ in self.loop(skip_first=False, timeout=3):
                    if self.handle_prison_daily_report():
                        continue
                    if prison_fraction(RESIDENTS.ocr(self.device.image)) is not None:
                        return True
                return self.ui_page_appear(page_resonance_prison)
            if self.appear(assets.OP_BACK, offset=OFFSET) and click.reached():
                card = find_sidebar_template(self.device.image, assets.TEMPLATE_PRISON_TERMINAL_CARD, ISLAND_CARD_ROI)
                if card is None:
                    card = find_sidebar_template(self.device.image, assets.TEMPLATE_TERMINAL_BIZ_TAB, SIDEBAR_ROI)
                if card is not None:
                    self.device.click(card)
                    click.reset()
        return False

    def _filter_admission_trait(self, trait):
        entry = assets.PRISON_ADMISSION_FILTER
        confirm = assets.PRISON_ADMISSION_FILTER_CONFIRM
        opened = self.appear_then_click(entry, offset=OFFSET, interval=1)
        if not opened:
            return False
        if not self.wait_until_settled(confirm, offset=OFFSET, timeout=4, skip_first_screenshot=False):
            return False
        for x, y in (ADMISSION_FILTER_OPTIONS[trait], (361, 386), (361, 455)):
            if not admission_filter_selected(self.device.image, x, y):
                if self.appear(confirm, offset=OFFSET):
                    self.device.click(prison_button(
                        'PRISON_ADMISSION_FILTER_OPTION', (x - 35, y - 12, x + 35, y + 12)))
                for _ in self.loop(skip_first=False, timeout=3):
                    if self.appear(confirm, offset=OFFSET) and admission_filter_selected(self.device.image, x, y):
                        break
                else:
                    return False
        return (self.appear_then_click(confirm, offset=OFFSET, interval=1)
                and self.wait_until_settled(entry, offset=OFFSET, timeout=4, skip_first_screenshot=False)
                and self.wait_until_still(ADMISSION_VIEW, timeout=3, skip_first_screenshot=False)
                and self.appear(assets.PRISON_ADMISSION, offset=OFFSET))

    def _admission_candidates(self, pending):
        x1, y1, x2, y2 = ADMISSION_VIEW
        previous = None
        for _ in range(pending + 1):
            listed = self.appear(assets.PRISON_ADMISSION_FILTER, offset=OFFSET)
            if not listed or admission_selected_count(self.device.image) != 0:
                return None
            if self.appear(assets.PRISON_ADMISSION_EMPTY, offset=OFFSET, similarity=0.92):
                return []
            cards = admission_cards(self.device.image)
            if not cards:
                return None
            eligible = [button for button, rarity in cards if rarity in ('purple', 'rainbow')]
            if eligible:
                return eligible
            view = self.device.image[y1:y2, x1:x2]
            if previous is not None and _same_release_view(view, previous):
                return []
            previous = view.copy()
            self.device.swipe((820, 551), (820, 225), duration=0.6, name='PRISON_ADMISSION_SCROLL')
            if not self.wait_until_still(ADMISSION_VIEW, timeout=3, skip_first_screenshot=False):
                return None
        return None

    def _submit_admission(self, candidates, residents):
        for count, button in enumerate(candidates, 1):
            # Re-read the same card before clicking, and verify the global selection after the click.
            eligible = any(
                    target.area == button.area and rarity in ('purple', 'rainbow')
                    for target, rarity in admission_cards(self.device.image))
            if eligible and self.appear(assets.PRISON_ADMISSION_FILTER, offset=OFFSET):
                self.device.click(button)
            else:
                return False
            x1, y1, x2, y2 = button.area
            for image in self.loop(skip_first=False, timeout=3):
                if (assets.TEMPLATE_PRISON_ADMISSION_SELECTED.match(image[y1:y2, x1:x2], similarity=0.91)
                        and admission_selected_count(image) == count):
                    break
            else:
                return False
        if not (self.appear(assets.PRISON_ADMIT, threshold=25)
                and self.appear_then_click(assets.PRISON_ADMIT, offset=OFFSET, interval=1)):
            return False
        for _ in self.loop(skip_first=False, timeout=12):
            if self.appear_then_click(assets.PRISON_ADMISSION_RESULT, offset=OFFSET, interval=2):
                continue
            if self.appear(assets.PRISON_ROSTER, offset=OFFSET):
                self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
                for image in self.loop(skip_first=False, timeout=3):
                    current = prison_fraction(RESIDENTS.ocr(image))
                    if current == (residents[0] + len(candidates), residents[1]):
                        logger.info('整顿中心已办理入住 %d 人', len(candidates))
                        return True
                return False
        logger.warning('未确认囚犯入住结果')
        return False

    def admit_local_prisoners(self, residents):
        """Fill confirmed vacancies at 云岫桥基地, in personality order."""
        if residents is None:
            return False
        if residents[0] >= residents[1]:
            logger.info('整顿中心当前满员，保留待入住囚犯')
            return False

        admitted = False
        for trait in ADMISSION_TRAITS:
            while residents[0] < residents[1]:
                self.ui_ensure(page_resonance_prison_admission, skip_first_screenshot=False)
                if not self.wait_until_settled(assets.PRISON_ADMISSION_FILTER, offset=OFFSET, timeout=4):
                    return admitted
                if admission_selected_count(self.device.image) != 0:
                    logger.warning('入住名单已有勾选，保留当前名单')
                    return admitted
                pending = prison_fraction(AVAILABLE.ocr(self.device.image))
                occupancy = prison_fraction(ADMISSION_OCCUPANCY.ocr(self.device.image))
                if not pending or not pending[0] or occupancy != residents:
                    return admitted
                if not self._filter_admission_trait(trait):
                    logger.warning('未确认入住筛选已生效，停止办理入住')
                    return admitted
                candidates = self._admission_candidates(pending[0])
                if candidates is None:
                    return admitted
                if not candidates:
                    break
                batch = candidates[:min(ADMISSION_BATCH, residents[1] - residents[0], pending[0])]
                if not self._submit_admission(batch, residents):
                    return admitted
                residents = (residents[0] + len(batch), residents[1])
                admitted = True
                self.device.click_record_clear()
            if residents[0] == residents[1]:
                break
        return admitted

    def _apply_raw_stock_delta(self, material, delta):
        stock = getattr(self, '_known_stock', None)
        if not stock or material not in stock or not delta:
            return
        stock[material] = max(0, stock[material] + delta)
        record_raw_stock(self._get_prison_state(), {material: stock[material]})
        self._prison_state_dirty = True

    def _observe_raw_room(self, category, image):
        workers_seen = getattr(self, '_raw_workers_seen', None)
        if workers_seen is None or category not in RAW_ROOMS:
            return
        storage = prison_fraction(RAW_WAREHOUSE.ocr(image))
        if storage:
            self._raw_warehouse = storage
        workers = _read_raw_workers(image)
        if workers and 0 <= workers[0] <= workers[1] <= 15:
            workers_seen[category] = workers
        active = self._active_raw_materials
        active.pop(category, None)
        if _raw_is_running(image):
            material = _read_selected_raw_material(image, RAW_ROOMS[category])
            if material:
                active[category] = material
                power = prison_number(RAW_POWER_COST.ocr(image))
                if power and workers and workers[0] and power % workers[0] == 0:
                    self._live_raw_unit_power[material] = power // workers[0]

    def _claim_current_raw_room(self, category=None, storage=None):
        """Claim ready output in an already-open raw workshop (freeing storage if needed)."""
        if self.appear(assets.PRISON_RAW, offset=OFFSET):
            image = self.device.image
            capacity = storage or prison_fraction(RAW_WAREHOUSE.ocr(image))
            if capacity:
                self._raw_warehouse = capacity
            amount_text = read_raw_amount(image)
            cat = category or self._raw_room_category(image)
            self._observe_raw_room(cat, image)
            material = _read_selected_raw_material(image, RAW_ROOMS.get(cat, ()))
            fits = raw_fits_warehouse(capacity, amount_text)
            if (not fits and capacity and re.fullmatch(r'\d+(?:\+\d+)?', amount_text)
                    and getattr(self, '_allow_move', False)):
                output = sum(map(int, amount_text.split('+')))
                if cat and self.make_raw_space(output) and self.raw_room(cat):
                    image = self.device.image
                    amount_text = read_raw_amount(image)
                    fits = raw_fits_warehouse(prison_fraction(RAW_WAREHOUSE.ocr(image)), amount_text)
            if not fits:
                logger.info('原料仓剩余空间不足或领取数量无法确认，本批留在车间')
                return False
            if self.appear_then_click(assets.PRISON_RAW_CLAIM, offset=OFFSET, interval=3):
                if self.wait_raw_claim():
                    self._record_raw_claimed(cat, amount_text)
                    self._apply_raw_stock_delta(material, _parse_raw_amount_total(amount_text))
                    return True
        return False

    def collect_ready_raw(self):
        """Collect ready raw output before opening the production recipe screen."""
        self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
        visited = set()

        def _collect_ready_hits(roi_x0):
            if hasattr(self, 'wait_until_still'):
                self.wait_until_still((roi_x0, 220, 1270, 610), timeout=1.5, skip_first_screenshot=False)
            ready = assets.TEMPLATE_PRISON_RAW_READY.match_multi(
                self.device.image[220:610, roi_x0:], similarity=0.92,
            )
            for hit in ready[:4]:
                button = hit.move((roi_x0, 220))
                x0, y0, x1, y1 = button.area
                image = self.device.image
                score, _ = assets.TEMPLATE_PRISON_RAW_READY.match_result(
                    image[max(0, y0 - 4):y1 + 4, max(0, x0 - 4):x1 + 4],
                )
                if score >= 0.92 and self.appear(assets.PRISON_CENTER, offset=OFFSET):
                    self.device.click(button)
                else:
                    continue
                opened = False
                for _ in self.loop(skip_first=False, timeout=9):
                    if self.appear(assets.PRISON_RAW, offset=OFFSET):
                        self._wait_raw_panel_ready()
                        opened = True
                        break
                    if self.appear_then_click(assets.PRISON_RAW_OPEN, offset=OFFSET, interval=2):
                        continue
                if not opened:
                    return False
                cat = self._raw_room_category(self.device.image)
                if cat:
                    visited.add(cat)
                self._claim_current_raw_room(cat)
                self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
            return True

        if (_collect_ready_hits(800) and hasattr(self.device, 'swipe')
                and self.appear(assets.PRISON_CENTER, offset=OFFSET)):
            self.device.swipe((1050, 480), (450, 480), duration=0.6, name='PRISON_PAN_RAW')
            if hasattr(self, 'wait_until_still'):
                self.wait_until_still((350, 220, 1250, 610), timeout=2.0, skip_first_screenshot=False)
            _collect_ready_hits(350)
        tracked = self._get_prison_state().get('raw_workshops') or {}
        entered_room = False
        for cat in dict.fromkeys((*tracked, *RAW_ROOMS)):
            if cat in visited or cat not in RAW_ROOMS:
                continue
            if not self.raw_room(cat):
                continue
            entered_room = True
            image = self.device.image
            self._observe_raw_room(cat, image)
            if self.appear(assets.PRISON_RAW_CLAIM, offset=OFFSET):
                claim_qty = _parse_raw_amount_total(read_raw_amount(image))
                if not _raw_is_running(image) or claim_qty >= 5:
                    self._claim_current_raw_room(cat)
        if entered_room:
            self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)

    def wait_raw_claim(self):
        claimed = False
        overflowed = False
        settled = 0
        grace = Timer(2.5).start()
        self.interval_clear((assets.TAP_BLANK_EXIT, assets.TAP_BLANK_EXIT_DARK, assets.PRISON_CRAFT_COMPLETE, assets.LOGIN_REWARD))
        for _ in self.loop(skip_first=False, timeout=10):
            if self.appear_then_click(assets.PRISON_OVERFLOW, offset=OFFSET, interval=2):
                overflowed = True
                settled = 0
                continue
            if self.handle_reward_popup():
                claimed = True
                settled = 0
                continue
            if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                claimed = True
                settled = 0
                continue
            if self.appear(assets.PRISON_RAW, offset=OFFSET):
                if overflowed:
                    settled += 1
                    if settled >= 2:
                        return False
                elif not assets.PRISON_RAW_CLAIM.match(self.device.image, offset=OFFSET):
                    settled += 1
                    if (claimed and settled >= 2) or (not claimed and settled >= 4 and grace.reached()):
                        return True
                else:
                    settled = 0
            else:
                settled = 0
        logger.warning('原料领取结果未确认')
        return False

    def warehouse_capacities(self):
        image = self.device.image
        values = STORE_CAPS.ocr([image[y:y + 23, 1145:1260] for y in (267, 603)], direct_ocr=True)
        return tuple(prison_fraction(value) for value in values)

    def warehouses_connected(self):
        return (self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET)
                and self.appear(assets.PRISON_STORE_CONNECT, offset=OFFSET))

    def make_raw_space(self, output):
        """Transfer only known, unreserved goods into the other prison warehouse."""
        self.ui_ensure(page_resonance_prison_warehouse, skip_first_screenshot=False)
        if not self.warehouses_connected():
            if self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                self.device.click(prison_button('PRISON_STORE_TOGGLE_LINK', (873, 374, 966, 399)))
                self.wait_until_appear(assets.PRISON_STORE_CONNECT, offset=OFFSET, timeout=5,
                                       skip_first_screenshot=False)
        if not self.warehouses_connected():
            return False
        raw, finished = self.warehouse_capacities()
        if not raw or not finished or output > (raw[1] - raw[0]) + (finished[1] - finished[0]):
            return False
        if output <= raw[1] - raw[0]:
            return True
        def _raw_fixed_selected(image):
            return float(image[246:256, 1142:1152].mean()) > float(image[246:256, 1223:1233].mean()) + 20

        changed_mode = not _raw_fixed_selected(self.device.image)
        if changed_mode:
            fixed_timer = Timer(1.2)
            for _ in self.loop(skip_first=False, timeout=4):
                if _raw_fixed_selected(self.device.image):
                    break
                if fixed_timer.reached() and self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                    self.device.click(prison_button('PRISON_STORE_RAW_FIXED_CLICK', (1095, 240, 1155, 262)))
                    fixed_timer.reset()
        known = set(RECIPE_INPUTS)
        known.update(material for materials in RECIPE_INPUTS.values() for material in materials)
        try:
            if not _raw_fixed_selected(self.device.image):
                return False
            for _ in range(10):
                moved_any = False
                for y in (97, 193):
                    for x in (585, 680, 776, 871, 967):
                        if not getattr(self, '_allow_move', True):
                            return False
                        if self.try_warehouse_stack(x, y, output, raw, finished, known):
                            raw, finished = self.warehouse_capacities()
                            if not raw or not finished:
                                return False
                            if raw[1] - raw[0] >= output:
                                return True
                            moved_any = True
                            break
                    if moved_any:
                        break
                if not moved_any:
                    break
        finally:
            if changed_mode and self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                self.device.click(prison_button('PRISON_STORE_RAW_MAX_MODE', (1218, 241, 1237, 261)))
        return False

    def try_warehouse_stack(self, x, y, output, raw, finished, known):
        image = self.device.image
        if image[y + 65:y + 81, x + 63:x + 82].std() < 16:
            return False
        if self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
            self.device.click(prison_button('PRISON_STORE_ITEM', (x + 21, y + 19, x + 66, y + 62)))
            self.wait_until_appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET, timeout=4, skip_first_screenshot=False)
        if self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
            name = STORE_NAME.ocr(self.device.image).replace(' ', '')
            qty = prison_fraction(STORE_AMOUNT.ocr(self.device.image))
            reserved = max(self._reserved.get(name, 0), self._material_needs.get(name, 0))
            amount = move_for_claim(raw, output, finished, qty[1], reserved) if qty and name in known else 0
            if amount and amount == qty[1]:
                max_timer = Timer(0.8)
                for _ in self.loop(skip_first=False, timeout=2.5):
                    qty = prison_fraction(STORE_AMOUNT.ocr(self.device.image))
                    if qty and qty[0] == amount:
                        break
                    if max_timer.reached() and self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
                        self.device.click(prison_button('PRISON_STORE_MAX', (874, 386, 922, 418)))
                        max_timer.reset()
            elif amount and amount != qty[0]:
                slider_x = 507 + round(267 * (amount - 1) / max(1, qty[1] - 1))
                if self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
                    self.device.click(prison_button('PRISON_STORE_SLIDER', (slider_x - 2, 399, slider_x + 2, 420)))
                    self.wait_until_still((550, 371, 730, 401), timeout=1, skip_first_screenshot=False)
                    qty = prison_fraction(STORE_AMOUNT.ocr(self.device.image))
                for _ in range(10):
                    if not qty or qty[0] == amount:
                        break
                    step_btn = (prison_button('PRISON_STORE_PLUS', (812, 386, 852, 418))
                                if qty[0] < amount else assets.PRISON_STORE_AMOUNT)
                    if self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
                        self.device.click(step_btn)
                        self.wait_until_still((550, 371, 730, 401), timeout=0.8, skip_first_screenshot=False)
                        qty = prison_fraction(STORE_AMOUNT.ocr(self.device.image))
                    else:
                        break
            if amount and qty and qty[0] == amount:
                self.interval_clear(assets.PRISON_STORE_CONFIRM)
                if self.appear_then_click(assets.PRISON_STORE_CONFIRM, offset=OFFSET, interval=1):
                    if self.wait_until_appear(assets.PRISON_WAREHOUSE, offset=OFFSET, timeout=6,
                                              skip_first_screenshot=False):
                        after = self.warehouse_capacities()
                        if after[0] and after[1] and raw[0] - after[0][0] == after[1][0] - finished[0] == amount:
                            self._apply_raw_stock_delta(name, -amount)
                            logger.info('双仓调拨 %s %d 件，给待领原料腾出空间', name, amount)
                            return True
                        logger.warning('未确认双仓调拨结果，停止本轮腾仓')
                        self._allow_move = False
                return False
            self.interval_clear(assets.PRISON_STORE_CANCEL)
            for _ in self.loop(skip_first=False, timeout=5):
                if self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                    break
                if self.appear_then_click(assets.PRISON_STORE_CANCEL, offset=OFFSET, interval=1):
                    continue
        return False

    def _wait_raw_panel_ready(self, timeout=2.5):
        """Wait for the left raw-workshop bottom action bar to finish fading in after PRISON_RAW appears."""
        image = self.device.image
        if _raw_is_running(image) or _raw_action_startable(RAW_START.ocr(image)):
            return True
        if not hasattr(self, 'loop'):
            return False
        for _ in self.loop(skip_first=False, timeout=timeout):
            image = self.device.image
            if _raw_is_running(image) or _raw_action_startable(RAW_START.ocr(image)):
                return True
        return False

    def raw_room(self, category):
        self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
        template = getattr(assets, 'TEMPLATE_PRISON_RAW_' + category.upper())
        hit, button = template.match_result(self.device.image[175:597])
        abs_btn = button.move((0, 175))
        if ((hit < 0.91 or abs_btn.area[2] >= 1240) and hasattr(self.device, 'swipe')
                and self.appear(assets.PRISON_CENTER, offset=OFFSET)):
            self.device.swipe((1050, 480), (450, 480), duration=0.6, name='PRISON_PAN_RAW')
            self.wait_until_still((500, 175, 1150, 597), timeout=2.0, skip_first_screenshot=False)
            hit, button = template.match_result(self.device.image[175:597])
            abs_btn = button.move((0, 175))
        if hit >= 0.91 and self.appear(assets.PRISON_CENTER, offset=OFFSET):
            self.device.click(abs_btn)
            room_timer = Timer(2.5).start()
            for _ in self.loop(skip_first=False, timeout=9):
                if self.appear(assets.PRISON_RAW, offset=OFFSET):
                    self._wait_raw_panel_ready()
                    return True
                if self.appear_then_click(assets.PRISON_RAW_OPEN, offset=OFFSET, interval=2):
                    room_timer.reset()
                    continue
                if room_timer.reached() and self.appear(assets.PRISON_CENTER, offset=OFFSET):
                    retry_hit, retry_btn = template.match_result(self.device.image[175:597])
                    if retry_hit >= 0.91:
                        self.device.click(retry_btn.move((0, 175)))
                    room_timer.reset()
        return False

    def select_raw_recipe(self, material):
        if self.appear(assets.PRISON_RAW, offset=OFFSET):
            image = self.device.image
            slots = [576 + 152 * i for i in range(4)]
            labels = PRISON_FIELD.ocr([image[236:262, x:x + 142] for x in slots], direct_ocr=True)
            for idx, (x, label) in enumerate(zip(slots, labels)):
                if '解锁' not in label and _match_raw_material_label(label, (material,)) == material:
                    if _raw_slot_selected(image, idx):
                        return True
                    card_btn = prison_button('PRISON_RAW_RECIPE', (x + 42, 164, x + 107, 218))
                    self.device.click(card_btn)
                    retry_timer = Timer(1.2).start()
                    if hasattr(self, 'loop'):
                        for _ in self.loop(skip_first=False, timeout=2.5):
                            if _raw_slot_selected(self.device.image, idx):
                                if hasattr(self, 'wait_until_still'):
                                    self.wait_until_still((330, 468, 480, 606), timeout=1.5, skip_first_screenshot=True)
                                return True
                            if retry_timer.reached() and self.appear(assets.PRISON_RAW, offset=OFFSET):
                                self.device.click(card_btn)
                                retry_timer.reset()
                    if hasattr(self, 'wait_until_still'):
                        self.wait_until_still((221, 234, 329, 356), timeout=3, skip_first_screenshot=False)
                    return (_raw_slot_selected(self.device.image, idx)
                            or _read_selected_raw_material(self.device.image, (material,)) == material)
        return False

    def _raw_backup_tab_selected(self, image):
        return float(image[278:316, 885:1225].mean()) > float(image[278:316, 540:880].mean()) + 20

    def _fill_raw_tab(self, limit, is_backup=False, exclude_fingerprints=None):
        if getattr(self, '_picker_exhausted_raw', False):
            return []
        target_tab = assets.PRISON_RAW_RESERVE_TAB if is_backup else assets.PRISON_RAW_TEAM_TAB
        if self._raw_backup_tab_selected(self.device.image) != is_backup:
            if hasattr(self, 'interval_timer'):
                self.interval_clear(target_tab)
            tab_retry = Timer(1.0)
            for _ in self.loop(skip_first=False, timeout=4):
                if self._raw_backup_tab_selected(self.device.image) == is_backup:
                    break
                if self.appear_then_click(target_tab, offset=OFFSET, interval=1):
                    tab_retry.reset()
                elif tab_retry.reached() and self.appear(assets.PRISON_RAW, offset=OFFSET):
                    # 原料页的「工作名单/候补名单」在反色选中态下模板分数会掉出 0.85，
                    # 处于 PRISON_RAW 页时直接按按钮固定区域兜底点击并靠高亮均值核对切换。
                    self.device.click(target_tab)
                    tab_retry.reset()
            if self._raw_backup_tab_selected(self.device.image) != is_backup:
                return []
        picked_fps = []
        if self.appear_then_click(assets.PRISON_RAW_SELECT_TEAM, offset=OFFSET, interval=2):
            if (self.wait_until_appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET, timeout=7,
                                       skip_first_screenshot=False)
                    or self.appear(assets.PRISON_TEAM_SELECT, offset=OFFSET)):
                fill_kwargs = {'raw': True, 'capacity': limit}
                if exclude_fingerprints:
                    fill_kwargs['exclude_fingerprints'] = exclude_fingerprints
                filled = self.fill_team_picker(limit, **fill_kwargs)
                picked_fps = list(getattr(self, '_last_raw_picked_fingerprints', ()) or ())
                if filled:
                    self.wait_until_appear(assets.PRISON_RAW, offset=OFFSET, timeout=6,
                                           skip_first_screenshot=False)
                else:
                    if hasattr(self, 'interval_timer'):
                        self.interval_clear(assets.OP_BACK)
                        self.interval_clear(assets.PRISON_TEAM_CONFIRM)
                    for _ in self.loop(skip_first=False, timeout=6):
                        if self.appear(assets.PRISON_RAW, offset=OFFSET):
                            break
                        if self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1.5):
                            continue
                        if self.appear_then_click(assets.PRISON_TEAM_CONFIRM, offset=OFFSET, interval=1.5):
                            continue
        if is_backup and self.appear(assets.PRISON_RAW, offset=OFFSET) and self._raw_backup_tab_selected(self.device.image):
            if hasattr(self, 'interval_timer'):
                self.interval_clear(assets.PRISON_RAW_TEAM_TAB)
            tab_retry = Timer(1.0)
            for _ in self.loop(skip_first=False, timeout=3):
                if not self._raw_backup_tab_selected(self.device.image):
                    break
                if self.appear_then_click(assets.PRISON_RAW_TEAM_TAB, offset=OFFSET, interval=1):
                    tab_retry.reset()
                elif tab_retry.reached() and self.appear(assets.PRISON_RAW, offset=OFFSET):
                    # 候补名单激活时「工作名单」Tab 变为暗底白字，与亮底黑字模板反色，
                    # 模板不匹配时直接点击工作名单按钮区域并由亮度差确认切回。
                    self.device.click(assets.PRISON_RAW_TEAM_TAB)
                    tab_retry.reset()
        return picked_fps

    def stop_raw_workshop(self, category, material, reason=''):
        """Stop a running raw workshop via the red 终止 button and handle any confirmation."""
        if self.appear(assets.PRISON_RAW, offset=OFFSET) and _raw_is_running(self.device.image):
            self.device.click(prison_button('PRISON_RAW_STOP', (75, 656, 235, 690)))
            for _ in self.loop(skip_first=False, timeout=8):
                if self.appear_then_click(assets.PRISON_WEEKLY_ACCEPT_CONFIRM, offset=OFFSET, interval=1.5):
                    continue
                if self.handle_reward_popup():
                    continue
                if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                    continue
                if self.appear(assets.PRISON_RAW, offset=OFFSET):
                    cur_img = self.device.image
                    if _raw_is_running(cur_img):
                        continue
                    if _raw_action_startable(RAW_START.ocr(cur_img)):
                        self._mark_raw_idle(category)
                        logger.info('已终止 %s 原料车间生产 %s（%s）', category, material, reason or '达到控制条件')
                        return True
            logger.warning('终止 %s 原料车间 %s 结果未确认', category, material)
        return False

    def maintain_raw_workshops(self, staff=True):
        """Start needed raw lines, claim ready leftovers, update ETA, and stop excess lines."""
        self._claimed_raw_during_maintain = False
        stock = getattr(self, '_known_stock', None)
        if stock is None:
            stock = {}
        raw_needs = resolve_raw_needs(
            self._material_needs,
            ratios=getattr(self, '_recipe_ratios', None),
            known_stock=stock,
        )
        tracked_raw = dict(self._get_prison_state().get('raw_workshops') or {})
        owned_recipes = (
            get_owned_recipes(self._get_prison_state())
            if getattr(self, '_prison_state', None) is not None else set()
        )
        power_blocked = bool(getattr(self, '_power_blocked', False))
        prestock_enabled = bool(owned_recipes) and not power_blocked
        if not raw_needs and not tracked_raw and not prestock_enabled:
            return False
        started = False
        backup_staff = (bool(getattr(self.config, 'ResonancePrison_RawBackupStaff', True))
                        if hasattr(self, 'config') else False)
        def room_power_need(category):
            material = choose_needed_raw_material(category, raw_needs, stock, getattr(self, '_raw_warehouse', None))
            return RAW_RECIPE_DATA[material].power if material else 0

        for category in sorted(RAW_ROOMS, key=room_power_need, reverse=True):
            outputs = RAW_ROOMS[category]
            planned = raw_pending_output(self._get_prison_state(), exclude=category)
            planned += getattr(self, '_planned_procure_raw', 0)
            room_needs = raw_needs
            desired_mat = choose_needed_raw_material(category, raw_needs, stock, getattr(self, '_raw_warehouse', None))
            is_prestock = False
            if desired_mat is None and prestock_enabled:
                pre_mat, pre_target = choose_idle_raw_material(
                    category,
                    owned_recipes=owned_recipes,
                    known_stock=stock,
                    storage=getattr(self, '_raw_warehouse', None),
                    planned_raw=planned,
                    power_blocked=power_blocked,
                    ratios=getattr(self, '_recipe_ratios', None),
                )
                if pre_mat and pre_target > 0:
                    desired_mat = pre_mat
                    room_needs = dict(raw_needs)
                    room_needs[pre_mat] = pre_target
                    is_prestock = True
            if desired_mat is None and category not in tracked_raw:
                continue
            if not self.raw_room(category):
                continue
            image = self.device.image
            storage = prison_fraction(RAW_WAREHOUSE.ocr(image))
            if storage:
                self._raw_warehouse = storage
                if is_prestock:
                    pre_mat, pre_target = choose_idle_raw_material(
                        category,
                        owned_recipes=owned_recipes,
                        known_stock=stock,
                        storage=storage,
                        planned_raw=planned,
                        power_blocked=power_blocked,
                        ratios=getattr(self, '_recipe_ratios', None),
                    )
                    if pre_mat and pre_target > 0:
                        desired_mat = pre_mat
                        room_needs = dict(raw_needs)
                        room_needs[pre_mat] = pre_target
                    else:
                        desired_mat = None
                        room_needs = raw_needs
                        is_prestock = False
            workers = _read_raw_workers(image)
            if not is_prestock:
                desired_mat = choose_needed_raw_material(category, raw_needs, stock, storage)
            if _raw_is_running(image):
                existing = tracked_raw.get(category) or {}
                running_mat = (
                    _read_selected_raw_material(image, outputs)
                    or existing.get('material')
                    or desired_mat
                    or outputs[0]
                )
                speed = raw_workshop_speed(running_mat, workers[0] if workers else None) or _read_raw_speed(image)
                hourly = raw_hourly_rate(speed)
                claim_qty = _parse_raw_amount_total(read_raw_amount(image))
                yield_qty = _read_raw_yield(image) or 0
                prior_claimed = int(existing.get('claimed') or 0) if existing.get('material') == running_mat else 0
                unclaimed = max(claim_qty, yield_qty)
                total_produced = max(prior_claimed + claim_qty, yield_qty)
                target = compute_raw_target_quantity(
                    running_mat, room_needs, storage,
                    planned_raw=planned, hourly_rate=hourly, stock=stock.get(running_mat, 0),
                    prestock=is_prestock,
                )
                stop, reason = should_stop_raw_workshop(
                    running_mat, unclaimed, target, storage=storage,
                    planned_raw=planned, hourly_rate=hourly,
                    desired_material=desired_mat,
                    desired_need=room_needs.get(desired_mat, 0) if desired_mat else 0,
                    current_need=room_needs.get(running_mat, 0),
                    power_blocked=power_blocked,
                )
                if stock.get(running_mat, 0) >= raw_stock_limit(storage):
                    stop, reason = True, '单品库存已达上限'
                if stop:
                    if (self.appear(assets.PRISON_RAW_CLAIM, offset=OFFSET) and unclaimed > 0
                            and raw_fits_warehouse(storage, str(unclaimed))):
                        if self.appear_then_click(assets.PRISON_RAW_CLAIM, offset=OFFSET, interval=3):
                            if self.wait_raw_claim():
                                self._claimed_raw_during_maintain = True
                                self._apply_raw_stock_delta(running_mat, claim_qty)
                                image = self.device.image
                                storage = prison_fraction(RAW_WAREHOUSE.ocr(image)) or storage
                                self._raw_warehouse = storage
                    if not self.stop_raw_workshop(category, running_mat, reason):
                        continue
                    if not desired_mat or desired_mat == running_mat:
                        continue
                    image = self.device.image
                    storage = prison_fraction(RAW_WAREHOUSE.ocr(image)) or storage
                    if storage:
                        self._raw_warehouse = storage
                else:
                    if (self.appear(assets.PRISON_RAW_CLAIM, offset=OFFSET)
                            and claim_qty >= max(5, int(hourly))
                            and raw_fits_warehouse(storage, str(unclaimed))):
                        if self.appear_then_click(assets.PRISON_RAW_CLAIM, offset=OFFSET, interval=3):
                            if self.wait_raw_claim():
                                self._claimed_raw_during_maintain = True
                                self._apply_raw_stock_delta(running_mat, claim_qty)
                                unclaimed = 0
                                target = max(0, target - claim_qty)
                                prior_claimed += claim_qty
                                storage = prison_fraction(RAW_WAREHOUSE.ocr(self.device.image)) or storage
                                self._raw_warehouse = storage
                                total_produced = max(prior_claimed, yield_qty)
                    eta_min = estimate_raw_eta_minutes(
                        target, unclaimed, hourly, storage=storage,
                        planned_raw=planned,
                    )
                    self._mark_raw_started(
                        category, running_mat, total_produced, duration_minutes=eta_min,
                        speed=speed, target=prior_claimed + target, produced=total_produced,
                        claimed=prior_claimed, preserve_started=True,
                    )
                    continue

            can_collect = self.appear(assets.PRISON_RAW_CLAIM, offset=OFFSET)
            if can_collect:
                claimed_mat = _read_selected_raw_material(image, outputs)
                claimed_qty = _parse_raw_amount_total(read_raw_amount(image))
                if self._claim_current_raw_room(category, storage=storage):
                    self._claimed_raw_during_maintain = True
                    started = True
                    if claimed_mat and claimed_qty > 0:
                        if claimed_mat in raw_needs:
                            raw_needs[claimed_mat] = max(0, int(raw_needs[claimed_mat]) - claimed_qty)
                        if claimed_mat in self._material_needs:
                            self._material_needs[claimed_mat] = max(
                                0, int(self._material_needs[claimed_mat]) - claimed_qty,
                            )
                        desired_mat = choose_needed_raw_material(category, room_needs, stock, storage)
                    image = self.device.image
                    storage = prison_fraction(RAW_WAREHOUSE.ocr(image)) or storage
                    if storage:
                        self._raw_warehouse = storage
                    can_collect = self.appear(assets.PRISON_RAW_CLAIM, offset=OFFSET)
            known_max = workers[1] if workers else None
            workers = _read_raw_workers(image, known_max=known_max) or workers
            if can_collect or workers is None:
                continue
            action_text = RAW_START.ocr(image)
            if not _raw_action_startable(action_text):
                logger.warning('原料车间 %s 底部状态未就绪（action=%r），本轮跳过', category, action_text)
                continue
            self._mark_raw_idle(category)
            if not desired_mat:
                continue
            target = compute_raw_target_quantity(
                desired_mat, room_needs, storage,
                planned_raw=planned, stock=stock.get(desired_mat, 0), prestock=is_prestock,
            )
            if storage and target <= 0:
                logger.info('原料仓空间接近上限，暂不启动 %s 原料车间', desired_mat)
                continue
            eligible = set(outputs)
            selected = False
            while desired_mat and desired_mat in eligible:
                if self.select_raw_recipe(desired_mat):
                    selected = True
                    break
                eligible.discard(desired_mat)
                desired_mat = choose_needed_raw_material(category, room_needs, stock, storage, eligible=eligible)
            if selected:
                self._raw_workers_max = workers[1]
                picked_main_fps = []
                if staff and workers[0] < workers[1]:
                    picked_main_fps = self._fill_raw_tab(workers[1], is_backup=False) or []
                if staff and backup_staff:
                    backup = prison_fraction(RAW_BACKUP_WORKERS.ocr(self.device.image))
                    if backup and backup[0] < backup[1]:
                        # 把刚选进工作名单的囚犯指纹传入候补选人以防立刻反挖；
                        # 候补填完后再核对工作名单人数，若仍缺位再补满一次工作名单。
                        self._fill_raw_tab(
                            backup[1], is_backup=True,
                            exclude_fingerprints=set(picked_main_fps) if picked_main_fps else None,
                        )
                        after_workers = _read_raw_workers(self.device.image, known_max=workers[1])
                        if after_workers and after_workers[0] < workers[1]:
                            self._fill_raw_tab(workers[1], is_backup=False)
                if self.start_raw_batch(desired_mat):
                    last_speed = getattr(self, '_last_raw_speed', None) or _read_raw_speed(self.device.image)
                    last_hourly = raw_hourly_rate(last_speed)
                    storage_after = prison_fraction(RAW_WAREHOUSE.ocr(self.device.image)) or storage
                    final_target = compute_raw_target_quantity(
                        desired_mat, room_needs, storage_after,
                        planned_raw=planned, hourly_rate=last_hourly, stock=stock.get(desired_mat, 0),
                        prestock=is_prestock,
                    )
                    eta_min = estimate_raw_eta_minutes(
                        final_target, 0, last_hourly, storage=storage_after,
                        planned_raw=planned,
                    )
                    output_val = final_target if final_target > 0 else getattr(self, '_last_raw_amount', 0)
                    self._mark_raw_started(
                        category, desired_mat, output_val, duration_minutes=eta_min,
                        speed=last_speed, target=final_target, produced=0, claimed=0,
                    )
                    active = getattr(self, '_active_raw_materials', None)
                    if active is not None:
                        active[category] = desired_mat
                    started = True
        return started

    def _cancel_raw_deposit(self):
        self.interval_clear(assets.PRISON_WEEKLY_CANCEL)
        for _ in self.loop(skip_first=False, timeout=4):
            if self.appear(assets.PRISON_RAW, offset=OFFSET):
                break
            if self.appear_then_click(assets.PRISON_WEEKLY_CANCEL, offset=(20, 20), interval=1):
                continue
        return False

    def deposit_raw_coins(self, deficit, mode='needed', before_balance=0):
        """Top up raw workshop pre-deposit coins when balance is below cycle cost."""
        if deficit <= 0 or mode not in ('needed', 'max') or getattr(self, '_has_committed_freight', False):
            return False
        if self.appear(assets.PRISON_RAW, offset=OFFSET):
            self.interval_clear(assets.PRISON_RAW_DEPOSIT)
        else:
            return False
        opened = False
        for _ in self.loop(skip_first=False, timeout=5):
            if self.appear(assets.PRISON_WEEKLY_CONFIRM, offset=(20, 20)):
                opened = True
                break
            if self.appear_then_click(assets.PRISON_RAW_DEPOSIT, offset=OFFSET, interval=1.5):
                continue
        if not opened:
            return False

        image = self.device.image
        title = RAW_DEPOSIT_TITLE.ocr(image).replace(' ', '')
        qty = prison_fraction(RAW_DEPOSIT_AMOUNT.ocr(image))
        if not any(ch in title for ch in ('盟', '币')) or not qty or qty[1] < deficit:
            return self._cancel_raw_deposit()

        if mode == 'max' or deficit >= qty[1]:
            max_timer = Timer(0.8)
            for _ in self.loop(skip_first=False, timeout=2.5):
                qty = prison_fraction(RAW_DEPOSIT_AMOUNT.ocr(self.device.image))
                if qty and qty[0] == qty[1]:
                    break
                if max_timer.reached() and self.appear(assets.PRISON_WEEKLY_CONFIRM, offset=(20, 20)):
                    self.device.click(prison_button('PRISON_RAW_DEPOSIT_MAX', (863, 355, 923, 405)))
                    max_timer.reset()
            if not qty or qty[0] < deficit:
                return self._cancel_raw_deposit()
        else:
            slider_x = raw_deposit_slider_x(deficit, qty[1])
            for attempt in range(4):
                x = min(772, slider_x + 8 * attempt)
                if self.appear(assets.PRISON_WEEKLY_CONFIRM, offset=(20, 20)):
                    self.device.click(prison_button('PRISON_RAW_DEPOSIT_SLIDER', (x - 2, 378, x + 2, 400)))
                    self.wait_until_still((550, 348, 730, 382), timeout=1, skip_first_screenshot=False)
                    qty = prison_fraction(RAW_DEPOSIT_AMOUNT.ocr(self.device.image))
                    if qty and qty[0] >= deficit:
                        break
            if not qty or qty[0] < deficit:
                return self._cancel_raw_deposit()

        self.interval_clear(assets.PRISON_WEEKLY_CONFIRM)
        confirmed = False
        for _ in self.loop(skip_first=False, timeout=6):
            if self.appear(assets.PRISON_RAW, offset=OFFSET):
                confirmed = True
                break
            if self.appear_then_click(assets.PRISON_WEEKLY_CONFIRM, offset=(20, 20), interval=1.5):
                continue
        if not confirmed:
            if self.appear(assets.PRISON_WEEKLY_CANCEL, offset=(20, 20)):
                return self._cancel_raw_deposit()
            return False

        after = prison_number(RAW_DEPOSIT.ocr(self.device.image))
        if after is not None and after > before_balance:
            logger.info('原料车间自动预存铁盟币 %d（余额 %d -> %d）', qty[0], before_balance, after)
            return True
        return False

    def start_raw_batch(self, material, known_max=None):
        image = self.device.image
        if known_max is None:
            known_max = getattr(self, '_raw_workers_max', None)
        workers = _read_raw_workers(image, known_max=known_max)
        storage = prison_fraction(RAW_WAREHOUSE.ocr(image))
        if storage:
            self._raw_warehouse = storage
        power = _read_power(image)
        power_cost = prison_number(RAW_POWER_COST.ocr(image))
        balance = prison_number(RAW_DEPOSIT.ocr(image))
        cost = prison_number(RAW_CYCLE_COST.ocr(image))
        amount = _read_raw_yield(image)
        recipe = RAW_RECIPE_DATA.get(material)
        if workers and recipe and cost and recipe.cost > 0 and cost % recipe.cost == 0:
            inferred = cost // recipe.cost
            if workers[0] < inferred <= workers[1] and str(inferred).endswith(str(workers[0])):
                workers = (inferred, workers[1])
        speed = raw_workshop_speed(material, workers[0] if workers else None) or _read_raw_speed(image)
        self._last_raw_speed = speed
        free = storage[1] - storage[0] - getattr(self, '_planned_procure_raw', 0) if storage else 0
        if not (workers and workers[0] > 0 and storage and power and balance is not None and cost and cost > 0
                and free > 0):
            return False
        if power_cost is None and recipe:
            power_cost = recipe.power * workers[0]
        if power_cost is None or power[0] + power_cost > power[1]:
            logger.info('原料车间 %s 电力不足或无法确认，需要 %s，剩余 %s', material, power_cost, power[1] - power[0])
            return False
        actual_power = getattr(self, '_live_raw_unit_power', None)
        if actual_power is not None and power_cost % workers[0] == 0:
            actual_power[material] = power_cost // workers[0]
        if balance < cost:
            deposit_mode = (getattr(self.config, 'ResonancePrison_RawDeposit', 'none')
                            if hasattr(self, 'config') else 'none')
            if deposit_mode in ('needed', 'max') and self.deposit_raw_coins(
                    cost - balance, mode=deposit_mode, before_balance=balance):
                image = self.device.image
                balance = prison_number(RAW_DEPOSIT.ocr(image))
                amount = _read_raw_yield(image)
                speed = speed or _read_raw_speed(image)
                self._last_raw_speed = speed
        if not (balance is not None and 0 < cost <= balance and amount and amount > 0):
            return False
        if self.appear(assets.PRISON_RAW, offset=OFFSET) and _raw_action_startable(RAW_START.ocr(image)):
            self.device.click(prison_button('PRISON_RAW_START', (200, 655, 349, 692)))
            non_startable = 0
            confirmed = False
            for _ in self.loop(skip_first=False, timeout=8):
                if self.appear(assets.PRISON_RAW, offset=OFFSET):
                    cur_img = self.device.image
                    action = RAW_START.ocr(cur_img)
                    if (_raw_is_running(cur_img)
                            or any(word in action for word in ('终止', '停止', '生产中', '加速', '取消'))):
                        confirmed = True
                    elif not _raw_action_startable(action):
                        if (getattr(cur_img, 'shape', (0, 0))[0] >= 694
                                and getattr(cur_img, 'shape', (0, 0))[1] >= 482):
                            split_labels = PRISON_FIELD.ocr(
                                [cur_img[652:694, 52:255], cur_img[652:694, 270:482]],
                                direct_ocr=True,
                            )
                            if any(
                                word in label
                                for label in split_labels
                                for word in ('终止', '停止', '生产中', '加速', '取消')
                            ):
                                confirmed = True
                        if not confirmed:
                            non_startable += 1
                            confirmed = non_startable >= 3
                    else:
                        non_startable = 0
                    if confirmed:
                        hourly = raw_hourly_rate(speed)
                        planned_inc = min(amount, max(1, int(math.ceil(hourly * 2)))) if hourly > 0 else amount
                        if speed:
                            logger.info('原料车间已开始生产 %s，速度 %d/%d小时（预存产出上限 %d）',
                                        material, speed[0], speed[1], amount)
                        else:
                            logger.info('原料车间已开始生产 %s，预计 %d 件', material, amount)
                        self._planned_raw = getattr(self, '_planned_raw', 0) + planned_inc
                        self._last_raw_amount = amount
                        return True
        return False

    def procurement_cards(self, template):
        image = self.device.image
        hits = template.match_multi(image[644:693, 590:1263], similarity=0.90, threshold=60)
        for hit in sorted(hits, key=lambda item: item.area[0]):
            button = hit.move((590, 644))
            x = (button.button[0] + button.button[2]) // 2
            if x < 740 or x > 1125:
                continue
            yield x, button

    def _procurement_name(self, x):
        title = PROCURE_TITLE.ocr([self.device.image[102:136, x - 120:x + 120]], direct_ocr=True)[0]
        return re.sub(r'[^\u4e00-\u9fff]', '', title).replace('订单', '')

    def procure_materials(self, reserved, spend=True):
        self._claimed_procurement = False
        state = self._get_prison_state()
        pending = set(state.get('procurement_pending', ()))

        def save_pending():
            if sorted(pending) != state.get('procurement_pending', []):
                state['procurement_pending'] = sorted(pending)
                self._prison_state_dirty = True
                self._save_prison_state()

        self.ui_ensure(page_resonance_prison_procure, skip_first_screenshot=False)
        for _ in self.loop(skip_first=False, timeout=2.5):
            if prison_fraction(PROCURE_CAPACITY.ocr(self.device.image)) is not None:
                break
        started = False
        raw_needs = resolve_raw_needs(
            self._material_needs,
            ratios=getattr(self, '_recipe_ratios', None),
            known_stock=getattr(self, '_known_stock', None),
        )
        page_footer = (590, 642, 1263, 694)
        page_titles = (600, 105, 1246, 136)
        for page in range(5):
            for _ in range(3):
                image = self.device.image
                storage = prison_fraction(PROCURE_CAPACITY.ocr(image))
                if storage is None:
                    return started
                self._raw_warehouse = storage
                claimed = False
                for x, button in self.procurement_cards(assets.TEMPLATE_PRISON_PROCURE_READY):
                    amount = prison_number(PROCURE_AMOUNT.ocr([image[454:496, x - 135:x - 35]], direct_ocr=True)[0])
                    if amount and amount <= storage[1] - storage[0] and self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                        name = self._procurement_name(x) if pending else ''
                        self.device.click(button)
                        if self.verify_procurement_claim(storage, amount):
                            self._claimed_procurement = True
                            self._apply_raw_stock_delta(name, amount)
                            pending.discard(name)
                            save_pending()
                        claimed = True
                        break
                if not claimed:
                    break
            image = self.device.image
            storage = prison_fraction(PROCURE_CAPACITY.ocr(image))
            if storage is None:
                break
            buy_cards = (list(self.procurement_cards(assets.TEMPLATE_PRISON_PROCURE_BUY))
                         if spend or pending else [])
            if pending:
                pending.difference_update(self._procurement_name(x) for x, _ in buy_cards)
                save_pending()
            if spend:
                stock = getattr(self, '_known_stock', {})
                if len(buy_cards) > 1 and (raw_needs or self._material_needs or stock):
                    def _card_priority(card):
                        mat = self._procurement_name(card[0])
                        deficit = raw_needs.get(mat, 0) + self._material_needs.get(mat, 0)
                        surplus = sum(max(0, stock.get(item, 0) - raw_stock_limit(storage))
                                      for item in PROCURE_INPUTS.get(mat, ()))
                        return (surplus > 0, deficit, surplus)
                    buy_cards.sort(key=_card_priority, reverse=True)
                for x, button in buy_cards:
                    if (self.procurement_fits(x, storage, reserved, raw_needs)
                            and self.appear(assets.PRISON_PROCURE, offset=OFFSET)):
                        pending.add(self._procure_plan[0])
                        save_pending()
                        self.device.click(button)
                        if self.verify_procurement_start(x):
                            started = True
                            for material, owned, required in getattr(self, '_procure_inputs', ()):
                                if material in RAW_MATERIALS:
                                    stock[material] = owned
                                    self._apply_raw_stock_delta(material, -required)
            if not spend and storage[1] - storage[0] <= 0:
                break
            if page < 4 and self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                prev_footer = self.image_crop(page_footer)
                prev_titles = self.image_crop(page_titles)
                # Keep a complete card in view across swipes on the non-clickable amount strip.
                self.device.swipe((1170, 475), (870, 475), duration=0.45, name='PRISON_PROCURE_SCROLL')
                settled = self.wait_until_still(page_footer, timeout=3, threshold=2, skip_first_screenshot=False)
                if self.handle_item_detail_modal():
                    for _ in self.loop(skip_first=False, timeout=2):
                        if self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                            break
                if settled and self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                    if (cv2.absdiff(self.image_crop(page_footer, copy=False), prev_footer).mean() >= 2.0
                            or cv2.absdiff(self.image_crop(page_titles, copy=False), prev_titles).mean() >= 2.0):
                        continue
            break
        return started

    def procurement_fits(self, x, storage, reserved, raw_needs=None):
        image = self.device.image
        amount_text = PROCURE_AMOUNT.ocr([image[454:496, x - 135:x - 35]], direct_ocr=True)[0]
        name = self._procurement_name(x)
        amount = prison_number(amount_text)
        inputs = PROCURE_INPUTS.get(name)
        needs = raw_needs if raw_needs is not None else self._material_needs
        is_needed = bool(needs.get(name) or self._material_needs.get(name))
        is_value = name in PROCURE_VALUE_ITEMS
        if not inputs or not (is_needed or is_value) or not amount:
            return False
        free_raw = storage[1] - storage[0] - max(
            getattr(self, '_planned_raw', 0),
            raw_pending_output(self._get_prison_state()) + getattr(self, '_planned_procure_raw', 0),
        )
        if name in RAW_MATERIALS:
            stock = getattr(self, '_known_stock', {})
            cur_stock = stock.get(name, 0)
            limit = raw_stock_limit(storage)
            # 120 份整单（如羊毛订单）当库存已有哪怕 1 份时，cur_stock + 120 > 120 会死锁；
            # 若为当前刚需材料且现有库存偏低（< limit / 2），允许小幅超出单品上限放行一单。
            if cur_stock + amount > limit:
                if not (is_needed and cur_stock < max(30, limit // 2) and cur_stock + amount <= limit + 60):
                    return False
        if amount > free_raw:
            return False
        if not is_needed and free_raw - amount < max(100, int(storage[1] * 0.15)):
            return False
        counts = []
        for left in (x - 136, x - 47, x + 42):
            material = image[546:610, left + 8:left + 68]
            if float(material.std()) > 15:
                counts.append(image[614:640, left:left + 78])
        if len(counts) != len(inputs):
            return False
        values = PROCURE_COUNT.ocr(counts, direct_ocr=True)
        verified_inputs = []
        for ingredient, value in zip(inputs, values):
            pair = parse_fraction_text(value)
            if not pair or pair[0] <= 0:
                logger.warning('采购 %s 未能核对 %s 的消耗与库存（OCR %r）', name, ingredient, value)
                return False
            required, owned = pair
            if owned < required:
                logger.info('采购 %s 缺少 %s（需要 %s，持有 %s）', name, ingredient, required, owned)
                return False
            if owned - required < max(reserved.get(ingredient, 0), self._material_needs.get(ingredient, 0),
                                      needs.get(ingredient, 0)):
                return False
            verified_inputs.append((ingredient, owned, required))
        self._procure_plan = (name, amount)
        self._procure_inputs = verified_inputs
        return True

    def verify_procurement_start(self, x):
        name, amount = self._procure_plan
        for _ in self.loop(skip_first=False, timeout=7):
            if self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                image = self.device.image
                label = PRISON_FIELD.ocr([image[427:453, x - 18:x + 140]], direct_ocr=True)[0]
                if '剩余时间' in label.replace(' ', ''):
                    self._planned_raw = getattr(self, '_planned_raw', 0) + amount
                    self._planned_procure_raw = getattr(self, '_planned_procure_raw', 0) + amount
                    logger.info('采购 %s 已开始，预计 %s 份', name, amount)
                    return True
        return False

    def verify_procurement_claim(self, before, amount):
        settled = 0
        reward_seen = False
        for _ in self.loop(skip_first=False, timeout=10):
            if self.appear_then_click(assets.PRISON_OVERFLOW, offset=OFFSET, interval=2):
                reward_seen = False
                settled = 0
                continue
            if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                settled = 0
                continue
            if self.handle_reward_popup():
                reward_seen = True
                settled = 0
                continue
            if self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                current = prison_fraction(PROCURE_CAPACITY.ocr(self.device.image))
                ready_left = list(self.procurement_cards(assets.TEMPLATE_PRISON_PROCURE_READY))
                if (current and current[0] >= before[0] + amount) or (reward_seen and not ready_left):
                    settled += 1
                    if settled >= 2:
                        logger.info('已领取采购原料 %s 份', amount)
                        return True
                else:
                    settled = 0
            else:
                settled = 0
        return False

    def _delete_bad_daily_order(self, index, previous_name):
        y = 87 + 74 * index
        if self.appear(assets.PRISON_DAILY, offset=OFFSET):
            self.device.click(prison_button('PRISON_DAILY_DELETE', (625, 598, 649, 649)))
            for _ in self.loop(skip_first=False, timeout=5):
                if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                    image = self.device.image
                    row = ORDER_ROW.ocr([image[y:y + 34, 1096:1220]], direct_ocr=True)[0].strip()
                    updated_name = ORDER_NAMES.ocr(image).strip().replace(' ', '')
                    if (any(word in row for word in ('调度中', '暂无', '订单调'))
                            or ('调' in row and '中' in row)
                            or (not updated_name and _daily_action_gold(image))
                            or (updated_name and updated_name != previous_name)):
                        logger.info('已删除低效每日订单 %s，等待免费刷新', previous_name)
                        return True
        return False

    def deliver_daily_orders(self, reserved=None, delete_bad=False, allowed_recipes=None):
        """Fulfill covered daily orders, optionally delete non-leveling ones, and return unmet recipes."""
        wanted = []
        delivered_orders = []
        deleted_orders = []
        unmet_orders = []
        kept_daily = []
        daily_latest_stock = {}
        daily_unmet_totals = {}
        profile = getattr(self, '_state_name', '')
        self._daily_deficits = {}
        self._daily_reserved = {}
        self._daily_deleted_count = 0
        explicit_filter = set(allowed_recipes or ())
        raw_storage = getattr(self, '_raw_warehouse', None)
        owned_recipes = (
            get_owned_recipes(self._get_prison_state())
            if getattr(self, '_prison_state', None) is not None else set()
        )
        self.ui_ensure(page_resonance_prison_daily, skip_first_screenshot=False)
        self.wait_until_still((602, 164, 1049, 206), timeout=1.5, skip_first_screenshot=False)
        index = 0
        unlocked_slots = 0
        prev_name = ''
        for _ in range(64):
            if index >= 8:
                break
            y = 87 + 74 * index
            image = self.device.image
            list_visible = self.appear(assets.PRISON_DAILY, offset=OFFSET)
            if not list_visible:
                break
            row = ORDER_ROW.ocr([image[y:y + 34, 1096:1220]], direct_ocr=True)[0].strip()
            if '解锁' not in row:
                unlocked_slots = max(unlocked_slots, index + 1)
            row_clean = re.sub(r'[^\u4e00-\u9fffA-Za-z]', '', row)
            if (any(word in row for word in ('解锁', '调度中', '暂无', '订单调'))
                    or ('调' in row and '中' in row)):
                index += 1
                continue
            if len(row_clean) < 2:
                # 偶发符号误读（如 '%' / '4/7'）：空/锁定的行下方右侧没有亮色订单条目文字或状态，
                # 只在确认整块行卡片标准差偏低（确为空槽）时跳过；否则点选让左侧大字标题核验。
                row_patch = image[y:y + 42, 1096:1254]
                if float(row_patch.std()) < 18.0:
                    index += 1
                    continue
            if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                self.device.click(prison_button('PRISON_DAILY_ORDER', (1100, y + 7, 1254, y + 50)))
            self.wait_until_still((602, 164, 1049, 206), timeout=3, skip_first_screenshot=False)
            list_visible = self.appear(assets.PRISON_DAILY, offset=OFFSET)
            if not list_visible:
                break
            image = self.device.image
            row_selected = order_row_selected(image, y)
            if row_selected:
                self.device.click_record_remove('PRISON_DAILY_ORDER', latest_only=True)
            name = ORDER_NAMES.ocr(image).strip().replace(' ', '')
            if (not row_selected and index > 0 and prev_name and name == prev_name
                    and row_clean[:2] not in name and name[:2] not in row_clean):
                if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                    self.device.click(prison_button('PRISON_DAILY_ORDER', (1100, y + 7, 1254, y + 50)))
                self.wait_until_still((602, 164, 1049, 206), timeout=2.5, skip_first_screenshot=False)
                if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                    image = self.device.image
                    if order_row_selected(image, y):
                        self.device.click_record_remove('PRISON_DAILY_ORDER', latest_only=True)
                    name = ORDER_NAMES.ocr(image).strip().replace(' ', '')
                else:
                    break
            stock = prison_number(ORDER_STOCK.ocr(image))
            known_stock = getattr(self, '_known_stock', None)
            if name and stock is not None:
                daily_latest_stock[name] = max(0, int(stock))
                if isinstance(known_stock, dict):
                    known_stock[name] = daily_latest_stock[name]
            available = None if stock is None else max(0, stock - (reserved or {}).get(name, 0))
            action = ORDER_ACTION.ocr(image)
            deliver_labels = ('提交', '递交', '交付', '完成订单')
            if not any(label in action for label in deliver_labels):
                dark_action = ORDER_ACTION_DARK.ocr(image)
                if any(label in dark_action for label in deliver_labels):
                    action = dark_action
                else:
                    bright_action = ORDER_ACTION_BRIGHT.ocr(image)
                    if any(label in bright_action for label in deliver_labels):
                        action = bright_action
            amount = prison_number(ORDER_AMOUNT.ocr(image))
            if (not any(label in action for label in deliver_labels)
                    and name and amount is not None and stock is not None
                    and '获取' not in action and '新订单' not in action
                    and (_daily_action_blue(image) or _daily_action_gold(image))):
                action = '交付订单'
            if not name or not order_is_deliverable(amount, available, action):
                is_craftable = bool(
                    name and (
                        (name in explicit_filter)
                        if explicit_filter
                        else ((name in LEVELING_RECIPES and (not owned_recipes or name in owned_recipes))
                              or (name in owned_recipes and recipe_raw_pressure(
                                  name, max(0, int(amount or 0) - int(available or 0)), known_stock or {},
                                  raw_storage,
                              )[0] > 0))
                    )
                )
                if is_craftable:
                    wanted.append(name)
                    daily_unmet_totals[name] = daily_unmet_totals.get(name, 0) + max(1, int(amount or 1))
                    if amount and amount > 0:
                        self._daily_reserved[name] = self._daily_reserved.get(name, 0) + amount
                    unmet_entry = {
                        'name': name, 'amount': int(amount or 0), 'stock': int(stock or 0), 'status': '待生产',
                    }
                    unmet_orders.append(unmet_entry)
                    kept_daily.append({
                        'index': index, 'name': name, 'amount': int(amount or 0), 'stock': int(stock or 0),
                        'unmet_entry': unmet_entry, 'deleted': False,
                    })
                elif delete_bad and name and self._delete_bad_daily_order(index, name):
                    self._daily_deleted_count += 1
                    deleted_orders.append({
                        'name': name, 'amount': int(amount or 0), 'stock': int(stock or 0), 'status': '已删除',
                    })
                    prev_name = ''
                    continue
                elif name:
                    unmet_orders.append({
                        'name': name, 'amount': int(amount or 0), 'stock': int(stock or 0), 'status': '跳过',
                    })
                prev_name = name
                index += 1
                continue
            prev_name = ''
            reward = prison_number(ORDER_REWARD.ocr(image)) if profile else None
            if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                self.device.click(prison_button('PRISON_ORDER_DELIVER', (876, 600, 1035, 654)))
            else:
                break
            receipt = False
            previous_card = ''
            for _ in self.loop(skip_first=False, timeout=8):
                self.device.stuck_record_clear()
                if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                    receipt = True
                    previous_card = ''
                    continue
                if self.handle_reward_popup():
                    previous_card = ''
                    continue
                if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                    updated_name = ORDER_NAMES.ocr(self.device.image).strip().replace(' ', '')
                    remaining_stock = prison_number(ORDER_STOCK.ocr(self.device.image))
                    stock_consumed = updated_name == name and remaining_stock == stock - amount
                    card_replaced = updated_name and updated_name != name and (receipt or updated_name == previous_card)
                    if stock_consumed or card_replaced:
                        break
                    previous_card = updated_name
                else:
                    previous_card = ''
            else:
                logger.warning('未确认整顿中心订单已经交付')
                unmet_orders.append({
                    'name': name, 'amount': int(amount or 0), 'stock': int(stock or 0), 'status': '待交付',
                })
                break
            logger.info('已交付整顿中心订单 %s', name)
            if profile:
                if reward and 0 < reward <= MAX_SINGLE_PROFIT:
                    record_trade_profit(profile, reward, prison_order=name)
                else:
                    logger.warning('整顿中心日单 %s 的铁盟币奖励未能识别，本单收益未记账', name)
            post_stock = stock - amount
            daily_latest_stock[name] = post_stock
            if isinstance(known_stock, dict):
                known_stock[name] = post_stock
            delivered_orders.append({
                'name': name, 'amount': amount, 'stock': stock, 'status': '已交付',
            })
            # Delivering spawns a fresh order at row 0 and re-sorts the list, so rescan from top.
            wanted.clear()
            unmet_orders.clear()
            kept_daily.clear()
            daily_unmet_totals.clear()
            self._daily_reserved.clear()
            unlocked_slots = 0
            index = 0
        if delete_bad and kept_daily:
            slot_count = max(unlocked_slots, max(e['index'] for e in kept_daily) + 1)
            overloaded = select_overloaded_daily_order_indices(
                kept_daily,
                owned_recipes=owned_recipes,
                allowed_recipes=explicit_filter,
                slot_count=slot_count,
                known_stock=getattr(self, '_known_stock', None),
                ratios=getattr(self, '_recipe_ratios', None), raw_storage=raw_storage,
                weekly_reserved=reserved, in_flight=in_flight_recipe_output(self._get_prison_state()),
            )
            by_index = {entry['index']: entry for entry in kept_daily}
            for idx in sorted(overloaded, reverse=True):
                entry = by_index.get(idx)
                if not entry:
                    continue
                y = 87 + 74 * idx
                if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                    self.device.click(prison_button('PRISON_DAILY_ORDER', (1100, y + 7, 1254, y + 50)))
                else:
                    break
                self.wait_until_still((602, 164, 1049, 206), timeout=2.5, skip_first_screenshot=False)
                if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                    if order_row_selected(self.device.image, y):
                        self.device.click_record_remove('PRISON_DAILY_ORDER', latest_only=True)
                    shown = ORDER_NAMES.ocr(self.device.image).strip().replace(' ', '')
                    if shown == entry['name']:
                        room = recipe_primary_raw_room(
                            entry['name'], ratios=getattr(self, '_recipe_ratios', None),
                        ) or 'raw'
                        logger.info('每日订单原料需求不均衡(%s)，删除 %s 等待免费刷新', room, entry['name'])
                        if self._delete_bad_daily_order(idx, entry['name']):
                            self._daily_deleted_count += 1
                            entry['deleted'] = True
                            deleted_orders.append({
                                'name': entry['name'], 'amount': entry['amount'],
                                'stock': entry['stock'], 'status': '已删除',
                            })
            if any(entry.get('deleted') for entry in kept_daily):
                wanted = []
                daily_unmet_totals = {}
                self._daily_reserved = {}
                deleted_entries = {id(entry['unmet_entry']) for entry in kept_daily if entry.get('deleted')}
                unmet_orders = [item for item in unmet_orders if id(item) not in deleted_entries]
                for entry in kept_daily:
                    if entry.get('deleted'):
                        continue
                    wanted.append(entry['name'])
                    amt = int(entry['amount'] or 0)
                    daily_unmet_totals[entry['name']] = daily_unmet_totals.get(entry['name'], 0) + max(1, amt or 1)
                    if amt > 0:
                        self._daily_reserved[entry['name']] = self._daily_reserved.get(entry['name'], 0) + amt
        for item_name, total_need in daily_unmet_totals.items():
            raw_stock = daily_latest_stock.get(item_name)
            net_avail = max(0, raw_stock - (reserved or {}).get(item_name, 0)) if raw_stock is not None else 0
            self._daily_deficits[item_name] = max(1, total_need - net_avail)
        scanned_orders = delivered_orders + deleted_orders + unmet_orders
        record_daily_orders(self._get_prison_state(), scanned_orders)
        self._prison_state_dirty = True
        self._save_prison_state()
        return wanted

    def weekly_row(self, index):
        y = 191 + 75 * index
        if self.appear(assets.PRISON_WEEKLY, offset=OFFSET):
            self.device.click(prison_button('PRISON_WEEKLY_ROW', (1090, y + 5, 1235, y + 47)))
            self.wait_until_still((608, 118, 842, 154), timeout=3, skip_first_screenshot=False)
        else:
            return None
        if self.appear(assets.PRISON_WEEKLY, offset=OFFSET):
            image = self.device.image
            if order_row_selected(image, y):
                self.device.click_record_remove('PRISON_WEEKLY_ROW', latest_only=True)
            name = WEEKLY_NAME.ocr(image).replace(' ', '')
            progress = prison_fraction(WEEKLY_PROGRESS.ocr(image))
            stock = prison_number(WEEKLY_STOCK.ocr(image))
            if stock is None and getattr(image, 'shape', (0, 0))[0] >= 540:
                stock_crop = cv2.resize(image[506:534, 820:868], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                stock = prison_number(_ocr_first(WEEKLY_STOCK.ocr([stock_crop], direct_ocr=True)))
            step = re.search(r'\d+', WEEKLY_STEP.ocr(image))
            accept = self.appear(assets.PRISON_WEEKLY_ACCEPT, offset=OFFSET)
            deliver = self.appear(assets.PRISON_WEEKLY_DELIVER, offset=OFFSET)
            action = WEEKLY_ACTION.ocr(image).replace(' ', '')
            if stock is None and not deliver and (accept or '不足' in action):
                stock = 0
            if name and progress and stock is not None and step and (accept or deliver or '交付' in action or '不足' in action):
                return WeeklyOrder(name, stock, progress[0], progress[1], int(step.group()), not accept)
        return None

    def accept_weekly(self, require_owned=True):
        if self.appear_then_click(assets.PRISON_WEEKLY_ACCEPT, offset=OFFSET, interval=2):
            self.wait_until_appear(assets.PRISON_WEEKLY_ACCEPT_CHECK, offset=WEEKLY_ACCEPT_CHECK_OFFSET, timeout=5,
                                   skip_first_screenshot=False)
            if self.appear(assets.PRISON_WEEKLY_ACCEPT_CHECK, offset=WEEKLY_ACCEPT_CHECK_OFFSET):
                if self.device.image is not None and assets.PRISON_WEEKLY_ACCEPT_CHECK.button[1] > 334:
                    modal_text = _ocr_first(
                        WEEKLY_MODAL_TEXT.ocr([self.device.image[340:382, 220:1060]], direct_ocr=True)
                    ).replace(' ', '')
                else:
                    modal_text = WEEKLY_MODAL_TEXT.ocr(self.device.image).replace(' ', '')
                cancel = bool(require_owned and '未拥有' in modal_text)
                if cancel:
                    logger.info('周单配方尚未拥有，取消接单避免占用不可撤销名额')
                target_btn = assets.PRISON_WEEKLY_ACCEPT_CANCEL if cancel else assets.PRISON_WEEKLY_ACCEPT_CONFIRM
                self.interval_clear((assets.PRISON_WEEKLY_ACCEPT_CONFIRM, assets.PRISON_WEEKLY_ACCEPT_CANCEL))
                for _ in self.loop(timeout=7):
                    if self.appear(assets.PRISON_WEEKLY, offset=OFFSET):
                        return not cancel
                    if self.appear_then_click(target_btn, offset=OFFSET, interval=2):
                        continue
        return False

    def _read_weekly_coins(self):
        coin = assets.PRISON_WEEKLY_RECEIPT_COIN
        if (self.appear(assets.LOGIN_REWARD, offset=(8, 8))
                and self.appear(coin, offset=(-68, -4, 68, 4), similarity=0.88)):
            x, _, _, y = coin.button
            crop = self.device.image[y + 2:y + 23, x + 6:x + 104]
            amount = prison_number(_ocr_first(WEEKLY_REWARD.ocr([crop], direct_ocr=True)))
            if amount and 0 < amount <= MAX_SINGLE_PROFIT:
                return amount
        return None

    def deliver_weekly(self, order):
        target = weekly_quantity(order)
        if target == 0:
            return False
        if self.appear_then_click(assets.PRISON_WEEKLY_DELIVER, offset=OFFSET, interval=2):
            self.wait_until_appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET, timeout=6, skip_first_screenshot=False)
        if self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
            qty = prison_fraction(WEEKLY_QUANTITY.ocr(self.device.image))
            wanted_qty = min(target, qty[1]) if qty else target
            if qty and qty[0] != wanted_qty:
                steps = qty[1] // order.step
                if steps and target >= qty[1]:
                    if self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
                        self.device.click(prison_button('PRISON_WEEKLY_MAX', (872, 360, 916, 398)))
                        self.device.screenshot()
                        qty = prison_fraction(WEEKLY_QUANTITY.ocr(self.device.image))
                elif steps > 1:
                    x = 510 + round(264 * (wanted_qty // order.step - 1) / (steps - 1))
                    if self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
                        self.device.click(prison_button('PRISON_WEEKLY_SLIDER', (x - 2, 381, x + 2, 397)))
                        self.device.screenshot()
                        qty = prison_fraction(WEEKLY_QUANTITY.ocr(self.device.image))
                for _ in range(10):
                    if not qty or qty[0] == wanted_qty:
                        break
                    step_btn = prison_button(
                        'PRISON_WEEKLY_INC' if qty[0] < wanted_qty else 'PRISON_WEEKLY_DEC',
                        (799, 360, 855, 405) if qty[0] < wanted_qty else (427, 360, 480, 405),
                    )
                    if self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
                        self.device.click(step_btn)
                        self.device.screenshot()
                        qty = prison_fraction(WEEKLY_QUANTITY.ocr(self.device.image))
                    else:
                        break
            if qty and 0 < qty[0] <= target and qty[0] % order.step == 0:
                if self.appear_then_click(assets.PRISON_WEEKLY_CONFIRM, offset=OFFSET, interval=2):
                    profile = getattr(self, '_state_name', '')
                    reward = None
                    for _ in self.loop(skip_first=False, timeout=10):
                        self.device.stuck_record_clear()
                        if profile and reward is None:
                            reward = self._read_weekly_coins()
                        if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                            continue
                        if self.handle_reward_popup():
                            continue
                        if self.appear(assets.PRISON_WEEKLY, offset=OFFSET):
                            progress = prison_fraction(WEEKLY_PROGRESS.ocr(self.device.image))
                            if progress and progress[0] >= order.progress + qty[0]:
                                logger.info('周单 %s 已交付 %s 份', order.name, qty[0])
                                if profile and reward is not None:
                                    try:
                                        record_trade_profit(profile, reward, prison_order=order.name,
                                                            prison_order_type='weekly')
                                    except Exception as exc:
                                        logger.warning('周单 %s 已交付，铁盟币记账失败：%s', order.name, exc)
                                elif profile:
                                    logger.warning('周单 %s 已交付，未确认铁盟币奖励金额', order.name)
                                return True
            self.appear_then_click(assets.PRISON_WEEKLY_CANCEL, offset=OFFSET, interval=2)
        return False

    def handle_weekly_orders(self, graduate=False, spend=True, allowed_recipes=None):
        self.ui_ensure(page_resonance_prison_weekly, skip_first_screenshot=False)
        slots = prison_fraction(WEEKLY_SLOTS.ocr(self.device.image))
        rows = {}
        for index in range(5):
            row = self.weekly_row(index)
            if row:
                rows[index] = row
        unaccepted_before = {idx for idx, order in rows.items() if not order.accepted}
        new = (choose_weekly_orders(
            rows.values(), slots[1] - slots[0], {}, leveling_only=not graduate, allowed_recipes=allowed_recipes,
        ) if slots and not graduate else [])
        delivered_counts = {}
        if spend:
            for index, order in list(rows.items()):
                if not order.accepted and order not in new:
                    continue
                live = self.weekly_row(index)
                if live is None or live != order:
                    continue
                if not live.accepted and self.accept_weekly(require_owned=live.stock < live.total):
                    live = self.weekly_row(index)
                if live and live.accepted and self.deliver_weekly(live):
                    after = self.weekly_row(index)
                    sent = (
                        after.progress - live.progress
                        if (after and after.progress > live.progress)
                        else weekly_quantity(live)
                    )
                    if sent > 0:
                        delivered_counts[live.name] = delivered_counts.get(live.name, 0) + sent
                    live = after
                if live:
                    rows[index] = live
        record_weekly_orders(self._get_prison_state(), rows.values(), delivered=delivered_counts)
        self._prison_state_dirty = True
        self._save_prison_state()
        reserved = reserve_orders(rows.values())
        stock_map = {r.name: r.stock for r in rows.values()}
        known_stock = getattr(self, '_known_stock', None)
        if isinstance(known_stock, dict):
            for r in rows.values():
                known_stock[r.name] = max(0, int(r.stock))
        self._weekly_deficits = {
            name: need - stock_map.get(name, 0)
            for name, need in reserved.items()
            if need - stock_map.get(name, 0) > 0
        }
        if slots and not graduate:
            newly_accepted = sum(1 for idx in unaccepted_before if idx in rows and rows[idx].accepted)
            remaining_slots = max(0, (slots[1] - slots[0]) - newly_accepted)
            if remaining_slots > 0:
                owned_recipes = (
                    get_owned_recipes(self._get_prison_state())
                    if getattr(self, '_prison_state', None) is not None else set()
                )
                staging = plan_weekly_staging_targets(
                    rows.values(), remaining_slots, owned_recipes=owned_recipes,
                    leveling_only=not graduate, allowed_recipes=allowed_recipes,
                )
                for name, deficit in staging.items():
                    if name not in self._weekly_deficits and deficit > 0:
                        self._weekly_deficits[name] = deficit
        return reserved

    def current_workshop_index(self):
        return parse_workshop_index(WORKSHOP_HEADER.ocr(self.device.image))

    def _workshop_nav_open(self, image):
        box = workshop_nav_card_box(0)
        if box is None:
            return False
        x0, _, x1, _ = box
        card0 = image[300:435, x0 + 10:x1 - 10]
        if float(card0[:, :, 2].mean() - card0[:, :, 0].mean()) <= 25.0:
            return False
        return '导航' in WORKSHOP_NAV_TITLE.ocr(image).replace(' ', '')

    def _workshop_nav_slot_unlocked(self, image, index):
        box = workshop_nav_card_box(index)
        if box is None:
            return False
        x0, _, x1, _ = box
        card = image[300:435, x0 + 10:x1 - 10]
        return float(card[:, :, 2].mean() - card[:, :, 0].mean()) > 25.0

    def _close_workshop_nav(self):
        blank = prison_button('PRISON_WORKSHOP_NAV_CLOSE', (640, 140, 680, 180))
        close_timer = Timer(1.0)
        for _ in self.loop(skip_first=False, timeout=4):
            if not self._workshop_nav_open(self.device.image):
                return True
            if (close_timer.reached() and self._workshop_nav_open(self.device.image)
                    and (self.appear(assets.PRISON_WORKSHOP, offset=OFFSET)
                         or self.appear(assets.OP_BACK, offset=OFFSET))):
                self.device.click(blank)
                close_timer.reset()
        return not self._workshop_nav_open(self.device.image)

    def _page_visible(self, page):
        if 'ui_page_appear' in getattr(self, '__dict__', {}) or hasattr(self.device, 'stuck_record_add'):
            return self.ui_page_appear(page, offset=OFFSET)
        buttons = page.check_button if isinstance(page.check_button, (list, tuple)) else (page.check_button,)
        return any(btn.match(self.device.image, offset=OFFSET) for btn in buttons)

    @staticmethod
    def _workshop_actions_non_empty(image):
        boxes = [(x, 671, x + 76, 710) for x in (1000, 1095, 1190)]
        labels = WORKSHOP_ACTIONS.ocr([image[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes], direct_ocr=True)
        # 切车间时底部动作栏是淡入的：刚切过来只能读到半个字（2026-12-19 2号车间
        # 读到 ['辑','',''] / ['车','辑','','']，「全部领取」还没画出来）。至少
        # 认出一个完整按钮词才算就绪，否则后面的领取判断会把可领成品漏掉。
        for label in labels:
            text = label.replace(' ', '')
            if len(text) >= 2 and any(
                word in text for word in ('编辑', '车编', '生产', '领取', '绒取', '加速', '取消', '终止', '停止')
            ):
                return True
        return False

    def _wait_workshop_actions_ready(self, timeout=1.5):
        if self._workshop_actions_non_empty(self.device.image):
            return True
        for _ in self.loop(skip_first=False, timeout=timeout):
            if self._workshop_actions_non_empty(self.device.image):
                return True
        return False

    def _trim_selected_workers(self, selected_workers, target_count):
        while len(selected_workers) > target_count:
            if self.appear(assets.PRISON_PRODUCTION, offset=OFFSET):
                self.device.click(selected_workers[-1])
                expected = len(selected_workers) - 1
                popped = False
                for _ in self.loop(skip_first=False, timeout=2):
                    checked = self._selected_workers(self.device.image)
                    if checked and checked[0] == expected:
                        selected_workers.pop()
                        popped = True
                        break
                if not popped:
                    return False
            else:
                return False
        return True

    def switch_workshop_via_nav(self, index):
        """Switch directly to 0-based manufacturing workshop `index` via 车间导航 modal."""
        if index < 0 or index >= 6:
            self._workshop_missing = True
            return False
        if not self._workshop_nav_open(self.device.image):
            self.interval_clear(assets.PRISON_WORKSHOP)
            opened = False
            for _ in self.loop(skip_first=False, timeout=5):
                if self._workshop_nav_open(self.device.image):
                    opened = True
                    break
                if self.appear_then_click(assets.PRISON_WORKSHOP, offset=OFFSET, interval=1.5):
                    continue
            if not opened:
                return False
        if not self._workshop_nav_slot_unlocked(self.device.image, index):
            self._workshop_missing = True
            self._close_workshop_nav()
            logger.info('车间导航显示 %d号生产车间暂未开启', index + 1)
            return False
        x0, _, x1, _ = workshop_nav_card_box(index)
        if (self._workshop_nav_open(self.device.image)
                and (self.appear(assets.PRISON_WORKSHOP, offset=OFFSET)
                     or self.appear(assets.OP_BACK, offset=OFFSET))):
            self.device.click(prison_button(f'PRISON_WORKSHOP_NAV_{index + 1}', (x0 + 20, 315, x1 - 20, 420)))
        else:
            return False
        wait_close = Timer(2.0).start()
        fallback_timer = Timer(3.0).start()
        for _ in self.loop(skip_first=False, timeout=6):
            image = self.device.image
            if not self._workshop_nav_open(image) and self._page_visible(page_resonance_prison_workshop):
                cur = self.current_workshop_index()
                if cur == index:
                    self._wait_workshop_actions_ready(timeout=1.5)
                    self._workshop_missing = False
                    return True
                if cur is None and fallback_timer.reached() and self._workshop_actions_non_empty(image):
                    self._wait_workshop_actions_ready(timeout=1.5)
                    self._workshop_missing = False
                    return True
            if wait_close.reached() and self._workshop_nav_open(image):
                self._close_workshop_nav()
                if (self._page_visible(page_resonance_prison_workshop)
                        and self.current_workshop_index() == index):
                    self._wait_workshop_actions_ready(timeout=1.5)
                    self._workshop_missing = False
                    return True
                return False
        return False

    @staticmethod
    def _find_workshop_labels(image):
        if image is None or getattr(image, 'shape', (0, 0))[0] < 412 or image.shape[1] < 1128:
            return []
        buttons = assets.TEMPLATE_PRISON_WORKSHOP_LABEL.match_multi(
            image[92:412, 805:1128], similarity=0.90, threshold=18)
        buttons = [button.move((805, 127)) for button in buttons]
        if not buttons and image.shape[0] >= 480 and image.shape[1] >= 1180:
            buttons = assets.TEMPLATE_PRISON_WORKSHOP_LABEL.match_multi(
                image[92:480, 120:1180], similarity=0.90, threshold=18)
            buttons = [button.move((120, 127)) for button in buttons]
        return sorted(buttons, key=lambda button: -button.area[1])

    def loop(self, skip_first=True, timeout=None):
        for image in super().loop(skip_first=skip_first, timeout=timeout):
            if self.handle_prison_breakout_briefing():
                continue
            yield image

    def ui_additional(self):
        if super().ui_additional():
            return True
        if self.appear(assets.PRISON_ORDER_ENTRY, offset=OFFSET) and _transfer_open_ready(self.device.image):
            timer = self.get_interval_timer('PRISON_ROOM_DISMISS', interval=2) if hasattr(self, 'interval_timer') else None
            if timer is None or timer.reached():
                self.device.click(prison_button('PRISON_ROOM_DISMISS', (1100, 220, 1200, 300)))
                if timer is not None:
                    timer.reset()
                return True
        return False

    def open_first_workshop(self, index=0):
        if index < 0 or index >= 6:
            self._workshop_missing = True
            return False
        returned_to_ws = False
        if (self._page_visible(page_resonance_prison_production)
                or self._page_visible(page_resonance_prison_editor)):
            self.ui_ensure(page_resonance_prison_workshop, skip_first_screenshot=False)
            returned_to_ws = True
        if returned_to_ws or self._page_visible(page_resonance_prison_workshop):
            if not self._workshop_nav_open(self.device.image) and self.current_workshop_index() == index:
                self._wait_workshop_actions_ready(timeout=1.5)
                self._workshop_missing = False
                return True
            return self.switch_workshop_via_nav(index)

        self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
        buttons = self._find_workshop_labels(self.device.image)
        if not buttons and hasattr(self.device, 'swipe') and self.appear(assets.PRISON_CENTER, offset=OFFSET):
            if hasattr(self, 'wait_until_still'):
                self.wait_until_still((120, 92, 1180, 480), timeout=1.2, skip_first_screenshot=False)
                buttons = self._find_workshop_labels(self.device.image)
            if not buttons:
                for swipe_name, src, dst in (
                    ('PRISON_PAN_WORKSHOP', (640, 180), (640, 580)),
                    ('PRISON_PAN_WORKSHOP_UL', (250, 220), (1050, 520)),
                    ('PRISON_PAN_WORKSHOP_RIGHT', (1050, 380), (250, 380)),
                    ('PRISON_PAN_WORKSHOP_UP', (640, 180), (640, 580)),
                ):
                    if self.appear(assets.PRISON_CENTER, offset=OFFSET):
                        self.device.swipe(src, dst, duration=0.8, name=swipe_name)
                        if hasattr(self, 'wait_until_still'):
                            self.wait_until_still((120, 92, 1180, 480), timeout=1.5, skip_first_screenshot=False)
                        buttons = self._find_workshop_labels(self.device.image)
                        if buttons:
                            break
                    else:
                        break
        self._workshop_missing = not buttons
        if not buttons:
            logger.info('未找到更多已建成的生产车间')
            return False
        if self.appear(assets.PRISON_CENTER, offset=OFFSET):
            self.device.click(buttons[0])
        else:
            return False
        entered = False
        retry_timer = Timer(3.0).start()
        for _ in self.loop(skip_first=False, timeout=12):
            if self._page_visible(page_resonance_prison_workshop):
                entered = True
                break
            if retry_timer.reached() and self.appear(assets.PRISON_CENTER, offset=OFFSET):
                retry_btns = self._find_workshop_labels(self.device.image)
                self.device.click(retry_btns[0] if retry_btns else buttons[0])
                retry_timer.reset()
        if not entered:
            return False
        hdr_timer = Timer(2.5).start()
        cur = self.current_workshop_index()
        if cur is None:
            for _ in self.loop(skip_first=False, timeout=2.5):
                cur = self.current_workshop_index()
                if cur is not None or hdr_timer.reached():
                    break
        self._wait_workshop_actions_ready(timeout=1.5)
        if cur == index or (index == 0 and cur is None):
            self._workshop_missing = False
            return True
        return self.switch_workshop_via_nav(index)

    def workshop_collection_button(self):
        image = self.device.image
        boxes = [(x, 671, x + 76, 710) for x in (1000, 1095, 1190)]
        labels = WORKSHOP_ACTIONS.ocr([image[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes], direct_ocr=True)
        for label, (x, _, _, _) in zip(labels, boxes):
            text = label.replace(' ', '')
            if any(ch in text for ch in ('领', '取', '绒')):
                return prison_button('PRISON_COLLECT_PRODUCTS', (x + 12, 610, x + 64, 661))
        return None

    def workshop_production_button(self):
        image = self.device.image
        boxes = [(x, 671, x + 76, 710) for x in (1000, 1095, 1190)]
        labels = WORKSHOP_ACTIONS.ocr([image[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes], direct_ocr=True)
        for label, (x, _, _, _) in zip(labels, boxes):
            if '生产' in label.replace(' ', ''):
                return prison_button('PRISON_WORKSHOP_PRODUCE', (x + 12, 610, x + 64, 661))
        return None

    def handle_workshop_medical(self):
        """Handle workshop '事件处理' first, then '医疗处理', stopping early if blocked."""
        raw_incident = _has_incident_event(self.device.image)
        if raw_incident and getattr(self, '_incident_handle_blocked', False):
            return False
        raw_medical = _has_medical_event(self.device.image)
        if not raw_incident and (not raw_medical or getattr(self, '_medical_handle_blocked', False)):
            return False

        click_timer = Timer(1.2)
        incident_clicks = 0
        medical_clicks = 0
        last_slot = None
        last_snapshot = None
        unchanged_streak = 0
        blocked_slot = None

        for _ in self.loop(skip_first=False, timeout=10):
            image = self.device.image
            has_incident = _has_incident_event(image)
            has_medical = _has_medical_event(image)
            if not has_incident and not has_medical:
                break
            if not click_timer.reached():
                continue
            if self.ui_page_appear(page_resonance_prison_workshop, offset=OFFSET):
                if has_incident:
                    if incident_clicks >= 3 or getattr(self, '_incident_handle_blocked', False):
                        break
                    slot = 'incident'
                    roi = _WORKSHOP_INCIDENT_ROI
                    button = prison_button('PRISON_INCIDENT_HANDLE', (415, 615, 470, 665))
                else:
                    if medical_clicks >= 6 or getattr(self, '_medical_handle_blocked', False):
                        break
                    slot = 'medical'
                    roi = _WORKSHOP_MEDICAL_ROI
                    button = prison_button('PRISON_MEDICAL_HANDLE', (320, 615, 375, 665))

                if last_slot == slot and _alert_roi_unchanged(last_snapshot, image, roi):
                    unchanged_streak += 1
                    if unchanged_streak >= 2:
                        blocked_slot = slot
                        break
                else:
                    unchanged_streak = 0

                last_slot = slot
                last_snapshot = image.copy() if hasattr(image, 'copy') else None
                self.device.click(button)
                if slot == 'incident':
                    incident_clicks += 1
                else:
                    medical_clicks += 1
                click_timer.reset()

        if blocked_slot == 'incident':
            self._incident_handle_blocked = True
            logger.warning('车间事件处理未生效（状态未变化），本次跳过后续车间事件与医疗处理')
        elif blocked_slot == 'medical':
            self._medical_handle_blocked = True
            logger.warning('车间医疗处理未生效（可能医务室已满或存在前置事件），本次跳过后续医疗处理')

        incident_cleared = incident_clicks > 0 and not _has_incident_event(self.device.image)
        medical_cleared = medical_clicks > 0 and (
            not _has_medical_event(self.device.image) or blocked_slot != 'medical'
        )
        effective = incident_cleared or medical_cleared
        if effective:
            self._invalidate_staff_arrangement()
            logger.info('车间异常已处理（事件 %d 次，医疗 %d 次）', incident_clicks, medical_clicks)
        return effective

    def _workshop_action_labels(self):
        image = self.device.image
        boxes = [(x, 671, x + 76, 710) for x in (905, 1000, 1095, 1190)]
        return WORKSHOP_ACTIONS.ocr([image[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes], direct_ocr=True)

    def collect_workshop_products(self, index=0):
        if not self.open_first_workshop(index):
            return False
        self.handle_workshop_medical()
        button = self.workshop_collection_button()
        if button is None and hasattr(self.device, 'screenshot'):
            # 动作栏刚切过来可能还在淡入，单帧读不到「全部领取」时再等一小段，
            # 别直接当成没有可领成品（2026-12-19 2号车间就是这么漏领的）。
            for _ in self.loop(skip_first=False, timeout=1.5):
                button = self.workshop_collection_button()
                if button is not None:
                    break
            self.handle_workshop_medical()
        if button is None:
            labels = [lbl.replace(' ', '') for lbl in self._workshop_action_labels()]
            has_idle = any(k in lbl for lbl in labels for k in ('编辑', '生产', '车编'))
            has_active = any(k in lbl for lbl in labels for k in ('领', '取', '绒', '加速', '取消', '生产中', '速', '全部加'))
            if has_idle and not has_active:
                self._mark_workshop_idle(index)
        if button and self.ui_page_appear(page_resonance_prison_workshop, offset=OFFSET):
            self.device.click(button)
            claimed = False
            overflowed = False
            settled = 0
            for _ in self.loop(skip_first=False, timeout=8):
                if self.appear_then_click(assets.PRISON_OVERFLOW, offset=OFFSET, interval=2):
                    overflowed = True
                    self._product_overflowed = True
                    settled = 0
                    continue
                if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                    claimed = True
                    settled = 0
                    continue
                if self.handle_reward_popup():
                    claimed = True
                    settled = 0
                    continue
                if self.ui_page_appear(page_resonance_prison_workshop, offset=OFFSET):
                    settled += 1
                    if overflowed and settled >= 2:
                        logger.info('成品仓库剩余空间不足，%d号生产车间待领成品暂留车间', index + 1)
                        return True
                    if self.workshop_collection_button() is None and (claimed or settled >= 4):
                        labels = [lbl.replace(' ', '') for lbl in self._workshop_action_labels()]
                        still_active = any(k in lbl for lbl in labels for k in ('加速', '取消', '生产中', '速'))
                        self._mark_workshop_idle(index, only_expired=still_active)
                        return True
                else:
                    settled = 0
            if not overflowed:
                logger.info('未确认成品领取完成，本次不重复提交')
        return True

    def _read_picker_card(self, image, row_y, col, role_char, page_idx=0, detailed=False, raw=False):
        x = 28 + 207 * col
        if row_y + 207 > image.shape[0] or x + 186 > image.shape[1]:
            return None
        card = image[row_y:row_y + 207, x:x + 186]
        if card[175:186, 7:160].mean() < 140:
            return None
        banner = card[136:164, 10:176]
        yellow = ((banner[:, :, 0] > 180) & (banner[:, :, 1] > 140) & (banner[:, :, 2] < 60)).mean()
        if yellow > 0.15 or _is_picker_card_stationed(card):
            return None
        stat = CARD_STATUS.ocr([cv2.resize(card[102:132, 70:162], None, fx=2, fy=2)], direct_ocr=True)[0]
        if any(word in stat for word in ('生产中', '生病', '已选中', '工位')):
            return None
        days = prison_number(CARD_DAYS.ocr([cv2.resize(card[4:30, 128:168], None, fx=2, fy=2)], direct_ocr=True)[0])
        if detailed and days is None:
            return {'days': None}
        if days is None or days <= 1:
            return None
        role_text = '' if (raw or not role_char) else CARD_ROLE.ocr([card[116:146, 30:90]], direct_ocr=True)[0]
        hp = 0
        if raw:
            hp_crop = cv2.resize(card[34:58, 34:72], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            hp = prison_number(re.sub(r'\D', '', CARD_HP.ocr([hp_crop], direct_ocr=True)[0])) or 0
        trait = parse_trait(CARD_TRAIT.ocr([card[116:144, 102:176]], direct_ocr=True)[0])
        if not trait:
            for y0, y1, x0, x1 in ((116, 142, 102, 148), (118, 144, 114, 178)):
                trait = parse_trait(CARD_TRAIT_HI.ocr([cv2.resize(card[y0:y1, x0:x1], None, fx=2, fy=2)], direct_ocr=True)[0])
                if trait:
                    break
        area = (x + 22, row_y + 22, x + 153, row_y + 104)
        if not detailed:
            return {
                'trait': trait,
                'role': role_text,
                'role_match': bool(role_char and role_char in role_text),
                'days': days,
                'hp': hp,
                'id': '',
                'job': '',
                'rate': 0,
                'area': area,
                'payload': area,
                'key': f'p{page_idx}_{row_y}_{col}',
            }
        job_text = CARD_JOB.ocr([cv2.resize(card[144:170, 30:166], None, fx=2, fy=2)], direct_ocr=True)[0]
        job = parse_leader_job(job_text)
        if not job:
            job = parse_leader_job(
                CARD_JOB_HI.ocr([cv2.resize(card[144:170, 30:166], None, fx=2, fy=2)], direct_ocr=True)[0]
            )
        cid = CARD_ID.ocr([cv2.resize(card[174:198, 120:185], None, fx=2, fy=2)], direct_ocr=True)[0].strip()
        rate_text = CARD_RATE.ocr([cv2.resize(card[4:30, 28:72], None, fx=2, fy=2)], direct_ocr=True)[0]
        rate = parse_card_rate(rate_text)
        key = cid or f'p{page_idx}_{row_y}_{col}'
        return {
            'id': cid,
            'key': key,
            'trait': trait,
            'role': role_text,
            'role_match': bool(role_char and role_char in role_text),
            'days': days,
            'hp': hp,
            'job': job,
            'rate': rate,
            'area': area,
            'payload': key,
        }

    def _scroll_picker(self, rewind=False, team=False):
        """Return movement, a stable endpoint, or None if the picker did not settle."""
        if not hasattr(self.device, 'swipe'):
            return None
        buttons = (assets.PRISON_TEAM_CONFIRM, assets.PRISON_TEAM_SELECT) if team else (assets.PRISON_TEAM_CONFIRM,)
        visible = any(self.appear(button, offset=OFFSET) for button in buttons)
        if not visible:
            return None
        before = _picker_card_strips(self.device.image)
        before_edges = _picker_edges(before)
        if rewind:
            name = 'PRISON_PICKER_REWIND'
            start, end = (640, 220), (640, 560)
        else:
            name = 'PRISON_PICKER_SCROLL'
            start, end = (640, 480), (640, 230)
        control = getattr(getattr(self, 'config', None), 'Emulator_ControlMethod', '')
        if control in ('minitouch', 'uiautomator2', 'scrcpy', 'MaaTouch', 'nemu_ipc'):
            self.device.drag(start, end, segments=4, shake=(0, 0), point_random=(0, 0, 0, 0),
                             shake_random=(0, 0, 0, 0), hold_duration=0.25, name=name)
        else:
            self.device.swipe(start, end, duration=0.7, name=name)
        reference = after = None
        stable = 0
        for image in self.loop(skip_first=False, timeout=4):
            self.device.stuck_record_clear()
            if any(self.appear(button, offset=OFFSET) for button in buttons):
                after = _picker_card_strips(image)
                edges = _picker_edges(after)
                if reference is not None and _picker_edges_match(reference, edges):
                    stable += 1
                    if stable >= 2:
                        self.device.click_record_remove(name)
                        return (not _picker_edges_match(before_edges, edges)
                                or not _picker_same_view(before, after, edges))
                else:
                    reference, stable = edges, 0
            else:
                reference, stable = None, 0
        logger.warning('囚犯候选列表滚动后未稳定（%s，滚动后曾识别到选人界面=%s）', name, after is not None)
        if after is not None:
            self._save_picker_scroll_diagnostics(before, after)
        return None

    def _save_picker_scroll_diagnostics(self, before, after):
        folder = Path(self.config.SCREEN_SHOT_SAVE_FOLDER) / 'prison_picker_scroll'
        path = folder / ('%d.png' % (time.time() * 1000))
        try:
            folder.mkdir(parents=True, exist_ok=True)
            save_image(np.vstack((np.hstack(before.transpose(1, 0, 2, 3)),
                                  np.hstack(after.transpose(1, 0, 2, 3)))), path)
            prune_diagnostics(folder, 'screenshot')
            logger.info('已保存候选列表诊断 %s（上：滚动前，下：最后可识别帧）', path)
        except OSError as exc:
            logger.warning('保存候选列表滚动诊断失败：%s', exc)

    def _workshop_picker_page(self, role_char, page_idx, used):
        image = self.device.image
        cards = []
        readable = True
        for row_y in find_picker_rows(image):
            for col in range(6):
                entry = self._read_picker_card(image, row_y, col, role_char, page_idx=page_idx, detailed=True)
                if entry is None:
                    continue
                if not entry.get('trait'):
                    readable = False
                    continue
                if entry['key'] not in used and entry['trait'] != '懒惰':
                    cards.append(dict(entry, button=f'PRISON_PICK_CARD_{row_y}_{col}'))
        return cards, readable

    def _picker_at_top(self):
        image = self.device.image
        gray = image[72:87, 35:210]
        if not (gray[:9].mean() < 110 and gray[11:].mean() > 140):
            return False
        # 中间页滑停时若某行卡顶恰好对齐 y≈83 也会通过单列亮暗检测，
        # 同时核对相邻两列卡片顶部留白带（y=72:81 全暗），排除半截滚出的行。
        gap = image[72:81, 242:417]
        return float(gap.mean()) < 115.0

    def _scan_picker_candidates(self, role_char, used=(), target=None):
        """Only a readable scan from the top to a stationary bottom proves absence."""
        # Reopening a seat can preserve the previous scroll position.
        complete = self._picker_at_top()
        if not complete:
            if target:
                cards, _ = self._workshop_picker_page(role_char, 0, used)
                for card in cards:
                    if _card_matches_candidate(card, target):
                        return [card], 0, False, [card]
            if not self._rewind_picker_top(steps=6):
                return [], None, False, []
            complete = self._picker_at_top()

        pool = {}
        for page_idx in range(6):
            cards, readable = self._workshop_picker_page(role_char, page_idx, used)
            complete = complete and readable
            for card in cards:
                pool[card['key']] = card
                if target and _card_matches_candidate(card, target):
                    return list(pool.values()), page_idx, False, [card]
            if page_idx == 5 or not hasattr(self.device, 'swipe'):
                return list(pool.values()), page_idx, False, cards
            moved = self._scroll_picker()
            if moved is None:
                return [], None, False, []
            if not moved:
                return list(pool.values()), page_idx, complete, cards

    def _rewind_picker_top(self, steps=4):
        for _ in range(max(1, steps)):
            if self._picker_at_top():
                return True
            moved = self._scroll_picker(rewind=True)
            if not moved:
                return moved is False
        return True

    def fill_team_picker(self, limit, raw=False, role_char=None, capacity=None, exclude_fingerprints=None):
        self._last_raw_picked_fingerprints = []
        image = self.device.image
        current = prison_fraction(PICKED_TEAM.ocr(image))
        if current is None or (capacity is not None and current[1] != capacity):
            return False
        count = min(limit, current[1]) - current[0]
        if count <= 0:
            return False
        role_char = '' if raw else (role_char or '剪')
        selected = current[0]
        seen = set()
        excluded_fps = set(exclude_fingerprints or ())
        picked_fps = []
        member_idx = 0
        moved = True
        for page_idx in range(6):
            if count <= 0:
                break
            image = self.device.image
            candidates = []
            for row_y in find_picker_rows(image):
                for col in range(6):
                    entry = self._read_picker_card(
                        image, row_y, col, role_char, page_idx=page_idx, detailed=False, raw=raw,
                    )
                    if entry is None:
                        continue
                    fp = (entry['trait'], entry['days'], entry.get('hp', 0))
                    if excluded_fps and fp in excluded_fps:
                        continue
                    key = (entry['trait'], entry['role_match'], entry['days'], row_y, col, page_idx)
                    if key in seen:
                        continue
                    seen.add(key)
                    candidates.append({
                        'trait': entry['trait'],
                        'role_match': entry['role_match'],
                        'days': entry['days'],
                        'hp': entry.get('hp', 0),
                        'payload': (entry['area'], fp),
                    })
            for area, fp in order_prisoner_candidates(candidates, raw=raw):
                if count <= 0:
                    break
                if self.appear(assets.PRISON_TEAM_SELECT, offset=OFFSET) or self.appear(
                        assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
                    self.device.click(prison_button(f'PRISON_TEAM_MEMBER_{member_idx}', area))
                    member_idx += 1
                    checked = None
                    for _ in self.loop(skip_first=False, timeout=1.5):
                        checked = prison_fraction(PICKED_TEAM.ocr(self.device.image))
                        if checked and checked[1] == current[1] and checked[0] == selected + 1:
                            count -= 1
                            selected += 1
                            picked_fps.append(fp)
                            break
                    else:
                        if checked == (selected, current[1]):
                            continue
                        logger.warning('未能核对选人计数（已确认 %s/%s），停止继续补位', selected, current[1])
                        moved = None
                        break
            if moved is None or count <= 0 or page_idx == 5 or not hasattr(self.device, 'swipe'):
                break
            moved = self._scroll_picker(team=True)
            if not moved:
                break
        if raw and count > 0 and moved is not None and not excluded_fps:
            self._picker_exhausted_raw = True
            logger.info('未分配原料可用囚犯已耗尽，本轮后续原料车间跳过补人')
        self._last_raw_picked_fingerprints = picked_fps
        if selected > current[0]:
            if hasattr(self, 'interval_timer'):
                self.interval_clear(assets.PRISON_TEAM_CONFIRM)
            return self.appear_then_click(assets.PRISON_TEAM_CONFIRM, offset=OFFSET, interval=2)
        return False

    def _editor_workers(self):
        match = re.search(r'(\d+)$', WORKERS.ocr(self.device.image).strip())
        return int(match.group(1)) if match else None

    def workshop_edit_button(self):
        image = self.device.image
        boxes = [(x, 671, x + 76, 710) for x in (905, 1000, 1095, 1190)]
        labels = WORKSHOP_ACTIONS.ocr([image[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes], direct_ocr=True)
        if any(key in label.replace(' ', '') for label in labels for key in ('领取', '取', '绒', '取消', '加速', '速', '全部加')):
            return None
        for label, (x, _, _, _) in zip(labels, boxes):
            cleaned = label.replace(' ', '')
            if any(key in cleaned for key in ('车间', '编辑', '车编', '编', '辑')):
                return prison_button('PRISON_WORKSHOP_EDIT', (x + 12, 610, x + 64, 661))
        if self.appear(assets.PRISON_WORKSHOP_EDIT, offset=OFFSET):
            return assets.PRISON_WORKSHOP_EDIT
        return None

    def _open_workshop_editor(self):
        button = self.workshop_edit_button()
        if button is not None and (
                self.appear(assets.PRISON_WORKSHOP, offset=OFFSET)
                or self.appear(assets.PRISON_WORKSHOP_ACTIVE, offset=OFFSET)
        ):
            self.device.click(button)
            return self.wait_until_appear(assets.PRISON_EDITOR, offset=OFFSET, timeout=6, skip_first_screenshot=False)
        return False

    def _read_editor_detail(self):
        image = self.device.image
        job = parse_leader_job(_ocr_first(EDITOR_DETAIL_FIELD.ocr([image[625:658, 210:415]], direct_ocr=True)))
        rate_raw = _ocr_first(
            EDITOR_LEADER_BTN.ocr([cv2.resize(image[666:698, 345:410], None, fx=2, fy=2)], direct_ocr=True)
        )
        rate = prison_number(re.sub(r'\D', '', rate_raw)) or 0
        role = _ocr_first(EDITOR_DETAIL_FIELD.ocr([image[625:658, 440:600]], direct_ocr=True)).strip()
        trait = parse_trait(_ocr_first(EDITOR_DETAIL_FIELD.ocr([image[666:698, 440:600]], direct_ocr=True)))
        days_raw = _ocr_first(
            EDITOR_LEADER_BTN.ocr([cv2.resize(image[558:594, 595:738], None, fx=2, fy=2)], direct_ocr=True)
        )
        days = prison_number(re.sub(r'\D', '', days_raw)) or 0
        btn_region = image[620:700, 612:742]
        yellow = ((btn_region[:, :, 0] > 190) & (btn_region[:, :, 1] > 140) & (btn_region[:, :, 2] < 60)).mean()
        btn_text = _ocr_first(
            EDITOR_LEADER_BTN.ocr([cv2.resize(image[666:695, 620:736], None, fx=2, fy=2)], direct_ocr=True)
        )
        is_leader = yellow > 0.30 and ('取消' in btn_text or '取' in btn_text)
        return {
            'job': job,
            'rate': rate,
            'role': role,
            'trait': trait,
            'days': days,
            'is_leader': is_leader,
        }

    def read_workshop_grid(self):
        """Read all unlocked workshop editor slots, returning (grid_dict, top_leader_job)."""
        grid = {}
        self._editor_locked_cells = set()
        image = self.device.image
        for row in range(3):
            for col in range(6):
                x, y = 41 + 200 * col, 98 + 120 * row
                card = image[y:y + 116, x:x + 193]
                if _is_locked_workshop_card(card):
                    self._editor_locked_cells.add((row, col))
                    continue
                if _is_empty_workshop_card(card):
                    continue
                badge = card[88:115, 102:191]
                idle_score, _ = assets.TEMPLATE_PRISON_IDLE.match_result(badge)
                yellow = ((badge[:, :, 0] > 200) & (badge[:, :, 1] > 140) & (badge[:, :, 2] < 60)).mean()
                busy = idle_score < 0.82 and yellow < 0.25
                if busy:
                    trait_raw = _ocr_first(
                        EDITOR_CARD_TRAIT.ocr([cv2.resize(card[88:113, 0:60], None, fx=3, fy=3)], direct_ocr=True)
                    )
                    corner = card[:30, :30]
                    leader_flag = ((corner[:, :, 0] > 210) & (corner[:, :, 1] > 140) & (corner[:, :, 2] < 50)).mean()
                    grid[(row, col)] = {
                        'job': '',
                        'rate': 0,
                        'role': '',
                        'trait': parse_trait(trait_raw),
                        'days': 0,
                        'is_leader': leader_flag > 0.15,
                        'busy': True,
                    }
                elif self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                    self.device.click(prison_button(f'PRISON_EDITOR_CELL_{row}_{col}', (x + 24, y + 18, x + 110, y + 92)))
                    self.wait_until_still((205, 620, 745, 702), timeout=1.0, skip_first_screenshot=False)
                    if self.appear(assets.PRISON_SEAT_ADD, offset=OFFSET):
                        continue
                    detail = self._read_editor_detail()
                    detail['busy'] = False
                    grid[(row, col)] = detail
        top_text = EDITOR_LEADER_TOP.ocr(self.device.image).replace(' ', '')
        top_leader = '' if '未设置' in top_text else parse_leader_job(top_text)
        return grid, top_leader

    def _open_seat_picker(self, row, col, occupied=False):
        x, y = 41 + 200 * col, 98 + 120 * row
        if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
            self.device.click(prison_button(f'PRISON_EDITOR_CELL_{row}_{col}', (x + 24, y + 18, x + 110, y + 92)))
            self.wait_until_still((25, 560, 745, 705), timeout=1.0, skip_first_screenshot=False)
        else:
            return False
        if occupied:
            if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                self.device.click(prison_button('PRISON_SEAT_SWAP', (114, 650, 148, 686)))
                return self.wait_until_appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET, timeout=5)
            return False
        self.interval_clear(assets.PRISON_SEAT_ADD)
        for _ in self.loop(skip_first=False, timeout=5):
            self.device.stuck_record_clear()
            if self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
                return True
            if self.ui_additional():
                continue
            if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                self.appear_then_click(assets.PRISON_SEAT_ADD, offset=OFFSET, interval=1.5)
        return False

    def _confirm_single_seat(self, area, name):
        if self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
            self.device.click(prison_button(name, area))
            self.wait_until_still((168, 654, 230, 686), timeout=0.8, skip_first_screenshot=False)
        for _ in self.loop(skip_first=False, timeout=5):
            if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                return True
            if self.appear_then_click(assets.PRISON_TEAM_CONFIRM, offset=OFFSET, interval=1.5):
                continue
        return False

    def _pick_single_seat_candidate(self, target_cand, role_char='剪', remaining=None, used=()):
        """Return the card actually confirmed. Never click coordinates from an earlier page."""
        pool, scrolled, complete, cards = self._scan_picker_candidates(role_char, used, target_cand)
        if complete and remaining is not None:
            remaining[:] = pool
        trait = target_cand['trait']

        def compatible(card):
            other = card['trait']
            return (is_good_trait(other) == is_good_trait(trait)
                    and is_mild_bad_trait(other) == is_mild_bad_trait(trait))

        for step in range((scrolled or 0) + 1):
            candidates = [card for card in cards if compatible(card)]
            if candidates:
                card = max(candidates, key=lambda c: (_card_matches_candidate(c, target_cand),
                                                       c['trait'] == trait, c.get('role_match', False),
                                                       c.get('rate', 0), c.get('days', 0)))
                if self._confirm_single_seat(card['area'], card['button']):
                    return card
                break
            if step == scrolled or not any(map(compatible, pool)):
                break
            if not self._scroll_picker(rewind=True):
                break
            cards, _ = self._workshop_picker_page(role_char, scrolled - step - 1, used)
        self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1)
        self.wait_until_appear(assets.PRISON_EDITOR, offset=OFFSET, timeout=4, skip_first_screenshot=False)
        return None

    def ensure_workshop_leader(self, grid, top_leader, preference='auto'):
        """Return True if changed, False if no change was needed, or None on failure."""
        if preference == 'none' or not grid:
            return False
        pref_job = LEADER_ROLE_MAP.get(preference, '')
        current_leader_cell = next((pos for pos, cell in grid.items() if cell.get('is_leader')), None)
        chosen = choose_workshop_leader(
            {pos: cell for pos, cell in grid.items() if not cell.get('busy')},
            preference=preference,
        )
        if chosen is None:
            return False
        need_set = (not top_leader) or (current_leader_cell is None)
        if not need_set and pref_job and top_leader != pref_job and grid[chosen].get('job') == pref_job:
            need_set = True
        # 车间处于忙碌状态（含忙碌格且顶部已显示有效组长）时游戏禁止改设组长，
        # 不再盲目点 16 次 PRISON_SET_LEADER。
        if any(cell.get('busy') for cell in grid.values()) and top_leader:
            return False
        if not need_set:
            return False
        r, c = chosen
        x, y = 41 + 200 * c, 98 + 120 * r
        if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
            self.device.click(prison_button(f'PRISON_LEADER_CELL_{r}_{c}', (x + 24, y + 18, x + 110, y + 92)))
            self.wait_until_still((610, 620, 745, 700), timeout=1.0, skip_first_screenshot=False)
            btn_text = _ocr_first(
                EDITOR_LEADER_BTN.ocr([cv2.resize(self.device.image[666:695, 620:736], None, fx=2, fy=2)], direct_ocr=True)
            )
            if '取' in btn_text:
                return False
            if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                self.device.click(prison_button('PRISON_SET_LEADER', (620, 630, 732, 695)))
                for _ in self.loop(skip_first=False, timeout=3):
                    if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                        updated_top = EDITOR_LEADER_TOP.ocr(self.device.image).replace(' ', '')
                        updated_btn = _ocr_first(EDITOR_LEADER_BTN.ocr(
                            [cv2.resize(self.device.image[666:695, 620:736], None, fx=2, fy=2)], direct_ocr=True
                        ))
                        updated_job = parse_leader_job(updated_top)
                        if ('取' in updated_btn or (updated_job and updated_job != top_leader
                                                    and updated_job == grid[chosen].get('job'))):
                            logger.info('车间组长已设为 (%d, %d) %s', r, c, grid[chosen].get('job', ''))
                            return True
        return None

    def _workshop_staff_options(self):
        config = getattr(self, 'config', None)
        return (
            getattr(config, 'ResonancePrison_LeaderRole', 'auto'),
            bool(getattr(config, 'ResonancePrison_RearrangeWorkshop', True)),
        )

    def _fill_workshop_seats(self, grid, kept, locked, target, role, leader_pref, opened):
        remaining, scan_scrolled, complete, scan_cards = self._scan_picker_candidates(role_char=role)
        # 首次扫描结束时选人窗仍然开在 `opened` 座位上，保留当前页信息以免第一个目标
        # 无谓重头再扫一遍 6 页候选列表。
        open_scan = (scan_scrolled, scan_cards) if scan_scrolled is not None else None
        used = set()
        placed = 0
        blocked = set(locked)
        for _ in range(18):
            assignments = plan_workshop_grid(remaining, kept, target, role, leader_pref, blocked)
            # A planned swap may fail, so its old occupant still constrains adjacent seats.
            pending = grid.keys() - kept.keys()
            if pending:
                assignments = [
                    (r, c, cand) for r, c, cand in assignments
                    if not any(abs(r - y) + abs(c - x) == 1
                               and bad_pair_is_severe(cand['trait'], grid[y, x].get('trait', ''))
                               for y, x in pending)
                ]
            if not assignments:
                break
            row, col, candidate = next((a for a in assignments if a[:2] == opened), assignments[0])
            pos = (row, col)
            reusing_open = (opened == pos and open_scan is not None)
            if opened is not None and opened != pos:
                self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1)
                if not self.wait_until_appear(assets.PRISON_EDITOR, offset=OFFSET, timeout=4,
                                              skip_first_screenshot=False):
                    return False, False
            if opened != pos and not self._open_seat_picker(row, col, occupied=pos in grid):
                complete = False
                break
            opened = None
            open_scan_arg = open_scan if reusing_open else None
            open_scan = None
            picked = None
            if open_scan_arg is not None:
                scan_page, cur_cards = open_scan_arg
                # 仅在首次扫描翻过多页（scan_page > 0）且目标恰好就在当前停驻页时直接复用，
                # 避免大列表无谓重头再扫 6 页；单页列表走原路径以保留实时刷新/容错语义。
                direct = (
                    next((c for c in cur_cards if _card_matches_candidate(c, candidate)), None)
                    if scan_page > 0 else None
                )
                if direct is not None and self._confirm_single_seat(direct['area'], direct['button']):
                    picked = direct
            if picked is None:
                picked = self._pick_single_seat_candidate(candidate, role, remaining, used)
            if not picked:
                complete = False
                # A partial pass cannot rule out a whole trait. Defer only this target.
                if candidate in remaining:
                    remaining.remove(candidate)
                if pos in grid:
                    kept[pos] = grid[pos]
                else:
                    blocked.add(pos)
                continue
            placed += 1
            grid[pos] = kept[pos] = dict(picked, busy=False, is_leader=False)
            if hasattr(self.device, 'click_record_clear'):
                self.device.click_record_clear()
            if len(picked.get('id', '')) == 6:
                used.add(picked['id'])
            match = next((c for c in remaining if c['key'] == picked['key'] and c['trait'] == picked['trait']), None)
            if match is None:
                match = next((c for c in remaining if _card_matches_candidate(c, picked)), None)
            if match is not None:
                remaining.remove(match)
            else:
                complete = False

        if opened is not None and self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
            self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1)
            if not self.wait_until_appear(assets.PRISON_EDITOR, offset=OFFSET, timeout=4, skip_first_screenshot=False):
                complete = False
        if complete and not any(is_good_trait(c['trait']) for c in remaining):
            self._picker_no_good_traits = True
            if not remaining:
                self._picker_exhausted_mfg = True
                logger.info('未分配可用囚犯已耗尽（已派 %d），本轮后续车间跳过选人', placed)
        # 180 满员触发 6 页扫描上限时，虽然不能断言“未分配囚犯已耗尽”（complete 仍保持 False），
        # 但如果本车间所有工位均已有效填满且无残留违规，仍可视作“本车间编排完成”以写入当日缓存。
        final_viol = grid_violations(grid)
        arranged_ok = complete or (
            scan_scrolled is not None
            and len(grid) >= target
            and not final_viol['lazy_cells']
            and not final_viol['removable']
        )
        return bool(placed), arranged_ok

    def staff_and_arrange_workshop(self, target=18, workshop_role='剪'):
        if not self._open_workshop_editor():
            return False
        changed = False
        complete = True
        leader_pref, rearrange = self._workshop_staff_options()
        exhausted = bool(getattr(self, '_picker_exhausted_mfg', False))
        grid = {}
        top_leader = ''
        if exhausted:
            top_text = EDITOR_LEADER_TOP.ocr(self.device.image).replace(' ', '')
            top_leader = '' if '未设置' in top_text else parse_leader_job(top_text)
            pref_job = LEADER_ROLE_MAP.get(leader_pref, '')
            if leader_pref == 'none' or (top_leader and (not pref_job or top_leader == pref_job)):
                complete = False
                logger.info('未分配可用囚犯已耗尽且车间组长已就绪，跳过扫描与重排')
            else:
                self._editor_locked_cells = set()
                grid, top_leader = self.read_workshop_grid()
        else:
            self._editor_locked_cells = set()
            grid, top_leader = self.read_workshop_grid()
            locked_cells = getattr(self, '_editor_locked_cells', set())
            effective_target = min(target, 18 - len(locked_cells))
            violations = grid_violations(grid)
            removable = set(violations['removable']) if rearrange else set()
            kept_cells = {pos: cell for pos, cell in grid.items() if pos not in removable}

            slots_to_fill = [
                (r, c, (r, c) in grid)
                for r in range(3) for c in range(6)
                if (r, c) not in kept_cells and (r, c) not in locked_cells
            ]
            only_bad_adjacent = bool(removable) and not violations['lazy_cells'] and len(grid) >= effective_target
            skip_for_no_good = only_bad_adjacent and getattr(self, '_picker_no_good_traits', False)
            if slots_to_fill and (len(kept_cells) < effective_target or removable) and not skip_for_no_good:
                first_r, first_c, first_occ = slots_to_fill[0]
                if self._open_seat_picker(first_r, first_c, occupied=first_occ):
                    changed, complete = self._fill_workshop_seats(
                        grid, kept_cells, locked_cells, effective_target, workshop_role, leader_pref, (first_r, first_c),
                    )
                else:
                    complete = False

        leader_changed = self.ensure_workshop_leader(grid, top_leader, preference=leader_pref)
        complete = complete and leader_changed is not None
        changed = changed or leader_changed

        if changed:
            self.interval_clear(assets.PRISON_TEAM_APPLY)
            if (self.appear_then_click(assets.PRISON_TEAM_APPLY, offset=OFFSET, interval=2)
                    and self.wait_until_still((435, 326, 841, 391), timeout=3, skip_first_screenshot=False)):
                logger.info('车间编组调整已应用（在岗 %d 人）', len(grid))
            else:
                complete = False

        if self.appear(assets.PRISON_EDITOR, offset=OFFSET) or self._unlock_area_modal(self.device.image):
            if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                self.interval_clear(assets.OP_BACK)
                self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1.5)
            for _ in self.loop(skip_first=False, timeout=4):
                if self.ui_page_appear(page_resonance_prison_workshop, offset=OFFSET):
                    return complete
                if self._unlock_area_modal(self.device.image):
                    complete = False
                    self.device.click(prison_button('PRISON_UNLOCK_CANCEL', (200, 535, 440, 580)))
                elif self._unsaved_editor_modal(self.device.image):
                    complete = False
                    self.device.click(prison_button('PRISON_EDITOR_DISCARD', (200, 468, 430, 502)))
                elif self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                    self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1.5)
        self.ui_ensure(page_resonance_prison_workshop, skip_first_screenshot=False)
        return False

    def staff_empty_workshop(self, target=18, workshop_role='剪'):
        return self.staff_and_arrange_workshop(target=target, workshop_role=workshop_role)

    def _staff_workshop_if_needed(self, index, workshop_role):
        state = self._get_prison_state()
        leader_pref, rearrange = self._workshop_staff_options()
        residents = getattr(self, '_staff_residents', None)
        snapshot = {
            'day': prisoner_maintenance_day(),
            'residents': list(residents) if residents is not None else None,
            'role': workshop_role,
            'leader_pref': leader_pref,
            'rearrange': rearrange,
            'level': getattr(self, '_staff_level', None),
        }
        key = str(index)
        arranged = state.get('staff_arranged', {})
        if snapshot['residents'] is not None and snapshot['level'] is not None and arranged.get(key) == snapshot:
            logger.info('生产车间 %d 复用当日编排', index + 1)
            return
        if arranged.pop(key, None) is not None:
            self._prison_state_dirty = True
            self._save_prison_state()
        complete = self.staff_empty_workshop(workshop_role=workshop_role)
        if not self._consume_prison_breakout() and complete and snapshot['level'] is not None:
            state.setdefault('staff_arranged', {})[key] = snapshot
            self._prison_state_dirty = True
            self._save_prison_state()

    def _selected_workers(self, image):
        text = SELECTED.ocr([cv2.resize(image[484:516, 1002:1062], None, fx=2, fy=2)], direct_ocr=True)[0]
        return prison_fraction(text)

    def choose_idle_workers(self, limit=None):
        selected = []
        idle_buttons = []
        image = self.device.image
        for row in range(3):
            for col in range(6):
                x, y = 41 + 200 * col, 98 + 120 * row
                card = image[y:y + 116, x:x + 193]
                if _is_locked_workshop_card(card):
                    continue
                empty, _ = assets.TEMPLATE_PRISON_MACHINE_EMPTY.match_result(card[40:93, :109])
                if empty >= 0.87:
                    continue
                badge = card[88:115, 102:191]
                button = prison_button(f'PRISON_IDLE_WORKER_{row}_{col}', (x + 30, y + 31, x + 79, y + 76))
                yellow = ((badge[:, :, 0] > 200) & (badge[:, :, 1] > 140) & (badge[:, :, 2] < 60)).mean()
                if yellow >= 0.30:
                    selected.append(button)
                elif not _is_busy_production_card(card):
                    idle_buttons.append(button)
        before = self._selected_workers(image)
        if before is None or before[0] != len(selected):
            return []
        total_available = len(selected) + len(idle_buttons)
        target = total_available if limit is None else min(limit, total_available)
        if not self._trim_selected_workers(selected, target):
            return []
        for button in idle_buttons:
            if len(selected) >= target:
                break
            if self.appear(assets.PRISON_PRODUCTION, offset=OFFSET):
                self.device.click(button)
                target_count = len(selected) + 1
                for _ in self.loop(skip_first=False, timeout=2):
                    checked = self._selected_workers(self.device.image)
                    if checked and checked[0] == target_count:
                        selected.append(button)
                        break
        after = self._selected_workers(self.device.image)
        return selected if after and after[0] == len(selected) else []

    def choose_idle_worker(self):
        return bool(self.choose_idle_workers(limit=1))

    def select_recipe(self, preferred):
        self.interval_clear(assets.PRISON_EXPAND)
        self.interval_clear(assets.PRISON_FOLD)
        opened = False
        for _ in self.loop(skip_first=False, timeout=6):
            if self.appear(assets.PRISON_FOLD, offset=OFFSET):
                opened = True
                break
            if self.appear_then_click(assets.PRISON_EXPAND, offset=OFFSET, interval=2):
                continue
        if not opened:
            return None

        recipes = {}
        scanned_owned = set()
        saw_locked = False
        scanned_all_pages = False

        def _top_card_unlocked(img):
            return (img is not None and getattr(img, 'shape', (0, 0))[0] >= 206
                    and float(img[193:206, 30:99].mean()) > 140.0)

        def _scroll_drawer(direction):
            if not (hasattr(self.device, 'swipe') and self.appear(assets.PRISON_FOLD, offset=OFFSET)):
                return False
            before = self.device.image
            snap = before[190:670:8, 25:1255:8].copy() if (before is not None and before.shape[0] >= 670) else None
            if direction == 'up':
                self.device.swipe((1045, 222), (1045, 634), duration=0.45, name='PRISON_RECIPE_SCROLL_TOP')
            else:
                self.device.swipe((1045, 634), (1045, 222), duration=0.45, name='PRISON_RECIPE_SCROLL')
            self.wait_until_still((25, 190, 1255, 312), timeout=4, skip_first_screenshot=False)
            after = self.device.image
            if snap is not None and after is not None and after.shape[0] >= 670:
                after_snap = after[190:670:8, 25:1255:8]
                if after_snap.shape == snap.shape and float(cv2.absdiff(snap, after_snap).mean()) < 2.0:
                    return False
            return True

        def _scan_and_pick(complete_hint=False):
            nonlocal saw_locked
            image = self.device.image
            candidates = []
            for row in range(3):
                for col in range(7):
                    x, y = 24 + 179 * col, 189 + 173 * row
                    card = image[y:y + 162, x:x + 160]
                    lock, _ = assets.TEMPLATE_PRISON_RECIPE_LOCK.match_result(card[69:112, 20:142])
                    if lock >= 0.86:
                        saw_locked = True
                    elif card[4:17, 6:75].mean() > 140:
                        candidates.append((x, y, card[134:160, :116]))
            if candidates:
                labels = RECIPE_LABELS.ocr([card for _, _, card in candidates], direct_ocr=True)
                for (x, y, _), text in zip(candidates, labels):
                    known_name = match_recipe_label(text, ALL_KNOWN_RECIPES)
                    if known_name:
                        scanned_owned.add(known_name)
                    name = known_name if known_name in preferred else None
                    if name:
                        recipes[name] = prison_button('PRISON_RECIPE', (x + 36, y + 34, x + 114, y + 108))
            button = next((recipes[name] for name in preferred if name in recipes), None)
            if button and self.appear(assets.PRISON_FOLD, offset=OFFSET):
                if scanned_owned and getattr(self, '_prison_state', None) is not None:
                    if record_owned_recipes(self._get_prison_state(), scanned_owned,
                                            complete=(saw_locked or complete_hint)):
                        self._prison_state_dirty = True
                recipe = next(name for name in preferred if recipes.get(name) is button)
                self.device.click(button)
                self.device.screenshot()
                self.interval_clear(assets.PRISON_FOLD)
                for _ in self.loop(skip_first=False, timeout=6):
                    if self.appear(assets.PRISON_EXPAND, offset=OFFSET):
                        self.wait_until_still((1130, 560, 1235, 615), timeout=1.0, skip_first_screenshot=False)
                        return recipe, len(candidates)
                    if self.appear_then_click(assets.PRISON_FOLD, offset=OFFSET, interval=2):
                        continue
                return None, len(candidates)
            return '', len(candidates)

        scrolled_to_top = False
        if not _top_card_unlocked(self.device.image):
            scrolled_to_top = True
            for _ in range(3):
                if not _scroll_drawer('up'):
                    break

        for page_idx in range(3):
            picked, cand_count = _scan_and_pick(complete_hint=(page_idx == 2))
            if picked != '':
                return picked
            if saw_locked or cand_count == 0:
                if not scrolled_to_top and page_idx == 0:
                    scrolled_to_top = True
                    rewound = False
                    for _ in range(3):
                        if not _scroll_drawer('up'):
                            break
                        rewound = True
                    if rewound:
                        picked2, _ = _scan_and_pick(complete_hint=True)
                        if picked2 != '':
                            return picked2
                if saw_locked:
                    scanned_all_pages = True
                break
            if page_idx == 2:
                scanned_all_pages = True
                break
            if not _scroll_drawer('down'):
                # 抽屉打开时若已停在第 2 页末尾，向下滚不动且未触顶，向回滚到顶部再补扫一轮。
                if not scrolled_to_top:
                    scrolled_to_top = True
                    rewound = False
                    for _ in range(3):
                        if not _scroll_drawer('up'):
                            break
                        rewound = True
                    if rewound:
                        picked2, _ = _scan_and_pick(complete_hint=True)
                        if picked2 != '':
                            return picked2
                break

        if scanned_owned and getattr(self, '_prison_state', None) is not None:
            if record_owned_recipes(self._get_prison_state(), scanned_owned,
                                    complete=(saw_locked or scanned_all_pages)):
                self._prison_state_dirty = True
        self.interval_clear(assets.PRISON_FOLD)
        for _ in self.loop(skip_first=False, timeout=4):
            if self.appear(assets.PRISON_EXPAND, offset=OFFSET):
                break
            if self.appear_then_click(assets.PRISON_FOLD, offset=OFFSET, interval=2):
                continue
        return None

    def _observe_batch_stock(self, recipe, materials):
        inputs = RECIPE_INPUTS.get(recipe, ())
        if not inputs or len(inputs) != len(materials):
            return None
        known = getattr(self, '_known_stock', None)
        stock = {}
        for item, pair in zip(inputs, materials):
            if not pair or pair[1] <= 0:
                continue
            have = int(pair[0])
            # 防 MATERIAL OCR 偶发丢首位数字（如 106/22 读成 06/22）把已知高位库存覆写为低值。
            prev = known.get(item) if isinstance(known, dict) else None
            if (isinstance(prev, int) and prev >= 100 and 0 < have < prev
                    and str(prev).endswith(f'{have:02d}')):
                continue
            stock[item] = have
        if known is not None:
            known.update(stock)
        stock = {item: count for item, count in stock.items() if item in RAW_MATERIALS}
        if stock:
            record_raw_stock(self._get_prison_state(), stock)
            self._prison_state_dirty = True
            self._save_prison_state()
        if all(pair and pair[1] > 0 for pair in materials):
            return {item: pair[1] for item, pair in zip(inputs, materials) if item in RAW_MATERIALS}
        return None

    def _record_batch_materials(self, recipe, materials, output=None):
        """Record missing ingredients, live stock observations, and dynamic IO ratios."""
        abundant = getattr(self, '_abundant_materials', None)
        if abundant is None:
            abundant = set()
            self._abundant_materials = abundant
        needs = getattr(self, '_material_needs', None)
        if needs is None:
            needs = {}
            self._material_needs = needs
        known_stock = getattr(self, '_known_stock', None)
        ratios = getattr(self, '_recipe_ratios', None)
        inputs = RECIPE_INPUTS.get(recipe, ())
        self._observe_batch_stock(recipe, materials)
        if recipe not in RECIPE_IO_RATIOS and isinstance(ratios, dict) and output and output > 0 and len(materials) == len(inputs):
            if all(pair and pair[1] > 0 for pair in materials):
                ratios[recipe] = (tuple(int(pair[1]) for pair in materials), int(output))
        deficits = material_deficits(recipe, materials)
        for material, amount in deficits.items():
            needs[material] = max(amount, needs.get(material, 0))
            abundant.discard(material)
        for ingredient, pair in zip(inputs, materials):
            if not pair:
                continue
            if isinstance(known_stock, dict):
                known_stock[ingredient] = max(0, int(pair[0]))
            if ingredient not in deficits and pair[1] > 0 and (
                    pair[0] >= pair[1] or (ingredient in RECIPE_INPUTS and pair[0] >= max(60, pair[1]))):
                abundant.add(ingredient)
        if deficits and getattr(self, '_raw_start_enabled', False):
            self._reserve_raw_workshop_power(True, getattr(self, '_raw_auto_staff', False))
        return deficits

    def _target_output_for_recipe(self, recipe, warehouse=None):
        """Return bounded target output for `recipe`, or None if unguided."""
        targets = getattr(self, '_recipe_targets', None)
        if getattr(self, '_graduate_mode', False) or targets is None:
            return None
        if recipe in targets:
            return max(0, int(targets[recipe] or 0))
        if recipe in getattr(self, '_abundant_materials', ()):
            return 0
        stock = getattr(self, '_known_stock', {}).get(recipe, 0)
        pending = in_flight_recipe_output(self._get_prison_state()).get(recipe, 0)
        target = max(0, 60 - stock - pending)
        if warehouse and len(warehouse) >= 2 and warehouse[1] > 0:
            cap_65 = int(warehouse[1] * 0.65)
            room = max(0, cap_65 - int(warehouse[0]) - int(getattr(self, '_planned_product', 0) or 0))
            return min(target, room)
        return target

    def _reprioritize_preferred(self, remaining, deficits, unbuildable, abundant, order_only):
        """Promote genuinely missing craftable intermediates and demote confirmed-abundant non-order ones."""
        state = self._get_prison_state() if getattr(self, '_prison_state', None) is not None else {}
        in_flight_out = in_flight_recipe_output(state) if state else {}
        needs = getattr(self, '_material_needs', {}) or {}
        rem_demands = getattr(self, '_current_remaining_demands', {}) or {}
        head = []
        mid = []
        tail = []
        for dep in deficits:
            if (dep in RECIPE_INPUTS and dep not in unbuildable and dep not in head
                    and (order_only or dep in remaining)
                    and int(in_flight_out.get(dep, 0) or 0) < int(needs.get(dep, 0) or 0)):
                head.append(dep)
        for name in remaining:
            if name in head or name in unbuildable:
                continue
            if name in abundant and name not in rem_demands and name not in deficits:
                if not order_only:
                    tail.append(name)
            else:
                mid.append(name)
        return head + mid + tail

    def start_batch(self, preferred, staff=False, index=0, limit=None):
        self._last_remaining_idle = 0
        self._active_batch_recipe = None
        if not preferred:
            return False
        order_only = bool(getattr(self, '_order_only_production', False))
        abundant = getattr(self, '_abundant_materials', None)
        if abundant is None:
            abundant = set()
            self._abundant_materials = abundant
        unbuildable = getattr(self, '_unbuildable_recipes', None)
        if unbuildable is None:
            unbuildable = set()
            self._unbuildable_recipes = unbuildable
        filtered_pref = [name for name in preferred if name not in unbuildable]
        if (getattr(self, '_recipe_targets', None) is not None
                and not getattr(self, '_graduate_mode', False)):
            wh_cached = getattr(self, '_product_warehouse', None)
            nonzero_pref = [
                name for name in filtered_pref
                if self._target_output_for_recipe(name, warehouse=wh_cached) != 0
            ]
            filtered_pref = nonzero_pref
        if not filtered_pref:
            idle = getattr(self, '_idle_workshops', None)
            if idle is not None:
                idle.add(index)
            return False
        if not self.open_first_workshop(index):
            return False
        self.handle_workshop_medical()
        if self.workshop_collection_button():
            if not self.collect_workshop_products(index):
                return False
            if self.workshop_collection_button() is not None:
                return False
        self._consume_prison_breakout()
        if staff:
            self._staff_workshop_if_needed(index, workshop_role_for_recipes(filtered_pref))
        entered_prod = False
        overflowed = False
        prod_timer = Timer(1.5)
        for _ in self.loop(skip_first=False, timeout=8):
            if self.ui_page_appear(page_resonance_prison_production, offset=OFFSET):
                entered_prod = True
                break
            if self.appear_then_click(assets.PRISON_OVERFLOW, offset=OFFSET, interval=2):
                overflowed = True
                continue
            if self.ui_page_appear(page_resonance_prison_workshop, offset=OFFSET):
                if overflowed or self.workshop_collection_button() is not None:
                    return False
                if prod_timer.reached():
                    prod_btn = self.workshop_production_button()
                    if prod_btn is not None:
                        self.device.click(prod_btn)
                        prod_timer.reset()
                        continue
                    if self.appear_then_click(assets.PRISON_PRODUCE_ACTIVE, offset=OFFSET, interval=2):
                        prod_timer.reset()
                        continue
        if not entered_prod:
            return False
        for _ in self.loop(skip_first=True, timeout=3):
            if self._selected_workers(self.device.image) is not None:
                break
        all_idle = self.choose_idle_workers(limit=limit)
        if not all_idle:
            # 刚进生产页时工人卡片还在淡入（2026-12-20 03:58 5号车间：0.8 秒时
            # 卡片还没画出来，闲置工人模板一个都匹配不上，直接当成没人可用跳过）。
            # 空结果再等一小段重试，确认真的没有可派工人才放弃。
            for _ in self.loop(skip_first=False, timeout=2):
                all_idle = self.choose_idle_workers(limit=limit)
                if all_idle:
                    break
        if not all_idle:
            idle = getattr(self, '_idle_workshops', None)
            if isinstance(idle, set):
                idle.discard(int(index))
            logger.info('没有可用的空闲囚犯，%d号生产车间跳过排产', index + 1)
            return False
        duration_setting = (getattr(self.config, 'ResonancePrison_BatchDuration', 'auto')
                            if hasattr(self, 'config') else 'short')
        target_tier = choose_batch_duration_tier(duration_setting, graduate=getattr(self, '_graduate_mode', False))
        tier_chain = ('long', 'medium', 'short')[('long', 'medium', 'short').index(target_tier):]
        selected_workers = list(all_idle)
        chosen_recipe = None
        chosen_tier = 'short'
        fallback_recipes = []
        active_preferred = list(filtered_pref)
        using_fallback = False
        for attempt in range(8):
            if fallback_recipes and (not active_preferred or attempt == 3):
                active_preferred = [name for name in fallback_recipes if name not in unbuildable]
                fallback_recipes = []
                using_fallback = True
            if not active_preferred:
                chosen_recipe = None
                break
            if attempt > 0 and len(selected_workers) < len(all_idle):
                for button in all_idle[len(selected_workers):]:
                    if self.appear(assets.PRISON_PRODUCTION, offset=OFFSET):
                        self.device.click(button)
                        target_count = len(selected_workers) + 1
                        for _ in self.loop(skip_first=False, timeout=2):
                            checked = self._selected_workers(self.device.image)
                            if checked and checked[0] == target_count:
                                selected_workers.append(button)
                                break
            selected = self._select_batch_recipe(tuple(active_preferred))
            if not selected:
                if fallback_recipes:
                    active_preferred = [name for name in fallback_recipes if name not in unbuildable]
                    fallback_recipes = []
                    using_fallback = True
                    continue
                chosen_recipe = None
                break
            self._active_batch_recipe = selected
            has_targets = (
                getattr(self, '_recipe_targets', None) is not None
                and not getattr(self, '_graduate_mode', False)
            )
            target_out = None
            if has_targets:
                wh_now = prison_fraction(PRODUCT_WAREHOUSE.ocr(self.device.image))
                if wh_now:
                    self._product_warehouse = wh_now
                target_out = self._target_output_for_recipe(
                    selected, warehouse=wh_now or getattr(self, '_product_warehouse', None),
                )
                if target_out == 0:
                    remaining = [name for name in active_preferred if name != selected]
                    active_preferred = self._reprioritize_preferred(
                        remaining, {}, unbuildable, abundant, order_only,
                    )
                    continue
            chosen_recipe = selected
            matched = False
            for tier in tier_chain:
                if self._select_duration_tier(tier):
                    if target_out is not None and target_out > 0:
                        pre_mats = self.batch_materials()
                        if any(pair is not None and pair[1] > 0 and pair[0] == 0 for pair in pre_mats):
                            break
                        cur_out = prison_number(OUTPUT.ocr(self.device.image))
                        need_w = workers_for_target_output(len(selected_workers), cur_out, target_out)
                        if 0 < need_w < len(selected_workers):
                            if not self._trim_selected_workers(selected_workers, need_w):
                                return False
                    if self.verify_batch():
                        chosen_tier = tier
                        matched = True
                        break
            if not matched:
                short_verified = self._select_duration_tier('short')
                materials = self.batch_materials()
                image = self.device.image
                warehouse = prison_fraction(PRODUCT_WAREHOUSE.ocr(image))
                if warehouse:
                    self._product_warehouse = warehouse
                output = prison_number(OUTPUT.ocr(image))
                free_wh = (max(0, warehouse[1] - warehouse[0] - getattr(self, '_planned_product', 0))
                           if warehouse else None)
                power = _read_power(image)
                batch_power = prison_number(BATCH_POWER.ocr(image))
                reserve = getattr(self, '_raw_power_reserve', 0)
                base_used = max(0, power[0] - (batch_power or 0)) if power else None
                free_pwr = max(0, power[1] - base_used - reserve) if power else None
                if free_pwr is not None and batch_power and batch_power > 0:
                    pwr_feasible = max_feasible_workers(
                        len(selected_workers), [], None, None,
                        batch_power=batch_power, free_power=free_pwr,
                    )
                    if pwr_feasible <= 0:
                        self._record_batch_materials(selected, materials, output=output)
                        self._power_blocked = True
                        logger.info('剩余电力不足，暂停后续车间排产')
                        return False
                net_out = batch_net_warehouse_delta(selected, output, materials)
                feasible = max_feasible_workers(
                    len(selected_workers), materials,
                    net_out if (net_out is not None and net_out > 0) else None,
                    free_wh, batch_power=batch_power, free_power=free_pwr,
                )
                target_cap = (
                    workers_for_target_output(len(selected_workers), output, target_out)
                    if (target_out and output) else len(selected_workers)
                )
                desired = min(feasible, target_cap)
                if feasible <= 0:
                    deficits = self._record_batch_materials(selected, materials, output=output)
                    if deficits and short_verified:
                        count = self._selected_workers(image)
                        unit_inputs, _ = RECIPE_IO_RATIOS.get(selected, ((), 0))
                        # Only shortage below a verified one-worker cost is shared across workshops.
                        if (count and count[0] == len(selected_workers)
                                and (any(have == 0 for have, _ in materials)
                                     or any(have < unit and need == unit * count[0]
                                            for (have, need), unit in zip(materials, unit_inputs)))):
                            unbuildable.add(selected)
                            selected_inputs = RECIPE_INPUTS.get(selected, ())
                            for ing, (have, need), unit in zip(
                                selected_inputs, materials, unit_inputs or (0,) * len(materials),
                            ):
                                if have == 0 or (unit > 0 and have < unit and need == unit * count[0]):
                                    for other, other_inputs in RECIPE_INPUTS.items():
                                        if ing not in other_inputs:
                                            continue
                                        other_units = RECIPE_IO_RATIOS.get(other, ((), 0))[0]
                                        pos = other_inputs.index(ing)
                                        req_unit = other_units[pos] if pos < len(other_units) else 1
                                        if have < req_unit:
                                            unbuildable.add(other)
                            logger.info('共享库存不足，补料前暂缓生产 %s', selected)
                    chosen_tier = 'short'
                elif (not using_fallback and feasible * 2 < target_cap
                      and attempt < 2 and len(active_preferred) > 1):
                    deficits = self._record_batch_materials(selected, materials, output=output)
                    remaining = [name for name in active_preferred if name != selected]
                    active_preferred = self._reprioritize_preferred(
                        remaining, deficits, unbuildable, abundant, order_only,
                    )
                    fallback_recipes.append(selected)
                    continue
                else:
                    if 0 < desired < len(selected_workers):
                        if not self._trim_selected_workers(selected_workers, desired):
                            return False
                    for _ in range(2):
                        if len(selected_workers) <= 1 or self.verify_batch():
                            break
                        trim_mats = self.batch_materials()
                        if any(pair is not None and pair[1] > 0 and pair[0] * len(selected_workers) < pair[1]
                               for pair in trim_mats):
                            break
                        if not self._trim_selected_workers(selected_workers, len(selected_workers) - 1):
                            return False
                chosen_tier = 'short'
            count = self._selected_workers(self.device.image)
            if count and count[0] == len(selected_workers) and self.verify_batch():
                break
            last_mats = self.batch_materials()
            last_out = prison_number(OUTPUT.ocr(self.device.image))
            deficits = self._record_batch_materials(selected, last_mats, output=last_out)
            remaining = [name for name in active_preferred if name != selected]
            active_preferred = self._reprioritize_preferred(
                remaining, deficits, unbuildable, abundant, order_only,
            )
        else:
            self._active_batch_recipe = None
            if not getattr(self, '_power_blocked', False):
                self._has_idle_workshop = True
                if isinstance(getattr(self, '_idle_workshops', None), set):
                    self._idle_workshops.add(int(index))
            logger.info('当前原料、电力或成品仓容量不足，暂缓排产')
            return False
        if not chosen_recipe or not self.verify_batch():
            self._active_batch_recipe = None
            if not getattr(self, '_power_blocked', False):
                self._has_idle_workshop = True
                if isinstance(getattr(self, '_idle_workshops', None), set):
                    self._idle_workshops.add(int(index))
            return False
        self._active_batch_recipe = None
        output = prison_number(OUTPUT.ocr(self.device.image)) or 0
        materials = self.batch_materials()
        raw_inputs = self._observe_batch_stock(chosen_recipe, materials)
        submitted = self.appear_then_click(assets.PRISON_PRODUCTION_CONFIRM, offset=OFFSET, interval=3)
        if not submitted:
            return False
        if self.wait_until_appear(assets.PRISON_WORKSHOP_ACTIVE, offset=OFFSET, timeout=8, skip_first_screenshot=False):
            self._planned_product = getattr(self, '_planned_product', 0) + output
            self._last_started_recipe = chosen_recipe
            self._last_started_tier = chosen_tier
            self._last_started_output = output
            self._last_remaining_idle = max(0, len(all_idle) - len(selected_workers))
            inputs = RECIPE_INPUTS.get(chosen_recipe, ())
            if len(inputs) == len(materials):
                for material, pair in zip(inputs, materials):
                    if pair and material in RAW_MATERIALS:
                        self._apply_raw_stock_delta(material, -pair[1])
                    elif pair and material in getattr(self, '_known_stock', {}):
                        self._known_stock[material] = max(0, pair[0] - pair[1])
            self._mark_workshop_started(index, chosen_recipe, output, chosen_tier, raw_inputs=raw_inputs)
            logger.info('整顿中心已安排 %s 名囚犯生产 %s（%s 档）', len(selected_workers), chosen_recipe, chosen_tier)
            return True
        logger.warning('整顿中心排产结果未确认')
        return False

    def _select_duration_tier(self, tier):
        self._batch_tier = tier
        if tier == 'short' and self.appear(assets.PRISON_TWO_HOURS, offset=OFFSET):
            return True
        if _duration_selected(self.device.image, tier):
            return True
        box = DURATION_BOXES.get(tier)
        if box is None:
            return False
        if self.appear(assets.PRISON_PRODUCTION, offset=OFFSET):
            self.device.click(prison_button(f'PRISON_DURATION_{tier.upper()}', box))
            for _ in self.loop(skip_first=False, timeout=2):
                if _duration_selected(self.device.image, tier):
                    return True
                if tier == 'short' and self.appear(assets.PRISON_TWO_HOURS, offset=OFFSET):
                    return True
        return False

    def verify_batch(self, recipe=None):
        image = self.device.image
        tier = getattr(self, '_batch_tier', 'short')
        duration_verified = _duration_selected(image, tier) or (
            tier == 'short' and self.appear(assets.PRISON_TWO_HOURS, offset=OFFSET)
        )
        if not duration_verified:
            return False
        power = _read_power(image)
        warehouse = prison_fraction(PRODUCT_WAREHOUSE.ocr(image))
        if warehouse:
            self._product_warehouse = warehouse
        output = prison_number(OUTPUT.ocr(image))
        planned = getattr(self, '_planned_product', 0)
        if not power or not warehouse or not output:
            return False
        reserve = getattr(self, '_raw_power_reserve', 0)
        if power[0] + reserve > power[1]:
            return False
        materials = self.batch_materials()
        active_recipe = recipe or getattr(self, '_active_batch_recipe', None)
        if active_recipe in RECIPE_INPUTS and len(RECIPE_INPUTS[active_recipe]) > len(materials):
            return False
        net_output = batch_net_warehouse_delta(active_recipe, output, materials) if active_recipe else output
        if net_output is None or net_output > warehouse[1] - warehouse[0] - planned:
            return False
        return affordable_materials(materials)

    def batch_materials(self):
        image = self.device.image
        materials = []
        for x in (779, 874, 967, 1059):
            item = image[554:641, x:min(x + 90, 1110)]
            empty, _ = assets.TEMPLATE_PRISON_NO_MATERIAL.match_result(item)
            if empty < 0.87:
                crop = item[66:83, 2:min(88, item.shape[1])].copy()
                r = crop[:, :, 0].astype(np.int16)
                g = crop[:, :, 1].astype(np.int16)
                b = crop[:, :, 2].astype(np.int16)
                red = (r - g > 60) & (r - b > 60)
                crop[red, 1] = crop[red, 0]
                crop[red, 2] = crop[red, 0]
                materials.append(cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
        counts = MATERIAL.ocr(materials, direct_ocr=True) if materials else []
        return [parse_fraction_text(count) for count in counts]

    def _pan_to_transfer_room(self):
        box = _find_transfer_room_box(self.device.image)
        if box is None and hasattr(self.device, 'swipe') and self.appear(assets.PRISON_CENTER, offset=OFFSET):
            self.device.swipe((1050, 480), (250, 220), duration=0.8, name='PRISON_PAN_TRANSFER')
            self.wait_until_still((520, 540, 750, 580), timeout=2.0, skip_first_screenshot=False)
            box = _find_transfer_room_box(self.device.image)
        if box is None and hasattr(self.device, 'swipe') and self.appear(assets.PRISON_CENTER, offset=OFFSET):
            self.device.swipe((1050, 480), (250, 480), duration=0.8, name='PRISON_PAN_TRANSFER_X')
            self.wait_until_still((520, 540, 750, 580), timeout=2.0, skip_first_screenshot=False)
            box = _find_transfer_room_box(self.device.image)
        return box

    def open_transfer_center(self):
        self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
        if self.appear(assets.PRISON_CENTER, offset=OFFSET):
            target_box = self._pan_to_transfer_room()
            if not target_box:
                logger.warning('整顿中心未定位到转运中心房间，跳过本次转运')
                return False
            room_timer = Timer(2.5).start()
            open_timer = Timer(2.0)
            open_grace = Timer(2.5)
            need_repan = False
            if self.appear(assets.PRISON_CENTER, offset=OFFSET):
                self.device.click(prison_button('PRISON_TRANSFER_ROOM', target_box))
            for _ in self.loop(skip_first=False, timeout=14):
                if self.appear(assets.PRISON_TRANSFER, offset=OFFSET):
                    self.wait_until_still((880, 240, 1275, 480), timeout=2.5, skip_first_screenshot=False)
                    return True
                if _transfer_open_ready(self.device.image):
                    if open_timer.reached() and (
                            self.appear(assets.PRISON_ORDER_ENTRY, offset=OFFSET)
                            or self.appear(assets.PRISON_CENTER, offset=OFFSET)
                    ):
                        self.device.click(prison_button('PRISON_TRANSFER_OPEN', (740, 304, 855, 338)))
                        open_timer.reset()
                        open_grace.reset()
                        room_timer.reset()
                elif not (self.appear(assets.PRISON_CENTER, offset=OFFSET)
                          or self.appear(assets.PRISON_ORDER_ENTRY, offset=OFFSET)):
                    if open_grace.reached() and self.appear_then_click(assets.OP_BACK, offset=OFFSET, interval=1.5):
                        need_repan = True
                        room_timer.reset()
                elif room_timer.reached():
                    if self.appear(assets.PRISON_CENTER, offset=OFFSET):
                        found = self._pan_to_transfer_room() if need_repan else _find_transfer_room_box(self.device.image)
                        need_repan = False
                        if found and self.appear(assets.PRISON_CENTER, offset=OFFSET):
                            self.device.click(prison_button('PRISON_TRANSFER_ROOM', found))
                    elif self.appear(assets.PRISON_ORDER_ENTRY, offset=OFFSET):
                        self.device.click(prison_button('PRISON_ROOM_DISMISS', (1100, 220, 1200, 300)))
                        need_repan = True
                    room_timer.reset()
        return False

    def _parse_transfer_routes(self, image):
        routes = {}
        ys = [240 + 40 * i for i in range(6)]
        city_crops = [cv2.resize(image[y:y + 36, 866:1020], None, fx=2, fy=2) for y in ys]
        cap_crops = [
            cv2.resize(_strip_route_cap_icon(image[y:y + 36, 1135:1255]), None, fx=2, fy=2,
                       interpolation=cv2.INTER_CUBIC)
            for y in ys
        ]
        cities = TRANSFER_ROUTE_CITY.ocr(city_crops, direct_ocr=True)
        caps = TRANSFER_ROUTE_CAP.ocr(cap_crops, direct_ocr=True)
        for raw_city, raw_cap in zip(cities, caps):
            city = parse_transfer_city(raw_city)
            cap = prison_fraction(raw_cap)
            if city and cap and cap[1] > 0:
                routes[city] = cap
        idle_fleet = False
        busy_labels = []
        for dy in (0, 152, 304, 456):
            # Locked slots have a dimmed card. Unlocked badges are blue when ready and gold in transit.
            if image[84 + dy:108 + dy, 200:252].mean() <= 180:
                continue
            red, _, blue = image[85 + dy:115 + dy, 85:110].mean(axis=(0, 1))
            if blue - red > 80:
                idle_fleet = True
            elif red - blue > 80 and not assets.PRISON_FLEET_GOODS.match(
                    image, offset=(-6, dy - 6, 6, dy + 6), similarity=0.9):
                busy_labels.append(cv2.resize(image[132 + dy:156 + dy, 145:293], None, fx=3, fy=3))
        jobs = TRANSFER_FIELD.ocr(busy_labels, direct_ocr=True) if busy_labels else []
        self._prisoner_fleet_busy = len(jobs) != len(busy_labels) or any(
            '囚犯' in job or '货物' not in job for job in jobs)
        return routes, idle_fleet

    def read_transfer_routes(self):
        """Parse unlocked city capacities and check if at least one fleet is ready."""
        routes, idle_fleet = self._parse_transfer_routes(self.device.image)
        if not routes and hasattr(self, 'wait_until_still'):
            self.wait_until_still((880, 240, 1275, 480), timeout=1.5, skip_first_screenshot=False)
            routes, idle_fleet = self._parse_transfer_routes(self.device.image)
        return routes, idle_fleet

    def _wait_prison_release_list(self, before_release=None):
        """Wait for a stable list, confirming a pending release when given its old view."""
        releasing = before_release is not None
        confirm = assets.PRISON_RELEASE_CONFIRM
        confirm_button = assets.PRISON_WEEKLY_ACCEPT_CONFIRM
        modal_settle = Timer(0.5, count=1)
        confirm_retry = Timer(1.5)
        list_settle = Timer(0.5, count=1)
        saw_modal = clicked_confirm = list_visible = False
        stable = None
        x1, y1, x2, y2 = PRISON_RELEASE_VIEW
        for image in self.loop(skip_first=False, timeout=12 if releasing else 4):
            self.device.stuck_record_clear()
            if releasing:
                title_visible = self.appear(confirm, offset=OFFSET, similarity=0.92)
                button_visible = self.appear(confirm_button, offset=OFFSET, similarity=0.92)
                saw_modal = saw_modal or title_visible
                if (title_visible and button_visible and self.appear(confirm, threshold=15)
                        and self.appear(confirm_button, threshold=15)):
                    if modal_settle.start().reached() and confirm_retry.reached():
                        self.device.click(confirm)
                        clicked_confirm = True
                        confirm_retry.reset()
                else:
                    modal_settle.clear()
                if title_visible or button_visible:
                    stable = None
                    list_visible = False
                    continue
            list_visible = (self.appear(assets.PRISON_RELEASE_LIST, offset=OFFSET)
                            and self.appear(assets.PRISON_RELEASE_LIST, threshold=15))
            if list_visible:
                view = image[y1:y2, x1:x2]
                if not releasing or (clicked_confirm and not _same_release_view(view, before_release)):
                    if stable is None or not _same_release_view(view, stable):
                        stable = view.copy()
                        list_settle.reset()
                    elif not releasing or list_settle.reached():
                        return view.copy()
                    continue
            stable = None
        if releasing and saw_modal and not list_visible:
            raise GameStuckError('放生囚犯确认超时，未返回囚犯列表')
        return None

    def _prison_release_on_transfer_page(self):
        return (self.appear(assets.PRISON_TRANSFER, offset=OFFSET)
                and self.appear(assets.PRISON_TRANSFER, threshold=18))

    def _drag_transfer_list(self, start, end, name):
        # Minitouch swipes ignore duration. Hold the drag endpoint to suppress inertia.
        if getattr(self.config, 'Emulator_ControlMethod', '') in ('ADB', 'Hermit'):
            self.device.swipe(start, end, duration=0.7, name=name)
        else:
            self.device.drag(start, end, segments=4, shake=(0, 0), point_random=(0, 0, 0, 0),
                             shake_random=(0, 0, 0, 0), hold_duration=0.25, name=name)

    def release_common_prisoners(self, retry_minutes=15):
        """Return the confirmed release count, or None if the check could not finish."""
        self._prison_release_disabled = False
        if not self._prison_release_on_transfer_page():
            return None
        transport = prisoner_transport_status(self.device.image)
        if transport == 'disabled':
            self._prison_release_disabled = True
            logger.info('囚犯运输按钮为灰色，本轮跳过囚犯筛选')
            return None
        if transport != 'enabled':
            return None
        self.device.click(assets.PRISON_RELEASE_ENTRY)  # alas-lint: allow - verified the white transport button.
        view = self._wait_prison_release_list()
        released = 0
        completed = False
        unchanged_scrolls = 0
        # shortcut: bound one run to 240 actions, raise this if transport lists outgrow one run.
        for _ in range(240):
            if view is None:
                break
            target = find_common_prisoner_release(self.device.image)
            if target is not None:
                logger.info('识别到蓝色囚犯放生按钮 %s', target.button)
                self.device.click(target)  # alas-lint: allow - matched this frame's blue strip and release label.
                view = self._wait_prison_release_list(before_release=view)
                if view is None:
                    if retry_minutes is not None:
                        self.config.task_delay(minute=retry_minutes)
                    raise TaskFailed('未确认放生后的囚犯列表已刷新，已停止囚犯筛选')
                released += 1
                logger.info('已确认放生后列表刷新，本轮累计 %s 名', released)
                unchanged_scrolls = 0
                self.device.click_record_clear()
                continue
            self._drag_transfer_list(
                (TRANSFER_LIST_SCROLL_X, 450), (TRANSFER_LIST_SCROLL_X, 270), name='PRISON_RELEASE_SCROLL'
            )
            next_view = self._wait_prison_release_list()
            if next_view is None:
                view = None
                break
            if _same_release_view(view, next_view):
                unchanged_scrolls += 1
                if unchanged_scrolls >= 2:
                    completed = True
                    break
            else:
                unchanged_scrolls = 0
                self.device.click_record_clear()
            view = next_view
        else:
            logger.warning('囚犯筛选已达到本轮操作上限')

        if view is not None and self.appear(assets.PRISON_RELEASE_LIST, offset=OFFSET):
            self.device.click(assets.PRISON_RELEASE_LIST)
            for _ in self.loop(skip_first=False, timeout=4):
                self.device.stuck_record_clear()
                if self._prison_release_on_transfer_page():
                    break
        if not self._prison_release_on_transfer_page():
            if retry_minutes is not None:
                self.config.task_delay(minute=retry_minutes)
            raise TaskFailed('未确认已返回转运中心，已停止囚犯筛选')
        if not completed:
            logger.warning('未确认囚犯列表已打开或刷新，本轮筛选未完成（已确认放生 %s 名）', released)
            if released:
                if retry_minutes is not None:
                    self.config.task_delay(minute=retry_minutes)
                raise TaskFailed('未完成囚犯筛选，下轮重新核对入住人数')
            return None
        logger.info('转运中心本轮放生蓝色普通囚犯 %s 名', released)
        return released

    def _scroll_transfer_prisoners(self, direction):
        modal = assets.PRISON_RELEASE_LIST
        visible = self.appear(modal, offset=OFFSET, similarity=0.92)
        if not visible:
            logger.warning('转运中心滚动前选人窗口已消失')
            return None
        x1, y1, x2, y2 = PRISON_RELEASE_VIEW
        before = self.device.image.copy()
        fee = before[594:625, 697:796]
        delta = None
        # Drag on the portrait, away from release and select. Retry once on the other column.
        for x in (230, 715):
            self._drag_transfer_list((x, 360 - 72 * direction), (x, 360 + 72 * direction),
                                     name='PRISON_TRANSFER_SCROLL')
            settled = self.wait_until_still(PRISON_RELEASE_VIEW, timeout=4, skip_first_screenshot=False)
            visible = self.appear(modal, offset=OFFSET, similarity=0.92)
            after = self.device.image
            if not settled or not visible:
                break
            if cv2.absdiff(fee, after[594:625, 697:796]).mean() < 1:
                delta = _transfer_scroll_delta(before[y1:y2, x1:x2], after[y1:y2, x1:x2], direction)
                break
            if x != 230:
                break
            y = _transfer_mistap(before, after)
            if y is None:
                break
            logger.warning('转运中心拖动误选，撤销后核对列表和运费')
            self.device.click(prison_button('PRISON_TRANSFER_UNDO', (595, y-8, 611, y+8)))  # alas-lint: allow - one new blue selection on stationary list
            settled = self.wait_until_still(PRISON_RELEASE_VIEW, timeout=4, skip_first_screenshot=False)
            visible = self.appear(modal, offset=OFFSET, similarity=0.92)
            after = self.device.image
            if (not settled or not visible
                    or cv2.absdiff(fee, after[594:625, 697:796]).mean() >= 1
                    or cv2.absdiff(before[y-16:y+16, 575:628], after[y-16:y+16, 575:628]).mean() >= 3
                    or _transfer_scroll_delta(before[y1:y2, x1:x2], after[y1:y2, x1:x2], direction) != 0):
                break
            self.device.click_record_remove('PRISON_TRANSFER_UNDO')
        if delta is not None:
            self.device.click_record_remove('PRISON_TRANSFER_SCROLL')
        else:
            stage = '向上' if direction > 0 else '向下'
            logger.warning('转运中心%s滚动未能核对重叠卡片（列表稳定=%s，选人窗口可见=%s）', stage, settled, visible)
            folder = Path(self.config.SCREEN_SHOT_SAVE_FOLDER) / 'prison_transfer_scroll'
            path = folder / ('%d.png' % (time.time() * 1000))
            try:
                folder.mkdir(parents=True, exist_ok=True)
                save_image(np.vstack((before, after)), path)
                prune_diagnostics(folder, 'screenshot')
                logger.info('已保存转运诊断 %s（上：滚动前，下：滚动后）', path)
            except OSError as exc:
                logger.warning('保存转运滚动诊断失败：%s', exc)
        return delta

    def _transfer_fee(self):
        return prison_number(_ocr_first(TRANSFER_FIELD.ocr(
            [self.device.image[594:625, 697:796]], direct_ocr=True)))

    def _select_transfer_prisoners(self, vacancies):
        initial_fee = self._transfer_fee()
        if initial_fee != 0:
            logger.warning('转运中心未能确认空选，停止选人（初始运费=%s）', initial_fee)
            return None
        # Reopening the list after optional releases can leave it scrolled.
        stationary = 0
        for _ in range(60):
            delta = self._scroll_transfer_prisoners(1)
            if delta is None:
                logger.warning('转运中心回到列表顶部时中止选人')
                return None
            stationary = 0 if delta else stationary + 1
            if stationary == 2:
                break
        else:
            logger.warning('转运中心达到滚动上限，未找到列表顶部')
            return None
        # Read to the bottom before choosing, so a better card offscreen takes priority.
        position = stationary = 0
        candidates = {}
        for _ in range(60):
            for x, y, rank in transfer_prisoner_candidates(self.device.image):
                row = y - position
                if not any((row + offset, x) in candidates
                           for offset in range(-TRANSFER_CARD_Y_TOLERANCE, TRANSFER_CARD_Y_TOLERANCE + 1)):
                    candidates[row, x] = rank
            delta = self._scroll_transfer_prisoners(-1)
            if delta is None:
                logger.warning('转运中心向下扫描中止（已识别 %s 张候选卡）', len(candidates))
                return None
            position += delta
            stationary = 0 if delta else stationary + 1
            if stationary == 2:
                break
        else:
            logger.warning('转运中心达到滚动上限，未找到列表底部（已识别 %s 张候选卡）', len(candidates))
            return None

        selected = fee = 0
        modal = assets.PRISON_RELEASE_LIST
        log_context = '（已验证 %s 名，运费 %s，目标列 %s，预期纵坐标 %s）'
        for row, column in sorted(candidates, key=lambda key: (candidates[key], key))[:vacancies]:
            for _ in range(60):
                y = row + position
                if (TRANSFER_CARD_MIN_Y - TRANSFER_CARD_Y_TOLERANCE
                        <= y <= TRANSFER_CARD_MAX_Y + TRANSFER_CARD_Y_TOLERANCE):
                    visible = transfer_prisoner_candidates(self.device.image)
                    target = next((card_y for x, card_y, rank in visible
                                   if x == column and abs(card_y - y) <= TRANSFER_CARD_Y_TOLERANCE
                                   and rank == candidates[row, column]), None)
                    if target is not None or TRANSFER_CARD_MIN_Y <= y <= TRANSFER_CARD_MAX_Y:
                        break
                delta = self._scroll_transfer_prisoners(1 if y < TRANSFER_CARD_MIN_Y else -1)
                if not delta:
                    logger.warning('转运中心重定位目标卡时滚动失败或已到边缘' + log_context, selected, fee, column, y)
                    return None
                position += delta
            else:
                logger.warning('转运中心重定位目标卡达到滚动上限' + log_context, selected, fee, column, row + position)
                return None
            modal_visible = self.appear(modal, offset=OFFSET, similarity=0.92)
            if target is None or not modal_visible:
                logger.warning('转运中心无法重新核对目标卡（窗口可见=%s，目标特征=%s，可见卡=%s）' + log_context,
                               modal_visible, ADMISSION_TRAITS[candidates[row, column]], visible,
                               selected, fee, column, row + position)
                if modal_visible:
                    # Capture the trait, release template and selection control without the prisoner ID.
                    crop = self.device.image[y - 53:y + 31, column - 320:column + 24]
                    folder = Path(self.config.SCREEN_SHOT_SAVE_FOLDER) / 'prison_transfer_target'
                    path = folder / ('%d.png' % (time.time() * 1000))
                    try:
                        folder.mkdir(parents=True, exist_ok=True)
                        save_image(crop, path)
                        prune_diagnostics(folder, 'screenshot')
                        logger.info('已保存转运目标卡诊断 %s', path)
                    except OSError as exc:
                        logger.warning('保存转运目标卡诊断失败：%s', exc)
                return None
            position = target - row
            box = (column - 9, target - 46, column + 9, target - 28)
            x1, y1, x2, y2 = column - 16, target - 54, column + 16, target - 21
            before = self.device.image[y1:y2, x1:x2].copy()
            self.device.click(prison_button('PRISON_TRANSFER_SELECT_CARD', box))  # alas-lint: allow - matched this card and modal.
            for _ in self.loop(skip_first=False, timeout=3):
                self.device.stuck_record_clear()
                if (self.appear(modal, offset=OFFSET, similarity=0.92)
                        and cv2.absdiff(before, self.device.image[y1:y2, x1:x2]).mean() >= 3):
                    new_fee = self._transfer_fee()
                    if new_fee is not None and new_fee > fee:
                        fee = new_fee
                        selected += 1
                        self.device.click_record_remove('PRISON_TRANSFER_SELECT_CARD')
                        break
            else:
                # An unverified click must never increase the confirmed dispatch count.
                logger.warning('转运中心未确认单卡选中及运费变化，停止选人' + log_context,
                               selected, fee, column, target)
                return None
        logger.info('转运中心选人结束（空位 %s，候选 %s，已验证 %s，运费 %s）',
                    vacancies, len(candidates), selected, fee)
        return selected

    def transport_prisoners_from_city(self, city, residents, idle_fleet):
        """Return True for dispatch, False for no eligible prisoners, or None to retry."""
        if not (city and city != PRISON_CITY and residents and residents[0] < residents[1] and idle_fleet):
            return None
        if getattr(self, '_prisoner_fleet_busy', False):
            logger.info('转运中心仍有囚犯车队在途或车队状态待确认，本轮暂缓运回囚犯')
            return None
        status = prisoner_transport_status(self.device.image)
        if self.appear(assets.PRISON_TRANSFER, offset=OFFSET) and status == 'enabled':
            self.device.click(prison_button('PRISON_TRANSFER_PRISONERS', assets.PRISON_RELEASE_ENTRY.button))
            self.wait_until_still((320, 300, 960, 420), timeout=1.2, skip_first_screenshot=False)
        else:
            if status == 'disabled' and self._prison_release_on_transfer_page():
                logger.info('%s 囚犯运输按钮为灰色，跳过派车', city)
                return False
            logger.warning('%s 未确认囚犯运输入口，暂缓派车', city)
            return None
        toast = _ocr_first(TRANSFER_FIELD.ocr([self.device.image[325:385, 320:960]], direct_ocr=True)).replace(' ', '')
        if any(msg in toast for msg in ('无法', '不在', '暂无')):
            self._last_transfer_toast = toast
            logger.info('转运中心当前无法派发囚犯车队：%s', toast)
            return False if '暂无' in toast and '可运' in toast and '囚' in toast else None
        modal = assets.PRISON_RELEASE_LIST
        modal_visible = self.appear(modal, offset=OFFSET, similarity=0.92)
        if not modal_visible:
            logger.warning('转运中心未进入选人窗口')
            return None
        modal_res = prison_fraction(_ocr_first(TRANSFER_FIELD.ocr([self.device.image[585:616, 355:440]], direct_ocr=True)))
        confirmed = False
        selected = None
        if modal_res and modal_res[0] < modal_res[1]:
            vacancies = modal_res[1] - modal_res[0]
            if modal_res[1] != residents[1]:
                vacancies = min(residents[1] - residents[0], vacancies)
            selected = self._select_transfer_prisoners(vacancies)
        elif modal_res:
            logger.info('转运中心选人窗口显示基地已满（%s/%s）', *modal_res)
        else:
            logger.warning('转运中心未能识别选人窗口的入住人数')
        if selected and self.appear(modal, offset=OFFSET, similarity=0.92):
            self.device.click(prison_button('PRISON_TRANSFER_PRISONERS_CONFIRM', (978, 594, 1110, 625)))
            for _ in self.loop(skip_first=False, timeout=5):
                if self.appear(assets.PRISON_RELEASE_CONFIRM, offset=OFFSET, similarity=0.92):
                    logger.warning('转运中心出现放生确认，取消派发（已验证 %s 名）', selected)
                    if self.appear_then_click(assets.PRISON_WEEKLY_ACCEPT_CANCEL, offset=OFFSET, interval=1.5):
                        self.wait_until_appear(modal, offset=OFFSET, timeout=4, skip_first_screenshot=False)
                    break
                if not confirmed and self.appear(assets.PRISON_WEEKLY_ACCEPT_CONFIRM, offset=OFFSET):
                    confirm_text = _ocr_first(
                        TRANSFER_FIELD.ocr([self.device.image[335:385, 340:940]], direct_ocr=True)
                    ).replace(' ', '')
                    # OCR can misread 名 (for instance as 奖 or %) in the dispatch preview.
                    count = re.search(r'将([0-9]+)\D?囚犯送至云岫桥基地', confirm_text)
                    if '放' in confirm_text or count is None or int(count[1]) != selected:
                        logger.warning('转运中心未能核对派发预览人数，已取消（已验证 %s 名）', selected)
                        if self.appear_then_click(assets.PRISON_WEEKLY_ACCEPT_CANCEL, offset=OFFSET, interval=1.5):
                            self.wait_until_appear(modal, offset=OFFSET, timeout=4, skip_first_screenshot=False)
                        break
                    if self.appear_then_click(assets.PRISON_WEEKLY_ACCEPT_CONFIRM, offset=OFFSET, interval=1.5):
                        confirmed = True
                        continue
                if confirmed and self._prison_release_on_transfer_page():
                    modal_visible = self.appear(modal, offset=OFFSET)
                    if not modal_visible:
                        logger.info('转运中心已派发车队从 %s 运回 %s 名囚犯', city, selected)
                        return True
            else:
                logger.warning('转运中心等待%s超时（已验证 %s 名）', '派发回执' if confirmed else '派发预览', selected)
        elif selected:
            logger.warning('转运中心选人后窗口消失，无法派发（已验证 %s 名）', selected)
        if self.appear(modal, offset=OFFSET):
            self.device.click(modal)
            self.wait_until_still((880, 240, 1265, 480), timeout=1.5, skip_first_screenshot=False)
        if selected == 0 and self._prison_release_on_transfer_page():
            return False
        return None

    def _read_fixed_modal_qty(self, image, expected=None):
        qty = prison_fraction(STORE_AMOUNT.ocr(image))
        if qty is None:
            qty = prison_fraction(WEEKLY_QUANTITY.ocr(image))
        if (expected is not None and qty is not None
                and abs(qty[0] - expected) > max(5, int(qty[1] * 0.05))
                and image is not None and getattr(image, 'shape', (0, 0))[0] >= 401 and image.shape[1] >= 730):
            up = cv2.resize(image[371:401, 550:730], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            qty2 = prison_fraction(_ocr_first(STORE_AMOUNT_2X.ocr([up], direct_ocr=True)))
            if qty2 and qty2[1] == qty[1] and abs(qty2[0] - expected) < abs(qty[0] - expected):
                return qty2
        return qty

    def _pick_transfer_fixed_item(self, reserved, max_qty=None):
        """Select only unreserved excess quantity via the quantitative amount modal."""
        self._last_transfer_picked = 0
        opened = False
        for _ in self.loop(skip_first=False, timeout=2.0):
            if self.appear(assets.PRISON_STORE_AMOUNT, offset=(20, 40)) or self.appear(
                    assets.PRISON_WEEKLY_AMOUNT, offset=(20, 40)):
                opened = True
                break
        if not opened:
            return False
        image = self.device.image
        name = STORE_NAME.ocr(image).replace(' ', '')
        if not name:
            name = RAW_DEPOSIT_TITLE.ocr(image).replace(' ', '')
        qty = self._read_fixed_modal_qty(image)
        keep = (reserved or {}).get(name, 0)
        raw_excess = max(0, qty[1] - keep) if (name and qty) else 0
        excess = min(raw_excess, max(0, int(max_qty))) if max_qty is not None else raw_excess
        if excess > 0:
            if excess == qty[1]:
                max_timer = Timer(0.8)
                for _ in self.loop(skip_first=False, timeout=2.5):
                    qty = self._read_fixed_modal_qty(self.device.image)
                    if qty and qty[0] == excess:
                        break
                    if max_timer.reached() and (self.appear(assets.PRISON_STORE_AMOUNT, offset=(20, 40))
                                                or self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=(20, 40))):
                        self.device.click(prison_button('PRISON_STORE_MAX', (874, 386, 922, 418)))
                        max_timer.reset()
            elif excess != qty[0]:
                slider_x = 507 + round(267 * (excess - 1) / max(1, qty[1] - 1))
                if self.appear(assets.PRISON_STORE_AMOUNT, offset=(20, 40)) or self.appear(
                        assets.PRISON_WEEKLY_AMOUNT, offset=(20, 40)):
                    self.device.click(prison_button('PRISON_STORE_SLIDER', (slider_x - 2, 399, slider_x + 2, 420)))
                    self.wait_until_still((550, 371, 730, 401), timeout=1, skip_first_screenshot=False)
                    qty = self._read_fixed_modal_qty(self.device.image, expected=excess)
                if qty and abs(qty[0] - excess) > 10:
                    if qty[0] > 1:
                        corr_x = round(507 + (slider_x - 507) * (excess - 1) / max(1, qty[0] - 1))
                    else:
                        corr_x = 507 + round(267 * (excess - 1) / max(1, qty[1] - 1))
                    if corr_x == slider_x:
                        corr_x = slider_x + (1 if excess > qty[0] else -1)
                    corr_x = max(507, min(774, corr_x))
                    if self.appear(assets.PRISON_STORE_AMOUNT, offset=(20, 40)) or self.appear(
                            assets.PRISON_WEEKLY_AMOUNT, offset=(20, 40)):
                        self.device.click(prison_button('PRISON_STORE_SLIDER', (corr_x - 2, 399, corr_x + 2, 420)))
                        self.wait_until_still((550, 371, 730, 401), timeout=1, skip_first_screenshot=False)
                        qty = self._read_fixed_modal_qty(self.device.image, expected=excess)
                for _ in range(10):
                    if not qty or qty[0] == excess:
                        break
                    delta = 1 if qty[0] < excess else -1
                    step_btn = (prison_button('PRISON_STORE_PLUS', (812, 386, 852, 418))
                                if delta > 0 else assets.PRISON_STORE_AMOUNT)
                    expected_next = max(1, min(qty[1], qty[0] + delta))
                    if self.appear(assets.PRISON_STORE_AMOUNT, offset=(20, 40)) or self.appear(
                            assets.PRISON_WEEKLY_AMOUNT, offset=(20, 40)):
                        self.device.click(step_btn)
                        self.wait_until_still((550, 371, 730, 401), timeout=0.8, skip_first_screenshot=False)
                        qty = self._read_fixed_modal_qty(self.device.image, expected=expected_next)
                    else:
                        break
            tolerance = max(10, int(excess * 0.05))
            if qty and 0 < qty[0] <= excess and excess - qty[0] <= tolerance:
                picked_amount = int(qty[0])
                for _ in self.loop(skip_first=False, timeout=4):
                    if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                        self._last_transfer_picked = picked_amount
                        return True
                    if self.appear_then_click(assets.PRISON_STORE_CONFIRM, offset=(20, 40), interval=1.5):
                        continue
                    if self.appear_then_click(assets.PRISON_WEEKLY_CONFIRM, offset=(20, 40), interval=1.5):
                        continue
        for _ in self.loop(skip_first=False, timeout=4):
            if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                break
            if self.appear_then_click(assets.PRISON_STORE_CANCEL, offset=(20, 40), interval=1):
                continue
            if self.appear_then_click(assets.PRISON_WEEKLY_CANCEL, offset=(20, 40), interval=1):
                continue
        return False

    def transport_graduate_goods(self, setting, routes, idle_fleet, overflow_mode=False, reserved=None):
        dest = choose_transfer_city(setting, routes, fallback_any=overflow_mode)
        if not dest or not idle_fleet:
            return False
        opened = False
        click_timer = Timer(1.5)
        clicked_goods = False
        stale_toast = getattr(self, '_last_transfer_toast', '')
        self._last_transfer_toast = ''
        stale_grace = Timer(2.2).start() if stale_toast else None
        for _ in self.loop(skip_first=False, timeout=6):
            if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                opened = True
                break
            if clicked_goods and getattr(self.device.image, 'shape', (0, 0))[0] >= 385:
                toast = _ocr_first(TRANSFER_FIELD.ocr([self.device.image[325:385, 320:960]], direct_ocr=True)).replace(' ', '')
                if stale_grace is not None:
                    if not toast:
                        stale_grace = None
                    elif not stale_grace.reached() and (toast == stale_toast or '囚' in toast or toast == '暂无西'):
                        toast = ''
                if any(msg in toast for msg in ('暂无', '无法', '没有', '不足')):
                    logger.info('转运中心当前无法派发货物：%s', toast)
                    return False
            if click_timer.reached() and self.appear(assets.PRISON_TRANSFER, offset=OFFSET):
                self.device.click(prison_button('PRISON_TRANSFER_GOODS', (850, 630, 1005, 665)))
                clicked_goods = True
                click_timer.reset()
        if not opened:
            return False
        selected_city = False
        for page in range(5):
            image = self.device.image
            for y0, y1, is_blue in _find_transfer_modal_city_bands(image):
                crop = cv2.resize(image[y0:min(y1, y0 + 40), 235:435], None, fx=2, fy=2)
                if is_blue:
                    label = _ocr_first(TRANSFER_FIELD.ocr([crop], direct_ocr=True))
                else:
                    label = _ocr_first(TRANSFER_MODAL_CITY_DARK.ocr([crop], direct_ocr=True))
                    if parse_transfer_city(label) != dest:
                        label = _ocr_first(TRANSFER_FIELD.ocr([crop], direct_ocr=True))
                if parse_transfer_city(label) == dest:
                    if not is_blue and self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                        self.device.click(prison_button(f'PRISON_TRANSFER_CITY_{dest}', (240, y0, 470, min(572, y0 + 62))))
                        self.wait_until_still((160, 140, 515, 570), timeout=1.0, skip_first_screenshot=False)
                    selected_city = True
                    break
            if selected_city:
                break
            if page < 4 and self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                before = image[140:570, 160:515].copy()
                if hasattr(self.device, 'drag'):
                    self.device.drag(
                        (320, 460), (320, 260), segments=4, shake=(0, 0),
                        point_random=(0, 0, 0, 0), shake_random=(0, 0, 0, 0),
                        hold_duration=0.15, name='PRISON_TRANSFER_CITY_SCROLL',
                    )
                else:
                    self.device.swipe((320, 460), (320, 260), duration=0.45, name='PRISON_TRANSFER_CITY_SCROLL')
                self.wait_until_still((220, 140, 490, 520), timeout=2.0, skip_first_screenshot=False)
                if float(cv2.absdiff(before, self.device.image[140:570, 160:515]).mean()) < 2.0:
                    break
            else:
                break
        if not selected_city:
            self._clear_prison_overlay()
            return False
        if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
            self.device.click(prison_button('PRISON_TRANSFER_FIN_TAB', (960, 152, 1105, 188)))
            self.wait_until_still((545, 200, 1125, 505), timeout=1.2, skip_first_screenshot=False)
            if (float(self.device.image[152:188, 800:910].mean()) > 180.0
                    and float(self.device.image[152:188, 960:1070].mean()) < 160.0
                    and self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET)):
                self.device.click(prison_button('PRISON_TRANSFER_FIN_TAB', (960, 152, 1105, 188)))
                self.wait_until_still((545, 200, 1125, 505), timeout=1.2, skip_first_screenshot=False)
        if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
            use_fixed = bool(overflow_mode and reserved)
            remaining_budget = None
            if use_fixed:
                dest_cap = (routes or {}).get(dest)
                if dest_cap and len(dest_cap) >= 2 and dest_cap[1] > 0:
                    remaining_budget = max(0, int(dest_cap[1]) - int(dest_cap[0]))
            if not use_fixed:
                self.device.click(prison_button('PRISON_TRANSFER_MAX_RADIO', (676, 168, 700, 190)))
            image = self.device.image
            picked = False
            for row in range(3):
                for col in range(6):
                    if use_fixed and remaining_budget is not None and remaining_budget <= 0:
                        break
                    x, y = 562 + 91 * col, 216 + 92 * row
                    if y + 86 > 500 or float(image[y:y + 86, x:x + 86].std()) < 22.0:
                        continue
                    if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                        self.device.click(
                            prison_button(f'PRISON_TRANSFER_ITEM_{row}_{col}', (x + 12, y + 12, x + 74, y + 74))
                        )
                        if use_fixed:
                            picked_ok = (
                                self._pick_transfer_fixed_item(reserved, max_qty=remaining_budget)
                                if remaining_budget is not None
                                else self._pick_transfer_fixed_item(reserved)
                            )
                            if picked_ok:
                                picked = True
                                if remaining_budget is not None:
                                    remaining_budget = max(
                                        0, remaining_budget - int(getattr(self, '_last_transfer_picked', 0) or 0)
                                    )
                        else:
                            picked = True
                            self.device.screenshot()
                if use_fixed and remaining_budget is not None and remaining_budget <= 0:
                    break
            if picked:
                for _ in self.loop(skip_first=False, timeout=8):
                    if self.appear_then_click(assets.PRISON_WEEKLY_ACCEPT_CONFIRM, offset=OFFSET, interval=1.5):
                        continue
                    if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                        self.appear_then_click(assets.PRISON_TRANSFER_CONFIRM, offset=OFFSET, interval=1)
                        continue
                    if self.appear(assets.PRISON_TRANSFER, offset=OFFSET):
                        if overflow_mode:
                            logger.info('转运中心已派发多余成品前往 %s（成品仓防爆仓）', dest)
                        else:
                            logger.info('转运中心已派发毕业成品前往 %s', dest)
                        return True
        self._clear_prison_overlay()
        return False

    def _build_overflow_reserved(self, weekly=None, daily=None):
        """Combine weekly, daily, and ratio-scaled crafted intermediates for overflow protection."""
        reserved = dict((getattr(self, '_reserved', {}) if weekly is None else weekly) or {})
        if daily is None:
            daily = getattr(self, '_daily_reserved', {}) or {}
        for item, amt in daily.items():
            reserved[item] = reserved.get(item, 0) + max(0, int(amt or 0))
        ratios = getattr(self, '_recipe_ratios', None)
        inter_reqs = {}
        pending = [(item, amt, frozenset()) for item, amt in reserved.items() if amt > 0]
        while pending:
            item, amt, seen = pending.pop()
            if item in seen:
                continue
            for ing, req in recipe_ingredient_need(item, amt, ratios=ratios).items():
                if ing in RECIPE_INPUTS:
                    inter_reqs[ing] = inter_reqs.get(ing, 0) + req
                    pending.append((ing, req, seen | {item}))
        for ing, req in inter_reqs.items():
            reserved[ing] = max(reserved.get(ing, 0), req)
        return reserved

    def _maintain_local_residents(self, residents):
        if residents[0] >= residents[1]:
            return residents
        if self.admit_local_prisoners(residents):
            self._staff_residents = None
            self._invalidate_staff_arrangement()
            self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
            for _ in self.loop(skip_first=False, timeout=3):
                self.device.stuck_record_clear()
                if self.handle_prison_daily_report():
                    continue
                current = prison_fraction(RESIDENTS.ocr(self.device.image))
                if current:
                    self._staff_residents = current
                    return current
        return residents

    def prisoner_transfer_on_cooldown(self, city):
        deadline = self._get_prison_state().get('prisoner_transfer_empty_until', {}).get(city, 0)
        now = time.time()
        if isinstance(deadline, (int, float)) and now < deadline <= now + PRISON_TRANSFER_EMPTY_SECONDS:
            logger.info('%s 囚犯运输冷却中，%d 秒后再检查', city, math.ceil(deadline - now))
            return True
        return False

    def service_prisoner_transfer(self, city, residents, idle_fleet, *, screen, transport, retry_minutes=15):
        # Releasing a waiting prisoner does not free a bed at the base.
        disabled = False
        if screen:
            released = self.release_common_prisoners(retry_minutes=retry_minutes)
            if released is None:
                disabled = getattr(self, '_prison_release_disabled', False)
                if not disabled and not self._prison_release_on_transfer_page():
                    return False
            elif released and transport:
                _, idle_fleet = self.read_transfer_routes()
        if not disabled:
            if not transport:
                return False
            if not idle_fleet:
                logger.info('%s 无空闲转运车队，暂缓运回囚犯', city)
                return False
            result = self.transport_prisoners_from_city(city, residents, idle_fleet)
            if result is not False:
                return result is True
        self._get_prison_state().setdefault('prisoner_transfer_empty_until', {})[city] = (
            time.time() + PRISON_TRANSFER_EMPTY_SECONDS
        )
        self._prison_state_dirty = True
        self._save_prison_state()
        logger.info('%s 本轮未派车，%d 分钟后再检查该站', city, PRISON_TRANSFER_EMPTY_SECONDS // 60)
        return False

    def _run_transfer_center(self, city, residents, need_sell_tx, overflow_sell, sell_setting,
                             early=False):
        check_prisoners = (city and city != PRISON_CITY and residents and residents[0] < residents[1]
                           and not self.prisoner_transfer_on_cooldown(city))
        need_release = check_prisoners and getattr(self.config, 'ResonancePrison_PrisonerFilter', 'none') == 'blue'
        need_prisoner_tx = check_prisoners and getattr(self.config, 'ResonancePrison_TransportPrisoners', True)
        if not (need_release or need_prisoner_tx or need_sell_tx):
            return residents, False
        if not self.open_transfer_center():
            logger.warning('%s 未能打开转运中心', city)
            return residents, False

        routes, idle_fleet = self.read_transfer_routes() if need_prisoner_tx or need_sell_tx else ({}, False)
        prisoner_sent = False
        if need_release or need_prisoner_tx:
            prisoner_sent = self.service_prisoner_transfer(
                city, residents, idle_fleet, screen=need_release, transport=need_prisoner_tx,
            )
        overflow_cleared = False
        if need_sell_tx:
            if prisoner_sent or not routes:
                if hasattr(self.device, 'screenshot'):
                    self.device.screenshot()
                routes, idle_fleet = self.read_transfer_routes()
            if overflow_sell:
                # shortcut: early overflow uses the last observed orders until live delivery can run.
                orders = cached_order_reserves(self._get_prison_state()) if early else ()
                overflow_cleared = bool(self.transport_graduate_goods(
                    sell_setting, routes, idle_fleet,
                    overflow_mode=True, reserved=self._build_overflow_reserved(*orders),
                ))
            else:
                self.transport_graduate_goods(sell_setting, routes, idle_fleet)
        return residents, overflow_cleared

    def _reserve_raw_workshop_power(self, enabled, staff):
        observed = getattr(self, '_raw_workers_seen', {})
        workers = {cat: (maximum if staff else filled) for cat, (filled, maximum) in observed.items()}
        self._raw_power_reserve = raw_power_reserve_for_needs(
            self._material_needs, start_raw_enabled=enabled, workers=workers,
            stock=getattr(self, '_known_stock', None), storage=getattr(self, '_raw_warehouse', None),
            active_materials=getattr(self, '_active_raw_materials', None),
            unit_power=getattr(self, '_live_raw_unit_power', None),
            active_workers={cat: filled for cat, (filled, _) in observed.items()},
        )

    def _order_material_supply(self, demands, in_flight):
        """Order deficits already use reserved stock. Only the excess can feed other recipes."""
        stock = remaining_order_deficits(self._known_stock, getattr(self, '_reserved', {}))
        stock = remaining_order_deficits(stock, getattr(self, '_daily_reserved', {}))
        return stock, remaining_order_deficits(in_flight, demands)

    def _schedule_workshops(self, indices, preferred, demands, auto_staff, start_raw_cfg,
                            order_only, graduate, scheduled_recipes):
        """Schedule up to 3 concurrent batches per workshop whenever idle prisoners remain."""
        started = False
        started_tiers = []
        for index in indices:
            for batch_slot in range(3):
                state = self._get_prison_state()
                in_flight_out = in_flight_recipe_output(state)
                in_flight_cnt = in_flight_recipe_counts(state)
                for rec in scheduled_recipes:
                    if rec not in in_flight_cnt:
                        in_flight_cnt[rec] = in_flight_cnt.get(rec, 0) + 1
                rem_demands = remaining_order_deficits(demands, in_flight_out)
                stock, spare = self._order_material_supply(demands, in_flight_out)
                inter_deficits = compute_intermediate_deficits(
                    rem_demands, in_flight_output=spare, known_stock=stock, ratios=self._recipe_ratios,
                )
                self._current_remaining_demands = rem_demands
                targets = dict(rem_demands)
                for dep, amt in inter_deficits.items():
                    targets[dep] = targets.get(dep, 0) + amt
                self._recipe_targets = targets
                wh_for_check = (getattr(self, '_product_warehouse', None)
                                or (state.get('summary') or {}).get('product_warehouse'))
                allow_fallback = (not order_only) and (
                    graduate or not product_warehouse_crowded(wh_for_check, self._planned_product)
                )
                storage = getattr(self, '_raw_warehouse', None)
                owned = get_owned_recipes(state) | {'牛仔布'}
                balance_recipes = tuple(name for name in RECIPE_INPUTS
                                        if name in owned and name not in preferred and recipe_raw_pressure(
                                            name, 60, self._known_stock, storage, self._recipe_ratios, in_flight_out,
                                        )[0] > 0)
                order_pref = plan_workshop_recipe_order(
                    (*preferred, *balance_recipes), demands, in_flight_out, in_flight_cnt,
                    material_needs=self._material_needs,
                    abundant_materials=self._abundant_materials,
                    order_only=order_only,
                    intermediate_deficits=inter_deficits,
                    known_stock=self._known_stock,
                    allow_fallback=allow_fallback, raw_storage=storage, ratios=self._recipe_ratios,
                    graduate=graduate,
                )
                if (order_only or not allow_fallback) and not order_pref:
                    if self._idle_workshops or len(in_flight_cnt) < 6:
                        self._has_idle_workshop = True
                        self._order_starved_idle = True
                    if order_only:
                        logger.info('仅按刷出订单开工：当前无未覆盖目标订单，暂不开工')
                    else:
                        logger.info('成品仓已达平衡上限且当前无未覆盖订单，暂不排产兜底货')
                    return started, started_tiers
                self._reserve_raw_workshop_power(start_raw_cfg, auto_staff)
                self._raw_start_enabled = start_raw_cfg
                self._raw_auto_staff = auto_staff
                ok = self.start_batch(order_pref, staff=(auto_staff and batch_slot == 0), index=index)
                if ok:
                    started = True
                    started_tiers.append(getattr(self, '_last_started_tier', 'short'))
                    if getattr(self, '_last_started_recipe', None):
                        scheduled_recipes.append(self._last_started_recipe)
                if (not ok or getattr(self, '_last_remaining_idle', 0) <= 0
                        or getattr(self, '_power_blocked', False)
                        or getattr(self, '_workshop_missing', False)):
                    break
            if getattr(self, '_power_blocked', False) or getattr(self, '_workshop_missing', False):
                break
        return started, started_tiers

    def _select_batch_recipe(self, preferred):
        # A visible fallback on page one must not shadow the graduate target on later pages.
        if getattr(self, '_graduate_mode', False) and len(preferred) > 1 and preferred[0] in GRADUATE_RECIPES:
            selected = self.select_recipe(preferred[:1])
            if not selected and self.appear(assets.PRISON_EXPAND, offset=OFFSET):
                return self.select_recipe(preferred[1:])
            return selected
        return self.select_recipe(preferred)

    def _graduate_priority(self, setting):
        from module.resonance.columba import fetch_prices, load_columba_data

        data = load_columba_data()
        prices = {}
        if setting in ('cape', 'lanxin', 'auto'):
            try:
                prices = fetch_prices(data=data, timeout=3)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                logger.warning('毕业行情不可用，使用本地基准价：%s', exc)
        owned = get_owned_recipes(self._get_prison_state())
        order, scores = graduate_recipe_order(setting, owned, data['products'], prices)
        logger.info('毕业排产参考（%s，扣原料成本后铁盟币/人工时）：%s',
                    {'cape': '海角城', 'auto': '两城可用均价'}.get(setting, '岚心城'),
                    '、'.join(f'{name} {scores.get(name, "缺价")}' for name in order))
        return order

    def _refresh_material_needs(self, demands, wanted, graduate):
        """Recompute raw material needs after workshop pass using ratios and known stock."""
        in_flight_after = in_flight_recipe_output(self._get_prison_state())
        rem_demands = remaining_order_deficits(demands, in_flight_after)
        if demands:
            stock, spare = self._order_material_supply(demands, in_flight_after)
            needs = resolve_raw_needs(rem_demands, self._recipe_ratios, stock, spare)
            if not graduate:
                self._material_needs = needs
                return
            for raw_name, amount in needs.items():
                self._material_needs[raw_name] = max(amount, self._material_needs.get(raw_name, 0))
        if not self._material_needs:
            if graduate:
                owned = get_owned_recipes(self._get_prison_state())
                targets = {name: 60 for name in self._graduate_recipes[:3]
                           if not owned or owned.issuperset(expand_recipe_chain((name,)))}
                self._material_needs = resolve_raw_needs(
                    targets, self._recipe_ratios, self._known_stock, in_flight_after)
            elif wanted:
                for raw_name, amount in resolve_raw_needs(
                        {item: 1 for item in wanted}, ratios=self._recipe_ratios,
                        known_stock=self._known_stock, in_flight=in_flight_after).items():
                    self._material_needs[raw_name] = max(amount, self._material_needs.get(raw_name, 0))
        if self._material_needs:
            for raw_name, amount in resolve_raw_needs(
                    self._material_needs, ratios=self._recipe_ratios,
                    known_stock=self._known_stock, in_flight=in_flight_after).items():
                self._material_needs[raw_name] = max(amount, self._material_needs.get(raw_name, 0))

    def run(self):
        from module.resonance.caravan import load_trade_state, trade_state_path
        from module.resonance.local_shop import load_local_shop_state
        from module.resonance.passenger_state import passenger_state
        name = getattr(self.config, 'config_name', '') or 'default'
        passenger = passenger_state(name)
        if any(passenger.get(key) for key in ('formation', 'target', 'action')):
            logger.info('存在尚待恢复的客运行程，整顿中心稍后再运行')
            self.config.task_delay(minute=15)
            return
        has_committed_freight = bool(load_trade_state(trade_state_path(name, allow_legacy=True))
                                     or load_local_shop_state(name).get('cargo'))
        self._has_committed_freight = has_committed_freight
        self._reserved = {}
        self._weekly_deficits = {}
        self._daily_deficits = {}
        self._daily_reserved = {}
        self._material_needs = {}
        self._planned_raw = 0
        self._planned_procure_raw = 0
        self._planned_product = 0
        self._raw_power_reserve = 0
        self._product_warehouse = None
        self._raw_warehouse = None
        self._product_overflowed = False
        self._incident_handle_blocked = False
        self._medical_handle_blocked = False
        self._batch_tier = 'short'
        self._graduate_mode = False
        self._last_started_recipe = None
        self._last_started_tier = 'short'
        self._last_started_output = 0
        self._last_raw_amount = 0
        self._last_transfer_toast = ''
        self._daily_deleted_count = 0
        self._abundant_materials = set()
        self._unbuildable_recipes = set()
        self._power_blocked = False
        self._has_idle_workshop = False
        self._order_starved_idle = False
        self._idle_workshops = set()
        self._current_remaining_demands = {}
        self._order_only_production = False
        self._known_stock = {}
        self._raw_workers_seen = {}
        self._active_raw_materials = {}
        self._live_raw_unit_power = {}
        self._recipe_ratios = {}
        self._recipe_targets = None
        self._last_remaining_idle = 0
        self._claimed_raw_during_maintain = False
        self.load_prison_ledger()
        self._prison_state_dirty = prune_stale_entries(self._prison_state)
        self._known_stock.update(recent_raw_stock(self._prison_state))
        self._raw_warehouse = (self._prison_state.get('summary') or {}).get('raw_warehouse')
        self._allow_move = bool(
            getattr(self.config, 'ResonancePrison_TransferStorage', True)
        )
        self._workshop_missing = False
        self._picker_no_good_traits = False
        self._picker_exhausted_mfg = False
        self._picker_exhausted_raw = False
        self._consume_prison_breakout()
        self._clear_prison_overlay()
        city = self.get_current_city()
        started = False
        started_tiers = []
        supplied = False
        if not self.goto_prison():
            logger.info('未找到已解锁的整顿中心入口')
        else:
            level = prison_number(LEVEL.ocr(self.device.image))
            residents = prison_fraction(RESIDENTS.ocr(self.device.image))
            self._staff_level = level
            self._staff_residents = residents
            if residents is not None and any(
                    snapshot['residents'] != list(residents)
                    for snapshot in self._prison_state.get('staff_arranged', {}).values()):
                self._invalidate_staff_arrangement()
            logger.info('整顿中心等级 %s，入住 %s', level, residents)
            graduate = level == 60 and getattr(self.config, 'ResonancePrison_Graduate', False)
            self._graduate_mode = graduate
            order_filter = () if graduate else parse_order_filter(
                getattr(self.config, 'ResonancePrison_OrderFilter', '')
            )
            order_only = (not graduate) and bool(
                getattr(self.config, 'ResonancePrison_OrderOnlyProduction', False)
            )
            self._order_only_production = order_only
            self.collect_ready_raw()
            self._claimed_procurement = False
            for index in range(6):
                if not self.collect_workshop_products(index):
                    break

            sell_setting = getattr(self.config, 'ResonancePrison_TransportSell', 'none')
            overflow_enabled = (not graduate and not has_committed_freight
                                and getattr(self.config, 'ResonancePrison_TransportOverflowSell', False))
            early_overflow = overflow_enabled and self._product_overflowed
            if early_overflow:
                residents, overflow_cleared = self._run_transfer_center(
                    city, residents, True, True, sell_setting, early=True,
                )
                if overflow_cleared:
                    supplied = True
                    self._product_overflowed = False
                    self._product_warehouse = None
                    for index in range(6):
                        if not self.collect_workshop_products(index):
                            break

            if level is not None and level >= 20 and getattr(self.config, 'ResonancePrison_WeeklyOrder', True):
                if order_filter:
                    self._reserved = self.handle_weekly_orders(
                        graduate, spend=True, allowed_recipes=order_filter,
                    )
                else:
                    self._reserved = self.handle_weekly_orders(graduate, spend=True)
            daily_order = bool(getattr(self.config, 'ResonancePrison_DailyOrder', True))
            delete_bad = bool(getattr(self.config, 'ResonancePrison_DeleteBadDailyOrder', True))
            if graduate or not daily_order:
                wanted = []
            elif order_filter:
                wanted = self.deliver_daily_orders(
                    self._reserved, delete_bad=delete_bad, allowed_recipes=order_filter,
                )
            else:
                wanted = self.deliver_daily_orders(self._reserved, delete_bad=delete_bad)
            if city == PRISON_CITY and residents and getattr(self.config, 'ResonancePrison_Admit', False):
                residents = self._maintain_local_residents(residents)
            elif residents and residents[0] == 0:
                logger.info('整顿中心暂无工人，可在云岫桥基地办理入住')

            can_produce = level is not None and residents and residents[0] > 0
            if can_produce:
                if has_committed_freight:
                    logger.info('有待售跑商货物，本次暂缓采购、原料预存与转运，交单与车间排产照常运行')
                if not graduate and not order_filter:
                    wanted = sorted(wanted, key=lambda name: -LEVELING_STARS.get(name, 0))
                if graduate:
                    self._graduate_recipes = self._graduate_priority(sell_setting)
                    preferred = expand_recipe_chain(self._graduate_recipes)
                else:
                    preferred = expand_recipe_chain(recipe_priority(
                        level, graduate,
                        list(dict.fromkeys(list(self._reserved) + wanted + list(self._weekly_deficits))),
                    ))
                auto_staff = bool(getattr(self.config, 'ResonancePrison_AutoStaff', True))
                start_raw_cfg = bool(getattr(self.config, 'ResonancePrison_StartRaw', True))
                demands = dict(self._weekly_deficits)
                for item, amt in self._daily_deficits.items():
                    demands[item] = demands.get(item, 0) + amt
                for item in wanted:
                    if item not in demands:
                        demands[item] = 1
                scheduled_recipes = []
                self._planned_product = sum(in_flight_recipe_output(self._get_prison_state()).values())
                if start_raw_cfg:
                    self._refresh_material_needs(demands, wanted, False)
                ws_started, ws_tiers = self._schedule_workshops(
                    range(6), preferred, demands, auto_staff, start_raw_cfg,
                    order_only, graduate, scheduled_recipes,
                )
                if ws_started:
                    started = True
                    started_tiers.extend(ws_tiers)
                self._refresh_material_needs(demands, wanted, graduate)
            spend = bool(can_produce and not has_committed_freight
                         and getattr(self.config, 'ResonancePrison_Procure', True))
            if spend or self._get_prison_state().get('procurement_pending'):
                if self.procure_materials(self._reserved, spend=spend) or self._claimed_procurement:
                    supplied = True

            if can_produce:
                if start_raw_cfg and self.maintain_raw_workshops(staff=auto_staff):
                    supplied = True
                replenished = self._claimed_procurement or self._claimed_raw_during_maintain
                if replenished:
                    supplied = True
                    self._unbuildable_recipes.clear()
                if (replenished
                        and not getattr(self, '_power_blocked', False)
                        and (getattr(self, '_has_idle_workshop', False)
                             or getattr(self, '_idle_workshops', None))):
                    self._has_idle_workshop = False
                    follow_indices = sorted(self._idle_workshops) if getattr(self, '_idle_workshops', None) else range(6)
                    ws2_started, ws2_tiers = self._schedule_workshops(
                        follow_indices, preferred, demands, False, start_raw_cfg,
                        order_only, graduate, scheduled_recipes,
                    )
                    if ws2_started:
                        started = True
                        started_tiers.extend(ws2_tiers)
                    self._refresh_material_needs(demands, wanted, graduate)
            if not has_committed_freight and not early_overflow:
                overflow_sell = overflow_enabled and should_transfer_overflow_products(
                    self._product_warehouse, overflowed=self._product_overflowed,
                )
                need_sell_tx = overflow_sell or (graduate and sell_setting != 'none')
                residents, overflow_cleared = self._run_transfer_center(
                    city, residents, need_sell_tx, overflow_sell, sell_setting,
                )
                if overflow_cleared:
                    supplied = True
                    self._product_warehouse = None
                    self._product_overflowed = False
            hint = recipe_unlock_hint(level, get_owned_recipes(self._get_prison_state()))
            if hint:
                logger.info(hint)
            record_prison_summary(
                self._get_prison_state(),
                level=level,
                residents=residents,
                product_warehouse=getattr(self, '_product_warehouse', None),
                raw_warehouse=getattr(self, '_raw_warehouse', None),
            )
            self._prison_state_dirty = True
        self._save_prison_state()
        self.ui_goto_main()
        self._consume_prison_breakout()
        deleted_refresh = bool(
            getattr(self, '_daily_deleted_count', 0) > 0
            and not getattr(self, '_power_blocked', False)
            and getattr(self, '_order_starved_idle', False)
        )
        delay_min = compute_prison_delay_minutes(
            supplied, started, started_tiers,
            state=self._get_prison_state(),
            duration_map=DURATION_DELAY_MINUTES,
            deleted_refresh=deleted_refresh,
        )
        if (has_committed_freight and not started and (
                getattr(self, '_has_idle_workshop', False)
                or getattr(self, '_idle_workshops', None)
                or getattr(self, '_product_overflowed', False)
                or not (self._get_prison_state().get('workshops') or {}))):
            delay_min = min(15, delay_min) if delay_min is not None else 15
        if delay_min is not None:
            self.config.task_delay(minute=delay_min)
        else:
            self.config.task_delay(server_update=True)
