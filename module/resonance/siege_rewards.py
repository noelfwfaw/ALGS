"""Read material quantities from the horizontally scrolling Siege settlement."""

import re

import cv2
import numpy as np

from module.resonance import assets
from module.resonance.material_plan import MATERIALS
from module.resonance.ocr import ResonanceOcr


REWARD_STRIP = (721, 426, 1230, 522)
QUANTITY = ResonanceOcr((0, 0, 0, 0), alphabet='0123456789', name='Siege reward quantity')


def reward_shift(before, after):
    """Accept a leftward scroll only when the old and new views share the same pixels."""
    if cv2.absdiff(before, after).mean() < 1:
        return 0
    # Exclude the viewport's shaded edges and reject shifts beyond our overlap.
    match = cv2.matchTemplate(after[8:78, 18:440], before[8:78, 285:440], cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, _) = cv2.minMaxLoc(match)
    shift = 267 - x
    if shift <= 0 or score < 0.94:
        return None
    end = before.shape[1] - 18
    if cv2.absdiff(before[:, shift + 18:end], after[:, 18:end - shift]).mean() > 4:
        return None
    return shift


def reward_tiles(strip):
    # Every tile has a bright rarity band and a dark gutter.
    bands = (strip[-4:-1].max(axis=2) > 100).sum(axis=0) >= 2
    edges = np.flatnonzero(np.diff(np.r_[False, bands, False]))
    return [(int(left), int(right)) for left, right in zip(edges[::2], edges[1::2]) if right - left > 4]


def reward_material(tile, templates):
    gray = cv2.cvtColor(tile, cv2.COLOR_RGB2GRAY)
    icon = cv2.resize(gray, (72, 72), interpolation=cv2.INTER_AREA)[5:58, 5:67]
    scores = sorted(
        (cv2.matchTemplate(icon, template, cv2.TM_CCOEFF_NORMED).max(), key)
        for key, template in templates.items()
    )
    score, key = scores[-1]
    if score >= 0.82 and score - scores[-2][0] >= 0.10:
        return key, True
    return None, score < 0.72


def read_rewards(strip):
    """Return material totals after coverage is proven, or None if the read is uncertain."""
    tiles = reward_tiles(strip)
    if (not tiles or tiles[0][0] > 12 or any(not 94 <= right - left <= 98 for left, right in tiles)
            or any(not 103 <= next_left - left <= 107 for (left, _), (next_left, _) in zip(tiles, tiles[1:]))):
        return None
    templates = {
        key: cv2.cvtColor(getattr(assets, 'TEMPLATE_OP_DROP_' + key.upper()).image, cv2.COLOR_RGB2GRAY)
        for key in MATERIALS
    }
    rewards = {}
    for left, right in tiles:
        tile = strip[:, left:right]
        key, certain = reward_material(tile, templates)
        if not certain:
            return None
        if key is None:
            continue
        text = QUANTITY.ocr(tile[76:92, 40:-1], direct_ocr=True)
        check = QUANTITY.ocr(tile[77:91, 46:], direct_ocr=True)
        if text != check or not re.fullmatch(r'[1-9][0-9]{0,5}', text):
            return None
        rewards[key] = rewards.get(key, 0) + int(text)
    return rewards


def scan_rewards(ui):
    if (not ui.wait_until_still(REWARD_STRIP, timeout=4, threshold=1, skip_first_screenshot=False)
            or not ui.operation_victory_ready()):
        return None
    before = strip = ui.image_crop(REWARD_STRIP)
    unchanged = 0
    for _ in range(10):
        ui.device.swipe((1090, 476), (930, 476), duration=0.6, name='SIEGE_REWARD_SCROLL')
        if (not ui.wait_until_still(REWARD_STRIP, timeout=4, threshold=1, skip_first_screenshot=False)
                or not ui.operation_victory_ready()):
            return None
        after = ui.image_crop(REWARD_STRIP)
        shift = reward_shift(before, after)
        if shift is None:
            return None
        if not shift:
            unchanged += 1
            if unchanged == 2:
                return read_rewards(strip)
            continue
        unchanged = 0
        # Splice inside the overlap so the viewport edge never clips a counted tile.
        seam = (before.shape[1] - shift) // 2
        strip = np.concatenate((strip[:, :strip.shape[1] - before.shape[1] + shift + seam], after[:, seam:]), axis=1)
        before = after
    return None
