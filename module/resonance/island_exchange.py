"""海岛兑换处 helpers for 雷索纳斯 海岛物语."""

from module.base.timer import Timer
from module.logger import logger
from module.resonance import assets
from module.resonance.page import page_resonance_island_exchange, page_resonance_island_hub


OFFSET = (5, 5)


def run_island_exchange_ball_purchase(ui):
    """Buy one 沙滩比赛用球 at 海岛兑换处 and return to the island hub.

    Pages:
        in: page_resonance_island_hub
        out: page_resonance_island_hub
    """
    ui.ui_ensure(page_resonance_island_exchange, skip_first_screenshot=False)
    opening = False
    purchased = False
    confirm_clicks = 0
    modal_timer = Timer(2)

    for _ in ui.loop(timeout=20):
        if ui.handle_reward_popup():
            if confirm_clicks and not purchased:
                purchased = True
                logger.info('已收到沙滩比赛用球兑换奖励')
            continue
        if purchased:
            if ui.appear(assets.ISLAND_EXCHANGE_CHECK, offset=OFFSET):
                break
            continue
        if ui.appear(assets.ISLAND_EXCHANGE_MODAL, offset=OFFSET):
            if not opening or confirm_clicks >= 2:
                if modal_timer.reached() and ui.appear_then_click(assets.ISLAND_EXCHANGE_CANCEL, offset=OFFSET, interval=2):
                    logger.warning('未收到兑换奖励，已取消确认框')
                    break
            elif ui.appear_then_click(assets.ISLAND_EXCHANGE_CONFIRM, offset=OFFSET, interval=2):
                confirm_clicks += 1
                modal_timer.reset()
            continue
        if confirm_clicks:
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

    ui.ui_ensure(page_resonance_island_hub, skip_first_screenshot=False)
    return purchased
