"""Offline unit tests for 雷索纳斯「冬之塔」logic, detectors, and task state loop."""

import unittest
from unittest import mock

import numpy as np

from module.config.server import set_server
set_server('resonance')

from module.resonance import assets
from module.resonance import winter_tower as wt_mod
from module.resonance import winter_tower_logic as wt


def _blank_frame(fill=20):
    return np.full((720, 1280, 3), fill, dtype=np.uint8)


class TestWinterTowerGraphAndStrategy(unittest.TestCase):
    def test_find_reachable_respects_walls_and_overrides(self):
        grid = [['floor'] * 8 for _ in range(8)]
        for r in range(8):
            grid[r][3] = 'wall'
        grid[2][2] = 'entity'
        grid[2][4] = 'entity'
        grid[0][0] = 'player'

        walk, touch = wt.find_reachable(grid, (0, 0))
        self.assertIn((2, 2), touch)
        self.assertNotIn((2, 2), walk)
        self.assertNotIn((2, 4), touch)

        # Adding an extra_walkable cell opens paths through it; extra_blocked blocks floor
        walk2, touch2 = wt.find_reachable(grid, (0, 0), extra_walkable={(2, 2)}, extra_blocked={(0, 1)})
        self.assertIn((2, 2), walk2)
        self.assertNotIn((0, 1), touch2)

    def test_estimate_combat_outcome(self):
        # Weak skeleton: 128 HP, 33 ATK, 15 DEF vs 78 ATK, 40 DEF, 360 HP
        weak = wt.estimate_combat_outcome(78, 40, 360, 128, 33, 15)
        self.assertTrue(weak['safe'])
        self.assertTrue(weak['winnable'])
        self.assertEqual(weak['est_hp_loss'], 0)

        # Thundercloud boss at low HP/stats: 1500 HP, 68 ATK, 31 DEF vs 67 ATK, 37 DEF, 190 HP
        hard = wt.estimate_combat_outcome(67, 37, 190, 1500, 68, 31, orb_count=0)
        self.assertFalse(hard['safe'])
        self.assertFalse(hard['winnable'])

        # Same boss powered up (78 ATK, 40 DEF, 360 HP, 4 orbs) -> winnable!
        geared = wt.estimate_combat_outcome(78, 40, 360, 1500, 68, 31, orb_count=4)
        self.assertTrue(geared['winnable'])

    def test_pick_best_magic_card_priority(self):
        cards = [
            {'row': 0, 'col': 0, 'cx': 190, 'cy': 209, 'thumbs': 300, 'heal': 0, 'shield': 0, 'atk': 0, 'combo': False},
            {'row': 0, 'col': 1, 'cx': 498, 'cy': 209, 'thumbs': 0, 'heal': 0, 'shield': 90, 'atk': 0, 'combo': False},
            {'row': 1, 'col': 1, 'cx': 498, 'cy': 290, 'thumbs': 0, 'heal': 20, 'shield': 0, 'atk': 0, 'combo': False},
            {'row': 2, 'col': 0, 'cx': 190, 'cy': 370, 'thumbs': 0, 'heal': 45, 'shield': 0, 'atk': 30, 'combo': True},
        ]
        # Low HP: pick combo heal+ATK (灵鸟夜曲·红) over plain heal or thumbs
        low = wt.pick_best_magic_card(cards, hp_ratio=0.50, enemy_is_tough=True, orb_count=4)
        self.assertEqual((low['row'], low['col']), (2, 0))

        # Full HP: pick weakness thumbs-up card (火之斩击)
        high = wt.pick_best_magic_card(cards, hp_ratio=0.95, enemy_is_tough=False, orb_count=3)
        self.assertEqual((high['row'], high['col']), (0, 0))

        # No utility/weakness card with few orbs on easy enemy -> conserve orbs
        plain = [{'row': 0, 'col': 0, 'cx': 190, 'cy': 209, 'thumbs': 0, 'heal': 0, 'shield': 0, 'atk': 0, 'combo': False}]
        self.assertIsNone(wt.pick_best_magic_card(plain, hp_ratio=0.95, enemy_is_tough=False, orb_count=2))

    def test_decide_floating_menu_action(self):
        hud = {'atk': 78, 'def': 40, 'hp': 360, 'hp_ratio': 1.0, 'soul': 100, 'orbs': 3,
               'keys': {'bronze': 0, 'blood': 0, 'master': 1}}

        # Never warp backwards via bonfire; DO warp forward
        self.assertEqual(wt.decide_floating_menu_action(['传送至深度1', '离开'], {}, hud, 3, 4), ('leave', 1))
        self.assertEqual(wt.decide_floating_menu_action(['传送至深度4', '离开'], {}, hud, 1, 4), ('click', 0))

        # Safe vs unsafe monster
        weak_enc = {'is_enemy': True, 'hp': 120, 'atk': 42, 'def': 12}
        boss_enc = {'is_enemy': True, 'hp': 1500, 'atk': 68, 'def': 31}
        self.assertEqual(wt.decide_floating_menu_action(['战斗', '离开'], weak_enc, hud, 4, 4, False), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['战斗', '离开'], boss_enc, hud, 4, 4, False), ('leave', 1))
        self.assertEqual(wt.decide_floating_menu_action(['战斗', '离开'], boss_enc, hud, 4, 4, True), ('click', 0))

        # Fountain: skip at full HP, drink at 50% HP with >= 40 souls, skip with < 40 souls
        self.assertEqual(wt.decide_floating_menu_action(['使用泉水·40魂', '离开'], {}, hud, 4, 4), ('leave', 1))
        low_hud = dict(hud, hp=150, hp_ratio=0.45, soul=60)
        self.assertEqual(wt.decide_floating_menu_action(['使用泉水·40魂', '离开'], {}, low_hud, 4, 4), ('click', 0))
        poor_hud = dict(low_hud, soul=20)
        self.assertEqual(wt.decide_floating_menu_action(['使用泉水·40魂', '离开'], {}, poor_hud, 4, 4), ('leave', 1))

        # Locked door key check
        self.assertEqual(wt.decide_floating_menu_action(['开门·消耗古铜钥匙1', '离开'], {}, hud, 4, 4), ('leave', 1))
        self.assertEqual(wt.decide_floating_menu_action(['打开宝箱·消耗万能钥匙1', '离开'], {}, hud, 4, 4), ('click', 0))

        # Angel & Mabel NPC menus: buy/train when rich, leave when poor (even if 交谈 OCR has noise)
        npc_opts = ['交i谈', '魔法研修', '购买道', '锻造', '离开']
        self.assertEqual(wt.decide_floating_menu_action(npc_opts, {}, hud, 5, 5), ('click', 1))
        self.assertEqual(wt.decide_floating_menu_action(npc_opts, {}, dict(hud, soul=20), 5, 5), ('leave', 4))

    def test_choose_next_board_target_priorities(self):
        grid = [['floor'] * 8 for _ in range(8)]
        grid[0][0] = 'stairs'
        grid[0][1] = 'player'
        grid[0][3] = 'entity'
        grid[1][2] = 'bonfire_unlit'
        grid[2][2] = 'lever'
        grid[3][3] = 'portal_open'
        fmem = wt_mod._new_floor_mem()
        hud = {'atk': 80, 'def': 50, 'hp': 360, 'hp_ratio': 1.0, 'soul': 100, 'orbs': 2}

        # 1. Unlit bonfire beats entity/lever/portal on frontier floor
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 5, 5, fmem, hud), (1, 2, 'bonfire_light'))
        fmem['done'].add((1, 2))
        # 2. Unvisited entity beats lever/portal
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 5, 5, fmem, hud), (0, 3, 'explore_entity'))
        fmem['done'].add((0, 3))
        # 3. Lever beats portal
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 5, 5, fmem, hud), (2, 2, 'pull_lever'))
        fmem['done'].add((2, 2))
        # 4. Open portal advances (never down-stairs at (0, 0))
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 5, 5, fmem, hud), (3, 3, 'portal_advance'))

        # 5. Blocked portal -> challenge easiest deferred boss/gatekeeper
        grid[3][3] = 'portal_closed'
        grid[0][4] = 'entity'
        fmem['deferred_enemies'][(0, 4)] = {'hp': 1800, 'atk': 82, 'def': 38}
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 5, 5, fmem, hud), (0, 4, 'fight_boss_or_gatekeeper'))

        # 6. Respawn climb-back (`depth < deepest_depth`): prefers lit bonfire warp or open portal
        grid[3][3] = 'portal_open'
        grid[1][2] = 'bonfire_lit'
        fmem2 = wt_mod._new_floor_mem()
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 1, 5, fmem2, hud), (1, 2, 'bonfire_warp'))
        fmem2['done'].add((1, 2))
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 1, 5, fmem2, hud), (3, 3, 'portal_climb'))


