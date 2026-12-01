"""Fill Crosscore task and setting translations."""

from dev_tools.fill_i18n_config import write_config_text


# Each row is ordered zh-TW, en-US, ja-JP.
CONFIG_TEXT = {'Task.CrosscoreChip.name': ('交錯芯片分解', 'Crosscore Chip Dismantling', 'クロスコア チップ分解'),
 'Task.CrosscoreChip.help': ('從主畫面右上角進入「倉庫 → 芯片 → 批量分解 → 快捷選擇」，按所選星級從 1星 '
                             '依次點選到目標星級並確認分解，處理確認彈窗與獲得物品彈窗後退回主畫面；若無可分解芯片則直接退回主畫面。',
                             'Open Warehouse → Chips → Batch Dismantle → Quick Select, choose rarities from 1 star '
                             'through the configured limit, confirm, and dismiss the result. Return to the lobby if '
                             'there are no eligible chips.',
                             'メイン画面の「倉庫 → チップ → 一括分解 → クイック選択」から星1～指定レア度を選び、確認と報酬画面を処理します。対象がなければメイン画面に戻ります。'),
 'Task.CrosscoreWeekly.name': ('交錯週本（碎星虛影）', 'Crosscore Weekly Phantom', 'クロスコア 週次ファントム'),
 'Task.CrosscoreWeekly.help': ('從大廳「出擊 → 活動探索 → 碎星虛影」進入週本，自動走格子尋敵與擊敗 BOSS 循環刷取「本週報酬微晶」，打滿上限後按重置倒計時自動推遲到下週重置後（預設使用第 1 '
                               '小隊）。⚠️ 暫時對「諾斯虛影」和「尼克羅虛影」未完美適配，建議打「戈里刻虛影」。',
                               'Open Sortie → Event Exploration → Weekly Phantom. Farm the weekly crystal cap, then '
                               'schedule after reset. Uses squad 1 by default. The Gothik route is recommended while '
                               'the other two maps have limited support.',
                               '「出撃 → イベント探索 → '
                               '碎星虚影」から敵とボスを倒し、週次報酬の上限後はリセット後に再開します。既定は第1部隊です。ノースとニクロの対応は限定的なので、戈里刻を推奨します。'),
 'CrosscoreChip._info.name': ('交錯芯片分解設置', 'Chip dismantling settings', 'チップ分解設定'),
 'CrosscoreChip._info.help': ('自動進入倉庫芯片頁進行批量分解',
                              'Automatically batch dismantle chips in the warehouse.',
                              '倉庫でチップを一括分解します。'),
 'CrosscoreChip.Rarity.name': ('分解星級', 'Maximum dismantle rarity', '分解する最大レア度'),
 'CrosscoreChip.Rarity.help': ('分解幾星及以下的芯片（腳本會從 1星 依次勾選到所選星級）',
                               'Dismantle chips from 1 star through this rarity.',
                               '星1から指定レア度までのチップを分解します。'),
 'CrosscoreWeekly._info.name': ('交錯週本設置', 'Weekly Phantom settings', '週次ファントム設定'),
 'CrosscoreWeekly._info.help': ('選擇碎星虛影週本地圖與關卡（越往後單次微晶越多；腳本假定已解鎖且使用第 1 小隊）。⚠️ 暫時對「諾斯虛影」和「尼克羅虛影」未完美適配，建議打「戈里刻虛影」',
                                'Select an unlocked map and stage. Later stages give more crystals per clear. Uses '
                                'squad 1 by default. Gothik is recommended.',
                                '解放済みのマップとステージを選びます。後半は1周あたりの報酬が増えます。既定は第1部隊で、戈里刻を推奨します。'),
 'CrosscoreWeekly.Map.name': ('週本地圖', 'Weekly map', '週次マップ'),
 'CrosscoreWeekly.Map.help': ('選擇要進入的碎星虛影區域（需用戶賬號已解鎖）。暫時對「諾斯虛影」和「尼克羅虛影」未完美適配，建議打「戈里刻虛影」',
                              'Choose an unlocked Phantom region. Gothik is recommended while the other two maps have '
                              'limited support.',
                              '解放済みの虚影エリアを選択します。ノースとニクロの対応は限定的なので、戈里刻を推奨します。'),
 'CrosscoreWeekly.Stage.name': ('週本關卡', 'Weekly stage', '週次ステージ'),
 'CrosscoreWeekly.Stage.help': ('每張圖共 6 關，自上而下微晶獎勵遞增；第 5、6 關腳本會先拖到底部再選擇',
                                'Each map has six stages with increasing rewards. The script scrolls down to select '
                                'stages 5 and 6.',
                                '各マップは6ステージあり、下ほど報酬が増えます。第5・第6ステージは下までスクロールして選択します。'),
 'CrosscoreWeekly.IgnoreCap.name': ('忽略微晶上限（調試）', 'Ignore crystal cap (debug)', '結晶の上限を無視（デバッグ）'),
 'CrosscoreWeekly.IgnoreCap.help': ('開啟後不檢測本週報酬微晶是否已達上限，用于測試各關卡能否正常通關',
                                    'Skip the weekly cap check when testing stage clears.',
                                    'ステージのクリアを検証する際に、週次報酬の上限確認を省略します。')}


if __name__ == '__main__':
    write_config_text(CONFIG_TEXT)
