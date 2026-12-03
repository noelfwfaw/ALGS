"""Config-adaptive market quality evaluation and WebUI status reporting for 雷索纳斯 trading."""

import copy
from datetime import datetime, timedelta
import json
import os
import re

from module.logger import logger
from module.resonance.columba import fetch_prices, load_columba_data, normalize_player_config
from module.resonance.passenger_state import passenger_due
from module.resonance.route import SORT_ALIASES, js_round, recommend_routes
from module.resonance.smart_cycle import (
    build_edge_options, compute_book_weight, format_cycle_short, format_cycle_summary,
    load_smart_state, normalize_reserve_books, solve_optimal_cycle,
)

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
# Keep the same 80/120 full-scale benchmark across single-leg and smart_cycle modes.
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
DAILY_STATE_PATH = os.path.join('config', 'state', 'resonance_daily_state.json')

MARKET_STATUS_PATH = os.path.join('config', 'state', 'resonance_market_status.json')
PROFILE_CACHE_PATH = os.path.join('config', 'state', 'resonance_profile.json')

# Keep identical to MAP_COORDS_05X keys in map_nav.py without importing cv2/assets into WebUI.
MAPPED_CITIES = frozenset((
    '修格里城', '澄明数据中心', '七号自由港', '曼德矿场', '阿妮塔发射中心',
    '云岫桥基地', '铁盟哨站', '阿妮塔战备工厂', '黑月游乐城', '淘金乐园',
    '阿妮塔能源研究所', '荒原站', '栖羽站', '岚心城', '远星大桥',
    '贡露城', '维蒂林场', '塔图站', '海角城', '汇流塔',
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


def _smart_cycle_best_score(price_table, player_config, data, book_weight, max_books, neg_fatigue, spendable_books=None):
    """Solve smart cycle score without cooldown distortion for market index evaluation."""
    cities, edges = build_edge_options(
        price_table, player_config, data, max_books=max_books, neg_fatigue=neg_fatigue, cooled_cities={},
    )
    cycle = solve_optimal_cycle(edges, cities, book_weight=book_weight)
    if cycle is not None and spendable_books is not None and cycle.get('total_restock', 0) > spendable_books:
        cities, edges = build_edge_options(
            price_table, player_config, data, max_books=0, neg_fatigue=neg_fatigue, cooled_cities={},
        )
        cycle = solve_optimal_cycle(edges, cities, book_weight=book_weight)
    return (cycle['score'], cycle) if cycle else (0, None)


def evaluate_market_quality(
    prices, player_config, sort_by, data, manual_cities=None, route_mode='auto', smart_state=None, reserve_books=0,
):
    """Evaluate config-normalized market index in 0..100+ (0=100% parity, 100=80/120 across all modes)."""
    base_prices = build_scaled_prices(data, prices, MARKET_BASE_BUY_V, MARKET_BASE_SELL_V)

    if route_mode == 'smart_cycle':
        state = smart_state if isinstance(smart_state, dict) else {}
        owned = state.get('owned_books')
        reserve = normalize_reserve_books(reserve_books)
        spendable = max(0, int(owned) - reserve) if owned is not None else None
        neg_fatigue = state.get('neg_fatigue')
        book_weight, max_books = compute_book_weight(owned, reserve_books=reserve)
        good_prices = build_scaled_prices(data, prices, SMART_CYCLE_GOOD_BUY_V, SMART_CYCLE_GOOD_SELL_V)
        live_score, live_cycle = _smart_cycle_best_score(
            prices, player_config, data, book_weight, max_books, neg_fatigue, spendable_books=spendable,
        )
        base_score, _ = _smart_cycle_best_score(base_prices, player_config, data, book_weight, max_books, neg_fatigue)
        good_score, _ = _smart_cycle_best_score(good_prices, player_config, data, book_weight, max_books, neg_fatigue)
        if good_score <= base_score:
            return None
        return {
            'index': round((live_score - base_score) / float(good_score - base_score) * 100.0, 1),
            'live': live_score,
            'base': base_score,
            'good': good_score,
            'sort_by': 'smart_cycle',
            'route': format_cycle_short(live_cycle),
            'cycle_detail': format_cycle_summary(live_cycle),
            'book_weight': round(book_weight, 1),
            'owned_books': owned,
            'reserve_books': reserve,
        }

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
    return {
        'index': index,
        'live': live_score,
        'base': base_score,
        'good': good_score,
        'sort_by': sort_key,
        'route': live_route,
    }


def _read_json_dict(path):
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            raw = json.load(f)
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def load_market_status(config_name, path=MARKET_STATUS_PATH):
    """Load latest persisted market check record for `config_name`, or return None."""
    key = str(config_name or 'default')
    record = _read_json_dict(path).get(key)
    return record if isinstance(record, dict) else None


def _write_market_status_payload(payload, path=MARKET_STATUS_PATH):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def save_market_status(config_name, record, path=MARKET_STATUS_PATH):
    """Atomically persist latest market check record under `config_name`."""
    key = str(config_name or 'default')
    payload = _read_json_dict(path)
    prev = payload.get(key)
    entry = dict(record)
    if entry.get('source') == 'task' and entry.get('fatigue') is not None:
        entry['fatigue_snapshot'] = int(entry['fatigue'])
        entry['fatigue_recorded_at'] = entry.get('updated_at') or datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    elif isinstance(prev, dict):
        if 'fatigue_snapshot' in prev and 'fatigue_recorded_at' in prev:
            entry['fatigue_snapshot'] = prev['fatigue_snapshot']
            entry['fatigue_recorded_at'] = prev['fatigue_recorded_at']
    payload[key] = entry
    _write_market_status_payload(payload, path=path)


def record_live_fatigue(config_name, cur_fatigue, path=MARKET_STATUS_PATH, now=None):
    """Persist live in-game fatigue snapshot without touching market evaluation fields."""
    if cur_fatigue is None:
        return
    key = str(config_name or 'default')
    payload = _read_json_dict(path)
    entry = dict(payload.get(key)) if isinstance(payload.get(key), dict) else {}
    current = now if now is not None else datetime.now()
    entry['fatigue'] = int(cur_fatigue)
    entry['fatigue_snapshot'] = int(cur_fatigue)
    entry['fatigue_recorded_at'] = current.strftime('%Y-%m-%d %H:%M:%S')
    payload[key] = entry
    _write_market_status_payload(payload, path=path)


def clear_fatigue_snapshot(config_name, path=MARKET_STATUS_PATH):
    """Invalidate persisted fatigue snapshot after items/drinks reduce fatigue."""
    key = str(config_name or 'default')
    payload = _read_json_dict(path)
    prev = payload.get(key)
    if not isinstance(prev, dict):
        return
    if 'fatigue_snapshot' not in prev and 'fatigue_recorded_at' not in prev:
        return
    entry = dict(prev)
    entry.pop('fatigue_snapshot', None)
    entry.pop('fatigue_recorded_at', None)
    payload[key] = entry
    _write_market_status_payload(payload, path=path)


def estimate_offline_fatigue(config_name, path=MARKET_STATUS_PATH, now=None):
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


def update_market_planned_leg(config_name, planned_leg, cycle_detail=None, route=None, path=MARKET_STATUS_PATH):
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
    return {
        'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'status': status,
        'market_filter': market_filter,
        'threshold': MARKET_FILTER_THRESHOLDS.get(market_filter),
        'index': mq['index'],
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


def _build_webui_player_config(profile, trade_cfg, data):
    """Build normalized player_config from saved ResonanceTrade settings without cv2/assets."""
    raw_excluded = re.split(r'[,，、\s]+', str(trade_cfg.get('ExcludedCities', '武林源') or ''))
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
    status_path=MARKET_STATUS_PATH, profile_path=PROFILE_CACHE_PATH,
):
    """Evaluate live market quality on demand from WebUI and persist status record."""
    if data is None:
        data = load_columba_data()
    if profile is None:
        profile = _read_json_dict(profile_path)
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
    threshold = MARKET_FILTER_THRESHOLDS.get(market_filter)
    if threshold is None:
        status = 'open'
    elif mq['index'] >= threshold:
        status = 'pass'
    else:
        status = 'wait'
    record = build_market_status_record(mq, status, market_filter, source='manual')
    save_market_status(config_name, record, path=status_path)
    return record


def resonance_market_wait_required(config):
    """Return whether ResonanceTrade has to wait for a market check before it boots.

    The cached transport checkpoint is not a permit: the global trade state may
    belong to an earlier run or to another instance, so it never opens the
    gate. The only exception is the user asking for a profile rescan, which
    needs the game running anyway. `MarketFilter` set to "all" means no market
    limit at all, so there is nothing to wait for.
    """
    market_filter = getattr(config, 'ResonanceTrade_MarketFilter', 'all')
    if MARKET_FILTER_THRESHOLDS.get(market_filter) is None:
        return False
    if getattr(config, 'ResonanceTrade_RefreshProfile', False) is True:
        return False
    return True


def rest_area_done_today(path=DAILY_STATE_PATH, now=None):
    """Whether today's rest-area soda quota is already recorded as done.

    Same record `module.resonance.fatigue.mark_rest_area_done()` writes: one
    date key, shifted by the 05:00 reset so a 04:00 visit still belongs to the
    previous game day.
    """
    if not os.path.exists(path):
        return False
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        day = (now or datetime.now()) - timedelta(hours=5)
        return isinstance(data, dict) and data.get('rest_area_date') == day.strftime('%Y-%m-%d')
    except (OSError, ValueError):
        return False


def rest_area_soda_due(est_fatigue, path=DAILY_STATE_PATH):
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
    return not rest_area_done_today(path=path)


def precheck_resonance_market(config, profile_path=PROFILE_CACHE_PATH, status_path=MARKET_STATUS_PATH,
                              daily_state_path=DAILY_STATE_PATH):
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
    profile = _read_json_dict(profile_path)
    if not profile.get('prestige'):
        logger.info('Resonance profile cache is incomplete, estimating the market with the default profile')
    defaults = {
        'ExcludedCities': '武林源', 'BargainPercent': 20, 'RaisePercent': 20,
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

    threshold = MARKET_FILTER_THRESHOLDS[trade_cfg['MarketFilter']]
    if mq['index'] >= threshold:
        record = build_market_status_record(mq, 'pass', trade_cfg['MarketFilter'], fatigue=est_fatigue, source='scheduler')
    elif rest_area_soda_due(est_fatigue, path=daily_state_path):
        # The market is not worth trading, but the daily soda is. Let the task
        # boot: `ResonanceTrade.run()` drinks at the rest area before it looks
        # at the market, so one boot buys the soda and the in-game gate below
        # still refuses the legs. `is_rest_area_done_today()` bounds this to
        # once per 05:00 reset, so it cannot become a boot loop.
        logger.info(
            '行情指数 %.1f < 门槛 %.0f，但今日休息区汽水未喝（推算疲劳 %d >= %d），先启动游戏喝汽水',
            mq['index'], threshold, est_fatigue, REST_AREA_MIN_FATIGUE,
        )
        record = build_market_status_record(
            mq, 'rest', trade_cfg['MarketFilter'], fatigue=est_fatigue, source='scheduler',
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


def format_market_summary(record):
    """Format market status record into concise Chinese badge, overview line, and details."""
    status = record.get('status', 'open')
    index = float(record.get('index', 0.0))
    threshold = record.get('threshold')
    market_filter = record.get('market_filter', 'all')
    metric = SORT_METRIC_LABELS.get(record.get('sort_by'), '参考指标')
    route = record.get('route') or '暂无'
    filter_label = MARKET_FILTER_LABELS.get(market_filter, market_filter)
    thresh_num = int(threshold) if threshold is not None else 0

    if status == 'pass':
        badge = '行情达标，正常跑商'
        color = '#28a745'
        overview = '行情达标｜指数 %.1f ≥ %d（%s）' % (index, thresh_num, route)
    elif status == 'wait':
        badge = '行情不足，等待复查'
        color = '#e67e22'
        overview = '等待好行情｜指数 %.1f < %d（%s）' % (index, thresh_num, route)
    elif status == 'rest':
        badge = '行情不足，先喝汽水'
        color = '#0d6efd'
        overview = '先喝汽水｜指数 %.1f < %d（%s）' % (index, thresh_num, route)
    elif status == 'overflow':
        badge = '防疲劳溢出放行'
        color = '#17a2b8'
        overview = '防溢出放行｜指数 %.1f < %d（%s）' % (index, thresh_num, route)
    else:
        badge = '不限行情（实时监测）'
        color = '#6c757d'
        overview = '行情指数 %.1f（不限，%s）' % (index, route)

    lines = [
        '行情指数：%.1f（当前门槛：%s）' % (index, filter_label),
        '%s：实时 %s ｜ 平价基准 %s ｜ 常规上限 %s' % (
            metric,
            f"{int(record.get('live', 0)):,}",
            f"{int(record.get('base', 0)):,}",
            f"{int(record.get('good', 0)):,}",
        ),
        '当前最优路线：%s' % route,
    ]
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
