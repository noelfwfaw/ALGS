"""Offline regressions for the maze map check of 失落之剑.

The task used to raise `NameError: name 'match' is not defined` on the first
`maze_on_map()` call: the helper lives in `module.lostsword.utils` and the
import was missing. Keep a regression that fails if it goes missing again.

`maze_on_map()` also used to accept the 「自动进行」 button only. On a real 50 层
map that button is replaced by the 「完成」 badge and scored 0.28, so the map was
open and `maze_enter()` still pressed the card twice (2026-11-30 17:39). The
title 「迷宫N层」 is the check that does not depend on the run being unspent.
"""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from module.base.button import Button
from module.base.utils import load_image
from module.config.server import set_server

set_server('lostsword')

from module.lostsword import maze
from module.lostsword.assets import (ARENA_DEFEAT, ARENA_VICTORY,
                                     BOSS_VICTORY, MAZE_BTN_START)
from module.lostsword.maze import MAZE_BTN_AUTO, MAZE_TITLE, LostswordMaze
from module.lostsword.maze_run import (MAZE_BOSS_NODE,
                                       MAZE_CURRENT_NODE_TRIES,
                                       MAZE_MOVE_ASK_AREA, MAZE_MOVE_CHECKBOX,
                                       MAZE_MOVE_CONFIRM, MazeAutoRun)
from module.lostsword.page import BOSS_RESULT_TAP, page_main
from module.lostsword.utils import match, read_text

TITLE_REGION = (563, 25, 656, 77)
AUTO_REGION = (100, 600, 320, 700)


class LostswordMazeOnMapTest(unittest.TestCase):
    def test_match_is_imported(self):
        self.assertIs(maze.match, maze.__dict__.get('match'))
        self.assertTrue(callable(maze.match))

    def test_title_hit_on_real_map_without_auto_button(self):
        # 50 层 map: 「自动进行」 is gone (the run is already spent), the title stays.
        image = load_image('screenshots/lostsword/MuMu-20261130-164223-677.png')
        task = LostswordMaze.__new__(LostswordMaze)
        task.device = SimpleNamespace(image=image)

        self.assertLessEqual(match(image, MAZE_BTN_AUTO, AUTO_REGION), 0.85)
        self.assertGreater(match(image, MAZE_TITLE, TITLE_REGION), 0.85)
        self.assertTrue(task.maze_on_map())

    def test_auto_button_alone_still_counts(self):
        task = LostswordMaze.__new__(LostswordMaze)
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))

        def score(image, button, region):
            # Only the 「自动进行」 button hits, as on a map with the run unspent.
            return 0.9 if button is MAZE_BTN_AUTO else 0.4

        with patch.object(maze, 'match', side_effect=score):
            self.assertTrue(task.maze_on_map())

    def test_both_misses_are_not_the_map(self):
        task = LostswordMaze.__new__(LostswordMaze)
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))

        with patch.object(maze, 'match', return_value=0.5) as patched:
            self.assertFalse(task.maze_on_map())
            self.assertEqual(patched.call_count, 2)
            self.assertEqual(
                [call_args[0][1] for call_args in patched.call_args_list],
                [MAZE_TITLE, MAZE_BTN_AUTO],
            )

    def test_both_regions_are_narrow(self):
        task = LostswordMaze.__new__(LostswordMaze)
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))

        with patch.object(maze, 'match', return_value=0.5) as patched:
            task.maze_on_map()

        for call_args in patched.call_args_list:
            image, button, region = call_args[0]
            self.assertIs(image, task.device.image)
            x1, y1, x2, y2 = region
            self.assertLess(x2 - x1, 300)
            self.assertLess(y2 - y1, 120)


