"""Config-adaptive market quality evaluation and WebUI status reporting for 雷索纳斯 trading."""

import copy
from datetime import datetime, timedelta
import json
import math
import os
import re

from module.logger import logger
from module.resonance.columba import fetch_prices, load_columba_data, normalize_player_config
from module.resonance.passenger_state import passenger_due
from module.resonance.route import SORT_ALIASES, js_round, recommend_routes
from module.resonance.smart_cycle import (
    HOP_FATIGUE_PENALTY, _prune_edge_frontier, build_edge_options, compute_book_weight, format_cycle_short,
    format_cycle_summary, load_smart_state, normalize_reserve_books, solve_optimal_cycle,
    solve_optimal_cycle_from_pruned,
)
from module.resonance.state_store import UNCHANGED, is_default_path, load_section, update_section
from module.resonance.trade_state import load_trade_state, trade_state_path

MARKET_FILTER_THRESHOLDS = {
    'all': None,
    'normal': 15.0,
    'good': 25.0,
    'great': 40.0,
}
MARKET_FILTER_LABELS = {
    'all': '不限行情',
    'normal': '常态以上 ≥ 15',
    'good': '较好行情 ≥ 25',
    'great': '大行情 ≥ 40',
}
SMART_CYCLE_PERCENTILE_THRESHOLDS = {
    'all': None,
    'normal': 50.0,
    'good': 70.0,
    'great': 85.0,
}
SMART_CYCLE_PERCENTILE_LABELS = {
    'all': '不限行情',
    'normal': '常态以上 ≥ P50',
    'good': '较好行情 ≥ P70',
    'great': '大行情 ≥ P85',
}
SORT_METRIC_LABELS = {
    'profit': '总利润',
    'profit_per_fatigue': '单位疲劳利润',
    'general_profit_index': '综合参考利润',
    'smart_cycle': '智能环路综合评分',
}

MARKET_BASE_BUY_V = 100
MARKET_BASE_SELL_V = 100
MARKET_GOOD_BUY_V = 80
MARKET_GOOD_SELL_V = 120
# Keep 80/120 for individual edge boom prices; smart_cycle benchmarks 1 booming leg + parity rest.
SMART_CYCLE_GOOD_BUY_V = MARKET_GOOD_BUY_V
SMART_CYCLE_GOOD_SELL_V = MARKET_GOOD_SELL_V
MARKET_OVERFLOW_FATIGUE = 60
FATIGUE_RECOVERY_MINUTES_PER_POINT = 6
MARKET_OFFLINE_OVERFLOW_BUFFER = 10
FATIGUE_SNAPSHOT_MAX_AGE_SECONDS = 48 * 3600

# Mirrors `module.resonance.fatigue`. Imported as a copy on purpose: that module
# pulls in `assets`/cv2, and this one is imported by the WebUI to draw the market
# card, which must stay free of the game asset namespaces.
REST_AREA_MIN_FATIGUE = 300
BENTO_MIN_FATIGUE = 180
BENTO_LATE_MIN_FATIGUE = 60
_DEFAULT_DAILY_STATE_PATH = os.path.join('config', 'state', 'resonance_daily_state.json')
DAILY_STATE_PATH = _DEFAULT_DAILY_STATE_PATH

_DEFAULT_MARKET_STATUS_PATH = os.path.join('config', 'state', 'resonance_market_status.json')
_DEFAULT_MARKET_HISTORY_PATH = os.path.join('config', 'state', 'resonance_market_history.json')
MARKET_STATUS_PATH = _DEFAULT_MARKET_STATUS_PATH
MARKET_HISTORY_PATH = _DEFAULT_MARKET_HISTORY_PATH
MARKET_HISTORY_BUCKET_SECONDS = 1800
MARKET_HISTORY_RETENTION_DAYS = 14
MARKET_HISTORY_MIN_SAMPLES = 48
MARKET_SHADOW_WINDOW_SECONDS = 48 * 3600
_DEFAULT_PROFILE_CACHE_PATH = os.path.join('config', 'state', 'resonance_profile.json')
PROFILE_CACHE_PATH = _DEFAULT_PROFILE_CACHE_PATH

# Keep identical to MAP_COORDS_05X keys in map_nav.py without importing cv2/assets into WebUI.
MAPPED_CITIES = frozenset((
    '修格里城', '澄明数据中心', '七号自由港', '曼德矿场', '阿妮塔发射中心',
    '云岫桥基地', '铁盟哨站', '阿妮塔战备工厂', '黑月游乐城', '淘金乐园',
    '阿妮塔能源研究所', '荒原站', '栖羽站', '岚心城', '远星大桥',
    '贡露城', '维蒂林场', '塔图站', '海角城', '汇流塔', '武林源',
))
CITY_ALIASES = {'7号自由港': '七号自由港'}


def _canonical_city(name):
    text = str(name or '').strip()
    return CITY_ALIASES.get(text, text)


def _scale_side(base_map, live_side, variation_pct):
    """Build synthetic side prices at `variation_pct`, falling back to normalized live prices."""
    trend = 'up' if variation_pct >= 100 else 'down'
    scaled = {
        city: {
            'price': js_round(base_p * variation_pct / 100.0),
            'variation': variation_pct,
            'trend': trend,
            'time': 0,
        }
        for city, base_p in (base_map or {}).items()
        if base_p and base_p > 0
    }
    for city, info in (live_side or {}).items():
        if city in scaled:
            continue
        live_p = info.get('price', 0)
        if not live_p:
            continue
        live_v = info.get('variation', 0)
        base_p = (live_p / (live_v / 100.0)) if live_v and live_v > 0 else live_p
        scaled[city] = {
            'price': js_round(base_p * variation_pct / 100.0),
            'variation': variation_pct,
            'trend': trend,
            'time': 0,
        }
    return scaled


def build_scaled_prices(data, live_prices, buy_v, sell_v):
    """Build synthetic market snapshot scaling all goods by `(buy_v%, sell_v%)`."""
    scaled = {}
    for product in data['products']:
        name = product['name']
        live_entry = live_prices.get(name, {})
        entry = {}
        buy_side = _scale_side(product.get('buyPrices'), live_entry.get('buy'), buy_v)
        if buy_side:
            entry['buy'] = buy_side
        sell_side = _scale_side(product.get('sellPrices'), live_entry.get('sell'), sell_v)
        if sell_side:
            entry['sell'] = sell_side
        if entry:
            scaled[name] = entry
    return scaled


def _format_route_label(route):
    if not route:
        return ''
    arrow = '<->' if route.get('go_and_return') else '->'
    return '%s %s %s' % (route['from_city'], arrow, route['to_city'])


