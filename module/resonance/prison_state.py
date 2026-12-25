"""Persistent in-flight production ledger for Resonance Reforming Center."""

import json
import math
import time
from datetime import datetime
from pathlib import Path

from deploy.atomic import atomic_write
from module.resonance.prison_plan import RAW_ROOMS, RAW_TO_ROOM, RECIPE_INPUTS, raw_hourly_rate, recipe_unlock_hint
from module.resonance.profit_log import profit_day_key as prisoner_maintenance_day
from module.resonance.state_store import STATE_DIR, instance_state_path, load_section, save_section

RAW_CATEGORY_NAMES = (
    ('plant', '植物纤维'),
    ('animal', '动物纤维'),
    ('sewing', '缝纫工具'),
    ('artificial', '人造纤维'),
)
TIER_LABELS = {
    'short': '2小时',
    'medium': '4小时',
    'long': '8小时',
}


def prison_state_path(name):
    """Return path to the per-config consolidated Resonance state JSON file."""
    return instance_state_path(name)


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
    for key in ('raw_stock', 'raw_idle_at', 'prisoner_maintenance', 'prisoner_transfer_empty_until'):
        if key in state and not isinstance(state[key], dict):
            state.pop(key)
    maintenance = state.get('prisoner_maintenance', {})
    if 'full' in maintenance:
        state['prisoner_maintenance'] = {key: day for key, day in maintenance.items() if key != 'full'}
    arranged = state.get('staff_arranged')
    if isinstance(arranged, dict):
        state['staff_arranged'] = {
            key: snapshot for key, snapshot in arranged.items()
            if isinstance(key, str) and key.isdecimal() and _valid_staff_snapshot(snapshot)
        }
    else:
        state.pop('staff_arranged', None)
    pending = state.get('procurement_pending')
    if 'procurement_pending' in state:
        if isinstance(pending, list):
            state['procurement_pending'] = [name for name in pending if isinstance(name, str) and name]
        else:
            state.pop('procurement_pending')
    if 'owned_recipes' in state:
        owned = state.get('owned_recipes')
        if isinstance(owned, (list, tuple, set)):
            cleaned = sorted({str(item).strip() for item in owned if str(item or '').strip()})
            if cleaned:
                state['owned_recipes'] = cleaned
            else:
                state.pop('owned_recipes', None)
        else:
            state.pop('owned_recipes', None)
    if 'orders' in state:
        orders = state.get('orders')
        if isinstance(orders, dict):
            cleaned_orders = {}
            weekly = orders.get('weekly')
            if isinstance(weekly, list):
                cleaned_orders['weekly'] = [dict(item) for item in weekly if isinstance(item, dict) and item.get('name')]
            daily = orders.get('daily')
            if isinstance(daily, list):
                cleaned_orders['daily'] = [dict(item) for item in daily if isinstance(item, dict) and item.get('name')]
            updated = orders.get('updated_at')
            if isinstance(updated, (int, float)) and not (math.isnan(updated) or math.isinf(updated)):
                cleaned_orders['updated_at'] = float(updated)
            if cleaned_orders:
                state['orders'] = cleaned_orders
            else:
                state.pop('orders', None)
        else:
            state.pop('orders', None)
    if 'summary' in state:
        summary = state.get('summary')
        if isinstance(summary, dict) and summary:
            state['summary'] = dict(summary)
        else:
            state.pop('summary', None)
    return state


def _valid_staff_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        return False
    residents = snapshot.get('residents')
    valid_residents = residents is None or (
        isinstance(residents, list) and len(residents) == 2
        and all(type(count) is int for count in residents)
        and 0 <= residents[0] <= residents[1] and residents[1] > 0
    )
    return (
        valid_residents and isinstance(snapshot.get('day'), str)
        and isinstance(snapshot.get('role'), str) and isinstance(snapshot.get('leader_pref'), str)
        and type(snapshot.get('rearrange')) is bool and type(snapshot.get('level')) is int
    )


def get_owned_recipes(state):
    """Return known unlocked production recipes recorded for this config, or empty set."""
    if not isinstance(state, dict):
        return set()
    owned = state.get('owned_recipes')
    if not isinstance(owned, (list, tuple, set)):
        return set()
    return {str(item).strip() for item in owned if str(item or '').strip()}


