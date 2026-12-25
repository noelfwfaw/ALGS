import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from typing import Callable, Dict, List, Optional, Set, Tuple

from filelock import FileLock

from deploy.atomic import atomic_read_text, atomic_write
from module.logger import logger

QUEUE_CONFIG_PATH = os.path.join('config', 'state', 'emulator_queue.json')
QUEUE_RUNTIME_PATH = os.path.join('config', 'state', 'emulator_queue_runtime.json')

LONG_TASKS = frozenset(('ChaoszeroRogue', 'ResonanceTrade'))
DEFAULT_YIELD_COOLDOWN = 20.0
DEFAULT_LONG_TASK_SLICE = 20 * 60.0

DEFAULT_CONFIG = {
    'enabled': False,
    'max_emulators': 1,
    'order': [],
    'members': None,
    'close_emulator_on_manual_stop': False,
}

DEFAULT_RUNTIME = {
    'holders': {},
    'waiters': {},
    'failures': {},
    'last_yield_until': {},
    'halted': False,
    'halt_kind': '',
    'halt_instance': '',
    'halt_reason': '',
    'halt_at': 0.0,
}

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5


def _default_pid_alive(pid: int) -> bool:
    """Return True if the OS process `pid` is currently running."""
    if not pid or int(pid) <= 0:
        return False
    pid = int(pid)
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
        try:
            exit_code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == _STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _normalize_config(raw: Optional[Dict]) -> Dict:
    data = raw if isinstance(raw, dict) else {}
    try:
        max_emu = int(data.get('max_emulators', 1) or 1)
    except (TypeError, ValueError):
        max_emu = 1
    order = []
    seen = set()
    raw_order = data.get('order', [])
    if isinstance(raw_order, list):
        for item in raw_order:
            name = str(item or '').strip()
            if name and name not in seen:
                seen.add(name)
                order.append(name)
    members = None
    if 'members' in data and data.get('members') is not None:
        raw_members = data.get('members')
        if isinstance(raw_members, list):
            members = []
            seen_members = set()
            for item in raw_members:
                name = str(item or '').strip()
                if name and name not in seen_members:
                    seen_members.add(name)
                    members.append(name)
    return {
        'enabled': bool(data.get('enabled', False)),
        'max_emulators': max(1, max_emu),
        'order': order,
        'members': members,
        'close_emulator_on_manual_stop': bool(data.get('close_emulator_on_manual_stop', False)),
    }


def _normalize_runtime(raw: Optional[Dict]) -> Dict:
    data = raw if isinstance(raw, dict) else {}
    holders = data.get('holders')
    waiters = data.get('waiters')
    failures = data.get('failures')
    cooldowns = data.get('last_yield_until')
    try:
        halt_at = float(data.get('halt_at', 0.0) or 0.0)
    except (TypeError, ValueError):
        halt_at = 0.0
    return {
        'holders': dict(holders) if isinstance(holders, dict) else {},
        'waiters': dict(waiters) if isinstance(waiters, dict) else {},
        'failures': dict(failures) if isinstance(failures, dict) else {},
        'last_yield_until': dict(cooldowns) if isinstance(cooldowns, dict) else {},
        'halted': bool(data.get('halted', False)),
        'halt_kind': str(data.get('halt_kind', '') or ''),
        'halt_instance': str(data.get('halt_instance', '') or ''),
        'halt_reason': str(data.get('halt_reason', '') or ''),
        'halt_at': halt_at,
    }


def _serial_aliases(serial: str) -> Set[str]:
    """Return known local ADB serial aliases (e.g. emulator-5554 <-> 127.0.0.1:5555)."""
    s = str(serial or '').strip()
    if not s or s == 'auto':
        return set()
    aliases = {s}
    if s.startswith('localhost:'):
        aliases.add('127.0.0.1:' + s[len('localhost:'):])
    elif s.startswith('127.0.0.1:'):
        aliases.add('localhost:' + s[len('127.0.0.1:'):])
    if s.startswith('emulator-'):
        try:
            port = int(s[9:])
            aliases.add(f'127.0.0.1:{port + 1}')
            aliases.add(f'localhost:{port + 1}')
        except ValueError:
            pass
    elif s.startswith('127.0.0.1:') or s.startswith('localhost:'):
        try:
            port = int(s.split(':', 1)[1])
            if 5555 <= port <= 5585 and port % 2 == 1:
                aliases.add(f'emulator-{port - 1}')
        except ValueError:
            pass
    return aliases


