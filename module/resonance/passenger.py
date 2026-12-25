"""Passenger recruitment on an already chosen Resonance trade leg."""

import json
from pathlib import Path
import time

import cv2
import numpy as np

from deploy.atomic import atomic_write
from module.base.button import Button
from module.base.timer import Timer
from module.base.utils import crop, save_image
from module.exception import GameStuckError
from module.log_retention import prune_diagnostics
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.fatigue import server_day_key
from module.resonance.map_nav import MAP_COORDS_05X
from module.resonance.page import page_main, page_resonance_passenger_hub
from module.resonance.passenger_state import passenger_path
from module.resonance.state_store import instance_state_path, save_section
from module.resonance.train_formation import FormationCargoBlocked, ResonanceTrainFormation
from module.resonance.trade_parse import parse_fraction_text


OFFSET = (6, 5)
MODES = {
    'channel': (assets.PASSENGER_CHANNEL, assets.PASSENGER_AD_DEST, assets.PASSENGER_AD_CHANNEL,
                assets.PASSENGER_POST_CHANNEL),
    'magazine': (assets.PASSENGER_MAGAZINE, assets.PASSENGER_AD_DEST, assets.PASSENGER_AD_MAGAZINE,
                 assets.PASSENGER_POST_MAGAZINE),
    'leaflet': (assets.PASSENGER_LEAFLET, assets.PASSENGER_LEAFLET_DEST, assets.PASSENGER_LEAFLET_PLACE, None),
}
AD_NUMBERS = Ocr([(692, 25, 752, 51), (1004, 25, 1070, 55), (1193, 20, 1257, 47)], lang='cnocr',
                 threshold=112, alphabet='0123456789/', name='Passenger ad allowance')
LEAFLET_NUMBERS = Ocr([(981, 19, 1064, 45), (1168, 16, 1253, 40), (218, 627, 294, 650)], lang='cnocr',
                      threshold=110, alphabet='0123456789/', name='Passenger leaflet stock')
OFFER_COSTS = Ocr([(1068, y, 1102, y + 23) for y in (147, 344, 541)], lang='cnocr',
                  letter=(24, 24, 24), threshold=105, alphabet='0123456789xX', name='Passenger ad costs')
LEAFLET_AMOUNT = Ocr((658, 342, 760, 373), lang='cnocr', threshold=110, alphabet='0123456789/',
                     name='Passenger leaflet dispatch')
PRINT_AMOUNT = Ocr((596, 350, 686, 381), lang='cnocr', threshold=110, alphabet='0123456789/',
                   name='Passenger leaflet print')
PRINT_COST = Ocr((565, 438, 645, 464), lang='cnocr', threshold=110, alphabet='0123456789',
                 name='Passenger print price')
STATIONS = tuple(MAP_COORDS_05X) + ('7号自由港',)
STATION_OCR = Ocr([], lang='cnocr', letter=(0, 0, 0), threshold=115,
                  alphabet=''.join(sorted(set(''.join(STATIONS)))), name='Passenger destinations')


def _digits(text):
    text = text.strip('xX')
    return int(text) if text.isascii() and text.isdecimal() else None


def choose_offer(costs, stock):
    """Choose the highest affordable offer, in screen order on ties."""
    if stock is None or any(cost is None or cost <= 0 for cost in costs):
        return None
    return max((index for index, cost in enumerate(costs) if cost <= stock),
               key=costs.__getitem__, default=None)


def station_label_areas(image):
    areas = []
    for left in (569, 913):
        rail = image[70:598, left + 10:left + 53].astype(np.int16)
        white = (rail.min(axis=2) >= 180).mean(axis=1) >= .85
        yellow = ((rail[:, :, 0] >= 180) & (rail[:, :, 1] >= 115) & (rail[:, :, 2] < 118)).mean(axis=1) >= .85
        boundaries = np.flatnonzero(np.diff(np.r_[False, white | yellow, False])).reshape(-1, 2)
        for top, bottom in boundaries:
            if 27 <= bottom - top <= 41 and bottom < len(white):
                areas.append((left + 96, 70 + int(top), left + 262, 70 + int(bottom)))
    return areas


