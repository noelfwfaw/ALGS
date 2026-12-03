"""Reforming Center daily operations."""

import re

import cv2
import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.logger import logger
from module.ocr.ocr import Ocr
from module.resonance import assets
from module.resonance.island import ISLAND_CARD_ROI, SIDEBAR_ROI, find_sidebar_template
from module.resonance.page import (
    page_resonance_prison, page_resonance_prison_admission, page_resonance_prison_daily,
    page_resonance_prison_editor, page_resonance_prison_procure, page_resonance_prison_production,
    page_resonance_prison_roster, page_resonance_prison_transfer, page_resonance_prison_warehouse,
    page_resonance_prison_weekly, page_resonance_prison_workshop, page_resonance_terminal,
)
from module.resonance.prison_plan import (
    BAD_TRAITS, GOOD_TRAITS, GRADUATE_RECIPES, LEADER_AUTO_ORDER, LEADER_ROLE_MAP, LEVELING_RECIPES,
    PERSONALITY, RAW_ROOMS, RECIPE_INPUTS, WeeklyOrder, admission_need, choose_batch_duration_tier,
    choose_transfer_city, choose_weekly_orders, choose_workshop_leader, diversify_recipe_priority,
    expand_recipe_chain, grid_violations, is_bad_trait, is_good_trait, material_deficits, move_for_claim,
    order_prisoner_candidates, parse_workshop_index, plan_workshop_grid, raw_deposit_slider_x, reserve_orders,
    resolve_raw_needs, weekly_quantity, workshop_nav_card_box,
)
from module.resonance.profile import ResonanceProfile
from module.resonance.trade_parse import parse_fraction_text


OFFSET = (5, 5)
PRISON_CITY = '云岫桥基地'
ADMISSION_BATCH = 6
LEVEL = Ocr((456, 14, 493, 41), lang='cnocr', letter=(255, 193, 45), threshold=100,
            alphabet='0123456789', name='Prison level')
RESIDENTS = Ocr((917, 22, 990, 51), lang='cnocr', alphabet='0123456789/', name='Prison residents')
AVAILABLE = Ocr((170, 669, 259, 699), lang='cnocr', alphabet='0123456789/', name='Prison pending admissions')
ORDER_AMOUNT = Ocr((927, 267, 1018, 311), lang='cnocr', alphabet='0123456789', name='Prison order quantity')
ORDER_STOCK = Ocr((833, 638, 862, 659), lang='cnocr', alphabet='0123456789', name='Prison order stock')
ORDER_ACTION = Ocr((898, 599, 1034, 649), lang='cnocr', name='Prison order action')
ORDER_ROW = Ocr([], lang='cnocr', name='Prison order rows')
ORDER_NAMES = Ocr((606, 164, 883, 204), lang='cnocr', letter=(40, 40, 40), threshold=120, name='Prison order name')
RAW_WAREHOUSE = Ocr((939, 18, 1032, 46), lang='cnocr', alphabet='0123456789/', name='Prison raw warehouse')
RAW_AMOUNT = Ocr((215, 332, 335, 360), lang='cnocr', letter=(245, 245, 245), threshold=110,
                 alphabet='0123456789', name='Prison raw amount')
RAW_BONUS = Ocr((215, 332, 335, 360), lang='cnocr', letter=(255, 160, 40), threshold=110,
                alphabet='0123456789+', name='Prison raw bonus')
WORKERS = Ocr((1125, 32, 1255, 60), lang='cnocr', letter=(230, 200, 150), threshold=150,
              name='Prison workshop workers')
SELECTED = Ocr([], lang='cnocr', letter=(220, 150, 150), threshold=150,
               alphabet='0123456789/', name='Prison selected workers')
POWER = Ocr((1106, 18, 1235, 51), lang='cnocr', alphabet='0123456789/', name='Prison power')
PRODUCT_WAREHOUSE = Ocr((900, 19, 1001, 47), lang='cnocr', alphabet='0123456789/', name='Prison product warehouse')
OUTPUT = Ocr((1143, 563, 1227, 612), lang='cnocr', alphabet='0123456789',
             letter=(255, 194, 43), threshold=120, name='Prison estimated output')
BATCH_POWER = Ocr((1165, 614, 1225, 638), lang='cnocr', letter=(220, 220, 220), threshold=120,
                  alphabet='0123456789', name='Prison batch power cost')
MATERIAL = Ocr([], lang='azur_lane', letter=(245, 245, 245), threshold=130,
               alphabet='0123456789/', name='Prison batch materials')
RECIPE_LABELS = Ocr([], lang='cnocr', name='Prison recipe labels')
WORKSHOP_ACTIONS = Ocr([], lang='cnocr', letter=(240, 240, 240), threshold=120, name='Prison workshop actions')
WEEKLY_PROGRESS = Ocr((945, 160, 1035, 188), lang='cnocr', letter=(0, 0, 0), threshold=128,
                      alphabet='0123456789/', name='Prison weekly progress')
WEEKLY_STOCK = Ocr((826, 508, 863, 532), lang='cnocr', alphabet='0123456789', name='Prison weekly stock')
WEEKLY_STEP = Ocr((830, 326, 1025, 349), lang='cnocr', name='Prison weekly step')
WEEKLY_NAME = Ocr((611, 120, 838, 151), lang='cnocr', name='Prison weekly name')
WEEKLY_SLOTS = Ocr((1131, 127, 1194, 162), lang='cnocr', alphabet='0123456789/', name='Prison weekly slots')
WEEKLY_ACTION = Ocr((911, 480, 1035, 511), lang='cnocr', name='Prison weekly action')
WEEKLY_QUANTITY = Ocr((580, 348, 705, 382), lang='cnocr', alphabet='0123456789/', name='Prison weekly quantity')
WEEKLY_MODAL_TEXT = Ocr((220, 322, 1060, 362), lang='cnocr', letter=(255, 255, 255), threshold=128,
                        name='Prison weekly modal text')
PRISON_FIELD = Ocr([], lang='cnocr', name='Prison panel fields')
RAW_WORKERS = Ocr((730, 282, 810, 314), lang='cnocr', letter=(80, 50, 50), threshold=160,
                  alphabet='0123456789/', name='Raw worker count')
RAW_BACKUP_WORKERS = Ocr((1085, 282, 1165, 314), lang='cnocr', letter=(220, 220, 220), threshold=130,
                         alphabet='0123456789/', name='Raw backup worker count')
RAW_START = Ocr((244, 656, 346, 690), lang='cnocr', letter=(180, 180, 180), threshold=100,
                name='Raw production action')
RAW_DEPOSIT = Ocr((85, 439, 194, 463), lang='cnocr', alphabet='0123456789', name='Raw workshop deposit')
RAW_DEPOSIT_TITLE = Ocr((570, 300, 710, 336), lang='cnocr', letter=(240, 240, 240), threshold=120,
                        name='Raw deposit title')
RAW_DEPOSIT_AMOUNT = Ocr((550, 348, 730, 382), lang='cnocr', letter=(240, 240, 240), threshold=120,
                         alphabet='0123456789/', name='Raw deposit amount')
RAW_POWER_COST = Ocr((405, 468, 480, 498), lang='cnocr', letter=(220, 220, 220), threshold=120,
                     alphabet='0123456789', name='Raw power cost')
RAW_CYCLE_COST = Ocr((445, 536, 480, 568), lang='cnocr', letter=(245, 245, 245), threshold=140,
                     alphabet='0123456789', name='Raw production cycle cost')
RAW_YIELD = Ocr((405, 572, 480, 606), lang='cnocr', letter=(220, 220, 220), threshold=120,
                alphabet='0123456789', name='Raw estimated output')
WORKSHOP_HEADER = Ocr((610, 12, 775, 45), lang='cnocr', letter=(235, 235, 235), threshold=130,
                      name='Prison workshop header')
WORKSHOP_NAV_TITLE = Ocr((580, 250, 705, 286), lang='cnocr', letter=(240, 240, 240), threshold=120,
                         name='Prison workshop nav title')
PROCURE_CAPACITY = Ocr((995, 20, 1108, 48), lang='cnocr', letter=(235, 235, 235), threshold=120,
                       alphabet='0123456789/', name='Procurement warehouse')
PROCURE_TITLE = Ocr([], lang='cnocr', letter=(40, 110, 230), threshold=160, name='Prison procure title')
PROCURE_AMOUNT = Ocr([], lang='cnocr', letter=(40, 40, 40), threshold=120,
                     alphabet='0123456789', name='Prison procure amount')
PROCURE_COUNT = Ocr([], lang='cnocr', letter=(80, 60, 60), threshold=130,
                    alphabet='0123456789/', name='Prison procure material count')
STORE_CAPS = Ocr([], lang='cnocr', alphabet='0123456789/', name='Prison warehouses')
STORE_AMOUNT = Ocr((596, 371, 689, 401), lang='cnocr', alphabet='0123456789/', name='Prison transfer amount')
STORE_NAME = Ocr((553, 252, 741, 280), lang='cnocr', name='Prison transfer item')
PICKED_TEAM = Ocr((168, 654, 230, 686), lang='cnocr', letter=(220, 140, 140), threshold=160,
                  alphabet='0123456789/', name='Prison picked team')
CARD_DAYS = Ocr([], lang='cnocr', letter=(215, 175, 65), threshold=120, alphabet='0123456789', name='Prison card days')
CARD_ROLE = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=110, alphabet='织造剪裁', name='Prison card role')
CARD_TRAIT = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=155,
                 alphabet=''.join(GOOD_TRAITS + BAD_TRAITS + ('懒惰',)), name='Prison card trait')
CARD_TRAIT_HI = Ocr([], lang='cnocr', letter=(255, 255, 255), threshold=215,
                    alphabet=''.join(GOOD_TRAITS + BAD_TRAITS + ('懒惰',)), name='Prison card trait hi')
CARD_JOB = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=160,
               alphabet='安全质量主管包工头人力资源经理', name='Prison card job')
CARD_JOB_HI = Ocr([], lang='cnocr', letter=(255, 255, 255), threshold=215,
                  alphabet='安全质量主管包工头人力资源经理', name='Prison card job hi')
CARD_ID = Ocr([], lang='cnocr', letter=(0, 0, 0), threshold=150, alphabet='0123456789', name='Prison card id')
CARD_RATE = Ocr([], lang='cnocr', letter=(225, 185, 65), threshold=120, alphabet='0123456789%', name='Prison card rate')
CARD_STATUS = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=100, name='Prison card status')
ADMISSION_FIELD = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=120, name='Prison admission field')
EDITOR_LEADER_TOP = Ocr((886, 14, 1060, 44), lang='cnocr', letter=(245, 245, 245), threshold=130,
                        name='Prison editor leader top')
EDITOR_DETAIL_FIELD = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=130, name='Prison editor detail')
EDITOR_LEADER_BTN = Ocr((620, 662, 734, 695), lang='cnocr', letter=(40, 40, 40), threshold=120,
                        name='Prison editor leader button')
EDITOR_CARD_TRAIT = Ocr([], lang='cnocr', letter=(145, 145, 145), threshold=90,
                        alphabet=''.join(GOOD_TRAITS + BAD_TRAITS + ('懒惰',)), name='Prison editor card trait')
TRANSFER_ROUTE_CITY = Ocr([], lang='cnocr', letter=(215, 215, 215), threshold=120, name='Transfer route city')
TRANSFER_ROUTE_CAP = Ocr([], lang='cnocr', letter=(215, 215, 215), threshold=110, alphabet='0123456789/',
                         name='Transfer route cap')
TRANSFER_FIELD = Ocr([], lang='cnocr', letter=(235, 235, 235), threshold=130, name='Transfer field')

# Keep 蚕丝 excluded here: Lv36+ 缝纫工具包 -> 蚕丝 consumes scarce sewing kits.
PROCURE_INPUTS = {
    '羽绒': ('鸭',), '羊毛': ('绵羊',), '羊绒': ('山羊',), '纯棉布料': ('棉花',),
    '灯芯绒': ('棉花',), '蕾丝花边': ('亚麻',), '西服面料': ('羊毛',), '丝绸布料': ('蚕丝',),
}
DURATION_BOXES = {
    'short': (783, 657, 884, 693),
    'medium': (891, 657, 992, 693),
    'long': (999, 657, 1100, 693),
}
DURATION_DELAY_MINUTES = {'short': 125, 'medium': 245, 'long': 485}
TRANSFER_ROUTE_CITIES = ('修格里城', '海角城', '荒原站', '淘金乐园', '维蒂林场', '岚心城', '黑月游乐城')
TRAIT_NAMES = GOOD_TRAITS + BAD_TRAITS + ('懒惰',)
TRAIT_CHAR_MAP = {
    '细': '细致', '致': '细致', '热': '热情', '情': '热情', '幽': '幽默', '默': '幽默',
    '孤': '孤僻', '僻': '孤僻', '懒': '懒惰', '惰': '懒惰', '暴': '暴戾', '戾': '暴戾',
    '冲': '冲动', '动': '冲动', '胆': '胆小', '消': '消极', '极': '消极', '叛': '叛逆',
    '逆': '叛逆', '执': '执拗', '拗': '执拗', '吃': '贪吃', '婪': '贪婪', '贪': '贪婪',
}
GRADUATE_RAW_SEED = ('亚麻', '蚕丝', '绣线', '缝纫工具包', '太空棉', '芳纶纤维')


def _ocr_first(result):
    if isinstance(result, (list, tuple)):
        return str(result[0]) if result else ''
    return str(result) if result is not None else ''


def prison_number(text):
    text = str(text).strip()
    return int(text) if re.fullmatch(r'[0-9]+', text) else None


