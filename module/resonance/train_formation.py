"""Read the train formation and its capacity before changing carriages."""

from module.base.button import Button
from module.base.timer import Timer
from module.base.utils import crop
from module.exception import TaskFailed
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.page import page_main, page_resonance_train_formation
from module.resonance.resonance_ui import ResonanceUI
from module.resonance.shop import normalize_name
from module.resonance.trade_parse import parse_fraction_text


OFFSET = (5, 5)
OVERVIEW_OCR = Ocr(
    [(1138, 194, 1262, 218), (1138, 328, 1262, 351), (1138, 361, 1262, 385)],
    lang='cnocr', letter=(247, 174, 39), threshold=126, alphabet='0123456789/', name='Train overview',
)
SLOT_OCR = Ocr(
    [], lang='cnocr', letter=(247, 174, 39), threshold=118, alphabet='0123456789', name='Train car numbers',
)
NAME_OCR = Ocr([], lang='cnocr', threshold=105, name='Train car names')
GARAGE_OCR = Ocr(
    (921, 499, 985, 519), lang='cnocr', threshold=120, alphabet='0123456789/', name='Train garage count',
)


def read_formation_overview(image):
    """Return power, passenger and cargo totals only from the open overview."""
    if not assets.TRAIN_FORMATION_STATS.match(image, offset=OFFSET):
        return None
    values = tuple(parse_fraction_text(text) for text in OVERVIEW_OCR.ocr(image))
    if len(values) != 3 or any(value is None or value[1] == 0 for value in values):
        return None
    # The game keeps existing freight when the formation has less cargo capacity.
    if any(current > capacity for current, capacity in values[:2]):
        return None
    return values


def read_formation_cars(image):
    """Return fully visible editing carriages keyed by slot, with their unload targets."""
    if not assets.TRAIN_FORMATION_APPLY.match(image, offset=OFFSET):
        return {}
    remove = assets.TRAIN_FORMATION_REMOVE
    x1, _, x2, _ = remove.area
    matches = {}
    for left in range(0, image.shape[1], 160):
        right = min(left + 218, image.shape[1])
        if not remove.match(image, offset=(left - x1, -5, right - x2, 5), similarity=0.90):
            continue
        area = tuple(remove.button)
        x = (area[0] + area[2]) // 2
        if 100 <= x <= image.shape[1] - 60:
            matches[x] = area
    remove.clear_offset()
    if not matches:
        return {}
    numbers = SLOT_OCR.ocr([crop(image, (x - 101, 207, x - 59, 234)) for x in matches], direct_ocr=True)
    names = NAME_OCR.ocr([crop(image, (x - 59, 207, x + 61, 236)) for x in matches], direct_ocr=True)
    cars = {}
    for number, name, area in zip(numbers, names, matches.values()):
        name = normalize_name(name)
        if len(number) != 2 or not number.isascii() or not number.isdecimal() or not name:
            continue
        slot = int(number)
        if not slot or slot in cars:
            return {}
        cars[slot] = (name, Button(area, (), area, name='TRAIN_FORMATION_REMOVE_%02d' % slot))
    return cars


GARAGE_VISIBLE = 7
GARAGE_PITCH = 167


def read_garage_capacity(image):
    if not assets.TRAIN_FORMATION_GARAGE_CAPACITY.match(image, offset=OFFSET):
        return None
    capacity = parse_fraction_text(GARAGE_OCR.ocr(image))
    if capacity is None or not 0 <= capacity[0] <= capacity[1] or not capacity[1]:
        return None
    return capacity


