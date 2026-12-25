"""Lightweight per-profile Winter Tower state shared by the task and WebUI."""

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from deploy.atomic import atomic_write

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
    'mabel_restock_detour': '回深度 5 商店补给药水',
    'finia_restock_detour': '回深度 1 商店补给药水',
    'bronze_key_shop_detour': '回深度 1 商店购买钥匙',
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
    """Return path under `config/state/` for `config_name`."""
    stem = Path(str(config_name or 'default')).stem or 'default'
    base = Path(state_dir) if state_dir is not None else WINTER_TOWER_STATE_DIR
    return base / f'resonance_winter_tower_{stem}.json'


def load_winter_tower_state(config_name, state_dir=None):
    """Load persisted Winter Tower state tolerantly; return empty dict on failure."""
    if not isinstance(config_name, str) or not config_name.strip():
        return {}
    path = winter_tower_state_path(config_name, state_dir=state_dir)
    try:
        with path.open('r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_winter_tower_state(config_name, data, state_dir=None):
    """Atomically save Winter Tower state dict under `config/state/`."""
    if not isinstance(config_name, str) or not config_name.strip():
        return
    path = winter_tower_state_path(config_name, state_dir=state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(str(path), json.dumps(data, ensure_ascii=False, indent=2))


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
