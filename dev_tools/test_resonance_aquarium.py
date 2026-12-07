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
        self.ui.config = SimpleNamespace(config_name='test', ResonanceTrade_BuyFishAtCape=True)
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

    def test_city_hub_and_shop_navigation(self):
        assets = self.aquarium.assets
        self.ui.device.image = np.maximum(load_image(assets.MAIN_CHECK.file), load_image(assets.MAIN_VISIT_CITY.file))
        next_frame = {
            assets.MAIN_VISIT_CITY.name: self.frames['city'],
            assets.AQUARIUM_CITY_ENTRY.name: self.frames['hub'],
            assets.AQUARIUM_BUY_ENTRY.name: self.frames['batch_off'],
        }
        self.ui.device.click.side_effect = lambda button: setattr(self.ui.device, 'image', next_frame[button.name])
        self.assertTrue(self.aquarium._open_aquarium(self.ui))
        self.assertEqual([call[0][0].name for call in self.ui.device.click.call_args_list],
                         [assets.MAIN_VISIT_CITY.name, assets.AQUARIUM_CITY_ENTRY.name, assets.AQUARIUM_BUY_ENTRY.name])

    def test_real_shop_card_states(self):
        for frame, state in (('batch_off', 'available'), ('batch_on', 'available'),
                             ('selected', 'selected'), ('sold_out', 'sold_out')):
            with self.subTest(frame=frame):
                cards = self.aquarium.aquarium_cards(self.frames[frame])
                self.assertEqual(len(cards), 6)
                self.assertEqual(set(cards.values()), {state})
        self.assertFalse(self.aquarium.aquarium_cards(self.frames['reward']))

    def replay(self, start=1, sold_out=False, amounts=('1000000', '756000'), complete=True):
        """Slide real card crops across a synthetic four-row list."""
        assets = self.aquarium.assets
        first_row = start
        batch = sold_out
        bought = sold_out
        selected = set()
        events = []
        rows = (0, 1, 2, 0)
        heights = (148, 315, 481)

        def render():
            frame = self.frames['batch_on' if batch else 'batch_off'].copy()
            for slot, item in enumerate(range(first_row, first_row + 3)):
                y, source_y = heights[slot], heights[rows[item]]
                for col, x in enumerate((472, 866)):
                    state = 'sold_out' if bought else 'selected' if (item, col) in selected else 'batch_on'
                    frame[y:y + 160, x:x + 385] = self.frames[state][source_y:source_y + 160, x:x + 385]
            self.ui.device.image = frame

        def swipe(start, end, **kwargs):
            nonlocal first_row
            self.assertTrue(batch)
            direction = -1 if end[1] > start[1] else 1
            events.append('top' if direction < 0 else 'bottom')
            first_row = max(0, min(first_row + direction, 1))
            render()

        def click(button):
            nonlocal batch, bought
            if button is assets.AQUARIUM_BATCH_OFF:
                events.append('batch')
                batch = True
            elif button is assets.AQUARIUM_CONFIRM:
                self.assertEqual(len(selected), 8)
                events.append('confirm')
                if complete:
                    self.ui.device.image = self.frames['reward']
                return
            elif button is assets.AQUARIUM_REWARD:
                events.append('reward')
                bought = True
            else:
                self.assertTrue(batch)
                _, _, x, y = button.name.split('_')
                row = min(range(3), key=lambda i: abs(int(y) - heights[i] - 92)) + first_row
                card = (row, int(int(x) > 1000))
                self.assertNotIn(card, selected)
                selected.add(card)
                events.append(card)
            render()

        render()
        self.ui.device.swipe.side_effect = swipe
        self.ui.device.click.side_effect = click
        with patch.object(self.aquarium.AMOUNTS_OCR, 'ocr', return_value=amounts) as ocr:
            success = self.aquarium._buy_all(self.ui)
        return success, events, ocr.call_count

    def test_bulk_then_move_to_top_and_select_downward(self):
        success, events, _ = self.replay()
        self.assertTrue(success)
        self.assertEqual(events[:4], ['batch', 'top', 'top', 'top'])
        self.assertEqual([event for event in events if isinstance(event, tuple)],
                         [(row, col) for row in range(4) for col in range(2)])
        self.assertLess(events.index('bottom'), events.index((3, 0)))
        self.assertEqual(events[-2:], ['confirm', 'reward'])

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
        self.ui.device.swipe.side_effect = lambda *args, **kwargs: setattr(self.ui.device, 'image', frame)
        self.assertIsNone(self.aquarium._scroll_list(self.ui, -1))

    def test_scroll_settles_on_cards_even_when_background_changes(self):
        first = self.frames['batch_on']
        second = first.copy()
        second[150:640, 482:523] ^= 180
        self.ui.device.image = first

        def frames(**kwargs):
            for frame in (first, second, first, second):
                self.ui.device.image = frame
                yield frame

        self.ui.loop = frames
        self.ui.wait_until_still.return_value = False
        self.assertIs(self.aquarium._scroll_list(self.ui, 1), False)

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
