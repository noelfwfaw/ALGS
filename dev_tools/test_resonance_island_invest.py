import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
from PIL import Image

from module.config import server


def _load1280(path):
    return np.array(Image.open(path).convert('RGB').resize((1280, 720), Image.LANCZOS))


def _load_card_at_width(path, width=202):
    im = np.array(Image.open(path).convert('RGB'))
    scale = width / float(im.shape[1])
    return cv2.resize(im, (width, int(round(im.shape[0] * scale))), interpolation=cv2.INTER_CUBIC)


def _new_island_task(invest_at_cape=True):
    from module.resonance.island import ResonanceIsland

    task = ResonanceIsland.__new__(ResonanceIsland)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.config = SimpleNamespace(
        config_name='invest_test',
        ResonanceTrade_InvestIslandAtCape=invest_at_cape,
    )
    task.interval_timer = {}
    task.goto_island_hub = Mock()
    task.ui_ensure = Mock()
    task.ui_goto_main = Mock()
    return task


class TestResonanceIslandInvest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_choose_best_invest_card_priority_and_caps(self):
        from module.resonance.island_invest import choose_best_invest_card

        cards = [
            {'index': 0, 'cost': 80000, 'share': 0.0, 'ticket': 0.0, 'tax': 0.2},
            {'index': 1, 'cost': 120000, 'share': 0.0, 'ticket': 20.0, 'tax': 0.0},
            {'index': 2, 'cost': 500000, 'share': 1.2, 'ticket': 50.0, 'tax': 0.5},
        ]
        # 1. Compound card with 分成 > pure 票价 > 税率
        stats = {'share': 13.3, 'tax': -5.0, 'ticket': 640.0}
        self.assertEqual(choose_best_invest_card(cards, stats, gold=1000000)['index'], 2)

        # 2. Compound card with 分成 beats higher pure 票价 card
        mixed = [
            {'index': 0, 'cost': 300000, 'share': 0.0, 'ticket': 80.0, 'tax': 0.0},
            {'index': 1, 'cost': 500000, 'share': 1.0, 'ticket': 20.0, 'tax': 0.0},
        ]
        self.assertEqual(choose_best_invest_card(mixed, stats, gold=1000000)['index'], 1)

        # 3. Maxed 分成 (35%): ignores pure 分成 and compares 票价 > 税率
        max_share_cards = [
            {'index': 0, 'cost': 200000, 'share': 1.5, 'ticket': 0.0, 'tax': 0.0},
            {'index': 1, 'cost': 120000, 'share': 0.0, 'ticket': 20.0, 'tax': 0.0},
            {'index': 2, 'cost': 80000, 'share': 0.0, 'ticket': 0.0, 'tax': 0.5},
        ]
        self.assertEqual(
            choose_best_invest_card(max_share_cards, {'share': 35.0, 'tax': -5.0, 'ticket': 640.0}, 1000000)['index'],
            1,
        )

        # 4. Maxed 分成 (35%) + 票价 (2000): falls back to 税率
        self.assertEqual(
            choose_best_invest_card(max_share_cards, {'share': 35.0, 'tax': -4.5, 'ticket': 2000.0}, 1000000)['index'],
            2,
        )

        # 5. The displayed reduction is -5% at the tax floor.
        self.assertIsNone(
            choose_best_invest_card(max_share_cards, {'share': 35.0, 'tax': -5.0, 'ticket': 2000.0}, 1000000),
        )
        self.assertIsNone(choose_best_invest_card(cards[:1], stats, 1000000))

        # 6. Unaffordable card skipped
        self.assertEqual(choose_best_invest_card(cards, stats, gold=200000)['index'], 1)
        unreadable = dict(cards[2], cost=None)
        self.assertEqual(choose_best_invest_card(cards[:2] + [unreadable], stats, 1000000)['index'], 1)
        self.assertIsNone(choose_best_invest_card(cards, stats, gold=None))

    def test_real_screenshots_ocr_and_assets(self):
        from module.resonance import assets
        from module.resonance.island_invest import (
            INVEST_CN_OCR, choose_best_invest_card, parse_reward_lines, read_invest_cards,
            read_invest_gold, read_invest_remaining, read_invest_stats, split_card_reward_lines,
        )

        tab_path = 'screenshots/resonance/island_invest/invest_tab.jpg'
        suc_path = 'screenshots/resonance/island_invest/invest_success.jpg'
        cmp_path = 'screenshots/resonance/island_invest/card_compound.png'
        if not (os.path.exists(tab_path) and os.path.exists(suc_path) and os.path.exists(cmp_path)):
            self.skipTest('Local island invest screenshots not present')

        img_tab = _load1280(tab_path)
        img_suc = _load1280(suc_path)
        self.assertTrue(assets.ISLAND_INVEST_TAB_CHECK.match(img_tab, offset=(5, 5)))
        self.assertFalse(assets.ISLAND_INVEST_TAB_CHECK.match(img_suc, offset=(5, 5)))
        self.assertTrue(assets.ISLAND_INVEST_SUCCESS.match(img_suc, offset=(5, 5)))
        self.assertFalse(assets.ISLAND_INVEST_SUCCESS.match(img_tab, offset=(5, 5)))

        self.assertEqual(read_invest_remaining(img_tab), 1)
        self.assertEqual(read_invest_gold(img_tab), 519754255)
        stats = read_invest_stats(img_tab)
        self.assertEqual(stats, {'share': 13.3, 'tax': -5.0, 'ticket': 640.0})

        cards = read_invest_cards(img_tab)
        self.assertEqual(len(cards), 3)
        self.assertEqual(cards[0]['cost'], 80000)
        self.assertAlmostEqual(cards[0]['tax'], 0.2)
        self.assertEqual(cards[1]['cost'], 120000)
        self.assertAlmostEqual(cards[1]['ticket'], 20.0)
        self.assertEqual(cards[2]['cost'], 300000)
        self.assertAlmostEqual(cards[2]['ticket'], 50.0)
        self.assertEqual(choose_best_invest_card(cards, stats, gold=519754255)['index'], 2)

        # Compound card image verification
        card_cmp = _load_card_at_width(cmp_path, 202)
        h = card_cmp.shape[0]
        roi = card_cmp[int(h * 0.60):int(h * 0.84), :]
        spans = split_card_reward_lines(roi)
        crops = [cv2.resize(roi[y1:y2, :], (roi.shape[1] * 2, (y2 - y1) * 2), interpolation=cv2.INTER_CUBIC)
                 for y1, y2 in spans]
        lines = INVEST_CN_OCR.ocr(crops, direct_ocr=True)
        share, ticket, tax = parse_reward_lines(lines)
        self.assertAlmostEqual(share, 1.2)
        self.assertAlmostEqual(ticket, 50.0)
        self.assertAlmostEqual(tax, 0.5)

    def test_run_island_invest_state_machine(self):
        from module.resonance import assets
        from module.resonance.island_invest import run_island_invest

        rev = np.zeros((720, 1280, 3), dtype=np.uint8)
        for btn in (assets.ISLAND_REVENUE_CHECK,):
            x1, y1, x2, y2 = btn.area
            rev[y1:y2, x1:x2] = 255
        # Use patch on appear + OCR helpers so state transitions are deterministic.
        task = _new_island_task()
        frames = iter(['rev', 'tab', 'suc', 'tab_done'])
        state = {'frame': next(frames)}

        def next_shot():
            state['frame'] = next(frames)

        task.device.screenshot.side_effect = next_shot
        task.appear = Mock(side_effect=lambda btn, **kw: (
            (state['frame'] == 'rev' and btn is assets.ISLAND_REVENUE_CHECK)
            or (state['frame'] in ('tab', 'tab_done') and btn is assets.ISLAND_INVEST_TAB_CHECK)
            or (state['frame'] == 'suc' and btn is assets.ISLAND_INVEST_SUCCESS)
        ))

        cards = [
            {'index': 0, 'cost': 80000, 'share': 0.0, 'ticket': 0.0, 'tax': 0.2},
            {'index': 1, 'cost': 120000, 'share': 0.0, 'ticket': 20.0, 'tax': 0.0},
            {'index': 2, 'cost': 300000, 'share': 1.0, 'ticket': 0.0, 'tax': 0.0},
        ]
        with patch('module.resonance.island_invest.read_invest_remaining', side_effect=lambda _im: 0 if state['frame'] == 'tab_done' else 1), \
                patch('module.resonance.island_invest.read_invest_stats', return_value={'share': 13.3, 'tax': -5.0, 'ticket': 640.0}), \
                patch('module.resonance.island_invest.read_invest_gold', return_value=5000000), \
                patch('module.resonance.island_invest.read_invest_cards', return_value=cards), \
                patch('module.resonance.island_invest.Timer') as timer:
            timer.return_value.reached.return_value = True
            self.assertTrue(run_island_invest(task))

        clicked = [getattr(c[0][0], 'name', '') for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['ISLAND_INVEST_TAB_CHECK', 'ISLAND_INVEST_CARD_2', 'ISLAND_INVEST_SUCCESS'])
        task.ui_goto_main.assert_called_once()

    def test_invest_uses_one_click_and_confirms_decrease_without_popup(self):
        from module.resonance import assets
        from module.resonance.island_invest import run_island_invest

        for remaining, frames, expected in ((None, [], False), (3, [3, 3], False), (3, [3, 2], True)):
            with self.subTest(remaining=remaining, frames=frames):
                task = _new_island_task()
                task.appear = Mock(side_effect=lambda button, **kwargs: button is assets.ISLAND_INVEST_TAB_CHECK)
                task.loop = Mock(side_effect=[iter([None]), iter([None] * len(frames))])
                with patch('module.resonance.island_invest.read_invest_remaining',
                           side_effect=[remaining] + frames), \
                     patch('module.resonance.island_invest.read_invest_stats',
                           return_value={'share': 13.3, 'tax': -5.0, 'ticket': 640.0}), \
                     patch('module.resonance.island_invest.read_invest_gold', return_value=500000), \
                     patch('module.resonance.island_invest.read_invest_cards',
                           return_value=[{'index': 0, 'cost': 300000, 'share': 1.0, 'ticket': 0.0, 'tax': 0.0}]):
                    self.assertEqual(run_island_invest(task), expected)
                self.assertEqual(task.device.click.call_count, int(remaining is not None))
                task.ui_goto_main.assert_called_once_with()

    def test_tax_limit_popup_requires_current_compound_gain_and_receipt(self):
        from module.resonance import assets
        from module.resonance.island_invest import run_island_invest

        def frame(*buttons):
            image = np.zeros((720, 1280, 3), dtype=np.uint8)
            for button in buttons:
                button.ensure_template()
                x, y, right, bottom = button.area
                image[y:bottom, x:right] = button.image
            return image

        cancel, confirm = assets.CLARITY_PROMPT_CANCEL, assets.CLARITY_PROMPT_CONFIRM
        tab = frame(assets.ISLAND_INVEST_TAB_CHECK)
        popup = frame(assets.ISLAND_INVEST_TAX_LIMIT, cancel, confirm)
        task = _new_island_task()
        task.device.image = frame(cancel, confirm)
        self.assertFalse(task.handle_island_invest_tax_limit(confirm=True))
        task.device.image = popup
        self.assertTrue(task.ui_additional())
        task.device.click.assert_called_once_with(cancel)

        for tax, share, ticket, left, action, success in (
                (-5, 1.2, 50, 0, confirm, True),
                (-5, 1.2, 50, 1, confirm, False),
                (-4, 0, 0, 1, cancel, False)):
            with self.subTest(tax=tax, left=left):
                task = _new_island_task()
                task.device.image = tab
                def replay(skip_first=True, timeout=None):
                    for image in ([tab] if skip_first else [popup, popup, tab]):
                        task.device.image = image
                        yield image

                task.loop = replay
                card = dict(index=0, cost=500000, share=share, ticket=ticket, tax=0.5)
                stats = dict(share=25.3, tax=tax, ticket=840)
                with patch('module.resonance.island_invest.read_invest_remaining', side_effect=[1, left]), \
                     patch('module.resonance.island_invest.read_invest_stats', return_value=stats), \
                     patch('module.resonance.island_invest.read_invest_gold', return_value=500000), \
                     patch('module.resonance.island_invest.read_invest_cards', return_value=[card]):
                    self.assertEqual(run_island_invest(task), success)
                self.assertEqual([c[0][0].name for c in task.device.click.call_args_list],
                                 ['ISLAND_INVEST_CARD_0', action.name])
                task.ui_goto_main.assert_called_once_with()

    def test_caravan_cape_city_invest_hook(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data

        data = load_columba_data()

        def make_caravan(invest_enabled):
            c = ResonanceCaravan.__new__(ResonanceCaravan)
            c.config = SimpleNamespace(
                config_name='TEST',
                ResonanceTrade_RecycleAtWilderness=False,
                ResonanceTrade_InvestIslandAtCape=invest_enabled,
                ResonanceTrade_AutoInvest=False,
                ResonanceTrade_RestockReserveBooks=0,
            )
            c._cape_island_invested = False
            c._wilderness_dock_cleaned = False
            c._invest_island_at_cape = Mock(return_value=True)
            c.sell_all = Mock(return_value=False)
            c._read_current_fatigue = Mock(return_value=(0, 912))
            c._check_market_gate = Mock(return_value=False)
            return c

        opts = ('profit', 20, 20, False, False, 'none', False, False, False, {}, 'auto', None, False, ('all', False, 30), data)

        # Enabled at 海角城 -> invests once per arrival
        c_on = make_caravan(True)
        c_on._execute_one_leg('海角城', {}, {'roles': {}}, {}, opts)
        c_on._invest_island_at_cape.assert_called_once_with()
        # Same stay in 海角城 -> not repeated
        c_on._execute_one_leg('海角城', {}, {'roles': {}}, {}, opts)
        c_on._invest_island_at_cape.assert_called_once_with()
        # Visiting another city resets flag -> next arrival at 海角城 invests again
        c_on._execute_one_leg('贡露城', {}, {'roles': {}}, {}, opts)
        self.assertFalse(c_on._cape_island_invested)
        c_on._execute_one_leg('海角城', {}, {'roles': {}}, {}, opts)
        self.assertEqual(c_on._invest_island_at_cape.call_count, 2)

        # Disabled -> never invests
        c_off = make_caravan(False)
        c_off._execute_one_leg('海角城', {}, {'roles': {}}, {}, opts)
        c_off._invest_island_at_cape.assert_not_called()
