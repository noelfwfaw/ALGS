"""肉鸽事件卡识别、选择、提交确认和诊断记录。"""

import json
import os
import time

import cv2
import numpy as np

from module.base.timer import Timer
from module.chaoszero.rogue import DATA_DIR, cards as rogue_cards, events as rogue_events
from module.exception import RequestHumanTakeover, TaskFailed
from module.log_retention import prune_diagnostics
from module.logger import logger

EVENT_BADGE_SEARCH = (380, 140, 960, 420)
EVENT_BADGE_TEMPLATE = './assets/chaoszero/chaoszero/ROGUE_EVENT_BADGE.png'
EVENT_BADGE_SIMILARITY = 0.85
EVENT_BADGE_TRIES = 5
EVENT_INGREDIENT_BOX_SEARCH = (120, 80, 1220, 520)

OPTION_BAND = (150, 650, 1150, 700)
OPTION_BORDER_TOP = 670  # Event borders start around y=677; battle effects can touch the scan band's top edge.
OPTION_LIGHT = 140
OPTION_WIDTH = (240, 470)
# ❗高度上限 40 → 30：实测真卡框是 316~320 宽 × **21~23 高**（填充率 0.09），
# 而战斗画面里被误判成"卡框"的亮块是 285x40 / 308x32（填充 0.11~0.22）。
# 2026-11-15 实机 9 页里有 2 页是战斗画面（技能特效 + CRI 数字），
# 被这个上限放进来当成事件页，结果 OCR 读到空、还差点点下去。
# ❗下限 15 → **8**：有的选项卡底部装饰线只有 11px 高
# （`unknown_081436` 沉睡的怪物那页实测 `148x11`），15 会把整排过滤掉。
# 上限仍是 30，配合"合并相邻段"和宽度 240~470，误检风险可控。
OPTION_HEIGHT = (8, 30)
OPTION_FILL = 0.30
# Straight event borders occupy most of one row; curved battle effects do not.
OPTION_FLAT_RATIO = 0.65
OPTION_LIFT = 87
# 金色发光边框（掷骰检定事件，如「[巧手] 协助作业」）的底边比普通卡低 12px。
GLOW_BORDER_SHIFT = 12
# 发光底边只是 2~6px 的细线；实心云雾/白按钮会连续占十几到三十行，必须拦掉。
GLOW_BORDER_MAX_ROWS = 6
# 发光底边固定在 y=689~690（战斗底部的青蓝弧光在 y=675~678 且 B>R），限定位置+排除冷青色（保留白框与金框）。
GLOW_BORDER_MIN_Y = 685
GLOW_BORDER_WARMTH = -5
GLOW_BORDER_LIGHT = 180
# 选中之后卡片下缘正中会出现一枚**金色 ∨**，点它才是提交（用户 2026-11-14 实机确认：
# "点一次选项后，再点下面那个勾就行"）。它是 y 650~700 里唯一的小亮团：
# 实测 33x23 / 120 像素，未选中的同页没有（只剩两张卡各 318x21 的边框和 148x11 的虚线）。
OPTION_CHECK_LIGHT = 170
OPTION_CHECK_SIZE = ((18, 80), (10, 40), (80, 500))
OPTION_CHECK_OFFSET = 90
# 災害模式紅色選項卡邊框檢出：實測無損原圖紅卡底邊 strict_red_edge≈655、底暈 red_glow≈1800~2000，普通金卡為 0。
DISASTER_CARD_HALF_W = 155
DISASTER_CARD_EDGE_MIN = 150
DISASTER_CARD_EDGE_STRONG = 300
DISASTER_CARD_GLOW_MIN = 350

# 选项卡上那枚金色 ∨（已选中标记）：33x24、面积 120~160、亮部 RGB≈(249,244,195)。
# 战斗页手牌小徽标最小 27x20/19x20，亮部 b≈236~253，所以用宽高+面积+「暖色」三重过滤。
OPTION_ANY_WIDTH = (28, 40)
OPTION_ANY_HEIGHT = (18, 28)
OPTION_ANY_AREA = (100, 180)
OPTION_ANY_BLUE = 215

# 事件选项卡的标题行（相对卡片下沿检测点的偏移）：标题在奖励说明上面一行。
# 2026-11-15 实测：以 (472,677) 下沿为基准，y-125~y-95 读得出 `搜索尿體`/`攝取`，
# y-133~y-103 就只剩半个字了。
EVENT_TITLE = (-150, -125, 150, -95)
EVENT_BODY_LINES = (
    (-150, -96, 150, -68),
    (-150, -68, 150, -40),
    (-150, -40, 150, -12),
)
EVENT_CONFIRM_ATTEMPTS = 3
# Same-title numbers in the selector's fixed routes, by confirmed visit.
EVENT_GUIDED_VARIANTS = {
    'uk_300_s02_05a': ((1,), (2,)),
    'uk_302_s02_04c': ((3,), (4,), (5,)),
    'uk_401_s01_04a': ((1,), (2,), (3,)),
    'uk_401_s01_17a': ((3,), (4,)),
    **{f'uk_402_s01_11{variant}-{branch}': ((1,), (2,), (3,), (4,))
       for variant in 'abc' for branch in (1, 2)},
    'uk_403_s01_04a': ((3, 6), (4, 7), (5,)),
    'uk_403_s01_05a-2': ((1, 3, 6), (2, 4, 7), (5, 8)),
    'uk_403_s01_05b': ((2,), (3,), (4,), (5,)),
    'uk_403_s01_11a': ((2,), (3,), (4,)),
    'uk_403_s01_11c': ((4,), (8,)),
    'uk_403_s01_12a': ((1,), (2,), (3,)),
    'uk_900_s02_10c': ((1,), (2,)),
    'uk_900_s02_11a': ((1,), (2,), (3,), (4,)),
    'uk_900_s02_16a': ((3,), (3,), (4,)),
    'uk_904_s01_04a': ((2,), (2,), (3,)),
    'uk_904_s01_05a': ((8,), (6,), (7,)),
    'uk_904_s01_13a-1': ((4,), (5,), (6,), (7,)),
    'uk_904_s01_13b-1': ((4,), (5,), (6,), (7,)),
    'uk_905_s02_02a': ((4,), (5,), (6,), (7,)),
    'uk_905_s02_13a': ((), (3,), (4,), (5,), (6,)),
    'uk_905_s02_16a': ((1,), (2,), (3,)),
    'uk_905_s02_16c': ((2,), (3,), (4,)),
}

