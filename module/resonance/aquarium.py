"""Cape City aquarium bulk purchasing during caravan trading."""

from pathlib import Path

import cv2
import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.config.utils import filepath_config
from module.logger import logger
from module.resonance import assets
from module.resonance.fatigue import server_day_key
from module.resonance.island_invest import CAPE_CITY
from module.resonance.ocr import ResonanceOcr
from module.resonance.page import (
    page_main, page_resonance_aquarium_hub, page_resonance_aquarium_shop, page_resonance_city,
)
from module.resonance.smart_state import _read_json_dict, _write_json_dict
from module.resonance.state_store import load_section, save_section


OFFSET = (5, 5)
CARD_Y_TOLERANCE = 2
LIST_TOP = 145
CARD_RAIL_HEIGHT = 160
STATE_DIR = Path('config/state')
AMOUNTS_OCR = ResonanceOcr(
    [(1122, 20, 1258, 48), (995, 659, 1093, 686)], alphabet='0123456789',
    letter=(255, 255, 255), threshold=128, name='Aquarium balance and total',
)


def aquarium_cards(image):
    """Find visible card headers from the blue or selected gold side rails."""
    cards = {}
    for x in (670, 1064):
        rail = image[LIST_TOP:643, x - 179:x - 176].astype(np.int16)
        for color, selected in (((68, 153, 223), False), ((253, 183, 0), True)):
            matches = (np.abs(rail - color).max(axis=2) < 26).sum(axis=1) >= 2
            edges = np.flatnonzero(np.diff(np.r_[False, matches, False])) + LIST_TOP
            for y, end in zip(edges[::2], edges[1::2]):
                if end - y < 110:
                    continue
                # The header clips the rail at 145–148. Its bottom still gives the card origin.
                if y <= LIST_TOP + 3:
                    y = min(y, end - CARD_RAIL_HEIGHT)
                dx, dy = x - 670, int(y) - 148
                offset = (dx - 4, dy - 4, dx + 4, dy + 4)
                if assets.AQUARIUM_SOLD_OUT.match(image, offset=offset, similarity=0.88):
                    state = 'sold_out'
                elif selected:
                    # The gold rail is exclusive to selected cards, including when the badge is clipped.
                    badge_clipped = y + 1 < LIST_TOP
                    state = ('selected' if badge_clipped
                             or assets.AQUARIUM_SELECTED.match(image, offset=offset, similarity=0.88) else 'uncertain')
                else:
                    state = 'available'
                cards[x, int(y)] = state
    return cards


def _open_aquarium(ui):
    ui.ui_goto_main()
    last_page = None
    for _ in ui.loop(skip_first=False, timeout=20):
        ui.device.stuck_record_clear()
        if ui.ui_loading_appear():
            ui.ui_wait_loading()
            continue
        if ui.ui_additional():
            continue
        if ui.ui_page_appear(page_resonance_aquarium_shop, offset=OFFSET):
            return True
        for page, button, similarity in (
            (page_resonance_aquarium_hub, assets.AQUARIUM_BUY_ENTRY, 0.85),
            # The white entrance label is drawn over the day/night city scenery.
            (page_resonance_city, assets.AQUARIUM_CITY_ENTRY, 0.75),
            (page_main, assets.MAIN_VISIT_CITY, 0.85),
        ):
            if ui.ui_page_appear(page, offset=OFFSET):
                last_page = page
                ui.appear_then_click(button, offset=OFFSET, interval=2, similarity=similarity)
                break
    logger.warning('水族馆商店未打开，最后识别页面 %s', last_page)
    return False


def _batch_ready(ui):
    return (ui.ui_page_appear(page_resonance_aquarium_shop, offset=OFFSET)
            and ui.appear(assets.AQUARIUM_BATCH_ON, offset=OFFSET))


def _same_card(before, after, x, old_y, y):
    top = max(48, LIST_TOP + CARD_Y_TOLERANCE - min(old_y, y))
    old_name = before[old_y + top:old_y + 76, x:x + 150]
    name = after[y + top - CARD_Y_TOLERANCE:y + 78, x:x + 150]
    return cv2.matchTemplate(name, old_name, cv2.TM_CCOEFF_NORMED).max() >= 0.94