class TestWinterTowerVisionDetectors(unittest.TestCase):
    def test_combat_state_and_break(self):
        img = _blank_frame(20)
        self.assertIsNone(wt.combat_state(img))
        self.assertFalse(wt.is_break_active(img))

        img[625:668, 1020:1120] = (105, 65, 75)
        self.assertEqual(wt.combat_state(img), 'animating')

        img[625:668, 1020:1120] = (156, 76, 84)
        self.assertEqual(wt.combat_state(img), 'ready')

        img[505:512, 1135:1245] = (148, 82, 76)
        self.assertTrue(wt.is_break_active(img))

    def test_count_orbs_in_and_out_of_combat(self):
        img = _blank_frame(26)
        # Out of combat: slots at y=464..500
        img[464:500, 1022:1058] = (90, 90, 90)
        img[464:500, 1067:1103] = (90, 90, 90)
        self.assertEqual(wt.count_orbs(img), 2)

        # In combat: slots at y=275..311
        img[625:668, 1020:1120] = (156, 76, 84)
        img[275:311, 1022:1058] = (95, 95, 95)
        self.assertEqual(wt.count_orbs(img), 1)

    def test_should_equip_comparison_pills(self):
        img = _blank_frame(30)
        # Green upgrade pill on right card -> True
        img[240:265, 920:1010] = (40, 165, 80)
        self.assertTrue(wt.should_equip_comparison(img))

        # Red downgrade pill on right card -> False
        img2 = _blank_frame(30)
        img2[240:265, 920:1010] = (180, 50, 55)
        self.assertFalse(wt.should_equip_comparison(img2))

    def test_floating_menu_and_bottom_dialog_and_combat_items(self):
        img = _blank_frame(30)
        self.assertIsNone(wt.detect_floating_menu(img))
        self.assertFalse(wt.detect_bottom_dialog(img))
        self.assertFalse(wt.detect_combat_items_modal(img))

        # Draw floating pink menu rectangle on board
        img[260:263, 640:820] = (175, 70, 115)
        img[360:363, 640:820] = (175, 70, 115)
        menu = wt.detect_floating_menu(img)
        self.assertIsNotNone(menu)
        self.assertEqual(len(menu['rows']), 2)

        # Bottom dialog pink border (spans full screen width)
        img_d = _blank_frame(30)
        img_d[550:555, 30:1250] = (175, 70, 115)
        self.assertTrue(wt.detect_bottom_dialog(img_d))

        # Combat items modal pink borders (1-item and 2-item heights, inside combat)
        img_ci = _blank_frame(30)
        img_ci[625:668, 1020:1120] = (156, 76, 84)
        img_ci[170:175, 275:995] = (175, 70, 115)
        img_ci[548:553, 275:995] = (175, 70, 115)
        self.assertFalse(wt.detect_bottom_dialog(img_ci))
        ci = wt.detect_combat_items_modal(img_ci)
        self.assertIsNotNone(ci)
        self.assertEqual(ci['use_xy'], (936, 305))
        self.assertEqual(ci['leave_xy'], (924, 518))