class LostswordMazeAutoStartTest(unittest.TestCase):
    """The 「自动进行」 button is missing on a map whose run is already going."""

    MAP_IMAGE = 'screenshots/lostsword/MuMu-20261130-164223-677.png'

    def setUp(self):
        self.task = MazeAutoRun.__new__(MazeAutoRun)
        self.task.device = SimpleNamespace(
            image=load_image(self.MAP_IMAGE),
            stuck_record_clear=Mock(),
        )
        self.task.loop = lambda **kwargs: range(4)
        self.task.tap_point = Mock()

    def test_real_map_without_button_continues_without_a_tap(self):
        # The 50 层 map scores 0.277542 on its own 「自动进行」 corner: the
        # button is gone because the run is going, so there is nothing to
        # press. Returning True lets the task wait for the run instead of
        # reading "no run today" and postponing the week by three hours.
        with patch.object(self.task, 'maze_panel_appear',
                          Mock(return_value=False)):
            self.assertFalse(self.task.maze_btn_auto_appear())
            self.assertTrue(self.task.maze_auto_start())

        self.task.tap_point.assert_not_called()

    def test_button_without_panel_is_still_no_run(self):
        # A button that is there but raises no panel means the week is spent:
        # that stays a False, not a run to wait for.
        class ReachedTimer:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                return self

            def reset(self):
                return self

            def reached(self):
                return True

        with patch.multiple(
            self.task,
            maze_panel_appear=Mock(return_value=False),
            maze_btn_auto_appear=Mock(return_value=True),
        ), patch('module.lostsword.maze_run.Timer', ReachedTimer):
            self.assertFalse(self.task.maze_auto_start())

        x1, y1, x2, y2 = MAZE_BTN_AUTO.button
        expected = ((x1 + x2) // 2, (y1 + y2) // 2)
        self.assertEqual(self.task.tap_point.call_count, 4)
        for call_args in self.task.tap_point.call_args_list:
            self.assertEqual(call_args[0], expected)


class LostswordMazeCurrentNodeTest(unittest.TestCase):
    def test_template_matches_current_node_not_king(self):
        task = MazeAutoRun.__new__(MazeAutoRun)
        task.device = SimpleNamespace(image=load_image(
            'screenshots/lostsword/maze_error_20261130_163629.png'))

        current = task.maze_current_node()
        self.assertIsNotNone(current)
        self.assertEqual(current.area, (646, 348, 706, 430))

        task.device.image = load_image(
            'screenshots/lostsword/boss_fixed_point_debug.png')
        self.assertIsNone(task.maze_current_node())

    def test_floor50_map_matches_static_question_node_and_move_dialog_is_readable(self):
        # Captured 2026-12-21: the party stands on the last 「?」 node of the
        # 50 层 map. Tapping that node does nothing; tapping the King opens the
        # move dialog. The template still matches the node's glow, so the loop
        # must fall back to the King after its bounded retries.
        task = MazeAutoRun.__new__(MazeAutoRun)
        task.device = SimpleNamespace(image=load_image(
            'dev_tools/fixtures/lostsword/maze_floor50_current_node.png'))
        current = task.maze_current_node()
        self.assertIsNotNone(current)
        self.assertEqual(current.area, (646, 348, 706, 430))

        task.device.image = load_image(
            'dev_tools/fixtures/lostsword/maze_floor50_move_dialog.png')
        text = read_text(task.device.image, MAZE_MOVE_ASK_AREA, log=False)
        self.assertIn('是否移动', text)


class LostswordMazeMoveDialogTest(unittest.TestCase):
    """The 「是否移动?」 dialog of a question node (2026-11-30 17:59 screenshot)."""

    IMAGE = 'screenshots/lostsword/MuMu-20261130-175941-398.png'
    MAP_IMAGE = 'screenshots/lostsword/MuMu-20261130-164223-677.png'

    def setUp(self):
        self.task = MazeAutoRun.__new__(MazeAutoRun)
        self.task.device = SimpleNamespace(image=load_image(self.IMAGE))
        self.task.tap_point = Mock()

    def test_real_screenshot_reads_the_ask_line(self):
        text = read_text(self.task.device.image, MAZE_MOVE_ASK_AREA)
        self.assertIn('是否移动', text)

    def test_confirm_and_checkbox_are_calibrated_on_the_real_dialog(self):
        # Measured on the screenshot: button (503, 494) - (776, 540),
        # checkbox (480, 417) - (505, 442).
        x, y = MAZE_MOVE_CONFIRM
        self.assertTrue(503 < x < 776)
        self.assertTrue(494 < y < 540)
        x, y = MAZE_MOVE_CHECKBOX
        self.assertTrue(480 < x < 505)
        self.assertTrue(417 < y < 442)
        self.assertEqual(MAZE_MOVE_CONFIRM, (640, 517))
        self.assertEqual(MAZE_MOVE_CHECKBOX, (492, 430))

    def test_confirm_only_is_pressed(self):
        mocks = {
            'maze_panel_appear': Mock(return_value=False),
            'maze_victory_appear': Mock(return_value=False),
            'reward_appear': Mock(return_value=False),
            'maze_talk_appear': Mock(return_value=False),
        }
        with patch.multiple(self.task, **mocks):
            self.assertTrue(self.task.maze_answer_overlay())

        self.task.tap_point.assert_called_once_with(*MAZE_MOVE_CONFIRM)
        for name, patched in mocks.items():
            patched.assert_not_called()

    def test_other_screen_is_not_the_dialog(self):
        self.task.device.image = load_image(self.MAP_IMAGE)
        mocks = {
            'maze_panel_appear': Mock(return_value=False),
            'maze_victory_appear': Mock(return_value=False),
            'reward_appear': Mock(return_value=False),
            'maze_talk_appear': Mock(return_value=False),
        }
        with patch.multiple(self.task, **mocks):
            self.assertFalse(self.task.maze_answer_overlay())

        self.task.tap_point.assert_not_called()


class LostswordMazeBossResultTest(unittest.TestCase):
    class ReachedTimer:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            return self

        def reset(self):
            return self

        def reached(self):
            return True

    def setUp(self):
        self.task = MazeAutoRun.__new__(MazeAutoRun)
        self.task.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), np.uint8),
            stuck_record_clear=Mock(),
            screenshot=Mock(),
        )
        self.task.loop = lambda **kwargs: range(6)
        self.task.tap_point = Mock()
        self.task.tap_asset = Mock()

    def run_result(self, result):
        self.task.maze_sortie_appear = Mock(
            side_effect=[True, True, False, False, False, False])
        self.task.maze_battle_result = Mock(
            side_effect=[None, result, result, None, None, None])
        self.task.reward_appear = Mock(return_value=False)
        self.task.handle_reward_popup = Mock()
        self.task.maze_map_or_lobby_appear = Mock(return_value=True)
        with patch('module.lostsword.maze_run.Timer', self.ReachedTimer), \
                patch('module.lostsword.maze_run.read_text', return_value=''):
            return self.task.maze_fight_boss()

    def test_victory_is_tapped_through_before_returning(self):
        self.assertTrue(self.run_result('victory'))
        self.task.tap_asset.assert_any_call(MAZE_BTN_START)
        result_taps = [call for call in self.task.tap_asset.call_args_list
                       if call[0][0] is BOSS_RESULT_TAP]
        self.assertEqual(len(result_taps), 2)
        self.task.maze_map_or_lobby_appear.assert_called_once_with()

    def test_defeat_is_tapped_through_and_returns_false(self):
        self.assertFalse(self.run_result('defeat'))
        self.task.tap_asset.assert_any_call(MAZE_BTN_START)
        result_taps = [call for call in self.task.tap_asset.call_args_list
                       if call[0][0] is BOSS_RESULT_TAP]
        self.assertEqual(len(result_taps), 2)
        self.task.maze_map_or_lobby_appear.assert_called_once_with()

    def test_all_known_result_assets_are_covered(self):
        for button, outcome in ((BOSS_VICTORY, 'victory'),
                                (ARENA_VICTORY, 'victory'),
                                (ARENA_DEFEAT, 'defeat')):
            with self.subTest(button=button.name):
                def score(image, candidate, region, target=button):
                    return 0.9 if candidate is target else 0.0

                with patch('module.lostsword.maze_run.match', side_effect=score):
                    self.assertEqual(self.task.maze_battle_result(), outcome)

    def test_missing_sortie_page_never_starts_the_fight(self):
        self.task.maze_sortie_appear = Mock(return_value=False)
        with patch('module.lostsword.maze_run.Timer', self.ReachedTimer), \
                patch('module.lostsword.maze_run.read_text', return_value=''):
            self.assertFalse(self.task.maze_fight_boss())

        self.task.tap_asset.assert_not_called()
        self.task.tap_point.assert_called_once_with(*MAZE_BOSS_NODE)


