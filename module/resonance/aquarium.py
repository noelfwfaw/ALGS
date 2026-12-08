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


OFFSET = (5, 5)
STATE_DIR = Path('config/state')
AMOUNTS_OCR = ResonanceOcr(
    [(1122, 20, 1258, 48), (995, 659, 1093, 686)], alphabet='0123456789',
    letter=(255, 255, 255), threshold=128, name='Aquarium balance and total',
)


def aquarium_cards(image):
    """Find visible card headers from the blue or selected gold side rails."""
    cards = {}
    for x in (670, 1064):
        rail = image[145:643, x - 179:x - 176].astype(np.int16)
        for color, selected in (((68, 153, 223), False), ((253, 183, 0), True)):
            matches = (np.abs(rail - color).max(axis=2) < 26).sum(axis=1) >= 2
            edges = np.flatnonzero(np.diff(np.r_[False, matches, False])) + 145
            for y, end in zip(edges[::2], edges[1::2]):
                # A clipped top hides the selected badge. At the bottom both badges must fit.
                if y == 145 or end - y < 110:
                    continue
                dx, dy = x - 670, int(y) - 148
                offset = (dx - 4, dy - 4, dx + 4, dy + 4)
                if assets.AQUARIUM_SOLD_OUT.match(image, offset=offset, similarity=0.88):
                    state = 'sold_out'
                elif selected:
                    state = ('selected' if assets.AQUARIUM_SELECTED.match(image, offset=offset, similarity=0.88)
                             else 'uncertain')
                else:
                    state = 'available'
                cards[x, int(y)] = state
    return cards


def _open_aquarium(ui):
    ui.ui_goto_main()
    for _ in ui.loop(skip_first=False, timeout=20):
        ui.device.stuck_record_clear()
        if ui.ui_loading_appear():
            ui.ui_wait_loading()
            continue
        if ui.ui_additional():
            continue
        if ui.ui_page_appear(page_resonance_aquarium_shop, offset=OFFSET):
            return True
        for page, button in (
            (page_resonance_aquarium_hub, assets.AQUARIUM_BUY_ENTRY),
            (page_resonance_city, assets.AQUARIUM_CITY_ENTRY),
            (page_main, assets.MAIN_VISIT_CITY),
        ):
            if ui.ui_page_appear(page, offset=OFFSET):
                ui.appear_then_click(button, offset=OFFSET, interval=2)
                break
    return False


def _batch_ready(ui):
    return (ui.ui_page_appear(page_resonance_aquarium_shop, offset=OFFSET)
            and ui.appear(assets.AQUARIUM_BATCH_ON, offset=OFFSET))


def _same_card(before, after, x, old_y, y):
    old_name = before[old_y + 48:old_y + 76, x:x + 150]
    name = after[y + 46:y + 78, x:x + 150]
    return cv2.matchTemplate(name, old_name, cv2.TM_CCOEFF_NORMED).max() >= 0.94


def _same_view(before, old_cards, after, cards):
    return old_cards == cards and all(_same_card(before, after, x, y, y) for x, y in cards)


def _stable_cards(ui):
    # Water and other background effects can keep changing after the cards stop.
    settle = Timer(0.35, count=2).start()
    previous, previous_cards = None, {}
    for _ in ui.loop(skip_first=False, timeout=5):
        ui.device.stuck_record_clear()
        if ui.ui_additional():
            previous_cards = {}
            settle.reset()
            continue
        image = ui.device.image
        cards = aquarium_cards(image) if _batch_ready(ui) else {}
        if cards and 'uncertain' not in cards.values() and _same_view(previous, previous_cards, image, cards):
            if settle.reached():
                return cards
        else:
            settle.reset()
        previous, previous_cards = image, cards
    logger.warning('水族馆列表滚动后未确认卡片稳定')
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
    overlap = [(y != py, cards[x, y], old_cards[x, py]) for x, y in cards for px, py in old_cards
               if x == px and 0 <= (y - py) * direction <= 210 and _same_card(before, after, x, py, y)]
    if any(moved for moved, _, _ in overlap) and all(new == old for _, new, old in overlap):
        return True
    logger.warning('水族馆滚动后无法确认卡片连续或选中状态保留')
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
                if any(cx == x and abs(cy - y) <= 2 and state == 'selected'
                       and _same_card(before, ui.device.image, x, y, cy)
                       for (cx, cy), state in cards.items()):
                    break
        else:
            logger.warning('水族馆卡片点击后未确认选中 (%s, %s)', x, y)
            return None
    return None


def _scan_list(ui, distance):
    if not _stable_cards(ui):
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


def _buy_all(ui):
    for _ in ui.loop(timeout=8):
        ui.device.stuck_record_clear()
        if ui.ui_additional():
            continue
        if _batch_ready(ui):
            break
        if ui.ui_page_appear(page_resonance_aquarium_shop, offset=OFFSET):
            ui.appear_then_click(assets.AQUARIUM_BATCH_OFF, offset=OFFSET, interval=2)
    else:
        logger.warning('水族馆批量模式未就绪')
        return False
    selected = _scan_list(ui, 144)
    if selected is None:
        logger.info('水族馆重新归顶并缩短拖动距离复扫')
        selected = _scan_list(ui, 80)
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
                if cards == sold_cards and (saw_reward or any(
                        (x, y) in cards and _same_card(before, ui.device.image, x, y, y) for x, y in selected_cards)):
                    logger.info('水族馆批量买鱼已完成')
                    return True
                sold_cards = cards
                continue
        sold_cards = {}
    logger.warning('水族馆已点击确认购买，未核实售罄结算')
    return False


def maybe_buy_aquarium(ui, city, state_dir=STATE_DIR):
    if city != CAPE_CITY or getattr(ui.config, 'ResonanceTrade_BuyFishAtCape', False) is not True:
        return
    profile = Path(filepath_config(getattr(ui.config, 'config_name', '') or 'default')).stem
    path = str(state_dir / f'resonance_aquarium_{profile}.json')
    day = server_day_key()
    if _read_json_dict(path).get('day') == day:
        return
    try:
        if _open_aquarium(ui) and _buy_all(ui):
            _write_json_dict({'day': day}, path)
        else:
            logger.warning('本次水族馆购买未完成，稍后停靠时可重试')
    finally:
        ui.ui_goto_main()
