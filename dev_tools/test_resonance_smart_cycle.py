import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from module.config import server


def _cycle_graph_data():
    """Build synthetic 4-city test dataset with triangle profit structure."""
    cities = ['甲城', '乙城', '丙城', '丁城']
    products = [
        {'name': '甲货', 'type': 'Normal', 'buyPrices': {'甲城': 1000}, 'buyLot': {'甲城': 20}, 'sellPrices': {'乙城': 3000}},
        {'name': '乙货', 'type': 'Normal', 'buyPrices': {'乙城': 1000}, 'buyLot': {'乙城': 20}, 'sellPrices': {'丙城': 3000}},
        {'name': '丙货', 'type': 'Normal', 'buyPrices': {'丙城': 1000}, 'buyLot': {'丙城': 20}, 'sellPrices': {'甲城': 2800}},
        {'name': '丁货', 'type': 'Normal', 'buyPrices': {'丁城': 1000}, 'buyLot': {'丁城': 20}, 'sellPrices': {'甲城': 1600}},
    ]
    fatigues = [
        ('甲城', '乙城', 30), ('乙城', '丙城', 30), ('丙城', '甲城', 30),
        ('甲城', '丁城', 20), ('乙城', '丁城', 50), ('丙城', '丁城', 50),
    ]
    return {
        'cities': cities,
        'city_attach': {},
        'city_with_prestige': cities,
        'city_fatigues': [{'cities': [a, b], 'fatigue': f} for a, b, f in fatigues],
        'products': products,
        'resonance_skills': {},
        'products_by_city': {c: [p for p in products if c in p['buyPrices']] for c in cities},
        'fatigue_map': {frozenset((a, b)): f for a, b, f in fatigues},
    }


