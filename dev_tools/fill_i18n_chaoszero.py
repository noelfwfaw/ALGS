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

PRIORITY_KEYS = ('1 > 2 > 3', '1 > 3 > 2', '2 > 1 > 3', '2 > 3 > 1', '3 > 1 > 2', '3 > 2 > 1')
SLOT_LABELS = (
    {1: '1号位', 2: '2号位', 3: '3号位'},
    {1: '1號位', 2: '2號位', 3: '3號位'},
    {1: 'Slot 1', 2: 'Slot 2', 3: 'Slot 3'},
    {1: '1番枠', 2: '2番枠', 3: '3番枠'},
)
SLOT_PREF_OPTIONS = (
    {'兩者都要': '两者都要（2 张）', '料理1': '仅要目标料理 1', '料理2': '仅要目标料理 2', '不要': '不要料理卡'},
    {'兩者都要': '兩者都要（2 張）', '料理1': '僅要目標料理 1', '料理2': '僅要目標料理 2', '不要': '不要料理卡'},
    {'兩者都要': 'Both Dishes (2 cards)', '料理1': 'Target Dish 1 Only', '料理2': 'Target Dish 2 Only', '不要': 'No Dish Cards'},
    {'兩者都要': '両方とも（2枚）', '料理1': '目標料理 1 のみ', '料理2': '目標料理 2 のみ', '不要': '料理カード不要'},
)
OBSOLETE_KEYS = ('RogueCookingMode',)

SEASON_DIFF_DISASTER = {
    'zh-CN': {
        'help': '仅在选择「赛季卡厄思」时生效。1~11 档为一般模式；选择「灾厄模式」会切换到灾害标签（固定 180pt、无需再次观测、强制梦境模式且无扭曲适应）。',
        '災害': '灾厄模式（固定 180pt）',
    },
    'zh-TW': {
        'help': '僅在選擇「賽季卡厄思」時生效。1~11 檔為一般模式；選擇「災害模式」會切換至災害分頁（固定 180pt、無需再次觀測、強制夢境模式且無扭曲適應）。',
        '災害': '災害模式（固定 180pt）',
    },
    'en-US': {
        'help': 'Applies only to Season Chaos. Tiers 1-11 enter Normal mode; Disaster Mode switches to the Disaster tab (fixed 180pt, no reroll, forced Dream Mode, no Distortion Adaptation).',
        '災害': 'Disaster Mode (Fixed 180pt)',
    },
    'ja-JP': {
        'help': '「シーズンカオス」選択時のみ有効です。1～11は通常モード、「災害モード」は災害タブへ切替（180pt固定・再観測不要・夢境モード強制・歪曲適応なし）。',
        '災害': '災害モード（180pt固定）',
    },
}


def _dish_options(lang_idx, include_none=False):
    out = {'自動': ('自动', '自動', 'Auto', '自動')[lang_idx]}
    if include_none:
        out['無'] = ('无', '無', 'None', 'なし')[lang_idx]
    for key, labels in DISH_NAMES.items():
        out[key] = labels[lang_idx]
    return out


def _priority_options(lang_idx):
    labels = SLOT_LABELS[lang_idx]
    out = {}
    for key in PRIORITY_KEYS:
        nums = [int(ch) for ch in key if ch.isdigit()]
        out[key] = ' > '.join(labels[n] for n in nums)
    return out


GUI_ROGUE = {
    'zh-CN': {
        'Cooking': '赛季料理（播种进化）',
        'SelectorHelp': '事件规则由所有卡厄思肉鸽配置共用。从此处打开选择器修改并保存后，会自动覆盖到 config/rogue/rogue_event_picks.json。',
    },
    'zh-TW': {
        'Cooking': '賽季料理（播種進化）',
        'SelectorHelp': '所有卡厄思肉鴿設定共用事件規則。從此處開啟選擇器修改並儲存後，會自動覆蓋到 config/rogue/rogue_event_picks.json。',
    },
    'en-US': {
        'Cooking': 'Season Cooking (Sowing Evolution)',
        'SelectorHelp': 'Event rules are shared across Chaos Zero Roguelike profiles. Changes saved in the selector opened from here automatically overwrite config/rogue/rogue_event_picks.json.',
    },
    'ja-JP': {
        'Cooking': 'シーズン料理（播種進化）',
        'SelectorHelp': 'イベントルールは全プロファイルで共有されます。ここから開いた選択ツールで保存すると、config/rogue/rogue_event_picks.json に自動で上書きされます。',
    },
}

