import datetime
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import tempfile
import threading
import time
import zipfile
from typing import Generator, List, Tuple

import requests
from deploy.atomic import atomic_read_bytes, atomic_read_text, atomic_remove, atomic_write
from deploy.config import ExecutionError
from deploy.git import GitManager
from deploy.pip import PipManager
from deploy.utils import DEPLOY_CONFIG
from module.base.retry import retry
from module.logger import logger
from module.webui.config import DeployConfig
from module.webui.process_manager import ProcessManager
from module.webui.setting import State
from module.webui.utils import TaskHandler, get_next_time

# Incremental updates work on release installs without `.git/`. The marker is
# written into the full package by dev_tools/make_full_package.py.
VERSION_FILE = '.algs-version'
UPDATE_MANIFEST = 'update.json'
UPDATE_PREFIX = 'AlGS/'
# User data. An update package never writes or deletes anything below these,
# except the tracked templates in config/ that ship with the code.
PROTECTED_PREFIXES = ('toolkit/', 'log/', 'screenshots/')
CONFIG_PREFIX = 'config/'
# Tracked templates are updated with the code. Instance configs
# (config/<name>.json), deploy.yaml and override.yaml stay untouched.
CONFIG_TEMPLATES = ('config/template.json',)
CONNECT_TIMEOUT = 10
READ_TIMEOUT = 60

# toolkit 里的 certifi 很旧，且杀毒/代理做 HTTPS 拦截时，requests 会
# CERTIFICATE_VERIFY_FAILED，更新检查就整个用不了。Windows 根证书导出成 PEM
# 给 requests 用，正好是浏览器信任的那一份；非 Windows 或导出失败回落 certifi。
_ca_bundle = None


def system_ca_bundle():
    global _ca_bundle
    if _ca_bundle is None:
        try:
            pems = []
            for store in ('ROOT', 'CA'):
                for der, encoding, _ in ssl.enum_certificates(store):
                    if encoding == 'x509_asn':
                        pems.append(ssl.DER_cert_to_PEM_cert(der))
            path = os.path.join(tempfile.gettempdir(), 'algs-system-ca.pem')
            with open(path, 'w') as f:
                f.write(''.join(pems))
            _ca_bundle = path if pems else ''
        except Exception:
            # 非 Windows 没有 enum_certificates，或根证书库读不出来
            _ca_bundle = ''
    return _ca_bundle or None


class UpdateError(Exception):
    pass


class UpdateNetworkError(UpdateError):
    """GitHub API or download failure, not a broken release chain."""


def parse_version(tag):
    """'v1.68.1' -> (1, 68, 1), enough to order release tags."""
    return tuple(int(x) for x in re.findall(r'\d+', tag)) or (0,)


def installed_version(root):
    """Version tag written next to the code, empty for a git checkout."""
    return atomic_read_text(os.path.join(root, VERSION_FILE)).strip()


def install_mode(root):
    """'git', 'zip' (release package) or None (Source code zip without marker)."""
    if os.path.isdir(os.path.join(root, '.git')):
        return 'git'
    if installed_version(root):
        return 'zip'
    return None


def update_asset_name(tag):
    return 'AlGS-%s-update.zip' % tag


def release_chain(current, releases):
    """Incremental packages from `current` to the newest release, oldest first.

    Every newer release must ship its update asset. A missing one breaks the
    chain: the install cannot jump over it, and the caller asks the user to
    update manually instead of downloading a full package.
    """
    parsed = {}
    for release in releases:
        tag = (release.get('tag_name') or '').strip()
        if not tag or release.get('draft') or release.get('prerelease'):
            continue
        parsed.setdefault(tag, release)

    if current not in parsed:
        raise UpdateError(
            'installed version %s is not a GitHub release, manual update required'
            % current
        )

    current_version = parse_version(current)
    newer = sorted(
        (parse_version(tag), tag) for tag in parsed if parse_version(tag) > current_version
    )

    chain = []
    previous = current
    for _, tag in newer:
        asset = None
        for item in parsed[tag].get('assets') or []:
            if item.get('name') == update_asset_name(tag):
                asset = item
                break
        if not asset:
            raise UpdateError(
                'release %s has no %s, manual update required'
                % (tag, update_asset_name(tag))
            )
        chain.append({
            'from': previous,
            'to': tag,
            'url': asset.get('browser_download_url'),
        })
        previous = tag
    return chain


