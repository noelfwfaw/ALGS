"""Hand-calibrated assets. Overrides take precedence during button extraction."""

from module.base.button import Button

ARREST_ANIM_SKIP = Button(area={'resonance': (558, 636, 706, 670)}, color={'resonance': (64, 60, 61)}, button={'resonance': (558, 636, 706, 670)}, file={'resonance': './assets/resonance/resonance/ARREST_ANIM_SKIP.png'})

ARREST_CANCEL = Button(area={'resonance': (266, 514, 380, 558)}, color={'resonance': (116, 116, 115)}, button={'resonance': (266, 514, 380, 558)}, file={'resonance': './assets/resonance/resonance/ARREST_CANCEL.png'})

ARREST_CONFIRM = Button(area={'resonance': (898, 514, 1018, 558)}, color={'resonance': (97, 142, 232)}, button={'resonance': (898, 514, 1018, 558)}, file={'resonance': './assets/resonance/resonance/ARREST_CONFIRM.png'})

ARREST_MAX = Button(area={'resonance': (864, 350, 922, 408)}, color={'resonance': (33, 34, 36)}, button={'resonance': (864, 350, 922, 408)}, file={'resonance': './assets/resonance/resonance/ARREST_MAX.png'})

ARREST_MODAL = Button(area={'resonance': (480, 438, 805, 468)}, color={'resonance': (67, 69, 73)}, button={'resonance': (480, 438, 805, 468)}, file={'resonance': './assets/resonance/resonance/ARREST_MODAL.png'})

ARREST_RESULT = Button(area={'resonance': (112, 658, 248, 684)}, color={'resonance': (59, 57, 56)}, button={'resonance': (572, 668, 708, 698)}, file={'resonance': './assets/resonance/resonance/ARREST_RESULT.png'})

BENTO_CONFIRM_MODAL = Button(area={'resonance': (435, 344, 628, 378)}, color={'resonance': (78, 81, 85)}, button={'resonance': (266, 480, 380, 532)}, file={'resonance': './assets/resonance/resonance/BENTO_CONFIRM_MODAL.png'})

CLARITY_CONFIRM_MODAL = Button(area={'resonance': (452, 398, 836, 432)}, color={'resonance': (54, 56, 61)}, button={'resonance': (452, 398, 836, 432)}, file={'resonance': './assets/resonance/resonance/CLARITY_CONFIRM_MODAL.png'})

CLARITY_PROMPT = Button(area={'resonance': (475, 344, 892, 378)}, color={'resonance': (91, 94, 97)}, button={'resonance': (475, 344, 892, 378)}, file={'resonance': './assets/resonance/resonance/CLARITY_PROMPT.png'})

CLARITY_PROMPT_CANCEL = Button(area={'resonance': (266, 480, 380, 532)}, color={'resonance': (110, 110, 109)}, button={'resonance': (266, 480, 380, 532)}, file={'resonance': './assets/resonance/resonance/CLARITY_PROMPT_CANCEL.png'})

CLARITY_PROMPT_CONFIRM = Button(area={'resonance': (900, 480, 1016, 532)}, color={'resonance': (92, 138, 231)}, button={'resonance': (900, 480, 1016, 532)}, file={'resonance': './assets/resonance/resonance/CLARITY_PROMPT_CONFIRM.png'})

CLARITY_RECOVERY_CHECK = Button(area={'resonance': (170, 332, 540, 396)}, color={'resonance': (122, 142, 145)}, button={'resonance': (170, 332, 540, 396)}, file={'resonance': './assets/resonance/resonance/CLARITY_RECOVERY_CHECK.png'})

DISPATCH_REPORT = Button(area={'resonance': (555, 40, 730, 80)}, color={'resonance': (117, 132, 164)}, button={'resonance': (420, 626, 586, 658)}, file={'resonance': './assets/resonance/resonance/DISPATCH_REPORT.png'})

ISLAND_EXCHANGE_ENTRY = Button(area={'resonance': (1040, 27, 1098, 70)}, color={'resonance': (184, 186, 210)}, button={'resonance': (1025, 20, 1210, 82)}, file={'resonance': './assets/resonance/resonance/ISLAND_EXCHANGE_ENTRY.png'})

ISLAND_EXCHANGE_CHECK = Button(area={'resonance': (905, 72, 1015, 110)}, color={'resonance': (122, 182, 221)}, button=(), file={'resonance': './assets/resonance/resonance/ISLAND_EXCHANGE_CHECK.png'})

ISLAND_EXCHANGE_BALL_ROW = Button(area={'resonance': (645, 242, 790, 266)}, color={'resonance': (85, 85, 85)}, button=(), file={'resonance': './assets/resonance/resonance/ISLAND_EXCHANGE_BALL_ROW.png'})

# Keep the indicator non-clickable. Only the locator retains the matched row offset.
ISLAND_EXCHANGE_BALL_LOCATOR = Button(
    area=ISLAND_EXCHANGE_BALL_ROW.raw_area, color=ISLAND_EXCHANGE_BALL_ROW.raw_color,
    button=ISLAND_EXCHANGE_BALL_ROW.raw_area, file=ISLAND_EXCHANGE_BALL_ROW.raw_file,
    name='ISLAND_EXCHANGE_BALL_LOCATOR')

