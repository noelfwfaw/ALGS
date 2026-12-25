"""Scheduled automated caravan trading task for 雷索纳斯 (Resonance Solstice)."""

import copy
from datetime import datetime, timedelta
import re

import numpy as np
from requests import RequestException

from module.exception import GameStuckError, TaskFailed
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.prison import PRISON_CITY, RESIDENTS, ResonancePrison, prison_fraction
from module.resonance.aquarium import maybe_buy_aquarium
from module.resonance.columba import fetch_prices, load_columba_data, normalize_player_config
from module.resonance.fatigue import (
    REST_AREA_MAX_DRINKS, REST_AREA_MIN_FATIGUE, bento_min_fatigue, bento_slot_key,
    compute_fatigue_recovery_minutes, is_bento_done_for_slot, is_rest_area_done_today,
    is_silver_branch_exhausted_today,
    mark_bento_done, mark_rest_area_done, nearest_rest_area_city,
    next_fatigue_refresh_minutes, normalize_fatigue_item_mode, server_day_key,
)
from module.resonance.invest import ResonanceInvest
from module.resonance.island_invest import CAPE_CITY
from module.resonance.map_nav import MAP_COORDS_05X, WILDERNESS_CITY, canonical_city_name, route_passes_wilderness
from module.resonance.market import (
    MARKET_BASE_BUY_V, MARKET_BASE_SELL_V, MARKET_FILTER_THRESHOLDS, MARKET_GOOD_BUY_V, MARKET_GOOD_SELL_V,
    MARKET_OVERFLOW_FATIGUE, attach_market_history_percentile, build_market_status_record, build_scaled_prices,
    clear_fatigue_snapshot, evaluate_market_gate, evaluate_market_quality, format_market_gate,
    load_market_history, record_live_fatigue, record_market_history, save_market_status, update_market_planned_leg,
)
from module.resonance.page import page_main, page_resonance_fatigue, page_resonance_trade_buy
from module.resonance.passenger import ResonancePassenger
from module.resonance.passenger_state import passenger_state
from module.resonance.profile import load_profile, update_profile_unlock_status
from module.resonance.profit_log import parse_sell_profit_text, record_restock_usage, record_trade_profit
from module.resonance.route import SORT_ALIASES, _calc_fatigue, recommend_routes
from module.resonance.shop import filter_names
from module.resonance.smart_cycle import (
    DRIVE_FATIGUE_BUFFER, build_edge_options, compute_book_weight, format_cycle_short, format_cycle_summary,
    leg_atomic_fatigue_budget, load_smart_state, normalize_reserve_books, plan_smart_cycle_leg, plan_smart_endgame_leg,
    record_negotiation_fatigue, record_zero_book_buy, safe_negotiation_budget, update_smart_books,
)
from module.resonance.trade import WULIN_CITY, WULIN_EXCHANGE_RATE
from module.resonance.trade_state import clear_trade_state, load_trade_state, save_trade_state, trade_state_path
from module.resonance.train_formation import FormationCargoBlocked
from module.resonance.wilderness_recycle import ResonanceWildernessRecycle

PROFIT_OCR = Ocr((1050, 534, 1255, 566), lang='cnocr', threshold=128, alphabet='0123456789,+-', name='Sell profit')
ISLAND_FRIEND_CLEAN = 'ResonanceIsland.ResonanceIsland.FriendClean'
PASSENGER_ROUTES = {WULIN_CITY: '岚心城', '岚心城': WULIN_CITY}
LEGACY_PASSENGER_ROUTES = {'岚心城': '汇流塔', CAPE_CITY: '岚心城'}


def passenger_routes_for_config(player_cfg=None):
    """Return active 2-leg passenger routes; fall back to legacy legs when 武林源 is excluded."""
    excluded = set((player_cfg or {}).get('excludedCities', ()))
    return LEGACY_PASSENGER_ROUTES if WULIN_CITY in excluded else PASSENGER_ROUTES


def should_sell_warehouse_at(city, setting, prison_transport_sell='none'):
    """Return True if arrived at a city configured for automatic private-warehouse selling."""
    canon_city = canonical_city_name(city)
    text = str(setting or '').strip()
    if not canon_city or not text:
        return False
    tokens = [tok.strip() for tok in re.split(r'[,，、;；\s]+', text) if tok.strip()]
    if any(tok.lower() in ('all', '全部') for tok in tokens):
        return True
    targets = set()
    for tok in tokens:
        if tok.lower() in ('prison', '监狱', '監獄'):
            if prison_transport_sell == 'cape':
                targets.add('海角城')
            elif prison_transport_sell == 'lanxin':
                targets.add('岚心城')
            else:
                targets.update(('海角城', '岚心城'))
        else:
            canon_tok = canonical_city_name(tok)
            if canon_tok:
                targets.add(canon_tok)
    return canon_city in targets


def _route_restock_books(plan):
    """Return total restock books required by the full planned route from the current leg onward."""
    leg_books = int((plan.get('leg') or {}).get('restock', 0) or 0)
    if leg_books <= 0:
        return 0
    if plan.get('is_smart_cycle'):
        cycle = plan.get('cycle') or {}
        cycle_books = int(cycle.get('total_restock', 0) or 0)
        ring = cycle.get('cities', ())[:-1]
        if plan.get('from_city') in ring:
            return max(leg_books, cycle_books)
        return leg_books + cycle_books
    best = plan.get('best_route') or {}
    if best.get('go_and_return') and not plan.get('is_return') and not plan.get('is_reposition'):
        go_books = int((best.get('go') or {}).get('restock', 0) or 0)
        ret_books = int((best.get('ret') or {}).get('restock', 0) or 0)
        return max(leg_books, go_books + ret_books)
    return leg_books


def build_player_config(profile, config, data):
    """Merge auto-scanned player profile with WebUI trading parameters."""
    raw_excluded = filter_names(getattr(config, 'ResonanceTrade_ExcludedCities', ''))
    excluded = {canonical_city_name(name) for name in raw_excluded if canonical_city_name(name)}
    for city in data['cities']:
        if city not in MAP_COORDS_05X:
            excluded.add(city)

    bargain_pct = int(getattr(config, 'ResonanceTrade_BargainPercent', 20) or 0)
    raise_pct = int(getattr(config, 'ResonanceTrade_RaisePercent', 20) or 0)
    return_bargain = bool(getattr(config, 'ResonanceTrade_ReturnBargain', False))
    bargain_cfg = {
        'bargainPercent': bargain_pct, 'raisePercent': raise_pct,
        'bargainFatigue': 0, 'raiseFatigue': 0, 'disabled': bargain_pct == 0 and raise_pct == 0,
    }
    ret_bargain_cfg = (
        dict(bargain_cfg) if return_bargain
        else {'bargainPercent': 0, 'raisePercent': 0, 'bargainFatigue': 0, 'raiseFatigue': 0, 'disabled': True}
    )
    raw = {
        'maxLot': int(profile.get('maxLot', 500) or 500),
        'prestige': dict(profile.get('prestige', {})), 'roles': dict(profile.get('roles', {})),
        'productUnlockStatus': dict(profile.get('productUnlockStatus') or {}),
        'onegraph': {
            'maxRestock': int(getattr(config, 'ResonanceTrade_RestockBooks', 2) or 0),
            'goAndReturn': bool(getattr(config, 'ResonanceTrade_RoundTrip', False)),
        },
        'bargain': dict(bargain_cfg), 'returnBargain': ret_bargain_cfg, 'excludedCities': sorted(excluded),
    }
    return normalize_player_config(raw, data=data)


def _empty_leg(from_city, to_city, roles, data):
    """Construct an empty repositioning leg when no goods are profitable."""
    return {
        'combinations': [], 'buy_order': [], 'profit': 0, 'restock': 0,
        'fatigue': _calc_fatigue(from_city, to_city, roles, data),
        'profit_per_fatigue': 0, 'general_profit_index': 0, 'used_lot': 0,
    }


def _reposition_leg(from_city, to_city, prices, player_config, data, best_route):
    """Plan a 0-restock repositioning leg from `from_city` to `to_city` without negotiation."""
    repo_leg = _empty_leg(from_city, to_city, player_config['roles'], data)
    if prices:
        repo_cfg = copy.deepcopy(player_config)
        repo_cfg['onegraph']['maxRestock'] = 0
        repo_cfg['onegraph']['goAndReturn'] = False
        repo_cfg['bargain'] = {'bargainPercent': 0, 'raisePercent': 0, 'bargainFatigue': 0, 'raiseFatigue': 0, 'disabled': True}
        repo_cfg['excludedCities'] = [c for c in repo_cfg.get('excludedCities', ()) if c not in (from_city, to_city)]
        repo_routes = recommend_routes(prices, player_config=repo_cfg, data=data, sort_by='profit', go_and_return=False, max_restock=0, from_city=from_city, to_city=to_city, limit=1)
        if repo_routes and repo_routes[0]['profit'] > 0:
            repo_leg = repo_routes[0]['go']
    return {'from_city': from_city, 'to_city': to_city, 'leg': repo_leg, 'is_reposition': True, 'is_return': False, 'best_route': best_route}


def _plan_manual_leg(current_city, city_a, city_b, prices, player_config, data):
    """Plan next profitable leg between two manually chosen cities (or 0-restock reposition to closer)."""
    manual_cfg = copy.deepcopy(player_config)
    manual_cfg['excludedCities'] = [c for c in manual_cfg.get('excludedCities', ()) if c not in (city_a, city_b)]
    roles = manual_cfg.get('roles', {})
    if current_city in (city_a, city_b):
        is_return = current_city == city_b
        src, dst = (city_b, city_a) if is_return else (city_a, city_b)
        cfg = copy.deepcopy(manual_cfg)
        if is_return:
            cfg['bargain'] = dict(cfg['returnBargain'])
        routes = recommend_routes(prices, player_config=cfg, data=data, sort_by='profit', go_and_return=False, from_city=src, to_city=dst, limit=1)
        leg = routes[0]['go'] if routes and routes[0]['profit'] > 0 else _empty_leg(src, dst, roles, data)
        return {'from_city': src, 'to_city': dst, 'leg': leg, 'is_reposition': False, 'is_return': is_return, 'best_route': routes[0] if routes else None}
    entry = min((city_a, city_b), key=lambda c: _calc_fatigue(current_city, c, roles, data))
    return _reposition_leg(current_city, entry, prices, manual_cfg, data, None)


