import os
from pathlib import Path
import tempfile
import unittest
from itertools import count
from unittest.mock import Mock, call, patch

import numpy as np
from PIL import Image

from module.base.utils import load_image
from module.config import server


def _paste_button(canvas, button, dx=0, dy=0):
    x1, y1, x2, y2 = button.area
    canvas[y1 + dy:y2 + dy, x1 + dx:x2 + dx] = load_image(button.file, button.area)


def _blank_with(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for btn in buttons:
        _paste_button(canvas, btn)
    return canvas


def _make_promo_modal(method='flyer', with_full_toast=False):
    from module.resonance import assets
    from module.resonance.island import PROMO_METHOD_TABS

    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[336:384, 400:880] = 28 if with_full_toast else (140, 165, 195)
    for btn in (
        assets.ISLAND_PROMO_MODAL,
        assets.ISLAND_PROMO_MAX,
        assets.ISLAND_PROMO_CONFIRM,
        assets.ISLAND_PROMO_CANCEL,
    ):
        _paste_button(frame, btn)
    x1, y1, x2, y2 = PROMO_METHOD_TABS[method]
    frame[y1:y2, x1:x2] = (248, 248, 248)
    return frame


def _make_char_select(locked_indices=(), lock_idx=0):
    from module.resonance import assets
    from module.resonance.island_volleyball import CHAR_CARD_RECTS

    frame = _blank_with(assets.VB_CHAR_SELECT)
    for idx in range(2):
        x1, y1, x2, y2 = CHAR_CARD_RECTS[idx]
        if idx in locked_indices:
            frame[y1:y2, x1:x2] = (150, 180, 232)
        else:
            frame[y1:y2, x1:x2] = (180, 120, 90)
    if lock_idx is not None:
        tpl = load_image(assets.TEMPLATE_VB_LOCK_CLICK.file)
        lx = 36 + lock_idx * 138
        frame[636:636 + tpl.shape[0], lx:lx + tpl.shape[1]] = tpl
    return frame


def _make_court_with_tile(x1=360, y1=320, x2=480, y2=400):
    from module.resonance import assets

    frame = _blank_with(assets.VB_COURT_EXIT)
    frame[y1:y2, x1:x2] = (80, 195, 240)
    return frame


def _make_timing_bar(fill_end_x):
    from module.resonance import assets

    frame = _blank_with(assets.VB_TIMING_MISS)
    frame[553:568, 280:fill_end_x + 1] = (110, 200, 242)
    return frame


def _make_friend_island(next_enabled=True, with_coin=False, with_monster=False):
    from module.resonance import assets

    frame = _blank_with(
        assets.ISLAND_FRIEND_CHECK,
        assets.ISLAND_FRIEND_CLEAN,
        assets.ISLAND_FRIEND_TAB_VISIT,
        assets.OP_BACK,
    )
    # Bright beach background in toast band so is_garbage_full_toast() stays False
    frame[336:384, 400:880] = (200, 195, 185)
    if next_enabled:
        frame[648:674, 1110:1215] = (210, 155, 180)
    else:
        frame[648:674, 1110:1215] = (182, 184, 190)
    if with_coin:
        frame[490:530, 720:765] = (190, 160, 25)
    if with_monster:
        frame[300:352, 600:645] = (240, 95, 95)
        frame[312:334, 616:622] = (250, 250, 250)
        frame[312:334, 626:632] = (250, 250, 250)
    return frame


def _new_island_task(
    recycle_at_wilderness=False,
    promo_type='promotion',
    promo_method='flyer',
    play_vb=True,
    buy_vb_ball=False,
    collect_own=True,
    collect_income=True,
    friend_fight=True,
    friend_arrest=False,
    friend_clean=True,
):
    from module.resonance.island import ResonanceIsland

    task = ResonanceIsland.__new__(ResonanceIsland)
    task.device = Mock()
    task.device.image = None
    task.config = Mock()
    task.config.config_name = 'island_test'
    # Mock() would answer truthy on its own; the switch is read through
    # cross_get, so give it an explicit return value.
    task.config.cross_get = Mock(return_value=recycle_at_wilderness)
    task.config.ResonanceIsland_PromotionType = promo_type
    task.config.ResonanceIsland_PromotionMethod = promo_method
    task.config.ResonanceIsland_PlayVolleyball = play_vb
    task.config.ResonanceIsland_VolleyballMatchesPerDay = 'auto'
    task.config.ResonanceIsland_BuyVolleyballBall = buy_vb_ball
    task.config.ResonanceIsland_VolleyballBallsPerDay = 1
    task.config.ResonanceIsland_CollectOwnGarbage = collect_own
    task.config.ResonanceIsland_CollectIncome = collect_income
    task.config.ResonanceIsland_FriendFight = friend_fight
    task.config.ResonanceIsland_FriendArrest = friend_arrest
    task.config.ResonanceIsland_FriendClean = friend_clean
    task.interval_timer = {}
    task.ui_ensure = Mock()
    task.ui_goto_main = Mock()
    return task


class TestResonanceIsland(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        state_path = patch('module.resonance.island_volleyball.VOLLEYBALL_STATE_DIR', Path(state_dir.name))
        state_path.start()
        self.addCleanup(state_path.stop)

    def test_island_assets_and_vision_on_real_screenshots(self):
        from module.resonance import assets
        from module.resonance.island import (
            PROMO_TOURIST_OCR, find_sidebar_template, is_promo_method_selected,
            is_promo_park_full_toast, read_beach_income, read_promo_stock, read_promo_tourists,
            ISLAND_CARD_ROI, SIDEBAR_ROI,
        )
        from module.resonance.island_friends import (
            detect_friend_monsters, find_friend_list_clean_row, is_friend_banner_overlay,
            has_friend_clean_cooldown, has_friend_list_clean_icon, has_friend_list_row,
            is_friend_list_row_current, is_friend_next_enabled, is_friend_sort_active,
            is_garbage_full_toast, read_friend_assist_remaining, read_friend_clean_remaining,
            read_friend_monster_count,
        )
        from module.resonance.island_volleyball import (
            detect_grid_blue_marker, detect_timing_bar_x, find_char_lock_button, is_char_card_locked,
            is_timing_bar_resolved, read_volleyball_attempts,
        )

        base = 'screenshots/resonance/replays/'
        files = {
            'main': base + 'MuMu-20261126-003348-355.png',
            'maint': base + 'MuMu-20261126-003413-156.png',
            'garb_full': base + 'MuMu-20261126-003416-334.png',
            'garb_modal': base + 'MuMu-20261126-003420-551.png',
            'garb_empty': base + 'MuMu-20261126-003423-454.png',
            'term_biz': base + 'MuMu-20261126-002220-410.png',
            'hub': base + 'MuMu-20261126-002234-209.png',
            'promo': base + 'MuMu-20261126-002602-366.png',
            'promo_modal': base + 'MuMu-20261126-002605-757.png',
            'promo_res': base + 'MuMu-20261126-002620-351.png',
            'vb_mode': base + 'MuMu-20261126-002639-038.png',
            'vb_sel0': base + 'MuMu-20261126-002751-012.png',
            'vb_sel1': base + 'MuMu-20261126-002757-532.png',
            'vb_grid1': base + 'MuMu-20261126-002717-992.png',
            'vb_grid2': base + 'MuMu-20261126-002720-844.png',
            'vb_bar_early': base + 'MuMu-20261126-002731-720.png',
            'vb_bar_late': base + 'MuMu-20261126-002732-566.png',
            'vb_good': base + 'MuMu-20261126-002715-918.png',
            'beach': base + 'MuMu-20261126-002852-667.png',
            'beach_empty': base + 'MuMu-20261126-002937-746.png',
            'revenue': base + 'MuMu-20261126-002859-769.png',
            'reward': base + 'MuMu-20261126-002904-664.png',
            'flist': base + 'MuMu-20261126-003107-388.png',
            'f_mon1': base + 'MuMu-20261126-003115-765.png',
            'f_mon2': base + 'MuMu-20261126-003123-330.png',
            'f_team': base + 'MuMu-20261126-003126-203.png',
            'f_win': base + 'MuMu-20261126-003217-124.png',
            'f_win_arrest': base + 'MuMu-20261126-122425-490.png',
            'arrest_modal_1': base + 'MuMu-20261126-122430-449.png',
            'arrest_modal_max': base + 'MuMu-20261126-122433-380.png',
            'arrest_anim': base + 'MuMu-20261126-122438-012.png',
            'arrest_result': base + 'MuMu-20261126-122444-696.png',
            'f_clean': base + 'MuMu-20261126-003321-308.png',
            'f_toast': base + 'MuMu-20261126-003332-657.png',
        }
        if not all(os.path.exists(p) for p in files.values()):
            return

        imgs = {k: np.array(Image.open(p).convert('RGB')) for k, p in files.items()}

        # Verify expected button matches & cross-screen uniqueness
        expected_hits = [
            (assets.MAIN_TRAIN_PREP, {'main'}),
            (assets.TRAIN_MAINT_CHECK, {'maint'}),
            (assets.TRAIN_CLEAN_CHECK, {'maint'}),
            (assets.TRAIN_GARBAGE_ENTRY, {'maint'}),
            (assets.GARBAGE_CHECK, {'garb_full', 'garb_empty'}),
            (assets.GARBAGE_CLEAR_ALL, {'garb_full'}),
            (assets.GARBAGE_CONFIRM_MODAL, {'garb_modal'}),
            (assets.GARBAGE_CONFIRM_OK, {'garb_modal'}),
            (assets.ISLAND_ENTRY_TAB, {'term_biz', 'hub'}),
            (assets.ISLAND_HUB_CHECK, {'hub'}),
            (assets.ISLAND_HUB_PROMO, {'hub'}),
            (assets.ISLAND_HUB_VOLLEYBALL, {'hub'}),
            (assets.ISLAND_HUB_ENTER, {'hub'}),
            (assets.ISLAND_PROMO_CHECK, {'promo'}),
            (assets.ISLAND_PROMO_MODAL, {'promo_modal'}),
            (assets.ISLAND_PROMO_MAX, {'promo_modal'}),
            (assets.ISLAND_PROMO_CONFIRM, {'promo_modal'}),
            (assets.ISLAND_PROMO_CANCEL, {'promo_modal'}),
            (assets.ISLAND_PROMO_RESULT, {'promo_res'}),
            (assets.ISLAND_PROMO_GO_REVENUE, {'promo_res'}),
            (assets.VB_MODE_MATCH, {'vb_mode'}),
            (assets.VB_CHAR_SELECT, {'vb_sel0', 'vb_sel1'}),
            (assets.VB_COURT_EXIT, {'vb_grid1', 'vb_grid2'}),
            (assets.VB_TIMING_MISS, {'vb_bar_early', 'vb_bar_late', 'vb_good'}),
            (assets.ISLAND_BEACH_CHECK, {'beach', 'beach_empty', 'flist'}),
            (assets.ISLAND_INCOME_ENTRY, {'beach', 'beach_empty'}),
            (assets.ISLAND_REVENUE_CHECK, {'revenue'}),
            (assets.ISLAND_REVENUE_COLLECT, {'revenue'}),
            (assets.ISLAND_FRIEND_TAB, {'beach', 'beach_empty'}),
            (assets.ISLAND_FRIEND_TAB_VISIT, {'f_mon1', 'f_mon2', 'f_clean'}),
            (assets.ISLAND_FRIEND_LIST, {'flist'}),
            (assets.ISLAND_FRIEND_SORT_CLEAN, {'flist'}),
            (assets.ISLAND_FRIEND_SORT_SEC, {'flist'}),
            (assets.ISLAND_FRIEND_VISIT_0, {'flist'}),
            (assets.ISLAND_FRIEND_CHECK, {'f_mon1', 'f_mon2', 'f_clean', 'f_toast'}),
            (assets.ISLAND_FRIEND_CLEAN, {'f_mon1', 'f_mon2', 'f_clean', 'f_toast'}),
            (assets.ISLAND_FRIEND_NEXT, {'f_mon1', 'f_mon2', 'f_clean', 'f_toast'}),
            (assets.OP_WIN_ARREST, {'f_win_arrest'}),
            (assets.ARREST_MODAL, {'arrest_modal_1', 'arrest_modal_max'}),
            (assets.ARREST_MAX, {'arrest_modal_1', 'arrest_modal_max'}),
            (assets.ARREST_CONFIRM, {'arrest_modal_1', 'arrest_modal_max'}),
            (assets.ARREST_CANCEL, {'arrest_modal_1', 'arrest_modal_max'}),
            (assets.ARREST_ANIM_SKIP, {'arrest_anim'}),
            (assets.ARREST_RESULT, {'arrest_result'}),
        ]
        for btn, owners in expected_hits:
            for key, img in imgs.items():
                matched = btn.match(img, offset=(5, 5))
                self.assertEqual(matched, key in owners, f'{btn.name} on {key}: expected {key in owners}')

        self.assertIsNotNone(find_sidebar_template(imgs['term_biz'], assets.TEMPLATE_TERMINAL_BIZ_TAB, SIDEBAR_ROI))
        self.assertIsNotNone(find_sidebar_template(imgs['term_biz'], assets.TEMPLATE_ISLAND_ENTRY_TAB, ISLAND_CARD_ROI))
        self.assertTrue(assets.TAP_BLANK_EXIT.match(imgs['vb_mode'], offset=(5, 5)))
        self.assertTrue(assets.LOGIN_REWARD.match(imgs['reward'], offset=(30, 140), similarity=0.78))
        self.assertTrue(assets.OP_TEAM.match(imgs['f_team'], offset=(5, 5)))
        for key, img in imgs.items():
            self.assertEqual(assets.OP_WIN.match(img, offset=(5, 5)), key in {'f_win', 'f_win_arrest'}, key)
        sim_full_prisoners = imgs['arrest_result'].copy()
        sim_full_prisoners[685:694, 65:385] = (60, 140, 245)
        self.assertTrue(assets.ARREST_RESULT.match(sim_full_prisoners, offset=(5, 5)))

        # Promotion vision & OCR
        self.assertTrue(is_promo_method_selected(imgs['promo_modal'], 'flyer'))
        self.assertFalse(is_promo_method_selected(imgs['promo_modal'], 'ad_ticket'))
        tourists = read_promo_tourists(imgs['promo'])
        self.assertLess(tourists[0], tourists[1])
        self.assertFalse(is_promo_park_full_toast(imgs['promo']))
        self.assertFalse(is_promo_park_full_toast(imgs['promo_modal']))
        sim_full_bar = imgs['promo'].copy()
        sim_full_bar[47:51, 1126:1264] = 245
        self.assertEqual(PROMO_TOURIST_OCR.ocr(sim_full_bar), '90/360')
        self.assertEqual(read_promo_stock(imgs['promo'], 'flyer'), 500)
        self.assertEqual(read_promo_stock(imgs['promo'], 'ad_ticket'), 2203)
        self.assertGreater(read_beach_income(imgs['beach']), 0)
        self.assertEqual(read_beach_income(imgs['beach_empty']), 0)

        # Volleyball vision & OCR
        self.assertEqual(read_volleyball_attempts(imgs['vb_mode']), (2, 3))
        self.assertFalse(is_char_card_locked(imgs['vb_sel0'], 0))
        self.assertTrue(is_char_card_locked(imgs['vb_sel1'], 0))
        _, cx0 = find_char_lock_button(imgs['vb_sel0'])
        _, cx1 = find_char_lock_button(imgs['vb_sel1'])
        self.assertIsNotNone(cx0)
        self.assertIsNotNone(cx1)
        self.assertLess(cx0, 140)
        self.assertGreater(cx1, 140)
        self.assertIsNotNone(detect_grid_blue_marker(imgs['vb_grid1']))
        self.assertIsNotNone(detect_grid_blue_marker(imgs['vb_grid2']))
        self.assertLess(detect_timing_bar_x(imgs['vb_bar_early']), 350)
        self.assertGreater(detect_timing_bar_x(imgs['vb_bar_late']), 520)
        self.assertFalse(is_timing_bar_resolved(imgs['vb_bar_early']))
        self.assertTrue(is_timing_bar_resolved(imgs['vb_good']))

        # Friends vision & OCR
        self.assertEqual(read_friend_assist_remaining(imgs['f_mon1']), 5)
        self.assertEqual(read_friend_assist_remaining(imgs['f_clean']), 4)
        self.assertEqual(read_friend_clean_remaining(imgs['f_mon1']), 3)
        self.assertEqual(read_friend_monster_count(imgs['f_mon1']), 12)
        self.assertEqual(len(detect_friend_monsters(imgs['f_mon1'])), 5)
        self.assertEqual(len(detect_friend_monsters(imgs['f_mon2'])), 5)
        self.assertEqual(len(detect_friend_monsters(imgs['f_clean'])), 0)
        self.assertEqual(len(detect_friend_monsters(imgs['beach'])), 0)
        self.assertFalse(is_friend_banner_overlay(imgs['f_mon1']))
        self.assertFalse(is_friend_banner_overlay(imgs['f_clean']))
        self.assertFalse(has_friend_clean_cooldown(imgs['f_clean']))
        self.assertFalse(has_friend_clean_cooldown(imgs['f_mon1']))
        self.assertTrue(is_friend_next_enabled(imgs['f_mon1']))
        self.assertFalse(is_garbage_full_toast(imgs['f_clean']))
        self.assertFalse(is_friend_banner_overlay(imgs['f_toast']))
        self.assertTrue(is_garbage_full_toast(imgs['f_toast']))
        self.assertEqual([has_friend_list_clean_icon(imgs['flist'], r) for r in range(4)], [False, False, False, True])
        self.assertFalse(is_friend_sort_active(imgs['flist'], assets.ISLAND_FRIEND_SORT_CLEAN))
        self.assertEqual(find_friend_list_clean_row(imgs['flist']), 3)
        clean_path = base + 'MuMu-20261126-131806-690.png'
        if os.path.exists(clean_path):
            flist_clean = np.array(Image.open(clean_path).convert('RGB'))
            self.assertEqual([has_friend_list_row(flist_clean, r) for r in range(4)], [True, True, True, True])
            self.assertEqual([has_friend_list_clean_icon(flist_clean, r) for r in range(4)], [True, True, True, True])
            self.assertEqual([is_friend_list_row_current(flist_clean, r) for r in range(4)], [True, False, False, False])
            self.assertTrue(is_friend_sort_active(flist_clean, assets.ISLAND_FRIEND_SORT_CLEAN))
            self.assertEqual(find_friend_list_clean_row(flist_clean), 0)
            self.assertEqual(find_friend_list_clean_row(flist_clean, skip_current=True), 1)
        clean_res_path = base + 'MuMu-20261126-133440-910.png'
        if os.path.exists(clean_res_path):
            f_clean_res = np.array(Image.open(clean_res_path).convert('RGB'))
            self.assertTrue(assets.ISLAND_FRIEND_CLEAN_RESULT.match(f_clean_res, offset=(5, 5)))
            self.assertTrue(assets.TAP_BLANK_EXIT.match(f_clean_res, offset=(40, 100), similarity=0.80))
            self.assertLess(assets.TAP_BLANK_EXIT.button[3], 720)
            self.assertFalse(is_garbage_full_toast(f_clean_res))
        cooldown_path = base + 'MuMu-20261126-134711-707.png'
        if os.path.exists(cooldown_path):
            f_cd = np.array(Image.open(cooldown_path).convert('RGB'))
            self.assertTrue(assets.ISLAND_FRIEND_CHECK.match(f_cd, offset=(5, 5)))
            self.assertTrue(has_friend_clean_cooldown(f_cd))
            self.assertTrue(is_friend_banner_overlay(f_cd))
        for key, img in imgs.items():
            self.assertFalse(assets.ISLAND_FRIEND_CLEAN_RESULT.match(img, offset=(5, 5)), key)

    def test_volleyball_timing_physics(self):
        from module.resonance.island_volleyball import should_trigger_timing_hit

        self.assertFalse(should_trigger_timing_hit(None, None, 0.05))
        self.assertFalse(should_trigger_timing_hit(350, 330, 0.08))
        # At 250 px/s, 535 + 250 * 0.12 = 565 -> trigger right before center
        self.assertTrue(should_trigger_timing_hit(535, 515, 0.08))
        self.assertTrue(should_trigger_timing_hit(522, None, 0.0))
        self.assertFalse(should_trigger_timing_hit(602, 585, 0.08))

    def test_page_graph_and_scheduler_registration(self):
        from module.config.config_manual import ManualConfig
        from module.resonance.assets import (
            DAILY_HOME, ISLAND_HUB_ENTER, ISLAND_HUB_PROMO, ISLAND_INCOME_ENTRY, MAIN_TRAIN_PREP, OP_BACK,
            TRAIN_GARBAGE_ENTRY,
        )
        from module.resonance.page import (
            page_main, page_resonance_garbage, page_resonance_island_beach, page_resonance_island_friend,
            page_resonance_island_hub, page_resonance_island_promo, page_resonance_island_revenue,
            page_resonance_train_maint,
        )
        from module.resonance.resonance_ui import ResonanceUI

        self.assertIs(page_main.links[page_resonance_train_maint], MAIN_TRAIN_PREP)
        self.assertIs(page_resonance_train_maint.links[page_resonance_garbage], TRAIN_GARBAGE_ENTRY)
        self.assertIs(page_resonance_garbage.links[page_main], DAILY_HOME)
        self.assertIs(page_resonance_island_hub.links[page_resonance_island_promo], ISLAND_HUB_PROMO)
        self.assertIs(page_resonance_island_hub.links[page_resonance_island_beach], ISLAND_HUB_ENTER)
        self.assertIs(page_resonance_island_promo.links[page_resonance_island_hub], OP_BACK)
        self.assertIs(page_resonance_island_beach.links[page_resonance_island_revenue], ISLAND_INCOME_ENTRY)
        self.assertIs(page_resonance_island_revenue.links[page_resonance_island_beach], OP_BACK)
        self.assertIs(page_resonance_island_friend.links[page_resonance_island_beach], OP_BACK)

        for p in (
            page_resonance_train_maint,
            page_resonance_garbage,
            page_resonance_island_hub,
            page_resonance_island_promo,
            page_resonance_island_beach,
            page_resonance_island_revenue,
            page_resonance_island_friend,
        ):
            self.assertIn(p, ResonanceUI.pages)
        self.assertIn('ResonanceIsland', ManualConfig.SCHEDULER_PRIORITY)

    def test_clean_train_garbage_full_and_empty(self):
        from module.resonance import assets

        garb_full = _blank_with(assets.GARBAGE_CHECK, assets.GARBAGE_CLEAR_ALL)
        garb_modal = _blank_with(assets.GARBAGE_CONFIRM_MODAL, assets.GARBAGE_CONFIRM_OK)
        garb_modal_shifted = _blank_with(assets.GARBAGE_CONFIRM_OK)
        _paste_button(garb_modal_shifted, assets.GARBAGE_CONFIRM_MODAL, dx=-25)
        garb_empty = _blank_with(assets.GARBAGE_CHECK)

        task = _new_island_task()
        task.device.image = garb_full
        frames = iter([garb_full, garb_modal, garb_empty, garb_empty, garb_empty, garb_empty])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            task.clean_train_garbage()

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['GARBAGE_CLEAR_ALL', 'GARBAGE_CONFIRM_OK'])

        # Shifted modal text (shorter coin cost) also confirms cleanly
        task_shift = _new_island_task()
        task_shift.device.image = garb_full
        frames_shift = iter([garb_modal_shifted, garb_empty, garb_empty, garb_empty, garb_empty])
        task_shift.device.screenshot.side_effect = lambda: setattr(task_shift.device, 'image', next(frames_shift))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            task_shift.clean_train_garbage()
        clicked_shift = [getattr(c[0][0], 'name', str(c[0][0])) for c in task_shift.device.click.call_args_list]
        self.assertEqual(clicked_shift, ['GARBAGE_CLEAR_ALL', 'GARBAGE_CONFIRM_OK'])

        # Already empty fast exit without clicks
        task2 = _new_island_task()
        task2.device.image = garb_empty
        frames2 = iter([garb_empty, garb_empty, garb_empty, garb_empty])
        task2.device.screenshot.side_effect = lambda: setattr(task2.device, 'image', next(frames2))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            task2.clean_train_garbage()
        task2.device.click.assert_not_called()

    def test_run_promotion_ad_ticket_max_and_skips(self):
        from module.resonance import assets

        hub = _blank_with(assets.ISLAND_HUB_CHECK, assets.ISLAND_HUB_VOLLEYBALL)
        promo = _blank_with(assets.ISLAND_PROMO_CHECK)
        modal_flyer = _make_promo_modal('flyer')
        modal_ad = _make_promo_modal('ad_ticket')
        result = _blank_with(assets.ISLAND_PROMO_RESULT, assets.ISLAND_PROMO_GO_REVENUE)

        task = _new_island_task(promo_type='theme', promo_method='ad_ticket')
        task.device.image = promo
        frames = iter([modal_flyer, modal_ad, modal_ad, result, promo])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.resonance.island.read_promo_tourists', return_value=(50, 100)), \
             patch('module.resonance.island.read_promo_stock', return_value=120), \
             patch('module.base.timer.time', side_effect=count(100, 3.0)):
            task.run_promotion()

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(
            clicked,
            ['PROMO_CARD_theme', 'PROMO_TAB_ad_ticket', 'ISLAND_PROMO_MAX', 'ISLAND_PROMO_CONFIRM', 'ISLAND_PROMO_RESULT'],
        )

        # Skip when park is full
        task2 = _new_island_task()
        task2.device.image = promo
        with patch('module.resonance.island.read_promo_tourists', return_value=(100, 100)):
            task2.run_promotion()
        task2.device.click.assert_not_called()
        _ = hub

    def test_run_promotion_aborts_on_full_toast_and_confirm_stall(self):
        from module.resonance import assets

        promo = _blank_with(assets.ISLAND_PROMO_CHECK)
        modal_flyer = _make_promo_modal('flyer')
        modal_toast = _make_promo_modal('flyer', with_full_toast=True)

        # Case 1: 游客已满 toast inside modal cancels and exits back to hub
        task1 = _new_island_task(promo_type='promotion', promo_method='flyer')
        task1.device.image = promo
        frames1 = iter([modal_flyer, modal_flyer, modal_toast, promo])
        task1.device.screenshot.side_effect = lambda: setattr(task1.device, 'image', next(frames1))
        with patch('module.resonance.island.read_promo_tourists', return_value=(50, 100)), \
             patch('module.resonance.island.read_promo_stock', return_value=120), \
             patch('module.resonance.island_friends.TOAST_OCR.ocr', return_value='游客已满!'), \
             patch('module.base.timer.time', side_effect=count(100, 3.0)):
            task1.run_promotion()

        clicked1 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task1.device.click.call_args_list]
        self.assertEqual(
            clicked1,
            ['PROMO_CARD_promotion', 'ISLAND_PROMO_MAX', 'ISLAND_PROMO_CONFIRM', 'ISLAND_PROMO_CANCEL'],
        )

        # An unconfirmed submission is cancelled instead of being sent again.
        task2 = _new_island_task(promo_type='promotion', promo_method='flyer')
        task2.device.image = promo
        frames2 = iter([modal_flyer, modal_flyer, modal_flyer, modal_flyer, promo])
        task2.device.screenshot.side_effect = lambda: setattr(task2.device, 'image', next(frames2))
        with patch('module.resonance.island.read_promo_tourists', return_value=(50, 100)), \
             patch('module.resonance.island.read_promo_stock', return_value=120), \
             patch('module.base.timer.time', side_effect=count(100, 3.0)):
            task2.run_promotion()

        clicked2 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task2.device.click.call_args_list]
        self.assertEqual(
            clicked2,
            [
                'PROMO_CARD_promotion',
                'ISLAND_PROMO_MAX',
                'ISLAND_PROMO_CONFIRM',
                'ISLAND_PROMO_CANCEL',
            ],
        )

        # Case 3: entry frame not yet showing full -> post-settle re-check skips before opening modal
        task3 = _new_island_task(promo_type='promotion', promo_method='flyer')
        task3.device.image = promo
        task3.device.screenshot.side_effect = lambda: setattr(task3.device, 'image', promo)
        with patch('module.resonance.island.read_promo_tourists', side_effect=[(50, 100), (100, 100)]), \
             patch('module.resonance.island.read_promo_stock', return_value=120), \
             patch('module.base.timer.time', side_effect=count(100, 3.0)):
            task3.run_promotion()

        task3.device.click.assert_not_called()

    def test_promotion_waits_for_passengers_and_requires_readable_counters(self):
        from module.resonance import assets
        from module.resonance.profit_log import profit_day_key

        task = _new_island_task()
        task.device.image = _blank_with(assets.ISLAND_PROMO_CHECK)
        task.config.cross_get.side_effect = lambda key, default: key in (
            'ResonanceTrade.Scheduler.Enable', 'ResonanceTrade.ResonanceTrade.Passenger',
        )
        checkpoint = {'day': profit_day_key(), 'leg': 1}
        with patch('module.resonance.passenger_state.passenger_state', return_value=checkpoint), \
             patch('module.resonance.island.read_promo_tourists', return_value=None) as read_tourists:
            task.run_promotion()
            task.ui_ensure.assert_not_called()
            read_tourists.assert_not_called()

            checkpoint['leg'] = 2
            task.run_promotion()
            read_tourists.assert_called_once_with(task.device.image)
            task.device.click.assert_not_called()

        with patch('module.resonance.passenger_state.passenger_state', return_value=checkpoint), \
             patch('module.resonance.island.read_promo_tourists', return_value=(50, 100)), \
             patch('module.resonance.island.read_promo_stock', return_value=None):
            task.run_promotion()
        task.device.click.assert_not_called()

    def test_volleyball_full_match_and_interval_restore(self):
        from module.resonance import assets
        from module.resonance.island_volleyball import run_beach_volleyball

        hub = _blank_with(assets.ISLAND_HUB_CHECK, assets.ISLAND_HUB_VOLLEYBALL)
        vb_mode = _blank_with(assets.VB_MODE_MATCH, assets.TAP_BLANK_EXIT)
        sel0 = _make_char_select(locked_indices=(), lock_idx=0)
        sel1 = _make_char_select(locked_indices=(0,), lock_idx=1)
        court = _make_court_with_tile()
        bar1 = _make_timing_bar(360)
        bar2 = _make_timing_bar(535)
        reward = _blank_with(assets.LOGIN_REWARD)

        task = _new_island_task()
        task.device.image = hub
        frames = iter([
            # _open_and_check_volleyball #1 (skip_first=False -> hub -> click VOLLEYBALL -> vb_mode)
            hub,
            vb_mode,
            # _enter_volleyball_match (skip_first=True -> vb_mode -> click VB_MODE_MATCH -> sel0)
            sel0,
            # play_single_volleyball_match: skip_first=True (sel0 -> lock0 -> sel1 -> lock1 -> court -> bar1 -> bar2 -> reward -> vb_mode)
            sel1,
            court,
            bar1,
            bar2,
            reward,
            vb_mode,
            # _open_and_check_volleyball #2 (skip_first=False -> vb_mode reads 0/3)
            vb_mode,
            # _close_volleyball_mode_select (skip_first=False -> vb_mode -> TAP_BLANK_EXIT -> hub)
            vb_mode,
            hub,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.resonance.island_volleyball.read_volleyball_attempts', side_effect=[(1, 3), (0, 3)]), \
             patch('module.base.timer.time', side_effect=count(100, 1.0)), \
             patch('module.resonance.island_volleyball.time',
                   Mock(monotonic=Mock(side_effect=[10.0, 10.7, 10.8, 10.9]))):
            run_beach_volleyball(task)

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(
            clicked,
            [
                'ISLAND_HUB_VOLLEYBALL',
                'VB_MODE_MATCH',
                'TEMPLATE_VB_LOCK_CLICK',
                'TEMPLATE_VB_LOCK_CLICK',
                'VB_GRID_TILE',
                'VB_TIMING_HIT',
                'LOGIN_REWARD',
                'TAP_BLANK_EXIT',
            ],
        )
        self.assertEqual(task.device.screenshot_interval_set.call_args_list, [call(0.03), call()])

    def test_close_volleyball_mode_select_taps_blank_when_hint_template_misses(self):
        from module.resonance import assets
        from module.resonance.island_volleyball import _close_volleyball_mode_select

        vb_mode = _blank_with(assets.VB_MODE_MATCH)
        hub = _blank_with(assets.ISLAND_HUB_CHECK)
        task = _new_island_task()
        task.device.image = vb_mode
        frames = iter([vb_mode, vb_mode, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            _close_volleyball_mode_select(task)

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['VB_MODE_EXIT_TAP'])

    def test_friend_island_check_matches_new_hud_screenshot(self):
        from module.resonance import assets
        from module.resonance.island_friends import (
            read_friend_assist_remaining, read_friend_clean_remaining,
        )

        path = 'screenshots/resonance/friend_island_20261219.png'
        if not os.path.exists(path):
            return
        frame = np.array(Image.open(path).convert('RGB'))
        self.assertTrue(assets.ISLAND_FRIEND_CHECK.match(frame, offset=(5, 5)))
        self.assertEqual(read_friend_assist_remaining(frame), 5)
        self.assertEqual(read_friend_clean_remaining(frame), 3)
        self.assertTrue(assets.ISLAND_FRIEND_CLEAN.match(frame, offset=(5, 5)))
        self.assertTrue(assets.ISLAND_FRIEND_NEXT.match(frame, offset=(5, 5)))

    def test_collect_daily_income_and_zero_skip(self):
        from module.resonance import assets

        beach = _blank_with(assets.ISLAND_BEACH_CHECK)
        revenue = _blank_with(assets.ISLAND_REVENUE_CHECK, assets.ISLAND_REVENUE_COLLECT)
        reward = _blank_with(assets.LOGIN_REWARD)

        task = _new_island_task()
        task.device.image = beach
        frames = iter([revenue, reward, revenue])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.resonance.island.read_beach_income', return_value=5536973), \
             patch('module.base.timer.time', side_effect=count(100, 2.0)):
            task.collect_daily_income()

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['ISLAND_REVENUE_COLLECT', 'LOGIN_REWARD'])

        task2 = _new_island_task()
        task2.device.image = beach
        with patch('module.resonance.island.read_beach_income', return_value=0):
            task2.collect_daily_income()
        task2.device.click.assert_not_called()

    def test_friend_fight_and_clean_abort_on_full_toast(self):
        from module.resonance import assets
        from module.resonance.island_friends import run_island_friends

        beach = _blank_with(assets.ISLAND_BEACH_CHECK, assets.ISLAND_FRIEND_TAB)
        flist = _blank_with(
            assets.ISLAND_FRIEND_LIST,
            assets.ISLAND_FRIEND_SORT_SEC,
            assets.ISLAND_FRIEND_SORT_CLEAN,
            assets.ISLAND_FRIEND_VISIT_0,
        )
        flist_clean = flist.copy()
        flist_clean[214:230, 434:456] = 250
        f_mon = _make_friend_island(next_enabled=True, with_monster=True)
        op_team = _blank_with(assets.OP_TEAM, assets.OP_TEAM_START)
        op_win = _blank_with(assets.OP_WIN, assets.OP_NEXT)
        f_coin = _make_friend_island(next_enabled=False, with_coin=True)
        toast = _blank_with(assets.ISLAND_FRIEND_CHECK, assets.OP_BACK)
        toast[336:384, 400:880] = 30

        task = _new_island_task()
        task.device.image = beach
        frames = iter([
            # Fight phase _open_friend_and_visit_first (skip_first=False): beach -> tab -> flist -> sort -> flist -> visit -> f_mon
            beach,
            flist,
            flist,
            f_mon,
            # Click monster -> OP_TEAM -> win -> back at f_mon (assists now 0/5!)
            op_team,
            op_win,
            f_mon,
            # Clean phase _open_friend_and_visit_first (skip_first=False): f_mon -> tab_visit -> flist_clean -> sort -> flist_clean -> visit -> f_coin
            f_mon,
            flist_clean,
            flist_clean,
            f_coin,
            # Clean clicks -> garbage-full toast
            toast,
            # _exit_friend_island (skip_first=True -> toast -> click OP_BACK -> beach)
            beach,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.resonance.island_friends.read_friend_assist_remaining', side_effect=[5, 0, 0]), \
             patch('module.resonance.island_friends.read_friend_clean_remaining', return_value=3), \
             patch('module.resonance.island_friends.TOAST_OCR.ocr', return_value='火车垃圾箱的垃圾块暂存区没有空间'), \
             patch('module.base.timer.time', side_effect=count(100, 1.5)):
            run_island_friends(task, fight=True, clean=True)

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(
            clicked,
            [
                'ISLAND_FRIEND_TAB',
                'ISLAND_FRIEND_SORT_SEC',
                'ISLAND_FRIEND_VISIT_0',
                'FRIEND_MONSTER',
                'OP_TEAM_START',
                'OP_NEXT',
                'ISLAND_FRIEND_TAB_VISIT',
                'ISLAND_FRIEND_SORT_CLEAN',
                'ISLAND_FRIEND_VISIT_0',
                'ISLAND_FRIEND_CLEAN',
                'OP_BACK',
            ],
        )

    def test_friend_clean_uses_broom_icon_and_skips_empty(self):
        from module.resonance import assets
        from module.resonance.island_friends import run_island_friends

        beach = _blank_with(assets.ISLAND_BEACH_CHECK, assets.ISLAND_FRIEND_TAB)
        flist_no_broom = _blank_with(assets.ISLAND_FRIEND_LIST, assets.ISLAND_FRIEND_SORT_CLEAN)
        flist_no_broom[210:276, 470:548] = (235, 160, 180)

        # Case 1: sorted by 清扫 with 0 broom icons -> close drawer without visiting anyone
        task1 = _new_island_task()
        task1.device.image = beach
        frames1 = iter([beach, flist_no_broom, flist_no_broom, beach])
        task1.device.screenshot.side_effect = lambda: setattr(task1.device, 'image', next(frames1))
        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            run_island_friends(task1, fight=False, clean=True)
        clicked1 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task1.device.click.call_args_list]
        self.assertEqual(clicked1, ['ISLAND_FRIEND_TAB', 'ISLAND_FRIEND_SORT_CLEAN', 'FRIEND_DRAWER_CLOSE'])

        # Case 2: active 清扫 chevron + Row 0 current pink without broom -> clicks Row 1 directly, then exits on empty
        flist_row1 = _blank_with(assets.ISLAND_FRIEND_LIST)
        flist_row1[154:169, 298:328] = (230, 160, 180)   # active 清扫 chevron
        flist_row1[207:237, 300:360] = (220, 170, 195)   # Row 0 pink current (no broom)
        flist_row1[210:276, 470:548] = (235, 160, 180)   # Row 0 visit triangle
        flist_row1[331:361, 300:360] = (120, 185, 240)   # Row 1 blue other
        flist_row1[334:400, 470:548] = (235, 160, 180)   # Row 1 visit triangle
        flist_row1[336:354, 434:456] = 250               # Row 1 white broom icon
        flist_active_empty = _blank_with(assets.ISLAND_FRIEND_LIST)
        flist_active_empty[154:169, 298:328] = (230, 160, 180)

        f_coin = _make_friend_island(next_enabled=True, with_coin=True)
        clean_res = _blank_with(assets.ISLAND_FRIEND_CLEAN_RESULT)
        f_done = _make_friend_island(next_enabled=False, with_coin=False)
        task2 = _new_island_task()
        task2.device.image = beach
        frames2 = iter([beach, flist_row1, f_coin, clean_res, f_done, beach])
        task2.device.screenshot.side_effect = lambda: setattr(task2.device, 'image', next(frames2))
        with patch('module.resonance.island_friends.read_friend_clean_remaining', side_effect=[3, 2, 0]), \
             patch('module.base.timer.time', side_effect=count(100, 1.5)):
            run_island_friends(task2, fight=False, clean=True)
        clicked2 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task2.device.click.call_args_list]
        self.assertEqual(
            clicked2,
            [
                'ISLAND_FRIEND_TAB',
                'ISLAND_FRIEND_VISIT_1',
                'ISLAND_FRIEND_CLEAN',
                'ISLAND_FRIEND_CLEAN_RESULT',
                'OP_BACK',
            ],
        )

        # Case 3: steps via 下一位 onto a cooldown friend without re-opening the drawer, then exits when 下一位 grays out
        f_coin_cd = f_coin.copy()
        f_coin_cd[68:84, 1035:1075] = (235, 130, 155)
        f_coin_cd_last = _make_friend_island(next_enabled=False, with_coin=True)
        f_coin_cd_last[68:84, 1035:1075] = (235, 130, 155)
        flist_2clean = _blank_with(assets.ISLAND_FRIEND_LIST)
        flist_2clean[154:169, 298:328] = (230, 160, 180)
        flist_2clean[210:276, 470:548] = (235, 160, 180)
        flist_2clean[214:230, 434:456] = 250

        task3 = _new_island_task()
        task3.device.image = beach
        frames3 = iter([
            beach, flist_2clean, f_coin, clean_res, f_coin_cd,
            f_coin_cd_last, beach,
        ])
        task3.device.screenshot.side_effect = lambda: setattr(task3.device, 'image', next(frames3))
        with patch('module.resonance.island_friends.read_friend_clean_remaining', side_effect=[3, 2]), \
             patch('module.base.timer.time', side_effect=count(100, 1.5)):
            run_island_friends(task3, fight=False, clean=True)
        clicked3 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task3.device.click.call_args_list]
        self.assertEqual(
            clicked3,
            [
                'ISLAND_FRIEND_TAB',
                'ISLAND_FRIEND_VISIT_0',
                'ISLAND_FRIEND_CLEAN',
                'ISLAND_FRIEND_CLEAN_RESULT',
                'ISLAND_FRIEND_NEXT',
                'OP_BACK',
            ],
        )

    def test_friend_clean_requires_confirmation(self):
        from module.resonance.island_friends import (
            _clean_current_friend, has_friend_clean_cooldown,
            is_friend_next_enabled, read_friend_clean_remaining,
        )

        f_coin = _make_friend_island(with_coin=True)
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                            'screenshots', 'resonance', 'island_cleanup_skipped_20261128.png')
        if os.path.exists(path):
            original = np.array(Image.open(path).convert('RGB'))
            self.assertEqual(read_friend_clean_remaining(original), 3)
            self.assertFalse(has_friend_clean_cooldown(original))
            self.assertTrue(is_friend_next_enabled(original))
            cases = [(original, 3, 'none')]
        else:
            cases = []
        cases += [(f_coin, 3, 'none'), (f_coin, 2, 'cleaned')]
        for image, remaining, expected in cases:
            task = _new_island_task()
            task.device.image = image
            task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', image)
            with patch('module.resonance.island_friends.read_friend_clean_remaining',
                       side_effect=[3, remaining]), \
                 patch('module.base.timer.time', side_effect=count(100, 1.5)):
                self.assertEqual(_clean_current_friend(task), expected)
            self.assertEqual([c[0][0].name for c in task.device.click.call_args_list], ['ISLAND_FRIEND_CLEAN'])

        # 0/3 even WITH floating gold coin pin must skip cleanly without clicking ISLAND_FRIEND_CLEAN
        task_zero_coin = _new_island_task()
        task_zero_coin.device.image = f_coin
        with patch('module.resonance.island_friends.read_friend_clean_remaining', return_value=0), \
             patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertEqual(_clean_current_friend(task_zero_coin), 'no_quota')
        task_zero_coin.device.click.assert_not_called()

    def test_friend_clean_fail_overlay_dismisses_and_returns_failed(self):
        from module.resonance import assets
        from module.resonance.island_friends import _clean_current_friend

        friend = _blank_with(assets.ISLAND_FRIEND_CHECK, assets.ISLAND_FRIEND_CLEAN)
        fail = _blank_with(assets.ISLAND_FRIEND_CLEAN_FAIL)
        task = _new_island_task()
        task.device.image = friend
        frames = iter([fail, fail, fail, friend])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.resonance.island_friends.read_friend_clean_remaining', return_value=1), \
             patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertEqual(_clean_current_friend(task), 'failed')
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['ISLAND_FRIEND_CLEAN', 'FRIEND_CLEAN_FAIL_BLANK'])

    def test_friend_clean_fail_template_matches_overlay_screenshot(self):
        from module.resonance import assets

        path = 'screenshots/resonance/friend_clean_fail_20261219.png'
        if not os.path.exists(path):
            return
        frame = np.array(Image.open(path).convert('RGB'))
        self.assertTrue(assets.ISLAND_FRIEND_CLEAN_FAIL.match(frame, offset=(5, 5)))
        self.assertFalse(assets.ISLAND_FRIEND_CHECK.match(frame, offset=(5, 5)))

    def test_friend_clean_unknown_moves_to_later_candidate(self):
        from module.resonance.island_friends import _run_friend_clean_phase

        task = _new_island_task()
        task.device.image = _make_friend_island()
        with patch('module.resonance.island_friends._open_friend_and_visit_first',
                   return_value=True) as m_open, \
             patch('module.resonance.island_friends._clean_current_friend',
                   side_effect=['none', 'cleaned']), \
             patch('module.resonance.island_friends.read_friend_clean_remaining',
                   return_value=0), \
             patch('module.resonance.island_friends._advance_next_friend',
                   side_effect=[True, False]) as m_next:
            self.assertEqual(_run_friend_clean_phase(task), 1)
        m_open.assert_called_once()
        self.assertEqual(m_next.call_count, 2)

        # 5 consecutive 0/3 ('no_quota') friends must still advance past all 5 to clean the 6th
        task_skip = _new_island_task()
        task_skip.device.image = _make_friend_island()
        with patch('module.resonance.island_friends._open_friend_and_visit_first', return_value=True), \
             patch('module.resonance.island_friends._clean_current_friend',
                   side_effect=['no_quota'] * 5 + ['cleaned']) as m_clean_skip, \
             patch('module.resonance.island_friends.read_friend_clean_remaining', return_value=0), \
             patch('module.resonance.island_friends._advance_next_friend',
                   side_effect=[True] * 5 + [False]) as m_next_skip:
            self.assertEqual(_run_friend_clean_phase(task_skip), 1)
        self.assertEqual(m_clean_skip.call_count, 6)
        self.assertEqual(m_next_skip.call_count, 6)

    def test_friend_clean_steps_past_cooldowns_and_stops_after_empty_streak(self):
        from module.resonance.island_friends import _run_friend_clean_phase

        # A: 5 cooldown/no_quota friends + 2 cleaned friends + 3 empty ('none') friends stops early without a 10th advance.
        task = _new_island_task()
        task.device.image = _make_friend_island(with_coin=False)
        outcomes = ['cooldown'] * 3 + ['no_quota'] * 2 + ['cleaned'] * 2 + ['none'] * 3
        with patch('module.resonance.island_friends._open_friend_and_visit_first', return_value=True), \
             patch('module.resonance.island_friends._clean_current_friend', side_effect=outcomes) as m_clean, \
             patch('module.resonance.island_friends.read_friend_clean_remaining', return_value=0), \
             patch('module.resonance.island_friends._advance_next_friend', return_value=True) as m_next:
            self.assertEqual(_run_friend_clean_phase(task), 2)
        self.assertEqual(m_clean.call_count, 10)
        self.assertEqual(m_next.call_count, 9)

        # B: A friend with remaining > 0 after 1st clean (no cooldown) is cleaned twice before advancing once.
        f_coin = _make_friend_island(with_coin=True)
        plain = _make_friend_island(with_coin=False)
        task_multi = _new_island_task()
        task_multi.device.image = f_coin
        images = iter([f_coin, plain])

        def clean_twice(*args, **kwargs):
            task_multi.device.image = next(images)
            return 'cleaned'

        with patch('module.resonance.island_friends._open_friend_and_visit_first', return_value=True), \
             patch('module.resonance.island_friends._clean_current_friend', side_effect=clean_twice) as m_multi, \
             patch('module.resonance.island_friends.read_friend_clean_remaining', side_effect=[1, 0]), \
             patch('module.resonance.island_friends._advance_next_friend', return_value=False) as m_next_multi:
            self.assertEqual(_run_friend_clean_phase(task_multi), 2)
        self.assertEqual(m_multi.call_count, 2)
        m_next_multi.assert_called_once_with(task_multi)

    @patch('module.base.timer.time', return_value=100)
    def test_friend_loading_after_victory_has_separate_deadline(self, clock):
        from module.exception import GameStuckError
        from module.resonance import assets
        from module.resonance.island_friends import _wait_friend_battle

        loading = _blank_with()
        loading[212:271, 606:675] = load_image(Path(__file__).parent / 'fixtures/resonance/island_loading_89.png')
        for delay in (70, 91):
            task = _new_island_task()
            task.device.image = _blank_with(assets.OP_WIN, assets.OP_NEXT)
            frames = iter([(1, loading), (delay, loading), (1, _make_friend_island(next_enabled=True))])

            def screenshot():
                elapsed, task.device.image = next(frames)
                clock.return_value += elapsed

            task.device.screenshot.side_effect = screenshot
            if delay < 90:
                self.assertTrue(_wait_friend_battle(task))
            else:
                with self.assertRaisesRegex(GameStuckError, '加载超过'):
                    _wait_friend_battle(task)
            self.assertGreaterEqual(task.device.stuck_record_clear.call_count, 2)
            self.assertEqual([c[0][0].name for c in task.device.click.call_args_list], ['OP_NEXT'])

    def test_friend_fight_arrest_flow_and_fallbacks(self):
        from module.resonance import assets
        from module.resonance.island_friends import _wait_friend_battle

        op_team = _blank_with(assets.OP_TEAM, assets.OP_TEAM_START)
        op_win = _blank_with(assets.OP_WIN, assets.OP_NEXT)
        op_win_arrest = _blank_with(assets.OP_WIN, assets.OP_NEXT, assets.OP_WIN_ARREST)
        modal = _blank_with(
            assets.ARREST_MODAL,
            assets.ARREST_MAX,
            assets.ARREST_CONFIRM,
            assets.ARREST_CANCEL,
            assets.TAP_BLANK_EXIT,
        )
        anim = _blank_with(assets.ARREST_ANIM_SKIP)
        result = _blank_with(assets.ARREST_RESULT)
        blank_exit_only = _blank_with(assets.TAP_BLANK_EXIT)
        friend = _make_friend_island(next_enabled=True)

        # Case 1: Happy path closes ARREST_RESULT directly back to friend island without clicking OP_NEXT
        task1 = _new_island_task(friend_arrest=True)
        task1.device.image = op_team
        frames1 = iter([op_win_arrest, modal, modal, anim, result, friend])
        task1.device.screenshot.side_effect = lambda: setattr(task1.device, 'image', next(frames1))
        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            _wait_friend_battle(task1, arrest=True)
        clicked1 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task1.device.click.call_args_list]
        self.assertEqual(
            clicked1,
            ['OP_TEAM_START', 'OP_WIN_ARREST', 'ARREST_MAX', 'ARREST_CONFIRM', 'ARREST_ANIM_SKIP', 'ARREST_RESULT'],
        )

        # Case 2: Non-capturable monster (OP_WIN without OP_WIN_ARREST) settles and clicks OP_NEXT
        task2 = _new_island_task(friend_arrest=True)
        task2.device.image = op_team
        frames2 = iter([op_win, op_win, friend])
        task2.device.screenshot.side_effect = lambda: setattr(task2.device, 'image', next(frames2))
        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            _wait_friend_battle(task2, arrest=True)
        clicked2 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task2.device.click.call_args_list]
        self.assertEqual(clicked2, ['OP_TEAM_START', 'OP_NEXT'])

        # Case 3: Confirm stall cancels modal back to victory screen, then exits via OP_NEXT once
        task3 = _new_island_task(friend_arrest=True)
        task3.device.image = op_team
        frames3 = iter([op_win_arrest, modal, modal, modal, modal, op_win_arrest, friend])
        task3.device.screenshot.side_effect = lambda: setattr(task3.device, 'image', next(frames3))
        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            _wait_friend_battle(task3, arrest=True)
        clicked3 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task3.device.click.call_args_list]
        self.assertEqual(
            clicked3,
            [
                'OP_TEAM_START',
                'OP_WIN_ARREST',
                'ARREST_MAX',
                'ARREST_CONFIRM',
                'ARREST_CONFIRM',
                'ARREST_CANCEL',
                'OP_NEXT',
            ],
        )

        # Case 4: Variant 0-caught result screen closes cleanly via TAP_BLANK_EXIT fallback
        task4 = _new_island_task(friend_arrest=True)
        task4.device.image = op_team
        frames4 = iter([op_win_arrest, modal, modal, blank_exit_only, friend])
        task4.device.screenshot.side_effect = lambda: setattr(task4.device, 'image', next(frames4))
        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            _wait_friend_battle(task4, arrest=True)
        clicked4 = [getattr(c[0][0], 'name', str(c[0][0])) for c in task4.device.click.call_args_list]
        self.assertEqual(
            clicked4,
            ['OP_TEAM_START', 'OP_WIN_ARREST', 'ARREST_MAX', 'ARREST_CONFIRM', 'TAP_BLANK_EXIT'],
        )

    def test_friend_fight_keeps_visiting_after_three_monsterless_friends(self):
        from module.resonance.island_friends import _run_friend_fight_phase

        ui = _new_island_task()
        ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch('module.resonance.island_friends._open_friend_and_visit_first', return_value=True), \
             patch('module.resonance.island_friends.read_friend_assist_remaining', return_value=5), \
             patch('module.resonance.island_friends._clear_monsters_on_friend',
                   side_effect=[5, 5, 5, 4, 0]) as m_clear, \
             patch('module.resonance.island_friends._advance_next_friend', return_value=True) as m_next:
            _run_friend_fight_phase(ui)
        self.assertEqual(m_clear.call_count, 5)
        self.assertEqual(m_next.call_count, 4)

        ui2 = _new_island_task()
        ui2.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch('module.resonance.island_friends._open_friend_and_visit_first', return_value=True), \
             patch('module.resonance.island_friends.read_friend_assist_remaining', return_value=5), \
             patch('module.resonance.island_friends._clear_monsters_on_friend', return_value=5) as m_clear2, \
             patch('module.resonance.island_friends._advance_next_friend', side_effect=[True, False]) as m_next2:
            _run_friend_fight_phase(ui2)
        self.assertEqual(m_clear2.call_count, 2)
        self.assertEqual(m_next2.call_count, 2)

    def test_volleyball_grid_blue_marker_under_character_occlusion(self):
        from module.resonance.island_volleyball import detect_grid_blue_marker

        cases = (
            ('vb_grid_blue_20261220.png', (800, 355)),
            ('vb_grid_blue_20261220_172459.png', (555, 517)),
            ('vb_grid_blue_20261220_172526.png', (770, 250)),
            ('vb_grid_blue_20261220_172541.png', (800, 355)),
            ('vb_grid_blue_20261220_172619.png', (805, 355)),
            ('vb_grid_blue_20261220_173406.png', (848, 517)),
            ('vb_grid_blue_20261220_173420.png', (770, 246)),
            ('vb_grid_blue_20261220_173457.png', (768, 247)),
            ('vb_grid_blue_20261220_173514.png', (556, 349)),
            ('vb_grid_blue_20261220_173530.png', (770, 250)),
            ('vb_grid_blue_20261220_174211.png', (770, 250)),
            ('vb_grid_blue_20261220_174240.png', (800, 355)),
            ('vb_grid_blue_20261220_174307.png', (587, 249)),
        )
        for name, expected in cases:
            path = 'dev_tools/fixtures/resonance/' + name
            if not os.path.exists(path):
                continue
            with self.subTest(name=name):
                frame = np.array(Image.open(path).convert('RGB'))
                from module.resonance import assets
                self.assertTrue(assets.VB_COURT_EXIT.match(frame, offset=(5, 5)))
                pos = detect_grid_blue_marker(frame)
                self.assertIsNotNone(pos)
                self.assertLessEqual(abs(pos[0] - expected[0]), 15)
                self.assertLessEqual(abs(pos[1] - expected[1]), 15)

    def test_volleyball_zoom_pan_blue_tile_and_training_end(self):
        from module.resonance import assets
        from module.resonance.island_volleyball import (
            _click_char_select, detect_grid_blue_marker, play_single_volleyball_match,
        )

        # 1) Distractors alone (ocean, ▼ arrow, thin net pole, umbrella, hint pill) -> None
        base_noise = np.full((720, 1280, 3), 180, dtype=np.uint8)
        base_noise[0:215, :] = (20, 160, 235)          # Ocean top band
        base_noise[290:325, 420:450] = (50, 175, 240)  # Small overhead ▼ arrow
        base_noise[240:420, 628:644] = (50, 175, 240)  # Thin vertical net pole
        base_noise[225:275, 920:1080] = (80, 200, 245) # Top-right beach umbrella
        base_noise[650:695, 900:1240] = (90, 185, 240) # Bottom-right hint pill
        self.assertIsNone(detect_grid_blue_marker(base_noise))

        # 2) Zoomed/shifted hollow tiles past x=635, above y=310, or near bottom edge
        for x1, y1, x2, y2 in ((700, 350, 880, 440), (260, 615, 460, 700), (300, 235, 460, 305)):
            frame = base_noise.copy()
            frame[y1:y2, x1:x2] = (80, 195, 240)
            frame[y1 + 14:y2 - 14, x1 + 22:x2 - 22] = (180, 180, 180)
            pos = detect_grid_blue_marker(frame)
            self.assertIsNotNone(pos, f'missed shifted/zoomed tile {(x1, y1, x2, y2)}')
            self.assertLess(abs(pos[0] - (x1 + x2) // 2), 15)
            self.assertLess(abs(pos[1] - (y1 + y2) // 2), 15)

        # 3) _click_char_select stays idle once both cards are locked
        both_locked = _make_char_select(locked_indices=(0, 1), lock_idx=None)
        idle_task = _new_island_task()
        idle_task.device.image = both_locked
        _click_char_select(idle_task, Mock(reached=Mock(return_value=True)))
        idle_task.device.click.assert_not_called()

        # 4) Settle the match and wait for the island menu even if Back appears first.
        sel0 = _make_char_select(locked_indices=(), lock_idx=0)
        sel1 = _make_char_select(locked_indices=(0,), lock_idx=1)
        court = _make_court_with_tile(x1=710, y1=240, x2=890, y2=330)
        training_end = _blank_with(assets.VB_TRAINING_END)
        transitioning = _blank_with(assets.OP_BACK)
        vb_mode = _blank_with(assets.VB_MODE_MATCH)

        end_task = _new_island_task(play_vb=True)
        end_task.device.image = sel0
        frames = iter([sel1, court, training_end, transitioning, vb_mode])
        end_task.device.screenshot.side_effect = lambda: setattr(end_task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertTrue(play_single_volleyball_match(end_task))
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in end_task.device.click.call_args_list]
        self.assertEqual(clicked, ['TEMPLATE_VB_LOCK_CLICK', 'TEMPLATE_VB_LOCK_CLICK', 'VB_GRID_TILE', 'VB_TRAINING_END'])

    def test_island_run_orchestration(self):
        from module.resonance.page import page_resonance_island_beach

        task = _new_island_task(
            recycle_at_wilderness=False,
            promo_type='celebrity',
            promo_method='flyer',
            play_vb=True,
            collect_income=True,
            friend_fight=True,
            friend_arrest=True,
            friend_clean=False,
        )
        task.clean_train_garbage = Mock()
        task.goto_island_hub = Mock()
        task.run_promotion = Mock()
        task.collect_daily_income = Mock()
        task.collect_own_island_garbage = Mock()
        mark_cleaned = Mock()

        with patch('module.resonance.island.load_garbage_clean_record',
                   return_value=(Mock(return_value=False), mark_cleaned)), \
             patch('module.resonance.island.run_beach_volleyball') as m_vb, \
             patch('module.resonance.island.run_island_friends') as m_fr:
            task.run()

        task.clean_train_garbage.assert_called_once()
        mark_cleaned.assert_called_once_with('island_test')
        task.goto_island_hub.assert_called_once()
        task.run_promotion.assert_called_once()
        m_vb.assert_called_once_with(task)
        task.ui_ensure.assert_called_once_with(page_resonance_island_beach, skip_first_screenshot=False)
        task.collect_own_island_garbage.assert_called_once_with()
        task.collect_daily_income.assert_called_once()
        m_fr.assert_called_once_with(task, fight=True, clean=False, arrest=True)
        task.ui_goto_main.assert_not_called()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_island_buys_volleyball_balls_before_playing_configured_matches(self):
        task = _new_island_task(
            promo_type='none', play_vb=True, buy_vb_ball=True,
            collect_income=False, friend_fight=False, friend_clean=False,
        )
        task.clean_train_garbage_once = Mock()
        task.goto_island_hub = Mock()
        task.config.ResonanceIsland_VolleyballBallsPerDay = 3
        task.config.ResonanceIsland_VolleyballMatchesPerDay = 5
        calls = []

        with patch('module.resonance.island.run_island_exchange_ball_purchase',
                   side_effect=lambda ui, daily_limit: calls.append(('buy', daily_limit))), \
             patch('module.resonance.island.run_beach_volleyball',
                   side_effect=lambda ui, daily_limit, use_stock: calls.append(('vb', daily_limit, use_stock))):
            task.run()

        self.assertEqual(calls, [('buy', 3), ('vb', 5, True)])
        task.clean_train_garbage_once.assert_called_once()
        task.goto_island_hub.assert_called_once()
        task.ui_goto_main.assert_not_called()

    def test_island_reads_recycle_switch_through_cross_get(self):
        from module.resonance.island import RECYCLE_AT_WILDERNESS

        task = _new_island_task(recycle_at_wilderness=False)
        self.assertFalse(task.is_recycle_at_wilderness())
        task.config.cross_get.assert_called_once_with(
            'ResonanceTrade.ResonanceTrade.RecycleAtWilderness', False)
        self.assertEqual(RECYCLE_AT_WILDERNESS, 'ResonanceTrade.ResonanceTrade.RecycleAtWilderness')

        task_on = _new_island_task(recycle_at_wilderness=True)
        self.assertTrue(task_on.is_recycle_at_wilderness())

        # A config object without cross_get keeps the original paid cleanup.
        task_plain = _new_island_task()
        task_plain.config = Mock(spec=['config_name'])
        self.assertFalse(task_plain.is_recycle_at_wilderness())

    def test_island_recycle_switch_on_real_config(self):
        from module.config.config import AlasConfig
        from module.config.utils import read_file
        from module.resonance.island import ResonanceIsland

        task = ResonanceIsland.__new__(ResonanceIsland)
        task.config = AlasConfig.__new__(AlasConfig)
        task.config.data = read_file('config/template.json')

        # Default off: the island keeps the original paid train-car cleanup.
        self.assertFalse(task.is_recycle_at_wilderness())
        task.config.data['ResonanceTrade']['ResonanceTrade']['RecycleAtWilderness'] = True
        self.assertTrue(task.is_recycle_at_wilderness())

    def test_island_generated_recycle_default(self):
        from module.config.config_generated import GeneratedConfig
        from module.config.deep import deep_get
        from module.config.utils import read_file

        self.assertFalse(GeneratedConfig.ResonanceTrade_RecycleAtWilderness)
        self.assertFalse(hasattr(GeneratedConfig, 'ResonanceIsland_CleanTrainGarbage'))

        args = read_file('module/config/argument/args.json')
        entry = deep_get(args, 'ResonanceTrade.ResonanceTrade.RecycleAtWilderness')
        self.assertEqual(entry, {'type': 'checkbox', 'value': False})
        self.assertIsNone(deep_get(args, 'ResonanceIsland.ResonanceIsland.CleanTrainGarbage'))

    def test_island_paid_clean_skipped_when_wilderness_mode_on(self):
        task = _new_island_task(
            recycle_at_wilderness=True,
            promo_type='theme',
            play_vb=True,
            collect_income=True,
            friend_fight=True,
            friend_clean=True,
        )
        task.clean_train_garbage = Mock()
        task.goto_island_hub = Mock()
        task.run_promotion = Mock()
        task.collect_daily_income = Mock()

        is_cleaned_today = Mock(return_value=True)
        with patch('module.resonance.island.load_garbage_clean_record',
                   return_value=(is_cleaned_today, Mock())) as load_record, \
             patch('module.resonance.island.run_beach_volleyball') as m_vb, \
             patch('module.resonance.island.run_island_friends') as m_fr:
            task.run()

        task.clean_train_garbage.assert_not_called()
        load_record.assert_called_once_with()
        is_cleaned_today.assert_called_once_with('island_test')
        # The rest of the island routine still runs.
        task.goto_island_hub.assert_called_once()
        task.run_promotion.assert_called_once()
        m_vb.assert_called_once_with(task)
        task.collect_daily_income.assert_called_once()
        m_fr.assert_called_once_with(task, fight=True, clean=False, arrest=False)
        task.ui_goto_main.assert_not_called()
        task.config.task_delay.assert_called_once_with(server_update=True)

        # A finished free pass gates friend cleaning, and own garbage is still checked.
        task_only_clean = _new_island_task(
            recycle_at_wilderness=True,
            promo_type='none',
            play_vb=False,
            collect_income=False,
            friend_fight=False,
            friend_clean=True,
        )
        task_only_clean.goto_island_hub = Mock()
        task_only_clean.collect_own_island_garbage = Mock()
        with patch('module.resonance.island.load_garbage_clean_record',
                   return_value=(Mock(return_value=True), Mock())), \
             patch('module.resonance.island.run_island_friends') as m_fr_skip:
            task_only_clean.run()
        task_only_clean.goto_island_hub.assert_called_once_with()
        task_only_clean.collect_own_island_garbage.assert_called_once_with()
        m_fr_skip.assert_not_called()

    def test_island_paid_clean_skipped_when_wilderness_on_and_free_pass_pending(self):
        task = _new_island_task(
            recycle_at_wilderness=True,
            promo_type='none',
            play_vb=False,
            collect_income=False,
            friend_fight=False,
            friend_clean=True,
        )
        task.clean_train_garbage = Mock()
        task.goto_island_hub = Mock()
        is_cleaned_today = Mock(return_value=False)
        mark_cleaned = Mock()

        with patch('module.resonance.island.load_garbage_clean_record',
                   return_value=(is_cleaned_today, mark_cleaned)), \
             patch('module.resonance.island.run_island_friends') as m_fr:
            task.run()

        task.clean_train_garbage.assert_not_called()
        mark_cleaned.assert_not_called()
        is_cleaned_today.assert_called_once_with('island_test')
        task.goto_island_hub.assert_called_once()
        m_fr.assert_called_once_with(task, fight=False, clean=True, arrest=False)
        task.ui_goto_main.assert_not_called()
        task.config.task_delay.assert_called_once_with(server_update=True)

        task_no_friend_clean = _new_island_task(
            recycle_at_wilderness=True,
            promo_type='none',
            play_vb=False,
            collect_income=False,
            friend_fight=False,
            friend_clean=False,
        )
        task_no_friend_clean.clean_train_garbage = Mock()
        task_no_friend_clean.goto_island_hub = Mock()
        task_no_friend_clean.collect_own_island_garbage = Mock()
        with patch('module.resonance.island.load_garbage_clean_record',
                   return_value=(Mock(return_value=False), Mock())), \
             patch('module.resonance.island.run_island_friends') as m_fr_off:
            task_no_friend_clean.run()
        task_no_friend_clean.clean_train_garbage.assert_not_called()
        task_no_friend_clean.goto_island_hub.assert_called_once_with()
        task_no_friend_clean.collect_own_island_garbage.assert_called_once_with()
        m_fr_off.assert_not_called()

    def test_clean_friend_islands_only_and_return_counts(self):
        from module.resonance.island_friends import _run_friend_clean_phase
        from module.resonance.page import page_resonance_island_beach

        task = _new_island_task(recycle_at_wilderness=True)
        task.goto_island_hub = Mock()
        task.collect_own_island_garbage = Mock(return_value=False)
        with patch('module.resonance.island.run_island_friends', return_value=2) as m_fr:
            self.assertEqual(task.clean_friend_islands_only(), 2)
        task.collect_own_island_garbage.assert_called_once_with()
        task.goto_island_hub.assert_called_once_with()
        task.ui_ensure.assert_called_once_with(page_resonance_island_beach, skip_first_screenshot=False)
        m_fr.assert_called_once_with(task, fight=False, clean=True, arrest=False)
        task.ui_goto_main.assert_called_once_with()

        cd_task = _new_island_task()
        cd_task.device.image = _make_friend_island()
        with patch('module.resonance.island_friends._open_friend_and_visit_first', return_value=True), \
             patch('module.resonance.island_friends._clean_current_friend', return_value='cooldown'), \
             patch('module.resonance.island_friends._advance_next_friend', return_value=False):
            self.assertEqual(_run_friend_clean_phase(cd_task), 0)

        full_task = _new_island_task()
        full_task.device.image = _make_friend_island()
        with patch('module.resonance.island_friends._open_friend_and_visit_first', return_value=True), \
             patch('module.resonance.island_friends._clean_current_friend', return_value='garbage_full'):
            self.assertEqual(_run_friend_clean_phase(full_task), 1)

    def test_island_paid_clean_skipped_when_already_cleaned_today(self):
        task = _new_island_task(
            recycle_at_wilderness=False,
            promo_type='none',
            play_vb=False,
            collect_own=False,
            collect_income=False,
            friend_fight=False,
            friend_clean=False,
        )
        task.goto_island_hub = Mock()
        task.clean_train_garbage = Mock()
        mark_cleaned = Mock()

        with patch('module.resonance.island.load_garbage_clean_record',
                   return_value=(Mock(return_value=True), mark_cleaned)):
            task.run()

        task.clean_train_garbage.assert_not_called()
        mark_cleaned.assert_not_called()
        task.ui_goto_main.assert_called_once()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_island_paid_clean_failure_keeps_day_unmarked(self):
        from module.exception import GameStuckError

        task = _new_island_task(
            recycle_at_wilderness=False,
            promo_type='none',
            play_vb=False,
            collect_income=False,
            friend_fight=False,
            friend_clean=False,
        )
        task.clean_train_garbage = Mock(side_effect=GameStuckError('compactor timeout'))
        mark_cleaned = Mock()
        is_cleaned_today = Mock(return_value=False)

        with patch('module.resonance.island.load_garbage_clean_record',
                   return_value=(is_cleaned_today, mark_cleaned)):
            with self.assertRaises(GameStuckError):
                task.run()

        is_cleaned_today.assert_called_once_with('island_test')
        mark_cleaned.assert_not_called()

    def test_island_marks_empty_compactor_as_cleaned(self):
        from module.resonance import assets

        garb_empty = _blank_with(assets.GARBAGE_CHECK)
        task = _new_island_task(
            recycle_at_wilderness=False,
            promo_type='none',
            play_vb=False,
            collect_income=False,
            friend_fight=False,
            friend_clean=False,
        )
        task.device.image = garb_empty
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', garb_empty)
        task.goto_island_hub = Mock()
        task.collect_own_island_garbage = Mock()
        mark_cleaned = Mock()

        with patch('module.resonance.island.load_garbage_clean_record',
                   return_value=(Mock(return_value=False), mark_cleaned)), \
             patch('module.base.timer.time', side_effect=count(100, 1.0)):
            task.run()

        task.device.click.assert_not_called()
        mark_cleaned.assert_called_once_with('island_test')
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_exit_friend_island_guards_and_button_failed_match_preserves_offset(self):
        from module.resonance import assets
        from module.resonance.island_friends import _exit_friend_island

        # 1) Exits immediately if already on main / hub / beach without clicking OP_BACK
        for landed in (assets.MAIN_CHECK, assets.ISLAND_HUB_CHECK, assets.ISLAND_BEACH_CHECK):
            task = _new_island_task()
            task.device.image = _blank_with(landed)
            _exit_friend_island(task)
            task.device.click.assert_not_called()

        # 2) Transition frames lacking ISLAND_FRIEND_CHECK must not blindly click OP_BACK
        transition = _blank_with(assets.OP_BACK)
        beach = _blank_with(assets.ISLAND_BEACH_CHECK)
        t_trans = _new_island_task()
        t_trans.device.image = transition
        frames = iter([transition, beach])
        t_trans.device.screenshot.side_effect = lambda: setattr(t_trans.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            _exit_friend_island(t_trans)
        t_trans.device.click.assert_not_called()

        # 3) Failed Button.match / match_luma must not mutate button.button offset
        orig_btn = assets.MAIN_TERMINAL.button
        noise = np.zeros((720, 1280, 3), dtype=np.uint8)
        noise[350:470, 1115:1275] = np.random.RandomState(42).randint(0, 255, (120, 160, 3), dtype=np.uint8)
        self.assertFalse(assets.MAIN_TERMINAL.match(noise, offset=(30, 30)))
        self.assertEqual(assets.MAIN_TERMINAL.button, orig_btn)
        self.assertFalse(assets.MAIN_TERMINAL.match_luma(noise, offset=(30, 30)))
        self.assertEqual(assets.MAIN_TERMINAL.button, orig_btn)

    def test_friend_clean_returns_cleaned_when_cooldown_appears_after_clean(self):
        from module.resonance import assets
        from module.resonance.island_friends import (
            _clean_current_friend, _run_friend_clean_phase, has_friend_clean_cooldown,
        )

        # Case 1: Reward popup + pink cooldown badge + remaining drop (2 -> 1) -> 'cleaned'
        ready = _make_friend_island(with_coin=True)
        reward_popup = _blank_with(assets.ISLAND_FRIEND_CLEAN_RESULT)
        cooled = _make_friend_island(with_coin=False)
        cooled[65:88, 1030:1085] = (230, 120, 140)
        self.assertTrue(has_friend_clean_cooldown(cooled))

        task = _new_island_task()
        task.device.image = ready
        frames = iter([reward_popup, cooled])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.resonance.island_friends.read_friend_clean_remaining', side_effect=[2, 1]), \
             patch('module.base.timer.time', side_effect=count(100, 0.5)):
            self.assertEqual(_clean_current_friend(task), 'cleaned')

        # Case 2: Popup dismissed fast (reward_seen=False) while cooldown badge + drop (2 -> 1) -> 'cleaned'
        task_fast = _new_island_task()
        task_fast.device.image = ready
        fast_frames = iter([cooled])
        task_fast.device.screenshot.side_effect = lambda: setattr(task_fast.device, 'image', next(fast_frames))
        with patch('module.resonance.island_friends.read_friend_clean_remaining', side_effect=[2, 1]), \
             patch('module.base.timer.time', side_effect=count(100, 0.5)):
            self.assertEqual(_clean_current_friend(task_fast), 'cleaned')

        # Case 3: _run_friend_clean_phase returns 1 and advances via 下一位 without re-cleaning the cooled friend
        phase_task = _new_island_task()
        phase_task.device.image = cooled
        with patch('module.resonance.island_friends._open_friend_and_visit_first', return_value=True), \
             patch('module.resonance.island_friends._clean_current_friend', return_value='cleaned') as m_cd_clean, \
             patch('module.resonance.island_friends._advance_next_friend', return_value=False) as m_cd_next:
            cleaned_count = _run_friend_clean_phase(phase_task)
        self.assertEqual(cleaned_count, 1)
        self.assertEqual(m_cd_clean.call_count, 1)
        m_cd_next.assert_called_once_with(phase_task)

    def test_friend_clean_uses_top_right_count_and_waits_for_blue_banner(self):
        from module.resonance import assets
        from module.resonance.island_friends import (
            _advance_next_friend, _clean_current_friend, _run_friend_clean_phase,
            is_friend_banner_overlay, is_friend_next_enabled,
        )

        # 1) Plain island with no gold coin/pink pin cleans when top-right count is 1/3 -> 0/3
        plain = _make_friend_island(with_coin=False)
        reward = _blank_with(assets.ISLAND_FRIEND_CLEAN_RESULT)
        task_plain = _new_island_task()
        task_plain.device.image = plain
        plain_frames = iter([plain, reward, plain])
        task_plain.device.screenshot.side_effect = lambda: setattr(task_plain.device, 'image', next(plain_frames))
        with patch('module.resonance.island_friends.read_friend_clean_remaining', side_effect=[1, 0]), \
             patch('module.base.timer.time', side_effect=count(100, 0.2)):
            self.assertEqual(_clean_current_friend(task_plain), 'cleaned')
        self.assertIn('ISLAND_FRIEND_CLEAN', [c[0][0].name for c in task_plain.device.click.call_args_list])

        # 2) Delayed HUD OCR settle (None on arrival frame -> 1/3 after 0.2s) waits briefly then cleans
        task_delay = _new_island_task()
        task_delay.device.image = plain
        delay_frames = iter([plain, plain, reward, plain])
        task_delay.device.screenshot.side_effect = lambda: setattr(task_delay.device, 'image', next(delay_frames))
        with patch('module.resonance.island_friends.read_friend_clean_remaining', side_effect=[None, 1, 0]), \
             patch('module.base.timer.time', side_effect=count(100, 0.2)):
            self.assertEqual(_clean_current_friend(task_delay), 'cleaned')
        self.assertIn('ISLAND_FRIEND_CLEAN', [c[0][0].name for c in task_delay.device.click.call_args_list])

        # 3) 0/3 with gold coin pin skips without clicking; unreadable count throughout settle also skips safely
        f_coin = _make_friend_island(with_coin=True)
        task_zero = _new_island_task()
        task_zero.device.image = f_coin
        with patch('module.resonance.island_friends.read_friend_clean_remaining', return_value=0), \
             patch('module.base.timer.time', side_effect=count(100, 0.3)):
            self.assertEqual(_clean_current_friend(task_zero), 'no_quota')
        task_zero.device.click.assert_not_called()

        task_unreadable = _new_island_task()
        task_unreadable.device.image = f_coin
        u_frames = iter([f_coin] * 6)
        task_unreadable.device.screenshot.side_effect = lambda: setattr(task_unreadable.device, 'image', next(u_frames))
        with patch('module.resonance.island_friends.read_friend_clean_remaining', return_value=None), \
             patch('module.base.timer.time', side_effect=count(100, 0.3)):
            self.assertEqual(_clean_current_friend(task_unreadable), 'none')
        task_unreadable.device.click.assert_not_called()

        # 4) _run_friend_clean_phase skips 0/3 (even with gold pin) -> steps via 下一位 -> cleans 1/3 friend
        beach = _blank_with(assets.ISLAND_BEACH_CHECK, assets.ISLAND_FRIEND_TAB)
        flist = _blank_with(assets.ISLAND_FRIEND_LIST)
        flist[154:169, 298:328] = (230, 160, 180)
        flist[210:276, 470:548] = (235, 160, 180)
        flist[214:230, 434:456] = 250
        f_last = _make_friend_island(next_enabled=False, with_coin=False)
        phase_task = _new_island_task()
        phase_task.device.image = beach
        p_frames = iter([beach, flist, f_coin, f_last, reward, f_last, f_last])
        phase_task.device.screenshot.side_effect = lambda: setattr(phase_task.device, 'image', next(p_frames))
        with patch('module.resonance.island_friends.read_friend_clean_remaining', side_effect=[0, 1, 0, 0]), \
             patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertEqual(_run_friend_clean_phase(phase_task), 1)
        self.assertEqual(
            [c[0][0].name for c in phase_task.device.click.call_args_list],
            ['ISLAND_FRIEND_TAB', 'ISLAND_FRIEND_VISIT_0', 'ISLAND_FRIEND_NEXT',
             'ISLAND_FRIEND_CLEAN', 'ISLAND_FRIEND_CLEAN_RESULT'],
        )

        # 5) _advance_next_friend waits out full-screen blue notice banner instead of misreading 下一位 as gray
        blue_banner = plain.copy()
        blue_banner[648:674, 700:775] = (132, 170, 214)
        blue_banner[648:674, 1110:1215] = (132, 169, 215)
        self.assertTrue(is_friend_banner_overlay(blue_banner))
        self.assertFalse(is_friend_next_enabled(blue_banner))
        task_banner = _new_island_task()
        task_banner.device.image = blue_banner
        b_frames = iter([blue_banner] + [plain] * 6)
        task_banner.device.screenshot.side_effect = lambda: setattr(task_banner.device, 'image', next(b_frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.8)):
            self.assertTrue(_advance_next_friend(task_banner))
        self.assertEqual(
            [c[0][0].name for c in task_banner.device.click.call_args_list],
            ['ISLAND_FRIEND_NEXT'],
        )

    def test_own_garbage_icon_in_wider_beach_toolbar(self):
        from module.resonance.island import find_own_garbage_icon

        crop = load_image('dev_tools/fixtures/resonance/island_beach_garbage.png')
        beach = np.zeros((720, 1280, 3), dtype=np.uint8)
        beach[606:690, 268:478] = crop
        hit = find_own_garbage_icon(beach)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.button, (390, 614, 445, 657))
        beach[606:690, 385:450] = 0
        self.assertIsNone(find_own_garbage_icon(beach))

    def test_own_garbage_collects_when_storage_count_is_red(self):
        from module.resonance import assets
        from module.resonance.island import read_own_garbage_storage

        overview = _blank_with(assets.ISLAND_GARBAGE_OVERVIEW_CHECK, assets.ISLAND_GARBAGE_COLLECT)
        overview[175:210, 1135:1245] = load_image('dev_tools/fixtures/resonance/island_garbage_overflow.png')
        before = read_own_garbage_storage(overview)
        self.assertEqual(before, (460, 230))

        task = _new_island_task()
        task.device.image = overview
        task.loop = Mock(side_effect=[iter([None]), iter([None, None])])
        with patch('module.resonance.island.read_own_garbage_storage',
                   side_effect=[before, (0, 230)]):
            self.assertTrue(task.collect_own_island_garbage())
        task.device.click.assert_called_once_with(assets.ISLAND_GARBAGE_COLLECT)

    def test_own_island_garbage_collection_runs_before_friends(self):
        from module.resonance import assets
        from module.resonance.island import find_own_garbage_icon, read_own_garbage_storage
        from module.resonance.page import page_resonance_island_beach

        friend_shot = 'screenshots/resonance/island_cleanup_skipped_20261128.png'
        overview_shot = 'screenshots/resonance/island_garbage/overview.jpg'
        icon_shot = 'screenshots/resonance/island_garbage/beach_icon.png'
        if os.path.exists(friend_shot) and os.path.exists(overview_shot) and os.path.exists(icon_shot):
            self.assertIsNone(find_own_garbage_icon(load_image(friend_shot)))

            ov_img = np.array(Image.open(overview_shot).convert('RGB').resize((1280, 720), Image.LANCZOS))
            self.assertTrue(assets.ISLAND_GARBAGE_OVERVIEW_CHECK.match(ov_img, offset=(5, 5)))
            self.assertTrue(assets.ISLAND_GARBAGE_COLLECT.match(ov_img, offset=(5, 5)))
            self.assertEqual(read_own_garbage_storage(ov_img), (173, 230))

            beach = _blank_with(assets.ISLAND_BEACH_CHECK)
            tpl = load_image(assets.TEMPLATE_ISLAND_OWN_GARBAGE.file)
            beach[560:560 + tpl.shape[0], 30:30 + tpl.shape[1]] = tpl
            hit = find_own_garbage_icon(beach)
            self.assertIsNotNone(hit)
            self.assertEqual(hit.area, (30, 560, 30 + tpl.shape[1], 560 + tpl.shape[0]))

        beach_frame = _blank_with(assets.ISLAND_BEACH_CHECK)
        tpl = load_image(assets.TEMPLATE_ISLAND_OWN_GARBAGE.file)
        beach_frame[560:560 + tpl.shape[0], 30:30 + tpl.shape[1]] = tpl
        overview_frame = _blank_with(assets.ISLAND_GARBAGE_OVERVIEW_CHECK, assets.ISLAND_GARBAGE_COLLECT)

        t_own = _new_island_task(recycle_at_wilderness=True)
        t_own.device.image = beach_frame
        frames = iter([overview_frame, overview_frame])
        t_own.device.screenshot.side_effect = lambda: setattr(t_own.device, 'image', next(frames))
        with patch('module.resonance.island.read_own_garbage_storage',
                   side_effect=[(173, 230), (0, 230)]), \
                patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertTrue(t_own.collect_own_island_garbage())
        self.assertEqual(
            [c[0][0].name for c in t_own.device.click.call_args_list],
            ['ISLAND_OWN_GARBAGE_ENTRY', 'ISLAND_GARBAGE_COLLECT'],
        )
        t_own.ui_ensure.assert_called_once_with(page_resonance_island_beach, skip_first_screenshot=False)

        # Ordering check: own garbage collected before friends, and return > 0 even when friends == 0
        events = []
        t_order = _new_island_task(recycle_at_wilderness=True)
        t_order.goto_island_hub = Mock()
        t_order.collect_own_island_garbage = Mock(side_effect=lambda: events.append('own') or True)
        with patch('module.resonance.island.run_island_friends',
                   side_effect=lambda *a, **kw: events.append('friends') or 0):
            total = t_order.clean_friend_islands_only()
        self.assertEqual(events, ['own', 'friends'])
        self.assertEqual(total, 1)

    def test_own_garbage_unchanged_is_not_reported_as_collected(self):
        from module.resonance import assets

        task = _new_island_task()
        task.device.image = _blank_with(assets.ISLAND_GARBAGE_OVERVIEW_CHECK, assets.ISLAND_GARBAGE_COLLECT)
        task.loop = Mock(side_effect=[iter([None]), iter([None, None, None])])
        with patch('module.resonance.island.read_own_garbage_storage', return_value=(173, 230)):
            self.assertFalse(task.collect_own_island_garbage())
        task.device.click.assert_called_once_with(assets.ISLAND_GARBAGE_COLLECT)

    @staticmethod
    def _button_frames(frames):
        ui = Mock()

        def draw():
            for visible in frames:
                ui.device.image = visible
                yield visible

        ui.loop.return_value = draw()
        ui.appear.side_effect = lambda button, **kwargs: button.name in ui.device.image
        ui.appear_then_click.side_effect = ui.appear.side_effect
        ui.handle_reward_popup.side_effect = lambda: 'reward' in ui.device.image
        return ui

    def test_use_volleyball_ball_spends_once_and_verifies_the_result(self):
        from module.resonance.island_volleyball import use_volleyball_ball

        open_button = ('VB_MODE_MATCH', 'VB_REWARD_PLUS')
        detail = ('VB_ITEM_DETAIL', 'VB_ITEM_USE')
        cases = (
            ([open_button, detail, ('VB_ATTEMPT_ADDED',), open_button], None, True, 1),
            ([open_button, detail, open_button], (2, 3), True, 1),
            ([open_button, detail, open_button, detail, open_button], (1, 3), False, 1),
            ([open_button, detail, detail], None, False, 1),
            ([('VB_ITEM_EMPTY',)], None, False, 0),
            ([detail], None, False, 0),
        )
        for frames, current, expected, uses in cases:
            with self.subTest(frames=frames, current=current):
                ui = self._button_frames(frames)
                with patch('module.resonance.island_volleyball.read_volleyball_attempts', return_value=current):
                    self.assertEqual(use_volleyball_ball(ui, attempts_before=(1, 3)), expected)
                clicks = [args[0].name for args, _ in ui.appear_then_click.call_args_list]
                self.assertEqual(clicks.count('VB_ITEM_USE'), uses)
                self.assertLessEqual(clicks.count('VB_REWARD_PLUS'), 1)

    def test_island_exchange_indicators_match_without_click_boxes(self):
        from module.resonance import assets

        for indicator in (assets.ISLAND_EXCHANGE_CHECK, assets.ISLAND_EXCHANGE_BALL_ROW,
                          assets.ISLAND_EXCHANGE_MODAL):
            with self.subTest(indicator=indicator):
                frame = _blank_with()
                _paste_button(frame, indicator, dx=3, dy=2)
                self.assertTrue(indicator.match(frame, offset=(5, 5)))
                self.assertTrue(indicator.match_luma(frame, offset=(5, 5)))
                self.assertTrue(indicator.match_binary(frame, offset=(3, 2, 3, 2)))
                self.assertEqual(indicator.button, ())

        button = assets.ISLAND_EXCHANGE_BUTTON
        frame = _blank_with()
        _paste_button(frame, button, dx=3, dy=2)
        button.clear_offset()
        self.addCleanup(button.clear_offset)
        original = button.button
        self.assertTrue(button.match(frame, offset=(5, 5)))
        self.assertEqual(button.button, tuple(v + d for v, d in zip(original, (3, 2, 3, 2))))

    def test_island_exchange_requires_receipt_and_opens_only_one_purchase(self):
        from module.resonance.island_exchange import _exchange_one_ball

        shop = ('ISLAND_EXCHANGE_CHECK', 'ISLAND_EXCHANGE_BALL_LOCATOR', 'ISLAND_EXCHANGE_BUTTON')
        modal = ('ISLAND_EXCHANGE_MODAL', 'ISLAND_EXCHANGE_CONFIRM', 'ISLAND_EXCHANGE_CANCEL')
        cases = (
            ([shop, modal, shop, ('reward',), shop], True,
             ['ISLAND_EXCHANGE_BUTTON', 'ISLAND_EXCHANGE_CONFIRM']),
            ([shop, modal, shop, shop], False, ['ISLAND_EXCHANGE_BUTTON', 'ISLAND_EXCHANGE_CONFIRM']),
            ([shop, modal, modal, modal], False,
             ['ISLAND_EXCHANGE_BUTTON', 'ISLAND_EXCHANGE_CONFIRM', 'ISLAND_EXCHANGE_CANCEL']),
            ([modal], False, ['ISLAND_EXCHANGE_CANCEL']),
        )
        for frames, expected, presses in cases:
            with self.subTest(frames=frames):
                ui = self._button_frames(frames)
                with patch('module.resonance.island_exchange.Timer') as timer:
                    timer.return_value.reached.return_value = True
                    self.assertEqual(_exchange_one_ball(ui), expected)
                clicks = [args[0].name for args, _ in ui.appear_then_click.call_args_list]
                self.assertEqual(clicks, presses)

    def test_island_exchange_reads_five_and_clicks_first_row_on_real_screenshot(self):
        from module.resonance import assets, island_exchange as exchange

        ui = _new_island_task()
        ui.device.image = load_image('dev_tools/fixtures/resonance/island_exchange_ball_20261220.png')
        ui.loop = Mock(return_value=[None])
        ui.handle_reward_popup = Mock(return_value=False)

        self.assertEqual(exchange._read_ball_quota(ui), 5)
        self.assertEqual(exchange.run_island_exchange_ball_purchase(ui, daily_limit=5), 0)
        ui.device.click.assert_called_once_with(assets.ISLAND_EXCHANGE_BUTTON)

    def test_island_exchange_missing_first_row_counts_as_sold_out_without_scrolling(self):
        from module.resonance import island_exchange as exchange

        sold = load_image('dev_tools/fixtures/resonance/island_ball_sold_out.png')
        first = sold.copy()
        first[480:609] = 0
        for image, expected in ((sold, 0), (first, 0)):
            ui = _new_island_task()
            ui.device.image = image
            ui.loop = Mock(return_value=[None] * 3)
            self.assertEqual(exchange._read_ball_quota(ui), expected)
            ui.device.drag.assert_not_called()
            ui.device.click.assert_not_called()

    def test_island_exchange_waits_for_list_to_render_before_judging_sold_out(self):
        from module.resonance import island_exchange as exchange

        sold = load_image('dev_tools/fixtures/resonance/island_ball_sold_out.png')
        first = sold.copy()
        first[480:609] = 0
        ui = _new_island_task()

        def frames(**kw):
            ui.device.image = first
            yield None
            ui.device.image = sold
            yield None

        ui.loop = Mock(side_effect=frames)
        self.assertEqual(exchange._read_ball_quota(ui), 0)
        ui.device.drag.assert_not_called()
        ui.device.click.assert_not_called()

    def test_island_exchange_uses_button_in_matching_row(self):
        from module.resonance import assets, island_exchange as exchange

        ui = _new_island_task()
        frame = load_image('dev_tools/fixtures/resonance/island_ball_sold_out.png').copy()
        available = load_image('dev_tools/fixtures/resonance/island_exchange_ball_20261220.png')
        frame[405:530, 590:1260] = available[145:270, 590:1260]
        ui.device.image = frame
        ui.loop = Mock(return_value=[None])
        ui.handle_reward_popup = Mock(return_value=False)
        button = assets.ISLAND_EXCHANGE_BUTTON
        self.addCleanup(button.clear_offset)
        self.assertEqual(exchange._read_ball_quota(ui), 5)
        self.assertFalse(exchange._exchange_one_ball(ui))
        ui.device.click.assert_called_once_with(button)
        self.assertEqual(button.button[1], 410)

    def test_island_exchange_confirm_and_reward_screens_20261220(self):
        from module.resonance import island_exchange as exchange

        shop = load_image('dev_tools/fixtures/resonance/island_exchange_ball_20261220.png')
        modal = load_image('dev_tools/fixtures/resonance/island_exchange_modal_20261220.png')
        reward = load_image('dev_tools/fixtures/resonance/island_exchange_reward_20261220.png')
        ui = _new_island_task()
        ui.device.image = shop
        frames = iter([modal, reward, shop])
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))
        self.assertTrue(exchange._exchange_one_ball(ui))
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in ui.device.click.call_args_list]
        self.assertIn('ISLAND_EXCHANGE_BUTTON', clicked)
        self.assertIn('ISLAND_EXCHANGE_CONFIRM', clicked)

    def test_island_exchange_counts_previous_purchases_and_stops_on_unclear_quota(self):
        from module.resonance import island_exchange as exchange

        for readings, expected in ((['当日剩余4次', '当日剩余3次'], 2),
                                   (['当日剩余3次'], 1), (['当日剩余2次'], 0),
                                   (['当日剩余4次', '当日剩余4次'], 1),
                                   (['当日剩余52次'], 0), (['当日剩余6次'], 0), ([''], 0)):
            with self.subTest(readings=readings):
                ui = Mock()
                ui.loop.return_value = [None]
                ui.appear.side_effect = lambda button, **kw: button is not exchange.assets.ISLAND_EXCHANGE_SOLD_OUT
                with patch.object(exchange.BALL_QUOTA_OCR, 'ocr', side_effect=readings), \
                        patch.object(exchange, '_exchange_one_ball', return_value=True) as buy:
                    self.assertEqual(exchange.run_island_exchange_ball_purchase(ui, daily_limit=3), expected)
                self.assertEqual(buy.call_count, expected)

    def test_volleyball_uses_two_balls_after_free_attempts_run_out(self):
        from module.resonance import island_volleyball as vb

        ui = _new_island_task()
        with patch.object(vb, '_open_and_check_volleyball', side_effect=[(1, 3), (0, 3), (0, 3)]) as check, \
                patch.object(vb, 'use_volleyball_ball', return_value=True) as use, \
                patch.object(vb, '_enter_volleyball_match'), \
                patch.object(vb, 'play_single_volleyball_match') as play, \
                patch.object(vb, '_close_volleyball_mode_select'):
            vb.run_beach_volleyball(ui, daily_limit=3, use_stock=True)
            vb.run_beach_volleyball(ui, daily_limit=3, use_stock=True)
        self.assertEqual(use.call_count, 2)
        self.assertEqual(play.call_count, 3)
        self.assertEqual(check.call_count, 3)

    def test_volleyball_reopens_from_main_after_match(self):
        from module.resonance import assets
        from module.resonance.island_volleyball import _open_and_check_volleyball, play_single_volleyball_match

        task = _new_island_task()
        task.device.image = _make_court_with_tile()
        main = _blank_with(assets.MAIN_CHECK, assets.OP_BACK)
        hub = _blank_with(assets.ISLAND_HUB_CHECK, assets.ISLAND_HUB_VOLLEYBALL)
        mode = _blank_with(assets.VB_MODE_MATCH)
        frames = iter([main, main, hub, mode, mode])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        task.goto_island_hub = Mock()
        with patch('module.base.timer.time', side_effect=count(100, 0.2)), \
                patch('module.resonance.island_volleyball.read_volleyball_attempts', side_effect=[None, (0, 3)]):
            self.assertTrue(play_single_volleyball_match(task))
            self.assertEqual(_open_and_check_volleyball(task), (0, 3))
        task.goto_island_hub.assert_called_once()
        clicked = [args[0].name for args, _ in task.device.click.call_args_list]
        self.assertNotIn('OP_BACK', clicked)
        self.assertIn('ISLAND_HUB_VOLLEYBALL', clicked)

    def test_volleyball_recovers_from_patrol_map_inside_island(self):
        from module.resonance import assets
        from module.resonance.island_volleyball import _close_volleyball_mode_select, _open_and_check_volleyball

        patrol = _blank_with(assets.ISLAND_PATROL_MAP_CHECK, assets.OP_BACK)
        hub = _blank_with(assets.ISLAND_HUB_CHECK, assets.ISLAND_HUB_VOLLEYBALL)
        mode = _blank_with(assets.VB_MODE_MATCH)
        for close in (False, True):
            with self.subTest(close=close):
                task = _new_island_task()
                frames = iter([patrol, hub] if close else [patrol, hub, mode])
                task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
                task.goto_island_hub = Mock()
                with patch('module.base.timer.time', side_effect=count(100, 0.2)), \
                        patch('module.resonance.island_volleyball.read_volleyball_attempts', return_value=(1, 3)):
                    if close:
                        _close_volleyball_mode_select(task)
                    else:
                        self.assertEqual(_open_and_check_volleyball(task), (1, 3))
                task.goto_island_hub.assert_not_called()
                self.assertEqual([args[0].name for args, _ in task.device.click.call_args_list],
                                 ['OP_BACK'] if close else ['OP_BACK', 'ISLAND_HUB_VOLLEYBALL'])

    def test_failed_island_exchange_still_tries_using_stock(self):
        task = _new_island_task(promo_type='none', play_vb=True, buy_vb_ball=True,
                                collect_income=False, friend_fight=False, friend_clean=False)
        task.clean_train_garbage_once = Mock()
        task.goto_island_hub = Mock()
        with patch('module.resonance.island.run_island_exchange_ball_purchase', return_value=False) as buy, \
                patch('module.resonance.island.run_beach_volleyball') as play:
            task.run()
        buy.assert_called_once_with(task, daily_limit=1)
        play.assert_called_once_with(task, daily_limit=4, use_stock=True)

    def test_collect_own_garbage_respects_config_flag(self):
        task_off = _new_island_task(
            promo_type='none', play_vb=False, collect_own=False,
            collect_income=False, friend_fight=False, friend_clean=False,
        )
        task_off.clean_train_garbage_once = Mock()
        task_off.goto_island_hub = Mock()
        task_off.collect_own_island_garbage = Mock()
        task_off.run()
        task_off.goto_island_hub.assert_not_called()
        task_off.collect_own_island_garbage.assert_not_called()

        task_on = _new_island_task(
            promo_type='none', play_vb=False, collect_own=True,
            collect_income=False, friend_fight=False, friend_clean=False,
        )
        task_on.clean_train_garbage_once = Mock()
        task_on.goto_island_hub = Mock()
        task_on.collect_own_island_garbage = Mock()
        task_on.run()
        task_on.goto_island_hub.assert_called_once_with()
        task_on.collect_own_island_garbage.assert_called_once_with()

    def test_open_friend_from_friend_island_requires_visit_before_returning(self):
        from module.resonance import assets
        from module.resonance.island_friends import _open_friend_and_visit_first

        # Repro 2026-12-23: already on a friend's island (ISLAND_FRIEND_CHECK visible),
        # drawer flickers 1 frame right after clicking sort_tab; must NOT exit before visiting!
        friend_screen = _make_friend_island()
        drawer = _blank_with(
            assets.ISLAND_FRIEND_CHECK, assets.ISLAND_FRIEND_LIST,
            assets.ISLAND_FRIEND_SORT_CLEAN, assets.ISLAND_FRIEND_VISIT_0,
        )
        task = _new_island_task()
        frames = [friend_screen, drawer, friend_screen, drawer, drawer, friend_screen]
        idx = [0]

        def screenshot():
            if idx[0] < len(frames) - 1:
                idx[0] += 1
            task.device.image = frames[idx[0]]

        task.device.image = frames[0]
        task.device.screenshot.side_effect = screenshot
        with patch('module.base.timer.time', side_effect=count(100, 0.4)), \
                patch('module.resonance.island_friends.is_friend_sort_active', return_value=False), \
                patch('module.resonance.island_friends.find_friend_list_clean_row', return_value=0), \
                patch('module.resonance.island_friends.is_friend_list_row_current', return_value=False):
            ok = _open_friend_and_visit_first(task, assets.ISLAND_FRIEND_SORT_CLEAN, require_clean=True)
        self.assertTrue(ok)
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertIn('ISLAND_FRIEND_VISIT_0', clicked)

    def test_arrest_waits_for_modal_animation_after_click_even_if_button_dims(self):
        from module.resonance import assets
        from module.resonance.arrest import handle_battle_arrest, new_arrest_state

        ui = _new_island_task(friend_arrest=True)
        win_arrest = _blank_with(assets.OP_WIN_ARREST)
        win_plain = np.zeros((720, 1280, 3), dtype=np.uint8)
        modal = _blank_with(assets.ARREST_MODAL, assets.ARREST_MAX)
        state = new_arrest_state()

        with patch('module.base.timer.time', side_effect=count(100, 0.25)):
            ui.device.image = win_plain
            # victory_settle already reached before arrest button appears
            for _ in range(4):
                ui.device.image = win_arrest
                handle_battle_arrest(ui, state, True)
                break
            # Next 2 frames (0.25s, 0.50s): button temporarily gone while modal animates in
            ui.device.image = win_plain
            self.assertTrue(handle_battle_arrest(ui, state, True))
            self.assertFalse(state['attempted'])
            self.assertTrue(handle_battle_arrest(ui, state, True))
            self.assertFalse(state['attempted'])
            # Modal arrives at ~0.75s -> handled cleanly!
            ui.device.image = modal
            self.assertTrue(handle_battle_arrest(ui, state, True))
            self.assertTrue(state['max_clicked'])

    def test_arrest_ignores_dim_entry_and_recognizes_changed_modal(self):
        from module.resonance import assets
        from module.resonance.arrest import handle_battle_arrest, new_arrest_state

        ui = _new_island_task(friend_arrest=True)
        state = new_arrest_state()
        entry = _blank_with(assets.OP_WIN_ARREST)
        ui.device.image = entry // 2
        self.assertTrue(handle_battle_arrest(ui, state, True))
        ui.device.click.assert_not_called()
        ui.device.image = entry
        self.assertTrue(handle_battle_arrest(ui, state, True))
        ui.device.image = _blank_with(assets.ARREST_CONFIRM, assets.ARREST_CANCEL)
        self.assertFalse(handle_battle_arrest(ui, state, False))
        ui.device.image = _blank_with(assets.ARREST_CONFIRM, assets.ARREST_CANCEL, assets.ARREST_MAX)
        self.assertTrue(handle_battle_arrest(ui, state, False))
        self.assertTrue(handle_battle_arrest(ui, state, False))
        self.assertEqual([c[0][0].name for c in ui.device.click.call_args_list],
                         ['OP_WIN_ARREST', 'ARREST_MAX', 'ARREST_CONFIRM'])

    @patch('module.resonance.arrest.ARREST_TOAST.ocr', return_value='逮捕令数量不足')
    def test_arrest_rejection_stops_before_second_click(self, ocr):
        from module.resonance import assets
        from module.resonance.arrest import handle_battle_arrest, new_arrest_state

        ui = _new_island_task(friend_arrest=True)
        state = new_arrest_state()
        ui.device.image = _blank_with(assets.OP_WIN_ARREST)
        self.assertTrue(handle_battle_arrest(ui, state, True))
        ui.device.image[347:362, 560:590] = 255
        self.assertFalse(handle_battle_arrest(ui, state, True))
        self.assertTrue(state['attempted'])
        self.assertFalse(state['confirmed'])
        ui.device.click.assert_called_once_with(assets.OP_WIN_ARREST)

    def test_arrest_open_skips_after_two_clicks_at_real_frame_rate(self):
        """Regression for OP_WIN_ARREST GameTooManyClickError (1.5s interval resetting 2.0s timer)."""
        from module.resonance import assets
        from module.resonance.island_friends import _wait_friend_battle

        op_team = _blank_with(assets.OP_TEAM, assets.OP_TEAM_START)
        op_win_arrest = _blank_with(assets.OP_WIN, assets.OP_NEXT, assets.OP_WIN_ARREST)
        friend = _make_friend_island(next_enabled=True)

        task = _new_island_task(friend_arrest=True)
        task.device.image = op_team
        # Simulate real ~0.2s/frame loop where OP_WIN_ARREST stays visible (e.g. out of arrest warrants).
        # Must click OP_WIN_ARREST at most twice, wait 2.0s, skip arrest, and click OP_NEXT.
        frames = iter([op_win_arrest] * 25 + [friend])
        now = [100.0]

        def screenshot():
            now[0] += 0.2
            task.device.image = next(frames)

        task.device.screenshot.side_effect = screenshot
        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertTrue(_wait_friend_battle(task, arrest=True))

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked.count('OP_WIN_ARREST'), 2)
        task.device.save_screenshot.assert_called_once_with(genre='arrest_unresponsive', interval=300)
        self.assertIn('OP_NEXT', clicked)
        self.assertEqual(clicked[:3], ['OP_TEAM_START', 'OP_WIN_ARREST', 'OP_WIN_ARREST'])

    def test_arrest_confirm_cancels_after_two_clicks_even_when_click_delays_timer(self):
        """Confirm clicks cap at 2 even if device.click latency makes interval_timer expire before confirm_timer."""
        from module.resonance import assets
        from module.resonance.arrest import handle_battle_arrest, new_arrest_state

        ui = _new_island_task(friend_arrest=True)
        modal = _blank_with(assets.ARREST_MODAL, assets.ARREST_MAX, assets.ARREST_CONFIRM, assets.ARREST_CANCEL)
        ui.device.image = modal
        state = new_arrest_state()
        now = [100.0]

        def slow_click(_button):
            # Simulate 0.1s click execution so confirm_timer.reset() lags behind appear_then_click's interval timer.
            now[0] += 0.1

        ui.device.click.side_effect = slow_click
        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            for _ in range(30):
                handle_battle_arrest(ui, state, True)
                if state['aborted']:
                    break
                now[0] += 0.2

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in ui.device.click.call_args_list]
        self.assertEqual(clicked, ['ARREST_MAX', 'ARREST_CONFIRM', 'ARREST_CONFIRM', 'ARREST_CANCEL'])