def _same_emulator(target: Dict, other: Dict) -> bool:
    if _serial_aliases(target.get('serial')) & _serial_aliases(other.get('serial')):
        return True
    return all(target.get(k) and target[k] == other.get(k) for k in ('emulator', 'name', 'path'))


def _read_instance_emulator_target(config_name: str, config_dir: str = 'config') -> Dict:
    """Read serial and EmulatorInfo fields from `config/<name>.json` without importing AlasConfig."""
    empty = {'serial': '', 'emulator': '', 'name': '', 'path': ''}
    path = os.path.join(config_dir, f'{config_name}.json')
    if not os.path.exists(path):
        return empty
    try:
        data = json.loads(atomic_read_text(path, encoding='utf-8', errors='replace'))
    except (OSError, ValueError):
        return empty
    if not isinstance(data, dict):
        return empty
    alas = data.get('Alas') or {}
    if not isinstance(alas, dict):
        return empty
    emu = alas.get('Emulator') or {}
    info = alas.get('EmulatorInfo') or {}
    return {
        'serial': str((emu.get('Serial') if isinstance(emu, dict) else '') or '').strip(),
        'emulator': str((info.get('Emulator') if isinstance(info, dict) else '') or '').strip(),
        'name': str((info.get('name') if isinstance(info, dict) else '') or '').strip(),
        'path': str((info.get('path') if isinstance(info, dict) else '') or '').strip(),
    }


def _mumu12_serial_to_id(serial: str) -> Optional[int]:
    """Predict MuMu 12 instance index from a local 16384+32*i ADB serial, or None."""
    m = re.match(r'^(?:127\.0\.0\.1|localhost):(\d+)$', str(serial or '').strip())
    if not m:
        return None
    port = int(m.group(1))
    index, offset = divmod(port - 16384 + 16, 32)
    offset -= 16
    if 0 <= index < 32 and offset in (-2, -1, 0, 1, 2):
        return index
    return None


def _mumu12_console_and_id(target: Dict) -> Tuple[str, Optional[int]]:
    """Return `(MuMuManager.exe path, instance_id)` for a MuMuPlayer12 target, or `('', None)`."""
    if not isinstance(target, dict) or target.get('emulator') != 'MuMuPlayer12':
        return '', None
    exe = str(target.get('path') or '').strip()
    name = str(target.get('name') or '').strip()
    if not exe or not name:
        return '', None
    if 'MuMuPlayer.exe' in exe:
        console = exe.replace('MuMuPlayer.exe', 'MuMuManager.exe')
    elif 'MuMuNxMain.exe' in exe:
        console = exe.replace('MuMuNxMain.exe', 'MuMuManager.exe')
    else:
        return '', None
    m = re.search(r'-(\d+)$', name)
    if not m:
        return '', None
    mumu_id = int(m.group(1))
    serial_id = _mumu12_serial_to_id(target.get('serial', ''))
    if serial_id is not None and serial_id != mumu_id:
        return '', None
    return console, mumu_id


