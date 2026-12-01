# -*- coding: utf-8 -*-
"""AlGS git-over-CDN client.

The AlGS repository publishes one incremental git pack per release, built by
`dev_tools/build_git_over_cdn.py` and attached to the GitHub Release. This
client downloads only `pack-<commit>.pack` / `.idx`, moves the remote-tracking
ref and runs `git reset --hard`, so updating never needs `git fetch`.

Asset layout is resolved by a source object:
    GithubReleaseSource     .../releases/latest/download/latest.json
                            .../releases/download/<tag>/<pack>
    DirectoryReleaseSource  <base>/latest.json, <base>/<tag>/<pack>

Switching to a self-hosted CDN only means passing another source; the client,
the manifest fields and the tests stay unchanged.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from typing import Callable, Generic, TypeVar

import requests
from requests.adapters import HTTPAdapter
from urllib.parse import quote

T = TypeVar("T")

DEFAULT_REPOSITORY = 'noelfwfaw/ALGS'
SCHEMA = 1
COMMIT_RE = re.compile(r'^[0-9a-f]{40}$')
SHA256_RE = re.compile(r'^[0-9a-f]{64}$')
# Tags and asset names become URL path segments and file names.
NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._+-]*$')
GITHUB_RE = re.compile(r'github\.com[/:]([^/]+)/([^/\s]+?)(?:\.git)?/?$')

MAX_JSON_BYTES = 64 * 1024
MAX_PACK_BYTES = 512 * 1024 * 1024


class cached_property(Generic[T]):
    """
    cached-property from https://github.com/pydanny/cached-property
    Add typing support

    A property that is only computed once per instance and then replaces itself
    with an ordinary attribute. Deleting the attribute resets the property.
    """

    def __init__(self, func: Callable[..., T]):
        self.func = func

    def __get__(self, obj, cls) -> T:
        if obj is None:
            return self

        value = obj.__dict__[self.func.__name__] = self.func(obj)
        return value


class PrintLogger:
    info = print
    warning = print
    error = print

    @staticmethod
    def attr(name, text):
        print(f'[{name}] {text}')


class LatestInfo(object):
    """Validated `latest.json`."""

    def __init__(self, tag, commit, pack, size, sha256, branch, previous_tag):
        self.tag = tag
        self.commit = commit
        self.pack = pack
        self.size = size
        self.sha256 = sha256
        self.branch = branch
        self.previous_tag = previous_tag

    def __repr__(self):
        return 'LatestInfo(tag=%r, commit=%r)' % (self.tag, self.commit)


def parse_latest(text):
    """Parse and validate `latest.json`.

    Args:
        text (str): Raw manifest.

    Returns:
        LatestInfo:

    Raises:
        ValueError: The manifest is not a well formed AlGS pack manifest.
    """
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ValueError('latest.json is not valid json: %s' % e)
    if not isinstance(data, dict):
        raise ValueError('latest.json must be an object')
    if data.get('schema') != SCHEMA:
        raise ValueError('unsupported latest.json schema: %r' % (data.get('schema'),))

    commit = data.get('commit')
    if not isinstance(commit, str) or not COMMIT_RE.match(commit):
        raise ValueError('latest.json commit is not a 40 hex commit id: %r' % (commit,))

    tag = data.get('tag')
    if not isinstance(tag, str) or not NAME_RE.match(tag):
        raise ValueError('latest.json tag is not a safe name: %r' % (tag,))

    pack = data.get('pack')
    if not isinstance(pack, str) or not NAME_RE.match(pack) or not pack.endswith('.zip'):
        raise ValueError('latest.json pack is not a safe zip name: %r' % (pack,))

    sha256 = data.get('sha256')
    if not isinstance(sha256, str) or not SHA256_RE.match(sha256):
        raise ValueError('latest.json sha256 is not 64 hex: %r' % (sha256,))

    size = data.get('size')
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_PACK_BYTES:
        raise ValueError('latest.json size is out of range: %r' % (size,))

    branch = data.get('branch')
    if branch is not None and (not isinstance(branch, str) or not NAME_RE.match(branch)):
        raise ValueError('latest.json branch is not a safe name: %r' % (branch,))

    previous = data.get('previous_tag')
    if previous is not None and (not isinstance(previous, str) or not NAME_RE.match(previous)):
        raise ValueError('latest.json previous_tag is not a safe name: %r' % (previous,))

    return LatestInfo(
        tag=tag,
        commit=commit,
        pack=pack,
        size=size,
        sha256=sha256,
        branch=branch,
        previous_tag=previous,
    )


class GithubReleaseSource(object):
    """GitHub Release assets, addressed through the `latest` redirect."""

    def __init__(self, repository=DEFAULT_REPOSITORY):
        self.repository = repository.strip('/')

    @classmethod
    def from_repository(cls, url):
        """Derive owner/repo from a github remote, defaulting to upstream AlGS."""
        match = GITHUB_RE.search(url or '')
        if match:
            return cls('%s/%s' % (match.group(1), match.group(2)))
        return cls()

    def latest_url(self):
        return 'https://github.com/%s/releases/latest/download/latest.json' % self.repository

    def asset_url(self, tag, name):
        return 'https://github.com/%s/releases/download/%s/%s' % (
            self.repository,
            quote(tag, safe=''),
            quote(name, safe=''),
        )


class DirectoryReleaseSource(object):
    """A plain HTTP folder: `<base>/latest.json` and `<base>/<tag>/<pack>`."""

    def __init__(self, base):
        self.base = base.rstrip('/')

    def latest_url(self):
        return '%s/latest.json' % self.base

    def asset_url(self, tag, name):
        return '%s/%s/%s' % (self.base, quote(tag, safe=''), quote(name, safe=''))


def _safe_member(name):
    """Reject anything that is not a bare file name (zip-slip defence)."""
    if not name or name != os.path.basename(name):
        return False
    if name in ('.', '..') or '..' in name.replace('\\', '/'):
        return False
    if name.startswith(('/', '\\')) or ':' in name:
        return False
    return True


class GitOverCdnClient:
    logger = PrintLogger()

    def __init__(self, folder, release=None, remote='origin', branch='master',
                 git='git', timeout=(5, 15), asset_timeout=(10, 120)):
        """
        Args:
            folder (str): Repository working tree.
            release (object): Source with `latest_url()` / `asset_url(tag, name)`.
            remote (str): Remote name whose tracking ref is updated.
            branch (str): Branch name.
            git (str): Git executable.
            timeout (tuple): (connect, read) timeout for latest.json.
            asset_timeout (tuple): (connect, read) timeout for the pack.
        """
        self.folder = folder.replace('\\', '/')
        self.release = release if release is not None else GithubReleaseSource()
        self.remote = remote
        self.branch = branch
        self.git = git
        self.timeout = timeout
        self.asset_timeout = asset_timeout

    def filepath(self, path):
        path = os.path.join(self.folder, '.git', path)
        return os.path.abspath(path).replace('\\', '/')

    @property
    def session(self):
        session = requests.Session()
        session.trust_env = False
        session.verify = os.environ.get('REQUESTS_CA_BUNDLE') or True
        session.mount('http://', HTTPAdapter(max_retries=3))
        session.mount('https://', HTTPAdapter(max_retries=3))
        return session

    @cached_property
    def current_commit(self):
        """Commit the remote-tracking ref points at, '' when unreadable."""
        for name in [
            './refs/remotes/%s/%s' % (self.remote, self.branch),
            './refs/heads/%s' % self.branch,
            'ORIG_HEAD',
            'HEAD',
        ]:
            path = self.filepath(name)
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    text = f.read()
            except FileNotFoundError:
                continue
            except Exception as e:
                self.logger.error('Failed to get local commit: %s' % e)
                continue
            match = re.search(r'([0-9a-f]{40})', text)
            if match:
                commit = match.group(1)
                self.logger.attr('CurrentCommit', commit)
                return commit
        return ''

    def fetch_latest(self):
        """Download and validate latest.json, None on any failure."""
        url = self.release.latest_url()
        self.logger.info('Fetch url: %s' % url)
        try:
            resp = self.session.get(url, timeout=self.timeout)
        except Exception as e:
            self.logger.error('Failed to get latest manifest: %s' % e)
            return None
        if resp.status_code != 200:
            self.logger.error('Failed to get latest manifest, status=%s' % resp.status_code)
            return None
        if len(resp.content) > MAX_JSON_BYTES:
            self.logger.error('Latest manifest is too large: %d bytes' % len(resp.content))
            return None
        try:
            info = parse_latest(resp.content.decode('utf-8'))
        except (ValueError, UnicodeDecodeError) as e:
            self.logger.error('Invalid latest manifest: %s' % e)
            return None
        if info.branch and info.branch != self.branch:
            self.logger.error('Latest manifest is for branch %r, local branch is %r' % (
                info.branch, self.branch))
            return None
        self.logger.attr('LatestCommit', info.commit)
        return info

    @cached_property
    def latest_info(self):
        return self.fetch_latest()

    def download_pack(self, info):
        """Download the pack zip, check size and sha256, then install it."""
        url = self.release.asset_url(info.tag, info.pack)
        self.logger.info('Fetch url: %s' % url)
        try:
            resp = self.session.get(url, timeout=self.asset_timeout)
        except Exception as e:
            self.logger.error('Failed to download pack: %s' % e)
            return False
        if resp.status_code != 200:
            self.logger.error('Failed to download pack, status=%s' % resp.status_code)
            return False

        data = resp.content
        if len(data) != info.size:
            self.logger.error('Pack size mismatch: expected %d, got %d' % (info.size, len(data)))
            return False
        digest = hashlib.sha256(data).hexdigest()
        if digest != info.sha256:
            self.logger.error('Pack sha256 mismatch: expected %s, got %s' % (info.sha256, digest))
            return False

        return self.install_pack(data, info.commit)

    def install_pack(self, data, commit):
        """Unpack pack/idx into .git/objects/pack after git validates the pair."""
        expected = set(['pack-%s.pack' % commit, 'pack-%s.idx' % commit])
        try:
            zipped = zipfile.ZipFile(io.BytesIO(data))
            names = zipped.namelist()
        except zipfile.BadZipFile as e:
            self.logger.error('Pack archive is not a zip file: %s' % e)
            return False

        if len(names) != len(expected) or set(names) != expected:
            self.logger.error('Unexpected pack archive members: %s' % names)
            return False
        for name in names:
            if not _safe_member(name):
                self.logger.error('Unsafe pack archive member: %r' % name)
                return False

        pack_dir = self.filepath('objects/pack')
        if not os.path.isdir(pack_dir):
            os.makedirs(pack_dir)
        work = tempfile.mkdtemp(prefix='.goc-', dir=pack_dir)
        try:
            for name in sorted(expected):
                target = os.path.join(work, name)
                written = 0
                with zipped.open(name) as source, open(target, 'wb') as out:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > MAX_PACK_BYTES:
                            self.logger.error('Pack member is too large: %s' % name)
                            return False
                        out.write(chunk)
            # git itself checks the pack index and object headers.
            code, output = self.git_command(
                'verify-pack', '-v', os.path.join(work, 'pack-%s.idx' % commit))
            if code != 0:
                self.logger.error('Downloaded pack is broken: %s' % output.strip())
                return False
            # Pack first: an idx without its pack would look like a broken repo.
            order = ['pack-%s.pack' % commit, 'pack-%s.idx' % commit]
            placed = []
            try:
                for name in order:
                    os.replace(os.path.join(work, name), os.path.join(pack_dir, name))
                    placed.append(name)
            except Exception:
                for name in placed:
                    try:
                        os.remove(os.path.join(pack_dir, name))
                    except OSError:
                        pass
                raise
            return True
        except Exception as e:
            self.logger.error('Failed to install pack: %s' % e)
            return False
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def has_commit(self, commit):
        """True when the object is already in the local object database."""
        code, _ = self.git_command('cat-file', '-e', '%s^{commit}' % commit)
        return code == 0

    def contains(self, commit):
        """True when `commit` is an ancestor of HEAD, i.e. the checkout is at or past it."""
        code, _ = self.git_command('merge-base', '--is-ancestor', commit, 'HEAD')
        return code == 0

    def update_refs(self, commit):
        """Point refs/remotes/<remote>/<branch> at `commit` atomically."""
        path = self.filepath('./refs/remotes/%s/%s' % (self.remote, self.branch))
        self.logger.info('Update refs: %s' % path)
        directory = os.path.dirname(path)
        try:
            if not os.path.isdir(directory):
                os.makedirs(directory)
            tmp = path + '.tmp'
            with open(tmp, 'w', encoding='utf-8', newline='') as f:
                f.write('%s\n' % commit)
            os.replace(tmp, path)
            return True
        except Exception as e:
            self.logger.error('Failed to update refs: %s' % e)
            return False

    def git_command(self, *args, timeout=300):
        """Run git in the repository folder.

        Returns:
            tuple: (returncode, merged stdout+stderr as text)
        """
        cmd = [self.git] + [str(arg) for arg in args]
        self.logger.info('Execute: %s' % cmd)
        try:
            proc = subprocess.run(
                cmd,
                cwd=self.folder,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
        except Exception as e:
            return 1, str(e)
        return proc.returncode, proc.stdout.decode('utf-8', 'replace')

    def git_reset(self, commit):
        """Hard reset to `commit` and verify HEAD really moved."""
        for lock in [
            'index.lock',
            'HEAD.lock',
            'refs/heads/%s.lock' % self.branch,
            'refs/remotes/%s/%s.lock' % (self.remote, self.branch),
        ]:
            path = self.filepath(lock)
            if os.path.exists(path):
                self.logger.info('Lock file %s exists, removing' % path)
                try:
                    os.remove(path)
                except OSError as e:
                    self.logger.error('Failed to remove lock file: %s' % e)
                    return False

        code, output = self.git_command('reset', '--hard', commit)
        if code != 0:
            self.logger.error('git reset failed: %s' % output.strip())
            return False
        code, head = self.git_command('rev-parse', 'HEAD')
        if code != 0 or head.strip() != commit:
            self.logger.error('HEAD is %r after reset, expected %s' % (head.strip(), commit))
            return False
        return True

    def get_status(self):
        """
        Returns:
            str: 'uptodate' if repo is up-to-date
                'behind' if repos is not up-to-date
                'failed' if failed
        """
        current = self.current_commit
        info = self.latest_info
        if not current:
            self.logger.error('Failed to get current commit')
            return 'failed'
        if not info:
            self.logger.error('Failed to get latest commit')
            return 'failed'
        if current == info.commit:
            self.logger.info('Already up to date')
            return 'uptodate'
        self.logger.info('Current repo is behind remote')
        return 'behind'

    def update(self):
        """
        Returns:
            bool: If the repository was updated (or already up-to-date).
        """
        current = self.current_commit
        if not current:
            self.logger.error('Failed to get current commit')
            return False
        info = self.latest_info
        if not info:
            self.logger.error('Failed to get latest commit')
            return False

        # A checkout at or past the pack commit needs nothing from the pack.
        # `master` moves on between releases, and the remote-tracking ref can
        # lag behind HEAD, so resetting here would roll the tree backwards.
        if self.contains(info.commit):
            self.logger.info('Already contains the pack commit')
            return True

        if self.has_commit(info.commit):
            self.logger.info('Commit is already present locally, skipping download')
        else:
            if not self.download_pack(info):
                return False

        if not self.update_refs(info.commit):
            return False
        if not self.git_reset(info.commit):
            # Leave the repository as it was: the tracking ref moved before
            # the reset, so put it back when the reset did not stick.
            self.update_refs(current)
            return False
        self.logger.info('Update success')
        # Keep repeated get_status()/update() calls on this instance honest.
        self.__dict__['current_commit'] = info.commit
        return True
