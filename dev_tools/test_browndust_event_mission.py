"""Offline regressions for the Brown Dust II event mission claim button."""
import unittest
from unittest.mock import Mock

import numpy as np

from module.base.utils import load_image
from module.config import server

FIXTURE = 'dev_tools/fixtures/browndust/event_mission_claim_20261221.png'


class BrowndustEventMissionTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')

    def test_claim_template_matches_new_event_skin_and_dims(self):
        from module.browndust import assets
        from module.browndust.browndust_ui import BrowndustUI
        from module.browndust.event_mission import (MISSION_CLAIM_LUMA,
                                                    MISSION_CLAIM_PIXELS)

        image = load_image(FIXTURE)
        button = assets.EVENT_MISSION_CLAIM
        self.addCleanup(button.clear_offset)
        self.assertTrue(button.match(image, offset=(20, 20)))
        button.clear_offset()

        task = BrowndustUI.__new__(BrowndustUI)
        task.device = Mock(image=image)
        self.assertGreaterEqual(task.ui_bright_count(button, MISSION_CLAIM_LUMA),
                                MISSION_CLAIM_PIXELS)

        # The claimed state is the same capsule dimmed: the template still
        # proves the page is open, while the bright-pixel count says empty.
        dimmed = np.clip(image.astype(np.float32) * 0.55, 0, 255).astype(np.uint8)
        self.assertTrue(button.match(dimmed, offset=(20, 20)))
        button.clear_offset()
        task.device.image = dimmed
        self.assertLess(task.ui_bright_count(button, MISSION_CLAIM_LUMA),
                        MISSION_CLAIM_PIXELS)

    def test_event_tabs_are_absent_on_the_mission_page(self):
        from module.browndust import assets

        image = load_image(FIXTURE)
        self.assertFalse(assets.EVENT_TAB_MISSION.match(image, offset=(20, 20)))
