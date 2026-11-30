"""Offline regressions for reward popup click accounting in 失落之剑."""

import unittest
from unittest.mock import Mock, patch

from module.config.server import set_server

set_server('lostsword')

from module.lostsword.assets import REWARD_POPUP_TITLE
from module.lostsword.page import REWARD_POPUP_CLOSE
from module.lostsword.lostsword_ui import LostswordUI


class LostswordRewardPopupTest(unittest.TestCase):
    def setUp(self):
        self.task = LostswordUI.__new__(LostswordUI)
        self.task.device = Mock()
        loop = patch.object(LostswordUI, 'loop', return_value=iter((None, None)))
        loop.start()
        self.addCleanup(loop.stop)

    def test_confirmed_close_removes_only_popup_button_record(self):
        # Two frames, two appear() calls each: click frame, then "is gone" frame.
        with patch.object(self.task, 'appear', side_effect=(True, False, False)), \
                patch.object(self.task, 'wait_until_disappear', return_value=True) as wait:
            self.assertTrue(self.task.handle_reward_popup())

        self.task.device.click.assert_called_once_with(REWARD_POPUP_CLOSE)
        wait.assert_called_once_with(
            REWARD_POPUP_TITLE, offset=30, timeout=3, settle=self.task.SETTLE_FRAMES)
        self.task.device.click_record_remove.assert_called_once_with(REWARD_POPUP_CLOSE)
        self.task.device.click_record_clear.assert_not_called()

    def test_popup_still_present_keeps_click_record(self):
        # Same frame shape; the "is gone" frame is followed by a positive
        # wait_until_disappear, so the record must survive.
        with patch.object(self.task, 'appear', side_effect=(True, False, False)), \
                patch.object(self.task, 'wait_until_disappear', return_value=False):
            self.assertFalse(self.task.handle_reward_popup())

        self.task.device.click_record_remove.assert_not_called()
        self.task.device.click_record_clear.assert_not_called()

    def test_outer_timeout_keeps_click_record(self):
        timer = Mock()
        timer.start.return_value = timer
        timer.reached.return_value = True
        with patch('module.lostsword.lostsword_ui.Timer', return_value=timer), \
                patch.object(self.task, 'appear', side_effect=(False, True)):
            self.assertFalse(self.task.handle_reward_popup(timeout=0))

        self.task.device.click_record_remove.assert_not_called()
        self.task.device.click_record_clear.assert_not_called()


if __name__ == '__main__':
    unittest.main()
