"""海岛兑换处 helpers for 雷索纳斯 海岛物语."""

import re

from module.base.timer import Timer
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.page import page_resonance_island_exchange, page_resonance_island_hub


OFFSET = (5, 5)
BALL_DAILY_STOCK = 5
BALL_QUOTA_AREA = (1142, 242, 1242, 266)
# Read the full label so clipped Chinese strokes do not decode as digits.
BALL_QUOTA_OCR = Ocr(BALL_QUOTA_AREA, threshold=150,
                     alphabet='当日剩余次0123456789', name='今日剩余排球')


def _ball_row(ui):
    row = assets.ISLAND_EXCHANGE_BALL_LOCATOR
    if ui.appear(row, offset=(-5, -5, 5, 428)):
        return row.button[1] - row.area[1]
    return None


def _read_ball_quota(ui, expected=None):
    timeout = Timer(4).start()
    page_seen = False
    for _ in ui.loop(timeout=timeout):
        if ui.appear(assets.ISLAND_EXCHANGE_CHECK, offset=OFFSET):
            page_seen = True
            dy = _ball_row(ui)
            if dy is None:
                # 列表切进来后要几百毫秒才画完；售罄时球会排在可用商品后面，
                # 只要在可见范围里就能被 _ball_row 找到。这里等它画出来，不主动下拉。
                continue
            if ui.appear(assets.ISLAND_EXCHANGE_SOLD_OUT, offset=(-5, dy - 5, 5, dy + 5)):
                return 0
            x1, y1, x2, y2 = BALL_QUOTA_AREA
            crop = ui.image_crop((x1, y1 + dy, x2, y2 + dy))
            match = re.fullmatch(r'当日剩余([0-5])次', BALL_QUOTA_OCR.ocr(crop, direct_ocr=True))
            if match and (expected is None or int(match[1]) == expected):
                return int(match[1])
    if page_seen and expected is None:
        # 页面已加载但等了 4 秒仍找不到排球行：按已售罄/今日不可兑换处理，
        # 不要再报「读不到」的失败。
        return 0
    return None


def run_island_exchange_ball_purchase(ui, daily_limit=1):
    """Buy up to today's configured total, including purchases made before this run."""
    daily_limit = max(1, min(BALL_DAILY_STOCK, daily_limit))
    ui.ui_ensure(page_resonance_island_exchange, skip_first_screenshot=False)
    purchased = 0
    try:
        remaining = _read_ball_quota(ui)
        if remaining is None:
            logger.warning('读不到排球兑换的当日剩余数量，停止购买')
            return 0
        needed = daily_limit - (BALL_DAILY_STOCK - remaining)
        if needed <= 0:
            logger.info('今日已达到沙滩比赛用球购买上限 %d 个', daily_limit)
        for attempt in range(needed):
            if not _exchange_one_ball(ui):
                break
            purchased += 1
            if attempt + 1 == needed:
                break
            remaining = _read_ball_quota(ui, expected=remaining - 1)
            if remaining is None:
                logger.warning('排球兑换次数未更新，停止继续购买')
                break
    finally:
        ui.ui_ensure(page_resonance_island_hub, skip_first_screenshot=False)
    return purchased


def _exchange_one_ball(ui):
    """Exchange once and wait for the reward and shop page before trying another."""
    opening = False
    purchased = False
    confirmed = False
    modal_timer = Timer(2)

    for _ in ui.loop(timeout=20):
        if ui.handle_reward_popup():
            if confirmed and not purchased:
                purchased = True
                logger.info('已收到沙滩比赛用球兑换奖励')
            continue
        if purchased:
            if ui.appear(assets.ISLAND_EXCHANGE_CHECK, offset=OFFSET):
                break
            continue
        if ui.appear(assets.ISLAND_EXCHANGE_MODAL, offset=OFFSET):
            if not opening or confirmed:
                if modal_timer.reached() and ui.appear_then_click(assets.ISLAND_EXCHANGE_CANCEL, offset=OFFSET, interval=2):
                    logger.warning('未收到兑换奖励，已取消确认框')
                    break
            elif ui.appear_then_click(assets.ISLAND_EXCHANGE_CONFIRM, offset=OFFSET, interval=2):
                confirmed = True
                modal_timer.reset()
            continue
        if confirmed:
            # The request may already have succeeded. Wait for its receipt.
            continue
        if ui.appear(assets.ISLAND_EXCHANGE_CHECK, offset=OFFSET):
            dy = _ball_row(ui)
            if dy is not None:
                offset = (-5, dy - 5, 5, dy + 5)
                if ui.appear(assets.ISLAND_EXCHANGE_SOLD_OUT, offset=offset):
                    break
                if ui.appear_then_click(assets.ISLAND_EXCHANGE_BUTTON, offset=offset, interval=2):
                    opening = True
                continue
            if not opening:
                logger.info('海岛兑换处未找到沙滩比赛用球')
                break
    else:
        logger.warning('海岛兑换处未能确认沙滩比赛用球兑换结果')

    return purchased
