"""Lightweight per-profile Winter Tower state shared by the task and WebUI."""

import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from deploy.atomic import atomic_write
from module.resonance.state_store import instance_state_path, instance_stem, load_section, save_section

# Top-level config/*.json is enumerated as a scheduler instance by alas_instance().
WINTER_TOWER_STATE_DIR = Path('config/state')
SERVER_TZ = timezone(timedelta(hours=8))

DIFFICULTY_LABELS = {
    'mengmei': '蒙昧',
    'mizui': '迷醉',
    'emeng': '噩梦',
    'chiyu': '痴愚',
}

REASON_LABELS = {
    'fight_boss_or_gatekeeper': '挑战首领/守门怪',
    'fight_safe_deferred': '清理可击败怪物',
    'portal_advance': '前往下一层传送门',
    'bonfire_light': '点燃篝火',
    'bonfire_warp': '使用篝火传送',
    'blood_event': '调查有字的血痕',
    'fountain_heal': '前往泉水回复',
    'fountain_heal_boss': '战前前往泉水回复',
    'pull_lever': '拉动机关拉杆',
    'mabel_forge_detour': '找梅贝尔锻造沃帕尔 UR',
    'nero_shield_detour': '回深度 15 换尼禄之盾 UR',
    'd7_boss_detour': '回深度 7 讨伐剧作家·洛德',
    'mabel_restock_detour': '回深度 5 商店补给药水',
    'finia_restock_detour': '回深度 1 商店补给药水',
    'bronze_key_shop_detour': '回深度 1 商店购买钥匙',
    'key_shop_detour': '前往商店购买钥匙',
    'explore_entity': '探索棋盘事件',
    'approach_target': '移动接近目标',
    'escape_prop': '绕开障碍物',
    'bag_heal': '打开行囊回血',
    'check_bag': '检查行囊泉水库存',
}


def winter_tower_day_key(now=None):
    """Server day key switching at 05:00 UTC+8."""
    dt = now or datetime.now(SERVER_TZ)
    if dt.tzinfo is not None:
        dt = dt.astimezone(SERVER_TZ)
    return (dt - timedelta(hours=5)).date().isoformat()


def winter_tower_state_path(config_name, state_dir=None):
    """Return consolidated per-instance state path under `config/state/` for `config_name`."""
    base = Path(state_dir) if state_dir is not None else WINTER_TOWER_STATE_DIR
    return instance_state_path(config_name, state_dir=base)


def winter_tower_memory_path(config_name, state_dir=None):
    """Return consolidated per-instance state path storing Winter Tower floor memory."""
    base = Path(state_dir) if state_dir is not None else WINTER_TOWER_STATE_DIR
    return instance_state_path(config_name, state_dir=base)


_LAYOUT_CHAR = {
    'wall': '#',
    'stairs': 'S',
    'portal_open': 'P',
    'portal_closed': 'P',
    'bonfire_lit': 'B',
    'bonfire_unlit': 'B',
    'fountain': 'F',
    'dry_fountain': 'F',
    'door': 'D',
    'door_open': 'D',
}


def floor_layout_fingerprint(grid):
    """Encode immutable structural cells of an 8x8 board (ignoring player, mobs, loot, animations, door state)."""
    if not isinstance(grid, (list, tuple)) or len(grid) != 8:
        return ''
    chars = []
    for row in grid:
        if not isinstance(row, (list, tuple)) or len(row) != 8:
            return ''
        for cell in row:
            chars.append(_LAYOUT_CHAR.get(cell, '.'))
    return ''.join(chars)


