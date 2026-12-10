import glob
import os
import unittest
from itertools import count
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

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

    def test_frozen_battle_restarts_before_the_expedition_timeout(self):
        from itertools import repeat

        from module.exception import GameStuckError
        from module.resonance import assets

        task = _new_book_maze_task()
        task.device.image = _blank_with(assets.OP_PAUSE)
        task.loop = Mock(return_value=repeat(None, 100))
        task._ensure_auto_battle = Mock()

        with patch('module.base.timer.time', side_effect=count(100, 2)):
            with self.assertRaisesRegex(GameStuckError, 'battle screen frozen'):
                task._run_maze_loop()
        self.assertLess(task._ensure_auto_battle.call_count, 100)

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
            (assets.BOOK_MAZE_TICKET_CONFIRM, (5, 5), set()),
            (assets.BOOK_MAZE_FORFEIT_CONFIRM, (5, 5), set()),
            (assets.BOOK_MAZE_PAUSE_LEAVE, (5, 5), set()),
            (assets.BOOK_MAZE_NO_AP, (5, 5), set()),
            (assets.BOOK_MAZE_CLEAR_RECORD, (5, 5), {64}),
            (assets.BOOK_MAZE_COMPLETE, (10, 10), {66}),
            (assets.BOOK_MAZE_ABORTED, (10, 10), set()),
        ]
        for btn, off, owners in expected_hits:
            for idx in range(2, len(imgs)):
                matched = btn.match(imgs[idx], offset=off)
                self.assertEqual(matched, idx in owners, f'{btn.name} on #{idx:02d}: expected {idx in owners}')

        ticket_confirm_path = 'screenshots/resonance/book_maze/ticket_confirm.jpg'
        if os.path.exists(ticket_confirm_path):
            ticket_img = np.array(
                Image.open(ticket_confirm_path).convert('RGB').resize((1280, 720), Image.LANCZOS)
            )
            self.assertTrue(assets.BOOK_MAZE_TICKET_CONFIRM.match(ticket_img, offset=(5, 5)))
            self.assertFalse(assets.BOOK_MAZE_NO_TICKET.match(ticket_img, offset=(5, 5)))
            self.assertFalse(assets.BOOK_MAZE_HUB_CHECK.match(ticket_img, offset=(5, 5)))
            self.assertFalse(assets.BOOK_MAZE_LEAVE_CONFIRM.match(ticket_img, offset=(5, 5)))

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

    def test_ticket_confirm_popup_before_entering_maze(self):
        from module.resonance import assets

        hub = _blank_with(assets.ACTIVITY_LIMITED_TAB, assets.BOOK_MAZE_HUB_CHECK)
        ticket_confirm = _blank_with(assets.BOOK_MAZE_TICKET_CONFIRM)
        doors = _blank_with(assets.BOOK_MAZE_START_DOORS, assets.BOOK_MAZE_BACK)

        task = _new_book_maze_task()
        task.device.image = hub
        frames = iter([ticket_confirm, ticket_confirm, doors])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            entry = task._enter_maze_run()

        self.assertEqual(entry, 'entered')
        self.assertEqual(
            [c[0][0].name for c in task.device.click.call_args_list],
            ['BOOK_MAZE_HUB_CHECK', 'BOOK_MAZE_TICKET_CONFIRM'],
        )

    def test_reenter_maze_recognizes_in_maze_modals_including_gate_unlock(self):
        from module.resonance import assets

        hub = _blank_with(assets.ACTIVITY_LIMITED_TAB, assets.BOOK_MAZE_HUB_CHECK)
        no_tkt = _blank_with(assets.ACTIVITY_LIMITED_TAB, assets.BOOK_MAZE_HUB_CHECK, assets.BOOK_MAZE_NO_TICKET)
        ticket_confirm = _blank_with(assets.BOOK_MAZE_TICKET_CONFIRM)
        t_check = _new_book_maze_task()
        t_check.appear = lambda btn, offset=(0, 0), **kw: btn.match(t_check.device.image, offset=offset)
        for img in (hub, no_tkt, ticket_confirm):
            t_check.device.image = img
            self.assertFalse(t_check._in_maze_page())

        error_shot = 'log/error/1796017403743/2026-11-30_13-43-23-644255.png'
        if os.path.exists(error_shot):
            t_check.device.image = load_image(error_shot)
            self.assertTrue(t_check._in_maze_page())

        aborted = _blank_with(assets.BOOK_MAZE_ABORTED)
        t_check.device.image = aborted
        self.assertTrue(t_check._in_maze_page())

        for modal in (assets.BOOK_MAZE_GATE_UNLOCK, assets.BOOK_MAZE_TAP_EXIT):
            with self.subTest(modal=modal.name):
                task = _new_book_maze_task()
                task.appear = lambda btn, offset=(0, 0), **kw: btn.match(task.device.image, offset=offset)
                task.device.image = hub
                modal_img = _blank_with(modal)
                frames = iter([modal_img])
                task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
                with patch('module.base.timer.time', side_effect=count(100, 1.0)):
                    self.assertEqual(task._enter_maze_run(), 'entered')
                self.assertEqual([c[0][0].name for c in task.device.click.call_args_list], ['BOOK_MAZE_HUB_CHECK'])

    def test_no_ap_modal_settles_and_exits_without_spending_prism(self):
        from module.resonance import assets

        no_ap_path = 'screenshots/resonance/book_maze/no_ap.jpg'
        if os.path.exists(no_ap_path):
            no_ap_img = np.array(Image.open(no_ap_path).convert('RGB').resize((1280, 720), Image.LANCZOS))
            self.assertTrue(assets.BOOK_MAZE_NO_AP.match(no_ap_img, offset=(5, 5)))
            self.assertFalse(assets.BOOK_MAZE_PAUSE_LEAVE.match(no_ap_img, offset=(5, 5)))

        aborted_path = 'screenshots/resonance/book_maze/aborted.jpg'
        if os.path.exists(aborted_path):
            aborted_img = np.array(Image.open(aborted_path).convert('RGB').resize((1280, 720), Image.LANCZOS))
            self.assertTrue(assets.BOOK_MAZE_ABORTED.match(aborted_img, offset=(10, 10)))
            self.assertFalse(assets.BOOK_MAZE_COMPLETE.match(aborted_img, offset=(10, 10)))

        hub = _blank_with(assets.ACTIVITY_LIMITED_TAB, assets.BOOK_MAZE_HUB_CHECK)
        no_ap = _blank_with(assets.BOOK_MAZE_NO_AP, assets.BOOK_MAZE_TAP_EXIT)
        record = _blank_with(assets.BOOK_MAZE_CLEAR_RECORD)
        aborted = _blank_with(assets.BOOK_MAZE_ABORTED)

        task = _new_book_maze_task()
        task.device.image = no_ap
        frames = iter([record, aborted, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            task._run_maze_loop()

        self.assertEqual(
            [c[0][0].name for c in task.device.click.call_args_list],
            ['BOOK_MAZE_NO_AP', 'BOOK_MAZE_RECORD_EXIT', 'BOOK_MAZE_ABORTED'],
        )

    def test_arrest_can_run_in_two_battles_on_one_expedition(self):
        from module.resonance import assets

        combat = _blank_with(assets.OP_PAUSE)
        victory = _blank_with(assets.OP_WIN, assets.OP_NEXT, assets.OP_WIN_ARREST)
        modal = _blank_with(assets.ARREST_MODAL, assets.ARREST_MAX, assets.ARREST_CONFIRM)
        result = _blank_with(assets.ARREST_RESULT)
        complete = _blank_with(assets.BOOK_MAZE_COMPLETE)
        hub = _blank_with(assets.BOOK_MAZE_HUB_CHECK)
        task = _new_book_maze_task()
        task.config.ResonanceBookMaze_ArrestPrisoners = True
        task.device.image = combat
        frames = iter([victory, modal, modal, result, combat, victory, modal, modal, result, complete, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.base.timer.time', side_effect=count(100, 2.0)):
            task._run_maze_loop()

        capture = ['OP_WIN_ARREST', 'ARREST_MAX', 'ARREST_CONFIRM', 'ARREST_RESULT']
        self.assertEqual(
            [args[0].name for args, _ in task.device.click.call_args_list],
            capture * 2 + ['BOOK_MAZE_COMPLETE'],
        )

    def test_start_doors_clicks_same_door_again_after_selection(self):
        from module.resonance import assets

        doors = _blank_with(assets.BOOK_MAZE_START_DOORS, assets.BOOK_MAZE_BACK)
        doors_selected = _blank_with(assets.BOOK_MAZE_BACK)
        complete = _blank_with(assets.BOOK_MAZE_COMPLETE)
        hub = _blank_with(assets.BOOK_MAZE_HUB_CHECK)

        task = _new_book_maze_task()
        task.device.image = doors
        frames = iter([doors_selected, complete, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            task._run_maze_loop()

        self.assertEqual(
            [c[0][0].name for c in task.device.click.call_args_list],
            ['BOOK_MAZE_START_DOORS', 'BOOK_MAZE_START_DOORS', 'BOOK_MAZE_COMPLETE'],
        )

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
            'BOOK_MAZE_LANTERN_DISCARD',
            'BOOK_MAZE_GATE_UNLOCK',
            'BOOK_MAZE_STORY_SKIP',
            'BOOK_MAZE_RECORD_EXIT',
            'BOOK_MAZE_COMPLETE',
        ])
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_fork_without_movement_saves_progress_after_bounded_clicks(self):
        from module.exception import TaskFailed
        from module.resonance import assets
        from module.resonance.book_maze import MAZE_BOARD_MAX_ATTEMPTS

        board = _blank_with(assets.BOOK_MAZE_MAP_BTN)
        board[490:512, 627:654] = (65, 81, 215)
        board[238:263, 615:640] = (20, 210, 250)
        board[292:317, 660:685] = (20, 210, 250)
        animated = board.copy()
        animated[245:250, 620:630] = (100, 240, 255)
        moved = board.copy()
        moved[350:450, 280:750] = (115, 90, 60)
        task = _new_book_maze_task()
        task._open_book_maze_hub = Mock(return_value=True)
        task._enter_maze_run = Mock(return_value='entered')
        task.device.image = board
        task._pause_leave_maze = Mock(return_value=True)
        frames = iter([animated, moved] + [moved] * 24)
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(200, 3.0)):
            with self.assertRaises(TaskFailed):
                task.run()

        clicks = [call[0][0].name for call in task.device.click.call_args_list]
        self.assertEqual(clicks[:3], ['BOOK_MAZE_NODE', 'BOOK_MAZE_NODE_1', 'BOOK_MAZE_NODE'])
        self.assertEqual(len(clicks), 2 + MAZE_BOARD_MAX_ATTEMPTS)
        task._pause_leave_maze.assert_called_once_with()
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(minute=10)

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

    def test_shop_purchase_dialog_is_cancelled_before_leaving_shop(self):
        from module.resonance import assets

        dialog_path = 'screenshots/resonance/book_maze/shop_confirm_20261201.png'
        shop_path = 'screenshots/resonance/book_maze/MuMu-20261129-004554-524.png'
        if not os.path.exists(dialog_path) or not os.path.exists(shop_path):
            self.skipTest('Local Book Maze shop screenshots not present')

        dialog = load_image(dialog_path)
        shop = load_image(shop_path)
        self.assertTrue(assets.BOOK_MAZE_SHOP_CANCEL.match(dialog, offset=(5, 5)))
        self.assertFalse(assets.BOOK_MAZE_SHOP_CHECK.match(dialog, offset=(5, 5)))
        self.assertTrue(assets.BOOK_MAZE_SHOP_CHECK.match(shop, offset=(5, 5)))
        self.assertFalse(assets.BOOK_MAZE_SHOP_CANCEL.match(shop, offset=(5, 5)))

        complete = _blank_with(assets.BOOK_MAZE_COMPLETE)
        hub = _blank_with(assets.BOOK_MAZE_HUB_CHECK)
        task = _new_book_maze_task()
        task.device.image = dialog
        frames = iter([shop, complete, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            task._run_maze_loop()

        self.assertEqual(
            [c[0][0].name for c in task.device.click.call_args_list],
            ['BOOK_MAZE_SHOP_CANCEL', 'BOOK_MAZE_BACK', 'BOOK_MAZE_COMPLETE'],
        )

    def test_new_lantern_popup_discards_card_in_two_clicks(self):
        from module.resonance import assets

        lantern = _blank_with(assets.BOOK_MAZE_NEW_LANTERN)
        complete = _blank_with(assets.BOOK_MAZE_COMPLETE)
        hub = _blank_with(assets.BOOK_MAZE_HUB_CHECK)
        task = _new_book_maze_task()
        task.device.image = lantern
        frames = iter([lantern, complete, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.0)):
            task._run_maze_loop()

        clicks = task.device.click.call_args_list
        self.assertEqual(
            [c[0][0].name for c in clicks],
            ['BOOK_MAZE_LANTERN_DISCARD', 'BOOK_MAZE_LANTERN_DISCARD', 'BOOK_MAZE_COMPLETE'],
        )
        for call in clicks[:2]:
            self.assertEqual(call[0][0].button, (960, 480, 1140, 690))

    def test_real_new_lantern_popup_discards_in_two_clicks(self):
        from module.resonance import assets

        unselected_path = 'screenshots/resonance/book_maze/MuMu-20261201-214607-418.png'
        selected_path = 'screenshots/resonance/book_maze/MuMu-20261201-214618-731.png'
        if not (os.path.exists(unselected_path) and os.path.exists(selected_path)):
            self.skipTest('Local new lantern screenshots not present')

        lantern = load_image(unselected_path)
        lantern_selected = load_image(selected_path)
        self.assertTrue(assets.BOOK_MAZE_LANTERN_POPUP.match(lantern, offset=(5, 5)))
        self.assertTrue(assets.BOOK_MAZE_LANTERN_POPUP.match(lantern_selected, offset=(5, 5)))
        self.assertFalse(assets.BOOK_MAZE_BOOK_SELECT_10.match(lantern, offset=(5, 5)))

        complete = _blank_with(assets.BOOK_MAZE_COMPLETE)
        hub = _blank_with(assets.BOOK_MAZE_HUB_CHECK)
        task = _new_book_maze_task()
        task.device.image = lantern
        frames = iter([lantern_selected, complete, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.0)):
            task._run_maze_loop()

        self.assertEqual(
            [c[0][0].name for c in task.device.click.call_args_list],
            ['BOOK_MAZE_LANTERN_DISCARD', 'BOOK_MAZE_LANTERN_DISCARD', 'BOOK_MAZE_COMPLETE'],
        )

    def test_real_book_select_needs_a_card_before_confirm(self):
        from module.resonance import assets

        unselected_path = 'screenshots/resonance/book_maze/MuMu-20261129-005011-244.png'
        selected_path = 'screenshots/resonance/book_maze/MuMu-20261129-005016-475.png'
        if not (os.path.exists(unselected_path) and os.path.exists(selected_path)):
            self.skipTest('Local book select screenshots not present')

        unselected = load_image(unselected_path)
        selected = load_image(selected_path)
        self.assertTrue(assets.BOOK_MAZE_BOOK_SELECT_10.match(unselected, offset=(5, 5)))
        self.assertFalse(assets.BOOK_MAZE_SELECT_CONFIRM.match(unselected, offset=(15, 55)))
        self.assertTrue(assets.BOOK_MAZE_SELECT_CONFIRM.match(selected, offset=(15, 55)))

        complete = _blank_with(assets.BOOK_MAZE_COMPLETE)
        hub = _blank_with(assets.BOOK_MAZE_HUB_CHECK)
        task = _new_book_maze_task()
        task.device.image = unselected
        frames = iter([selected, complete, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.0)):
            task._run_maze_loop()

        clicks = task.device.click.call_args_list
        self.assertEqual(
            [c[0][0].name for c in clicks],
            ['BOOK_MAZE_CARD_10_FIRST', 'BOOK_MAZE_SELECT_CONFIRM', 'BOOK_MAZE_COMPLETE'],
        )
        self.assertEqual(clicks[0][0][0].button, (90, 240, 210, 400))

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
        self.assertEqual(deep_get(tpl, 'ResonanceBookMaze.ResonanceBookMaze.UseClarityItem'), 'none')
        self.assertEqual(deep_get(tpl, 'ResonanceTrade.ResonanceTrade.InvestIslandAtCape'), False)

        zh = read_file('module/config/i18n/zh-CN.json')
        self.assertEqual(deep_get(zh, 'Task.ResonanceBookMaze.name'), '琐呐书林迷津')
        self.assertIn('UseClarityItem', deep_get(zh, 'ResonanceBookMaze') or {})
        self.assertIn('InvestIslandAtCape', deep_get(zh, 'ResonanceTrade') or {})

    def test_pause_leave_dismisses_gate_unlock_after_defeat(self):
        from module.resonance import assets

        gate = load_image('dev_tools/fixtures/resonance/book_maze_gate_unlocked.png')
        board = _blank_with(assets.BOOK_MAZE_MAP_BTN, assets.BOOK_MAZE_BACK)
        self.assertFalse(assets.BOOK_MAZE_GATE_DISMISS.match(board, offset=(5, 5), similarity=0.90))
        task = _new_book_maze_task()
        task.device.image = gate
        self.assertTrue(task._in_maze_page())
        task.device.image = _blank_with(assets.OP_DEFEAT, assets.OP_DEFEAT_NEXT)
        self.assertTrue(task.operation_defeat_ready())
        frames = iter([
            gate, board, _blank_with(assets.BOOK_MAZE_PAUSE_LEAVE),
            _blank_with(assets.BOOK_MAZE_HUB_CHECK),
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            self.assertTrue(task._pause_leave_maze())
        self.assertEqual(
            [click[0][0].name for click in task.device.click.call_args_list],
            ['OP_DEFEAT_NEXT', 'BOOK_MAZE_GATE_DISMISS', 'BOOK_MAZE_BACK', 'BOOK_MAZE_PAUSE_LEAVE'],
        )
        self.assertGreater(assets.BOOK_MAZE_GATE_DISMISS.button[1], assets.BOOK_MAZE_GATE_UNLOCK.button[3])

    def test_book_maze_clarity_recovery_and_pause_leave_scheduling(self):
        from module.resonance import assets
        from module.resonance.book_maze import compute_clarity_wait_minutes, read_enemy_clarity

        for path, btn in (
            ('screenshots/resonance/book_maze/forfeit_battle.jpg', assets.BOOK_MAZE_FORFEIT_CONFIRM),
            ('screenshots/resonance/book_maze/leave_maze.jpg', assets.BOOK_MAZE_PAUSE_LEAVE),
            ('screenshots/resonance/book_maze/clarity_popup.jpg', assets.CLARITY_PROMPT),
        ):
            if os.path.exists(path):
                img = np.array(Image.open(path).convert('RGB').resize((1280, 720), Image.LANCZOS))
                self.assertTrue(btn.match(img, offset=(5, 5)), msg=path)

        enemy_path = 'screenshots/resonance/book_maze/enemy_clarity_low.jpg'
        if os.path.exists(enemy_path):
            enemy_img = np.array(Image.open(enemy_path).convert('RGB').resize((1280, 720), Image.LANCZOS))
            clarity = read_enemy_clarity(enemy_img)
            self.assertEqual(clarity, (3, 358))
            self.assertEqual(compute_clarity_wait_minutes(clarity, cost=20), 104)

        hub = _blank_with(assets.ACTIVITY_LIMITED_TAB, assets.BOOK_MAZE_HUB_CHECK)
        enemy = _blank_with(assets.BOOK_MAZE_ENEMY_CHECK, assets.BOOK_MAZE_BACK)
        prompt = _blank_with(assets.CLARITY_PROMPT, assets.CLARITY_PROMPT_CANCEL, assets.CLARITY_PROMPT_CONFIRM)
        forfeit = _blank_with(assets.BOOK_MAZE_FORFEIT_CONFIRM)
        board = _blank_with(assets.BOOK_MAZE_MAP_BTN, assets.BOOK_MAZE_BACK)
        pause_leave = _blank_with(assets.BOOK_MAZE_PAUSE_LEAVE)

        # Case 1: UseClarityItem='none' -> cancel prompt -> forfeit battle -> back -> pause-leave -> task_delay(minute=104)
        t_none = _new_book_maze_task()
        t_none.config.ResonanceBookMaze_UseClarityItem = 'none'
        t_none.device.image = hub
        seq_none = iter([enemy, prompt, prompt, forfeit, board, pause_leave, hub])
        t_none.device.screenshot.side_effect = lambda: setattr(t_none.device, 'image', next(seq_none))
        with patch('module.resonance.book_maze.read_enemy_clarity', return_value=(3, 358)), \
                patch('module.resonance.book_maze.read_enemy_clarity_cost', return_value=20), \
                patch('module.base.timer.time', side_effect=count(100, 1.5)):
            t_none.run()
        self.assertEqual(
            [c[0][0].name for c in t_none.device.click.call_args_list],
            [
                'BOOK_MAZE_HUB_CHECK', 'BOOK_MAZE_ENEMY_CHECK', 'CLARITY_PROMPT_CANCEL',
                'BOOK_MAZE_FORFEIT_CONFIRM', 'BOOK_MAZE_BACK', 'BOOK_MAZE_PAUSE_LEAVE',
            ],
        )
        t_none.ui_goto_main.assert_called_once_with()
        t_none.config.task_delay.assert_called_once_with(minute=104)

        # Case 2: UseClarityItem='lollipop' -> refill succeeds -> continues to completion
        complete = _blank_with(assets.BOOK_MAZE_COMPLETE)
        t_use = _new_book_maze_task()
        t_use.config.ResonanceBookMaze_UseClarityItem = 'lollipop'
        t_use.device.image = hub
        seq_use = iter([enemy, prompt, complete, hub])
        t_use.device.screenshot.side_effect = lambda: setattr(t_use.device, 'image', next(seq_use))
        with patch('module.resonance.book_maze.read_enemy_clarity', return_value=(3, 358)), \
                patch('module.resonance.book_maze.read_enemy_clarity_cost', return_value=20), \
                patch('module.resonance.book_maze.handle_clarity_recovery', return_value=True) as m_rec, \
                patch('module.base.timer.time', side_effect=count(200, 2.5)):
            t_use.run()
        m_rec.assert_called_once_with(t_use, 'lollipop', needed=20)
        t_use.config.task_delay.assert_called_once_with(server_update=True)

    def test_lantern_buff_modal_and_fork_node_cycling(self):
        from module.resonance import assets
        from module.resonance.book_maze import is_maze_lantern_buff_modal

        buff_img = load_image('screenshots/resonance/book_maze_lantern_buff.png')
        fork_img = load_image('screenshots/resonance/book_maze_fork_nodes.png')
        self.assertTrue(is_maze_lantern_buff_modal(buff_img))
        self.assertFalse(is_maze_lantern_buff_modal(fork_img))
        self.assertFalse(is_maze_lantern_buff_modal(_blank_with(assets.BOOK_MAZE_HUB_CHECK)))

        # 1) _enter_maze_run recognizes lantern buff frame as already entered, and loop blanks it
        t_enter = _new_book_maze_task()
        t_enter.device.image = buff_img
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertEqual(t_enter._enter_maze_run(), 'entered')
        tracker = {
            'arrest': None, 'completed': False, 'last_state': None, 'upgrade_attempts': 0,
            'start_doors_confirm': 0, 'last_clarity': None, 'last_clarity_cost': 20,
            'event_choice_idx': 0, 'event_same_clicks': 0, 'maze_node_idx': 0, 'maze_same_clicks': 0,
            'stall': Mock(reached=lambda: False, reset=Mock()),
            'unknown_tap': Mock(reached=lambda: False, reset=Mock()),
            'action_timer': Mock(reached=lambda: True, reset=Mock()),
        }
        self.assertEqual(t_enter._handle_recognized_maze_screen(tracker), 'handled')
        self.assertEqual(t_enter.device.click.call_args[0][0].name, 'BOOK_MAZE_BLANK_TAP')

        # 2) Multi-node fork cycles distinct button names immediately (hits road star on 2nd click)
        t_fork = _new_book_maze_task()
        t_fork.device.image = fork_img
        t_fork.device.stuck_record_clear = Mock()
        tracker2 = dict(tracker)
        tracker2['maze_node_idx'] = 0
        tracker2['maze_same_clicks'] = 0
        tracker2['action_timer'] = Mock(reached=lambda: True, reset=Mock())
        with patch('module.base.timer.time', side_effect=count(200, 3.0)):
            self.assertEqual(t_fork._handle_recognized_maze_screen(tracker2), 'handled')
            self.assertEqual(t_fork._handle_recognized_maze_screen(tracker2), 'handled')
        names = [c[0][0].name for c in t_fork.device.click.call_args_list]
        self.assertEqual(names, ['BOOK_MAZE_NODE', 'BOOK_MAZE_NODE_1'])
        # 2nd click targets road star ~(679, 325) below center apple
        x0, y0, x1, y1 = t_fork.device.click.call_args_list[1][0][0].button
        self.assertGreater((y0 + y1) // 2, 300)
