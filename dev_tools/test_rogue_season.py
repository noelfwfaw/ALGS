"""Offline unit tests for Season Chaos (賽季卡厄思) configuration and entry flow."""

import unittest
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

from module.config.server import set_server

set_server('chaoszero')

from module.chaoszero.rogue import events as rogue_events, route as rogue_route
from module.chaoszero.rogue.task import (
    ChaoszeroRogue,
    SCULPT_BTN_POINT,
    SCULPT_CARD_POINT,
    SCULPT_CONFIRM_POINT,
    SCULPT_EXIT_CARD_POINT,
    SCULPT_LEAVE_POINT,
    SEASON_POPUP_CLOSE,
)
from module.chaoszero.rogue.entry import (
    SEASON_DIFF_ENTER,
    SEASON_HUB_CHAOS,
    SEASON_HUB_S6_CHAOS,
    SEASON_LOCKED_AREA,
    SEASON_TIER_Y,
)
from module.exception import RequestHumanTakeover


FIXTURES = Path(__file__).parent / 'fixtures' / 'chaoszero'
LOCAL_FRAMES = Path(__file__).resolve().parents[1] / 'screenshots' / 'chaoszero' / 'season'
ENTRY_FRAMES = {
    'lobby', 'season_hub', 'season_diff', 'team_on', 'team_off', 'locked', 'save_130',
    's6_hub', 's6_diff', 's6_reroll_dialog', 's6_reroll_hide_dialog', 's6_task_complete',
    's6_explore_unlock', 's6_guide_confirm', 's6_guide_next',
}


@lru_cache(maxsize=8)
def frame(name):
    if name in ENTRY_FRAMES:
        path = FIXTURES / 'season_entry' / (name + '.png')
    else:
        path = LOCAL_FRAMES / (name + '.jpg')
        if not path.is_file():
            path = path.with_suffix('.png')
        if not path.is_file():
            raise unittest.SkipTest('Optional replay missing: %s' % path)
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError('Cannot read replay frame: %s' % path)
    if image.shape[:2] != (720, 1280):
        image = cv2.resize(image, (1280, 720), interpolation=cv2.INTER_CUBIC)
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


class DummyDevice:
    def __init__(self, image):
        self.image = image.copy()
        self.has_cached_image = True
        self.click_record = []
        self.clicks = []
        self.drags = []
        self.on_click = None
        self.on_drag = None

    def screenshot(self):
        return self.image

    def click(self, button, record_check=True):
        self.clicks.append((button.name, button.button))
        if self.on_click:
            self.on_click(button)

    def drag(self, p1, p2, **kwargs):
        self.drags.append((p1, p2, kwargs.get('name')))
        if self.on_drag:
            self.on_drag(p1, p2)

    def stuck_record_clear(self):
        pass

    def stuck_record_add(self, button):
        pass

    def click_record_clear(self):
        self.click_record.clear()

    def click_record_check(self, button):
        return False


def paint_glow_at(image, yc):
    """Paint the glowing selection ring around `yc` and dim other rows."""
    out = image.copy()
    # Dim default IX glow at y=340..396
    out[135:570, 50:126] = np.minimum(out[135:570, 50:126], 60)
    out[yc - 20:yc + 21, 62:114] = [255, 220, 245]
    return out


def make_task(frame_key='season_diff', **cfg_overrides):
    task = ChaoszeroRogue.__new__(ChaoszeroRogue)
    task.device = DummyDevice(frame(frame_key))
    defaults = dict(
        ChaoszeroRogue_RogueWorld='賽季卡厄思',
        ChaoszeroRogue_RogueSeasonDifficulty=8,
        ChaoszeroRogue_RogueSeasonSavePt='170pt',
        ChaoszeroRogue_RogueDreamMode='開啟',
        ChaoszeroRogue_RogueDistortionAdapt=True,
    )
    defaults.update(cfg_overrides)
    task.config = SimpleNamespace(**defaults)
    task.interval_timer = {}
    task.rogue_dump_unknown = Mock()
    task.rogue_state_save = Mock()
    task.rogue_state_load = Mock(return_value=None)
    return task