def layout_matches(saved_fp, live_grid):
    """Verify a cached 64-char structural fingerprint matches the live 8x8 board."""
    if not isinstance(saved_fp, str) or len(saved_fp) != 64:
        return False
    live_fp = floor_layout_fingerprint(live_grid)
    if len(live_fp) != 64:
        return False
    saved_struct = sum(ch != '.' for ch in saved_fp)
    live_struct = sum(ch != '.' for ch in live_fp)
    if saved_struct < 4 or live_struct < 4:
        return False
    # Fixed landmarks (`S`, `P`, `B`, `F`) must never contradict each other or turn into walls.
    for a, b in zip(saved_fp, live_fp):
        if a in 'SPBF' and b in 'SPBF' and a != b:
            return False
        if (a in 'SPB' and b == '#') or (b in 'SPB' and a == '#'):
            return False
    saved_walls = {i for i, ch in enumerate(saved_fp) if ch == '#'}
    live_walls = {i for i, ch in enumerate(live_fp) if ch == '#'}
    union_w = saved_walls | live_walls
    if union_w:
        jaccard = len(saved_walls & live_walls) / float(len(union_w))
        if jaccard < 0.85:
            return False
    return True


def _pos_key(pos):
    return f'{pos[0]},{pos[1]}'


def _parse_pos_key(key):
    if not isinstance(key, str) or ',' not in key:
        return None
    parts = key.split(',', 1)
    try:
        r, c = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    return (r, c) if (0 <= r < 8 and 0 <= c < 8) else None


def serialize_floor_memory(fmem, grid=None):
    """Serialize only verified stable terrain and completed interactions (never pending combat/shop/forge)."""
    layout = fmem.get('layout') or (floor_layout_fingerprint(grid) if grid is not None else '')
    if len(layout) != 64:
        return None

    def _pts(name):
        return sorted([int(p[0]), int(p[1])] for p in fmem.get(name, set()) if isinstance(p, tuple) and len(p) == 2)

    lock_keys = {}
    for pos, req in fmem.get('lock_keys', {}).items():
        if isinstance(pos, tuple) and len(pos) == 2 and isinstance(req, (list, tuple)) and len(req) == 2:
            lock_keys[_pos_key(pos)] = [req[0], int(req[1])]
    fountain_prices = {
        _pos_key(pos): int(price)
        for pos, price in fmem.get('fountain_prices', {}).items()
        if isinstance(pos, tuple) and len(pos) == 2 and isinstance(price, int)
    }
    fountain_leaves = {}
    for pos, rec in fmem.get('fountain_leaves', {}).items():
        if isinstance(pos, tuple) and len(pos) == 2 and isinstance(rec, dict):
            fountain_leaves[_pos_key(pos)] = {
                'reason': rec.get('reason'),
                'price': rec.get('price'),
                'soul': rec.get('soul', 0),
                'hp_ratio': rec.get('hp_ratio', 1.0),
                'checks': int(rec.get('checks', 1)),
            }
    return {
        'layout': layout,
        'done': _pts('done'),
        'walls': _pts('walls'),
        'walkable': _pts('walkable'),
        'stairs': _pts('stairs'),
        'portals': _pts('portals'),
        'fountains': _pts('fountains'),
        'locked_doors': _pts('locked_doors'),
        'locked_chests': _pts('locked_chests'),
        'lock_keys': lock_keys,
        'fountain_prices': fountain_prices,
        'fountain_leaves': fountain_leaves,
    }