class TestResonanceSmartCycle(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_three_city_cycle_beats_two_city_round_trips(self):
        from module.resonance.smart_cycle import build_edge_options, solve_optimal_cycle

        data = _cycle_graph_data()
        prices = {
            '甲货': {'buy': {'甲城': {'price': 1000}}, 'sell': {'乙城': {'price': 3000}, '丙城': {'price': 1100}}},
            '乙货': {'buy': {'乙城': {'price': 1000}}, 'sell': {'丙城': {'price': 3000}, '甲城': {'price': 1100}}},
            '丙货': {'buy': {'丙城': {'price': 1000}}, 'sell': {'甲城': {'price': 2800}, '乙城': {'price': 1100}}},
            '丁货': {'buy': {'丁城': {'price': 1000}}, 'sell': {'甲城': {'price': 1600}}},
        }
        cfg = {'maxLot': 200, 'prestige': {c: 20 for c in data['cities']}, 'excludedCities': []}
        cities, edges = build_edge_options(prices, cfg, data, max_books=3)

        best_2 = solve_optimal_cycle(edges, cities, book_weight=33.0, max_len=2)
        best_4 = solve_optimal_cycle(edges, cities, book_weight=33.0, max_len=4)
        self.assertIsNotNone(best_2)
        self.assertIsNotNone(best_4)
        self.assertGreater(best_4['score'], best_2['score'])
        self.assertEqual(set(best_4['cities'][:-1]), {'甲城', '乙城', '丙城'})
        self.assertEqual(len(best_4['legs']), 3)

    def test_asymmetric_negotiation_and_restock_optimization(self):
        from module.resonance.smart_cycle import build_edge_options, solve_optimal_cycle

        # On a narrower spread (buy=1800, sell=2500), +20% raise boosts profit ~83% for +63% fatigue (wins over 0/0),
        # while adding -20% bargain only boosts ~34% for +39% more fatigue (0/20 beats 20/20).
        # buyLot=50 at lv20 gives 150 lots with 0 restock, filling maxLot=150 (so r>0 is pruned).
        data = _cycle_graph_data()
        data['products'][0]['buyLot'] = {'甲城': 50}
        data['products'][1]['buyLot'] = {'乙城': 50}
        prices = {
            '甲货': {'buy': {'甲城': {'price': 1800}}, 'sell': {'乙城': {'price': 2500}}},
            '乙货': {'buy': {'乙城': {'price': 1800}}, 'sell': {'甲城': {'price': 2500}}},
        }
        cfg = {'maxLot': 150, 'prestige': {c: 20 for c in data['cities']}, 'excludedCities': ['丙城', '丁城']}
        cities, edges = build_edge_options(prices, cfg, data, max_books=3)
        cycle = solve_optimal_cycle(edges, cities, book_weight=33.0, max_len=2)
        self.assertIsNotNone(cycle)
        for leg in cycle['legs']:
            self.assertEqual(leg['restock'], 0)
            self.assertEqual(leg['bargain_pct'], 0)
            self.assertEqual(leg['raise_pct'], 20)

        # Bigger maxLot=120 with buyLot=20*3=60/book forces r=1 to double cargo & profit
        data['products'][0]['buyLot'] = {'甲城': 20}
        data['products'][1]['buyLot'] = {'乙城': 20}
        cfg['maxLot'] = 120
        cities, edges = build_edge_options(prices, cfg, data, max_books=3)
        cycle_restock = solve_optimal_cycle(edges, cities, book_weight=10.0, max_len=2)
        self.assertTrue(all(leg['restock'] == 1 for leg in cycle_restock['legs']))

    def test_inventory_adaptive_book_weight_and_state_calibration(self):
        from module.resonance.smart_cycle import (
            DEFAULT_BOOK_WEIGHT, ZERO_BOOK_COOLDOWN_SECONDS, compute_book_weight,
            get_active_cooldowns, load_smart_state, record_negotiation_fatigue, record_zero_book_buy,
            update_smart_books,
        )

        self.assertEqual(compute_book_weight(None), (DEFAULT_BOOK_WEIGHT, 5))
        self.assertEqual(compute_book_weight(0), (120.0, 0))
        self.assertEqual(compute_book_weight(10), (90.0, 1))
        self.assertEqual(compute_book_weight(20), (70.0, 3))
        self.assertEqual(compute_book_weight(60), (42.0, 5))
        self.assertEqual(compute_book_weight(200), (30.0, 5))
        self.assertEqual(compute_book_weight(500), (22.0, 5))
        self.assertEqual(compute_book_weight(999), (22.0, 5))

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'smart.json')
            init = load_smart_state('TEST', path=path)
            self.assertIsNone(init['owned_books'])

            update_smart_books('TEST', 18, path=path)
            record_zero_book_buy('TEST', '海角城', path=path, now_ts=1000.0)
            record_negotiation_fatigue('TEST', True, 20, 30, path=path)
            record_negotiation_fatigue('TEST', False, 10, 2, path=path)  # clamped >= 6.0

            st = load_smart_state('TEST', path=path)
            self.assertEqual(st['owned_books'], 18)
            self.assertAlmostEqual(st['neg_fatigue']['buy']['20'], 24.0)
            self.assertAlmostEqual(st['neg_fatigue']['sell']['10'], 9.0)

            active = get_active_cooldowns(st, now_ts=1000.0)
            self.assertAlmostEqual(active['海角城'], 0.35)
            expired = get_active_cooldowns(st, now_ts=1000.0 + ZERO_BOOK_COOLDOWN_SECONDS + 1)
            self.assertEqual(expired, {})

    def test_plan_entry_on_cycle_and_endgame_short_leg(self):
        from module.resonance.smart_cycle import plan_smart_cycle_leg, plan_smart_endgame_leg

        data = _cycle_graph_data()
        prices = {
            '甲货': {'buy': {'甲城': {'price': 1000}}, 'sell': {'乙城': {'price': 3000}}},
            '乙货': {'buy': {'乙城': {'price': 1000}}, 'sell': {'丙城': {'price': 3000}}},
            '丙货': {'buy': {'丙城': {'price': 1000}}, 'sell': {'甲城': {'price': 2800}}},
            '丁货': {'buy': {'丁城': {'price': 1000}}, 'sell': {'甲城': {'price': 2800}}},
        }
        cfg = {'maxLot': 60, 'prestige': {c: 20 for c in data['cities']}, 'excludedCities': []}
        smart_state = {'owned_books': 100, 'zero_book_buys': {}}

        on_cycle = plan_smart_cycle_leg('甲城', prices, cfg, data, smart_state=smart_state)
        self.assertEqual((on_cycle['from_city'], on_cycle['to_city']), ('甲城', '乙城'))
        self.assertFalse(on_cycle['is_reposition'])

        off_cycle = plan_smart_cycle_leg('丁城', prices, cfg, data, smart_state=smart_state)
        self.assertEqual((off_cycle['from_city'], off_cycle['to_city']), ('丁城', '甲城'))
        self.assertGreater(off_cycle['leg']['profit'], 0)

        # Endgame: when remaining fatigue=25 (< 30 needed for 丙->甲), check shorter leg inside fatigue budget
        data['city_fatigues'].append({'cities': ['丁城', '乙城'], 'fatigue': 100})
        data['fatigue_map'][frozenset(('甲城', '丁城'))] = 15
        prices['甲货']['sell']['丁城'] = {'price': 3200}
        plan_a = plan_smart_cycle_leg('甲城', prices, cfg, data, smart_state=smart_state)
        endgame = plan_smart_endgame_leg(
            '甲城', plan_a['_edges'], plan_a['cycle'], remaining_fatigue=20, book_weight=plan_a['cycle']['book_weight'],
        )
        self.assertIsNotNone(endgame)
        self.assertLessEqual(endgame['leg']['fatigue'], 20)

        none_endgame = plan_smart_endgame_leg(
            '甲城', plan_a['_edges'], plan_a['cycle'], remaining_fatigue=5, book_weight=plan_a['cycle']['book_weight'],
        )
        self.assertIsNone(none_endgame)

    def test_caravan_smart_cycle_end_to_end_and_telemetry(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.smart_state import (
            load_smart_state, record_negotiation_fatigue, record_zero_book_buy, update_smart_books,
        )

        data = _cycle_graph_data()
        data['products'][0]['buyLot'] = {'甲城': 50}
        data['products'][1]['buyLot'] = {'乙城': 50}
        prices = {
            '甲货': {'buy': {'甲城': {'price': 1800}}, 'sell': {'乙城': {'price': 2500}}},
            '乙货': {'buy': {'乙城': {'price': 1800}}, 'sell': {'甲城': {'price': 2500}}},
        }
        cfg_lot = 150
        profile = {'maxLot': cfg_lot, 'prestige': {c: 20 for c in data['cities']}, 'roles': {}}

        with tempfile.TemporaryDirectory() as tmp:
            smart_path = os.path.join(tmp, 'smart.json')
            trade_path = os.path.join(tmp, 'trade.json')

            caravan = ResonanceCaravan.__new__(ResonanceCaravan)
            caravan.device = Mock()
            caravan.config = SimpleNamespace(
                config_name='TEST',
                ResonanceTrade_RouteMode='smart_cycle',
                ResonanceTrade_SortBy='general_profit_index',
                ResonanceTrade_MarketFilter='all',
                ResonanceTrade_MarketOverflowProtect=True,
                ResonanceTrade_MarketWaitMinutes=30,
                ResonanceTrade_RoundTrip=False,
                ResonanceTrade_RestockBooks=2,
                ResonanceTrade_BargainPercent=20,
                ResonanceTrade_RaisePercent=20,
                ResonanceTrade_ReturnBargain=False,
                ResonanceTrade_AutoInvest=False,
                ResonanceTrade_UseRamming=False,
                ResonanceTrade_UseRestArea=False,
                ResonanceTrade_UseBento=False,
                ResonanceTrade_UseFatigueItem='none',
                ResonanceTrade_ExcludedCities='丙城, 丁城',
                ResonanceTrade_RefreshProfile=False,
                task_delay=Mock(),
            )
            caravan.ui_ensure = Mock()
            caravan.wait_until_docked = Mock()
            caravan.ensure_profile = Mock(return_value=profile)
            caravan.get_current_city = Mock(return_value='甲城')
            caravan.sell_all = Mock(side_effect=[False, True])
            caravan.buy_plan = Mock(side_effect=lambda *a, **kw: setattr(caravan, '_last_restock_owned', 85) or True)
            caravan.travel_to = Mock(return_value=True)
            caravan.ui_goto_main = Mock()
            caravan._read_current_fatigue = Mock(side_effect=[(0, 912), (895, 912)])

            with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                    patch('module.resonance.caravan.save_trade_state') as mock_save_state, \
                    patch('module.resonance.caravan.clear_trade_state'), \
                    patch('module.resonance.caravan.fetch_prices', return_value=prices), \
                    patch('module.resonance.caravan.load_columba_data', return_value=data), \
                    patch('module.resonance.caravan.MAP_COORDS_05X', {'甲城': (0, 0), '乙城': (1, 1)}), \
                    patch('module.resonance.caravan.save_market_status'), \
                    patch('module.resonance.caravan.record_market_history', return_value=[]), \
                    patch('module.resonance.caravan.record_trade_profit'), \
                    patch('module.resonance.caravan.load_smart_state', side_effect=lambda c: load_smart_state(c, path=smart_path)), \
                    patch('module.resonance.caravan.update_smart_books', side_effect=lambda c, n: update_smart_books(c, n, path=smart_path)), \
                    patch('module.resonance.caravan.record_zero_book_buy', side_effect=lambda c, city: record_zero_book_buy(c, city, path=smart_path)), \
                    patch('module.resonance.caravan.record_negotiation_fatigue', side_effect=lambda c, ib, t, f: record_negotiation_fatigue(c, ib, t, f, path=smart_path)), \
                    patch('module.resonance.state_store.STATE_DIR', Path(tmp)), \
                    patch('module.resonance.trade_state.TRADE_STATE_PATH', trade_path):
                # Record sell fatigue after 2nd sell_all call
                orig_sell = caravan.sell_all
                def sell_side_effect(raise_target=0):
                    res = orig_sell(raise_target=raise_target)
                    caravan._last_negotiate_fatigue = 18 if raise_target > 0 else None
                    return res
                caravan.sell_all = Mock(side_effect=sell_side_effect)
                caravan.run()

            caravan.buy_plan.assert_called_once()
            self.assertEqual(caravan.buy_plan.call_args[1]['bargain_target'], 0)
            self.assertEqual(mock_save_state.call_args[1]['sell_raise_target'], 20)
            self.assertEqual(caravan.sell_all.call_args_list[1][1]['raise_target'], 20)

            st = load_smart_state('TEST', path=smart_path)
            self.assertEqual(st['owned_books'], 85)
            self.assertIn('甲城', st['zero_book_buys'])
            self.assertAlmostEqual(st['neg_fatigue']['sell']['20'], 21.0)

    def test_market_smart_cycle_quality_and_lightweight_import(self):
        from module.resonance.market import (
            SMART_CYCLE_GOOD_BUY_V, SMART_CYCLE_GOOD_SELL_V, build_market_status_record,
            evaluate_market_quality, format_market_summary,
        )

        data = _cycle_graph_data()
        parity = {
            '甲货': {'buy': {'甲城': {'price': 1000, 'variation': 100}}, 'sell': {'乙城': {'price': 3000, 'variation': 100}}},
            '乙货': {'buy': {'乙城': {'price': 1000, 'variation': 100}}, 'sell': {'丙城': {'price': 3000, 'variation': 100}}},
            '丙货': {'buy': {'丙城': {'price': 1000, 'variation': 100}}, 'sell': {'甲城': {'price': 2800, 'variation': 100}}},
        }
        good = {
            '甲货': {
                'buy': {'甲城': {'price': 800, 'variation': SMART_CYCLE_GOOD_BUY_V}},
                'sell': {'乙城': {'price': 3600, 'variation': SMART_CYCLE_GOOD_SELL_V}},
            },
            '乙货': {
                'buy': {'乙城': {'price': 800, 'variation': SMART_CYCLE_GOOD_BUY_V}},
                'sell': {'丙城': {'price': 3600, 'variation': SMART_CYCLE_GOOD_SELL_V}},
            },
            '丙货': {
                'buy': {'丙城': {'price': 800, 'variation': SMART_CYCLE_GOOD_BUY_V}},
                'sell': {'甲城': {'price': 3360, 'variation': SMART_CYCLE_GOOD_SELL_V}},
            },
        }
        one_leg_boom = {
            '甲货': {'buy': {'甲城': {'price': 800, 'variation': 80}}, 'sell': {'乙城': {'price': 3600, 'variation': 120}}},
            '乙货': {'buy': {'乙城': {'price': 1000, 'variation': 100}}, 'sell': {'丙城': {'price': 3000, 'variation': 100}}},
            '丙货': {'buy': {'丙城': {'price': 1000, 'variation': 100}}, 'sell': {'甲城': {'price': 2800, 'variation': 100}}},
        }
        cfg = {'maxLot': 200, 'prestige': {c: 20 for c in data['cities']}, 'excludedCities': ['丁城']}
        smart_state = {'owned_books': 150}

        mq_parity = evaluate_market_quality(parity, cfg, 'profit', data, route_mode='smart_cycle', smart_state=smart_state)
        mq_good = evaluate_market_quality(good, cfg, 'profit', data, route_mode='smart_cycle', smart_state=smart_state)
        mq_boom = evaluate_market_quality(
            one_leg_boom, cfg, 'profit', data, route_mode='smart_cycle', smart_state=smart_state,
        )
        self.assertEqual(mq_parity['index'], 0.0)
        self.assertEqual(mq_parity['excess_pct'], 0.0)
        self.assertEqual(mq_boom['index'], 100.0)
        self.assertGreater(mq_good['index'], 100.0)
        self.assertGreater(mq_boom['excess_pct'], 0.0)
        self.assertEqual(mq_good['sort_by'], 'smart_cycle')
        self.assertIn('3城环:', mq_good['route'])
        self.assertIn('→', mq_good['cycle_detail'])

        rec = build_market_status_record(mq_good, 'pass', 'good', fatigue=120)
        summary = format_market_summary(rec)
        self.assertTrue(any('智能环路方案：' in line for line in summary['detail_lines']))
        self.assertTrue(any('进货书库存：150 本' in line for line in summary['detail_lines']))

        proc = subprocess.run(
            [
                sys.executable, '-c',
                "import sys, module.resonance.smart_cycle, module.resonance.market; "
                "assert 'cv2' not in sys.modules and 'PIL' not in sys.modules",
            ],
            check=False,
        )
        self.assertEqual(proc.returncode, 0)

    def test_atomic_fatigue_budget_and_endgame_reservation(self):
        from module.resonance.smart_cycle import plan_smart_cycle_leg, plan_smart_endgame_leg
        from module.resonance.smart_state import leg_atomic_fatigue_budget

        self.assertEqual(leg_atomic_fatigue_budget(71, 20, 20), 71 + 44 + 44 + 4)

        data = _cycle_graph_data()
        prices = {
            '甲货': {'buy': {'甲城': {'price': 1000}}, 'sell': {'乙城': {'price': 3000}, '丁城': {'price': 3200}}},
            '乙货': {'buy': {'乙城': {'price': 1000}}, 'sell': {'丙城': {'price': 3000}}},
            '丙货': {'buy': {'丙城': {'price': 1000}}, 'sell': {'甲城': {'price': 2800}}},
            '丁货': {'buy': {'丁城': {'price': 1000}}, 'sell': {'甲城': {'price': 1600}}},
        }
        data['fatigue_map'][frozenset(('甲城', '丁城'))] = 15
        cfg = {'maxLot': 60, 'prestige': {c: 20 for c in data['cities']}, 'excludedCities': []}
        plan_a = plan_smart_cycle_leg('甲城', prices, cfg, data, smart_state={'owned_books': 100, 'zero_book_buys': {}})

        # remaining=30 allows drive(15)+avg_neg(10)=25 in old logic, but atomic 10%-neg budget is 15+24+4=43 > 30;
        # endgame must pick a 0/0 leg whose atomic budget (15+4=19) fits cleanly inside 30.
        endgame = plan_smart_endgame_leg(
            '甲城', plan_a['_edges'], plan_a['cycle'], remaining_fatigue=30, book_weight=plan_a['cycle']['book_weight'],
        )
        self.assertIsNotNone(endgame)
        self.assertEqual((endgame['bargain_target'], endgame['raise_target']), (0, 0))
        self.assertLessEqual(endgame['atomic_fatigue'], 30)

    def test_update_market_planned_leg_and_summary(self):
        from module.resonance.market import (
            format_market_summary, load_market_status, save_market_status, update_market_planned_leg,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            status_path = os.path.join(tmpdir, 'resonance_market_status.json')
            # No existing market status -> returns None and does not create file
            self.assertIsNone(update_market_planned_leg('雷索纳斯', '汇流塔 -> 阿妮塔发射中心', path=status_path))
            self.assertFalse(os.path.exists(status_path))

            base_record = {
                'updated_at': '2026-11-29 12:00:00',
                'status': 'pass',
                'market_filter': 'good',
                'threshold': 25,
                'index': 42.0,
                'live': 18000,
                'base': 12000,
                'good': 24000,
                'sort_by': 'smart_cycle',
                'route': '旧路线',
                'cycle_detail': '旧环路',
                'fatigue': 300,
                'next_check': '',
                'source': 'task',
            }
            save_market_status('雷索纳斯', base_record, path=status_path)

            leg_text = '汇流塔 -> 阿妮塔发射中心 (书=0, 砍0/抬0, 预计利润=103132, 疲劳=35+0)'
            cycle_text = '阿妮塔发射中心(5书·20/20) → 岚心城(2书·20/20) → 阿妮塔发射中心'
            route_text = '2城环: 阿妮塔发射中心→岚心城'
            updated = update_market_planned_leg(
                '雷索纳斯', leg_text, cycle_detail=cycle_text, route=route_text, path=status_path,
            )
            self.assertIsNotNone(updated)
            persisted = load_market_status('雷索纳斯', path=status_path)
            self.assertEqual(persisted['planned_leg'], leg_text)
            self.assertEqual(persisted['cycle_detail'], cycle_text)
            self.assertEqual(persisted['route'], route_text)
            self.assertTrue(persisted['planned_at'])
            self.assertEqual(persisted['index'], 42.0)
            self.assertEqual(persisted['status'], 'pass')

            summary = format_market_summary(persisted)
            self.assertIn('当前执行行程：%s' % leg_text, summary['detail_lines'])
            self.assertIn('智能环路方案：%s' % cycle_text, summary['detail_lines'])

    def test_reserve_books_weight_and_whole_route_fallback(self):
        from module.resonance.smart_cycle import compute_book_weight, normalize_reserve_books, plan_smart_cycle_leg

        self.assertEqual(normalize_reserve_books(None), 0)
        self.assertEqual(normalize_reserve_books(-5), 0)
        self.assertEqual(normalize_reserve_books(' 50 '), 50)
        self.assertEqual(compute_book_weight(50, reserve_books=50), (120.0, 0))
        self.assertEqual(compute_book_weight(53, reserve_books=50), (90.0, 1))

        # High buyLot + huge price gap makes unconstrained smart cycle want 1 book per leg (total >= 2-3 books);
        # with owned=2, reserve=0 on a 3-city cycle wanting 3 books, or owned=50, reserve=50, cycle falls back to 0 books.
        data = _cycle_graph_data()
        for p in data['products']:
            p['buyLot'] = {c: 10 for c in p['buyLot']}
        prices = {
            '甲货': {'buy': {'甲城': {'price': 500}}, 'sell': {'乙城': {'price': 4000}}},
            '乙货': {'buy': {'乙城': {'price': 500}}, 'sell': {'丙城': {'price': 4000}}},
            '丙货': {'buy': {'丙城': {'price': 500}}, 'sell': {'甲城': {'price': 4000}}},
        }
        cfg = {'maxLot': 200, 'prestige': {c: 20 for c in data['cities']}, 'excludedCities': ['丁城']}

        unconstrained = plan_smart_cycle_leg(
            '甲城', prices, cfg, data, smart_state={'owned_books': 100}, reserve_books=0,
        )
        self.assertIsNotNone(unconstrained)
        need = unconstrained['cycle']['total_restock']
        self.assertGreaterEqual(need, 2)

        # 1) Whole-route shortage with reserve=0: owned = need - 1 < need -> falls back to 0-book cycle
        short = plan_smart_cycle_leg(
            '甲城', prices, cfg, data, smart_state={'owned_books': need - 1}, reserve_books=0,
        )
        self.assertIsNotNone(short)
        self.assertEqual(short['cycle']['total_restock'], 0)
        self.assertEqual(short['leg']['restock'], 0)

        # 2) Reserve floor hit: owned=52, reserve=50 -> spendable=2 when cycle wants >= 3 -> or owned=50, reserve=50 -> 0 books
        at_floor = plan_smart_cycle_leg(
            '甲城', prices, cfg, data, smart_state={'owned_books': 50}, reserve_books=50,
        )
        self.assertIsNotNone(at_floor)
        self.assertEqual(at_floor['cycle']['total_restock'], 0)

    def test_short_market_observation_is_persisted_without_changing_the_gate(self):
        import json
        from datetime import datetime, timedelta
        from module.resonance.market import (
            attach_market_history_percentile, evaluate_market_gate, load_market_status,
            record_market_history, refresh_market_status_for_webui,
        )

        with tempfile.TemporaryDirectory() as tmp:
            history = os.path.join(tmp, 'history.json')
            status = os.path.join(tmp, 'status.json')
            now = datetime.now().replace(minute=0, second=0, microsecond=0) + timedelta(minutes=29)
            mq = {'index': 10, 'excess_pct': 1, 'live': 10000, 'base': 9900, 'good': 12000,
                  'sort_by': 'smart_cycle'}
            for slot in range(46):
                record_market_history('TEST', 'smart_cycle', dict(mq, live=9001 + slot), path=history,
                                      now=now - timedelta(minutes=(slot + 1) * 30))
            for slot in range(70):
                record_market_history('TEST', 'smart_cycle', dict(mq, live=15000), path=history,
                                      now=now - timedelta(hours=49, minutes=slot * 30))
            observed = dict(mq)
            samples = record_market_history('TEST', 'smart_cycle', observed, path=history, now=now,
                                            market_filter='good')
            self.assertEqual(observed['shadow'], {
                'sample_count': 47, 'fallback': True, 'p70': None, 'threshold': 15000,
                'would_pass': False, 'current_threshold': 15000, 'current_would_pass': False,
                'comparison': 'same',
            })
            self.assertEqual(len(samples), 117)
            record_market_history('TEST', 'smart_cycle', dict(mq, live=8999), path=history,
                                  now=now - timedelta(hours=48))
            with patch('module.resonance.market.datetime') as clock, \
                    patch('module.resonance.market.evaluate_market_quality', return_value=observed), \
                    patch('module.resonance.market._build_webui_player_config', return_value={}):
                clock.now.return_value = now
                result = refresh_market_status_for_webui(
                    'TEST', {'RouteMode': 'smart_cycle', 'MarketFilter': 'good'}, profile={}, prices={}, data={},
                    status_path=status, history_path=history,
                )
            self.assertEqual(result['status'], 'wait')
            shadow = result['shadow']
            self.assertEqual(shadow, {
                'sample_count': 48, 'fallback': False, 'p70': 9033, 'threshold': 9033,
                'would_pass': True, 'current_threshold': 15000, 'current_would_pass': False,
                'comparison': 'short_only',
            })
            attach_market_history_percentile(mq, samples + [8999])
            self.assertEqual(evaluate_market_gate(mq, 'good'), evaluate_market_gate(observed, 'good'))
            self.assertEqual(load_market_status('TEST', path=status)['shadow'], shadow)
            with open(history, encoding='utf-8') as f:
                buckets = json.load(f)['TEST']['smart_cycle']
            self.assertEqual(len(buckets), 118)
            self.assertEqual(buckets[str(int(now.timestamp()) // 1800)]['shadow'], shadow)

    def test_smart_cycle_history_dedup_pruning_and_percentile_gate(self):
        from datetime import datetime, timedelta
        from module.resonance.market import (
            MARKET_HISTORY_MIN_SAMPLES, attach_market_history_percentile, build_market_status_record,
            evaluate_market_gate, format_market_summary, load_market_history, record_market_history,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            hist_path = os.path.join(tmpdir, 'resonance_market_history.json')
            t0 = datetime(2026, 12, 1, 10, 0, 0)

            # 1) Same 30-min bucket overwrites instead of duplicating; different mode stays isolated
            s1 = record_market_history(
                '雷索纳斯', 'smart_cycle',
                {'excess_pct': 8.0, 'live': 10800, 'base': 10000, 'index': 30.0, 'route': 'A'},
                path=hist_path, now=t0,
            )
            s2 = record_market_history(
                '雷索纳斯', 'smart_cycle',
                {'excess_pct': 9.5, 'live': 10950, 'base': 10000, 'index': 35.0, 'route': 'A'},
                path=hist_path, now=t0 + timedelta(minutes=10),
            )
            record_market_history(
                '雷索纳斯', 'auto',
                {'excess_pct': 25.0, 'live': 12500, 'base': 10000, 'index': 50.0, 'route': 'B'},
                path=hist_path, now=t0,
            )
            self.assertEqual(s1, [10800])
            self.assertEqual(s2, [10950])
            self.assertEqual(load_market_history('雷索纳斯', 'auto', path=hist_path, now=t0), [25.0])

            # 2) Records older than 14 days are pruned when writing or loading
            old_ts = datetime(2026, 11, 10, 10, 0, 0)
            record_market_history(
                '雷索纳斯', 'smart_cycle',
                {'excess_pct': 99.0, 'live': 19900, 'base': 10000, 'index': 100.0, 'route': 'OLD'},
                path=hist_path, now=old_ts,
            )
            cur = load_market_history('雷索纳斯', 'smart_cycle', path=hist_path, now=t0)
            self.assertEqual(cur, [10950])

            # 3) Cold start (< 48 samples): shows the provisional target in profit per resource unit
            mq_cold = {
                'index': 28.0, 'excess_pct': 7.0, 'live': 10700, 'base': 10000, 'good': 12500,
                'sort_by': 'smart_cycle', 'route': '3城环', 'cycle_detail': '甲→乙→甲',
            }
            attach_market_history_percentile(mq_cold, [4.0, 5.0, 6.0, 7.0, 8.0])
            self.assertEqual(mq_cold['eval_mode'], 'cycle_efficiency')
            self.assertEqual(mq_cold['history_count'], 5)
            self.assertEqual(evaluate_market_gate(mq_cold, 'good'), (True, 10625))
            self.assertEqual(evaluate_market_gate(mq_cold, 'great'), (False, 11000))
            cold_summary = format_market_summary(build_market_status_record(mq_cold, 'pass', 'good'))
            self.assertTrue(any('5/%d 个时段' % MARKET_HISTORY_MIN_SAMPLES in l for l in cold_summary['detail_lines']))
            self.assertIn('每点折算疲劳预计赚 10,700，要求 10,625', cold_summary['overview_line'])
            self.assertIn('较好行情 28.0', cold_summary['overview_line'])
            self.assertIn('行情打分：28.0（较好行情 ｜ 当前门槛：较好行情 ≥ 25）', cold_summary['detail_lines'])

            # 4) Mature history (>= 48 samples): uses the observed P50 / P70 / P85 efficiencies
            samples = list(range(10001, 10001 + MARKET_HISTORY_MIN_SAMPLES))
            mq_p90 = dict(mq_cold, live=10045, excess_pct=-1.0, index=-2.0)
            attach_market_history_percentile(mq_p90, samples)
            self.assertEqual(mq_p90['eval_mode'], 'cycle_efficiency')
            self.assertGreater(mq_p90['percentile'], 85.0)
            self.assertEqual(evaluate_market_gate(mq_p90, 'great'), (True, 10041))

            mq_p60 = dict(mq_cold, live=10029)
            attach_market_history_percentile(mq_p60, samples)
            self.assertEqual(evaluate_market_gate(mq_p60, 'normal'), (True, 10024))
            self.assertEqual(evaluate_market_gate(mq_p60, 'good'), (False, 10034))

            # No profitable route must still wait after a history of zero earnings.
            mq_empty = dict(mq_cold, live=0)
            attach_market_history_percentile(mq_empty, [0] * MARKET_HISTORY_MIN_SAMPLES)
            self.assertEqual(evaluate_market_gate(mq_empty, 'normal'), (False, 1))
            empty_summary = format_market_summary(build_market_status_record(mq_empty, 'wait', 'normal'))
            self.assertIn('偏低行情', empty_summary['overview_line'])

            pct_rec = build_market_status_record(mq_p90, 'pass', 'great')
            pct_summary = format_market_summary(pct_rec)
            self.assertIn('预计赚 10,045，要求 10,041', pct_summary['overview_line'])
            self.assertIn('大行情', pct_summary['overview_line'])
            self.assertTrue(any('行情打分：' in l and '大行情 ｜ 当前门槛：大行情 ≥ P85' in l for l in pct_summary['detail_lines']))
            self.assertTrue(any(
                '近14天' in l and 'P85' in l and '前 15%' in l and 'P50' in l and 'P70' in l
                for l in pct_summary['detail_lines']
            ))
            all_pct_summary = format_market_summary(build_market_status_record(mq_p90, 'open', 'all'))
            self.assertTrue(any(
                '分位说明：' in l and 'P50' in l and 'P70' in l and 'P85' in l
                for l in all_pct_summary['detail_lines']
            ))
