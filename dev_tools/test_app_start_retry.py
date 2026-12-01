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


if __name__ == '__main__':
    unittest.main()
