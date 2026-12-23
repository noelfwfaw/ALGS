"""限时活动「年终狂想曲」（三载同途） of 交错战线 (Cross Core).

Flow (2026-12-19 实机截图 `screenshots/crosscore/event_20261219_*.png`):

    大厅右下角「三载同途」→ 总览页「年终狂想曲 · 前往」→ 活动主页
    → 右上角「入场券」→ 兑换站点 → 入场券卡片 → 最大 → 购买 → 关「获得物品」→ 返回
    → 立即出击 → 关卡选择页（选模式 + 拖底部关卡条选关）
    → 详情页打开「类型掉落加成」→ 扫荡 → 无限制次数 → 开始战斗
    → 加成提示「使用」→ 扫荡成功点右下「奖励」→ 重复到入场券用完 → 回大厅

Measured notes:

1. 入场券在兑换站点用体力换（15 体力一张），「最大」按当前体力算份数；
   买完弹全屏「获得物品」（只有 `E_5_1` 标题，没有确认键），点空白处关掉。
   体力不足 15 时点「购买」会弹「当前使用货币不足，是否前往获取」提示框，点
   「取消」后仍停在购买弹窗 —— 之后要逐层关：取消 → 购买弹窗 ✕ → 兑换站点返回。
2. 关卡选择页三个模式靠「金色下划线」判选中（普通 y148~161、困难 y202~215，
   挑战未解锁）；未选中的模式文字模板与选中态只有 0.79，可以放心当点击守卫。
3. 底部关卡条每屏 4 张卡、卡距 348px，可左右拖动；普通与困难的关卡名不同，
   但卡片上的大号数字字形结构一样，用二值亮度模板匹配（扛青/白两色）。
   选中后卡片描边和号字会变成金色描边样式，原模板失配 —— 所以点完用
   「详情页扫荡键出现 + 卡片区金色描边」确认，而不是再匹配一次号字。
4. 01/02 关没有截图做号字模板，用「拖到最左端 + 固定槽位」处理。
5. 详情页「类型掉落加成」：文字是「说明」热区，点它会弹「掉落加成说明」；
   开关是右边的圆钮（关=浅蓝底白钮、开=金底黑钮）。弹窗打开时整行会下移约
   (+33,+28)，所以用 OFF/ON 模板 + 宽 offset 匹配再点圆钮，弹窗出现时先点框外
   关掉。开着扫荡会弹「使用」提示（复用 `EXPLORE_CONFIRM`），扫荡结算复用
   `EXPLORE_RESULT`（右下金色「奖励」）。
6. 扫荡弹窗：「无限制次数」只是说明这关不限次数，不能点；次数靠左边滑块
   （单次最多 30 次，拖到最左=1、最右=30）和 +/- 按钮调。「现在」是当前入场券数，
   「扫荡后」是扣完剩余（不够时变红负数，不能扫）。每轮先把滑块拖到 1 读
   「现在/扫荡后」算单次消耗，再把次数设成 `min(30, 现在 // 消耗)`（大批拖到 30，
   零头点 +），「开始战斗」一轮最多扫 30 次，重复到券不够为止。
"""

import cv2
import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.crosscore.assets import (
    BOOT_BACK, E_5_1, EVENT_BONUS_HELP, EVENT_BONUS_HELP_CLOSE,
    EVENT_BONUS_TOGGLE, EVENT_BONUS_TOGGLE_ON, EVENT_BUY_CLOSE,
    EVENT_BUY_CONFIRM, EVENT_NO_CURRENCY_CANCEL, EVENT_NO_CURRENCY_TITLE,
    EVENT_BUY_MAX, EVENT_DEPLOY, EVENT_ENTRY, EVENT_EXCHANGE_ITEM,
    EVENT_EXCHANGE_TITLE, EVENT_HUB_GO, EVENT_HUB_TITLE, EVENT_MODE_CHALLENGE,
    EVENT_MODE_HARD, EVENT_MODE_NORMAL, EVENT_STAGE_03, EVENT_STAGE_04,
    EVENT_STAGE_05, EVENT_STAGE_06, EVENT_STAGE_07, EVENT_STAGE_08,
    EVENT_STAGE_09, EVENT_STAGE_10, EVENT_STAGE_RANK, EVENT_SWEEP,
    EVENT_SWEEP_MINUS, EVENT_SWEEP_PLUS, EVENT_SWEEP_START,
    EVENT_SWEEP_UNLIMITED, EVENT_TICKET,
    EXERCISE_RESULT_CLICK, EXPLORE_CONFIRM, EXPLORE_DIALOG_OUTSIDE,
    EXPLORE_RESULT,
)
from module.crosscore.crosscore_ui import CrosscoreUI
from module.crosscore.page import page_main
from module.crosscore.utils import image_diff, template_of
from module.logger import logger
from module.ocr.ocr import Digit

MODE_ORDER = ('普通模式', '困难模式', '挑战模式')

# Gold underline under the selected mode banner (636 pixels when selected, 0 idle).
MODE_BANDS = {
    '普通模式': (40, 145, 205, 166),
    '困难模式': (40, 199, 205, 220),
    '挑战模式': (40, 253, 205, 274),
}
MODE_BUTTONS = {
    '普通模式': EVENT_MODE_NORMAL,
    '困难模式': EVENT_MODE_HARD,
    '挑战模式': EVENT_MODE_CHALLENGE,
}