# 事件页识别记录（每页一份 JSON + 截图），用来统计识别正确率。
# 2026-11-15 用户要求"把整局的事件都匹配一遍，看看正确率"。
EVENT_LOG_DIR = './log/rogue_event_pages'

# 事件偏好选择器（`dev_tools/rogue_events/`）导出的 picks 放这里。
# 有了它，识别出事件后就直接照用户标的选，不再按奖励类型猜。
# ❗必须放在 `config/` 的**子目录**里：`module/config/utils.py` 的 `alas_instance()`
# 会把 `config/` 下所有 `*.json` 当成一个 Alas 配置实例
# （`splitext(name)[1] == '.json' and mod_name == ''`），`rogue_event_picks.json`
# 于是会被 GUI 列成一个配置、加载时格式不符就报错（用户 2026-11-15 指出）。
# 子目录的 splitext 结果是 `('rogue', '')`，扩展名不是 `.json`，会被跳过。
EVENT_PICKS_FILE = rogue_events.EVENT_PICKS_FILE
# 老位置：曾经放在 config/ 根下，读不到新位置时兜底一次，避免用户白导一遍。
EVENT_PICKS_LEGACY = rogue_events.EVENT_PICKS_LEGACY
# 仓库内置默认事件配置：用户未在 `config/rogue/` 导出自定义配置时直接生效，
# 既让新客户开箱可用，又避免用户自定义覆盖时与 git 更新产生冲突。
DEFAULT_EVENT_PICKS_FILE = rogue_events.DEFAULT_EVENT_PICKS_FILE


