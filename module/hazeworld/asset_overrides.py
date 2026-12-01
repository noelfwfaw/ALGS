"""Hand-calibrated assets. Overrides take precedence during button extraction."""

from module.base.button import Button

# The exchange shop of the mall: the top tab in its selected look (white text
# over an orange underline; 1.000 selected, 0.631 not) and the first entry of
# the left sidebar, 精英商店, also in its selected look (black plate with orange
# corner brackets; 1.000 selected, 0.402 next to it on the mall home page).
EXCHANGE_TAB_ELITE = Button(area={'hazeworld': (21, 209, 214, 266)}, color={'hazeworld': (21, 19, 18)}, button={'hazeworld': (21, 209, 214, 266)}, file={'hazeworld': './assets/hazeworld/hazeworld/EXCHANGE_TAB_ELITE.png'})

# 后勤商店, the third entry of the same sidebar, in its selected look (black
# plate with orange corner brackets; 1.000 selected, 0.487 while 精英商店 is
# the selected one). The sub shops listed above it keep their y, so this area
# is the elite one moved down by the row pitch.
EXCHANGE_TAB_LOGISTICS = Button(area={'hazeworld': (21, 386, 214, 436)}, color={'hazeworld': (54, 44, 35)}, button={'hazeworld': (21, 386, 214, 436)}, file={'hazeworld': './assets/hazeworld/hazeworld/EXCHANGE_TAB_LOGISTICS.png'})

E_1_1 = Button(area={'hazeworld': (1192, 184, 1219, 214)}, color={'hazeworld': (107, 101, 107)}, button={'hazeworld': (1184, 176, 1227, 222)}, file={'hazeworld': './assets/hazeworld/hazeworld/E_1_1.png'})

E_2_1 = Button(area={'hazeworld': (27, 356, 174, 376)}, color={'hazeworld': (73, 75, 86)}, button={'hazeworld': (19, 348, 182, 384)}, file={'hazeworld': './assets/hazeworld/hazeworld/E_2_1.png'})

E_3_1 = Button(area={'hazeworld': (1046, 563, 1202, 602)}, color={'hazeworld': (118, 124, 138)}, button={'hazeworld': (1038, 555, 1210, 610)}, file={'hazeworld': './assets/hazeworld/hazeworld/E_3_1.png'})

E_4_1 = Button(area={'hazeworld': (730, 106, 1007, 177)}, color={'hazeworld': (65, 91, 100)}, button={'hazeworld': (722, 98, 1015, 185)}, file={'hazeworld': './assets/hazeworld/hazeworld/E_4_1.png'})

E_5_1 = Button(area={'hazeworld': (837, 633, 922, 675)}, color={'hazeworld': (47, 47, 44)}, button={'hazeworld': (829, 625, 930, 683)}, file={'hazeworld': './assets/hazeworld/hazeworld/E_5_1.png'})

E_5_2 = Button(area={'hazeworld': (148, 20, 200, 55)}, color={'hazeworld': (42, 43, 42)}, button={'hazeworld': (140, 12, 208, 63)}, file={'hazeworld': './assets/hazeworld/hazeworld/E_5_2.png'})

E_6_1 = Button(area={'hazeworld': (761, 216, 824, 255)}, color={'hazeworld': (81, 83, 80)}, button={'hazeworld': (753, 208, 832, 263)}, file={'hazeworld': './assets/hazeworld/hazeworld/E_6_1.png'})

E_6_2 = Button(area={'hazeworld': (570, 519, 694, 562)}, color={'hazeworld': (205, 111, 43)}, button={'hazeworld': (562, 511, 702, 570)}, file={'hazeworld': './assets/hazeworld/hazeworld/E_6_2.png'})

E_7_1 = Button(area={'hazeworld': (584, 591, 693, 635)}, color={'hazeworld': (227, 121, 47)}, button={'hazeworld': (576, 583, 701, 643)}, file={'hazeworld': './assets/hazeworld/hazeworld/E_7_1.png'})

MALL_TAB_EXCHANGE = Button(area={'hazeworld': (655, 95, 835, 170)}, color={'hazeworld': (83, 66, 58)}, button={'hazeworld': (655, 95, 835, 170)}, file={'hazeworld': './assets/hazeworld/hazeworld/MALL_TAB_EXCHANGE.png'})

# The tab one seat right of 兑换商店; its selected look carries the orange
# underline at y 173-176, which the area includes so it can not be mistaken
# for the neighbouring tabs.
MALL_TAB_HONOR = Button(area={'hazeworld': (835, 95, 1011, 176)}, color={'hazeworld': (78, 56, 45)}, button={'hazeworld': (835, 95, 1011, 176)}, file={'hazeworld': './assets/hazeworld/hazeworld/MALL_TAB_HONOR.png'})

BOOT_INIT_LOADING = Button(area={'hazeworld': (546, 666, 732, 701)}, color={'hazeworld': (127, 119, 115)}, button={'hazeworld': (546, 666, 732, 701)}, file={'hazeworld': './assets/hazeworld/hazeworld/BOOT_INIT_LOADING.png'})

# Title of the mall window, 「商城系统」 (1.000 on every mall tab, -0.06 on the
# lobby) - the check button of page_mall.
MALL_TITLE = Button(area={'hazeworld': (226, 16, 400, 66)}, color={'hazeworld': (60, 61, 58)}, button={'hazeworld': (226, 16, 400, 66)}, file={'hazeworld': './assets/hazeworld/hazeworld/MALL_TITLE.png'})

# The mall entry of the bottom bar (1.000 on the lobby, -0.22 inside the mall,
# where the bar is gone).
MAIN_ICON_SHOP = Button(area={'hazeworld': (705, 656, 755, 690)}, color={'hazeworld': (114, 113, 118)}, button={'hazeworld': (700, 650, 760, 697)}, file={'hazeworld': './assets/hazeworld/hazeworld/MAIN_ICON_SHOP.png'})

# The purchase dialog of the shop: 「取消」 on the left, 「确认」 on the right,
# and the quantity row between them: MIN - [n] + MAX.
# Click-only buttons, nothing here is ever matched - the dialog itself is
# detected by OCR over its title (shop.py).
SHOP_DIALOG_CANCEL = Button(area={'hazeworld': (366, 479, 584, 521)}, color={'hazeworld': (170, 84, 87)}, button={'hazeworld': (366, 479, 584, 521)}, file=None)

SHOP_DIALOG_CONFIRM = Button(area={'hazeworld': (685, 479, 903, 521)}, color={'hazeworld': (53, 53, 55)}, button={'hazeworld': (685, 479, 903, 521)}, file=None)

# 「MAX」 pulls the quantity to as many as the stock and the balance allow
# (measured 2026-11-09: 剩余 98 with 73285 gold at 300 each became 98 for 29400).
SHOP_DIALOG_MAX = Button(area={'hazeworld': (770, 372, 874, 414)}, color={'hazeworld': (53, 53, 55)}, button={'hazeworld': (770, 372, 874, 414)}, file=None)
