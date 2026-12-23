"""UI layer of 雷索纳斯 (Resonance Solstice)."""

import re

import cv2
import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.exception import GameStuckError
from module.logger import logger
from module.resonance.assets import (
    AQUARIUM_REWARD, ARREST_RESULT, BENTO_CONFIRM_MODAL, BENTO_RESULT_MODAL, BOOK_MAZE_GATE_DISMISS,
    CLARITY_PROMPT_CANCEL, CLARITY_PROMPT_CONFIRM, DAILY_HOME, DISPATCH_REPORT, DIVE_BACK,
    DIVE_LEAVE_TEMPORARILY, DIVE_POINTS_OVERLAY,
    EXCHANGE_MODAL_ARROW,
    FATIGUE_CONFIRM_CANCEL, FATIGUE_CONFIRM_MODAL, ITEM_DETAIL_MODAL,
    LOGIN_BIRTHDAY, LOGIN_DAILY_CHECK_IN, LOGIN_ENTER, LOGIN_REWARD, LOGIN_START,
    LOGIN_UPDATE_CONFIRM, LOGIN_UPDATE_MODAL,
    ISLAND_INVEST_TAX_LIMIT, MAIN_TERMINAL, MAIN_VISIT_CITY, MAP_ASSIST_PANEL, MAP_DRIVE_ASSIST,
    MAP_ZOOM_MINUS, WORLD_MAP_CHECK,
    NETWORK_RECONNECT_CONFIRM, NETWORK_RECONNECT_MODAL,
    NETWORK_RECONNECT_MODAL_WIDE,
    OP_DEFEAT, OP_DEFEAT_NEXT, OP_MATERIAL_CLOSE, OP_MATERIAL_CONTEXT, OP_NEXT, OP_PAUSE, OP_WIN,
    PRESTIGE_MODAL_CHECK, PRESTIGE_MODAL_CONFIRM,
    PASSENGER_LEVEL_UP, PASSENGER_REPORT_LEAFLET, PASSENGER_REVENUE, PRISON_BREAKOUT_BRIEFING,
    PRISON_CRAFT_COMPLETE, PRISON_DAILY_REPORT, PRISON_LEVEL_UP, PRISON_RELEASE_CONFIRM, PRISON_WEEKLY_ACCEPT_CANCEL,
    REST_AREA_SILVER_CANCEL, REST_AREA_SILVER_MODAL,
    SERVER_RETRY_CONFIRM, SERVER_RETRY_MODAL,
    PREP_REWARD_MODAL, SHOP_CANCEL, SHOP_MAX, SHOP_MODAL_PRICE, TAP_BLANK_EXIT, TAP_BLANK_EXIT_DARK, TRADE_BUY_REPORT,
    TRADE_ITEMS_MODAL, TRADE_RESTOCK_CANCEL, TRADE_RESTOCK_MODAL, TRADE_SELL_REPORT,
)
from module.resonance.ocr import ResonanceOcr
from module.resonance.page import (
    page_daily, page_main, page_resonance_activity, page_resonance_bento, page_resonance_city, page_resonance_crew,
    page_resonance_aquarium_hub, page_resonance_aquarium_shop,
    page_resonance_dispatch, page_resonance_exchange, page_resonance_fatigue, page_resonance_garbage,
    page_resonance_dive_depth, page_resonance_dive_formation, page_resonance_dive_hub,
    page_resonance_dive_interval, page_resonance_dive_map, page_resonance_dive_points, page_resonance_dive_promo,
    page_resonance_dive_strategy,
    page_resonance_island_beach, page_resonance_island_exchange, page_resonance_island_friend,
    page_resonance_island_garbage, page_resonance_island_hub, page_resonance_island_promo,
    page_resonance_island_patrol_map, page_resonance_island_revenue,
    page_resonance_prison, page_resonance_prison_admission, page_resonance_prison_admission_filter,
    page_resonance_prison_daily,
    page_resonance_prison_hub, page_resonance_prison_orders, page_resonance_prison_production,
    page_resonance_prison_roster, page_resonance_prison_warehouse, page_resonance_prison_workshop,
    page_resonance_prison_editor, page_resonance_prison_raw, page_resonance_prison_team,
    page_resonance_prison_procure, page_resonance_prison_release_list, page_resonance_prison_transfer,
    page_resonance_prison_weekly, page_resonance_prison_weekly_amount,
    page_resonance_local_shop, page_resonance_mail, page_resonance_profile_drawer,
    page_resonance_ranking, page_resonance_revenue_report,
    page_resonance_map_station, page_resonance_operation_detail, page_resonance_operation_team,
    page_resonance_operations, page_resonance_pass, page_resonance_prep, page_resonance_regional_operations,
    page_resonance_rest_area,
    page_resonance_rest_drink, page_resonance_shop, page_resonance_survey, page_resonance_terminal,
    page_resonance_passenger_destination, page_resonance_passenger_hub, page_resonance_passenger_manage,
    page_resonance_passenger_leaflet_quantity, page_resonance_passenger_offer, page_resonance_passenger_print_quantity,
    page_resonance_trade_buy, page_resonance_trade_hub, page_resonance_trade_invest, page_resonance_trade_sell,
    page_resonance_trade_warehouse,
    page_resonance_train_formation, page_resonance_train_maint, page_resonance_world_map,
)
from module.resonance.passenger_state import passenger_state
from module.resonance.profit_log import MAX_SINGLE_PROFIT, record_trade_profit
from module.ui.ui import UI


