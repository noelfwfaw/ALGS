"""Island investment automation at Cape City (海角城顺便投资海岛) for 雷索纳斯."""

import re

import cv2
import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.page import page_resonance_island_beach, page_resonance_island_revenue


OFFSET = (5, 5)
CAPE_CITY = '海角城'
SHARE_MAX = 35.0
TICKET_MAX = 2000.0
TAX_REDUCTION_MIN = -5.0

CARD_X_RANGES = ((612, 814), (830, 1032), (1048, 1250))
CARD_BUTTON_BOXES = ((642, 590, 779, 626), (862, 590, 998, 626), (1082, 590, 1219, 626))

INVEST_CN_OCR = Ocr([], lang='cnocr', letter=(255, 255, 255), threshold=128, name='Island invest text')
INVEST_NUM_OCR = Ocr([], lang='cnocr', letter=(255, 255, 255), threshold=128,
                     alphabet='0123456789/+-.,%', name='Island invest num')
INVEST_REMAINING_OCR = Ocr((1070, 152, 1245, 190), lang='cnocr', threshold=128, name='Island invest remaining')
INVEST_STAT_OCR = Ocr([], lang='cnocr', threshold=128, name='Island invest stat')


def _box_button(box, name):
    return Button(area=box, color=(), button=box, name=name)


def _upscale_2x(crop):
    return cv2.resize(crop, (crop.shape[1] * 2, crop.shape[0] * 2), interpolation=cv2.INTER_CUBIC)


def split_card_reward_lines(roi):
    """Split white reward lines inside one investment card ROI into `(y1, y2)` spans."""
    mask = roi.min(axis=2) > 155
    row_cnt = mask.sum(axis=1)
    spans = []
    start = None
    for y, count in enumerate(row_cnt):
        if count >= 4 and start is None:
            start = y
        elif count < 4 and start is not None:
            if y - start >= 6:
                spans.append((max(0, start - 3), min(roi.shape[0], y + 4)))
            start = None
    if start is not None and roi.shape[0] - start >= 6:
        spans.append((max(0, start - 3), roi.shape[0]))
    return spans


def parse_reward_lines(lines):
    """Parse reward lines (single or compound) into `(share, ticket, tax)` positive increments."""
    share = 0.0
    ticket = 0.0
    tax = 0.0
    for raw in lines:
        text = str(raw or '').replace(' ', '')
        m_share = re.search(r'([0-9]+(?:\.[0-9]+)?)\s*%?\s*分成', text)
        if m_share:
            share += float(m_share.group(1))
        m_ticket = re.search(r'([0-9]+(?:\.[0-9]+)?)\s*票价', text)
        if m_ticket:
            ticket += float(m_ticket.group(1))
        m_tax = re.search(r'-?\s*([0-9]+(?:\.[0-9]+)?)\s*%?\s*税率', text)
        if m_tax:
            tax += float(m_tax.group(1))
    return share, ticket, tax


def read_invest_remaining(image):
    """Read `剩余投资次数` on the island investment screen, or None if unreadable."""
    text = str(INVEST_REMAINING_OCR.ocr(image) or '')
    digits = re.findall(r'\d+', text)
    return int(digits[-1]) if digits else None


def read_invest_gold(image):
    """Read top-right gold balance on the island investment screen, or None."""
    crop = _upscale_2x(image[20:52, 1135:1248])
    raw = INVEST_NUM_OCR.ocr([crop], direct_ocr=True)
    text = raw[0] if isinstance(raw, list) and raw else str(raw or '')
    digits = ''.join(ch for ch in text if ch.isdigit())
    return int(digits) if digits else None


def _parse_stat_float(text):
    normalized = re.sub(r'(?<=\d):(?=\d)', '.', str(text or '').replace(',', ''))
    match = re.search(r'-?\d+(?:\.\d+)?', normalized)
    return float(match.group(0)) if match else None


def read_invest_stats(image):
    """Read current `(分成比例, 纳税减少比率, 票价提升)` stats from the summary bar."""
    crops = [
        image[198:238, 860:992],
        image[198:238, 992:1122],
        image[198:238, 1122:1255],
    ]
    res = INVEST_STAT_OCR.ocr(crops, direct_ocr=True)
    if not isinstance(res, list):
        res = [res]
    vals = [_parse_stat_float(res[i] if i < len(res) else '') for i in range(3)]
    return {'share': vals[0], 'tax': vals[1], 'ticket': vals[2]}


