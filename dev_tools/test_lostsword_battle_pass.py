"""Offline regressions for the Lostsword battle pass claim timing."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call

from module.config import server


class LostswordBattlePassTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('lostsword')

    def _task(self):
        from module.lostsword.battle_pass import LostswordBattlePass

        task = LostswordBattlePass.__new__(LostswordBattlePass)
        task.device = SimpleNamespace(click=Mock())
        task.interval_timer = {}
        return task

    def test_claim_waits_for_settled_button_before_pressing(self):
        from module.lostsword.assets import PASS_CLAIM_ALL, REWARD_POPUP_TITLE
        from module.lostsword.battle_pass import PASS_POPUP_TIMEOUT, PASS_SETTLE_TIMEOUT

        task = self._task()
        task.wait_overlay_settle = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        task.wait_overlay = Mock(return_value=True)
        task.handle_reward_popup = Mock(return_value=True)
        self.assertTrue(task.pass_claim_once())
        task.wait_overlay_settle.assert_called_once_with(PASS_CLAIM_ALL, timeout=PASS_SETTLE_TIMEOUT)
        task.device.click.assert_called_once_with(PASS_CLAIM_ALL)
        task.wait_overlay.assert_called_once_with(REWARD_POPUP_TITLE, timeout=PASS_POPUP_TIMEOUT)
        task.handle_reward_popup.assert_called_once_with()

    def test_missing_claim_button_returns_without_waiting_for_popup(self):
        task = self._task()
        task.wait_overlay_settle = Mock(return_value=False)
        task.device.click = Mock()
        task.wait_overlay = Mock()
        task.handle_reward_popup = Mock()
        self.assertFalse(task.pass_claim_once())
        task.device.click.assert_not_called()
        task.wait_overlay.assert_not_called()

    def test_empty_round_retries_once_with_short_popup_timeout(self):
        from module.lostsword.assets import PASS_CLAIM_ALL, REWARD_POPUP_TITLE
        from module.lostsword.battle_pass import PASS_POPUP_TIMEOUT

        task = self._task()
        task.wait_overlay_settle = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        task.wait_overlay = Mock(return_value=False)
        task.handle_reward_popup = Mock()
        self.assertFalse(task.pass_claim_once())
        self.assertEqual(task.device.click.call_args_list, [call(PASS_CLAIM_ALL), call(PASS_CLAIM_ALL)])
        self.assertEqual(task.wait_overlay.call_args_list, [
            call(REWARD_POPUP_TITLE, timeout=PASS_POPUP_TIMEOUT),
            call(REWARD_POPUP_TITLE, timeout=PASS_POPUP_TIMEOUT),
        ])
        self.assertLessEqual(PASS_POPUP_TIMEOUT, 2)
        task.handle_reward_popup.assert_not_called()

    def test_pass_open_waits_for_settled_panel(self):
        from module.lostsword.assets import PASS_BTN, PASS_TITLE

        task = self._task()
        task.wait_until_still = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        task.wait_overlay_settle = Mock(return_value=True)
        self.assertTrue(task.pass_open())
        task.wait_overlay_settle.assert_called_once_with(PASS_TITLE, timeout=8)
        task.device.click.assert_called_once_with(PASS_BTN)

    def test_pass_claim_stops_after_two_empty_rounds(self):
        from module.lostsword.battle_pass import LostswordBattlePass

        task = LostswordBattlePass.__new__(LostswordBattlePass)
        task.ui_ensure = Mock()
        task.pass_open = Mock(return_value=True)
        task.pass_claim_once = Mock(side_effect=[True, False, False])
        task.pass_close = Mock(return_value=True)
        self.assertEqual(task.pass_claim(), 1)
        self.assertEqual(task.pass_open.call_count, 3)
        self.assertEqual(task.pass_close.call_count, 3)
