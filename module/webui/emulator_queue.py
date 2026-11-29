import json
import os
import time
from typing import Callable, Dict, List, Optional, Tuple

from filelock import FileLock

from deploy.atomic import atomic_read_text, atomic_write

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
    cooldowns = data.get('last_yield_until')
    try:
        halt_at = float(data.get('halt_at', 0.0) or 0.0)
    except (TypeError, ValueError):
        halt_at = 0.0
    return {
        'holders': dict(holders) if isinstance(holders, dict) else {},
        'waiters': dict(waiters) if isinstance(waiters, dict) else {},
        'last_yield_until': dict(cooldowns) if isinstance(cooldowns, dict) else {},
        'halted': bool(data.get('halted', False)),
        'halt_kind': str(data.get('halt_kind', '') or ''),
        'halt_instance': str(data.get('halt_instance', '') or ''),
        'halt_reason': str(data.get('halt_reason', '') or ''),
        'halt_at': halt_at,
    }


class EmulatorQueue:
    """File-locked cross-process coordinator for limiting concurrent emulators."""

    def __init__(
        self,
        config_path: str = QUEUE_CONFIG_PATH,
        runtime_path: str = QUEUE_RUNTIME_PATH,
        pid_alive_fn: Optional[Callable[[int], bool]] = None,
        now_fn: Optional[Callable[[], float]] = None,
    ) -> None:
        self.config_path = config_path
        self.runtime_path = runtime_path
        self._pid_alive = pid_alive_fn or _default_pid_alive
        self._now = now_fn or time.time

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
        return _normalize_runtime(self._read_json(self.runtime_path))

    def _save_runtime_locked(self, runtime: Dict) -> None:
        self._write_json(self.runtime_path, _normalize_runtime(runtime))

    def load_config(self) -> Dict:
        return _normalize_config(self._read_json(self.config_path))

    def save_config(self, cfg: Dict) -> Dict:
        normalized = _normalize_config(cfg)
        with self._lock():
            self._write_json(self.config_path, normalized)
            if not normalized['enabled']:
                runtime = self._load_runtime_locked()
                runtime['holders'] = {}
                runtime['waiters'] = {}
                runtime['last_yield_until'] = {}
                runtime['halted'] = False
                runtime['halt_kind'] = ''
                runtime['halt_instance'] = ''
                runtime['halt_reason'] = ''
                runtime['halt_at'] = 0.0
                self._save_runtime_locked(runtime)
            elif normalized['members'] is not None:
                allowed = set(normalized['members'])
                runtime = self._load_runtime_locked()
                changed = False
                for bucket in ('holders', 'waiters', 'last_yield_until'):
                    for name in list(runtime[bucket].keys()):
                        if name not in allowed:
                            runtime[bucket].pop(name, None)
                            changed = True
                if runtime['halted'] and runtime['halt_instance'] and runtime['halt_instance'] not in allowed:
                    runtime['halted'] = False
                    runtime['halt_kind'] = ''
                    runtime['halt_instance'] = ''
                    runtime['halt_reason'] = ''
                    runtime['halt_at'] = 0.0
                    changed = True
                if changed:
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

    def _prune_dead_locked(self, runtime: Dict, enabled: bool) -> bool:
        """Drop dead waiters/holders; halt queue if an active holder died unexpectedly."""
        changed = False
        now = float(self._now())

        for name in list(runtime['waiters'].keys()):
            entry = runtime['waiters'].get(name) or {}
            pid = int(entry.get('pid', 0) or 0)
            if not self._pid_alive(pid):
                runtime['waiters'].pop(name, None)
                changed = True

        for name in list(runtime['holders'].keys()):
            entry = runtime['holders'].get(name) or {}
            pid = int(entry.get('pid', 0) or 0)
            if not self._pid_alive(pid):
                closing = bool(entry.get('closing', False))
                runtime['holders'].pop(name, None)
                changed = True
                if enabled and not closing and not runtime['halted']:
                    runtime['halted'] = True
                    runtime['halt_kind'] = 'error'
                    runtime['halt_instance'] = name
                    runtime['halt_reason'] = '实例异常退出，已暂停串行调度并保留现场'
                    runtime['halt_at'] = now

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
        if not cfg['enabled']:
            with self._lock():
                runtime = self._load_runtime_locked()
                changed = False
                if runtime['waiters'].pop(instance, None) is not None:
                    changed = True
                if runtime['holders'].pop(instance, None) is not None:
                    changed = True
                if changed:
                    self._save_runtime_locked(runtime)
            return True, 'disabled'
        if not self._is_member(cfg, instance):
            with self._lock():
                runtime = self._load_runtime_locked()
                changed = False
                if runtime['waiters'].pop(instance, None) is not None:
                    changed = True
                if runtime['holders'].pop(instance, None) is not None:
                    changed = True
                if changed:
                    self._save_runtime_locked(runtime)
            return True, 'unmanaged'

        is_long = self.is_long_task_name(task) if is_long_task is None else bool(is_long_task)
        cur_pid = os.getpid() if pid is None else int(pid)
        now = float(self._now())

        with self._lock():
            runtime = self._load_runtime_locked()
            self._prune_dead_locked(runtime, enabled=True)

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
            if free <= 0:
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
        cfg = self.load_config()
        if not self._is_member(cfg, instance):
            return 'idle'
        runtime = _normalize_runtime(self._read_json(self.runtime_path))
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
            'halted': bool(runtime['halted']),
            'halt_kind': runtime['halt_kind'],
            'halt_instance': runtime['halt_instance'],
            'halt_reason': runtime['halt_reason'],
            'halt_at': runtime['halt_at'],
        }

    def reset_runtime_on_startup(self) -> None:
        cfg = self.load_config()
        with self._lock():
            runtime = self._load_runtime_locked()
            self._prune_dead_locked(runtime, enabled=cfg['enabled'])
            runtime['halted'] = False
            runtime['halt_kind'] = ''
            runtime['halt_instance'] = ''
            runtime['halt_reason'] = ''
            runtime['halt_at'] = 0.0
            self._save_runtime_locked(runtime)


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
            return True
        except Exception:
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
