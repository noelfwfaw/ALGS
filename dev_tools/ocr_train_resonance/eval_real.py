# -*- coding: utf-8 -*-
"""Evaluate Resonance dedicated ONNX OCR vs legacy cnocr/azur_lane on real screenshots.

Usage:
    toolkit\\python.exe -B -m dev_tools.ocr_train_resonance.eval_real
"""

import argparse
import os
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from module.config.server import set_server

set_server('resonance')

from module.base.utils import load_image
from module.ocr.ocr import Ocr
from module.resonance import assets
from module.resonance.ocr import ResonanceOcr, ResonanceRecOcr


def extract_prison_material_crops(img, preprocess_red=True):
    crops = []
    for x in (779, 874, 967, 1059):
        item = img[554:641, x:min(x + 90, 1110)]
        empty, _ = assets.TEMPLATE_PRISON_NO_MATERIAL.match_result(item)
        if empty < 0.87:
            crop = item[66:83, 8:82].copy()
            if preprocess_red:
                r = crop[:, :, 0].astype(np.int16)
                g = crop[:, :, 1].astype(np.int16)
                b = crop[:, :, 2].astype(np.int16)
                red = (r - g > 60) & (r - b > 60)
                crop[red, 1] = crop[red, 0]
                crop[red, 2] = crop[red, 0]
            crops.append(crop)
    return crops