EXCHANGE_MODAL_OFFSET = (300, 6)
PASSENGER_TOTAL_OCR = ResonanceOcr(
    (950, 509, 1175, 554), letter=(255, 195, 20), threshold=90, use_preprocess=True,
    alphabet='0123456789,', name='Passenger total',
)
PASSENGER_INCOME_OCR = ResonanceOcr(
    [(660, 502, 769, 523), (660, 534, 769, 555)], threshold=65, use_preprocess=True,
    alphabet='0123456789,', name='Passenger income',
)
TRANSIT_ENCOUNTER_BOX = (870, 180, 1090, 330)
TRANSIT_ENCOUNTER_TITLE_BOX = (975, 198, 1045, 260)
TRANSIT_ENCOUNTER_ALLOWED = (930, 205, 1040, 285)
TRANSIT_HUD_BOX = (515, 43, 763, 57)
TRANSIT_DESTINATION_TEXT_BOX = (590, 24, 720, 52)
TRANSIT_REMAINING_TEXT_BOX = (575, 68, 710, 86)
TRANSIT_CABIN_BOX = (730, 635, 800, 683)
TRANSIT_SPEED_BOX = (620, 635, 670, 685)
TRANSIT_SPEED_ALLOWED = (638, 650, 642, 660)
TRANSIT_B_BOX = (1174, 619, 1212, 659)
TRANSIT_B_GLYPH_BOX = (1184, 626, 1203, 649)
TRANSIT_B_SELECTOR_BOX = (1167, 611, 1190, 629)
TRANSIT_D_BOX = (1195, 590, 1270, 640)
TRANSIT_D_ALLOWED = (1220, 598, 1263, 634)
TRANSIT_FORBIDDEN_BOXES = (
    (520, 115, 840, 190),  # 立即返航
    (1145, 625, 1205, 690),  # R
    (840, 340, 1080, 520),  # 诱饵气球
    (1040, 180, 1180, 340),  # 暂不可用
)
LOGIN_UPDATE_MODAL_OFFSET = (80, 20)
LOGIN_UPDATE_CONFIRM_OFFSET = (20, 20)
LOGIN_UPDATE_DOWNLOAD_TIMEOUT = 1800
NETWORK_RECONNECT_OFFSET = (20, 20)
NETWORK_RECONNECT_TIMEOUT = 10
LOGIN_BOOT_IDLE_TIMEOUT = 90
LOGIN_BOOT_MAX_TIMEOUT = 300
TRANSIT_FREEZE_TIMEOUT = 60
TRANSIT_FREEZE_DIFF = 0.5
TRANSIT_FREEZE_MIN_FRAMES = 20


class _TransitFreezeGuard:
    """Detect a completely frozen game frame during active transit or battle waits."""

    def __init__(self, timeout=TRANSIT_FREEZE_TIMEOUT, diff_threshold=TRANSIT_FREEZE_DIFF,
                 min_frames=TRANSIT_FREEZE_MIN_FRAMES):
        self.diff_threshold = float(diff_threshold)
        self.timer = Timer(timeout, count=min_frames)
        self.prev = None

    def reset(self):
        """Clear accumulated stillness when progress or interaction occurs."""
        self.prev = None
        self.timer.clear()

    def check(self, image):
        """Return True when `image` has stayed virtually identical past timeout and min_frames."""
        if image is None or not hasattr(image, 'shape') or len(image.shape) < 2:
            self.reset()
            return False
        sample = image[::4, ::4].astype(np.int16)
        if self.prev is None or sample.shape != self.prev.shape:
            self.prev = sample
            self.timer.reset()
            return False
        diff = float(np.abs(sample - self.prev).mean())
        if diff >= self.diff_threshold:
            self.prev = sample
            self.timer.reset()
            return False
        return self.timer.reached()


class _TransitBrakeRecovery:
    """Confirm a stopped cab across frames and allow three spaced D presses."""

    def __init__(self):
        self.timer = Timer(3, count=1)
        self.attempts = 0

    def ready(self):
        if not self.timer.start().reached():
            return False
        if self.attempts >= 3:
            raise GameStuckError('Resonance train stayed in B at zero speed after three D presses')
        return True

    def pressed(self):
        self.attempts += 1
        self.timer.reset()

    def clear(self):
        self.timer.clear()
        self.attempts = 0


def _inside_box(point, box):
    return box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]


def _boxes_overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _largest_component(mask):
    """Return (stats, centroid) for the largest connected component."""
    count, _, stats, centroids = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    if count <= 1:
        return None
    index = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return stats[index], centroids[index]


def _yellow_component(image, box, min_area):
    """Find a local yellow UI component without matching the moving background."""
    x1, y1, x2, y2 = box
    rgb = image[y1:y2, x1:x2].astype(np.int16)
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    found = _largest_component((r > 170) & (g > 120) & (b < 110) & (r - b > 100))
    if found is None:
        return None
    stats, centroid = found
    if stats[cv2.CC_STAT_AREA] < min_area:
        return None
    return (int(stats[cv2.CC_STAT_LEFT] + x1), int(stats[cv2.CC_STAT_TOP] + y1),
            int(stats[cv2.CC_STAT_WIDTH]), int(stats[cv2.CC_STAT_HEIGHT])), centroid


