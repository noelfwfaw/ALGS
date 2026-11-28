import glob
import os
import unittest
from itertools import count
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server


def _paste_button(canvas, button):
    x1, y1, x2, y2 = button.area
    canvas[y1:y2, x1:x2] = load_image(button.file, button.area)


def _blank_with(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for btn in buttons:
        _paste_button(canvas, btn)
    return canvas


def _new_book_maze_task():
    from module.resonance.book_maze import ResonanceBookMaze

    task = ResonanceBookMaze.__new__(ResonanceBookMaze)
    task.device = Mock()
    task.config = Mock()
    task.config.config_name = 'book_maze_test'
    task.interval_timer = {}
    task.ui_ensure = Mock()
    task.ui_goto_main = Mock()
    return task


class TestResonanceBookMaze(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_real_screenshots_asset_matrix_and_vision(self):
        from module.resonance import assets
        from module.resonance.book_maze import (
            detect_event_ribbons, detect_maze_nodes, find_book_maze_tab, is_maze_board_bright,
        )

        files = sorted(glob.glob('screenshots/resonance/book_maze/MuMu-20261129-*.png'))
        ref_main_path = 'screenshots/resonance/book_maze/ref_main.png'
        if len(files) < 70 or not os.path.exists(ref_main_path):
            self.skipTest('Local Book Maze screenshots not present')

        imgs = [load_image(p) for p in files]
        ref_main = load_image(ref_main_path)
        self.assertTrue(assets.ACTIVITY_ENTRY.match(ref_main, offset=(5, 5)))
        self.assertFalse(assets.ACTIVITY_ENTRY.match(imgs[67], offset=(5, 5)))

        pos = find_book_maze_tab(imgs[67])
        self.assertIsNotNone(pos)
        self.assertTrue(20 <= pos[0] <= 195 and 320 <= pos[1] <= 370)

        event_ids = {15, 17, 19, 24, 26, 28, 30, 33, 35, 36, 39, 41, 44, 47, 48, 57}
        maze_active_ids = {13, 18, 25, 29, 32, 38, 43, 56, 59}
        maze_all_ids = maze_active_ids | {3}

        expected_hits = [
            (assets.ACTIVITY_LIMITED_TAB, (5, 5), {67, 68, 69}),
            (assets.BOOK_MAZE_HUB_CHECK, (5, 5), {67, 68, 69}),
            (assets.BOOK_MAZE_NO_TICKET, (5, 5), {68, 69}),
            (assets.BOOK_MAZE_START_DOORS, (5, 5), {2}),
            (assets.BOOK_MAZE_MAP_BTN, (5, 5), maze_all_ids),
            (assets.BOOK_MAZE_EVENT_HEADER, (5, 5), event_ids),
            (assets.BOOK_MAZE_ENEMY_CHECK, (5, 5), {8, 12, 52, 61}),
            (assets.BOOK_MAZE_BOOK_SELECT_3, (5, 5), {9, 10, 42}),
            (assets.BOOK_MAZE_BOOK_SELECT_10, (5, 5), {53, 54}),
            (assets.BOOK_MAZE_LANTERN_COPY, (5, 5), {45}),
            (assets.BOOK_MAZE_SELECT_CONFIRM, (15, 55), {10, 45, 54}),
            (assets.BOOK_MAZE_UPGRADE_CHECK, (5, 5), {20, 21, 22, 58}),
            (assets.BOOK_MAZE_UPGRADE_BTN, (5, 5), {20, 58}),
            (assets.BOOK_MAZE_SHOP_CHECK, (5, 5), {31, 37}),
            (assets.BOOK_MAZE_LEAVE_CONFIRM, (5, 5), {23}),
            (assets.BOOK_MAZE_GATE_UNLOCK, (5, 5), {50}),
            (assets.BOOK_MAZE_NEW_LANTERN, (5, 5), {14, 46, 51}),
            (assets.BOOK_MAZE_TAP_EXIT, (15, 30), {11, 21, 27, 34, 40, 49, 50, 55}),
            (assets.BOOK_MAZE_STORY_SKIP, (5, 5), {62, 63}),
            (assets.BOOK_MAZE_CLEAR_RECORD, (5, 5), {64}),
            (assets.BOOK_MAZE_COMPLETE, (10, 10), {66}),
        ]
        for btn, off, owners in expected_hits:
            for idx in range(2, len(imgs)):
                matched = btn.match(imgs[idx], offset=off)
                self.assertEqual(matched, idx in owners, f'{btn.name} on #{idx:02d}: expected {idx in owners}')

        self.assertFalse(is_maze_board_bright(imgs[3]))
        for idx in maze_active_ids:
            self.assertTrue(is_maze_board_bright(imgs[idx]), f'expected bright maze on #{idx:02d}')
            self.assertGreaterEqual(len(detect_maze_nodes(imgs[idx])), 1, f'no nodes on #{idx:02d}')

        for idx in event_ids:
            ribbons = detect_event_ribbons(imgs[idx])
            expected_count = 2 if idx in {30, 33, 36, 44} else 1
            self.assertEqual(len(ribbons), expected_count, f'event #{idx:02d}: {ribbons}')

    def test_no_ticket_and_missing_event_tab_exit_cleanly(self):
        from module.resonance import assets
        from module.resonance.page import page_resonance_activity

        activity_only = _blank_with(assets.ACTIVITY_LIMITED_TAB)
        t_absent = _new_book_maze_task()
        t_absent.device.image = activity_only
        t_absent.device.screenshot.side_effect = lambda: setattr(t_absent.device, 'image', activity_only)
        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            t_absent.run()
        t_absent.ui_ensure.assert_called_once_with(page_resonance_activity, skip_first_screenshot=False)
        t_absent.ui_goto_main.assert_called_once_with()
        t_absent.config.task_delay.assert_called_once_with(server_update=True)

        hub = _blank_with(assets.ACTIVITY_LIMITED_TAB, assets.BOOK_MAZE_HUB_CHECK)
        no_ticket = _blank_with(assets.ACTIVITY_LIMITED_TAB, assets.BOOK_MAZE_HUB_CHECK, assets.BOOK_MAZE_NO_TICKET)
        t_no_tkt = _new_book_maze_task()
        t_no_tkt.device.image = hub
        frames = iter([no_ticket])
        t_no_tkt.device.screenshot.side_effect = lambda: setattr(t_no_tkt.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            t_no_tkt.run()
        self.assertEqual([c[0][0].name for c in t_no_tkt.device.click.call_args_list], ['BOOK_MAZE_HUB_CHECK'])
        t_no_tkt.ui_goto_main.assert_called_once_with()
        t_no_tkt.config.task_delay.assert_called_once_with(server_update=True)

    def test_full_maze_state_machine_flow(self):
        from module.resonance import assets

        hub = _blank_with(assets.ACTIVITY_LIMITED_TAB, assets.BOOK_MAZE_HUB_CHECK)
        doors = _blank_with(assets.BOOK_MAZE_START_DOORS, assets.BOOK_MAZE_BACK)
        enemy = _blank_with(assets.BOOK_MAZE_ENEMY_CHECK, assets.BOOK_MAZE_BACK)
        team = _blank_with(assets.OP_TEAM, assets.OP_TEAM_START)
        pause = _blank_with(assets.OP_PAUSE)
        win = _blank_with(assets.OP_WIN, assets.OP_NEXT)
        book3 = _blank_with(assets.BOOK_MAZE_BOOK_SELECT_3)
        confirm = _blank_with(assets.BOOK_MAZE_SELECT_CONFIRM)
        tap_exit = _blank_with(assets.BOOK_MAZE_TAP_EXIT)
        upgrade = _blank_with(assets.BOOK_MAZE_UPGRADE_CHECK, assets.BOOK_MAZE_UPGRADE_BTN, assets.BOOK_MAZE_BACK)
        upgrade_done = _blank_with(assets.BOOK_MAZE_UPGRADE_CHECK, assets.BOOK_MAZE_BACK)
        leave_modal = _blank_with(assets.BOOK_MAZE_LEAVE_CONFIRM)
        shop = _blank_with(assets.BOOK_MAZE_SHOP_CHECK, assets.BOOK_MAZE_BACK)
        lantern = _blank_with(assets.BOOK_MAZE_NEW_LANTERN)
        gate = _blank_with(assets.BOOK_MAZE_GATE_UNLOCK)
        story = _blank_with(assets.BOOK_MAZE_STORY_SKIP)
        record = _blank_with(assets.BOOK_MAZE_CLEAR_RECORD)
        complete = _blank_with(assets.BOOK_MAZE_COMPLETE)

        task = _new_book_maze_task()
        task.device.image = hub
        seq = iter([
            doors, enemy, team, pause, win, book3, confirm, tap_exit,
            upgrade, upgrade_done, leave_modal, shop, lantern, gate, story, record, complete, hub,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(seq))
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            task.run()

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, [
            'BOOK_MAZE_HUB_CHECK',
            'BOOK_MAZE_START_DOORS',
            'BOOK_MAZE_ENEMY_CHECK',
            'OP_TEAM_START',
            'OP_NEXT',
            'BOOK_MAZE_CARD_3_FIRST',
            'BOOK_MAZE_SELECT_CONFIRM',
            'BOOK_MAZE_BLANK_TAP',
            'BOOK_MAZE_UPGRADE_BTN',
            'BOOK_MAZE_BACK',
            'BOOK_MAZE_LEAVE_CONFIRM',
            'BOOK_MAZE_BACK',
            'BOOK_MAZE_BLANK_TAP',
            'BOOK_MAZE_GATE_UNLOCK',
            'BOOK_MAZE_STORY_SKIP',
            'BOOK_MAZE_RECORD_EXIT',
            'BOOK_MAZE_COMPLETE',
        ])
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_event_ribbon_fallback_and_maze_board_selection(self):
        from module.resonance import assets
        from module.resonance.book_maze import detect_event_ribbons, detect_maze_nodes

        # Event with 2 red ribbons: first 2 clicks on option 0, 3rd click falls back to option 1
        event_img = _blank_with(assets.BOOK_MAZE_EVENT_HEADER, assets.BOOK_MAZE_BACK)
        event_img[452:502, 740:1140] = (200, 25, 25)
        event_img[535:585, 740:1140] = (200, 25, 25)
        self.assertEqual(detect_event_ribbons(event_img), [(452, 502), (535, 585)])

        complete = _blank_with(assets.BOOK_MAZE_COMPLETE)
        hub = _blank_with(assets.BOOK_MAZE_HUB_CHECK)
        t_evt = _new_book_maze_task()
        t_evt.device.image = event_img
        frames_evt = iter([event_img, event_img, complete, hub])
        t_evt.device.screenshot.side_effect = lambda: setattr(t_evt.device, 'image', next(frames_evt))
        with patch('module.base.timer.time', side_effect=count(100, 2.0)):
            t_evt._run_maze_loop()
        evt_clicks = [c[0][0].name for c in t_evt.device.click.call_args_list]
        self.assertEqual(evt_clicks, [
            'BOOK_MAZE_EVENT_OPT_0', 'BOOK_MAZE_EVENT_OPT_0', 'BOOK_MAZE_EVENT_OPT_1', 'BOOK_MAZE_COMPLETE',
        ])

        # Dimmed maze (#03) taps blank; bright maze with 3 glowing cyan nodes clicks middle node first
        dimmed = _blank_with(assets.BOOK_MAZE_MAP_BTN)
        dimmed[110:215, 42:148] = (35, 17, 14)
        bright = _blank_with(assets.BOOK_MAZE_MAP_BTN)
        for cx, cy in ((340, 260), (640, 255), (940, 260)):
            bright[cy - 15:cy + 15, cx - 15:cx + 15] = (40, 210, 245)
        nodes = detect_maze_nodes(bright)
        self.assertEqual(nodes[0], (640, 254))

        t_maze = _new_book_maze_task()
        t_maze.device.image = dimmed
        frames_maze = iter([bright, complete, hub])
        t_maze.device.screenshot.side_effect = lambda: setattr(t_maze.device, 'image', next(frames_maze))
        with patch('module.base.timer.time', side_effect=count(200, 2.5)):
            t_maze._run_maze_loop()
        self.assertEqual([c[0][0].name for c in t_maze.device.click.call_args_list], [
            'BOOK_MAZE_BLANK_TAP', 'BOOK_MAZE_NODE', 'BOOK_MAZE_COMPLETE',
        ])
        node_btn = t_maze.device.click.call_args_list[1][0][0]
        self.assertEqual(node_btn.button, (612, 226, 668, 282))

    def test_registration_in_scheduler_config_and_ui(self):
        from algs import AlGS
        from module.config.config_manual import ManualConfig
        from module.config.deep import deep_get
        from module.config.utils import read_file
        from module.resonance.page import page_resonance_activity
        from module.resonance.resonance_ui import ResonanceUI

        self.assertIn('ResonanceBookMaze', ManualConfig.SCHEDULER_PRIORITY)
        self.assertTrue(hasattr(AlGS, 'resonance_book_maze'))
        self.assertIn(page_resonance_activity, ResonanceUI.pages)

        tpl = read_file('config/template.json')
        self.assertIn('ResonanceBookMaze', tpl)
        self.assertEqual(deep_get(tpl, 'ResonanceBookMaze.Scheduler.ServerUpdate'), '05:00, 18:00')

        zh = read_file('module/config/i18n/zh-CN.json')
        self.assertEqual(deep_get(zh, 'Task.ResonanceBookMaze.name'), '琐呐书林迷津')
