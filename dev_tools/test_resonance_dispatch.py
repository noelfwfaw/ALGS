import os
import unittest
from itertools import count
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

import numpy as np
from PIL import Image

from module.base.utils import load_image
from module.config import server


def _paste_button(canvas, button, dx=0, dy=0):
    x1, y1, x2, y2 = button.area
    canvas[y1 + dy:y2 + dy, x1 + dx:x2 + dx] = load_image(button.file, button.area)


def _blank_with(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for btn in buttons:
        _paste_button(canvas, btn)
    return canvas


def _make_dispatch_screen(
    cards_state=None, selected_dur='4h', send_ready=False, recall=False, card_order=None, selected_card=None,
):
    from module.resonance import assets
    from module.resonance.dispatch import CARD_XRANGES, DISPATCH_TASK_KEYS, DURATION_BOXES

    frame = _blank_with(assets.DISPATCH_CHECK)
    if cards_state is None:
        cards_state = ['idle'] * 5
    if card_order is None:
        card_order = DISPATCH_TASK_KEYS
    for idx, state in enumerate(cards_state):
        cx1, cx2 = CARD_XRANGES[idx]
        if state == 'idle':
            frame[86:103, cx1 + 20:cx2 - 20] = (89, 142, 251)
        elif state == 'active':
            frame[86:103, cx1 + 20:cx2 - 20] = (253, 193, 34)
        else:
            frame[86:103, cx1 + 20:cx2 - 20] = (140, 140, 140)
        task_key = card_order[idx]
        if task_key:
            tpl = load_image(getattr(assets, f'TEMPLATE_DISPATCH_{task_key.upper()}').file)
            th, tw = tpl.shape[:2]
            frame[128:128 + th, cx1 + 55:cx1 + 55 + tw] = tpl

    if selected_dur in DURATION_BOXES:
        for dur, (x1, y1, x2, y2) in DURATION_BOXES.items():
            if dur == selected_dur:
                frame[y1:y2, x1:x2] = (215, 158, 7)
            else:
                frame[y1:y2, x1:x2] = (85, 136, 235)

    if send_ready:
        _paste_button(frame, assets.DISPATCH_SEND_READY)
        frame[618:658, 925:1055] = np.maximum(frame[618:658, 925:1055], np.array([170, 130, 10], dtype=np.uint8))
    if recall:
        _paste_button(frame, assets.DISPATCH_RECALL)
        frame[605:665, 930:1220] = np.maximum(frame[605:665, 930:1220], np.array([180, 35, 35], dtype=np.uint8))
    if selected_card is not None:
        cx1, cx2 = CARD_XRANGES[selected_card]
        frame[72:82, max(0, cx1 - 6):cx1 + 6] = 255
        frame[72:82, cx2 - 6:cx2 + 6] = 255
        frame[368:378, max(0, cx1 - 6):cx1 + 6] = 255
        frame[368:378, cx2 - 6:cx2 + 6] = 255
    return frame


def _make_crew_drawer(selected_indices=()):
    from module.resonance import assets
    from module.resonance.dispatch import CREW_SLOTS

    frame = _blank_with(assets.DISPATCH_CHECK, assets.DISPATCH_CREW_DRAWER)
    for idx, (_, _, _, (nx1, ny1, nx2, ny2)) in enumerate(CREW_SLOTS):
        if idx in selected_indices:
            frame[ny1:ny2, nx1:nx2] = (110, 155, 226)
        else:
            frame[ny1:ny2, nx1:nx2] = (110, 105, 104)
    return frame


def _new_dispatch_task(task1='patrol', task2='drill', duration='12h'):
    from module.resonance.dispatch import ResonanceDispatch

    task = ResonanceDispatch.__new__(ResonanceDispatch)
    task.device = Mock()
    task.config = Mock()
    task.config.ResonanceDispatch_Task1 = task1
    task.config.ResonanceDispatch_Task2 = task2
    task.config.ResonanceDispatch_Duration = duration
    task.config.ResonanceDispatch_SmartBalance = False
    task.interval_timer = {}
    task.ui_ensure = Mock()
    task.ui_goto_main = Mock()
    return task


class TestResonanceDispatch(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_smart_balance_default_is_off(self):
        import json

        args = json.loads(Path('module/config/argument/args.json').read_text(encoding='utf-8'))
        switch = args['ResonanceDispatch']['ResonanceDispatch']['SmartBalance']
        self.assertEqual(switch['type'], 'checkbox')
        self.assertIs(switch['value'], False)

    @staticmethod
    def _fixture(name):
        return load_image(f'dev_tools/fixtures/resonance/dispatch/{name}.png')

    def test_real_inventory_and_reward_numbers(self):
        from module.resonance import assets
        from module.resonance.dispatch import CARD_XRANGES
        from module.resonance.dispatch_vision import detail_button, material_slot, read_dispatch_report, read_owned_material

        for slot, key, amount in ((0, 'drill', 1481), (1, 'enhance', 4849),
                                  (3, 'collect', 14721), (4, 'materialize', 26714)):
            with self.subTest(key=key):
                image = self._fixture('owned_' + key)
                self.assertTrue(detail_button(key).match(image, offset=(5, 5)))
                self.assertEqual(read_owned_material(image), amount)
                self.assertEqual(material_slot(self._fixture('preview_drill'), key, CARD_XRANGES), slot)
        for fixture in ('report', 'report_drill_enhance'):
            with self.subTest(fixture=fixture):
                image = self._fixture(fixture)
                self.assertTrue(assets.DISPATCH_REPORT.match(image, offset=(5, 5)))
                x1, y1, x2, y2 = assets.DISPATCH_REPORT.button
                self.assertTrue(390 <= x1 < x2 <= 616 and 619 <= y1 < y2 <= 666)
                self.assertEqual(read_dispatch_report(image), {'drill': 5, 'enhance': 5})

    def test_daily_calibration_commits_all_four_once_per_instance_at_five(self):
        from module.resonance.dispatch_stock import DISPATCH_MATERIALS, dispatch_day, load_dispatch_stock

        task = _new_dispatch_task()
        task.config.config_name = 'first'
        task._select_card = Mock(return_value=True)
        task._read_material_detail = Mock(side_effect=[1481, 4849, 14721, None])
        task.device.image = self._fixture('preview_drill')
        task.loop = Mock(side_effect=lambda **_: iter([task.device.image]))
        before = datetime(2026, 12, 6, 20, 59, tzinfo=timezone.utc)
        after = datetime(2026, 12, 6, 21, tzinfo=timezone.utc)
        self.assertEqual(dispatch_day(before), '2026-12-06')
        self.assertEqual(dispatch_day(after), '2026-12-07')
        with TemporaryDirectory() as tmp, patch('module.resonance.dispatch_stock.STOCK_PATH', Path(tmp) / 'stock.json'), \
                patch('module.resonance.dispatch_stock.dispatch_time', return_value=before) as clock, \
                patch('module.resonance.dispatch.dispatch_time', side_effect=lambda: clock()):
            task._calibrate_stock()
            self.assertIsNone(load_dispatch_stock('first'))
            for expected_day in ('2026-12-06', '2026-12-07'):
                task._read_material_detail.reset_mock(side_effect=True)
                task._read_material_detail.side_effect = [1481, 4849, 14721, 26714]
                task._calibrate_stock()
                task._calibrate_stock()
                self.assertEqual(task._read_material_detail.call_args_list, [call(key) for key in DISPATCH_MATERIALS])
                self.assertEqual(load_dispatch_stock('first')['day'], expected_day)
                self.assertIsNone(load_dispatch_stock('second'))
                clock.return_value = after

    def test_material_detail_open_double_read_and_close(self):
        task = _new_dispatch_task()
        for key, amount in (('drill', 1481), ('enhance', 4849), ('collect', 14721), ('materialize', 26714)):
            with self.subTest(key=key), patch('module.resonance.dispatch.Timer.reached', return_value=True):
                preview = self._fixture('preview_' + key)
                modal = self._fixture('owned_' + key)
                task.device.click.reset_mock()
                task.interval_timer.clear()

                def frames(timeout):
                    for frame in ([preview, modal, modal] if timeout == 8 else [modal, preview]):
                        task.device.image = frame
                        yield frame

                task.loop = frames
                self.assertEqual(task._read_material_detail(key), amount)
                self.assertEqual([args[0][0].name for args in task.device.click.call_args_list],
                                 ['DISPATCH_MATERIAL_PREVIEW', 'DISPATCH_DETAIL_' + key.upper()])

    def test_smart_uses_current_stock_and_duration(self):
        from module.resonance.dispatch_stock import dispatch_day

        task = _new_dispatch_task(task1='patrol', task2='none', duration='20h')
        task.config.ResonanceDispatch_SmartBalance = True
        stock = dict(drill=2, enhance=19, collect=3, materialize=14)
        record = dict(day=dispatch_day(), stock=stock)
        task.claim_completed_and_scan = Mock(side_effect=lambda: (stock.update(drill=7) or []))
        task.dispatch_task = Mock(return_value=1200)
        task.device.image = self._fixture('preview_drill')
        with patch('module.resonance.dispatch.load_dispatch_stock', return_value=record), \
                patch('module.resonance.dispatch.parse_team_count', return_value=(0, 2)), \
                patch('module.resonance.dispatch.find_idle_task_slot', return_value=1):
            task.run()
        self.assertEqual(task.dispatch_task.call_args_list, [call('collect', '20h'), call('drill', '20h')])
        task.config.task_delay.assert_called_once_with(minute=1201)

    def test_claim_reads_receipt_before_dismissal_and_commits_once(self):
        from module.exception import TaskFailed
        from module.resonance.dispatch import CARD_XRANGES
        from module.resonance.dispatch_stock import dispatch_day, load_dispatch_stock, save_dispatch_stock

        for outcome in ('matched', 'mismatch', 'shared_popup_only'):
            task = _new_dispatch_task()
            task.config.config_name = 'claim'
            task._select_card = Mock(return_value=True)
            before = self._fixture('preview_drill')
            after = before.copy()
            for slot in range(2 if outcome == 'matched' else 1):
                x1, x2 = CARD_XRANGES[slot]
                after[86:103, x1 + 20:x2 - 20] = (56, 128, 255)
            modal = self._fixture('report_drill_enhance')
            task.device.image = before
            initial = dict(drill=2, enhance=3, collect=4, materialize=5)
            task._dispatch_stock = dict(day=dispatch_day(), stock=initial)
            replay = [before, after, modal, modal, np.zeros_like(before), after]
            if outcome == 'shared_popup_only':
                replay = [before, self._fixture('shared_reward'), after]
            stream = iter(replay)

            def frames(timeout):
                if timeout == 2:
                    yield task.device.image
                for frame in stream:
                    task.device.image = frame
                    yield frame

            task.loop = frames
            with self.subTest(outcome=outcome), TemporaryDirectory() as tmp, \
                    patch('module.resonance.dispatch_stock.STOCK_PATH', Path(tmp) / 'stock.json'), \
                    patch('module.resonance.dispatch.Timer.reached', return_value=True):
                self.assertTrue(save_dispatch_stock('claim', None, task._dispatch_stock))
                if outcome == 'shared_popup_only':
                    with self.assertRaises(TaskFailed):
                        task._inspect_and_claim_card(0)
                    task.config.task_delay.assert_called_once_with(minute=5)
                else:
                    self.assertEqual(task._inspect_and_claim_card(0), ('claimed', None))
                clicked = [args[0][0].name for args in task.device.click.call_args_list]
                self.assertEqual(clicked[0], 'DISPATCH_CLAIM')
                self.assertEqual(len(clicked), 2)
                if outcome != 'shared_popup_only':
                    self.assertEqual(clicked[1], 'DISPATCH_REPORT')
                record = load_dispatch_stock('claim')
                self.assertEqual(record['stock'], dict(initial, drill=7, enhance=8) if outcome == 'matched' else initial)
                self.assertIs(record['uncertain'], outcome != 'matched')

    def test_dispatch_assets_and_helpers_on_real_screenshots(self):
        from module.resonance import assets
        from module.resonance.dispatch import (
            CREW_SLOTS, classify_card_state, is_duration_selected, is_portrait_selected, is_recall_red_visible,
            is_send_yellow_visible, parse_card_remaining_minutes, parse_team_count,
        )

        base = 'screenshots/resonance/replays/'
        files = {
            'term': base + 'MuMu-20261126-000931-316.png',
            'disp0': base + 'MuMu-20261125-233828-187.png',
            'crew0': base + 'MuMu-20261125-233855-221.png',
            'crew5': base + 'MuMu-20261126-004148-796.png',
            'ready5': base + 'MuMu-20261126-004156-542.png',
            'run1': base + 'MuMu-20261126-004234-814.png',
        }
        if not all(os.path.exists(p) for p in files.values()):
            return

        imgs = {k: np.array(Image.open(p).convert('RGB')) for k, p in files.items()}
        self.assertTrue(assets.TERMINAL_DISPATCH_ENTRY.match(imgs['term'], offset=(5, 5)))
        for k in ('disp0', 'crew0', 'crew5', 'ready5', 'run1'):
            self.assertTrue(assets.DISPATCH_CHECK.match(imgs[k], offset=(5, 5)))

        self.assertTrue(assets.DISPATCH_CREW_DRAWER.match(imgs['crew0'], offset=(5, 5)))
        self.assertTrue(assets.DISPATCH_CREW_DRAWER.match(imgs['crew5'], offset=(5, 5)))
        self.assertFalse(assets.DISPATCH_CREW_DRAWER.match(imgs['ready5'], offset=(5, 5)))

        self.assertFalse(is_send_yellow_visible(imgs['disp0']))
        self.assertTrue(is_send_yellow_visible(imgs['ready5']))
        self.assertTrue(assets.DISPATCH_SEND_READY.match(imgs['ready5'], offset=(5, 5)))

        self.assertTrue(assets.DISPATCH_RECALL.match(imgs['run1'], offset=(5, 5)))
        self.assertTrue(is_recall_red_visible(imgs['run1']))
        self.assertFalse(is_recall_red_visible(imgs['ready5']))

        for idx in range(5):
            self.assertEqual(classify_card_state(imgs['disp0'], idx), 'idle')
        self.assertEqual(classify_card_state(imgs['run1'], 0), 'active')
        self.assertEqual(classify_card_state(imgs['run1'], 1), 'idle')

        self.assertTrue(is_duration_selected(imgs['disp0'], '4h'))
        self.assertFalse(is_duration_selected(imgs['disp0'], '12h'))

        for idx in range(5):
            self.assertTrue(is_portrait_selected(imgs['crew5'], CREW_SLOTS[idx][3]))
            self.assertFalse(is_portrait_selected(imgs['crew5'], CREW_SLOTS[idx + 5][3]))

        self.assertEqual(parse_team_count(imgs['disp0']), (0, 2))
        self.assertEqual(parse_team_count(imgs['run1']), (1, 2))
        self.assertIn(parse_card_remaining_minutes(imgs['run1'], 0), (239, 240))
        report_path = base + 'MuMu-20261126-141011-186.png'
        if os.path.exists(report_path):
            report_img = np.array(Image.open(report_path).convert('RGB'))
            self.assertTrue(assets.DISPATCH_REPORT.match(report_img, offset=(5, 5)))
            self.assertFalse(assets.DISPATCH_CHECK.match(report_img, offset=(5, 5)))
        for k, img in imgs.items():
            self.assertFalse(assets.DISPATCH_REPORT.match(img, offset=(5, 5)), k)

    def test_dispatch_page_graph_links(self):
        from module.resonance.assets import DAILY_HOME, MAIN_TERMINAL, OP_BACK, TERMINAL_DISPATCH_ENTRY
        from module.resonance.page import page_main, page_resonance_dispatch, page_resonance_terminal

        self.assertIs(page_main.links[page_resonance_terminal], MAIN_TERMINAL)
        self.assertIs(page_resonance_terminal.links[page_resonance_dispatch], TERMINAL_DISPATCH_ENTRY)
        self.assertIs(page_resonance_dispatch.links[page_main], DAILY_HOME)
        self.assertIs(page_resonance_dispatch.links[page_resonance_terminal], OP_BACK)

    def test_dispatch_run_sends_two_squads_and_skips_busy_portraits(self):
        from module.resonance.page import page_resonance_dispatch

        disp_idle_4h = _make_dispatch_screen(['idle'] * 5, selected_dur='4h', selected_card=None)
        disp_idle_12h = _make_dispatch_screen(['idle'] * 5, selected_dur='12h', selected_card=0)
        drawer_open = _make_crew_drawer(())
        drawer_row0_done = _make_crew_drawer(set(range(5)))
        disp_ready_1 = _make_dispatch_screen(['idle'] * 5, selected_dur='12h', send_ready=True, selected_card=0)
        disp_after_1 = _make_dispatch_screen(['active', 'idle', 'idle', 'idle', 'idle'], selected_dur='4h', selected_card=0)
        disp_after_1_12h = _make_dispatch_screen(
            ['active', 'idle', 'idle', 'idle', 'idle'], selected_dur='12h', selected_card=1,
        )
        # Team 2: Row 0 members are busy (stay unselected), so fallback picks Row 1 (indices 5..9)
        drawer_row1_done = _make_crew_drawer(set(range(5, 10)))
        disp_ready_2 = _make_dispatch_screen(
            ['active', 'idle', 'idle', 'idle', 'idle'], selected_dur='12h', send_ready=True, selected_card=1,
        )
        disp_after_2 = _make_dispatch_screen(['active', 'active', 'idle', 'idle', 'idle'], selected_dur='4h', selected_card=1)

        task = _new_dispatch_task(task1='patrol', task2='drill', duration='12h')
        task.device.image = disp_idle_4h

        frames = iter([
            # Team 1 (patrol): select card 0 -> 12h -> open drawer -> Row 0 -> 1 screenshot -> close -> send
            _make_dispatch_screen(['idle'] * 5, selected_dur='4h', selected_card=0),
            disp_idle_12h,
            drawer_open,
            drawer_row0_done,
            disp_ready_1,
            disp_after_1,
            # Team 2 (drill): select card 1 -> 12h -> open drawer -> Row 0 stays 0 -> Row 1 -> close -> send
            _make_dispatch_screen(['active', 'idle', 'idle', 'idle', 'idle'], selected_dur='4h', selected_card=1),
            disp_after_1_12h,
            drawer_open,
            drawer_open,
            drawer_row1_done,
            disp_ready_2,
            disp_after_2,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.resonance.dispatch.parse_team_count', return_value=(0, 2)), \
             patch('module.base.timer.time', side_effect=count(100, 3.0)):
            task.run()

        task.ui_ensure.assert_called_once_with(page_resonance_dispatch, skip_first_screenshot=False)
        task.device.swipe.assert_not_called()
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(
            clicked,
            [
                'DISPATCH_CARD_0', 'DISPATCH_DUR_12h', 'DISPATCH_PLUS_0',
                'DISPATCH_CREW_0_0', 'DISPATCH_CREW_0_1', 'DISPATCH_CREW_0_2', 'DISPATCH_CREW_0_3', 'DISPATCH_CREW_0_4',
                'DISPATCH_CREW_DRAWER', 'DISPATCH_SEND_READY',
                'DISPATCH_CARD_1', 'DISPATCH_DUR_12h', 'DISPATCH_PLUS_0',
                'DISPATCH_CREW_0_0', 'DISPATCH_CREW_0_1', 'DISPATCH_CREW_0_2', 'DISPATCH_CREW_0_3', 'DISPATCH_CREW_0_4',
                'DISPATCH_CREW_1_0', 'DISPATCH_CREW_1_1', 'DISPATCH_CREW_1_2', 'DISPATCH_CREW_1_3', 'DISPATCH_CREW_1_4',
                'DISPATCH_CREW_DRAWER', 'DISPATCH_SEND_READY',
            ],
        )
        task.ui_goto_main.assert_called_once()
        task.config.task_delay.assert_called_once_with(minute=721)

    def test_dispatch_claims_completed_and_tracks_running_without_recall(self):
        disp_running = _make_dispatch_screen(
            ['active', 'other', 'idle', 'idle', 'idle'], selected_dur=None, recall=False, selected_card=None,
        )
        disp_card0_running = _make_dispatch_screen(
            ['active', 'other', 'idle', 'idle', 'idle'], selected_dur=None, recall=True, selected_card=0,
        )
        disp_card1_done = _make_dispatch_screen(
            ['active', 'other', 'idle', 'idle', 'idle'], selected_dur=None, recall=False, selected_card=1,
        )
        report_popup = self._fixture('report_drill_enhance')
        disp_after_claim = _make_dispatch_screen(
            ['active', 'idle', 'idle', 'idle', 'idle'], selected_dur='4h', recall=False, selected_card=1,
        )
        disp_card0_after_claim = _make_dispatch_screen(
            ['active', 'idle', 'idle', 'idle', 'idle'], selected_dur=None, recall=True, selected_card=0,
        )

        task = _new_dispatch_task(task1='patrol', task2='none', duration='12h')
        task.device.image = disp_running

        frames = iter([
            # Inspect card 0 (running) -> click card 0 -> sees recall
            disp_card0_running,
            # Inspect card 1 (completed, no recall, no duration highlight) -> click card 1 -> click claim -> reward -> back
            disp_card1_done,
            report_popup,
            disp_after_claim,
            # Rescan remaining running card 0 after card order settles
            disp_card0_after_claim,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.resonance.dispatch.parse_card_remaining_minutes', return_value=145), \
             patch('module.resonance.dispatch.parse_team_count', return_value=(1, 1)), \
             patch('module.base.timer.time', side_effect=count(100, 3.0)):
            task.run()

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(
            clicked,
            ['DISPATCH_CARD_0', 'DISPATCH_CARD_1', 'DISPATCH_CLAIM', 'DISPATCH_REPORT', 'DISPATCH_CARD_0'],
        )
        self.assertNotIn('DISPATCH_RECALL', clicked)
        task.ui_goto_main.assert_called_once()
        task.config.task_delay.assert_called_once_with(minute=146)

    def test_dispatch_enable_checkbox_visible_in_webui_and_args(self):
        import json

        with open('assets/gui/css/alas.css', encoding='utf-8') as f:
            css = f.read()
        self.assertNotIn('[id*="ch_S"]', css)
        with open('module/config/argument/args.json', encoding='utf-8') as f:
            args = json.load(f)
        self.assertEqual(args['ResonanceDispatch']['Scheduler']['Enable']['type'], 'checkbox')

    def test_shifted_cards_find_idle_task_slot_on_real_screenshot(self):
        from module.resonance.dispatch import count_active_cards, find_idle_task_slot

        shot = 'screenshots/resonance/replays/media_1795626695383_c6049b53.jpg'
        if not os.path.exists(shot):
            return
        im = np.array(Image.open(shot).convert('RGB').resize((1280, 720), Image.BILINEAR))
        self.assertEqual(count_active_cards(im), 1)
        self.assertIsNone(find_idle_task_slot(im, 'enhance'))
        self.assertEqual(find_idle_task_slot(im, 'patrol'), 1)
        self.assertEqual(find_idle_task_slot(im, 'drill'), 2)
        self.assertEqual(find_idle_task_slot(im, 'collect'), 3)
        self.assertEqual(find_idle_task_slot(im, 'materialize'), 4)

    def test_dispatch_handles_card_reordering_between_two_squads(self):
        from module.resonance.page import page_resonance_dispatch

        order_initial = ('patrol', 'drill', 'collect', 'materialize', 'enhance')
        # After dispatching enhance (originally slot 4), enhance jumps to slot 0 and drill shifts to slot 2
        order_shifted = ('enhance', 'patrol', 'drill', 'collect', 'materialize')

        disp_init_4h = _make_dispatch_screen(['idle'] * 5, selected_dur='4h', card_order=order_initial, selected_card=0)
        disp_init_20h = _make_dispatch_screen(['idle'] * 5, selected_dur='20h', card_order=order_initial, selected_card=4)
        drawer_open = _make_crew_drawer(())
        drawer_row0 = _make_crew_drawer(set(range(5)))
        disp_ready_1 = _make_dispatch_screen(
            ['idle'] * 5, selected_dur='20h', send_ready=True, card_order=order_initial, selected_card=4,
        )

        disp_after_1 = _make_dispatch_screen(
            ['active', 'idle', 'idle', 'idle', 'idle'], selected_dur='4h', card_order=order_shifted, selected_card=0,
        )
        disp_after_1_20h = _make_dispatch_screen(
            ['active', 'idle', 'idle', 'idle', 'idle'], selected_dur='20h', card_order=order_shifted, selected_card=2,
        )
        drawer_row1 = _make_crew_drawer(set(range(5, 10)))
        disp_ready_2 = _make_dispatch_screen(
            ['active', 'idle', 'idle', 'idle', 'idle'], selected_dur='20h', send_ready=True, card_order=order_shifted, selected_card=2,
        )
        disp_after_2 = _make_dispatch_screen(
            ['active', 'idle', 'active', 'idle', 'idle'], selected_dur='4h',
            card_order=('enhance', 'patrol', 'drill', 'collect', 'materialize'), selected_card=2,
        )

        task = _new_dispatch_task(task1='enhance', task2='drill', duration='20h')
        task.device.image = disp_init_4h

        frames = iter([
            # Team 1 (enhance -> slot 4): select card 4 -> 20h -> crew -> send
            disp_init_4h,
            disp_init_20h,
            drawer_open,
            drawer_row0,
            disp_ready_1,
            disp_after_1,
            # Team 2 (drill shifted to slot 2): select card 2 -> 20h -> crew -> send
            disp_after_1,
            disp_after_1_20h,
            drawer_open,
            drawer_open,
            drawer_row1,
            disp_ready_2,
            disp_after_2,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.resonance.dispatch.parse_team_count', return_value=(0, 2)), \
             patch('module.base.timer.time', side_effect=count(100, 3.0)):
            task.run()

        task.ui_ensure.assert_called_once_with(page_resonance_dispatch, skip_first_screenshot=False)
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertIn('DISPATCH_CARD_4', clicked)
        self.assertIn('DISPATCH_CARD_2', clicked)
        self.assertNotIn('DISPATCH_CARD_1', clicked)
        task.ui_goto_main.assert_called_once()
        task.config.task_delay.assert_called_once_with(minute=1201)

    def test_dispatch_report_modal_dismissed_in_ui_additional_and_claim(self):
        from module.resonance import assets

        report_popup = _blank_with(assets.DISPATCH_REPORT)
        task1 = _new_dispatch_task()
        task1.device.image = report_popup
        self.assertTrue(task1.ui_additional())
        clicked1 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task1.device.click.call_args_list]
        self.assertEqual(clicked1, ['DISPATCH_REPORT'])

        disp_running = _make_dispatch_screen(
            ['active', 'other', 'idle', 'idle', 'idle'], selected_dur=None, recall=False, selected_card=0,
        )
        disp_card1_done = _make_dispatch_screen(
            ['active', 'other', 'idle', 'idle', 'idle'], selected_dur=None, recall=False, selected_card=1,
        )
        disp_after_claim = _make_dispatch_screen(
            ['active', 'idle', 'idle', 'idle', 'idle'], selected_dur='4h', recall=False, selected_card=1,
        )
        task2 = _new_dispatch_task()
        task2.device.image = disp_running
        frames = iter([disp_card1_done, report_popup, disp_after_claim])
        task2.device.screenshot.side_effect = lambda: setattr(task2.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            status, mins = task2._inspect_and_claim_card(1)
        self.assertEqual((status, mins), ('claimed', None))
        clicked2 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task2.device.click.call_args_list]
        self.assertEqual(clicked2, ['DISPATCH_CARD_1', 'DISPATCH_CLAIM', 'DISPATCH_REPORT'])

    def test_is_card_selected_on_real_dispatch_screenshots(self):
        from module.resonance.dispatch import is_card_selected

        paths = (
            'screenshots/resonance/dispatch_wrong_task_20261205.png',
            'screenshots/resonance/replays/MuMu-20261126-004156-542.png',
            'screenshots/resonance/replays/MuMu-20261126-004234-814.png',
        )
        present = [p for p in paths if os.path.exists(p)]
        if not present:
            self.skipTest('Local dispatch screenshots not present')

        for path in present:
            with self.subTest(path=path):
                img = load_image(path)
                self.assertTrue(is_card_selected(img, 0))
                for idx in range(1, 5):
                    self.assertFalse(is_card_selected(img, idx))

    def test_late_dispatch_report_after_idle_header_and_interrupted_select_card(self):
        from module.resonance import assets

        # 1. Claiming slot 0 resets its header to idle BEFORE DISPATCH_REPORT pops up:
        #    _inspect_and_claim_card(0) must catch & close the late report before returning.
        done_card0 = _make_dispatch_screen(
            ['other', 'idle', 'idle', 'idle', 'idle'], selected_dur=None, recall=False, selected_card=0,
        )
        idle_before_report = _make_dispatch_screen(
            ['idle', 'idle', 'idle', 'idle', 'idle'], selected_dur='4h', recall=False, selected_card=0,
        )
        report_popup = _blank_with(assets.DISPATCH_REPORT)
        idle_after_report = _make_dispatch_screen(
            ['idle', 'idle', 'idle', 'idle', 'idle'], selected_dur='4h', recall=False, selected_card=0,
        )
        task1 = _new_dispatch_task()
        task1.device.image = done_card0
        frames1 = iter([idle_before_report, report_popup, idle_after_report, idle_after_report])
        task1.device.screenshot.side_effect = lambda: setattr(task1.device, 'image', next(frames1))
        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            status, _ = task1._inspect_and_claim_card(0)
        self.assertEqual(status, 'claimed')
        clicked1 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task1.device.click.call_args_list]
        self.assertEqual(clicked1, ['DISPATCH_CLAIM', 'DISPATCH_REPORT'])

        # 2. If DISPATCH_REPORT swallows the first DISPATCH_CARD_4 tap and leaves slot 0 selected,
        #    _select_card(4) dismisses the report and RE-CLICKS DISPATCH_CARD_4 instead of stopping early.
        card0_selected = _make_dispatch_screen(
            ['idle', 'idle', 'idle', 'idle', 'idle'], selected_dur='4h', selected_card=0,
        )
        card4_selected = _make_dispatch_screen(
            ['idle', 'idle', 'idle', 'idle', 'idle'], selected_dur='4h', selected_card=4,
        )
        task2 = _new_dispatch_task()
        task2.device.image = card0_selected
        frames2 = iter([report_popup, card0_selected, card4_selected])
        task2.device.screenshot.side_effect = lambda: setattr(task2.device, 'image', next(frames2))
        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            ok = task2._select_card(4)
        self.assertTrue(ok)
        clicked2 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task2.device.click.call_args_list]
        self.assertEqual(clicked2, ['DISPATCH_CARD_4', 'DISPATCH_REPORT', 'DISPATCH_CARD_4'])

    def test_dispatch_task_aborts_if_wrong_card_selected_after_crew_drawer(self):
        # Safety gate: if brackets moved back to slot 0 before send, never click DISPATCH_SEND_READY.
        init_card4 = _make_dispatch_screen(['idle'] * 5, selected_dur='4h', selected_card=0)
        card4_ok = _make_dispatch_screen(['idle'] * 5, selected_dur='4h', selected_card=4)
        drawer_open = _make_crew_drawer(())
        drawer_done = _make_crew_drawer(set(range(5)))
        wrong_card0 = _make_dispatch_screen(['idle'] * 5, selected_dur='4h', send_ready=True, selected_card=0)

        task = _new_dispatch_task(task1='enhance', task2='drill', duration='4h')
        task.device.image = init_card4
        frames = iter([card4_ok, drawer_open, drawer_done, wrong_card0])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            mins = task.dispatch_task('enhance', '4h')

        self.assertIsNone(mins)
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertNotIn('DISPATCH_SEND_READY', clicked)
