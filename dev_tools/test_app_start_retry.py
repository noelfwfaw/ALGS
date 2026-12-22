import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import uiautomator2 as u2

from module.device.method.adb import Adb
from module.device.method.uiautomator_2 import Uiautomator2


class AppStartRetryTest(unittest.TestCase):
    def test_adb_monkey_retry_uses_detected_package(self):
        dev = Adb.__new__(Adb)
        dev.package = 'com.stale.missing'
        dev.is_local_network_device = False
        dev.is_waydroid = False
        seen = []

        def fake_detect():
            dev.package = 'com.installed.game'

        def fake_shell(cmd):
            if cmd[0] == 'monkey':
                seen.append(cmd[2])
                if cmd[2] == 'com.stale.missing':
                    return '** No activities found to run, monkey aborted.'
                return 'Events injected: 1'
            return ''

        dev.detect_package = Mock(side_effect=fake_detect)
        dev.adb_shell = Mock(side_effect=fake_shell)

        with patch('module.device.method.adb.time.sleep'):
            self.assertTrue(dev.app_start_adb())

        dev.detect_package.assert_called_once_with()
        self.assertEqual(seen, ['com.stale.missing', 'com.installed.game'])

    def test_adb_am_retry_uses_detected_package_and_activity(self):
        dev = Adb.__new__(Adb)
        dev.package = 'com.stale.missing'
        dev.is_local_network_device = False
        dev.is_waydroid = False
        am_cmds = []

        def fake_detect():
            dev.package = 'com.installed.known'

        def fake_shell(cmd):
            if cmd[:2] == ['dumpsys', 'package']:
                return 'nothing found'
            if cmd[0] == 'monkey':
                if cmd[2] == 'com.stale.missing':
                    return '** No activities found to run, monkey aborted.'
                return '/system/bin/sh: monkey: inaccessible or not found'
            if cmd[:2] == ['am', 'start']:
                am_cmds.append(cmd[-1])
                if 'com.stale.missing' in cmd[-1]:
                    return 'Error: Activity class {com.stale.missing/com.stale.MainActivity} does not exist.'
                return 'Starting: Intent'
            return ''

        dev.detect_package = Mock(side_effect=fake_detect)
        dev.adb_shell = Mock(side_effect=fake_shell)

        with patch.dict('module.device.method.adb.DICT_PACKAGE_TO_ACTIVITY', {
            'com.stale.missing': 'com.stale.MainActivity',
            'com.installed.known': 'com.installed.MainActivity',
        }, clear=False), patch('module.device.method.adb.time.sleep'):
            self.assertTrue(dev.app_start_adb())

        dev.detect_package.assert_called_once_with()
        self.assertEqual(dev.package, 'com.installed.known')
        self.assertEqual(am_cmds, [
            'com.stale.missing/com.stale.MainActivity',
            'com.installed.known/com.installed.MainActivity',
        ])

    def test_adb_explicit_package_is_preserved(self):
        dev = Adb.__new__(Adb)
        dev.package = 'com.other.pkg'
        dev.is_local_network_device = False
        dev.is_waydroid = False
        dev.adb_shell = Mock(return_value='Events injected: 1')

        self.assertTrue(dev.app_start_adb(package_name='com.explicit.pkg'))
        dev.adb_shell.assert_called_once_with([
            'monkey', '-p', 'com.explicit.pkg', '-c',
            'android.intent.category.LAUNCHER', '--pct-syskeys', '0', '1',
        ])

    def test_u2_monkey_retry_uses_detected_package(self):
        dev = Uiautomator2.__new__(Uiautomator2)
        dev.package = 'com.stale.missing'
        dev.is_local_network_device = False
        dev.is_waydroid = False
        seen = []

        def fake_detect():
            dev.package = 'com.installed.game'

        def fake_shell(cmd):
            if cmd[0] == 'monkey':
                seen.append(cmd[2])
                if cmd[2] == 'com.stale.missing':
                    return u2.ShellResponse('** No activities found to run, monkey aborted.', 0)
                return u2.ShellResponse('Events injected: 1', 0)
            return u2.ShellResponse('', 0)

        dev.detect_package = Mock(side_effect=fake_detect)
        dev.u2 = SimpleNamespace(shell=Mock(side_effect=fake_shell))

        with patch('module.device.method.uiautomator_2.time.sleep'):
            self.assertTrue(dev.app_start_uiautomator2())

        dev.detect_package.assert_called_once_with()
        self.assertEqual(seen, ['com.stale.missing', 'com.installed.game'])

    def test_mumu_app_launch_uses_cli_for_installed_package_and_skips_missing(self):
        from module.device.app_control import AppControl
        from module.device.platform.emulator_windows import Emulator, EmulatorInstance
        from module.device.platform.platform_windows import PlatformWindows

        inst = EmulatorInstance(
            serial='127.0.0.1:16448',
            name='MuMuPlayer-12.0-2',
            path=r'E:\MuMu\nx_main\MuMuNxMain.exe',
        )
        self.assertEqual(inst, Emulator.MuMuPlayer12)

        plat = PlatformWindows.__new__(PlatformWindows)
        plat.emulator_instance = inst
        plat.adb_shell = Mock(return_value='package:/data/app/base.apk\n')
        fake_ok = SimpleNamespace(returncode=0, stdout=b'{\n  "errcode": 0,\n  "errmsg": ""\n}')
        with patch('module.device.platform.platform_windows.subprocess.run', return_value=fake_ok) as run_mock:
            self.assertTrue(plat.mumu_app_launch('com.smilegate.chaoszero.stove.google'))
        run_mock.assert_called_once_with(
            ['E:/MuMu/nx_main/MuMuManager.exe', 'control', '-v', '2', 'app', 'launch',
             '-pkg', 'com.smilegate.chaoszero.stove.google'],
            capture_output=True, timeout=20,
        )

        # Missing package must never invoke MuMuManager (avoids Android "App 启动失败" modal).
        plat.adb_shell = Mock(return_value='')
        with patch('module.device.platform.platform_windows.subprocess.run') as run_mock:
            self.assertFalse(plat.mumu_app_launch('com.missing.pkg'))
        run_mock.assert_not_called()

        # AppControl falls back to app_start_adb when mumu_app_launch returns False.
        ctrl = AppControl.__new__(AppControl)
        ctrl.package = 'com.example.game'
        ctrl.config = SimpleNamespace(Emulator_ControlMethod='minitouch', Emulator_Serial='127.0.0.1:16448')
        ctrl.mumu_app_launch = Mock(return_value=True)
        ctrl.app_start_adb = Mock()
        ctrl.app_start()
        ctrl.app_start_adb.assert_not_called()

        ctrl.mumu_app_launch = Mock(return_value=False)
        ctrl.app_start()
        ctrl.app_start_adb.assert_called_once_with()

    def test_scheduler_start_restarts_once_on_boot_stuck(self):
        from alas import GameScheduler, TaskEnd
        from module.exception import GameStuckError

        sched = GameScheduler.__new__(GameScheduler)
        sched.game = 'chaoszero'
        sched.game_in_foreground = False
        sched.boot_declined = False
        sched.device = Mock()
        ui = Mock()
        ui.app_start = Mock(side_effect=[GameStuckError('Wait game boot timeout'), None])
        sched.game_ui = Mock(return_value=ui)

        with patch('alas.time.sleep') as sleep_mock:
            sched.start()
        self.assertTrue(sched.game_in_foreground)
        sched.device.app_stop.assert_called_once_with()
        sleep_mock.assert_called_once_with(4)
        self.assertEqual(ui.app_start.call_count, 2)

        # Server maintenance TaskEnd must still decline without restarting.
        sched.game_in_foreground = False
        sched.boot_declined = False
        sched.device.app_stop.reset_mock()
        ui.app_start = Mock(side_effect=TaskEnd('maintenance'))
        with patch('alas.time.sleep') as sleep_mock:
            sched.start()
        self.assertTrue(sched.boot_declined)
        self.assertFalse(sched.game_in_foreground)
        sched.device.app_stop.assert_not_called()
        sleep_mock.assert_not_called()


if __name__ == '__main__':
    unittest.main()
