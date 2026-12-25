# -*- coding: utf-8 -*-
"""Offline regression tests for Season Chaos (播種進化) cooking system."""

import json
import os
import unittest
from unittest.mock import MagicMock

import cv2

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


def _make_task(dish1='自動', dish2='自動', priority='1 > 2 > 3',
               slot1='兩者都要', slot2='兩者都要', slot3='兩者都要'):
    task = ChaoszeroRogue.__new__(ChaoszeroRogue)
    task.config = MagicMock()
    task.config.config_name = None
    task.config.ChaoszeroRogue_RogueWorld = '播種進化'
    task.config.ChaoszeroRogue_RogueCookingDish1 = dish1
    task.config.ChaoszeroRogue_RogueCookingDish2 = dish2
    task.config.ChaoszeroRogue_RogueCookingPriority = priority
    task.config.ChaoszeroRogue_RogueCookingSlot1 = slot1
    task.config.ChaoszeroRogue_RogueCookingSlot2 = slot2
    task.config.ChaoszeroRogue_RogueCookingSlot3 = slot3
    task.device = MagicMock()
    task.taps = []
    task.tap_point = lambda x, y, name='': task.taps.append((name, int(x), int(y)))
    task.core_started = False
    task.route_step = 0
    task.event_page = None
    task.rogue_cook_reset_run()
    return task