def deserialize_floor_memory(raw, live_grid, base_mem):
    """Validate and merge persisted floor memory into `base_mem`; returns True on match, False on mismatch."""
    if not isinstance(raw, dict) or not layout_matches(raw.get('layout'), live_grid):
        return False

    def _read_pts(name):
        out = set()
        for item in raw.get(name, ()):
            if isinstance(item, (list, tuple)) and len(item) == 2:
                r, c = item
                if isinstance(r, int) and isinstance(c, int) and 0 <= r < 8 and 0 <= c < 8:
                    out.add((r, c))
        return out

    base_mem['layout'] = raw['layout']
    has_locked_chests_field = 'locked_chests' in raw
    for key in ('walls', 'walkable', 'stairs', 'fountains', 'locked_doors', 'locked_chests'):
        base_mem.setdefault(key, set()).update(_read_pts(key))
    for pos in _read_pts('portals'):
        if live_grid[pos[0]][pos[1]] not in (
            'floor', 'door_open', 'blood', 'dry_fountain', 'pit',
            'bonfire_lit', 'bonfire_unlit', 'stairs', 'wall',
        ):
            base_mem.setdefault('portals', set()).add(pos)
    # Legacy saves before `locked_chests` existed recorded sealed chests in `locked_doors` as hard blockers;
    # drop non-door legacy entries so they re-verify on resume instead of permanently blocking levers behind them.
    if not has_locked_chests_field:
        legacy_non_doors = {pos for pos in base_mem['locked_doors'] if live_grid[pos[0]][pos[1]] != 'door'}
        base_mem['locked_doors'].difference_update(legacy_non_doors)
    else:
        for pos in base_mem['locked_doors']:
            if live_grid[pos[0]][pos[1]] in ('chest', 'book'):
                base_mem['locked_chests'].add(pos)
    # Never treat a tile currently displaying a live enemy, pickup, key, or unlit bonfire as `done`.
    for pos in _read_pts('done'):
        if live_grid[pos[0]][pos[1]] not in ('enemy', 'boss', 'pickup', 'key', 'bonfire_unlit'):
            base_mem['done'].add(pos)
    for k, req in (raw.get('lock_keys') or {}).items():
        pos = _parse_pos_key(k)
        if pos is not None and pos in base_mem['locked_doors'] and isinstance(req, (list, tuple)) and len(req) == 2:
            base_mem['lock_keys'][pos] = (req[0], int(req[1]))
    for k, price in (raw.get('fountain_prices') or {}).items():
        pos = _parse_pos_key(k)
        if pos is not None and isinstance(price, int):
            base_mem['fountain_prices'][pos] = price
    for k, rec in (raw.get('fountain_leaves') or {}).items():
        pos = _parse_pos_key(k)
        if pos is not None and isinstance(rec, dict) and rec.get('reason') in ('hp_full', 'no_soul', 'unreadable'):
            base_mem['fountain_leaves'][pos] = dict(rec)
    return True


def validate_memory_for_run(mem, difficulty, depth, hud):
    """Verify persisted run cache matches active difficulty and character progression (rejects external restarts)."""
    if not isinstance(mem, dict) or mem.get('version') != 1 or not mem.get('run_id'):
        return False
    if mem.get('difficulty') != difficulty:
        return False
    if not isinstance(mem.get('floors'), dict):
        return False
    saved_hp = mem.get('max_hp') or 0
    saved_atk = mem.get('atk') or 0
    saved_def = mem.get('def') or 0
    saved_deep = mem.get('deepest_depth') or 1
    cur_hp = (hud or {}).get('max_hp') or 0
    cur_atk = (hud or {}).get('atk') or 0
    cur_def = (hud or {}).get('def') or 0
    hp_dropped = saved_hp > 0 and cur_hp > 0 and cur_hp < int(saved_hp * 0.70)
    atk_dropped = saved_atk > 0 and cur_atk > 0 and cur_atk < int(saved_atk * 0.65)
    def_dropped = saved_def > 0 and cur_def > 0 and cur_def < int(saved_def * 0.65)
    # A single equipment swap (e.g. HP-halving ring or weapon change) only lowers one stat;
    # require at least two stats to drop sharply (or a Depth 1 starter reset) to reject the cache.
    if sum((hp_dropped, atk_dropped, def_dropped)) >= 2:
        return False
    if depth == 1 and saved_deep >= 3 and saved_hp >= 400 and cur_hp and cur_hp <= 360 and (not cur_atk or cur_atk <= 90):
        return False
    return True


def new_run_id():
    return uuid.uuid4().hex[:12]


def load_winter_tower_memory(config_name, state_dir=None):
    """Load persisted per-instance floor memory cache; returns empty dict on missing/corrupt data."""
    if not isinstance(config_name, str) or not config_name.strip():
        return {}
    base = Path(state_dir) if state_dir is not None else WINTER_TOWER_STATE_DIR
    legacy = base / f'resonance_winter_tower_mem_{instance_stem(config_name)}.json'
    data = load_section(config_name, 'winter_tower_mem', {}, state_dir=base, legacy_path=legacy)
    return data if isinstance(data, dict) else {}


