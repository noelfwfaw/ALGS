"""Offline regressions for Hazeworld limited-time event 「风雪薄明」."""

import glob
import os
import unittest
from itertools import count
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from module.config import server

_IMPORT_SERVER = server.server
try:
    server.set_server('hazeworld')

    from module.hazeworld import assets  # noqa: E402
    from module.hazeworld.core import CORE_INTERVAL  # noqa: E402
    from module.hazeworld.hazeworld_ui import (HazeworldUI, page_main,  # noqa: E402
                                               page_snow_detail,
                                               page_snow_hub, page_snow_task,
                                               page_snow_trial)
    from module.hazeworld.snowstorm import (HazeworldSnowstorm,  # noqa: E402
                                            SNOW_ACH_TAB_AREA,
                                            SNOW_ACTIVITY_TAB_OFFSET,
                                            SNOW_BLUE_MIN_RATIO,
                                            SNOW_CLAIM_BTN_AREA,
                                            _blue_ratio)
finally:
    server.set_server(_IMPORT_SERVER)


def _load_resized(path):
    return np.array(Image.open(path).convert('RGB').resize((1280, 720), Image.LANCZOS))


def _new_task(difficulty='Hell', sweep_count=0):
    task = HazeworldSnowstorm.__new__(HazeworldSnowstorm)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.device.stuck_record_clear = Mock()
    task.config = SimpleNamespace(
        HazeworldSnowstorm_Difficulty=difficulty,
        HazeworldSnowstorm_SweepCount=sweep_count,
        Scheduler_ServerUpdate='05:00',
        task_delay=Mock(),
    )
    task.interval_timer = {}
    return task