def safe_relative_path(path):
    """Reject absolute paths and `..`, so a package cannot escape the root."""
    if not path or path.startswith('/') or '\\' in path or ':' in path:
        raise UpdateError('unsafe path in update package: %r' % path)
    parts = path.split('/')
    if any(part in ('', '.', '..') for part in parts):
        raise UpdateError('unsafe path in update package: %r' % path)
    return path


def is_protected(path):
    # Windows paths are case-insensitive; compare lowercased to stay safe.
    path = path.lower()
    if path.startswith(PROTECTED_PREFIXES):
        return True
    if path.startswith(CONFIG_PREFIX):
        if path in CONFIG_TEMPLATES:
            return False
        return not (path.startswith('config/deploy.template') and path.endswith('.yaml'))
    return False


def _manifest_files(manifest):
    for key in ('from', 'to', 'added', 'modified', 'deleted', 'sha256'):
        if key not in manifest:
            raise UpdateError('update.json is missing %r' % key)
    hashes = manifest['sha256']
    if not isinstance(hashes, dict):
        raise UpdateError('update.json sha256 must be an object')
    for key in ('added', 'modified', 'deleted'):
        if not isinstance(manifest[key], list):
            raise UpdateError('update.json %s must be a list' % key)

    files = []
    for key in ('added', 'modified'):
        for path in manifest[key]:
            path = safe_relative_path(path)
            if path not in hashes:
                raise UpdateError('update.json has no sha256 for %s' % path)
            if path not in files:
                files.append(path)
    for path in manifest['deleted']:
        safe_relative_path(path)
    return files


def read_update_package(path, expected_from=None):
    """Validate one update zip and return (manifest, {relative path: bytes}).

    Checks the manifest shape, every file hash, and that the zip contains
    exactly the entries `update.json` lists.
    """
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if len(names) != len(set(names)):
            raise UpdateError('update package has duplicate entries')
        if UPDATE_MANIFEST not in names:
            raise UpdateError('update package has no %s' % UPDATE_MANIFEST)
        try:
            manifest = json.loads(z.read(UPDATE_MANIFEST).decode('utf-8'))
        except ValueError:
            raise UpdateError('update.json is not valid JSON')

        files = _manifest_files(manifest)
        expected = set([UPDATE_MANIFEST])
        expected.update(UPDATE_PREFIX + path for path in files)
        if set(names) != expected:
            raise UpdateError(
                'update package entries do not match update.json: %s'
                % sorted(set(names) ^ expected)
            )
        if expected_from is not None and manifest['from'] != expected_from:
            raise UpdateError(
                'update package is from %s, expected %s'
                % (manifest['from'], expected_from)
            )

        data = {}
        for path in files:
            raw = z.read(UPDATE_PREFIX + path)
            if hashlib.sha256(raw).hexdigest() != manifest['sha256'][path]:
                raise UpdateError('sha256 mismatch for %s' % path)
            data[path] = raw
    return manifest, data


_DROP = object()


def plan_update(packages, root, current_version):
    """Net file actions for a verified package chain.

    Returns:
        tuple: (target version, {path: bytes} writes, [path] deletes)
    """
    actions = {}
    previous = current_version
    for manifest, files in packages:
        if manifest['from'] != previous:
            raise UpdateError(
                'broken update chain: %s -> %s, expected from %s'
                % (manifest['from'], manifest['to'], previous)
            )
        for path, data in files.items():
            if not is_protected(path):
                actions[path] = data
        for path in manifest['deleted']:
            if is_protected(path):
                continue
            # A file added earlier in the chain and deleted later nets out to
            # no action; a pre-existing file that is deleted must be removed.
            existed = os.path.isfile(os.path.join(root, path))
            actions[path] = None if existed else _DROP
        previous = manifest['to']

    writes = {}
    deletes = []
    for path, action in actions.items():
        if action is _DROP:
            continue
        if action is None:
            deletes.append(path)
        else:
            writes[path] = action
    return previous, writes, deletes


def apply_update(root, writes, deletes, new_version):
    """Back up every touched file, write the update, restore on failure."""
    marker = os.path.join(root, VERSION_FILE)
    backup = {}
    for path in list(writes) + list(deletes):
        target = os.path.join(root, path)
        backup[path] = atomic_read_bytes(target) if os.path.isfile(target) else None
    marker_backup = atomic_read_text(marker)

    try:
        for path in deletes:
            atomic_remove(os.path.join(root, path))
        for path, data in writes.items():
            atomic_write(os.path.join(root, path), data)
        atomic_write(marker, new_version + '\n')
    except Exception as e:
        logger.warning('Update failed, rolling back: %s' % e)
        for path, data in backup.items():
            target = os.path.join(root, path)
            try:
                if data is None:
                    atomic_remove(target)
                else:
                    atomic_write(target, data)
            except Exception:
                logger.exception('Failed to roll back %s' % path)
        try:
            if marker_backup:
                atomic_write(marker, marker_backup)
            else:
                atomic_remove(marker)
        except Exception:
            logger.exception('Failed to roll back %s' % VERSION_FILE)
        raise UpdateError('failed to apply update: %s' % e)


