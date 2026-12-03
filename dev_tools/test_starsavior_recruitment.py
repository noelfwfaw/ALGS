"""Offline checks for draw exit and account review through the Starsavior tool."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import numpy as np

from module.config.server import set_server

set_server('starsavior')

from module.starsavior.assets import E_184_1
from module.starsavior.reroll.recruitment import GACHA_TAP_BACK
from module.starsavior.reroll.task import Starsavior2
from module.starsavior.reroll.target import TARGET_MODE_ANY


class StarsaviorRecruitmentTest(unittest.TestCase):
    def test_depleted_draw_page_returns_without_requesting_another_pull(self):
        task = Starsavior2.__new__(Starsavior2)
        task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task.loop = lambda **_: iter((None,))
        task.appear = Mock(side_effect=lambda button, **_: button is E_184_1)
        task.at_main_screen = Mock(return_value=False)
        task.close_review = Mock()
        task.tap_at = Mock()
        task._tap_gacha_pull = Mock()

        self.assertTrue(task.gacha())
        task._tap_gacha_pull.assert_not_called()
        self.assertEqual(task.tap_at.call_count, 1)
        self.assertEqual(task.tap_at.call_args[0][:2], GACHA_TAP_BACK)

    def test_verified_target_sets_results_and_records_the_scan(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(scratch.name)

        task = Starsavior2.__new__(Starsavior2)
        task.open_menu = Mock(return_value=False)
        task.press = Mock()
        task.back_to_list = Mock()
        label = '亚瑟菈@星光华尔兹'
        task.scan_rescuers = Mock(return_value=[{'label': label, 'count': 2}])
        task.targets = [{'label': label, 'count': 2}]
        task.target_mode = TARGET_MODE_ANY
        task.stop_ssr = 2

        self.assertTrue(task.verify())
        self.assertTrue(task.target_hit)
        self.assertTrue(task.ssr_hit)
        self.assertEqual(task.ssr_count, 2)
        log = Path('config/state/starsavior_accounts.json').read_text(encoding='utf-8')
        self.assertEqual(json.loads(log)[0]['characters'], [label + ' ×2'])