class LostswordMazeMapOrLobbyTest(unittest.TestCase):
    """The screen after a result: a 50 层 map has only its 「迷宫N层」 title."""

    def setUp(self):
        self.task = MazeAutoRun.__new__(MazeAutoRun)
        self.task.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), np.uint8))
        self.task.appear = Mock(return_value=False)
        # `ui_page_appear` comes from LostswordUI in the composed class, so the
        # bare mixin gets a stand-in that answers from `self.appear`.
        self.task.ui_page_appear = Mock(side_effect=self.page_appear)

    def page_appear(self, page, **kwargs):
        buttons = page.check_button
        if not isinstance(buttons, (list, tuple)):
            buttons = (buttons,)
        return any(self.task.appear(button) for button in buttons)

    def test_title_alone_confirms_the_map(self):
        # No 「自动进行」 and no 「完成」 on a spent 50 层 map, only the title.
        self.task.appear = Mock(
            side_effect=lambda button, **kwargs: button is MAZE_TITLE)
        self.assertTrue(self.task.maze_map_or_lobby_appear())

    def test_lobby_is_still_accepted(self):
        self.task.ui_page_appear = Mock(
            side_effect=lambda page, **kwargs: page is page_main)
        self.assertTrue(self.task.maze_map_or_lobby_appear())

    def test_unknown_screen_is_not_the_map(self):
        self.assertFalse(self.task.maze_map_or_lobby_appear())


