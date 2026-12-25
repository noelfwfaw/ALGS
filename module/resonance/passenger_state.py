"""Passenger checkpoint shared with the offline market precheck."""

import json
from pathlib import Path

from module.resonance.profit_log import profit_day_key
from module.resonance.state_store import STATE_DIR, instance_state_path, load_section


def passenger_path(name):
    return instance_state_path(name)


def passenger_state(name):
    path = passenger_path(name)
    if path == instance_state_path(name):
        legacy = STATE_DIR / ('resonance_passenger_%s.json' % name)
        state = load_section(name, 'passenger', {}, legacy_path=legacy)
        if not isinstance(state, dict):
            raise ValueError('Invalid passenger checkpoint: %s' % path)
        return state
    try:
        with path.open(encoding='utf8') as file:
            state = json.load(file)
    except FileNotFoundError:
        return {}
    if not isinstance(state, dict):
        raise ValueError('Invalid passenger checkpoint: %s' % path)
    return state


def passenger_due(config, enabled=None):
    if enabled is None:
        enabled = getattr(config, 'ResonanceTrade_Passenger', False)
    state = passenger_state(getattr(config, 'config_name', '') or 'default')
    return bool(state.get('formation') or state.get('target') or (
        enabled and (state.get('day') != profit_day_key() or int(state.get('leg', 0)) < 2)
    ))
