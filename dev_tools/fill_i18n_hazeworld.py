"""Fill the Hazeworld translations of module/config/i18n/*.json.

`config_updater` only generates the key skeleton, it does not invent wording.
This script writes the actual name/help for the Hazeworld menu, tasks and
options, and then the skeleton gets merged back by `config_updater`.

Usage:
    ./toolkit/python.exe -m dev_tools.fill_i18n_hazeworld
"""
import json
import os

from module.config.utils import filepath_i18n

# `datetime.weekday()` is 0 on Monday, the config keys follow the same order.
CORE_DAY_KEYS = [
    'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday',
]


def core_days(names, help_text, options):
    """
    Build the seven weekday entries of the core material group.

    Every day needs its own copy of the option labels: the GUI reads the label
    of a value from the entry of the key that owns the option list.

    Args:
        names (dict[str]): Display name per weekday key.
        help_text (str): Help of every entry.
        options (dict[str]): Label of every core type.

    Returns:
        dict: The seven entries.
    """
    out = {}
    for key in CORE_DAY_KEYS:
        entry = {'name': names[key], 'help': help_text}
        entry.update(options)
        out[key] = entry
    return out


def room_teams(tasks, hours_fmt, none, task_help, hour_help, task_name, hour_name):
    """
    Build the four expedition entries of the command room group.

    Two teams can be out at the same time, each on its own expedition and for its
    own duration, so every team gets a task and an hours setting.

    Args:
        tasks (dict[str]): Display name per expedition.
        hours_fmt (str): Format of the hour labels, `{}` replaced by the number.
        none (str): Label of "do not send this team".
        task_help (str): Help of the task settings.
        hour_help (str): Help of the hours settings.
        task_name (str): Label of the task setting, `{}` replaced by the team.
        hour_name (str): Label of the hours setting, `{}` replaced by the team.

    Returns:
        dict: The four entries.
    """
    task_options = {key: value for key, value in tasks.items()}
    task_options['None'] = none
    hour_options = {str(hour): hours_fmt.format(hour) for hour in (4, 8, 12)}
    out = {}
    for team in (1, 2):
        out[f'Team{team}Task'] = dict(
            {'name': task_name.format(team), 'help': task_help}, **task_options)
        out[f'Team{team}Hours'] = dict(
            {'name': hour_name.format(team), 'help': hour_help}, **hour_options)
    return out

def armor_bosses(boss_names, count_name, count_help, count_fmt,
                 diff_name, diff_help, diff_options):
    """Build per-boss count and difficulty i18n entries for `HazeworldArmor`."""
    count_options = {str(n): count_fmt.format(n) for n in range(6)}
    out = {}
    for boss, label in boss_names.items():
        out[f'{boss}Count'] = dict(
            {'name': count_name.format(label), 'help': count_help}, **count_options)
        out[f'{boss}Difficulty'] = dict(
            {'name': diff_name.format(label), 'help': diff_help}, **diff_options)
    return out


