# -*- coding: utf-8 -*-
"""Offline regression tests for Season Chaos (播種進化) cooking system."""

import json
import os
import unittest
from unittest.mock import MagicMock

import cv2
import numpy as np

import module.config.server as server

server.server = 'chaoszero'

from module.base.timer import Timer
from module.chaoszero.rogue import cooking as rogue_cooking, route as rogue_route
from module.chaoszero.rogue.task import ChaoszeroRogue
from module.webui import rogue_settings

FIXTURES = os.path.join('dev_tools', 'fixtures', 'chaoszero', 'season_cooking')


def _load(name):
    path = os.path.join(FIXTURES, name.replace('.png', '.jpg'))
    bgr = cv2.imread(path)
    assert bgr is not None, f'Missing fixture: {path}'
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _make_task(mode='研究為主', dish1='自動', dish2='自動', member=1):
    task = ChaoszeroRogue.__new__(ChaoszeroRogue)
    task.config = MagicMock()
    task.config.ChaoszeroRogue_RogueWorld = '播種進化'
    task.config.ChaoszeroRogue_RogueCookingMode = mode
    task.config.ChaoszeroRogue_RogueCookingDish1 = dish1
    task.config.ChaoszeroRogue_RogueCookingDish2 = dish2
    task.config.ChaoszeroRogue_RogueMember = member
    task.device = MagicMock()
    task.taps = []
    task.tap_point = lambda x, y, name='': task.taps.append((name, int(x), int(y)))
    task.core_started = False
    task.route_step = 0
    task.event_page = None
    task.rogue_cook_reset_run()
    return task


