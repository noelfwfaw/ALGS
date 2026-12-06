import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from algs import AlGS
from module.base.utils import load_image
from module.config import server
from module.device.device import Device
from module.device.screenshot import Screenshot
from module.exception import GameBugError


FIXTURES = Path(__file__).parent / 'fixtures' / 'resonance'
PACKAGE = 'com.hermes.goda.bilibili'


class ResonanceCrashTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import LOGIN_START, MAIN_CHECK
        from module.resonance.crash import is_crash_screen

        self.is_crash_screen = is_crash_screen
        self.login = load_image(LOGIN_START.file)
        self.main = load_image(MAIN_CHECK.file)
        self.crash = load_image(str(FIXTURES / 'crash_screen.png'))

    def test_static_markers_match_with_variable_content_and_small_offset(self):
        self.assertTrue(self.is_crash_screen(self.crash))
        frame = self.crash.copy()
        frame[45:102, 335:] = 160
        frame[105:654] = (21, 185, 128)
        frame[654:, 500:] = 220
        frame = np.roll(frame, shift=(-3, 3), axis=(0, 1))
        self.assertTrue(self.is_crash_screen(frame))

    def test_normal_frames_and_incomplete_signatures_do_not_match(self):
        header_only = self.crash.copy()
        header_only[650:] = 0
        footer_only = self.crash.copy()
        footer_only[:110] = 0
        for frame in (
            header_only, footer_only, np.zeros_like(self.crash), self.crash.transpose(1, 0, 2), self.login, self.main,
        ):
            self.assertFalse(self.is_crash_screen(frame))

        for name in ('prison_center.png', 'rest_area_silver_modal.png', 'trade_city.png', 'trade_hub.png'):
            with self.subTest(frame=name):
                self.assertFalse(self.is_crash_screen(load_image(str(FIXTURES / name))))

    def make_scheduler(self, *frames):
        device = Device.__new__(Device)
        device.package = PACKAGE
        device.config = SimpleNamespace(
            Emulator_ControlMethod='ADB', Emulator_Serial='offline', Error_HandleError=True,
            is_actual_task=False, task_delay=Mock(),
        )
        device.adb_shell = Mock(return_value='Events injected: 1')
        device.click = Mock()
        device.stuck_record_check = Mock()
        device.stuck_record_clear = Mock()
        device.click_record_clear = Mock()
        images = iter(frames)

        def capture():
            device.image = next(images)
            return device.image

        screenshot = patch.object(Screenshot, 'screenshot', side_effect=capture)
        self.addCleanup(screenshot.stop)
        screenshot.start()

        scheduler = AlGS.__new__(AlGS)
        scheduler.config = device.config
        scheduler.device = device
        scheduler.game = 'resonance'
        scheduler.save_error_log = Mock()
        scheduler.notify_warning = Mock()
        return scheduler

    def assert_package_commands(self, device, *expected):
        commands = []
        for call in device.adb_shell.call_args_list:
            command = call[0][0]
            if command[0] == 'monkey':
                commands.append(('start', command[2]))
            else:
                self.assertEqual(command[:2], ['am', 'force-stop'])
                commands.append(('stop', command[2]))
        self.assertEqual(commands, [(operation, PACKAGE) for operation in expected])
        device.click.assert_not_called()

    def test_screenshot_aborts_before_returning_a_crash_frame_for_navigation(self):
        scheduler = self.make_scheduler(self.crash)
        with self.assertRaises(GameBugError):
            scheduler.game_ui().ui_get_current_page(skip_first_screenshot=False)
        self.assertFalse(scheduler.device.has_cached_image)
        scheduler.device.click.assert_not_called()

    def test_other_package_does_not_trigger_resonance_crash_detection(self):
        scheduler = self.make_scheduler(self.crash)
        scheduler.device.package = server.to_package('lostsword')
        self.assertIs(scheduler.device.screenshot(), self.crash)

    def test_crash_during_task_recovers_by_package_before_scheduler_retry(self):
        scheduler = self.make_scheduler(self.main, self.crash, self.main, self.main)
        task = Mock(side_effect=scheduler.device.screenshot)
        scheduler.resonance_mail = task

        self.assertFalse(scheduler.run('resonance_mail'))
        task.assert_called_once_with()
        self.assertTrue(scheduler.game_in_foreground)
        self.assert_package_commands(scheduler.device, 'stop', 'start')
        scheduler.config.task_delay.assert_not_called()

        task.side_effect = None
        self.assertTrue(scheduler.run('resonance_mail'))
        self.assertEqual(task.call_count, 2)

    def test_cold_start_crash_retries_once_and_reaches_main(self):
        scheduler = self.make_scheduler(self.crash, self.main)
        scheduler.start()
        self.assertTrue(scheduler.game_in_foreground)
        self.assert_package_commands(scheduler.device, 'start', 'stop', 'start')

    def test_persistent_crash_ends_current_attempt_without_restarting_again(self):
        scheduler = self.make_scheduler(self.crash, self.crash)
        scheduler.resonance_mail = Mock()
        self.assertFalse(scheduler.run('resonance_mail'))
        scheduler.resonance_mail.assert_not_called()
        scheduler.save_error_log.assert_called_once_with()
        self.assertFalse(scheduler.game_in_foreground)
        self.assert_package_commands(scheduler.device, 'stop', 'start')

    def test_scheduled_restart_stops_before_taking_its_first_screenshot(self):
        scheduler = self.make_scheduler(self.crash)
        self.assertFalse(scheduler.run('restart'))
        self.assert_package_commands(scheduler.device, 'stop', 'start')
        scheduler.config.task_delay.assert_not_called()


if __name__ == '__main__':
    unittest.main()
