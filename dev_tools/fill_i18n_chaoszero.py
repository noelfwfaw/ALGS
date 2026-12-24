"""Fill Chaos Zero Nightmare cooking-season translations in module/config/i18n/*.json.

Usage:
    ./toolkit/python.exe -m dev_tools.fill_i18n_chaoszero
"""

import json
import os

from deploy.atomic import atomic_write

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = ('zh-CN', 'zh-TW', 'en-US', 'ja-JP')

DISH_NAMES = {
    '播種之籽沙拉': ('播种之籽沙拉', '播種之籽沙拉', 'Sowing Seed Salad', '播種の種サラダ'),
    '清蒸百歲蘭': ('清蒸百岁兰', '清蒸百歲蘭', 'Steamed Welwitschia', '蒸しウェルウィッチア'),
    '播種之籽三明治': ('播种之籽三明治', '播種之籽三明治', 'Sowing Seed Sandwich', '播種の種サンドイッチ'),
    '不死鳥之卵歐姆蛋': ('不死鸟之卵欧姆蛋', '不死鳥之卵歐姆蛋', 'Phoenix Egg Omelette', '不死鳥の卵オムレツ'),
    '火蜥蜴布丁': ('火蜥蜴布丁', '火蜥蜴布丁', 'Salamander Pudding', 'サラマンダープリン'),
    '凱福克斯漢堡排': ('凯福克斯汉堡排', '凱福克斯漢堡排', 'Kefox Hamburger Steak', 'ケフォックスハンバーグ'),
    '火蜥蜴生肉': ('火蜥蜴生肉', '火蜥蜴生肉', 'Raw Salamander Meat', 'サラマンダーのユッケ'),
    '杜拉漢角跳牆': ('杜拉汉角跳墙', '杜拉漢角跳牆', 'Dullahan Horn Stew', 'デュラハン角の壺蒸し'),
    '暗星式早午餐': ('暗星式早午餐', '暗星式早午餐', 'Darkstar Brunch', 'ダークスターブランチ'),
    '凱福克斯香辣熱炒': ('凯福克斯香辣热炒', '凱福克斯香辣熱炒', 'Spicy Stir-Fried Kefox', 'ケフォックスのピリ辛炒め'),
    '暗星式烤飯糰': ('暗星式烤饭团', '暗星式烤飯糰', 'Darkstar Grilled Rice Ball', 'ダークスター焼きおにぎり'),
    '酥炸深淵蟲': ('酥炸深渊虫', '酥炸深淵蟲', 'Crispy Fried Abyss Worm', '深淵虫の唐揚げ'),
    '阿比圖姆烤串': ('阿比图姆烤串', '阿比圖姆烤串', 'Abitum Skewers', 'アビトゥムの串焼き'),
    '侵略者能量棒': ('侵略者能量棒', '侵略者能量棒', 'Invader Energy Bar', '侵略者のエナジーバー'),
    '甲蟲拌飯': ('甲虫拌饭', '甲蟲拌飯', 'Beetle Bibimbap', '甲虫ビビンバ'),
}


def _dish_options(lang_idx, include_none=False):
    out = {'自動': ('自动', '自動', 'Auto', '自動')[lang_idx]}
    if include_none:
        out['無'] = ('无', '無', 'None', 'なし')[lang_idx]
    for key, labels in DISH_NAMES.items():
        out[key] = labels[lang_idx]
    return out


GUI_ROGUE = {
    'zh-CN': {'Cooking': '赛季料理（播种进化）'},
    'zh-TW': {'Cooking': '賽季料理（播種進化）'},
    'en-US': {'Cooking': 'Season Cooking (Sowing Evolution)'},
    'ja-JP': {'Cooking': 'シーズン料理（播種進化）'},
}

