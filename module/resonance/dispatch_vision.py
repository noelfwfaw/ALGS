"""Read owned and awarded dispatch materials from their respective screens."""

import re

import cv2
import numpy as np

from module.resonance import assets
from module.resonance.dispatch_stock import DISPATCH_MATERIALS
from module.resonance.ocr import ResonanceOcr


DIGITS = '0123456789'
PREVIEW_ITEM_BOX = (976, 475, 1062, 560)


def item_template(key):
    return getattr(assets, f'TEMPLATE_DISPATCH_ITEM_{key.upper()}')


def detail_button(key):
    return getattr(assets, f'DISPATCH_DETAIL_{key.upper()}')


def material_slot(image, key, card_ranges):
    template = getattr(assets, f'TEMPLATE_DISPATCH_SMALL_{key.upper()}')
    slots = [
        idx for idx, (x, _) in enumerate(card_ranges)
        if template.match(image[295:344, x + 116:x + 177], similarity=0.84)
    ]
    return slots[0] if len(slots) == 1 else None


def _read_number(image, area, positive=False, multiplier=False):
    x1, y1, x2, y2 = area
    alphabet = DIGITS + 'x×' if multiplier else DIGITS
    result = ResonanceOcr(area, alphabet=alphabet, name='Dispatch quantity').ocr(image)
    check = ResonanceOcr((x1 - 2, y1 - 1, x2 + 2, y2 + 1), alphabet=alphabet,
                         use_preprocess=True, name='Dispatch quantity check').ocr(image)
    if multiplier:
        if not (result.startswith(('x', '×')) or check.startswith(('x', '×'))):
            return None
        result, check = re.sub(r'^[x×]', '', result), re.sub(r'^[x×]', '', check)
    if not re.fullmatch(r'[0-9]{1,10}', result):
        return None
    value = int(result)
    if check == result and (value > 0 or not positive):
        return value
    return None


def read_owned_material(image):
    # The right-aligned number moves with its length. The widest gap is after the colon.
    x, y = 850, 208
    gray = cv2.cvtColor(image[y:227, x:1018], cv2.COLOR_RGB2GRAY)
    columns = np.flatnonzero((gray > 110).sum(axis=0) > 1)
    gaps = np.diff(columns)
    if not gaps.size or not 9 <= gaps.max() <= 19 or columns[-1] < 150:
        return None
    start = columns[gaps.argmax() + 1]
    return _read_number(image, (x + start - 3, y - 1, x + columns[-1] + 5, 228))


def read_dispatch_report(image):
    rewards = {}
    rows = assets.TEMPLATE_DISPATCH_REPORT_ROW.match_multi(image[85:611, 960:1060], similarity=0.82)
    if not rows:
        return None
    coin = item_template('coin')
    for row in rows:
        y = row.area[1] + 85
        item = image[y + 27:y + 119, 853:950]
        matches = [key for key in DISPATCH_MATERIALS if item_template(key).match(item, similarity=0.82)]
        if not matches and coin.match(image[y + 27:y + 119, 850:1050], similarity=0.85):
            continue
        if len(matches) != 1:
            return None
        key = matches[0]
        # Read the material label from its own column, to the left of the credit reward.
        value = _read_number(image, (873, y + 118, 929, y + 144), positive=True, multiplier=True)
        if value is None:
            return None
        rewards[key] = rewards.get(key, 0) + value
    return rewards
