"""Offline regressions for WebUI translations and live panel rendering."""

import unittest
from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

from module.webui import lang


class WebuiLangReloadTest(unittest.TestCase):
    def test_algs_labels_preserve_config_identifiers(self):
        from module.webui import app
        from pywebio.input import select

        for language in lang.LANGUAGES:
            strings = lang._load(language)
            self.assertEqual(strings['Menu.Alas.name'], 'AlGS')
            self.assertTrue(strings['Task.Alas.name'].startswith('AlGS'))

        with patch.object(app, 'alas_template', return_value=['template-alas', 'template-mod']), \
                patch.object(app, 'alas_instance', return_value=['alas', 'algs2']):
            self.assertEqual(app._unused_config_name(), 'AlGS3')
            field = select(name='copy_from', options=app._copy_from_options(), value='template-alas')
            options = field['item_spec']['options']
            self.assertEqual([o['label'] for o in options], ['template-AlGS', 'template-mod', 'alas', 'algs2'])
            self.assertEqual([o['value'] for o in options if o.get('selected')], ['template-alas'])

    def test_dispatch_inventory_shows_four_materials_in_each_language(self):
        from module.resonance.dispatch_stock import DISPATCH_MATERIALS
        from module.webui.app import AlasGUI

        prefix = 'Gui.ResonanceDispatchStock.'
        day = '2026-12-07'
        record = dict(day=day, stock=dict(zip(DISPATCH_MATERIALS, (0, 4849, 14721, 26714))),
                      calibrated_at='2026-12-07T05:04:00+08:00', updated_at='2026-12-07T09:09:00+08:00')
        for language in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            strings = lang._load(language)
            with self.subTest(language=language), \
                    patch('module.webui.app.t', side_effect=lambda key, **kw: strings[key].format(**kw)), \
                    patch('module.webui.app.clear'), patch('module.webui.app.use_scope', return_value=nullcontext()), \
                    patch('module.webui.app.put_table') as table, patch('module.webui.app.put_text') as label:
                AlasGUI._render_resonance_dispatch_stock(None, day, None)
                table.assert_not_called()
                label.assert_called_once_with(strings[prefix + 'Empty'])
                label.reset_mock()
                AlasGUI._render_resonance_dispatch_stock(None, day, record)
                rows = table.call_args[0][0]
                self.assertEqual([row[0] for row in rows], [strings[prefix + key] for key in DISPATCH_MATERIALS])
                self.assertEqual([row[1] for row in rows], ['0', '4,849', '14,721', '26,714'])
                self.assertIn('05:04:00+08:00', label.call_args_list[0][0][0])
                self.assertIn('09:09:00+08:00', label.call_args_list[1][0][0])
                AlasGUI._render_resonance_dispatch_stock(None, '2026-12-08', record)
                self.assertEqual(label.call_args[0][0], strings[prefix + 'Uncertain'])

    def test_resonance_panels_keep_their_foldouts_during_polling(self):
        from module.resonance import prison_state, profit_log
        from module.webui.app import AlasGUI
        from pywebio.io_ctrl import scope2dom
        from pywebio.session.base import Session

        titles = {
            'zh-CN': ('整顿中心状态（订单与在产）', '原料平衡检测'),
            'zh-TW': ('整頓中心狀態（訂單與在產）', '原料平衡檢測'),
            'en-US': ('Reforming Center status (orders and production)', 'Raw material balance'),
            'ja-JP': ('整頓センターの状況（注文と生産）', '原材料の需給バランス'),
        }
        state = {}
        prison_state.record_raw_stock(state, {'棉花': 0}, now=1000)
        prison_state.record_raw_batch(state, 'plant', '棉花', 0, speed=(6, 1), now=1000)
        prison_state.record_workshop_batch(state, 0, '纯棉布料', 16, 'short', 120, now=1000, raw_inputs={'棉花': 8})
        prison_state.record_daily_orders(state, [{'name': '纯棉布料', 'amount': 16}], now=1000)
        prison_state.record_weekly_orders(state, [SimpleNamespace(name='冲锋衣', total=10)], now=1000)
        updated_state = deepcopy(state)
        prison_state.record_raw_stock(updated_state, {'棉花': 1234}, now=1010)
        prison_body = scope2dom('resonance_prison_body')
        balance_body = scope2dom('resonance_raw_balance_body')

        for language, expected_titles in titles.items():
            session = Session({})
            gui = AlasGUI.__new__(AlasGUI)
            gui.alas_name, gui.visible, gui.page = 'test_instance', True, 'ResonancePrison'
            gui.task_handler = Mock()
            with self.subTest(language=language), \
                    patch('pywebio.session.get_session_implement', return_value=Session), \
                    patch.object(Session, 'get_current_session', return_value=session), \
                    patch.object(Session, 'get_current_task_id', return_value='test'), \
                    patch.object(session, 'send_task_command') as send, \
                    patch.object(lang, 'dic_lang', {language: lang._load(language)}), \
                    patch.object(lang, 'LANG', language), \
                    patch.object(prison_state, 'load_prison_state',
                                 side_effect=[state, state, updated_state, updated_state]), \
                    patch.object(profit_log, 'summarize_profit_history',
                                 side_effect=[{'today_prison': amount} for amount in (24381, 24381, 24381, 0)]), \
                    patch.object(prison_state.time, 'time', return_value=1010):
                gui._init_resonance_prison_card()
                commands = [call[0][0] for call in send.call_args_list]
                outputs = [cmd['spec'] for cmd in commands if cmd['command'] == 'output']
                for card, title, body in zip(outputs[:2], expected_titles, (prison_body, balance_body)):
                    foldout, = card['contents']
                    self.assertIn('<summary>{{title}}</summary>', foldout['template'])
                    self.assertEqual(foldout['data']['title'], title)
                    self.assertIs(foldout['data']['open'], False)
                    inner, = foldout['data']['contents']
                    self.assertEqual('#' + inner['dom_id'], body)
                prison_outputs = [spec for spec in outputs if spec['scope'] == prison_body]
                balance_outputs = [spec for spec in outputs if spec['scope'] == balance_body]
                self.assertEqual([spec['type'] for spec in prison_outputs].count('table'), 2)
                self.assertTrue(any('冲锋衣' in str(spec) for spec in prison_outputs))
                self.assertTrue(any('今日订单利润：24,381 铁盟币' in str(spec) for spec in prison_outputs))
                self.assertEqual([spec['type'] for spec in balance_outputs], ['text', 'table'])

                callback, delay, pending_delete = gui.task_handler.add.call_args[0]
                self.assertEqual((delay, pending_delete), (3, True))
                send.reset_mock()
                callback()
                commands = [call[0][0] for call in send.call_args_list]
                # A browser-opened <details> survives when every command targets its inner scope.
                self.assertEqual([cmd['spec']['clear'] for cmd in commands if 'clear' in cmd['spec']],
                                 [prison_body, balance_body])
                for cmd in commands:
                    spec = cmd['spec']
                    if 'set_scope' in spec:
                        self.assertIsNone(spec['if_exist'])
                        self.assertIn('#' + spec['set_scope'], (prison_body, balance_body))
                    else:
                        self.assertIn(spec.get('scope', spec.get('clear')), (prison_body, balance_body))

                self.assertTrue(any('1,234' in str(cmd['spec']) for cmd in commands))
                send.reset_mock()
                callback()
                commands = [call[0][0] for call in send.call_args_list]
                self.assertEqual([cmd['spec']['clear'] for cmd in commands if 'clear' in cmd['spec']], [prison_body])
                self.assertTrue(any('今日订单利润：0 铁盟币' in str(cmd) for cmd in commands))

    def test_raw_balance_table_and_translations(self):
        from module.resonance.prison_state import record_raw_batch, record_raw_stock, record_workshop_batch
        from module.webui.app import AlasGUI

        prefix = 'Gui.ResonanceRawBalance.'
        state = {}
        record_raw_stock(state, {'棉花': 0}, now=1000)
        record_raw_batch(state, 'plant', '棉花', 0, speed=(6, 1), now=1000)
        record_workshop_batch(state, 0, '纯棉布料', 16, 'short', 120, now=1000, raw_inputs={'棉花': 8})
        translations = {
            language: lang._load(language)
            for language in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP')
        }
        for language, strings in translations.items():
            with self.subTest(language=language), patch('module.webui.app.t', side_effect=strings.__getitem__), \
                    patch('module.webui.app.clear'), patch('module.webui.app.use_scope', return_value=nullcontext()), \
                    patch('module.webui.app.put_table') as table, patch('module.webui.app.put_text') as label, \
                    patch('module.resonance.prison_state.time.time', return_value=1100):
                AlasGUI._render_resonance_raw_balance_body(None, {})
                table.assert_not_called()
                label.assert_called_once_with(strings[prefix + 'Empty'])
                AlasGUI._render_resonance_raw_balance_body(None, state)
                rows = table.call_args[0][0]
                self.assertEqual(len(rows), 14)
                self.assertEqual(rows[0][0:2], [strings[prefix + '棉花'], '0'])
                self.assertEqual(rows[0][5:], ['4.00', '+2.00', strings[prefix + 'Surplus']])
                self.assertEqual(table.call_args[1]['header'][0], strings[prefix + 'Material'])

    def test_reload_does_not_mark_a_concurrent_rewrite_as_loaded(self):
        languages = ('zh-CN', 'en-US', 'ja-JP')
        mtimes = {language: 1.0 for language in languages}
        loads = {'zh-CN': 0}

        def fake_load(language):
            if language != 'zh-CN':
                return {}
            loads[language] += 1
            if loads[language] == 1:
                mtimes[language] = 2.0
                return {}
            return {'new_key': 'new value'}

        with patch.object(lang, 'LANGUAGES', languages), \
                patch.object(lang, '_i18n_files', lambda language: [language + '.json']), \
                patch.object(lang, '_mtime', lambda path: mtimes[path[:-5]]), \
                patch.object(lang, '_load', fake_load), \
                patch.object(lang, 'dic_lang', {}), \
                patch.object(lang, '_loaded_at', {}):
            lang.reload()
            self.assertEqual(lang._loaded_at['zh-CN'], 1.0)
            self.assertEqual(lang._t('new_key', 'zh-CN'), 'new value')
            self.assertEqual(lang._loaded_at['zh-CN'], 2.0)

    def test_changing_serial_in_webui_resets_stale_emulator_info(self):
        from module.config.config_updater import ConfigUpdater
        from module.webui.app import AlasGUI

        args = {
            'Alas': {
                'Emulator': {
                    'Serial': {'type': 'input', 'value': 'auto', 'valuetype': 'str'},
                },
                'EmulatorInfo': {
                    'Emulator': {'type': 'select', 'value': 'auto'},
                    'name': {'type': 'textarea', 'value': None},
                    'path': {'type': 'textarea', 'value': None},
                },
            }
        }
        stored = {
            'Alas': {
                'Emulator': {'Serial': '127.0.0.1:16576'},
                'EmulatorInfo': {
                    'Emulator': 'MuMuPlayer12',
                    'name': 'MuMuPlayer-15.0-6',
                    'path': 'E:/MuMu/nx_main/MuMuNxMain.exe',
                },
            }
        }
        written = []
        updater = ConfigUpdater.__new__(ConfigUpdater)
        updater.read_file = Mock(side_effect=lambda name: deepcopy(stored))

        def write_file(name, data):
            stored.clear()
            stored.update(deepcopy(data))
            written.append(deepcopy(data))

        updater.write_file = Mock(side_effect=write_file)

        gui = AlasGUI.__new__(AlasGUI)
        gui.ALAS_ARGS = args
        gui.alas_name = 'TEST'
        gui.page = 'Alas'
        gui.pin_remove_invalid_mark = Mock()
        gui.pin_set_invalid_mark = Mock()

        pins = {}
        with patch('module.webui.app.pin', pins), \
                patch('module.webui.app.toast') as toast_mock, \
                patch('module.webui.app.t', side_effect=lambda k: k):
            # 1. Re-submitting identical serial keeps EmulatorInfo intact.
            gui._save_config({'Alas.Emulator.Serial': '127.0.0.1:16576'}, 'TEST', updater)
            self.assertEqual(stored['Alas']['EmulatorInfo']['name'], 'MuMuPlayer-15.0-6')
            self.assertEqual(pins, {})

            # 2. Changing serial resets EmulatorInfo and sends '' (not None) to CodeMirror pins.
            gui._save_config({'Alas.Emulator.Serial': '127.0.0.1:16608'}, 'TEST', updater)
            self.assertEqual(stored['Alas']['Emulator']['Serial'], '127.0.0.1:16608')
            self.assertEqual(stored['Alas']['EmulatorInfo'], {'Emulator': 'auto', 'name': None, 'path': None})
            self.assertEqual(pins, {
                'Alas_EmulatorInfo_Emulator': 'auto',
                'Alas_EmulatorInfo_name': '',
                'Alas_EmulatorInfo_path': '',
            })

            # 3. Echoed '' from CodeMirror after clearing nullable fields is ignored cleanly.
            writes_before = len(written)
            toasts_before = toast_mock.call_count
            pins.clear()
            gui._save_config({'Alas.EmulatorInfo.name': '', 'Alas.EmulatorInfo.path': ''}, 'TEST', updater)
            self.assertEqual(len(written), writes_before)
            self.assertEqual(toast_mock.call_count, toasts_before)
            self.assertEqual(pins, {})

            # 4. Explicit simultaneous EmulatorInfo edit in same batch is preserved.
            stored['Alas']['EmulatorInfo'] = {
                'Emulator': 'MuMuPlayer12',
                'name': 'MuMuPlayer-12.0-7',
                'path': 'E:/MuMu/nx_main/MuMuNxMain.exe',
            }
            pins.clear()
            gui._save_config({
                'Alas.Emulator.Serial': '127.0.0.1:16640',
                'Alas.EmulatorInfo.name': 'MuMuPlayer-12.0-8',
            }, 'TEST', updater)
            self.assertEqual(stored['Alas']['Emulator']['Serial'], '127.0.0.1:16640')
            self.assertEqual(stored['Alas']['EmulatorInfo']['name'], 'MuMuPlayer-12.0-8')
            self.assertEqual(stored['Alas']['EmulatorInfo']['Emulator'], 'auto')
            self.assertIsNone(stored['Alas']['EmulatorInfo']['path'])

            # 5. Clearing serial back to default 'auto' also resets EmulatorInfo.
            stored['Alas']['EmulatorInfo'] = {
                'Emulator': 'MuMuPlayer12',
                'name': 'MuMuPlayer-12.0-8',
                'path': 'E:/MuMu/nx_main/MuMuNxMain.exe',
            }
            pins.clear()
            gui._save_config({'Alas.Emulator.Serial': ''}, 'TEST', updater)
            self.assertEqual(stored['Alas']['Emulator']['Serial'], 'auto')
            self.assertEqual(stored['Alas']['EmulatorInfo'], {'Emulator': 'auto', 'name': None, 'path': None})
            self.assertEqual(pins['Alas_Emulator_Serial'], 'auto')
            self.assertEqual(pins['Alas_EmulatorInfo_name'], '')


if __name__ == '__main__':
    unittest.main()
