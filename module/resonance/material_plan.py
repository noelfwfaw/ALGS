"""Supported Siege rewards, ordered targets and per-profile planner progress."""

import json
import re
import tempfile
from datetime import datetime, time, timedelta
from pathlib import Path
from uuid import uuid4

from filelock import FileLock

from deploy.atomic import atomic_read_bytes, atomic_write
from module.config.deep import deep_get, deep_set
from module.config.utils import DEFAULT_TIME
from module.resonance.dispatch_stock import SERVER_TZ, dispatch_day
from module.resonance.state_store import (
    STATE_DIR, instance_state_path, instance_stem, load_section, update_section,
)


TASK = 'ResonanceMaterialPlanner'

# Stage, displayed reward slot, zh-CN, zh-TW, en-US, ja-JP.
MATERIALS = {
    'GoldPart': ('Order', 0, '纯金零件', '純金零件', 'Pure Gold Part', '純金部品'),
    'MoleGlasses': ('Order', 1, '鼹鼠的墨镜', '鼴鼠的墨鏡', 'Mole Sunglasses', 'モグラのサングラス'),
    'PowerUnit': ('Order', 2, '动力单元', '動力單元', 'Power Unit', '動力ユニット'),
    'BlastSac': ('Blade', 0, '爆虫鸣袋', '爆蟲鳴袋', 'Blast Bug Sound Sac', '爆虫の鳴き袋'),
    'SawWheel': ('Blade', 1, '劫掠锯轮', '劫掠鋸輪', 'Raider Saw Wheel', '略奪の鋸車'),
    'BirchTentacle': ('Blade', 2, '桦树触手', '樺樹觸手', 'Birch Tentacle', 'カバノキの触手'),
    'NoiseEnzyme': ('Lantern', 0, '噪音激酶', '噪音激酶', 'Noise Kinase', '騒音キナーゼ'),
    'GuardHelmet': ('Lantern', 1, '镇护盔', '鎮護盔', 'Guard Helmet', '鎮護の兜'),
    'NightBamboo': ('Lantern', 2, '夜行笠', '夜行笠', 'Nightwalker Hat', '夜行笠'),
    'DragonSkull': ('Material', 0, '骨龙头骨', '骨龍頭骨', 'Bone Dragon Skull', '骨竜の頭骨'),
    'DragonSpine': ('Material', 1, '骨龙脊骨', '骨龍脊骨', 'Bone Dragon Spine', '骨竜の脊骨'),
    'DragonTail': ('Material', 2, '骨龙尾骨', '骨龍尾骨', 'Bone Dragon Tailbone', '骨竜の尾骨'),
    'DrowsyShell': ('Knight', 0, '昏瞑头壳', '昏瞑頭殼', 'Drowsy Skull Shell', '昏瞑の頭殻'),
    'SlumberVine': ('Knight', 1, '深眠缠枝', '深眠纏枝', 'Deep Slumber Vine', '深眠の絡み枝'),
    'CalamityVine': ('Knight', 2, '祸链缠枝', '禍鏈纏枝', 'Calamity Chain Vine', '禍鎖の絡み枝'),
    'FireControl': ('Think', 0, '火控单元', '火控單元', 'Fire Control Unit', '火器管制ユニット'),
    'StudyWick': ('Think', 1, '笃学灯芯', '篤學燈芯', 'Diligence Wick', '篤学の灯芯'),
    'AncientRoots': ('Think', 2, '远祖的根系', '遠祖的根系', 'Ancient Ancestor Roots', '遠祖の根系'),
    'DarkRemains': ('Report', 1, '冥霆遗存', '冥霆遺存', 'Nether Thunder Remains', '冥霆の遺存'),
    'Countermeasure': ('Report', 2, '对策系统载体', '對策系統載體', 'Countermeasure System Carrier', '対策システム媒体'),
    'DustBone': ('Large', 0, '尘鸣坚骨', '塵鳴堅骨', 'Dustsong Hard Bone', '塵鳴の堅骨'),
    'SplitSkull': ('Large', 1, '裂首骨龙头骨', '裂首骨龍頭骨', 'Split-head Bone Dragon Skull', '裂首骨竜の頭骨'),
    'SplitRib': ('Large', 2, '裂首骨龙胸骨', '裂首骨龍胸骨', 'Split-head Bone Dragon Sternum', '裂首骨竜の胸骨'),
    'SlumberWood': ('Total', 0, '深眠木', '深眠木', 'Deep Slumber Wood', '深眠木'),
    'TwilightThorn': ('Total', 1, '薄暮坚棘刺', '薄暮堅棘刺', 'Twilight Hard Thorn', '薄暮の堅い棘'),
    'WanderingEye': ('Total', 2, '游星之眼', '遊星之眼', 'Wandering Star Eye', '遊星の眼'),
}
MATERIAL_ALIASES = {
    alias.casefold(): key
    for key, (_, _, *names) in MATERIALS.items()
    for alias in (key, *names)
}


def parse_targets(text):
    """Return ordered targets or the first invalid line (1-based)."""
    if not isinstance(text, str):
        return {}, 1
    targets = {}
    for line_no, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        name, _, amount = line.partition('=')
        key = MATERIAL_ALIASES.get(name.strip().casefold())
        if not key or key in targets or not re.fullmatch(r'[0-9]{1,9}', amount.strip()):
            return {}, line_no
        target = int(amount)
        if not target:
            return {}, line_no
        targets[key] = target
    return targets, None


