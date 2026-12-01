# -*- coding: utf-8 -*-
"""Offline tests for the incremental (release package) updater."""
import hashlib
import json
import os
import shutil
import tempfile
import unittest
import zipfile

from module.webui import updater


def sha(data):
    return hashlib.sha256(data).hexdigest()


def manifest_of(from_tag, to_tag, payload, deleted=()):
    return {
        'from': from_tag,
        'to': to_tag,
        'added': sorted(payload),
        'modified': [],
        'deleted': list(deleted),
        'sha256': {path: sha(data) for path, data in payload.items()},
    }


def write_package(path, manifest, payload, extra=None):
    with zipfile.ZipFile(path, 'w') as z:
        for rel, data in payload.items():
            z.writestr('AlGS/' + rel, data)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
        z.writestr('update.json', json.dumps(manifest))


class UpdaterHelpersTest(unittest.TestCase):
    def test_system_ca_bundle(self):
        if os.name != 'nt':
            self.assertIsNone(updater.system_ca_bundle())
            return
        path = updater.system_ca_bundle()
        self.assertTrue(path and os.path.exists(path))
        with open(path) as f:
            self.assertGreaterEqual(f.read().count('BEGIN CERTIFICATE'), 10)

    def test_parse_version(self):
        self.assertLess(updater.parse_version('v1.7.0'),
                        updater.parse_version('v1.10.0'))
        self.assertEqual(updater.parse_version('v1.68.1'), (1, 68, 1))

    def test_install_mode(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        self.assertIsNone(updater.install_mode(root))

        os.mkdir(os.path.join(root, '.git'))
        self.assertEqual(updater.install_mode(root), 'git')
        os.rmdir(os.path.join(root, '.git'))

        with open(os.path.join(root, '.algs-version'), 'w') as f:
            f.write('v1.2.3\n')
        self.assertEqual(updater.install_mode(root), 'zip')
        self.assertEqual(updater.installed_version(root), 'v1.2.3')

    def test_is_protected_is_case_insensitive(self):
        self.assertTrue(updater.is_protected('Config/user.json'))
        self.assertFalse(updater.is_protected('module/config.py'))

    def test_tracked_config_templates_are_updatable(self):
        self.assertFalse(updater.is_protected('config/template.json'))
        self.assertFalse(updater.is_protected('Config/deploy.template-cn.yaml'))
        self.assertTrue(updater.is_protected('config/deploy.yaml'))
        self.assertTrue(updater.is_protected('config/alas.json'))
        self.assertTrue(updater.is_protected('config/override.yaml'))
        self.assertTrue(updater.is_protected('config/rogue/rogue_event_picks.json'))
        self.assertTrue(updater.is_protected('toolkit/python.exe'))
        self.assertTrue(updater.is_protected('log/2026.log'))
        self.assertTrue(updater.is_protected('screenshots/a.png'))

    def test_release_chain_continuous(self):
        releases = [
            {'tag_name': 'v1.0.0', 'assets': []},
            {'tag_name': 'v1.1.0', 'assets': [
                {'name': 'AlGS-v1.1.0-update.zip',
                 'browser_download_url': 'u1'}]},
            {'tag_name': 'v1.2.0', 'assets': [
                {'name': 'AlGS-v1.2.0-update.zip',
                 'browser_download_url': 'u2'}]},
        ]
        chain = updater.release_chain('v1.0.0', releases)
        self.assertEqual([item['to'] for item in chain], ['v1.1.0', 'v1.2.0'])
        self.assertEqual([item['from'] for item in chain], ['v1.0.0', 'v1.1.0'])
        self.assertEqual(chain[1]['url'], 'u2')
        self.assertEqual(updater.release_chain('v1.2.0', releases), [])

    def test_release_chain_broken(self):
        releases = [
            {'tag_name': 'v1.0.0', 'assets': []},
            {'tag_name': 'v1.1.0', 'assets': [
                {'name': 'AlGS-v1.1.0-update.zip',
                 'browser_download_url': 'u1'}]},
            {'tag_name': 'v1.2.0', 'assets': []},
        ]
        with self.assertRaises(updater.UpdateError) as ctx:
            updater.release_chain('v1.0.0', releases)
        self.assertIn('v1.2.0', str(ctx.exception))
        self.assertIn('manual', str(ctx.exception))

    def test_release_chain_unknown_current(self):
        with self.assertRaises(updater.UpdateError):
            updater.release_chain('v9.9.9', [{'tag_name': 'v1.0.0', 'assets': []}])


class UpdatePackageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def package(self, payload=None, deleted=(), **kwargs):
        payload = payload or {'module/a.py': b'new'}
        manifest = manifest_of('v1.0.0', 'v1.1.0', payload, deleted)
        path = os.path.join(self.tmp, 'update.zip')
        write_package(path, manifest, payload, **kwargs)
        return path

    def test_read_package(self):
        manifest, files = updater.read_update_package(
            self.package(), expected_from='v1.0.0')
        self.assertEqual(manifest['to'], 'v1.1.0')
        self.assertEqual(files, {'module/a.py': b'new'})

    def test_sha_mismatch(self):
        path = self.package()
        manifest = manifest_of('v1.0.0', 'v1.1.0', {'module/a.py': b'new'})
        manifest['sha256'] = {'module/a.py': '0' * 64}
        write_package(path, manifest, {'module/a.py': b'new'})
        with self.assertRaises(updater.UpdateError):
            updater.read_update_package(path)

    def test_zip_slip(self):
        path = self.package(payload={'../evil.py': b'x'})
        with self.assertRaises(updater.UpdateError):
            updater.read_update_package(path)

    def test_absolute_path(self):
        path = self.package(payload={'/evil.py': b'x'})
        with self.assertRaises(updater.UpdateError):
            updater.read_update_package(path)

    def test_unexpected_entry(self):
        path = self.package(extra={'AlGS/extra.py': b'x'})
        with self.assertRaises(updater.UpdateError):
            updater.read_update_package(path)

    def test_from_mismatch(self):
        with self.assertRaises(updater.UpdateError):
            updater.read_update_package(self.package(), expected_from='v0.9.0')


class ApplyUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, rel, data):
        path = os.path.join(self.tmp, rel)
        directory = os.path.dirname(path)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory)
        with open(path, 'wb') as f:
            f.write(data)

    def read(self, rel):
        with open(os.path.join(self.tmp, rel), 'rb') as f:
            return f.read()

    def marker(self):
        return updater.installed_version(self.tmp)

    def test_preserves_user_dirs(self):
        self.write('module/code.py', b'old')
        self.write('module/gone.py', b'gone')
        self.write('config/user.json', b'task config')
        self.write('config/template.json', b'old template')
        self.write('config/deploy.template.yaml', b'old deploy template')
        self.write('config/deploy.yaml', b'user deploy')
        self.write('toolkit/python.exe', b'python')
        self.write('log/2026.log', b'log')
        self.write('screenshots/a.png', b'png')
        self.write(updater.VERSION_FILE, b'v1.0.0\n')

        payload = {
            'module/code.py': b'new',
            'module/new.py': b'added',
            'config/template.json': b'new template',
            'config/deploy.template.yaml': b'new deploy template',
            'config/new.json': b'new config',
            'toolkit/new.exe': b'new toolkit',
            'log/new.log': b'new log',
            'screenshots/new.png': b'new png',
        }
        deleted = [
            'module/gone.py',
            'config/user.json',
            'config/deploy.yaml',
            'config/deploy.template-cn.yaml',
            'toolkit/python.exe',
            'log/2026.log',
            'screenshots/a.png',
        ]
        manifest = manifest_of('v1.0.0', 'v1.1.0', payload, deleted)
        target, writes, deletes = updater.plan_update(
            [(manifest, payload)], self.tmp, 'v1.0.0')
        updater.apply_update(self.tmp, writes, deletes, target)

        self.assertEqual(target, 'v1.1.0')
        self.assertEqual(self.marker(), 'v1.1.0')
        self.assertEqual(self.read('module/code.py'), b'new')
        self.assertEqual(self.read('module/new.py'), b'added')
        self.assertFalse(os.path.isfile(os.path.join(self.tmp, 'module/gone.py')))

        self.assertEqual(self.read('config/user.json'), b'task config')
        self.assertEqual(self.read('config/template.json'), b'new template')
        self.assertEqual(
            self.read('config/deploy.template.yaml'), b'new deploy template')
        self.assertEqual(self.read('config/deploy.yaml'), b'user deploy')
        self.assertFalse(os.path.isfile(os.path.join(self.tmp, 'config/new.json')))
        self.assertEqual(self.read('toolkit/python.exe'), b'python')
        self.assertFalse(os.path.isfile(os.path.join(self.tmp, 'toolkit/new.exe')))
        self.assertEqual(self.read('log/2026.log'), b'log')
        self.assertFalse(os.path.isfile(os.path.join(self.tmp, 'log/new.log')))
        self.assertEqual(self.read('screenshots/a.png'), b'png')
        self.assertFalse(os.path.isfile(os.path.join(self.tmp, 'screenshots/new.png')))

    def test_chain_nets_out_added_then_deleted(self):
        self.write('module/old.py', b'old')
        self.write(updater.VERSION_FILE, b'v1.0.0\n')
        package1 = manifest_of('v1.0.0', 'v1.1.0', {'module/tmp.py': b'tmp'})
        package2 = manifest_of('v1.1.0', 'v1.2.0', {},
                               deleted=['module/tmp.py', 'module/old.py'])
        target, writes, deletes = updater.plan_update(
            [(package1, {'module/tmp.py': b'tmp'}), (package2, {})],
            self.tmp, 'v1.0.0')
        self.assertEqual(target, 'v1.2.0')
        self.assertEqual(writes, {})
        self.assertEqual(deletes, ['module/old.py'])

    def test_broken_chain_rejected(self):
        self.write(updater.VERSION_FILE, b'v1.0.0\n')
        package = manifest_of('v1.1.0', 'v1.2.0', {'module/a.py': b'a'})
        with self.assertRaises(updater.UpdateError):
            updater.plan_update(
                [(package, {'module/a.py': b'a'})], self.tmp, 'v1.0.0')

    def test_failure_rolls_back(self):
        self.write('module/a.py', b'a')
        self.write('module/b.py', b'b')
        self.write(updater.VERSION_FILE, b'v1.0.0\n')

        original = updater.atomic_write
        calls = {'count': 0}

        def flaky(path, data):
            calls['count'] += 1
            if calls['count'] == 2:
                raise OSError('disk full')
            return original(path, data)

        updater.atomic_write = flaky
        try:
            with self.assertRaises(updater.UpdateError):
                updater.apply_update(
                    self.tmp,
                    {'module/a.py': b'a2', 'module/b.py': b'b2'},
                    [],
                    'v1.1.0',
                )
        finally:
            updater.atomic_write = original

        self.assertEqual(self.read('module/a.py'), b'a')
        self.assertEqual(self.read('module/b.py'), b'b')
        self.assertEqual(self.marker(), 'v1.0.0')


