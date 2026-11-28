"""Fill Lostsword task names in the generated i18n files."""
import json
import os

from deploy.atomic import atomic_write

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS = {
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


def main():
    for language in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
        path = os.path.join(ROOT, 'module', 'config', 'i18n', language + '.json')
        with open(path, 'r', encoding='utf-8') as file:
            data = json.load(file)
        task_i18n = data.setdefault('Task', {})
        for task_name, locales in TASKS.items():
            task_i18n[task_name] = locales[language]
        atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2))
        print('Updated {}'.format(path))


if __name__ == '__main__':
    main()