def _red_component(image, box, min_area):
    x1, y1, x2, y2 = box
    rgb = image[y1:y2, x1:x2].astype(np.int16)
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    found = _largest_component((r > 100) & (r - g > 35) & (r - b > 35))
    if found is None:
        return None
    stats, centroid = found
    if stats[cv2.CC_STAT_AREA] < min_area:
        return None
    return (int(stats[cv2.CC_STAT_LEFT] + x1), int(stats[cv2.CC_STAT_TOP] + y1),
            int(stats[cv2.CC_STAT_WIDTH]), int(stats[cv2.CC_STAT_HEIGHT])), centroid + (x1, y1)


def _white_text_ready(image, box):
    """Require several bright glyph components, not a flat color patch."""
    x1, y1, x2, y2 = box
    mask = image[y1:y2, x1:x2].min(axis=2) > 160
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    glyphs = [s for s in stats[1:] if s[cv2.CC_STAT_AREA] >= 6
              and 2 <= s[cv2.CC_STAT_WIDTH] <= 45 and 2 <= s[cv2.CC_STAT_HEIGHT] <= 25]
    return len(glyphs) >= 5 and sum(int(s[cv2.CC_STAT_AREA]) for s in glyphs) >= 200


def _white_glyph_ready(image, box):
    x1, y1, x2, y2 = box
    mask = image[y1:y2, x1:x2].min(axis=2) > 160
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    return any(s[cv2.CC_STAT_AREA] >= 45 and 5 <= s[cv2.CC_STAT_WIDTH] <= 11
               and 12 <= s[cv2.CC_STAT_HEIGHT] <= 20 for s in stats[1:])


def _dark_text_ready(image, box):
    x1, y1, x2, y2 = box
    mask = image[y1:y2, x1:x2].max(axis=2) < 70
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    return int(mask.sum()) >= 250 and sum(int(s[cv2.CC_STAT_AREA]) >= 5 for s in stats[1:]) >= 5


