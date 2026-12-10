import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server


FIXTURES = Path(__file__).parent / 'fixtures' / 'resonance' / 'aquarium'


class TestResonanceAquarium(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance import aquarium
        from module.resonance.resonance_ui import ResonanceUI

        self.aquarium = aquarium
        self.ui = ResonanceUI.__new__(ResonanceUI)
        self.ui.device = Mock()
        self.ui.config = SimpleNamespace(config_name='test', ResonanceTrade_BuyFishAtCape=True,
                                         Emulator_ControlMethod='nemu_ipc')
        self.ui.interval_timer = {}
        self.ui.ui_goto_main = Mock()
        self.ui.ui_loading_appear = Mock(return_value=False)
        self.ui.loop = lambda **kwargs: range(4)
        self.ui.wait_until_still = Mock(return_value=True)
        self.ui.ui_additional = self.ui.handle_reward_popup
        clock = patch.object(aquarium, 'Timer')
        timer = clock.start()
        self.addCleanup(clock.stop)
        timer.return_value.start.return_value.reached.return_value = True
        self.frames = {path.stem: load_image(path) for path in FIXTURES.glob('*.png')}

    def test_main_city_hub_and_shop_navigation(self):
        for city in ('city', 'city_day'):
            with self.subTest(city=city):
                self.ui.device.click.reset_mock()
                self.ui.interval_timer.clear()
                self.navigate_from_city(city)

    def navigate_from_city(self, city):
        assets = self.aquarium.assets
        self.ui.device.image = np.maximum(load_image(assets.MAIN_CHECK.file), load_image(assets.MAIN_VISIT_CITY.file))
        next_frame = {
            assets.MAIN_VISIT_CITY.name: self.frames[city],
            assets.AQUARIUM_CITY_ENTRY.name: self.frames['hub'],
            assets.AQUARIUM_BUY_ENTRY.name: self.frames['batch_off'],
        }
        self.ui.device.click.side_effect = lambda button: setattr(self.ui.device, 'image', next_frame[button.name])
        self.assertTrue(self.aquarium._open_aquarium(self.ui))
        self.assertEqual([call[0][0].name for call in self.ui.device.click.call_args_list],
                         [assets.MAIN_VISIT_CITY.name, assets.AQUARIUM_CITY_ENTRY.name, assets.AQUARIUM_BUY_ENTRY.name])

    def test_city_exit_does_not_stop_on_shared_main_icon(self):
        from module.ui.ui import UI

        assets = self.aquarium.assets
        self.ui.device.image = self.frames['city_day']
        self.assertTrue(self.ui.appear(assets.MAIN_CHECK, offset=(5, 5)))
        main = load_image(assets.MAIN_CHECK.file)
        self.ui.device.click.side_effect = lambda _: setattr(self.ui.device, 'image', main)

        UI.ui_goto_main(self.ui)

        self.ui.device.click.assert_called_once_with(assets.DAILY_HOME)
        self.assertIs(self.ui.ui_current, self.aquarium.page_main)

    def test_real_shop_card_states(self):
        for frame, state in (('batch_off', 'available'), ('batch_on', 'available'),
                             ('selected', 'selected'), ('sold_out', 'sold_out')):
            with self.subTest(frame=frame):
                cards = self.aquarium.aquarium_cards(self.frames[frame])
                self.assertEqual(len(cards), 6)
                self.assertEqual(set(cards.values()), {state})
        self.assertFalse(self.aquarium.aquarium_cards(self.frames['reward']))

    def test_card_with_obscured_coin_is_still_available(self):
        frame = self.frames['batch_on'].copy()
        frame[407:428, 1064:1085] = 0
        cards = self.aquarium.aquarium_cards(frame)
        self.assertEqual(len(cards), 6)
        self.assertEqual(cards[1064, 315], 'available')

    def test_top_clipped_card_keeps_its_position_and_state(self):
        for fixture, state in (('selected', 'selected'), ('sold_out', 'sold_out'), ('batch_on', 'available')):
            with self.subTest(state=state):
                source = self.frames[fixture]
                frame = source.copy()
                frame[145:643, 472:1256] = 0
                frame[146:269, 472:1256] = source[185:308, 472:1256]
                cards = self.aquarium.aquarium_cards(frame)
                self.assertEqual(cards, {(670, 109): state, (1064, 109): state})

    def test_scroll_preserves_selection_on_shared_card_clipped_at_top(self):
        source = self.frames['selected']
        before = source.copy()
        before[145:643, 472:1256] = 0
        before[253:413, 472:1256] = source[148:308, 472:1256]
        for fixture, expected in (('selected', True), ('batch_on', None)):
            with self.subTest(fixture=fixture):
                self.ui.device.image = before
                after = source.copy()
                after[145:643, 472:1256] = 0
                after[146:269, 472:1256] = self.frames[fixture][185:308, 472:1256]
                self.ui.device.drag.side_effect = lambda *_, **__: setattr(self.ui.device, 'image', after)
                self.assertIs(self.aquarium._scroll_list(self.ui, -1), expected)

    def replay(self, start=100, sold_out=False, amounts=('1000000', '756000'), complete=True,
               skip_once=False, drop_click=False, delayed_total=False, reward=True):
        """Replay a long list with pixel scrolling, clipped rows and an odd last item."""
        assets = self.aquarium.assets
        self.ui.interval_timer.clear()
        scroll = start
        batch = sold_out
        bought = sold_out
        selected = set()
        events = []
        rows = (0, 1, 2, 1, 0, 2, 1)
        heights = (148, 315, 482)
        stock = {(row, col) for row in range(len(rows)) for col in range(2)} - {(6, 1), (1, 1)}
        bottom = 148 + 6 * 167 + 160 - 642

        def render():
            frame = self.frames['batch_on' if batch else 'batch_off'].copy()
            frame[145:643, 472:1256] = (6, 28, 50)
            for item, template in enumerate(rows):
                y, source_y = 148 + item * 167 - scroll, heights[template]
                top, end = max(y, 145), min(y + 160, 643)
                if top >= end:
                    continue
                for col, x in enumerate((472, 866)):
                    card = (item, col)
                    if card == (6, 1):
                        continue
                    state = 'sold_out' if bought or card not in stock else 'selected' if card in selected else 'batch_on'
                    frame[top:end, x:x + 385] = self.frames[state][
                        source_y + top - y:source_y + end - y, x:x + 385]
                    if card == (1, 0) and top <= y + 92 and y + 113 <= end:
                        frame[y + 92:y + 113, x + 198:x + 219] = 0
            self.ui.device.image = frame

        def drag(start, end, **kwargs):
            nonlocal scroll, skip_once
            self.assertTrue(batch)
            distance = start[1] - end[1]
            events.append('top' if distance < 0 else 'bottom')
            if skip_once and distance > 0:
                skip_once = False
                distance = bottom
                events.append('overscroll')
            scroll = max(0, min(scroll + distance, bottom))
            render()

        def click(button):
            nonlocal batch, bought, drop_click
            if button is assets.AQUARIUM_BATCH_OFF:
                events.append('batch')
                batch = True
            elif button is assets.AQUARIUM_CONFIRM:
                self.assertEqual(selected, stock)
                self.assertEqual(scroll, bottom)
                events.append('confirm')
                if complete:
                    if reward:
                        self.ui.device.image = self.frames['reward']
                        return
                    bought = True
                render()
                return
            elif button is assets.AQUARIUM_REWARD:
                events.append('reward')
                bought = True
            else:
                self.assertTrue(batch)
                _, _, x, y = button.name.split('_')
                row = round((int(y) + scroll - 148) / 167)
                card = (row, int(int(x) > 1000))
                self.assertIn(card, stock)
                self.assertNotIn(card, selected)
                if drop_click:
                    drop_click = False
                    events.append('ignored click')
                    return
                selected.add(card)
                events.append(card)
            render()

        render()
        self.ui.device.drag.side_effect = drag
        self.ui.device.click.side_effect = click
        readings = [('1000000', '0'), amounts, amounts] if delayed_total else None
        with patch.object(self.aquarium.AMOUNTS_OCR, 'ocr', return_value=amounts, side_effect=readings) as ocr:
            success = self.aquarium._buy_all(self.ui)
        return success, events, ocr.call_count

    def test_bulk_then_move_to_top_and_select_downward(self):
        success, events, _ = self.replay()
        self.assertTrue(success)
        self.assertEqual(events[:4], ['batch', 'top', 'top', 'top'])
        self.assertEqual([event for event in events if isinstance(event, tuple)],
                         [(row, col) for row in range(7) for col in range(2) if (row, col) not in {(6, 1), (1, 1)}])
        self.assertLess(events.index('bottom'), events.index((3, 0)))
        self.assertEqual(events.count('bottom'), 7)
        self.assertEqual(events[-2:], ['confirm', 'reward'])

    def test_unverified_drag_restarts_from_top_without_losing_selections(self):
        success, events, _ = self.replay(skip_once=True)
        self.assertTrue(success)
        self.assertEqual(events[events.index('overscroll') + 1], 'top')
        self.assertIn(80, [abs(call[0][0][1] - call[0][1][1]) for call in self.ui.device.drag.call_args_list])
        self.assertEqual(events[-2:], ['confirm', 'reward'])

    def test_retry_reopens_shop_when_viewport_is_still_unstable(self):
        aquarium = self.aquarium
        self.ui.device.image = self.frames['batch_on']
        empty_viewport = self.frames['batch_on'].copy()
        empty_viewport[145:643, 472:1256] = 0
        self.ui.device.drag.side_effect = lambda *args, **kwargs: setattr(self.ui.device, 'image', empty_viewport)
        self.assertIsNone(aquarium._scan_list(self.ui, 144))

        def reopen(_):
            self.ui.device.image = self.frames['sold_out']
            self.ui.device.drag.side_effect = None
            return True

        with patch.object(aquarium, '_open_aquarium', side_effect=reopen) as open_shop:
            self.assertIs(aquarium._scan_list(self.ui, 80, reopen_if_unstable=True), False)
        open_shop.assert_called_once_with(self.ui)

    def test_unconfirmed_card_click_is_retried_on_rescan(self):
        success, events, _ = self.replay(drop_click=True)
        self.assertTrue(success)
        self.assertIn('ignored click', events)
        self.assertEqual(events[-2:], ['confirm', 'reward'])

    def test_waits_for_total_and_verifies_sold_cards_without_reward_popup(self):
        success, events, reads = self.replay(delayed_total=True, reward=False)
        self.assertTrue(success)
        self.assertEqual(reads, 3)
        self.assertEqual(events[-1], 'confirm')

    def test_sold_out_list_is_scanned_without_a_purchase(self):
        success, events, calls = self.replay(sold_out=True)
        self.assertTrue(success)
        self.assertEqual(set(events), {'top', 'bottom'})
        self.assertEqual(calls, 0)

    def test_insufficient_or_unreadable_balance_never_confirms(self):
        for balance in ('755999', ''):
            with self.subTest(balance=balance):
                success, events, _ = self.replay(amounts=(balance, '756000'))
                self.assertFalse(success)
                self.assertNotIn('confirm', events)

    def test_no_sale_confirmation_leaves_visit_incomplete(self):
        success, events, _ = self.replay(complete=False)
        self.assertFalse(success)
        self.assertEqual(events.count('confirm'), 1)

    def test_scroll_with_no_overlap_is_rejected(self):
        self.ui.device.image = self.frames['batch_on']
        frame = self.frames['batch_on'].copy()
        frame[148:642, 472:857] = self.frames['batch_on'][148:642, 866:1251]
        frame[148:642, 866:1251] = self.frames['batch_on'][148:642, 472:857]
        self.ui.device.drag.side_effect = lambda *args, **kwargs: setattr(self.ui.device, 'image', frame)
        self.assertIsNone(self.aquarium._scroll_list(self.ui, -1))

    def test_scroll_detects_when_overlapping_cards_lose_their_selection(self):
        self.ui.device.image = self.frames['selected']
        frame = self.frames['batch_on'].copy()
        frame[145:643, 472:1256] = (6, 28, 50)
        frame[195:521, 472:1256] = self.frames['batch_on'][315:641, 472:1256]
        self.ui.device.drag.side_effect = lambda *args, **kwargs: setattr(self.ui.device, 'image', frame)
        self.assertIsNone(self.aquarium._scroll_list(self.ui, -1))

    def test_scroll_settles_on_cards_even_when_background_changes(self):
        first = self.frames['batch_on']
        second = first.copy()
        second[150:640, 20:160] ^= 180
        self.ui.device.image = first

        def frames(**kwargs):
            for frame in (first, second, first, second):
                self.ui.device.image = frame
                yield frame

        self.ui.loop = frames
        self.ui.wait_until_still.return_value = False
        self.assertIs(self.aquarium._scroll_list(self.ui, 1), False)

    def test_stationary_cards_settle_when_rail_edge_flickers(self):
        first = self.frames['selected']
        second = first.copy()
        second[148:150, 491:494] = 0
        self.assertIn((670, 150), self.aquarium.aquarium_cards(second))
        self.ui.device.image = first

        def frames(**kwargs):
            for frame in (first, second, first, second):
                self.ui.device.image = frame
                yield frame

        self.ui.loop = frames
        self.assertIs(self.aquarium._scroll_list(self.ui, -1), False)

    def test_slow_scroll_does_not_settle_as_rail_jitter(self):
        from module.base.timer import Timer

        def frames(**kwargs):
            for offset in range(6):
                shift = np.roll(self.frames['selected'], offset, axis=0)
                frame = self.frames['selected'].copy()
                frame[145:643, 472:1256] = shift[145:643, 472:1256]
                self.ui.device.image = frame
                yield frame

        self.ui.loop = frames
        times = iter(range(1, 10))
        with patch.object(self.aquarium, 'Timer', Timer), patch('module.base.timer.time', side_effect=lambda: next(times)):
            self.assertIsNone(self.aquarium._stable_cards(self.ui))

    def test_city_option_daily_reset_and_unconfirmed_retry(self):
        aquarium = self.aquarium
        buy = aquarium.maybe_buy_aquarium
        with tempfile.TemporaryDirectory() as folder:
            state_dir = Path(folder)
            with patch.object(aquarium, '_open_aquarium', return_value=True) as opened, \
                    patch.object(aquarium, '_buy_all', side_effect=[False, True, True, True]) as bought, \
                    patch('module.resonance.fatigue.datetime') as clock:
                clock.now.return_value = datetime(2026, 12, 6, 4, 59)
                self.ui.config.ResonanceTrade_BuyFishAtCape = False
                buy(self.ui, aquarium.CAPE_CITY, state_dir)
                self.ui.config.ResonanceTrade_BuyFishAtCape = True
                buy(self.ui, '岚心城', state_dir)
                opened.assert_not_called()
                buy(self.ui, aquarium.CAPE_CITY, state_dir)
                self.assertFalse(list(state_dir.iterdir()))
                buy(self.ui, aquarium.CAPE_CITY, state_dir)
                buy(self.ui, aquarium.CAPE_CITY, state_dir)
                self.assertEqual(bought.call_count, 2)
                clock.now.return_value = datetime(2026, 12, 6, 5)
                buy(self.ui, aquarium.CAPE_CITY, state_dir)
                self.assertEqual(bought.call_count, 3)
                self.ui.config.config_name = 'second'
                buy(self.ui, aquarium.CAPE_CITY, state_dir)
                self.assertEqual(bought.call_count, 4)
