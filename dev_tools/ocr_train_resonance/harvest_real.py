# -*- coding: utf-8 -*-
"""Harvest verified real numeric/fraction crops from local Resonance screenshots.

Writes `real_train.tsv` and held-out `real_eval.tsv` under
`dev_tools/ocr_train/work/resonance/real_crops/`.

Usage:
    toolkit\\python.exe -B -m dev_tools.ocr_train_resonance.harvest_real
"""

import hashlib
import os

import cv2
import numpy as np

from module.base.utils import extract_letters, load_image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
WORK = os.path.join(ROOT, 'dev_tools', 'ocr_train', 'work', 'resonance')
OUT_DIR = os.path.join(WORK, 'real_crops')


def _strip_route_icon(crop):
    cleaned = crop.copy()
    mask = (cleaned.min(axis=2) > 130).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    for k in range(1, n):
        x, _, w, h, _ = stats[k]
        if h >= 18 and w >= 16:
            cleaned[labels == k] = (25, 30, 38)
            cleaned[:, :min(cleaned.shape[1], int(x) + int(w) + 2)] = (25, 30, 38)
    return cleaned


def _red_decolor_crop(crop):
    out = crop.copy()
    r = out[:, :, 0].astype(np.int16)
    g = out[:, :, 1].astype(np.int16)
    b = out[:, :, 2].astype(np.int16)
    red = (r - g > 60) & (r - b > 60)
    out[red, 1] = out[red, 0]
    out[red, 2] = out[red, 0]
    return out