def _corridor_best_route(price_table, player_config, sort_key, data, manual_cities=None):
    """Return (score, route_label) for auto global search or manual A<->B corridor."""
    if manual_cities:
        city_a = _canonical_city(manual_cities[0])
        city_b = _canonical_city(manual_cities[1])
        if city_a and city_b and city_a != city_b and city_a in MAPPED_CITIES and city_b in MAPPED_CITIES:
            manual_cfg = copy.deepcopy(player_config)
            manual_cfg['excludedCities'] = [
                c for c in manual_cfg.get('excludedCities', ()) if c not in (city_a, city_b)
            ]
            ab = recommend_routes(
                price_table, player_config=manual_cfg, data=data, sort_by=sort_key,
                go_and_return=False, from_city=city_a, to_city=city_b, limit=1,
            )
            cfg_ba = copy.deepcopy(manual_cfg)
            cfg_ba['bargain'] = dict(cfg_ba['returnBargain'])
            ba = recommend_routes(
                price_table, player_config=cfg_ba, data=data, sort_by=sort_key,
                go_and_return=False, from_city=city_b, to_city=city_a, limit=1,
            )
            best = max(ab + ba, key=lambda r: r[sort_key], default=None)
            return (best[sort_key], _format_route_label(best)) if best else (0, '')

    routes = recommend_routes(
        price_table, player_config=player_config, data=data, sort_by=sort_key, limit=1,
    )
    best = routes[0] if routes else None
    return (best[sort_key], _format_route_label(best)) if best else (0, '')


def _apply_book_budget(cycle, edges, cities, book_weight, spendable_books):
    """Mirror the planner's zero-book retry when the whole cycle exceeds inventory."""
    if not cycle or spendable_books is None or cycle['total_restock'] <= spendable_books:
        return cycle
    zero_book = {pair: [o for o in opts if o['restock'] == 0] for pair, opts in edges.items()}
    return solve_optimal_cycle(zero_book, cities, book_weight=book_weight)


def _smart_cycle_one_leg_boom_score(e_base, e_good, cities, book_weight, c_base, spendable_books):
    """Return optimal cycle score when one booming leg hits 80/120 while all other legs stay at parity."""
    p_base = _prune_edge_frontier(e_base, cities, book_weight, HOP_FATIGUE_PENALTY)
    p_good = _prune_edge_frontier(e_good, cities, book_weight, HOP_FATIGUE_PENALTY)
    n = len(cities)
    c_idx = {city: i for i, city in enumerate(cities)}
    candidates = set()
    if c_base and c_base.get('legs'):
        for leg in c_base['legs']:
            ui, vi = c_idx.get(leg['from_city']), c_idx.get(leg['to_city'])
            if ui is not None and vi is not None and p_good[ui][vi]:
                candidates.add((ui, vi))

    ranked = []
    for i in range(n):
        for j in range(n):
            if i == j or not p_good[i][j]:
                continue
            top_ratio = max((o['eff_profit'] / o['cost'] for o in p_good[i][j] if o['cost'] > 0), default=0.0)
            if top_ratio > 0:
                ranked.append((top_ratio, i, j))
    ranked.sort(reverse=True)
    for _, i, j in ranked[:10]:
        candidates.add((i, j))

    base_score = c_base['score'] if c_base else 0
    best_score = base_score
    for i, j in sorted(candidates):
        saved = p_base[i][j]
        p_base[i][j] = p_good[i][j]
        cand = solve_optimal_cycle_from_pruned(p_base, cities, book_weight=book_weight)
        p_base[i][j] = saved
        if cand and spendable_books is not None and cand['total_restock'] > spendable_books:
            pair = (cities[i], cities[j])
            mixed = e_base.copy()
            mixed[pair] = e_good[pair]
            cand = _apply_book_budget(cand, mixed, cities, book_weight, spendable_books)
        if cand and cand['score'] > best_score:
            best_score = cand['score']

    if best_score > base_score:
        return best_score
    all_good = solve_optimal_cycle_from_pruned(p_good, cities, book_weight=book_weight)
    all_good = _apply_book_budget(all_good, e_good, cities, book_weight, spendable_books)
    return all_good['score'] if all_good else 0


def _compute_percentile(value, samples):
    """Return empirical percentile rank in 0..100 for `value` among `samples`, or None if empty."""
    if not samples:
        return None
    less = sum(1 for x in samples if x < value)
    equal = sum(1 for x in samples if x == value)
    return round((less + 0.5 * equal) / float(len(samples)) * 100.0, 1)


def resolve_market_history_path(status_path=MARKET_STATUS_PATH, history_path=None):
    """Resolve history file path, automatically isolating test runs that pass a temp `status_path`."""
    if history_path:
        return history_path
    if status_path and status_path != MARKET_STATUS_PATH:
        return os.path.join(os.path.dirname(status_path), 'resonance_market_history.json')
    return MARKET_HISTORY_PATH


def _prune_history_buckets(buckets, cutoff_ts):
    clean = {}
    if not isinstance(buckets, dict):
        return clean
    for bucket_id, item in buckets.items():
        if not isinstance(item, dict):
            continue
        ts = item.get('ts')
        val = item.get('excess_pct')
        if isinstance(ts, (int, float)) and ts >= cutoff_ts and isinstance(val, (int, float)):
            clean[str(bucket_id)] = item
    return clean


def _history_samples(buckets, mode):
    metric = 'live' if mode == 'smart_cycle' else 'excess_pct'
    return [item[metric] for item in sorted(buckets.values(), key=lambda item: item['ts'])
            if isinstance(item.get(metric), (int, float))]


def _use_consolidated_path(path, current_default, orig_default):
    return (path is None or is_default_path(path, orig_default)) and is_default_path(current_default, orig_default)


def load_market_history(config_name, route_mode='smart_cycle', path=None, now=None):
    """Load recent cycle efficiencies or single-route premiums for this profile."""
    key = str(config_name or 'default')
    mode_key = str(route_mode or 'auto')
    current = now if now is not None else datetime.now()
    cutoff_ts = current.timestamp() - MARKET_HISTORY_RETENTION_DAYS * 86400
    if _use_consolidated_path(path, MARKET_HISTORY_PATH, _DEFAULT_MARKET_HISTORY_PATH):
        inst = load_section(
            key, 'market_history', {},
            legacy_path=_DEFAULT_MARKET_HISTORY_PATH, legacy_key=key,
        )
    else:
        target = MARKET_HISTORY_PATH if path is None else path
        inst = _read_json_dict(target).get(key)
    if not isinstance(inst, dict):
        return []
    buckets = _prune_history_buckets(inst.get(mode_key), cutoff_ts)
    return _history_samples(buckets, mode_key)


