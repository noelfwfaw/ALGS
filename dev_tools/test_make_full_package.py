# -*- coding: utf-8 -*-
"""Offline tests for the release package builder."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile

from dev_tools import make_full_package as pkg


def git(root, *args):
    subprocess.check_call(
        ['git', '-c', 'user.name=test', '-c', 'user.email=test@example.com'] +
        list(args),
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def write(root, rel, data):
    path = os.path.join(root, rel)
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    with open(path, 'wb') as f:
        f.write(data)


class MakePackageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        git(self.tmp, 'init', '-q')
        write(self.tmp, 'a.txt', b'a1')
        write(self.tmp, 'b.txt', b'b1')
        git(self.tmp, 'add', '.')
        git(self.tmp, 'commit', '-qm', 'one')
        git(self.tmp, 'tag', 'v1.0.0')

        write(self.tmp, 'a.txt', b'a2')
        os.remove(os.path.join(self.tmp, 'b.txt'))
        write(self.tmp, 'c.txt', b'c1')
        git(self.tmp, 'add', '-A')
        git(self.tmp, 'commit', '-qm', 'two')
        git(self.tmp, 'tag', 'v2.0.0')

    def test_previous_tag(self):
        self.assertEqual(pkg.previous_tag('v2.0.0', root=self.tmp), 'v1.0.0')
        self.assertIsNone(pkg.previous_tag('v1.0.0', root=self.tmp))

    def test_changed_files(self):
        changed = pkg.changed_files('v1.0.0', 'v2.0.0', root=self.tmp)
        self.assertEqual(changed['added'], ['c.txt'])
        self.assertEqual(changed['modified'], ['a.txt'])
        self.assertEqual(changed['deleted'], ['b.txt'])

    def test_build_update(self):
        dist = os.path.join(self.tmp, 'dist')
        path = pkg.build_update('v2.0.0', dist=dist, root=self.tmp)
        self.assertTrue(os.path.isfile(path))

        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            manifest = json.loads(z.read('update.json').decode('utf-8'))
            self.assertEqual(names, {'update.json', 'AlGS/a.txt', 'AlGS/c.txt'})
            self.assertEqual(manifest['from'], 'v1.0.0')
            self.assertEqual(manifest['to'], 'v2.0.0')
            self.assertEqual(manifest['added'], ['c.txt'])
            self.assertEqual(manifest['modified'], ['a.txt'])
            self.assertEqual(manifest['deleted'], ['b.txt'])
            self.assertEqual(manifest['sha256']['a.txt'], hashlib.sha256(b'a2').hexdigest())
            self.assertEqual(manifest['sha256']['c.txt'], hashlib.sha256(b'c1').hexdigest())

        pkg.verify_update(path)

    def test_first_release_skips_update(self):
        dist = os.path.join(self.tmp, 'dist')
        path = pkg.build_update('v1.0.0', dist=dist, root=self.tmp)
        self.assertIsNone(path)
        self.assertFalse(os.path.isfile(
            os.path.join(dist, 'AlGS-v1.0.0-update.zip')))

    def test_full_package_has_version_marker(self):
        write(self.tmp, 'code.py', b'code')
        target = os.path.join(self.tmp, 'AlGS-v9.9.9-full.zip')
        pkg.write_full(target, 'v9.9.9', ['code.py'], [], root=self.tmp)
        with zipfile.ZipFile(target) as z:
            self.assertEqual(
                z.read('AlGS/.algs-version').decode('utf-8'), 'v9.9.9\n')
            self.assertEqual(z.read('AlGS/code.py'), b'code')


if __name__ == '__main__':
    unittest.main()
