import unittest
from itertools import count
from pathlib import Path
from unittest.mock import Mock, call, patch

import numpy as np

from module.base.utils import load_image
from module.config import server


FIXTURES = Path(__file__).parent / 'fixtures' / 'resonance'


class TestResonanceTrade(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_city_and_trade_hub_frames_are_recognized(self):
        from module.resonance.page import page_resonance_city, page_resonance_trade_hub
        from module.resonance.trade import OFFSET, ResonanceTrade

        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.interval_timer = {}
        task.device.image = load_image(FIXTURES / 'trade_city.png')
        self.assertTrue(task.ui_page_appear(page_resonance_city, offset=OFFSET))
        self.assertFalse(task.ui_page_appear(page_resonance_trade_hub, offset=OFFSET))
        task.device.image = load_image(FIXTURES / 'trade_hub.png')
        self.assertTrue(task.ui_page_appear(page_resonance_trade_hub, offset=OFFSET))
        self.assertFalse(task.ui_page_appear(page_resonance_city, offset=OFFSET))

    def test_formation_tail_and_garage_are_read_from_the_edit_frame(self):
        from module.resonance.train_formation import (
            GARAGE_OCR, NAME_OCR, SLOT_OCR, read_formation_cars, read_formation_garage, read_garage_capacity,
        )

        image = load_image(FIXTURES / 'formation_tail.png')
        with patch.object(SLOT_OCR, 'ocr', return_value=['10', '09', '08']), \
                patch.object(NAME_OCR, 'ocr', return_value=['标准客厢', '标准客厢', '标准货厢']):
            cars = read_formation_cars(image)
        self.assertEqual({slot: name for slot, (name, _) in cars.items()}, {
            8: '标准货厢', 9: '标准客厢', 10: '标准客厢',
        })
        self.assertLess(cars[10][1].button[0], cars[9][1].button[0])

        with patch.object(GARAGE_OCR, 'ocr', return_value='06/10'), \
                patch.object(NAME_OCR, 'ocr', return_value=['重型货厢'] * 4 + ['标准货厢'] * 2):
            self.assertEqual(read_garage_capacity(image), (6, 10))
            garage = read_formation_garage(image, 6)
        self.assertEqual([name for name, _ in garage].count('标准货厢'), 2)

    def test_incomplete_garage_and_invalid_train_totals_are_rejected(self):
        from module.resonance import assets
        from module.resonance.train_formation import OVERVIEW_OCR, read_formation_garage, read_formation_overview

        self.assertIsNone(read_formation_garage(load_image(FIXTURES / 'formation_tail.png'), 8))
        image = load_image(assets.TRAIN_FORMATION_STATS.file)
        with patch.object(OVERVIEW_OCR, 'ocr', return_value=['34500/39060', '0/192', '31/839']):
            self.assertEqual(read_formation_overview(image), ((34500, 39060), (0, 192), (31, 839)))
        for raw in (['40000/39060', '0/192', '31/839'], ['34500/39060', '193/192', '31/839'],
                    ['34500/39060', '0/192', '31/0'], ['34500/39060', '0/192', ''], ['34500/39060', '0/192']):
            with self.subTest(raw=raw), patch.object(OVERVIEW_OCR, 'ocr', return_value=raw):
                self.assertIsNone(read_formation_overview(image))

    def test_garage_scroll_matches_real_card_icons_and_uses_current_frame_buttons(self):
        from module.resonance import train_formation as formation

        original = load_image(FIXTURES / 'formation_tail.png')
        left = original.copy()
        left[534:700, 1016:1183] = original[534:700, 14:181]
        right = left.copy()
        right[534:700, 90:] = left[534:700, :-90]
        names = ['标准货厢'] * 6 + ['标准客厢', '标准客厢']
        with patch.object(formation.NAME_OCR, 'ocr', return_value=names[1:]):
            self.assertIsNone(formation.read_formation_garage(left, 8, right=True))
            self.assertIsNone(formation.read_formation_garage(right, 8))
            page = formation.read_formation_garage(right, 8, right=True)
        self.assertEqual(page[-1][1].button, (1128, 581, 1207, 644))
        # At the right stop of an 08/12 garage, slots 9..12 are empty.
        right[534:700, 605:] = 0
        with patch.object(formation.NAME_OCR, 'ocr', return_value=names[5:]) as ocr:
            page = formation.read_formation_garage(right, 8, right=True)
        self.assertEqual(len(ocr.call_args[0][0]), 3)
        self.assertEqual(page[-1][1].button, (459, 581, 538, 644))

    def test_eighth_label_can_complete_inventory_but_never_supplies_a_click(self):
        from module.resonance import train_formation as formation

        image = load_image(FIXTURES / 'formation_tail.png').copy()
        image[534:700, 1014:1181] = image[534:700, 14:181]
        image[534:700, 1181:] = image[534:700, 14:113]
        visible = ['标准客厢'] * 2 + ['标准货厢'] * 5
        with patch.object(formation.NAME_OCR, 'ocr', side_effect=[visible, ['重型货厢1'], visible, ['']]):
            garage = formation.read_formation_garage(image, 8)
            self.assertEqual(garage[-1], ('重型货厢1', None))
            self.assertEqual(len(garage), 8)
            self.assertEqual(len(formation.read_formation_garage(image, 8)), 7)

    def test_garage_inventory_and_offscreen_swap(self):
        from module.resonance import assets, train_formation as formation

        task = formation.ResonanceTrainFormation.__new__(formation.ResonanceTrainFormation)
        task.device = Mock()
        task.ui_additional = Mock(return_value=False)
        task.appear = Mock(side_effect=lambda btn, **kw: btn is assets.TRAIN_FORMATION_APPLY)
        task.loop = Mock(side_effect=lambda **kw: iter(range(8)))
        cars = {10: ('重型货厢1', Mock()), 11: ('重型货厢2', Mock())}
        inventory = [('标准货厢', Mock()) for _ in range(6)] + [('标准客厢', Mock()), ('标准客厢', Mock())]
        scrolled = False

        def swipe(start, end, **kwargs):
            nonlocal scrolled
            scrolled = start[0] > end[0]

        def page(image, size, right):
            if scrolled != right:
                return None
            return inventory[5:] if right else inventory[:7]

        def click(button):
            for slot, car in list(cars.items()):
                if car[1] is button:
                    inventory.append(cars.pop(slot))
                    if slot + 1 in cars:
                        cars[slot] = cars.pop(slot + 1)
                    return
            for car in inventory[5:] if scrolled else inventory[:7]:
                if car[1] is button:
                    inventory.remove(car)
                    cars[max(cars, default=9) + 1] = car
                    return
            self.fail('Clicked an off-screen garage card')

        task.open_formation_tail = Mock(return_value=True)
        task.device.click.side_effect = click
        task.device.swipe.side_effect = swipe
        with patch.object(formation, 'Timer'), patch.object(formation, 'read_formation_cars', return_value=cars), \
                patch.object(formation, 'read_garage_capacity', side_effect=lambda image: (len(inventory), 12)), \
                patch.object(formation, 'read_formation_garage', side_effect=page):
            _, garage = task._wait_formation_tail()
            self.assertEqual([name for name, _ in garage], [name for name, _ in inventory])
            self.assertIsNone(garage[0][1])
            self.assertTrue(scrolled)
            freight = ['重型货厢1', '重型货厢2']
            passenger = ['标准客厢'] * 2
            original = cars.copy()
            for before, after in ((freight, passenger), (passenger, freight)):
                self.assertTrue(task.stage_tail_carriages(10, before, after))
                self.assertEqual([cars[i][0] for i in (10, 11)], after)
                self.assertEqual(len(inventory), 8)
            self.assertEqual(cars, original)
            self.assertEqual(task.device.click.call_count, 8)
            self.assertIsNone(task._wait_formation_tail(10, freight, 9))
            with patch.object(formation, 'read_formation_garage', side_effect=lambda image, size, right:
                              [('误识别', Mock())] + inventory[6:] if right else inventory[:7]):
                self.assertIsNone(task._wait_formation_tail())
            inventory.extend([('标准货厢', Mock()) for _ in range(4)])
            self.assertIsNone(task._wait_formation_tail())
            self.assertEqual(task.device.click.call_count, 8)

    def test_stage_swap_can_start_with_seven_garage_cars(self):
        from module.resonance.train_formation import ResonanceTrainFormation

        task = ResonanceTrainFormation.__new__(ResonanceTrainFormation)
        task.device = Mock()
        task.open_formation_tail = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        before = ['标准客厢'] * 2
        after = ['重型货厢2', '重型货厢1']
        remove = {slot: (before[0], Mock()) for slot in (9, 10)}
        freight = [(name, Mock()) for name in after]
        other = [('标准货厢', Mock()) for _ in range(5)]
        garage = freight + other
        task._wait_formation_tail = Mock(side_effect=[
            (remove, garage), (remove, garage), (remove, garage), (remove, freight[1:] + other),
            (remove, freight[1:] + other), (remove, other),
        ])

        self.assertTrue(task.stage_tail_carriages(9, before, after))
        self.assertEqual(task._wait_formation_tail.call_args_list, [
            call(9, before), call(9, before, 7, target=None), call(9, (before[0],), 8, target=after[0]),
            call(9, (before[0], after[0]), 7, target=None), call(9, (after[0],), 8, target=after[1]),
            call(9, after, 7),
        ])
        self.assertEqual(task.device.click.call_args_list, [
            call(remove[10][1]), call(freight[0][1]), call(remove[9][1]), call(freight[1][1]),
        ])

    def test_passenger_arrival_accepts_overloaded_freight_when_seats_are_empty(self):
        from module.exception import GameStuckError
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.train_formation import OVERVIEW_OCR, read_formation_overview

        image = load_image(FIXTURES / 'trade_shots' / 'formation_overloaded.png')
        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.device = Mock(image=image)
        task.ui_ensure = Mock()
        task.ui_additional = Mock(return_value=False)
        task.appear_then_click = Mock(return_value=False)
        task.loop = Mock(return_value=[image])
        task._passenger = {'target': '岚心城'}
        task._advance_passenger_leg = Mock()
        trade_state = {}

        with patch.object(OVERVIEW_OCR, 'ocr', return_value=['37700/39060', '0/192', '915/795']):
            self.assertEqual(read_formation_overview(image), ((37700, 39060), (0, 192), (915, 795)))
            task._finish_passenger_leg('岚心城', trade_state)
        task._advance_passenger_leg.assert_called_once_with(trade_state)
        task.appear_then_click.assert_not_called()

        with patch.object(OVERVIEW_OCR, 'ocr', return_value=['37700/39060', '1/192', '915/795']):
            with self.assertRaisesRegex(GameStuckError, 'Passenger arrival could not be verified'):
                task._finish_passenger_leg('岚心城', trade_state)
        task._advance_passenger_leg.assert_called_once_with(trade_state)

    def test_formation_wait_recognizes_unload_warning_before_reading_cars(self):
        from module.resonance.train_formation import FormationCargoBlocked, ResonanceTrainFormation

        task = ResonanceTrainFormation.__new__(ResonanceTrainFormation)
        task.device = Mock()
        task.interval_timer = {}
        task.ui_additional = Mock(return_value=False)
        task.loop = Mock(return_value=[None])
        task.device.image = load_image(FIXTURES / 'formation_tail.png')
        with patch('module.resonance.train_formation.read_formation_cars', return_value={}) as read_cars:
            self.assertIsNone(task._wait_formation_tail(9, ['标准客厢', '标准客厢']))
            read_cars.assert_called_once()
            read_cars.reset_mock()
            task.device.image = load_image(FIXTURES / 'trade_shots' / 'formation_unload_blocked.png')
            with self.assertRaises(FormationCargoBlocked):
                task._wait_formation_tail(9, ['标准客厢', '标准客厢'])
            read_cars.assert_not_called()

    def test_inspect_formation_tail_scrolls_to_actual_tail(self):
        from module.resonance import assets, train_formation

        def _fake_cars(slots):
            return {slot: (name, Mock()) for slot, name in slots.items()}

        windows = [
            _fake_cars({1: '标准客厢', 2: '标准客厢', 3: '重型货厢'}),
            _fake_cars({4: '重型货厢', 5: '标准货厢', 6: '标准货厢'}),
            _fake_cars({7: '标准货厢', 8: '重型货厢', 9: '重型货厢2'}),
            _fake_cars({8: '重型货厢', 9: '重型货厢2', 10: '重型货厢1'}),
        ]
        state = {'idx': 0}

        task = train_formation.ResonanceTrainFormation.__new__(train_formation.ResonanceTrainFormation)
        task.device = Mock()
        task.device.image = object()
        task.ui_ensure = Mock()
        task.ui_additional = Mock(return_value=False)
        task.appear = Mock(side_effect=lambda btn, **kwargs: btn is assets.TRAIN_FORMATION_APPLY)
        task.appear_then_click = Mock(return_value=False)
        task.loop = Mock(side_effect=lambda **kwargs: iter(range(12)))

        def swipe(*args, **kwargs):
            if state['idx'] < len(windows) - 1:
                state['idx'] += 1

        task.device.swipe = Mock(side_effect=swipe)
        garage = [('标准客厢', Mock()), ('标准客厢', Mock()), ('标准货厢', Mock()), ('标准货厢', Mock())]

        class InstantTimer:
            def __init__(self, limit, count=0):
                self._count = count
                self._polls = 0

            def start(self):
                return self

            def clear(self):
                self._polls = 0
                return self

            def reached(self):
                self._polls += 1
                return self._polls >= max(1, self._count)

        with patch.object(train_formation, 'Timer', InstantTimer), \
                patch.object(train_formation, 'read_formation_cars',
                             side_effect=lambda image: windows[state['idx']]), \
                patch.object(train_formation, 'read_garage_capacity', return_value=(4, 12)), \
                patch.object(train_formation, 'read_formation_garage', return_value=garage) as read_garage:
            result = task.inspect_formation_tail()
            read_garage.assert_called_once()
            read_garage.reset_mock()
            self.assertEqual(task.inspect_formation_tail(include_garage=False), (result[0], result[1], None))
            read_garage.assert_not_called()

        self.assertEqual(result, (
            9,
            ['重型货厢2', '重型货厢1'],
            ['标准客厢', '标准客厢', '标准货厢', '标准货厢'],
        ))
        self.assertEqual(task.device.swipe.call_count, 7)

    def test_tail_retries_a_swallowed_swipe_and_rejects_unconfirmed_end(self):
        from module.resonance import assets
        from module.resonance.train_formation import ResonanceTrainFormation

        task = ResonanceTrainFormation.__new__(ResonanceTrainFormation)
        task.device = Mock()
        task.appear = Mock(side_effect=lambda btn, **kw: btn is assets.TRAIN_FORMATION_APPLY)
        head, middle, tail = ({2, 3}, {6, 7, 8}, {9, 10, 11})
        task._read_settled_cars = Mock(side_effect=[head, head, middle, middle, tail, tail, tail])
        self.assertTrue(task.open_formation_tail())
        self.assertEqual(task.device.swipe.call_count, 6)
        task._read_settled_cars = Mock(side_effect=[head, head, middle, middle, tail])
        self.assertTrue(task.open_formation_tail(target_slot=10))
        for windows in ([head, middle, tail], [middle, head, head], [middle, set(), middle]):
            task._read_settled_cars = Mock(side_effect=windows)
            self.assertFalse(task.open_formation_tail(max_swipes=2))
        task.appear = Mock(return_value=True)  # A partially visible car is still on the left.
        task._read_settled_cars = Mock(return_value=middle)
        self.assertFalse(task.open_formation_tail())

    def test_open_formation_tail_target_slot_behavior(self):
        from module.resonance import assets, train_formation

        def _fake_cars(slots):
            return {slot: (name, Mock()) for slot, name in slots.items()}

        task = train_formation.ResonanceTrainFormation.__new__(train_formation.ResonanceTrainFormation)
        task.device = Mock()
        task.device.image = object()
        task.ui_ensure = Mock()
        task.ui_additional = Mock(return_value=False)
        task.appear = Mock(side_effect=lambda btn, **kwargs: btn is assets.TRAIN_FORMATION_APPLY)
        task.appear_then_click = Mock(return_value=False)
        task.loop = Mock(side_effect=lambda **kwargs: iter(range(10)))

        # 1. Already at tail {8, 9, 10} -> 0 swipes needed
        at_tail = _fake_cars({8: '标准货厢', 9: '标准客厢', 10: '标准客厢'})
        task.device.swipe = Mock()
        with patch.object(task, '_read_settled_cars', return_value=at_tail):
            self.assertTrue(task.open_formation_tail(target_slot=9))
        task.device.swipe.assert_not_called()

        # 2. Starting at {1, 2, 3} -> stops as soon as {9, 10} are visible
        seq = [
            _fake_cars({1: '标准客厢', 2: '标准客厢', 3: '重型货厢'}),
            _fake_cars({5: '标准货厢', 6: '标准货厢', 7: '标准货厢'}),
            _fake_cars({8: '重型货厢', 9: '标准客厢', 10: '标准客厢'}),
        ]
        idx = {'i': 0}
        task.device.swipe = Mock(side_effect=lambda *a, **kw: idx.__setitem__('i', idx['i'] + 1))
        with patch.object(task, '_read_settled_cars', side_effect=lambda **kw: seq[idx['i']]):
            self.assertTrue(task.open_formation_tail(target_slot=9))
        self.assertEqual(task.device.swipe.call_count, 2)

        # 3. Boundary reached at slot 6 before target_slot=9 -> returns False
        short = [
            _fake_cars({1: '标准客厢', 2: '标准客厢', 3: '标准货厢'}),
            _fake_cars({4: '标准货厢', 5: '标准货厢', 6: '标准货厢'}),
            _fake_cars({4: '标准货厢', 5: '标准货厢', 6: '标准货厢'}),
        ]
        idx['i'] = 0
        task.device.swipe = Mock(side_effect=lambda *a, **kw: idx.__setitem__('i', min(len(short) - 1, idx['i'] + 1)))
        with patch.object(task, '_read_settled_cars', side_effect=lambda **kw: short[idx['i']]):
            self.assertFalse(task.open_formation_tail(target_slot=9))

    def test_passenger_level_up_popup_dismissed_by_handle_reward_popup(self):
        from module.resonance import assets
        from module.resonance.resonance_ui import ResonanceUI

        frame = load_image(assets.PASSENGER_LEVEL_UP.file)
        self.assertTrue(assets.PASSENGER_LEVEL_UP.match(frame, offset=(10, 10), similarity=0.78))
        self.assertFalse(assets.PASSENGER_LEVEL_UP.match(load_image(FIXTURES / 'trade_city.png'),
                                                         offset=(10, 10), similarity=0.78))
        self.assertFalse(assets.PASSENGER_LEVEL_UP.match(load_image(FIXTURES / 'formation_tail.png'),
                                                         offset=(10, 10), similarity=0.78))

        live_shot = Path('screenshots/resonance/passenger_level_up_20261205.png')
        if live_shot.exists():
            live = load_image(live_shot)
            self.assertTrue(assets.PASSENGER_LEVEL_UP.match(live, offset=(10, 10), similarity=0.78))

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock(image=frame)
        ui.appear_then_click = Mock(side_effect=lambda btn, **kwargs: btn is assets.PASSENGER_LEVEL_UP)
        ui.appear = Mock(return_value=False)
        self.assertTrue(ui.handle_reward_popup())
        ui.appear_then_click.assert_any_call(assets.PASSENGER_LEVEL_UP, offset=(10, 10), similarity=0.78, interval=2)

    def test_passenger_ad_prefers_most_expensive_affordable_offer(self):
        from module.resonance.passenger import choose_offer

        self.assertEqual(choose_offer([5, 6, 6], 6), 1)
        self.assertEqual(choose_offer([5, 6, 6], 5), 0)
        self.assertIsNone(choose_offer([5, None, 3], 9))
        self.assertIsNone(choose_offer([5, 6, 3], 1))

    def test_passenger_ad_waits_for_offer_cards_to_settle(self):
        from module.resonance import assets
        from module.resonance.passenger import AD_NUMBERS, OFFER_COSTS, ResonancePassenger

        task = ResonancePassenger.__new__(ResonancePassenger)
        frames = ['mid_slide_frame', 'settled_frame']
        idx = {'i': 0}

        def frames_loop(**kwargs):
            for i in range(len(frames)):
                idx['i'] = i
                task.device.image = frames[i]
                yield None

        task.device = Mock(image=frames[0])
        task.loop = Mock(side_effect=frames_loop)
        task.passenger_mode = Mock(return_value=True)
        task.passenger_select_destination = Mock(return_value=True)
        task.save_passenger = Mock()
        task.passenger_wait = Mock(return_value=True)
        task.appear = Mock(side_effect=lambda btn, **kwargs: (
            btn is assets.PASSENGER_POST_MAGAZINE and task.device.image == 'settled_frame'
        ))
        task.appear_then_click = Mock(return_value=True)
        journal = {'day': '2026-12-05'}

        with patch.object(AD_NUMBERS, 'ocr', return_value=['1/1', '2264', '0/192']), \
                patch.object(OFFER_COSTS, 'ocr',
                             side_effect=lambda img: ['x1', 'x2', 'x1'] if img == 'settled_frame' else ['', '', '']):
            task.passenger_ad('magazine', '汇流塔', journal)

        self.assertEqual(journal['action'], {'kind': 'magazine', 'seats': 0, 'remaining': 1, 'stock': 2264})
        task.appear_then_click.assert_called_once_with(
            assets.PASSENGER_POST_MAGAZINE, offset=(-6, 192, 6, 202), interval=1,
        )

        mid_shot = Path('log/error/1796455750612/2026-12-05_15-29-10-595316.png')
        settled_shot = Path('screenshots/resonance/passenger-guide/live_08.png')
        if mid_shot.exists() and settled_shot.exists():
            self.assertFalse(assets.PASSENGER_POST_MAGAZINE.match(
                load_image(mid_shot), offset=(-6, -5, 6, 5),
            ))
            assets.PASSENGER_POST_MAGAZINE.clear_offset()
            settled_img = load_image(settled_shot)
            self.assertTrue(assets.PASSENGER_POST_MAGAZINE.match(settled_img, offset=(-6, -5, 6, 5)))
            assets.PASSENGER_POST_MAGAZINE.clear_offset()
            self.assertEqual(OFFER_COSTS.ocr(settled_img), ['x3', 'x1', 'x1'])

    def test_passenger_mode_waits_for_channel_after_hub_is_visible(self):
        from module.resonance import assets
        from module.resonance.passenger import OFFSET, ResonancePassenger

        task = ResonancePassenger.__new__(ResonancePassenger)
        task.device = Mock()
        task.ui_ensure = Mock()
        task.ui_additional = Mock(return_value=False)
        task._save_passenger_diagnostic = Mock()
        task.save_passenger = Mock()

        def frames(**kwargs):
            for visible in (
                    {assets.PASSENGER_HUB}, {assets.PASSENGER_HUB, assets.PASSENGER_CHANNEL},
                    {assets.PASSENGER_AD_DEST}):
                task.device.image = visible
                yield

        task.loop = Mock(side_effect=frames)
        task.appear = Mock(side_effect=lambda button, **_: button in task.device.image)
        task.appear_then_click = Mock(side_effect=task.appear)
        self.assertIs(task.passenger_mode('channel'), assets.PASSENGER_AD_DEST)
        self.assertIn(call(assets.PASSENGER_CHANNEL, offset=OFFSET, interval=3),
                      task.appear_then_click.call_args_list)
        task._save_passenger_diagnostic.assert_not_called()

        task.loop = Mock(return_value=range(3))
        task.device.image = {assets.PASSENGER_HUB}
        journal = {'leg': 0}
        self.assertFalse(task.passenger_ad('channel', '岚心城', journal))
        self.assertNotIn('ad_done', journal)
        task.save_passenger.assert_not_called()
        task._save_passenger_diagnostic.assert_called_once()

    def test_passenger_leaflets_waits_for_modal_settle_and_max_update(self):
        from module.resonance import assets
        from module.resonance.passenger import LEAFLET_AMOUNT, OFFSET, ResonancePassenger

        task = ResonancePassenger.__new__(ResonancePassenger)
        frames = iter(['mid_modal', 'settled_10', 'settled_10', 'settled_max'])
        task.device = Mock(image='place_screen')
        task.passenger_mode = Mock(return_value=True)
        task.passenger_leaflet_numbers = Mock(return_value=((475, 500), (42, 192), 1249))
        task.passenger_select_destination = Mock(return_value=True)
        task.save_passenger = Mock()
        task.passenger_wait = Mock(return_value=True)
        task.passenger_press = Mock(return_value=True)

        def loop_frames(**kwargs):
            for _ in range(4):
                try:
                    task.device.image = next(frames)
                except StopIteration:
                    return
                yield None

        task.loop = Mock(side_effect=loop_frames)
        task.appear = Mock(side_effect=lambda btn, **kwargs: (
            btn in (assets.PASSENGER_LEAFLET_MAX, assets.PASSENGER_LEAFLET_SEND)
            and task.device.image in ('settled_10', 'settled_max')
        ))
        task.appear_then_click = Mock(return_value=True)
        journal = {'day': '2026-12-05'}

        with patch.object(LEAFLET_AMOUNT, 'ocr',
                          side_effect=lambda img: '470/475' if img == 'settled_max' else '10/475'):
            self.assertFalse(task.passenger_leaflets('汇流塔', journal))

        self.assertEqual(journal['action'], {'kind': 'leaflet', 'stock': 475, 'seats': 42})
        task.appear_then_click.assert_any_call(assets.PASSENGER_LEAFLET_MAX, offset=OFFSET, interval=1)
        task.appear_then_click.assert_any_call(assets.PASSENGER_LEAFLET_SEND, offset=OFFSET, interval=1)

        mid_shot = Path('log/error/1796456195800/2026-12-05_15-36-35-779946.png')
        settled_shot = Path('screenshots/resonance/passenger-guide/live_71.png')
        if mid_shot.exists() and settled_shot.exists():
            mid_img = load_image(mid_shot)
            self.assertFalse(assets.PASSENGER_LEAFLET_MAX.match(mid_img, offset=OFFSET))
            assets.PASSENGER_LEAFLET_MAX.clear_offset()
            self.assertFalse(assets.PASSENGER_LEAFLET_SEND.match(mid_img, offset=OFFSET))
            assets.PASSENGER_LEAFLET_SEND.clear_offset()
            settled_img = load_image(settled_shot)
            self.assertTrue(assets.PASSENGER_LEAFLET_MAX.match(settled_img, offset=OFFSET))
            assets.PASSENGER_LEAFLET_MAX.clear_offset()
            self.assertTrue(assets.PASSENGER_LEAFLET_SEND.match(settled_img, offset=OFFSET))
            assets.PASSENGER_LEAFLET_SEND.clear_offset()

    def test_passenger_print_waits_for_verified_slider_selection(self):
        from module.resonance import assets
        from module.resonance.passenger import OFFSET, PRINT_AMOUNT, PRINT_COST, ResonancePassenger

        task = ResonancePassenger.__new__(ResonancePassenger)
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[379:403, 501:514] = 255
        task.device = Mock(image=frame)
        task.loop = Mock(side_effect=[range(2), range(6)])
        task.passenger_press = Mock(return_value=True)
        task._wait_modal_settled = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        task.appear_then_click = Mock(return_value=True)
        task.passenger_wait = Mock(return_value=True)
        task.save_passenger = Mock()
        journal = {}

        with patch.object(PRINT_AMOUNT, 'ocr', side_effect=[
            '1/238', '1/238', '1/238', '102/285', '9/285', '9/238', '9/238', '9/238',
        ]), patch.object(PRINT_COST, 'ocr', side_effect=[
            '300', '300', '300', '0600', '2700', '0600', '2700', '2700',
        ]):
            self.assertTrue(task.passenger_print(9, journal, 1, 238))

        task.device.swipe.assert_called_once_with(
            (507, 391), (516, 391), name='PASSENGER_PRINT_SLIDER', distance_check=False,
        )
        task.appear_then_click.assert_called_once_with(assets.PASSENGER_PRINT_SEND, offset=OFFSET, interval=1)
        self.assertEqual(journal['action'], {'kind': 'print', 'stock': 1, 'quota': 238})

    def test_passenger_print_price_keeps_leading_digit(self):
        from module.resonance.passenger import PRINT_COST

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        price = load_image('dev_tools/fixtures/resonance/passenger/print_price_11700.png')
        frame[438:464, 563:643] = price
        self.assertEqual(PRINT_COST.ocr(frame), '11700')

    def test_passenger_print_tolerates_swipe_ripple_over_title(self):
        from module.resonance import assets
        from module.resonance.passenger import OFFSET, ResonancePassenger

        img = load_image('dev_tools/fixtures/resonance/passenger/print_ripple_55.png')
        task = ResonancePassenger.__new__(ResonancePassenger)
        task.device = Mock(image=img)
        task.interval_timer = {}
        task.passenger_wait = Mock(return_value=True)

        # Real 2026-12-22 crash frame: blue swipe particles drop PASSENGER_PRINT_QUANTITY below 0.85.
        self.assertFalse(assets.PASSENGER_PRINT_QUANTITY.match(img, offset=OFFSET))
        assets.PASSENGER_PRINT_QUANTITY.clear_offset()
        self.assertTrue(task._passenger_print_open())
        self.assertTrue(task._close_unconfirmed_print())
        clicked = task.device.click.call_args[0][0]
        self.assertEqual(clicked.name, 'PASSENGER_PRINT_CANCEL')
        self.assertEqual(clicked.button, assets.PASSENGER_PRINT_CANCEL.button)

    def test_passenger_leaflets_tries_remaining_stock_after_failed_print(self):
        from types import SimpleNamespace
        from module.resonance import assets
        from module.resonance.passenger import LEAFLET_AMOUNT, OFFSET, ResonancePassenger

        for readouts, sent in [(('3/3',) * 4, True), (('10/3',) * 4, False),
                               (('0/3', '', '0/3', '0/3'), False)]:
            with self.subTest(readouts=readouts):
                task = ResonancePassenger.__new__(ResonancePassenger)
                task.config = SimpleNamespace(ResonanceTrade_PassengerReprint=True)
                task.device = Mock()
                task.loop = Mock(return_value=range(4))
                task.passenger_mode = Mock(return_value=True)
                task.passenger_leaflet_numbers = Mock(return_value=((3, 500), (183, 192), 235))
                task.passenger_print = Mock(return_value=False)
                task.passenger_select_destination = Mock(return_value=True)
                task.passenger_press = Mock(return_value=True)
                task.passenger_wait = Mock(return_value=True)
                task.appear = Mock(side_effect=lambda button, **kwargs: button is assets.PASSENGER_LEAFLET_SEND)
                task.appear_then_click = Mock(return_value=True)
                task.save_passenger = Mock()
                task._save_passenger_diagnostic = Mock()
                journal = {}

                with patch.object(LEAFLET_AMOUNT, 'ocr', side_effect=readouts):
                    self.assertEqual(task.passenger_leaflets('岚心城', journal), not sent)

                task.passenger_print.assert_called_once_with(7, journal, 3, 235)
                task.passenger_press.assert_any_call(assets.PASSENGER_PRINT_CANCEL, assets.PASSENGER_LEAFLET_DEST)
                if sent:
                    task.appear_then_click.assert_called_once_with(
                        assets.PASSENGER_LEAFLET_SEND, offset=OFFSET, interval=1,
                    )
                    self.assertEqual(journal['action'], {'kind': 'leaflet', 'stock': 3, 'seats': 183})
                else:
                    if readouts[0] == '0/3':
                        task.appear_then_click.assert_called_once_with(
                            assets.PASSENGER_LEAFLET_MAX, offset=OFFSET, interval=1,
                        )
                    else:
                        task.appear_then_click.assert_not_called()
                    self.assertNotIn('action', journal)
                    task._save_passenger_diagnostic.assert_called_once()

    def test_restart_does_not_repost_consumed_passenger_ad(self):
        from module.resonance.fatigue import server_day_key
        from module.resonance.passenger import AD_NUMBERS, ResonancePassenger

        task = ResonancePassenger.__new__(ResonancePassenger)
        task.device = Mock()
        task.passenger_mode = Mock(return_value=True)
        task.passenger_select_destination = Mock()
        task.save_passenger = Mock()
        journal = {'day': server_day_key(), 'action': {'kind': 'channel', 'seats': 0, 'stock': 50, 'remaining': 1}}
        with patch.object(AD_NUMBERS, 'ocr', return_value=['0/1', '44', '192/192']):
            task.passenger_ad('channel', '贡露城', journal)
        self.assertTrue(journal['ad_done'])
        self.assertNotIn('action', journal)
        task.passenger_select_destination.assert_not_called()
        task.device.click.assert_not_called()

    def test_full_passenger_train_preserves_refunded_leaflets(self):
        from module.resonance.passenger import ResonancePassenger

        task = ResonancePassenger.__new__(ResonancePassenger)
        task.passenger_mode = Mock(return_value=True)
        task.passenger_leaflet_numbers = Mock(return_value=((90, 500), (192, 192), 249))
        task.passenger_print = Mock()
        task.passenger_select_destination = Mock()
        task.save_passenger = Mock()
        journal = {'action': {'kind': 'leaflet', 'stock': 198, 'seats': 75}}
        self.assertTrue(task.passenger_leaflets('远星大桥', journal))
        self.assertNotIn('action', journal)
        task.passenger_print.assert_not_called()
        task.passenger_select_destination.assert_not_called()

    def test_leaflet_restart_reconciles_three_digit_seat_count(self):
        from module.resonance.passenger import ResonancePassenger

        task = ResonancePassenger.__new__(ResonancePassenger)
        task.config = Mock(ResonanceTrade_PassengerReprint=True)
        task.device = Mock(image=load_image(FIXTURES / 'passenger' / 'leaflet_counters_189.png'))
        task.passenger_mode = Mock(return_value=True)
        task.passenger_print = Mock(return_value=True)
        task.passenger_select_destination = Mock()
        task.save_passenger = Mock()
        journal = {'action': {'kind': 'leaflet', 'stock': 22, 'seats': 170}}

        self.assertEqual(task.passenger_leaflet_numbers(), ((2, 500), (189, 192), 228))
        self.assertFalse(task.passenger_leaflets('武林源', journal))
        task.save_passenger.assert_called_once_with({})
        task.passenger_print.assert_called_once_with(8, journal, 2, 228)
        task.passenger_select_destination.assert_not_called()

    def test_confirmed_print_is_not_purchased_again_after_restart(self):
        from module.resonance.passenger import ResonancePassenger

        task = ResonancePassenger.__new__(ResonancePassenger)
        task.passenger_mode = Mock(return_value=True)
        task.passenger_leaflet_numbers = Mock(return_value=((12, 500), (180, 192), 238))
        task.passenger_print = Mock()
        task.passenger_select_destination = Mock(return_value=False)
        task.save_passenger = Mock()
        journal = {'action': {'kind': 'print', 'stock': 0, 'quota': 250}}
        self.assertTrue(task.passenger_leaflets('远星大桥', journal))
        self.assertNotIn('action', journal)
        task.passenger_print.assert_not_called()

    def test_gronru_city_uses_fixed_city_marker_once(self):
        from module.resonance.page import page_main, page_resonance_city, page_resonance_trade_buy, page_resonance_trade_hub
        from module.resonance.trade import GRONRU_CITY_EXCHANGE, ResonanceTrade

        city_frame = load_image(FIXTURES / 'trade_city.png')
        hub_frame = load_image(FIXTURES / 'trade_hub.png')
        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.device.image = city_frame
        task.interval_timer = {}
        task.ui_current = page_main
        task.ui_get_current_page = Mock(return_value=page_main)
        task.ui_ensure = Mock()
        task.open_current_city_exchange = Mock()
        task.open_city_exchange = Mock()
        frames = iter([hub_frame])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        task.enter_exchange(page_resonance_trade_buy, city_name='贡露城')

        self.assertEqual(task.device.click.call_args_list, [call(GRONRU_CITY_EXCHANGE)])
        self.assertEqual(task.ui_ensure.call_args_list, [
            call(page_resonance_city, skip_first_screenshot=True),
            call(page_resonance_trade_buy, skip_first_screenshot=True),
        ])
        task.open_current_city_exchange.assert_not_called()
        task.open_city_exchange.assert_not_called()
        self.assertIs(task.ui_current, page_resonance_trade_hub)

    def test_non_gronru_city_keeps_station_exchange_route(self):
        from module.resonance.page import page_resonance_city, page_resonance_trade_sell
        from module.resonance.trade import ResonanceTrade

        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.interval_timer = {}
        task.ui_get_current_page = Mock(return_value=page_resonance_city)
        task.ui_ensure = Mock()
        task.open_current_city_exchange = Mock()
        task.open_city_exchange = Mock()

        task.enter_exchange(page_resonance_trade_sell, city_name='修格里城')

        task.open_current_city_exchange.assert_called_once_with()
        task.open_city_exchange.assert_not_called()
        task.ui_ensure.assert_called_once_with(page_resonance_trade_sell, skip_first_screenshot=True)
        task.device.click.assert_not_called()

    def test_enter_exchange_preserves_existing_trade_pages(self):
        from module.resonance.page import page_resonance_trade_buy, page_resonance_trade_hub, page_resonance_trade_sell
        from module.resonance.trade import ResonanceTrade

        for current in (page_resonance_trade_hub, page_resonance_trade_buy, page_resonance_trade_sell):
            with self.subTest(current=current):
                task = ResonanceTrade.__new__(ResonanceTrade)
                task.device = Mock()
                task.interval_timer = {}
                task.ui_get_current_page = Mock(return_value=current)
                task.ui_ensure = Mock()
                task.open_current_city_exchange = Mock()
                task.get_current_city = Mock()

                task.enter_exchange(page_resonance_trade_buy, city_name='贡露城')

                task.ui_ensure.assert_called_once_with(page_resonance_trade_buy, skip_first_screenshot=True)
                task.open_current_city_exchange.assert_not_called()
                task.get_current_city.assert_not_called()
                task.device.click.assert_not_called()

    def test_city_page_takes_priority_over_main_check(self):
        from module.resonance import assets
        from module.resonance.page import page_main, page_resonance_city
        from module.resonance.resonance_ui import ResonanceUI

        city_and_main = load_image(assets.MAIN_CHECK.file) + load_image(assets.CITY_CHECK.file)
        main_only = load_image(assets.MAIN_CHECK.file)

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui.device.image = city_and_main
        self.assertIs(ui.ui_get_current_page(skip_first_screenshot=True), page_resonance_city)

        home_and_city = city_and_main + load_image(assets.DAILY_HOME.file)
        frames = iter([home_and_city, main_only])
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 3)):
            ui.app_start()
        self.assertIs(ui.ui_current, page_main)
        self.assertEqual(ui.device.click.call_args_list, [call(assets.DAILY_HOME)])

    def test_parsers_and_target_splitting(self):
        from module.resonance.trade import (
            BARGAIN_PIP_XS, BARGAIN_PIP_Y, _make_card_button, count_bargain_pips_in_image, find_cyan_card_runs,
            match_buy_target, parse_cargo_text, parse_fatigue_text, parse_fraction_text, parse_pct_text,
            split_buy_targets,
        )

        self.assertEqual(match_buy_target('窑防热烧蚀材料', {'蜂窝防热烧蚀材料', '航天半导体'}), '蜂窝防热烧蚀材料')
        self.assertIsNone(match_buy_target('龙井茶', {'明前龙井'}))

        card_btn = _make_card_button('花呢上衣', 384, 496)
        self.assertGreaterEqual(card_btn.button[0], 650)
        self.assertLessEqual(card_btn.button[2], 830)

        self.assertEqual(parse_cargo_text('3/994'), (3, 0, 994))
        self.assertEqual(parse_cargo_text('108+226/994'), (108, 226, 994))
        self.assertEqual(parse_cargo_text('3-3/994'), (3, -3, 994))
        for raw, expected in (
            ('41934', (4, 0, 934)),
            ('4934', (4, 0, 934)),
            ('01934', (0, 0, 934)),
            ('261934', (26, 0, 934)),
            ('4+811934', (4, 81, 934)),
            ('3-31994', (3, -3, 994)),
            ('10811200', (108, 0, 1200)),
            ('934', None),
            ('950934', None),
            ('', None),
        ):
            self.assertEqual(parse_cargo_text(raw), expected, msg=raw)
        self.assertEqual(parse_cargo_text('411200', known_max=1200), (4, 0, 1200))

        from module.resonance.trade import CARGO_OCR, ResonanceTrade
        t_cargo = ResonanceTrade.__new__(ResonanceTrade)
        t_cargo.device = Mock()
        t_cargo.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch.object(CARGO_OCR, 'ocr', return_value=['108+226/994']):
            self.assertEqual(t_cargo.read_cargo(), (108, 226, 994))
            self.assertEqual(t_cargo.cargo_remaining(), 660)
        with patch.object(CARGO_OCR, 'ocr', side_effect=[['4+81/934'], ['41934']]):
            self.assertEqual(t_cargo.read_cargo(), (4, 81, 934))
            self.assertEqual(t_cargo._last_max_cargo, 934)
            self.assertEqual(t_cargo.read_cargo(), (4, 0, 934))

        self.assertEqual(parse_fraction_text('8/912'), (8, 912))
        self.assertIsNone(parse_fraction_text('bad'))

        for raw, expected in (
            ('894/912', (894, 912)),
            ('894912', (894, 912)),
            ('902912', (902, 912)),
            ('907912', (907, 912)),
            ('864912', (864, 912)),
            ('45912', (45, 912)),
            ('8912', (8, 912)),
            ('0912', (0, 912)),
            ('451912', (451, 912)),
            ('8941912', (894, 912)),
            ('10201050', (1020, 1050)),
            ('102011050', (1020, 1050)),
            ('912', None),
            ('950912', None),
            ('9120', None),
            ('', None),
        ):
            self.assertEqual(parse_fatigue_text(raw), expected, msg=raw)
        self.assertEqual(parse_fatigue_text('894912', known_max=912), (894, 912))

        from module.resonance.trade import FATIGUE_OCR
        with patch.object(FATIGUE_OCR, 'ocr', side_effect=['8/912', '894912']):
            self.assertEqual(t_cargo.read_fatigue(), (8, 912))
            self.assertEqual(t_cargo._last_max_fatigue, 912)
            self.assertEqual(t_cargo.read_fatigue(), (894, 912))

        self.assertEqual(parse_pct_text('13.0%'), 13.0)
        self.assertEqual(parse_pct_text('0%'), 0.0)
        self.assertIsNone(parse_pct_text('13'))

        leg = {
            'restock': 2,
            'combinations': [
                {'name': '明前龙井', 'buy_lot': 9, 'available_lot': 9},
                {'name': '龙井茶', 'buy_lot': 30, 'available_lot': 30},
                {'name': '叫化童鸡', 'buy_lot': 104, 'available_lot': 120},
            ],
        }
        full, tail = split_buy_targets(leg)
        self.assertEqual(full, {'明前龙井', '龙井茶'})
        self.assertEqual(tail, '叫化童鸡')

        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        for x1, x2 in BARGAIN_PIP_XS[:5]:
            img[BARGAIN_PIP_Y[0]:BARGAIN_PIP_Y[1], x1:x2] = (195, 195, 195)
        for x1, x2 in BARGAIN_PIP_XS[5:]:
            img[BARGAIN_PIP_Y[0]:BARGAIN_PIP_Y[1], x1:x2] = (70, 75, 80)
        self.assertEqual(count_bargain_pips_in_image(img), 5)

        img[200:312, 484:494] = (30, 170, 210)
        img[400:430, 484:494] = (30, 170, 210)
        self.assertEqual(find_cyan_card_runs(img), [(200, 312)])

    def test_sell_report_template_matches_settlement_screenshot(self):
        from module.resonance import assets

        frame = load_image(FIXTURES / 'trade_sell_report_20261220.png')
        self.assertTrue(assets.TRADE_SELL_REPORT.match(frame, offset=(5, 5)))

    def test_sell_all_skips_empty_and_executes_stocked_sale(self):
        from module.resonance import assets
        from module.resonance.trade import ResonanceTrade

        sell_base = load_image(assets.TRADE_SELL_CHECK.file)
        sell_all = sell_base + load_image(assets.TRADE_SELL_ALL.file)
        sell_stocked = sell_all.copy()
        sell_stocked[200:320, 484:494] = (230, 180, 40)
        sell_staged = sell_base + load_image(assets.TRADE_CANCEL_ALL.file) + load_image(assets.TRADE_RAISE.file) + load_image(assets.TRADE_SELL_CONFIRM.file)
        sell_blur = np.zeros((720, 1280, 3), dtype=np.uint8)
        sell_report = load_image(assets.TRADE_SELL_REPORT.file)

        # Empty cargo skips without clicking sell
        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.device.image = sell_all
        task.interval_timer = {}
        task.enter_exchange = Mock()
        task.ensure_max_mode = Mock()
        self.assertFalse(task.sell_all())
        task.device.click.assert_not_called()

        # Stocked cargo stages, raises once through blur, sells, and dismisses report
        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.device.image = sell_stocked
        task.interval_timer = {}
        task.enter_exchange = Mock()
        task.ensure_max_mode = Mock()
        task.read_sell_total = Mock(return_value=1500000)
        task.read_fatigue = Mock(return_value=(0, 912))
        task.count_bargain_pips = Mock(side_effect=[8, 7, 7])
        task.read_bargain_pct = Mock(side_effect=[0.0, 13.0, 13.0])

        frames = iter([sell_staged, sell_staged, sell_staged, sell_blur, sell_staged, sell_staged, sell_staged, sell_staged, sell_report, sell_all])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.6)):
            result = task.sell_all(raise_target=10)

        self.assertTrue(result)
        self.assertEqual(task.device.click.call_args_list, [
            call(assets.TRADE_SELL_ALL),
            call(assets.TRADE_RAISE),
            call(assets.TRADE_SELL_CONFIRM),
            call(assets.TRADE_SELL_REPORT),
        ])

        # Low-value cargo (< 300k) skips raising to avoid wasting fatigue
        task_low = ResonanceTrade.__new__(ResonanceTrade)
        task_low.device = Mock()
        task_low.device.image = sell_stocked
        task_low.interval_timer = {}
        task_low.enter_exchange = Mock()
        task_low.ensure_max_mode = Mock()
        task_low.read_sell_total = Mock(return_value=19166)
        frames_low = iter([sell_staged, sell_staged, sell_staged, sell_report, sell_all])
        task_low.device.screenshot.side_effect = lambda: setattr(task_low.device, 'image', next(frames_low))
        with patch('module.base.timer.time', side_effect=count(100, 0.6)):
            self.assertTrue(task_low.sell_all(raise_target=20))
        self.assertEqual(task_low.device.click.call_args_list, [
            call(assets.TRADE_SELL_ALL),
            call(assets.TRADE_SELL_CONFIRM),
            call(assets.TRADE_SELL_REPORT),
        ])

        # Local-only cargo fails to stage after 2 clicks -> skips safely without GameStuckError
        task_local = ResonanceTrade.__new__(ResonanceTrade)
        task_local.device = Mock()
        task_local.device.image = sell_stocked
        task_local.interval_timer = {}
        task_local.enter_exchange = Mock()
        task_local.ensure_max_mode = Mock()
        local_frames = iter([sell_stocked, sell_stocked, sell_stocked, sell_stocked])
        task_local.device.screenshot.side_effect = lambda: setattr(task_local.device, 'image', next(local_frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            self.assertFalse(task_local.sell_all(raise_target=20))

        # Race condition: after clicking SELL_ALL, left cargo empties before ripple clears off CANCEL_ALL
        sell_ripple_clear_cart = sell_base + load_image(assets.TRADE_SELL_CONFIRM.file)
        task_race = ResonanceTrade.__new__(ResonanceTrade)
        task_race.device = Mock()
        task_race.device.image = sell_stocked
        task_race.interval_timer = {}
        task_race.enter_exchange = Mock()
        task_race.ensure_max_mode = Mock()
        hub_frame = load_image(assets.TRADE_HUB_CHECK.file)
        race_frames = iter([sell_ripple_clear_cart, sell_staged, sell_staged, sell_staged, sell_report, hub_frame])
        task_race.device.screenshot.side_effect = lambda: setattr(task_race.device, 'image', next(race_frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            self.assertTrue(task_race.sell_all(raise_target=0))
        self.assertEqual(task_race.device.click.call_args_list, [
            call(assets.TRADE_SELL_ALL),
            call(assets.TRADE_SELL_CONFIRM),
            call(assets.TRADE_SELL_REPORT),
        ])

    def test_use_restock_books_sets_target_quantity_and_confirms(self):
        from module.resonance import assets
        from module.resonance.trade import RESTOCK_OWN_OCR, RESTOCK_QTY_OCR, ResonanceTrade

        buy_frame = load_image(assets.TRADE_BUY_CHECK.file) + load_image(assets.TRADE_USE_ITEM.file)
        items_frame = load_image(assets.TRADE_ITEMS_MODAL.file) + load_image(assets.TRADE_ITEM_RESTOCK_USE.file)
        restock_frame = (
            load_image(assets.TRADE_RESTOCK_MODAL.file)
            + load_image(assets.TRADE_RESTOCK_PLUS.file)
            + load_image(assets.TRADE_RESTOCK_CONFIRM.file)
            + load_image(assets.TRADE_RESTOCK_CANCEL.file)
        )

        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.device.image = buy_frame
        task.interval_timer = {}
        frames = iter([items_frame, restock_frame, restock_frame, buy_frame, buy_frame])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.base.timer.time', side_effect=count(100, 0.6)), \
                patch.object(RESTOCK_OWN_OCR, 'ocr', return_value='50'), \
                patch.object(RESTOCK_QTY_OCR, 'ocr', side_effect=['1/10', '2/10']):
            used = task.use_restock_books(2)

        self.assertEqual(used, 2)
        self.assertEqual(task.device.click.call_args_list, [
            call(assets.TRADE_USE_ITEM),
            call(assets.TRADE_ITEM_RESTOCK_USE),
            call(assets.TRADE_RESTOCK_PLUS),
            call(assets.TRADE_RESTOCK_CONFIRM),
        ])

        # Owned == 0 cancels safely without confirming
        task_zero = ResonanceTrade.__new__(ResonanceTrade)
        task_zero.device = Mock()
        task_zero.device.image = restock_frame
        task_zero.interval_timer = {}
        task_zero._open_restock_modal = Mock()
        zero_frames = iter([buy_frame])
        task_zero.device.screenshot.side_effect = lambda: setattr(task_zero.device, 'image', next(zero_frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.6)), \
                patch.object(RESTOCK_OWN_OCR, 'ocr', return_value='0'):
            self.assertEqual(task_zero.use_restock_books(2), 0)
        self.assertEqual(task_zero.device.click.call_args_list, [call(assets.TRADE_RESTOCK_CANCEL)])

    def test_buy_plan_tracks_confirmed_books_and_resets_for_zero_book_leg(self):
        from module.resonance import assets
        from module.resonance.trade import ResonanceTrade

        buy_base = load_image(assets.TRADE_BUY_CHECK.file)
        buy_staged = buy_base + load_image(assets.TRADE_CANCEL_ALL.file) + load_image(assets.TRADE_BARGAIN.file) + load_image(assets.TRADE_BUY_CONFIRM.file)
        buy_report = load_image(assets.TRADE_BUY_REPORT.file)

        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.device.image = buy_staged
        task.interval_timer = {}
        task.enter_exchange = Mock()
        task.ensure_max_mode = Mock()
        task.use_restock_books = Mock(return_value=1)
        task.cargo_remaining = Mock(return_value=50)
        task.negotiate = Mock()

        staged_order = []
        task._select_buy_targets = Mock(side_effect=lambda names: staged_order.append(set(names)))
        frames = iter([buy_report, buy_base, buy_report, buy_base])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        leg = {
            'restock': 3,
            'combinations': [
                {'name': '明前龙井', 'buy_lot': 9, 'available_lot': 9},
                {'name': '叫化童鸡', 'buy_lot': 104, 'available_lot': 120},
            ],
        }
        with patch('module.base.timer.time', side_effect=count(100, 3)):
            result = task.buy_plan(leg, bargain_target=15)
            self.assertIs(result, True)
            self.assertEqual(task._last_restock_used, 1)
            zero_leg = dict(leg, restock=0)
            task.device.image = buy_staged
            self.assertIs(task.buy_plan(zero_leg, bargain_target=15), True)
            self.assertEqual(task._last_restock_used, 0)

        task.use_restock_books.assert_called_once_with(3)
        self.assertEqual(staged_order, [{'明前龙井'}, {'叫化童鸡'}, {'明前龙井'}, {'叫化童鸡'}])
        self.assertEqual(task.negotiate.call_args_list, [
            call(is_buy=True, target_pct=15, max_fatigue_ratio=0.95),
            call(is_buy=True, target_pct=15, max_fatigue_ratio=0.95),
        ])
        self.assertEqual(task.device.click.call_args_list, [
            call(assets.TRADE_BUY_CONFIRM), call(assets.TRADE_BUY_REPORT),
            call(assets.TRADE_BUY_CONFIRM), call(assets.TRADE_BUY_REPORT),
        ])

    def test_settlement_report_dismiss_lands_on_trade_hub_and_handles_reward(self):
        from module.resonance import assets
        from module.resonance.page import page_resonance_trade_hub
        from module.resonance.trade import ResonanceTrade

        hub_frame = load_image(assets.TRADE_HUB_CHECK.file)
        reward_frame = load_image(assets.LOGIN_REWARD.file)

        # Sell settlement -> LOGIN_REWARD popup -> trade hub
        sell_base = load_image(assets.TRADE_SELL_CHECK.file)
        sell_stocked = (
            sell_base + load_image(assets.TRADE_SELL_ALL.file)
        )
        sell_stocked[200:320, 484:494] = (230, 180, 40)
        sell_staged = sell_base + load_image(assets.TRADE_CANCEL_ALL.file) + load_image(assets.TRADE_SELL_CONFIRM.file)
        sell_report = load_image(assets.TRADE_SELL_REPORT.file)

        task_sell = ResonanceTrade.__new__(ResonanceTrade)
        task_sell.device = Mock()
        task_sell.device.image = sell_stocked
        task_sell.interval_timer = {}
        task_sell.enter_exchange = Mock()
        task_sell.ensure_max_mode = Mock()
        sell_frames = iter([sell_staged, sell_staged, sell_staged, sell_report, reward_frame, hub_frame])
        task_sell.device.screenshot.side_effect = lambda: setattr(task_sell.device, 'image', next(sell_frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            self.assertTrue(task_sell.sell_all(raise_target=0))
        self.assertIs(task_sell.ui_current, page_resonance_trade_hub)
        self.assertEqual(task_sell.device.click.call_args_list, [
            call(assets.TRADE_SELL_ALL),
            call(assets.TRADE_SELL_CONFIRM),
            call(assets.TRADE_SELL_REPORT),
            call(assets.LOGIN_REWARD),
        ])

        # Buy settlement -> trade hub directly
        buy_base = load_image(assets.TRADE_BUY_CHECK.file)
        buy_staged = buy_base + load_image(assets.TRADE_CANCEL_ALL.file) + load_image(assets.TRADE_BUY_CONFIRM.file)
        buy_report = load_image(assets.TRADE_BUY_REPORT.file)

        task_buy = ResonanceTrade.__new__(ResonanceTrade)
        task_buy.device = Mock()
        task_buy.device.image = buy_staged
        task_buy.interval_timer = {}
        task_buy.enter_exchange = Mock()
        task_buy.ensure_max_mode = Mock()
        task_buy.cargo_remaining = Mock(return_value=50)
        task_buy._select_buy_targets = Mock()
        buy_frames = iter([buy_report, hub_frame])
        task_buy.device.screenshot.side_effect = lambda: setattr(task_buy.device, 'image', next(buy_frames))
        with patch('module.base.timer.time', side_effect=count(100, 3)):
            self.assertTrue(task_buy.buy_plan({'restock': 0, 'combinations': [{'name': '明前龙井', 'buy_lot': 5, 'available_lot': 10}]}))
        self.assertIs(task_buy.ui_current, page_resonance_trade_hub)
        self.assertEqual(task_buy.device.click.call_args_list, [
            call(assets.TRADE_BUY_CONFIRM),
            call(assets.TRADE_BUY_REPORT),
        ])

    def test_sell_all_waits_for_rolling_profit_animation_to_settle(self):
        from module.resonance import assets
        from module.resonance.trade import SELL_SUMMARY_AREA, ResonanceTrade

        sell_base = load_image(assets.TRADE_SELL_CHECK.file)
        sell_stocked = sell_base + load_image(assets.TRADE_SELL_ALL.file)
        sell_stocked[200:320, 484:494] = (230, 180, 40)
        staged = sell_base + load_image(assets.TRADE_CANCEL_ALL.file) + load_image(assets.TRADE_SELL_CONFIRM.file)
        x1, y1, x2, y2 = SELL_SUMMARY_AREA

        roll1 = staged.copy()
        roll1[y1:y2, x1:x2] = 60
        roll2 = staged.copy()
        roll2[y1:y2, x1:x2] = 120
        settled = staged.copy()
        settled[y1:y2, x1:x2] = 210
        sell_report = load_image(assets.TRADE_SELL_REPORT.file)

        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.device.image = sell_stocked
        task.interval_timer = {}
        task.enter_exchange = Mock()
        task.ensure_max_mode = Mock()
        frames = iter([roll1, roll2, settled, settled.copy(), sell_report, sell_stocked])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.3)):
            self.assertTrue(task.sell_all(raise_target=0))

        self.assertIsNotNone(task._last_sell_image)
        self.assertTrue(np.array_equal(task._last_sell_image[y1:y2, x1:x2], settled[y1:y2, x1:x2]))

    def test_negotiate_dismisses_fatigue_modal_and_stops_cleanly(self):
        from module.resonance import assets
        from module.resonance.trade import ResonanceTrade

        buy_staged = load_image(assets.TRADE_BUY_CHECK.file) + load_image(assets.TRADE_BARGAIN.file)
        fatigue_modal = load_image(assets.FATIGUE_MODAL_CHECK.file) + load_image(assets.OP_BACK.file)

        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.device.image = buy_staged
        task.interval_timer = {}
        task.count_bargain_pips = Mock(return_value=8)
        task.read_bargain_pct = Mock(return_value=0.0)
        task.read_fatigue = Mock(return_value=(850, 912))

        frames = iter([buy_staged, fatigue_modal, buy_staged])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            task.negotiate(is_buy=True, target_pct=20)

        self.assertEqual(task.device.click.call_args_list, [
            call(assets.TRADE_BARGAIN),
            call(assets.OP_BACK),
        ])

    def test_negotiate_respects_reserve_fatigue_and_stops_on_unreadable_fatigue(self):
        from module.resonance import assets
        from module.resonance.trade import ResonanceTrade

        buy_staged = load_image(assets.TRADE_BUY_CHECK.file) + load_image(assets.TRADE_BARGAIN.file)

        # reserve_fatigue=100 at 802/912 leaves cap=812 -> 802 + 12 > 812 stops before clicking
        t_res = ResonanceTrade.__new__(ResonanceTrade)
        t_res.device = Mock()
        t_res.device.image = buy_staged
        t_res.interval_timer = {}
        t_res.count_bargain_pips = Mock(return_value=8)
        t_res.read_bargain_pct = Mock(return_value=0.0)
        t_res.read_fatigue = Mock(return_value=(802, 912))
        frames_res = iter([buy_staged])
        t_res.device.screenshot.side_effect = lambda: setattr(t_res.device, 'image', next(frames_res))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            t_res.negotiate(is_buy=True, target_pct=20, reserve_fatigue=100)
        t_res.device.click.assert_not_called()

        # Unreadable fatigue stops cleanly without clicking after 1 retry screenshot
        t_none = ResonanceTrade.__new__(ResonanceTrade)
        t_none.device = Mock()
        t_none.device.image = buy_staged
        t_none.interval_timer = {}
        t_none.count_bargain_pips = Mock(return_value=8)
        t_none.read_bargain_pct = Mock(return_value=0.0)
        t_none.read_fatigue = Mock(return_value=None)
        frames_none = iter([buy_staged, buy_staged])
        t_none.device.screenshot.side_effect = lambda: setattr(t_none.device, 'image', next(frames_none))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            t_none.negotiate(is_buy=True, target_pct=20)
        t_none.device.click.assert_not_called()

        # buy_plan forwards reserve_fatigue to negotiate when provided
        t_bp = ResonanceTrade.__new__(ResonanceTrade)
        t_bp.device = Mock()
        t_bp.device.image = buy_staged + load_image(assets.TRADE_CANCEL_ALL.file) + load_image(assets.TRADE_BUY_CONFIRM.file)
        t_bp.interval_timer = {}
        t_bp.enter_exchange = Mock()
        t_bp.ensure_max_mode = Mock()
        t_bp.cargo_remaining = Mock(return_value=50)
        t_bp._select_buy_targets = Mock()
        t_bp.negotiate = Mock()
        t_bp._confirm_and_dismiss_report = Mock()
        t_bp.buy_plan({'restock': 0, 'combinations': [{'name': '明前龙井', 'buy_lot': 9, 'available_lot': 9}]}, bargain_target=20, reserve_fatigue=98)
        t_bp.negotiate.assert_called_once_with(is_buy=True, target_pct=20, max_fatigue_ratio=0.95, reserve_fatigue=98)

        # sell_all defaults to max_fatigue_ratio=1.0 so reserved sell fatigue is usable up to 900/912, stopping at 902/912
        sell_base = load_image(assets.TRADE_SELL_CHECK.file)
        sell_stocked = sell_base + load_image(assets.TRADE_SELL_ALL.file)
        sell_stocked[200:320, 484:494] = (230, 180, 40)
        sell_staged = sell_base + load_image(assets.TRADE_CANCEL_ALL.file) + load_image(assets.TRADE_RAISE.file) + load_image(assets.TRADE_SELL_CONFIRM.file)
        sell_report = load_image(assets.TRADE_SELL_REPORT.file)

        t_sell = ResonanceTrade.__new__(ResonanceTrade)
        t_sell.device = Mock()
        t_sell.device.image = sell_stocked
        t_sell.interval_timer = {}
        t_sell.enter_exchange = Mock()
        t_sell.ensure_max_mode = Mock()
        t_sell.read_sell_total = Mock(return_value=1500000)
        t_sell.read_fatigue = Mock(side_effect=[(870, 912), (902, 912), (902, 912)])
        t_sell.count_bargain_pips = Mock(side_effect=[8, 8, 7, 7, 7])
        t_sell.read_bargain_pct = Mock(side_effect=[0.0, 11.0, 11.0])
        sell_frames = iter([sell_staged] * 9 + [sell_report, sell_stocked])
        t_sell.device.screenshot.side_effect = lambda: setattr(t_sell.device, 'image', next(sell_frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            self.assertTrue(t_sell.sell_all(raise_target=20))
        self.assertEqual(t_sell.device.click.call_args_list, [
            call(assets.TRADE_SELL_ALL),
            call(assets.TRADE_RAISE),
            call(assets.TRADE_SELL_CONFIRM),
            call(assets.TRADE_SELL_REPORT),
        ])

    def test_buy_plan_skips_restock_books_when_cargo_full(self):
        from module.resonance.trade import ResonanceTrade

        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.interval_timer = {}
        task.enter_exchange = Mock()
        task.ensure_max_mode = Mock()
        task.cargo_remaining = Mock(return_value=0)
        task.use_restock_books = Mock(return_value=3)
        task._select_buy_targets = Mock()

        res = task.buy_plan(
            {'restock': 3, 'combinations': [{'name': '明前龙井', 'buy_lot': 9, 'available_lot': 9}]},
            bargain_target=20,
        )
        self.assertFalse(res)
        self.assertTrue(task._last_buy_cargo_full)
        self.assertEqual(task._last_restock_used, 0)
        task.use_restock_books.assert_not_called()
        task._select_buy_targets.assert_not_called()

    def test_use_restock_books_respects_reserve_and_route_requirement(self):
        from module.resonance import assets
        from module.resonance.trade import RESTOCK_OWN_OCR, RESTOCK_QTY_OCR, ResonanceTrade

        buy_frame = load_image(assets.TRADE_BUY_CHECK.file) + load_image(assets.TRADE_USE_ITEM.file)
        restock_frame = (
            load_image(assets.TRADE_RESTOCK_MODAL.file)
            + load_image(assets.TRADE_RESTOCK_PLUS.file)
            + load_image(assets.TRADE_RESTOCK_CONFIRM.file)
            + load_image(assets.TRADE_RESTOCK_CANCEL.file)
        )

        # 1) Unset reserve (=0): 3 books owned, whole route needs 4 -> skip spending, record owned=3
        t1 = ResonanceTrade.__new__(ResonanceTrade)
        t1.device = Mock()
        t1.device.image = restock_frame
        t1.interval_timer = {}
        t1._open_restock_modal = Mock()
        f1 = iter([buy_frame])
        t1.device.screenshot.side_effect = lambda: setattr(t1.device, 'image', next(f1))
        with patch('module.base.timer.time', side_effect=count(100, 0.6)), \
                patch.object(RESTOCK_OWN_OCR, 'ocr', return_value='3'):
            used1 = t1.use_restock_books(2, reserve_books=0, min_required=4)
        self.assertEqual(used1, 0)
        self.assertEqual(t1._last_restock_owned, 3)
        self.assertNotIn(call(assets.TRADE_RESTOCK_CONFIRM), t1.device.click.call_args_list)

        # 2) Reserve=50, owned=52, want=4 -> spendable=2 < 4 -> skip spending
        t2 = ResonanceTrade.__new__(ResonanceTrade)
        t2.device = Mock()
        t2.device.image = restock_frame
        t2.interval_timer = {}
        t2._open_restock_modal = Mock()
        f2 = iter([buy_frame])
        t2.device.screenshot.side_effect = lambda: setattr(t2.device, 'image', next(f2))
        with patch('module.base.timer.time', side_effect=count(100, 0.6)), \
                patch.object(RESTOCK_OWN_OCR, 'ocr', return_value='52'):
            used2 = t2.use_restock_books(4, reserve_books=50)
        self.assertEqual(used2, 0)
        self.assertEqual(t2._last_restock_owned, 52)
        self.assertNotIn(call(assets.TRADE_RESTOCK_CONFIRM), t2.device.click.call_args_list)

        # 3) Reserve=50, owned=54, want=4 -> spendable=4 >= 4 -> confirms 4, leaves owned=50
        t3 = ResonanceTrade.__new__(ResonanceTrade)
        t3.device = Mock()
        t3.device.image = buy_frame
        t3.interval_timer = {}
        items_frame = load_image(assets.TRADE_ITEMS_MODAL.file) + load_image(assets.TRADE_ITEM_RESTOCK_USE.file)
        f3 = iter([items_frame, restock_frame, restock_frame, restock_frame, restock_frame, buy_frame, buy_frame])
        t3.device.screenshot.side_effect = lambda: setattr(t3.device, 'image', next(f3))
        with patch('module.base.timer.time', side_effect=count(100, 0.6)), \
                patch.object(RESTOCK_OWN_OCR, 'ocr', return_value='54'), \
                patch.object(RESTOCK_QTY_OCR, 'ocr', side_effect=['1/10', '2/10', '3/10', '4/10']):
            used3 = t3.use_restock_books(4, reserve_books=50)
        self.assertEqual(used3, 4)
        self.assertEqual(t3._last_restock_owned, 50)
        self.assertIn(call(assets.TRADE_RESTOCK_CONFIRM), t3.device.click.call_args_list)

    def test_private_warehouse_assets_and_withdraw(self):
        from module.resonance import assets
        from module.resonance.trade import OFFSET, ResonanceTrade, _find_warehouse_occupied_slot

        hub_img = load_image(FIXTURES / 'trade_shots' / 'exchange_hub_warehouse.png')
        wh_img = load_image(FIXTURES / 'trade_shots' / 'exchange_private_warehouse.png')
        self.assertTrue(assets.TRADE_HUB_WAREHOUSE.match(hub_img, offset=OFFSET))
        self.assertFalse(assets.TRADE_HUB_WAREHOUSE.match(wh_img, offset=OFFSET))
        self.assertTrue(assets.TRADE_WAREHOUSE_CHECK.match(wh_img, offset=OFFSET))
        self.assertFalse(assets.TRADE_WAREHOUSE_CHECK.match(hub_img, offset=OFFSET))
        self.assertFalse(assets.TRADE_WAREHOUSE_CHECK.match(load_image(FIXTURES / 'trade_hub.png'), offset=OFFSET))

        slot = _find_warehouse_occupied_slot(wh_img)
        self.assertIsNotNone(slot)
        self.assertEqual(slot[:2], (0, 0))
        empty_wh = wh_img.copy()
        empty_wh[144:235, 887:980] = empty_wh[260:351, 990:1083]
        self.assertIsNone(_find_warehouse_occupied_slot(empty_wh))

        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = Mock()
        task.device.image = wh_img.copy()
        task.interval_timer = {}
        task.enter_exchange = Mock()
        task.wait_until_still = Mock()
        self.assertEqual(task.read_warehouse_capacity(), (475, 500))

        # 1) Moving slot (0, 0) clears the pane and reports 1 click
        task.device.click.side_effect = lambda btn: setattr(task.device, 'image', empty_wh)
        with patch('module.base.timer.time', side_effect=count(10, 0.5)), \
                patch.object(task, 'read_warehouse_capacity', side_effect=[(475, 500), (475, 500), (0, 500), (0, 500)]):
            moved = task.withdraw_private_warehouse(city_name='修格里城')
        self.assertEqual(moved, 1)
        self.assertEqual(task.device.click.call_args_list[-1][0][0].name, 'TRADE_WAREHOUSE_ITEM_0_0')

        # 2) Unchanged pane (train cargo full) breaks cleanly with 0 moves
        task2 = ResonanceTrade.__new__(ResonanceTrade)
        task2.device = Mock()
        task2.device.image = wh_img.copy()
        task2.interval_timer = {}
        task2.enter_exchange = Mock()
        task2.wait_until_still = Mock()
        with patch('module.base.timer.time', side_effect=count(10, 0.5)), \
                patch.object(task2, 'read_warehouse_capacity', return_value=(475, 500)):
            self.assertEqual(task2.withdraw_private_warehouse(city_name='修格里城'), 0)
        self.assertEqual(task2.device.click.call_count, 1)

        # 3) Empty warehouse OCR '0/' (truncated denom) returns (0, 0) and exits with 0 clicks
        task3 = ResonanceTrade.__new__(ResonanceTrade)
        task3.device = Mock()
        task3.device.image = wh_img.copy()
        task3.enter_exchange = Mock()
        with patch('module.resonance.trade.WAREHOUSE_CAP_OCR.ocr', return_value='0/'):
            self.assertEqual(task3.read_warehouse_capacity(), (0, 0))
            self.assertEqual(task3.withdraw_private_warehouse(city_name='岚心城'), 0)
        task3.device.click.assert_not_called()

    def test_restock_own_ocr_config_and_prefixed_parsing(self):
        from PIL import Image, ImageDraw, ImageFont
        from module.resonance import assets
        from module.resonance.trade import RESTOCK_OWN_OCR, RESTOCK_QTY_OCR, ResonanceTrade
        from module.resonance.trade_parse import parse_restock_owned_text

        self.assertTrue(RESTOCK_OWN_OCR.use_preprocess)
        self.assertIsNone(RESTOCK_OWN_OCR.alphabet)

        expected_cases = [
            ('282', 282),
            ('0', 0),
            ('拥有282', 282),
            ('持有: 282', 282),
            ('×282', 282),
            ('8 282', 282),
            ('', None),
            ('拥有', None),
        ]
        for raw, expected in expected_cases:
            self.assertEqual(parse_restock_owned_text(raw), expected, msg=raw)

        buy_frame = load_image(assets.TRADE_BUY_CHECK.file) + load_image(assets.TRADE_USE_ITEM.file)
        items_frame = load_image(assets.TRADE_ITEMS_MODAL.file) + load_image(assets.TRADE_ITEM_RESTOCK_USE.file)
        restock_frame = (
            load_image(assets.TRADE_RESTOCK_MODAL.file)
            + load_image(assets.TRADE_RESTOCK_PLUS.file)
            + load_image(assets.TRADE_RESTOCK_CONFIRM.file)
            + load_image(assets.TRADE_RESTOCK_CANCEL.file)
        )
        for prefix_text in ('拥有 282', '×282'):
            task = ResonanceTrade.__new__(ResonanceTrade)
            task.device = Mock()
            task.device.image = buy_frame
            task.interval_timer = {}
            frames = iter([items_frame, restock_frame, restock_frame, buy_frame, buy_frame])
            task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
            with patch('module.base.timer.time', side_effect=count(100, 0.6)), \
                    patch.object(RESTOCK_OWN_OCR, 'ocr', return_value=prefix_text), \
                    patch.object(RESTOCK_QTY_OCR, 'ocr', side_effect=['1/10', '2/10']):
                used = task.use_restock_books(2)
            self.assertEqual(used, 2)
            self.assertEqual(task._last_restock_owned, 280)

        font_path = r'C:\Windows\Fonts\msyh.ttc'
        font = ImageFont.truetype(font_path, size=18)

        def make_crop(text, with_icon=False):
            img = Image.new('RGB', (110, 30), (25, 28, 34))
            draw = ImageDraw.Draw(img)
            if with_icon:
                draw.rectangle([4, 2, 46, 28], fill=(160, 110, 45))
                draw.rectangle([10, 6, 40, 24], outline=(230, 190, 90), width=2)
                draw.text((52, 4), text, font=font, fill=(245, 245, 245))
            else:
                draw.text((10, 4), text, font=font, fill=(245, 245, 245))
            return np.array(img)

        full_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        for label, crop_img in (
            ('282', make_crop('282')),
            ('×282', make_crop('×282')),
            ('拥有 282', make_crop('拥有 282')),
            ('icon+282', make_crop('282', with_icon=True)),
        ):
            full_img[305:335, 585:695] = crop_img
            text = RESTOCK_OWN_OCR.ocr(full_img)
            self.assertEqual(parse_restock_owned_text(text), 282, msg=f'{label} -> {text!r}')

    def test_channel_leg_tops_up_remaining_seats_with_leaflets(self):
        from module.resonance.passenger import ResonancePassenger

        task = ResonancePassenger.__new__(ResonancePassenger)
        task.ui_ensure = Mock()
        task.ui_goto_main = Mock()
        journal = {'leg': 0, 'target': '岚心城'}

        def send_ad(mode, target, state):
            self.assertEqual((mode, target), ('channel', '岚心城'))
            state['ad_done'] = True
            return True

        task.passenger_ad = Mock(side_effect=send_ad)
        task.passenger_leaflets = Mock(side_effect=[False, True])

        self.assertTrue(task.recruit_passengers(journal))
        task.passenger_ad.assert_called_once_with('channel', '岚心城', journal)
        self.assertEqual(task.passenger_leaflets.call_count, 2)
        task.passenger_leaflets.assert_called_with('岚心城', journal)
        task.ui_goto_main.assert_called_once()

    def test_wulinyuan_locked_hub_buy_scan_and_passenger_stations(self):
        from module.resonance import assets
        from module.resonance.passenger import STATIONS
        from module.resonance.trade import (
            GOODS_NAME_OCR, ResonanceTrade, find_buy_card_slots, is_trade_hub_row_locked,
            scan_visible_buy_lock_status,
        )
        from module.resonance.trade_parse import match_buy_target

        # 1) Passenger station list has unique 武林源 entry and unique 1-char buy target matching works
        self.assertEqual(STATIONS.count('武林源'), 1)
        self.assertEqual(match_buy_target('枕白菊', {'杭白菊', '笋干', '明前龙井'}), '杭白菊')

        # 2) Locked vs unlocked trade hub detection & withdraw_private_warehouse skip
        hub = load_image(assets.TRADE_HUB_CHECK.file)
        ix1, iy1, ix2, iy2 = assets.TRADE_HUB_INVEST.area
        wx1, wy1, wx2, wy2 = assets.TRADE_HUB_WAREHOUSE.area
        bx1, by1, bx2, by2 = assets.TRADE_HUB_BUY.area
        hub[by1:by2, bx1:bx2] = 233
        hub[iy1:iy2, ix1:ix2] = 152
        hub[iy1 + 10:iy2 - 10, 925:1125] = 107
        hub[wy1:wy2, wx1:wx2] = 152
        hub[wy1 + 10:wy2 - 10, 925:1125] = 107

        self.assertFalse(is_trade_hub_row_locked(hub, assets.TRADE_HUB_BUY))
        self.assertTrue(is_trade_hub_row_locked(hub, assets.TRADE_HUB_INVEST))
        self.assertTrue(is_trade_hub_row_locked(hub, assets.TRADE_HUB_WAREHOUSE))

        wh_task = ResonanceTrade.__new__(ResonanceTrade)
        wh_task.device = Mock()
        wh_task.device.image = hub
        wh_task.enter_exchange = Mock()
        wh_task.ui_ensure = Mock()
        self.assertEqual(wh_task.withdraw_private_warehouse(city_name='武林源'), 0)
        wh_task.ui_ensure.assert_not_called()

        # 2b) open_trade_hub_page settles fade-in before deciding unlocked vs locked
        from module.resonance.page import page_resonance_trade_warehouse
        fading_wh = load_image(assets.TRADE_HUB_CHECK.file)
        fading_wh[wy1:wy2, wx1:wx2] = 230
        fading_wh[wy1 + 10:wy2 - 10, 925:1125] = 230
        wh_settled_lock = ResonanceTrade.__new__(ResonanceTrade)
        wh_settled_lock.device = Mock(image=fading_wh)
        wh_settled_lock.interval_timer = {}
        wh_settled_lock.ui_additional = Mock(return_value=False)
        lock_seq = iter([fading_wh, hub, hub])
        wh_settled_lock.device.screenshot.side_effect = lambda: setattr(wh_settled_lock.device, 'image', next(lock_seq))
        with patch('module.base.timer.time', side_effect=count(100, 0.4)):
            self.assertFalse(wh_settled_lock.open_trade_hub_page(
                assets.TRADE_HUB_WAREHOUSE, page_resonance_trade_warehouse, '私人仓库',
            ))
        wh_settled_lock.device.click.assert_not_called()

        wh_open = load_image(assets.TRADE_HUB_CHECK.file) + load_image(assets.TRADE_HUB_WAREHOUSE.file)
        wh_open[wy1:wy2, 925:1125] = 230
        wh_page = load_image(assets.TRADE_WAREHOUSE_CHECK.file)
        wh_unlocked = ResonanceTrade.__new__(ResonanceTrade)
        wh_unlocked.device = Mock(image=wh_open)
        wh_unlocked.interval_timer = {}
        wh_unlocked.ui_additional = Mock(return_value=False)
        wh_unlocked.wait_until_still = Mock(return_value=True)
        unlock_seq = iter([wh_open, wh_page, wh_page])
        wh_unlocked.device.screenshot.side_effect = lambda: setattr(wh_unlocked.device, 'image', next(unlock_seq))
        with patch('module.base.timer.time', side_effect=count(100, 0.4)):
            self.assertTrue(wh_unlocked.open_trade_hub_page(
                assets.TRADE_HUB_WAREHOUSE, page_resonance_trade_warehouse, '私人仓库',
            ))
        self.assertEqual([c[0][0].name for c in wh_unlocked.device.click.call_args_list], ['TRADE_HUB_WAREHOUSE'])

        # 3) Buy-card slot detection + lock classification (unlocked cyan, locked dim, sold-out dim)
        buy_shot = np.zeros((720, 1280, 3), dtype=np.uint8)
        buy_shot[135:140, 482:498] = (20, 48, 60)
        for idx, (y0, y1) in enumerate(((145, 258), (264, 377), (384, 497), (503, 616))):
            color = (65, 154, 189) if idx == 0 else (20, 48, 60)
            buy_shot[y0:y1, 482:498] = color
        slots = find_buy_card_slots(buy_shot)
        self.assertEqual(slots, [(145, 258), (264, 377), (384, 497), (503, 616)])
        with patch.object(
            GOODS_NAME_OCR, 'ocr',
            side_effect=[
                ['明前龙井', '龙井茶', '武林丝绸', '枕白菊'],
                ['需要解锁对应投资方案', '本城声望达到2000解锁', '100%'],
            ],
        ):
            status = scan_visible_buy_lock_status(
                buy_shot, city_products=('明前龙井', '龙井茶', '武林丝绸', '杭白菊'),
            )
        self.assertEqual(status, {'明前龙井': True, '龙井茶': False, '武林丝绸': False, '杭白菊': True})

        # 4) buy_plan aborts before spending restock books when a planned good is locked
        bp_task = ResonanceTrade.__new__(ResonanceTrade)
        bp_task.device = Mock()
        bp_task.device.image = buy_shot
        bp_task.enter_exchange = Mock()
        bp_task.ensure_max_mode = Mock()
        bp_task.observe_trade_fatigue = Mock(return_value=(100, 900))
        bp_task.cargo_remaining = Mock(return_value=500)
        bp_task.scroll_buy_list = Mock(return_value=False)
        bp_task.use_restock_books = Mock()
        bp_task._select_buy_targets = Mock()
        with patch('module.resonance.trade.scan_visible_buy_lock_status',
                   return_value={'明前龙井': True, '龙井茶': False}):
            res = bp_task.buy_plan(
                {'restock': 2, 'combinations': [{'name': '龙井茶', 'buy_lot': 40, 'available_lot': 40}]},
                city_products=('明前龙井', '龙井茶'), check_locked_targets=True,
            )
        self.assertFalse(res)
        bp_task.use_restock_books.assert_not_called()
        bp_task._select_buy_targets.assert_not_called()
        self.assertEqual(bp_task._last_buy_unlock_updates, {'明前龙井': True, '龙井茶': False})