TRANSLATIONS = {
    'zh-CN': {
        'Menu': {
            'Hazeworld': {'name': '苍雾世界', 'help': '苍雾世界的日常任务'},
        },
        'Task': {
            'Hazeworldevent': {
                'name': '限时活动·艾吉斯未解之迷',
                'help': '在限时活动「艾吉斯未解之迷」里扫荡已通关的关卡：进入活动 → 选带 CLEAR 的关卡 → 点「扫荡」'
                        '→ MAX 拉满次数 → 开始扫荡 → 确认结算，一次把体力清完。\n'
                        '前提：关卡必须已经通关。脚本只点「扫荡」，不点「作战准备」，不负责开荒；'
                        '没通关就启用本任务会停在选关页，请先手动通关。\n'
                        'MAX 会自动把次数拉到体力用尽；剩余体力连一把都不够时不点「开始扫荡」，直接收工排到次日。',
            },
            'HazeworldMail': {'name': '邮件', 'help': '领取邮箱里的附件'},
            'HazeworldRoom': {'name': '指挥室', 'help': '收取指挥室资源，并处理远征'},
            'HazeworldExercise': {'name': '演习', 'help': '用每天的演习券打完竞技场'},
            'HazeworldFriend': {'name': '好友', 'help': '给所有好友点赞'},
            'HazeworldTask': {'name': '任务', 'help': '领取每日/每周/每月任务奖励'},
            'HazeworldPass': {'name': '通行证', 'help': '领取通行证任务与等级奖励'},
            'HazeworldSupport': {'name': '支援角色',
                                 'help': '领取支援角色的友情币（绿币）'},
            'HazeworldArmor': {
                'name': '周本·装甲进阶',
                'help': '在资源副本「装甲进阶」按分配次数和难度扫荡逆爱、索贝克、利维坦（三者共享每周 5 次领奖上限，仅支持已通关关卡扫荡）。\n'
                        '优先级高于「核心制造」与「风雪薄明」：当本周次数未刷完且体力不足时，会自动顺延至体力恢复后重试，并将核心制造和风雪薄明排后，避免被抢占体力；本周 5 次清完后自动排到下周一 05:00 刷新。',
            },
            'HazeworldCore': {'name': '核心制造',
                              'help': '在资源副本「核心制造」里扫荡核心材料，消耗体力'},
            'HazeworldSnowstorm': {
                'name': '限时活动·风雪薄明',
                'help': '进入限时活动「风雪薄明」，在「废墟上的方阵」按设定难度扫荡已通关关卡，随后进入「预案笔记」领取每日任务和成就任务奖励。\n'
                        '与「装甲进阶」「核心制造」共享体力调度优先级（装甲进阶 > 核心制造 > 风雪薄明）及指挥室拉起机制：前两者有待消耗体力时优先调度前两者。\n'
                        '注意：只支持扫荡，请先手动通关对应难度。',
            },
            'HazeworldShop': {'name': '精英商店',
                              'help': '在商城-兑换商店-精英商店按购买清单买道具，每周一次'},
            'HazeworldLogistics': {'name': '后勤商店',
                                   'help': '在商城-兑换商店-后勤商店买道具，默认除盾币外全买，每周一次'},
            'HazeworldHonor': {'name': '荣誉凭证',
                               'help': '在商城-荣誉凭证里只买第一格的定向调度券，每周一次'},
        },
        'HazeworldMail': {
            '_info': {'name': '邮件设置', 'help': ''},
            'ClaimAll': {'name': '领取全部邮件',
                         'help': '在邮件页点击「领取全部」，一次领完所有未读邮件的附件'},
        },
        'HazeworldRoom': {
            '_info': {'name': '指挥室设置', 'help': ''},
            'CollectAll': {'name': '收取全部资源',
                           'help': '在指挥室点击「全部收集」，收取已经产出的资源'},
            'Expedition': {'name': '处理远征',
                           'help': '领取已完成的远征，并按配置把队伍重新派出去。远征按小时返回，脚本会按所选的时长再回来一次'},
            **room_teams(
                tasks={'Training': '培养协助', 'Defense': '培养协助-防卫',
                       'Attack': '培养协助-攻击', 'Firepower': '培养协助-火力',
                       'Support': '培养协助-支援'},
                hours_fmt='{}小时', none='不派',
                task_help='这一队派哪个远征。选「不派」就不派这一队',
                hour_help='派多少小时。远征到点才回来，脚本会在这之后再跑一次',
                task_name='第 {} 队远征', hour_name='第 {} 队时长'),
            
        },
        'HazeworldExercise': {
            '_info': {'name': '演习设置', 'help': ''},
            'ProxyBattle': {'name': '使用代理作战',
                            'help': '用「代理作战」一次扫荡完当天所有演习券；关闭后一场场手动开战，可以看到战斗过程'},
        },
        'HazeworldFriend': {
            '_info': {'name': '好友设置', 'help': ''},
            'LikeAll': {'name': '一键点赞',
                        'help': '在好友列表点击「一键点赞」，给所有好友点赞'},
        },
        'HazeworldTask': {
            '_info': {'name': '任务设置', 'help': ''},
            'ClaimDaily': {'name': '领取每日任务奖励',
                           'help': '切到「每日」页签，点击「一键领取」'},
            'ClaimWeekly': {'name': '领取每周任务奖励',
                            'help': '切到「每周」页签，点击「一键领取」'},
            'ClaimMonthly': {'name': '领取每月任务奖励',
                             'help': '切到「每月」页签，点击「一键领取」'},
        },
        'HazeworldPass': {
            '_info': {'name': '通行证设置', 'help': ''},
            'ClaimTask': {'name': '领取通行证任务',
                          'help': '切到「每日任务」「每周任务」「当期任务」页签，各点一次「一键领取」。任务给的积分会让通行证升级，升级后才有等级奖励'},
            'ClaimAll': {'name': '领取等级奖励',
                         'help': '在通行证奖励页点击「一键领取」，领取已达成等级的奖励'},
        },
        'HazeworldSupport': {
            '_info': {'name': '支援角色设置', 'help': ''},
            'ClaimAll': {'name': '领取友情币',
                         'help': '在玩家档案里打开「支援角色」，逐个领取每个支援角色的友情币（绿币），每日上限 50000'},
        },
        'HazeworldArmor': {
            '_info': {
                'name': '装甲进阶设置',
                'help': '每周最多可领取 5 次奖励（三个 Boss 共享总额）。按「逆爱 → 索贝克 → 利维坦」顺序执行，仅对已通关（带扫荡按钮）的难度进行扫荡；如体力不足未清完本周次数，会自动重试并顺延「核心制造」与「风雪薄明」。',
            },
            **armor_bosses(
                boss_names={'Niai': '逆爱', 'Sobek': '索贝克', 'Leviathan': '利维坦'},
                count_name='{} 周扫荡次数',
                count_help='本周计划扫荡该 Boss 的次数（0~5，三项总和建议不超过 5；超出每周剩余上限部分自动忽略）',
                count_fmt='{} 次',
                diff_name='{} 难度',
                diff_help='选择该 Boss 要扫荡的已通关难度（仅支持扫荡）',
                diff_options={'Easy': '1-1 简单', 'Normal': '1-2 普通',
                              'Hard': '1-3 困难', 'Nightmare': '1-4 噩梦',
                              'Hell': '1-5 地狱'},
            ),
        },
        'HazeworldCore': {
            '_info': {'name': '核心制造设置', 'help': ''},
            **core_days(
                names={'Monday': '周一', 'Tuesday': '周二', 'Wednesday': '周三',
                       'Thursday': '周四', 'Friday': '周五', 'Saturday': '周六',
                       'Sunday': '周日'},
                help_text='这一天要刷哪一类核心。选「不刷」就跳过这一天。只有选中的那一条左侧有金色高亮',
                options={'None': '不刷', 'Life': '生命核心', 'Attack': '攻击核心',
                         'Armor': '装甲核心', 'Critical': '暴击核心',
                         'Burst': '爆发核心'},
            ),
            'SweepCount': {'name': '扫荡次数',
                           'help': '0 表示点「MAX」把体力一次花完；填正数则只扫荡这么多次，体力不够时自动降到能打的场数，一点体力都没有就跳过本次。\n关卡用游戏内当前选中的那一关，请先在游戏里选好（脚本不切关卡）'},
        },
        'HazeworldSnowstorm': {
            '_info': {
                'name': '风雪薄明设置',
                'help': '与「核心制造」共用指挥室体力拉起及半天一轮（12 小时）排期；同时开启「核心制造」时优先执行核心制造。',
            },
            'Difficulty': {
                'name': '扫荡难度',
                'help': '选择「废墟上的方阵」中要扫荡的已通关难度（仅支持扫荡，不负责开荒）',
                'Easy': '简单 (LV50)',
                'Normal': '普通 (LV55)',
                'Hard': '困难 (LV65)',
                'Nightmare': '噩梦 (LV70)',
                'Hell': '地狱 (LV90)',
            },
            'SweepCount': {
                'name': '扫荡次数',
                'help': '0 表示点「MAX」把体力一次花完；正数则按指定次数扫荡（超出当前体力时自动按可扫上限处理，体力不足 1 次时跳过扫荡仍去领预案笔记）',
            },
        },
        'HazeworldShop': {
            '_info': {'name': '精英商店设置', 'help': ''},
            'Filter': {
                'name': '商店过滤器',
                'help': '全部：买清单里没被 ! 排除的所有道具；自定义：按下面的购买清单买；不买：什么都不买。\n'
                        '! 排除行在任何档位下都生效，所以盾币和精英演习券在任何档位下都不会被买。',
            },
            'Purchases': {
                'name': '购买清单',
                'help': '每行一条规则，按道具名的子串匹配；一行里用 > 分隔多个关键词，命中任意一个就买；'
                        '! 开头的行表示不买；# 开头是注释。\n'
                        '默认买残响、调度券、自选水晶、核心类、绝密报告、能量合剂，不买盾币和精英演习券。'
                        '留空则什么都不买。\n'
                        '购买顺序是商店内从左到右、同列先上后下，每个道具每次买 1 个；已售罄或金币不够的自动跳过。',
            },
        },
        'HazeworldLogistics': {
            '_info': {'name': '后勤商店设置', 'help': ''},
            'Filter': {
                'name': '商店过滤器',
                'help': '全部：买清单里没被 ! 排除的所有道具；自定义：按下面的购买清单买；不买：什么都不买。\n'
                        '! 排除行在任何档位下都生效，所以盾币在任何档位下都不会被买。',
            },
            'Purchases': {
                'name': '购买清单',
                'help': '每行一条规则，按道具名的子串匹配；一行里用 > 分隔多个关键词，命中任意一个就买；'
                        '! 开头的行表示不买；# 开头是注释。\n'
                        '默认「全部」：货架上有什么买什么，只排除盾币（1 点换无限量的兑换券）。\n'
                        '购买顺序是商店内从左到右、同列先上后下，每个道具每次买 1 个；已售罄或余额不够的自动跳过。',
            },
        },
        'HazeworldHonor': {
            '_info': {'name': '荣誉凭证设置', 'help': ''},
            'Filter': {
                'name': '商店过滤器',
                'help': '全部：买清单里没被 ! 排除的道具；自定义：按下面的购买清单核对名字；不买：什么都不买。\n'
                        '本任务只买货架第一格，所以这里实际是「买不买」的总开关。',
            },
            'Purchases': {
                'name': '购买清单',
                'help': '用来核对货架第一格是不是要买的那个：名字匹配不上就不买，免得游戏换了商品时误买。\n'
                        '每行一条规则，按道具名的子串匹配；一行里用 > 分隔多个关键词；! 开头的行表示不买；# 开头是注释。\n'
                        '默认「定向调度券」；买到该格售罄（或余额不够）为止，限购数量由游戏决定。',
            },
        },
    },
    'zh-TW': {
        'Menu': {
            'Hazeworld': {'name': '蒼霧世界', 'help': '蒼霧世界的日常任務'},
        },
        'Task': {
            'Hazeworldevent': {
                'name': '限時活動·艾吉斯未解之迷',
                'help': '在限時活動「艾吉斯未解之迷」裡掃蕩已通關的關卡：進入活動 → 選帶 CLEAR 的關卡 → 點「掃蕩」'
                        '→ MAX 拉滿次數 → 開始掃蕩 → 確認結算，一次把體力清完。\n'
                        '前提：關卡必須已經通關。腳本只點「掃蕩」，不點「作戰準備」，不負責開荒；'
                        '未通關就啟用本任務會停在選關頁，請先手動通關。\n'
                        'MAX 會自動把次數拉到體力用盡；剩餘體力連一把都不夠時不點「開始掃蕩」，直接收工排到次日。',
            },
            'HazeworldMail': {'name': '郵件', 'help': '領取信箱裡的附件'},
            'HazeworldRoom': {'name': '指揮室', 'help': '收取指揮室資源，並處理遠征'},
            'HazeworldExercise': {'name': '演習', 'help': '用每天的演習券打完競技場'},
            'HazeworldFriend': {'name': '好友', 'help': '給所有好友按讚'},
            'HazeworldTask': {'name': '任務', 'help': '領取每日/每週/每月任務獎勵'},
            'HazeworldPass': {'name': '通行證', 'help': '領取通行證任務與等級獎勵'},
            'HazeworldSupport': {'name': '支援角色',
                                 'help': '領取支援角色的友情幣（綠幣）'},
            'HazeworldArmor': {
                'name': '週本·裝甲進階',
                'help': '在資源副本「裝甲進階」按分配次數與難度掃蕩逆愛、索貝克、利維坦（三者共享每週 5 次領獎上限，僅支援已通關關卡掃蕩）。\n'
                        '優先級高於「核心製造」與「風雪薄明」：本週次數未清完且體力不足時，會自動順延至體力恢復後重試，並將核心製造與風雪薄明排後；本週 5 次清完後排到下週一 05:00 刷新。',
            },
            'HazeworldCore': {'name': '核心製造',
                              'help': '在資源副本「核心製造」裡掃蕩核心材料，消耗體力'},
            'HazeworldSnowstorm': {
                'name': '限時活動·風雪薄明',
                'help': '進入限時活動「風雪薄明」，在「廢墟上的方陣」按設定難度掃蕩已通關關卡，隨後進入「預案筆記」領取每日任務與成就任務獎勵。\n'
                        '與「裝甲進階」「核心製造」共用體力排程優先級（裝甲進階 > 核心製造 > 風雪薄明）及指揮室拉起機制。\n'
                        '注意：僅支援掃蕩，請先手動通關對應難度。',
            },
            'HazeworldShop': {'name': '精英商店',
                              'help': '在商城-兌換商店-精英商店按購買清單買道具，每週一次'},
            'HazeworldLogistics': {'name': '後勤商店',
                                   'help': '在商城-兌換商店-後勤商店買道具，預設除盾幣外全買，每週一次'},
            'HazeworldHonor': {'name': '榮譽憑證',
                               'help': '在商城-榮譽憑證裡只買第一格的定向調度券，每週一次'},
        },
        'HazeworldLogistics': {
            '_info': {'name': '後勤商店設定', 'help': ''},
            'Filter': {
                'name': '商店過濾器',
                'help': '全部：買清單裡沒被 ! 排除的所有道具；自訂：按下面的購買清單買；不買：什麼都不買。\n'
                        '! 排除行在任何檔位下都生效，所以盾幣在任何檔位下都不會被買。',
                '全部': '全部', '自定义': '自訂', '不买': '不買',
            },
            'Purchases': {
                'name': '購買清單',
                'help': '每行一條規則，按道具名的子串匹配；一行裡用 > 分隔多個關鍵詞，命中任意一個就買；'
                        '! 開頭的行表示不買；# 開頭是註解。\n'
                        '預設「全部」：貨架上有什么買什麼，只排除盾幣（1 點換無限量的兌換券）。\n'
                        '購買順序是商店內從左到右、同列先上後下，每個道具每次買 1 個；已售罄或餘額不夠的自動跳過。',
            },
        },
        'HazeworldMail': {
            '_info': {'name': '郵件設定', 'help': ''},
            'ClaimAll': {'name': '領取全部郵件',
                         'help': '在郵件頁點擊「領取全部」，一次領完所有未讀郵件的附件'},
        },
        'HazeworldRoom': {
            '_info': {'name': '指揮室設定', 'help': ''},
            'CollectAll': {'name': '收取全部資源',
                           'help': '在指揮室點擊「全部收集」，收取已經產出的資源'},
            'Expedition': {'name': '處理遠征',
                           'help': '領取已完成的遠征，並按設定把隊伍重新派出去。遠征按小時返回，腳本會按所選的時長再回來一次'},
            **room_teams(
                tasks={'Training': '培養協助', 'Defense': '培養協助-防衛',
                       'Attack': '培養協助-攻擊', 'Firepower': '培養協助-火力',
                       'Support': '培養協助-支援'},
                hours_fmt='{}小時', none='不派',
                task_help='這一隊派哪個遠征。選「不派」就不派這一隊',
                hour_help='派多少小時。遠征到點才回來，腳本會在這之後再跑一次',
                task_name='第 {} 隊遠征', hour_name='第 {} 隊時長'),
            
        },
        'HazeworldExercise': {
            '_info': {'name': '演習設定', 'help': ''},
            'ProxyBattle': {'name': '使用代理作戰',
                            'help': '用「代理作戰」一次掃蕩完當天所有演習券；關閉後一場場手動開戰，可以看到戰鬥過程'},
        },
        'HazeworldFriend': {
            '_info': {'name': '好友設定', 'help': ''},
            'LikeAll': {'name': '一鍵按讚',
                        'help': '在好友列表點擊「一鍵點讚」，給所有好友按讚'},
        },
        'HazeworldTask': {
            '_info': {'name': '任務設定', 'help': ''},
            'ClaimDaily': {'name': '領取每日任務獎勵',
                           'help': '切到「每日」頁籤，點擊「一鍵領取」'},
            'ClaimWeekly': {'name': '領取每週任務獎勵',
                            'help': '切到「每週」頁籤，點擊「一鍵領取」'},
            'ClaimMonthly': {'name': '領取每月任務獎勵',
                             'help': '切到「每月」頁籤，點擊「一鍵領取」'},
        },
        'HazeworldPass': {
            '_info': {'name': '通行證設定', 'help': ''},
            'ClaimTask': {'name': '領取通行證任務',
                          'help': '切到「每日任務」「每週任務」「當期任務」頁籤，各點一次「一鍵領取」。任務給的積分會讓通行證升級，升級後才有等級獎勵'},
            'ClaimAll': {'name': '領取等級獎勵',
                         'help': '在通行證獎勵頁點擊「一鍵領取」，領取已達成等級的獎勵'},
        },
        'HazeworldSupport': {
            '_info': {'name': '支援角色設定', 'help': ''},
            'ClaimAll': {'name': '領取友情幣',
                         'help': '在玩家檔案裡打開「支援角色」，逐個領取每個支援角色的友情幣（綠幣），每日上限 50000'},
        },
        'HazeworldArmor': {
            '_info': {
                'name': '裝甲進階設定',
                'help': '每週最多可領取 5 次獎勵（三個 Boss 共享總額）。依「逆愛 → 索貝克 → 利維坦」順序執行，僅掃蕩已通關難度；體力不足未清完時自動重試並順延「核心製造」與「風雪薄明」。',
            },
            **armor_bosses(
                boss_names={'Niai': '逆愛', 'Sobek': '索貝克', 'Leviathan': '利維坦'},
                count_name='{} 週掃蕩次數',
                count_help='本週預計掃蕩該 Boss 的次數（0~5，三項總和建議不超過 5）',
                count_fmt='{} 次',
                diff_name='{} 難度',
                diff_help='選擇該 Boss 要掃蕩的已通關難度（僅支援掃蕩）',
                diff_options={'Easy': '1-1 簡單', 'Normal': '1-2 普通',
                              'Hard': '1-3 困難', 'Nightmare': '1-4 噩夢',
                              'Hell': '1-5 地獄'},
            ),
        },
        'HazeworldCore': {
            '_info': {'name': '核心製造設定', 'help': ''},
            **core_days(
                names={'Monday': '週一', 'Tuesday': '週二', 'Wednesday': '週三',
                       'Thursday': '週四', 'Friday': '週五', 'Saturday': '週六',
                       'Sunday': '週日'},
                help_text='這一天要刷哪一類核心。選「不刷」就跳過這一天。只有選中的那一條左側有金色高亮',
                options={'None': '不刷', 'Life': '生命核心', 'Attack': '攻擊核心',
                         'Armor': '裝甲核心', 'Critical': '暴擊核心',
                         'Burst': '爆發核心'},
            ),
            'SweepCount': {'name': '掃蕩次數',
                           'help': '0 表示點「MAX」把體力一次花完；填正數則只掃蕩這麼多次，體力不夠時自動降到能打的場數，一點體力都沒有就跳過本次。\n關卡用遊戲內當前選中的那一關，請先在遊戲裡選好（腳本不切關卡）'},
        },
        'HazeworldSnowstorm': {
            '_info': {
                'name': '風雪薄明設定',
                'help': '與「核心製造」共用指揮室體力拉起及半天一輪（12 小時）排程；同時開啟「核心製造」時優先執行核心製造。',
            },
            'Difficulty': {
                'name': '掃蕩難度',
                'help': '選擇「廢墟上的方陣」中要掃蕩的已通關難度（僅支援掃蕩，不負責開荒）',
                'Easy': '簡單 (LV50)',
                'Normal': '普通 (LV55)',
                'Hard': '困難 (LV65)',
                'Nightmare': '噩夢 (LV70)',
                'Hell': '地獄 (LV90)',
            },
            'SweepCount': {
                'name': '掃蕩次數',
                'help': '0 表示點「MAX」把體力一次花完；正數則按指定次數掃蕩（體力不足 1 次時跳過掃蕩仍去領預案筆記）',
            },
        },
        'HazeworldShop': {
            '_info': {'name': '精英商店設定', 'help': ''},
            'Filter': {
                'name': '商店過濾器',
                'help': '全部：買清單裡沒被 ! 排除的所有道具；自訂：按下面的購買清單買；不買：什麼都不買。\n'
                        '! 排除行在任何檔位下都生效，所以盾幣和精英演習券在任何檔位下都不會被買。',
                '全部': '全部', '自定义': '自訂', '不买': '不買',
            },
            'Purchases': {
                'name': '購買清單',
                'help': '每行一條規則，按道具名的子串匹配；一行裡用 > 分隔多個關鍵詞，命中任意一個就買；'
                        '! 開頭的行表示不買；# 開頭是註解。\n'
                        '預設買殘響、調度券、自選水晶、核心類、絕密報告、能量合劑，不買盾幣和精英演習券。'
                        '留空則什麼都不買。\n'
                        '購買順序是商店內從左到右、同列先上後下，每個道具每次買 1 個；已售罄或金幣不夠的自動跳過。',
            },
        },
        'HazeworldHonor': {
            '_info': {'name': '榮譽憑證設定', 'help': ''},
            'Filter': {
                'name': '商店過濾器',
                'help': '全部：買清單裡沒被 ! 排除的道具；自訂：按下面的購買清單核對名字；不買：什麼都不買。\n'
                        '本任務只買貨架第一格，所以這裡實際是「買不買」的總開關。',
                '全部': '全部', '自定义': '自訂', '不买': '不買',
            },
            'Purchases': {
                'name': '購買清單',
                'help': '用來核對貨架第一格是不是要買的那個：名字對不上就不買，免得遊戲換了商品時誤買。\n'
                        '每行一條規則，按道具名的子串匹配；一行裡用 > 分隔多個關鍵詞；! 開頭的行表示不買；# 開頭是註解。\n'
                        '預設「定向調度券」；買到該格售罄（或餘額不夠）為止，限購數量由遊戲決定。',
            },
        },
    },
    'en-US': {
        'Menu': {
            'Hazeworld': {'name': 'Hazeworld', 'help': 'Daily routines of Hazeworld'},
        },
        'Task': {
            'Hazeworldevent': {
                'name': 'Event: 艾吉斯未解之迷',
                'help': 'Sweep a cleared stage in the limited event 「艾吉斯未解之迷」: enter the event, pick a stage '
                        'marked CLEAR, press Sweep, then MAX to spend all stamina, Start Sweep and confirm the result.\n'
                        'The stage must be cleared already. The script presses Sweep only, never Battle Prep, and does '
                        'not clear stages for you; clear it manually before enabling this task or it stalls on the stage list.\n'
                        'MAX spends stamina down to the last affordable run; when even one sweep is unaffordable, the script stops without pressing Start Sweep and schedules the next daily run.',
            },
            'HazeworldMail': {'name': 'Mail', 'help': 'Claim mail attachments'},
            'HazeworldRoom': {'name': 'Command room',
                              'help': 'Collect resources and handle expeditions'},
            'HazeworldExercise': {'name': 'Exercise',
                                  'help': 'Spend the daily exercise tickets in the arena'},
            'HazeworldFriend': {'name': 'Friend', 'help': 'Like all friends'},
            'HazeworldTask': {'name': 'Mission',
                              'help': 'Claim daily, weekly and monthly mission rewards'},
            'HazeworldPass': {'name': 'Battle pass',
                              'help': 'Claim battle pass missions and level rewards'},
            'HazeworldSupport': {'name': 'Support character',
                                 'help': 'Claim the friendship coins of support characters'},
            'HazeworldArmor': {
                'name': 'Weekly: Armor advancement',
                'help': 'Sweep cleared bosses in 「装甲进阶」 (Niai, Sobek, Leviathan), sharing a 5-run weekly reward cap.\n'
                        'Higher priority than Core material and Snowstorm: if stamina runs short before finishing the weekly runs, retries after stamina regenerates and defers Core & Snowstorm behind it; schedules to next Monday 05:00 once done.',
            },
            'HazeworldCore': {'name': 'Core material',
                              'help': 'Sweep core material stages in the resource dungeon, spends stamina'},
            'HazeworldSnowstorm': {
                'name': 'Event: 风雪薄明',
                'help': 'Enter limited event 「风雪薄明」, sweep the selected cleared difficulty in 「废墟上的方阵」, then claim daily and achievement rewards in 「预案笔记」.\n'
                        'Priority order with stamina-spending tasks: Armor advancement > Core material > Snowstorm.\n'
                        'Sweep-only: clear the target difficulty manually beforehand.',
            },
            'HazeworldShop': {'name': 'Elite shop',
                              'help': 'Buy from the elite shop of the mall exchange with a purchase list, weekly'},
            'HazeworldLogistics': {'name': 'Logistics shop',
                                   'help': 'Buy from the logistics shop of the exchange shop, everything but 盾币 by default, once a week'},
            'HazeworldHonor': {'name': 'Honor shop',
                               'help': 'Buy only the first card (定向调度券) of the honour shop in the mall, once a week'},
        },
        'HazeworldLogistics': {
            '_info': {'name': 'Logistics shop settings', 'help': ''},
            'Filter': {
                'name': 'Shop filter',
                'help': 'All: buy everything the list does not exclude with !; Custom: follow the purchase list below; '
                        'None: buy nothing.\n'
                        'The ! lines hold in every mode, so 盾币 is never bought whichever mode is selected.',
                '全部': 'All', '自定义': 'Custom', '不买': 'None',
            },
            'Purchases': {
                'name': 'Purchase list',
                'help': 'One rule per line, matched as a substring of the item name; inside a line > separates '
                        'alternatives and any hit buys; a line starting with ! excludes; # starts a comment.\n'
                        'The default is All: buy whatever is on the shelf, 盾币 alone excepted (it is a 1 point '
                        'conversion ticket with unlimited stock).\n'
                        'The order is left to right, top card before bottom card, one of each per run; sold out or '
                        'unaffordable cards are skipped.',
            },
        },
        'HazeworldMail': {
            '_info': {'name': 'Mail settings', 'help': ''},
            'ClaimAll': {'name': 'Claim all mails',
                         'help': 'Press "Claim all" on the mail page to take every unread attachment'},
        },
        'HazeworldRoom': {
            '_info': {'name': 'Command room settings', 'help': ''},
            'CollectAll': {'name': 'Collect all resources',
                           'help': 'Press "Collect all" in the command room'},
            'Expedition': {'name': 'Handle expeditions',
                           'help': 'Claim finished expeditions and send the teams out again. An expedition comes back after the hours it was sent for, and the script returns then'},
            **room_teams(
                tasks={'Training': 'Training aid', 'Defense': 'Training aid - defense',
                       'Attack': 'Training aid - attack', 'Firepower': 'Training aid - firepower',
                       'Support': 'Training aid - support'},
                hours_fmt='{} hours', none='Do not send',
                task_help='Which expedition this team runs. "Do not send" leaves the team idle',
                hour_help='How many hours to send them for. The script comes back after the expedition returns',
                task_name='Team {} expedition', hour_name='Team {} duration'),
            
        },
        'HazeworldExercise': {
            '_info': {'name': 'Exercise settings', 'help': ''},
            'ProxyBattle': {'name': 'Use proxy battle',
                            'help': 'Sweep every ticket of the day with "代理作战"; turn it off to fight one by one and watch the fights'},
        },
        'HazeworldFriend': {
            '_info': {'name': 'Friend settings', 'help': ''},
            'LikeAll': {'name': 'Like all friends',
                        'help': 'Press "Like all" in the friend list'},
        },
        'HazeworldTask': {
            '_info': {'name': 'Mission settings', 'help': ''},
            'ClaimDaily': {'name': 'Claim daily mission rewards',
                           'help': 'Switch to the "Daily" tab and press "Claim all"'},
            'ClaimWeekly': {'name': 'Claim weekly mission rewards',
                            'help': 'Switch to the "Weekly" tab and press "Claim all"'},
            'ClaimMonthly': {'name': 'Claim monthly mission rewards',
                             'help': 'Switch to the "Monthly" tab and press "Claim all"'},
        },
        'HazeworldPass': {
            '_info': {'name': 'Battle pass settings', 'help': ''},
            'ClaimTask': {'name': 'Claim battle pass missions',
                          'help': 'Switch to the "Daily", "Weekly" and "Period" tab and press "Claim all" on each. The missions grant the points that level the pass up, and a level is what holds a reward'},
            'ClaimAll': {'name': 'Claim level rewards',
                         'help': 'Press "Claim all" on the reward view of the battle pass to claim the rewards of every level reached'},
        },
        'HazeworldSupport': {
            '_info': {'name': 'Support character settings', 'help': ''},
            'ClaimAll': {'name': 'Claim friendship coins',
                         'help': 'Open "支援角色" in the player profile and claim every support character, 50000 per day at most'},
        },
        'HazeworldArmor': {
            '_info': {
                'name': 'Armor advancement settings',
                'help': 'Weekly shared limit of 5 reward claims across all 3 bosses. Executes in order Niai -> Sobek -> Leviathan (sweep-only). If stamina runs short, reschedules itself and defers HazeworldCore & HazeworldSnowstorm.',
            },
            **armor_bosses(
                boss_names={'Niai': 'Niai', 'Sobek': 'Sobek', 'Leviathan': 'Leviathan'},
                count_name='{} weekly runs',
                count_help='Planned weekly sweeps for this boss (0-5; total across all bosses capped at 5 per week)',
                count_fmt='{}',
                diff_name='{} difficulty',
                diff_help='Cleared stage difficulty to sweep for this boss (sweep-only)',
                diff_options={'Easy': '1-1 Easy', 'Normal': '1-2 Normal',
                              'Hard': '1-3 Hard', 'Nightmare': '1-4 Nightmare',
                              'Hell': '1-5 Hell'},
            ),
        },
        'HazeworldCore': {
            '_info': {'name': 'Core material settings', 'help': ''},
            **core_days(
                names={'Monday': 'Monday', 'Tuesday': 'Tuesday', 'Wednesday': 'Wednesday',
                       'Thursday': 'Thursday', 'Friday': 'Friday', 'Saturday': 'Saturday',
                       'Sunday': 'Sunday'},
                help_text='Which core to farm that day. "Skip" leaves the day alone. Only the selected entry has the gold bar on its left edge',
                options={'None': 'Skip', 'Life': 'Life core', 'Attack': 'Attack core',
                         'Armor': 'Armor core', 'Critical': 'Critical core',
                         'Burst': 'Burst core'},
            ),
            'SweepCount': {'name': 'Sweep count',
                           'help': '0 presses "MAX" and spends every bit of stamina, a positive number sweeps exactly that many runs. A count the stamina cannot pay for is reduced to what it pays for, and a run without a single run worth of stamina is skipped.\nThe stage is whatever the game has selected, pick it in game first, the script does not change it'},
        },
        'HazeworldSnowstorm': {
            '_info': {
                'name': 'Snowstorm event settings',
                'help': 'Shares the 12-hour schedule and Command Room stamina pull with HazeworldCore; HazeworldCore has higher priority when both are enabled.',
            },
            'Difficulty': {
                'name': 'Sweep difficulty',
                'help': 'Cleared difficulty to sweep in 「废墟上的方阵」 (sweep-only, does not clear locked stages)',
                'Easy': 'Easy (LV50)',
                'Normal': 'Normal (LV55)',
                'Hard': 'Hard (LV65)',
                'Nightmare': 'Nightmare (LV70)',
                'Hell': 'Hell (LV90)',
            },
            'SweepCount': {
                'name': 'Sweep count',
                'help': '0 presses "MAX" to spend all stamina; positive integer caps runs to that count (still claims 「预案笔记」 if stamina < 1 run)',
            },
        },
        'HazeworldShop': {
            '_info': {'name': 'Elite shop settings', 'help': ''},
            'Filter': {
                'name': 'Shop filter',
                'help': 'All: buy everything the list does not exclude with !; Custom: follow the purchase list below; '
                        'None: buy nothing.\n'
                        'The ! lines hold in every mode, so 盾币 and 精英演习券 are never bought whichever mode is selected.',
                '全部': 'All', '自定义': 'Custom', '不买': 'None',
            },
            'Purchases': {
                'name': 'Purchase list',
                'help': 'One rule per line, matched as a substring of the item name; inside a line > separates '
                        'alternatives and any hit buys; a line starting with ! excludes; # starts a comment.\n'
                        'The default buys 残响, 调度券, 自选水晶, 核心, 绝密报告 and 能量合剂, and never 盾币 or 精英演习券. '
                        'Leave it blank to buy nothing.\n'
                        'The order is the shop order, left to right and top to bottom within a column, one of each '
                        'item per run; sold-out cards and cards the gold cannot cover are skipped.',
            },
        },
        'HazeworldHonor': {
            '_info': {'name': 'Honor shop settings', 'help': ''},
            'Filter': {
                'name': 'Shop filter',
                'help': 'All: buy everything the list does not exclude with !; Custom: check the first card against '
                        'the list below; None: buy nothing.\n'
                        'This task only ever buys the first card of the shelf, so this is really an on/off switch.',
                '全部': 'All', '自定义': 'Custom', '不买': 'None',
            },
            'Purchases': {
                'name': 'Purchase list',
                'help': 'Used to check that the first card really is the wanted item: when the name does not match, '
                        'nothing is bought, so a week in which the game puts something else first is left alone.\n'
                        'One rule per line, matched as a substring of the item name; inside a line > separates '
                        'alternatives; a line starting with ! excludes; # starts a comment.\n'
                        'The default is 定向调度券. It buys until the card is sold out or the balance runs out; how '
                        'many are on offer is up to the game.',
            },
        },
    },
    'ja-JP': {
        'Menu': {
            'Hazeworld': {'name': 'ヘイズワールド', 'help': 'ヘイズワールドの日課'},
        },
        'Task': {
            'Hazeworldevent': {
                'name': '期間限定イベント・艾吉斯未解之迷',
                'help': '期間限定イベント「艾吉斯未解之迷」でクリア済みステージを掃蕩：イベントに入り、CLEAR 表示の'
                        'ステージを選び、「掃蕩」→ MAX で回数を最大化 → 開始掃蕩 → 結果確認、でスタミナを一度に消費する。\n'
                        '前提：ステージはクリア済みであること。スクリプトは「掃蕩」だけを押し、「作戦準備」は押さない。'
                        '未クリアの開拓はしないので、手動でクリアしてから有効にすること。\n'
                        'MAX がスタミナを使い切るまで回数を自動調整する。1 回分も足りなくなったら「開始掃蕩」を押さずに終了し、翌日の日次更新まで待つ。',
            },
            'HazeworldMail': {'name': 'メール', 'help': 'メールの添付を受け取る'},
            'HazeworldRoom': {'name': '司令室', 'help': '司令室の資源回収と遠征'},
            'HazeworldExercise': {'name': '演習', 'help': '毎日の演習券でアリーナを消化する'},
            'HazeworldFriend': {'name': 'フレンド', 'help': 'フレンド全員にいいね'},
            'HazeworldTask': {'name': 'ミッション',
                              'help': 'デイリー・ウィークリー・マンスリーミッションの報酬を受け取る'},
            'HazeworldPass': {'name': 'パス', 'help': 'パスのミッションとレベル報酬を受け取る'},
            'HazeworldSupport': {'name': '支援キャラ',
                                 'help': '支援キャラの友情コイン（緑コイン）を受け取る'},
            'HazeworldArmor': {
                'name': '週次・装甲進階',
                'help': '資源ダンジョン「装甲進階」で逆愛・ソベク・リヴァイアサンを割り当て回数と難易度で掃討する（週間報酬上限 5 回共有・掃討専用）。\n'
                        '「コア製造」「風雪薄明」より優先度が高く、スタミナ不足時は回復後に再試行し、後続の 2 タスクを後ろへ送る。完了後は翌週月曜 05:00 にスケジュール。',
            },
            'HazeworldCore': {'name': 'コア製造',
                              'help': '資源ダンジョンの「コア製造」でコア素材を掃討する（スタミナ消費）'},
            'HazeworldSnowstorm': {
                'name': '期間限定イベント・風雪薄明',
                'help': '期間限定イベント「風雪薄明」に入り、「廃墟上の陣」で選択したクリア済み難易度を掃討し、その後「予案筆記」のデイリー・実績報酬を受け取る。\n'
                        '優先度順：装甲進階 > コア製造 > 風雪薄明。\n'
                        '掃討専用：事前に対象難易度を手動クリアしておくこと。',
            },
            'HazeworldShop': {'name': 'エリートショップ',
                              'help': 'ショップの交換所にあるエリートショップで購入リストに従って購入する（毎週）'},
            'HazeworldLogistics': {'name': '後勤ショップ',
                                   'help': '商城-兌換商店-後勤商店でアイテムを購入する。既定では盾幣以外を全部買い、週 1 回'},
            'HazeworldHonor': {'name': '栄誉ショップ',
                               'help': '商城-栄誉証で 1 番目のカード（定向調度券）だけを購入する（毎週）'},
        },
        'HazeworldLogistics': {
            '_info': {'name': '後勤ショップ設定', 'help': ''},
            'Filter': {
                'name': 'ショップフィルター',
                'help': 'すべて：! で除外されていない全アイテムを購入；カスタム：下の購入リストに従う；'
                        '購入しない：何も買わない。\n'
                        '! の除外行はどのモードでも有効なので、盾幣はどのモードでも買わない。',
                '全部': 'すべて', '自定义': 'カスタム', '不买': '購入しない',
            },
            'Purchases': {
                'name': '購入リスト',
                'help': '1 行 1 ルール、アイテム名の部分一致；行内の > は候補の区切りで、いずれかが一致すれば購入；'
                        '! で始まる行は除外；# で始まる行はコメント。\n'
                        '既定は「すべて」：棚にあるものを買い、盾幣だけは除外する（1 ポイントで無限に交換できる券）。\n'
                        '購入順はショップ内の左から右、同じ列は上から下。1 回の実行で各アイテム 1 個。'
                        '売り切れや残高不足のカードは自動で飛ばす。',
            },
        },
        'HazeworldMail': {
            '_info': {'name': 'メール設定', 'help': ''},
            'ClaimAll': {'name': 'メールをすべて受け取る',
                         'help': 'メール画面で「すべて受け取る」を押す'},
        },
        'HazeworldRoom': {
            '_info': {'name': '司令室設定', 'help': ''},
            'CollectAll': {'name': '資源をすべて回収',
                           'help': '司令室で「すべて回収」を押す'},
            'Expedition': {'name': '遠征を処理',
                           'help': '完了した遠征を受け取り、設定に従って部隊を再派遣する。遠征は時間で戻るので、その時間後にまた実行する'},
            **room_teams(
                tasks={'Training': '育成支援', 'Defense': '育成支援-防衛',
                       'Attack': '育成支援-攻撃', 'Firepower': '育成支援-火力',
                       'Support': '育成支援-支援'},
                hours_fmt='{}時間', none='派遣しない',
                task_help='この部隊が請ける遠征。「派遣しない」ならこの部隊は動かさない',
                hour_help='何時間で派遣するか。遠征が戻った頃にまた実行する',
                task_name='第{}部隊の遠征', hour_name='第{}部隊の時間'),
            
        },
        'HazeworldExercise': {
            '_info': {'name': '演習設定', 'help': ''},
            'ProxyBattle': {'name': '代理作戦を使う',
                            'help': '「代理作戦」でその日の演習券をまとめて消化する。オフにすると 1 戦ずつ手動で戦い、戦闘を見られる'},
        },
        'HazeworldFriend': {
            '_info': {'name': 'フレンド設定', 'help': ''},
            'LikeAll': {'name': '一括いいね',
                        'help': 'フレンド一覧で「一括いいね」を押す'},
        },
        'HazeworldTask': {
            '_info': {'name': 'ミッション設定', 'help': ''},
            'ClaimDaily': {'name': 'デイリーミッション報酬を受け取る',
                           'help': '「デイリー」タブに切り替えて「すべて受け取る」を押す'},
            'ClaimWeekly': {'name': 'ウィークリーミッション報酬を受け取る',
                            'help': '「ウィークリー」タブに切り替えて「すべて受け取る」を押す'},
            'ClaimMonthly': {'name': 'マンスリーミッション報酬を受け取る',
                             'help': '「マンスリー」タブに切り替えて「すべて受け取る」を押す'},
        },
        'HazeworldPass': {
            '_info': {'name': 'パス設定', 'help': ''},
            'ClaimTask': {'name': 'パスのミッションを受け取る',
                          'help': '「デイリー」「ウィークリー」「期間」タブに切り替えて、それぞれ「すべて受け取る」を押す。ミッションのポイントでパスがレベルアップし、レベルごとに報酬がある'},
            'ClaimAll': {'name': 'レベル報酬を受け取る',
                         'help': 'パスの報酬画面で「すべて受け取る」を押し、到達したレベルの報酬を受け取る'},
        },
        'HazeworldSupport': {
            '_info': {'name': '支援キャラ設定', 'help': ''},
            'ClaimAll': {'name': '友情コインを受け取る',
                         'help': 'プレイヤープロフィールの「支援キャラ」を開き、各支援キャラの友情コインを受け取る（1日の上限は 50000）'},
        },
        'HazeworldArmor': {
            '_info': {
                'name': '装甲進階設定',
                'help': '3 ボス合計で週 5 回まで報酬を受け取れる。逆愛 → ソベク → リヴァイアサンの順にクリア済み難易度を掃討し、スタミナ不足時はコア製造と風雪薄明を後ろに送る。',
            },
            **armor_bosses(
                boss_names={'Niai': '逆愛', 'Sobek': 'ソベク', 'Leviathan': 'リヴァイアサン'},
                count_name='{} 週間掃討回数',
                count_help='このボスの週間目標回数（0〜5、合計 5 回上限）',
                count_fmt='{} 回',
                diff_name='{} 難易度',
                diff_help='掃討するクリア済み難易度（掃討専用）',
                diff_options={'Easy': '1-1 簡単', 'Normal': '1-2 普通',
                              'Hard': '1-3 困難', 'Nightmare': '1-4 悪夢',
                              'Hell': '1-5 地獄'},
            ),
        },
        'HazeworldCore': {
            '_info': {'name': 'コア製造設定', 'help': ''},
            **core_days(
                names={'Monday': '月曜', 'Tuesday': '火曜', 'Wednesday': '水曜',
                       'Thursday': '木曜', 'Friday': '金曜', 'Saturday': '土曜',
                       'Sunday': '日曜'},
                help_text='その日に周回するコアの種類。「周回しない」ならその日は何もしない。選択中の項目だけ左端が金色に光る',
                options={'None': '周回しない', 'Life': '生命コア', 'Attack': '攻撃コア',
                         'Armor': '装甲コア', 'Critical': '会心コア',
                         'Burst': '爆発コア'},
            ),
            'SweepCount': {'name': '掃討回数',
                           'help': '0 は「MAX」を押してスタミナを使い切る。正の数ならその回数だけ掃討する。スタミナが足りない分は払える回数まで減らし、1回分も足りなければ今回は行わない。\nステージはゲーム内で選択中のものを使う（スクリプトは切り替えない）'},
        },
        'HazeworldSnowstorm': {
            '_info': {
                'name': '風雪薄明設定',
                'help': '「コア製造」と 12 時間周期および司令室連動を共有し、同時有効時は「コア製造」を優先する。',
            },
            'Difficulty': {
                'name': '掃討難易度',
                'help': '「廃墟上の陣」で掃討するクリア済み難易度を選択（掃討専用）',
                'Easy': '簡単 (LV50)',
                'Normal': '普通 (LV55)',
                'Hard': '困難 (LV65)',
                'Nightmare': '悪夢 (LV70)',
                'Hell': '地獄 (LV90)',
            },
            'SweepCount': {
                'name': '掃討回数',
                'help': '0 で「MAX」掃討、正の整数で回数指定（1 回分不足時は掃討をスキップして予案筆記のみ回収）',
            },
        },
        'HazeworldShop': {
            '_info': {'name': 'エリートショップ設定', 'help': ''},
            'Filter': {
                'name': 'ショップフィルター',
                'help': 'すべて：! で除外されていない全アイテムを購入；カスタム：下の購入リストに従う；'
                        '購入しない：何も買わない。\n'
                        '! の除外行はどのモードでも有効なので、盾幣と精英演習券はどのモードでも買わない。',
                '全部': 'すべて', '自定义': 'カスタム', '不买': '購入しない',
            },
            'Purchases': {
                'name': '購入リスト',
                'help': '1 行 1 ルール、アイテム名の部分一致；行内の > は候補の区切りで、いずれかが一致すれば購入；'
                        '! で始まる行は除外；# で始まる行はコメント。\n'
                        '既定では残響・調度券・自選水晶・核心・絶密報告・能量合剤を購入し、盾幣と精英演習券は購入しない。'
                        '空欄なら何も買わない。\n'
                        '購入順はショップ内の左から右、同じ列は上から下。1 回の実行で各アイテム 1 個。'
                        '売り切れやゴールド不足のカードは自動で飛ばす。',
            },
        },
        'HazeworldHonor': {
            '_info': {'name': '栄誉ショップ設定', 'help': ''},
            'Filter': {
                'name': 'ショップフィルター',
                'help': 'すべて：! で除外されていないアイテムを購入；カスタム：下の購入リストと名前を照合；'
                        '購入しない：何も買わない。\n'
                        'このタスクは棚の 1 番目のカードしか買わないので、実質は購入のオン・オフ。',
                '全部': 'すべて', '自定义': 'カスタム', '不买': '購入しない',
            },
            'Purchases': {
                'name': '購入リスト',
                'help': '棚の 1 番目が本当に欲しいアイテムかを照合するためのもの：名前が一致しなければ何も買わない。'
                        'ゲーム側で 1 番目が別のアイテムに変わった週に誤って買わないようにするため。\n'
                        '1 行 1 ルール、アイテム名の部分一致；行内の > は候補の区切り；! で始まる行は除外；'
                        '# で始まる行はコメント。\n'
                        '既定は「定向調度券」。売り切れるか残高が足りなくなるまで買う。販売数はゲーム次第。',
            },
        },
    },
}


def main():
    for lang, groups in TRANSLATIONS.items():
        file = filepath_i18n(lang)
        with open(file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        for group, entries in groups.items():
            data.setdefault(group, {})
            for key, words in entries.items():
                data[group].setdefault(key, {})
                data[group][key].update(words)
        with open(file, 'w', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps(data, indent=2, ensure_ascii=False))
        print(f'filled {lang}')


if __name__ == '__main__':
    os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
    main()