class SeasonEntryTest(unittest.TestCase):
    def test_page_detection_across_all_screenshots(self):
        expected = {
            'lobby': ('lobby', False, False, False, False),
            'season_hub': ('season-hub', True, False, False, False),
            'season_diff': ('season-diff', False, True, False, False),
            'team_on': ('team', False, False, True, True),
            'team_off': ('team', False, False, True, True),
        }
        for key, (page, hub, diff, team, s_team) in expected.items():
            task = make_task(key)
            self.assertEqual(task._rogue_detect_entry_page(), page, key)
            self.assertEqual(task.rogue_season_hub_appear(), hub, key)
            self.assertEqual(task.rogue_season_diff_appear(), diff, key)
            self.assertEqual(task.rogue_team_appear(), team, key)
            self.assertEqual(task.rogue_season_team_appear(), s_team, key)
            self.assertTrue(task.rogue_outside_appear(), key)
            self.assertFalse(task._season_locked_popup_appear(), key)

        locked_task = make_task('locked')
        self.assertTrue(locked_task._season_locked_popup_appear())

    def test_dream_and_distortion_toggles(self):
        for key, dist_val in (('team_on', True), ('team_off', False)):
            task = make_task(key)
            self.assertIs(task.rogue_dream_state(), True, key)
            self.assertIs(task.rogue_distortion_state(), dist_val, key)

        task = make_task('team_off', ChaoszeroRogue_RogueDistortionAdapt=True)
        task.device.on_click = (
            lambda btn: setattr(task.device, 'image', frame('team_on').copy())
            if btn.name == 'ROGUE_DISTORTION' else None
        )
        self.assertTrue(task.rogue_distortion_set(True))
        self.assertEqual(len(task.device.clicks), 1)
        self.assertEqual(task.device.clicks[0][0], 'ROGUE_DISTORTION')

        task_on = make_task('team_on', ChaoszeroRogue_RogueDistortionAdapt=True)
        self.assertTrue(task_on.rogue_distortion_set(True))
        self.assertEqual(len(task_on.device.clicks), 0)

    def test_reroll_requires_confirmed_save_cap(self):
        task_off = make_task('season_diff', ChaoszeroRogue_RogueSeasonSavePt='關閉')
        self.assertEqual(task_off.rogue_season_parse_target_pt(), 0)
        self.assertTrue(task_off.rogue_season_reroll_pt(0))
        self.assertEqual(len(task_off.device.clicks), 0)

        # Single-frame 180pt spike followed by 130pt must NOT return True early
        spike_seq = iter([180, 130, 170, 170])
        spike_clicks = {'n': 0}
        task_spike = make_task('season_diff', ChaoszeroRogue_RogueSeasonSavePt='170pt')
        task_spike.rogue_season_read_save_pt = lambda: next(spike_seq, 170)

        def on_spike_click(btn):
            if btn.name == 'ROGUE_SEASON_REROLL':
                spike_clicks['n'] += 1
                task_spike.device.image[300:340, 900:1100] ^= 40

        task_spike.device.on_click = on_spike_click
        self.assertTrue(task_spike.rogue_season_reroll_pt(170))
        self.assertEqual(spike_clicks['n'], 1)

        state = {'pt': 130, 'clicks': 0}
        task_reroll = make_task('season_diff', ChaoszeroRogue_RogueSeasonSavePt='170pt')
        task_reroll.rogue_season_read_save_pt = lambda: state['pt']

        def fake_reroll_click(btn):
            if btn.name == 'ROGUE_SEASON_REROLL':
                state['clicks'] += 1
                state['pt'] = 150 if state['clicks'] == 1 else 170
                task_reroll.device.image[300:340, 900:1100] ^= state['clicks'] * 40

        task_reroll.device.on_click = fake_reroll_click
        self.assertTrue(task_reroll.rogue_season_reroll_pt(170))
        self.assertEqual(state['clicks'], 2)

        task_stuck = make_task('season_diff', ChaoszeroRogue_RogueSeasonSavePt='170pt')
        task_stuck.rogue_season_read_save_pt = lambda: 130
        with self.assertRaises(RequestHumanTakeover):
            task_stuck.rogue_season_reroll_pt(170)

    def test_difficulty_scroll_tap_and_locked_error(self):
        task = make_task('season_diff')
        task.wait_until_still = Mock(return_value=True)
        # Clear glow first so tapping (88, y) is exercised
        task.device.image = paint_glow_at(frame('season_diff'), 369)
        self.assertEqual(task._season_glow_y(), 369)

        def on_click(btn):
            if btn.name == 'ROGUE_SEASON_DIFF':
                cy = (btn.button[1] + btn.button[3]) // 2
                if cy >= SEASON_TIER_Y[10] - 10:
                    task.device.image = frame('locked').copy()
                else:
                    task.device.image = paint_glow_at(frame('season_diff'), cy)
            elif btn.name == 'ROGUE_SEASON_LOCKED_CLOSE':
                task.device.image = paint_glow_at(frame('season_diff'), 369)

        task.device.on_click = on_click
        self.assertTrue(task.rogue_season_difficulty_set(8))
        self.assertEqual(task.device.drags[0][0], (88, 560))
        self.assertEqual(task._season_glow_y(), SEASON_TIER_Y[8])

        task.device.drags.clear()
        self.assertTrue(task.rogue_season_difficulty_set(3))
        self.assertEqual(task.device.drags[0][0], (88, 180))
        self.assertEqual(task._season_glow_y(), SEASON_TIER_Y[3])

        task.device.drags.clear()
        self.assertTrue(task.rogue_season_difficulty_set(6))
        self.assertEqual(len(task.device.drags), 4)
        self.assertEqual(task.device.drags[-1][0], (88, 450))
        self.assertEqual(task._season_glow_y(), SEASON_TIER_Y[6])

        # Locked difficulty dismisses overlay and raises RequestHumanTakeover
        with self.assertRaises(RequestHumanTakeover):
            task.rogue_season_difficulty_set(10)
        self.assertFalse(task._season_locked_popup_appear())

    def test_team_page_save_pt_second_check(self):
        # Dream Mode ON (+10pt): target 160pt requires team_pt >= 170pt;
        # reading 140pt bounces back to season-diff, rerolls, then passes at 170pt.
        task = make_task(
            'season_diff',
            ChaoszeroRogue_RogueWorld='賽季卡厄思',
            ChaoszeroRogue_RogueSeasonDifficulty=8,
            ChaoszeroRogue_RogueSeasonSavePt='160pt',
            ChaoszeroRogue_RogueDreamMode='開啟',
            ChaoszeroRogue_RogueDistortionAdapt=False,
        )
        task.device.image = paint_glow_at(frame('season_diff'), SEASON_TIER_Y[8])
        task.wait_until_still = Mock(return_value=True)
        sim = {'entries': 0, 'backs': 0, 'rerolls': 0}
        task.rogue_season_read_save_pt = lambda: 170
        task.rogue_season_read_team_save_pt = lambda: 140 if sim['entries'] == 1 else 170

        def on_click(btn):
            if btn.name == 'ROGUE_SEASON_ENTER':
                sim['entries'] += 1
                task.device.image = frame('team_off').copy()
            elif btn.name == 'ROGUE_WORLD_BACK':
                sim['backs'] += 1
                task.device.image = paint_glow_at(frame('season_diff'), SEASON_TIER_Y[8])
            elif btn.name == 'ROGUE_SEASON_REROLL':
                sim['rerolls'] += 1
                task.device.image[300:340, 900:1100] ^= 40

        task.device.on_click = on_click
        self.assertTrue(task.rogue_enter_team(reselect_world=True))
        self.assertEqual(sim['entries'], 2)
        self.assertEqual(sim['backs'], 1)
        self.assertEqual(sim['rerolls'], 1)

        # Dream Mode OFF (+0pt): target 160pt accepts team_pt == 160pt directly
        task_off = make_task(
            'season_diff',
            ChaoszeroRogue_RogueWorld='賽季卡厄思',
            ChaoszeroRogue_RogueSeasonSavePt='160pt',
            ChaoszeroRogue_RogueDreamMode='關閉',
            ChaoszeroRogue_RogueDistortionAdapt=False,
        )
        task_off.device.image = paint_glow_at(frame('season_diff'), SEASON_TIER_Y[8])
        task_off.wait_until_still = Mock(return_value=True)
        task_off.rogue_season_read_save_pt = lambda: 160
        task_off.rogue_season_read_team_save_pt = Mock(return_value=160)
        task_off.rogue_dream_set = Mock(return_value=True)
        task_off.rogue_dream_state = Mock(return_value=False)
        task_off.device.on_click = (
            lambda btn: setattr(task_off.device, 'image', frame('team_off').copy())
            if btn.name == 'ROGUE_SEASON_ENTER' else None
        )
        self.assertTrue(task_off.rogue_enter_team(reselect_world=False))

    def test_unknown_entry_frame_is_recorded_before_run_initialization(self):
        from module.base.timer import Timer

        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.device = DummyDevice(frame('team_off'))
        task.unknown_save = Timer(60).start()
        task.rogue_dump_unknown()
        self.assertEqual(len(task.unknown_frames), 1)


