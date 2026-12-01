import os
import shutil
import tempfile
import unittest

from module.webui import updater


class InstallModeTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_modes(self):
        self.assertIsNone(updater.install_mode(self.root))
        with open(os.path.join(self.root, updater.VERSION_FILE), 'w') as f:
            f.write('v1.69.2\n')
        self.assertEqual(updater.install_mode(self.root), 'zip')
        os.mkdir(os.path.join(self.root, '.git'))
        self.assertEqual(updater.install_mode(self.root), 'git')


class UpdaterEntryTest(unittest.TestCase):
    """Public entry branches without network or a real installation."""

    def make(self, mode, auto_update):
        instance = updater.Updater.__new__(updater.Updater)
        instance.__dict__['AutoUpdate'] = auto_update
        instance.__dict__['state'] = 0
        instance.install_mode = lambda: mode
        return instance

    def test_updater_available(self):
        self.assertTrue(self.make('zip', True).updater_available())
        self.assertTrue(self.make('git', True).updater_available())
        self.assertFalse(self.make(None, True).updater_available(log=False))

    def test_zip_install_reports_update(self):
        # A release package has no history to compare; the update itself
        # creates the checkout, so the check always points at the update.
        instance = self.make('zip', True)
        instance.check_update()
        self.assertTrue(instance.state)

    def test_git_install_checks_commits(self):
        instance = self.make('git', True)
        instance._check_update = lambda: 1
        instance.check_update()
        self.assertEqual(instance.state, 1)

    def test_check_update_unavailable(self):
        instance = self.make(None, True)
        instance.check_update()
        self.assertEqual(instance.state, 'unavailable')

    def test_zip_install_updates_with_git(self):
        instance = self.make('zip', True)
        calls = []
        instance.git_install = lambda manual=False: calls.append('git')
        instance.pip_install = lambda: calls.append('pip')
        self.assertTrue(instance.update(manual=True))
        self.assertEqual(calls, ['git', 'pip'])

    def test_auto_update_off_skips(self):
        instance = self.make('zip', False)
        instance.git_install = lambda manual=False: (_ for _ in ()).throw(
            AssertionError('must not run'))
        self.assertTrue(instance.update())

    def test_manual_update_ignores_auto_update_off(self):
        instance = self.make('zip', False)
        instance.git_install = lambda manual=False: None
        instance.pip_install = lambda: None
        self.assertTrue(instance.update(manual=True))


if __name__ == '__main__':
    unittest.main()
