# -*- coding: utf-8 -*-
"""Extract Resonance Simplified Chinese + numeric vocabulary and training corpus.

Reads:
  - `module/resonance/columba_data.json` (cities, goods, skills)
  - `module/resonance/**/*.py` (UI labels, recipes, prison jobs/traits, patterns)
  - `module/config/config_generated.py` (default exchange offer names)
  - `module/config/i18n/zh-CN.json` (Resonance + general UI Simplified Chinese chars)
  - `screenshots/resonance/` & `dev_tools/fixtures/resonance/` (real backgrounds)

Writes to `dev_tools/ocr_train/work/resonance/`:
  - `vocab.txt`
  - `corpus.tsv`
  - `backgrounds/*.png`

Usage:
    toolkit\\python.exe -B -m dev_tools.ocr_train_resonance.build_corpus
"""

import glob
import json
import os
import random
import re

import cv2

from module.config.config_generated import GeneratedConfig

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
WORK = os.path.join(ROOT, 'dev_tools', 'ocr_train', 'work', 'resonance')

COLUMBA_FILE = os.path.join(ROOT, 'module', 'resonance', 'columba_data.json')
ZH_CN_FILE = os.path.join(ROOT, 'module', 'config', 'i18n', 'zh-CN.json')

BASE_ASCII = (
    '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
    ' %+-*/×÷=.,:;!?()[]{}<>【】「」『』《》〈〉、，。：；！？…—―～·・◎●'
)

EXTRA_UI_PHRASES = [
    # Workshops & navigation
    ('1号生产车间', 8), ('2号生产车间', 8), ('3号生产车间', 8),
    ('4号生产车间', 8), ('5号生产车间', 8), ('6号生产车间', 8),
    ('车间导航', 8), ('车间编辑', 10), ('车编', 6), ('编辑', 8),
    ('生产', 8), ('生产中', 8), ('领取', 8), ('取消生产', 6), ('加速', 6),
    ('医疗处理', 8), ('开始生产', 8), ('暂未开启', 5), ('正在生产', 6),
    ('查看详情', 5), ('确定', 6), ('确认', 8), ('取消', 8),
    # Prison orders & procurement & transfer
    ('交付订单', 15), ('物资不足', 10), ('接受订单', 8), ('删除订单', 8),
    ('每交付60份奖励物品', 6), ('选择需要运输的囚犯', 8), ('选择需要运输的货物', 8),
    ('转运中心', 8), ('电力中心', 8), ('整顿中心', 6), ('云岫桥基地', 6),
    ('消耗时间', 8), ('剩余时间', 8), ('一键全选', 6), ('批量收容', 5),
    ('安全质量主管', 6), ('包工头', 6), ('人力资源经理', 6),
    ('织造', 6), ('剪裁', 6), ('采购', 6), ('未开启', 5),
    # Trade, caravan, island, wilderness, book maze, fatigue
    ('当前垃圾数量', 6), ('自动拾取', 5), ('重新连接', 5), ('网络异常', 5),
    ('私人仓库', 6), ('进货', 6), ('出货', 6), ('议价', 6), ('抬价', 6), ('砍价', 6),
    ('迷津之火', 5), ('渊藏之火', 5), ('使用疲劳药剂', 5), ('补充疲劳', 5),
    ('海岛商店', 5), ('本地商店', 5), ('交易所', 6), ('货运', 5), ('客运', 5),
    # Exchange confirmation lines seen in game logs
    ('一般武装改造凭证×1', 8), ('特殊武装改造特许×1', 8), ('勘测信标×1', 8),
    ('广告投放券×1', 8), ('银枝薄荷糖×1', 8), ('星云物质（4钛）×1', 8),
    ('逮捕令×1', 8), ('再交涉请求书×1', 8), ('“一元二次”×1', 8), ('“豆蔻姜百合”×1', 8),
]


def extract_res_phrases_from_py():
    """Extract clean CJK/mixed UI strings from `module/resonance/**/*.py`."""
    phrases = []
    cjk_chars = set()
    py_files = sorted(glob.glob(os.path.join(ROOT, 'module', 'resonance', '**', '*.py'), recursive=True))
    str_re = re.compile(r"['\"]([^'\"\n]{1,36})['\"]")
    for path in py_files:
        with open(path, encoding='utf-8') as source:
            text = source.read()
        cjk_chars.update(re.findall(r'[\u4e00-\u9fff]', text))
        for raw in str_re.findall(text):
            if not re.search(r'[\u4e00-\u9fff]', raw):
                continue
            # Ignore format/regex/log debug lines with %, {, \ or multiple spaces
            if any(bad in raw for bad in ('%', '\\', '{', '}', '[', ']', '::', 'SELECT', 'http')):
                continue
            clean = re.sub(r'\s+', ' ', raw).strip()
            if 1 <= len(clean) <= 18:
                phrases.append(clean)
    return phrases, cjk_chars


