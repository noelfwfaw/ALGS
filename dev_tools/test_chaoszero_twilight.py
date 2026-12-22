"""Offline tests for Chaos Zero Dimensional Twilight (模擬 → 超空間的流域 → 次元黃昏)."""

import datetime
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server

FIXTURE_DIR = 'dev_tools/fixtures/chaoszero/twilight'
SHOT_DIR = 'screenshots/chaoszero'


def _frame_with(filename, area):
    """Place one cropped fixture back at its original coordinates on a blank frame."""
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    patch_image = load_image(os.path.join(FIXTURE_DIR, filename))
    x1, y1, x2, y2 = area
    canvas[y1:y2, x1:x2] = patch_image
    return canvas


def _blank_with_buttons(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for button in buttons:
        x1, y1, x2, y2 = button.area
        canvas[y1:y2, x1:x2] = load_image(button.file, button.area)
    return canvas


def _new_task():
    from module.chaoszero.twilight import ChaoszeroTwilight

    task = ChaoszeroTwilight.__new__(ChaoszeroTwilight)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.device.screenshot = Mock()
    task.device.stuck_record_clear = Mock()
    task.device.click_record_clear = Mock()
    task.device.adb_shell = Mock()
    task.device.drag = Mock()
    task.interval_timer = {}
    task.config = SimpleNamespace(
        task_delay=Mock(),
        task_stop=Mock(),
        task=None,
    )
    return task


def _frame_with_nodes(unlocked=(), cleared=(), focused=None):
    """Synthesize a map frame with chosen node states matching measured color rules."""
    from module.chaoszero.twilight import TWILIGHT_NODES

    canvas = np.full((720, 1280, 3), 230, dtype=np.uint8)
    for stage, cx, cy, star_box, arrow_box in TWILIGHT_NODES:
        if stage in unlocked:
            # Purple fill matching `(b - g > 15) & (r - g > 5)`.
            canvas[cy - 25:cy + 25, cx - 25:cx + 25] = (180, 140, 210)
        else:
            canvas[cy - 25:cy + 25, cx - 25:cx + 25] = (150, 150, 150)
        sx1, sy1, sx2, sy2 = star_box
        if stage in cleared:
            canvas[sy1:sy2, sx1:sx2] = (200, 160, 240)
        else:
            canvas[sy1:sy2, sx1:sx2] = (40, 40, 40)
        ax1, ay1, ax2, ay2 = arrow_box
        if stage == focused:
            canvas[ay1 + 5:ay1 + 12, ax1 + 5:ax1 + 12] = (30, 30, 30)
    return canvas


class ChaoszeroTwilightConfigTests(unittest.TestCase):
    def test_task_registered_in_config_menu_and_scheduler(self):
        args = json.loads(Path('module/config/argument/args.json').read_text(encoding='utf-8'))
        self.assertIn('ChaoszeroTwilight', args)
        self.assertIn('Scheduler', args['ChaoszeroTwilight'])
        self.assertEqual(args['ChaoszeroTwilight']['Scheduler']['Command']['value'], 'ChaoszeroTwilight')

        task_yaml = Path('module/config/argument/task.yaml').read_text(encoding='utf-8')
        self.assertIn('ChaoszeroTwilight:\n      - Scheduler', task_yaml)

        from module.config.config_manual import ManualConfig
        self.assertIn('ChaoszeroTwilight', ManualConfig.SCHEDULER_PRIORITY)

        algs_source = Path('algs.py').read_text(encoding='utf-8')
        self.assertIn('def chaoszero_twilight(self):', algs_source)

    def test_i18n_entries_exist_in_all_languages(self):
        for lang in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            data = json.loads(Path(f'module/config/i18n/{lang}.json').read_text(encoding='utf-8'))
            self.assertIn('ChaoszeroTwilight', data['Task'], lang)
            self.assertTrue(data['Task']['ChaoszeroTwilight']['name'], lang)
            self.assertTrue(data['Task']['ChaoszeroTwilight']['help'], lang)


class ChaoszeroTwilightReadTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        from module.chaoszero import assets
        for btn in (assets.CHECKIN_CLOSE, assets.TWILIGHT_REWARD_TITLE,
                    assets.TWILIGHT_MAP_TITLE, assets.DIALOG_CONFIRM,
                    assets.TWILIGHT_VICTORY, assets.ROGUE_CLICK_CLOSE,
                    assets.ROGUE_DEFEAT_TIP, assets.RESULT_CONFIRM):
            self.addCleanup(btn.clear_offset)

    def test_countdown_ocr_and_reset_target(self):
        from module.chaoszero.twilight import TWILIGHT_COUNTDOWN_AREA

        task = _new_task()
        task.device.image = _frame_with('countdown_6d1h.png', TWILIGHT_COUNTDOWN_AREA)
        self.assertEqual(task.twilight_read_countdown(),
                         datetime.timedelta(days=6, hours=1))

        now = datetime.datetime(2026, 12, 22, 0, 2, 14)
        self.assertEqual(task.twilight_reset_target(now=now),
                         now + datetime.timedelta(days=6, hours=2, minutes=5))

        task.twilight_read_countdown = Mock(return_value=None)
        self.assertEqual(task.twilight_reset_target(now=now),
                         datetime.datetime(2026, 12, 28, 5, 0))
        self.assertEqual(task.twilight_reset_target(now=datetime.datetime(2026, 12, 21, 6, 0)),
                         datetime.datetime(2026, 12, 28, 5, 0))

    def test_real_map_crop_node_states_and_red_dot(self):
        task = _new_task()
        task.device.image = _frame_with('map_n1_n2_00.png', (120, 200, 400, 480))
        self.assertTrue(task.twilight_node_unlocked(175, 300))
        self.assertFalse(task.twilight_node_cleared((138, 344, 164, 372)))
        self.assertTrue(task.twilight_node_focused((160, 210, 192, 232)))
        self.assertFalse(task.twilight_node_unlocked(334, 397))
        self.assertEqual(task.twilight_pick_node()[0], 1)

        task.device.image = _frame_with('map_n1_n2_03.png', (120, 200, 400, 480))
        self.assertTrue(task.twilight_node_unlocked(175, 300))
        self.assertTrue(task.twilight_node_cleared((138, 344, 164, 372)))
        self.assertTrue(task.twilight_node_unlocked(334, 397))
        self.assertFalse(task.twilight_node_cleared((297, 441, 323, 469)))
        self.assertTrue(task.twilight_node_focused((319, 307, 351, 329)))
        self.assertEqual(task.twilight_pick_node()[0], 2)

        task.device.image = _frame_with('reward_badge_00.png', (130, 595, 225, 695))
        self.assertFalse(task.twilight_reward_red_dot())
        task.device.image = _frame_with('reward_badge_03.png', (130, 595, 225, 695))
        self.assertTrue(task.twilight_reward_red_dot())

    def test_pick_node_prefers_focused_and_returns_done_when_all_cleared(self):
        task = _new_task()
        task.device.image = _frame_with_nodes(unlocked=(1, 2, 3), cleared=(1,), focused=3)
        self.assertEqual(task.twilight_pick_node()[0], 3)

        task.device.image = _frame_with_nodes(unlocked=(1, 2, 3, 4, 5, 6, 7, 8),
                                              cleared=(1, 2, 3, 4, 5, 6, 7, 8))
        self.assertEqual(task.twilight_pick_node(), 'done')

        task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.assertIsNone(task.twilight_pick_node())

    def test_reward_modal_claim_column_and_checkin_collision_guard(self):
        from module.chaoszero import assets
        from module.chaoszero.twilight import TWILIGHT_REWARD_COL_AREA

        task = _new_task()
        task.device.image = _frame_with('reward_col_row1.png', TWILIGHT_REWARD_COL_AREA)
        self.assertEqual(task.twilight_reward_claim_points(), [(1086, 189)])

        # Guard: CHECKIN_CLOSE fires on 超空間的產物, but handle_checkin_popup() must ignore it.
        modal_header = _frame_with('reward_modal_title.png', (340, 80, 1220, 140))
        self.assertTrue(assets.CHECKIN_CLOSE.match(modal_header, offset=(20, 20)))
        self.assertTrue(assets.TWILIGHT_REWARD_TITLE.match(modal_header, offset=(20, 20)))
        task.device.image = modal_header
        self.assertFalse(task.handle_checkin_popup())
        task.device.click.assert_not_called()

    def test_dialog_confirm_and_victory_fixtures_match(self):
        from module.chaoszero import assets

        confirm = _frame_with('dialog_confirm.png', (640, 445, 1045, 515))
        self.assertTrue(assets.DIALOG_CONFIRM.match(confirm, offset=(20, 20)))
        self.assertFalse(assets.DIALOG_ENTER.match(confirm, offset=(20, 20)))

        victory = _frame_with('victory_header.png', (520, 135, 760, 205))
        self.assertTrue(assets.TWILIGHT_VICTORY.match(victory, offset=(20, 20)))

        defeat = _frame_with('defeat_tip_stage6.png', (580, 80, 700, 210))
        self.assertTrue(assets.ROGUE_DEFEAT_TIP.match(defeat, offset=(18, 12), similarity=0.85))
        self.assertFalse(assets.TWILIGHT_VICTORY.match(defeat, offset=(20, 20)))
        self.assertFalse(assets.RESULT_CONFIRM.match(defeat, offset=(20, 20)))

    def test_enemy_intro_overlay_closes_via_handle_click_close(self):
        from module.chaoszero.chaoszero_ui import CLICK_CLOSE_POINT

        task = _new_task()
        task.tap_point = Mock()
        task.device.image = _frame_with('enemy_intro_hint.png', (500, 645, 780, 695))
        self.assertTrue(task.handle_click_close())
        task.tap_point.assert_called_once_with(*CLICK_CLOSE_POINT, name='CHAOSZERO_CLICK_CLOSE')
        # Throttled within 2 seconds: still returns True without re-tapping.
        self.assertTrue(task.handle_click_close())
        self.assertEqual(task.tap_point.call_count, 1)

        # Ignored on unrelated frames.
        task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.assertFalse(task.handle_click_close())


class ChaoszeroTwilightBootTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        from module.chaoszero import assets
        for btn in (assets.TWILIGHT_REWARD_TITLE, assets.TWILIGHT_MAP_TITLE,
                    assets.TWILIGHT_MODE_ENTRY, assets.TRAINING_TITLE,
                    assets.MAIN_MENU_STORY, assets.ROGUE_DEFEAT_TIP,
                    assets.SIM_PAGE, assets.SIM_TITLE):
            self.addCleanup(btn.clear_offset)

    def test_boot_closes_reward_modal_before_checkin_or_unknown(self):
        from module.chaoszero import assets
        from module.chaoszero.chaoszero_ui import TWILIGHT_REWARD_CLOSE_POINT

        task = _new_task()
        task.handle_maintenance = Mock(return_value=False)
        task.handle_download_confirm = Mock(return_value=False)
        task.handle_policy_result = Mock(return_value=False)
        task.handle_announce = Mock(return_value=False)
        task.handle_connect_failed = Mock(return_value=False)
        task.tap_point = Mock()

        modal = _frame_with('reward_modal_title.png', (340, 80, 1220, 140))
        lobby = _blank_with_buttons(assets.MAIN_MENU_STORY)
        task.device.image = modal
        frames = iter([lobby])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))
        self.assertTrue(task.handle_app_boot())
        task.tap_point.assert_called_once_with(
            *TWILIGHT_REWARD_CLOSE_POINT, name='CHAOSZERO_TWILIGHT_REWARD_CLOSE')

    def test_boot_backs_out_of_mode_select_via_back_arrow(self):
        from module.chaoszero import assets
        from module.chaoszero.chaoszero_ui import CHAOSZERO_BACK

        task = _new_task()
        task.handle_maintenance = Mock(return_value=False)
        task.handle_download_confirm = Mock(return_value=False)
        task.handle_policy_result = Mock(return_value=False)
        task.handle_announce = Mock(return_value=False)
        task.handle_connect_failed = Mock(return_value=False)

        mode = _blank_with_buttons(assets.TRAINING_TITLE, assets.TWILIGHT_MODE_ENTRY)
        lobby = _blank_with_buttons(assets.MAIN_MENU_STORY)
        task.device.image = mode
        frames = iter([lobby])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))
        self.assertTrue(task.handle_app_boot())
        task.device.click.assert_called_once_with(CHAOSZERO_BACK)
        task.device.adb_shell.assert_not_called()

    def test_boot_exits_defeat_tip_via_next_button(self):
        from module.chaoszero import assets

        task = _new_task()
        task.handle_maintenance = Mock(return_value=False)
        task.handle_download_confirm = Mock(return_value=False)
        task.handle_policy_result = Mock(return_value=False)
        task.handle_announce = Mock(return_value=False)
        task.handle_connect_failed = Mock(return_value=False)

        defeat = _frame_with('defeat_tip_stage6.png', (580, 80, 700, 210))
        lobby = _blank_with_buttons(assets.MAIN_MENU_STORY)
        task.device.image = defeat
        frames = iter([lobby])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))
        self.assertTrue(task.handle_app_boot())
        task.device.click.assert_called_once_with(assets.ROGUE_DEFEAT_TIP)

    def test_boot_backs_out_of_returned_sim_hub_without_save_badge(self):
        from module.chaoszero import assets

        task = _new_task()
        task.handle_maintenance = Mock(return_value=False)
        task.handle_download_confirm = Mock(return_value=False)
        task.handle_policy_result = Mock(return_value=False)
        task.handle_announce = Mock(return_value=False)
        task.handle_connect_failed = Mock(return_value=False)
        task.handle_checkin_popup = Mock(return_value=False)
        task.handle_click_close = Mock(return_value=False)
        task.handle_pass_page = Mock(return_value=False)

        sim_ret = _frame_with('sim_hub_returned_top.png', (0, 0, 260, 70))
        self.assertTrue(assets.SIM_TITLE.match(sim_ret, offset=(20, 20)))
        self.assertFalse(assets.SIM_PAGE.match(sim_ret, offset=(20, 20)))
        lobby = _blank_with_buttons(assets.MAIN_MENU_STORY)
        task.device.image = sim_ret
        frames = iter([lobby])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))
        self.assertTrue(task.handle_app_boot())
        task.device.adb_shell.assert_called_once_with(['input', 'keyevent', '4'])


class ChaoszeroTwilightActionTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        from module.chaoszero import assets
        for btn in (assets.TWILIGHT_ENTER, assets.DIALOG_ENTER, assets.DIALOG_CONFIRM,
                    assets.DIALOG_HIGHER_ENTER, assets.RESULT_CONFIRM,
                    assets.TWILIGHT_VICTORY, assets.ROGUE_DEFEAT_TIP,
                    assets.TWILIGHT_REWARD_TITLE, assets.TWILIGHT_MAP_TITLE,
                    assets.REWARD_HINT, assets.ROGUE_CLICK_CLOSE,
                    assets.SIM_PAGE, assets.SIM_TITLE, assets.MAIN_MENU_STORY):
            self.addCleanup(btn.clear_offset)

    def test_claim_rewards_claims_dismisses_scrolls_and_closes(self):
        from module.chaoszero import assets

        task = _new_task()
        task.ui_additional = Mock(return_value=False)
        task.wait_until_still = Mock(return_value=True)
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_disappear = Mock(return_value=True)
        task.tap_point = Mock()

        modal = _blank_with_buttons(assets.TWILIGHT_REWARD_TITLE)
        map_frame = _blank_with_buttons(assets.TWILIGHT_MAP_TITLE)
        task.device.image = modal
        task.twilight_reward_claim_points = Mock(side_effect=[[(1086, 189)], [], []])
        task._claim_reward_row = Mock(return_value=True)
        task.reward_appear = Mock(return_value=False)

        orig_appear = task.appear

        def fake_appear(button, *args, **kwargs):
            if button is assets.TWILIGHT_MAP_TITLE:
                return task.device.image is map_frame
            return orig_appear(button, *args, **kwargs)

        task.appear = fake_appear
        task.tap_point.side_effect = lambda x, y, name=None: (
            setattr(task.device, 'image', map_frame)
            if name == 'CHAOSZERO_TWILIGHT_REWARD_CLOSE' else None
        )

        # Make the drag appear unchanged so it stops at the bottom cleanly.
        self.assertEqual(task.twilight_claim_rewards(), 1)
        task._claim_reward_row.assert_called_once_with(1086, 189)
        task.device.drag.assert_called_once()
        task.tap_point.assert_called_with(1193, 102, name='CHAOSZERO_TWILIGHT_REWARD_CLOSE')

    def test_dismiss_reward_popup_taps_outside_panel_for_both_templates(self):
        from module.chaoszero import assets
        from module.chaoszero.chaoszero_ui import CLICK_CLOSE_POINT

        task = _new_task()
        task.tap_point = Mock()
        popup = _frame_with('enemy_intro_hint.png', (500, 645, 780, 695))
        clear = np.zeros((720, 1280, 3), dtype=np.uint8)
        task.device.image = popup
        frames = iter([clear, clear])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))
        self.assertTrue(task._dismiss_reward_popup())
        task.tap_point.assert_called_once_with(
            *CLICK_CLOSE_POINT, name='CHAOSZERO_TWILIGHT_REWARD_POPUP_CLOSE')

    def test_twilight_quit_survives_fade_and_backs_out_of_sim_title(self):
        from module.chaoszero import assets
        from module.chaoszero.chaoszero_ui import CHAOSZERO_BACK
        from module.chaoszero import twilight as twilight_mod

        task = _new_task()
        task.ui_quit_to_main = Mock(return_value=True)
        map_frame = _blank_with_buttons(assets.TWILIGHT_MAP_TITLE)
        fade_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        sim_ret = _frame_with('sim_hub_returned_top.png', (0, 0, 260, 70))
        lobby = _blank_with_buttons(assets.MAIN_MENU_STORY)
        task.device.image = map_frame
        frames = iter([fade_frame, sim_ret, lobby])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))

        orig_timer = twilight_mod.Timer

        def fast_press(limit, count=0):
            if limit == 2:
                return orig_timer(0, count=count)
            return orig_timer(limit, count=count)

        with patch.object(twilight_mod, 'Timer', side_effect=fast_press):
            self.assertTrue(task.twilight_quit())
        self.assertEqual(task.device.click.call_count, 2)
        task.device.click.assert_called_with(CHAOSZERO_BACK)
        task.ui_quit_to_main.assert_not_called()

    def test_fight_once_handles_dialogs_and_victory(self):
        from module.chaoszero import assets

        task = _new_task()
        task.ui_additional = Mock(return_value=False)
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task.wait_until_disappear = Mock(return_value=True)

        d1 = _blank_with_buttons(assets.DIALOG_ENTER)
        d2 = _blank_with_buttons(assets.DIALOG_CONFIRM)
        vic = _blank_with_buttons(assets.TWILIGHT_VICTORY, assets.RESULT_CONFIRM)
        task.device.image = _blank_with_buttons(assets.TWILIGHT_ENTER)
        frames = iter([d1, d2, vic])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))
        self.assertEqual(task.twilight_fight_once(), 'victory')
        clicked = [c[0][0] for c in task.device.click.call_args_list]
        self.assertEqual(clicked, [
            assets.TWILIGHT_ENTER, assets.DIALOG_ENTER, assets.DIALOG_CONFIRM, assets.RESULT_CONFIRM,
        ])

    def test_fight_once_dismisses_enemy_intro_overlay(self):
        from module.chaoszero import assets
        from module.chaoszero.chaoszero_ui import CLICK_CLOSE_POINT

        task = _new_task()
        task.handle_maintenance = Mock(return_value=False)
        task.handle_download_confirm = Mock(return_value=False)
        task.handle_policy_result = Mock(return_value=False)
        task.handle_connect_failed = Mock(return_value=False)
        task.handle_announce = Mock(return_value=False)
        task.handle_checkin_popup = Mock(return_value=False)
        task.handle_pass_page = Mock(return_value=False)
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task.wait_until_disappear = Mock(return_value=True)
        task.tap_point = Mock()

        intro = _frame_with('enemy_intro_hint.png', (500, 645, 780, 695))
        vic = _blank_with_buttons(assets.TWILIGHT_VICTORY, assets.RESULT_CONFIRM)
        task.device.image = _blank_with_buttons(assets.TWILIGHT_ENTER)
        frames = iter([intro, vic])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))
        self.assertEqual(task.twilight_fight_once(), 'victory')
        task.tap_point.assert_called_once_with(*CLICK_CLOSE_POINT, name='CHAOSZERO_CLICK_CLOSE')

    def test_fight_once_classifies_result_without_victory_as_defeat(self):
        from module.chaoszero import assets
        from module.chaoszero import twilight as twilight_mod

        task = _new_task()
        task.ui_additional = Mock(return_value=False)
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task.wait_until_disappear = Mock(return_value=True)
        task._read_result_title = Mock(return_value='挑戰失敗')

        res = _blank_with_buttons(assets.RESULT_CONFIRM)
        task.device.image = res
        with patch.object(twilight_mod, 'Timer') as mock_timer:
            t_inst = Mock()
            t_inst.start.return_value = t_inst
            t_inst.started.return_value = True
            t_inst.reached.return_value = True
            mock_timer.return_value = t_inst
            self.assertEqual(task.twilight_fight_once(), 'defeat')

    def test_fight_once_handles_rogue_defeat_tip(self):
        from module.chaoszero import assets

        task = _new_task()
        task.ui_additional = Mock(return_value=False)
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task.wait_until_disappear = Mock(return_value=True)
        defeat = _frame_with('defeat_tip_stage6.png', (580, 80, 700, 210))
        map_frame = _blank_with_buttons(assets.TWILIGHT_MAP_TITLE)
        task.device.image = defeat
        frames = iter([defeat, map_frame])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))
        self.assertEqual(task.twilight_fight_once(), 'defeat')
        task.device.click.assert_any_call(assets.ROGUE_DEFEAT_TIP)

    def test_return_to_map_presses_defeat_tip_next_to_reach_map(self):
        from module.chaoszero import assets

        task = _new_task()
        task.ui_additional = Mock(return_value=False)
        task.wait_until_still = Mock(return_value=True)
        defeat = _frame_with('defeat_tip_stage6.png', (580, 80, 700, 210))
        map_frame = _blank_with_buttons(assets.TWILIGHT_MAP_TITLE)
        task.device.image = defeat
        frames = iter([map_frame])
        task.device.screenshot = Mock(side_effect=lambda: setattr(task.device, 'image', next(frames)))
        self.assertTrue(task.twilight_return_to_map())
        task.device.click.assert_called_once_with(assets.ROGUE_DEFEAT_TIP)

    def test_fight_once_ocr_defeat_fallback_after_battle(self):
        from module.chaoszero import assets
        from module.chaoszero import twilight as twilight_mod

        task = _new_task()
        task.ui_additional = Mock(return_value=False)
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task.tap_point = Mock()
        task._read_result_title = Mock(return_value='挑戰失敗')
        task.ui_gold_count = Mock(return_value=100)
        task.ui_battle_appear = Mock(side_effect=[True, False])
        task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)

        with patch.object(twilight_mod, 'Timer') as mock_timer:
            t_inst = Mock()
            t_inst.start.return_value = t_inst
            t_inst.started.return_value = True
            t_inst.reached.return_value = True
            mock_timer.return_value = t_inst
            self.assertEqual(task.twilight_fight_once(), 'defeat')
        task.tap_point.assert_called_once_with(1122, 662, name='CHAOSZERO_TWILIGHT_DEFEAT_CONFIRM')

    def test_fight_once_returns_not_started_after_three_presses(self):
        from module.chaoszero import assets
        from module.chaoszero import twilight as twilight_mod

        task = _new_task()
        task.ui_additional = Mock(return_value=False)
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task.ui_battle_appear = Mock(return_value=False)
        task.device.image = _blank_with_buttons(assets.TWILIGHT_ENTER)

        with patch.object(twilight_mod, 'Timer') as mock_timer:
            t_inst = Mock()
            t_inst.start.return_value = t_inst
            t_inst.started.return_value = True
            t_inst.reached.return_value = True
            mock_timer.return_value = t_inst
            self.assertEqual(task.twilight_fight_once(), 'not_started')
        self.assertEqual(task.device.click.call_count, 3)

    def test_run_clears_all_claims_and_schedules_reset(self):
        from module.chaoszero.twilight import TWILIGHT_NODES

        task = _new_task()
        reset_at = datetime.datetime(2026, 12, 28, 2, 7)
        task.ui_page_appear = Mock(return_value=True)
        task.twilight_open = Mock(return_value=True)
        task.twilight_reset_target = Mock(return_value=reset_at)
        task.twilight_pick_node = Mock(side_effect=[TWILIGHT_NODES[0], 'done'])
        task.twilight_open_stage = Mock(return_value=True)
        task.twilight_enter_save_config = Mock(return_value=True)
        task.twilight_fight_once = Mock(return_value='victory')
        task.twilight_return_to_map = Mock(return_value=True)
        task.twilight_node_cleared = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        task.twilight_reward_red_dot = Mock(return_value=True)
        task.twilight_claim_rewards = Mock(return_value=1)
        task.twilight_quit = Mock(return_value=True)

        task.run()
        task.twilight_fight_once.assert_called_once_with()
        task.twilight_claim_rewards.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(target=reset_at)

    def test_run_stops_on_defeat_claims_and_schedules_reset(self):
        from module.chaoszero.twilight import TWILIGHT_NODES

        task = _new_task()
        reset_at = datetime.datetime(2026, 12, 28, 2, 7)
        task.ui_page_appear = Mock(return_value=True)
        task.twilight_open = Mock(return_value=True)
        task.twilight_reset_target = Mock(return_value=reset_at)
        task.twilight_pick_node = Mock(side_effect=[TWILIGHT_NODES[0], TWILIGHT_NODES[1]])
        task.twilight_open_stage = Mock(return_value=True)
        task.twilight_enter_save_config = Mock(return_value=True)
        task.twilight_fight_once = Mock(side_effect=['victory', 'defeat'])
        task.twilight_return_to_map = Mock(return_value=True)
        task.twilight_node_cleared = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        task.twilight_reward_red_dot = Mock(return_value=True)
        task.twilight_claim_rewards = Mock(return_value=1)
        task.twilight_quit = Mock(return_value=True)

        task.run()
        self.assertEqual(task.twilight_fight_once.call_count, 2)
        task.twilight_claim_rewards.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(target=reset_at)

    def test_run_treats_still_zero_stars_as_defeat(self):
        from module.chaoszero.twilight import TWILIGHT_NODES

        task = _new_task()
        reset_at = datetime.datetime(2026, 12, 28, 2, 7)
        task.ui_page_appear = Mock(return_value=True)
        task.twilight_open = Mock(return_value=True)
        task.twilight_reset_target = Mock(return_value=reset_at)
        task.twilight_pick_node = Mock(return_value=TWILIGHT_NODES[0])
        task.twilight_open_stage = Mock(return_value=True)
        task.twilight_enter_save_config = Mock(return_value=True)
        task.twilight_fight_once = Mock(return_value='returned')
        task.twilight_return_to_map = Mock(return_value=True)
        task.twilight_node_cleared = Mock(return_value=False)
        task.appear = Mock(return_value=True)
        task.twilight_reward_red_dot = Mock(return_value=False)
        task.twilight_claim_rewards = Mock()
        task.twilight_quit = Mock(return_value=True)

        task.run()
        task.twilight_fight_once.assert_called_once_with()
        task.twilight_claim_rewards.assert_not_called()
        task.config.task_delay.assert_called_once_with(target=reset_at)

    def test_run_already_done_claims_red_dot_without_fighting(self):
        task = _new_task()
        reset_at = datetime.datetime(2026, 12, 28, 2, 7)
        task.ui_page_appear = Mock(return_value=True)
        task.twilight_open = Mock(return_value=True)
        task.twilight_reset_target = Mock(return_value=reset_at)
        task.twilight_pick_node = Mock(return_value='done')
        task.twilight_fight_once = Mock()
        task.appear = Mock(return_value=True)
        task.twilight_reward_red_dot = Mock(return_value=True)
        task.twilight_claim_rewards = Mock(return_value=1)
        task.twilight_quit = Mock(return_value=True)

        task.run()
        task.twilight_fight_once.assert_not_called()
        task.twilight_claim_rewards.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(target=reset_at)

    def test_run_not_started_retries_in_15_minutes(self):
        from module.chaoszero.twilight import TWILIGHT_NODES

        task = _new_task()
        task.ui_page_appear = Mock(return_value=True)
        task.twilight_open = Mock(return_value=True)
        task.twilight_reset_target = Mock(return_value=datetime.datetime(2026, 12, 28, 2, 7))
        task.twilight_pick_node = Mock(return_value=TWILIGHT_NODES[0])
        task.twilight_open_stage = Mock(return_value=True)
        task.twilight_enter_save_config = Mock(return_value=True)
        task.twilight_fight_once = Mock(return_value='not_started')
        task.twilight_return_to_map = Mock(return_value=True)
        task.appear = Mock(return_value=True)
        task.twilight_reward_red_dot = Mock(return_value=False)
        task.twilight_claim_rewards = Mock()
        task.twilight_quit = Mock(return_value=True)

        task.run()
        task.config.task_delay.assert_called_once_with(minute=15)