class LostswordMazeRunTest(unittest.TestCase):
    def setUp(self):
        self.task = MazeAutoRun.__new__(MazeAutoRun)
        self.task.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), np.uint8),
            stuck_record_clear=Mock(),
            click=Mock(),
        )
        self.task.loop = lambda: range(32)
        # `MazeAutoRun` alone has no `tap_asset` (it comes from `LostswordUI` in
        # the composed `LostswordMaze`), so the mock is set on the instance.
        self.task.tap_asset = Mock()
        self.current = Button(
            area=(646, 348, 706, 430),
            color=(),
            button=(646, 348, 706, 430),
            name='current',
        )

    def run_wait(self, finished=None, current=None, boss_result=True):
        mocks = {
            'maze_finished': Mock(return_value=False),
            'maze_answer_overlay': Mock(return_value=False),
            'maze_choice_appear': Mock(return_value=False),
            'maze_current_node': Mock(return_value=current),
            'maze_fight_boss': Mock(return_value=boss_result),
        }
        if finished is not None:
            mocks['maze_finished'] = Mock(side_effect=finished)
        with patch.multiple(self.task, **mocks):
            result = self.task.maze_wait_finish()
        return result, mocks

    def test_current_node_is_tapped_before_king(self):
        result, mocks = self.run_wait(
            finished=[False] * 4 + [True], current=self.current)

        self.assertTrue(result)
        self.task.tap_asset.assert_called_once_with(self.current)
        self.task.device.click.assert_not_called()
        mocks['maze_fight_boss'].assert_not_called()

    def test_king_is_used_when_current_node_is_absent(self):
        result, mocks = self.run_wait(current=None)

        self.assertTrue(result)
        mocks['maze_fight_boss'].assert_called_once_with()
        self.task.tap_asset.assert_not_called()
        self.task.device.click.assert_not_called()

    def test_boss_failure_is_not_reported_as_finished(self):
        result, mocks = self.run_wait(boss_result=False)

        self.assertFalse(result)
        mocks['maze_fight_boss'].assert_called_once_with()

    def test_repeated_still_frames_have_bounded_current_node_taps(self):
        result, mocks = self.run_wait(current=self.current)

        self.assertTrue(result)
        self.assertEqual(self.task.tap_asset.call_count, MAZE_CURRENT_NODE_TRIES)
        self.assertTrue(all(
            call_args[0][0] is self.current
            for call_args in self.task.tap_asset.call_args_list
        ))
        self.task.device.click.assert_not_called()
        mocks['maze_fight_boss'].assert_called_once_with()

    def test_small_animation_diff_does_not_reset_current_node_budget(self):
        from module.lostsword.maze_run import MAZE_MOVE_DIFF, MAZE_STILL_DIFF

        still = np.zeros((720, 1280, 3), np.uint8)
        flicker = np.full((720, 1280, 3), 6, np.uint8)
        # 6.0 mean diff: resets "still" but is not real camera movement.
        self.assertTrue(MAZE_STILL_DIFF <= 6.0 < MAZE_MOVE_DIFF)
        frames = ([still] * 4 + [flicker] + [flicker] * 3
                  + [still] + [still] * 3 + [flicker] + [flicker] * 3
                  + [still] * 4)

        def loop():
            for image in frames:
                self.task.device.image = image
                yield

        self.task.loop = loop
        mocks = {
            'maze_finished': Mock(side_effect=[False] * 16 + [True]),
            'maze_answer_overlay': Mock(return_value=False),
            'maze_choice_appear': Mock(return_value=False),
            'maze_current_node': Mock(return_value=self.current),
            'maze_fight_boss': Mock(return_value=True),
        }
        with patch.multiple(self.task, **mocks):
            result = self.task.maze_wait_finish()

        self.assertTrue(result)
        self.assertEqual(self.task.tap_asset.call_count, MAZE_CURRENT_NODE_TRIES)
        mocks['maze_fight_boss'].assert_called_once_with()

    def test_map_movement_resets_current_node_budget(self):
        still = np.zeros((720, 1280, 3), np.uint8)
        moved = np.full((720, 1280, 3), 255, np.uint8)
        frames = [still] * 4 + [moved] * 4 + [still] * 4 + [moved] * 5

        def loop():
            for image in frames:
                self.task.device.image = image
                yield

        self.task.loop = loop
        mocks = {
            'maze_finished': Mock(side_effect=[False] * 16 + [True]),
            'maze_answer_overlay': Mock(return_value=False),
            'maze_choice_appear': Mock(return_value=False),
            'maze_current_node': Mock(return_value=self.current),
            'maze_fight_boss': Mock(return_value=True),
        }
        with patch.multiple(self.task, **mocks):
            result = self.task.maze_wait_finish()

        self.assertTrue(result)
        self.assertEqual(self.task.tap_asset.call_count, 4)
        self.task.device.click.assert_not_called()
        mocks['maze_fight_boss'].assert_not_called()

    def test_overlay_cannot_bypass_the_timeout(self):
        # Every frame answers an overlay, so the old check at the end of the
        # body was never reached and the loop had no time limit left.
        frames = []

        def loop():
            for index in range(32):
                frames.append(index)
                yield

        self.task.loop = loop
        mocks = {
            'maze_finished': Mock(return_value=False),
            'maze_answer_overlay': Mock(return_value=True),
            'maze_choice_appear': Mock(return_value=False),
        }
        with patch.multiple(self.task, **mocks), patch(
                'module.lostsword.maze_run.Timer',
                LostswordMazeBossResultTest.ReachedTimer):
            self.assertFalse(self.task.maze_wait_finish())

        self.assertEqual(len(frames), 1)


if __name__ == '__main__':
    unittest.main()
