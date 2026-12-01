"""Hand-calibrated assets. Overrides take precedence during button extraction."""

from module.base.button import Button

ARENA_CARD = Button(area={'lostsword': (510, 556, 575, 584)}, color={'lostsword': (83, 72, 65)}, button={'lostsword': (510, 556, 575, 584)}, file={'lostsword': './assets/lostsword/lostsword/ARENA_CARD.png'})

AVALON_BTN_CHALLENGE = Button(area={'lostsword': (465, 646, 625, 694)}, color={'lostsword': (208, 200, 189)}, button={'lostsword': (500, 650, 780, 690)}, file={'lostsword': './assets/lostsword/lostsword/AVALON_BTN_CHALLENGE.png'})

AVALON_BTN_CONFIRM = Button(area={'lostsword': (720, 455, 825, 494)}, color={'lostsword': (222, 216, 207)}, button={'lostsword': (655, 455, 890, 494)}, file={'lostsword': './assets/lostsword/lostsword/AVALON_BTN_CONFIRM.png'})

AVALON_BTN_ENTER = Button(area={'lostsword': (1005, 646, 1048, 682)}, color={'lostsword': (217, 211, 203)}, button={'lostsword': (940, 646, 1180, 682)}, file={'lostsword': './assets/lostsword/lostsword/AVALON_BTN_ENTER.png'})

AVALON_CARD = Button(area={'lostsword': (140, 490, 236, 584)}, color={'lostsword': (78, 73, 67)}, button={'lostsword': (100, 350, 280, 620)}, file={'lostsword': './assets/lostsword/lostsword/AVALON_CARD.png'})

BOSS_CARD = Button(area={'lostsword': (149, 552, 264, 588)}, color={'lostsword': (67, 48, 38)}, button={'lostsword': (149, 552, 264, 588)}, file={'lostsword': './assets/lostsword/lostsword/BOSS_CARD.png'})

DUNGEON_CARD = Button(area={'lostsword': (811, 557, 922, 588)}, color={'lostsword': (63, 54, 49)}, button={'lostsword': (811, 557, 922, 588)}, file={'lostsword': './assets/lostsword/lostsword/DUNGEON_CARD.png'})

MAZE_CARD = Button(area={'lostsword': (1034, 553, 1121, 588)}, color={'lostsword': (43, 41, 36)}, button={'lostsword': (1034, 553, 1121, 588)}, file={'lostsword': './assets/lostsword/lostsword/MAZE_CARD.png'})

# The generated asset was cut on the 好友 icon next to it, so `ui_goto` opened
# the friend list and then waited 60s for an unknown page. 活动 is the gift icon
# one column to the right; the area excludes its red dot so the template still
# matches when the notification is gone.
MENU_BTN_ACTIVITY = Button(area={'lostsword': (1095, 465, 1132, 500)}, color={'lostsword': (114, 106, 95)}, button={'lostsword': (1080, 450, 1160, 535)}, file={'lostsword': './assets/lostsword/lostsword/MENU_BTN_ACTIVITY.png'})

MENU_BTN_FRIEND = Button(area={'lostsword': (1010, 462, 1032, 498)}, color={'lostsword': (105, 97, 88)}, button={'lostsword': (985, 440, 1060, 530)}, file={'lostsword': './assets/lostsword/lostsword/MENU_BTN_FRIEND.png'})

FRIEND_TITLE = Button(area={'lostsword': (145, 38, 215, 70)}, color={'lostsword': (39, 33, 30)}, button={'lostsword': (145, 38, 215, 70)}, file={'lostsword': './assets/lostsword/lostsword/FRIEND_TITLE.png'})

FRIEND_BTN_CLAIM = Button(area={'lostsword': (575, 662, 800, 700)}, color={'lostsword': (142, 134, 126)}, button={'lostsword': (560, 650, 840, 705)}, file={'lostsword': './assets/lostsword/lostsword/FRIEND_BTN_CLAIM.png'})

FRIEND_BTN_CLOSE = Button(area={'lostsword': (785, 35, 825, 75)}, color={'lostsword': (53, 46, 44)}, button={'lostsword': (785, 35, 825, 75)}, file={'lostsword': './assets/lostsword/lostsword/FRIEND_BTN_CLOSE.png'})

EVENT_PASS_CLOSE = Button(area={'lostsword': (1116, 104, 1156, 144)}, color={'lostsword': (109, 91, 75)}, button={'lostsword': (1116, 104, 1156, 144)}, file={'lostsword': './assets/lostsword/lostsword/EVENT_PASS_CLOSE.png'})

LOBBY_HIDDEN = Button(area={'lostsword': (0, 0, 1280, 720)}, color={'lostsword': (57, 66, 92)}, button={'lostsword': (0, 0, 1280, 720)}, file={'lostsword': './assets/lostsword/lostsword/LOBBY_HIDDEN.png'})

LOBBY_EYE = Button(area={'lostsword': (1182, 24, 1220, 54)}, color={'lostsword': (80, 88, 111)}, button={'lostsword': (1182, 24, 1220, 54)}, file={'lostsword': './assets/lostsword/lostsword/LOBBY_EYE.png'})

LOBBY_REVEAL = Button(area={'lostsword': (620, 530, 660, 570)}, color={'lostsword': (40, 60, 109)}, button={'lostsword': (620, 530, 660, 570)}, file={'lostsword': './assets/lostsword/lostsword/LOBBY_REVEAL.png'})

STAR_CARD = Button(area={'lostsword': (694, 552, 788, 588)}, color={'lostsword': (66, 64, 66)}, button={'lostsword': (694, 552, 788, 588)}, file={'lostsword': './assets/lostsword/lostsword/STAR_CARD.png'})
