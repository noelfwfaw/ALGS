"""Island story (海岛物语 & 垃圾压缩机前置清理) for 雷索纳斯."""

import re

import cv2

from module.base.button import Button
from module.base.timer import Timer
from module.base.utils import load_image
from module.exception import GamePageUnknownError, GameStuckError
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.island_exchange import run_island_exchange_ball_purchase
from module.resonance.island_friends import TOAST_OCR, run_island_friends
from module.resonance.island_invest import run_island_invest
from module.resonance.island_volleyball import run_beach_volleyball
from module.resonance.page import (
    page_resonance_garbage, page_resonance_island_beach, page_resonance_island_garbage,
    page_resonance_island_hub, page_resonance_island_promo, page_resonance_island_revenue, page_resonance_terminal,
)
from module.resonance.passenger_state import passenger_due
from module.resonance.resonance_ui import ResonanceUI
from module.resonance.trade_parse import parse_fraction_text


class IslandGarbageStorageOcr(Ocr):
    def pre_process(self, image):
        # The blue panel stays dark in red, while both red and white digits are bright.
        return cv2.convertScaleAbs(255 - image[:, :, 0], alpha=255 / self.threshold)


OFFSET = (5, 5)
PROMO_TOURIST_OCR = Ocr((1145, 22, 1268, 44), threshold=128, alphabet='0123456789/',
                        name='Island tourists', use_preprocess=True)
PROMO_FLYER_OCR = Ocr((980, 18, 1085, 58), threshold=128, alphabet='0123456789', name='Island flyers')
PROMO_AD_OCR = Ocr((820, 18, 930, 58), threshold=128, alphabet='0123456789', name='Island ad tickets')
BEACH_INCOME_OCR = Ocr((125, 650, 248, 686), threshold=128, alphabet='0123456789', name='Island income')
OWN_GARBAGE_STORAGE_OCR = IslandGarbageStorageOcr(
    (1135, 175, 1245, 210), lang='cnocr', threshold=128,
    alphabet='0123456789/', name='Island own garbage storage',
)
OWN_GARBAGE_ROI = (0, 480, 500, 720)

PROMO_CARD_BOXES = {
    'promotion': (160, 440, 340, 580),
    'theme': (550, 440, 730, 580),
    'celebrity': (940, 440, 1120, 580),
}
PROMO_METHOD_TABS = {
    'flyer': (520, 232, 650, 262),
    'ad_ticket': (705, 232, 845, 262),
}
SIDEBAR_ROI = (10, 80, 260, 715)
ISLAND_CARD_ROI = (15, 240, 220, 700)
# Lives in the ResonanceTrade task, so it is read through `config.cross_get`.
RECYCLE_AT_WILDERNESS = 'ResonanceTrade.ResonanceTrade.RecycleAtWilderness'


def _box_button(box, name):
    return Button(area=box, color=(), button=box, name=name)


def is_promo_method_selected(image, method):
    """Return True when the requested promotion tab (white selected pill) is active."""
    x1, y1, x2, y2 = PROMO_METHOD_TABS[method]
    return float(image[y1:y2, x1:x2].mean()) > 215.0


def read_promo_tourists(image):
    """Read the tourist count and capacity from the promotion page."""
    count = parse_fraction_text(PROMO_TOURIST_OCR.ocr(image))
    return count if count and 0 <= count[0] <= count[1] and count[1] > 0 else None


def is_promo_park_full_toast(image):
    """Return True when the center dark toast banner indicates 游客已满."""
    band = image[336:384, 400:880]
    if float(band.mean()) >= 80.0:
        return False
    text = str(TOAST_OCR.ocr(image))
    return any(keyword in text for keyword in ('游客', '已满'))


def read_promo_stock(image, method):
    """Return flyer or ad-ticket stock from promotion header, or None."""
    ocr_obj = PROMO_AD_OCR if method == 'ad_ticket' else PROMO_FLYER_OCR
    digits = re.findall(r'\d+', str(ocr_obj.ocr(image)))
    return int(digits[0]) if digits else None


def read_beach_income(image):
    """Return accumulative 今日收益 gold amount on own island beach, or None."""
    digits = re.findall(r'\d+', str(BEACH_INCOME_OCR.ocr(image)))
    return int(digits[0]) if digits else None


