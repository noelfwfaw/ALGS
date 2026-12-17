import os
import unittest
from unittest.mock import Mock, call, patch

import numpy as np

from module.base.utils import load_image
from module.config import server


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPDATE_SHOT = os.path.join(ROOT, 'screenshots', 'resonance', 'login_update_popup_20261129.png')
NETWORK_SHOT = os.path.join(ROOT, 'screenshots', 'resonance', 'network_reconnect_crop_20261130_180809.png')
SERVER_SHOT = os.path.join(ROOT, 'screenshots', 'resonance', 'server_retry_20261130_202416.png')


class TestResonanceLogin(unittest.TestCase):
    def test_login_closes_each_popup_before_accepting_main_page(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import (
            LOGIN_BIRTHDAY, LOGIN_DAILY_CHECK_IN, LOGIN_ENTER, LOGIN_REWARD, LOGIN_START, MAIN_CHECK,
        )
        from module.resonance.resonance_ui import ResonanceUI

        with self.subTest('normal first login'):
            flow = (LOGIN_START, LOGIN_ENTER, LOGIN_REWARD, LOGIN_DAILY_CHECK_IN)
            self.check_flow(ResonanceUI, MAIN_CHECK, flow)
        with self.subTest('reward already dismissed'):
            self.check_flow(ResonanceUI, MAIN_CHECK, (LOGIN_DAILY_CHECK_IN,))
        with self.subTest('birthday over daily check-in'):
            self.check_flow(ResonanceUI, MAIN_CHECK, (LOGIN_BIRTHDAY, LOGIN_DAILY_CHECK_IN))
            self.assertEqual(LOGIN_BIRTHDAY.button, (605, 686, 675, 705))
        with self.subTest('already at main page'):
            self.check_flow(ResonanceUI, MAIN_CHECK, ())

    def check_flow(self, ui_class, main_check, flow):
        ui = ui_class.__new__(ui_class)
        ui.device = Mock()
        ui.interval_timer = {}
        frames = iter(load_image(button.file) for button in (*flow, main_check))

        def screenshot():
            ui.device.image = next(frames)

        ui.device.screenshot.side_effect = screenshot
        ui.app_start()

        ui.device.app_start.assert_called_once_with()
        self.assertIs(ui.ui_current, ui.page_main)
        self.assertEqual(ui.device.click.call_args_list, [call(button) for button in flow])

    def test_login_can_return_home_from_a_saved_dive_hub(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import DAILY_HOME, DIVE_BACK, MAIN_CHECK
        from module.resonance.resonance_ui import ResonanceUI

        fixtures = os.path.join(ROOT, 'dev_tools', 'fixtures', 'resonance', 'deep_dive')
        hub = load_image(os.path.join(fixtures, 'resume_hub.png'))
        promo = load_image(os.path.join(fixtures, 'weekly_points.png'))
        x1, y1, x2, y2 = DAILY_HOME.area
        promo[y1:y2, x1:x2] = load_image(DAILY_HOME.file)[y1:y2, x1:x2]
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.interval_timer = {}
        ui.device = Mock()
        frames = iter((hub, promo, load_image(MAIN_CHECK.file)))
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))

        ui.app_start()

        self.assertIs(ui.ui_current, ui.page_main)
        self.assertEqual(ui.device.click.call_args_list, [call(DIVE_BACK), call(DAILY_HOME)])

    def test_login_cold_restarts_once_when_launched_into_the_saved_dive_cube(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import LOGIN_ENTER, MAIN_CHECK
        from module.resonance.resonance_ui import ResonanceUI

        cube = load_image(os.path.join(ROOT, 'dev_tools', 'fixtures', 'resonance', 'deep_dive',
                                       'rotation_singularity_glow_4.png'))
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.interval_timer = {}
        ui.device = Mock()
        frames = iter((cube, cube, load_image(LOGIN_ENTER.file), load_image(MAIN_CHECK.file)))
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))
        ui.app_start()
        self.assertEqual(ui.device.app_start.call_count, 2)
        ui.device.app_stop.assert_called_once_with()
        ui.device.click.assert_called_once_with(LOGIN_ENTER)
        self.assertIs(ui.ui_current, ui.page_main)

    def test_update_popup_screenshot_and_login_download_flow(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import (
            LOGIN_ENTER, LOGIN_START, LOGIN_UPDATE_CONFIRM, LOGIN_UPDATE_MODAL, MAIN_CHECK,
        )
        from module.resonance.resonance_ui import (
            LOGIN_UPDATE_CONFIRM_OFFSET, LOGIN_UPDATE_MODAL_OFFSET, ResonanceUI,
        )

        update_img = load_image(UPDATE_SHOT)
        start_img = load_image(LOGIN_START.file)
        enter_img = load_image(LOGIN_ENTER.file)
        main_img = load_image(MAIN_CHECK.file)
        downloading_img = np.zeros_like(update_img)

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.device.image = update_img
        ui.interval_timer = {}
        self.assertTrue(ui.appear(LOGIN_UPDATE_MODAL, offset=LOGIN_UPDATE_MODAL_OFFSET))
        self.assertTrue(ui.appear(LOGIN_UPDATE_CONFIRM, offset=LOGIN_UPDATE_CONFIRM_OFFSET))
        for other in (start_img, enter_img, main_img):
            ui.device.image = other
            self.assertFalse(ui.appear(LOGIN_UPDATE_MODAL, offset=LOGIN_UPDATE_MODAL_OFFSET))
            self.assertFalse(ui.appear(LOGIN_UPDATE_CONFIRM, offset=LOGIN_UPDATE_CONFIRM_OFFSET))

        # Test app_start with >60s download: update popup -> downloading -> LOGIN_START -> LOGIN_ENTER -> MAIN_CHECK
        clock = [100.0]
        ui2 = ResonanceUI.__new__(ResonanceUI)
        ui2.device = Mock()
        ui2.interval_timer = {}
        frames = iter([update_img, downloading_img, downloading_img, downloading_img, start_img, enter_img, main_img])

        def screenshot():
            clock[0] += 30.0
            ui2.device.image = next(frames)

        ui2.device.screenshot.side_effect = screenshot
        with patch('module.base.timer.time', side_effect=lambda: clock[0]):
            ui2.app_start()

        self.assertIs(ui2.ui_current, ui2.page_main)
        self.assertEqual(
            ui2.device.click.call_args_list,
            [call(LOGIN_UPDATE_CONFIRM), call(LOGIN_START), call(LOGIN_ENTER)],
        )
        self.assertGreaterEqual(ui2.device.stuck_record_clear.call_count, 4)

        # Test ui_additional also handles update popup encountered during ui_ensure
        ui3 = ResonanceUI.__new__(ResonanceUI)
        ui3.device = Mock()
        ui3.device.image = update_img
        ui3.interval_timer = {}
        frames3 = iter([downloading_img, start_img])
        ui3.device.screenshot.side_effect = lambda: setattr(ui3.device, 'image', next(frames3))
        self.assertTrue(ui3.ui_additional())
        self.assertEqual(ui3.device.click.call_args_list, [call(LOGIN_UPDATE_CONFIRM)])

    def test_network_reconnect_assets_match_popup_only(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import (
            CITY_CHECK, LOGIN_START, MAIN_CHECK, NETWORK_RECONNECT_CONFIRM, NETWORK_RECONNECT_MODAL,
            TRADE_HUB_CHECK,
        )
        from module.resonance.resonance_ui import NETWORK_RECONNECT_OFFSET, ResonanceUI

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui.device.image = load_image(NETWORK_SHOT)
        self.assertTrue(ui.appear(NETWORK_RECONNECT_MODAL, offset=NETWORK_RECONNECT_OFFSET))
        self.assertTrue(ui.appear(NETWORK_RECONNECT_CONFIRM, offset=NETWORK_RECONNECT_OFFSET))

        for frame in (
            load_image(MAIN_CHECK.file), load_image(CITY_CHECK.file),
            load_image(TRADE_HUB_CHECK.file), load_image(LOGIN_START.file),
        ):
            ui.device.image = frame
            self.assertFalse(ui.appear(NETWORK_RECONNECT_MODAL, offset=NETWORK_RECONNECT_OFFSET))
            self.assertFalse(ui.appear(NETWORK_RECONNECT_CONFIRM, offset=NETWORK_RECONNECT_OFFSET))

    def test_transit_reconnects_before_checking_for_a_frozen_train(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import MAIN_CHECK, NETWORK_RECONNECT_CONFIRM, NETWORK_RECONNECT_MODAL_WIDE
        from module.resonance.resonance_ui import ResonanceUI

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui.device.image = np.maximum(load_image(NETWORK_RECONNECT_MODAL_WIDE.file),
                                     load_image(NETWORK_RECONNECT_CONFIRM.file))
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', load_image(MAIN_CHECK.file))
        brake = Mock()
        self.assertTrue(ui.handle_transit_recovery(brake))
        ui.device.click.assert_called_once_with(NETWORK_RECONNECT_CONFIRM)
        brake.clear.assert_called_once_with()
        self.assertEqual(ui._network_reconnect_failures, 0)

    def test_network_reconnect_clicks_confirm_twice(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import NETWORK_RECONNECT_CONFIRM
        from module.resonance.resonance_ui import ResonanceUI

        popup = load_image(NETWORK_SHOT)
        blank = np.zeros_like(popup)
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        for expected in (1, 2):
            ui.device.image = popup
            frames = iter((blank, popup))
            ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))
            self.assertTrue(ui.ui_additional())
            self.assertEqual(ui._network_reconnect_failures, expected)

        self.assertEqual(ui.device.click.call_args_list, [call(NETWORK_RECONNECT_CONFIRM)] * 2)
        ui.device.app_stop.assert_not_called()
        self.assertGreaterEqual(ui.device.stuck_record_clear.call_count, 4)

    def test_network_reconnect_timeout_keeps_failure_count(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.resonance_ui import ResonanceUI

        popup = load_image(NETWORK_SHOT)
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui.device.image = popup
        frames = iter((np.zeros_like(popup),))
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))

        self.assertTrue(ui.handle_network_reconnect(timeout=0))
        self.assertEqual(ui._network_reconnect_failures, 1)

    def test_network_reconnect_third_popup_restarts_game(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.resonance_ui import ResonanceUI

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui.device.image = load_image(NETWORK_SHOT)
        ui._network_reconnect_failures = 2
        ui.app_start = Mock()

        self.assertTrue(ui.ui_additional())
        ui.device.click.assert_not_called()
        ui.device.app_stop.assert_called_once_with()
        ui.app_start.assert_called_once_with()
        self.assertEqual(ui._network_reconnect_failures, 0)

    def test_network_reconnect_success_resets_failure_count(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import MAIN_CHECK, NETWORK_RECONNECT_CONFIRM
        from module.resonance.resonance_ui import ResonanceUI

        popup = load_image(NETWORK_SHOT)
        blank = np.zeros_like(popup)
        main = load_image(MAIN_CHECK.file)
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui._network_reconnect_failures = 1
        ui.app_start = Mock()

        ui.device.image = popup
        frames = iter((blank, main))
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))
        self.assertTrue(ui.ui_additional())
        self.assertEqual(ui._network_reconnect_failures, 0)

        ui.device.image = popup
        frames = iter((blank, popup))
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))
        self.assertTrue(ui.ui_additional())
        self.assertEqual(ui._network_reconnect_failures, 1)
        self.assertEqual(ui.device.click.call_args_list, [call(NETWORK_RECONNECT_CONFIRM)] * 2)
        ui.device.app_stop.assert_not_called()
        ui.app_start.assert_not_called()

    def test_app_start_confirms_brake_before_accepting_the_shared_main_icon(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import MAIN_CHECK, MAIN_VISIT_CITY, OP_NEXT, OP_PAUSE, OP_WIN
        from module.resonance.resonance_ui import ResonanceUI

        parked = load_image(os.path.join(ROOT, 'dev_tools', 'fixtures', 'resonance',
                                          'trade_shots', 'transit_braked_encounter.png'))
        battle = load_image(OP_PAUSE.file)
        victory = np.maximum(load_image(OP_WIN.file), load_image(OP_NEXT.file))
        main = np.maximum(load_image(MAIN_CHECK.file), load_image(MAIN_VISIT_CITY.file))
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.interval_timer = {}
        ui.device = Mock(image=parked)
        self.assertTrue(ui.is_in_main())
        clock = [100.]

        def screenshot():
            clock[0] += 1
            clicks = [c[0][0].name for c in ui.device.click.call_args_list]
            if 'OP_NEXT' in clicks:
                ui.device.image = main
            elif 'TRANSIT_RESUME_D' in clicks:
                ui.device.image = battle if clock[0] < 108. else victory
            else:
                ui.device.image = parked

        ui.device.screenshot.side_effect = screenshot
        with patch('module.base.timer.time', side_effect=lambda: clock[0]):
            ui.app_start()
        self.assertIs(ui.ui_current, ui.page_main)
        drive, next_button = [c[0][0] for c in ui.device.click.call_args_list]
        self.assertEqual(drive.name, 'TRANSIT_RESUME_D')
        self.assertEqual(drive.button, (1239, 607, 1255, 623))
        self.assertIs(next_button, OP_NEXT)

    def test_app_start_survives_interrupted_transit_battle_and_catches_frozen_battle(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.exception import GameStuckError
        from module.resonance.assets import (
            LOGIN_ENTER, LOGIN_START, MAIN_CHECK, OP_NEXT, OP_PAUSE, OP_WIN,
        )
        from module.resonance.resonance_ui import ResonanceUI

        err_shot = os.path.join(
            ROOT, 'log', 'error', '1795930579975', '2026-11-29_13-36-19-818900.png',
        )
        if os.path.exists(err_shot):
            probe = ResonanceUI.__new__(ResonanceUI)
            probe.device = Mock()
            probe.device.image = load_image(err_shot)
            self.assertTrue(probe.appear(OP_PAUSE, offset=(5, 5)))

        start_img = load_image(LOGIN_START.file)
        enter_img = load_image(LOGIN_ENTER.file)
        loading_img = np.zeros_like(start_img)
        pause_tpl = load_image(OP_PAUSE.file)
        x1, y1, x2, y2 = OP_PAUSE.area

        def _battle_frame(val):
            img = np.full_like(start_img, val)
            img[y1:y2, x1:x2] = pause_tpl[y1:y2, x1:x2]
            return img

        win_img = np.maximum(load_image(OP_WIN.file), load_image(OP_NEXT.file))
        main_img = load_image(MAIN_CHECK.file)

        # 1) Login -> interrupted encounter -> >90s of active changing combat -> victory -> main
        clock = [100.0]
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui.handle_transit_recovery = Mock(side_effect=[False, False, True] + [False] * 30)
        battle_frames = [_battle_frame((i * 15) % 200) for i in range(12)]
        frames = iter([start_img, enter_img, loading_img] + battle_frames + [win_img, main_img])

        def _ss():
            clock[0] += 10.0
            ui.device.image = next(frames)

        ui.device.screenshot.side_effect = _ss
        with patch('module.base.timer.time', side_effect=lambda: clock[0]):
            ui.app_start()
        self.assertIs(ui.ui_current, ui.page_main)
        self.assertTrue(any(c == call(OP_NEXT) for c in ui.device.click.call_args_list))

        # 2) Frozen combat screen after login triggers GameStuckError via battle freeze guard
        frozen_clock = [100.0]
        ui_frozen = ResonanceUI.__new__(ResonanceUI)
        ui_frozen.device = Mock()
        ui_frozen.interval_timer = {}
        ui_frozen.handle_transit_recovery = Mock(return_value=False)
        frozen_battle = _battle_frame(60)
        frozen_frames = iter([start_img] + [frozen_battle] * 30)

        def _ss_frozen():
            frozen_clock[0] += 4.0
            ui_frozen.device.image = next(frozen_frames)

        ui_frozen.device.screenshot.side_effect = _ss_frozen
        with patch('module.base.timer.time', side_effect=lambda: frozen_clock[0]):
            with self.assertRaises(GameStuckError) as ctx:
                ui_frozen.app_start()
        self.assertIn('frozen', str(ctx.exception))

    def test_server_retry_assets_match_popup_only(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import (
            CITY_CHECK, LOGIN_START, MAIN_CHECK, SERVER_RETRY_CONFIRM, SERVER_RETRY_MODAL,
            TRADE_HUB_CHECK,
        )
        from module.resonance.resonance_ui import NETWORK_RECONNECT_OFFSET, ResonanceUI

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui.device.image = load_image(SERVER_SHOT)
        self.assertTrue(ui.appear(SERVER_RETRY_MODAL, offset=NETWORK_RECONNECT_OFFSET))
        self.assertTrue(ui.appear(SERVER_RETRY_CONFIRM, offset=NETWORK_RECONNECT_OFFSET))

        for frame in (
            load_image(MAIN_CHECK.file), load_image(CITY_CHECK.file),
            load_image(TRADE_HUB_CHECK.file), load_image(LOGIN_START.file),
        ):
            ui.device.image = frame
            self.assertFalse(ui.appear(SERVER_RETRY_MODAL, offset=NETWORK_RECONNECT_OFFSET))
            self.assertFalse(ui.appear(SERVER_RETRY_CONFIRM, offset=NETWORK_RECONNECT_OFFSET))

        # The confirm button is pixel-identical to the update popup confirm, so the
        # modal must gate the click: never treat another page's button as this popup.
        ui.device.image = load_image(UPDATE_SHOT)
        self.assertFalse(ui.appear(SERVER_RETRY_MODAL, offset=NETWORK_RECONNECT_OFFSET))
        self.assertIsNone(ui._network_reconnect_ready())

    def test_server_retry_and_network_popups_share_failure_count(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import NETWORK_RECONNECT_CONFIRM, SERVER_RETRY_CONFIRM
        from module.resonance.resonance_ui import ResonanceUI

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        for popup, expected in ((load_image(NETWORK_SHOT), 1), (load_image(SERVER_SHOT), 2)):
            ui.device.image = popup
            frames = iter((np.zeros_like(popup), popup))
            ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))
            self.assertTrue(ui.ui_additional())
            self.assertEqual(ui._network_reconnect_failures, expected)

        self.assertEqual(
            ui.device.click.call_args_list,
            [call(NETWORK_RECONNECT_CONFIRM), call(SERVER_RETRY_CONFIRM)],
        )
        ui.device.app_stop.assert_not_called()

    def test_server_retry_third_popup_restarts_game(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.resonance_ui import ResonanceUI

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui.device.image = load_image(SERVER_SHOT)
        ui._network_reconnect_failures = 2
        ui.app_start = Mock()

        self.assertTrue(ui.ui_additional())
        ui.device.click.assert_not_called()
        ui.device.app_stop.assert_called_once_with()
        ui.app_start.assert_called_once_with()
        self.assertEqual(ui._network_reconnect_failures, 0)

    def test_server_retry_success_resets_failure_count(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import MAIN_CHECK, SERVER_RETRY_CONFIRM
        from module.resonance.resonance_ui import ResonanceUI

        popup = load_image(SERVER_SHOT)
        main = load_image(MAIN_CHECK.file)
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        ui._network_reconnect_failures = 1
        ui.device.image = popup
        frames = iter((np.zeros_like(popup), main))
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))

        self.assertTrue(ui.ui_additional())
        self.assertEqual(ui._network_reconnect_failures, 0)
        self.assertEqual(ui.device.click.call_args_list, [call(SERVER_RETRY_CONFIRM)])

    def test_tap_blank_exit_hint_dismisses_dialog_without_dedicated_handler(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import TAP_BLANK_EXIT
        from module.resonance.resonance_ui import ResonanceUI

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        x1, y1, x2, y2 = TAP_BLANK_EXIT.area
        frame[y1:y2, x1:x2] = load_image(TAP_BLANK_EXIT.file, TAP_BLANK_EXIT.area)
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock(image=frame)
        ui.interval_timer = {}

        self.assertTrue(ui.ui_additional())
        self.assertEqual(ui.device.click.call_args_list, [call(TAP_BLANK_EXIT)])