def plan_next_leg(current_city, prices, player_config, sort_by, data, manual_cities=None):
    """Pick optimal leg: manual A<->B shuttle if configured, else global best A->B with 0-restock C->A."""
    if manual_cities:
        city_a, city_b = canonical_city_name(manual_cities[0]), canonical_city_name(manual_cities[1])
        if city_a and city_b and city_a != city_b and city_a in MAP_COORDS_05X and city_b in MAP_COORDS_05X:
            return _plan_manual_leg(current_city, city_a, city_b, prices, player_config, data)

    routes = recommend_routes(prices, player_config=player_config, data=data, sort_by=sort_by, limit=1)
    if not routes:
        return None
    best = routes[0]
    src, dst = best['from_city'], best['to_city']
    if current_city == src:
        return {'from_city': src, 'to_city': dst, 'leg': best['go'], 'is_reposition': False, 'is_return': False, 'best_route': best}
    if best['go_and_return'] and current_city == dst and best['ret'] is not None:
        return {'from_city': dst, 'to_city': src, 'leg': best['ret'], 'is_reposition': False, 'is_return': True, 'best_route': best}
    return _reposition_leg(current_city, src, prices, player_config, data, best)


def read_sell_profit(image):
    """Read staged sell profit (signed int) from the exchange sell panel, or None."""
    if image is None:
        return None
    crop = image[534:566, 1050:1255]
    gray = crop.max(axis=2)
    up = np.repeat(np.repeat(gray, 2, axis=0), 2, axis=1)
    rgb = np.stack((up, up, up), axis=2)
    raw = PROFIT_OCR.ocr([rgb], direct_ocr=True)
    text = str(raw[0] if isinstance(raw, list) and raw else raw or '').strip()
    val = parse_sell_profit_text(text)
    if val is None:
        return None
    if val > 0:
        bright = crop[crop.max(axis=2) > 140].astype(int)
        if len(bright):
            red_mask = (bright[:, 0] - bright[:, 1] > 60) & (bright[:, 0] > 150)
            if int(red_mask.sum()) > len(bright) * 0.4:
                val = -val
    return val