def _same_view(before, old_cards, after, cards):
    if len(old_cards) != len(cards):
        return False
    return all(
        x == px and abs(y - py) <= CARD_Y_TOLERANCE and cards[x, y] == old_cards[px, py]
        and _same_card(before, after, x, py, y)
        for (px, py), (x, y) in zip(sorted(old_cards), sorted(cards))
    )


def _stable_cards(ui):
    # Compare with the first settled candidate so small changes cannot accumulate across frames.
    settle = Timer(0.35, count=2).start()
    previous, previous_cards = None, {}
    cards = {}
    ready = False
    for _ in ui.loop(skip_first=False, timeout=5):
        ui.device.stuck_record_clear()
        if ui.ui_additional():
            previous_cards = cards = {}
            ready = False
            settle.reset()
            continue
        image = ui.device.image
        ready = _batch_ready(ui)
        cards = aquarium_cards(image) if ready else {}
        if cards and 'uncertain' not in cards.values() and _same_view(previous, previous_cards, image, cards):
            if settle.reached():
                return cards
        else:
            settle.reset()
            previous, previous_cards = image, cards
    logger.warning('水族馆列表未确认稳定（批量模式 %s，最后一帧卡片 %s）', ready, cards)
    return None


def _scroll_list(ui, direction, distance=144):
    """Return whether the list moved, or None when the viewport could not be verified."""
    before = ui.device.image
    old_cards = aquarium_cards(before)
    if not old_cards or not _batch_ready(ui):
        return None
    start, end = (835, 393), (835, 393 + distance * direction)
    if ui.config.Emulator_ControlMethod in ('uiautomator2', 'minitouch', 'scrcpy', 'MaaTouch', 'nemu_ipc'):
        ui.device.drag(start, end, segments=4, shake=(0, 0), point_random=(0, 0, 0, 0),
                       shake_random=(0, 0, 0, 0), hold_duration=0.28, name='AQUARIUM_SCROLL')
    else:
        ui.device.swipe(start, end, duration=0.3, name='AQUARIUM_SCROLL')
    cards = _stable_cards(ui)
    after = ui.device.image
    if not cards:
        return None
    ui.device.click_record_remove('AQUARIUM_SCROLL')
    if _same_view(before, old_cards, after, cards):
        return False
    # A shared card verifies coverage only if the drag could not skip a row of headers.
    overlap = [(abs(y - py) > CARD_Y_TOLERANCE, cards[x, y], old_cards[x, py])
               for x, y in cards for px, py in old_cards
               if x == px and -CARD_Y_TOLERANCE <= (y - py) * direction <= 210
               and _same_card(before, after, x, py, y)]
    if any(moved for moved, _, _ in overlap) and all(new == old for _, new, old in overlap):
        return True
    logger.warning('水族馆滚动后无法确认卡片连续或选中状态保留（滚动前 %s，滚动后 %s）', old_cards, cards)
    return None


def _select_visible(ui):
    for _ in range(8):
        before = ui.device.image
        cards = aquarium_cards(before)
        if not cards or 'uncertain' in cards.values() or not _batch_ready(ui):
            return None
        available = [(x, y) for (x, y), state in cards.items() if state == 'available']
        if not available:
            return 'selected' in cards.values()
        x, y = min(available, key=lambda point: (point[1], point[0]))
        box = (x + 40, y + 66, x + 112, y + 105)
        ui.device.click(Button(area=box, color=(), button=box, name=f'AQUARIUM_CARD_{x}_{y}'))
        for _ in ui.loop(skip_first=False, timeout=4):
            ui.device.stuck_record_clear()
            if ui.ui_additional():
                continue
            if _batch_ready(ui):
                cards = aquarium_cards(ui.device.image)
                if any(cx == x and abs(cy - y) <= CARD_Y_TOLERANCE and state == 'selected'
                       and _same_card(before, ui.device.image, x, y, cy)
                       for (cx, cy), state in cards.items()):
                    break
        else:
            logger.warning('水族馆卡片点击后未确认选中 (%s, %s)', x, y)
            return None
    return None


def _scan_list(ui, distance, reopen_if_unstable=False):
    if not _stable_cards(ui):
        if not reopen_if_unstable:
            return None
        logger.info('水族馆当前列表仍未稳定，重新进店后复扫')
        if not (_open_aquarium(ui) and _enable_batch(ui) and _stable_cards(ui)):
            return None

    # Two stationary drags establish each edge without assuming a row count.
    selected = False
    for direction in (1, -1):
        stationary = 0
        for _ in range(32):
            if direction == -1:
                visible = _select_visible(ui)
                if visible is None:
                    return None
                selected = selected or visible
            moved = _scroll_list(ui, direction, distance)
            if moved is None:
                return None
            stationary = 0 if moved else stationary + 1
            if stationary == 2:
                break
        else:
            logger.warning('水族馆列表未在滚动上限内到达边缘')
            return None
    return selected


