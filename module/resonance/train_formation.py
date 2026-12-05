"""Read the train formation and its capacity before changing carriages."""

from module.base.button import Button
from module.base.timer import Timer
from module.base.utils import crop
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
    if any(value is None or not 0 <= value[0] <= value[1] or value[1] == 0 for value in values):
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


def read_formation_garage(image):
    """Return every garage card when the counter and visible cards agree."""
    if not assets.TRAIN_FORMATION_GARAGE_CAPACITY.match(image, offset=OFFSET):
        return None
    capacity = parse_fraction_text(GARAGE_OCR.ocr(image))
    if capacity is None or not 0 <= capacity[0] <= capacity[1]:
        return None
    count = capacity[0]
    # shortcut: verify one full row only, add horizontal paging for larger garages.
    if count > 7:
        return None
    info = assets.TRAIN_FORMATION_GARAGE_INFO
    cards = []
    for index in range(count):
        dx = index * 167
        matched = info.match(image, offset=(dx - 6, -3, dx + 6, 3))
        info.clear_offset()
        if not matched:
            return None
        cards.append(crop(image, (17 + dx, 669, 113 + dx, 698)))
    if not cards:
        return []
    names = [normalize_name(text) for text in NAME_OCR.ocr(cards, direct_ocr=True)]
    if not all(names):
        return None
    targets = []
    for index, name in enumerate(names):
        dx = index * 167
        area = (36 + dx, 581, 115 + dx, 644)
        targets.append((name, Button(area, (), area, name='TRAIN_FORMATION_GARAGE_%d' % index)))
    return targets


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
        if len(garage) >= 7 or not all(garage_names.count(name) == after.count(name) for name in after):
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
            state = self._wait_formation_tail(first_slot, names, expected_count)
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
        prev_highest = max(cars) if cars else 0
        for _ in range(max_swipes):
            if self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET):
                self.device.swipe((200, 383), (1160, 383), duration=(0.35, 0.45), name='TRAIN_FORMATION_TAIL')
            else:
                return False
            cars = self._read_settled_cars(settle_time=0.65, timeout=3.5)
            if not cars:
                continue
            if target_slot is not None and target_slot in cars and target_slot + 1 in cars:
                return True
            highest = max(cars)
            if highest <= prev_highest and highest > 0:
                return True if target_slot is None else (target_slot in cars and target_slot + 1 in cars)
            prev_highest = highest
        return (target_slot in cars and target_slot + 1 in cars) if target_slot is not None else bool(cars)

    def inspect_formation_tail(self):
        """Return two consecutive trailing cars and all visible garage names."""
        if not self.open_formation_tail():
            return None
        settle = Timer(0.35, count=2).start()
        for _ in self.loop(skip_first=False, timeout=6):
            if not settle.reached():
                continue
            cars = read_formation_cars(self.device.image)
            if len(cars) < 2:
                continue
            highest = max(cars)
            if highest - 1 not in cars:
                continue
            garage = read_formation_garage(self.device.image)
            if garage is not None:
                return highest - 1, [cars[index][0] for index in (highest - 1, highest)], [name for name, _ in garage]
        return None

    def _wait_formation_tail(self, first_slot, names, count=None):
        """Wait for the expected two slots and garage count to settle after an edit."""
        expected = dict(enumerate(names, first_slot))
        settle = Timer(0.35, count=2)
        for _ in self.loop(skip_first=False, timeout=5):
            if self.ui_additional():
                settle.clear()
                continue
            cars = read_formation_cars(self.device.image)
            if {slot: name for slot, (name, _) in cars.items() if slot >= first_slot} != expected:
                settle.clear()
                continue
            garage = read_formation_garage(self.device.image)
            if garage is None or (count is not None and len(garage) != count):
                settle.clear()
                continue
            if settle.start().reached():
                return cars, garage
        return None

    def apply_formation_edit(self):
        """Save the staged edit and wait for the editor to close."""
        clicked = False
        for _ in self.loop(skip_first=False, timeout=8):
            if self.ui_additional():
                continue
            if clicked and self.appear(assets.TRAIN_FORMATION_EDIT, offset=OFFSET):
                return True
            if not clicked and self.appear_then_click(assets.TRAIN_FORMATION_APPLY, offset=OFFSET, interval=1):
                clicked = True
        return False

    def discard_formation_edit(self):
        """Leave the editor through the save prompt's Cancel button."""
        back_clicked = False
        cancel_clicked = False
        for _ in self.loop(skip_first=False, timeout=8):
            if self.ui_page_appear(page_main, offset=OFFSET):
                self.ui_current = page_main
                return True
            if self.ui_additional():
                continue
            if not cancel_clicked and self.appear_then_click(assets.TRAIN_FORMATION_DISCARD, offset=OFFSET, interval=1):
                cancel_clicked = True
                continue
            if (not back_clicked and (self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET)
                                     or self.appear(assets.TRAIN_FORMATION_EDIT, offset=OFFSET))
                    and self.appear_then_click(assets.OP_BACK, offset=OFFSET, interval=1)):
                back_clicked = True
        return False
