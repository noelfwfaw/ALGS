import argparse
import os
import queue
import subprocess
import sys
import threading
from multiprocessing import Process
from typing import Dict, List, Union

import inflection
from rich.console import Console, ConsoleRenderable

# Since this file does not run under the same process or subprocess of app.py
# the following code needs to be repeated
# Import fake module before import pywebio to avoid importing unnecessary module PIL
from module.webui.fake_pil_module import *

import_fake_pil_module()

from module.logger import logger, set_file_logger, set_func_logger
from module.submodule.submodule import load_mod
from module.submodule.utils import get_available_func, get_available_mod, get_available_mod_func, get_config_mod, \
    get_func_mod, list_mod_instance
from module.webui.emulator_queue import emulator_queue
from module.webui.setting import State


def _stop_emulator_for_config(config_name: str) -> bool:
    """Best-effort shutdown of the local emulator bound to `config_name` in a clean subprocess."""
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'module.webui.emulator_queue', '--stop-emulator', config_name],
            capture_output=True,
            timeout=75,
        )
        if result.returncode != 0:
            logger.warning(f'[{config_name}] Stop emulator subprocess returned {result.returncode}')
            return False
        return True
    except Exception as e:
        logger.warning(f'[{config_name}] Stop emulator failed: {e}')
        return False