def record_owned_recipes(state, recipes, complete=False):
    """Persist unlocked recipe names when a complete scan finishes (or merge into existing set)."""
    cleaned = sorted({str(item).strip() for item in (recipes or ()) if str(item or '').strip()})
    if not cleaned:
        return False
    state = _normalize_state(state)
    existing = list(state.get('owned_recipes') or ())
    if complete:
        if existing == cleaned:
            return False
        state['owned_recipes'] = cleaned
        return True
    if not existing:
        return False
    merged = sorted(set(existing) | set(cleaned))
    if merged == existing:
        return False
    state['owned_recipes'] = merged
    return True


def load_prison_state(name):
    """Load persisted prison ledger or return empty state if missing/corrupt."""
    path = prison_state_path(name)
    if path == instance_state_path(name):
        legacy = STATE_DIR / ('resonance_prison_%s.json' % (name or 'default'))
        data = load_section(name, 'prison', None, legacy_path=legacy)
        return _normalize_state(data) if isinstance(data, dict) else empty_prison_state()
    try:
        with path.open(encoding='utf8') as file:
            data = json.load(file)
    except (FileNotFoundError, ValueError, OSError):
        return empty_prison_state()
    if not isinstance(data, dict):
        return empty_prison_state()
    return _normalize_state(data)


def save_prison_state(name, state):
    """Persist prison ledger under `config/state/resonance_<profile>.json`."""
    path = prison_state_path(name)
    normalized = _normalize_state(dict(state or {}))
    if path == instance_state_path(name):
        save_section(name, 'prison', normalized)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(str(path), json.dumps(normalized, ensure_ascii=False, indent=2))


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
    empty_until = state.get('prisoner_transfer_empty_until', {})
    for city, deadline in list(empty_until.items()):
        if not isinstance(deadline, (int, float)) or not deadline > cur_now:
            del empty_until[city]
            changed = True
    return changed


def _workshop_base_index(key):
    """Parse 0-based workshop index from '0' or concurrent slot key '0:1'."""
    head = str(key).split(':', 1)[0]
    return int(head) if head.isdigit() else None


def workshop_keys_for_index(state, index):
    """Return sorted ledger keys matching base workshop `index` (e.g. '0', '0:1')."""
    base = str(index)
    prefix = f'{base}:'
    return sorted(
        key for key in (_normalize_state(state).get('workshops') or {})
        if key == base or key.startswith(prefix)
    )


def record_workshop_batch(state, index, recipe, output, tier, duration_minutes, now=None, raw_inputs=None):
    """Record a manufacturing batch for workshop `index`, preserving concurrent active batches."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    base = str(index)
    workshops = state['workshops']
    target_key = base
    cur_entry = workshops.get(base)
    cur_finish = _valid_finish_at(cur_entry)
    if cur_finish is not None and cur_finish > cur_now:
        slot = 1
        while f'{base}:{slot}' in workshops:
            slot_finish = _valid_finish_at(workshops[f'{base}:{slot}'])
            if slot_finish is None or slot_finish <= cur_now:
                break
            slot += 1
        target_key = f'{base}:{slot}'
    workshops[target_key] = {
        'recipe': str(recipe),
        'output': max(0, int(output or 0)),
        'tier': str(tier or 'short'),
        'started_at': cur_now,
        'finish_at': cur_now + max(1.0, float(duration_minutes)) * 60.0,
    }
    if raw_inputs is not None:
        workshops[target_key]['raw_inputs'] = dict(raw_inputs)
    return target_key


def clear_workshop_batch(state, index, only_expired=False, now=None):
    """Clear tracked batches for workshop `index` (all or expired); return True if any removed."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    workshops = state['workshops']
    removed = False
    for key in workshop_keys_for_index(state, index):
        if only_expired:
            finish_at = _valid_finish_at(workshops.get(key))
            if finish_at is not None and finish_at > cur_now + 300.0:
                continue
        if workshops.pop(key, None) is not None:
            removed = True
    return removed


