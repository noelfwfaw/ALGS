"""Fill Lostsword task names in the generated i18n files."""
import json
import os

from deploy.atomic import atomic_write
from dev_tools.fill_i18n_config import apply_config_text

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS = {
    'LostswordFriend': {
        'zh-CN': {
            'name': '失落好友',
            'help': '打开好友列表，用「一键收发」赠送并领取友情点',
        },
        'zh-TW': {
            'name': '失落好友',
            'help': '開啟好友列表，用「一鍵收發」贈送並領取友情點',
        },
        'en-US': {
            'name': 'Lost Sword: Friends',
            'help': 'Open the friend list and use One-click Send/Receive to give and collect friendship points',
        },
        'ja-JP': {
            'name': 'ロスト：フレンド',
            'help': 'フレンド一覧を開き、「一括送受信」で友情ポイントを贈って受け取る',
        },
    },
    'LostswordRoulette': {
        'zh-CN': {
            'name': '失落之剑轮盘',
            'help': '领取每日免费次数，并消耗所有轮盘票券转动贝迪兔女郎轮盘，处理奖励弹窗后返回主界面。',
        },
        'zh-TW': {
            'name': '失落之劍輪盤',
            'help': '領取每日免費次數，並消耗所有輪盤票券轉動貝迪兔女郎輪盤，處理獎勵彈窗後返回主畫面。',
        },
        'en-US': {
            'name': 'Lostsword Roulette',
            'help': 'Claim the daily free spin, spend every roulette ticket, dismiss rewards, then return to the lobby.',
        },
        'ja-JP': {
            'name': 'ロストソードルーレット',
            'help': 'デイリー無料回転を受け取り、ルーレットチケットがなくなるまで回し、報酬を閉じてロビーに戻ります。',
        },
    },
    'LostswordSlime': {
        'zh-CN': {
            'name': '失落之剑史莱姆竞速',
            'help': '前往村庄左移至竞速向导旁并进入史莱姆竞速赛场，投注应援票券并等待比赛结算领奖后返回大厅。',
        },
        'zh-TW': {
            'name': '失落之劍史萊姆競速',
            'help': '前往村莊左移至競速嚮導旁並進入史萊姆競速賽場，投注應援票券並等待比賽結算領獎後返回大廳。',
        },
        'en-US': {
            'name': 'Lostsword Slime Race',
            'help': 'Enter the village, walk left to the slime race guide, place cheer bets, wait for race rewards, and return to lobby.',
        },
        'ja-JP': {
            'name': 'ロストソードスライムレース',
            'help': '村に移動して左端の案内人からレース場に入り、応援チケットを投票して結果報酬を受け取りロビーに戻ります。',
        },
    },
    'LostswordWorldBoss': {
        'zh-CN': {
            'name': '失落之剑世界领主',
            'help': '每周挑战世界领主，连续战斗直至战败或通关全部5个阶段后返回大厅。',
        },
        'zh-TW': {
            'name': '失落之劍世界領主',
            'help': '每週挑戰世界領主，連續戰鬥直至戰敗或通關全部5個階段後返回大廳。',
        },
        'en-US': {
            'name': 'Lostsword World Boss',
            'help': 'Challenge the weekly World Boss stage by stage until defeat or all 5 stages are cleared, then return to lobby.',
        },
        'ja-JP': {
            'name': 'ロストソードワールドボス',
            'help': '週次のワールドボスに挑戦し、敗北するか全5段階をクリアするまで連戦してロビーに戻ります。',
        },
    },
}


