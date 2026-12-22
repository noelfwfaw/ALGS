"""Offline unit tests for Chaoszero Ark policy setup and cafe orders."""

import os
from itertools import chain, count, repeat
import unittest
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server

server.set_server('chaoszero')

from module.chaoszero.ark import ARK_WAR_OK_AREA, CAFE_ORDER_BADGE, ChaoszeroArk  # noqa: E402
from module.chaoszero.assets import ARK_WAR_AUTO, ARK_WAR_TARGET, POLICY_APPROVED, POLICY_STAMP, POLICY_TITLE  # noqa: E402
from module.exception import GameStuckError, TaskFailed  # noqa: E402


def _frame_with(button, ok_blue=False):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    x1, y1, x2, y2 = button.area
    canvas[y1:y2, x1:x2] = load_image(button.file, button.area)
    if ok_blue:
        ox1, oy1, ox2, oy2 = ARK_WAR_OK_AREA
        canvas[oy1:oy2, ox1:ox2] = (26, 124, 211)
    return canvas


def _new_ark_task():
    task = ChaoszeroArk.__new__(ChaoszeroArk)
    task.device = Mock()
    task.device.stuck_record_clear = Mock()
    task.device.click_record_clear = Mock()
    task.config = Mock()
    task.interval_timer = {}
    return task


class TestArkPolicy(unittest.TestCase):
    def setUp(self):
        self.task = _new_ark_task()
        self.task.config.ChaoszeroArk_PolicySide = 'left'
        self.task.config.Scheduler_ServerUpdate = '05:00'

    def test_stamp_waits_for_result_and_next_approval(self):
        task = self.task
        ready = _frame_with(POLICY_STAMP)
        ready[555:655, 900:1025] = 255
        bright = _frame_with(POLICY_TITLE)
        bright[555:655, 900:1025] = 255
        frames = iter([ready, ready, np.zeros_like(ready), bright, _frame_with(POLICY_APPROVED), ready])
        task.device.image = ready
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        self.assertTrue(task.policy_stamp())
        task.device.drag.assert_called_once()
        task.device.click.assert_called_once_with(POLICY_APPROVED)

    def test_partial_failure_retries_only_remaining_limit(self):
        task = self.task
        task.config.cross_get.return_value = {}
        task.policy_open = Mock(return_value=True)
        task.policy_stamp = Mock(side_effect=[True, False, True])
        self.assertFalse(task.policy_run(2))
        task.config.cross_get.return_value = task.config.cross_set.call_args[0][1]
        self.assertTrue(task.policy_run(2))
        self.assertEqual(task.policy_stamp.call_count, 3)
        self.assertEqual(task.config.cross_set.call_args[0][1]['approved'], 2)

    def test_stuck_policy_does_not_start_cafe_on_unknown_page(self):
        task = self.task
        task.config.ChaoszeroArk_PolicyTimes = 0
        task.ui_page_appear = Mock(side_effect=[True, False])
        task.ark_enter = Mock(return_value=True)
        task.policy_run = Mock(return_value=False)
        task.ark_back_to_city = Mock(return_value=False)
        task.cafe_run = Mock()
        task.device.app_is_running.return_value = True
        with self.assertRaises(TaskFailed):
            task.run()
        task.cafe_run.assert_not_called()
        task.config.task_delay.assert_called_once_with(success=False)
        task.device.app_stop.assert_called_once_with()