def prison_fraction(text):
    count = parse_fraction_text(text)
    return count if count is not None and 0 <= count[0] <= count[1] and count[1] > 0 else None


def prison_button(name, box):
    return Button(area=box, color=(), button=box, name=name)


def parse_trait(text):
    cleaned = re.sub(r'[^\u4e00-\u9fff]', '', str(text))
    for trait in TRAIT_NAMES:
        if trait in cleaned:
            return trait
    for char in cleaned:
        if char in TRAIT_CHAR_MAP:
            return TRAIT_CHAR_MAP[char]
    return ''


def parse_leader_job(text):
    cleaned = re.sub(r'[^\u4e00-\u9fff]', '', str(text))
    for job in LEADER_AUTO_ORDER:
        if job in cleaned:
            return job
    patterns = (
        ('包工头', ('包', '工', '头'), 1),
        ('质量主管', ('质', '量'), 1),
        ('安全主管', ('安', '全'), 1),
        ('人力资源经理', ('人', '力', '资', '源', '经', '理'), 2),
    )
    for job, chars, threshold in patterns:
        if sum(ch in cleaned for ch in chars) >= threshold:
            return job
    return ''


def _picker_same_view(img_a, img_b):
    if img_a is None or img_b is None or img_a.shape != img_b.shape:
        return False
    roi_a = img_a[90:580:8, 30:1240:8].astype(np.int16)
    roi_b = img_b[90:580:8, 30:1240:8].astype(np.int16)
    return float(np.abs(roi_a - roi_b).mean()) < 2.0


def _card_matches_candidate(entry, target_cand):
    tid = str(target_cand.get('id') or '')
    eid = str(entry.get('id') or '')
    if len(tid) == 6 and len(eid) == 6 and tid == eid:
        return True
    if entry.get('trait', '') != target_cand.get('trait', ''):
        return False
    if entry.get('job', '') != target_cand.get('job', ''):
        return False
    if target_cand.get('days') and entry.get('days') != target_cand.get('days'):
        return False
    if target_cand.get('rate') and entry.get('rate') != target_cand.get('rate'):
        return False
    return True


def parse_transfer_city(text):
    cleaned = re.sub(r'[^\u4e00-\u9fff]', '', str(text))
    for city in TRANSFER_ROUTE_CITIES:
        if city in cleaned or city[:2] in cleaned:
            return city
    for city in TRANSFER_ROUTE_CITIES:
        distinct = [ch for ch in city if ch != '城']
        if len(cleaned) >= 2 and sum(ch in cleaned for ch in distinct) >= max(1, len(distinct) - 1) and sum(
                ch in cleaned for ch in city) >= len(city) - 1:
            return city
    return ''


def find_picker_rows(image):
    """Return top-y offsets of visible 2x6 card rows on the prisoner picker screen."""
    if image is None or getattr(image, 'shape', (0, 0))[0] < 640:
        return [85, 308]
    gray = image.mean(axis=2)
    # Use the standard top page positions immediately when the header gap above row 0 is clean.
    if gray[72:81, 35:210].mean() < 110 and gray[83:87, 35:210].mean() > 140:
        return [85, 308]
    rows = []
    y = 72
    while y <= 425:
        hits = 0
        for col in range(6):
            x = 28 + 207 * col
            above = float(gray[y - 6:y - 1, x + 20:x + 160].mean())
            border = float(gray[y:y + 3, x + 20:x + 160].mean())
            strip = float(gray[y + 174:y + 196, x + 20:x + 160].mean())
            gap_below = float(gray[y + 209:y + 218, x + 20:x + 160].mean()) if y + 218 < 632 else 40.0
            if border > above + 30 and strip > 135 and gap_below < strip - 35:
                hits += 1
        if hits >= 1:
            rows.append(y)
            y += 180
        else:
            y += 1
    return rows or [85, 308]


def _duration_selected(image, tier):
    box = DURATION_BOXES.get(tier)
    if box is None or image is None or getattr(image, 'shape', (0, 0))[0] <= box[3]:
        return False
    x0, y0, x1, y1 = box
    rgb = image[y0:y1, x0:x1].mean(axis=(0, 1))
    return float(rgb[2] - rgb[0]) > 80.0


def order_is_deliverable(required, stock, action):
    return bool(required and stock is not None and stock >= required and
                any(label in action for label in ('提交', '递交', '交付', '完成订单')))


def read_raw_amount(image):
    """Read base raw-workshop yield and append any orange '+bonus' amount."""
    base = RAW_AMOUNT.ocr(image).replace(' ', '')
    crop = image[332:360, 215:335]
    red = crop[:, :, 0].astype(np.int16)
    blue = crop[:, :, 2].astype(np.int16)
    if ((red > 180) & (red - blue > 80)).sum() >= 15:
        bonus = RAW_BONUS.ocr(image).replace(' ', '').lstrip('+')
        if base.isdigit() and bonus.isdigit():
            return f'{base}+{bonus}'
    return base


def raw_fits_warehouse(capacity, amount):
    amount = str(amount).replace(' ', '')
    return bool(capacity and re.fullmatch(r'\d+(?:\+\d+)?', amount)
                and 0 < sum(map(int, amount.split('+'))) <= capacity[1] - capacity[0])


def recipe_priority(level, graduate, wanted):
    if level == 60 and graduate:
        return GRADUATE_RECIPES
    return tuple(dict.fromkeys([name for name in wanted if name in LEVELING_RECIPES] + list(LEVELING_RECIPES)))


def affordable_materials(counters):
    return bool(counters) and all(count and 0 < count[1] <= count[0] for count in counters)


