"""Offline unit tests for Hazeworld weekly 「装甲进阶」 (`HazeworldArmor`)."""

import datetime as dt
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server

_IMPORT_SERVER = server.server
try:
    server.set_server('hazeworld')

    from module.hazeworld import armor as armor_mod  # noqa: E402
    from module.hazeworld import assets  # noqa: E402
    from module.hazeworld.armor import (ARMOR_STAGE_OCR, ARMOR_WEEKLY,  # noqa: E402
                                        HazeworldArmor, armor_retry_minutes,
                                        plan_armor_runs)
    from module.hazeworld.core import CORE_COST, CORE_STAMINA  # noqa: E402
    from module.hazeworld.hazeworld_ui import (HazeworldUI, page_armor,  # noqa: E402
                                               page_battle_resource, page_core,
                                               page_main)
    from module.hazeworld.schedule import next_week_refresh  # noqa: E402
finally:
    server.set_server(_IMPORT_SERVER)


SHOT_RESOURCE = 'screenshots/hazeworld/armor/01_resource.png'
SHOT_NIAI = 'screenshots/hazeworld/armor/02_niai.png'
SHOT_SOBEK = 'screenshots/hazeworld/armor/03_sobek.png'
SHOT_LEVIATHAN = 'screenshots/hazeworld/armor/04_leviathan.png'


def _make_armor_task(
    niai_count=2, niai_diff='Hell',
    sobek_count=3, sobek_diff='Hell',
    levi_count=0, levi_diff='Hell',
    core_enable=True, snow_enable=True,
    core_next=None, snow_next=None,
):
    task = HazeworldArmor.__new__(HazeworldArmor)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.device.stuck_record_clear = Mock()
    soon = dt.datetime.now() + dt.timedelta(minutes=15)
    task.config = SimpleNamespace(
        HazeworldArmor_NiaiCount=niai_count,
        HazeworldArmor_NiaiDifficulty=niai_diff,
        HazeworldArmor_SobekCount=sobek_count,
        HazeworldArmor_SobekDifficulty=sobek_diff,
        HazeworldArmor_LeviathanCount=levi_count,
        HazeworldArmor_LeviathanDifficulty=levi_diff,
        Scheduler_ServerUpdate='05:00',
        data={
            'HazeworldCore': {
                'Scheduler': {
                    'Enable': core_enable,
                    'NextRun': core_next if core_next is not None else soon,
                },
            },
            'HazeworldSnowstorm': {
                'Scheduler': {
                    'Enable': snow_enable,
                    'NextRun': snow_next if snow_next is not None else soon,
                },
            },
        },
        task_delay=Mock(),
    )
    task.interval_timer = {}
    return task


class TestPlanAndSchedule(unittest.TestCase):
    def test_plan_armor_runs_full_and_partial_weeks(self):
        counts = [('Niai', 2), ('Sobek', 3), ('Leviathan', 0)]
        self.assertEqual(plan_armor_runs(counts, 5), [('Niai', 2), ('Sobek', 3)])
        self.assertEqual(plan_armor_runs(counts, 4), [('Niai', 1), ('Sobek', 3)])
        self.assertEqual(plan_armor_runs(counts, 3), [('Sobek', 3)])
        self.assertEqual(plan_armor_runs(counts, 2), [('Sobek', 2)])
        self.assertEqual(plan_armor_runs(counts, 0), [])

        # Earlier configured runs already cover what was used (used = 2 >= 2)
        self.assertEqual(plan_armor_runs([('Niai', 2), ('Sobek', 0), ('Leviathan', 0)], 3), [])
        # Config total exceeding 5 gets capped to remaining weekly cap
        self.assertEqual(
            plan_armor_runs([('Niai', 3), ('Sobek', 3), ('Leviathan', 3)], 5),
            [('Niai', 3), ('Sobek', 2)],
        )

    def test_next_week_refresh_handles_monday_edges(self):
        # Monday 04:59 (before 05:00 reset) targets today at 05:00.
        self.assertEqual(
            next_week_refresh(dt.datetime(2026, 11, 30, 4, 59)),
            dt.datetime(2026, 11, 30, 5, 0),
        )
        # Monday 05:00 targets next Monday 05:00.
        self.assertEqual(
            next_week_refresh(dt.datetime(2026, 11, 30, 5, 0)),
            dt.datetime(2026, 12, 7, 5, 0),
        )
        # Sunday 23:00 targets tomorrow Monday 05:00.
        self.assertEqual(
            next_week_refresh(dt.datetime(2026, 12, 6, 23, 0)),
            dt.datetime(2026, 12, 7, 5, 0),
        )

    def test_armor_retry_minutes_bounds(self):
        self.assertEqual(armor_retry_minutes(None, 40), armor_mod.RETRY_FALLBACK_MINUTES)
        # Missing 17 stamina -> 17*6 + 5 = 107 minutes
        self.assertEqual(armor_retry_minutes(23, 40), 107)
        # Tiny deficit is floored to 30m; huge deficit is capped at 240m
        self.assertEqual(armor_retry_minutes(39, 40), armor_mod.RETRY_MIN_MINUTES)
        self.assertEqual(armor_retry_minutes(0, 100), armor_mod.RETRY_MAX_MINUTES)


