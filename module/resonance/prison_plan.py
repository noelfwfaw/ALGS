"""Rules shared by Reforming Center orders, production and stock handling."""

import math
import re
from typing import NamedTuple


# Ingredient order follows the game's production preview.
RECIPE_INPUTS = {
    '尼龙晴雨伞': ('尼龙', '缝纫工具包'),
    '牛仔布': ('亚麻',),
    '牛仔裤': ('牛仔布', '绣线'),
    '无纺布': ('涤纶',),
    '纯棉布料': ('棉花',),
    '纯棉T恤': ('纯棉布料', '绣线'),
    '棉花枕头': ('纯棉布料', '棉花', '绣线'),
    '灯芯绒': ('棉花',),
    '羊毛布料': ('羊毛',),
    '法兰绒': ('羊毛',),
    '灯芯绒休闲裤': ('灯芯绒', '绣线'),
    '法兰绒靠垫': ('纯棉布料', '法兰绒', '绣线'),
    '轻奢女装': ('纯棉布料', '雪纺', '绣线'),
    '法兰绒睡衣': ('法兰绒', '绣线'),
    '花呢上衣': ('花呢', '绣线'),
    '羽绒服': ('纯棉布料', '羽绒', '缝纫工具包'),
    '蕾丝花边': ('亚麻', '缝纫工具包'),
    '蕾丝连衣裙': ('蕾丝花边', '绣线'),
    '西服面料': ('羊毛', '缝纫工具包'),
    '西服': ('西服面料', '绣线'),
    '丝绸布料': ('蚕丝',),
    '真丝睡衣': ('丝绸布料', '绣线'),
    '羊绒衫': ('羊绒', '绣线'),
    '阿妮塔连体衣': ('太空棉', '芳纶纤维', '缝纫工具包'),
}

RAW_ROOMS = {
    'plant': ('棉花', '亚麻'),
    'animal': ('蚕丝', '羽绒', '羊毛'),
    'sewing': ('缝纫工具包', '绣线'),
    'artificial': ('太空棉', '芳纶纤维', '雪纺', '尼龙', '涤纶'),
}
RAW_MATERIALS = {material for materials in RAW_ROOMS.values() for material in materials}

LEVELING_RECIPES = (
    '尼龙晴雨伞', '牛仔布', '牛仔裤', '无纺布', '纯棉布料', '纯棉T恤', '棉花枕头',
    '灯芯绒', '羊毛布料', '法兰绒', '灯芯绒休闲裤', '法兰绒靠垫', '轻奢女装',
    '法兰绒睡衣', '花呢上衣', '羽绒服', '蕾丝连衣裙', '西服', '真丝睡衣', '羊绒衫',
)
LEVELING_FALLBACK_RECIPES = (
    '真丝睡衣', '西服', '蕾丝连衣裙', '羊绒衫', '羽绒服', '轻奢女装',
    '法兰绒睡衣', '法兰绒靠垫', '法兰绒', '花呢上衣', '灯芯绒休闲裤',
    '羊毛布料', '灯芯绒', '棉花枕头', '纯棉T恤', '纯棉布料',
    '无纺布', '牛仔裤', '牛仔布', '尼龙晴雨伞',
)
WEEKLY_LEVELING_RECIPES = LEVELING_RECIPES + ('冲锋衣',)
GRADUATE_RECIPES = ('真丝睡衣', '阿妮塔连体衣', '西服', '羽绒服', '蕾丝连衣裙', '羊绒衫')

GOOD_TRAITS = ('细致', '热情', '幽默', '孤僻')
MILD_BAD_TRAITS = ('贪吃', '消极', '胆小')
BAD_TRAITS = ('暴戾', '冲动', '胆小', '消极', '叛逆', '执拗', '贪婪', '贪吃')
PERSONALITY = {'细致': 4, '热情': 3, '幽默': 2, '孤僻': 1, '懒惰': -1}
CLOTH_RECIPES = frozenset({
    '牛仔布', '无纺布', '纯棉布料', '灯芯绒', '羊毛布料', '法兰绒',
    '蕾丝花边', '西服面料', '丝绸布料', '花呢', '岚心锦',
})

