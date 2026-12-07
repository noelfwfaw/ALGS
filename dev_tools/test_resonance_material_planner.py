"""Offline material planner replay, scheduling and WebUI regressions."""

import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

from module.base.utils import load_image
from module.config import server
from module.exception import GameStuckError
from module.resonance import material_plan


FIXTURES = Path(__file__).parent / 'fixtures' / 'resonance' / 'material_planner'
DAY = '2026-12-07'
NOW = datetime(2026, 12, 7, 5, 0, tzinfo=material_plan.SERVER_TZ)
PROGRESS = 'Gui.ResonanceMaterialPlanner.'


class MaterialPlannerTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def make_task(self, targets='GoldPart=2\nStudyWick=200\nDragonSpine=5', items='none'):
        from module.resonance import material_planner

        task = material_planner.ResonanceMaterialPlanner.__new__(material_planner.ResonanceMaterialPlanner)
        task.config = Mock(config_name='test')
        task.config.cross_get.side_effect = lambda key, default: items if key.endswith('UseClarityItem') else targets
        task.ui_ensure = Mock()
        task.select_category = Mock()
        task.ui_goto_main = Mock()
        task.scan_material = Mock()
        task.read_remaining = Mock()
        directory = self.enter_context_compat(TemporaryDirectory())
        path = Path(directory) / 'test.json'
        for module in (material_plan, material_planner):
            self.enter_context_compat(patch.object(module, 'state_path', return_value=path))
        self.clock = self.enter_context_compat(patch.object(material_planner, 'dispatch_day', return_value=DAY))
        self.now = self.enter_context_compat(patch.object(material_planner, 'dispatch_time', return_value=NOW))
        return task

    def enter_context_compat(self, context):
        value = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return value

    def test_targets_follow_input_order_and_validate_four_languages(self):
        for count, alias in enumerate(material_plan.MATERIALS['StudyWick'][2:], 1):
            targets, error = material_plan.parse_targets(f'{alias}={count}\nGoldPart=4')
            self.assertIsNone(error)
            self.assertEqual(list(targets.items()), [('StudyWick', count), ('GoldPart', 4)])
        self.assertEqual(material_plan.parse_targets('StudyWick=2\n笃学灯芯=3'), ({}, 2))
        self.assertEqual(material_plan.parse_targets('GoldPart=0'), ({}, 1))

    def test_0500_belongs_to_the_new_game_day(self):
        before = NOW - timedelta(seconds=1)
        self.assertEqual(material_plan.dispatch_day(before), '2026-12-06')
        self.assertEqual(material_plan.dispatch_day(NOW), DAY)
        self.assertEqual(material_plan.next_reset(before), NOW.astimezone().replace(tzinfo=None))

    def test_daily_run_skips_completed_material_and_never_scans_a_later_pending_one(self):
        task = self.make_task()
        task.scan_material.side_effect = [2, 167, 200, 5]
        task.read_remaining.return_value = 2
        task.farm_material = Mock(return_value='Verify')
        task.run()
        task.run()
        self.assertEqual(task.scan_material.call_args_list, [call('GoldPart'), call('StudyWick')])
        task.farm_material.assert_called_once_with('StudyWick', 2, DAY)
        reset = datetime(2026, 12, 8, 5, 0, tzinfo=material_plan.SERVER_TZ).astimezone().replace(tzinfo=None)
        self.assertEqual(task.config.task_delay.call_args_list, [call(target=reset, task=material_plan.TASK)] * 2)
        self.clock.return_value = '2026-12-08'
        self.now.return_value = NOW + timedelta(days=1)
        task.run()
        self.assertEqual(task.scan_material.call_args_list,
                         [call('GoldPart'), call('StudyWick'), call('StudyWick'), call('DragonSpine')])
        self.assertEqual(task.farm_material.call_count, 1)
        self.assertEqual(material_plan.load_progress('test')['materials']['DragonSpine']['owned'], 5)

    def test_exhausted_daily_counter_stops_without_battle(self):
        task = self.make_task()
        task.scan_material.return_value = 0
        task.read_remaining.return_value = 0
        task.farm_material = Mock()
        task.run()
        task.scan_material.assert_called_once_with('GoldPart')
        task.farm_material.assert_not_called()
        self.assertEqual(material_plan.load_progress('test')['status'], 'NoAttempts')

    def test_wick_prefers_think_and_validates_consumption_against_game_counter(self):
        for mode, start, after, status in (
            ('none', 'no_clarity', None, 'NoClarity'),
            ('lollipop_gum', 'started', 2, 'Verify'),
            ('all', 'started', 3, None),
        ):
            with self.subTest(mode=mode):
                task = self.make_task(items=mode)
                task.find_stage = Mock(return_value=('Think', {'Think', 'Report'}))
                task.start_battle = Mock(return_value=start)
                task.wait_for_victory = Mock()
                task.read_remaining.return_value = after
                if status is None:
                    with self.assertRaises(GameStuckError):
                        task.farm_material('StudyWick', 3, DAY)
                else:
                    self.assertEqual(task.farm_material('StudyWick', 3, DAY), status)
                task.find_stage.assert_called_once_with('siege', 'Think')
                task.start_battle.assert_called_once_with(clarity_mode=mode)
                self.assertEqual(task.wait_for_victory.call_count, int(after is not None))

    def test_takeover_only_skips_siege_and_releases_it_when_complete(self):
        from module.resonance.operations import ResonanceOperations

        task = self.make_task(targets='GoldPart=2')
        config = task.config
        config.is_task_enabled.return_value = True
        config.ResonanceOperations_SiegeRuns, config.ResonanceOperations_SiegeStage = 3, 'Order'
        config.ResonanceOperations_SupplyRuns, config.ResonanceOperations_SupplyStage = 2, 'Auto'
        config.ResonanceOperations_WeeklyRuns = 1
        task.run_category = Mock()
        ResonanceOperations.run(task)
        self.assertEqual(task.run_category.call_args_list, [call('supply', 2, 'Auto'), call('weekly', 1, 'Blind_Box')])
        material_plan.save_progress('test', {'materials': {'GoldPart': {'owned': 2}}})
        self.assertFalse(material_plan.planner_owns_siege(config))

    def test_original_popup_counts_and_all_reward_positions(self):
        from module.resonance import assets
        from module.resonance.material_planner import read_owned, reward_button

        stocks = (0, 20, 0, 0, 0, 3, 48, 12, 15, 0, 1, 0, 1, 6, 5, 0, 167, 0, 3, 72, 3, 0, 0, 12, 1, 0)
        stage_shots = dict(zip(
            ('Order', 'Blade', 'Lantern', 'Material', 'Knight', 'Think', 'Report', 'Large', 'Total'),
            ('020833', '020833', '020837', '020837', '020842', '020842', '020846', '020846', '020850'),
        ))
        for (key, (stage, slot, *_)), stock in zip(material_plan.MATERIALS.items(), stocks):
            with self.subTest(key=key):
                popup = load_image(FIXTURES / (key + '.png'))
                wrong_key = 'FireControl' if key == 'StudyWick' else 'StudyWick'
                self.assertIsNone(read_owned(popup, wrong_key))
                self.assertEqual(read_owned(popup, key), stock)
                hub = load_image(FIXTURES / ('siege_' + stage_shots[stage] + '.png'))
                self.assertTrue(assets.OP_HUB.match(hub, offset=(5, 5)))
                self.assertTrue(assets.OP_EMPTY.match(hub, offset=(2, 2)))
                target = reward_button(hub, stage, slot)
                self.assertIsNotNone(target)

    def test_webui_progress_in_four_languages(self):
        from module.webui import lang
        from module.webui.app import AlasGUI

        progress = {
            'day': DAY, 'active': 'StudyWick', 'status': 'Verify',
            'materials': {'GoldPart': {'owned': 2}, 'StudyWick': {'owned': 167}},
        }
        for language in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            strings = lang._load(language)
            with self.subTest(language=language), \
                    patch('module.webui.app.t', side_effect=lambda key, **kw: strings[key].format(**kw)), \
                    patch('module.webui.app.clear'), patch('module.webui.app.use_scope', return_value=nullcontext()), \
                    patch('module.webui.app.put_table') as table:
                AlasGUI._render_resonance_material_progress(
                    None, 'GoldPart=2\nStudyWick=200\nDragonSpine=5', progress, DAY,
                )
                rows = table.call_args[0][0]
                self.assertEqual(rows[0][2:], ['2', '2', strings[PROGRESS + 'Complete']])
                self.assertEqual(rows[1][2:], ['167', '200', strings[PROGRESS + 'Verify']])
                self.assertEqual(rows[2][2:], ['—', '5', strings[PROGRESS + 'Queued']])
                for material in material_plan.MATERIALS:
                    self.assertIn(PROGRESS + material, strings)

    def test_scan_clicks_reward_then_closes_only_after_two_matching_reads(self):
        from module.resonance import assets
        from module.resonance.material_planner import ResonanceMaterialPlanner

        task = ResonanceMaterialPlanner.__new__(ResonanceMaterialPlanner)
        hub = load_image(FIXTURES / 'siege_020842.png')
        wrong_popup = load_image(FIXTURES / 'FireControl.png')
        expected_popup = load_image(FIXTURES / 'StudyWick.png')
        task.device = Mock(image=hub)
        task.interval_timer = {}
        frames = iter([wrong_popup, expected_popup, expected_popup, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        self.assertEqual(task.scan_material('StudyWick'), 167)
        reward, close = [args[0] for args, _ in task.device.click.call_args_list]
        self.assertEqual(reward.button, (768, 486, 788, 510))
        self.assertEqual(close, assets.OP_MATERIAL_CLOSE)


if __name__ == '__main__':
    unittest.main()