def _enable_batch(ui):
    for _ in ui.loop(timeout=8):
        ui.device.stuck_record_clear()
        if ui.ui_additional():
            continue
        if _batch_ready(ui):
            return True
        if ui.ui_page_appear(page_resonance_aquarium_shop, offset=OFFSET):
            ui.appear_then_click(assets.AQUARIUM_BATCH_OFF, offset=OFFSET, interval=2)
    logger.warning('水族馆批量模式未就绪')
    return False


def _buy_all(ui):
    if not _enable_batch(ui):
        return False
    selected = _scan_list(ui, 144)
    if selected is None:
        logger.info('水族馆重新归顶并缩短拖动距离复扫')
        selected = _scan_list(ui, 80, reopen_if_unstable=True)
    if selected is None:
        return False
    if not selected:
        logger.info('水族馆鱼类今日已全部售罄')
        return True

    previous_amounts = None
    for _ in ui.loop(skip_first=False, timeout=5):
        ui.device.stuck_record_clear()
        if ui.ui_additional():
            previous_amounts = None
            continue
        if _batch_ready(ui) and ui.appear(assets.AQUARIUM_CONFIRM, offset=OFFSET):
            amounts = AMOUNTS_OCR.ocr(ui.device.image)
            if len(amounts) == 2 and all(amount.isascii() and amount.isdigit() for amount in amounts):
                balance, total = map(int, amounts)
                if amounts == previous_amounts and total > 0:
                    if total > balance:
                        logger.info('水族馆余额 %s，批量总价 %s，暂缓购买', balance, total)
                        return False
                    break
            previous_amounts = amounts
        else:
            previous_amounts = None
    else:
        logger.warning('水族馆购买按钮、余额或批量总价未确认，暂缓购买')
        return False

    before = ui.device.image
    selected_cards = [point for point, state in aquarium_cards(before).items() if state == 'selected']
    ui.device.click(assets.AQUARIUM_CONFIRM)
    saw_reward = False
    sold_image = None
    sold_cards = {}
    for _ in ui.loop(skip_first=False, timeout=12):
        ui.device.stuck_record_clear()
        if ui.appear(assets.AQUARIUM_REWARD, offset=OFFSET):
            saw_reward = True
        if ui.ui_additional():
            sold_cards = {}
            continue
        if ui.ui_page_appear(page_resonance_aquarium_shop, offset=OFFSET):
            cards = aquarium_cards(ui.device.image)
            if cards and all(state == 'sold_out' for state in cards.values()):
                if sold_cards and _same_view(sold_image, sold_cards, ui.device.image, cards) and (saw_reward or any(
                        cx == x and abs(y - cy) <= CARD_Y_TOLERANCE
                        and _same_card(before, ui.device.image, x, y, cy)
                        for x, y in selected_cards for cx, cy in cards)):
                    logger.info('水族馆批量买鱼已完成')
                    return True
                sold_image, sold_cards = ui.device.image, cards
                continue
        sold_cards = {}
    logger.warning('水族馆已点击确认购买，未核实售罄结算')
    return False


def maybe_buy_aquarium(ui, city, state_dir=STATE_DIR):
    if city != CAPE_CITY or getattr(ui.config, 'ResonanceTrade_BuyFishAtCape', False) is not True:
        return
    profile = Path(filepath_config(getattr(ui.config, 'config_name', '') or 'default')).stem
    legacy = Path(state_dir) / f'resonance_aquarium_{profile}.json'
    day = server_day_key()
    state = load_section(profile, 'aquarium', {}, state_dir=state_dir, legacy_path=legacy)
    if isinstance(state, dict) and state.get('day') == day:
        return
    try:
        if _open_aquarium(ui) and _buy_all(ui):
            save_section(profile, 'aquarium', {'day': day}, state_dir=state_dir)
        else:
            logger.warning('本次水族馆购买未完成，稍后停靠时可重试')
    finally:
        ui.ui_goto_main()