def state_path(config_name):
    return instance_state_path(config_name)


def _is_consolidated(config_name):
    return state_path(config_name) == instance_state_path(config_name)


def _legacy_progress_path(config_name):
    return STATE_DIR / f'resonance_material_planner_{config_name}.json'


def _legacy_recheck_path(config_name):
    return STATE_DIR / f'resonance_material_planner_{config_name}.recheck'


def load_progress(config_name):
    if _is_consolidated(config_name):
        progress = load_section(
            config_name, 'material_planner', {},
            legacy_path=_legacy_progress_path(config_name),
        )
        if isinstance(progress, dict) and isinstance(progress.get('materials'), dict):
            return dict(progress)
        return {'materials': {}}
    data = atomic_read_bytes(str(state_path(config_name)))
    progress = json.loads(data) if data else {}
    if isinstance(progress, dict) and isinstance(progress.get('materials'), dict):
        return progress
    return {'materials': {}}


def save_progress(config_name, progress):
    if _is_consolidated(config_name):
        def _mutate(current):
            merged = dict(progress)
            if isinstance(current, dict) and 'recheck_token' in current and 'recheck_token' not in merged:
                merged['recheck_token'] = current['recheck_token']
            return merged, None

        update_section(
            config_name, 'material_planner', _mutate, default={'materials': {}},
            legacy_path=_legacy_progress_path(config_name),
        )
        return
    atomic_write(str(state_path(config_name)), json.dumps(progress, ensure_ascii=False, indent=2))


def recheck_path(config_name):
    return state_path(config_name).with_suffix('.recheck')


def run_lock(config_name):
    """Process mutex for one material-planner run without holding the shared state-store lock."""
    path = state_path(config_name)
    if path == instance_state_path(config_name):
        lock_file = Path(tempfile.gettempdir()) / f'algs_resonance_material_planner_{instance_stem(config_name)}.lock'
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        lock_file = Path(f'{path}.lock')
    return FileLock(str(lock_file), timeout=0)


def recheck_lock(config_name):
    path = state_path(config_name)
    if path == instance_state_path(config_name):
        lock_file = Path(tempfile.gettempdir()) / f'algs_resonance_material_recheck_{instance_stem(config_name)}.lock'
    else:
        rpath = recheck_path(config_name)
        rpath.parent.mkdir(parents=True, exist_ok=True)
        lock_file = Path(f'{rpath}.lock')
    return FileLock(str(lock_file), timeout=5)


def pending_recheck(config_name, progress):
    if _is_consolidated(config_name):
        section = load_section(
            config_name, 'material_planner', {},
            legacy_path=_legacy_progress_path(config_name),
        )
        token = section.get('recheck_token') if isinstance(section, dict) else None
        if not token:
            legacy_r = _legacy_recheck_path(config_name)
            if legacy_r.exists():
                token = atomic_read_bytes(str(legacy_r)).decode('ascii', errors='ignore').strip()
        return token if token and token != progress.get('rechecked') else None
    token = atomic_read_bytes(str(recheck_path(config_name))).decode('ascii')
    return token if token and token != progress.get('rechecked') else None


def queue_recheck(config_name, config_updater):
    # Keep the request independent of the long-running planner mutex held during gameplay.
    with recheck_lock(config_name):
        token = uuid4().hex
        if _is_consolidated(config_name):
            def _mutate(current):
                data = dict(current) if isinstance(current, dict) else {'materials': {}}
                data.setdefault('materials', {})
                data['recheck_token'] = token
                return data, None

            update_section(
                config_name, 'material_planner', _mutate, default={'materials': {}},
                legacy_path=_legacy_progress_path(config_name),
            )
            legacy_r = _legacy_recheck_path(config_name)
            if legacy_r.exists():
                try:
                    legacy_r.unlink()
                except OSError:
                    pass
        else:
            atomic_write(str(recheck_path(config_name)), token)
        config = config_updater.read_file(config_name)
        next_run = f'{TASK}.Scheduler.NextRun'
        now = datetime.now().replace(microsecond=0)
        if (deep_get(config, f'{TASK}.Scheduler.Enable', False)
                and deep_get(config, next_run, DEFAULT_TIME) > now):
            deep_set(config, next_run, now)
            config_updater.write_file(config_name, config)


def next_reset(now):
    reset = datetime.combine(now.date(), time(5), tzinfo=SERVER_TZ)
    if now >= reset:
        reset += timedelta(days=1)
    return reset.astimezone().replace(tzinfo=None)


def owned_count(progress, key):
    owned = progress.get('materials', {}).get(key, {}).get('owned')
    return owned if type(owned) is int and owned >= 0 else None


def progress_rows(targets, progress, day):
    first_pending = True
    for key, target in targets.items():
        owned = owned_count(progress, key)
        if owned is not None and owned >= target:
            status = 'Complete'
        elif first_pending:
            first_pending = False
            status = 'Pending'
            if progress.get('day') == day and progress.get('active') == key:
                status = progress.get('status', 'Pending')
        else:
            status = 'Queued'
        yield key, owned, target, status


def planner_owns_siege(config):
    if config.is_task_enabled(TASK) is not True:
        return False
    targets, error = parse_targets(config.cross_get(f'{TASK}.{TASK}.Targets', default=''))
    if error or not targets:
        return False
    progress = load_progress(config.config_name)
    if pending_recheck(config.config_name, progress):
        return True
    return any(status != 'Complete' for _, _, _, status in progress_rows(targets, progress, dispatch_day()))