class SeasonEntryOcrTest(unittest.TestCase):
    def test_save_cap_ocr(self):
        task = make_task('season_diff')
        self.assertEqual(task.rogue_season_read_save_pt(), 170)

        task_130 = make_task('save_130')
        self.assertEqual(task_130.rogue_season_read_save_pt(), 130)

        # Team page bottom-right save cap OCR
        self.assertEqual(make_task('team_on').rogue_season_read_team_save_pt(), 110)
        self.assertEqual(make_task('team_off').rogue_season_read_team_save_pt(), 110)

        # Dissenting tight outlier without cht agreement must return None (not blindly override)
        stub = Mock()
        stub._get_cht.return_value = None
        stub.read_name.side_effect = ['·存檔資料儲存上限130pt', '180pt']
        task_130.card_reader = stub
        self.assertIsNone(task_130._read_save_pt_row(
            task_130.device.image, task_130.device.image.copy(), (885, 274, 1200, 310)))

    def test_full_entry_chain_simulation_and_event_packs(self):
        self.assertIn('uk_405_s01', rogue_events.packs_for_world('賽季卡厄思'))
        self.assertIn('uk_404_s01', rogue_events.packs_for_world('天上防護牆'))
        task = make_task(
            'lobby',
            ChaoszeroRogue_RogueWorld='賽季卡厄思',
            ChaoszeroRogue_RogueSeasonDifficulty=8,
            ChaoszeroRogue_RogueSeasonSavePt='170pt',
            ChaoszeroRogue_RogueDreamMode='開啟',
            ChaoszeroRogue_RogueDistortionAdapt=False,
        )
        task.wait_until_still = Mock(return_value=True)
        task.rogue_season_read_team_save_pt = Mock(return_value=180)
        stage = {'page': 'lobby'}

        def sim_click(btn):
            p = stage['page']
            if p == 'lobby':
                stage['page'] = 'season_hub'
                task.device.image = frame('season_hub').copy()
            elif p == 'season_hub':
                stage['page'] = 'season_diff'
                task.device.image = frame('season_diff').copy()
            elif p == 'season_diff':
                cx, cy = (btn.button[0] + btn.button[2]) // 2, (btn.button[1] + btn.button[3]) // 2
                if (cx, cy) == SEASON_DIFF_ENTER:
                    stage['page'] = 'team_on'
                    task.device.image = frame('team_on').copy()
                elif btn.name == 'ROGUE_SEASON_DIFF':
                    task.device.image = paint_glow_at(frame('season_diff'), cy)
            elif p == 'team_on' and btn.name == 'ROGUE_DISTORTION':
                stage['page'] = 'team_off'
                task.device.image = frame('team_off').copy()

        task.device.on_click = sim_click
        self.assertTrue(task.rogue_enter_team(reselect_world=True))
        self.assertEqual(stage['page'], 'team_off')

    def test_s6_season_entry_hub_diff_reroll_and_popups(self):
        # New Season Chaos (關於不朽的假說 / 播種進化) hub, diff, reroll dialog, and popups
        hub_task = make_task('s6_hub')
        self.assertEqual(hub_task._rogue_detect_entry_page(), 'season-hub')
        self.assertTrue(hub_task.rogue_season_hub_appear())
        hub_task._rogue_act_entry_season('season-hub', {'diff_checked': False, 'pt_checked': False, 'target_pt': 0})
        btn = hub_task.device.clicks[-1][1]
        self.assertEqual(((btn[0] + btn[2]) // 2, (btn[1] + btn[3]) // 2), SEASON_HUB_S6_CHAOS)

        # Old season hub stays on the legacy button position
        old_hub = make_task('season_hub')
        old_hub._rogue_act_entry_season('season-hub', {'diff_checked': False, 'pt_checked': False, 'target_pt': 0})
        old_btn = old_hub.device.clicks[-1][1]
        self.assertEqual(((old_btn[0] + old_btn[2]) // 2, (old_btn[1] + old_btn[3]) // 2), SEASON_HUB_CHAOS)

        diff_task = make_task('s6_diff')
        self.assertEqual(diff_task._rogue_detect_entry_page(), 'season-diff')
        self.assertEqual(diff_task.rogue_season_read_save_pt(), 130)
        self.assertEqual(diff_task._season_glow_y(), SEASON_TIER_Y[11])

        dlg_task = make_task('s6_reroll_dialog')
        self.assertIsNotNone(dlg_task.rogue_dialog_point())
        self.assertIsNone(dlg_task.rogue_dialog_hide_point(dlg_task.rogue_dialog_point()))
        self.assertFalse(dlg_task.rogue_season_diff_appear())

        # Normal `再次觀測` modal with `下次登入前不再顯示` ticks the checkbox before confirming
        hide_task = make_task('s6_diff', ChaoszeroRogue_RogueSeasonSavePt='170pt')
        reroll_state = {'pt': 130}
        hide_task.rogue_season_read_save_pt = lambda: reroll_state['pt']

        def on_reroll_modal_click(btn):
            if btn.name == 'ROGUE_SEASON_REROLL':
                hide_task.device.image = frame('s6_reroll_hide_dialog').copy()
            elif btn.name == 'ROGUE_SEASON_REROLL_OK':
                reroll_state['pt'] = 170
                hide_task.device.image = frame('s6_diff').copy()

        hide_task.device.on_click = on_reroll_modal_click
        self.assertTrue(hide_task.rogue_season_reroll_pt(170))
        self.assertEqual(
            [name for name, _ in hide_task.device.clicks],
            ['ROGUE_SEASON_REROLL', 'ROGUE_DIALOG_HIDE', 'ROGUE_SEASON_REROLL_OK'],
        )
        hide_btn = hide_task.device.clicks[1][1]
        self.assertTrue(525 <= (hide_btn[0] + hide_btn[2]) // 2 <= 555)
        self.assertTrue(389 <= (hide_btn[1] + hide_btn[3]) // 2 <= 420)

        for key in ('s6_task_complete', 's6_explore_unlock'):
            t = make_task(key)
            self.assertTrue(t.rogue_season_popup_appear(), key)
            self.assertFalse(t.rogue_guide_appear(), key)
        for key in ('s6_hub', 's6_diff', 'lobby', 'team_on'):
            t = make_task(key)
            self.assertFalse(t.rogue_season_popup_appear(), key)
            self.assertFalse(t.rogue_guide_appear(), key)

        press = Mock()
        press.reached.return_value = True
        g_next = make_task('s6_guide_next')
        self.assertTrue(g_next.rogue_guide_appear())
        self.assertTrue(g_next.handle_rogue_guide(press))
        self.assertEqual(g_next.device.clicks[-1][0], 'ROGUE_GUIDE_NEXT')

        g_ok = make_task('s6_guide_confirm')
        self.assertTrue(g_ok.rogue_guide_appear())
        self.assertTrue(g_ok.handle_rogue_guide(press))
        self.assertEqual(g_ok.device.clicks[-1][0], 'ROGUE_GUIDE_CONFIRM')


class SeasonRunReplayTest(unittest.TestCase):
    def test_season_popups_and_reward_list(self):
        for key in ('pure_white_mem', 'get_card_popup', 'get_buff_popup'):
            task = make_task(key)
            self.assertTrue(task.rogue_season_popup_appear(), key)
        for key in ('reward_list', 'season_map'):
            task = make_task(key)
            self.assertFalse(task.rogue_season_popup_appear(), key)

        reward_task = make_task('reward_list')
        primary = reward_task.rogue_primary_point()
        self.assertIsNotNone(primary)
        self.assertGreater(primary[0], 1000)

    def test_season_map_with_purple_enhancement_badges(self):
        image = frame('season_map')
        nodes = rogue_route.read_nodes(image)
        edges = rogue_route.read_edges(image, nodes)
        self.assertEqual(len(nodes), 13)
        self.assertEqual(len(edges), 14)
        self.assertEqual(nodes[0].kind, rogue_route.KIND_BATTLE)
        elite = [n for n in nodes if n.tier == 5 and n.y < 400]
        self.assertEqual(len(elite), 1)
        self.assertEqual(elite[0].kind, rogue_route.KIND_ELITE)
        plan = rogue_route.plan(nodes, edges=edges)
        self.assertEqual(len(plan), 6)

        # Ensure a merged purple badge on an elite diamond is trimmed cleanly.
        glow = frame('route_glowing_preview').copy()
        badge = image[368 - 55:368 - 10, 341 + 18:341 + 49]
        bhsv = cv2.cvtColor(badge, cv2.COLOR_RGB2HSV).astype(np.int32)
        bmask = (bhsv[:, :, 2] > 60) & (bhsv[:, :, 1] > 40)
        glow[476 - 55 + 5:476 - 10 + 5, 341 + 18 - 6:341 + 49 - 6][bmask] = badge[bmask]
        merged_nodes = rogue_route.read_nodes(glow)
        tier0 = sorted((n for n in merged_nodes if n.tier == 0), key=lambda n: n.y)
        self.assertEqual([n.kind for n in tier0], ['event', 'elite', 'event'])

    def test_engrave_memory_card_stages(self):
        t1 = make_task('engrave_collapsed')
        self.assertEqual(t1.rogue_engrave_stage(), 1)
        t2 = make_task('engrave_expanded')
        self.assertEqual(t2.rogue_engrave_stage(), 2)
        for key in ('season_map', 'mem_choose_1', 'oath_two_cards'):
            self.assertEqual(make_task(key).rogue_engrave_stage(), 0, key)

    def test_memory_card_recognition_reroll_and_selection(self):
        expected_cards = {
            'mem_choose_1': ['記憶：貪婪', '記憶：怨懟', None],
            'mem_choose_2': ['記憶：貪婪', '記憶：渴望', '記憶：金光'],
            'mem_choose_3': ['記憶：女子', '記憶：王國', '記憶：萬花筒'],
            'mem_choose_4_sel': ['記憶：貪婪', '記憶：壓抑', '記憶：金光'],
            'mem_choose_5': ['記憶：喪失', '記憶：王國', '記憶：渴望'],
        }
        expected_reroll = {
            'mem_choose_1': [True, True, True],
            'mem_choose_2': [False, True, True],
            'mem_choose_3': [True, True, True],
            'mem_choose_4_sel': [False, False, False],
            'mem_choose_5': [True, False, False],
        }
        for key, cards in expected_cards.items():
            task = make_task(key)
            task.card_reader = None
            self.assertTrue(task.rogue_memory_choose_appear(), key)
            got = [task.rogue_memory_identify_card(c) for c in (1, 2, 3)]
            self.assertEqual(got, cards, key)
            rerolls = [task.rogue_memory_can_reroll(c) for c in (1, 2, 3)]
            self.assertEqual(rerolls, expected_reroll[key], key)

        press = Mock()
        press.reached.return_value = True

        cx = lambda btn: (btn[0] + btn[2]) // 2
        cy = lambda btn: (btn[1] + btn[3]) // 2

        # Reroll col 1 when target is missing and col 1 still has charges
        t_reroll_1 = make_task('mem_choose_1', ChaoszeroRogue_RogueSeasonMemoryCard='記憶：壓抑')
        t_reroll_1.card_reader = None
        t_reroll_1.core_started = True
        self.assertTrue(t_reroll_1.handle_rogue_memory_choose(press))
        self.assertEqual(t_reroll_1.device.clicks[-1][0], 'ROGUE_MEMORY_REROLL')
        self.assertEqual(cx(t_reroll_1.device.clicks[-1][1]), 320)

        # Skip col 1 (0/4) and reroll col 2 on mem_choose_2
        t_reroll_2 = make_task('mem_choose_2', ChaoszeroRogue_RogueSeasonMemoryCard='記憶：壓抑')
        t_reroll_2.card_reader = None
        t_reroll_2.core_started = True
        self.assertTrue(t_reroll_2.handle_rogue_memory_choose(press))
        self.assertEqual(t_reroll_2.device.clicks[-1][0], 'ROGUE_MEMORY_REROLL')
        self.assertEqual(cx(t_reroll_2.device.clicks[-1][1]), 640)

        # Select matching card (col 2), then confirm when primary button is orange
        t_match = make_task('mem_choose_4_sel', ChaoszeroRogue_RogueSeasonMemoryCard='記憶：壓抑')
        t_match.card_reader = None
        t_match.core_started = True
        self.assertTrue(t_match.handle_rogue_memory_choose(press))
        self.assertTrue(t_match.memory_card_matched)
        self.assertEqual(t_match.memory_selected_col, 2)
        self.assertEqual(t_match.device.clicks[-1][0], 'ROGUE_MEMORY_CARD')
        self.assertEqual(cx(t_match.device.clicks[-1][1]), 640)
        self.assertTrue(t_match.handle_rogue_memory_choose(press))
        self.assertEqual(t_match.device.clicks[-1][0], 'ROGUE_MEMORY_OK')
        self.assertEqual(cx(t_match.device.clicks[-1][1]), 1137)

        # Fallback when target not found and all columns are 0/4
        t_fallback = make_task('mem_choose_4_sel', ChaoszeroRogue_RogueSeasonMemoryCard='記憶：萬花筒')
        t_fallback.card_reader = None
        t_fallback.core_started = True
        self.assertTrue(t_fallback.handle_rogue_memory_choose(press))
        self.assertFalse(t_fallback.memory_card_matched)
        self.assertEqual(t_fallback.memory_selected_col, 1)
        self.assertEqual(t_fallback.device.clicks[-1][0], 'ROGUE_MEMORY_CARD')
        self.assertEqual(cx(t_fallback.device.clicks[-1][1]), 320)
        self.assertTrue(t_fallback.handle_rogue_memory_choose(press))
        self.assertEqual(t_fallback.device.clicks[-1][0], 'ROGUE_MEMORY_OK')

    def test_mandatory_memory_card_combatant_assignment_and_oath_confirm(self):
        press = Mock()
        press.reached.return_value = True
        cy = lambda btn: (btn[1] + btn[3]) // 2

        # Matched memory card -> pick RogueSeasonMemoryMember slot 2, then confirm once orange
        t_ok = make_task(
            'mem_assign_member',
            ChaoszeroRogue_RogueSeasonMemoryMember=2,
            ChaoszeroRogue_RogueSeasonMemoryFallbackMember=3,
        )
        t_ok.memory_card_matched = True
        t_ok.rogue_card_page_record = Mock()
        t_ok.rogue_primary_point = Mock(side_effect=[None, (1137, 669)])
        self.assertTrue(t_ok.handle_rogue_card_reward(press))
        self.assertEqual(t_ok.device.clicks[-1][0], 'ROGUE_MEMORY_ASSIGN_MEMBER')
        self.assertEqual(cy(t_ok.device.clicks[-1][1]), 352)
        self.assertTrue(t_ok.handle_rogue_card_reward(press))
        self.assertEqual(t_ok.device.clicks[-1][0], 'ROGUE_MEMORY_ASSIGN_OK')

        # Unmatched memory card -> pick RogueSeasonMemoryFallbackMember slot 3, then confirm
        t_fb = make_task(
            'mem_assign_member',
            ChaoszeroRogue_RogueSeasonMemoryMember=2,
            ChaoszeroRogue_RogueSeasonMemoryFallbackMember=3,
        )
        t_fb.memory_card_matched = False
        t_fb.rogue_card_page_record = Mock()
        t_fb.rogue_primary_point = Mock(side_effect=[None, (1137, 669)])
        self.assertTrue(t_fb.handle_rogue_card_reward(press))
        self.assertEqual(t_fb.device.clicks[-1][0], 'ROGUE_MEMORY_ASSIGN_MEMBER')
        self.assertEqual(cy(t_fb.device.clicks[-1][1]), 489)
        self.assertTrue(t_fb.handle_rogue_card_reward(press))
        self.assertEqual(t_fb.device.clicks[-1][0], 'ROGUE_MEMORY_ASSIGN_OK')

        # Two Oaths and Floor-2 corridor continuation are handled cleanly by primary button
        for key, min_x in (('oath_two_cards', 1100), ('corridor_continue', 1100)):
            task = make_task(key)
            self.assertFalse(task.rogue_season_popup_appear(), key)
            self.assertFalse(task.rogue_memory_choose_appear(), key)
            self.assertFalse(task.rogue_card_reward_appear(), key)
            self.assertEqual(task.rogue_engrave_stage(), 0, key)
            pt = task.rogue_primary_point()
            self.assertIsNotNone(pt, key)
            self.assertGreater(pt[0], min_x, key)

    def test_sculpt_entry_workshop_popups_and_floor3_transition(self):
        press = Mock()
        press.reached.return_value = True
        center = lambda btn: ((btn[0] + btn[2]) // 2, (btn[1] + btn[3]) // 2)

        # 1. `sculpt_1_entry`: collapsed left card `雕琢記憶` (shards=5), expanded stage 2, and exit when done
        t_entry = make_task('sculpt_1_entry')
        t_entry.card_reader = None
        self.assertEqual(t_entry.rogue_memory_shard_count(), 5)
        self.assertEqual(t_entry.rogue_sculpt_entry_stage(), 1)
        self.assertTrue(t_entry.handle_rogue_sculpt_entry(press))
        self.assertEqual(t_entry.device.clicks[-1][0], 'ROGUE_SCULPT_ENTRY')
        self.assertEqual(center(t_entry.device.clicks[-1][1]), SCULPT_CARD_POINT)

        # When already sculpted (`sculpt_done=True`), choose right-hand `離開` card instead
        t_entry.sculpt_done = True
        self.assertIsNone(t_entry.rogue_option_check_point(SCULPT_EXIT_CARD_POINT[0]))
        self.assertTrue(t_entry.handle_rogue_sculpt_entry(press))
        self.assertEqual(t_entry.device.clicks[-1][0], 'ROGUE_SCULPT_EXIT')
        self.assertEqual(center(t_entry.device.clicks[-1][1]), SCULPT_EXIT_CARD_POINT)

        # Synthetic expanded left card (-44px) + white confirmation checkmark
        expanded_img = frame('sculpt_1_entry').copy()
        expanded_img[510:555, 320:430] = frame('sculpt_1_entry')[554:599, 320:430]
        expanded_img[555:605, 320:430] = 0
        expanded_img[678:698, 458:486] = 245
        t_exp = make_task('sculpt_1_entry')
        t_exp.device.image = expanded_img
        t_exp.card_reader = None
        self.assertEqual(t_exp.rogue_sculpt_entry_stage(), 2)
        self.assertTrue(t_exp.handle_rogue_sculpt_entry(press))
        self.assertEqual(center(t_exp.device.clicks[-1][1]), SCULPT_CONFIRM_POINT)

        # 2. `sculpt_2_workshop`: sculpts using right button (`記憶雕琢`), leaves when shards == 0
        t_work = make_task('sculpt_2_workshop')
        t_work.card_reader = None
        self.assertTrue(t_work.rogue_sculpt_workshop_appear())
        self.assertEqual(t_work.rogue_memory_shard_count(), 5)
        self.assertTrue(t_work.rogue_sculpt_available())
        self.assertTrue(t_work.handle_rogue_sculpt_workshop(press))
        self.assertEqual(t_work.device.clicks[-1][0], 'ROGUE_SCULPT_ACTION')
        self.assertEqual(center(t_work.device.clicks[-1][1]), SCULPT_BTN_POINT)

        zero_shard_img = frame('sculpt_2_workshop').copy()
        zero_shard_img[24:56, 740:795] = frame('sculpt_5_corridor')[24:56, 740:795]
        t_empty = make_task('sculpt_2_workshop')
        t_empty.device.image = zero_shard_img
        t_empty.card_reader = None
        self.assertEqual(t_empty.rogue_memory_shard_count(), 0)
        self.assertFalse(t_empty.rogue_sculpt_available())
        self.assertTrue(t_empty.handle_rogue_sculpt_workshop(press))
        self.assertTrue(t_empty.sculpt_done)
        self.assertEqual(t_empty.device.clicks[-1][0], 'ROGUE_SCULPT_LEAVE')
        self.assertEqual(center(t_empty.device.clicks[-1][1]), SCULPT_LEAVE_POINT)

        # 3. `sculpt_3_compare` & `sculpt_4_popup`: `雕琢成功` banner + center-bottom close/confirm
        for key in ('sculpt_3_compare', 'sculpt_4_popup'):
            task = make_task(key)
            self.assertTrue(task.rogue_season_popup_appear(), key)
        cx, cy = SEASON_POPUP_CLOSE
        self.assertTrue(475 <= cx <= 804 and 640 <= cy <= 694)
        btn_patch = frame('sculpt_3_compare')[cy - 20:cy + 20, cx - 80:cx + 80].astype(int)
        orange_ratio = ((btn_patch[:, :, 0] > 200) & (btn_patch[:, :, 1] > 110)
                        & (btn_patch[:, :, 1] < 185) & (btn_patch[:, :, 2] < 80)).mean()
        self.assertGreater(orange_ratio, 0.5)

        # 4. `sculpt_5_corridor` & `checkpoint_continue`: primary button `結算` / `繼續進行`
        for key in ('sculpt_5_corridor', 'checkpoint_continue'):
            task = make_task(key)
            pt = task.rogue_primary_point()
            self.assertIsNotNone(pt, key)
            self.assertGreater(pt[0], 1100, key)

        # 5. `floor2_end_memory_end`: `為記憶的盡頭` detected (no false match elsewhere)
        t_end = make_task('floor2_end_memory_end')
        self.assertTrue(t_end.rogue_memory_end_appear())
        for key in ('sculpt_5_corridor', 'checkpoint_continue', 'oath_two_cards'):
            self.assertFalse(make_task(key).rogue_memory_end_appear(), key)

        # 6. `floor2_end_map`: 2D preview diamonds stay classified without errors
        map_img = frame('floor2_end_map')
        self.assertEqual(rogue_route.icon_kind(map_img, 477, 260), rogue_route.KIND_REST)
        self.assertEqual(rogue_route.icon_kind(map_img, 641, 476), rogue_route.KIND_BEACON)

    def test_season_safe_area_detection_and_meditate_disabled(self):
        t_rest = make_task('season_rest')
        self.assertTrue(t_rest.rogue_rest_appear())
        self.assertFalse(t_rest.rogue_meditate_available())
        self.assertIsNotNone(t_rest.rogue_secondary_point())

        for unknown_name in ('unknown_224002.png', 'unknown_224006.png', 'unknown_224011.png'):
            path = Path('log/rogue_pages') / unknown_name
            if path.exists():
                t_unknown = make_task('season_rest')
                t_unknown.device.image = cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)
                self.assertTrue(t_unknown.rogue_rest_appear(), unknown_name)
                self.assertFalse(t_unknown.rogue_meditate_available(), unknown_name)

        # Ensure non-rest screenshots do not false-match at similarity=0.82
        for key in ('season_map', 'sculpt_2_workshop', 'reward_list', 'oath_two_cards'):
            self.assertFalse(make_task(key).rogue_rest_appear(), key)

        # Shop truck feature (`ROGUE_REST_SHOP`) across all 6 swaying frames vs non-shop frames
        press = Mock()
        press.reached.return_value = True

        def setup_shop_task(frame_key):
            t = make_task(frame_key)
            t.shop_cooldown = Mock()
            t.shop_cooldown.reached.return_value = True
            t.shop_retry = 0
            t.remove_done = 0
            t.rogue_shop_remove_needed = Mock(return_value=True)
            t.rogue_delete_times = Mock(return_value=3)
            t.equipment = Mock()
            t.equipment.shop_target_slots.return_value = []
            return t

        for i in range(1, 7):
            key = f'season_rest_shop_{i}'
            t_shop = setup_shop_task(key)
            self.assertTrue(t_shop.rogue_rest_appear(), key)
            self.assertTrue(t_shop.rogue_meditate_available(), key)
            self.assertTrue(t_shop.rogue_visit_rest_shop(press), key)
            self.assertEqual(t_shop.device.clicks[-1][0], 'ROGUE_REST_SHOP')
            btn = t_shop.device.clicks[-1][1]
            cx = (btn[0] + btn[2]) // 2
            cy = (btn[1] + btn[3]) // 2
            self.assertTrue(400 <= cx <= 650 and 140 <= cy <= 280, (key, cx, cy))

        t_noshop = setup_shop_task('season_rest')
        self.assertFalse(t_noshop.rogue_visit_rest_shop(press))
        for unknown_name in ('unknown_224002.png', 'unknown_224006.png', 'unknown_224011.png'):
            path = Path('log/rogue_pages') / unknown_name
            if path.exists():
                t_unk = setup_shop_task('season_rest')
                t_unk.device.image = cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)
                self.assertFalse(t_unk.rogue_visit_rest_shop(press), unknown_name)

    def test_flash_card_picker_with_per_character_rows(self):
        task = make_task('flash_card_rows')
        self.assertTrue(task.rogue_flash_card_appear())
        points = task.rogue_flash_card_points()
        self.assertEqual(len(points), 6)
        self.assertEqual([p[0] for p in points[:2]], [449, 664])
        self.assertTrue(all(p[4] >= 188 for p in points[:2]))
        self.assertEqual(len(task._flash_points_merged()), 6)

        med_path = Path('log/rogue_card_pages/meditate/231840.png')
        if med_path.exists():
            t_med = make_task('flash_card_rows')
            t_med.device.image = cv2.cvtColor(cv2.imread(str(med_path)), cv2.COLOR_BGR2RGB)
            t_med.card_reader = None
            t_med.rogue_spark_filter = lambda: {'一縷光芒': ['3']}
            t_med.rogue_member_spark_cards = lambda: None
            t_med.meditate_pending = ['一縷光芒']
            picked = t_med.rogue_meditate_card()
            self.assertIsNotNone(picked)
            self.assertEqual(picked[1], '一縷光芒')
            self.assertGreaterEqual(picked[2], 0.60)

    def test_neutral_choose_card_reward_skips(self):
        from module.base.timer import Timer

        task = make_task('card_reward_choose')
        task.rogue_card_page_record = Mock()
        task.tap_point = Mock()
        press = Timer(0)
        self.assertTrue(task.rogue_card_reward_appear())
        self.assertTrue(task.handle_rogue_card_reward(press))
        task.tap_point.assert_called_once_with(1131, 669, name='ROGUE_SECONDARY')

    def test_memory_evolve_popup_confirmed(self):
        from module.chaoszero.rogue.task import ROGUE_MEMORY_EVOLVE, SEASON_POPUP_CLOSE

        task = make_task('memory_evolve')
        self.assertTrue(task.rogue_season_popup_appear())
        x1, y1, x2, y2 = ROGUE_MEMORY_EVOLVE.button
        cx, cy = SEASON_POPUP_CLOSE
        self.assertTrue(x1 <= cx <= x2 and y1 <= cy <= y2)

    def test_defeat_tip_settlement_page_detected_and_advances(self):
        task = make_task('defeat_tip')
        point = task.rogue_purple_point()
        self.assertIsNotNone(point)
        self.assertEqual(task.rogue_settlement_page(), 'result')

    def test_memory_reroll_clears_click_record_only_when_screen_changes(self):
        press = Mock()
        press.reached.return_value = True
        task = make_task('mem_choose_1', ChaoszeroRogue_RogueSeasonMemoryCard='記憶：壓抑')
        task.core_started = True
        task.rogue_memory_identify_card = Mock(return_value='記憶：王國')
        task.rogue_memory_can_reroll = Mock(side_effect=[True, False, False])
        task.device.click_record_clear = Mock()

        self.assertTrue(task.handle_rogue_memory_choose(press))
        self.assertEqual(task.device.click_record_clear.call_count, 1)

        # Repeating on an identical frozen frame preserves the record so watchdog still works.
        task.rogue_memory_can_reroll = Mock(side_effect=[True, False, False])
        self.assertTrue(task.handle_rogue_memory_choose(press))
        self.assertEqual(task.device.click_record_clear.call_count, 1)

        # Once the frame updates after a real reroll, history clears again.
        changed = task.device.image.copy()
        changed[0, 0] ^= 255
        task.device.image = changed
        task.rogue_memory_can_reroll = Mock(side_effect=[False, True, False])
        self.assertTrue(task.handle_rogue_memory_choose(press))
        self.assertEqual(task.device.click_record_clear.call_count, 2)

    def test_disaster_mode_entry_switches_tab_and_skips_reroll_dream_and_distortion(self):
        from module.chaoszero.assets import ROGUE_DISASTER_TEAM_BADGE, ROGUE_DISASTER_TEAM_TITLE
        from module.chaoszero.rogue.entry import (
            SEASON_TAB_DISASTER_AREA,
            SEASON_TAB_NORMAL_AREA,
        )

        # Build synthetic Disaster diff & Disaster team frames from bundled fixtures & assets.
        diff_normal = frame('s6_diff').copy()
        diff_disaster = diff_normal.copy()
        x1, y1, x2, y2 = SEASON_TAB_NORMAL_AREA
        diff_disaster[y1:y2, x1:x2] = (15, 5, 10)
        x1, y1, x2, y2 = SEASON_TAB_DISASTER_AREA
        diff_disaster[y1:y2, x1:x2] = (212, 166, 198)

        team_disaster = np.zeros((720, 1280, 3), dtype=np.uint8)
        for btn in (ROGUE_DISASTER_TEAM_TITLE, ROGUE_DISASTER_TEAM_BADGE):
            btn.ensure_template()
            bx1, by1, bx2, by2 = btn.area
            team_disaster[by1:by2, bx1:bx2] = btn.image

        task = make_task(
            's6_hub',
            ChaoszeroRogue_RogueSeasonDifficulty='災害',
            ChaoszeroRogue_RogueSeasonSavePt='170pt',
            ChaoszeroRogue_RogueDreamMode='開啟',
            ChaoszeroRogue_RogueDistortionAdapt=True,
        )
        task.rogue_dream_set = Mock(side_effect=AssertionError('Disaster mode locks Dream Mode'))
        task.rogue_distortion_set = Mock(side_effect=AssertionError('Disaster mode has no Distortion Adaptation'))
        task.rogue_season_reroll_pt = Mock(side_effect=AssertionError('Disaster mode needs no reroll'))
        task.rogue_season_read_team_save_pt = Mock(side_effect=AssertionError('Disaster mode has fixed 180pt'))

        def on_click(button):
            if button.name == 'ROGUE_SEASON_CHAOS':
                task.device.image = diff_normal.copy()
            elif button.name == 'ROGUE_SEASON_TAB_DISASTER':
                task.device.image = diff_disaster.copy()
            elif button.name == 'ROGUE_SEASON_ENTER':
                task.device.image = team_disaster.copy()

        task.device.on_click = on_click
        self.assertTrue(task.rogue_enter_team(timeout=15))
        names = [name for name, _ in task.device.clicks]
        self.assertEqual(names, ['ROGUE_SEASON_CHAOS', 'ROGUE_SEASON_TAB_DISASTER', 'ROGUE_SEASON_ENTER'])
        self.assertTrue(task.rogue_disaster_team_appear())
        self.assertTrue(task.rogue_team_appear())

        # Switching back to Normal mode (tier 8) when screen starts on Disaster tab clicks 一般 tab first.
        task_norm = make_task('s6_diff', ChaoszeroRogue_RogueSeasonDifficulty=8)
        task_norm.device.image = diff_disaster.copy()
        task_norm.wait_until_still = Mock(return_value=True)

        def on_click_norm(button):
            if button.name == 'ROGUE_SEASON_TAB_NORMAL':
                task_norm.device.image = paint_glow_at(diff_normal.copy(), SEASON_TIER_Y[8])

        task_norm.device.on_click = on_click_norm
        self.assertTrue(task_norm.rogue_season_difficulty_set(8))
        self.assertEqual([name for name, _ in task_norm.device.clicks], ['ROGUE_SEASON_TAB_NORMAL'])


if __name__ == '__main__':
    unittest.main()