def read_invest_cards(image):
    """OCR all 3 investment cards into a list of parsed option dicts."""
    cards = []
    for index, (cx1, cx2) in enumerate(CARD_X_RANGES):
        cost_raw = INVEST_CN_OCR.ocr([_upscale_2x(image[460:492, cx1:cx2])], direct_ocr=True)
        cost_text = cost_raw[0] if isinstance(cost_raw, list) and cost_raw else str(cost_raw or '')
        cost_digits = re.findall(r'\d+(?:[,，]\d{3})*', re.sub(r'\s+', '', cost_text))
        cost = int(re.sub(r'[,，]', '', cost_digits[0])) if len(cost_digits) == 1 else None

        roi = image[495:580, cx1 + 26:cx2]
        spans = split_card_reward_lines(roi)
        if spans:
            crops = [_upscale_2x(roi[y1:y2, :]) for y1, y2 in spans]
            lines = INVEST_CN_OCR.ocr(crops, direct_ocr=True)
            if not isinstance(lines, list):
                lines = [lines]
        else:
            lines = []
        share, ticket, tax = parse_reward_lines(lines)
        cards.append({
            'index': index,
            'cost': cost,
            'share': share,
            'ticket': ticket,
            'tax': tax,
            'lines': lines,
        })
    return cards


def choose_best_invest_card(cards, stats, gold):
    """Choose best affordable card with uncapped gain matching `分成 > 票价 > 税率`."""
    if gold is None or not stats or any(stats.get(key) is None for key in ('share', 'ticket', 'tax')):
        return None

    share_rem = max(0.0, SHARE_MAX - stats['share'])
    ticket_rem = max(0.0, TICKET_MAX - stats['ticket'])
    # 面板显示纳税减少比率，-5% 时游戏提示「税率已经降到最低」。
    tax_rem = max(0.0, stats['tax'] - TAX_REDUCTION_MIN)

    best_card = None
    best_key = None
    for card in cards:
        cost = card.get('cost')
        if cost is None or not 0 < cost <= gold:
            continue
        eff_share = min(card.get('share', 0.0), share_rem)
        eff_ticket = min(card.get('ticket', 0.0), ticket_rem)
        eff_tax = min(card.get('tax', 0.0), tax_rem)
        if eff_share <= 0 and eff_ticket <= 0 and eff_tax <= 0:
            continue
        score = (eff_share, eff_ticket, eff_tax, -cost, -card.get('index', 0))
        if best_key is None or score > best_key:
            best_key = score
            best_card = card
    return best_card


def run_island_invest(ui):
    """Navigate to Cape City / Island investment tab and invest once if eligible."""
    ui.goto_island_hub()
    ui.ui_ensure(page_resonance_island_beach, skip_first_screenshot=False)
    ui.ui_ensure(page_resonance_island_revenue, skip_first_screenshot=False)

    tab_retry = Timer(1.5)
    for _ in ui.loop(timeout=12):
        if ui.appear(assets.ISLAND_INVEST_TAB_CHECK, offset=OFFSET):
            break
        if ui.appear(assets.ISLAND_REVENUE_CHECK, offset=OFFSET) and tab_retry.reached():
            ui.device.click(assets.ISLAND_INVEST_TAB_CHECK)
            tab_retry.reset()
    else:
        logger.warning('未能切换到海岛投资页签，跳过本次投资')
        ui.ui_goto_main()
        return False

    remaining = read_invest_remaining(ui.device.image)
    if not remaining:
        logger.info('海岛剩余投资次数为 0 或无法确认，跳过海岛投资')
        ui.ui_goto_main()
        return False

    stats = read_invest_stats(ui.device.image)
    gold = read_invest_gold(ui.device.image)
    cards = read_invest_cards(ui.device.image)
    best = choose_best_invest_card(cards, stats, gold=gold)
    if best is None:
        logger.info('海岛投资属性已全部达到上限或余额/选项不可用（%s），跳过海岛投资', stats)
        ui.ui_goto_main()
        return False

    logger.info(
        '海岛投资选择卡位 %d（费用 %s，分成+%.2f%%，票价+%.0f，税率-%.2f%%）',
        best['index'] + 1, best['cost'], best['share'], best['ticket'], best['tax'],
    )
    invested = False
    answered = False
    # 降税已无收益时，只允许本次选中的复合卡为了未满的分成或票价继续投资。
    confirm_limit = best['tax'] > 0 and (
        (best['share'] > 0 and stats['share'] < SHARE_MAX)
        or (best['ticket'] > 0 and stats['ticket'] < TICKET_MAX)
    )
    card_btn = _box_button(CARD_BUTTON_BOXES[best['index']], f"ISLAND_INVEST_CARD_{best['index']}")
    ui.device.click(card_btn)
    for _ in ui.loop(skip_first=False, timeout=15):
        if ui.appear(assets.ISLAND_INVEST_SUCCESS, offset=OFFSET):
            invested = True
            ui.appear_then_click(assets.ISLAND_INVEST_SUCCESS, offset=OFFSET, interval=1.5)
            continue
        if not invested and not answered and ui.handle_island_invest_tax_limit(confirm=confirm_limit):
            answered = True
            continue
        if ui.appear(assets.ISLAND_INVEST_TAB_CHECK, offset=OFFSET):
            if invested or (answered and not confirm_limit):
                break
            current = read_invest_remaining(ui.device.image)
            if current is not None and current < remaining:
                invested = True
                break

    logger.info('海岛投资完成' if invested else '海岛投资结果未确认，继续后续跑商')
    ui.ui_goto_main()
    return invested
