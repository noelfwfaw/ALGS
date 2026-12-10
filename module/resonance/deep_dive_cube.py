"""Read the player's cube view and plan actions on surface cells."""

from functools import lru_cache
from heapq import heappop, heappush
from itertools import combinations, count

import cv2
import numpy as np

from module.resonance import assets


# The reset view shows the player's face and the positive row/column sides.
# A cell is (row, column, height, outward normal); normals are signed axes.
BOARD = (210, 55, 988, 617)


def cube_actions(size, player, boss, move, rotate):
    """Reach the singularity in the fewest turns, then the fewest actions."""
    sequence = count()
    todo = [(0, 0, next(sequence), player, boss, move, rotate, ())]
    visited = set()
    while todo:
        turns, steps, _, player, boss, move, rotate, path = heappop(todo)
        if player == boss:
            return path
        state = player, boss, move, rotate
        if state in visited:
            continue
        visited.add(state)
        if not move and not rotate:
            heappush(todo, (turns + 1, steps, next(sequence), player, boss, True, True, path))
            continue
        normal_axis = abs(player[3]) - 1
        for axis in range(3):
            if axis == normal_axis:
                continue
            for direction in (-1, 1):
                if move and 0 <= player[axis] + direction < size:
                    cell = list(player)
                    cell[axis] += direction
                    heappush(todo, (turns, steps + 1, next(sequence), tuple(cell), boss, False, rotate,
                                    path + (('move', axis, direction),)))
                if rotate:
                    slice_axis = 3 - axis - normal_axis
                    level = player[slice_axis]
                    normal_sign = 1 if player[3] > 0 else -1
                    sense = direction * normal_sign
                    a = roll(player, axis, normal_axis, sense, size)
                    b = roll(boss, axis, normal_axis, sense, size) if boss[slice_axis] == level else boss
                    heappush(todo, (turns, steps + 1, next(sequence), a, b, move, False,
                                    path + (('rotate', axis, direction),)))
    return ()


def roll(cell, axis, normal_axis, sense, size):
    result = list(cell)
    last = size - 1
    old_a, old_b = cell[axis], cell[normal_axis]
    if sense > 0:
        result[axis], result[normal_axis] = old_b, last - old_a
    else:
        result[axis], result[normal_axis] = last - old_b, old_a
    normal = cell[3]
    if abs(normal) == normal_axis + 1:
        result[3] = sense * (axis + 1) * (1 if normal > 0 else -1)
    elif abs(normal) == axis + 1:
        result[3] = -sense * (normal_axis + 1) * (1 if normal > 0 else -1)
    return tuple(result)


