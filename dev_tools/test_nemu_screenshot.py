import unittest
from unittest.mock import Mock, patch

import numpy as np

from module.device.method.nemu_ipc import JobTimeout, NemuIpcImpl, NemuScreenshotTimeout
from module.device.screenshot import Screenshot
from module.exception import RequestHumanTakeover


class TestNemuScreenshot(unittest.TestCase):
    @patch('module.device.method.nemu_ipc.time.sleep')
    def test_retry_then_reconnect_only_for_capture(self, sleep):
        ipc = Mock(connect_id=1, height=1, width=1)
        pixels = Mock(contents=np.zeros(4, dtype=np.uint8))
        ipc.run_func.side_effect = [JobTimeout, pixels, JobTimeout, JobTimeout, pixels]
        NemuIpcImpl.screenshot(ipc)
        ipc.reconnect.assert_not_called()
        NemuIpcImpl.screenshot(ipc)
        ipc.reconnect.assert_called_once()
        ipc.run_func.side_effect = JobTimeout
        with self.assertRaises(NemuScreenshotTimeout):
            NemuIpcImpl.screenshot(ipc)

    @patch('module.device.screenshot.time.monotonic', return_value=100)
    def test_temporary_adb_and_recovery(self, now):
        device = Mock(_nemu_retry_at=0, screenshot_method_override='')
        device.config.Emulator_ScreenshotMethod = 'nemu_ipc'
        device.config.Emulator_ScreenshotDedithering = device.config.Error_SaveError = False
        device._handle_orientated_image.side_effect = lambda image: image
        ipc = Mock(side_effect=[NemuScreenshotTimeout, 'ipc', RequestHumanTakeover])
        device.screenshot_methods = {'nemu_ipc': ipc, 'ADB': device.screenshot_adb}
        device.screenshot_adb.side_effect = ['adb1', 'adb2']
        self.assertEqual(Screenshot.screenshot(device), 'adb1')
        self.assertEqual(Screenshot.screenshot(device), 'adb2')
        now.return_value += 31
        self.assertEqual(Screenshot.screenshot(device), 'ipc')
        with self.assertRaises(RequestHumanTakeover):
            Screenshot.screenshot(device)
