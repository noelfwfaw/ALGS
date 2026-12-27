"""Limited-time dungeon roguelike event 冬之塔 for 雷索纳斯."""

from pathlib import Path
import re
import time
import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.exception import GameStuckError, TaskFailed
from module.logger import logger
from module.resonance import assets
from module.resonance.book_maze import compute_clarity_wait_minutes
from module.resonance.clarity import handle_clarity_recovery
from module.resonance.fatigue import server_day_key
from module.resonance.page import page_resonance_activity
from module.resonance.resonance_ui import ResonanceUI
from module.resonance.winter_tower_state import (
    DIFFICULTY_LABELS,
    WINTER_TOWER_STATE_DIR,
    clear_winter_tower_memory,
    deserialize_floor_memory,
    floor_layout_fingerprint,
    format_board_action,
    load_winter_tower_memory,
    load_winter_tower_state,
    new_run_id,
    save_winter_tower_memory,
    save_winter_tower_state,
    serialize_floor_memory,
    validate_memory_for_run,
    winter_tower_state_path,
)
from module.resonance.winter_tower_logic import (
    ALTAR_CONFIRM_BOX,
    BAG_ITEMS_BTN_BOX,
    BOARD_X0,
    BOARD_X1,
    BOARD_Y0,
    BOARD_Y1,
    BOSS_WARN_CANCEL_BOX,
    BOTTOM_DIALOG_TAP_BOX,
    COMBAT_BREAK_BOX,
    COMBAT_DEFEND_BOX,
    COMBAT_DODGE_BOX,
    COMBAT_ITEMS_BOX,
    COMBAT_MAGIC_BOX,
    COMBAT_SLASH_BOX,
    DIFFICULTY_CANCEL_BOX,
    ENDING_BACK_BOX,
    ENDING_RESTART_BOX,
    EQUIP_KEEP_BOX,
    EQUIP_NEW_BOX,
    FORGE_BTN_BOX,
    LETHAL_CANCEL_BOX,
    LETHAL_ITEM_BOX,
    MAGIC_CAST_BOX,
    MAGIC_CLOSE_BOX,
    SETTINGS_GEAR_BOX,
    SETTINGS_RESTART_BOX,
    SPELL_CARDS,
    STORY_SKIP_BOX,
    TOP_DIALOG_TAP_BOX,
    VORPAL_FORGE_SOUL_TARGET,
    INTERACTIVE,
    WALKABLE,
    choose_next_board_target,
    choose_spell_card,
    classify_board,
    combat_items_confirm_no_wine,
    combat_state,
    count_orbs,
    decide_floating_menu_action,
    depth28_boss_alive,
    detect_bottom_dialog,
    detect_top_dialog,
    detect_combat_items_modal,
    detect_confirm_modal,
    detect_floating_menu,
    detect_generic_pink_modal,
    comparison_icon,
    enemy_hp_ratio,
    equipped_slot_scores,
    ordinary_ring_changed,
    ring_snapshot,
    evaluate_equip_comparison,
    find_adjacent_walkable,
    find_combat_item_row,
    find_exchange_row,
    find_free_training_row,
    find_mabel_familiar_tile,
    find_player_pos,
    find_reachable,
    find_shop_buy_row,
    find_walk_waypoint,
    find_winter_tower_tab,
    fountain_price,
    has_blood_spirit,
    has_ending_screen,
    has_story_skip_button,
    inspect_difficulty_modal,
    inspect_forge_modal,
    is_blood_tile,
    is_break_active,
    is_deferred_endgame_boss,
    is_locked_chest_encounter,
    is_mabel_body_targeted,
    is_slash_disabled,
    key_requirement,
    learn_crossing,
    local_board_diff,
    match_winter_tower_back,
    normalize_depth28_grid,
    ocr_int,
    ocr_text_lines,
    pick_best_magic_card,
    player_hp_ratio,
    read_bag_heal,
    read_combat_enemy_name,
    read_encounter_info,
    read_floating_menu_options,
    read_hud_stats,
    read_magic_damage,
    read_modal_title,
    read_shop_held_keys,
    read_slash_damage,
    refresh_locks,
    scan_magic_cards,
    tile_box,
    tile_crop,
    update_floor_tiles,
)


OFFSET = (5, 5)
CLARITY_COST_NEW_RUN = 50
# Failing the same frontier floor twice triggers auto-restart (within DailyRuns limit).
MAX_FRONTIER_DEATHS = 2
MAX_BOARD_TAPS = 3
PROGRESS_MIN_WRITE_INTERVAL = 8.0
_SHOP_KEYS = {
    'bronze': {
        'cost': 25,
        'unlock_depth': 1,
        'keywords': ('古铜', '铜钥匙', '铜钥'),
        'label': '古铜钥匙',
    },
    'master': {
        'cost': 124,
        'unlock_depth': 5,
        'keywords': ('万能', '能钥匙', '能钥', '万钥'),
        'label': '万能钥匙',
    },
}


def _clear_interrupted_tap(state):
    """Clear an in-flight board tap and any walkable attempt counts when a modal intercepts it."""
    state['pending_target'] = None
    fmem_cur = state['floors'].get(state.get('current_depth'))
    if fmem_cur is not None:
        fmem_cur['taps'].clear()
        for p in [pos for pos in fmem_cur['attempts'] if fmem_cur['tiles'].get(pos) in WALKABLE]:
            fmem_cur['attempts'].pop(p, None)


def _chain_loot_guard(state):
    """Refresh input-lock guard for a bounded chain of delayed loot/lore modals."""
    prev = state.pop('loot_modal_guard', None)
    if prev is not None and not prev.reached() and state.get('loot_chain_left', 0) > 0:
        state['loot_chain_left'] -= 1
        state['loot_modal_guard'] = Timer(4.5).start()
    else:
        state.pop('loot_chain_left', None)


def _reset_run_state(state):
    """Reset per-run exploration/equipment/shop memory when starting a fresh Depth 1 run."""
    state['current_depth'] = None
    state['deepest_depth'] = None
    state['next_depth'] = None
    state['run_id'] = new_run_id()
    state.pop('wine_recheck_depth', None)
    state['persisted_mem'] = {}
    state['restored_floors'] = set()
    state['frontier_deaths'] = 0
    state['death_counted'] = False
    state['want_restart'] = False
    state['restarting_pending'] = False
    state['pending_run_start'] = False
    state['run_counted'] = False
    state['difficulty_select_tries'] = 0
    state['difficulty_start_tries'] = 0
    state['floors'].clear()
    state['npc_pos'] = {1: (1, 5), 5: (6, 3), 15: (0, 3)}
    state['free_train_checked'].clear()
    state['has_vorpal'] = False
    state['vorpal_ur'] = False
    state['want_forge_depth5'] = False
    state['forge_depth'] = None
    state['forge_depth5_missing'] = False
    state['forge_depth11_missing'] = False
    state['forge_missing'] = False
    state['has_nero_shield'] = False
    state['want_nero_depth15'] = False
    state['nero_shield_done'] = False
    state['nero_exchange_submitted'] = False
    state['detour_retry_depths'] = {}
    state['detour_failed_goals'] = set()
    state['no_backtrack_depths'] = set()
    state['want_d7_boss'] = False
    state['d7_boss_done'] = False
    state['d7_boss_defeated'] = False
    state['has_draft_ring'] = False
    state.pop('equip_rechecked', None)
    state.pop('ring_before', None)
    state.pop('ring_recheck', None)
    state['d7_vault_unlocked'] = False
    state['exchange_scrolls'] = 0
    state.pop('pending_equip', None)
    state.pop('equip_pair', None)
    state.pop('loot_modal_guard', None)
    state.pop('loot_chain_left', None)
    state['equip_same_tries'] = 0
    state['flags_restored'] = False
    state['want_restock_depth5'] = False
    state['restock_depth5_done'] = False
    state['want_restock_depth1'] = False
    state['restock_depth1_done'] = False
    state['depth27_shop_done'] = False
    state['want_key_shop'] = None
    state['key_shop_exhausted'] = set()
    state['key_shop_depths'] = {1}
    state['key_shop_leave_after_confirm'] = False
    state['last_keys'] = {}
    state['shop_potions_bought'] = 0
    state['shop_big_potions_bought'] = 0
    state['shop_hp_bought'] = 0
    state['shop_scrolled'] = False
    state['shop_big_done'] = False
    state['shop_small_done'] = False
    state['shop_last_soul'] = None
    state['shop_same_soul'] = 0
    state['pending_forge_confirm'] = False
    state['pending_shop_confirm'] = False
    state['confirm_submitted'] = False
    state['prev_modal_crop'] = None
    state['same_modal_clicks'] = 0
    state['combat'] = _new_combat_ctx()
    state['was_in_combat'] = False
    state['pending_target'] = None
    state['pending_fight'] = None
    state['last_fight_pos'] = None
    state['last_player_pos'] = None
    state['last_enc_text'] = None
    state['last_enc_pos'] = None
    state['prev_board'] = None
    state['board_scan_cache'] = None
    state['hud_ocr_cache'] = None
    state['enc_ocr_cache'] = None
    state['tap_board_snap'] = None
    state['action_kind'] = None
    state['action_min'] = None
    state['early_player_pos'] = None
    state['early_player_img_id'] = None
    state['still_frames'] = 0
    state['want_bag_heal'] = False
    state['bag_heal_empty'] = False
    state.pop('bag_stock', None)
    state.pop('bag_heal_before', None)
    state.pop('last_hud', None)
    state['no_target_streak'] = 0
    state['empty_snapshot'] = None
    state['stall'].reset()


def _set_action_wait(state, seconds, kind=None):
    state['action'] = Timer(seconds).start()
    state['action_kind'] = kind
    state['action_min'] = Timer(0.2).start() if kind else None
    if kind == 'combat_turn':
        state['combat_saw_animating'] = False


def _focus_cells_for_step(cur_p, pend, inspect):
    cells = set()
    for center in (
        cur_p,
        (pend[0], pend[1]) if pend is not None else None,
        pend[3] if pend is not None else None,
        inspect[1] if inspect is not None else None,
    ):
        if center is None:
            continue
        r, c = center
        if 0 <= r < 8 and 0 <= c < 8:
            cells.add((r, c))
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nr, nc = r + dr, c + dc
                if 0 <= nr < 8 and 0 <= nc < 8:
                    cells.add((nr, nc))
    return cells


def _box_button(box, name):
    return Button(area=box, color=(), button=box, name=name)


def _point_button(x, y, name, half=14):
    return _box_button((x - half, y - half, x + half, y + half), name)