def record_raw_batch(state, category, material, output, duration_minutes=60, now=None,
                     speed=None, target=None, produced=None, claimed=None, preserve_started=False):
    """Record or refresh a raw workshop run with optional speed and target progress."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    cat = str(category)
    mat = str(material)
    existing = state['raw_workshops'].get(cat) if preserve_started else None
    started_at = cur_now
    if isinstance(existing, dict) and existing.get('material') == mat:
        try:
            prev_start = float(existing.get('started_at'))
            if not (math.isnan(prev_start) or math.isinf(prev_start)):
                started_at = prev_start
        except (TypeError, ValueError):
            pass
    entry = {
        'material': mat,
        'output': max(0, int(output or 0)),
        'started_at': started_at,
        'finish_at': cur_now + max(1.0, float(duration_minutes)) * 60.0,
        'observed_at': cur_now,
    }
    if speed and len(speed) >= 2 and int(speed[1] or 0) > 0:
        entry['speed'] = [max(0, int(speed[0] or 0)), int(speed[1])]
    if target is not None:
        entry['target'] = max(0, int(target))
    if produced is not None:
        entry['produced'] = max(0, int(produced))
    if claimed is not None:
        entry['claimed'] = max(0, int(claimed))
    state['raw_workshops'][cat] = entry
    if 'raw_idle_at' in state:
        state['raw_idle_at'].pop(cat, None)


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


def record_raw_stock(state, quantities, now=None):
    """Keep the most recent direct inventory read for each raw material."""
    observed_at = time.time() if now is None else now
    stock = _normalize_state(state).setdefault('raw_stock', {})
    for item, qty in quantities.items():
        if item in RAW_TO_ROOM and type(qty) is int and qty >= 0:
            stock[item] = {'qty': qty, 'observed_at': observed_at}


def recent_raw_stock(state, now=None):
    """Reuse observed inventory for planning during the following 24 hours."""
    current = time.time() if now is None else now
    return {
        item: entry['qty'] for item, entry in _normalize_state(state).get('raw_stock', {}).items()
        if item in RAW_TO_ROOM and isinstance(entry, dict)
        and type(entry.get('qty')) is int and entry['qty'] >= 0
        and isinstance(entry.get('observed_at'), (int, float))
        and 0 <= current - entry['observed_at'] <= 86400
    }


def raw_pending_output(state, exclude=None):
    """Reserve storage for unclaimed production already tracked in other rooms."""
    return sum(
        max(0, max(entry.get('output') or 0, entry.get('target') or 0, entry.get('produced') or 0)
            - (entry.get('claimed') or 0))
        for category, entry in _active_entries(state, 'raw_workshops') if category != exclude
    )


def format_raw_balance(state, now=None):
    """Compare tracked raw output with confirmed batch inputs averaged over their duration."""
    state = _normalize_state(state)
    raw = dict(_active_entries(state, 'raw_workshops', now=now, grace_seconds=0))
    batches = _active_entries(state, 'workshops', now=now, grace_seconds=0)
    stock = state.get('raw_stock', {})
    idle = state.get('raw_idle_at', {})
    if not (raw or batches or stock or idle):
        return []

    demand = dict.fromkeys(RAW_TO_ROOM, 0.0)
    unknown_demand = set()
    for _, batch in batches:
        ingredients = RECIPE_INPUTS.get(str(batch.get('recipe') or ''))
        relevant = set(RAW_TO_ROOM).intersection(ingredients) if ingredients is not None else set(RAW_TO_ROOM)
        inputs = batch.get('raw_inputs')
        started = batch.get('started_at')
        finish = _valid_finish_at(batch)
        if (not isinstance(inputs, dict) or not isinstance(started, (int, float))
                or not math.isfinite(started) or started >= finish
                or any(type(inputs.get(item)) is not int or inputs[item] <= 0 for item in relevant)):
            unknown_demand.update(relevant)
            continue
        for item in relevant:
            demand[item] += inputs[item] * 3600 / (finish - started)

    def timestamp(value):
        try:
            return datetime.fromtimestamp(value).strftime('%Y-%m-%d %H:%M:%S')
        except (TypeError, ValueError, OverflowError, OSError):
            return ''

    rows = []
    for category, materials in RAW_ROOMS.items():
        line = raw.get(category)
        idle_time = timestamp(idle.get(category))
        line_item = line.get('material') if line else None
        supply = 0.0 if idle_time or line_item in materials else None
        speed = line.get('speed') if line else None
        if (isinstance(speed, (list, tuple)) and len(speed) == 2
                and all(type(part) is int and part > 0 for part in speed)):
            rate = raw_hourly_rate(speed)
        else:
            rate = None
        line_time = timestamp(line.get('observed_at', line.get('started_at'))) if line else idle_time
        for item in materials:
            observation = stock.get(item)
            qty = observation.get('qty') if isinstance(observation, dict) else None
            stock_time = timestamp(observation.get('observed_at')) if type(qty) is int and qty >= 0 else ''
            output = rate if item == line_item else supply
            usage = None if item in unknown_demand else demand[item]
            net = None if output is None or usage is None else round(output - usage, 2)
            if net is None:
                status = 'Unknown'
            elif net > 0:
                status = 'Surplus'
            elif net < 0:
                status = 'Deficit'
            elif output == usage == 0:
                status = 'Idle'
            else:
                status = 'Balanced'
            rows.append({'item': item, 'stock': qty if stock_time else None, 'stock_time': stock_time,
                         'supply': output, 'demand': usage, 'net': net, 'status': status, 'line_time': line_time})
    return rows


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


def record_weekly_orders(state, rows, delivered=None, now=None):
    """Persist scanned weekly orders (accepted first) into prison state for WebUI display."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    delivered_map = dict(delivered or {})
    cleaned = []
    for order in sorted(rows or (), key=lambda o: (not bool(getattr(o, 'accepted', False)), str(getattr(o, 'name', '')))):
        name = str(getattr(order, 'name', '') or '').strip()
        if not name:
            continue
        progress = max(0, int(getattr(order, 'progress', 0) or 0))
        total = max(0, int(getattr(order, 'total', 0) or 0))
        stock = max(0, int(getattr(order, 'stock', 0) or 0))
        accepted = bool(getattr(order, 'accepted', False))
        sent = max(0, int(delivered_map.get(name, 0) or 0))
        if total > 0 and progress >= total:
            status = '已完成'
        elif accepted:
            status = '已接'
        else:
            status = '未接'
        cleaned.append({
            'name': name,
            'progress': progress,
            'total': total,
            'stock': stock,
            'accepted': accepted,
            'delivered': sent,
            'status': status,
        })
    orders = dict(state.get('orders') or {})
    orders['weekly'] = cleaned
    orders['updated_at'] = cur_now
    state['orders'] = orders


