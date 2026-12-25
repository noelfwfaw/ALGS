"""Disk checkpoints for committed caravan legs, readable before the game starts."""

import json
import os
from pathlib import Path

from module.resonance.state_store import (
    STATE_DIR, instance_state_path, instance_stem, is_default_path, load_section, save_section,
)


_DEFAULT_TRADE_STATE_PATH = os.path.join('config', 'state', 'resonance_trade_state.json')
TRADE_STATE_PATH = _DEFAULT_TRADE_STATE_PATH


def _consolidated_stem(path):
    """If `path` is a consolidated `config/state/resonance_<stem>.json`, return `<stem>`, else None."""
    if not path:
        return None
    p = Path(path)
    if os.path.normpath(str(p.parent)) != os.path.normpath(str(STATE_DIR)):
        return None
    name = p.name
    if not (name.startswith('resonance_') and name.endswith('.json')):
        return None
    if name.startswith('resonance_trade_state'):
        return None
    return name[len('resonance_'):-len('.json')] or None


def trade_state_path(config_name, allow_legacy=False):
    """Return the consolidated per-instance checkpoint path (or scoped temp path when patched)."""
    if is_default_path(TRADE_STATE_PATH, _DEFAULT_TRADE_STATE_PATH):
        return str(instance_state_path(config_name))
    folder, filename = os.path.split(TRADE_STATE_PATH)
    stem, extension = os.path.splitext(filename)
    scoped = os.path.join(folder, '%s_%s%s' % (stem, os.path.basename(config_name), extension))
    if allow_legacy and not os.path.exists(scoped) and os.path.exists(TRADE_STATE_PATH):
        return TRADE_STATE_PATH
    return scoped


def load_trade_state(path=None):
    """Load persisted crash-recovery checkpoint for cargo origin/target."""
    target = TRADE_STATE_PATH if path is None else path
    stem = _consolidated_stem(target)
    if stem is not None:
        legacy_scoped = STATE_DIR / f'resonance_trade_state_{stem}.json'
        legacy = legacy_scoped if legacy_scoped.exists() else (
            Path(_DEFAULT_TRADE_STATE_PATH) if os.path.exists(_DEFAULT_TRADE_STATE_PATH) else None
        )
        data = load_section(stem, 'trade_state', {}, legacy_path=legacy)
        return data if isinstance(data, dict) else {}
    if not os.path.exists(target):
        return {}
    try:
        with open(target, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_trade_state(bought_city, target_city, negotiate_sell=False, expected_profit=0,
                     sell_raise_target=None, path=None, restock_used=None,
                     via_wilderness=False, wilderness_done=False, leg=None):
    """Persist pending transit state after buying cargo in `bought_city`."""
    payload = {
        'bought_city': bought_city, 'target_city': target_city,
        'negotiate_sell': bool(negotiate_sell), 'expected_profit': int(expected_profit or 0),
        'via_wilderness': bool(via_wilderness), 'wilderness_done': bool(wilderness_done),
    }
    if sell_raise_target is not None:
        payload['sell_raise_target'] = int(sell_raise_target)
    if restock_used is not None:
        payload['restock_used'] = int(restock_used)
    if leg:
        payload['leg'] = leg
    target = TRADE_STATE_PATH if path is None else path
    stem = _consolidated_stem(target)
    if stem is not None:
        save_section(stem, 'trade_state', payload)
        return
    folder = os.path.dirname(target)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = target + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, target)


def clear_trade_state(path=None):
    """Remove pending transit checkpoint after arriving and selling cargo."""
    target = TRADE_STATE_PATH if path is None else path
    stem = _consolidated_stem(target)
    if stem is not None:
        save_section(stem, 'trade_state', None)
        for legacy in (STATE_DIR / f'resonance_trade_state_{stem}.json', Path(_DEFAULT_TRADE_STATE_PATH)):
            if legacy.exists():
                try:
                    legacy.unlink()
                except OSError:
                    pass
        return
    if os.path.exists(target):
        try:
            os.remove(target)
        except OSError:
            pass
