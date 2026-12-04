"""Persistent in-flight production ledger for Resonance Reforming Center."""

import json
import math
import time
from pathlib import Path


def prison_state_path(name):
    """Return path to the per-config prison state JSON file."""
    return Path('config/state') / ('resonance_prison_%s.json' % (name or 'default'))


def empty_prison_state():
    """Return a clean empty prison production ledger."""
    return {'workshops': {}, 'raw_workshops': {}}


def _normalize_state(state):
    if not isinstance(state, dict):
        return empty_prison_state()
    ws = state.get('workshops')
    raw = state.get('raw_workshops')
    state['workshops'] = ws if isinstance(ws, dict) else {}
    state['raw_workshops'] = raw if isinstance(raw, dict) else {}
    return state


def load_prison_state(name):
    """Load persisted prison ledger or return empty state if missing/corrupt."""
    path = prison_state_path(name)
    try:
        with path.open(encoding='utf8') as file:
            data = json.load(file)
    except (FileNotFoundError, ValueError, OSError):
        return empty_prison_state()
    if not isinstance(data, dict):
        return empty_prison_state()
    return _normalize_state(data)


def save_prison_state(name, state):
    """Persist prison ledger under `config/state/`."""
    path = prison_state_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = _normalize_state(dict(state or {}))
    with path.open('w', encoding='utf8') as file:
        json.dump(normalized, file, ensure_ascii=False, indent=2)


def _valid_finish_at(entry):
    if not isinstance(entry, dict):
        return None
    try:
        val = float(entry.get('finish_at'))
    except (TypeError, ValueError):
        return None
    if math.isnan(val) or math.isinf(val):
        return None
    return val


def prune_stale_entries(state, now=None, max_overdue_seconds=7200):
    """Drop malformed or long-expired ledger entries; return True if anything changed."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    changed = False
    cutoff = cur_now - max(0.0, float(max_overdue_seconds))
    for bucket_name in ('workshops', 'raw_workshops'):
        bucket = state[bucket_name]
        stale = [
            key for key, entry in bucket.items()
            if _valid_finish_at(entry) is None or _valid_finish_at(entry) < cutoff
        ]
        for key in stale:
            bucket.pop(key, None)
            changed = True
    return changed


def record_workshop_batch(state, index, recipe, output, tier, duration_minutes, now=None):
    """Record a newly started manufacturing batch for workshop `index`."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    state['workshops'][str(index)] = {
        'recipe': str(recipe),
        'output': max(0, int(output or 0)),
        'tier': str(tier or 'short'),
        'started_at': cur_now,
        'finish_at': cur_now + max(1.0, float(duration_minutes)) * 60.0,
    }


def clear_workshop_batch(state, index):
    """Clear tracked batch for manufacturing workshop `index`; return True if removed."""
    state = _normalize_state(state)
    return state['workshops'].pop(str(index), None) is not None


def record_raw_batch(state, category, material, output, duration_minutes=60, now=None):
    """Record a newly started raw workshop batch for `category`."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    state['raw_workshops'][str(category)] = {
        'material': str(material),
        'output': max(0, int(output or 0)),
        'started_at': cur_now,
        'finish_at': cur_now + max(1.0, float(duration_minutes)) * 60.0,
    }


def clear_raw_batch(state, category):
    """Clear tracked batch for raw workshop `category`; return True if removed."""
    state = _normalize_state(state)
    return state['raw_workshops'].pop(str(category), None) is not None


def _active_entries(state, bucket_name, now=None, grace_seconds=300):
    cur_now = time.time() if now is None else float(now)
    cutoff = cur_now - max(0.0, float(grace_seconds))
    bucket = _normalize_state(state).get(bucket_name, {})
    result = []
    for key, entry in bucket.items():
        finish_at = _valid_finish_at(entry)
        if finish_at is not None and finish_at > cutoff:
            result.append((key, entry))
    return result


def in_flight_recipe_output(state, now=None, grace_seconds=300):
    """Return `{recipe: total_expected_output}` for active manufacturing batches."""
    totals = {}
    for _, entry in _active_entries(state, 'workshops', now=now, grace_seconds=grace_seconds):
        recipe = str(entry.get('recipe') or '')
        if not recipe:
            continue
        output = max(0, int(entry.get('output') or 0))
        totals[recipe] = totals.get(recipe, 0) + output
    return totals


def in_flight_recipe_counts(state, now=None, grace_seconds=300):
    """Return `{recipe: active_workshop_count}` for active manufacturing batches."""
    counts = {}
    for _, entry in _active_entries(state, 'workshops', now=now, grace_seconds=grace_seconds):
        recipe = str(entry.get('recipe') or '')
        if not recipe:
            continue
        counts[recipe] = counts.get(recipe, 0) + 1
    return counts


def active_raw_categories(state, now=None, grace_seconds=300):
    """Return set of raw room category names still actively running."""
    return {
        str(key)
        for key, _ in _active_entries(state, 'raw_workshops', now=now, grace_seconds=grace_seconds)
    }


def next_completion_minutes(state, now=None, buffer_minutes=2, min_minutes=5, max_minutes=485):
    """Return minutes until earliest future batch completion (+ buffer), or None."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    earliest = None
    for bucket_name in ('workshops', 'raw_workshops'):
        for entry in state[bucket_name].values():
            finish_at = _valid_finish_at(entry)
            if finish_at is not None and finish_at > cur_now:
                if earliest is None or finish_at < earliest:
                    earliest = finish_at
    if earliest is None:
        return None
    wait_min = int(math.ceil((earliest - cur_now) / 60.0)) + int(buffer_minutes)
    return max(int(min_minutes), min(int(max_minutes), wait_min))
