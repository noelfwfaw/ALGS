"""Tests for consolidated per-instance Resonance state store and legacy migration."""

import json
import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from module.config import server

server.set_server('resonance')

from module.resonance import (
    dispatch_stock,
    fatigue,
    local_shop,
    market,
    material_plan,
    passenger_state,
    prison_state,
    profile as res_profile,
    profit_log,
    smart_state,
    state_store,
    trade_state,
    wilderness_recycle,
    winter_tower_state,
)


class ResonanceStateStoreTest(unittest.TestCase):
    def test_all_sections_share_one_instance_file(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            base = Path(tmp)
            for mod, attr, val in (
                (state_store, 'STATE_DIR', base),
                (winter_tower_state, 'WINTER_TOWER_STATE_DIR', base),
                (dispatch_stock, '_DEFAULT_STOCK_PATH', base / 'resonance_dispatch_stock.json'),
                (dispatch_stock, 'STOCK_PATH', base / 'resonance_dispatch_stock.json'),
                (wilderness_recycle, '_DEFAULT_GARBAGE_STATE_PATH', str(base / 'resonance_wilderness_recycle.json')),
                (wilderness_recycle, 'GARBAGE_STATE_PATH', str(base / 'resonance_wilderness_recycle.json')),
                (smart_state, '_DEFAULT_SMART_STATE_PATH', str(base / 'resonance_smart_state.json')),
                (smart_state, 'SMART_STATE_PATH', str(base / 'resonance_smart_state.json')),
                (profit_log, '_DEFAULT_PROFIT_LOG_PATH', str(base / 'resonance_profit_log.json')),
                (profit_log, 'PROFIT_LOG_PATH', str(base / 'resonance_profit_log.json')),
                (fatigue, '_DEFAULT_DAILY_STATE_PATH', str(base / 'resonance_daily_state.json')),
                (fatigue, 'DAILY_STATE_PATH', str(base / 'resonance_daily_state.json')),
                (res_profile, '_DEFAULT_PROFILE_CACHE_PATH', str(base / 'resonance_profile.json')),
                (res_profile, 'PROFILE_CACHE_PATH', str(base / 'resonance_profile.json')),
                (market, '_DEFAULT_MARKET_STATUS_PATH', str(base / 'resonance_market_status.json')),
                (market, 'MARKET_STATUS_PATH', str(base / 'resonance_market_status.json')),
                (market, '_DEFAULT_MARKET_HISTORY_PATH', str(base / 'resonance_market_history.json')),
                (market, 'MARKET_HISTORY_PATH', str(base / 'resonance_market_history.json')),
                (market, '_DEFAULT_DAILY_STATE_PATH', str(base / 'resonance_daily_state.json')),
                (market, 'DAILY_STATE_PATH', str(base / 'resonance_daily_state.json')),
                (market, '_DEFAULT_PROFILE_CACHE_PATH', str(base / 'resonance_profile.json')),
                (market, 'PROFILE_CACHE_PATH', str(base / 'resonance_profile.json')),
                (trade_state, 'STATE_DIR', base),
                (trade_state, '_DEFAULT_TRADE_STATE_PATH', str(base / 'resonance_trade_state.json')),
                (trade_state, 'TRADE_STATE_PATH', str(base / 'resonance_trade_state.json')),
                (prison_state, 'STATE_DIR', base),
                (passenger_state, 'STATE_DIR', base),
                (material_plan, 'STATE_DIR', base),
                (local_shop, 'STATE_DIR', base),
            ):
                stack.enter_context(patch.object(mod, attr, val))
            now = datetime(2026, 12, 26, 13, 0, 0)
            cfg = '雷索纳斯'

            state_store.save_section(cfg, 'aquarium', {'day': '2026-12-26'})
            state_store.save_section(cfg, 'volleyball', {'day': '2026-12-26', 'matches': 3})
            fatigue.mark_rest_area_done(now=now, config_name=cfg)
            fatigue.mark_bento_done(now=now, config_name=cfg)
            self.assertTrue(dispatch_stock.save_dispatch_stock(
                cfg, None, {'day': '2026-12-26', 'stock': {'drill': 1, 'enhance': 2, 'collect': 3, 'materialize': 4}}
            ))
            local_shop.save_local_shop_state(cfg, {'week': '2026-12-21', 'cities': ['修格里城']})
            market.save_market_status(cfg, {'status': 'open', 'index': 12.5, 'source': 'manual'})
            market.record_market_history(cfg, 'smart_cycle', {'excess_pct': 10.0, 'live': 5000, 'base': 4500, 'index': 11.0}, now=now)
            material_plan.save_progress(cfg, {'materials': {'GoldPart': {'owned': 3, 'day': '2026-12-26'}}})
            state_store.save_section(cfg, 'passenger', {'day': '2026-12-26', 'leg': 2})
            prison_state.save_prison_state(cfg, {'workshops': {}, 'raw_workshops': {}, 'summary': {'level': 28}})
            res_profile.save_profile({'maxLot': 1095, 'prestige': {'修格里城': 20}}, config_name=cfg)
            profit_log.record_trade_profit(cfg, 123456, from_city='海角城', to_city='修格里城', now=now)
            smart_state.update_smart_books(cfg, 120)
            tpath = trade_state.trade_state_path(cfg)
            trade_state.save_trade_state('海角城', '修格里城', expected_profit=1000, path=tpath)
            wilderness_recycle.mark_garbage_cleaned(cfg, now=now)
            winter_tower_state.save_winter_tower_state(cfg, {'day': '2026-12-26', 'runs': 1})
            winter_tower_state.save_winter_tower_memory(cfg, {'run_id': 'abc'})

            json_files = sorted(p.name for p in base.glob('*.json'))
            self.assertEqual(json_files, ['resonance_雷索纳斯.json'])

            self.assertTrue(fatigue.is_rest_area_done_today(now=now, config_name=cfg))
            self.assertTrue(market.rest_area_done_today(now=now, config_name=cfg))
            self.assertTrue(market.bento_done_for_slot(now=now, config_name=cfg))
            self.assertEqual(dispatch_stock.load_dispatch_stock(cfg)['stock']['drill'], 1)
            self.assertEqual(local_shop.load_local_shop_state(cfg)['cities'], ['修格里城'])
            self.assertEqual(market.load_market_status(cfg)['status'], 'open')
            self.assertEqual(market.load_market_history(cfg, 'smart_cycle', now=now), [5000])
            self.assertEqual(material_plan.load_progress(cfg)['materials']['GoldPart']['owned'], 3)
            self.assertEqual(passenger_state.passenger_state(cfg)['leg'], 2)
            self.assertEqual(prison_state.load_prison_state(cfg)['summary']['level'], 28)
            self.assertEqual(res_profile.load_profile(config_name=cfg)['maxLot'], 1095)
            self.assertEqual(profit_log.summarize_profit_history(cfg, now=now)['today_total'], 123456)
            self.assertEqual(smart_state.load_smart_state(cfg)['owned_books'], 120)
            self.assertEqual(trade_state.load_trade_state(tpath)['target_city'], '修格里城')
            self.assertTrue(wilderness_recycle.is_garbage_cleaned_today(cfg, now=now))
            self.assertEqual(winter_tower_state.load_winter_tower_state(cfg)['runs'], 1)
            self.assertEqual(winter_tower_state.load_winter_tower_memory(cfg)['run_id'], 'abc')

            # Clearing trade_state & winter_tower_mem only clears those sections, never sibling sections.
            trade_state.clear_trade_state(tpath)
            winter_tower_state.clear_winter_tower_memory(cfg)
            self.assertEqual(trade_state.load_trade_state(tpath), {})
            self.assertEqual(winter_tower_state.load_winter_tower_memory(cfg), {})
            self.assertEqual(prison_state.load_prison_state(cfg)['summary']['level'], 28)

    def test_migrate_resonance_state_merges_and_cleans_legacy_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / 'resonance_aquarium_雷索纳斯.json').write_text('{"day": "2026-12-14"}', encoding='utf-8')
            (base / 'resonance_material_planner_雷索纳斯.json').write_text(
                '{"materials": {}, "day": "2026-12-24"}', encoding='utf-8'
            )
            (base / 'resonance_material_planner_雷索纳斯.recheck').write_text('tok123', encoding='utf-8')
            (base / 'resonance_dispatch_stock.json').write_text(
                json.dumps({'雷索纳斯': {'day': '2026-12-24', 'stock': {'drill': 5}}}, ensure_ascii=False),
                encoding='utf-8',
            )
            (base / 'resonance_wilderness_recycle.json').write_text(
                json.dumps({'雷索纳斯': '2026-12-23', 'other': '2026-12-22'}, ensure_ascii=False),
                encoding='utf-8',
            )
            (base / 'resonance_daily_state.json').write_text('{"rest_area_date": "2026-12-23"}', encoding='utf-8')
            (base / 'resonance_profile.json').write_text('{"maxLot": 1095}', encoding='utf-8')

            migrated = state_store.migrate_resonance_state(
                '雷索纳斯', state_dir=base, remove_legacy=True, remove_global=True
            )
            self.assertIn('aquarium', migrated)
            self.assertIn('material_planner.recheck', migrated)
            self.assertIn('dispatch_stock', migrated)
            self.assertIn('daily', migrated)
            self.assertIn('profile', migrated)

            data = json.loads((base / 'resonance_雷索纳斯.json').read_text(encoding='utf-8'))
            self.assertEqual(data['aquarium'], {'day': '2026-12-14'})
            self.assertEqual(data['material_planner']['recheck_token'], 'tok123')
            self.assertEqual(data['dispatch_stock']['stock']['drill'], 5)
            self.assertEqual(data['wilderness_recycle'], '2026-12-23')
            self.assertEqual(data['daily'], {'rest_area_date': '2026-12-23'})
            self.assertEqual(data['profile'], {'maxLot': 1095})

            # Single-instance & empty shared legacy files are removed; other profile's entry is preserved.
            self.assertFalse((base / 'resonance_aquarium_雷索纳斯.json').exists())
            self.assertFalse((base / 'resonance_material_planner_雷索纳斯.recheck').exists())
            self.assertFalse((base / 'resonance_dispatch_stock.json').exists())
            self.assertFalse((base / 'resonance_daily_state.json').exists())
            self.assertFalse((base / 'resonance_profile.json').exists())
            remaining = json.loads((base / 'resonance_wilderness_recycle.json').read_text(encoding='utf-8'))
            self.assertEqual(remaining, {'other': '2026-12-22'})


if __name__ == '__main__':
    unittest.main()
