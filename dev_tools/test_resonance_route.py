import json
import unittest
from unittest.mock import Mock, patch

import requests

from module.config import server
from module.resonance import route


def _sample_data():
    cities = ['修格里城', '七号自由港', '汇流塔', '海角城']
    products = [
        {
            'name': '高利特产',
            'type': 'Special',
            'buyPrices': {'修格里城': 1000},
            'buyLot': {'修格里城': 10},
        },
        {
            'name': '次利普货',
            'type': 'Normal',
            'buyPrices': {'修格里城': 2000},
            'buyLot': {'修格里城': 20},
        },
        {
            'name': '制造品',
            'type': 'Craft',
            'buyPrices': {'修格里城': 500},
            'buyLot': {'修格里城': 50},
        },
        {
            'name': '红茶',
            'type': 'Normal',
            'buyPrices': {'汇流塔': 500},
            'buyLot': {'汇流塔': 20},
        },
        {
            'name': '斑节虾',
            'type': 'Special',
            'buyPrices': {'七号自由港': 800},
            'buyLot': {'七号自由港': 10},
        },
    ]
    return {
        'cities': cities,
        'city_attach': {'汇流塔': '海角城'},
        'city_with_prestige': ['修格里城', '七号自由港', '海角城'],
        'city_fatigues': [
            {'cities': ['修格里城', '七号自由港'], 'fatigue': 40},
            {'cities': ['修格里城', '汇流塔'], 'fatigue': 50},
            {'cities': ['修格里城', '海角城'], 'fatigue': 60},
            {'cities': ['七号自由港', '汇流塔'], 'fatigue': 30},
            {'cities': ['七号自由港', '海角城'], 'fatigue': 35},
            {'cities': ['汇流塔', '海角城'], 'fatigue': 20},
        ],
        'products': products,
        'resonance_skills': {
            '朱利安': {
                '1': {'buyMore': {'product': {'斑节虾': 20}}},
                '4': {'buyMore': {'product': {'斑节虾': 20}, 'city': {'七号自由港': 20}}},
            },
            '波克士': {
                '1': {'other': {'driveLessFatigue': 5}},
            },
            'TestAll': {
                '1': {'buyMore': {'all': 10}},
            },
        },
        'city_by_id': {str(i): c for i, c in enumerate(cities, 1)},
        'product_by_id': {str(i): p['name'] for i, p in enumerate(products, 1)},
        'products_by_city': {
            c: [p for p in products if c in p['buyPrices']]
            for c in cities
        },
        'fatigue_map': {
            frozenset(('修格里城', '七号自由港')): 40,
            frozenset(('修格里城', '汇流塔')): 50,
            frozenset(('修格里城', '海角城')): 60,
            frozenset(('七号自由港', '汇流塔')): 30,
            frozenset(('七号自由港', '海角城')): 35,
            frozenset(('汇流塔', '海角城')): 20,
        },
    }


