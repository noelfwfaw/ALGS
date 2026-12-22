"""Hand-calibrated assets. Overrides take precedence during button extraction."""

from module.base.button import Button

E_2_1 = Button(area={'crosscore': (586, 466, 694, 498)}, color={'crosscore': (112, 108, 115)}, button={'crosscore': (578, 458, 702, 506)}, file={'crosscore': './assets/crosscore/crosscore/E_2_1.png'})

E_3_1 = Button(area={'crosscore': (64, 81, 126, 113)}, color={'crosscore': (80, 83, 87)}, button={'crosscore': (56, 73, 134, 121)}, file={'crosscore': './assets/crosscore/crosscore/E_3_1.png'})

E_3_2 = Button(area={'crosscore': (1194, 80, 1227, 113)}, color={'crosscore': (97, 96, 92)}, button={'crosscore': (1186, 72, 1235, 121)}, file={'crosscore': './assets/crosscore/crosscore/E_3_2.png'})

E_4_1 = Button(area={'crosscore': (53, 264, 170, 307)}, color={'crosscore': (76, 77, 78)}, button={'crosscore': (45, 256, 178, 315)}, file={'crosscore': './assets/crosscore/crosscore/E_4_1.png'})

E_4_2 = Button(area={'crosscore': (1132, 587, 1195, 618)}, color={'crosscore': (187, 141, 48)}, button={'crosscore': (1124, 579, 1203, 626)}, file={'crosscore': './assets/crosscore/crosscore/E_4_2.png'})

# 2026-12-21 签到页新增「周年签到」页签：选中态文字（与 E_4_1 同尺寸，未选中只有 0.52）
# 和卡片底部「领取」胶囊（整颗含红点，和已领取/LOCKED 最高 0.72）。
SIGN_ANNIV_TAB = Button(area={'crosscore': (53, 152, 170, 195)}, color={'crosscore': (75, 76, 78)}, button={'crosscore': (53, 152, 170, 195)}, file={'crosscore': './assets/crosscore/crosscore/SIGN_ANNIV_TAB.png'})

SIGN_ANNIV_CLAIM = Button(area={'crosscore': (447, 576, 574, 612)}, color={'crosscore': (211, 201, 185)}, button={'crosscore': (447, 576, 574, 612)}, file={'crosscore': './assets/crosscore/crosscore/SIGN_ANNIV_CLAIM.png'})

E_5_1 = Button(area={'crosscore': (531, 171, 745, 234)}, color={'crosscore': (110, 112, 118)}, button={'crosscore': (523, 163, 753, 242)}, file={'crosscore': './assets/crosscore/crosscore/E_5_1.png'})

E_5_2 = Button(area={'crosscore': (563, 519, 727, 555)}, color={'crosscore': (33, 36, 45)}, button={'crosscore': (555, 511, 735, 563)}, file={'crosscore': './assets/crosscore/crosscore/E_5_2.png'})

E_6_1 = Button(area={'crosscore': (808, 510, 939, 548)}, color={'crosscore': (146, 107, 27)}, button={'crosscore': (800, 502, 947, 556)}, file={'crosscore': './assets/crosscore/crosscore/E_6_1.png'})

E_6_2 = Button(area={'crosscore': (1064, 137, 1096, 168)}, color={'crosscore': (78, 71, 65)}, button={'crosscore': (1056, 129, 1104, 176)}, file={'crosscore': './assets/crosscore/crosscore/E_6_2.png'})

E_7_1 = Button(area={'crosscore': (51, 29, 104, 63)}, color={'crosscore': (61, 63, 74)}, button={'crosscore': (43, 21, 112, 71)}, file={'crosscore': './assets/crosscore/crosscore/E_7_1.png'})

E_7_2 = Button(area={'crosscore': (1127, 586, 1201, 619)}, color={'crosscore': (78, 81, 92)}, button={'crosscore': (1119, 578, 1209, 627)}, file={'crosscore': './assets/crosscore/crosscore/E_7_2.png'})

MAIN_GOTO_BASE = Button(area={'crosscore': (598, 660, 654, 696)}, color={'crosscore': (166, 166, 175)}, button={'crosscore': (598, 660, 654, 696)}, file={'crosscore': './assets/crosscore/crosscore/MAIN_GOTO_BASE.png'})

BASE_CLAIM = Button(area={'crosscore': (524, 443, 584, 493)}, color={'crosscore': (96, 73, 127)}, button={'crosscore': (524, 443, 584, 493)}, file={'crosscore': './assets/crosscore/crosscore/BASE_CLAIM.png'})

BASE_STAFF = Button(area={'crosscore': (86, 572, 204, 615)}, color={'crosscore': (109, 104, 90)}, button={'crosscore': (86, 572, 204, 615)}, file={'crosscore': './assets/crosscore/crosscore/BASE_STAFF.png'})

BASE_ORDER = Button(area={'crosscore': (1100, 298, 1155, 352)}, color={'crosscore': (92, 99, 107)}, button={'crosscore': (1100, 298, 1155, 352)}, file={'crosscore': './assets/crosscore/crosscore/BASE_ORDER.png'})

STAFF_PRESET = Button(area={'crosscore': (987, 172, 1039, 223)}, color={'crosscore': (111, 113, 116)}, button={'crosscore': (987, 172, 1039, 223)}, file={'crosscore': './assets/crosscore/crosscore/STAFF_PRESET.png'})

STAFF_BACK = Button(area={'crosscore': (45, 23, 108, 72)}, color={'crosscore': (68, 70, 80)}, button={'crosscore': (45, 23, 108, 72)}, file={'crosscore': './assets/crosscore/crosscore/STAFF_BACK.png'})

PRESET_USE_2 = Button(area={'crosscore': (917, 437, 993, 489)}, color={'crosscore': (191, 142, 47)}, button={'crosscore': (917, 437, 993, 489)}, file={'crosscore': './assets/crosscore/crosscore/PRESET_USE_2.png'})

PRESET_WORKING_1 = Button(area={'crosscore': (922, 265, 993, 296)}, color={'crosscore': (35, 122, 106)}, button={'crosscore': (922, 265, 993, 296)}, file={'crosscore': './assets/crosscore/crosscore/PRESET_WORKING_1.png'})

PRESET_USE_1 = Button(area={'crosscore': (912, 255, 994, 303)}, color={'crosscore': (189, 141, 47)}, button={'crosscore': (912, 255, 994, 303)}, file={'crosscore': './assets/crosscore/crosscore/PRESET_USE_1.png'})

PRESET_WORKING_2 = Button(area={'crosscore': (922, 447, 1003, 481)}, color={'crosscore': (37, 106, 97)}, button={'crosscore': (922, 447, 1003, 481)}, file={'crosscore': './assets/crosscore/crosscore/PRESET_WORKING_2.png'})

ORDER_FRIEND = Button(area={'crosscore': (80, 587, 174, 677)}, color={'crosscore': (63, 66, 78)}, button={'crosscore': (96, 602, 162, 668)}, file={'crosscore': './assets/crosscore/crosscore/ORDER_FRIEND.png'})

ORDER_VISIT = Button(area={'crosscore': (303, 488, 387, 540)}, color={'crosscore': (201, 151, 51)}, button={'crosscore': (303, 488, 387, 540)}, file={'crosscore': './assets/crosscore/crosscore/ORDER_VISIT.png'})

ORDER_NEXT = Button(area={'crosscore': (194, 612, 224, 656)}, color={'crosscore': (34, 39, 54)}, button={'crosscore': (199, 620, 216, 648)}, file={'crosscore': './assets/crosscore/crosscore/ORDER_NEXT.png'})

ORDER_LACK = Button(area={'crosscore': (346, 290, 426, 334)}, color={'crosscore': (100, 88, 97)}, button={'crosscore': (346, 290, 426, 334)}, file={'crosscore': './assets/crosscore/crosscore/ORDER_LACK.png'})

ORDER_CRAFT = Button(area={'crosscore': (45, 349, 136, 435)}, color={'crosscore': (104, 109, 126)}, button={'crosscore': (45, 349, 136, 435)}, file={'crosscore': './assets/crosscore/crosscore/ORDER_CRAFT.png'})

CRAFT_BLACKBOX = Button(area={'crosscore': (282, 543, 398, 630)}, color={'crosscore': (164, 167, 182)}, button={'crosscore': (282, 543, 398, 630)}, file={'crosscore': './assets/crosscore/crosscore/CRAFT_BLACKBOX.png'})

CRAFT_PIEZO = Button(area={'crosscore': (286, 172, 394, 263)}, color={'crosscore': (97, 78, 124)}, button={'crosscore': (286, 172, 394, 263)}, file={'crosscore': './assets/crosscore/crosscore/CRAFT_PIEZO.png'})

CRAFT_FUSED = Button(area={'crosscore': (775, 174, 888, 260)}, color={'crosscore': (134, 58, 36)}, button={'crosscore': (775, 174, 888, 260)}, file={'crosscore': './assets/crosscore/crosscore/CRAFT_FUSED.png'})

CRAFT_BACK = Button(area={'crosscore': (49, 25, 110, 70)}, color={'crosscore': (74, 76, 86)}, button={'crosscore': (49, 25, 110, 70)}, file={'crosscore': './assets/crosscore/crosscore/CRAFT_BACK.png'})

CRAFT_PLUS = Button(area={'crosscore': (1078, 339, 1130, 378)}, color={'crosscore': (216, 163, 54)}, button={'crosscore': (1078, 339, 1130, 378)}, file={'crosscore': './assets/crosscore/crosscore/CRAFT_PLUS.png'})

