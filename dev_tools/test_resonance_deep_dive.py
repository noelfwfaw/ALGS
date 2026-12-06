import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from module.base.utils import load_image
from module.config import server
from module.exception import TaskFailed


FIXTURES = Path(__file__).with_name('fixtures') / 'resonance' / 'deep_dive'


class TestResonanceDeepDive(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_move_and_rotation_are_independent_actions(self):
        from module.resonance.deep_dive_cube import cube_actions, roll

        player = (1, 1, 2, 3)
        self.assertEqual(cube_actions(3, player, (1, 2, 2, 3), True, True)[0], ('move', 1, 1))
        self.assertEqual(cube_actions(3, player, (2, 0, 1, 1), True, True)[0], ('rotate', 0, 1))
        self.assertEqual(cube_actions(3, player, (2, 0, 1, 1), False, True)[0], ('rotate', 0, 1))
        self.assertEqual(roll(roll(player, 0, 2, 1, 3), 0, 2, -1, 3), player)
        self.assertTrue(cube_actions(4, (0, 0, 3, 3), (3, 3, 3, 3), True, True))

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

    def test_hidden_singularity_scan_checks_both_swipes_and_resets_view(self):
        from module.resonance import deep_dive

        task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
        task.device = Mock()
        task.interval_timer = {}
        task._node_started = 0
        task._scanned = task._scan_right = False
        task._see = lambda button: button in (deep_dive.a.DIVE_MOVE_DONE, deep_dive.a.DIVE_RESET_VIEW)
        task._press = Mock(return_value=True)
        task.image_crop = Mock()
        task.wait_until_still = Mock(return_value=True)
        with patch.multiple(deep_dive, cube_size=Mock(return_value=None), pawn=Mock(return_value=None),
                            singularity=Mock(side_effect=(None, None, ((345, 330), True)))):
            with patch.object(deep_dive.a.TEMPLATE_DIVE_TELEPORT, 'match_result', return_value=(0, None)):
                self.assertTrue(task.play_turn())
        self.assertEqual(task.device.swipe.call_count, 2)
        self.assertEqual(task._scan_direction, (1, -1))
        task._press.assert_called_once_with(deep_dive.a.DIVE_RESET_VIEW)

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

    def test_formation_list_requires_the_selected_tab(self):
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task.device.image = load_image(str(FIXTURES / 'formation_characters.png'))
        self.assertFalse(task.formation_list_open())
        task.device.image = load_image(str(FIXTURES / 'formation_list.png'))
        self.assertTrue(task.formation_list_open())

    def test_confirmed_auto_combat_ignores_spell_effects_until_next_battle(self):
        from module.resonance import assets as a
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task._press = Mock(return_value=True)
        task._see = lambda button, **kwargs: button in task.frame
        task.image_color_count = lambda button, *args, **kwargs: button in task.frame

        def frames(**kwargs):
            for frame in (
                    (a.OP_PAUSE, a.OP_AUTO_ON), (a.OP_PAUSE, a.OP_AUTO_OFF),
                    (a.DIVE_BATTLE_WIN,), (a.OP_PAUSE, a.OP_AUTO_OFF), (a.DIVE_HUB,)):
                task.frame = frame
                yield None

        task.loop = frames
        task.play_dive()

        self.assertEqual([call[0][0] for call in task._press.call_args_list], [a.DIVE_BATTLE_NEXT, a.OP_AUTO_OFF])

    @unittest.skipIf(os.environ.get('GITHUB_ACTIONS') == 'true',
                     'runner cnocr drops the settlement digits')
    def test_weekly_counter_and_settlement_use_salvage_points(self):
        from module.resonance.deep_dive import RUN_POINTS, WEEK_POINTS, parse_weekly_points

        week = load_image(str(FIXTURES / 'weekly_points.png'))
        settlement = load_image(str(FIXTURES / 'settlement.png'))
        self.assertEqual(parse_weekly_points(WEEK_POINTS.ocr(week)), (1200, 2400))
        self.assertEqual(RUN_POINTS.ocr(settlement), '1200')
        for malformed in ('', '1200', '2500/2400', 'O/2400', '0/0'):
            self.assertIsNone(parse_weekly_points(malformed))
        self.assertEqual(parse_weekly_points('0/2400'), (0, 2400))

    def test_weekly_counter_waits_for_transition_digits_to_settle(self):
        from module.resonance import deep_dive

        task = deep_dive.ResonanceDeepDive.__new__(deep_dive.ResonanceDeepDive)
        task.device = Mock()
        task._see = Mock(return_value=True)
        task.loop = Mock(return_value=range(5))
        with patch.object(deep_dive, 'monotonic', side_effect=(0.0, 0.1, 0.3, 0.42, 0.6, 1.0)):
            with patch.object(deep_dive.WEEK_POINTS, 'ocr', side_effect=('60/90', '60/90', *(['1800/2400'] * 3))):
                self.assertEqual(task.read_points(), (1800, 2400))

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

    def test_reward_is_clicked_once_and_confirmed_before_closing(self):
        task = self.replay_points(
            ('hub', 'claimable'), ('claimable', 'claimable', 'received', 'claimed', 'hub'))
        task.claim_points()
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['DIVE_REWARDS', 'DIVE_POINTS_CLAIM', 'LOGIN_REWARD', 'DIVE_DISMISS'])
        task.device.swipe.assert_not_called()

    def test_scrolls_to_a_claimable_reward_outside_the_initial_view(self):
        task = self.replay_points(('claimed',), ('received', 'claimed', 'hub'))
        task.device.swipe.side_effect = lambda *args, **kwargs: setattr(
            task.device, 'image', load_image(str(FIXTURES / 'points_claimable.png')))
        task.claim_points()
        task.device.swipe.assert_called_once()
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

    @staticmethod
    def replay_points(opening, closing):
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task.config = Mock()
        task.interval_timer = {}

        def frames(timeout):
            for name in opening if timeout == 15 else closing:
                task.device.image = load_image(str(FIXTURES / f'points_{name}.png'))
                yield task.device.image

        task.loop = frames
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
        task = self.make_task((600, 600, 600))

        with self.assertRaises(TaskFailed):
            task.run()

        self.assertEqual(task.play_dive.call_count, 2)
        task.config.task_delay.assert_called_once_with(minute=30)
        task.claim_points.assert_not_called()

    def test_target_above_current_week_limit_never_starts_a_dive(self):
        task = self.make_task((2400,))
        task.config.ResonanceDeepDive_TargetPoints = 2401

        with self.assertRaises(TaskFailed):
            task.run()

        task.prepare_dive.assert_not_called()
        task.config.task_delay.assert_called_once_with(minute=30)

    @staticmethod
    def make_task(points):
        from module.resonance.deep_dive import ResonanceDeepDive

        task = ResonanceDeepDive.__new__(ResonanceDeepDive)
        task.device = Mock()
        task.config = Mock(ResonanceDeepDive_TargetPoints=1800, ResonanceDeepDive_Depth='I',
                           ResonanceDeepDive_Strategy='guard', ResonanceDeepDive_Formation=1)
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
