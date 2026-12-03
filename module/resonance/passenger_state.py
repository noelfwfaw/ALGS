"""Passenger checkpoint shared with the offline market precheck."""

import json
from pathlib import Path

from module.resonance.profit_log import profit_day_key


def passenger_path(name):
    return Path('config/state') / ('resonance_passenger_%s.json' % name)


def passenger_state(name):
    path = passenger_path(name)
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