class TestWinterTowerTaskLoop(unittest.TestCase):
    def _make_task(self):
        task = wt_mod.ResonanceWinterTower.__new__(wt_mod.ResonanceWinterTower)
        task.config = mock.MagicMock()
        task.config.ResonanceWinterTower_UseClarityItem = 'none'
        task.config.ResonanceWinterTower_RestartNewRun = False
        task.device = mock.MagicMock()
        task.device.image = _blank_frame(20)
        return task

    def test_absent_event_tab_skips_cleanly(self):
        task = self._make_task()
        task.ui_ensure = mock.MagicMock()
        task.ui_goto_main = mock.MagicMock()
        task._open_winter_tower_hub = mock.MagicMock(return_value=False)

        task.run()
        task.ui_goto_main.assert_called_once()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_clarity_shortage_schedules_recovery_wait(self):
        task = self._make_task()
        task.ui_ensure = mock.MagicMock()
        task.ui_goto_main = mock.MagicMock()
        task._open_winter_tower_hub = mock.MagicMock(return_value=True)
        task._enter_winter_tower = mock.MagicMock(return_value=('no_clarity', 302))

        task.run()
        task.ui_goto_main.assert_called_once()
        task.config.task_delay.assert_called_once_with(minute=302)

    def test_magic_modal_rejects_resisted_low_damage_spell(self):
        task = self._make_task()
        state = {
            'combat': {
                'last_no_spell_orbs': -1,
                'items_checked_empty': False,
                'slash_dmg': 60,
                'last_orbs': 3,
                'turn_count': 2,
                'selected_card': {
                    'row': 2, 'col': 1, 'cx': 498, 'cy': 370,
                    'thumbs': 0, 'heal': 0, 'shield': 0, 'atk': 0, 'combo': True,
                },
            }
        }
        with mock.patch.object(wt_mod, 'read_magic_damage', return_value=36):
            task._handle_magic_modal(state)
        # Must close magic modal (assets.WINTER_TOWER_MAGIC_MODAL) and cache orb count
        task.device.click.assert_called_once_with(assets.WINTER_TOWER_MAGIC_MODAL)
        self.assertEqual(state['combat']['last_no_spell_orbs'], 3)

    def test_deferred_enemy_not_marked_done_when_ocr_misses(self):
        task = self._make_task()
        state = {
            'current_depth': 5,
            'deepest_depth': 5,
            'floors': {},
            'combat': wt_mod._new_combat_ctx(),
            'pending_target': (2, 2, 'explore_entity', (2, 1)),
        }
        menu = {'x1': 560, 'y1': 200, 'x2': 720, 'y2': 290, 'rows': [(640, 224), (640, 268)], 'row_h': 44.0}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['战斗', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'is_enemy': False}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value={'depth': 5, 'hp': 180, 'hp_ratio': 0.50, 'atk': 82, 'def': 59, 'soul': 200, 'orbs': 3, 'keys': {}}):
            task._handle_floating_menu(state, menu)
        fmem = state['floors'][5]
        self.assertIn((2, 2), fmem['deferred_enemies'])
        self.assertNotIn((2, 2), fmem['done'])

    def test_corridor_tile_without_brickwork_not_added_to_walls(self):
        task = self._make_task()
        img = _blank_frame(35)
        task.device.image = img
        grid = [['floor'] * 8 for _ in range(8)]
        grid[6][5] = 'player'
        grid[3][3] = 'entity'
        state = {
            'current_depth': 5,
            'deepest_depth': 5,
            'frontier_deaths': 0,
            'floors': {5: wt_mod._new_floor_mem()},
            'pending_target': (3, 3, 'explore_entity', (6, 5)),
            'prev_board': img[int(wt.BOARD_Y0):wt.BOARD_Y1, int(wt.BOARD_X0):wt.BOARD_X1].copy(),
            'still_frames': 2,
            'last_keys': (1, 1, 2),
            'want_bag_heal': False,
            'bag_heal_empty': False,
            'stall': wt_mod.Timer(90).start(),
        }
        state['floors'][5]['attempts'][(3, 3)] = 1
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value={
            'depth': 5, 'hp': 200, 'max_hp': 360, 'hp_ratio': 0.55,
            'atk': 87, 'def': 59, 'soul': 195, 'obs_soul': 15, 'orbs': 3,
            'keys': {'bronze': 1, 'blood': 1, 'master': 2},
        }), mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (6, 5))), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}):
            task._step_board_explore(state)
        fmem = state['floors'][5]
        self.assertIn((3, 3), fmem['done'])
        self.assertNotIn((3, 3), fmem['walls'])

    def test_config_and_i18n_wiring(self):
        import json
        from algs import AlGS
        from module.config.config_manual import ManualConfig

        self.assertTrue(hasattr(AlGS, 'resonance_winter_tower'))
        self.assertIn('ResonanceWinterTower', ManualConfig.SCHEDULER_PRIORITY)

        with open('module/config/argument/args.json', encoding='utf-8') as f:
            args_data = json.load(f)
        self.assertIn('ResonanceWinterTower', args_data)
        self.assertIn('UseClarityItem', args_data['ResonanceWinterTower']['ResonanceWinterTower'])
        self.assertIn('RestartNewRun', args_data['ResonanceWinterTower']['ResonanceWinterTower'])

        for lang in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            with open(f'module/config/i18n/{lang}.json', encoding='utf-8') as f:
                i18n = json.load(f)
            self.assertIn('ResonanceWinterTower', i18n['Task'])
            self.assertIn('ResonanceWinterTower', i18n)


if __name__ == '__main__':
    unittest.main()