STAGE_TEMPLATES = {
    3: EVENT_STAGE_03, 4: EVENT_STAGE_04, 5: EVENT_STAGE_05, 6: EVENT_STAGE_06,
    7: EVENT_STAGE_07, 8: EVENT_STAGE_08, 9: EVENT_STAGE_09, 10: EVENT_STAGE_10,
}
STAGE_INDEX = {'第%d关' % index: index for index in range(1, 11)}

# Bottom stage strip: 4 cloud cards per screen, pitch 348px, first card at x=26.
STAGE_BAND = (0, 550, 1280, 720)
STAGE_LUMA = 130
STAGE_SIMILARITY = 0.85
CARD_FIRST_LEFT = 26
CARD_PITCH = 348
CARD_NUMBER_OFFSET = 14
CARD_CLICK_Y = 630

# Selected card gets a gold outline (682 warm pixels) in the left half of the strip.
SELECTED_CARD_AREA = (250, 555, 650, 600)

# 类型掉落加成 switch: OFF template = light blue pill with white knob on the
# left, ON template = gold pill with black knob on the right. The row shifts by
# about (+33, +28) while the 说明 popup is open, so search with a wide 4-tuple
# offset (hard rule 173) instead of a fixed point; the match offset also moves
# the click point onto the matched knob (hard rule 136).
BONUS_TOGGLE_OFFSET = (-20, -10, 120, 60)

# Warm gold threshold shared by the underline / outline / toggle / gold buttons.
WARM_PIXELS = 200

# 「现在」ticket counter inside the sweep dialog (white digits).
TICKET_OCR_NOW = (742, 505, 782, 535)
# 「扫荡后」remaining counter; red when the requested quantity is unaffordable.
TICKET_OCR_AFTER = (738, 548, 786, 584)

# Sweep quantity: slider track at y≈560, thumb centre moves x 333 (qty 1) to
# 461 (qty 30); dragging past either end clamps to 1 / 30.
SWEEP_MAX_QTY = 30
SWEEP_CLICK_LIMIT = 12
SWEEP_SLIDER_Y = 560
SWEEP_SLIDER_LEFT_X = 270
SWEEP_SLIDER_RIGHT_X = 620
SWEEP_THUMB_ROW = 558
SWEEP_QTY_BAND = (290, 480, 520, 585)
# 拇指中心随数量线性移动：qty 1 ≈ 336，qty 30 ≈ 462（2026-12-21 截图实测
# 15 → 396.5、30 → 461.5）。数量直接由拇指位置反推，不读数字框：数字框跟着
# 拇指走且 OCR 对裁剪边距极敏感，同样的「15」换几像素裁剪就会读成「5」。
SWEEP_THUMB_X_MIN = 336
SWEEP_THUMB_X_MAX = 462

# Fallback ticket cost per sweep when 「扫荡后」 cannot be read.
COST_FALLBACK = {'普通模式': 1, '困难模式': 2, '挑战模式': 2}

MAX_SWEEP_ROUNDS = 8
SWEEP_TIMEOUT = 25


class EventTicketOcr(Digit):
    """Luminance-normalized OCR for the white ticket counter in the sweep dialog."""

    def pre_process(self, image):
        lum = image.min(axis=2).astype(np.float32)
        inv = np.clip((235.0 - lum) * (255.0 / (235.0 - self.threshold)), 0, 255).astype(np.uint8)
        # Tight-crop to digit ink so CTC does not squish repeated thin digits (e.g. `11` -> `1`).
        ys, xs = np.where(inv < 200)
        if len(xs):
            inv = inv[max(0, int(ys.min()) - 2):min(inv.shape[0], int(ys.max()) + 3),
                      max(0, int(xs.min()) - 2):min(inv.shape[1], int(xs.max()) + 3)]
        return cv2.copyMakeBorder(inv, 4, 4, 6, 6, cv2.BORDER_CONSTANT, value=255)


def warm_pixels(image, area):
    """Count warm gold pixels (borders / underline / toggle) inside `area`.

    `utils.gold_pixels()` is tuned for the pure `一键领取` gold (255, 186, 50);
    the event highlights are slightly yellower (255, 223, 66), so they need a
    looser mask.

    Args:
        image (np.ndarray): Screenshot, RGB, 1280x720.
        area (tuple): (x1, y1, x2, y2).

    Returns:
        int: Pixels matching the warm gold mask.
    """
    x1, y1, x2, y2 = area
    roi = image[y1:y2, x1:x2].astype(np.int16)
    red, green, blue = roi[:, :, 0], roi[:, :, 1], roi[:, :, 2]
    return int(np.count_nonzero((red > 200) & (green > 150) & (blue < 120)))