class TestChaoszeroArkWarSet(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')

    def test_war_set_retries_swallowed_ok_and_auto_clicks(self):
        target_grey = _frame_with(ARK_WAR_TARGET, ok_blue=False)
        target_blue = _frame_with(ARK_WAR_TARGET, ok_blue=True)
        team_grey = _frame_with(ARK_WAR_AUTO, ok_blue=False)
        team_blue = _frame_with(ARK_WAR_AUTO, ok_blue=True)
        policy = _frame_with(POLICY_TITLE, ok_blue=False)

        task = _new_ark_task()
        task.device.image = target_grey
        frames = iter([
            # Card tap turns OK blue
            target_blue,
            # Initial click on 目標設定完成 is swallowed: stay on target_blue until retry fires at +3s
            target_blue,
            target_blue,
            target_blue,
            # Transition to 作戰副官 (2 settled frames required)
            team_grey,
            team_grey,
            # Initial click on 自動配置 is swallowed: stay on team_grey until retry fires at +3s
            team_grey,
            team_grey,
            team_grey,
            team_grey,
            # 完成 turns blue
            team_blue,
            # Initial click on 完成 lands cleanly on 政策室
            policy,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertTrue(task.war_set())

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(
            clicked,
            [
                'CHAOSZERO_TAP_237_400',
                'CHAOSZERO_TAP_1046_676',
                'CHAOSZERO_TAP_1046_676',
                'ARK_WAR_AUTO',
                'ARK_WAR_AUTO',
                'CHAOSZERO_TAP_1046_676',
            ],
        )

    def test_war_set_returns_false_when_target_confirm_never_leaves(self):
        target_blue = _frame_with(ARK_WAR_TARGET, ok_blue=True)

        task = _new_ark_task()
        task.device.image = target_blue
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', target_blue)

        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            self.assertFalse(task.war_set())

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked[0], 'CHAOSZERO_TAP_1046_676')
        self.assertGreaterEqual(clicked.count('CHAOSZERO_TAP_1046_676'), 2)

    def test_war_set_starts_on_team_page_and_completes(self):
        team_grey = _frame_with(ARK_WAR_AUTO, ok_blue=False)
        team_blue = _frame_with(ARK_WAR_AUTO, ok_blue=True)
        policy = _frame_with(POLICY_TITLE, ok_blue=False)

        task = _new_ark_task()
        task.device.image = team_grey
        frames = iter([
            team_grey,
            team_grey,
            team_blue,
            policy,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertTrue(task.war_set())

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['ARK_WAR_AUTO', 'CHAOSZERO_TAP_1046_676'])

    def test_ui_war_ok_ready_handles_gradient_blue_and_gray(self):
        task = _new_ark_task()

        canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
        ox1, oy1, ox2, oy2 = ARK_WAR_OK_AREA
        canvas[oy1:oy2, ox1:ox2] = (45, 115, 190)
        task.device.image = canvas
        self.assertTrue(task.ui_war_ok_ready())

        gray = np.zeros((720, 1280, 3), dtype=np.uint8)
        gray[oy1:oy2, ox1:ox2] = (186, 186, 187)
        task.device.image = gray
        self.assertFalse(task.ui_war_ok_ready())

    def test_ui_war_ok_ready_on_captured_screenshots(self):
        blue_path = 'screenshots/chaoszero/war_target/01_selected_blue.png'
        gray_path = 'screenshots/chaoszero/war_target/02_unselected_gray.png'
        if not (os.path.exists(blue_path) and os.path.exists(gray_path)):
            self.skipTest('Chaoszero war target screenshots not present')

        task = _new_ark_task()
        task.device.image = load_image(blue_path)
        self.assertTrue(task.war_target_appear())
        self.assertTrue(task.ui_war_ok_ready())

        task.device.image = load_image(gray_path)
        self.assertTrue(task.war_target_appear())
        self.assertFalse(task.ui_war_ok_ready())


class TestChaoszeroArkCafe(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        self.task = _new_ark_task()
        self.task.ui_additional = Mock(return_value=False)
        self.images = {
            name: load_image(f'dev_tools/fixtures/chaoszero/cafe/{name}.png')
            for name in ('city', 'available', 'menu', 'selected', 'reward', 'ordered')
        }
        self.images['loading'] = np.zeros_like(self.images['available'])
        self.images['title_only'] = self.images['available'].copy()
        self.images['title_only'][575:] = 0
        self.images['no_badge'] = self.images['available'].copy()
        x1, y1, x2, y2 = CAFE_ORDER_BADGE
        self.images['no_badge'][y1:y2, x1:x2] = (235, 235, 235)
        self.clicks = []

    def replay(self, first, *following):
        frames = chain(following, repeat(following[-1]))

        def show(name):
            self.frame = name
            self.task.device.image = self.images[name]

        show(first)
        self.task.device.screenshot.side_effect = lambda: show(next(frames))
        self.task.device.click.side_effect = lambda button: self.clicks.append((button.name, self.frame))

    def test_waits_for_badge_then_orders_and_verifies_the_return(self):
        self.replay('city', 'city', 'city', 'loading', 'title_only', 'no_badge', 'available',
                    'loading', 'menu', 'selected', 'loading', 'loading', 'reward',
                    'title_only', 'no_badge', 'ordered', 'loading', 'city')
        with patch('module.base.timer.time', side_effect=count(100, 0.1)):
            self.assertTrue(self.task.cafe_run())
        self.assertEqual(self.clicks, [
            ('CHAOSZERO_TAP_583_605', 'city'),
            ('CAFE_ORDER', 'available'),
            ('CHAOSZERO_TAP_791_293', 'menu'),
            ('CHAOSZERO_TAP_940_628', 'selected'),
            ('CHAOSZERO_REWARD_CLOSE', 'reward'),
            ('CHAOSZERO_BACK', 'ordered'),
        ])

    def test_orange_tick_skips_order(self):
        self.replay('city', 'ordered', 'loading', 'city')
        with patch('module.base.timer.time', side_effect=count(100, 0.1)):
            self.assertTrue(self.task.cafe_run())
        self.assertEqual(self.clicks, [('CHAOSZERO_TAP_583_605', 'city'), ('CHAOSZERO_BACK', 'ordered')])

    def test_faint_red_badge_still_allows_order(self):
        faded = self.images['available'].copy()
        x1, y1, x2, y2 = CAFE_ORDER_BADGE
        faded[y1:y2, x1:x2] = faded[y1:y2, x1:x2] * 0.71
        self.task.device.image = faded
        self.assertEqual(self.task.cafe_order_state(), 'available')

    def test_unknown_badge_times_out_without_claiming_order_used(self):
        self.replay('city', 'no_badge')

        def back(button):
            self.clicks.append(button.name)
            if button.name == 'CHAOSZERO_BACK':
                self.task.device.image = self.images['city']
                self.task.device.screenshot.side_effect = None

        self.task.device.click.side_effect = back
        with patch('module.base.timer.time', side_effect=count(100, 1)), \
                patch('module.chaoszero.ark.logger.info') as info:
            self.assertFalse(self.task.cafe_run())
        self.assertEqual(self.clicks, ['CHAOSZERO_TAP_583_605', 'CHAOSZERO_BACK'])
        self.assertFalse(any('No cafe order left today' in call[0][0] for call in info.call_args_list))

    def test_stuck_transition_times_out_without_blind_clicking(self):
        self.replay('city', 'loading')
        with patch('module.base.timer.time', side_effect=count(100, 1)):
            with self.assertRaises(GameStuckError):
                self.task.cafe_open(timeout=5)
        self.assertEqual(self.clicks, [('CHAOSZERO_TAP_583_605', 'city')])

    def test_confirmation_must_close_menu(self):
        self.replay('selected', 'selected')
        with patch('module.base.timer.time', side_effect=count(100, 1)):
            self.assertFalse(self.task.cafe_order())
        self.assertGreaterEqual(len(self.clicks), 2)
        self.assertTrue(all(c == ('CHAOSZERO_TAP_940_628', 'selected') for c in self.clicks))

    def test_swallowed_confirm_click_is_retried_and_succeeds(self):
        # Menu stays open after 1st click, closes after 2nd click once 2.5s retry fires.
        self.replay('menu', 'selected', 'selected', 'selected', 'selected', 'selected',
                    'loading', 'loading', 'reward', 'ordered')
        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertTrue(self.task.cafe_order())
        confirm_clicks = [c for c in self.clicks if c[0] == 'CHAOSZERO_TAP_940_628']
        self.assertEqual(len(confirm_clicks), 2)
        self.assertIn(('CHAOSZERO_REWARD_CLOSE', 'reward'), self.clicks)

    def test_shop_scan_returns_bought_so_run_counts_and_rescans(self):
        self.task.shop_cell_empty = Mock(return_value=False)
        self.task.shop_cell_capped = Mock(return_value=False)
        self.task.shop_cell_coin = Mock(return_value=False)
        self.task.shop_cell_mark = Mock(return_value='')
        self.task.shop_cell_image = Mock(return_value=np.zeros((10, 10, 3), dtype=np.uint8))
        # First scan: cell 1 skipped, cell 2 bought -> returns immediately; second scan: all skip.
        self.task.shop_buy = Mock(side_effect=['skip', 'bought'] + ['skip'] * 6)
        self.task.shop_scroll = Mock(return_value=False)
        self.assertTrue(self.task.shop_run())
        self.assertEqual(self.task.shop_buy.call_count, 8)

    def test_unconfirmed_order_reports_failure_after_shop(self):
        self.task.config.ChaoszeroArk_PolicyEnable = False
        self.task.config.ChaoszeroArk_CafeOrder = True
        self.task.config.ChaoszeroArk_ShopPurchase = True
        self.task.ui_page_appear = Mock(return_value=True)
        self.task.ark_enter = Mock(return_value=True)
        self.task.ark_appear = Mock(return_value=True)
        self.task.ark_back_to_city = Mock(return_value=True)
        self.task.cafe_run = Mock(return_value=False)
        self.task.shop_open = Mock(return_value=True)
        self.task.shop_run = Mock()
        self.task.shop_close = Mock()
        self.task.ark_quit = Mock()

        with self.assertRaises(TaskFailed):
            self.task.run()
        self.task.shop_run.assert_called_once()
        self.task.config.task_delay.assert_called_once_with(success=False)


if __name__ == '__main__':
    unittest.main()