ISLAND_EXCHANGE_BUTTON = Button(area={'resonance': (1120, 160, 1240, 235)}, color={'resonance': (189, 223, 244)}, button={'resonance': (1110, 150, 1240, 235)}, file={'resonance': './assets/resonance/resonance/ISLAND_EXCHANGE_BUTTON.png'})

ISLAND_EXCHANGE_MODAL = Button(area={'resonance': (430, 430, 850, 465)}, color={'resonance': (67, 62, 57)}, button=(), file={'resonance': './assets/resonance/resonance/ISLAND_EXCHANGE_MODAL.png'})

ISLAND_EXCHANGE_CANCEL = Button(area={'resonance': (275, 510, 380, 565)}, color={'resonance': (110, 110, 108)}, button={'resonance': (15, 495, 630, 575)}, file={'resonance': './assets/resonance/resonance/ISLAND_EXCHANGE_CANCEL.png'})

ISLAND_EXCHANGE_CONFIRM = Button(area={'resonance': (895, 510, 1030, 565)}, color={'resonance': (87, 135, 229)}, button={'resonance': (650, 495, 1265, 575)}, file={'resonance': './assets/resonance/resonance/ISLAND_EXCHANGE_CONFIRM.png'})

ISLAND_FRIEND_CHECK = Button(area={'resonance': (815, 56, 1028, 90)}, color={'resonance': (88, 175, 247)}, button={'resonance': (815, 56, 1028, 90)}, file={'resonance': './assets/resonance/resonance/ISLAND_FRIEND_CHECK.png'})

ISLAND_FRIEND_CLEAN_RESULT = Button(area={'resonance': (720, 240, 925, 310)}, color={'resonance': (217, 213, 232)}, button={'resonance': (572, 668, 708, 698)}, file={'resonance': './assets/resonance/resonance/ISLAND_FRIEND_CLEAN_RESULT.png'})

LOCAL_SHOP_BATCH_OFF = Button(area={'resonance': (1231, 91, 1258, 117)}, color={'resonance': (67, 64, 61)}, button={'resonance': (1231, 91, 1258, 117)}, file={'resonance': './assets/resonance/resonance/LOCAL_SHOP_BATCH_OFF.png'})

OP_START_WIDE = Button(area={'resonance': (846, 476, 1018, 530)}, color={'resonance': (208, 148, 0)}, button={'resonance': (846, 476, 1018, 530)}, file={'resonance': './assets/resonance/resonance/OP_START_WIDE.png'})

OP_WIN_ARREST = Button(area={'resonance': (1080, 348, 1205, 390)}, color={'resonance': (89, 142, 243)}, button={'resonance': (1080, 348, 1205, 390)}, file={'resonance': './assets/resonance/resonance/OP_WIN_ARREST.png'})

TAP_BLANK_EXIT = Button(area={'resonance': (574, 624, 708, 646)}, color={'resonance': (157, 194, 230)}, button={'resonance': (574, 624, 708, 646)}, file={'resonance': './assets/resonance/resonance/TAP_BLANK_EXIT.png'})

TAP_BLANK_EXIT_DARK = Button(area={'resonance': (568, 668, 708, 696)}, color={'resonance': (84, 82, 80)}, button={'resonance': (568, 668, 708, 696)}, file={'resonance': './assets/resonance/resonance/TAP_BLANK_EXIT_DARK.png'})

VB_ATTEMPT_ADDED = Button(area={'resonance': (530, 335, 760, 368)}, color={'resonance': (72, 73, 73)}, button=(), file={'resonance': './assets/resonance/resonance/VB_ATTEMPT_ADDED.png'})

VB_ITEM_DETAIL = Button(area={'resonance': (520, 215, 645, 242)}, color={'resonance': (101, 103, 107)}, button=(), file={'resonance': './assets/resonance/resonance/VB_ITEM_DETAIL.png'})

VB_ITEM_EMPTY = Button(area={'resonance': (530, 335, 755, 368)}, color={'resonance': (38, 40, 39)}, button=(), file={'resonance': './assets/resonance/resonance/VB_ITEM_EMPTY.png'})

VB_ITEM_USE = Button(area={'resonance': (895, 535, 1020, 570)}, color={'resonance': (84, 133, 229)}, button={'resonance': (650, 525, 1265, 580)}, file={'resonance': './assets/resonance/resonance/VB_ITEM_USE.png'})

VB_REWARD_PLUS = Button(area={'resonance': (1072, 585, 1092, 605)}, color={'resonance': (219, 235, 243)}, button={'resonance': (1076, 589, 1088, 601)}, file={'resonance': './assets/resonance/resonance/VB_REWARD_PLUS.png'})

VB_TRAINING_END = Button(area={'resonance': (880, 600, 1038, 642)}, color={'resonance': (231, 163, 196)}, button={'resonance': (880, 600, 1038, 642)}, file={'resonance': './assets/resonance/resonance/VB_TRAINING_END.png'})

# Intersects both +0 (y=450..488) and +N (y=464..502) settlement button positions.
WINTER_TOWER_SETTLE_CONFIRM = Button(area={'resonance': (560, 234, 720, 274)}, color={'resonance': (65, 46, 40)}, button={'resonance': (544, 464, 736, 488)}, file={'resonance': './assets/resonance/resonance/WINTER_TOWER_SETTLE_CONFIRM.png'})
