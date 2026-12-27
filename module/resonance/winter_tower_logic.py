"""Offline vision, board graph, combat, and decision logic for 雷索纳斯「冬之塔」."""

from collections import OrderedDict, deque
from functools import lru_cache
import math
import re

import cv2
import numpy as np

from module.base.utils import load_image
from module.ocr.ocr import Ocr as CnOcr
from module.resonance import assets
from module.resonance.ocr import ResonanceOcr
from module.resonance.winter_tower_state import floor_layout_fingerprint, layout_matches


# 8x8 dungeon board geometry on 1280x720
BOARD_X0 = 294.0
BOARD_Y0 = 9.0
BOARD_X1 = 986
BOARD_Y1 = 710
TILE_W = 86.5
TILE_H = 87.75
GRID_SIZE = 8

SIDEBAR_ROI = (20, 115, 210, 550)

# Combat button coordinates (1280x720)
COMBAT_SLASH_BOX = (1022, 514, 1106, 556)
COMBAT_BREAK_BOX = (1146, 514, 1230, 556)
COMBAT_MAGIC_BOX = (1022, 572, 1106, 610)
COMBAT_ITEMS_BOX = (1146, 572, 1230, 610)
COMBAT_DEFEND_BOX = (1022, 628, 1106, 668)
COMBAT_DODGE_BOX = (1146, 628, 1230, 668)

# Magic Codex modal layout
MAGIC_CAST_BOX = (1095, 618, 1220, 656)
MAGIC_CLOSE_BOX = (1210, 56, 1238, 86)
MAGIC_CARD_COLS = ((40, 340), (348, 648))
MAGIC_CARD_ROWS = ((172, 246), (254, 326), (334, 406), (414, 486), (494, 566))

# Modal buttons
BOTTOM_DIALOG_TAP_BOX = (560, 595, 720, 650)
TOP_DIALOG_TAP_BOX = (560, 70, 720, 128)
STORY_SKIP_BOX = (1134, 502, 1244, 536)
EQUIP_NEW_BOX = (758, 642, 880, 664)
EQUIP_KEEP_BOX = (918, 642, 1038, 664)
ALTAR_CONFIRM_BOX = (674, 522, 814, 558)
BOSS_WARN_CANCEL_BOX = (590, 392, 730, 428)
LETHAL_CANCEL_BOX = (452, 386, 588, 422)
LETHAL_ITEM_BOX = (608, 386, 744, 422)
COMBAT_ITEM_USE_BOX = (905, 344, 966, 384)
COMBAT_ITEM_LEAVE_BOX = (854, 438, 994, 474)
BAG_ITEMS_BTN_BOX = (216, 374, 268, 398)
BAG_USE_BOXES = ((844, 180, 926, 218), (844, 250, 926, 298))
FORGE_BTN_BOX = (940, 258, 1094, 298)
VORPAL_FORGE_SOUL_TARGET = 2871
SPELL_CARDS = ((148, 175, 466, 545), (480, 175, 798, 545), (812, 175, 1130, 545))
SETTINGS_GEAR_BOX = (1218, 44, 1254, 78)
SETTINGS_RESTART_BOX = (646, 616, 892, 668)
DIFFICULTY_TABS = (
    ('mengmei', (305, 184, 455, 238)),
    ('mizui', (478, 184, 626, 238)),
    ('emeng', (650, 184, 798, 238)),
    ('chiyu', (822, 184, 970, 238)),
)
DIFFICULTY_CANCEL_BOX = (636, 560, 776, 594)
DIFFICULTY_START_BOX = (798, 560, 972, 594)
ENDING_BACK_BOX = (28, 32, 58, 60)
ENDING_RESTART_BOX = (1095, 632, 1228, 665)

# Defense + Basic Attack (防御普攻流) equipment preference tiers
_PROTECTED_BIS_NAMES = ('夜空', '神秘', '终稿', '终焉', '勇剑', '尼禄之盾')
_WEAPON_BUILD_TIERS = (
    ('勇剑', 100),
    ('沃帕尔之剑', 95),
    ('沃柏尔之剑', 95),
    ('沃帕尔', 90),
    ('沃柏尔', 90),
    ('帕尔之', 90),
    ('柏尔之', 90),
    ('汉斯', 78),
    ('机关枪', 78),
    ('飞龙', 75),
    ('恶魔之刃', 72),
    ('猎杀魔兽', 70),
    ('兽锯', 65),
    ('骑士王', 60),
    ('骑士', 55),
    ('打刀', 40),
    ('魔术师', 20),
    ('万象', 20),
    ('法杖', 20),
    ('魔杖', 20),
    ('断剑', 15),
)
_SHIELD_BUILD_TIERS = (
    ('尼禄', 100),
    ('怠惰', 85),
    ('大盾', 85),
    ('莉耶芙', 65),
    ('玩偶', 65),
    ('圆盾', 25),
    ('铁制', 25),
    ('霰弹', 10),
    ('火枪', 10),
    ('铳', 10),
)
_HELMET_BUILD_TIERS = (
    ('夜空', 100),
    ('骑士之盔', 65),
    ('骑士', 60),
    ('不可思议', 30),
    ('巫师', 25),
)
_RING_BUILD_TIERS = (
    ('终稿', 100),
    ('终焉', 100),
    ('黄蜂', 68),
    ('四叶草', 65),
    ('无谋', 5),
)
_FORBIDDEN_GEAR_NAMES = ('无谋', '白熊')

# Lazy-initialized OCR readers
_TEXT_OCR = None
_TEXT_CACHE = OrderedDict()
_DIGIT_OCR = None
_BOARD_TEMPLATES = None


def _get_text_ocr():
    global _TEXT_OCR
    if _TEXT_OCR is None:
        _TEXT_OCR = CnOcr([], lang='cnocr', threshold=128, name='WinterTowerText')
    return _TEXT_OCR


def _get_digit_ocr():
    global _DIGIT_OCR
    if _DIGIT_OCR is None:
        _DIGIT_OCR = ResonanceOcr([], lang='cnocr', threshold=128, alphabet='0123456789/%+', name='WinterTowerDigit')
    return _DIGIT_OCR


def _split_text_lines(box_img, thr=80, min_h=6, max_h=34):
    """Split a bright-on-dark UI box into horizontal `(y1, y2)` text-line slices."""
    if box_img is None or box_img.size == 0:
        return []
    gray = box_img.max(axis=2)
    row_has = (gray > thr).sum(axis=1) >= 4
    lines = []
    in_line = False
    start = 0
    for y, flag in enumerate(row_has):
        if flag and not in_line:
            start = y
            in_line = True
        elif not flag and in_line:
            if min_h <= (y - start) <= max_h:
                lines.append((max(0, start - 2), min(box_img.shape[0], y + 2)))
            in_line = False
    if in_line and min_h <= (len(row_has) - start) <= max_h:
        lines.append((max(0, start - 2), box_img.shape[0]))
    return lines


def _stretch_gray_rgb(crop, floor_val=42.0):
    sg = crop.max(axis=2)
    span = max(40.0, float(sg.max()) - floor_val)
    stretched = np.clip((sg.astype(np.float32) - floor_val) * (255.0 / span), 0, 255).astype(np.uint8)
    return np.stack([stretched, stretched, stretched], axis=2)


def ocr_text_lines(crop, scale=2, stretch=False):
    """Run cnocr on a cropped region (auto-splitting multi-line text) and return clean text."""
    if crop is None or crop.size == 0:
        return ''
    h, w = crop.shape[:2]
    if h < 4 or w < 4:
        return ''
    # Repeated menu rows and encounter hints are identical even across different boards.
    key = None
    if h <= 42:
        key = (crop.shape, scale, stretch, crop.tobytes())
        if key in _TEXT_CACHE:
            _TEXT_CACHE.move_to_end(key)
            return _TEXT_CACHE[key]
    spans = _split_text_lines(crop, thr=78, min_h=6, max_h=36) if h > 42 else [(0, h)]
    imgs = []
    for y1, y2 in spans:
        sub = crop[y1:y2, :]
        if stretch:
            sub = _stretch_gray_rgb(sub)
        if scale > 1:
            sub = cv2.resize(sub, (sub.shape[1] * scale, sub.shape[0] * scale), interpolation=cv2.INTER_CUBIC)
        imgs.append(sub)
    if not imgs:
        return ''
    raw = _get_text_ocr().ocr(imgs, direct_ocr=True)
    if isinstance(raw, list):
        text = ' '.join(str(x).strip() for x in raw if str(x).strip())
    else:
        text = str(raw or '').strip()
    if key is not None and text:
        _TEXT_CACHE[key] = text
        if len(_TEXT_CACHE) > 128:
            _TEXT_CACHE.popitem(last=False)
    return text


def ocr_int(crop, scale=2, stretch=False):
    """Read the first non-negative integer from a bright-on-dark HUD crop."""
    if crop is None or crop.size == 0:
        return None
    h, w = crop.shape[:2]
    if h < 4 or w < 4:
        return None
    sub = _stretch_gray_rgb(crop) if stretch else crop
    if scale > 1:
        sub = cv2.resize(sub, (sub.shape[1] * scale, sub.shape[0] * scale), interpolation=cv2.INTER_CUBIC)
    raw = _get_digit_ocr().ocr([sub], direct_ocr=True)
    text = raw[0] if isinstance(raw, list) and raw else str(raw or '')
    nums = re.findall(r'\d+', text)
    return int(nums[0]) if nums else None


def tile_center(r, c):
    """Return `(x, y)` center pixel of board tile `(r, c)`."""
    return int(round(BOARD_X0 + (c + 0.5) * TILE_W)), int(round(BOARD_Y0 + (r + 0.5) * TILE_H))


def tile_box(r, c, pad=18):
    """Return clickable `(x1, y1, x2, y2)` box inside board tile `(r, c)`."""
    cx, cy = tile_center(r, c)
    half = max(6, int(min(TILE_W, TILE_H) / 2) - pad)
    return (cx - half, cy - half, cx + half, cy + half)


def tile_crop(image, r, c, pad=4):
    """Extract RGB crop of board tile `(r, c)`."""
    x1 = int(round(BOARD_X0 + c * TILE_W)) + pad
    y1 = int(round(BOARD_Y0 + r * TILE_H)) + pad
    x2 = int(round(BOARD_X0 + c * TILE_W)) + 87 - pad
    y2 = int(round(BOARD_Y0 + r * TILE_H)) + 88 - pad
    return image[y1:y2, x1:x2]


_TILE_BOARD_BOUNDS = tuple(
    (
        max(0, int(round(BOARD_Y0 + r * TILE_H)) + 4 - int(BOARD_Y0)),
        min(BOARD_Y1 - int(BOARD_Y0), int(round(BOARD_Y0 + r * TILE_H)) + 84 - int(BOARD_Y0)),
        max(0, int(round(BOARD_X0 + c * TILE_W)) + 4 - int(BOARD_X0)),
        min(BOARD_X1 - int(BOARD_X0), int(round(BOARD_X0 + c * TILE_W)) + 83 - int(BOARD_X0)),
    )
    for r in range(GRID_SIZE) for c in range(GRID_SIZE)
)


def local_board_diff(cur_board, prev_board, cells=()):
    """Compute mean absolute pixel diff restricted to `cells` (ignoring distant flame/boss flicker)."""
    if prev_board is None or cur_board.shape != prev_board.shape:
        return 999.0
    valid = {(r, c) for r, c in cells if 0 <= r < GRID_SIZE and 0 <= c < GRID_SIZE}
    if not valid:
        return float(np.abs(cur_board.astype(np.int16) - prev_board.astype(np.int16)).mean())
    total_abs = 0.0
    total_px = 0
    for r, c in valid:
        y1, y2, x1, x2 = _TILE_BOARD_BOUNDS[r * GRID_SIZE + c]
        diff = np.abs(cur_board[y1:y2, x1:x2].astype(np.int16) - prev_board[y1:y2, x1:x2].astype(np.int16))
        total_abs += float(diff.sum())
        total_px += diff.size
    return total_abs / total_px if total_px else 0.0