def render_hard_cases():
    font_path = r'C:\Windows\Fonts\MiSans-Regular.otf'
    if not os.path.exists(font_path):
        font_path = r'C:\Windows\Fonts\msyh.ttc'
    cases = [
        ('623/14', 13, (25, 28, 32), (245, 245, 245), '0123456789/'),
        ('623/12', 13, (25, 28, 32), (245, 245, 245), '0123456789/'),
        ('623/10', 13, (25, 28, 32), (245, 245, 245), '0123456789/'),
        ('623/8', 13, (25, 28, 32), (245, 245, 245), '0123456789/'),
        ('623/6', 13, (25, 28, 32), (245, 245, 245), '0123456789/'),
        ('25/14', 13, (25, 28, 32), (245, 245, 245), '0123456789/'),
        ('0/14', 13, (25, 28, 32), (235, 65, 65), '0123456789/'),
        ('9/9', 15, (238, 232, 224), (80, 50, 50), '0123456789/'),
        ('119', 16, (240, 242, 245), (40, 40, 40), '0123456789'),
        ('21700/27000', 15, (30, 34, 40), (240, 240, 240), '0123456789/'),
        ('798/1300', 15, (30, 34, 40), (240, 240, 240), '0123456789/'),
        ('500/500', 14, (28, 32, 38), (215, 215, 215), '0123456789/'),
        ('岚心城', 16, (238, 240, 244), (35, 35, 35), None),
        ('修格里城', 16, (238, 240, 244), (35, 35, 35), None),
        ('维蒂林场', 16, (238, 240, 244), (35, 35, 35), None),
        ('法兰绒织造法', 15, (35, 38, 44), (240, 240, 240), None),
        ('车间编辑', 16, (30, 34, 40), (240, 240, 240), None),
        ('交付订单', 16, (240, 196, 68), (35, 35, 35), None),
        ('物资不足', 16, (245, 245, 245), (45, 45, 45), None),
    ]
    out = []
    for text, size, bg, fg, alphabet in cases:
        font = ImageFont.truetype(font_path, size=size)
        dummy = Image.new('RGB', (10, 10))
        bbox = ImageDraw.Draw(dummy).textbbox((0, 0), text, font=font)
        tw, th = max(4, bbox[2] - bbox[0]), max(8, bbox[3] - bbox[1])
        img = Image.new('RGB', (tw + 14, th + 10), bg)
        draw = ImageDraw.Draw(img)
        if text == '0/14':
            x = 7 - bbox[0]
            draw.text((x, 5 - bbox[1]), '0', font=font, fill=fg)
            x += draw.textlength('0', font=font)
            draw.text((x, 5 - bbox[1]), '/14', font=font, fill=(245, 245, 245))
        else:
            draw.text((7 - bbox[0], 5 - bbox[1]), text, font=font, fill=fg)
        out.append((text, np.array(img), alphabet))

    # Right-aligned loose margin & empty negative regressions
    right_specs = [
        ('0/22', 13, (25, 28, 32), (235, 65, 65), 50, '0123456789/', False),
        ('550', 14, (25, 28, 32), (220, 220, 220), 40, '0123456789', False),
        ('22400/27000', 15, (30, 34, 40), (240, 240, 240), 45, '0123456789/', False),
        ('画材', 18, (26, 40, 52), (235, 242, 248), 180, None, True),
    ]
    for text, size, bg, fg, pad_l, alpha, sparkles in right_specs:
        font = ImageFont.truetype(font_path, size=size)
        dummy = Image.new('RGB', (10, 10))
        bbox = ImageDraw.Draw(dummy).textbbox((0, 0), text, font=font)
        tw, th = max(4, bbox[2] - bbox[0]), max(8, bbox[3] - bbox[1])
        w_r, h_r = tw + pad_l + 6, th + 12
        img = Image.new('RGB', (w_r, h_r), bg)
        draw = ImageDraw.Draw(img)
        if sparkles:
            for sx, sy in ((24, 8), (68, 22), (112, 12), (148, 26)):
                draw.rectangle([sx, sy, sx + 1, sy + 1], fill=(175, 225, 250))
        if text == '0/22':
            x = pad_l - bbox[0]
            draw.text((x, 6 - bbox[1]), '0', font=font, fill=fg)
            x += draw.textlength('0', font=font)
            draw.text((x, 6 - bbox[1]), '/22', font=font, fill=(245, 245, 245))
        else:
            draw.text((pad_l - bbox[0], 6 - bbox[1]), text, font=font, fill=fg)
        out.append((text, np.array(img), alpha))

    empty_img = np.full((32, 180, 3), (26, 36, 46), dtype=np.uint8)
    empty_img[6:8, 25:27] = (170, 215, 240)
    empty_img[22:24, 95:97] = (170, 215, 240)
    out.append(('', empty_img, None))

    # Hard numeric confusion regressions (8 vs 3, 6 vs 9, 4-digit item cards, icon-prefixed)
    confusion_specs = [
        ('802/980', 15, (28, 32, 38), (242, 242, 242), 24, '0123456789/', None),
        ('809/980', 15, (28, 32, 38), (242, 242, 242), 24, '0123456789/', None),
        ('810/980', 15, (28, 32, 38), (242, 242, 242), 24, '0123456789/', None),
        ('302/980', 15, (28, 32, 38), (242, 242, 242), 24, '0123456789/', None),
        ('309/980', 15, (28, 32, 38), (242, 242, 242), 24, '0123456789/', None),
        ('6/9', 15, (238, 232, 224), (80, 50, 50), 14, '0123456789/', None),
        ('1027/34', 13, (175, 172, 168), (245, 245, 245), 6, '0123456789/', 'shadow'),
        ('459', 15, (28, 32, 38), (245, 245, 245), 14, '0123456789', None),
        ('463', 15, (28, 32, 38), (245, 245, 245), 14, '0123456789', None),
        ('550', 15, (28, 32, 38), (245, 245, 245), 14, '0123456789', None),
        ('9', 16, (28, 32, 38), (245, 245, 245), 38, '0123456789', 'coin'),
        ('0/500', 14, (28, 32, 38), (215, 215, 215), 38, '0123456789/', 'cube'),
        ('279', 16, (238, 240, 244), (35, 35, 35), 38, '0123456789', 'cube_dark'),
    ]
    for text, size, bg, fg, pad_l, alpha, deco in confusion_specs:
        font = ImageFont.truetype(font_path, size=size)
        dummy = Image.new('RGB', (10, 10))
        bbox = ImageDraw.Draw(dummy).textbbox((0, 0), text, font=font)
        tw, th = max(4, bbox[2] - bbox[0]), max(8, bbox[3] - bbox[1])
        img = Image.new('RGB', (tw + pad_l + 8, th + 12), bg)
        draw = ImageDraw.Draw(img)
        if deco == 'shadow':
            draw.text((pad_l - bbox[0] + 1, 6 - bbox[1] + 1), text, font=font, fill=(10, 10, 10))
            draw.text((pad_l - bbox[0] - 1, 6 - bbox[1]), text, font=font, fill=(10, 10, 10))
        elif deco == 'coin':
            draw.ellipse([10, 6, 26, 22], fill=(225, 185, 55), outline=(120, 90, 25))
            draw.ellipse([13, 9, 23, 19], outline=(255, 235, 130))
        elif deco in ('cube', 'cube_dark'):
            col = (210, 215, 220) if deco == 'cube' else (70, 75, 85)
            draw.ellipse([10, 6, 26, 22], outline=col, width=2)
            draw.line([12, 14, 18, 8, 24, 14], fill=col, width=1)
        draw.text((pad_l - bbox[0], 6 - bbox[1]), text, font=font, fill=fg)
        out.append((text, np.array(img), alpha))

    return out