class ResonancePrison(ResonanceProfile):
    """Run the center independently of caravan cargo and the current docking plan."""

    def _clear_prison_overlay(self):
        self.device.screenshot()
        if self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
            self.interval_clear(assets.PRISON_STORE_CANCEL)
            for _ in self.loop(skip_first=False, timeout=5):
                if self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                    break
                if self.appear_then_click(assets.PRISON_STORE_CANCEL, offset=OFFSET, interval=1):
                    continue
        elif self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
            self.appear_then_click(assets.PRISON_WEEKLY_CANCEL, offset=OFFSET, interval=1)
        elif self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
            self.device.click(prison_button('PRISON_TRANSFER_MODAL_CLOSE', (640, 35, 665, 52)))
            self.device.screenshot()
        elif self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
            self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1)
            self.wait_until_appear(assets.PRISON_EDITOR, offset=OFFSET, timeout=4, skip_first_screenshot=False)
            if self._unsaved_editor_modal(self.device.image):
                self.device.click(prison_button('PRISON_EDITOR_DISCARD', (200, 468, 430, 502)))
                self.device.screenshot()
        elif self._unsaved_editor_modal(self.device.image):
            self.device.click(prison_button('PRISON_EDITOR_DISCARD', (200, 468, 430, 502)))
            self.device.screenshot()
        elif self.appear(assets.PRISON_CENTER, offset=OFFSET):
            pass
        elif self.appear(assets.PRISON_ORDER_ENTRY, offset=OFFSET):
            self.device.click(prison_button('PRISON_ROOM_DISMISS', (1100, 260, 1200, 340)))
            self.device.screenshot()
        elif self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
            self.device.screenshot()

    @staticmethod
    def _unsaved_editor_modal(image):
        if image is None or getattr(image, 'shape', (0, 0))[0] < 520:
            return False
        left_gray = image[460:506, 200:430].mean(axis=(0, 1))
        right_rgb = image[460:506, 840:1080].mean(axis=(0, 1))
        bar = image[265:345, 420:860].mean()
        return (55 < left_gray.mean() < 120 and abs(float(left_gray[0] - left_gray[2])) < 15
                and float(right_rgb[2] - right_rgb[0]) > 90 and bar < 75)

    def goto_prison(self):
        self._clear_prison_overlay()
        self.ui_ensure(page_resonance_terminal, skip_first_screenshot=False)
        click = Timer(1.5)
        for _ in self.loop(timeout=15):
            if self.appear(assets.PRISON_HUB, offset=OFFSET):
                self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
                for _ in self.loop(skip_first=False, timeout=3):
                    if prison_fraction(RESIDENTS.ocr(self.device.image)) is not None:
                        break
                return True
            if self.appear(assets.OP_BACK, offset=OFFSET) and click.reached():
                card = find_sidebar_template(self.device.image, assets.TEMPLATE_PRISON_TERMINAL_CARD, ISLAND_CARD_ROI)
                if card is None:
                    card = find_sidebar_template(self.device.image, assets.TEMPLATE_TERMINAL_BIZ_TAB, SIDEBAR_ROI)
                if card is not None:
                    self.device.click(card)
                    click.reset()
        return False

    def admit_local_prisoners(self, residents, shortage):
        """Admit a bounded group from the existing queue at 云岫桥基地."""
        if not shortage or residents is None or residents[0] >= residents[1]:
            return False
        self.ui_ensure(page_resonance_prison_admission, skip_first_screenshot=False)
        pending = prison_fraction(AVAILABLE.ocr(self.device.image))
        if pending is None or pending[0] == 0:
            return False
        quantity = min(ADMISSION_BATCH, pending[0], shortage, residents[1] - residents[0])
        slots = []
        image = self.device.image
        for index in range(min(6, pending[0])):
            cx = 22 + 622 * (index % 2)
            cy = 72 + 180 * (index // 2)
            x = 593 + 620 * (index % 2)
            y = 143 + 180 * (index // 2)
            score, candidate = assets.TEMPLATE_PRISON_CANDIDATE.match_result(
                image[y - 25:y + 25, x - 28:x + 28])
            if score < 0.92:
                continue
            trait_crop = cv2.resize(image[cy + 78:cy + 106, cx + 180:cx + 315], None, fx=2, fy=2)
            trait = parse_trait(ADMISSION_FIELD.ocr([trait_crop], direct_ocr=True)[0])
            slots.append((PERSONALITY.get(trait, 0), -index, candidate.move((x - 28, y - 25))))
        for _, _, button in sorted(slots, reverse=True)[:quantity]:
            if self.appear(assets.PRISON_ADMISSION, offset=OFFSET):
                self.device.click(button)
                self.device.screenshot()
        submitted = self.appear_then_click(assets.PRISON_ADMIT, offset=OFFSET, interval=3)
        if not submitted:
            return False
        for _ in self.loop(skip_first=False, timeout=12):
            if self.appear_then_click(assets.PRISON_ADMISSION_RESULT, offset=OFFSET, interval=2):
                continue
            if self.appear(assets.PRISON_ROSTER, offset=OFFSET):
                self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
                current = prison_fraction(RESIDENTS.ocr(self.device.image))
                if current and current[0] > residents[0]:
                    logger.info('整顿中心已办理入住 %d 人', current[0] - residents[0])
                    return True
                break
        logger.warning('未确认囚犯入住结果')
        return False

    def count_expiring_residents(self):
        self.ui_ensure(page_resonance_prison_roster, skip_first_screenshot=False)
        image = self.device.image
        fields = [image[y + 8:y + 52, x + 480:x + 608] for y in (73, 313) for x in (24, 646)]
        return sum(bool(re.search(r'(?:^|\D)[01]\s*天', label)) for label in PRISON_FIELD.ocr(fields, direct_ocr=True))

    def collect_ready_raw(self):
        """Collect only visible, completed raw workshop batches."""
        self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
        self.wait_until_still((800, 260, 1270, 590), timeout=1.5, skip_first_screenshot=False)
        ready = assets.TEMPLATE_PRISON_RAW_READY.match_multi(self.device.image[260:590, 800:], similarity=0.92)
        for hit in ready[:4]:
            button = hit.move((800, 260))
            x0, y0, x1, y1 = button.area
            image = self.device.image
            score, _ = assets.TEMPLATE_PRISON_RAW_READY.match_result(image[y0 - 4:y1 + 4, x0 - 4:x1 + 4])
            if score >= 0.92 and self.appear(assets.PRISON_CENTER, offset=OFFSET):
                self.device.click(button)
            else:
                continue
            opened = False
            for _ in self.loop(skip_first=False, timeout=9):
                if self.appear(assets.PRISON_RAW, offset=OFFSET):
                    opened = True
                    break
                if self.appear_then_click(assets.PRISON_RAW_OPEN, offset=OFFSET, interval=2):
                    continue
            if not opened:
                return
            image = self.device.image
            capacity = prison_fraction(RAW_WAREHOUSE.ocr(image))
            amount_text = read_raw_amount(image)
            if not raw_fits_warehouse(capacity, amount_text):
                moved = False
                if capacity and re.fullmatch(r'\d+(?:\+\d+)?', amount_text) and getattr(self, '_allow_move', False):
                    room = PRISON_FIELD.ocr([image[21:53, 355:578]], direct_ocr=True)[0]
                    category = next((key for key, label in (
                        ('plant', '植物纤维'), ('animal', '动物纤维'),
                        ('sewing', '缝纫工具'), ('artificial', '人造纤维'),
                    ) if label in room), None)
                    output = sum(map(int, amount_text.split('+')))
                    if category and self.make_raw_space(output) and self.raw_room(category):
                        image = self.device.image
                        moved = raw_fits_warehouse(prison_fraction(RAW_WAREHOUSE.ocr(image)), read_raw_amount(image))
                if moved:
                    if self.appear_then_click(assets.PRISON_RAW_CLAIM, offset=OFFSET, interval=3):
                        self.wait_raw_claim()
                else:
                    logger.info('原料仓剩余空间不足或领取数量无法确认，本批留在车间')
            elif self.appear_then_click(assets.PRISON_RAW_CLAIM, offset=OFFSET, interval=3):
                self.wait_raw_claim()
            self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)

    def wait_raw_claim(self):
        settled = 0
        for _ in self.loop(skip_first=False, timeout=10):
            if self.appear_then_click(assets.PRISON_OVERFLOW, offset=OFFSET, interval=2):
                settled = 0
                continue
            if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                settled = 0
                continue
            if self.handle_reward_popup():
                settled = 0
                continue
            if (self.appear(assets.PRISON_RAW, offset=OFFSET)
                    and not assets.PRISON_RAW_CLAIM.match(self.device.image, offset=OFFSET)):
                settled += 1
                if settled >= 2:
                    return
            else:
                settled = 0
        logger.warning('原料领取结果未确认')

    def warehouse_capacities(self):
        image = self.device.image
        values = STORE_CAPS.ocr([image[y:y + 23, 1145:1260] for y in (267, 603)], direct_ocr=True)
        return tuple(prison_fraction(value) for value in values)

    def warehouses_connected(self):
        return (self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET)
                and self.appear(assets.PRISON_STORE_CONNECT, offset=OFFSET))

    def make_raw_space(self, output):
        """Transfer only known, unreserved goods into the other prison warehouse."""
        self.ui_ensure(page_resonance_prison_warehouse, skip_first_screenshot=False)
        if not self.warehouses_connected():
            if self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                self.device.click(prison_button('PRISON_STORE_TOGGLE_LINK', (873, 374, 966, 399)))
                self.wait_until_appear(assets.PRISON_STORE_CONNECT, offset=OFFSET, timeout=5,
                                       skip_first_screenshot=False)
        if not self.warehouses_connected():
            return False
        raw, finished = self.warehouse_capacities()
        if not raw or not finished or output > (raw[1] - raw[0]) + (finished[1] - finished[0]):
            return False
        if output <= raw[1] - raw[0]:
            return True
        def _raw_fixed_selected(image):
            return float(image[246:256, 1142:1152].mean()) > float(image[246:256, 1223:1233].mean()) + 20

        changed_mode = not _raw_fixed_selected(self.device.image)
        if changed_mode:
            fixed_timer = Timer(1.2)
            for _ in self.loop(skip_first=False, timeout=4):
                if _raw_fixed_selected(self.device.image):
                    break
                if fixed_timer.reached() and self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                    self.device.click(prison_button('PRISON_STORE_RAW_FIXED_CLICK', (1095, 240, 1155, 262)))
                    fixed_timer.reset()
        known = set(RECIPE_INPUTS)
        known.update(material for materials in RECIPE_INPUTS.values() for material in materials)
        try:
            if not _raw_fixed_selected(self.device.image):
                return False
            for _ in range(10):
                moved_any = False
                for y in (97, 193):
                    for x in (585, 680, 776, 871, 967):
                        if not getattr(self, '_allow_move', True):
                            return False
                        if self.try_warehouse_stack(x, y, output, raw, finished, known):
                            raw, finished = self.warehouse_capacities()
                            if not raw or not finished:
                                return False
                            if raw[1] - raw[0] >= output:
                                return True
                            moved_any = True
                            break
                    if moved_any:
                        break
                if not moved_any:
                    break
        finally:
            if changed_mode and self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                self.device.click(prison_button('PRISON_STORE_RAW_MAX_MODE', (1218, 241, 1237, 261)))
        return False

    def try_warehouse_stack(self, x, y, output, raw, finished, known):
        image = self.device.image
        if image[y + 65:y + 81, x + 63:x + 82].std() < 16:
            return False
        if self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
            self.device.click(prison_button('PRISON_STORE_ITEM', (x + 21, y + 19, x + 66, y + 62)))
            self.wait_until_appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET, timeout=4, skip_first_screenshot=False)
        if self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
            name = STORE_NAME.ocr(self.device.image).replace(' ', '')
            qty = prison_fraction(STORE_AMOUNT.ocr(self.device.image))
            reserved = max(self._reserved.get(name, 0), self._material_needs.get(name, 0))
            amount = move_for_claim(raw, output, finished, qty[1], reserved) if qty and name in known else 0
            if amount and amount == qty[1]:
                max_timer = Timer(0.8)
                for _ in self.loop(skip_first=False, timeout=2.5):
                    qty = prison_fraction(STORE_AMOUNT.ocr(self.device.image))
                    if qty and qty[0] == amount:
                        break
                    if max_timer.reached() and self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
                        self.device.click(prison_button('PRISON_STORE_MAX', (874, 386, 922, 418)))
                        max_timer.reset()
            elif amount and amount != qty[0]:
                slider_x = 507 + round(267 * (amount - 1) / max(1, qty[1] - 1))
                if self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
                    self.device.click(prison_button('PRISON_STORE_SLIDER', (slider_x - 2, 399, slider_x + 2, 420)))
                    self.wait_until_still((596, 371, 689, 401), timeout=1, skip_first_screenshot=False)
                    qty = prison_fraction(STORE_AMOUNT.ocr(self.device.image))
                for _ in range(10):
                    if not qty or qty[0] == amount:
                        break
                    step_btn = (prison_button('PRISON_STORE_PLUS', (812, 386, 852, 418))
                                if qty[0] < amount else assets.PRISON_STORE_AMOUNT)
                    if self.appear(assets.PRISON_STORE_AMOUNT, offset=OFFSET):
                        self.device.click(step_btn)
                        self.wait_until_still((596, 371, 689, 401), timeout=0.8, skip_first_screenshot=False)
                        qty = prison_fraction(STORE_AMOUNT.ocr(self.device.image))
                    else:
                        break
            if amount and qty and qty[0] == amount:
                self.interval_clear(assets.PRISON_STORE_CONFIRM)
                if self.appear_then_click(assets.PRISON_STORE_CONFIRM, offset=OFFSET, interval=1):
                    if self.wait_until_appear(assets.PRISON_WAREHOUSE, offset=OFFSET, timeout=6,
                                              skip_first_screenshot=False):
                        after = self.warehouse_capacities()
                        if after[0] and after[1] and raw[0] - after[0][0] == after[1][0] - finished[0] == amount:
                            logger.info('双仓调拨 %s %d 件，给待领原料腾出空间', name, amount)
                            return True
                        logger.warning('未确认双仓调拨结果，停止本轮腾仓')
                        self._allow_move = False
                return False
            self.interval_clear(assets.PRISON_STORE_CANCEL)
            for _ in self.loop(skip_first=False, timeout=5):
                if self.appear(assets.PRISON_WAREHOUSE, offset=OFFSET):
                    break
                if self.appear_then_click(assets.PRISON_STORE_CANCEL, offset=OFFSET, interval=1):
                    continue
        return False

    def raw_room(self, category):
        self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
        template = getattr(assets, 'TEMPLATE_PRISON_RAW_' + category.upper())
        hit, button = template.match_result(self.device.image[175:597, 790:])
        if hit >= 0.91 and self.appear(assets.PRISON_CENTER, offset=OFFSET):
            self.device.click(button.move((790, 175)))
            for _ in self.loop(skip_first=False, timeout=9):
                if self.appear(assets.PRISON_RAW, offset=OFFSET):
                    return True
                if self.appear_then_click(assets.PRISON_RAW_OPEN, offset=OFFSET, interval=2):
                    continue
        return False

    def select_raw_recipe(self, material):
        if self.appear(assets.PRISON_RAW, offset=OFFSET):
            image = self.device.image
            slots = [576 + 152 * i for i in range(4)]
            labels = PRISON_FIELD.ocr([image[236:262, x:x + 142] for x in slots], direct_ocr=True)
            for x, label in zip(slots, labels):
                if material in label.replace(' ', '') and '解锁' not in label:
                    self.device.click(prison_button('PRISON_RAW_RECIPE', (x + 42, 164, x + 107, 218)))
                    self.wait_until_still((221, 234, 329, 356), timeout=3, skip_first_screenshot=False)
                    return True
        return False

    def _raw_backup_tab_selected(self, image):
        return float(image[278:316, 885:1225].mean()) > float(image[278:316, 540:880].mean()) + 20

    def _fill_raw_tab(self, limit, is_backup=False):
        target_tab = assets.PRISON_RAW_RESERVE_TAB if is_backup else assets.PRISON_RAW_TEAM_TAB
        if self.appear_then_click(target_tab, offset=OFFSET, interval=1):
            for _ in self.loop(skip_first=False, timeout=2.5):
                if self._raw_backup_tab_selected(self.device.image) == is_backup:
                    break
        if self.appear_then_click(assets.PRISON_RAW_SELECT_TEAM, offset=OFFSET, interval=2):
            if self.wait_until_appear(assets.PRISON_TEAM_SELECT, offset=OFFSET, timeout=7,
                                      skip_first_screenshot=False):
                filled = self.fill_team_picker(limit, raw=True)
                if filled:
                    self.wait_until_appear(assets.PRISON_RAW, offset=OFFSET, timeout=6,
                                           skip_first_screenshot=False)
                else:
                    for _ in self.loop(skip_first=False, timeout=6):
                        if self.appear(assets.PRISON_RAW, offset=OFFSET):
                            break
                        if self.appear_then_click(assets.OP_BACK, offset=OFFSET, interval=2):
                            continue
        if is_backup and self.appear(assets.PRISON_RAW, offset=OFFSET) and self._raw_backup_tab_selected(self.device.image):
            self.appear_then_click(assets.PRISON_RAW_TEAM_TAB, offset=OFFSET, interval=1)
            for _ in self.loop(skip_first=False, timeout=2):
                if not self._raw_backup_tab_selected(self.device.image):
                    break

    def maintain_raw_workshops(self, staff=True):
        """Start a raw-material line only when verified product/order needs call for it."""
        raw_needs = resolve_raw_needs(self._material_needs)
        if not raw_needs:
            return False
        started = False
        backup_staff = (bool(getattr(self.config, 'ResonancePrison_RawBackupStaff', True))
                        if hasattr(self, 'config') else False)
        for category, outputs in RAW_ROOMS.items():
            material = max(outputs, key=lambda name: raw_needs.get(name, 0))
            if not raw_needs.get(material):
                continue
            if not self.raw_room(category):
                continue
            image = self.device.image
            workers = prison_fraction(RAW_WORKERS.ocr(image))
            can_collect = self.appear(assets.PRISON_RAW_CLAIM, offset=OFFSET)
            if can_collect or workers is None or '开始生产' not in RAW_START.ocr(image).replace(' ', ''):
                continue
            if self.select_raw_recipe(material):
                if staff and workers[0] < workers[1]:
                    self._fill_raw_tab(workers[1], is_backup=False)
                if staff and backup_staff:
                    backup = prison_fraction(RAW_BACKUP_WORKERS.ocr(self.device.image))
                    if backup and backup[0] < backup[1]:
                        self._fill_raw_tab(backup[1], is_backup=True)
                if self.start_raw_batch(material):
                    started = True
        return started

    def _cancel_raw_deposit(self):
        self.interval_clear(assets.PRISON_WEEKLY_CANCEL)
        for _ in self.loop(skip_first=False, timeout=4):
            if self.appear(assets.PRISON_RAW, offset=OFFSET):
                break
            if self.appear_then_click(assets.PRISON_WEEKLY_CANCEL, offset=(20, 20), interval=1):
                continue
        return False

    def deposit_raw_coins(self, deficit, mode='needed', before_balance=0):
        """Top up raw workshop pre-deposit coins when balance is below cycle cost."""
        if deficit <= 0 or mode not in ('needed', 'max'):
            return False
        if self.appear(assets.PRISON_RAW, offset=OFFSET):
            self.interval_clear(assets.PRISON_RAW_DEPOSIT)
        else:
            return False
        opened = False
        for _ in self.loop(skip_first=False, timeout=5):
            if self.appear(assets.PRISON_WEEKLY_CONFIRM, offset=(20, 20)):
                opened = True
                break
            if self.appear_then_click(assets.PRISON_RAW_DEPOSIT, offset=OFFSET, interval=1.5):
                continue
        if not opened:
            return False

        image = self.device.image
        title = RAW_DEPOSIT_TITLE.ocr(image).replace(' ', '')
        qty = prison_fraction(RAW_DEPOSIT_AMOUNT.ocr(image))
        if not any(ch in title for ch in ('盟', '币')) or not qty or qty[1] < deficit:
            return self._cancel_raw_deposit()

        if mode == 'max' or deficit >= qty[1]:
            max_timer = Timer(0.8)
            for _ in self.loop(skip_first=False, timeout=2.5):
                qty = prison_fraction(RAW_DEPOSIT_AMOUNT.ocr(self.device.image))
                if qty and qty[0] == qty[1]:
                    break
                if max_timer.reached() and self.appear(assets.PRISON_WEEKLY_CONFIRM, offset=(20, 20)):
                    self.device.click(prison_button('PRISON_RAW_DEPOSIT_MAX', (863, 355, 923, 405)))
                    max_timer.reset()
            if not qty or qty[0] < deficit:
                return self._cancel_raw_deposit()
        else:
            slider_x = raw_deposit_slider_x(deficit, qty[1])
            for attempt in range(4):
                x = min(772, slider_x + 8 * attempt)
                if self.appear(assets.PRISON_WEEKLY_CONFIRM, offset=(20, 20)):
                    self.device.click(prison_button('PRISON_RAW_DEPOSIT_SLIDER', (x - 2, 378, x + 2, 400)))
                    self.wait_until_still((550, 348, 730, 382), timeout=1, skip_first_screenshot=False)
                    qty = prison_fraction(RAW_DEPOSIT_AMOUNT.ocr(self.device.image))
                    if qty and qty[0] >= deficit:
                        break
            if not qty or qty[0] < deficit:
                return self._cancel_raw_deposit()

        self.interval_clear(assets.PRISON_WEEKLY_CONFIRM)
        confirmed = False
        for _ in self.loop(skip_first=False, timeout=6):
            if self.appear(assets.PRISON_RAW, offset=OFFSET):
                confirmed = True
                break
            if self.appear_then_click(assets.PRISON_WEEKLY_CONFIRM, offset=(20, 20), interval=1.5):
                continue
        if not confirmed:
            if self.appear(assets.PRISON_WEEKLY_CANCEL, offset=(20, 20)):
                return self._cancel_raw_deposit()
            return False

        after = prison_number(RAW_DEPOSIT.ocr(self.device.image))
        if after is not None and after > before_balance:
            logger.info('原料车间自动预存铁盟币 %d（余额 %d -> %d）', qty[0], before_balance, after)
            return True
        return False

    def start_raw_batch(self, material):
        image = self.device.image
        workers = prison_fraction(RAW_WORKERS.ocr(image))
        storage = prison_fraction(RAW_WAREHOUSE.ocr(image))
        power = prison_fraction(POWER.ocr(image))
        power_cost = prison_number(RAW_POWER_COST.ocr(image))
        balance = prison_number(RAW_DEPOSIT.ocr(image))
        cost = prison_number(RAW_CYCLE_COST.ocr(image))
        amount = prison_number(RAW_YIELD.ocr(image))
        free = storage[1] - storage[0] - getattr(self, '_planned_raw', 0) if storage else 0
        if not (workers and workers[0] > 0 and storage and power and balance is not None and cost and cost > 0
                and free > 0):
            return False
        if power_cost is not None and power[0] + power_cost > power[1]:
            return False
        if amount and amount > free:
            return False
        if balance < cost:
            deposit_mode = (getattr(self.config, 'ResonancePrison_RawDeposit', 'none')
                            if hasattr(self, 'config') else 'none')
            if deposit_mode in ('needed', 'max') and self.deposit_raw_coins(
                    cost - balance, mode=deposit_mode, before_balance=balance):
                image = self.device.image
                balance = prison_number(RAW_DEPOSIT.ocr(image))
                amount = prison_number(RAW_YIELD.ocr(image))
        if not (balance is not None and 0 < cost <= balance and amount and amount <= free):
            return False
        if self.appear(assets.PRISON_RAW, offset=OFFSET) and '开始生产' in RAW_START.ocr(image).replace(' ', ''):
            self.device.click(prison_button('PRISON_RAW_START', (200, 655, 349, 692)))
            for _ in self.loop(skip_first=False, timeout=8):
                if self.appear(assets.PRISON_RAW, offset=OFFSET):
                    action = RAW_START.ocr(self.device.image)
                    if any(word in action for word in ('停止', '生产中', '加速')):
                        logger.info('原料车间已开始生产 %s，预计 %d 件', material, amount)
                        self._planned_raw = getattr(self, '_planned_raw', 0) + amount
                        return True
        return False

    def procurement_cards(self, template):
        image = self.device.image
        hits = template.match_multi(image[644:693, 590:1263], similarity=0.90, threshold=60)
        for hit in sorted(hits, key=lambda item: item.area[0]):
            button = hit.move((590, 644))
            x = (button.button[0] + button.button[2]) // 2
            if x < 740 or x > 1125:
                continue
            yield x, button

    def procure_materials(self, reserved, spend=True):
        self.ui_ensure(page_resonance_prison_procure, skip_first_screenshot=False)
        for _ in self.loop(skip_first=False, timeout=2.5):
            if prison_fraction(PROCURE_CAPACITY.ocr(self.device.image)) is not None:
                break
        started = False
        raw_needs = resolve_raw_needs(self._material_needs)
        for _ in range(4):
            for _ in range(3):
                image = self.device.image
                storage = prison_fraction(PROCURE_CAPACITY.ocr(image))
                if storage is None:
                    return started
                claimed = False
                for x, button in self.procurement_cards(assets.TEMPLATE_PRISON_PROCURE_READY):
                    amount = prison_number(PROCURE_AMOUNT.ocr([image[454:496, x - 135:x - 35]], direct_ocr=True)[0])
                    if amount and amount <= storage[1] - storage[0] and self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                        self.device.click(button)
                        self.verify_procurement_claim(storage, amount)
                        claimed = True
                        break
                if not claimed:
                    break
            image = self.device.image
            storage = prison_fraction(PROCURE_CAPACITY.ocr(image))
            if storage is None:
                break
            if spend:
                for x, button in self.procurement_cards(assets.TEMPLATE_PRISON_PROCURE_BUY):
                    if (self.procurement_fits(x, storage, reserved, raw_needs)
                            and self.appear(assets.PRISON_PROCURE, offset=OFFSET)):
                        self.device.click(button)
                        if self.verify_procurement_start(x):
                            started = True
            if self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                self.device.swipe((1170, 398), (710, 398), duration=0.45, name='PRISON_PROCURE_SCROLL')
                self.wait_until_still((600, 93, 1246, 148), timeout=3, skip_first_screenshot=False)
        return started

    def procurement_fits(self, x, storage, reserved, raw_needs=None):
        image = self.device.image
        title = PROCURE_TITLE.ocr([image[102:136, x - 120:x + 120]], direct_ocr=True)[0]
        amount_text = PROCURE_AMOUNT.ocr([image[454:496, x - 135:x - 35]], direct_ocr=True)[0]
        name = re.sub(r'[^\u4e00-\u9fff]', '', title).replace('订单', '')
        amount = prison_number(amount_text)
        inputs = PROCURE_INPUTS.get(name)
        needs = raw_needs if raw_needs is not None else self._material_needs
        if not inputs or not (needs.get(name) or self._material_needs.get(name)) or not amount:
            return False
        if amount > storage[1] - storage[0] - getattr(self, '_planned_raw', 0):
            return False
        counts = []
        for left in (x - 136, x - 47, x + 42):
            material = image[546:610, left + 8:left + 68]
            if float(material.std()) > 15:
                counts.append(image[614:640, left:left + 78])
        if len(counts) != len(inputs):
            return False
        values = PROCURE_COUNT.ocr(counts, direct_ocr=True)
        for ingredient, value in zip(inputs, values):
            pair = parse_fraction_text(value)
            if not pair or not 0 < pair[0] <= pair[1]:
                return False
            if pair[1] - pair[0] < max(reserved.get(ingredient, 0), self._material_needs.get(ingredient, 0),
                                       needs.get(ingredient, 0)):
                return False
        self._procure_plan = (name, amount)
        return True

    def verify_procurement_start(self, x):
        name, amount = self._procure_plan
        for _ in self.loop(skip_first=False, timeout=7):
            if self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                image = self.device.image
                label = PRISON_FIELD.ocr([image[427:453, x - 18:x + 140]], direct_ocr=True)[0]
                if '剩余时间' in label.replace(' ', ''):
                    self._planned_raw = getattr(self, '_planned_raw', 0) + amount
                    logger.info('采购 %s 已开始，预计 %s 份', name, amount)
                    return True
        return False

    def verify_procurement_claim(self, before, amount):
        settled = 0
        for _ in self.loop(skip_first=False, timeout=10):
            if self.appear_then_click(assets.PRISON_OVERFLOW, offset=OFFSET, interval=2):
                settled = 0
                continue
            if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                settled = 0
                continue
            if self.handle_reward_popup():
                settled = 0
                continue
            if self.appear(assets.PRISON_PROCURE, offset=OFFSET):
                current = prison_fraction(PROCURE_CAPACITY.ocr(self.device.image))
                ready_left = list(self.procurement_cards(assets.TEMPLATE_PRISON_PROCURE_READY))
                if (current and current[0] >= before[0] + amount) or not ready_left:
                    settled += 1
                    if settled >= 2:
                        logger.info('已领取采购原料 %s 份', amount)
                        return True
                else:
                    settled = 0
            else:
                settled = 0
        return False

    def _delete_bad_daily_order(self, index, previous_name):
        y = 87 + 74 * index
        if self.appear(assets.PRISON_DAILY, offset=OFFSET):
            self.device.click(prison_button('PRISON_DAILY_DELETE', (625, 598, 649, 649)))
            for _ in self.loop(skip_first=False, timeout=5):
                if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                    image = self.device.image
                    row = ORDER_ROW.ocr([image[y:y + 34, 1096:1220]], direct_ocr=True)[0].strip()
                    updated_name = ORDER_NAMES.ocr(image).strip().replace(' ', '')
                    if any(word in row for word in ('调度中', '暂无')) or (
                            updated_name and updated_name != previous_name):
                        logger.info('已删除低效每日订单 %s，等待免费刷新', previous_name)
                        return True
        return False

    def deliver_daily_orders(self, reserved=None, delete_bad=False):
        """Fulfill covered daily orders, optionally delete non-leveling ones, and return unmet recipes."""
        wanted = []
        self.ui_ensure(page_resonance_prison_daily, skip_first_screenshot=False)
        index = 0
        for _ in range(16):
            if index >= 8:
                break
            y = 87 + 74 * index
            image = self.device.image
            list_visible = self.appear(assets.PRISON_DAILY, offset=OFFSET)
            if not list_visible:
                break
            row = ORDER_ROW.ocr([image[y:y + 34, 1096:1220]], direct_ocr=True)[0].strip()
            if not row or any(word in row for word in ('解锁', '调度中', '暂无')) or ('调' in row and '中' in row):
                index += 1
                continue
            if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                self.device.click(prison_button('PRISON_DAILY_ORDER', (1100, y + 7, 1254, y + 50)))
            self.wait_until_still((602, 164, 1049, 206), timeout=3, skip_first_screenshot=False)
            list_visible = self.appear(assets.PRISON_DAILY, offset=OFFSET)
            if not list_visible:
                break
            image = self.device.image
            name = ORDER_NAMES.ocr(image).strip().replace(' ', '')
            stock = prison_number(ORDER_STOCK.ocr(image))
            available = None if stock is None else max(0, stock - (reserved or {}).get(name, 0))
            if not name or not order_is_deliverable(prison_number(ORDER_AMOUNT.ocr(image)), available,
                                                    ORDER_ACTION.ocr(image)):
                if name in LEVELING_RECIPES:
                    wanted.append(name)
                elif delete_bad and name and self._delete_bad_daily_order(index, name):
                    continue
                index += 1
                continue
            if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                self.device.click(prison_button('PRISON_ORDER_DELIVER', (876, 600, 1035, 654)))
            receipt = False
            for _ in self.loop(skip_first=False, timeout=8):
                if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                    receipt = True
                    continue
                if self.handle_reward_popup():
                    receipt = True
                    continue
                if self.appear(assets.PRISON_DAILY, offset=OFFSET):
                    updated_name = ORDER_NAMES.ocr(self.device.image).strip().replace(' ', '')
                    remaining_stock = prison_number(ORDER_STOCK.ocr(self.device.image))
                    if receipt or (updated_name != name) or (
                            updated_name == name and remaining_stock is not None and remaining_stock < stock):
                        logger.info('已交付整顿中心订单 %s', name)
                        break
            else:
                logger.warning('未确认整顿中心订单已经交付')
                break
        return wanted

    def weekly_row(self, index):
        y = 191 + 75 * index
        if self.appear(assets.PRISON_WEEKLY, offset=OFFSET):
            self.device.click(prison_button('PRISON_WEEKLY_ROW', (1090, y + 5, 1235, y + 47)))
            self.wait_until_still((608, 118, 842, 154), timeout=3, skip_first_screenshot=False)
        if self.appear(assets.PRISON_WEEKLY, offset=OFFSET):
            image = self.device.image
            name = WEEKLY_NAME.ocr(image).replace(' ', '')
            progress = prison_fraction(WEEKLY_PROGRESS.ocr(image))
            stock = prison_number(WEEKLY_STOCK.ocr(image))
            step = re.search(r'\d+', WEEKLY_STEP.ocr(image))
            accept = self.appear(assets.PRISON_WEEKLY_ACCEPT, offset=OFFSET)
            deliver = self.appear(assets.PRISON_WEEKLY_DELIVER, offset=OFFSET)
            action = WEEKLY_ACTION.ocr(image).replace(' ', '')
            if name and progress and stock is not None and step and (accept or deliver or '交付' in action):
                return WeeklyOrder(name, stock, progress[0], progress[1], int(step.group()), not accept)
        return None

    def accept_weekly(self, require_owned=True):
        if self.appear_then_click(assets.PRISON_WEEKLY_ACCEPT, offset=OFFSET, interval=2):
            self.wait_until_appear(assets.PRISON_WEEKLY_ACCEPT_CHECK, offset=OFFSET, timeout=5,
                                   skip_first_screenshot=False)
            if self.appear(assets.PRISON_WEEKLY_ACCEPT_CHECK, offset=OFFSET):
                modal_text = WEEKLY_MODAL_TEXT.ocr(self.device.image).replace(' ', '')
                if require_owned and '未拥有' in modal_text:
                    logger.info('周单配方尚未拥有，取消接单避免占用不可撤销名额')
                    if self.appear_then_click(assets.PRISON_WEEKLY_ACCEPT_CANCEL, offset=OFFSET, interval=2):
                        self.wait_until_disappear(assets.PRISON_WEEKLY_ACCEPT_CHECK, offset=OFFSET, timeout=5)
                    return False
                self.appear_then_click(assets.PRISON_WEEKLY_ACCEPT_CONFIRM, offset=OFFSET, interval=2)
                return self.wait_until_appear(assets.PRISON_WEEKLY_DELIVER, offset=OFFSET, timeout=7,
                                               skip_first_screenshot=False)
        return False

    def deliver_weekly(self, order):
        target = weekly_quantity(order)
        if target == 0:
            return False
        if self.appear_then_click(assets.PRISON_WEEKLY_DELIVER, offset=OFFSET, interval=2):
            self.wait_until_appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET, timeout=6, skip_first_screenshot=False)
        if self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
            qty = prison_fraction(WEEKLY_QUANTITY.ocr(self.device.image))
            wanted_qty = min(target, qty[1]) if qty else target
            if qty and qty[0] != wanted_qty:
                steps = qty[1] // order.step
                if steps and target >= qty[1]:
                    if self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
                        self.device.click(prison_button('PRISON_WEEKLY_MAX', (872, 360, 916, 398)))
                        self.device.screenshot()
                        qty = prison_fraction(WEEKLY_QUANTITY.ocr(self.device.image))
                elif steps > 1:
                    x = 510 + round(264 * (wanted_qty // order.step - 1) / (steps - 1))
                    if self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
                        self.device.click(prison_button('PRISON_WEEKLY_SLIDER', (x - 2, 381, x + 2, 397)))
                        self.device.screenshot()
                        qty = prison_fraction(WEEKLY_QUANTITY.ocr(self.device.image))
                for _ in range(10):
                    if not qty or qty[0] == wanted_qty:
                        break
                    step_btn = prison_button(
                        'PRISON_WEEKLY_INC' if qty[0] < wanted_qty else 'PRISON_WEEKLY_DEC',
                        (799, 360, 855, 405) if qty[0] < wanted_qty else (427, 360, 480, 405),
                    )
                    if self.appear(assets.PRISON_WEEKLY_AMOUNT, offset=OFFSET):
                        self.device.click(step_btn)
                        self.device.screenshot()
                        qty = prison_fraction(WEEKLY_QUANTITY.ocr(self.device.image))
                    else:
                        break
            if qty and 0 < qty[0] <= target and qty[0] % order.step == 0:
                if self.appear_then_click(assets.PRISON_WEEKLY_CONFIRM, offset=OFFSET, interval=2):
                    for _ in self.loop(skip_first=False, timeout=10):
                        if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                            continue
                        if self.handle_reward_popup():
                            continue
                        if self.appear(assets.PRISON_WEEKLY, offset=OFFSET):
                            progress = prison_fraction(WEEKLY_PROGRESS.ocr(self.device.image))
                            if progress and progress[0] >= order.progress + qty[0]:
                                logger.info('周单 %s 已交付 %s 份', order.name, qty[0])
                                return True
            self.appear_then_click(assets.PRISON_WEEKLY_CANCEL, offset=OFFSET, interval=2)
        return False

    def handle_weekly_orders(self, graduate=False, spend=True):
        self.ui_ensure(page_resonance_prison_weekly, skip_first_screenshot=False)
        slots = prison_fraction(WEEKLY_SLOTS.ocr(self.device.image))
        rows = {}
        for index in range(5):
            row = self.weekly_row(index)
            if row:
                rows[index] = row
        new = (choose_weekly_orders(rows.values(), slots[1] - slots[0], {}, leveling_only=not graduate)
               if slots and not graduate else [])
        if spend:
            for index, order in list(rows.items()):
                if not order.accepted and order not in new:
                    continue
                live = self.weekly_row(index)
                if live is None or live != order:
                    continue
                if not live.accepted and self.accept_weekly(require_owned=live.stock < live.total):
                    live = self.weekly_row(index)
                if live and live.accepted and self.deliver_weekly(live):
                    live = self.weekly_row(index)
                if live:
                    rows[index] = live
        return reserve_orders(rows.values())

    def current_workshop_index(self):
        return parse_workshop_index(WORKSHOP_HEADER.ocr(self.device.image))

    def _workshop_nav_open(self, image):
        box = workshop_nav_card_box(0)
        if box is None:
            return False
        x0, _, x1, _ = box
        card0 = image[300:435, x0 + 10:x1 - 10]
        if float(card0[:, :, 2].mean() - card0[:, :, 0].mean()) <= 25.0:
            return False
        return '导航' in WORKSHOP_NAV_TITLE.ocr(image).replace(' ', '')

    def _workshop_nav_slot_unlocked(self, image, index):
        box = workshop_nav_card_box(index)
        if box is None:
            return False
        x0, _, x1, _ = box
        card = image[300:435, x0 + 10:x1 - 10]
        return float(card[:, :, 2].mean() - card[:, :, 0].mean()) > 25.0

    def _close_workshop_nav(self):
        blank = prison_button('PRISON_WORKSHOP_NAV_CLOSE', (640, 140, 680, 180))
        close_timer = Timer(1.0)
        for _ in self.loop(skip_first=False, timeout=4):
            if not self._workshop_nav_open(self.device.image):
                return True
            if close_timer.reached() and self.appear(assets.PRISON_WORKSHOP, offset=OFFSET):
                self.device.click(blank)
                close_timer.reset()
        return not self._workshop_nav_open(self.device.image)

    def _page_visible(self, page):
        if 'ui_page_appear' in getattr(self, '__dict__', {}) or hasattr(self.device, 'stuck_record_add'):
            return self.ui_page_appear(page, offset=OFFSET)
        buttons = page.check_button if isinstance(page.check_button, (list, tuple)) else (page.check_button,)
        return any(btn.match(self.device.image, offset=OFFSET) for btn in buttons)

    def switch_workshop_via_nav(self, index):
        """Switch directly to 0-based manufacturing workshop `index` via 车间导航 modal."""
        if index < 0 or index >= 6:
            self._workshop_missing = True
            return False
        if not self._workshop_nav_open(self.device.image):
            self.interval_clear(assets.PRISON_WORKSHOP)
            opened = False
            for _ in self.loop(skip_first=False, timeout=5):
                if self._workshop_nav_open(self.device.image):
                    opened = True
                    break
                if self.appear_then_click(assets.PRISON_WORKSHOP, offset=OFFSET, interval=1.5):
                    continue
            if not opened:
                return False
        if not self._workshop_nav_slot_unlocked(self.device.image, index):
            self._workshop_missing = True
            self._close_workshop_nav()
            logger.info('车间导航显示 %d号生产车间暂未开启', index + 1)
            return False
        x0, _, x1, _ = workshop_nav_card_box(index)
        if self.appear(assets.PRISON_WORKSHOP, offset=OFFSET):
            self.device.click(prison_button(f'PRISON_WORKSHOP_NAV_{index + 1}', (x0 + 20, 315, x1 - 20, 420)))
        else:
            return False
        wait_close = Timer(2.0)
        for _ in self.loop(skip_first=False, timeout=6):
            image = self.device.image
            if not self._workshop_nav_open(image) and self._page_visible(page_resonance_prison_workshop):
                cur = self.current_workshop_index()
                if cur is None or cur == index:
                    self._workshop_missing = False
                    return True
            if wait_close.reached() and self._workshop_nav_open(image):
                self._close_workshop_nav()
                if (self._page_visible(page_resonance_prison_workshop)
                        and self.current_workshop_index() == index):
                    self._workshop_missing = False
                    return True
                return False
        return False

    def open_first_workshop(self, index=0):
        if index < 0 or index >= 6:
            self._workshop_missing = True
            return False
        if (self._page_visible(page_resonance_prison_production)
                or self._page_visible(page_resonance_prison_editor)):
            self.ui_ensure(page_resonance_prison_workshop, skip_first_screenshot=False)
        if self._page_visible(page_resonance_prison_workshop):
            if not self._workshop_nav_open(self.device.image) and self.current_workshop_index() == index:
                self._workshop_missing = False
                return True
            return self.switch_workshop_via_nav(index)

        self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
        buttons = assets.TEMPLATE_PRISON_WORKSHOP_LABEL.match_multi(
            self.device.image[92:412, 805:1128], similarity=0.90, threshold=18)
        buttons = sorted(buttons, key=lambda button: -button.area[1])
        self._workshop_missing = not buttons
        if not buttons:
            logger.info('未找到更多已建成的生产车间')
            return False
        if self.appear(assets.PRISON_CENTER, offset=OFFSET):
            self.device.click(buttons[0].move((805, 127)))
        else:
            return False
        entered = False
        for _ in self.loop(skip_first=False, timeout=12):
            if self._page_visible(page_resonance_prison_workshop):
                entered = True
                break
        if not entered:
            return False
        cur = self.current_workshop_index()
        if cur == index or (index == 0 and cur is None):
            self._workshop_missing = False
            return True
        return self.switch_workshop_via_nav(index)

    def workshop_collection_button(self):
        image = self.device.image
        boxes = [(x, 671, x + 76, 710) for x in (1000, 1095, 1190)]
        labels = WORKSHOP_ACTIONS.ocr([image[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes], direct_ocr=True)
        for label, (x, _, _, _) in zip(labels, boxes):
            text = label.replace(' ', '')
            if any(ch in text for ch in ('领', '取')):
                return prison_button('PRISON_COLLECT_PRODUCTS', (x + 12, 610, x + 64, 661))
        return None

    def workshop_production_button(self):
        image = self.device.image
        boxes = [(x, 671, x + 76, 710) for x in (1000, 1095, 1190)]
        labels = WORKSHOP_ACTIONS.ocr([image[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes], direct_ocr=True)
        for label, (x, _, _, _) in zip(labels, boxes):
            if '生产' in label.replace(' ', ''):
                return prison_button('PRISON_WORKSHOP_PRODUCE', (x + 12, 610, x + 64, 661))
        return None

    def collect_workshop_products(self, index=0):
        if not self.open_first_workshop(index):
            return False
        button = self.workshop_collection_button()
        if button and self.ui_page_appear(page_resonance_prison_workshop, offset=OFFSET):
            self.device.click(button)
            claimed = False
            settled = 0
            for _ in self.loop(skip_first=False, timeout=8):
                if self.appear_then_click(assets.PRISON_OVERFLOW, offset=OFFSET, interval=2):
                    claimed = True
                    settled = 0
                    continue
                if self.appear_then_click(assets.TAP_BLANK_EXIT, offset=(40, 100), similarity=0.80, interval=2):
                    claimed = True
                    settled = 0
                    continue
                if self.handle_reward_popup():
                    claimed = True
                    settled = 0
                    continue
                if self.ui_page_appear(page_resonance_prison_workshop, offset=OFFSET):
                    settled += 1
                    if self.workshop_collection_button() is None and (claimed or settled >= 4):
                        return True
                else:
                    settled = 0
            logger.info('未确认成品领取完成，本次不重复提交')
        return True

    def _read_picker_card(self, image, row_y, col, role_char, page_idx=0, detailed=False):
        x = 28 + 207 * col
        if row_y + 207 > image.shape[0] or x + 186 > image.shape[1]:
            return None
        card = image[row_y:row_y + 207, x:x + 186]
        if card[175:186, 7:160].mean() < 140:
            return None
        banner = card[136:164, 10:176]
        yellow = ((banner[:, :, 0] > 180) & (banner[:, :, 1] > 140) & (banner[:, :, 2] < 60)).mean()
        if yellow > 0.15:
            return None
        stat = CARD_STATUS.ocr([cv2.resize(card[102:132, 70:162], None, fx=2, fy=2)], direct_ocr=True)[0]
        if any(word in stat for word in ('生产中', '生病', '已选中', '工位')):
            return None
        days = prison_number(CARD_DAYS.ocr([cv2.resize(card[4:30, 128:168], None, fx=2, fy=2)], direct_ocr=True)[0])
        if days is None or days <= 1:
            return None
        role_text = CARD_ROLE.ocr([card[116:146, 30:90]], direct_ocr=True)[0]
        trait = parse_trait(CARD_TRAIT.ocr([card[116:144, 102:176]], direct_ocr=True)[0])
        if not trait:
            for y0, y1, x0, x1 in ((116, 142, 102, 148), (118, 144, 114, 178)):
                trait = parse_trait(CARD_TRAIT_HI.ocr([cv2.resize(card[y0:y1, x0:x1], None, fx=2, fy=2)], direct_ocr=True)[0])
                if trait:
                    break
        area = (x + 22, row_y + 22, x + 153, row_y + 104)
        if not detailed:
            return {
                'trait': trait,
                'role': role_text,
                'role_match': role_char in role_text,
                'days': days,
                'id': '',
                'job': '',
                'rate': 0,
                'area': area,
                'payload': area,
                'key': f'p{page_idx}_{row_y}_{col}',
            }
        job_text = CARD_JOB.ocr([cv2.resize(card[144:170, 30:166], None, fx=2, fy=2)], direct_ocr=True)[0]
        job = parse_leader_job(job_text)
        if not job:
            job = parse_leader_job(
                CARD_JOB_HI.ocr([cv2.resize(card[144:170, 30:166], None, fx=2, fy=2)], direct_ocr=True)[0]
            )
        cid = CARD_ID.ocr([cv2.resize(card[174:198, 120:185], None, fx=2, fy=2)], direct_ocr=True)[0].strip()
        rate_text = CARD_RATE.ocr([cv2.resize(card[4:30, 28:72], None, fx=2, fy=2)], direct_ocr=True)[0]
        rate = prison_number(re.sub(r'\D', '', rate_text)) or 0
        key = cid or f'p{page_idx}_{row_y}_{col}'
        return {
            'id': cid,
            'key': key,
            'trait': trait,
            'role': role_text,
            'role_match': role_char in role_text,
            'days': days,
            'job': job,
            'rate': rate,
            'area': area,
            'payload': key,
        }

    def _scan_picker_candidates(self, raw=False, max_pages=6, detailed=True):
        """Scan visible and scrolled pages of the prisoner picker, returning unique candidates."""
        role_char = '织' if raw else '剪'
        pool = []
        seen = set()
        pages_scrolled = 0
        prev_image = None
        for page_idx in range(max_pages):
            image = self.device.image
            if prev_image is not None and _picker_same_view(image, prev_image):
                break
            prev_image = image.copy()
            page_added = 0
            for row_y in find_picker_rows(image):
                for col in range(6):
                    entry = self._read_picker_card(image, row_y, col, role_char, page_idx=page_idx, detailed=detailed)
                    if entry is None or entry['key'] in seen:
                        continue
                    seen.add(entry['key'])
                    pool.append(entry)
                    page_added += 1
            if page_idx > 0 and page_added == 0:
                break
            if hasattr(self.device, 'swipe') and self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET) and page_idx + 1 < max_pages:
                self.device.swipe((640, 480), (640, 230), duration=0.55, name='PRISON_PICKER_SCROLL')
                self.wait_until_still((28, 85, 1250, 580), timeout=1.8, skip_first_screenshot=False)
                pages_scrolled += 1
            else:
                break
        return pool, pages_scrolled

    def _rewind_picker_top(self, steps=4):
        if not hasattr(self.device, 'swipe'):
            return
        for _ in range(max(1, steps)):
            if self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
                gray = self.device.image.mean(axis=2)
                if gray[72:81, 35:210].mean() < 110 and gray[83:87, 35:210].mean() > 140:
                    break
                self.device.swipe((640, 220), (640, 560), duration=0.45, name='PRISON_PICKER_REWIND')
                self.wait_until_still((28, 85, 1250, 580), timeout=1.5, skip_first_screenshot=False)
            else:
                break

    def fill_team_picker(self, limit, raw=False):
        image = self.device.image
        current = prison_fraction(PICKED_TEAM.ocr(image))
        if current is None:
            return False
        count = min(limit, current[1]) - current[0]
        if count <= 0:
            return False
        role_char = '织' if raw else '剪'
        selected = current[0]
        seen = set()
        member_idx = 0
        for page_idx in range(6):
            if count <= 0:
                break
            image = self.device.image
            candidates = []
            for row_y in find_picker_rows(image):
                for col in range(6):
                    entry = self._read_picker_card(image, row_y, col, role_char, page_idx=page_idx, detailed=False)
                    if entry is None:
                        continue
                    key = (entry['trait'], entry['role_match'], entry['days'], row_y, col, page_idx)
                    if key in seen:
                        continue
                    seen.add(key)
                    candidates.append((entry['trait'], entry['role_match'], entry['days'], entry['area']))
            for area in order_prisoner_candidates(candidates, raw=raw):
                if count <= 0:
                    break
                if self.appear(assets.PRISON_TEAM_SELECT, offset=OFFSET):
                    self.device.click(prison_button(f'PRISON_TEAM_MEMBER_{member_idx}', area))
                    member_idx += 1
                    checked = None
                    for _ in self.loop(skip_first=False, timeout=1.5):
                        checked = prison_fraction(PICKED_TEAM.ocr(self.device.image))
                        if checked and checked[0] > selected:
                            count -= checked[0] - selected
                            selected = checked[0]
                            break
                        if checked and checked[0] < selected:
                            break
                    if checked is None or checked[0] < selected:
                        break
            if count <= 0 or not hasattr(self.device, 'swipe'):
                break
            prev_image = self.device.image.copy()
            if self.appear(assets.PRISON_TEAM_SELECT, offset=OFFSET):
                self.device.swipe((640, 480), (640, 230), duration=0.55, name='PRISON_PICKER_SCROLL')
                self.wait_until_still((28, 85, 1250, 580), timeout=1.8, skip_first_screenshot=False)
                if _picker_same_view(self.device.image, prev_image):
                    break
        if selected > current[0]:
            return self.appear_then_click(assets.PRISON_TEAM_CONFIRM, offset=OFFSET, interval=2)
        return False

    def _editor_workers(self):
        match = re.search(r'(\d+)$', WORKERS.ocr(self.device.image).strip())
        return int(match.group(1)) if match else None

    def workshop_edit_button(self):
        image = self.device.image
        boxes = [(x, 671, x + 76, 710) for x in (905, 1000, 1095, 1190)]
        labels = WORKSHOP_ACTIONS.ocr([image[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes], direct_ocr=True)
        for label, (x, _, _, _) in zip(labels, boxes):
            cleaned = label.replace(' ', '')
            if cleaned == '车' or any(key in cleaned for key in ('车间', '间', '编', '辑')):
                return prison_button('PRISON_WORKSHOP_EDIT', (x + 12, 610, x + 64, 661))
        if self.appear(assets.PRISON_WORKSHOP_EDIT, offset=OFFSET):
            return assets.PRISON_WORKSHOP_EDIT
        return None

    def _open_workshop_editor(self):
        button = self.workshop_edit_button()
        if button is not None and (
                self.appear(assets.PRISON_WORKSHOP, offset=OFFSET)
                or self.appear(assets.PRISON_WORKSHOP_ACTIVE, offset=OFFSET)
        ):
            self.device.click(button)
            return self.wait_until_appear(assets.PRISON_EDITOR, offset=OFFSET, timeout=6, skip_first_screenshot=False)
        return False

    def _read_editor_detail(self):
        image = self.device.image
        job = parse_leader_job(_ocr_first(EDITOR_DETAIL_FIELD.ocr([image[625:658, 210:415]], direct_ocr=True)))
        rate_raw = _ocr_first(
            EDITOR_LEADER_BTN.ocr([cv2.resize(image[666:698, 345:410], None, fx=2, fy=2)], direct_ocr=True)
        )
        rate = prison_number(re.sub(r'\D', '', rate_raw)) or 0
        role = _ocr_first(EDITOR_DETAIL_FIELD.ocr([image[625:658, 440:600]], direct_ocr=True)).strip()
        trait = parse_trait(_ocr_first(EDITOR_DETAIL_FIELD.ocr([image[666:698, 440:600]], direct_ocr=True)))
        days_raw = _ocr_first(
            EDITOR_LEADER_BTN.ocr([cv2.resize(image[558:594, 595:738], None, fx=2, fy=2)], direct_ocr=True)
        )
        days = prison_number(re.sub(r'\D', '', days_raw)) or 0
        btn_region = image[620:700, 612:742]
        yellow = ((btn_region[:, :, 0] > 190) & (btn_region[:, :, 1] > 140) & (btn_region[:, :, 2] < 60)).mean()
        btn_text = _ocr_first(
            EDITOR_LEADER_BTN.ocr([cv2.resize(image[666:695, 620:736], None, fx=2, fy=2)], direct_ocr=True)
        )
        is_leader = yellow > 0.30 and ('取消' in btn_text or '取' in btn_text)
        return {
            'job': job,
            'rate': rate,
            'role': role,
            'trait': trait,
            'days': days,
            'is_leader': is_leader,
        }

    def read_workshop_grid(self):
        """Read all 18 workshop editor slots, returning (grid_dict, top_leader_job)."""
        grid = {}
        image = self.device.image
        for row in range(3):
            for col in range(6):
                x, y = 41 + 200 * col, 98 + 120 * row
                card = image[y:y + 116, x:x + 193]
                if float(card[20:80, 22:76].std()) < 38.0:
                    continue
                badge = card[88:115, 102:191]
                idle_score, _ = assets.TEMPLATE_PRISON_IDLE.match_result(badge)
                yellow = ((badge[:, :, 0] > 200) & (badge[:, :, 1] > 140) & (badge[:, :, 2] < 60)).mean()
                busy = idle_score < 0.82 and yellow < 0.25
                if busy:
                    trait_raw = _ocr_first(
                        EDITOR_CARD_TRAIT.ocr([cv2.resize(card[88:113, 0:60], None, fx=3, fy=3)], direct_ocr=True)
                    )
                    corner = card[:30, :30]
                    leader_flag = ((corner[:, :, 0] > 210) & (corner[:, :, 1] > 140) & (corner[:, :, 2] < 50)).mean()
                    grid[(row, col)] = {
                        'job': '',
                        'rate': 0,
                        'role': '',
                        'trait': parse_trait(trait_raw),
                        'days': 0,
                        'is_leader': leader_flag > 0.15,
                        'busy': True,
                    }
                elif self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                    self.device.click(prison_button(f'PRISON_EDITOR_CELL_{row}_{col}', (x + 24, y + 18, x + 110, y + 92)))
                    self.wait_until_still((205, 620, 745, 702), timeout=1.0, skip_first_screenshot=False)
                    detail = self._read_editor_detail()
                    detail['busy'] = False
                    grid[(row, col)] = detail
        top_text = EDITOR_LEADER_TOP.ocr(self.device.image).replace(' ', '')
        top_leader = '' if '未设置' in top_text else parse_leader_job(top_text)
        return grid, top_leader

    def _open_seat_picker(self, row, col, occupied=False):
        x, y = 41 + 200 * col, 98 + 120 * row
        if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
            self.device.click(prison_button(f'PRISON_EDITOR_CELL_{row}_{col}', (x + 24, y + 18, x + 110, y + 92)))
            self.wait_until_still((25, 560, 745, 705), timeout=1.0, skip_first_screenshot=False)
            target_btn = (prison_button('PRISON_SEAT_SWAP', (114, 650, 148, 686))
                          if occupied else prison_button('PRISON_SEAT_ADD', (40, 580, 140, 685)))
            if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                self.device.click(target_btn)
                return self.wait_until_appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET, timeout=5,
                                              skip_first_screenshot=False)
        return False

    def _confirm_single_seat(self, area, name):
        if self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
            self.device.click(prison_button(name, area))
            self.wait_until_still((168, 654, 230, 686), timeout=0.8, skip_first_screenshot=False)
        for _ in self.loop(skip_first=False, timeout=5):
            if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                return True
            if self.appear_then_click(assets.PRISON_TEAM_CONFIRM, offset=OFFSET, interval=1.5):
                continue
        return False

    def _pick_single_seat_candidate(self, target_cand):
        """Find `target_cand` in single-seat picker across pages and confirm placement."""
        role_char = '剪'
        seen = set()
        page_fallback = None
        pages_scrolled = 0
        for page_idx in range(6):
            image = self.device.image
            page_fallback = None
            page_added = 0
            for row_y in find_picker_rows(image):
                for col in range(6):
                    entry = self._read_picker_card(image, row_y, col, role_char, page_idx=page_idx, detailed=True)
                    if entry is None or entry['key'] in seen:
                        continue
                    seen.add(entry['key'])
                    page_added += 1
                    if entry['trait'] == '懒惰':
                        continue
                    if _card_matches_candidate(entry, target_cand):
                        if self._confirm_single_seat(entry['area'], f'PRISON_PICK_CARD_{row_y}_{col}'):
                            return True
                    if page_fallback is None and entry['trait'] == target_cand.get('trait', ''):
                        page_fallback = entry['area']
            if page_idx > 0 and page_added == 0:
                break
            if not hasattr(self.device, 'swipe'):
                break
            prev_image = image.copy()
            if self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
                self.device.swipe((640, 480), (640, 230), duration=0.55, name='PRISON_PICKER_SCROLL')
                self.wait_until_still((28, 85, 1250, 580), timeout=1.8, skip_first_screenshot=False)
                pages_scrolled += 1
                if _picker_same_view(self.device.image, prev_image):
                    break
        if page_fallback and self._confirm_single_seat(page_fallback, 'PRISON_PICK_FALLBACK'):
            return True
        self._rewind_picker_top(steps=pages_scrolled + 1)
        image = self.device.image
        for row_y in find_picker_rows(image):
            for col in range(6):
                entry = self._read_picker_card(image, row_y, col, role_char, page_idx=0, detailed=True)
                if entry and entry['trait'] != '懒惰' and entry['trait'] == target_cand.get('trait', ''):
                    if self._confirm_single_seat(entry['area'], f'PRISON_PICK_FALLBACK_{row_y}_{col}'):
                        return True
        self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1)
        self.wait_until_appear(assets.PRISON_EDITOR, offset=OFFSET, timeout=4, skip_first_screenshot=False)
        return False

    def ensure_workshop_leader(self, grid, top_leader, preference='auto'):
        if preference == 'none' or not grid:
            return False
        pref_job = LEADER_ROLE_MAP.get(preference, '')
        current_leader_cell = next((pos for pos, cell in grid.items() if cell.get('is_leader')), None)
        chosen = choose_workshop_leader(
            {pos: cell for pos, cell in grid.items() if not cell.get('busy')},
            preference=preference,
        )
        if chosen is None:
            return False
        need_set = (not top_leader) or (current_leader_cell is None)
        if not need_set and pref_job and top_leader != pref_job and grid[chosen].get('job') == pref_job:
            need_set = True
        if not need_set:
            return False
        r, c = chosen
        x, y = 41 + 200 * c, 98 + 120 * r
        if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
            self.device.click(prison_button(f'PRISON_LEADER_CELL_{r}_{c}', (x + 24, y + 18, x + 110, y + 92)))
            self.wait_until_still((610, 620, 745, 700), timeout=1.0, skip_first_screenshot=False)
            btn_text = _ocr_first(
                EDITOR_LEADER_BTN.ocr([cv2.resize(self.device.image[666:695, 620:736], None, fx=2, fy=2)], direct_ocr=True)
            )
            if '取' in btn_text:
                return False
            if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                self.device.click(prison_button('PRISON_SET_LEADER', (620, 630, 732, 695)))
                for _ in self.loop(skip_first=False, timeout=3):
                    if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
                        updated_top = EDITOR_LEADER_TOP.ocr(self.device.image).replace(' ', '')
                        updated_btn = _ocr_first(EDITOR_LEADER_BTN.ocr(
                            [cv2.resize(self.device.image[666:695, 620:736], None, fx=2, fy=2)], direct_ocr=True
                        ))
                        if '未设置' not in updated_top or '取消' in updated_btn or '取' in updated_btn:
                            logger.info('车间组长已设为 (%d, %d) %s', r, c, grid[chosen].get('job', ''))
                            return True
        return False

    def staff_and_arrange_workshop(self, target=18):
        if not self._open_workshop_editor():
            return
        changed = False
        rearrange = (bool(getattr(self.config, 'ResonancePrison_RearrangeWorkshop', True))
                     if hasattr(self, 'config') else True)
        leader_pref = (getattr(self.config, 'ResonancePrison_LeaderRole', 'auto')
                       if hasattr(self, 'config') else 'auto')
        grid, top_leader = self.read_workshop_grid()
        violations = grid_violations(grid)
        removable = set(violations['removable']) if rearrange else set()
        kept_cells = {pos: cell for pos, cell in grid.items() if pos not in removable}

        slots_to_fill = [
            (r, c, (r, c) in grid)
            for r in range(3) for c in range(6)
            if (r, c) not in kept_cells
        ]
        if slots_to_fill and (len(kept_cells) < target or removable):
            first_r, first_c, first_occ = slots_to_fill[0]
            if self._open_seat_picker(first_r, first_c, occupied=first_occ):
                pool, scrolled = self._scan_picker_candidates(raw=False, max_pages=6, detailed=True)
                self._rewind_picker_top(steps=scrolled + 1)
                assignments = plan_workshop_grid(pool, existing_cells=kept_cells, target=target, leader_pref=leader_pref)
                placed_first = False
                for idx, (ar, ac, cand) in enumerate(assignments):
                    if (ar, ac) == (first_r, first_c):
                        if self._pick_single_seat_candidate(cand):
                            placed_first = True
                            changed = True
                            grid[(ar, ac)] = dict(cand, busy=False, is_leader=False)
                            if hasattr(self.device, 'click_record_clear'):
                                self.device.click_record_clear()
                        assignments.pop(idx)
                        break
                if not placed_first and self.appear(assets.PRISON_TEAM_CONFIRM, offset=OFFSET):
                    self.appear_then_click(assets.OP_BACK, offset=(20, 20), interval=1)
                    self.wait_until_appear(assets.PRISON_EDITOR, offset=OFFSET, timeout=4, skip_first_screenshot=False)
                for ar, ac, cand in assignments:
                    occ = (ar, ac) in grid
                    if self._open_seat_picker(ar, ac, occupied=occ) and self._pick_single_seat_candidate(cand):
                        changed = True
                        grid[(ar, ac)] = dict(cand, busy=False, is_leader=False)
                        if hasattr(self.device, 'click_record_clear'):
                            self.device.click_record_clear()

        if self.ensure_workshop_leader(grid, top_leader, preference=leader_pref):
            changed = True

        self.interval_clear(assets.PRISON_TEAM_APPLY)
        if changed and self.appear_then_click(assets.PRISON_TEAM_APPLY, offset=OFFSET, interval=2):
            self.wait_until_still((435, 326, 841, 391), timeout=3, skip_first_screenshot=False)
            logger.info('车间编组调整已应用（在岗 %d 人）', len(grid))

        if self.appear(assets.PRISON_EDITOR, offset=OFFSET):
            self.appear_then_click(assets.OP_BACK, offset=OFFSET, interval=1)
            for _ in self.loop(skip_first=False, timeout=4):
                if self.ui_page_appear(page_resonance_prison_workshop, offset=OFFSET):
                    break
                if self._unsaved_editor_modal(self.device.image):
                    self.device.click(prison_button('PRISON_EDITOR_DISCARD', (200, 468, 430, 502)))
        self.ui_ensure(page_resonance_prison_workshop, skip_first_screenshot=False)

    def staff_empty_workshop(self, target=18):
        self.staff_and_arrange_workshop(target=target)

    def _selected_workers(self, image):
        text = SELECTED.ocr([cv2.resize(image[484:516, 1002:1062], None, fx=2, fy=2)], direct_ocr=True)[0]
        return prison_fraction(text)

    def choose_idle_workers(self, limit=None):
        selected = []
        idle_buttons = []
        image = self.device.image
        for row in range(3):
            for col in range(6):
                x, y = 41 + 200 * col, 98 + 120 * row
                card = image[y:y + 116, x:x + 193]
                empty, _ = assets.TEMPLATE_PRISON_MACHINE_EMPTY.match_result(card[40:93, :109])
                if empty >= 0.87:
                    continue
                badge = card[88:115, 102:191]
                button = prison_button(f'PRISON_IDLE_WORKER_{row}_{col}', (x + 30, y + 31, x + 79, y + 76))
                yellow = ((badge[:, :, 0] > 200) & (badge[:, :, 1] > 140) & (badge[:, :, 2] < 60)).mean()
                if yellow >= 0.30:
                    selected.append(button)
                elif assets.TEMPLATE_PRISON_IDLE.match_result(badge)[0] >= 0.91:
                    idle_buttons.append(button)
        before = self._selected_workers(image)
        if before is None or before[0] != len(selected):
            return []
        total_available = len(selected) + len(idle_buttons)
        target = total_available if limit is None else min(limit, total_available)
        while len(selected) > target:
            if self.appear(assets.PRISON_PRODUCTION, offset=OFFSET):
                self.device.click(selected[-1])
                target_count = len(selected) - 1
                popped = False
                for _ in self.loop(skip_first=False, timeout=2):
                    checked = self._selected_workers(self.device.image)
                    if checked and checked[0] == target_count:
                        selected.pop()
                        popped = True
                        break
                if not popped:
                    return []
            else:
                return []
        for button in idle_buttons:
            if len(selected) >= target:
                break
            if self.appear(assets.PRISON_PRODUCTION, offset=OFFSET):
                self.device.click(button)
                target_count = len(selected) + 1
                for _ in self.loop(skip_first=False, timeout=2):
                    checked = self._selected_workers(self.device.image)
                    if checked and checked[0] == target_count:
                        selected.append(button)
                        break
        after = self._selected_workers(self.device.image)
        return selected if after and after[0] == len(selected) else []

    def choose_idle_worker(self):
        return bool(self.choose_idle_workers(limit=1))

    def select_recipe(self, preferred):
        self.interval_clear(assets.PRISON_EXPAND)
        self.interval_clear(assets.PRISON_FOLD)
        opened = False
        for _ in self.loop(skip_first=False, timeout=6):
            if self.appear(assets.PRISON_FOLD, offset=OFFSET):
                opened = True
                break
            if self.appear_then_click(assets.PRISON_EXPAND, offset=OFFSET, interval=2):
                continue
        if not opened:
            return None
        recipes = {}
        for _ in range(3):
            image = self.device.image
            candidates = []
            for row in range(3):
                for col in range(7):
                    x, y = 24 + 179 * col, 189 + 173 * row
                    card = image[y:y + 162, x:x + 160]
                    lock, _ = assets.TEMPLATE_PRISON_RECIPE_LOCK.match_result(card[69:112, 20:142])
                    if lock < 0.86 and card[4:17, 6:75].mean() > 140:
                        candidates.append((x, y, card[134:160, :116]))
            if candidates:
                labels = RECIPE_LABELS.ocr([card for _, _, card in candidates], direct_ocr=True)
                for (x, y, _), text in zip(candidates, labels):
                    name = next((key for key in preferred if key in text.replace(' ', '')), None)
                    if name:
                        recipes[name] = prison_button('PRISON_RECIPE', (x + 36, y + 34, x + 114, y + 108))
            button = next((recipes[name] for name in preferred if name in recipes), None)
            if button and self.appear(assets.PRISON_FOLD, offset=OFFSET):
                recipe = next(name for name in preferred if recipes.get(name) is button)
                self.device.click(button)
                self.device.screenshot()
                self.interval_clear(assets.PRISON_FOLD)
                for _ in self.loop(skip_first=False, timeout=6):
                    if self.appear(assets.PRISON_EXPAND, offset=OFFSET):
                        return recipe
                    if self.appear_then_click(assets.PRISON_FOLD, offset=OFFSET, interval=2):
                        continue
                return None
            if self.appear(assets.PRISON_FOLD, offset=OFFSET):
                self.device.swipe((1045, 634), (1045, 222), duration=0.45, name='PRISON_RECIPE_SCROLL')
                self.wait_until_still((25, 190, 1255, 312), timeout=4, skip_first_screenshot=False)
        self.interval_clear(assets.PRISON_FOLD)
        for _ in self.loop(skip_first=False, timeout=4):
            if self.appear(assets.PRISON_EXPAND, offset=OFFSET):
                break
            if self.appear_then_click(assets.PRISON_FOLD, offset=OFFSET, interval=2):
                continue
        return None

    def start_batch(self, preferred, staff=False, index=0, limit=None):
        if not self.open_first_workshop(index):
            return False
        if self.workshop_collection_button():
            if not self.collect_workshop_products(index):
                return False
        if staff:
            self.staff_empty_workshop()
        prod_timer = Timer(1.5)
        for _ in self.loop(skip_first=False, timeout=8):
            if self.ui_page_appear(page_resonance_prison_production, offset=OFFSET):
                break
            if self.ui_page_appear(page_resonance_prison_workshop, offset=OFFSET) and prod_timer.reached():
                prod_btn = self.workshop_production_button()
                if prod_btn is not None:
                    self.device.click(prod_btn)
                    prod_timer.reset()
                    continue
                if self.appear_then_click(assets.PRISON_PRODUCE_ACTIVE, offset=OFFSET, interval=2):
                    prod_timer.reset()
                    continue
                if self.appear_then_click(assets.PRISON_PRODUCTION_ENTRY, offset=OFFSET, interval=2):
                    prod_timer.reset()
                    continue
        self.ui_ensure(page_resonance_prison_production, skip_first_screenshot=False)
        all_idle = self.choose_idle_workers(limit=limit)
        if not all_idle:
            return False
        duration_setting = (getattr(self.config, 'ResonancePrison_BatchDuration', 'auto')
                            if hasattr(self, 'config') else 'short')
        target_tier = choose_batch_duration_tier(duration_setting, graduate=getattr(self, '_graduate_mode', False))
        tier_chain = ('long', 'medium', 'short')[('long', 'medium', 'short').index(target_tier):]
        selected_workers = list(all_idle)
        chosen_recipe = None
        chosen_tier = 'short'
        for attempt in range(3):
            if attempt > 0 and len(selected_workers) < len(all_idle):
                for button in all_idle[len(selected_workers):]:
                    if self.appear(assets.PRISON_PRODUCTION, offset=OFFSET):
                        self.device.click(button)
                        target_count = len(selected_workers) + 1
                        for _ in self.loop(skip_first=False, timeout=2):
                            checked = self._selected_workers(self.device.image)
                            if checked and checked[0] == target_count:
                                selected_workers.append(button)
                                break
            selected = self.select_recipe(preferred)
            if not selected:
                return False
            chosen_recipe = selected
            matched = False
            for tier in tier_chain:
                if self._select_duration_tier(tier) and self.verify_batch():
                    chosen_tier = tier
                    matched = True
                    break
            if not matched:
                self._select_duration_tier('short')
                while len(selected_workers) > 1 and not self.verify_batch():
                    materials = self.batch_materials()
                    if any(pair is not None and pair[1] > 0 and pair[0] * len(selected_workers) < pair[1]
                           for pair in materials):
                        break
                    if self.appear(assets.PRISON_PRODUCTION, offset=OFFSET):
                        self.device.click(selected_workers[-1])
                        target_count = len(selected_workers) - 1
                        popped = False
                        for _ in self.loop(skip_first=False, timeout=2):
                            checked = self._selected_workers(self.device.image)
                            if checked and checked[0] == target_count:
                                selected_workers.pop()
                                popped = True
                                break
                        if not popped:
                            break
                    else:
                        return False
                chosen_tier = 'short'
            count = self._selected_workers(self.device.image)
            if count and count[0] == len(selected_workers) and self.verify_batch():
                break
            for material, amount in material_deficits(selected, self.batch_materials()).items():
                self._material_needs[material] = max(amount, self._material_needs.get(material, 0))
            preferred = tuple(name for name in preferred if name != selected)
        else:
            logger.info('当前原料、电力或成品仓容量不足，暂缓排产')
            return False
        output = prison_number(OUTPUT.ocr(self.device.image)) or 0
        submitted = self.appear_then_click(assets.PRISON_PRODUCTION_CONFIRM, offset=OFFSET, interval=3)
        if not submitted:
            return False
        if self.wait_until_appear(assets.PRISON_WORKSHOP_ACTIVE, offset=OFFSET, timeout=8, skip_first_screenshot=False):
            self._planned_product = getattr(self, '_planned_product', 0) + output
            self._last_started_recipe = chosen_recipe
            self._last_started_tier = chosen_tier
            logger.info('整顿中心已安排 %s 名囚犯生产 %s（%s 档）', len(selected_workers), chosen_recipe, chosen_tier)
            return True
        logger.warning('整顿中心排产结果未确认')
        return False

    def _select_duration_tier(self, tier):
        self._batch_tier = tier
        if tier == 'short' and self.appear(assets.PRISON_TWO_HOURS, offset=OFFSET):
            return True
        if _duration_selected(self.device.image, tier):
            return True
        box = DURATION_BOXES.get(tier)
        if box is None:
            return False
        if self.appear(assets.PRISON_PRODUCTION, offset=OFFSET):
            self.device.click(prison_button(f'PRISON_DURATION_{tier.upper()}', box))
            for _ in self.loop(skip_first=False, timeout=2):
                if _duration_selected(self.device.image, tier):
                    return True
                if tier == 'short' and self.appear(assets.PRISON_TWO_HOURS, offset=OFFSET):
                    return True
        return False

    def verify_batch(self):
        image = self.device.image
        tier = getattr(self, '_batch_tier', 'short')
        duration_verified = (
            self.appear(assets.PRISON_TWO_HOURS, offset=OFFSET) if tier == 'short'
            else _duration_selected(image, tier)
        )
        if not duration_verified:
            return False
        power = prison_fraction(POWER.ocr(image))
        warehouse = prison_fraction(PRODUCT_WAREHOUSE.ocr(image))
        output = prison_number(OUTPUT.ocr(image))
        batch_power = prison_number(BATCH_POWER.ocr(image))
        planned = getattr(self, '_planned_product', 0)
        if not power or not warehouse or not output or output > warehouse[1] - warehouse[0] - planned:
            return False
        if batch_power is not None and power[0] + batch_power > power[1]:
            return False
        return affordable_materials(self.batch_materials())

    def batch_materials(self):
        image = self.device.image
        materials = []
        for x in (779, 874, 967, 1059):
            item = image[554:641, x:min(x + 90, 1110)]
            empty, _ = assets.TEMPLATE_PRISON_NO_MATERIAL.match_result(item)
            if empty < 0.87:
                crop = item[66:83, 8:82].copy()
                r = crop[:, :, 0].astype(np.int16)
                g = crop[:, :, 1].astype(np.int16)
                b = crop[:, :, 2].astype(np.int16)
                red = (r - g > 60) & (r - b > 60)
                crop[red, 1] = crop[red, 0]
                crop[red, 2] = crop[red, 0]
                materials.append(crop)
        counts = MATERIAL.ocr(materials, direct_ocr=True) if materials else []
        return [parse_fraction_text(count) for count in counts]

    def open_transfer_center(self):
        self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
        if self.appear(assets.PRISON_CENTER, offset=OFFSET):
            self.device.swipe((1050, 480), (250, 220), duration=0.8, name='PRISON_PAN_TRANSFER')
            self.wait_until_still((520, 540, 750, 580), timeout=1.5, skip_first_screenshot=False)
        if self.appear(assets.PRISON_CENTER, offset=OFFSET):
            self.device.click(prison_button('PRISON_TRANSFER_ROOM', (735, 592, 768, 620)))
            self.wait_until_still((700, 290, 885, 415), timeout=1.2, skip_first_screenshot=False)
            if self.appear(assets.PRISON_ORDER_ENTRY, offset=OFFSET) or self.appear(assets.PRISON_CENTER, offset=OFFSET):
                self.device.click(prison_button('PRISON_TRANSFER_OPEN', (730, 304, 860, 336)))
                return self.wait_until_appear(assets.PRISON_TRANSFER, offset=OFFSET, timeout=6,
                                              skip_first_screenshot=False)
        return False

    def read_transfer_routes(self):
        """Parse unlocked city capacities and check if at least one fleet is ready."""
        image = self.device.image
        routes = {}
        ys = [round(248 + 38.5 * i) for i in range(6)]
        city_crops = [cv2.resize(image[y:y + 30, 905:1055], None, fx=2, fy=2) for y in ys]
        cap_crops = [
            cv2.resize(np.pad(image[y:y + 30, 1192:1280], ((0, 0), (0, 14), (0, 0)), mode='edge'), None, fx=2, fy=2)
            for y in ys
        ]
        cities = TRANSFER_ROUTE_CITY.ocr(city_crops, direct_ocr=True)
        caps = TRANSFER_ROUTE_CAP.ocr(cap_crops, direct_ocr=True)
        for raw_city, raw_cap in zip(cities, caps):
            city = parse_transfer_city(raw_city)
            cap = prison_fraction(raw_cap)
            if city and cap and cap[1] > 0:
                routes[city] = cap
        fleet_boxes = ((180, 122, 350, 168), (180, 266, 350, 312))
        fleet_bands = [image[y0:y1, x0:x1] for x0, y0, x1, y1 in fleet_boxes]
        ready_labels = TRANSFER_FIELD.ocr([cv2.resize(band, None, fx=2, fy=2) for band in fleet_bands], direct_ocr=True)
        idle_fleet = any(
            ('待发' in label or '整装' in label)
            or (band.mean() > 145 and abs(float(band[:, :, 0].mean()) - float(band[:, :, 2].mean())) < 18)
            for label, band in zip(ready_labels, fleet_bands)
        )
        return routes, idle_fleet

    def transport_prisoners_from_city(self, city, residents, routes, idle_fleet):
        if not (city and city != PRISON_CITY and residents and residents[0] < residents[1]
                and idle_fleet and city in routes):
            return False
        if self.appear(assets.PRISON_TRANSFER, offset=OFFSET):
            self.device.click(prison_button('PRISON_TRANSFER_PRISONERS', (1080, 630, 1220, 665)))
            self.wait_until_still((320, 300, 960, 420), timeout=1.2, skip_first_screenshot=False)
            toast = TRANSFER_FIELD.ocr([self.device.image[325:385, 320:960]], direct_ocr=True)[0].replace(' ', '')
            if any(msg in toast for msg in ('无法', '不在', '暂无')):
                logger.info('转运中心当前城市暂无可运回囚犯：%s', toast)
                return False
            header = TRANSFER_FIELD.ocr([self.device.image[82:118, 460:820]], direct_ocr=True)[0].replace(' ', '')
            if '囚犯' not in header:
                return False
            if self.appear(assets.PRISON_TRANSFER, offset=OFFSET):
                self.device.click(prison_button('PRISON_TRANSFER_MODAL_CLOSE', (640, 35, 665, 52)))
        return False

    def transport_graduate_goods(self, setting, routes, idle_fleet):
        dest = choose_transfer_city(setting, routes)
        if not dest or not idle_fleet:
            return False
        if self.appear(assets.PRISON_TRANSFER, offset=OFFSET):
            self.device.click(prison_button('PRISON_TRANSFER_GOODS', (850, 630, 1005, 665)))
            if not self.wait_until_appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET, timeout=5,
                                          skip_first_screenshot=False):
                return False
        else:
            return False
        selected_city = False
        for _ in range(2):
            image = self.device.image
            for i in range(5):
                y = 148 + 75 * i
                label = TRANSFER_FIELD.ocr([cv2.resize(image[y:y + 34, 240:440], None, fx=2, fy=2)], direct_ocr=True)[0]
                if parse_transfer_city(label) == dest:
                    if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                        self.device.click(prison_button(f'PRISON_TRANSFER_CITY_{dest}', (240, y, 470, y + 60)))
                        selected_city = True
                        break
            if selected_city:
                break
            if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                self.device.swipe((320, 460), (320, 220), duration=0.45, name='PRISON_TRANSFER_CITY_SCROLL')
                self.wait_until_still((220, 140, 490, 520), timeout=1.5, skip_first_screenshot=False)
            else:
                break
        if not selected_city:
            self._clear_prison_overlay()
            return False
        if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
            self.device.click(prison_button('PRISON_TRANSFER_FIN_TAB', (960, 152, 1105, 188)))
            self.wait_until_still((520, 195, 1110, 510), timeout=1.2, skip_first_screenshot=False)
        if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
            self.device.click(prison_button('PRISON_TRANSFER_MAX_RADIO', (678, 160, 704, 185)))
            image = self.device.image
            picked = False
            for row in range(3):
                for col in range(6):
                    x, y = 532 + 95 * col, 200 + 82 * row
                    if y + 72 > 515 or float(image[y:y + 72, x:x + 84].std()) < 22.0:
                        continue
                    if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                        self.device.click(
                            prison_button(f'PRISON_TRANSFER_ITEM_{row}_{col}', (x + 12, y + 10, x + 72, y + 62))
                        )
                        picked = True
                        self.device.screenshot()
            if picked:
                for _ in self.loop(skip_first=False, timeout=5):
                    if self.appear(assets.PRISON_TRANSFER_GOODS_MODAL, offset=OFFSET):
                        self.appear_then_click(assets.PRISON_TRANSFER_CONFIRM, offset=OFFSET, interval=1)
                        continue
                    if self.appear(assets.PRISON_TRANSFER, offset=OFFSET):
                        logger.info('转运中心已派发毕业成品前往 %s', dest)
                        return True
        self._clear_prison_overlay()
        return False

    def run(self):
        from module.resonance.caravan import load_trade_state
        from module.resonance.local_shop import local_shop_state_path
        from module.resonance.passenger_state import passenger_state
        from module.resonance.smart_state import _read_json_dict
        name = getattr(self.config, 'config_name', '') or 'default'
        passenger = passenger_state(name)
        if any(passenger.get(key) for key in ('formation', 'target', 'action')):
            logger.info('存在尚待恢复的客运行程，整顿中心稍后再运行')
            self.config.task_delay(minute=15)
            return
        has_committed_freight = bool(load_trade_state() or _read_json_dict(local_shop_state_path(name)).get('cargo'))
        self._reserved = {}
        self._material_needs = {}
        self._planned_raw = 0
        self._planned_product = 0
        self._batch_tier = 'short'
        self._graduate_mode = False
        self._last_started_recipe = None
        self._last_started_tier = 'short'
        self._allow_move = (not has_committed_freight) and bool(
            getattr(self.config, 'ResonancePrison_TransferStorage', True)
        )
        self._workshop_missing = False
        self._clear_prison_overlay()
        city = self.get_current_city()
        started = False
        started_tiers = []
        supplied = False
        if not self.goto_prison():
            logger.info('未找到已解锁的整顿中心入口')
        else:
            level = prison_number(LEVEL.ocr(self.device.image))
            residents = prison_fraction(RESIDENTS.ocr(self.device.image))
            admitted = False
            logger.info('整顿中心等级 %s，入住 %s', level, residents)
            graduate = level == 60 and getattr(self.config, 'ResonancePrison_Graduate', False)
            self._graduate_mode = graduate
            if level is not None and level >= 20 and getattr(self.config, 'ResonancePrison_WeeklyOrder', True):
                self._reserved = self.handle_weekly_orders(graduate, spend=not has_committed_freight)
            self.collect_ready_raw()
            self.procure_materials(self._reserved, spend=False)
            for index in range(6):
                if not self.collect_workshop_products(index):
                    break
            daily_order = bool(getattr(self.config, 'ResonancePrison_DailyOrder', True))
            delete_bad = bool(getattr(self.config, 'ResonancePrison_DeleteBadDailyOrder', True))
            wanted = [] if graduate or has_committed_freight or not daily_order else self.deliver_daily_orders(
                self._reserved, delete_bad=delete_bad,
            )
            if city == PRISON_CITY and residents and getattr(self.config, 'ResonancePrison_Admit', False):
                need = admission_need(residents, level, 0)
                if need == 0 and residents[0] > 0:
                    need = admission_need(residents, level, self.count_expiring_residents())
                admitted = self.admit_local_prisoners(residents, need)
                if admitted:
                    self.ui_ensure(page_resonance_prison, skip_first_screenshot=False)
                    for _ in self.loop(skip_first=False, timeout=3):
                        residents = prison_fraction(RESIDENTS.ocr(self.device.image))
                        if residents is not None:
                            break
            elif residents and residents[0] == 0:
                logger.info('整顿中心暂无工人，可在云岫桥基地办理入住')
            if not has_committed_freight and level is not None and residents and residents[0] > 0:
                wanted = list(self._reserved) + wanted
                preferred = expand_recipe_chain(recipe_priority(level, graduate, wanted))
                auto_staff = bool(getattr(self.config, 'ResonancePrison_AutoStaff', True))
                scheduled_recipes = []
                for index in range(6):
                    order_pref = diversify_recipe_priority(preferred, scheduled_recipes)
                    if self.start_batch(order_pref, staff=auto_staff, index=index):
                        started = True
                        started_tiers.append(getattr(self, '_last_started_tier', 'short'))
                        if getattr(self, '_last_started_recipe', None):
                            scheduled_recipes.append(self._last_started_recipe)
                    if getattr(self, '_workshop_missing', False):
                        break
                if not self._material_needs:
                    if graduate:
                        for raw_name in GRADUATE_RAW_SEED:
                            self._material_needs[raw_name] = 1
                    elif wanted:
                        for raw_name, amount in resolve_raw_needs({item: 1 for item in wanted}).items():
                            self._material_needs[raw_name] = max(amount, self._material_needs.get(raw_name, 0))
                if self._material_needs:
                    for raw_name, amount in resolve_raw_needs(self._material_needs).items():
                        self._material_needs[raw_name] = max(amount, self._material_needs.get(raw_name, 0))
                if getattr(self.config, 'ResonancePrison_Procure', True):
                    supplied = self.procure_materials(self._reserved, spend=True)
                if getattr(self.config, 'ResonancePrison_StartRaw', True) and self.maintain_raw_workshops(staff=auto_staff):
                    supplied = True
                need_prisoner_tx = bool(
                    getattr(self.config, 'ResonancePrison_TransportPrisoners', True)
                    and city != PRISON_CITY and residents and residents[0] < residents[1]
                )
                sell_setting = getattr(self.config, 'ResonancePrison_TransportSell', 'none')
                need_sell_tx = bool(graduate and sell_setting != 'none')
                if (need_prisoner_tx or need_sell_tx) and self.open_transfer_center():
                    routes, idle_fleet = self.read_transfer_routes()
                    if need_prisoner_tx:
                        self.transport_prisoners_from_city(city, residents, routes, idle_fleet)
                    if need_sell_tx:
                        routes, idle_fleet = self.read_transfer_routes()
                        self.transport_graduate_goods(sell_setting, routes, idle_fleet)
            elif has_committed_freight:
                logger.info('有待售跑商货物，整顿中心本次暂缓交单和排产')
        self.ui_goto_main()
        if supplied:
            self.config.task_delay(minute=60)
        elif started:
            shortest = min(DURATION_DELAY_MINUTES.get(t, 125) for t in started_tiers) if started_tiers else 125
            self.config.task_delay(minute=shortest)
        else:
            self.config.task_delay(server_update=True)