class UpdaterEntryTest(unittest.TestCase):
    """Public entry branches without network or a real installation."""

    def make(self, mode, auto_update):
        instance = updater.Updater.__new__(updater.Updater)
        instance.__dict__['AutoUpdate'] = auto_update
        instance.__dict__['state'] = 0
        instance.install_mode = lambda: mode
        return instance

    def test_updater_available_for_zip_install(self):
        self.assertTrue(self.make('zip', True).updater_available())
        self.assertFalse(self.make(None, True).updater_available(log=False))

    def test_update_zip_skips_when_autoupdate_off(self):
        instance = self.make('zip', False)
        instance.incremental_update = lambda: (_ for _ in ()).throw(
            AssertionError('must not run'))
        self.assertTrue(instance.update())

    def test_update_zip_runs_incremental(self):
        instance = self.make('zip', True)
        instance.incremental_update = lambda: True
        self.assertTrue(instance.update())

    def test_update_git_still_uses_git(self):
        instance = self.make('git', False)
        instance.git_install = lambda manual=False: None
        instance.pip_install = lambda: None
        self.assertTrue(instance.update(manual=True))

    def test_manual_update_ignores_autoupdate_off(self):
        instance = self.make('zip', False)
        instance.incremental_update = lambda: True
        self.assertTrue(instance.update(manual=True))

    def test_auto_update_off_still_skips(self):
        instance = self.make('zip', False)
        instance.incremental_update = lambda: (_ for _ in ()).throw(
            AssertionError('must not run'))
        self.assertTrue(instance.update(manual=False))

    def test_check_update_distinguishes_chain_from_network(self):
        instance = self.make('zip', True)
        instance.incremental_chain = lambda: (_ for _ in ()).throw(
            updater.UpdateError('release v1.2.0 has no update asset'))
        self.assertEqual(instance._check_incremental_update(), 'manual')

        instance = self.make('zip', True)
        instance.incremental_chain = lambda: (_ for _ in ()).throw(
            updater.UpdateNetworkError('offline'))
        self.assertFalse(instance._check_incremental_update())

    def test_check_update_dispatch(self):
        instance = self.make('zip', True)
        instance._check_incremental_update = lambda: 1
        instance.check_update()
        self.assertEqual(instance.state, 1)

        instance = self.make(None, True)
        instance.check_update()
        self.assertEqual(instance.state, 'unavailable')


if __name__ == '__main__':
    unittest.main()