def eval_fixtures(rec):
    print('=== Real Fixtures Comparison ===')
    legacy_al = Ocr([], lang='azur_lane', letter=(245, 245, 245), threshold=130, alphabet='0123456789/', name='legacy_al')
    legacy_cn = Ocr([], lang='cnocr', letter=(245, 245, 245), threshold=130, alphabet='0123456789/', name='legacy_cn')
    for obj in (legacy_al, legacy_cn):
        obj.SHOW_LOG = False

    fixtures = [
        ('dev_tools/fixtures/resonance/prison_preview.png', ['14/2']),
        ('dev_tools/fixtures/resonance/prison_shortage.png', ['18/2', '0/2']),
        ('screenshots/resonance/prison-live/cotton_preview.png', ['14/2']),
    ]
    for path, expected in fixtures:
        if not os.path.exists(path):
            print(f'  [SKIP] {path}')
            continue
        img = load_image(path)
        raw_crops = extract_prison_material_crops(img, preprocess_red=False)
        red_2x_crops = [cv2.resize(c, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                        for c in extract_prison_material_crops(img, preprocess_red=True)]
        got_res = [rec.line(c, alphabet='0123456789/') for c in raw_crops]
        got_res_2x = [rec.line(c, alphabet='0123456789/') for c in red_2x_crops]
        got_al = legacy_al.ocr(red_2x_crops, direct_ocr=True)
        got_cn = legacy_cn.ocr(red_2x_crops, direct_ocr=True)
        print(f'  {path}: expected={expected}')
        print(f'    resonance_sc (raw): {got_res} | (2x): {got_res_2x}')
        print(f'    legacy azur_lane  : {got_al} | legacy cnocr: {got_cn}')

    # Check additional live screenshots
    extras = [
        ('dev_tools/fixtures/resonance/prison_preview.png', 'POWER', (1106, 18, 1235, 51), '0123456789/', None),
        ('dev_tools/fixtures/resonance/prison_preview.png', 'WAREHOUSE', (900, 19, 1001, 44), '0123456789/', None),
        ('dev_tools/fixtures/resonance/prison_preview.png', 'OUTPUT', (1143, 563, 1227, 612), '0123456789', None),
        ('screenshots/resonance/fatigue_confirm_1_9.png', 'FATIGUE_QTY', (575, 452, 705, 482), '0123456789/', None),
        ('screenshots/resonance/prison-live/daily.png', 'ORDER_NAME', (606, 164, 883, 204), None, None),
        ('screenshots/resonance/prison-live/daily_denim.png', 'ORDER_ACTION', (898, 599, 1034, 649), None, None),
    ]
    for path, label, (x1, y1, x2, y2), alpha, _ in extras:
        if not os.path.exists(path):
            continue
        img = load_image(path)
        crop = img[y1:y2, x1:x2]
        res_txt = rec.line(crop, alphabet=alpha)
        cn = Ocr((x1, y1, x2, y2), lang='cnocr', alphabet=alpha, name=label)
        cn.SHOW_LOG = False
        cn_txt = cn.ocr(img)
        print(f'  [{label}] {os.path.basename(path)}: resonance_sc={res_txt!r} | legacy_cnocr={cn_txt!r}')

    wilderness_shot = 'screenshots/resonance/wilderness_return/MuMu-20261127-134944-873.png'
    if os.path.exists(wilderness_shot):
        from module.resonance import wilderness_recycle

        w_img = load_image(wilderness_shot)
        city_name = wilderness_recycle.CITY_NAME_OCR.ocr(w_img)
        print(f'  [WILDERNESS_CITY] {os.path.basename(wilderness_shot)}: {city_name!r}')

    trade_shot = 'screenshots/resonance/trade_buy_lanxin_20261204.png'
    if os.path.exists(trade_shot):
        from module.resonance import trade

        t_img = load_image(trade_shot)
        t_obj = trade.ResonanceTrade.__new__(trade.ResonanceTrade)
        t_obj.device = type('Dev', (), {'image': t_img})()
        cards = [name for name, _, _, _ in t_obj.visible_buy_cards()]
        cargo = t_obj.read_cargo()
        print(f'  [TRADE_BUY_20261204] cards={cards} | cargo={cargo}')


def eval_hard_cases(rec):
    print('=== Hard Synthetic Suite ===')
    cases = render_hard_cases()
    ok = 0
    for expected, img, alpha in cases:
        got = rec.line(img, alphabet=alpha)
        match = (got == expected)
        if match:
            ok += 1
        mark = 'OK' if match else 'FAIL'
        print(f'  [{mark}] expected={expected!r} got={got!r}')
    print(f'Hard suite exact: {ok}/{len(cases)}')
    return ok, len(cases)


def eval_real_tsv(rec, tsv_path):
    if not os.path.exists(tsv_path):
        return 0, 0
    root = os.path.dirname(tsv_path)
    ok = total = 0
    num_ok = num_total = 0
    ch_ok = ch_total = 0
    fails = []
    with open(tsv_path, encoding='utf-8') as f:
        for line in f:
            line = line.rstrip('\n')
            if '\t' not in line:
                continue
            rel, tok_str = line.split('\t', 1)
            gt = ''.join(' ' if t == '<space>' else t for t in (tok_str.split(' ') if tok_str else []))
            img = load_image(os.path.join(root, rel))
            is_numeric = all(ch in '0123456789/' for ch in gt)
            alpha = ('0123456789/' if '/' in gt else '0123456789') if is_numeric else None
            got = rec.line(img, alphabet=alpha)
            total += 1
            if is_numeric:
                num_total += 1
            else:
                ch_total += 1
            if got == gt:
                ok += 1
                if is_numeric:
                    num_ok += 1
                else:
                    ch_ok += 1
            else:
                fails.append((rel, gt, got))
    print(f'=== Held-out Real Split ({tsv_path}) ===')
    for rel, gt, got in fails[:25]:
        print(f'  [FAIL] {rel}: expected={gt!r} got={got!r}')
    print(f'Held-out real exact: {ok}/{total} (Numeric: {num_ok}/{num_total} | Chinese/Mixed: {ch_ok}/{ch_total})')
    return ok, total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', default=None)
    parser.add_argument('--strict-hard', action='store_true')
    args = parser.parse_args()

    t0 = time.time()
    rec = ResonanceRecOcr(model=args.model)
    if not rec.available():
        raise SystemExit(f'Resonance ONNX model missing or onnxruntime unavailable: {rec.model_file}')
    eval_fixtures(rec)
    hard_ok, hard_total = eval_hard_cases(rec)
    real_tsv = os.path.join('dev_tools', 'ocr_train', 'work', 'resonance', 'real_crops', 'real_eval.tsv')
    real_ok, real_total = eval_real_tsv(rec, real_tsv)
    print(f'Elapsed: {time.time() - t0:.2f}s')
    if args.strict_hard and hard_ok < hard_total:
        raise SystemExit(f'Hard cases had failures: {hard_ok}/{hard_total}')


if __name__ == '__main__':
    main()
