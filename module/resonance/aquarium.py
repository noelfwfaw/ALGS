"""Cape City aquarium bulk purchasing during caravan trading."""

from pathlib import Path

import cv2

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
    """Find full card headers in both columns, keyed by gold icon position."""
    cards = {}
    for left in (667, 1061):
        hits = assets.TEMPLATE_AQUARIUM_CARD_GOLD.match_multi(
            image[236:641, left:left + 28], similarity=0.89, threshold=8,
        )
        for hit in hits:
            x, y = hit.area[:2]
            x, y = x + left, y + 236
            dx, dy = x - 670, y - 240
            offset = (dx - 3, dy - 3, dx + 3, dy + 3)
            if assets.AQUARIUM_SOLD_OUT.match(image, offset=offset, similarity=0.88):
                state = 'sold_out'
            elif assets.AQUARIUM_SELECTED.match(image, offset=offset, similarity=0.88):
                state = 'selected'
            else:
                state = 'available'
            cards[x, y] = state
    return cards


def _open_aquarium(ui):
    ui.ui_goto_main()
    for _ in ui.loop(skip_first=False, timeout=20):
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
    name = after[y - 45:y - 16, x:x + 170]
    old_name = before[old_y - 45:old_y - 16, x:x + 170]
    return cv2.norm(name, old_name, cv2.NORM_L1) < 2 * name.size


def _same_view(before, old_cards, after, cards):
    return old_cards == cards and all(_same_card(before, after, x, y, y) for x, y in cards)


def _stable_cards(ui):
    # Water and other background effects can keep changing after the cards stop.
    settle = Timer(0.35, count=2).start()
    previous, previous_cards = None, {}
    for _ in ui.loop(skip_first=False, timeout=5):
        ui.device.stuck_record_clear()
        image = ui.device.image
        cards = aquarium_cards(image) if _batch_ready(ui) else {}
        if cards and _same_view(previous, previous_cards, image, cards):
            if settle.reached():
                return cards
        else:
            settle.reset()
        previous, previous_cards = image, cards
    logger.warning('水族馆列表滚动后未确认卡片稳定')
    return None


def _scroll_list(ui, direction):
    """Return whether the list moved, or None when the viewport could not be verified."""
    before = ui.device.image
    old_cards = aquarium_cards(before)
    if not old_cards or not _batch_ready(ui):
        return None
    ui.device.swipe((835, 393 - 72 * direction), (835, 393 + 72 * direction),
                    duration=0.65, name='AQUARIUM_SCROLL')
    cards = _stable_cards(ui)
    after = ui.device.image
    if not cards:
        return None
    if _same_view(before, old_cards, after, cards):
        ui.device.click_record_remove('AQUARIUM_SCROLL')
        return False
    # An overlapping row confirms the direction of movement, even with inertial scrolling.
    if any(x == px and (y - py) * direction > 0 and _same_card(before, after, x, py, y)
           for x, y in cards for px, py in old_cards):
        ui.device.click_record_remove('AQUARIUM_SCROLL')
        return True
    logger.warning('水族馆滚动后未找到可核对的重叠卡片')
    return None


def _select_visible(ui):
    cards = aquarium_cards(ui.device.image)
    if not cards or not _batch_ready(ui):
        return None
    for x, y in sorted(cards, key=lambda point: (point[1], point[0])):
        state = cards.get((x, y))
        if state is None:
            return None
        if state != 'available':
            continue
        box = (x + 40, y - 26, x + 112, y + 13)
        ui.device.click(Button(area=box, color=(), button=box, name=f'AQUARIUM_CARD_{x}_{y}'))
        for _ in ui.loop(skip_first=False, timeout=4):
            if _batch_ready(ui):
                cards = aquarium_cards(ui.device.image)
                if cards.get((x, y)) == 'selected':
                    break
        else:
            return None
    return 'selected' in cards.values()


def _buy_all(ui):
    for _ in ui.loop(timeout=8):
        if _batch_ready(ui):
            break
        if ui.ui_page_appear(page_resonance_aquarium_shop, offset=OFFSET):
            ui.appear_then_click(assets.AQUARIUM_BATCH_OFF, offset=OFFSET, interval=2)
    else:
        return False
    if not _stable_cards(ui):
        return False

    # Two stationary drags establish each edge without assuming a row count.
    stationary = 0
    for _ in range(20):
        moved = _scroll_list(ui, 1)
        if moved is None:
            return False
        stationary = 0 if moved else stationary + 1
        if stationary == 2:
            break
    else:
        return False

    selected = False
    stationary = 0
    for _ in range(20):
        visible = _select_visible(ui)
        if visible is None:
            return False
        selected = selected or visible
        moved = _scroll_list(ui, -1)
        if moved is None:
            return False
        stationary = 0 if moved else stationary + 1
        if stationary == 2:
            break
    else:
        return False
    if not selected:
        logger.info('水族馆鱼类今日已全部售罄')
        return True

    amounts = AMOUNTS_OCR.ocr(ui.device.image)
    if len(amounts) != 2 or not all(amount.isascii() and amount.isdigit() for amount in amounts):
        logger.warning('无法确认水族馆余额或批量总价，暂缓购买')
        return False
    balance, total = map(int, amounts)
    if not 0 < total <= balance:
        logger.info('水族馆余额 %s，批量总价 %s，暂缓购买', balance, total)
        return False
    selected_at_bottom = 'selected' in aquarium_cards(ui.device.image).values()
    if not _batch_ready(ui):
        return False
    if ui.appear(assets.AQUARIUM_CONFIRM, offset=OFFSET):
        ui.device.click(assets.AQUARIUM_CONFIRM)
    else:
        return False
    saw_reward = False
    for _ in ui.loop(skip_first=False, timeout=12):
        if ui.appear(assets.AQUARIUM_REWARD, offset=OFFSET):
            saw_reward = True
        if ui.ui_additional():
            continue
        if ui.ui_page_appear(page_resonance_aquarium_shop, offset=OFFSET):
            cards = aquarium_cards(ui.device.image)
            if (saw_reward or selected_at_bottom) and cards and all(state == 'sold_out' for state in cards.values()):
                logger.info('水族馆批量买鱼已完成')
                return True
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