def _hole_glyph_targets(image, box, min_brightness, outer_bounds, hole_bounds):
    """Return hole centers for bright enclosed glyphs, including the narrow speed zero and D."""
    x1, y1, x2, y2 = box
    gray = image[y1:y2, x1:x2].max(axis=2)
    contours, hierarchy = cv2.findContours((gray > 140).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    targets = []
    for index, contour in enumerate(contours):
        if hierarchy is None or hierarchy[0, index, 3] != -1:
            continue
        x, y, width, height = cv2.boundingRect(contour)
        if not (outer_bounds[0] <= width <= outer_bounds[2] and outer_bounds[1] <= height <= outer_bounds[3]):
            continue
        holes = np.where(hierarchy[0, :, 3] == index)[0]
        if len(holes) != 1:
            continue
        hx, hy, hw, hh = cv2.boundingRect(contours[int(holes[0])])
        if not (hole_bounds[0] <= hw <= hole_bounds[2] and hole_bounds[1] <= hh <= hole_bounds[3]):
            continue
        filled = np.zeros(gray.shape, dtype=np.uint8)
        cv2.drawContours(filled, [contour], -1, 255, -1)
        if float(gray[filled > 0].mean()) < min_brightness:
            continue
        targets.append((x1 + hx + hw / 2, y1 + hy + hh / 2))
    return targets


def transit_encounter_target(image):
    """Return the safe top-sector center only for the guard encounter wheel."""
    found = _yellow_component(image, TRANSIT_ENCOUNTER_BOX, min_area=5000)
    if found is None:
        return None
    (_, _, width, height), centroid = found
    if width < 150 or height < 100:
        return None
    target = (centroid[0] + TRANSIT_ENCOUNTER_BOX[0], centroid[1] + TRANSIT_ENCOUNTER_BOX[1])
    if not _inside_box(target, TRANSIT_ENCOUNTER_ALLOWED) or not _dark_text_ready(image, TRANSIT_ENCOUNTER_TITLE_BOX):
        return None
    return int(round(target[0])), int(round(target[1]))


def transit_parked_target(image):
    """Return enabled D only on an unobscured, destination-bound, stopped cab."""
    marker = _yellow_component(image, TRANSIT_HUD_BOX, min_area=60)
    if marker is None:
        return None
    (_, _, width, height), _ = marker
    if not (10 <= width <= 17 and 9 <= height <= 14):
        return None
    if not (_white_text_ready(image, TRANSIT_DESTINATION_TEXT_BOX)
            and _white_text_ready(image, TRANSIT_REMAINING_TEXT_BOX)
            and _white_text_ready(image, TRANSIT_CABIN_BOX)):
        return None
    brake = _red_component(image, TRANSIT_B_BOX, min_area=180)
    if brake is None:
        return None
    (_, _, brake_width, brake_height), brake_center = brake
    if brake_width < 15 or brake_height < 15 or not _inside_box(brake_center, (1182, 626, 1202, 648)):
        return None
    if not (_white_glyph_ready(image, TRANSIT_B_GLYPH_BOX)
            and _yellow_component(image, TRANSIT_B_SELECTOR_BOX, min_area=60)):
        return None
    speed = _hole_glyph_targets(image, TRANSIT_SPEED_BOX, min_brightness=75,
                                outer_bounds=(8, 20, 30, 45), hole_bounds=(3, 8, 15, 30))
    if len(speed) != 1 or not _inside_box(speed[0], TRANSIT_SPEED_ALLOWED):
        return None
    drive = _hole_glyph_targets(image, TRANSIT_D_BOX, min_brightness=115,
                                outer_bounds=(20, 25, 90, 55), hole_bounds=(3, 8, 15, 25))
    if len(drive) != 1 or not _inside_box(drive[0], TRANSIT_D_ALLOWED):
        return None
    return int(round(drive[0][0])), int(round(drive[0][1]))


def _parse_passenger_amount(text):
    """Parse a comma-formatted integer allowing a dropped thousands comma (e.g. `1,033555`)."""
    if not re.fullmatch(r'[0-9]+(?:,(?:[0-9]{3})+)*', str(text or '')):
        return None
    return int(text.replace(',', ''))


def _passenger_total_matches_sum(total_text, expected):
    """Check whether raw `total_text` (even with 1 glare-corrupted digit/dropped comma) aligns with `expected`."""
    digits = re.sub(r'\D', '', str(total_text or ''))
    target = str(expected)
    if not digits:
        return False
    if digits == target:
        return True
    # 常见场景：金色动态扫光压在百/十位上，导致单字误读（`1962063` / `1962653` vs `1962663`）
    # 或漏 1 位（`196263` vs `1962663`）。两项明细已严格校验过千分位格式且稳定，总计字段
    # 与其和只差 1 个字符（替换或删 1 位）且高 4 位前缀吻合即可互相印证。
    if len(target) >= 5 and digits[:3] == target[:3]:
        if len(digits) == len(target) and sum(a != b for a, b in zip(digits, target)) <= 1:
            return True
        if len(digits) == len(target) - 1:
            # One single digit dropped anywhere after the first 3 digits.
            i = j = 0
            skipped = False
            while i < len(digits) and j < len(target):
                if digits[i] == target[j]:
                    i += 1
                    j += 1
                elif not skipped:
                    skipped = True
                    j += 1
                else:
                    return False
            return True
    return False


def read_passenger_revenue(image):
    total = PASSENGER_TOTAL_OCR.ocr(image)
    parts = PASSENGER_INCOME_OCR.ocr(image)
    parsed_parts = [_parse_passenger_amount(text) for text in parts]
    if len(parsed_parts) != 2 or any(val is None for val in parsed_parts):
        return None
    ticket, extra = parsed_parts
    expected = ticket + extra
    if not (0 < expected <= MAX_SINGLE_PROFIT):
        return None
    revenue = _parse_passenger_amount(total)
    if revenue is not None and revenue == expected:
        return revenue
    if _passenger_total_matches_sum(total, expected):
        return expected
    return None


class ResonanceUI(UI):
    """UI class of 雷索纳斯."""

    page_main = page_main
    pages = (
        page_daily, page_resonance_terminal, page_resonance_dispatch,
        page_resonance_revenue_report, page_resonance_ranking,
        page_resonance_prep, page_resonance_survey, page_resonance_regional_operations,
        page_resonance_operations, page_resonance_operation_detail,
        page_resonance_operation_team, page_resonance_pass, page_resonance_shop, page_resonance_local_shop,
        page_resonance_aquarium_shop, page_resonance_aquarium_hub,
        page_resonance_exchange,
        page_resonance_crew, page_resonance_mail, page_resonance_world_map, page_resonance_map_station,
        page_resonance_fatigue, page_resonance_bento, page_resonance_rest_area, page_resonance_rest_drink,
        page_resonance_trade_hub, page_resonance_trade_invest, page_resonance_trade_buy, page_resonance_trade_sell,
        page_resonance_trade_warehouse,
        page_resonance_train_formation, page_resonance_train_maint, page_resonance_garbage, page_resonance_island_hub,
        page_resonance_passenger_leaflet_quantity, page_resonance_passenger_print_quantity,
        page_resonance_passenger_destination, page_resonance_passenger_offer,
        page_resonance_passenger_hub, page_resonance_passenger_manage,
        page_resonance_island_promo, page_resonance_island_exchange, page_resonance_island_beach,
        page_resonance_island_patrol_map, page_resonance_island_revenue,
        page_resonance_island_friend, page_resonance_island_garbage,
        # The prison hub also shows the generic activity sidebar.
        page_resonance_prison_hub, page_resonance_dive_promo, page_resonance_activity,
        page_resonance_dive_points, page_resonance_dive_hub, page_resonance_dive_depth, page_resonance_dive_strategy,
        page_resonance_dive_formation, page_resonance_dive_map, page_resonance_dive_interval,
        page_resonance_prison, page_resonance_prison_orders,
        page_resonance_prison_daily, page_resonance_prison_warehouse, page_resonance_prison_roster,
        page_resonance_prison_admission_filter, page_resonance_prison_admission,
        page_resonance_prison_workshop, page_resonance_prison_production,
        page_resonance_prison_editor, page_resonance_prison_raw, page_resonance_prison_team,
        page_resonance_prison_procure, page_resonance_prison_release_list, page_resonance_prison_transfer,
        page_resonance_prison_weekly, page_resonance_prison_weekly_amount,
        page_resonance_profile_drawer, page_resonance_city, page_main,
    )

    def ui_page_appear(self, page, offset=(30, 30), interval=0):
        if page is page_resonance_world_map:
            # A station marker behind the zoom-in control can obscure its template.
            return (super().ui_page_appear(page, offset=offset, interval=interval)
                    or (self.appear(WORLD_MAP_CHECK, offset=(5, 5))
                        and self.appear(MAP_ZOOM_MINUS, offset=(5, 5), interval=interval)))
        if page is self.page_main:
            # The city also shows MAIN_CHECK's top-right icon, including during a direct ui_goto(main).
            if super().ui_page_appear(page_resonance_city, offset=offset):
                return False
            # MAIN_TERMINAL overlaps the regional operations card after the terminal opens.
            if page.parent is page_resonance_terminal:
                return self.appear(MAIN_TERMINAL, offset=(10, 10), similarity=0.90, interval=interval)
        return super().ui_page_appear(page, offset=offset, interval=interval)

    def app_start(self):
        super().app_start()
        boot_timer = Timer(LOGIN_BOOT_IDLE_TIMEOUT).start()
        total_timer = Timer(LOGIN_BOOT_MAX_TIMEOUT).start()
        battle_freeze = _TransitFreezeGuard()
        brake = _TransitBrakeRecovery()
        restarted_dive = False
        for _ in self.loop(skip_first=False):
            self.device.stuck_record_clear()
            if self.handle_update_popup():
                boot_timer.reset()
                total_timer.reset()
                battle_freeze.reset()
            if self.handle_transit_recovery(brake):
                boot_timer.reset()
                battle_freeze.reset()
                if total_timer.reached():
                    break
                continue
            if self.ui_additional():
                battle_freeze.reset()
                if total_timer.reached():
                    break
                continue
            if self.appear(OP_PAUSE, offset=(5, 5)):
                if battle_freeze.check(self.device.image):
                    raise GameStuckError('Resonance battle screen frozen after login')
                boot_timer.reset()
                if total_timer.reached():
                    break
                continue
            battle_freeze.reset()
            page = next((p for p in self.pages if p is not self.page_main and self.ui_page_appear(p)), None)
            if page is not None:
                if page is page_resonance_dive_map:
                    if not restarted_dive:
                        logger.info('Resonance resumed inside the Deep Dive cube, restarting to reach the main page')
                        self.device.app_stop()
                        super().app_start()
                        restarted_dive = True
                        boot_timer.reset()
                elif page is page_resonance_profile_drawer:
                    if self.appear(page.check_button, offset=(5, 5), interval=2):
                        self.device.click(page.links[self.page_main])
                else:
                    button = DIVE_BACK if page is page_resonance_dive_hub else DAILY_HOME
                    if page is page_resonance_shop:
                        button = page.links[self.page_main]
                    self.appear_then_click(button, offset=(5, 5), interval=2)
                if boot_timer.reached() or total_timer.reached():
                    break
                continue
            if self.is_in_main():
                self.ui_current = self.page_main
                return
            if boot_timer.reached() or total_timer.reached():
                break
        raise GameStuckError('Resonance did not reach the main page after login')

    def _network_reconnect_ready(self):
        """Return the confirm Button of the visible reconnect popup, if any."""
        if ((self.appear(NETWORK_RECONNECT_MODAL, offset=NETWORK_RECONNECT_OFFSET)
             or self.appear(NETWORK_RECONNECT_MODAL_WIDE, offset=NETWORK_RECONNECT_OFFSET))
                and self.appear(NETWORK_RECONNECT_CONFIRM, offset=NETWORK_RECONNECT_OFFSET)):
            return NETWORK_RECONNECT_CONFIRM
        if (self.appear(SERVER_RETRY_MODAL, offset=NETWORK_RECONNECT_OFFSET)
                and self.appear(SERVER_RETRY_CONFIRM, offset=NETWORK_RECONNECT_OFFSET)):
            return SERVER_RETRY_CONFIRM
        return None

    def handle_network_reconnect(self, timeout=NETWORK_RECONNECT_TIMEOUT):
        """Retry the network modal twice, then cold-start after the third failure."""
        confirm = self._network_reconnect_ready()
        if confirm is None:
            return False

        failures = getattr(self, '_network_reconnect_failures', 0)
        if failures >= 2:
            logger.critical('Resonance network reconnect failed 3 times, restarting game')
            self._network_reconnect_failures = 0
            self.device.app_stop()
            self.app_start()
            return True

        logger.info(f'Resonance network reconnect attempt {failures + 1}/2')
        self.interval_clear(confirm)
        self.appear_then_click(confirm, offset=NETWORK_RECONNECT_OFFSET, interval=2)
        self._network_reconnect_failures = failures + 1
        timer = Timer(timeout).start()
        disappeared = False
        for _ in self.loop(skip_first=False):
            self.device.stuck_record_clear()
            if self._network_reconnect_ready():
                if disappeared:
                    logger.warning('Resonance network reconnect popup returned')
                    return True
            else:
                disappeared = True
                if any(self.ui_page_appear(page) for page in self.pages):
                    self._network_reconnect_failures = 0
                    logger.info('Resonance network reconnect reached a known page')
                    return True
            if timer.reached():
                logger.warning('Resonance network reconnect result not observed in time')
                return True
        return True

    def handle_update_popup(self, timeout=LOGIN_UPDATE_DOWNLOAD_TIMEOUT):
        """Confirm resource pack download modal and wait until download completes."""
        if not (self.appear(LOGIN_UPDATE_MODAL, offset=LOGIN_UPDATE_MODAL_OFFSET)
                and self.appear(LOGIN_UPDATE_CONFIRM, offset=LOGIN_UPDATE_CONFIRM_OFFSET)):
            return False

        logger.info('Resonance resource update popup detected, confirming download')
        self.interval_clear(LOGIN_UPDATE_CONFIRM)
        download_timer = Timer(timeout).start()
        report = Timer(30).start()
        next_checks = (LOGIN_START, LOGIN_ENTER, LOGIN_BIRTHDAY, LOGIN_DAILY_CHECK_IN, LOGIN_REWARD)
        for _ in self.loop(skip_first=True):
            self.device.stuck_record_clear()
            if self.appear(LOGIN_UPDATE_MODAL, offset=LOGIN_UPDATE_MODAL_OFFSET):
                if self.appear_then_click(LOGIN_UPDATE_CONFIRM, offset=LOGIN_UPDATE_CONFIRM_OFFSET, interval=3):
                    logger.info('Resonance update confirm clicked')
                if download_timer.reached():
                    raise GameStuckError('Resonance update popup did not clear in time')
                continue
            if (any(self.appear(btn, offset=(5, 5)) for btn in next_checks)
                    or any(self.ui_page_appear(page) for page in self.pages)):
                logger.info('Resonance resource download finished')
                return True
            if download_timer.reached():
                raise GameStuckError('Resonance resource download did not finish in time')
            if report.reached():
                report.reset()
                logger.info(f'Resonance downloading resource pack ({int(download_timer.current_time())}s elapsed)')
        return True

    def transit_encounter_target(self):
        """Locate the safe guard encounter option in the current frame."""
        return transit_encounter_target(self.device.image)

    def transit_parked_target(self):
        """Locate enabled D in the current stopped transit frame."""
        return transit_parked_target(self.device.image)

    def handle_transit_recovery(self, brake):
        """Handle transit overlays, encounter choices and a persistently braked cab."""
        if (self.handle_network_reconnect() or self.handle_reward_popup() or self.handle_operation_victory()
                or self.handle_operation_defeat()):  # alas-lint: allow - caller waits for transit or arrival.
            brake.clear()
            return True
        if self.appear_then_click(ARREST_RESULT, offset=(5, 5), interval=2):  # alas-lint: allow - outer transit loop verifies dismissal.
            brake.clear()
            return True
        blank_exit = dict(offset=(40, 100), similarity=0.80)
        if self.appear_tap_blank(**blank_exit):
            brake.clear()
            # A generic exit hint can be visible before the passenger settlement title.
            for _ in self.loop(skip_first=False, timeout=1):
                self.device.stuck_record_clear()
                if self.handle_reward_popup() or not self.appear_tap_blank(**blank_exit):  # alas-lint: allow - drop the generic click if the hint disappears.
                    return True
            return self.appear_then_click_tap_blank(interval=2, **blank_exit)
        timer = getattr(self, '_transit_recovery_timer', None)
        if timer is None:
            timer = Timer(2)
            self._transit_recovery_timer = timer
        target = self.transit_encounter_target()
        if target is not None:
            brake.clear()
            if not timer.reached():
                return False
            name, allowed, radius = 'TRANSIT_GUARD_ENCOUNTER', TRANSIT_ENCOUNTER_ALLOWED, 24
        else:
            target = self.transit_parked_target()
            if (target is None or self.appear(OP_PAUSE, offset=(5, 5))
                    or self.appear(MAIN_VISIT_CITY, offset=(8, 8))):
                brake.clear()
                return False
            name, allowed, radius = 'TRANSIT_RESUME_D', TRANSIT_D_ALLOWED, 8
        x, y = target
        area = (x - radius, y - radius, x + radius, y + radius)
        if not (allowed[0] <= area[0] and allowed[1] <= area[1]
                and area[2] <= allowed[2] and area[3] <= allowed[3]):
            return False
        if any(_boxes_overlap(area, forbidden) for forbidden in TRANSIT_FORBIDDEN_BOXES):
            return False
        if name == 'TRANSIT_RESUME_D':
            if not brake.ready():
                # The cab shares the home page icon. Keep waiting for confirmation.
                return True
            logger.info('Resonance transit stopped in B at zero speed, pressing D (%d/3)', brake.attempts + 1)
            brake.pressed()
        button = Button(area=area, color=(0, 0, 0), button=area, name=name)
        self.device.click(button)  # alas-lint: allow - custom current-frame color/glyph judgment.
        timer.reset()
        return True

    _reward_close_btn = Button(
        area=(580, 680, 700, 712), color=(), button=(580, 680, 700, 712), name='LOGIN_REWARD'
    )

    def handle_silver_branch_modal(self):
        """Safely cancel the rest-area 银枝 prompt; only the drink flow may confirm it."""
        if self.appear(REST_AREA_SILVER_MODAL, offset=(10, 10)):
            if self.appear_then_click(REST_AREA_SILVER_CANCEL, offset=(10, 10), interval=2):
                logger.info('雷索纳斯休息区银枝确认弹窗已取消')
            return True
        return False

    def handle_prison_breakout_briefing(self):
        if self.appear(PRISON_BREAKOUT_BRIEFING, offset=(10, 10)):
            if self.get_interval_timer(PRISON_BREAKOUT_BRIEFING, interval=2).reached_and_reset():
                self.device.click(PRISON_BREAKOUT_BRIEFING)
                self.device._prison_breakout_seen = True
                logger.info('雷索纳斯整顿中心越狱报告已点击关闭')
            return True
        return False

    def handle_prison_daily_report(self):
        if self.appear(PRISON_DAILY_REPORT, offset=(10, 10)):
            if self.get_interval_timer(PRISON_DAILY_REPORT, interval=2).reached_and_reset():
                self.device.click(PRISON_DAILY_REPORT)
                logger.info('已点击关闭整顿中心日报')
            return True
        return False

    def _handle_passenger_revenue(self):
        offset = (5, 5)
        if not self.appear(PASSENGER_REVENUE, offset=offset):  # alas-lint: allow - decline unrelated frames.
            return False
        if not self.get_interval_timer(PASSENGER_REVENUE, interval=2).reached():
            return True

        config_name = getattr(self.config, 'config_name', '') or 'default'
        journal = passenger_state(config_name)
        if (journal.get('ready') and journal.get('origin') and journal.get('target')
                and journal.get('day') and journal.get('leg') in (0, 1)):
            previous = None
            settle = Timer(0.6).start()
            for image in self.loop(timeout=4):
                self.device.stuck_record_clear()
                if not self.appear(PASSENGER_REVENUE, offset=offset):  # alas-lint: allow - stop OCR outside the popup.
                    logger.warning('客运结算弹窗在金额核对前消失，本次收益未记账')
                    return True
                revenue = read_passenger_revenue(image)
                if revenue is not None and revenue == previous and settle.reached():
                    recorded = record_trade_profit(
                        config_name, revenue, from_city=journal['origin'], to_city=journal['target'],
                        passenger_leg=f"{journal['day']}:{journal['leg']}",
                    )
                    if recorded is not None:
                        logger.info('客运到站收益: %+d (%s -> %s)', revenue, journal['origin'], journal['target'])
                    break
                previous = revenue
            else:
                logger.warning('客运结算金额未能核对，本次收益未记账')

        if self.appear_then_click(PASSENGER_REVENUE, offset=offset, interval=2):
            logger.info('雷索纳斯客运已到站结算')
        return True

    def handle_reward_popup(self):
        if (self.handle_prison_breakout_briefing() or self._handle_passenger_revenue()
                or self.handle_prison_daily_report()):
            return True
        if self.appear_then_click(PASSENGER_LEVEL_UP, offset=(10, 10), similarity=0.78, interval=2):
            logger.info('雷索纳斯客运等级提升弹窗已关闭')
            return True
        if self.appear_then_click(PRISON_LEVEL_UP, offset=(10, 10), similarity=0.78, interval=2):
            logger.info('雷索纳斯整顿中心升级弹窗已关闭')
            return True
        if self.appear_then_click(PASSENGER_REPORT_LEAFLET, offset=(5, 5), interval=2):
            return True
        if self.appear_then_click(AQUARIUM_REWARD, offset=(5, 5), interval=2):
            return True
        if self.appear_then_click(LOGIN_BIRTHDAY, offset=(5, 5), interval=2):
            return True
        if self.appear_then_click(LOGIN_REWARD, offset=(5, 5), interval=2):
            return True
        if self.appear(LOGIN_REWARD, offset=(30, 140), similarity=0.78, interval=2):
            self.device.click(self._reward_close_btn)
            return True
        if self.appear_then_click(PRISON_CRAFT_COMPLETE, offset=(5, 5), interval=2):
            return True
        if self.appear(PRISON_CRAFT_COMPLETE, offset=(30, 140), similarity=0.78, interval=2):
            self.device.click(self._reward_close_btn)
            return True
        if self.appear(BENTO_RESULT_MODAL, offset=(10, 10), similarity=0.75, interval=2):
            self.device.click(BENTO_RESULT_MODAL)
            return True
        return False

    def operation_victory_ready(self):
        # The arrow is visible underneath the victory animation, before it is clickable.
        return (
            self.appear(OP_WIN, offset=(10, 10))
            and self.appear(OP_NEXT, offset=(6, 6))
            and self.image_color_count(OP_NEXT, (255, 255, 255), threshold=45, count=1000)
        )

    def handle_operation_victory(self):
        return self.operation_victory_ready() and self.appear_then_click(OP_NEXT, offset=(6, 6), interval=2)

    def operation_defeat_ready(self):
        return (
            self.appear(OP_DEFEAT, offset=(10, 10))
            and self.appear(OP_DEFEAT_NEXT, offset=(6, 6))
            and self.image_color_count(OP_DEFEAT_NEXT, (255, 255, 255), threshold=45, count=2000)
        )

    def handle_operation_defeat(self):
        return self.operation_defeat_ready() and self.appear_then_click(OP_DEFEAT_NEXT, offset=(6, 6), interval=2)

    def handle_shop_preview(self):
        offset = (5, 5)
        return (
            (self.appear(EXCHANGE_MODAL_ARROW, offset=EXCHANGE_MODAL_OFFSET)
             or (self.appear(SHOP_MODAL_PRICE, offset=offset) and self.appear(SHOP_MAX, offset=offset)))
            and self.appear_then_click(SHOP_CANCEL, offset=offset, interval=2)
        )

    def handle_trade_report(self):
        """Dismiss buy or sell settlement report popup."""
        offset = (5, 5)
        return any(
            self.appear_then_click(button, offset=offset, similarity=0.82, interval=2)
            for button in (TRADE_BUY_REPORT, TRADE_SELL_REPORT)
        )

    def handle_trade_modal(self):
        """Dismiss trade restock, use-item, fatigue confirm, prestige, or assist modal overlays."""
        offset = (5, 5)
        if self.appear(TRADE_RESTOCK_MODAL, offset=offset) and self.appear(TRADE_RESTOCK_CANCEL, offset=offset):
            return self.appear_then_click(TRADE_RESTOCK_CANCEL, offset=offset, interval=2)
        if self.appear(FATIGUE_CONFIRM_MODAL, offset=offset) and self.appear(FATIGUE_CONFIRM_CANCEL, offset=offset):
            return self.appear_then_click(FATIGUE_CONFIRM_CANCEL, offset=offset, interval=2)
        if self.appear(PRESTIGE_MODAL_CHECK, offset=offset) and self.appear(PRESTIGE_MODAL_CONFIRM, offset=offset):
            return self.appear_then_click(PRESTIGE_MODAL_CONFIRM, offset=offset, interval=2)
        if self.appear(MAP_ASSIST_PANEL, offset=offset):
            return self.appear_then_click(MAP_DRIVE_ASSIST, offset=offset, interval=2)
        if self.appear_then_click(BENTO_CONFIRM_MODAL, offset=(60, 10), interval=2):
            return True
        return self.appear_then_click(TRADE_ITEMS_MODAL, offset=offset, interval=2)

    def handle_dive_leave_dialog(self):
        return self.appear_then_click(DIVE_LEAVE_TEMPORARILY, offset=(5, 5), similarity=0.90, interval=2)

    def handle_book_maze_gate_unlock(self):
        if self.appear(BOOK_MAZE_GATE_DISMISS, offset=(5, 5), similarity=0.90):
            self.appear_then_click(BOOK_MAZE_GATE_DISMISS, offset=(5, 5), similarity=0.90, interval=2)
            return True
        return False

    def handle_island_invest_tax_limit(self, confirm=False):
        """Cancel a leftover warning unless the current investment still has a benefit."""
        button = CLARITY_PROMPT_CONFIRM if confirm else CLARITY_PROMPT_CANCEL
        if (self.appear(ISLAND_INVEST_TAX_LIMIT, offset=(5, 5), similarity=0.93)
                and self.appear_then_click(button, offset=(5, 5), similarity=0.90, interval=2)):
            logger.info('海岛税率已最低，%s', '复合卡仍有收益，继续投资' if confirm else '取消投资')
            return True
        return False

    def handle_item_detail_modal(self):
        """Dismiss accidental item-detail popups (blue top bar + 获取途径) by tapping outside."""
        if self.appear(ITEM_DETAIL_MODAL, offset=(10, 10), similarity=0.90):
            bar = self.device.image[168:171, 100:1180].astype(np.int16)
            if float(((bar[:, :, 2] > 160) & (bar[:, :, 2] - bar[:, :, 0] > 100)).mean()) >= 0.8:
                if self.appear_then_click(ITEM_DETAIL_MODAL, offset=(10, 10), similarity=0.90, interval=2):
                    logger.info('雷索纳斯物品详情弹窗已点击关闭')
                return True
        return False

    def appear_tap_blank(self, **kwargs):
        """Match the generic blank-area exit hint in either its old blue or new dark overlay style."""
        return any(self.appear(button, **kwargs) for button in (TAP_BLANK_EXIT, TAP_BLANK_EXIT_DARK))

    def appear_then_click_tap_blank(self, interval=2, **kwargs):
        return any(self.appear_then_click(button, interval=interval, **kwargs)
                   for button in (TAP_BLANK_EXIT, TAP_BLANK_EXIT_DARK))

    def ui_additional(self):
        if (self.handle_network_reconnect() or self.handle_operation_defeat()
                or self.handle_dive_leave_dialog() or self.handle_book_maze_gate_unlock()
                or self.handle_island_invest_tax_limit() or self.handle_item_detail_modal()):
            return True
        if (self.appear(OP_MATERIAL_CONTEXT, offset=(5, 5), similarity=0.94)
                and self.appear_then_click(OP_MATERIAL_CLOSE, offset=(5, 5), similarity=0.94, interval=1)):
            return True
        if (self.appear(PRISON_RELEASE_CONFIRM, offset=(5, 5), similarity=0.92)
                and self.appear_then_click(PRISON_WEEKLY_ACCEPT_CANCEL, offset=(5, 5), interval=2)):
            return True
        if (self.handle_update_popup() or self.handle_silver_branch_modal() or self.handle_reward_popup()
                or self.appear_then_click(ARREST_RESULT, offset=(5, 5), interval=1.5)
                or self.handle_operation_victory()
                or self.handle_shop_preview() or self.handle_trade_report() or self.handle_trade_modal()):
            return True
        if any(
            self.appear_then_click(button, offset=(5, 5), interval=2)
            for button in (LOGIN_DAILY_CHECK_IN, LOGIN_START, LOGIN_ENTER, PREP_REWARD_MODAL, DISPATCH_REPORT)
        ):
            return True
        # The deep-dive task claims its points rewards before dismissing this overlay.
        if self.appear(DIVE_POINTS_OVERLAY, offset=(5, 5), similarity=0.86):
            return False
        return self.appear_then_click_tap_blank(offset=(40, 100), similarity=0.80, interval=2)
