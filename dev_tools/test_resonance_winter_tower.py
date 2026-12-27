"""Offline unit tests for 雷索纳斯「冬之塔」logic, detectors, and task state loop."""

import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from module.config.server import set_server
set_server('resonance')

from module.resonance import assets
from module.resonance import winter_tower as wt_mod
from module.resonance import winter_tower_logic as wt


def _blank_frame(fill=20):
    return np.full((720, 1280, 3), fill, dtype=np.uint8)


class TestWinterTowerScreenshots(unittest.TestCase):
    # Lossless board-only crops. '?' marks occluded cells or ambiguous sprite edges.
    boards = {
        'fresh_batch3_end': '.....#+O .N##=#.# .#.#..-C .#.###=# .#...#.L .###.#.# ...#..@# #.B#f###',
        '34_depth2':        '#.#...@S #.#-#### #...#... #.###.#. #.-.#... ###=#=#. #-..C.#A #O#####L',
        '104_depth3_clean':  '###L.#X# AEE#+..# A#A#D#+# T#T+E#T# ######E# ++EC.#D# @b##+#+# S#N+KE+#',
        '154_depth4_clean':  '###X#### #A#.T#+# #T#T+#+# #E#GG#E# #D#D##D# U.F.EKA+ #ET@E.E# #K#S.+.L',
        '232_d5_live_now':   'S...#LAE #.E@#+E+ +TE###D# E#++..EF +#D##### E#..K+.X +#.N..-# T#+.#+T#',
        '243_d6_now':        '.#.XAT## .#TGG?#L .#GGGG#@ .#TGG.#. ..#=##.. #=#.F#=# .....#.. ..CS....',
        'live_d7':           'S#.L#TTT .#.##TAT @#.##AEA C#.###=# -#....-# .###=#.# .C...#-O .#######',
        'live_end_12':       'A#+##### T#+EC..O A#D###.# ETE#...# ET##=#.# A#..f#.# #@.N##.# S..#L..#',
        'live_end_11':       'T+TX#.L# +-.-#@#. GGG.#.#. GGG##.#. #=##..#. ...#=#.. ....F#=# S.C-....',
        'live_end_17':       '###X#### #+#.T#+# #+#GG#A# #+#GG#+# #D#D##D# #.F-.K.# .K#@K#++ ++#S.#.L',
        'live_d11':          '##O##### ......L# ##....## #+.##.#. ...f.... .##PT##. .U#..C#. ###@S.##',
        'live_d12':          'S##+EA+# @N##.#+# .#TT+#E# ???????? .#.....# .#=###.# .-.#.-.# ###L.#O#',
    }

    @staticmethod
    def frame(name):
        crop = wt.load_image(str(Path(__file__).parent / 'fixtures' / 'resonance' / 'winter_tower' / (name + '.png')))
        image = _blank_frame()
        image[9:711, 294:986] = crop
        return image

    def test_board_cells(self):
        kinds = dict(zip('@#.OXSLBbD=C-TAK+ENFfUGP', (
            'player', 'wall', 'floor', 'portal_open', 'portal_closed', 'stairs', 'lever',
            'bonfire_lit', 'bonfire_unlit', 'door', 'door_open', 'corpse', 'blood', 'chest',
            'book', 'key', 'pickup', 'enemy', 'npc', 'fountain', 'dry_fountain', 'altar', 'boss', 'pit',
        )))
        for name, expected in self.boards.items():
            with self.subTest(name=name):
                grid, player = wt.classify_board(self.frame(name))
                self.assertEqual(player, divmod(expected.replace(' ', '').index('@'), 8))
                for r, row in enumerate(expected.split()):
                    self.assertEqual(len(row), 8)
                    for c, symbol in enumerate(row):
                        if symbol != '?':
                            self.assertEqual(grid[r][c], kinds[symbol], (name, r, c))

    def test_portal_routes(self):
        grid, pos = wt.classify_board(self.frame('fresh_batch3_end'))
        self.assertEqual(wt.choose_next_board_target(grid, pos, 1, 1, {'done': {(7, 2)}}, {})[:2], (0, 6))
        grid, pos = wt.classify_board(self.frame('diag_step_0_6'))
        self.assertIn((0, 7), wt.find_reachable(grid, pos)[1])
        grid, pos = wt.classify_board(self.frame('live_d7'))
        self.assertNotIn((6, 7), wt.find_reachable(grid, pos)[1])
        self.assertIn((6, 7), wt.find_reachable(grid, pos, extra_walkable={(3, 0), (6, 1)})[1])
        grid, pos = wt.classify_board(self.frame('live_d11'))
        self.assertIn((0, 2), wt.find_reachable(grid, pos)[1])

    def test_entry_banner_and_challenge_menu(self):
        task = wt_mod.ResonanceWinterTower.__new__(wt_mod.ResonanceWinterTower)
        task.device = mock.Mock(image=self.frame('live_d12'))
        self.assertEqual(task._step_board_explore({}), 'settling')
        task.device.click.assert_not_called()
        menu = wt.detect_floating_menu(self.frame('live_end_23'))
        self.assertEqual(len(menu['rows']), 1)
        self.assertTrue(635 < menu['rows'][0][0] < 810)

    def test_crimson_wall_misclassification_p0_1(self):
        # Depth 22 (`v2_batchV26_end.png`): candle-lit stone wall F7=(6,5) must be `wall` while E6=(5,4) stays `fountain`.
        g22, p22 = wt.classify_board(self.frame('d22_crimson_f7_wall'))
        self.assertEqual(p22, (2, 0))
        self.assertEqual(g22[6][5], 'wall')
        self.assertEqual(g22[5][4], 'fountain')
        self.assertEqual(g22[1][0], 'lever')
        self.assertEqual(g22[7][2], 'bonfire_lit')
        g22_sim = [list(r) for r in g22]
        g22_sim[2][0] = 'floor'
        g22_sim[6][4] = 'player'
        wd22, td22 = wt.find_reachable(g22_sim, (6, 4))
        self.assertNotIn((6, 5), wd22)
        self.assertNotIn((6, 5), td22)
        self.assertIn((5, 4), td22)

        # Depth 23 (`v2_live_d23.png`): stone wall H6=(5,7) must be `wall`; raw frame has no player (must wait),
        # while simulated H7=(6,7) start neither traverses nor targets H6=(5,7).
        g23, p23 = wt.classify_board(self.frame('d23_crimson_h6_wall'))
        self.assertIsNone(p23)
        self.assertEqual(g23[5][7], 'wall')
        self.assertEqual(g23[7][7], 'lever')
        self.assertEqual(g23[7][0], 'portal_open')
        g23_sim = [list(r) for r in g23]
        g23_sim[6][7] = 'player'
        wd23, td23 = wt.find_reachable(g23_sim, (6, 7))
        self.assertNotIn((5, 7), wd23)
        self.assertNotIn((5, 7), td23)
        hud23 = {'depth': 23, 'hp': 630, 'max_hp': 630, 'hp_ratio': 1.0, 'atk': 286, 'def': 175, 'soul': 3541, 'keys': {}}
        tgt23 = wt.choose_next_board_target(g23_sim, (6, 7), 23, 23, wt_mod._new_floor_mem(), hud23)
        self.assertIsNotNone(tgt23)
        self.assertNotEqual(tgt23[:2], (5, 7))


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

    def test_floor_memory_confirms_changes_and_preserves_underfoot(self):
        floor = wt_mod._new_floor_mem()
        grid = [['floor'] * 8 for _ in range(8)]
        grid[1][1], grid[1][2] = 'bonfire_lit', 'door'
        self.assertTrue(wt.update_floor_tiles(floor, grid, (1, 0)))
        floor['locked_doors'].add((1, 2))
        floor['skipped'].add((1, 2))
        floor['attempts'][(1, 2)] = 2
        grid[1][1], grid[1][2] = 'player', 'door_open'
        self.assertFalse(wt.update_floor_tiles(floor, grid, (1, 1)))
        self.assertIn((1, 2), floor['locked_doors'])
        self.assertTrue(wt.update_floor_tiles(floor, grid, (1, 1)))
        self.assertEqual(floor['tiles'][(1, 1)], 'bonfire_lit')
        self.assertNotIn((1, 2), floor['locked_doors'])
        self.assertNotIn((1, 2), floor['skipped'])
        self.assertNotIn((1, 2), floor['attempts'])
        grid[1][2] = 'enemy'
        self.assertFalse(wt.update_floor_tiles(floor, grid, (1, 1)))
        grid[1][2] = 'door_open'
        self.assertTrue(wt.update_floor_tiles(floor, grid, (1, 1)))
        self.assertEqual(floor['tiles'][(1, 2)], 'door_open')

    def test_only_proven_crossings_become_walkable(self):
        floor = wt_mod._new_floor_mem()
        grid = [['wall'] * 8 for _ in range(8)]
        grid[0][:3] = ['floor', 'corpse', 'player']
        grid[1][:3] = ['floor', 'chest', 'floor']
        floor['skipped'].update({(0, 1), (1, 1)})
        wt.learn_crossing(grid, (0, 0), (0, 2), floor)
        self.assertFalse(floor['walkable'])
        grid[1][1] = 'door'
        wt.learn_crossing(grid, (0, 0), (0, 2), floor)
        self.assertEqual(floor['walkable'], {(0, 1)})
        for kind in ('door', 'wall', 'enemy', 'boss', 'stairs'):
            grid[0][1] = kind
            self.assertNotIn((0, 2), wt.find_reachable(grid, (0, 0), floor['walkable'])[0])
            self.assertIsNone(wt.find_walk_waypoint(grid, (0, 0), (0, 2), floor['walkable'], max_steps=1))

    def test_short_waypoints_land_on_floor_around_props(self):
        grid = [['wall'] * 8 for _ in range(8)]
        grid[0][:5] = ['player', 'floor', 'floor', 'floor', 'pickup']
        self.assertIsNone(wt.find_walk_waypoint(grid, (0, 0), (0, 4)))
        for prop in ('corpse', 'blood', 'chest', 'entity'):
            grid[0][2] = prop
            self.assertEqual(wt.find_walk_waypoint(grid, (0, 0), (0, 4), {(0, 2)}), (0, 1))
            self.assertEqual(wt.find_walk_waypoint(grid, (0, 1), (0, 4), {(0, 2)}), (0, 3))
            self.assertIsNone(wt.find_walk_waypoint(grid, (0, 1), (0, 3), {(0, 2)}))
        for blocker in ('wall', 'door', 'enemy', 'boss'):
            grid[0][2] = blocker
            self.assertIsNone(wt.find_walk_waypoint(grid, (0, 0), (0, 4), {(0, 2)}))

    def test_failed_waypoint_reroutes_without_crossing_enemies(self):
        grid = [['wall'] * 8 for _ in range(8)]
        grid[0] = ['player'] + ['floor'] * 6 + ['portal_open']
        grid[1] = ['floor'] * 8
        self.assertEqual(wt.find_walk_waypoint(grid, (0, 0), (0, 7), extra_blocked={(0, 2)}), (1, 3))
        grid[0][1:4] = ['corpse', 'enemy', 'floor']
        grid[1] = ['wall'] * 8
        floor = wt_mod._new_floor_mem()
        floor['skipped'].add((0, 1))
        self.assertIsNone(wt.choose_next_board_target(grid, (0, 0), 7, 7, floor, {}))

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

    def test_damage_never_drops_as_enemy_hp_increases(self):
        losses = [wt.estimate_combat_outcome(80, 50, 360, hp, 82, 40)['est_hp_loss']
                  for hp in range(1, 1501, 50)]
        self.assertEqual(losses, sorted(losses))
        self.assertEqual(losses[:5], [0, 32, 64, 64, 64])

    def test_risky_menu_still_requires_complete_and_survivable_stats(self):
        hud = dict(atk=175, hp=450, hp_ratio=1.0, orbs=4)
        hud['def'] = 121
        boss = {'is_enemy': True, 'hp': 8150, 'atk': 140, 'def': 71}
        for enemy in (boss, {}, dict(boss, hp=10, atk=None), dict(boss, **{'def': None})):
            for options, leave in ((['接受挑战'], -1), (['战斗', '离开'], 1)):
                self.assertEqual(wt.decide_floating_menu_action(options, enemy, hud, 12, 12, True),
                                 ('leave', leave))
        self.assertIsNone(wt.estimate_encounter(dict(hud, hp=None), boss))

    def test_guard_unlocks_and_survival(self):
        grid = [['wall'] * 8 for _ in range(8)]
        grid[0][:5] = ['enemy', 'player', 'floor', 'enemy', 'lever']
        mem = wt_mod._new_floor_mem()
        hud = {'hp': 360, 'atk': 80, 'def': 50, 'hp_ratio': 1}
        weak = {'hp': 100, 'atk': 55, 'def': 40}
        far = dict(weak, atk=80)
        mem['deferred_enemies'] = {(0, 0): weak, (0, 3): far}

        def plan():
            return wt.choose_next_board_target(grid, (0, 1), 6, 6, mem, hud)

        self.assertEqual(plan(), (0, 3, 'fight_safe_deferred'))
        self.assertEqual(grid[0][3], 'enemy')
        grid[0][4] = 'wall'
        self.assertEqual(plan(), (0, 0, 'fight_safe_deferred'))
        # Full-clear policy: clear safe zero-loss enemies even when portal_open is already reachable.
        grid[1][1] = 'portal_open'
        self.assertEqual(plan(), (0, 0, 'fight_safe_deferred'))
        grid[1][1] = 'wall'
        far.update(hp=10000)
        weak.update(atk=None)
        self.assertIsNone(plan())
        # Verified winnable 1-row `接受挑战` bosses (e.g. Depth 12 梅丽菲利亚) CAN be challenged once cleared.
        far.update(hp=1000, single_row=True)
        self.assertEqual(plan(), (0, 3, 'fight_boss_or_gatekeeper'))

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

        # Angel & Mabel NPC menus: conserve souls unless forge/shop/free-train requested
        npc_opts = ['交i谈', '魔法研修', '购买道', '锻造', '离开']
        self.assertEqual(wt.decide_floating_menu_action(npc_opts, {}, hud, 5, 5, allow_free_train=True), ('click', 1))
        self.assertEqual(wt.decide_floating_menu_action(npc_opts, {}, hud, 5, 5, allow_free_train=False), ('leave', 4))
        self.assertEqual(wt.decide_floating_menu_action(npc_opts, {}, hud, 5, 5, want_forge=True), ('click', 3))
        self.assertEqual(wt.decide_floating_menu_action(npc_opts, {}, hud, 1, 5, want_shop=True), ('click', 2))

        # Bonfire warp supports deliberate warp_target_depth and pixel-font OCR confusion (`深度S` -> 5)
        self.assertEqual(wt.decide_floating_menu_action(['传送至深度1', '传送至深度5', '离开'], {}, hud, 16, 16, warp_target_depth=5), ('click', 1))
        self.assertEqual(wt.decide_floating_menu_action(['传送至深度1', '离开'], {}, hud, 3, 4, warp_target_depth=1), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['传送至深度3', '传送至深度S', '离开'], {}, hud, 1, 6), ('click', 1))

        # Blank top option (`['', '离开']`) with enemy encounter still runs safety check instead of blind click
        self.assertEqual(wt.decide_floating_menu_action(['', '离开'], boss_enc, hud, 6, 6, False), ('leave', 1))

        # Depth 7 hidden white boss (剧作家·洛德) is skipped early (deepest < 21), then engaged at deepest >= 21 with endgame stats
        lord_enc = {'is_enemy': True, 'name': '剧作家·洛德', 'hp': 46000, 'atk': 256, 'def': 60}
        self.assertEqual(wt.decide_floating_menu_action(['战斗', '离开'], lord_enc, hud, 7, 7, allow_risky=True), ('leave', 1))
        endgame_hud = dict(hud, atk=720, hp=1200, orbs=4)
        endgame_hud['def'] = 234
        self.assertEqual(wt.decide_floating_menu_action(['战斗', '离开'], lord_enc, endgame_hud, 7, 25, allow_risky=True), ('click', 0))

    def test_defense_basic_attack_gear_progression(self):
        img = _blank_frame(30)
        # 1. Never replace UR 夜空的神秘 even if new helm shows green pills
        img_green = _blank_frame(30)
        img_green[240:265, 920:1010] = (40, 165, 80)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['头盔UR', '头盔SSR', '夜空的神秘', '深海骑士的头盔']):
            self.assertFalse(wt.should_equip_comparison(img_green))

        # 2. Equip 沃帕尔之刃 over 飞龙剑 even when raw ATK/DEF pills are red
        img_red = _blank_frame(30)
        img_red[240:265, 920:1010] = (180, 50, 55)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['武器SR', '武器SR', '飞龙剑', '沃帕尔之刃']):
            self.assertTrue(wt.should_equip_comparison(img_red))

        # 3. Never swap 怠惰的大盾 to 杀人鬼霰弹铳 (gun strips defense reduction)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['盾SR', '盾SSR', '怠惰的大盾', '杀人鬼霰弹铳']):
            self.assertFalse(wt.should_equip_comparison(img_green))

        # 4. Equip 猎兽锯 over 魔术师之杖 (basic-attack build > staff)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['武器R', '武器R', '魔术师之杖', '猎兽锯']):
            self.assertTrue(wt.should_equip_comparison(img))

    def test_key_kind_quantity_and_floor_revisit(self):
        floor = wt_mod._new_floor_mem()
        bronze, blood, other = (0, 0), (1, 1), (2, 2)
        floor['lock_keys'] = {bronze: wt.key_requirement('露要古铜。'),
                              blood: wt.key_requirement('需要染血钥匙×2')}
        floor['locked_doors'].update(floor['lock_keys'])
        floor['skipped'].update((bronze, other))
        floor['taps'] = {(other, bronze): 3, (other, blood): 2}
        self.assertFalse(wt.refresh_locks(floor, dict(bronze=0, blood=0, master=1)))
        self.assertFalse(wt.refresh_locks(floor, dict(bronze=None, blood=0, master=1)))
        self.assertEqual(wt.refresh_locks(floor, dict(bronze=1, blood=0, master=0)), {bronze})
        self.assertEqual(floor['skipped'], {other})
        self.assertEqual(floor['taps'], {(other, blood): 2})
        self.assertFalse(wt.refresh_locks(floor, dict(bronze=1, blood=1, master=0)))
        self.assertEqual(wt.refresh_locks(floor, dict(bronze=0, blood=2, master=0)), {blood})

    def test_door_and_chest_costs(self):
        hud = dict(keys=dict(bronze=None, master=1))
        for top in ('开门消耗古铜钥匙1', '打开宝箱消耗万能钥匙x2', '打开宝箱消耗钥匙×1', '需要白兔钥匙'):
            self.assertEqual(wt.decide_floating_menu_action([top, '离开'], {}, hud, 4, 4), ('leave', 1))
        self.assertEqual(wt.decide_floating_menu_action(['开门', '离开'], dict(text='露要古铜。'), hud, 4, 4),
                         ('leave', 1))
        self.assertEqual(wt.decide_floating_menu_action(['打开宝箱消耗万能钥匙×1', '离开'], {}, hud, 4, 4),
                         ('click', 0))

    def test_heal_budget_and_menu_recheck(self):
        grid = [['floor'] * 8 for _ in range(8)]
        grid[0][:4] = ['player', 'enemy', 'fountain', 'fountain']
        mem = wt_mod._new_floor_mem()
        mem['fountains'].update(((0, 2), (0, 3)))
        mem['fountain_prices'] = {(0, 2): 40, (0, 3): 20}
        mem['deferred_enemies'][(0, 1)] = {'hp': 1000, 'atk': 82, 'def': 38}
        hud = {'hp': 210, 'hp_ratio': 0.58, 'max_hp': 360, 'soul': 20, 'atk': 80, 'def': 50, 'orbs': 2}

        def plan():
            return wt.choose_next_board_target(grid, (0, 0), 5, 5, mem, hud)

        self.assertEqual(plan(), (0, 3, 'fountain_heal_boss'))
        for opt in ('使用泉水·40魂', '使用泉水·?魂', '使用泉水·4魂'):
            self.assertEqual(wt.decide_floating_menu_action([opt, '离开'], {}, hud, 5, 5, force_fountain=True),
                             ('leave', 1))
        self.assertEqual(wt.decide_floating_menu_action(['使用泉水·20魂', '高开'], {}, hud, 5, 5), ('click', 0))
        hud.update(soul=0)
        self.assertEqual(plan(), (0, 0, 'bag_heal'))
        hud.update(bag_heal_empty=True)
        self.assertIsNone(plan())
        hud.update(soul=40)
        grid[2][2] = 'portal_open'
        self.assertEqual(plan(), (2, 2, 'portal_advance'))

    def test_bag_use_requires_healing_item_and_button(self):
        img = _blank_frame(0)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['星屑泉水×2', '使用']):
            self.assertEqual(wt.read_bag_heal(img), ((844, 180, 926, 218), 2))
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['星屑泉水×1', '', '星涡宝匣×3']):
            self.assertEqual(wt.read_bag_heal(img), (None, 0))

    def test_depth_six_dragon_requires_verified_potions(self):
        hud = {'depth': 6, 'hp': 360, 'max_hp': 360, 'hp_ratio': 1.0, 'atk': 100, 'def': 62}
        dragon = {'name': '飞 龙海尔凯', 'hp': 3000, 'atk': 110, 'def': 43, 'is_enemy': True}
        grid = [['wall'] * 8 for _ in range(8)]
        grid[0][:2] = ['player', 'boss']
        mem = wt_mod._new_floor_mem()
        mem['deferred_enemies'][(0, 1)] = dragon

        def plan():
            return wt.choose_next_board_target(grid, (0, 0), 6, 6, mem, hud)

        self.assertEqual(wt.estimate_encounter(hud, dragon)['est_hp_loss'], 528)
        self.assertEqual(plan(), (0, 0, 'check_bag'))
        for stock in (0, 1):
            hud.update(bag_stock=stock)
            self.assertIsNone(plan())
        hud.update(bag_stock=2)
        self.assertEqual(plan(), (0, 1, 'fight_boss_or_gatekeeper'))
        self.assertEqual(wt.decide_floating_menu_action(['战斗', '离开'], dragon, hud, 6, 6, True), ('click', 0))
        # Verified winnable 1-row challenge accepts when stats + verified bag stock prove victory,
        # while unwinnable or incomplete-stat challenges still refuse.
        self.assertEqual(wt.decide_floating_menu_action(['接受挑战'], dragon, hud, 6, 6, True), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['接受挑战'], dragon, dict(hud, bag_stock=0), 6, 6, True), ('leave', -1))
        self.assertFalse(wt.estimate_encounter(hud, dict(dragon, name='其他'))['winnable'])
        hud.update(depth=12)
        self.assertFalse(wt.estimate_encounter(hud, dragon)['winnable'])

    def test_reserve_forge_cost_for_optional_purchases(self):
        # Without unforged Vorpal, in-run souls are spent freely (take-home Observer Soul tracks total earned).
        self.assertTrue(wt_mod._can_buy_hp({}, wt_mod._shop_budget({}, 120)))
        self.assertFalse(wt_mod._can_buy_hp({}, wt_mod._shop_budget({}, 80)))
        # Holding an unforged Vorpal reserves forge cost until evolved to UR.
        state = dict(has_vorpal=True)
        self.assertEqual(wt_mod._shop_budget(state, 2800), 0)
        self.assertFalse(wt_mod._can_buy_hp(state, wt_mod._shop_budget(state, 3000)))
        self.assertTrue(wt_mod._can_buy_hp(state, wt_mod._shop_budget(state, 3271)))
        state.update(vorpal_ur=True)
        self.assertEqual(wt_mod._shop_budget(state, 3000), 3000)
        self.assertTrue(wt_mod._can_buy_hp(state, 90))
        self.assertFalse(wt_mod._can_buy_hp(state, 0))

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

        # 5. Blocked portal -> top up at fountain if < 85% HP, else challenge easiest deferred boss/gatekeeper
        grid[3][3] = 'portal_closed'
        grid[0][4] = 'entity'
        fmem['deferred_enemies'][(0, 4)] = {'hp': 1000, 'atk': 82, 'def': 38}
        fmem['fountains'].add((2, 1))
        self.assertEqual(
            wt.choose_next_board_target(grid, (0, 1), 5, 5, fmem, dict(hud, hp=270, max_hp=360, hp_ratio=0.75)),
            (2, 1, 'fountain_heal_boss'),
        )
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 5, 5, fmem, hud), (0, 4, 'fight_boss_or_gatekeeper'))

        # 6. Respawn climb-back (`depth < deepest_depth`): prefers lit bonfire warp or open portal
        grid[3][3] = 'portal_open'
        grid[1][2] = 'bonfire_lit'
        fmem2 = wt_mod._new_floor_mem()
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 1, 5, fmem2, hud), (1, 2, 'bonfire_warp'))
        fmem2['done'].add((1, 2))
        self.assertEqual(wt.choose_next_board_target(grid, (0, 1), 1, 5, fmem2, hud), (3, 3, 'portal_climb'))


class TestWinterTowerVisionDetectors(unittest.TestCase):
    def test_text_cache_only_reuses_exact_nonempty_lines(self):
        crop = _blank_frame(30)[100:124, 30:190]
        with mock.patch.object(wt, '_TEXT_CACHE', wt.OrderedDict()), \
             mock.patch.object(wt, '_get_text_ocr') as reader:
            ocr = reader.return_value.ocr
            ocr.side_effect = [[''], ['离开'], ['战斗'], ['挑战'], ['接受挑战']]
            self.assertEqual(wt.ocr_text_lines(crop), '')
            self.assertEqual(wt.ocr_text_lines(crop), '离开')
            self.assertEqual(wt.ocr_text_lines(crop.copy()), '离开')
            crop[4, 7, 0] += 1
            self.assertEqual(wt.ocr_text_lines(crop), '战斗')
            self.assertEqual(wt.ocr_text_lines(crop, scale=3), '挑战')
            self.assertEqual(wt.ocr_text_lines(crop, scale=3, stretch=True), '接受挑战')
            self.assertEqual(ocr.call_count, 5)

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
        # Out of combat: 5x5 grid with colored orbs (high mean + color saturation)
        img[464:496, 1025:1055] = (180, 70, 50)
        img[464:496, 1070:1100] = (60, 140, 210)
        img[644:676, 1205:1235] = (200, 160, 40)  # Row 4, Col 4 (25th slot)
        self.assertEqual(wt.count_orbs(img), 3)

        # In combat: 5x5 grid starts at y=274 with step 36.2
        img[625:668, 1020:1120] = (156, 76, 84)
        img[277:303, 1025:1055] = (180, 70, 50)
        img[422:448, 1205:1235] = (60, 140, 210)  # Row 4, Col 4 in combat
        self.assertEqual(wt.count_orbs(img), 2)

    def test_should_equip_comparison_pills(self):
        img = _blank_frame(30)
        # Green upgrade pill on right card -> True
        img[240:265, 920:1010] = (40, 165, 80)
        with mock.patch.object(wt, 'ocr_text_lines', return_value=''):
            self.assertTrue(wt.should_equip_comparison(img))

        # Red downgrade pill on right card -> False
        img2 = _blank_frame(30)
        img2[240:265, 920:1010] = (180, 50, 55)
        with mock.patch.object(wt, 'ocr_text_lines', return_value=''):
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

    def test_combat_panels_wait_for_item_row_and_magic_template(self):
        task = self._make_task()
        task._handle_clarity_if_shown = lambda: None
        task._save_run_memory = mock.Mock()
        task._report_progress = mock.Mock()
        frames = iter(range(6))
        task.loop = lambda **kw: frames
        task.appear = lambda btn, **kw: btn is assets.WINTER_TOWER_MAGIC_MODAL and frame[0] == 5
        frame = [0]

        def turn(state):
            if frame[0] == 1:
                state['combat']['want_wine'] = True
            else:
                state['combat'].update(magic_pending=True, last_orbs=8)

        task._handle_combat_turn = turn

        def item_panel(img):
            frame[0] += 1
            if frame[0] in (2, 3):
                return {'leave_xy': (924, 575)}
        wide = dict(x1=80, y1=31, x2=1199, y2=688)
        with mock.patch.object(wt_mod, 'Timer'), \
             mock.patch.object(wt_mod, 'combat_state', return_value='ready'), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', side_effect=item_panel), \
             mock.patch.object(wt_mod, 'find_combat_item_row', side_effect=[None, (936, 187)]), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', side_effect=[None, None, wide]), \
             mock.patch.object(wt_mod, 'scan_magic_cards', return_value=[dict(
                 row=0, col=0, cx=190, cy=200, thumbs=100, heal=0, shield=0, atk=0, combo=False)]):
            task._run_tower_loop()
        self.assertEqual([c[0][0].name for c in task.device.click.call_args_list],
                         ['WT_COMBAT_ITEM_WINE', 'WT_SPELL_0_0'])

    def test_wine_miss_only_cached_across_fights_for_complete_lists(self):
        task = self._make_task()
        task.appear = lambda *a, **kw: False
        task._handle_clarity_if_shown = lambda: None
        task._report_progress = mock.Mock()
        task._save_run_memory = mock.Mock()
        task.loop = lambda **kw: range(3)

        def open_items(state):
            state['deepest_depth'] = 2
            state['combat']['want_wine'] = True

        task._handle_combat_turn = open_items
        panel = dict(y1=166, y2=553, leave_xy=(924, 519))
        self.assertFalse(wt.combat_items_confirm_no_wine(panel, ['泉水']))
        self.assertFalse(wt.combat_items_confirm_no_wine(panel, ['泉水', '']))
        self.assertFalse(wt.combat_items_confirm_no_wine(dict(y1=112, y2=609), ['泉水', '宝匣']))
        with mock.patch.object(wt_mod, 'Timer'), \
             mock.patch.object(wt_mod, 'combat_state', return_value='ready'), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', side_effect=[None, panel, panel]), \
             mock.patch.object(wt, '_find_combat_item_buttons', return_value=[(936, 302), (936, 426)]), \
             mock.patch.object(wt, 'ocr_text_lines', side_effect=['星屑泉水', '', '星涡宝匣', ''] * 2):
            task._run_tower_loop()
        state = task._save_run_memory.call_args[0][0]
        self.assertEqual(state['wine_recheck_depth'], 7)
        self.assertTrue(state['combat']['wine_empty'])
        del task._handle_combat_turn
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.8), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=0.6), \
             mock.patch.object(wt_mod, 'ocr_int', return_value=None), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=5), \
             mock.patch.object(wt_mod, 'read_slash_damage', return_value=260), \
             mock.patch.object(wt_mod, 'is_slash_disabled', return_value=False):
            for depth in (4, 7):
                state['deepest_depth'] = depth
                state['combat'] = dict(wt_mod._new_combat_ctx(), enemy_name='齐格弗里德', enemy_hp=52000)
                task._handle_combat_turn(state)
                self.assertEqual(state['combat']['want_wine'], depth == 7)
        wt_mod._reset_run_state(state)
        self.assertNotIn('wine_recheck_depth', state)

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
        with mock.patch.object(wt_mod, 'read_magic_damage', return_value=36), \
             mock.patch.object(wt_mod, 'scan_magic_cards', return_value=[state['combat']['selected_card']]):
            task._handle_magic_modal(state)
        # Must close magic modal (assets.WINTER_TOWER_MAGIC_MODAL) and cache orb count
        task.device.click.assert_called_once_with(assets.WINTER_TOWER_MAGIC_MODAL)
        self.assertEqual(state['combat']['last_no_spell_orbs'], 3)

    def test_depth21_partial_challenge_rechecks_before_refusing(self):
        hud = dict(depth=21, hp=600, max_hp=600, hp_ratio=1., atk=272, orbs=6, soul=4137)
        hud['def'] = 175
        enemy = {'name': '梅丽菲利亚', 'hp': 18000, 'atk': 187, 'def': 63, 'is_enemy': True}
        for attack, expected in [(187, 'WT_MENU_ROW_0'), (999, 'WT_MENU_DISMISS')]:
            task = self._make_task()
            state = dict(current_depth=21, deepest_depth=21, frontier_deaths=0, floors={},
                         pending_target=(1, 7, 'explore_entity', (1, 6)), last_player_pos=(1, 6))
            menu = dict(x1=808, y1=35, x2=984, y2=96, rows=[(897, 65)])
            with mock.patch.object(wt_mod, 'read_floating_menu_options', side_effect=[['接受挑s'], ['接受挑战']]), \
                 mock.patch.object(wt_mod, 'read_encounter_info', return_value=dict(enemy, atk=attack)), \
                 mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud.copy()):
                task._handle_floating_menu(state, menu)
                task.device.click.assert_not_called()
                self.assertIsNotNone(state['pending_target'])
                task._handle_floating_menu(state, menu)
            self.assertEqual([c[0][0].name for c in task.device.click.call_args_list], [expected])

    def test_refused_challenge_cannot_be_forced_by_retries(self):
        task = self._make_task()
        state = dict(current_depth=12, deepest_depth=12, frontier_deaths=1, floors={},
                     pending_target=(6, 5, 'approach_target', (6, 6)), last_player_pos=(6, 6),
                     pending_fight=((6, 5), 'fight_safe_deferred'))
        menu = dict(x1=650, y1=640, x2=800, y2=700, rows=[(725, 669)])
        hud = dict(depth=12, hp_ratio=1.0, soul=0)
        for options in (['接受挑战'], [''], ['未知'], ['接受挑战', '未识别']):
            self.assertEqual(wt.decide_floating_menu_action(options, {}, hud, 12, 12, True), ('leave', -1))
        with mock.patch.object(wt_mod, 'read_floating_menu_options', side_effect=[['接受挑战'], ['拾取'], ['接受挑战']]), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            for _ in range(2):
                self.assertIsNotNone(task._handle_floating_menu(state, menu))
            self.assertIsNone(task._handle_floating_menu(state, menu))
            self.assertIsNone(state['pending_fight'])
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list], ['WT_MENU_DISMISS'] * 2)

    def test_deferred_enemy_not_marked_done_when_ocr_misses(self):
        task = self._make_task()
        state = {
            'current_depth': 5,
            'deepest_depth': 5,
            'frontier_deaths': 0,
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

    def test_combat_zero_slash_checks_watch_then_defends(self):
        task = self._make_task()
        state = {'combat': wt_mod._new_combat_ctx(), 'deepest_depth': 6}
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.80), \
             mock.patch.object(wt_mod, 'ocr_int', return_value=500), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=4), \
             mock.patch.object(wt_mod, 'read_slash_damage', return_value=0), \
             mock.patch.object(wt_mod, 'is_break_active', return_value=False), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=0.50):
            task._handle_combat_turn(state)
            self.assertTrue(state['combat']['want_watch'])
            self.assertEqual(task.device.click.call_args[0][0].name, 'WT_COMBAT_ITEMS')
            state['combat']['watch_checked_empty'] = True
            state['combat']['want_watch'] = False
            task._handle_combat_turn(state)
            self.assertEqual(task.device.click.call_args[0][0].name, 'WT_COMBAT_MAGIC')
            state['combat']['last_no_spell_orbs'] = 4
            task._handle_combat_turn(state)
            self.assertEqual(task.device.click.call_args[0][0].name, 'WT_COMBAT_DEFEND')

    def test_zero_slash_casts_magic_through_mirror_shield_and_rejects_zero_magic(self):
        one_orb_card = {
            'row': 0, 'col': 0, 'cx': 188, 'cy': 202,
            'thumbs': 0, 'heal': 0, 'shield': 0, 'atk': 20, 'combo': False, 'orb_cost': 1,
        }
        self.assertIsNone(wt.pick_best_magic_card([one_orb_card], hp_ratio=0.95, enemy_is_tough=True, orb_count=2, just_broke=False))
        self.assertIs(
            wt.pick_best_magic_card([one_orb_card], hp_ratio=0.95, enemy_is_tough=True, orb_count=2, just_broke=False, force_cast=True),
            one_orb_card,
        )

        # Positive magic preview casts even when slash_dmg == 0.
        task = self._make_task()
        task.device.image = _blank_frame(20)
        st = {'combat': dict(wt_mod._new_combat_ctx(), slash_dmg=0, last_orbs=2, turn_count=10, selected_card=one_orb_card)}
        with mock.patch.object(wt_mod, 'scan_magic_cards', return_value=[one_orb_card]), \
             mock.patch.object(wt_mod, 'read_magic_damage', return_value=1250):
            task._handle_magic_modal(st)
        self.assertEqual(task.device.click.call_args[0][0].name, 'WT_MAGIC_CAST')
        self.assertEqual(st['combat']['last_no_spell_orbs'], -1)

        # Zero magic preview (non-utility) closes codex and records last_no_spell_orbs so next turn falls back.
        task2 = self._make_task()
        task2.device.image = _blank_frame(20)
        st2 = {'combat': dict(wt_mod._new_combat_ctx(), slash_dmg=0, last_orbs=2, turn_count=10, selected_card=one_orb_card)}
        with mock.patch.object(wt_mod, 'scan_magic_cards', return_value=[one_orb_card]), \
             mock.patch.object(wt_mod, 'read_magic_damage', return_value=0):
            task2._handle_magic_modal(st2)
        self.assertIs(task2.device.click.call_args[0][0], assets.WINTER_TOWER_MAGIC_MODAL)
        self.assertEqual(st2['combat']['last_no_spell_orbs'], 2)

        # Lethal warning survival (`try_dodge=True`) still overrides zero-slash magic.
        task3 = self._make_task()
        st3 = {'combat': dict(wt_mod._new_combat_ctx(), enemy_name='古王', enemy_hp=30000, watch_checked_empty=True, items_checked_empty=True, try_dodge=True), 'deepest_depth': 22}
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.10), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=0.05), \
             mock.patch.object(wt_mod, 'ocr_int', return_value=60), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=10), \
             mock.patch.object(wt_mod, 'read_slash_damage', return_value=0), \
             mock.patch.object(wt_mod, 'is_slash_disabled', return_value=False), \
             mock.patch.object(wt_mod, 'is_break_active', return_value=False), \
             mock.patch.object(wt_mod, 'is_mabel_body_targeted', return_value=False):
            task3._handle_combat_turn(st3)
        self.assertEqual(task3.device.click.call_args[0][0].name, 'WT_COMBAT_DODGE')

    def test_stuck_portal_clicks_are_bounded_even_with_fresh_ocr(self):
        task = self._make_task()
        task.device.image = TestWinterTowerScreenshots.frame('diag_step_0_6')
        fmem = wt_mod._new_floor_mem()
        fmem['done'].update({(1, 1), (2, 7), (7, 2), (4, 7)})
        state = dict(current_depth=1, deepest_depth=1, frontier_deaths=0, floors={1: fmem},
                     pending_target=None, stall=mock.Mock(), last_player_pos=(0, 6))
        state['stall'].reached.return_value = False
        hud = dict(depth=1, hp_ratio=1.0, soul=0, keys=dict(bronze=0, blood=0, master=0))
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': '传送门'}):
            for expected in ('tapped', 'tapped', 'tapped', 'stalled'):
                state['still_frames'] = 2
                self.assertEqual(task._step_board_explore(state), expected)
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list], ['WT_TILE_0_7'] * 3)
        state['stall'].reset.assert_not_called()
        self.assertNotIn((0, 7), fmem['done'])

    def test_alternating_waypoints_share_the_same_retry_budget(self):
        task = self._make_task()
        state = dict(current_depth=7, stall=wt_mod.Timer(90).start())
        fmem = wt_mod._new_floor_mem()
        a, b = (2, 0), (4, 0)
        for _ in range(3):
            self.assertEqual(task._tap_board(state, fmem, a, b, 'escape_prop'), 'tapped')
            self.assertEqual(task._tap_board(state, fmem, b, a, 'approach_target'), 'tapped')
        self.assertEqual(task._tap_board(state, fmem, a, b, 'explore_entity'), 'stalled')
        self.assertEqual(task.device.click.call_count, 6)
        self.assertNotIn(b, fmem['walls'])

    def test_corpse_corridor_and_unreachable_exit(self):
        task = self._make_task()
        task.device.image = TestWinterTowerScreenshots.frame('live_d7')
        fmem = wt_mod._new_floor_mem()
        fmem['skipped'].add((3, 0))
        state = dict(current_depth=7, deepest_depth=7, frontier_deaths=0, floors={7: fmem},
                     pending_target=None, stall=wt_mod.Timer(90).start(), still_frames=2)
        hud = dict(depth=7, hp_ratio=1.0, soul=0, keys=dict(bronze=0, blood=0, master=0))
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            self.assertEqual(task._step_board_explore(state), 'tapped')
            self.assertEqual(state['pending_target'][:3], (5, 0, 'escape_prop'))
            fmem['attempts'][(5, 0)] = 1
            state.update(pending_target=None, no_target_streak=4)
            for expected in ['confirm_done'] * 4 + ['stalled']:
                state['still_frames'] = 2
                self.assertEqual(task._step_board_explore(state), expected)
            self.assertEqual(task.device.click.call_count, 1)

    def test_door_must_open_before_it_is_walkable(self):
        task = self._make_task()
        fmem = wt_mod._new_floor_mem()
        state = dict(current_depth=3, deepest_depth=3, frontier_deaths=0, floors={3: fmem},
                     pending_target=(5, 6, 'explore_entity', (5, 7)), stall=wt_mod.Timer(90).start())
        hud = dict(depth=3, hp_ratio=1.0, soul=0, keys=dict(bronze=1, blood=1, master=1))
        menu = dict(rows=[(640, 225), (640, 270)])
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['开门', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            task._handle_floating_menu(state, menu)
            self.assertNotIn((5, 6), fmem['walkable'])
            self.assertNotIn((5, 6), fmem['done'])
            task.device.image = TestWinterTowerScreenshots.frame('104_depth3_clean')
            state['still_frames'] = 2
            task._step_board_explore(state)
            self.assertNotIn((5, 6), fmem['walkable'])
            self.assertNotIn((5, 6), fmem['done'])

    def test_corridor_tile_without_brickwork_not_added_to_walls(self):
        task = self._make_task()
        img = _blank_frame(45)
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
        state['floors'][5]['attempts'][(3, 3)] = 2
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value={
            'depth': 5, 'hp': 200, 'max_hp': 360, 'hp_ratio': 0.55,
            'atk': 87, 'def': 59, 'soul': 195, 'obs_soul': 15, 'orbs': 3,
            'keys': {'bronze': 1, 'blood': 1, 'master': 2},
        }), mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (6, 5))), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}):
            task._step_board_explore(state)
        fmem = state['floors'][5]
        self.assertNotIn((3, 3), fmem['done'])
        self.assertIn((3, 3), fmem['skipped'])
        self.assertNotIn((3, 3), fmem['walls'])
        self.assertIn((6, 5), fmem['walkable'])

    def test_hp_ocr_digit_drop_falls_back_to_bar_ratio(self):
        img = _blank_frame(20)
        # Fill 75% of HP bar (x=34..256 -> width 222, 75% = 166px) with bright crimson
        img[284:294, 34:200] = (220, 60, 70)
        with mock.patch.object(wt, 'ocr_int', side_effect=[6, 27, 390, 100, 67, 384, 52, 0, 1, 3]):
            hud = wt.read_hud_stats(img)
        self.assertEqual(hud['depth'], 6)
        self.assertGreater(hud['hp_ratio'], 0.70)
        self.assertGreater(hud['hp'], 270)

    def test_boss_warn_sets_pending_fight_and_never_loops_on_dimmed_modal(self):
        task = self._make_task()
        state = {
            'current_depth': 6,
            'deepest_depth': 6,
            'frontier_deaths': 0,
            'floors': {6: wt_mod._new_floor_mem()},
            'combat': wt_mod._new_combat_ctx(),
            'pending_target': (3, 3, 'fight_boss_or_gatekeeper', (4, 3)),
            'pending_fight': None,
            'last_hp_ratio': 0.71,
        }
        menu = {'x1': 660, 'y1': 260, 'x2': 800, 'y2': 355, 'rows': [(730, 289), (730, 333)], 'row_h': 44.0}
        boss_enc = {'is_enemy': True, 'name': '???', 'hp': 950, 'atk': 110, 'def': 43}
        hud = {'depth': 6, 'hp': 277, 'hp_ratio': 0.71, 'atk': 100, 'def': 67, 'soul': 384, 'orbs': 3, 'keys': {}}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['战斗', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=boss_enc), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            task._handle_floating_menu(state, menu)
        # Menu clicked 战斗 and recorded pending_fight so dimmed WINTER_TOWER_BOSS_WARN confirms it
        self.assertIsNone(state['pending_target'])
        self.assertEqual(state['pending_fight'], ((3, 3), 'fight_boss_or_gatekeeper'))
        self.assertAlmostEqual(state['last_hp_ratio'], 0.71)

    def test_combat_turn_ignores_dropped_hp_digit_when_bar_is_high(self):
        task = self._make_task()
        state = {'combat': wt_mod._new_combat_ctx(), 'last_hp_ratio': 0.78, 'pending_fight': None, 'deepest_depth': 6}
        # HP bar is 78% full, OCR misreads 277 as 27 vs 390 max -> must NOT open combat items on T1!
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.78), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=0.95), \
             mock.patch.object(wt_mod, 'ocr_int', side_effect=lambda crop: {42: 6, 32: 27, 28: 390}[crop.shape[0]]), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=0), \
             mock.patch.object(wt_mod, 'read_slash_damage', return_value=80), \
             mock.patch.object(wt_mod, 'is_break_active', return_value=False):
            task._handle_combat_turn(state)
        self.assertEqual(task.device.click.call_args[0][0].name, 'WT_COMBAT_SLASH')
        self.assertFalse(state['combat']['items_checked_empty'])

    def test_forbidden_cursed_ring_and_bag_pixel_digits(self):
        img_green = _blank_frame(30)
        img_green[240:265, 920:1010] = (40, 165, 80)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['戒指SR', '戒指SSR', '黄蜂戒指', '无谋勇者戒指']):
            self.assertFalse(wt.should_equip_comparison(img_green))

        # Pixel-font digit fix (`×1S` -> 15) and large potion = 2 units
        img_bag = _blank_frame(0)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['星屑泉水×1S', '使用']):
            self.assertEqual(wt.read_bag_heal(img_bag), ((844, 180, 926, 218), 15))
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['星屑泉水·大×3', '使用']):
            self.assertEqual(wt.read_bag_heal(img_bag, prefer_large=True), ((844, 180, 926, 218), 6))

        # Flicker guard: soft interactive and torch wall<->entity flickers do not stall or wipe skipped
        floor = wt_mod._new_floor_mem()
        grid = [['floor'] * 8 for _ in range(8)]
        grid[1][1] = 'wall'
        grid[2][2] = 'enemy'
        grid[3][3] = 'entity'
        self.assertTrue(wt.update_floor_tiles(floor, grid, (0, 0)))
        floor['skipped'].update({(1, 1), (3, 3)})
        grid[1][1] = 'entity'
        grid[2][2] = 'entity'
        self.assertTrue(wt.update_floor_tiles(floor, grid, (0, 0)))
        self.assertIn((1, 1), floor['skipped'])
        # Real loot drop (e.g. Depth 2 blue bear entity -> Dark Orb pickup) clears skipped on 2 settled frames
        grid[3][3] = 'pickup'
        self.assertFalse(wt.update_floor_tiles(floor, grid, (0, 0)))
        self.assertTrue(wt.update_floor_tiles(floor, grid, (0, 0)))
        self.assertNotIn((3, 3), floor['skipped'])

        # Floating menu OCR tolerance: stray punctuation (`开`门`), dropped leading char (`查蓝熊`, `攫刮`),
        # and mandatory Depth 2 梅丽菲利亚 ambush (while Depth 12 unwinnable challenge still refuses).
        hud_k = {'atk': 85, 'def': 60, 'hp': 330, 'hp_ratio': 1.0, 'soul': 100, 'orbs': 1,
                 'keys': {'bronze': 1, 'blood': 0, 'master': 0}}
        self.assertEqual(wt.decide_floating_menu_action(['开`门', '离开'], {'text': '需要古铜钥匙'}, hud_k, 2, 2), ('click', 0))
        self.assertEqual(
            wt.decide_floating_menu_action(['丹门', '离开'], {'text': '{调E刀之个门 露要古铜。', 'is_locked': True}, hud_k, 24, 24),
            ('click', 0),
        )
        hud_no_bronze = dict(hud_k, keys={'bronze': 0, 'blood': 0, 'master': 0})
        self.assertEqual(
            wt.decide_floating_menu_action(['丹门', '离开'], {'text': '{调E刀之个门 露要古铜。', 'is_locked': True}, hud_no_bronze, 24, 24),
            ('leave', 1),
        )
        self.assertEqual(wt.decide_floating_menu_action(['查蓝熊', '离开'], {}, hud_k, 2, 2), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['攫刮', '离开'], {}, hud_k, 1, 1), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['交谈', '魔法研修', '买道', '离开'], {}, hud_k, 1, 2, want_shop=True, allow_free_train=False), ('click', 2))
        meri_d2 = {'is_enemy': True, 'name': '梅丽菲利亚', 'hp': 1040, 'atk': 100, 'def': 51}
        self.assertEqual(wt.decide_floating_menu_action(['接受挑战'], meri_d2, hud_k, 2, 2, False), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['接受挑战'], dict(meri_d2, hp=8150, atk=140), hud_k, 12, 12, True), ('leave', -1))
        # Depth 21 mandatory 梅丽菲利亚 ambush (`18000/187/63`) is potion-winnable (`check_bag=True`) and must accept
        hud_d21 = {'depth': 21, 'atk': 249, 'def': 163, 'hp': 428, 'max_hp': 540, 'hp_ratio': 0.79, 'soul': 3574, 'orbs': 6}
        meri_d21 = {'is_enemy': True, 'name': '梅丽菲利亚', 'hp': 18000, 'atk': 187, 'def': 63}
        self.assertEqual(wt.decide_floating_menu_action(['接受挑战'], meri_d21, hud_d21, 21, 21, False), ('click', 0))

        # Single-line enemy OCR fallback parses dropped `攻` and noisy `防{御`
        blank_enc = _blank_frame(20)
        with mock.patch.object(wt, '_split_text_lines', return_value=[(0, 18), (22, 40)]), \
             mock.patch.object(wt, 'ocr_text_lines', side_effect=['白骨', '生命73﹒击27﹒防{御1']):
            enc_parsed = wt.read_encounter_info(blank_enc)
        self.assertTrue(enc_parsed['is_enemy'])
        self.assertEqual((enc_parsed['hp'], enc_parsed['atk'], enc_parsed['def']), (73, 27, 1))

        # Net potion healing deducts enemy hit on heal turn; 0-damage high-HP boss is winnable
        hud = {'depth': 18, 'hp': 570, 'max_hp': 570, 'hp_ratio': 1.0, 'atk': 247, 'def': 159, 'orbs': 2, 'bag_stock': 15}
        oni = {'is_enemy': True, 'name': '鬼武者', 'hp': 20800, 'atk': 214, 'def': 66}
        self.assertFalse(wt.estimate_encounter(hud, oni)['winnable'])
        zero_dmg = {'is_enemy': True, 'name': '铁甲', 'hp': 20000, 'atk': 150, 'def': 66}
        self.assertTrue(wt.estimate_encounter(dict(hud, bag_stock=None), zero_dmg)['winnable'])

        # Mild overheal / 1-digit HP OCR drift (e.g. 514/510 on Depth 18 Oni Warrior) must still verify bag potions
        # and approve winnable boss fights instead of stalling, while gross OCR spikes (> 1.5x max_hp) stay rejected.
        overheal_hud = {'depth': 18, 'hp': 514, 'max_hp': 510, 'hp_ratio': 1.0, 'atk': 228, 'def': 150, 'orbs': 0, 'bag_stock': None}
        d18_oni = {'is_enemy': True, 'name': '鬼者', 'hp': 16000, 'atk': 163, 'def': 57}
        self.assertTrue(wt.estimate_encounter(overheal_hud, d18_oni).get('check_bag'))
        self.assertTrue(wt.estimate_encounter(dict(overheal_hud, bag_stock=2), d18_oni)['winnable'])
        self.assertFalse(wt.estimate_encounter(dict(overheal_hud, hp=5140, bag_stock=2), d18_oni)['winnable'])

        # Late-floor gimmick/spell-burst bosses (Depth 22 古王 30k HP, Depth 28 齐格弗里德 52k HP) must request bag check
        # and approve combat once Grimm can net-heal and holds >= 3 potion units, while rejecting un-tankable damage.
        d22_hud = {'depth': 22, 'hp': 458, 'max_hp': 540, 'hp_ratio': 0.85, 'atk': 253, 'def': 163, 'orbs': 3, 'bag_stock': None}
        guwang = {'is_enemy': True, 'name': '古王', 'hp': 30000, 'atk': 215, 'def': 64}
        self.assertTrue(wt.estimate_encounter(d22_hud, guwang).get('check_bag'))
        self.assertTrue(wt.estimate_encounter(dict(d22_hud, bag_stock=3), guwang)['winnable'])
        self.assertFalse(wt.estimate_encounter(dict(d22_hud, bag_stock=2), guwang)['winnable'])
        self.assertFalse(wt.estimate_encounter(dict(d22_hud, **{'def': 50, 'bag_stock': 10}), guwang)['winnable'])
        siegfried = {'is_enemy': True, 'name': '齐格弗里德', 'hp': 52000, 'atk': 230, 'def': 85}
        self.assertTrue(wt.estimate_encounter(dict(d22_hud, depth=28), siegfried).get('check_bag'))
        self.assertTrue(wt.estimate_encounter(dict(d22_hud, depth=28, bag_stock=3), siegfried)['winnable'])

    def test_difficulty_modal_selection_and_locked_fallback(self):
        img = _blank_frame(20)
        # Highlight tab 1 (mizui: x=478..626, y=184..238) with gold border
        img[177:182, 470:634] = (230, 185, 100)
        img[240:245, 470:634] = (230, 185, 100)
        info_default = wt.inspect_difficulty_modal(img, target='mengmei')
        self.assertEqual(info_default['selected'], 'mizui')
        self.assertEqual(info_default['target'], 'mengmei')
        self.assertTrue(info_default['need_select'])

        with mock.patch.object(wt, 'ocr_text_lines', return_value='迷醉'):
            info_mizui = wt.inspect_difficulty_modal(img, target='mizui')
            self.assertEqual(info_mizui['target'], 'mizui')
            self.assertFalse(info_mizui['need_select'])

        with mock.patch.object(wt, 'ocr_text_lines', return_value='噩梦 未解锁'):
            info_locked = wt.inspect_difficulty_modal(img, target='emeng')
            self.assertEqual(info_locked['target'], 'mengmei')
            self.assertTrue(info_locked['need_select'])

    def test_death_modal_counts_once_and_daily_runs_and_no_restart_loop(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            task = self._make_task()
            task.config.config_name = 'unit_wt'
            task.config.ResonanceWinterTower_DailyRuns = 1
            task.config.ResonanceWinterTower_Difficulty = 'mengmei'
            with mock.patch.object(wt_mod, 'WINTER_TOWER_STATE_DIR', Path(tmpdir)), \
                 mock.patch.object(wt_mod, 'server_day_key', return_value='2026-12-24'):
                # 1. Daily run cap & floor failure persistence
                self.assertTrue(task._can_start_new_run())
                self.assertEqual(task._record_floor_failure(18), 1)
                self.assertEqual(task._record_floor_failure(18), 2)
                state = {'want_restart': False, 'frontier_deaths': 2}
                self.assertTrue(task._request_floor_fail_restart(state, 18))
                self.assertTrue(state['want_restart'])
                self.assertEqual(task._record_new_run_started(), 1)
                self.assertFalse(task._can_start_new_run())
                self.assertFalse(task._request_floor_fail_restart(state, 18))

                # 2. Next server day resets DailyRuns counter
                with mock.patch.object(wt_mod, 'server_day_key', return_value='2026-12-25'):
                    self.assertTrue(task._can_start_new_run())

                # 3. _reset_run_state clears want_restart & death_counted so restart never loops
                loop_state = {
                    'current_depth': 18, 'deepest_depth': 18, 'next_depth': None,
                    'frontier_deaths': 2, 'death_counted': True, 'want_restart': True,
                    'restarting_pending': True, 'run_counted': True,
                    'floors': {18: wt_mod._new_floor_mem()}, 'npc_pos': {},
                    'free_train_checked': {1}, 'stall': wt_mod.Timer(90).start(),
                }
                wt_mod._reset_run_state(loop_state)
                self.assertFalse(loop_state['want_restart'])
                self.assertFalse(loop_state['restarting_pending'])
                self.assertFalse(loop_state['death_counted'])
                self.assertEqual(loop_state['frontier_deaths'], 0)

    def test_death_modal_and_difficulty_modal_in_loop(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            task = self._make_task()
            task.config.config_name = 'unit_wt_loop'
            task.config.ResonanceWinterTower_DailyRuns = 2
            task.config.ResonanceWinterTower_Difficulty = 'mengmei'
            # Simulate 2 consecutive frames of WINTER_TOWER_DEATH_MODAL, then Hub exit: must count only 1 death!
            frames = [
                ('death',),
                ('death',),
                ('hub',),
            ]
            idx = {'i': 0}

            def fake_loop(timeout=1800, skip_first=True):
                while idx['i'] < len(frames):
                    yield idx['i']
                    idx['i'] += 1

            def fake_appear(button, offset=(5, 5)):
                tag = frames[idx['i']][0]
                if tag == 'death' and button is assets.WINTER_TOWER_DEATH_MODAL:
                    return True
                if tag == 'hub' and button is assets.WINTER_TOWER_HUB_CHECK:
                    return True
                return False

            task.loop = fake_loop
            task.appear = fake_appear
            task._handle_clarity_if_shown = mock.MagicMock(return_value=None)
            with mock.patch.object(wt_mod, 'WINTER_TOWER_STATE_DIR', Path(tmpdir)), \
                 mock.patch.object(wt_mod, 'Timer') as mock_timer:
                mock_timer.return_value.reached.return_value = True
                mock_timer.return_value.start.return_value = mock_timer.return_value
                res = task._run_tower_loop()
            self.assertEqual(res, 'done')
            # Second frame did NOT double-count or trigger restart
            self.assertEqual([c[0][0] for c in task.device.click.call_args_list],
                             [assets.WINTER_TOWER_DEATH_MODAL, assets.WINTER_TOWER_DEATH_MODAL])

            # Now verify 选择难度 switches to mengmei, clicks start ONCE, clears want_restart, and aborts after 3 failed starts
            task2 = self._make_task()
            task2.config.config_name = 'unit_wt_diff'
            task2.config.ResonanceWinterTower_DailyRuns = 2
            task2.config.ResonanceWinterTower_Difficulty = 'mengmei'
            diff_img = _blank_frame(20)
            diff_img[97:102, 274:1005] = (180, 70, 115)
            diff_img[618:623, 274:1005] = (180, 70, 115)
            diff_img[177:182, 470:634] = (230, 185, 100)  # mizui highlighted initially
            task2.device.image = diff_img
            step_i = {'i': 0}

            def diff_loop(timeout=1800, skip_first=True):
                while step_i['i'] < 6:
                    # After tab click (frame 0), switch gold border to mengmei (tab 0)
                    if step_i['i'] >= 1:
                        diff_img[177:182, 470:634] = (20, 20, 20)
                        diff_img[177:182, 298:462] = (230, 185, 100)
                        diff_img[240:245, 298:462] = (230, 185, 100)
                    yield step_i['i']
                    step_i['i'] += 1

            task2.loop = diff_loop
            task2.appear = mock.MagicMock(return_value=False)
            task2._handle_clarity_if_shown = mock.MagicMock(return_value=None)
            with mock.patch.object(wt_mod, 'WINTER_TOWER_STATE_DIR', Path(tmpdir)), \
                 mock.patch.object(wt_mod, 'server_day_key', return_value='2026-12-24'), \
                 mock.patch.object(wt_mod, 'read_modal_title', return_value='选择难度'), \
                 mock.patch.object(wt_mod, 'Timer') as mock_timer:
                mock_timer.return_value.reached.return_value = True
                mock_timer.return_value.start.return_value = mock_timer.return_value
                res2 = task2._run_tower_loop()
            self.assertEqual(res2[0], 'no_clarity')
            self.assertGreater(res2[1], 0)
            clicks = [c[0][0].name for c in task2.device.click.call_args_list]
            self.assertEqual(clicks, [
                'WT_DIFFICULTY_TAB',
                'WT_DIFFICULTY_START',
                'WT_DIFFICULTY_START',
                'WT_DIFFICULTY_CANCEL',
            ])
            # Failed start (Clarity shortage toast) must NOT consume DailyRuns quota!
            with mock.patch.object(wt_mod, 'WINTER_TOWER_STATE_DIR', Path(tmpdir)), \
                 mock.patch.object(wt_mod, 'server_day_key', return_value='2026-12-24'):
                self.assertEqual(task2._load_daily_state()['runs'], 0)

    def test_config_and_i18n_wiring(self):
        import json
        from algs import AlGS
        from module.config.config_manual import ManualConfig

        self.assertTrue(hasattr(AlGS, 'resonance_winter_tower'))
        self.assertIn('ResonanceWinterTower', ManualConfig.SCHEDULER_PRIORITY)
        self.assertEqual(wt_mod.WINTER_TOWER_STATE_DIR, Path('config/state'))

        # Verify alas_instance() skips stray runtime JSON files placed under ./config
        import os
        import tempfile
        from module.config.utils import alas_instance

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / 'config'
            cfg_dir.mkdir()
            (cfg_dir / 'template.json').write_text('{"Alas": {}}', encoding='utf-8')
            (cfg_dir / 'real_inst.json').write_text('{"Alas": {"Emulator": {}}}', encoding='utf-8')
            (cfg_dir / 'empty_inst.json').write_text('{}', encoding='utf-8')
            (cfg_dir / 'broken_inst.json').write_text('{bad', encoding='utf-8')
            (cfg_dir / 'resonance_winter_tower_TEST.json').write_text(
                '{"day": "2026-12-24", "runs": 1}', encoding='utf-8'
            )
            (cfg_dir / 'stray_list.json').write_text('[1, 2, 3]', encoding='utf-8')
            cwd = os.getcwd()
            try:
                os.chdir(tmpdir)
                instances = sorted(alas_instance())
            finally:
                os.chdir(cwd)
            self.assertEqual(instances, ['broken_inst', 'empty_inst', 'real_inst'])

        with open('module/config/argument/args.json', encoding='utf-8') as f:
            args_data = json.load(f)
        self.assertIn('ResonanceWinterTower', args_data)
        wt_args = args_data['ResonanceWinterTower']['ResonanceWinterTower']
        self.assertEqual(wt_args['Difficulty']['value'], 'mengmei')
        self.assertEqual(wt_args['Difficulty']['option'], ['mengmei', 'mizui', 'emeng', 'chiyu'])
        self.assertEqual(wt_args['DailyRuns']['value'], 1)
        self.assertIn('UseClarityItem', wt_args)
        self.assertIn('RestartNewRun', wt_args)

        for lang in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            with open(f'module/config/i18n/{lang}.json', encoding='utf-8') as f:
                i18n = json.load(f)
            self.assertIn('ResonanceWinterTower', i18n['Task'])
            self.assertIn('ResonanceWinterTower', i18n)
            self.assertIn('Difficulty', i18n['ResonanceWinterTower'])
            self.assertIn('DailyRuns', i18n['ResonanceWinterTower'])

    def test_depth7_white_boss_vault_ignored_and_exchange_priority(self):
        grid = [['floor'] * 8 for _ in range(8)]
        grid[4][6] = 'player'
        grid[3][5] = 'wall'
        grid[3][6] = 'door'
        grid[3][7] = 'wall'
        grid[0][4] = grid[1][4] = grid[2][4] = 'wall'
        grid[2][6] = 'enemy'
        grid[0][5] = 'chest'
        grid[0][6] = 'chest'
        grid[0][7] = 'book'
        grid[1][5] = 'chest'
        grid[6][6] = 'portal_open'
        fmem = wt_mod._new_floor_mem()
        hud = {'atk': 200, 'def': 120, 'hp': 500, 'hp_ratio': 1.0, 'soul': 100, 'orbs': 2}
        self.assertEqual(wt.choose_next_board_target(grid, (4, 6), 7, 7, fmem, hud), (6, 6, 'portal_advance'))

        # White Crow candy exchange (`糖果兑换`) beats `交谈`; tall bonfire menu jumps to deepest unlocked row
        self.assertEqual(wt.decide_floating_menu_action(['交谈', '糖果兑换', '离开'], {}, hud, 15, 15), ('click', 1))
        tall_opts = ['传送至深度1', '传送至深度3', '传送至深度5', 'garbled', 'garbled', 'garbled', '离开']
        self.assertEqual(wt.decide_floating_menu_action(tall_opts, {}, hud, 1, 24), ('click', 5))

        # Equipment card `最大生命值+10%` is NOT misparsed as enemy; Vorpal OCR variant `沃柏尔之刃` accepted
        blank = _blank_frame(20)
        with mock.patch.object(wt, '_split_text_lines', return_value=[(0, 18), (22, 40)]), \
             mock.patch.object(wt, 'ocr_text_lines', side_effect=['鱼鳃盔', '最大生命值+10%防御+5']):
            self.assertFalse(wt.read_encounter_info(blank)['is_enemy'])
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['武器SR', '武器SR', '飞龙剑', '沃柏尔之刃']):
            self.assertTrue(wt.should_equip_comparison(blank))

    def test_boss_orb_hoarding_sealed_slash_and_guwang_dodge(self):
        # High-cost multi-orb spell strongly outranks 1-orb spells on bosses; 1-orb pure-dmg is held below 5 orbs
        cards = [
            {'row': 0, 'col': 0, 'cx': 190, 'cy': 209, 'thumbs': 300, 'heal': 0, 'shield': 0, 'atk': 0, 'combo': False, 'orb_cost': 1},
            {'row': 3, 'col': 0, 'cx': 190, 'cy': 450, 'thumbs': 0, 'heal': 0, 'shield': 0, 'atk': 20, 'combo': True, 'orb_cost': 5},
        ]
        self.assertIsNone(wt.pick_best_magic_card([cards[0]], hp_ratio=0.45, enemy_is_tough=True, orb_count=3))
        picked = wt.pick_best_magic_card(cards, hp_ratio=0.90, enemy_is_tough=True, orb_count=5)
        self.assertEqual((picked['row'], picked['col']), (3, 0))
        # On regular mobs, 1-orb weakness finisher still fires immediately
        mob_pick = wt.pick_best_magic_card([cards[0]], hp_ratio=0.95, enemy_is_tough=False, orb_count=1)
        self.assertEqual((mob_pick['row'], mob_pick['col']), (0, 0))

        # Sealed basic attack (`普攻封印`) uses 回避 when orbs == 0
        task = self._make_task()
        state = {'combat': wt_mod._new_combat_ctx(), 'deepest_depth': 14}
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.90), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=0.80), \
             mock.patch.object(wt_mod, 'ocr_int', return_value=500), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=0), \
             mock.patch.object(wt_mod, 'is_slash_disabled', return_value=True), \
             mock.patch.object(wt_mod, 'is_break_active', return_value=False), \
             mock.patch.object(wt_mod, 'is_mabel_body_targeted', return_value=False), \
             mock.patch.object(wt_mod, 'read_combat_enemy_name', return_value='睡眠之神'):
            task._handle_combat_turn(state)
        self.assertEqual(task.device.click.call_args[0][0].name, 'WT_COMBAT_DODGE')

        # Gu Wang (`古王`) at slash == 0 with watch checked empty casts Magic while orbs are available,
        # and falls back to 回避 instead of 防御 once Magic is unavailable or deals 0 damage.
        task2 = self._make_task()
        cctx2 = wt_mod._new_combat_ctx()
        cctx2.update(enemy_name='古王', enemy_hp=30000, watch_checked_empty=True)
        state2 = {'combat': cctx2, 'deepest_depth': 22}
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.90), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=0.05), \
             mock.patch.object(wt_mod, 'ocr_int', return_value=600), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=2), \
             mock.patch.object(wt_mod, 'read_slash_damage', return_value=0), \
             mock.patch.object(wt_mod, 'is_slash_disabled', return_value=False), \
             mock.patch.object(wt_mod, 'is_break_active', return_value=False), \
             mock.patch.object(wt_mod, 'is_mabel_body_targeted', return_value=False):
            task2._handle_combat_turn(state2)
            self.assertEqual(task2.device.click.call_args[0][0].name, 'WT_COMBAT_MAGIC')
            cctx2['last_no_spell_orbs'] = 2
            task2._handle_combat_turn(state2)
            self.assertEqual(task2.device.click.call_args[0][0].name, 'WT_COMBAT_DODGE')

    def test_mabel_body_guard_and_familiar_targeting(self):
        img = _blank_frame(20)
        # Full enemy HP bar
        img[171:177, 1018:1242] = (200, 60, 70)
        # Mabel (`???`, 99999/99999) -> True; Huqishen (`湖悟`, even if OCR misreads 19999 as 99999) -> False
        with mock.patch.object(wt, 'read_combat_enemy_name', return_value='???'), \
             mock.patch.object(wt, 'ocr_int', side_effect=[9999, 99999]):
            self.assertTrue(wt.is_mabel_body_targeted(img))
        with mock.patch.object(wt, 'read_combat_enemy_name', return_value='湖悟'), \
             mock.patch.object(wt, 'ocr_int', side_effect=[12443, 99999]):
            self.assertFalse(wt.is_mabel_body_targeted(img))

        # When targeting Mabel with a summoned familiar at (1, 0), clicks familiar tile instead of attacking Mabel;
        # if target stays on Mabel next turn, blacklists (1, 0) and probes next anchor instead of looping.
        task = self._make_task()
        base = _blank_frame(20)
        summoned = base.copy()
        x1, y1, x2, y2 = wt.tile_box(1, 0)
        summoned[y1:y2, x1:x2] = (180, 180, 210)
        cctx = wt_mod._new_combat_ctx()
        cctx['is_mabel_fight'] = True
        cctx['mabel_init_tiles'] = {(r, c): wt.tile_crop(base, r, c).astype(np.int16) for r in range(8) for c in range(8)}
        state = {'combat': cctx, 'deepest_depth': 27}
        task.device.image = summoned
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.95), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=1.0), \
             mock.patch.object(wt_mod, 'ocr_int', return_value=630), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=6), \
             mock.patch.object(wt_mod, 'is_slash_disabled', return_value=False), \
             mock.patch.object(wt_mod, 'read_slash_damage', return_value=222), \
             mock.patch.object(wt_mod, 'read_combat_enemy_name', return_value='???'), \
             mock.patch.object(wt_mod, 'is_mabel_body_targeted', return_value=True):
            task._handle_combat_turn(state)
            self.assertEqual(task.device.click.call_args[0][0].name, 'WT_MABEL_FAMILIAR_1_0')
            # Simulate failed switch -> blacklists (1, 0) and never repeats it
            task._handle_combat_turn(state)
            self.assertNotEqual(task.device.click.call_args[0][0].name, 'WT_MABEL_FAMILIAR_1_0')

    def test_full_hp_grey_bag_stock_and_depth28_modal_and_ending(self):
        # 1. Full-HP greyed-out `使用` buttons still count stock (`21 + 3*2 = 27`), while returning None for clickable button
        bag = _blank_frame(20)
        bag[176:178, 838:932] = (100, 78, 89)
        bag[224:226, 838:932] = (100, 78, 89)
        bag[279:281, 838:932] = (100, 78, 89)
        bag[327:329, 838:932] = (100, 78, 89)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['星泉水×21', '使用', '星屑泉水·六×3', '使用']):
            self.assertEqual(wt.read_bag_heal(bag), (None, 27))

        # 2. Dark HUD outer borders alone must NOT trigger detect_generic_pink_modal (fixes Depth ??? false modal)
        dark_board = _blank_frame(20)
        dark_board[85:88, 80:275] = (175, 70, 115)
        dark_board[85:88, 1005:1200] = (175, 70, 115)
        dark_board[665:668, 80:275] = (175, 70, 115)
        dark_board[665:668, 1005:1200] = (175, 70, 115)
        self.assertIsNone(wt.detect_generic_pink_modal(dark_board))

        # 3. `深度 ???` normalizes to depth=28 and routes straight to (0, 3) final portal once Siegfried is defeated
        with mock.patch.object(wt, 'ocr_int', side_effect=[77, 544, 630, 290, 188, 4496, 443, 3, 2, 7]), \
             mock.patch.object(wt, 'ocr_text_lines', return_value='深???'):
            self.assertEqual(wt.read_hud_stats(_blank_frame(20))['depth'], 28)
        g28 = [['floor'] * 8 for _ in range(8)]
        g28[0][3] = 'entity'
        g28[3][5] = 'player'
        g28[7][3] = 'bonfire_lit'
        self.assertEqual(
            wt.choose_next_board_target(g28, (3, 5), 28, 28, {'done': {(7, 3)}}, {'hp': 500, 'atk': 290, 'def': 188}),
            (0, 3, 'explore_entity'),
        )

        # 4. Post-clear ending screen (`查看结局` / `重新开始`) detected and distinct from plain bottom dialog
        plain_dlg = _blank_frame(20)
        plain_dlg[550:555, 30:1250] = (175, 70, 115)
        self.assertFalse(wt.has_ending_screen(plain_dlg))
        ending = plain_dlg.copy()
        ending[584:668, 1090:1232] = (175, 70, 115)
        self.assertTrue(wt.has_ending_screen(ending))

    def test_blood_spirit_investigation_and_stale_blood_never_marks_enemy_walkable(self):
        # 1. Lossless fixtures distinguish interactive `有字的血痕` (hovering black-eyed spirit) from plain blood
        d2 = TestWinterTowerScreenshots.frame('34_depth2')
        d5 = TestWinterTowerScreenshots.frame('232_d5_live_now')
        fb = TestWinterTowerScreenshots.frame('fresh_batch3_end')
        self.assertTrue(wt.has_blood_spirit(wt.tile_crop(d2, 4, 2)))
        self.assertTrue(wt.has_blood_spirit(wt.tile_crop(d5, 6, 6)))
        self.assertFalse(wt.has_blood_spirit(wt.tile_crop(d2, 6, 1)))
        self.assertFalse(wt.has_blood_spirit(wt.tile_crop(fb, 2, 6)))

        # 2. Planner investigates adjacent blood spirit (2, 6) before walking past to farther corpse (2, 7)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[3][6] = 'player'
        grid[2][6] = 'blood'
        grid[2][7] = 'corpse'
        grid[1][6] = 'enemy'
        grid[0][6] = 'floor'
        grid[0][5] = 'pickup'
        fmem = wt_mod._new_floor_mem()
        fmem['blood_events'].add((2, 6))
        hud = {'depth': 1, 'hp': 330, 'max_hp': 330, 'hp_ratio': 1.0, 'atk': 64, 'def': 49, 'soul': 28,
               'obs_soul': 0, 'orbs': 2, 'keys': {'bronze': 0, 'blood': 1, 'master': 0}}
        self.assertEqual(wt.choose_next_board_target(grid, (3, 6), 1, 1, fmem, hud), (2, 6, 'explore_entity'))

        # 3. Stale `育字的血痕` encounter card after tapping adjacent monster (1, 6) flickering as `entity`
        #    must NEVER mark (1, 6) done or walkable (and must NOT route past monster to (0, 5) potion).
        task = self._make_task()
        img = _blank_frame(40)
        # Paint bright green/teal fishman sprite on (1, 6)
        fx1, fy1, fx2, fy2 = wt.tile_box(1, 6)
        img[fy1:fy2, fx1:fx2] = (70, 145, 130)
        task.device.image = img
        grid2 = [list(row) for row in grid]
        grid2[3][6] = 'door_open'
        grid2[2][6] = 'player'
        grid2[1][6] = 'entity'
        fmem2 = wt_mod._new_floor_mem()
        fmem2['tiles'][(1, 6)] = 'enemy'
        fmem2['done'].update({(2, 6), (2, 7)})
        state = {
            'current_depth': 1, 'deepest_depth': 1, 'frontier_deaths': 0,
            'floors': {1: fmem2},
            'pending_target': (1, 6, 'explore_entity', (2, 6)),
            'prev_board': img[int(wt.BOARD_Y0):wt.BOARD_Y1, int(wt.BOARD_X0):wt.BOARD_X1].copy(),
            'still_frames': 2, 'last_player_pos': (2, 6),
            'stall': wt_mod.Timer(90).start(),
        }
        stale_blood_enc = {'text': '育字的血痕 石面上留着几行细小小的血字笔', 'name': '育字的血痕', 'is_enemy': False}
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid2, (2, 6))), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=stale_blood_enc), \
             mock.patch.object(wt_mod, 'ocr_text_lines', return_value=''):
            res = task._step_board_explore(state)
        self.assertEqual(res, 'tapped')
        self.assertNotIn((1, 6), fmem2['done'])
        self.assertNotIn((1, 6), fmem2['walkable'])
        # Next click MUST retry monster (1, 6), NOT jump past it to (0, 5) blood potion!
        self.assertEqual(task.device.click.call_args[0][0].name, 'WT_TILE_1_6')

        # 4. update_floor_tiles safety net clears a living non-wall enemy from `done` (keeps walled boss trap)
        fmem3 = wt_mod._new_floor_mem()
        fmem3['done'].update({(1, 6), (2, 6)})
        fmem3['walls'].add((2, 6))
        grid3 = [['floor'] * 8 for _ in range(8)]
        grid3[3][6] = 'player'
        grid3[1][6] = 'enemy'
        grid3[2][6] = 'boss'
        self.assertTrue(wt.update_floor_tiles(fmem3, grid3, (3, 6)))
        self.assertNotIn((1, 6), fmem3['done'])
        self.assertIn((2, 6), fmem3['done'])

    def test_progress_reporting_throttling_and_webui_formatting(self):
        import tempfile
        from module.resonance import winter_tower_state as wts

        # 1. Empty state produces no Overview lines
        empty = wts.format_winter_tower_status({})
        self.assertFalse(empty['has_data'])
        self.assertEqual(empty['overview_lines'], [])

        # 2. _report_progress preserves daily run counters, throttles same-phase noise, and flushes phase/floor switches
        with tempfile.TemporaryDirectory() as tmpdir:
            task = self._make_task()
            task.config.config_name = 'unit_prog'
            task.config.ResonanceWinterTower_DailyRuns = 2
            task.config.ResonanceWinterTower_Difficulty = 'mengmei'
            state = {
                'current_depth': 22,
                'deepest_depth': 22,
                'frontier_deaths': 0,
                'combat': {'enemy_name': '古王', 'turn_count': 6},
                'last_hp_ratio': 0.9,
            }
            hud = {'hp': 351, 'max_hp': 390, 'atk': 104, 'def': 67, 'soul': 256, 'obs_soul': 120, 'orbs': 5, 'hp_ratio': 0.9}
            clock = {'t': 1766629800.0}
            with mock.patch.object(wt_mod, 'WINTER_TOWER_STATE_DIR', Path(tmpdir)), \
                 mock.patch.object(wt_mod, 'server_day_key', return_value='2026-12-25'), \
                 mock.patch.object(wt_mod.time, 'time', side_effect=lambda: clock['t']):
                task._record_new_run_started()
                task._report_progress(state, 'fighting', '战斗中 · 古王（第 6 回合）', hud=hud)
                # Next turn 2s later on same boss is throttled (no high-frequency disk writes)
                clock['t'] += 2.0
                state['combat']['turn_count'] = 7
                task._report_progress(state, 'fighting', '战斗中 · 古王（第 7 回合）', hud=hud)
                saved = wts.load_winter_tower_state('unit_prog', state_dir=tmpdir)
                self.assertEqual(saved['runs'], 1)
                self.assertEqual(saved['progress']['turn'], 6)

                # After >= 8s elapsed, updated turn writes through
                clock['t'] += 7.0
                state['combat']['turn_count'] = 9
                task._report_progress(state, 'fighting', '战斗中 · 古王（第 9 回合）', hud=hud)
                saved2 = wts.load_winter_tower_state('unit_prog', state_dir=tmpdir)
                self.assertEqual(saved2['progress']['turn'], 9)

                # Saving floor failure preserves progress snapshot instead of wiping it
                task._record_floor_failure(22)
                saved3 = wts.load_winter_tower_state('unit_prog', state_dir=tmpdir)
                self.assertEqual(saved3['fail_count'], 1)
                self.assertEqual(saved3['progress']['enemy'], '古王')

                # Switching to hidden final floor (depth 28) flushes immediately even within 1s
                clock['t'] += 1.0
                state['current_depth'] = 28
                state['deepest_depth'] = 28
                task._report_progress(state, 'cleared', '已通关冬之塔', hud=hud)
                saved4 = wts.load_winter_tower_state('unit_prog', state_dir=tmpdir)
                self.assertEqual(saved4['progress']['depth'], 28)

            # 3. Verify Overview & Settings card formatting
            fmt_boss = wts.format_winter_tower_status(saved2, daily_limit=2, today='2026-12-25', now_ts=clock['t'])
            self.assertTrue(fmt_boss['has_data'])
            self.assertEqual(len(fmt_boss['overview_lines']), 2)
            self.assertIn('深度 22（蒙昧）｜战斗中 · 古王（第 9 回合）', fmt_boss['overview_lines'][0])
            self.assertIn('HP 351/390', fmt_boss['overview_lines'][1])
            self.assertIn('今日 1/2 局', fmt_boss['overview_lines'][1])

            fmt_clear = wts.format_winter_tower_status(saved4, daily_limit=2, today='2026-12-25', now_ts=clock['t'])
            self.assertIn('深度 ???（终局）', fmt_clear['overview_lines'][0])
            self.assertIn('已通关冬之塔', fmt_clear['overview_lines'][0])

    def test_exit_tower_dismisses_menu_and_handles_highlighted_back_button(self):
        # 1. match_winter_tower_back recognizes the header even when clicking `<-` turns the left 40px box light-grey
        assets.WINTER_TOWER_BACK.ensure_template()
        tmpl = assets.WINTER_TOWER_BACK.image.copy()
        x1, y1, x2, y2 = assets.WINTER_TOWER_BACK.area
        highlighted = _blank_frame(20)
        highlighted[y1:y2, x1:x2] = tmpl
        highlighted[y1:y2, x1:x1 + 40] = (107, 91, 89)
        self.assertFalse(assets.WINTER_TOWER_BACK.match(highlighted, offset=(5, 5)))
        self.assertTrue(wt.match_winter_tower_back(highlighted))

        # Dimmed modal backdrop behind header must NOT match
        dimmed = (highlighted.astype(np.float32) * 0.2).astype(np.uint8)
        self.assertFalse(wt.match_winter_tower_back(dimmed))
        self.assertFalse(wt.match_winter_tower_back(_blank_frame(20)))

        # 2. _exit_tower dismisses a lingering floating menu first, then clicks highlighted `<-` -> settle confirm -> hub
        task = self._make_task()
        frames = [
            ('menu', _blank_frame(20)),
            ('highlighted_back', highlighted),
            ('settle', _blank_frame(20)),
            ('hub', _blank_frame(20)),
        ]
        idx = {'i': 0}

        def fake_loop(timeout=35):
            while idx['i'] < len(frames):
                task.device.image = frames[idx['i']][1]
                yield idx['i']
                idx['i'] += 1

        def fake_appear(button, offset=(5, 5)):
            tag = frames[idx['i']][0]
            if tag == 'settle' and button is assets.WINTER_TOWER_SETTLE_CONFIRM:
                return True
            if tag == 'hub' and button is assets.WINTER_TOWER_HUB_CHECK:
                return True
            return False

        def fake_appear_then_click(button, offset=(5, 5), interval=1.5):
            if fake_appear(button, offset=offset):
                task.device.click(button)
                return True
            return False

        task.loop = fake_loop
        task.appear = fake_appear
        task.appear_then_click = fake_appear_then_click

        fake_menu = {'x1': 820, 'y1': 350, 'x2': 960, 'y2': 445, 'rows': [(890, 375), (890, 420)], 'row_h': 44.0}
        with mock.patch.object(wt_mod, 'detect_floating_menu', side_effect=lambda im: fake_menu if frames[idx['i']][0] == 'menu' else None), \
             mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['战斗', '离开']), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'Timer') as mock_timer:
            mock_timer.return_value.reached.return_value = True
            self.assertTrue(task._exit_tower())

        clicked_names = [c[0][0].name for c in task.device.click.call_args_list]
        self.assertEqual(clicked_names, [
            'WT_EXIT_MENU_LEAVE',
            'WINTER_TOWER_BACK',
            'WINTER_TOWER_SETTLE_CONFIRM',
        ])

        # 3. Un-dismissable 1-row `['接受挑战']` menu tries dismiss at most once then clicks WINTER_TOWER_BACK (no loop!)
        task2 = self._make_task()
        frames2 = [
            ('ambush', highlighted),
            ('ambush', highlighted),
            ('settle', _blank_frame(20)),
            ('hub', _blank_frame(20)),
        ]
        idx2 = {'i': 0}

        def fake_loop2(timeout=35):
            while idx2['i'] < len(frames2):
                task2.device.image = frames2[idx2['i']][1]
                yield idx2['i']
                idx2['i'] += 1

        def fake_appear2(button, offset=(5, 5)):
            tag = frames2[idx2['i']][0]
            if tag == 'settle' and button is assets.WINTER_TOWER_SETTLE_CONFIRM:
                return True
            if tag == 'hub' and button is assets.WINTER_TOWER_HUB_CHECK:
                return True
            return False

        def fake_appear_then_click2(button, offset=(5, 5), interval=1.5):
            if fake_appear2(button, offset=offset):
                task2.device.click(button)
                return True
            return False

        task2.loop = fake_loop2
        task2.appear = fake_appear2
        task2.appear_then_click = fake_appear_then_click2
        one_row = {'x1': 470, 'y1': 630, 'x2': 640, 'y2': 690, 'rows': [(555, 660)], 'row_h': 42.0}
        with mock.patch.object(wt_mod, 'detect_floating_menu', side_effect=lambda im: one_row if frames2[idx2['i']][0] == 'ambush' else None), \
             mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['接受挑战']), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'Timer') as mock_timer:
            mock_timer.return_value.reached.return_value = True
            self.assertTrue(task2._exit_tower())
        self.assertEqual(
            [c[0][0].name for c in task2.device.click.call_args_list],
            ['WT_EXIT_MENU_DISMISS', 'WINTER_TOWER_BACK', 'WINTER_TOWER_SETTLE_CONFIRM'],
        )

    def test_portal_glow_floor_and_purple_portal_vortex(self):
        # 1. Smooth blue/indigo portal-lit slate floor classifies as `floor`, while high-contrast sprites stay `entity`
        glow_floor = np.full((88, 88, 3), (44, 47, 82), dtype=np.uint8)
        glow_floor[10:25, :] = (56, 58, 102)
        self.assertEqual(wt._tile_wall_or_floor(glow_floor), 'floor')

        sprite_tile = glow_floor.copy()
        sprite_tile[24:64, 24:64] = (140, 200, 230)
        self.assertEqual(wt._tile_wall_or_floor(sprite_tile), 'entity')

        # 2. Purple boss portal stays `portal_open` via purple vortex pixels even on a dimmer animation frame (<150 max)
        p_open = np.full((88, 88, 3), (45, 35, 50), dtype=np.uint8)
        p_open[26:58, 32:56] = (135, 65, 138)
        p_ctr = p_open[14:-14, 14:-14].astype(np.int16)
        p_vortex = float(((p_ctr[:, :, 0] > 105) & (p_ctr[:, :, 2] > 105) & (p_ctr[:, :, 1] < 95)).mean())
        self.assertGreaterEqual(p_vortex, 0.018)
        self.assertEqual(float((p_ctr.max(axis=2) > 150).mean()), 0.0)

        # 3. Depth 18 route from (1,6) reaches open portal (0,4) via (1,5)->(1,4) even when (0,6) chest is locked
        grid = [['floor'] * 8 for _ in range(8)]
        grid[0][3] = grid[1][3] = grid[2][3] = grid[3][3] = 'wall'
        grid[0][4] = 'portal_open'
        grid[0][6] = 'chest'
        grid[1][6] = 'player'
        fmem = wt_mod._new_floor_mem()
        fmem['locked_doors'].add((0, 6))
        hud = {'depth': 18, 'hp': 514, 'max_hp': 510, 'hp_ratio': 1.0, 'atk': 228, 'def': 150, 'soul': 2745, 'orbs': 0}
        self.assertEqual(wt.choose_next_board_target(grid, (1, 6), 18, 18, fmem, hud), (0, 4, 'portal_advance'))

    def test_tall_bonfire_menu_rows_and_backtrack_no_pingpong(self):
        # 1. Tall bonfire menus (h=389 for 9 rows, h=433 for 10 rows) must slice exact row counts (~41.5px/row)
        for true_n, h in ((1, 59), (2, 101), (4, 184), (8, 350), (9, 389), (9, 391), (10, 433)):
            img = _blank_frame(30)
            y1 = 100
            y2 = y1 + h
            img[y1:y1 + 2, 560:808] = (175, 70, 115)
            img[y2:y2 + 2, 560:808] = (175, 70, 115)
            menu = wt.detect_floating_menu(img)
            self.assertIsNotNone(menu)
            self.assertEqual(len(menu['rows']), true_n, f'h={h} expected {true_n} rows')

        # 2. Backtracking to Depth 5 must NEVER warp forward to Depth 20 if Depth 5 row is missing/garbled
        hud = {'depth': 18, 'hp': 308, 'max_hp': 510, 'hp_ratio': 0.6, 'atk': 245, 'def': 160, 'soul': 3459, 'orbs': 0}
        garbled_menu = ['传送至深度1_墨', '传送至深度3', '*', '坛M=dt', '二g', ';g5', '传送至深度20', '离开']
        self.assertEqual(
            wt.decide_floating_menu_action(garbled_menu, {}, hud, 18, 20, warp_target_depth=5),
            ('click', 1),  # Depth 3 (closest <= 5), NOT Depth 20!
        )
        # Advancing from Depth 3 to Depth 5 must NOT overshoot to Depth 20
        d3_menu = ['传送至深度1', '传送至深度8', '传送至深度20', '离开']
        self.assertEqual(
            wt.decide_floating_menu_action(d3_menu, {}, hud, 3, 20, warp_target_depth=5),
            ('leave', 3),
        )

        # 3. While backtracking (`warp_target_depth=5 < depth=18`), NEVER climb back up `portal_advance` or `escape_prop`!
        grid = [['floor'] * 8 for _ in range(8)]
        grid[0][3] = 'chest'
        grid[0][4] = 'portal_open'
        grid[1][4] = 'player'
        fmem = wt_mod._new_floor_mem()
        fmem['done'].add((0, 3))
        self.assertIsNone(wt.choose_next_board_target(grid, (1, 4), 18, 20, fmem, hud, warp_target_depth=5))
        # And fresh floor entry must NOT waste a `bonfire_warp_underfoot` tap on non-bonfire floor `(1, 4)`
        self.assertNotIn((1, 4), fmem['done'])

        # 4. Proven upward portals remembered in `portals` are never clicked as `explore_entity` during backtrack,
        #    unlit bonfires take priority over stairs_backtrack, and stairs_backtrack skips floors in no_backtrack_depths.
        grid_bt = [['wall'] * 8 for _ in range(8)]
        grid_bt[0][3] = 'entity'
        grid_bt[1][3] = 'player'
        mem_bt = wt_mod._new_floor_mem()
        mem_bt['portals'].add((0, 3))
        self.assertIsNone(wt.choose_next_board_target(grid_bt, (1, 3), 22, 23, mem_bt, hud, warp_target_depth=5))
        self.assertEqual(
            wt.choose_next_board_target(grid_bt, (1, 3), 22, 23, mem_bt, hud, warp_target_depth=None),
            (0, 3, 'portal_climb'),
        )
        self.assertEqual(
            wt.choose_next_board_target(grid_bt, (1, 3), 22, 22, mem_bt, hud, warp_target_depth=None),
            (0, 3, 'portal_advance'),
        )
        grid_d23 = [['wall'] * 8 for _ in range(8)]
        grid_d23[0][0] = 'stairs'
        grid_d23[0][1] = 'player'
        grid_d23[0][2] = 'bonfire_unlit'
        self.assertEqual(
            wt.choose_next_board_target(grid_d23, (0, 1), 23, 23, wt_mod._new_floor_mem(), hud, warp_target_depth=5),
            (0, 2, 'bonfire_light'),
        )
        grid_d23[0][2] = 'floor'
        self.assertIsNone(
            wt.choose_next_board_target(
                grid_d23, (0, 1), 23, 23, wt_mod._new_floor_mem(), hud,
                warp_target_depth=5, no_backtrack_depths={22},
            )
        )

        # 5. Combat healing still triggers below 12% enemy HP when boss is HP-locked (`slash == 0`) or Grimm < 25% HP.
        task_lock = self._make_task()
        cctx_lock = wt_mod._new_combat_ctx()
        cctx_lock.update(enemy_name='古王', enemy_hp=30000, watch_checked_empty=True)
        state_lock = {'combat': cctx_lock, 'deepest_depth': 22}
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.08), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=0.05), \
             mock.patch.object(wt_mod, 'ocr_int', side_effect=[22, 42, 540]), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=5), \
             mock.patch.object(wt_mod, 'is_break_active', return_value=False), \
             mock.patch.object(wt_mod, 'is_slash_disabled', return_value=False), \
             mock.patch.object(wt_mod, 'read_slash_damage', return_value=0), \
             mock.patch.object(wt_mod, 'is_mabel_body_targeted', return_value=False):
            task_lock._handle_combat_turn(state_lock)
        self.assertEqual(task_lock.device.click.call_args[0][0].name, 'WT_COMBAT_ITEMS')

        # 6. Replacing Vorpal Blade with another UR weapon (e.g. 玛丽苏的权杖) clears has_vorpal & want_forge_depth5
        #    so Grimm never ping-pongs Depth 25 <-> Depth 5 Mabel Forge!
        task_eq = self._make_task()
        st_eq = {'has_vorpal': True, 'vorpal_ur': False, 'want_forge_depth5': True, 'frontier_deaths': 1}
        modal_eq = {'left_btn_xy': (820, 620), 'right_btn_xy': (975, 620)}
        compare = _blank_frame(20)
        compare[142:214, 666:738] = wt._ur_icon('玛丽苏的枝杈', 72)
        with mock.patch.object(wt_mod, 'evaluate_equip_comparison', return_value=(True, '沃柏尔之刃', '玛丽苏的枝杈')):
            task_eq._handle_equip_compare(st_eq, compare, modal=modal_eq)
        self.assertTrue(st_eq['has_vorpal'])
        self.assertTrue(st_eq['want_forge_depth5'])
        self.assertEqual(st_eq['frontier_deaths'], 1)
        board = _blank_frame(20)
        board[125:152, 42:69] = wt.cv2.resize(wt.comparison_icon(compare), (27, 27), interpolation=wt.cv2.INTER_AREA)
        task_eq._confirm_equipment(st_eq, board)
        self.assertFalse(st_eq['has_vorpal'])
        self.assertFalse(st_eq['want_forge_depth5'])
        self.assertEqual(st_eq['frontier_deaths'], 0)

        # 7. Resuming underfoot on a known bonfire floor (Depth 26) supports `bonfire_warp_underfoot` to Depth 5
        #    while non-bonfire floors (Depth 18) still refuse underfoot bonfire taps.
        grid_bf26 = [['floor'] * 8 for _ in range(8)]
        grid_bf26[6][3] = 'player'
        self.assertEqual(
            wt.choose_next_board_target(grid_bf26, (6, 3), 26, 26, wt_mod._new_floor_mem(), hud, warp_target_depth=5),
            (6, 3, 'bonfire_warp_underfoot'),
        )
        self.assertIsNone(
            wt.choose_next_board_target(grid_bf26, (6, 3), 18, 20, wt_mod._new_floor_mem(), hud, warp_target_depth=5),
        )

        # 8. Depleted corpses (`勇者尸体 / 卡尔的遗体 · 行囊已经空了`) become walkable so Depth 7 col-0 corridor opens.
        task_d7 = self._make_task()
        task_d7.device.image = np.full((720, 1280, 3), 80, dtype=np.uint8)
        grid_d7 = [['wall'] * 8 for _ in range(8)]
        for r in range(1, 8):
            grid_d7[r][0] = 'floor'
        grid_d7[1][0] = 'player'
        grid_d7[4][0] = 'corpse'
        grid_d7[6][0] = 'corpse'
        grid_d7[7][1] = 'portal_open'
        fmem_d7 = wt_mod._new_floor_mem()
        fmem_d7['tiles'] = {(r, c): grid_d7[r][c] for r in range(8) for c in range(8) if (r, c) != (1, 0)}
        state_d7 = {
            'current_depth': 7, 'deepest_depth': 26, 'frontier_deaths': 0,
            'floors': {7: fmem_d7}, 'pending_target': (4, 0, 'explore_entity', (1, 0)),
            'last_player_pos': (1, 0), 'still_frames': 2, 'prev_board': None,
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
        }
        hud_d7 = {'depth': 7, 'hp': 540, 'max_hp': 540, 'hp_ratio': 1.0, 'atk': 317, 'def': 186, 'soul': 4965,
                  'obs_soul': 401, 'orbs': 6, 'keys': {'bronze': 1, 'blood': 3, 'master': 7}}
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d7), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid_d7, (1, 0))), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': '者尸1体 行己经空了。', 'is_depleted': True}):
            task_d7._step_board_explore(state_d7)
        self.assertIn((4, 0), fmem_d7['walkable'])

        # 9. Depth 27 Mabel rematch NPC menu (`邀舞（挑战）`, `is_enemy=False`): shop first if wanted, then challenge!
        mabel_opts = ['交谈', '魔法研修', '购买道具', '锻造', '邀舞（挑战）', '离开']
        mabel_enc = {'name': '梅尔', 'text': '梅尔 孔闪亮光的神秘少交。', 'is_enemy': False}
        self.assertEqual(
            wt.decide_floating_menu_action(mabel_opts, mabel_enc, hud_d7, depth=27, deepest_depth=27, want_shop=True),
            ('click', 2),
        )
        self.assertEqual(
            wt.decide_floating_menu_action(mabel_opts, mabel_enc, hud_d7, depth=27, deepest_depth=27, want_shop=False),
            ('click', 4),
        )

        # 10. Depth 28 (`深度 ???`) crimson floor at (4,2)/(4,3) classified as `wall` still routes from (7,3) to Siegfried (3,3),
        #     and once `boss_defeated=True`, clears straight through (2,3)/(3,3) to iron maiden (1,3).
        grid_d28 = [['entity'] * 8 for _ in range(8)]
        grid_d28[1][3] = 'wall'
        grid_d28[4][2] = grid_d28[4][3] = 'wall'
        grid_d28[5][2] = grid_d28[5][3] = grid_d28[6][2] = 'floor'
        grid_d28[7][3] = 'player'
        fmem_d28 = wt_mod._new_floor_mem()
        fmem_d28['done'] = {(5, 4), (6, 4), (5, 3), (5, 2), (6, 2), (6, 3), (7, 3), (4, 4)}
        hud_d28 = dict(hud_d7, depth=28, hp=503, max_hp=840, hp_ratio=0.60, bag_stock=2)
        self.assertEqual(
            wt.choose_next_board_target(grid_d28, (7, 3), 28, 28, fmem_d28, hud_d28),
            (3, 3, 'explore_entity'),
        )
        fmem_d28['boss_defeated'] = True
        for r in range(1, 5):
            for c in range(2, 6):
                if (r, c) != (1, 3):
                    grid_d28[r][c] = 'floor'
        self.assertEqual(
            wt.choose_next_board_target(grid_d28, (4, 3), 28, 28, fmem_d28, hud_d28),
            (1, 3, 'explore_entity'),
        )
        siegfried_est = wt.estimate_encounter(hud_d28, {'name': '齐格弗里德', 'hp': 45000, 'atk': 240, 'def': 70})
        self.assertIsNotNone(siegfried_est)
        self.assertTrue(siegfried_est['winnable'])

        # 11. Combat uses 海兰里斯酒 on major bosses and routes repeated lethal warnings to dodge instead of suicide.
        task_wine = self._make_task()
        task_wine.device.image = np.full((720, 1280, 3), 20, dtype=np.uint8)
        st_wine = {
            'current_depth': 28, 'deepest_depth': 28, 'last_hp_ratio': 0.8, 'last_hud': {},
            'combat': wt_mod._new_combat_ctx(),
        }
        st_wine['combat']['enemy_name'] = '齐格弗里德'
        st_wine['combat']['enemy_hp'] = 52000
        st_wine['combat']['turn_count'] = 8
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.80), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=0.60), \
             mock.patch.object(wt_mod, 'ocr_int', side_effect=[28, 672, 840]), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=5), \
             mock.patch.object(wt_mod, 'is_mabel_body_targeted', return_value=False), \
             mock.patch.object(wt_mod, 'is_slash_disabled', return_value=False), \
             mock.patch.object(wt_mod, 'read_slash_damage', return_value=260), \
             mock.patch.object(wt_mod, 'is_break_active', return_value=False):
            task_wine._handle_combat_turn(st_wine)
        self.assertTrue(st_wine['combat']['want_wine'])
        self.assertEqual(task_wine.device.click.call_args[0][0].name, 'WT_COMBAT_ITEMS')
        # Subsequent dodge flag clicks WT_COMBAT_DODGE
        st_wine['combat']['want_wine'] = False
        st_wine['combat']['try_dodge'] = True
        with mock.patch.object(wt_mod, 'player_hp_ratio', return_value=0.05), \
             mock.patch.object(wt_mod, 'enemy_hp_ratio', return_value=0.30), \
             mock.patch.object(wt_mod, 'ocr_int', side_effect=[28, 40, 840]), \
             mock.patch.object(wt_mod, 'count_orbs', return_value=1), \
             mock.patch.object(wt_mod, 'is_mabel_body_targeted', return_value=False), \
             mock.patch.object(wt_mod, 'is_slash_disabled', return_value=False), \
             mock.patch.object(wt_mod, 'read_slash_damage', return_value=1), \
             mock.patch.object(wt_mod, 'is_break_active', return_value=False):
            st_wine['combat']['items_checked_empty'] = True
            task_wine._handle_combat_turn(st_wine)
        self.assertEqual(task_wine.device.click.call_args[0][0].name, 'WT_COMBAT_DODGE')

        # 12. Active Depth 1 Finia restock must NOT be hijacked by Depth 5 Mabel restock upon landing on Depth 1.
        task_d1 = self._make_task()
        task_d1.device.image = np.full((720, 1280, 3), 80, dtype=np.uint8)
        grid_d1 = [['floor'] * 8 for _ in range(8)]
        grid_d1[7][2] = 'player'
        grid_d1[6][2] = 'npc'
        fmem_d1 = wt_mod._new_floor_mem()
        fmem_d1['tiles'] = {(r, c): grid_d1[r][c] for r in range(8) for c in range(8) if (r, c) != (7, 2)}
        st_d1 = {
            'current_depth': 1, 'deepest_depth': 28, 'frontier_deaths': 1,
            'want_restock_depth1': True, 'want_restock_depth5': False, 'restock_depth5_done': False,
            'floors': {1: fmem_d1}, 'pending_target': None, 'last_player_pos': (7, 2),
            'still_frames': 2, 'prev_board': None, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'bag_stock': 0,
        }
        hud_d1 = dict(hud_d28, depth=1, soul=262)
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d1), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid_d1, (7, 2))):
            task_d1._step_board_explore(st_d1)
        self.assertFalse(st_d1['want_restock_depth5'])
        self.assertEqual(st_d1['pending_target'][:3], (6, 2, 'finia_restock_detour'))

    def test_p0_2_no_progress_cap_and_fountain_leave_memory(self):
        # 1. Replay E7=(6,4) -> F7=(6,5) / E6=(5,4) fountain loop:
        #    even if F7 were misread as `entity` and E6 flickers `fountain <-> entity`, no 2nd round occurs.
        task = self._make_task()
        task.device.image = _blank_frame(80)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[6][4] = 'player'
        grid[6][5] = 'entity'    # inert wall-like adjacent target
        grid[5][4] = 'fountain'  # E6 fountain
        grid[7][4] = 'floor'
        fmem = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fmem, grid, (6, 4))
        state = {
            'current_depth': 22, 'deepest_depth': 22, 'frontier_deaths': 0,
            'floors': {22: fmem}, 'pending_target': None, 'last_player_pos': (6, 4),
            'still_frames': 2, 'prev_board': None, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(),
        }
        hud_full = {'depth': 22, 'hp': 630, 'max_hp': 630, 'hp_ratio': 1.0, 'atk': 274, 'def': 175, 'soul': 4626,
                    'obs_soul': 5036, 'orbs': 1, 'keys': {'bronze': 4, 'blood': 3, 'master': 4}}
        # E6 fountain leaves with reason=hp_full -> fountain stays sticky across `fountain <-> entity` flicker
        menu_f = {'x1': 700, 'y1': 430, 'x2': 890, 'y2': 530, 'rows': [(795, 455), (795, 505)], 'row_h': 44.0}
        state['pending_target'] = (5, 4, 'explore_entity', (6, 4))
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['使用泉水·40魂', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': '圣泉'}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_full):
            task._handle_floating_menu(state, menu_f)
        self.assertEqual(fmem['fountain_leaves'][(5, 4)]['reason'], 'hp_full')
        self.assertEqual(fmem['fountain_prices'][(5, 4)], 40)

        # Sparkle flicker (`fountain -> entity`) must NOT wipe fountain memory!
        grid_flicker = [list(r) for r in grid]
        grid_flicker[5][4] = 'entity'
        self.assertTrue(wt.update_floor_tiles(fmem, grid_flicker, (6, 4)))
        self.assertIn((5, 4), fmem['fountains'])
        self.assertIn((5, 4), fmem['fountain_leaves'])

        # Adjacent F7 fails twice (initial + 1 retry) -> immediately skipped; E6 is NOT retried at full HP.
        taps = []
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_full), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid_flicker, (6, 4))), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': ''}), \
             mock.patch.object(wt_mod, 'ocr_text_lines', return_value=''):
            for _ in range(4):
                state['still_frames'] = 2
                res = task._step_board_explore(state)
                if res == 'tapped':
                    taps.append(state['pending_target'][:2])
        self.assertEqual(taps, [(6, 5), (6, 5)])
        self.assertIn((6, 5), fmem['skipped'])
        self.assertNotIn((5, 4), taps)

        # 2. Fountain re-activates when HP drops and souls cover price; respects `no_soul` and `unreadable` caps.
        self.assertFalse(wt.fountain_usable(fmem, (5, 4), hud_full, force_heal=False))
        self.assertTrue(wt.fountain_usable(fmem, (5, 4), dict(hud_full, hp=440, hp_ratio=0.70), force_heal=False))
        fmem['fountain_leaves'][(5, 4)] = {'reason': 'no_soul', 'price': 40, 'soul': 10, 'hp_ratio': 0.5, 'checks': 1}
        self.assertFalse(wt.fountain_usable(fmem, (5, 4), dict(hud_full, hp_ratio=0.5, soul=30), force_heal=True))
        self.assertTrue(wt.fountain_usable(fmem, (5, 4), dict(hud_full, hp_ratio=0.5, soul=40), force_heal=True))
        fmem['fountain_leaves'][(5, 4)] = {'reason': 'unreadable', 'price': None, 'soul': 100, 'hp_ratio': 0.5, 'checks': 2}
        self.assertFalse(wt.fountain_usable(fmem, (5, 4), dict(hud_full, hp_ratio=0.5, soul=100), force_heal=True))

        # 3. Legitimate second interactions are preserved: combat->pickup, chest->loot, key->door, lever->portal.
        fmem2 = wt_mod._new_floor_mem()
        g2 = [['floor'] * 8 for _ in range(8)]
        g2[2][2] = 'chest'
        g2[2][3] = 'door'
        g2[0][3] = 'portal_closed'
        g2[3][2] = 'player'
        wt.update_floor_tiles(fmem2, g2, (3, 2))
        fmem2['skipped'].add((2, 2))
        fmem2['locked_doors'].add((2, 3))
        fmem2['lock_keys'][(2, 3)] = ('bronze', 1)
        fmem2['last_keys'] = {'bronze': 0}
        # Chest drops pickup & lever opens portal (2 settled frames confirm structural changes)
        g2_after = [list(r) for r in g2]
        g2_after[2][2] = 'pickup'
        g2_after[0][3] = 'portal_open'
        self.assertFalse(wt.update_floor_tiles(fmem2, g2_after, (3, 2)))
        self.assertTrue(wt.update_floor_tiles(fmem2, g2_after, (3, 2)))
        self.assertNotIn((2, 2), fmem2['skipped'])
        # Acquiring bronze key reopens locked door
        self.assertEqual(wt.refresh_locks(fmem2, {'bronze': 1}), {(2, 3)})
        self.assertNotIn((2, 3), fmem2['locked_doors'])
        # No-player frame emits zero clicks
        task.device.click.reset_mock()
        state['still_frames'] = 2
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_full), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g2_after, None)):
            self.assertEqual(task._step_board_explore(state), 'no_player')
        task.device.click.assert_not_called()

    @mock.patch('module.base.timer.time', return_value=100)
    def test_learned_spell_waits_for_letter_without_aborting_floor(self, clock):
        task = self._make_task()
        spell = task.device.image
        spell[173:176, 286:995] = spell[560:563, 286:995] = (175, 70, 115)
        spell[173:563, 286:289] = spell[173:563, 992:995] = (175, 70, 115)
        letter = spell.copy()
        end = _blank_frame()
        frames = iter([(102.1, spell), (104, spell), (106, spell), (108, spell),
                       (112, spell), (115, letter), (115.2, letter), (117, end)])

        def screenshot():
            clock.return_value, task.device.image = next(frames)

        task.device.screenshot.side_effect = screenshot
        task._handle_clarity_if_shown = lambda: None
        task.appear = lambda button, **kw: button is assets.WINTER_TOWER_SETTLE_CONFIRM and task.device.image is end
        with mock.patch.object(wt_mod, 'read_modal_title', side_effect=lambda img, modal:
                               '少萨娜的信件1' if img is letter else '学会·UEEN假面'):
            self.assertEqual(task._run_tower_loop(), 'done')
        names = [call[0][0].name for call in task.device.click.call_args_list]
        self.assertEqual(names[:-1], ['WT_SPELL_CONTINUE'] * 3 + ['WT_MODAL_CLOSE'])

    @mock.patch('module.base.timer.time', return_value=100)
    def test_learned_spell_exit_is_bounded_on_frozen_preview(self, clock):
        task = self._make_task()
        task.appear = lambda *args, **kw: False
        task.device.screenshot.side_effect = lambda: setattr(clock, 'return_value', clock.return_value + 1)
        with mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value={'right_btn_xy': (904, 524)}), \
             mock.patch.object(wt_mod, 'read_modal_title', return_value='学会·□UEEN假面'):
            with self.assertRaisesRegex(wt_mod.GameStuckError, '学会法术'):
                task._exit_tower()
        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['WT_SPELL_CONTINUE'] * 4)

    def test_keep_equipment_retries_once_across_both_detectors(self):
        task = self._make_task()
        state = {}
        img = task.device.image
        modal = {'right_btn_xy': (978, 653)}
        with mock.patch.object(wt_mod, 'evaluate_equip_comparison', side_effect=[
                (False, 'A', 'B'), (True, 'A', 'B'), (False, 'A', 'B'),
                (False, 'A', 'C'), (False, 'A', 'C')]):
            task._handle_equip_compare(state, img)
            task._handle_equip_compare(state, img, modal)
            self.assertIs(task._handle_equip_compare(state, img), False)
            self.assertEqual(task.device.click.call_count, 2)
            task._handle_equip_compare(state, img)
            task._confirm_equipment(state, img)
            task._handle_equip_compare(state, img)
        self.assertEqual([c[0][0].name for c in task.device.click.call_args_list], ['WT_EQUIP_KEEP'] * 4)
        self.assertNotIn('pending_equip', state)

    @mock.patch('module.base.timer.time', return_value=100)
    def test_story_skip_waits_for_new_text_and_bounds_retries(self, clock):
        task = self._make_task()
        img = task.device.image
        for stamp in (100, 100.8, 101.6, 103.6, 104.4, 105.2):
            clock.return_value = stamp
            task._skip_story(img, False)
        self.assertEqual(task.device.click.call_count, 2)
        img[610:620, 200:290] = 220
        task._skip_story(img, False)
        self.assertEqual(task.device.click.call_count, 3)

    @mock.patch('module.base.timer.time', return_value=100)
    def test_settlement_relocates_from_bottom_on_each_confirm(self, clock):
        task = self._make_task()
        button = assets.WINTER_TOWER_SETTLE_CONFIRM
        title = wt.load_image(button.file)[234:274, 560:720]
        self.addCleanup(button.clear_offset)
        task.appear = lambda btn, **kw: btn is button and button.match(task.device.image, **kw)

        def frames(**kwargs):
            # +0 and +155 have opposite title/button displacements. A frozen dialog gets only one retry.
            for top, bottom, shift in [(211, 508, 0), (196, 523, -14), (196, 523, -14)]:
                img = _blank_frame()
                img[top:bottom + 1, 434:846] = (175, 70, 115)
                img[top + 3:bottom - 2, 437:843] = 20
                img[234 + shift:274 + shift, 560:720] = title
                task.device.image = img
                clock.return_value += 2
                yield img

        task.loop = frames
        with self.assertRaises(wt_mod.GameStuckError):
            task._exit_tower()
        self.assertEqual([c[0][0].button for c in task.device.click.call_args_list],
                         [(631, 459, 647, 475), (631, 474, 647, 490)])

    @mock.patch('module.base.timer.time', return_value=100)
    def test_settlement_guard_spans_victory_and_exit(self, clock):
        task = self._make_task()
        task._clear_floor_failure = mock.Mock()
        task._clear_run_memory = mock.Mock()
        task._report_progress = mock.Mock()
        task._handle_clarity_if_shown = lambda: None
        task.appear = lambda btn, **kw: btn is assets.WINTER_TOWER_HUB_CHECK and clock.return_value >= 105
        clicked_at = []
        task.device.click.side_effect = lambda btn: clicked_at.append(clock.return_value)
        modal = dict(x1=434, x2=845, y1=196, y2=523, right_btn_xy=(755, 485), left_btn_xy=(597, 485))

        def frames(**kwargs):
            for stamp in (100, 100.174, 101, 102, 104, 105):
                clock.return_value = stamp
                yield task.device.image

        task.loop = frames
        with mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=modal), \
             mock.patch.object(wt_mod, 'read_modal_title', return_value='本`次结^算'):
            self.assertEqual(task._run_tower_loop(), 'done')
            self.assertTrue(task._exit_tower())
        self.assertEqual(clicked_at, [100, 102])
        self.assertEqual([c[0][0].name for c in task.device.click.call_args_list],
                         ['WT_VICTORY_OK', 'WT_SETTLE_CENTER'])

    def test_exit_limits_frozen_keep_button(self):
        task = self._make_task()
        task.loop = lambda **kw: range(6)
        task.appear = lambda btn, **kw: btn is assets.WINTER_TOWER_EQUIP_COMPARE
        with mock.patch.object(wt_mod, 'Timer') as timer:
            timer.return_value.reached.return_value = True
            with self.assertRaises(wt_mod.GameStuckError):
                task._exit_tower()
        self.assertEqual(task.device.click.call_count, 2)

    def test_p0_3_confirm_modal_one_shot_and_stall_guard(self):
        # 1. Synthetic `确认锻造` popup matching `log/error/1798173859315/` geometry (y=175..544, button y=450..504).
        #    Must click exact crimson button center y≈477 (NOT y2-38=506!) and submit at most once!
        img = _blank_frame(20)
        img[175:178, 364:916] = (175, 70, 115)
        img[542:545, 364:916] = (175, 70, 115)
        img[175:545, 364:367] = (175, 70, 115)
        img[175:545, 913:916] = (175, 70, 115)
        # Crimson `确认锻造` button inside y=450..503, x=648..878
        img[450:504, 648:878] = (145, 45, 75)

        modal = wt.detect_generic_pink_modal(img)
        self.assertIsNotNone(modal)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['确认锻造', '沃柏尔之刃 SR+0->+1', '消耗 64 魂 剩余 3142 魂']):
            cm = wt.detect_confirm_modal(img, modal)
        self.assertIsNotNone(cm)
        self.assertEqual(cm['kind'], 'forge')
        self.assertTrue(cm['is_vorpal_target'])
        self.assertEqual(cm['cost'], 64)
        self.assertEqual(cm['remain'], 3142)
        self.assertTrue(465 <= cm['confirm_xy'][1] <= 490, f"confirm_xy={cm['confirm_xy']} must land inside button")

        # 2. Loop test on repeated identical modal frames:
        #    Frame 1 (no forge intent) -> WT_FORGE_CANCEL; Frame 2 (same) -> WT_FORGE_CANCEL;
        #    Frame 3 (same, count==2) -> WT_MODAL_CLOSE_X; Frame 4 (same, count==3) -> returns 'stalled' (bounded!).
        task = self._make_task()
        frames = [img.copy() for _ in range(6)]
        idx = {'i': 0}

        def fake_loop(timeout=1800, skip_first=True):
            while idx['i'] < len(frames):
                task.device.image = frames[idx['i']]
                yield idx['i']
                idx['i'] += 1

        task.loop = fake_loop
        task.appear = lambda *a, **kw: False
        task._handle_clarity_if_shown = lambda: None
        with mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_confirm_modal', return_value=cm), \
             mock.patch.object(wt_mod, 'Timer') as mock_timer:
            mock_timer.return_value.reached.return_value = True
            res = task._run_tower_loop()
        self.assertEqual(res, 'stalled')
        names = [c[0][0].name for c in task.device.click.call_args_list]
        self.assertEqual(names, ['WT_FORGE_CANCEL', 'WT_FORGE_CANCEL', 'WT_MODAL_CLOSE_X'])
        self.assertNotIn('WT_FORGE_CONFIRM', names)

        # 3. With valid forge intent, submits WT_FORGE_CONFIRM AT MOST ONCE on identical frames (never double-spends!).
        task2 = self._make_task()
        idx2 = {'i': 0}

        def fake_loop2(timeout=1800, skip_first=True):
            while idx2['i'] < len(frames):
                task2.device.image = frames[idx2['i']]
                yield idx2['i']
                idx2['i'] += 1

        task2.loop = fake_loop2
        task2.appear = lambda *a, **kw: False
        task2._handle_clarity_if_shown = lambda: None
        # Seed pending_forge_confirm by simulating clicking WT_FORGE_ENHANCE on frame 0 (forge modal -> confirm modal)
        forge_img = _blank_frame(20)
        forge_img[82:85, 110:1170] = (175, 70, 115)
        forge_img[636:639, 110:1170] = (175, 70, 115)
        forge_img[82:639, 110:113] = (175, 70, 115)
        forge_img[82:639, 1167:1170] = (175, 70, 115)
        frames2 = [forge_img, img.copy(), img.copy(), img.copy(), img.copy()]
        frames[:] = frames2
        with mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_confirm_modal', side_effect=[None, cm, cm, cm, cm]), \
             mock.patch.object(wt_mod, 'read_modal_title', return_value='梅贝尔·锻造'), \
             mock.patch.object(wt_mod, 'inspect_forge_modal', return_value={'weapon': '沃柏尔之刃', 'can_forge': True, 'is_vorpal_target': True, 'is_vorpal_ur': False}), \
             mock.patch.object(wt_mod, 'Timer') as mock_timer:
            mock_timer.return_value.reached.return_value = True
            res2 = task2._run_tower_loop()
        self.assertEqual(res2, 'stalled')
        names2 = [c[0][0].name for c in task2.device.click.call_args_list]
        self.assertEqual(names2.count('WT_FORGE_CONFIRM'), 1)
        self.assertEqual(names2, ['WT_FORGE_ENHANCE', 'WT_FORGE_CONFIRM', 'WT_CONFIRM_CANCEL', 'WT_MODAL_CLOSE_X'])

    def test_p1_1_cross_restart_floor_memory_validation_and_isolation(self):
        import tempfile
        from module.resonance import winter_tower_state as wts

        # Build two distinct Depth 11 layouts (same portal/stairs, different walls)
        g_a = [['floor'] * 8 for _ in range(8)]
        for r in range(8):
            g_a[r][0] = 'wall'
            g_a[r][7] = 'wall'
        g_a[0][2] = 'portal_open'
        g_a[7][4] = 'stairs'
        g_a[3][3] = 'chest'
        g_a[4][4] = 'player'

        g_b = [list(row) for row in g_a]
        for r in range(8):
            g_b[r][0] = 'floor'
            g_b[r][3] = 'wall'

        hud11 = {'depth': 11, 'hp': 450, 'max_hp': 480, 'hp_ratio': 0.94, 'atk': 190, 'def': 120, 'soul': 800,
                 'obs_soul': 1200, 'orbs': 3, 'keys': {'bronze': 1, 'blood': 1, 'master': 2}}
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            with mock.patch.object(wt_mod, 'WINTER_TOWER_STATE_DIR', tmp_path):
                # 1. Save verified memory for instance A (chest (3,3) done, pending fight/buy MUST NOT persist)
                t_a = self._make_task()
                t_a.config.config_name = 'inst_A'
                t_a.config.ResonanceWinterTower_Difficulty = 'mengmei'
                fm_a = wt_mod._new_floor_mem()
                fm_a['done'].add((3, 3))
                fm_a['walls'].add((5, 5))
                fm_a['layout'] = wts.floor_layout_fingerprint(g_a)
                st_a = {
                    'current_depth': 11, 'deepest_depth': 11, 'floors': {11: fm_a},
                    'last_hud': dict(hud11), 'pending_fight': ((2, 2), 'explore_entity'),
                    'pending_forge_confirm': True, 'pending_shop_confirm': True,
                }
                t_a._record_new_run_started()
                t_a._save_run_memory(st_a)

                # Daily state and memory share one consolidated per-instance JSON file without clobbering each other
                daily_a = wts.load_winter_tower_state('inst_A', state_dir=tmp_path)
                self.assertEqual(daily_a['runs'], 1)
                self.assertTrue(wts.load_winter_tower_memory('inst_A', state_dir=tmp_path))
                self.assertEqual(
                    sorted(p.name for p in tmp_path.glob('*.json')),
                    ['resonance_inst_A.json'],
                )

                # 2. Same instance + same run + matching layout restores `done={(3,3)}` (does not re-loot chest!)
                t_a2 = self._make_task()
                t_a2.config.config_name = 'inst_A'
                t_a2.config.ResonanceWinterTower_Difficulty = 'mengmei'
                st_a2 = {'current_depth': 11, 'deepest_depth': None, 'floors': {}}
                self.assertTrue(t_a2._try_restore_floor_memory(st_a2, 11, g_a, hud11))
                self.assertIn((3, 3), st_a2['floors'][11]['done'])
                self.assertIn((5, 5), st_a2['floors'][11]['walls'])
                self.assertNotIn('pending_fight', st_a2)
                self.assertNotIn('pending_forge_confirm', st_a2)

                # 3. Different instance (`inst_B`) never inherits `inst_A`'s cache
                t_b = self._make_task()
                t_b.config.config_name = 'inst_B'
                t_b.config.ResonanceWinterTower_Difficulty = 'mengmei'
                st_b = {'current_depth': 11, 'deepest_depth': None, 'floors': {}}
                self.assertFalse(t_b._try_restore_floor_memory(st_b, 11, g_a, hud11))

                # 4. Layout mismatch on same floor rejects stale done markers
                st_mis = {'current_depth': 11, 'deepest_depth': None, 'floors': {}}
                self.assertFalse(t_a2._try_restore_floor_memory(st_mis, 11, g_b, hud11))

                # 5. Difficulty change or external restart (stats reset to Depth 1) invalidates cache
                t_diff = self._make_task()
                t_diff.config.config_name = 'inst_A'
                t_diff.config.ResonanceWinterTower_Difficulty = 'mizui'
                st_diff = {'current_depth': 11, 'deepest_depth': None, 'floors': {}}
                self.assertFalse(t_diff._try_restore_floor_memory(st_diff, 11, g_a, hud11))
                self.assertEqual(wts.load_winter_tower_memory('inst_A', state_dir=tmp_path), {})

                # 6. Corrupted cache section is ignored gracefully without crashing or wiping daily state
                wts.save_winter_tower_memory('inst_A', 'corrupt', state_dir=tmp_path)
                st_corrupt = {'current_depth': 11, 'deepest_depth': None, 'floors': {}}
                self.assertFalse(t_a2._try_restore_floor_memory(st_corrupt, 11, g_a, hud11))

                # 7. New run start (`_record_new_run_started`) clears cache so chests on Depth 11 can be looted again
                t_a._save_run_memory(st_a)
                self.assertTrue(wts.load_winter_tower_memory('inst_A', state_dir=tmp_path))
                t_a._record_new_run_started()
                self.assertEqual(wts.load_winter_tower_memory('inst_A', state_dir=tmp_path), {})
                self.assertEqual(wts.load_winter_tower_state('inst_A', state_dir=tmp_path)['runs'], 2)

    def test_p1_2_layout_hint_matching_and_conservative_fallback(self):
        from module.resonance import winter_tower_state as wts

        # 1. Depth 4, 10, 11 match their verified templates; Depth 23-28 never return a solidified template.
        g4, p4 = wt.classify_board(TestWinterTowerScreenshots.frame('154_depth4_clean'))
        self.assertEqual(wt.match_floor_layout_hint(4, g4)['id'], 'd4_boss_vault')
        g10, _ = wt.classify_board(TestWinterTowerScreenshots.frame('live_end_17'))
        self.assertEqual(wt.match_floor_layout_hint(10, g10)['id'], 'd10_boss_vault')
        g11, p11 = wt.classify_board(TestWinterTowerScreenshots.frame('live_d11'))
        self.assertEqual(wt.match_floor_layout_hint(11, g11)['id'], 'd11_symmetry_hall')
        g23, _ = wt.classify_board(TestWinterTowerScreenshots.frame('d23_crimson_h6_wall'))
        for d in (23, 24, 25, 26, 27, 28):
            self.assertIsNone(wt.match_floor_layout_hint(d, g23))

        # 2. Depth 11 layout hint orders repeated combat spots conservatively via `explore_entity` (never skips stat check).
        g11_combat = [list(row) for row in g11]
        g11_combat[1][6] = 'floor'
        g11_combat[3][1] = 'floor'
        g11_combat[5][2] = 'floor'
        g11_combat[5][3] = 'floor'
        g11_combat[6][1] = 'floor'
        g11_combat[6][5] = 'floor'
        g11_combat[4][0] = 'enemy'
        g11_combat[4][7] = 'enemy'
        fm11 = wt_mod._new_floor_mem()
        fm11['done'].update({(7, 3), (7, 4), (4, 3), (0, 2)})
        hud11 = {'depth': 11, 'hp': 450, 'max_hp': 450, 'hp_ratio': 1.0, 'atk': 180, 'def': 110, 'soul': 500, 'keys': {}}
        tgt11 = wt.choose_next_board_target(g11_combat, p11, 11, 11, fm11, hud11)
        self.assertIsNotNone(tgt11)
        self.assertEqual(tgt11[2], 'explore_entity')  # Must still inspect live enemy stats before fighting!

        # 3. Depth 1 same-exit (`H1=(0,7)`) different-wall layouts are clearly distinguishable.
        g1_a, _ = wt.classify_board(TestWinterTowerScreenshots.frame('fresh_batch3_end'))
        g1_b = [['floor'] * 8 for _ in range(8)]
        g1_b[0][7] = 'portal_open'
        for r in range(1, 7):
            g1_b[r][2] = 'wall'
            g1_b[r][5] = 'wall'
        self.assertFalse(wts.layout_matches(wts.floor_layout_fingerprint(g1_a), g1_b))

        # 4. Depth 21 B4=(3,1) is handled dynamically as combat OR door purely from live encounter/menu (no hardcoding).
        hud21 = {'depth': 21, 'hp': 540, 'max_hp': 540, 'hp_ratio': 1.0, 'atk': 240, 'def': 155, 'soul': 1000,
                 'keys': {'bronze': 1, 'blood': 1, 'master': 1}}
        self.assertEqual(
            wt.decide_floating_menu_action(['战斗', '离开'], {'is_enemy': True, 'hp': 600, 'atk': 150, 'def': 50}, hud21, 21, 21),
            ('click', 0),
        )
        self.assertEqual(
            wt.decide_floating_menu_action(['开门·消耗古铜钥匙×1', '离开'], {'is_locked': True}, hud21, 21, 21),
            ('click', 0),
        )

    def test_exit_tower_fails_fast_on_unresponsive_back_and_preserves_fail_count(self):
        import tempfile
        import types
        from pathlib import Path
        from unittest import mock
        from module.exception import GameStuckError, TaskFailed
        from module.resonance import winter_tower_state as wts

        # 1. Frozen board UI: WINTER_TOWER_BACK never opens settle modal -> fails fast after 4 clicks (not 12!)
        board = np.zeros((720, 1280, 3), dtype=np.uint8)
        frames = [board.copy() for _ in range(12)]
        idx = [0]
        clicks = []
        task = wt_mod.ResonanceWinterTower.__new__(wt_mod.ResonanceWinterTower)
        task.device = types.SimpleNamespace(
            image=frames[0],
            click=lambda btn: clicks.append(getattr(btn, 'name', str(btn))),
            stuck_record_clear=lambda: None,
            click_record_clear=lambda: None,
        )

        def fake_loop(timeout=35):
            while idx[0] < len(frames):
                task.device.image = frames[idx[0]]
                idx[0] += 1
                yield None

        task.loop = fake_loop
        # A missed template on intervening frames must not reset the click budget.
        task.appear = lambda btn, offset=None: btn is assets.WINTER_TOWER_BACK and idx[0] % 2
        task.appear_then_click = lambda *a, **kw: False
        with mock.patch.object(wt_mod, 'Timer', lambda *a, **kw: types.SimpleNamespace(reached=lambda: True, reset=lambda: None, start=lambda: None)), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'detect_floating_menu', return_value=None):
            with self.assertRaises(GameStuckError):
                task._exit_tower()
        self.assertEqual(clicks, ['WINTER_TOWER_BACK'] * 4)
        self.assertEqual(idx[0], 9)

        # 2. Frozen exit does NOT poison fail_count; clean exit on genuine stall DOES record fail_count.
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            with mock.patch.object(wt_mod, 'WINTER_TOWER_STATE_DIR', tmp_path):
                t = wt_mod.ResonanceWinterTower.__new__(wt_mod.ResonanceWinterTower)
                t.config = types.SimpleNamespace(
                    config_name='freeze_test',
                    task_delay=lambda **kw: None,
                )
                t.ui_ensure = lambda *a, **kw: None
                t.ui_goto_main = lambda *a, **kw: None
                t._open_winter_tower_hub = lambda: True
                t._enter_winter_tower = lambda: True
                t._report_progress = lambda *a, **kw: None

                def stall_loop():
                    t._wt_stall_depth = 1
                    return 'stalled'

                t._run_tower_loop = stall_loop
                from module.device.screenshot import Screenshot
                t.device = Screenshot.__new__(Screenshot)
                t.device.config = types.SimpleNamespace(SCREEN_SHOT_SAVE_FOLDER=tmpdir)
                t.device._last_save_time = {}
                t.device.image = _blank_frame(80)
                t.device.image[300:400, 500:600] = (173, 48, 90)
                t._exit_tower = lambda: (_ for _ in ()).throw(GameStuckError('frozen'))
                with self.assertRaises(GameStuckError):
                    t.run()
                shots = list((tmp_path / 'winter_tower_stalled').glob('*.png'))
                self.assertEqual(len(shots), 1)
                np.testing.assert_array_equal(wt.load_image(str(shots[0])), t.device.image)
                st_frozen = wts.load_winter_tower_state('freeze_test', state_dir=tmp_path)
                self.assertEqual(st_frozen.get('fail_count', 0), 0)
                self.assertIsNone(st_frozen.get('fail_depth'))

                # Clean exit on genuine stall records fail_count = 1
                t._exit_tower = lambda: True
                t.device.save_screenshot = mock.Mock(side_effect=OSError('disk full'))
                with self.assertRaises(TaskFailed):
                    t.run()
                st_real = wts.load_winter_tower_state('freeze_test', state_dir=tmp_path)
                self.assertEqual(st_real['fail_count'], 1)
                self.assertEqual(st_real['fail_depth'], 1)

    def test_depth7_recheck_stale_wall_before_closed_portal(self):
        task = self._make_task()
        task.device.image = _blank_frame(80)
        layout = 'S...#... ##.##... ....#... .#####D# ...#...# ##.#D#.# .....#.P .#######'
        kinds = {'S': 'stairs', '.': 'floor', '#': 'wall', 'D': 'door', 'P': 'portal_closed'}
        grid = [[kinds[ch] for ch in row] for row in layout.split()]
        grid[0][2], grid[4][0], grid[7][0] = 'player', 'entity', 'lever'
        mem = wt_mod._new_floor_mem()
        mem['walls'].update({(1, 1), (1, 3), (4, 0)})
        mem['tiles'][(4, 0)] = 'wall'
        hud = {'depth': 7, 'hp': 510, 'max_hp': 510, 'hp_ratio': 1., 'atk': 138,
               'def': 93, 'soul': 531, 'keys': {}, 'orbs': 0}
        state = dict(current_depth=7, deepest_depth=7, frontier_deaths=0, floors={7: mem},
                     pending_target=None, last_player_pos=(0, 2), restored_floors={7},
                     stall=wt_mod.Timer(90).start(), combat=wt_mod._new_combat_ctx())
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (0, 2))):
            for expected in ('confirm_done', 'stalled'):
                state.update(prev_board=None, no_target_streak=4, empty_snapshot=(7, (0, 2)), still_frames=2)
                self.assertEqual(task._step_board_explore(state), expected)
                if expected == 'confirm_done':
                    wt.update_floor_tiles(mem, grid, (0, 2))
                    self.assertEqual(mem['walls'], {(1, 1), (1, 3)})
                    self.assertNotIn((4, 0), mem['walkable'])
                    self.assertEqual(wt.choose_next_board_target(grid, (0, 2), 7, 7, mem, hud),
                                     (4, 0, 'explore_entity'))
                    mem['walls'].add((4, 0))
        task.device.click.assert_not_called()

    def test_depth20_reinspect_unreadable_guard_before_closed_portal(self):
        task = self._make_task()
        task.device.image = _blank_frame(80)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[4][0:2] = ['entity', 'player']
        grid[0][3] = 'portal_closed'
        grid[3][0] = 'lever'
        hud = {'depth': 20, 'hp': 570, 'max_hp': 570, 'hp_ratio': 1., 'atk': 251, 'def': 168,
               'soul': 3873, 'obs_soul': 154, 'keys': {}, 'orbs': 3}
        state = dict(current_depth=20, deepest_depth=20, frontier_deaths=0, floors={},
                     pending_target=(4, 0, 'explore_entity', (4, 1)), last_player_pos=(4, 1),
                     stall=wt_mod.Timer(90).start(), prev_board=None, combat=wt_mod._new_combat_ctx())
        enemy = dict(is_enemy=True, hp=870, atk=223, name='之魂')
        enemy['def'] = 77
        menu = dict(rows=[(320, 210), (320, 260)], x1=240, x2=400, y1=190, y2=280)
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['战{^', '惑']), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=enemy), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (4, 1))):
            task._handle_floating_menu(state, menu)
            task.device.click.assert_not_called()
            task._handle_floating_menu(state, menu)
            mem = state['floors'][20]
            wt.update_floor_tiles(mem, grid, (4, 1))
            self.assertTrue(mem['deferred_enemies'][(4, 0)]['unclear_menu'])
            for expected in ('confirm_done', 'stalled'):
                mem['done'].add((4, 0))
                state.update(no_target_streak=4, empty_snapshot=(20, (4, 1)), still_frames=2)
                self.assertEqual(task._step_board_explore(state), expected)
                if expected == 'confirm_done':
                    self.assertEqual(wt.choose_next_board_target(grid, (4, 1), 20, 20, mem, hud),
                                     (4, 0, 'explore_entity'))
                    mem['deferred_enemies'][(4, 0)] = dict(enemy, unclear_menu=True)

    def test_exhausted_recovery_requires_another_reachable_origin(self):
        task = self._make_task()
        task.device.image = _blank_frame(80)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[3][0], grid[4][1], grid[6][7] = 'player', 'pickup', 'portal_closed'
        grid[4][0] = 'corpse'
        start, target = (3, 0), (4, 1)
        hud = dict(depth=7, hp_ratio=1., keys={}, soul=0)
        for kind in ('wall', 'door', 'floor'):
            grid[3][1] = kind
            mem = wt_mod._new_floor_mem()
            mem['done'].add((4, 0))
            mem['skipped'].add(target)
            mem['attempts'][target] = mem['taps'][(start, target)] = 3
            state = dict(current_depth=7, deepest_depth=7, floors={7: mem}, restored_floors={7},
                         frontier_deaths=0, pending_target=None, stall=wt_mod.Timer(90).start(),
                         no_target_streak=4, still_frames=2, last_player_pos=start, empty_snapshot=(7, start))
            if kind == 'door':
                mem['locked_doors'].add((3, 1))
            with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
                 mock.patch.object(wt_mod, 'classify_board', return_value=(grid, start)):
                self.assertEqual(task._step_board_explore(state), 'tapped' if kind == 'floor' else 'stalled')
            self.assertIn(target, mem['skipped'])
            self.assertEqual(mem['taps'][(start, target)], 3)
        grid[3][0:2] = ['floor', 'player']
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (3, 1))):
            for _ in range(9):
                state.update(prev_board=None, still_frames=2)
                if task._step_board_explore(state) == 'tapped':
                    break
        self.assertEqual([c[0][0].name for c in task.device.click.call_args_list], ['WT_TILE_3_1', 'WT_TILE_4_1'])
        self.assertEqual(mem['taps'][(start, target)], 3)

    def test_one_shot_recovery_for_transiently_skipped_blocker_before_portal(self):
        # Depth 2 scenario: adjacent wolf at (0,3) was swallowed by a post-spell-learn animation and skipped,
        # blocking the lever/portal_closed at (6,7). Before stalling, one-shot recovery re-tries (0,3) once,
        # and still stalls cleanly if (0,3) remains unresponsive after recovery.
        task = self._make_task()
        task.device.image = _blank_frame(80)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[0][4] = 'player'
        grid[0][3] = 'entity'
        grid[6][7] = 'portal_closed'
        fmem = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fmem, grid, (0, 4))
        fmem['skipped'].add((0, 3))
        fmem['attempts'][(0, 3)] = 2
        state = {
            'current_depth': 2, 'deepest_depth': 2, 'frontier_deaths': 0,
            'floors': {2: fmem}, 'pending_target': None, 'last_player_pos': (0, 4),
            'still_frames': 2, 'prev_board': None, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 4, 'empty_snapshot': (2, (0, 4)),
            'combat': wt_mod._new_combat_ctx(),
        }
        hud = {'depth': 2, 'hp': 360, 'max_hp': 360, 'hp_ratio': 1.0, 'atk': 76, 'def': 66, 'soul': 113,
               'obs_soul': 113, 'orbs': 2, 'keys': {'bronze': 0, 'blood': 0, 'master': 0}}
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (0, 4))), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': ''}), \
             mock.patch.object(wt_mod, 'ocr_text_lines', return_value=''):
            # 5th empty frame triggers one-shot recovery instead of immediate stall
            res_recover = task._step_board_explore(state)
            self.assertEqual(res_recover, 'confirm_done')
            self.assertTrue(fmem['skipped_recovery_done'])
            self.assertNotIn((0, 3), fmem['skipped'])
            # Next step retries (0,3)
            state['still_frames'] = 2
            res_tap = task._step_board_explore(state)
            self.assertEqual(res_tap, 'tapped')
            self.assertEqual(state['pending_target'][:2], (0, 3))
            # If (0,3) still fails after one-shot recovery, it is NOT recovered a second time -> stalls cleanly
            fmem['skipped'].add((0, 3))
            state['pending_target'] = None
            state['no_target_streak'] = 4
            state['empty_snapshot'] = (2, (0, 4))
            state['still_frames'] = 2
            self.assertEqual(task._step_board_explore(state), 'stalled')

    def test_looted_corpse_becomes_walkable_corridor_after_menu(self):
        # Depth 3 scenario: looting corridor corpse (1,7) via `搜刮` (grants spell modal) keeps the corpse sprite,
        # so inspect_after_menu must mark (1,7) done & walkable so Grimm walks through to (1,6)/(0,1).
        task = self._make_task()
        task.device.image = _blank_frame(80)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[2][7] = 'player'
        grid[1][7] = 'corpse'
        grid[1][6] = 'floor'
        grid[1][5] = 'lever'
        grid[0][1] = 'portal_closed'
        fmem = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fmem, grid, (2, 7))
        state = {
            'current_depth': 3, 'deepest_depth': 3, 'frontier_deaths': 0,
            'floors': {3: fmem}, 'pending_target': (1, 7, 'explore_entity', (2, 7)),
            'last_player_pos': (2, 7), 'still_frames': 2, 'prev_board': None,
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(),
        }
        hud = {'depth': 3, 'hp': 360, 'max_hp': 360, 'hp_ratio': 1.0, 'atk': 85, 'def': 71, 'soul': 252,
               'obs_soul': 139, 'orbs': 2, 'keys': {'bronze': 0, 'blood': 0, 'master': 0}}
        menu = {'x1': 720, 'y1': 100, 'x2': 900, 'y2': 190, 'rows': [(810, 122), (810, 166)], 'row_h': 44.0}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['搜刮', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': '冒险者尸体 倒下的勇者'}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            task._handle_floating_menu(state, menu)
        self.assertEqual(state['inspect_after_menu'], (3, (1, 7), True))
        # After loot modal closes, corpse sprite stays on (1,7); next board step unlocks corridor through (1,7)
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (2, 7))):
            res = task._step_board_explore(state)
        self.assertIn((1, 7), fmem['done'])
        self.assertIn((1, 7), fmem['walkable'])
        self.assertNotIn((1, 7), fmem['skipped'])
        self.assertEqual(res, 'tapped')
        self.assertEqual(state['pending_target'][:2], (1, 6))

    def test_d8_waypoint_keeps_reachable_goal_and_breaks_return_trip(self):
        task = self._make_task()
        task.device.image = _blank_frame(80)
        a, b = (6, 2), (6, 6)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[6] = ['enemy', 'corpse', 'player', 'floor', 'floor', 'pickup', 'floor', 'portal_closed']
        grid[5][6], grid[4][6] = 'door_open', 'enemy'
        mem = wt_mod._new_floor_mem()
        mem['done'].update({(6, 1), (6, 5)})
        mem['walkable'].update(mem['done'])
        state = dict(current_depth=8, deepest_depth=8, floors={8: mem}, restored_floors={8},
                     frontier_deaths=0, pending_target=None, stall=wt_mod.Timer(90).start())
        hud = dict(depth=8, hp_ratio=1., soul=0, keys={})

        def step(player):
            state.update(prev_board=None, still_frames=2)
            with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
                 mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
                 mock.patch.object(wt_mod, 'classify_board', return_value=(grid, player)):
                self.assertEqual(task._step_board_explore(state), 'tapped')
            return state['pending_target'][:2]

        mem['skipped'].add((6, 0))
        self.assertEqual(step(a), b)
        mem['skipped'].clear()
        grid[6][2], grid[6][6] = 'floor', 'player'
        mem['done'].discard((6, 1))
        self.assertEqual(step(b), (4, 6))
        mem['skipped'].add((4, 6))
        mem['approach_goal'] = (4, 6, 'explore_entity')
        state['pending_target'] = (*b, 'approach_target', a)
        self.assertNotEqual(step(b), (4, 6))
        grid[6][2], grid[6][6] = 'player', 'floor'
        mem['done'].add((6, 1))
        mem['skipped'].clear()
        state['pending_target'] = (*a, 'approach_target', b)
        mem['taps'][(b, a)] = 1
        self.assertEqual(step(a), (6, 0))
        self.assertNotIn(b, mem['walls'])
        self.assertEqual(mem['taps'][(a, b)], 1)

    def test_rejected_short_move_retries_one_step_before_target(self):
        task = self._make_task()
        task.device.image = _blank_frame(80)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[0][:5] = ['player', 'floor', 'floor', 'floor', 'pickup']
        state = dict(current_depth=7, deepest_depth=7, floors={}, restored_floors={7},
                     frontier_deaths=0, pending_target=None, stall=wt_mod.Timer(90).start())
        hud = dict(depth=7, hp_ratio=1., soul=0, keys={})
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (0, 0))):
            for tile in ((0, 4), (0, 1)):
                state.update(prev_board=None, still_frames=2)
                self.assertEqual(task._step_board_explore(state), 'tapped')
                self.assertEqual(state['pending_target'][:2], tile)

    def test_d7_karl_corridor_probes_once_after_failed_crossing(self):
        task = self._make_task()
        task.device.image = TestWinterTowerScreenshots.frame('d7_karl_corridor')
        grid, player = wt.classify_board(task.device.image)
        self.assertEqual((player, grid[4][:3]), ((3, 0), ['corpse', 'pickup', 'floor']))
        hud = dict(depth=7, hp=510, max_hp=510, hp_ratio=1., atk=138, soul=575, keys={})
        for moved in (False, True):
            mem = wt_mod._new_floor_mem()
            mem['done'].update({(2, 3), (4, 0)})
            mem['walkable'].update(mem['done'])
            state = dict(current_depth=7, deepest_depth=7, floors={7: mem}, restored_floors={7},
                         frontier_deaths=0, pending_target=None, stall=wt_mod.Timer(90).start())
            board = [row[:] for row in grid]
            pos = player
            with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
                 mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
                 mock.patch.object(wt_mod, 'classify_board', side_effect=lambda *a, **kw: (board, pos)):
                for tile in ((4, 1), (4, 0), (4, 1)):
                    state.update(prev_board=None, still_frames=2)
                    self.assertEqual(task._step_board_explore(state), 'tapped')
                    self.assertEqual(state['pending_target'][:2], tile)
                    if tile == (4, 0) and moved:
                        pos = tile
                        board[3][0], board[4][0] = 'floor', 'player'
            self.assertEqual(state['pending_target'][3], pos)
            self.assertIn((4, 0), mem['walkable'])
            self.assertNotIn((4, 0), mem['walls'])
            self.assertEqual(mem['taps'][(player, (4, 0))], 1)

    def test_approach_target_on_depleted_corpse_preserves_walkable_and_steps_past(self):
        # Depth 7 scenario: multi-drop corpse `卡尔的遗体` at (4,2) finally reports `行囊已经空了` while
        # tapped with `approach_target` (attempts already 1). Must NOT discard (4,2) from walkable,
        # and next step must tap (5,2) directly past the depleted corpse instead of stopping on (4,2).
        task = self._make_task()
        task.device.image = _blank_frame(80)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[3][2] = 'player'
        grid[4][2] = 'corpse'
        grid[5][2] = 'chest'
        grid[6][7] = 'portal_closed'
        fmem = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fmem, grid, (3, 2))
        fmem['walkable'].add((4, 2))
        fmem['done'].add((4, 2))
        fmem['attempts'][(4, 2)] = 1
        fmem['attempts'][(5, 2)] = 1  # forces need_approach=True for (5,2)
        state = {
            'current_depth': 7, 'deepest_depth': 7, 'frontier_deaths': 0,
            'floors': {7: fmem}, 'pending_target': (4, 2, 'approach_target', (3, 2)),
            'last_player_pos': (3, 2), 'still_frames': 2, 'prev_board': None,
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(),
        }
        hud = {'depth': 7, 'hp': 450, 'max_hp': 450, 'hp_ratio': 1.0, 'atk': 136, 'def': 111, 'soul': 531,
               'obs_soul': 681, 'orbs': 4, 'keys': {'bronze': 0, 'blood': 0, 'master': 0}}
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (3, 2))), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': '卡尔的遗1体 行己经空了。', 'is_depleted': True}):
            res = task._step_board_explore(state)
        self.assertIn((4, 2), fmem['walkable'])
        self.assertIn((4, 2), fmem['depleted_corpses'])
        self.assertEqual(res, 'tapped')
        self.assertEqual(state['pending_target'][:2], (5, 2))

    def test_session_checkpoint_yields_only_on_board_and_resumes_in_one_minute(self):
        import types
        from unittest import mock

        # 1. Even when 30-min session timer expires during combat, loop finishes combat first and yields on board.
        board = _blank_frame(40)
        combat_states = iter(['ready', None, None])
        calls = []

        class FakeTimer:
            def __init__(self, limit, count=0):
                self.limit = limit
            def start(self):
                return self
            def reset(self):
                return self
            def reached(self):
                # Session timer (1800) already expired; stall timer (90) never expires; action timer always ready.
                return self.limit != 90

        t = wt_mod.ResonanceWinterTower.__new__(wt_mod.ResonanceWinterTower)
        t.device = types.SimpleNamespace(image=board, click=lambda b: calls.append(b.name), stuck_record_clear=lambda: None)
        t.loop = lambda timeout=2400, skip_first=True: iter([None, None, None])
        t.appear = lambda btn, offset=None: btn is assets.WINTER_TOWER_BACK
        t._handle_clarity_if_shown = lambda: None
        t._handle_combat_turn = lambda st: calls.append('combat_turn')
        t._clear_post_combat_area = lambda st: calls.append('post_combat')
        t._save_run_memory = lambda st: calls.append('save_mem')
        t._report_progress = lambda *a, **kw: None
        with mock.patch.object(wt_mod, 'Timer', FakeTimer), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'detect_floating_menu', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', side_effect=lambda img: next(combat_states)):
            res = t._run_tower_loop()
        self.assertEqual(res, 'yield')
        self.assertEqual(calls, ['combat_turn', 'post_combat', 'save_mem'])

        # 2. run() schedules a 1-minute resume (not server_update) when _run_tower_loop returns 'yield'.
        delays = []
        t2 = wt_mod.ResonanceWinterTower.__new__(wt_mod.ResonanceWinterTower)
        t2.config = types.SimpleNamespace(task_delay=lambda **kw: delays.append(kw))
        t2.ui_ensure = lambda *a, **kw: None
        t2.ui_goto_main = lambda *a, **kw: None
        t2._open_winter_tower_hub = lambda: True
        t2._enter_winter_tower = lambda: True
        t2._report_progress = lambda *a, **kw: None
        t2._run_tower_loop = lambda: 'yield'
        t2._exit_tower = lambda: True
        t2.run()
        self.assertEqual(delays, [{'minute': 1}])

    def test_blank_ocr_door_menu_unlocks_when_key_held_and_never_marks_done_on_leave(self):
        # Depth 20 scenario: `(4,3)` `古铜之门` OCR returned `['', '离开']` while encounter read
        # `{调E刀之个门 露要古铜。` (`is_locked=True`). With bronze key >= 1, must click row 0;
        # without the key, must leave and record in `locked_doors` (NEVER `done`).
        enc_bronze = {'text': '{调E刀之个门 露要古铜。', 'is_locked': True}
        enc_master = {'text': '晶E刀之个门 露要万钥。', 'is_locked': True}
        self.assertEqual(wt.key_requirement(enc_master['text']), ('master', 1))

        hud_has_key = {'depth': 20, 'hp': 720, 'max_hp': 720, 'hp_ratio': 1.0, 'soul': 2095,
                       'keys': {'bronze': 4, 'blood': 6, 'master': 2}}
        hud_no_key = dict(hud_has_key, keys={'bronze': 0, 'blood': 6, 'master': 0})

        self.assertEqual(
            wt.decide_floating_menu_action(['', '离开'], enc_bronze, hud_has_key, 20, 20),
            ('click', 0),
        )
        self.assertEqual(
            wt.decide_floating_menu_action(['', '离开'], enc_master, hud_has_key, 20, 20),
            ('click', 0),
        )
        self.assertEqual(
            wt.decide_floating_menu_action(['', '离开'], enc_bronze, hud_no_key, 20, 20),
            ('leave', 1),
        )

        # Verify _handle_floating_menu records locked_doors (never `done`) when leaving a blank-row locked door
        task = self._make_task()
        task.device.image = _blank_frame(80)
        fmem = wt_mod._new_floor_mem()
        state = {
            'current_depth': 20, 'deepest_depth': 20, 'frontier_deaths': 0,
            'floors': {20: fmem}, 'pending_target': (4, 3, 'explore_entity', (5, 3)),
            'last_player_pos': (5, 3), 'stall': wt_mod.Timer(90).start(),
            'combat': wt_mod._new_combat_ctx(),
        }
        menu = {'x1': 640, 'y1': 360, 'x2': 820, 'y2': 450, 'rows': [(724, 382), (724, 426)], 'row_h': 44.0}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=enc_bronze), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_no_key):
            task._handle_floating_menu(state, menu)
        self.assertIn((4, 3), fmem['locked_doors'])
        self.assertNotIn((4, 3), fmem['done'])
        self.assertEqual(fmem['lock_keys'][(4, 3)], ('bronze', 1))

        # And when key is held, clicking row 0 arms `inspect_after_menu` to verify opening
        fmem2 = wt_mod._new_floor_mem()
        state['floors'][20] = fmem2
        state['menu_refused'] = False
        state['menu_tries'] = 0
        state['pending_target'] = (4, 3, 'explore_entity', (5, 3))
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=enc_bronze), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_has_key):
            task._handle_floating_menu(state, menu)
        self.assertEqual(state.get('inspect_after_menu'), (20, (4, 3), False))
        self.assertNotIn((4, 3), fmem2['done'])

    def test_forged_vorpal_ur_protected_even_when_weapon_header_drops_char(self):
        # Depth 22 regression: `left_hdr='器UR***★'`, `right_hdr='t器ssR**★*'`, `left_name='勇剑沃柏尔'`,
        # `right_name='之剑'` (镜之剑 SSR) with green diff pixels must NEVER replace forged `勇剑沃柏尔 UR`.
        img = _blank_frame(20)
        # Paint green diff pills on the right card to simulate a green secondary stat
        img[250:320, 900:1010] = (40, 200, 60)
        modal = {'x1': 260, 'y1': 40, 'x2': 1020, 'y2': 680}
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['器UR***★', 't器ssR**★*', '勇剑沃柏尔', '之剑']):
            equip, l_name, r_name = wt.evaluate_equip_comparison(img, modal=modal)
        self.assertFalse(equip)
        self.assertEqual((l_name, r_name), ('勇剑沃柏尔', '之剑'))
        # Unforged `沃柏尔之刃` (SR) must also stay protected against SSR even when `武` is dropped from header
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['器SR***', 't器ssR**★*', '沃柏尔之刃', '之剑']):
            equip2, _, _ = wt.evaluate_equip_comparison(img, modal=modal)
        self.assertFalse(equip2)

    def test_p0_batch_match_tiles_boundaries_and_single_frame_board_calls(self):
        # 1. _match_tiles edge cases: empty input, no floor samples, no floor recheck, and RMSE boundaries
        #    (both sides of 9, 14, 1.5x, and uint8 underflow safety when tile < ref).
        size = 4
        dim = size * size * 3
        wall_kind = wt._TILE_KINDS.index('wall')
        floor_kind = wt._TILE_KINDS.index('floor')

        # Build a structured non-constant wall pattern (mean=100, half 60 / half 140) and floor ref
        pat = np.tile(np.array([60, 140], dtype=np.uint8), dim // 2)
        wall_ref = pat.copy()
        floor_ref = np.clip(pat.astype(np.int16) - 24, 0, 255).astype(np.uint8)

        def make_tile(vec):
            return vec.reshape(size, size, 3)

        def make_samples(include_floor=True):
            if include_floor:
                refs = np.vstack([wall_ref, floor_ref])
                kinds = np.array([wall_kind, floor_kind], dtype=np.int64)
            else:
                refs = wall_ref[None, :]
                kinds = np.array([wall_kind], dtype=np.int64)
            return refs, wt._normalize_tiles(refs), kinds, size

        self.assertEqual(list(wt._match_tiles([], make_samples(True))), [])

        # Tile below wall_ref by 20 (tests uint8 underflow safety: tile < wall_ref!) and within 4 of floor_ref (< 9 -> 'floor')
        t_near_floor = np.clip(wall_ref.astype(np.int16) - 20, 0, 255).astype(np.uint8)
        # Tile below wall_ref by 19 and distance 11 from floor_ref (< 14 and 11*1.5=16.5 < 19 -> wall suppressed to None)
        t_ambig_wall = np.clip(floor_ref.astype(np.int16) + 11, 0, 255).astype(np.uint8)
        # Wait: ensure exact L2 distances: wall_ref - t_ambig_wall = 13 (<=18 -> no recheck); use +11 from floor_ref shifted by -25 -> wall_ref dist=25, floor_ref dist=11
        floor_ref2 = np.clip(pat.astype(np.int16) - 36, 0, 255).astype(np.uint8)
        refs_b = np.vstack([wall_ref, floor_ref2])
        samples_b = (refs_b, wt._normalize_tiles(refs_b), np.array([wall_kind, floor_kind], dtype=np.int64), size)
        # Tile at pat - 30: err to wall_ref = 30 (>18, <32), err to floor_ref2 = 6 (<9) -> 'floor'
        t_lt9 = np.clip(pat.astype(np.int16) - 30, 0, 255).astype(np.uint8)
        # Tile at pat - 24: err to wall_ref = 24 (>18, <32), err to floor_ref2 = 12 (<14, 12*1.5=18 < 24) -> None
        t_9_to_14_sup = np.clip(pat.astype(np.int16) - 24, 0, 255).astype(np.uint8)
        # Tile at pat - 21: err to wall_ref = 21 (>18, <32), err to floor_ref2 = 15 (>=14) -> 'wall'
        t_ge14 = np.clip(pat.astype(np.int16) - 21, 0, 255).astype(np.uint8)
        # Tile at pat - 22 with floor_ref at pat - 35 -> wall=22, floor=13 (<14) and 13*1.5=19.5 < 22 -> None;
        # vs wall=19, floor=13 (<14) and 13*1.5=19.5 >= 19 -> 'wall' (1.5x boundary!)
        floor_ref3 = np.clip(pat.astype(np.int16) - 32, 0, 255).astype(np.uint8)
        samples_c = (np.vstack([wall_ref, floor_ref3]), wt._normalize_tiles(np.vstack([wall_ref, floor_ref3])),
                     np.array([wall_kind, floor_kind], dtype=np.int64), size)
        t_ratio_ge = np.clip(pat.astype(np.int16) - 19, 0, 255).astype(np.uint8)  # wall=19, floor=13, 13*1.5=19.5 >= 19 -> 'wall'
        # Tile with error <= 18 -> no floor recheck needed -> 'wall'
        t_no_recheck = np.clip(pat.astype(np.int16) - 5, 0, 255).astype(np.uint8)

        self.assertEqual(
            list(wt._match_tiles([make_tile(t_lt9), make_tile(t_9_to_14_sup), make_tile(t_ge14), make_tile(t_no_recheck)], samples_b)),
            ['floor', None, 'wall', 'wall'],
        )
        self.assertEqual(list(wt._match_tiles([make_tile(t_ratio_ge)], samples_c)), ['wall'])
        # Without any floor samples, t_near_floor (err=20 < 32, corr=1.0) stays 'wall' without crashing
        self.assertEqual(list(wt._match_tiles([make_tile(t_near_floor)], make_samples(include_floor=False))), ['wall'])
        self.assertEqual(list(wt._match_tiles([make_tile(t_no_recheck)], samples_b)), ['wall'])

        # 2. find_player_pos parity & classify_board reuses passed player_pos (including explicit None!)
        f_found = TestWinterTowerScreenshots.frame('d22_crimson_f7_wall')
        f_none = TestWinterTowerScreenshots.frame('d23_crimson_h6_wall')
        self.assertEqual(wt.find_player_pos(f_found), wt.classify_board(f_found)[1])
        self.assertIsNone(wt.find_player_pos(f_none))
        with mock.patch.object(wt, 'find_player_pos', side_effect=AssertionError('must not re-search')) as m_fp:
            g_none, p_none = wt.classify_board(f_none, player_pos=None)
            self.assertIsNone(p_none)
            self.assertEqual(len(g_none), 8)
            self.assertEqual(m_fp.call_count, 0)

        # 3. _step_board_explore: walking diff>1.8 calls find_player_pos only (0 classify_board while moving),
        #    and when stationary on the same frame calls classify_board at most once reusing checked player_pos!
        task = self._make_task()
        f1 = _blank_frame(50)
        f2 = _blank_frame(90)  # diff=40 > 1.8 (simulating flame/boss animation)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[3][3] = 'player'
        grid[3][4] = 'pickup'
        fmem = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fmem, grid, (3, 3))
        hud = {'depth': 10, 'hp': 450, 'max_hp': 450, 'hp_ratio': 1.0, 'atk': 180, 'def': 110, 'soul': 500,
               'obs_soul': 500, 'orbs': 1, 'keys': {'bronze': 0, 'blood': 0, 'master': 0}}
        state = {
            'current_depth': 10, 'deepest_depth': 10, 'frontier_deaths': 0,
            'floors': {10: fmem}, 'pending_target': None, 'last_player_pos': (3, 3),
            'prev_board': task._board_snapshot(f1), 'still_frames': 0, 'walk_waits': 3,
            'last_walk_pos': None, 'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(),
        }
        task.device.image = f2
        with mock.patch.object(wt_mod, 'find_player_pos', return_value=(3, 3)) as m_find, \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (3, 3))) as m_cls, \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            # waits becomes 4, last_walk_pos was None != (3,3) -> returns 'walking', 0 classify_board calls!
            self.assertEqual(task._step_board_explore(state), 'walking')
            self.assertEqual(m_find.call_count, 1)
            self.assertEqual(m_cls.call_count, 0)
            # Next frame (still flickering diff > 1.8, player stayed at (3,3)): calls find_player_pos once
            # AND classify_board ONCE with player_pos=(3,3) reused!
            state['prev_board'] = task._board_snapshot(f1)
            self.assertEqual(task._step_board_explore(state), 'tapped')
            self.assertEqual(m_find.call_count, 2)
            self.assertEqual(m_cls.call_count, 1)
            self.assertEqual(m_cls.call_args[1].get('player_pos'), (3, 3))

        # 4. _handle_floating_menu dismiss fallback uses find_player_pos, never classify_board
        task2 = self._make_task()
        task2.device.image = f2
        st_m = {
            'current_depth': 10, 'deepest_depth': 10, 'frontier_deaths': 0,
            'floors': {10: wt_mod._new_floor_mem()}, 'pending_target': None, 'last_player_pos': None,
            'stall': wt_mod.Timer(90).start(), 'combat': wt_mod._new_combat_ctx(),
        }
        menu = {'x1': 800, 'y1': 200, 'x2': 960, 'y2': 250, 'rows': [(880, 225)], 'row_h': 44.0}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['接受挑战']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'find_player_pos', return_value=(0, 0)) as m_fp2, \
             mock.patch.object(wt_mod, 'classify_board', side_effect=AssertionError('must not classify_board')):
            task2._handle_floating_menu(st_m, menu)
        self.assertEqual(m_fp2.call_count, 1)
        self.assertEqual(task2.device.click.call_args[0][0].name, 'WT_MENU_DISMISS')

    def test_p1_focused_settling_early_release_and_incremental_scan(self):
        import types
        # 1. Flame flicker elsewhere on board (full-board diff > 5, local cells around Grimm quiet):
        #    must NOT stall in 'walking' waits; proceeds directly to tap on settled frame!
        task = self._make_task()
        base = _blank_frame(50)
        flicker = base.copy()
        # Paint bright flickering flame far away in corner (7, 7) so full-board diff > 3, while (1, 1)/(1, 2) stay quiet
        y1, y2, x1, x2 = wt._TILE_BOARD_BOUNDS[7 * 8 + 7]
        flicker[int(wt.BOARD_Y0) + y1:int(wt.BOARD_Y0) + y2, int(wt.BOARD_X0) + x1:int(wt.BOARD_X0) + x2] = 240
        grid = [['wall'] * 8 for _ in range(8)]
        grid[1][1] = 'player'
        grid[1][2] = 'pickup'
        fmem = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fmem, grid, (1, 1))
        hud = {'depth': 10, 'hp': 450, 'max_hp': 450, 'hp_ratio': 1.0, 'atk': 180, 'def': 110, 'soul': 500,
               'obs_soul': 500, 'orbs': 1, 'keys': {'bronze': 0, 'blood': 0, 'master': 0}}
        state = {
            'current_depth': 10, 'deepest_depth': 10, 'frontier_deaths': 0,
            'floors': {10: fmem}, 'pending_target': None, 'last_player_pos': (1, 1),
            'prev_board': task._board_snapshot(base), 'still_frames': 1, 'walk_waits': 0,
            'last_walk_pos': (1, 1), 'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(),
        }
        task.device.image = flicker
        with mock.patch.object(wt_mod, 'find_player_pos', return_value=(1, 1)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (1, 1))) as m_cls, \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            self.assertEqual(task._step_board_explore(state), 'tapped')
            self.assertEqual(m_cls.call_count, 1)
            self.assertEqual(task.device.click.call_args[0][0].name, 'WT_TILE_1_2')

        # 2. Walking in progress vs confirmed arrival vs ineffective tap vs disguised Grimm (player_pos=None):
        # 2a. Walking: local region moving & intermediate pos (1,2) != target (1,4) -> returns 'walking', 0 clicks!
        task_w = self._make_task()
        f_a = _blank_frame(50)
        f_b = _blank_frame(80)
        g_w = [['wall'] * 8 for _ in range(8)]
        g_w[1][1] = 'floor'
        g_w[1][2] = 'floor'
        g_w[1][3] = 'floor'
        g_w[1][4] = 'player'
        g_w[1][5] = 'pickup'
        fm_w = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fm_w, g_w, (1, 4))
        st_w = {
            'current_depth': 10, 'deepest_depth': 10, 'frontier_deaths': 0,
            'floors': {10: fm_w}, 'pending_target': (1, 4, 'approach_target', (1, 1)),
            'last_player_pos': (1, 1), 'prev_board': task_w._board_snapshot(f_a),
            'still_frames': 0, 'walk_waits': 0, 'last_walk_pos': (1, 1),
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(),
        }
        task_w.device.image = f_b
        with mock.patch.object(wt_mod, 'find_player_pos', return_value=(1, 2)), \
             mock.patch.object(wt_mod, 'classify_board', side_effect=AssertionError('must not scan mid-walk')):
            self.assertEqual(task_w._step_board_explore(st_w), 'walking')
        self.assertEqual(task_w.device.click.call_count, 0)

        # 2b. Confirmed arrival at (1,4) on quiet frame -> immediately settles & taps next pickup (1,5)
        st_w['prev_board'] = task_w._board_snapshot(f_b)
        with mock.patch.object(wt_mod, 'find_player_pos', return_value=(1, 4)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_w, (1, 4))), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': ''}):
            self.assertEqual(task_w._step_board_explore(st_w), 'tapped')
        self.assertEqual(task_w.device.click.call_args[0][0].name, 'WT_TILE_1_5')

        # 2c. Tap had no effect (player stayed at (1,4) on quiet frames) -> normal retry/skip logic runs (no blind spam)
        st_w['pending_target'] = (1, 5, 'explore_entity', (1, 4))
        st_w['prev_board'] = task_w._board_snapshot(f_b)
        st_w['still_frames'] = 1
        with mock.patch.object(wt_mod, 'find_player_pos', return_value=(1, 4)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_w, (1, 4))), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': ''}), \
             mock.patch.object(wt_mod, 'ocr_text_lines', return_value=''):
            self.assertEqual(task_w._step_board_explore(st_w), 'tapped')
        self.assertEqual(fm_w['attempts'][(1, 5)], 1)

        # 2d. Disguised Grimm (player_pos=None across 3 quiet frames) -> infers disguised tile from trajectory
        g_disg = [['wall'] * 8 for _ in range(8)]
        g_disg[1][4] = 'entity'
        g_disg[1][5] = 'pickup'
        fm_d = wt_mod._new_floor_mem()
        fm_d['tiles'] = {(1, 4): 'floor', (1, 5): 'pickup'}
        st_d = {
            'current_depth': 8, 'deepest_depth': 8, 'frontier_deaths': 0,
            'floors': {8: fm_d}, 'pending_target': (1, 4, 'approach_target', (1, 3)),
            'last_player_pos': (1, 3), 'prev_board': task_w._board_snapshot(f_b),
            'still_frames': 1, 'no_player_streak': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(),
        }
        hud8 = dict(hud, depth=8)
        with mock.patch.object(wt_mod, 'find_player_pos', return_value=None), \
             mock.patch.object(wt_mod, 'classify_board', return_value=([list(r) for r in g_disg], None)), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud8), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': ''}):
            res_d = task_w._step_board_explore(st_d)
        self.assertEqual(res_d, 'tapped')
        self.assertEqual(st_d['last_player_pos'], (1, 4))

        # 3. Event-driven early release rules:
        #    - Chest/menu click: quiet board does NOT release (protects 3.5s late modal); modal DOES release immediately.
        #    - Combat turn: 'ready' before 'animating' does NOT release (no double-click); 'animating' -> 'ready' DOES.
        #    - Combat end: quiet board does NOT release (protects 2.2s loot/death); loot modal DOES release immediately.
        t_rel = self._make_task()
        t_rel.appear = lambda *a, **kw: False
        img_q = _blank_frame(40)
        done_timer = types.SimpleNamespace(reached=lambda: True)
        st_r = {'action_kind': 'menu_click', 'action_min': done_timer}
        with mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None):
            self.assertFalse(t_rel._should_release_action_wait(st_r, img_q))
        with mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value={'x1': 1}), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None):
            self.assertTrue(t_rel._should_release_action_wait(st_r, img_q))

        # Combat turn requires animating -> ready transition
        st_c = {'action_kind': 'combat_turn', 'action_min': done_timer, 'combat_saw_animating': False}
        with mock.patch.object(t_rel, '_has_modal_or_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'combat_state', return_value='ready'):
            self.assertFalse(t_rel._should_release_action_wait(st_c, img_q))
        with mock.patch.object(t_rel, '_has_modal_or_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'combat_state', return_value='animating'):
            self.assertFalse(t_rel._should_release_action_wait(st_c, img_q))
            self.assertTrue(st_c['combat_saw_animating'])
        with mock.patch.object(t_rel, '_has_modal_or_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'combat_state', return_value='ready'):
            self.assertTrue(t_rel._should_release_action_wait(st_c, img_q))

        # Combat end holds on quiet board, releases on loot modal
        st_ce = {'action_kind': 'combat_end', 'action_min': done_timer}
        with mock.patch.object(t_rel, '_has_modal_or_dialog', return_value=False):
            self.assertFalse(t_rel._should_release_action_wait(st_ce, img_q))
        with mock.patch.object(t_rel, '_has_modal_or_dialog', return_value=True):
            self.assertTrue(t_rel._should_release_action_wait(st_ce, img_q))

        # 4. Incremental scan parity + floor-change cache invalidation + >20 dirty tile full-scan fallback
        f_d22 = TestWinterTowerScreenshots.frame('d22_crimson_f7_wall')
        scan = {}
        g_full, p_full = wt.classify_board(f_d22, prev_scan=scan)
        self.assertFalse(scan['incremental'])
        self.assertEqual(scan['dirty_count'], 64)
        # Re-classify same image with 1 synthetic changed cell -> incremental path matches full scan cleanly
        f_d22_mod = f_d22.copy()
        y1, y2, x1, x2 = wt._TILE_BOARD_BOUNDS[0]
        f_d22_mod[int(wt.BOARD_Y0) + y1:int(wt.BOARD_Y0) + y2, int(wt.BOARD_X0) + x1:int(wt.BOARD_X0) + x2] = 20
        scan['force_cells'] = {(6, 4)}
        g_inc, p_inc = wt.classify_board(f_d22_mod, prev_scan=scan)
        g_ref, p_ref = wt.classify_board(f_d22_mod)
        self.assertTrue(scan['incremental'])
        self.assertLessEqual(scan['dirty_count'], 4)
        self.assertEqual(p_inc, p_ref)
        self.assertEqual(g_inc, g_ref)
        # Different floor (d23) changes >20 tiles -> automatically falls back to full 64-tile scan!
        f_d23 = TestWinterTowerScreenshots.frame('d23_crimson_h6_wall')
        g_d23_inc, p_d23_inc = wt.classify_board(f_d23, prev_scan=scan)
        g_d23_ref, p_d23_ref = wt.classify_board(f_d23)
        self.assertFalse(scan['incremental'])
        self.assertEqual(g_d23_inc, g_d23_ref)
        self.assertEqual(p_d23_inc, p_d23_ref)

        # Depth change inside _step_board_explore invalidates stale board_scan_cache
        st_floor = {
            'current_depth': 3, 'deepest_depth': 3, 'frontier_deaths': 0,
            'floors': {3: wt_mod._new_floor_mem()}, 'pending_target': None, 'last_player_pos': (0, 0),
            'prev_board': None, 'still_frames': 2, 'board_scan_cache': {'depth': 3, 'grid': g_full},
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(),
        }
        task_w.device.image = f_d22
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud, depth=4)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_full, p_full)) as m_cls_f:
            task_w._step_board_explore(st_floor)
        # Depth mismatch (cache depth=3 vs live depth=4) must pass empty prev_scan (no 'grid' carried over)
        self.assertIsNone(m_cls_f.call_args[1]['prev_scan'].get('grid'))

    def test_p2_hud_and_encounter_ocr_reuse_and_invalidation(self):
        """P2: HUD/encounter OCR reuses unchanged ROIs during plain walking and forces fresh reads on change or risky actions."""
        img = _blank_frame(24)
        # 1. HUD ROI cache: unchanged pixels reuse cached values (0 digit OCR calls); changed pixels or None trigger fresh OCR
        hud_cache = {}
        with mock.patch.object(wt, 'ocr_int', side_effect=[3, 220, 300, 60, 40, 120, 50, 1, 0, 2]) as m_int, \
             mock.patch.object(wt, 'ocr_text_lines', return_value='') as m_txt, \
             mock.patch.object(wt, 'player_hp_ratio', return_value=0.73), \
             mock.patch.object(wt, 'count_orbs', return_value=2):
            h1 = wt.read_hud_stats(img, prev_hud=hud_cache)
        self.assertEqual(m_int.call_count, 10)
        self.assertEqual(m_txt.call_count, 0)
        self.assertEqual((h1['depth'], h1['hp'], h1['soul'], h1['keys']['bronze']), (3, 220, 120, 1))

        # Identical frame with tiny shimmer (<=2 px noise) -> 0 OCR calls!
        img_same = img.copy()
        img_same[30:72, 1040:1150] = 25
        with mock.patch.object(wt, 'ocr_int', side_effect=AssertionError('should reuse HUD cache')), \
             mock.patch.object(wt, 'ocr_text_lines', side_effect=AssertionError('should not call text OCR')), \
             mock.patch.object(wt, 'player_hp_ratio', return_value=0.73), \
             mock.patch.object(wt, 'count_orbs', return_value=2):
            h2 = wt.read_hud_stats(img_same, prev_hud=hud_cache)
        self.assertEqual((h2['depth'], h2['hp'], h2['soul'], h2['keys']['bronze']), (3, 220, 120, 1))

        # Modify HP_cur, Soul, and Bronze key ROIs -> ONLY those 3 ROIs re-run digit OCR!
        img_chg = img.copy()
        img_chg[255:275, 175:210] = 220
        img_chg[320:338, 215:255] = 220
        img_chg[418:436, 75:98] = 220
        with mock.patch.object(wt, 'ocr_int', side_effect=[180, 155, 2]) as m_int2, \
             mock.patch.object(wt, 'player_hp_ratio', return_value=0.60), \
             mock.patch.object(wt, 'count_orbs', return_value=2):
            h3 = wt.read_hud_stats(img_chg, prev_hud=hud_cache)
        self.assertEqual(m_int2.call_count, 3)
        self.assertEqual((h3['hp'], h3['soul'], h3['keys']['bronze'], h3['atk']), (180, 155, 2, 60))

        # Previously-None cached values must NEVER be reused without re-reading
        hud_none_cache = {}
        with mock.patch.object(wt, 'ocr_int', side_effect=[3, None, 300, 60, 40, None, 50, 1, 0, 2]), \
             mock.patch.object(wt, 'player_hp_ratio', return_value=0.80), \
             mock.patch.object(wt, 'count_orbs', return_value=0):
            wt.read_hud_stats(img, prev_hud=hud_none_cache)
        with mock.patch.object(wt, 'ocr_int', side_effect=[240, 95]) as m_retry, \
             mock.patch.object(wt, 'player_hp_ratio', return_value=0.80), \
             mock.patch.object(wt, 'count_orbs', return_value=0):
            h_retry = wt.read_hud_stats(img, prev_hud=hud_none_cache)
        self.assertEqual(m_retry.call_count, 2)
        self.assertEqual((h_retry['hp'], h_retry['soul']), (240, 95))

        # 2. Encounter card ROI cache: unchanged encounter pixels skip CnOcr, changed pixels re-read fresh text
        enc_img = _blank_frame(20)
        enc_img[250:266, 1040:1200] = 210
        enc_cache = {}
        with mock.patch.object(wt, 'ocr_text_lines', return_value='点选怪物或道具') as m_enc_txt:
            e1 = wt.read_encounter_info(enc_img, prev_enc=enc_cache)
        self.assertEqual(m_enc_txt.call_count, 1)
        self.assertEqual(e1['text'], '点选怪物或道具')

        with mock.patch.object(wt, 'ocr_text_lines', side_effect=AssertionError('should reuse encounter cache')):
            e2 = wt.read_encounter_info(enc_img.copy(), prev_enc=enc_cache)
        self.assertEqual(e2['text'], '点选怪物或道具')

        enc_img2 = enc_img.copy()
        enc_img2[250:266, 1040:1200] = 40
        enc_img2[280:296, 1040:1200] = 220
        with mock.patch.object(wt, 'ocr_text_lines', return_value='血迹已经干枯') as m_enc_txt2:
            e3 = wt.read_encounter_info(enc_img2, prev_enc=enc_cache)
        self.assertEqual(m_enc_txt2.call_count, 1)
        self.assertTrue(e3['is_depleted'])

        # 3. _step_board_explore passes HUD/encounter caches on plain walking, forces fresh HUD on interactive tap,
        #    invalidates on floor change/combat, and _handle_floating_menu ALWAYS calls fresh OCR (never uses cache!)
        board_img = _blank_frame(72)
        task = wt_mod.ResonanceWinterTower.__new__(wt_mod.ResonanceWinterTower)
        clicks = []
        task.device = mock.Mock(
            image=board_img,
            click=lambda btn: clicks.append(btn.name),
            stuck_record_clear=lambda: None,
        )
        task.appear = lambda *a, **kw: False
        task._report_progress = lambda *a, **kw: None
        task._save_run_memory = lambda *a, **kw: None
        task._try_restore_floor_memory = lambda *a, **kw: None
        task._clear_floor_failure = lambda *a, **kw: None

        grid = [['floor'] * 8 for _ in range(8)]
        grid[3][3] = 'player'
        grid[3][5] = 'entity'
        fmem = wt_mod._new_floor_mem()
        fmem['tiles'] = {(r, c): grid[r][c] for r in range(8) for c in range(8)}
        state = {
            'current_depth': 3, 'deepest_depth': 3, 'frontier_deaths': 0,
            'floors': {3: fmem}, 'pending_target': (3, 3, 'approach_target', (3, 2)),
            'last_player_pos': (3, 2), 'prev_board': None, 'still_frames': 2,
            'hud_ocr_cache': dict(hud_cache), 'enc_ocr_cache': dict(enc_cache),
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
        }
        hud_seen = []
        enc_seen = []

        def spy_hud(im, prev_hud=None):
            hud_seen.append(bool(prev_hud and prev_hud.get('vals')))
            if isinstance(prev_hud, dict):
                prev_hud['vals'] = {'depth': 3}
            return {
                'depth': 3, 'hp': 220, 'max_hp': 300, 'hp_ratio': 0.73, 'atk': 60, 'def': 40,
                'soul': 120, 'obs_soul': 50, 'orbs': 1, 'keys': {'bronze': 1, 'blood': 0, 'master': 0},
            }

        def spy_enc(im, prev_enc=None):
            enc_seen.append(bool(prev_enc and prev_enc.get('info')))
            if isinstance(prev_enc, dict):
                prev_enc['info'] = {'text': ''}
            return {'text': ''}

        # Plain walking step (`approach_target`) reuses both HUD and encounter cache
        with mock.patch.object(wt_mod, 'read_hud_stats', side_effect=spy_hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', side_effect=spy_enc), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (3, 3))):
            task._step_board_explore(state)
        self.assertEqual(hud_seen[-1], True)
        self.assertEqual(enc_seen[-1], True)

        # Interactive target (`explore_entity` on entity tile) forces fresh HUD OCR (prev_hud has no cached vals)
        # Note: mock ocr_text_lines so obstacle-prompt check doesn't load live CnOcr in unit tests
        state['pending_target'] = (3, 5, 'explore_entity', (3, 4))
        state['still_frames'] = 2
        state['prev_board'] = None
        with mock.patch.object(wt_mod, 'read_hud_stats', side_effect=spy_hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', side_effect=spy_enc), \
             mock.patch.object(wt_mod, 'ocr_text_lines', return_value=''), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (3, 4))):
            task._step_board_explore(state)
        self.assertEqual(hud_seen[-1], False)

        # Post-combat (`_clear_post_combat_area`) wipes HUD/encounter/board caches
        state['last_fight_pos'] = (3, 5)
        task._clear_post_combat_area(state)
        self.assertIsNone(state['hud_ocr_cache'])
        self.assertIsNone(state['enc_ocr_cache'])
        self.assertIsNone(state['board_scan_cache'])

        # Floating menu (risky boss/challenge/shop decision) ALWAYS runs fresh HUD & encounter OCR (no prev_hud/prev_enc)
        state['hud_ocr_cache'] = dict(hud_cache)
        state['enc_ocr_cache'] = dict(enc_cache)
        state['pending_target'] = (3, 5, 'explore_entity', (3, 4))
        menu = {'x1': 500, 'y1': 200, 'x2': 700, 'y2': 320, 'rows': [(600, 230), (600, 290)]}
        boss_enc = {'text': '首领 生命3000 攻击110 防御43', 'name': '首领', 'hp': 3000, 'atk': 110, 'def': 43, 'is_enemy': True}
        fresh_hud = {
            'depth': 3, 'hp': 50, 'max_hp': 300, 'hp_ratio': 0.17, 'atk': 60, 'def': 40,
            'soul': 10, 'obs_soul': 50, 'orbs': 0, 'keys': {'bronze': 0, 'blood': 0, 'master': 0},
        }
        clicks.clear()
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['挑战', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=boss_enc) as m_menu_enc, \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=fresh_hud) as m_menu_hud:
            task._handle_floating_menu(state, menu)
        # No cached kwargs passed, lethal challenge rejected (`WT_MENU_ROW_1` = 离开), and caches wiped after menu click
        self.assertEqual(m_menu_enc.call_args, mock.call(board_img))
        self.assertEqual(m_menu_hud.call_args, mock.call(board_img))
        self.assertEqual(clicks, ['WT_MENU_ROW_1'])
        self.assertIsNone(state['hud_ocr_cache'])
        self.assertIsNone(state['enc_ocr_cache'])

        # Depth change inside _step_board_explore wipes HUD and encounter caches
        state['hud_ocr_cache'] = dict(hud_cache)
        state['enc_ocr_cache'] = dict(enc_cache)
        state['still_frames'] = 2
        state['prev_board'] = None
        state['pending_target'] = None
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(fresh_hud, depth=4)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (3, 3))):
            res_depth = task._step_board_explore(state)
        self.assertEqual(res_depth, 'settling')
        self.assertIsNone(state['hud_ocr_cache'])
        self.assertIsNone(state['enc_ocr_cache'])

    def test_p0_early_release_timer_lifecycle_cross_frame(self):
        """P0: clearing old wait timer on early release unblocks next walking/settling frame without affecting new/unkinded waits."""
        import module.base.timer as timer_mod

        def run_timeline(rel_ms_list, step_fn, player_fn=None, appear_fn=None):
            now = [100.0]
            task = self._make_task()
            seen_rel_ms = []

            def fake_loop(timeout=2400, skip_first=True):
                for ms in rel_ms_list:
                    now[0] = 100.0 + ms / 1000.0
                    task.device.image = _blank_frame(40)
                    yield

            task.loop = fake_loop
            if appear_fn is None:
                task.appear = lambda btn, offset=None: btn is assets.WINTER_TOWER_BACK
            else:
                task.appear = lambda btn, offset=None: appear_fn(btn, int(round((now[0] - 100.0) * 1000)))
            task._handle_clarity_if_shown = lambda: None
            task._save_run_memory = lambda st: None
            task._report_progress = lambda *a, **kw: None

            def wrapped_step(st):
                rel = int(round((now[0] - 100.0) * 1000))
                seen_rel_ms.append(rel)
                return step_fn(st, rel, task.device.image)

            task._step_board_explore = wrapped_step
            with mock.patch.object(timer_mod, 'time', side_effect=lambda: now[0]), \
                 mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
                 mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
                 mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
                 mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
                 mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
                 mock.patch.object(wt_mod, 'detect_floating_menu', return_value=None), \
                 mock.patch.object(wt_mod, 'combat_state', return_value=None), \
                 mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
                 mock.patch.object(
                     wt_mod,
                     'find_player_pos',
                     side_effect=lambda im: player_fn(int(round((now[0] - 100.0) * 1000))) if player_fn else (1, 2),
                 ) as m_find_p:
                res = task._run_tower_loop()
            return res, seen_rel_ms, task, m_find_p

        # 1. Exact handoff repro: early release at 250ms returns 'walking' or 'settling'; next frame at 450ms must proceed!
        for mid_return in ('walking', 'settling'):
            calls = [0]
            preserved_early = []

            def step_mid(st, rel, img, mid=mid_return):
                calls[0] += 1
                if calls[0] == 1:
                    st['pending_target'] = (1, 2, 'approach_target', (1, 1))
                    st['tap_board_snap'] = None
                    return 'tapped'
                if calls[0] == 2:
                    # Same-frame early_player_pos / early_player_img_id must be preserved for _step_board_explore
                    preserved_early.append((st.get('early_player_pos'), st.get('early_player_img_id') == id(img)))
                    self.assertIsNone(st.get('action_kind'))
                    self.assertIsNone(st.get('action_min'))
                    return mid
                return 'done'

            res, times, task, _ = run_timeline([0, 100, 250, 450, 650, 850], step_mid)
            self.assertEqual(res, 'done')
            self.assertEqual(times, [0, 250, 450], f'mid_return={mid_return} blocked by stale timer: {times}')
            self.assertEqual(preserved_early, [((1, 2), True)])
            self.assertEqual(task.device.click.call_count, 0)

        # 2. Early-released frame triggers a NEW 'tapped' action -> new timer must independently block 350ms (+100ms)!
        calls2 = [0]

        def step_chain(st, rel, img):
            calls2[0] += 1
            if calls2[0] == 1:
                st['pending_target'] = (1, 2, 'approach_target', (1, 1))
                st['tap_board_snap'] = None
                return 'tapped'
            if calls2[0] == 2:
                st['pending_target'] = (1, 3, 'approach_target', (1, 2))
                st['tap_board_snap'] = None
                return 'tapped'
            return 'done'

        res2, times2, _, _ = run_timeline(
            [0, 100, 250, 350, 500, 700],
            step_chain,
            player_fn=lambda rel: (1, 2) if rel <= 250 else (1, 3),
        )
        self.assertEqual(res2, 'done')
        self.assertEqual(times2, [0, 250, 500])

        # 3. Unkinded waits (`no_player`, `bag_heal`, `confirm_done`) must remain protected until full 0.8s expires
        for unkind_step in ('no_player', 'bag_heal', 'confirm_done'):
            calls_u = [0]

            def step_unkind(st, rel, img, ustep=unkind_step):
                calls_u[0] += 1
                if calls_u[0] == 1:
                    st['pending_target'] = (1, 2, 'approach_target', (1, 1))
                    return ustep
                self.assertIsNone(st.get('action_kind'))
                self.assertIsNone(st.get('action_min'))
                return 'done'

            res_u, times_u, _, _ = run_timeline([0, 100, 250, 450, 650, 850], step_unkind)
            self.assertEqual(res_u, 'done')
            self.assertEqual(times_u, [0, 850], f'unkinded wait {unkind_step} released prematurely: {times_u}')

        # 4. Intermediate tile (not arrived) and unchanged tap_board_snap must NOT release early or click extra
        calls_i = [0]

        def step_inter(st, rel, img):
            calls_i[0] += 1
            if calls_i[0] == 1:
                st['pending_target'] = (1, 3, 'approach_target', (1, 1))
                st['tap_board_snap'] = None
                return 'tapped'
            return 'done'

        res_i, times_i, task_i, _ = run_timeline(
            [0, 100, 250, 450, 650, 850], step_inter, player_fn=lambda rel: (1, 2)
        )
        self.assertEqual(res_i, 'done')
        self.assertEqual(times_i, [0, 850])
        self.assertEqual(task_i.device.click.call_count, 0)

        calls_s = [0]

        def step_unchanged(st, rel, img):
            calls_s[0] += 1
            if calls_s[0] == 1:
                st['pending_target'] = (1, 2, 'approach_target', (1, 1))
                st['tap_board_snap'] = img[int(wt.BOARD_Y0):wt.BOARD_Y1, int(wt.BOARD_X0):wt.BOARD_X1].copy()
                return 'tapped'
            return 'done'

        res_s, times_s, task_s, m_find_s = run_timeline([0, 100, 250, 450, 650, 850], step_unchanged)
        self.assertEqual(res_s, 'done')
        self.assertEqual(times_s, [0, 850])
        self.assertEqual(m_find_s.call_count, 0)
        self.assertEqual(task_s.device.click.call_count, 0)

        # 5. Loading overlay during active wait resets prev_board without entering board exploration
        calls_l = [0]
        saw_prev_board_cleared = []

        def step_load(st, rel, img):
            calls_l[0] += 1
            if calls_l[0] == 1:
                st['pending_target'] = (1, 3, 'approach_target', (1, 1))
                st['prev_board'] = img[int(wt.BOARD_Y0):wt.BOARD_Y1, int(wt.BOARD_X0):wt.BOARD_X1].copy()
                return 'tapped'
            saw_prev_board_cleared.append(st.get('prev_board') is None)
            return 'done'

        res_l, times_l, _, _ = run_timeline(
            [0, 100, 300, 850],
            step_load,
            player_fn=lambda rel: (1, 2),
            appear_fn=lambda btn, rel: (
                btn is assets.WINTER_TOWER_LOADING if rel == 100 else btn is assets.WINTER_TOWER_BACK
            ),
        )
        self.assertEqual(res_l, 'done')
        self.assertEqual(times_l, [0, 850])
        self.assertEqual(saw_prev_board_cleared, [True])

    def test_p1_overlay_takeover_guard_and_sequence_regressions(self):
        """P1: overlay-only early releases never drop wait protection on unhandled/mid-fade flashes; full sequence checks."""
        import module.base.timer as timer_mod

        pink_modal = {'x1': 300, 'y1': 160, 'x2': 980, 'y2': 560, 'left_btn_xy': (470, 520), 'right_btn_xy': (810, 520), 'close_xy': (950, 180)}
        chest_menu = {'x1': 650, 'y1': 260, 'x2': 820, 'y2': 360, 'rows': [(730, 290), (730, 330)]}
        hud_d3 = {
            'depth': 3, 'hp': 240, 'max_hp': 300, 'hp_ratio': 0.80, 'atk': 60, 'def': 40,
            'soul': 100, 'obs_soul': 50, 'orbs': 1, 'keys': {'bronze': 1, 'blood': 0, 'master': 0},
        }

        def make_clock_task(rel_ms_list, appear_fn=None):
            now = [100.0]
            task = self._make_task()
            clicks = []
            task.device.click = lambda btn: clicks.append(btn.name)

            def fake_loop(timeout=2400, skip_first=True):
                for ms in rel_ms_list:
                    now[0] = 100.0 + ms / 1000.0
                    task.device.image = _blank_frame(50)
                    yield

            task.loop = fake_loop
            if appear_fn is None:
                task.appear = lambda btn, offset=None: btn is assets.WINTER_TOWER_BACK
            else:
                task.appear = lambda btn, offset=None: appear_fn(btn, int(round((now[0] - 100.0) * 1000)))
            task._handle_clarity_if_shown = lambda: None
            task._save_run_memory = lambda st: None
            task._report_progress = lambda *a, **kw: None
            return task, now, clicks

        # 1. Transient unhandled modal flash during 3.5s chest menu_click preserves 3.5s deadline; real delayed loot at 1800ms takes over
        task1, now1, clicks1 = make_clock_task([0, 400, 1000, 1800, 2200, 2900])
        explore_ms1 = []
        orig_has_modal = task1._has_modal_or_dialog

        def step1(st):
            explore_ms1.append(int(round((now1[0] - 100.0) * 1000)))
            return 'done'

        task1._step_board_explore = step1
        flash_used = [False]

        def has_modal_flash(img):
            rel = int(round((now1[0] - 100.0) * 1000))
            if rel == 400 and not flash_used[0]:
                flash_used[0] = True
                return True  # Transient flash that sections 2-5 do NOT match
            return orig_has_modal(img)

        task1._has_modal_or_dialog = has_modal_flash
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now1[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'detect_floating_menu', side_effect=lambda im: chest_menu if int(round((now1[0] - 100.0) * 1000)) == 0 else None), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', side_effect=lambda im: pink_modal if int(round((now1[0] - 100.0) * 1000)) == 1800 else None), \
             mock.patch.object(wt_mod, 'detect_confirm_modal', return_value=None), \
             mock.patch.object(wt_mod, 'read_modal_title', return_value='战利品'), \
             mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['打开宝箱', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': '宝箱'}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d3), \
             mock.patch.object(task1, '_handle_floating_menu', side_effect=lambda st, m: (clicks1.append('WT_MENU_ROW_0'), 3.5)[1]):
            res1 = task1._run_tower_loop()
        self.assertEqual(res1, 'done')
        self.assertEqual(clicks1, ['WT_MENU_ROW_0', 'WT_LOOT_CLOSE'])
        self.assertEqual(explore_ms1, [2900])

        # 2. Mid-fade empty-title pink modal flash during 3.5s chest wait keeps original 3.5s deadline (never shrinks to 0.5s!)
        task2, now2, clicks2 = make_clock_task([0, 400, 700, 1100, 2500, 3600])
        explore_ms2 = []
        task2._step_board_explore = lambda st: (explore_ms2.append(int(round((now2[0] - 100.0) * 1000))), 'done')[1]
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now2[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'detect_floating_menu', side_effect=lambda im: chest_menu if int(round((now2[0] - 100.0) * 1000)) == 0 else None), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', side_effect=lambda im: pink_modal if int(round((now2[0] - 100.0) * 1000)) == 400 else None), \
             mock.patch.object(wt_mod, 'detect_confirm_modal', return_value=None), \
             mock.patch.object(wt_mod, 'read_modal_title', return_value=''), \
             mock.patch.object(task2, '_handle_floating_menu', side_effect=lambda st, m: (clicks2.append('WT_MENU_ROW_0'), 3.5)[1]):
            res2 = task2._run_tower_loop()
        self.assertEqual(res2, 'done')
        self.assertEqual(clicks2, ['WT_MENU_ROW_0'])
        self.assertEqual(explore_ms2, [3600])

        # 3. Delayed Equip Compare during 3.5s chest wait takes over immediately at 1200ms and protects next 1.2s
        task3, now3, clicks3 = make_clock_task(
            [0, 500, 1200, 1800, 2500],
            appear_fn=lambda btn, rel: (
                btn is assets.WINTER_TOWER_EQUIP_COMPARE if rel == 1200 else btn is assets.WINTER_TOWER_BACK
            ),
        )
        explore_ms3 = []
        task3._step_board_explore = lambda st: (explore_ms3.append(int(round((now3[0] - 100.0) * 1000))), 'done')[1]
        task3._handle_equip_compare = lambda st, im: clicks3.append('WT_EQUIP_KEEP')
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now3[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'detect_floating_menu', side_effect=lambda im: chest_menu if int(round((now3[0] - 100.0) * 1000)) == 0 else None), \
             mock.patch.object(task3, '_handle_floating_menu', side_effect=lambda st, m: (clicks3.append('WT_MENU_ROW_0'), 3.5)[1]):
            res3 = task3._run_tower_loop()
        self.assertEqual(res3, 'done')
        self.assertEqual(clicks3, ['WT_MENU_ROW_0', 'WT_EQUIP_KEEP'])
        self.assertEqual(explore_ms3, [2500])

        # 4. Combat animation sequence (ready->ready blocked, animating->ready releases, new turn timer protected,
        #    then combat_end 2.2s protects quiet/transient flash and yields to delayed loot modal)
        task4, now4, clicks4 = make_clock_task([0, 100, 350, 450, 600, 750, 1800, 2200, 2600, 3200, 3800, 4400])
        combat_ms4 = []
        explore_ms4 = []
        cstate_by_ms = {0: 'ready', 100: 'ready', 350: 'ready', 450: 'animating', 600: 'ready', 750: 'ready'}
        task4._handle_combat_turn = lambda st: (combat_ms4.append(int(round((now4[0] - 100.0) * 1000))), clicks4.append('WT_COMBAT_SLASH'))
        task4._step_board_explore = lambda st: (explore_ms4.append(int(round((now4[0] - 100.0) * 1000))), 'done')[1]
        orig_has_modal4 = task4._has_modal_or_dialog
        ce_flash = [False]

        def has_modal4(img):
            rel = int(round((now4[0] - 100.0) * 1000))
            if rel == 2200 and not ce_flash[0]:
                ce_flash[0] = True
                return True  # Transient flash during 2.2s combat_end
            return orig_has_modal4(img)

        task4._has_modal_or_dialog = has_modal4
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now4[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_floating_menu', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'combat_state', side_effect=lambda im: cstate_by_ms.get(int(round((now4[0] - 100.0) * 1000)))), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', side_effect=lambda im: pink_modal if int(round((now4[0] - 100.0) * 1000)) == 3200 else None), \
             mock.patch.object(wt_mod, 'detect_confirm_modal', return_value=None), \
             mock.patch.object(wt_mod, 'read_modal_title', return_value='战利品'):
            res4 = task4._run_tower_loop()
        self.assertEqual(res4, 'done')
        self.assertEqual(combat_ms4, [0, 600])
        self.assertEqual(clicks4, ['WT_COMBAT_SLASH', 'WT_COMBAT_SLASH', 'WT_LOOT_CLOSE'])
        self.assertEqual(explore_ms4, [4400])

        # 5. Refused challenge, single-row challenge menu, and verified story battles (Mabel dialog + Melifilia ambush)
        # 5a. Lethal 2-row challenge menu refuses via WT_MENU_ROW_1 and never accepts on retry
        task5a, now5a, clicks5a = make_clock_task([0, 1100, 2200])
        boss_enc = {'text': '首领 生命3000 攻击110 防御43', 'name': '首领', 'hp': 3000, 'atk': 110, 'def': 43, 'is_enemy': True}
        low_hud = dict(hud_d3, hp=50, hp_ratio=0.17)
        step5a_n = [0]

        def step5a(st):
            step5a_n[0] += 1
            if step5a_n[0] == 1:
                st['current_depth'] = 6
                st['deepest_depth'] = 6
                st['pending_target'] = (3, 3, 'explore_entity', (4, 3))
                return 'tapped'
            return 'done'

        task5a._step_board_explore = step5a
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now5a[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'detect_floating_menu', side_effect=lambda im: chest_menu if int(round((now5a[0] - 100.0) * 1000)) == 1100 else None), \
             mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['挑战', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=boss_enc), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(low_hud, depth=6)):
            res5a = task5a._run_tower_loop()
        self.assertEqual(res5a, 'done')
        self.assertEqual(clicks5a, ['WT_MENU_ROW_1'])

        # 5b. Unverified single-row challenge menu ('接受挑战') dismisses via WT_MENU_DISMISS (never clicks row 0!)
        task5b, now5b, clicks5b = make_clock_task([0, 1100, 2200])
        single_menu = {'x1': 650, 'y1': 260, 'x2': 820, 'y2': 315, 'rows': [(730, 290)]}
        step5b_n = [0]

        def step5b(st):
            step5b_n[0] += 1
            if step5b_n[0] == 1:
                st['current_depth'] = 12
                st['deepest_depth'] = 12
                st['pending_target'] = (6, 5, 'approach_target', (6, 6))
                st['last_player_pos'] = (1, 1)  # Far from menu box so dismiss tap is unobstructed
                return 'tapped'
            return 'done'

        task5b._step_board_explore = step5b
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now5b[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'detect_floating_menu', side_effect=lambda im: single_menu if int(round((now5b[0] - 100.0) * 1000)) == 1100 else None), \
             mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['接受挑战']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': '未知敌人', 'is_enemy': True}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_d3, depth=12)):
            res5b = task5b._run_tower_loop()
        self.assertEqual(res5b, 'done')
        self.assertEqual(clicks5b, ['WT_MENU_DISMISS'])

        # 5c. Verified story battles preserved: Mabel bottom-dialog ('赴约') AND Depth 2 Melifilia mandatory ambush ('挑战')
        task5c, now5c, clicks5c = make_clock_task([0, 1300])
        task5c._step_board_explore = lambda st: 'done'
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now5c[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', side_effect=lambda im: int(round((now5c[0] - 100.0) * 1000)) == 0), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'detect_floating_menu', side_effect=lambda im: chest_menu if int(round((now5c[0] - 100.0) * 1000)) == 0 else None), \
             mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['赴约', '离开']), \
             mock.patch.object(wt_mod, 'ocr_text_lines', return_value='梅贝尔'):
            res5c = task5c._run_tower_loop()
        self.assertEqual(res5c, 'done')
        self.assertEqual(clicks5c, ['WT_DIALOG_CHOICE_0'])

        task5d, now5d, clicks5d = make_clock_task([0, 1100])
        task5d._step_board_explore = lambda st: 'done'
        ambush_enc = {'text': '梅丽菲利亚 生命120 攻击35 防御5', 'name': '梅丽菲利亚', 'hp': 120, 'atk': 35, 'def': 5, 'is_enemy': True}
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now5d[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'detect_floating_menu', side_effect=lambda im: single_menu if int(round((now5d[0] - 100.0) * 1000)) == 0 else None), \
             mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['挑战']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=ambush_enc), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_d3, depth=2)):
            res5d = task5d._run_tower_loop()
        self.assertEqual(res5d, 'done')
        self.assertEqual(clicks5d, ['WT_MENU_ROW_0'])

        # 6. Floor-change path through _run_tower_loop: depth 3 -> depth 4 settles & clears stale caches without premature tap
        task6, now6, clicks6 = make_clock_task([0, 200, 1000, 1200, 1400])
        grid_f = [['wall'] * 8 for _ in range(8)]
        grid_f[1][1] = 'player'
        grid_f[1][2] = 'floor'
        grid_f[1][3] = 'pickup'
        hud_seq = [dict(hud_d3, depth=3), dict(hud_d3, depth=4), dict(hud_d3, depth=4)]
        hud_i = [0]
        seen_prev_scan_grids = []

        def fake_hud6(im, prev_hud=None):
            idx = min(hud_i[0], len(hud_seq) - 1)
            hud_i[0] += 1
            if isinstance(prev_hud, dict):
                prev_hud['vals'] = {'depth': hud_seq[idx]['depth']}
            return hud_seq[idx]

        def fake_cls6(im, player_pos=None, prev_scan=None):
            seen_prev_scan_grids.append(prev_scan.get('grid') if isinstance(prev_scan, dict) else None)
            if isinstance(prev_scan, dict):
                prev_scan['board'] = im[int(wt.BOARD_Y0):wt.BOARD_Y1, int(wt.BOARD_X0):wt.BOARD_X1]
                prev_scan['grid'] = [list(r) for r in grid_f]
                prev_scan['crimson_biome'] = False
            return [list(r) for r in grid_f], (1, 1)

        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now6[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'detect_floating_menu', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'find_player_pos', return_value=(1, 1)), \
             mock.patch.object(wt_mod, 'read_hud_stats', side_effect=fake_hud6), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': ''}), \
             mock.patch.object(wt_mod, 'classify_board', side_effect=fake_cls6), \
             mock.patch.object(task6, '_try_restore_floor_memory', return_value=None), \
             mock.patch.object(task6, '_clear_floor_failure', return_value=None):
            task6._run_tower_loop()
        # Depth transition 3 -> 4 must invalidate cached grid (no stale depth-3 grid passed on depth-4 scan),
        # settle on first depth-4 frame, tap depth-4 pickup exactly once after confirmation, and hold 1400ms behind new timer.
        self.assertEqual(seen_prev_scan_grids, [None, None, None])
        self.assertEqual(clicks6, ['WT_TILE_1_3'])

    def test_locked_chest_pass_through_to_lever_and_missing_key_shop_purchase(self):
        """Locked chests (`封印宝箱`) allow stepping across directly to levers behind them, and missing keys trigger Finia shop."""
        # 1. Depth 2 scenario: player at (6,6), locked sealed chest at (7,6) (`entity`/`chest`), lever at (7,7).
        #    Leaving `需要万能钥匙x1` records (7,6) in both `locked_doors` and `locked_chests`, so next step taps lever (7,7) directly!
        task = self._make_task()
        board_img = _blank_frame(72)
        clicks = []
        task.device.image = board_img
        task.device.click = lambda btn: clicks.append(btn.name)
        task._report_progress = lambda *a, **kw: None
        task._save_run_memory = lambda *a, **kw: None

        grid = [['wall'] * 8 for _ in range(8)]
        grid[6][6] = 'player'
        grid[7][6] = 'entity'  # Sealed chest often classified as entity/book/chest
        grid[7][7] = 'lever'
        grid[7][0] = 'stairs'
        grid[1][7] = 'portal_closed'
        fmem = wt_mod._new_floor_mem()
        fmem['tiles'] = {(r, c): grid[r][c] for r in range(8) for c in range(8)}
        state = {
            'current_depth': 2, 'deepest_depth': 2, 'frontier_deaths': 0,
            'floors': {2: fmem}, 'pending_target': (7, 6, 'explore_entity', (6, 6)),
            'last_player_pos': (6, 6), 'prev_board': None, 'still_frames': 2,
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
        }
        hud_d2 = {
            'depth': 2, 'hp': 330, 'max_hp': 330, 'hp_ratio': 1.0, 'atk': 85, 'def': 63,
            'soul': 96, 'obs_soul': 0, 'orbs': 5, 'keys': {'bronze': 0, 'blood': 0, 'master': 0},
        }
        menu = {'x1': 596, 'y1': 600, 'x2': 808, 'y2': 701, 'rows': [(702, 630), (702, 671)]}
        enc_chest = {'text': '封E刀宝箱 色的箱盖扣。', 'name': '封E刀宝箱', 'is_locked': False}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['需要万能钥匙x1', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=enc_chest), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d2):
            task._handle_floating_menu(state, menu)
        self.assertEqual(clicks, ['WT_MENU_ROW_1'])
        self.assertIn((7, 6), fmem['locked_doors'])
        self.assertIn((7, 6), fmem['locked_chests'])
        self.assertEqual(fmem['lock_keys'][(7, 6)], ('master', 1))

        # Next board explore MUST reach across (7,6) and click lever (7,7) directly (NEVER clicking the chest as a waypoint!).
        clicks.clear()
        state['still_frames'] = 2
        state['prev_board'] = None
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d2), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (6, 6))):
            step_res = task._step_board_explore(state)
        self.assertEqual(step_res, 'tapped')
        self.assertEqual(clicks, ['WT_TILE_7_7'])

        # Meanwhile a real locked door (`古铜之门`) must NEVER be put in `locked_chests` (still blocks tiles behind it).
        self.assertFalse(wt.is_locked_chest_encounter('需要古铜钥匙x1', '古铜之门 封印之门', 'door'))
        self.assertTrue(wt.is_locked_chest_encounter('需要万能钥匙x1', '封印宝箱 青蓝色的箱盖紧扣着', 'entity'))

        # 2. Depth 6 with a locked master-key door/chest blocking progress (0 master keys, 200 souls >= 124) ->
        #    triggers `want_key_shop = {'key': 'master', ...}` and detours via bonfire to Depth 1 Finia shop!
        grid_d6 = [['wall'] * 8 for _ in range(8)]
        grid_d6[4][4] = 'player'
        grid_d6[4][5] = 'door'
        grid_d6[4][3] = 'bonfire_lit'
        fmem6 = wt_mod._new_floor_mem()
        fmem6['tiles'] = {(r, c): grid_d6[r][c] for r in range(8) for c in range(8)}
        fmem6['done'].add((4, 3))
        fmem6['locked_doors'].add((4, 5))
        fmem6['lock_keys'][(4, 5)] = ('master', 1)
        state6 = {
            'current_depth': 6, 'deepest_depth': 6, 'frontier_deaths': 0,
            'floors': {6: fmem6}, 'pending_target': None, 'last_player_pos': (4, 4),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
        }
        hud_d6 = dict(hud_d2, depth=6, soul=200, keys={'bronze': 0, 'blood': 0, 'master': 0})
        clicks.clear()
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d6), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid_d6, (4, 4))):
            res6 = task._step_board_explore(state6)
        self.assertEqual(res6, 'tapped')
        self.assertEqual(state6['want_key_shop']['key'], 'master')
        self.assertEqual(state6['want_key_shop']['depth'], 1)
        self.assertEqual(clicks, ['WT_TILE_4_3'])

        # Before Depth 5 (`deepest_depth=2`), master key is locked (`深度 5 解锁`) -> do NOT detour for master key!
        state_early = dict(state6, current_depth=2, deepest_depth=2, want_key_shop=None, floors={2: fmem6})
        self.assertIsNone(task._pick_needed_shop_key(state_early, fmem6, 2, dict(hud_d6, depth=2), blocking=True))

        # 3. Inside Finia shop modal with `want_key_shop={'key': 'master', 'target_count': 1}`:
        #    reads held keys from un-dimmed modal panel (even when background HUD keys are None!),
        #    clicks `万能钥匙` once, and exits cleanly after purchase without buying unrelated items.
        import module.base.timer as timer_mod

        pink_modal = {'x1': 110, 'y1': 85, 'x2': 1168, 'y2': 635, 'left_btn_xy': (950, 592), 'right_btn_xy': (1085, 592), 'close_xy': (1120, 125)}
        shop_task = self._make_task()
        shop_clicks = []
        now_s = [100.0]

        def shop_loop(timeout=2400, skip_first=True):
            for ms in (0, 1100, 2200, 3300):
                now_s[0] = 100.0 + ms / 1000.0
                shop_task.device.image = _blank_frame(20)
                yield

        shop_task.loop = shop_loop
        shop_task.device.click = lambda btn: shop_clicks.append(btn.name)
        shop_task.appear = lambda btn, offset=None: btn is assets.WINTER_TOWER_BACK
        shop_task._handle_clarity_if_shown = lambda: None
        shop_task._save_run_memory = lambda st: None
        shop_task._report_progress = lambda *a, **kw: None
        shop_step_i = [0]

        def shop_step(st):
            shop_step_i[0] += 1
            if shop_step_i[0] == 1:
                st['current_depth'] = 1
                st['deepest_depth'] = 6
                st['want_key_shop'] = {'key': 'master', 'target_count': 1, 'depth': 1, 'blocking': True}
                return 'tapped'
            return 'done'

        shop_task._step_board_explore = shop_step
        modal_frames = {1100: pink_modal, 2200: pink_modal}
        held_seq = iter([{'bronze': 0, 'master': 0}, {'bronze': 0, 'master': 1}])
        hud_dimmed = {
            'depth': 1, 'hp': None, 'max_hp': None, 'hp_ratio': 0.0, 'atk': None, 'def': None,
            'soul': None, 'obs_soul': None, 'orbs': 0, 'keys': {'bronze': None, 'blood': None, 'master': None},
        }
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now_s[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_floating_menu', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', side_effect=lambda im: modal_frames.get(int(round((now_s[0] - 100.0) * 1000)))), \
             mock.patch.object(wt_mod, 'detect_confirm_modal', return_value=None), \
             mock.patch.object(wt_mod, 'read_modal_title', return_value='菲妮娅·购买道具'), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_dimmed), \
             mock.patch.object(wt_mod, 'ocr_int', side_effect=[200, 76]), \
             mock.patch.object(wt_mod, 'read_shop_held_keys', side_effect=lambda im: next(held_seq)), \
             mock.patch.object(wt_mod, 'find_shop_buy_row', side_effect=lambda im, kws: (1017, 352, '万能钥匙') if any('万能' in str(k) for k in kws) else None):
            res_shop = shop_task._run_tower_loop()
        self.assertEqual(res_shop, 'done')
        self.assertEqual(shop_clicks, ['WT_SHOP_BUY', 'WT_SHOP_LEAVE'])

    def test_legacy_locked_chest_restore_garbled_door_menu_and_no_clarity_burn_on_nav_stall(self):
        """Regression for 05:19/05:20 live logs: legacy locked_doors migration, ['门','开'] OCR, and no restart on nav stall."""
        import module.base.timer as timer_mod
        import module.resonance.winter_tower_state as wts

        # 1. Legacy persisted floor memory (saved before `locked_chests` existed):
        #    non-door entry `(7, 6)` ('entity' sealed chest) is dropped on restore; real `'door'` `(1, 4)` stays locked.
        grid = [['wall'] * 8 for _ in range(8)]
        grid[6][6] = 'player'
        grid[7][6] = 'entity'
        grid[1][4] = 'door'
        raw_legacy = {
            'layout': wts.floor_layout_fingerprint(grid),
            'done': [], 'walls': [], 'walkable': [[6, 6]], 'stairs': [], 'portals': [], 'fountains': [],
            'locked_doors': [[7, 6], [1, 4]],
            'lock_keys': {'7,6': ['master', 1], '1,4': ['bronze', 1]},
        }
        mem = wt_mod._new_floor_mem()
        self.assertTrue(wts.deserialize_floor_memory(raw_legacy, grid, mem))
        self.assertNotIn((7, 6), mem['locked_doors'])
        self.assertNotIn((7, 6), mem['lock_keys'])
        self.assertIn((1, 4), mem['locked_doors'])
        self.assertEqual(mem['lock_keys'][(1, 4)], ('bronze', 1))

        # 2. Garbled CnOcr door menu `['门', '开']` (`开门`/`离开` missing first chars) on Depth 1 bronze door,
        #    and `['丹门', 'a']` (`开门`/`离开` misread when bottom row is garbled) on Depth 2 blood door:
        enc_bronze = {'text': '{调E刀之个门 露要古铜。', 'is_locked': True}
        hud_has = {'depth': 1, 'hp': 330, 'max_hp': 330, 'hp_ratio': 1.0, 'keys': {'bronze': 1, 'blood': 0, 'master': 0}}
        hud_none = {'depth': 1, 'hp': 330, 'max_hp': 330, 'hp_ratio': 1.0, 'keys': {'bronze': 0, 'blood': 0, 'master': 0}}
        self.assertEqual(wt.decide_floating_menu_action(['门', '开'], enc_bronze, hud_has, 1, 1), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['门', '开'], enc_bronze, hud_none, 1, 1), ('leave', 1))
        self.assertEqual(wt.decide_floating_menu_action(['ii', '开'], enc_bronze, hud_has, 6, 6), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['ii', '开'], enc_bronze, hud_none, 6, 6), ('leave', 1))
        enc_blood = {'text': '血 EI门之个门 露要染血钥。', 'is_locked': True}
        hud_blood = {'depth': 2, 'hp': 330, 'max_hp': 330, 'hp_ratio': 1.0, 'keys': {'bronze': 0, 'blood': 1, 'master': 0}}
        self.assertEqual(wt.decide_floating_menu_action(['丹门', 'a'], enc_blood, hud_blood, 2, 2), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['丹门', 'a'], enc_blood, hud_none, 2, 2), ('leave', -1))

        # Even if both menu rows are completely unreadable (`leave[-1]`), never permanently lock a door when key is held,
        # and when the menu overlaps Grimm's tile, fall back to dismissing on the safe non-board HUD margin up to 2 times.
        t_ocr = self._make_task()
        t_ocr.device.image = _blank_frame(72)
        fm_ocr = wt_mod._new_floor_mem()
        st_ocr = {
            'current_depth': 1, 'deepest_depth': 1, 'frontier_deaths': 0,
            'floors': {1: fm_ocr}, 'pending_target': (1, 4, 'explore_entity', (0, 4)),
            'last_player_pos': (0, 4), 'stall': wt_mod.Timer(90).start(), 'combat': wt_mod._new_combat_ctx(),
        }
        pbox = wt.tile_box(0, 4)
        menu_ocr = {'x1': pbox[0] - 10, 'y1': pbox[1] - 10, 'x2': pbox[2] + 40, 'y2': pbox[3] + 40,
                    'rows': [(pbox[0] + 40, pbox[1] + 20), (pbox[0] + 40, pbox[1] + 65)]}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['门', '???']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=enc_bronze), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_has):
            self.assertIsNotNone(t_ocr._handle_floating_menu(st_ocr, menu_ocr))
            self.assertIsNotNone(t_ocr._handle_floating_menu(st_ocr, menu_ocr))
            self.assertIsNone(t_ocr._handle_floating_menu(st_ocr, menu_ocr))
        self.assertNotIn((1, 4), fm_ocr['locked_doors'])
        self.assertEqual(fm_ocr['attempts'].get((1, 4)), 1)
        self.assertEqual([c[0][0].name for c in t_ocr.device.click.call_args_list], ['WT_MENU_DISMISS', 'WT_MENU_DISMISS'])
        self.assertEqual(t_ocr.device.click.call_args_list[0][0][0].area, (1030, 82, 1140, 108))

        # Even if `leave[1]` triggers on a garbled row 0 without `需要`/`露要` while the key is already held,
        # never permanently lock the door in `locked_doors`.
        t_ocr2 = self._make_task()
        t_ocr2.device.image = _blank_frame(72)
        fm_ocr2 = wt_mod._new_floor_mem()
        st_ocr2 = {
            'current_depth': 6, 'deepest_depth': 6, 'frontier_deaths': 0,
            'floors': {6: fm_ocr2}, 'pending_target': (5, 1, 'explore_entity', (6, 1)),
            'last_player_pos': (6, 1), 'stall': wt_mod.Timer(90).start(), 'combat': wt_mod._new_combat_ctx(),
        }
        hud_has_d6 = dict(hud_has, depth=6)
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['乱码', '开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=enc_bronze), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_has_d6):
            self.assertIsNotNone(t_ocr2._handle_floating_menu(st_ocr2, menu_ocr))
        self.assertNotIn((5, 1), fm_ocr2['locked_doors'])
        self.assertEqual(fm_ocr2['attempts'].get((5, 1)), 1)

        # 3. Pure navigation stall (`frontier_deaths=0`, `deferred_enemies={}`) must NEVER trigger 50-clarity restart,
        #    even when `fail_count` already reached 1 on that depth; combat-wall stalls (`deferred_enemies` non-empty) still can.
        for has_deferred, expect_res, expect_clicks in (
            (False, 'stalled', []),
            (True, 'done', ['WT_OPEN_SETTINGS']),
        ):
            t = self._make_task()
            clicks = []
            now = [100.0]

            def mk_loop(timeout=2400, skip_first=True):
                for ms in (0, 700, 1800):
                    now[0] = 100.0 + ms / 1000.0
                    t.device.image = _blank_frame(50)
                    yield

            t.loop = mk_loop
            t.device.click = lambda btn: clicks.append(btn.name)
            t.appear = lambda btn, offset=None: btn is assets.WINTER_TOWER_BACK
            t._handle_clarity_if_shown = lambda: None
            t._save_run_memory = lambda st: None
            t._report_progress = lambda *a, **kw: None
            t._peek_floor_failure = lambda d: 2
            t._can_start_new_run = lambda: True if len(clicks) == 0 else False
            t._daily_run_limit = lambda: 1
            t._load_daily_state = lambda: {'day': '2026-12-26', 'runs': 0, 'fail_depth': 2, 'fail_count': 1}

            def fake_step(st, hd=has_deferred):
                st['current_depth'] = 2
                st['deepest_depth'] = 2
                fm = st['floors'].setdefault(2, wt_mod._new_floor_mem())
                if hd:
                    fm['deferred_enemies'][(3, 3)] = {'name': '首领', 'hp': 3000, 'atk': 110, 'def': 43}
                return 'stalled'

            t._step_board_explore = fake_step
            with mock.patch.object(timer_mod, 'time', side_effect=lambda: now[0]), \
                 mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
                 mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
                 mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
                 mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
                 mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
                 mock.patch.object(wt_mod, 'detect_floating_menu', return_value=None), \
                 mock.patch.object(wt_mod, 'combat_state', return_value=None), \
                 mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False):
                res = t._run_tower_loop()
            self.assertEqual(res, expect_res)
            self.assertEqual(clicks, expect_clicks)
            if not has_deferred:
                self.assertIsNone(t._wt_stall_depth)

        # 4. Depth 9 regression: pulled lever flickering between `lever` and `entity` (e.g. when Grimm leaves (2,5))
        #    must NOT wipe `(1, 5)` from `done` and cause a `(2,5) <-> (4,4) -> (1,5)` pull_lever ping-pong stall.
        fm_lev = wt_mod._new_floor_mem()
        g_lev = [['floor'] * 8 for _ in range(8)]
        g_lev[2][5] = 'player'
        g_lev[1][5] = 'lever'
        self.assertTrue(wt.update_floor_tiles(fm_lev, g_lev, (2, 5)))
        fm_lev['done'].add((1, 5))
        g_lev[1][5] = 'entity'
        self.assertTrue(wt.update_floor_tiles(fm_lev, g_lev, (2, 5)))
        self.assertIn((1, 5), fm_lev['done'])
        # Also when first recorded as `entity` (depleted) and then shifting to `lever` as Grimm walks away
        fm_lev2 = wt_mod._new_floor_mem()
        g_lev2 = [['floor'] * 8 for _ in range(8)]
        g_lev2[2][5] = 'player'
        g_lev2[1][5] = 'entity'
        self.assertTrue(wt.update_floor_tiles(fm_lev2, g_lev2, (2, 5)))
        fm_lev2['done'].add((1, 5))
        g_lev2[2][5] = 'floor'
        g_lev2[4][4] = 'player'
        g_lev2[1][5] = 'lever'
        self.assertTrue(wt.update_floor_tiles(fm_lev2, g_lev2, (4, 4)))
        self.assertIn((1, 5), fm_lev2['done'])

        # 5. Depth 9 floating toast regression (`生命值已满，无需拾取` hovering over confirmed floor/door_open tiles):
        #    a toast briefly turning `(6, 4)`/`(5, 4)` into `'entity'` must NOT trigger settle waits, must NOT be chased
        #    as `explore_entity`, and must stay walkable so Grimm continues directly to `(1, 7)` instead of looping.
        fm_toast = wt_mod._new_floor_mem()
        g_toast = [['wall'] * 8 for _ in range(8)]
        for p in ((4, 4), (6, 4), (7, 4), (7, 5), (7, 6), (5, 6), (5, 7), (4, 7), (3, 7), (2, 7)):
            g_toast[p[0]][p[1]] = 'floor'
        g_toast[5][4] = 'door_open'
        g_toast[6][6] = 'door_open'
        g_toast[1][7] = 'entity'
        g_toast[4][4] = 'player'
        self.assertTrue(wt.update_floor_tiles(fm_toast, g_toast, (4, 4)))
        # Grimm steps to (7, 5); toast hovers over (6, 4) and (5, 4), flipping both to 'entity'
        g_toast[4][4] = 'floor'
        g_toast[7][5] = 'player'
        g_toast[6][4] = 'entity'
        g_toast[5][4] = 'entity'
        self.assertTrue(wt.update_floor_tiles(fm_toast, g_toast, (7, 5)))
        self.assertEqual(fm_toast['tiles'][(6, 4)], 'floor')
        self.assertEqual(fm_toast['tiles'][(5, 4)], 'door_open')
        hud_t = {'depth': 9, 'hp': 480, 'max_hp': 480, 'hp_ratio': 1.0, 'atk': 170, 'def': 117, 'soul': 701, 'orbs': 4, 'keys': {}}
        self.assertEqual(wt.choose_next_board_target(g_toast, (7, 5), 9, 9, fm_toast, hud_t), (1, 7, 'explore_entity'))
        # Meanwhile a real pickup drop on a floor tile still registers normally
        g_toast[6][4] = 'pickup'
        self.assertFalse(wt.update_floor_tiles(fm_toast, g_toast, (7, 5)))
        self.assertTrue(wt.update_floor_tiles(fm_toast, g_toast, (7, 5)))
        self.assertEqual(fm_toast['tiles'][(6, 4)], 'pickup')

        # 6. Depth 16 regressions:
        #    (a) Garbled pickup/leave OCR `['始取', '螭开']` picks up the SSR drop (`click[0]`), while `'取消'` stays leave.
        #    (b) Unreadable `leave[-1]` menu does NOT permanently mark a drop `done`.
        #    (c) `escape_prop` skips already-done non-walkable levers and counts failed attempts even when encounter is depleted.
        self.assertEqual(wt.decide_floating_menu_action(['始取', '螭开'], {'name': '杀人鬼霰弹铳·SSR'}, hud_t, 16, 16), ('click', 0))
        self.assertEqual(wt.decide_floating_menu_action(['???', '取消'], {}, hud_t, 16, 16), ('leave', 1))

        t16 = self._make_task()
        t16.device.image = _blank_frame(72)
        fm16 = wt_mod._new_floor_mem()
        st16 = {
            'current_depth': 16, 'deepest_depth': 16, 'frontier_deaths': 0,
            'floors': {16: fm16}, 'pending_target': (5, 1, 'explore_entity', (6, 1)),
            'last_player_pos': (6, 1), 'stall': wt_mod.Timer(90).start(), 'combat': wt_mod._new_combat_ctx(),
        }
        menu16 = {'x1': 500, 'y1': 200, 'x2': 680, 'y2': 300, 'rows': [(590, 230), (590, 275)]}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['怪字', '乱码']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'name': '杀人鬼霰弹铳'}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_t, depth=16)):
            t16._handle_floating_menu(st16, menu16)
        self.assertNotIn((5, 1), fm16['done'])
        self.assertEqual(fm16['attempts'].get((5, 1)), 1)

        g16 = [['wall'] * 8 for _ in range(8)]
        g16[0][4] = 'entity'
        g16[0][5] = 'player'
        g16[0][6] = 'lever'
        g16[1][5] = 'floor'
        fm_esc = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fm_esc, g16, (0, 5))
        fm_esc['done'].update({(0, 4), (0, 6)})
        # Already-done pulled lever (0, 6) must NOT be chosen by `escape_prop`
        self.assertIsNone(wt.choose_next_board_target(g16, (0, 5), 16, 16, fm_esc, dict(hud_t, depth=16)))
        # Even if `escape_prop` taps a depleted tile without moving, attempts must increment (never pop to 0)
        st_esc = {
            'current_depth': 16, 'deepest_depth': 16, 'frontier_deaths': 0,
            'floors': {16: fm_esc}, 'pending_target': (0, 6, 'escape_prop', (0, 5)),
            'last_player_pos': (0, 5), 'prev_board': None, 'still_frames': 2,
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
        }
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_t, depth=16)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g16, (0, 5))), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': '铜柄拉杆 远处的传送门已经显形', 'is_depleted': True}):
            t16._step_board_explore(st_esc)
        self.assertEqual(fm_esc['attempts'].get((0, 6)), 1)

        # (d) Blood-pooled weapon drop on non-crimson Depth 16 floor must NOT match crimson-cavern rock wall rule #4
        #     (nor trigger wall when a bright high-contrast weapon sprite sits in the center of a crimson tile).
        drop_tile = np.full((80, 80, 3), (74, 38, 55), dtype=np.uint8)
        drop_tile[::2, ::2] = (86, 46, 66)
        drop_tile[24:56, 20:60] = (220, 180, 190)
        drop_tile[30:50, 28:52] = (45, 25, 35)
        self.assertEqual(wt._tile_wall_or_floor(drop_tile, crimson_biome=False), 'entity')
        self.assertEqual(wt._tile_wall_or_floor(drop_tile, crimson_biome=True), 'entity')

        # 7. Depth 22 bag stock regression: thin 50px pink borders on row 2 (`星屑泉水·大`) must still be detected,
        #    and `_read_bag_item_qty` must override CnOcr's truncated `星泉水×2` with the dedicated digit OCR `29`.
        bag22 = _blank_frame(20)
        # Row 1: full 90px pink top/bottom border; Row 2: 50px bottom border (below old 55px threshold)
        bag22[176:178, 838:930] = (170, 70, 110)
        bag22[224:226, 838:930] = (170, 70, 110)
        bag22[279:281, 838:930] = (170, 70, 110)
        bag22[327:329, 850:900] = (170, 70, 110)
        # Put bright glyph segments in Row 1 (`星屑泉水` + gap + `x` + `29`) and Row 2 (`星屑泉水·大` + gap + `x` + `4`)
        bag22[180:196, 392:479] = (230, 230, 230)
        bag22[180:196, 488:500] = (230, 230, 230)
        bag22[180:196, 501:531] = (230, 230, 230)
        bag22[284:300, 392:524] = (230, 230, 230)
        bag22[284:300, 533:545] = (230, 230, 230)
        bag22[284:300, 546:563] = (230, 230, 230)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['星泉水×2', '使用', '星屑泉水·六×4', '使用']), \
             mock.patch.object(wt, 'ocr_int', side_effect=[29, 4]):
            btn22, units22 = wt.read_bag_heal(bag22)
        self.assertIsNotNone(btn22)
        self.assertEqual(units22, 29 + 4 * 2)

        # 8. Depth 5 missing-Mabel forge detour regression: when no NPC exists on Depth 5 and default `(6, 3)` is
        #    empty floor/player, cancel `want_forge_depth5` (`forge_depth5_missing=True`) and warp back up via bonfire.
        t_d5 = self._make_task()
        t_d5.device.image = _blank_frame(72)
        d5_clicks = []
        t_d5.device.click = lambda btn: d5_clicks.append(btn.name)
        t_d5._report_progress = lambda *a, **kw: None
        g_d5 = [['floor'] * 8 for _ in range(8)]
        g_d5[6][3] = 'player'
        g_d5[3][3] = 'bonfire_lit'
        fm_d5 = wt_mod._new_floor_mem()
        fm_d5['tiles'] = {(r, c): g_d5[r][c] for r in range(8) for c in range(8) if (r, c) != (6, 3)}
        fm_d5['done'].add((3, 3))
        st_d5 = {
            'current_depth': 5, 'deepest_depth': 25, 'frontier_deaths': 0,
            'has_vorpal': True, 'vorpal_ur': False, 'want_forge_depth5': True,
            'floors': {5: fm_d5}, 'pending_target': None, 'last_player_pos': (6, 3),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
        }
        hud_d5 = {'depth': 5, 'hp': 720, 'max_hp': 720, 'hp_ratio': 1.0, 'atk': 272, 'def': 187, 'soul': 3797, 'obs_soul': 823, 'orbs': 6, 'keys': {}}
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d5), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d5, (6, 3))):
            res_d5 = t_d5._step_board_explore(st_d5)
        self.assertEqual(res_d5, 'tapped')
        self.assertTrue(st_d5['forge_depth5_missing'])
        self.assertEqual(st_d5['forge_depth'], 13)
        self.assertTrue(st_d5['want_forge_depth5'])
        self.assertEqual(d5_clicks, ['WT_TILE_4_3'])
        # If Depth 13 also has no reachable Mabel, cancel forge detour cleanly (`forge_missing=True`).
        st_d5['current_depth'] = 13
        st_d5['floors'][13] = wt_mod._new_floor_mem()
        st_d5['floors'][13]['tiles'] = dict(fm_d5['tiles'])
        st_d5['floors'][13]['done'].add((3, 3))
        st_d5['pending_target'] = None
        st_d5['prev_board'] = None
        st_d5['still_frames'] = 2
        d5_clicks.clear()
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_d5, depth=13)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d5, (6, 3))):
            res_d13 = t_d5._step_board_explore(st_d5)
        self.assertEqual(res_d13, 'tapped')
        self.assertFalse(st_d5['want_forge_depth5'])
        self.assertTrue(st_d5['forge_missing'])
        self.assertEqual(d5_clicks, ['WT_TILE_4_3'])

        # 9. Depth 28 Siegfried blink regression: a single blink/fade frame with `depth28_boss_alive=False` (or ANY
        #    frame while `(3,3)` is still in `deferred_enemies`) must NOT set `boss_defeated=True`, so Grimm attacks
        #    Siegfried with `fight_boss_or_gatekeeper` instead of walking into `(3,3)` as `approach_target`.
        t_d28 = self._make_task()
        t_d28.device.image = _blank_frame(72)
        d28_clicks = []
        t_d28.device.click = lambda btn: d28_clicks.append(btn.name)
        t_d28._report_progress = lambda *a, **kw: None
        g_d28 = [['wall'] * 8 for _ in range(8)]
        g_d28[4][3] = 'player'
        g_d28[3][3] = 'boss'
        g_d28[2][3] = 'boss'
        g_d28[7][3] = 'bonfire_lit'
        g_d28[0][3] = 'portal_open'
        fm_d28 = wt_mod._new_floor_mem()
        fm_d28['done'].add((7, 3))
        fm_d28['deferred_enemies'][(3, 3)] = {'is_enemy': True, 'name': '齐格弗里德', 'hp': 52000, 'atk': 265, 'def': 82}
        st_d28 = {
            'current_depth': 28, 'deepest_depth': 28, 'frontier_deaths': 0, 'bag_stock': 35,
            'restock_depth5_done': True, 'restock_depth1_done': True,
            'floors': {28: fm_d28}, 'pending_target': None, 'last_player_pos': (4, 3),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
        }
        hud_d28_s = {'depth': 28, 'hp': 870, 'max_hp': 870, 'hp_ratio': 1.0, 'atk': 338, 'def': 193, 'soul': 794, 'obs_soul': 537, 'orbs': 5, 'keys': {}}
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d28_s), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d28, (4, 3))), \
             mock.patch.object(wt_mod, 'depth28_boss_alive', return_value=False):
            for _ in range(3):
                st_d28['still_frames'] = 2
                st_d28['prev_board'] = None
                st_d28['pending_target'] = None
                res_d28 = t_d28._step_board_explore(st_d28)
        self.assertEqual(res_d28, 'tapped')
        self.assertFalse(fm_d28.get('boss_defeated', False))
        self.assertEqual(st_d28['pending_target'][:3], (3, 3, 'fight_boss_or_gatekeeper'))

        # 10. Depth 2 bloodstain waypoint regression: tapping `有字的血痕` (`blood`) inspects it without moving Grimm,
        #     so `find_walk_waypoint` must prefer `door_open`/`floor` over `blood`, and failed taps on `blood` must
        #     never block walking across it to reach the portal beyond.
        g_bld = [['wall'] * 8 for _ in range(8)]
        g_bld[5][6] = 'player'
        g_bld[4][6] = 'door_open'
        g_bld[3][6] = 'blood'
        g_bld[2][6] = 'pickup'
        g_bld[1][6] = 'entity'
        g_bld[1][7] = 'portal_open'
        extra_bld = {(2, 6), (1, 6)}
        self.assertEqual(wt.find_walk_waypoint(g_bld, (5, 6), (1, 7), extra_walkable=extra_bld, max_steps=4), (4, 6))
        # Once standing at (4, 6), even if (3, 6) previously accumulated 2 failed taps, Grimm still crosses it to (1, 7).
        t_bld = self._make_task()
        t_bld.device.image = _blank_frame(72)
        bld_clicks = []
        t_bld.device.click = lambda btn: bld_clicks.append(btn.name)
        t_bld._report_progress = lambda *a, **kw: None
        g_bld[5][6] = 'floor'
        g_bld[4][6] = 'player'
        fm_bld = wt_mod._new_floor_mem()
        fm_bld['done'].update({(2, 6), (1, 6)})
        fm_bld['walkable'].update({(2, 6), (1, 6)})
        fm_bld['attempts'][(3, 6)] = 2
        st_bld = {
            'current_depth': 2, 'deepest_depth': 2, 'frontier_deaths': 0,
            'floors': {2: fm_bld}, 'pending_target': None, 'last_player_pos': (4, 6),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
        }
        hud_bld = {'depth': 2, 'hp': 330, 'max_hp': 330, 'hp_ratio': 1.0, 'atk': 93, 'def': 67, 'soul': 262, 'obs_soul': 262, 'orbs': 5, 'keys': {}}
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_bld), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_bld, (4, 6))):
            res_bld = t_bld._step_board_explore(st_bld)
        self.assertEqual(res_bld, 'tapped')
        self.assertEqual(bld_clicks, ['WT_TILE_1_7'])

        # 11. Depth 17 looted corpse waypoint regression: looting a corpse via `inspect_after_menu` must mark it
        #     in `depleted_corpses`, and `done & walkable` non-walkable props must be treated as pass-through only
        #     so `approach_target` never taps the corpse directly (which previously discarded it from `walkable`).
        g_d17 = [['wall'] * 8 for _ in range(8)]
        g_d17[5][7] = 'player'
        g_d17[6][7] = 'entity'  # looted `卡尔的遗体`
        g_d17[6][6] = 'book'
        g_d17[6][5] = 'floor'
        t_d17 = self._make_task()
        t_d17.device.image = _blank_frame(72)
        d17_clicks = []
        t_d17.device.click = lambda btn: d17_clicks.append(btn.name)
        t_d17._report_progress = lambda *a, **kw: None
        fm_d17 = wt_mod._new_floor_mem()
        fm_d17['attempts'][(6, 6)] = 1
        st_d17 = {
            'current_depth': 17, 'deepest_depth': 17, 'frontier_deaths': 0,
            'floors': {17: fm_d17}, 'pending_target': None, 'last_player_pos': (5, 7),
            'inspect_after_menu': (17, (6, 7), True),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
        }
        hud_d17 = {'depth': 17, 'hp': 660, 'max_hp': 660, 'hp_ratio': 1.0, 'atk': 226, 'def': 162, 'soul': 1382, 'obs_soul': 791, 'orbs': 4, 'keys': {}}
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d17), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d17, (5, 7))):
            res_d17 = t_d17._step_board_explore(st_d17)
        self.assertEqual(res_d17, 'tapped')
        self.assertIn((6, 7), fm_d17['depleted_corpses'])
        self.assertIn((6, 7), fm_d17['walkable'])
        self.assertEqual(d17_clicks, ['WT_TILE_6_6'])
        # Even after restoring from persisted floor memory (without `depleted_corpses`), `(6, 7)` stays pass-through.
        fm_d17['depleted_corpses'].clear()
        st_d17['pending_target'] = None
        st_d17['prev_board'] = None
        st_d17['still_frames'] = 2
        d17_clicks.clear()
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d17), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d17, (5, 7))):
            res_d17_r = t_d17._step_board_explore(st_d17)
        self.assertEqual(res_d17_r, 'tapped')
        self.assertEqual(d17_clicks, ['WT_TILE_6_6'])
        # Even if a persisted `corpse` in `done` lacks `walkable` (legacy state), treat it as pass-through
        # so enemies/entities behind it (`(6,6)` / `(7,7)`) remain directly reachable across the corpse.
        g_d17[6][7] = 'corpse'
        g_d17[6][6] = 'enemy'
        g_d17[7][7] = 'entity'
        fm_d17['walkable'].discard((6, 7))
        fm_d17['tiles'].clear()
        fm_d17['attempts'].clear()
        st_d17['pending_target'] = None
        st_d17['prev_board'] = None
        st_d17['still_frames'] = 2
        d17_clicks.clear()
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d17), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d17, (5, 7))):
            res_d17_c = t_d17._step_board_explore(st_d17)
        self.assertEqual(res_d17_c, 'tapped')
        self.assertEqual(d17_clicks, ['WT_TILE_7_7'])

    def test_equip_confirmation_uses_fresh_slot_and_rejects_dropped_click(self):
        task = self._make_task()
        task._save_run_memory = mock.Mock()
        state = {'frontier_deaths': 1, 'want_nero_depth15': True, 'floors': {}}
        compare = _blank_frame(20)
        compare[142:214, 666:738] = wt._ur_icon('尼禄之盾', 72)
        with mock.patch.object(wt, 'ocr_text_lines', return_value=''):
            task._handle_equip_compare(state, compare)
            task._save_run_memory.assert_not_called()
            self.assertFalse(state.get('has_nero_shield'))
            first_btn = task.device.click.call_args[0][0]
            self.assertGreaterEqual(first_btn.button[1], 642)
            self.assertLessEqual(first_btn.button[3], 664)
            # First unchanged comparison retries once cleanly without saving premature state; second stops.
            self.assertIsNone(task._handle_equip_compare(state, compare))
            self.assertEqual(task.device.click.call_count, 2)
            self.assertIs(task._handle_equip_compare(state, compare), False)
            self.assertEqual(task.device.click.call_count, 2)
            task._confirm_equipment(state, _blank_frame(20))
            self.assertEqual(state['frontier_deaths'], 1)
            self.assertTrue(state['want_nero_depth15'])
            task._save_run_memory.assert_not_called()
            task._handle_equip_compare(state, compare)
            board = _blank_frame(20)
            board[183:210, 42:69] = wt._ur_icon('尼禄之盾', 27)
            task._confirm_equipment(state, board)
            task._save_run_memory.assert_called_once()
            self.assertTrue(state['has_nero_shield'])
            self.assertFalse(state['want_nero_depth15'])
            self.assertEqual(state['frontier_deaths'], 0)
            compare[142:214, 666:738] = wt._ur_icon('白熊戒指', 72)
            self.assertEqual(wt.evaluate_equip_comparison(compare)[:3], (False, '', '白熊戒指'))
            compare[142:214, 666:738] = wt._ur_icon('终稿之戒', 72)
            self.assertTrue(wt.evaluate_equip_comparison(compare)[0])

    def test_d7_ring_drop_reopens_vault_before_equipment_is_confirmed(self):
        task = self._make_task()
        task.device.image = _blank_frame(65)
        task._save_run_memory = mock.Mock()
        fm = wt_mod._new_floor_mem()
        state = dict(current_depth=7, deepest_depth=25, floors={7: fm}, frontier_deaths=0,
                     pending_target=(2, 6, 'explore_entity', (3, 6)), want_d7_boss=True,
                     last_player_pos=(3, 6), still_frames=2, stall=wt_mod.Timer(90).start(),
                     restored_floors={7}, combat=wt_mod._new_combat_ctx(), no_target_streak=0)
        hud = dict(depth=7, hp=600, max_hp=600, hp_ratio=1., atk=295, **{'def': 183},
                   soul=100, orbs=5, keys={'blood': 0})
        grid = [['wall'] * 8 for _ in range(8)]
        grid[3][6], grid[2][6], grid[1][6], grid[4][6] = 'player', 'entity', 'chest', 'portal_open'
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['拾取', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'text': '终稿之戒﹒UR'}), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (3, 6))), \
             mock.patch.object(wt_mod, 'evaluate_equip_comparison', return_value=(True, '蜂戒指', '之戒')):
            task._handle_floating_menu(state, {'rows': [(722, 208), (722, 252)]})
            self.assertTrue(state['d7_boss_defeated'])
            task._handle_equip_compare(state, task.device.image)
            self.assertEqual(task._step_board_explore(state), 'settling')
            self.assertFalse(state.get('has_draft_ring'))
            task.device.image[183:210, 200:227] = wt._ur_icon('终稿之戒', 27)
            for _ in range(4):
                if task._step_board_explore(state) == 'tapped':
                    break
        self.assertTrue(state['has_draft_ring'])
        self.assertFalse(state.get('d7_boss_done'))
        self.assertIn((2, 6), fm['walkable'])
        self.assertIn(state['pending_target'][:2], ((2, 6), (1, 6)))

    def test_ring_confirmation_requires_two_stable_slot_and_stat_changes(self):
        task = self._make_task()
        task._save_run_memory = mock.Mock()
        folder = Path(__file__).parent / 'fixtures' / 'resonance' / 'winter_tower'
        old, new = _blank_frame(), _blank_frame()
        # Last clean slot before the chest and first saved slot after it, paired with D7 log stats.
        old[177:215, 194:232] = wt.load_image(str(folder / 'ring_before_d7.png'))
        new[177:215, 194:232] = wt.load_image(str(folder / 'ring_after_d8.png'))
        stats = {'depth': 7, 'atk': 143, 'def': 93}
        after = {'depth': 7, 'atk': 137, 'def': 107}
        for board, hud, name, success in (
            (old, after, '草骑士戒指', False),
            (new, stats, '草骑士戒指', False),
            (new, dict(after, depth=8), '草骑士戒指', False),
            (new, after, '终稿之戒', False),
            (_blank_frame(), after, '草骑士戒指', False),
            (new, after, '草骑士戒指', True),
        ):
            pending = ('刀之戒指', name, old[:72, :72], (0.,) * 4)
            state = dict(frontier_deaths=1, ring_before=wt.ring_snapshot(old, stats), pending_equip=pending)
            self.assertIs(task._confirm_equipment(state, new, True, wt.ring_snapshot(new, after)), False)
            self.assertEqual(state['frontier_deaths'], 1)
            task._confirm_equipment(state, board, True, wt.ring_snapshot(board, hud))
            self.assertEqual(state['frontier_deaths'], int(not success))
            self.assertFalse(state.get('has_draft_ring'))
            self.assertNotIn('pending_equip', state)
        task._save_run_memory.assert_not_called()
        task.device.click.assert_not_called()

    def test_ring_multiscale_match_is_restricted_to_ring_slot(self):
        folder = Path(__file__).parent / 'fixtures' / 'resonance' / 'winter_tower'
        icon = wt.load_image(str(folder / 'ring_blade_drop.png'))
        board = _blank_frame()
        board[119:157, 36:74] = wt.load_image(str(folder / 'ring_before_d7.png'))
        self.assertEqual(wt.equipped_slot_scores(board, icon, '刀之戒指'), (0.,) * 4)
        board[177:215, 194:232] = board[119:157, 36:74]
        self.assertGreater(wt.equipped_slot_scores(board, icon, '刀之戒指')[3], 0.80)

    def test_equip_slot_scale_from_live_crops(self):
        folder = Path(__file__).parent / 'fixtures' / 'resonance' / 'winter_tower'
        icon = wt.load_image(str(folder / 'compare_saw.png'))
        board = _blank_frame()
        board[119:157, 36:74] = wt.load_image(str(folder / 'equipped_saw.png'))
        self.assertGreater(wt.equipped_slot_scores(board, icon)[0], 0.80)

    def test_candy_exchange_requires_same_row_and_single_persisted_submission(self):
        task = self._make_task()
        modal = {'right_btn_xy': (1070, 600)}
        img = _blank_frame(20)
        img[230:270, 950:1080] = (170, 50, 70)
        img[170:234, 395:459] = wt._ur_icon('尼禄之盾', 64)
        for text in ('之盾', '其他之盾 R', '尼禄之盾', '尼禄之盾 SR', 'UR★★★★★', '白熊戒指 UR'):
            with mock.patch.object(wt, 'ocr_text_lines', return_value=text):
                self.assertIsNone(wt.find_exchange_row(img))
        with mock.patch.object(wt, 'ocr_text_lines', return_value='尼禄之盾 UR'):
            for name in wt._UR_ICONS:
                img[170:234, 395:459] = wt._ur_icon(name, 64)
                self.assertEqual(wt.find_exchange_row(img) is not None, name == '尼禄之盾', name)
            img[170:234, 395:459] = wt._ur_icon('尼禄之盾', 64)
            img[360:400, 950:1080] = (170, 50, 70)
            img[300:364, 395:459] = wt._ur_icon('尼禄之盾', 64)
            self.assertIsNone(wt.find_exchange_row(img))
            img[360:400, 950:1080] = 20
            for saved in (False, True):
                state = {'current_depth': 15, 'restored_floors': {15}, 'floors': {}}
                task.device.click.reset_mock()
                with mock.patch.object(task, '_save_run_memory', return_value=saved):
                    for _ in range(2):
                        task._handle_candy_exchange(state, img, modal, '白鸦糖果兑换')
                names = [args[0].name for args, _ in task.device.click.call_args_list]
                self.assertEqual(names.count('WT_EXCHANGE_BUY'), int(saved))
                self.assertFalse(state.get('has_nero_shield'))
                self.assertFalse(state.get('nero_shield_done'))

    def test_candy_exchange_nero_fixture_and_scroll_offsets(self):
        from pathlib import Path
        fixture = Path(__file__).resolve().parent / 'fixtures' / 'resonance' / 'winter_tower' / 'candy_exchange_nero.png'
        img = wt.load_image(str(fixture))
        modal = wt.detect_generic_pink_modal(img)
        self.assertIsNotNone(modal)
        self.assertIn('糖果兑换', wt.read_modal_title(img, modal))
        self.assertEqual(wt.find_exchange_row(img), (1017, 439))

        for dy in (-130, 50):
            shifted = img.copy()
            vp = img[161:568, 443:1141]
            new_vp = np.full_like(vp, (28, 12, 20))
            h = vp.shape[0]
            if dy < 0:
                new_vp[:h + dy] = vp[-dy:]
            else:
                new_vp[dy:] = vp[:h - dy]
            shifted[161:568, 443:1141] = new_vp
            self.assertEqual(wt.find_exchange_row(shifted), (1017, 439 + dy), dy)

        gray = img.copy()
        gray[419:459, 945:1088] = (70, 70, 70)
        self.assertIsNone(wt.find_exchange_row(gray))

    def test_candy_exchange_scrolls_past_five_and_stops_at_bottom(self):
        task = self._make_task()
        modal = {'right_btn_xy': (1077, 597)}
        img = _blank_frame(20)

        # 6 misses followed by a hit on frame 7 must scroll cleanly without tripping click_record limits.
        state = {
            'current_depth': 15, 'restored_floors': {15}, 'floors': {},
            'want_nero_depth15': True, 'exchange_scrolls': 0, 'same_modal_clicks': 0,
        }
        seq = [None] * 6 + [(1017, 439)]
        with mock.patch.object(wt_mod, 'find_exchange_row', side_effect=seq), \
                mock.patch.object(task, '_save_run_memory', return_value=True):
            for _ in range(7):
                task._handle_candy_exchange(state, img, modal, '白鸦糖果兑换')
        self.assertEqual(task.device.swipe.call_count, 6)
        self.assertEqual(task.device.click_record_remove.call_count, 6)
        for args, _ in task.device.click_record_remove.call_args_list:
            self.assertEqual(args, ('WT_EXCHANGE_SCROLL',))
        self.assertEqual([args[0].name for args, _ in task.device.click.call_args_list], ['WT_EXCHANGE_BUY'])
        self.assertEqual(state['exchange_scrolls'], 0)
        self.assertTrue(state['nero_exchange_submitted'])

        # Bottom reached (`same_modal_clicks = 1` with no match) stops scrolling immediately and defers detour.
        task.device.swipe.reset_mock()
        task.device.click.reset_mock()
        task.device.click_record_remove.reset_mock()
        state2 = {
            'current_depth': 15, 'deepest_depth': 21, 'restored_floors': {15}, 'floors': {},
            'want_nero_depth15': True, 'exchange_scrolls': 6, 'same_modal_clicks': 1,
        }
        with mock.patch.object(wt_mod, 'find_exchange_row', return_value=None), \
                mock.patch.object(task, '_defer_gear_detour', wraps=task._defer_gear_detour) as defer_mock, \
                mock.patch.object(task, '_save_run_memory', return_value=True):
            task._handle_candy_exchange(state2, img, modal, '白鸦糖果兑换')
        task.device.swipe.assert_not_called()
        self.assertEqual([args[0].name for args, _ in task.device.click.call_args_list], ['WT_EXCHANGE_LEAVE'])
        defer_mock.assert_called_once_with(state2, 'want_nero_depth15')
        self.assertFalse(state2['want_nero_depth15'])
        self.assertEqual(state2['exchange_scrolls'], 0)

    def test_gear_detour_retry_requires_progress_and_resets_per_run(self):
        task = self._make_task()
        state = {'deepest_depth': 21, 'current_depth': 7, 'floors': {}, 'frontier_deaths': 0,
                 'want_d7_boss': True, 'free_train_checked': set(), 'stall': wt_mod.Timer(90).start()}
        task._record_tower_death(state)
        task._record_tower_death(state)
        self.assertFalse(state.get('d7_boss_done'))
        self.assertFalse(state['want_d7_boss'])
        self.assertEqual(state['frontier_deaths'], 0)
        self.assertEqual(state['detour_retry_depths'], {'want_d7_boss': 22})
        state['deepest_depth'] = 22
        task._defer_gear_detour(state, 'want_d7_boss')
        self.assertIsNone(state['detour_retry_depths']['want_d7_boss'])
        task._defer_gear_detour(state, 'want_nero_depth15')
        self.assertEqual(state['detour_retry_depths']['want_nero_depth15'], 23)
        state.update(nero_exchange_submitted=True, pending_equip=('a', 'b'), no_backtrack_depths={21})
        wt_mod._reset_run_state(state)
        self.assertFalse(state['detour_retry_depths'])
        self.assertFalse(state['detour_failed_goals'])
        self.assertFalse(state['no_backtrack_depths'])
        self.assertFalse(state['nero_exchange_submitted'])
        self.assertNotIn('pending_equip', state)

    def test_crimson_stairs_classification_dedup_and_backtrack(self):
        from pathlib import Path
        wt._BOARD_TEMPLATES = None
        tpls = wt.load_board_templates()
        fx_dir = Path(__file__).resolve().parent / 'fixtures' / 'resonance' / 'winter_tower'
        hud = {
            'depth': 22, 'hp': 630, 'max_hp': 630, 'hp_ratio': 1.0,
            'atk': 286, 'def': 175, 'soul': 3541, 'obs_soul': 1150, 'orbs': 0,
            'keys': {'bronze': 3, 'blood': 4, 'master': 5},
        }
        for name in ('crimson_d22_stairs.png', 'crimson_d25_stairs.png'):
            img = wt.load_image(str(fx_dir / name))
            grid, _ = wt.classify_board(img, templates=tpls)
            stairs = [(r, c) for r in range(8) for c in range(8) if grid[r][c] == 'stairs']
            self.assertEqual(stairs, [(7, 3)], f'{name}: unexpected stairs {stairs}')
            if name == 'crimson_d22_stairs.png':
                dup_grid = [row[:] for row in grid]
                dup_grid[4][4] = 'stairs'
                wt._dedup_stairs(dup_grid, img, tpls, True)
                self.assertEqual(dup_grid[7][3], 'stairs')
                self.assertNotEqual(dup_grid[4][4], 'stairs')

                bt_grid = [row[:] for row in grid]
                bt_grid[7][2] = 'floor'
                self.assertEqual(
                    wt.choose_next_board_target(
                        bt_grid, (6, 3), 22, 22, wt_mod._new_floor_mem(), hud, warp_target_depth=13,
                    ),
                    (7, 3, 'stairs_backtrack'),
                )

    def test_no_backtrack_floor_does_not_exhaust_detour_retry(self):
        import tempfile
        from pathlib import Path

        hud_base = {
            'hp': 750, 'max_hp': 750, 'hp_ratio': 1.0,
            'atk': 290, 'def': 190, 'soul': 4000, 'obs_soul': 1150, 'orbs': 3,
            'keys': {'bronze': 2, 'blood': 2, 'master': 2},
        }
        g_blocked = [['floor'] * 8 for _ in range(8)]
        g_blocked[4][4] = 'player'
        g_bf = [['floor'] * 8 for _ in range(8)]
        g_bf[4][4] = 'player'
        g_bf[4][5] = 'bonfire_lit'

        # Case A: route-blocked intermediate floors advance retry depth without burning retry budget.
        task = self._make_task()
        task.device.image = _blank_frame(72)
        task.device.click = lambda btn: None
        task._report_progress = lambda *a, **kw: None
        state = {
            'current_depth': 11, 'deepest_depth': 21, 'frontier_deaths': 0,
            'floors': {11: wt_mod._new_floor_mem(), 22: wt_mod._new_floor_mem(),
                       23: wt_mod._new_floor_mem(), 25: wt_mod._new_floor_mem()},
            'pending_target': None, 'last_player_pos': (4, 4), 'prev_board': None,
            'still_frames': 2, 'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
            'has_vorpal': True, 'vorpal_ur': False, 'forge_depth': 13,
            'want_forge_depth5': True, 'detour_retry_depths': {}, 'detour_failed_goals': set(),
            'no_backtrack_depths': set(), 'npc_pos': {13: (0, 3)},
        }
        for depth, deepest, expect_retry in ((11, 21, 22), (22, 22, 23), (23, 23, 24)):
            state.update(current_depth=depth, deepest_depth=deepest, pending_target=None,
                         prev_board=None, still_frames=2, no_target_streak=0)
            if depth in (22, 23):
                state['want_forge_depth5'] = True
            with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_base, depth=depth)), \
                 mock.patch.object(wt_mod, 'classify_board', return_value=(g_blocked, (4, 4))):
                task._step_board_explore(state)
            self.assertFalse(state['want_forge_depth5'])
            self.assertIn(depth, state['no_backtrack_depths'])
            self.assertEqual(state['detour_retry_depths']['want_forge_depth5'], expect_retry)
            self.assertNotIn('want_forge_depth5', state['detour_failed_goals'])

        state.update(current_depth=25, deepest_depth=25, pending_target=None,
                     prev_board=None, still_frames=2, no_target_streak=0)
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_base, depth=25)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_bf, (4, 4))):
            res = task._step_board_explore(state)
        self.assertEqual(res, 'tapped')
        self.assertTrue(state['want_forge_depth5'])
        task._defer_gear_detour(state, 'want_forge_depth5')
        self.assertEqual(state['detour_retry_depths']['want_forge_depth5'], 26)
        self.assertIn('want_forge_depth5', state['detour_failed_goals'])
        task._defer_gear_detour(state, 'want_forge_depth5')
        self.assertIsNone(state['detour_retry_depths']['want_forge_depth5'])

        # Case B: 1 real destination failure followed by no-backtrack floors still retries at Depth 25.
        state_b = {
            'current_depth': 21, 'deepest_depth': 21, 'frontier_deaths': 0,
            'floors': {25: wt_mod._new_floor_mem()}, 'detour_retry_depths': {},
            'detour_failed_goals': set(), 'no_backtrack_depths': set(),
            'want_nero_depth15': True,
        }
        task._defer_gear_detour(state_b, 'want_nero_depth15')
        self.assertEqual(state_b['detour_retry_depths']['want_nero_depth15'], 22)
        self.assertIn('want_nero_depth15', state_b['detour_failed_goals'])
        for d in (22, 23):
            state_b.update(current_depth=d, deepest_depth=d, want_nero_depth15=True)
            task._defer_gear_detour(state_b, 'want_nero_depth15', consume_retry=False)
            self.assertEqual(state_b['detour_retry_depths']['want_nero_depth15'], d + 1)
        state_b.update(current_depth=25, deepest_depth=25, pending_target=None,
                       prev_board=None, still_frames=2, no_target_streak=0,
                       stall=wt_mod.Timer(90).start(), combat=wt_mod._new_combat_ctx(),
                       was_in_combat=False, last_player_pos=(4, 4),
                       has_nero_shield=False, nero_shield_done=False, npc_pos={15: (0, 3)})
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_base, depth=25)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_bf, (4, 4))):
            res_b = task._step_board_explore(state_b)
        self.assertEqual(res_b, 'tapped')
        self.assertTrue(state_b['want_nero_depth15'])
        task._defer_gear_detour(state_b, 'want_nero_depth15')
        self.assertIsNone(state_b['detour_retry_depths']['want_nero_depth15'])
        task._defer_gear_detour(state_b, 'want_nero_depth15', consume_retry=False)
        self.assertIsNone(state_b['detour_retry_depths']['want_nero_depth15'])

        # Persistence round-trip + legacy fallback (no detour_failed_goals key).
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            g_save = [['floor'] * 8 for _ in range(8)]
            g_save[0][0] = 'stairs'
            g_save[0][7] = 'portal_open'
            g_save[7][0] = 'wall'
            g_save[7][1] = 'wall'
            g_save[7][2] = 'wall'
            g_save[7][3] = 'wall'
            t_save = self._make_task()
            t_save.config.config_name = 'wt_detour_failed_test'
            fm16 = wt_mod._new_floor_mem()
            fm16['layout'] = wt_mod.floor_layout_fingerprint(g_save)
            fm16['done'].add((2, 2))
            st_save = {
                'current_depth': 16, 'deepest_depth': 22, 'floors': {16: fm16},
                'last_hud': {'max_hp': 660, 'atk': 226, 'def': 162},
                'detour_retry_depths': {'want_nero_depth15': 23, 'want_d7_boss': None},
                'detour_failed_goals': {'want_nero_depth15', 'want_d7_boss'},
            }
            with mock.patch.object(wt_mod, 'WINTER_TOWER_STATE_DIR', tmp_path):
                t_save._save_run_memory(st_save)
                t_load = self._make_task()
                t_load.config.config_name = 'wt_detour_failed_test'
                st_load = {'current_depth': 16, 'deepest_depth': 16, 'floors': {}}
                self.assertTrue(t_load._try_restore_floor_memory(st_load, 16, g_save, st_save['last_hud']))
                self.assertEqual(st_load['detour_failed_goals'], {'want_nero_depth15', 'want_d7_boss'})

                legacy_mem = dict(st_save['persisted_mem'])
                legacy_mem['flags'] = dict(legacy_mem['flags'])
                legacy_mem['flags'].pop('detour_failed_goals', None)
                wt_mod.save_winter_tower_memory('wt_detour_failed_test', legacy_mem, state_dir=tmp_path)
                st_legacy = {'current_depth': 16, 'deepest_depth': 16, 'floors': {}}
                self.assertTrue(t_load._try_restore_floor_memory(st_legacy, 16, g_save, st_save['last_hud']))
                self.assertEqual(st_legacy['detour_failed_goals'], {'want_d7_boss'})

    def test_bonfire_warp_ocr_bounds_and_depth28_no_reopen(self):
        # Real OCR menus from 2026-12-27_TEST.txt
        menu1 = [
            '传送至深度1蕊', '传送至深度3', '传送至深度S', '传送至深度8s',
            '传送至深度11', '传送至深度1', '传送至深度18', '传送至深度20', '离开',
        ]
        self.assertEqual(
            [d for _, d in wt._infer_bonfire_depths(menu1)],
            [1, 3, 5, 8, 11, 15, 18, 20],
        )
        hud25 = {'hp': 720, 'max_hp': 720, 'hp_ratio': 1.0, 'atk': 262, 'def': 184, 'soul': 4612, 'keys': {}}
        self.assertEqual(
            wt.decide_floating_menu_action(menu1, {}, hud25, depth=25, deepest_depth=25),
            ('leave', 8),
        )

        menu2 = [
            '传送至深度1', '传送至深度3', '传送至深度S', '传送至深度8',
            '传送至深度11蕊', '传送至深度1S', '传送至深度13', '传送至深度2S', '离开',
        ]
        self.assertEqual(
            [d for _, d in wt._infer_bonfire_depths(menu2)],
            [1, 3, 5, 8, 11, 15, 18, 25],
        )
        self.assertEqual(
            wt.decide_floating_menu_action(menu2, {}, hud25, depth=20, deepest_depth=25),
            ('click', 7),
        )

        menu3 = [
            '传送至深度1恳', '传送至深度3', '传送至深度S', '传送至深度8',
            '传送至深度1蕊', '传送至深度1S象', '传送至深度18', '传送至深度20', '传送至深度2S', '离开',
        ]
        self.assertEqual(
            [d for _, d in wt._infer_bonfire_depths(menu3)],
            [1, 3, 5, 8, 11, 15, 18, 20, 25],
        )
        self.assertEqual(wt._parse_warp_depth('传送至深度86'), 8)

        # Depth 28 should not reopen an already-lit bonfire when warp_target_depth is None
        g28 = [['floor'] * 8 for _ in range(8)]
        g28[6][3] = 'player'
        g28[7][3] = 'bonfire_lit'
        g28[3][3] = 'boss'
        hud28 = dict(hud25, depth=28)
        target28 = wt.choose_next_board_target(g28, (6, 3), 28, 28, wt_mod._new_floor_mem(), hud28, warp_target_depth=None)
        self.assertTrue(target28 is None or target28[2] != 'bonfire_warp')

        # Lighting a bonfire with no active warp target updates cached tile kind and marks it done
        # so update_floor_tiles does not wipe `done` when the bonfire transitions unlit -> lit.
        task = self._make_task()
        task.device.image = _blank_frame(20)
        fm = wt_mod._new_floor_mem()
        fm['tiles'][(7, 3)] = 'bonfire_unlit'
        st = {
            'current_depth': 28, 'deepest_depth': 28, 'frontier_deaths': 0, 'floors': {28: fm},
            'last_hud': hud28, 'pending_target': (7, 3, 'bonfire_light', (6, 3)),
            'free_train_checked': set(), 'stall': wt_mod.Timer(90).start(),
        }
        menu_light = {'rows': [(733, 630), (733, 670)], 'panel_box': (650, 590, 820, 690)}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['点燃', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'name': '篝火', 'text': '篝火'}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud28):
            task._handle_floating_menu(st, menu_light)
        self.assertEqual(fm['tiles'][(7, 3)], 'bonfire_lit')
        self.assertIn((7, 3), fm['done'])
        self.assertTrue(wt.update_floor_tiles(fm, g28, (6, 3)))
        self.assertIn((7, 3), fm['done'])
        target5 = wt.choose_next_board_target(g28, (6, 3), 5, 5, fm, hud28, warp_target_depth=None)
        self.assertTrue(target5 is None or target5[2] != 'bonfire_warp')

    def test_detour_bonfire_stay_blood_corridor_and_ocr_garbles(self):
        hud = {
            'depth': 15, 'hp': 660, 'max_hp': 660, 'hp_ratio': 1.0,
            'atk': 261, 'def': 189, 'soul': 4085, 'obs_soul': 1045, 'orbs': 3,
            'keys': {'bronze': 2, 'blood': 2, 'master': 2},
        }
        # 1. Never warp away from active detour destination when stepping onto a lit bonfire.
        m15 = [
            '传送至深度1基', '传送至深度S', '传送至深度8', '传送至深度11',
            '传送至深度13', '传送至深度18', '传送至深度20', '离开',
        ]
        self.assertEqual(
            wt.decide_floating_menu_action(m15, {}, hud, depth=15, deepest_depth=21, warp_target_depth=15),
            ('leave', 7),
        )

        # 2. Bonfire OCR prefix garbles (`砖送至深度1S`, `送至深度1`).
        m20 = [
            '传送至深度1', '传送至深度S', '传送至深度8&', '传送至深度11蕊',
            '传送至深度13', '砖送至深度1S', '传送至深度18', '离开',
        ]
        self.assertEqual([d for _, d in wt._infer_bonfire_depths(m20)], [1, 5, 8, 11, 13, 15, 18])
        self.assertEqual(
            wt.decide_floating_menu_action(m20, {}, hud, depth=20, deepest_depth=21, warp_target_depth=15),
            ('click', 5),
        )
        self.assertEqual(wt._parse_warp_depth('送至深度1'), 1)

        # 3. Investigated bloodstain (`有字的血痕`) classified as `'entity'` becomes walkable+done on Depth 7 (4, 6).
        task = self._make_task()
        task.device.image = _blank_frame(20)
        fm7 = wt_mod._new_floor_mem()
        st7 = {
            'current_depth': 7, 'deepest_depth': 21, 'frontier_deaths': 0,
            'floors': {7: fm7}, 'last_hud': dict(hud, depth=7),
            'pending_target': (4, 6, 'explore_entity', (5, 6)),
            'free_train_checked': set(), 'stall': wt_mod.Timer(90).start(),
            'want_d7_boss': True, 'd7_vault_unlocked': True,
        }
        menu_inv = {'rows': [(717, 383), (717, 423)], 'panel_box': (650, 340, 820, 440)}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['调查', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'name': '育字的血痕', 'text': '石面上留着几行细小小的血字'}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud, depth=7)):
            task._handle_floating_menu(st7, menu_inv)
        self.assertEqual(st7['inspect_after_menu'], (7, (4, 6), 'blood'))

        g7 = [['wall'] * 8 for _ in range(8)]
        g7[5][6] = 'player'
        g7[4][6] = 'entity'
        g7[3][6] = 'door'
        g7[2][6] = 'boss'
        task.device.image = _blank_frame(72)
        st7.update(pending_target=None, prev_board=None, still_frames=2, no_target_streak=0,
                   last_player_pos=(5, 6), combat=wt_mod._new_combat_ctx(), was_in_combat=False)
        clicks = []
        task.device.click = lambda btn: clicks.append(btn.name)
        task._report_progress = lambda *a, **kw: None
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud, depth=7)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g7, (5, 6))):
            res = task._step_board_explore(st7)
        self.assertEqual(res, 'tapped')
        self.assertTrue(st7['want_d7_boss'])
        self.assertIn((4, 6), fm7['walkable'])
        self.assertIn((4, 6), fm7['done'])
        self.assertNotIn((4, 6), fm7['skipped'])
        self.assertEqual(clicks, ['WT_TILE_3_6'])

        # 4. Bonfire `'卢燃'` OCR + White Crow `'白鸦糖'` fade-in title.
        fm11 = wt_mod._new_floor_mem()
        fm11['tiles'][(7, 3)] = 'bonfire_unlit'
        st11 = {
            'current_depth': 11, 'deepest_depth': 11, 'frontier_deaths': 0,
            'floors': {11: fm11}, 'last_hud': dict(hud, depth=11),
            'pending_target': (7, 3, 'bonfire_light', (6, 3)),
            'free_train_checked': set(), 'stall': wt_mod.Timer(90).start(),
        }
        menu_lr = {'rows': [(733, 630), (733, 670)], 'panel_box': (650, 590, 820, 690)}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['卢燃', '高开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'name': '篝火', 'text': '篝火'}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud, depth=11)):
            task._handle_floating_menu(st11, menu_lr)
        self.assertEqual(fm11['tiles'][(7, 3)], 'bonfire_lit')
        self.assertIn((7, 3), fm11['done'])

        st15 = {
            'current_depth': 15, 'restored_floors': {15}, 'exchange_scrolls': 0,
            'nero_exchange_submitted': False, 'has_nero_shield': False,
        }
        ex_modal = {'right_btn_xy': (1080, 596)}
        with mock.patch.object(wt_mod, 'find_exchange_row', return_value=(1017, 379)) as find_mock, \
             mock.patch.object(task, '_save_run_memory', return_value=True):
            task._handle_candy_exchange(st15, _blank_frame(20), ex_modal, '白鸦糖')
        find_mock.assert_called_once()
        self.assertTrue(st15['nero_exchange_submitted'])

    def test_revisited_blood_entity_walkable_and_depth11_forge_fallback(self):
        # 1. Revisited `育字的血痕` / `又是这里啊` on Depth 7 (4, 6) classified as `entity` with is_blood_tile=True
        #    must become both `done` and `walkable` so Grimm walks through to (3, 6) instead of deferring Lord.
        task = self._make_task()
        task.device.image = _blank_frame(72)
        clicks = []
        task.device.click = lambda btn: clicks.append(btn.name)
        task._report_progress = lambda *a, **kw: None
        hud7 = {
            'depth': 7, 'hp': 686, 'max_hp': 690, 'hp_ratio': 0.99,
            'atk': 338, 'def': 214, 'soul': 6012, 'obs_soul': 837, 'orbs': 3,
            'keys': {'bronze': 2, 'blood': 2, 'master': 2},
        }
        g7 = [['wall'] * 8 for _ in range(8)]
        g7[5][6] = 'player'
        g7[4][6] = 'entity'
        g7[3][6] = 'door'
        g7[2][6] = 'boss'
        fm7 = wt_mod._new_floor_mem()
        st7 = {
            'current_depth': 7, 'deepest_depth': 26, 'frontier_deaths': 0,
            'floors': {7: fm7}, 'pending_target': (4, 6, 'explore_entity', (5, 6)),
            'last_player_pos': (5, 6), 'prev_board': None, 'still_frames': 2,
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
            'want_d7_boss': True, 'd7_vault_unlocked': True,
        }
        enc_revisit = {'name': '育字的血痕', 'text': '育字的血痕 又是这里啊', 'is_enemy': False, 'is_depleted': False}
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud7), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g7, (5, 6))), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value=enc_revisit), \
             mock.patch.object(wt_mod, 'is_blood_tile', return_value=True):
            res = task._step_board_explore(st7)
        self.assertEqual(res, 'tapped')
        self.assertTrue(st7['want_d7_boss'])
        self.assertIn((4, 6), fm7['done'])
        self.assertIn((4, 6), fm7['walkable'])
        self.assertEqual(clicks, ['WT_TILE_3_6'])

        # 2. Depth 5 -> Depth 13 -> Depth 11 White Bear forge fallback when 11 is in npc_pos.
        g_empty = [['floor'] * 8 for _ in range(8)]
        g_empty[6][3] = 'player'
        g_empty[3][3] = 'bonfire_lit'
        st_f = {
            'current_depth': 5, 'deepest_depth': 25, 'frontier_deaths': 0,
            'has_vorpal': True, 'vorpal_ur': False, 'want_forge_depth5': True,
            'npc_pos': {5: (6, 3), 11: (3, 1), 13: (3, 3)},
            'floors': {}, 'pending_target': None, 'last_player_pos': (6, 3),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
        }
        for d in (5, 13, 11):
            fm_d = wt_mod._new_floor_mem()
            fm_d['tiles'] = {(r, c): g_empty[r][c] for r in range(8) for c in range(8) if (r, c) != (6, 3)}
            fm_d['done'].add((3, 3))
            st_f['floors'][d] = fm_d
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud7, depth=5)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_empty, (6, 3))):
            task._step_board_explore(st_f)
        self.assertTrue(st_f['forge_depth5_missing'])
        self.assertEqual(st_f['forge_depth'], 13)
        self.assertTrue(st_f['want_forge_depth5'])

        st_f.update(current_depth=13, pending_target=None, prev_board=None, still_frames=2)
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud7, depth=13)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_empty, (6, 3))):
            task._step_board_explore(st_f)
        self.assertEqual(st_f['forge_depth'], 11)
        self.assertTrue(st_f['want_forge_depth5'])
        self.assertFalse(st_f.get('forge_missing'))

        st_f.update(current_depth=11, pending_target=None, prev_board=None, still_frames=2)
        g_11 = [row[:] for row in g_empty]
        g_11[3][1] = 'floor'
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud7, depth=11)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_11, (6, 3))):
            task._step_board_explore(st_f)
        self.assertTrue(st_f['forge_depth11_missing'])
        self.assertFalse(st_f['want_forge_depth5'])
        self.assertTrue(st_f['forge_missing'])

    def test_vorpal_flag_persistence_nero_shield_and_depth7_ur_ring_detours(self):
        """Verify persisted has_vorpal + Depth 5/13 forge, Depth 21->15 Nero Shield candy filter, and Depth 21->7 UR ring boss."""
        import tempfile
        from pathlib import Path

        # 1. Run-level flag persistence (`has_vorpal`, `forge_depth`, `nero_shield_done`, `d7_boss_done`, `npc_pos`)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            g_save = [['floor'] * 8 for _ in range(8)]
            g_save[0][0] = 'stairs'
            g_save[0][7] = 'portal_open'
            g_save[7][0] = 'wall'
            g_save[7][1] = 'wall'
            g_save[7][2] = 'wall'
            g_save[7][3] = 'wall'
            t_save = self._make_task()
            t_save.config.config_name = 'wt_flags_test'
            fm16 = wt_mod._new_floor_mem()
            fm16['layout'] = wt_mod.floor_layout_fingerprint(g_save)
            fm16['done'].add((2, 2))
            st_save = {
                'current_depth': 16, 'deepest_depth': 16, 'floors': {16: fm16},
                'last_hud': {'max_hp': 660, 'atk': 226, 'def': 162},
                'has_vorpal': True, 'vorpal_ur': False, 'forge_depth': 13,
                'forge_depth5_missing': True, 'has_nero_shield': False,
                'nero_shield_done': False, 'd7_boss_done': False,
                'd7_boss_defeated': True, 'has_draft_ring': True,
                'nero_exchange_submitted': True,
                'detour_retry_depths': {'want_nero_depth15': 23, 'want_d7_boss': None},
                'npc_pos': {1: (1, 5), 13: (4, 2), 15: (0, 3)},
            }
            with mock.patch.object(wt_mod, 'WINTER_TOWER_STATE_DIR', tmp_path):
                t_save._save_run_memory(st_save)
                t_load = self._make_task()
                t_load.config.config_name = 'wt_flags_test'
                st_load = {'current_depth': 16, 'deepest_depth': 16, 'floors': {}, 'npc_pos': {1: (1, 5)}}
                ok = t_load._try_restore_floor_memory(st_load, 16, g_save, {'max_hp': 660, 'atk': 226, 'def': 162})
            self.assertTrue(ok)
            self.assertTrue(st_load['has_vorpal'])
            self.assertFalse(st_load.get('vorpal_ur', False))
            self.assertEqual(st_load['forge_depth'], 13)
            self.assertTrue(st_load['forge_depth5_missing'])
            self.assertTrue(st_load['nero_exchange_submitted'])
            self.assertTrue(st_load['d7_boss_defeated'])
            self.assertTrue(st_load['has_draft_ring'])
            self.assertFalse(st_load.get('d7_boss_done'))
            self.assertEqual(st_load['detour_retry_depths'], st_save['detour_retry_depths'])
            self.assertEqual(st_load['npc_pos'][13], (4, 2))
            self.assertEqual(st_load['npc_pos'][15], (0, 3))
            self.assertEqual(t_load._forge_target_depth(st_load), 13)

        # 2. Candy exchange (`find_exchange_row`) skips `白熊戒指 UR` & junk items and ONLY selects `尼禄之盾`
        ex_img = _blank_frame(20)
        ex_img[230:270, 950:1080] = (170, 50, 70)   # Row 0 crimson button (白熊戒指 UR -> MUST skip!)
        ex_img[360:400, 950:1080] = (170, 50, 70)   # Row 1 crimson button (尼禄之盾 UR -> pick!)
        ex_img[170:234, 395:459] = wt._ur_icon('白熊戒指', 64)
        ex_img[300:364, 395:459] = wt._ur_icon('尼禄之盾', 64)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['白熊戒指 UR★★★★★', '尼禄之盾 UR★★★★★']):
            self.assertEqual(wt.find_exchange_row(ex_img), (1017, 379))
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['R★★ 攻击+4防御+8', 'UR★★★★★']):
            self.assertIsNone(wt.find_exchange_row(ex_img))
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['白熊戒指 UR★★★★★', '银短铳']):
            self.assertIsNone(wt.find_exchange_row(ex_img))
        # Equip comparison also rejects `白熊戒指` as new gear, while upgrading `白熊戒指` -> `终稿之戒` / `终焉之戒` UR.
        eq_img = _blank_frame(30)
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['戒指 SSR', '戒指 UR', '黑山羊戒指', '白熊戒指']):
            self.assertFalse(wt.evaluate_equip_comparison(eq_img)[0])
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['戒指 UR', '戒指 UR', '白熊戒指', '终稿之戒']):
            self.assertTrue(wt.evaluate_equip_comparison(eq_img)[0])
        with mock.patch.object(wt, 'ocr_text_lines', side_effect=['戒指 UR', '戒指 UR', '终稿之戒', '黑山羊戒指']):
            self.assertFalse(wt.evaluate_equip_comparison(eq_img)[0])

        # 3. Depth 21 triggers Depth 15 Nero Shield detour first, then Depth 7 `剧作家·洛德` detour once Nero is done
        g_d21 = [['floor'] * 8 for _ in range(8)]
        g_d21[7][3] = 'stairs'
        g_d21[6][3] = 'player'
        g_d21[0][3] = 'portal_open'
        t_d21 = self._make_task()
        t_d21.device.image = _blank_frame(72)
        clicks_21 = []
        t_d21.device.click = lambda btn: clicks_21.append(btn.name)
        t_d21._report_progress = lambda *a, **kw: None
        fm_d21 = wt_mod._new_floor_mem()
        st_d21 = {
            'current_depth': 21, 'deepest_depth': 21, 'frontier_deaths': 0,
            'floors': {21: fm_d21}, 'pending_target': None, 'last_player_pos': (6, 3),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
            'has_vorpal': False, 'vorpal_ur': False, 'has_nero_shield': False,
            'nero_shield_done': False, 'd7_boss_done': False, 'npc_pos': {15: (0, 3)},
        }
        hud_d21 = {
            'depth': 21, 'hp': 750, 'max_hp': 750, 'hp_ratio': 1.0,
            'atk': 263, 'def': 186, 'soul': 2400, 'obs_soul': 1150, 'orbs': 3,
            'keys': {'bronze': 2, 'blood': 2, 'master': 1},
        }
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d21), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d21, (6, 3))):
            res_n = t_d21._step_board_explore(st_d21)
        self.assertEqual(res_n, 'tapped')
        self.assertTrue(st_d21['want_nero_depth15'])
        self.assertEqual(t_d21._active_warp_target(st_d21), 15)
        self.assertEqual(clicks_21, ['WT_TILE_7_3'])  # stairs_backtrack down to Depth 20 bonfire

        # When all optional trips are deferred, this floor must not select the stairs again.
        import copy
        blocked = copy.deepcopy(st_d21)
        blocked.update(want_nero_depth15=False, pending_target=None, prev_board=None, still_frames=2,
                       has_vorpal=True, detour_retry_depths={'want_nero_depth15': 22,
                                                          'want_d7_boss': None, 'want_forge_depth5': 22})
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_d21, soul=4000)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d21, (6, 3))):
            t_d21._step_board_explore(blocked)
            self.assertIsNone(t_d21._active_warp_target(blocked))
            blocked.update(deepest_depth=22, pending_target=None, prev_board=None, still_frames=2)
            t_d21._step_board_explore(blocked)
            self.assertTrue(blocked['want_forge_depth5'])
            self.assertFalse(blocked.get('want_nero_depth15'))

        # Once Nero Shield is done, Depth 21 triggers Depth 7 `剧作家·洛德` detour (routing via Depth 8 bonfire -> Depth 7 stairs)
        st_d21['want_nero_depth15'] = False
        st_d21['nero_shield_done'] = True
        st_d21['pending_target'] = None
        st_d21['prev_board'] = None
        st_d21['still_frames'] = 2
        fm_d21['taps'].clear()
        clicks_21.clear()
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d21), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d21, (6, 3))):
            res_d7 = t_d21._step_board_explore(st_d21)
        self.assertEqual(res_d7, 'tapped')
        self.assertTrue(st_d21['want_d7_boss'])
        self.assertEqual(t_d21._active_warp_target(st_d21), 8)  # Depth > 8 -> warp to Depth 8 bonfire first!
        st_d21['current_depth'] = 8
        self.assertEqual(t_d21._active_warp_target(st_d21), 7)  # On Depth 8 -> step down 1 stair to Depth 7!
        # On Depth 8 with both bonfire and stairs, `warp_target_depth=7` (depth-1) must pick stairs over bonfire.
        g_d8 = [['floor'] * 8 for _ in range(8)]
        g_d8[4][4] = 'player'
        g_d8[4][5] = 'bonfire_lit'
        g_d8[6][4] = 'stairs'
        self.assertEqual(
            wt.choose_next_board_target(g_d8, (4, 4), 8, 21, wt_mod._new_floor_mem(), hud_d21, warp_target_depth=7),
            (6, 4, 'stairs_backtrack'),
        )

        # 4. Depth 7 vault `(3,6)` & `剧作家·洛德` `(2,6)` stay skipped at deepest=7, but UNLOCK at deepest>=21 with endgame stats
        g_d7v = [['floor'] * 8 for _ in range(8)]
        for r in range(4):
            g_d7v[r][4] = 'wall'
        g_d7v[4][6] = 'player'
        g_d7v[3][5] = 'wall'
        g_d7v[3][6] = 'door'
        g_d7v[3][7] = 'wall'
        g_d7v[2][6] = 'boss'
        g_d7v[1][5] = 'chest'
        g_d7v[1][6] = 'chest'
        g_d7v[1][7] = 'book'
        g_d7v[6][6] = 'portal_open'
        enc_lord = {'name': '剧作家·洛德', 'text': '剧作家·洛德 再演 生命23000 攻击160 防御60', 'hp': 23000, 'atk': 160, 'def': 60, 'is_enemy': True}
        hud_early = {'depth': 7, 'hp': 420, 'max_hp': 420, 'hp_ratio': 1.0, 'atk': 136, 'def': 113, 'soul': 500, 'orbs': 3}
        hud_late = {'depth': 7, 'hp': 750, 'max_hp': 750, 'hp_ratio': 1.0, 'atk': 273, 'def': 199, 'soul': 2400, 'orbs': 4, 'bag_stock': 8, 'keys': {'blood': 2}}
        self.assertTrue(wt.is_deferred_endgame_boss(enc_lord, hud_early, 7, deepest_depth=7))
        self.assertFalse(wt.is_deferred_endgame_boss(enc_lord, hud_late, 7, deepest_depth=21))
        self.assertEqual(
            wt.choose_next_board_target(g_d7v, (4, 6), 7, 7, wt_mod._new_floor_mem(), hud_early),
            (6, 6, 'portal_advance'),
        )
        self.assertEqual(
            wt.choose_next_board_target(g_d7v, (4, 6), 7, 21, wt_mod._new_floor_mem(), hud_late, warp_target_depth=7),
            (3, 6, 'explore_entity'),
        )
        self.assertEqual(
            wt.decide_floating_menu_action(['战斗', '离开'], enc_lord, hud_late, 7, 21, allow_risky=True),
            ('click', 0),
        )
        # Once Depth 7 vault is cleared (only portal remains), `want_d7_boss` completes and climbs via portal_climb!
        g_d7v[3][6] = 'door_open'
        g_d7v[2][6] = 'floor'
        g_d7v[1][5] = 'floor'
        g_d7v[1][6] = 'floor'
        g_d7v[1][7] = 'floor'
        fm_d7c = wt_mod._new_floor_mem()
        st_d7c = {
            'current_depth': 7, 'deepest_depth': 21, 'frontier_deaths': 0,
            'floors': {7: fm_d7c}, 'pending_target': None, 'last_player_pos': (4, 6),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
            'want_d7_boss': True, 'd7_boss_done': False, 'd7_vault_unlocked': True,
        }
        clicks_21.clear()
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_late), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d7v, (4, 6))):
            res_done = t_d21._step_board_explore(st_d7c)
        self.assertEqual(res_done, 'tapped')
        self.assertFalse(st_d7c['want_d7_boss'])
        self.assertTrue(st_d7c['d7_boss_done'])
        self.assertEqual(clicks_21, ['WT_TILE_6_6'])

        # 5. Depth 15 White Crow routing works even when `(0, 3)` classifies as non-`npc` sprite (e.g. `pickup`/`corpse`),
        #    `_reset_bonfires_for_detour` clears persisted `'B'` layout bonfires from `done`, and Depth 16 never taps
        #    empty entrance floor `(7, 6)` as `bonfire_warp_underfoot`.
        g_d15 = [['floor'] * 8 for _ in range(8)]
        g_d15[6][6] = 'player'
        g_d15[0][3] = 'pickup'  # White Crow classified as bright sprite
        g_d15[0][1] = 'portal_open'
        fm_d15 = wt_mod._new_floor_mem()
        fm_d15['layout'] = '.P#.###.#.......#D###D###.#.#...#.#.###.#...#...##..#.B##...#..S'
        fm_d15['done'].update({(0, 3), (6, 6)})
        st_d15 = {
            'current_depth': 15, 'deepest_depth': 26, 'frontier_deaths': 0,
            'floors': {15: fm_d15}, 'pending_target': None, 'last_player_pos': (6, 6),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
            'want_nero_depth15': True, 'nero_shield_done': False, 'npc_pos': {15: (0, 3)},
        }
        t_d21._reset_bonfires_for_detour(st_d15)
        self.assertNotIn((6, 6), fm_d15['done'])
        clicks_21.clear()
        hud_d15 = dict(hud_late, depth=15)
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud_d15), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d15, (6, 6))):
            res_crow = t_d21._step_board_explore(st_d15)
        self.assertEqual(res_crow, 'tapped')
        self.assertTrue(st_d15['want_nero_depth15'])
        self.assertFalse(st_d15['nero_shield_done'])
        # After Nero Shield finishes on Depth 15 while standing on bonfire `(6, 6)`, prefer `bonfire_warp_underfoot` over portal `(0, 1)`.
        self.assertEqual(
            wt.choose_next_board_target(g_d15, (6, 6), 15, 26, fm_d15, hud_d15),
            (6, 6, 'bonfire_warp_underfoot'),
        )
        # On Depth 16 (no bonfire in layout), never tap entrance `(7, 6)` as `bonfire_warp_underfoot`.
        g_d16 = [['wall'] * 8 for _ in range(8)]
        g_d16[7][6] = 'player'
        g_d16[7][7] = 'stairs'
        fm_d16 = wt_mod._new_floor_mem()
        fm_d16['layout'] = '.SP##.#....#..#....##.#..D....#....#..#.F..#D#.......#D#.......S'
        self.assertIsNone(wt.choose_next_board_target(g_d16, (7, 6), 16, 26, fm_d16, dict(hud_late, depth=16)))

        # 6. Cross-floor floating menu (HUD depth=8 != state current_depth=15 after bonfire warp) must dismiss
        #    via `离开` instead of silently returning 0.8 until menu_tries stalls.
        t_xf = self._make_task()
        t_xf.device.image = _blank_frame(72)
        xf_clicks = []
        t_xf.device.click = lambda btn: xf_clicks.append(btn.name)
        st_xf = {'current_depth': 15, 'deepest_depth': 26, 'floors': {}, 'pending_target': (6, 6, 'bonfire_warp_underfoot', (6, 6))}
        menu_xf = {'x1': 500, 'y1': 200, 'x2': 720, 'y2': 660, 'rows': [(610, 240), (610, 280), (610, 620)]}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['传送至深度1', '传送至深度15', '高开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_late, depth=8)):
            wait_xf = t_xf._handle_floating_menu(st_xf, menu_xf)
        self.assertEqual(wait_xf, 0.8)
        self.assertEqual(xf_clicks, ['WT_MENU_ROW_2'])
        self.assertIsNone(st_xf['pending_target'])

        # 7. Combat detection during enemy opening / 20-hit attack (`buttons hidden`, only outer pink frame + `[!]` visible)
        anim_hide = _blank_frame(25)
        anim_hide[35:60, 72:145] = (70, 68, 72)           # un-dimmed HUD
        anim_hide[86:89, 1015:1245] = (180, 70, 110)      # right-panel top pink border
        anim_hide[691:694, 1015:1245] = (180, 70, 110)    # right-panel bottom pink border
        anim_hide[105:133, 1216:1246] = (180, 70, 110)    # `[!]` badge border
        anim_hide[112:126, 1228:1234] = (230, 230, 230)   # `[!]` white exclamation mark
        self.assertEqual(wt.combat_state(anim_hide), 'animating')
        # Adding the board's mid-panel pink divider (`y=375`) turns it back into non-combat board state.
        board_like = anim_hide.copy()
        board_like[375:378, 1015:1245] = (180, 70, 110)
        self.assertIsNone(wt.combat_state(board_like))
        # Dimming the HUD (modal open over combat) also returns None.
        dimmed = anim_hide.copy()
        dimmed[35:60, 72:145] = (25, 25, 25)
        self.assertIsNone(wt.combat_state(dimmed))

        # 8. Single-stat gear drop (e.g. HP-halving ring) must NOT invalidate persisted run memory,
        #    while a true Depth 1 restart (multi-stat collapse) still rejects stale cache.
        mem_sample = {'version': 1, 'run_id': 'abc', 'difficulty': 'mengmei', 'deepest_depth': 26,
                      'max_hp': 900, 'atk': 417, 'def': 207, 'floors': {}}
        self.assertTrue(wt_mod.validate_memory_for_run(
            mem_sample, 'mengmei', 7, {'max_hp': 375, 'atk': 338, 'def': 200},
        ))
        self.assertFalse(wt_mod.validate_memory_for_run(
            mem_sample, 'mengmei', 1, {'max_hp': 330, 'atk': 64, 'def': 49},
        ))

        # 9. Mid-combat resume directly on Depth 7 with open vault door triggers `want_d7_boss` to finish looting,
        #    and never falsely marks `d7_boss_done=True` while `(2, 6)` boss is still alive in `skipped`.
        g_d7_alive = [['floor'] * 8 for _ in range(8)]
        g_d7_alive[3][6] = 'player'
        g_d7_alive[2][6] = 'boss'
        g_d7_alive[6][6] = 'portal_open'
        fm_d7_alive = wt_mod._new_floor_mem()
        fm_d7_alive['skipped'].add((2, 6))
        st_d7_alive = {
            'current_depth': 7, 'deepest_depth': 26, 'frontier_deaths': 0,
            'floors': {7: fm_d7_alive}, 'pending_target': None, 'last_player_pos': (3, 6),
            'prev_board': None, 'still_frames': 2, 'stall': wt_mod.Timer(90).start(),
            'no_target_streak': 0, 'combat': wt_mod._new_combat_ctx(), 'was_in_combat': False,
            'want_d7_boss': False, 'd7_boss_done': False, 'd7_vault_unlocked': True,
        }
        clicks_21.clear()
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud_late, depth=7, keys={'blood': 0})), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_d7_alive, (3, 6))):
            t_d21._step_board_explore(st_d7_alive)
        self.assertFalse(st_d7_alive['d7_boss_done'])

        # 10. Full-width top story dialog box (`y≈16..170`, e.g. post-Playwright cutscene) is detected cleanly.
        top_dlg = _blank_frame(20)
        top_dlg[16:20, 24:1256] = (185, 70, 115)
        top_dlg[166:170, 24:1256] = (185, 70, 115)
        self.assertTrue(wt.detect_top_dialog(top_dlg))
        self.assertFalse(wt.detect_top_dialog(_blank_frame(20)))

    @mock.patch('module.base.timer.time', return_value=100.0)
    def test_corpse_ocr_drop_and_delayed_loot_guard_prevent_premature_stall(self, clock):
        # Depth 17 `卡尔的遗体` regression: OCR `['叟刮', '离开']` must still get the 3.5s delayed-loot wait
        # and arm `loot_modal_guard` so locked board taps during the 7.3s reward animation before `学会·火焰新星`
        # neither poison `attempts`/`taps` nor prematurely stall the floor.
        task = self._make_task()
        task.device.image = _blank_frame(72)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[3][2] = 'player'
        grid[4][2] = 'corpse'
        grid[5][2] = 'floor'
        grid[6][2] = 'pickup'
        grid[7][7] = 'portal_closed'
        fmem = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fmem, grid, (3, 2))
        state = {
            'current_depth': 17, 'deepest_depth': 17, 'frontier_deaths': 0,
            'floors': {17: fmem}, 'restored_floors': {17},
            'pending_target': (4, 2, 'explore_entity', (3, 2)),
            'last_player_pos': (3, 2), 'still_frames': 2, 'prev_board': None,
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(),
        }
        hud = {'depth': 17, 'hp': 660, 'max_hp': 660, 'hp_ratio': 1.0, 'atk': 199, 'def': 140,
               'soul': 1455, 'obs_soul': 566, 'orbs': 5, 'keys': {'bronze': 3, 'blood': 4, 'master': 5}}
        menu = {'x1': 580, 'y1': 350, 'x2': 720, 'y2': 440, 'rows': [(641, 380), (641, 425)], 'row_h': 44.0}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['叟刮', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            wait_s = task._handle_floating_menu(state, menu)
        self.assertEqual(wait_s, 3.5)
        self.assertIsNotNone(state.get('loot_modal_guard'))
        self.assertEqual(state['inspect_after_menu'], (17, (4, 2), True))

        # Repeated unresponsive taps while input is locked (<10s) must return `confirm_done` without burning attempts/taps.
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (3, 2))):
            for t_now in (103.6, 105.5, 107.4):
                clock.return_value = t_now
                state.update(prev_board=None, still_frames=2)
                self.assertEqual(task._step_board_explore(state), 'tapped')
                self.assertEqual(state['pending_target'][:2], (5, 2))
                clock.return_value = t_now + 1.0
                state.update(prev_board=None, still_frames=2)
                self.assertEqual(task._step_board_explore(state), 'confirm_done')
                self.assertEqual(fmem['attempts'], {})
                self.assertEqual(fmem['taps'].get(((3, 2), (5, 2)), 0), 0)

            # Once the 10s guard expires, unresponsive taps resume normal attempt accounting (strictly bounded).
            clock.return_value = 110.5
            state.update(prev_board=None, still_frames=2)
            self.assertEqual(task._step_board_explore(state), 'tapped')
            state.update(prev_board=None, still_frames=2)
            self.assertEqual(task._step_board_explore(state), 'tapped')
            self.assertEqual(fmem['attempts'].get((5, 2)), 1)

        # Also guard the last-target `target is None` branch so a floor never exits before the delayed modal opens.
        fmem2 = wt_mod._new_floor_mem()
        g_done = [['wall'] * 8 for _ in range(8)]
        g_done[3][2] = 'player'
        g_done[3][3] = 'stairs'
        wt.update_floor_tiles(fmem2, g_done, (3, 2))
        fmem2['stairs'].add((3, 3))
        fmem2['done'].add((3, 3))
        clock.return_value = 200.0
        st2 = {
            'current_depth': 17, 'deepest_depth': 17, 'frontier_deaths': 0,
            'floors': {17: fmem2}, 'restored_floors': {17},
            'pending_target': None, 'last_player_pos': (3, 2),
            'still_frames': 2, 'prev_board': None,
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 5,
            'empty_snapshot': (17, (3, 2)),
            'loot_modal_guard': wt_mod.Timer(10).start(),
            'combat': wt_mod._new_combat_ctx(),
        }
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(g_done, (3, 2))):
            clock.return_value = 207.0
            self.assertEqual(task._step_board_explore(st2), 'confirm_done')
            clock.return_value = 211.0
            st2.update(prev_board=None, still_frames=2)
            self.assertEqual(task._step_board_explore(st2), 'done')

    def test_stale_portals_filtered_and_never_self_clicked(self):
        from module.resonance import winter_tower_state as wts
        grid = [['wall'] * 8 for _ in range(8)]
        for r in range(1, 7):
            grid[r][3] = 'floor'
        grid[0][3] = 'portal_open'
        grid[0][4] = 'entity'
        grid[6][2] = 'bonfire_lit'
        grid[7][3] = 'stairs'

        raw = {
            'layout': wts.floor_layout_fingerprint(grid),
            'done': [], 'walls': [], 'walkable': [], 'stairs': [],
            'portals': [[3, 3], [6, 2], [7, 3], [0, 3], [0, 4]],
            'fountains': [], 'locked_doors': [], 'locked_chests': [],
            'lock_keys': {}, 'fountain_prices': {}, 'fountain_leaves': {},
        }
        mem = wt_mod._new_floor_mem()
        self.assertTrue(wts.deserialize_floor_memory(raw, grid, mem))
        self.assertEqual(mem['portals'], {(0, 3), (0, 4)})

        grid_play = [list(row) for row in grid]
        grid_play[3][3] = 'player'
        grid_play[3][4] = 'floor'
        mem_dirty = wt_mod._new_floor_mem()
        mem_dirty['portals'] = {(3, 3), (3, 4), (0, 3)}
        mem_dirty['done'].add((6, 2))
        hud = {'hp': 500, 'max_hp': 690, 'hp_ratio': 0.72, 'atk': 220, 'def': 150, 'soul': 1000, 'obs_soul': 100, 'keys': {}}
        self.assertEqual(
            wt.choose_next_board_target(grid_play, (3, 3), 20, 21, mem_dirty, hud, warp_target_depth=None),
            (0, 3, 'portal_climb'),
        )

        # Transition portal recording: only 1-floor portal/explore transitions from non-walkable tiles qualify.
        task = self._make_task()
        task.device.image = _blank_frame(72)
        task._save_run_memory = mock.MagicMock(return_value=True)
        task._report_progress = mock.MagicMock()
        g_next = [['floor'] * 8 for _ in range(8)]
        g_next[6][3] = 'player'
        cases = [
            (20, 21, (3, 3, 'approach_target', (0, 3)), 'floor', False),
            (11, 20, (7, 3, 'bonfire_warp', (7, 3)), 'bonfire_lit', False),
            (20, 21, (0, 3, 'portal_climb', (0, 3)), 'floor', False),
            (20, 21, (0, 3, 'portal_climb', (0, 3)), 'portal_open', True),
        ]
        for prev_d, next_d, pend, tile_kind, expect_saved in cases:
            prev_fm = wt_mod._new_floor_mem()
            ppos = (pend[0], pend[1])
            prev_fm['tiles'][ppos] = tile_kind
            st = {
                'current_depth': prev_d, 'deepest_depth': next_d, 'frontier_deaths': 0,
                'next_depth': next_d, 'floors': {prev_d: prev_fm}, 'restored_floors': {prev_d, next_d},
                'pending_target': pend, 'last_player_pos': (3, 3),
                'still_frames': 2, 'prev_board': None,
                'stall': wt_mod.Timer(90).start(), 'combat': wt_mod._new_combat_ctx(),
            }
            with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud, depth=next_d)), \
                 mock.patch.object(wt_mod, 'classify_board', return_value=(g_next, (6, 3))):
                task._step_board_explore(st)
            self.assertEqual(ppos in prev_fm['portals'], expect_saved, (prev_d, next_d, pend, tile_kind))

        # Active exploration self-heals stale floor/bonfire portal entries while keeping real portals.
        grid_heal = [list(row) for row in grid]
        grid_heal[2][3] = 'player'
        fm20 = wt_mod._new_floor_mem()
        fm20['portals'] = {(3, 3), (6, 2), (0, 3)}
        st_heal = {
            'current_depth': 20, 'deepest_depth': 21, 'frontier_deaths': 0,
            'floors': {20: fm20}, 'restored_floors': {20},
            'pending_target': None, 'last_player_pos': (2, 3),
            'still_frames': 2, 'prev_board': None,
            'stall': wt_mod.Timer(90).start(), 'combat': wt_mod._new_combat_ctx(),
        }
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud, depth=20)), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid_heal, (2, 3))):
            task._step_board_explore(st_heal)
        self.assertEqual(fm20['portals'], {(0, 3)})

    def test_forge_detour_depth_priority_any_floor_and_upward_portal_climb(self):
        task = self._make_task()
        task.device.image = _blank_frame(72)
        menu = {'x1': 400, 'y1': 80, 'x2': 580, 'y2': 260, 'rows': [(490, 100), (490, 140), (490, 180), (490, 220)]}
        opts = ['交谈', '购买', '锻造', '离开']
        hud = {'depth': 5, 'hp': 560, 'max_hp': 690, 'hp_ratio': 0.81, 'atk': 226, 'def': 157, 'soul': 2882, 'keys': {}}

        def run_menu(st, depth):
            st['current_depth'] = depth
            st['menu_tries'] = 0
            st['menu_refused'] = False
            st['menu_dismiss_tries'] = 0
            st['pending_target'] = (3, 1, 'explore_entity')
            task.device.click.reset_mock()
            with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=opts), \
                 mock.patch.object(wt_mod, 'read_encounter_info', return_value={'name': '梅贝尔', 'text': ''}), \
                 mock.patch.object(wt_mod, 'read_hud_stats', return_value=dict(hud, depth=depth)):
                task._handle_floating_menu(st, menu)
            return [args[0].name for args, _ in task.device.click.call_args_list]

        # Depth 5 beats 11 and 13; 11 beats 13.
        st1 = {'current_depth': 5, 'deepest_depth': 21, 'frontier_deaths': 0, 'floors': {},
               'free_train_checked': set(), 'stall': wt_mod.Timer(90).start()}
        run_menu(st1, 5)
        self.assertEqual(st1['forge_depth'], 5)
        run_menu(st1, 11)
        self.assertEqual(st1['forge_depth'], 5)
        run_menu(st1, 13)
        self.assertEqual(st1['forge_depth'], 5)

        st2 = {'current_depth': 11, 'deepest_depth': 21, 'frontier_deaths': 0, 'floors': {},
               'free_train_checked': set(), 'stall': wt_mod.Timer(90).start(),
               'has_vorpal': True, 'vorpal_ur': False, 'want_forge_depth5': True}
        clicks = run_menu(st2, 11)
        self.assertEqual(st2['forge_depth'], 11)
        self.assertEqual(clicks, ['WT_MENU_ROW_2'])  # Clicked `锻造`, NOT leave!
        run_menu(st2, 13)
        self.assertEqual(st2['forge_depth'], 11)
        run_menu(st2, 5)
        self.assertEqual(st2['forge_depth'], 5)

        # Even when forge_depth is fixed at 13, encountering `锻造` at Depth 11 with Vorpal + >=2871 souls clicks it.
        st3 = {'current_depth': 11, 'deepest_depth': 21, 'frontier_deaths': 0, 'floors': {},
               'free_train_checked': set(), 'stall': wt_mod.Timer(90).start(),
               'has_vorpal': True, 'vorpal_ur': False, 'want_forge_depth5': True, 'forge_depth': 13}
        self.assertEqual(run_menu(st3, 11), ['WT_MENU_ROW_2'])

        # When warp_target_depth (13) > current depth (11) and bonfire is done, climb straight via open portal.
        g11 = [['floor'] * 8 for _ in range(8)]
        g11[3][1] = 'player'
        g11[4][2] = 'entity'
        g11[7][3] = 'bonfire_lit'
        g11[0][2] = 'portal_open'
        fm11 = wt_mod._new_floor_mem()
        fm11['done'].add((7, 3))
        self.assertEqual(
            wt.choose_next_board_target(g11, (3, 1), 11, 21, fm11, hud, warp_target_depth=13),
            (0, 2, 'portal_climb'),
        )

    @mock.patch('module.base.timer.time', return_value=100.0)
    def test_equip_compare_clears_interrupted_tap_and_chains_loot_guard(self, clock):
        import module.base.timer as timer_mod

        now = [100.0]
        clock.side_effect = lambda: now[0]
        task = self._make_task()
        task.device.image = _blank_frame(72)
        fmem = wt_mod._new_floor_mem()
        fmem['tiles'][(0, 6)] = 'floor'
        fmem['attempts'][(0, 6)] = 1
        fmem['taps'][((2, 6), (0, 6))] = 1
        seen_state = {}
        step = [0]

        def appear_fn(btn, **kw):
            if step[0] == 1:
                return btn is assets.WINTER_TOWER_EQUIP_COMPARE
            return btn is assets.WINTER_TOWER_BACK

        task.appear = appear_fn
        task._has_modal_or_dialog = lambda img: step[0] == 1

        def fake_handle_eq(st, im):
            seen_state['after_eq'] = (
                st['pending_target'], dict(fmem['attempts']), dict(fmem['taps']),
                st.get('loot_chain_left'), st.get('loot_modal_guard'),
            )
            step[0] = 2

        task._handle_equip_compare = fake_handle_eq

        def fake_loop(**kw):
            for i in range(4):
                if step[0] == 1:
                    now[0] = 100.7
                elif step[0] == 2:
                    now[0] = 102.0
                yield i

        task.loop = fake_loop

        def fake_explore(st):
            seen_state['st'] = st
            if step[0] == 0:
                st['current_depth'] = 17
                st['floors'][17] = fmem
                st['pending_target'] = (0, 6, 'approach_target', (2, 6))
                st['loot_modal_guard'] = wt_mod.Timer(10).start()
                st['loot_chain_left'] = 2
                step[0] = 1
                now[0] = 100.4
                return 'tapped'
            return 'done'

        orig_explore = task._step_board_explore
        task._step_board_explore = fake_explore
        with mock.patch.object(timer_mod, 'time', side_effect=lambda: now[0]), \
             mock.patch.object(wt_mod, 'detect_combat_items_modal', return_value=None), \
             mock.patch.object(wt_mod, 'has_ending_screen', return_value=False), \
             mock.patch.object(wt_mod, 'detect_bottom_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'detect_top_dialog', return_value=False), \
             mock.patch.object(wt_mod, 'has_story_skip_button', return_value=False), \
             mock.patch.object(wt_mod, 'detect_generic_pink_modal', return_value=None), \
             mock.patch.object(wt_mod, 'detect_floating_menu', return_value=None), \
             mock.patch.object(wt_mod, 'combat_state', return_value=None), \
             mock.patch.object(wt_mod, 'match_winter_tower_back', return_value=False):
            res = task._run_tower_loop()

        self.assertEqual(res, 'done')
        pend, attempts, taps, chain_left, guard = seen_state['after_eq']
        self.assertIsNone(pend)
        self.assertEqual(attempts, {})
        self.assertEqual(taps, {})
        self.assertEqual(chain_left, 2)
        self.assertIsNotNone(guard)
        st = seen_state['st']
        self.assertEqual(st.get('loot_chain_left'), 1)
        self.assertIsNotNone(st.get('loot_modal_guard'))
        self.assertAlmostEqual(st['loot_modal_guard'].limit, 4.5)

        # Unresponsive tap inside the 4.5s chained guard returns `confirm_done` without burning attempts.
        task._step_board_explore = orig_explore
        grid = [['wall'] * 8 for _ in range(8)]
        grid[2][6] = 'player'
        grid[1][6] = 'corpse'
        grid[0][6] = 'floor'
        grid[0][7] = 'lever'
        fmem['walkable'].update({(1, 6), (2, 6), (0, 6)})
        fmem['done'].add((1, 6))
        fmem['depleted_corpses'] = {(1, 6)}
        hud = {'depth': 17, 'hp': 670, 'max_hp': 690, 'hp_ratio': 0.97, 'atk': 215, 'def': 161,
               'soul': 1790, 'obs_soul': 1799, 'orbs': 1, 'keys': {'bronze': 2, 'blood': 5, 'master': 5}}
        st.update(pending_target=(0, 6, 'approach_target', (2, 6)), last_player_pos=(2, 6),
                  prev_board=None, still_frames=2, no_target_streak=0)
        now[0] = 102.0
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (2, 6))):
            self.assertEqual(task._step_board_explore(st), 'confirm_done')
        self.assertEqual(fmem['attempts'].get((0, 6), 0), 0)
        self.assertIsNotNone(st.get('loot_modal_guard'))

        # Moving off `prev_pos` immediately clears both `loot_modal_guard` and `loot_chain_left`.
        grid_moved = [row[:] for row in grid]
        grid_moved[2][6] = 'floor'
        grid_moved[0][6] = 'player'
        st.update(pending_target=(0, 6, 'approach_target', (2, 6)), prev_board=None, still_frames=2)
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid_moved, (0, 6))):
            task._step_board_explore(st)
        self.assertNotIn('loot_modal_guard', st)
        self.assertNotIn('loot_chain_left', st)

    def test_intermediate_looted_corpse_corridor_probed_once_before_stall(self):
        task = self._make_task()
        task.device.image = _blank_frame(72)
        grid = [['wall'] * 8 for _ in range(8)]
        grid[3][6] = 'corpse'  # Unrelated corpse behind player; must never be probed.
        grid[2][6] = 'player'
        grid[1][6] = 'corpse'  # Looted Carl's corpse forming the only 1-tile corridor.
        grid[0][6] = 'floor'
        grid[0][7] = 'lever'
        fmem = wt_mod._new_floor_mem()
        wt.update_floor_tiles(fmem, grid, (2, 6))
        fmem['done'].update({(1, 6), (3, 6)})
        fmem['walkable'].update({(1, 6), (2, 6), (3, 6)})
        fmem['depleted_corpses'] = {(1, 6), (3, 6)}
        fmem['attempts'][(0, 6)] = 2
        state = {
            'current_depth': 17, 'deepest_depth': 17, 'frontier_deaths': 0,
            'floors': {17: fmem}, 'restored_floors': {17},
            'pending_target': None, 'last_player_pos': (2, 6),
            'still_frames': 2, 'prev_board': None,
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 0,
            'combat': wt_mod._new_combat_ctx(),
        }
        hud = {'depth': 17, 'hp': 670, 'max_hp': 690, 'hp_ratio': 0.97, 'atk': 215, 'def': 161,
               'soul': 1790, 'obs_soul': 1799, 'orbs': 1, 'keys': {'bronze': 2, 'blood': 5, 'master': 5}}
        clicks = []
        task.device.click.side_effect = lambda btn: clicks.append(btn.name)

        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (2, 6))):
            res1 = task._step_board_explore(state)
            self.assertEqual(res1, 'tapped')
            self.assertEqual(clicks, ['WT_TILE_1_6'])
            self.assertIn((1, 6), fmem['probed_corpses'])
            self.assertNotIn((3, 6), fmem['probed_corpses'])
            self.assertNotIn((0, 6), fmem['attempts'])

            # If `(0, 6)` fails twice again after `(1, 6)` was already probed, stall cleanly without probing `(3, 6)`.
            fmem['attempts'][(0, 6)] = 2
            state.update(pending_target=None, prev_board=None, still_frames=2)
            res2 = task._step_board_explore(state)
            self.assertEqual(res2, 'stalled')
            self.assertNotIn((3, 6), fmem['probed_corpses'])

    def test_forge_ur_ocr_draft_ring_two_frame_confirm_and_chest_open_ocr(self):
        # 1. Final Vorpal UR forge OCR `'剑柏尔U尺'` -> is_vorpal_ur=True, is_vorpal_target=False
        forge_img = _blank_frame(20)
        with mock.patch.object(wt, 'ocr_text_lines', return_value='剑柏尔U尺'):
            info = wt.inspect_forge_modal(forge_img)
        self.assertTrue(info['is_vorpal_ur'])
        self.assertFalse(info['is_vorpal_target'])

        # 2. Depth 7 `>`之戒 normalized to `终稿之戒` + 2-frame ring confirmation sets has_draft_ring & saves memory
        task = self._make_task()
        task._save_run_memory = mock.Mock()
        compare = _blank_frame(20)
        st = {
            'd7_boss_defeated': True,
            'inspect_after_menu': (7, (2, 6), False),
            'equip_same_tries': 0,
            'ring_before': ((316, 183), np.zeros((27, 27, 3), dtype=np.uint8)),
        }
        new_ring_crop = np.full((27, 27, 3), 120, dtype=np.uint8)
        with mock.patch.object(wt_mod, 'evaluate_equip_comparison', return_value=(True, '黄蜂戒指', '>`之戒')), \
             mock.patch.object(wt_mod, 'equipped_slot_scores', return_value=[0.0, 0.0, 0.0, 0.0]):
            task._handle_equip_compare(st, compare)
        self.assertEqual(st['pending_equip'][1], '终稿之戒')
        board = _blank_frame(20)
        board[250:282, 166:220] = 0
        ring_after = ((321, 186), new_ring_crop)
        with mock.patch.object(wt_mod, 'equipped_slot_scores', return_value=[0.0, 0.0, 0.0, 0.0]), \
             mock.patch.object(wt_mod, 'ordinary_ring_changed', return_value=True):
            # Frame 1 schedules recheck; frame 2 confirms and persists has_draft_ring.
            self.assertIs(task._confirm_equipment(st, board, retry=True, ring=ring_after), False)
            self.assertFalse(st.get('has_draft_ring', False))
            task._confirm_equipment(st, board, retry=True, ring=ring_after)
        self.assertTrue(st.get('has_draft_ring'))
        task._save_run_memory.assert_called_once_with(st)

        # 3. Wooden chest OCR `['打开宝', '离开']` clicks row 0 and arms inspect_after_menu + loot_modal_guard
        self.assertEqual(wt.decide_floating_menu_action(['打开宝', '离开'], {}, {'keys': {}}, 7, 7), ('click', 0))
        task2 = self._make_task()
        task2.device.image = _blank_frame(72)
        fmem = wt_mod._new_floor_mem()
        st2 = {
            'current_depth': 7, 'deepest_depth': 7, 'frontier_deaths': 0,
            'floors': {7: fmem}, 'restored_floors': {7},
            'pending_target': (1, 7, 'explore_entity', (1, 6)),
            'last_player_pos': (1, 6), 'stall': wt_mod.Timer(90).start(),
            'free_train_checked': set(), 'combat': wt_mod._new_combat_ctx(),
        }
        menu = {'x1': 580, 'y1': 120, 'x2': 720, 'y2': 210, 'rows': [(641, 150), (641, 195)], 'row_h': 44.0}
        hud = {'depth': 7, 'hp': 750, 'max_hp': 750, 'hp_ratio': 1.0, 'atk': 321, 'def': 186,
               'soul': 207, 'obs_soul': 1297, 'orbs': 0, 'keys': {'bronze': 4, 'blood': 5, 'master': 0}}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['打开宝', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'name': '木宝箱', 'text': ''}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            wait_s = task2._handle_floating_menu(st2, menu)
        self.assertEqual(wait_s, 3.5)
        self.assertEqual(st2.get('inspect_after_menu'), (7, (1, 7), False))
        self.assertIsNotNone(st2.get('loot_modal_guard'))
        self.assertEqual(task2.device.click.call_args[0][0].name, 'WT_MENU_ROW_0')

    def test_destroy_obstacle_on_candle_tile_and_closed_portal_entity_recovery(self):
        # 1. `破坏` menu sets inspect_after_menu tag `'destroy'`, arms loot_modal_guard, and waits 3.5s
        task = self._make_task()
        task.device.image = _blank_frame(72)
        fmem = wt_mod._new_floor_mem()
        st = {
            'current_depth': 24, 'deepest_depth': 24, 'frontier_deaths': 0,
            'floors': {24: fmem}, 'restored_floors': {24},
            'pending_target': (6, 4, 'explore_entity', (6, 3)),
            'last_player_pos': (6, 3), 'stall': wt_mod.Timer(90).start(),
            'free_train_checked': set(), 'combat': wt_mod._new_combat_ctx(),
            'still_frames': 2, 'prev_board': None, 'no_target_streak': 0,
        }
        menu = {'x1': 580, 'y1': 520, 'x2': 720, 'y2': 610, 'rows': [(641, 550), (641, 595)], 'row_h': 44.0}
        hud = {'depth': 24, 'hp': 780, 'max_hp': 780, 'hp_ratio': 1.0, 'atk': 345, 'def': 202,
               'soul': 1396, 'obs_soul': 2486, 'orbs': 0, 'keys': {'bronze': 4, 'blood': 4, 'master': 3}}
        with mock.patch.object(wt_mod, 'read_floating_menu_options', return_value=['破坏', '离开']), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={'name': '肉块', 'text': '暗红的肉块'}), \
             mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud):
            wait_s = task._handle_floating_menu(st, menu)
        self.assertEqual(wait_s, 3.5)
        self.assertEqual(st.get('inspect_after_menu'), (24, (6, 4), 'destroy'))
        self.assertIsNotNone(st.get('loot_modal_guard'))

        # 2. Processing `'destroy'` when a decorative wall candle keeps (6, 4) classified as `'entity'`
        #    marks (6, 4) done+walkable (NOT skipped, NOT depleted_corpses) and routes through it to (7, 4).
        grid = [['wall'] * 8 for _ in range(8)]
        grid[6][3] = 'player'
        grid[6][4] = 'entity'
        grid[7][4] = 'key'
        grid[0][3] = 'portal_closed'
        wt.update_floor_tiles(fmem, grid, (6, 3))
        st.pop('loot_modal_guard', None)
        st.update(pending_target=None, still_frames=2, prev_board=None)
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid, (6, 3))):
            res = task._step_board_explore(st)
        self.assertEqual(res, 'tapped')
        self.assertIn((6, 4), fmem['done'])
        self.assertIn((6, 4), fmem['walkable'])
        self.assertNotIn((6, 4), fmem['skipped'])
        self.assertNotIn((6, 4), fmem.get('depleted_corpses', set()))
        self.assertEqual(st['pending_target'][:2], (7, 4))

        # 3. With a closed portal, `skipped_recovery_done` retries an inspect_after_menu-skipped `'entity'`
        #    even when `attempts` is empty instead of stalling immediately.
        fmem2 = wt_mod._new_floor_mem()
        grid2 = [['wall'] * 8 for _ in range(8)]
        grid2[5][4] = 'player'
        grid2[6][4] = 'entity'
        grid2[0][3] = 'portal_closed'
        wt.update_floor_tiles(fmem2, grid2, (5, 4))
        fmem2['skipped'].add((6, 4))
        st2 = {
            'current_depth': 24, 'deepest_depth': 24, 'frontier_deaths': 0,
            'floors': {24: fmem2}, 'restored_floors': {24},
            'pending_target': None, 'last_player_pos': (5, 4),
            'stall': wt_mod.Timer(90).start(), 'no_target_streak': 4,
            'empty_snapshot': (24, (5, 4)),
            'still_frames': 2, 'prev_board': None,
            'combat': wt_mod._new_combat_ctx(),
        }
        with mock.patch.object(wt_mod, 'read_hud_stats', return_value=hud), \
             mock.patch.object(wt_mod, 'read_encounter_info', return_value={}), \
             mock.patch.object(wt_mod, 'classify_board', return_value=(grid2, (5, 4))):
            res_rec = task._step_board_explore(st2)
        self.assertEqual(res_rec, 'confirm_done')
        self.assertTrue(fmem2['skipped_recovery_done'])
        self.assertNotIn((6, 4), fmem2['skipped'])


if __name__ == '__main__':
    unittest.main()