def collect_corpus():
    rng = random.Random(20261204)
    with open(COLUMBA_FILE, encoding='utf-8') as source:
        columba = json.load(source)
    with open(ZH_CN_FILE, encoding='utf-8') as source:
        zh_cn = json.load(source)

    weighted_lines = []
    raw_materials = [
        '棉花', '亚麻', '羊毛', '蚕丝', '羽绒', '涤纶', '尼龙', '腈纶',
        '西服面料', '灯芯绒', '无纺布', '法兰绒', '牛仔布', '纯棉布料',
    ]
    recipes = [
        '龙晴雨伞缝制法', '牛仔裤缝制法', '纯棉布料织造法', '牛仔布织造法',
        '无纺布粘制法', '法兰绒织造法', '岚心锦织造法', '羽绒睡袋缝制法',
        '鹅绒被缝制法', '棉花枕头缝制法', '纯棉T恤缝制法', '工装裤缝制法',
        '棉花采制法', '亚麻织造法', '蚕丝抽取法', '羽绒采集法',
        '涤纶制造法', '尼龙制造法', '腈纶制造法',
    ]
    cities = []

    # 1. Columba data (cities, products, resonance skills)
    for city in columba.get('cities', []):
        name = (city.get('name') or '').strip() if isinstance(city, dict) else str(city).strip()
        if name:
            cities.append(name)
            weighted_lines.append((name, 8))
            weighted_lines.append((f'◎{name}', 4))
    for k in columba.get('city_attach', {}):
        name = str(k).strip()
        if name:
            cities.append(name)
            weighted_lines.append((name, 6))
    for name in columba.get('city_with_prestige', []):
        name = str(name).strip()
        if name:
            cities.append(name)
            weighted_lines.append((name, 6))
    cities = list(dict.fromkeys(cities))

    for prod in columba.get('products', []):
        name = (prod.get('name') or '').strip() if isinstance(prod, dict) else str(prod).strip()
        if name:
            weighted_lines.append((name, 5))

    for skill_name in columba.get('resonance_skills', {}):
        name = str(skill_name).strip()
        if name:
            weighted_lines.append((name, 3))

    # 2. UI phrases & codebase strings
    for phrase, w in EXTRA_UI_PHRASES:
        weighted_lines.append((phrase, w))

    for offer in re.split(r'[,，、;；\n]+', GeneratedConfig.ResonanceExchange_Include):
        offer = offer.strip()
        if offer:
            weighted_lines.append((f'{offer}×1', 8))

    for mat in raw_materials:
        weighted_lines.append((mat, 5))
        weighted_lines.append((f'―――{mat}订单――', 5))
        weighted_lines.append((f'――{mat}订单――', 5))

    for rec in recipes:
        weighted_lines.append((rec, 6))

    for d in (1, 3, 5, 7, 9, 10, 14, 21, 28, 30):
        weighted_lines.append((f'刑期{d}天', 3))

    for city in cities[:12]:
        weighted_lines.append((f'是否消耗65363将350件货物送至{city}', 3))
    weighted_lines.append(('是否消耗13446将12名囚犯送至云岫桥基地', 4))
    weighted_lines.append(('已消耗65363将350件货物送至岚心城', 3))

    py_phrases, py_cjk = extract_res_phrases_from_py()
    for p in set(py_phrases):
        weighted_lines.append((p, 3))

    # 3. Heavily weighted numeric, fraction, percentage, timer, money patterns
    # Small counts & exact problem denominators: 1..18, 20, 24, 28, 30, 32, 36, 40
    small_denoms = [1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 14, 15, 16, 18, 20, 24, 28, 30, 32, 36, 40]
    for d in small_denoms:
        for n in range(0, min(d + 2, 22)):
            w = 6 if (d in (2, 4, 6, 8, 9, 10, 12, 14, 15, 16, 18) and n <= d) else 3
            weighted_lines.append((f'{n}/{d}', w))

    # Material warehouse / order large fractions (2..4 digits over denominators)
    big_nums = (
        list(range(0, 65))
        + [75, 80, 90, 99, 100, 119, 120, 132, 150, 180, 200, 205, 226, 240, 250, 300,
           341, 350, 400, 450, 467, 475, 500, 623, 700, 771, 798, 819, 896, 900, 934, 999, 1200, 1300]
    )
    mat_denoms = [1, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 24, 28, 30, 32, 36, 60, 120, 132, 350, 500, 896, 1300]
    for _ in range(1800):
        n = rng.choice(big_nums)
        d = rng.choice(mat_denoms)
        weighted_lines.append((f'{n}/{d}', 5))

    # Specific hard pairs observed in Resonance logs
    for frac in (
        '623/14', '623/12', '623/10', '623/8', '623/6', '623/16', '623/18', '623/20',
        '25/14', '25/18', '25/16', '25/10', '14/2', '18/2', '0/2', '9/9', '3/9', '1/4', '3/4',
        '7/18', '9/18', '8/15', '5/6', '0/14', '0/16', '0/18', '0/20', '0/22', '0/24', '0/28', '0/32', '0/36', '0/1',
        '771/1300', '798/1300', '819/1300', '30/896', '62/132', '500/500', '341/500', '475/500',
        '15/939', '115/939', '242/912', '1027/34', '1027/1300', '1168', '459', '463', '550',
        '6/9', '9/9', '279', '1/150', '60/180', '0/350', '0/0',
        '21700/27000', '22050/27000', '22100/27000', '22150/27000', '22400/27000',
        '22500/27000', '22550/27000', '22750/27000', '22800/27000', '22850/27000', '21950/27000',
    ):
        weighted_lines.append((frac, 12))
    # Confusion pairs 300..399/980 vs 800..899/980 and 4-digit have/need material fractions
    for n in range(300, 400):
        weighted_lines.append((f'{n}/980', 4))
    for n in range(800, 900):
        weighted_lines.append((f'{n}/980', 4))
    for _ in range(400):
        have = rng.randint(1000, 1999)
        need = rng.choice((12, 14, 16, 18, 22, 26, 30, 34, 44, 52))
        weighted_lines.append((f'{have}/{need}', 4))
    for pw in (250, 300, 350, 400, 450, 500, 550, 600, 650, 700, 800, 900):
        weighted_lines.append((str(pw), 6))

    # Power counters
    for max_p in (15000, 18000, 20000, 24000, 25000, 27000, 30000):
        for _ in range(80):
            cur = rng.randrange(0, max_p + 1, 50)
            weighted_lines.append((f'{cur}/{max_p}', 4))

    # Trade cargo `a+b/max` & fatigue `a/b`
    for _ in range(600):
        a = rng.randint(0, 500)
        b = rng.randint(0, 450)
        cap = rng.choice((500, 600, 800, 900, 934, 1000, 1200))
        weighted_lines.append((f'{a}+{b}/{cap}', 4))
    for _ in range(300):
        a = rng.randint(0, 999)
        b = rng.choice((500, 800, 912, 934, 1000))
        weighted_lines.append((f'{a}/{b}', 3))

    # Standalone integers (esp. 119, 0..999, 4..7 digits, +/- signed, commas)
    for n in range(0, 220):
        weighted_lines.append((str(n), 5 if n <= 30 else 3))
    weighted_lines.append(('119', 10))
    for _ in range(900):
        digits = rng.choice((3, 4, 5, 6, 7))
        val = rng.randint(10 ** (digits - 1), 10 ** digits - 1)
        weighted_lines.append((str(val), 2))
        if digits >= 4 and rng.random() < 0.5:
            weighted_lines.append((f'{val:,}', 2))
        if rng.random() < 0.35:
            sign = rng.choice(('+', '-'))
            weighted_lines.append((f'{sign}{val}', 2))
            weighted_lines.append((f'{sign}{val:,}', 2))

    # Zero-padded IDs, percentages, levels, quantities, timers
    for n in range(1, 300, 3):
        weighted_lines.append((f'{n:06d}', 2))
    for p in range(-30, 125, 1):
        if p >= 0:
            weighted_lines.append((f'{p}%', 2))
            if p <= 40:
                weighted_lines.append((f'+{p}%', 2))
        else:
            weighted_lines.append((f'{p}%', 2))
    for whole in range(0, 36):
        for dec in range(0, 10):
            weighted_lines.append((f'{whole}.{dec}%', 3))
            weighted_lines.append((f'{whole}.{dec}', 1))
    for whole in range(0, 6):
        for dec in range(1, 10):
            weighted_lines.append((f'-{whole}.{dec}%', 3))
    for n in range(1, 300):
        weighted_lines.append((f'{n / 100:.2f}%', 3))
    for rnum in (10000, 20000, 30000, 50000, 80000, 100000, 120000, 150000,
                 200000, 250000, 300000, 400000, 500000, 800000, 1000000):
        weighted_lines.append((str(rnum), 5))
    for cost_n in (50000, 80000, 100000, 120000, 150000, 200000, 300000, 500000):
        weighted_lines.append((f'投资{cost_n}铁盟币', 6))
    for p in ('0.2', '0.5', '0.8', '1', '1.29', '1.5', '2', '2.5'):
        weighted_lines.append((f'获得{p}%分成奖励', 6))
    for p in ('0.1', '0.2', '0.3', '0.4', '0.5', '0.8', '1', '1.5'):
        weighted_lines.append((f'获得-{p}%税率奖励', 10))
    for t in (10, 20, 30, 50, 80, 100):
        weighted_lines.append((f'获得{t}票价奖励', 6))
    for lv in range(1, 100):
        weighted_lines.append((f'LV.{lv}', 1))
        weighted_lines.append((f'Lv.{lv}', 1))
        weighted_lines.append((f'x{lv}', 1))
        weighted_lines.append((f'×{lv}', 1))
    for _ in range(250):
        hh, mm, ss = rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)
        weighted_lines.append((f'{hh:02d}:{mm:02d}:{ss:02d}', 2))
        weighted_lines.append((f'{mm:02d}:{ss:02d}', 1))

    # 4. Build closed character vocabulary
    chars = set(BASE_ASCII)
    for line, _ in weighted_lines:
        chars.update(line)
    chars.update(py_cjk)
    chars.update(re.findall(r'[\u4e00-\u9fff]', json.dumps(columba, ensure_ascii=False)))
    # Include all Simplified Chinese chars from i18n/zh-CN.json for broad UI generalization
    chars.update(re.findall(r'[\u4e00-\u9fff]', json.dumps(zh_cn, ensure_ascii=False)))

    for bad in ('\n', '\r', '\t'):
        chars.discard(bad)

    cleaned = []
    for line, weight in weighted_lines:
        line = re.sub(r'\s+', ' ', line).strip()
        if line:
            cleaned.append((line, weight))

    # Ensure every single character in `chars` appears in at least one training line
    present = set(''.join(line for line, _ in cleaned))
    missing = sorted(c for c in chars if c not in present and c != ' ')
    if missing:
        for i in range(0, len(missing), 8):
            chunk = ''.join(missing[i:i + 8])
            cleaned.append((chunk, 3))

    return sorted(chars), cleaned