COOKING_ARGS = {
    'zh-CN': {
        'RogueCookingMode': {
            'name': '料理模式',
            'help': '仅在赛季卡厄思「播种进化」生效。「研究为主」优先制作仍可获得研究资料的料理以解锁新食谱，研究满后再制作书签目标；「刷取卡牌」只制作已加入书签的目标料理。',
            '研究為主': '研究为主',
            '刷取卡牌': '刷取卡牌',
        },
        'RogueCookingDish1': {
            'name': '目标料理 1（书签 1）',
            'help': '开局自动加入书签 1，采集与派遣支援会优先寻找带「1」标记的食材；设为「自动」时保留或自动选择已解锁料理。',
            **_dish_options(0),
        },
        'RogueCookingDish2': {
            'name': '目标料理 2（书签 2）',
            'help': '开局自动加入书签 2，采集与派遣支援会优先寻找带「2」标记的食材；设为「自动」时保留或自动选择已解锁料理，设为「无」则只用书签 1。',
            **_dish_options(0, include_none=True),
        },
    },
    'zh-TW': {
        'RogueCookingMode': {
            'name': '料理模式',
            'help': '僅在賽季卡厄思「播種進化」生效。「研究為主」優先製作仍可獲得研究資料的料理以解鎖新食譜，研究滿後再製作書籤目標；「刷取卡牌」只製作已加入書籤的目標料理。',
            '研究為主': '研究為主',
            '刷取卡牌': '刷取卡牌',
        },
        'RogueCookingDish1': {
            'name': '目標料理 1（書籤 1）',
            'help': '開局自動加入書籤 1，採集與派遣支援會優先尋找帶「1」標記的食材；設為「自動」時保留或自動選擇已解鎖料理。',
            **_dish_options(1),
        },
        'RogueCookingDish2': {
            'name': '目標料理 2（書籤 2）',
            'help': '開局自動加入書籤 2，採集與派遣支援會優先尋找帶「2」標記的食材；設為「自動」時保留或自動選擇已解鎖料理，設為「無」則只用書籤 1。',
            **_dish_options(1, include_none=True),
        },
    },
    'en-US': {
        'RogueCookingMode': {
            'name': 'Cooking Mode',
            'help': 'Applies to Season Chaos "Sowing Evolution". Research Priority crafts unlocked dishes that still grant Research Data before bookmarked targets; Card Farming crafts only bookmarked dishes.',
            '研究為主': 'Research Priority',
            '刷取卡牌': 'Card Farming',
        },
        'RogueCookingDish1': {
            'name': 'Target Dish 1 (Bookmark 1)',
            'help': 'Bookmarked in Slot 1 at run start so gathering and dispatch prioritize its marked ingredients. Auto keeps or selects an unlocked dish.',
            **_dish_options(2),
        },
        'RogueCookingDish2': {
            'name': 'Target Dish 2 (Bookmark 2)',
            'help': 'Bookmarked in Slot 2 at run start so gathering and dispatch prioritize its marked ingredients. Set to None to use only Bookmark 1.',
            **_dish_options(2, include_none=True),
        },
    },
    'ja-JP': {
        'RogueCookingMode': {
            'name': '料理モード',
            'help': 'シーズンカオス「播種進化」で有効。「研究優先」は研究資料を得られる料理を優先作成し、完了後はブックマーク目標を作成します。「カード周回」はブックマークした目標料理のみ作成します。',
            '研究為主': '研究優先',
            '刷取卡牌': 'カード周回',
        },
        'RogueCookingDish1': {
            'name': '目標料理 1（ブックマーク 1）',
            'help': '開始時にブックマーク 1 へ登録し、採集や派遣支援で「1」マーク付き食材を優先します。「自動」は解放済み料理を自動選択します。',
            **_dish_options(3),
        },
        'RogueCookingDish2': {
            'name': '目標料理 2（ブックマーク 2）',
            'help': '開始時にブックマーク 2 へ登録し、採集や派遣支援で「2」マーク付き食材を優先します。「なし」の場合はブックマーク 1 のみ使用します。',
            **_dish_options(3, include_none=True),
        },
    },
}


def main():
    i18n_dir = os.path.join(ROOT, 'module', 'config', 'i18n')
    for lang in LANGS:
        path = os.path.join(i18n_dir, lang + '.json')
        with open(path, 'r', encoding='utf-8') as handle:
            data = json.load(handle)
        data.setdefault('Gui', {}).setdefault('Rogue', {}).update(GUI_ROGUE[lang])
        group = data.setdefault('ChaoszeroRogue', {})
        for key, value in COOKING_ARGS[lang].items():
            group[key] = value
        atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2))
        print('updated', path)


if __name__ == '__main__':
    main()
