# -*- coding: utf-8 -*-
"""Offline tests for the AlGS GitOverCdn pack channel.

No network: a local HTTP server serves the same layout the GitHub Release
assets have, and every repository is a throw-away temp repo.
"""
import functools
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import zipfile
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from deploy.git import GitManager
from deploy.git_over_cdn.client import (
    DirectoryReleaseSource,
    GithubReleaseSource,
    GitOverCdnClient,
    _safe_member,
    parse_latest,
)
from dev_tools import build_git_over_cdn as goc


def git(root, *args):
    subprocess.check_call(
        ['git', '-c', 'user.name=test', '-c', 'user.email=test@example.com'] +
        list(args),
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def git_out(root, *args):
    return subprocess.check_output(['git'] + list(args), cwd=root).decode().strip()


def write(root, rel, data):
    path = os.path.join(root, rel)
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    with open(path, 'wb') as f:
        f.write(data)


def make_source(root):
    """v1.0.0 then v2.0.0, with a modified and a new file."""
    git(root, 'init', '-q')
    write(root, 'a.txt', b'a1')
    git(root, 'add', '.')
    git(root, 'commit', '-qm', 'one')
    git(root, 'tag', 'v1.0.0')
    write(root, 'a.txt', b'a2')
    write(root, 'c.txt', b'c1')
    git(root, 'add', '-A')
    git(root, 'commit', '-qm', 'two')
    git(root, 'tag', 'v2.0.0')


def make_checkout(root, source, commit):
    """A clone that only knows `commit` (as refs/remotes/origin/master)."""
    if not os.path.isdir(root):
        os.makedirs(root)
    git(root, 'init', '-q')
    git(root, 'remote', 'add', 'origin', source)
    git(root, 'fetch', '-q', 'origin', commit)
    git(root, 'update-ref', 'refs/remotes/origin/master', commit)
    git(root, 'reset', '-q', '--hard', commit)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def serve(directory):
    handler = functools.partial(QuietHandler, directory=directory)
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.daemon = True
    thread.start()
    try:
        yield 'http://127.0.0.1:%d' % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def publish(dist, info):
    """Copy the pack next to latest.json under <dist>/<tag>/, as CI does."""
    tag_dir = os.path.join(dist, info['tag'])
    if not os.path.isdir(tag_dir):
        os.makedirs(tag_dir)
    shutil.copy(info['pack_path'], tag_dir)


def manifest(dist, tag, commit, zip_name, data, previous='v1.0.0', branch='master'):
    info = {
        'schema': 1,
        'tag': tag,
        'commit': commit,
        'previous_tag': previous,
        'previous_commit': '',
        'branch': branch,
        'pack': zip_name,
        'size': len(data),
        'sha256': hashlib.sha256(data).hexdigest(),
    }
    with open(os.path.join(dist, 'latest.json'), 'w') as f:
        f.write(json.dumps(info))
    return info


class PackBuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, 'repo')
        os.makedirs(self.repo)
        make_source(self.repo)
        self.dist = os.path.join(self.tmp, 'dist')

    def test_pack_holds_only_new_objects(self):
        info = goc.build('v2.0.0', dist=self.dist, root=self.repo)
        self.assertIsNotNone(info)
        new = git_out(self.repo, 'rev-parse', 'v2.0.0^{commit}')
        old = git_out(self.repo, 'rev-parse', 'v1.0.0^{commit}')
        self.assertEqual(info['commit'], new)
        self.assertEqual(info['previous_tag'], 'v1.0.0')
        self.assertEqual(info['previous_commit'], old)
        self.assertEqual(info['object_count'], goc.object_count(old, new, root=self.repo))

        with zipfile.ZipFile(info['pack_path']) as z:
            self.assertEqual(
                set(z.namelist()),
                set(['pack-%s.pack' % new, 'pack-%s.idx' % new]))

        with open(info['latest_path']) as f:
            latest = json.load(f)
        with open(info['pack_path'], 'rb') as f:
            data = f.read()
        self.assertEqual(latest['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(latest['size'], os.path.getsize(info['pack_path']))
        self.assertEqual(latest['pack'], 'AlGS-v2.0.0-gitovercdn.zip')
        with open(info['latest_path']) as f:
            parsed = parse_latest(f.read())
        self.assertEqual(parsed.commit, new)

    def test_branch_argument(self):
        info = goc.build('v2.0.0', branch='release-1', dist=self.dist, root=self.repo)
        with open(info['latest_path']) as f:
            self.assertEqual(json.load(f)['branch'], 'release-1')

    def test_detached_head_requires_branch(self):
        git(self.repo, 'checkout', '-q', 'v2.0.0')
        with self.assertRaises(goc.GitError):
            goc.build('v2.0.0', dist=self.dist, root=self.repo)

    def test_first_release_is_skipped(self):
        self.assertIsNone(goc.build('v1.0.0', dist=self.dist, root=self.repo))
        self.assertFalse(os.path.isfile(os.path.join(self.dist, 'latest.json')))

    def test_previous_commit_argument(self):
        old = git_out(self.repo, 'rev-parse', 'v1.0.0')
        info = goc.build('v2.0.0', previous_commit=old, dist=self.dist, root=self.repo)
        self.assertEqual(info['previous_commit'], old)

    def test_non_ancestor_previous_is_rejected(self):
        git(self.repo, 'checkout', '-q', '-b', 'side', 'v1.0.0')
        write(self.repo, 'b.txt', b'b')
        git(self.repo, 'add', '.')
        git(self.repo, 'commit', '-qm', 'side')
        git(self.repo, 'tag', 'v1.5.0')
        git(self.repo, 'checkout', '-q', 'master')
        with self.assertRaises(goc.GitError):
            goc.build('v2.0.0', previous='v1.5.0', dist=self.dist, root=self.repo)


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, 'repo')
        os.makedirs(self.repo)
        make_source(self.repo)
        self.dist = os.path.join(self.tmp, 'dist')
        self.info = goc.build('v2.0.0', dist=self.dist, root=self.repo)
        publish(self.dist, self.info)
        self.old = git_out(self.repo, 'rev-parse', 'v1.0.0')
        self.new = git_out(self.repo, 'rev-parse', 'v2.0.0')
        self.dest = os.path.join(self.tmp, 'dest')
        make_checkout(self.dest, self.repo, self.old)

    def client(self, base):
        return GitOverCdnClient(folder=self.dest, release=DirectoryReleaseSource(base))

    def assert_untouched(self):
        self.assertEqual(git_out(self.dest, 'rev-parse', 'HEAD'), self.old)
        self.assertEqual(
            git_out(self.dest, 'rev-parse', 'refs/remotes/origin/master'), self.old)
        with open(os.path.join(self.dest, 'a.txt')) as f:
            self.assertEqual(f.read(), 'a1')

    def test_update_applies_incremental_pack(self):
        with serve(self.dist) as base:
            client = self.client(base)
            self.assertEqual(client.get_status(), 'behind')
            self.assertTrue(client.update())
        self.assertEqual(git_out(self.dest, 'rev-parse', 'HEAD'), self.new)
        with open(os.path.join(self.dest, 'a.txt')) as f:
            self.assertEqual(f.read(), 'a2')
        with open(os.path.join(self.dest, 'c.txt')) as f:
            self.assertEqual(f.read(), 'c1')

    def test_already_up_to_date(self):
        with serve(self.dist) as base:
            client = self.client(base)
            self.assertTrue(client.update())
            self.assertEqual(client.get_status(), 'uptodate')
            self.assertTrue(client.update())
        self.assertEqual(git_out(self.dest, 'rev-parse', 'HEAD'), self.new)

    def test_checkout_past_pack_is_not_rewound(self):
        """`master` keeps moving after the release; the pack must not roll it back."""
        with serve(self.dist) as base:
            self.assertTrue(self.client(base).update())
            write(self.dest, 'later.txt', b'later')
            git(self.dest, 'add', '.')
            git(self.dest, 'commit', '-qm', 'after release')
            head = git_out(self.dest, 'rev-parse', 'HEAD')
            self.assertTrue(self.client(base).update())
        self.assertEqual(git_out(self.dest, 'rev-parse', 'HEAD'), head)
        self.assertTrue(os.path.isfile(os.path.join(self.dest, 'later.txt')))

    def test_missing_manifest_keeps_repo(self):
        empty = os.path.join(self.tmp, 'empty')
        os.makedirs(empty)
        with serve(empty) as base:
            self.assertFalse(self.client(base).update())
        self.assert_untouched()

    def test_malformed_commit_rejected(self):
        with serve(self.dist) as base:
            client = self.client(base)
            with open(self.info['pack_path'], 'rb') as f:
                data = f.read()
            manifest(self.dist, 'v2.0.0', self.new[:39], self.info['pack'], data)
            self.assertFalse(client.update())
        self.assert_untouched()

    def test_unknown_commit_rejected(self):
        """A well formed commit that the archive was not built for."""
        with open(self.info['pack_path'], 'rb') as f:
            data = f.read()
        manifest(self.dist, 'v2.0.0', 'f' * 40, self.info['pack'], data)
        with serve(self.dist) as base:
            self.assertFalse(self.client(base).update())
        self.assert_untouched()
        pack_dir = os.path.join(self.dest, '.git', 'objects', 'pack')
        self.assertFalse(os.path.isfile(os.path.join(pack_dir, 'pack-%s.pack' % ('f' * 40))))

    def test_wrong_size_rejected(self):
        with open(self.info['pack_path'], 'rb') as f:
            data = f.read()
        info = manifest(self.dist, 'v2.0.0', self.new, self.info['pack'], data)
        info['size'] = len(data) + 1
        with open(os.path.join(self.dist, 'latest.json'), 'w') as f:
            f.write(json.dumps(info))
        with serve(self.dist) as base:
            self.assertFalse(self.client(base).update())
        self.assert_untouched()

    def test_wrong_sha256_rejected(self):
        with open(self.info['pack_path'], 'rb') as f:
            data = f.read()
        info = manifest(self.dist, 'v2.0.0', self.new, self.info['pack'], data)
        info['sha256'] = '0' * 64
        with open(os.path.join(self.dist, 'latest.json'), 'w') as f:
            f.write(json.dumps(info))
        with serve(self.dist) as base:
            self.assertFalse(self.client(base).update())
        self.assert_untouched()

    def test_zip_slip_member_rejected(self):
        with zipfile.ZipFile(self.info['pack_path']) as z:
            pack = z.read('pack-%s.pack' % self.new)
            idx = z.read('pack-%s.idx' % self.new)
        evil_path = os.path.join(self.tmp, 'evil.zip')
        with zipfile.ZipFile(evil_path, 'w') as z:
            z.writestr('pack-%s.pack' % self.new, pack)
            z.writestr('pack-%s.idx' % self.new, idx)
            z.writestr('../escape.txt', b'pwned')
        with open(evil_path, 'rb') as f:
            evil = f.read()
        shutil.copy(evil_path, os.path.join(self.dist, self.info['tag'], 'evil.zip'))
        manifest(self.dist, 'v2.0.0', self.new, 'evil.zip', evil)
        with serve(self.dist) as base:
            self.assertFalse(self.client(base).update())
        self.assert_untouched()
        self.assertFalse(os.path.isfile(os.path.join(self.tmp, 'escape.txt')))

    def test_corrupt_pack_rejected(self):
        with zipfile.ZipFile(self.info['pack_path']) as z:
            idx = z.read('pack-%s.idx' % self.new)
        broken_path = os.path.join(self.tmp, 'broken.zip')
        with zipfile.ZipFile(broken_path, 'w') as z:
            z.writestr('pack-%s.pack' % self.new, b'not a real pack')
            z.writestr('pack-%s.idx' % self.new, idx)
        with open(broken_path, 'rb') as f:
            broken = f.read()
        shutil.copy(broken_path, os.path.join(self.dist, self.info['tag'], 'broken.zip'))
        manifest(self.dist, 'v2.0.0', self.new, 'broken.zip', broken)
        with serve(self.dist) as base:
            self.assertFalse(self.client(base).update())
        self.assert_untouched()
        pack_dir = os.path.join(self.dest, '.git', 'objects', 'pack')
        self.assertFalse(os.path.isfile(os.path.join(pack_dir, 'pack-%s.pack' % self.new)))
        self.assertFalse(os.path.isfile(os.path.join(pack_dir, 'pack-%s.idx' % self.new)))


class ParseTest(unittest.TestCase):
    def good(self, **overrides):
        data = {
            'schema': 1,
            'tag': 'v2.0.0',
            'commit': 'a' * 40,
            'previous_tag': 'v1.0.0',
            'branch': 'master',
            'pack': 'AlGS-v2.0.0-gitovercdn.zip',
            'size': 10,
            'sha256': 'b' * 64,
        }
        data.update(overrides)
        return json.dumps(data)

    def test_valid(self):
        info = parse_latest(self.good())
        self.assertEqual(info.commit, 'a' * 40)

    def test_rejects_bad_fields(self):
        cases = [
            self.good(commit='a' * 39),
            self.good(commit='A' * 40),
            self.good(commit='../../etc'),
            self.good(tag='../v2'),
            self.good(pack='../bad.zip'),
            self.good(pack='AlGS.zip.txt'),
            self.good(sha256='b' * 63),
            self.good(size=0),
            self.good(size='10'),
            self.good(size=10 ** 12),
            self.good(branch='dev/../evil'),
            self.good(schema=2),
            'not json',
            '[]',
        ]
        for text in cases:
            with self.assertRaises(ValueError, msg=text):
                parse_latest(text)

    def test_safe_member(self):
        self.assertTrue(_safe_member('pack-%s.pack' % ('a' * 40)))
        for name in ['../x', 'a/b', '\\x', 'C:x', '', '.', '..', 'a/../b']:
            self.assertFalse(_safe_member(name), name)


class SourceTest(unittest.TestCase):
    def test_github_urls(self):
        source = GithubReleaseSource.from_repository('https://github.com/noelfwfaw/ALGS.git')
        self.assertEqual(
            source.latest_url(),
            'https://github.com/noelfwfaw/ALGS/releases/latest/download/latest.json')
        self.assertEqual(
            source.asset_url('v1.0.0', 'pack.zip'),
            'https://github.com/noelfwfaw/ALGS/releases/download/v1.0.0/pack.zip')

    def test_non_github_falls_back_to_algs(self):
        source = GithubReleaseSource.from_repository('https://gitee.com/someone/fork')
        self.assertIn('noelfwfaw/ALGS', source.latest_url())


class _FakeGoc(object):
    def __init__(self, result):
        self.result = result
        self.calls = 0

    def update(self):
        self.calls += 1
        return self.result


class _FakeManager(object):
    AutoUpdate = True
    GitOverCdn = True
    Repository = 'https://github.com/noelfwfaw/ALGS.git'
    Branch = 'master'
    GitProxy = ''
    SSLVerify = True

    def __init__(self, result):
        self._goc = _FakeGoc(result)
        self.git_init_calls = 0

    @property
    def goc_client(self):
        return self._goc

    def ensure_git_ca_bundle(self):
        # Production `git_install()` sets GIT_SSL_CAINFO before touching the
        # network; the fake manager has no toolkit to inspect.
        pass

    def git_repository_init(self, **kwargs):
        self.git_init_calls += 1


class ConfigDefaultTest(unittest.TestCase):
    def test_git_over_cdn_default_on(self):
        from deploy.config import ConfigModel
        self.assertTrue(ConfigModel.GitOverCdn)


class FallbackTest(unittest.TestCase):
    """`git_install` must keep the plain git updater as the safe path."""

    def test_pack_success_still_follows_master(self):
        # The pack only reaches the last release; the fetch after it is what
        # follows master.
        manager = _FakeManager(True)
        GitManager.git_install(manager)
        self.assertEqual(manager._goc.calls, 1)
        self.assertEqual(manager.git_init_calls, 1)

    def test_failure_falls_back_to_git(self):
        manager = _FakeManager(False)
        GitManager.git_install(manager)
        self.assertEqual(manager._goc.calls, 1)
        self.assertEqual(manager.git_init_calls, 1)

    def test_flag_off_never_touches_pack(self):
        manager = _FakeManager(True)
        manager.GitOverCdn = False
        GitManager.git_install(manager)
        self.assertEqual(manager._goc.calls, 0)
        self.assertEqual(manager.git_init_calls, 1)

    def test_autoupdate_off_does_nothing(self):
        manager = _FakeManager(True)
        manager.AutoUpdate = False
        GitManager.git_install(manager)
        self.assertEqual(manager._goc.calls, 0)
        self.assertEqual(manager.git_init_calls, 0)


if __name__ == '__main__':
    unittest.main()