def station_cards(image):
    """Read station labels in the two scrolling card columns."""
    areas = station_label_areas(image)
    if not areas:
        return {}
    crops = []
    for x1, y1, x2, y2 in areas:
        label = crop(image, (x1 - 10, y1 + 5, x2, y2 - 4))
        dark = np.flatnonzero((np.percentile(label, 70, axis=2) < 130).sum(axis=0) > 3)
        if len(dark) and dark[-1] - dark[0] > 18:
            label = label[:, dark[0] + 14:dark[-1] + 3]
        crops.append(cv2.resize(label, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
    visible = {}
    for label, area in zip(STATION_OCR.ocr(crops, direct_ocr=True), areas):
        candidates = [city for city in STATIONS if label == city or (
            len(label) >= 2 and len(city) == len(label) + 1
            and any(city[:i] + city[i + 1:] == label for i in range(len(city)))
        )]
        if len(candidates) == 1:
            city = '七号自由港' if candidates[0] == '7号自由港' else candidates[0]
            if city in visible:
                return {}
            visible[city] = area
    return visible


class ResonancePassenger(ResonanceTrainFormation):
    """Recruit passengers and use the caravan's cargo sale before changing cars."""

    def save_passenger(self, journal):
        name = self.config.config_name
        path = passenger_path(name)
        if path == instance_state_path(name):
            save_section(name, 'passenger', journal)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(str(path), json.dumps(journal, ensure_ascii=False))

    def _replace_passenger_formation(self, slot, before, after, sell_first, trade_state, in_editor=False):
        for attempt in range(2):
            if sell_first:
                if in_editor and not self.discard_formation_edit():
                    raise GameStuckError('Could not close formation edit before selling cargo')
                try:
                    can_edit = self._sell_formation_cargo(trade_state)
                except GameStuckError as exc:
                    logger.warning('编组变更前交易所卖货未完成: %s', exc)
                    can_edit = False
                if not can_edit:
                    self.config.task_delay(minute=10)
                    raise FormationCargoBlocked('Could not confirm cargo was within capacity after visiting the exchange')
                in_editor = False
            if not in_editor:
                self.ui_goto_main()
            try:
                if not self.stage_tail_carriages(slot, before, after) or not self.apply_formation_edit():
                    raise GameStuckError('Could not stage or apply the passenger carriage replacements')
            except FormationCargoBlocked:
                if not self.discard_formation_edit():
                    raise GameStuckError('Could not discard the blocked train formation edit')
                if attempt:
                    self.config.task_delay(minute=10)
                    raise
                in_editor = False
                sell_first = True
            else:
                return

    def mount_passenger_formation(self, journal, trade_state):
        totals = self.formation_overview()
        if totals is None:
            raise GameStuckError('Could not verify train capacity before passenger service')
        _, seats, cargo = totals
        if journal.get('formation'):
            if seats[1] > journal['formation']['seat_limit']:
                return cargo
            if not seats[0] and not journal.get('action'):
                self.restore_passenger_formation(journal, trade_state)
            else:
                raise GameStuckError('Passenger formation does not match the active checkpoint')
        if seats[0] or seats[1] != 64:
            logger.warning('客运需要空车且仅保留基础客厢，当前载客 %s', seats)
            self.ui_goto_main()
            return None
        self.ui_goto_main()
        snapshot = self.inspect_formation_tail()
        if snapshot is None:
            if self.appear(assets.TRAIN_FORMATION_APPLY, offset=OFFSET):
                self._save_passenger_diagnostic('garage', (0, 475, 1280, 710))
            if not self.discard_formation_edit():
                raise GameStuckError('Could not close train formation inspection')
            return None
        slot, before, garage = snapshot
        after = [name for name in garage if name.startswith('标准客厢')]
        if (slot < 5 or len(after) != 2 or any(name in garage for name in before)
                or len(set(before)) != 2 or any('货' not in name or '厢' not in name for name in before)):
            logger.warning('客运需车尾两节可区分名称的货厢，以及车库内两节标准客厢')
            if not self.discard_formation_edit():
                raise GameStuckError('Could not close train formation inspection')
            return None
        journal['formation'] = {'slot': slot, 'before': before, 'after': after, 'seat_limit': seats[1],
                                'cargo_limit': cargo[1]}
        self.save_passenger(journal)
        self._replace_passenger_formation(slot, before, after, cargo[0] > 0, trade_state, in_editor=True)
        totals = self.formation_overview()
        if totals is None or totals[1] != (0, 192) or totals[2][0] > totals[2][1]:
            raise GameStuckError('Passenger formation totals did not match the staged switch')
        return totals[2]

    def restore_passenger_formation(self, journal, trade_state):
        formation = journal.get('formation')
        if not formation:
            return
        totals = self.formation_overview()
        if totals is None or totals[1][0]:
            raise GameStuckError('Cannot restore freight while passengers may be aboard')
        seat_limit = formation['seat_limit']
        if totals[1][1] == seat_limit:
            self.ui_goto_main()
            tail = self.inspect_formation_tail(include_garage=False)
            if not self.discard_formation_edit():
                raise GameStuckError('Could not close freight formation inspection')
            if tail is None or tail[0] != formation['slot'] or sorted(tail[1]) != sorted(formation['before']):
                raise GameStuckError('Could not confirm the original freight cars were already installed')
        else:
            if totals[1][1] != 192:
                raise GameStuckError('Unknown formation during passenger recovery')
            current, capacity = totals[2]
            self._replace_passenger_formation(
                formation['slot'], formation['after'], formation['before'], current > capacity, trade_state,
            )
            totals = self.formation_overview()
        if totals is None or totals[1] != (0, seat_limit) or totals[2][0] > totals[2][1]:
            raise GameStuckError('Freight capacity was not confirmed after restoring formation')
        if formation.get('cargo_limit', totals[2][1]) != totals[2][1]:
            logger.info('货运编组已确认，当前载货上限 %s（原记录 %s）', totals[2][1], formation['cargo_limit'])
        journal.pop('formation')
        self.save_passenger(journal)
        self.ui_goto_main()

    def passenger_wait(self, check, timeout=12):
        for _ in self.loop(skip_first=False, timeout=timeout):
            self.device.stuck_record_clear()
            if self.appear(check, offset=OFFSET):
                return True
            self.ui_additional()
        return False

    def passenger_press(self, button, check, offset=OFFSET):
        if self.appear_then_click(button, offset=offset, interval=1):
            return self.passenger_wait(check)
        return False

    def passenger_mode(self, mode):
        self.ui_ensure(page_resonance_passenger_hub, skip_first_screenshot=False)
        entry, dest, _, _ = MODES[mode]
        for _ in self.loop(skip_first=False, timeout=8):
            self.device.stuck_record_clear()
            if self.appear(dest, offset=OFFSET):
                return dest
            if self.ui_additional():
                continue
            if self.appear(assets.PASSENGER_HUB, offset=OFFSET):
                self.appear_then_click(entry, offset=OFFSET, interval=3)
        if self.appear(assets.PASSENGER_HUB, offset=OFFSET):
            x1, y1, x2, y2 = entry.area
            self._save_passenger_diagnostic(mode, (x1 - 20, y1 - 20, x2 + 20, y2 + 20))
            return None
        raise GameStuckError('Passenger recruitment mode did not open: %s' % mode)

    def _save_passenger_diagnostic(self, kind, area):
        folder = Path(self.config.SCREEN_SHOT_SAVE_FOLDER) / ('resonance_passenger_' + kind)
        path = folder / ('%d.png' % (int(time.time() * 1000)))
        try:
            folder.mkdir(parents=True, exist_ok=True)
            save_image(crop(self.device.image, area), str(path))
            prune_diagnostics(folder, 'screenshot')
            logger.warning('客运判据未确认，已保存局部截图 %s', path)
        except OSError as exc:
            logger.warning('无法保存客运诊断图 %s: %s', path, exc)

    def passenger_select_destination(self, mode, target):
        check, offer = MODES[mode][1:3]
        for _ in range(9):
            stable = Timer(.65, count=1)
            previous = None
            for _ in self.loop(skip_first=False, timeout=8):
                self.device.stuck_record_clear()
                positions = station_label_areas(self.device.image)
                if (positions and previous is not None and len(previous) == len(positions)
                        and max(abs(a[1] - b[1]) for a, b in zip(positions, previous)) <= 3):
                    if stable.start().reached():
                        break
                else:
                    previous = positions
                    stable.clear()
            else:
                return False
            cards = station_cards(self.device.image)
            if target in cards:
                area = cards[target]
                self.device.click(Button(area, (), area, name='PASSENGER_DESTINATION'))  # alas-lint: allow - OCR matched exact destination in a card.
                for _ in self.loop(skip_first=False, timeout=3):
                    if self.appear(check, offset=OFFSET):
                        confirm = station_cards(self.device.image).get(target)
                        if confirm is not None:
                            x1, y1, _, y2 = confirm
                            r, g, b = self.device.image[(y1 + y2) // 2, x1 - 63]
                            if r > 175 and g > 110 and b < 115:
                                return self.passenger_press(assets.PASSENGER_DEST_NEXT, offer, offset=(25, 5))
                return False
            if self.appear(check, offset=OFFSET):
                self.device.swipe((1050, 552), (1050, 290), duration=(0.55, .65), name='PASSENGER_DESTINATIONS')
            else:
                return False
        return False

    def passenger_ad(self, mode, target, journal):
        if self.passenger_mode(mode) is None:
            if journal.get('action'):
                raise GameStuckError('Pending passenger advertisement cannot be verified')
            logger.warning('揽客大厅未能进入 %s，保留当前客运段', mode)
            return False
        attempts, stock, seats = AD_NUMBERS.ocr(self.device.image)
        attempts, stock, seats = parse_fraction_text(attempts), _digits(stock), parse_fraction_text(seats)
        if attempts not in ((0, 1), (1, 1)) or stock is None or seats is None or not 0 <= seats[0] <= seats[1]:
            raise GameStuckError('Passenger ad allowance, stock or seats unreadable')
        pending = journal.get('action')
        if pending and pending.get('kind') == mode:
            if seats[0] > pending['seats'] or (journal['day'] == server_day_key()
                                              and attempts[0] < pending['remaining']):
                journal.pop('action')
                journal['ad_done'] = True
                self.save_passenger(journal)
                return True
            if seats[0] or stock != pending['stock'] or journal['day'] != server_day_key():
                raise GameStuckError('Cannot reconcile passenger advertisement')
        if attempts[0] == 0 or seats[0] >= seats[1]:
            journal['ad_done'] = True
            self.save_passenger(journal)
            return True
        if not self.passenger_select_destination(mode, target):
            logger.warning('无法确认 %s 广告的目的地 %s，保留当前客运段', mode, target)
            return False
        button = MODES[mode][3]
        costs = None
        for _ in self.loop(skip_first=False, timeout=5):
            if self.appear(button, offset=(-6, -5, 6, 5)):
                parsed = [_digits(text) for text in OFFER_COSTS.ocr(self.device.image)]
                if all(cost is not None for cost in parsed):
                    costs = parsed
                    break
        if costs is None:
            raise GameStuckError('Passenger advertisement costs unreadable')
        row = choose_offer(costs, stock)
        if row is None:
            journal['ad_done'] = True
            journal.pop('action', None)
            self.save_passenger(journal)
            return True
        shift = row * 197
        offset = (-6, shift - 5, 6, shift + 5)
        available = self.appear(button, offset=offset)
        if not available:
            raise GameStuckError('Passenger advertisement button unavailable')
        journal['action'] = {'kind': mode, 'seats': seats[0], 'remaining': attempts[0], 'stock': stock}
        self.save_passenger(journal)
        if self.appear_then_click(button, offset=offset, interval=1):
            if self.passenger_wait(assets.PASSENGER_REPORT_LEAFLET, timeout=18):
                return True
        raise GameStuckError('Passenger advertisement was not confirmed')

    def passenger_leaflet_numbers(self):
        stock, seats, quota = LEAFLET_NUMBERS.ocr(self.device.image)
        values = parse_fraction_text(stock), parse_fraction_text(seats), _digits(quota)
        if any(value is None for value in values):
            raise GameStuckError('Passenger leaflet counters unreadable')
        return values

    def _wait_modal_settled(self, controls, timeout=5):
        """Wait until modal body controls settle after opening animation."""
        for _ in self.loop(skip_first=False, timeout=timeout):
            self.device.stuck_record_clear()
            if all(self.appear(control, offset=OFFSET) for control in controls):
                return True
        return False

    def _passenger_print_selection(self, previous=None):
        confirmed = None
        quantity, cost, currency = None, None, False
        for _ in self.loop(skip_first=False, timeout=3):
            self.device.stuck_record_clear()
            quantity = parse_fraction_text(PRINT_AMOUNT.ocr(self.device.image))
            cost = _digits(PRINT_COST.ocr(self.device.image))
            currency = self.appear(assets.PASSENGER_PRINT_CURRENCY, offset=OFFSET)
            if (quantity is not None and 0 < quantity[0] <= quantity[1]
                    and cost == 300 * quantity[0] and currency
                    and (previous is None or (quantity[1] == previous[1] and quantity[0] != previous[0]))):
                if confirmed == quantity:
                    return quantity
                confirmed = quantity
            else:
                confirmed = None
        logger.warning('加印传单选量未确认（前次数量 %s，当前数量 %s，价格 %s，铁盟币图标 %s）',
                       previous, quantity, cost, currency)
        self._save_passenger_diagnostic('print', (350, 345, 1010, 592))
        return None

    def _passenger_print_open(self):
        """Return True while the leaflet print modal is visible, even if swipe particles blur its title."""
        return self.appear(assets.PASSENGER_PRINT_QUANTITY, offset=OFFSET) or (
            self.appear(assets.PASSENGER_PRINT_SEND, offset=OFFSET)
            and self.appear(assets.PASSENGER_PRINT_CURRENCY, offset=OFFSET)
        )

    def _close_unconfirmed_print(self):
        if self.passenger_press(assets.PASSENGER_PRINT_CANCEL, assets.PASSENGER_LEAFLET_DEST):
            return True
        if self._passenger_print_open():
            area = assets.PASSENGER_PRINT_CANCEL.button
            self.device.click(Button(area, (), area, name='PASSENGER_PRINT_CANCEL'))  # alas-lint: allow - guarded by _passenger_print_open() right above
            return self.passenger_wait(assets.PASSENGER_LEAFLET_DEST)
        return False

    def passenger_print(self, amount, journal, stock, quota):
        if not (self.passenger_press(assets.PASSENGER_LEAFLET_PRINT, assets.PASSENGER_PRINT_QUANTITY)
                and self._wait_modal_settled((assets.PASSENGER_PRINT_MAX, assets.PASSENGER_PRINT_SEND))):
            raise GameStuckError('Passenger leaflet printing dialog unavailable')
        quantity = self._passenger_print_selection()
        if quantity is None:
            return False
        amount = min(amount, quantity[1])
        for _ in range(4):
            if quantity[0] == amount:
                break
            if amount == quantity[1]:
                selected = self.appear_then_click(assets.PASSENGER_PRINT_MAX, offset=OFFSET, interval=1)
                if not selected:
                    return False
            elif abs(amount - quantity[0]) <= 3 and self._passenger_print_open():
                x = 827 if amount > quantity[0] else 453
                area = (x - 3, 375, x + 3, 383)
                self.device.click(Button(area, (), area, name='PASSENGER_PRINT_STEP'))  # alas-lint: allow - guarded by _passenger_print_open() right above and verified by _passenger_print_selection()
            elif self._passenger_print_open():
                # The white thumb spans multiple rows, unlike the thin track.
                rail = self.device.image[382:400, 498:784]
                thumb = np.flatnonzero((rail.min(axis=2) >= 225).all(axis=0))
                if not (9 <= len(thumb) <= 15 and thumb[-1] - thumb[0] == len(thumb) - 1):
                    logger.warning('加印传单滑块无法识别（目标 %s，当前 %s）', amount, quantity)
                    return False
                start = 498 + round((int(thumb[0]) + int(thumb[-1])) / 2)
                x = 507 + round(267 * (amount - 1) / (quantity[1] - 1))
                self.device.swipe((start, 391), (x, 391), name='PASSENGER_PRINT_SLIDER', distance_check=False)
            else:
                return False
            quantity = self._passenger_print_selection(previous=quantity)
            if quantity is None:
                return False
        if quantity[0] != amount:
            logger.warning('加印传单未选到目标数量（目标 %s，当前 %s）', amount, quantity)
            return False
        journal['action'] = {'kind': 'print', 'stock': stock, 'quota': quota}
        self.save_passenger(journal)
        if self.appear_then_click(assets.PASSENGER_PRINT_SEND, offset=OFFSET, interval=1):
            if self.passenger_wait(assets.PASSENGER_LEAFLET_DEST, timeout=12):
                return True
        raise GameStuckError('Passenger leaflet print was not confirmed')

    def passenger_leaflets(self, target, journal):
        if self.passenger_mode('leaflet') is None:
            if journal.get('action'):
                raise GameStuckError('Pending passenger leaflet action cannot be verified')
            return True
        stock, seats, quota = self.passenger_leaflet_numbers()
        pending = journal.get('action')
        if pending and pending.get('kind') in ('print', 'leaflet'):
            if pending['kind'] == 'print':
                committed = quota < pending['quota'] and stock[0] > pending['stock']
                unchanged = quota == pending['quota'] and stock[0] == pending['stock']
            else:
                committed = seats[0] >= pending['seats'] and stock[0] < pending['stock']
                unchanged = seats[0] == pending['seats'] and stock[0] == pending['stock']
            if not committed and not unchanged:
                raise GameStuckError('Cannot reconcile passenger leaflet action')
            journal.pop('action')
            self.save_passenger(journal)
            if pending['kind'] == 'leaflet' and committed and seats[0] == pending['seats']:
                return True
        if seats[0] >= seats[1]:
            return True
        if stock[0] < 10 and quota and getattr(self.config, 'ResonanceTrade_PassengerReprint', True):
            amount = min(quota, stock[1] - stock[0], max(10 - stock[0], seats[1] - seats[0] - stock[0]))
            if amount > 0:
                if self.passenger_print(amount, journal, stock[0], quota):
                    return False
                if not self._close_unconfirmed_print():
                    raise GameStuckError('Could not close the unconfirmed leaflet print dialog')
                logger.warning('加印传单未完成，尝试使用现有库存 %s 张（载客 %s/%s）', stock[0], *seats)
        if not stock[0]:
            logger.warning('传单库存为空，保留当前乘客（载客 %s/%s，加印额度 %s）', *seats, quota)
            return True
        if not self.passenger_select_destination('leaflet', target):
            logger.warning('无法确认传单派发目的地 %s（载客 %s/%s，库存 %s）', target, *seats, stock[0])
            return True
        # The rightmost distribution site is the last option offered by the game.
        if self.appear(assets.PASSENGER_LEAFLET_PLACE, offset=OFFSET):
            white = (self.device.image[137:155].min(axis=2) >= 200).mean(axis=0) >= .9
            edges = np.flatnonzero(np.diff(np.r_[False, white, False])).reshape(-1, 2)
            sites = [(int(left), int(right)) for left, right in edges if right - left >= 85]
            if not sites:
                raise GameStuckError('No readable leaflet distribution sites')
            left, right = sites[-1]
            x = (left + right) // 2
            place = (x - 12, 257, x + 12, 330)
            self.device.click(Button(place, (), place, name='PASSENGER_LEAFLET_SITE'))
        if not self.passenger_wait(assets.PASSENGER_LEAFLET_NEXT, timeout=3):
            raise GameStuckError('Could not select a leaflet distribution site')
        if not self.passenger_press(assets.PASSENGER_LEAFLET_NEXT, assets.PASSENGER_LEAFLET_QUANTITY):
            raise GameStuckError('Could not open the leaflet distribution quantity')
        if stock[0] >= 10 and not self._wait_modal_settled((assets.PASSENGER_LEAFLET_MAX, assets.PASSENGER_LEAFLET_SEND)):
            raise GameStuckError('Could not verify the leaflet distribution controls')
        quantity = None
        max_clicked = False
        parsed = None
        for _ in self.loop(skip_first=False, timeout=5):
            self.device.stuck_record_clear()
            parsed = parse_fraction_text(LEAFLET_AMOUNT.ocr(self.device.image))
            if (parsed is not None and 0 < parsed[0] <= parsed[1] <= stock[0]
                    and parsed[0] in (parsed[1], parsed[1] - parsed[1] % 10)):
                if self.appear(assets.PASSENGER_LEAFLET_SEND, offset=OFFSET):
                    quantity = parsed
                    break
            if not max_clicked and parsed is not None and 0 <= parsed[0] <= parsed[1] <= stock[0]:
                max_clicked = self.appear_then_click(assets.PASSENGER_LEAFLET_MAX, offset=OFFSET, interval=1)
        if quantity is None:
            self._save_passenger_diagnostic('leaflet', (414, 328, 1030, 540))
            if stock[0] < 10:
                logger.warning('现有 %s 张传单没有可校验的派发数量（数量 %s，最多已点击 %s，载客 %s/%s）',
                               stock[0], parsed, max_clicked, *seats)
                return True
            raise GameStuckError('Could not verify selected leaflet quantity')
        journal['action'] = {'kind': 'leaflet', 'stock': stock[0], 'seats': seats[0]}
        self.save_passenger(journal)
        if self.appear_then_click(assets.PASSENGER_LEAFLET_SEND, offset=OFFSET, interval=1):
            if self.passenger_wait(assets.PASSENGER_REPORT_LEAFLET, timeout=18):
                return False
        raise GameStuckError('Passenger leaflet dispatch was not confirmed')

    def recruit_passengers(self, journal):
        mode = 'channel' if journal['leg'] == 0 else 'magazine'
        for _ in range(10):
            self.ui_ensure(page_main, skip_first_screenshot=False)
            if not journal.get('ad_done'):
                if not self.passenger_ad(mode, journal['target'], journal):
                    self.ui_goto_main()
                    return False
            elif self.passenger_leaflets(journal['target'], journal):
                self.ui_goto_main()
                return True
        logger.warning('本轮揽客操作次数达到上限，保留已上车乘客')
        if journal.get('action'):
            raise GameStuckError('Pending passenger action needs reconciliation')
        self.ui_goto_main()
        return False