class RogueEventUI:
    """依赖 device、config 和 tap_point。

    复用任务的 card_reader 和 rogue_dump_unknown。以 rogue_battle_appear、
    rogue_flash_appear、rogue_flash_card_appear、rogue_god_appear、rogue_map_appear、
    rogue_remove_appear、rogue_rest_appear、rogue_shop_appear、rogue_shop_sold_appear
    和 rogue_transform_appear 排除相似画面。
    """

    def rogue_option_points(self):
        """
        Locate the event option cards by the sparse light line under each card.

        Returns:
            list[tuple]: (x, y) badge-line centres, left to right (empty if this is
            not the option page).
        """
        image = self.device.image
        x1, y1, x2, y2 = OPTION_BAND
        band = image[y1:y2, x1:x2].astype(int)
        mask = (band.min(axis=2) > OPTION_LIGHT).astype('uint8')
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)

        raw = []
        for i in range(1, count):
            x, y, w, h, area = stats[i]
            if y + y1 < OPTION_BORDER_TOP:
                continue
            if not OPTION_HEIGHT[0] <= h <= OPTION_HEIGHT[1]:
                continue
            if area < 250 or area / float(w * h) > OPTION_FILL:
                continue
            if w < 80:
                continue
            raw.append((x + x1, y + y1, w, h))
        raw.sort()

        # ❗**先把被拆开的分段拼回去**：有的选项卡底部装饰线是断开的 ——
        # 实测 `unknown_081436`（沉睡的怪物/巨大的門 那页）是
        # `(314,681) 148x11 / (482,681) / (650,681) / (818,681)`，4 段每段只有 148 宽、
        # 段间空隙 20px，两段才是一张卡（316 宽）。旧逻辑直接拿单段去比
        # `OPTION_WIDTH = (240,470)`，**全被过滤 → 整页认不出 → 40 秒后停任务**。
        merged = []
        for item in raw:
            if merged:
                prev = merged[-1]
                gap = item[0] - (prev[0] + prev[2])
                width = item[0] + item[2] - prev[0]
                # ❗**合并后不能超过 OPTION_WIDTH 上限**：这页 4 段的宽度是
                # 169 / 149 / 169 / 149，段间空隙 0 / 18 / 0 —— 只看空隙会把
                # 两张卡（505 宽）也拼成一段，然后被宽度上限过滤掉。
                # 加上 `width <= 上限` 之后正好是"两段一张卡"（318 宽）。
                if gap <= 30 and width <= OPTION_WIDTH[1]:
                    merged[-1] = (prev[0], min(prev[1], item[1]),
                                  width, max(prev[3], item[3]))
                    continue
            merged.append(item)

        points = []
        for x, y, w, h in merged:
            if not OPTION_WIDTH[0] <= w <= OPTION_WIDTH[1]:
                continue
            sub = mask[y - y1:y - y1 + h, x - x1:x - x1 + w]
            row_counts = sub.sum(axis=1) if sub.size else None
            if not sub.size or float(row_counts.max()) / float(w) < OPTION_FLAT_RATIO:
                continue
            # Anchor y to the actual horizontal bottom edge (not noisy side-border
            # pixels above it) so EVENT_TITLE crops the title row consistently.
            flat_y = y + int(row_counts.argmax())
            anchor_y = flat_y - GLOW_BORDER_SHIFT if flat_y - y >= h // 2 else y
            points.append((x + w // 2, anchor_y))

        points.sort()
        # 1 张也要认：航点（`啟用航點 獲得裝備[...]`）就是单独一张卡，实测同样是
        # 320x21、填充率 9% 的边框。但如果亮沙地把另外几张卡连成整块，CC 只会扫出
        # 部分卡，此时行扫描（180 阈值）能把全部卡找齐，所以哪个找到得多用哪个。
        glow = self.rogue_option_points_glow(image)
        return glow if len(glow) > len(points) else points

    def _scan_option_points_glow(self, image, light, max_channel=False):
        """Scan `OPTION_BAND` row runs at brightness threshold `light`."""
        x1, y1, x2, y2 = OPTION_BAND
        channel = image[y1:y2, x1:x2].max(axis=2) if max_channel else image[y1:y2, x1:x2].min(axis=2)
        band = channel > light
        mask = band[OPTION_BORDER_TOP - y1:]
        found = []  # [centre, first row, rows seen]
        for dy, row in enumerate(mask):
            edges = np.flatnonzero(np.diff(np.concatenate(([0], row.astype(np.int8), [0]))))
            runs = [(s, e - s) for s, e in zip(edges[::2], edges[1::2]) if e - s >= 60]
            merged = []
            for start, length in runs:
                if merged and start - (merged[-1][0] + merged[-1][1]) <= 30 \
                        and start + length - merged[-1][0] <= OPTION_WIDTH[1]:
                    merged[-1] = (merged[-1][0], start + length - merged[-1][0])
                else:
                    merged.append((start, length))
            for start, length in merged:
                if not OPTION_WIDTH[0] <= length <= OPTION_WIDTH[1]:
                    continue
                centre = x1 + start + length // 2
                for item in found:
                    if abs(item[0] - centre) <= 30:
                        item[2] += 1
                        break
                else:
                    found.append([centre, OPTION_BORDER_TOP + dy, 1])
        # The glow frame's bottom edge sits 12px below a plain card's border row.
        points = []
        for centre, y, rows in found:
            if y < GLOW_BORDER_MIN_Y or not 2 <= rows <= GLOW_BORDER_MAX_ROWS or y + rows >= y2:
                continue
            interior = band[max(0, y - 16 - y1):max(0, y - 2 - y1),
                            max(0, centre - 120 - x1):min(x2 - x1, centre + 120 - x1)]
            if not interior.size or float(interior.mean()) > OPTION_FILL:
                continue
            edge_left = max(x1, centre - 140)
            edge_right = min(x2, centre + 140)
            edge_rgb = image[y:y + rows, edge_left:edge_right].astype(int)
            edge_mask = band[y - y1:y + rows - y1, edge_left - x1:edge_right - x1]
            if not edge_mask.any():
                continue
            warmth = float((edge_rgb[edge_mask, 0] - edge_rgb[edge_mask, 2]).mean())
            purple = float((edge_rgb[edge_mask, 2] - edge_rgb[edge_mask, 1]).mean())
            # Keep white/gold frames (warmth >= -5) and purple violet frames (B - G >= 25),
            # while still rejecting cold cyan battle arcs (B ≈ G, R < B).
            if warmth < GLOW_BORDER_WARMTH and not (max_channel and purple >= 25):
                continue
            points.append((centre, y - GLOW_BORDER_SHIFT))
        return sorted(points)

    def rogue_option_points_glow(self, image):
        """
        Locate option cards drawn with a glowing gold/purple frame or bright-sand-merged border.

        Try `GLOW_BORDER_LIGHT` (180) first so bright sand (~150-175) between two
        adjacent cards does not bridge their borders into a phantom middle run, then
        fall back to `OPTION_LIGHT` (140) for dimmer frames and max-channel `180`
        for purple glowing cards whose G channel sits below `OPTION_LIGHT`.

        Args:
            image (np.ndarray): RGB screenshot.

        Returns:
            list[tuple]: (x, y) like `rogue_option_points()`, y at the usual border row.
        """
        best = (self._scan_option_points_glow(image, GLOW_BORDER_LIGHT)
                or self._scan_option_points_glow(image, OPTION_LIGHT))
        max_180 = self._scan_option_points_glow(image, GLOW_BORDER_LIGHT, max_channel=True)
        max_140 = self._scan_option_points_glow(image, OPTION_LIGHT, max_channel=True)
        max_glow = max_140 if len(max_140) > len(max_180) else max_180
        return max_glow if len(max_glow) > len(best) else best

    def rogue_option_disaster_indices(self, points):
        """Return 1-based indices of option cards drawn with the crimson Disaster Mode border."""
        image = getattr(getattr(self, 'device', None), 'image', None)
        if not isinstance(image, np.ndarray) or image.ndim != 3 or not points:
            return []
        h_img, w_img = image.shape[:2]
        found = []
        for idx, (cx, cy) in enumerate(points, 1):
            x1 = max(0, int(cx) - DISASTER_CARD_HALF_W)
            x2 = min(w_img, int(cx) + DISASTER_CARD_HALF_W)
            ey1 = max(0, int(cy) - 2)
            ey2 = min(h_img, int(cy) + 16)
            if x2 <= x1 or ey2 <= ey1:
                continue
            bot = image[ey1:ey2, x1:x2, :3].astype(int)
            br, bg, bb = bot[:, :, 0], bot[:, :, 1], bot[:, :, 2]
            red_edge = int(np.count_nonzero((br > 150) & (br - bg > 55) & (br > bb + 15)))
            if red_edge < DISASTER_CARD_EDGE_MIN:
                continue
            if red_edge >= DISASTER_CARD_EDGE_STRONG:
                found.append(idx)
                continue
            gy1 = max(0, int(cy) - 130)
            gy2 = min(h_img, int(cy) + 12)
            body = image[gy1:gy2, x1:x2, :3].astype(int)
            r, g, b = body[:, :, 0], body[:, :, 1], body[:, :, 2]
            red_glow = int(np.count_nonzero((r > 90) & (r - g > 45) & (r >= b)))
            if red_glow >= DISASTER_CARD_GLOW_MIN:
                found.append(idx)
        return found

    def rogue_option_check_point(self, x):
        """
        Locate the gold/bright checkmark under the option card we just selected.

        Args:
            x (int): x of the selected card, the checkmark sits under the same column.

        Returns:
            tuple[int, int] | None: checkmark centre.
        """
        image = self.device.image
        y1, y2 = OPTION_BAND[1], OPTION_BAND[3]
        left = max(OPTION_BAND[0], x - OPTION_CHECK_OFFSET)
        right = min(OPTION_BAND[2], x + OPTION_CHECK_OFFSET)
        band = image[y1:y2, left:right].astype(int)
        (w_min, w_max), (h_min, h_max), (a_min, a_max) = OPTION_CHECK_SIZE
        masks = (
            (band.min(axis=2) > OPTION_CHECK_LIGHT).astype('uint8'),
            # Crimson Disaster cards may tint the selected checkmark warm pink-white.
            ((band[:, :, 0] > 195) & (band[:, :, 1] > 120) & (band[:, :, 2] > 145)).astype('uint8'),
        )
        for mask in masks:
            count, _, stats, centroids = cv2.connectedComponentsWithStats(mask, 8)
            for i in range(1, count):
                width, height, area = stats[i][2], stats[i][3], stats[i][4]
                if not w_min <= width <= w_max or not h_min <= height <= h_max:
                    continue
                if not a_min <= area <= a_max:
                    continue
                return int(centroids[i][0] + left), int(centroids[i][1] + y1)
        return None

    def rogue_option_check_any(self):
        """
        Locate the gold checkmark anywhere under the option cards.

        选中的卡会上抬 ~12px，底边框离开 `OPTION_BAND`（682 → 652），所以「按边框
        找卡」会漏掉已经选中的那张（2026-11-15 实机 live_A 三张只认出两张）。金色 ∨
        本身是 33x24、面积 120~160 的暖白小块（亮部 RGB 249,244,195），战斗页手牌
        小徽标是 27x20 / 19x20、亮部 b≈236~253，所以加一道「暖色 b<215」的门槛。

        Returns:
            tuple[int, int] | None: checkmark centre.
        """
        image = self.device.image
        x1, y1, x2, y2 = OPTION_BAND
        band = image[y1:y2, x1:x2].astype(int)
        mask = (band.min(axis=2) > OPTION_CHECK_LIGHT).astype('uint8')
        count, _, stats, centroids = cv2.connectedComponentsWithStats(mask, 8)

        for i in range(1, count):
            x, y, width, height, area = stats[i]
            if not OPTION_ANY_WIDTH[0] <= width <= OPTION_ANY_WIDTH[1]:
                continue
            if not OPTION_ANY_HEIGHT[0] <= height <= OPTION_ANY_HEIGHT[1]:
                continue
            if not OPTION_ANY_AREA[0] <= area <= OPTION_ANY_AREA[1]:
                continue
            patch = band[y:y + height, x:x + width].reshape(-1, 3)
            bright = patch[patch.min(axis=1) > 170]
            if not len(bright):
                continue
            mean = bright.mean(axis=0)
            if mean[2] >= OPTION_ANY_BLUE:
                continue
            return int(centroids[i][0] + x1), int(centroids[i][1] + y1)
        return None

    def rogue_event_index(self, points):
        """
        Match the current event to a configured option; never choose by position.

        无法识别事件、没有规则或当前页缺少配置选项时返回 None，由调用方保存并停机。

        Args:
            points (list[tuple]): Option card bottom-border centres from `rogue_option_points()`.

        Returns:
            int: 1-based card index, or None.
        """
        self.event_choice = None
        self.event_last_enc = None
        self.event_unknown = False
        self.event_missing_pick = None
        if not self.config.ChaoszeroRogue_RogueEventPick:
            self.event_unknown = True
            return None
        if self.event_library is None:
            self.event_library = rogue_events.EventLibrary()
        if self.card_reader is None:
            self.card_reader = rogue_cards.CardReader()

        world = self.config.ChaoszeroRogue_RogueWorld
        packs = rogue_events.packs_for_world(world)

        image = self.device.image
        texts = []
        for x, y in points:
            area = (max(0, x + EVENT_TITLE[0]), max(0, y + EVENT_TITLE[1]),
                    min(1280, x + EVENT_TITLE[2]), min(720, y + EVENT_TITLE[3]))
            texts.append(rogue_cards.normalize(self.card_reader.read_name(image, area)))
        self.event_texts = texts

        disaster_cards = self.rogue_option_disaster_indices(points)
        has_disaster = bool(disaster_cards)
        if has_disaster:
            logger.info('Disaster crimson option card(s) detected at slot(s): %s' % disaster_cards)

        # 记录这一页的原始 OCR 文本与候选排名，用来统计识别正确率
        # （2026-11-15 用户：把整局的事件都匹配一遍看正确率）。
        self.rogue_event_record(points, texts, packs, disaster_cards=disaster_cards)

        # The pending selection protects a lifted card from re-identification.
        # A completed option clears the cache, even if the next page has the
        # same card positions. Do not lock a choice to an entire map node.
        manual = self.rogue_event_manual_index(
            texts, packs, disaster=has_disaster, disaster_cards=disaster_cards)
        if manual is not None:
            self.event_unknown = False
            return manual

        ranked = (
            self.event_library.candidates(texts, packs, limit=None, disaster=has_disaster)
            if self.event_library.records else []
        )
        dispatch = self._season_cooking_dispatch_pick(texts, ranked)
        if dispatch is not None:
            self.event_unknown = False
            self.event_missing_pick = None
            self.event_last_enc = dispatch['id']
            self.event_choice = dispatch
            logger.info('Season cooking dispatch %s (%s) -> card %s `%s`'
                        % (dispatch['id'], dispatch['name'], dispatch['position'], dispatch['target']))
            return dispatch['position']

        if self._is_season_floor3_event(points, texts, ranked):
            self.event_unknown = False
            self.event_missing_pick = None
            target_text = texts[1] if len(texts) > 1 else ''
            self.event_last_enc = None
            self.event_choice = {
                'source': 'season_floor3',
                'position': 2,
                'target': target_text,
            }
            logger.info('Season Chaos Floor-3 event -> fixed pick card 2 `%s`' % target_text)
            return 2

        bodies = self.rogue_event_body_texts(points)
        fallback = self.event_library.fallback_pick(
            texts, packs, body_texts=bodies, disaster=has_disaster)
        if fallback is not None:
            if self.rogue_event_capture():
                self.rogue_dump_unknown()
            if self.event_missing_pick:
                event_id, name = self.event_missing_pick
                logger.warning('Event %s (%s) has no configured rule; fallback to priority keyword pick'
                               % (event_id, name))
            self.event_missing_pick = None
            self.event_unknown = False
            self.event_last_enc = fallback.get('id')
            self.event_choice = fallback
            logger.warning('Event fallback pick -> card %s `%s` by priority [%s] (id=%s, body=`%s`)'
                           % (fallback['position'], fallback['target'], fallback['tier_name'],
                              fallback.get('id'), fallback.get('body', '').replace('\n', ' | ')))
            return fallback['position']

        if self.event_missing_pick:
            return None

        # ③ 先确认这一页**到底是不是事件页**：一页里有 ≥1 张卡就对不上任何事件，
        # 说明多半不是事件选项卡 —— 复制卡牌页 / 选一张卡灵光 这类**卡牌网格**
        # 也会被 `rogue_option_points()` 检出卡框，以前会掉进 `RoguePick` 按位置乱选一张，
        # 等于把这些素材白给了（用户 2026-11-16：「就怕遇到了直接跳过了，那样永远
        # 拿不到这个素材」）。这里标出来，让调用方停住 + 存帧。
        ranked = self.event_library.candidates(texts, packs, disaster=has_disaster)
        if not ranked:
            self.event_unknown = True
            logger.warning('No event matches this page (%s card(s)), maybe a card grid. '
                           'Stop instead of picking blindly.' % len(texts))
            return None
        self.event_unknown = True
        logger.warning('Event has candidates but no matching configured option; stop for review')
        return None

    def _season_cooking_dispatch_pick(self, texts, ranked):
        """Auto-pick the NORMAL dispatch option for Season 6 cooking_hub events (`uk_e05_s01`/`uk_e05_s02`)."""
        if not ranked or not texts:
            return None
        top_score = ranked[0][0]
        strongest = [item for item in ranked if item[0] == top_score]
        if not all(pack in ('uk_e05_s01', 'uk_e05_s02') for _, _, _, pack in strongest):
            return None
        resolved = []
        for _, enc_id, name, _ in strongest:
            options = self.event_library.records[enc_id].get('options') or ()
            normal = [opt for opt in options if opt.get('option_type') == 'NORMAL']
            if len(normal) != 1:
                return None
            target = rogue_cards.normalize(normal[0].get('flavor'))
            scores = [rogue_events.ratio(text, target) for text in texts]
            best = max(scores, default=0.0)
            if best < rogue_events.OPTION_MATCH or scores.count(best) != 1:
                return None
            pos = scores.index(best) + 1
            resolved.append((pos, target, enc_id, name, normal[0].get('order')))
        if len({(r[0], r[1]) for r in resolved}) != 1:
            return None
        pos, target, enc_id, name, order = resolved[0]
        return {
            'source': 'season_cooking_dispatch',
            'id': enc_id,
            'name': name,
            'round': self.event_visit.get(enc_id, 0) + 1,
            'order': order,
            'target': target,
            'position': pos,
            'text': texts[pos - 1],
        }

    def _is_season_floor3_event(self, points, texts, ranked):
        """
        Detect Floor-3 (記憶的盡頭) two-option healing events in Season Chaos.

        Third-floor dialogue/healing descriptions change every run and are absent
        from the static encounter DB, while the second card restores HP/stress.
        Identify Floor 3 either from persisted state (`floor3_started`) or from
        a cold-takeover two-card unknown page whose second border glows purple.
        """
        if getattr(self.config, 'ChaoszeroRogue_RogueWorld', '') not in rogue_events.SEASON_WORLDS:
            return False
        if len(points) < 2 or ranked:
            return False
        if getattr(self, 'floor3_started', False):
            return True
        if len(points) != 2 or not hasattr(self, 'device') or self.device.image is None:
            return False
        image = self.device.image
        x1, y1, x2, y2 = OPTION_BAND
        cx, cy = points[1]
        el, er = max(x1, cx - 140), min(x2, cx + 140)
        row_y1 = max(y1, cy + GLOW_BORDER_SHIFT - 1)
        row_y2 = min(y2, cy + GLOW_BORDER_SHIFT + 4)
        if row_y1 >= row_y2 or el >= er:
            return False
        edge_rgb = image[row_y1:row_y2, el:er].astype(int)
        mask = edge_rgb.max(axis=2) > GLOW_BORDER_LIGHT
        if not mask.any():
            return False
        warmth = float((edge_rgb[mask, 0] - edge_rgb[mask, 2]).mean())
        purple = float((edge_rgb[mask, 2] - edge_rgb[mask, 1]).mean())
        return warmth < GLOW_BORDER_WARMTH and purple >= 25

    def rogue_event_body_texts(self, points):
        """Read normalized multi-line body/effect descriptions for each option card."""
        if self.card_reader is None:
            self.card_reader = rogue_cards.CardReader()
        image = self.device.image
        bodies = []
        for x, y in points:
            lines = []
            for dx1, dy1, dx2, dy2 in EVENT_BODY_LINES:
                area = (max(0, x + dx1), max(0, y + dy1),
                        min(1280, x + dx2), min(720, y + dy2))
                try:
                    raw = self.card_reader.read_name(image, area)
                except (StopIteration, Exception):
                    raw = ''
                text = rogue_cards.normalize(raw or '')
                if text:
                    lines.append(text)
            bodies.append('\n'.join(lines))
        return bodies

    def rogue_event_picks(self):
        """
        Load `config/rogue/rogue_event_picks.json`（选择器保存的那份），并在磁盘文件变化时自动重载。

        Returns:
            dict: Event IDs mapped to visit sequences or same-page priority rules.
        """
        path, source = rogue_events.resolve_event_picks_source(
            EVENT_PICKS_FILE, EVENT_PICKS_LEGACY, DEFAULT_EVENT_PICKS_FILE
        )
        stamp = None
        if source != 'empty':
            try:
                stat = os.stat(path)
                stamp = (stat.st_mtime_ns, stat.st_size)
            except OSError:
                stamp = None
        if self.event_picks is not None:
            meta = getattr(self, '_event_picks_meta', None)
            if meta is None or meta == (path, stamp):
                return self.event_picks
        self._event_picks_meta = (path, stamp)
        self.event_picks = {}
        if source == 'legacy':
            logger.warning('%s is deprecated and shows up as a bogus Alas config, '
                           'please move it to %s'
                           % (EVENT_PICKS_LEGACY, EVENT_PICKS_FILE))
        if source == 'empty':
            logger.warning('No %s, event selection will stop for review' % path)
            return self.event_picks
        try:
            with open(path, encoding='utf-8-sig') as handle:
                payload = json.load(handle)
        except (OSError, ValueError) as error:
            logger.warning('Failed to read %s: %s' % (path, error))
            return self.event_picks
        picks = payload.get('picks', payload) if isinstance(payload, dict) else None
        if not isinstance(picks, dict):
            logger.warning('Invalid event picks object in %s' % path)
            return self.event_picks
        for key, value in picks.items():
            parsed = rogue_events.parse_event_pick_value(value)
            if parsed is not None:
                self.event_picks[key] = parsed
                continue
            logger.warning('Ignoring invalid event pick %s in %s' % (key, path))
        logger.info('Loaded %s event pick(s) from %s' % (len(self.event_picks), path))
        return self.event_picks

    def rogue_event_candidates(self, texts, packs, disaster=False):
        """Return strongest matching encounters after followup and required-option filters."""
        ranked = self.event_library.candidates(texts, packs, limit=None, disaster=disaster)
        if not ranked:
            return []
        strongest = [candidate for candidate in ranked if candidate[0] == ranked[0][0]]
        if self.event_followups:
            strongest = [candidate for candidate in strongest if candidate[1] in self.event_followups]
        if len(strongest) > 1:
            compatible = []
            for candidate in strongest:
                options = self.event_library.records[candidate[1]]['options']
                required = {rogue_cards.normalize(option.get('flavor')) for option in options
                            if option.get('select_type') == 'DEFAULT' and not option.get('appear_conditions')}
                cond_pairs = {}
                for option in options:
                    conds = option.get('appear_conditions') or []
                    if option.get('select_type') == 'DEFAULT' and len(conds) == 1:
                        title = rogue_cards.normalize(option.get('flavor'))
                        pos, neg = cond_pairs.setdefault(title, (set(), set()))
                        (neg if conds[0].startswith('!') else pos).add(conds[0].lstrip('!'))
                required.update(title for title, (pos, neg) in cond_pairs.items() if pos & neg)
                if all(any(rogue_events.ratio(text, title) >= rogue_events.ENCOUNTER_MATCH for text in texts)
                       for title in required if title):
                    compatible.append(candidate)
            strongest = compatible
        return strongest

    def _rogue_event_reachable(self, enc_id, picks, _seen=None):
        """Return whether `enc_id` is a root, configured directly, or reachable under parent rules."""
        if enc_id in self.event_followups:
            return True
        if any(key in picks for key in self.event_library.shared_choice_ids(enc_id)):
            return True
        edges = getattr(self.event_library, 'parent_edges', {}).get(enc_id)
        if not edges:
            return True
        seen = set() if _seen is None else set(_seen)
        if enc_id in seen:
            return False
        seen.add(enc_id)
        for pid, opt in edges:
            if not self._rogue_event_reachable(pid, picks, seen):
                continue
            parent_rules = [picks[key] for key in self.event_library.shared_choice_ids(pid) if key in picks]
            if not parent_rules:
                return True
            rule = parent_rules[0]
            if opt.get('order') == 9999 or 'ATTACK' in (opt.get('select_type'), opt.get('option_type')):
                return True
            keys = rule['priority'] if isinstance(rule, dict) else (rule if isinstance(rule, (list, tuple)) else [rule])
            title = rogue_cards.normalize(opt.get('flavor') or '')
            if opt.get('order') in keys or (title and title in keys):
                return True
        return False

    def _rogue_resolve_event_choice(self, enc_id, name, texts, picks, shared=True, disaster_cards=None):
        """Resolve one candidate event against `picks`, returning `(choice, missing)`."""
        group = self.event_library.shared_choice_ids(enc_id) if shared else (enc_id,)
        rules = [picks[key] for key in group if key in picks]
        rule = rules[0] if rules else None
        if any(other != rule for other in rules[1:]):
            logger.warning('Conflicting shared choices for %s; reselect this event in the selector', name)
            return None, False
        if not rule:
            return None, True
        round_index = self.event_visit.get(enc_id, 0)
        priority = isinstance(rule, dict)
        orders = rule['priority'] if priority else [rule[min(round_index, len(rule) - 1)]]
        options = self.event_library.records[enc_id]['options']
        titles = [rogue_cards.normalize(option.get('flavor')) for option in options]
        stages = EVENT_GUIDED_VARIANTS.get(enc_id, ())
        disaster_set = set(disaster_cards or ())
        for key in orders:
            if isinstance(key, str):
                order, target = None, key
                matching = [option for option, title in zip(options, titles) if title == target]
                if len(matching) < 2:
                    continue
            else:
                order = key
                matches = [(option, title) for option, title in zip(options, titles)
                           if option.get('order') == order]
                if len(matches) != 1:
                    continue
                option, target = matches[0]
                guided_variant = not priority and round_index < len(stages) and order in stages[round_index]
                if titles.count(target) != 1 and not guided_variant:
                    logger.warning('Ambiguous event option %s for %s; reselect it in the event selector'
                                   % (order, enc_id))
                    continue
                matching = [option]
            if not target or any(option.get('order') == 9999
                                 or 'ATTACK' in (option.get('select_type'), option.get('option_type'))
                                 for option in matching):
                continue
            is_disaster_opt = any(option.get('disaster') for option in matching)
            other_titles = [title for title in set(titles) if title != target]
            scores = []
            for idx, text in enumerate(texts, 1):
                sc = rogue_events.ratio(text, target)
                # Filter per-card competition first so a noisy sibling card tying
                # another title does not hide an unambiguous card for `target`.
                # A crimson Disaster border positively identifies the disaster option
                # even when rare Traditional characters (`汙漬`) dip OCR ratio to 0.50.
                floor = (rogue_events.ENCOUNTER_MATCH
                         if is_disaster_opt and idx in disaster_set
                         else rogue_events.OPTION_MATCH)
                if sc >= floor and not any(
                        rogue_events.ratio(text, title) >= sc for title in other_titles):
                    scores.append(sc)
                else:
                    scores.append(0.0)
            score = max(scores, default=0.0)
            if score <= 0.0 or scores.count(score) != 1:
                continue
            position = scores.index(score)
            return {
                'source': 'configured', 'id': enc_id, 'name': name,
                'round': round_index + 1, 'order': order, 'target': target,
                'position': position + 1, 'text': texts[position], 'score': score,
            }, False
        logger.warning('No verified configured option %s for event %s; stop for review' % (orders, enc_id))
        return None, False

    def rogue_event_manual_index(self, texts, packs, disaster=False, disaster_cards=None):
        """Return a configured card when the event is unique or all candidates agree."""
        self.event_choice = None
        self.event_last_enc = None
        self.event_missing_pick = None

        strongest = self.rogue_event_candidates(texts, packs, disaster=disaster)
        if not strongest:
            return None
        picks = self.rogue_event_picks()
        if len(strongest) > 1:
            reachable = [candidate for candidate in strongest if self._rogue_event_reachable(candidate[1], picks)]
            if reachable:
                strongest = reachable
        score0, event_id0, name0, _ = strongest[0]
        shared = self.event_library.shared_choice_ids(event_id0)
        if len(strongest) == 1 or all(candidate[1] in shared for candidate in strongest):
            enc_id = event_id0 if len(strongest) == 1 else shared[0]
            if len(strongest) > 1:
                logger.info('Equivalent event pages for %s, use shared choice %s', name0, enc_id)
            choice, missing = self._rogue_resolve_event_choice(
                enc_id, name0, texts, picks, shared=True, disaster_cards=disaster_cards)
            if missing:
                self.event_missing_pick = (enc_id, name0)
            if choice is None:
                return None
            match_score = choice.pop('score')
            self.event_last_enc = enc_id
            self.event_choice = choice
            logger.info('Event %s (%s), round %s -> user pick option %s `%s` at card %s (%.2f)'
                        % (enc_id, name0, choice['round'], choice['order'], choice['target'],
                           choice['position'], match_score))
            return choice['position']

        resolved = []
        for _, enc_id, name, _ in strongest:
            choice, _ = self._rogue_resolve_event_choice(
                enc_id, name, texts, picks, shared=False, disaster_cards=disaster_cards)
            if choice is None:
                resolved = []
                break
            resolved.append(choice)
        if resolved and len({(c['position'], c['target']) for c in resolved}) == 1:
            primary = dict(resolved[0])
            match_score = primary.pop('score')
            primary['candidates'] = [
                {'id': c['id'], 'order': c['order'], 'target': c['target']} for c in resolved
            ]
            self.event_last_enc = primary['id']
            self.event_choice = primary
            logger.info('Ambiguous event candidates %s all pick `%s` at card %s (%.2f)'
                        % ([c['id'] for c in resolved], primary['target'], primary['position'], match_score))
            return primary['position']

        logger.warning('No unique event identity for %s (matches: %s, expected: %s)'
                       % (texts, [candidate[1] for candidate in strongest], self.event_followups))
        return None

    def rogue_event_confirmed(self):
        """Advance a configured sequence once, after the submitted checkmark clears."""
        choice = self.event_pending_choice
        self.event_followups = set()
        if choice is not None:
            candidates = choice.get('candidates') or [choice]
            enc_id = choice.get('id')
            if enc_id:
                root_id = getattr(self, 'event_root', None) or rogue_events.resolve_root_event(enc_id)
                self.rogue_event_record_seen(root_id, choice.get('name'))
                for cand in candidates:
                    cid = cand.get('id')
                    if not cid:
                        continue
                    self.event_visit[cid] = self.event_visit.get(cid, 0) + 1
                    record = self.event_library.records.get(cid) or {}
                    for option in record.get('options', []):
                        if cand['order'] is None:
                            matches = rogue_cards.normalize(option.get('flavor')) == cand['target']
                        else:
                            matches = option.get('order') == cand['order']
                        if matches:
                            for field in ('success_link_encounter_option_eff', 'fail_link_encounter_option_eff'):
                                child = (option.get('raw', {}).get(field) or {}).get('next_encounter')
                                if isinstance(child, str):
                                    self.event_followups.add(child)
                self.event_root = root_id if self.event_followups else None
            else:
                self.event_root = None
            logger.info('Event choice submitted: %s' % choice)
        else:
            self.event_root = None
        self.event_pending_choice = None
        self.event_last_enc = None
        self.event_choice = None
        self.option_pending = None
        self.event_page = None
        self.event_index = None
        self.event_submit_wait = None
        self.event_submit_clear.clear()
        self.event_submit_attempts = 0

    def rogue_event_record_seen(self, event_id, name=None):
        """Record a confirmed event kind for coverage debugging without screenshots."""
        if rogue_events.record_seen_event(event_id):
            label = f'{name} ({event_id})' if name else str(event_id)
            logger.info('Event recorder: added %s' % label)

    def rogue_event_capture(self):
        """Whether unrecognized or unmatched event pages should dump a debug screenshot."""
        data = getattr(self.config, 'data', None)
        if isinstance(data, dict):
            node = (data.get('ChaoszeroRogue', {}) or {}).get('ChaoszeroRogue', {})
            if isinstance(node, dict) and 'RogueEventCapture' in node:
                return bool(node['RogueEventCapture'])
        return bool(getattr(self.config, 'ChaoszeroRogue_RogueEventCapture', False))

    def handle_rogue_event(self, press):
        """Select and submit one recognized event page, without stale positions."""
        if self.event_submit_wait is not None:
            x, _ = self.option_pending
            point = self.rogue_option_check_point(x)
            if point is None:
                if self.event_submit_clear.start().reached():
                    self.rogue_event_confirmed()
                    return True
            else:
                self.event_submit_clear.clear()
            if self.event_submit_wait.reached():
                self.rogue_dump_unknown()
                raise TaskFailed('Event confirmation did not leave the selected state; stop for review')
            if point and self.event_submit_attempts < EVENT_CONFIRM_ATTEMPTS and press.reached():
                press.reset()
                self.event_submit_attempts += 1
                logger.info('Retry the event confirmation (attempt %s)' % self.event_submit_attempts)
                self.tap_point(*point, name='ROGUE_OPTION_CONFIRM')
            return True
        if self.option_pending:
            x, wait = self.option_pending
            point = self.rogue_option_check_point(x)
            if point and press.reached():
                press.reset()
                logger.info('Confirm the selected option at (%s, %s)' % point)
                self.tap_point(*point, name='ROGUE_OPTION_CONFIRM')
                self.event_submit_wait = Timer(8, count=4).start()
                self.event_submit_attempts = 1
            elif wait.reached():
                logger.warning('The option card did not show the checkmark, retry without advancing')
                self.option_pending = None
                self.event_pending_choice = None
                self.event_page = None
                self.event_index = None
            return True
        points = self.rogue_option_points()
        if not points:
            self.event_page = None
            return False
        key = tuple(points)
        if key != self.event_page:
            self.event_page = key
            self.event_index = self.rogue_event_index(points)
        if self.event_unknown or self.event_index is None or self.event_choice is None:
            if self.rogue_event_capture():
                self.rogue_dump_unknown()
            if self.event_missing_pick:
                event_id, name = self.event_missing_pick
                world = self.config.ChaoszeroRogue_RogueWorld
                message = (
                    f'{world}「{name}」({event_id}) 缺少选择。'
                    f'请在事件选择器配置并保存这个分支（自动写入 {EVENT_PICKS_FILE}）。')
                logger.warning(message)
                raise RequestHumanTakeover(message)
            raise TaskFailed('Event has no verified configured choice, stop for user review')
        check = self.rogue_option_check_any()
        if check:
            self.rogue_dump_unknown()
            raise TaskFailed('Event option was selected without a verified pending choice, stop for user review')
        if not press.reached():
            return True
        press.reset()
        index = self.event_index
        if not 1 <= index <= len(points):
            self.rogue_dump_unknown()
            raise TaskFailed('Event choice is outside the current page, stop for review')
        x, y = points[index - 1]
        self.event_pending_choice = self.event_choice
        logger.info('Select option %s of %s at (%s, %s), decision=%s'
                    % (index, len(points), x, y - OPTION_LIFT, self.event_pending_choice))
        self.tap_point(x, y - OPTION_LIFT, name='ROGUE_OPTION')
        self.option_pending = (x, Timer(6, count=1).start())
        return True

    @staticmethod
    def _find_event_ingredient_box(image):
        """Locate a clickable purple/iridescent ingredient box in the event scene, or None."""
        x1, y1, x2, y2 = EVENT_INGREDIENT_BOX_SEARCH
        if image is None or image.ndim < 3 or image.shape[0] < y2 or image.shape[1] < x2:
            return None
        patch = image[y1:y2, x1:x2].astype(int)
        r, g, b = patch[:, :, 0], patch[:, :, 1], patch[:, :, 2]
        mask = ((b >= 150) & (r >= 90) & (b - g >= 40) & (r - g >= 12)).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
        for i in range(1, count):
            x, y, w, h, area = stats[i]
            if not (38 <= w <= 74 and 38 <= h <= 74 and 0.85 <= w / float(h) <= 1.18):
                continue
            if area < w * h * 0.50:
                continue
            inner = patch[y + 6:y + h - 6, x + 6:x + w - 6]
            if not inner.size:
                continue
            white_ratio = float(np.count_nonzero(
                (inner[:, :, 0] > 205) & (inner[:, :, 1] > 190) & (inner[:, :, 2] > 220)
            )) / float(inner.shape[0] * inner.shape[1])
            if 0.08 <= white_ratio <= 0.55:
                return int(x + x1 + w // 2), int(y + y1 + h // 2)
        return None

    def rogue_event_badge_point(self):
        """Locate an overhead purple event badge or cooking ingredient box in the scene, or None."""
        image = getattr(getattr(self, 'device', None), 'image', None)
        x1, y1, x2, y2 = EVENT_BADGE_SEARCH
        if image is None or image.ndim < 3 or image.shape[0] < y2 or image.shape[1] < x2:
            return None
        if not self.rogue_option_points():
            return None
        if hasattr(self.device, 'stuck_record_add') and (
                self.rogue_battle_appear() or self.rogue_map_appear() or self.rogue_rest_appear()
                or self.rogue_shop_appear() or self.rogue_shop_sold_appear()
                or self.rogue_flash_card_appear() or self.rogue_remove_appear()
                or self.rogue_transform_appear() or self.rogue_flash_appear()
                or self.rogue_god_appear()
                or (hasattr(self, 'rogue_cooking_appear') and self.rogue_cooking_appear())):
            return None
        tpl = getattr(self, 'event_badge_template', None)
        if tpl is None:
            raw = cv2.imread(EVENT_BADGE_TEMPLATE)
            if raw is not None:
                tpl = cv2.cvtColor(raw, cv2.COLOR_BGR2RGB)
                self.event_badge_template = tpl
        if tpl is not None:
            th, tw = tpl.shape[:2]
            res = cv2.matchTemplate(image[y1:y2, x1:x2], tpl, cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(res)
            if score >= EVENT_BADGE_SIMILARITY:
                return x1 + loc[0] + tw // 2, y1 + loc[1] + th // 2
        return self._find_event_ingredient_box(image)

    def rogue_event_badge_appear(self):
        """Whether a Season Chaos overhead badge or ingredient box is visible on the current event page."""
        return self.rogue_event_badge_point() is not None

    def handle_rogue_event_badge(self, press):
        """Click an event overhead badge or ingredient box before selecting any bottom event option."""
        point = self.rogue_event_badge_point()
        if point is None:
            return False
        node = (getattr(self, 'core_started', False), getattr(self, 'route_step', 0))
        if getattr(self, 'event_badge_node', None) != node:
            self.event_badge_node = node
            self.event_badge_tries = 0
        if getattr(self, 'event_badge_tries', 0) >= EVENT_BADGE_TRIES:
            return False
        if press.reached() and getattr(self, 'event_badge_wait', Timer(0)).reached():
            press.reset()
            self.event_badge_tries = getattr(self, 'event_badge_tries', 0) + 1
            self.event_badge_wait = Timer(2.5, count=1).start()
            self.event_page = None
            logger.info('Season event overhead badge/ingredient box -> tap (%s, %s) (%s/%s)'
                        % (point[0], point[1], self.event_badge_tries, EVENT_BADGE_TRIES))
            self.tap_point(point[0], point[1], name='ROGUE_EVENT_BADGE')
        return True

    def rogue_event_record(self, points, texts, packs, disaster_cards=None):
        """
        Dump one event page for later accuracy review.

        ❗**只记录，不影响选卡**。每页存一条 JSON（OCR 文本、前 5 名候选事件、
        最终选中项）和一张截图，跑完一局就能逐页核对"识别对不对"。

        Args:
            points (list[tuple]): Card centres from `rogue_option_points()`.
            texts (list[str]): Normalized OCR titles, same length as `points`.
            packs (tuple[str]): Packs searched (this map + common).
            disaster_cards (list[int] | None): 1-based slots with crimson Disaster border.
        """
        try:
            if not os.path.exists(EVENT_LOG_DIR):
                os.makedirs(EVENT_LOG_DIR)
            stamp = time.strftime('%H%M%S')
            ranked = self.event_library.candidates(texts, packs, disaster=bool(disaster_cards))
            record = {
                'time': time.strftime('%Y-%m-%d %H:%M:%S'),
                'world': self.config.ChaoszeroRogue_RogueWorld,
                'packs': list(packs or ()),
                # ❗points 是 numpy 标量，`json.dump` 会在这一项直接抛异常，
                # 结果文件只写到一半（14 个记录全是断在 points 后面，
                # texts/candidates 全丢）。必须逐个转 int。
                'points': [[int(v) for v in point] for point in points],
                'texts': texts,
                'disaster_cards': list(disaster_cards or ()),
                'candidates': [
                    {'mean': round(mean, 3), 'id': key, 'name': name, 'pack': pack}
                    for mean, key, name, pack in ranked
                ],
            }
            base = os.path.join(EVENT_LOG_DIR, '%s_%s' % (stamp, len(texts)))
            # 先序列化成字符串再落盘：序列化失败时不会留下半截文件
            # （之前 14 个记录全是断在 points 处的坏 JSON，白跑一局）。
            payload = json.dumps(record, ensure_ascii=False, indent=1)
            with open(base + '.json', 'w', encoding='utf-8') as handle:
                handle.write(payload)
            cv2.imwrite(base + '.png',
                        cv2.cvtColor(self.device.image, cv2.COLOR_RGB2BGR))
            prune_diagnostics(EVENT_LOG_DIR, 'event')
            logger.info('Event page logged to %s.json (%s candidate(s))'
                        % (base, len(ranked)))
        except Exception as error:
            logger.warning('Failed to log the event page: %s' % error)