class ChaoszeroTwilightScreenshotTests(unittest.TestCase):
    """Full-screenshot matrix against the locally archived 2026-12-22 frames."""

    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        from module.chaoszero import assets
        for btn in (assets.TWILIGHT_MODE_ENTRY, assets.TWILIGHT_MAP_TITLE,
                    assets.TWILIGHT_STAGE_CONFIG, assets.TWILIGHT_SAVE_TITLE,
                    assets.TWILIGHT_ENTER, assets.DIALOG_CONFIRM,
                    assets.TWILIGHT_VICTORY, assets.TWILIGHT_REWARD_TITLE,
                    assets.DIALOG_ENTER, assets.RESULT_CONFIRM, assets.SIM_PAGE,
                    assets.SIM_TITLE):
            self.addCleanup(btn.clear_offset)

    def _shot(self, name):
        path = os.path.join(SHOT_DIR, name)
        if not os.path.exists(path):
            self.skipTest(f'{path} not archived')
        return load_image(path)

    def test_all_eight_templates_separate_cleanly(self):
        from module.chaoszero import assets

        shots = {
            'sim': self._shot('twilight_00_sim_hub_20261222.png'),
            'sim_ret': self._shot('sim_hub_returned_20261222.png'),
            'mode': self._shot('twilight_01_mode_select_20261222.png'),
            'map0': self._shot('twilight_02_map_00_20261222.png'),
            'detail': self._shot('twilight_03_stage_detail_20261222.png'),
            'detail_buff': self._shot('twilight_04_stage_detail_buff_20261222.png'),
            'save': self._shot('twilight_05_save_config_20261222.png'),
            'partner': self._shot('twilight_06_dialog_partner_20261222.png'),
            'memory': self._shot('twilight_07_dialog_memory_20261222.png'),
            'victory': self._shot('twilight_08_result_victory_20261222.png'),
            'defeat': self._shot('twilight_defeat_20261222.png'),
            'map3': self._shot('twilight_09_map_03_20261222.png'),
            'reward': self._shot('twilight_10_reward_modal_20261222.png'),
        }

        expected = {
            assets.TWILIGHT_MODE_ENTRY: {'mode'},
            assets.TWILIGHT_MAP_TITLE: {'map0', 'map3'},
            assets.TWILIGHT_STAGE_CONFIG: {'detail', 'detail_buff'},
            assets.TWILIGHT_SAVE_TITLE: {'save'},
            assets.TWILIGHT_ENTER: {'save'},
            assets.DIALOG_CONFIRM: {'memory'},
            assets.TWILIGHT_VICTORY: {'victory'},
            assets.TWILIGHT_REWARD_TITLE: {'reward'},
        }
        for btn, positives in expected.items():
            for key, image in shots.items():
                matched = btn.match(image, offset=(20, 20))
                if key in positives:
                    self.assertTrue(matched, f'{btn.name} should match {key}')
                else:
                    self.assertFalse(matched, f'{btn.name} must not match {key}')

        self.assertTrue(assets.SIM_PAGE.match(shots['sim'], offset=(20, 20)))
        self.assertFalse(assets.SIM_PAGE.match(shots['sim_ret'], offset=(20, 20)))
        self.assertTrue(assets.SIM_TITLE.match(shots['sim'], offset=(20, 20)))
        self.assertTrue(assets.SIM_TITLE.match(shots['sim_ret'], offset=(20, 20)))
        for key, image in shots.items():
            if key not in ('sim', 'sim_ret'):
                self.assertFalse(assets.SIM_TITLE.match(image, offset=(20, 20)),
                                 f'SIM_TITLE must not match {key}')
        self.assertTrue(assets.DIALOG_ENTER.match(shots['partner'], offset=(20, 20)))
        self.assertTrue(assets.RESULT_CONFIRM.match(shots['victory'], offset=(20, 20)))
        self.assertTrue(assets.ROGUE_DEFEAT_TIP.match(shots['defeat'], offset=(18, 12), similarity=0.85))
        self.assertFalse(assets.RESULT_CONFIRM.match(shots['defeat'], offset=(20, 20)))


if __name__ == '__main__':
    unittest.main()