def _query_mumu12_info_all(console: str, timeout: int = 10) -> Optional[Dict]:
    """Query `MuMuManager.exe info -v all` once and parse its JSON dict."""
    try:
        result = subprocess.run([console, 'info', '-v', 'all'], capture_output=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None
    output = (result.stdout or b'').decode('utf-8', errors='ignore').strip()
    if not output:
        return None
    try:
        data = json.loads(output)
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def _probe_emulator_running(target: Dict, mumu_info_cache: Dict) -> bool:
    """Return True if the target emulator appears to be currently running."""
    serial = str((target or {}).get('serial') or '').strip()
    if not serial or serial == 'auto':
        return False
    if os.name == 'nt':
        console, mumu_id = _mumu12_console_and_id(target)
        if console and mumu_id is not None:
            if console not in mumu_info_cache:
                mumu_info_cache[console] = _query_mumu12_info_all(console)
            info_map = mumu_info_cache.get(console)
            if isinstance(info_map, dict) and str(mumu_id) in info_map:
                entry = info_map.get(str(mumu_id)) or {}
                if isinstance(entry, dict):
                    return bool(entry.get('is_process_started') or entry.get('is_android_started'))
    m = re.match(r'^(127\.0\.0\.1|localhost):(\d+)$', serial)
    if m:
        host = m.group(1)
        port = int(m.group(2))
        try:
            sock = socket.create_connection((host, port), timeout=0.3)
            sock.close()
            return True
        except OSError:
            return False
    return False


def _stop_emulator_subprocess(config_name: str) -> bool:
    """Stop `config_name`'s emulator in a clean subprocess without touching parent server state."""
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'module.webui.emulator_queue', '--stop-emulator', config_name],
            capture_output=True,
            timeout=75,
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