CRAFT_MIN = Button(area={'crosscore': (894, 341, 978, 379)}, color={'crosscore': (202, 202, 202)}, button={'crosscore': (894, 341, 978, 379)}, file={'crosscore': './assets/crosscore/crosscore/CRAFT_MIN.png'})

# 合成份数那一行的「>|」（直接跳到本配方当前能做的最大份数，游戏自己算材料上限，
# 材料不够时只会给到能做的数，不一定是 99）。用户 2026-11-10 给的截图
# screenshots/crosscore/合成数量最大.png，(1169,344)-(1221,373) 整屏只留局部。
# 保留实测配置，button_extract 从本文件导入这些条目。
CRAFT_MAX = Button(area={'crosscore': (1169, 344, 1221, 373)}, color={'crosscore': (225, 169, 57)}, button={'crosscore': (1169, 344, 1221, 373)}, file={'crosscore': './assets/crosscore/crosscore/CRAFT_MAX.png'})

CRAFT_CONFIRM = Button(area={'crosscore': (1023, 597, 1104, 650)}, color={'crosscore': (195, 146, 49)}, button={'crosscore': (1023, 597, 1104, 650)}, file={'crosscore': './assets/crosscore/crosscore/CRAFT_CONFIRM.png'})

ORDER_BUILD = Button(area={'crosscore': (1092, 444, 1161, 514)}, color={'crosscore': (122, 117, 113)}, button={'crosscore': (992, 648, 1160, 669)}, file={'crosscore': './assets/crosscore/crosscore/ORDER_BUILD.png'})

ORDER_CONFIRM_TITLE = Button(area={'crosscore': (536, 298, 735, 346)}, color={'crosscore': (100, 104, 112)}, button={'crosscore': (536, 298, 735, 346)}, file={'crosscore': './assets/crosscore/crosscore/ORDER_CONFIRM_TITLE.png'})

ORDER_CONFIRM = Button(area={'crosscore': (760, 421, 842, 474)}, color={'crosscore': (196, 147, 50)}, button={'crosscore': (760, 421, 842, 474)}, file={'crosscore': './assets/crosscore/crosscore/ORDER_CONFIRM.png'})

# 「告罄」条：当天已经交付过的那张构建订单仍留在原位，日限 1/1，交付条变灰。
ORDER_SOLD = Button(area={'crosscore': (569, 207, 696, 242)}, color={'crosscore': (133, 133, 135)}, button={'crosscore': (569, 207, 696, 242)}, file={'crosscore': './assets/crosscore/crosscore/ORDER_SOLD.png'})

# 大厅右上角的信封。area 是用户框的图标本体，点中心 (1072, 43)。
MAIN_MAIL = Button(area={'crosscore': (1052, 26, 1092, 61)}, color={'crosscore': (140, 140, 145)}, button={'crosscore': (1052, 26, 1092, 61)}, file={'crosscore': './assets/crosscore/crosscore/MAIN_MAIL.png'})

# 底栏「任务」页签的图标本体（文字在它下面），点中心 (712, 646)。
MAIN_TASK = Button(area={'crosscore': (698, 632, 726, 660)}, color={'crosscore': (220, 220, 225)}, button={'crosscore': (698, 632, 726, 660)}, file={'crosscore': './assets/crosscore/crosscore/MAIN_TASK.png'})

# 邮箱页左下角的「一键领取」。亮色是金黄底（1502 个金色像素），暗色是同一块
# 按钮压暗（0 个）；area 取按钮文字带，点击点 (304, 637) 落在按钮中间。
MAIL_CLAIM = Button(area={'crosscore': (250, 622, 358, 653)}, color={'crosscore': (255, 186, 50)}, button={'crosscore': (250, 622, 358, 653)}, file={'crosscore': './assets/crosscore/crosscore/MAIL_CLAIM.png'})

MAIL_CLAIM_DIM = Button(area={'crosscore': (231, 615, 380, 661)}, color={'crosscore': (66, 56, 41)}, button={'crosscore': (231, 615, 380, 661)}, file={'crosscore': './assets/crosscore/crosscore/MAIL_CLAIM_DIM.png'})

# 任务页右上角的「一键领取」，日常与周常**共用这一个位置**，只有亮/暗不同。
TASK_CLAIM = Button(area={'crosscore': (1091, 86, 1202, 121)}, color={'crosscore': (255, 186, 49)}, button={'crosscore': (1091, 86, 1202, 121)}, file={'crosscore': './assets/crosscore/crosscore/TASK_CLAIM.png'})

TASK_CLAIM_DIM = Button(area={'crosscore': (1074, 79, 1226, 132)}, color={'crosscore': (82, 65, 33)}, button={'crosscore': (1074, 79, 1226, 132)}, file={'crosscore': './assets/crosscore/crosscore/TASK_CLAIM_DIM.png'})

# 左侧「周常」页签（未选中态导出，选中时外面多一圈金色括号，匹配 0.874 仍可点击）。
TASK_TAB_WEEK = Button(area={'crosscore': (21, 304, 112, 352)}, color={'crosscore': (180, 180, 180)}, button={'crosscore': (21, 304, 112, 352)}, file={'crosscore': './assets/crosscore/crosscore/TASK_TAB_WEEK.png'})

# 「日常」页签没有导出素材：它只用来点，选中与否由 `DAILY_TAB_AREA` 的金色像素判断，
# 所以是纯坐标条目 —— ❗没有 file，**永远不能进 `appear()` 家族**。
TASK_TAB_DAILY = Button(area={'crosscore': (12, 222, 160, 280)}, color={'crosscore': (255, 186, 50)}, button={'crosscore': (12, 222, 160, 280)}, name='TASK_TAB_DAILY')

# 大厅左侧竖排的「勘探指南」图标本体。红色感叹号画在它右上方，不在 area 内。
PASS_ENTRY = Button(area={'crosscore': (34, 133, 58, 156)}, color={'crosscore': (255, 186, 50)}, button={'crosscore': (34, 133, 58, 156)}, file={'crosscore': './assets/crosscore/crosscore/PASS_ENTRY.png'})

# 通行证页右上角的「任务」按钮：弹窗打开时被盖住，所以同时是「本页」与「弹窗没开」的判据。
PASS_TASK = Button(area={'crosscore': (948, 297, 1062, 337)}, color={'crosscore': (255, 186, 50)}, button={'crosscore': (948, 297, 1062, 337)}, file={'crosscore': './assets/crosscore/crosscore/PASS_TASK.png'})

# 同一排的「全部领取」：领完所有等级奖励后整个按钮消失。
PASS_CLAIM_ALL = Button(area={'crosscore': (1108, 299, 1242, 334)}, color={'crosscore': (255, 186, 50)}, button={'crosscore': (1108, 299, 1242, 334)}, file={'crosscore': './assets/crosscore/crosscore/PASS_CLAIM_ALL.png'})

# 「勘探任务」弹窗里每行任务右侧的「领取奖励」。每领一个，下一个可领的顶上来，领完的
# 那一行从列表消失（不留暗色按钮），所以匹配/点击都用 offset 覆盖整列。
PASS_CLAIM = Button(area={'crosscore': (917, 196, 1042, 231)}, color={'crosscore': (255, 186, 50)}, button={'crosscore': (917, 196, 1042, 231)}, file={'crosscore': './assets/crosscore/crosscore/PASS_CLAIM.png'})

# 弹窗标题「勘探任务」，用来判断弹窗在不在：三个页签都画在时都命中。
# ❗`PASS_CLAIM.png` 是导出工具做的遮罩图（只有按钮那一块有像素，其余全黑），不能拿它的
# 其它区域当模板 —— 全黑模板的相似度恒为 1。所以标题单独裁了一张 `PASS_POPUP.png`。
PASS_POPUP = Button(area={'crosscore': (176, 84, 298, 116)}, color={'crosscore': (240, 240, 240)}, button={'crosscore': (176, 84, 298, 116)}, file={'crosscore': './assets/crosscore/crosscore/PASS_POPUP.png'}, name='PASS_POPUP')

# 弹窗左侧三个页签：选中时文字变金色（约 1030 px），未选中 0 px，所以「当前页签」看
# 金色像素（`utils.gold_pixels()`）。没有导出素材 → 纯坐标，**永远不能进 `appear()` 家族**。
PASS_TAB_DAILY = Button(area={'crosscore': (176, 145, 370, 192)}, color={'crosscore': (255, 186, 50)}, button={'crosscore': (176, 145, 370, 192)}, name='PASS_TAB_DAILY')

PASS_TAB_WEEK = Button(area={'crosscore': (176, 215, 370, 262)}, color={'crosscore': (180, 180, 180)}, button={'crosscore': (176, 215, 370, 262)}, name='PASS_TAB_WEEK')

PASS_TAB_PERIOD = Button(area={'crosscore': (176, 286, 370, 333)}, color={'crosscore': (180, 180, 180)}, button={'crosscore': (176, 286, 370, 333)}, name='PASS_TAB_PERIOD')

# 任务框外的空白处（框左边缘 x≈150，这一下落在模糊页面左下角）：点一下关掉弹窗。
PASS_CLOSE_TAP = Button(area={'crosscore': (56, 676, 64, 684)}, color={'crosscore': (33, 28, 16)}, button={'crosscore': (56, 676, 64, 684)}, name='PASS_CLOSE_TAP')

