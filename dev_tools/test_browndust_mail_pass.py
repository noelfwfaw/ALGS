"""Offline regressions for Brown Dust II battle pass, mailbox, and page_task/page_mail isolation."""
import unittest
from unittest.mock import MagicMock, Mock

import numpy as np

from module.base.utils import load_image
from module.config import server


class BrowndustMailPassTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')

    def test_empty_mail_page_not_misidentified_as_task_page(self):
        from module.browndust.assets import MAIL_CLAIM, TASK_CLAIM_ALL, TASK_TAB_DAILY
        from module.browndust.browndust_ui import BrowndustUI, page_mail, page_task

        # Even dimmed MAIL_CLAIM scores >0.96 against TASK_CLAIM_ALL template.
        mail_img = np.clip(
            load_image('assets/browndust/browndust/MAIL_CLAIM.png').astype(np.float32) * 0.45,
            0, 255,
        ).astype(np.uint8)
        ui = BrowndustUI.__new__(BrowndustUI)
        ui.device = Mock(image=mail_img)
        ui.interval_timer = {}
        ui.appear = lambda btn, offset=(20, 20), interval=0, similarity=0.85: btn.match(
            ui.device.image, offset=offset, similarity=similarity
        )

        self.assertTrue(TASK_CLAIM_ALL.match(mail_img, offset=(30, 30)))
        self.assertFalse(ui.ui_page_appear(page_task, offset=(30, 30)))
        self.assertTrue(ui.ui_page_appear(page_mail, offset=(30, 30)))

        # Real page_task has TASK_CLAIM_ALL plus TASK_TAB_DAILY/TASK_TAB_WEEKLY.
        task_img = load_image('assets/browndust/browndust/TASK_CLAIM_ALL.png').copy()
        tab_img = load_image('assets/browndust/browndust/TASK_TAB_DAILY.png')
        mask = np.any(tab_img > 0, axis=2)
        task_img[mask] = tab_img[mask]
        ui.device.image = task_img
        self.assertTrue(ui.ui_page_appear(page_task, offset=(30, 30)))
        MAIL_CLAIM.clear_offset()
        TASK_CLAIM_ALL.clear_offset()
        TASK_TAB_DAILY.clear_offset()

    def test_pass_claims_task_tab_before_reward_tab(self):
        from module.browndust.battle_pass import (
            BrowndustPass, PASS_TAB_REWARD, PASS_TAB_TASK,
        )

        bp = BrowndustPass.__new__(BrowndustPass)
        bp.device = MagicMock()
        bp.pass_open_card = MagicMock(return_value=True)
        bp.pass_close_reward = MagicMock(return_value=False)
        visited = []

        def fake_goto(point, area):
            visited.append(point)
            return True

        bp.pass_goto_tab = fake_goto
        bp.pass_claim_here = MagicMock(return_value=True)

        claimed = bp.pass_claim_one((281, 242))
        self.assertEqual(claimed, 2)
        self.assertEqual(visited, [PASS_TAB_TASK, PASS_TAB_REWARD])

    def test_pass_claim_here_waits_for_delayed_bright_button_and_rejects_flash(self):
        from module.browndust.assets import PASS_CLAIM
        from module.browndust.battle_pass import BrowndustPass

        # Case 1: grey on frame 1 after tab switch, then bright on frames 2-3 -> claims.
        bp = BrowndustPass.__new__(BrowndustPass)
        bp.device = MagicMock()
        bp.wait_until_still = MagicMock(return_value=True)
        ready_seq = iter([False, True, True])
        bp.pass_claim_ready = MagicMock(side_effect=lambda: next(ready_seq, False))
        bp.loop = MagicMock(side_effect=lambda timeout=3: iter(range(5)))
        bp.wait_until_appear = MagicMock(return_value=True)
        bp.pass_close_reward = MagicMock(return_value=True)

        self.assertTrue(bp.pass_claim_here())
        bp.wait_until_still.assert_called_once()
        bp.device.click.assert_called_once_with(PASS_CLAIM)

        # Case 2: single stale bright frame from old tab then grey -> does NOT click.
        bp2 = BrowndustPass.__new__(BrowndustPass)
        bp2.device = MagicMock()
        bp2.wait_until_still = MagicMock(return_value=True)
        flash_seq = iter([True, False, False, False])
        bp2.pass_claim_ready = MagicMock(side_effect=lambda: next(flash_seq, False))
        bp2.loop = MagicMock(side_effect=lambda timeout=3: iter(range(4)))

        self.assertFalse(bp2.pass_claim_here())
        bp2.device.click.assert_not_called()

    def test_mail_swallowed_click_not_counted_and_retries(self):
        from module.browndust.assets import MAIL_CLAIM
        from module.browndust.mail import BrowndustMail

        mail = BrowndustMail.__new__(BrowndustMail)
        mail.device = MagicMock()
        mail.wait_until_still = MagicMock(return_value=True)
        # Attempt 1: bright -> click swallowed (still bright, no reward).
        # Attempt 2: bright -> reward opens & closes -> now grey.
        avail_seq = iter([True, True, False])
        mail.mail_claim_available = MagicMock(side_effect=lambda: next(avail_seq, False))
        close_seq = iter(['swallowed', 'reward'])
        mail.mail_close_reward = MagicMock(side_effect=lambda: next(close_seq, ''))

        claimed = mail.mail_claim_all()
        self.assertEqual(claimed, 1)
        self.assertEqual(mail.device.click.call_count, 2)
        mail.device.click.assert_called_with(MAIL_CLAIM)

    def test_mail_close_reward_distinguishes_swallowed_vs_currency_dimmed(self):
        from module.browndust.mail import BrowndustMail

        mail = BrowndustMail.__new__(BrowndustMail)
        mail.device = MagicMock()
        mail.wait_until_appear = MagicMock(return_value=False)
        mail.ui_page_appear = MagicMock(return_value=True)
        mail.wait_until_still = MagicMock(return_value=True)

        mail.mail_claim_available = MagicMock(return_value=True)
        self.assertEqual(mail.mail_close_reward(), 'swallowed')

        mail.mail_claim_available = MagicMock(return_value=False)
        self.assertEqual(mail.mail_close_reward(), 'dimmed')


if __name__ == '__main__':
    unittest.main()