class RogueCookingTest(unittest.TestCase):
    def test_dish_catalog_config_and_helpers(self):
        dishes = rogue_cooking.load_dish_names()
        self.assertEqual(len(dishes), 15)
        self.assertIn('暗星式早午餐', dishes)
        self.assertIn('播種之籽三明治', dishes)
        self.assertEqual(rogue_cooking.match_dish_name('暗星式早牛餐'), '暗星式早午餐')
        self.assertEqual(rogue_cooking.match_dish_name('播種之料三明治'), '播種之籽三明治')
        self.assertEqual(rogue_cooking.parse_research_gain('· 研究資料 : 0(+10)'), 10)
        self.assertEqual(rogue_cooking.parse_research_gain('· 研究資料 : 完成'), 0)
        self.assertEqual(rogue_cooking.parse_research_gain('· 研究資料 : MAX'), 0)

        self.assertIn('Cooking', rogue_settings.ROGUE_SECTIONS)
        with open('module/config/argument/args.json', encoding='utf-8') as handle:
            args = json.load(handle)['ChaoszeroRogue']['ChaoszeroRogue']
        self.assertEqual(args['RogueCookingMode']['option'], ['研究為主', '刷取卡牌'])
        self.assertIn('暗星式早午餐', args['RogueCookingDish1']['option'])
        self.assertIn('無', args['RogueCookingDish2']['option'])

    def test_bookmark_confirm_close_and_remove(self):
        press = Timer(0, count=0)

        # Both slots already filled, Auto config -> confirm directly
        task = _make_task()
        task.device.image = _load('bookmark_ready.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps, [('ROGUE_COOK_BOOKMARK_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT)])

        # Drawer open, both configured targets already in slots -> close drawer without scrolling
        task = _make_task(dish1='暗星式早午餐', dish2='播種之籽三明治')
        task.device.image = _load('bookmark_drawer.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps, [('ROGUE_COOK_BOOKMARK_CLOSE', *rogue_cooking.BOOKMARK_DRAWER_CLOSE_POINT)])

        # Drawer open, only dish1 configured -> remove currently selected dish2
        task = _make_task(dish1='暗星式早午餐', dish2='無')
        task.device.image = _load('bookmark_drawer.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps, [('ROGUE_COOK_BOOKMARK_DEL', *rogue_cooking.BOOKMARK_DRAWER_BTN_POINT)])

    def test_gather_card_detection_and_scoring(self):
        press = Timer(0, count=0)
        task = _make_task()
        img3 = _load('gather_3card_badge.png')
        img2 = _load('gather_2card.png')
        img_paid = _load('gather_paid.png')

        self.assertEqual(task.rogue_gather_card_xs(img3), [354, 632, 910])
        self.assertEqual(task.rogue_gather_card_xs(img2), [502, 770])
        self.assertGreater(task._gather_score_preview(img3), 0.0)
        self.assertLess(task._gather_score_preview(img_paid), 0.0)

        # Full traversal across 3 cards picks the badged card and confirms
        task.device.image = img3
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_GATHER_CARD', 354, rogue_cooking.GATHER_CARD_Y))
        task.device.image = img_paid
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_GATHER_CARD', 632, rogue_cooking.GATHER_CARD_Y))
        task.device.image = img3
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_GATHER_CARD', 910, rogue_cooking.GATHER_CARD_Y))
        task.device.image = img_paid
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_GATHER_CARD', 632, rogue_cooking.GATHER_CARD_Y))
        task.device.image = img3
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_GATHER_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT))

    def test_dispatch_pick_reroll_and_spent_charges(self):
        press = Timer(0, count=0)
        task = _make_task()
        img39 = _load('dispatch_3card.png')
        img40 = _load('dispatch_selected.png')
        img67 = _load('dispatch_reroll_spent.png')

        self.assertEqual(task.rogue_dispatch_scores(img39), [0, 1, 2])
        self.assertEqual([task.rogue_dispatch_can_reroll(i, img67) for i in range(3)], [True, False, False])

        task.device.image = img39
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_DISPATCH_CARD', 1020, rogue_cooking.DISPATCH_CARD_Y))
        task.device.image = img40
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_DISPATCH_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT))

        # When all 3 cards have 0 bookmarked badges, reroll first card with remaining charges
        no_badge = img39.copy()
        for x1, y1, x2, y2 in rogue_cooking.DISPATCH_REWARD_AREAS:
            no_badge[y1:y2, x1:x2] = 0
        task = _make_task()
        task.device.image = no_badge
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_DISPATCH_REROLL', 260, rogue_cooking.DISPATCH_REROLL_Y))

    def test_event_ingredient_boxes_before_options(self):
        press = Timer(0, count=0)
        task = _make_task()
        for fname, expected in (('event_box_meat.png', (926, 406)), ('event_box_cook.png', (1012, 138))):
            task.device.image = _load(fname)
            task.event_badge_tries = 0
            task.event_badge_wait = Timer(0)
            pt = task.rogue_event_badge_point()
            self.assertIsNotNone(pt, fname)
            self.assertLessEqual(abs(pt[0] - expected[0]), 6)
            self.assertLessEqual(abs(pt[1] - expected[1]), 6)
            self.assertTrue(task.handle_rogue_event_badge(press))
            self.assertEqual(task.taps[-1][0], 'ROGUE_EVENT_BADGE')

        # Non-event cooking/rest screens must not false-trigger event ingredient box detection
        for fname in ('bookmark_ready.png', 'gather_3card_badge.png', 'dispatch_3card.png',
                      'rest_before.png', 'cook_craftable.png', 'cook_upgrade_pick.png', 'save_material_auto.png'):
            task.device.image = _load(fname)
            self.assertIsNone(task.rogue_event_badge_point(), fname)

    def test_rest_cook_visit_and_map_icons(self):
        press = Timer(0, count=0)
        task = _make_task()

        # 2D & 3D cooking rest-point icons classify as rest (not beacon) while legacy campfire asset remains intact
        self.assertTrue(os.path.exists(rogue_route.ICON_REST_FILE))
        self.assertTrue(os.path.exists(rogue_route.ICON_COOK_REST_FILE))
        nodes = rogue_route.read_nodes(_load('map2d_cook_rest.png'))
        self.assertTrue(any(n.tier == 0 and n.kind == rogue_route.KIND_REST and n.shop for n in nodes))
        cards = rogue_route.read_cards(_load('map3d_cook_rest.png'))
        self.assertEqual([c.kind for c in cards], [rogue_route.KIND_REST])

        # Rest point enters 製作料理 once, stays visited until reset on map/battle/event
        task.device.image = _load('rest_before.png')
        self.assertTrue(task.rogue_rest_appear())
        self.assertTrue(task.rogue_visit_rest_cook(press))
        self.assertEqual(task.taps[-1], ('ROGUE_REST_COOK', *rogue_cooking.REST_COOK_POINT))
        task.cook_visited_rest = True
        task.device.image = _load('rest_dispatch.png')
        self.assertFalse(task.rogue_visit_rest_cook(press))
        self.assertIsNotNone(task.rogue_primary_point())
        task.rogue_cook_reset_visit()
        self.assertFalse(task.cook_visited_rest)

    def test_cook_page_modes_confirm_assign_upgrade_and_save(self):
        press = Timer(0, count=0)

        # Cook page: first visit enables filter; empty page leaves
        task = _make_task(mode='研究為主')
        task.device.image = _load('cook_craftable.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_FILTER', *rogue_cooking.COOK_FILTER_BOX_POINT))
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_CRAFT', *rogue_cooking.COOK_CRAFT_BTN_POINT))

        # Farm mode targets dish1 (row 0) instead of currently selected row 1
        task = _make_task(mode='刷取卡牌', dish1='暗星式早午餐', dish2='無')
        task.cook_filter_toggled = True
        task.device.image = _load('cook_craftable.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ROW', rogue_cooking.COOK_ROW_CLICK_X, 260))

        # Empty cook page leaves back to rest point
        task = _make_task(mode='研究為主')
        task.cook_filter_toggled = True
        task.device.image = _load('cook_empty.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_BACK', *rogue_cooking.COOK_BACK_POINT))

        # Confirm modal ticks hide-confirm once then confirms
        task = _make_task()
        task.device.image = _load('cook_confirm.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_CONFIRM_HIDE', *rogue_cooking.COOK_CONFIRM_HIDE_POINT))
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_CONFIRM_OK', *rogue_cooking.COOK_CONFIRM_OK_POINT))

        # Assign dish: pick preferred member, confirm when lit, convert to credits when full
        task = _make_task(member=2)
        task.device.image = _load('cook_assign_pick.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ASSIGN_MEMBER', rogue_cooking.ASSIGN_ROW_X, 355))
        task.device.image = _load('cook_assign_ok.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ASSIGN_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT))
        task.device.image = _load('cook_assign_credits.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_CREDITS', *rogue_cooking.ASSIGN_CREDITS_POINT))

        # Upgrade dish: skips empty blurred slots, prioritizes configured target dish, confirms
        task = _make_task(dish1='暗星式早午餐', dish2='無')
        task.device.image = _load('cook_upgrade_pick.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_UPGRADE_CARD', 455, 535))
        task.device.image = _load('cook_upgrade_ok.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_UPGRADE_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT))

        # Save material: 自動選擇 then 決定
        task = _make_task()
        task.device.image = _load('save_material_auto.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_SAVE_MATERIAL_AUTO', *rogue_cooking.SAVE_MATERIAL_AUTO_POINT))
        task.device.image = _load('save_material_ok.png')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_SAVE_MATERIAL_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT))


if __name__ == '__main__':
    unittest.main()
