# -*- coding: utf-8 -*-
"""Generate synthetic Resonance Simplified Chinese + numeric training & val images.

Covers 5 Resonance visual domains:
  1. Dark UI panels with white / colored / gold / red-shortage text + subtle shadow
  2. Light / cream / white UI panels with dark / brown / blue text
  3. Real Resonance UI background patches with dimmed/lightened text contrast
  4. Binarized `extract_letters`-style masks (black-on-white & white-on-black)
  5. Colored action buttons (yellow & blue buttons)

Usage:
    .venv_ocr\\Scripts\\python.exe -m dev_tools.ocr_train_resonance.gen_dataset --train 80000 --val 4000
"""

import argparse
import glob
import os
import random
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
WORK = os.path.join(ROOT, 'dev_tools', 'ocr_train', 'work', 'resonance')

HIGHLIGHT_COLORS = (
    (255, 194, 43),   # gold/amber output
    (245, 175, 75),   # orange
    (115, 235, 120),  # green %
    (220, 150, 150),  # soft pink worker count
    (180, 220, 255),  # pale blue
)


def discover_fonts():
    cjk_candidates = [
        (r'C:\Windows\Fonts\MiSans-Regular.otf', 0, 38),
        (r'C:\Windows\Fonts\msyh.ttc', 0, 32),
        (r'C:\Windows\Fonts\msyhbd.ttc', 0, 18),
        (r'C:\Windows\Fonts\simhei.ttf', 0, 12),
    ]
    cjk_found = [(path, idx, w) for path, idx, w in cjk_candidates if os.path.exists(path)]
    if not cjk_found:
        noto = os.path.join(ROOT, 'dev_tools', 'ocr_train', 'work', 'fonts', 'NotoSansTC.ttf')
        if os.path.exists(noto):
            cjk_found = [(noto, 0, 10)]
    if not cjk_found:
        raise FileNotFoundError('No Simplified Chinese fonts found for synthetic generation')

    ascii_candidates = [
        (r'C:\Windows\Fonts\bahnschrift.ttf', 0, 40),
        (r'C:\Windows\Fonts\consola.ttf', 0, 18),
        (r'C:\Windows\Fonts\consolab.ttf', 0, 14),
        (r'C:\Windows\Fonts\arialbd.ttf', 0, 12),
        (r'C:\Windows\Fonts\segoeuib.ttf', 0, 8),
        (r'C:\Windows\Fonts\tahomabd.ttf', 0, 8),
    ]
    ascii_found = [(path, idx, w) for path, idx, w in ascii_candidates if os.path.exists(path)]
    return cjk_found, ascii_found


def load_corpus(path):
    lines, weights = [], []
    with open(path, encoding='utf-8') as f:
        for raw in f:
            raw = raw.rstrip('\n')
            if '\t' not in raw:
                continue
            w_str, text = raw.split('\t', 1)
            if text:
                lines.append(text)
                weights.append(max(1, int(w_str)))
    return lines, weights


class WorkerState:
    cjk_fonts = None
    cjk_weights = None
    ascii_fonts = None
    ascii_weights = None
    bgs = None


def init_worker(font_specs, bg_paths):
    cjk_specs, ascii_specs = font_specs
    WorkerState.cjk_fonts = cjk_specs
    WorkerState.cjk_weights = [spec[2] for spec in cjk_specs]
    WorkerState.ascii_fonts = ascii_specs
    WorkerState.ascii_weights = [spec[2] for spec in ascii_specs]
    WorkerState.bgs = []
    for p in bg_paths:
        img = cv2.imread(p)
        if img is not None:
            WorkerState.bgs.append(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))


def get_font(rng, size, ascii_only=False):
    if ascii_only and WorkerState.ascii_fonts and rng.random() < 0.60:
        path, index, _ = rng.choices(WorkerState.ascii_fonts, weights=WorkerState.ascii_weights, k=1)[0]
        font = ImageFont.truetype(path, size=size, index=index)
        if path.lower().endswith('bahnschrift.ttf'):
            try:
                font.set_variation_by_axes([rng.choice((400, 500, 600, 700)), rng.choice((75, 87, 100))])
            except Exception:
                pass
        return font
    path, index, _ = rng.choices(WorkerState.cjk_fonts, weights=WorkerState.cjk_weights, k=1)[0]
    return ImageFont.truetype(path, size=size, index=index)


def _is_shortage_fraction(text):
    return '/' in text and text.replace('/', '').isdigit() and len(text) <= 9