def save_winter_tower_memory(config_name, data, state_dir=None):
    """Atomically save per-instance floor memory cache into `resonance_<profile>.json`."""
    if not isinstance(config_name, str) or not config_name.strip():
        return
    base = Path(state_dir) if state_dir is not None else WINTER_TOWER_STATE_DIR
    save_section(config_name, 'winter_tower_mem', data, state_dir=base)


def clear_winter_tower_memory(config_name, state_dir=None):
    """Remove per-instance floor memory cache on new run start, restart, or full clear."""
    if not isinstance(config_name, str) or not config_name.strip():
        return
    base = Path(state_dir) if state_dir is not None else WINTER_TOWER_STATE_DIR
    save_section(config_name, 'winter_tower_mem', None, state_dir=base)
    legacy = base / f'resonance_winter_tower_mem_{instance_stem(config_name)}.json'
    try:
        if legacy.exists():
            legacy.unlink()
    except OSError:
        pass


def load_winter_tower_state(config_name, state_dir=None):
    """Load persisted Winter Tower state tolerantly; return empty dict on failure."""
    if not isinstance(config_name, str) or not config_name.strip():
        return {}
    base = Path(state_dir) if state_dir is not None else WINTER_TOWER_STATE_DIR
    legacy = base / f'resonance_winter_tower_{instance_stem(config_name)}.json'
    data = load_section(config_name, 'winter_tower', {}, state_dir=base, legacy_path=legacy)
    return data if isinstance(data, dict) else {}


def save_winter_tower_state(config_name, data, state_dir=None):
    """Atomically save Winter Tower state dict into `resonance_<profile>.json`."""
    if not isinstance(config_name, str) or not config_name.strip():
        return
    base = Path(state_dir) if state_dir is not None else WINTER_TOWER_STATE_DIR
    save_section(config_name, 'winter_tower', data, state_dir=base)


def format_depth_label(depth):
    if not isinstance(depth, int) or depth <= 0:
        return ''
    if depth >= 28:
        return '深度 ???（终局）'
    return f'深度 {depth}'


def format_board_action(reason, target=None):
    label = REASON_LABELS.get(reason, '探索棋盘')
    if target is not None and len(target) == 2:
        return f'探索中 · {label} ({target[0]},{target[1]})'
    return f'探索中 · {label}'


def _format_updated(ts, now_ts=None):
    if not isinstance(ts, (int, float)) or ts <= 0:
        return ''
    dt = datetime.fromtimestamp(ts)
    now_dt = datetime.fromtimestamp(now_ts if now_ts is not None else time.time())
    if dt.date() == now_dt.date():
        return dt.strftime('%H:%M:%S')
    return dt.strftime('%m-%d %H:%M')