def record_market_history(config_name, route_mode, mq, path=None, now=None, market_filter=None):
    """Update the current half-hour observation and return this mode's recent scores."""
    if not mq or mq.get('excess_pct') is None:
        return []
    key = str(config_name or 'default')
    mode_key = str(route_mode or 'auto')
    current = now if now is not None else datetime.now()
    ts = int(current.timestamp())
    cutoff_ts = ts - MARKET_HISTORY_RETENTION_DAYS * 86400
    bucket_id = str(ts // MARKET_HISTORY_BUCKET_SECONDS)

    def _apply(inst_raw):
        inst = dict(inst_raw) if isinstance(inst_raw, dict) else {}
        buckets = _prune_history_buckets(inst.get(mode_key), cutoff_ts)
        buckets[bucket_id] = {
            'ts': ts,
            'updated_at': current.strftime('%Y-%m-%d %H:%M:%S'),
            'excess_pct': float(mq['excess_pct']),
            'live': int(mq.get('live', 0)),
            'base': int(mq.get('base', 0)),
            'index': float(mq.get('index', 0.0)),
            'route': str(mq.get('route', '')),
        }
        samples = _history_samples(buckets, mode_key)
        shadow = None
        if mode_key == 'smart_cycle' and market_filter is not None:
            rated = attach_market_history_percentile(dict(mq), samples)
            shadow = _observe_short_market_window(rated, buckets, ts, market_filter)
            buckets[bucket_id]['shadow'] = shadow
        inst[mode_key] = buckets
        return inst, (samples, shadow)

    if _use_consolidated_path(path, MARKET_HISTORY_PATH, _DEFAULT_MARKET_HISTORY_PATH):
        samples, shadow = update_section(
            key, 'market_history', _apply, default={},
            legacy_path=_DEFAULT_MARKET_HISTORY_PATH, legacy_key=key,
        )
    else:
        target = MARKET_HISTORY_PATH if path is None else path
        payload = _read_json_dict(target)
        new_inst, (samples, shadow) = _apply(payload.get(key))
        payload[key] = new_inst
        _write_market_status_payload(payload, path=target)
    if shadow is not None:
        mq['shadow'] = shadow
        logger.info('智能环路短窗观察: %s', json.dumps(shadow, ensure_ascii=False))
    return samples


def _observe_short_market_window(mq, buckets, ts, market_filter):
    cutoff = ts - MARKET_SHADOW_WINDOW_SECONDS
    scores = sorted(
        item['live'] for item in buckets.values()
        if cutoff <= item['ts'] <= ts and type(item.get('live')) in (int, float) and math.isfinite(item['live'])
    )
    current_pass, current_threshold = evaluate_market_gate(mq, market_filter)
    fallback = len(scores) < MARKET_HISTORY_MIN_SAMPLES
    p70 = None if fallback else max(1, scores[math.ceil(len(scores) * 0.70) - 1])
    would_pass = current_pass if fallback else mq['live'] >= p70
    return {
        'sample_count': len(scores), 'fallback': fallback, 'p70': p70,
        'threshold': current_threshold if fallback else p70, 'would_pass': would_pass,
        'current_threshold': current_threshold, 'current_would_pass': current_pass,
        'comparison': 'same' if would_pass == current_pass else ('short_only' if would_pass else 'current_only'),
    }


def attach_market_history_percentile(mq, history_samples):
    """Attach empirical percentile and switch mature `smart_cycle` records to percentile gating."""
    if mq is None:
        return None
    samples = [float(x) for x in (history_samples or ())]
    count = len(samples)
    mq['history_count'] = count
    value = mq['live'] if mq.get('sort_by') == 'smart_cycle' else mq.get('excess_pct', 0.0)
    mq['percentile'] = _compute_percentile(value, samples)
    if mq.get('sort_by') == 'smart_cycle':
        mq['eval_mode'] = 'cycle_efficiency'
        samples.sort()
        mq['efficiency_thresholds'] = {
            level: max(1, samples[math.ceil(count * rank / 100) - 1])
            for level, rank in SMART_CYCLE_PERCENTILE_THRESHOLDS.items()
            if rank is not None and count >= MARKET_HISTORY_MIN_SAMPLES
        }
    else:
        mq.setdefault('eval_mode', 'index')
    return mq


def evaluate_market_gate(mq, market_filter):
    """Evaluate pass/wait against percentile (mature smart_cycle) or normalized index threshold."""
    if not mq:
        return True, None
    threshold = MARKET_FILTER_THRESHOLDS.get(market_filter)
    if threshold is None:
        return True, None
    if mq.get('sort_by') == 'smart_cycle':
        target = mq.get('efficiency_thresholds', {}).get(market_filter)
        if target is None:
            target = math.ceil(mq['base'] + (mq['good'] - mq['base']) * threshold / 100)
        return mq['live'] >= target, target
    return float(mq.get('index', 0.0)) >= threshold, threshold


def format_market_gate(mq, threshold):
    if mq.get('eval_mode') == 'cycle_efficiency':
        metric = f"每点折算疲劳预计赚 {mq['live']:,}"
        return metric + (f"，要求 {threshold:,}" if threshold is not None else '，不限行情')
    return '行情指数 %.1f，要求 %.0f' % (mq['index'], threshold) if threshold is not None else '不限行情'


def evaluate_market_quality(
    prices, player_config, sort_by, data, manual_cities=None, route_mode='auto', smart_state=None,
    reserve_books=0, history_samples=None,
):
    """Evaluate config-normalized market index, excess vs parity, and optional percentile rank."""
    base_prices = build_scaled_prices(data, prices, MARKET_BASE_BUY_V, MARKET_BASE_SELL_V)

    if route_mode == 'smart_cycle':
        state = smart_state if isinstance(smart_state, dict) else {}
        owned = state.get('owned_books')
        reserve = normalize_reserve_books(reserve_books)
        spendable = max(0, int(owned) - reserve) if owned is not None else None
        neg_fatigue = state.get('neg_fatigue')
        book_weight, max_books = compute_book_weight(owned, reserve_books=reserve)
        good_prices = build_scaled_prices(data, prices, SMART_CYCLE_GOOD_BUY_V, SMART_CYCLE_GOOD_SELL_V)
        cities, e_live = build_edge_options(
            prices, player_config, data, max_books=max_books, neg_fatigue=neg_fatigue, cooled_cities={},
        )
        live_cycle = _apply_book_budget(
            solve_optimal_cycle(e_live, cities, book_weight=book_weight), e_live, cities, book_weight, spendable,
        )
        live_score = live_cycle['score'] if live_cycle else 0
        _, e_base = build_edge_options(
            base_prices, player_config, data, max_books=max_books, neg_fatigue=neg_fatigue, cooled_cities={},
        )
        _, e_good = build_edge_options(
            good_prices, player_config, data, max_books=max_books, neg_fatigue=neg_fatigue, cooled_cities={},
        )
        base_cycle = solve_optimal_cycle(e_base, cities, book_weight=book_weight)
        base_cycle = _apply_book_budget(base_cycle, e_base, cities, book_weight, spendable)
        base_score = base_cycle['score'] if base_cycle else 0
        good_score = _smart_cycle_one_leg_boom_score(e_base, e_good, cities, book_weight, base_cycle, spendable)
        if good_score <= base_score or base_score <= 0:
            return None
        excess_pct = round((live_score - base_score) / float(base_score) * 100.0, 1)
        mq = {
            'index': round((live_score - base_score) / float(good_score - base_score) * 100.0, 1),
            'excess_pct': excess_pct,
            'live': live_score,
            'base': base_score,
            'good': good_score,
            'sort_by': 'smart_cycle',
            'route': format_cycle_short(live_cycle),
            'cycle_detail': format_cycle_summary(live_cycle),
            'book_weight': round(book_weight, 1),
            'owned_books': owned,
            'reserve_books': reserve,
            'eval_mode': 'cycle_efficiency',
            'history_count': 0,
            'percentile': None,
        }
        if history_samples is not None:
            attach_market_history_percentile(mq, history_samples)
        return mq

    good_prices = build_scaled_prices(data, prices, MARKET_GOOD_BUY_V, MARKET_GOOD_SELL_V)
    sort_key = SORT_ALIASES.get(sort_by, 'general_profit_index')
    live_score, live_route = _corridor_best_route(
        prices, player_config, sort_key, data, manual_cities=manual_cities,
    )
    base_score, _ = _corridor_best_route(base_prices, player_config, sort_key, data, manual_cities=manual_cities)
    good_score, _ = _corridor_best_route(good_prices, player_config, sort_key, data, manual_cities=manual_cities)
    if good_score <= base_score:
        return None
    index = round((live_score - base_score) / float(good_score - base_score) * 100.0, 1)
    excess_pct = round((live_score - base_score) / float(base_score) * 100.0, 1) if base_score > 0 else 0.0
    mq = {
        'index': index,
        'excess_pct': excess_pct,
        'live': live_score,
        'base': base_score,
        'good': good_score,
        'sort_by': sort_key,
        'route': live_route,
        'eval_mode': 'index',
    }
    if history_samples is not None:
        attach_market_history_percentile(mq, history_samples)
    return mq


def _read_json_dict(path):
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            raw = json.load(f)
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def load_market_status(config_name, path=None):
    """Load latest persisted market check record for `config_name`, or return None."""
    key = str(config_name or 'default')
    if _use_consolidated_path(path, MARKET_STATUS_PATH, _DEFAULT_MARKET_STATUS_PATH):
        record = load_section(
            key, 'market_status', None,
            legacy_path=_DEFAULT_MARKET_STATUS_PATH, legacy_key=key,
        )
    else:
        target = MARKET_STATUS_PATH if path is None else path
        record = _read_json_dict(target).get(key)
    return record if isinstance(record, dict) else None


def _write_market_status_payload(payload, path=MARKET_STATUS_PATH):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def save_market_status(config_name, record, path=None):
    """Atomically persist latest market check record under `config_name`."""
    key = str(config_name or 'default')

    def _apply(prev):
        entry = dict(record)
        if entry.get('source') == 'task' and entry.get('fatigue') is not None:
            entry['fatigue_snapshot'] = int(entry['fatigue'])
            entry['fatigue_recorded_at'] = entry.get('updated_at') or datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        elif isinstance(prev, dict):
            if 'fatigue_snapshot' in prev and 'fatigue_recorded_at' in prev:
                entry['fatigue_snapshot'] = prev['fatigue_snapshot']
                entry['fatigue_recorded_at'] = prev['fatigue_recorded_at']
        return entry, None

    if _use_consolidated_path(path, MARKET_STATUS_PATH, _DEFAULT_MARKET_STATUS_PATH):
        update_section(
            key, 'market_status', _apply, default=None,
            legacy_path=_DEFAULT_MARKET_STATUS_PATH, legacy_key=key,
        )
        return
    target = MARKET_STATUS_PATH if path is None else path
    payload = _read_json_dict(target)
    entry, _ = _apply(payload.get(key))
    payload[key] = entry
    _write_market_status_payload(payload, path=target)


def record_live_fatigue(config_name, cur_fatigue, path=None, now=None):
    """Persist live in-game fatigue snapshot without touching market evaluation fields."""
    if cur_fatigue is None:
        return
    key = str(config_name or 'default')
    current = now if now is not None else datetime.now()

    def _apply(prev):
        entry = dict(prev) if isinstance(prev, dict) else {}
        entry['fatigue'] = int(cur_fatigue)
        entry['fatigue_snapshot'] = int(cur_fatigue)
        entry['fatigue_recorded_at'] = current.strftime('%Y-%m-%d %H:%M:%S')
        return entry, None

    if _use_consolidated_path(path, MARKET_STATUS_PATH, _DEFAULT_MARKET_STATUS_PATH):
        update_section(
            key, 'market_status', _apply, default=None,
            legacy_path=_DEFAULT_MARKET_STATUS_PATH, legacy_key=key,
        )
        return
    target = MARKET_STATUS_PATH if path is None else path
    payload = _read_json_dict(target)
    entry, _ = _apply(payload.get(key))
    payload[key] = entry
    _write_market_status_payload(payload, path=target)


def clear_fatigue_snapshot(config_name, path=None):
    """Invalidate persisted fatigue snapshot after items/drinks reduce fatigue."""
    key = str(config_name or 'default')

    def _apply(prev):
        if not isinstance(prev, dict):
            return UNCHANGED, None
        if 'fatigue_snapshot' not in prev and 'fatigue_recorded_at' not in prev:
            return UNCHANGED, None
        entry = dict(prev)
        entry.pop('fatigue_snapshot', None)
        entry.pop('fatigue_recorded_at', None)
        return entry, None

    if _use_consolidated_path(path, MARKET_STATUS_PATH, _DEFAULT_MARKET_STATUS_PATH):
        update_section(
            key, 'market_status', _apply, default=None,
            legacy_path=_DEFAULT_MARKET_STATUS_PATH, legacy_key=key,
        )
        return
    target = MARKET_STATUS_PATH if path is None else path
    payload = _read_json_dict(target)
    entry, _ = _apply(payload.get(key))
    if entry is UNCHANGED:
        return
    payload[key] = entry
    _write_market_status_payload(payload, path=target)


def estimate_offline_fatigue(config_name, path=None, now=None):
    """Estimate current used fatigue from the latest in-game snapshot (6 min recovery per point)."""
    record = load_market_status(config_name, path=path)
    if not record:
        return None
    snap = record.get('fatigue_snapshot')
    ts_str = record.get('fatigue_recorded_at')
    if snap is None or not ts_str:
        if record.get('source') == 'task' and record.get('fatigue') is not None and record.get('updated_at'):
            snap = record['fatigue']
            ts_str = record['updated_at']
        else:
            return None
    try:
        recorded_at = datetime.strptime(str(ts_str), '%Y-%m-%d %H:%M:%S')
    except (TypeError, ValueError):
        return None
    current = now if now is not None else datetime.now()
    elapsed_sec = (current - recorded_at).total_seconds()
    if elapsed_sec < -60 or elapsed_sec > FATIGUE_SNAPSHOT_MAX_AGE_SECONDS:
        return None
    recovered = max(0, int(elapsed_sec // (FATIGUE_RECOVERY_MINUTES_PER_POINT * 60)))
    return max(0, int(snap) - recovered)


def update_market_planned_leg(config_name, planned_leg, cycle_detail=None, route=None, path=None):
    """Update the existing persisted market record with the live planned leg summary."""
    record = load_market_status(config_name, path=path)
    if not record:
        return None
    updated = dict(record)
    updated['planned_leg'] = str(planned_leg or '')
    updated['planned_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    if cycle_detail:
        updated['cycle_detail'] = str(cycle_detail)
    if route:
        updated['route'] = str(route)
    save_market_status(config_name, updated, path=path)
    return updated


def build_market_status_record(mq, status, market_filter, fatigue=None, next_check='', source='task'):
    """Build normalized WebUI-friendly market status snapshot dictionary."""
    eval_mode = mq.get('eval_mode', 'index')
    record = {
        'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'status': status,
        'market_filter': market_filter,
        'threshold': evaluate_market_gate(mq, market_filter)[1],
        'eval_mode': eval_mode,
        'index': mq['index'],
        'excess_pct': mq.get('excess_pct'),
        'percentile': mq.get('percentile'),
        'history_count': mq.get('history_count'),
        'live': mq['live'],
        'base': mq['base'],
        'good': mq['good'],
        'sort_by': mq['sort_by'],
        'route': mq.get('route', ''),
        'cycle_detail': mq.get('cycle_detail', ''),
        'book_weight': mq.get('book_weight'),
        'owned_books': mq.get('owned_books'),
        'reserve_books': mq.get('reserve_books', 0),
        'fatigue': fatigue,
        'next_check': next_check or '',
        'source': source,
    }
    if 'shadow' in mq:
        record['shadow'] = mq['shadow']
    return record


def _build_webui_player_config(profile, trade_cfg, data):
    """Build normalized player_config from saved ResonanceTrade settings without cv2/assets."""
    raw_excluded = re.split(r'[,，、\s]+', str(trade_cfg.get('ExcludedCities', '') or ''))
    excluded = {_canonical_city(name) for name in raw_excluded if _canonical_city(name)}
    for city in data['cities']:
        if city not in MAPPED_CITIES:
            excluded.add(city)

    bargain_pct = int(trade_cfg.get('BargainPercent', 20) or 0)
    raise_pct = int(trade_cfg.get('RaisePercent', 20) or 0)
    return_bargain = bool(trade_cfg.get('ReturnBargain', False))
    bargain_cfg = {
        'bargainPercent': bargain_pct,
        'raisePercent': raise_pct,
        'bargainFatigue': 0,
        'raiseFatigue': 0,
        'disabled': bargain_pct == 0 and raise_pct == 0,
    }
    ret_cfg = (
        dict(bargain_cfg)
        if return_bargain
        else {'bargainPercent': 0, 'raisePercent': 0, 'bargainFatigue': 0, 'raiseFatigue': 0, 'disabled': True}
    )
    raw = {
        'maxLot': int((profile or {}).get('maxLot', 500) or 500),
        'prestige': dict((profile or {}).get('prestige', {})),
        'roles': dict((profile or {}).get('roles', {})),
        'productUnlockStatus': dict((profile or {}).get('productUnlockStatus') or {}),
        'onegraph': {
            'maxRestock': int(trade_cfg.get('RestockBooks', 2) or 0),
            'goAndReturn': bool(trade_cfg.get('RoundTrip', False)),
        },
        'bargain': dict(bargain_cfg),
        'returnBargain': ret_cfg,
        'excludedCities': sorted(excluded),
    }
    return normalize_player_config(raw, data=data)


def refresh_market_status_for_webui(
    config_name, trade_cfg, profile=None, prices=None, data=None,
    status_path=None, profile_path=None, history_path=None,
):
    """Evaluate live market quality on demand from WebUI, record history, and persist status record."""
    if data is None:
        data = load_columba_data()
    if profile is None:
        if _use_consolidated_path(profile_path, PROFILE_CACHE_PATH, _DEFAULT_PROFILE_CACHE_PATH):
            profile = load_section(
                config_name, 'profile', {},
                legacy_path=_DEFAULT_PROFILE_CACHE_PATH,
            )
            if not isinstance(profile, dict):
                profile = {}
        else:
            profile = _read_json_dict(PROFILE_CACHE_PATH if profile_path is None else profile_path)
    cfg = trade_cfg or {}
    player_cfg = _build_webui_player_config(profile, cfg, data)
    sort_by = cfg.get('SortBy', 'profit_per_fatigue')
    market_filter = cfg.get('MarketFilter', 'all')
    route_mode = cfg.get('RouteMode', 'auto')
    manual_cities = None
    if route_mode == 'manual':
        manual_cities = (cfg.get('ManualCityA', ''), cfg.get('ManualCityB', ''))
    smart_state = load_smart_state(config_name) if route_mode == 'smart_cycle' else None
    reserve_books = normalize_reserve_books(cfg.get('RestockReserveBooks', 0))

    live_prices = prices if prices is not None else fetch_prices(ttl=30, force=True, data=data)
    mq = evaluate_market_quality(
        live_prices, player_cfg, sort_by, data,
        manual_cities=manual_cities, route_mode=route_mode, smart_state=smart_state, reserve_books=reserve_books,
    )
    if mq is None:
        return None
    h_path = resolve_market_history_path(status_path=status_path, history_path=history_path)
    samples = record_market_history(config_name, route_mode, mq, path=h_path, market_filter=market_filter)
    attach_market_history_percentile(mq, samples)
    passed, threshold = evaluate_market_gate(mq, market_filter)
    if threshold is None:
        status = 'open'
    elif passed:
        status = 'pass'
    else:
        status = 'wait'
    record = build_market_status_record(mq, status, market_filter, source='manual')
    save_market_status(config_name, record, path=status_path)
    return record


def resonance_market_wait_required(config):
    """Return whether ResonanceTrade has to wait for a market check before it boots.

    This also controls idle handling while waiting for a future run. A profile
    rescan needs the game running, and an unrestricted market has no wait.
    """
    market_filter = getattr(config, 'ResonanceTrade_MarketFilter', 'all')
    if MARKET_FILTER_THRESHOLDS.get(market_filter) is None:
        return False
    if getattr(config, 'ResonanceTrade_RefreshProfile', False) is True:
        return False
    return True


def rest_area_done_today(path=None, now=None, config_name=None):
    """Whether today's rest-area soda quota is already recorded as done.

    Same record `module.resonance.fatigue.mark_rest_area_done()` writes: one
    date key, shifted by the 05:00 reset so a 04:00 visit still belongs to the
    previous game day.
    """
    day = ((now or datetime.now()) - timedelta(hours=5)).strftime('%Y-%m-%d')
    if _use_consolidated_path(path, DAILY_STATE_PATH, _DEFAULT_DAILY_STATE_PATH):
        data = load_section(
            config_name or 'default', 'daily', {},
            legacy_path=_DEFAULT_DAILY_STATE_PATH,
        )
        return isinstance(data, dict) and data.get('rest_area_date') == day
    target = DAILY_STATE_PATH if path is None else path
    if not os.path.exists(target):
        return False
    try:
        with open(target, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return isinstance(data, dict) and data.get('rest_area_date') == day
    except (OSError, ValueError):
        return False


def rest_area_soda_due(est_fatigue, path=None, config_name=None):
    """Whether the daily rest-area soda is worth booting the game for.

    Soda is drunk inside `ResonanceTrade.run()`, *before* the market gate, so a
    boot is all it takes - but the scheduler precheck below skips the boot
    entirely while the market is below the threshold. With a high filter
    (`great` = 40) that can go days: fatigue never drops, and the only fast way
    to drop it is the soda the gate is holding back.

    Args:
        est_fatigue (int): Fatigue estimated from the last in-game snapshot.

    Returns:
        bool: True when there is fatigue to burn and today's quota is untouched.
    """
    if est_fatigue is None or est_fatigue < REST_AREA_MIN_FATIGUE:
        return False
    return not rest_area_done_today(path=path, config_name=config_name)


def bento_slot_key(now=None):
    """Return '<YYYY-MM-DD>:<05|12|18>' key matching the 05:00/12:00/18:00 free bento refreshes."""
    current = now if now is not None else datetime.now()
    day = (current - timedelta(hours=5)).strftime('%Y-%m-%d')
    hour = current.hour
    if 5 <= hour < 12:
        slot = '05'
    elif 12 <= hour < 18:
        slot = '12'
    else:
        slot = '18'
    return '%s:%s' % (day, slot)


def bento_min_fatigue(now=None, soda_pending=False):
    """Return minimum used fatigue required to boot/visit the bento cabinet for the current slot."""
    current = now if now is not None else datetime.now()
    if current.hour >= 18 or current.hour < 5:
        return BENTO_LATE_MIN_FATIGUE
    if soda_pending:
        return REST_AREA_MIN_FATIGUE + BENTO_MIN_FATIGUE
    return BENTO_MIN_FATIGUE


def bento_done_for_slot(path=None, now=None, config_name=None):
    """Whether the current refresh slot's free bento check is already recorded in `DAILY_STATE_PATH`."""
    if _use_consolidated_path(path, DAILY_STATE_PATH, _DEFAULT_DAILY_STATE_PATH):
        data = load_section(
            config_name or 'default', 'daily', {},
            legacy_path=_DEFAULT_DAILY_STATE_PATH,
        )
        return isinstance(data, dict) and data.get('bento_slot') == bento_slot_key(now)
    target = DAILY_STATE_PATH if path is None else path
    if not os.path.exists(target):
        return False
    try:
        with open(target, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return isinstance(data, dict) and data.get('bento_slot') == bento_slot_key(now)
    except (OSError, ValueError):
        return False


def bento_due(est_fatigue, use_rest_area=True, path=None, now=None, config_name=None):
    """Whether the current slot's free bento is worth booting the game for despite a poor market."""
    if est_fatigue is None or bento_done_for_slot(path=path, now=now, config_name=config_name):
        return False
    soda_pending = bool(use_rest_area) and not rest_area_done_today(path=path, now=now, config_name=config_name)
    return est_fatigue >= bento_min_fatigue(now=now, soda_pending=soda_pending)


def precheck_resonance_market(config, profile_path=None, status_path=None,
                              daily_state_path=None, history_path=None):
    """Return the next market check time, or None when trading may boot.

    The cached profile is an estimate, not a permit: a missing or partial
    profile still runs the real market check, with the same defaults the WebUI
    estimates with. Only an unreadable price list or an undecidable index
    defers the trade. When the overflow protection is enabled, fatigue (which
    is only readable in game) may still authorize the leg, so the offline
    precheck never defers it.
    """
    if passenger_due(config) or not resonance_market_wait_required(config):
        return None
    pending = load_trade_state(trade_state_path(config.config_name))
    origin, destination = pending.get('bought_city'), pending.get('target_city')
    if (isinstance(origin, str) and isinstance(destination, str)
            and origin.strip() and destination.strip() and origin != destination):
        logger.info('检测到尚待完成的跑商行程 %s -> %s，先恢复行程和卸货', origin, destination)
        return None
    overflow_protect = bool(getattr(config, 'ResonanceTrade_MarketOverflowProtect', True))
    # Read once: the overflow gate below and the soda decision further down both
    # need it, and it is a plain JSON read.
    est_fatigue = estimate_offline_fatigue(config.config_name, path=status_path)
    if overflow_protect:
        if est_fatigue is None:
            logger.info('防疲劳溢出保护已开启且无近期疲劳快照，交由实时疲劳门控')
            return None
        safe_gate = MARKET_OVERFLOW_FATIGUE + MARKET_OFFLINE_OVERFLOW_BUFFER
        if est_fatigue <= safe_gate:
            logger.info(
                '防疲劳溢出保护：离线推算疲劳 %d <= %d，启动游戏核实实时疲劳',
                est_fatigue, safe_gate,
            )
            return None
    wait_minutes = max(5, int(getattr(config, 'ResonanceTrade_MarketWaitMinutes', 30) or 30))
    if overflow_protect and est_fatigue is not None:
        max_safe_wait = max(5, (est_fatigue - MARKET_OVERFLOW_FATIGUE) * FATIGUE_RECOVERY_MINUTES_PER_POINT)
        wait_minutes = min(wait_minutes, max_safe_wait)
    next_check = (datetime.now() + timedelta(minutes=wait_minutes)).replace(microsecond=0)
    if _use_consolidated_path(profile_path, PROFILE_CACHE_PATH, _DEFAULT_PROFILE_CACHE_PATH):
        profile = load_section(
            config.config_name, 'profile', {},
            legacy_path=_DEFAULT_PROFILE_CACHE_PATH,
        )
        if not isinstance(profile, dict):
            profile = {}
    else:
        profile = _read_json_dict(PROFILE_CACHE_PATH if profile_path is None else profile_path)
    if not profile.get('prestige'):
        logger.info('Resonance profile cache is incomplete, estimating the market with the default profile')
    defaults = {
        'ExcludedCities': '', 'BargainPercent': 20, 'RaisePercent': 20,
        'ReturnBargain': False, 'RestockBooks': 2, 'RestockReserveBooks': 0, 'RoundTrip': False,
        'SortBy': 'profit_per_fatigue', 'MarketFilter': 'all', 'RouteMode': 'auto',
        'ManualCityA': '', 'ManualCityB': '',
    }
    trade_cfg = {
        key: getattr(config, 'ResonanceTrade_' + key, default)
        for key, default in defaults.items()
    }
    try:
        data = load_columba_data()
        player_cfg = _build_webui_player_config(profile, trade_cfg, data)
        route_mode = trade_cfg['RouteMode']
        manual_cities = (
            (trade_cfg['ManualCityA'], trade_cfg['ManualCityB'])
            if route_mode == 'manual' else None
        )
        smart_state = load_smart_state(config.config_name) if route_mode == 'smart_cycle' else None
        reserve_books = normalize_reserve_books(trade_cfg.get('RestockReserveBooks', 0))
        prices = fetch_prices(ttl=180, data=data)
        mq = evaluate_market_quality(
            prices, player_cfg, trade_cfg['SortBy'], data,
            manual_cities=manual_cities, route_mode=route_mode, smart_state=smart_state, reserve_books=reserve_books,
        )
        if mq is None:
            return next_check
    except Exception:
        # Missing HTTP/cache data is an indeterminate market, not a scheduler failure.
        return next_check

    use_rest_area = bool(getattr(config, 'ResonanceTrade_UseRestArea', True))
    use_bento = bool(getattr(config, 'ResonanceTrade_UseBento', False))
    h_path = resolve_market_history_path(status_path=status_path, history_path=history_path)
    samples = record_market_history(config.config_name, route_mode, mq, path=h_path,
                                    market_filter=trade_cfg['MarketFilter'])
    attach_market_history_percentile(mq, samples)
    passed, threshold = evaluate_market_gate(mq, trade_cfg['MarketFilter'])
    logger.info('离线行情预检[%s]：%s', route_mode, format_market_gate(mq, threshold))
    if passed:
        record = build_market_status_record(mq, 'pass', trade_cfg['MarketFilter'], fatigue=est_fatigue, source='scheduler')
    elif use_rest_area and rest_area_soda_due(est_fatigue, path=daily_state_path, config_name=config.config_name):
        # The market is not worth trading, but the daily soda is. Let the task
        # boot: `ResonanceTrade.run()` drinks at the rest area before it looks
        # at the market, so one boot buys the soda and the in-game gate below
        # still refuses the legs. `is_rest_area_done_today()` bounds this to
        # once per 05:00 reset, so it cannot become a boot loop.
        logger.info(
            '行情未达标，但今日休息区汽水未喝（推算疲劳 %d >= %d），先启动游戏喝汽水',
            est_fatigue, REST_AREA_MIN_FATIGUE,
        )
        record = build_market_status_record(
            mq, 'rest', trade_cfg['MarketFilter'], fatigue=est_fatigue, source='scheduler',
        )
        save_market_status(config.config_name, record, path=status_path)
        return None
    elif use_bento and bento_due(est_fatigue, use_rest_area=use_rest_area, path=daily_state_path,
                                 config_name=config.config_name):
        soda_pending = use_rest_area and not rest_area_done_today(path=daily_state_path,
                                                                  config_name=config.config_name)
        min_f = bento_min_fatigue(soda_pending=soda_pending)
        logger.info(
            '行情未达标，但当前时段免费便当未领取（推算疲劳 %d >= %d，时段 %s），先启动游戏吃便当',
            est_fatigue, min_f, bento_slot_key(),
        )
        record = build_market_status_record(
            mq, 'bento', trade_cfg['MarketFilter'], fatigue=est_fatigue, source='scheduler',
        )
        save_market_status(config.config_name, record, path=status_path)
        return None
    else:
        record = build_market_status_record(
            mq, 'wait', trade_cfg['MarketFilter'], fatigue=est_fatigue,
            next_check=next_check.strftime('%Y-%m-%d %H:%M:%S'), source='scheduler',
        )
    save_market_status(config.config_name, record, path=status_path)
    return None if record['status'] == 'pass' else next_check


def _cycle_efficiency_grade(record):
    """Return display-only `(grade, score_tag, filter_label)` for `cycle_efficiency` summaries."""
    live = int(record.get('live', 0) or 0)
    count = int(record.get('history_count') or 0)
    percentile = record.get('percentile')
    index = float(record.get('index', 0.0))
    market_filter = record.get('market_filter', 'all')
    if count >= MARKET_HISTORY_MIN_SAMPLES and percentile is not None:
        pct = float(percentile)
        if live <= 0:
            grade = '偏低行情'
        elif pct >= SMART_CYCLE_PERCENTILE_THRESHOLDS['great']:
            grade = '大行情'
        elif pct >= SMART_CYCLE_PERCENTILE_THRESHOLDS['good']:
            grade = '较好行情'
        elif pct >= SMART_CYCLE_PERCENTILE_THRESHOLDS['normal']:
            grade = '常态行情'
        else:
            grade = '偏低行情'
        score_tag = '%.1f 分位' % pct
        filter_txt = SMART_CYCLE_PERCENTILE_LABELS.get(market_filter, market_filter)
        return grade, score_tag, filter_txt

    if live <= 0 or index < MARKET_FILTER_THRESHOLDS['normal']:
        grade = '偏低行情'
    elif index >= MARKET_FILTER_THRESHOLDS['great']:
        grade = '大行情'
    elif index >= MARKET_FILTER_THRESHOLDS['good']:
        grade = '较好行情'
    else:
        grade = '常态行情'
    score_tag = '%.1f' % index
    filter_txt = MARKET_FILTER_LABELS.get(market_filter, market_filter)
    return grade, score_tag, filter_txt


def format_market_summary(record):
    """Format market status record into concise Chinese badge, overview line, and details."""
    status = record.get('status', 'open')
    index = float(record.get('index', 0.0))
    threshold = record.get('threshold')
    market_filter = record.get('market_filter', 'all')
    eval_mode = record.get('eval_mode', 'index')
    percentile = record.get('percentile')
    history_count = record.get('history_count')
    excess_pct = record.get('excess_pct')
    metric = SORT_METRIC_LABELS.get(record.get('sort_by'), '参考指标')
    route = record.get('route') or '暂无'
    is_pct = (eval_mode == 'percentile' and percentile is not None and market_filter != 'all')
    labels = SMART_CYCLE_PERCENTILE_LABELS if is_pct else MARKET_FILTER_LABELS
    filter_label = labels.get(market_filter, market_filter)
    thresh_num = int(threshold) if threshold is not None else 0
    excess_part = '（%+.1f%%）' % float(excess_pct) if excess_pct is not None else ''

    if is_pct:
        pct_num = float(percentile)
        thresh_tag = 'P%d' % thresh_num
        cmp_op = '≥' if status == 'pass' else '<'
        metric_brief = '近14天 %.1f%% 分位 %s %s' % (pct_num, cmp_op, thresh_tag)
    else:
        cmp_op = '≥' if status == 'pass' else '<'
        metric_brief = '指数 %.1f %s %d' % (index, cmp_op, thresh_num)

    if status == 'pass':
        badge = '行情达标，正常跑商'
        color = '#28a745'
        overview = '行情达标｜%s（%s）' % (metric_brief, route)
    elif status == 'wait':
        badge = '行情不足，等待复查'
        color = '#e67e22'
        overview = '等待好行情｜%s（%s）' % (metric_brief, route)
    elif status == 'rest':
        badge = '行情不足，先喝汽水'
        color = '#0d6efd'
        overview = '先喝汽水｜%s（%s）' % (metric_brief, route)
    elif status == 'bento':
        badge = '行情不足，先吃便当'
        color = '#0d6efd'
        overview = '先吃便当｜%s（%s）' % (metric_brief, route)
    elif status == 'overflow':
        badge = '防疲劳溢出放行'
        color = '#17a2b8'
        overview = '防溢出放行｜%s（%s）' % (metric_brief, route)
    else:
        badge = '不限行情（实时监测）'
        color = '#6c757d'
        if percentile is not None and history_count and history_count >= MARKET_HISTORY_MIN_SAMPLES:
            overview = '近14天 %.1f%% 分位（不限，%s）' % (float(percentile), route)
        else:
            overview = '行情指数 %.1f（不限，%s）' % (index, route)

    if eval_mode == 'percentile' and percentile is not None:
        head_line = '历史分位：%.1f%%（当前门槛：%s ｜ 近14天 %d 时段）' % (
            float(percentile), filter_label, int(history_count or 0),
        )
    elif record.get('sort_by') == 'smart_cycle' and history_count is not None:
        ref_pct = (
            ' · 参考分位 %.0f%%' % float(percentile)
            if percentile is not None and int(history_count) >= 5 else ''
        )
        head_line = '行情指数：%.1f（当前门槛：%s ｜ 历史积累 %d/%d 时段%s）' % (
            index, filter_label, int(history_count), MARKET_HISTORY_MIN_SAMPLES, ref_pct,
        )
    else:
        head_line = '行情指数：%.1f（当前门槛：%s）' % (index, filter_label)

    good_label = '单腿爆发基准' if record.get('sort_by') == 'smart_cycle' else '常规上限'
    lines = [
        head_line,
        '%s：实时 %s ｜ 平价基准 %s%s ｜ %s %s' % (
            metric,
            f"{int(record.get('live', 0)):,}",
            f"{int(record.get('base', 0)):,}",
            excess_part,
            good_label,
            f"{int(record.get('good', 0)):,}",
        ),
        '当前最优路线：%s' % route,
    ]
    if eval_mode == 'cycle_efficiency':
        grade, score_tag, filter_txt = _cycle_efficiency_grade(record)
        metric_brief = format_market_gate(record, threshold)
        score_line = f'行情打分：{score_tag}（{grade} ｜ 当前门槛：{filter_txt}）'
        overview = f'{badge}｜{grade} {score_tag}｜{metric_brief}（{route}）'
        lines = [score_line, metric_brief, '当前最优路线：%s' % route]
        count = int(history_count or 0)
        rank = SMART_CYCLE_PERCENTILE_THRESHOLDS.get(market_filter)
        if count >= MARKET_HISTORY_MIN_SAMPLES:
            if threshold is not None and rank is not None:
                lines.append(
                    f'分位说明：P{rank:.0f} 表示超过近14天 {count} 次采样中 {rank:.0f}% 的时段（只跑前 {100 - rank:.0f}%）；'
                    '四档为 不限 / 常态≥P50(前50%) / 较好≥P70(前30%) / 大行情≥P85(前15%)。'
                )
            else:
                lines.append(
                    f'分位说明：按近14天 {count} 次采样排序，分位越高行情越好（常态≥P50前50% ｜ 较好≥P70前30% ｜ 大行情≥P85前15%）。'
                )
        elif threshold is not None:
            lines.append(f'已记录 {count}/{MARKET_HISTORY_MIN_SAMPLES} 个时段，暂用平价和单段涨价的环路估算门槛。')
        lines.append(f'计算时把进货书折成疲劳，每段另计 {HOP_FATIGUE_PENALTY:g} 点停站成本。')
    if record.get('planned_leg'):
        lines.append('当前执行行程：%s' % record['planned_leg'])
    if record.get('cycle_detail'):
        lines.append('智能环路方案：%s' % record['cycle_detail'])
    if record.get('book_weight') is not None:
        stock_txt = '%d 本' % int(record['owned_books']) if record.get('owned_books') is not None else '待扫描'
        book_line = '进货书库存：%s ｜ 书本权重：%.1f 疲劳/本' % (stock_txt, float(record['book_weight']))
        reserve_num = int(record.get('reserve_books') or 0)
        if reserve_num > 0:
            book_line += ' ｜ 保底 %d 本' % reserve_num
        lines.append(book_line)
    meta = '最近检测：%s' % record.get('updated_at', '')
    if record.get('fatigue') is not None:
        meta += ' ｜ 当前疲劳：%d' % int(record['fatigue'])
    if status == 'wait' and record.get('next_check'):
        meta += ' ｜ 下次复查：%s' % record['next_check']
    lines.append(meta)
    return {
        'badge': badge,
        'color': color,
        'overview_line': overview,
        'detail_lines': lines,
    }
