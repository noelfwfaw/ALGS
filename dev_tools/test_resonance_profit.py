from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

import numpy as np

from module.config import server


PASSENGER_FIXTURES = Path(__file__).parent / 'fixtures' / 'resonance' / 'passenger'


class TestResonanceProfit(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_day_key_and_parse_profit_text(self):
        from module.resonance.profit_log import parse_sell_profit_text, profit_day_key

        self.assertEqual(profit_day_key(datetime(2026, 11, 26, 4, 59)), '2026-11-25')
        self.assertEqual(profit_day_key(datetime(2026, 11, 26, 5, 0)), '2026-11-26')
        self.assertEqual(parse_sell_profit_text('+1,234,567'), 1234567)
        self.assertEqual(parse_sell_profit_text('5060085'), 5060085)
        self.assertEqual(parse_sell_profit_text('-45,600'), -45600)
        self.assertIsNone(parse_sell_profit_text(''))
        self.assertIsNone(parse_sell_profit_text('abc'))
        self.assertIsNone(parse_sell_profit_text('999999999'))

    def test_record_pruning_and_daily_trend_summary(self):
        from module.resonance.profit_log import (
            load_profit_days, record_trade_profit, summarize_profit_history,
        )

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profit_log.json')
            now = datetime(2026, 11, 26, 10, 0, 0)
            old_day = now - timedelta(days=30)
            day_m2 = now - timedelta(days=2)
            day_m1 = now - timedelta(days=1)

            record_trade_profit('TEST', 999999, '旧站', '旧站B', path=path, now=old_day)
            record_trade_profit('TEST', 1000000, '修格里城', '曼德矿场', path=path, now=day_m2)
            record_trade_profit('TEST', 1500000, '七号自由港', '修格里城', path=path, now=day_m1)
            record_trade_profit('TEST', 500000, '修格里城', '七号自由港', path=path, now=day_m1)
            record_trade_profit('TEST', 1200000, '阿妮塔发射中心', '曼德矿场', path=path, now=now)
            record_trade_profit('TEST', 300000, '曼德矿场', '修格里城', path=path, now=now)
            record_trade_profit('OTHER', 88888, '修格里城', '铁盟哨站', path=path, now=now)

            # Old day (31st day ago relative to `now`) is pruned once a newer trade writes
            days_test = load_profit_days('TEST', path=path)
            self.assertEqual(len(days_test), 3)
            self.assertNotIn(old_day.strftime('%Y-%m-%d'), days_test)
            self.assertEqual(len(load_profit_days('OTHER', path=path)), 1)

            summary = summarize_profit_history('TEST', path=path, now=now)
            self.assertEqual(summary['today_key'], '2026-11-26')
            self.assertEqual(summary['today_total'], 1500000)
            self.assertEqual(summary['today_count'], 2)
            self.assertEqual(summary['today_avg'], 750000)
            self.assertEqual(summary['today_delta'], -500000)
            self.assertEqual(summary['today_pct'], -25.0)
            self.assertIn('▼ -500,000 (-25.0%)', summary['today_delta_text'])
            self.assertIn('今日利润 1,500,000', summary['overview_line'])
            self.assertEqual(summary['active_days'], 3)
            self.assertEqual(summary['count_30d'], 5)
            self.assertEqual(summary['total_30d'], 4500000)
            self.assertEqual(summary['best_day'], ('2026-11-25', 2000000))

            # Newest -> oldest rows: today (-25%), yesterday (+100%), day-2 (—)
            rows = summary['daily_rows']
            self.assertEqual([r['date'] for r in rows], ['2026-11-26', '2026-11-25', '2026-11-24'])
            self.assertEqual(rows[1]['delta'], 1000000)
            self.assertEqual(rows[1]['pct'], 100.0)
            self.assertIsNone(rows[2]['delta'])
            self.assertEqual(rows[2]['delta_text'], '—')
            self.assertEqual(summary['today_trades'][0]['from'], '曼德矿场')

    def test_restock_usage_summary_respects_windows_and_missing_values(self):
        from module.resonance.profit_log import (
            load_profit_days, record_trade_profit, summarize_profit_history, summarize_restock_usage,
        )

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profit_log.json')
            now = datetime(2026, 11, 26, 10, 0)
            record_trade_profit('TEST', 100, path=path, now=now - timedelta(days=30), restock_used=99)
            record_trade_profit('TEST', 100, path=path, now=now - timedelta(days=2), restock_used=7)
            record_trade_profit('TEST', 100, path=path, now=now - timedelta(days=1))
            record_trade_profit('TEST', 100, path=path, now=now - timedelta(days=29), restock_used=5)
            record_trade_profit('TEST', 100, path=path, now=datetime(2026, 11, 26, 4, 59), restock_used=2)
            record_trade_profit('TEST', 100, path=path, now=now, restock_used=3)
            record_trade_profit('TEST', 100, path=path, now=now, restock_used=0)
            record_trade_profit('TEST', 100, path=path, now=now)

            summary = summarize_profit_history('TEST', path=path, now=now)
            self.assertEqual(summary['today_restock'], {
                'total': 3, 'text': '3（仅已记录，缺 1 笔）', 'known_count': 2, 'unknown_count': 1,
            })
            self.assertEqual(summary['restock_30d'], {
                'total': 17, 'text': '17（仅已记录，缺 2 笔）', 'known_count': 5, 'unknown_count': 2,
            })
            self.assertNotIn('restock_used', summary['today_trades'][0])
            self.assertEqual(summary['today_trades'][1]['restock_used'], 0)
            self.assertNotIn((now - timedelta(days=30)).strftime('%Y-%m-%d'), load_profit_days('TEST', path=path))

        self.assertEqual(summarize_restock_usage([])['text'], '0')
        self.assertEqual(summarize_restock_usage([{'restock_used': 0}])['text'], '0')

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profit_log.json')
            now = datetime(2026, 11, 26, 10, 0)
            record_trade_profit('TEST', 100, path=path, now=now)
            record_trade_profit('TEST', 100, path=path, now=now - timedelta(days=1))
            summary = summarize_profit_history('TEST', path=path, now=now)
            self.assertEqual(summary['today_restock'], {
                'total': None, 'text': '—', 'known_count': 0, 'unknown_count': 1,
            })
            self.assertEqual(summary['restock_30d'], {
                'total': None, 'text': '—', 'known_count': 0, 'unknown_count': 2,
            })

    def test_failed_buy_restock_event_is_counted_without_profit_trade(self):
        from module.resonance.profit_log import (
            load_profit_days, record_restock_usage, record_trade_profit, summarize_profit_history,
        )

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profit_log.json')
            now = datetime(2026, 11, 26, 10, 0)
            record_restock_usage('TEST', 4, '阿妮塔发射中心', '岚心城', path=path, now=now)
            record_trade_profit('TEST', 100, path=path, now=now, restock_used=3)

            summary = summarize_profit_history('TEST', path=path, now=now)
            self.assertEqual(summary['today_count'], 1)
            self.assertEqual(summary['today_total'], 100)
            self.assertEqual(summary['today_restock'], {
                'total': 7, 'text': '7', 'known_count': 2, 'unknown_count': 0,
            })
            day = load_profit_days('TEST', path=path)['2026-11-26']
            self.assertEqual(day['restock_events'][0]['used'], 4)

    def test_passenger_popup_replay_records_once_before_close(self):
        from module.base.utils import load_image
        from module.resonance import resonance_ui
        from module.resonance.ocr import get_resonance_ocr
        from module.resonance.profit_log import record_trade_profit, summarize_profit_history

        if not get_resonance_ocr().available():
            self.skipTest('Resonance ONNX OCR unavailable')
        animating = load_image(PASSENGER_FIXTURES / 'settlement_animating.png')
        settled = load_image(PASSENGER_FIXTURES / 'settlement_8482.png')
        larger = load_image(PASSENGER_FIXTURES / 'settlement_89377.png')
        wide_ticket = load_image(PASSENGER_FIXTURES / 'settlement_564723_synthetic.png')
        leaflet = load_image(PASSENGER_FIXTURES / 'leaflet_report.png')
        exit_hint = load_image(resonance_ui.TAP_BLANK_EXIT.file)
        self.assertTrue(resonance_ui.PASSENGER_REVENUE.match(animating, offset=(5, 5)))
        self.assertIsNone(resonance_ui.read_passenger_revenue(animating))
        self.assertEqual(resonance_ui.read_passenger_revenue(larger), 89377)

        # Dropped thousands comma (e.g. `1,033555` or `1955,731`) still verifies exact sum.
        with patch.object(resonance_ui.PASSENGER_TOTAL_OCR, 'ocr', return_value='1,955,731'), \
                patch.object(resonance_ui.PASSENGER_INCOME_OCR, 'ocr', return_value=['922,176', '1,033555']):
            self.assertEqual(resonance_ui.read_passenger_revenue(settled), 1955731)
        with patch.object(resonance_ui.PASSENGER_TOTAL_OCR, 'ocr', return_value='1955,731'), \
                patch.object(resonance_ui.PASSENGER_INCOME_OCR, 'ocr', return_value=['922,176', '1,033,555']):
            self.assertEqual(resonance_ui.read_passenger_revenue(settled), 1955731)
        with patch.object(resonance_ui.PASSENGER_TOTAL_OCR, 'ocr', return_value='1,955,731'), \
                patch.object(resonance_ui.PASSENGER_INCOME_OCR, 'ocr', return_value=['922,17', '1,033,555']):
            self.assertIsNone(resonance_ui.read_passenger_revenue(settled))
        # Real 2026-12-23 12:42 leg 2: gold animated glare turned `1,962,663` into
        # `1,962,063` / `1,962653` / `1,96263` while clean white breakdowns stayed exact (`922,176 + 1,040,487`).
        for glitched_total in ('1,962,063', '1,962653', '1,96263'):
            with patch.object(resonance_ui.PASSENGER_TOTAL_OCR, 'ocr', return_value=glitched_total), \
                    patch.object(resonance_ui.PASSENGER_INCOME_OCR, 'ocr', return_value=['922,176', '1,040,487']):
                self.assertEqual(resonance_ui.read_passenger_revenue(settled), 1962663)
        # Still reject unrelated/animating totals whose sum is off by >1 digit.
        with patch.object(resonance_ui.PASSENGER_TOTAL_OCR, 'ocr', return_value='1,962,003'), \
                patch.object(resonance_ui.PASSENGER_INCOME_OCR, 'ocr', return_value=['922,176', '1,040,487']):
            self.assertIsNone(resonance_ui.read_passenger_revenue(settled))
        with patch.object(resonance_ui.PASSENGER_TOTAL_OCR, 'ocr', return_value='1,190,733'), \
                patch.object(resonance_ui.PASSENGER_INCOME_OCR, 'ocr', return_value=['922,176', '1,040,487']):
            self.assertIsNone(resonance_ui.read_passenger_revenue(settled))

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profit_log.json')
            journal_file = Path(tmp) / 'passenger.json'
            journal = {'day': '2026-11-26', 'leg': 0, 'origin': '修格里城', 'target': '曼德矿场', 'ready': True}
            journal_file.write_text(json.dumps(journal), encoding='utf-8')
            now = datetime(2026, 11, 26, 23, 50)
            actions = []

            def record(*args, **kwargs):
                actions.append('write')
                return record_trade_profit(*args, path=path, now=now, **kwargs)

            def replay(frames, transit=False):
                frames = iter(frames)
                ui = resonance_ui.ResonanceUI.__new__(resonance_ui.ResonanceUI)
                ui.config = Mock(config_name='TEST')
                ui.device = Mock(image=next(frames))
                ui.get_interval_timer = Mock()
                ui.get_interval_timer.return_value.reached.return_value = True
                ui.appear = lambda btn, interval=0, **kwargs: btn.match(ui.device.image, **kwargs)

                def click(btn, interval, **kwargs):
                    if ui.appear(btn, **kwargs):
                        actions.append('close')
                        return True
                    return False

                ui.appear_then_click = Mock(side_effect=click)

                def loop(timeout, skip_first=True):
                    if skip_first:
                        yield ui.device.image
                    for frame in frames:
                        ui.device.image = frame
                        yield frame

                ui.loop = loop
                self.assertTrue(ui.handle_transit_recovery(resonance_ui._TransitBrakeRecovery())
                                if transit else ui.handle_reward_popup())
                return ui

            with patch('module.resonance.passenger_state.passenger_path', return_value=journal_file), \
                    patch.object(resonance_ui, 'Timer') as timer, \
                    patch.object(resonance_ui, 'record_trade_profit', side_effect=record) as writer:
                timer.return_value.start.return_value.reached.return_value = True
                replay([leaflet])
                replay([animating, animating])
                writer.assert_not_called()
                actions.clear()
                ui = replay([animating, settled, settled])
                writer.assert_called_once_with(
                    'TEST', 8482, from_city='修格里城', to_city='曼德矿场', passenger_leg='2026-11-26:0',
                )
                self.assertEqual(actions, ['write', 'close'])
                ui.appear_then_click.assert_called_once_with(resonance_ui.PASSENGER_REVENUE, offset=(5, 5), interval=2)

                # A fresh UI reopens the same report across the reporting day boundary.
                now = datetime(2026, 11, 27, 5, 1)
                replay([settled, settled])
                journal_file.write_text(json.dumps(dict(journal, leg=1)), encoding='utf-8')
                actions.clear()
                ui = replay([exit_hint, wide_ticket, wide_ticket], transit=True)
                self.assertEqual(actions, ['write', 'close'])
                self.assertEqual(ui.appear_then_click.call_args[0][0], resonance_ui.PASSENGER_REVENUE)
                journal_file.write_text('{}', encoding='utf-8')
                replay([settled, settled])
                self.assertEqual(writer.call_count, 3)
                ui = replay([exit_hint, exit_hint], transit=True)
                self.assertEqual(ui.appear_then_click.call_args[0][0], resonance_ui.TAP_BLANK_EXIT)

            summary = summarize_profit_history('TEST', path=path, now=now)
            self.assertEqual(summary['today_total'], 564723)
            self.assertEqual(summary['count_30d'], 2)
            self.assertEqual(summary['passenger_30d'], 8482 + 564723)
            self.assertEqual(summary['daily_rows'][0]['delta'], 564723 - 8482)

    def test_prison_profit_rolls_over_at_0500_and_expires_after_30_days(self):
        from module.resonance.profit_log import record_trade_profit, summarize_profit_history

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profit_log.json')
            reset = datetime(2026, 11, 26, 5)
            before_reset = reset - timedelta(minutes=1)
            record_trade_profit('TEST', 90000, path=path, now=reset - timedelta(days=30), prison_order='牛仔布')
            record_trade_profit('TEST', 1000, path=path, now=before_reset - timedelta(days=1))
            record_trade_profit('TEST', 24381, path=path, now=before_reset, prison_order='牛仔布')
            record_trade_profit('TEST', 24381, path=path, now=before_reset, prison_order='牛仔布')
            self.assertEqual(summarize_profit_history('TEST', path=path, now=before_reset)['today_prison'], 48762)

            summary = summarize_profit_history('TEST', path=path, now=reset)
            self.assertEqual(summary['today_prison'], 0)
            self.assertEqual(summary['prison_30d'], 48762)
            self.assertEqual(summary['total_30d'], 49762)
            self.assertEqual([row['prison_total'] for row in summary['daily_rows']], [48762, 0])

            record_trade_profit('TEST', 80838, path=path, now=reset, prison_order='纯棉布料')
            summary = summarize_profit_history('TEST', path=path, now=reset)
            self.assertEqual(summary['today_total'], 80838)
            self.assertEqual(summary['today_prison'], 80838)
            self.assertEqual(summary['prison_30d'], 129600)
            self.assertEqual(summary['today_restock']['unknown_count'], 0)
            self.assertIn('监狱 80,838', summary['overview_line'])

    def test_profit_panel_renders_caravan_passenger_prison_and_book_columns(self):
        from module.resonance.profit_log import record_trade_profit, summarize_profit_history

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profit_log.json')
            now = datetime(2026, 11, 26, 10, 0)
            record_trade_profit('TEST', 100, path=path, now=now, restock_used=0)
            record_trade_profit('TEST', 200, path=path, now=now)
            record_trade_profit('TEST', 8482, '修格里城', '曼德矿场', path=path, now=now, passenger_leg='2026-11-26:0')
            record_trade_profit('TEST', 24381, path=path, now=now, prison_order='牛仔布')
            summary = summarize_profit_history('TEST', path=path, now=now)
            self.assertEqual(summary['today_total'], 33163)
            self.assertEqual(summary['today_count'], 4)
            self.assertEqual(summary['today_passenger'], 8482)
            self.assertIn('其中客运 8,482', summary['overview_line'])

            import sys
            import PIL.Image
            real_pil = sys.modules['PIL']
            real_image = sys.modules['PIL.Image']
            from module.webui import app as webui_app
            self.addCleanup(sys.modules.__setitem__, 'PIL', real_pil)
            self.addCleanup(sys.modules.__setitem__, 'PIL.Image', real_image)
            gui = webui_app.AlasGUI.__new__(webui_app.AlasGUI)
            with patch.object(webui_app, 'clear'), \
                    patch.object(webui_app, 'use_scope'), \
                    patch.object(webui_app, 'put_html') as put_html, \
                    patch.object(webui_app, 'put_text') as put_text, \
                    patch.object(webui_app, 'put_collapse'), \
                    patch.object(webui_app, 'put_table') as put_table:
                gui._render_resonance_profit_body(summary)

            rows, = put_table.call_args_list[0][0]
            self.assertEqual([row[4] for row in rows], ['—', '—', '—', '0'])
            self.assertEqual(rows[0][1:4], ['监狱', '牛仔布', '+24,381'])
            self.assertEqual(rows[1][1:4], ['客运', '修格里城 -> 曼德矿场', '+8,482'])
            self.assertEqual([row[1] for row in rows[2:]], ['跑商', '跑商'])
            self.assertEqual(put_table.call_args_list[0][1]['header'], ['时间', '类型', '路线 / 订单', '单次收益', '进货书用量'])
            daily_rows, = put_table.call_args_list[1][0]
            self.assertEqual(daily_rows[0][2:6], ['33,163', '300', '8,482', '24,381'])
            self.assertEqual(put_table.call_args_list[1][1]['header'][3:6], ['跑商', '客运', '监狱'])
            self.assertIn('其中客运：8,482', put_html.call_args_list[0][0][0])
            self.assertIn(
                call('今日进货书：0（仅已记录，缺 1 笔） ｜ 近30天进货书：0（仅已记录，缺 1 笔）'),
                put_text.call_args_list,
            )

    def test_daily_known_metrics_include_legacy_and_exceptional_settlements(self):
        from module.resonance.profit_log import load_profit_days, record_restock_usage, record_trade_profit
        from module.resonance.profit_log import summarize_profit_history

        now = datetime(2026, 12, 10, 12)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profit.json')
            record_trade_profit('TEST', 100, '甲城', '乙城', path=path, now=now)
            record_trade_profit('TEST', 200, '甲城', '乙城', path=path, now=now, restock_used=2,
                                leg={'status': 'normal', 'fatigue_used': 83, 'fatigue_source': 'counter_delta'})
            record_trade_profit('TEST', 300, '甲城', '乙城', path=path, now=now, estimated=True, restock_used=0,
                                leg={'status': 'abnormal', 'reasons': ['resumed', 'timeout']})
            record_trade_profit('TEST', 500, path=path, now=now, prison_order='法兰绒', prison_order_type='weekly')
            record_restock_usage('TEST', 1, path=path, now=now)
            rows = summarize_profit_history('TEST', path=path, now=now)['daily_rows']
            self.assertEqual(rows[0]['caravan_actual_profit'], 300)
            self.assertEqual(rows[0]['caravan_estimated_profit'], 300)
            self.assertEqual(rows[0]['caravan_restock']['total'], 3)
            self.assertEqual(rows[0]['caravan_fatigue'], {'total': 83, 'known_count': 1, 'unknown_count': 2})
            state = load_profit_days('TEST', path=path)[rows[0]['date']]['trades']
            self.assertNotIn('leg', state[0])
            self.assertEqual(state[2]['leg']['reasons'], ['resumed', 'timeout'])
            self.assertEqual(state[3]['order_type'], 'weekly')

    def test_read_sell_profit_and_caravan_recording(self):
        from module.resonance.caravan import PROFIT_OCR, ResonanceCaravan, read_sell_profit

        self.assertIsNone(read_sell_profit(None))
        pos_img = np.full((720, 1280, 3), 240, dtype=np.uint8)
        red_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        red_img[534:566, 1050:1255] = (230, 60, 60)

        with patch.object(PROFIT_OCR, 'ocr', return_value=['+1693807']):
            self.assertEqual(read_sell_profit(pos_img), 1693807)
        with patch.object(PROFIT_OCR, 'ocr', return_value=['-12500']):
            self.assertEqual(read_sell_profit(pos_img), -12500)
        with patch.object(PROFIT_OCR, 'ocr', return_value=['12500']):
            self.assertEqual(read_sell_profit(red_img), -12500)

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = Mock(config_name='TEST')
        caravan.sell_all = Mock(side_effect=[True, True, False])
        state = {'bought_city': '阿妮塔发射中心', 'expected_profit': 1500000}

        with patch('module.resonance.caravan.record_trade_profit') as rec:
            caravan._last_sell_image = pos_img
            with patch.object(PROFIT_OCR, 'ocr', return_value=['+1693807']):
                self.assertTrue(caravan._sell_and_record_profit('曼德矿场', state, raise_target=20))
            rec.assert_called_once_with(
                'TEST', 1693807, from_city='阿妮塔发射中心', to_city='曼德矿场', estimated=False, restock_used=None,
            )
            rec.reset_mock()

            # Falls back to expected_profit when OCR returns None
            caravan._last_sell_image = pos_img
            with patch.object(PROFIT_OCR, 'ocr', return_value=['']):
                self.assertTrue(caravan._sell_and_record_profit('曼德矿场', state, raise_target=0))
            rec.assert_called_once_with(
                'TEST', 1500000, from_city='阿妮塔发射中心', to_city='曼德矿场', estimated=True, restock_used=None,
            )
            rec.reset_mock()

            # Skipped sell does not record
            self.assertFalse(caravan._sell_and_record_profit('曼德矿场', state, raise_target=0))
            rec.assert_not_called()
