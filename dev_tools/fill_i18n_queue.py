"""Fill the Queue (serial/concurrency control) translations of module/config/i18n/*.json.

Edit the strings here and run this script to update all UI language files.

Usage:
    ./toolkit/python.exe -m dev_tools.fill_i18n_queue
"""

import json
import os

from deploy.atomic import atomic_write

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TEXT = {
    'zh-CN': {
        'MenuDevelop': {
            'Queue': '并发调度',
        },
        'Status': {
            'Queued': '排队中',
            'Paused': '已暂停',
        },
        'Queue': {
            'ModeLabel': '跨实例串行 / 并发限制',
            'ModeHelp': '关闭时各实例按原方式独立并行运行；开启后同一时刻只允许不超过上限数量的模拟器运行，队列空闲时自动关闭模拟器并交棒给下一个实例。',
            'Enabled': '已开启（串行接管）',
            'Disabled': '已关闭（自由并行）',
            'MaxEmulatorsLabel': '最大同时运行模拟器数',
            'ManualStopLabel': '手动点击停止（Stop）运行中实例时',
            'ManualStopKeep': '仅停止脚本（保留模拟器并暂停串行流转）',
            'ManualStopClose': '关闭模拟器并释放名额给下一个实例',
            'StartAll': '一键启动全部实例',
            'StartSelected': '一键启动串行实例',
            'RetryFailed': '异常停止的实例已跳过。处理报错后，请在「并发调度」中勾选该实例并点击「一键启动串行实例」。未开启并发限制时，点击「一键启动全部实例」。',
            'StopAll': '全部停止',
            'StopSelected': '停止串行实例',
            'Resume': '恢复调度',
            'HaltBanner': '串行调度已因 [{0}] 暂停：{1}',
            'OrderHint': '有任务同时到期时按下方顺序优先获取模拟器；长任务（肉鸽 / 雷索纳斯跑商）会在安全检查点礼貌让出给等待中的日常任务。',
            'SidebarHint': '开启串行后，从左侧边栏启动「已加入串行」的实例同样会进入串行排队；「独立运行」的实例（如测试实例）不占名额、不自动关模拟器，可随时并行启动。',
            'ColIndex': '顺序',
            'ColName': '实例',
            'ColSerial': '串行参与',
            'ColState': '状态',
            'ColTask': '当前任务',
            'ColAction': '操作',
            'MemberOn': '已加入串行',
            'MemberOff': '独立运行',
            'StateHolding': '占用模拟器',
            'StateWaiting': '排队等待中',
            'StateHaltedWaiting': '暂停等待中',
            'StateRunning': '运行中',
            'StateError': '异常',
            'StateIdle': '闲置',
            'MoveUp': '上移',
            'MoveDown': '下移',
            'BtnStart': '启动',
            'BtnStop': '停止',
            'Saved': '并发调度设置已保存',
            'Resumed': '已恢复串行调度',
            'StartedAll': '已启动 {0} 个实例',
            'StoppedAll': '已停止 {0} 个运行中实例',
        },
    },
    'zh-TW': {
        'MenuDevelop': {
            'Queue': '並發調度',
        },
        'Status': {
            'Queued': '排隊中',
            'Paused': '已暫停',
        },
        'Queue': {
            'ModeLabel': '跨實例串行 / 並發限制',
            'ModeHelp': '關閉時各實例按原方式獨立並行運行；開啟後同一時刻只允許不超過上限數量的模擬器運行，隊列空閒時自動關閉模擬器並交棒給下一個實例。',
            'Enabled': '已開啟（串行接管）',
            'Disabled': '已關閉（自由並行）',
            'MaxEmulatorsLabel': '最大同時運行模擬器數',
            'ManualStopLabel': '手動點擊停止（Stop）運行中實例時',
            'ManualStopKeep': '僅停止腳本（保留模擬器並暫停串行流轉）',
            'ManualStopClose': '關閉模擬器並釋放名額給下一個實例',
            'StartAll': '一鍵啟動全部實例',
            'StartSelected': '一鍵啟動串行實例',
            'RetryFailed': '已略過異常停止的實例。排除錯誤後，請在「並發調度」勾選該實例並點擊「一鍵啟動串行實例」。未開啟並發限制時，點擊「一鍵啟動全部實例」。',
            'StopAll': '全部停止',
            'StopSelected': '停止串行實例',
            'Resume': '恢復調度',
            'HaltBanner': '串行調度已因 [{0}] 暫停：{1}',
            'OrderHint': '有任務同時到期時按下方順序優先獲取模擬器；長任務（肉鴿 / 雷索納斯跑商）會在安全檢查點禮貌讓出給等待中的日常任務。',
            'SidebarHint': '開啟串行後，從左側邊欄啟動「已加入串行」的實例同樣會進入串行排隊；「獨立運行」的實例（如測試實例）不佔名額、不自動關模擬器，可隨時並行啟動。',
            'ColIndex': '順序',
            'ColName': '實例',
            'ColSerial': '串行參與',
            'ColState': '狀態',
            'ColTask': '當前任務',
            'ColAction': '操作',
            'MemberOn': '已加入串行',
            'MemberOff': '獨立運行',
            'StateHolding': '佔用模擬器',
            'StateWaiting': '排隊等待中',
            'StateHaltedWaiting': '暫停等待中',
            'StateRunning': '運行中',
            'StateError': '異常',
            'StateIdle': '閒置',
            'MoveUp': '上移',
            'MoveDown': '下移',
            'BtnStart': '啟動',
            'BtnStop': '停止',
            'Saved': '並發調度設定已保存',
            'Resumed': '已恢復串行調度',
            'StartedAll': '已啟動 {0} 個實例',
            'StoppedAll': '已停止 {0} 個運行中實例',
        },
    },
    'en-US': {
        'MenuDevelop': {
            'Queue': 'Queue',
        },
        'Status': {
            'Queued': 'Queued',
            'Paused': 'Paused',
        },
        'Queue': {
            'ModeLabel': 'Cross-Instance Serial / Concurrency Limit',
            'ModeHelp': 'When disabled, instances run independently in parallel. When enabled, at most the configured number of emulators run at once; idle instances automatically shut down their emulator and hand off the slot.',
            'Enabled': 'Enabled (Serial Managed)',
            'Disabled': 'Disabled (Parallel)',
            'MaxEmulatorsLabel': 'Max Running Emulators',
            'ManualStopLabel': 'When manually stopping a running instance',
            'ManualStopKeep': 'Stop script only (keep emulator open & pause queue)',
            'ManualStopClose': 'Close emulator & release slot to next instance',
            'StartAll': 'Start All Instances',
            'StartSelected': 'Start Queued Instances',
            'RetryFailed': 'Failed instances are skipped. After fixing the error, include the instance in the queue and click “Start Queued Instances”. If the limit is off, click “Start All Instances”.',
            'StopAll': 'Stop All',
            'StopSelected': 'Stop Queued Instances',
            'Resume': 'Resume Queue',
            'HaltBanner': 'Serial queue paused by [{0}]: {1}',
            'OrderHint': 'When multiple instances have due tasks, higher entries acquire the emulator first. Long tasks (Chaoszero Rogue / Resonance Trade) yield politely at safe checkpoints.',
            'SidebarHint': 'When serial mode is enabled, starting an "In Queue" instance from the left sidebar also enters the serial queue; "Independent" instances (e.g. test configs) bypass the limit and keep their own emulator behavior.',
            'ColIndex': '#',
            'ColName': 'Instance',
            'ColSerial': 'Serial Mode',
            'ColState': 'Status',
            'ColTask': 'Current Task',
            'ColAction': 'Actions',
            'MemberOn': 'In Queue',
            'MemberOff': 'Independent',
            'StateHolding': 'Using Emulator',
            'StateWaiting': 'Queued',
            'StateHaltedWaiting': 'Paused (Waiting)',
            'StateRunning': 'Running',
            'StateError': 'Error',
            'StateIdle': 'Idle',
            'MoveUp': 'Up',
            'MoveDown': 'Down',
            'BtnStart': 'Start',
            'BtnStop': 'Stop',
            'Saved': 'Queue settings saved',
            'Resumed': 'Serial queue resumed',
            'StartedAll': 'Started {0} instance(s)',
            'StoppedAll': 'Stopped {0} running instance(s)',
        },
    },
    'ja-JP': {
        'MenuDevelop': {
            'Queue': 'キュー制御',
        },
        'Status': {
            'Queued': '待機中',
            'Paused': '一時停止',
        },
        'Queue': {
            'ModeLabel': 'インスタンス間直列 / 同時起動制限',
            'ModeHelp': 'オフの場合は従来通り各インスタンスが独立して並列実行されます。オンの場合、同時起動エミュレータ数が上限以内に制限され、待機時に自動でエミュレータを終了して次へ引き継ぎます。',
            'Enabled': '有効（直列制御）',
            'Disabled': '無効（並列実行）',
            'MaxEmulatorsLabel': '同時起動エミュレータ上限',
            'ManualStopLabel': '実行中インスタンスを手動停止した時',
            'ManualStopKeep': 'スクリプトのみ停止（エミュレータを残しキューを一時停止）',
            'ManualStopClose': 'エミュレータを終了して次のインスタンスへ引き継ぐ',
            'StartAll': '全インスタンス起動',
            'StartSelected': '直列対象を一括起動',
            'RetryFailed': 'エラーで停止したインスタンスはスキップされます。エラーを解消してから直列対象に含めて「直列対象を一括起動」を押してください。同時起動数の制限がオフの場合は「全インスタンス起動」を押してください。',
            'StopAll': 'すべて停止',
            'StopSelected': '直列対象を停止',
            'Resume': 'キュー再開',
            'HaltBanner': '[{0}] により直列キューが一時停止しました: {1}',
            'OrderHint': '同時に実行可能なタスクがある場合、上の順でエミュレータを取得します。長時間タスク（カオスゼロローグ / レゾナンス交易）は安全な区切りで譲ります。',
            'SidebarHint': '直列制御が有効な場合、左サイドバーから「直列参加」のインスタンスを起動しても自動で順番待ちに入ります。「独立実行」のインスタンス（テスト用など）は制限対象外でいつでも並列起動できます。',
            'ColIndex': '順番',
            'ColName': 'インスタンス',
            'ColSerial': '直列対象',
            'ColState': '状態',
            'ColTask': '現在のタスク',
            'ColAction': '操作',
            'MemberOn': '直列参加',
            'MemberOff': '独立実行',
            'StateHolding': 'エミュレータ使用中',
            'StateWaiting': '順番待ち',
            'StateHaltedWaiting': '一時停止中',
            'StateRunning': '実行中',
            'StateError': 'エラー',
            'StateIdle': '待機中',
            'MoveUp': '上へ',
            'MoveDown': '下へ',
            'BtnStart': '起動',
            'BtnStop': '停止',
            'Saved': 'キュー設定を保存しました',
            'Resumed': '直列キューを再開しました',
            'StartedAll': '{0} 個のインスタンスを起動しました',
            'StoppedAll': '{0} 個のインスタンスを停止しました',
        },
    },
}


def main():
    for lang, groups in TEXT.items():
        path = os.path.join(ROOT, 'module', 'config', 'i18n', lang + '.json')
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        gui = data.setdefault('Gui', {})
        for group, entries in groups.items():
            gui.setdefault(group, {}).update(entries)
        atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2))
        print(f'{lang}: Gui.MenuDevelop.Queue, Gui.Status, Gui.Queue')


if __name__ == '__main__':
    main()