def read_formation_garage(image, count, right=False):
    """Read contiguous occupied slots. Empty garage slots have no info icon."""
    info = assets.TRAIN_FORMATION_GARAGE_INFO
    start = 0
    if right:
        # Empty slots scroll too. Anchor on the first complete card, not the last slot.
        if not info.match(image, offset=(35, -3, 125, 3)):
            return None
        start = info.button[0] - info.area[0]
        info.clear_offset()
    cards = []
    offsets = []
    for index in range(min(count, GARAGE_VISIBLE)):
        dx = start + index * GARAGE_PITCH
        if not info.match(image, offset=(dx - 6, -3, dx + 6, 3)):
            if right and cards:
                break
            return None
        dx = info.button[0] - info.area[0]
        info.clear_offset()
        offsets.append(dx)
        cards.append(crop(image, (17 + dx, 669, 113 + dx, 698)))
    if not cards:
        return []
    names = [normalize_name(text) for text in NAME_OCR.ocr(cards, direct_ocr=True)]
    if len(names) != len(cards) or not all(names):
        return None
    targets = []
    for index, (name, dx) in enumerate(zip(names, offsets)):
        area = (36 + dx, 581, 115 + dx, 644)
        targets.append((name, Button(area, (), area, name='TRAIN_FORMATION_GARAGE_%d' % index)))
    # At 1280x720 the eighth label fits even though the card is clipped. Never tap it here.
    if not right and count == GARAGE_VISIBLE + 1:
        x = 17 + offsets[-1] + GARAGE_PITCH
        if x + 96 <= image.shape[1]:
            edge = NAME_OCR.ocr([crop(image, (x, 669, x + 96, 698))], direct_ocr=True)
            if len(edge) == 1 and '厢' in edge[0]:
                targets.append((normalize_name(edge[0]), None))
    return targets


class FormationCargoBlocked(TaskFailed):
    """The formation cannot be changed with the current cargo."""