def record_daily_orders(state, entries, now=None):
    """Persist scanned daily orders and outcomes into prison state for WebUI display."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    cleaned = []
    for entry in (entries or ()):
        if not isinstance(entry, dict):
            continue
        name = str(entry.get('name') or '').strip()
        if not name:
            continue
        cleaned.append({
            'name': name,
            'amount': max(0, int(entry.get('amount', 0) or 0)),
            'stock': max(0, int(entry.get('stock', 0) or 0)),
            'status': str(entry.get('status') or '待生产'),
        })
    orders = dict(state.get('orders') or {})
    orders['daily'] = cleaned
    orders['updated_at'] = cur_now
    state['orders'] = orders


def cached_order_reserves(state):
    """Protect last seen outstanding orders during pre-delivery overflow clearing."""
    orders = state.get('orders') or {}
    weekly, daily = {}, {}
    for row in orders.get('weekly', ()):
        total, progress = row.get('total'), row.get('progress')
        if row.get('accepted') and type(total) is int and type(progress) is int and total > progress >= 0:
            weekly[row['name']] = weekly.get(row['name'], 0) + total - progress
    for row in orders.get('daily', ()):
        amount = row.get('amount')
        if row.get('status') not in ('已删除', '已交付') and type(amount) is int and amount > 0:
            daily[row['name']] = daily.get(row['name'], 0) + amount
    return weekly, daily


def _pair_list(pair):
    if pair is None or len(pair) < 2:
        return None
    return [max(0, int(pair[0])), max(0, int(pair[1]))]


def record_prison_summary(state, level=None, residents=None, product_warehouse=None, raw_warehouse=None, now=None):
    """Persist latest Reforming Center level, residents, and warehouse capacities."""
    cur_now = time.time() if now is None else float(now)
    state = _normalize_state(state)
    summary = dict(state.get('summary') or {})
    if level is not None:
        summary['level'] = int(level)
    if residents is not None:
        summary['residents'] = _pair_list(residents)
    if product_warehouse is not None:
        summary['product_warehouse'] = _pair_list(product_warehouse)
    if raw_warehouse is not None:
        summary['raw_warehouse'] = _pair_list(raw_warehouse)
    summary['updated_at'] = cur_now
    state['summary'] = summary


def _format_eta(finish_at, now):
    if finish_at <= now:
        return '已完工待领', True
    remain = max(1, int(math.ceil((finish_at - now) / 60.0)))
    clock = datetime.fromtimestamp(finish_at).strftime('%H:%M')
    return f'{clock} (剩{remain}分)', False


def format_prison_status(state, now=None):
    """Format persisted prison state into structured tables and concise Overview lines."""
    cur_now = time.time() if now is None else float(now)
    norm = _normalize_state(dict(state or {}))
    stale_cutoff = cur_now - 7200.0

    timestamps = []
    summary = norm.get('summary') or {}
    if isinstance(summary.get('updated_at'), (int, float)):
        timestamps.append(float(summary['updated_at']))
    orders_box = norm.get('orders') or {}
    if isinstance(orders_box.get('updated_at'), (int, float)):
        timestamps.append(float(orders_box['updated_at']))

    active_workshops = []
    for key, entry in sorted(
        (norm.get('workshops') or {}).items(),
        key=lambda item: (_workshop_base_index(item[0]) if _workshop_base_index(item[0]) is not None else 99, str(item[0])),
    ):
        finish_at = _valid_finish_at(entry)
        if finish_at is None or finish_at <= stale_cutoff:
            continue
        if isinstance(entry.get('started_at'), (int, float)):
            timestamps.append(float(entry['started_at']))
        base_idx = _workshop_base_index(key)
        idx = base_idx if base_idx is not None else -1
        tier = str(entry.get('tier') or 'short')
        eta_text, done = _format_eta(finish_at, cur_now)
        active_workshops.append({
            'index': idx,
            'idx_num': idx + 1 if idx >= 0 else str(key),
            'room': f'{idx + 1}号生产车间' if idx >= 0 else f'{key}号车间',
            'item': str(entry.get('recipe') or '未知'),
            'output': max(0, int(entry.get('output') or 0)),
            'tier_label': TIER_LABELS.get(tier, tier),
            'eta': eta_text,
            'done': done,
        })

    raw_map = dict(RAW_CATEGORY_NAMES)
    raw_order = {cat: pos for pos, (cat, _) in enumerate(RAW_CATEGORY_NAMES)}
    active_raw = []
    for key, entry in sorted(
        (norm.get('raw_workshops') or {}).items(),
        key=lambda item: raw_order.get(str(item[0]), 99),
    ):
        finish_at = _valid_finish_at(entry)
        if finish_at is None or finish_at <= stale_cutoff:
            continue
        if isinstance(entry.get('started_at'), (int, float)):
            timestamps.append(float(entry['started_at']))
        label = raw_map.get(str(key), str(key))
        eta_text, done = _format_eta(finish_at, cur_now)
        raw_speed = entry.get('speed')
        speed = None
        if isinstance(raw_speed, (list, tuple)) and len(raw_speed) >= 2:
            try:
                spd_q, spd_h = int(raw_speed[0]), int(raw_speed[1])
                if spd_h > 0:
                    speed = [max(0, spd_q), spd_h]
            except (TypeError, ValueError):
                speed = None
        output = max(0, int(entry.get('output') or 0))
        produced = max(0, int(entry.get('produced') or 0))
        target = max(0, int(entry.get('target') or 0))
        if target > 0:
            qty_text = f'{produced:,} / {target:,}'
        elif speed:
            qty_text = f'已产 {produced:,}'
        elif output:
            qty_text = f'{output:,}'
        else:
            qty_text = '—'
        speed_label = f'原料 · {speed[0]}/{speed[1]}小时' if speed else '原料 · 1小时/轮'
        active_raw.append({
            'category': str(key),
            'short': label,
            'room': f'{label}原料车间',
            'item': str(entry.get('material') or '未知'),
            'output': output,
            'speed': speed,
            'produced': produced,
            'target': target,
            'speed_label': speed_label,
            'qty_text': qty_text,
            'eta': eta_text,
            'done': done,
        })

    weekly_orders = []
    for entry in (orders_box.get('weekly') or ()):
        if not isinstance(entry, dict) or not entry.get('name'):
            continue
        progress = max(0, int(entry.get('progress', 0) or 0))
        total = max(0, int(entry.get('total', 0) or 0))
        delivered = max(0, int(entry.get('delivered', 0) or 0))
        status = str(entry.get('status') or ('已接' if entry.get('accepted') else '未接'))
        if delivered > 0:
            status = f'{status}（本轮交付{delivered}）'
        weekly_orders.append({
            'name': str(entry['name']),
            'progress': progress,
            'total': total,
            'progress_text': f'{progress}/{total}',
            'stock': max(0, int(entry.get('stock', 0) or 0)),
            'accepted': bool(entry.get('accepted', False)),
            'status': status,
        })

    daily_orders = [
        {
            'name': str(entry['name']),
            'amount': max(0, int(entry.get('amount', 0) or 0)),
            'stock': max(0, int(entry.get('stock', 0) or 0)),
            'status': str(entry.get('status') or '待生产'),
        }
        for entry in (orders_box.get('daily') or ())
        if isinstance(entry, dict) and entry.get('name')
    ]

    meta_parts = []
    if summary.get('level') is not None:
        meta_parts.append(f"Lv{summary['level']}")
    res = summary.get('residents')
    if isinstance(res, list) and len(res) >= 2:
        meta_parts.append(f'入住 {res[0]}/{res[1]}')
    pw = summary.get('product_warehouse')
    if isinstance(pw, list) and len(pw) >= 2:
        meta_parts.append(f'成品仓 {pw[0]}/{pw[1]}')
    rw = summary.get('raw_warehouse')
    if isinstance(rw, list) and len(rw) >= 2:
        meta_parts.append(f'原料仓 {rw[0]}/{rw[1]}')

    overview_lines = []
    hint = recipe_unlock_hint(summary.get('level'), get_owned_recipes(norm))
    if hint:
        meta_parts.append(hint)
        overview_lines.append(hint)
    prod_segments = []
    if active_workshops:
        ws_text = '、'.join(
            f"{w['idx_num']}号 {w['item']}×{w['output']}" if w['output'] else f"{w['idx_num']}号 {w['item']}"
            for w in active_workshops
        )
        prod_segments.append(f'在产：{ws_text}')
    if active_raw:
        raw_parts = []
        for r in active_raw:
            if r['target'] > 0 and r['speed']:
                raw_parts.append(
                    f"{r['short']} {r['item']} {r['produced']}/{r['target']}({r['speed'][0]}/{r['speed'][1]}h)"
                )
            elif r['output']:
                raw_parts.append(f"{r['short']} {r['item']}×{r['output']}")
            else:
                raw_parts.append(f"{r['short']} {r['item']}")
        raw_text = '、'.join(raw_parts)
        prod_segments.append(f'原料：{raw_text}')
    if prod_segments:
        overview_lines.append(' ｜ '.join(prod_segments))

    order_segments = []
    accepted_weekly = [w for w in weekly_orders if w['accepted']]
    if accepted_weekly:
        w_text = '、'.join(f"{w['name']}({w['progress_text']})" for w in accepted_weekly)
        order_segments.append(f'周单 {w_text}')
    daily_active = [d for d in daily_orders if d['status'] != '已删除']
    if daily_active:
        grouped = {}
        for d in daily_active:
            key = (d['name'], d['status'] == '已交付')
            grouped[key] = grouped.get(key, 0) + (d['amount'] or 0)
        d_parts = []
        for (name, is_done), qty in grouped.items():
            label = f'{name}×{qty}' if qty else name
            if is_done:
                label = f'{label}(已交)'
            d_parts.append(label)
        order_segments.append(f"日单 {'、'.join(d_parts)}")
    if order_segments:
        overview_lines.append('订单：' + ' ｜ '.join(order_segments))

    updated_text = datetime.fromtimestamp(max(timestamps)).strftime('%H:%M:%S') if timestamps else ''
    has_data = bool(active_workshops or active_raw or weekly_orders or daily_orders or meta_parts)
    return {
        'has_data': has_data,
        'updated_text': updated_text,
        'meta_line': ' ｜ '.join(meta_parts),
        'active_workshops': active_workshops,
        'active_raw': active_raw,
        'weekly_orders': weekly_orders,
        'daily_orders': daily_orders,
        'overview_lines': overview_lines,
    }
