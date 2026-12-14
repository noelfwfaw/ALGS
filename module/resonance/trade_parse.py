"""Text parsing and target-matching helpers for Resonance Solstice exchange trade."""

from difflib import SequenceMatcher
import re
import unicodedata

from module.resonance.shop import normalize_name


def _split_cargo_tail(tail, cap_len, cap):
    """Split '<prefix>[1]<cap>' into int(prefix) or None, preferring misread '1' over dropped '/'."""
    for sep in (1, 0):
        cut = len(tail) - cap_len - sep
        if cut <= 0 or (sep and tail[cut] != '1'):
            continue
        prefix = tail[:cut]
        if len(prefix) > 1 and prefix[0] == '0':
            continue
        return int(prefix)
    return None


def parse_cargo_text(text, known_max=None):
    """Parse cargo indicator like '108+226/994' or '41934' (misread '/') into (loaded, delta, capacity)."""
    raw = normalize_name(text or '')
    match = re.fullmatch(r'(\d+)([+-]\d+)?/(\d+)', raw)
    if match:
        loaded = int(match.group(1))
        delta = int(match.group(2)) if match.group(2) else 0
        return loaded, delta, int(match.group(3))

    delta_match = re.fullmatch(r'(\d+)([+-])(\d+)', raw)
    if delta_match:
        loaded = int(delta_match.group(1))
        sign = 1 if delta_match.group(2) == '+' else -1
        tail = delta_match.group(3)
    elif raw.isdigit():
        loaded = None
        sign = 0
        tail = raw
    else:
        return None

    def try_cap(cap_len, cap):
        val = _split_cargo_tail(tail, cap_len, cap)
        if val is None:
            return None
        if loaded is None:
            return (val, 0, cap) if 0 <= val <= cap else None
        delta = sign * val
        if 0 <= loaded <= cap and 0 <= loaded + delta <= cap:
            return loaded, delta, cap
        return None

    if known_max and known_max > 0:
        ms = str(known_max)
        if tail.endswith(ms):
            parsed = try_cap(len(ms), known_max)
            if parsed is not None:
                return parsed
    for n_total, lo, hi in ((3, 150, 999), (4, 1000, 3000)):
        if len(tail) <= n_total:
            continue
        cap = int(tail[-n_total:])
        if lo <= cap <= hi:
            parsed = try_cap(n_total, cap)
            if parsed is not None:
                return parsed
    return None


def parse_fraction_text(text):
    """Parse 'cur/total' OCR output into (cur, total)."""
    match = re.fullmatch(r'(\d+)/(\d+)', normalize_name(text or ''))
    return (int(match.group(1)), int(match.group(2))) if match else None


def parse_fatigue_text(text, known_max=None):
    """Parse 'cur/max' fatigue OCR, recovering dropped '/' (e.g. '894912' -> (894, 912))."""
    frac = parse_fraction_text(text)
    if frac is not None and frac[1] > 0:
        return frac
    digits = normalize_name(text or '')
    if not digits.isdigit():
        return None
    if known_max and known_max > 0:
        ms = str(known_max)
        if digits.endswith(ms):
            for sep in (0, 1):
                cut = len(digits) - len(ms) - sep
                if cut > 0 and (sep == 0 or digits[cut] == '1') and int(digits[:cut]) <= known_max:
                    return int(digits[:cut]), known_max
    for n_total, lo, hi in ((3, 150, 999), (4, 1000, 1500)):
        for sep in (0, 1):
            cut = len(digits) - n_total - sep
            if cut > 0 and (sep == 0 or digits[cut] == '1'):
                cur, total = int(digits[:cut]), int(digits[-n_total:])
                if lo <= total <= hi and cur <= total:
                    return cur, total
    return None


def parse_pct_text(text):
    """Parse percentage string like '13.0%' into float."""
    match = re.fullmatch(r'(\d+(?:\.\d+)?)%', normalize_name(text or ''))
    return float(match.group(1)) if match else None


def parse_restock_owned_text(text):
    """Parse owned restock-book count from OCR text (tolerating non-digit or spaced prefixes)."""
    groups = re.findall(r'\d+', unicodedata.normalize('NFKC', str(text or '')))
    return int(groups[-1]) if groups else None


def split_buy_targets(plan_or_items):
    """Split a route leg dict or name sequence into (full_names_set, partial_tail_name)."""
    if isinstance(plan_or_items, dict):
        full_names = set()
        tail_name = None
        for item in plan_or_items.get('combinations', ()):
            name = normalize_name(item.get('name', ''))
            if not name:
                continue
            buy_lot = item.get('buy_lot', 0)
            avail_lot = item.get('available_lot', buy_lot)
            if buy_lot < avail_lot:
                tail_name = name
            else:
                full_names.add(name)
        return full_names, tail_name

    full_names = {normalize_name(name) for name in (plan_or_items or ()) if normalize_name(name)}
    return full_names, None


def match_buy_target(ocr_name, target_names):
    """Match an OCR commodity name to `target_names` (exact, fuzzy >= 0.75, or unique 1-char)."""
    if ocr_name in target_names:
        return ocr_name
    if len(ocr_name) < 3:
        return None
    score, tgt = max(
        ((SequenceMatcher(None, ocr_name, t).ratio(), t) for t in target_names),
        default=(0.0, None),
    )
    if score >= 0.75:
        return tgt
    one_diff = [
        t for t in target_names
        if len(t) == len(ocr_name) and sum(a != b for a, b in zip(ocr_name, t)) == 1
    ]
    return one_diff[0] if len(one_diff) == 1 else None