class ProcessManager:
    _processes: Dict[str, "ProcessManager"] = {}

    def __init__(self, config_name: str = "alas") -> None:
        self.config_name = config_name
        self._renderable_queue: queue.Queue[ConsoleRenderable] = State.manager.Queue()
        self.renderables: List[ConsoleRenderable] = []
        self.renderables_max_length = 400
        self.renderables_reduce_length = 80
        self._process: Process = None
        self._process_locks: Dict[str, threading.Lock] = {}
        self.thd_log_queue_handler: threading.Thread = None
        self._manual_stopping = False
        self._scheduler = False

    def start(self, func, ev: threading.Event = None, retry_failed: bool = False) -> bool:
        if not self.alive:
            if self.thd_log_queue_handler is not None and self.thd_log_queue_handler.is_alive():
                self.thd_log_queue_handler.join(timeout=1.5)
                if self.thd_log_queue_handler.is_alive():
                    return False
            if retry_failed:
                emulator_queue.clear_failure(self.config_name)
            if emulator_queue.instance_state(self.config_name) == 'failed':
                logger.warning(f'[{self.config_name}] Skipping failed instance until manual batch start')
                return False
            self._manual_stopping = False
            if emulator_queue.is_managed(self.config_name) and emulator_queue.is_halted_by(self.config_name):
                emulator_queue.resume()
            if func is None:
                func = get_config_mod(self.config_name)
            self._scheduler = func == 'alas'
            self._process = Process(
                target=ProcessManager.run_process,
                args=(
                    self.config_name,
                    func,
                    self._renderable_queue,
                    ev,
                ),
            )
            self._process.start()
            self.start_log_queue_handler()
            return True
        return False

    def start_log_queue_handler(self):
        if (
            self.thd_log_queue_handler is not None
            and self.thd_log_queue_handler.is_alive()
        ):
            return
        self.thd_log_queue_handler = threading.Thread(
            target=self._thread_log_queue_handler
        )
        self.thd_log_queue_handler.start()

    def stop(self) -> None:
        try:
            lock = self._process_locks[self.config_name]
        except KeyError:
            lock = threading.Lock()
            self._process_locks[self.config_name] = lock

        self._manual_stopping = True
        serial_managed = emulator_queue.is_managed(self.config_name)
        was_holding = serial_managed and emulator_queue.is_holding(self.config_name)
        close_on_stop = (
            bool(emulator_queue.load_config().get('close_emulator_on_manual_stop', False))
            if was_holding
            else False
        )
        if serial_managed:
            emulator_queue.cancel_wait(self.config_name)
        if was_holding:
            emulator_queue.mark_holder_closing(self.config_name)

        with lock:
            if self.alive:
                self._process.kill()
                self.renderables.append(
                    f"[{self.config_name}] exited. Reason: Manual stop\n"
                )
            if self.thd_log_queue_handler is not None:
                self.thd_log_queue_handler.join(timeout=1)
                if self.thd_log_queue_handler.is_alive():
                    logger.warning(
                        "Log queue handler thread does not stop within 1 seconds"
                    )
        if was_holding:
            if close_on_stop:
                def _close_and_release():
                    if _stop_emulator_for_config(self.config_name):
                        emulator_queue.release(self.config_name)
                        self.renderables.append(
                            f"[{self.config_name}] emulator stopped on manual stop, serial queue released\n"
                        )
                    else:
                        emulator_queue.halt(
                            self.config_name,
                            kind='manual_stop',
                            reason='手动停止时关闭模拟器失败，已暂停串行调度',
                        )
                        self.renderables.append(
                            f"[{self.config_name}] failed to stop emulator, serial queue paused\n"
                        )

                threading.Thread(target=_close_and_release, daemon=True).start()
            else:
                emulator_queue.halt(
                    self.config_name,
                    kind='manual_stop',
                    reason='手动停止运行中的实例（保留模拟器），已暂停串行调度',
                )
        logger.info(f"[{self.config_name}] exited")

    def _thread_log_queue_handler(self) -> None:
        while self.alive:
            try:
                log = self._renderable_queue.get(timeout=1)
            except queue.Empty:
                continue
            self.renderables.append(log)
            if len(self.renderables) > self.renderables_max_length:
                self.renderables = self.renderables[self.renderables_reduce_length :]
        while True:
            try:
                log = self._renderable_queue.get_nowait()
            except queue.Empty:
                break
            self.renderables.append(log)
            if len(self.renderables) > self.renderables_max_length:
                self.renderables = self.renderables[self.renderables_reduce_length :]
        if not self._manual_stopping and emulator_queue.is_managed(self.config_name):
            s = self.state
            if self._scheduler and (s == 3 or self._process.exitcode):
                emulator_queue.fail(self.config_name, f'实例进程异常退出（退出码 {self._process.exitcode}）')
            elif s == 4:
                emulator_queue.release(self.config_name)
            elif s == 2:
                emulator_queue.cancel_wait(self.config_name)
        logger.info("End of log queue handler loop")

    @property
    def alive(self) -> bool:
        if self._process is not None:
            return self._process.is_alive()
        else:
            return False

    @property
    def state(self) -> int:
        qstate = emulator_queue.instance_state(self.config_name)
        if qstate == 'failed':
            return 3
        if self.alive:
            if qstate == 'halted_waiting':
                return 6
            if qstate == 'waiting':
                return 5
            return 1
        elif len(self.renderables) == 0:
            return 2
        else:
            console = Console(no_color=True)
            with console.capture() as capture:
                console.print(self.renderables[-1])
            s = capture.get().strip()
            if s.endswith("Reason: Manual stop"):
                return 2
            elif s.endswith("Reason: Finish"):
                return 2
            elif s.endswith("Reason: Update"):
                return 4
            else:
                return 3

    @classmethod
    def get_manager(cls, config_name: str) -> "ProcessManager":
        """
        Create a new alas if not exists.
        """
        if config_name not in cls._processes:
            cls._processes[config_name] = ProcessManager(config_name)
        return cls._processes[config_name]

    @staticmethod
    def run_process(
        config_name, func: str, q: queue.Queue, e: threading.Event = None
    ) -> None:
        parser = argparse.ArgumentParser()
        parser.add_argument(
            "--electron", action="store_true", help="Runs by electron client."
        )
        args, _ = parser.parse_known_args()
        State.electron = args.electron

        # Setup logger
        set_file_logger(name=config_name)
        if State.electron:
            # https://github.com/LmeSzinc/AzurLaneAutoScript/issues/2051
            logger.info("Electron detected, remove log output to stdout")
            from module.logger import console_hdlr
            logger.removeHandler(console_hdlr)
        set_func_logger(func=q.put)

        from module.config.config import AlasConfig

        # Remove fake PIL module, because subprocess will use it
        remove_fake_pil_module()

        AlasConfig.stop_event = e
        try:
            # Run alas. `failed` turns a run that gave up - a tool or a single
            # task whose `run()` returned False (game stuck, page unknown, game
            # not running) - into `Reason: Error`, so the WebUI sidebar shows it
            # as failed instead of "exited. Reason: Finish".
            failed = False
            if func == "alas":
                from algs import AlGS

                if e is not None:
                    AlGS.stop_event = e
                failed = AlGS(config_name=config_name).loop() is False
            elif func in get_available_func():
                from algs import AlGS

                failed = not AlGS(config_name=config_name).run(
                    inflection.underscore(func), skip_first_screenshot=True)
            elif func in get_available_mod():
                mod = load_mod(func)

                if e is not None:
                    mod.set_stop_event(e)
                mod.loop(config_name)
            elif func in get_available_mod_func():
                getattr(load_mod(get_func_mod(func)), inflection.underscore(func))(config_name)
            else:
                logger.critical(f"No function matched: {func}")
            if failed:
                logger.info(f"[{config_name}] exited. Reason: Error\n")
            else:
                logger.info(f"[{config_name}] exited. Reason: Finish\n")
        except Exception as e:
            logger.exception(e)
            # 兜底：调度器自己推过的致命错误会在 `notify_error()` 里被去重，
            # 这里只覆盖还没进到调度器的异常（导入失败、MOD 崩溃、工具跑挂）。
            try:
                from module.notify import notify_error
                notify_error(
                    config_name,
                    f'AlGS 进程异常退出（{config_name}）\n'
                    f'入口：{func}\n'
                    f'错误：{type(e).__name__}: {e}',
                )
            except Exception as push_error:
                logger.warning(f"Push notify failed: {push_error}")

    @classmethod
    def running_instances(cls) -> List["ProcessManager"]:
        l = []
        for process in cls._processes.values():
            if process.alive:
                l.append(process)
        return l

    @staticmethod
    def restart_processes(
        instances: List[Union["ProcessManager", str]] = None, ev: threading.Event = None
    ):
        """
        After update and reload, or failed to perform an update,
        restart all alas that running before update
        """
        logger.hr("Restart alas")

        # Load MOD_CONFIG_DICT
        list_mod_instance()

        if instances is None:
            instances = []

        _instances = set()

        for instance in instances:
            if isinstance(instance, str):
                _instances.add(ProcessManager.get_manager(instance))
            elif isinstance(instance, ProcessManager):
                _instances.add(instance)

        try:
            # utf-8 first: that is what `updater` writes now. Files left over
            # from the cp936 default (Chinese instance names) would otherwise
            # raise UnicodeDecodeError here and take the whole WebUI down on
            # restart, so fall back to gbk rather than die.
            try:
                with open("./config/reloadalas", mode="r", encoding="utf-8") as f:
                    lines = f.readlines()
            except UnicodeDecodeError:
                logger.warning("reloadalas is not utf-8, falling back to gbk")
                with open("./config/reloadalas", mode="r", encoding="gbk", errors="replace") as f:
                    lines = f.readlines()
            for line in lines:
                line = line.strip()
                _instances.add(ProcessManager.get_manager(line))
        except FileNotFoundError:
            pass

        for process in _instances:
            logger.info(f"Starting [{process.config_name}]")
            process.start(func=get_config_mod(process.config_name), ev=ev)

        try:
            os.remove("./config/reloadalas")
        except:
            pass
        logger.info("Start alas complete")
