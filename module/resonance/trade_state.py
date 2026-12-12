"""Disk checkpoints for committed caravan legs, readable before the game starts."""

import json
import os


TRADE_STATE_PATH = os.path.join('config', 'state', 'resonance_trade_state.json')


def trade_state_path(config_name, allow_legacy=False):
    """Use the instance's checkpoint, with the old shared file available to in-game recovery."""
    folder, filename = os.path.split(TRADE_STATE_PATH)
    stem, extension = os.path.splitext(filename)
    scoped = os.path.join(folder, '%s_%s%s' % (stem, os.path.basename(config_name), extension))
    if allow_legacy and not os.path.exists(scoped) and os.path.exists(TRADE_STATE_PATH):
        return TRADE_STATE_PATH
    return scoped


def load_trade_state(path=TRADE_STATE_PATH):
    """Load persisted crash-recovery checkpoint for cargo origin/target."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_trade_state(bought_city, target_city, negotiate_sell=False, expected_profit=0,
                     sell_raise_target=None, path=TRADE_STATE_PATH, restock_used=None,
                     via_wilderness=False, wilderness_done=False, leg=None):
    """Persist pending transit state after buying cargo in `bought_city`."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + '.tmp'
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
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, path)


def clear_trade_state(path=TRADE_STATE_PATH):
    """Remove pending transit checkpoint after arriving and selling cargo."""
    if os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass
