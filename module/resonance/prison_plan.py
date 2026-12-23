"""Rules shared by Reforming Center orders, production and stock handling."""

import math
import re
from typing import NamedTuple
import unicodedata


from module.resonance.prison_data import CLOTH_PRODUCTION, DAILY_ORDER_CASH, RAW_RECIPE_DATA, RAW_RECIPES, TEXTILE_RECIPES


PRODUCTION_RECIPES = {**TEXTILE_RECIPES, **CLOTH_PRODUCTION}
RECIPE_INPUTS = {name: tuple(item for item, _ in recipe.inputs) for name, recipe in PRODUCTION_RECIPES.items()}
# The in-game preview displays these two inputs in reverse order.
RECIPE_INPUTS['阿妮塔连体衣'] = ('太空棉', '芳纶纤维', '缝纫工具包')
RECIPE_IO_RATIOS = {
    name: (tuple(dict(recipe.inputs)[item] for item in RECIPE_INPUTS[name]), recipe.output)
    for name, recipe in PRODUCTION_RECIPES.items()
}

RAW_ROOMS = {category: tuple(recipes) for category, recipes in RAW_RECIPES.items()}
PRIMARY_RAW_ROOMS = ('plant', 'animal', 'artificial')
RAW_TO_ROOM = {material: category for category, materials in RAW_ROOMS.items() for material in materials}
RAW_MATERIALS = {material for materials in RAW_ROOMS.values() for material in materials}

EXTERNAL_INGREDIENTS = frozenset({'钛合金', '沙金', '鹅绒'})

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
# Relative leveling preference from bilibili opus 1170810099275399173, not measured XP.
LEVELING_STARS = dict.fromkeys(WEEKLY_LEVELING_RECIPES, 1)
LEVELING_STARS.update(dict.fromkeys((
    '尼龙晴雨伞', '牛仔布', '纯棉布料', '灯芯绒', '羊毛布料', '灯芯绒休闲裤',
    '法兰绒靠垫', '轻奢女装', '花呢上衣', '真丝睡衣',
), 2))
LEVELING_STARS['蕾丝连衣裙'] = 3
GRADUATE_CORE = ('真丝睡衣', '阿妮塔连体衣', '蕾丝连衣裙')
GRADUATE_RECIPES = GRADUATE_CORE + ('西服', '羽绒服', '羊绒衫')

GOOD_TRAITS = ('细致', '热情', '幽默', '孤僻')
MILD_BAD_TRAITS = ('贪吃', '消极', '胆小')
BAD_TRAITS = ('暴戾', '冲动', '胆小', '消极', '叛逆', '执拗', '贪婪', '贪吃')
ADMISSION_TRAITS = GOOD_TRAITS + MILD_BAD_TRAITS + ('贪婪', '叛逆', '执拗', '冲动', '暴戾', '懒惰')
PERSONALITY = {'细致': 4, '热情': 3, '幽默': 2, '孤僻': 1, '懒惰': -1}
CLOTH_RECIPES = frozenset(CLOTH_PRODUCTION)
ALL_KNOWN_RECIPES = tuple(PRODUCTION_RECIPES)
RECIPE_MARQUEE_TOKENS = {
    '尼龙晴雨伞': ('晴雨伞', '雨伞', '尼龙晴'),
    '灯芯绒休闲裤': ('休闲裤', '闲裤', '剪裁法灯芯绒'),
    '法兰绒靠垫': ('绒靠垫', '靠垫', '缝制法法兰绒'),
    '法兰绒睡衣': ('绒睡衣', '睡衣', '剪裁法法兰绒'),
    '蕾丝连衣裙': ('连衣裙', '衣裙'),
    '阿妮塔连体衣': ('连体衣', '体衣'),
    '棉花枕头': ('枕头',),
    '轻奢女装': ('奢女装',),
    '花呢上衣': ('上衣', '剪裁法花呢'),
    '纯棉T恤': ('T恤',),
}


def parse_order_filter(text):
    """Parse comma/newline separated target recipe whitelist into unique ordered tokens."""
    normalized = unicodedata.normalize('NFKC', str(text or ''))
    tokens = []
    seen = set()
    for part in re.split(r'[,，、;；\r\n]+', normalized):
        cleaned = ''.join(part.split())
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            tokens.append(cleaned)
    return tuple(tokens)


def match_recipe_label(text, candidates=ALL_KNOWN_RECIPES):
    """Match a card's OCR label against `candidates`, handling left-clipped or marquee-scrolled text."""
    cleaned = ''.join(unicodedata.normalize('NFKC', str(text or '')).split())
    if not cleaned:
        return None
    ordered_keys = sorted(candidates or (), key=len, reverse=True)
    wrapped_clothes = {
        key for key in ordered_keys
        if key in CLOTH_RECIPES and any((prefix + key) in cleaned for prefix in ('裁法', '制法'))
    }
    for key in ordered_keys:
        if key in wrapped_clothes:
            continue
        if key in cleaned:
            return key
    for key in ordered_keys:
        if key in wrapped_clothes:
            continue
        if len(key) >= 4 and key[1:] in cleaned:
            return key
    for key in ordered_keys:
        if any(token in cleaned for token in RECIPE_MARQUEE_TOKENS.get(key, ())):
            return key
    for key in wrapped_clothes:
        if key in cleaned:
            return key
    return None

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


def choose_weekly_orders(orders, remaining_slots, daily_reserve, leveling_only=True, allowed_recipes=None):
    """Commit new weekly slots to covered/milestone leveling orders while diversifying raw rooms."""
    if remaining_slots <= 0:
        return []
    whitelist = set(allowed_recipes or ())
    stock = {}
    room_load = {}
    for order in orders:
        if order.accepted:
            stock[order.name] = stock.get(order.name, order.stock) - max(0, order.total - order.progress)
            if order.progress < order.total:
                room = recipe_primary_raw_room(order.name)
                if room:
                    room_load[room] = room_load.get(room, 0) + 1
    candidates = []
    for order in orders:
        if order.accepted or order.total <= 0 or order.step <= 0:
            continue
        if whitelist:
            if order.name not in whitelist:
                continue
        elif leveling_only and order.name not in WEEKLY_LEVELING_RECIPES:
            continue
        available = stock.get(order.name, order.stock) - daily_reserve.get(order.name, 0)
        full = available >= order.total
        milestone = leveling_only and available >= order.step
        if full or milestone:
            candidates.append(order)
    selected = []
    used = set()
    for _ in range(remaining_slots):
        best = None
        best_key = None
        for idx, order in enumerate(candidates):
            if idx in used:
                continue
            remaining = stock.get(order.name, order.stock) - daily_reserve.get(order.name, 0)
            full = remaining >= order.total
            milestone = leveling_only and remaining >= order.step
            if not (full or milestone):
                continue
            batches = min(order.total, remaining) // order.step
            room = recipe_primary_raw_room(order.name)
            load_penalty = room_load.get(room, 0) if (not full and room) else 0
            stars = LEVELING_STARS.get(order.name, 0) if leveling_only and not whitelist else 0
            key = (full, -load_penalty, batches, stars, -order.total, order.name)
            if best_key is None or key > best_key:
                best_key = key
                best = (idx, order, full, remaining, room)
        if best is None:
            break
        idx, order, full, remaining, room = best
        used.add(idx)
        selected.append(order)
        stock[order.name] = stock.get(order.name, order.stock) - (
            min(order.total, remaining) if full else (remaining // order.step * order.step)
        )
        if room:
            room_load[room] = room_load.get(room, 0) + 1
    return selected


def plan_weekly_staging_targets(orders, remaining_slots, owned_recipes=None,
                                leveling_only=True, allowed_recipes=None):
    """Pick up to `remaining_slots` unaccepted weekly orders to pre-produce to one milestone."""
    if remaining_slots <= 0:
        return {}
    whitelist = set(allowed_recipes or ())
    owned = set(owned_recipes or ())
    room_load = {}
    for order in orders:
        if order.accepted and order.progress < order.total:
            room = recipe_primary_raw_room(order.name)
            if room:
                room_load[room] = room_load.get(room, 0) + 1
    candidates = []
    for order in orders:
        if order.accepted or order.total <= 0 or order.step <= 0:
            continue
        if order.stock >= order.step or order.name not in RECIPE_INPUTS:
            continue
        if whitelist:
            if order.name not in whitelist:
                continue
        elif leveling_only and order.name not in WEEKLY_LEVELING_RECIPES:
            continue
        if owned and order.name not in owned:
            continue
        candidates.append(order)
    targets = {}
    used = set()
    for _ in range(remaining_slots):
        best = None
        best_key = None
        for idx, order in enumerate(candidates):
            if idx in used or order.name in targets:
                continue
            room = recipe_primary_raw_room(order.name)
            load_penalty = room_load.get(room, 0) if room else 0
            stars = LEVELING_STARS.get(order.name, 0) if leveling_only and not whitelist else 0
            progress = order.stock / float(order.step)
            key = (-load_penalty, stars, progress, -order.total, order.name)
            if best_key is None or key > best_key:
                best_key = key
                best = (idx, order, room)
        if best is None:
            break
        idx, order, room = best
        used.add(idx)
        targets[order.name] = order.step - order.stock
        if room:
            room_load[room] = room_load.get(room, 0) + 1
    return targets


def recipe_primary_raw_room(recipe, ratios=None):
    """Return dominant primary raw room (`plant`/`animal`/`artificial`) for `recipe`, or None."""
    if not recipe or recipe not in RECIPE_INPUTS:
        return None
    raw = resolve_raw_needs({recipe: 60}, ratios=ratios)
    best_room = None
    best_qty = 0
    for room in PRIMARY_RAW_ROOMS:
        qty = sum(raw.get(mat, 0) for mat in RAW_ROOMS[room])
        if qty > best_qty:
            best_qty = qty
            best_room = room
    return best_room


def _order_workload(name, amount, available, ratios=None):
    """Consume a private stock snapshot and return raw inputs and worker-hours by room."""
    raw = {}
    hours = dict.fromkeys(RAW_ROOMS, 0)
    hours['production'] = 0
    pending = [(name, amount)]
    while pending:
        item, qty = pending.pop()
        if item in RAW_MATERIALS:
            raw[item] = raw.get(item, 0) + qty
        qty = _deduct_available(qty, item, available)
        if not qty or item in EXTERNAL_INGREDIENTS:
            continue
        if item in RAW_MATERIALS:
            recipe = RAW_RECIPE_DATA[item]
            room = RAW_TO_ROOM[item]
        elif item in PRODUCTION_RECIPES:
            recipe = PRODUCTION_RECIPES[item]
            room = 'production'
            pending.extend(recipe_ingredient_need(item, qty, ratios).items())
        else:
            continue
        hours[room] += math.ceil(qty / recipe.output) * recipe.hours
    return raw, hours


def graduate_recipe_order(setting, owned, products, prices):
    """Compare equal 60-piece lots, including intermediate labor and raw workshop costs."""
    owned = set(owned or ())
    cities = {'cape': ('海角城',), 'auto': _SELL_CITIES}.get(setting, ('岚心城',))
    base = {p['name']: p.get('sellPrices', {}) for p in products if p['name'] in GRADUATE_RECIPES}
    scores = {}
    for name in GRADUATE_RECIPES:
        quotes = []
        for city in cities:
            price = prices.get(name, {}).get('sell', {}).get(city, {}).get('price')
            if not isinstance(price, (int, float)) or not 0 < price < 99999:
                price = base.get(name, {}).get(city)
            if price and 0 < price < 99999:
                quotes.append(price)
        if quotes:
            raw, hours = _order_workload(name, 60, {})
            cost = sum(math.ceil(qty / RAW_RECIPE_DATA[item].output) * RAW_RECIPE_DATA[item].cost
                       for item, qty in raw.items())
            scores[name] = round((60 * sum(quotes) / len(quotes) - cost) / sum(hours.values()))

    def rank(name):
        missing = bool(owned and not owned.issuperset(expand_recipe_chain((name,))))
        return missing, -scores.get(name, 0)

    return tuple(sorted(GRADUATE_RECIPES, key=rank)), scores


def recipe_unlock_hint(level, owned):
    """A scan can miss a card, and the center level is only a reminder threshold."""
    if not owned or not isinstance(level, int) or not 1 <= level <= 60:
        return ''
    targets = sorted(LEVELING_RECIPES, key=lambda name: -LEVELING_STARS[name])
    if level == 60:
        targets = list(GRADUATE_CORE) + targets
    for name in targets:
        recipe = PRODUCTION_RECIPES[name]
        if name in owned:
            continue
        if isinstance(recipe.unlock, int):
            if recipe.unlock > level:
                continue
            source = f'研发中心 Lv{recipe.unlock}'
        elif name == '阿妮塔连体衣':
            source = recipe.unlock
        else:
            continue
        return f'配方清单未识别到「{name}」，请核对{source}'
    return ''


def select_overloaded_daily_order_indices(orders, owned_recipes=None, allowed_recipes=None,
                                          slot_count=5, known_stock=None, ratios=None, raw_storage=None,
                                          weekly_reserved=None, in_flight=None):
    """Return row indices to delete from overloaded primary raw rooms to balance daily orders."""
    if allowed_recipes:
        pool = set(allowed_recipes)
    elif owned_recipes:
        pool = set(owned_recipes) & set(RECIPE_INPUTS)
    else:
        return []
    available_rooms = {
        room for room in (recipe_primary_raw_room(r, ratios=ratios) for r in pool) if room
    }
    if len(available_rooms) < 2:
        return []
    room_cap = max(2, int(math.ceil(float(max(1, int(slot_count or 5))) / float(len(available_rooms)))))
    available = dict(known_stock or {})
    pending = {}
    for entry in orders or ():
        name = entry.get('name', '') if isinstance(entry, dict) else getattr(entry, 'name', '')
        room = recipe_primary_raw_room(name, ratios=ratios)
        if room:
            idx = int(entry['index'] if isinstance(entry, dict) else entry.index)
            amount = max(1, int((entry.get('amount') if isinstance(entry, dict) else entry.amount) or 60))
            stock = max(0, int((entry.get('stock') if isinstance(entry, dict) else entry.stock) or 0))
            available.setdefault(name, stock)
            pending[idx] = (room, name, amount)
    for name, qty in (in_flight or {}).items():
        available[name] = available.get(name, 0) + qty
    load = dict.fromkeys(RAW_ROOMS, 0)
    for name, qty in (weekly_reserved or {}).items():
        _, hours = _order_workload(name, qty, available, ratios)
        for room in load:
            load[room] += hours[room]

    ceiling = raw_stock_limit(raw_storage)
    overloaded = []
    kept = dict.fromkeys(RAW_ROOMS, 0)
    repeats = {name: 1 for name, qty in (weekly_reserved or {}).items() if qty > 0}
    has_surplus_order = False
    while pending:
        ranked = []
        for idx, (room, name, amount) in pending.items():
            trial = available.copy()
            raw, hours = _order_workload(name, amount, trial, ratios)
            surplus = sum(min(q, max(0, available.get(k, 0) - ceiling)) for k, q in raw.items())
            scarce = sum(max(0, q - available[k]) for k, q in raw.items() if k in available)
            progress = available.get(name, 0) / amount
            needs_room = any(k in raw for k in RAW_ROOMS[room])
            # Each extra star discounts marginal bottleneck time modestly, without overriding stock.
            stars = 1 if allowed_recipes else LEVELING_STARS.get(name, 1)
            peak = max(load[r] + hours[r] for r in load) - max(load.values())
            key = (-surplus, needs_room, -progress if progress >= 0.35 else 0,
                   repeats.get(name, 0),
                   peak / (1 + 0.25 * (stars - 1)), max(hours[r] for r in load),
                   sum(hours.values()), -stars, idx)
            ranked.append((key, idx, trial, hours, needs_room, surplus, scarce, progress))
        _, idx, trial, hours, needs_room, surplus, scarce, progress = min(ranked)
        room, name, _ = pending.pop(idx)
        blocked = has_surplus_order and scarce > 0 and progress < 0.35
        if needs_room and not surplus and (kept[room] >= room_cap or blocked):
            overloaded.append(idx)
            continue
        has_surplus_order |= surplus > 0
        kept[room] += 1
        repeats[name] = repeats.get(name, 0) + 1
        available = trial
        for r in load:
            load[r] += hours[r]
    return sorted(overloaded)


def choose_idle_raw_material(category, owned_recipes=None, known_stock=None, storage=None, planned_raw=0,
                             power_blocked=False, ratios=None, max_fill_ratio=0.55,
                             stock_ceiling=None, batch_target=60):
    """Pick `(material, target)` to pre-stock an idle raw room when storage & power have headroom."""
    if power_blocked or category not in RAW_ROOMS or not owned_recipes:
        return None, 0
    pool = set(owned_recipes) & set(RECIPE_INPUTS)
    if not pool:
        return None, 0
    stock_map = dict(known_stock or {})
    recipe_raw = {r: resolve_raw_needs({r: 60}, ratios=ratios) for r in pool}
    stock_ceiling = raw_stock_limit(storage) if stock_ceiling is None else int(stock_ceiling)
    if storage and len(storage) >= 2 and storage[1] > 0:
        cap_limit = int(storage[1] * float(max_fill_ratio))
        room_budget = cap_limit - int(storage[0]) - int(planned_raw or 0)
        if room_budget < 15:
            # 其它车间 8~10h 长单预留（planned_raw）可能把 55% 预算占满，
            # 但当实际仓容仍有充裕空位（< 50%）且本车间有极低库存必需原料（<= 15）时，
            # 放行一小批预屯，防止植物等原料车间连续空转数小时。
            direct_room = cap_limit - int(storage[0])
            has_low_stock = any(
                int(stock_map.get(mat, 0) or 0) <= 15
                and any(mat in reqs for reqs in recipe_raw.values())
                for mat in RAW_ROOMS[category]
            )
            if has_low_stock and storage[0] < int(storage[1] * 0.50) and direct_room >= 30:
                room_budget = min(30, direct_room)
            else:
                return None, 0
        target = min(int(batch_target), room_budget)
    else:
        target = int(batch_target)
    best_mat, best_target = None, 0
    best_key = None
    for idx, mat in enumerate(RAW_ROOMS[category]):
        cur_stock = int(stock_map.get(mat, 0) or 0)
        # Buffer one order per unlocked recipe, bounded by the shared warehouse budget.
        uses = [reqs[mat] for reqs in recipe_raw.values() if mat in reqs]
        limit = min(stock_ceiling, max(24, sum(uses)))
        gap = limit - cur_stock
        if not uses or gap < 15:
            continue
        key = (cur_stock <= limit // 4, len(uses), gap, -idx)
        if best_key is None or key > best_key:
            best_key = key
            best_mat = mat
            best_target = min(target, gap)
    return best_mat, best_target


def material_deficits(recipe, counters):
    inputs = RECIPE_INPUTS.get(recipe, ())
    if not inputs or len(inputs) != len(counters) or any(not pair or pair[1] <= 0 for pair in counters):
        return {}
    return {name: need - have for name, (have, need) in zip(inputs, counters) if have < need}


def recipe_ingredient_need(recipe, output_qty, ratios=None):
    """Scale target `output_qty` of `recipe` into exact ingredient counts via known or observed ratios."""
    qty = int(output_qty or 0)
    if qty <= 0:
        return {}
    inputs = RECIPE_INPUTS.get(recipe, ())
    if not inputs:
        return {}
    io = RECIPE_IO_RATIOS.get(recipe) or (ratios or {}).get(recipe)
    if io and len(io) == 2 and len(io[0]) == len(inputs) and io[1] > 0:
        in_tuple, out_unit = io
        return {
            ing: max(1, int(math.ceil(qty * float(in_num) / float(out_unit))))
            for ing, in_num in zip(inputs, in_tuple)
        }
    return {ing: qty for ing in inputs}


def _deduct_available(need, item, avail):
    have = avail.get(item, 0)
    if have <= 0:
        return need
    used = min(need, have)
    avail[item] = have - used
    return need - used


def resolve_raw_needs(material_needs, ratios=None, known_stock=None, in_flight=None):
    """Expand product/intermediate deficits into leaf raw materials using true IO ratios and stock."""
    avail = {}
    for src in (known_stock, in_flight):
        for k, v in (src or {}).items():
            if v and int(v) > 0:
                avail[k] = avail.get(k, 0) + int(v)
    raw = {}
    pending = [(name, int(amount), frozenset()) for name, amount in (material_needs or {}).items() if amount and amount > 0]
    while pending:
        name, amount, seen = pending.pop()
        if name in seen or amount <= 0:
            continue
        if name in RAW_MATERIALS or name in EXTERNAL_INGREDIENTS:
            raw[name] = raw.get(name, 0) + amount
            continue
        req_map = recipe_ingredient_need(name, amount, ratios=ratios)
        if req_map:
            branch = seen | {name}
            for item, req in req_map.items():
                rem = _deduct_available(req, item, avail) if (known_stock is not None or in_flight is not None) else req
                if rem > 0:
                    pending.append((item, rem, branch))
    return raw


def compute_intermediate_deficits(demands, in_flight_output=None, known_stock=None, ratios=None):
    """Compute net deficits for craftable intermediate goods required by remaining `demands`."""
    dmap = dict(demands or {})
    avail = {}
    for k, v in (known_stock or {}).items():
        if k not in dmap and v and int(v) > 0:
            avail[k] = avail.get(k, 0) + int(v)
    for k, v in (in_flight_output or {}).items():
        spare = max(0, int(v or 0) - int(dmap.get(k, 0) or 0))
        if spare > 0:
            avail[k] = avail.get(k, 0) + spare
    needed = {}
    pending = [(name, int(amt), frozenset()) for name, amt in dmap.items() if amt and int(amt) > 0]
    while pending:
        name, amt, seen = pending.pop()
        if name in seen or amt <= 0:
            continue
        req_map = recipe_ingredient_need(name, amt, ratios=ratios)
        if not req_map:
            continue
        branch = seen | {name}
        for ing, req in req_map.items():
            if ing not in RECIPE_INPUTS:
                continue
            rem = _deduct_available(req, ing, avail)
            if rem > 0:
                needed[ing] = needed.get(ing, 0) + rem
                pending.append((ing, rem, branch))
    return needed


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


def batch_net_warehouse_delta(recipe, output, materials=None):
    """Return net finished-warehouse space added after deducting immediately consumed intermediates."""
    if output is None or output <= 0:
        return output
    consumed = 0
    inputs = RECIPE_INPUTS.get(recipe, ())
    for ing, pair in zip(inputs, materials or ()):
        if ing in RECIPE_INPUTS and pair is not None and len(pair) >= 2 and pair[1] and pair[1] > 0:
            consumed += int(pair[1])
    return max(0, int(output) - consumed)


def remaining_order_deficits(demands, in_flight_output=None):
    """Subtract active in-flight batch output from unmet order quantities."""
    flight = dict(in_flight_output or {})
    remaining = {}
    for name, need in (demands or {}).items():
        rem = int(need or 0) - int(flight.get(name, 0) or 0)
        if rem > 0:
            remaining[name] = rem
    return remaining


def workers_for_target_output(worker_count, current_output, target_output):
    """Scale selected worker count down to the minimum needed to hit `target_output`."""
    if worker_count <= 1 or not current_output or current_output <= 0 or target_output is None or target_output <= 0:
        return max(0, int(worker_count))
    per_worker = float(current_output) / float(worker_count)
    needed = int(math.ceil(float(target_output) / per_worker))
    return max(1, min(int(worker_count), needed))


def product_warehouse_crowded(warehouse, planned_product=0, ratio=0.65):
    """Return True when finished warehouse (including in-flight output) reaches equilibrium threshold."""
    if warehouse and len(warehouse) >= 2 and warehouse[1] > 0:
        return (int(warehouse[0]) + max(0, int(planned_product or 0))) / float(warehouse[1]) >= float(ratio)
    return False


def plan_workshop_recipe_order(base_priority, demands=None, in_flight_output=None, in_flight_counts=None,
                               material_needs=None, abundant_materials=None, order_only=False,
                               intermediate_deficits=None, known_stock=None, allow_fallback=True,
                               raw_storage=None, ratios=None, graduate=False):
    """Rank workshop recipes by unmet order deficits, proven intermediate shortages, and diversity."""
    demands_map = dict(demands or {})
    flight = dict(in_flight_output or {})
    remaining = remaining_order_deficits(demands_map, flight)
    counts = dict(in_flight_counts or {})
    abundant = set(abundant_materials or ())
    stock_map = dict(known_stock or {})

    if intermediate_deficits is not None:
        needed_intermediates = {
            dep for dep, need in intermediate_deficits.items()
            if dep in RECIPE_INPUTS and dep not in remaining and int(need or 0) > 0
        }
        for dep, need in (material_needs or {}).items():
            if (dep in RECIPE_INPUTS and dep not in remaining and dep not in abundant
                    and int(need or 0) > int(flight.get(dep, 0) or 0)
                    and int(stock_map.get(dep, 0) or 0) < int(need or 0)):
                needed_intermediates.add(dep)
    else:
        needed_intermediates = {
            dep for dep, need in (material_needs or {}).items()
            if dep in RECIPE_INPUTS and dep not in remaining
            and int(need or 0) > int(flight.get(dep, 0) or 0)
        }

    def waiting_for_input(name):
        # A raw counter alone cannot confirm a shared shortage across workshops.
        return any(stock_map.get(dep) == 0 and (dep in needed_intermediates or flight.get(dep, 0) > 0)
                   for dep in RECIPE_INPUTS.get(name, ()))

    def rank(name, unverified, count, index):
        target = remaining.get(name) or (intermediate_deficits or {}).get(name) or 60
        surplus, scarce, _ = recipe_raw_pressure(name, target, stock_map, raw_storage, ratios, flight)
        cash = 0
        if surplus and name in DAILY_ORDER_CASH:
            qty, reward = DAILY_ORDER_CASH[name]
            recipe = PRODUCTION_RECIPES[name]
            cash = reward * recipe.output / (qty * recipe.hours)
        return (waiting_for_input(name), unverified, -surplus, scarce if surplus else 0, count, -cash, index, name)

    bucketed = ([], [], [], [])
    seen = set()
    for idx, name in enumerate(base_priority or ()):
        seen.add(name)
        cnt = int(counts.get(name, 0) or 0)
        unverified_inter = 0
        # Give another line useful work while a missing input is being made.
        if name in remaining and cnt == 0 and not waiting_for_input(name):
            tier = 0
        elif name in remaining or name in needed_intermediates:
            tier = 1
            if (name not in remaining and name in needed_intermediates
                    and name not in stock_map
                    and int((material_needs or {}).get(name, 0) or 0) <= 0):
                unverified_inter = 1
        elif order_only or not allow_fallback:
            continue
        elif graduate and name in GRADUATE_RECIPES:
            tier = 2 if cnt == 0 else 3
        elif known_stock is not None and (
                name in demands_map or name in abundant or stock_map.get(name, 0) + flight.get(name, 0) >= 60):
            continue
        elif name not in demands_map and name not in abundant and cnt == 0:
            tier = 2
        else:
            tier = 3
        bucketed[tier].append(rank(name, unverified_inter, cnt, idx))

    extra_idx = len(base_priority or ())
    for name in sorted(needed_intermediates):
        if name not in seen:
            unverified = (
                1 if (name not in stock_map and int((material_needs or {}).get(name, 0) or 0) <= 0) else 0
            )
            bucketed[1].append(rank(name, unverified, int(counts.get(name, 0) or 0), extra_idx))
            extra_idx += 1

    ordered = []
    for bucket in bucketed:
        ordered.extend(item[-1] for item in sorted(bucket))
    return tuple(ordered)


def raw_power_reserve_for_needs(material_needs, active_raw_cats=(), start_raw_enabled=True, max_reserve=None,
                                workers=None, stock=None, storage=None, active_materials=None,
                                unit_power=None, active_workers=None):
    """Sum the additional power needed by the next material in each room."""
    if not start_raw_enabled or not material_needs:
        return 0
    raw_needs = resolve_raw_needs(material_needs)
    reserve = 0
    for category in RAW_ROOMS:
        if category in active_raw_cats:
            continue
        material = choose_needed_raw_material(category, raw_needs, stock, storage)
        if not material:
            continue
        current = (active_materials or {}).get(category)
        if current != material:
            count = (workers or {}).get(category, 9)
            power = (unit_power or {}).get(material, RAW_RECIPE_DATA[material].power)
            # A confirmed running room will release its current draw when it stops.
            current_power = (unit_power or {}).get(current, 0) * (active_workers or {}).get(category, count)
            reserve += max(0, count * power - current_power)
    return min(max_reserve, reserve) if max_reserve is not None else reserve


def compute_prison_delay_minutes(supplied, started, started_tiers, state=None, now=None,
                                 duration_map=None, deleted_refresh=False):
    """Compute delay minutes until next raw/workshop completion, 6m free-refresh check, or None."""
    from module.resonance.prison_state import next_completion_minutes

    dmap = duration_map or {'short': 125, 'medium': 245, 'long': 485}
    earliest = next_completion_minutes(state, now=now) if state else None
    if supplied:
        delay = min(60, earliest) if earliest is not None else 60
    elif started:
        tier_min = min(dmap.get(t, 125) for t in started_tiers) if started_tiers else 125
        delay = min(tier_min, earliest) if earliest is not None else tier_min
    else:
        delay = earliest
    if deleted_refresh:
        return min(6, delay) if delay is not None else 6
    return delay


def parse_raw_speed(text):
    """Parse raw workshop speed string like '9/1小时' or '9/1' into `(qty, hours)`."""
    match = re.search(r'(\d+)\s*/\s*(\d+)', str(text or ''))
    if not match:
        return None
    qty, hours = int(match.group(1)), int(match.group(2))
    return (qty, hours) if qty >= 0 and hours > 0 else None


def raw_hourly_rate(speed):
    """Convert `(qty, hours)` raw speed tuple into units produced per hour."""
    if speed and len(speed) >= 2 and speed[0] > 0 and speed[1] > 0:
        return float(speed[0]) / float(speed[1])
    return 0.0


def raw_warehouse_margin(capacity):
    """Return safety headroom kept free in raw storage to avoid overflowing on harvest."""
    return max(30, int(capacity * 0.08)) if capacity and capacity > 0 else 0


def raw_stock_limit(storage=None):
    """Keep a single fiber below 20% of the warehouse and at most 120 units."""
    return min(120, max(1, storage[1] // 5)) if storage and storage[1] > 0 else 120


def recipe_raw_pressure(recipe, deficit, stock, storage=None, ratios=None, in_flight=None):
    """Measure old stock this production would use and inputs with a verified shortage."""
    intermediate_stock = {name: qty for name, qty in stock.items() if name in RECIPE_INPUTS}
    upcoming = {name: qty for name, qty in (in_flight or {}).items() if name != recipe}
    raw = resolve_raw_needs({recipe: deficit}, ratios, intermediate_stock, upcoming)
    ceiling = raw_stock_limit(storage)
    surplus = sum(min(need, max(0, stock.get(name, 0) - ceiling)) for name, need in raw.items()
                  if name in RAW_MATERIALS)
    scarce = sum(max(0, need - stock[name]) for name, need in raw.items() if name in stock)
    return surplus, scarce, raw


def choose_needed_raw_material(category, needs, stock=None, storage=None, eligible=None):
    """Prioritize materials with a shortage and low stock in the same room."""
    stock = stock or {}
    ceiling = raw_stock_limit(storage)
    candidates = (name for name in RAW_ROOMS[category]
                  if needs.get(name, 0) > 0 and stock.get(name, 0) < ceiling
                  and (eligible is None or name in eligible))
    return max(candidates, key=lambda name: (stock.get(name, 0) <= ceiling // 4,
                                              min(needs[name], ceiling - stock.get(name, 0)),
                                              -stock.get(name, 0)), default=None)


def raw_workshop_speed(material, workers):
    recipe = RAW_RECIPE_DATA.get(material)
    if recipe and workers and workers > 0:
        return recipe.output * workers, recipe.hours
    return None


def compute_raw_target_quantity(material, raw_needs, storage, planned_raw=0, hourly_rate=0.0, stock=0,
                                prestock=False):
    """Compute desired output for `material`, floored for setup overhead and capped by safe free storage."""
    need = int((raw_needs or {}).get(material, 0) or 0)
    if need <= 0:
        return 0
    floor_target = max(24, int(math.ceil(hourly_rate * 2))) if hourly_rate and hourly_rate > 0 else 24
    if prestock or (storage and len(storage) >= 2 and storage[1] > 0
                    and storage[0] + (planned_raw or 0) >= storage[1] * 0.70):
        floor_target = 0
    desired = min(max(need, floor_target), max(0, raw_stock_limit(storage) - stock))
    if hourly_rate > 0:
        desired = min(desired, max(1, int(hourly_rate * 24)))
    if storage and len(storage) >= 2 and storage[1] > 0:
        used, cap = int(storage[0]), int(storage[1])
        free = max(0, cap - used - int(planned_raw or 0))
        safe_free = max(0, free - raw_warehouse_margin(cap))
        return min(desired, safe_free) if safe_free > 0 else 0
    return desired


def estimate_raw_eta_minutes(target, produced, hourly_rate, storage=None, planned_raw=0,
                             default_minutes=60, max_minutes=1440):
    """Estimate minutes until a running raw workshop reaches `target` or safe warehouse ceiling."""
    if not hourly_rate or hourly_rate <= 0:
        return int(default_minutes)
    rem_target = max(0, int(target) - int(produced or 0)) if target and int(target) > 0 else None
    rem_space = None
    if storage and len(storage) >= 2 and storage[1] > 0:
        cap = int(storage[1])
        rem_space = max(
            0,
            cap - raw_warehouse_margin(cap) - int(storage[0]) - int(planned_raw or 0) - int(produced or 0),
        )
    rems = [r for r in (rem_target, rem_space) if r is not None]
    if not rems:
        return int(default_minutes)
    rem = min(rems)
    if rem <= 0:
        return 10
    mins = int(math.ceil(rem / float(hourly_rate) * 60.0))
    return max(15, min(int(max_minutes), mins))


def should_stop_raw_workshop(material, produced, target, storage=None, planned_raw=0, hourly_rate=0.0,
                             desired_material=None, desired_need=0, current_need=0, power_blocked=False):
    """Decide whether a running raw workshop should stop to prevent overflow or switch material."""
    if storage and len(storage) >= 2 and storage[1] > 0:
        used, cap = int(storage[0]), int(storage[1])
        margin = raw_warehouse_margin(cap)
        projected = used + int(planned_raw or 0) + int(produced or 0)
        if projected >= cap - margin:
            return True, '原料仓防爆仓'
        if hourly_rate > 0 and projected + float(hourly_rate) >= cap - max(20, int(cap * 0.05)):
            return True, '下周期将满仓，提前终止'
    if target > 0 and produced >= target:
        return True, f'已达目标产量 {produced}/{target}'
    if (desired_material and desired_material != material
            and (target <= 0 or (int(desired_need or 0) > int(current_need or 0)
                                 and produced >= max(1, target // 2)))):
        return True, f'切换生产更急需原料 {desired_material}'
    if target <= 0 and (
            produced > 0 or power_blocked
            or (storage and len(storage) >= 2 and storage[1] > 0 and storage[0] / storage[1] >= 0.70)):
        return True, '当前无订单需求，终止省电防爆仓'
    return False, ''
