import os
import re
import threading
import time
from datetime import datetime, timedelta
from io import BytesIO

import inflection
from cached_property import cached_property

from module.base.decorator import del_cached_property, has_cached_property
from module.config.config import AlasConfig, TaskEnd
from module.config.deep import deep_get, deep_set
from module.exception import *
from module.log_retention import ERROR_BUNDLE_BYTES, ERROR_LOG_BYTES, prune_diagnostics
from module.logger import logger


# Seconds within which a second session claim is skipped. A drain that is
# immediately followed by `Restart` would otherwise claim twice for the same
# nothing; a real session gap is hours.
SESSION_CLAIM_INTERVAL = 10 * 60

# Closing the emulator is not worth its boot time for a short queue gap.
EMULATOR_CLOSE_MIN_WAIT = 180


class GameScheduler:
    """
    Generic task scheduler.

    A task is a method of this class whose name is the task name in
    `module/config/argument/task.yaml` converted with `inflection.underscore`.
    Game specific tasks are added by subclassing or by appending methods here.

    The scheduler itself knows nothing about any game: it only reads
    `Scheduler.NextRun` / `Scheduler.Enable` from the user config and calls the
    matching method.
    """

    stop_event: threading.Event = None

    # When the queue last drained and the session wide rewards were taken, used
    # by `session_claim()` to skip a repeated claim right after a restart.
    session_claim_time: datetime = None

    # Whether this process has already brought `self.game` to the front.
    # `app_is_running()` only says the process exists: a game left in the
    # background by an earlier run is "running" while the screen shows the other
    # game, and skipping the launch then leaves the task waiting for a page that
    # never comes (measured 2026-10-27: `LostswordMain` sat on a blank wait for
    # ten minutes because the Lostsword process was alive in the background).
    game_in_foreground: bool = False

    # Set when a game declines to boot for a scheduled reason (server
    # maintenance). Its boot loop has already re-scheduled the game's tasks, so
    # `_loop()` skips the task instead of running it on a dead screen.
    boot_declined: bool = False

    # Namespace -> (module, class name) of the game UI class, filled by the
    # subclass. Empty in a single game setup, which turns every game switch
    # below into a no-op.
    games = {}

    # Optional queue override for tests; defaults to `module.webui.emulator_queue.emulator_queue`.
    _emulator_queue = None
    _in_loop = False

    def __init__(self, config_name='alas'):
        logger.hr('Start', level=0)
        self.config_name = config_name
        # Skip first restart
        self.is_first_task = True
        # Namespace of the game currently on screen, None until the first task
        # asks for one (then it is taken from the asset namespace).
        self.game = None
        # Failure count of tasks
        # Key: str, task name, value: int, failure count
        self.failure_record = {}
        self._yielded_last_task = False

    def _serial_queue(self):
        if self._emulator_queue is not None:
            return self._emulator_queue
        from module.webui.emulator_queue import emulator_queue
        return emulator_queue

    def _is_serial_enabled(self):
        return bool(self._serial_queue().is_managed(self.config_name))

    def _acquire_emulator_slot(self, task):
        queue = self._serial_queue()
        if not queue.is_managed(self.config_name):
            return True
        last_status = None
        while 1:
            acquired, status = queue.try_acquire(self.config_name, task=task)
            if acquired:
                if last_status is not None:
                    logger.info(f'Serial queue: acquired emulator slot for `{task}`')
                return True
            if status != last_status:
                if status == 'halted':
                    st = queue.get_status()
                    logger.warning(
                        f'Serial queue halted by `{st.get("halt_instance")}`: '
                        f'{st.get("halt_reason") or "waiting for manual resume"}'
                    )
                else:
                    logger.info(f'Serial queue: waiting for emulator slot for task `{task}`')
                last_status = status
            if self.stop_event is not None and self.stop_event.is_set():
                queue.cancel_wait(self.config_name)
                logger.info('Update event detected')
                logger.info(f'[{self.config_name}] exited. Reason: Update')
                exit(0)
            if self.config.should_reload():
                queue.cancel_wait(self.config_name)
                return False
            time.sleep(2)

    def _release_emulator_slot(self, yielded=False):
        try:
            self._serial_queue().release(self.config_name, yielded=yielded)
        except Exception as e:
            logger.warning(f'Serial queue release failed: {e}')

    def _fail_serial_instance(self, reason):
        try:
            queue = self._serial_queue()
            # Standalone tools also call run(), but are not scheduled instances.
            if self._in_loop or queue.is_holding(self.config_name):
                queue.fail(self.config_name, reason)
        except Exception as e:
            logger.warning(f'Serial queue failure handling failed: {e}')

    @cached_property
    def config(self):
        try:
            config = AlasConfig(config_name=self.config_name)
            return config
        except RequestHumanTakeover as e:
            logger.critical('Request human takeover')
            self.notify(f'配置加载失败：{e or "RequestHumanTakeover"}')
            self._fail_serial_instance(f'配置加载失败：{e or "RequestHumanTakeover"}')
            exit(1)
        except Exception as e:
            logger.exception(e)
            self.notify(f'配置加载失败：{e}')
            self._fail_serial_instance(f'配置加载失败：{e}')
            exit(1)

    @cached_property
    def device(self):
        try:
            from module.device.device import Device
            device = Device(config=self.config)
            return device
        except RequestHumanTakeover as e:
            logger.critical('Request human takeover')
            self.notify(f'设备连接失败：{e or "RequestHumanTakeover"}')
            self._fail_serial_instance(f'设备连接失败：{e or "RequestHumanTakeover"}')
            exit(1)
        except Exception as e:
            logger.exception(e)
            self.notify(f'设备连接失败：{e}')
            self._fail_serial_instance(f'设备连接失败：{e}')
            exit(1)

    def run(self, command, skip_first_screenshot=False):
        """
        Run a task and handle every exception at the top level.

        Args:
            command (str): Snake case task name, a method of this class.
            skip_first_screenshot (bool):

        Returns:
            bool: If the task succeed.
        """
        try:
            try:
                # Restart must stop the old client before reading its next frame.
                if not skip_first_screenshot and command != 'restart':
                    self.device.screenshot()
                self.__getattribute__(command)()
            except GameBugError as e:
                if command == 'restart':
                    raise
                logger.warning(e)
                self.start(restart=True)
                return False
            return True
        except TaskEnd:
            return True
        except TaskFailed as e:
            # The task itself says it failed (a tool stopping on a failed step).
            # Not a crash and not a developer mistake: push, report the run as
            # failed, and let the caller decide (the loop retries, a single run
            # ends as `Reason: Error`).
            logger.warning(e or 'Task stopped on failure')
            self.notify(f'{e or "任务主动中止"}', task=self.task_label(command))
            return False
        except GameNotRunningError as e:
            logger.warning(e)
            self.notify_warning(f'GameNotRunningError: {e or "游戏不在运行"}', task=self.task_label(command))
            self.config.task_call('Restart')
            return False
        except (GameStuckError, GameTooManyClickError) as e:
            logger.error(e)
            self.save_error_log()
            logger.warning(f'Game stuck, {self.device.package} will be restarted in 10 seconds')
            logger.warning('If you are playing by hand, please stop the script')
            self.notify_warning(f'{type(e).__name__}: {e}', task=self.task_label(command))
            self.config.task_call('Restart')
            self.device.sleep(10)
            return False
        except GameBugError as e:
            logger.error(f'Game client crashed again while restarting {self.device.package}: {e}')
            self.save_error_log()
            self.notify_warning(f'GameBugError: {e or "游戏客户端异常"}', task=self.task_label(command))
            return False
        except ScriptError as e:
            logger.exception(e)
            logger.critical('This is likely to be a mistake of developers, but sometimes just random issues')
            self.notify(f'ScriptError: {e}', task=self.task_label(command))
            self._fail_serial_instance(f'ScriptError: {e}')
            exit(1)
        except RequestHumanTakeover as e:
            logger.critical('Request human takeover')
            self.notify(f'RequestHumanTakeover: {e or "需要人工处理"}', task=self.task_label(command))
            self._fail_serial_instance(f'RequestHumanTakeover: {e or "需要人工处理"}')
            exit(1)
        except GamePageUnknownError as e:
            logger.critical('Game page unknown')
            self.save_error_log()
            self.notify(f'GamePageUnknownError: {e or "认不出当前游戏页面"}', task=self.task_label(command))
            self._fail_serial_instance(f'GamePageUnknownError: {e or "认不出当前游戏页面"}')
            exit(1)
        except Exception as e:
            logger.exception(e)
            self.save_error_log()
            self.notify(f'{type(e).__name__}: {e}', task=self.task_label(command))
            self._fail_serial_instance(f'{type(e).__name__}: {e}')
            exit(1)

    def current_task(self):
        """
        Name of the task the config is bound to, None when the config itself is
        broken. Used to label error pushes, never raises.
        """
        try:
            return self.config.task.command
        except Exception:
            return None

    def task_label(self, command):
        """
        Task name to show in an error push.

        `config.task` is only set by `get_next_task()`, i.e. inside the scheduler
        loop. A single task or a tool run (`AlGS.run('starsavior2')` from the
        WebUI) still keeps the `Alas` bound at start up, so the command it was
        called with is the only real answer there.

        Args:
            command (str): Snake case task name, e.g. `hazeworld_shop`.

        Returns:
            str: `HazeworldShop`, `Starsavior2`, or `command` when that fails.
        """
        task = self.current_task()
        if task and task != 'Alas':
            return task
        try:
            return inflection.camelize(command)
        except Exception:
            return command

    def error_push_config(self):
        """
        Text of `Error.OnePushConfig`, read without re-entering `self.config`.

        `notify()` is called from the `config` property itself when the config
        fails to load. Touching `self.config` there would re-run the same failing
        constructor and recurse until the stack dies, so only a config that was
        already built successfully is used here; None means "read the json file
        directly" (see `module.notify.read_onepush_config`).

        Returns:
            str: The yaml text, or None.
        """
        if has_cached_property(self, 'config'):
            try:
                return self.config.Error_OnePushConfig
            except Exception:
                return None
        return None

    def error_message(self, message, task=None, headline=None):
        """
        Body of an error push: instance, task, error, time and log file.

        The format itself lives in `module.notify.format_error_message` so the
        tools push in the same shape. ❗Keep `AlGS` in the body and `Alas推送`
        as the title: the DingTalk connector filters on keywords.

        Args:
            message (str): What went wrong.
            task (str): Task name, None to omit.
            headline (str): First line, None for the default "脚本已停止".

        Returns:
            str:
        """
        from module.notify.notify import format_error_message

        extra = {'headline': headline} if headline else {}
        return format_error_message(
            self.config_name, message, task=task,
            log_file=getattr(logger, 'log_file', None), **extra)

    def notify(self, message, task=None, title='Alas推送'):
        """
        Push one **fatal** error with `Error.OnePushConfig`.

        Sent at most once per process: the WebUI process wrapper catches the very
        same exception right after this one and must not send a second message.

        Never raises: this runs while another error is being handled, and a
        broken notifier must not replace the real exception with its own.

        Returns:
            bool: If a message was actually sent.
        """
        return self._notify(message, task=task, title=title, fatal=True)

    def notify_warning(self, message, task=None, title='Alas推送'):
        """
        Push one **recoverable** error: game stuck, too many clicks, game client
        bug, game not running.

        Those do not stop the script - the game is restarted and the task is
        retried - so this must not take the once-per-process slot of `notify()`,
        otherwise the fatal error that really ends the process would be skipped.

        Returns:
            bool: If a message was actually sent.
        """
        return self._notify(message, task=task, title=title, fatal=False)

    def _notify(self, message, task=None, title='Alas推送', fatal=True):
        try:
            from module.notify import notify_error, notify_warning

            headline = None
            push = notify_error
            if not fatal:
                from module.notify.notify import RECOVERABLE_HEADLINE
                headline = RECOVERABLE_HEADLINE
                push = notify_warning

            return push(
                self.config_name,
                self.error_message(message, task=task, headline=headline),
                title=title,
                raw_config=self.error_push_config(),
            )
        except Exception as e:
            logger.warning(f'Push notify failed: {e}')
            return False

    def save_error_log(self):
        """Save the most recent screenshots and log tail within the error bundle budget."""
        from PIL import Image

        if self.config.Error_SaveError:
            if not os.path.exists('./log/error'):
                os.mkdir('./log/error')
            folder = f'./log/error/{int(time.time() * 1000)}'
            logger.warning(f'Saving error: {folder}')
            os.mkdir(folder)
            remaining = ERROR_BUNDLE_BYTES - ERROR_LOG_BYTES
            for data in reversed(self.device.screenshot_deque):
                image = BytesIO()
                Image.fromarray(data['image']).save(image, format='PNG')
                if image.tell() > remaining:
                    break
                image_time = datetime.strftime(data['time'], '%Y-%m-%d_%H-%M-%S-%f')
                with open(f'{folder}/{image_time}.png', 'wb') as f:
                    f.write(image.getbuffer())
                remaining -= image.tell()
            try:
                with open(logger.log_file, 'rb') as f:
                    end = f.seek(0, os.SEEK_END)
                    f.seek(max(0, end - ERROR_LOG_BYTES))
                    lines = f.read(ERROR_LOG_BYTES).decode('utf-8', errors='ignore').splitlines(keepends=True)
            except OSError:
                lines = []
            start = 0
            for index, line in enumerate(lines):
                if re.match('^═{15,}$', line.strip(' \r\t\n')):
                    start = max(0, index - 2)
            with open(f'{folder}/log.txt', 'w', encoding='utf-8', newline='') as f:
                f.writelines(lines[start:])
            prune_diagnostics('./log/error', 'error')

    def game_ui(self):
        """
        UI instance of the game currently bound to the config.

        The scheduler subclass exposes its game UI class as `ui_class`, which
        is how the framework walks pages on its own. Without it the base UI is
        used, which has no `page_main`.

        Returns:
            UI:
        """
        from module.ui.ui import UI

        ui_class = getattr(self, 'ui_class', None) or UI
        return ui_class(self.config, device=self.device)

    def restart(self):
        """
        Restart the current game app and wait until it is playable.

        Pages:
            in: any
            out: page_main
        """
        self.start(restart=True)
        # Restart is a daily task, it must push its own next run, otherwise
        # SuccessInterval is 0 and the scheduler picks it again immediately.
        self.config.task_delay(server_update=True)

    def task_game(self, task):
        """
        Game a task belongs to.

        Every game names its tasks after its own namespace (`Hazeworld*`,
        `Lostsword*`), so the prefix is the mapping and a new task files itself.
        Framework tasks (`Restart`, `start`, `goto_main`) match nothing: they act
        on whichever game is on screen.

        Args:
            task (str): Task name, as written in `task.yaml`.

        Returns:
            str: Asset namespace, or None for a framework task.
        """
        if not task:
            return None
        name = task.lower()
        # Longest first, so a namespace that is a prefix of another cannot win.
        for game in sorted(self.games, key=len, reverse=True):
            if name.startswith(game):
                return game
        return None

    def prefer_current_game(self, command):
        """
        Whether `command` belongs to the game currently on screen.

        `SCHEDULER_PRIORITY` groups tasks into blocks per game, but that only
        keeps tasks which were due **at the same moment** together. A task of
        another game becoming due while a long block is running jumps to the
        front of the priority list, and the emulator is switched there and back
        again (measured 2026-11-09 03:49 `HazeworldExercise` cutting into the
        Lostsword block, and 2026-11-10 05:00 / 05:20 two switches in twenty
        minutes). Preferring the game on screen drains its whole due queue
        before paying for another cold start.

        `self.game` is set by `switch_game()` and still holds the previous task's
        game when `get_next_task()` runs, which is exactly the game on screen.

        Args:
            command (str): Task name, as written in `task.yaml`.

        Returns:
            bool:
        """
        if self.game is None:
            return False
        return self.task_game(command) == self.game

    def peek_next_game(self):
        """
        Game of the next task that has one and is already due.

        Used by `Restart` so that it boots the game the queue is about to use,
        instead of the one that happened to run last night. Tasks that are only
        waiting for their next run are not considered: restarting a game an hour
        before it is used again would just be a cold boot for nothing.

        Returns:
            str: Asset namespace, or None.
        """
        for func in self.config.pending_task:
            game = self.task_game(func.command)
            if game is not None:
                return game
        return None

    def game_alive(self, package):
        """
        Whether a package has a process on the device, foreground or not.

        `app_is_running()` answers a different question: it compares the
        *foreground* package with `device.package`, so a game left in the
        background reads as "not running" while its process is very much alive.
        That is the difference between "the screen shows another app" and "the
        game is gone", and only the second one is safe to skip a force-stop on.

        Args:
            package (str): Package name.

        Returns:
            bool:
        """
        if not package:
            return False
        try:
            return bool(self.device.adb_shell(['pidof', package]).strip())
        except Exception as e:
            # A dropped adb connection, or `pidof` missing on an old Android
            # build, is not a reason to leave a game running: stop it anyway.
            logger.info(f'Cannot tell whether {package} is running: {e}')
            return True

    def stop_game(self, package):
        """
        Force-stop one package if its process is still alive.

        Args:
            package (str): Package name.

        Returns:
            bool: If a running process was stopped.
        """
        if not self.config.Error_HandleError:
            logger.warning('No app stop, because HandleError disabled')
            return False
        if not self.game_alive(package):
            return False
        logger.info(f'Stop game: {package}')
        self.device.app_stop_adb(package)
        return True

    def stop_games(self, packages):
        """Force-stop any running package in `packages` in a single adb shell call."""
        if not self.config.Error_HandleError:
            logger.warning('No app stop, because HandleError disabled')
            return False
        targets = []
        for pkg in packages:
            if pkg and pkg not in targets:
                targets.append(pkg)
        if not targets:
            return False
        joined = ' '.join(targets)
        cmd = f'for p in {joined}; do pidof $p >/dev/null 2>&1 && am force-stop $p && echo $p; done'
        try:
            out = self.device.adb_shell(cmd)
        except Exception as e:
            logger.info(f'Batch stop_games fallback ({e})')
            stopped = False
            for pkg in targets:
                stopped = self.stop_game(pkg) or stopped
            return stopped
        stopped = False
        for line in out.splitlines():
            pkg = line.strip()
            if pkg in targets:
                logger.info(f'Stop game: {pkg}')
                stopped = True
        return stopped

    def switch_game(self, game, boot=True):
        """
        Put the given game in front and make its namespace the active one.

        Switching is four steps in a fixed order: stop the old game, repoint the
        package, switch the asset namespace (which drops the images and OCR
        models of the old game), then clear the click/stuck records. Recognising
        anything before the namespace switch would compare the new screen with
        the old game's templates.

        Stopping the old game is part of switching, and it is *not* the same
        thing as `Optimization_WhenTaskQueueEmpty`: that option decides whether
        the game is left open while the queue is empty and waiting for the next
        task (`stay_there` / `goto_main`) or closed (`close_game` / `close_emulator`). Once a task
        of another game is due, the old game has to go either way, so this never
        assumes the previous stop happened and never asks whether the game is in
        the foreground.

        Two games are never left running: the low memory killer picks one of them
        on a phone-sized device, and it picks the foreground one often enough to
        look like a random crash.

        Args:
            game (str): Asset namespace, None for "whatever is on screen".
            boot (bool): Launch the game when it is not running. False lets the
                caller do it, which is what `Restart` wants.

        Returns:
            bool: If the game changed.
        """
        from module.config.server import set_server, to_package, to_server

        if self.game is None:
            # Nothing switched yet in this process. The game on screen is the one
            # the device was bound to at start up (`Emulator_PackageName`), which
            # is not necessarily the default asset namespace: a config that owns a
            # single game (its own emulator, its own package) would otherwise
            # "switch" to the game it is already on, force-stop a healthy client
            # and cold start it for nothing.
            self.game = to_server(self.device.package)

        if game is not None and game != self.game:
            package = to_package(game)
            if package is None:
                raise ScriptError(
                    f'Game `{game}` has no package, register it in module/config/server.py')

            logger.hr(f'Switch game: {self.game} -> {game}', level=1)
            # The bound package is the game that just ran; the loop after it
            # catches a third game left behind by anything else. The target game
            # is never stopped: if it is running in the background, `start()`
            # brings that process to the front instead of a cold boot.
            old_package = self.device.package
            to_stop = [old_package] if old_package and old_package != package else []
            for name in self.games:
                other = to_package(name)
                if other and other != package and other not in to_stop:
                    to_stop.append(other)
            self.stop_games(to_stop)
            # `app_start` / `app_stop` / `app_is_running` are all relative to it.
            self.device.package = package
            set_server(game)
            self.game = game
            # Nothing has been shown yet for the new game.
            self.game_in_foreground = False
            self.device.stuck_record_clear()
            self.device.click_record_clear()
        elif not boot:
            return False
        elif self.game_in_foreground and self.device.app_is_running():
            return False
        else:
            logger.info(f'Game `{self.game}` is not in the foreground, start it')

        if boot:
            try:
                self.start()
            except (GameBugError, GameStuckError, GameNotRunningError, GameTooManyClickError) as e:
                # A game that does not come up is a task failure, not a reason to
                # kill the scheduler: the task below runs into the same wall right
                # away, and the usual handling takes it from there (archive,
                # `Restart`, three strikes).
                logger.warning(f'Game `{self.game}` did not come up: {e}')
        return True

    def start(self, restart=False):
        """
        Start the current game app and wait until it is playable.

        `app_start()` also brings a game that is only running in the background
        to the front, so the flag below is set even when nothing was launched.

        A game may decline to boot: 卡厄思梦境 raises `TaskEnd` from its boot
        loop on the server-maintenance screen after re-scheduling its tasks.
        That is a normal end, not a crash - swallow it here so neither the
        scheduler nor `dev_tools/run_task.py` sees an uncaught exception.

        Args:
            restart (bool): Stop the bound package before launching it.

        Pages:
            in: any
            out: page_main
        """
        try:
            if not restart:
                try:
                    self.game_ui().app_start()
                except (GameBugError, GameStuckError) as e:
                    logger.warning(e)
                    restart = True
            if restart:
                logger.hr('Restart app', level=1)
                self.game_in_foreground = False
                self.device.app_stop()
                # Pause briefly so emulator network/accelerator hooks finish
                # tearing down the previous session before the fresh launch.
                time.sleep(4)
                self.game_ui().app_start()
        except TaskEnd as e:
            logger.warning(f'Game `{self.game}` declined to boot: {e}')
            self.boot_declined = True
            return
        self.game_in_foreground = True

    def goto_main(self):
        """
        Go back to the home page of the current game.

        Pages:
            in: any
            out: page_main
        """
        self.game_ui().ui_goto_main()

    def wait_until(self, target, baseline_ready=False, yield_on_waiter=False):
        """
        Wait until the given datetime.

        Args:
            target (datetime.datetime):
            baseline_ready (bool): Reuse a watch baseline collected before a
                blocking operation instead of starting a new one here.
            yield_on_waiter (bool): Wake up early when another instance is
                waiting in the serial queue.

        Returns:
            bool: True if the wait finished, False if the config was reloaded
                or woken early for a waiting instance.
        """
        if not isinstance(target, datetime):
            target = datetime.strptime(target, '%Y-%m-%d %H:%M:%S')
        target = target + timedelta(seconds=1)
        # Baseline for should_reload(). Without it the config written by the
        # previous task looks newer than the baseline forever, should_reload()
        # returns True on every wake up and the scheduler spins in this loop.
        if not baseline_ready:
            self.config.start_watching()

        while 1:
            if self.stop_event is not None:
                if self.stop_event.is_set():
                    self._release_emulator_slot()
                    logger.info('Update event detected')
                    logger.info(f'[{self.config_name}] exited. Reason: Update')
                    exit(0)
            if self.config.should_reload():
                return False
            if yield_on_waiter and self._serial_queue().has_waiters(exclude=self.config_name):
                logger.info('Serial queue: another instance is waiting, wake up to release emulator')
                return False
            if datetime.now() > target:
                return True
            time.sleep(5)

    def get_next_task(self):
        """
        Returns:
            str: Name of the next task.
        """
        while 1:
            task = self.config.get_next(prefer=self.prefer_current_game)
            self.config.task = task
            self.config.bind(task)

            from module.base.resource import release_resources
            if self.config.task.command != 'Alas':
                release_resources(next_task=task.command)

            if task.next_run > datetime.now():
                logger.info(f'Wait until {task.next_run} for task `{task.command}`')
                self.is_first_task = False
                serial_enabled = self._is_serial_enabled()
                queue = self._serial_queue() if serial_enabled else None
                holding_slot = bool(serial_enabled and queue.is_holding(self.config_name))
                other_waiting = bool(serial_enabled and queue.has_waiters(exclude=self.config_name))
                method = self.config.Optimization_WhenTaskQueueEmpty
                if serial_enabled and method != 'close_emulator':
                    logger.info(
                        f'Serial queue active: overriding WhenTaskQueueEmpty `{method}` -> `close_emulator`'
                    )
                    method = 'close_emulator'
                market_wait_only = False
                if task.command == 'ResonanceTrade':
                    from module.resonance.market import resonance_market_wait_required
                    market_wait_only = resonance_market_wait_required(self.config)
                if market_wait_only and method != 'close_emulator' \
                        and not has_cached_property(self, 'device'):
                    # A market check must not wake the emulator. Without a
                    # connected device these idle actions would start one, so
                    # wait the market out. close_emulator has a safe no-start
                    # path and must still shut down an already running target.
                    self.config.start_watching()
                    if not self.wait_until(task.next_run, baseline_ready=True):
                        del_cached_property(self, 'config')
                        continue
                    break
                # Nothing is queued any more: this is the end of the session for
                # the game that is on screen. The session wide claims (mission
                # list, battle pass) are taken here rather than at launch, so
                # they never sit in front of the tasks the user queued up.
                has_device = has_cached_property(self, 'device')
                if method != 'close_emulator' and has_device:
                    self.session_claim()
                if method == 'close_emulator':
                    # Capture GUI changes during claims and emulator shutdown.
                    self.config.start_watching()
                    if has_device:
                        device = self.device
                        if device.get_emulator_target(device.config) != device.get_emulator_target(self.config) \
                                or not device.emulator_instance_matches_config():
                            logger.info('Emulator target changed or unconfirmed, discard stale device')
                            del_cached_property(self, 'device')
                            self.game = None
                            self.game_in_foreground = False
                            has_device = False
                        else:
                            device.config = self.config
                    if has_device:
                        self.session_claim()
                    # Claiming may itself take time; decide from what is left.
                    wait_seconds = (task.next_run - datetime.now()).total_seconds()
                    if wait_seconds < EMULATOR_CLOSE_MIN_WAIT and not other_waiting:
                        logger.info(
                            f'Wait only {int(wait_seconds)}s, skip closing emulator '
                            f'(threshold {EMULATOR_CLOSE_MIN_WAIT}s)'
                        )
                        release_resources()
                        if has_device:
                            self.device.release_during_wait()
                        if not self.wait_until(task.next_run, baseline_ready=True, yield_on_waiter=holding_slot):
                            del_cached_property(self, 'config')
                            continue
                    else:
                        stop_device = self.device if has_device else None
                        emulator_not_running = False
                        probe_failed = False
                        if stop_device is None:
                            serial = getattr(self.config, 'Emulator_Serial', None)
                            if not serial or serial == 'auto':
                                logger.info('Emulator target is unconfirmed, wait without probing a device')
                                probe_failed = True
                            else:
                                from module.device.device import Device
                                try:
                                    stop_device = Device(config=self.config, start_emulator=False)
                                except EmulatorNotRunningError:
                                    logger.info('Emulator is not running, wait without starting it')
                                    emulator_not_running = True
                                except RequestHumanTakeover as e:
                                    logger.warning(f'No device available for idle shutdown: {e}')
                                    probe_failed = True
                        close_attempted = False
                        close_failed = False
                        if (stop_device is not None and not self.config.should_reload()
                                and (other_waiting or (task.next_run - datetime.now()).total_seconds() >= EMULATOR_CLOSE_MIN_WAIT)
                                and (self.stop_event is None or not self.stop_event.is_set())):
                            close_attempted = True
                            logger.info('Close emulator during wait')
                            try:
                                if not stop_device.emulator_instance_matches_config():
                                    logger.warning('Emulator target is unconfirmed, skip app and emulator stop')
                                    close_failed = True
                                else:
                                    try:
                                        stop_device.app_stop()
                                    except Exception as e:
                                        logger.warning(f'App stop failed, still try stopping emulator: {e}')
                                    try:
                                        release_resources()
                                    except Exception as e:
                                        logger.warning(f'Resource release failed, still try stopping emulator: {e}')
                                    try:
                                        stop_device.release_during_wait()
                                    except Exception as e:
                                        logger.warning(f'Wait release failed, still try stopping emulator: {e}')
                                    try:
                                        stopped = stop_device.emulator_stop_and_wait(deadline=task.next_run)
                                        if not stopped:
                                            logger.warning('Failed to stop emulator, fallback to closed-game wait')
                                            close_failed = True
                                    except Exception as e:
                                        logger.warning(f'Failed to stop emulator, fallback to closed-game wait: {e}')
                                        close_failed = True
                            except Exception as e:
                                logger.warning(f'Failed to confirm emulator target, fallback to wait: {e}')
                                close_failed = True
                            finally:
                                # The stop request makes this handle stale even if
                                # shutdown was not confirmed. _loop lazily reconnects.
                                if has_device:
                                    del_cached_property(self, 'device')
                                self.game = None
                                self.game_in_foreground = False
                        if holding_slot:
                            if close_attempted and not close_failed:
                                self._release_emulator_slot(yielded=self._yielded_last_task)
                                self._yielded_last_task = False
                            elif emulator_not_running:
                                self._release_emulator_slot(yielded=self._yielded_last_task)
                                self._yielded_last_task = False
                            elif close_failed or probe_failed:
                                queue.halt(self.config_name, kind='shutdown',
                                           reason='空闲时关闭模拟器失败，已暂停串行调度以避免多开')
                        if not self.wait_until(task.next_run, baseline_ready=True):
                            del_cached_property(self, 'config')
                            continue
                elif method == 'close_game':
                    if has_device:
                        logger.info('Close game during wait')
                        self.device.app_stop()
                    release_resources()
                    if has_device:
                        self.device.release_during_wait()
                    if not self.wait_until(task.next_run):
                        del_cached_property(self, 'config')
                        continue
                    if has_device and task.command != 'Restart' and not market_wait_only:
                        # A market-only task must not queue a restart for
                        # itself: the recheck happens on the next wake up.
                        self.config.task_call('Restart')
                        del_cached_property(self, 'config')
                        continue
                elif method == 'goto_main':
                    if has_device and self.device.app_is_running():
                        logger.info('Goto main page during wait')
                        self.run('goto_main')
                    elif has_device:
                        logger.info('Game is not in the foreground, skip going to main page during wait')
                    release_resources()
                    if has_device:
                        self.device.release_during_wait()
                    if not self.wait_until(task.next_run):
                        del_cached_property(self, 'config')
                        continue
                elif method == 'stay_there':
                    logger.info('Stay there during wait')
                    release_resources()
                    if has_device:
                        self.device.release_during_wait()
                    if not self.wait_until(task.next_run):
                        del_cached_property(self, 'config')
                        continue
                else:
                    logger.warning(f'Invalid Optimization_WhenTaskQueueEmpty: {method}, fallback to stay_there')
                    release_resources()
                    if has_device:
                        self.device.release_during_wait()
                    if not self.wait_until(task.next_run):
                        del_cached_property(self, 'config')
                        continue
            break

        AlasConfig.is_hoarding_task = False
        return task.command

    def session_claim(self):
        """
        Take the rewards of the game on screen, once the queue is drained.

        Only the game that is actually running is asked: when the emulator is
        off, or the last task belonged to the other game, there is nothing to
        claim and starting a game just to claim would defeat the purpose.

        A drain can happen twice in a row - the scheduler closes the game after
        the first one, waits, then boots it again for `Restart`, and the queue is
        empty right after that boot as well. Claiming costs up to a minute of
        page walking, so a claim made moments ago is not repeated; a real new
        session is hours apart, which the window covers easily.

        Returns:
            bool: If a game handled it.
        """
        now = datetime.now()
        if self.session_claim_time is not None and \
                (now - self.session_claim_time).total_seconds() < SESSION_CLAIM_INTERVAL:
            logger.info('Session claim done recently, skip')
            return False

        if not has_cached_property(self, 'device'):
            return False

        try:
            if not self.device.app_is_running():
                return False
            logger.hr('Session claim', level=1)
            self.session_claim_time = now
            return self.game_ui().handle_session_claim()
        except Exception as e:
            # The queue is drained either way; a claim that fails must not turn
            # into a task failure or keep the game from being closed.
            logger.warning(f'Session claim failed, ignored: {e}')
            return False

    def loop(self):
        """
        Scheduler main loop: pick the next task, run it, record the result.

        Fatal errors inside a task are pushed and turned into `exit(1)` by
        `run()`. Everything that escapes it - a config that cannot be reloaded,
        a game that cannot be switched, the "no task enabled" takeover - lands
        here, gets the same push, and then takes the process down as before.

        Returns:
            bool: False when the loop stopped because a task failed and
                `Error.HandleError` is off. The WebUI reads this to show the
                instance as failed instead of "exited. Reason: Finish".
        """
        self._in_loop = True
        try:
            return self._loop()
        except Exception as e:
            logger.exception(e)
            self.notify(f'调度器异常退出：{type(e).__name__}: {e}', task=self.current_task())
            self._fail_serial_instance(f'调度器异常退出：{type(e).__name__}: {e}')
            raise
        finally:
            self._in_loop = False

    def _loop(self):
        logger.set_file_logger(self.config_name)
        logger.info(f'Start scheduler loop: {self.config_name}')

        while 1:
            # Check update event from GUI
            if self.stop_event is not None:
                if self.stop_event.is_set():
                    self._release_emulator_slot()
                    logger.info("Update event detected")
                    logger.info(f"[{self.config_name}] exited.")
                    break
            # A game can also decline to boot from inside a task (`Restart`
            # calls `start()` itself). The flag belongs to the task that set
            # it: never let it skip the next task, which may be another game.
            self.boot_declined = False
            # Get task
            task = self.get_next_task()
            if task == 'ResonanceTrade':
                from module.resonance.market import precheck_resonance_market
                next_check = precheck_resonance_market(self.config)
                if next_check is not None:
                    logger.info(f'Resonance market precheck: wait until {next_check}')
                    self.config.task_delay(target=next_check)
                    del_cached_property(self, 'config')
                    continue
            if self._is_serial_enabled():
                self.config.start_watching()
                if not self._acquire_emulator_slot(task):
                    del_cached_property(self, 'config')
                    continue
                self._serial_queue().update_holder_task(self.config_name, task)
                if not has_cached_property(self, 'device'):
                    ok, failed_member = self._serial_queue().close_idle_member_emulators(
                        exclude_instance=self.config_name
                    )
                    if not ok:
                        reason = (
                            f'启动前关闭未排期串行实例 [{failed_member}] 的模拟器失败，'
                            f'已暂停串行调度以避免多开'
                        )
                        logger.warning(reason)
                        self._serial_queue().halt(self.config_name, kind='shutdown', reason=reason)
                        del_cached_property(self, 'config')
                        continue
            # Init device and change server
            _ = self.device
            self.device.config = self.config
            # Bring the game that owns this task to the front. A framework task
            # has no game of its own, so `Restart` prepares the one the queue is
            # about to use and leaves the launching to itself.
            game = self.task_game(task)
            if game is not None:
                self.switch_game(game)
            elif task == 'Restart':
                self.switch_game(self.peek_next_game(), boot=False)
            if self.boot_declined:
                # The game's boot loop already pushed NextRun past the
                # maintenance window. Reload the config so the next pick sees
                # it, and leave the game stopped for the other games' tasks.
                self.boot_declined = False
                logger.info(f'Skip task `{task}`, the game declined to boot')
                del_cached_property(self, 'config')
                continue
            # Skip first restart
            if self.is_first_task and task == 'Restart':
                logger.info('Skip task `Restart` at scheduler start')
                self.config.task_delay(server_update=True)
                del_cached_property(self, 'config')
                continue

            # Run
            logger.info(f'Scheduler: Start task `{task}`')
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            logger.hr(task, level=0)
            self.config._serial_yielded = False
            success = self.run(inflection.underscore(task))
            self._yielded_last_task = bool(getattr(self.config, '_serial_yielded', False))
            self.config._serial_yielded = False
            logger.info(f'Scheduler: End task `{task}`')
            self.is_first_task = False

            # Check failures
            failed = deep_get(self.failure_record, keys=task, default=0)
            failed = 0 if success else failed + 1
            deep_set(self.failure_record, keys=task, value=failed)
            if failed >= 3:
                logger.critical(f"Task `{task}` failed 3 or more times.")
                logger.critical("Possible reason #1: You haven't used it correctly. "
                                "Please read the help text of the options.")
                logger.critical("Possible reason #2: There is a problem with this task. "
                                "Please contact developers or try to fix it yourself.")
                logger.critical('Request human takeover')
                self.notify(f'任务 `{task}` 连续失败 {failed} 次，调度器已停止，请人工处理。', task=task)
                self._fail_serial_instance(f'任务 `{task}` 连续失败 {failed} 次')
                exit(1)

            if success:
                del_cached_property(self, 'config')
                continue
            elif self.config.Error_HandleError:
                del_cached_property(self, 'config')
                continue
            else:
                # Error.HandleError is off and the task failed: the scheduler is
                # about to stop on its own, which is exactly what the user asked
                # to be told about.
                self.notify(f'任务 `{task}` 失败，且 Error.HandleError 已关闭，调度器停止。', task=task)
                self._fail_serial_instance(f'任务 `{task}` 失败，且 Error.HandleError 已关闭')
                return False

        # Reached only through the `stop_event` break: a normal, asked for stop.
        return True



if __name__ == '__main__':
    scheduler = GameScheduler()
    scheduler.loop()