EXPLORE_SORTIE = Button(area={'crosscore': (1132, 604, 1236, 653)}, color={'crosscore': (139, 141, 142)}, button={'crosscore': (1132, 604, 1236, 653)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SORTIE.png'})

EXPLORE_DAILY = Button(area={'crosscore': (936, 339, 1043, 384)}, color={'crosscore': (70, 74, 82)}, button={'crosscore': (936, 339, 1043, 384)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_DAILY.png'})

EXPLORE_CAT_RESOURCE = Button(area={'crosscore': (535, 155, 637, 243)}, color={'crosscore': (109, 126, 138)}, button={'crosscore': (535, 155, 637, 243)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_CAT_RESOURCE.png'})

EXPLORE_CAT_CHIP = Button(area={'crosscore': (533, 332, 633, 408)}, color={'crosscore': (89, 88, 95)}, button={'crosscore': (533, 332, 633, 408)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_CAT_CHIP.png'})

EXPLORE_CAT_ASCEND = Button(area={'crosscore': (526, 473, 638, 575)}, color={'crosscore': (116, 113, 114)}, button={'crosscore': (526, 473, 638, 575)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_CAT_ASCEND.png'})

# 资源采集的 4 个子项在右栏的行位置（行高 96 / 间距 12）：y 140 / 244 / 356 / 463。
EXPLORE_SUB_SKILL = Button(area={'crosscore': (855, 140, 1046, 215)}, color={'crosscore': (84, 84, 91)}, button={'crosscore': (855, 140, 1046, 215)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_SKILL.png'})

EXPLORE_SUB_COIN = Button(area={'crosscore': (854, 244, 1027, 314)}, color={'crosscore': (106, 100, 99)}, button={'crosscore': (854, 244, 1027, 314)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_COIN.png'})

EXPLORE_SUB_TECH = Button(area={'crosscore': (850, 356, 1036, 430)}, color={'crosscore': (53, 59, 69)}, button={'crosscore': (850, 356, 1036, 430)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_TECH.png'})

EXPLORE_SUB_RELIC = Button(area={'crosscore': (854, 463, 1044, 532)}, color={'crosscore': (93, 96, 108)}, button={'crosscore': (854, 463, 1044, 532)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_RELIC.png'})

# 芯片嵌合（8 项）与跃升行动（3 项）前两字标题模板（在右栏按全卡区搜索定位，兼容「明日开放」沉底重排）。
EXPLORE_SUB_INSPIRE = Button(area={'crosscore': (853, 143, 912, 168)}, color={'crosscore': (114, 114, 122)}, button={'crosscore': (853, 143, 912, 168)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_INSPIRE.png'}, name='EXPLORE_SUB_INSPIRE')

EXPLORE_SUB_OPTIC = Button(area={'crosscore': (853, 251, 912, 276)}, color={'crosscore': (101, 101, 104)}, button={'crosscore': (853, 251, 912, 276)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_OPTIC.png'}, name='EXPLORE_SUB_OPTIC')

EXPLORE_SUB_INJECT = Button(area={'crosscore': (853, 359, 912, 384)}, color={'crosscore': (86, 89, 96)}, button={'crosscore': (853, 359, 912, 384)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_INJECT.png'}, name='EXPLORE_SUB_INJECT')

EXPLORE_SUB_LINK = Button(area={'crosscore': (853, 467, 912, 492)}, color={'crosscore': (104, 105, 111)}, button={'crosscore': (853, 467, 912, 492)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_LINK.png'}, name='EXPLORE_SUB_LINK')

EXPLORE_SUB_PHYSIQUE = Button(area={'crosscore': (332, 195, 391, 220)}, color={'crosscore': (121, 121, 129)}, button={'crosscore': (332, 195, 391, 220)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_PHYSIQUE.png'}, name='EXPLORE_SUB_PHYSIQUE')

EXPLORE_SUB_EROSION = Button(area={'crosscore': (332, 303, 391, 328)}, color={'crosscore': (112, 112, 120)}, button={'crosscore': (332, 303, 391, 328)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_EROSION.png'}, name='EXPLORE_SUB_EROSION')

EXPLORE_SUB_BLADE = Button(area={'crosscore': (332, 411, 391, 436)}, color={'crosscore': (97, 98, 107)}, button={'crosscore': (332, 411, 391, 436)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_BLADE.png'}, name='EXPLORE_SUB_BLADE')

EXPLORE_SUB_PARADOX = Button(area={'crosscore': (332, 519, 391, 544)}, color={'crosscore': (101, 102, 109)}, button={'crosscore': (332, 519, 391, 544)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_PARADOX.png'}, name='EXPLORE_SUB_PARADOX')

EXPLORE_SUB_NATURE = Button(area={'crosscore': (332, 143, 391, 168)}, color={'crosscore': (146, 139, 146)}, button={'crosscore': (332, 143, 391, 168)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_NATURE.png'}, name='EXPLORE_SUB_NATURE')

EXPLORE_SUB_SYNTH = Button(area={'crosscore': (332, 251, 391, 276)}, color={'crosscore': (93, 96, 104)}, button={'crosscore': (332, 251, 391, 276)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_SYNTH.png'}, name='EXPLORE_SUB_SYNTH')

EXPLORE_SUB_LIFE = Button(area={'crosscore': (332, 359, 391, 384)}, color={'crosscore': (104, 103, 108)}, button={'crosscore': (332, 359, 391, 384)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SUB_LIFE.png'}, name='EXPLORE_SUB_LIFE')

# 关卡详情页左下角的「扫荡」。❗未通关的层这个按钮是灰的+右上带锁图标（EXPLORE_SWEEP_LOCKED），点了没反应。
EXPLORE_SWEEP = Button(area={'crosscore': (869, 599, 932, 648)}, color={'crosscore': (200, 200, 203)}, button={'crosscore': (869, 599, 932, 648)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SWEEP.png'})

EXPLORE_SWEEP_LOCKED = Button(area={'crosscore': (865, 595, 938, 672)}, color={'crosscore': (64, 69, 80)}, button={'crosscore': (865, 595, 938, 672)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_SWEEP_LOCKED.png'}, name='EXPLORE_SWEEP_LOCKED')

# 扫荡面板里的金色「开始战斗」。详情页右侧也有一个「开始战斗」，但它在 y≈587–640，
# 和这里的 540–577 不重叠，不会互相误命中。
EXPLORE_START = Button(area={'crosscore': (969, 540, 1063, 577)}, color={'crosscore': (177, 131, 42)}, button={'crosscore': (969, 540, 1063, 577)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_START.png'})

# 「类型掉落加成剩余 N 次，是否开启？」提示框里的「使用」（金色）。左侧「不使用」不点。
EXPLORE_CONFIRM = Button(area={'crosscore': (752, 430, 852, 470)}, color={'crosscore': (219, 167, 59)}, button={'crosscore': (752, 430, 852, 470)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_CONFIRM.png'})

# 扫荡结算页右下金色的「奖励」标题：点它关掉结算框。❗不要点下面的道具图标（会开道具详情），
# 点中间黑色区域也不会退出。
EXPLORE_RESULT = Button(area={'crosscore': (586, 505, 652, 538)}, color={'crosscore': (180, 156, 113)}, button={'crosscore': (586, 505, 652, 538)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_RESULT.png'})

# 未解锁层的挂锁图标。只用于 `utils.find_all()` 扫层列表，**不进 `appear()` 单点判定**。
EXPLORE_LOCK = Button(area={'crosscore': (1068, 324, 1094, 352)}, color={'crosscore': (76, 78, 87)}, button={'crosscore': (1068, 324, 1094, 352)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_LOCK.png'}, name='EXPLORE_LOCK')

# 层列表右上角的「固定掉落」标题：选完子项才出现，扫荡页/详情页都没有（实测 1.000 → 0.381）。
EXPLORE_DROP = Button(area={'crosscore': (1025, 90, 1120, 118)}, color={'crosscore': (16, 20, 30)}, button={'crosscore': (1025, 90, 1120, 118)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_DROP.png'}, name='EXPLORE_DROP')

# 子项列表的行落点（右栏，行中心 y = 160 + 108 × (i-1)）。芯片 / 跃升没有导出文字素材，
# 只能按行点；资源采集有模板，走模板。纯坐标 → **永远不能进 `appear()` 家族**。
EXPLORE_SUB_ROW_1 = Button(area={'crosscore': (960, 140, 1040, 180)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 140, 1040, 180)}, name='EXPLORE_SUB_ROW_1')

EXPLORE_SUB_ROW_2 = Button(area={'crosscore': (960, 248, 1040, 288)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 248, 1040, 288)}, name='EXPLORE_SUB_ROW_2')

EXPLORE_SUB_ROW_3 = Button(area={'crosscore': (960, 356, 1040, 396)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 356, 1040, 396)}, name='EXPLORE_SUB_ROW_3')

EXPLORE_SUB_ROW_4 = Button(area={'crosscore': (960, 464, 1040, 504)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 464, 1040, 504)}, name='EXPLORE_SUB_ROW_4')

EXPLORE_SUB_ROW_5 = Button(area={'crosscore': (960, 572, 1040, 612)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 572, 1040, 612)}, name='EXPLORE_SUB_ROW_5')

# 层列表的行落点（右栏，行中心 y = 275 + 63 × (i-1)，实测挂锁 y 324/387/450/512）。
EXPLORE_LAYER_ROW_1 = Button(area={'crosscore': (960, 259, 1040, 291)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 259, 1040, 291)}, name='EXPLORE_LAYER_ROW_1')

EXPLORE_LAYER_ROW_2 = Button(area={'crosscore': (960, 322, 1040, 354)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 322, 1040, 354)}, name='EXPLORE_LAYER_ROW_2')

EXPLORE_LAYER_ROW_3 = Button(area={'crosscore': (960, 385, 1040, 417)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 385, 1040, 417)}, name='EXPLORE_LAYER_ROW_3')

EXPLORE_LAYER_ROW_4 = Button(area={'crosscore': (960, 448, 1040, 480)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 448, 1040, 480)}, name='EXPLORE_LAYER_ROW_4')

EXPLORE_LAYER_ROW_5 = Button(area={'crosscore': (960, 511, 1040, 543)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 511, 1040, 543)}, name='EXPLORE_LAYER_ROW_5')

EXPLORE_LAYER_ROW_6 = Button(area={'crosscore': (960, 574, 1040, 606)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (960, 574, 1040, 606)}, name='EXPLORE_LAYER_ROW_6')

# 点进关卡详情后，层列表左移到中栏（x 450..580，y 与右栏同）。纯坐标 → **永远不能进 `appear()` 家族**。
EXPLORE_MID_LAYER_ROW_1 = Button(area={'crosscore': (450, 259, 580, 291)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (450, 259, 580, 291)}, name='EXPLORE_MID_LAYER_ROW_1')

EXPLORE_MID_LAYER_ROW_2 = Button(area={'crosscore': (450, 322, 580, 354)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (450, 322, 580, 354)}, name='EXPLORE_MID_LAYER_ROW_2')

EXPLORE_MID_LAYER_ROW_3 = Button(area={'crosscore': (450, 385, 580, 417)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (450, 385, 580, 417)}, name='EXPLORE_MID_LAYER_ROW_3')

EXPLORE_MID_LAYER_ROW_4 = Button(area={'crosscore': (450, 448, 580, 480)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (450, 448, 580, 480)}, name='EXPLORE_MID_LAYER_ROW_4')

EXPLORE_MID_LAYER_ROW_5 = Button(area={'crosscore': (450, 511, 580, 543)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (450, 511, 580, 543)}, name='EXPLORE_MID_LAYER_ROW_5')

EXPLORE_MID_LAYER_ROW_6 = Button(area={'crosscore': (450, 574, 580, 606)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (450, 574, 580, 606)}, name='EXPLORE_MID_LAYER_ROW_6')

# 燃料不足时点「开始战斗」弹出的「燃料补给」对话框标题（实测 1.000 → 其余截图 ≤0.60）。
# 扫完当天体力后必然出现，属于正常终态，不是卡死。
EXPLORE_NO_FUEL = Button(area={'crosscore': (200, 152, 330, 185)}, color={'crosscore': (84, 87, 91)}, button={'crosscore': (200, 152, 330, 185)}, file={'crosscore': './assets/crosscore/crosscore/EXPLORE_NO_FUEL.png'}, name='EXPLORE_NO_FUEL')

# 对话框外的空白角落，点一下关掉「燃料补给」。纯坐标 → **永远不能进 `appear()` 家族**。
EXPLORE_DIALOG_OUTSIDE = Button(area={'crosscore': (1100, 620, 1220, 700)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (1100, 620, 1220, 700)}, name='EXPLORE_DIALOG_OUTSIDE')

# 入口链：出击页「模拟军演」→ 模拟军演页「镜像竞技」→ 选对手页。
EXERCISE_ENTRY = Button(area={'crosscore': (251, 335, 361, 391)}, color={'crosscore': (60, 64, 73)}, button={'crosscore': (251, 335, 361, 391)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_ENTRY.png'}, name='EXERCISE_ENTRY')

EXERCISE_MIRROR = Button(area={'crosscore': (153, 397, 374, 464)}, color={'crosscore': (112, 114, 118)}, button={'crosscore': (153, 397, 374, 464)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_MIRROR.png'}, name='EXERCISE_MIRROR')

# 选对手页的判据：第一行「排名」小牌子。三行对手都有，但结算页的「排名:」没有这块底板，
# 实测跨页最高 0.669。
EXERCISE_OPPONENT = Button(area={'crosscore': (826, 146, 883, 184)}, color={'crosscore': (111, 111, 117)}, button={'crosscore': (826, 146, 883, 184)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_OPPONENT.png'}, name='EXERCISE_OPPONENT')

# 选对手页左下「商店兑换」与右下「进攻部署」（后者只有坐标，由代码内 Button 承担）。
EXERCISE_SHOP = Button(area={'crosscore': (218, 636, 377, 677)}, color={'crosscore': (201, 154, 54)}, button={'crosscore': (218, 636, 377, 677)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_SHOP.png'}, name='EXERCISE_SHOP')

# VS 页「挑战」。
EXERCISE_CHALLENGE = Button(area={'crosscore': (762, 627, 910, 668)}, color={'crosscore': (211, 162, 59)}, button={'crosscore': (762, 627, 910, 668)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_CHALLENGE.png'}, name='EXERCISE_CHALLENGE')

# 结算页的两个标题：「战斗胜利」与「战斗失败」同版式、只有文字不同，各自只在对应
# 结果时匹配（实测互不误判：胜利素材在战败页 0.454）。
# 别再用标题下方的装饰线当结算页判据：`EXERCISE_RESULT.png` 是从胜利页裁的
# （y 122~140），战败页只有 **0.852**，卡在 0.85 阈值下面一点点，于是战败时整页
# 认不出来 —— 2026-11-16 实测：点完挑战等满看门狗 60 秒 → `Wait too long` →
# GameStuckError → 重启游戏，当天的军演全废。`EXERCISE_RESULT` 留着做兜底。
EXERCISE_WIN = Button(area={'crosscore': (30, 27, 390, 127)}, color={'crosscore': (98, 100, 105)}, button={'crosscore': (30, 27, 390, 127)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_WIN.png'}, name='EXERCISE_WIN')

EXERCISE_LOSE = Button(area={'crosscore': (30, 27, 390, 127)}, color={'crosscore': (105, 107, 111)}, button={'crosscore': (30, 27, 390, 127)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_LOSE.png'}, name='EXERCISE_LOSE')

EXERCISE_RESULT = Button(area={'crosscore': (35, 122, 385, 140)}, color={'crosscore': (42, 44, 51)}, button={'crosscore': (35, 122, 385, 140)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_RESULT.png'}, name='EXERCISE_RESULT')

# 商店：购买对话框里的「购买」与「最大」，两种对话框的购买按钮位置相同。
EXERCISE_BUY = Button(area={'crosscore': (789, 520, 935, 557)}, color={'crosscore': (222, 176, 66)}, button={'crosscore': (789, 520, 935, 557)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_BUY.png'}, name='EXERCISE_BUY')

EXERCISE_BUY_QTY = Button(area={'crosscore': (790, 521, 915, 557)}, color={'crosscore': (215, 171, 63)}, button={'crosscore': (790, 521, 915, 557)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_BUY_QTY.png'}, name='EXERCISE_BUY_QTY')

EXERCISE_MAX = Button(area={'crosscore': (978, 412, 1028, 443)}, color={'crosscore': (211, 163, 59)}, button={'crosscore': (978, 412, 1028, 443)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_MAX.png'}, name='EXERCISE_MAX')

# 商店页判据：左上「演习」标题（对话框里也会匹配，所以购买分支要先于它判断）。
EXERCISE_SHOP_PAGE = Button(area={'crosscore': (60, 110, 130, 150)}, color={'crosscore': (46, 49, 46)}, button={'crosscore': (60, 110, 130, 150)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_SHOP_PAGE.png'}, name='EXERCISE_SHOP_PAGE')

# 星币 / 技术点两张商品卡：买完的商品会变暗排到队尾，所以一直点左上第一格，
# 直到第一格里出现这两个图标（只在这两张卡上出现，纯图标匹配，不入 `appear()`）。
EXERCISE_COIN_ITEM = Button(area={'crosscore': (1155, 205, 1275, 290)}, color={'crosscore': (81, 91, 106)}, button={'crosscore': (1155, 205, 1275, 290)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_COIN_ITEM.png'}, name='EXERCISE_COIN_ITEM')

EXERCISE_TECH_ITEM = Button(area={'crosscore': (1155, 435, 1275, 515)}, color={'crosscore': (51, 66, 64)}, button={'crosscore': (1155, 435, 1275, 515)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_TECH_ITEM.png'}, name='EXERCISE_TECH_ITEM')

# 纯坐标点击：第一行对手、商店左上第一格、结算页空白。
# 这些 Button 只进 `device.click()`，**永远不能进 `appear()` 家族**。
EXERCISE_OPPONENT_1 = Button(area={'crosscore': (340, 115, 1010, 255)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (340, 115, 1010, 255)}, name='EXERCISE_OPPONENT_1')

EXERCISE_ITEM_1 = Button(area={'crosscore': (15, 135, 225, 390)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (15, 135, 225, 390)}, name='EXERCISE_ITEM_1')

EXERCISE_RESULT_CLICK = Button(area={'crosscore': (560, 650, 720, 710)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (560, 650, 720, 710)}, name='EXERCISE_RESULT_CLICK')

EXERCISE_BUY_CLOSE = Button(area={'crosscore': (1012, 134, 1038, 160)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (1012, 134, 1038, 160)}, name='EXERCISE_BUY_CLOSE')

# 模拟次数用尽时点对手行弹出的「模拟次数购买」对话框标题（绝对不能点黄色购买按钮）。
EXERCISE_NO_ATTEMPT = Button(area={'crosscore': (217, 179, 379, 207)}, color={'crosscore': (112, 113, 117)}, button={'crosscore': (217, 179, 379, 207)}, file={'crosscore': './assets/crosscore/crosscore/EXERCISE_NO_ATTEMPT.png'}, name='EXERCISE_NO_ATTEMPT')

# 选对手页顶部正中空白区，点一下关掉「模拟次数购买」弹窗且不会误触任何底层按钮。纯坐标 → 永远不能进 `appear()` 家族。
EXERCISE_DIALOG_OUTSIDE = Button(area={'crosscore': (550, 40, 750, 90)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (550, 40, 750, 90)}, name='EXERCISE_DIALOG_OUTSIDE')

# 大厅右上角的菜单图标（三条横线）。点它拉出右侧菜单。
COUPON_MENU = Button(area={'crosscore': (1203, 28, 1235, 58)}, color={'crosscore': (104, 105, 113)}, button={'crosscore': (1203, 28, 1235, 58)}, file={'crosscore': './assets/crosscore/crosscore/COUPON_MENU.png'}, name='COUPON_MENU')

# 菜单右侧竖排的「设置」齿轮。
COUPON_SETTINGS = Button(area={'crosscore': (1185, 336, 1231, 385)}, color={'crosscore': (86, 88, 94)}, button={'crosscore': (1185, 336, 1231, 385)}, file={'crosscore': './assets/crosscore/crosscore/COUPON_SETTINGS.png'}, name='COUPON_SETTINGS')

# 设置页左侧最下面的「补给兑换」。
COUPON_ENTRY = Button(area={'crosscore': (20, 523, 155, 567)}, color={'crosscore': (36, 38, 38)}, button={'crosscore': (20, 523, 155, 567)}, file={'crosscore': './assets/crosscore/crosscore/COUPON_ENTRY.png'}, name='COUPON_ENTRY')

# 兑换中心页标题。既是页面判据，也是点输入框 / 提交之前的守卫。
COUPON_TITLE = Button(area={'crosscore': (266, 150, 358, 181)}, color={'crosscore': (74, 76, 79)}, button={'crosscore': (266, 150, 358, 181)}, file={'crosscore': './assets/crosscore/crosscore/COUPON_TITLE.png'}, name='COUPON_TITLE')

# 兑换码输入框。纯坐标 → **永远不能进 `appear()` 家族**，只在 `COUPON_TITLE` 命中后点击。
COUPON_INPUT = Button(area={'crosscore': (628, 384, 727, 418)}, color={'crosscore': (20, 24, 30)}, button={'crosscore': (628, 384, 727, 418)}, name='COUPON_INPUT')

# 输入框下方的对勾。灰态和橙态的**结构一样**（模板匹配对两者都是 0.99），所以
# 不能用 `appear()` 判断有没有点亮：脚本先 `appear()` 定位，再用 `image_color_count`
# 数金色像素（灰态 0、橙态 3465）确认码已经输入、可以提交。
COUPON_SUBMIT = Button(area={'crosscore': (667, 471, 793, 501)}, color={'crosscore': (242, 184, 63)}, button={'crosscore': (667, 471, 793, 501)}, file={'crosscore': './assets/crosscore/crosscore/COUPON_SUBMIT.png'}, name='COUPON_SUBMIT')

# 游戏自绘输入条右端的「确定」。纯坐标，只在输入条亮度判据成立后点击。
COUPON_KEYBOARD_OK = Button(area={'crosscore': (1156, 650, 1226, 700)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (1156, 650, 1226, 700)}, name='COUPON_KEYBOARD_OK')

# 右侧菜单面板打开时，点面板外的场景区域即可收起（2026-11-09 实测）。面板盖住了
# 右上角的菜单图标，所以只能用场景里的空白点；纯坐标，只在 `COUPON_SETTINGS`
# 命中（=菜单面板在）之后点击。
COUPON_MENU_DISMISS = Button(area={'crosscore': (360, 280, 400, 320)}, color={'crosscore': (60, 60, 66)}, button={'crosscore': (360, 280, 400, 320)}, name='COUPON_MENU_DISMISS')

STORY_SKIP = Button(area={'crosscore': (1126, 27, 1226, 58)}, color={'crosscore': (68, 70, 77)}, button={'crosscore': (1126, 27, 1226, 58)}, file={'crosscore': './assets/crosscore/crosscore/STORY_SKIP.png'}, name='STORY_SKIP')

STORY_CONFIRM_TITLE = Button(area={'crosscore': (268, 174, 386, 206)}, color={'crosscore': (94, 95, 99)}, button={'crosscore': (268, 174, 386, 206)}, file={'crosscore': './assets/crosscore/crosscore/STORY_CONFIRM_TITLE.png'}, name='STORY_CONFIRM_TITLE')

STORY_CONFIRM = Button(area={'crosscore': (728, 426, 876, 470)}, color={'crosscore': (230, 175, 66)}, button={'crosscore': (728, 426, 876, 470)}, file={'crosscore': './assets/crosscore/crosscore/STORY_CONFIRM.png'}, name='STORY_CONFIRM')

MAIN_STORAGE = Button(area={'crosscore': (1126, 26, 1166, 61)}, color={'crosscore': (93, 93, 100)}, button={'crosscore': (1126, 26, 1166, 61)}, file={'crosscore': './assets/crosscore/crosscore/MAIN_STORAGE.png'}, name='MAIN_STORAGE')

CHIP_TAB = Button(area={'crosscore': (1148, 32, 1244, 68)}, color={'crosscore': (50, 50, 50)}, button={'crosscore': (1135, 30, 1245, 70)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_TAB.png'}, name='CHIP_TAB')

CHIP_DISMANTLE_BATCH = Button(area={'crosscore': (1122, 632, 1170, 658)}, color={'crosscore': (142, 107, 40)}, button={'crosscore': (1095, 623, 1241, 666)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_DISMANTLE_BATCH.png'}, name='CHIP_DISMANTLE_BATCH')

CHIP_QUICK_SELECT = Button(area={'crosscore': (1120, 542, 1220, 572)}, color={'crosscore': (141, 141, 143)}, button={'crosscore': (1097, 534, 1243, 578)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_QUICK_SELECT.png'}, name='CHIP_QUICK_SELECT')

CHIP_DISMANTLE_CONFIRM = Button(area={'crosscore': (1122, 632, 1170, 658)}, color={'crosscore': (157, 119, 45)}, button={'crosscore': (1095, 623, 1241, 666)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_DISMANTLE_CONFIRM.png'}, name='CHIP_DISMANTLE_CONFIRM')

CHIP_SELECTED_ZERO = Button(area={'crosscore': (1150, 487, 1190, 511)}, color={'crosscore': (116, 118, 125)}, button={'crosscore': (1150, 487, 1190, 511)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_SELECTED_ZERO.png'}, name='CHIP_SELECTED_ZERO')

CHIP_QUALITY_TITLE = Button(area={'crosscore': (844, 484, 888, 510)}, color={'crosscore': (109, 109, 109)}, button={'crosscore': (844, 484, 888, 510)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_QUALITY_TITLE.png'}, name='CHIP_QUALITY_TITLE')

CHIP_QUALITY_CONFIRM = Button(area={'crosscore': (800, 607, 929, 643)}, color={'crosscore': (220, 169, 61)}, button={'crosscore': (800, 607, 929, 643)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_QUALITY_CONFIRM.png'}, name='CHIP_QUALITY_CONFIRM')

CHIP_STAR_1 = Button(area={'crosscore': (682, 541, 718, 566)}, color={'crosscore': (110, 110, 114)}, button={'crosscore': (669, 521, 732, 585)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_STAR_1.png'}, name='CHIP_STAR_1')

CHIP_STAR_2 = Button(area={'crosscore': (764, 541, 801, 566)}, color={'crosscore': (110, 110, 113)}, button={'crosscore': (750, 521, 815, 585)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_STAR_2.png'}, name='CHIP_STAR_2')

CHIP_STAR_3 = Button(area={'crosscore': (847, 541, 884, 566)}, color={'crosscore': (111, 110, 114)}, button={'crosscore': (834, 521, 898, 585)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_STAR_3.png'}, name='CHIP_STAR_3')

CHIP_STAR_4 = Button(area={'crosscore': (929, 541, 966, 566)}, color={'crosscore': (112, 112, 115)}, button={'crosscore': (917, 521, 980, 585)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_STAR_4.png'}, name='CHIP_STAR_4')

CHIP_STAR_5 = Button(area={'crosscore': (1012, 541, 1049, 566)}, color={'crosscore': (111, 111, 115)}, button={'crosscore': (1000, 521, 1063, 585)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_STAR_5.png'}, name='CHIP_STAR_5')

CHIP_SELL_PROMPT = Button(area={'crosscore': (535, 305, 735, 333)}, color={'crosscore': (118, 122, 129)}, button={'crosscore': (535, 305, 735, 333)}, file={'crosscore': './assets/crosscore/crosscore/CHIP_SELL_PROMPT.png'}, name='CHIP_SELL_PROMPT')

WEEKLY_ACTIVITY_ENTRY = Button(area={'crosscore': (545, 132, 705, 168)}, color={'crosscore': (82, 86, 94)}, button={'crosscore': (545, 132, 705, 168)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_ACTIVITY_ENTRY.png'}, name='WEEKLY_ACTIVITY_ENTRY')

WEEKLY_ACTIVITY_HEADER = Button(area={'crosscore': (555, 80, 705, 118)}, color={'crosscore': (91, 94, 101)}, button={'crosscore': (555, 80, 705, 118)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_ACTIVITY_HEADER.png'}, name='WEEKLY_ACTIVITY_HEADER')

WEEKLY_SHATTER_CARD = Button(area={'crosscore': (520, 495, 642, 535)}, color={'crosscore': (114, 114, 118)}, button={'crosscore': (490, 200, 740, 560)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_SHATTER_CARD.png'}, name='WEEKLY_SHATTER_CARD')

WEEKLY_MAP_GOLIKE = Button(area={'crosscore': (165, 425, 365, 470)}, color={'crosscore': (145, 145, 148)}, button={'crosscore': (155, 180, 375, 550)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_MAP_GOLIKE.png'}, name='WEEKLY_MAP_GOLIKE')

WEEKLY_MAP_NOS = Button(area={'crosscore': (540, 425, 735, 470)}, color={'crosscore': (123, 125, 127)}, button={'crosscore': (525, 180, 750, 550)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_MAP_NOS.png'}, name='WEEKLY_MAP_NOS')

WEEKLY_MAP_NECRO = Button(area={'crosscore': (910, 425, 1110, 470)}, color={'crosscore': (55, 60, 67)}, button={'crosscore': (900, 180, 1120, 550)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_MAP_NECRO.png'}, name='WEEKLY_MAP_NECRO')

WEEKLY_STAGE_REWARD_BTN = Button(area={'crosscore': (1162, 184, 1236, 224)}, color={'crosscore': (164, 128, 52)}, button={'crosscore': (1162, 184, 1236, 224)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_STAGE_REWARD_BTN.png'}, name='WEEKLY_STAGE_REWARD_BTN')

WEEKLY_BATTLE_START = Button(area={'crosscore': (1070, 640, 1185, 676)}, color={'crosscore': (174, 131, 47)}, button={'crosscore': (911, 628, 1211, 688)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_BATTLE_START.png'}, name='WEEKLY_BATTLE_START')

WEEKLY_FORMATION_TITLE = Button(area={'crosscore': (75, 168, 265, 202)}, color={'crosscore': (43, 48, 58)}, button={'crosscore': (75, 168, 265, 202)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_FORMATION_TITLE.png'}, name='WEEKLY_FORMATION_TITLE')

WEEKLY_ACTION_START = Button(area={'crosscore': (1075, 642, 1190, 678)}, color={'crosscore': (188, 141, 51)}, button={'crosscore': (918, 629, 1219, 689)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_ACTION_START.png'}, name='WEEKLY_ACTION_START')

# 中栏可见的 4 张关卡卡槽（135 + 128*i .. +110）。纯坐标 → **永远不能进 `appear()` 家族**。
WEEKLY_STAGE_SLOT_1 = Button(area={'crosscore': (550, 165, 720, 215)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (550, 165, 720, 215)}, name='WEEKLY_STAGE_SLOT_1')

WEEKLY_STAGE_SLOT_2 = Button(area={'crosscore': (550, 293, 720, 343)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (550, 293, 720, 343)}, name='WEEKLY_STAGE_SLOT_2')

WEEKLY_STAGE_SLOT_3 = Button(area={'crosscore': (550, 421, 720, 471)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (550, 421, 720, 471)}, name='WEEKLY_STAGE_SLOT_3')

WEEKLY_STAGE_SLOT_4 = Button(area={'crosscore': (550, 549, 720, 599)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (550, 549, 720, 599)}, name='WEEKLY_STAGE_SLOT_4')

# 左下「本周报酬微晶 45/540」与「N天 HH:MM:SS后重置」OCR 区域（仅框选白色当前值+斜杠，避开左侧微晶图标反光与右侧小字上限）。
WEEKLY_CRYSTAL_OCR = Button(area={'crosscore': (103, 628, 156, 653)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (103, 628, 156, 653)}, name='WEEKLY_CRYSTAL_OCR')

WEEKLY_RESET_OCR = Button(area={'crosscore': (62, 664, 230, 690)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (62, 664, 230, 690)}, name='WEEKLY_RESET_OCR')

# Step 2 战棋地图与敌方/BOSS 判据。
WEEKLY_MAP_HUD = Button(area={'crosscore': (88, 602, 208, 640)}, color={'crosscore': (78, 79, 85)}, button={'crosscore': (88, 602, 208, 640)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_MAP_HUD.png'}, name='WEEKLY_MAP_HUD')

WEEKLY_MY_TURN = Button(area={'crosscore': (912, 644, 988, 670)}, color={'crosscore': (104, 97, 73)}, button={'crosscore': (912, 644, 988, 670)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_MY_TURN.png'}, name='WEEKLY_MY_TURN')

WEEKLY_BOSS_ICON = Button(area={'crosscore': (584, 20, 634, 46)}, color={'crosscore': (101, 61, 64)}, button={'crosscore': (584, 20, 634, 46)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_BOSS_ICON.png'}, name='WEEKLY_BOSS_ICON')

WEEKLY_ENEMY_LV = Button(area={'crosscore': (258, 86, 305, 111)}, color={'crosscore': (99, 100, 103)}, button={'crosscore': (258, 86, 305, 111)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_ENEMY_LV.png'}, name='WEEKLY_ENEMY_LV')

WEEKLY_OVERFLOW_TITLE = Button(area={'crosscore': (430, 295, 850, 345)}, color={'crosscore': (110, 115, 122)}, button={'crosscore': (430, 295, 850, 345)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_OVERFLOW_TITLE.png'}, name='WEEKLY_OVERFLOW_TITLE')

WEEKLY_OVERFLOW_CONFIRM = Button(area={'crosscore': (728, 426, 876, 470)}, color={'crosscore': (233, 178, 62)}, button={'crosscore': (728, 426, 876, 470)}, file={'crosscore': './assets/crosscore/crosscore/WEEKLY_OVERFLOW_CONFIRM.png'}, name='WEEKLY_OVERFLOW_CONFIRM')

# ===== 限时活动「年终狂想曲」（三载同途）2026-12-19 截图实测 =====

# 大厅右下角「三载同途」活动入口
EVENT_ENTRY = Button(area={'crosscore': (1112, 486, 1258, 532)}, color={'crosscore': (76, 68, 79)}, button={'crosscore': (1078, 458, 1264, 536)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_ENTRY.png'}, name='EVENT_ENTRY')

# 三载同途活动总览页左上角 LOGO
EVENT_HUB_TITLE = Button(area={'crosscore': (250, 58, 530, 138)}, color={'crosscore': (54, 51, 92)}, button={'crosscore': (250, 58, 530, 138)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_HUB_TITLE.png'}, name='EVENT_HUB_TITLE')

# 总览页「年终狂想曲」横幅右下「前往」
EVENT_HUB_GO = Button(area={'crosscore': (888, 490, 992, 538)}, color={'crosscore': (117, 83, 170)}, button={'crosscore': (880, 486, 996, 542)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_HUB_GO.png'}, name='EVENT_HUB_GO')

# 年终狂想曲活动主页「立即出击」
EVENT_DEPLOY = Button(area={'crosscore': (880, 575, 1050, 612)}, color={'crosscore': (137, 172, 207)}, button={'crosscore': (870, 560, 1150, 650)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_DEPLOY.png'}, name='EVENT_DEPLOY')

# 活动主页右上角「入场券」图标，点进兑换站点
EVENT_TICKET = Button(area={'crosscore': (1118, 18, 1160, 60)}, color={'crosscore': (67, 143, 181)}, button={'crosscore': (1118, 18, 1160, 60)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_TICKET.png'}, name='EVENT_TICKET')

# 兑换站点页标题
EVENT_EXCHANGE_TITLE = Button(area={'crosscore': (80, 105, 195, 150)}, color={'crosscore': (48, 51, 49)}, button={'crosscore': (80, 105, 195, 150)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_EXCHANGE_TITLE.png'}, name='EVENT_EXCHANGE_TITLE')

# 兑换站点「入场券」商品卡
EVENT_EXCHANGE_ITEM = Button(area={'crosscore': (55, 225, 180, 315)}, color={'crosscore': (112, 112, 116)}, button={'crosscore': (40, 170, 225, 380)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_EXCHANGE_ITEM.png'}, name='EVENT_EXCHANGE_ITEM')

# 购买弹窗「最大」按钮
EVENT_BUY_MAX = Button(area={'crosscore': (960, 410, 1040, 446)}, color={'crosscore': (172, 138, 62)}, button={'crosscore': (960, 410, 1040, 446)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_BUY_MAX.png'}, name='EVENT_BUY_MAX')

# 购买弹窗「购买」按钮（体力不够时变灰）
EVENT_BUY_CONFIRM = Button(area={'crosscore': (784, 516, 974, 558)}, color={'crosscore': (225, 178, 71)}, button={'crosscore': (784, 516, 974, 558)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_BUY_CONFIRM.png'}, name='EVENT_BUY_CONFIRM')

# 购买弹窗右上角 ✕
EVENT_BUY_CLOSE = Button(area={'crosscore': (1008, 127, 1045, 163)}, color={'crosscore': (181, 181, 181)}, button={'crosscore': (1008, 127, 1045, 163)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_BUY_CLOSE.png'}, name='EVENT_BUY_CLOSE')

# 关卡详情页左下「扫荡」
EVENT_SWEEP = Button(area={'crosscore': (795, 562, 892, 652)}, color={'crosscore': (165, 206, 203)}, button={'crosscore': (790, 560, 895, 655)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP.png'}, name='EVENT_SWEEP')

# 扫荡弹窗「无限制次数」
EVENT_SWEEP_UNLIMITED = Button(area={'crosscore': (898, 480, 1086, 525)}, color={'crosscore': (64, 70, 79)}, button={'crosscore': (860, 474, 1092, 530)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP_UNLIMITED.png'}, name='EVENT_SWEEP_UNLIMITED')

# 扫荡弹窗「开始战斗」
EVENT_SWEEP_START = Button(area={'crosscore': (808, 531, 1084, 590)}, color={'crosscore': (208, 159, 58)}, button={'crosscore': (808, 531, 1084, 590)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP_START.png'}, name='EVENT_SWEEP_START')

# 关卡选择页左侧「排行榜」横幅（页面判据）
EVENT_STAGE_RANK = Button(area={'crosscore': (28, 334, 202, 384)}, color={'crosscore': (158, 139, 60)}, button={'crosscore': (28, 334, 202, 384)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_RANK.png'}, name='EVENT_STAGE_RANK')

# 「普通模式」未选中态（选中时底色变青，匹配分 0.79）
EVENT_MODE_NORMAL = Button(area={'crosscore': (60, 112, 210, 162)}, color={'crosscore': (22, 32, 55)}, button={'crosscore': (30, 112, 205, 165)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_MODE_NORMAL.png'}, name='EVENT_MODE_NORMAL')

# 「困难模式」未选中态（选中时底色变粉，匹配分 0.79）
EVENT_MODE_HARD = Button(area={'crosscore': (60, 168, 210, 216)}, color={'crosscore': (23, 35, 59)}, button={'crosscore': (30, 166, 205, 219)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_MODE_HARD.png'}, name='EVENT_MODE_HARD')

# 「挑战模式」入口（截图里带锁）
EVENT_MODE_CHALLENGE = Button(area={'crosscore': (60, 220, 205, 265)}, color={'crosscore': (34, 46, 70)}, button={'crosscore': (30, 220, 205, 270)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_MODE_CHALLENGE.png'}, name='EVENT_MODE_CHALLENGE')

# 关卡号 03 字形（用二值亮度匹配，扛普通青/困难白）
EVENT_STAGE_03 = Button(area={'crosscore': (40, 592, 118, 658)}, color={'crosscore': (58, 94, 146)}, button={'crosscore': (26, 570, 274, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_03.png'}, name='EVENT_STAGE_03')

# 关卡号 04 字形
EVENT_STAGE_04 = Button(area={'crosscore': (388, 592, 466, 658)}, color={'crosscore': (59, 99, 151)}, button={'crosscore': (374, 570, 622, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_04.png'}, name='EVENT_STAGE_04')

# 关卡号 05 字形
EVENT_STAGE_05 = Button(area={'crosscore': (736, 592, 814, 658)}, color={'crosscore': (58, 95, 147)}, button={'crosscore': (722, 570, 970, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_05.png'}, name='EVENT_STAGE_05')

# 关卡号 06 字形
EVENT_STAGE_06 = Button(area={'crosscore': (1084, 592, 1162, 658)}, color={'crosscore': (58, 96, 149)}, button={'crosscore': (1070, 570, 1278, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_06.png'}, name='EVENT_STAGE_06')

# 关卡号 07 的「7」字形（截图左侧被裁，只取完整的 7）
EVENT_STAGE_07 = Button(area={'crosscore': (20, 598, 54, 652)}, color={'crosscore': (57, 94, 146)}, button={'crosscore': (-22, 570, 226, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_07.png'}, name='EVENT_STAGE_07')

# 关卡号 08 字形
EVENT_STAGE_08 = Button(area={'crosscore': (326, 592, 404, 658)}, color={'crosscore': (59, 100, 152)}, button={'crosscore': (312, 570, 560, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_08.png'}, name='EVENT_STAGE_08')

# 关卡号 09 字形
EVENT_STAGE_09 = Button(area={'crosscore': (674, 592, 752, 658)}, color={'crosscore': (58, 98, 149)}, button={'crosscore': (660, 570, 908, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_09.png'}, name='EVENT_STAGE_09')

# 关卡号 10 字形
EVENT_STAGE_10 = Button(area={'crosscore': (1022, 592, 1100, 658)}, color={'crosscore': (58, 92, 144)}, button={'crosscore': (1008, 570, 1256, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_10.png'}, name='EVENT_STAGE_10')

# ===== 限时活动「年终狂想曲」（三载同途）2026-12-19 截图实测 =====

# 大厅右下角「三载同途」活动入口
EVENT_ENTRY = Button(area={'crosscore': (1112, 486, 1258, 532)}, color={'crosscore': (76, 68, 79)}, button={'crosscore': (1078, 458, 1264, 536)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_ENTRY.png'}, name='EVENT_ENTRY')

# 三载同途活动总览页左上角 LOGO
EVENT_HUB_TITLE = Button(area={'crosscore': (250, 58, 530, 138)}, color={'crosscore': (54, 51, 92)}, button={'crosscore': (250, 58, 530, 138)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_HUB_TITLE.png'}, name='EVENT_HUB_TITLE')

# 总览页「年终狂想曲」横幅右下「前往」
EVENT_HUB_GO = Button(area={'crosscore': (888, 490, 992, 538)}, color={'crosscore': (117, 83, 170)}, button={'crosscore': (880, 486, 996, 542)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_HUB_GO.png'}, name='EVENT_HUB_GO')

# 年终狂想曲活动主页「立即出击」
EVENT_DEPLOY = Button(area={'crosscore': (880, 575, 1050, 612)}, color={'crosscore': (137, 172, 207)}, button={'crosscore': (870, 560, 1150, 650)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_DEPLOY.png'}, name='EVENT_DEPLOY')

# 活动主页右上角「入场券」图标，点进兑换站点
EVENT_TICKET = Button(area={'crosscore': (1118, 18, 1160, 60)}, color={'crosscore': (67, 143, 181)}, button={'crosscore': (1118, 18, 1160, 60)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_TICKET.png'}, name='EVENT_TICKET')

# 兑换站点页标题
EVENT_EXCHANGE_TITLE = Button(area={'crosscore': (80, 105, 195, 150)}, color={'crosscore': (48, 51, 49)}, button={'crosscore': (80, 105, 195, 150)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_EXCHANGE_TITLE.png'}, name='EVENT_EXCHANGE_TITLE')

# 兑换站点「入场券」商品卡
EVENT_EXCHANGE_ITEM = Button(area={'crosscore': (55, 225, 180, 315)}, color={'crosscore': (112, 112, 116)}, button={'crosscore': (40, 170, 225, 380)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_EXCHANGE_ITEM.png'}, name='EVENT_EXCHANGE_ITEM')

# 购买弹窗「最大」按钮
EVENT_BUY_MAX = Button(area={'crosscore': (960, 410, 1040, 446)}, color={'crosscore': (172, 138, 62)}, button={'crosscore': (960, 410, 1040, 446)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_BUY_MAX.png'}, name='EVENT_BUY_MAX')

# 购买弹窗「购买」按钮（体力不够时变灰）
EVENT_BUY_CONFIRM = Button(area={'crosscore': (784, 516, 974, 558)}, color={'crosscore': (225, 178, 71)}, button={'crosscore': (784, 516, 974, 558)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_BUY_CONFIRM.png'}, name='EVENT_BUY_CONFIRM')

# 购买弹窗右上角 ✕
EVENT_BUY_CLOSE = Button(area={'crosscore': (1008, 127, 1045, 163)}, color={'crosscore': (181, 181, 181)}, button={'crosscore': (1008, 127, 1045, 163)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_BUY_CLOSE.png'}, name='EVENT_BUY_CLOSE')

# 关卡详情页左下「扫荡」
EVENT_SWEEP = Button(area={'crosscore': (795, 562, 892, 652)}, color={'crosscore': (165, 206, 203)}, button={'crosscore': (790, 560, 895, 655)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP.png'}, name='EVENT_SWEEP')

# 扫荡弹窗「无限制次数」
EVENT_SWEEP_UNLIMITED = Button(area={'crosscore': (898, 480, 1086, 525)}, color={'crosscore': (64, 70, 79)}, button={'crosscore': (860, 474, 1092, 530)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP_UNLIMITED.png'}, name='EVENT_SWEEP_UNLIMITED')

# 扫荡弹窗「开始战斗」
EVENT_SWEEP_START = Button(area={'crosscore': (808, 531, 1084, 590)}, color={'crosscore': (208, 159, 58)}, button={'crosscore': (808, 531, 1084, 590)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP_START.png'}, name='EVENT_SWEEP_START')

# 关卡选择页左侧「排行榜」横幅（页面判据）
EVENT_STAGE_RANK = Button(area={'crosscore': (28, 334, 202, 384)}, color={'crosscore': (158, 139, 60)}, button={'crosscore': (28, 334, 202, 384)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_RANK.png'}, name='EVENT_STAGE_RANK')

# 「普通模式」未选中态（选中时底色变青，匹配分 0.79）
EVENT_MODE_NORMAL = Button(area={'crosscore': (60, 112, 210, 162)}, color={'crosscore': (22, 32, 55)}, button={'crosscore': (30, 112, 205, 165)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_MODE_NORMAL.png'}, name='EVENT_MODE_NORMAL')

# 「困难模式」未选中态（选中时底色变粉，匹配分 0.79）
EVENT_MODE_HARD = Button(area={'crosscore': (60, 168, 210, 216)}, color={'crosscore': (23, 35, 59)}, button={'crosscore': (30, 166, 205, 219)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_MODE_HARD.png'}, name='EVENT_MODE_HARD')

# 「挑战模式」入口（截图里带锁）
EVENT_MODE_CHALLENGE = Button(area={'crosscore': (60, 220, 205, 265)}, color={'crosscore': (34, 46, 70)}, button={'crosscore': (30, 220, 205, 270)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_MODE_CHALLENGE.png'}, name='EVENT_MODE_CHALLENGE')

# 关卡号 03 字形（用二值亮度匹配，扛普通青/困难白）
EVENT_STAGE_03 = Button(area={'crosscore': (40, 592, 118, 658)}, color={'crosscore': (58, 94, 146)}, button={'crosscore': (26, 570, 274, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_03.png'}, name='EVENT_STAGE_03')

# 关卡号 04 字形
EVENT_STAGE_04 = Button(area={'crosscore': (388, 592, 466, 658)}, color={'crosscore': (59, 99, 151)}, button={'crosscore': (374, 570, 622, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_04.png'}, name='EVENT_STAGE_04')

# 关卡号 05 字形
EVENT_STAGE_05 = Button(area={'crosscore': (736, 592, 814, 658)}, color={'crosscore': (58, 95, 147)}, button={'crosscore': (722, 570, 970, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_05.png'}, name='EVENT_STAGE_05')

# 关卡号 06 字形
EVENT_STAGE_06 = Button(area={'crosscore': (1084, 592, 1162, 658)}, color={'crosscore': (58, 96, 149)}, button={'crosscore': (1070, 570, 1278, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_06.png'}, name='EVENT_STAGE_06')

# 关卡号 07 的「7」字形（截图左侧被裁，只取完整的 7）
EVENT_STAGE_07 = Button(area={'crosscore': (20, 598, 54, 652)}, color={'crosscore': (57, 94, 146)}, button={'crosscore': (-22, 570, 226, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_07.png'}, name='EVENT_STAGE_07')

# 关卡号 08 字形
EVENT_STAGE_08 = Button(area={'crosscore': (326, 592, 404, 658)}, color={'crosscore': (59, 100, 152)}, button={'crosscore': (312, 570, 560, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_08.png'}, name='EVENT_STAGE_08')

# 关卡号 09 字形
EVENT_STAGE_09 = Button(area={'crosscore': (674, 592, 752, 658)}, color={'crosscore': (58, 98, 149)}, button={'crosscore': (660, 570, 908, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_09.png'}, name='EVENT_STAGE_09')

# 关卡号 10 字形
EVENT_STAGE_10 = Button(area={'crosscore': (1022, 592, 1100, 658)}, color={'crosscore': (58, 92, 144)}, button={'crosscore': (1008, 570, 1256, 690)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_STAGE_10.png'}, name='EVENT_STAGE_10')

# 「类型掉落加成」开关：关=浅蓝底白钮（左侧白圆钮）、开=金底黑钮（右侧黑圆钮）。
# 2026-12-19 10:59 真机：点了整条浅蓝底右侧（x1117）落在说明文字热区，弹出「掉落加成说明」；
# 2026-12-22 14:25 真机（困难第3关）：开关整行位于 (1101,662)，底边压在详情卡白色手绘边线上，
# 原 (1068,630,1146,660) 模板顶部还沾了「开始战斗」黄边，导致匹配分跌到 0.66。
# 裁窄到胶囊中段 (1068,633,1146,649) 避开顶底边缘背景，配合 match_template_color 同时校验形状与颜色；
# button 指向关态圆钮（(1074,634)-(1098,658)），匹配偏移会同步平移点击点（硬约束 136）。
EVENT_BONUS_TOGGLE = Button(area={'crosscore': (1068, 633, 1146, 649)}, color={'crosscore': (117, 193, 233)}, button={'crosscore': (1074, 634, 1098, 658)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_BONUS_TOGGLE.png'}, name='EVENT_BONUS_TOGGLE')

EVENT_BONUS_TOGGLE_ON = Button(area={'crosscore': (1068, 633, 1146, 649)}, color={'crosscore': (189, 157, 72)}, button={'crosscore': (1068, 633, 1146, 649)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_BONUS_TOGGLE_ON.png'}, name='EVENT_BONUS_TOGGLE_ON')

# 点「类型掉落加成」文字弹出的说明面板标题（模态，点框外关闭）。
EVENT_BONUS_HELP = Button(area={'crosscore': (715, 385, 880, 418)}, color={'crosscore': (96, 99, 102)}, button={'crosscore': (715, 385, 880, 418)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_BONUS_HELP.png'}, name='EVENT_BONUS_HELP')

# 关说明弹窗的框外空白点击点（左侧场景区，避开关卡卡与模式栏）。纯坐标 → 不能进 appear() 家族。
EVENT_BONUS_HELP_CLOSE = Button(area={'crosscore': (280, 220, 340, 280)}, color={'crosscore': (0, 0, 0)}, button={'crosscore': (280, 220, 340, 280)}, name='EVENT_BONUS_HELP_CLOSE')

# 体力不足时点「购买」弹的提示框「当前使用货币不足，是否前往获取」：点白色「取消」。
# 2026-12-19 11:17 真机截图 screenshots/crosscore/event_20261219_buy_no_currency.png，
# 取消后回到购买弹窗（event_20261219_buy_after_cancel.png），要逐层关：取消 → 购买弹窗 ✕ → 兑换站点返回。
EVENT_NO_CURRENCY_TITLE = Button(area={'crosscore': (488, 304, 795, 334)}, color={'crosscore': (113, 118, 125)}, button={'crosscore': (488, 304, 795, 334)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_NO_CURRENCY_TITLE.png'}, name='EVENT_NO_CURRENCY_TITLE')

EVENT_NO_CURRENCY_CANCEL = Button(area={'crosscore': (404, 427, 550, 471)}, color={'crosscore': (202, 202, 204)}, button={'crosscore': (404, 427, 550, 471)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_NO_CURRENCY_CANCEL.png'}, name='EVENT_NO_CURRENCY_CANCEL')

# 体力不足时点「购买」弹的提示框「当前使用货币不足，是否前往获取」：点白色「取消」。
# 2026-12-19 11:17 真机截图 screenshots/crosscore/event_20261219_buy_no_currency.png，
# 取消后回到购买弹窗（event_20261219_buy_after_cancel.png），要逐层关：取消 → 购买弹窗 ✕ → 兑换站点返回。
EVENT_NO_CURRENCY_TITLE = Button(area={'crosscore': (488, 304, 795, 334)}, color={'crosscore': (113, 118, 125)}, button={'crosscore': (488, 304, 795, 334)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_NO_CURRENCY_TITLE.png'}, name='EVENT_NO_CURRENCY_TITLE')

EVENT_NO_CURRENCY_CANCEL = Button(area={'crosscore': (404, 427, 550, 471)}, color={'crosscore': (202, 202, 204)}, button={'crosscore': (404, 427, 550, 471)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_NO_CURRENCY_CANCEL.png'}, name='EVENT_NO_CURRENCY_CANCEL')

# 扫荡弹窗次数调节：左侧白色「-」(215,543,287,577) 与金色「+」(509,543,581,577)；
# 数量框浮在滑块圆钮上方，圆钮随次数移动（1 次时 299..368，30 次时 427..496，轨道 y≈560），
# 拖到最左=1、拖到最右=30（单次扫荡上限 30）。2026-12-19 11:30 真机截图
# screenshots/crosscore/event_20261219_sweep_dialog_30.png。
EVENT_SWEEP_PLUS = Button(area={'crosscore': (509, 543, 581, 577)}, color={'crosscore': (231, 178, 65)}, button={'crosscore': (509, 543, 581, 577)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP_PLUS.png'}, name='EVENT_SWEEP_PLUS')

EVENT_SWEEP_MINUS = Button(area={'crosscore': (215, 543, 287, 577)}, color={'crosscore': (211, 211, 214)}, button={'crosscore': (215, 543, 287, 577)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP_MINUS.png'}, name='EVENT_SWEEP_MINUS')

# 扫荡弹窗次数调节：左侧白色「-」(215,543,287,577) 与金色「+」(509,543,581,577)；
# 数量框浮在滑块圆钮上方，圆钮随次数移动（1 次时 299..368，30 次时 427..496，轨道 y≈560），
# 拖到最左=1、拖到最右=30（单次扫荡上限 30）。2026-12-19 11:30 真机截图
# screenshots/crosscore/event_20261219_sweep_dialog_30.png。
EVENT_SWEEP_PLUS = Button(area={'crosscore': (509, 543, 581, 577)}, color={'crosscore': (231, 178, 65)}, button={'crosscore': (509, 543, 581, 577)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP_PLUS.png'}, name='EVENT_SWEEP_PLUS')

EVENT_SWEEP_MINUS = Button(area={'crosscore': (215, 543, 287, 577)}, color={'crosscore': (211, 211, 214)}, button={'crosscore': (215, 543, 287, 577)}, file={'crosscore': './assets/crosscore/crosscore/EVENT_SWEEP_MINUS.png'}, name='EVENT_SWEEP_MINUS')
