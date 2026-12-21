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
 'CrosscoreChip._info.name': ('交錯芯片分解設定', 'Chip dismantling settings', 'チップ分解設定'),
 'CrosscoreChip._info.help': ('自動進入倉庫芯片頁進行批量分解',
                              'Automatically batch dismantle chips in the warehouse.',
                              '倉庫でチップを一括分解します。'),
 'CrosscoreChip.Rarity.name': ('分解星級', 'Maximum dismantle rarity', '分解する最大レア度'),
 'CrosscoreChip.Rarity.help': ('分解幾星及以下的芯片（腳本會從 1星 依次勾選到所選星級）',
                               'Dismantle chips from 1 star through this rarity.',
                               '星1から指定レア度までのチップを分解します。'),
 'CrosscoreWeekly._info.name': ('交錯週本設定', 'Weekly Phantom settings', '週次ファントム設定'),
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
                                    'ステージのクリアを検証する際に、週次報酬の上限確認を省略します。'),
 'Task.CrosscoreEvent.name': ('交錯活動（年終狂想曲）', 'Cross Core: Winter Chaos Event',
                              'クロスコア イベント（年終狂想曲）'),
 'Task.CrosscoreEvent.help': ('從大廳右下角「三載同途」進活動總覽，點「年終狂想曲 · 前往」；先在右上角'
                              '「入場券」的兌換站點把全部體力換成入場券（15 體力一張，點「最大 → 購買」），'
                              '回活動主頁點「立即出擊」，按設定選模式與關卡（底部關卡條可左右拖動），'
                              '打開「類型掉落加成」後點「掃蕩」，次數滑塊拖到最大（單次最多 30 次）或點 + 調到'
                              '可掃次數，點「開始戰鬥」，加成提示點「使用」，掃蕩完成點右下角「獎勵」，'
                              '重複到入場券不夠一次為止（體力不足 15 時購買提示點取消後逐層關閉），最後回主畫面。',
                              'Enter the 三載同途 hub from the lobby bottom right and open 年終狂想曲. '
                              'On the event main screen, exchange all stamina for tickets (15 stamina each, '
                              '最大 → 購買) via the top-right ticket icon, then press 立即出擊. Pick the '
                              'configured mode and stage (drag the bottom strip), turn on 類型掉落加成, '
                              'press 掃蕩, drag the count slider to its 30 cap or tap + for the remainder, '
                              'then 開始戰鬥; accept the bonus prompt with 使用 and close the result with 獎勵. '
                              'Repeat until one sweep is unaffordable, then return to the lobby.',
                              'ロビー右下の「三載同途」からイベント総覧に入り、「年終狂想曲」を開きます。'
                              '右上の入場券アイコンから交換所で体力を全て入場券に交換（15 体力で 1 枚、'
                              '「最大 → 購買」）し、活動ホームの「立即出撃」を押します。設定したモードと'
                              'ステージを選び（下部のステージ列は左右にドラッグ）、「類型掉落加成」を'
                              'オンにして「掃蕩」を押し、回数スライダーを最大 30 回までドラッグするか'
                              '端数は + で合わせて「開始戦闘」、ボーナス確認は「使用」、結果は右下の'
                              '「獎勵」で閉じます。1 回分の入場券が足りなくなるまで繰り返してロビーに戻ります。'),
 'CrosscoreEvent._info.name': ('交錯活動（年終狂想曲）設定', 'Winter Chaos event settings',
                               '年終狂想曲イベント設定'),
 'CrosscoreEvent._info.help': ('選擇要掃蕩的模式與關卡；每次執行會先把體力全換成入場券，再掃蕩到券用完',
                               'Choose the mode and stage to sweep. Each run first converts all stamina into '
                               'tickets, then sweeps until the tickets run out.',
                               '掃蕩するモードとステージを選択します。実行ごとにまず体力を入場券へ交換し、'
                               '券が尽きるまで掃蕩します。'),
 'CrosscoreEvent.Mode.name': ('活動模式', 'Event mode', 'イベントモード'),
 'CrosscoreEvent.Mode.help': ('關卡選擇頁左側的三個模式：普通模式（入場券 1 張/次）、'
                              '困難模式（2 張/次）、挑戰模式（需已解鎖）',
                              'Mode on the left of the stage page: 普通模式 costs 1 ticket per sweep, '
                              '困難模式 costs 2, 挑戰模式 must be unlocked.',
                              'ステージ画面左側のモード：普通模式は 1 回 1 枚、困難模式は 1 回 2 枚、'
                              '挑戦模式は解放が必要です。'),
 'CrosscoreEvent.Stage.name': ('活動關卡', 'Event stage', 'イベントステージ'),
 'CrosscoreEvent.Stage.help': ('底部關卡條上的關卡編號（第1關～第10關）；普通與困難的關卡名不同，'
                               '腳本按卡片上的編號拖動查找並點擊',
                               'Stage number on the bottom strip (1 to 10). Names differ between modes; '
                               'the script finds the card by its number while dragging the strip.',
                               '下部ステージ列の番号（第1關～第10關）。モードごとに名前は異なるため、'
                               '番号でカードを探してドラッグしながらタップします。'),
 'CrosscoreBase.Exchange18Order.name': ('兌換18黑匣訂單', 'Exchange 18-blackbox orders',
                                         '18黒匣オーダーを交換'),
 'CrosscoreBase.Exchange18Order.help': ('預設關閉：跳過需要 18 個稀有黑匣的構建訂單（不交付也不合成）；'
                                        '開啟後才兌換這類訂單',
                                        'Off by default: skip construction orders that need 18 rare black '
                                        'boxes (neither deliver nor craft). Turn on to fulfil them.',
                                        '既定はオフ：18 個のレア黒匣が必要な建設オーダーをスキップします'
                                        '（納品も合成も行いません）。オンにすると交換します。')}


if __name__ == '__main__':
    write_config_text(CONFIG_TEXT)