def format_winter_tower_status(data, daily_limit=None, today=None, now_ts=None):
    """Format persisted Winter Tower state for Overview lines and the settings card."""
    if not isinstance(data, dict) or not data:
        return {
            'has_data': False,
            'overview_lines': [],
            'depth_text': '暂无记录',
            'action': '',
            'stats_line': '',
            'runs_line': '',
            'updated_text': '',
        }

    day = today or winter_tower_day_key()
    runs = data.get('runs', 0) if data.get('day') == day else 0
    if not isinstance(runs, int) or runs < 0:
        runs = 0
    fail_depth = data.get('fail_depth')
    fail_count = data.get('fail_count', 0)
    if not isinstance(fail_depth, int) or not isinstance(fail_count, int) or fail_count <= 0:
        fail_depth, fail_count = None, 0

    prog = data.get('progress')
    if not isinstance(prog, dict):
        prog = {}

    depth = prog.get('depth')
    deepest = prog.get('deepest')
    depth_lbl = format_depth_label(depth)
    deepest_lbl = format_depth_label(deepest)
    diff_raw = prog.get('difficulty')
    diff_lbl = DIFFICULTY_LABELS.get(diff_raw, '') if isinstance(diff_raw, str) else ''

    action = str(prog.get('action') or '').strip()
    updated_text = _format_updated(prog.get('updated_at'), now_ts=now_ts)

    # Build human-readable location header
    loc_parts = []
    if depth_lbl:
        loc_parts.append(depth_lbl)
    elif fail_depth:
        loc_parts.append(format_depth_label(fail_depth))
    if deepest_lbl and deepest != depth:
        loc_parts.append(f'最深 {deepest_lbl}')
    if diff_lbl:
        loc_parts.append(diff_lbl)
    depth_text = ' · '.join(loc_parts) if loc_parts else '未进入棋盘'

    # Character stats snapshot
    stat_parts = []
    hp = prog.get('hp')
    hp_max = prog.get('hp_max')
    if isinstance(hp, int) and isinstance(hp_max, int) and hp_max > 0:
        stat_parts.append(f'HP {hp}/{hp_max}')
    elif isinstance(prog.get('hp_pct'), int):
        stat_parts.append(f"HP {prog['hp_pct']}%")
    atk = prog.get('atk')
    defense = prog.get('def')
    if isinstance(atk, int) and isinstance(defense, int):
        stat_parts.append(f'攻{atk}/防{defense}')
    soul = prog.get('soul')
    if isinstance(soul, int):
        stat_parts.append(f'魂 {soul}')
    obs = prog.get('observer_soul')
    if isinstance(obs, int):
        stat_parts.append(f'观测 {obs}')
    orbs = prog.get('orbs')
    if isinstance(orbs, int):
        stat_parts.append(f'宝珠 {orbs}')
    stats_line = ' · '.join(stat_parts)

    # Runs & deaths summary
    run_parts = []
    try:
        lim = int(daily_limit) if daily_limit is not None else None
    except (TypeError, ValueError):
        lim = None
    if lim is not None and lim > 0:
        run_parts.append(f'今日 {runs}/{lim} 局')
    elif runs > 0 or data.get('day') == day:
        run_parts.append(f'今日 {runs} 局')
    f_deaths = prog.get('frontier_deaths')
    if isinstance(f_deaths, int) and f_deaths > 0:
        run_parts.append(f'前沿阵亡 {f_deaths} 次')
    elif fail_depth and fail_count > 0:
        run_parts.append(f'{format_depth_label(fail_depth)}连续受阻 {fail_count} 次')
    runs_line = ' · '.join(run_parts)

    # Overview lines (max 2 compact lines for ALAS's built-in 10s Overview update)
    overview_lines = []
    line1_parts = []
    if depth_lbl:
        line1_parts.append(f'{depth_lbl}（{diff_lbl}）' if diff_lbl else depth_lbl)
    elif diff_lbl:
        line1_parts.append(diff_lbl)
    if action:
        line1_parts.append(action)
    if line1_parts:
        overview_lines.append('｜'.join(line1_parts))

    line2_parts = []
    if isinstance(hp, int) and isinstance(hp_max, int) and hp_max > 0:
        line2_parts.append(f'HP {hp}/{hp_max}')
    elif isinstance(prog.get('hp_pct'), int):
        line2_parts.append(f"HP {prog['hp_pct']}%")
    if isinstance(soul, int):
        line2_parts.append(f'魂 {soul}')
    if isinstance(obs, int):
        line2_parts.append(f'观测 {obs}')
    if runs_line:
        line2_parts.append(runs_line)
    if updated_text:
        line2_parts.append(updated_text)
    if line2_parts:
        overview_lines.append(' · '.join(line2_parts))

    has_data = bool(prog or runs > 0 or fail_count > 0)
    return {
        'has_data': has_data,
        'overview_lines': overview_lines if has_data else [],
        'depth_text': depth_text,
        'action': action or '等待下一次运行',
        'stats_line': stats_line,
        'runs_line': runs_line,
        'updated_text': updated_text,
    }
