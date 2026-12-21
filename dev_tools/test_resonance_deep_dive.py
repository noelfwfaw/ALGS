import json
import os
from datetime import datetime
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server
from module.exception import GameStuckError, TaskFailed


FIXTURES = Path(__file__).with_name('fixtures') / 'resonance' / 'deep_dive'


class TestResonanceDeepDive(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_activity_reconnect_accepts_wider_message_with_confirm_button(self):
        from module.resonance import assets as a
        from module.resonance.deep_dive import ResonanceDeepDive

        popup = load_image(str(FIXTURES / 'network_reconnect_wide.png'))
        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock(image=popup)
        task.interval_timer = {}
        task.ui_page_appear = Mock(return_value=True)
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', np.zeros_like(popup))
        self.assertTrue(task.ui_additional())
        task.device.click.assert_called_once_with(a.NETWORK_RECONNECT_CONFIRM)
        self.assertEqual(task._network_reconnect_failures, 0)

        missing_title = popup.copy()
        missing_title[325:393] = 0
        task.device.image = missing_title
        self.assertIsNone(task._network_reconnect_ready())

    def test_move_and_rotation_are_independent_actions(self):
        from module.resonance.deep_dive_cube import cube_actions, roll

        player = (1, 1, 2, 3)
        self.assertEqual(cube_actions(3, player, (1, 2, 2, 3), True, True)[0], ('move', 1, 1))
        self.assertEqual(cube_actions(3, player, (2, 0, 1, 1), True, True)[0], ('rotate', 0, 1))
        self.assertEqual(cube_actions(3, player, (2, 0, 1, 1), False, True)[0], ('rotate', 0, 1))
        self.assertEqual(roll(roll(player, 0, 2, 1, 3), 0, 2, -1, 3), player)
        self.assertTrue(cube_actions(4, (0, 0, 3, 3), (3, 3, 3, 3), True, True))
        # The far corner takes seven actions when each turn requires both controls.
        self.assertEqual(len(cube_actions(3, (0, 0, 2, 3), (2, 2, 2, 3), True, True)), 7)

    def test_cube_recognition_on_move_and_edge_rotation(self):
        from module.resonance.deep_dive_cube import action_points, cube_size, nearest_cell, pawn, singularity

        move = load_image(str(FIXTURES / 'move.png'))
        self.assertEqual(len(action_points(move, pawn(move, zoomed=True), move=True)), 4)
        edge = load_image(str(FIXTURES / 'edge_rotation.png'))
        self.assertEqual(cube_size(edge), 3)
        self.assertEqual(len(action_points(edge, pawn(edge, zoomed=False), move=False)), 4)
        self.assertTrue(singularity(edge)[1])
        self.assertEqual(nearest_cell(3, (391, 365), side=True), (2, 0, 2, 1))
        self.assertEqual(nearest_cell(4, (360, 322), side=True), (3, 0, 3, 1))
        self.assertEqual(cube_size(load_image(str(FIXTURES / 'plane_two.png'))), 4)
        dim = load_image(str(FIXTURES / 'rotation_dim_pawn.png'))
        x, y = pawn(dim, zoomed=False)
        self.assertTrue(782 <= x <= 793 and 189 <= y <= 201)
        self.assertEqual(len(action_points(dim, (x, y), move=False)), 4)

    def test_singularity_can_be_seen_during_a_different_glow_frame(self):
        from module.resonance.deep_dive_cube import singularity

        (x, y), side = singularity(load_image(str(FIXTURES / 'singularity_glow.png')))
        self.assertTrue(536 <= x <= 589 and 110 <= y <= 169)
        self.assertFalse(side)

    def test_move_choices_remain_visible_when_singularity_glow_covers_the_pawn(self):
        from module.resonance.deep_dive_cube import action_points

        frame = load_image(str(FIXTURES / 'move_boss_glow.png'))
        options = action_points(frame, None, move=True)
        self.assertEqual(len(options), 3)
        self.assertTrue(any(847 <= x <= 860 and 350 <= y <= 365 for x, y in options.values()))

    def test_far_edge_rotation_replays_the_timeout_frame(self):
        from module.resonance.deep_dive import ResonanceDeepDive
        from module.resonance.deep_dive_cube import action_points, cube_size, nearest_cell, pawn

        stall = load_image(str(FIXTURES / 'rotation_far_edge.png'))
        preview = load_image(str(FIXTURES / 'rotation_confirmation.png'))
        self.assertEqual(cube_size(stall), 4)
        player = pawn(stall, zoomed=False)
        self.assertEqual(nearest_cell(4, player), (3, 0, 3, 3))
        self.assertEqual(len(action_points(stall, player, move=False)), 4)

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task.interval_timer = {}
        task.wait_until_appear = Mock(return_value=True)
        task.wait_for_cube_view = Mock(side_effect=(False, True))
        task.ui_additional = Mock(return_value=False)
        clock = [1000]
        confirmation_frames = iter((preview, stall, stall))
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(confirmation_frames))

        def frames(**kwargs):
            sequence = (stall, preview, preview, load_image(str(FIXTURES / 'points_hub.png')))
            for index, frame in enumerate(sequence):
                if index == 2:
                    task.device.click.assert_called_once()
                clock[0] += 1.7
                task.device.image = frame
                yield frame

        task.loop = frames
        with patch('module.base.timer.time', side_effect=lambda: clock[0]):
            task.play_dive()
        self.assertEqual(task.device.screenshot.call_count, 3)
        self.assertEqual(task.wait_for_cube_view.call_count, 2)
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['DIVE_ROTATE_ARROW', 'DIVE_ROTATE_CONFIRM'])

    def test_back_corner_rotation_uses_visible_arrows_when_plane_badge_hides_the_pawn(self):
        from module.resonance import assets as a
        from module.resonance.deep_dive import ResonanceDeepDive
        from module.resonance.deep_dive_cube import action_points, pawn

        frame = load_image(str(FIXTURES / 'rotation_back_corner.png'))
        self.assertIsNone(pawn(frame, zoomed=False))
        options = action_points(frame, None, move=False)
        self.assertEqual(options, {(0, 1): (556, 125), (1, 1): (725, 126)})
        one_arrow = frame.copy()
        one_arrow[110:136, 670:750] = 0
        self.assertEqual(action_points(one_arrow, None, move=False), {})

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock(image=frame)
        task.interval_timer = {}
        task._node_started = 0
        task._resetting_view = False
        task._next_action = ('rotate', 1, 1)
        task._rejected_options = set()
        task._move_options = {}
        task._arrow_wait = Mock()
        task.wait_until_appear = Mock(return_value=True)
        task._tap = Mock()
        self.assertTrue(task._see(a.DIVE_ROTATE_ACTIVE))
        self.assertTrue(task.play_turn())
        task._tap.assert_called_once_with((725, 126), 'DIVE_ROTATE_ARROW')
        task.wait_until_appear.assert_called_once_with(a.DIVE_ROTATE_UNDO, offset=(5, 5), timeout=3, settle=3)

    def test_second_rotation_without_arrows_reopens_selection_once(self):
        from module.resonance import deep_dive
        from module.resonance.deep_dive_cube import action_points, pawn

        task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
        task.device = Mock()
        task.interval_timer = {}
        task._node_started = 0
        task._resetting_view = False
        task._move_options = {}
        task._rejected_options = set()
        task._arrow_wait = Mock()
        task._arrow_wait.start.return_value.reached.side_effect = (False, True) * 2
        task.wait_until_disappear = Mock(return_value=True)
        task._press = Mock(return_value=True)

        for hour in (10, 12):
            with self.subTest(hour=hour):
                task.device.image = load_image(str(FIXTURES / f'rotation_second_{hour}.png'))
                task._rotation_reopened = False
                task._press.reset_mock()
                self.assertTrue(task._see(deep_dive.a.DIVE_ROTATE_ACTIVE))
                self.assertEqual(action_points(task.device.image, pawn(task.device.image, False), False), {})
                self.assertFalse(task.play_turn())
                task._press.assert_not_called()
                self.assertTrue(task.play_turn())
                self.assertFalse(task.play_turn())
                task._press.assert_called_once_with(deep_dive.a.DIVE_ROTATE_ACTIVE)
                task.device.click.assert_not_called()

    def test_rotation_selects_dim_arrows_through_singularity_glow(self):
        from module.resonance import deep_dive

        a = deep_dive.a
        for index in range(1, 5):
            with self.subTest(frame=index):
                task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
                frame = load_image(str(FIXTURES / f'rotation_singularity_glow_{index}.png'))
                task.device = Mock(image=frame)
                task.interval_timer = {}
                task._node_started = 0
                task._resetting_view = False
                task._next_action = ('rotate', 1, 1)
                task._rejected_options = set()
                task._move_options = {}
                task._arrow_wait = Mock()
                task.wait_until_appear = Mock(return_value=True)
                task.reopen_rotation = Mock()
                task._tap = Mock()
                self.assertTrue(task._see(a.DIVE_ROTATE_ACTIVE))
                self.assertTrue(task.play_turn())
                (x, y), name = task._tap.call_args[0]
                self.assertEqual(name, 'DIVE_ROTATE_ARROW')
                self.assertTrue(737 <= x <= 744 and 162 <= y <= 170)
                task.wait_until_appear.assert_called_once_with(a.DIVE_ROTATE_UNDO, offset=(5, 5), timeout=3, settle=3)
                task.reopen_rotation.assert_not_called()
                frame[69:96, 520:565] = 0
                self.assertEqual(deep_dive.action_points(frame, None, move=False), {})

    def test_timeout_frames_find_rotation_arrows_to_the_right_of_the_back_corner(self):
        from module.resonance import deep_dive

        a = deep_dive.a
        for attempt in ('first', 'resume'):
            with self.subTest(attempt=attempt):
                frame = load_image(str(FIXTURES / f'rotation_glow_right_{attempt}.png'))
                self.assertIsNone(deep_dive.pawn(frame, zoomed=False))
                options = deep_dive.action_points(frame, None, move=False)
                self.assertEqual(set(options), {(0, -1), (1, -1), (0, 1), (1, 1)})
                x, y = options[(1, 1)]
                self.assertTrue(812 <= x <= 820 and 195 <= y <= 204)
                task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
                task.device = Mock(image=frame)
                task.interval_timer = {}
                task._node_started = 0
                task._resetting_view = False
                task._next_action = ('rotate', 1, 1)
                task._rejected_options = set()
                task._move_options = {}
                task._arrow_wait = Mock()
                task.wait_until_appear = Mock(return_value=True)
                task._tap = Mock()
                task.reopen_rotation = Mock()
                self.assertTrue(task.play_turn())
                task._tap.assert_called_once_with((x, y), 'DIVE_ROTATE_ARROW')
                task.wait_until_appear.assert_called_once_with(a.DIVE_ROTATE_UNDO, offset=(5, 5), timeout=3, settle=3)
                task.reopen_rotation.assert_not_called()
                frame[100:124, 590:633] = 0
                self.assertEqual(deep_dive.action_points(frame, None, move=False), {})

    def test_shared_ui_leaves_the_dive_without_settling_it(self):
        from module.resonance import assets as a
        from module.resonance.resonance_ui import ResonanceUI

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock(image=load_image(str(FIXTURES / 'leave_dialog.png')))
        ui.interval_timer = {}
        self.assertTrue(ui.ui_additional())
        ui.device.click.assert_called_once_with(a.DIVE_LEAVE_TEMPORARILY)
        self.assertEqual(a.DIVE_LEAVE_TEMPORARILY.button, (723, 313, 779, 375))

    def test_startup_resumes_the_dive_after_the_leave_dialog(self):
        from module.resonance import assets as a

        popup = load_image(str(FIXTURES / 'leave_dialog.png'))
        saved = load_image(str(FIXTURES / 'resume_hub.png'))
        resumed = load_image(str(FIXTURES / 'rotation_glow_right_resume.png'))
        finished = load_image(str(FIXTURES / 'points_hub.png'))
        task = self.make_task((1800,))
        del task._see, task.play_dive
        task.device.image = popup
        task.interval_timer = {}
        # Every screenshot reuses the current frame until a verified click changes it.
        task.device.screenshot.side_effect = [None] * 8
        transitions = {a.DIVE_LEAVE_TEMPORARILY.name: saved, a.DIVE_CONTINUE.name: resumed}
        task.device.click.side_effect = lambda button: setattr(task.device, 'image', transitions[button.name])
        task.play_turn = Mock(side_effect=lambda: setattr(task.device, 'image', finished) or True)

        task.run()

        self.assertEqual([args[0].name for args, _ in task.device.click.call_args_list],
                         ['DIVE_LEAVE_TEMPORARILY', 'DIVE_CONTINUE'])
        task.play_turn.assert_called_once()
        task.prepare_dive.assert_not_called()
        task.read_points.assert_called_once()
        task.claim_points.assert_called_once()

    def test_leave_dialog_cannot_start_a_new_dive_when_the_save_is_unavailable(self):
        from module.resonance.deep_dive import ResonanceDeepDive

        popup = load_image(str(FIXTURES / 'leave_dialog.png'))
        hub = load_image(str(FIXTURES / 'points_hub.png'))
        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock(image=popup)
        task.config = Mock()
        task.interval_timer = {}
        task.device.click.side_effect = lambda button: setattr(task.device, 'image', hub)
        task.loop = lambda **kwargs: iter((None, None))

        with self.assertRaisesRegex(TaskFailed, '未能继续已暂离的识海深潜'):
            task.play_dive()

        self.assertEqual([args[0].name for args, _ in task.device.click.call_args_list], ['DIVE_LEAVE_TEMPORARILY'])
        task.config.task_delay.assert_called_once_with(minute=30)

    def test_card_popup_blocks_cube_actions_until_dismiss_animation_finishes(self):
        from module.resonance import deep_dive

        a = deep_dive.a
        task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
        task.device = Mock()
        task._press = Mock(return_value=False)
        task.handle_dive_leave_dialog = Mock(return_value=False)
        task.image_color_count = Mock(return_value=True)
        task.play_turn = Mock(return_value=True)
        board = {a.DIVE_PLANE, a.DIVE_PLAYER}
        frames = (board | {a.DIVE_DICE}, board | {a.DIVE_DICE}, board, board, {a.DIVE_HUB})
        visible = set()

        def loop(**kwargs):
            for frame in frames:
                visible.clear()
                visible.update(frame)
                yield

        task._see = lambda button: button in visible
        task.loop = loop
        with patch.object(deep_dive, 'monotonic', side_effect=(100, 100, 101, 102, 103, 103)):
            task.play_dive()
        task.play_turn.assert_called_once()
        self.assertEqual(task._press.call_args_list[0][0], (a.DIVE_CARD_CONFIRM,))

    def test_move_aims_at_the_clipped_outline_and_retries_a_different_tile(self):
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock(image=load_image(str(FIXTURES / 'move_clipped_outline.png')))
        task._next_action = ('move', 1, -1)
        task._fallback = {True: 0, False: 0}
        task._rejected_options = set()
        task._move_options = {}
        task._tap = Mock()
        task.wait_until_appear = Mock(side_effect=(False, True))

        self.assertFalse(task.choose_cube_action(moving=True))
        task._tap.assert_not_called()
        self.assertFalse(task.choose_cube_action(moving=True))
        self.assertTrue(task.choose_cube_action(moving=True))
        x, y = task._tap.call_args_list[0][0][0]
        self.assertTrue(531 <= x <= 541 and 186 <= y <= 192)
        self.assertNotEqual(task._tap.call_args_list[0], task._tap.call_args_list[1])

    def test_move_waits_for_the_zoom_to_stop_shifting_tile_centers(self):
        from module.resonance.deep_dive import ResonanceDeepDive

        zooming = load_image(str(FIXTURES / 'move_zooming.png'))
        ready = load_image(str(FIXTURES / 'move_zoomed.png'))
        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock(image=zooming)
        task._next_action = ('move', 0, -1)
        task._rejected_options = set()
        task._move_options = {}
        task._tap = Mock()
        task.wait_until_appear = Mock(return_value=True)

        self.assertFalse(task.choose_cube_action(moving=True))
        task.device.image = ready
        self.assertFalse(task.choose_cube_action(moving=True))
        task._tap.assert_not_called()
        self.assertTrue(task.choose_cube_action(moving=True))
        task._tap.assert_called_once_with((640, 249), 'DIVE_MOVE_TILE')

    def test_action_open_waits_for_the_expected_mode(self):
        from module.resonance import deep_dive

        task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
        task.device = Mock(image=load_image(str(FIXTURES / 'move_plan_before_flash.png')))
        task.interval_timer = {}
        task._node_started = 0
        task._resetting_view = False
        task._arrow_wait = Mock()
        task._scanned_boss = None
        task._rejected_options = set()
        task.wait_until_appear = Mock(return_value=True)
        self.assertTrue(task.play_turn())
        self.assertEqual(task.device.click.call_args[0][0].name, 'DIVE_MOVE')
        task.wait_until_appear.assert_called_once_with(
            deep_dive.a.DIVE_MOVE_ACTIVE, offset=(5, 5), timeout=3, settle=2)

    def test_move_fallback_does_not_skip_rotation_directions(self):
        from module.resonance import deep_dive

        task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
        task.device = Mock()
        task._next_action = None
        task._fallback = {True: 0, False: 0}
        task._rejected_options = set()
        task.wait_until_appear = Mock(return_value=True)
        task._tap = Mock()
        options = {(0, -1): (400, 200), (0, 1): (400, 300), (1, -1): (800, 200), (1, 1): (800, 300)}
        with patch.multiple(deep_dive, pawn=Mock(return_value=None), singularity=Mock(return_value=None),
                            action_points=Mock(side_effect=lambda *args, **kwargs: options.copy()),
                            inspiration_near=Mock(return_value=0)):
            for _ in range(len(options)):
                task._move_options = options.copy()
                self.assertTrue(task.choose_cube_action(moving=True))
                self.assertTrue(task.choose_cube_action(moving=False))
        self.assertEqual([call[0][0] for call in task._tap.call_args_list[1::2]], list(options.values()))

    def test_map_actions_wait_for_the_node_transition(self):
        from module.resonance import deep_dive

        task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
        task.device = Mock(image=load_image(str(FIXTURES / 'node_empty.png')))
        task.interval_timer = {}
        task._next_action = None
        task._resetting_view = False
        task._rejected_options = set()
        task._node_map_ready = deep_dive.Timer(1.2, count=2)
        task._arrow_wait = Mock()
        task.choose_cube_action = Mock(return_value=True)
        clock = [1000]

        with patch.object(deep_dive, 'monotonic', side_effect=lambda: clock[0]):
            with patch('module.base.timer.time', side_effect=lambda: clock[0]):
                self.assertTrue(task.play_turn())
                self.assertEqual(task.device.click.call_args[0][0].name, 'DIVE_NODE_ENTER')
                task.device.image = load_image(str(FIXTURES / 'rotation_far_edge.png'))
                for time in (1002.0, 1002.5, 1003.0):
                    clock[0] = time
                    self.assertFalse(task.play_turn())
                task.choose_cube_action.assert_not_called()
                clock[0] = 1003.3
                self.assertTrue(task.play_turn())
                task.choose_cube_action.assert_called_once_with(False)

    def test_hidden_singularity_scan_maps_the_back_face_before_using_move(self):
        from module.resonance import deep_dive

        task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
        task.device = Mock()
        task.interval_timer = {}
        task._node_started = 0
        task._scanned = False
        task._scanned_boss = None
        task._arrow_wait = Mock()
        task._resetting_view = False
        task._rejected_options = set()
        task._see = lambda button: button is deep_dive.a.DIVE_RESET_VIEW
        task._press = Mock(return_value=True)
        task.image_crop = Mock()
        task.wait_for_cube_view = Mock(return_value=True)
        with patch.multiple(deep_dive, cube_size=Mock(return_value=3), pawn=Mock(side_effect=(
                (712, 164), (568, 226))), singularity=Mock(side_effect=(None, ((345, 330), True)))):
            with patch.object(deep_dive.a.TEMPLATE_DIVE_TELEPORT, 'match_result', return_value=(0, None)):
                self.assertTrue(task.play_turn())
        self.assertEqual(task.device.swipe.call_count, 4)
        self.assertEqual(task._scanned_boss, (0, 2, 2, -1))
        task._press.assert_called_once_with(deep_dive.a.DIVE_RESET_VIEW)
        task.wait_for_cube_view.side_effect = (False, True)
        self.assertFalse(task.play_turn())
        self.assertTrue(task.play_turn())
        task._press.assert_called_once_with(deep_dive.a.DIVE_RESET_VIEW)

    def test_cube_view_accepts_preview_bob_but_waits_for_camera_motion(self):
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()

        def frames(*names):
            for name in names:
                task.device.image = load_image(str(FIXTURES / name))
                yield task.device.image

        task.loop = Mock(return_value=frames('move_zooming.png', 'move_zoomed.png', 'move_zoomed.png'))
        self.assertFalse(task.wait_for_cube_view())
        task.loop.return_value = frames('rotation_preview_bob_a.png', 'rotation_preview_bob_b.png',
                                        'rotation_preview_bob_a.png')
        self.assertTrue(task.wait_for_cube_view())

    def test_inspiration_is_found_above_its_reachable_cell(self):
        from module.resonance.deep_dive_cube import action_points, inspiration_near, pawn

        image = load_image(str(FIXTURES / 'inspiration.png'))
        options = action_points(image, pawn(image, zoomed=True), move=True)
        marked = [direction for direction, point in options.items() if inspiration_near(image, point) >= 75]
        self.assertEqual(marked, [(1, 1)])

    def test_event_skips_disabled_option_and_chooses_last_available(self):
        from module.resonance.deep_dive import event_choice

        point = event_choice(load_image(str(FIXTURES / 'event.png')))
        self.assertEqual(point[0], 930)
        self.assertTrue(519 <= point[1] <= 541)

    def test_event_result_continues_from_the_center(self):
        from module.resonance import assets
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task._press = Mock(return_value=True)
        task.interval_timer = {}
        for fixture in ('event_result.png', 'event_result_character.png'):
            with self.subTest(fixture=fixture):
                task.device.image = load_image(str(FIXTURES / fixture))
                task._press.reset_mock()
                with patch('module.base.timer.time', side_effect=(1000.0, 1000.4, 1000.8)):
                    self.assertFalse(task.handle_event())
                    self.assertTrue(task.handle_event())
                task._press.assert_called_once_with(assets.DIVE_EVENT_RESULT)
        self.assertEqual(assets.DIVE_EVENT_RESULT.button, (626, 334, 651, 366))

    def test_dive_advances_event_result_when_the_character_hides_the_title(self):
        from module.resonance import assets as a
        from module.resonance.deep_dive import ResonanceDeepDive

        result = load_image(str(FIXTURES / 'event_knight_result.png'))
        hub = load_image(str(FIXTURES / 'points_hub.png'))
        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock(image=result)
        task.interval_timer = {}
        self.assertFalse(task._see(a.DIVE_EVENT))
        self.assertTrue(task._see(a.DIVE_EVENT_RESULT))
        clock = [1000.0]

        def frames(**kwargs):
            for frame in (result, result, hub):
                task.device.image = frame
                clock[0] += 0.8
                yield frame

        task.loop = frames
        with patch('module.base.timer.time', side_effect=lambda: clock[0]):
            task.play_dive()
        task.device.click.assert_called_once_with(a.DIVE_EVENT_RESULT)

    def test_event_keeps_the_selected_option_while_confirmation_is_pending(self):
        from module.resonance.deep_dive import ResonanceDeepDive, event_choice

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock(image=load_image(str(FIXTURES / 'event_confirm_selected.png')))
        task.interval_timer = {}
        self.assertEqual(event_choice(task.device.image), (930, 385))
        with patch('module.base.timer.time', return_value=1000):
            self.assertTrue(task.handle_event())
            self.assertFalse(task.handle_event())
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list], ['DIVE_EVENT_CONFIRM'])

    def test_formation_list_requires_the_selected_tab(self):
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task.device.image = load_image(str(FIXTURES / 'formation_characters.png'))
        self.assertFalse(task.formation_list_open())
        task.device.image = load_image(str(FIXTURES / 'formation_list.png'))
        self.assertTrue(task.formation_list_open())

    def test_prepare_dive_resumes_saved_plane_from_hub(self):
        from module.resonance import assets as a
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        hub, board = [load_image(str(FIXTURES / f'{name}.png')) for name in ('resume_hub', 'rotation_back_corner')]
        task.device = Mock(image=hub)
        task.interval_timer = {}
        self.assertTrue(task._see(a.DIVE_HUB))
        self.assertFalse(task._see(a.DIVE_START))

        def frames(**kwargs):
            yield hub
            task.device.click.assert_called_once_with(a.DIVE_CONTINUE)
            task.device.image = board
            yield board
            self.fail('prepare_dive should return when the saved plane appears')

        task.loop = frames
        task.prepare_dive('III', 'revive', 2)
        task.device.click.assert_called_once_with(a.DIVE_CONTINUE)

    def test_formation_waits_for_import_and_does_not_reopen_the_tab_after_confirming(self):
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task.interval_timer = {}
        empty, applied, characters, board = [load_image(str(FIXTURES / f'{name}.png')) for name in (
            'formation_import_empty', 'formation_import_applied', 'formation_import_characters', 'rotation_far_edge')]

        def frames(**kwargs):
            for frame in (empty, applied, characters, applied, board):
                task.device.image = frame
                yield frame

        def screenshot(frame):
            task.device.image = frame

        imports = iter((empty, applied, applied))
        task.device.screenshot.side_effect = lambda: screenshot(next(imports))
        task.loop = frames
        with patch('module.base.timer.time', return_value=1000):
            task.prepare_dive('III', 'revive', 2)
        self.assertEqual(task.device.screenshot.call_count, 3)
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['DIVE_FORMATION_2', 'DIVE_FORMATION_CONFIRM'])

    def test_confirmed_auto_combat_ignores_spell_effects_until_next_battle(self):
        from module.resonance import assets as a
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task.interval_timer = {}
        task.ui_additional = Mock(return_value=False)
        auto_on = load_image(str(FIXTURES / 'battle_auto_on.png'))
        auto_off = load_image(a.OP_PAUSE.file) + load_image(a.OP_AUTO_OFF.file)
        victory = load_image(str(FIXTURES / 'battle_victory.png'))
        hub = load_image(str(FIXTURES / 'points_hub.png'))
        clock = [1000]

        def frames(**kwargs):
            for frame in (auto_on, auto_off, auto_off, auto_off, victory, *([auto_off] * 6), auto_on, hub):
                clock[0] += 0.65
                task.device.image = frame
                yield frame

        task.loop = frames
        with patch('module.base.timer.time', side_effect=lambda: clock[0]):
            task.play_dive()

        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['DIVE_BATTLE_NEXT', 'OP_AUTO_OFF'])

    @unittest.skipIf(os.environ.get('GITHUB_ACTIONS') == 'true',
                     'runner cnocr drops the settlement digits')
    def test_weekly_counter_and_settlement_use_salvage_points(self):
        from module.resonance.deep_dive import RUN_POINTS, WEEK_POINTS, parse_weekly_points

        week = load_image(str(FIXTURES / 'weekly_points.png'))
        settlement = load_image(str(FIXTURES / 'settlement.png'))
        self.assertEqual(parse_weekly_points(WEEK_POINTS.ocr(week)), (1200, 2400))
        self.assertEqual(RUN_POINTS.ocr(settlement), '1200')
        for malformed in ('', '1200', 'O/2400', '-1/2400', '3400/0', '0/0', '1/2/3'):
            self.assertIsNone(parse_weekly_points(malformed))
        self.assertEqual(parse_weekly_points('0/2400'), (0, 2400))
        self.assertEqual(parse_weekly_points('3400/2400'), (3400, 2400))

    def test_weekly_counter_waits_for_transition_digits_to_settle(self):
        from module.resonance import deep_dive

        task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
        task.device = Mock()
        task._see = Mock(return_value=True)
        task.loop = Mock(return_value=range(5))
        with patch.object(deep_dive, 'monotonic', side_effect=(0.0, 0.1, 0.3, 0.42, 0.6, 1.0)):
            with patch.object(deep_dive.WEEK_POINTS, 'ocr', side_effect=('90/90', '90/90', *(['3400/2400'] * 3))):
                self.assertEqual(task.read_points(), (3400, 2400))

    def test_claimable_card_highlight_follows_the_visible_reward(self):
        from module.resonance.deep_dive import claimable_points_card

        frame = load_image(str(FIXTURES / 'points_claimable.png'))
        frame[177:335, 298:520] = 0
        x, y = claimable_points_card(frame)
        self.assertTrue(778 < x < 914 and 195 < y < 325)
        frame[177:335, 298:] = 0
        x, y = claimable_points_card(frame)
        self.assertTrue(560 < x < 695 and 365 < y < 502)
        claimed = load_image(str(FIXTURES / 'points_claimed.png'))
        self.assertIsNone(claimable_points_card(claimed))

    def test_dark_reward_card_is_dismissed_by_dark_blank_exit_hint(self):
        from module.resonance import assets as a

        frame = load_image(str(FIXTURES / 'reward_card_dark.png'))
        self.assertTrue(a.TAP_BLANK_EXIT_DARK.match(frame, offset=(40, 100), similarity=0.80))
        self.assertFalse(a.TAP_BLANK_EXIT.match(frame, offset=(40, 100), similarity=0.80))

    def test_reward_is_claimed_before_closing_even_with_blank_exit_hint(self):
        from module.resonance import assets as a

        claimable = load_image(str(FIXTURES / 'points_claimable.png'))
        self.assertTrue(a.TAP_BLANK_EXIT.match(claimable, offset=(40, 100), similarity=0.80))
        task = self.replay_points(
            ('hub', claimable), ('claimable', 'claimable', 'received', 'claimed', 'hub'))
        task.claim_points()
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['DIVE_REWARDS', 'DIVE_POINTS_CLAIM', 'LOGIN_REWARD', 'DIVE_DISMISS'])
        self.assertEqual(task.device.swipe.call_count, 2)

    def test_reward_overlay_waits_for_the_track_to_finish_opening(self):
        from module.resonance import assets as a

        claimable = load_image(str(FIXTURES / 'points_claimable.png'))
        title_only = claimable.copy()
        title_only[177:515, 298:] = 0
        moving = claimable.copy()
        moving[177:515, 298:] = np.roll(moving[177:515, 298:], 35, axis=1)

        def opening_track():
            for frame in (title_only, title_only, title_only, moving, claimable, claimable, claimable):
                task.device.click.assert_called_once_with(a.DIVE_REWARDS)
                task.device.swipe.assert_not_called()
                yield frame

        task = self.replay_points(
            ('hub', title_only), ('received', 'claimed', 'hub'), waiting=(opening_track(),))
        self.assertTrue(a.DIVE_POINTS_OVERLAY.match(title_only))
        task.claim_points()
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['DIVE_REWARDS', 'DIVE_POINTS_CLAIM', 'LOGIN_REWARD', 'DIVE_DISMISS'])

    def test_already_claimed_animated_track_closes_and_schedules_monday(self):
        from module.resonance.deep_dive import claimable_points_card
        from module.resonance.local_shop import CHINA_TIME, week_reset

        promo = load_image(str(FIXTURES / 'weekly_points.png'))
        right = load_image(str(FIXTURES / 'points_claimed.png'))
        for x, y in ((693, 371), (913, 200), (1133, 371)):
            right[y - 19:y + 20, x - 20:x + 20] = right[181:220, 453:493]
        left = right.copy()
        left[177:515, 298:] = np.roll(left[177:515, 298:], -27, axis=1)

        def pulsing(frame):
            bright = frame.copy()
            red = bright[177:515, 298:, 0]
            red[:] = np.minimum(red.astype(np.int16) + 36, 255)
            self.assertGreater(np.abs(bright.astype(np.int16) - frame).mean(), 1)
            self.assertIsNone(claimable_points_card(bright))
            return frame, bright, frame, bright

        task = self.replay_points(
            (promo, 'hub', right), (left, 'hub'), waiting=tuple(pulsing(frame) for frame in (right, right, left, left)))
        task.device.image = promo
        task.config.ResonanceDeepDive_TargetPoints = 2400
        task.config.ResonanceDeepDive_IgnorePoints = False
        task.config.ResonanceDeepDive_Depth = 'I'
        task.config.ResonanceDeepDive_Strategy = 'guard'
        task.config.ResonanceDeepDive_Formation = 1
        task.open_promo = Mock()
        task.read_points = Mock(return_value=(2400, 2400))
        task.prepare_dive = Mock()
        task.ui_goto_main = Mock()

        sunday = datetime(2026, 12, 6, 21, 4, tzinfo=CHINA_TIME)
        with patch('module.resonance.deep_dive.week_reset', return_value=week_reset(sunday)):
            task.run()

        task.prepare_dive.assert_not_called()
        task.ui_goto_main.assert_called_once()
        reset = datetime(2026, 12, 7, 5, tzinfo=CHINA_TIME).astimezone().replace(tzinfo=None)
        task.config.task_delay.assert_called_once_with(target=reset)
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['DIVE_ENTER', 'DIVE_REWARDS', 'DIVE_DISMISS'])
        self.assertEqual(task.device.swipe.call_count, 3)

    def test_overflow_reward_screen_claims_each_highlighted_card(self):
        overflow = load_image(str(FIXTURES / 'points_overflow.png'))
        remaining = [overflow]
        for left, top, right, bottom in ((832, 167, 1008, 338), (612, 347, 788, 510), (1052, 347, 1228, 510)):
            frame = remaining[-1].copy()
            frame[top:bottom, left:right] = 0
            remaining.append(frame)
        task = self.replay_points(
            ('hub', overflow), (overflow, 'received', overflow, remaining[1], 'received',
                                remaining[2], 'received', remaining[3], 'hub'))
        task.claim_points()

        buttons = [call[0][0] for call in task.device.click.call_args_list]
        self.assertEqual([button.name for button in buttons], [
            'DIVE_REWARDS', 'DIVE_POINTS_CLAIM', 'LOGIN_REWARD', 'DIVE_POINTS_CLAIM',
            'LOGIN_REWARD', 'DIVE_POINTS_CLAIM', 'LOGIN_REWARD', 'DIVE_DISMISS',
        ])
        claims = [button.button for button in buttons if button.name == 'DIVE_POINTS_CLAIM']
        for button, (x, y) in zip(claims, ((913, 258), (693, 430), (1133, 430))):
            self.assertLess(abs(button[0] - x), 18)
            self.assertLess(abs(button[1] - y), 18)

    def test_scrolls_to_a_claimable_reward_outside_the_initial_view(self):
        task = self.replay_points(('claimed',), ('received', 'claimed', 'hub'))

        def reveal_reward(*args, **kwargs):
            if task.device.swipe.call_count == 1:
                task.device.image = load_image(str(FIXTURES / 'points_claimable.png'))

        task.device.swipe.side_effect = reveal_reward
        task.claim_points()
        self.assertEqual(task.device.swipe.call_count, 3)
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['DIVE_POINTS_CLAIM', 'LOGIN_REWARD', 'DIVE_DISMISS'])

    def test_claimed_and_locked_cards_are_never_clicked(self):
        task = self.replay_points(('claimed',), ('claimed', 'hub'))
        task.claim_points()
        self.assertEqual(task.device.swipe.call_count, 2)
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list], ['DIVE_DISMISS'])

    def test_missing_reward_confirmation_retries_the_task(self):
        task = self.replay_points(('claimable',), ('claimable', 'claimable', 'hub'))
        with self.assertRaisesRegex(TaskFailed, '未能确认识海深潜积分奖励已领取'):
            task.claim_points()
        task.config.task_delay.assert_called_once_with(minute=30)
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list], ['DIVE_POINTS_CLAIM'])

    def replay_points(self, opening, closing, waiting=()):
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task.config = Mock()
        task.interval_timer = {}
        waiting = iter(waiting)
        clock = 10

        def frames(timeout, skip_first=True):
            nonlocal clock
            sequence = (opening if timeout == 15 else closing) if skip_first else next(
                waiting, (task.device.image,) * 3)
            for frame in sequence:
                clock += 3 if skip_first else 0.31
                task.device.image = load_image(str(FIXTURES / f'points_{frame}.png')) if isinstance(frame, str) else frame
                yield task.device.image

        task.loop = frames
        timer = patch('module.base.timer.time', side_effect=lambda: clock)
        timer.start()
        self.addCleanup(timer.stop)
        return task

    def test_starts_only_until_the_verified_total_reaches_the_target(self):
        from module.resonance.local_shop import CHINA_TIME

        task = self.make_task((600, 1200, 1800))

        task.run()

        self.assertEqual(task.prepare_dive.call_count, 2)
        self.assertEqual(task.play_dive.call_count, 2)
        task.claim_points.assert_called_once()
        task.ui_goto_main.assert_called_once()
        reset = task.config.task_delay.call_args[1]['target'].astimezone(CHINA_TIME)
        self.assertEqual((reset.weekday(), reset.hour, reset.minute), (0, 5, 0))

    def test_two_unproductive_dives_are_delayed(self):
        task = self.make_task((3400, 3400, 3400))
        task.config.ResonanceDeepDive_TargetPoints = 3600

        with self.assertRaises(TaskFailed):
            task.run()

        self.assertEqual(task.play_dive.call_count, 2)
        task.config.task_delay.assert_called_once_with(minute=30)
        task.claim_points.assert_not_called()

    def test_two_zero_settlements_after_the_weekly_total_increased(self):
        task = self.make_task((300, 600, 600, 600))
        task.play_dive.side_effect = (300, 0, 0)

        with self.assertRaises(TaskFailed):
            task.run()

        self.assertEqual(task.play_dive.call_count, 3)
        task.config.task_delay.assert_called_once_with(minute=30)

    def test_target_above_reward_milestone_keeps_diving_until_reached(self):
        task = self.make_task((2300, 2400, 3400, 3400, 3700))
        task.config.ResonanceDeepDive_TargetPoints = 3600
        task.run()

        self.assertEqual(task.prepare_dive.call_count, 4)
        self.assertEqual(task.play_dive.call_count, 4)
        task.claim_points.assert_called_once()

    def test_already_above_reward_milestone_with_default_target_goes_to_rewards(self):
        task = self.make_task((3400,))
        task.config.ResonanceDeepDive_TargetPoints = 2400
        task.run()
        task.prepare_dive.assert_not_called()
        task.play_dive.assert_not_called()
        task.claim_points.assert_called_once()

    def test_ignore_points_keeps_diving_with_unchanged_points_above_target(self):
        task = self.make_task((3400, 3400, 3400, 3400))
        task.config.ResonanceDeepDive_IgnorePoints = True
        task.prepare_dive.side_effect = [None, None, None, GameStuckError('开局超时')]

        with self.assertRaisesRegex(GameStuckError, '开局超时'):
            task.run()

        self.assertEqual(task.prepare_dive.call_count, 4)
        self.assertEqual(task.play_dive.call_count, 3)
        self.assertEqual(task.open_promo.call_count, 4)
        task.read_points.assert_not_called()
        task.claim_points.assert_not_called()
        task.ui_goto_main.assert_not_called()
        task.config.task_delay.assert_not_called()

    def test_ignore_points_help_warns_about_scheduling_in_each_language(self):
        i18n = Path(__file__).resolve().parents[1] / 'module' / 'config' / 'i18n'
        warnings = {
            'zh-CN': '影响其他任务的调度',
            'zh-TW': '影響其他任務的排程',
            'en-US': 'affects the scheduling of other tasks',
            'ja-JP': '他のタスクのスケジュールに影響します',
        }
        for lang, warning in warnings.items():
            with self.subTest(lang=lang):
                with (i18n / (lang + '.json')).open(encoding='utf-8') as file:
                    option = json.load(file)['ResonanceDeepDive']['IgnorePoints']
                self.assertIn(warning, option['help'])

    @staticmethod
    def make_task(points):
        from module.resonance.deep_dive import ResonanceDeepDive
        from module.config.config_generated import GeneratedConfig

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task.config = Mock(ResonanceDeepDive_TargetPoints=1800, ResonanceDeepDive_Depth='I',
                           ResonanceDeepDive_Strategy='guard', ResonanceDeepDive_Formation=1,
                           ResonanceDeepDive_IgnorePoints=GeneratedConfig.ResonanceDeepDive_IgnorePoints)
        task._see = Mock(return_value=False)
        task.open_promo = Mock()
        task.read_points = Mock(side_effect=[(score, 2400) for score in points])
        task.prepare_dive = Mock()
        task.play_dive = Mock()
        task.claim_points = Mock()
        task.ui_goto_main = Mock()
        return task


if __name__ == '__main__':
    unittest.main()