def find_sidebar_template(image, template, roi):
    """Match a template inside `roi` and return a full-screen clickable Button, or None."""
    rx1, ry1, rx2, ry2 = roi
    score, button = template.match_result(image[ry1:ry2, rx1:rx2])
    if score <= 0.85:
        return None
    return button.move((rx1, ry1))


def find_own_garbage_icon(image, threshold=0.78):
    """Locate own island garbage icon in bottom-left of beach via multi-scale template matching."""
    rx1, ry1, rx2, ry2 = OWN_GARBAGE_ROI
    roi = image[ry1:ry2, rx1:rx2]
    tpl = load_image(assets.TEMPLATE_ISLAND_OWN_GARBAGE.file)
    best_val = 0.0
    best_box = None
    for idx in range(13):
        scale = 0.45 + 0.05 * idx
        tw = max(8, int(round(tpl.shape[1] * scale)))
        th = max(8, int(round(tpl.shape[0] * scale)))
        if th > roi.shape[0] or tw > roi.shape[1]:
            continue
        interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
        resized = cv2.resize(tpl, (tw, th), interpolation=interp)
        res = cv2.matchTemplate(roi, resized, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val > best_val:
            best_val = float(max_val)
            x, y = int(max_loc[0]), int(max_loc[1])
            best_box = (rx1 + x, ry1 + y, rx1 + x + tw, ry1 + y + th)
    if best_box is None or best_val < threshold:
        return None
    return _box_button(best_box, 'ISLAND_OWN_GARBAGE_ENTRY')


def read_own_garbage_storage(image):
    """Parse `(cur, cap)` from `压缩垃圾暂存区` on the garbage overview panel, or None."""
    return parse_fraction_text(OWN_GARBAGE_STORAGE_OCR.ocr(image))


def load_garbage_clean_record():
    """Return the daily garbage-clean record helpers shared with 荒原站 recycling.

    The record is owned by `module.resonance.wilderness_recycle`, so the free
    and the paid cleanup share one 05:00 day boundary. Imported on demand
    because only the paid path needs it.
    """
    from module.resonance.wilderness_recycle import is_garbage_cleaned_today, mark_garbage_cleaned
    return is_garbage_cleaned_today, mark_garbage_cleaned


class ResonanceIsland(ResonanceUI):
    """Train garbage compactor pre-clean + 海岛物语 daily routine."""

    def is_recycle_at_wilderness(self):
        """Return True when trading recycles the garbage at 荒原站 for this config.

        The switch belongs to the ResonanceTrade task, and binding only covers
        this task's own groups, so it has to be read through `cross_get`.
        """
        cross_get = getattr(self.config, 'cross_get', None)
        if not callable(cross_get):
            return False
        return bool(cross_get(RECYCLE_AT_WILDERNESS, False))

    def clean_train_garbage_once(self):
        """Run the paid train-car cleanup at most once per 05:00 day.

        The daily mark is shared with the free 荒原站 recycling, so whichever
        mode ran first today blocks the other. `clean_train_garbage()` returns
        only after the compactor is confirmed cleared or empty, so a failure
        raises before the mark and the next run may retry.

        Pages:
            in: any known page
            out: page_resonance_garbage
        """
        config_name = getattr(self.config, 'config_name', '') or 'default'
        is_cleaned_today, mark_cleaned = load_garbage_clean_record()
        if is_cleaned_today(config_name):
            logger.info('今日列车垃圾已清理过，跳过车厢付费清理')
            return
        self.clean_train_garbage()
        mark_cleaned(config_name)
        logger.info('车厢付费清理完成，已记录今日清理')

    def clean_train_garbage(self):
        """Clear compressed garbage blocks in train maintenance before visiting friends.

        Pages:
            in: any known page
            out: page_resonance_garbage
        """
        self.ui_ensure(page_resonance_garbage, skip_first_screenshot=False)
        cleared = False
        empty_timer = Timer(1.2, count=2).start()
        for _ in self.loop(timeout=25):
            if (
                self.appear(assets.GARBAGE_CONFIRM_MODAL, offset=(120, 10))
                or self.appear(assets.GARBAGE_CONFIRM_OK, offset=OFFSET)
            ):
                if self.appear_then_click(assets.GARBAGE_CONFIRM_OK, offset=OFFSET, interval=2):
                    cleared = True
                    empty_timer.reset()
                continue
            if self.appear_then_click(assets.GARBAGE_CLEAR_ALL, offset=OFFSET, interval=2):
                empty_timer.reset()
                continue
            if self.appear(assets.GARBAGE_CHECK, offset=OFFSET):
                if empty_timer.reached():
                    logger.info('列车垃圾压缩机清理完成' if cleared else '列车垃圾暂存区已为空')
                    return
                continue
            empty_timer.reset()
        raise GameStuckError('Train garbage compactor cleanup timed out')

    def goto_island_hub(self):
        """Navigate from terminal into 海岛物语 hub.

        Pages:
            in: any known page
            out: page_resonance_island_hub
        """
        if self.appear(assets.ISLAND_HUB_CHECK, offset=OFFSET):
            return
        self.ui_ensure(page_resonance_terminal, skip_first_screenshot=False)
        click_timer = Timer(1.5)
        swipe_timer = Timer(1.5).start()
        for _ in self.loop(timeout=30):
            if self.appear(assets.ISLAND_HUB_CHECK, offset=OFFSET):
                return
            if self.appear(assets.OP_BACK, offset=OFFSET):
                card = find_sidebar_template(self.device.image, assets.TEMPLATE_ISLAND_ENTRY_TAB, ISLAND_CARD_ROI)
                if card is not None:
                    if click_timer.reached():
                        self.device.click(card)
                        click_timer.reset()
                    continue
                biz = find_sidebar_template(self.device.image, assets.TEMPLATE_TERMINAL_BIZ_TAB, SIDEBAR_ROI)
                if biz is not None:
                    if click_timer.reached():
                        self.device.click(biz)
                        click_timer.reset()
                    continue
                if swipe_timer.reached():
                    self.device.swipe((120, 620), (120, 220), duration=0.4, name='TERMINAL_SIDEBAR_UP')
                    swipe_timer.reset()
        raise GameStuckError('Did not enter 海岛物语 hub')

    def _should_skip_promotion(self, method):
        """Only spend when both available space and stock can be confirmed."""
        count = read_promo_tourists(self.device.image)
        if count is None:
            logger.warning('未能识别海岛游客人数，跳过海岛宣传')
            return True
        if count[0] == count[1]:
            logger.info('海岛游客已满，跳过海岛宣传')
            return True
        stock = read_promo_stock(self.device.image, method)
        if not stock:
            logger.info('海岛宣传道具 (%s) 无库存或无法确认，跳过海岛宣传', method)
            return True
        return False

    def has_tourist_space(self):
        """Check current tourist space for passenger routing and return to the train."""
        try:
            self.goto_island_hub()
            self.ui_ensure(page_resonance_island_promo, skip_first_screenshot=False)
            count = read_promo_tourists(self.device.image)
            return count is not None and count[0] < count[1]
        except (GameStuckError, GamePageUnknownError):
            logger.info('未能查看海岛游客人数，保留原客运路线')
            return False
        finally:
            self.ui_goto_main()

    def run_promotion(self):
        """Execute 海岛宣传 with configured promotion card, method tab, and MAX quantity.

        Pages:
            in: page_resonance_island_hub
            out: page_resonance_island_hub
        """
        promo_type = getattr(self.config, 'ResonanceIsland_PromotionType', 'promotion')
        method = getattr(self.config, 'ResonanceIsland_PromotionMethod', 'flyer')
        if promo_type == 'none':
            return
        cross_get = getattr(self.config, 'cross_get', None)
        if (callable(cross_get) and cross_get('ResonanceTrade.Scheduler.Enable', False)
                and passenger_due(self.config, enabled=cross_get('ResonanceTrade.ResonanceTrade.Passenger', False))):
            logger.info('客运仍有未完成行程，海岛暂缓使用传单和广告投放券')
            return
        self.ui_ensure(page_resonance_island_promo, skip_first_screenshot=False)
        if self._should_skip_promotion(method):
            self.ui_ensure(page_resonance_island_hub, skip_first_screenshot=False)
            return

        submitted = False
        aborted = False
        max_clicked = False
        result_clicks = 0
        confirm_timer = Timer(5.0)
        card_timer = Timer(1.5).start()
        for _ in self.loop(timeout=30):
            if self.handle_reward_popup():
                continue
            if self.appear(assets.ISLAND_PROMO_RESULT, offset=OFFSET):
                submitted = True
                if result_clicks < 2:
                    if self.appear_then_click(assets.ISLAND_PROMO_RESULT, offset=OFFSET, interval=1):
                        result_clicks += 1
                else:
                    self.appear_then_click(assets.ISLAND_PROMO_GO_REVENUE, offset=OFFSET, interval=2)
                continue
            if (submitted or aborted) and (
                self.appear(assets.ISLAND_PROMO_CHECK, offset=OFFSET)
                or self.appear(assets.ISLAND_BEACH_CHECK, offset=OFFSET)
                or self.appear(assets.ISLAND_HUB_CHECK, offset=OFFSET)
            ):
                break
            if self.appear(assets.ISLAND_PROMO_MODAL, offset=OFFSET):
                if not aborted and is_promo_park_full_toast(self.device.image):
                    logger.info('海岛宣传提示游客已满，取消并跳过海岛宣传')
                    aborted = True
                if aborted or (submitted and confirm_timer.reached()):
                    if not aborted:
                        logger.warning('海岛宣传确认未生效，取消并跳过海岛宣传')
                        aborted = True
                    self.appear_then_click(assets.ISLAND_PROMO_CANCEL, offset=OFFSET, interval=1.5)
                    continue
                if submitted:
                    continue
                if not is_promo_method_selected(self.device.image, method):
                    self.device.click(_box_button(PROMO_METHOD_TABS[method], f'PROMO_TAB_{method}'))
                    continue
                if not max_clicked:
                    # The game returns surplus items after the island fills.
                    max_clicked = self.appear_then_click(assets.ISLAND_PROMO_MAX, offset=OFFSET, interval=1)
                    continue
                if self.appear_then_click(assets.ISLAND_PROMO_CONFIRM, offset=OFFSET, interval=2):
                    submitted = True
                    confirm_timer.reset()
                continue
            if (
                self.appear(assets.ISLAND_PROMO_CHECK, offset=OFFSET)
                and not submitted
                and not aborted
                and card_timer.reached()
            ):
                if self._should_skip_promotion(method):
                    break
                self.device.click(_box_button(PROMO_CARD_BOXES[promo_type], f'PROMO_CARD_{promo_type}'))
                card_timer.reset()
                continue

        self.ui_ensure(page_resonance_island_hub, skip_first_screenshot=False)

    def collect_daily_income(self):
        """Open 今日收益 -> 营收概览 and collect income, then return to beach.

        Pages:
            in: page_resonance_island_beach
            out: page_resonance_island_beach
        """
        self.ui_ensure(page_resonance_island_beach, skip_first_screenshot=False)
        income = read_beach_income(self.device.image)
        if income == 0:
            logger.info('海岛今日收益为 0，跳过收钱')
            return
        self.ui_ensure(page_resonance_island_revenue, skip_first_screenshot=False)
        collected = False
        settle = Timer(6.0).start()
        for _ in self.loop(timeout=15):
            if self.handle_reward_popup():
                collected = True
                settle.reset()
                continue
            if collected and self.appear(assets.ISLAND_REVENUE_CHECK, offset=OFFSET):
                break
            if self.appear_then_click(assets.ISLAND_REVENUE_COLLECT, offset=OFFSET, interval=2):
                settle.reset()
                continue
            if settle.reached():
                break
        self.ui_ensure(page_resonance_island_beach, skip_first_screenshot=False)

    def collect_own_island_garbage(self):
        """Open own island garbage overview from bottom-left icon and tap `一键收取` (no popup)."""
        if self.device.image is None:
            return False
        click_timer = Timer(1.5)
        miss_timer = Timer(3.0).start()
        for _ in self.loop(timeout=12):
            if self.appear(assets.ISLAND_GARBAGE_OVERVIEW_CHECK, offset=OFFSET):
                break
            if self.appear(assets.ISLAND_BEACH_CHECK, offset=OFFSET):
                icon_btn = find_own_garbage_icon(self.device.image)
                if icon_btn is not None:
                    miss_timer.reset()
                    if click_timer.reached():
                        self.device.click(icon_btn)
                        click_timer.reset()
                elif miss_timer.reached():
                    logger.warning('海岛左下角未找到自己海岛的垃圾图标，跳过自己海岛垃圾收取')
                    return False
                continue
        else:
            logger.warning('未能打开自己海岛垃圾产出总览界面')
            return False

        collected = False
        before = None
        for _ in self.loop(timeout=10):
            current = (read_own_garbage_storage(self.device.image)
                       if self.appear(assets.ISLAND_GARBAGE_OVERVIEW_CHECK, offset=OFFSET) else None)
            if current is None:
                continue
            if before is not None:
                if current[1] == before[1] and current[0] < before[0]:
                    collected = True
                    break
            elif current[0] == 0:
                logger.info('自己海岛垃圾暂存区为空，跳过收取')
                break
            elif self.appear_then_click(assets.ISLAND_GARBAGE_COLLECT, offset=OFFSET, interval=2):
                before = current
        else:
            logger.warning('未能确认自己海岛垃圾收取，返回沙滩')

        if collected:
            logger.info('自己海岛垃圾一键收取完成')
        self.ui_ensure(page_resonance_island_beach, skip_first_screenshot=False)
        return collected

    def invest_island_once(self):
        """Run one Cape City / Island investment visit and return to main."""
        return run_island_invest(self)

    def clean_friend_islands_only(self):
        """Enter 海岛物语 beach, collect own garbage first, then clean friends, and return count."""
        self.goto_island_hub()
        self.ui_ensure(page_resonance_island_beach, skip_first_screenshot=False)
        own_collected = self.collect_own_island_garbage()
        cleaned = run_island_friends(self, fight=False, clean=True, arrest=False)
        self.ui_goto_main()
        return cleaned + (1 if own_collected else 0)

    def run(self):
        promo_type = getattr(self.config, 'ResonanceIsland_PromotionType', 'promotion')
        play_vb = getattr(self.config, 'ResonanceIsland_PlayVolleyball', True)
        buy_vb_ball = play_vb and getattr(self.config, 'ResonanceIsland_BuyVolleyballBall', False) is True
        collect_own = getattr(self.config, 'ResonanceIsland_CollectOwnGarbage', True)
        collect_income = getattr(self.config, 'ResonanceIsland_CollectIncome', True)
        friend_fight = getattr(self.config, 'ResonanceIsland_FriendFight', True)
        friend_arrest = getattr(self.config, 'ResonanceIsland_FriendArrest', False)
        friend_clean = getattr(self.config, 'ResonanceIsland_FriendClean', True)

        config_name = getattr(self.config, 'config_name', '') or 'default'
        if self.is_recycle_at_wilderness():
            is_cleaned_today, _ = load_garbage_clean_record()
            if is_cleaned_today(config_name):
                logger.info('跑商顺路荒原站免费回收今日已完成，海岛跳过车厢付费清理与好友清扫')
                friend_clean = False
            else:
                logger.info('已开启跑商顺路荒原站回收，海岛跳过车厢付费清理')
        else:
            self.clean_train_garbage_once()

        if promo_type != 'none' or play_vb or collect_own or collect_income or friend_fight or friend_clean:
            self.goto_island_hub()
            if promo_type != 'none':
                self.run_promotion()
            if play_vb:
                match_limit = getattr(self.config, 'ResonanceIsland_VolleyballMatchesPerDay', 'auto')
                ball_limit = 0
                if buy_vb_ball:
                    ball_limit = int(getattr(self.config, 'ResonanceIsland_VolleyballBallsPerDay', 1))
                    run_island_exchange_ball_purchase(self, daily_limit=ball_limit)
                if match_limit == 'auto' and not ball_limit:
                    run_beach_volleyball(self)
                else:
                    matches = 3 + ball_limit if match_limit == 'auto' else int(match_limit)
                    run_beach_volleyball(self, daily_limit=matches, use_stock=True)
            if collect_own or collect_income or friend_fight or friend_clean:
                self.ui_ensure(page_resonance_island_beach, skip_first_screenshot=False)
                if collect_own:
                    self.collect_own_island_garbage()
                if collect_income:
                    self.collect_daily_income()
                if friend_fight or friend_clean:
                    run_island_friends(self, fight=friend_fight, clean=friend_clean, arrest=friend_arrest)
        else:
            self.ui_goto_main()
        self.config.task_delay(server_update=True)
