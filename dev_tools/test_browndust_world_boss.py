"""Offline regressions for Brown Dust II World Boss team page recovery and auto battle."""

import glob
import os
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np
from PIL import Image

from module.config import server

_IMPORT_SERVER = server.server
try:
    server.set_server('browndust')

    from module.browndust.assets import (EVENT_ENTRY, EVENT_SCHEDULE,  # noqa: E402
                                     EVENT_TAB_CHALLENGE, EVENT_TAB_MISSION,
                                     EVENT_TAB_NORMAL, EVENT_TAB_SHOP,
                                     EVENT_TAB_STORY, EVENT_TAB_TRACKER,
                                     MAIN_HOME_ICON, WB_BATTLE_START,
                                     WB_EDIT_TEAM, WB_RECOMMEND,
                                     WB_RECOMMEND_TITLE, WB_RESULT_BACK,
                                     WB_TEAM_HEADER)
    from module.browndust.browndust_ui import (BrowndustUI, page_event,  # noqa: E402
                                           page_world_boss,
                                           page_world_boss_team)
    from module.browndust.world_boss import (AUTO_BATTLE, AUTO_GLOW,  # noqa: E402
                                         EventWorldBoss, TEAM_TAB_EDIT,
                                         TEAM_TAB_FORMATION, TEAM_TAB_GEAR,
                                         _auto_glow_ratio)
finally:
    server.set_server(_IMPORT_SERVER)


class DummyWorldBoss(EventWorldBoss, BrowndustUI):
    pass


class BrowndustWorldBossTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')
        self.task = DummyWorldBoss.__new__(DummyWorldBoss)
        self.task.device = Mock()
        self.task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        for btn in (
            EVENT_ENTRY, EVENT_SCHEDULE, EVENT_TAB_CHALLENGE, EVENT_TAB_MISSION,
            EVENT_TAB_NORMAL, EVENT_TAB_SHOP, EVENT_TAB_STORY, EVENT_TAB_TRACKER,
            MAIN_HOME_ICON, WB_EDIT_TEAM, WB_RECOMMEND, WB_RECOMMEND_TITLE, WB_TEAM_HEADER,
        ):
            self.addCleanup(btn.clear_offset)

    def test_season_requires_stable_active_button_even_with_garbled_countdown(self):
        self.task.wait_until_still = Mock(return_value=True)
        WB_EDIT_TEAM.ensure_template()
        x1, y1, x2, y2 = WB_EDIT_TEAM.area
        button = self.task.device.image[y1:y2, x1:x2]
        button[:] = WB_EDIT_TEAM.image
        with patch('module.browndust.world_boss.Ocr') as ocr:
            ocr.return_value.ocr.return_value = '距离开始还剩3天'
            self.assertFalse(self.task.world_boss_started())
            ocr.return_value.ocr.return_value = '距离结束还剩3天'
            self.assertTrue(self.task.world_boss_started())
            ocr.return_value.ocr.return_value = '5%弃如3e'
            self.task.device.screenshot.side_effect = lambda: button.__setitem__(slice(None), WB_EDIT_TEAM.image // 2)
            self.assertFalse(self.task.world_boss_started())
        self.task.device.click.assert_not_called()

    def test_closed_season_after_team_failure_does_not_start_a_fight(self):
        self.task.world_boss_enter = Mock(return_value=True)
        self.task.world_boss_started = Mock(side_effect=[True, False])
        self.task.ensure_team = Mock(return_value=False)
        self.task.ui_goto = Mock()
        self.task.wb_battle = Mock()
        self.task.event_world_boss_run()
        self.task.wb_battle.assert_not_called()
        self.task.ui_goto.assert_called_once_with(page_event)

    def test_team_header_matches_template_and_links_to_world_boss(self):
        WB_TEAM_HEADER.ensure_template()
        x1, y1, x2, y2 = WB_TEAM_HEADER.area
        self.task.device.image[y1:y2, x1:x2] = WB_TEAM_HEADER.image

        self.assertTrue(WB_TEAM_HEADER.match(self.task.device.image, offset=(20, 20)))
        self.assertIn(page_world_boss_team, BrowndustUI.pages)
        self.assertIn(page_world_boss, page_world_boss_team.links)
        self.assertIn(page_event, page_world_boss.links)

    def test_ensure_team_switches_left_tab_to_reveal_recommend(self):
        state = {'recommend_visible': False}
        clicks = []

        def fake_click(button):
            clicks.append(button)
            if button is TEAM_TAB_FORMATION:
                state['recommend_visible'] = True

        def fake_appear(button, **kwargs):
            if button is WB_TEAM_HEADER:
                return True
            if button is WB_RECOMMEND:
                return state['recommend_visible']
            return False

        def fake_wait(button, **kwargs):
            if button is WB_EDIT_TEAM:
                return True
            if button is WB_RECOMMEND:
                return state['recommend_visible']
            if button is WB_RECOMMEND_TITLE:
                return True
            return False

        self.task.device.click = Mock(side_effect=fake_click)
        self.task.appear = Mock(side_effect=fake_appear)
        self.task.wait_until_appear = Mock(side_effect=fake_wait)
        self.task.wait_until_disappear = Mock(return_value=True)
        self.task.wait_until_still = Mock(return_value=True)
        self.task.recommend_use_top = Mock(return_value=True)
        self.task.team_back = Mock(return_value=True)
        self.task.loop = lambda **kwargs: iter(range(1))

        self.assertTrue(self.task.ensure_team())
        self.assertIn(TEAM_TAB_FORMATION, clicks)
        self.assertIn(WB_RECOMMEND, clicks)
        self.task.recommend_use_top.assert_called_once()
        self.task.team_back.assert_called_once()

    def test_ensure_team_backs_out_when_recommend_never_appears(self):
        clicks = []
        self.task.device.click = Mock(side_effect=lambda b: clicks.append(b))
        self.task.appear = Mock(side_effect=lambda b, **kw: b is WB_TEAM_HEADER)
        self.task.wait_until_appear = Mock(side_effect=lambda b, **kw: b is WB_EDIT_TEAM)
        self.task.team_back = Mock(return_value=True)
        self.task.loop = lambda **kwargs: iter(range(1))

        self.assertFalse(self.task.ensure_team())
        self.assertEqual(
            clicks,
            [WB_EDIT_TEAM, TEAM_TAB_FORMATION, TEAM_TAB_GEAR, TEAM_TAB_FORMATION, TEAM_TAB_EDIT],
        )
        self.task.team_back.assert_called_once()

    def test_real_auto_battle_running_rejects_blue_tent(self):
        shot = os.environ.get('BROWNDUST_WORLD_BOSS_IMAGE')
        if not shot or not os.path.isfile(shot):
            self.skipTest('Set BROWNDUST_WORLD_BOSS_IMAGE to an auto-battle screenshot')
        bgr = cv2.imdecode(np.fromfile(shot, dtype=np.uint8), cv2.IMREAD_COLOR)
        bgr = cv2.resize(bgr, (1280, 720), interpolation=cv2.INTER_CUBIC)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        self.assertTrue(WB_BATTLE_START.match(rgb, offset=(20, 20)))
        self.assertLess(_auto_glow_ratio(rgb), 0.38)
        self.task.device.image = rgb
        self.assertFalse(self.task.auto_battle_running(stable=True))

    def test_auto_battle_running_accepts_synthetic_glow(self):
        # Synthetic AUTO ON frame with 55% vivid cyan-blue glow inside AUTO_GLOW
        glow_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        x0, y0, x1, y1 = AUTO_GLOW
        rows = max(1, int((y1 - y0) * 0.56))
        glow_img[y0:y0 + rows, x0:x1] = (80, 175, 245)
        self.task.device.image = glow_img
        self.assertTrue(self.task.auto_battle_running(stable=True))

    def test_wait_battle_ready_ignores_black_loading_frames(self):
        WB_BATTLE_START.ensure_template()
        x1, y1, x2, y2 = WB_BATTLE_START.area
        black = np.zeros((720, 1280, 3), dtype=np.uint8)
        ready = black.copy()
        ready[y1:y2, x1:x2] = WB_BATTLE_START.image
        frames = [black, black, ready]

        def step_frames(timeout=30):
            for im in frames:
                self.task.device.image = im
                yield im

        self.task.device.stuck_record_clear = Mock()
        self.task.loop = step_frames
        self.assertTrue(self.task._wait_battle_ready(timeout=5))

    def test_wb_battle_stops_when_battle_hud_never_appears(self):
        self.task.wait_until_appear = Mock(return_value=True)
        self.task.wait_until_still = Mock(return_value=True)
        self.task.tap_asset = Mock()
        self.task.wait_until_disappear = Mock(return_value=True)
        self.task._wait_battle_ready = Mock(return_value=False)
        self.task.auto_battle_on = Mock()
        self.task.wb_wait_end = Mock()

        self.assertEqual(self.task.wb_battle('test'), (None, 0))
        self.task.device.save_screenshot.assert_called_once_with(genre='world_boss_no_hud')
        self.task.auto_battle_on.assert_not_called()
        self.task.wb_wait_end.assert_not_called()

    def test_wb_wait_end_starts_timer_and_recovers_battle_stall(self):
        state = {'frame': 0, 'stalled': True}

        def fake_appear(btn, **kwargs):
            if btn is WB_RESULT_BACK:
                return not state['stalled']
            if btn is WB_BATTLE_START:
                return state['stalled']
            return False

        def fake_click(btn):
            if btn is AUTO_BATTLE:
                state['stalled'] = False

        self.task.device.click = Mock(side_effect=fake_click)
        self.task.device.stuck_record_clear = Mock()
        self.task.handle_payment_error = Mock(return_value=False)
        self.task.appear = Mock(side_effect=fake_appear)
        self.task.auto_battle_running = Mock(return_value=True)
        self.task.auto_battle_on = Mock()
        self.task.loop = lambda timeout=900: iter(range(10))

        timer_inst = Mock()
        timer_inst.start.return_value = timer_inst
        # Frame 0 must NOT trigger timer immediately; checks 1 and 2 are both stalled -> force-tap AUTO_BATTLE
        timer_inst.reached.side_effect = [False, True, True, False]

        with patch('module.browndust.world_boss.Timer', return_value=timer_inst):
            self.assertTrue(self.task.wb_wait_end())

        timer_inst.start.assert_called_once()
        self.task.auto_battle_on.assert_not_called()
        self.task.device.click.assert_called_once_with(AUTO_BATTLE)

    def test_event_entry_matches_current_banner_and_rejects_other_screens(self):
        self.assertEqual(EVENT_ENTRY.area, (1074, 382, 1166, 430))
        self.assertEqual(EVENT_ENTRY.button, (1074, 382, 1166, 430))

        lobby_path = 'screenshots/browndust/lobby_20261219_184330.png'
        if os.path.exists(lobby_path):
            lobby = np.array(
                Image.open(lobby_path).convert('RGB').resize((1280, 720), Image.LANCZOS)
            )
            self.assertTrue(EVENT_ENTRY.match(lobby, offset=(20, 20)))
            self.assertTrue(MAIN_HOME_ICON.match(lobby, offset=(20, 20)))

        positive = os.path.abspath(lobby_path)
        for shot_path in sorted(glob.glob('screenshots/browndust/*.png')):
            if os.path.abspath(shot_path) == positive:
                continue
            shot = np.array(Image.open(shot_path).convert('RGB'))
            if shot.shape != (720, 1280, 3):
                continue
            with self.subTest(screenshot=shot_path):
                self.assertFalse(EVENT_ENTRY.match(shot, offset=(20, 20)))

    def test_event_home_tabs_match_current_skin_and_reject_non_event_screens(self):
        tabs = (
            EVENT_TAB_STORY,
            EVENT_TAB_NORMAL,
            EVENT_TAB_CHALLENGE,
            EVENT_TAB_TRACKER,
            EVENT_TAB_MISSION,
            EVENT_TAB_SHOP,
        )
        event_home_path = 'screenshots/browndust/event_home_20261219_185753.png'
        if os.path.exists(event_home_path):
            event_home = np.array(
                Image.open(event_home_path).convert('RGB').resize((1280, 720), Image.LANCZOS)
            )
            self.assertTrue(EVENT_SCHEDULE.match(event_home, offset=(20, 20)))
            for tab in tabs:
                with self.subTest(tab=tab.name):
                    self.assertTrue(tab.match(event_home, offset=(20, 20)))

        skip_names = {'活动页.png', '活动行程.png', os.path.basename(event_home_path)}
        for shot_path in sorted(glob.glob('screenshots/browndust/*.png')):
            if os.path.basename(shot_path) in skip_names:
                continue
            shot = np.array(Image.open(shot_path).convert('RGB'))
            if shot.shape != (720, 1280, 3):
                continue
            for tab in tabs:
                with self.subTest(screenshot=shot_path, tab=tab.name):
                    self.assertFalse(tab.match(shot, offset=(20, 20)))


if __name__ == '__main__':
    unittest.main()