def extract_backgrounds():
    """Crop real Resonance UI & background patches from local screenshots."""
    bg_dir = os.path.join(WORK, 'backgrounds')
    os.makedirs(bg_dir, exist_ok=True)
    trade_shot = os.path.join(ROOT, 'screenshots', 'resonance', 'trade_buy_lanxin_20261204.png')
    sources = (
        ([trade_shot] if os.path.exists(trade_shot) else [])
        + sorted(glob.glob(os.path.join(ROOT, 'screenshots', 'resonance', '*.png')))[:14]
        + sorted(glob.glob(os.path.join(ROOT, 'screenshots', 'resonance', 'prison-live', '*.png')))[:16]
        + sorted(glob.glob(os.path.join(ROOT, 'screenshots', 'resonance', 'book_maze', '*.png')))[:8]
        + sorted(glob.glob(os.path.join(ROOT, 'dev_tools', 'fixtures', 'resonance', '*.png')))[:8]
    )
    count = 0
    rois = [
        (40, 20, 420, 120),
        (760, 100, 1220, 260),
        (520, 220, 960, 420),
        (60, 320, 480, 520),
        (680, 480, 1180, 660),
        (624, 180, 848, 600),
    ]
    for idx, path in enumerate(sources):
        img = cv2.imread(path)
        if img is None or img.shape[0] < 720 or img.shape[1] < 1280:
            continue
        for r_idx, (x1, y1, x2, y2) in enumerate(rois):
            patch = img[y1:y2, x1:x2]
            if patch.size:
                out = os.path.join(bg_dir, f'bg_{idx:02d}_{r_idx}.png')
                cv2.imwrite(out, patch)
                count += 1
    return count


def main():
    os.makedirs(WORK, exist_ok=True)
    chars, weighted_lines = collect_corpus()

    vocab_path = os.path.join(WORK, 'vocab.txt')
    with open(vocab_path, 'w', encoding='utf-8') as f:
        for ch in chars:
            f.write(('<space>' if ch == ' ' else ch) + '\n')

    corpus_path = os.path.join(WORK, 'corpus.tsv')
    with open(corpus_path, 'w', encoding='utf-8') as f:
        for line, weight in weighted_lines:
            f.write(f'{weight}\t{line}\n')

    bg_count = extract_backgrounds()
    print(f'vocab: {len(chars)} chars -> {vocab_path}')
    print(f'corpus: {len(weighted_lines)} entries -> {corpus_path}')
    print(f'backgrounds: {bg_count} patches -> {os.path.join(WORK, "backgrounds")}')


if __name__ == '__main__':
    main()
