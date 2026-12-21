import os
import tempfile
import unittest
from itertools import count
from unittest.mock import Mock, call, patch

import numpy as np

from module.base.utils import load_image
from module.config import server


class TestResonanceProfile(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_profile_more_info_matches_updated_drawer_button(self):
        from PIL import Image
        from module.resonance import assets

        path = 'screenshots/resonance/profile_drawer_20261219.png'
        if not os.path.exists(path):
            return
        image = np.array(Image.open(path).convert('RGB'))
        self.assertTrue(assets.PROFILE_DRAWER_CHECK.match(image, offset=(5, 5)))
        self.assertTrue(assets.PROFILE_MORE_INFO.match(image, offset=(5, 5)))

    def test_prestige_thresholds_and_city_matching(self):
        from module.resonance.profile import match_prestige_city, prestige_points_to_level

        cases = (
            (0, 1), (499, 1), (500, 1), (999, 1), (1000, 2),
            (2500, 5), (3499, 5), (3500, 6), (7500, 10),
            (9000, 11), (15000, 15), (17000, 16), (21574, 18), (23000, 19), (25000, 20), (143654, 20),
        )
        for pts, expected_lv in cases:
            self.assertEqual(prestige_points_to_level(pts), expected_lv, msg='pts=%d' % pts)

        ocr_cases = (
            ('修格里坡', '修格里城'),
            ('7号自由港', '七号自由港'),
            ('曼德矿场', '曼德矿场'),
            ('贡露坡', '贡露城'),
            ('海角坡', '海角城'),
            ('塔图站', '塔图站'),
            ('明数据中心', '澄明数据中心'),
            ('妮塔发射中心', '阿妮塔发射中心'),
            ('铁山啵', '铁山城'),
            ('岚心坡', '岚心城'),
            ('雪金坡', '雪金城'),
            ('式林源', '武林源'),
        )
        for raw, expected in ocr_cases:
            self.assertEqual(match_prestige_city(raw), expected, msg='raw=%r' % raw)

    def test_crew_role_matching_protects_alters(self):
        from module.resonance.columba import load_columba_data
        from module.resonance.profile import match_crew_role

        known = set(load_columba_data()['resonance_skills'].keys())
        self.assertIsNone(match_crew_role('卡塔斯·业火', known))
        self.assertIsNone(match_crew_role('卡塔斯业火', known))
        self.assertIsNone(match_crew_role('夏洛蒂·澄心', known))
        self.assertEqual(match_crew_role('马吉拉星仪', known), '马吉拉·星仪')
        self.assertEqual(match_crew_role('卡洛淋_l', known), '卡洛琳')
        self.assertEqual(match_crew_role('真唉_」', known), '真咲')
        self.assertEqual(match_crew_role('伊卡拉」', known), '伊卡菈')
        self.assertEqual(match_crew_role('那由他', known), '那由他')
        self.assertIsNone(match_crew_role('圣剑波克士', known))
        self.assertIsNone(match_crew_role('伽罗尔', known))
        self.assertIsNone(match_crew_role('柯娜', known))
        self.assertEqual(match_crew_role('狮鬓', known), '狮鬃')
        self.assertEqual(match_crew_role('乌刹', known), '乌刹娜')
        self.assertEqual(match_crew_role('罗洁尔定格', known), '罗洁尔·定格')
        self.assertEqual(match_crew_role('静流逐夏', known), '静流·逐夏')
        self.assertEqual(match_crew_role('冯里奈', known), '冯·里奈')
        self.assertEqual(match_crew_role('蓝鹊儿', known), '蓝鹊儿')

    def test_classify_crew_resonance_templates_0_to_5(self):
        from module.resonance import assets
        from module.resonance.profile import _crew_x0, classify_crew_resonance

        for expected in range(6):
            tmpl = getattr(assets, 'TEMPLATE_CREW_RES_%d' % expected).image
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            x0 = _crew_x0(col=2)
            y0 = 150
            frame[y0:y0 + 39, x0 + 134:x0 + 162] = tmpl
            self.assertEqual(classify_crew_resonance(frame, x0, y0), expected, msg='digit=%d' % expected)

    def test_fatigue_item_plan_and_recovery_minutes(self):
        from module.resonance.fatigue import (
            choose_fatigue_item_plan, compute_fatigue_recovery_minutes,
        )

        items = [
            {'key': 'lollipop', 'recover': 60, 'owned': 8},
            {'key': 'gum', 'recover': 100, 'owned': 89},
            {'key': 'cactus', 'recover': 900, 'owned': 0},
        ]
        # Prefer lollipop first, avoid wasting past 0 when 2 lollipops cover shortfall
        self.assertEqual(choose_fatigue_item_plan(150, 95, items), ('lollipop', 2))
        self.assertEqual(choose_fatigue_item_plan(90, 95, items), ('lollipop', 1))

        # Fall back to gum when lollipop owned == 0
        no_lolli = [{'key': 'lollipop', 'recover': 60, 'owned': 0}] + items[1:]
        self.assertEqual(choose_fatigue_item_plan(220, 150, no_lolli), ('gum', 2))

        # Empty consumables -> None (never spend premium currency)
        empty = [{'key': 'lollipop', 'recover': 60, 'owned': 0}]
        self.assertIsNone(choose_fatigue_item_plan(200, 100, empty))

        # 6 min per missing fatigue point + 2 min buffer
        self.assertEqual(compute_fatigue_recovery_minutes(800, 912, 100), 0)
        self.assertEqual(compute_fatigue_recovery_minutes(890, 912, 30), 8 * 6 + 2)

    def test_fatigue_tiers_bento_first_and_rest_area_soda(self):
        from datetime import datetime
        from module.resonance import assets
        from module.resonance.columba import load_columba_data
        from module.resonance.fatigue import (
            FATIGUE_ITEM_TIERS, SKIP_NO_PROMPT_INNER, ResonanceFatigue, bento_min_fatigue, bento_slot_key,
            choose_fatigue_item_plan, is_bento_done_for_slot, is_rest_area_done_today, mark_bento_done,
            mark_rest_area_done, nearest_rest_area_city, normalize_fatigue_item_mode, server_day_key,
        )

        self.assertEqual(normalize_fatigue_item_mode(False), 'none')
        self.assertEqual(normalize_fatigue_item_mode(True), 'all')
        self.assertEqual(normalize_fatigue_item_mode('lollipop_gum'), 'lollipop_gum')
        self.assertEqual(normalize_fatigue_item_mode('invalid'), 'none')

        items_gum_cactus = [
            {'key': 'lollipop', 'recover': 60, 'owned': 0},
            {'key': 'gum', 'recover': 100, 'owned': 5},
            {'key': 'cactus', 'recover': 900, 'owned': 2},
        ]
        self.assertIsNone(choose_fatigue_item_plan(200, 120, items_gum_cactus, FATIGUE_ITEM_TIERS['lollipop']))
        self.assertEqual(choose_fatigue_item_plan(200, 120, items_gum_cactus, FATIGUE_ITEM_TIERS['lollipop_gum']), ('gum', 2))
        self.assertEqual(choose_fatigue_item_plan(800, 500, items_gum_cactus[:1] + items_gum_cactus[2:], FATIGUE_ITEM_TIERS['all']), ('cactus', 1))

        # 05:00 server reset boundary & daily persistence
        self.assertEqual(server_day_key(datetime(2026, 11, 25, 4, 59)), '2026-11-24')
        self.assertEqual(server_day_key(datetime(2026, 11, 25, 5, 0)), '2026-11-25')
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'daily.json')
            self.assertFalse(is_rest_area_done_today(state_path, now=datetime(2026, 11, 25, 21, 0)))
            mark_rest_area_done(state_path, now=datetime(2026, 11, 25, 21, 0))
            self.assertTrue(is_rest_area_done_today(state_path, now=datetime(2026, 11, 26, 4, 59)))
            self.assertFalse(is_rest_area_done_today(state_path, now=datetime(2026, 11, 26, 5, 1)))

            # Free bento slots (05:00 / 12:00 / 18:00) & thresholds
            self.assertEqual(bento_slot_key(datetime(2026, 11, 26, 4, 59)), '2026-11-25:18')
            self.assertEqual(bento_slot_key(datetime(2026, 11, 26, 5, 0)), '2026-11-26:05')
            self.assertEqual(bento_slot_key(datetime(2026, 11, 26, 11, 59)), '2026-11-26:05')
            self.assertEqual(bento_slot_key(datetime(2026, 11, 26, 12, 0)), '2026-11-26:12')
            self.assertEqual(bento_slot_key(datetime(2026, 11, 26, 17, 59)), '2026-11-26:12')
            self.assertEqual(bento_slot_key(datetime(2026, 11, 26, 18, 0)), '2026-11-26:18')
            self.assertEqual(bento_slot_key(datetime(2026, 11, 26, 23, 59)), '2026-11-26:18')

            self.assertEqual(bento_min_fatigue(datetime(2026, 11, 26, 17, 30), soda_pending=True), 480)
            self.assertEqual(bento_min_fatigue(datetime(2026, 11, 26, 17, 30), soda_pending=False), 180)
            self.assertEqual(bento_min_fatigue(datetime(2026, 11, 26, 18, 0), soda_pending=True), 60)
            self.assertEqual(bento_min_fatigue(datetime(2026, 11, 27, 4, 59), soda_pending=False), 60)

            self.assertFalse(is_bento_done_for_slot(state_path, now=datetime(2026, 11, 25, 21, 0)))
            mark_bento_done(state_path, now=datetime(2026, 11, 25, 21, 0))
            self.assertTrue(is_rest_area_done_today(state_path, now=datetime(2026, 11, 25, 21, 0)))
            self.assertTrue(is_bento_done_for_slot(state_path, now=datetime(2026, 11, 26, 4, 59)))
            self.assertFalse(is_bento_done_for_slot(state_path, now=datetime(2026, 11, 26, 5, 0)))
            mark_bento_done(state_path, now=datetime(2026, 11, 26, 12, 5))
            self.assertTrue(is_bento_done_for_slot(state_path, now=datetime(2026, 11, 26, 17, 59)))
            self.assertFalse(is_bento_done_for_slot(state_path, now=datetime(2026, 11, 26, 18, 0)))

        data = load_columba_data()
        rest_city, dist_f = nearest_rest_area_city('阿妮塔战备工厂', {}, data)
        self.assertEqual(rest_city, '七号自由港')
        self.assertGreater(dist_f, 0)
        self.assertEqual(nearest_rest_area_city('修格里城', {}, data), ('修格里城', 0))

        # Bento first avoids spending lollipop/gum when bento alone closes the shortfall
        fat = ResonanceFatigue.__new__(ResonanceFatigue)
        fat.device = Mock()
        fat.interval_timer = {}
        fat.ui_ensure = Mock()
        bento_ready = load_image(assets.BENTO_CHECK.file) + load_image(assets.BENTO_USE_ALL.file)
        bento_done = load_image(assets.BENTO_CHECK.file)
        fat.device.image = bento_ready
        fat.read_bento_fatigue = Mock(side_effect=[(880, 912), (880, 912), (808, 912)])
        b_frames = iter([bento_ready, bento_done])
        fat.device.screenshot.side_effect = lambda: setattr(fat.device, 'image', next(b_frames))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertTrue(fat.recover_fatigue(880, 912, 80, item_mode='none', use_bento=True))
        self.assertEqual(fat.device.click.call_args_list, [unittest.mock.call(assets.BENTO_USE_ALL)])

        # Bento confirmation modal (with shifted centered text) -> confirmed via GARBAGE_CONFIRM_OK, and ui_additional cancels safely
        bento_confirm = np.zeros((720, 1280, 3), dtype=np.uint8)
        bx1, by1, bx2, by2 = assets.BENTO_CONFIRM_MODAL.area
        bento_confirm[by1:by2, bx1 - 20:bx2 - 20] = load_image(
            assets.BENTO_CONFIRM_MODAL.file, assets.BENTO_CONFIRM_MODAL.area,
        )
        okx1, oky1, okx2, oky2 = assets.GARBAGE_CONFIRM_OK.area
        bento_confirm[oky1:oky2, okx1:okx2] = load_image(
            assets.GARBAGE_CONFIRM_OK.file, assets.GARBAGE_CONFIRM_OK.area,
        )
        fat_c = ResonanceFatigue.__new__(ResonanceFatigue)
        fat_c.device = Mock()
        fat_c.interval_timer = {}
        fat_c.ui_ensure = Mock()
        fat_c.device.image = bento_ready
        fat_c.read_bento_fatigue = Mock(side_effect=[(880, 912), (880, 912), (682, 912)])
        bc_frames = iter([bento_ready, bento_confirm, bento_done])
        fat_c.device.screenshot.side_effect = lambda: setattr(fat_c.device, 'image', next(bc_frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.0)):
            self.assertTrue(fat_c.recover_fatigue(880, 912, 80, item_mode='none', use_bento=True))
        self.assertEqual(
            fat_c.device.click.call_args_list,
            [unittest.mock.call(assets.BENTO_USE_ALL), unittest.mock.call(assets.GARBAGE_CONFIRM_OK)],
        )

        stray_ui = ResonanceFatigue.__new__(ResonanceFatigue)
        stray_ui.device = Mock()
        stray_ui.interval_timer = {}
        stray_ui.device.image = bento_confirm
        self.assertTrue(stray_ui.ui_additional())
        self.assertEqual(stray_ui.device.click.call_args_list, [unittest.mock.call(assets.BENTO_CONFIRM_MODAL)])

        err_shot = 'log/error/1795677579642/2026-11-26_15-19-39-605164.png'
        if os.path.exists(err_shot):
            im = load_image(err_shot)
            self.assertTrue(assets.BENTO_CONFIRM_MODAL.match(im, offset=(60, 10)))
            self.assertTrue(assets.GARBAGE_CONFIRM_OK.match(im, offset=(5, 5)))

        # Bento result overlay ('905 >> 869 / 疲劳值已消除36点') -> dismissed via BENTO_RESULT_MODAL
        bento_result = load_image(assets.BENTO_RESULT_MODAL.file)
        fat_r = ResonanceFatigue.__new__(ResonanceFatigue)
        fat_r.device = Mock()
        fat_r.interval_timer = {}
        fat_r.ui_ensure = Mock()
        fat_r.device.image = bento_ready
        fat_r.read_bento_fatigue = Mock(side_effect=[(905, 912), (905, 912), (869, 912)])
        br_frames = iter([bento_ready, bento_confirm, bento_result, bento_done])
        fat_r.device.screenshot.side_effect = lambda: setattr(fat_r.device, 'image', next(br_frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.0)):
            self.assertTrue(fat_r.recover_fatigue(905, 912, 40, item_mode='none', use_bento=True))
        self.assertEqual(
            fat_r.device.click.call_args_list,
            [
                unittest.mock.call(assets.BENTO_USE_ALL),
                unittest.mock.call(assets.GARBAGE_CONFIRM_OK),
                unittest.mock.call(assets.BENTO_RESULT_MODAL),
            ],
        )

        stray_result_ui = ResonanceFatigue.__new__(ResonanceFatigue)
        stray_result_ui.device = Mock()
        stray_result_ui.interval_timer = {}
        stray_result_ui.device.image = bento_result
        self.assertTrue(stray_result_ui.ui_additional())
        self.assertEqual(
            stray_result_ui.device.click.call_args_list,
            [unittest.mock.call(assets.BENTO_RESULT_MODAL)],
        )

        # Rest area drink flow: buy -> SKIP -> skip modal (ticks checkbox + confirm) -> fatigue -50 -> exhausted
        drink_page = load_image(assets.REST_AREA_DRINK_BUY.file)
        skip_page = load_image(assets.REST_AREA_SKIP.file)
        modal_unchecked = load_image(assets.REST_AREA_SKIP_MODAL.file) + load_image(assets.REST_AREA_SKIP_CONFIRM.file)
        modal_checked = modal_unchecked.copy()
        x1, y1, x2, y2 = SKIP_NO_PROMPT_INNER
        modal_checked[y1 + 2:y2 - 2, x1 + 2:x2 - 2] = (240, 240, 240)

        rest = ResonanceFatigue.__new__(ResonanceFatigue)
        rest.device = Mock()
        rest.interval_timer = {}
        rest.ui_ensure = Mock()
        rest.ui_goto_main = Mock()
        rest.device.image = drink_page
        # 1st drink drops 350 -> 300; 2nd drink fails after 2 clicks with no drop/cutscene -> stops cleanly
        rest.read_rest_drink_fatigue = Mock(side_effect=[
            (350, 912), (350, 912), (300, 912),
            (300, 912), (300, 912), (300, 912), (300, 912), (300, 912),
        ])
        r_frames = iter([
            drink_page, skip_page, modal_unchecked, modal_checked, drink_page,
            drink_page, drink_page, drink_page, drink_page, drink_page,
        ])
        rest.device.screenshot.side_effect = lambda: setattr(rest.device, 'image', next(r_frames))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            drinks, exhausted, latest = rest.drink_rest_area_soda(max_drinks=6)
        self.assertEqual(drinks, 1)
        self.assertTrue(exhausted)
        self.assertEqual(latest, (300, 912))
        clicked_names = [
            getattr(c[0][0], 'name', str(c[0][0])) for c in rest.device.click.call_args_list
        ]
        self.assertEqual(clicked_names, [
            'REST_AREA_DRINK_BUY', 'REST_AREA_SKIP', 'REST_AREA_SKIP_NO_PROMPT',
            'REST_AREA_SKIP_CONFIRM', 'REST_AREA_DRINK_BUY', 'REST_AREA_DRINK_BUY',
        ])

        # Buff overwrite confirm dialog ("再喝一杯") flow + real screenshot check
        again_modal = load_image(assets.REST_AREA_DRINK_AGAIN.file)
        rest2 = ResonanceFatigue.__new__(ResonanceFatigue)
        rest2.device = Mock()
        rest2.interval_timer = {}
        rest2.ui_ensure = Mock()
        rest2.ui_goto_main = Mock()
        rest2.device.image = drink_page
        rest2.read_rest_drink_fatigue = Mock(side_effect=[(340, 912), (340, 912), (290, 912)])
        r2_frames = iter([drink_page, again_modal, skip_page, drink_page])
        rest2.device.screenshot.side_effect = lambda: setattr(rest2.device, 'image', next(r2_frames))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            drinks2, exhausted2, latest2 = rest2.drink_rest_area_soda(max_drinks=1)
        self.assertEqual(drinks2, 1)
        self.assertFalse(exhausted2)
        self.assertEqual(latest2, (290, 912))
        self.assertEqual(
            [getattr(c[0][0], 'name', str(c[0][0])) for c in rest2.device.click.call_args_list],
            ['REST_AREA_DRINK_BUY', 'REST_AREA_DRINK_AGAIN', 'REST_AREA_SKIP'],
        )

        m_again = 'screenshots/resonance/replays/MuMu-20261126-084210-823.png'
        m_bar = 'screenshots/resonance/replays/MuMu-20261126-084229-879.png'
        if os.path.exists(m_again) and os.path.exists(m_bar):
            self.assertTrue(assets.REST_AREA_DRINK_AGAIN.match(load_image(m_again), offset=(5, 5)))
            self.assertFalse(assets.REST_AREA_DRINK_AGAIN.match(load_image(m_bar), offset=(5, 5)))

        from module.resonance.page import page_resonance_rest_area, page_resonance_rest_drink
        from module.resonance.resonance_ui import ResonanceUI
        rest_area_frame = load_image(assets.REST_AREA_DRINK_ENTRY.file)
        rest_open = ResonanceFatigue.__new__(ResonanceFatigue)
        rest_open.device = Mock()
        rest_open.interval_timer = {}
        rest_open.ui_ensure = Mock()
        rest_open.wait_until_still = Mock(return_value=True)
        rest_open.device.image = rest_area_frame
        open_frames = iter([rest_area_frame, rest_area_frame, drink_page])
        rest_open.device.screenshot.side_effect = lambda: setattr(rest_open.device, 'image', next(open_frames))
        with patch('module.base.timer.time', side_effect=count(100, 1.6)):
            rest_open._open_rest_drink()
        rest_open.ui_ensure.assert_called_once_with(page_resonance_rest_area, skip_first_screenshot=False)
        rest_open.wait_until_still.assert_called_once()
        self.assertIs(rest_open.ui_current, page_resonance_rest_drink)
        self.assertEqual(
            [c[0][0] for c in rest_open.device.click.call_args_list],
            [assets.REST_AREA_DRINK_ENTRY, assets.REST_AREA_DRINK_ENTRY],
        )

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.interval_timer = {}
        if os.path.exists(m_bar):
            bar_img = load_image(m_bar)
            self.assertFalse(assets.CITY_CHECK.match(bar_img, offset=(30, 30)))
            ui.device.image = bar_img
            self.assertIs(ui.ui_get_current_page(skip_first_screenshot=True), page_resonance_rest_drink)

        live_rest = 'screenshots/resonance/replays/live_rest_check.png'
        if os.path.exists(live_rest):
            rest_img = load_image(live_rest)
            self.assertFalse(assets.CITY_CHECK.match(rest_img, offset=(30, 30)))
            ui.device.image = rest_img
            self.assertIs(ui.ui_get_current_page(skip_first_screenshot=True), page_resonance_rest_area)

    def test_profile_persistence_and_wait_docked(self):
        from module.resonance import assets
        from module.resonance.profile import ResonanceProfile, load_profile, save_profile

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profile.json')
            sample = {'maxLot': 994, 'prestige': {'修格里城': 20}, 'roles': {'星花': {'resonance': 5}}}
            save_profile(sample, path=path)
            self.assertEqual(load_profile(path=path), sample)

        driving = load_image(assets.MAIN_CHECK.file)
        docked = load_image(assets.MAIN_CHECK.file) + load_image(assets.MAIN_VISIT_CITY.file)
        prof = ResonanceProfile.__new__(ResonanceProfile)
        prof.device = Mock()
        prof.device.image = driving
        prof.interval_timer = {}
        frames = iter([driving, docked, docked])
        prof.device.screenshot.side_effect = lambda: setattr(prof.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.6)):
            prof.wait_until_docked(timeout=30)
        self.assertTrue(prof.device.stuck_record_clear.called)

        driving_terminal = load_image(assets.MAIN_TERMINAL.file)
        docked_bright = load_image(assets.MAIN_TERMINAL.file) + load_image(assets.MAIN_VISIT_CITY.file)
        prof2 = ResonanceProfile.__new__(ResonanceProfile)
        prof2.device = Mock()
        prof2.device.image = driving_terminal
        prof2.interval_timer = {}
        frames2 = iter([driving_terminal, docked_bright, docked_bright])
        prof2.device.screenshot.side_effect = lambda: setattr(prof2.device, 'image', next(frames2))
        with patch('module.base.timer.time', side_effect=count(100, 0.6)):
            prof2.wait_until_docked(timeout=30)
        self.assertTrue(prof2.device.stuck_record_clear.called)

    def test_drink_rest_area_soda_last_cup_exits_to_lobby(self):
        """6th soda auto-exiting back to page_resonance_rest_area must count immediately without timeout."""
        from module.resonance import assets
        from module.resonance.fatigue import ResonanceFatigue
        from module.resonance.page import page_resonance_rest_area

        drink_page = load_image(assets.REST_AREA_DRINK_BUY.file)
        again_modal = load_image(assets.REST_AREA_DRINK_AGAIN.file)
        skip_page = load_image(assets.REST_AREA_SKIP.file)
        lobby_page = load_image(assets.REST_AREA_DRINK_ENTRY.file)

        rest = ResonanceFatigue.__new__(ResonanceFatigue)
        rest.device = Mock()
        rest.interval_timer = {}
        rest.ui_ensure = Mock()
        rest.ui_goto_main = Mock()
        rest.device.image = drink_page
        rest.read_rest_drink_fatigue = Mock(return_value=(438, 912))
        frames = iter([drink_page, again_modal, skip_page, lobby_page])
        rest.device.screenshot.side_effect = lambda: setattr(rest.device, 'image', next(frames))

        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            drinks, exhausted, latest = rest.drink_rest_area_soda(max_drinks=6)

        self.assertEqual(drinks, 1)
        self.assertTrue(exhausted)
        self.assertEqual(latest, (438, 912))
        self.assertIs(rest.ui_current, page_resonance_rest_area)
        rest.ui_goto_main.assert_called_once()

    def test_fatigue_confirm_qty_reads_1_over_9_error_frame_and_recovers_slash(self):
        """Replay 03:54 error frame where 1x OCR read '1/9' as '119'; 2x OCR + fallback recover (1, 9)."""
        from pathlib import Path
        from module.resonance import assets
        from module.resonance.fatigue import (
            ResonanceFatigue, parse_fatigue_qty_text, read_fatigue_confirm_qty,
        )

        self.assertEqual(parse_fatigue_qty_text('119', known_max=9), (1, 9))
        self.assertEqual(parse_fatigue_qty_text('10115', known_max=15), (10, 15))
        self.assertIsNone(parse_fatigue_qty_text('119', known_max=19))

        shot = Path(__file__).resolve().parents[1] / 'screenshots' / 'resonance' / 'fatigue_confirm_1_9.png'
        img = load_image(shot)
        self.assertEqual(read_fatigue_confirm_qty(img), (1, 9))

        # Full _adjust_and_confirm_fatigue_item flow on the live error frame (count=9 -> MAX -> OK)
        fat = ResonanceFatigue.__new__(ResonanceFatigue)
        fat.device = Mock()
        fat.device.image = img
        fat.interval_timer = {}
        ok_frame = load_image(assets.FATIGUE_MODAL_CHECK.file)
        step = {'n': 0}

        def click_side(btn):
            step['n'] += 1
            if btn is assets.FATIGUE_CONFIRM_OK:
                fat.device.image = ok_frame

        fat.device.click.side_effect = click_side
        with patch('module.base.timer.time', side_effect=count(100, 0.8)), \
                patch('module.resonance.fatigue.read_fatigue_confirm_qty', side_effect=[(1, 9), (9, 9)]):
            used = fat._adjust_and_confirm_fatigue_item(9, known_max=9)
        self.assertEqual(used, 9)
        self.assertEqual(
            [c[0][0].name for c in fat.device.click.call_args_list],
            ['FATIGUE_CONFIRM_MAX', 'FATIGUE_CONFIRM_OK'],
        )

    def test_fatigue_recovery_counts_overcap_and_reopens_modal_after_item_use(self):
        """Fatigue recovery must account for over-cap values and reopen the modal after the game returns to city."""
        from module.resonance import assets
        from module.resonance.fatigue import ResonanceFatigue
        from module.resonance.page import page_resonance_fatigue

        def run(cur, max_f, needed, items_seq, expected_calls, expected_ensures):
            fat = ResonanceFatigue.__new__(ResonanceFatigue)
            fat.device = Mock()
            fat.interval_timer = {}
            on_page = {'value': False, 'ensures': 0}

            def ensure(page, skip_first_screenshot=True):
                if page is page_resonance_fatigue:
                    on_page['value'] = True
                    on_page['ensures'] += 1
                    return True
                return False

            def page_appear(page, offset=(30, 30), interval=0):
                return page is page_resonance_fatigue and on_page['value']

            def use_item(btn, count, known_max=None):
                on_page['value'] = False  # A confirmed item closes the modal back to page_resonance_main.
                return count

            fat.ui_ensure = Mock(side_effect=ensure)
            fat.ui_page_appear = Mock(side_effect=page_appear)
            fat._use_fatigue_item = Mock(side_effect=use_item)
            with patch('module.resonance.fatigue.parse_fatigue_items', side_effect=list(items_seq)):
                recovered = fat.recover_fatigue(cur, max_f, needed, item_mode='lollipop_gum', use_bento=False)
            self.assertTrue(recovered)
            self.assertEqual(on_page['ensures'], expected_ensures)
            self.assertEqual(fat._use_fatigue_item.call_args_list, expected_calls)

        # 951/912: 180 headroom needs 219 recovery, so three gums close it in one batch.
        items_full = [
            {'key': 'lollipop', 'recover': 60, 'owned': 0},
            {'key': 'gum', 'recover': 100, 'owned': 86},
            {'key': 'cactus', 'recover': 900, 'owned': 0},
        ]
        run(951, 912, 180, [items_full], [call(assets.FATIGUE_GUM, 3, known_max=86)], 1)

        # Only one lollipop: first batch exhausts it; after returning to city the modal reopens and gum finishes.
        items_lolli_left = [
            {'key': 'lollipop', 'recover': 60, 'owned': 1},
            {'key': 'gum', 'recover': 100, 'owned': 86},
            {'key': 'cactus', 'recover': 900, 'owned': 0},
        ]
        items_lolli_empty = [
            dict(item, owned=0) if item['key'] == 'lollipop' else item for item in items_lolli_left
        ]
        run(
            951, 912, 180, [items_lolli_left, items_lolli_empty],
            [call(assets.FATIGUE_LOLLIPOP, 1, known_max=1), call(assets.FATIGUE_GUM, 2, known_max=86)], 2,
        )

    def test_drink_rest_area_soda_six_cups_clears_click_record(self):
        """Drinking all 6 daily sodas must clear click_record after each cup so REST_AREA_DRINK_BUY + SKIP never hits 6+6."""
        import collections
        from module.device.device import Device
        from module.resonance import assets
        from module.resonance.fatigue import ResonanceFatigue

        drink_page = load_image(assets.REST_AREA_DRINK_BUY.file)
        skip_page = load_image(assets.REST_AREA_SKIP.file)

        rest = ResonanceFatigue.__new__(ResonanceFatigue)
        rest.device = Mock()
        rest.device.click_record = collections.deque(
            ['MAP_FATIGUE_PLUS', 'FATIGUE_REST_AREA_ENTRY', 'REST_AREA_DRINK_ENTRY'], maxlen=15,
        )
        rest.device.click_record_check = lambda: Device.click_record_check(rest.device)
        clear_calls = []

        def clear_record():
            clear_calls.append(len(rest.device.click_record))
            Device.click_record_clear(rest.device)

        rest.device.click_record_clear.side_effect = clear_record
        rest.device.click.side_effect = lambda btn: (
            rest.device.click_record.append(str(btn)),
            rest.device.click_record_check(),
        )
        rest.interval_timer = {}
        rest.ui_ensure = Mock()
        rest.ui_goto_main = Mock()
        rest.device.image = drink_page

        # Initial + 6 cups: each cup starts on drink_page (initial before, then BUY->SKIP->next drink_page with -50)
        fatigue_seq = [
            (341, 912),
            (341, 912), (291, 912),
            (291, 912), (241, 912),
            (241, 912), (191, 912),
            (191, 912), (141, 912),
            (141, 912), (91, 912),
            (91, 912), (41, 912),
        ]
        rest.read_rest_drink_fatigue = Mock(side_effect=fatigue_seq)
        frames = []
        for _ in range(6):
            frames.extend([drink_page, skip_page, drink_page])
        r_frames = iter(frames)
        rest.device.screenshot.side_effect = lambda: setattr(rest.device, 'image', next(r_frames))

        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            drinks, exhausted, latest = rest.drink_rest_area_soda(max_drinks=6)

        self.assertEqual(drinks, 6)
        self.assertFalse(exhausted)
        self.assertEqual(latest, (41, 912))
        self.assertEqual(len(clear_calls), 6)
        self.assertEqual(rest.device.stuck_record_clear.call_count, 6)


    def test_rest_area_silver_branch_prompt_and_drinks(self):
        from pathlib import Path
        from module.resonance import assets
        from module.resonance.fatigue import ResonanceFatigue, SILVER_STOCK_OCR

        fixture = Path(__file__).parent / 'fixtures' / 'resonance' / 'rest_area_silver_modal.png'
        modal = load_image(str(fixture))
        lobby = load_image(assets.REST_AREA_DRINK_ENTRY.file)
        skip_page = load_image(assets.REST_AREA_SKIP.file)
        self.assertEqual(modal.shape[:2], (720, 1280))
        for button in (assets.REST_AREA_SILVER_MODAL, assets.REST_AREA_SILVER_CONFIRM, assets.REST_AREA_SILVER_CANCEL):
            self.assertTrue(button.match(modal, offset=(10, 10)), button.name)
        for image in (lobby, skip_page, load_image(assets.REST_AREA_DRINK_BUY.file),
                      load_image(assets.REST_AREA_SKIP_MODAL.file)):
            self.assertFalse(assets.REST_AREA_SILVER_MODAL.match(image, offset=(10, 10)))

        def make(frame_after):
            rest = ResonanceFatigue.__new__(ResonanceFatigue)
            rest.device = Mock()
            rest.interval_timer = {}
            rest.ui_ensure = Mock()
            rest.ui_goto_main = Mock()
            rest.wait_until_still = Mock()
            rest.device.image = lobby
            rest.read_rest_drink_fatigue = Mock(return_value=None)
            clicks = []
            state = {'image': lobby}

            def on_click(button):
                clicks.append(button.name)
                state['image'] = frame_after.get(button.name, state['image'])

            rest.device.click.side_effect = on_click
            rest.device.screenshot.side_effect = lambda: setattr(rest.device, 'image', state['image'])
            return rest, clicks

        flow = {
            'REST_AREA_DRINK_ENTRY': modal,
            'REST_AREA_SILVER_CONFIRM': skip_page,
            'REST_AREA_SILVER_CANCEL': lobby,
            'REST_AREA_SKIP': lobby,
        }

        def timer():
            return patch('module.base.timer.time', side_effect=count(100, 1.0))

        # 1) Option off: the free sodas are used up, so the prompt is cancelled instead of raising GameStuckError.
        rest, clicks = make(flow)
        with timer(), patch('module.resonance.fatigue.mark_silver_branch_exhausted') as mark:
            self.assertFalse(rest._open_rest_drink(False))
        self.assertEqual(clicks, ['REST_AREA_DRINK_ENTRY', 'REST_AREA_SILVER_CANCEL'])
        mark.assert_not_called()

        # 2) Option on but silver branches short: cancel and flag the day as exhausted.
        rest, clicks = make(flow)
        with timer(), patch('module.resonance.fatigue.mark_silver_branch_exhausted') as mark, \
                patch.object(SILVER_STOCK_OCR, 'ocr', return_value='0/1'):
            self.assertFalse(rest._open_rest_drink(True))
        self.assertEqual(clicks, ['REST_AREA_DRINK_ENTRY', 'REST_AREA_SILVER_CANCEL'])
        mark.assert_called_once()

        # 3) Option on with 9/1: pays once and never re-clicks the entry while the cup starts.
        rest, clicks = make(flow)
        with timer(), patch('module.resonance.fatigue.mark_silver_branch_exhausted') as mark:
            self.assertTrue(rest._open_rest_drink(True))
        self.assertEqual(clicks, ['REST_AREA_DRINK_ENTRY', 'REST_AREA_SILVER_CONFIRM'])
        mark.assert_not_called()

        # 4) Full run from 150 fatigue: three silver cups (-50 each), then stops without spending blind.
        rest, clicks = make(flow)
        with timer(), patch('module.resonance.fatigue.mark_silver_branch_exhausted') as mark:
            drinks, exhausted, latest = rest.drink_rest_area_soda(
                max_drinks=6, use_silver=True, start_fatigue=(150, 912))
        self.assertEqual(drinks, 3)
        self.assertTrue(exhausted)
        self.assertEqual(latest, (0, 912))
        self.assertEqual(rest._silver_drinks, 3)
        self.assertEqual(clicks.count('REST_AREA_SILVER_CONFIRM'), 3)
        self.assertEqual(clicks.count('REST_AREA_DRINK_ENTRY'), 3)
        mark.assert_not_called()

        # 5) drink_rest_area_soda with the option off returns cleanly when only the prompt is available.
        rest, clicks = make(flow)
        with timer():
            result = rest.drink_rest_area_soda(max_drinks=6)
        self.assertEqual(result, (0, True, None))
        self.assertEqual(clicks, ['REST_AREA_DRINK_ENTRY', 'REST_AREA_SILVER_CANCEL'])
        rest.ui_goto_main.assert_called_once()

        # 6) Shared ui handling never spends silver branches: a stray prompt is cancelled.
        from module.resonance.resonance_ui import ResonanceUI
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock()
        ui.device.image = modal
        ui.interval_timer = {}
        with timer():
            self.assertTrue(ui.handle_silver_branch_modal())
        self.assertEqual([c[0][0].name for c in ui.device.click.call_args_list], ['REST_AREA_SILVER_CANCEL'])

        # 7) Path B: confirming returns directly to lobby and already consumes the cup.
        lobby_flow = {
            'REST_AREA_DRINK_ENTRY': modal,
            'REST_AREA_SILVER_CONFIRM': lobby,
            'REST_AREA_SILVER_CANCEL': lobby,
        }
        rest, clicks = make(lobby_flow)
        with timer(), patch('module.resonance.fatigue.mark_silver_branch_exhausted') as mark:
            drinks, exhausted, latest = rest.drink_rest_area_soda(
                max_drinks=6, use_silver=True, start_fatigue=(150, 912))
        self.assertEqual(drinks, 3)
        self.assertTrue(exhausted)
        self.assertEqual(latest, (0, 912))
        self.assertEqual(rest._silver_drinks, 3)
        self.assertEqual(clicks.count('REST_AREA_SILVER_CONFIRM'), 3)
        self.assertEqual(clicks.count('REST_AREA_SILVER_CANCEL'), 1)
        self.assertEqual(clicks.count('REST_AREA_DRINK_ENTRY'), 4)
        mark.assert_not_called()

        # 8) Path B with last 1/1 Silver Branch: probe sees 0/1, counts the paid cup, and marks exhausted.
        rest, clicks = make(lobby_flow)
        with timer(), patch('module.resonance.fatigue.mark_silver_branch_exhausted') as mark, \
                patch.object(SILVER_STOCK_OCR, 'ocr', side_effect=['1/1', '0/1']):
            drinks, exhausted, latest = rest.drink_rest_area_soda(
                max_drinks=6, use_silver=True, start_fatigue=(150, 912))
        self.assertEqual(drinks, 1)
        self.assertTrue(exhausted)
        self.assertEqual(latest, (100, 912))
        self.assertEqual(rest._silver_drinks, 1)
        self.assertEqual(clicks.count('REST_AREA_SILVER_CONFIRM'), 1)
        self.assertEqual(clicks.count('REST_AREA_SILVER_CANCEL'), 1)
        mark.assert_called_once()

        # 9) Path A: confirming returns to lobby first, then clicking drink entry opens the drink page.
        drink_page = load_image(assets.REST_AREA_DRINK_BUY.file)
        rest, clicks = make({})
        unlock_state = {'image': lobby, 'unlocked': False, 'fatigue': 150}

        def on_unlock_click(button):
            clicks.append(button.name)
            if button.name == 'REST_AREA_DRINK_ENTRY':
                unlock_state['image'] = drink_page if unlock_state['unlocked'] else modal
            elif button.name == 'REST_AREA_SILVER_CONFIRM':
                unlock_state['unlocked'] = True
                unlock_state['image'] = lobby
            elif button.name == 'REST_AREA_DRINK_BUY':
                unlock_state['unlocked'] = False
                unlock_state['fatigue'] -= 50
                unlock_state['image'] = skip_page
            elif button.name == 'REST_AREA_SKIP':
                unlock_state['image'] = lobby

        rest.device.click.side_effect = on_unlock_click
        rest.device.screenshot.side_effect = lambda: setattr(rest.device, 'image', unlock_state['image'])
        rest.read_rest_drink_fatigue = Mock(side_effect=lambda: (unlock_state['fatigue'], 912))
        with timer(), patch('module.resonance.fatigue.mark_silver_branch_exhausted') as mark:
            drinks, exhausted, latest = rest.drink_rest_area_soda(
                max_drinks=6, use_silver=True, start_fatigue=(150, 912))
        self.assertEqual(drinks, 3)
        self.assertTrue(exhausted)
        self.assertEqual(latest, (0, 912))
        self.assertEqual(rest._silver_drinks, 3)
        self.assertEqual(clicks.count('REST_AREA_SILVER_CONFIRM'), 3)
        self.assertEqual(clicks.count('REST_AREA_DRINK_BUY'), 3)
        self.assertEqual(clicks.count('REST_AREA_SILVER_CANCEL'), 0)
        mark.assert_not_called()

    def test_profile_persists_and_clears_unlock_status_on_prestige_levelup(self):
        from module.resonance.columba import PRESTIGE_CITIES
        from module.resonance.profile import ResonanceProfile, load_profile, update_profile_unlock_status

        with tempfile.TemporaryDirectory() as tmp:
            cache_path = os.path.join(tmp, 'profile.json')
            self.assertTrue(update_profile_unlock_status({'龙井茶': False, '武林丝绸': False}, path=cache_path))
            self.assertFalse(update_profile_unlock_status({'龙井茶': False}, path=cache_path))
            self.assertEqual(load_profile(cache_path)['productUnlockStatus'], {'龙井茶': False, '武林丝绸': False})

            prestige = {c: 1 for c in PRESTIGE_CITIES}
            prof = ResonanceProfile.__new__(ResonanceProfile)
            prof.scan_profile_and_prestige = Mock(return_value={
                'maxLot': 1075,
                'prestige': dict(prestige, 武林源=2),
                'fatigue': (100, 912),
            })
            prof.scan_crew_resonance = Mock(return_value={})
            existing = load_profile(cache_path)
            existing.update(maxLot=1075, prestige=prestige, roles={}, updated_at=0)
            from module.resonance.profile import save_profile
            save_profile(existing, path=cache_path)

            refreshed = prof.ensure_profile(force_refresh=False, cache_path=cache_path)
            self.assertEqual(refreshed['productUnlockStatus'], {})

            update_profile_unlock_status({'明前龙井': True, '龙井茶': False}, path=cache_path)
            prof.scan_profile_and_prestige.return_value['prestige'] = dict(prestige, 武林源=2)
            # Same prestige keeps locked entries across stale expiry
            saved = load_profile(cache_path)
            saved['prestige'] = dict(prestige, 武林源=2)
            saved['updated_at'] = 0
            save_profile(saved, path=cache_path)
            refreshed2 = prof.ensure_profile(force_refresh=False, cache_path=cache_path)
            self.assertEqual(refreshed2['productUnlockStatus'], {'明前龙井': True, '龙井茶': False})

            # force_refresh wipes cached product locks
            refreshed3 = prof.ensure_profile(force_refresh=True, cache_path=cache_path)
            self.assertEqual(refreshed3['productUnlockStatus'], {})