def find_winter_tower_tab(image, threshold=0.78):
    """Locate 冬之塔 in the Activity Center left sidebar and return `(cx, cy)` or None."""
    x1, y1, x2, y2 = SIDEBAR_ROI
    roi = image[y1:y2, x1:x2]
    tpl = load_image(assets.TEMPLATE_WINTER_TOWER_TAB.file)
    if roi.shape[0] < tpl.shape[0] or roi.shape[1] < tpl.shape[1]:
        return None
    res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    if max_val < threshold:
        return None
    return int(x1 + max_loc[0] + tpl.shape[1] // 2), int(y1 + max_loc[1] + tpl.shape[0] // 2)


# Each atlas row holds square RGB samples of one kind, padded with black cells.
_TILE_KINDS = (
    'wall', 'door_open', 'door', 'corpse', 'blood', 'chest', 'book', 'key',
    'pickup', 'enemy', 'npc', 'fountain', 'dry_fountain', 'stairs', 'lever',
    'portal_open', 'portal_closed', 'bonfire_lit', 'bonfire_unlit', 'pit', 'altar', 'boss', 'floor',
)
WALKABLE = {'floor', 'player', 'bonfire_lit', 'door_open', 'blood', 'dry_fountain', 'pit'}
INTERACTIVE = {'entity', 'chest', 'book', 'key', 'pickup', 'npc', 'enemy', 'boss', 'door', 'corpse', 'altar'}


def _tile_samples():
    atlas = load_image(assets.TEMPLATE_WT_TILES.file)
    size = atlas.shape[0] // len(_TILE_KINDS)
    rows = atlas.reshape(len(_TILE_KINDS), size, -1, size, 3).transpose(0, 2, 1, 3, 4)
    kinds, cols = np.nonzero(rows.any(axis=(2, 3, 4)))
    refs = rows[kinds, cols].reshape(len(kinds), -1)
    return refs, _normalize_tiles(refs), kinds, size


def _normalize_tiles(tiles):
    centered = tiles.astype(np.float32)
    centered -= centered.mean(axis=1, keepdims=True)
    return centered / np.maximum(np.linalg.norm(centered, axis=1, keepdims=True), 1)


def _match_tiles(tiles, samples):
    if not tiles:
        return
    refs, normalized, kinds, size = samples
    small = np.array([cv2.resize(tile, (size, size), interpolation=cv2.INTER_AREA) for tile in tiles])
    pixels = small.reshape(len(tiles), -1)
    pixels_f32 = pixels.astype(np.float32)
    scores = cv2.gemm(_normalize_tiles(pixels), normalized, 1, None, 0, flags=cv2.GEMM_2_T)
    best_idxs = scores.argmax(axis=1)
    inv_sqrt_n = 1.0 / math.sqrt(pixels.shape[1])
    errors = np.linalg.norm(pixels_f32 - refs[best_idxs].astype(np.float32), axis=1) * inv_sqrt_n

    floor_kind_idx = _TILE_KINDS.index('floor')
    floor_refs = refs[kinds == floor_kind_idx]
    need_floor_idx = []
    if floor_refs.size:
        for i, (idx, err) in enumerate(zip(best_idxs, errors)):
            if kinds[idx] != floor_kind_idx and err > 18:
                need_floor_idx.append(i)
    floor_errs = {}
    if need_floor_idx:
        dist, _ = cv2.batchDistance(
            pixels_f32[need_floor_idx],
            floor_refs.astype(np.float32),
            dtype=cv2.CV_32F,
            normType=cv2.NORM_L2,
            K=1,
        )
        for pos_i, d_val in zip(need_floor_idx, dist[:, 0]):
            floor_errs[pos_i] = float(d_val) * inv_sqrt_n

    for i, (row, idx, err) in enumerate(zip(scores, best_idxs, errors)):
        kind = _TILE_KINDS[kinds[idx]]
        error = float(err)
        if kind == 'floor':
            yield kind if error < 10 else None
            continue
        if i in floor_errs:
            floor_err = floor_errs[i]
            if floor_err < 9:
                yield 'floor'
                continue
            if kind == 'wall' and floor_err < 14 and floor_err * 1.5 < error:
                yield None
                continue
        if kind == 'wall':
            yield kind if row[idx] >= 0.70 and error < 32 else None
        else:
            yield kind if row[idx] >= 0.65 and error < 42 else None


def load_board_templates():
    """Load and cache tile templates used for 8x8 dungeon board classification."""
    global _BOARD_TEMPLATES
    if _BOARD_TEMPLATES is None:
        grimm_right = load_image(assets.TEMPLATE_WT_GRIMM_RIGHT.file)
        _BOARD_TEMPLATES = {
            'samples': _tile_samples(),
            'grimm': [
                load_image(assets.TEMPLATE_WT_GRIMM_BACK.file),
                load_image(assets.TEMPLATE_WT_GRIMM_FRONT.file),
                grimm_right,
                cv2.flip(grimm_right, 1),
                load_image(assets.TEMPLATE_WT_GRIMM_UP.file),
                load_image(assets.TEMPLATE_WT_GRIMM_SOUTH.file),
            ],
            'stairs': load_image(assets.TEMPLATE_WT_STAIRS.file),
            'portal_open': [
                load_image(assets.TEMPLATE_WT_PORTAL_BLUE.file),
                load_image(assets.TEMPLATE_WT_PORTAL_BOSS.file),
                load_image(assets.TEMPLATE_WT_PORTAL_BOSS2.file),
            ],
            'portal_closed': load_image(assets.TEMPLATE_WT_PORTAL_CLOSED.file),
            'lever': [
                load_image(assets.TEMPLATE_WT_LEVER_L.file),
                load_image(assets.TEMPLATE_WT_LEVER_R.file),
            ],
            'bonfire_lit': load_image(assets.TEMPLATE_WT_BONFIRE_LIT.file),
            'bonfire_unlit': load_image(assets.TEMPLATE_WT_BONFIRE_UNLIT.file),
        }
    return _BOARD_TEMPLATES


def _tile_sim(crop, tpl):
    resized = cv2.resize(crop, (tpl.shape[1], tpl.shape[0]))
    return float(cv2.matchTemplate(resized, tpl, cv2.TM_CCOEFF_NORMED)[0, 0])


def _is_crimson_web_floor(full):
    """Detect Depth 21-27 dark crimson / violet-veined cavern floor tiles."""
    tf = full.astype(np.int16)
    rv, gv, bv = tf[:, :, 0], tf[:, :, 1], tf[:, :, 2]
    gray = tf.mean(axis=2).astype(np.float32)
    std = float(tf.std())
    grad = float(np.abs(np.diff(gray, axis=1)).mean() + np.abs(np.diff(gray, axis=0)).mean())
    mask = np.ones(tf.shape[:2], dtype=bool)
    mask[14:-14, 14:-14] = False
    rc_diff = float(np.abs(tf[14:-14, 14:-14].mean(axis=(0, 1)) - tf[mask].mean(axis=0)).max())
    warm_red = float(((rv - gv >= 12) & (rv - bv >= 5) & (rv <= 135) & (gv <= 65)).mean())
    violet_web = float(((rv - gv >= 6) & (bv - gv >= 4) & (rv <= 125) & (gv <= 55) & (bv <= 105)).mean())
    return (
        (warm_red >= 0.60 or (violet_web >= 0.50 and std <= 18.0 and rc_diff <= 12.0))
        and float(gv.mean()) <= 26.5
        and float(bv.mean()) <= 42.0
        and grad <= 7.2
        and std <= 23.0
        and rc_diff <= 14.5
    )


def _is_crimson_open_door(full):
    """Detect Depth 21-27 open doors (crimson/violet-web center flanked by high-contrast iron doorframes)."""
    tf = full.astype(np.int16)
    for ctr, side_a, side_b, axis in (
        (tf[12:-12, 22:-22], tf[10:-10, :18], tf[10:-10, -18:], 1),
        (tf[22:-22, 12:-12], tf[:18, 10:-10], tf[-18:, 10:-10], 0),
    ):
        cr, cg, cb = ctr[:, :, 0], ctr[:, :, 1], ctr[:, :, 2]
        c_red = float(((cr - cg >= 12) & (cr - cb >= 5) & (cr <= 135) & (cg <= 65)).mean())
        c_web = float(((cr - cg >= 6) & (cb - cg >= 4) & (cr <= 125) & (cg <= 55) & (cb <= 105)).mean())
        c_gray = ctr.mean(axis=2).astype(np.float32)
        c_grad = float(np.abs(np.diff(c_gray, axis=1)).mean() + np.abs(np.diff(c_gray, axis=0)).mean())
        ga = float(np.abs(np.diff(side_a.mean(axis=2), axis=axis)).mean())
        gb = float(np.abs(np.diff(side_b.mean(axis=2), axis=axis)).mean())
        if (c_red >= 0.70 or c_web >= 0.55) and float(cg.mean()) <= 28.0 and c_grad <= 7.8 and ga >= 10.0 and gb >= 10.0:
            return True
    return False


def _tile_wall_or_floor(full, crimson_biome=False, crimson_floor=None):
    """Classify a non-special board tile into `'wall'`, `'floor'`, or `'entity'` across all biomes."""
    tf = full.astype(np.int16)
    rv, gv, bv = tf[:, :, 0], tf[:, :, 1], tf[:, :, 2]
    gray = tf.mean(axis=2).astype(np.float32)
    std = float(tf.std())
    grad = float(np.abs(np.diff(gray, axis=1)).mean() + np.abs(np.diff(gray, axis=0)).mean())

    mask = np.ones(tf.shape[:2], dtype=bool)
    mask[14:-14, 14:-14] = False
    ring_m = tf[mask].mean(axis=0)
    ctr = tf[14:-14, 14:-14]
    ctr_m = ctr.mean(axis=(0, 1))
    rc_diff = float(np.abs(ctr_m - ring_m).max())

    # 1. Tan sandstone bricks (Depth 1-5; never present in Crimson Web Cavern where candle glow has warm tan hues)
    tan = (
        (rv - bv >= 12) & (rv >= 55) & (rv <= 210)
        & (gv >= 45) & (gv <= 185) & (rv - gv <= 38) & (gv - bv >= 5)
    )
    dark_wall = (
        (rv >= 35) & (rv <= 105) & (gv >= 28) & (gv <= 90)
        & (bv >= 25) & (bv <= 75) & (rv >= bv)
    )
    if (not crimson_biome) and float(tan.mean()) >= 0.32 and float((tan | dark_wall).mean()) >= 0.54 and rc_diff < 32.0:
        return 'wall'

    # 2. Gray stone bricks (Depth 6-10)
    gray_stone = (
        (rv >= 64) & (rv <= 165) & (gv >= 64) & (gv <= 165) & (bv >= 72) & (bv <= 178)
        & (np.abs(rv - gv) <= 18) & (bv - rv >= -4) & (bv - rv <= 26)
    )
    if float(gray_stone.mean()) >= 0.45 and float(ring_m.mean()) >= 44.0 and grad >= 4.0 and 14.0 <= std < 40.0 and rc_diff < 38.0:
        return 'wall'

    # 3. Teal stone bricks (Depth 16-20)
    teal_stone = (
        (rv >= 36) & (rv <= 115) & (gv >= 52) & (gv <= 135) & (bv >= 66) & (bv <= 155)
        & (bv >= gv) & (gv >= rv + 4) & (bv - rv >= 14)
    )
    if float(teal_stone.mean()) >= 0.45 and float(ring_m[2]) >= 66.0 and grad >= 4.8 and std < 35.0 and rc_diff < 26.0:
        return 'wall'

    # 4. Dark crimson cavern craggy rock (Depth 21-25)
    rock = (
        (rv >= 46) & (rv <= 125) & (gv >= 26) & (gv <= 88) & (bv >= 40) & (bv <= 120)
        & (rv - gv >= 8) & (bv - gv >= 6) & (np.abs(rv - bv) <= 28)
    )
    if crimson_biome and float(rock.mean()) >= 0.44 and 7.0 <= grad <= 12.2 and std < 34.0 and rc_diff < 22.0 and float(ctr.std()) <= 28.0:
        return 'wall'

    # 4b. Green Library bookshelves (Depth 11-15: dense horizontal shelves & colorful spines filling center too)
    if (not crimson_biome) and grad >= 7.5 and 13.0 <= std < 28.0 and float(ctr.std()) >= 13.0 and rc_diff < 12.0 and ctr_m[0] >= ctr_m[1] + 5.0 and ctr_m[1] < ctr_m[2] and ctr_m[0] < 95.0:
        return 'wall'

    # 4c. Crimson Web Cavern biome (Depth 21-27): open doors & craggy dark rock / blue-slate bone walls (before slate floor!)
    if crimson_biome:
        if _is_crimson_open_door(full):
            return 'door_open'
        slate_bone = float(((bv >= gv + 4) & (gv >= rv + 2) & (bv <= 120) & (rv <= 75)).mean())
        if slate_bone >= 0.55 and 14.0 <= std <= 24.5 and 7.0 <= grad <= 13.5 and rc_diff < 14.0:
            return 'wall'
        cool_rock = float(((bv >= rv + 2) & (rv >= 25) & (bv <= 155) & (np.abs(rv - gv) <= 18)).mean())
        if 18.0 <= std <= 27.5 and grad >= 7.0 and rc_diff < 22.0 and float(ctr_m.mean()) >= 28.0:
            if cool_rock >= 0.52 or (float(gv.mean()) >= 36.0 and float(bv.mean()) >= 48.0 and float(rv.mean()) >= 55.0):
                return 'wall'
        # Craggy crimson-biome stone walls whose outer ring catches candle glow or crimson web vines:
        # center interior stays cool/neutral stone (`c_stone >= 0.70`) with rock texture (`grad <= 13.0`) and no bright sprite highlights.
        c_stone = float((
            (ctr[:, :, 2] >= ctr[:, :, 0] - 4)
            & (ctr[:, :, 2] >= ctr[:, :, 1] - 2)
            & (ctr[:, :, 0] >= 22)
            & (ctr[:, :, 2] <= 155)
            & (np.abs(ctr[:, :, 0] - ctr[:, :, 1]) <= 18)
        ).mean())
        bright = float((tf.max(axis=2) > 165).mean())
        if (
            c_stone >= 0.70
            and bright < 0.02
            and 18.0 <= std <= 31.0
            and 7.0 <= grad <= 13.0
            and rc_diff < 22.0
            and float(ctr_m.mean()) >= 45.0
        ):
            return 'wall'

    # 5. Floors: slate/blood (Depth 1-10, 16-20), green library (11-15), crimson web (21-25), uniform hall (26-27)
    cr, cg, cb = ctr[:, :, 0], ctr[:, :, 1], ctr[:, :, 2]
    c_slate = (
        (cr >= 16) & (cr <= 82) & (cg >= 18) & (cg <= 84)
        & (cb >= 24) & (cb <= 100) & (np.abs(cr - cb) <= 26)
    )
    c_blood = (cr >= 36) & (cr <= 230) & (cg <= 72) & (cb <= 88) & (cr - cg >= 16) & (cr >= cb)
    if float((~(c_slate | c_blood)).mean()) < 0.045:
        return 'floor'
    # Smooth blue/indigo portal-lit slate floor directly adjacent to open portals (Depth 5/13/16/18/20).
    if grad <= 3.5 and rc_diff <= 6.0:
        c_glow = (
            (cr >= 16) & (cr <= 96) & (cg >= 18) & (cg <= 96)
            & (cb >= 24) & (cb <= 122) & ((cb - cr) >= -22) & ((cb - cr) <= 52)
        )
        if float((~c_glow).mean()) < 0.045:
            return 'floor'
    if std < 18.0 and grad < 3.0 and rc_diff < 10.0 and (ctr_m[1] > ctr_m[0] + 6) and (ctr_m[1] > ctr_m[2] + 4):
        return 'floor'
    c_green_carpet = (gv >= 45) & (gv <= 128) & (gv > rv + 4) & (gv >= bv - 4)
    # Teleport sparks raise the gradient on otherwise plain carpet.
    if float(c_green_carpet.mean()) >= 0.60 and std < 18 and rc_diff < 12:
        return 'floor'
    if float(c_green_carpet.mean()) >= 0.48 and grad < 4.8 and rc_diff < 16.0:
        return 'floor'
    c_crimson = (cr >= 18) & (cr <= 82) & (cg <= 24) & (cb >= 8) & (cb <= 48) & (cr - cg >= 12)
    if float(c_crimson.mean()) >= 0.80 and std < 24.0 and rc_diff < 12.0:
        return 'floor'
    if crimson_biome and (crimson_floor if crimson_floor is not None else _is_crimson_web_floor(full)):
        return 'floor'

    if (std < 14.0 and grad < 2.2 and rc_diff < 6.5) or (std < 13.0 and grad < 3.4 and rc_diff < 5.0):
        return 'floor'
    return 'entity'


_PLAYER_POS_UNSET = object()


def find_player_pos(image, templates=None, tiles=None):
    """Locate Grimm's `(row, col)` on the 8x8 board via cape/helmet prefilter and template score."""
    tpls = templates if templates is not None else load_board_templates()
    if tiles is None:
        tiles = [tile_crop(image, r, c) for r in range(GRID_SIZE) for c in range(GRID_SIZE)]
    best_pos = None
    best_score = -1.0
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            full = tiles[r * GRID_SIZE + c]
            crop = full[6:-6, 6:-6]
            c16 = crop.astype(np.int16)
            # Grimm's cobalt blue cape + silver knight helmet prevent false hits on yellow/red wisps
            blue = float(((c16[:, :, 2] > 90) & (c16[:, :, 2] - c16[:, :, 0] > 18) & (c16[:, :, 2] - c16[:, :, 1] > 5)).mean())
            silver = float(((c16[:, :, 0] > 140) & (c16[:, :, 1] > 145) & (c16[:, :, 2] > 155)).mean())
            if blue < 0.08 or silver < 0.17:
                continue
            # Strip 6px template border and match shift-tolerantly inside the full tile so idle bobbing
            # and the bright selection bracket never drop real Grimm below white humanoid enemies.
            score = max(
                float(cv2.matchTemplate(full, t[6:-6, 6:-6], cv2.TM_CCOEFF_NORMED).max())
                for t in tpls['grimm']
            )
            if score > best_score:
                best_score = score
                best_pos = (r, c)
    return best_pos if best_score > 0.55 else None


def _classify_non_player_tile(full, kind, crimson_biome, tpls, crimson_floor=None):
    inner = full[6:-6, 6:-6]
    if kind == 'floor' and _tile_wall_or_floor(full, crimson_biome=crimson_biome, crimson_floor=crimson_floor) == 'wall':
        kind = 'wall'
    if kind == 'bonfire_lit':
        i16 = inner.astype(np.int16)
        fire_frac = float(((i16[:, :, 0] > 180) & (i16[:, :, 1] > 85) & (i16[:, :, 2] < 95) & (i16[:, :, 0] - i16[:, :, 2] > 100)).mean())
        if fire_frac < 0.025:
            kind = None
    if kind is not None and kind not in ('portal_open', 'portal_closed'):
        return kind

    if _tile_sim(inner, tpls['stairs']) > 0.62:
        return 'stairs'
    closed_sim = _tile_sim(full, tpls['portal_closed'])
    if closed_sim > 0.62 and kind != 'portal_open':
        return 'portal_closed'
    open_sims = [_tile_sim(full, t) for t in tpls['portal_open']]
    p_ctr = full[14:-14, 14:-14].astype(np.int16)
    b_vortex = float(((p_ctr[:, :, 2] > 120) & (p_ctr[:, :, 2] - p_ctr[:, :, 0] > 45) & (p_ctr[:, :, 1] < 135)).mean())
    p_vortex = float(((p_ctr[:, :, 0] > 105) & (p_ctr[:, :, 2] > 105) & (p_ctr[:, :, 1] < 95)).mean())
    has_glow = b_vortex >= 0.06 or p_vortex >= 0.018 or float((p_ctr.max(axis=2) > 150).mean()) >= 0.04
    if has_glow and (
        kind == 'portal_open'
        or max(open_sims) > 0.44
        or (open_sims[0] > 0.20 and b_vortex >= 0.10)
        or (max(open_sims) > 0.16 and b_vortex >= 0.14)
        or (max(open_sims) > 0.15 and p_vortex >= 0.025)
    ):
        return 'portal_open'
    if kind in ('portal_open', 'portal_closed') or (not has_glow and max(open_sims) > 0.44):
        return 'portal_closed'
    if max(_tile_sim(inner, t) for t in tpls['lever']) > 0.58:
        return 'lever'
    lit_sim = _tile_sim(inner, tpls['bonfire_lit'])
    unlit_sim = _tile_sim(inner, tpls['bonfire_unlit'])
    if lit_sim > 0.58 or unlit_sim > 0.66:
        return 'bonfire_lit' if lit_sim >= unlit_sim else 'bonfire_unlit'
    return _tile_wall_or_floor(full, crimson_biome=crimson_biome, crimson_floor=crimson_floor)


def _dedup_stairs(grid, image, tpls, crimson_biome):
    """A floor has at most one real `stairs` tile; demote extra false-positive stairs (e.g. dark bloodstains)."""
    stairs_pts = [(r, c) for r in range(GRID_SIZE) for c in range(GRID_SIZE) if grid[r][c] == 'stairs']
    if len(stairs_pts) <= 1:
        return
    samples = tpls.get('samples')
    stairs_refs = stairs_norm = None
    size = 0
    if samples is not None:
        refs, normalized, kinds, size = samples
        mask = kinds == _TILE_KINDS.index('stairs')
        if mask.any():
            stairs_refs = refs[mask].astype(np.float32)
            stairs_norm = normalized[mask]
    scored = []
    for r, c in stairs_pts:
        full = tile_crop(image, r, c)
        inner = full[12:-12, 12:-12]
        sim = _tile_sim(inner, tpls['stairs'])
        if stairs_norm is not None:
            sm = cv2.resize(full, (size, size), interpolation=cv2.INTER_AREA).reshape(1, -1)
            sc = cv2.gemm(_normalize_tiles(sm), stairs_norm, 1, None, 0, flags=cv2.GEMM_2_T)[0]
            errs = np.linalg.norm(sm.astype(np.float32) - stairs_refs, axis=1) / math.sqrt(sm.shape[1])
            valid = sc[errs < 42]
            if valid.size:
                sim = max(sim, float(valid.max()))
        scored.append((sim, r, c, full))
    scored.sort(reverse=True)
    for _, r, c, full in scored[1:]:
        grid[r][c] = _tile_wall_or_floor(full, crimson_biome=crimson_biome)


def classify_board(image, templates=None, player_pos=_PLAYER_POS_UNSET, prev_scan=None):
    """Read the fixed 8x8 board, leaving unmatched objects for guarded inspection.

    When `prev_scan` holds a trusted same-floor board snapshot/grid, re-classifies only
    changed cells plus old/new player and forced interaction cells (falling back to a full
    64-tile scan if >20 tiles changed).
    """
    tpls = templates if templates is not None else load_board_templates()
    cur_board = image[int(BOARD_Y0):BOARD_Y1, int(BOARD_X0):BOARD_X1]
    if (
        isinstance(prev_scan, dict)
        and prev_scan.get('board') is not None
        and prev_scan.get('grid') is not None
        and prev_scan.get('crimson_biome') is not None
        and prev_scan['board'].shape == cur_board.shape
    ):
        if player_pos is _PLAYER_POS_UNSET:
            player_pos = find_player_pos(image, templates=tpls)
        prev_board = prev_scan['board']
        prev_grid = prev_scan['grid']
        dirty = set()
        for p in (prev_scan.get('player_pos'), player_pos):
            if p is not None and 0 <= p[0] < GRID_SIZE and 0 <= p[1] < GRID_SIZE:
                dirty.add(p)
        for p in prev_scan.get('force_cells') or ():
            if p is not None and 0 <= p[0] < GRID_SIZE and 0 <= p[1] < GRID_SIZE:
                dirty.add(p)
        abs_diff = np.abs(cur_board.astype(np.int16) - prev_board.astype(np.int16))
        for r in range(GRID_SIZE):
            for c in range(GRID_SIZE):
                if prev_grid[r][c] == 'player':
                    dirty.add((r, c))
                elif (r, c) not in dirty:
                    y1, y2, x1, x2 = _TILE_BOARD_BOUNDS[r * GRID_SIZE + c]
                    if float(abs_diff[y1:y2, x1:x2].mean()) >= 1.5:
                        dirty.add((r, c))
        if len(dirty) <= 20:
            dirty_list = sorted(dirty - ({player_pos} if player_pos is not None else set()))
            dirty_tiles = [tile_crop(image, r, c) for r, c in dirty_list]
            dirty_matches = list(_match_tiles(dirty_tiles, tpls['samples'])) if dirty_tiles else []
            crimson_biome = bool(prev_scan['crimson_biome'])
            grid = [list(row) for row in prev_grid]
            for (r, c), full, kind in zip(dirty_list, dirty_tiles, dirty_matches):
                grid[r][c] = _classify_non_player_tile(full, kind, crimson_biome, tpls)
            if player_pos is not None:
                grid[player_pos[0]][player_pos[1]] = 'player'
            _dedup_stairs(grid, image, tpls, crimson_biome)
            prev_scan['board'] = cur_board.copy()
            prev_scan['grid'] = [list(row) for row in grid]
            prev_scan['player_pos'] = player_pos
            prev_scan['incremental'] = True
            prev_scan['dirty_count'] = len(dirty_list)
            return grid, player_pos

    tiles = [tile_crop(image, r, c) for r in range(GRID_SIZE) for c in range(GRID_SIZE)]
    matches = list(_match_tiles(tiles, tpls['samples']))
    crimson_cache = {}
    crimson_hits = 0
    for i, t in enumerate(tiles):
        is_cw = _is_crimson_web_floor(t)
        crimson_cache[i] = is_cw
        if is_cw:
            crimson_hits += 1
            if crimson_hits >= 6:
                break
    crimson_biome = crimson_hits >= 6

    if player_pos is _PLAYER_POS_UNSET:
        player_pos = find_player_pos(image, templates=tpls, tiles=tiles)

    grid = []
    for r in range(GRID_SIZE):
        row = []
        for c in range(GRID_SIZE):
            if (r, c) == player_pos:
                row.append('player')
                continue
            tile_idx = r * GRID_SIZE + c
            row.append(_classify_non_player_tile(
                tiles[tile_idx], matches[tile_idx], crimson_biome, tpls,
                crimson_floor=crimson_cache.get(tile_idx),
            ))
        grid.append(row)
    _dedup_stairs(grid, image, tpls, crimson_biome)
    if isinstance(prev_scan, dict):
        prev_scan['board'] = cur_board.copy()
        prev_scan['grid'] = [list(row) for row in grid]
        prev_scan['player_pos'] = player_pos
        prev_scan['crimson_biome'] = crimson_biome
        prev_scan['incremental'] = False
        prev_scan['dirty_count'] = GRID_SIZE * GRID_SIZE
    return grid, player_pos


def is_blood_tile(tile):
    """Return True if `tile` visually looks like a dark red blood decal (never a bright monster sprite)."""
    t = tile.astype(np.int16)
    rv, gv, bv = t[:, :, 0], t[:, :, 1], t[:, :, 2]
    blood_px = float(((rv > gv + 20) & (rv > bv + 12) & (rv >= 65) & (gv <= 75)).mean())
    nonred = float((((gv > 110) | (bv > 115)) & (rv - gv < 25)).mean())
    return blood_px >= 0.08 and nonred < 0.05 and float(t.std()) < 32.0 and float(t.mean()) < 72.0


def has_blood_spirit(tile):
    """Detect the small black-hooded, white-eyed spirit/bug hovering over an uninvestigated `有字的血痕`."""
    t = tile.astype(np.int16)
    gray = t.mean(axis=2)
    h, w = gray.shape
    ys, xs = np.where((t[:, :, 0] > 125) & (t[:, :, 1] > 115) & (t[:, :, 2] > 125))
    hits = 0
    for y, x in zip(ys, xs):
        y1, y2 = max(0, int(y) - 6), min(h, int(y) + 7)
        x1, x2 = max(0, int(x) - 6), min(w, int(x) + 7)
        if int((gray[y1:y2, x1:x2] < 35).sum()) >= 28:
            hits += 1
            if hits >= 2:
                return True
    return False


def _can_walk(kind, pos, extra_walk):
    return kind in WALKABLE or (pos in extra_walk and kind in ('corpse', 'chest', 'entity', 'fountain', 'pickup', 'book'))


def find_reachable(grid, start, extra_walkable=None, extra_blocked=None):
    """Run 4-neighbor BFS from `start` on the 8x8 grid.

    Returns `(walk_dist, touch_dist)`:
      - `walk_dist`: dict of `(r, c) -> steps` for tiles Grimm can stand on.
      - `touch_dist`: dict of `(r, c) -> steps` for tiles Grimm can reach or stand adjacent to.
    """
    if start is None:
        return {}, {}
    extra_walk = set(extra_walkable or ())
    extra_blk = set(extra_blocked or ())

    walk_dist = {start: 0}
    touch_dist = {start: 0}
    q = deque([start])
    while q:
        r, c = q.popleft()
        d = walk_dist[(r, c)]
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if not (0 <= nr < GRID_SIZE and 0 <= nc < GRID_SIZE):
                continue
            pos = (nr, nc)
            kind = grid[nr][nc]
            if pos in extra_blk or kind == 'wall':
                continue
            if pos not in touch_dist or d + 1 < touch_dist[pos]:
                touch_dist[pos] = d + 1
            if pos not in walk_dist and _can_walk(kind, pos, extra_walk):
                walk_dist[pos] = d + 1
                q.append(pos)
    return walk_dist, touch_dist


_PIXEL_DIGIT_MAP = str.maketrans({
    'S': '5', 's': '5', 'O': '0', 'o': '0', 'I': '1', 'l': '1', 'Z': '2', 'B': '8',
})
_SOFT_INTERACTIVE = {'entity', 'enemy', 'boss', 'pickup', 'chest', 'book', 'key', 'corpse', 'npc', 'altar'}


def _find_bag_use_boxes(image):
    """Detect both enabled (pink) and disabled/greyed-out (full-HP) `使用` buttons in `装备与道具 -> 道具`.

    Returns list of `(box, enabled)` tuples where `box = (x1, y1, x2, y2)`.
    """
    band = image[160:640, 836:934].astype(np.int16)
    outside = image[160:640, 760:830].astype(np.int16)
    pink = (band[:, :, 0] > 125) & ((band[:, :, 0] - band[:, :, 1]) > 42) & (band[:, :, 2] > 65)
    border = (band[:, :, 0] > 80) & ((band[:, :, 0] - band[:, :, 1]) > 12) & (band[:, :, 2] > 60)
    not_divider = (outside.mean(axis=2) > 55).sum(axis=1) < 20
    ys = np.where((border.sum(axis=1) >= 42) & not_divider)[0]
    boxes = []
    i = 0
    while i < len(ys):
        y1 = int(ys[i])
        j = i + 1
        while j < len(ys) and int(ys[j]) - y1 <= 54:
            j += 1
        y2 = int(ys[j - 1])
        if 26 <= (y2 - y1) <= 54:
            enabled = bool((pink[y1:y2 + 1].sum(axis=1) >= 40).any())
            boxes.append(((844, 160 + y1, 926, 160 + y2), enabled))
            i = j
        else:
            i += 1
    return boxes


def _read_bag_item_qty(name_crop):
    """Read `×NN` count via dedicated digit OCR after the rightmost word gap (`星屑泉水 x29` / `星屑泉水·大 x4`)."""
    col = (name_crop.max(axis=2) > 100).sum(axis=0) > 0
    segs = []
    s = None
    for idx, flag in enumerate(col):
        if flag and s is None:
            s = idx
        elif not flag and s is not None:
            segs.append((s, idx))
            s = None
    if s is not None:
        segs.append((s, len(col)))
    for k in range(len(segs) - 2, -1, -1):
        if segs[k + 1][0] - segs[k][1] >= 6:
            d_x1 = max(0, (segs[k + 2][0] - 2) if (k + 2) < len(segs) else (segs[k + 1][0] + 12))
            d_x2 = min(name_crop.shape[1], max(d_x1 + 20, segs[-1][1] + 4))
            val = ocr_int(name_crop[:, d_x1:d_x2], scale=2, stretch=True)
            return val if (val is not None and 0 < val <= 99) else None
    return None


def read_bag_heal(image, prefer_large=False):
    """Return a verified clickable healing button and effective 30%-heal potion units (`星屑泉水`=1, `星屑泉水·大`=2).

    At 100% HP potion `使用` buttons turn muted grey; we still count their stock into `total_units`
    so pre-boss bag checks (`check_bag`) see the true potion inventory without clicking disabled buttons.
    """
    detected = _find_bag_use_boxes(image)
    entries = detected if detected else [(box, True) for box in BAG_USE_BOXES]
    small_box = None
    large_box = None
    total_units = 0
    for box, enabled in entries:
        _, y1, _, y2 = box
        cy = (y1 + y2) // 2
        row_band = image[max(0, cy - 32):min(720, cy + 3), 385:610]
        item = ocr_text_lines(row_band[:, :200], scale=3, stretch=True)
        is_heal = any(k in item for k in ('星屑泉水', '屑泉水', '星泉水', '泉水'))
        if not is_heal:
            continue
        if '使用' not in ocr_text_lines(image[max(0, cy - 15):min(720, cy + 18), 851:917], scale=3, stretch=True):
            continue
        is_large = any(k in item for k in ('大', '六', '·'))
        m = re.search(r'[×xX]\s*([0-9SsOoIlZzBb]+)', item)
        text_qty = int(m.group(1).translate(_PIXEL_DIGIT_MAP)) if m else 0
        if text_qty > 99:
            text_qty = 0
        digit_qty = _read_bag_item_qty(row_band)
        qty = digit_qty if digit_qty is not None else text_qty
        total_units += qty * (2 if is_large else 1)
        if enabled:
            if is_large and large_box is None:
                large_box = box
            elif (not is_large) and small_box is None:
                small_box = box
        if not detected:
            break
    chosen = (large_box or small_box) if prefer_large else (small_box or large_box)
    return chosen, total_units


def key_requirement(text):
    text = re.sub(r'\s+', '', text)
    for name, labels in (('bronze', ('古铜', '铜钥')), ('blood', ('染血', '血钥')),
                         ('master', ('万能', '能钥', '万钥')), ('rabbit', ('白兔', '兔钥'))):
        if any(k in text for k in labels):
            count = re.search(r'(?:钥匙?|[×xX])(\d+)', text)
            return name, max(1, int(count.group(1))) if count else 1
    return None, 1


def is_locked_chest_encounter(top_text, enc_text='', tile_kind=None):
    """Return True when a locked interactable is a pass-through chest (`封印宝箱`) rather than a blocking door."""
    combined = f'{top_text or ""} {enc_text or ""}'
    if any(k in combined for k in ('之门', '开门', '门')):
        return False
    return (
        any(k in combined for k in ('宝箱', '箱盖', '木箱'))
        or tile_kind in ('chest', 'book')
    )


def refresh_locks(floor, keys):
    """Retry only doors/chests whose requirement can now be met, even after a floor detour."""
    previous = floor['last_keys']
    gained = {k for k, n in keys.items() if n is not None and n > previous.get(k, 0)}
    previous.update((k, n) for k, n in keys.items() if n is not None)
    reopened = set()
    for pos in floor['locked_doors']:
        key, count = floor['lock_keys'].get(pos, (None, 1))
        if (key is None and gained) or (key in gained and keys[key] >= count):
            reopened.add(pos)
            floor['lock_keys'].pop(pos, None)
            floor['attempts'].pop(pos, None)
            floor['done'].discard(pos)
            floor['skipped'].discard(pos)
    if reopened:
        floor['locked_doors'].difference_update(reopened)
        floor.get('locked_chests', set()).difference_update(reopened)
        for move in list(floor['taps']):
            if move[1] in reopened:
                del floor['taps'][move]
    return reopened


def fountain_price(option):
    match = re.search(r'泉水\D*(\d+)\s*魂', option)
    return int(match.group(1)) if match and match.group(1) in ('20', '40') else None


def fountain_usable(floor, pos, hud, force_heal=False):
    """Return True when a remembered fountain merits visiting given leave reason, HP, and souls."""
    if pos in floor.get('done', set()):
        return False
    soul = hud.get('soul') or 0
    hp_ratio = hud.get('hp_ratio', 1.0)
    price = floor.get('fountain_prices', {}).get(pos, 20)
    if price and soul < price:
        return False
    rec = floor.get('fountain_leaves', {}).get(pos)
    if not rec:
        return True
    reason = rec.get('reason')
    if reason == 'unreadable':
        return rec.get('checks', 0) < 2
    req = rec.get('price') or price or 20
    if reason == 'no_soul':
        return soul >= req
    if reason == 'hp_full':
        return soul >= req and hp_ratio < (1.0 if force_heal else 0.85)
    return True


def update_floor_tiles(floor, grid, player):
    """Keep the tile under Grimm and confirm structural object changes on two settled frames."""
    tiles = floor['tiles']
    visible = {(r, c): kind for r, row in enumerate(grid) for c, kind in enumerate(row)
               if (r, c) != player}
    # Ignore pure idle-animation flickers between soft interactive labels (e.g. enemy <-> entity <-> chest)
    # and torch-flicker wall <-> entity oscillations so animated floors never stall or wipe skipped walls.
    # Never suppress a real loot drop (`entity/chest/corpse/book -> pickup/key`) on an already-inspected tile.
    changes = {
        p: kind for p, kind in visible.items()
        if p in tiles and tiles[p] != kind
        and not (
            tiles[p] in _SOFT_INTERACTIVE and kind in _SOFT_INTERACTIVE
            and not (
                kind in ('pickup', 'key')
                and tiles[p] in ('entity', 'chest', 'corpse', 'book')
                and (p in floor['done'] or p in floor['skipped'])
            )
        )
        and not ({tiles[p], kind} == {'wall', 'entity'})
        and not ({tiles[p], kind} == {'door', 'entity'})
        and not ({tiles[p], kind} == {'fountain', 'entity'})
        and not ({tiles[p], kind} == {'lever', 'entity'})
        and not (tiles[p] in ('floor', 'door_open') and kind == 'entity')
    }
    if changes and changes != floor['changes'] and floor.get('settle_waits', 0) < 2:
        floor['changes'] = changes
        floor['settle_waits'] = floor.get('settle_waits', 0) + 1
        return False
    floor['changes'] = {}
    floor['settle_waits'] = 0
    for pos, kind in changes.items():
        for key in ('done', 'skipped', 'stairs', 'portals', 'fountains', 'walls', 'locked_doors', 'locked_chests', 'walkable'):
            if key in floor:
                floor[key].discard(pos)
        if 'blood_events' in floor:
            floor['blood_events'].discard(pos)
        floor['attempts'].pop(pos, None)
        floor['lock_keys'].pop(pos, None)
        floor['fountain_prices'].pop(pos, None)
        if 'fountain_leaves' in floor:
            floor['fountain_leaves'].pop(pos, None)
        floor['deferred_enemies'].pop(pos, None)
        if kind in WALKABLE or kind == 'portal_open':
            for move in list(floor['taps']):
                if move[1] == pos:
                    del floor['taps'][move]
    for pos, kind in visible.items():
        if pos not in tiles or pos in changes or tiles[pos] == 'entity':
            tiles[pos] = kind
        # Keep confirmed wall/fountain tiles sticky against brief torch/water sparkle flickers
        if tiles.get(pos) == 'wall' and kind == 'entity':
            floor['walls'].add(pos)
        elif tiles.get(pos) == 'fountain' and kind == 'entity':
            floor['fountains'].add(pos)
    floor['walkable'].add(player)
    floor['stairs'].discard(player)
    for pos, kind in visible.items():
        if kind == 'stairs':
            floor['stairs'].add(pos)
        elif kind == 'fountain':
            floor['fountains'].add(pos)
        elif kind == 'dry_fountain':
            floor['fountains'].discard(pos)
        if kind in ('wall', 'enemy', 'boss', 'door', 'npc', 'stairs', 'portal_closed', 'portal_open'):
            floor['walkable'].discard(pos)
        if kind in ('enemy', 'boss') and pos not in floor['walls']:
            # Living enemies still standing on the board are never `done` (walled endgame traps stay skipped).
            floor['done'].discard(pos)
        if kind in WALKABLE:
            floor['walls'].discard(pos)
    return True


def learn_crossing(grid, start, end, floor):
    """Only learn a prop if every plausible route crossed it."""
    locked_chests = floor.get('locked_chests', set())
    walk = floor['walkable'] | floor['fountains'] | locked_chests
    blocked = floor['walls'] | (floor['locked_doors'] - locked_chests)
    if end in find_reachable(grid, start, walk, blocked)[0]:
        return
    props = {p for p in floor['done'] | floor['skipped']
             if grid[p[0]][p[1]] in ('corpse', 'chest', 'entity', 'pickup', 'book')} - walk - blocked
    if not props or end not in find_reachable(grid, start, walk | props, blocked)[0]:
        return
    for pos in props:
        if end not in find_reachable(grid, start, walk | props, blocked | {pos})[0]:
            floor['walkable'].add(pos)


def find_walk_waypoint(grid, start, goal, extra_walkable=None, extra_blocked=None, max_steps=4):
    """Return an intermediate walkable tile (<= `max_steps` away) on the shortest path from `start` to `goal`, or None."""
    if start is None or goal is None or start == goal:
        return None
    extra_walk = set(extra_walkable or ())
    extra_blk = set(extra_blocked or ())
    q = deque([start])
    parent = {start: None}
    while q:
        r, c = q.popleft()
        if (r, c) == goal:
            path = []
            cur = goal
            while cur is not None and cur != start:
                path.append(cur)
                cur = parent[cur]
            path.reverse()
            if len(path) <= max_steps:
                # Split short crossings at the first safe landing. Tapping the prop itself can open a menu.
                landings = ('floor', 'door_open')
                if any(grid[r][c] not in landings for r, c in path[:-1]):
                    return next(((r, c) for r, c in path[:-1] if grid[r][c] in landings), None)
                return None
            # Prefer a plain floor tile, or any directly-clickable WALKABLE tile (never a pass-through corpse/prop
            # that only inspects when tapped directly instead of walking onto it).
            limit = min(max_steps - 1, len(path) - 2)
            for idx in range(limit, -1, -1):
                pr, pc = path[idx]
                if grid[pr][pc] == 'floor':
                    return (pr, pc)
            for idx in range(limit, -1, -1):
                pr, pc = path[idx]
                if grid[pr][pc] in WALKABLE and grid[pr][pc] != 'blood':
                    return (pr, pc)
            return None
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if not (0 <= nr < GRID_SIZE and 0 <= nc < GRID_SIZE):
                continue
            pos = (nr, nc)
            if pos in parent or pos in extra_blk:
                continue
            kind = grid[nr][nc]
            if kind == 'wall':
                continue
            if pos == goal or _can_walk(kind, pos, extra_walk):
                parent[pos] = (r, c)
                q.append(pos)
    return None


def find_adjacent_walkable(grid, start, target, extra_walkable=None, extra_blocked=None):
    """Return the closest walkable tile adjacent to `target` from `start` (or doorway 1 tile behind a multi-tile boss), or None."""
    if start is None or target is None:
        return None
    walk_dist, _ = find_reachable(grid, start, extra_walkable=extra_walkable, extra_blocked=extra_blocked)
    tr, tc = target
    best = None
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        nb = (tr + dr, tc + dc)
        if nb in walk_dist:
            if best is None or walk_dist[nb] < walk_dist[best]:
                best = nb
    if best is not None:
        return best
    # Multi-tile boss fallback: walk to the closest walkable tile adjacent to a bordering non-wall entity of `target`
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        mr, mc = tr + dr, tc + dc
        if not (0 <= mr < GRID_SIZE and 0 <= mc < GRID_SIZE) or grid[mr][mc] not in ('entity', 'boss'):
            continue
        for dr2, dc2 in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nb = (mr + dr2, mc + dc2)
            if nb in walk_dist:
                if best is None or walk_dist[nb] < walk_dist[best]:
                    best = nb
    return best


def detect_floating_menu(image):
    """Detect a pink-bordered floating action menu on the board.

    Returns dict `{x1, y1, x2, y2, rows: [(cx, cy), ...]}` or None.
    """
    board = image[:, int(BOARD_X0):BOARD_X1].astype(np.int16)
    pink = (board[:, :, 0] > 120) & ((board[:, :, 0] - board[:, :, 1]) > 45) & (board[:, :, 2] > 65)
    cand = []
    for y in range(12, 719):
        row = pink[y]
        if int(row.sum()) < 85:
            continue
        xs = np.where(row)[0]
        best_s = best_e = int(xs[0])
        cur_s = cur_e = int(xs[0])
        for x in xs[1:]:
            xi = int(x)
            if xi - cur_e <= 8:
                cur_e = xi
            else:
                if cur_e - cur_s > best_e - best_s:
                    best_s, best_e = cur_s, cur_e
                cur_s = cur_e = xi
        if cur_e - cur_s > best_e - best_s:
            best_s, best_e = cur_s, cur_e
        if best_e - best_s >= 115:
            cand.append((y, best_s, best_e))
    if len(cand) < 2:
        return None
    for i in range(len(cand)):
        y1, s1, e1 = cand[i]
        for j in range(len(cand) - 1, i, -1):
            y2, s2, e2 = cand[j]
            h = y2 - y1
            if 45 <= h <= 640 and (e1 - s1) <= 360 and abs(s1 - s2) <= 24 and abs(e1 - e2) <= 24:
                x1 = int(BOARD_X0) + s1
                x2 = int(BOARD_X0) + e1
                interior = image[y1 + 10:y2 - 10, x1 + 10:x2 - 10]
                if interior.size == 0 or float(interior.mean()) >= 115.0:
                    continue
                # Measured menu heights across 1..9 rows follow `h ≈ 18 + 41.5 * n` (e.g. 1->59, 2->101, 4->184, 9->391).
                inner_h = max(32, h - 18)
                n_rows = max(1, min(14, int(round(inner_h / 41.5))))
                row_h = inner_h / float(n_rows)
                cx = (x1 + x2) // 2
                rows = [(cx, int(round(y1 + 9 + (k + 0.5) * row_h))) for k in range(n_rows)]
                return {
                    'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
                    'rows': rows,
                    'row_h': row_h,
                }
    return None


def read_floating_menu_options(image, menu):
    """OCR each row text inside a detected floating menu."""
    if not menu:
        return []
    out = []
    half_h = max(14, int(menu['row_h'] / 2) - 4)
    x1 = min(menu['x2'] - 10, menu['x1'] + 12)
    x2 = max(x1 + 10, menu['x2'] - 12)
    for _, cy in menu['rows']:
        y1 = max(menu['y1'] + 4, cy - half_h)
        y2 = min(menu['y2'] - 4, cy + half_h)
        out.append(ocr_text_lines(image[y1:y2, x1:x2], scale=2, stretch=True))
    return out


def detect_bottom_dialog(image):
    """Detect full-width bottom story/flavor dialog box (`y=548..558` spanning `x=30..1250`)."""
    # Require pink border on BOTH left & right outer margins so centered modals (`x=265..1005`) never match
    left = image[546:560, 40:180].astype(np.int16)
    right = image[546:560, 1100:1240].astype(np.int16)
    p_left = int(((left[:, :, 0] > 140) & ((left[:, :, 0] - left[:, :, 1]) > 50) & (left[:, :, 2] > 80)).sum())
    p_right = int(((right[:, :, 0] > 140) & ((right[:, :, 0] - right[:, :, 1]) > 50) & (right[:, :, 2] > 80)).sum())
    return p_left > 140 and p_right > 140


def detect_top_dialog(image):
    """Detect full-width top story dialog box (`y≈16..170` spanning `x=30..1250`, e.g. post-Playwright cutscene)."""
    def _pink_count(crop):
        c = crop.astype(np.int16)
        return int(((c[:, :, 0] > 140) & ((c[:, :, 0] - c[:, :, 1]) > 50) & (c[:, :, 2] > 80)).sum())

    return (
        _pink_count(image[12:28, 40:180]) > 140
        and _pink_count(image[12:28, 500:780]) > 280
        and _pink_count(image[12:28, 1100:1240]) > 140
        and _pink_count(image[158:176, 40:180]) > 140
        and _pink_count(image[158:176, 1100:1240]) > 140
    )


def has_story_skip_button(image):
    """Detect the pink-bordered `跳过剧情` button above the bottom dialog box on CG cutscenes."""
    top = image[494:504, 1124:1254].astype(np.int16)
    pink = int(((top[:, :, 0] > 130) & ((top[:, :, 0] - top[:, :, 1]) > 45) & (top[:, :, 2] > 70)).sum())
    return pink >= 120


def has_ending_screen(image):
    """Detect the post-clear ending bar (`查看结局` / `重新开始` pink-bordered buttons on bottom-right)."""
    if not detect_bottom_dialog(image):
        return False
    box = image[580:674, 1085:1238].astype(np.int16)
    pink = int(((box[:, :, 0] > 130) & ((box[:, :, 0] - box[:, :, 1]) > 45) & (box[:, :, 2] > 70)).sum())
    return pink >= 1200


def detect_combat_items_modal(image):
    """Detect the in-combat `道具` popup (any height: 1, 2, 3, or 4+ items) and return dynamic coordinates.

    Returns dict `{y1, y2, use_xy, leave_xy}` or None.
    """
    if combat_state(image) is None:
        return None
    band = image[60:660, 268:1002].astype(np.int16)
    pink = (band[:, :, 0] > 130) & ((band[:, :, 0] - band[:, :, 1]) > 45) & (band[:, :, 2] > 70)
    ys = np.where(pink.sum(axis=1) >= 480)[0]
    if len(ys) < 2:
        return None
    y1 = 60 + int(ys[0])
    y2 = 60 + int(ys[-1])
    if not (190 <= (y2 - y1) <= 560):
        return None
    if float(image[y1 + 20:y2 - 20, 300:960].mean()) >= 52.0:
        return None
    return {
        'y1': y1,
        'y2': y2,
        'use_xy': (936, y1 + 135),
        'leave_xy': (924, y2 - 34),
    }


def combat_item_use_ready(image, modal=None):
    """Return True if the first item row inside the combat `道具` modal has an active `使用` button."""
    if modal is not None:
        cx, cy = modal['use_xy']
        btn = image[cy - 18:cy + 18, cx - 28:cx + 28]
    else:
        btn = image[344:384, 905:966]
    return float(btn[:, :, 0].mean()) > 70.0


def _match_keywords(text, keywords):
    for kw in keywords:
        if isinstance(kw, tuple):
            if all(part in text for part in kw):
                return True
        elif kw in text:
            return True
    return False


def _find_combat_item_buttons(image, modal):
    """Dynamically locate solid plum `使用` buttons inside the combat `道具` modal (1..4+ rows, with or without scrollbar)."""
    y_top = max(0, modal['y1'] + 52)
    y_bot = min(720, modal['y2'] - 54)
    if y_bot <= y_top + 20:
        return []
    roi = image[y_top:y_bot, 875:975].astype(np.int16)
    plum = (roi[:, :, 0] >= 68) & (roi[:, :, 1] >= 40) & (roi[:, :, 2] >= 55) & ((roi[:, :, 0] - roi[:, :, 1]) >= 16)
    ys = np.where(plum.sum(axis=1) >= 38)[0]
    bands = []
    for y in ys:
        yi = int(y)
        if not bands or yi - bands[-1][1] > 6:
            bands.append([yi, yi])
        else:
            bands[-1][1] = yi
    buttons = []
    for b0, b1 in bands:
        if 20 <= (b1 - b0) <= 50:
            cy = y_top + (b0 + b1) // 2
            xs = np.where(plum[b0:b1 + 1].mean(axis=0) > 0.45)[0]
            cx = 875 + (int(xs[0]) + int(xs[-1])) // 2 if len(xs) else 936
            buttons.append((cx, cy))
    return buttons


def find_combat_item_row(image, modal, keywords, exclude=(), seen_names=None):
    """Find an active item row matching `keywords` inside the combat `道具` modal, returning `(cx, cy)` or None."""
    if modal is None:
        return None
    buttons = _find_combat_item_buttons(image, modal)
    if buttons:
        for cx, cy in buttons:
            name = ocr_text_lines(image[max(0, cy - 48):max(1, cy - 14), 365:680], scale=2, stretch=True)
            if seen_names is not None:
                seen_names.append(name)
            if exclude and _match_keywords(name, exclude):
                continue
            if _match_keywords(name, keywords):
                return (cx, cy)
            desc = ocr_text_lines(image[max(0, cy - 14):min(720, cy + 18), 365:760], scale=2, stretch=True)
            if exclude and _match_keywords(name + ' ' + desc, exclude):
                continue
            if _match_keywords(name + ' ' + desc, keywords):
                return (cx, cy)
        return None
    # Fallback for synthetic frames without rendered button pixels
    y1 = modal['y1']
    y2 = modal['y2']
    for k in range(4):
        ry = y1 + 88 + k * 124
        if ry + 50 >= y2 - 55:
            break
        btn_cy = y1 + 135 + k * 124
        btn = image[max(0, btn_cy - 18):min(720, btn_cy + 18), 908:964]
        if btn.size == 0 or float(btn[:, :, 0].mean()) <= 70.0:
            continue
        name = ocr_text_lines(image[ry:ry + 34, 365:680], scale=2, stretch=True)
        if exclude and _match_keywords(name, exclude):
            continue
        if _match_keywords(name, keywords):
            return (936, btn_cy)
    return None


def combat_items_confirm_no_wine(modal, names):
    """Only a complete, readable one- or two-row list rules out wine. Taller lists may scroll."""
    return (len(names) in (1, 2)
            and abs(modal['y2'] - modal['y1'] - (139 + 124 * len(names))) <= 10
            and all(_match_keywords(name, ('泉水', '宝匣', '怀表')) for name in names))


def _find_crimson_modal_buttons(image, x1=945, x2=1088, y_min=175, y_max=555):
    """Return vertical centers `cy` of bright crimson action buttons inside an NPC modal."""
    roi = image[y_min:y_max, x1:x2].astype(np.int16)
    # Match crimson button body while tolerating bright white button text across the middle row
    crimson = ((roi[:, :, 0] > 110) & ((roi[:, :, 0] - roi[:, :, 1]) > 42)).mean(axis=1) > 0.35
    ys = np.where(crimson)[0]
    if len(ys) == 0:
        return []
    bands = []
    cur_s = cur_e = int(ys[0])
    for y in ys[1:]:
        yi = int(y)
        if yi - cur_e <= 24:
            cur_e = yi
        else:
            if cur_e - cur_s >= 18:
                bands.append(y_min + (cur_s + cur_e) // 2)
            cur_s = cur_e = yi
    if cur_e - cur_s >= 18:
        bands.append(y_min + (cur_s + cur_e) // 2)
    return bands


def find_free_training_row(image, budget=0):
    """In `魔法研修`, return `(cx, cy)` of a FREE (`消耗 0 魂` / `免费学习`) or affordable (`<= budget`) spell row, or None."""
    paid_hit = None
    for cy in _find_crimson_modal_buttons(image):
        btn_txt = ocr_text_lines(image[max(0, cy - 20):min(720, cy + 20), 940:1095], scale=2, stretch=True)
        if '免费' in btn_txt:
            return (1017, cy)
        cost_crop = image[max(0, cy - 52):max(1, cy - 20), 920:1095]
        cost_val = ocr_int(cost_crop, scale=2, stretch=True)
        if cost_val == 0:
            return (1017, cy)
        if paid_hit is None and budget > 0 and cost_val is not None and 0 < cost_val <= budget:
            paid_hit = (1017, cy)
    return paid_hit


def find_shop_buy_row(image, target_keywords):
    """In `购买道具`, return `(cx, cy, name)` for the first crimson row whose title matches `target_keywords`."""
    for cy in _find_crimson_modal_buttons(image):
        name = ocr_text_lines(image[max(0, cy - 62):max(1, cy - 24), 515:820], scale=2, stretch=True)
        if _match_keywords(name, target_keywords):
            return (1017, cy, name)
    return None


def read_shop_held_keys(image):
    """Read held bronze & master key counts from the un-dimmed left `当前持有` panel inside `购买道具`."""
    if image is None or image.shape[0] < 410 or image.shape[1] < 410:
        return {'bronze': None, 'master': None}
    return {
        'bronze': ocr_int(image[360:405, 200:265]),
        'master': ocr_int(image[360:405, 340:405]),
    }


_UR_ICONS = {
    '玛丽苏的枝杈': assets.TEMPLATE_WT_UR_BRANCH,
    '勇剑沃帕尔': assets.TEMPLATE_WT_UR_VORPAL,
    '尼禄之盾': assets.TEMPLATE_WT_UR_NERO,
    '夜空的神秘': assets.TEMPLATE_WT_UR_NIGHT,
    '终稿之戒': assets.TEMPLATE_WT_UR_DRAFT,
    '古王戒指': assets.TEMPLATE_WT_UR_KING,
    '白熊戒指': assets.TEMPLATE_WT_UR_BEAR,
}


@lru_cache(maxsize=96)
def _ur_icon(name, size):
    icon = load_image(_UR_ICONS[name].file)
    return cv2.resize(icon, (size, size), interpolation=cv2.INTER_AREA)


def _ur_match(crop, name, sizes):
    return max((float(cv2.matchTemplate(crop, _ur_icon(name, size), cv2.TM_CCOEFF_NORMED).max())
                for size in sizes if size <= min(crop.shape[:2])), default=0.)


def _exchange_card_borders(image):
    """Return sorted y coordinates of solid horizontal card borders inside the right-hand exchange viewport."""
    if image is None or image.shape[0] < 568 or image.shape[1] < 1138:
        return []
    sub = image[161:568, 445:1138].astype(np.int16)
    border = ((sub[:, :, 0] > 75) & ((sub[:, :, 0] - sub[:, :, 1]) > 18) & (sub[:, :, 2] > 50)).mean(axis=1) > 0.85
    return [161 + int(y) for y in np.where(border)[0]]


def find_exchange_row(image):
    """Require one active row with both the full Nero Shield name and its UR badge."""
    btns = _find_crimson_modal_buttons(image)
    borders = _exchange_card_borders(image)
    prev_cy = None
    target = None
    for cy in btns:
        above = [b for b in borders if b < cy - 16]
        below = [b for b in borders if b > cy + 16]
        card_top = above[-1] if above else max(161, prev_cy + 28 if prev_cy is not None else 161)
        card_bot = below[0] if below else min(568, cy + 24)
        prev_cy = cy
        hdr_top = card_top + 2
        hdr_bot = min(card_bot - 2, card_top + 84)
        if hdr_bot - hdr_top < 24:
            continue
        hdr_crop = image[hdr_top:hdr_bot, 515:860]
        spans = _split_text_lines(hdr_crop, thr=78, min_h=6, max_h=36)
        if len(spans) > 2 and spans[1][1] > 42:
            hdr_crop = hdr_crop[:spans[1][1], :]
        name = ocr_text_lines(hdr_crop, scale=2, stretch=True)
        text = re.sub(r'\s+', '', name).upper()
        if '尼禄之盾' not in text or 'UR' not in text:
            continue
        if target or any(k in text for k in ('熊', '戒', '武器', '头盔', '法杖', 'SSR', 'SR')):
            return None
        icon = image[card_top:card_bot, 320:515]
        if _ur_match(icon, '尼禄之盾', range(44, 97, 4)) < 0.78:
            return None
        target = (1017, cy)
    return target


def inspect_forge_modal(image):
    """Inspect Mabel's `梅贝尔·锻造` modal for equipped weapon name and forge button readiness."""
    weapon = ocr_text_lines(image[208:242, 520:820], scale=2, stretch=True)
    btn = image[FORGE_BTN_BOX[1] + 4:FORGE_BTN_BOX[3] - 4, FORGE_BTN_BOX[0] + 10:FORGE_BTN_BOX[2] - 10]
    can_forge = float(btn[:, :, 0].mean()) > 110.0 and float(btn[:, :, 0].mean() - btn[:, :, 1].mean()) > 42.0
    has_vorpal_name = any(k in weapon for k in ('沃帕尔', '沃柏尔', '帕尔之', '柏尔之', '剑帕尔', '剑柏尔'))
    is_vorpal_ur = any(k in weapon for k in ('勇剑', '剑帕尔', '剑柏尔')) or (
        has_vorpal_name and ('UR' in weapon.upper() or 'U尺' in weapon.upper())
    )
    is_vorpal_target = has_vorpal_name and not is_vorpal_ur
    return {
        'weapon': weapon,
        'can_forge': can_forge,
        'is_vorpal_target': is_vorpal_target,
        'is_vorpal_ur': is_vorpal_ur,
    }


def detect_generic_pink_modal(image):
    """Detect a centered pink-bordered modal covering the board (loot, diary, spell learned, shop).

    Returns `{x1, y1, x2, y2, close_xy, right_btn_xy, left_btn_xy}` or None.
    Requires the background board edges outside the modal to be dimmed so normal boards never trigger.
    """
    # Check that left/right HUD panels are dimmed (modals darken the full screen!)
    hud_brightness = float(image[35:60, 72:145].mean())
    if hud_brightness > 46.0:
        return None
    full = image[25:695, 80:1200].astype(np.int16)
    pink = (full[:, :, 0] > 115) & ((full[:, :, 0] - full[:, :, 1]) > 38) & (full[:, :, 2] > 60)
    row_counts = pink.sum(axis=1)
    # Require the pink border to span across the central board band (`x=290..990`) so normal left/right
    # HUD panel frames on dark floors (e.g. final `深度 ???`) never combine into a false full-screen modal.
    mid_row_counts = pink[:, 210:910].sum(axis=1)
    ys = np.where((row_counts >= 260) & (mid_row_counts >= 220))[0]
    if len(ys) < 2:
        return None
    y1 = 25 + int(ys[0])
    y2 = 25 + int(ys[-1])
    if y2 - y1 < 130:
        return None
    xs = np.where(pink[ys[0]:ys[-1] + 1].sum(axis=0) >= 6)[0]
    if len(xs) < 200:
        return None
    x1 = 80 + int(xs[0])
    x2 = 80 + int(xs[-1])
    if x2 - x1 < 280:
        return None
    return {
        'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
        'close_xy': (x2 - 28, y1 + 36),
        'right_btn_xy': (x2 - 90, y2 - 38),
        'left_btn_xy': (x2 - 248, y2 - 38),
    }


def read_modal_title(image, modal):
    """Read title text from top-left header of a detected pink modal."""
    x1 = modal['x1'] + 16
    y1 = modal['y1'] + 12
    x2 = min(modal['x2'] - 50, modal['x1'] + 420)
    y2 = min(modal['y2'] - 20, modal['y1'] + 62)
    return ocr_text_lines(image[y1:y2, x1:x2], scale=2)


def detect_confirm_modal(image, modal):
    """Detect a nested centered confirmation dialog (`确认锻造` / `确认购买`) and measure exact button centers.

    Returns dict `{kind, title, body, cost, remain, is_vorpal_target, cancel_xy, confirm_xy}` or None.
    """
    if modal is None:
        return None
    x1, y1, x2, y2 = modal['x1'], modal['y1'], modal['x2'], modal['y2']
    w, h = x2 - x1, y2 - y1
    cx = (x1 + x2) // 2
    if not (380 <= w <= 680 and 240 <= h <= 440 and abs(cx - 640) <= 80):
        return None
    # Locate the actual bottom crimson confirm button band (`y ≈ y2 - 95 .. y2 - 40`) rather than fixed `y2 - 38`.
    scan_y1 = max(y1 + int(h * 0.58), y2 - 120)
    scan_y2 = max(scan_y1 + 10, y2 - 12)
    right_roi = image[scan_y1:scan_y2, cx + 10:max(cx + 20, x2 - 26)].astype(np.int16)
    crimson = ((right_roi[:, :, 0] > 110) & ((right_roi[:, :, 0] - right_roi[:, :, 1]) > 40)).mean(axis=1) > 0.35
    ys = np.where(crimson)[0]
    if len(ys) < 12:
        return None
    by0 = scan_y1 + int(ys[0])
    by1 = scan_y1 + int(ys[-1])
    btn_y = (by0 + by1) // 2
    cancel_xy = ((x1 + 36 + cx - 8) // 2, btn_y)
    confirm_xy = ((cx + 8 + x2 - 36) // 2, btn_y)

    c_title = ocr_text_lines(image[y1 + 18:min(y2, y1 + 72), max(x1, cx - 160):min(x2, cx + 160)], scale=2, stretch=True)
    c_title_zh = re.sub(r'[^\u4e00-\u9fff]+', '', c_title)
    # Crop item/weapon card to the right of the left icon so tall icon pixels don't swallow text lines.
    item_txt = ocr_text_lines(image[y1 + 88:min(by0 - 12, y1 + 185), max(x1 + 120, cx - 150):x2 - 36], scale=2, stretch=True)
    cost_txt = ocr_text_lines(image[max(y1 + 185, by0 - 52):max(y1 + 195, by0 - 6), x1 + 28:x2 - 28], scale=2, stretch=True)
    body = f'{item_txt} {cost_txt}'.strip()
    body_zh = re.sub(r'[^\u4e00-\u9fff]+', '', body)

    kind = None
    if any(k in c_title_zh for k in ('锻', '造')) or ('强化' in body_zh and any(k in c_title_zh for k in ('确', '认'))):
        kind = 'forge'
    elif ('买' in c_title_zh or '购' in c_title_zh) or ('购买' in body_zh and '强化' not in body_zh and any(k in c_title_zh for k in ('确', '认'))):
        kind = 'buy'
    if kind is None:
        return None

    m_cost = re.search(r'消耗\D*(\d+)', body)
    m_rem = re.search(r'剩余\D*(\d+)', body)
    cost = int(m_cost.group(1)) if m_cost else None
    remain = int(m_rem.group(1)) if m_rem else None
    is_vorpal_target = (
        any(k in body for k in ('沃帕尔', '沃柏尔', '沃怕尔', '帕尔之', '柏尔之', '怕尔之'))
        and '勇剑' not in body
        and 'UR' not in body.upper()
    )
    return {
        'kind': kind,
        'title': c_title,
        'body': body,
        'cost': cost,
        'remain': remain,
        'is_vorpal_target': is_vorpal_target,
        'cancel_xy': cancel_xy,
        'confirm_xy': confirm_xy,
    }


def inspect_difficulty_modal(image, target='mengmei'):
    """Inspect `选择难度` tabs (left-to-right: mengmei / mizui / emeng / chiyu).

    Returns `{selected, target, target_box, need_select, start_box, cancel_box}`.
    Falls back to leftmost `mengmei` if the requested difficulty is invalid or still locked (`未解锁`).
    """
    tab_map = dict(DIFFICULTY_TABS)
    resolved = target if target in tab_map else 'mengmei'
    selected = None
    best_gold = 0
    for key, (x1, y1, x2, y2) in DIFFICULTY_TABS:
        crop = image[max(0, y1 - 12):min(720, y2 + 10), max(0, x1 - 12):min(1280, x2 + 12)]
        if crop.size == 0:
            continue
        gold = int(((crop[:, :, 0] > 200) & (crop[:, :, 1] > 160) & (crop[:, :, 2] < 140)).sum())
        if gold >= 200 and gold > best_gold:
            best_gold = gold
            selected = key
    if resolved != 'mengmei':
        tx1, ty1, tx2, ty2 = tab_map[resolved]
        txt = ocr_text_lines(image[ty1:ty2 + 6, tx1:tx2], scale=2, stretch=True)
        if '未' in txt or '锁' in txt:
            resolved = 'mengmei'
    return {
        'selected': selected,
        'target': resolved,
        'target_box': tab_map[resolved],
        'need_select': selected != resolved,
        'start_box': DIFFICULTY_START_BOX,
        'cancel_box': DIFFICULTY_CANCEL_BOX,
    }


def player_hp_ratio(image):
    """Measure Grimm's HP bar fill ratio `[0.0, 1.0]` directly from left-panel pixels."""
    best = 0.0
    for y in range(280, 300):
        row = image[y, 34:256].astype(np.int16)
        frac = float(((row[:, 0] > 170) & (row[:, 1] < 150) & (row[:, 0] - row[:, 1] > 40)).mean())
        if frac > best:
            best = frac
    return best


def _ocr_hud_stat(crop):
    """Read HUD ATK/DEF/Soul, squeezing wide italic glyphs when OCR inserts a duplicate digit (e.g. 97 -> 977)."""
    val = ocr_int(crop)
    if val is not None and val >= 100 and crop is not None and crop.size > 0:
        xs = np.where((crop.mean(axis=2) > 110).sum(axis=0) >= 2)[0]
        if len(xs) and (int(xs[-1]) - int(xs[0]) + 1) < len(str(val)) * 9:
            h, w = crop.shape[:2]
            squeezed = cv2.resize(crop, (max(4, int(w * 1.5)), h * 2), interpolation=cv2.INTER_CUBIC)
            alt = ocr_int(squeezed, scale=1)
            if alt is not None:
                return alt
    return val


def match_winter_tower_back(image):
    """Detect the Winter Tower top-left back/header bar, including when `←` is highlighted/selected."""
    if image is None or image.shape[0] < 72 or image.shape[1] < 160:
        return False
    if assets.WINTER_TOWER_BACK.match(image, offset=(5, 5)):
        return True
    assets.WINTER_TOWER_BACK.ensure_template()
    tmpl = assets.WINTER_TOWER_BACK.image
    if tmpl is None or tmpl.shape[1] <= 44:
        return False
    # Right half ("冬之塔 / 难度") stays intact when clicking `←` turns the left 40px box light-grey.
    title_tmpl = tmpl[:, 40:]
    roi = image[21:71, 57:153]
    if roi.shape[0] < title_tmpl.shape[0] or roi.shape[1] < title_tmpl.shape[1]:
        return False
    sim = float(cv2.matchTemplate(roi, title_tmpl, cv2.TM_CCOEFF_NORMED).max())
    if sim < 0.88:
        return False
    return float(image[26:66, 62:148].mean()) >= 45.0 and float(image[26:66, 22:62].mean()) >= 40.0


_HUD_OCR_ROIS = {
    'depth': (30, 72, 1040, 1150, 22, 1.5),
    'hp_cur': (250, 282, 166, 220, 18, 1.2),
    'hp_max': (254, 282, 224, 268, 18, 1.2),
    'atk': (316, 344, 34, 92, 18, 1.2),
    'def': (316, 344, 96, 152, 18, 1.2),
    'soul': (316, 344, 206, 266, 18, 1.2),
    'obs_soul': (34, 66, 218, 284, 18, 1.2),
    'key_bronze': (414, 442, 68, 106, 18, 1.2),
    'key_blood': (414, 442, 146, 184, 18, 1.2),
    'key_master': (414, 442, 224, 266, 18, 1.2),
}


def _ocr_roi_unchanged(cur_crop, prev_crop, max_diff=18, max_mean=1.2):
    if cur_crop is None or prev_crop is None or cur_crop.shape != prev_crop.shape or cur_crop.size == 0:
        return False
    diff = np.abs(cur_crop.astype(np.int16) - prev_crop.astype(np.int16))
    return int(diff.max()) <= max_diff and float(diff.mean()) < max_mean


def _ocr_obs_soul(image):
    """Read 1-5 digit Observer Soul count while masking out the cyan spirit icon on the left."""
    roi = image[34:66, 218:284].copy()
    cyan = (roi[:, :, 2].astype(np.int16) - roi[:, :, 0].astype(np.int16)) > 15
    roi[cyan] = 0
    return ocr_int(roi)


def _ocr_master_key(crop):
    """Read HUD master key count while masking out the bright cyan key icon on the left."""
    roi = crop.copy()
    cyan = (roi[:, :, 2].astype(np.int16) - roi[:, :, 0].astype(np.int16)) > 15
    roi[cyan] = 0
    return ocr_int(roi)


def read_hud_stats(image, prev_hud=None):
    """Read depth, HP, ATK, DEF, Soul, Observer Soul, and key counts from the Winter Tower HUD.

    When `prev_hud` is a dict populated by a prior `read_hud_stats` call, fields whose exact ROI pixels
    remain unchanged (within tiny background shimmer tolerance) reuse their non-None cached integers,
    while any changed or previously-None field is re-read via OCR and `prev_hud` is updated in-place.
    """
    bar_ratio = player_hp_ratio(image)
    hp_ratio = bar_ratio
    cache_rois = prev_hud.get('rois') if isinstance(prev_hud, dict) else None
    cache_vals = prev_hud.get('vals') if isinstance(prev_hud, dict) else None
    use_cache = isinstance(cache_rois, dict) and isinstance(cache_vals, dict)
    next_rois = {}
    next_vals = {}

    def _read_field(name, reader):
        y1, y2, x1, x2, max_diff, max_mean = _HUD_OCR_ROIS[name]
        crop = image[y1:y2, x1:x2]
        if use_cache and cache_vals.get(name) is not None and _ocr_roi_unchanged(crop, cache_rois.get(name), max_diff, max_mean):
            val = cache_vals[name]
            next_rois[name] = cache_rois[name]
            next_vals[name] = val
            return val
        val = reader(crop)
        if isinstance(prev_hud, dict):
            next_rois[name] = crop.copy()
            next_vals[name] = val
        return val

    def _read_depth(crop):
        val = ocr_int(crop)
        if val is None or val > 27:
            d_txt = ocr_text_lines(image[30:72, 1000:1165], scale=2, stretch=True)
            if '?' in d_txt or '？' in d_txt:
                val = 28
        return val

    depth = _read_field('depth', _read_depth)
    if depth == 28 and use_cache and not _ocr_roi_unchanged(
        image[30:72, 1000:1165], cache_rois.get('depth_wide'), 22, 1.5
    ):
        depth = _read_depth(image[30:72, 1040:1150])
        if isinstance(prev_hud, dict):
            next_rois['depth'] = image[30:72, 1040:1150].copy()
            next_vals['depth'] = depth
    if isinstance(prev_hud, dict):
        next_rois['depth_wide'] = (
            cache_rois['depth_wide']
            if use_cache and cache_rois.get('depth_wide') is not None
            and _ocr_roi_unchanged(image[30:72, 1000:1165], cache_rois.get('depth_wide'), 22, 1.5)
            else image[30:72, 1000:1165].copy()
        )
    hp_cur = _read_field('hp_cur', ocr_int)
    hp_max = _read_field('hp_max', ocr_int)
    if hp_cur is not None and hp_max is not None and hp_max > 0:
        ocr_ratio = min(1.0, max(0.0, hp_cur / float(hp_max)))
        # Guard against single-digit OCR drops (e.g. 277 -> 27) using the pixel HP bar
        if bar_ratio > 0.05 and abs(ocr_ratio - bar_ratio) > 0.20:
            hp_ratio = bar_ratio
            hp_cur = int(round(bar_ratio * hp_max))
        else:
            hp_ratio = ocr_ratio
    atk = _read_field('atk', _ocr_hud_stat)
    defense = _read_field('def', _ocr_hud_stat)
    soul = _read_field('soul', _ocr_hud_stat)
    obs_soul = _read_field('obs_soul', lambda _crop: _ocr_obs_soul(image))
    key_bronze = _read_field('key_bronze', ocr_int)
    key_blood = _read_field('key_blood', ocr_int)
    key_master = _read_field('key_master', _ocr_master_key)
    if isinstance(prev_hud, dict):
        prev_hud['rois'] = next_rois
        prev_hud['vals'] = next_vals
    return {
        'depth': depth,
        'hp': hp_cur,
        'max_hp': hp_max,
        'hp_ratio': hp_ratio,
        'atk': atk,
        'def': defense,
        'soul': soul,
        'obs_soul': obs_soul,
        'orbs': count_orbs(image),
        'keys': {
            'bronze': key_bronze,
            'blood': key_blood,
            'master': key_master,
        },
    }


def _find_x_segments(sub, min_h=2, max_gap=10):
    m = (
        (sub[:, :, 0] > 110) & (sub[:, :, 1] > 105) & (sub[:, :, 2] > 105)
        & (np.abs(sub[:, :, 0].astype(np.int16) - sub[:, :, 2].astype(np.int16)) < 45)
    )
    xs = np.where(m.sum(axis=0) >= min_h)[0]
    if len(xs) == 0:
        return []
    segs = []
    cs = ce = int(xs[0])
    for x in xs[1:]:
        xi = int(x)
        if xi - ce <= max_gap:
            ce = xi
        else:
            if ce - cs >= 4:
                segs.append((max(0, cs - 3), min(sub.shape[1], ce + 4)))
            cs = ce = xi
    if ce - cs >= 4:
        segs.append((max(0, cs - 3), min(sub.shape[1], ce + 4)))
    return segs


def _split_three_stat_bounds(sub):
    """Split a single-line `生命 X · 攻击 Y · 防御 Z` row at its 2 widest dark gaps, returning 3 digit x-ranges."""
    m = (
        (sub[:, :, 0] > 110) & (sub[:, :, 1] > 105) & (sub[:, :, 2] > 105)
        & (np.abs(sub[:, :, 0].astype(np.int16) - sub[:, :, 2].astype(np.int16)) < 45)
    )
    col = m.sum(axis=0) >= 4
    xs = np.where(col)[0]
    if len(xs) < 20:
        return []
    lo, hi = int(xs[0]), int(xs[-1])
    gaps = []
    gs = None
    for x in range(lo, hi + 1):
        if not col[x] and gs is None:
            gs = x
        elif col[x] and gs is not None:
            gaps.append((x - gs, gs, x))
            gs = None
    gaps.sort(reverse=True)
    if len(gaps) < 2 or gaps[1][0] < 8:
        return []
    cuts = sorted(gaps[:2], key=lambda g: g[1])
    w = sub.shape[1]
    f0 = (lo + 30, max(lo + 38, cuts[0][2] - 16))
    f1 = (cuts[0][2] + 30, max(cuts[0][2] + 38, cuts[1][2] - 16))
    f2 = (cuts[1][2] + 30, min(w, hi + 10))
    if any(b - a < 6 for a, b in (f0, f1, f2)):
        return []
    return [f0, f1, f2]


def read_encounter_info(image, prev_enc=None):
    """Parse the right-panel `棋盘上的相遇` card (exact enemy HP/ATK/DEF and state flags).

    When `prev_enc` is a dict populated by a prior `read_encounter_info` call and the encounter card
    ROI pixels are unchanged, returns a shallow copy of the cached info without running CnOcr.
    """
    box = image[215:365, 1012:1246]
    if (
        isinstance(prev_enc, dict)
        and isinstance(prev_enc.get('info'), dict)
        and _ocr_roi_unchanged(box, prev_enc.get('crop'), max_diff=18, max_mean=1.0)
    ):
        return dict(prev_enc['info'])
    spans = _split_text_lines(box, thr=75, min_h=6, max_h=28)
    lines = []
    for y1, y2 in spans:
        txt = ocr_text_lines(box[y1:y2, :], scale=3, stretch=True)
        if txt:
            lines.append(txt)
    full = ' '.join(lines)
    info = {
        'text': full,
        'name': lines[0] if lines else '',
        'hp': None,
        'atk': None,
        'def': None,
        'is_enemy': False,
        'is_depleted': False,
        'is_locked': False,
        'is_portal': False,
        'is_stairs': False,
    }

    # The defence label wraps onto the second row for wide HP/ATK values.
    for idx, (y1, y2) in enumerate(spans[:-1]):
        sub = box[y1:y2, :]
        segs = _find_x_segments(sub)
        if len(segs) not in (2, 3) or any(end - start < 40 for start, end in segs[:2]):
            continue
        if len(segs) == 3 and segs[2][1] - segs[2][0] > 48:
            continue
        if len(segs) == 2 and not any(k in full for k in ('生命', '攻击', '击')):
            continue
        ny1, ny2 = spans[idx + 1]
        nsub = box[ny1:ny2, :]
        nsegs = _find_x_segments(nsub)
        if len(nsegs) != 1:
            continue
        start, end = nsegs[0]
        if len(segs) == 2:
            if not 38 <= end - start <= 95:
                continue
            start = min(end - 8, start + 34)
        elif end - start > 45:
            continue
        hp, atk = [ocr_int(sub[:, min(x2 - 8, x1 + 34):x2], scale=3, stretch=True)
                   for x1, x2 in segs[:2]]
        defense = ocr_int(nsub[:, start:end], scale=3, stretch=True)
        if hp is not None and hp >= 10 and atk is not None and defense is not None:
            info.update({'hp': hp, 'atk': atk, 'def': defense, 'is_enemy': True})
            break

    # Single-line or wrapped-DEF enemy stats (`生命 XX · 攻击 YY · 防御 [ZZ]`): read digits via dedicated digit OCR
    # by splitting at the 2 widest dark gaps so CnOcr dropped digits (`生命0` / `生命7`) and split-segment rows never block combat.
    if not info['is_enemy'] and '回复' not in full and any(k in full for k in ('生命', '攻击', '击', '防御', '防')):
        for idx, (y1, y2) in enumerate(spans):
            sub = box[y1:y2, :]
            bounds = _split_three_stat_bounds(sub)
            if len(bounds) != 3:
                continue
            hp, atk, defense = [ocr_int(sub[:, a:b], scale=3, stretch=True) for a, b in bounds]
            if hp is not None and hp >= 10 and atk is not None and defense is None and idx + 1 < len(spans):
                ny1, ny2 = spans[idx + 1]
                nsub = box[ny1:ny2, :]
                nsegs = _find_x_segments(nsub)
                if len(nsegs) == 1:
                    nstart, nend = nsegs[0]
                    if nend - nstart <= 48:
                        defense = ocr_int(nsub[:, nstart:nend], scale=3, stretch=True)
                    elif nend - nstart <= 95:
                        defense = ocr_int(nsub[:, min(nend - 8, nstart + 34):nend], scale=3, stretch=True)
            if hp is not None and hp >= 10 and atk is not None and defense is not None:
                info.update({'hp': hp, 'atk': atk, 'def': defense, 'is_enemy': True})
                break

    if not info['is_enemy'] and '回复' not in full and '生命值' not in full and any(k in full for k in ('攻击', '击', '防御', '防卸', '防')):
        m_hp = re.search(r'生命(?!值|\s*[+＋])\D{0,3}(\d+)(?!%)', full)
        if m_hp:
            hp_val = int(m_hp.group(1))
            m_atk = re.search(r'(?:攻击|击)\D{0,3}(\d+)', full)
            m_def = re.search(r'(?:防\D{0,2}[御卸]?|御)\D{0,3}(\d+)', full)
            atk_val = int(m_atk.group(1)) if m_atk else None
            def_val = int(m_def.group(1)) if m_def else None
            if atk_val is None or def_val is None:
                m_all = re.search(r'生命\D{0,3}(\d+)\D{1,6}(\d+)\D{1,8}(?:防\D{0,2}[御卸]?|御)\D{0,3}(\d+)', full)
                if m_all:
                    hp_val = int(m_all.group(1))
                    atk_val = int(m_all.group(2))
                    def_val = int(m_all.group(3))
            if hp_val >= 10:
                info['hp'] = hp_val
                info['atk'] = atk_val
                info['def'] = def_val
                info['is_enemy'] = True

    if any(k in full for k in ('干枯', '不再接', '闭合', '已搜刮', '已拉下', '空空如也', '已经空', '己经空', '空了', '显形')):
        info['is_depleted'] = True
    if not info['is_depleted'] and any(k in full for k in ('印之门', '之门', '封印', '需要', '露要', '钥匙', '血钥', '铜钥', '能钥', '兔钥')):
        info['is_locked'] = True
    if '传送门' in full or '通往深度' in full:
        info['is_portal'] = True
    if '阶梯' in full or '返回深度' in full:
        info['is_stairs'] = True
    if isinstance(prev_enc, dict):
        prev_enc['crop'] = box.copy()
        prev_enc['info'] = dict(info)
    return info


def estimate_combat_outcome(player_atk, player_def, player_hp, enemy_hp, enemy_atk, enemy_def, orb_count=0, hits_per_cycle=2):
    """Estimate Magic Tower turns and HP cost against an enemy.

    Accounts conservatively for basic Slash damage, enemy defense, and Break/orb burst.
    """
    if None in (player_atk, player_def, player_hp, enemy_hp, enemy_atk, enemy_def):
        return None
    p_atk, p_def, p_hp = int(player_atk), int(player_def), int(player_hp)
    e_hp, e_atk, e_def = int(enemy_hp), int(enemy_atk), int(enemy_def)
    if min(p_atk, p_hp, e_hp, e_atk) <= 0 or min(p_def, e_def) < 0 or p_atk <= e_def:
        return None

    base_diff = max(1, p_atk - e_def)
    # Effective damage per turn accounts for crit/weapon passive and 1.5x Break follow-up
    my_dmg = max(1, int(round(base_diff * 1.25)))
    enemy_dmg = max(0, e_atk - p_def)
    # Orbs add roughly +1.1 * my_dmg bonus burst/heal value each (up to 4 orbs worth)
    effective_e_hp = max(1, e_hp - min(int(orb_count or 0), 4) * int(my_dmg * 1.1))
    turns = int(math.ceil(effective_e_hp / float(my_dmg)))
    # Depth 6 replay: Break on turns 3, 7, 11... Never credit a future Break retroactively.
    cycles, tail = divmod(turns - 1, 4)
    enemy_hits = hits_per_cycle * cycles + min(tail, hits_per_cycle)
    est_loss = enemy_hits * enemy_dmg
    return {
        'turns': turns,
        'my_dmg': my_dmg,
        'enemy_dmg': enemy_dmg,
        'est_hp_loss': est_loss,
        'safe': est_loss < p_hp * 0.55 and turns <= 20,
        'winnable': (est_loss == 0 and turns <= 240) or (est_loss < p_hp * 0.95 and turns <= 60),
    }


def estimate_encounter(hud, enemy):
    # The Depth 6 dragon replay shows one hit per four turns, with heals on turns 22 and 30.
    dragon = (hud.get('depth') == 6 and '海尔凯' in (enemy.get('name') or '')
              and (enemy.get('hp'), enemy.get('atk'), enemy.get('def')) == (3000, 110, 43))
    est = estimate_combat_outcome(
        hud.get('atk'), hud.get('def'), hud.get('hp'),
        enemy.get('hp'), enemy.get('atk'), enemy.get('def'), 0 if dragon else hud.get('orbs'),
        hits_per_cycle=1 if dragon else 2,
    )
    if not est or est['winnable']:
        return est
    maximum = hud.get('max_hp') or 0
    # Allow mild overheal / 1-digit pixel-OCR drift (e.g. 514/510); reject only gross OCR spikes.
    if maximum <= 0 or hud['hp'] > maximum * 1.5:
        return est
    eff_hp = min(hud['hp'], maximum)
    heal = maximum * 30 // 100
    stock = hud.get('bag_stock')
    if dragon:
        if est['turns'] <= 44 and maximum >= 360 and hud['atk'] >= 100 and hud['def'] >= 62:
            if stock is None:
                est['check_bag'] = est['est_hp_loss'] < (maximum + 2 * heal) * 0.95
            else:
                est['winnable'] = est['est_hp_loss'] < (eff_hp + min(stock, 2) * heal) * 0.95
        return est
    # General boss/gatekeeper potion credit: drinking a potion uses Grimm's turn so the enemy still hits.
    # Require verified bag stock to out-heal with net healing (`heal - enemy_dmg`) before approving.
    net_heal = max(0, heal - est['enemy_dmg'])
    is_final_boss = hud.get('depth') == 28 or '齐格' in (enemy.get('name') or '')
    is_late_boss = (
        (hud.get('depth') or 0) >= 22
        or any(k in (enemy.get('name') or '') for k in ('齐格', '古王', '黑山羊', '玛丽', '剧作家', '洛德'))
    )
    turns_cap = 500 if is_final_boss else (320 if is_late_boss else 240)
    if net_heal > 0 and est['turns'] <= turns_cap and est['enemy_dmg'] < maximum * 0.45:
        cap = 20
        # Late-floor gimmick/spell-burst bosses (Depth 22 古王 mirror-sword breaks, Depth 24-28 黑山羊/玛丽·苏/齐格弗里德
        # 5-orb high-tier spells) drain far less HP than basic-slash-only math predicts once Grimm can net-heal
        # and carries verified bag potions (`stock >= 3`, or final boss Depth 28 with any heal/full HP).
        if stock is None:
            if est['est_hp_loss'] >= maximum * 0.95 or est['turns'] > 60:
                est['check_bag'] = is_late_boss or (est['est_hp_loss'] < (maximum + cap * net_heal) * 0.92)
        else:
            est['winnable'] = (
                (is_late_boss and stock >= 3)
                or (is_final_boss and (stock >= 1 or eff_hp >= 700))
                or (est['est_hp_loss'] < (eff_hp + min(stock, cap) * net_heal) * 0.92)
            )
    return est


def _pink_row_max(crop):
    c = crop.astype(np.int16)
    return float(((c[:, :, 0] > 105) & ((c[:, :, 0] - c[:, :, 1]) > 32) & (c[:, :, 2] > 55)).mean(axis=1).max())


def combat_state(image):
    """Detect Winter Tower combat right panel state: `'ready'`, `'animating'`, or None."""
    btn = image[625:668, 1020:1120]
    r = float(btn[:, :, 0].mean())
    g = float(btn[:, :, 1].mean())
    if r > 130 and (r - g) > 55:
        return 'ready'
    if r > 85 and (r - g) > 25:
        return 'animating'
    # During enemy multi-hit / opening flurries (e.g. Playwright's 20-hit combo or Mimic ambush),
    # the 6 bottom-right combat buttons hide or dim completely while the outer right-panel frame
    # and top-right `[!]` enemy-info icon stay visible without the board's y=364..396 panel divider.
    if image.shape[0] >= 700 and image.shape[1] >= 1250 and float(image[35:60, 72:145].mean()) > 46.0:
        if _pink_row_max(image[84:92, 1020:1240]) >= 0.55 and _pink_row_max(image[688:696, 1020:1240]) >= 0.55:
            excl = image[103:135, 1214:1248].astype(np.int16)
            excl_p = float(((excl[:, :, 0] > 90) & ((excl[:, :, 0] - excl[:, :, 1]) > 25)).mean())
            excl_w = float(((excl[:, :, 0] > 140) & (excl[:, :, 1] > 140) & (excl[:, :, 2] > 140)).mean())
            if excl_p >= 0.16 and excl_w >= 0.02 and _pink_row_max(image[364:396, 1020:1240]) < 0.35:
                return 'animating'
    return None


def is_break_active(image):
    """Detect golden-highlighted `击溃` button border (`防御·可击溃` / `蓄力·可打断`)."""
    return float(image[505:512, 1135:1245, 0].mean()) > 110.0


def is_slash_disabled(image):
    """Detect sealed/disabled `斩击`/`射击` button (e.g. `普攻封印 N 回合`) while other actions stay active."""
    def _pink(box):
        x1, y1, x2, y2 = box
        c = image[y1:y2, x1:x2].astype(np.int16)
        return float(((c[:, :, 0] > 120) & (c[:, :, 0] - c[:, :, 1] > 45) & (c[:, :, 2] > 50)).mean())
    return _pink((1012, 505, 1126, 560)) < 0.15 and _pink((1012, 566, 1126, 622)) >= 0.25


def count_orbs(image):
    """Count occupied elemental orb slots across the full 5x5 right-panel orb grid (up to 25)."""
    in_combat = combat_state(image) is not None
    y_base = 274.0 if in_combat else 460.0
    y_step = 36.2 if in_combat else 45.2
    cell_h = 26 if in_combat else 32
    cnt = 0
    for r in range(5):
        y1 = int(round(y_base + r * y_step)) + 3
        y2 = min(720, y1 + cell_h)
        for c in range(5):
            x1 = 1022 + c * 45 + 3
            cell = image[y1:y2, x1:x1 + 30]
            if cell.size == 0:
                continue
            mean_val = float(cell.mean())
            sat = float((cell.max(axis=2).astype(np.int16) - cell.min(axis=2).astype(np.int16)).mean())
            if mean_val > 45.0 and sat > 14.0:
                cnt += 1
    return cnt


def enemy_hp_ratio(image):
    """Measure current enemy HP bar fill ratio `[0.0, 1.0]` inside combat right panel."""
    bar = image[171:177, 1018:1242].astype(np.int16)
    filled = ((bar[:, :, 0] > 165) & (bar[:, :, 0] - bar[:, :, 1] > 35)).mean()
    return float(filled)


def read_slash_damage(image):
    """Read previewed Slash damage `伤害 N` on the `斩击` button (including `0`), or None."""
    val = ocr_int(image[540:559, 1072:1114])
    return val if (val is not None and 0 <= val <= 9999) else None


def read_magic_damage(image):
    """Read previewed Spell damage `伤害 N` at bottom-right of `魔法宝典`, or None."""
    return ocr_int(image[624:652, 1012:1078])


def read_combat_enemy_name(image):
    """Read active combat enemy name from the top-right combat panel header."""
    roi = image[108:132, 1048:1200]
    if roi.size == 0 or int(roi.max()) <= 80:
        return ''
    return ocr_text_lines(roi, scale=3, stretch=True)


def is_mabel_body_targeted(image):
    """Return True when the active combat target is Mabel's unkillable body (`???` / `梅贝尔`, `99999/99999` HP).

    Never mistakes summoned Old God familiars (`睡眠之神`, `湖栖神`, `孕育狂气的黑山羊`, whose `19999` max HP
    can be OCR-confused with `99999`) for Mabel's body.
    """
    name = read_combat_enemy_name(image)
    if any(k in name for k in ('睡', '眠', '湖', '栖', '悟', '黑', '山羊', '羊', '狂气', '之神')):
        return False
    if any(k in name for k in ('梅贝尔', '梅贝', '梅Q尔')) or ('梅' in name and not any(k in name for k in ('丽', '菲', '利'))):
        return True
    # Mabel's combat name header renders as `???` with 99999/99999 HP (full bar and 9999+ on BOTH sides of `/`).
    if ('?' in name or '？' in name or not name) and enemy_hp_ratio(image) >= 0.98:
        hp_cur = ocr_int(image[132:156, 1052:1106], scale=3, stretch=True)
        hp_max = ocr_int(image[132:156, 1106:1165], scale=3, stretch=True)
        if (hp_max is not None and hp_max >= 90000) and (hp_cur is not None and hp_cur >= 9000):
            return True
    return False


def find_mabel_familiar_tile(image, init_tiles, exclude=()):
    """Locate the strongest newly summoned Old God familiar tile `(r, c)` on Mabel's Depth 27 board."""
    if not init_tiles:
        return None
    skip = set(exclude or ())
    best_pos = None
    best_diff = 22.0
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            if (r, c) in skip:
                continue
            prev = init_tiles.get((r, c))
            if prev is None:
                continue
            diff = float(np.abs(tile_crop(image, r, c).astype(np.int16) - prev).mean())
            if diff > best_diff:
                best_diff = diff
                best_pos = (r, c)
    return best_pos


def scan_magic_cards(image):
    """Scan castable spell cards in `魔法宝典 -> 当前可用` tab for semantic badges and orb cost."""
    cards = []
    for ri, (y1, y2) in enumerate(MAGIC_CARD_ROWS):
        for ci, (x1, x2) in enumerate(MAGIC_CARD_COLS):
            edge = image[y1:y1 + 4, x1 + 10:x2 - 10]
            if float(edge[:, :, 0].mean()) < 60.0:
                continue
            badge = image[y1 + 8:y2 - 8, x2 - 42:x2 - 6]
            rv, gv, bv = badge[:, :, 0], badge[:, :, 1], badge[:, :, 2]
            thumbs = int(((rv > 190) & (gv > 150) & (bv < 80)).sum())
            heal = int(((rv < 100) & (gv > 180) & (bv < 140)).sum())
            shield = int(((rv < 100) & (gv > 110) & (bv > 170)).sum())
            atk = int(((rv > 190) & (gv < 90) & (bv < 90)).sum())
            # Multi-orb combo spells have a chain of orb icons & arrows along the bottom-left
            orbs_strip = image[y2 - 28:y2 - 8, x1 + 32:x1 + 120]
            combo = int(((orbs_strip[:, :, 0] > 110) & (orbs_strip[:, :, 2] > 70)).sum()) > 120
            cost_strip = image[y2 - 28:y2 - 6, x1 + 8:x2 - 48]
            bright = (cost_strip.max(axis=2) > 95) & (
                (cost_strip.max(axis=2).astype(np.int16) - cost_strip.min(axis=2).astype(np.int16)) > 22
            )
            xs = np.where(bright.sum(axis=0) >= 3)[0]
            right_x = int(xs[-1]) if len(xs) else 0
            orb_cost = max(1, (right_x + 15) // 31) if right_x > 10 else 0
            cards.append({
                'row': ri, 'col': ci,
                'cx': (x1 + x2) // 2, 'cy': (y1 + y2) // 2,
                'thumbs': thumbs,
                'heal': heal,
                'shield': shield,
                'atk': atk,
                'combo': combo or orb_cost >= 2,
                'orb_cost': orb_cost,
            })
    return cards


def pick_best_magic_card(cards, hp_ratio, enemy_is_tough=False, orb_count=1, just_broke=False, force_cast=False):
    """Rank available spell cards and return the best candidate dict or None."""
    if not cards:
        return None
    scored = []
    for card in cards:
        score = 0
        cost = card.get('orb_cost', 2 if card.get('combo') else 1)
        if card['thumbs'] > 50:
            score += 200 if just_broke else 95
        if card['heal'] > 5:
            if hp_ratio < 0.68:
                score += 120 + (20 if card['atk'] > 10 or card['combo'] else 0)
            elif hp_ratio < 0.85:
                score += 40
        if card['shield'] > 30:
            score += 65 if (enemy_is_tough or hp_ratio < 0.6) else 25
        if card['atk'] > 10:
            score += 55 if just_broke else 30
        if card['combo'] and (just_broke or enemy_is_tough or orb_count >= 5):
            score += 55 if just_broke else 35
        # High-tier multi-orb spells vastly outperform 1-orb spells on bosses / 5+ orb bursts.
        if cost >= 2 and (enemy_is_tough or orb_count >= 5):
            score += (cost - 1) * (95 if just_broke else 75)
            if orb_count >= 5:
                score += (cost - 1) * 35
        # Slight tie-break toward combo / lower rows
        score += card['row'] * 2 + card['col']
        scored.append((score, card))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    best_score, best_card = scored[0]
    best_cost = best_card.get('orb_cost', 2 if best_card.get('combo') else 1)
    # On bosses, hoard orbs to >= 5 for high-tier multi-orb spells instead of spending low-cost pure-damage spells;
    # allow heal/shield utility spells immediately, or cast during a 1.5x Break window / near-full orb tray (>= 8).
    is_utility = best_card.get('heal', 0) > 5 or best_card.get('shield', 0) > 30
    if (
        not force_cast
        and enemy_is_tough
        and not is_utility
        and not just_broke
        and orb_count < 8
        and (best_cost <= 1 or orb_count < 5)
    ):
        return None
    # Outside a 1.5x Break window, conserve orbs unless we have a strong spell or a filling orb bag
    if not force_cast and not just_broke and best_score < 25 and orb_count < 6 and not enemy_is_tough:
        return None
    return best_card


def _tier_lookup(name, table):
    for key, rank in table:
        if key in name:
            return rank
    return None


def comparison_icon(image, modal=None, left=False):
    y = (modal or {}).get('y1', 30) + 148
    x = 280 if left else 702
    return image[y - 36:y + 36, x - 36:x + 36]


def _catalog_name(icon):
    scores = sorted((_ur_match(icon, name, (64, 68, 72)), name) for name in _UR_ICONS)
    if scores[-1][0] >= 0.80 and scores[-1][0] - scores[-2][0] >= 0.08:
        return scores[-1][1]
    return ''


def ring_snapshot(image, hud):
    """Capture the unobscured ring and fresh combat stats from a settled board."""
    stats = tuple(hud.get(k) for k in ('depth', 'atk', 'def'))
    if not all(stats):
        return None
    return stats, image[182:210, 199:227].copy()


def ordinary_ring_changed(before, after, old, new):
    if not before or not after or old == new or not all(n and '戒' in n and n not in _UR_ICONS for n in (old, new)):
        return False
    (depth, atk, defense), prev = before
    (now, new_atk, new_def), cur = after
    if depth != now or (atk, defense) == (new_atk, new_def) or min(prev.std(), cur.std()) < 12:
        return False
    return cv2.matchTemplate(cur, prev, cv2.TM_CCOEFF_NORMED)[0, 0] < 0.60


def equipped_slot_scores(image, icon, name=''):
    """Compare the new item's large icon with the four small HUD slots."""
    if name == '终稿之戒':
        # Only the ring slot can confirm this drop, even if the comparison icon was still fading.
        return (0., 0., 0., _ur_match(image[176:216, 190:232], name, (24, 26, 27, 28, 30, 32)))
    if icon.shape != (72, 72, 3) or float(icon.std()) < 5:
        return (0.,) * 4
    # Item art has different padding in the comparison panel and in the HUD.
    icons = [cv2.resize(icon, (s, s), interpolation=cv2.INTER_AREA) for s in (24, 26, 27, 28, 30, 32, 34)]

    def score(x, y):
        slot = image[y-19:y+19, x-19:x+19]
        return max(float(cv2.matchTemplate(slot, small, cv2.TM_CCOEFF_NORMED).max()) for small in icons)

    if name and '戒' in name:
        return (0., 0., 0., score(213, 196))
    return tuple(score(x, y) for x, y in ((55, 138), (55, 196), (213, 138), (213, 196)))


def evaluate_equip_comparison(image, modal=None):
    """Evaluate `装备比较` using Defense+Basic-Attack build rules, then green/red diff pills.

    Returns `(equip_new, left_name, right_name)`.
    """
    m = modal if modal is not None else detect_generic_pink_modal(image)
    y1 = m['y1'] if m is not None else 30
    left_hdr = ocr_text_lines(image[y1 + 70:y1 + 110, 420:580], scale=2, stretch=True).upper()
    right_hdr = ocr_text_lines(image[y1 + 70:y1 + 110, 840:1000], scale=2, stretch=True).upper()
    left_name = ocr_text_lines(image[y1 + 130:y1 + 168, 320:580], scale=2, stretch=True)
    right_name = ocr_text_lines(image[y1 + 130:y1 + 168, 740:1000], scale=2, stretch=True)
    # The catalog distinguishes White Bear and Final Draft even when OCR drops the ring name.
    left_name = _catalog_name(comparison_icon(image, m, left=True)) or left_name
    right_name = _catalog_name(comparison_icon(image, m)) or right_name

    # 1. Protected inherited / endgame UR BiS pieces (`夜空的神秘`, `终焉之戒`) are never replaced;
    #    cursed glass-cannon pieces (`无谋勇者戒指`, -57 DEF) are never equipped.
    if any(k in left_name for k in _PROTECTED_BIS_NAMES):
        return (False, left_name, right_name)
    if any(k in right_name for k in _PROTECTED_BIS_NAMES):
        return (True, left_name, right_name)
    if any(k in right_name for k in _FORBIDDEN_GEAR_NAMES):
        return (False, left_name, right_name)

    # 2. Explicit Defense+Basic-Attack weapon, shield, helmet & ring tier progression
    #    Match both header text (tolerating dropped leading chars like `武器` -> `器`) and tier tables.
    is_weapon = (
        any(k in left_hdr or k in right_hdr for k in ('武器', '器'))
        or _tier_lookup(left_name, _WEAPON_BUILD_TIERS) is not None
        or _tier_lookup(right_name, _WEAPON_BUILD_TIERS) is not None
    )
    is_shield = (
        any(k in left_hdr or k in right_hdr for k in ('盾',))
        or _tier_lookup(left_name, _SHIELD_BUILD_TIERS) is not None
        or _tier_lookup(right_name, _SHIELD_BUILD_TIERS) is not None
    )
    is_helmet = (
        any(k in left_hdr or k in right_hdr for k in ('头盔', '盔'))
        or _tier_lookup(left_name, _HELMET_BUILD_TIERS) is not None
        or _tier_lookup(right_name, _HELMET_BUILD_TIERS) is not None
    )
    is_ring = (
        any(k in left_hdr or k in right_hdr for k in ('戒指', '戒'))
        or _tier_lookup(left_name, _RING_BUILD_TIERS) is not None
        or _tier_lookup(right_name, _RING_BUILD_TIERS) is not None
    )
    if is_weapon:
        l_tier = _tier_lookup(left_name, _WEAPON_BUILD_TIERS)
        r_tier = _tier_lookup(right_name, _WEAPON_BUILD_TIERS)
        if l_tier is not None and r_tier is not None and l_tier != r_tier:
            return (r_tier > l_tier, left_name, right_name)
        if l_tier is not None and l_tier >= 90 and 'UR' not in right_hdr:
            return (False, left_name, right_name)
        if r_tier is not None and r_tier >= 90:
            return (True, left_name, right_name)
    elif is_shield:
        l_tier = _tier_lookup(left_name, _SHIELD_BUILD_TIERS)
        r_tier = _tier_lookup(right_name, _SHIELD_BUILD_TIERS)
        if l_tier is not None and r_tier is not None and l_tier != r_tier:
            return (r_tier > l_tier, left_name, right_name)
        # Never swap a defensive shield to a gun/shotgun that strips defense reduction
        if r_tier is not None and r_tier <= 10:
            return (False, left_name, right_name)
        if l_tier is not None and l_tier >= 85 and 'UR' not in right_hdr:
            return (False, left_name, right_name)
    elif is_helmet:
        l_tier = _tier_lookup(left_name, _HELMET_BUILD_TIERS)
        r_tier = _tier_lookup(right_name, _HELMET_BUILD_TIERS)
        if l_tier is not None and r_tier is not None and l_tier != r_tier:
            return (r_tier > l_tier, left_name, right_name)
    elif is_ring:
        l_tier = _tier_lookup(left_name, _RING_BUILD_TIERS)
        r_tier = _tier_lookup(right_name, _RING_BUILD_TIERS)
        if l_tier is not None and r_tier is not None and l_tier != r_tier:
            return (r_tier > l_tier, left_name, right_name)

    # 3. Fallback: read green (`▲ +N`) and red (`▼ -N`) diff pills + rarity tie-breaker
    roi = image[y1 + 190:min(720, y1 + 350), 890:1040].astype(np.int16)
    rv, gv, bv = roi[:, :, 0], roi[:, :, 1], roi[:, :, 2]
    green_px = int(((gv > 110) & (gv - rv > 30) & (gv - bv > 10)).sum())
    red_px = int(((rv > 130) & (rv - gv > 45) & (rv - bv > 45)).sum())
    if green_px > red_px + 80:
        return (True, left_name, right_name)
    if red_px > green_px + 80:
        return (False, left_name, right_name)
    rarity_rank = {'UR': 5, 'SSR': 4, 'SR': 3, 'R': 2, 'N': 1}
    l_rank = max((v for k, v in rarity_rank.items() if k in left_hdr), default=0)
    r_rank = max((v for k, v in rarity_rank.items() if k in right_hdr), default=0)
    if r_rank != l_rank:
        return (r_rank > l_rank, left_name, right_name)
    return (green_px >= red_px, left_name, right_name)


def should_equip_comparison(image, modal=None):
    """Decide whether to click `换上新装` vs `保留原装` on the `装备比较` modal."""
    return evaluate_equip_comparison(image, modal=modal)[0]


def choose_spell_card(image):
    """Choose best card index (`0..2`) in the 3-choice `选择1种法术` modal."""
    best_idx = 0
    best_score = -1.0
    for idx, (x1, y1, x2, y2) in enumerate(SPELL_CARDS):
        txt = ocr_text_lines(image[y1 + 78:y2 - 12, x1 + 10:x2 - 10], scale=2, stretch=False)
        score = 0.0
        if '回复' in txt or '生命' in txt:
            score += 350.0
        if '无视' in txt:
            score += 220.0
        if '降低' in txt or '减伤' in txt or '护盾' in txt:
            score += 180.0
        if '燃烧' in txt or '出血' in txt or '提高' in txt:
            score += 120.0
        pcts = [float(p) for p in re.findall(r'(\d+(?:\.\d+)?)\s*%', txt)]
        if pcts:
            score += max(pcts) * 0.5
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def is_deferred_endgame_boss(encounter, hud, depth, deepest_depth=None):
    """Return True for optional endgame traps like Depth 7's `剧作家·洛德` before endgame stats."""
    if not encounter:
        return False
    name = encounter.get('name', '') or ''
    text = encounter.get('text', '') or ''
    e_hp = encounter.get('hp') or 0
    p_def = hud.get('def') or 0
    p_atk = hud.get('atk') or 0
    endgame_ready = (deepest_depth or 0) >= 21 and p_def >= 180 and p_atk >= 240
    if any(k in name or k in text for k in ('剧作家', '洛德', '再演')):
        return not endgame_ready
    # Generic hidden-room trap guard (accounts for 蒙昧 100% HP = ~23k vs 痴愚 200% HP = ~46k)
    if not endgame_ready and (depth or 0) < 15 and e_hp >= 12000 and p_def < 180:
        return True
    if not endgame_ready and (depth or 0) < 20 and e_hp >= 30000 and p_def < 210:
        return True
    return False


_BONFIRE_CORE_DEPTHS = (1, 3, 5, 8, 11, 15, 18, 20, 25, 26, 28)


def _is_bonfire_warp_opt(opt):
    return '传送' in opt or '送至' in opt or '至深度' in opt


def _parse_warp_depth(opt):
    """Parse target depth integer (1..28) from bonfire warp text, fixing pixel-font confusions like `深度S` -> 5."""
    if not _is_bonfire_warp_opt(opt):
        return None
    if '深度' in opt:
        tail = opt.split('深度', 1)[1]
    elif '送至' in opt:
        tail = opt.split('送至', 1)[1]
    else:
        tail = opt.split('传送', 1)[1]
    fixed = tail.translate(str.maketrans({
        'S': '5', 's': '5', 'O': '0', 'o': '0', 'I': '1', 'l': '1', 'Z': '2', 'B': '8',
    }))
    m = re.search(r'(\d+)', fixed)
    if not m:
        return None
    digits = m.group(1)
    while len(digits) > 1 and int(digits) > 28:
        digits = digits[:-1]
    val = int(digits)
    return val if 1 <= val <= 28 else None


def _infer_bonfire_depths(options):
    """Parse bonfire warp options monotonically within 1..28 using lookahead bounds."""
    raw = [(i, _parse_warp_depth(opt)) for i, opt in enumerate(options) if _is_bonfire_warp_opt(opt)]
    parsed = []
    prev = 0
    n = len(raw)
    for k, (i, d) in enumerate(raw):
        hi = 28 - (n - 1 - k)
        for j in range(k + 1, n):
            dj = raw[j][1]
            if dj is not None and dj in _BONFIRE_CORE_DEPTHS and prev + (j - k) < dj <= 28:
                hi = min(hi, dj - (j - k))
        if d is not None and prev < d <= hi:
            chosen = d
        else:
            chosen = None
            if d is not None and d <= prev and d < 10:
                for step in (10, 20):
                    cand = d + step
                    if prev < cand <= hi:
                        chosen = cand
                        break
            if chosen is None and d in (1, 2):
                prefix = str(d)
                for bf in _BONFIRE_CORE_DEPTHS:
                    if prev < bf <= hi and str(bf).startswith(prefix):
                        chosen = bf
                        break
            if chosen is None:
                for bf in _BONFIRE_CORE_DEPTHS:
                    if prev < bf <= hi:
                        chosen = bf
                        break
            if chosen is None:
                chosen = min(hi, prev + 1)
        prev = chosen
        parsed.append((i, chosen))
    return parsed


def decide_floating_menu_action(
    options, encounter, hud, depth, deepest_depth, allow_risky=False,
    warp_target_depth=None, want_forge=False, want_shop=False, allow_free_train=True,
    force_fountain=False,
):
    """Choose `(action_kind, row_idx)` for an open board floating menu.

    `action_kind`: `'click'` (click `row_idx`) or `'leave'` (click leave / dismiss).
    """
    if not options:
        return ('leave', -1)
    # Strip stray CnOcr punctuation noise between characters (e.g. `开`门` -> `开门`, `|离开` -> `离开`).
    options = [re.sub(r'[|`\'".,;:!~^*_{}\[\]\s「」]+', '', o) for o in options]
    leave_idx = -1
    for i, opt in enumerate(options):
        if any(k in opt for k in ('离开', '高开', '螭开', '取消')):
            leave_idx = i
    # CnOcr occasionally drops the leading char on the bottom `离开` row (`['门', '开']` for `['开门', '离开']`).
    if leave_idx < 0 and len(options) >= 2 and options[-1] in ('开', '离', '高'):
        leave_idx = len(options) - 1

    # 1. Bonfire warp: warp to requested target (e.g. Depth 5 Mabel forge / Depth 1 key shop) or deeper floors
    warp_rows = _infer_bonfire_depths(options)
    if warp_target_depth is not None and depth is not None and warp_target_depth == depth and warp_rows:
        return ('leave', leave_idx)
    if warp_target_depth is not None and depth is not None and warp_target_depth != depth and warp_rows:
        for i, target_d in warp_rows:
            if target_d == warp_target_depth:
                return ('click', i)
        if warp_target_depth < depth:
            # Never warp forward while backtracking; pick closest lit bonfire <= target (or shallowest < depth).
            at_or_below = [(target_d, i) for i, target_d in warp_rows if target_d <= warp_target_depth]
            if at_or_below:
                return ('click', max(at_or_below)[1])
            below_cur = [(target_d, i) for i, target_d in warp_rows if target_d < depth]
            if below_cur:
                return ('click', min(below_cur)[1])
            return ('leave', leave_idx)
        # Advancing toward a specific target depth > current: step closer without overshooting.
        closer = [(target_d, i) for i, target_d in warp_rows if depth < target_d <= warp_target_depth]
        if closer:
            return ('click', max(closer)[1])
        return ('leave', leave_idx)
    best_warp = None
    for i, target_d in warp_rows:
        if depth is not None and target_d > depth:
            if best_warp is None or target_d > best_warp[0]:
                best_warp = (target_d, i)
    if best_warp is not None:
        # Bonfire warp menus list depths strictly ascending above `离开`. If tall-menu OCR garbled lower rows
        # while we already know a forward warp exists, jump directly to `leave_idx - 1` (the deepest unlocked bonfire).
        last_warp = leave_idx - 1
        parsed_map = dict(warp_rows)
        if (
            warp_target_depth is None
            and deepest_depth is not None
            and best_warp[0] < deepest_depth - 2
            and last_warp > best_warp[1]
            and last_warp not in parsed_map
        ):
            return ('click', last_warp)
        return ('click', best_warp[1])
    if warp_rows:
        return ('leave', leave_idx)

    # 1b. Never walk back down stairs unless explicitly backtracking
    if any(k in opt for opt in options for k in ('返回', '上一层', '阶梯')) or (encounter and encounter.get('is_stairs')):
        if warp_target_depth is not None and depth is not None and warp_target_depth < depth and leave_idx != 0:
            return ('click', 0)
        return ('leave', leave_idx)

    # 2. Combat menu: refuse early hidden endgame bosses (剧作家·洛德), verify combat safety mathematically
    fight_idx = None
    for i, opt in enumerate(options):
        if '战斗' in opt or '挑战' in opt:
            fight_idx = i
            break
    # Fallback when CnOcr drops `战斗` on row 0 (`['', '离开']`) while encounter card shows an enemy
    if (
        fight_idx is None
        and encounter and encounter.get('is_enemy')
        and leave_idx > 0
        and not any(k in options[0] for k in ('拾', '取', '开', '门', '箱', '刮', '查', '读', '拉', '燃', '进', '换', '给', '谈', '破', '喝', '泉', '传', '返'))
    ):
        fight_idx = 0
    if fight_idx is not None:
        # Depth 27 Mabel rematch NPC menu (`['交谈', '魔法研修', '购买道具', '锻造', '邀舞（挑战）', '离开']`):
        # Her encounter card has no enemy stats (`is_enemy=False`). Shop first if wanted, then accept `邀舞（挑战）`.
        ename_raw = (encounter or {}).get('name') or ''
        is_mabel_invite = (
            (depth or 0) >= 15
            and (
                '邀舞' in options[fight_idx]
                or (
                    '挑战' in options[fight_idx]
                    and (any(k in ename_raw for k in ('梅贝尔', '梅贝', '梅尔', '梅Q'))
                         or ('梅' in ename_raw and not any(k in ename_raw for k in ('丽', '菲', '利'))))
                )
            )
        )
        if is_mabel_invite:
            if want_forge:
                for i, opt in enumerate(options):
                    if '锻造' in opt:
                        return ('click', i)
            if want_shop:
                for i, opt in enumerate(options):
                    if '购买' in opt or '买道' in opt:
                        return ('click', i)
            return ('click', fight_idx)
        if encounter and encounter.get('is_enemy') and not is_deferred_endgame_boss(encounter, hud, depth, deepest_depth=deepest_depth):
            # Depth 2 portal ambush (`梅丽菲利亚`, 1-row `['接受挑战']`) cannot be dismissed by clicking outside.
            if (
                len(options) == 1
                and '挑战' in options[0]
                and depth is not None and depth <= 5
                and '梅丽菲利亚' in (encounter.get('name') or '')
            ):
                return ('click', fight_idx)
            # Mabel boss fight (Depth >= 15): win by defending/evading until she summons 3 familiars,
            # then defeating the 3 familiars (never attacking Mabel's body). Always allow entering her fight.
            ename = encounter.get('name') or ''
            is_mabel = any(k in ename for k in ('梅贝尔', '梅贝', '梅Q尔')) or ('梅' in ename and not any(k in ename for k in ('丽', '菲', '利')))
            if (depth or 0) >= 15 and is_mabel:
                return ('click', fight_idx)
            est = estimate_encounter(hud, encounter)
            is_mandatory_meri = (
                len(options) == 1
                and '挑战' in options[0]
                and '梅丽菲利亚' in (encounter.get('name') or '')
                and est is not None
                and hud.get('hp')
                and hud.get('bag_stock') is None
                and (est.get('check_bag') or est['est_hp_loss'] < hud['hp'] * 1.6)
            )
            if est and (
                est['safe']
                or is_mandatory_meri
                or ((allow_risky or (len(options) == 1 and '挑战' in options[0])) and est['winnable'])
            ):
                return ('click', fight_idx)
        return ('leave', leave_idx)

    # 3. Fountain: in-run souls do not reduce take-home Observer Souls, so heal proactively below 85% HP.
    for i, opt in enumerate(options):
        if '泉水' in opt:
            price = fountain_price(opt)
            ratio = hud.get('hp_ratio', 1)
            if price and (hud.get('soul') or 0) >= price and ratio < (1 if force_fountain else 0.85):
                return ('click', i)
            return ('leave', leave_idx)

    # 4. NPC menus (`交谈 / 魔法研修 / 索斯学会法术 / 购买道具 / 锻造 / 离开`): save souls for Vorpal UR!
    if any(k in opt for opt in options for k in ('研修', '法术', '购买', '买道', '锻造')):
        if want_forge:
            for i, opt in enumerate(options):
                if '锻造' in opt:
                    return ('click', i)
        if want_shop:
            for i, opt in enumerate(options):
                if '购买' in opt or '买' in opt:
                    return ('click', i)
        if allow_free_train:
            for i, opt in enumerate(options):
                if '研修' in opt:
                    return ('click', i)
        return ('leave', leave_idx)

    # 5. Locked door / sealed chest without required key (e.g. `需要白兔钥匙x1`)
    top = options[0]
    keys = hud.get('keys') or {}
    if '需要' in top or '露要' in top:
        return ('leave', leave_idx)
    is_door_open = any(k in top for k in ('开门', '丹门', '升门', '井门')) or (
        bool(encounter and encounter.get('is_locked')) and leave_idx > 0
        and ('门' in top or (len(top) <= 3 and any(k in top for k in ('开', '丹', '升', '井'))))
    )
    if is_door_open or '打开宝箱' in top or '打开宝' in top or ('宝箱' in top and leave_idx > 0):
        key, count = key_requirement(top)
        if not key and is_door_open:
            key, count = key_requirement((encounter or {}).get('text', ''))
        if key and (keys.get(key) or 0) < count:
            return ('leave', leave_idx)
        if not key and any(k in top for k in ('消耗', '钥', '×')):
            return ('leave', leave_idx)
        return ('click', 0)
    # Fallback when CnOcr drops or garbles `开门`/`打开宝箱` (e.g. `['', '离开']`, `['ii', '开']`) on an unlockable door/chest.
    top_has_cjk = any('\u4e00' <= ch <= '\u9fff' for ch in top)
    if (not top or (not top_has_cjk and len(top) <= 4)) and leave_idx > 0 and encounter and encounter.get('is_locked'):
        key, count = key_requirement(encounter.get('text', ''))
        if key and (keys.get(key) or 0) >= count:
            return ('click', 0)
        return ('leave', leave_idx)

    # 6. Always-good actions: prefer lever/loot/exchange/interact over generic `交谈` (which often re-opens the menu).
    # Include second-char roots because CnOcr frequently drops the leading character (`调查蓝熊` -> `查蓝熊`, `搜刮` -> `攫刮`).
    for keywords in (
        (
            '拉下', '铜柄', '点燃', '搜刮', '刮', '阅读', '读', '拾取', '拾', '取',
            '调查', '查看', '查', '蓝熊', '进入', '开启', '启', '献祭', '祭',
            '兑换', '交换', '给予', '破坏', '喝', '拉', '燃',
        ),
        ('交谈',),
    ):
        for i, opt in enumerate(options):
            if i != leave_idx and any(k in opt for k in keywords):
                return ('click', i)

    return ('leave', leave_idx)


def depth28_boss_alive(image):
    """Return True if Siegfried's glowing orange iris is still visible on Depth 28 tiles (2,3)/(3,3)."""
    if image is None or image.shape[0] < 360 or image.shape[1] < 660:
        return True
    eye_px = 0
    for pos in ((2, 3), (3, 3)):
        t = tile_crop(image, *pos)
        eye_px += int(((t[:, :, 0] > 185) & (t[:, :, 1] > 100) & (t[:, :, 2] < 105)).sum())
    return eye_px >= 35


def normalize_depth28_grid(grid, floor_mem=None):
    """Normalize fixed Depth 28 (深度 ???) crimson arena tiles so blood-tendril floors never block BFS."""
    g = [list(row) for row in grid]
    boss_defeated = bool((floor_mem or {}).get('boss_defeated'))
    boss_alive = (not boss_defeated) and (g[2][3] != 'floor' or g[3][3] != 'floor')
    center_walk = {(4, 2), (4, 3), (4, 4), (5, 2), (5, 3), (5, 4), (6, 2), (6, 3), (6, 4)}
    if not boss_alive:
        center_walk = center_walk | {
            (1, 2), (1, 4), (2, 2), (2, 3), (2, 4), (2, 5), (3, 2), (3, 3), (3, 4), (3, 5),
        }
    for r, c in center_walk:
        if g[r][c] == 'wall':
            g[r][c] = 'floor'
    if not boss_alive:
        for r, c in ((2, 3), (3, 3)):
            if g[r][c] != 'player':
                g[r][c] = 'floor'
    else:
        for r, c in ((2, 3), (3, 3)):
            if g[r][c] in ('wall', 'floor'):
                g[r][c] = 'boss'
    if g[1][3] == 'wall':
        g[1][3] = 'entity'
    return g, boss_alive


# Independently verified structural layouts (Depth 4, 10, 11 only; Depth 23-28 intentionally omitted).
# Hints ONLY influence inspection tie-break ordering inside `touch`; they NEVER authorize clicks, combat, or spending.
_VERIFIED_FLOOR_LAYOUTS = {
    4: (
        {
            'id': 'd4_boss_vault',
            'fingerprint': '###P#####.#..#.##.#..#.##.#..#.##D#D##D#..F.....#......##.#S....',
            'inspect_order': ((7, 7), (5, 4), (5, 5), (5, 6), (5, 7), (6, 4), (6, 6), (4, 1), (4, 3), (4, 6)),
        },
    ),
    10: (
        {
            'id': 'd10_boss_vault',
            'fingerprint': '###P#####.#..#.##.#..#.##.#..#.##D#D##D##.F....#..#..#....#S.#..',
            'inspect_order': ((7, 7), (5, 5), (6, 2), (6, 4), (6, 6), (6, 7), (4, 1), (4, 3), (4, 6)),
        },
    ),
    11: (
        {
            'id': 'd11_symmetry_hall',
            'fingerprint': '##P#####.......###....###..##.#....F.....##..##...#...#.###BS.##',
            'inspect_order': ((1, 6), (3, 1), (1, 0), (4, 2), (5, 4), (4, 0), (1, 1), (2, 2), (1, 4), (1, 5), (4, 5), (4, 7)),
        },
    ),
}


def match_floor_layout_hint(depth, grid):
    """Return a unique matching structural layout hint for Depth 4/10/11, or None on conflict/ambiguity."""
    candidates = _VERIFIED_FLOOR_LAYOUTS.get(depth)
    if not candidates:
        return None
    live_fp = floor_layout_fingerprint(grid)
    if len(live_fp) != 64:
        return None
    hits = []
    for tpl in candidates:
        if layout_matches(tpl['fingerprint'], grid):
            s_w = {i for i, ch in enumerate(tpl['fingerprint']) if ch == '#'}
            l_w = {i for i, ch in enumerate(live_fp) if ch == '#'}
            score = len(s_w & l_w) / float(len(s_w | l_w)) if (s_w | l_w) else 0.0
            hits.append((score, tpl))
    if not hits:
        return None
    hits.sort(key=lambda pair: pair[0], reverse=True)
    if len(hits) >= 2 and (hits[0][0] - hits[1][0]) < 0.08:
        return None
    return hits[0][1]


def choose_next_board_target(
    grid, player_pos, depth, deepest_depth, floor_mem, hud,
    warp_target_depth=None, frontier_deaths=0, no_backtrack_depths=(),
):
    """Select the highest-priority reachable tile `(r, c, reason)` on the 8x8 board, or None.

    `floor_mem` tracks per-floor state:
      - `done`: set of `(r, c)` already interacted / depleted / looted
      - `walls`: set of `(r, c)` confirmed impassable
      - `walkable`: set of `(r, c)` confirmed walkable (e.g. looted corpse)
      - `deferred_enemies`: dict `(r, c) -> {'hp', 'atk', 'def'}`
      - `locked_doors`: set of `(r, c)` waiting for keys
      - `fountains`: set of `(r, c)` usable fountains
    """
    if player_pos is None:
        return None
    done = floor_mem.get('done', set()) | floor_mem.get('skipped', set())
    walls = floor_mem.get('walls', set())
    locked = floor_mem.get('locked_doors', set())
    locked_chests = floor_mem.get('locked_chests', set())
    done_corpses = {
        p for p in floor_mem.get('done', set())
        if grid[p[0]][p[1]] == 'corpse' and p not in walls and p not in locked
    }
    walkable = (floor_mem.get('walkable', set()) - (locked - locked_chests)) | locked_chests | done_corpses
    # Depth 7 optional endgame white boss (`剧作家·洛德`) at (2, 6) guards the top-right vault behind blood door (3, 6):
    # ignore both early on, then unlock once deepest_depth >= 21 with endgame stats to claim the UR ring.
    allow_d7_vault = (
        (deepest_depth or 0) >= 21
        and (hud.get('def') or 0) >= 180
        and (hud.get('atk') or 0) >= 240
    )
    if (
        depth == 7
        and not allow_d7_vault
        and grid[2][6] in ('enemy', 'boss', 'entity')
        and grid[3][5] == 'wall'
        and grid[3][7] == 'wall'
        and sum(grid[r][c] in ('chest', 'book') for r in range(3) for c in range(5, 8)) >= 3
    ):
        done = done | {(2, 6), (3, 6)}
        walls = walls | {(2, 6), (3, 6)}
        walkable = walkable - {(2, 6), (3, 6)}
    # Final hidden chamber (`深度 ???`, depth == 28): fixed arena layout.
    # Outer blood-vine ring (except top final portal (0,3) and bottom bonfire (7,3)), corner bone pillars,
    # and decorative meat/candle props are non-walkable walls. While Siegfried is alive, his 2x3 eye body
    # occupies (2,2)..(3,4); once defeated, the center clears straight to the iron maiden (1,3) and portal (0,3).
    if depth == 28:
        grid, boss_alive = normalize_depth28_grid(grid, floor_mem)
        fixed_walls = {
            (r, c) for r in range(GRID_SIZE) for c in range(GRID_SIZE)
            if (r in (0, GRID_SIZE - 1) or c in (0, GRID_SIZE - 1)) and (r, c) not in ((0, 3), (7, 3))
        } | {
            (1, 1), (1, 5), (1, 6),
            (2, 1), (2, 6),
            (3, 1), (3, 6),
            (4, 1), (5, 1), (5, 5), (5, 6),
            (6, 1), (6, 5), (6, 6),
        }
        if boss_alive:
            fixed_walls = fixed_walls | {(1, 2), (1, 4), (2, 2), (2, 4), (2, 5), (3, 2), (3, 4), (3, 5)}
        walls = (walls | fixed_walls) - {(0, 3), (1, 3), (2, 3), (3, 3), (7, 3)}
        done = done | fixed_walls
        center_walk = {(4, 2), (4, 3), (4, 4), (5, 2), (5, 3), (5, 4), (6, 2), (6, 3), (6, 4)}
        if not boss_alive:
            center_walk = center_walk | {(1, 2), (1, 3), (1, 4), (2, 2), (2, 3), (2, 4), (2, 5), (3, 2), (3, 3), (3, 4), (3, 5)}
        walkable = (walkable | center_walk) - fixed_walls - ({(1, 3), (2, 3), (3, 3), (4, 5)} if boss_alive else {(0, 3), (4, 5)})
    stairs_mem = floor_mem.get('stairs', set())
    portals_mem = floor_mem.get('portals', set())
    deferred = floor_mem.get('deferred_enemies', {})
    fountains = floor_mem.get('fountains', set())
    stable_tiles = floor_mem.get('tiles', {})
    # Floating board toasts (e.g. `生命值已满，无需拾取`) hover above Grimm and briefly turn confirmed
    # floor/open-door tiles into `entity`; keep them walkable and never chase them as interactive targets.
    toast_floors = {
        p for p, sk in stable_tiles.items()
        if sk in ('floor', 'door_open') and grid[p[0]][p[1]] == 'entity'
        and p not in walls and p not in locked
    }

    walk_dist, touch = find_reachable(grid, player_pos, extra_walkable=walkable | fountains | toast_floors, extra_blocked=walls)
    if not touch:
        return None
    # Multi-tile bosses (2x3 / 3x3): if an edge tile (e.g. legs/wings) failed clicks without being a brick wall,
    # expose adjacent entity tiles directly behind it (e.g. the boss's clickable center body)
    extra_boss_touch = {}
    for (er, ec), ed in touch.items():
        if grid[er][ec] in ('entity', 'boss') and (er, ec) in done and (er, ec) not in walls and (er, ec) not in locked:
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nr, nc = er + dr, ec + dc
                if 0 <= nr < GRID_SIZE and 0 <= nc < GRID_SIZE and grid[nr][nc] in ('entity', 'boss'):
                    np_pos = (nr, nc)
                    if np_pos not in touch and np_pos not in walls:
                        if np_pos not in extra_boss_touch or ed + 1 < extra_boss_touch[np_pos]:
                            extra_boss_touch[np_pos] = ed + 1
    if extra_boss_touch:
        touch = dict(touch)
        touch.update(extra_boss_touch)

    valid_portals = {
        p for p in portals_mem
        if p != player_pos and grid[p[0]][p[1]] not in WALKABLE
    }

    def dist(pos):
        return touch.get(pos, 999)

    layout_hint = match_floor_layout_hint(depth, grid)
    hint_rank = {pos: i for i, pos in enumerate(layout_hint['inspect_order'])} if layout_hint else {}

    def hint_idx(pos):
        return hint_rank.get(pos, 999)

    # 0. Deliberate bonfire warp / stair backtrack (e.g. Depth 5/13 Mabel forge, Depth 15 Nero Shield, Depth 7 UR ring, Depth 1 keys)
    if warp_target_depth is not None and depth is not None and depth != warp_target_depth:
        # When destination is directly 1 floor below (e.g. Depth 8 -> Depth 7), prefer stairs straight down over bonfire warp.
        if warp_target_depth == depth - 1 and (depth - 1) not in no_backtrack_depths:
            stairs = [p for p in touch if grid[p[0]][p[1]] == 'stairs' or p in stairs_mem]
            if stairs:
                p = min(stairs, key=dist)
                return (p[0], p[1], 'stairs_backtrack')
        bonfires = [p for p in touch if grid[p[0]][p[1]] == 'bonfire_lit' and p not in done]
        if bonfires:
            p = min(bonfires, key=dist)
            return (p[0], p[1], 'bonfire_warp')
        if player_pos not in done and (
            floor_mem.get('tiles', {}).get(player_pos) == 'bonfire_lit'
            or (
                floor_mem.get('tiles', {}).get(player_pos) is None
                and depth in (1, 5, 25, 26, 28)
            )
        ):
            return (player_pos[0], player_pos[1], 'bonfire_warp_underfoot')
        unlit_bf = [p for p in touch if grid[p[0]][p[1]] == 'bonfire_unlit' and p not in done]
        if unlit_bf:
            p = min(unlit_bf, key=dist)
            return (p[0], p[1], 'bonfire_light')
        # If no bonfire on this floor (e.g. Depth 4), step back via stairs unless depth-1 already lacked a backtrack route.
        if warp_target_depth < depth and (depth - 1) not in no_backtrack_depths:
            stairs = [p for p in touch if grid[p[0]][p[1]] == 'stairs' or p in stairs_mem]
            if stairs:
                p = min(stairs, key=dist)
                return (p[0], p[1], 'stairs_backtrack')
        if warp_target_depth > depth:
            portals = [p for p in touch if p != player_pos and (grid[p[0]][p[1]] == 'portal_open' or p in valid_portals)]
            if portals:
                p = min(portals, key=dist)
                return (p[0], p[1], 'portal_climb')

    # 1. Fast climb back after respawn or completed detour (`depth < deepest_depth`)
    # If we just died on the frontier floor (`depth == deepest_depth - 1` and `frontier_deaths >= 1`),
    # finish clearing uncleared rooms/equipment on this floor before rematching!
    skip_fast_climb = (
        frontier_deaths >= 1
        and depth is not None
        and deepest_depth is not None
        and depth == deepest_depth - 1
    )
    if warp_target_depth is None and not skip_fast_climb and depth is not None and deepest_depth is not None and depth < deepest_depth:
        bonfires = [p for p in touch if grid[p[0]][p[1]] == 'bonfire_lit' and p not in done]
        if bonfires:
            p = min(bonfires, key=dist)
            return (p[0], p[1], 'bonfire_warp')
        lay = floor_mem.get('layout') or ''
        underfoot_is_bonfire = (
            floor_mem.get('tiles', {}).get(player_pos) == 'bonfire_lit'
            or (len(lay) == 64 and lay[player_pos[0] * GRID_SIZE + player_pos[1]] == 'B')
        )
        if player_pos not in done and underfoot_is_bonfire:
            return (player_pos[0], player_pos[1], 'bonfire_warp_underfoot')
        portals = [p for p in touch if p != player_pos and (grid[p[0]][p[1]] == 'portal_open' or p in valid_portals)]
        if portals:
            p = min(portals, key=dist)
            return (p[0], p[1], 'portal_climb')
        # After warping onto an unmemorized bonfire floor, Grimm stands directly on it so grid marks it `'player'`
        if (
            player_pos not in done
            and not lay
            and floor_mem.get('tiles', {}).get(player_pos) is None
            and depth in (1, 3, 5, 7, 8, 11, 13, 15, 18, 20, 23, 25, 26, 28)
        ):
            return (player_pos[0], player_pos[1], 'bonfire_warp_underfoot')

    # 2. Always light unlit bonfires immediately (+20% HP + warp checkpoint)
    unlit = [p for p in touch if grid[p[0]][p[1]] == 'bonfire_unlit' and p not in done]
    if unlit:
        p = min(unlit, key=dist)
        return (p[0], p[1], 'bonfire_light')

    # 2b. On resume/respawn next to an already-lit bonfire not yet checked this session, warp straight to deepest bonfire
    if warp_target_depth is None and (depth is None or depth < 28):
        lit_bf = [p for p in touch if grid[p[0]][p[1]] == 'bonfire_lit' and p not in done]
        if lit_bf:
            p = min(lit_bf, key=dist)
            return (p[0], p[1], 'bonfire_warp')

    # Clear free resources before spending keys or HP. Simulate removing just one blocker.
    def unlocks(pos):
        trial = [list(row) for row in grid]
        trial[pos[0]][pos[1]] = 'floor'
        _, after = find_reachable(trial, player_pos, walkable | fountains, walls)
        new = [grid[r][c] for r, c in after.keys() - touch.keys() - done - locked]
        progress = any(k in ('lever', 'portal_open', 'bonfire_unlit') for k in new)
        loot = sum(k in ('key', 'pickup', 'book', 'corpse', 'chest', 'npc') for k in new)
        return progress, loot

    def eff_kind(pos):
        k = grid[pos[0]][pos[1]]
        sk = stable_tiles.get(pos)
        if sk in _SOFT_INTERACTIVE and sk != 'entity' and k in _SOFT_INTERACTIVE:
            return sk
        return k

    entities = [p for p in touch if grid[p[0]][p[1]] in INTERACTIVE
                and p not in done and p not in stairs_mem and p not in valid_portals and p not in deferred
                and p not in locked and p not in fountains and p not in toast_floors]
    levers = [p for p in touch if grid[p[0]][p[1]] == 'lever' and p not in done]
    goal = floor_mem.get('approach_goal')
    if goal and ((goal[2] == 'explore_entity' and goal[:2] in entities)
                 or (goal[2] == 'pull_lever' and goal[:2] in levers)):
        return goal
    blood_events = [
        p for p in floor_mem.get('blood_events', set())
        if p in touch and p not in done and grid[p[0]][p[1]] in ('blood', 'player')
    ]
    free = [p for p in entities if eff_kind(p) not in ('enemy', 'boss', 'door', 'chest')] + blood_events
    if free:
        p = min(free, key=lambda pos: (eff_kind(pos) not in ('key', 'pickup', 'book'), dist(pos)))
        return (*p, 'explore_entity')

    if levers:
        return (*min(levers, key=dist), 'pull_lever')

    portals = [p for p in touch if p != player_pos and (grid[p[0]][p[1]] == 'portal_open' or p in valid_portals)]
    gates = [p for p in entities if eff_kind(p) in ('door', 'chest')]
    if gates:
        p = max(gates, key=lambda pos: (unlocks(pos), eff_kind(pos) == 'door', -hint_idx(pos), -dist(pos)))
        return (*p, 'explore_entity')

    # Full-clear policy: inspect every reachable enemy/boss and clear all safe & worthwhile winnable guards
    # BEFORE stepping into an open portal so no souls, keys, orbs, or chests are left behind.
    unknown = [p for p in entities if eff_kind(p) in ('enemy', 'boss')]
    if unknown:
        p = max(unknown, key=lambda pos: (unlocks(pos), eff_kind(pos) != 'boss', -hint_idx(pos), -dist(pos)))
        return (*p, 'explore_entity')

    # Compare known guards on the same HUD. Never treat an unreadable or lethal fight as a fallback.
    safe, risky_clear, risky_block = [], [], []
    heal_first = check_bag = False
    cur_hp = hud.get('hp') or 0
    for pos, enemy in deferred.items():
        if pos not in touch or pos in done or grid[pos[0]][pos[1]] not in ('entity', 'enemy', 'boss'):
            continue
        if is_deferred_endgame_boss(enemy, hud, depth, deepest_depth=deepest_depth):
            continue
        est = estimate_encounter(hud, enemy)
        if not est:
            continue
        progress, loot = unlocks(pos)
        cost = (not progress, -loot, est['est_hp_loss'], dist(pos), pos)
        if est['safe']:
            safe.append(cost)
        else:
            worth_clearing = progress or loot > 0 or (cur_hp > 0 and est['est_hp_loss'] < cur_hp * 0.50)
            if est.get('check_bag') and (worth_clearing or not portals):
                check_bag = True
            elif est['winnable'] and (not frontier_deaths or hud.get('hp_ratio', 1) >= 0.80):
                if worth_clearing:
                    risky_clear.append(cost)
                else:
                    risky_block.append(cost)
            elif hud.get('max_hp') and (worth_clearing or not portals):
                full_est = estimate_encounter(dict(hud, hp=hud['max_hp']), enemy)
                if full_est and full_est['winnable']:
                    heal_first = True
    if safe:
        return (*min(safe)[-1], 'fight_safe_deferred')

    risky = risky_clear if (risky_clear or portals) else risky_block
    if (heal_first and hud.get('hp_ratio', 1) < 1) or (risky and hud.get('hp_ratio', 1) < 0.85):
        prices = floor_mem.get('fountain_prices', {})
        avail = [(prices.get(p, 20), dist(p), p) for p in fountains if p in touch
                 and fountain_usable(floor_mem, p, hud, force_heal=True)]
        if avail:
            return (*min(avail)[-1], 'fountain_heal_boss')
    if check_bag and not risky:
        return (*player_pos, 'check_bag')
    if heal_first and not risky and hud.get('hp_ratio', 1) < 0.72 and not hud.get('bag_heal_empty'):
        return (*player_pos, 'bag_heal')
    if risky:
        return (*min(risky)[-1], 'fight_boss_or_gatekeeper')

    # Never climb forward through a portal while actively backtracking to a shallower detour floor.
    backtracking = warp_target_depth is not None and depth is not None and warp_target_depth < depth
    if portals and not backtracking:
        return (*min(portals, key=dist), 'portal_advance')

    # 9. Probe beyond a previously inspected prop (including levers/pickups/keys/books/portals behind an empty corpse),
    # never crossing an unverified enemy/wall/locked door, and never entering an upward portal while backtracking.
    attempts = floor_mem.get('attempts', {})
    escape_targets = {
        'floor', 'pickup', 'key', 'book', 'door_open', 'door',
        'lever', 'bonfire_unlit', 'bonfire_lit', 'chest', 'corpse', 'npc',
    }
    if not backtracking:
        escape_targets.add('portal_open')
    escape_cands = []
    for (er, ec), ed in touch.items():
        if (er, ec) in deferred:
            continue
        if grid[er][ec] in ('entity', 'corpse', 'chest', 'pickup', 'book') and (er, ec) in done and (er, ec) not in walls and (er, ec) not in locked:
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                for step in (1, 2):
                    nr, nc = er + dr * step, ec + dc * step
                    if 0 <= nr < GRID_SIZE and 0 <= nc < GRID_SIZE:
                        np_pos = (nr, nc)
                        if np_pos in walls or np_pos in locked or (backtracking and np_pos in valid_portals):
                            break
                        kind = grid[nr][nc]
                        if kind in escape_targets and np_pos not in walk_dist and (np_pos not in done or kind in WALKABLE) and attempts.get(np_pos, 0) < 1:
                            escape_cands.append((ed + step, np_pos))
                            break
                        if kind not in WALKABLE:
                            break
    if escape_cands:
        escape_cands.sort()
        pos = escape_cands[0][1]
        return (pos[0], pos[1], 'escape_prop')

    return None