class RogueCookingTest(unittest.TestCase):
    def test_dish_catalog_config_and_rarity_detection(self):
        dishes = rogue_cooking.load_dish_names()
        self.assertEqual(len(dishes), 15)
        self.assertIn('暗星式早午餐', dishes)
        self.assertIn('播種之籽三明治', dishes)
        self.assertEqual(rogue_cooking.match_dish_name('暗星式早牛餐'), '暗星式早午餐')
        self.assertEqual(rogue_cooking.match_dish_name('播種之料三明治'), '播種之籽三明治')

        # Rarity detection across real Rare (blue), Legend (orange), and Mythic (purple) frames
        confirm = _load('cook_confirm.jpg')
        self.assertEqual(rogue_cooking.detect_card_rarity(confirm, (400, 135, 535, 165)), rogue_cooking.RARITY_RARE)
        self.assertEqual(rogue_cooking.detect_card_rarity(confirm, (610, 135, 745, 165)), rogue_cooking.RARITY_LEGEND)
        self.assertEqual(rogue_cooking.detect_card_rarity(confirm, (820, 135, 955, 165)), rogue_cooking.RARITY_MYTHIC)
        self.assertEqual(
            rogue_cooking.detect_card_rarity(_load('cook_assign_pick.jpg'), rogue_cooking.ASSIGN_CARD_NAME_AREA),
            rogue_cooking.RARITY_RARE,
        )
        self.assertEqual(
            rogue_cooking.detect_card_rarity(_load('cook_assign_legend.jpg'), rogue_cooking.ASSIGN_CARD_NAME_AREA),
            rogue_cooking.RARITY_LEGEND,
        )

        # Config schema & WebUI Cooking section
        self.assertIn('Cooking', rogue_settings.ROGUE_SECTIONS)
        self.assertNotIn('RogueCookingMode', rogue_settings.ROGUE_SECTIONS['Cooking'])
        self.assertIn('RogueCookingPriority', rogue_settings.ROGUE_SECTIONS['Cooking'])
        self.assertIn('RogueCookingSlot1', rogue_settings.ROGUE_SECTIONS['Cooking'])
        with open('module/config/argument/args.json', encoding='utf-8') as handle:
            args = json.load(handle)['ChaoszeroRogue']['ChaoszeroRogue']
        self.assertNotIn('RogueCookingMode', args)
        self.assertEqual(args['RogueCookingPriority']['value'], '1 > 2 > 3')
        self.assertEqual(args['RogueCookingSlot1']['option'], ['兩者都要', '料理1', '料理2', '不要'])
        self.assertIn('暗星式早午餐', args['RogueCookingDish1']['option'])
        self.assertIn('無', args['RogueCookingDish2']['option'])

    def test_bookmark_confirm_close_remove_and_active_sync(self):
        press = Timer(0, count=0)

        # Both slots already filled, Auto config -> records active dishes and confirms
        task = _make_task()
        task.device.image = _load('bookmark_ready.jpg')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps, [('ROGUE_COOK_BOOKMARK_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT)])
        self.assertEqual(task.cook_active_dishes, ['暗星式早午餐', '播種之籽三明治'])

        # Drawer open, both configured targets already in slots -> close drawer without scrolling
        task = _make_task(dish1='暗星式早午餐', dish2='播種之籽三明治')
        task.device.image = _load('bookmark_drawer.jpg')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps, [('ROGUE_COOK_BOOKMARK_CLOSE', *rogue_cooking.BOOKMARK_DRAWER_CLOSE_POINT)])

        # Drawer open, only dish1 wanted (slot1=料理1, slot2/3=不要) -> remove non-target dish2
        task = _make_task(dish1='暗星式早午餐', dish2='播種之籽三明治', slot1='料理1', slot2='不要', slot3='不要')
        task.device.image = _load('bookmark_drawer.jpg')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps, [('ROGUE_COOK_BOOKMARK_DEL', *rogue_cooking.BOOKMARK_DRAWER_BTN_POINT)])

    def test_gather_card_detection_and_scoring(self):
        press = Timer(0, count=0)
        task = _make_task()
        img3 = _load('gather_3card_badge.jpg')
        img2 = _load('gather_2card.jpg')
        img_paid = _load('gather_paid.jpg')

        self.assertEqual(task.rogue_gather_card_xs(img3), [354, 632, 910])
        self.assertEqual(task.rogue_gather_card_xs(img2), [502, 770])
        self.assertGreater(task._gather_score_preview(img3), 0.0)
        self.assertLess(task._gather_score_preview(img_paid), 0.0)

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
        img39 = _load('dispatch_3card.jpg')
        img40 = _load('dispatch_selected.jpg')
        img67 = _load('dispatch_reroll_spent.jpg')

        self.assertEqual(task.rogue_dispatch_scores(img39), [0, 1, 2])
        self.assertEqual([task.rogue_dispatch_can_reroll(i, img67) for i in range(3)], [True, False, False])

        task.device.image = img39
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_DISPATCH_CARD', 1020, rogue_cooking.DISPATCH_CARD_Y))
        task.device.image = img40
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_DISPATCH_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT))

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
        for fname, expected in (('event_box_meat.jpg', (926, 406)), ('event_box_cook.jpg', (1012, 138))):
            task.device.image = _load(fname)
            task.event_badge_tries = 0
            task.event_badge_wait = Timer(0)
            pt = task.rogue_event_badge_point()
            self.assertIsNotNone(pt, fname)
            self.assertLessEqual(abs(pt[0] - expected[0]), 6)
            self.assertLessEqual(abs(pt[1] - expected[1]), 6)
            self.assertTrue(task.handle_rogue_event_badge(press))
            self.assertEqual(task.taps[-1][0], 'ROGUE_EVENT_BADGE')

        for fname in ('bookmark_ready.jpg', 'gather_3card_badge.jpg', 'dispatch_3card.jpg',
                      'rest_before.jpg', 'cook_craftable.jpg', 'cook_upgrade_pick.jpg', 'save_material_auto.jpg'):
            task.device.image = _load(fname)
            self.assertIsNone(task.rogue_event_badge_point(), fname)

    def test_rest_cook_visit_and_map_icons(self):
        press = Timer(0, count=0)
        task = _make_task()

        self.assertTrue(os.path.exists(rogue_route.ICON_REST_FILE))
        self.assertTrue(os.path.exists(rogue_route.ICON_COOK_REST_FILE))
        nodes = rogue_route.read_nodes(_load('map2d_cook_rest.jpg'))
        self.assertTrue(any(n.tier == 0 and n.kind == rogue_route.KIND_REST and n.shop for n in nodes))
        cards = rogue_route.read_cards(_load('map3d_cook_rest.jpg'))
        self.assertEqual([c.kind for c in cards], [rogue_route.KIND_REST])

        task.device.image = _load('rest_before.jpg')
        self.assertTrue(task.rogue_rest_appear())
        self.assertTrue(task.rogue_visit_rest_cook(press))
        self.assertEqual(task.taps[-1], ('ROGUE_REST_COOK', *rogue_cooking.REST_COOK_POINT))
        task.cook_visited_rest = True
        task.device.image = _load('rest_dispatch.jpg')
        self.assertFalse(task.rogue_visit_rest_cook(press))
        self.assertIsNotNone(task.rogue_primary_point())
        task.rogue_cook_reset_visit()
        self.assertFalse(task.cook_visited_rest)

        # Skip entering 製作料理 when all 3 slots are 不要 or all wanted slots already reached Mythic
        task_none = _make_task(slot1='不要', slot2='不要', slot3='不要')
        task_none.device.image = _load('rest_before.jpg')
        self.assertFalse(task_none.rogue_visit_rest_cook(press))

        task_maxed = _make_task(dish1='暗星式早午餐', dish2='無', slot1='料理1', slot2='不要', slot3='不要')
        task_maxed.cook_slot_dishes[1]['暗星式早午餐'] = rogue_cooking.RARITY_MYTHIC
        task_maxed.device.image = _load('rest_before.jpg')
        self.assertFalse(task_maxed.rogue_visit_rest_cook(press))

    def test_priority_crafting_toward_mythic(self):
        press = Timer(0, count=0)
        craftable = _load('cook_craftable.jpg')  # row 0 = 暗星式早午餐(4), row 1 = 播種之籽三明治(1, selected, lit)

        # Priority 2 > 1 > 3: Slot 2 wants Dish2 (播種之籽三明治), Slot 1 wants Dish1 (暗星式早午餐)
        # -> crafts Slot 2's Dish2 FIRST!
        task = _make_task(
            dish1='暗星式早午餐', dish2='播種之籽三明治',
            priority='2 > 1 > 3', slot1='料理1', slot2='料理2', slot3='不要',
        )
        task.device.image = craftable
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_FILTER', *rogue_cooking.COOK_FILTER_BOX_POINT))
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_CRAFT', *rogue_cooking.COOK_CRAFT_BTN_POINT))
        self.assertEqual(task.cook_last_crafted_dish, '播種之籽三明治')
        # Cooldown blocks re-clicking craft during the pot animation
        taps_before = len(task.taps)
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(len(task.taps), taps_before)
        task.cook_craft_wait = Timer(0)

        # Once Slot 2 reaches Mythic for Dish2 -> switches to Slot 1's Dish1 (row 0)!
        task.cook_slot_dishes[2]['播種之籽三明治'] = rogue_cooking.RARITY_MYTHIC
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ROW', rogue_cooking.COOK_ROW_CLICK_X, 260))

        # Once Slot 1 also reaches Mythic for Dish1 -> leaves 製作料理 immediately!
        task.cook_slot_dishes[1]['暗星式早午餐'] = rogue_cooking.RARITY_MYTHIC
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_BACK', *rogue_cooking.COOK_BACK_POINT))

        # Empty cook page leaves back to rest point
        task_empty = _make_task(dish1='暗星式早午餐', dish2='播種之籽三明治')
        task_empty.cook_filter_toggled = True
        task_empty.device.image = _load('cook_empty.jpg')
        self.assertTrue(task_empty.handle_rogue_cooking(press))
        self.assertEqual(task_empty.taps[-1], ('ROGUE_COOK_BACK', *rogue_cooking.COOK_BACK_POINT))

    def test_priority_assignment_high_rarity_skip_and_self_correction(self):
        press = Timer(0, count=0)
        img_rare = _load('cook_assign_pick.jpg')      # Rare (1) 播種之籽三明治
        img_ok = _load('cook_assign_ok.jpg')          # Confirmed Rare (1) 播種之籽三明治
        img_legend = _load('cook_assign_legend.jpg')  # Legendary (2) 播種之籽三明治
        img_credits = _load('cook_assign_credits.jpg')

        # Priority 2 > 1 > 3; Slot 1 & Slot 2 want Dish2, Slot 3 = 不要
        task = _make_task(
            dish1='暗星式早午餐', dish2='播種之籽三明治',
            priority='2 > 1 > 3', slot1='兩者都要', slot2='料理2', slot3='不要',
        )
        # 1) Rare rolls -> goes to highest priority slot 2 first
        task.device.image = img_rare
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ASSIGN_MEMBER', rogue_cooking.ASSIGN_ROW_X, 355))
        task.device.image = img_ok
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ASSIGN_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT))
        self.assertEqual(task.cook_slot_dishes[2]['播種之籽三明治'], rogue_cooking.RARITY_RARE)

        # 2) Second Rare rolls -> Slot 2 already has Rare -> goes to Slot 1
        task.device.image = img_rare
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ASSIGN_MEMBER', rogue_cooking.ASSIGN_ROW_X, 215))
        task.device.image = img_ok
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.cook_slot_dishes[1]['播種之籽三明治'], rogue_cooking.RARITY_RARE)

        # 3) Third Rare rolls -> Slot 1 & 2 already have Rare, Slot 3 is 不要 -> SKIP (never pollute Slot 3!)
        task.device.image = img_rare
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ASSIGN_SKIP', *rogue_cooking.SECONDARY_SKIP_POINT))

        # 4) Legendary (橙) rolls -> upgrades highest-priority Slot 2 FIRST (even though both 1 & 2 have Rare)!
        task.device.image = img_legend
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ASSIGN_MEMBER', rogue_cooking.ASSIGN_ROW_X, 355))

        # 5) Self-correction: if tapping Slot 2 did NOT light up 確認 (e.g. cold restart), advances to Slot 1
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_ASSIGN_MEMBER', rogue_cooking.ASSIGN_ROW_X, 215))
        self.assertEqual(task.cook_slot_dishes[2]['播種之籽三明治'], rogue_cooking.RARITY_LEGEND)

        # 6) Credits conversion updates all 3 slots to >= card rarity
        task_cred = _make_task(dish1='暗星式早午餐', dish2='播種之籽三明治')
        task_cred.device.image = img_credits
        self.assertTrue(task_cred.handle_rogue_cooking(press))
        self.assertEqual(task_cred.taps[-1], ('ROGUE_COOK_CREDITS', *rogue_cooking.ASSIGN_CREDITS_POINT))
        for s in (1, 2, 3):
            self.assertEqual(task_cred.cook_slot_dishes[s]['播種之籽三明治'], rogue_cooking.RARITY_RARE)

    def test_confirm_upgrade_save_and_dialog_passthrough(self):
        press = Timer(0, count=0)

        # Confirm modal ticks hide-confirm once then confirms
        task = _make_task()
        task.device.image = _load('cook_confirm.jpg')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_CONFIRM_HIDE', *rogue_cooking.COOK_CONFIRM_HIDE_POINT))
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_CONFIRM_OK', *rogue_cooking.COOK_CONFIRM_OK_POINT))

        # Upgrade dish: Priority 2 > 1 > 3 selects Slot 2's Legendary 暗星式早午餐 and records Mythic on confirm
        task = _make_task(
            dish1='暗星式早午餐', dish2='播種之籽三明治',
            priority='2 > 1 > 3', slot1='料理2', slot2='料理1', slot3='不要',
        )
        task.device.image = _load('cook_upgrade_pick.jpg')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_UPGRADE_CARD', 455, 535))
        task.device.image = _load('cook_upgrade_ok.jpg')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_COOK_UPGRADE_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT))
        self.assertEqual(task.cook_slot_dishes[2]['暗星式早午餐'], rogue_cooking.RARITY_MYTHIC)

        # Upgrade dish: when all slots are 不要 -> skip
        task_no = _make_task(slot1='不要', slot2='不要', slot3='不要')
        task_no.device.image = _load('cook_upgrade_pick.jpg')
        self.assertTrue(task_no.handle_rogue_cooking(press))
        self.assertEqual(task_no.taps[-1], ('ROGUE_COOK_UPGRADE_SKIP', *rogue_cooking.SECONDARY_SKIP_POINT))

        # Save material: 自動選擇 then 決定
        task = _make_task()
        task.device.image = _load('save_material_auto.jpg')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_SAVE_MATERIAL_AUTO', *rogue_cooking.SAVE_MATERIAL_AUTO_POINT))
        task.device.image = _load('save_material_ok.jpg')
        self.assertTrue(task.handle_rogue_cooking(press))
        self.assertEqual(task.taps[-1], ('ROGUE_SAVE_MATERIAL_OK', *rogue_cooking.PRIMARY_CONFIRM_POINT))

        # Generic confirmation modal (e.g. after pressing 跳過) passes through to step 0.05
        task = _make_task()
        task.device.image = _load('cook_assign_pick.jpg')
        task.rogue_dialog_point = lambda: (849, 473)
        self.assertFalse(task.handle_rogue_cooking(press))


if __name__ == '__main__':
    unittest.main()