def _settlement_button(modal, name='WINTER_TOWER_SETTLE_CONFIRM'):
    # With soul earnings the title moves up but the button moves down. Both layouts overlap at y=475.
    if modal is None:
        return _point_button(640, 475, name, half=7)
    return _point_button((modal['x1'] + modal['x2']) // 2, modal['y2'] - 41, name, half=8)


def _shop_budget(state, soul):
    if state.get('has_vorpal') and not state.get('vorpal_ur'):
        return max(0, soul - VORPAL_FORGE_SOUL_TARGET)
    return soul


def _can_buy_hp(state, budget):
    """Spend in-run souls freely on Max HP upgrades (take-home Observer Soul counts total earned, not leftover)."""
    if state.get('has_vorpal') and not state.get('vorpal_ur'):
        return budget >= 400
    return budget >= 90


def _new_floor_mem():
    return {
        'tiles': {},
        'changes': {},
        'done': set(),
        'walls': set(),
        'walkable': set(),
        'stairs': set(),
        'portals': set(),
        'deferred_enemies': {},
        'locked_doors': set(),
        'locked_chests': set(),
        'lock_keys': {},
        'last_keys': {},
        'fountain_prices': {},
        'fountain_leaves': {},
        'fountains': set(),
        'blood_events': set(),
        'attempts': {},
        'taps': {},
        'skipped': set(),
    }


def _new_combat_ctx():
    return {
        'last_no_spell_orbs': -1,
        'items_checked_empty': False,
        'watch_checked_empty': False,
        'want_watch': False,
        'want_wine': False,
        'wine_used': 0,
        'wine_empty': False,
        'wine_cd': 0,
        'slash_dmg': None,
        'just_broke': False,
        'try_defend': False,
        'try_dodge': False,
        'defended_once': False,
        'lethal_saves': 0,
        'selected_card': None,
        'last_hp_ratio': 1.0,
        'last_enemy_hp_ratio': 1.0,
        'turn_count': 0,
        'enemy_name': '',
        'enemy_hp': None,
        'enemy_pos': None,
        'is_boss': False,
        'is_mabel_fight': False,
        'mabel_wait_turns': 0,
        'mabel_init_tiles': None,
    }


class ResonanceWinterTower(ResonanceUI):
    """Automate exploration, tactical combat, and soul farming in 雷索纳斯「冬之塔」."""

    def _daily_state_path(self):
        cfg_name = getattr(self.config, 'config_name', '')
        if not isinstance(cfg_name, str):
            return None
        return str(winter_tower_state_path(cfg_name.strip() or 'default', state_dir=WINTER_TOWER_STATE_DIR))

    def _daily_run_limit(self):
        raw = getattr(self.config, 'ResonanceWinterTower_DailyRuns', 1)
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            return 1

    def _load_daily_state(self):
        day = server_day_key()
        cfg_name = self._config_name()
        data = load_winter_tower_state(cfg_name, state_dir=WINTER_TOWER_STATE_DIR) if cfg_name else {}
        runs = data.get('runs', 0) if data.get('day') == day else 0
        if not isinstance(runs, int) or runs < 0:
            runs = 0
        fail_depth = data.get('fail_depth')
        fail_count = data.get('fail_count', 0)
        if not isinstance(fail_depth, int) or not isinstance(fail_count, int) or fail_count < 0:
            fail_depth, fail_count = None, 0
        return {'day': day, 'runs': runs, 'fail_depth': fail_depth, 'fail_count': fail_count}

    def _save_daily_state(self, data):
        cfg_name = self._config_name()
        if not cfg_name:
            return
        merged = load_winter_tower_state(cfg_name, state_dir=WINTER_TOWER_STATE_DIR)
        merged.update(data)
        save_winter_tower_state(cfg_name, merged, state_dir=WINTER_TOWER_STATE_DIR)

    def _report_progress(self, state, phase, action, hud=None, force=False):
        """Persist throttled progress snapshot into config/state/ for WebUI display."""
        cfg_name = self._config_name()
        if not cfg_name:
            return
        cached_hud = state.setdefault('last_hud', {}) if isinstance(state, dict) else {}
        if isinstance(hud, dict):
            for key in ('hp', 'max_hp', 'atk', 'def', 'soul', 'obs_soul', 'orbs', 'hp_ratio'):
                val = hud.get(key)
                if val is not None:
                    cached_hud[key] = val
        cctx = state.get('combat') if isinstance(state, dict) else None
        raw_diff = getattr(self.config, 'ResonanceWinterTower_Difficulty', 'mengmei')
        difficulty = raw_diff if isinstance(raw_diff, str) and raw_diff in DIFFICULTY_LABELS else 'mengmei'
        hp_ratio = cached_hud.get('hp_ratio', state.get('last_hp_ratio') if isinstance(state, dict) else None)
        hp_pct = int(round(hp_ratio * 100)) if isinstance(hp_ratio, (int, float)) else None
        depth = state.get('current_depth') if isinstance(state, dict) else None
        deepest = state.get('deepest_depth') if isinstance(state, dict) else None
        enemy = (cctx.get('enemy_name') or '') if isinstance(cctx, dict) and phase == 'fighting' else ''
        turn = cctx.get('turn_count', 0) if isinstance(cctx, dict) and phase == 'fighting' else 0
        f_deaths = state.get('frontier_deaths', 0) if isinstance(state, dict) else 0
        snap = {
            'phase': phase,
            'action': action,
            'depth': depth if isinstance(depth, int) else None,
            'deepest': deepest if isinstance(deepest, int) else None,
            'difficulty': difficulty,
            'hp': cached_hud.get('hp') if isinstance(cached_hud.get('hp'), int) else None,
            'hp_max': cached_hud.get('max_hp') if isinstance(cached_hud.get('max_hp'), int) else None,
            'hp_pct': hp_pct,
            'atk': cached_hud.get('atk') if isinstance(cached_hud.get('atk'), int) else None,
            'def': cached_hud.get('def') if isinstance(cached_hud.get('def'), int) else None,
            'soul': cached_hud.get('soul') if isinstance(cached_hud.get('soul'), int) else None,
            'observer_soul': cached_hud.get('obs_soul') if isinstance(cached_hud.get('obs_soul'), int) else None,
            'orbs': cached_hud.get('orbs') if isinstance(cached_hud.get('orbs'), int) else None,
            'enemy': enemy,
            'turn': turn if isinstance(turn, int) and turn > 0 else None,
            'frontier_deaths': f_deaths if isinstance(f_deaths, int) else 0,
        }
        now_ts = time.time()
        meta = getattr(self, '_wt_progress_meta', None)
        if not force and meta is not None:
            if meta['snap'] == snap:
                return
            major = (phase, depth, deepest, enemy, f_deaths)
            same_action = meta['action'] == action and meta['major'] == major
            if same_action and (now_ts - meta['ts']) < PROGRESS_MIN_WRITE_INTERVAL:
                return
            # Throttle turn-by-turn combat / walk-step noise while preserving immediate phase/floor/boss switches.
            if meta['major'] == major and (now_ts - meta['ts']) < PROGRESS_MIN_WRITE_INTERVAL:
                return
        self._wt_progress_meta = {
            'snap': snap,
            'action': action,
            'major': (phase, depth, deepest, enemy, f_deaths),
            'ts': now_ts,
        }
        merged = load_winter_tower_state(cfg_name, state_dir=WINTER_TOWER_STATE_DIR)
        snap_with_ts = dict(snap)
        snap_with_ts['updated_at'] = int(now_ts)
        merged['progress'] = snap_with_ts
        try:
            save_winter_tower_state(cfg_name, merged, state_dir=WINTER_TOWER_STATE_DIR)
        except OSError:
            pass

    def _can_start_new_run(self):
        limit = self._daily_run_limit()
        if limit <= 0:
            return False
        return self._load_daily_state()['runs'] < limit

    def _config_name(self):
        cfg_name = getattr(self.config, 'config_name', '')
        return cfg_name.strip() or 'default' if isinstance(cfg_name, str) else None

    def _difficulty_name(self):
        raw_diff = getattr(self.config, 'ResonanceWinterTower_Difficulty', 'mengmei')
        return raw_diff if isinstance(raw_diff, str) and raw_diff in DIFFICULTY_LABELS else 'mengmei'

    def _clear_run_memory(self):
        cfg_name = self._config_name()
        if cfg_name:
            clear_winter_tower_memory(cfg_name, state_dir=WINTER_TOWER_STATE_DIR)

    def _save_run_memory(self, state):
        cfg_name = self._config_name()
        if not cfg_name or not isinstance(state, dict) or not state.get('floors'):
            return
        floors_out = {}
        persisted_floors = (state.get('persisted_mem') or {}).get('floors')
        if isinstance(persisted_floors, dict):
            floors_out.update(persisted_floors)
        for d, fm in state['floors'].items():
            ser = serialize_floor_memory(fm)
            if ser is not None:
                floors_out[str(d)] = ser
        if not floors_out:
            return
        hud = state.get('last_hud') or {}
        run_id = state.get('run_id') or new_run_id()
        state['run_id'] = run_id
        npc_pos_ser = {
            str(k): [int(v[0]), int(v[1])]
            for k, v in (state.get('npc_pos') or {}).items()
            if isinstance(k, int) and isinstance(v, (list, tuple)) and len(v) == 2
        }
        payload = {
            'version': 1,
            'run_id': run_id,
            'difficulty': self._difficulty_name(),
            'deepest_depth': state.get('deepest_depth') or state.get('current_depth') or 1,
            'max_hp': max(hud.get('max_hp') or 0, (state.get('persisted_mem') or {}).get('max_hp') or 0),
            'atk': max(hud.get('atk') or 0, (state.get('persisted_mem') or {}).get('atk') or 0),
            'def': max(hud.get('def') or 0, (state.get('persisted_mem') or {}).get('def') or 0),
            'flags': {
                'has_vorpal': bool(state.get('has_vorpal')),
                'vorpal_ur': bool(state.get('vorpal_ur')),
                'forge_depth': state.get('forge_depth') if isinstance(state.get('forge_depth'), int) else None,
                'forge_depth5_missing': bool(state.get('forge_depth5_missing')),
                'forge_depth11_missing': bool(state.get('forge_depth11_missing')),
                'forge_missing': bool(state.get('forge_missing')),
                'has_nero_shield': bool(state.get('has_nero_shield')),
                'nero_shield_done': bool(state.get('nero_shield_done')),
                'nero_exchange_submitted': bool(state.get('nero_exchange_submitted')),
                'detour_retry_depths': dict(state.get('detour_retry_depths', {})),
                'detour_failed_goals': sorted(state.get('detour_failed_goals', ())),
                'd7_boss_done': bool(state.get('d7_boss_done')),
                'd7_boss_defeated': bool(state.get('d7_boss_defeated')),
                'has_draft_ring': bool(state.get('has_draft_ring')),
                'npc_pos': npc_pos_ser,
            },
            'floors': floors_out,
        }
        state['persisted_mem'] = payload
        try:
            save_winter_tower_memory(cfg_name, payload, state_dir=WINTER_TOWER_STATE_DIR)
        except OSError:
            return False
        return True

    def _try_restore_floor_memory(self, state, depth, grid, hud):
        """Restore validated cached terrain/completions for `depth` once per session."""
        restored = state.setdefault('restored_floors', set())
        if depth in restored:
            return False
        restored.add(depth)
        if 'persisted_mem' not in state:
            cfg_name = self._config_name()
            state['persisted_mem'] = load_winter_tower_memory(cfg_name, state_dir=WINTER_TOWER_STATE_DIR) if cfg_name else {}
        mem = state.get('persisted_mem') or {}
        if not mem:
            return False
        if not validate_memory_for_run(mem, self._difficulty_name(), depth, hud):
            logger.info('冬之塔续局缓存身份或难度不匹配，放弃旧缓存')
            state['persisted_mem'] = {}
            self._clear_run_memory()
            return False
        if not state.get('flags_restored'):
            state['flags_restored'] = True
            state['run_id'] = mem.get('run_id') or state.get('run_id') or new_run_id()
            saved_deep = mem.get('deepest_depth')
            if isinstance(saved_deep, int) and (state.get('deepest_depth') is None or saved_deep > state['deepest_depth']):
                state['deepest_depth'] = saved_deep
            flags = mem.get('flags')
            if isinstance(flags, dict):
                for bkey in ('has_vorpal', 'vorpal_ur', 'forge_depth5_missing', 'forge_depth11_missing', 'forge_missing',
                             'has_nero_shield', 'nero_shield_done', 'nero_exchange_submitted',
                             'd7_boss_done', 'd7_boss_defeated', 'has_draft_ring'):
                    if flags.get(bkey):
                        state[bkey] = True
                if isinstance(flags.get('forge_depth'), int) and not state.get('forge_depth'):
                    state['forge_depth'] = flags['forge_depth']
                retry = flags.get('detour_retry_depths')
                if isinstance(retry, dict):
                    state['detour_retry_depths'] = {
                        key: value for key, value in retry.items()
                        if key in ('want_nero_depth15', 'want_forge_depth5', 'want_d7_boss')
                        and (value is None or isinstance(value, int) and 1 <= value <= 28)
                    }
                elif isinstance(flags.get('nero_retry_depth'), int):
                    state['detour_retry_depths'] = {'want_nero_depth15': flags['nero_retry_depth']}
                failed_goals = flags.get('detour_failed_goals')
                if isinstance(failed_goals, list):
                    state['detour_failed_goals'] = {
                        key for key in failed_goals
                        if key in ('want_nero_depth15', 'want_forge_depth5', 'want_d7_boss')
                    }
                else:
                    state['detour_failed_goals'] = {
                        key for key, value in state.get('detour_retry_depths', {}).items()
                        if value is None
                    }
                saved_npc = flags.get('npc_pos')
                if isinstance(saved_npc, dict):
                    npc_map = state.setdefault('npc_pos', {})
                    for dk, pt in saved_npc.items():
                        try:
                            di = int(dk)
                        except (TypeError, ValueError):
                            continue
                        if isinstance(pt, (list, tuple)) and len(pt) == 2 and all(isinstance(v, int) and 0 <= v < 8 for v in pt):
                            npc_map[di] = (pt[0], pt[1])
        raw_floor = (mem.get('floors') or {}).get(str(depth))
        if not isinstance(raw_floor, dict):
            return False
        fmem = state['floors'].setdefault(depth, _new_floor_mem())
        if deserialize_floor_memory(raw_floor, grid, fmem):
            state['run_id'] = mem.get('run_id') or state.get('run_id') or new_run_id()
            saved_deep = mem.get('deepest_depth')
            if isinstance(saved_deep, int) and (state.get('deepest_depth') is None or saved_deep > state['deepest_depth']):
                state['deepest_depth'] = saved_deep
            logger.info('冬之塔深度 %d 恢复同局已核实记忆 (done=%d walls=%d)', depth, len(fmem['done']), len(fmem['walls']))
            return True
        return False

    def _record_new_run_started(self):
        self._clear_run_memory()
        data = self._load_daily_state()
        data['runs'] += 1
        data['fail_depth'] = None
        data['fail_count'] = 0
        self._save_daily_state(data)
        logger.info('冬之塔今日已开启新棋局 (%d/%d)', data['runs'], self._daily_run_limit())
        return data['runs']

    def _peek_floor_failure(self, depth):
        if not depth:
            return 0
        data = self._load_daily_state()
        return data['fail_count'] + 1 if data['fail_depth'] == depth else 1

    def _record_floor_failure(self, depth):
        if not depth:
            return 0
        data = self._load_daily_state()
        if data['fail_depth'] == depth:
            data['fail_count'] += 1
        else:
            data['fail_depth'] = depth
            data['fail_count'] = 1
        self._save_daily_state(data)
        return data['fail_count']

    def _clear_floor_failure(self):
        data = self._load_daily_state()
        if data['fail_depth'] is not None or data['fail_count']:
            data['fail_depth'] = None
            data['fail_count'] = 0
            self._save_daily_state(data)

    def _request_floor_fail_restart(self, state, depth):
        """Return True if a 2-fail auto-restart was scheduled within DailyRuns, else False."""
        data = self._load_daily_state()
        limit = self._daily_run_limit()
        if limit > 0 and data['runs'] < limit:
            logger.info(
                '冬之塔在深度 %s 重复 %d 次未通关，触发自动重新开始 (今日 %d/%d 局)',
                depth, MAX_FRONTIER_DEATHS, data['runs'] + 1, limit,
            )
            state['want_restart'] = True
            state['restart_reason'] = 'floor_fail'
            state['frontier_deaths'] = 0
            return True
        logger.info(
            '冬之塔在深度 %s 重复 %d 次未通关，今日重开次数已达上限 (%d/%d)，保留进度并结算观测者之魂',
            depth, MAX_FRONTIER_DEATHS, data['runs'], limit,
        )
        return False

    def run(self):
        self._wt_progress_meta = None
        self.ui_ensure(page_resonance_activity, skip_first_screenshot=False)
        if not self._open_winter_tower_hub():
            logger.info('冬之塔活动页签未出现，跳过本次任务')
            self.ui_goto_main()
            self.config.task_delay(server_update=True)
            return

        self._report_progress({}, 'entering', '正在进入冬之塔', force=True)
        entry = self._enter_winter_tower()
        if isinstance(entry, tuple) and entry[0] == 'no_clarity':
            logger.info('冬之塔开启新棋局澄明度不足，%d 分钟后重试', entry[1])
            self._report_progress({}, 'paused', f'澄明度不足，{entry[1]} 分钟后重试', force=True)
            self.ui_goto_main()
            self.config.task_delay(minute=entry[1])
            return

        result = self._run_tower_loop()
        if isinstance(result, tuple) and result[0] == 'no_clarity':
            self._exit_tower()
            logger.info('冬之塔澄明度不足，已结算退出，%d 分钟后继续', result[1])
            self.ui_goto_main()
            self.config.task_delay(minute=result[1])
            return

        if result == 'stalled':
            # Keep the frame that caused the stall before BACK replaces it with the settlement.
            try:
                self.device.save_screenshot(genre='winter_tower_stalled', interval=0)
            except OSError as exc:
                logger.warning('冬之塔受阻截图保存失败: %s', exc)
        self._exit_tower()
        if result == 'stalled' and getattr(self, '_wt_stall_depth', None):
            self._record_floor_failure(self._wt_stall_depth)
        self.ui_goto_main()
        if result == 'stalled':
            self.config.task_delay(minute=15)
            raise TaskFailed('冬之塔棋盘推进受阻，已保存进度并结算观测者之魂')
        if result == 'yield':
            self.config.task_delay(minute=1)
            return
        self.config.task_delay(server_update=True)

    def _open_winter_tower_hub(self):
        """Select 冬之塔 in Activity Center; return False if the event tab is absent."""
        if self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET):
            return True
        retry = Timer(2)
        for _ in self.loop(timeout=10, skip_first=True):
            if self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET):
                return True
            pos = find_winter_tower_tab(self.device.image)
            if self.appear(assets.ACTIVITY_LIMITED_TAB, offset=OFFSET) and pos is not None and retry.reached():
                cx, cy = pos
                self.device.click(_box_button((cx - 40, cy - 15, cx + 40, cy + 15), 'WINTER_TOWER_TAB'))
                retry.reset()
        return self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET)

    def _in_tower_screen(self):
        return (
            self.appear(assets.WINTER_TOWER_BACK, offset=OFFSET)
            or match_winter_tower_back(self.device.image)
            or self.appear(assets.WINTER_TOWER_DEATH_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_MAGIC_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_EQUIP_COMPARE, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_SPELL_CHOOSE, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_ITEMS_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_SETTINGS_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_SETTLE_CONFIRM, offset=OFFSET)
            or combat_state(self.device.image) is not None
            or detect_bottom_dialog(self.device.image)
            or detect_top_dialog(self.device.image)
            or detect_generic_pink_modal(self.device.image) is not None
        )

    def _handle_clarity_if_shown(self):
        """Handle standard Clarity prompt/recovery. Return None if not shown, True if recovered, or wait minutes."""
        if not (
            self.appear(assets.CLARITY_PROMPT, offset=OFFSET)
            or self.appear(assets.CLARITY_RECOVERY_CHECK, offset=OFFSET)
        ):
            return None
        mode = getattr(self.config, 'ResonanceWinterTower_UseClarityItem', 'none')
        if handle_clarity_recovery(self, mode, needed=CLARITY_COST_NEW_RUN):
            self.device.stuck_record_clear()
            return True
        return compute_clarity_wait_minutes(None, cost=CLARITY_COST_NEW_RUN)

    def _enter_winter_tower(self):
        """Tap 进入冬之塔 and wait out loading (`星阶正在浮现……`) until the dungeon board is ready."""
        retry = Timer(2.5)
        loading_timer = Timer(45).start()
        for _ in self.loop(timeout=60, skip_first=True):
            clarity_res = self._handle_clarity_if_shown()
            if clarity_res is True:
                loading_timer.reset()
                continue
            if isinstance(clarity_res, int):
                if self.appear(assets.CLARITY_PROMPT_CANCEL, offset=OFFSET):
                    self.appear_then_click(assets.CLARITY_PROMPT_CANCEL, offset=OFFSET, interval=1.5)
                return ('no_clarity', clarity_res)
            if self.appear(assets.WINTER_TOWER_LOADING, offset=(10, 10)):
                self.device.stuck_record_clear()
                if loading_timer.reached():
                    raise GameStuckError('Resonance Winter Tower loading screen timed out')
                continue
            if self._in_tower_screen():
                return 'entered'
            if self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET) and retry.reached():
                self.device.click(assets.WINTER_TOWER_HUB_CHECK)
                retry.reset()
                loading_timer.reset()
        raise GameStuckError('Resonance Winter Tower did not enter dungeon board')

    def _dismiss_learned_spell(self, modal):
        # A frozen spell preview took 15s to advance to 萨娜的信件 on depth 17.
        self.device.click(_point_button(*modal['right_btn_xy'], name='WT_SPELL_CONTINUE'))  # alas-lint: allow - 学会 title checked by caller
        retry = Timer(2).start()
        delays = iter((5, 9))
        for img in self.loop(skip_first=False, timeout=Timer(20)):
            self.device.stuck_record_clear()
            modal = detect_generic_pink_modal(img)
            if modal is None or not read_modal_title(img, modal).startswith('学会'):
                return
            if retry.reached():
                self.device.click(_point_button(*modal['right_btn_xy'], name='WT_SPELL_CONTINUE'))  # alas-lint: allow - 学会 title still present
                retry = Timer(next(delays, 20)).start()
        raise GameStuckError('冬之塔学会法术弹窗超过 20 秒未关闭')

    def _skip_story(self, img, top):
        # Compare dialogue lettering, ignoring the animated scene behind it.
        roi = img[40:155, 180:1100] if top else img[570:685, 180:1100]
        text = roi[:, :, 1] > 165
        previous = getattr(self, '_wt_skip', None)
        if previous is not None:
            old, wait, retried = previous
            if np.count_nonzero(old != text) < 300:
                if not wait.reached():
                    return
                if retried:
                    raise GameStuckError('冬之塔跳过剧情后对话长时间未变化')
            else:
                previous = None
        logger.info('冬之塔剧情对话: 点击跳过剧情')
        self.device.click_record_clear()
        self.device.click(_box_button(STORY_SKIP_BOX, 'WT_STORY_SKIP'))  # alas-lint: allow - has_story_skip_button checked by caller
        self._wt_skip = (text, Timer(15 if previous else 2).start(), bool(previous))

    def _exit_tower(self):
        """Back out of Winter Tower cleanly via `←` -> `本次结算 / 确认返回` to bank 观测者之魂."""
        settle_wait = getattr(self, '_wt_settle_wait', None)
        settle_clicks = int(settle_wait is not None)
        retry = Timer(1.5)
        exit_menu_dismissed = False
        keep_clicks = 0
        back_clicks = 0
        for _ in self.loop(timeout=35):
            self.device.stuck_record_clear()
            if (
                self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET)
                or self.appear(assets.ACTIVITY_LIMITED_TAB, offset=OFFSET)
            ):
                return True
            if settle_wait is not None and not settle_wait.reached():
                continue
            if self.appear(assets.CLARITY_PROMPT_CANCEL, offset=OFFSET):
                self.appear_then_click(assets.CLARITY_PROMPT_CANCEL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_SETTLE_CONFIRM, offset=(15, 35)):
                if settle_clicks < 2 and (not settle_clicks or retry.reached()):
                    self.device.click(_settlement_button(detect_generic_pink_modal(self.device.image)))
                    settle_clicks += 1
                    retry.reset()
                continue
            if self.appear(assets.WINTER_TOWER_DEATH_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_DEATH_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_MAGIC_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_MAGIC_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_ITEMS_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_ITEMS_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_SETTINGS_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_SETTINGS_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_EQUIP_COMPARE, offset=OFFSET):
                if retry.reached() and keep_clicks < 2:
                    self.device.click(_box_button(EQUIP_KEEP_BOX, 'WT_EQUIP_KEEP'))
                    keep_clicks += 1
                    retry.reset()
                continue
            if self.appear(assets.WINTER_TOWER_ALTAR_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_ALTAR_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_BOSS_WARN, offset=OFFSET) and retry.reached():
                self.device.click(_box_button(BOSS_WARN_CANCEL_BOX, 'WT_BOSS_CANCEL'))
                retry.reset()
                continue
            if self.appear(assets.WINTER_TOWER_LETHAL_WARN, offset=OFFSET) and retry.reached():
                self.device.click(_box_button(LETHAL_CANCEL_BOX, 'WT_LETHAL_CANCEL'))
                retry.reset()
                continue
            ci_modal = detect_combat_items_modal(self.device.image)
            if ci_modal is not None and retry.reached():
                self.device.click(_point_button(*ci_modal['leave_xy'], name='WT_COMBAT_ITEM_LEAVE'))  # alas-lint: allow - guarded by detect_combat_items_modal
                retry.reset()
                continue
            if has_ending_screen(self.device.image) and retry.reached():
                self.device.click(_box_button(ENDING_BACK_BOX, 'WT_ENDING_BACK'))  # alas-lint: allow - guarded by has_ending_screen
                retry.reset()
                continue
            if has_story_skip_button(self.device.image):
                self._skip_story(self.device.image, detect_top_dialog(self.device.image))
                continue
            self._wt_skip = None
            if (detect_bottom_dialog(self.device.image) or detect_top_dialog(self.device.image)) and retry.reached():
                box = TOP_DIALOG_TAP_BOX if detect_top_dialog(self.device.image) else BOTTOM_DIALOG_TAP_BOX
                self.device.click_record_clear()
                self.device.click(_box_button(box, 'WT_DIALOG_DISMISS'))  # alas-lint: allow - guarded by detect_bottom_dialog/detect_top_dialog
                retry.reset()
                continue
            modal = detect_generic_pink_modal(self.device.image)
            if modal is not None:
                if not retry.reached():
                    continue
                title = re.sub(r'[^\u4e00-\u9fff]+', '', read_modal_title(self.device.image, modal))
                if title.startswith('学会'):
                    self._dismiss_learned_spell(modal)
                elif '装备比较' in title:
                    if keep_clicks < 2:
                        self.device.click(_point_button(*modal['right_btn_xy'], name='WT_EQUIP_KEEP'))  # alas-lint: allow - verified equipment comparison
                        keep_clicks += 1
                elif '结算' in title:
                    if settle_clicks >= 2:
                        continue
                    self.device.click(_settlement_button(modal, 'WT_SETTLE_CENTER'))  # alas-lint: allow - verified settlement title
                    settle_clicks += 1
                elif any(k in title for k in ('难度', '开启', '重新')):
                    self.device.click(_box_button(DIFFICULTY_CANCEL_BOX, 'WT_EXIT_CANCEL'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif settle_clicks and (not title or any(k in title for k in ('本次', '结', '算'))):
                    continue
                else:
                    self.device.click(_point_button(*modal['right_btn_xy'], name='WT_MODAL_EXIT'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                retry.reset()
                continue
            keep_clicks = 0
            # Top-left Back is disabled during active combat; finish any active combat turn first
            cst = combat_state(self.device.image)
            if cst == 'animating':
                continue
            if cst == 'ready':
                if retry.reached():
                    self.device.click_record_clear()
                    box = COMBAT_BREAK_BOX if is_break_active(self.device.image) else COMBAT_SLASH_BOX
                    self.device.click(_box_button(box, 'WT_EXIT_FINISH_COMBAT'))  # alas-lint: allow - guarded by combat_state == 'ready'
                    retry.reset()
                continue
            # Dismiss any open board floating menu before clicking top-left Back.
            # Mandatory 1-row menus (e.g. `['接受挑战']`) have no `离开` and cannot be closed by
            # clicking outside, so try dismiss at most once before clicking `WINTER_TOWER_BACK`.
            menu = detect_floating_menu(self.device.image)
            if menu is not None and menu['rows'] and retry.reached():
                opts = read_floating_menu_options(self.device.image, menu)
                leave_idx = next((i for i, o in enumerate(opts) if '离开' in o or '高开' in o or '取消' in o), -1)
                if 0 <= leave_idx < len(menu['rows']):
                    cx, cy = menu['rows'][leave_idx]
                    self.device.click(_point_button(cx, cy, 'WT_EXIT_MENU_LEAVE'))  # alas-lint: allow - guarded by detect_floating_menu
                    retry.reset()
                    continue
                if not exit_menu_dismissed:
                    exit_menu_dismissed = True
                    self.device.click(_box_button((1030, 82, 1140, 108), 'WT_EXIT_MENU_DISMISS'))  # alas-lint: allow - guarded by detect_floating_menu
                    retry.reset()
                    continue
                if back_clicks and len(opts) == 1 and '挑战' in opts[0]:
                    continue
            if self.appear(assets.WINTER_TOWER_BACK, offset=OFFSET) or match_winter_tower_back(self.device.image):
                if retry.reached():
                    back_clicks += 1
                    if back_clicks > 4:
                        raise GameStuckError('Resonance Winter Tower board input unresponsive (BACK did not open settle modal)')
                    self.device.click(assets.WINTER_TOWER_BACK)
                    retry.reset()
                continue
        raise GameStuckError('Resonance Winter Tower did not return to event hub')

    def _track_equipped_weapon(self, state, weapon_name, replaced=''):
        changed = False
        detour_done = False
        if '勇剑' in weapon_name:
            changed = (not state.get('has_vorpal')) or (not state.get('vorpal_ur'))
            detour_done = bool(state.get('want_forge_depth5'))
            state['has_vorpal'] = True
            state['vorpal_ur'] = True
            state['want_forge_depth5'] = False
        elif any(k in weapon_name for k in ('沃帕尔', '沃柏尔', '帕尔之', '柏尔之')):
            changed = not state.get('has_vorpal')
            state['has_vorpal'] = True
        elif any(k in replaced for k in ('沃帕尔', '沃柏尔', '帕尔之', '柏尔之')):
            changed = True
            detour_done = bool(state.get('want_forge_depth5'))
            state['has_vorpal'] = False
            state['vorpal_ur'] = False
            state['want_forge_depth5'] = False
        if '尼禄之盾' in weapon_name:
            changed = changed or (not state.get('has_nero_shield')) or (not state.get('nero_shield_done'))
            detour_done = detour_done or bool(state.get('want_nero_depth15'))
            state['has_nero_shield'] = True
            state['nero_shield_done'] = True
            state['want_nero_depth15'] = False
        if detour_done:
            self._reset_bonfires_for_detour(state)
        if changed:
            self._save_run_memory(state)

    def _forge_target_depth(self, state):
        if isinstance(state.get('forge_depth'), int):
            return state['forge_depth']
        if state.get('forge_depth5_missing'):
            if (state.get('deepest_depth') or 0) >= 13:
                return 13
            if (state.get('deepest_depth') or 0) >= 11 and 11 in state.get('npc_pos', {}) and not state.get('forge_depth11_missing'):
                return 11
        return 5

    def _defer_gear_detour(self, state, goal, consume_retry=True):
        """Retry an optional trip after advancing the frontier; real failures stop after 1 retry."""
        retries = state.setdefault('detour_retry_depths', {})
        failed = state.setdefault('detour_failed_goals', set())
        frontier = state.get('deepest_depth') or state.get('current_depth') or 1
        next_depth = frontier + 1 if frontier < 28 else None
        if not consume_retry:
            if not (goal in retries and retries[goal] is None):
                retries[goal] = next_depth
        elif goal not in failed:
            failed.add(goal)
            retries[goal] = next_depth
        else:
            retries[goal] = None
        state[goal] = False
        self._reset_bonfires_for_detour(state)
        logger.info('冬之塔暂停装备折返 %s，重试条件: %s', goal,
                    '抵达深度 %d' % retries[goal] if retries[goal] else '本局不再折返')
        self._save_run_memory(state)

    def _record_tower_death(self, state):
        if state.get('death_counted'):
            return
        state['death_counted'] = True
        if state.get('want_d7_boss') and state.get('current_depth') == 7:
            logger.warning('冬之塔深度 7 隐藏首领挑战失败，返回高层')
            self._defer_gear_detour(state, 'want_d7_boss')
            return
        state['frontier_deaths'] += 1
        logger.info('冬之塔格林阵亡 (前沿第 %d 次)，返回篝火满血复活', state['frontier_deaths'])
        self._report_progress(state, 'reviving', f"阵亡返回篝火复活（前沿第 {state['frontier_deaths']} 次）", force=True)

    def _handle_candy_exchange(self, state, img, modal, title):
        # A resumed modal can precede the first validated board and its saved purchase guard.
        can_buy = (
            ('糖果兑换' in title or ('白鸦' in title and '糖' in title))
            and state.get('current_depth') == 15
            and 15 in state.get('restored_floors', ())
            and not state.get('nero_exchange_submitted') and not state.get('has_nero_shield')
        )
        xy = find_exchange_row(img) if can_buy else None
        if xy is not None:
            state['exchange_scrolls'] = 0
            state['nero_exchange_submitted'] = True
            if self._save_run_memory(state):
                logger.info('冬之塔糖果兑换: 提交尼禄之盾 UR，等待核实装备')
                self.device.click(_point_button(*xy, name='WT_EXCHANGE_BUY'))  # alas-lint: allow - verified candy row
                return
            logger.warning('冬之塔无法保存兑换记录，跳过本局糖果兑换')
        elif can_buy and state.get('exchange_scrolls', 0) < 12 and not state.get('same_modal_clicks'):
            state['exchange_scrolls'] = state.get('exchange_scrolls', 0) + 1
            if hasattr(self.device, 'click_record_remove'):
                self.device.click_record_remove('WT_EXCHANGE_SCROLL')
            logger.info('冬之塔糖果兑换: 向下滚动查找尼禄之盾 (%d/12)', state['exchange_scrolls'])
            self.device.swipe((700, 480), (700, 220), duration=0.45, name='WT_EXCHANGE_SCROLL')
            return
        if state.get('want_nero_depth15'):
            if state.get('nero_exchange_submitted') or state.get('has_nero_shield'):
                state['want_nero_depth15'] = False
                self._reset_bonfires_for_detour(state)
            else:
                self._defer_gear_detour(state, 'want_nero_depth15')
        state['exchange_scrolls'] = 0
        self.device.click(_point_button(*modal['right_btn_xy'], name='WT_EXCHANGE_LEAVE'))  # alas-lint: allow - verified exchange modal

    def _confirm_equipment(self, state, img, retry=False, ring=None):
        pending = state.pop('pending_equip', None)
        recheck = state.pop('ring_recheck', None)
        state.pop('equip_pair', None)
        state['equip_same_tries'] = 0
        if pending is None:
            return
        old, new, icon, before = pending
        after = equipped_slot_scores(img, icon, new)
        rechecked = state.pop('equip_rechecked', False)
        matched = any(score >= 0.80 and score > prev + 0.10 for prev, score in zip(before, after))
        if not matched:
            changed = ordinary_ring_changed(state.get('ring_before'), ring, old, new)
            if retry and not rechecked:
                if changed:
                    state['ring_recheck'] = ring
                state['pending_equip'] = pending
                state['equip_rechecked'] = True
                return False
            if not (changed and recheck and ring[0] == recheck[0]
                    and np.mean(np.abs(ring[1].astype(np.int16) - recheck[1])) < 8):
                logger.warning('冬之塔未确认装备栏变化，保留原装备记录 (%s -> %s, 匹配 %.2f)', old, new, max(after))
                return
            logger.info('冬之塔两帧核实戒指栏和攻防变化: %s -> %s', old, new)
            state['frontier_deaths'] = 0
            if new == '终稿之戒':
                state['has_draft_ring'] = True
                self._save_run_memory(state)
            return
        state['frontier_deaths'] = 0
        if new == '终稿之戒':
            state['has_draft_ring'] = True
            self._save_run_memory(state)
        self._track_equipped_weapon(state, new, replaced=old)
        logger.info('冬之塔装备栏已核实换装: %s -> %s', old, new)

    def _handle_equip_compare(self, state, img, modal=None):
        """Record a proposed swap only until a fresh HUD confirms the new icon."""
        modal = modal if modal is not None else detect_generic_pink_modal(img)
        equip, l_name, r_name = evaluate_equip_comparison(img, modal=modal)
        if (state.get('d7_boss_defeated') and state.get('inspect_after_menu') == (7, (2, 6), False)
                and any(k in r_name for k in ('之戒', '稿之戒'))):
            r_name = '终稿之戒'
        pair = (l_name, r_name)
        if state.get('equip_pair') == pair:
            if state['equip_same_tries'] >= 1:
                logger.warning('冬之塔仍是同一装备比较窗口，停止重复点击')
                return False
            state['equip_same_tries'] += 1
            # A retry must not turn a previous keep decision into a swap.
            equip = equip and bool(state.get('pending_equip'))
        else:
            self._confirm_equipment(state, img)
            state['equip_pair'] = pair
        if equip:
            if not state.get('pending_equip'):
                icon = comparison_icon(img, modal).copy()
                state['pending_equip'] = (l_name, r_name, icon, equipped_slot_scores(img, icon, r_name))
                logger.info('冬之塔装备比较: %s -> %s (等待核实)', l_name or '?', r_name or '?')
            if modal is not None:
                self.device.click(_point_button(*modal['left_btn_xy'], name='WT_EQUIP_NEW'))  # alas-lint: allow - guarded by caller modal check
            else:
                self.device.click(_box_button(EQUIP_NEW_BOX, 'WT_EQUIP_NEW'))  # alas-lint: allow - guarded by WINTER_TOWER_EQUIP_COMPARE in caller
        else:
            state.pop('pending_equip', None)
            self._track_equipped_weapon(state, l_name)
            logger.info('冬之塔装备比较: 保留 %s (拒绝 %s)', l_name or '?', r_name or '?')
            if modal is not None:
                self.device.click(_point_button(*modal['right_btn_xy'], name='WT_EQUIP_KEEP'))  # alas-lint: allow - guarded by caller modal check
            else:
                self.device.click(_box_button(EQUIP_KEEP_BOX, 'WT_EQUIP_KEEP'))  # alas-lint: allow - guarded by WINTER_TOWER_EQUIP_COMPARE in caller

    def _handle_magic_modal(self, state):
        """Inspect castable spells inside `魔法宝典`, verify damage vs Slash, and cast or close."""
        img = self.device.image
        cctx = state['combat']
        # Magic Codex dims the HUD panels; use the live ratios cached on the combat turn before opening
        hp_r = cctx.get('last_hp_ratio', state.get('last_hp_ratio', 1.0))
        enemy_r = cctx.get('last_enemy_hp_ratio', 1.0)
        cards = scan_magic_cards(img)
        if not cards and not cctx.get('magic_rechecked'):
            cctx['magic_rechecked'] = True
            return
        orbs = cctx.get('last_orbs', 1)
        just_broke = cctx.get('just_broke', False)
        tough = cctx.get('is_boss', False) or enemy_r > 0.35 or cctx['turn_count'] >= 4

        selected = cctx.get('selected_card')
        if selected is not None or not cards:
            cctx.pop('magic_pending', None)
        if selected is not None and cards:
            # Verify previewed spell damage against normal Slash before committing non-utility spells
            magic_dmg = read_magic_damage(img)
            slash_dmg = cctx.get('slash_dmg')
            is_utility = selected['heal'] > 5 or selected['shield'] > 30 or selected['thumbs'] > 50
            cctx['selected_card'] = None
            if (not is_utility) and magic_dmg is not None and slash_dmg == 0 and magic_dmg <= 0:
                logger.info('冬之塔法术预览伤害为 0（免疫），改用回避/防御推进回合')
                cctx['last_no_spell_orbs'] = orbs
                self.device.click(assets.WINTER_TOWER_MAGIC_MODAL)  # alas-lint: allow - guarded by WINTER_TOWER_MAGIC_MODAL in caller
                return
            if (not is_utility) and (not just_broke) and (not cctx.get('slash_disabled')) and magic_dmg is not None and slash_dmg is not None and slash_dmg > 0 and magic_dmg < int(slash_dmg * 1.05):
                logger.info('冬之塔法术预览伤害 %d 低于普攻 %d（抗性），改用普攻', magic_dmg, slash_dmg)
                cctx['last_no_spell_orbs'] = orbs
                self.device.click(assets.WINTER_TOWER_MAGIC_MODAL)  # alas-lint: allow - guarded by WINTER_TOWER_MAGIC_MODAL in caller
                return
            self.device.click(_box_button(MAGIC_CAST_BOX, 'WT_MAGIC_CAST'))  # alas-lint: allow - guarded by WINTER_TOWER_MAGIC_MODAL
            cctx['last_no_spell_orbs'] = -1
            cctx['just_broke'] = False
            return

        cctx['selected_card'] = None
        pick = pick_best_magic_card(
            cards,
            hp_ratio=hp_r,
            enemy_is_tough=tough,
            orb_count=orbs,
            just_broke=just_broke,
            force_cast=(cctx.get('slash_dmg') == 0 or bool(cctx.get('slash_disabled'))),
        )
        if pick is None:
            cctx.pop('magic_pending', None)
            cctx['last_no_spell_orbs'] = orbs
            cctx['just_broke'] = False
            self.device.click(assets.WINTER_TOWER_MAGIC_MODAL)  # alas-lint: allow - guarded by WINTER_TOWER_MAGIC_MODAL in caller
            return
        cctx['selected_card'] = pick
        self.device.click(_point_button(pick['cx'], pick['cy'], f"WT_SPELL_{pick['row']}_{pick['col']}"))  # alas-lint: allow - guarded by WINTER_TOWER_MAGIC_MODAL

    def _handle_combat_turn(self, state):
        """Execute one ready combat turn: Break > critical heal > 0-dmg Defend/Watch > 1.5x Break magic > Defend/Slash."""
        img = self.device.image
        cctx = state['combat']
        cctx['turn_count'] += 1
        cctx.pop('magic_pending', None)
        cctx['selected_card'] = None
        self.device.click_record_clear()
        self.device.stuck_record_clear()

        hp_r = player_hp_ratio(img)
        enemy_r = enemy_hp_ratio(img)
        d_now = ocr_int(img[30:72, 1040:1150])
        if d_now is not None and d_now <= 27:
            state['current_depth'] = d_now
            if state['deepest_depth'] is None or d_now > state['deepest_depth']:
                state['deepest_depth'] = d_now
        state['last_hp_ratio'] = hp_r
        state['pending_fight'] = None
        cctx['last_hp_ratio'] = hp_r
        cctx['last_enemy_hp_ratio'] = enemy_r
        hp_cur = ocr_int(img[250:282, 166:220])
        hp_max = ocr_int(img[254:282, 224:268])
        if hp_cur is not None and hp_max and hp_max > 0 and hp_r > 0.05:
            if abs(hp_cur / float(hp_max) - hp_r) > 0.20:
                hp_cur = int(round(hp_r * hp_max))
        orbs = count_orbs(img)
        cctx['last_orbs'] = orbs
        if (not cctx.get('enemy_name')) or cctx.get('is_mabel_fight'):
            live_name = read_combat_enemy_name(img)
            if live_name:
                cctx['enemy_name'] = live_name
        cur_name = cctx.get('enemy_name') or ''
        body_is_mabel = is_mabel_body_targeted(img)
        if body_is_mabel:
            cctx['is_mabel_fight'] = True
        if cctx.get('is_mabel_fight') and cctx.get('mabel_init_tiles') is None:
            cctx['mabel_init_tiles'] = {
                (r, c): tile_crop(img, r, c).astype(np.int16)
                for r in range(8) for c in range(8)
            }
        is_mabel_target = body_is_mabel
        is_boss = (
            (cctx.get('enemy_hp') or 0) >= 2500
            or cctx['turn_count'] >= 5
            or cctx.get('is_mabel_fight', False)
            or any(k in cur_name for k in ('海尔', '炎魔', '梅丽', '睡眠', '开膛', '鬼武', '古王', '湖栖', '黑山羊', '梅贝', '梅Q', '玛丽', '齐格', '剧作', '剧仨', '洛德'))
        )
        cctx['is_boss'] = is_boss
        combat_hud = {'hp': hp_cur, 'max_hp': hp_max, 'hp_ratio': hp_r, 'orbs': orbs}
        combat_label = '梅贝尔（等待使魔）' if is_mabel_target else (cur_name or ('首领' if is_boss else '怪物'))
        self._report_progress(
            state,
            'fighting',
            f"战斗中 · {combat_label}（第 {cctx['turn_count']} 回合）",
            hud=combat_hud,
        )

        slash_disabled = is_slash_disabled(img)
        cctx['slash_disabled'] = slash_disabled
        slash = None if slash_disabled else read_slash_damage(img)
        if slash is not None:
            cctx['slash_dmg'] = slash

        low_hp = hp_r < (0.48 if is_boss else 0.42) or (hp_r < 0.52 and hp_cur is not None and hp_cur < 150)

        # Mabel boss gimmick: NEVER attack Mabel's body (99999 HP + lethal counter every 8 turns).
        # Defend until she summons an Old God familiar (every 10 turns: 睡眠之神, 湖栖神, 孕育狂气的黑山羊),
        # then tap the summoned familiar tile to switch target and defeat all 3 familiars to win.
        if is_mabel_target:
            if low_hp and not cctx['items_checked_empty']:
                logger.info('冬之塔战斗 T%d: 梅贝尔战 HP=%s (%.0f%%)，打开战斗道具回血', cctx['turn_count'], hp_cur, hp_r * 100)
                cctx['want_watch'] = False
                self.device.click(_box_button(COMBAT_ITEMS_BOX, 'WT_COMBAT_ITEMS'))  # alas-lint: allow - guarded by combat_state == 'ready'
                return
            # If our previous tap failed to switch target away from Mabel (e.g. a killed familiar vacated that tile),
            # blacklist that tile for this cycle so we never loop on an empty spot!
            last_tap = cctx.pop('mabel_last_tap', None)
            bad_taps = cctx.setdefault('mabel_bad_taps', set())
            if last_tap is not None:
                bad_taps.add(last_tap)
            skip_pos = {
                cctx.get('enemy_pos'),
                state.get('last_player_pos'),
                (3, 3), (3, 4), (4, 3), (4, 4), (4, 2), (5, 2),
            } | bad_taps
            fam_pos = find_mabel_familiar_tile(img, cctx.get('mabel_init_tiles'), exclude=skip_pos)
            # Also probe the 3 known Old God spawn anchors (top-left 睡眠之神, top-center 湖栖神, right 黑山羊)
            # in case combat resumed mid-fight or after another familiar already cleared.
            if fam_pos is None:
                anchors = [(1, 1), (1, 4), (4, 6), (2, 1), (2, 4), (4, 5)]
                probe_idx = cctx.get('mabel_probe_idx', 0)
                if probe_idx < len(anchors):
                    for offset in range(len(anchors)):
                        cand = anchors[(probe_idx + offset) % len(anchors)]
                        if cand not in skip_pos:
                            fam_pos = cand
                            cctx['mabel_probe_idx'] = probe_idx + offset + 1
                            break
            if fam_pos is not None:
                fr, fc = fam_pos
                logger.info('冬之塔战斗 T%d: 检测到梅贝尔使魔 %s，点击切换目标击杀使魔', cctx['turn_count'], fam_pos)
                cctx['mabel_wait_turns'] = 0
                cctx['mabel_last_tap'] = fam_pos
                self.device.click(_box_button(tile_box(fr, fc), f'WT_MABEL_FAMILIAR_{fr}_{fc}'))  # alas-lint: allow - guarded by combat_state == 'ready'
                return
            # All candidates checked and still targeting Mabel -> wait for next 10-turn summon by defending
            cctx['mabel_wait_turns'] = cctx.get('mabel_wait_turns', 0) + 1
            if cctx['mabel_wait_turns'] % 4 == 0:
                bad_taps.clear()
                cctx['mabel_probe_idx'] = 0
            logger.info('冬之塔战斗 T%d: 面对梅贝尔本体禁止攻击，防御等待召唤使魔 (等待 %d 回合)', cctx['turn_count'], cctx['mabel_wait_turns'])
            self.device.click(_box_button(COMBAT_DEFEND_BOX, 'WT_COMBAT_DEFEND'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return
        # Successfully switched off Mabel onto a familiar: reset failed-tap memory for the next summon
        if cctx.get('is_mabel_fight'):
            cctx.pop('mabel_last_tap', None)
            cctx.pop('mabel_bad_taps', None)
            cctx['mabel_probe_idx'] = 0

        if cctx.get('wine_cd', 0) > 0:
            cctx['wine_cd'] -= 1
        if hp_r >= 0.30:
            cctx['lethal_saves'] = 0
            cctx['defended_once'] = False
        if is_break_active(img):
            logger.info('冬之塔战斗 T%d: 触发金色击溃', cctx['turn_count'])
            cctx['just_broke'] = True
            cctx['defended_once'] = False
            cctx['lethal_saves'] = 0
            self.device.click(_box_button(COMBAT_BREAK_BOX, 'WT_COMBAT_BREAK'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        if low_hp and (enemy_r > 0.12 or slash == 0 or hp_r < 0.25) and not cctx['items_checked_empty']:
            logger.info('冬之塔战斗 T%d: HP=%s (%.0f%%)，打开战斗道具回血', cctx['turn_count'], hp_cur, hp_r * 100)
            cctx['want_watch'] = False
            cctx['want_wine'] = False
            self.device.click(_box_button(COMBAT_ITEMS_BOX, 'WT_COMBAT_ITEMS'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        if cctx.get('try_defend'):
            cctx['try_defend'] = False
            cctx['defended_once'] = True
            cctx['just_broke'] = False
            logger.info('冬之塔战斗 T%d: 致命风险改用主动防御减伤', cctx['turn_count'])
            self.device.click(_box_button(COMBAT_DEFEND_BOX, 'WT_COMBAT_DEFEND'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        if cctx.get('try_dodge'):
            cctx['try_dodge'] = False
            cctx['just_broke'] = False
            logger.info('冬之塔战斗 T%d: 致命风险改用回避规避伤害', cctx['turn_count'])
            self.device.click(_box_button(COMBAT_DODGE_BOX, 'WT_COMBAT_DODGE'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        # Mirror-shield / invulnerable bosses (e.g. Depth 22 古王): Slash deals 0 while Break is on cooldown
        if slash == 0:
            if not cctx['watch_checked_empty']:
                cctx['want_watch'] = True
                cctx['want_wine'] = False
                logger.info('冬之塔战斗 T%d: 斩击伤害为0，检查兔子的怀表重置击溃', cctx['turn_count'])
                self.device.click(_box_button(COMBAT_ITEMS_BOX, 'WT_COMBAT_ITEMS'))  # alas-lint: allow - guarded by combat_state == 'ready'
                return
            if orbs > 0 and orbs != cctx['last_no_spell_orbs']:
                logger.info('冬之塔战斗 T%d: 斩击伤害为0，改用魔法造成伤害 (宝珠=%d)', cctx['turn_count'], orbs)
                cctx['magic_pending'] = True
                cctx['magic_rechecked'] = False
                self.device.click(_box_button(COMBAT_MAGIC_BOX, 'WT_COMBAT_MAGIC'))  # alas-lint: allow - guarded by combat_state == 'ready'
                return
            cctx['just_broke'] = False
            if '古王' in cur_name:
                logger.info('冬之塔战斗 T%d: 古王镜剑保护且击溃冷却中，改用回避避免破防', cctx['turn_count'])
                self.device.click(_box_button(COMBAT_DODGE_BOX, 'WT_COMBAT_DODGE'))  # alas-lint: allow - guarded by combat_state == 'ready'
                return
            logger.info('冬之塔战斗 T%d: 斩击伤害为0且击溃冷却中，主动防御减伤', cctx['turn_count'])
            self.device.click(_box_button(COMBAT_DEFEND_BOX, 'WT_COMBAT_DEFEND'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        # Drink 海兰里斯酒 (permanent 5 uses/fight: 2 consecutive actions before enemy counterattacks) on major bosses.
        is_major_boss = is_boss and (
            (cctx.get('enemy_hp') or 0) >= 10000
            or cctx['turn_count'] >= 6
            or any(k in cur_name for k in ('齐格', '剧作', '剧仨', '洛德'))
        )
        if (
            is_major_boss
            and (state.get('deepest_depth') or 0) >= state.get('wine_recheck_depth', 0)
            and not cctx.get('wine_empty')
            and cctx.get('wine_used', 0) < 5
            and cctx.get('wine_cd', 0) <= 0
            and enemy_r > 0.12
            and hp_r >= 0.22
            and (cctx['just_broke'] or orbs >= 4 or cctx['turn_count'] >= 8)
        ):
            logger.info('冬之塔战斗 T%d: 尝试饮用海兰里斯酒获取连续行动', cctx['turn_count'])
            cctx['want_wine'] = True
            cctx['wine_rechecked'] = False
            cctx['want_watch'] = False
            self.device.click(_box_button(COMBAT_ITEMS_BOX, 'WT_COMBAT_ITEMS'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        # On bosses, hoard orbs to >= 5 for high-tier multi-orb spells; on regular mobs, 1-orb finishers suffice.
        want_magic = (
            orbs > 0
            and orbs != cctx['last_no_spell_orbs']
            and (
                (slash_disabled or orbs >= 5 or (hp_r < 0.55 and orbs >= 2))
                if is_boss
                else (slash_disabled or cctx['just_broke'] or hp_r < 0.65 or orbs >= 5 or enemy_r > 0.35)
            )
        )
        if want_magic:
            cctx['magic_pending'] = True
            cctx['magic_rechecked'] = False
            self.device.click(_box_button(COMBAT_MAGIC_BOX, 'WT_COMBAT_MAGIC'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        cctx['just_broke'] = False
        if slash_disabled:
            logger.info('冬之塔战斗 T%d: 普攻被封印，改用回避推进回合', cctx['turn_count'])
            self.device.click(_box_button(COMBAT_DODGE_BOX, 'WT_COMBAT_DODGE'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return
        self.device.click(_box_button(COMBAT_SLASH_BOX, 'WT_COMBAT_SLASH'))  # alas-lint: allow - guarded by combat_state == 'ready'

    def _active_warp_target(self, state):
        key_req = state.get('want_key_shop')
        if key_req and key_req.get('blocking'):
            return key_req.get('depth', 1)
        if state.get('want_forge_depth5'):
            return self._forge_target_depth(state)
        if state.get('want_nero_depth15'):
            return 15
        if state.get('want_d7_boss'):
            cur_d = state.get('current_depth') or 0
            return 8 if cur_d > 8 else 7
        if state.get('want_restock_depth5'):
            return 5
        if key_req:
            return key_req.get('depth', 1)
        if state.get('want_restock_depth1'):
            return 1
        return None

    def _pick_needed_shop_key(self, state, fmem, depth, hud, blocking=False):
        """Select a shoppable missing key (`bronze` / `master`) needed by a locked door or chest on `fmem`."""
        locked = fmem.get('locked_doors', set())
        if not locked:
            return None
        locked_chests = fmem.get('locked_chests', set())
        exhausted = state.setdefault('key_shop_exhausted', set())
        max_d = max(depth or 0, state.get('deepest_depth') or 0)
        raw_soul = hud.get('soul') or 0
        avail_soul = raw_soul if blocking else _shop_budget(state, raw_soul)
        keys_now = hud.get('keys') or {}
        key_shop_depths = state.setdefault('key_shop_depths', {1})
        cands = []
        for pos, req in fmem.get('lock_keys', {}).items():
            if pos not in locked or not req:
                continue
            k, n = req
            if k not in _SHOP_KEYS or k in exhausted:
                continue
            spec = _SHOP_KEYS[k]
            if max_d < spec['unlock_depth']:
                continue
            need = max(1, int(n))
            have = keys_now.get(k)
            if have is None:
                lk_map = state.get('last_keys')
                have = (lk_map.get(k, 0) if isinstance(lk_map, dict) else 0) or 0
            if have >= need or avail_soul < spec['cost']:
                continue
            is_chest = pos in locked_chests
            # Prefer hard-blocking doors over chests, then cheaper keys (bronze before master).
            cands.append((is_chest, spec['cost'], need, k))
        if not cands:
            return None
        cands.sort()
        _, _, need, k = cands[0]
        shop_depth = depth if depth in key_shop_depths else 1
        return {
            'key': k,
            'target_count': need,
            'depth': shop_depth,
            'blocking': bool(blocking),
        }

    def _reset_bonfires_for_detour(self, state):
        for fm in state.get('floors', {}).values():
            for bpos, bkind in list(fm.get('tiles', {}).items()):
                if bkind == 'bonfire_lit':
                    fm.get('done', set()).discard(bpos)
            lay = fm.get('layout') or ''
            if len(lay) == 64:
                for idx, ch in enumerate(lay):
                    if ch == 'B':
                        fm.get('done', set()).discard((idx // 8, idx % 8))

    def _record_last_keys(self, state, hud):
        keys = hud.get('keys') or {}
        last = state.get('last_keys')
        if not isinstance(last, dict):
            last = {}
            state['last_keys'] = last
        for k, v in keys.items():
            if v is not None:
                last[k] = v

    def _handle_floating_menu(self, state, menu):
        """Parse and act on a board floating action menu, updating floor memory."""
        img = self.device.image
        state.pop('loot_modal_guard', None)
        state.pop('loot_chain_left', None)
        state['menu_tries'] = state.get('menu_tries', 0) + 1
        if state['menu_tries'] > 3:
            return None
        options = read_floating_menu_options(img, menu)
        encounter = read_encounter_info(img)
        if '酒' in (encounter.get('text') or ''):
            state.pop('wine_recheck_depth', None)
        # During fade-in, 接受挑战 can read as 接受挑s. Recheck before latching a refusal.
        if (state['menu_tries'] == 1 and len(options) == 1 and '挑战' not in options[0]
                and '梅丽菲利亚' in (encounter.get('name') or '')):
            return 0.45
        hud = read_hud_stats(img)
        self._record_last_keys(state, hud)
        state['last_hp_ratio'] = hud['hp_ratio']
        if hud.get('soul') is not None:
            state['last_soul'] = hud['soul']
        cached_hud = state.setdefault('last_hud', {})
        for key in ('hp', 'max_hp', 'atk', 'def', 'soul', 'obs_soul', 'orbs', 'hp_ratio'):
            if hud.get(key) is not None:
                cached_hud[key] = hud[key]
        depth = state['current_depth']
        if depth is None and state.get('pending_target') is None:
            leave_idx = next((i for i, o in enumerate(options) if '离开' in o or '高开' in o or '取消' in o), -1)
            if leave_idx < 0 and len(options) >= 2 and options[-1].strip() in ('开', '离', '高'):
                leave_idx = len(options) - 1
            if 0 <= leave_idx < len(menu['rows']):
                cx, cy = menu['rows'][leave_idx]
                self.device.click(_point_button(cx, cy, name=f'WT_MENU_ROW_{leave_idx}'))  # alas-lint: allow - guarded by detect_floating_menu
                return 0.8
            # Un-dismissable 1-row mandatory story ambush (e.g. Depth 2/12 梅丽菲利亚): adopt HUD depth and handle normally.
            if len(options) == 1 and '挑战' in options[0] and hud.get('depth') and (
                encounter.get('is_enemy') or '梅丽菲利亚' in (encounter.get('name') or '')
            ):
                depth = hud['depth']
                state['current_depth'] = depth
            else:
                self.device.click(_box_button((1030, 82, 1140, 108), 'WT_MENU_DISMISS'))  # alas-lint: allow - guarded by detect_floating_menu
                return 0.8
        if depth is None or (hud['depth'] and hud['depth'] != depth):
            # A menu overlapped the floor transition (e.g. accidental bonfire tap right after warping);
            # actively dismiss it so `_step_board_explore` can advance `current_depth` instead of spinning.
            leave_idx = next((i for i, o in enumerate(options) if '离开' in o or '高开' in o or '取消' in o), -1)
            if leave_idx < 0 and len(options) >= 2 and options[-1].strip() in ('开', '离', '高'):
                leave_idx = len(options) - 1
            if 0 <= leave_idx < len(menu['rows']):
                cx, cy = menu['rows'][leave_idx]
                self.device.click(_point_button(cx, cy, name=f'WT_MENU_ROW_{leave_idx}'))  # alas-lint: allow - guarded by detect_floating_menu
            else:
                self.device.click(_box_button((1030, 82, 1140, 108), 'WT_MENU_DISMISS'))  # alas-lint: allow - guarded by detect_floating_menu
            state['pending_target'] = None
            return 0.8
        fmem = state['floors'].setdefault(depth, _new_floor_mem())
        pend = state['pending_target']
        pend_pos = (pend[0], pend[1]) if pend else None
        pend_reason = pend[2] if pend else ''
        if pend_pos is not None and encounter.get('text'):
            state['last_enc_text'] = encounter['text']
            state['last_enc_pos'] = pend_pos
        hud['bag_stock'] = state.get('bag_stock')
        allow_risky = pend_reason == 'fight_boss_or_gatekeeper'
        if state['frontier_deaths'] >= 1 and pend_reason == 'fight_boss_or_gatekeeper' and hud.get('hp_ratio', 1.0) < 0.80:
            allow_risky = False

        # Track NPC position dynamically for later Forge (Depth 5/13), White Crow (Depth 15), or Key Shop (Depth 1) detours
        is_npc_menu = any(k in opt for opt in options for k in ('交谈', '研修', '购买', '锻造', '兑换'))
        if is_npc_menu and pend_pos is not None and depth is not None:
            state.setdefault('npc_pos', {})[depth] = pend_pos
        if depth in (5, 11, 13) and any('锻造' in opt for opt in options):
            cur_fd = state.get('forge_depth')
            if depth == 5 or (depth == 11 and cur_fd != 5) or (depth == 13 and cur_fd not in (5, 11)):
                state['forge_depth'] = depth

        soul = _shop_budget(state, hud.get('soul') or 0)
        max_d = max(depth or 0, state['deepest_depth'] or 0)
        potion_cap = 15
        big_cap = 12
        want_forge = bool(
            (state.get('want_forge_depth5') and depth == self._forge_target_depth(state))
            or (
                state.get('has_vorpal')
                and not state.get('vorpal_ur')
                and (hud.get('soul') or 0) >= VORPAL_FORGE_SOUL_TARGET
            )
        )
        want_potions = bool(soul >= 30 and state.get('shop_potions_bought', 0) < potion_cap)
        want_big_potions = bool(max_d >= 5 and soul >= 60 and state.get('shop_big_potions_bought', 0) < big_cap)
        want_key_here = bool(state.get('want_key_shop') and state['want_key_shop'].get('depth') == depth)
        want_shop = bool(
            not (depth == 27 and state.get('depth27_shop_done'))
            and (
                want_key_here
                or (state.get('want_restock_depth1') and depth == 1)
                or (state.get('want_restock_depth5') and depth == 5)
                or want_potions
                or want_big_potions
                or _can_buy_hp(state, soul)
            )
        )
        allow_free_train = (depth or 0) not in state.setdefault('free_train_checked', set()) and any('研修' in o for o in options)

        action, idx = decide_floating_menu_action(
            options, encounter, hud, depth, state['deepest_depth'],
            allow_risky=allow_risky,
            warp_target_depth=self._active_warp_target(state),
            want_forge=want_forge,
            want_shop=want_shop,
            allow_free_train=allow_free_train,
            force_fountain=(pend_reason == 'fountain_heal_boss'),
        )
        # A fading two-row fight menu can read as ['战{^', '惑'] even with a clear enemy card.
        unclear_fight = (len(options) == 2 and encounter.get('is_enemy') and idx < 0
                         and not any('战斗' in opt or '挑战' in opt for opt in options))
        if unclear_fight and state['menu_tries'] == 1:
            return 0.45
        if state.get('menu_dismiss_tries') or (state.get('menu_refused') and action == 'click'):
            action, idx = 'leave', -1
        elif state.get('menu_tries', 0) >= 3 and action == 'click':
            leave_idx = next((i for i, o in enumerate(options) if '离开' in o or '高开' in o or '取消' in o), -1)
            if leave_idx >= 0:
                action, idx = 'leave', leave_idx
        elif state.get('menu_tries', 0) >= 2 and action == 'click' and any('交谈' in o for o in options):
            leave_idx = next((i for i, o in enumerate(options) if '离开' in o or '高开' in o or '取消' in o), -1)
            if leave_idx >= 0:
                action, idx = 'leave', leave_idx
        if action == 'leave':
            state['menu_refused'] = True
            state['pending_fight'] = None
            if pend_reason == 'nero_shield_detour' and state.get('want_nero_depth15'):
                self._defer_gear_detour(state, 'want_nero_depth15')
            if pend_reason == 'mabel_forge_detour' and state.get('want_forge_depth5'):
                self._defer_gear_detour(state, 'want_forge_depth5')
        logger.info('冬之塔菜单 %s -> %s[%d] (pos=%s, reason=%s)', options, action, idx, pend_pos, pend_reason)

        top_text = re.sub(r'[`\'".,;:!~^*_{}\[\]\s「」]+', '', options[0]) if options else ''
        chosen_text = re.sub(r'[`\'".,;:!~^*_{}\[\]\s「」]+', '', options[idx]) if 0 <= idx < len(options) else ''
        is_corpse_loot = False
        if pend_pos is not None:
            fmem['attempts'].pop(pend_pos, None)
            for opt in options:
                if '泉水' in opt:
                    fmem['fountain_prices'][pend_pos] = fountain_price(opt)
                    fmem['fountains'].add(pend_pos)
                    break
            if action == 'leave':
                if any('战斗' in o or '挑战' in o for o in options) or encounter.get('is_enemy'):
                    if depth == 28 and pend_pos in ((2, 3), (3, 3)):
                        fmem['boss_defeated'] = False
                        fmem['boss_dead_frames'] = 0
                    if is_deferred_endgame_boss(encounter, hud, depth, deepest_depth=state['deepest_depth']):
                        logger.info('冬之塔跳过前期不可击杀隐藏Boss: %s', encounter.get('name'))
                        fmem['done'].add(pend_pos)
                        fmem['walls'].add(pend_pos)
                        fmem['walkable'].discard(pend_pos)
                    else:
                        fmem['deferred_enemies'][pend_pos] = dict(
                            encounter, single_row=len(options) == 1, unclear_menu=bool(unclear_fight))
                elif any('泉水' in o for o in options):
                    fmem['walkable'].add(pend_pos)
                    opt_f = next((o for o in options if '泉水' in o), '')
                    f_price = fountain_price(opt_f)
                    if f_price is None:
                        f_reason = 'unreadable'
                    elif (hud.get('soul') or 0) < f_price:
                        f_reason = 'no_soul'
                    else:
                        f_reason = 'hp_full'
                    leaves = fmem.setdefault('fountain_leaves', {})
                    prev_checks = leaves.get(pend_pos, {}).get('checks', 0)
                    leaves[pend_pos] = {
                        'reason': f_reason,
                        'price': f_price,
                        'soul': hud.get('soul') or 0,
                        'hp_ratio': hud.get('hp_ratio', 1.0),
                        'checks': prev_checks + 1,
                    }
                elif any(k in top_text for k in ('返回', '上一层', '阶梯')) or encounter.get('is_stairs'):
                    fmem['stairs'].add(pend_pos)
                    fmem['done'].add(pend_pos)
                elif any(k in top_text for k in ('需要', '露要', '开门', '打开宝箱')) or encounter.get('is_locked'):
                    req_k, req_n = key_requirement(top_text + ' ' + encounter.get('text', ''))
                    if (
                        not any(k in top_text for k in ('需要', '露要'))
                        and req_k
                        and (hud['keys'].get(req_k) or 0) >= req_n
                    ):
                        # Menu OCR was unreadable (`leave[-1]` or garbled row 0) even though we already hold the key;
                        # count an attempt instead of permanently locking the door in `locked_doors`.
                        fmem['attempts'][pend_pos] = fmem['attempts'].get(pend_pos, 0) + 1
                    else:
                        fmem['locked_doors'].add(pend_pos)
                        fmem['lock_keys'][pend_pos] = (req_k, req_n)
                        if is_locked_chest_encounter(top_text, encounter.get('text', ''), fmem['tiles'].get(pend_pos)):
                            fmem.setdefault('locked_chests', set()).add(pend_pos)
                elif encounter.get('is_depleted') or (top_text and idx >= 0):
                    fmem['done'].add(pend_pos)
                elif top_text:
                    fmem['attempts'][pend_pos] = fmem['attempts'].get(pend_pos, 0) + 1
            else:
                if any(k in chosen_text for k in ('拾取', '拾', '取', '开门', '丹门', '升门', '井门', '破坏', '搜刮', '刮', '调查', '查', '蓝熊', '阅读', '读', '点燃', '燃', '打开宝箱', '打开宝')) or (
                    encounter.get('is_locked') and (idx == 0 or '门' in chosen_text or '宝箱' in chosen_text)
                ):
                    is_corpse_loot = (
                        any(k in chosen_text for k in ('搜刮', '刮'))
                        or any(k in (encounter.get('text') or '') for k in ('尸', '遗体', '遗1体'))
                    )
                    is_blood_decal = any(
                        k in (encounter.get('name') or '') or k in (encounter.get('text') or '')
                        for k in ('血痕', '血迹')
                    )
                    is_destroy = '破坏' in chosen_text
                    inspect_tag = True if is_corpse_loot else ('blood' if is_blood_decal else ('destroy' if is_destroy else False))
                    state['inspect_after_menu'] = (depth, pend_pos, inspect_tag)
                    if ('燃' in chosen_text or pend_reason == 'bonfire_light') and self._active_warp_target(state) is None:
                        fmem['tiles'][pend_pos] = 'bonfire_lit'
                        fmem['done'].add(pend_pos)
                    if (depth == 7 and pend_pos == (2, 6) and '拾取' in chosen_text
                            and '终稿之戒' in encounter.get('text', '')):
                        state['d7_boss_defeated'] = True
                        logger.info('冬之塔深度 7 已识别洛德掉落终稿之戒，继续核实换装和探索宝库')
                        self._save_run_memory(state)
                elif any(k in chosen_text for k in ('拉下', '铜柄', '兑换', '交换', '给予', '交谈', '喝')):
                    fmem['done'].add(pend_pos)
                elif '泉水' in chosen_text:
                    fmem.get('fountain_leaves', {}).pop(pend_pos, None)
                    state['inspect_after_menu'] = (depth, pend_pos)
                elif any(k in chosen_text for k in ('战斗', '挑战', '邀舞')) or (idx == 0 and encounter.get('is_enemy')):
                    fmem['deferred_enemies'].pop(pend_pos, None)
                    state['combat'] = _new_combat_ctx()
                    state['combat']['last_hp_ratio'] = hud['hp_ratio']
                    state['combat']['enemy_name'] = encounter.get('name') or ''
                    state['combat']['enemy_hp'] = encounter.get('hp')
                    state['combat']['enemy_pos'] = pend_pos
                    if (depth or 0) >= 15 and ('邀舞' in chosen_text or any(k in (encounter.get('name') or '') for k in ('梅贝', '梅尔', '梅Q'))):
                        state['combat']['is_mabel_fight'] = True
                    state['pending_fight'] = (pend_pos, pend_reason)
                    state['last_fight_pos'] = pend_pos
                elif '研修' in chosen_text:
                    state['free_train_checked'].add(depth or 0)
                    fmem['done'].add(pend_pos)
                elif any(k in chosen_text for k in ('购买', '买道', '买', '锻造')):
                    if not any('邀舞' in o for o in options):
                        fmem['done'].add(pend_pos)

        if 0 <= idx < len(menu['rows']):
            state['menu_dismiss_tries'] = 0
            cx, cy = menu['rows'][idx]
            self.device.click(_point_button(cx, cy, f'WT_MENU_ROW_{idx}'))  # alas-lint: allow - guarded by detect_floating_menu
        else:
            # Never turn a rejected or unreadable menu into a confirmed action.
            tries = state.get('menu_dismiss_tries', 0)
            if tries >= 2:
                return None
            pos = state.get('last_player_pos') or find_player_pos(img)
            box = tile_box(*pos) if pos is not None else None
            if box is None or not (box[2] < menu['x1'] or box[0] > menu['x2'] or box[3] < menu['y1'] or box[1] > menu['y2']):
                box = (1030, 82, 1140, 108)
            state['menu_dismiss_tries'] = tries + 1
            self.device.click(_box_button(box, 'WT_MENU_DISMISS'))  # alas-lint: allow - guarded by detect_floating_menu
        state['pending_target'] = None
        state['board_scan_cache'] = None
        state['hud_ocr_cache'] = None
        state['enc_ocr_cache'] = None
        # Chest sparkle, key-float, and delayed weapon/spell/lore modals can lock board input for ~3.5-7.5s.
        if action == 'click' and (
            is_corpse_loot
            or any(k in chosen_text for k in ('打开宝箱', '打开宝', '宝箱', '破坏', '调查', '查', '搜刮', '刮', '阅读', '读', '兑换'))
        ):
            state['loot_modal_guard'] = Timer(10).start()
            state['loot_chain_left'] = 2
            return 3.5
        if action == 'click' and ('点燃' in chosen_text or chosen_text == '燃' or '传送' in chosen_text):
            return 2.2
        return 1.0

    def _clear_post_combat_area(self, state):
        """Recheck the combat target. Changed neighbouring sprites are reconciled by update_floor_tiles."""
        state.pop('bag_stock', None)
        state['board_scan_cache'] = None
        state['hud_ocr_cache'] = None
        state['enc_ocr_cache'] = None
        fmem = state['floors'].get(state.get('current_depth'))
        pos = state.pop('last_fight_pos', None)
        if fmem is None or pos is None:
            return
        fmem['taps'].clear()
        fmem['done'].discard(pos)
        fmem['skipped'].discard(pos)
        fmem['attempts'].pop(pos, None)

    def _tap_board(self, state, fmem, player, target, reason):
        # Count the physical move even when the planner alternates reasons or walks A-B-A.
        key = (player, target)
        taps = fmem['taps']
        if taps.get(key, 0) >= MAX_BOARD_TAPS or state['stall'].reached():
            logger.warning('冬之塔深度 %s 重复移动无进展 %s -> %s [%s]', state['current_depth'], player, target, reason)
            return 'stalled'
        taps[key] = taps.get(key, 0) + 1
        r, c = target
        box = tile_box(r, c)
        tiles = fmem.get('tiles', {})
        if state.get('current_depth') == 28 and (r, c) in ((2, 3), (3, 3)):
            # Final boss Siegfried's clickable eye sits squarely between rows 2 and 3 (y≈260).
            box = (584, 248, 608, 272)
        elif tiles.get((r, c)) in ('entity', 'boss') and abs(r - player[0]) + abs(c - player[1]) == 1:
            # Multi-tile bosses (2x2 / 3x3) center their collider on the torso; bias outer edge clicks inward.
            dr = (
                (-1 if tiles.get((r - 1, c)) in ('entity', 'boss') else 0)
                + (1 if tiles.get((r + 1, c)) in ('entity', 'boss') else 0)
            )
            dc = (
                (-1 if tiles.get((r, c - 1)) in ('entity', 'boss') else 0)
                + (1 if tiles.get((r, c + 1)) in ('entity', 'boss') else 0)
            )
            if dr or dc:
                cx = (box[0] + box[2]) // 2 + dc * 18
                cy = (box[1] + box[3]) // 2 + dr * 22
                box = (cx - 10, cy - 10, cx + 10, cy + 10)
        logger.info('冬之塔深度 %s 格林%s -> 目标(%d,%d) [%s]', state['current_depth'], player, r, c, reason)
        self._report_progress(state, 'exploring', format_board_action(reason, (r, c)))
        self.device.click(_box_button(box, f'WT_TILE_{r}_{c}'))  # alas-lint: allow - guarded by WINTER_TOWER_BACK and classify_board
        state['pending_target'] = (r, c, reason, player)
        img_now = getattr(self.device, 'image', None)
        if img_now is not None and img_now.shape[0] >= BOARD_Y1 and img_now.shape[1] >= BOARD_X1:
            state['tap_board_snap'] = self._board_snapshot(img_now).copy()
        else:
            state['tap_board_snap'] = None
        state['still_frames'] = 0
        return 'tapped'

    def _board_snapshot(self, image):
        return image[int(BOARD_Y0):BOARD_Y1, int(BOARD_X0):BOARD_X1]

    def _has_modal_or_dialog(self, img):
        """Return True if any modal, confirmation, or dialog overlay is already visible."""
        return (
            self.appear(assets.WINTER_TOWER_DEATH_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_SETTLE_CONFIRM, offset=(15, 35))
            or self.appear(assets.WINTER_TOWER_BOSS_WARN, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_LETHAL_WARN, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_EQUIP_COMPARE, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_SPELL_CHOOSE, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_ALTAR_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_MAGIC_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_ITEMS_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_SETTINGS_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_RESTART_MODAL, offset=OFFSET)
            or detect_combat_items_modal(img) is not None
            or has_ending_screen(img)
            or detect_bottom_dialog(img)
            or detect_top_dialog(img)
            or detect_generic_pink_modal(img) is not None
        )

    def _action_release_mode(self, state, img):
        """Return `'full'` when the waited action finished, `'overlay'` when only a popup/menu/combat appeared, or None."""
        kind = state.get('action_kind')
        if not kind:
            return None
        min_t = state.get('action_min')
        if min_t is not None and not min_t.reached():
            if kind == 'combat_turn' and combat_state(img) == 'animating':
                state['combat_saw_animating'] = True
                self.device.stuck_record_clear()
            return None
        if kind == 'combat_turn':
            cst = combat_state(img)
            if cst == 'animating':
                state['combat_saw_animating'] = True
                self.device.stuck_record_clear()
                return None
            if self._has_modal_or_dialog(img):
                return 'overlay'
            return 'full' if (state.get('combat_saw_animating') and cst == 'ready') else None
        if kind == 'combat_end':
            # Keep full 2.2s protection for death animations / delayed floor drops; only take over confirmed modals/dialogs.
            return 'overlay' if self._has_modal_or_dialog(img) else None
        if kind == 'menu_click':
            # Take over immediately once a modal, dialog, or combat appears; menu disappearance alone never ends protection.
            return 'overlay' if (self._has_modal_or_dialog(img) or combat_state(img) == 'ready') else None
        if kind == 'board_tap':
            if self._has_modal_or_dialog(img) or combat_state(img) == 'ready' or detect_floating_menu(img) is not None:
                return 'overlay'
            pend = state.get('pending_target')
            if pend is not None and pend[3] != (pend[0], pend[1]):
                cur_board = self._board_snapshot(img)
                tap_snap = state.get('tap_board_snap')
                if tap_snap is None or local_board_diff(cur_board, tap_snap, {pend[3], (pend[0], pend[1])}) > 2.0:
                    cur_p = find_player_pos(img)
                    if cur_p == (pend[0], pend[1]):
                        state['early_player_pos'] = cur_p
                        state['early_player_img_id'] = id(img)
                        return 'full'
            return None
        return None

    def _should_release_action_wait(self, state, img):
        """Event-driven early release for action waits without shortening underlying timers."""
        return self._action_release_mode(state, img) is not None

    def _step_board_explore(self, state):
        """Plan and execute the next board tile interaction on the active 8x8 floor."""
        img = self.device.image
        # The depth banner covers row 3 while the HUD already shows the new floor.
        if (img[310:369, 335:945].max(axis=2) < 40).mean() > 0.60:
            state['still_frames'] = 0
            state['board_scan_cache'] = None
            state['hud_ocr_cache'] = None
            state['enc_ocr_cache'] = None
            return 'settling'
        cur_board = self._board_snapshot(img)
        prev_board = state.get('prev_board')
        state['prev_board'] = cur_board.copy()
        player_checked = False
        checked_player_pos = None
        if state.get('early_player_img_id') == id(img):
            player_checked = True
            checked_player_pos = state.pop('early_player_pos', None)
            state['early_player_img_id'] = None
        else:
            state['early_player_pos'] = None
            state['early_player_img_id'] = None

        pend_now = state.get('pending_target')
        inspect_now = state.get('inspect_after_menu')
        if prev_board is not None:
            if not player_checked:
                checked_player_pos = find_player_pos(img)
                player_checked = True
            cur_p = checked_player_pos
            focus_cells = _focus_cells_for_step(cur_p, pend_now, inspect_now)
            fdiff = local_board_diff(cur_board, prev_board, focus_cells)
            arrived = pend_now is not None and cur_p == (pend_now[0], pend_now[1]) and cur_p != pend_now[3]
            if arrived:
                if fdiff <= 2.5 or state.get('walk_waits', 0) >= 6:
                    state['still_frames'] = 2
                else:
                    state['walk_waits'] = state.get('walk_waits', 0) + 1
                    state['last_walk_pos'] = cur_p
                    state['still_frames'] = 0
                    self.device.stuck_record_clear()
                    return 'walking'
            elif fdiff > 2.2:
                # Local region around Grimm/target is still moving or animating; ignore distant flame/boss flicker.
                waits = state.get('walk_waits', 0) + 1
                state['walk_waits'] = waits
                self.device.stuck_record_clear()
                if cur_p is None:
                    if waits < 8:
                        state['still_frames'] = 0
                        return 'walking'
                elif cur_p != state.get('last_walk_pos'):
                    state['last_walk_pos'] = cur_p
                    if waits < 14:
                        state['still_frames'] = 0
                        return 'walking'
                state['still_frames'] = 2
            else:
                state['walk_waits'] = 0
                if cur_p is not None and pend_now is not None and cur_p != pend_now[3] and cur_p != state.get('last_walk_pos'):
                    # Stepping through an intermediate tile: confirm on the next frame before re-planning.
                    state['last_walk_pos'] = cur_p
                    state['still_frames'] = 1
                    return 'settling'
                state['last_walk_pos'] = cur_p
        state['still_frames'] = state.get('still_frames', 0) + 1
        if state['still_frames'] < 2:
            return 'settling'
        state['walk_waits'] = 0
        state['last_walk_pos'] = None

        hud_cache = state.get('hud_ocr_cache')
        pend_kind = None
        if pend_now is not None and state.get('current_depth') is not None:
            cur_fmem = state['floors'].get(state['current_depth'])
            if cur_fmem is not None:
                pend_kind = cur_fmem.get('tiles', {}).get((pend_now[0], pend_now[1]))
        plain_walk_step = (
            pend_now is None
            or pend_now[2] in ('approach_target', 'escape_prop')
            or pend_kind in WALKABLE
        )
        allow_hud_cache = (
            isinstance(hud_cache, dict)
            and state.get('current_depth') is not None
            and plain_walk_step
            and not state.get('was_in_combat')
            and state.get('inspect_after_menu') is None
            and state.get('pending_equip') is None
            and state.get('bag_heal_before') is None
        )
        hud_meta = dict(hud_cache) if allow_hud_cache else {}
        hud = read_hud_stats(img, prev_hud=hud_meta)
        if hud_meta.get('vals'):
            state['hud_ocr_cache'] = hud_meta
        else:
            state['hud_ocr_cache'] = None
        state['last_hp_ratio'] = hud['hp_ratio']
        self._record_last_keys(state, hud)
        if hud.get('soul') is not None:
            state['last_soul'] = hud['soul']
        cached_hud = state.setdefault('last_hud', {})
        for key in ('hp', 'max_hp', 'atk', 'def', 'soul', 'obs_soul', 'orbs', 'hp_ratio'):
            if hud.get(key) is not None:
                cached_hud[key] = hud[key]
        state['pending_fight'] = None
        depth = hud['depth']
        if not depth:
            state['next_depth'] = None
            state['no_target_streak'] = 0
            state['board_scan_cache'] = None
            state['hud_ocr_cache'] = None
            state['enc_ocr_cache'] = None
            return 'settling'
        scan_cache = state.get('board_scan_cache')
        use_inc = (
            isinstance(scan_cache, dict)
            and scan_cache.get('depth') == depth
            and state.get('current_depth') == depth
            and depth != 28
            and scan_cache.get('grid') is not None
        )
        force_cells = set()
        if pend_now is not None:
            force_cells.add((pend_now[0], pend_now[1]))
            if pend_now[3] is not None:
                force_cells.add(pend_now[3])
        if inspect_now is not None:
            force_cells.add(inspect_now[1])
        scan_meta = dict(scan_cache, force_cells=force_cells) if use_inc else {'force_cells': force_cells}
        if player_checked:
            grid, player_pos = classify_board(img, player_pos=checked_player_pos, prev_scan=scan_meta)
        else:
            grid, player_pos = classify_board(img, prev_scan=scan_meta)
        if scan_meta.get('grid') is not None and player_pos is not None and depth != 28:
            state['board_scan_cache'] = {
                'depth': depth,
                'board': scan_meta['board'],
                'grid': scan_meta['grid'],
                'player_pos': player_pos,
                'crimson_biome': scan_meta['crimson_biome'],
            }
        else:
            state['board_scan_cache'] = None
        if player_pos is None:
            streak = state.get('no_player_streak', 0) + 1
            state['no_player_streak'] = streak
            if streak >= 3:
                # Temporary sprite disguises (e.g. Depth 8 pink-haired NPC dark-cloak event) hide Grimm's
                # blue/silver knight colors for 2 steps; infer position from the last known/tapped tile.
                inferred = None
                fmem_prev = state['floors'].get(depth) if state.get('current_depth') == depth else None
                pend_prev = state.get('pending_target')
                if fmem_prev is not None and pend_prev is not None:
                    pr, pc = pend_prev[0], pend_prev[1]
                    if fmem_prev['tiles'].get((pr, pc)) in WALKABLE and grid[pr][pc] == 'entity':
                        inferred = (pr, pc)
                if inferred is None and state.get('current_depth') == depth and state.get('last_player_pos') is not None:
                    lr, lc = state['last_player_pos']
                    if grid[lr][lc] == 'entity':
                        inferred = (lr, lc)
                if inferred is not None:
                    logger.info('冬之塔深度 %s 格林处于临时变身状态，按轨迹定位 %s', depth, inferred)
                    player_pos = inferred
                    grid[inferred[0]][inferred[1]] = 'player'
            if player_pos is None:
                state['no_target_streak'] = 0
                return 'no_player'
        else:
            state['no_player_streak'] = 0
        if state['current_depth'] != depth:
            state['board_scan_cache'] = None
            state['hud_ocr_cache'] = None
            state['enc_ocr_cache'] = None
            if state.get('next_depth') != depth:
                state['next_depth'] = depth
                return 'settling'
            if state.pop('restarting_pending', False) and depth == 1:
                if not state.pop('run_counted', False):
                    self._record_new_run_started()
                _reset_run_state(state)
            elif state.pop('pending_run_start', False) and depth == 1:
                self._record_new_run_started()
            prev_depth = state['current_depth']
            prev_pend = state.get('pending_target')
            if prev_depth is not None and depth == prev_depth + 1 and prev_pend is not None:
                prev_fmem = state['floors'].get(prev_depth)
                if prev_fmem is not None:
                    ppos = (prev_pend[0], prev_pend[1])
                    preason = prev_pend[2] if len(prev_pend) >= 3 else ''
                    ptile = prev_fmem.get('tiles', {}).get(ppos)
                    if (
                        preason in ('portal_advance', 'portal_climb', 'explore_entity')
                        and ptile not in (WALKABLE | {'wall', 'stairs', 'bonfire_unlit'})
                    ):
                        prev_fmem.setdefault('portals', set()).add(ppos)
            if prev_depth is not None:
                self._save_run_memory(state)
            logger.info('冬之塔进入深度 %d (HP=%s/%s ATK=%s DEF=%s 魂=%s 观测者之魂=%s)',
                        depth, hud['hp'], hud['max_hp'], hud['atk'], hud['def'], hud['soul'], hud['obs_soul'])
            state['current_depth'] = depth
            state['pending_target'] = None
            state['last_player_pos'] = None
            state.pop('bag_stock', None)
            state.pop('loot_modal_guard', None)
            state['last_enc_text'] = None
            state['last_enc_pos'] = None
            entered_mem = state['floors'].setdefault(depth, _new_floor_mem())
            entered_mem['taps'].clear()
            self._try_restore_floor_memory(state, depth, grid, hud)
            if state['deepest_depth'] is None or depth > state['deepest_depth']:
                state['deepest_depth'] = depth
                state['frontier_deaths'] = 0
                self._clear_floor_failure()
            self._report_progress(state, 'exploring', '探索棋盘中', hud=hud, force=True)
        state['next_depth'] = None
        if depth not in state.get('restored_floors', ()):
            self._try_restore_floor_memory(state, depth, grid, hud)
        ring = ring_snapshot(img, hud)
        if self._confirm_equipment(state, img, retry=True, ring=ring) is False:
            return 'settling'
        state['ring_before'] = ring
        fmem = state['floors'].setdefault(depth, _new_floor_mem())
        stale_portals = {
            p for p in fmem.get('portals', set())
            if grid[p[0]][p[1]] in ((WALKABLE - {'player'}) | {'wall', 'stairs', 'bonfire_unlit'})
        }
        if stale_portals:
            fmem['portals'].difference_update(stale_portals)
        if depth == 28:
            boss_deferred = any(p in fmem['deferred_enemies'] for p in ((2, 3), (3, 3)))
            if depth28_boss_alive(img) or boss_deferred:
                fmem['boss_dead_frames'] = 0
                if boss_deferred:
                    fmem['boss_defeated'] = False
            else:
                fmem['boss_dead_frames'] = fmem.get('boss_dead_frames', 0) + 1
                if fmem['boss_dead_frames'] >= 3:
                    fmem['boss_defeated'] = True
            grid, _ = normalize_depth28_grid(grid, fmem)
        if not update_floor_tiles(fmem, grid, player_pos):
            if player_pos != state.get('last_player_pos'):
                state['no_target_streak'] = 0
            return 'settling'
        old_lay = fmem.get('layout') or ''
        fp_now = floor_layout_fingerprint(grid)
        if len(fp_now) == 64:
            if len(old_lay) == 64:
                pidx = player_pos[0] * 8 + player_pos[1]
                if old_lay[pidx] == 'B' and fp_now[pidx] == '.':
                    fp_now = fp_now[:pidx] + 'B' + fp_now[pidx + 1:]
            fmem['layout'] = fp_now

        # Track interactive bloodstains (`有字的血痕` with hovering black-eyed spirit/bug) for investigation.
        blood_ev = fmem.setdefault('blood_events', set())
        for r in range(8):
            for c in range(8):
                pos_b = (r, c)
                if grid[r][c] == 'blood' and pos_b not in fmem['done'] and pos_b not in fmem['skipped']:
                    if has_blood_spirit(tile_crop(img, r, c)):
                        blood_ev.add(pos_b)
        blood_ev.difference_update(fmem['done'] | fmem['skipped'])
        for pos_b in list(blood_ev):
            if grid[pos_b[0]][pos_b[1]] not in ('blood', 'player'):
                blood_ev.discard(pos_b)

        if refresh_locks(fmem, hud['keys']):
            state['stall'].reset()

        if state['frontier_deaths'] >= MAX_FRONTIER_DEATHS:
            if self._request_floor_fail_restart(state, state['deepest_depth'] or depth):
                return 'restart'
            return 'done'
        # After dying on a frontier floor, re-enable the Depth 1/5 NPC shop to restock potions before rematching.
        if (
            state['frontier_deaths'] >= 1
            and depth in (1, 5)
            and (hud.get('soul') or 0) >= 30
            and state.get('shop_rechecked_death') != (depth, state['frontier_deaths'])
        ):
            npc_p = state.get('npc_pos', {}).get(depth)
            if npc_p is not None:
                fmem['done'].discard(npc_p)
            state['shop_rechecked_death'] = (depth, state['frontier_deaths'])
        state['death_counted'] = False
        state['difficulty_select_tries'] = 0
        state['difficulty_start_tries'] = 0

        if player_pos != state.get('last_player_pos'):
            state['stall'].reset()
            state['no_target_streak'] = 0
            state.pop('loot_modal_guard', None)
        state['last_player_pos'] = player_pos
        inspect = state.pop('inspect_after_menu', None)
        if inspect and inspect[0] == depth:
            pos = inspect[1]
            prop_kind = inspect[2] if len(inspect) > 2 else False
            is_corpse_loot = prop_kind is True
            is_blood_decal = prop_kind == 'blood'
            is_destroy = prop_kind == 'destroy'
            kind = grid[pos[0]][pos[1]]
            if kind in WALKABLE:
                fmem['walkable'].add(pos)
                fmem['done'].add(pos)
                fmem['taps'].clear()
                state['stall'].reset()
            elif kind in ('pickup', 'key'):
                # Opened chest/corpse dropped a collectible item on this tile; pick it up next.
                fmem['done'].discard(pos)
                fmem['skipped'].discard(pos)
                fmem['attempts'].pop(pos, None)
            elif kind == 'corpse' or ((is_corpse_loot or is_blood_decal or is_destroy) and kind == 'entity'):
                # Looted corpses and investigated blood decals persist visually but are walkable corridors (e.g. Depth 3/7/17).
                fmem['tiles'][pos] = kind
                fmem['done'].add(pos)
                fmem['walkable'].add(pos)
                if kind == 'corpse' or is_corpse_loot:
                    fmem.setdefault('depleted_corpses', set()).add(pos)
                fmem['skipped'].discard(pos)
                fmem['taps'].clear()
                state['stall'].reset()
            elif kind in ('chest', 'book', 'entity'):
                # The sprite can persist after looting. Do not assume the tile is walkable.
                # Sync tile kind so a delayed loot drop (`entity -> pickup/key`) triggers update_floor_tiles and clears `skipped`.
                fmem['tiles'][pos] = kind
                fmem['skipped'].add(pos)

        # Reconcile outcome of previous board tap once Grimm settled without opening a menu
        pend = state['pending_target']
        if pend is not None:
            pr, pc, preason, prev_pos = pend
            if prev_pos is not None and player_pos != prev_pos:
                learn_crossing(grid, prev_pos, player_pos, fmem)
            enc_cache = state.get('enc_ocr_cache')
            enc_meta = dict(enc_cache) if isinstance(enc_cache, dict) else {}
            enc = read_encounter_info(img, prev_enc=enc_meta)
            if enc_meta.get('info') is not None:
                state['enc_ocr_cache'] = enc_meta
            else:
                state['enc_ocr_cache'] = None
            enc_text = enc.get('text', '')
            enc_fresh = bool(enc_text) and not (
                player_pos == prev_pos
                and enc_text == state.get('last_enc_text')
                and (pr, pc) != state.get('last_enc_pos')
            )
            if enc_text and (enc_text != state.get('last_enc_text') or (pr, pc) == state.get('last_enc_pos')):
                state['last_enc_text'] = enc_text
                state['last_enc_pos'] = (pr, pc)
            is_adj = abs(pr - player_pos[0]) + abs(pc - player_pos[1]) <= 1
            loot_guard = state.get('loot_modal_guard')
            if player_pos != prev_pos or enc_fresh:
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
            elif loot_guard is not None and not loot_guard.reached():
                # Delayed multi-drop loot animations lock board input up to ~7.5s before opening spell/lore modals.
                tap_key = (prev_pos, (pr, pc))
                if fmem['taps'].get(tap_key, 0) > 0:
                    fmem['taps'][tap_key] -= 1
                state['pending_target'] = None
                state['still_frames'] = 0
                return 'confirm_done'
            if enc_fresh and enc.get('is_depleted') and grid[pr][pc] not in ('enemy', 'boss', 'door'):
                fmem['done'].add((pr, pc))
                fmem['skipped'].discard((pr, pc))
                if preason == 'escape_prop' and player_pos == prev_pos:
                    fmem['attempts'][(pr, pc)] = fmem['attempts'].get((pr, pc), 0) + 1
                else:
                    fmem['attempts'].pop((pr, pc), None)
                if player_pos == (pr, pc) or (
                    grid[pr][pc] != 'wall'
                    and (
                        any(k in enc_text for k in ('尸', '遗体', '遗1体'))
                        or (is_adj and any(k in enc_text for k in ('血痕', '血迹', '泉水', '干枯')))
                    )
                ):
                    fmem['walkable'].add((pr, pc))
                    if any(k in enc_text for k in ('尸', '遗体', '遗1体')):
                        fmem.setdefault('depleted_corpses', set()).add((pr, pc))
            elif preason in ('approach_target', 'escape_prop') and player_pos == prev_pos:
                tries = fmem['attempts'].get((pr, pc), 0) + 1
                fmem['attempts'][(pr, pc)] = tries
                if preason == 'approach_target' and tries >= 2:
                    if grid[pr][pc] != 'floor':
                        if grid[pr][pc] != 'corpse' and (pr, pc) not in fmem.get('depleted_corpses', set()):
                            fmem['walkable'].discard((pr, pc))
                    elif is_adj:
                        # Two failed 1-step taps on an adjacent tile with no movement -> misclassified wall.
                        fmem['walls'].add((pr, pc))
                        fmem['walkable'].discard((pr, pc))
            elif enc_fresh and enc.get('is_locked') and grid[pr][pc] in ('door', 'chest', 'book', 'entity') and player_pos == prev_pos:
                key, count = key_requirement(enc_text)
                if (key and (hud['keys'].get(key) or 0) < count) or (not key and is_adj):
                    fmem['locked_doors'].add((pr, pc))
                    fmem['lock_keys'][(pr, pc)] = (key, count)
                    if is_locked_chest_encounter('', enc_text, fmem['tiles'].get((pr, pc)) or grid[pr][pc]):
                        fmem.setdefault('locked_chests', set()).add((pr, pc))
                    fmem['attempts'].pop((pr, pc), None)
                else:
                    fmem['attempts'][(pr, pc)] = fmem['attempts'].get((pr, pc), 0) + 1
            elif (
                enc_fresh
                and is_adj
                and not enc.get('is_enemy')
                and any(k in enc_text for k in ('血痕', '血迹'))
                and player_pos == prev_pos
                and (
                    grid[pr][pc] in ('blood', 'floor')
                    or (
                        grid[pr][pc] == 'entity'
                        and fmem['tiles'].get((pr, pc)) not in ('enemy', 'boss', 'door', 'chest', 'corpse', 'npc', 'book', 'altar', 'pickup', 'key')
                        and is_blood_tile(tile_crop(img, pr, pc))
                    )
                )
            ):
                # Already-investigated bloodstain decal (verified by `is_blood_tile` when classified as `entity`):
                # no menu opens and the floor decal is walkable (e.g. Depth 7 `(4, 6)` corridor to `剧作家·洛德`).
                fmem['done'].add((pr, pc))
                fmem['walkable'].add((pr, pc))
            elif enc_fresh and enc.get('is_enemy') and grid[pr][pc] in ('entity', 'enemy', 'boss'):
                fmem['deferred_enemies'][(pr, pc)] = enc
            elif player_pos == (pr, pc):
                fmem['attempts'].pop((pr, pc), None)
                if preason != 'approach_target':
                    fmem['done'].add((pr, pc))
            elif player_pos == prev_pos:
                pos = (pr, pc)
                log_top = ocr_text_lines(img[532:562, 46:250], scale=2, stretch=True) if is_adj and grid[pr][pc] in ('entity', 'floor') else ''
                if any(k in log_top for k in ('墙壁', '挡住', '去路')):
                    fmem['walls'].add(pos)
                    fmem.setdefault('wall_rechecks', set()).add(pos)
                    fmem['walkable'].discard(pos)
                    fmem['attempts'].pop(pos, None)
                    state['stall'].reset()
                else:
                    tries = fmem['attempts'].get(pos, 0) + 1
                    fmem['attempts'][pos] = tries
                    # Stable adjacent non-portal target with no movement, no menu, and no tile change:
                    # allow 1 retry after initial failure, then skip; distant targets keep 3 retries to reroute.
                    adj_limit = 2 if (is_adj and grid[pr][pc] != 'portal_open' and preason != 'portal_advance') else 3
                    if tries >= adj_limit or fmem['taps'].get((player_pos, pos), 0) >= MAX_BOARD_TAPS:
                        fmem['skipped'].add(pos)
            state['pending_target'] = None

        # Trigger Depth 5/13 Mabel Forge detour once we hold 沃帕尔之刃/剑 and enough souls (2871) for 勇剑沃帕尔 UR
        no_backtrack = state.setdefault('no_backtrack_depths', set())
        max_d_detour = max(depth or 0, state.get('deepest_depth') or 0)

        def can_detour(goal):
            retry_at = state.get('detour_retry_depths', {}).get(goal, 0)
            return (retry_at is not None and max_d_detour >= retry_at
                    and depth not in no_backtrack and self._active_warp_target(state) is None)

        if (
            state.get('has_vorpal')
            and not state.get('vorpal_ur')
            and can_detour('want_forge_depth5')
            and not state.get('forge_missing')
            and not (
                state.get('forge_depth5_missing')
                and (state.get('deepest_depth') or depth or 0) < 13
                and not (
                    (state.get('deepest_depth') or depth or 0) >= 11
                    and 11 in state.get('npc_pos', {})
                    and not state.get('forge_depth11_missing')
                )
            )
            and (hud.get('soul') or 0) >= VORPAL_FORGE_SOUL_TARGET
            and (depth or 0) >= 6
        ):
            target_fd = self._forge_target_depth(state)
            logger.info('冬之塔魂数 %d 足够锻造勇剑沃帕尔 UR，折返深度 %d 找梅贝尔锻造', hud['soul'], target_fd)
            state['want_forge_depth5'] = True
            self._reset_bonfires_for_detour(state)

        # Trigger Depth 15 White Crow detour once deepest >= 21 to redeem 尼禄之盾 UR with collected candies.
        if (
            not state.get('nero_shield_done')
            and not state.get('nero_exchange_submitted')
            and can_detour('want_nero_depth15')
            and not state.get('has_nero_shield')
            and 21 <= max_d_detour <= 26
            and 15 <= (depth or 0) <= 26
        ):
            logger.info('冬之塔到达深度 %d，折返深度 15 白鸦处用糖果兑换尼禄之盾 UR', depth)
            state['want_nero_depth15'] = True
            self._reset_bonfires_for_detour(state)
            fm15 = state['floors'].get(15)
            if fm15 is not None:
                crow_pos = state.get('npc_pos', {}).get(15)
                if crow_pos is not None:
                    fm15['done'].discard(crow_pos)

        # Trigger Depth 7 hidden boss (`剧作家·洛德`) detour once deepest >= 21 and stats & blood key (or open vault door) are ready.
        if (
            not state.get('d7_boss_done')
            and can_detour('want_d7_boss')
            and 21 <= max_d_detour <= 26
            and (depth == 7 or 15 <= (depth or 0) <= 26)
            and (hud.get('def') or 0) >= 180
            and (hud.get('atk') or 0) >= 240
            and (state.get('d7_boss_defeated') or ((hud.get('keys') or {}).get('blood') or 0) >= 1
                 or (depth == 7 and grid[3][6] != 'door'))
        ):
            logger.info('冬之塔深度 %d 折返深度 7 %s', depth,
                        '继续探索宝库' if state.get('d7_boss_defeated') else '讨伐隐藏首领剧作家·洛德获取 UR 戒指')
            state['want_d7_boss'] = True
            state['d7_vault_unlocked'] = False
            self._reset_bonfires_for_detour(state)
            fm7 = state['floors'].get(7)
            if fm7 is not None:
                for p7 in ((2, 6), (3, 6)):
                    fm7['done'].discard(p7)
                    fm7['walls'].discard(p7)
                    fm7['skipped'].discard(p7)
                fm7['walls'].discard((4, 6))
                fm7['skipped'].discard((4, 6))
                if (4, 6) in fm7['done']:
                    fm7['walkable'].add((4, 6))

        if state.get('want_d7_boss') and depth == 7 and not state.get('d7_vault_unlocked'):
            state['d7_vault_unlocked'] = True
            for p7 in ((2, 6), (3, 6)):
                fmem['done'].discard(p7)
                fmem['walls'].discard(p7)
                fmem['skipped'].discard(p7)
            fmem['walls'].discard((4, 6))
            fmem['skipped'].discard((4, 6))
            if (4, 6) in fmem['done']:
                fmem['walkable'].add((4, 6))

        # Trigger Depth 5 Mabel shop restock once at endgame (Depth >= 25) or after a frontier death if potions < 10.
        max_d_now = max(depth or 0, state.get('deepest_depth') or 0)
        if (
            not state.get('restock_depth5_done')
            and not state.get('want_restock_depth5')
            and not state.get('want_restock_depth1')
            and self._active_warp_target(state) is None
            and (max_d_now >= 25 or state['frontier_deaths'] >= 1)
            and (hud.get('soul') or 0) >= 180
            and depth not in no_backtrack
            and (depth in (1, 5, 25, 26) or (depth == 28 and state['frontier_deaths'] >= 1))
        ):
            if state.get('bag_stock') is None:
                logger.info('冬之塔终局/阵亡前检查行囊药水库存 (魂=%d)', hud['soul'])
                self._report_progress(state, 'healing', '核验行囊药水库存', hud=hud)
                state['want_bag_heal'] = False
                state['bag_stock'] = 0
                self.device.click(_box_button(BAG_ITEMS_BTN_BOX, 'WT_BAG_ITEMS'))  # alas-lint: allow - guarded by WINTER_TOWER_BACK
                state['still_frames'] = 0
                return 'bag_heal'
            if state['bag_stock'] < 10:
                logger.info('冬之塔药水库存偏低 (%d单位，魂=%d)，折返深度 5 商店补给药水与生命上限', state['bag_stock'], hud['soul'])
                state['want_restock_depth5'] = True
                for fm in state['floors'].values():
                    for bpos, bkind in list(fm['tiles'].items()):
                        if bkind == 'bonfire_lit':
                            fm['done'].discard(bpos)
            else:
                state['restock_depth5_done'] = True

        # Backup Depth 1 Finia shop restock if Depth 5/27 Mabel shop is sold out and potions are still low (<4 units).
        if (
            not state.get('restock_depth1_done')
            and not state.get('want_restock_depth1')
            and self._active_warp_target(state) is None
            and not state.get('want_restock_depth5')
            and (hud.get('soul') or 0) >= 60
            and depth not in no_backtrack
            and (depth == 28 or (depth == 26 and state.get('restock_depth5_done')))
        ):
            if state.get('bag_stock') is None:
                logger.info('冬之塔终局核验行囊药水库存以决定是否前往深度 1 补给 (魂=%d)', hud['soul'])
                self._report_progress(state, 'healing', '核验行囊药水库存', hud=hud)
                state['want_bag_heal'] = False
                state['bag_stock'] = 0
                self.device.click(_box_button(BAG_ITEMS_BTN_BOX, 'WT_BAG_ITEMS'))  # alas-lint: allow - guarded by WINTER_TOWER_BACK
                state['still_frames'] = 0
                return 'bag_heal'
            if state['bag_stock'] < 4:
                logger.info('冬之塔药水耗尽 (%d单位，魂=%d)，折返深度 1 菲妮娅商店补给星屑泉水', state['bag_stock'], hud['soul'])
                state['want_restock_depth1'] = True
                for fm in state['floors'].values():
                    for bpos, bkind in list(fm['tiles'].items()):
                        if bkind == 'bonfire_lit':
                            fm['done'].discard(bpos)
            else:
                state['restock_depth1_done'] = True

        # If currently on the detour destination floor, route safely to the target NPC (preferring live `npc` tile).
        def _route_to_shop_npc(reason_override=None):
            locked_c = fmem.get('locked_chests', set())
            extra_walk_npc = (fmem['walkable'] | fmem['fountains'] | locked_c) - (fmem['locked_doors'] - locked_c)
            _, npc_touch = find_reachable(grid, player_pos, extra_walk_npc, fmem['walls'])
            live_npcs = [(r, c) for r in range(8) for c in range(8) if grid[r][c] == 'npc' and (r, c) in npc_touch]
            if live_npcs:
                npc_pos = min(live_npcs, key=lambda p: npc_touch.get(p, 999))
            else:
                npc_pos = state.setdefault('npc_pos', {}).get(
                    depth, (6, 3) if depth == 5 else ((0, 3) if depth == 15 else (1, 5))
                )
                if (
                    npc_pos == player_pos
                    or grid[npc_pos[0]][npc_pos[1]] in (WALKABLE | {'wall', 'stairs', 'portal_open', 'portal_closed', 'bonfire_lit', 'bonfire_unlit'})
                ):
                    return None
            if npc_pos in npc_touch or abs(npc_pos[0] - player_pos[0]) + abs(npc_pos[1] - player_pos[1]) <= 1:
                fmem['done'].discard(npc_pos)
                reason = reason_override or (
                    'mabel_forge_detour' if state.get('want_forge_depth5')
                    else ('nero_shield_detour' if depth == 15 and state.get('want_nero_depth15')
                          else ('mabel_restock_detour' if depth == 5 and state.get('want_restock_depth5')
                                else ('finia_restock_detour' if depth == 1 and state.get('want_restock_depth1') else 'key_shop_detour')))
                )
                if abs(npc_pos[0] - player_pos[0]) + abs(npc_pos[1] - player_pos[1]) > 1:
                    adj = find_adjacent_walkable(grid, player_pos, npc_pos, extra_walk_npc, fmem['walls'])
                    pass_props = {p for p in (fmem['done'] & fmem['walkable']) if grid[p[0]][p[1]] not in WALKABLE}
                    pass_only = fmem.get('depleted_corpses', set()) | pass_props | locked_c
                    if adj is not None and adj != player_pos and adj not in pass_only:
                        wp = find_walk_waypoint(grid, player_pos, adj, extra_walk_npc, fmem['walls'], max_steps=4)
                        hop = wp if (wp is not None and fmem['attempts'].get(wp, 0) < 2) else adj
                        if hop is not None and hop not in pass_only and hop != player_pos and fmem['attempts'].get(hop, 0) < 2:
                            return self._tap_board(state, fmem, player_pos, hop, 'approach_target')
                return self._tap_board(state, fmem, player_pos, npc_pos, reason)
            return None

        warp_target = self._active_warp_target(state)
        if warp_target is not None and depth == warp_target and not (state.get('want_d7_boss') and depth == 7):
            npc_step = _route_to_shop_npc()
            if npc_step is not None:
                return npc_step
            if state.get('want_key_shop') and state['want_key_shop'].get('depth') == depth:
                if depth != 1:
                    logger.info('冬之塔深度 %s 未发现可达商店 NPC，改回深度 1 商店购买钥匙', depth)
                    state.setdefault('key_shop_depths', {1}).discard(depth)
                    state['want_key_shop']['depth'] = 1
                    self._reset_bonfires_for_detour(state)
                    warp_target = 1
                else:
                    logger.info('冬之塔深度 1 未发现可达商店 NPC，放弃本次钥匙购买折返')
                    state['want_key_shop'] = None
                    warp_target = self._active_warp_target(state)
            if state.get('want_forge_depth5') and depth == self._forge_target_depth(state):
                if depth == 5:
                    state['forge_depth5_missing'] = True
                    if (state.get('deepest_depth') or 0) >= 13:
                        logger.info('冬之塔深度 5 未发现可达梅贝尔，改赴深度 13 寻找梅贝尔锻造')
                        state['forge_depth'] = 13
                    elif (state.get('deepest_depth') or 0) >= 11 and 11 in state.get('npc_pos', {}) and not state.get('forge_depth11_missing'):
                        logger.info('冬之塔深度 5 未发现可达梅贝尔，改赴深度 11 寻找白熊锻造')
                        state['forge_depth'] = 11
                    else:
                        logger.info('冬之塔深度 5 未发现可达梅贝尔，暂缓锻造折返并返回高层')
                        state['want_forge_depth5'] = False
                elif depth == 13 and 11 in state.get('npc_pos', {}) and not state.get('forge_depth11_missing'):
                    logger.info('冬之塔深度 13 未发现可达梅贝尔，改赴深度 11 寻找白熊锻造')
                    state['forge_depth'] = 11
                else:
                    if depth == 11:
                        state['forge_depth11_missing'] = True
                    logger.info('冬之塔深度 %s 未发现可达锻造 NPC，放弃锻造折返（将在深度 27 补锻造）', depth)
                    state['want_forge_depth5'] = False
                    state['forge_missing'] = True
                self._reset_bonfires_for_detour(state)
                self._save_run_memory(state)
                warp_target = self._active_warp_target(state)
            if state.get('want_nero_depth15') and depth == 15:
                logger.info('冬之塔深度 15 未发现可达白鸦，放弃尼禄之盾折返并返回高层')
                self._defer_gear_detour(state, 'want_nero_depth15')
                warp_target = self._active_warp_target(state)
            if state.get('want_restock_depth5') and depth == 5:
                logger.info('冬之塔深度 5 未发现可达商店 NPC，返回高层继续推进')
                state['want_restock_depth5'] = False
                state['restock_depth5_done'] = True
                self._reset_bonfires_for_detour(state)
                warp_target = self._active_warp_target(state)
            if state.get('want_restock_depth1') and depth == 1:
                logger.info('冬之塔深度 1 未发现可达商店 NPC，返回高层继续推进')
                state['want_restock_depth1'] = False
                state['restock_depth1_done'] = True
                warp_target = self._active_warp_target(state)

        before = state.pop('bag_heal_before', None)
        if before is not None and hud['hp_ratio'] <= before:
            state['bag_heal_empty'] = True
        hud['bag_stock'] = state.get('bag_stock')
        hud['bag_heal_empty'] = state.get('bag_heal_empty', False)
        # After picking up the ring the lingering entity blocks the only path to the vault.
        if depth == 7 and state.get('d7_boss_defeated') and grid[2][6] == 'entity':
            fmem['deferred_enemies'].pop((2, 6), None)
            fmem['skipped'].discard((2, 6))
            fmem['done'].add((2, 6))
            fmem['walkable'].add((2, 6))
        # A waypoint is not the destination. Only carry the goal across a confirmed landing.
        goal = fmem.pop('approach_goal', None)
        target = None
        avoid = set()
        planning = fmem
        if pend and pend[2] == 'approach_target' and player_pos == pend[:2] and pend[3] != player_pos:
            planning = dict(fmem, approach_goal=goal)
            if fmem['taps'].get((player_pos, pend[3])) and not warp_target:
                # A -> B -> A. Avoid B for this decision only, without learning a false wall.
                detour = dict(fmem, walls=fmem['walls'] | {pend[3]})
                alternative = choose_next_board_target(
                    grid, player_pos, depth, state['deepest_depth'], detour, hud,
                    frontier_deaths=state['frontier_deaths'], no_backtrack_depths=no_backtrack,
                )
                if alternative and alternative[2] in ('explore_entity', 'pull_lever'):
                    logger.info('冬之塔落脚点往返 %s ↔ %s，改道至 %s', player_pos, pend[3], alternative[:2])
                    avoid.add(pend[3])
                    target = alternative
        if target is None:
            target = choose_next_board_target(
                grid, player_pos, depth, state['deepest_depth'], planning, hud,
                warp_target_depth=warp_target,
                frontier_deaths=state['frontier_deaths'],
                no_backtrack_depths=no_backtrack,
            )
        if state.get('want_d7_boss') and depth == 7 and (target is None or target[2] in ('portal_advance', 'portal_climb')):
            boss_still_alive = (grid[2][6] in ('enemy', 'boss') or grid[3][6] == 'door'
                                or (grid[2][6] == 'entity' and not state.get('d7_boss_defeated')))
            vault_pending = any(grid[r][c] in ('chest', 'book', 'pickup', 'key')
                                and (r, c) not in fmem['done'] and (r, c) not in fmem['skipped']
                                for r in range(3) for c in range(5, 8))
            if boss_still_alive or vault_pending:
                logger.warning('冬之塔深度 7 %s，暂缓本次探索', '守卫或门仍在' if boss_still_alive else '宝库仍有未探索物品')
                self._defer_gear_detour(state, 'want_d7_boss')
            else:
                logger.info('冬之塔深度 7 隐藏首领与宝库探索完成，返回高层继续推进')
                state['d7_boss_done'] = True
                state['want_d7_boss'] = False
                self._reset_bonfires_for_detour(state)
                self._save_run_memory(state)
            warp_target = self._active_warp_target(state)
            target = choose_next_board_target(
                grid, player_pos, depth, state['deepest_depth'], fmem, hud,
                warp_target_depth=warp_target,
                frontier_deaths=state['frontier_deaths'],
                no_backtrack_depths=no_backtrack,
            )
        if target is None:
            exhausted = {p for (start, p), n in fmem['taps'].items()
                         if start == player_pos and n >= MAX_BOARD_TAPS}
            # Re-open any dropped pickup/key that was transiently skipped right after inspect_after_menu (0 taps).
            recovered_drop = [
                p for p in fmem['skipped'] - exhausted
                if grid[p[0]][p[1]] in ('pickup', 'key') and fmem['attempts'].get(p, 0) == 0
            ]
            if recovered_drop:
                for p in recovered_drop:
                    fmem['skipped'].discard(p)
                target = choose_next_board_target(
                    grid, player_pos, depth, state['deepest_depth'], fmem, hud,
                    warp_target_depth=warp_target,
                    frontier_deaths=state['frontier_deaths'],
                    no_backtrack_depths=no_backtrack,
                )
        # Missing key shop purchase:
        # 1) When blocked on this floor (`target is None`), detour to Finia's shop for any affordable missing key (bronze / master).
        # 2) Before leaving via `portal_advance`, also buy missing keys when Finia is on this floor or reachable via a lit bonfire.
        if (
            state.get('want_key_shop') is None
            and (
                target is None
                or (
                    target[2] == 'portal_advance'
                    and depth not in no_backtrack
                    and (
                        depth in state.setdefault('key_shop_depths', {1})
                        or any(grid[r][c] == 'bonfire_lit' for r in range(8) for c in range(8))
                    )
                )
            )
        ):
            key_req = self._pick_needed_shop_key(state, fmem, depth, hud, blocking=(target is None))
            if key_req is not None:
                k_label = _SHOP_KEYS[key_req['key']]['label']
                logger.info('冬之塔深度 %s 缺少%s（需要%d把），前往深度 %s 商店购买',
                            depth, k_label, key_req['target_count'], key_req['depth'])
                state['want_key_shop'] = key_req
                self._reset_bonfires_for_detour(state)
                if key_req['depth'] == depth:
                    npc_step = _route_to_shop_npc('key_shop_detour')
                    if npc_step is not None:
                        return npc_step
                    state['want_key_shop'] = None
                else:
                    detour_target = choose_next_board_target(
                        grid, player_pos, depth, state['deepest_depth'], fmem, hud,
                        warp_target_depth=key_req['depth'],
                        frontier_deaths=state['frontier_deaths'],
                        no_backtrack_depths=no_backtrack,
                    )
                    if detour_target is not None:
                        target = detour_target
                    else:
                        state['want_key_shop'] = None
        if target is None and warp_target is not None and depth != warp_target:
            # Optional detour cannot backtrack from this floor; remember it and resume normal exploration.
            logger.info('冬之塔深度 %s 暂无折返深度 %s 的路径，恢复正常推进', depth, warp_target)
            no_backtrack.add(depth)
            for goal in ('want_forge_depth5', 'want_nero_depth15', 'want_d7_boss'):
                if state.get(goal):
                    self._defer_gear_detour(state, goal, consume_retry=False)
            state['want_restock_depth5'] = False
            state['want_restock_depth1'] = False
            state['want_key_shop'] = None
            target = choose_next_board_target(
                grid, player_pos, depth, state['deepest_depth'], fmem, hud,
                warp_target_depth=None,
                frontier_deaths=state['frontier_deaths'],
                no_backtrack_depths=no_backtrack,
            )
        if target is None:
            snapshot = (depth, player_pos)
            if state.get('empty_snapshot') != snapshot:
                state['empty_snapshot'] = snapshot
                state['no_target_streak'] = 0
            state['no_target_streak'] = state.get('no_target_streak', 0) + 1
            loot_guard = state.get('loot_modal_guard')
            if state['no_target_streak'] < 5 or (loot_guard is not None and not loot_guard.reached()):
                state['still_frames'] = 0
                return 'confirm_done'
            if any('portal_closed' in row for row in grid):
                # Reinspect a misread guard once. The fresh menu still has to pass the combat checks.
                retried = fmem.setdefault('guard_rechecks', set())
                for pos, enemy in list(fmem['deferred_enemies'].items()):
                    if (enemy.get('unclear_menu') and pos not in retried and pos not in exhausted
                            and grid[pos[0]][pos[1]] in INTERACTIVE
                            and pos not in fmem['walls'] and pos not in fmem['locked_doors']):
                        retried.add(pos)
                        del fmem['deferred_enemies'][pos]
                        fmem['attempts'].pop(pos, None)
                        fmem['done'].discard(pos)
                        fmem['skipped'].discard(pos)
                        state['board_scan_cache'] = None
                        state['no_target_streak'] = state['still_frames'] = 0
                        logger.info('冬之塔出口未开，重新核对菜单曾识别不全的守卫 %s', pos)
                        return 'confirm_done'
                # A torch flicker can pin an old wall over a live object. Inspect it, never assume passage.
                checked = fmem.setdefault('wall_rechecks', set())
                blocked = fmem['locked_doors'] | set(fmem['deferred_enemies'])
                for pos in sorted(fmem['walls'] - checked - blocked - fmem['done'] - fmem['skipped'] - exhausted):
                    kind = grid[pos[0]][pos[1]]
                    if kind not in ('entity', 'pickup', 'key', 'book', 'corpse', 'lever'):
                        continue
                    _, touch = find_reachable(grid, player_pos, fmem['walkable'] - {pos},
                                              (fmem['walls'] - {pos}) | blocked)
                    if pos not in touch:
                        continue
                    checked.add(pos)
                    fmem['walls'].remove(pos)
                    fmem['walkable'].discard(pos)
                    fmem['tiles'][pos] = kind
                    state['board_scan_cache'] = None
                    state['no_target_streak'] = state['still_frames'] = 0
                    logger.info('冬之塔深度 %s 出口未开，复查墙格 %s 当前识别为 %s', depth, pos, kind)
                    return 'confirm_done'
            if (
                fmem['skipped']
                and not fmem.get('skipped_recovery_done')
                and any('portal_closed' in row or 'portal_open' in row for row in grid)
            ):
                has_closed_portal = any('portal_closed' in row for row in grid)
                live_skipped = {
                    p for p in fmem['skipped']
                    if (fmem['attempts'].get(p, 0) >= 2 or (has_closed_portal and grid[p[0]][p[1]] == 'entity'))
                    and grid[p[0]][p[1]] in ('enemy', 'boss', 'chest', 'door', 'lever', 'entity', 'pickup', 'key', 'book', 'npc', 'corpse')
                }
                # Change the origin before retrying an exhausted move. Never reset its tap count.
                if live_skipped and live_skipped <= exhausted:
                    blocked = fmem['walls'] | fmem['locked_doors'] | set(fmem['deferred_enemies'])
                    walk, _ = find_reachable(grid, player_pos, extra_blocked=blocked)
                    alternatives = [
                        p for p in walk if grid[p[0]][p[1]] == 'floor' and walk[p] <= 4
                        and not fmem['taps'].get((player_pos, p)) and not fmem['attempts'].get(p)
                        and any(abs(p[0] - r) + abs(p[1] - c) == 1
                                and fmem['taps'].get((p, (r, c)), 0) < MAX_BOARD_TAPS for r, c in live_skipped)
                    ]
                    if alternatives:
                        hop = min(alternatives, key=walk.get)
                        return self._tap_board(state, fmem, player_pos, hop, 'approach_target')
                live_skipped -= exhausted
                if live_skipped:
                    fmem['skipped_recovery_done'] = True
                    for p in live_skipped:
                        fmem['skipped'].discard(p)
                        fmem['attempts'].pop(p, None)
                    state['no_target_streak'] = 0
                    state['still_frames'] = 0
                    logger.info('冬之塔深度 %s 画面稳定后复试暂跳目标: %s', depth, sorted(live_skipped))
                    return 'confirm_done'
            if (any('portal_open' in row or 'portal_closed' in row for row in grid)
                    or fmem['skipped'] or fmem['locked_doors'] or fmem['deferred_enemies']
                    or not any('stairs' in row or 'bonfire_lit' in row for row in grid)):
                open_p = [(r, c) for r in range(8) for c in range(8) if grid[r][c] == 'portal_open']
                closed_p = [(r, c) for r in range(8) for c in range(8) if grid[r][c] == 'portal_closed']
                logger.warning(
                    '冬之塔深度 %s 仍有出口或未确认目标，暂停并重试 (pos=%s open=%s closed=%s locked=%s skipped=%s deferred=%s)',
                    depth, player_pos, open_p, closed_p, sorted(fmem['locked_doors']),
                    sorted(fmem['skipped']), sorted(fmem['deferred_enemies']),
                )
                return 'stalled'
            logger.info('冬之塔深度 %s 无更多可达目标，结算本次进度', depth)
            return 'done'
        state['no_target_streak'] = 0

        tr, tc, reason = target
        need_heal = (reason in ('fight_boss_or_gatekeeper', 'bag_heal')
                     and hud['hp_ratio'] < 0.72 and not hud['bag_heal_empty'])
        if reason == 'check_bag' or need_heal:
            logger.info('冬之塔挑战强敌前检查泉水库存，HP=%.0f%%', hud['hp_ratio'] * 100)
            self._report_progress(state, 'healing', '行囊回血/检查泉水库存', hud=hud)
            state['want_bag_heal'] = need_heal
            state['bag_stock'] = 0
            if need_heal:
                state['bag_heal_before'] = hud['hp_ratio']
            self.device.click(_box_button(BAG_ITEMS_BTN_BOX, 'WT_BAG_ITEMS'))  # alas-lint: allow - guarded by WINTER_TOWER_BACK
            state['still_frames'] = 0
            return 'bag_heal'

        # For distant targets (>4 steps) or non-adjacent interactables, relay via <=4-step floor waypoints / adjacent tile
        locked_chests = fmem.get('locked_chests', set())
        toast_floors = {
            p for p, sk in fmem['tiles'].items()
            if sk in ('floor', 'door_open') and grid[p[0]][p[1]] == 'entity'
            and p not in fmem['walls'] and p not in (fmem['locked_doors'] - locked_chests)
        }
        done_corpses = {
            p for p in fmem['done']
            if grid[p[0]][p[1]] == 'corpse' and p not in fmem['walls'] and p not in fmem['locked_doors']
        }
        extra_walk = (fmem['walkable'] | fmem['fountains'] | locked_chests | toast_floors | done_corpses) - (fmem['locked_doors'] - locked_chests)
        pass_through_props = {p for p in (fmem['done'] & fmem['walkable']) if grid[p[0]][p[1]] not in WALKABLE}
        pass_through_only = fmem.get('depleted_corpses', set()) | done_corpses | pass_through_props | locked_chests | toast_floors
        if depth == 28:
            extra_walk = extra_walk | {
                (4, 2), (4, 3), (4, 4), (5, 2), (5, 3), (5, 4), (6, 2), (6, 3), (6, 4),
            }
            if fmem.get('boss_defeated'):
                extra_walk = extra_walk | {
                    (1, 2), (1, 4), (2, 2), (2, 3), (2, 4), (2, 5), (3, 2), (3, 3), (3, 4), (3, 5),
                }
        failed = {p for p, count in fmem['attempts'].items()
                  if count >= 2 and p != (tr, tc) and grid[p[0]][p[1]] in WALKABLE and grid[p[0]][p[1]] != 'blood'}
        blocked = fmem['walls'] | failed | avoid
        if depth == 28 and not fmem.get('boss_defeated'):
            blocked = blocked | {(1, 2), (1, 4), (2, 2), (2, 4), (2, 5), (3, 2), (3, 4), (3, 5)}
        need_approach = (
            reason in ('fight_boss_or_gatekeeper', 'fight_safe_deferred', 'fountain_heal', 'fountain_heal_boss', 'pull_lever', 'bonfire_light', 'bonfire_warp')
            or (reason == 'explore_entity' and fmem['attempts'].get((tr, tc), 0) >= 1)
        )
        # A direct move or its waypoint was just rejected. Verify the first step before trying another long hop.
        step_limit = 1 if (pend and pend[3] == player_pos and fmem['attempts'].get(pend[:2])) else 4
        hop = None
        if need_approach and abs(tr - player_pos[0]) + abs(tc - player_pos[1]) > 1:
            adj = find_adjacent_walkable(grid, player_pos, (tr, tc), extra_walk, blocked)
            if adj is not None and adj != player_pos:
                if adj in pass_through_only or grid[adj[0]][adj[1]] == 'blood':
                    # A looted corpse can still offer another search. Probe once only after crossing failed.
                    if (pend and pend[:2] == (tr, tc) and pend[3] == player_pos
                            and abs(adj[0] - player_pos[0]) + abs(adj[1] - player_pos[1]) == 1
                            and (adj in done_corpses or (adj in fmem.get('depleted_corpses', ())
                                                        and grid[adj[0]][adj[1]] == 'entity'))
                            and adj not in locked_chests and adj not in fmem['deferred_enemies']
                            and adj not in fmem.setdefault('probed_corpses', set())):
                        fmem['probed_corpses'].add(adj)
                        logger.info('冬之塔跨越失败，复查已搜刮遗体 %s', adj)
                        return self._tap_board(state, fmem, player_pos, adj, 'approach_target')
                    wp = find_walk_waypoint(grid, player_pos, (tr, tc), extra_walk, blocked, max_steps=4)
                    hop = wp if (wp is not None and fmem['attempts'].get(wp, 0) < 2) else None
                else:
                    wp = find_walk_waypoint(grid, player_pos, adj, extra_walk, blocked, max_steps=step_limit)
                    hop = wp if (wp is not None and fmem['attempts'].get(wp, 0) < 2) else adj
        else:
            wp = find_walk_waypoint(grid, player_pos, (tr, tc), extra_walk, blocked, max_steps=step_limit)
            if wp is not None and wp != player_pos and wp != (tr, tc):
                hop = wp
        if hop is not None and hop in pass_through_only:
            hop = None
        if hop is not None and hop != player_pos and hop != (tr, tc) and fmem['attempts'].get(hop, 0) < 2:
            if reason in ('explore_entity', 'pull_lever'):
                fmem['approach_goal'] = target
                logger.info('冬之塔经 %s 接近 %s [%s]', hop, (tr, tc), reason)
            return self._tap_board(state, fmem, player_pos, hop, 'approach_target')
        if failed and reason != 'escape_prop' and (tr, tc) not in find_reachable(grid, player_pos, extra_walk, blocked)[1]:
            # Try a 1-step hop along the unblocked path first so transient input locks (e.g. delayed loot modal)
            # or rejected multi-step hops do not immediately stall the whole floor.
            step1 = find_walk_waypoint(grid, player_pos, (tr, tc), extra_walk, fmem['walls'], max_steps=1)
            if step1 is not None and step1 != player_pos and fmem['attempts'].get(step1, 0) < 2:
                return self._tap_board(state, fmem, player_pos, step1, 'approach_target')
            probed = fmem.setdefault('probed_corpses', set())
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nb = (player_pos[0] + dr, player_pos[1] + dc)
                if not (0 <= nb[0] < 8 and 0 <= nb[1] < 8):
                    continue
                if (
                    (nb in done_corpses or (nb in fmem.get('depleted_corpses', ()) and grid[nb[0]][nb[1]] == 'entity'))
                    and nb not in locked_chests
                    and nb not in fmem['deferred_enemies']
                    and nb not in fmem['walls']
                    and nb not in probed
                    and (tr, tc) in find_reachable(grid, nb, extra_walk, fmem['walls'] | {player_pos})[1]
                ):
                    probed.add(nb)
                    for fp in failed:
                        fmem['attempts'].pop(fp, None)
                    logger.info('冬之塔跨越受阻，复查相邻已搜刮遗体 %s', nb)
                    return self._tap_board(state, fmem, player_pos, nb, 'approach_target')
            logger.warning('冬之塔绕开无效路径后仍无法接近 %s', (tr, tc))
            return 'stalled'
        return self._tap_board(state, fmem, player_pos, (tr, tc), reason)

    def _run_tower_loop(self):
        """Drive the Winter Tower dungeon state loop until completion, power wall, or clarity wait."""
        self._wt_stall_depth = None
        self._wt_skip = None
        self._wt_settle_wait = None
        state = {
            'current_depth': None,
            'deepest_depth': None,
            'frontier_deaths': 0,
            'floors': {},
            'npc_pos': {1: (1, 5), 5: (6, 3), 15: (0, 3)},
            'free_train_checked': set(),
            'has_vorpal': False,
            'vorpal_ur': False,
            'want_forge_depth5': False,
            'forge_depth': None,
            'forge_depth5_missing': False,
            'forge_depth11_missing': False,
            'forge_missing': False,
            'has_nero_shield': False,
            'want_nero_depth15': False,
            'nero_shield_done': False,
            'want_d7_boss': False,
            'd7_boss_done': False,
            'd7_vault_unlocked': False,
            'exchange_scrolls': 0,
            'flags_restored': False,
            'want_key_shop': None,
            'key_shop_exhausted': set(),
            'key_shop_depths': {1},
            'key_shop_leave_after_confirm': False,
            'last_keys': {},
            'combat': _new_combat_ctx(),
            'was_in_combat': False,
            'pending_target': None,
            'pending_fight': None,
            'last_fight_pos': None,
            'last_hp_ratio': 1.0,
            'prev_board': None,
            'still_frames': 0,
            'want_bag_heal': False,
            'bag_heal_empty': False,
            'spell_card_picked': False,
            'empty_modal_waits': 0,
            'no_target_streak': 0,
            'stall': Timer(90).start(),
            'session': Timer(1800).start(),
            'action': Timer(0.6),
        }

        for _ in self.loop(timeout=2400, skip_first=True):
            img = self.device.image

            # 1. Loading & Clarity recovery
            if self.appear(assets.WINTER_TOWER_LOADING, offset=(10, 10)):
                self.device.stuck_record_clear()
                state['stall'].reset()
                state['prev_board'] = None
                continue
            clarity_res = self._handle_clarity_if_shown()
            if clarity_res is True:
                state['stall'].reset()
                continue
            if isinstance(clarity_res, int):
                self._report_progress(state, 'paused', f'澄明度不足，{clarity_res} 分钟后继续', force=True)
                return ('no_clarity', clarity_res)

            overlay_guard = None
            if not state['action'].reached():
                release_mode = self._action_release_mode(state, img)
                if not release_mode:
                    continue
                if release_mode == 'overlay':
                    overlay_guard = (state['action'], state.get('action_kind'), state.get('action_min'))
                    state['action_kind'] = None
                    state['action_min'] = None
                else:
                    state['action'].clear()
                    state['action_kind'] = None
                    state['action_min'] = None
            else:
                state['action_kind'] = None
                state['action_min'] = None
            prev_was_board = state.pop('last_loop_was_board', False)
            if not prev_was_board:
                state['board_scan_cache'] = None
                state['hud_ocr_cache'] = None
                state['enc_ocr_cache'] = None

            # 2. Dedicated modal handlers
            if self.appear(assets.WINTER_TOWER_DEATH_MODAL, offset=OFFSET):
                self._record_tower_death(state)
                state['combat'] = _new_combat_ctx()
                state['pending_target'] = None
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                state['bag_heal_empty'] = False
                self.device.click(assets.WINTER_TOWER_DEATH_MODAL)
                state['action'] = Timer(2.5).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_SETTLE_CONFIRM, offset=(15, 35)):
                self.device.click(_settlement_button(detect_generic_pink_modal(self.device.image)))
                self._wt_settle_wait = Timer(1.5).start()
                return 'done'

            if self.appear(assets.WINTER_TOWER_BOSS_WARN, offset=OFFSET):
                state['pending_target'] = None
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                # Boss warning dims the HUD, so never rely on dimmed player_hp_ratio(img).
                # If _handle_floating_menu already approved clicking 战斗 (`pending_fight`), confirm it!
                pf = state.get('pending_fight')
                state['pending_fight'] = None
                if pf is not None:
                    logger.info('冬之塔确认挑战强敌/首领')
                    prev_cctx = state.get('combat') or {}
                    state['combat'] = _new_combat_ctx()
                    state['combat']['last_hp_ratio'] = state.get('last_hp_ratio', 1.0)
                    state['combat']['enemy_name'] = prev_cctx.get('enemy_name', '')
                    state['combat']['enemy_hp'] = prev_cctx.get('enemy_hp')
                    state['combat']['enemy_pos'] = prev_cctx.get('enemy_pos')
                    state['combat']['is_mabel_fight'] = bool(prev_cctx.get('is_mabel_fight'))
                    self.device.click(assets.WINTER_TOWER_BOSS_WARN)
                else:
                    logger.info('冬之塔暂缓挑战强敌，先探索其他区域')
                    self.device.click(_box_button(BOSS_WARN_CANCEL_BOX, 'WT_BOSS_CANCEL'))
                state['action'] = Timer(1.2).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_LETHAL_WARN, offset=OFFSET):
                cctx = state['combat']
                if not cctx['items_checked_empty']:
                    cctx['want_watch'] = False
                    cctx['want_wine'] = False
                    self.device.click(_box_button(LETHAL_ITEM_BOX, 'WT_LETHAL_ITEMS'))
                elif cctx.get('lethal_saves', 0) < 4:
                    cctx['lethal_saves'] = cctx.get('lethal_saves', 0) + 1
                    if not cctx['defended_once']:
                        cctx['try_defend'] = True
                    else:
                        cctx['try_dodge'] = True
                    self.device.click(_box_button(LETHAL_CANCEL_BOX, 'WT_LETHAL_CANCEL'))
                else:
                    self.device.click(assets.WINTER_TOWER_LETHAL_WARN)
                state['action'] = Timer(1.4).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_EQUIP_COMPARE, offset=OFFSET):
                _clear_interrupted_tap(state)
                if self._handle_equip_compare(state, img) is False:
                    return 'stalled'
                if state.get('equip_same_tries', 0) == 0:
                    _chain_loot_guard(state)
                state['action'] = Timer(1.2).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_SPELL_CHOOSE, offset=OFFSET):
                _clear_interrupted_tap(state)
                if not state['spell_card_picked']:
                    idx = choose_spell_card(img)
                    logger.info('冬之塔三选一法术: 选择卡片 %d', idx)
                    self.device.click(_box_button(SPELL_CARDS[idx], f'WT_SPELL_CARD_{idx}'))
                    state['spell_card_picked'] = True
                    state['action'] = Timer(0.7).start()
                else:
                    self.device.click(assets.WINTER_TOWER_SPELL_CHOOSE)
                    state['spell_card_picked'] = False
                    state['prev_board'] = None
                    state['still_frames'] = 0
                    _chain_loot_guard(state)
                    state['action'] = Timer(3.2).start()
                state['stall'].reset()
                continue
            state['spell_card_picked'] = False

            if self.appear(assets.WINTER_TOWER_ALTAR_MODAL, offset=OFFSET):
                _clear_interrupted_tap(state)
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                if state.get('last_hp_ratio', 0.0) >= 0.72:
                    logger.info('冬之塔盲愚的献祭台: HP充足，确认献祭换取永久属性')
                    self.device.click(_box_button(ALTAR_CONFIRM_BOX, 'WT_ALTAR_CONFIRM'))
                else:
                    logger.info('冬之塔盲愚的献祭台: HP偏低，离开祭坛')
                    self.device.click(assets.WINTER_TOWER_ALTAR_MODAL)
                state['action'] = Timer(1.2).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_MAGIC_MODAL, offset=OFFSET):
                _clear_interrupted_tap(state)
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                self._handle_magic_modal(state)
                state['action'] = Timer(0.9).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_ITEMS_MODAL, offset=OFFSET):
                _clear_interrupted_tap(state)
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                prefer_large = state.get('last_hp_ratio', 1.0) < 0.45
                use_btn, state['bag_stock'] = read_bag_heal(img, prefer_large=prefer_large)
                if state['want_bag_heal'] and state.get('last_hp_ratio', 1.0) < 0.75:
                    if use_btn:
                        logger.info('冬之塔行囊道具: 使用泉水回复生命 (库存=%d单位)', state['bag_stock'])
                        self.device.click(_box_button(use_btn, 'WT_BAG_USE'))
                        state['want_bag_heal'] = False
                        state.pop('bag_stock', None)
                        state['action'] = Timer(1.0).start()
                        state['stall'].reset()
                        continue
                    state['bag_heal_empty'] = True
                state['want_bag_heal'] = False
                self.device.click(assets.WINTER_TOWER_ITEMS_MODAL)
                state['action'] = Timer(0.9).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_SETTINGS_MODAL, offset=OFFSET):
                _clear_interrupted_tap(state)
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                if state.get('want_restart') and self._can_start_new_run():
                    self.device.click(_box_button(SETTINGS_RESTART_BOX, 'WT_SETTINGS_RESTART'))
                else:
                    state['want_restart'] = False
                    self.device.click(assets.WINTER_TOWER_SETTINGS_MODAL)
                state['action'] = Timer(1.0).start()
                continue

            if self.appear(assets.WINTER_TOWER_RESTART_MODAL, offset=OFFSET):
                _clear_interrupted_tap(state)
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                if state.get('want_restart') and self._can_start_new_run():
                    self.device.click(assets.WINTER_TOWER_RESTART_MODAL)
                    state['want_restart'] = False
                    state['restarting_pending'] = True
                    state['run_counted'] = False
                else:
                    state['want_restart'] = False
                    self.device.click(_box_button((610, 408, 748, 444), 'WT_RESTART_CANCEL'))
                state['action'] = Timer(1.5).start()
                continue

            # 3. Combat items popup (check BEFORE bottom dialog!), bottom dialogs, and generic pink modals
            ci_modal = detect_combat_items_modal(img)
            if ci_modal is not None:
                cctx = state['combat']
                names = []
                if cctx.get('want_watch'):
                    row_xy = find_combat_item_row(img, ci_modal, ('怀表', '兔子'), seen_names=names)
                    cctx['want_watch'] = False
                    if row_xy is not None:
                        logger.info('冬之塔战斗道具: 使用兔子的怀表重置击溃冷却')
                        self.device.click(_point_button(*row_xy, name='WT_COMBAT_ITEM_WATCH'))  # alas-lint: allow - guarded by detect_combat_items_modal
                    else:
                        cctx['watch_checked_empty'] = True
                        self.device.click(_point_button(*ci_modal['leave_xy'], name='WT_COMBAT_ITEM_LEAVE'))  # alas-lint: allow - guarded by detect_combat_items_modal
                elif cctx.get('want_wine'):
                    row_xy = find_combat_item_row(img, ci_modal, ('海兰', '里斯', '兰里', '饮用后'),
                                                  exclude=('0次', '冷却'), seen_names=names)
                    if row_xy is None and not cctx.get('wine_rechecked'):
                        cctx['wine_rechecked'] = True
                        state['action'] = Timer(0.35).start()
                        continue
                    cctx['want_wine'] = False
                    if row_xy is not None:
                        state.pop('wine_recheck_depth', None)
                        cctx['wine_used'] = cctx.get('wine_used', 0) + 1
                        cctx['wine_cd'] = 4
                        logger.info('冬之塔战斗道具: 饮用海兰里斯酒获得连续2次行动 (%d/5)', cctx['wine_used'])
                        self.device.click(_point_button(*row_xy, name='WT_COMBAT_ITEM_WINE'))  # alas-lint: allow - guarded by detect_combat_items_modal
                    else:
                        absent = not cctx.get('wine_used') and combat_items_confirm_no_wine(ci_modal, names)
                        if absent:
                            state['wine_recheck_depth'] = min(28, (state.get('deepest_depth') or 0) + 5)
                            logger.info('冬之塔战斗道具: 未持有酒，推进至深度 %d 或发现酒后复查', state['wine_recheck_depth'])
                        cctx['wine_empty'] = absent or bool(cctx.get('wine_missed'))
                        cctx['wine_missed'] = True
                        cctx['wine_cd'] = 10
                        self.device.click(_point_button(*ci_modal['leave_xy'], name='WT_COMBAT_ITEM_LEAVE'))  # alas-lint: allow - guarded by detect_combat_items_modal
                else:
                    hp_now = cctx.get('last_hp_ratio', state.get('last_hp_ratio', 0.0))
                    row_xy = None
                    if hp_now < 0.42:
                        row_xy = find_combat_item_row(
                            img, ci_modal, (('泉', '大'), ('星', '大'), ('泉', '六'), ('泉', '·'), '60%'),
                            seen_names=names)
                    if row_xy is None:
                        row_xy = find_combat_item_row(
                            img, ci_modal, ('星屑', '屑泉', '星泉', '泉水', '泉', '恢复', '回复', '生命'),
                            seen_names=names)
                    if row_xy is None:
                        cctx['items_checked_empty'] = True
                        self.device.click(_point_button(*ci_modal['leave_xy'], name='WT_COMBAT_ITEM_LEAVE'))  # alas-lint: allow - guarded by detect_combat_items_modal
                    elif hp_now < 0.65:
                        logger.info('冬之塔战斗道具: 使用泉水回复生命 (HP=%.0f%%)', hp_now * 100)
                        self.device.click(_point_button(*row_xy, name='WT_COMBAT_ITEM_HEAL'))  # alas-lint: allow - guarded by detect_combat_items_modal
                    else:
                        self.device.click(_point_button(*ci_modal['leave_xy'], name='WT_COMBAT_ITEM_LEAVE'))  # alas-lint: allow - guarded by detect_combat_items_modal
                if any('酒' in name for name in names):
                    state.pop('wine_recheck_depth', None)
                state['action'] = Timer(1.3).start()
                state['stall'].reset()
                continue

            if has_ending_screen(img):
                self._clear_floor_failure()
                self._clear_run_memory()
                if (state.get('want_restart') or getattr(self.config, 'ResonanceWinterTower_RestartNewRun', False)) and self._can_start_new_run():
                    logger.info('冬之塔结局画面: 自动点击重新开始开启下一局')
                    _reset_run_state(state)
                    state['want_restart'] = True
                    state['restart_reason'] = 'cleared'
                    self.device.click(_box_button(ENDING_RESTART_BOX, 'WT_ENDING_RESTART'))  # alas-lint: allow - guarded by has_ending_screen
                    state['action'] = Timer(1.2).start()
                    state['stall'].reset()
                    continue
                logger.info('冬之塔已抵达通关结局画面，退出返回活动页')
                self._report_progress(state, 'cleared', '已通关冬之塔', force=True)
                return 'done'

            is_top_dlg = detect_top_dialog(img)
            can_skip = has_story_skip_button(img)
            if not can_skip:
                self._wt_skip = None
            if detect_bottom_dialog(img) or is_top_dlg or can_skip:
                _clear_interrupted_tap(state)
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                state['difficulty_select_tries'] = 0
                state['difficulty_start_tries'] = 0
                if state.pop('pending_run_start', False):
                    self._record_new_run_started()
                dialog_menu = None if (can_skip or is_top_dlg) else detect_floating_menu(img)
                if dialog_menu is not None and dialog_menu['rows']:
                    opts = read_floating_menu_options(img, dialog_menu)
                    speaker = ocr_text_lines(img[568:602, 175:360], scale=2, stretch=True)
                    pick_idx = 0
                    for i, opt in enumerate(opts):
                        if any(k in opt for k in ('赴约', '挑战', '接受', '同意', '继续', '确认', '是')):
                            pick_idx = i
                            break
                    logger.info('冬之塔剧情选项 %s (说话人=%s) -> click[%d]', opts, speaker or '?', pick_idx)
                    if any(k in speaker for k in ('梅贝尔', '梅贝')) or any('赴约' in o for o in opts):
                        state['combat'] = _new_combat_ctx()
                        state['combat']['enemy_name'] = '梅贝尔'
                        state['combat']['is_mabel_fight'] = True
                    cx, cy = dialog_menu['rows'][pick_idx]
                    self.device.click_record_clear()
                    self.device.click(_point_button(cx, cy, f'WT_DIALOG_CHOICE_{pick_idx}'))  # alas-lint: allow - guarded by detect_floating_menu
                    state['action'] = Timer(1.2).start()
                    state['stall'].reset()
                    continue
                if can_skip:
                    self._skip_story(img, is_top_dlg)
                else:
                    dlg_roi = img[40:155, 180:1100] if is_top_dlg else img[570:685, 180:1100]
                    prev_dlg = state.get('prev_dialog')
                    if prev_dlg is None or prev_dlg.shape != dlg_roi.shape or float(np.abs(dlg_roi.astype(np.int16) - prev_dlg.astype(np.int16)).mean()) > 1.0:
                        self.device.click_record_clear()
                    state['prev_dialog'] = dlg_roi.copy()
                    tap_box = TOP_DIALOG_TAP_BOX if is_top_dlg else BOTTOM_DIALOG_TAP_BOX
                    self.device.click(_box_button(tap_box, 'WT_DIALOG_NEXT'))  # alas-lint: allow - guarded by detect_bottom_dialog/detect_top_dialog
                state['action'] = Timer(0.7).start()
                state['stall'].reset()
                continue
            state['prev_dialog'] = None

            modal = detect_generic_pink_modal(img)
            if modal is not None:
                cctx = state['combat']
                # The generic bottom-right button overlaps 释放 while the codex is fading in.
                if (cctx.get('magic_pending') and modal['x1'] <= 85 and modal['x2'] >= 1190
                        and modal['y1'] <= 55 and modal['y2'] >= 665):
                    if not cctx.get('magic_rechecked'):
                        cctx['magic_rechecked'] = True
                        state['action'] = Timer(0.35).start()
                        continue
                    cctx['selected_card'] = None
                    cctx.pop('magic_pending')
                    cctx['last_no_spell_orbs'] = cctx.get('last_orbs', -1)
                    self.device.click(_box_button(MAGIC_CLOSE_BOX, 'WT_CODEX_CLOSE'))  # alas-lint: allow - full codex after WT_COMBAT_MAGIC
                    state['action'] = Timer(0.9).start()
                    continue
                # A delayed modal (e.g. lore inspect or chest drop) interrupts any in-flight board tap
                _clear_interrupted_tap(state)

                # Guard against repeated identical modal frames so a missed button never triggers infinite clicks.
                m_crop = img[modal['y1']:modal['y2'], modal['x1']:modal['x2']]
                prev_m = state.get('prev_modal_crop')
                if prev_m is not None and prev_m.shape == m_crop.shape and float(np.abs(m_crop.astype(np.int16) - prev_m.astype(np.int16)).mean()) < 1.2:
                    state['same_modal_clicks'] = state.get('same_modal_clicks', 0) + 1
                else:
                    state['same_modal_clicks'] = 0
                    state['confirm_submitted'] = False
                state['prev_modal_crop'] = m_crop.copy()
                if state['same_modal_clicks'] >= 3:
                    logger.warning('冬之塔弹窗连续 %d 次点击无变化，安全停止本轮探索', state['same_modal_clicks'])
                    return 'stalled'
                if state['same_modal_clicks'] == 2:
                    logger.warning('冬之塔弹窗无响应，改点右上角关闭按钮')
                    self.device.click(_point_button(*modal['close_xy'], name='WT_MODAL_CLOSE_X'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                    state['action'] = Timer(1.0).start()
                    state['stall'].reset()
                    continue

                # Check nested centered confirmation dialogs (`确认锻造` / `确认购买`) BEFORE underlying forge/shop modals.
                confirm = detect_confirm_modal(img, modal)
                if confirm is not None:
                    state.pop('loot_modal_guard', None)
                    state.pop('loot_chain_left', None)
                    state['empty_modal_waits'] = 0
                    if state.get('confirm_submitted'):
                        logger.warning('冬之塔确认弹窗已提交且结果未变化，取消以避免重复消费')
                        self.device.click(_point_button(*confirm['cancel_xy'], name='WT_CONFIRM_CANCEL'))  # alas-lint: allow - guarded by detect_confirm_modal
                    elif confirm['kind'] == 'forge':
                        budget_ok = confirm['cost'] is None or state.get('last_soul') is None or confirm['cost'] <= state['last_soul']
                        rem_ok = confirm['remain'] is None or confirm['remain'] >= 0
                        if state.get('pending_forge_confirm') and confirm['is_vorpal_target'] and budget_ok and rem_ok:
                            state['pending_forge_confirm'] = False
                            state['confirm_submitted'] = True
                            logger.info('冬之塔确认锻造: %s (消耗=%s 剩余=%s)', confirm['title'], confirm['cost'], confirm['remain'])
                            self.device.click(_point_button(*confirm['confirm_xy'], name='WT_FORGE_CONFIRM'))  # alas-lint: allow - guarded by detect_confirm_modal
                        else:
                            state['pending_forge_confirm'] = False
                            logger.warning('冬之塔锻造确认条件不匹配，点击取消 (%s)', confirm['body'])
                            self.device.click(_point_button(*confirm['cancel_xy'], name='WT_FORGE_CANCEL'))  # alas-lint: allow - guarded by detect_confirm_modal
                    else:
                        if state.get('pending_shop_confirm'):
                            state['pending_shop_confirm'] = False
                            state['confirm_submitted'] = True
                            logger.info('冬之塔确认购买: %s (消耗=%s)', confirm['title'], confirm['cost'])
                            self.device.click(_point_button(*confirm['confirm_xy'], name='WT_SHOP_CONFIRM'))  # alas-lint: allow - guarded by detect_confirm_modal
                        else:
                            logger.warning('冬之塔无待确认购买意图，取消弹窗')
                            self.device.click(_point_button(*confirm['cancel_xy'], name='WT_SHOP_CONFIRM_CANCEL'))  # alas-lint: allow - guarded by detect_confirm_modal
                    state['action'] = Timer(1.0).start()
                    state['stall'].reset()
                    continue

                title = read_modal_title(img, modal)
                # Wait briefly if modal is mid-fade (empty title) so Equip Compare / Forge renders cleanly
                if not title and state['empty_modal_waits'] < 2:
                    state['empty_modal_waits'] += 1
                    if overlay_guard is not None and (overlay_guard[0].limit - overlay_guard[0].current_time()) > 0.5:
                        state['action'], state['action_kind'], _ = overlay_guard
                        state['action_min'] = Timer(0.5).start()
                    else:
                        state['action'] = Timer(0.5).start()
                    continue
                state['empty_modal_waits'] = 0
                title_zh = re.sub(r'[^\u4e00-\u9fff]+', '', title)
                if any(k in title_zh for k in ('锻造', '商店', '货摊', '白鸦', '图鉴', '鉴', '宝典', '死亡', '失败', '结算')):
                    state.pop('loot_modal_guard', None)
                    state.pop('loot_chain_left', None)
                else:
                    _chain_loot_guard(state)
                logger.info('冬之塔弹窗: %s', title)
                if title.startswith('学会'):
                    self._dismiss_learned_spell(modal)
                    state['prev_modal_crop'] = None
                    state['stall'].reset()
                    continue
                lx, ly = modal['left_btn_xy']
                left_roi = img[max(0, ly - 16):min(720, ly + 16), max(0, lx - 55):min(1280, lx + 55)]
                has_left_btn = left_roi.size > 0 and float(left_roi.max()) > 130.0 and float(left_roi.mean()) > 32.0
                if '装备比较' in title_zh:
                    if self._handle_equip_compare(state, img, modal=modal) is False:
                        return 'stalled'
                elif any(k in title_zh for k in ('图鉴', '鉴', '宝典')) and combat_state(img) is None:
                    self.device.click(_box_button(MAGIC_CLOSE_BOX, 'WT_CODEX_CLOSE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif '锻造成功' in title_zh:
                    cx = (modal['x1'] + modal['x2']) // 2
                    cy = modal['y2'] - 38
                    self.device.click(_point_button(cx, cy, name='WT_FORGE_SUCCESS_OK'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif '锻造' in title_zh:
                    finfo = inspect_forge_modal(img)
                    self._track_equipped_weapon(state, '勇剑沃帕尔' if finfo['is_vorpal_ur'] else finfo['weapon'])
                    if finfo['is_vorpal_target'] and finfo['can_forge']:
                        logger.info('冬之塔梅贝尔锻造: 强化 %s', finfo['weapon'])
                        self._report_progress(state, 'forging', f"梅贝尔锻造 · 强化 {finfo['weapon']}")
                        state['pending_forge_confirm'] = True
                        self.device.click(_box_button(FORGE_BTN_BOX, 'WT_FORGE_ENHANCE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                    else:
                        if finfo['is_vorpal_ur']:
                            logger.info('冬之塔梅贝尔锻造完成: 已进化为 %s', finfo['weapon'])
                        elif state.get('want_forge_depth5'):
                            logger.info('冬之塔梅贝尔锻造: 暂时不可强化或武器未核实 (%s)', finfo['weapon'])
                            self._defer_gear_detour(state, 'want_forge_depth5')
                        self.device.click(_point_button(*modal['right_btn_xy'], name='WT_FORGE_LEAVE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif '兑换' in title_zh or ('白鸦' in title_zh and '糖' in title_zh):
                    self._handle_candy_exchange(state, img, modal, title_zh)
                elif '研修' in title_zh:
                    state['free_train_checked'].add(state['current_depth'] or 0)
                    train_soul = ocr_int(img[108:145, 960:1075])
                    if train_soul is None:
                        train_soul = state.get('last_soul') or 0
                    train_budget = _shop_budget(state, train_soul) if state.get('train_clicks', 0) < 3 else 0
                    # Keep a small reserve for potions/fountains while spending surplus in-run souls on spells.
                    spell_budget = min(400, max(0, train_budget - 90)) if train_budget >= 180 else 0
                    free_xy = find_free_training_row(img, budget=spell_budget)
                    if free_xy is not None:
                        state['train_clicks'] = state.get('train_clicks', 0) + 1
                        logger.info('冬之塔魔法研修: 学习法术 (预算=%d魂, 第%d次)', spell_budget, state['train_clicks'])
                        self.device.click(_point_button(*free_xy, name='WT_TRAIN_FREE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                    else:
                        state['train_clicks'] = 0
                        self.device.click(_point_button(*modal['right_btn_xy'], name='WT_TRAIN_LEAVE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif '认' in title_zh and '买' in title_zh and not any(k in title_zh for k in ('商店', '道具', '道县')):
                    self.device.click(_point_button(*modal['right_btn_xy'], name='WT_SHOP_CONFIRM'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif any(k in title_zh for k in ('购买', '买道', '商店')):
                    hud_now = read_hud_stats(img)
                    shop_soul = ocr_int(img[108:145, 960:1075])
                    if shop_soul is None or (state.get('shop_last_soul') is not None and shop_soul < 50 and state['shop_last_soul'] >= 300):
                        shop_soul = ocr_int(img[108:145, 960:1075], stretch=True)
                    if shop_soul is None or (state.get('shop_last_soul') is not None and shop_soul < 50 and state['shop_last_soul'] >= 300):
                        shop_soul = hud_now.get('soul') or state.get('last_soul')
                    soul_now = _shop_budget(state, shop_soul or 0)
                    max_d = max(state.get('current_depth') or 0, state.get('deepest_depth') or 0)
                    is_mabel_shop = any(x in title_zh for x in ('梅贝', '梅尔', '梅'))
                    if not is_mabel_shop and state.get('current_depth'):
                        state.setdefault('key_shop_depths', {1}).add(state['current_depth'])
                    modal_keys = read_shop_held_keys(img)
                    last_keys = state.get('last_keys')
                    if not isinstance(last_keys, dict):
                        last_keys = {}
                        state['last_keys'] = last_keys
                    held_keys = {}
                    for k_name in ('bronze', 'master'):
                        v = modal_keys.get(k_name)
                        if v is None:
                            v = last_keys.get(k_name)
                        if v is None:
                            v = (hud_now.get('keys') or {}).get(k_name)
                        held_keys[k_name] = v or 0
                        if modal_keys.get(k_name) is not None:
                            last_keys[k_name] = modal_keys[k_name]
                    big_cap = 12
                    potion_cap = 15
                    hp_cap = 15
                    if state.get('shop_last_soul') is not None and shop_soul is not None:
                        if shop_soul < state['shop_last_soul']:
                            state['shop_same_soul'] = 0
                            self.device.click_record_clear()
                        else:
                            state['shop_same_soul'] = state.get('shop_same_soul', 0) + 1
                    hit = None
                    bought_kind = None
                    leave_key_detour = state.pop('key_shop_leave_after_confirm', False)
                    active_key_req = state.get('want_key_shop')
                    if not leave_key_detour and state.get('shop_same_soul', 0) < 2:
                        # Focused key purchase (or opportunistic purchase inside Finia's shop for any known locked door/chest).
                        shop_key_req = active_key_req
                        if shop_key_req is None and not is_mabel_shop:
                            exhausted = state.setdefault('key_shop_exhausted', set())
                            for fm_any in state.get('floors', {}).values():
                                for lpos, lreq in fm_any.get('lock_keys', {}).items():
                                    if lpos not in fm_any.get('locked_doors', set()) or not lreq:
                                        continue
                                    lk, ln = lreq
                                    if lk in _SHOP_KEYS and lk not in exhausted and max_d >= _SHOP_KEYS[lk]['unlock_depth']:
                                        need_cnt = max(1, int(ln))
                                        if held_keys[lk] < need_cnt and soul_now >= _SHOP_KEYS[lk]['cost']:
                                            shop_key_req = {'key': lk, 'target_count': need_cnt, 'opportunistic': True}
                                            break
                                if shop_key_req is not None:
                                    break
                        if shop_key_req is not None and not is_mabel_shop:
                            k_name = shop_key_req['key']
                            spec = _SHOP_KEYS[k_name]
                            need_cnt = max(1, int(shop_key_req.get('target_count', 1)))
                            if held_keys[k_name] >= need_cnt:
                                if active_key_req is not None:
                                    state['want_key_shop'] = None
                                    self._reset_bonfires_for_detour(state)
                                    leave_key_detour = True
                            elif (shop_soul or 0) >= spec['cost']:
                                hit = find_shop_buy_row(img, spec['keywords'])
                                if hit is not None:
                                    bought_kind = f'key_{k_name}'
                                elif max_d >= spec['unlock_depth'] and not state.get('shop_scrolled'):
                                    state.setdefault('key_shop_exhausted', set()).add(k_name)
                                    if active_key_req is not None:
                                        state['want_key_shop'] = None
                                        self._reset_bonfires_for_detour(state)
                                        leave_key_detour = True
                            elif active_key_req is not None:
                                state['want_key_shop'] = None
                                self._reset_bonfires_for_detour(state)
                                leave_key_detour = True
                        # Buy top-of-list small potions and max HP before scrolling down for 星屑泉水·大 so one swipe covers all items.
                        if (
                            hit is None
                            and not leave_key_detour
                            and not state.get('want_key_shop')
                            and not state.get('shop_scrolled')
                            and soul_now >= 30
                            and state.get('shop_potions_bought', 0) < potion_cap
                            and not state.get('shop_small_done')
                        ):
                            hit = find_shop_buy_row(img, ('星屑', '屑泉', '星泉', '泉水'))
                            if hit is not None:
                                bought_kind = 'small'
                            else:
                                state['shop_small_done'] = True
                        if (
                            hit is None
                            and not leave_key_detour
                            and not state.get('want_key_shop')
                            and not state.get('shop_scrolled')
                            and state.get('shop_hp_bought', 0) < hp_cap
                            and _can_buy_hp(state, soul_now)
                        ):
                            hit = find_shop_buy_row(img, ('生命上限', '提升生命'))
                            if hit is not None:
                                bought_kind = 'hp'
                        if (
                            hit is None
                            and not leave_key_detour
                            and not state.get('want_key_shop')
                            and max_d >= 5
                            and soul_now >= 60
                            and state.get('shop_big_potions_bought', 0) < big_cap
                            and not state.get('shop_big_done')
                        ):
                            hit = find_shop_buy_row(img, (('泉', '大'), ('星', '大'), ('泉', '六'), ('星', '六'), ('泉', '·')))
                            if hit is not None:
                                bought_kind = 'big'
                            elif not state.get('shop_scrolled') and hasattr(self.device, 'swipe'):
                                logger.info('冬之塔商店向下滚动查找星屑泉水·大')
                                self.device.swipe((700, 480), (700, 220), duration=0.45, name='WT_SHOP_SCROLL')
                                state['shop_scrolled'] = True
                                state['shop_last_soul'] = None
                                state['action'] = Timer(0.9).start()
                                state['stall'].reset()
                                continue
                            else:
                                state['shop_big_done'] = True
                    if hit is not None:
                        cur_soul = shop_soul or 0
                        logger.info('冬之塔商店购买: %s (当前魂=%d)', hit[2], cur_soul)
                        self._report_progress(state, 'shopping', f'商店采购 · {hit[2]}', hud={'soul': cur_soul})
                        state['shop_last_soul'] = cur_soul
                        if bought_kind and bought_kind.startswith('key_'):
                            k_name = bought_kind[4:]
                            cost_k = _SHOP_KEYS[k_name]['cost']
                            state['last_soul'] = max(0, cur_soul - cost_k)
                            last_keys[k_name] = held_keys[k_name] + 1
                            if active_key_req is not None and active_key_req.get('key') == k_name:
                                need_cnt = max(1, int(active_key_req.get('target_count', 1)))
                                if held_keys[k_name] + 1 >= need_cnt:
                                    state['want_key_shop'] = None
                                    state['key_shop_leave_after_confirm'] = True
                                    self._reset_bonfires_for_detour(state)
                        elif bought_kind == 'big':
                            state['shop_big_potions_bought'] = state.get('shop_big_potions_bought', 0) + 1
                            state['last_soul'] = max(0, cur_soul - 60)
                        elif bought_kind == 'small':
                            state['shop_potions_bought'] = state.get('shop_potions_bought', 0) + 1
                            state['last_soul'] = max(0, cur_soul - 30)
                        elif bought_kind == 'hp':
                            state['shop_hp_bought'] = state.get('shop_hp_bought', 0) + 1
                            state['last_soul'] = max(0, cur_soul - 90)
                        state['pending_shop_confirm'] = True
                        self.device.click(_point_button(hit[0], hit[1], name='WT_SHOP_BUY'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                    else:
                        state['shop_scrolled'] = False
                        state['shop_big_done'] = False
                        state['shop_small_done'] = False
                        state['shop_last_soul'] = None
                        state['shop_same_soul'] = 0
                        if state.get('want_key_shop'):
                            if is_mabel_shop and state['want_key_shop'].get('depth') == state.get('current_depth'):
                                # Opened Mabel instead of Finia: fall back to Depth 1 Finia rather than marking keys sold out.
                                state.setdefault('key_shop_depths', {1}).discard(state['current_depth'])
                                state['want_key_shop']['depth'] = 1
                            else:
                                state['want_key_shop'] = None
                            self._reset_bonfires_for_detour(state)
                        if state.get('want_restock_depth5') and (state.get('current_depth') == 5 or '梅' in title_zh):
                            state['want_restock_depth5'] = False
                            state['restock_depth5_done'] = True
                            state.pop('bag_stock', None)
                        if state.get('want_restock_depth1') and (state.get('current_depth') == 1 or '菲' in title_zh):
                            state['want_restock_depth1'] = False
                            state['restock_depth1_done'] = True
                            state.pop('bag_stock', None)
                        if state.get('current_depth') == 27:
                            state['depth27_shop_done'] = True
                            state['restock_depth5_done'] = True
                        self.device.click(_point_button(*modal['right_btn_xy'], name='WT_SHOP_LEAVE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif '选择难度' in title_zh or '难度' in title_zh:
                    tries = state.get('difficulty_start_tries', 0)
                    if tries >= 2:
                        logger.warning('冬之塔选择难度未能开局（澄明度不足，需要 50 点），取消并按恢复时间排期')
                        state['want_restart'] = False
                        state['restarting_pending'] = False
                        state['pending_run_start'] = False
                        state['difficulty_start_tries'] = 0
                        state['difficulty_select_tries'] = 0
                        self.device.click(_box_button(DIFFICULTY_CANCEL_BOX, 'WT_DIFFICULTY_CANCEL'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                        return ('no_clarity', compute_clarity_wait_minutes(None, cost=CLARITY_COST_NEW_RUN))
                    if tries == 0 and not self._can_start_new_run():
                        logger.info('冬之塔今日开启局数已达上限，取消新棋局')
                        state['want_restart'] = False
                        state['restarting_pending'] = False
                        self.device.click(_box_button(DIFFICULTY_CANCEL_BOX, 'WT_DIFFICULTY_CANCEL'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                        return 'done'
                    target_diff = getattr(self.config, 'ResonanceWinterTower_Difficulty', 'mengmei')
                    diff_info = inspect_difficulty_modal(img, target=target_diff)
                    if diff_info['need_select'] and state.get('difficulty_select_tries', 0) < 2:
                        logger.info('冬之塔选择难度: 切换至 %s (当前 %s)', diff_info['target'], diff_info['selected'])
                        state['difficulty_select_tries'] = state.get('difficulty_select_tries', 0) + 1
                        self.device.click(_box_button(diff_info['target_box'], 'WT_DIFFICULTY_TAB'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                        state['action'] = Timer(0.9).start()
                        state['stall'].reset()
                        continue
                    if tries == 0:
                        logger.info('冬之塔选择难度: 以 %s 开始新棋局', diff_info['target'])
                        _reset_run_state(state)
                        state['pending_run_start'] = True
                        state['difficulty_start_tries'] = 1
                        diff_name = DIFFICULTY_LABELS.get(diff_info['target'], diff_info['target'])
                        self._report_progress(state, 'starting', f'开启新棋局（{diff_name}）', force=True)
                    else:
                        logger.info('冬之塔选择难度: 等待开局响应重试 (%d/2)', tries + 1)
                        state['want_restart'] = False
                        state['restarting_pending'] = False
                        state['difficulty_start_tries'] = tries + 1
                    self.device.click(_box_button(diff_info['start_box'], 'WT_DIFFICULTY_START'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                    state['action'] = Timer(4.5).start()
                    state['stall'].reset()
                    continue
                elif '开启新的棋局' in title_zh:
                    if state.get('want_restart') and self._can_start_new_run():
                        state['want_restart'] = False
                        state['restarting_pending'] = True
                        state['run_counted'] = False
                        self.device.click(_point_button(*modal['right_btn_xy'], name='WT_RESTART_CONFIRM'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                    else:
                        state['want_restart'] = False
                        self.device.click(_point_button(*modal['left_btn_xy'], name='WT_RESTART_CANCEL'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif '获' in title_zh and '得' in title_zh and has_left_btn:
                    self.device.click(_point_button(lx, ly, name='WT_EQUIP_NOW'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif '倒下' in title_zh:
                    self._record_tower_death(state)
                    state['combat'] = _new_combat_ctx()
                    state['pending_target'] = None
                    state['bag_heal_empty'] = False
                    self.device.click(_point_button(*modal['right_btn_xy'], name='WT_DEATH_OK'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                    state['action'] = Timer(2.5).start()
                    state['stall'].reset()
                    continue
                elif '战利品' in title_zh:
                    self._clear_post_combat_area(state)
                    state['was_in_combat'] = False
                    self.device.click(_point_button(*modal['right_btn_xy'], name='WT_LOOT_CLOSE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif '是你的胜利' in title_zh:
                    # Mabel's 3-familiar combat clear popup — click 继续 and keep going to the post-battle story / next floor.
                    self._clear_post_combat_area(state)
                    state['was_in_combat'] = False
                    self.device.click(_point_button(*modal['right_btn_xy'], name='WT_MABEL_VICTORY_OK'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif '结算' in title_zh or any(k in title_zh for k in ('通关', '结局')):
                    self._clear_floor_failure()
                    self._clear_run_memory()
                    if '结算' in title_zh:
                        confirm = _settlement_button(modal, 'WT_VICTORY_OK')
                    else:
                        confirm = _point_button(*modal['right_btn_xy'], name='WT_VICTORY_OK')
                    self.device.click(confirm)  # alas-lint: allow - guarded by detect_generic_pink_modal
                    if getattr(self.config, 'ResonanceWinterTower_RestartNewRun', False) and self._can_start_new_run():
                        logger.info('冬之塔通关完成，今日局数未达上限，准备自动重开下一局')
                        _reset_run_state(state)
                        state['want_restart'] = True
                        state['restart_reason'] = 'cleared'
                    else:
                        logger.info('冬之塔已通关，结算本次进度')
                        if '结算' in title_zh:
                            self._wt_settle_wait = Timer(1.5).start()
                        self._report_progress(state, 'cleared', '已通关冬之塔', force=True)
                        return 'done'
                else:
                    self.device.click(_point_button(*modal['right_btn_xy'], name='WT_MODAL_CLOSE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                state['pending_target'] = None
                state['action'] = Timer(1.0).start()
                state['stall'].reset()
                continue
            state['empty_modal_waits'] = 0
            state['shop_scrolled'] = False
            state['exchange_scrolls'] = 0
            state['prev_modal_crop'] = None
            state['same_modal_clicks'] = 0
            state['confirm_submitted'] = False

            # 4. Active combat loop
            cst = combat_state(img)
            if cst == 'animating':
                state['was_in_combat'] = True
                state['death_counted'] = False
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                ambush = state.pop('inspect_after_menu', None)
                if ambush is not None and state.get('last_fight_pos') is None:
                    state['last_fight_pos'] = ambush[1]
                self.device.stuck_record_clear()
                state['stall'].reset()
                state['prev_board'] = None
                continue
            if cst == 'ready':
                state['was_in_combat'] = True
                state['death_counted'] = False
                state.pop('loot_modal_guard', None)
                state.pop('loot_chain_left', None)
                ambush = state.pop('inspect_after_menu', None)
                if ambush is not None and state.get('last_fight_pos') is None:
                    state['last_fight_pos'] = ambush[1]
                self._handle_combat_turn(state)
                _set_action_wait(state, 1.1, 'combat_turn')
                state['stall'].reset()
                state['prev_board'] = None
                continue

            # Right after combat ends, wait briefly for boss death animation / delayed loot popup
            if state.get('was_in_combat'):
                state['was_in_combat'] = False
                self._clear_post_combat_area(state)
                state['pending_target'] = None
                state['prev_board'] = None
                state['still_frames'] = 0
                _set_action_wait(state, 2.2, 'combat_end')
                continue

            # 5. Board floating action menu
            menu = detect_floating_menu(img)
            if menu is not None:
                wait_s = self._handle_floating_menu(state, menu)
                if wait_s is None:
                    logger.warning('冬之塔无法安全关闭菜单，停止本轮探索')
                    return 'stalled'
                _set_action_wait(state, wait_s, 'menu_click')
                continue

            if overlay_guard is not None:
                # Overlay-only early release was not taken over by any modal/combat/menu handler;
                # restore the original protection deadline instead of falling through to board exploration.
                state['action'], state['action_kind'], state['action_min'] = overlay_guard
                continue

            state['menu_dismiss_tries'] = 0
            state['menu_refused'] = False
            state['menu_tries'] = 0

            # 6. Board exploration
            if self.appear(assets.WINTER_TOWER_BACK, offset=OFFSET) or match_winter_tower_back(img):
                state['last_loop_was_board'] = True
                if state.get('want_restart'):
                    if self._can_start_new_run():
                        self.device.click(_box_button(SETTINGS_GEAR_BOX, 'WT_OPEN_SETTINGS'))
                        _set_action_wait(state, 1.0)
                        continue
                    state['want_restart'] = False
                    return 'done'
                if state['session'].reached() and not state.get('pending_fight'):
                    self._save_run_memory(state)
                    logger.info('冬之塔达到单次 30 分钟保存点，结算观测者之魂并在 1 分钟后自动续跑')
                    self._report_progress(state, 'settled', '到达阶段保存点，已结算待续跑', force=True)
                    return 'yield'
                step = self._step_board_explore(state)
                if step == 'restart':
                    _set_action_wait(state, 0.6)
                    continue
                if step == 'stalled':
                    stall_depth = state.get('deepest_depth') or state.get('current_depth')
                    cur_fmem = state['floors'].get(state.get('current_depth')) or {}
                    is_combat_wall = state.get('frontier_deaths', 0) >= 1 or bool(cur_fmem.get('deferred_enemies'))
                    self._save_run_memory(state)
                    if (
                        is_combat_wall
                        and self._peek_floor_failure(stall_depth) >= MAX_FRONTIER_DEATHS
                        and self._request_floor_fail_restart(state, stall_depth)
                    ):
                        _set_action_wait(state, 0.6)
                        continue
                    self._wt_stall_depth = stall_depth if is_combat_wall else None
                    self._report_progress(state, 'stalled', '棋盘推进受阻，已结算等待重试', force=True)
                    return 'stalled'
                if step == 'done':
                    self._save_run_memory(state)
                    self._report_progress(state, 'settled', '当前进度已结算保存', force=True)
                    return 'done'
                if step == 'tapped':
                    _set_action_wait(state, 0.8, 'board_tap')
                elif step in ('bag_heal', 'no_player', 'confirm_done'):
                    _set_action_wait(state, 0.8)
                if state['stall'].reached():
                    stall_depth = state.get('deepest_depth') or state.get('current_depth')
                    cur_fmem = state['floors'].get(state.get('current_depth')) or {}
                    is_combat_wall = state.get('frontier_deaths', 0) >= 1 or bool(cur_fmem.get('deferred_enemies'))
                    self._save_run_memory(state)
                    if (
                        is_combat_wall
                        and self._peek_floor_failure(stall_depth) >= MAX_FRONTIER_DEATHS
                        and self._request_floor_fail_restart(state, stall_depth)
                    ):
                        state['stall'].reset()
                        continue
                    self._wt_stall_depth = stall_depth if is_combat_wall else None
                    self._report_progress(state, 'stalled', '棋盘等待超时，已结算等待重试', force=True)
                    return 'stalled'
                continue

            # 7. Returned unexpectedly to event hub
            if self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET):
                self._report_progress(state, 'settled', '已返回活动页并保存进度', force=True)
                return 'done'

            if state['stall'].reached():
                self._report_progress(state, 'stalled', '运行超时，已结算等待重试', force=True)
                return 'stalled'

        self._save_run_memory(state)
        logger.info('冬之塔达到单次运行时长上限，保存进度并结算观测者之魂，1 分钟后自动续跑')
        self._report_progress(state, 'settled', '达到单次时长上限，已结算待续跑', force=True)
        return 'yield'