class TestArmorScreenshotsAndRegistration(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('hazeworld')

    def test_registration_page_order_and_links(self):
        from algs import AlGS
        from module.config.config_manual import ManualConfig

        priority = [p.strip() for p in ManualConfig.SCHEDULER_PRIORITY.split('>')]
        self.assertIn('HazeworldArmor', priority)
        self.assertLess(priority.index('HazeworldArmor'), priority.index('HazeworldCore'))
        self.assertLess(priority.index('HazeworldArmor'), priority.index('HazeworldSnowstorm'))
        self.assertTrue(callable(getattr(AlGS, 'hazeworld_armor', None)))

        # page_armor must precede page_core because both render CORE_BTN_SWEEP.
        self.assertLess(HazeworldUI.pages.index(page_armor), HazeworldUI.pages.index(page_core))
        self.assertIn(page_armor, page_battle_resource.links)
        self.assertIn(page_main, page_armor.links)
        self.assertIn(page_battle_resource, page_armor.links)

    def test_templates_and_ocrs_on_captured_screenshots(self):
        shots = (SHOT_RESOURCE, SHOT_NIAI, SHOT_SOBEK, SHOT_LEVIATHAN)
        if not all(os.path.exists(p) for p in shots):
            self.skipTest('Hazeworld armor screenshots not present')

        res_img = load_image(SHOT_RESOURCE)
        niai_img = load_image(SHOT_NIAI)
        sobek_img = load_image(SHOT_SOBEK)
        levi_img = load_image(SHOT_LEVIATHAN)

        ui = HazeworldUI.__new__(HazeworldUI)
        ui.device = Mock()

        ui.device.image = res_img
        self.assertTrue(ui.appear(assets.BATTLE_ARMOR_ENTRY))
        self.assertIs(ui.ui_get_current_page(skip_first_screenshot=False), page_battle_resource)

        for name, img, active_btn, has_sweep, expected_stage in (
            ('Niai', niai_img, assets.CORE_TYPE_LIFE, True, 5),
            ('Sobek', sobek_img, assets.CORE_TYPE_ATTACK, True, 5),
            ('Leviathan', levi_img, assets.CORE_TYPE_ARMOR, False, 2),
        ):
            with self.subTest(boss=name):
                ui.device.image = img
                self.assertIs(ui.ui_get_current_page(skip_first_screenshot=False), page_armor)
                self.assertTrue(ui.appear(assets.ARMOR_WEEKLY_LABEL, offset=(20, 20)))
                self.assertEqual(ui.appear(assets.CORE_BTN_SWEEP), has_sweep)
                for btn in (assets.CORE_TYPE_LIFE, assets.CORE_TYPE_ATTACK, assets.CORE_TYPE_ARMOR):
                    self.assertEqual(ui.appear(btn, offset=(5, 5)), btn is active_btn)

                left, _, total = ARMOR_WEEKLY.ocr(img)
                self.assertEqual((left, total), (0, 5))

                task = _make_armor_task()
                task.device.image = img
                self.assertEqual(task.armor_current_stage(), expected_stage)

                stamina_cur, _, _ = CORE_STAMINA.ocr(img)
                cost = CORE_COST.ocr(img)
                self.assertEqual((stamina_cur, cost), (23, 40))


class TestHazeworldArmorRun(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('hazeworld')

    def test_weekly_done_delays_to_next_week_without_deferring(self):
        task = _make_armor_task()
        task.ui_ensure = Mock()
        task.ui_wait_loading = Mock()
        task.wait_until_settled = Mock(return_value=True)
        task.armor_weekly_left = Mock(return_value=0)
        task.ui_goto_main = Mock()

        next_mon = dt.datetime(2026, 12, 7, 5, 0)
        with patch('module.hazeworld.armor.next_week_refresh', return_value=next_mon):
            task.run()

        task.config.task_delay.assert_called_once_with(target=next_mon)

    def test_stamina_short_reschedules_and_defers_core_and_snowstorm(self):
        fixed_now = dt.datetime(2026, 12, 3, 21, 0)
        soon = fixed_now + dt.timedelta(minutes=15)
        task = _make_armor_task(
            niai_count=2, sobek_count=3, levi_count=0,
            core_next=soon, snow_next=soon,
        )
        task.ui_ensure = Mock()
        task.ui_wait_loading = Mock()
        task.wait_until_settled = Mock(return_value=True)
        # Before loop: 3/5 left -> Sobek x3 planned; after sweep stops short: 2/5 left
        task.armor_weekly_left = Mock(side_effect=[3, 2])
        task.armor_select_boss = Mock(return_value=True)
        task.armor_select_stage = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        task.armor_sweep_boss = Mock(return_value=(1, True, 23, 40))
        task.ui_goto_main = Mock()

        with patch('module.hazeworld.armor.datetime') as mock_dt:
            mock_dt.now.return_value = fixed_now
            task.run()

        # wait_min for (23, 40) = (40 - 23)*6 + 5 = 107m
        expected_retry = fixed_now + dt.timedelta(minutes=107)
        expected_defer = expected_retry + dt.timedelta(minutes=armor_mod.DEFER_MARGIN_MINUTES)
        calls = task.config.task_delay.call_args_list
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0][1], {'target': expected_retry})
        self.assertEqual(calls[1][1], {'target': expected_defer, 'task': 'HazeworldCore'})
        self.assertEqual(calls[2][1], {'target': expected_defer, 'task': 'HazeworldSnowstorm'})

    def test_disabled_or_already_later_tasks_are_not_deferred(self):
        far_future = dt.datetime(2026, 12, 4, 17, 0)
        task = _make_armor_task(core_enable=False, snow_enable=True, snow_next=far_future)
        fixed_now = dt.datetime(2026, 12, 3, 21, 0)
        task.armor_defer_lower_priority(fixed_now + dt.timedelta(minutes=60))
        task.config.task_delay.assert_not_called()

    def test_weekly_completion_after_sweep_delays_to_next_week(self):
        task = _make_armor_task(niai_count=2, sobek_count=3, levi_count=0)
        task.ui_ensure = Mock()
        task.ui_wait_loading = Mock()
        task.wait_until_settled = Mock(return_value=True)
        task.armor_weekly_left = Mock(side_effect=[5, 0])
        task.armor_select_boss = Mock(return_value=True)
        task.armor_select_stage = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        task.armor_sweep_boss = Mock(side_effect=[(2, False, 180, 40), (3, False, 60, 40)])
        task.ui_goto_main = Mock()

        next_mon = dt.datetime(2026, 12, 7, 5, 0)
        with patch('module.hazeworld.armor.next_week_refresh', return_value=next_mon):
            task.run()

        self.assertEqual(task.armor_sweep_boss.call_args_list[0][0], (2,))
        self.assertEqual(task.armor_sweep_boss.call_args_list[1][0], (3,))
        task.config.task_delay.assert_called_once_with(target=next_mon)

    def test_uncleared_boss_without_sweep_button_skips_to_tomorrow(self):
        task = _make_armor_task(niai_count=0, sobek_count=0, levi_count=2, levi_diff='Normal')
        task.ui_ensure = Mock()
        task.ui_wait_loading = Mock()
        task.wait_until_settled = Mock(return_value=True)
        task.armor_weekly_left = Mock(side_effect=[5, 5])
        task.armor_select_boss = Mock(return_value=True)
        task.armor_select_stage = Mock(return_value=True)
        task.appear = Mock(return_value=False)
        task.armor_sweep_boss = Mock()
        task.ui_goto_main = Mock()

        task.run()

        task.armor_sweep_boss.assert_not_called()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_armor_sweep_boss_counts_overflowed_stamina_accurately(self):
        # Repro 2026-12-21: 310/261 -> 230/261 (spent 80 = 2 runs) must NOT trigger a 3rd Niai run.
        task = _make_armor_task(niai_count=2, sobek_count=3)
        task.core_stamina = Mock(side_effect=[(310, 40), (230, 40)])
        task.core_sweep = Mock(return_value=True)

        swept, short, last_cur, last_cost = task.armor_sweep_boss(2)
        self.assertEqual((swept, short, last_cur, last_cost), (2, False, 230, 40))
        task.core_sweep.assert_called_once_with(2)


if __name__ == '__main__':
    unittest.main()