def render_one(args):
    idx, text, out_dir, seed = args
    rng = random.Random(seed + idx * 1009)

    is_empty = not text
    large_title = False
    if is_empty:
        font_size = rng.randint(14, 22)
        ascii_only = False
        w = rng.randint(48, 240)
        h = rng.randint(20, 42)
        tx = ty = 0
    else:
        ascii_only = all(32 <= ord(ch) < 127 for ch in text)
        large_title = (not ascii_only) and 2 <= len(text) <= 8 and rng.random() < 0.12
        if large_title:
            font_size = rng.randint(26, 36)
        # Bias toward small HUD font sizes (11..17) where `/` and narrow digits fail most
        elif rng.random() < 0.55:
            font_size = rng.randint(11, 17)
        else:
            font_size = rng.randint(17, 26)
        font = get_font(rng, font_size, ascii_only=ascii_only)

        dummy = Image.new('RGB', (10, 10))
        draw_dummy = ImageDraw.Draw(dummy)
        try:
            bbox = draw_dummy.textbbox((0, 0), text, font=font)
            tw = max(4, bbox[2] - bbox[0])
            th = max(8, bbox[3] - bbox[1])
            ox, oy = -bbox[0], -bbox[1]
        except Exception:
            tw, th = max(8, len(text) * font_size), font_size + 4
            ox, oy = 0, 0

        pad_top = rng.randint(2, 10)
        pad_bottom = rng.randint(2, 8)
        align_roll = rng.random()
        if large_title:
            pad_left = rng.randint(4, 24)
            pad_right = rng.randint(8, 64)
            pad_top = rng.randint(3, 10)
            pad_bottom = rng.randint(3, 10)
        elif align_roll < 0.35:
            # Tight crop
            pad_left = rng.randint(2, 8)
            pad_right = rng.randint(2, 8)
            pad_top = rng.randint(1, 5)
            pad_bottom = rng.randint(1, 5)
        elif align_roll < 0.55:
            # Left-aligned loose
            pad_left = rng.randint(2, 18)
            pad_right = rng.randint(25, 160)
        elif align_roll < 0.85:
            # Right-aligned loose (trade goods, cargo, batch power, materials, tourists, raw bonus)
            pad_left = rng.randint(30, 200)
            pad_right = rng.randint(2, 16)
        else:
            # Centered loose (headers, transfer labels, modals)
            c_pad = rng.randint(24, 100)
            pad_left = c_pad + rng.randint(-6, 6)
            pad_right = c_pad + rng.randint(-6, 6)

        w = max(16, tw + pad_left + pad_right)
        h = max(14, th + pad_top + pad_bottom)
        tx = pad_left + ox
        ty = pad_top + oy

    if is_empty:
        # Never sample real screenshot patches for empty targets: those crops contain real game text
        e_roll = rng.random()
        if e_roll < 0.45:
            roll = 0.0   # dark
        elif e_roll < 0.70:
            roll = 0.40  # light
        elif e_roll < 0.88:
            roll = 0.80  # mask_bw / mask_wb
        else:
            roll = 0.96  # btn_yellow / btn_blue
    else:
        roll = rng.random()
    if large_title:
        if WorkerState.bgs and rng.random() < 0.55:
            src = rng.choice(WorkerState.bgs)
            sh, sw = src.shape[:2]
            if sw < w or sh < h:
                src = cv2.resize(src, (max(sw, w + 8), max(sh, h + 8)), interpolation=cv2.INTER_LINEAR)
                sh, sw = src.shape[:2]
            y0 = rng.randint(0, sh - h)
            x0 = rng.randint(0, sw - w)
            patch = src[y0:y0 + h, x0:x0 + w].copy()
            mode = 'art_dark'
            alpha = rng.uniform(0.28, 0.72)
            bg = (patch.astype(np.float32) * alpha).astype(np.uint8)
        else:
            mode = 'dark'
            base = np.array([rng.randint(18, 56), rng.randint(20, 60), rng.randint(24, 68)], dtype=np.int16)
            bg = np.clip(np.broadcast_to(base, (h, w, 3)).copy() + rng.randint(-4, 4), 0, 255).astype(np.uint8)
    elif roll < 0.30 or (roll < 0.50 and not WorkerState.bgs):
        # 1. Dark UI panel
        mode = 'dark'
        base = np.array([rng.randint(16, 62), rng.randint(18, 66), rng.randint(20, 74)], dtype=np.int16)
        bg = np.clip(np.broadcast_to(base, (h, w, 3)).copy() + rng.randint(-4, 4), 0, 255).astype(np.uint8)
        if rng.random() < 0.20:
            edge = rng.randint(90, 180)
            if rng.random() < 0.5:
                bg[0:1, :] = edge
            else:
                bg[-1:, :] = edge
    elif roll < 0.55:
        # 2. Light / cream / off-white UI panel (orders, raw workers, modals)
        mode = 'light'
        c_type = rng.random()
        if c_type < 0.55:
            # Neutral light gray / off-white
            v = rng.randint(215, 252)
            base = np.array([v, v - rng.randint(0, 6), v - rng.randint(0, 10)], dtype=np.int16)
        else:
            # Warm cream/tan badge
            base = np.array([rng.randint(220, 248), rng.randint(208, 238), rng.randint(188, 224)], dtype=np.int16)
        bg = np.clip(np.broadcast_to(base, (h, w, 3)).copy(), 0, 255).astype(np.uint8)
    elif roll < 0.75:
        # 3. Real Resonance UI background patch
        src = rng.choice(WorkerState.bgs)
        sh, sw = src.shape[:2]
        if sw < w or sh < h:
            src = cv2.resize(src, (max(sw, w + 8), max(sh, h + 8)), interpolation=cv2.INTER_LINEAR)
            sh, sw = src.shape[:2]
        y0 = rng.randint(0, sh - h)
        x0 = rng.randint(0, sw - w)
        patch = src[y0:y0 + h, x0:x0 + w].copy()
        if rng.random() < 0.70:
            mode = 'art_dark'
            alpha = rng.uniform(0.25, 0.80)
            bg = (patch.astype(np.float32) * alpha).astype(np.uint8)
        else:
            mode = 'art_light'
            alpha = rng.uniform(0.55, 0.85)
            bg = np.clip(patch.astype(np.float32) * (1.0 - alpha) + 245.0 * alpha, 0, 255).astype(np.uint8)
    elif roll < 0.85:
        # 4. Binarized mask domain (compatible with `extract_letters` crops)
        invert = rng.random() < 0.65
        mode = 'mask_bw' if invert else 'mask_wb'
        bg = np.full((h, w, 3), 255 if invert else 0, dtype=np.uint8)
    elif roll < 0.92:
        # 5. Light/textured item-card bottom edge for white/red `have/need` fractions
        mode = 'item_card'
        base = np.array([rng.randint(155, 220), rng.randint(155, 215), rng.randint(150, 210)], dtype=np.int16)
        bg = np.clip(np.broadcast_to(base, (h, w, 3)).copy(), 0, 255).astype(np.uint8)
        for sx in range(0, w, rng.randint(4, 9)):
            bg[:, sx:min(w, sx + 2)] = np.clip(bg[:, sx:min(w, sx + 2)].astype(np.int16) - rng.randint(10, 35), 0, 255).astype(np.uint8)
        bg[-max(3, h // 3):, :] = np.clip(bg[-max(3, h // 3):, :].astype(np.int16) - rng.randint(25, 60), 0, 255).astype(np.uint8)
    else:
        # 6. Colored yellow / blue action buttons
        if rng.random() < 0.55:
            mode = 'btn_yellow'
            base = np.array([rng.randint(225, 250), rng.randint(185, 215), rng.randint(55, 95)], dtype=np.uint8)
        else:
            mode = 'btn_blue'
            base = np.array([rng.randint(50, 88), rng.randint(120, 180), rng.randint(215, 248)], dtype=np.uint8)
        bg = np.broadcast_to(base, (h, w, 3)).copy()

    pil_img = Image.fromarray(bg)
    draw = ImageDraw.Draw(pil_img)

    # Left-side UI icon distractor (coin/cube/circle 4-12px left of numeric/fraction text)
    if (not is_empty) and (ascii_only and any(ch.isdigit() for ch in text)) and mode != 'item_card':
        if tx >= 24 and rng.random() < 0.15:
            icon_gap = rng.randint(4, 12)
            icon_sz = rng.randint(12, max(12, min(20, h - 4)))
            ix1 = max(2, tx - icon_gap)
            ix0 = max(1, ix1 - icon_sz)
            iy0 = max(1, (h - (ix1 - ix0)) // 2)
            iy1 = min(h - 2, iy0 + (ix1 - ix0))
            kind = rng.random()
            if kind < 0.4:
                # Warm gold coin circle with inner arc (target remains number only)
                coin_col = (rng.randint(210, 245), rng.randint(170, 210), rng.randint(40, 80))
                draw.ellipse([ix0, iy0, ix1, iy1], fill=coin_col, outline=(120, 90, 25))
                draw.ellipse([ix0 + 3, iy0 + 3, ix1 - 3, iy1 - 3], outline=(255, 235, 130))
            elif kind < 0.8:
                # Bright cube/circle capacity badge
                cube_col = (rng.randint(185, 235), rng.randint(190, 240), rng.randint(200, 245))
                draw.ellipse([ix0, iy0, ix1, iy1], outline=cube_col, width=2)
                cx_m, cy_m = (ix0 + ix1) // 2, (iy0 + iy1) // 2
                draw.line([ix0 + 2, cy_m, cx_m, iy0 + 2, ix1 - 2, cy_m], fill=cube_col, width=1)
                draw.line([cx_m, iy0 + 2, cx_m, iy1 - 2], fill=cube_col, width=1)
            else:
                # Solid vertical card border bar
                bar_col = (rng.randint(130, 200), rng.randint(135, 205), rng.randint(145, 210))
                draw.rectangle([ix1 - 2, 1, ix1, h - 2], fill=bar_col)

    if mode in ('dark', 'art_dark') and rng.random() < 0.20:
        for _ in range(rng.randint(2, 6)):
            sx = rng.randint(0, max(0, w - 2))
            sy = rng.randint(0, max(0, h - 2))
            sp_c = (rng.randint(140, 220), rng.randint(180, 255), rng.randint(220, 255))
            sw = rng.randint(1, 2)
            draw.rectangle([sx, sy, min(w - 1, sx + sw - 1), min(h - 1, sy + sw - 1)], fill=sp_c)

    if not is_empty:
        if mode in ('dark', 'art_dark', 'btn_blue', 'item_card'):
            if rng.random() < (0.85 if mode == 'item_card' else 0.65):
                shadow = (rng.randint(0, 22), rng.randint(0, 22), rng.randint(0, 22))
                draw.text((tx + 1, ty + 1), text, font=font, fill=shadow)
                if mode == 'item_card':
                    draw.text((tx - 1, ty), text, font=font, fill=shadow)
                    draw.text((tx, ty - 1), text, font=font, fill=shadow)

            # Model Resonance shortage fraction: red numerator + white `/denom` on dark UI
            if _is_shortage_fraction(text) and rng.random() < 0.35:
                slash_pos = text.index('/')
                red_fg = (rng.randint(215, 255), rng.randint(45, 80), rng.randint(45, 80))
                white_fg = (rng.randint(232, 255), rng.randint(232, 255), rng.randint(232, 255))
                cur_x = tx
                for ci, ch in enumerate(text):
                    draw.text((cur_x, ty), ch, font=font, fill=red_fg if ci < slash_pos else white_fg)
                    try:
                        cur_x += draw.textlength(ch, font=font)
                    except Exception:
                        cur_x += font_size * 0.6
            else:
                if mode == 'btn_blue' or rng.random() < 0.72:
                    fg = (rng.randint(225, 255), rng.randint(225, 255), rng.randint(225, 255))
                else:
                    fg = rng.choice(HIGHLIGHT_COLORS)
                draw.text((tx, ty), text, font=font, fill=fg)
        elif mode in ('light', 'art_light', 'btn_yellow'):
            sub = rng.random()
            if mode == 'btn_yellow' or sub < 0.72:
                v = rng.randint(18, 65)
                fg = (v, v, v)
            elif sub < 0.88:
                # Brownish dark text (raw worker count 9/9)
                fg = (rng.randint(65, 95), rng.randint(40, 65), rng.randint(40, 65))
            else:
                # Blue procure/highlight text
                fg = (rng.randint(35, 60), rng.randint(95, 130), rng.randint(210, 245))
            draw.text((tx, ty), text, font=font, fill=fg)
        else:
            fg = (0, 0, 0) if mode == 'mask_bw' else (255, 255, 255)
            draw.text((tx, ty), text, font=font, fill=fg)

    # Realism degradations: subtle blur + 1.4x-2.0x bicubic upscale on small crops
    if rng.random() < 0.25:
        pil_img = pil_img.filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.2, 0.55)))

    arr = np.array(pil_img)
    if ascii_only and rng.random() < 0.30:
        sx = rng.uniform(0.76, 0.96)
        arr = cv2.resize(
            arr,
            (max(16, int(round(arr.shape[1] * sx))), arr.shape[0]),
            interpolation=cv2.INTER_LINEAR,
        )
    if font_size <= 17 and rng.random() < 0.35:
        scale = rng.uniform(1.4, 2.0)
        arr = cv2.resize(
            arr,
            (max(16, int(round(arr.shape[1] * scale))), max(14, int(round(arr.shape[0] * scale)))),
            interpolation=cv2.INTER_CUBIC,
        )

    if mode in ('mask_bw', 'mask_wb') and rng.random() < 0.5:
        gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
        _, binary = cv2.threshold(gray, rng.randint(115, 145), 255, cv2.THRESH_BINARY)
        arr = cv2.cvtColor(binary, cv2.COLOR_GRAY2RGB)
    elif rng.random() < 0.12:
        ok, enc = cv2.imencode('.jpg', cv2.cvtColor(arr, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, rng.randint(78, 94)])
        if ok:
            dec = cv2.imdecode(enc, cv2.IMREAD_COLOR)
            if dec is not None:
                arr = cv2.cvtColor(dec, cv2.COLOR_BGR2RGB)

    rel_path = f'images/{idx:06d}.png'
    out_path = os.path.join(out_dir, rel_path)
    cv2.imwrite(out_path, cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))
    return rel_path, text