def _blank_with(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for btn in buttons:
        btn.ensure_template()
        x1, y1, x2, y2 = btn.area
        canvas[y1:y2, x1:x2] = btn.image
    return canvas


class HazeworldSnowstormTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('hazeworld')
        for btn in (
            assets.SNOW_ACTIVITY_TAB, assets.SNOW_ENTER_BTN,
            assets.SNOW_BTN_NOTES, assets.SNOW_BTN_RUINS,
            assets.SNOW_TRIAL_TITLE, assets.SNOW_DIFF_EASY,
            assets.SNOW_DIFF_NORMAL, assets.SNOW_DIFF_HARD,
            assets.SNOW_DIFF_NIGHTMARE, assets.SNOW_DIFF_HELL,
            assets.SNOW_BTN_SWEEP, assets.SNOW_TASK_TITLE,
            assets.SNOW_TASK_TAB_ACH, assets.SNOW_TASK_CLAIM_ALL,
            assets.CORE_DIALOG_TITLE, assets.CORE_DIALOG_MAX,
            assets.CORE_DIALOG_START, assets.CORE_RESULT_CONFIRM,
            assets.REWARD_POPUP, assets.MAIN_BTN_BATTLE, assets.MAIN_ICON_MAIL,
            assets.BACK_ARROW,
        ):
            self.addCleanup(btn.clear_offset)

    def test_registration_page_graph_and_core_priority_ui_help(self):
        from algs import AlGS
        from module.config.config_manual import ManualConfig
        from module.config.deep import deep_get
        from module.config.utils import read_file

        priority = [p.strip() for p in ManualConfig.SCHEDULER_PRIORITY.split('>')]
        self.assertIn('HazeworldSnowstorm', priority)
        self.assertLess(priority.index('HazeworldCore'), priority.index('HazeworldSnowstorm'))
        self.assertTrue(callable(getattr(AlGS, 'hazeworld_snowstorm', None)))

        # Detail modal must precede trial list so its check wins over trial title.
        self.assertLess(
            HazeworldUI.pages.index(page_snow_detail),
            HazeworldUI.pages.index(page_snow_trial),
        )
        self.assertIn(page_snow_hub, HazeworldUI.pages)
        self.assertIn(page_snow_task, HazeworldUI.pages)
        self.assertIn(page_main, page_snow_hub.links)
        self.assertIn(page_snow_trial, page_snow_hub.links)
        self.assertIn(page_snow_task, page_snow_hub.links)

        tpl = read_file('./config/template.json')
        self.assertIn('HazeworldSnowstorm', tpl)
        self.assertEqual(deep_get(tpl, 'HazeworldSnowstorm.HazeworldSnowstorm.Difficulty'), 'Hell')
        self.assertEqual(deep_get(tpl, 'HazeworldSnowstorm.HazeworldSnowstorm.SweepCount'), 0)

        zh = read_file('./module/config/i18n/zh-CN.json')
        self.assertEqual(deep_get(zh, 'Task.HazeworldSnowstorm.name'), '限时活动·风雪薄明')
        self.assertIn('核心制造', deep_get(zh, 'Task.HazeworldSnowstorm.help'))
        self.assertIn('核心制造', deep_get(zh, 'HazeworldSnowstorm._info.help'))

    def test_real_snowstorm_screenshots_assets_and_ocr(self):
        shot_dir = 'screenshots/hazeworld/snowstorm'
        names = (
            '01_act_list.jpg', '02_act_sel.jpg', '03_snow_hub.jpg',
            '04_trial_list.jpg', '05_trial_det.jpg', '06_sweep_dlg.jpg',
            '07_sweep_res.jpg', '08_task_daily.jpg', '09_task_rew.jpg',
        )
        if not all(os.path.exists(os.path.join(shot_dir, n)) for n in names):
            self.skipTest('Local Snowstorm screenshots not present')

        imgs = {n: _load_resized(os.path.join(shot_dir, n)) for n in names}

        expected_hits = [
            (assets.SNOW_ACTIVITY_TAB, SNOW_ACTIVITY_TAB_OFFSET, {'01_act_list.jpg'}),
            (assets.SNOW_ENTER_BTN, (20, 20), {'02_act_sel.jpg'}),
            (assets.SNOW_BTN_NOTES, (20, 20), {'03_snow_hub.jpg'}),
            (assets.SNOW_BTN_RUINS, (20, 20), {'03_snow_hub.jpg'}),
            (assets.SNOW_TRIAL_TITLE, (20, 20), {'04_trial_list.jpg', '05_trial_det.jpg', '06_sweep_dlg.jpg'}),
            (assets.SNOW_DIFF_EASY, (20, 20), {'04_trial_list.jpg'}),
            (assets.SNOW_DIFF_NORMAL, (20, 20), {'04_trial_list.jpg'}),
            (assets.SNOW_DIFF_HARD, (20, 20), {'04_trial_list.jpg'}),
            (assets.SNOW_DIFF_NIGHTMARE, (20, 20), {'04_trial_list.jpg'}),
            (assets.SNOW_DIFF_HELL, (20, 20), {'04_trial_list.jpg'}),
            (assets.SNOW_BTN_SWEEP, (20, 20), {'05_trial_det.jpg'}),
            (assets.SNOW_TASK_TITLE, (20, 20), {'08_task_daily.jpg', '09_task_rew.jpg'}),
            (assets.SNOW_TASK_TAB_ACH, (20, 20), {'08_task_daily.jpg', '09_task_rew.jpg'}),
            (assets.SNOW_TASK_CLAIM_ALL, (20, 20), {'08_task_daily.jpg'}),
        ]
        for btn, off, owners in expected_hits:
            for n, im in imgs.items():
                with self.subTest(button=btn.name, frame=n):
                    self.assertEqual(btn.match(im, offset=off), n in owners)

        task = _new_task()
        task.device.image = imgs['04_trial_list.jpg']
        self.assertEqual(task.snow_read_page_stamina(), 68)
        task.device.image = imgs['05_trial_det.jpg']
        self.assertEqual(task.snow_ocr_detail_stamina(), (68, 25))

        x1, y1, x2, y2 = SNOW_CLAIM_BTN_AREA
        self.assertGreaterEqual(_blue_ratio(imgs['08_task_daily.jpg'][y1:y2, x1:x2]), SNOW_BLUE_MIN_RATIO)
        ax1, ay1, ax2, ay2 = SNOW_ACH_TAB_AREA
        self.assertLess(_blue_ratio(imgs['08_task_daily.jpg'][ay1:ay2, ax1:ax2]), SNOW_BLUE_MIN_RATIO)

        for shot_path in sorted(glob.glob('screenshots/hazeworld/*.png')):
            shot = np.array(Image.open(shot_path).convert('RGB'))
            if shot.shape != (720, 1280, 3):
                continue
            for btn, off, _ in expected_hits:
                with self.subTest(legacy=shot_path, button=btn.name):
                    self.assertFalse(btn.match(shot, offset=off))

    def test_full_flow_sweeps_difficulty_claims_notes_and_schedules_12h(self):
        act_list = _blank_with(assets.SNOW_ACTIVITY_TAB)
        act_sel = _blank_with(assets.SNOW_ENTER_BTN)
        hub = _blank_with(assets.SNOW_BTN_RUINS, assets.SNOW_BTN_NOTES, assets.CORE_BTN_HOME)
        trial = _blank_with(assets.SNOW_TRIAL_TITLE, assets.SNOW_DIFF_HARD)
        detail = _blank_with(assets.SNOW_TRIAL_TITLE, assets.SNOW_BTN_SWEEP)
        dlg = _blank_with(assets.CORE_DIALOG_TITLE, assets.CORE_DIALOG_MAX, assets.CORE_DIALOG_START)
        res = _blank_with(assets.CORE_RESULT_CONFIRM)

        daily_task = np.zeros((720, 1280, 3), dtype=np.uint8)
        cx1, cy1, cx2, cy2 = SNOW_CLAIM_BTN_AREA
        daily_task[cy1:cy2, cx1:cx2] = (40, 140, 230)
        for btn in (assets.SNOW_TASK_TITLE, assets.SNOW_TASK_TAB_ACH, assets.SNOW_TASK_CLAIM_ALL):
            btn.ensure_template()
            bx1, by1, bx2, by2 = btn.area
            daily_task[by1:by2, bx1:bx2] = btn.image

        ach_task = np.zeros((720, 1280, 3), dtype=np.uint8)
        ax1, ay1, ax2, ay2 = SNOW_ACH_TAB_AREA
        ach_task[ay1:ay2, ax1:ax2] = (40, 140, 230)
        ach_task[cy1:cy2, cx1:cx2] = (40, 140, 230)
        for btn in (assets.SNOW_TASK_TITLE, assets.SNOW_TASK_CLAIM_ALL):
            btn.ensure_template()
            bx1, by1, bx2, by2 = btn.area
            ach_task[by1:by2, bx1:bx2] = btn.image

        ach_empty = _blank_with(assets.SNOW_TASK_TITLE)
        ach_empty[ay1:ay2, ax1:ax2] = (40, 140, 230)

        reward_popup = _blank_with(assets.REWARD_POPUP)

        task = _new_task(difficulty='Hard', sweep_count=0)
        task.ui_goto_main = Mock()
        task.ui_additional = Mock(return_value=False)
        task.ui_wait_loading = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task.ui_goto = Mock()

        def fake_ui_goto(dest, **kwargs):
            if dest is page_snow_trial:
                task.device.image = trial
            elif dest is page_snow_hub:
                task.device.image = hub
            elif dest is page_snow_task:
                task.device.image = daily_task

        task.ui_goto.side_effect = fake_ui_goto
        task.snow_read_page_stamina = Mock(return_value=68)
        task.snow_detail_stamina = Mock(side_effect=[(68, 25), (18, 25)])

        main = _blank_with(assets.MAIN_BTN_BATTLE, assets.MAIN_ICON_MAIL, assets.E_1_1)
        task.device.image = main
        frames = iter([
            act_list, act_sel, hub,              # snow_open_hub
            detail,                              # snow_select_difficulty
            dlg, dlg, dlg,                       # snow_sweep_start (settle, MAX, start)
            res, detail, detail,                 # snow_sweep_wait + settle=2
            reward_popup, daily_task,            # _claim_current_task_tab('每日任务')
            ach_task,                            # switch to 成就任务
            reward_popup, ach_empty,             # _claim_current_task_tab('成就任务')
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, ach_empty))

        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            task.run()

        clicked = [c[0][0].name for c in task.device.click.call_args_list]
        self.assertEqual(clicked, [
            'E_1_1', 'SNOW_ACTIVITY_TAB', 'SNOW_ENTER_BTN',
            'SNOW_DIFF_HARD',
            'SNOW_BTN_SWEEP', 'CORE_DIALOG_MAX', 'CORE_DIALOG_START',
            'CORE_RESULT_CONFIRM',
            'SNOW_TASK_CLAIM_ALL', 'REWARD_POPUP',
            'SNOW_TASK_TAB_ACH',
            'SNOW_TASK_CLAIM_ALL', 'REWARD_POPUP',
        ])
        task.config.task_delay.assert_called_once_with(server_update=True, minute=CORE_INTERVAL)

    def test_low_stamina_skips_sweep_but_claims_notes(self):
        task = _new_task(difficulty='Hell', sweep_count=0)
        task.ui_goto_main = Mock()
        task.snow_open_hub = Mock(return_value=True)
        task.ui_goto = Mock()
        task.ui_wait_loading = Mock(return_value=True)
        task.snow_read_page_stamina = Mock(return_value=10)
        task.snow_detail_stamina = Mock(return_value=(10, 25))
        task.snow_claim_notes = Mock()

        detail = _blank_with(assets.SNOW_TRIAL_TITLE, assets.SNOW_BTN_SWEEP)
        task.device.image = detail
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            task.run()

        task.device.click.assert_not_called()
        task.snow_claim_notes.assert_called_once_with()
        task.ui_goto_main.assert_called_with()
        task.config.task_delay.assert_called_once_with(server_update=True, minute=CORE_INTERVAL)

    def test_absent_event_backs_out_cleanly(self):
        task = _new_task()
        task.ui_goto_main = Mock()
        task.ui_additional = Mock(return_value=False)
        task.ui_wait_loading = Mock(return_value=True)
        act_without_snow = _blank_with(assets.BACK_ARROW)
        task.device.image = act_without_snow
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', act_without_snow)

        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            task.run()

        self.assertEqual([c[0][0].name for c in task.device.click.call_args_list], ['BACK_ARROW'])
        task.config.task_delay.assert_called_once_with(server_update=True)


if __name__ == '__main__':
    unittest.main()
