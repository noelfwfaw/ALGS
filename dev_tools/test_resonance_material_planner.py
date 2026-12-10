"""Offline material planner replay, scheduling and WebUI regressions."""

import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

import cv2
import numpy as np

from module.base.utils import crop, load_image
from module.config import server
from module.exception import GameStuckError
from module.resonance import material_plan


FIXTURES = Path(__file__).parent / 'fixtures' / 'resonance' / 'material_planner'
DAY = '2026-12-07'
NOW = datetime(2026, 12, 7, 5, 0, tzinfo=material_plan.SERVER_TZ)
PROGRESS = 'Gui.ResonanceMaterialPlanner.'


def planner_config(enabled=True, next_run=None):
    task = material_plan.TASK
    return {task: {'Scheduler': {'Enable': enabled, 'NextRun': next_run or datetime(2099, 1, 1)}}}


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

    def test_daily_run_rescans_pending_inventory_after_reset(self):
        task = self.make_task()
        task.scan_material.side_effect = [2, 167, 200, 5]
        task.read_remaining.return_value = 2
        task.farm_material = Mock(return_value=('NoClarity', 167))
        task.run()
        task.run()
        self.assertEqual(task.scan_material.call_args_list, [call('GoldPart'), call('StudyWick')])
        task.farm_material.assert_called_once_with('StudyWick', 167, 2, DAY)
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

    def test_queue_recheck_only_advances_enabled_future_schedule(self):
        self.make_task()
        for enabled, due, advances in ((True, False, True), (False, False, False), (True, True, False)):
            with self.subTest(enabled=enabled, due=due):
                initial = datetime(2020, 1, 1) if due else datetime(2099, 1, 1)
                config = planner_config(enabled, initial)
                updater = Mock()
                updater.read_file.return_value = config
                before = datetime.now().replace(microsecond=0)
                material_plan.queue_recheck('test', updater)
                self.assertTrue(material_plan.pending_recheck('test', {}))
                scheduler = config[material_plan.TASK]['Scheduler']
                self.assertIs(scheduler['Enable'], enabled)
                if advances:
                    updater.write_file.assert_called_once_with('test', config)
                    self.assertLessEqual(before, scheduler['NextRun'])
                    self.assertLessEqual(scheduler['NextRun'], datetime.now())
                else:
                    updater.write_file.assert_not_called()
                    self.assertEqual(scheduler['NextRun'], initial)

    def test_recheck_farms_spent_stock_and_restores_daily_cache(self):
        task = self.make_task(targets='GoldPart=2\nStudyWick=5\nDragonSpine=5')
        material_plan.save_progress('test', {'day': DAY, 'materials': {
            'GoldPart': {'owned': 2, 'day': DAY},
            'StudyWick': {'owned': 200, 'day': DAY},
            'DragonSpine': {'owned': 12, 'day': DAY},
        }})
        updater = Mock()
        updater.read_file.return_value = planner_config()
        task.config.is_task_enabled.return_value = True
        self.assertFalse(material_plan.planner_owns_siege(task.config))
        material_plan.queue_recheck('test', updater)
        self.assertTrue(material_plan.planner_owns_siege(task.config))
        # First target is still complete. The second was spent and now targets five.
        task.scan_material.side_effect = [2, 1]
        task.read_remaining.return_value = 1
        task.farm_material = Mock(return_value=('Pending', 4))
        task.run()
        task.run()
        task.farm_material.assert_called_once_with('StudyWick', 1, 1, DAY)
        self.assertEqual(task.scan_material.call_args_list, [call('GoldPart'), call('StudyWick')])
        progress = material_plan.load_progress('test')
        self.assertEqual(material_plan.owned_count(progress, 'StudyWick'), 4)
        self.assertEqual(progress['status'], 'NoAttempts')
        self.assertIsNone(material_plan.pending_recheck('test', progress))

        self.clock.return_value = '2026-12-08'
        self.now.return_value = NOW + timedelta(days=1)
        task.scan_material.side_effect = [5]
        task.run()
        self.assertEqual(task.scan_material.call_args_list, [call('GoldPart'), call('StudyWick'), call('StudyWick')])
        self.assertFalse(material_plan.planner_owns_siege(task.config))

    def test_request_during_run_survives_and_refreshes_stock_at_zero_attempts(self):
        task = self.make_task(targets='StudyWick=5')
        updater = Mock()
        updater.read_file.side_effect = lambda _name: planner_config()
        material_plan.queue_recheck('test', updater)
        first = material_plan.pending_recheck('test', {})

        def request_during_scan(_key):
            material_plan.queue_recheck('test', updater)
            return 5

        task.scan_material.side_effect = request_during_scan
        task.run()
        progress = material_plan.load_progress('test')
        self.assertEqual(progress['rechecked'], first)
        self.assertTrue(material_plan.pending_recheck('test', progress))
        task.scan_material.side_effect = None
        task.scan_material.return_value = 0
        task.read_remaining.return_value = 0
        task.farm_material = Mock()
        task.run()
        task.farm_material.assert_not_called()
        progress = material_plan.load_progress('test')
        self.assertEqual(progress['status'], 'NoAttempts')
        self.assertEqual(material_plan.owned_count(progress, 'StudyWick'), 0)
        self.assertIsNone(material_plan.pending_recheck('test', progress))

    def test_failed_recheck_keeps_request(self):
        task = self.make_task(targets='StudyWick=5')
        updater = Mock()
        updater.read_file.return_value = planner_config()
        material_plan.queue_recheck('test', updater)
        task.scan_material.side_effect = GameStuckError('could not read stock')
        with self.assertRaises(GameStuckError):
            task.run()
        self.assertTrue(material_plan.pending_recheck('test', material_plan.load_progress('test')))

    def test_wick_prefers_think_and_validates_consumption_against_game_counter(self):
        for mode, start, after, status in (
            ('none', 'no_clarity', None, 'NoClarity'),
            ('lollipop_gum', 'started', 2, 'Pending'),
            ('all', 'started', 3, None),
        ):
            with self.subTest(mode=mode):
                task = self.make_task(items=mode)
                task.find_stage = Mock(return_value=('Think', {'Think', 'Report'}))
                task.start_battle = Mock(return_value=start)
                task.wait_for_victory = Mock(side_effect=lambda on_victory: on_victory() or 'victory')
                task.read_remaining.return_value = after
                with patch('module.resonance.material_planner.scan_rewards', return_value={'StudyWick': 2}):
                    if status is None:
                        with self.assertRaises(GameStuckError):
                            task.farm_material('StudyWick', 167, 3, DAY)
                    else:
                        self.assertEqual(task.farm_material('StudyWick', 167, 3, DAY),
                                         (status, 169 if after is not None else 167))
                task.find_stage.assert_called_once_with('siege', 'Think')
                task.start_battle.assert_called_once_with(clarity_mode=mode)
                self.assertEqual(task.wait_for_victory.call_count, int(after is not None))

    def test_zero_drop_consumes_one_attempt_and_completed_target_switches_same_day(self):
        task = self.make_task(targets='SlumberVine=2\nDragonSpine=5')
        task.scan_material.side_effect = [1, 3]
        task.read_remaining.side_effect = [3, 2, 1, 0]
        task.find_stage = Mock(side_effect=lambda category, stage: (stage, {stage}))
        task.start_battle = Mock(return_value='started')
        task.wait_for_victory = Mock(side_effect=lambda on_victory: on_victory() or 'victory')
        rewards = iter([{'CalamityVine': 1}, {'SlumberVine': 1}, {'DragonSpine': 1}])
        owned_before_battles = []

        def read_settlement(_):
            progress = material_plan.load_progress('test')
            owned_before_battles.append(material_plan.owned_count(progress, progress['active']))
            return next(rewards)

        with patch('module.resonance.material_planner.scan_rewards', side_effect=read_settlement):
            task.run()
            task.run()
        self.assertEqual(owned_before_battles, [1, 1, 3])
        self.assertEqual(task.scan_material.call_args_list, [call('SlumberVine'), call('DragonSpine')])
        self.assertEqual(task.find_stage.call_args_list,
                         [call('siege', 'Knight'), call('siege', 'Knight'), call('siege', 'Material')])
        progress = material_plan.load_progress('test')
        self.assertEqual(material_plan.owned_count(progress, 'SlumberVine'), 2)
        self.assertEqual(material_plan.owned_count(progress, 'DragonSpine'), 4)
        self.assertEqual(progress['status'], 'NoAttempts')

    def test_uncertain_scroll_reconciles_stock_after_counter_check(self):
        task = self.make_task()
        task.find_stage = Mock(return_value=('Think', {'Think'}))
        task.start_battle = Mock(return_value='started')
        task.wait_for_victory = Mock(side_effect=lambda on_victory: on_victory() or 'victory')
        task.read_remaining.return_value = 1
        task.scan_material.return_value = 168
        with patch('module.resonance.material_planner.scan_rewards', return_value=None):
            self.assertEqual(task.farm_material('StudyWick', 167, 2, DAY), ('Pending', 168))
        task.scan_material.assert_called_once_with('StudyWick')

    def test_settlement_scroll_overlaps_both_original_ends(self):
        from module.resonance.siege_rewards import REWARD_STRIP, read_rewards, reward_shift, scan_rewards
        from module.resonance.material_planner import ResonanceMaterialPlanner

        left, right = [load_image(FIXTURES / ('victory_' + side + '.png')) for side in ('left', 'right')]
        start, finish = [crop(frame, REWARD_STRIP) for frame in (left, right)]
        self.assertIsNone(reward_shift(start, finish))
        self.assertIsNone(read_rewards(start))
        self.assertIsNone(read_rewards(finish))
        # Only the ends were captured. Fill the missing shard/book edges for simulated small swipes.
        gap = np.zeros((96, 36, 3), dtype=np.uint8)
        gap[:, :10] = start[:, -2:-1]
        gap[:, 19:] = finish[:, 10:11]
        strip = np.concatenate((start, gap, finish), axis=1)
        strip[76:92, 509:518] = start[76:92, 300:309]
        strip[92:, 508:519] = start[92:, -2:-1]
        strip[:, 545:548] = finish[:, 10:11]
        width = start.shape[1]
        task = ResonanceMaterialPlanner.__new__(ResonanceMaterialPlanner)
        task.device = Mock(image=left)
        task.wait_until_still = Mock(return_value=True)
        x1, y1, x2, y2 = REWARD_STRIP
        middle = []
        for offset in (160, 320, 480):
            frame = left.copy()
            frame[y1:y2, x1:x2] = strip[:, offset:offset + width]
            middle.append(frame)
        frames = iter([*middle, right, right, right])
        task.device.swipe.side_effect = lambda *_args, **_kwargs: setattr(task.device, 'image', next(frames))
        rewards = scan_rewards(task)
        self.assertIsNotNone(rewards)
        self.assertEqual({key: rewards.get(key, 0) for key in ('SlumberVine', 'CalamityVine', 'DrowsyShell', 'StudyWick')},
                         {'SlumberVine': 1, 'CalamityVine': 1, 'DrowsyShell': 1, 'StudyWick': 0})
        self.assertEqual(task.device.swipe.call_count, 6)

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
        from module.resonance.siege_rewards import reward_material

        stocks = (0, 20, 0, 0, 0, 3, 48, 12, 15, 0, 1, 0, 1, 6, 5, 0, 167, 0, 3, 72, 3, 0, 0, 12, 1, 0)
        stage_shots = dict(zip(
            ('Order', 'Blade', 'Lantern', 'Material', 'Knight', 'Think', 'Report', 'Large', 'Total'),
            ('020833', '020833', '020837', '020837', '020842', '020842', '020846', '020846', '020850'),
        ))
        templates = {
            key: cv2.cvtColor(getattr(assets, 'TEMPLATE_OP_DROP_' + key.upper()).image, cv2.COLOR_RGB2GRAY)
            for key in material_plan.MATERIALS
        }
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
                template = getattr(assets, 'TEMPLATE_OP_DROP_' + key.upper())
                _, match = template.match_result(hub)
                x, y = match.button[:2]
                tile = cv2.resize(hub[y - 9:y + 63, x - 9:x + 63], (96, 96))
                self.assertEqual(reward_material(tile, templates), (key, True))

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
                    patch('module.webui.app.put_text') as put_text, \
                    patch('module.webui.app.put_table') as table:
                AlasGUI._render_resonance_material_progress(
                    None, 'GoldPart=2\nStudyWick=200\nDragonSpine=5', progress, DAY,
                )
                rows = table.call_args[0][0]
                self.assertEqual(rows[0][2:], ['2', '2', strings[PROGRESS + 'Complete']])
                self.assertEqual(rows[1][2:], ['167', '200', strings[PROGRESS + 'Verify']])
                self.assertEqual(rows[2][2:], ['—', '5', strings[PROGRESS + 'Queued']])
                put_text.assert_not_called()
                AlasGUI._render_resonance_material_progress(None, 'GoldPart=2', progress, DAY, recheck='request')
                put_text.assert_called_once_with(strings[PROGRESS + 'RecheckQueued'])
                for material in material_plan.MATERIALS:
                    self.assertIn(PROGRESS + material, strings)

    def test_webui_recheck_button_queues_current_profile_in_four_languages(self):
        from module.webui import app, lang

        self.make_task()
        gui = app.AlasGUI.__new__(app.AlasGUI)
        gui.alas_name = 'test'
        gui.alas_config = Mock()
        gui.alas_config.read_file.side_effect = lambda _name: planner_config()
        gui.task_handler = Mock()
        for language in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            strings = lang._load(language)
            with self.subTest(language=language), \
                    patch.object(app, 't', side_effect=strings.__getitem__), \
                    patch.object(app, 'put_button') as button, patch.object(app, 'put_scope'), \
                    patch.object(app, 'put_collapse'), patch.object(app, 'put_table'), \
                    patch.object(app, 'use_scope', return_value=nullcontext()), \
                    patch.object(gui, '_render_resonance_material_progress'), \
                    patch.object(app, 'toast') as toast:
                previous = material_plan.pending_recheck('test', {})
                gui._init_resonance_material_planner_card(planner_config())
                args, kwargs = button.call_args
                self.assertEqual(args, (strings[PROGRESS + 'Recheck'],))
                kwargs['onclick']()
                toast.assert_called_once_with(
                    strings[PROGRESS + 'RecheckQueued'], duration=3, position='right', color='success',
                )
                self.assertNotEqual(material_plan.pending_recheck('test', {}), previous)
                with patch.object(material_plan, 'queue_recheck', side_effect=OSError), patch.object(app, 'logger'):
                    kwargs['onclick']()
                self.assertEqual(toast.call_args[0], (strings[PROGRESS + 'RecheckError'],))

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