# Each row is ordered zh-TW, en-US, ja-JP.
CONFIG_TEXT = {'Task.LostswordAvalon.name': ('失落公會戰', 'Lostsword Guild War', 'ロストソードギルド戦'),
 'Task.LostswordAvalon.help': ('進「戰斗 → 公會 → 阿瓦隆」，按所選城市把 6 次挑戰機會打完；打完或處于休整期無法進入時自動推遲到下週',
                               'Open Battle → Guild → Avalon and use the six challenges on the selected cities. Defer '
                               'to next week when finished or when Avalon is closed.',
                               '「戦闘 → ギルド → アヴァロン」から指定都市に計6回挑戦します。完了後や休止期間中は次週に延期します。'),
 'LostswordAvalon._info.name': ('公會戰設置', 'Guild War settings', 'ギルド戦設定'),
 'LostswordAvalon._info.help': ('', '', ''),
 'LostswordAvalon.City.name': ('進攻城市 1', 'First target city', '攻撃都市1'),
 'LostswordAvalon.City.help': ('選擇阿瓦隆地圖上優先挑戰的城堡（單個城市最多挑戰 3 次，總計 6 次機會）',
                               'Choose the first Avalon castle to challenge, up to three times out of six total '
                               'challenges.',
                               'アヴァロンで最初に挑む城を選びます。合計6回のうち、各都市に最大3回挑戦できます。'),
 'LostswordAvalon.City2.name': ('進攻城市 2', 'Second target city', '攻撃都市2'),
 'LostswordAvalon.City2.help': ('選擇阿瓦隆地圖上第二個挑戰的城堡（第一個城市打滿 3 次後繼續挑戰此城）',
                                'Choose the next castle after using three challenges on the first city.',
                                '最初の都市に3回挑戦した後、次に挑む城を選びます。'),
 'LostswordShop._info.name': ('商店與交易所設置', 'Shop and exchange settings', 'ショップ・交換所設定'),
 'LostswordShop._info.help': ('每個交易所過濾器用 > 或換行分隔優先級，! 開頭表示排除，寫 全部 可購買非鉆石非排除道具，留空或寫 不買 則跳過該分類。自動跳過需消耗鉆石的道具。',
                              'Separate purchase priorities with > or line breaks. Prefix exclusions with !. Use 全部 to '
                              'buy eligible non-diamond items, or leave blank or use 不买 to skip the category.',
                              '購入優先順は > または改行で区切り、除外は先頭に ! を付けます。全部 はダイヤ不要の対象商品をすべて購入し、空欄または 不买 はカテゴリをスキップします。'),
 'LostswordShop.ExchangeEnable.name': ('開啟交易所掃貨', 'Buy from the exchange', '交換所で購入'),
 'LostswordShop.ExchangeEnable.help': ('領完免費禮包後進入「交易所」，依次掃貨消耗品、突襲、公會、競技場與活動幣頁簽',
                                       'After claiming free packs, visit the consumable, raid, guild, arena and event '
                                       'currency tabs in order.',
                                       '無料パックを受け取った後、消耗品、レイド、ギルド、アリーナ、イベント通貨の順に交換所を巡回します。'),
 'LostswordShop.ConsumableFilter.name': ('消耗品過濾器', 'Consumable filter', '消耗品フィルター'),
 'LostswordShop.ConsumableFilter.help': ('交易所-消耗品購買清單（越靠前越優先），自動跳過所有消耗鉆石的商品',
                                         'Set purchase priority for consumables. Items priced in diamonds are skipped.',
                                         '消耗品の購入優先順です。ダイヤを使う商品はスキップします。'),
 'LostswordShop.RaidFilter.name': ('突襲過濾器', 'Raid filter', 'レイドフィルター'),
 'LostswordShop.RaidFilter.help': ('交易所-突襲購買清單（越靠前越優先）',
                                   'Set purchase priority for the raid exchange.',
                                   'レイド交換所の購入優先順です。'),
 'LostswordShop.GuildFilter.name': ('公會過濾器', 'Guild filter', 'ギルドフィルター'),
 'LostswordShop.GuildFilter.help': ('交易所-公會購買清單（越靠前越優先）',
                                    'Set purchase priority for the guild exchange.',
                                    'ギルド交換所の購入優先順です。'),
 'LostswordShop.ArenaFilter.name': ('競技場過濾器', 'Arena filter', 'アリーナフィルター'),
 'LostswordShop.ArenaFilter.help': ('交易所-競技場購買清單（越靠前越優先）',
                                    'Set purchase priority for the arena exchange.',
                                    'アリーナ交換所の購入優先順です。'),
 'LostswordShop.EventFilter.name': ('活動幣過濾器', 'Event currency filter', 'イベント通貨フィルター'),
 'LostswordShop.EventFilter.help': ('交易所最下方帶截止日期的限時活動幣商店；無活動頁簽時自動跳過，預設排除初級經驗書10個後全部購買',
                                    'Use the limited-time currency tab when available. The default buys all eligible '
                                    'items except the bundle of 10 Basic EXP Books.',
                                    '開催中のみ期間限定通貨タブを使います。既定では初級経験書10冊セットを除く対象商品を購入します。')}


def main():
    for language in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
        path = os.path.join(ROOT, 'module', 'config', 'i18n', language + '.json')
        with open(path, 'r', encoding='utf-8') as file:
            data = json.load(file)
        task_i18n = data.setdefault('Task', {})
        for task_name, locales in TASKS.items():
            task_i18n[task_name] = locales[language]
        apply_config_text(data, language, CONFIG_TEXT)
        atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2))
        print('Updated {}'.format(path))


if __name__ == '__main__':
    main()