def _match(image, template):
    result = cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(result)
    height, width = template.shape[:2]
    return score, (x + width // 2, y + height // 2)


def pawn(image, zoomed):
    x1, y1, x2, y2 = BOARD if zoomed else (390, 55, 900, 286)
    region = image[y1:y2, x1:x2]
    scales = (0.87, 0.94, 1.0) if zoomed else (0.56, 0.64, 0.73)
    templates = [(assets.TEMPLATE_DIVE_PAWN, 73, scales)]
    if not zoomed:
        templates.append((assets.TEMPLATE_DIVE_PAWN_DIM, 48, (0.88, 1.0, 1.09)))
    # Pawns on the far edge of the larger cube are smaller even in the reset view.
    templates.append((assets.TEMPLATE_DIVE_PAWN_BODY, 21, scales if zoomed else (0.48, 0.50, 0.52) + scales))
    for template, offset, sizes in templates:
        source = template.image
        score, (x, y), scale = max(
            (*_match(region, cv2.resize(source, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)), scale)
            for scale in sizes
        )
        if score >= 0.65:
            return x + x1, y + y1 + round(offset * scale)
    return None


def singularity(image, zoomed=False):
    x1, y1, x2, y2 = BOARD
    region = image[y1:y2, x1:x2]
    if zoomed:
        templates = (assets.TEMPLATE_DIVE_STAR_ZOOM,)
    else:
        templates = (assets.TEMPLATE_DIVE_STAR_TOP, assets.TEMPLATE_DIVE_STAR_SIDE,
                     assets.TEMPLATE_DIVE_STAR_GLOW, assets.TEMPLATE_DIVE_STAR_LEFT)
    candidates = []
    for template in templates:
        score, (x, y) = _match(region, template.image)
        if score >= (0.50 if zoomed else 0.54):
            side = template in (assets.TEMPLATE_DIVE_STAR_SIDE, assets.TEMPLATE_DIVE_STAR_LEFT)
            candidates.append((score, (x + x1, y + y1), side))
    if candidates:
        _, point, side = max(candidates)
        return point, side
    if zoomed:
        x1, x2, y2 = 335, 945, 435
        region = image[y1:y2, x1:x2]
    r, g, b = region.transpose(2, 0, 1).astype(np.int16)
    glow = ((r > 169) & (r - g > 62) & (r - b > 32)).astype(np.float32)
    density = cv2.blur(glow, (79, 79), borderType=cv2.BORDER_CONSTANT)
    _, score, _, (x, y) = cv2.minMaxLoc(density)
    if score > 0.35:
        point = x + x1, y + y1
        side = not zoomed and (point[1] > 306 or not 408 <= point[0] <= 875)
        return point, side
    return None


def _direction(dx, dy):
    axis = 0 if dx * dy < 0 else 1
    return axis, 1 if dy > 0 else -1


def inspiration_near(image, point):
    x, y = point
    r, g, b = image[y - 48:y - 12, x - 37:x + 38].transpose(2, 0, 1)
    return np.count_nonzero((r > 212) & (g > 183) & (b < 118))


def action_points(image, position, move):
    """Return only directions with a cyan tile outline or rotation arrow."""
    x1, y1, x2, y2 = BOARD
    r, g, b = image[y1:y2, x1:x2].transpose(2, 0, 1)
    if move:
        return _move_points(r, g, b, (x1, y1), position)
    bright = _rotation_arrow_centers((r < 115) & (g > 190) & (b > 198))
    if position is not None:
        found = _rotation_points(bright, position)
        if found:
            return found
    elif cube_size(image) == 4:
        # The plane badge covers the back corner pawn and clips its upper arrows.
        position = surface_cells(4)[(0, 0, 3, 3)]
        found = _rotation_points(bright, position)
        if _rotation_pair(found.get((0, 1)), found.get((1, 1)), position[0]):
            return {(0, 1): found[(0, 1)], (1, 1): found[(1, 1)]}

    # The glow can obscure the pawn on any top cell. Require both arrow pairs.
    red = r.astype(np.int16)
    cyan = (r < 115) & (g > 95) & (b > 103) & (g - red > 37) & (b - red > 43)
    arrows = tuple(_rotation_arrow_centers(cyan))
    for cell, position in surface_cells(3).items():
        if cell[3] != 3:
            continue
        found = _rotation_points(arrows, position, horizontal=(87, 113))
        if (_rotation_pair(found.get((1, -1)), found.get((0, -1)), position[0])
                and _rotation_pair(found.get((0, 1)), found.get((1, 1)), position[0])
                and 78 <= found[(0, 1)][1] - found[(1, -1)][1] <= 91):
            return found
    return {}


def _rotation_pair(left, right, center):
    return left and right and abs(left[0] + right[0] - 2 * center) <= 16 and abs(left[1] - right[1]) <= 6


def _rotation_arrow_centers(cyan):
    x1, y1, _, _ = BOARD
    mask = cyan.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        x, y, width, height = cv2.boundingRect(contour)
        if 25 <= width <= 53 and 12 <= height <= 28 and 160 <= cv2.contourArea(contour) <= 550:
            yield x + x1 + width // 2, y + y1 + height // 2


def _rotation_points(arrows, position, horizontal=(55, 155)):
    found = {}
    for x, y in arrows:
        dx, dy = x - position[0], y - position[1]
        if not (horizontal[0] <= abs(dx) <= horizontal[1] and 19 <= abs(dy) <= 80):
            continue
        direction = _direction(dx, dy)
        # The arrow sits beyond its 90° label along the same diagonal.
        if direction not in found or abs(dx) > abs(found[direction][0] - position[0]):
            found[direction] = (x, y)
    return found


def _move_points(r, g, b, origin, position):
    red = r.astype(np.int16)
    cyan = (r < 155) & (g > 97) & (b > 122) & (g - red > 30) & (b - red > 34)
    mask = cv2.morphologyEx(cyan.astype(np.uint8) * 255, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    points = []
    for contour in contours:
        x, y, width, height = cv2.boundingRect(contour)
        if 120 <= width <= 200 and 63 <= height <= 115 and cv2.contourArea(contour) >= 260:
            xs, ys = contour[:, 0, :].T
            # A glow can hide a tip. Use the side tips only when both are on the same center line.
            left = np.median(ys[xs < x + 6])
            right = np.median(ys[xs > x + width - 7])
            if abs(left - right) <= 8:
                center = x + width // 2, int((left + right) / 2)
            else:
                tips = xs[(ys < y + 6) | (ys > y + height - 7)]
                center = int(np.median(tips)), y + height // 2
            points.append((center[0] + origin[0], center[1] + origin[1]))
    midpoints = [((x + ax) // 2, (y + ay) // 2) for (x, y), (ax, ay) in combinations(points, 2)
                 if 175 <= abs(x - ax) <= 248 and 75 <= abs(y - ay) <= 135]
    if midpoints:
        position = np.median(midpoints, axis=0)
    if position is None:
        return {}
    found = {}
    for x, y in points:
        dx, dy = x - position[0], y - position[1]
        if 70 <= abs(dx) <= 145 and 22 <= abs(dy) <= 80:
            found[_direction(dx, dy)] = (x, y)
    return found


@lru_cache()
def surface_cells(size):
    # Perspective of the cuboid face after tapping Reset View.
    last = size - 1
    top = {
        3: ((640, 104), (850, 193), (640, 288), (430, 193)),
        4: ((640, 80), (887, 181), (640, 309), (393, 181)),
    }[size]
    projection = cv2.getPerspectiveTransform(
        np.float32(((0, 0), (0, size), (size, size), (size, 0))), np.float32(top))
    points = np.float32([[[row + 0.5, col + 0.5] for row in range(size) for col in range(size)]])
    centers = cv2.perspectiveTransform(points, projection)[0]
    cells = {(row, col, last, 3): tuple(centers[row * size + col])
             for row in range(size) for col in range(size)}
    span, inset, front_y, slope, pitch = (74, 64, 490, 0.50, 85) if size == 3 else (65, 53, 456, 0.48, 68)
    for across in range(size):
        for level in range(size):
            spread = (size - across - 0.5) * span + inset
            y = front_y - slope * spread + (last - level) * pitch
            cells[last, across, level, 1] = (640 - spread, y)
            cells[across, last, level, 2] = (640 + spread, y)
    return cells


def nearest_cell(size, point, side=False):
    if size not in (3, 4):
        return None
    x, y = point
    if not side:
        candidates = ((cell, point) for cell, point in surface_cells(size).items() if cell[3] == 3)
    else:
        candidates = ((cell, point) for cell, point in surface_cells(size).items() if cell[3] in (1, 2))
    distances = ((abs(x - px) + abs(y - py) * 1.6, cell) for cell, (px, py) in candidates)
    distance, cell = min(distances)
    return cell if distance < 53 else None


def singularity_cell(size, boss):
    if boss is None:
        return None
    (x, y), side = boss
    if side:
        x += 42 if x < 390 else -42 if x > 910 else 0
        y += 18
    else:
        y += 68
    return nearest_cell(size, (x, y), side)


def cube_size(image):
    peak, base = image.max(axis=2), image.min(axis=2)
    glyphs = (peak > 123) & ((peak - base > 48) | (base > 180))
    scores = {}
    for size in (3, 4):
        centers = [(int(x), int(y)) for cell, (x, y) in surface_cells(size).items() if cell[3] == 3]
        scores[size] = np.mean([glyphs[y - 13:y + 14, x - 19:x + 20].mean() for x, y in centers])
    # shortcut: only reset views calibrated on 3×3 and 4×4 use projected cells.
    # With a new cube size, add its reset-view calibration before planning with it.
    if abs(scores[3] - scores[4]) >= 0.05 and max(scores.values()) >= 0.29:
        return max(scores, key=scores.get)
    return None