def stage_find(image, button, similarity=STAGE_SIMILARITY):
    """Locate a stage number glyph in the bottom strip by binary luminance match.

    The card numbers are cyan in 普通模式 and white in 困难模式; plain colour
    template matching drops to 0.74 across modes. Binarizing both sides on
    luminance keeps the glyph structure and matched 0.94~0.95 across modes.

    Args:
        image (np.ndarray): Screenshot, RGB, 1280x720.
        button (Button): Stage number asset.
        similarity (float): Minimum TM_CCOEFF_NORMED score.

    Returns:
        tuple[int, int, float] | None: (x, y, score) of the glyph top-left.
    """
    template = template_of(button)
    x1, y1, x2, y2 = STAGE_BAND
    search = image[y1:y2, x1:x2]
    if search.shape[0] < template.shape[0] or search.shape[1] < template.shape[1]:
        return None
    search_gray = search[:, :, 0] * 0.299 + search[:, :, 1] * 0.587 + search[:, :, 2] * 0.114
    template_gray = template[:, :, 0] * 0.299 + template[:, :, 1] * 0.587 + template[:, :, 2] * 0.114
    search_bin = (search_gray > STAGE_LUMA).astype(np.float32)
    template_bin = (template_gray > STAGE_LUMA).astype(np.float32)
    result = cv2.matchTemplate(search_bin, template_bin, cv2.TM_CCOEFF_NORMED)
    _, score, _, loc = cv2.minMaxLoc(result)
    if score < similarity:
        return None
    return x1 + int(loc[0]), y1 + int(loc[1]), float(score)