LEADER_ROLE_MAP = {
    'foreman': '包工头',
    'quality': '质量主管',
    'safety': '安全主管',
    'hr': '人力资源经理',
}
LEADER_AUTO_ORDER = ('包工头', '质量主管', '安全主管', '人力资源经理')

WORKSHOP_ROWS = 3
WORKSHOP_COLS = 6
_GUPI_CORNERS = {(0, 0), (0, 5), (2, 0), (2, 5)}
_TIER3_BAD = {(0, 2), (0, 4), (2, 2), (2, 4)}
_SELL_CITIES = ('海角城', '岚心城')


class WeeklyOrder(NamedTuple):
    name: str
    stock: int
    progress: int
    total: int
    step: int
    accepted: bool


def weekly_quantity(order, reserve=0):
    if order.step <= 0 or order.progress >= order.total:
        return 0
    available = min(order.total - order.progress, max(0, order.stock - reserve))
    return available // order.step * order.step


def choose_weekly_orders(orders, remaining_slots, daily_reserve, leveling_only=True):
    """Commit new weekly slots to covered/milestone leveling orders, filtering out bad orders."""
    if remaining_slots <= 0:
        return []
    stock = {}
    for order in orders:
        if order.accepted:
            stock[order.name] = stock.get(order.name, order.stock) - max(0, order.total - order.progress)
    candidates = []
    for order in orders:
        if order.accepted or order.total <= 0 or order.step <= 0:
            continue
        if leveling_only and order.name not in WEEKLY_LEVELING_RECIPES:
            continue
        available = stock.get(order.name, order.stock) - daily_reserve.get(order.name, 0)
        full = available >= order.total
        milestone = leveling_only and available >= order.step
        if full or milestone:
            batches = min(order.total, available) // order.step
            candidates.append((full, batches, -order.total, order.name, order))
    selected = []
    for full, _, _, _, order in sorted(candidates, reverse=True):
        if len(selected) >= remaining_slots:
            break
        remaining = stock.setdefault(order.name, order.stock) - daily_reserve.get(order.name, 0)
        need = order.total if full else order.step
        if remaining >= need:
            selected.append(order)
            stock[order.name] -= min(order.total, remaining) if full else (remaining // order.step * order.step)
    return selected


def material_deficits(recipe, counters):
    inputs = RECIPE_INPUTS.get(recipe, ())
    if not inputs or len(inputs) != len(counters) or any(not pair or pair[1] <= 0 for pair in counters):
        return {}
    return {name: need - have for name, (have, need) in zip(inputs, counters) if have < need}


def resolve_raw_needs(material_needs):
    """Recursively expand intermediate product deficits into leaf raw materials."""
    raw = {}
    pending = [(name, amount, frozenset()) for name, amount in (material_needs or {}).items() if amount and amount > 0]
    while pending:
        name, amount, seen = pending.pop()
        if name in seen:
            continue
        if name in RAW_MATERIALS:
            raw[name] = max(amount, raw.get(name, 0))
            continue
        inputs = RECIPE_INPUTS.get(name, ())
        if inputs:
            branch = seen | {name}
            for item in inputs:
                pending.append((item, amount, branch))
    return raw


def expand_recipe_chain(recipes):
    """Append required intermediate product recipes after the caller's priority order."""
    ordered = []
    seen = set()

    def _add_dependencies(name, trail):
        if name in trail:
            return
        for item in RECIPE_INPUTS.get(name, ()):
            if item in RECIPE_INPUTS and item not in seen:
                _add_dependencies(item, trail | {name})
                if item not in seen:
                    seen.add(item)
                    ordered.append(item)

    for name in recipes:
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    for name in list(ordered):
        _add_dependencies(name, frozenset())
    return tuple(ordered)


def reserve_orders(orders):
    reserved = {}
    for order in orders:
        if order.accepted and order.total > order.progress:
            reserved[order.name] = reserved.get(order.name, 0) + order.total - order.progress
    return reserved


def move_for_claim(capacity, output, other_capacity, stack, reserved):
    """Compute how many unreserved items from this stack to move to free warehouse space."""
    if not capacity or not other_capacity or output <= 0:
        return 0
    shortage = output - (capacity[1] - capacity[0])
    can_move = min(other_capacity[1] - other_capacity[0], max(0, stack - reserved))
    return min(shortage, can_move) if shortage > 0 and can_move > 0 else 0


def admission_need(residents, level, expiring=0):
    if not residents or level is None:
        return 0
    # Match the gradual build-out without assuming that optional rooms are unlocked.
    shops = 1 + sum(level >= milestone for milestone in (6, 16, 26, 36, 46))
    current, capacity = residents
    target = min(capacity, shops * 36)
    return max(0, min(capacity - current, target - max(0, current - expiring)))


def order_prisoner_candidates(candidates, raw=False):
    """Order candidate payloads; manufacturing excludes 懒惰, raw consumes lazy/severe first by HP."""
    if raw:
        ranked = []
        for idx, candidate in enumerate(candidates):
            if isinstance(candidate, dict):
                trait = candidate.get('trait', '')
                days = int(candidate.get('days', 0) or 0)
                hp = int(candidate.get('hp', 0) or 0)
                payload = candidate.get('payload')
            else:
                trait, _, days, payload = candidate
                hp = 0
            if trait == '懒惰' or (not is_good_trait(trait) and not is_mild_bad_trait(trait)):
                raw_tier = 2
            elif is_mild_bad_trait(trait):
                raw_tier = 1
            else:
                raw_tier = 0
            ranked.append((raw_tier, hp, -PERSONALITY.get(trait, 0), days, -idx, payload))
        ranked.sort(reverse=True)
        return [item[-1] for item in ranked]

    good = []
    other = []
    for candidate in candidates:
        if isinstance(candidate, dict):
            trait = candidate.get('trait', '')
            role_match = bool(candidate.get('role_match', False))
            days = int(candidate.get('days', 0) or 0)
            payload = candidate.get('payload')
        else:
            trait, role_match, days, payload = candidate
        if trait == '懒惰':
            continue
        weight = PERSONALITY.get(trait, 0)
        if weight > 0:
            good.append((weight, bool(role_match), int(days), payload))
        else:
            other.append((int(is_mild_bad_trait(trait)), bool(role_match), int(days), payload))
    good.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    other.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    if not good or not other:
        return [item[3] for item in good + other]
    ordered = []
    for idx in range(max(len(good), len(other))):
        if idx < len(good):
            ordered.append(good[idx][3])
        if idx < len(other):
            ordered.append(other[idx][3])
    return ordered


def diversify_recipe_priority(preferred, already_scheduled=()):
    """Put recipes not yet scheduled by other workshops ahead of already-scheduled ones."""
    scheduled = set(already_scheduled or ())
    if not scheduled:
        return tuple(preferred)
    fresh = [name for name in preferred if name not in scheduled]
    repeat = [name for name in preferred if name in scheduled]
    return tuple(fresh + repeat)


def is_good_trait(trait):
    return trait in GOOD_TRAITS


def is_mild_bad_trait(trait):
    return trait in MILD_BAD_TRAITS


def is_bad_trait(trait):
    """Treat unknown traits conservatively as bad so they never sit adjacent to bad traits."""
    return trait != '懒惰' and trait not in GOOD_TRAITS


def bad_pair_is_severe(trait_a, trait_b):
    """Return True if two adjacent bad traits can trigger confinement/sentence-increasing events."""
    if not (is_bad_trait(trait_a) and is_bad_trait(trait_b)):
        return False
    return not (is_mild_bad_trait(trait_a) and is_mild_bad_trait(trait_b))


def workshop_role_for_recipes(recipes):
    """Cloth recipes use 织造 (+2%), finished textile recipes use 剪裁 (+2%)."""
    for name in recipes or ():
        if name:
            return '织' if name in CLOTH_RECIPES else '剪'
    return '剪'


def _orthogonal_neighbors(row, col):
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        nr, nc = row + dr, col + dc
        if 0 <= nr < WORKSHOP_ROWS and 0 <= nc < WORKSHOP_COLS:
            yield nr, nc


def grid_violations(grid):
    """Inspect a 3x6 grid mapping {(r, c): cell} for 懒惰 and severe adjacent bad traits.

    Returns a dict with:
    - lazy_cells: list of (r, c) having trait == '懒惰'
    - bad_pairs: sorted list of adjacent ((r1, c1), (r2, c2)) pairs risking confinement events
    - removable: ordered list of idle (r, c) positions whose removal resolves violations
    """
    cells = dict(grid or {})
    lazy_cells = sorted(pos for pos, cell in cells.items() if cell.get('trait') == '懒惰')
    bad_pairs = []
    for r in range(WORKSHOP_ROWS):
        for c in range(WORKSHOP_COLS):
            pos = (r, c)
            cell = cells.get(pos)
            if not cell or not is_bad_trait(cell.get('trait', '')):
                continue
            for nr, nc in ((r, c + 1), (r + 1, c)):
                nb = (nr, nc)
                ncell = cells.get(nb)
                if ncell and bad_pair_is_severe(cell.get('trait', ''), ncell.get('trait', '')):
                    bad_pairs.append((pos, nb))

    removable = [pos for pos in lazy_cells if not cells[pos].get('busy')]
    unresolved = list(bad_pairs)
    while unresolved:
        counts = {}
        for a, b in unresolved:
            if not cells[a].get('busy'):
                counts[a] = counts.get(a, 0) + 1
            if not cells[b].get('busy'):
                counts[b] = counts.get(b, 0) + 1
        if not counts:
            break
        pick = max(counts, key=lambda pos: (counts[pos], pos[0], pos[1]))
        removable.append(pick)
        unresolved = [(a, b) for a, b in unresolved if a != pick and b != pick]
    return {
        'lazy_cells': lazy_cells,
        'bad_pairs': bad_pairs,
        'removable': removable,
    }


def build_target_slots(total_good, fixed_bad_cells=()):
    """Build the 3x6 5-tier seating map while protecting neighbors of locked bad cells."""
    slots = {}
    for r in range(WORKSHOP_ROWS):
        for c in range(WORKSHOP_COLS):
            pos = (r, c)
            if total_good >= 18:
                slots[pos] = 'gupi' if pos in _GUPI_CORNERS else 'good'
            elif total_good >= 14:
                if pos in _GUPI_CORNERS:
                    slots[pos] = 'gupi'
                elif pos in _TIER3_BAD:
                    slots[pos] = 'bad'
                else:
                    slots[pos] = 'good'
            elif total_good >= 12:
                slots[pos] = 'good' if (r == 1 or c % 2 == 0) else 'bad'
            else:
                slots[pos] = 'good' if (r + c) % 2 == 0 else 'bad'

    for r, c in fixed_bad_cells or ():
        for nr, nc in _orthogonal_neighbors(r, c):
            if slots.get((nr, nc)) == 'bad':
                slots[(nr, nc)] = 'good'
    return slots


def _slot_center_priority(pos):
    r, c = pos
    center_row = 2 if r == 1 else 0
    inner_col = 1 if 1 <= c <= 4 else 0
    return (center_row + inner_col, -abs(c - 2.5), -r, -c)


def _cand_get(cand, key, default=''):
    if isinstance(cand, dict):
        return cand.get(key, default)
    return getattr(cand, key, default)


def plan_workshop_grid(available_candidates, existing_cells=None, target=18,
                       workshop_role='剪', leader_pref='auto', locked_cells=None):
    """Plan placements into empty 3x6 seats obeying the 5-tier checkerboard and role priority."""
    existing = dict(existing_cells or {})
    locked = set(locked_cells or ())
    max_slots = max(0, min(WORKSHOP_ROWS * WORKSHOP_COLS - len(locked), int(target)))
    remaining = max_slots - len(existing)
    if remaining <= 0:
        return []

    filtered = [c for c in available_candidates if _cand_get(c, 'trait', '') != '懒惰']
    preferred_job = LEADER_ROLE_MAP.get(leader_pref, '')
    has_pref_leader = bool(preferred_job and any(_cand_get(c, 'job', '') == preferred_job for c in existing.values()))

    def _role_match(cand):
        role = _cand_get(cand, 'role', '')
        return bool(_cand_get(cand, 'role_match', False) or (workshop_role and workshop_role in str(role)))

    def _job_bonus(cand):
        if has_pref_leader or not preferred_job:
            return 0
        return 1 if _cand_get(cand, 'job', '') == preferred_job else 0

    good_all = [c for c in filtered if is_good_trait(_cand_get(c, 'trait', ''))]
    bad_all = [c for c in filtered if not is_good_trait(_cand_get(c, 'trait', ''))]
    good_all.sort(
        key=lambda c: (
            PERSONALITY.get(_cand_get(c, 'trait', ''), 0),
            _job_bonus(c),
            int(_role_match(c)),
            int(_cand_get(c, 'rate', 0) or 0),
            int(_cand_get(c, 'days', 0) or 0),
        ),
        reverse=True,
    )
    bad_all.sort(
        key=lambda c: (
            int(is_mild_bad_trait(_cand_get(c, 'trait', ''))),
            _job_bonus(c),
            int(_role_match(c)),
            int(_cand_get(c, 'rate', 0) or 0),
            int(_cand_get(c, 'days', 0) or 0),
        ),
        reverse=True,
    )

    existing_good = sum(1 for cell in existing.values() if is_good_trait(_cand_get(cell, 'trait', '')))
    bad_positions = {pos for pos, cell in existing.items() if not is_good_trait(_cand_get(cell, 'trait', ''))}
    placed_traits = {pos: _cand_get(cell, 'trait', '') for pos, cell in existing.items()}
    total_good = existing_good + len(good_all)
    slot_roles = build_target_slots(total_good, fixed_bad_cells=bad_positions)

    empty_positions = [
        (r, c) for r in range(WORKSHOP_ROWS) for c in range(WORKSHOP_COLS)
        if (r, c) not in existing and (r, c) not in locked
    ]
    gupi_slots = sorted([p for p in empty_positions if slot_roles[p] == 'gupi'], key=_slot_center_priority, reverse=True)
    good_slots = sorted([p for p in empty_positions if slot_roles[p] == 'good'], key=_slot_center_priority, reverse=True)
    bad_slots = [p for p in empty_positions if slot_roles[p] == 'bad']

    gupi_cands = [c for c in good_all if _cand_get(c, 'trait', '') == '孤僻']
    aura_cands = [c for c in good_all if _cand_get(c, 'trait', '') != '孤僻']

    assignments = []
    used_positions = set()

    def _assign(pos, cand, is_bad=False):
        assignments.append((pos[0], pos[1], cand))
        used_positions.add(pos)
        placed_traits[pos] = _cand_get(cand, 'trait', '')
        if is_bad:
            bad_positions.add(pos)

    # 1. Place 细致/热情/幽默 into center-outward good slots, then leftover 孤僻 if good slots remain.
    for pos in good_slots:
        if len(assignments) >= remaining:
            break
        if aura_cands:
            _assign(pos, aura_cands.pop(0), is_bad=False)
        elif gupi_cands:
            _assign(pos, gupi_cands.pop(0), is_bad=False)

    # 2. Place 孤僻 into corner slots, falling back to remaining aura good candidates if available.
    for pos in gupi_slots:
        if len(assignments) >= remaining:
            break
        if gupi_cands:
            _assign(pos, gupi_cands.pop(0), is_bad=False)
        elif aura_cands:
            _assign(pos, aura_cands.pop(0), is_bad=False)

    # 3. Any still-unplaced good candidates can safely fill remaining bad-role slots without creating bad adjacency.
    leftover_good = aura_cands + gupi_cands
    for pos in bad_slots:
        if len(assignments) >= remaining or not leftover_good:
            break
        _assign(pos, leftover_good.pop(0), is_bad=False)

    # 4a. Place bad candidates into isolated slots with zero orthogonal bad neighbors (mild first).
    candidate_bad_slots = [p for p in bad_slots if p not in used_positions]
    if leftover_good == [] and len(assignments) < remaining:
        candidate_bad_slots += [p for p in (good_slots + gupi_slots) if p not in used_positions]
    for pos in candidate_bad_slots:
        if len(assignments) >= remaining or not bad_all:
            break
        if any(nb in bad_positions for nb in _orthogonal_neighbors(*pos)):
            continue
        _assign(pos, bad_all.pop(0), is_bad=True)

    # 4b. Formation 1 fallback: adjacent 贪吃/消极/胆小 pairs never trigger confinement/sentence penalties.
    if len(assignments) < remaining and bad_all:
        mild_left = [c for c in bad_all if is_mild_bad_trait(_cand_get(c, 'trait', ''))]
        for pos in candidate_bad_slots:
            if len(assignments) >= remaining or not mild_left:
                break
            if pos in used_positions:
                continue
            cand_trait = _cand_get(mild_left[0], 'trait', '')
            if any(
                bad_pair_is_severe(cand_trait, placed_traits[nb])
                for nb in _orthogonal_neighbors(*pos)
                if nb in placed_traits
            ):
                continue
            _assign(pos, mild_left.pop(0), is_bad=True)

    return assignments


def choose_workshop_leader(cells, preference='auto'):
    """Select the best occupied (row, col) cell to act as workshop leader."""
    if preference == 'none' or not cells:
        return None
    pref_job = LEADER_ROLE_MAP.get(preference, '')
    eligible = []
    for pos, cell in cells.items():
        job = _cand_get(cell, 'job', '')
        if job not in LEADER_AUTO_ORDER:
            continue
        pref_match = 1 if pref_job and job == pref_job else 0
        auto_rank = len(LEADER_AUTO_ORDER) - LEADER_AUTO_ORDER.index(job)
        rate = int(_cand_get(cell, 'rate', 0) or 0)
        days = int(_cand_get(cell, 'days', 0) or 0)
        eligible.append((pref_match, auto_rank, rate, days, -pos[0], -pos[1], pos))
    if not eligible:
        return None
    return max(eligible)[-1]


def choose_batch_duration_tier(setting, graduate=False):
    if setting in ('short', 'medium', 'long'):
        return setting
    return 'medium' if graduate else 'short'


def should_transfer_overflow_products(warehouse, overflowed=False, threshold_ratio=0.85, min_free=120):
    """Return True when finished warehouse is near full or overflowed during collection."""
    if overflowed:
        return True
    if warehouse and len(warehouse) >= 2 and warehouse[1] > 0:
        used, total = warehouse[0], warehouse[1]
        return used / total >= threshold_ratio or (total - used) <= min_free
    return False


def choose_transfer_city(setting, unlocked_cities, fallback_any=False):
    """Choose destination city for graduate or overflow finished-goods transfer."""
    if not unlocked_cities:
        return None
    if not fallback_any and setting == 'none':
        return None
    if setting == 'cape':
        cap = unlocked_cities.get('海角城')
        if cap and cap[1] - cap[0] > 0:
            return '海角城'
    if setting == 'lanxin':
        cap = unlocked_cities.get('岚心城')
        if cap and cap[1] - cap[0] > 0:
            return '岚心城'
    if setting == 'auto' or fallback_any:
        options = [
            (cap[1] - cap[0], city)
            for city in _SELL_CITIES
            for cap in (unlocked_cities.get(city),)
            if cap and cap[1] - cap[0] > 0
        ]
        if options:
            return max(options)[1]
    if fallback_any:
        any_options = [
            (cap[1] - cap[0], city)
            for city, cap in unlocked_cities.items()
            if cap and cap[1] - cap[0] > 0
        ]
        if any_options:
            return max(any_options)[1]
    return None


def raw_deposit_slider_x(target, maximum, left=500, right=772):
    """Map target deposit amount in [1, maximum] to raw deposit slider x coordinate."""
    if maximum <= 1 or target >= maximum:
        return right
    if target <= 1:
        return left
    return min(right, left + math.ceil((right - left) * (target - 1) / (maximum - 1)) + 2)


def parse_workshop_index(text):
    """Parse workshop number (1..6) from header text into 0-based index (0..5)."""
    text = str(text or '')
    match = re.search(r'([1-6])\s*[号號]', text)
    if match:
        return int(match.group(1)) - 1
    if '车间' in text or '車間' in text:
        match = re.search(r'([1-6])', text)
        if match:
            return int(match.group(1)) - 1
    return None


def workshop_nav_card_box(index):
    """Return 1280x720 card bounding box for 0-based workshop index in 车间导航 modal."""
    if not isinstance(index, int) or index < 0 or index >= 6:
        return None
    x0 = round(205 + 151.75 * index)
    return (x0, 292, x0 + 140, 442)


def max_feasible_workers(worker_count, materials, output, free_warehouse, batch_power=None, free_power=None):
    """Compute maximum workers supported by raw stock, free warehouse space, and available power."""
    if worker_count <= 0:
        return 0
    cap = worker_count
    for pair in (materials or ()):
        if pair is None or len(pair) < 2:
            continue
        have, need = pair[0], pair[1]
        if need is not None and need > 0 and have is not None:
            cap = min(cap, max(0, int(have * worker_count // need)))
    if output is not None and output > 0 and free_warehouse is not None:
        cap = min(cap, max(0, int(free_warehouse * worker_count // output)))
    if batch_power is not None and batch_power > 0 and free_power is not None:
        cap = min(cap, max(0, int(free_power * worker_count // batch_power)))
    return max(0, min(worker_count, cap))


def remaining_order_deficits(demands, in_flight_output=None):
    """Subtract active in-flight batch output from unmet order quantities."""
    flight = dict(in_flight_output or {})
    remaining = {}
    for name, need in (demands or {}).items():
        rem = int(need or 0) - int(flight.get(name, 0) or 0)
        if rem > 0:
            remaining[name] = rem
    return remaining


def plan_workshop_recipe_order(base_priority, demands=None, in_flight_output=None, in_flight_counts=None):
    """Rank workshop recipes by unmet order deficits, active coverage, and cross-workshop diversity."""
    demands_map = dict(demands or {})
    remaining = remaining_order_deficits(demands_map, in_flight_output)
    counts = dict(in_flight_counts or {})

    needed_intermediates = set()
    pending = [(name, frozenset()) for name in remaining]
    while pending:
        cur, trail = pending.pop()
        if cur in trail:
            continue
        branch = trail | {cur}
        for dep in RECIPE_INPUTS.get(cur, ()):
            if dep in RECIPE_INPUTS:
                if dep not in remaining:
                    needed_intermediates.add(dep)
                pending.append((dep, branch))

    bucketed = ([], [], [], [])
    for idx, name in enumerate(base_priority or ()):
        cnt = int(counts.get(name, 0) or 0)
        if name in remaining and cnt == 0:
            tier = 0
        elif name in remaining or name in needed_intermediates:
            tier = 1
        elif name not in demands_map and cnt == 0:
            tier = 2
        else:
            tier = 3
        bucketed[tier].append((cnt, idx, name))

    ordered = []
    for bucket in bucketed:
        bucket.sort(key=lambda item: (item[0], item[1]))
        ordered.extend(item[2] for item in bucket)
    return tuple(ordered)


def raw_power_reserve_for_needs(material_needs, active_raw_cats=(), start_raw_enabled=True, max_reserve=1800):
    """Reserve power for idle raw workshops whenever unresolved material deficits require them."""
    if not start_raw_enabled or not material_needs:
        return 0
    raw_needs = resolve_raw_needs(material_needs)
    if not raw_needs:
        return 0
    active = set(active_raw_cats or ())
    reserve = 0
    for cat, outputs in RAW_ROOMS.items():
        if cat in active:
            continue
        if any(raw_needs.get(mat, 0) > 0 for mat in outputs):
            reserve += 1800 if cat == 'animal' else 900
    return min(int(max_reserve), reserve) if reserve > 0 else 0


def compute_prison_delay_minutes(supplied, started, started_tiers, state=None, now=None, duration_map=None):
    """Compute delay minutes until next raw/workshop completion, or None for server update."""
    from module.resonance.prison_state import next_completion_minutes

    dmap = duration_map or {'short': 125, 'medium': 245, 'long': 485}
    earliest = next_completion_minutes(state, now=now) if state else None
    if supplied:
        return min(60, earliest) if earliest is not None else 60
    if started:
        tier_min = min(dmap.get(t, 125) for t in started_tiers) if started_tiers else 125
        return min(tier_min, earliest) if earliest is not None else tier_min
    return earliest