class ResonanceTrainFormation(ResonanceUI):
    """Inspect, stage and save or discard a train formation edit."""

    def formation_overview(self):
        self.ui_ensure(page_resonance_train_formation, skip_first_screenshot=False)
        clicked = False
        for _ in self.loop(skip_first=False, timeout=5):
            if self.ui_additional():
                continue
            totals = read_formation_overview(self.device.image)
            if totals is not None:
                return totals
            if not clicked and self.appear_then_click(assets.TRAIN_FORMATION_OVERVIEW, offset=OFFSET, interval=1):
                clicked = True
        return None

    def stage_tail_carriages(self, first_slot, before, after):
        """Stage two tail replacements in order. The caller owns apply or discard."""
        if first_slot < 5 or len(before) != 2 or len(after) != 2 or set(before) & set(after):
            return False
        if not self.open_formation_tail(target_slot=first_slot):
            return False

        initial = self._wait_formation_tail(first_slot, before)
        if initial is None:
            return False
        _, garage = initial
        garage_names = [name for name, _ in garage]
        if not all(garage_names.count(name) == after.count(name) for name in after):
            return False
        count = len(garage)
        # Removing the last car first lets each replacement use the game's append action.
        layouts = (
            (before, count, first_slot + 1),
            ((before[0],), count + 1, after[0]),
            ((before[0], after[0]), count, first_slot),
            ((after[0],), count + 1, after[1]),
        )
        for names, expected_count, action in layouts:
            target = action if isinstance(action, str) else None
            state = self._wait_formation_tail(first_slot, names, expected_count, target=target)
            if state is None:
                return False
            cars, garage = state
            if isinstance(action, int):
                button = cars[action][1]
            else:
                button = next((button for name, button in garage if name == action), None)
                if button is None:
                    return False
            if self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET):
                self.device.click(button)
            else:
                return False
        return self._wait_formation_tail(first_slot, after, count) is not None

    def _read_settled_cars(self, settle_time=0.65, timeout=3.5):
        """Wait until at least two visible formation slots settle on screen."""
        settle = Timer(settle_time, count=2)
        previous = ()
        for _ in self.loop(skip_first=False, timeout=timeout):
            if self.ui_additional():
                settle.clear()
                previous = ()
                continue
            cars = read_formation_cars(self.device.image)
            slots = tuple(sorted(cars))
            if len(slots) < 2 or slots != previous:
                previous = slots
                settle.clear()
                continue
            if settle.start().reached():
                return cars
        return {}

    def open_formation_tail(self, target_slot=None, max_swipes=6):
        """Open formation edit mode and scroll all the way to the train tail."""
        in_editor = False
        if getattr(self.device, 'image', None) is not None and self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET):
            in_editor = True
        else:
            self.ui_ensure(page_resonance_train_formation, skip_first_screenshot=False)
            for _ in self.loop(skip_first=False, timeout=6):
                if self.ui_additional():
                    continue
                if self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET):
                    in_editor = True
                    break
                self.appear_then_click(assets.TRAIN_FORMATION_EDIT, offset=OFFSET, interval=1)
        if not in_editor:
            return False

        cars = self._read_settled_cars(settle_time=0.35, timeout=2.5)
        if target_slot is not None and target_slot in cars and target_slot + 1 in cars:
            return True
        highest = max(cars, default=0)
        unchanged = 0
        for _ in range(max_swipes):
            if self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET):
                # A swallowed swipe can leave the same middle cars on screen. Retry on a different strip.
                y = 364 if unchanged else 383
                self.device.swipe((200, y), (1160, y), duration=(0.35, 0.45), name='TRAIN_FORMATION_TAIL')
            else:
                return False
            cars = self._read_settled_cars(settle_time=0.65, timeout=3.5)
            if not cars:
                unchanged = 0
                continue
            if target_slot is not None and target_slot in cars and target_slot + 1 in cars:
                return True
            current = max(cars)
            unchanged = unchanged + 1 if current == highest and current - 1 in cars else 0
            highest = max(highest, current)
            if target_slot is None and unchanged >= 2:
                # A clipped carriage on the left still has an unload icon even when its number is unreadable.
                x1, _, x2, _ = assets.TRAIN_FORMATION_REMOVE.area
                if self.appear(assets.TRAIN_FORMATION_REMOVE, offset=(-x1, -5, 300 - x2, 5), similarity=0.90):
                    continue
                if self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET):
                    return True
        return False

    def inspect_formation_tail(self, include_garage=True):
        """Return the two consecutive trailing cars and, if requested, the garage names."""
        if not self.open_formation_tail():
            return None
        state = self._wait_formation_tail(include_garage=include_garage)
        if state is None:
            logger.warning('客运未能确认车尾和车库清单，跳过本轮换装')
            return None
        cars, garage = state
        highest = max(cars)
        names = [cars[index][0] for index in (highest - 1, highest)]
        return highest - 1, names, [name for name, _ in garage] if include_garage else None

    def _wait_formation_tail(self, first_slot=None, names=None, count=None, target=None, include_garage=True):
        """Read the entire garage before a swap, then locate each replacement on a fresh frame."""
        expected = dict(enumerate(names, first_slot)) if names is not None else None
        first_page = None
        reset = False
        settle = Timer(0.35, count=2)
        for _ in self.loop(skip_first=False, timeout=8):
            self.device.stuck_record_clear()
            if self.ui_additional():
                settle.clear()
                continue
            if self.appear(assets.TRAIN_FORMATION_CARGO_BLOCKED, offset=OFFSET):
                raise FormationCargoBlocked('The game blocked carriage removal because of the loaded cargo')
            cars = read_formation_cars(self.device.image)
            if names is None and first_page is None:
                if not cars or max(cars) - 1 not in cars:
                    settle.clear()
                    continue
                first_slot = max(cars) - 1
                observed = {slot: cars[slot][0] for slot in (first_slot, first_slot + 1)}
                if observed != expected:
                    expected = observed
                    settle.clear()
            if {slot: name for slot, (name, _) in cars.items() if slot >= first_slot} != expected:
                settle.clear()
                continue
            if not settle.start().reached():
                continue
            if not include_garage:
                return cars, []
            capacity = read_garage_capacity(self.device.image)
            if capacity is None or (count is not None and capacity[0] != count):
                continue
            size, limit = capacity
            if count is None and size == limit:
                logger.warning('客运换装需要车库至少留 1 格空位，当前 %s/%s', size, limit)
                return None
            # Reserve space for the unloaded carriage within the two end views.
            if size + int(count is None) > 2 * GARAGE_VISIBLE:
                logger.warning('客运车库超出两屏可核对范围，当前 %s/%s', size, limit)
                return None
            if first_page is not None and capacity != first_page[0]:
                continue
            garage = read_formation_garage(self.device.image, size, right=first_page is not None)
            if garage is None:
                if size <= GARAGE_VISIBLE or first_page is not None or reset:
                    continue
                # Editing may have left the list scrolled away from its first card.
                reset = True
                start, end = (80, 613), (1200, 613)
            elif first_page is not None:
                # Compare positions, not sets of names: both passenger cars may have the same name.
                # A 12-slot garage with 8 cars shows slots 6..8 and four empty slots.
                offset = size - len(garage)
                if offset > GARAGE_VISIBLE or len(garage) not in (GARAGE_VISIBLE, GARAGE_VISIBLE - (limit - size)):
                    continue
                left = first_page[1]
                if left[offset:] != [name for name, _ in garage[:GARAGE_VISIBLE - offset]]:
                    continue
                if count is None:
                    # Inventory only. Never reuse off-screen buttons.
                    garage = [(name, None) for name in left[:offset]] + garage
                return cars, garage
            elif size <= GARAGE_VISIBLE or (target is None and (count is not None or len(garage) == size)):
                return cars, garage
            elif target and any(name == target and button is not None for name, button in garage):
                return cars, garage
            else:
                first_page = capacity, [name for name, _ in garage[:GARAGE_VISIBLE]]
                start, end = (1200, 613), (80, 613)
            if self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET):
                self.device.swipe(start, end, duration=(0.35, 0.45), name='TRAIN_FORMATION_GARAGE')
                settle.clear()
            else:
                return None
        return None

    def apply_formation_edit(self):
        """Save the staged edit and wait for the editor to close."""
        clicked = False
        for _ in self.loop(skip_first=False, timeout=8):
            self.device.stuck_record_clear()
            if self.ui_additional():
                continue
            if clicked and self.appear(assets.TRAIN_FORMATION_CARGO_BLOCKED, offset=OFFSET):
                raise FormationCargoBlocked('The game blocked applying the formation because of the loaded cargo')
            if clicked and self.appear(assets.TRAIN_FORMATION_EDIT, offset=OFFSET):
                return True
            if not clicked and self.appear_then_click(assets.TRAIN_FORMATION_APPLY, offset=OFFSET, interval=1):
                clicked = True
        return False

    def discard_formation_edit(self):
        """Leave the editor through the save prompt's Cancel button."""
        back_clicked = False
        cancel_clicked = False
        back_retry = Timer(1.5)
        for _ in self.loop(skip_first=False, timeout=8):
            if self.ui_page_appear(page_main, offset=OFFSET):
                self.ui_current = page_main
                return True
            # The save prompt's Cancel button must win over the generic blank-exit
            # handler: tapping the dark hint dismisses the prompt but leaves the
            # editor open, and the old one-shot OP_BACK guard then never retried.
            if not cancel_clicked and self.appear_then_click(assets.TRAIN_FORMATION_DISCARD, offset=OFFSET, interval=1):
                cancel_clicked = True
                continue
            if (not back_clicked and (self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET)
                                     or self.appear(assets.TRAIN_FORMATION_EDIT, offset=OFFSET))
                    and self.appear_then_click(assets.OP_BACK, offset=OFFSET, interval=1)):
                back_clicked = True
                back_retry.reset()
                continue
            if (back_clicked and not cancel_clicked and back_retry.reached()
                    and self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET)):
                back_clicked = False
                continue
            if self.ui_additional():
                continue
        return False