def write_tsv(records, path):
    with open(path, 'w', encoding='utf-8') as f:
        for rel_path, text in records:
            tokens = ' '.join('<space>' if ch == ' ' else ch for ch in text)
            f.write(f'{rel_path}\t{tokens}\n')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--train', type=int, default=80000)
    parser.add_argument('--val', type=int, default=4000)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--out-dir', default=os.path.join(WORK, 'dataset'))
    parser.add_argument('--numeric-only', action='store_true')
    parser.add_argument('--include-unique', action='store_true', default=True)
    parser.add_argument('--no-unique', dest='include_unique', action='store_false')
    parser.add_argument('--workers', type=int, default=max(2, (os.cpu_count() or 4) - 2))
    args = parser.parse_args()

    corpus_path = os.path.join(WORK, 'corpus.tsv')
    lines, weights = load_corpus(corpus_path)
    if args.numeric_only:
        filtered = [
            (l, w) for l, w in zip(lines, weights)
            if all(ch in '0123456789/+-.,%:' for ch in l)
        ]
        lines = [l for l, _ in filtered]
        weights = [w for _, w in filtered]
    font_specs = discover_fonts()
    bg_paths = sorted(glob.glob(os.path.join(WORK, 'backgrounds', '*.png')))

    ds_dir = args.out_dir
    img_dir = os.path.join(ds_dir, 'images')
    os.makedirs(img_dir, exist_ok=True)

    rng = random.Random(args.seed)
    n_empty_train = max(1, int(round(args.train * 0.025)))
    n_empty_val = max(1, int(round(args.val * 0.025)))
    n_text_train = args.train - n_empty_train
    n_text_val = args.val - n_empty_val
    unique_lines = list(dict.fromkeys(lines))
    if args.include_unique and n_text_train >= len(unique_lines):
        rest = rng.choices(lines, weights=weights, k=n_text_train - len(unique_lines))
        train_texts = unique_lines + rest + [''] * n_empty_train
    else:
        train_texts = rng.choices(lines, weights=weights, k=n_text_train) + [''] * n_empty_train
    val_texts = rng.choices(lines, weights=weights, k=n_text_val) + [''] * n_empty_val
    rng.shuffle(train_texts)
    rng.shuffle(val_texts)
    sampled = train_texts + val_texts
    total = len(sampled)

    tasks = [(i, text, ds_dir, args.seed) for i, text in enumerate(sampled)]
    print(f'Generating {total} images ({args.train} train / {args.val} val) using {args.workers} workers...')

    results = []
    with ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=init_worker,
        initargs=(font_specs, bg_paths),
    ) as pool:
        for i, rec in enumerate(pool.map(render_one, tasks, chunksize=256), 1):
            results.append(rec)
            if i % 10000 == 0 or i == total:
                print(f'  generated {i}/{total}')

    write_tsv(results[:args.train], os.path.join(ds_dir, 'train.tsv'))
    write_tsv(results[args.train:], os.path.join(ds_dir, 'dev.tsv'))
    print(f'Done -> {ds_dir}')


if __name__ == '__main__':
    main()