class EmulatorQueue:
    """File-locked cross-process coordinator for limiting concurrent emulators."""

    def __init__(
        self,
        config_path: str = QUEUE_CONFIG_PATH,
        runtime_path: Optional[str] = None,
        pid_alive_fn: Optional[Callable[[int], bool]] = None,
        now_fn: Optional[Callable[[], float]] = None,
        target_reader_fn: Optional[Callable[[str], Dict]] = None,
        probe_running_fn: Optional[Callable[[Dict, Dict], bool]] = None,
        stop_emulator_fn: Optional[Callable[[str], bool]] = None,
    ) -> None:
        self.config_path = config_path
        self.runtime_path = config_path if runtime_path is None else runtime_path
        self._combined_file = os.path.normpath(self.config_path) == os.path.normpath(self.runtime_path)
        self._pid_alive = pid_alive_fn or _default_pid_alive
        self._now = now_fn or time.time
        self._target_reader = target_reader_fn or _read_instance_emulator_target
        self._probe_running = probe_running_fn or _probe_emulator_running
        self._stop_emulator = stop_emulator_fn or _stop_emulator_subprocess

    def _ensure_parent(self, path: str) -> None:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)

    def _lock(self) -> FileLock:
        self._ensure_parent(self.runtime_path)
        return FileLock(self.runtime_path + '.lock', timeout=10)

    @staticmethod
    def _read_json(path: str) -> Optional[Dict]:
        if not os.path.exists(path):
            return None
        try:
            text = atomic_read_text(path, encoding='utf-8', errors='replace')
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None

    def _write_json(self, path: str, payload: Dict) -> None:
        self._ensure_parent(path)
        atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=2))

    def _load_runtime_locked(self) -> Dict:
        if self._combined_file:
            data = self._read_json(self.config_path)
            if isinstance(data, dict) and isinstance(data.get('runtime'), dict):
                return _normalize_runtime(data['runtime'])
            if os.path.normpath(self.config_path) == os.path.normpath(QUEUE_CONFIG_PATH):
                return _normalize_runtime(self._read_json(QUEUE_RUNTIME_PATH))
            return _normalize_runtime(None)
        return _normalize_runtime(self._read_json(self.runtime_path))

    def _save_runtime_locked(self, runtime: Dict) -> None:
        normalized_rt = _normalize_runtime(runtime)
        if self._combined_file:
            cfg = _normalize_config(self._read_json(self.config_path))
            cfg['runtime'] = normalized_rt
            self._write_json(self.config_path, cfg)
            if (os.path.normpath(self.config_path) == os.path.normpath(QUEUE_CONFIG_PATH)
                    and os.path.exists(QUEUE_RUNTIME_PATH)):
                try:
                    os.remove(QUEUE_RUNTIME_PATH)
                except OSError:
                    pass
            return
        self._write_json(self.runtime_path, normalized_rt)

    def load_config(self) -> Dict:
        return _normalize_config(self._read_json(self.config_path))

    def save_config(self, cfg: Dict) -> Dict:
        normalized = _normalize_config(cfg)
        with self._lock():
            runtime = self._load_runtime_locked()
            runtime_changed = False
            if not normalized['enabled']:
                runtime = _normalize_runtime(None)
                runtime_changed = True
            elif normalized['members'] is not None:
                allowed = set(normalized['members'])
                for bucket in ('holders', 'waiters', 'failures', 'last_yield_until'):
                    for name in list(runtime[bucket].keys()):
                        if name not in allowed:
                            runtime[bucket].pop(name, None)
                            runtime_changed = True
                if runtime['halted'] and runtime['halt_instance'] and runtime['halt_instance'] not in allowed:
                    runtime['halted'] = False
                    runtime['halt_kind'] = ''
                    runtime['halt_instance'] = ''
                    runtime['halt_reason'] = ''
                    runtime['halt_at'] = 0.0
                    runtime_changed = True
            if self._combined_file:
                payload = dict(normalized)
                payload['runtime'] = _normalize_runtime(runtime)
                self._write_json(self.config_path, payload)
                if (os.path.normpath(self.config_path) == os.path.normpath(QUEUE_CONFIG_PATH)
                        and os.path.exists(QUEUE_RUNTIME_PATH)):
                    try:
                        os.remove(QUEUE_RUNTIME_PATH)
                    except OSError:
                        pass
            else:
                self._write_json(self.config_path, normalized)
                if runtime_changed:
                    self._save_runtime_locked(runtime)
        return normalized

    def is_enabled(self) -> bool:
        return bool(self.load_config()['enabled'])

    @staticmethod
    def _is_member(cfg: Dict, instance: str) -> bool:
        if not cfg.get('enabled', False):
            return False
        members = cfg.get('members')
        if members is None:
            return True
        return str(instance or '') in members

    def is_managed(self, instance: str) -> bool:
        return self._is_member(self.load_config(), instance)

    @staticmethod
    def is_long_task_name(task: str) -> bool:
        return str(task or '') in LONG_TASKS

    def _fail_locked(self, runtime: Dict, instance: str, reason: str) -> bool:
        """Record the first failure and return whether this caller owns shutdown."""
        waiter = runtime['waiters'].pop(instance, None)
        holder = runtime['holders'].get(instance)
        runtime['last_yield_until'].pop(instance, None)
        runtime['failures'][instance] = {
            'reason': reason,
            'task': (holder or waiter or {}).get('task', ''),
            'at': self._now(),
        }
        if not holder or holder.get('closing'):
            return False
        # Keep the slot reserved while the shutdown subprocess runs outside the file lock.
        holder.update(closing=True, pid=os.getpid())
        return True

    def fail(self, instance: str, reason: str) -> None:
        if not self.is_managed(instance):
            return
        with self._lock():
            runtime = self._load_runtime_locked()
            if instance in runtime['failures']:
                return
            close = self._fail_locked(runtime, instance, reason)
            self._save_runtime_locked(runtime)
        if close:
            self._close_failed(instance)

    def _close_failed(self, instance: str) -> None:
        with self._lock():
            runtime = self._load_runtime_locked()
            holder = runtime['holders'].get(instance)
            if holder is None or not holder.get('closing'):
                return
            others = set(runtime['holders']) - {instance}
        warning = ''
        try:
            target = self._target_reader(instance)
            if any(_same_emulator(target, self._target_reader(name)) for name in others):
                warning = '与其他运行实例共用模拟器，已跳过关闭'
            elif not self._stop_emulator(instance):
                warning = '未能确认模拟器已关闭'
        except Exception as e:
            warning = f'关闭模拟器失败：{e}'
        with self._lock():
            runtime = self._load_runtime_locked()
            changed = False
            failure = runtime['failures'].get(instance)
            if failure is not None and warning:
                logger.warning(f'[{instance}] {warning}')
                failure['reason'] += f'（{warning}）'
                changed = True
            holder = runtime['holders'].get(instance)
            if holder is not None and holder.get('closing'):
                runtime['holders'].pop(instance, None)
                changed = True
            if changed:
                self._save_runtime_locked(runtime)

    def clear_failure(self, instance: str) -> None:
        """Clear any recorded failure reason for `instance`."""
        with self._lock():
            runtime = self._load_runtime_locked()
            if runtime['failures'].pop(instance, None) is not None:
                self._save_runtime_locked(runtime)

    def _prune_dead_locked(self, runtime: Dict, enabled: bool) -> bool:
        """A process killed outside the scheduler cannot report its own failure."""
        changed = False
        for bucket in ('holders', 'waiters'):
            for name, entry in list(runtime[bucket].items()):
                if self._pid_alive(int(entry.get('pid', 0) or 0)):
                    continue
                changed = True
                if not enabled or entry.get('closing') or name in runtime['failures']:
                    runtime[bucket].pop(name, None)
                elif self._fail_locked(runtime, name, '实例进程异常退出'):
                    # The caller saves under this lock before the worker can inspect the reservation.
                    threading.Thread(target=self._close_failed, args=(name,), daemon=False).start()
        return changed

    @staticmethod
    def _rank_waiters(waiters: Dict, order: List[str], now: float) -> List[str]:
        order_map = {name: idx for idx, name in enumerate(order)}
        fallback_idx = len(order)

        def key_fn(item):
            name, info = item
            is_long = 1 if info.get('is_long_task', False) else 0
            cooling = 1 if now < float(info.get('yield_cooldown_until', 0.0) or 0.0) else 0
            order_idx = order_map.get(name, fallback_idx)
            enqueued = float(info.get('enqueued_at', 0.0) or 0.0)
            return (is_long, cooling, order_idx, enqueued, name)

        return [name for name, _ in sorted(waiters.items(), key=key_fn)]

    def try_acquire(
        self,
        instance: str,
        task: str = '',
        is_long_task: Optional[bool] = None,
        pid: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """Request an emulator slot for `instance`, queueing if slots are full."""
        cfg = self.load_config()
        if not self._is_member(cfg, instance):
            with self._lock():
                runtime = self._load_runtime_locked()
                changed = False
                for bucket in ('waiters', 'holders', 'failures'):
                    if runtime[bucket].pop(instance, None) is not None:
                        changed = True
                if changed:
                    self._save_runtime_locked(runtime)
            return True, 'unmanaged' if cfg['enabled'] else 'disabled'

        is_long = self.is_long_task_name(task) if is_long_task is None else bool(is_long_task)
        cur_pid = os.getpid() if pid is None else int(pid)
        now = float(self._now())

        with self._lock():
            runtime = self._load_runtime_locked()
            self._prune_dead_locked(runtime, enabled=True)
            runtime['failures'].pop(instance, None)

            holder = runtime['holders'].get(instance)
            if holder is not None and not holder.get('closing', False):
                prev_task = str(holder.get('task', '') or '')
                prev_long = bool(holder.get('is_long_task', False))
                holder['pid'] = cur_pid
                holder['task'] = str(task or '')
                holder['is_long_task'] = is_long
                if prev_task != holder['task'] or (is_long and not prev_long):
                    holder['task_started_at'] = now
                runtime['waiters'].pop(instance, None)
                self._save_runtime_locked(runtime)
                return True, 'already_holder'

            existing_waiter = runtime['waiters'].get(instance) or {}
            enqueued_at = float(existing_waiter.get('enqueued_at', now) or now)
            cooldown_until = float(runtime['last_yield_until'].get(instance, 0.0) or 0.0)
            runtime['waiters'][instance] = {
                'pid': cur_pid,
                'task': str(task or ''),
                'is_long_task': is_long,
                'enqueued_at': enqueued_at,
                'yield_cooldown_until': cooldown_until,
            }

            if runtime['halted']:
                self._save_runtime_locked(runtime)
                return False, 'halted'

            free = cfg['max_emulators'] - len(runtime['holders'])
            if free <= 0 or holder is not None:
                self._save_runtime_locked(runtime)
                return False, 'queued'

            ranked = self._rank_waiters(runtime['waiters'], cfg['order'], now)
            if instance in ranked[:free]:
                runtime['waiters'].pop(instance, None)
                runtime['last_yield_until'].pop(instance, None)
                runtime['holders'][instance] = {
                    'pid': cur_pid,
                    'task': str(task or ''),
                    'is_long_task': is_long,
                    'acquired_at': now,
                    'task_started_at': now,
                    'closing': False,
                }
                self._save_runtime_locked(runtime)
                return True, 'acquired'

            self._save_runtime_locked(runtime)
            return False, 'queued'

    def update_holder_task(
        self,
        instance: str,
        task: str,
        is_long_task: Optional[bool] = None,
    ) -> None:
        is_long = self.is_long_task_name(task) if is_long_task is None else bool(is_long_task)
        now = float(self._now())
        with self._lock():
            runtime = self._load_runtime_locked()
            holder = runtime['holders'].get(instance)
            if holder is None:
                return
            next_task = str(task or '')
            if holder.get('task') != next_task or bool(holder.get('is_long_task')) != is_long:
                holder['task'] = next_task
                holder['is_long_task'] = is_long
                holder['task_started_at'] = now
                self._save_runtime_locked(runtime)

    def mark_holder_closing(self, instance: str, pid: Optional[int] = None) -> None:
        with self._lock():
            runtime = self._load_runtime_locked()
            holder = runtime['holders'].get(instance)
            if holder is None:
                return
            if pid is not None and int(holder.get('pid', 0) or 0) != int(pid):
                return
            holder['closing'] = True
            self._save_runtime_locked(runtime)

    def release(
        self,
        instance: str,
        yielded: bool = False,
        yield_cooldown: float = DEFAULT_YIELD_COOLDOWN,
    ) -> None:
        now = float(self._now())
        with self._lock():
            runtime = self._load_runtime_locked()
            changed = False
            if runtime['holders'].pop(instance, None) is not None:
                changed = True
            if runtime['waiters'].pop(instance, None) is not None:
                changed = True
            if yielded:
                runtime['last_yield_until'][instance] = now + float(yield_cooldown)
                changed = True
            if changed:
                self._save_runtime_locked(runtime)

    def cancel_wait(self, instance: str) -> None:
        with self._lock():
            runtime = self._load_runtime_locked()
            if runtime['waiters'].pop(instance, None) is not None:
                self._save_runtime_locked(runtime)

    def is_holding(self, instance: str) -> bool:
        cfg = self.load_config()
        if not self._is_member(cfg, instance):
            return False
        with self._lock():
            runtime = self._load_runtime_locked()
            changed = self._prune_dead_locked(runtime, enabled=True)
            if changed:
                self._save_runtime_locked(runtime)
            holder = runtime['holders'].get(instance)
            return bool(holder is not None and not holder.get('closing', False))

    def has_waiters(self, exclude: Optional[str] = None) -> bool:
        cfg = self.load_config()
        if not cfg['enabled']:
            return False
        with self._lock():
            runtime = self._load_runtime_locked()
            if self._prune_dead_locked(runtime, enabled=True):
                self._save_runtime_locked(runtime)
            if runtime['halted']:
                return False
            return any(
                name != exclude and self._is_member(cfg, name)
                for name in runtime['waiters']
            )

    def should_yield(
        self,
        instance: str,
        slice_seconds: float = DEFAULT_LONG_TASK_SLICE,
    ) -> bool:
        cfg = self.load_config()
        if not self._is_member(cfg, instance):
            return False
        now = float(self._now())
        with self._lock():
            runtime = self._load_runtime_locked()
            if self._prune_dead_locked(runtime, enabled=True):
                self._save_runtime_locked(runtime)
            if runtime['halted']:
                return False
            holder = runtime['holders'].get(instance)
            if not holder or holder.get('closing', False):
                return False
            others = [
                w for name, w in runtime['waiters'].items()
                if name != instance and self._is_member(cfg, name)
            ]
            if not others:
                return False
            if any(not w.get('is_long_task', False) for w in others):
                return True
            if holder.get('is_long_task', False):
                started = float(holder.get('task_started_at', holder.get('acquired_at', now)) or now)
                if (now - started) >= float(slice_seconds):
                    return True
            return False

    def halt(self, instance: str, kind: str = 'error', reason: str = '') -> None:
        cfg = self.load_config()
        if not self._is_member(cfg, instance):
            return
        now = float(self._now())
        with self._lock():
            runtime = self._load_runtime_locked()
            runtime['holders'].pop(instance, None)
            runtime['waiters'].pop(instance, None)
            runtime['halted'] = True
            runtime['halt_kind'] = str(kind or 'error')
            runtime['halt_instance'] = str(instance or '')
            runtime['halt_reason'] = str(reason or '')
            runtime['halt_at'] = now
            self._save_runtime_locked(runtime)

    def resume(self) -> None:
        with self._lock():
            runtime = self._load_runtime_locked()
            runtime['halted'] = False
            runtime['halt_kind'] = ''
            runtime['halt_instance'] = ''
            runtime['halt_reason'] = ''
            runtime['halt_at'] = 0.0
            self._save_runtime_locked(runtime)

    def is_halted(self) -> bool:
        if not self.is_enabled():
            return False
        with self._lock():
            runtime = self._load_runtime_locked()
            return bool(runtime['halted'])

    def is_halted_by(self, instance: str) -> bool:
        cfg = self.load_config()
        if not self._is_member(cfg, instance):
            return False
        with self._lock():
            runtime = self._load_runtime_locked()
            return bool(runtime['halted'] and runtime['halt_instance'] == instance)

    def instance_state(self, instance: str) -> str:
        if not self.is_managed(instance):
            return 'idle'
        runtime = self._load_runtime_locked()
        if instance in runtime['failures']:
            return 'failed'
        holder = runtime['holders'].get(instance)
        if holder is not None and not holder.get('closing', False):
            return 'holding'
        if instance in runtime['waiters']:
            return 'halted_waiting' if runtime['halted'] else 'waiting'
        return 'idle'

    def get_status(self) -> Dict:
        cfg = self.load_config()
        with self._lock():
            runtime = self._load_runtime_locked()
            if self._prune_dead_locked(runtime, enabled=cfg['enabled']):
                self._save_runtime_locked(runtime)
        return {
            'config': cfg,
            'holders': dict(runtime['holders']),
            'waiters': dict(runtime['waiters']),
            'failures': runtime['failures'],
            'halted': bool(runtime['halted']),
            'halt_kind': runtime['halt_kind'],
            'halt_instance': runtime['halt_instance'],
            'halt_reason': runtime['halt_reason'],
            'halt_at': runtime['halt_at'],
        }

    def reset_runtime_on_startup(self) -> None:
        with self._lock():
            runtime = self._load_runtime_locked()
            self._prune_dead_locked(runtime, enabled=False)
            runtime['failures'] = {}
            runtime['last_yield_until'] = {}
            runtime['halted'] = False
            runtime['halt_kind'] = ''
            runtime['halt_instance'] = ''
            runtime['halt_reason'] = ''
            runtime['halt_at'] = 0.0
            self._save_runtime_locked(runtime)

    def close_idle_member_emulators(
        self,
        exclude_instance: Optional[str] = None,
        all_instances: Optional[List[str]] = None,
    ) -> Tuple[bool, str]:
        """Pre-scan serial members and shut down any running emulator not currently scheduled."""
        cfg = self.load_config()
        if not cfg['enabled']:
            return True, ''

        with self._lock():
            runtime = self._load_runtime_locked()
            if self._prune_dead_locked(runtime, enabled=True):
                self._save_runtime_locked(runtime)
            if runtime['halted']:
                return True, ''
            if cfg['members'] is not None:
                member_names = list(cfg['members'])
            else:
                if all_instances is not None:
                    member_names = list(all_instances)
                else:
                    from module.config.utils import alas_instance
                    member_names = list(alas_instance())
            active_instances = set(runtime['holders'].keys())
            if exclude_instance:
                active_instances.add(exclude_instance)

        targets = {}
        for name in set(member_names) | active_instances:
            targets[name] = self._target_reader(name) or {}

        candidates = []
        for member in member_names:
            if member in active_instances or member in runtime['failures']:
                continue
            t = targets.get(member) or {}
            serial = str(t.get('serial') or '').strip()
            if not serial or serial == 'auto':
                continue
            if any(_same_emulator(t, targets[name]) for name in active_instances):
                continue
            candidates.append(member)

        if not candidates:
            return True, ''

        mumu_info_cache = {}
        for member in candidates:
            t = targets[member]
            if not self._probe_running(t, mumu_info_cache):
                continue

            now = float(self._now())
            with self._lock():
                cur_cfg = self.load_config()
                runtime = self._load_runtime_locked()
                if (
                    not cur_cfg['enabled']
                    or runtime['halted']
                    or not self._is_member(cur_cfg, member)
                    or member in runtime['holders']
                    or member in runtime['failures']
                ):
                    continue
                runtime['holders'][member] = {
                    'pid': os.getpid(),
                    'task': '__closing_idle__',
                    'is_long_task': False,
                    'acquired_at': now,
                    'task_started_at': now,
                    'closing': True,
                }
                self._save_runtime_locked(runtime)

            logger.info(
                f"Serial queue: closing unscheduled member emulator '{member}' ({t.get('serial', '')})"
            )
            stopped = bool(self._stop_emulator(member))

            with self._lock():
                runtime = self._load_runtime_locked()
                holder = runtime['holders'].get(member)
                if holder and holder.get('closing', False):
                    runtime['holders'].pop(member, None)
                    self._save_runtime_locked(runtime)

            if not stopped:
                return False, member

        return True, ''


emulator_queue = EmulatorQueue()


def should_yield_emulator(config_name: str) -> bool:
    """Safe wrapper for game loops to check if another instance needs the emulator."""
    if not config_name:
        return False
    try:
        return emulator_queue.should_yield(config_name)
    except Exception:
        return False


def stop_emulator_for_config(config_name: str) -> bool:
    """Best-effort shutdown of the local emulator bound to `config_name`."""
    try:
        from module.webui.fake_pil_module import remove_fake_pil_module
        remove_fake_pil_module()

        from module.config.config import AlasConfig
        from module.device.device import Device
        from module.exception import EmulatorNotRunningError

        config = AlasConfig(config_name=config_name)
        serial = getattr(config, 'Emulator_Serial', None)
        if not serial or serial == 'auto':
            return False
        try:
            device = Device(config=config, start_emulator=False)
        except EmulatorNotRunningError:
            if os.name == 'nt':
                target = _read_instance_emulator_target(config_name)
                console, mumu_id = _mumu12_console_and_id(target)
                if console and mumu_id is not None:
                    from module.device.platform.platform_windows import PlatformWindows

                    if PlatformWindows._mumu_instance_is_stopped(console, mumu_id):
                        return True
                    if not PlatformWindows._mumu_manager_api(console, mumu_id, 'shutdown_player'):
                        return False
                    for attempt in range(10):
                        if PlatformWindows._mumu_instance_is_stopped(console, mumu_id):
                            return True
                        if attempt < 9:
                            time.sleep(1)
                    return False
            return True
        except Exception:
            return False
        if not device.emulator_instance_matches_config():
            return False
        try:
            device.app_stop()
        except Exception:
            pass
        try:
            device.release_during_wait()
        except Exception:
            pass
        return bool(device.emulator_stop_and_wait(timeout=60))
    except Exception:
        return False


if __name__ == '__main__':
    import argparse
    import sys

    parser = argparse.ArgumentParser(description='Emulator queue helper')
    parser.add_argument('--stop-emulator', dest='stop_emulator', type=str, default=None)
    args, _ = parser.parse_known_args()
    if args.stop_emulator:
        ok = stop_emulator_for_config(args.stop_emulator)
        sys.exit(0 if ok else 1)
