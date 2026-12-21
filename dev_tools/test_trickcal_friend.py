import unittest
from unittest.mock import Mock

import cv2
import numpy as np

from module.config.server import set_server

set_server('trickcal')

from module.base.utils import load_image
from module.trickcal.friend import FRIEND_CLAIM_ALL, FRIEND_SEND_ALL, TrickcalFriend


class TestFriendLeaves(unittest.TestCase):
    def setUp(self):
        self.task = TrickcalFriend.__new__(TrickcalFriend)
        self.claim = load_image(FRIEND_CLAIM_ALL.file)
        self.send = load_image(FRIEND_SEND_ALL.file)
        self.task.device = Mock(image=self.claim)
        self.task.wait_until_still = Mock()

    def test_send_rechecks_missing_and_shadowed_frames(self):
        frames = iter([self.send // 2, self.send])
        self.task.device.screenshot.side_effect = lambda: setattr(self.task.device, 'image', next(frames))
        self.assertTrue(self.task.friend_send_leaves())
        self.task.device.click.assert_called_once_with(FRIEND_SEND_ALL)

    def test_grey_and_missing_send_do_not_click(self):
        grey = cv2.cvtColor(self.send, cv2.COLOR_RGB2GRAY)
        self.task.device.image = cv2.cvtColor((grey * 0.79).astype(np.uint8), cv2.COLOR_GRAY2RGB)
        self.assertFalse(self.task.friend_send_leaves())
        self.task.device.screenshot.assert_not_called()
        self.task.device.image = self.claim
        self.task.loop = Mock(return_value=range(3))
        self.assertFalse(self.task.friend_send_leaves())
        self.task.device.click.assert_not_called()

    def test_popup_disappearance_alone_is_not_a_receipt(self):
        self.task.device.image = self.send
        self.task.loop = Mock(return_value=range(2))
        self.task.handle_reward_popup = Mock(side_effect=[True, False])
        self.assertFalse(self.task.friend_wait_claimed())
        self.task.device.image = self.claim
        self.task.handle_reward_popup.side_effect = [True, False]
        self.assertTrue(self.task.friend_wait_claimed())

    def test_claim_button_after_claiming_is_still_present_with_new_counter(self):
        from module.trickcal.assets import FRIEND_CLAIM_LIT

        # Real frame 2026-12-21 21:13: 一键领取 20/20 grey, 一键发送 0/50 lit.
        # The old full-button templates included the counter (0/20 / 1/20), so
        # luma dropped to 0.76 after claiming and the send button was skipped.
        shot = load_image('dev_tools/fixtures/trickcal/friend/claim_20_send_0_20261221.png')
        self.task.device.image = shot
        self.assertTrue(FRIEND_CLAIM_ALL.match_luma(shot, offset=(30, 30)))
        FRIEND_CLAIM_ALL.clear_offset()
        self.assertTrue(FRIEND_CLAIM_ALL.appear_on(shot))
        self.assertFalse(FRIEND_CLAIM_LIT.appear_on(shot))
        self.assertFalse(self.task.friend_claim_available())
        self.assertTrue(self.task.friend_send_present())
        self.assertTrue(self.task.friend_send_available())

        self.task.loop = Mock(return_value=range(2))
        self.task.handle_reward_popup = Mock(side_effect=[True, False])
        self.assertTrue(self.task.friend_wait_claimed())

        self.task.device.click.reset_mock()
        self.assertTrue(self.task.friend_send_leaves())
        self.task.device.click.assert_called_once_with(FRIEND_SEND_ALL)