class Updater(DeployConfig, GitManager, PipManager):
    def __init__(self, file=DEPLOY_CONFIG):
        super().__init__(file=file)
        self.state = 0
        self.event: threading.Event = None

    @property
    def delay(self):
        self.read()
        return int(self.CheckUpdateInterval) * 60

    @property
    def schedule_time(self):
        self.read()
        t = self.AutoRestartTime
        if t is not None:
            return datetime.time.fromisoformat(t)
        else:
            return None

    def execute_output(self, command) -> str:
        command = command.replace(r"\\", "/").replace("\\", "/").replace('"', '"')
        log = subprocess.run(
            command, capture_output=True, text=True, encoding="utf8", shell=True
        ).stdout
        return log

    def get_commit(self, revision="", n=1, short_sha1=False) -> Tuple:
        """
        Return:
            (sha1, author, isotime, message,)
        """
        ph = "h" if short_sha1 else "H"

        log = self.execute_output(
            f'"{self.git}" log {revision} --pretty=format:"%{ph}---%an---%ad---%s" --date=iso -{n}'
        )

        if not log:
            if n == 1:
                return None, None, None, None
            else:
                return []

        logs = log.split("\n")
        logs = list(map(lambda log: tuple(log.split("---")), logs))

        if n == 1:
            return logs[0]
        else:
            return logs

    def updater_available(self, log=True):
        """
        `git` installs use `GitManager`; release packages without `.git/` use
        the incremental updater and need the `.algs-version` marker written by
        `dev_tools/make_full_package.py`. A GitHub "Source code (zip)" has
        neither, so the destructive `git init` + `reset --hard` path must stay
        off for it.

        Args:
            log (bool): Whether to log a warning, the UI polls this repeatedly.

        Returns:
            bool:
        """
        if self.install_mode() is not None:
            return True
        if log:
            logger.warning(
                'Built-in updater is unavailable: this installation has neither '
                '.git/ nor %s (GitHub source archive). Download the latest '
                'release and overwrite the files manually, or install with '
                '`git clone`.' % VERSION_FILE
            )
        return False

    def installed_version(self):
        return installed_version(self.root_filepath)

    def install_mode(self):
        return install_mode(self.root_filepath)

    def _github_owner_repo(self):
        repo = self.Repository.rstrip('/')
        if repo.endswith('.git'):
            repo = repo[:-4]
        parts = repo.split('/')
        return parts[-2], parts[-1]

    def github_releases(self):
        owner, repo = self._github_owner_repo()
        url = 'https://api.github.com/repos/%s/%s/releases?per_page=100' % (owner, repo)
        headers = {'Accept': 'application/vnd.github.v3+json'}

        releases = []
        # 5 pages = 500 releases, far more than this project will ever have.
        for page in range(1, 6):
            resp = requests.get(
                url + '&page=%d' % page,
                headers=headers,
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                verify=system_ca_bundle() or True,
            )
            try:
                if resp.status_code != 200:
                    raise UpdateNetworkError(
                        'GitHub releases request failed, code %s' % resp.status_code
                    )
                chunk = resp.json()
            finally:
                resp.close()
            if not isinstance(chunk, list):
                raise UpdateNetworkError('unexpected GitHub releases response')
            releases.extend(chunk)
            if len(chunk) < 100:
                break
        return releases

    def incremental_chain(self):
        current = self.installed_version()
        if not current:
            raise UpdateError('no %s marker, manual update required' % VERSION_FILE)
        return release_chain(current, self.github_releases())

    def _download(self, url, path):
        resp = None
        try:
            resp = requests.get(
                url, stream=True, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                verify=system_ca_bundle() or True,
            )
            if resp.status_code != 200:
                raise UpdateError('download failed, code %s: %s' % (resp.status_code, url))
            with open(path, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=256 * 1024):
                    if chunk:
                        f.write(chunk)
        finally:
            if resp is not None:
                resp.close()

    def _check_incremental_update(self):
        self.state = 'checking'
        try:
            chain = self.incremental_chain()
        except UpdateNetworkError as e:
            logger.warning(str(e))
            return False
        except UpdateError as e:
            logger.warning(str(e))
            return 'manual'
        except Exception as e:
            logger.exception(e)
            logger.warning('Check update failed')
            return False

        if chain:
            for item in chain:
                logger.info('Update available: %s -> %s' % (item['from'], item['to']))
            return True
        logger.info('No update')
        return False

    def incremental_update(self):
        """Download, verify and apply every package between two releases."""
        current = self.installed_version()
        chain = self.incremental_chain()
        if not chain:
            logger.info('No update')
            return True

        logger.info('Downloading %d incremental package(s)' % len(chain))
        workdir = tempfile.mkdtemp(prefix='algs-update-')
        try:
            packages = []
            expected_from = current
            for item in chain:
                path = os.path.join(workdir, item['to'] + '.zip')
                self._download(item['url'], path)
                manifest, files = read_update_package(path, expected_from=expected_from)
                if manifest['to'] != item['to']:
                    raise UpdateError(
                        'update package says %s, expected %s'
                        % (manifest['to'], item['to'])
                    )
                packages.append((manifest, files))
                expected_from = item['to']

            target, writes, deletes = plan_update(
                packages, self.root_filepath, current
            )
            apply_update(self.root_filepath, writes, deletes, target)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

        logger.info(
            'Updated AlGS %s -> %s (%d files written, %d removed)'
            % (current, target, len(writes), len(deletes))
        )
        return True

    def ensure_algs_remote(self):
        """
        `_check_update()` fetches `origin` directly, without going through
        `git_repository_init()` which would fix the URL. Old checkouts may
        still have an upstream ALAS remote in `.git/config`.

        Returns:
            bool: Whether `origin` points at the configured AlGS repository.
        """
        current = self.execute_output(f'"{self.git}" remote get-url origin').strip()
        if current == self.Repository:
            return True
        logger.info(f'Fixing git remote origin: {current or "<unset>"} -> {self.Repository}')
        if self.execute(f'"{self.git}" remote set-url origin {self.Repository}', allow_failure=True):
            return True
        return self.execute(f'"{self.git}" remote add origin {self.Repository}', allow_failure=True)

    def _check_update(self) -> bool:
        self.state = "checking"

        # GitOverCdn packs are built from AlGS releases; when a release has
        # no pack the client fails and the plain git fetch below still runs.
        if not self.ensure_algs_remote():
            logger.warning('Cannot verify git remote, skip update')
            return False

        source = "origin"
        for _ in range(3):
            if self.execute(
                f'"{self.git}" fetch {source} {self.Branch}', allow_failure=True
            ):
                break
        else:
            logger.warning("Git fetch failed")
            return False

        log = self.execute_output(
            f'"{self.git}" log --not --remotes={source}/* -1 --oneline'
        )
        if log:
            logger.info(
                f"Cannot find local commit {log.split()[0]} in upstream, skip update"
            )
            return False

        sha1, _, _, message = self.get_commit(f"..{source}/{self.Branch}")

        if sha1:
            logger.info(f"New update available")
            logger.info(f"{sha1[:8]} - {message}")
            return True
        else:
            logger.info(f"No update")
            return False

    def _check_update_(self) -> bool:
        """
        Deprecated
        """
        self.state = "checking"
        r = self.Repository.split("/")
        owner = r[3]
        repo = r[4]
        if "gitee" in r[2]:
            base = "https://gitee.com/api/v5/repos/"
            headers = {}
            token = self.config["ApiToken"]
            if token:
                para = {"access_token": token}
        else:
            base = "https://api.github.com/repos/"
            headers = {"Accept": "application/vnd.github.v3.sha"}
            para = {}
            token = self.config["ApiToken"]
            if token:
                headers["Authorization"] = "token " + token

        try:
            list_commit = requests.get(
                base + f"{owner}/{repo}/branches/{self.Branch}",
                headers=headers,
                params=para,
            )
        except Exception as e:
            logger.exception(e)
            logger.warning("Check update failed")
            return 0

        if list_commit.status_code != 200:
            logger.warning(f"Check update failed, code {list_commit.status_code}")
            return 0
        try:
            sha = list_commit.json()["commit"]["sha"]
        except Exception as e:
            logger.exception(e)
            logger.warning("Check update failed when parsing return json")
            return 0

        local_sha, _, _, _ = self._get_local_commit()

        if sha == local_sha:
            logger.info("No update")
            return 0

        try:
            get_commit = requests.get(
                base + f"{owner}/{repo}/commits/" + local_sha,
                headers=headers,
                params=para,
            )
        except Exception as e:
            logger.exception(e)
            logger.warning("Check update failed")
            return 0

        if get_commit.status_code != 200:
            # for develops
            logger.info(
                f"Cannot find local commit {local_sha[:8]} in upstream, skip update"
            )
            return 0

        logger.info(f"Update {sha[:8]} available")
        return 1

    def check_update(self):
        if self.state in (0, "failed", "finish", "unavailable", "manual"):
            if not self.updater_available():
                self.state = "unavailable"
                return
            if self.install_mode() == 'git':
                self.state = self._check_update()
            else:
                self.state = self._check_incremental_update()

    @retry(ExecutionError, tries=3, delay=5, logger=None)
    def git_install(self, manual=False):
        return super().git_install(manual=manual)

    @retry(ExecutionError, tries=3, delay=5, logger=None)
    def pip_install(self):
        return super().pip_install()

    def update(self, manual=False):
        logger.hr("Run update")
        if not self.updater_available():
            return False
        # A manual click runs the update even when AutoUpdate is off; scheduled
        # checks keep honouring the flag.
        if not (self.AutoUpdate or manual):
            logger.info('AutoUpdate is disabled, skip')
            return True
        if self.install_mode() == 'zip':
            try:
                return self.incremental_update()
            except Exception as e:
                logger.exception(e)
                logger.warning('Incremental update failed: %s' % e)
                return False
        try:
            self.git_install(manual=manual)
            self.pip_install()
        except ExecutionError:
            return False
        return True

    def run_update(self, manual=True):
        if self.state not in ("failed", 0, 1):
            return
        if not self.updater_available():
            self.state = "unavailable"
            return
        self._start_update(manual)

    def _start_update(self, manual=True):
        self.state = "start"
        instances = ProcessManager.running_instances()
        names = []
        for alas in instances:
            names.append(alas.config_name + "\n")

        logger.info("Waiting all running alas finish.")
        self._wait_update(instances, names, manual)

    def _wait_update(self, instances: List[ProcessManager], names, manual=True):
        if self.state == "cancel":
            self.state = 1
        self.state = "wait"
        self.event.set()
        _instances = instances.copy()
        start_time = time.time()
        while _instances:
            for alas in _instances:
                if not alas.alive:
                    _instances.remove(alas)
                    logger.info(f"Alas [{alas.config_name}] stopped")
                    logger.info(f"Remains: {[alas.config_name for alas in _instances]}")
            if self.state == "cancel":
                self.state = 1
                self.event.clear()
                ProcessManager.restart_processes(instances, self.event)
                return
            time.sleep(0.25)
            if time.time() - start_time > 60 * 10:
                logger.warning("Waiting alas shutdown timeout, force kill")
                for alas in _instances:
                    alas.stop()
                break
        self._run_update(instances, names, manual)

    def _run_update(self, instances, names, manual=True):
        self.state = "run update"
        logger.info("All alas stopped, start updating")

        if self.update(manual=manual):
            if State.restart_event is not None:
                self.state = "reload"
                # utf-8 explicitly: instance names may be Chinese, and the
                # default cp936 writer would hand a file to a utf-8 reader.
                with open("./config/reloadalas", mode="w", encoding="utf-8") as f:
                    f.writelines(names)
                from module.webui.app import clearup

                self._trigger_reload(2)
                clearup()
            else:
                self.state = "finish"
        else:
            self.state = "failed"
            logger.warning("Update failed")
            self.event.clear()
            ProcessManager.restart_processes(instances, self.event)
            return False

    @staticmethod
    def _trigger_reload(delay=2):
        def trigger():
            # with open("./config/reloadflag", mode="w"):
            #     # app ended here and uvicorn will restart whole app
            #     pass
            State.restart_event.set()

        timer = threading.Timer(delay, trigger)
        timer.start()

    def schedule_update(self) -> Generator:
        th: TaskHandler
        th = yield
        if self.schedule_time is None:
            th.remove_current_task()
            yield
        th._task.delay = get_next_time(self.schedule_time)
        yield
        while True:
            self.check_update()
            if self.state != 1:
                th._task.delay = get_next_time(self.schedule_time)
                yield
                continue
            if State.restart_event is None:
                yield
                continue
            if not self.run_update(manual=False):
                self.state = "failed"
            th._task.delay = get_next_time(self.schedule_time)
            yield

    def cancel(self):
        self.state = "cancel"


updater = Updater()

if __name__ == "__main__":
    pass
    # if updater.check_update():
    updater.update()
