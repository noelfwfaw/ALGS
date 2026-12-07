"""Per-profile dispatch inventory shared by the task and WebUI."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from filelock import FileLock

from deploy.atomic import atomic_write


DISPATCH_MATERIALS = ('drill', 'enhance', 'collect', 'materialize')
STOCK_PATH = Path('config/state/resonance_dispatch_stock.json')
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


def load_dispatch_stock(config_name, path=None):
    return _valid_stock(_read_stock(path or STOCK_PATH).get(config_name))


def save_dispatch_stock(config_name, previous, record, path=None):
    path = path or STOCK_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + '.lock', timeout=5):
        records = _read_stock(path)
        if _valid_stock(records.get(config_name)) != previous:
            return False
        records[config_name] = record
        atomic_write(str(path), json.dumps(records, ensure_ascii=False, indent=2))
        return True