COOKING_ARGS = {
    'zh-CN': {
        'RogueCookingDish1': {
            'name': '目标料理 1（书签 1）',
            'help': '开局自动加入书签 1，采集与派遣支援会优先寻找带「1」标记的食材，并在休息点一直刷到最高稀有度（神话/紫）。设为「自动」时沿用或自动选择已解锁料理。',
            **_dish_options(0),
        },
        'RogueCookingDish2': {
            'name': '目标料理 2（书签 2）',
            'help': '开局自动加入书签 2，采集与派遣支援会优先寻找带「2」标记的食材，并一直刷到最高稀有度（神话/紫）。设为「无」则只用书签 1。',
            **_dish_options(0, include_none=True),
        },
        'RogueCookingPriority': {
            'name': '料理优先顺序',
            'help': '同时控制「先给谁刷料理」与「高稀有度（神话/传说）料理卡先给谁」。脚本会按此顺位先把顺位靠前角色需要的料理刷到神话，再刷下一顺位；升级料理卡页面同样按此顺位优先。',
            **_priority_options(0),
        },
        'RogueCookingSlot1': {
            'name': '1号位料理需求',
            'help': '每名战斗员最多可装备 2 张不同料理卡（同名卡仅 1 张，高稀有度自动覆盖低稀有度）。设为「不要料理卡」时绝不把料理卡分配给该号位。',
            **SLOT_PREF_OPTIONS[0],
        },
        'RogueCookingSlot2': {
            'name': '2号位料理需求',
            'help': '设置队伍 2号位战斗员需要目标料理 1、目标料理 2、两者都要或不要料理卡。',
            **SLOT_PREF_OPTIONS[0],
        },
        'RogueCookingSlot3': {
            'name': '3号位料理需求',
            'help': '设置队伍 3号位战斗员需要目标料理 1、目标料理 2、两者都要或不要料理卡。',
            **SLOT_PREF_OPTIONS[0],
        },
    },
    'zh-TW': {
        'RogueCookingDish1': {
            'name': '目標料理 1（書籤 1）',
            'help': '開局自動加入書籤 1，採集與派遣支援會優先尋找帶「1」標記的食材，並在休息點一直刷到最高稀有度（神話/紫）。設為「自動」時沿用或自動選擇已解鎖料理。',
            **_dish_options(1),
        },
        'RogueCookingDish2': {
            'name': '目標料理 2（書籤 2）',
            'help': '開局自動加入書籤 2，採集與派遣支援會優先尋找帶「2」標記的食材，並一直刷到最高稀有度（神話/紫）。設為「無」則只用書籤 1。',
            **_dish_options(1, include_none=True),
        },
        'RogueCookingPriority': {
            'name': '料理優先順序',
            'help': '同時控制「先給誰刷料理」與「高稀有度（神話/傳說）料理卡先給誰」。腳本會按此順位先把順位靠前角色需要的料理刷到神話，再刷下一順位；升級料理卡頁面同樣按此順位優先。',
            **_priority_options(1),
        },
        'RogueCookingSlot1': {
            'name': '1號位料理需求',
            'help': '每名戰鬥員最多可裝備 2 張不同料理卡（同名卡僅 1 張，高稀有度自動覆蓋低稀有度）。設為「不要料理卡」時絕不把料理卡分配給該號位。',
            **SLOT_PREF_OPTIONS[1],
        },
        'RogueCookingSlot2': {
            'name': '2號位料理需求',
            'help': '設置隊伍 2號位戰鬥員需要目標料理 1、目標料理 2、兩者都要或不要料理卡。',
            **SLOT_PREF_OPTIONS[1],
        },
        'RogueCookingSlot3': {
            'name': '3號位料理需求',
            'help': '設置隊伍 3號位戰鬥員需要目標料理 1、目標料理 2、兩者都要或不要料理卡。',
            **SLOT_PREF_OPTIONS[1],
        },
    },
    'en-US': {
        'RogueCookingDish1': {
            'name': 'Target Dish 1 (Bookmark 1)',
            'help': 'Bookmarked in Slot 1 at run start and crafted up to Mythic (purple) rarity. Auto keeps or selects an unlocked dish.',
            **_dish_options(2),
        },
        'RogueCookingDish2': {
            'name': 'Target Dish 2 (Bookmark 2)',
            'help': 'Bookmarked in Slot 2 at run start and crafted up to Mythic (purple) rarity. Set to None to use only Bookmark 1.',
            **_dish_options(2, include_none=True),
        },
        'RogueCookingPriority': {
            'name': 'Cooking Priority Order',
            'help': 'Controls both which combatant gets crafted first and who receives higher-rarity (Mythic/Legendary) dish cards and upgrades first.',
            **_priority_options(2),
        },
        'RogueCookingSlot1': {
            'name': 'Slot 1 Dish Preference',
            'help': 'Each combatant can hold up to 2 different dish cards (higher rarity replaces lower). Select No Dish Cards to never assign dish cards to this slot.',
            **SLOT_PREF_OPTIONS[2],
        },
        'RogueCookingSlot2': {
            'name': 'Slot 2 Dish Preference',
            'help': 'Choose whether Slot 2 wants Target Dish 1, Target Dish 2, Both Dishes, or No Dish Cards.',
            **SLOT_PREF_OPTIONS[2],
        },
        'RogueCookingSlot3': {
            'name': 'Slot 3 Dish Preference',
            'help': 'Choose whether Slot 3 wants Target Dish 1, Target Dish 2, Both Dishes, or No Dish Cards.',
            **SLOT_PREF_OPTIONS[2],
        },
    },
    'ja-JP': {
        'RogueCookingDish1': {
            'name': '目標料理 1（ブックマーク 1）',
            'help': '開始時にブックマーク 1 へ登録し、神話（紫）レアリティまで作成します。「自動」は解放済み料理を自動選択します。',
            **_dish_options(3),
        },
        'RogueCookingDish2': {
            'name': '目標料理 2（ブックマーク 2）',
            'help': '開始時にブックマーク 2 へ登録し、神話（紫）レアリティまで作成します。「なし」はブックマーク 1 のみ使用します。',
            **_dish_options(3, include_none=True),
        },
        'RogueCookingPriority': {
            'name': '料理優先順位',
            'help': '「誰の料理を先に作るか」と「高レアリティ（神話/伝説）や強化を誰に優先して渡すか」の両方を制御します。',
            **_priority_options(3),
        },
        'RogueCookingSlot1': {
            'name': '1番枠の料理希望',
            'help': '各戦闘員は異なる料理カードを最大2枚まで装備可能です。「料理カード不要」にするとこの枠には割り当てません。',
            **SLOT_PREF_OPTIONS[3],
        },
        'RogueCookingSlot2': {
            'name': '2番枠の料理希望',
            'help': '2番枠の戦闘員が希望する料理カード（目標料理1・目標料理2・両方・不要）を設定します。',
            **SLOT_PREF_OPTIONS[3],
        },
        'RogueCookingSlot3': {
            'name': '3番枠の料理希望',
            'help': '3番枠の戦闘員が希望する料理カード（目標料理1・目標料理2・両方・不要）を設定します。',
            **SLOT_PREF_OPTIONS[3],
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
        for old in OBSOLETE_KEYS:
            group.pop(old, None)
        for key, value in COOKING_ARGS[lang].items():
            group[key] = value
        diff = group.setdefault('RogueSeasonDifficulty', {})
        diff.update(SEASON_DIFF_DISASTER[lang])
        atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2))
        print('updated', path)


if __name__ == '__main__':
    main()
