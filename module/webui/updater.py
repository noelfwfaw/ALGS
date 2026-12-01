import datetime
import os
import subprocess
import threading
import time
from typing import Generator, List, Tuple

from deploy.atomic import atomic_read_text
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

# Tag written into the full package by dev_tools/make_full_package.py, shown
# in the WebUI until the first update turns the folder into a git checkout.
VERSION_FILE = '.algs-version'


class UpdateError(Exception):
    pass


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
        A git checkout and a release package (`.algs-version` marker) both
        update with git: the first update turns the package folder into a
        checkout. A bare "Source code (zip)" has neither marker, so the
        destructive `git init` + `reset --hard` path must stay off for it.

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
        # Pass the configured setting instead of relying on the local git config
        # written earlier: a checkout made by an older package still has
        # sslVerify=true in .git/config, and fetch would keep failing.
        verify = "true" if self.SSLVerify else "false"
        for _ in range(3):
            if self.execute(
                f'"{self.git}" -c http.sslVerify={verify} fetch {source} {self.Branch}',
                allow_failure=True,
            ):
                break
        else:
            logger.warning(
                "Git fetch failed. If it says 'unable to get local issuer "
                "certificate', set SSLVerify: false in config/deploy.yaml "
                "(or config/deploy.template.yaml) and restart."
            )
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

    def check_update(self):
        if self.state in (0, "failed", "finish", "unavailable"):
            if not self.updater_available():
                self.state = "unavailable"
                return
            if self.install_mode() == 'git':
                self.state = self._check_update()
            else:
                # A release package has no history to compare. Its first update
                # runs `git init` + `fetch` and turns it into a checkout; from
                # then on this is the plain commit comparison below.
                logger.info('Release package, the next update converts it to a git checkout')
                self.state = True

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