class CrosscoreEvent(CrosscoreUI):
    """Sweep the configured 年终狂想曲 stage with all tickets bought from stamina."""

    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('交错活动（年终狂想曲）', level=1)
        self.ui_ensure(page_main)

        mode = str(self.config.CrosscoreEvent_Mode)
        if mode not in MODE_ORDER:
            logger.warning(f'Unknown event mode <{mode}>, fall back to 困难模式')
            mode = '困难模式'
        stage = STAGE_INDEX.get(str(self.config.CrosscoreEvent_Stage), 3)
        logger.info(f'Event target: {mode} 第{stage}关')
        self._event_mode = mode

        if not self.event_enter_hub() or not self.event_enter_main():
            self._event_fail()
            return
        if not self.event_exchange():
            self._event_fail()
            return
        if not self.event_enter_stage() or not self.event_select_mode(mode) \
                or not self.event_select_stage(stage):
            self._event_fail()
            return
        if not self.event_enable_bonus():
            logger.warning('类型掉落加成 did not turn on, sweep anyway')
        if not self.event_sweep_all():
            self._event_fail()
            return

        self.back_to_main()
        logger.info('Event sweep finished')
        self.config.task_delay(server_update=True)

    def _event_fail(self):
        logger.warning('Crosscore event failed, retry in 15 minutes')
        self.back_to_main()
        self.config.task_delay(minute=15)

    def event_enter_hub(self):
        """Walk from the lobby into the 三载同途 hub page.

        Pages:
            in: page_main
            out: 三载同途 hub
        """
        for _ in self.loop(timeout=30):
            if self.handle_item_popup():
                continue
            if self.handle_lobby_popup():
                continue
            if self.handle_sign_in():
                continue
            if self.appear(EVENT_HUB_TITLE, offset=(20, 20)):
                self.wait_until_still(EVENT_HUB_TITLE.area, timeout=3)
                return True
            if self.appear(EVENT_ENTRY, offset=(20, 20), interval=3):
                logger.info('Lobby, press 三载同途')
                self.device.click(EVENT_ENTRY)
        logger.warning('Cannot open the 三载同途 hub')
        return False

    def event_enter_main(self):
        """Open 年终狂想曲 from the hub banner.

        Pages:
            in: 三载同途 hub
            out: event main page
        """
        for _ in self.loop(timeout=30):
            if self.handle_item_popup():
                continue
            if self.appear(EVENT_DEPLOY, offset=(20, 20)):
                self.wait_until_still(EVENT_DEPLOY.area, timeout=3)
                return True
            if self.appear(EVENT_HUB_GO, offset=(20, 20), interval=2):
                logger.info('Hub, press 年终狂想曲 前往')
                self.device.click(EVENT_HUB_GO)
        logger.warning('Cannot open 年终狂想曲')
        return False

    def event_exchange(self):
        """Convert stamina into tickets on 兑换站点 and come back to the event main.

        Pages:
            in: event main
            out: event main
        """
        logger.hr('体力换入场券', level=2)
        return self.exchange_open() and self.exchange_open_buy() \
            and self.exchange_buy_max() and self.exchange_leave()

    def exchange_open(self):
        """Press the top-right ticket icon until 兑换站点 opens.

        Pages:
            in: event main
            out: 兑换站点
        """
        for _ in self.loop(timeout=20):
            if self.appear(EVENT_EXCHANGE_TITLE, offset=(20, 20)):
                self.wait_until_still(EVENT_EXCHANGE_ITEM.area, timeout=3)
                return True
            if self.appear(EVENT_TICKET, offset=(20, 20), interval=2):
                logger.info('Event main, press 入场券')
                self.device.click(EVENT_TICKET)
        logger.warning('Cannot open 兑换站点')
        return False

    def exchange_open_buy(self):
        """Press the 入场券 card until its buy dialog shows up.

        The dialog anchor is 最大, not 购买: 购买 turns grey when stamina is
        below 15, while the dialog itself still opens and has to be closed.

        Pages:
            in: 兑换站点
            out: 购买弹窗
        """
        for _ in self.loop(timeout=20):
            if self.appear(EVENT_BUY_MAX, offset=(20, 20)):
                self.wait_until_still(EVENT_BUY_MAX.area, timeout=2)
                return True
            if self.appear(EVENT_EXCHANGE_ITEM, offset=(20, 20), interval=2):
                logger.info('Press 入场券 card')
                self.device.click(EVENT_EXCHANGE_ITEM)
        logger.warning('Cannot open the 入场券 buy dialog')
        return False

    def exchange_buy_max(self):
        """Press 最大 then 购买, unless 购买 stays grey (stamina below 15).

        Pages:
            in: 购买弹窗
            out: 购买弹窗 / 兑换站点
        """
        pressed_max = False
        for _ in self.loop(timeout=15):
            if self.appear(EVENT_BUY_MAX, offset=(20, 20)):
                if pressed_max:
                    if warm_pixels(self.device.image, EVENT_BUY_CONFIRM.area) < WARM_PIXELS:
                        logger.info('Not enough stamina for a ticket, skip buying')
                        return True
                    logger.info('Press 购买')
                    self.device.click(EVENT_BUY_CONFIRM)
                    self.wait_buy_result()
                    return True
                if self.appear(EVENT_BUY_MAX, offset=(20, 20), interval=2):
                    logger.info('Press 最大')
                    self.device.click(EVENT_BUY_MAX)
                    pressed_max = True
                    self.wait_until_still((780, 400, 1040, 460), timeout=3)
        logger.warning('Buy dialog closed unexpectedly')
        return False

    def wait_buy_result(self, timeout=20):
        """Wait for the purchase result and dismiss it.

        Two outcomes (2026-12-19 11:17 真机):
        - Enough stamina: the full-screen 获得物品 popup, dismissed by tapping
          the blank area (`EXERCISE_RESULT_CLICK`).
        - Not enough stamina: a 提示 dialog 「当前使用货币不足，是否前往获取」;
          press 取消 and the buy dialog stays open, the caller closes it layer
          by layer in `exchange_leave`.

        Pages:
            in: 购买弹窗
            out: 兑换站点 / 购买弹窗
        """
        claimed = False
        for _ in self.loop(timeout=timeout):
            if self.event_close_no_currency():
                return False
            if self.handle_item_popup():
                claimed = True
                continue
            if claimed:
                return True
            if self.appear(E_5_1, offset=(20, 20)):
                logger.info('Purchase done, dismiss 获得物品')
                self.device.click_record_clear()
                self.device.click(EXERCISE_RESULT_CLICK)
                if not self.wait_until_disappear(E_5_1, offset=(20, 20), timeout=2):
                    self.handle_item_popup()
                return True
        logger.warning('Purchase result did not show up')
        return False

    def event_close_no_currency(self):
        """Cancel the 「当前使用货币不足，是否前往获取」 dialog.

        Pages:
            in: any
            out: same
        """
        if self.appear(EVENT_NO_CURRENCY_TITLE, offset=(20, 20), interval=2):
            logger.info('Not enough currency dialog, press 取消')
            self.device.click_record_clear()
            self.device.click(EVENT_NO_CURRENCY_CANCEL)
            return True
        return False

    def exchange_leave(self):
        """Close whatever is left open, layer by layer, and return to the event main.

        The not-enough-currency dialog must be checked before the buy dialog's
        ✕: while it is on top, both the ✕ and 购买 of the dimmed buy dialog
        underneath still match their templates.

        Pages:
            in: 兑换站点 / 购买弹窗 / 提示弹窗 / 获得物品
            out: event main
        """
        for _ in self.loop(timeout=30):
            if self.event_close_no_currency():
                continue
            if self.handle_item_popup():
                continue
            if self.appear(E_5_1, offset=(20, 20), interval=2):
                self.device.click_record_clear()
                self.device.click(EXERCISE_RESULT_CLICK)
                continue
            if self.appear(EVENT_DEPLOY, offset=(20, 20)):
                return True
            if self.appear(EVENT_BUY_CLOSE, offset=(20, 20), interval=2):
                logger.info('Close the buy dialog')
                self.device.click(EVENT_BUY_CLOSE)
                continue
            if self.appear(EVENT_EXCHANGE_TITLE, offset=(20, 20)) \
                    and self.appear(BOOT_BACK, offset=(20, 20), interval=2):
                logger.info('Leave 兑换站点')
                self.device.click(BOOT_BACK)
        logger.warning('Cannot go back to the event main page')
        return False

    def event_enter_stage(self):
        """Press 立即出击 on the event main page and wait for the stage page.

        Pages:
            in: event main
            out: 关卡选择页
        """
        for _ in self.loop(timeout=30):
            if self.appear(EVENT_STAGE_RANK, offset=(20, 20)):
                self.wait_until_still(STAGE_BAND, timeout=3)
                return True
            if self.appear(EVENT_DEPLOY, offset=(20, 20), interval=2):
                logger.info('Event main, press 立即出击')
                self.device.click(EVENT_DEPLOY)
        logger.warning('Cannot open the event stage page')
        return False

    def event_select_mode(self, mode):
        """Press the configured mode until its gold underline shows up.

        Pages:
            in: 关卡选择页
            out: 关卡选择页
        """
        band = MODE_BANDS[mode]
        for _ in self.loop(timeout=25):
            if warm_pixels(self.device.image, band) > WARM_PIXELS:
                logger.info(f'Mode <{mode}> selected')
                self.wait_until_still(STAGE_BAND, timeout=3)
                return True
            if self.appear(EVENT_STAGE_RANK, offset=(20, 20)) \
                    and self.appear(MODE_BUTTONS[mode], offset=(20, 20), interval=2):
                logger.info(f'Press mode <{mode}>')
                self.device.click(MODE_BUTTONS[mode])
        logger.warning(f'Mode <{mode}> did not highlight')
        return False

    def event_select_stage(self, stage):
        """Drag the bottom stage strip to stage `stage` and click its card.

        Pages:
            in: 关卡选择页
            out: 关卡选择页（关卡详情面板已打开）
        """
        logger.hr(f'选择关卡: 第{stage}关', level=2)
        if not self.stage_scroll_left():
            logger.warning('Stage strip did not reach its left end')
            return False
        if stage <= 2:
            return self.stage_click_slot(stage)
        return self.stage_click_card(stage)

    def stage_scroll_left(self, swipes=4):
        """Drag the stage strip right until it clamps at the left end.

        Pages:
            in: 关卡选择页
            out: 关卡选择页
        """
        self.device.screenshot()
        for _ in range(swipes):
            before = self.image_crop(STAGE_BAND, copy=True)
            self.device.swipe((300, CARD_CLICK_Y), (1150, CARD_CLICK_Y), duration=0.9)
            self.wait_until_still(STAGE_BAND, timeout=2)
            self.device.screenshot()
            after = self.image_crop(STAGE_BAND, copy=True)
            if image_diff(before, after) < 1:
                self.device.click_record_clear()
                return True
        self.device.click_record_clear()
        return False

    def stage_click_slot(self, stage):
        """Click the fixed slot of stage 1/2 at the clamped left end.

        Pages:
            in: 关卡选择页
            out: 关卡选择页（关卡详情面板已打开）
        """
        left = CARD_FIRST_LEFT + CARD_PITCH * (stage - 1)
        card = Button(area=(left + 20, 570, left + 240, 600), color=(0, 0, 0),
                      button=(left + 40, 585, left + 208, 665), name='EVENT_STAGE_SLOT')
        clicks = 0
        for _ in self.loop(timeout=30):
            if clicks and self.appear(EVENT_SWEEP, offset=(20, 20)) \
                    and warm_pixels(self.device.image, SELECTED_CARD_AREA) > WARM_PIXELS:
                logger.info(f'Stage {stage} selected')
                return True
            if self.appear(EVENT_STAGE_RANK, offset=(20, 20), interval=2):
                clicks += 1
                logger.info(f'Press stage slot {stage} (left={left})')
                self.device.click(card)  # alas-lint: allow - 01/02 没有号字模板，用左端固定槽位，EVENT_STAGE_RANK 是守卫
        logger.warning(f'Stage slot {stage} did not get selected')
        return False

    def stage_click_card(self, stage):
        """Find stage `stage` by its number glyph, click the card and verify.

        Pages:
            in: 关卡选择页
            out: 关卡选择页（关卡详情面板已打开）
        """
        button = STAGE_TEMPLATES[stage]
        retry = Timer(2)
        clicked = False
        for _ in self.loop(timeout=60):
            found = stage_find(self.device.image, button)
            if found is not None:
                if retry.reached():
                    retry.reset()
                    clicked = True
                    self._click_stage_card(stage, found[0], found[1], button)
                continue
            if clicked:
                if self.appear(EVENT_SWEEP, offset=(20, 20)) \
                        and warm_pixels(self.device.image, SELECTED_CARD_AREA) > WARM_PIXELS:
                    logger.info(f'Stage {stage} selected')
                    return True
                continue
            if not self.stage_scroll_step():
                logger.warning(f'Stage {stage} not found in the strip')
                return False
        logger.warning(f'Stage {stage} did not get selected')
        return False

    def _click_stage_card(self, stage, x, y, button):
        """Click the card body whose number glyph starts at (x, y)."""
        left = x - CARD_NUMBER_OFFSET
        width = button.area[2] - button.area[0]
        height = button.area[3] - button.area[1]
        card = Button(area=(x, y, x + width, y + height), color=(0, 0, 0),
                      button=(left + 40, 585, left + 208, 665), name='EVENT_STAGE_CARD')
        logger.info(f'Press stage {stage} card at ({x}, {y})')
        self.device.click(card)  # alas-lint: allow - 动态定位关卡号字形，EVENT_STAGE_RANK 是页面守卫

    def stage_scroll_step(self):
        """Drag the stage strip left by one screen; False when clamped at the end.

        Pages:
            in: 关卡选择页
            out: 关卡选择页
        """
        before = self.image_crop(STAGE_BAND, copy=True)
        self.device.swipe((1100, CARD_CLICK_Y), (300, CARD_CLICK_Y), duration=0.9)
        self.wait_until_still(STAGE_BAND, timeout=2)
        self.device.screenshot()
        after = self.image_crop(STAGE_BAND, copy=True)
        self.device.click_record_clear()
        return image_diff(before, after) >= 1

    def event_enable_bonus(self):
        """Turn the 类型掉落加成 switch on (gold pill with black knob).

        The switch sits at the right end of the label row. Tapping the label
        itself opens the 掉落加成说明 popup instead (2026-12-19 10:59 真机:
        clicking the right part of the blue track hit the label hot zone), so
        the switch is located by its OFF/ON templates with a wide offset and
        clicked on the knob. While the popup is open the row also shifts down
        about (33, 28); the popup is dismissed first, then the switch is found
        wherever the row currently is.

        Pages:
            in: 关卡详情页
            out: 关卡详情页
        """
        for _ in self.loop(timeout=15):
            if self.event_close_bonus_help():
                continue
            if self.match_template_color(EVENT_BONUS_TOGGLE_ON, offset=BONUS_TOGGLE_OFFSET):
                logger.info('类型掉落加成 is ON')
                return True
            if self.match_template_color(EVENT_BONUS_TOGGLE, offset=BONUS_TOGGLE_OFFSET, interval=2):
                logger.info('Press 类型掉落加成 switch')
                self.device.click(EVENT_BONUS_TOGGLE)
        logger.warning('类型掉落加成 toggle did not turn on')
        return False

    def event_close_bonus_help(self):
        """Dismiss the 掉落加成说明 popup by tapping outside it.

        Pages:
            in: any detail-page state
            out: same
        """
        if self.appear(EVENT_BONUS_HELP, offset=(20, 20), interval=2):
            logger.info('掉落加成说明 popup, tap outside to close')
            self.device.click_record_clear()
            self.device.click(EVENT_BONUS_HELP_CLOSE)
            return True
        return False

    def event_sweep_all(self):
        """Sweep the stage in batches of at most 30 until tickets run out.

        「无限制次数」 is only a label saying the stage has no weekly entry cap;
        the real quantity comes from the slider (max 30 per sweep) and the +/-
        buttons. Each round drags the slider to 1 to read 「现在」 and 「扫荡后」,
        derives the per-sweep cost, sets the largest affordable quantity (drag
        to 30 for a big batch, tap + for a small remainder) and starts it.

        Pages:
            in: 关卡详情页
            out: 关卡详情页
        """
        for round_no in range(1, MAX_SWEEP_ROUNDS + 1):
            logger.hr(f'扫荡 第{round_no}轮', level=2)
            if not self.sweep_open_dialog():
                return False
            plan = self.sweep_plan()
            if plan is None:
                logger.warning('Cannot read the sweep dialog')
                self.sweep_close_dialog()
                return False
            now, cost, affordable = plan
            if affordable <= 0:
                logger.info(f'No more sweep possible (tickets={now}, cost={cost}), done')
                self.sweep_close_dialog()
                return True
            if not self.sweep_set_qty(affordable):
                self.sweep_close_dialog()
                return False
            if not self.sweep_press_start():
                self.sweep_close_dialog()
                return False
            if not self.sweep_wait_finish():
                logger.warning('Sweep did not finish in time, stop here')
                self.sweep_close_dialog()
                return True
        logger.warning('Sweep rounds exhausted')
        return False

    def sweep_open_dialog(self):
        """Press 扫荡 on the detail page and wait for the sweep dialog.

        Pages:
            in: 关卡详情页
            out: 扫荡弹窗
        """
        for _ in self.loop(timeout=15):
            if self.event_close_bonus_help():
                continue
            if self.appear(EVENT_SWEEP_UNLIMITED, offset=(20, 20)) \
                    and self.appear(EVENT_SWEEP_START, offset=(20, 20)):
                self.wait_until_still((200, 480, 800, 590), timeout=2)
                return True
            if self.appear(EVENT_SWEEP, offset=(20, 20), interval=2):
                logger.info('Detail page, press 扫荡')
                self.device.click(EVENT_SWEEP)
        logger.warning('Cannot open the sweep dialog')
        return False

    def sweep_plan(self):
        """Read tickets and per-sweep cost; return `(now, cost, affordable)`.

        The dialog remembers the last quantity, so the slider is dragged to 1
        first: at quantity 1 「扫荡后」 shows `now - cost`, or turns red when even
        one sweep is unaffordable.

        Pages:
            in: 扫荡弹窗
        """
        if not self.sweep_reset_qty():
            return None
        now = self.read_ticket_now()
        logger.info(f'Tickets in dialog: {now}')
        if now <= 0:
            return now, 0, 0
        if self.sweep_after_is_negative():
            logger.info('扫荡后 is negative even for one sweep, tickets are not enough')
            return now, 0, 0
        after = self.read_ticket_after()
        if after > now:
            logger.warning(f'Inconsistent ticket OCR (now={now} < after={after}), retry later')
            return None
        if 0 < after < now:
            cost = now - after
        elif after == 0 and now <= 5:
            cost = now
        else:
            cost = COST_FALLBACK.get(getattr(self, '_event_mode', ''), 2)
        if cost <= 0:
            return None
        affordable = min(SWEEP_MAX_QTY, now // cost)
        logger.info(f'Sweep cost {cost} ticket(s) each, can sweep {affordable} time(s)')
        return now, cost, affordable

    def sweep_set_qty(self, target):
        """Set the sweep quantity to `target` (1..30) with the slider or +/-.

        A big batch drags the slider to its 30 cap to measure the right anchor,
        then drags it to the target position (the thumb centre moves linearly
        between the two ends); a small remainder taps + from the reset position
        of 1. Every step is verified by reading the thumb position and corrected
        one click at a time: a burst of 0.15 s taps was swallowed by the game
        (15 taps only moved 30 -> 26 on 2026-12-21 20:11), so no multi_click
        bursts are used here.

        Pages:
            in: 扫荡弹窗
            out: 扫荡弹窗
        """
        if target <= 1:
            return True
        if target <= SWEEP_CLICK_LIMIT:
            return self.sweep_adjust_qty(target)

        thumb = self.find_slider_thumb()
        if thumb is None:
            logger.warning('Slider thumb not found')
            return False
        center = (thumb[0] + thumb[1]) // 2
        logger.info(f'Drag slider to {SWEEP_MAX_QTY}')
        self.device.swipe((center, SWEEP_SLIDER_Y),
                          (SWEEP_SLIDER_RIGHT_X, SWEEP_SLIDER_Y), duration=0.6)
        self.wait_until_still(SWEEP_QTY_BAND, timeout=2)
        right_thumb = self.find_slider_thumb()
        right_x = (right_thumb[0] + right_thumb[1]) // 2 if right_thumb else SWEEP_THUMB_X_MAX
        self._sweep_right_x = right_x
        left_x = getattr(self, '_sweep_left_x', None)
        if left_x is None:
            left_x = SWEEP_THUMB_X_MIN
        if target < SWEEP_MAX_QTY and right_x > left_x:
            target_x = int(round(left_x + (target - 1) * (right_x - left_x)
                                 / float(SWEEP_MAX_QTY - 1)))
            logger.info(f'Drag slider to {target} (x={target_x})')
            self.device.swipe((right_x, SWEEP_SLIDER_Y),
                              (target_x, SWEEP_SLIDER_Y), duration=0.6)
            self.wait_until_still(SWEEP_QTY_BAND, timeout=2)
        return self.sweep_adjust_qty(target)

    def sweep_adjust_qty(self, target, timeout=25):
        """Fine-tune the sweep count one +/- click at a time until it reads target.

        Pages:
            in: 扫荡弹窗
            out: 扫荡弹窗
        """
        timeout = Timer(timeout).start()
        while not timeout.reached():
            self.device.screenshot()
            qty = self.read_sweep_qty()
            if qty == target:
                logger.info(f'Sweep count set to {qty}')
                return True
            if not 1 <= qty <= SWEEP_MAX_QTY:
                continue
            if qty < target:
                button, sign = EVENT_SWEEP_PLUS, '+'
            else:
                button, sign = EVENT_SWEEP_MINUS, '-'
            if self.appear(button, offset=(20, 20)):
                logger.info(f'Sweep count is {qty}, press {sign} toward {target}')
                self.device.click(button)  # alas-lint: allow - guarded by appear() right above, one click per verified step
                self.sweep_wait_qty_change(qty, timeout=2)
        logger.warning(f'Cannot set sweep count to {target}')
        return False

    def sweep_wait_qty_change(self, previous, timeout=2):
        """Wait until one +/- click moves the slider away from `previous`."""
        timeout = Timer(timeout).start()
        for _ in self.loop(skip_first=False, timeout=timeout):
            qty = self.read_sweep_qty()
            if qty != previous:
                return qty
        return None

    def sweep_press_start(self):
        """Press 开始战斗 in the sweep dialog.

        Pages:
            in: 扫荡弹窗
            out: 扫荡弹窗（等待结算）
        """
        retry = Timer(2)
        for _ in self.loop(timeout=10):
            if self.appear(EVENT_NO_CURRENCY_TITLE, offset=(20, 20)):
                logger.warning('Not enough currency dialog in sweep dialog')
                return False
            if self.appear(EVENT_SWEEP_START, offset=(20, 20)) and retry.reached():
                retry.reset()
                logger.info('Press 开始战斗')
                self.device.click(EVENT_SWEEP_START)
                return True
        logger.warning('开始战斗 button not found')
        return False

    def sweep_wait_finish(self):
        """Handle the bonus prompt, reward popup and result panel.

        Pages:
            in: 扫荡弹窗
            out: 关卡详情页
        """
        result_seen = False
        retry = Timer(4).start()
        for _ in self.loop(timeout=SWEEP_TIMEOUT):
            if self.handle_item_popup():
                continue
            if self.appear(E_5_1, offset=(20, 20), interval=2):
                logger.info('获得物品 popup, click to continue')
                self.device.click_record_clear()
                self.device.click(EXERCISE_RESULT_CLICK)
                continue
            if self.appear(EXPLORE_CONFIRM, offset=(20, 20), interval=2):
                logger.info('类型掉落加成 prompt, press 使用')
                self.device.click(EXPLORE_CONFIRM)
                continue
            if self.appear(EXPLORE_RESULT, offset=(20, 20)):
                result_seen = True
                if self.appear(EXPLORE_RESULT, offset=(20, 20), interval=2):
                    logger.info('Sweep done, close the result panel')
                    self.device.click(EXPLORE_RESULT)
                if self.wait_until_appear(EVENT_SWEEP, offset=(20, 20), timeout=10):
                    return True
                continue
            if not result_seen and retry.reached() \
                    and self.appear(EVENT_SWEEP_UNLIMITED, offset=(20, 20)) \
                    and self.appear(EVENT_SWEEP_START, offset=(20, 20)):
                logger.info('Sweep dialog still open, press 开始战斗 again')
                retry.reset()
                self.device.click(EVENT_SWEEP_START)
        logger.warning('Sweep result did not show up')
        return False

    def sweep_close_dialog(self):
        """Tap outside the sweep dialog to close it and wait for the detail page.

        Pages:
            in: 扫荡弹窗
            out: 关卡详情页
        """
        for _ in self.loop(timeout=10):
            if self.appear(EVENT_SWEEP, offset=(20, 20)):
                return True
            if self.appear(EVENT_SWEEP_UNLIMITED, offset=(20, 20), interval=2):
                logger.info('Close sweep dialog by tapping outside')
                self.device.click(EXPLORE_DIALOG_OUTSIDE)
        logger.warning('The sweep dialog did not close')
        return False

    def read_ticket_now(self):
        """Read the 「现在」ticket counter inside the sweep dialog.

        Pages:
            in: 扫荡弹窗
        """
        ocr = EventTicketOcr(TICKET_OCR_NOW, lang='cnocr', letter=(255, 255, 255),
                             threshold=150, name='EVENT_TICKET_NOW')
        value = int(ocr.ocr(self.device.image))
        logger.info(f'Sweep dialog ticket counter: {value}')
        return value

    def read_ticket_after(self):
        """Read the 「扫荡后」remaining counter (0 when unreadable or red).

        Pages:
            in: 扫荡弹窗
        """
        best = 0
        for threshold in (150, 160):
            ocr = EventTicketOcr(TICKET_OCR_AFTER, lang='cnocr', letter=(255, 255, 255),
                                 threshold=threshold, name='EVENT_TICKET_AFTER')
            best = max(best, int(ocr.ocr(self.device.image)))
        return best

    def sweep_after_is_negative(self):
        """Whether 「扫荡后」 is drawn red (negative quantity cannot be swept).

        Pages:
            in: 扫荡弹窗
        """
        x1, y1, x2, y2 = TICKET_OCR_AFTER
        roi = self.device.image[y1:y2, x1:x2].astype(np.int16)
        red = (roi[:, :, 0] > 150) & (roi[:, :, 1] < 110) & (roi[:, :, 2] < 110)
        return int(np.count_nonzero(red)) >= 15

    def find_slider_thumb(self):
        """Locate the white slider thumb `(x1, x2)` on the quantity track.

        Pages:
            in: 扫荡弹窗
        """
        row = self.device.image[SWEEP_THUMB_ROW, 280:540].astype(np.int16)
        bright = row.min(axis=1) > 150
        runs = []
        start = None
        for index, value in enumerate(bright):
            if value and start is None:
                start = index
            elif not value and start is not None:
                if index - start >= 40:
                    runs.append((start + 280, index - 1 + 280))
                start = None
        if start is not None and len(bright) - start >= 40:
            runs.append((start + 280, len(bright) - 1 + 280))
        return runs[0] if runs else None

    def read_sweep_qty(self):
        """Read the sweep quantity from the slider thumb position (-1 if lost).

        The floating quantity box is centred above the thumb and its digits
        are thin white on dark grey; the old crop `(thumb[0]-4, 503,
        thumb[1]+4, 532)` cut the right edge of the box and turned `15` into
        `5` (2026-12-21 20:13 screenshot), which sent the correction clicks the
        wrong way. The thumb centre moves linearly from qty 1 to qty 30, so
        the quantity is derived from its x position instead. The anchors are
        calibrated from the two ends of the slider when available.

        Pages:
            in: 扫荡弹窗
        """
        thumb = self.find_slider_thumb()
        if thumb is None:
            return -1
        center = (thumb[0] + thumb[1]) / 2.0
        left = getattr(self, '_sweep_left_x', None)
        if left is None:
            left = SWEEP_THUMB_X_MIN
        right = getattr(self, '_sweep_right_x', None)
        if right is None:
            right = SWEEP_THUMB_X_MAX
        if right <= left:
            return -1
        qty = int(round(1 + (center - left) * (SWEEP_MAX_QTY - 1) / float(right - left)))
        return max(1, min(SWEEP_MAX_QTY, qty))

    def sweep_reset_qty(self):
        """Drag the slider to its left end so the quantity becomes 1.

        Pages:
            in: 扫荡弹窗
            out: 扫荡弹窗
        """
        self._sweep_left_x = None
        self._sweep_right_x = None
        for _ in self.loop(timeout=8):
            qty = self.read_sweep_qty()
            if qty == 1:
                thumb = self.find_slider_thumb()
                if thumb is not None:
                    self._sweep_left_x = (thumb[0] + thumb[1]) / 2.0
                return True
            thumb = self.find_slider_thumb()
            if thumb is None:
                return False
            logger.info(f'Sweep count is {qty}, drag slider to 1')
            self.device.swipe(((thumb[0] + thumb[1]) // 2, SWEEP_SLIDER_Y),
                              (SWEEP_SLIDER_LEFT_X, SWEEP_SLIDER_Y), duration=0.6)
            self.wait_until_still(SWEEP_QTY_BAND, timeout=2)
        logger.warning('Cannot reset the sweep count to 1')
        return False
