"""Per-profile dispatch inventory shared by the task and WebUI."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from filelock import FileLock

from deploy.atomic import atomic_write
from module.resonance.state_store import UNCHANGED, is_default_path, load_section, update_section


DISPATCH_MATERIALS = ('drill', 'enhance', 'collect', 'materialize')
_DEFAULT_STOCK_PATH = Path('config/state/resonance_dispatch_stock.json')
STOCK_PATH = _DEFAULT_STOCK_PATH
SERVER_TZ = timezone(timedelta(hours=8))


def dispatch_time():
    return datetime.now(SERVER_TZ)


def dispatch_day(now=None):
    now = now or dispatch_time()
    return ((now.astimezone(SERVER_TZ) if now.tzinfo else now) - timedelta(hours=5)).date().isoformat()


def _read_stock(path):
    try:
        records = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(records, dict):
            return records
    except (OSError, ValueError):
        pass
    return {}


def _valid_stock(record):
    if not isinstance(record, dict) or not isinstance(record.get('stock'), dict):
        return None
    if all(type(record['stock'].get(key)) is int and record['stock'][key] >= 0
           for key in DISPATCH_MATERIALS):
        return record
    return None


def _use_consolidated(path):
    return path is None and is_default_path(STOCK_PATH, _DEFAULT_STOCK_PATH)


def load_dispatch_stock(config_name, path=None):
    if _use_consolidated(path):
        raw = load_section(
            config_name, 'dispatch_stock', None,
            legacy_path=_DEFAULT_STOCK_PATH, legacy_key=config_name,
        )
        return _valid_stock(raw)
    return _valid_stock(_read_stock(path or STOCK_PATH).get(config_name))


def save_dispatch_stock(config_name, previous, record, path=None):
    if _use_consolidated(path):
        def _mutate(current):
            if _valid_stock(current) != previous:
                return UNCHANGED, False
            return record, True

        return update_section(
            config_name, 'dispatch_stock', _mutate, default=None,
            legacy_path=_DEFAULT_STOCK_PATH, legacy_key=config_name,
        )
    path = path or STOCK_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + '.lock', timeout=5):
        records = _read_stock(path)
        if _valid_stock(records.get(config_name)) != previous:
            return False
        records[config_name] = record
        atomic_write(str(path), json.dumps(records, ensure_ascii=False, indent=2))
        return True