# Strictly verified (image_path, tag, box_xyxy, gt_label, preprocess_mode) tuples.
REAL_SPECS = [
    # Production preview / shortage
    ('dev_tools/fixtures/resonance/prison_preview.png', 'power', (1106, 18, 1235, 51), '21450/25800', 'white'),
    ('dev_tools/fixtures/resonance/prison_preview.png', 'prod_wh', (900, 19, 1001, 44), '125/1100', 'white'),
    ('dev_tools/fixtures/resonance/prison_preview.png', 'output', (1143, 563, 1227, 612), '4', 'raw'),
    ('dev_tools/fixtures/resonance/prison_preview.png', 'mat0', (781, 620, 867, 637), '14/2', 'mat'),
    ('dev_tools/fixtures/resonance/prison_shortage.png', 'mat0', (781, 620, 867, 637), '18/2', 'mat'),
    ('dev_tools/fixtures/resonance/prison_shortage.png', 'mat1', (876, 620, 962, 637), '0/2', 'mat'),

    ('screenshots/resonance/prison-live/cotton_preview.png', 'power', (1106, 18, 1235, 51), '21450/25800', 'white'),
    ('screenshots/resonance/prison-live/cotton_preview.png', 'prod_wh', (900, 19, 1001, 44), '125/1100', 'white'),
    ('screenshots/resonance/prison-live/cotton_preview.png', 'output', (1143, 563, 1227, 612), '4', 'raw'),
    ('screenshots/resonance/prison-live/cotton_preview.png', 'mat0', (781, 620, 867, 637), '14/2', 'mat'),

    ('screenshots/resonance/prison-live/production_current_preview.png', 'power', (1106, 18, 1235, 51), '21500/25800', 'white'),
    ('screenshots/resonance/prison-live/production_current_preview.png', 'prod_wh', (900, 19, 1001, 44), '125/1100', 'white'),
    ('screenshots/resonance/prison-live/production_current_preview.png', 'output', (1143, 563, 1227, 612), '4', 'raw'),
    ('screenshots/resonance/prison-live/production_current_preview.png', 'mat0', (781, 620, 867, 637), '12/2', 'mat'),

    ('screenshots/resonance/prison-live/production_preview.png', 'power', (1106, 18, 1235, 51), '21450/25800', 'white'),
    ('screenshots/resonance/prison-live/production_preview.png', 'prod_wh', (900, 19, 1001, 44), '125/1100', 'white'),
    ('screenshots/resonance/prison-live/production_preview.png', 'output', (1143, 563, 1227, 612), '6', 'raw'),
    ('screenshots/resonance/prison-live/production_preview.png', 'mat0', (781, 620, 867, 637), '18/2', 'mat'),
    ('screenshots/resonance/prison-live/production_preview.png', 'mat1', (876, 620, 962, 637), '0/2', 'mat'),

    ('screenshots/resonance/prison-live/live_prod_5_locked.png', 'power', (1106, 18, 1235, 51), '21700/25800', 'white'),
    ('screenshots/resonance/prison-live/live_prod_5_locked.png', 'prod_wh', (900, 19, 1001, 44), '1272/1300', 'white'),

    ('screenshots/resonance/prison-guide/user-20261202/MuMu-20261202-200644-292.png', 'power', (1106, 18, 1235, 51), '21500/25800', 'white'),
    ('screenshots/resonance/prison-guide/user-20261202/MuMu-20261202-200644-292.png', 'output', (1143, 563, 1227, 612), '4', 'raw'),
    ('screenshots/resonance/prison-guide/user-20261202/MuMu-20261202-200648-599.png', 'power', (1106, 18, 1235, 51), '21550/25800', 'white'),
    ('screenshots/resonance/prison-guide/user-20261202/MuMu-20261202-200648-599.png', 'output', (1143, 563, 1227, 612), '8', 'raw'),

    # Raw workshops
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_workers', (730, 282, 810, 314), '0/9', 'raw'),
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_wh', (939, 18, 1032, 44), '1056/1100', 'white'),
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_dep', (85, 439, 194, 463), '1577450', 'white'),
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_pwr', (355, 468, 480, 498), '0', 'white'),
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_cost', (330, 536, 480, 568), '0', 'gold'),
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_yield', (355, 572, 480, 606), '0', 'raw'),

    ('screenshots/resonance/prison-live/raw_tools.png', 'raw_workers', (730, 282, 810, 314), '0/9', 'raw'),
    ('screenshots/resonance/prison-live/raw_tools.png', 'raw_wh', (939, 18, 1032, 44), '172/1300', 'white'),
    ('screenshots/resonance/prison-live/raw_tools.png', 'raw_dep', (85, 439, 194, 463), '2473534', 'white'),
    ('screenshots/resonance/prison-live/raw_tools.png', 'raw_pwr', (355, 468, 480, 498), '0', 'white'),
    ('screenshots/resonance/prison-live/raw_tools.png', 'raw_cost', (330, 536, 480, 568), '0', 'gold'),
    ('screenshots/resonance/prison-live/raw_tools.png', 'raw_yield', (355, 572, 480, 606), '0', 'raw'),

    # Daily & Weekly orders
    ('screenshots/resonance/prison-live/daily.png', 'order_amt', (927, 267, 1018, 311), '120', 'raw'),
    ('screenshots/resonance/prison-live/daily.png', 'order_stk', (805, 636, 882, 660), '0', 'white'),
    ('screenshots/resonance/prison-live/daily_cotton.png', 'order_amt', (927, 267, 1018, 311), '120', 'raw'),
    ('screenshots/resonance/prison-live/daily_cotton.png', 'order_stk', (805, 636, 882, 660), '0', 'white'),
    ('screenshots/resonance/prison-live/daily_denim.png', 'order_amt', (927, 267, 1018, 311), '60', 'raw'),
    ('screenshots/resonance/prison-live/daily_denim.png', 'order_stk', (805, 636, 882, 660), '0', 'white'),
    ('screenshots/resonance/prison-live/live_daily_deliverable.png', 'order_amt', (927, 267, 1018, 311), '60', 'raw'),
    ('screenshots/resonance/prison-live/live_daily_deliverable.png', 'order_stk', (805, 636, 882, 660), '80', 'white'),
    ('screenshots/resonance/prison-live/live_daily_deliverable.png', 'mat_stock', (620, 428, 700, 454), '1248', 'white'),

    ('screenshots/resonance/prison-live/weekly_delivery.png', 'wk_prog', (945, 160, 1035, 188), '0/1200', 'raw'),
    ('screenshots/resonance/prison-live/weekly_delivery.png', 'wk_stk', (805, 507, 882, 532), '210', 'white'),
    ('screenshots/resonance/prison-live/weekly_delivery.png', 'wk_slots', (1131, 127, 1194, 162), '1/3', 'white'),
    ('screenshots/resonance/prison-live/weekly_after.png', 'wk_prog', (945, 160, 1035, 188), '60/1200', 'raw'),
    ('screenshots/resonance/prison-live/weekly_after.png', 'wk_stk', (805, 507, 882, 532), '150', 'white'),
    ('screenshots/resonance/prison-live/weekly_after.png', 'wk_slots', (1131, 127, 1194, 162), '1/3', 'white'),
    ('screenshots/resonance/prison-live/weekly_instock.png', 'wk_prog', (945, 160, 1035, 188), '0/1200', 'raw'),
    ('screenshots/resonance/prison-live/weekly_instock.png', 'wk_stk', (805, 507, 882, 532), '210', 'white'),
    ('screenshots/resonance/prison-live/weekly_open.png', 'wk_prog', (945, 160, 1035, 188), '0/1200', 'raw'),
    ('screenshots/resonance/prison-live/weekly_open.png', 'wk_stk', (805, 507, 882, 532), '0', 'white'),

    # Warehouse, procure & transfer routes
    ('screenshots/resonance/prison-live/warehouse.png', 'cap_top', (1145, 267, 1260, 290), '1056/1100', 'white'),
    ('screenshots/resonance/prison-live/warehouse.png', 'cap_bot', (1145, 603, 1260, 626), '125/1100', 'white'),
    ('screenshots/resonance/prison-live/procure_home.png', 'proc_cap', (995, 20, 1108, 44), '232/1300', 'white'),
    ('screenshots/resonance/prison-live/procure_home.png', 'proc_a0', (600, 454, 710, 496), '150', 'raw'),
    ('screenshots/resonance/prison-live/procure_home.png', 'proc_a1', (890, 454, 1000, 496), '40', 'raw'),
    ('screenshots/resonance/prison-live/procure_home.png', 'proc_cnt', (765, 614, 845, 640), '20/2', 'mat'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'rt0', (1135, 240, 1255, 276), '475/500', 'route'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'rt1', (1135, 280, 1255, 316), '341/350', 'route'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'rt2', (1135, 320, 1255, 356), '475/475', 'route'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'rt3', (1135, 360, 1255, 396), '64/500', 'route'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'rt4', (1135, 400, 1255, 436), '0/0', 'route'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'rt5', (1135, 440, 1255, 476), '0/350', 'route'),

    # Quantity slider modals & Trade
    ('screenshots/resonance/prison-live/warehouse_amount.png', 'store_qty', (596, 371, 689, 401), '1/150', 'white'),
    ('screenshots/resonance/prison-live/weekly_amount.png', 'wk_qty', (580, 348, 705, 382), '60/180', 'white'),
    ('screenshots/resonance/prison-live/raw_deposit_modal.jpg', 'dep_qty', (580, 348, 705, 382), '1/26466', 'white'),
    ('screenshots/resonance/fatigue_confirm_1_9.png', 'fat_qty', (575, 452, 705, 482), '1/9', 'white'),
    ('screenshots/resonance/passenger-guide/live_101.png', 'pax_qty', (580, 348, 705, 382), '1/250', 'white'),
    ('screenshots/resonance/passenger-guide/live_141.png', 'pax_qty', (580, 348, 705, 382), '1/249', 'white'),
    ('screenshots/resonance/passenger-guide/live_142.png', 'pax_qty', (580, 348, 705, 382), '39/249', 'white'),
    ('screenshots/resonance/replays/MuMu-20261126-122430-449.png', 'qty', (580, 348, 705, 382), '1/17', 'white'),
    ('screenshots/resonance/replays/MuMu-20261126-122433-380.png', 'qty', (580, 348, 705, 382), '17/17', 'white'),
    ('screenshots/resonance/trade_buy_lanxin_20261204.png', 'cargo', (776, 636, 956, 686), '15/939', 'raw'),

    # Verified Chinese UI labels (wilderness, trade, warehouse, orders, workshops, recipes, transfer)
    ('screenshots/resonance/wilderness_return/MuMu-20261127-134944-873.png', 'wild_city', (168, 518, 340, 560), '荒原站', 'raw'),
    ('screenshots/resonance/wilderness_return/MuMu-20261127-135009-014.png', 'dlg_station', (940, 220, 1030, 250), '荒原站', 'raw'),
    ('screenshots/resonance/wilderness_return/MuMu-20261127-135009-014.png', 'dlg_opt', (785, 308, 890, 345), '垃圾回收', 'raw'),
    ('screenshots/resonance/wilderness_return/MuMu-20261127-135015-109.png', 'panel_lbl', (748, 158, 900, 190), '当前垃圾数量', 'raw'),
    ('screenshots/resonance/city_main_20261130_173543.png', 'visit_lbl', (1122, 466, 1218, 498), '访问城市', 'raw'),
    ('screenshots/resonance/city_main_20261130_173543.png', 'visit_city', (1125, 495, 1205, 518), '贡露城', 'raw'),

    ('screenshots/resonance/trade_buy_lanxin_20261204.png', 'tr_card1', (624, 216, 848, 250), '画材', 'raw'),
    ('screenshots/resonance/trade_buy_lanxin_20261204.png', 'tr_card2', (624, 336, 848, 370), '纳豆', 'raw'),
    ('screenshots/resonance/trade_buy_lanxin_20261204.png', 'tr_card3', (624, 455, 848, 489), '杯面', 'raw'),
    ('screenshots/resonance/trade-warehouse/exchange_hub_warehouse.png', 'tw_title', (305, 18, 405, 55), '财富密码', 'raw'),
    ('screenshots/resonance/trade-warehouse/exchange_private_warehouse.png', 'tw_title', (305, 18, 405, 55), '财富密码', 'raw'),

    ('screenshots/resonance/prison-live/warehouse.png', 'tr_cargo', (95, 88, 225, 125), '列车载货', 'raw'),
    ('screenshots/resonance/prison-live/warehouse.png', 'wh_raw', (1100, 200, 1220, 232), '原料仓库', 'raw'),
    ('screenshots/resonance/prison-live/warehouse.png', 'wh_prd', (1100, 534, 1220, 568), '成品仓库', 'raw'),
    ('screenshots/resonance/prison-live/warehouse.png', 'wh_exp', (1145, 304, 1205, 336), '扩容', 'raw'),
    ('screenshots/resonance/prison-live/warehouse_amount.png', 'st_name', (553, 252, 741, 280), '西服面料', 'raw'),

    ('screenshots/resonance/prison-live/daily.png', 'ord_name', (606, 164, 883, 204), '蕾丝花边', 'raw'),
    ('screenshots/resonance/prison-live/daily.png', 'ord_act', (898, 599, 1034, 649), '物资不足', 'raw'),
    ('screenshots/resonance/prison-live/daily_cotton.png', 'ord_name', (606, 164, 883, 204), '纯棉T恤', 'raw'),
    ('screenshots/resonance/prison-live/daily_cotton.png', 'ord_act', (898, 599, 1034, 649), '物资不足', 'raw'),
    ('screenshots/resonance/prison-live/daily_denim.png', 'ord_name', (606, 164, 883, 204), '牛仔布', 'raw'),
    ('screenshots/resonance/prison-live/daily_denim.png', 'ord_act', (898, 599, 1034, 649), '物资不足', 'raw'),
    ('screenshots/resonance/prison-live/live_daily_deliverable.png', 'ord_name', (606, 164, 883, 204), '牛仔布', 'raw'),
    ('screenshots/resonance/prison-live/live_daily_deliverable.png', 'ord_act', (898, 599, 1034, 649), '交付订单', 'raw'),

    ('screenshots/resonance/prison-live/weekly_delivery.png', 'wk_name', (611, 120, 838, 151), '西服面料', 'raw'),
    ('screenshots/resonance/prison-live/weekly_delivery.png', 'wk_step', (830, 326, 1025, 349), '每交付60份奖励物品', 'raw'),
    ('screenshots/resonance/prison-live/weekly_delivery.png', 'wk_act', (911, 480, 1035, 511), '交付订单', 'raw'),
    ('screenshots/resonance/prison-live/weekly_after.png', 'wk_name', (611, 120, 838, 151), '西服面料', 'raw'),
    ('screenshots/resonance/prison-live/weekly_after.png', 'wk_step', (830, 326, 1025, 349), '每交付60份奖励物品', 'raw'),
    ('screenshots/resonance/prison-live/weekly_after.png', 'wk_act', (911, 480, 1035, 511), '交付订单', 'raw'),
    ('screenshots/resonance/prison-live/weekly_instock.png', 'wk_name', (611, 120, 838, 151), '西服面料', 'raw'),
    ('screenshots/resonance/prison-live/weekly_instock.png', 'wk_step', (830, 326, 1025, 349), '每交付60份奖励物品', 'raw'),
    ('screenshots/resonance/prison-live/weekly_instock.png', 'wk_act', (911, 480, 1035, 511), '接受订单', 'raw'),
    ('screenshots/resonance/prison-live/weekly_open.png', 'wk_name', (611, 120, 838, 151), '天鹅绒椅披', 'raw'),
    ('screenshots/resonance/prison-live/weekly_open.png', 'wk_step', (830, 326, 1025, 349), '每交付60份奖励物品', 'raw'),
    ('screenshots/resonance/prison-live/weekly_open.png', 'wk_act', (911, 480, 1035, 511), '接受订单', 'raw'),

    ('screenshots/resonance/prison-live/local_raw.png', 'raw_r0', (572, 232, 718, 260), '棉花采制法', 'raw'),
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_r1', (736, 232, 895, 260), '亚麻织造法', 'raw'),
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_pre', (382, 418, 444, 450), '预存', 'raw'),
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_start', (244, 656, 346, 690), '开始生产', 'raw'),
    ('screenshots/resonance/prison-live/local_raw.png', 'raw_pick', (855, 656, 975, 690), '选择囚犯', 'raw'),
    ('screenshots/resonance/prison-live/raw_tools.png', 'raw_r0', (572, 232, 718, 260), '绣线制造法', 'raw'),
    ('screenshots/resonance/prison-live/raw_tools.png', 'raw_r1', (736, 232, 895, 260), '缝纫工具包制造法', 'raw'),
    ('screenshots/resonance/prison-live/raw_tools.png', 'raw_start', (244, 656, 346, 690), '开始生产', 'raw'),
    ('screenshots/resonance/prison_raw_sewing_ready_20261205.jpg', 'raw_r0', (572, 232, 718, 260), '绣线制造法', 'raw'),
    ('screenshots/resonance/prison_raw_sewing_ready_20261205.jpg', 'raw_r1', (736, 232, 895, 260), '缝纫工具包制造法', 'raw'),
    ('screenshots/resonance/prison_raw_sewing_ready_20261205.jpg', 'raw_start', (244, 656, 346, 690), '开始生产', 'raw'),

    ('screenshots/resonance/prison-live/procure_home.png', 'pr_title0', (615, 102, 855, 136), '羽绒订单', 'raw'),
    ('screenshots/resonance/prison-live/procure_home.png', 'pr_title1', (960, 102, 1200, 136), '羊绒订单', 'raw'),
    ('screenshots/resonance/prison-live/procure_home.png', 'pr_claim', (290, 650, 415, 692), '一键领取', 'raw'),
    ('screenshots/resonance/prison-live/procure_scroll.png', 'pr_title0', (615, 102, 855, 136), '蕾丝花边订单', 'raw'),
    ('screenshots/resonance/prison-live/procure_scroll.png', 'pr_title1', (960, 102, 1200, 136), '灯芯绒订单', 'raw'),
    ('screenshots/resonance/prison-live/procure_tail.png', 'pr_title0', (615, 102, 855, 136), '灯芯绒订单', 'raw'),

    ('screenshots/resonance/prison-live/workshop.png', 'ws_top', (636, 12, 775, 42), '1号生产车间', 'raw'),
    ('screenshots/resonance/prison-live/workshop.png', 'ws_hdr2', (848, 12, 938, 42), '车间组长', 'raw'),
    ('screenshots/resonance/prison-live/workshop.png', 'ws_edit', (1095, 671, 1171, 710), '车间编辑', 'raw'),
    ('screenshots/resonance/prison-live/workshop.png', 'ws_prod', (1190, 671, 1266, 710), '生产', 'raw'),
    ('screenshots/resonance/prison-live/workshop_editor.png', 'ws_top', (642, 12, 775, 42), '1号生产车间', 'raw'),
    ('screenshots/resonance/prison-live/workshop_editor.png', 'ed_ldr', (886, 14, 1060, 44), '车间组长', 'white'),
    ('screenshots/resonance/prison-live/live_editor_5_locked.png', 'ws_top', (642, 12, 775, 42), '5号生产车间', 'raw'),
    ('screenshots/resonance/prison-live/live_editor_5_locked.png', 'ed_ldr', (886, 14, 1060, 44), '车间组长', 'white'),
    ('screenshots/resonance/prison-live/workshop_nav_modal.jpg', 'nav_title', (580, 250, 705, 286), '车间导航', 'white'),
    ('screenshots/resonance/prison-live/production.png', 'pr_ws', (455, 14, 592, 42), '1号生产车间', 'raw'),
    ('screenshots/resonance/prison-live/production.png', 'pr_nav', (638, 16, 712, 45), '车间导航', 'raw'),
    ('screenshots/resonance/prison-live/production.png', 'pr_clr', (1168, 468, 1252, 505), '一键取消', 'raw'),
    ('screenshots/resonance/prison-live/production.png', 'pr_hint', (920, 620, 1188, 655), '请先选择生产人员和配方', 'raw'),
    ('screenshots/resonance/prison_raw_craft_complete_20261204.png', 'mk_done', (590, 195, 750, 238), '制作完成', 'raw'),

    ('screenshots/resonance/prison-live/recipes_expanded.png', 'rcp_0_1', (203, 323, 319, 349), '牛仔裤缝制法', 'raw'),
    ('screenshots/resonance/prison-live/recipes_expanded.png', 'rcp_0_2', (382, 323, 498, 349), '纯棉布料织造法', 'raw'),
    ('screenshots/resonance/prison-live/recipes_expanded.png', 'rcp_0_3', (561, 323, 677, 349), '牛仔布织造法', 'raw'),
    ('screenshots/resonance/prison-live/recipes_expanded.png', 'rcp_0_4', (740, 323, 856, 349), '无纺布粘制法', 'raw'),
    ('screenshots/resonance/prison-live/recipes_expanded.png', 'rcp_0_5', (919, 323, 1035, 349), '法兰绒织造法', 'raw'),
    ('screenshots/resonance/prison-live/recipes_expanded.png', 'rcp_0_6', (1098, 323, 1214, 349), '岚心锦织造法', 'raw'),
    ('screenshots/resonance/prison-live/recipe_selected.png', 'rcp_0_1', (203, 323, 319, 349), '牛仔裤缝制法', 'raw'),
    ('screenshots/resonance/prison-live/recipe_selected.png', 'rcp_0_2', (382, 323, 498, 349), '纯棉布料织造法', 'raw'),
    ('screenshots/resonance/prison-live/recipe_selected.png', 'rcp_0_3', (561, 323, 677, 349), '牛仔布织造法', 'raw'),
    ('screenshots/resonance/prison-live/recipe_selected.png', 'rcp_0_4', (740, 323, 856, 349), '无纺布粘制法', 'raw'),
    ('screenshots/resonance/prison-live/recipe_selected.png', 'rcp_0_5', (919, 323, 1035, 349), '法兰绒织造法', 'raw'),
    ('screenshots/resonance/prison-live/recipe_selected.png', 'rcp_0_6', (1098, 323, 1214, 349), '岚心锦织造法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_0_1', (203, 323, 319, 349), '棉花枕头缝制法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_0_2', (382, 323, 498, 349), '纯棉T恤剪裁法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_0_3', (561, 323, 677, 349), '牛仔裤缝制法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_0_4', (740, 323, 856, 349), '纯棉布料织造法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_0_5', (919, 323, 1035, 349), '牛仔布织造法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_0_6', (1098, 323, 1214, 349), '冲锋衣缝制法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_1_0', (24, 496, 140, 522), '无纺布粘制法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_1_1', (203, 496, 319, 522), '灯芯绒织造法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_1_3', (561, 496, 677, 522), '羊毛布料织造法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_1_4', (740, 496, 856, 522), '法兰绒织造法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_1_6', (1098, 496, 1214, 522), '岚心锦织造法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_2_0', (24, 669, 140, 695), '羽绒睡袋缝制法', 'raw'),
    ('screenshots/resonance/prison_recipe_top_unlocked_20261205.jpg', 'rcp_2_1', (203, 669, 319, 695), '鹅绒被缝制法', 'raw'),

    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'tr_city0', (866, 240, 1020, 276), '修格里城', 'raw'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'tr_city1', (866, 280, 1020, 316), '海角城', 'raw'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'tr_city2', (866, 320, 1020, 356), '荒原站', 'raw'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'tr_city3', (866, 360, 1020, 396), '淘金乐园', 'raw'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'tr_city4', (866, 400, 1020, 436), '维蒂林场', 'raw'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'tr_city5', (866, 440, 1020, 476), '岚心城', 'raw'),
    ('screenshots/resonance/prison-live/transfer_main_routes.png', 'tr_flt1', (180, 260, 350, 300), '整装待发', 'raw'),
    ('screenshots/resonance/prison-live/transfer_prisoners_modal.png', 'trp_hdr', (560, 82, 820, 122), '选择需要运输的囚犯', 'raw'),
    ('screenshots/resonance/prison-live/transfer_prisoners_modal.png', 'trp_all', (815, 588, 945, 632), '一键全选', 'raw'),
    ('screenshots/resonance/prison-live/transfer_prisoners_modal.png', 'trp_ok', (975, 588, 1110, 632), '确认派发', 'raw'),
    ('screenshots/resonance/prison-live/transfer_prisoners_modal.png', 'trp_rel', (360, 230, 480, 258), '放TA一马', 'raw'),
]