class ResonanceCaravan(ResonanceInvest, ResonanceWildernessRecycle, ResonancePassenger):
    """Scheduled multi-leg trading loop with repositioning and fatigue recovery."""

    def _wilderness_enabled(self):
        return bool(getattr(self.config, 'ResonanceTrade_RecycleAtWilderness', False))

    def _island_invest_enabled(self):
        return bool(getattr(self.config, 'ResonanceTrade_InvestIslandAtCape', False))

    def _invest_island_at_cape(self):
        from module.resonance.island import ResonanceIsland
        return ResonanceIsland(config=self.config, device=self.device).invest_island_once()

    def _garbage_cleaned_today(self, config_name):
        from module.resonance.wilderness_recycle import is_garbage_cleaned_today
        return is_garbage_cleaned_today(config_name)

    def _mark_garbage_cleaned(self, config_name):
        from module.resonance.wilderness_recycle import mark_garbage_cleaned
        mark_garbage_cleaned(config_name)

    def _on_restock_used(self):
        """Persist confirmed restock-book stock before the rest of the leg can fail."""
        restock_owned = getattr(self, '_last_restock_owned', None)
        if restock_owned is None:
            return
        config_name = getattr(self.config, 'config_name', '') or 'default'
        update_smart_books(config_name, restock_owned)
        self._last_restock_owned = None

    def _trade_state_file(self):
        return trade_state_path(getattr(self.config, 'config_name', '') or 'default', allow_legacy=True)

    def _persist_transit_state(self, state):
        save_trade_state(
            state.get('bought_city'), state.get('target_city'),
            negotiate_sell=state.get('negotiate_sell', False), expected_profit=state.get('expected_profit', 0),
            sell_raise_target=state.get('sell_raise_target'), restock_used=state.get('restock_used'),
            via_wilderness=state.get('via_wilderness', False), wilderness_done=state.get('wilderness_done', False),
            path=self._trade_state_file(), leg=state.get('leg'),
        )

    @staticmethod
    def _mark_trade_leg(state, reason, error=None):
        if not state.get('bought_city') or not state.get('target_city'):
            return
        leg = state.setdefault('leg', {})
        reasons = leg.setdefault('reasons', [])
        if reason not in reasons:
            reasons.append(reason)
        if error:
            leg['error'] = error

    def _pending_sell_raise(self, state):
        sell_raise = state.get('sell_raise_target')
        if sell_raise is None and state.get('negotiate_sell'):
            sell_raise = int(getattr(self.config, 'ResonanceTrade_RaisePercent', 20) or 0)
        return int(sell_raise or 0)

    def _checkpoint_empty_leg(self, current_city, plan, state, via_wilderness,
                              negotiate_sell=False, sell_raise_target=None, reason=None):
        """Persist an active transit even when this leg buys no cargo."""
        state.clear()
        state.update({'bought_city': current_city, 'target_city': plan['to_city'], 'expected_profit': 0,
                      'via_wilderness': bool(via_wilderness), 'wilderness_done': False})
        if negotiate_sell:
            state['negotiate_sell'] = True
        if sell_raise_target is not None:
            state['sell_raise_target'] = sell_raise_target
        if reason:
            self._mark_trade_leg(state, reason)
        self._persist_transit_state(state)
        return state

    @staticmethod
    def _leg_drive_fatigue(plan, player_cfg, data, via_wilderness):
        if not via_wilderness:
            return int(plan['leg'].get('fatigue', 0))
        roles = player_cfg.get('roles', {})
        return (_calc_fatigue(plan['from_city'], WILDERNESS_CITY, roles, data)
                + _calc_fatigue(WILDERNESS_CITY, plan['to_city'], roles, data))

    def _recycle_wilderness_once(self, city_verified=False):
        """Verify docked at 荒原站 and execute one recycle pass (up to 2 attempts)."""
        for _ in range(2):
            if not city_verified and self.get_current_city() != WILDERNESS_CITY:
                return False
            city_verified = False
            if self.recycle_wilderness_garbage():
                return True
        return False

    def _clean_island_friends_at_wilderness(self):
        """Run 海岛物语 friend garbage cleaning while docked at 荒原站."""
        from module.resonance.island import ResonanceIsland
        return ResonanceIsland(config=self.config, device=self.device).clean_friend_islands_only()

    def _island_friend_clean_enabled(self):
        """Return True when 海岛物语 has friend garbage cleaning enabled."""
        cross_get = getattr(self.config, 'cross_get', None)
        if callable(cross_get):
            return bool(cross_get(ISLAND_FRIEND_CLEAN, True))
        return bool(getattr(self.config, 'ResonanceIsland_FriendClean', True))

    def _clean_at_wilderness(self, config_name, city_verified=False):
        """Dump at 荒原站, clean ready island friends if enabled, then dump again if needed."""
        if not self._wilderness_enabled():
            return True
        if not self._recycle_wilderness_once(city_verified=city_verified):
            return False
        self._mark_garbage_cleaned(config_name)
        if self._island_friend_clean_enabled():
            cleaned_friends = self._clean_island_friends_at_wilderness()
            if cleaned_friends:
                if not self._recycle_wilderness_once(city_verified=False):
                    return False
            else:
                logger.info('海岛好友本次无可清扫垃圾，跳过荒原站二次回收')
        else:
            logger.info('海岛好友清扫已关闭，跳过前往海岛清扫与荒原站二次回收')
        self._wilderness_dock_cleaned = True
        return True

    def _fail_wilderness_stop(self):
        logger.warning('荒原站垃圾清理未确认，保留待售状态，10 分钟后重试')
        self.ui_goto_main()
        self.config.task_delay(minute=10)
        raise TaskFailed('Resonance wilderness garbage cleanup was not confirmed')

    def _finish_wilderness_stop(self, state, config_name, city_verified=False):
        """Verify arrival, clean if required, and atomically remember that the stop is complete."""
        if not city_verified and self.get_current_city() != WILDERNESS_CITY:
            self._fail_wilderness_stop()
        if not self._clean_at_wilderness(config_name, city_verified=True):
            self._fail_wilderness_stop()
        if not state.get('wilderness_done'):
            state['wilderness_done'] = True
            self._persist_transit_state(state)

    def _verify_transit_arrival(self, destination):
        current_city = self.get_current_city()
        if current_city != destination:
            logger.warning('跑商实际抵达 %s，而非原定 %s，保留待售状态，10 分钟后重试',
                           current_city, destination)
            self.ui_goto_main()
            self.config.task_delay(minute=10)
            raise TaskFailed('Resonance transit arrived at %r instead of %r' % (current_city, destination))
        return current_city

    def _ensure_wilderness_exit_fatigue(self, state, destinations, data, item_mode, use_bento, roles):
        fatigue = self._read_current_fatigue(roles)
        if fatigue is None:
            self._delay_unreadable_fatigue()
            return False
        cur_f, max_f = fatigue
        drive = sum(_calc_fatigue(src, dst, roles, data)
                    for src, dst in zip([WILDERNESS_CITY] + list(destinations), destinations))
        needed = drive + safe_negotiation_budget(self._pending_sell_raise(state)) + DRIVE_FATIGUE_BUFFER
        return self._ensure_fatigue_for_leg(cur_f, max_f, needed, item_mode, use_bento)

    def _travel_transit(self, current_city, state, destinations, use_ramming, config_name,
                        data, item_mode, use_bento, assist_done=False, roles=None):
        """Travel committed waypoints, verifying every extra wilderness-transit arrival."""
        via = bool(state.get('via_wilderness'))
        roles = roles or {}
        arrived_city = current_city
        for index, destination in enumerate(destinations):
            if via and arrived_city == WILDERNESS_CITY:
                if not self._ensure_wilderness_exit_fatigue(
                        state, destinations[index:], data, item_mode, use_bento, roles):
                    return None
            self._wilderness_dock_cleaned = False
            self.travel_to(destination, use_ramming=use_ramming,
                           configure_assist=index == 0 and not assist_done)
            arrived_city = self._verify_transit_arrival(destination) if via else destination
            if via and destination == WILDERNESS_CITY and state.get('target_city') != WILDERNESS_CITY:
                self._finish_wilderness_stop(state, config_name, city_verified=True)
            self._service_prison_stop(arrived_city)
        return arrived_city

    def _sell_and_record_profit(self, current_city, state, raise_target=0):
        """Sell cargo and persist actual (or expected fallback) profit into the 30-day ledger."""
        if current_city == WULIN_CITY:
            sold = self.sell_all(raise_target=raise_target, min_raise_total=300000 // WULIN_EXCHANGE_RATE)
        else:
            sold = self.sell_all(raise_target=raise_target)
        if not sold:
            return False
        raw_profit = read_sell_profit(getattr(self, '_last_sell_image', None))
        profit = raw_profit
        estimated = False
        if raw_profit is not None and current_city == WULIN_CITY:
            profit = int(round(raw_profit * WULIN_EXCHANGE_RATE))
        expected = int(state.get('expected_profit') or 0)
        # 卖出利润 OCR 偶发丢位（如实收 2,250,623 读成 250,623）：当有正向预期利润
        # 且读数正值不足预期的 25%（同时差额 >= 20 万）时，判定疑似丢位，改记预估值
        # 并打 WARNING 保留原始 OCR 读数，防止账本少记数百万。
        if (profit is not None and expected >= 200000 and 0 < profit < expected * 0.25
                and expected - profit >= 200000):
            logger.warning(
                '跑商卖出利润 OCR 疑似丢位 (%+d vs 预计 %+d, %s -> %s)，改用预估值记账',
                profit, expected, state.get('bought_city') or '未知', current_city,
            )
            profit = expected
            estimated = True
        if profit is None and expected:
            profit = expected
            estimated = True
        from_city = state.get('bought_city') or ''
        config_name = getattr(self.config, 'config_name', '') or 'default'
        if profit is not None:
            metadata = {}
            if from_city and state.get('target_city'):
                metadata['leg'] = self._settled_trade_leg(current_city, state)
            record_trade_profit(config_name, profit, from_city=from_city, to_city=current_city, estimated=estimated,
                                restock_used=state.get('restock_used'), **metadata)
            if metadata:
                logger.info('跑商航段结算 %s -> %s 进货书=%s: %s',
                            from_city, current_city, state.get('restock_used'), metadata['leg'])
            tag = ' (预估)' if estimated else ''
            if current_city == WULIN_CITY and not estimated:
                logger.info('跑商卖出利润: %+d 折合铁盟币 (原 %+d 交子, %s -> %s)',
                            profit, raw_profit, from_city or '未知', current_city)
            else:
                logger.info('跑商卖出利润: %+d (%s -> %s%s)', profit, from_city or '未知', current_city, tag)
        elif state.get('restock_used'):
            record_restock_usage(config_name, state['restock_used'], from_city=from_city, to_city=current_city)
        return True

    def _settled_trade_leg(self, current_city, state):
        leg = dict(state.get('leg') or {})
        before = leg.pop('fatigue_before', None)
        target = state['target_city']
        reasons = list(leg.get('reasons', ()))
        if target != current_city and 'diverted_unload' not in reasons:
            reasons.append('diverted_unload')
        leg.update(status='abnormal' if reasons else 'normal', reasons=reasons, planned_to_city=target)
        leg.setdefault('expected_profit', state.get('expected_profit', 0))
        image = getattr(self, '_last_sell_image', None)
        if before and image is not None and not reasons and not state.get('via_wilderness'):
            after = self.observe_trade_fatigue(image)
            # The counter can recover naturally in transit, so this is the observed net increase.
            if after and before[1] == after[1] and after[0] >= before[0]:
                leg.update(fatigue_used=after[0] - before[0], fatigue_source='counter_delta')
        return leg

    def _sell_formation_cargo(self, state):
        """Sell available cargo and check whether the train is still overloaded."""
        city = self.get_current_city()
        at_destination = city == state.get('target_city')
        raise_target = self._pending_sell_raise(state) if at_destination else 0
        sale_state = state if at_destination else dict(state, expected_profit=0)
        sold = self._sell_and_record_profit(city, sale_state, raise_target=raise_target)
        checkpoint_changed = False
        if sold and state.get('target_city'):
            if state.get('restock_used'):
                state['restock_used'] = 0
                checkpoint_changed = True
            if not at_destination:
                self._mark_trade_leg(state, 'diverted_unload')
                checkpoint_changed = True
        if (sold and raise_target > 0 and getattr(self.config, 'ResonanceTrade_RouteMode', 'auto') == 'smart_cycle'
                and getattr(self, '_last_negotiate_fatigue', None)):
            config_name = getattr(self.config, 'config_name', '') or 'default'
            record_negotiation_fatigue(config_name, False, raise_target, self._last_negotiate_fatigue)
            self._last_negotiate_fatigue = None
        totals = self.formation_overview()
        if totals is not None:
            current, capacity = totals[2]
        done = totals is not None and current <= capacity
        if done and state and (current == 0 or (sold and at_destination)):
            if not sold and state.get('restock_used'):
                config_name = getattr(getattr(self, 'config', None), 'config_name', '') or 'default'
                record_restock_usage(config_name, state['restock_used'],
                                     from_city=state.get('bought_city', ''), to_city=city)
            clear_trade_state(self._trade_state_file())
            state.clear()
        elif checkpoint_changed and state.get('bought_city') and state.get('target_city'):
            self._persist_transit_state(state)
        return done

    def _sell_private_warehouse_at(self, current_city, raise_pct=0, max_batches=3):
        """Withdraw private warehouse goods into empty cargo and sell them at `current_city`."""
        setting = getattr(self.config, 'ResonanceTrade_SellWarehouseCities', '')
        cross_get = getattr(self.config, 'cross_get', None)
        prison_sell = cross_get('ResonancePrison.TransportSell', 'none') if callable(cross_get) else 'none'
        if not should_sell_warehouse_at(current_city, setting, prison_transport_sell=prison_sell):
            return False
        any_sold = False
        for _ in range(max_batches):
            if self.withdraw_private_warehouse(city_name=current_city) <= 0:
                break
            if not self._sell_and_record_profit(current_city, {}, raise_target=int(raise_pct)):
                logger.warning('私人仓库取出的货物在 %s 无法卖出，停止继续取货', current_city)
                break
            any_sold = True
        return any_sold

    @staticmethod
    def _estimate_leg_fatigue(leg, bargain_pct, raise_pct, is_reposition, is_return=False, return_bargain=False,
                              drive_fatigue=None):
        """Estimate conservative atomic fatigue needed for buy-neg, driving, and sell-neg."""
        allow_neg = (not is_reposition) and (not is_return or return_bargain) and bool(leg.get('combinations'))
        bp, rp = (bargain_pct, raise_pct) if allow_neg else (0, 0)
        drive = leg.get('fatigue', 0) if drive_fatigue is None else drive_fatigue
        return leg_atomic_fatigue_budget(drive, bp, rp)

    def _schedule_fatigue_wait(self, cur_fatigue, max_fatigue, needed_fatigue):
        """Return to main screen and schedule NextRun based on 6 min/fatigue recovery, capped at next refresh."""
        record_live_fatigue(getattr(getattr(self, 'config', None), 'config_name', '') or 'default', cur_fatigue)
        wait_min = max(6, compute_fatigue_recovery_minutes(cur_fatigue, max_fatigue, needed_fatigue))
        use_bento = bool(getattr(self.config, 'ResonanceTrade_UseBento', True))
        refresh_min, refresh_at = next_fatigue_refresh_minutes(use_bento=use_bento)
        remaining = max(0, max_fatigue - cur_fatigue)
        if wait_min > max(6, refresh_min):
            logger.info(
                '琐呐跑商疲劳不足 (剩余 %d, 本趟预计需要 %d), 原排期 %d 分钟跨过刷新点 %s，改为 %d 分钟后继续',
                remaining, needed_fatigue, wait_min, refresh_at.strftime('%H:%M'), max(6, refresh_min),
            )
            wait_min = max(6, refresh_min)
        else:
            logger.info('琐呐跑商疲劳不足 (剩余 %d, 本趟预计需要 %d), 已排期 %d 分钟后继续', remaining, needed_fatigue, wait_min)
        self.ui_goto_main()
        self.config.task_delay(minute=wait_min)

    def _has_or_recover_fatigue(self, cur_fatigue, max_fatigue, needed_fatigue, item_mode, use_bento):
        """Return True if remaining fatigue suffices or can be recovered via items/bento."""
        if max_fatigue - cur_fatigue >= needed_fatigue:
            return True
        if not (use_bento or item_mode != 'none'):
            return False
        recovered = self.recover_fatigue(
            cur_fatigue, max_fatigue, needed_fatigue, item_mode=item_mode, use_bento=use_bento,
        )
        if use_bento:
            mark_bento_done(config_name=getattr(getattr(self, 'config', None), 'config_name', None))
        return recovered

    def _ensure_fatigue_for_leg(self, cur_fatigue, max_fatigue, needed_fatigue, item_mode, use_bento):
        """Ensure sufficient fatigue to execute the next leg, recovering or delaying if short."""
        if self._has_or_recover_fatigue(cur_fatigue, max_fatigue, needed_fatigue, item_mode, use_bento):
            return True
        self._schedule_fatigue_wait(cur_fatigue, max_fatigue, needed_fatigue)
        return False

    def _read_current_fatigue(self, profile):
        """Read live (cur, max) fatigue from the top bar, retrying briefly before returning None."""
        fatigue = self.read_fatigue()
        if fatigue is not None:
            return fatigue
        self.enter_exchange(page_resonance_trade_buy)
        for attempt in range(3):
            if attempt > 0:
                self.device.screenshot()
            fatigue = self.read_fatigue()
            if fatigue is not None:
                return fatigue
        logger.warning('当前疲劳值 OCR 多次失败，无法确认剩余疲劳')
        return None

    def _delay_unreadable_fatigue(self):
        """Return to main screen and retry later when live fatigue cannot be read."""
        logger.warning('无法读取当前疲劳值，暂不跑商，10 分钟后重试')
        self.ui_goto_main()
        self.config.task_delay(minute=10)

    def _resume_pending_transit(self, current_city, state, use_ramming, item_mode, use_bento, data, player_cfg=None):
        """Continue a persisted transit from its origin or wilderness stop without selling or rebuying."""
        bought = state.get('bought_city')
        target = state.get('target_city')
        if not bought or not target or target == bought or target not in MAP_COORDS_05X:
            return current_city, False
        config_name = getattr(self.config, 'config_name', '') or 'default'
        previous_via = bool(state.get('via_wilderness'))
        via = previous_via or (self._wilderness_enabled() and route_passes_wilderness(bought, target))
        if current_city == bought:
            if via != previous_via:
                state['via_wilderness'] = via
                self._persist_transit_state(state)
            destinations = [WILDERNESS_CITY, target] if via else [target]
        elif current_city == WILDERNESS_CITY and previous_via and target != WILDERNESS_CITY:
            destinations = [target]
            if not state.get('wilderness_done'):
                self._finish_wilderness_stop(state, config_name)
        else:
            return current_city, False

        if current_city == WILDERNESS_CITY and current_city == bought and not getattr(self, '_wilderness_dock_cleaned', False):
            if not self._clean_at_wilderness(config_name):
                self._fail_wilderness_stop()
        enhanced_transit = via or (current_city == WILDERNESS_CITY and previous_via)
        roles = (player_cfg or {}).get('roles', {}) if enhanced_transit else {}
        logger.info('检测到 %s 的未完成行程，沿原终点 %s 继续', bought, target)
        fatigue = self._read_current_fatigue(roles)
        if fatigue is None:
            self._delay_unreadable_fatigue()
            return None, False
        cur_f, max_f = fatigue
        drive = sum(_calc_fatigue(src, dst, roles, data) for src, dst in zip([current_city] + destinations, destinations))
        needed = drive + DRIVE_FATIGUE_BUFFER
        if enhanced_transit:
            needed += safe_negotiation_budget(self._pending_sell_raise(state))
        if not self._ensure_fatigue_for_leg(cur_f, max_f, needed, item_mode, use_bento):
            return None, False
        target = self._travel_transit(current_city, state, destinations, use_ramming, config_name,
                                      data, item_mode, use_bento, roles=roles)
        return target, target is not None

    def _maybe_drink_rest_area(self, current_city, player_cfg, state, use_ramming, assist_done, data):
        """Visit nearest rest area to drink sodas when fatigue >= 300 and daily quota remains."""
        config_name = getattr(getattr(self, 'config', None), 'config_name', None)
        use_silver = getattr(getattr(self, 'config', None), 'ResonanceTrade_UseSilverBranch', False) is True
        silver_open = use_silver and not is_silver_branch_exhausted_today(config_name=config_name)
        if (is_rest_area_done_today(config_name=config_name) and not silver_open) or state.get('bought_city') == current_city:
            return current_city, assist_done
        fatigue = self._read_current_fatigue(player_cfg)
        if fatigue is None:
            return current_city, assist_done
        cur_f, max_f = fatigue
        if cur_f < REST_AREA_MIN_FATIGUE:
            logger.info('当前疲劳 %d 低于 %d，暂不去休息区喝汽水', cur_f, REST_AREA_MIN_FATIGUE)
            return current_city, assist_done

        rest_city, travel_f = nearest_rest_area_city(current_city, player_cfg['roles'], data)
        if rest_city != current_city:
            if max_f - cur_f < travel_f + DRIVE_FATIGUE_BUFFER:
                return current_city, assist_done
            # A rest-area transfer could change which departure station is nearest.
            if ((getattr(self, '_passenger', None) or {}).get('formation')
                    or self._passenger_enabled_today()):
                return current_city, assist_done
            logger.info('当前疲劳 %d >= %d，前往最近休息区 %s 喝汽水', cur_f, REST_AREA_MIN_FATIGUE, rest_city)
            sold = self._sell_and_record_profit(current_city, state, raise_target=0)
            if not sold and state.get('restock_used'):
                config_name = getattr(getattr(self, 'config', None), 'config_name', '') or 'default'
                record_restock_usage(config_name, state['restock_used'],
                                     from_city=state.get('bought_city', ''), to_city=current_city)
            clear_trade_state(self._trade_state_file())
            state.clear()
            self._wilderness_dock_cleaned = False
            self.travel_to(rest_city, use_ramming=use_ramming, configure_assist=not assist_done)
            current_city = rest_city
            assist_done = True
            self._service_prison_stop(current_city)
            maybe_buy_aquarium(self, current_city)

        drink_kwargs = {'max_drinks': REST_AREA_MAX_DRINKS}
        if silver_open:
            drink_kwargs.update(use_silver=True, start_fatigue=(cur_f, max_f))
        drinks, exhausted, _ = self.drink_rest_area_soda(**drink_kwargs)
        if drinks > 0:
            clear_fatigue_snapshot(getattr(getattr(self, 'config', None), 'config_name', '') or 'default')
        if exhausted or drinks >= REST_AREA_MAX_DRINKS:
            mark_rest_area_done(config_name=config_name)
        return current_city, assist_done

    def _maybe_use_bento(self, player_cfg, state, use_rest_area=True):
        """Proactively consume free bento for the current 05/12/18 refresh slot."""
        config_name = getattr(getattr(self, 'config', None), 'config_name', None)
        if is_bento_done_for_slot(config_name=config_name) or state.get('bought_city'):
            return False
        fatigue = self._read_current_fatigue(player_cfg)
        if fatigue is None:
            return False
        cur_f, _max_f = fatigue
        soda_pending = bool(use_rest_area) and not is_rest_area_done_today(config_name=config_name)
        min_f = bento_min_fatigue(soda_pending=soda_pending)
        slot = bento_slot_key()
        if cur_f < min_f:
            logger.info('当前疲劳 %d 低于免费便当阈值 %d（时段 %s），暂不吃便当', cur_f, min_f, slot)
            return False
        logger.info('当前疲劳 %d >= %d（时段 %s），前往便当柜领取免费便当', cur_f, min_f, slot)
        self.ui_ensure(page_resonance_fatigue, skip_first_screenshot=False)
        after = self.use_bento_cabinet()
        self.ui_goto_main()
        profile_key = config_name or 'default'
        if after is not None and after[0] < cur_f:
            clear_fatigue_snapshot(profile_key)
            record_live_fatigue(profile_key, after[0])
            logger.info('免费便当使用完成: 疲劳 %d -> %d/%d（时段 %s）', cur_f, after[0], after[1], slot)
        else:
            logger.info('便当柜当前无可用免费便当（时段 %s），记录已检查', slot)
        mark_bento_done(config_name=config_name)
        return True

    def _restock_reserve_books(self):
        return normalize_reserve_books(getattr(self.config, 'ResonanceTrade_RestockReserveBooks', 0))

    def _check_market_gate(self, prices, player_cfg, sort_by, manual_cities, cur_fatigue,
                           market_filter, overflow_protect, wait_min, data, route_mode='auto'):
        """Evaluate live market quality, persist WebUI status, and gate poor markets."""
        config_name = getattr(self.config, 'config_name', '') or 'default'
        smart_state = load_smart_state(config_name) if route_mode == 'smart_cycle' else None
        mq = evaluate_market_quality(
            prices, player_cfg, sort_by, data, manual_cities=manual_cities,
            route_mode=route_mode, smart_state=smart_state, reserve_books=self._restock_reserve_books(),
        )
        if mq is None:
            return True
        try:
            samples = record_market_history(config_name, route_mode, mq, market_filter=market_filter)
        except OSError as e:
            logger.warning('记录行情历史失败: %s', e)
            samples = []
        attach_market_history_percentile(mq, samples)
        passed, threshold = evaluate_market_gate(mq, market_filter)
        if threshold is None:
            save_market_status(config_name, build_market_status_record(mq, 'open', market_filter, fatigue=cur_fatigue))
            return True
        is_pct = (mq.get('eval_mode') == 'percentile' and mq.get('percentile') is not None)
        is_eff = (mq.get('eval_mode') == 'cycle_efficiency')
        if passed:
            save_market_status(config_name, build_market_status_record(mq, 'pass', market_filter, fatigue=cur_fatigue))
            if is_pct:
                logger.info(
                    '当前历史分位 %.1f%% >= 门槛 P%.0f (超额=%+.1f%%, 实时=%d, 平价基准=%d, 样本=%d)，继续跑商',
                    mq['percentile'], threshold, mq.get('excess_pct') or 0.0,
                    mq['live'], mq['base'], mq.get('history_count') or 0,
                )
            elif is_eff:
                logger.info(
                    '%s (指数=%.1f, 平价基准=%d, 样本=%d)，继续跑商',
                    format_market_gate(mq, threshold), mq['index'], mq['base'], mq.get('history_count') or 0,
                )
            else:
                logger.info('当前行情指数 %.1f >= 门槛 %.0f (实时=%d, 平价基准=%d, 常规上限=%d)，继续跑商', mq['index'], threshold, mq['live'], mq['base'], mq['good'])
            return True
        if overflow_protect and cur_fatigue <= MARKET_OVERFLOW_FATIGUE:
            save_market_status(config_name, build_market_status_record(mq, 'overflow', market_filter, fatigue=cur_fatigue))
            if is_pct:
                logger.info('当前历史分位 %.1f%% < 门槛 P%.0f，但当前疲劳 %d <= %d（防疲劳溢出），放行跑商', mq['percentile'], threshold, cur_fatigue, MARKET_OVERFLOW_FATIGUE)
            elif is_eff:
                logger.info('%s，但当前疲劳 %d <= %d（防疲劳溢出），放行跑商', format_market_gate(mq, threshold), cur_fatigue, MARKET_OVERFLOW_FATIGUE)
            else:
                logger.info('当前行情指数 %.1f < 门槛 %.0f，但当前疲劳 %d <= %d（防疲劳溢出），放行跑商', mq['index'], threshold, cur_fatigue, MARKET_OVERFLOW_FATIGUE)
            return True
        delay_min = max(5, int(wait_min or 30))
        next_check = (datetime.now() + timedelta(minutes=delay_min)).strftime('%Y-%m-%d %H:%M:%S')
        save_market_status(config_name, build_market_status_record(mq, 'wait', market_filter, fatigue=cur_fatigue, next_check=next_check))
        if is_pct:
            logger.info(
                '当前历史分位 %.1f%% < 门槛 P%.0f (超额=%+.1f%%, 实时=%d, 平价基准=%d, 样本=%d)，暂不跑商，%d 分钟后复查',
                mq['percentile'], threshold, mq.get('excess_pct') or 0.0,
                mq['live'], mq['base'], mq.get('history_count') or 0, delay_min,
            )
        elif is_eff:
            logger.info(
                '%s (指数=%.1f, 平价基准=%d, 样本=%d)，暂不跑商，%d 分钟后复查',
                format_market_gate(mq, threshold), mq['index'], mq['base'], mq.get('history_count') or 0, delay_min,
            )
        else:
            logger.info('当前行情指数 %.1f < 门槛 %.0f (实时=%d, 平价基准=%d, 常规上限=%d)，暂不跑商，%d 分钟后复查', mq['index'], threshold, mq['live'], mq['base'], mq['good'], delay_min)
        self.ui_goto_main()
        self.config.task_delay(minute=delay_min)
        return False

    def _plan_leg_for_mode(self, current_city, prices, player_cfg, sort_by, manual_cities, route_mode, config_name, data):
        """Select the next trading leg using smart multi-city cycle, manual shuttle, or auto mode."""
        if route_mode == 'smart_cycle':
            return plan_smart_cycle_leg(
                current_city, prices, player_cfg, data,
                smart_state=load_smart_state(config_name), reserve_books=self._restock_reserve_books(),
            )
        return plan_next_leg(current_city, prices, player_cfg, sort_by, data, manual_cities=manual_cities)

    def _wilderness_stop_for_plan(self, plan, config_name):
        return self._wilderness_enabled() and route_passes_wilderness(plan['from_city'], plan['to_city'])

    def _plan_needed_fatigue(self, plan, player_cfg, data, via_wilderness, bargain_pct, raise_pct, return_bargain):
        drive = self._leg_drive_fatigue(plan, player_cfg, data, via_wilderness)
        if plan.get('is_smart_cycle'):
            direct = int(plan['leg'].get('fatigue', 0))
            atomic = int(plan.get('atomic_fatigue') or leg_atomic_fatigue_budget(
                direct, plan.get('bargain_target', 0), plan.get('raise_target', 0),
            ))
            return atomic if not via_wilderness else drive + max(0, atomic - direct)
        return self._estimate_leg_fatigue(
            plan['leg'], bargain_pct, raise_pct, plan['is_reposition'],
            is_return=plan['is_return'], return_bargain=return_bargain, drive_fatigue=drive,
        )

    def _passenger_enabled_today(self):
        journal = getattr(self, '_passenger', None)
        return bool(journal is not None and getattr(self.config, 'ResonanceTrade_Passenger', False)
                    and not getattr(self, '_passenger_unavailable', False)
                    and journal.get('day') == server_day_key() and journal.get('leg', 0) < 2)

    def _passenger_empty_plan(self, city, player_cfg, data, max_fatigue, prices=None):
        """Pick the closest viable departure, then use the remaining route on leg two."""
        roles = player_cfg.get('roles', {})
        max_cap = max_fatigue - DRIVE_FATIGUE_BUFFER
        config_name = getattr(self.config, 'config_name', '') or 'default'
        first_origin = self._passenger.get('first_origin') if self._passenger['leg'] == 1 else None
        entries = []
        for origin, target in passenger_routes_for_config(player_cfg).items():
            if origin == first_origin:
                continue
            plan = {'from_city': origin, 'to_city': target, 'leg': _empty_leg(origin, target, roles, data),
                    'is_reposition': True, 'is_return': False, 'is_passenger': True}
            via_wilderness = self._wilderness_stop_for_plan(plan, config_name)
            cost = self._leg_drive_fatigue(plan, player_cfg, data, via_wilderness)
            if not (plan['leg']['fatigue'] > 0 and 0 < cost <= max_cap):
                continue
            if city == origin:
                return plan
            transfer = {'from_city': city, 'to_city': origin, 'leg': _empty_leg(city, origin, roles, data)}
            via_wilderness = self._wilderness_stop_for_plan(transfer, config_name)
            cost = self._leg_drive_fatigue(transfer, player_cfg, data, via_wilderness)
            if transfer['leg']['fatigue'] > 0 and 0 < cost <= max_cap:
                entries.append((cost, origin))
        if entries:
            return _reposition_leg(city, min(entries)[1], prices, player_cfg, data, None)
        return None

    def _passenger_reprice(self, plan, prices, player_cfg, data, available, sort_by):
        city, target = plan['from_city'], plan['to_city']
        cfg = copy.deepcopy(player_cfg)
        cfg['maxLot'] = available
        is_passenger = bool(plan.get('is_passenger'))
        upgraded = bool(plan.get('passenger_upgraded'))
        if plan.get('is_reposition') or (is_passenger and not upgraded):
            cfg['bargain'] = dict(cfg['bargain'], disabled=True)
        elif plan.get('is_return'):
            cfg['bargain'] = dict(cfg['returnBargain'])
        max_restock = 0 if (is_passenger and not upgraded) else plan.get('leg', {}).get('restock')
        routes = recommend_routes(prices, player_config=cfg, data=data, sort_by=sort_by, max_restock=max_restock,
                                  go_and_return=False, from_city=city, to_city=target, limit=1) if available > 0 else []
        leg = routes[0]['go'] if routes and routes[0]['profit'] > 0 else _empty_leg(city, target, cfg['roles'], data)
        return {'from_city': city, 'to_city': target, 'leg': leg, 'is_return': plan.get('is_return', False),
                'is_reposition': plan.get('is_reposition', False), 'is_passenger': is_passenger}

    def _plan_passenger_cargo(self, plan, prices, player_cfg, data, available, sort_by, route_mode, config_name,
                              market_filter, bargain_pct, raise_pct, fatigue, via_wilderness):
        """Attach 0-book cargo on a passenger leg, or upgrade to books/negotiation if profitable above threshold."""
        if not prices or available <= 0:
            return plan
        from_city, to_city = plan['from_city'], plan['to_city']
        base_req = dict(plan, is_reposition=True, is_return=False, is_passenger=True)
        free_plan = self._passenger_reprice(base_req, prices, player_cfg, data, available, sort_by)
        free_profit = int(free_plan['leg'].get('profit', 0))
        drive = self._leg_drive_fatigue(free_plan, player_cfg, data, via_wilderness)
        remaining_fatigue = max(0, int(fatigue[1]) - int(fatigue[0]))

        if route_mode == 'smart_cycle':
            smart_state = load_smart_state(config_name)
            reserve = self._restock_reserve_books()
            owned = smart_state.get('owned_books') if isinstance(smart_state, dict) else None
            spendable = max(0, int(owned) - reserve) if owned is not None else None
            book_weight, max_books = compute_book_weight(owned, reserve_books=reserve)
            samples = load_market_history(config_name, route_mode)
            mq = evaluate_market_quality(
                prices, player_cfg, sort_by, data, route_mode='smart_cycle',
                smart_state=smart_state, reserve_books=reserve, history_samples=samples,
            )
            if mq is None:
                return free_plan
            _, threshold = evaluate_market_gate(mq, market_filter)
            target_eff = threshold if threshold is not None else max(1, int(mq.get('base', 0)))
            cfg_avail = copy.deepcopy(player_cfg)
            cfg_avail['maxLot'] = available
            neg_map = smart_state.get('neg_fatigue') if isinstance(smart_state, dict) else None
            _, edges = build_edge_options(
                prices, cfg_avail, data, cities=[from_city, to_city],
                max_books=max_books, neg_fatigue=neg_map, cooled_cities={},
            )
            best_opt = None
            best_surplus = 0.0
            for opt in edges.get((from_city, to_city), ()):
                restock = int(opt.get('restock', 0))
                bp = int(opt.get('bargain_pct', 0))
                rp = int(opt.get('raise_pct', 0))
                if restock == 0 and bp == 0 and rp == 0:
                    continue
                if spendable is not None and restock > spendable:
                    continue
                if int(opt.get('profit', 0)) <= free_profit:
                    continue
                if (drive + safe_negotiation_budget(bp) + safe_negotiation_budget(rp)
                        + DRIVE_FATIGUE_BUFFER > remaining_fatigue):
                    continue
                extra_cost = float(opt.get('neg_fatigue', 0.0)) + float(book_weight) * restock
                if extra_cost <= 0:
                    continue
                surplus = (int(opt['profit']) - free_profit) - float(target_eff) * extra_cost
                if surplus > best_surplus:
                    best_surplus = surplus
                    best_opt = opt
            if best_opt is not None:
                extra_cost = float(best_opt['neg_fatigue']) + float(book_weight) * int(best_opt['restock'])
                marginal_eff = int(round((int(best_opt['profit']) - free_profit) / extra_cost))
                logger.info(
                    '客运段 %s -> %s 投书/议价达标（边际效率 %d >= 门槛 %d，书=%d，砍%d/抬%d，预计利润=%d vs 0书=%d）',
                    from_city, to_city, marginal_eff, int(target_eff), best_opt['restock'],
                    best_opt['bargain_pct'], best_opt['raise_pct'], best_opt['profit'], free_profit,
                )
                return {
                    'from_city': from_city, 'to_city': to_city, 'leg': best_opt['leg'],
                    'is_reposition': False, 'is_return': False, 'is_passenger': True,
                    'passenger_upgraded': True,
                    'bargain_target': best_opt['bargain_pct'], 'raise_target': best_opt['raise_pct'],
                    'expected_neg_fatigue': round(float(best_opt['neg_fatigue']), 1),
                }
            return free_plan

        cfg_avail = copy.deepcopy(player_cfg)
        cfg_avail['maxLot'] = available
        live_routes = recommend_routes(
            prices, player_config=cfg_avail, data=data, sort_by=sort_by,
            go_and_return=False, from_city=from_city, to_city=to_city, limit=1,
        )
        if not live_routes:
            return free_plan
        best_leg = live_routes[0]['go']
        if int(best_leg.get('profit', 0)) <= free_profit:
            return free_plan
        if (drive + safe_negotiation_budget(bargain_pct) + safe_negotiation_budget(raise_pct)
                + DRIVE_FATIGUE_BUFFER > remaining_fatigue):
            return free_plan
        threshold = MARKET_FILTER_THRESHOLDS.get(market_filter)
        if threshold is not None:
            sort_key = SORT_ALIASES.get(sort_by, 'general_profit_index')
            base_prices = build_scaled_prices(data, prices, MARKET_BASE_BUY_V, MARKET_BASE_SELL_V)
            good_prices = build_scaled_prices(data, prices, MARKET_GOOD_BUY_V, MARKET_GOOD_SELL_V)
            base_r = recommend_routes(
                base_prices, player_config=cfg_avail, data=data, sort_by=sort_by,
                go_and_return=False, from_city=from_city, to_city=to_city, limit=1,
            )
            good_r = recommend_routes(
                good_prices, player_config=cfg_avail, data=data, sort_by=sort_by,
                go_and_return=False, from_city=from_city, to_city=to_city, limit=1,
            )
            base_s = base_r[0][sort_key] if base_r else 0
            good_s = good_r[0][sort_key] if good_r else 0
            if good_s <= base_s:
                return free_plan
            leg_index = (live_routes[0][sort_key] - base_s) / float(good_s - base_s) * 100.0
            if leg_index < threshold:
                return free_plan
        logger.info(
            '客运段 %s -> %s 投书/议价达标（书=%d，砍%d/抬%d，预计利润=%d vs 0书=%d）',
            from_city, to_city, best_leg.get('restock', 0), bargain_pct, raise_pct,
            best_leg.get('profit', 0), free_profit,
        )
        return {
            'from_city': from_city, 'to_city': to_city, 'leg': best_leg,
            'is_reposition': False, 'is_return': False, 'is_passenger': True,
            'passenger_upgraded': True,
            'bargain_target': bargain_pct, 'raise_target': raise_pct,
        }

    def _finish_passenger_leg(self, city, trade_state):
        journal = self._passenger
        if city != journal.get('target'):
            raise GameStuckError('Passenger train did not reach the committed destination')
        totals = self.formation_overview()
        if totals is None or totals[1][0]:
            raise GameStuckError('Passenger arrival could not be verified')
        self._advance_passenger_leg(trade_state)

    @staticmethod
    def _clear_passenger_leg(journal):
        for key in ('origin', 'target', 'via', 'ad_done', 'action', 'ready'):
            journal.pop(key, None)

    def _advance_passenger_leg(self, trade_state):
        journal = self._passenger
        origin = journal.get('origin')
        target = journal.get('target')
        if journal['leg'] == 0 and (
                PASSENGER_ROUTES.get(origin) == target or LEGACY_PASSENGER_ROUTES.get(origin) == target):
            journal['first_origin'] = origin
        self._clear_passenger_leg(journal)
        journal['leg'] += 1
        if journal['leg'] >= 2:
            journal.pop('first_origin', None)
        self.save_passenger(journal)
        if journal['leg'] >= 2:
            self.restore_passenger_formation(journal, trade_state)
        self.ui_goto_main()

    def _defer_empty_passenger_leg(self, trade_state):
        journal = self._passenger
        logger.warning('客运第 %s 段未确认载客，保留段数并在本轮改跑货运', journal['leg'] + 1)
        self._passenger_unavailable = True
        self._clear_passenger_leg(journal)
        self.save_passenger(journal)
        self.restore_passenger_formation(journal, trade_state)

    def _prepare_passenger_departure(self, trade_state):
        journal = self._passenger
        recruited = journal.get('ready') or self.recruit_passengers(journal)
        totals = self.formation_overview()
        if totals is None:
            raise GameStuckError('Passenger train load could not be verified before departure')
        if not totals[1][0]:
            self._defer_empty_passenger_leg(trade_state)
        elif not recruited:
            logger.warning('揽客未完成且车上还有乘客，保留当前客运断点，30 分钟后重试')
            self.config.task_delay(minute=30)
        elif not journal.get('ready'):
            journal['ready'] = True
            self.save_passenger(journal)
        self.ui_goto_main()
        return bool(totals[1][0] and recruited)

    def _buy_recovered_passenger_cargo(self, origin, target, via, trade_state, data, player_cfg,
                                       sort_by, bargain_pct, raise_pct, route_mode, market_filter):
        """When passenger recruitment crashed before cargo buy at `origin`, buy planned cargo before departure."""
        if not player_cfg or not data:
            return False
        try:
            prices = fetch_prices(ttl=180, data=data)
        except (RequestException, ValueError):
            logger.warning('客运恢复买货时行情不可用，按空货发车')
            return False
        if not prices:
            return False
        totals = self.formation_overview()
        self.ui_goto_main()
        cargo = totals[2] if totals and len(totals) > 2 else None
        available = max(0, cargo[1] - cargo[0]) if cargo else int(player_cfg.get('maxLot') or 0)
        if available <= 0:
            return False
        fatigue = self._read_current_fatigue(player_cfg)
        if fatigue is None:
            return False
        config_name = getattr(self.config, 'config_name', '') or 'default'
        base_plan = {
            'from_city': origin, 'to_city': target,
            'leg': {'combinations': [], 'restock': 0, 'fatigue': 0, 'profit': 0},
            'is_reposition': True, 'is_return': False, 'is_passenger': True,
        }
        plan = self._plan_passenger_cargo(
            base_plan, prices, player_cfg, data, available, sort_by, route_mode, config_name,
            market_filter, bargain_pct, raise_pct, fatigue, via,
        )
        if not plan['leg'].get('combinations'):
            return False
        buy_bargain, next_negotiate_sell, next_sell_raise = self._log_planned_leg(
            plan, bargain_pct, raise_pct, False,
        )
        sell_r = next_sell_raise if next_sell_raise is not None else (raise_pct if next_negotiate_sell else 0)
        drive = self._leg_drive_fatigue(plan, player_cfg, data, via)
        buy_reserve = drive + safe_negotiation_budget(sell_r) + DRIVE_FATIGUE_BUFFER
        self._last_buy_fatigue = None
        city_products = [p['name'] for p in (data or {}).get('products_by_city', {}).get(origin, ())]
        bought = self.buy_plan(
            plan['leg'], restock_books=plan['leg']['restock'], bargain_target=buy_bargain,
            reserve_fatigue=buy_reserve, reserve_books=self._restock_reserve_books(),
            route_restock_books=_route_restock_books(plan), measure_fatigue=True,
            city_products=city_products, check_locked_targets=(origin == WULIN_CITY),
        )
        if getattr(self, '_last_restock_owned', None) is not None:
            self._on_restock_used()
        if bought:
            self._finish_bought_leg(origin, plan, trade_state, buy_bargain, next_negotiate_sell, sell_r,
                                    route_mode, config_name, via_wilderness=via)
            return True
        return False

    def _resume_passenger_leg(self, city, trade_state, use_ramming, item_mode, use_bento, data, roles,
                              player_cfg=None, buy_opts=None):
        journal = self._passenger
        target, origin = journal.get('target'), journal.get('origin')
        if not target:
            return city, False
        if city == target:
            if journal.get('ready'):
                self._finish_passenger_leg(city, trade_state)
            else:
                totals = self.formation_overview()
                if totals is None or totals[1][0] or journal.get('action'):
                    raise GameStuckError('Passenger arrival has an unfinished recruitment checkpoint')
                self._defer_empty_passenger_leg(trade_state)
                self.ui_goto_main()
            return city, False
        via = journal.get('via', False)
        if city != origin and not (via and city == WILDERNESS_CITY):
            raise GameStuckError('Passenger train is at an unexpected station')
        if trade_state.get('target_city', target) != target or trade_state.get('bought_city', origin) != origin:
            raise GameStuckError('Passenger and freight destinations disagree')
        if target not in (PASSENGER_ROUTES.get(origin), LEGACY_PASSENGER_ROUTES.get(origin)):
            totals = self.formation_overview()
            if totals is None:
                raise GameStuckError('Passenger train load could not be verified before recovery')
            if totals[1][0]:
                logger.warning('旧客运断点 %s -> %s 在 %s 仍有乘客，需先在游戏内处理乘客后重试',
                               origin, target, city)
                self.ui_goto_main()
                self.config.task_delay(minute=30)
                raise TaskFailed('Passengers remain aboard on an unsupported legacy route')
            self._clear_passenger_leg(journal)
            self.save_passenger(journal)
            self.restore_passenger_formation(journal, trade_state)
            return city, False
        if not journal.get('ready') and city != origin:
            raise GameStuckError('Passenger recruitment was interrupted away from its origin')
        if not self._prepare_passenger_departure(trade_state):
            return (None if journal.get('target') else city), False
        if not trade_state and city == origin and buy_opts is not None:
            sort_by, bargain_pct, raise_pct, route_mode, market_filter = buy_opts
            self._buy_recovered_passenger_cargo(
                origin, target, via, trade_state, data, player_cfg,
                sort_by, bargain_pct, raise_pct, route_mode, market_filter,
            )
        if not trade_state:
            trade_state.update(bought_city=origin, target_city=target, via_wilderness=via, wilderness_done=False)
            self._persist_transit_state(trade_state)
        city, drove = self._resume_pending_transit(
            city, trade_state, use_ramming, item_mode, use_bento, data, player_cfg={'roles': roles})
        if city is not None:
            self._finish_passenger_leg(self._verify_transit_arrival(target), trade_state)
        return city, drove

    def _service_prison_stop(self, city):
        cross_get = getattr(getattr(self, 'config', None), 'cross_get', None)
        if not callable(cross_get):
            return
        option = 'Admit' if city == PRISON_CITY else 'TransportPrisoners'
        if cross_get('ResonancePrison.ResonancePrison.' + option, False) is not True or self.get_current_city() != city:
            return
        prison = ResonancePrison(self.config, device=self.device)
        if city != PRISON_CITY:
            prison.load_prison_ledger()
            if prison.prisoner_transfer_on_cooldown(city):
                return
        try:
            if not prison.goto_prison():
                logger.info('跑商停靠 %s 未进入整顿中心，跳过囚犯处理', city)
                return
            residents = prison_fraction(RESIDENTS.ocr(self.device.image))
            if residents is None or residents[0] >= residents[1]:
                logger.info('跑商停靠 %s 跳过囚犯处理，入住人数 %s', city, residents or '未识别')
                return
            if city == PRISON_CITY:
                prison.admit_local_prisoners(residents)
            elif prison.open_transfer_center():
                _, idle_fleet = prison.read_transfer_routes()
                screen = idle_fleet and cross_get('ResonancePrison.ResonancePrison.PrisonerFilter', 'none') == 'blue'
                prison.service_prisoner_transfer(
                    city, residents, idle_fleet, screen=screen, transport=True, retry_minutes=None,
                )
            else:
                logger.warning('跑商停靠 %s 未能打开转运中心', city)
        except TaskFailed as exc:
            logger.warning('跑商顺路处理囚犯提前结束：%s', exc)
        finally:
            prison.ui_goto_main()

    def _should_yield_to_prison(self):
        """Return True when empty non-passenger caravan should yield to due ResonancePrison."""
        passenger = getattr(self, '_passenger', None) or {}
        if passenger.get('target') or passenger.get('formation'):
            return False
        cross_get = getattr(getattr(self, 'config', None), 'cross_get', None)
        if not callable(cross_get) or not cross_get('ResonancePrison.Scheduler.Enable', False):
            return False
        next_run = cross_get('ResonancePrison.Scheduler.NextRun', None)
        if isinstance(next_run, datetime):
            due = next_run
        elif isinstance(next_run, str) and next_run.strip():
            try:
                due = datetime.strptime(next_run.strip()[:19], '%Y-%m-%d %H:%M:%S')
            except ValueError:
                return False
        else:
            return False
        return due <= datetime.now()

    def _execute_one_leg(self, current_city, prices, player_cfg, state, opts):
        """Sell arrived cargo, plan next leg, buy if needed, and travel to next city."""
        (sort_by, bargain_pct, raise_pct, return_bargain, use_ramming, item_mode,
         use_bento, use_rest_area, auto_invest, invest_state, route_mode, manual_cities, assist_done,
         market_opts, data) = opts
        market_filter, overflow_protect, wait_min = market_opts
        config_name = getattr(self.config, 'config_name', '') or 'default'

        pending_target = state.get('target_city')
        if pending_target and current_city not in (state.get('bought_city'), pending_target):
            logger.warning('待售行程停留在非终点 %s，保留货物并停止本次跑商', current_city)
            self.ui_goto_main()
            self.config.task_delay(minute=10)
            raise TaskFailed('Resonance pending trade transit stopped at an unexpected city')
        if current_city == WILDERNESS_CITY and not getattr(self, '_wilderness_dock_cleaned', False) and not self._clean_at_wilderness(config_name):
            self._fail_wilderness_stop()
        sold = False
        can_sell = state.get('bought_city') != current_city
        if can_sell:
            sell_raise = state.get('sell_raise_target')
            if sell_raise is None:
                sell_raise = raise_pct if state.get('negotiate_sell', False) else 0
            sold = self._sell_and_record_profit(current_city, state, raise_target=int(sell_raise))
            if not sold and state.get('restock_used'):
                record_restock_usage(config_name, state['restock_used'],
                                     from_city=state.get('bought_city', ''), to_city=current_city)
            if route_mode == 'smart_cycle' and sold and int(sell_raise) > 0 and getattr(self, '_last_negotiate_fatigue', None):
                record_negotiation_fatigue(config_name, False, int(sell_raise), self._last_negotiate_fatigue)
                self._last_negotiate_fatigue = None
            clear_trade_state(self._trade_state_file())
            state.clear()
            if self._sell_private_warehouse_at(current_city, raise_pct=raise_pct):
                sold = True
        maybe_buy_aquarium(self, current_city)
        if can_sell:
            if use_rest_area:
                current_city, assist_done = self._maybe_drink_rest_area(
                    current_city, player_cfg, state, use_ramming, assist_done, data)
            if use_bento:
                self._maybe_use_bento(player_cfg, state, use_rest_area=use_rest_area)
        if not state and (sold or getattr(self, '_yield_check_ready', False)):
            from module.webui.emulator_queue import should_yield_emulator
            if should_yield_emulator(config_name):
                logger.info('串行调度：有其他实例等待模拟器，本腿卸货完成后礼貌让出')
                self.config._serial_yielded = True
                self.ui_goto_main()
                self.config.task_delay(minute=1)
                return None, assist_done
            if self._should_yield_to_prison():
                logger.info('整顿中心排期已到，本腿卸货完成后礼貌让出')
                self.ui_goto_main()
                self.config.task_delay(minute=0)
                return None, assist_done
        if current_city != CAPE_CITY:
            self._cape_island_invested = False
        if auto_invest and invest_state.get('city') != current_city and state.get('bought_city') != current_city:
            self.invest_current_city()
            invest_state['city'] = current_city
        if (current_city == CAPE_CITY and self._island_invest_enabled()
                and not getattr(self, '_cape_island_invested', False)
                and state.get('bought_city') != current_city):
            self._invest_island_at_cape()
            self._cape_island_invested = True
        fatigue = self._read_current_fatigue(player_cfg)
        if fatigue is None:
            self._delay_unreadable_fatigue()
            return None, assist_done
        passenger = not state and self._passenger_enabled_today()
        passenger_transfer = False
        allow_empty = bool(getattr(self.config, 'ResonanceTrade_PassengerAllowEmpty', True))
        market_open = None
        plan = None
        via_wilderness = False
        if passenger:
            if not allow_empty:
                market_open = state.get('bought_city') == current_city or (prices is not None and self._check_market_gate(
                    prices, player_cfg, sort_by, manual_cities, fatigue[0], market_filter, overflow_protect, wait_min,
                    data, route_mode=route_mode))
                if not market_open:
                    if prices is None:
                        self.config.task_delay(minute=wait_min)
                    return None, assist_done
            plan = self._passenger_empty_plan(current_city, player_cfg, data, fatigue[1], prices)
            if plan is None:
                logger.warning('当前疲劳上限或地图数据无法支持预定客运或接驳，30 分钟后重试')
                self.ui_goto_main()
                self.config.task_delay(minute=30)
                return None, assist_done
            via_wilderness = self._wilderness_stop_for_plan(plan, config_name)
            needed = self._plan_needed_fatigue(
                plan, player_cfg, data, via_wilderness, bargain_pct, raise_pct, return_bargain,
            )
            if not self._has_or_recover_fatigue(fatigue[0], fatigue[1], needed, item_mode, use_bento):
                self._schedule_fatigue_wait(fatigue[0], fatigue[1], needed)
                return None, assist_done
            if fatigue[0] + needed > fatigue[1]:
                fatigue = self._read_current_fatigue(player_cfg) or fatigue
            passenger = plan.get('is_passenger', False)
            passenger_transfer = not passenger
            if passenger_transfer and self._passenger.get('formation'):
                self.restore_passenger_formation(self._passenger, state)

        if passenger:
            cargo = self.mount_passenger_formation(self._passenger, state)
            if cargo is not None:
                available = max(0, cargo[1] - cargo[0])
                plan = self._plan_passenger_cargo(
                    plan, prices, player_cfg, data, available, sort_by, route_mode, config_name,
                    market_filter, bargain_pct, raise_pct, fatigue, via_wilderness,
                )
                self._passenger.update(origin=current_city, target=plan['to_city'], via=via_wilderness)
                self.save_passenger(self._passenger)
                passenger = self._prepare_passenger_departure(state)
                if not passenger:
                    if self._passenger.get('target'):
                        return None, assist_done
                    plan = None
            else:
                self._passenger_unavailable = True
                passenger = False
                plan = None

        if plan is None:
            if market_open is None:
                market_open = state.get('bought_city') == current_city or (prices is not None and self._check_market_gate(
                    prices, player_cfg, sort_by, manual_cities, fatigue[0], market_filter, overflow_protect, wait_min,
                    data, route_mode=route_mode))
            if not market_open:
                if prices is None:
                    self.config.task_delay(minute=wait_min)
                return None, assist_done
            plan = self._plan_leg_for_mode(
                current_city, prices, player_cfg, sort_by, manual_cities, route_mode, config_name, data)
            if plan is None:
                logger.warning('琐呐跑商未找到盈利路线，30 分钟后重试')
                self.ui_goto_main()
                self.config.task_delay(minute=30)
                return None, assist_done
            via_wilderness = self._wilderness_stop_for_plan(plan, config_name)
            needed = self._plan_needed_fatigue(
                plan, player_cfg, data, via_wilderness, bargain_pct, raise_pct, return_bargain,
            )
            if not self._has_or_recover_fatigue(fatigue[0], fatigue[1], needed, item_mode, use_bento):
                endgame = None
                if plan.get('is_smart_cycle'):
                    if use_bento or item_mode != 'none':
                        fatigue = self._read_current_fatigue(player_cfg) or fatigue
                    endgame = plan_smart_endgame_leg(
                        current_city, plan.get('_edges'), plan.get('cycle'),
                        max(0, fatigue[1] - fatigue[0]), book_weight=plan['cycle']['book_weight'],
                    )
                if endgame is None:
                    self._schedule_fatigue_wait(fatigue[0], fatigue[1], needed)
                    return None, assist_done
                plan = endgame
                via_wilderness = self._wilderness_stop_for_plan(plan, config_name)
                needed = self._plan_needed_fatigue(
                    plan, player_cfg, data, via_wilderness, bargain_pct, raise_pct, return_bargain,
                )
                if not self._has_or_recover_fatigue(fatigue[0], fatigue[1], needed, item_mode, use_bento):
                    self._schedule_fatigue_wait(fatigue[0], fatigue[1], needed)
                    return None, assist_done

        buy_bargain, next_negotiate_sell, next_sell_raise = self._log_planned_leg(plan, bargain_pct, raise_pct, return_bargain)
        sell_r = next_sell_raise if next_sell_raise is not None else (raise_pct if next_negotiate_sell else 0)
        drive = self._leg_drive_fatigue(plan, player_cfg, data, via_wilderness)
        if plan['leg'].get('combinations'):
            buy_reserve = drive + safe_negotiation_budget(sell_r) + DRIVE_FATIGUE_BUFFER
            self._last_buy_fatigue = None
            city_products = [p['name'] for p in (data or {}).get('products_by_city', {}).get(current_city, ())]
            bought = self.buy_plan(
                plan['leg'], restock_books=plan['leg']['restock'], bargain_target=buy_bargain,
                reserve_fatigue=buy_reserve, reserve_books=self._restock_reserve_books(),
                route_restock_books=_route_restock_books(plan), measure_fatigue=True,
                city_products=city_products, check_locked_targets=(current_city == WULIN_CITY),
            )
            unlock_updates = getattr(self, '_last_buy_unlock_updates', None)
            if unlock_updates:
                player_cfg.setdefault('productUnlockStatus', {}).update(unlock_updates)
                try:
                    update_profile_unlock_status(unlock_updates, config_name=config_name)
                except OSError as exc:
                    logger.warning('保存商品解锁状态失败: %s', exc)
            cargo_full = bool(getattr(self, '_last_buy_cargo_full', False))
            self._last_buy_cargo_full = False
            if getattr(self, '_last_restock_owned', None) is not None:
                self._on_restock_used()
            if bought:
                self._finish_bought_leg(current_city, plan, state, buy_bargain, next_negotiate_sell, sell_r,
                                        route_mode, config_name, via_wilderness=via_wilderness)
            else:
                restock_used = getattr(self, '_last_restock_used', None)
                if restock_used:
                    record_restock_usage(config_name, restock_used,
                                         from_city=current_city, to_city=plan['to_city'])
                if (not passenger and not passenger_transfer and unlock_updates and not cargo_full
                        and any(unlock_updates.get(c['name']) is False
                                for c in plan['leg'].get('combinations', ()))):
                    logger.info('检测到本地计划商品未解锁并已更新缓存，本轮不发车，立即按最新解锁状态重新规划')
                    return current_city, assist_done
                if cargo_full:
                    self._checkpoint_empty_leg(current_city, plan, state, via_wilderness,
                                               negotiate_sell=next_negotiate_sell,
                                               sell_raise_target=sell_r, reason='carried_over_cargo')
                elif via_wilderness or passenger or passenger_transfer:
                    self._checkpoint_empty_leg(current_city, plan, state, via_wilderness)
        elif via_wilderness or passenger or passenger_transfer:
            self._checkpoint_empty_leg(current_city, plan, state, via_wilderness)
        destinations = [WILDERNESS_CITY, plan['to_city']] if via_wilderness else [plan['to_city']]
        next_city = self._travel_transit(current_city, state, destinations, use_ramming, config_name,
                                         data, item_mode, use_bento, assist_done=assist_done,
                                         roles=player_cfg.get('roles', {}))
        if next_city is not None and (passenger or passenger_transfer):
            next_city = self._verify_transit_arrival(plan['to_city'])
            if passenger:
                self._finish_passenger_leg(next_city, state)
        return next_city, next_city is not None

    def _finish_bought_leg(self, current_city, plan, state, buy_bargain, next_negotiate_sell, next_sell_raise,
                           route_mode, config_name, via_wilderness=False):
        """Persist post-buy checkpoint state and update smart-cycle telemetry."""
        exp_profit = plan['leg'].get('profit', 0)
        restock_used = getattr(self, '_last_restock_used', None)
        state.update({'bought_city': current_city, 'target_city': plan['to_city'], 'negotiate_sell': next_negotiate_sell,
                      'expected_profit': exp_profit, 'via_wilderness': bool(via_wilderness), 'wilderness_done': False})
        state['leg'] = {'route_mode': 'passenger' if plan.get('is_passenger') else route_mode,
                        'fatigue_before': getattr(self, '_last_buy_fatigue', None), 'expected_profit': exp_profit}
        if restock_used is None:
            state.pop('restock_used', None)
        else:
            state['restock_used'] = restock_used
        if next_sell_raise is None:
            state.pop('sell_raise_target', None)
        else:
            state['sell_raise_target'] = next_sell_raise
        self._persist_transit_state(state)
        if route_mode != 'smart_cycle':
            return
        restock_owned = getattr(self, '_last_restock_owned', None)
        if restock_owned is not None:
            update_smart_books(config_name, restock_owned)
            self._last_restock_owned = None
        if plan['leg'].get('restock', 0) == 0:
            record_zero_book_buy(config_name, current_city)
        neg_f = getattr(self, '_last_negotiate_fatigue', None)
        if buy_bargain > 0 and neg_f:
            record_negotiation_fatigue(config_name, True, buy_bargain, neg_f)
            self._last_negotiate_fatigue = None

    def _sync_planned_leg_status(self, leg_text, cycle_detail=None, route=None):
        """Mirror the active planned leg into persisted market status for WebUI display."""
        config_name = getattr(getattr(self, 'config', None), 'config_name', 'default')
        try:
            update_market_planned_leg(config_name, leg_text, cycle_detail=cycle_detail, route=route)
        except OSError as e:
            logger.warning('同步跑商规划到实时行情失败: %s', e)

    def _log_planned_leg(self, plan, bargain_pct, raise_pct, return_bargain):
        """Log planned leg details, sync to market status, and return `(buy_bargain, next_negotiate_sell, next_sell_raise)`."""
        if plan.get('is_passenger'):
            if plan.get('passenger_upgraded'):
                buy_b = int(plan.get('bargain_target', bargain_pct))
                sell_r = int(plan.get('raise_target', raise_pct))
                leg_kind = '客运(达标投书/议价)'
                leg_text = '%s -> %s (书=%d, 砍%d/抬%d, 预计利润=%d, 路程疲劳=%d)' % (
                    plan['from_city'], plan['to_city'], plan['leg'].get('restock', 0), buy_b, sell_r,
                    plan['leg'].get('profit', 0), plan['leg'].get('fatigue', 0),
                )
                logger.info('琐呐跑商[%s]: %s', leg_kind, leg_text)
                self._sync_planned_leg_status('[%s] %s' % (leg_kind, leg_text))
                return buy_b, sell_r > 0, sell_r
            leg_kind = '客运(0本不议价)'
            leg_text = '%s -> %s (进货书=0, 预计利润=%d, 路程疲劳=%d)' % (
                plan['from_city'], plan['to_city'],
                plan['leg'].get('profit', 0), plan['leg'].get('fatigue', 0),
            )
            logger.info('琐呐跑商[%s]: %s', leg_kind, leg_text)
            self._sync_planned_leg_status('[%s] %s' % (leg_kind, leg_text))
            return 0, False, None
        if plan.get('is_smart_cycle'):
            buy_bargain, next_sell_raise = int(plan.get('bargain_target', 0)), int(plan.get('raise_target', 0))
            leg_text = '%s -> %s (书=%d, 砍%d/抬%d, 预计利润=%d, 疲劳=%d+%d)' % (
                plan['from_city'], plan['to_city'], plan['leg'].get('restock', 0), buy_bargain, next_sell_raise,
                plan['leg'].get('profit', 0), plan['leg'].get('fatigue', 0), plan.get('expected_neg_fatigue', 0),
            )
            cycle = plan.get('cycle')
            cycle_detail = format_cycle_summary(cycle)
            route = format_cycle_short(cycle) if cycle else ''
            logger.info('琐呐跑商[智能环路]: %s | %s', leg_text, cycle_detail)
            self._sync_planned_leg_status(leg_text, cycle_detail=cycle_detail, route=route)
            return buy_bargain, next_sell_raise > 0, next_sell_raise
        allow_neg = (not plan['is_reposition']) and (not plan['is_return'] or return_bargain)
        buy_bargain = bargain_pct if allow_neg else 0
        leg_kind = '接驳段(0本)' if plan['is_reposition'] else ('回程' if plan['is_return'] else '主路线')
        leg_text = '%s -> %s (进货书=%d, 预计利润=%d, 路程疲劳=%d)' % (
            plan['from_city'], plan['to_city'], plan['leg'].get('restock', 0),
            plan['leg'].get('profit', 0), plan['leg'].get('fatigue', 0),
        )
        logger.info('琐呐跑商[%s]: %s', leg_kind, leg_text)
        self._sync_planned_leg_status('[%s] %s' % (leg_kind, leg_text))
        return buy_bargain, allow_neg and (raise_pct > 0), None

    def _collect_run_config(self):
        """Collect runtime ResonanceTrade options from config into a flat tuple."""
        cfg = self.config
        route_mode = getattr(cfg, 'ResonanceTrade_RouteMode', 'auto')
        manual = (getattr(cfg, 'ResonanceTrade_ManualCityA', ''), getattr(cfg, 'ResonanceTrade_ManualCityB', '')) if route_mode == 'manual' else None
        market_opts = (
            getattr(cfg, 'ResonanceTrade_MarketFilter', 'all'),
            bool(getattr(cfg, 'ResonanceTrade_MarketOverflowProtect', True)),
            max(5, int(getattr(cfg, 'ResonanceTrade_MarketWaitMinutes', 30) or 30)),
        )
        return (
            getattr(cfg, 'ResonanceTrade_SortBy', 'profit_per_fatigue'),
            int(getattr(cfg, 'ResonanceTrade_BargainPercent', 20) or 0), int(getattr(cfg, 'ResonanceTrade_RaisePercent', 20) or 0),
            bool(getattr(cfg, 'ResonanceTrade_ReturnBargain', False)), bool(getattr(cfg, 'ResonanceTrade_UseRamming', False)),
            normalize_fatigue_item_mode(getattr(cfg, 'ResonanceTrade_UseFatigueItem', 'none')),
            bool(getattr(cfg, 'ResonanceTrade_UseBento', False)), bool(getattr(cfg, 'ResonanceTrade_UseRestArea', False)),
            bool(getattr(cfg, 'ResonanceTrade_AutoInvest', False)), route_mode, manual, market_opts,
        )

    def run(self):
        """Run automated trading legs until fatigue runs out and schedule next run."""
        self._passenger_unavailable = False
        journal = passenger_state(getattr(self.config, 'config_name', '') or 'default')
        state = load_trade_state(self._trade_state_file())
        self._mark_trade_leg(state, 'resumed')
        active = journal.get('formation') or journal.get('target')
        self._passenger = journal if active or getattr(self.config, 'ResonanceTrade_Passenger', False) else None
        if active:
            self.device.screenshot()
            if (self.appear(assets.TRAIN_FORMATION_DISCARD, offset=(5, 5))
                    or self.appear(assets.TRAIN_FORMATION_APPLY, offset=(5, 5))):
                if not self.discard_formation_edit():
                    raise GameStuckError('Interrupted passenger formation edit could not be discarded')
            if not journal.get('target'):
                self.restore_passenger_formation(journal, state)
        if self._passenger is not None and not journal.get('target') and journal.get('day') != server_day_key():
            journal.update(day=server_day_key(), leg=0)
            journal.pop('first_origin', None)
        cleanup = True
        try:
            self._run_trading(state)
        except Exception as exc:
            cleanup = not isinstance(exc, FormationCargoBlocked)
            if state.get('bought_city') and state.get('target_city'):
                message = str(exc)
                if 'exchange' in message.lower() and 'did not open' in message.lower():
                    reason = 'exchange_open_failed'
                elif isinstance(exc, TimeoutError) or any(
                    word in message.lower() for word in ('timeout', 'timed out', 'did not arrive', 'did not transition')
                ):
                    reason = 'timeout'
                else:
                    reason = 'interrupted'
                self._mark_trade_leg(state, reason, error=f'{type(exc).__name__}: {message}')
                try:
                    self._persist_transit_state(state)
                except OSError as write_error:
                    logger.warning('跑商航段异常标记写入失败: %s', write_error)
                logger.warning('跑商航段中断 [%s]: %s', reason, message)
            raise
        finally:
            if cleanup and journal.get('formation') and not journal.get('target'):
                self.restore_passenger_formation(journal, state)

    def _run_trading(self, state):
        from module.resonance.local_shop import load_local_shop_state

        cross_get = getattr(self.config, 'cross_get', None)
        if (not (self._passenger or {}).get('target')
                and cross_get and cross_get('ResonanceLocalShop.Scheduler.Enable', False)
                and load_local_shop_state(self.config.config_name).get('cargo')):
            logger.info('扫货任务有沿途货物待售，本次常规跑商延后')
            self.config.task_delay(minute=15)
            return
        data = load_columba_data()
        recovering = state.get('target_city') or (self._passenger or {}).get('target')
        if recovering:
            self.device.screenshot()
        if not recovering or self.ui_any_page_appear():
            self.ui_ensure(page_main, skip_first_screenshot=False)
        self.wait_until_docked()
        force_refresh = bool(getattr(self.config, 'ResonanceTrade_RefreshProfile', False))
        passenger_formation = (self._passenger or {}).get('formation')
        if passenger_formation:
            profile = load_profile(config_name=self.config.config_name) or {}
            if passenger_formation.get('cargo_limit'):
                profile = dict(profile, maxLot=passenger_formation['cargo_limit'])
        else:
            profile = self.ensure_profile(force_refresh=force_refresh)
        if force_refresh and not passenger_formation:
            self.config.ResonanceTrade_RefreshProfile = False
        player_cfg = build_player_config(profile, self.config, data)
        current_city = self.get_current_city()
        if current_city not in MAP_COORDS_05X:
            logger.warning('当前城市 %r 暂未收录世界地图坐标，无法自动跑商', current_city)
            self.ui_goto_main()
            self.config.task_delay(minute=60)
            return
        self._service_prison_stop(current_city)

        (sort_by, bargain_pct, raise_pct, return_bargain, use_ramming, item_mode,
         use_bento, use_rest_area, auto_invest, route_mode, manual_cities, market_opts) = self._collect_run_config()
        invest_state = {'city': None}
        config_name = getattr(self.config, 'config_name', '') or 'default'
        self._wilderness_dock_cleaned = False
        self._cape_island_invested = False
        if (self._passenger or {}).get('target'):
            current_city, _ = self._resume_passenger_leg(
                current_city, state, use_ramming, item_mode, use_bento, data, player_cfg.get('roles', {}),
                player_cfg=player_cfg,
                buy_opts=(sort_by, bargain_pct, raise_pct, route_mode, market_opts[0]),
            )
            if current_city is None:
                return
        pending_wilderness_stop = bool(state.get('via_wilderness')) and state.get('target_city') != WILDERNESS_CITY
        if current_city == WILDERNESS_CITY and self._wilderness_enabled() and not pending_wilderness_stop:
            if not self._clean_at_wilderness(config_name, city_verified=True):
                self._fail_wilderness_stop()
        current_city, assist_done = self._resume_pending_transit(
            current_city, state, use_ramming, item_mode, use_bento, data, player_cfg=player_cfg)
        if current_city is None:
            return
        if use_rest_area and not state.get('target_city'):
            current_city, assist_done = self._maybe_drink_rest_area(
                current_city, player_cfg, state, use_ramming, assist_done, data)
        if use_bento and not state.get('target_city'):
            self._maybe_use_bento(player_cfg, state, use_rest_area=use_rest_area)

        self._yield_check_ready = False
        for _ in range(30):
            try:
                prices = fetch_prices(ttl=180, data=data)
            except (RequestException, ValueError):
                if not state and not self._passenger_enabled_today():
                    raise
                logger.warning('当前行情不可用，先处理待售货物或客运，本趟跳过进货')
                prices = None
            opts = (sort_by, bargain_pct, raise_pct, return_bargain, use_ramming, item_mode, use_bento,
                    use_rest_area, auto_invest, invest_state, route_mode, manual_cities, assist_done, market_opts, data)
            next_city, assist_done = self._execute_one_leg(current_city, prices, player_cfg, state, opts)
            if next_city is None:
                return
            self._yield_check_ready = True
            current_city = next_city
        self.ui_goto_main()
        self.config.task_delay(minute=10)
