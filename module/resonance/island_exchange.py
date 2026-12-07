"""海岛兑换处 helpers for 雷索纳斯 海岛物语."""

import re

from module.base.timer import Timer
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.page import page_resonance_island_exchange, page_resonance_island_hub


OFFSET = (5, 5)
BALL_DAILY_STOCK = 5
# Read the full label so clipped Chinese strokes do not decode as digits.
BALL_QUOTA_OCR = Ocr((1142, 242, 1242, 266), threshold=150,
                     alphabet='当日剩余次0123456789', name='今日剩余排球')


def _read_ball_quota(ui, expected=None):
    for _ in ui.loop(timeout=4):
        if ui.appear(assets.ISLAND_EXCHANGE_CHECK, offset=OFFSET) and ui.appear(assets.ISLAND_EXCHANGE_BALL_ROW, offset=OFFSET):
            match = re.fullmatch(r'当日剩余([0-5])次', BALL_QUOTA_OCR.ocr(ui.device.image))
            if match:
                quota = int(match[1])
                if expected is None or quota == expected:
                    return quota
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
            if ui.appear(assets.ISLAND_EXCHANGE_BALL_ROW, offset=OFFSET):
                if ui.appear_then_click(assets.ISLAND_EXCHANGE_BUTTON, offset=OFFSET, interval=2):
                    opening = True
                continue
            if not opening:
                logger.info('海岛兑换处未找到沙滩比赛用球')
                break
    else:
        logger.warning('海岛兑换处未能确认沙滩比赛用球兑换结果')

    return purchased