class TestResonanceRoute(unittest.TestCase):
    def test_decode_prices(self):
        data = _sample_data()
        raw = {
            '1': {
                'b': {'1': {'p': 1050, 'v': 105, 't': 1, 'ti': 1700000001}},
                's': {'2': {'p': 1600, 'v': 110, 't': 0, 'ti': 1700000002}},
            }
        }
        decoded = route.decode_prices(raw, data=data)
        self.assertEqual(decoded['高利特产']['buy']['修格里城'], {
            'price': 1050,
            'variation': 105,
            'trend': 'up',
            'time': 1700000001,
        })
        self.assertEqual(decoded['高利特产']['sell']['七号自由港'], {
            'price': 1600,
            'variation': 110,
            'trend': 'down',
            'time': 1700000002,
        })

    def test_js_round(self):
        self.assertEqual(route.js_round(2.5), 3)
        self.assertEqual(route.js_round(3.5), 4)
        self.assertEqual(route.js_round(2.4), 2)

    def test_one_way_exact_math_special_tax_and_wasting_restock(self):
        data = _sample_data()
        prices = {
            '高利特产': {
                'buy': {'修格里城': {'price': 1000}},
                'sell': {'七号自由港': {'price': 2000}},
            },
            '次利普货': {
                'buy': {'修格里城': {'price': 2000}},
                'sell': {'七号自由港': {'price': 2500}},
            },
            '制造品': {
                'buy': {'修格里城': {'price': 500}},
                'sell': {'七号自由港': {'price': 5000}},
            },
        }
        cfg = {
            'maxLot': 45,
            'bargain': {
                'bargainPercent': 20,
                'raisePercent': 20,
                'bargainFatigue': 2,
                'raiseFatigue': 3,
                'disabled': False,
            },
            'prestige': {'修格里城': 1, '七号自由港': 1},
            'onegraph': {'maxRestock': 1, 'goAndReturn': False},
        }
        routes = route.recommend_routes(
            prices, player_config=cfg, data=data, from_city='修格里城', to_city='七号自由港', limit=5,
        )
        self.assertEqual(len(routes), 1)
        r = routes[0]
        leg = r['go']
        # 高利特产: buy=800, sell=2400, sellTax=0.07 (七号自由港 specialTax), buyTax=0.10 -> 1408
        # 次利普货: buy=1600, sell=3000, sellTax=0.07, buyTax=0.10 -> 1142
        # 制造品: skipped (type == Craft)
        # prestige 1 extraBuy=0.1 => buyLot: 高利=11, 次利=22; restock=1 => avail: 22 and 44; maxLot=45 => take 22 and 23
        self.assertEqual([c['name'] for c in leg['combinations']], ['高利特产', '次利普货'])
        self.assertEqual([c['name'] for c in leg['buy_order']], ['次利普货', '高利特产'])
        self.assertEqual(leg['combinations'][0]['single_profit'], 1408)
        self.assertEqual(leg['combinations'][1]['single_profit'], 1142)
        self.assertEqual(leg['combinations'][1]['buy_lot'], 23)
        self.assertEqual(leg['combinations'][1]['available_lot'], 44)
        self.assertEqual(leg['used_lot'], 45)
        expected_profit = 22 * 1408 + 23 * 1142
        self.assertEqual(leg['profit'], expected_profit)
        self.assertEqual(leg['fatigue'], 45)
        self.assertEqual(leg['profit_per_fatigue'], route.js_round(expected_profit / 45))
        self.assertEqual(leg['general_profit_index'], route.js_round(expected_profit / (45 + 33 * 1)))
        self.assertFalse(leg['is_wasting_restock'])

        # With maxLot=10, restock=1 wastes restock because restock=0 already fills 10 of 高利特产 (buy_lot=11)
        cfg['maxLot'] = 10
        cfg['onegraph']['maxRestock'] = 1
        wasted = route.recommend_routes(
            prices, player_config=cfg, data=data, from_city='修格里城', to_city='七号自由港',
        )[0]['go']
        self.assertTrue(wasted['is_wasting_restock'])
        self.assertEqual(wasted['last_not_wasting_restock'], 0)

        # Verify city_attach maps 汇流塔 prestige lookup to 海角城
        prices_attach = {
            '红茶': {
                'buy': {'汇流塔': {'price': 500}},
                'sell': {'修格里城': {'price': 1000}},
            },
        }
        cfg_attach = {'maxLot': 20, 'prestige': {'海角城': 20, '修格里城': 1}, 'onegraph': {'maxRestock': 0}}
        attach_route = route.recommend_routes(
            prices_attach, player_config=cfg_attach, data=data, from_city='汇流塔', to_city='修格里城',
        )[0]
        # 海角城 level 20 => extraBuy=2.0 => buyLot = round(20 * (100+200)/100) = 60, capped to maxLot 20
        self.assertEqual(attach_route['go']['combinations'][0]['available_lot'], 60)
        self.assertEqual(attach_route['go']['used_lot'], 20)

    def test_round_trip_split_and_dedup(self):
        data = _sample_data()
        prices = {
            '高利特产': {
                'buy': {'修格里城': {'price': 1000}},
                'sell': {'海角城': {'price': 2000}},
            },
            '红茶': {
                'buy': {'汇流塔': {'price': 500}},
                'sell': {'修格里城': {'price': 600}},
            },
            '斑节虾': {
                'buy': {'七号自由港': {'price': 800}},
                'sell': {'修格里城': {'price': 1500}},
            },
        }
        # Make 海角城 -> 修格里城 profitable too, identical to test symmetric tie vs asymmetric split
        data['products'].append({
            'name': '海角特产',
            'type': 'Normal',
            'buyPrices': {'海角城': 1000},
            'buyLot': {'海角城': 10},
        })
        data['products_by_city']['海角城'].append(data['products'][-1])
        prices['海角特产'] = {
            'buy': {'海角城': {'price': 1000}},
            'sell': {'修格里城': {'price': 1500}},
        }
        cfg = {
            'maxLot': 40,
            'onegraph': {'maxRestock': 2, 'goAndReturn': True},
            'prestige': {'修格里城': 1, '海角城': 1, '七号自由港': 1},
        }
        # Go (修格里城->海角城) has higher singleProfit than return (海角城->修格里城),
        # so optimal split puts all 2 restocks on go leg (buyLot=11*(2+1)=33 <= 40).
        fixed = route.recommend_routes(
            prices, player_config=cfg, data=data, from_city='修格里城', to_city='海角城',
        )
        self.assertEqual(len(fixed), 1)
        rt = fixed[0]
        self.assertTrue(rt['go_and_return'])
        self.assertEqual(rt['go']['restock'], 2)
        self.assertEqual(rt['ret']['restock'], 0)
        self.assertEqual(rt['restock'], 2)
        self.assertEqual(rt['fatigue'], 120)
        self.assertEqual(rt['general_profit_index'], route.js_round(rt['profit'] / (120 + 33 * 2)))

        # Symmetric tie: when from_city is None and both directions yield equal profit, keep from_city < to_city
        prices['海角特产']['sell']['修格里城']['price'] = 2000
        deduped = route.recommend_routes(prices, player_config=cfg, data=data, limit=None)
        pairs = {(r['from_city'], r['to_city']) for r in deduped}
        self.assertIn(('修格里城', '海角城'), pairs)
        self.assertNotIn(('海角城', '修格里城'), pairs)
        self.assertLess('修格里城', '海角城')

        # When from_city is explicitly pinned, keep the pinned direction even if from_city > to_city
        pinned = route.recommend_routes(prices, player_config=cfg, data=data, from_city='海角城', limit=None)
        self.assertTrue(any(r['from_city'] == '海角城' and r['to_city'] == '修格里城' for r in pinned))

    def test_player_config_modifiers(self):
        data = _sample_data()
        prices = {
            '斑节虾': {
                'buy': {'七号自由港': {'price': 800}},
                'sell': {'修格里城': {'price': 1600}},
            },
            '红茶': {
                'buy': {'汇流塔': {'price': 500}},
                'sell': {'修格里城': {'price': 1000}},
            },
        }
        raw_cfg = {
            'maxLot': 500,
            'prestige': {'七号自由港': 10, '修格里城': 1, '海角城': 1},
            'roles': {
                # Level 5 not defined for 朱利安 -> falls back to level 4 (20% product + 20% Special city)
                '朱利安': {'resonance': 5},
                '波克士': {'resonance': 1},
                'TestAll': {'resonance': 1},
            },
            'events': {'红茶战争': {'activated': True}},
            'excludedCities': ['汇流塔'],
            'allExchangesBuyMorePercent': 10,
            'productsBuyMorePercent': {'斑节虾': 5},
            'onegraph': {'maxRestock': 0},
        }
        cfg = route.normalize_player_config(raw_cfg, data=data)
        self.assertEqual(cfg['roles']['朱利安']['resonance'], 4)

        routes = route.recommend_routes(prices, player_config=cfg, data=data, limit=10)
        # 汇流塔 excluded
        self.assertTrue(all(r['from_city'] != '汇流塔' and r['to_city'] != '汇流塔' for r in routes))
        shrimp = next(r for r in routes if r['from_city'] == '七号自由港' and r['to_city'] == '修格里城')
        # 波克士 driveLessFatigue=5 reduces 40 -> 35
        self.assertEqual(shrimp['fatigue'], 35)
        # buyMore = 20(product) + 20(Special city) + 10(TestAll) + 100(extraBuy 1.0) + 10(all) + 5(prod) = 165%
        # buyLot = round(10 * 265 / 100) = 27 (26.5 -> 27 via js_round)
        self.assertEqual(shrimp['go']['used_lot'], 27)

        # productUnlockStatus=False excludes product, 红茶战争 boosts 红茶 when 汇流塔 not excluded
        cfg['excludedCities'] = []
        cfg['productUnlockStatus'] = {'斑节虾': False}
        routes2 = route.recommend_routes(prices, player_config=cfg, data=data, limit=10)
        self.assertFalse(any(r['from_city'] == '七号自由港' and r['profit'] > 0 for r in routes2))
        tea = next(r for r in routes2 if r['from_city'] == '汇流塔' and r['to_city'] == '修格里城')
        # 红茶 base=20, extraBuy(海角城 Lv1)=10% + 红茶战争 50% + TestAll 10% + allExchanges 10% = 80% => 36
        self.assertEqual(tea['go']['used_lot'], 36)

    def test_http_request_proxy_fallback(self):
        direct_session = Mock()
        direct_session.request.side_effect = requests.RequestException('direct blocked')
        proxy_resp = Mock()
        proxy_resp.json.return_value = {'ok': True}
        proxy_session = Mock()
        proxy_session.request.return_value = proxy_resp

        with patch('module.resonance.columba.requests.Session', side_effect=[direct_session, proxy_session]), \
                patch('module.resonance.columba.urllib.request.getproxies',
                      return_value={'https': 'https://127.0.0.1:7897', 'http': 'http://127.0.0.1:7897'}):
            result = route.http_request('GET', 'https://www.resonance-columba.com/api/get-prices', timeout=5)

        self.assertEqual(result, {'ok': True})
        self.assertFalse(direct_session.trust_env)
        self.assertFalse(proxy_session.trust_env)
        _, kwargs = proxy_session.request.call_args
        self.assertEqual(kwargs['proxies'], {
            'https': 'http://127.0.0.1:7897',
            'http': 'http://127.0.0.1:7897',
        })

    def test_market_quality_index_bounds_and_config_invariance(self):
        from module.resonance.market import evaluate_market_quality

        data = _sample_data()
        for p in data['products']:
            if p['name'] == '高利特产':
                p['sellPrices'] = {'七号自由港': 2000}
            elif p['name'] == '次利普货':
                p['sellPrices'] = {'七号自由港': 2500}
            elif p['name'] == '红茶':
                p['sellPrices'] = {'修格里城': 1000}
            elif p['name'] == '斑节虾':
                p['sellPrices'] = {'修格里城': 1600}

        parity_prices = {
            '高利特产': {'buy': {'修格里城': {'price': 1000, 'variation': 100}}, 'sell': {'七号自由港': {'price': 2000, 'variation': 100}}},
            '次利普货': {'buy': {'修格里城': {'price': 2000, 'variation': 100}}, 'sell': {'七号自由港': {'price': 2500, 'variation': 100}}},
            '红茶': {'buy': {'汇流塔': {'price': 500, 'variation': 100}}, 'sell': {'修格里城': {'price': 1000, 'variation': 100}}},
            '斑节虾': {'buy': {'七号自由港': {'price': 800, 'variation': 100}}, 'sell': {'修格里城': {'price': 1600, 'variation': 100}}},
        }
        good_prices = {
            '高利特产': {'buy': {'修格里城': {'price': 800, 'variation': 80}}, 'sell': {'七号自由港': {'price': 2400, 'variation': 120}}},
            '次利普货': {'buy': {'修格里城': {'price': 1600, 'variation': 80}}, 'sell': {'七号自由港': {'price': 3000, 'variation': 120}}},
            '红茶': {'buy': {'汇流塔': {'price': 400, 'variation': 80}}, 'sell': {'修格里城': {'price': 1200, 'variation': 120}}},
            '斑节虾': {'buy': {'七号自由港': {'price': 640, 'variation': 80}}, 'sell': {'修格里城': {'price': 1920, 'variation': 120}}},
        }
        mid_prices = {
            '高利特产': {'buy': {'修格里城': {'price': 900, 'variation': 90}}, 'sell': {'七号自由港': {'price': 2200, 'variation': 110}}},
            '次利普货': {'buy': {'修格里城': {'price': 1800, 'variation': 90}}, 'sell': {'七号自由港': {'price': 2750, 'variation': 110}}},
            '红茶': {'buy': {'汇流塔': {'price': 450, 'variation': 90}}, 'sell': {'修格里城': {'price': 1100, 'variation': 110}}},
            '斑节虾': {'buy': {'七号自由港': {'price': 720, 'variation': 90}}, 'sell': {'修格里城': {'price': 1760, 'variation': 110}}},
        }

        cfg_small = route.normalize_player_config({
            'maxLot': 400,
            'prestige': {'修格里城': 5, '七号自由港': 5, '海角城': 5},
            'onegraph': {'maxRestock': 0},
        }, data=data)
        cfg_large = route.normalize_player_config({
            'maxLot': 1000,
            'prestige': {'修格里城': 20, '七号自由港': 20, '海角城': 20},
            'bargain': {'bargainPercent': 20, 'raisePercent': 20, 'disabled': False},
            'onegraph': {'maxRestock': 2},
        }, data=data)

        for cfg in (cfg_small, cfg_large):
            for sort_by in ('profit_per_fatigue', 'general_profit_index'):
                self.assertEqual(evaluate_market_quality(parity_prices, cfg, sort_by, data)['index'], 0.0)
                self.assertEqual(evaluate_market_quality(good_prices, cfg, sort_by, data)['index'], 100.0)
                mid_mq = evaluate_market_quality(mid_prices, cfg, sort_by, data)
                self.assertGreater(mid_mq['index'], 40.0)
                self.assertLess(mid_mq['index'], 60.0)

        # Fallback when static sellPrices is missing: derive baseline from live_price / (variation / 100)
        no_static_sell = _sample_data()
        self.assertEqual(evaluate_market_quality(good_prices, cfg_small, 'general_profit_index', no_static_sell)['index'], 100.0)

        # Manual corridor evaluation evaluates both A->B and B->A using exact corridor rules
        corridor = evaluate_market_quality(
            mid_prices, cfg_large, 'profit_per_fatigue', data, manual_cities=('修格里城', '七号自由港'),
        )
        self.assertGreater(corridor['index'], 40.0)
        self.assertIn('->', corridor['route'])

    def test_scheduler_precheck_missing_profile_waits_then_passes(self):
        import os
        import tempfile
        from datetime import datetime
        from types import SimpleNamespace
        from module.resonance.market import load_market_status, precheck_resonance_market

        data = _sample_data()
        parity = {'高利特产': {
            'buy': {'修格里城': {'price': 1000, 'variation': 100}},
            'sell': {'七号自由港': {'price': 2000, 'variation': 100}},
        }}
        good = {'高利特产': {
            'buy': {'修格里城': {'price': 800, 'variation': 80}},
            'sell': {'七号自由港': {'price': 2400, 'variation': 120}},
        }}
        config = SimpleNamespace(
            config_name='TEST', ResonanceTrade_MarketFilter='good',
            ResonanceTrade_MarketWaitMinutes=30, ResonanceTrade_RefreshProfile=False,
            ResonanceTrade_MarketOverflowProtect=False,
        )
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = os.path.join(tmp, 'missing-profile.json')
            status_path = os.path.join(tmp, 'market-status.json')
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', side_effect=[parity, good]) as fetch, \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = datetime(2026, 11, 28, 12)
                next_check = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path,
                )
                waited = load_market_status('TEST', path=status_path)
                passed = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path,
                )

        self.assertEqual(datetime(2026, 11, 28, 12, 30), next_check)
        self.assertIsNone(passed)
        self.assertEqual(2, fetch.call_count)
        fetch.assert_called_with(ttl=180, data=data)
        self.assertEqual('wait', waited['status'])
        self.assertEqual('2026-11-28 12:30:00', waited['next_check'])

    def test_scheduler_precheck_prioritizes_own_committed_trade_leg(self):
        import os
        import tempfile
        from types import SimpleNamespace
        from module.resonance.market import precheck_resonance_market
        from module.resonance.trade_state import clear_trade_state, save_trade_state, trade_state_path

        config = SimpleNamespace(config_name='recovery', ResonanceTrade_MarketFilter='great',
                                 ResonanceTrade_MarketOverflowProtect=False)
        with tempfile.TemporaryDirectory() as tmp, \
                patch('module.resonance.trade_state.TRADE_STATE_PATH', os.path.join(tmp, 'trade.json')), \
                patch('module.config.server.server', 'hazeworld'), \
                patch('module.resonance.market.passenger_due', return_value=False), \
                patch('module.resonance.market.fetch_prices', side_effect=requests.ConnectionError) as fetch:
            path = trade_state_path(config.config_name)
            save_trade_state('荒原站', '岚心城', path=path)
            save_trade_state('荒原站', '岚心城', path=os.path.join(tmp, 'trade.json'))
            self.assertIsNone(precheck_resonance_market(config))
            fetch.assert_not_called()

            # An unowned legacy checkpoint or a different account's checkpoint cannot bypass the filter.
            other = SimpleNamespace(**dict(vars(config), config_name='other'))
            self.assertIsNotNone(precheck_resonance_market(other))
            clear_trade_state(path)
            self.assertIsNotNone(precheck_resonance_market(config))
            self.assertEqual(fetch.call_count, 2)

    def test_scheduler_precheck_skips_offline_gate_when_overflow_protect_on(self):
        """Missing or stale fatigue snapshot under overflow protection must boot the game to verify."""
        import os
        import tempfile
        from types import SimpleNamespace
        from module.resonance.market import precheck_resonance_market

        with tempfile.TemporaryDirectory() as tmp:
            status_path = os.path.join(tmp, 'market-status.json')
            for protect in (True, None):
                attrs = {
                    'config_name': 'TEST', 'ResonanceTrade_MarketFilter': 'good',
                    'ResonanceTrade_MarketWaitMinutes': 30, 'ResonanceTrade_RefreshProfile': False,
                }
                if protect is not None:
                    attrs['ResonanceTrade_MarketOverflowProtect'] = True
                config = SimpleNamespace(**attrs)
                with self.subTest(protect=protect), \
                        patch('module.resonance.market.fetch_prices') as fetch:
                    self.assertIsNone(precheck_resonance_market(config, status_path=status_path))
                fetch.assert_not_called()

    def test_scheduler_precheck_uses_offline_fatigue_estimate_when_overflow_protect_on(self):
        """Fresh live fatigue snapshots allow offline market deferral while protecting against overflow."""
        import os
        import tempfile
        from datetime import datetime
        from types import SimpleNamespace
        from module.resonance.market import (
            clear_fatigue_snapshot, estimate_offline_fatigue, load_market_status, precheck_resonance_market,
            record_live_fatigue, save_market_status,
        )

        data = _sample_data()
        parity = {'高利特产': {
            'buy': {'修格里城': {'price': 1000, 'variation': 100}},
            'sell': {'七号自由港': {'price': 2000, 'variation': 100}},
        }}
        good = {'高利特产': {
            'buy': {'修格里城': {'price': 800, 'variation': 80}},
            'sell': {'七号自由港': {'price': 2400, 'variation': 120}},
        }}
        config = SimpleNamespace(
            config_name='TEST', ResonanceTrade_MarketFilter='good',
            ResonanceTrade_MarketWaitMinutes=10, ResonanceTrade_RefreshProfile=False,
            ResonanceTrade_MarketOverflowProtect=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = os.path.join(tmp, 'missing-profile.json')
            status_path = os.path.join(tmp, 'market-status.json')
            # This case is about the overflow gate, not the soda boot: record
            # today's rest-area drink so the market deferral is what decides.
            daily_path = os.path.join(tmp, 'daily-state.json')
            with open(daily_path, 'w', encoding='utf-8') as f:
                json.dump({'rest_area_date': '2026-11-28'}, f)
            # 1. Fresh snapshot (780 at 11:00) -> 770 at 12:00 (> 70) -> defers offline without booting game
            record_live_fatigue('TEST', 780, path=status_path, now=datetime(2026, 11, 28, 11, 0, 0))
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', side_effect=[parity, good]) as fetch, \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = datetime(2026, 11, 28, 12, 0, 0)
                clock.strptime.side_effect = datetime.strptime
                self.assertEqual(
                    estimate_offline_fatigue('TEST', path=status_path, now=datetime(2026, 11, 28, 12, 0, 0)),
                    770,
                )
                nxt = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
                waited = load_market_status('TEST', path=status_path)
                # Manual refresh with fatigue=None must preserve the snapshot untouched.
                save_market_status('TEST', {'status': 'wait', 'source': 'manual', 'fatigue': None}, path=status_path)
                after_manual = load_market_status('TEST', path=status_path)
                passed = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)

            self.assertEqual(nxt, datetime(2026, 11, 28, 12, 10, 0))
            self.assertEqual(waited['status'], 'wait')
            self.assertEqual(waited['fatigue'], 770)
            self.assertEqual(waited['fatigue_snapshot'], 780)
            self.assertEqual(waited['fatigue_recorded_at'], '2026-11-28 11:00:00')
            self.assertEqual(after_manual['fatigue_snapshot'], 780)
            self.assertIsNone(passed)
            self.assertEqual(fetch.call_count, 2)

            # 2. High MarketWaitMinutes (120) caps to (75 - 60) * 6 = 90 min before overflow
            record_live_fatigue('TEST', 75, path=status_path, now=datetime(2026, 11, 28, 12, 0, 0))
            cap_cfg = SimpleNamespace(
                config_name='TEST', ResonanceTrade_MarketFilter='good',
                ResonanceTrade_MarketWaitMinutes=120, ResonanceTrade_RefreshProfile=False,
                ResonanceTrade_MarketOverflowProtect=True,
            )
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', return_value=parity), \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = datetime(2026, 11, 28, 12, 0, 0)
                clock.strptime.side_effect = datetime.strptime
                capped_next = precheck_resonance_market(
                    cap_cfg, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
            self.assertEqual(capped_next, datetime(2026, 11, 28, 13, 30, 0))

            # 3. Decayed snapshot (120 at 07:00 -> 70 at 12:00 <= 70) -> boots game without HTTP check
            record_live_fatigue('TEST', 120, path=status_path, now=datetime(2026, 11, 28, 7, 0, 0))
            with patch('module.resonance.market.fetch_prices') as fetch, \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = datetime(2026, 11, 28, 12, 0, 0)
                clock.strptime.side_effect = datetime.strptime
                self.assertIsNone(precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path))
            fetch.assert_not_called()

            # 4. Stale (>48h) and cleared snapshots return None
            self.assertIsNone(
                estimate_offline_fatigue('TEST', path=status_path, now=datetime(2026, 12, 1, 12, 0, 0))
            )
            clear_fatigue_snapshot('TEST', path=status_path)
            self.assertIsNone(
                estimate_offline_fatigue('TEST', path=status_path, now=datetime(2026, 11, 28, 12, 0, 0))
            )

    def test_scheduler_precheck_boots_for_rest_area_soda_when_market_fails(self):
        """A market below the filter must not hold back the daily rest-area soda."""
        import os
        import tempfile
        from datetime import datetime
        from types import SimpleNamespace
        from module.resonance.market import (
            load_market_status, precheck_resonance_market, record_live_fatigue, rest_area_done_today,
            rest_area_soda_due,
        )

        data = _sample_data()
        parity = {'高利特产': {
            'buy': {'修格里城': {'price': 1000, 'variation': 100}},
            'sell': {'七号自由港': {'price': 2000, 'variation': 100}},
        }}
        config = SimpleNamespace(
            config_name='TEST', ResonanceTrade_MarketFilter='great',
            ResonanceTrade_MarketWaitMinutes=10, ResonanceTrade_RefreshProfile=False,
            ResonanceTrade_MarketOverflowProtect=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = os.path.join(tmp, 'missing-profile.json')
            status_path = os.path.join(tmp, 'market-status.json')
            daily_path = os.path.join(tmp, 'daily-state.json')
            record_live_fatigue('TEST', 890, path=status_path, now=datetime(2026, 12, 1, 12, 0, 0))

            # Fatigue 890 >= 300 and today's soda is untouched: boot instead of deferring.
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', return_value=parity), \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = datetime(2026, 12, 1, 12, 0, 0)
                clock.strptime.side_effect = datetime.strptime
                self.assertFalse(rest_area_done_today(path=daily_path))
                self.assertTrue(rest_area_soda_due(890, path=daily_path))
                booted = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
                record = load_market_status('TEST', path=status_path)
            self.assertIsNone(booted)
            self.assertEqual(record['status'], 'rest')

            # Once the drink is recorded for the day, the same market defers again.
            with open(daily_path, 'w', encoding='utf-8') as f:
                json.dump({'rest_area_date': '2026-12-01'}, f)
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', return_value=parity), \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = datetime(2026, 12, 1, 12, 0, 0)
                clock.strptime.side_effect = datetime.strptime
                self.assertFalse(rest_area_soda_due(890, path=daily_path))
                deferred = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
                record = load_market_status('TEST', path=status_path)
            self.assertEqual(deferred, datetime(2026, 12, 1, 12, 10, 0))
            self.assertEqual(record['status'], 'wait')

    def test_scheduler_precheck_boots_for_free_bento_when_market_fails(self):
        """Free bentos (05/12/18 slots) proactively boot when their threshold is met."""
        import os
        import tempfile
        from datetime import datetime
        from types import SimpleNamespace
        from module.resonance.market import (
            bento_done_for_slot, format_market_summary, load_market_status, precheck_resonance_market,
            record_live_fatigue,
        )

        data = _sample_data()
        parity = {'高利特产': {
            'buy': {'修格里城': {'price': 1000, 'variation': 100}},
            'sell': {'七号自由港': {'price': 2000, 'variation': 100}},
        }}
        config = SimpleNamespace(
            config_name='TEST', ResonanceTrade_MarketFilter='great',
            ResonanceTrade_MarketWaitMinutes=10, ResonanceTrade_RefreshProfile=False,
            ResonanceTrade_MarketOverflowProtect=True,
            ResonanceTrade_UseRestArea=True, ResonanceTrade_UseBento=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = os.path.join(tmp, 'missing-profile.json')
            status_path = os.path.join(tmp, 'market-status.json')
            daily_path = os.path.join(tmp, 'daily-state.json')
            with open(daily_path, 'w', encoding='utf-8') as f:
                json.dump({'rest_area_date': '2026-12-03'}, f)

            # Before 18:00 with soda already done: 120 < 180 defers; 200 >= 180 boots with status='bento'.
            t_mid = datetime(2026, 12, 3, 17, 25, 0)
            record_live_fatigue('TEST', 120, path=status_path, now=t_mid)
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', return_value=parity), \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = t_mid
                clock.strptime.side_effect = datetime.strptime
                res_low = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
            self.assertEqual(res_low, datetime(2026, 12, 3, 17, 35, 0))

            record_live_fatigue('TEST', 200, path=status_path, now=t_mid)
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', return_value=parity), \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = t_mid
                clock.strptime.side_effect = datetime.strptime
                res_boot = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
                rec_boot = load_market_status('TEST', path=status_path)
            self.assertIsNone(res_boot)
            self.assertEqual(rec_boot['status'], 'bento')
            self.assertEqual(format_market_summary(rec_boot)['badge'], '行情不足，先吃便当')

            # Mark :12 slot done -> defers before 18:00; rolls into :18 slot at 18:05 with threshold 60.
            with open(daily_path, 'w', encoding='utf-8') as f:
                json.dump({'rest_area_date': '2026-12-03', 'bento_slot': '2026-12-03:12'}, f)
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', return_value=parity), \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = t_mid
                clock.strptime.side_effect = datetime.strptime
                res_done = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
            self.assertEqual(res_done, datetime(2026, 12, 3, 17, 35, 0))

            t_eve = datetime(2026, 12, 3, 18, 5, 0)
            record_live_fatigue('TEST', 80, path=status_path, now=t_eve)
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', return_value=parity), \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = t_eve
                clock.strptime.side_effect = datetime.strptime
                self.assertFalse(bento_done_for_slot(path=daily_path))
                res_eve = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
                rec_eve = load_market_status('TEST', path=status_path)
            self.assertIsNone(res_eve)
            self.assertEqual(rec_eve['status'], 'bento')

            # Once :18 slot is done, or when UseBento=False, it defers normally.
            with open(daily_path, 'w', encoding='utf-8') as f:
                json.dump({'rest_area_date': '2026-12-03', 'bento_slot': '2026-12-03:18'}, f)
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', return_value=parity), \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = t_eve
                clock.strptime.side_effect = datetime.strptime
                res_eve_done = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
            self.assertEqual(res_eve_done, datetime(2026, 12, 3, 18, 15, 0))

            with open(daily_path, 'w', encoding='utf-8') as f:
                json.dump({'rest_area_date': '2026-12-03'}, f)
            config.ResonanceTrade_UseBento = False
            with patch('module.resonance.market.load_columba_data', return_value=data), \
                    patch('module.resonance.market.fetch_prices', return_value=parity), \
                    patch('module.resonance.market.datetime') as clock:
                clock.now.return_value = t_eve
                clock.strptime.side_effect = datetime.strptime
                res_disabled = precheck_resonance_market(
                    config, profile_path=profile_path, status_path=status_path, daily_state_path=daily_path)
            self.assertEqual(res_disabled, datetime(2026, 12, 3, 18, 15, 0))

    def test_market_status_persistence_webui_refresh_and_formatting(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        import os
        import tempfile
        from module.resonance.map_nav import MAP_COORDS_05X
        from module.resonance.market import (
            MAPPED_CITIES, build_market_status_record, format_market_summary, load_market_status,
            refresh_market_status_for_webui, save_market_status,
        )

        self.assertEqual(set(MAP_COORDS_05X.keys()), MAPPED_CITIES)

        with tempfile.TemporaryDirectory() as tmp:
            status_path = os.path.join(tmp, 'market_status.json')
            self.assertIsNone(load_market_status('TEST', path=status_path))

            sample_mq = {
                'index': 37.5,
                'live': 15300,
                'base': 12000,
                'good': 20800,
                'sort_by': 'general_profit_index',
                'route': '修格里城 -> 七号自由港',
            }
            rec_a = build_market_status_record(sample_mq, 'pass', 'good', fatigue=120)
            rec_b = build_market_status_record(sample_mq, 'wait', 'great', fatigue=250, next_check='2026-11-26 11:00:00')
            save_market_status('INST_A', rec_a, path=status_path)
            save_market_status('INST_B', rec_b, path=status_path)
            self.assertEqual(load_market_status('INST_A', path=status_path)['status'], 'pass')
            self.assertEqual(load_market_status('INST_B', path=status_path)['next_check'], '2026-11-26 11:00:00')

            data = _sample_data()
            for p in data['products']:
                if p['name'] == '高利特产':
                    p['sellPrices'] = {'七号自由港': 2000}
                elif p['name'] == '次利普货':
                    p['sellPrices'] = {'七号自由港': 2500}
                elif p['name'] == '红茶':
                    p['sellPrices'] = {'修格里城': 1000}
                elif p['name'] == '斑节虾':
                    p['sellPrices'] = {'修格里城': 1600}
            good_prices = {
                '高利特产': {'buy': {'修格里城': {'price': 800, 'variation': 80}}, 'sell': {'七号自由港': {'price': 2400, 'variation': 120}}},
                '次利普货': {'buy': {'修格里城': {'price': 1600, 'variation': 80}}, 'sell': {'七号自由港': {'price': 3000, 'variation': 120}}},
                '红茶': {'buy': {'汇流塔': {'price': 400, 'variation': 80}}, 'sell': {'修格里城': {'price': 1200, 'variation': 120}}},
                '斑节虾': {'buy': {'七号自由港': {'price': 640, 'variation': 80}}, 'sell': {'修格里城': {'price': 1920, 'variation': 120}}},
            }
            mid_prices = {
                '高利特产': {'buy': {'修格里城': {'price': 900, 'variation': 90}}, 'sell': {'七号自由港': {'price': 2200, 'variation': 110}}},
                '次利普货': {'buy': {'修格里城': {'price': 1800, 'variation': 90}}, 'sell': {'七号自由港': {'price': 2750, 'variation': 110}}},
                '红茶': {'buy': {'汇流塔': {'price': 450, 'variation': 90}}, 'sell': {'修格里城': {'price': 1100, 'variation': 110}}},
                '斑节虾': {'buy': {'七号自由港': {'price': 720, 'variation': 90}}, 'sell': {'修格里城': {'price': 1760, 'variation': 110}}},
            }
            prof = {'maxLot': 500, 'prestige': {'修格里城': 10, '七号自由港': 10, '海角城': 10}, 'roles': {}}
            r_pass = refresh_market_status_for_webui(
                'INST_UI',
                {'MarketFilter': 'good', 'SortBy': 'general_profit_index', 'RestockBooks': 0},
                profile=prof,
                prices=good_prices,
                data=data,
                status_path=status_path,
            )
            self.assertEqual(r_pass['status'], 'pass')
            self.assertEqual(load_market_status('INST_UI', path=status_path)['index'], 100.0)

            r_open = refresh_market_status_for_webui(
                'INST_OPEN',
                {'MarketFilter': 'all', 'SortBy': 'profit_per_fatigue', 'RestockBooks': 0},
                profile=prof,
                prices=mid_prices,
                data=data,
                status_path=status_path,
            )
            self.assertEqual(r_open['status'], 'open')

            parity_prices = {
                '高利特产': {'buy': {'修格里城': {'price': 1000, 'variation': 100}}, 'sell': {'七号自由港': {'price': 2000, 'variation': 100}}},
                '红茶': {'buy': {'汇流塔': {'price': 500, 'variation': 100}}, 'sell': {'修格里城': {'price': 1000, 'variation': 100}}},
            }
            r_wait = refresh_market_status_for_webui(
                'INST_WAIT',
                {'MarketFilter': 'good', 'SortBy': 'general_profit_index', 'RestockBooks': 0},
                profile=prof,
                prices=parity_prices,
                data=data,
                status_path=status_path,
            )
            self.assertEqual(r_wait['status'], 'wait')

            for st_rec in (
                rec_a,
                rec_b,
                build_market_status_record(sample_mq, 'overflow', 'good', fatigue=40),
                r_open,
            ):
                fmt = format_market_summary(st_rec)
                self.assertTrue(fmt['badge'])
                self.assertTrue(fmt['overview_line'])
                self.assertGreaterEqual(len(fmt['detail_lines']), 4)