# Hold back a deterministic ~20% of unique screenshot files for clean real validation
EVAL_FILES = {
    'screenshots/resonance/prison-live/production_current_preview.png',
    'screenshots/resonance/prison-live/weekly_after.png',
    'screenshots/resonance/prison-live/live_daily_deliverable.png',
    'screenshots/resonance/prison-live/raw_tools.png',
    'screenshots/resonance/prison-guide/user-20261202/MuMu-20261202-200648-599.png',
    'screenshots/resonance/passenger-guide/live_142.png',
    'screenshots/resonance/prison-live/warehouse_amount.png',
    'screenshots/resonance/wilderness_return/MuMu-20261127-135009-014.png',
    'screenshots/resonance/prison-live/recipe_selected.png',
    'screenshots/resonance/prison-live/procure_tail.png',
    'screenshots/resonance/prison_raw_craft_complete_20261204.png',
    'screenshots/resonance/trade-warehouse/exchange_private_warehouse.png',
}


def _crop_variants(crop, mode):
    variants = [('raw', crop)]
    if crop.shape[0] < 40:
        variants.append(('2x', cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))
    if mode == 'white':
        mask = extract_letters(crop, letter=(240, 240, 240), threshold=128).astype(np.uint8)
        variants.append(('pre', cv2.cvtColor(mask, cv2.COLOR_GRAY2RGB)))
    elif mode == 'gold':
        masked = crop.copy()
        r = masked[:, :, 0].astype(np.int16)
        b = masked[:, :, 2].astype(np.int16)
        masked[r - b > 35] = (30, 30, 30)
        mask = extract_letters(masked, letter=(245, 245, 245), threshold=110).astype(np.uint8)
        variants.append(('gold_pre', cv2.cvtColor(mask, cv2.COLOR_GRAY2RGB)))
    elif mode == 'mat':
        decol = _red_decolor_crop(crop)
        variants.append(('mat2x', cv2.resize(decol, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))
    elif mode == 'route':
        stripped = _strip_route_icon(crop)
        variants = [
            ('route', stripped),
            ('route2x', cv2.resize(stripped, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)),
        ]
    return variants


def main():
    img_dir = os.path.join(OUT_DIR, 'images')
    os.makedirs(img_dir, exist_ok=True)
    cache = {}
    train_rows = []
    eval_rows = []

    idx = 0
    for rel_path, tag, (x0, y0, x1, y1), gt, mode in REAL_SPECS:
        abs_path = os.path.join(ROOT, rel_path)
        if not os.path.exists(abs_path):
            continue
        if rel_path not in cache:
            im = load_image(abs_path)
            if im.ndim >= 3 and im.shape[2] >= 3:
                im = im[:, :, :3]
            if im.shape[:2] != (720, 1280):
                im = cv2.resize(im, (1280, 720))
            cache[rel_path] = im
        img = cache[rel_path]
        crop = img[y0:y1, x0:x1]
        if crop.size == 0:
            continue

        is_eval = rel_path in EVAL_FILES
        tokens = ' '.join('<space>' if ch == ' ' else ch for ch in gt)
        for v_name, v_img in _crop_variants(crop, mode):
            fname = f'images/{idx:05d}_{tag}_{v_name}.png'
            out_path = os.path.join(OUT_DIR, fname)
            bgr = cv2.cvtColor(v_img, cv2.COLOR_RGB2BGR) if v_img.ndim == 3 else v_img
            cv2.imwrite(out_path, bgr)
            row = f'{fname}\t{tokens}\n'
            if is_eval:
                eval_rows.append(row)
            else:
                train_rows.append(row)
            idx += 1

    with open(os.path.join(OUT_DIR, 'real_train.tsv'), 'w', encoding='utf-8') as f:
        f.writelines(train_rows)
    with open(os.path.join(OUT_DIR, 'real_eval.tsv'), 'w', encoding='utf-8') as f:
        f.writelines(eval_rows)

    print(f'Harvested {idx} real crop variants -> train={len(train_rows)} | eval={len(eval_rows)} ({OUT_DIR})')


if __name__ == '__main__':
    main()
