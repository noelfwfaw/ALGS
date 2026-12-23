import os
import unittest
from unittest.mock import MagicMock

import numpy as np

from module.config.server import set_server

# Bind crosscore config/assets before importing any module.crosscore.* module.
set_server('crosscore')

from module.base.utils import crop, load_image  # noqa: E402
from module.crosscore.assets import (  # noqa: E402
    BASE_STAFF,
    E_5_1,
    ORDER_BUILD,
    ORDER_LACK,
    ORDER_NEXT,
)
from module.crosscore.base import (  # noqa: E402
    CARD_DELIVER,
    CARD_LACK,
    CARD_NEED,
    CRAFT_BACK,
    CRAFT_BLACKBOX,
    CRAFT_CONFIRM,
    CRAFT_FUSED,
    CRAFT_MAX_PER_BATCH,
    CRAFT_MIN,
    CRAFT_PIEZO,
    CRAFT_PLUS,
    CRAFT_RESULT,
    OCR_FUSED_HELD,
    OCR_PIEZO_HELD,
    ORDER_BUILD_CORE,
    ORDER_GRID,
    CrosscoreBase,
    parse_craft_stock,
)
from module.crosscore.utils import find_all, template_of  # noqa: E402

# Archived original attachment of the 2026-11-28 10:07 熔融石英 dialog:
# 38/40 red, 合成份数 1, the 确定 button greyed out. Only the optional real-image
# test below uses it; every other test works on synthetic frames.
REAL_INSUFFICIENT_SHOT = './screenshots/crosscore/craft_insufficient_20261128.png'
REAL_ORDER_LIBRARY_SHOT = './screenshots/crosscore/MuMu-20261128-190049-117.png'
REAL_MATERIAL_LIST_SHOT = './screenshots/crosscore/MuMu-20261128-194236-238.png'
REAL_FUSED_180_SHOT = './screenshots/crosscore/MuMu-20261128-223228-336.png'
REAL_INVENTORY_SHOT = './screenshots/crosscore/MuMu-20261128-231129-183.png'
REAL_STOCK_2064_SHOT = './screenshots/crosscore/craft_stock_2064_2163_20261203.png'


def _make_base():
    base = CrosscoreBase.__new__(CrosscoreBase)
    base.device = MagicMock()
    base.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    base.device.click = MagicMock()
    base.device.click_record_clear = MagicMock()
    base.device.multi_click = MagicMock()
    base.loop = MagicMock(side_effect=lambda timeout=10: iter(range(10)))
    base.appear = MagicMock(return_value=False)
    base.wait_until_appear = MagicMock(return_value=True)
    base.wait_until_disappear = MagicMock(return_value=True)
    base.wait_until_still = MagicMock(return_value=True)
    base.handle_item_popup = MagicMock(return_value=False)
    base.order_library_wait = MagicMock(return_value=True)
    base.config = MagicMock()
    base.config.CrosscoreBase_Exchange18Order = False
    return base


def _pressed_in(base, button):
    """Whether any device click landed inside `button`'s area."""
    x1, y1, x2, y2 = button.area
    for call in base.device.click.call_args_list:
        if not call[0]:
            continue
        area = getattr(call[0][0], 'area', None)
        if not area:
            continue
        cx = (area[0] + area[2]) / 2.0
        cy = (area[1] + area[3]) / 2.0
        if x1 <= cx <= x2 and y1 <= cy <= y2:
            return True
    return False


def _make_dialog_base(visible):
    """Dialog harness where only the buttons in `visible` are on screen."""
    base = _make_base()
    base.read_number = MagicMock(return_value=1)

    def fake_appear(button, offset=(0, 0), interval=0, **kwargs):
        return any(button is item for item in visible)

    base.appear = MagicMock(side_effect=fake_appear)
    return base


def _paint_rare_card_border(patch):
    """Recolour outer card background around ORDER_BUILD_CORE to golden 稀有."""
    cx1, cy1, cx2, cy2 = ORDER_BUILD_CORE
    out = patch.copy()
    h, w, _ = out.shape
    for y in range(h):
        t = y / max(1, h - 1)
        gold = np.array([235 - 65 * t, 210 - 60 * t, 110 - 30 * t], dtype=np.uint8)
        for x in range(w):
            if cx1 <= x < cx2 and cy1 <= y < cy2:
                continue
            out[y, x] = gold
    return out


def _library_with_rare_lacked():
    """ORDER_BUILD shot with a golden lacked card at (412,140) and ready at (1092,444)."""
    img = load_image('./assets/crosscore/crosscore/ORDER_BUILD.png')
    tpl = template_of(ORDER_BUILD)
    th, tw, _ = tpl.shape
    x_rare, y_rare = 412, 140
    img[y_rare:y_rare + th, x_rare:x_rare + tw] = _paint_rare_card_border(tpl)
    lack_tpl = template_of(ORDER_LACK)
    lh, lw, _ = lack_tpl.shape
    lx1, ly1, _, _ = CrosscoreBase.card_area(CARD_LACK, x_rare, y_rare)
    img[ly1 + 10:ly1 + 10 + lh, lx1 + 10:lx1 + 10 + lw] = lack_tpl
    return img


class TestStaffEntry(unittest.TestCase):
    def test_retry_after_popup_and_require_consecutive_presets(self):
        base = _make_base()
        frames = ['popup', 'base', 'base', 'preset', 'loading', 'partial', 'preset', 'preset']

        def replay(**kwargs):
            for frame in frames:
                base.device.image = frame
                yield frame

        base.loop.side_effect = replay
        base.appear.side_effect = lambda button, **kw: (
            button is E_5_1 and base.device.image == 'popup'
            or button is BASE_STAFF and base.device.image in ('popup', 'base', 'preset'))
        rows = {'partial': [(986, 172), (986, 322)], 'preset': [(986, 172), (986, 311), (986, 450)]}
        base.staff_presets = MagicMock(side_effect=lambda: rows.get(base.device.image, []))
        self.assertTrue(base.staff_enter())
        base.handle_item_popup.assert_called_once()
        self.assertEqual(base.staff_presets.call_count, 7)
        self.assertEqual([c[0][0] for c in base.device.click.call_args_list], [BASE_STAFF] * 2)

    def test_staff_entry_caps_swallowed_taps(self):
        base = _make_base()
        base.loop.side_effect = lambda **kw: iter(range(10))
        base.appear.side_effect = lambda button, **kw: button is BASE_STAFF
        self.assertFalse(base.staff_enter())
        self.assertEqual(base.device.click.call_count, 3)

    def test_base_claim_waits_for_delayed_item_popup_confirm_before_next_bubble(self):
        from module.crosscore.assets import BASE_CLAIM

        base = _make_base()
        # Two bubbles: first claim's E_5_2 arrives on the 2nd poll frame.
        popup_open = [False]
        bubbles = [2]

        def fake_appear(button, **kw):
            if button is E_5_1:
                return popup_open[0]
            if button is BASE_CLAIM:
                return (not popup_open[0]) and bubbles[0] > 0
            if button is BASE_STAFF:
                return not popup_open[0]
            return False

        def fake_click(button):
            if button is BASE_CLAIM:
                bubbles[0] -= 1
                popup_open[0] = True

        item_results = iter([False, True, True])

        def fake_item_popup():
            res = next(item_results, False)
            if res:
                popup_open[0] = False
            return res

        base.appear.side_effect = fake_appear
        base.device.click.side_effect = fake_click
        base.handle_item_popup.side_effect = fake_item_popup

        base.base_claim()
        self.assertEqual([c[0][0] for c in base.device.click.call_args_list], [BASE_CLAIM, BASE_CLAIM])


class TestCrosscoreBaseOrders(unittest.TestCase):
    def test_order_build_points_matches_yellow_rare_card(self):
        base = _make_base()
        img = load_image('./assets/crosscore/crosscore/ORDER_BUILD.png')

        # Place a golden-yellow 稀有构建订单 card in the top-left slot while
        # keeping the original grey 构建订单 card in the bottom-right slot.
        tpl = template_of(ORDER_BUILD)
        th, tw, _ = tpl.shape
        x, y = 412, 140
        img[y:y + th, x:x + tw] = _paint_rare_card_border(tpl)
        base.device.image = img

        # Full-frame template misses the golden card because of its padding.
        full_points = find_all(img, tpl, ORDER_GRID, similarity=0.86)
        self.assertEqual(full_points, [(1092, 444)])

        # Core pass-ticket matching finds both yellow rare and regular cards.
        core_points = base.order_build_points()
        self.assertEqual(core_points, [(412, 140), (1092, 444)])

        # Smoke check on ORDER_SOLD.png: non-build cards must not false-match.
        base.device.image = load_image('./assets/crosscore/crosscore/ORDER_SOLD.png')
        self.assertLessEqual(len(base.order_build_points()), 1)

    def test_order_build_points_matches_real_library(self):
        if not os.path.exists(REAL_ORDER_LIBRARY_SHOT):
            self.skipTest(f'{REAL_ORDER_LIBRARY_SHOT} not archived')

        base = _make_base()
        base.device.image = load_image(REAL_ORDER_LIBRARY_SHOT)
        self.assertEqual(base.order_build_points(), [(865, 140)])

    def test_order_library_wait_waits_for_cards_to_stop_moving(self):
        base = _make_base()
        base.loop = MagicMock(side_effect=lambda timeout=12: iter([None]))
        base.appear = MagicMock(side_effect=[False, True])

        self.assertTrue(CrosscoreBase.order_library_wait(base))
        base.wait_until_still.assert_called_once_with(area=ORDER_GRID, timeout=3)

    def test_order_friends_crafts_more_than_two_lacked_orders(self):
        base = _make_base()
        base.friend_list_enter = MagicMock(return_value=True)
        # 3 friends then back to own library (ORDER_NEXT disappears on 4th scan).
        friend_idx = {'i': 0}

        def fake_scan(can_craft=True):
            # Friend libraries 0, 1, 2 each need 1 craft before returning 'empty'.
            if not getattr(base, '_crafted_here', False):
                base._crafted_here = True
                return 'lacked'
            base._crafted_here = False
            return 'empty'

        def fake_craft_missing():
            return 'ok'

        def fake_appear(btn, offset=(0, 0), interval=0):
            if btn is ORDER_NEXT:
                friend_idx['i'] += 1
                return friend_idx['i'] <= 3
            return False

        base._crafted_here = False
        base.order_scan = MagicMock(side_effect=fake_scan)
        base.craft_missing = MagicMock(side_effect=fake_craft_missing)
        base.appear = MagicMock(side_effect=fake_appear)

        base.order_friends(crafts=16, can_craft=True)
        self.assertEqual(base.craft_missing.call_count, 3)

    def test_order_friends_short_craft_disables_further_crafting(self):
        base = _make_base()
        base.friend_list_enter = MagicMock(return_value=True)

        # Friend 1 runs craft_missing -> 'short'; Friend 2 still scans with
        # can_craft=False so ready cards there can still be delivered without
        # retrying crafting or aborting the friend walk.
        seen_can_craft = []
        friend_idx = {'i': 0}

        def fake_scan(can_craft=True):
            seen_can_craft.append(can_craft)
            if len(seen_can_craft) == 1:
                return 'lacked'
            return 'empty'

        def fake_appear(btn, offset=(0, 0), interval=0):
            if btn is ORDER_NEXT:
                friend_idx['i'] += 1
                return friend_idx['i'] <= 2
            return False

        base.order_scan = MagicMock(side_effect=fake_scan)
        base.craft_missing = MagicMock(return_value='short')
        base.appear = MagicMock(side_effect=fake_appear)

        base.order_friends(crafts=16, can_craft=True)
        # Scans: friend 1 (True -> short), friend 1 rescan (False), friend 2 (False), own (False).
        self.assertEqual(seen_can_craft, [True, False, False, False])
        self.assertEqual(base.craft_missing.call_count, 1)

    def test_order_friends_retries_when_only_blackbox_output_is_short(self):
        base = _make_base()
        base.friend_list_enter = MagicMock(return_value=True)
        seen_can_craft = []

        def fake_scan(can_craft=True):
            seen_can_craft.append(can_craft)
            return 'lacked' if len(seen_can_craft) == 1 else 'empty'

        base.order_scan = MagicMock(side_effect=fake_scan)
        base.craft_missing = MagicMock(return_value='retry')
        base.appear = MagicMock(return_value=False)

        base.order_friends(crafts=16, can_craft=True)

        self.assertEqual(seen_can_craft, [True, True],
                         'an output shortfall must not disable the next craft attempt')
        self.assertEqual(base.craft_missing.call_count, 1)

    def test_craft_missing_returns_retry_when_blackbox_output_stays_low(self):
        base = _make_base()
        base.pending_need = 6
        base.read_number = MagicMock(side_effect=[0, 2])
        # Multi-frame stock reads return the same explicit 0 every frame.
        base.read_short_number = MagicMock(return_value=0)
        base.craft_item = MagicMock(return_value=True)
        base.craft_back = MagicMock(return_value=True)

        self.assertEqual(base.craft_missing(), 'retry')

        # craft_back failure must escalate to 'abort'.
        base.read_number = MagicMock(side_effect=[0])
        base.read_short_number = MagicMock(return_value=0)
        base.craft_back = MagicMock(return_value=False)
        self.assertEqual(base.craft_missing(), 'abort')

    def test_order_scan_skips_18_blackbox_orders_when_disabled(self):
        base = _make_base()
        base.config.CrosscoreBase_Exchange18Order = False
        base.order_confirm = MagicMock(return_value=True)
        base.device.image = _library_with_rare_lacked()

        def read_number(area, letter, threshold, name):
            # Golden rare card at (412,140) needs 18, normal card at (1092,444) 10.
            return 18 if area[0] == 412 + CARD_NEED[0] else 10

        base.read_number = MagicMock(side_effect=read_number)

        self.assertEqual(base.order_scan(can_craft=True), 'empty')
        base.device.click.assert_called_once()
        clicked_btn = base.device.click.call_args[0][0]
        self.assertEqual(clicked_btn.area, base.card_area(CARD_DELIVER, 1092, 444))
        base.order_confirm.assert_called_once()
        self.assertFalse(hasattr(base, 'pending_need'),
                         'the skipped 18-box order must not request crafting')

    def test_order_scan_skips_ready_18_blackbox_order_when_disabled(self):
        base = _make_base()
        base.config.CrosscoreBase_Exchange18Order = False
        base.order_confirm = MagicMock(return_value=True)
        base.device.image = _library_with_rare_lacked()
        base.read_number = MagicMock(return_value=18)

        self.assertEqual(base.order_scan(can_craft=True), 'empty')
        base.device.click.assert_not_called()
        base.order_confirm.assert_not_called()

    def test_order_scan_allows_18_blackbox_orders_when_enabled(self):
        base = _make_base()
        base.config.CrosscoreBase_Exchange18Order = True
        base.order_confirm = MagicMock(return_value=True)
        base.device.image = _library_with_rare_lacked()

        def read_number(area, letter, threshold, name):
            return 18 if area[0] == 412 + CARD_NEED[0] else 10

        base.read_number = MagicMock(side_effect=read_number)

        self.assertEqual(base.order_scan(can_craft=True), 'lacked')
        self.assertEqual(base.pending_need, 18)
        base.order_confirm.assert_called_once()

    def test_order_scan_delivers_ready_card_before_lacked_card(self):
        base = _make_base()
        base.order_confirm = MagicMock(return_value=True)
        base.read_number = MagicMock(return_value=6)

        img = load_image('./assets/crosscore/crosscore/ORDER_BUILD.png')
        tpl = template_of(ORDER_BUILD)
        th, tw, _ = tpl.shape
        # Put a golden 稀有 构建订单 at top-left (412, 140) and mark it 资源暂缺.
        x_rare, y_rare = 412, 140
        img[y_rare:y_rare + th, x_rare:x_rare + tw] = _paint_rare_card_border(tpl)
        lack_tpl = template_of(ORDER_LACK)
        lh, lw, _ = lack_tpl.shape
        lx1, ly1, _, _ = base.card_area(CARD_LACK, x_rare, y_rare)
        img[ly1 + 10:ly1 + 10 + lh, lx1 + 10:lx1 + 10 + lw] = lack_tpl

        # Put a second, deliverable grey 构建订单 at (752, 444) by copying (1092, 444)
        # or simply leaving (1092, 444) from ORDER_BUILD.png as the ready card.
        base.device.image = img

        # On scan with can_craft=True, ready card at (1092, 444) is delivered
        # first; once delivered, the second iteration hits lacked card (412, 140).
        self.assertEqual(base.order_scan(can_craft=True), 'lacked')
        base.device.click.assert_called_once()
        clicked_btn = base.device.click.call_args[0][0]
        self.assertEqual(clicked_btn.area, base.card_area(CARD_DELIVER, 1092, 444))
        self.assertEqual(base.pending_need, 6)

        # With can_craft=False, the ready card is delivered and lacked is skipped.
        base.device.click.reset_mock()
        self.assertEqual(base.order_scan(can_craft=False), 'empty')
        base.device.click.assert_called_once()


class TestCrosscoreCraftStock(unittest.TestCase):
    """craft_item() must be driven by the real stock, never by the dialog OCR.

    Live 2026-11-28 10:06-10:07: the stock read back 99 -> 1984 after two 99
    batches of 熔融石英 (target 720), the loop believed the 1984 and stopped,
    then asked 18 黑匣 and only got 4 while the dialog kept reporting 1.
    """

    def test_ocr_jump_to_1984_does_not_end_crafting(self):
        base = _make_base()
        stock = {'value': 0}
        reads = {'count': 0}
        batches = []

        def read_short(area, name):
            reads['count'] += 1
            if reads['count'] == 3:
                # The live jump: the third read (after 99 and 198) came back 1984.
                return 1984
            return stock['value']

        def craft_once(entry, count):
            batches.append(count)
            stock['value'] += count
            return count

        base.read_short_number = MagicMock(side_effect=read_short)
        base._craft_item_once = MagicMock(side_effect=craft_once)

        ok = base.craft_item(CRAFT_FUSED, 720,
                             stock=(OCR_FUSED_HELD, 'FUSED', 720, 0))

        self.assertTrue(ok, 'crafting must reach the 720 target on the real stock')
        self.assertTrue(all(c <= CRAFT_MAX_PER_BATCH for c in batches),
                        f'every batch must stay <= 99, got {batches}')
        self.assertGreater(len(batches), 2,
                           'the bogus 1984 readback must not end the batches')
        # 假达标 must not skip the remaining gap; 防过量 must not overshoot it.
        self.assertEqual(sum(batches), 720, f'batches {batches} must add up to the gap')

    def test_clean_stock_gap_is_split_into_99_batches(self):
        base = _make_base()
        stock = {'value': 0}
        batches = []

        def craft_once(entry, count):
            batches.append(count)
            stock['value'] += count
            return count

        base.read_short_number = MagicMock(side_effect=lambda area, name: stock['value'])
        base._craft_item_once = MagicMock(side_effect=craft_once)

        # 10 黑匣 x 40 压电 = 400, i.e. 99/99/99/99/4.
        ok = base.craft_item(CRAFT_FUSED, 400,
                             stock=(OCR_FUSED_HELD, 'FUSED', 400, 0))

        self.assertTrue(ok)
        self.assertTrue(all(c <= CRAFT_MAX_PER_BATCH for c in batches), batches)
        self.assertEqual(sum(batches), 400, batches)

    def test_zero_readback_does_not_inflate_the_gap(self):
        base = _make_base()
        batches = []
        base.read_short_number = MagicMock(return_value=0)
        base._craft_item_once = MagicMock(
            side_effect=lambda entry, count: batches.append(count) or count)

        # Baseline stock was 99, a 0 read is an OCR failure, not a 720 gap.
        ok = base.craft_item(CRAFT_FUSED, 720,
                             stock=(OCR_FUSED_HELD, 'FUSED', 720, 99))

        self.assertFalse(ok, 'a 0 readback must not be reported as progress')
        self.assertEqual(batches, [], 'a 0 readback must not trigger more batches')

    def test_single_frame_zero_on_material_page_uses_stable_gap(self):
        base = _make_base()
        base.pending_need = 1
        # Black box counts: 0 before crafting, 1 after (the order is filled).
        blackbox = {'reads': 0}

        def read_blackbox(*args, **kwargs):
            blackbox['reads'] += 1
            return 0 if blackbox['reads'] == 1 else 1

        base.read_number = MagicMock(side_effect=read_blackbox)

        # The 制作素材 page is still fading in: the very first read is a single
        # 0 frame, then two real frames show 30 held of the 40 needed.
        fused = {'reads': 0}

        def read_short(area, name, *args, **kwargs):
            if name == 'PIEZO':
                return 40
            fused['reads'] += 1
            return 0 if fused['reads'] == 1 else 30

        base.read_short_number = MagicMock(side_effect=read_short)
        calls = []
        base.craft_item = MagicMock(
            side_effect=lambda entry, count, stock=None, **kwargs:
            calls.append((entry, count, stock)) or True)
        base.craft_back = MagicMock(return_value=True)

        self.assertEqual(base.craft_missing(), 'ok')

        fused_calls = [call for call in calls if call[0] is CRAFT_FUSED]
        self.assertEqual(len(fused_calls), 1, calls)
        _, count, stock = fused_calls[0]
        # 30 really held of 40: the initial gap is 10, never the 40 a lone
        # 0 frame would imply.
        self.assertEqual(count, 10, f'{count} would overshoot the stable gap')
        self.assertEqual(stock, (OCR_FUSED_HELD, 'FUSED', 40, 30))

    def test_stale_zero_after_successful_batch_is_not_trusted(self):
        base = _make_base()
        batches = []
        # Stock read as 0 before the first batch (really empty) and still 0
        # afterwards because the 制作素材 page has not refreshed yet.
        base.read_short_number = MagicMock(return_value=0)
        base._craft_item_once = MagicMock(
            side_effect=lambda entry, count: batches.append(count) or count)

        ok = base.craft_item(CRAFT_FUSED, 400,
                             stock=(OCR_FUSED_HELD, 'FUSED', 400, 0))

        self.assertFalse(ok, 'a stale 0 readback must not be trusted as progress')
        self.assertEqual(batches, [99],
                         f'the stale 0 must not drive another batch, got {batches}')

    def test_hundreds_digit_overread_is_corrected_against_batch_bound(self):
        base = _make_base()
        base.read_short_number = MagicMock(return_value=670)

        held = base.read_craft_stock(OCR_FUSED_HELD, 'FUSED', baseline=471,
                                     min_gain=1, max_gain=99)

        self.assertEqual(held, 570, '471 + 99 read as 670 must be corrected, not rejected')

    def test_intermediate_hundreds_overread_does_not_stop_crafting(self):
        base = _make_base()
        stock = {'value': 75, 'slip': False}
        batches = []

        def craft_once(entry, count):
            batches.append(count)
            stock['value'] += count
            stock['slip'] = True
            return count

        def read_stock(area, name):
            return stock['value'] + (100 if stock['slip'] else 0)

        base.read_short_number = MagicMock(side_effect=read_stock)
        base._craft_item_once = MagicMock(side_effect=craft_once)

        ok = base.craft_item(CRAFT_FUSED, 720,
                             stock=(OCR_FUSED_HELD, 'FUSED', 720, 75))

        self.assertTrue(ok, 'a stable +100 OCR slip must not abort an intermediate batch')
        self.assertEqual(batches, [99, 99, 99, 99, 99, 99, 51])

    def test_stock_window_failure_retries_ocr_before_stopping(self):
        base = _make_base()
        batches = []
        # Initial 68, first post-batch round misreads 677, second round recovers
        # the real 167 after a 99-piece batch.
        base.read_short_number = MagicMock(
            side_effect=[68] * 3 + [677] * 3 + [167] * 3 + [200] * 3)
        base._craft_item_once = MagicMock(
            side_effect=lambda entry, count: batches.append(count) or count)

        ok = base.craft_item(CRAFT_PIEZO, 200,
                             stock=(OCR_PIEZO_HELD, 'PIEZO', 200, 68))

        self.assertTrue(ok, 'a failed gain window must be retried before giving up')
        self.assertEqual(batches, [99, 33])
        self.assertEqual(base.read_short_number.call_count, 12)

    def test_stock_window_failure_stops_after_bounded_retries(self):
        base = _make_base()
        base.read_short_number = MagicMock(return_value=677)
        base._craft_item_once = MagicMock(return_value=99)

        ok = base.craft_item(CRAFT_PIEZO, 720,
                             stock=(OCR_PIEZO_HELD, 'PIEZO', 720, 677))

        self.assertFalse(ok, 'persistent OCR failure must remain bounded')
        self.assertEqual(base.read_short_number.call_count, 15,
                         'baseline + three retries + one unconstrained recovery read')

    def test_stable_stock_outside_window_replaces_bad_baseline(self):
        base = _make_base()
        batches = []
        # Live 23:07: the baseline read 49/68 was wrong; stable stock was 677.
        base.read_short_number = MagicMock(
            side_effect=[49] * 3 + [677] * 9 + [677] * 3 + [720] * 3)
        base._craft_item_once = MagicMock(
            side_effect=lambda entry, count: batches.append(count) or count)

        ok = base.craft_item(CRAFT_PIEZO, 720,
                             stock=(OCR_PIEZO_HELD, 'PIEZO', 720, 49))

        self.assertTrue(ok, 'stable real stock must replace the wrong 49 baseline')
        self.assertEqual(batches, [99, 43])
        self.assertEqual(base.read_short_number.call_count, 18)

    def test_low_stock_is_not_inflated_into_a_false_finish(self):
        base = _make_base()
        batches = []
        # Live inventory screenshot: baseline 670 was wrong, real stock was 620.
        base.read_short_number = MagicMock(
            side_effect=[670] * 3 + [620] * 9 + [620] * 3
            + [670] * 3 + [720] * 3)
        base._craft_item_once = MagicMock(
            side_effect=lambda entry, count: batches.append(count) or count)

        ok = base.craft_item(CRAFT_FUSED, 720,
                             stock=(OCR_FUSED_HELD, 'FUSED', 720, 670))

        self.assertTrue(ok, '620 must remain 620 instead of being inflated to 720')
        self.assertEqual(batches, [50, 50, 50])

    def test_final_batch_uses_unbounded_stock_when_gain_readback_is_unreliable(self):
        base = _make_base()
        batches = []
        # 61 before, 19 crafted, then an unclassifiable 130 overread. The final
        # real stock is enough, so a fresh unconstrained read may finish safely.
        base.read_short_number = MagicMock(side_effect=[61] * 3 + [130] * 9 + [130] * 3)
        base._craft_item_once = MagicMock(
            side_effect=lambda entry, count: batches.append(count) or count)

        ok = base.craft_item(CRAFT_FUSED, 80,
                             stock=(OCR_FUSED_HELD, 'FUSED', 80, 61))

        self.assertTrue(ok, 'a confirmed final batch must not be vetoed by the gain window')
        self.assertEqual(batches, [19])
        self.assertEqual(base.read_short_number.call_count, 15,
                         'retries plus a fresh unconstrained recovery read')

    def test_unreliable_readback_after_partial_batch_is_not_success(self):
        base = _make_base()
        batches = []
        base.read_short_number = MagicMock(side_effect=[0] * 3 + [180] * 9 + [180] * 3)
        base._craft_item_once = MagicMock(
            side_effect=lambda entry, count: batches.append(count) or 4)

        ok = base.craft_item(CRAFT_FUSED, 18,
                             stock=(OCR_FUSED_HELD, 'FUSED', 18, 0))

        self.assertFalse(ok, 'a partial batch cannot use the final-batch fallback')
        self.assertEqual(batches, [18])
        self.assertEqual(base.read_short_number.call_count, 15,
                         'retries and recovery must still reject a partial batch')

    def test_unbounded_jump_after_final_batch_is_not_success(self):
        base = _make_base()
        base.read_short_number = MagicMock(side_effect=[0] * 3 + [1984] * 12)
        base._craft_item_once = MagicMock(return_value=99)

        ok = base.craft_item(CRAFT_FUSED, 99,
                             stock=(OCR_FUSED_HELD, 'FUSED', 99, 0))

        self.assertFalse(ok, 'the recovery read must still reject a 1984 jump')
        self.assertEqual(base.read_short_number.call_count, 15)

    def test_partial_batch_is_not_counted_as_full_success(self):
        base = _make_base()
        stock = {'value': 0}
        batches = []

        def craft_once(entry, count):
            batches.append(count)
            # Only 4 pieces of material were really available for the 18 asked.
            made = min(count, max(0, 4 - stock['value']))
            stock['value'] += made
            return made

        base._craft_item_once = MagicMock(side_effect=craft_once)

        # No stock tuple: the batch readback is the only progress signal.
        ok = base.craft_item(CRAFT_BLACKBOX, 18)

        self.assertFalse(ok, f'4/18 made must not be reported as success, batches {batches}')
        self.assertEqual(batches[0], 18)
        self.assertTrue(batches[1:] == [] or batches[1] == 14,
                        f'the remaining gap should be 14, batches {batches}')
        self.assertTrue(all(c <= CRAFT_MAX_PER_BATCH for c in batches), batches)


class TestCrosscoreCraftMissingOrder(unittest.TestCase):
    """Black boxes may only be crafted after both raw materials succeeded."""

    def _run(self, failing=()):
        base = _make_base()
        base.pending_need = 1
        # 0 black boxes held, 1 after a successful craft.
        base.read_number = MagicMock(side_effect=[0, 1])
        # Both raw stocks read 0 of the 40 needed, so both are crafted first.
        base.read_short_number = MagicMock(return_value=0)
        calls = []

        def fake_craft_item(entry, count, stock=None, **kwargs):
            calls.append(entry)
            return entry not in failing

        base.craft_item = MagicMock(side_effect=fake_craft_item)
        base.craft_back = MagicMock(return_value=True)
        return base, calls

    def test_crafts_piezo_then_fused_then_blackbox(self):
        base, calls = self._run()

        self.assertEqual(base.craft_missing(), 'ok')
        self.assertEqual(calls, [CRAFT_PIEZO, CRAFT_FUSED, CRAFT_BLACKBOX])
        base.craft_back.assert_called_once()

    def test_piezo_short_skips_blackbox_and_returns_short(self):
        base, calls = self._run(failing={CRAFT_PIEZO})

        self.assertEqual(base.craft_missing(), 'short')
        self.assertEqual(calls, [CRAFT_PIEZO, CRAFT_FUSED],
                         'a failed raw material must not spend black box stock')
        base.craft_back.assert_called_once()

    def test_fused_short_skips_blackbox_and_returns_short(self):
        base, calls = self._run(failing={CRAFT_FUSED})

        self.assertEqual(base.craft_missing(), 'short')
        self.assertEqual(calls, [CRAFT_PIEZO, CRAFT_FUSED],
                         'a failed raw material must not spend black box stock')
        base.craft_back.assert_called_once()

    def test_fused_hundreds_digit_readback_still_crafts_blackbox(self):
        base = _make_base()
        base.pending_need = 18
        base.read_number = MagicMock(side_effect=[16, 18])
        # Piezo is already enough. Fused reads 61, crafts 19, then reads 180.
        base.read_short_number = MagicMock(
            side_effect=[484] * 3 + [61] * 3 + [61] * 3 + [180] * 3 + [180] * 3)
        batches = []
        base._craft_item_once = MagicMock(
            side_effect=lambda entry, count: batches.append(count) or count)
        real_craft_item = base.craft_item
        calls = []

        def craft(entry, count, stock=None, **kwargs):
            calls.append(entry)
            if entry is CRAFT_FUSED:
                return real_craft_item(entry, count, stock=stock)
            return True

        base.craft_item = MagicMock(side_effect=craft)
        base.craft_back = MagicMock(return_value=True)

        self.assertEqual(base.craft_missing(), 'ok')
        self.assertEqual(calls, [CRAFT_FUSED, CRAFT_BLACKBOX])
        self.assertEqual(batches, [19])


class TestCrosscoreCraftConfirm(unittest.TestCase):
    """A dark 确定 or a batch without 结算 must never be counted as production."""

    def test_dark_confirm_is_not_pressed_nor_counted(self):
        base = _make_dialog_base({CRAFT_FUSED, CRAFT_MIN})
        # 合成份数 reads 1, 确定 stays greyed out (materials short).
        base.read_number = MagicMock(return_value=1)

        ok = base.craft_item(CRAFT_FUSED, 1)

        self.assertFalse(ok, 'a dim confirm must not be counted as production')
        self.assertFalse(_pressed_in(base, CRAFT_CONFIRM),
                         'the disabled 确定 button must not be pressed')

    def test_no_settlement_is_not_counted(self):
        base = _make_dialog_base(
            {CRAFT_FUSED, CRAFT_MIN, CRAFT_PLUS, CRAFT_CONFIRM, CRAFT_BACK})
        x1, y1, x2, y2 = CRAFT_CONFIRM.area
        base.device.image[y1:y2, x1:x2] = CRAFT_CONFIRM.color
        # A finite 1 -> 2 amount: the MIN reset first reads the legitimate 1,
        # then the + press settles on 2. A constant 2 never exercises the
        # reset, so a no-settlement batch could silently count as production.
        amounts = iter((1, 2, 2))
        base.read_number = MagicMock(
            side_effect=lambda *args, **kwargs: next(amounts, 2))

        ok = base.craft_item(CRAFT_FUSED, 2)

        self.assertFalse(ok, 'a confirmed batch without 结算 must not be counted')
        self.assertTrue(_pressed_in(base, CRAFT_CONFIRM),
                        'the lit 确定 button must be pressed')
        self.assertTrue(_pressed_in(base, CRAFT_BACK),
                        'the dialog must be backed out when nothing settled')


class TestCrosscoreRealMaterialListShot(unittest.TestCase):
    """The 制作素材 list page, not the craft dialog, is where stock is read."""

    def test_read_craft_stock_matches_real_list_page(self):
        if not os.path.exists(REAL_MATERIAL_LIST_SHOT):
            self.skipTest(f'{REAL_MATERIAL_LIST_SHOT} not archived')

        base = _make_base()
        base.device.image = load_image(REAL_MATERIAL_LIST_SHOT)

        # 稀有黑匣 recipe row: 344/40 压电 (white) and 21/40 熔融 (red).
        self.assertEqual(
            base.read_craft_stock(OCR_PIEZO_HELD, 'PIEZO', baseline=None), 344)
        self.assertEqual(
            base.read_craft_stock(OCR_FUSED_HELD, 'FUSED', baseline=None), 21)

    def test_read_craft_stock_matches_real_180_after_final_batch(self):
        if not os.path.exists(REAL_FUSED_180_SHOT):
            self.skipTest(f'{REAL_FUSED_180_SHOT} not archived')

        base = _make_base()
        base.device.image = load_image(REAL_FUSED_180_SHOT)

        self.assertEqual(
            base.read_craft_stock(OCR_FUSED_HELD, 'FUSED', baseline=None), 180)
        self.assertEqual(
            base.read_craft_stock(OCR_FUSED_HELD, 'FUSED', baseline=61,
                                  min_gain=1, max_gain=19),
            80, 'the live 61 -> 180 frame must correct the extra hundreds digit')

    def test_read_craft_stock_matches_real_677_and_620_inventory(self):
        if not os.path.exists(REAL_INVENTORY_SHOT):
            self.skipTest(f'{REAL_INVENTORY_SHOT} not archived')

        base = _make_base()
        base.device.image = load_image(REAL_INVENTORY_SHOT)

        self.assertEqual(
            base.read_craft_stock(OCR_PIEZO_HELD, 'PIEZO', baseline=None), 677)
        self.assertEqual(
            base.read_craft_stock(OCR_FUSED_HELD, 'FUSED', baseline=None), 620)
        self.assertIsNone(
            base.read_craft_stock(OCR_FUSED_HELD, 'FUSED', baseline=670,
                                  min_gain=1, max_gain=50),
            'real 620 must fail the bad 670 baseline window, not become 720')


class TestCrosscoreRealInsufficientShot(unittest.TestCase):
    """Original 2026-11-28 screenshot: 熔融石英 38/40 red, 份数 1, 确定 dark."""

    def test_insufficient_fused_shot_withdraws_without_confirm(self):
        if not os.path.exists(REAL_INSUFFICIENT_SHOT):
            self.skipTest(f'{REAL_INSUFFICIENT_SHOT} not archived')

        base = _make_base()
        base.device.image = load_image(REAL_INSUFFICIENT_SHOT)
        image = base.device.image
        base.read_number = MagicMock(return_value=1)  # 合成份数 on this frame

        def real_appear(button, offset=(0, 0), interval=0, similarity=0.85, **kwargs):
            # The recipe list sits behind the opened dialog; the assertions below
            # are about the dialog itself, so the entry is treated as visible.
            if button is CRAFT_FUSED:
                return True
            return bool(button.match(image, offset=offset, similarity=similarity))

        base.appear = real_appear

        ok = base.craft_item(CRAFT_FUSED, 1)

        self.assertFalse(ok, '38/40 熔融石英 cannot make one piece, no production')
        self.assertFalse(_pressed_in(base, CRAFT_CONFIRM),
                         'the greyed 确定 button must not be pressed')
        self.assertTrue(_pressed_in(base, CRAFT_BACK),
                        'the short dialog must be left safely')


class TestCrosscoreFourDigitAndKStock(unittest.TestCase):
    def test_parse_craft_stock_variants(self):
        self.assertEqual(parse_craft_stock('2064'), 2064)
        self.assertEqual(parse_craft_stock('2I63/40'), 2163)
        self.assertEqual(parse_craft_stock('344/'), 344)
        self.assertEqual(parse_craft_stock('43.6K'), 43600)
        self.assertEqual(parse_craft_stock('43:6K'), 43600)
        self.assertEqual(parse_craft_stock('76K'), 76000)
        self.assertEqual(parse_craft_stock(''), 0)

    def test_reads_four_digit_and_k_stocks_on_2064_screenshot(self):
        if not os.path.exists(REAL_STOCK_2064_SHOT):
            self.skipTest(f'{REAL_STOCK_2064_SHOT} not archived')

        real_img = load_image(REAL_STOCK_2064_SHOT)
        base = _make_base()
        base.device.image = real_img

        self.assertEqual(
            base.read_craft_stock(OCR_PIEZO_HELD, 'PIEZO', baseline=None), 2064)
        self.assertEqual(
            base.read_craft_stock(OCR_FUSED_HELD, 'FUSED', baseline=None), 2163)

        # Direct regression: paste PIEZO's 2064/40 cell into the FUSED slot (+108 px).
        syn_2064 = real_img.copy()
        syn_2064[636:668, 630:725] = real_img[636:668, 522:617]
        base.device.image = syn_2064
        self.assertEqual(
            base.read_craft_stock(OCR_FUSED_HELD, 'FUSED', baseline=None), 2064)

        # Sufficient K-abbreviated stock (43.6K) pasted into FUSED must parse >= 10000.
        syn_k = real_img.copy()
        syn_k[636:668, 630:725] = real_img[636:668, 418:513]
        base.device.image = syn_k
        self.assertGreaterEqual(
            base.read_craft_stock(OCR_FUSED_HELD, 'FUSED', baseline=None), 10000)

    def test_craft_missing_skips_raw_materials_when_2064_held(self):
        if not os.path.exists(REAL_STOCK_2064_SHOT):
            self.skipTest(f'{REAL_STOCK_2064_SHOT} not archived')

        real_img = load_image(REAL_STOCK_2064_SHOT)
        syn_2064 = real_img.copy()
        syn_2064[636:668, 630:725] = real_img[636:668, 522:617]

        base = _make_base()
        base.pending_need = 10
        base.device.image = syn_2064
        blackboxes = iter([0, 10])
        base.read_number = MagicMock(
            side_effect=lambda area, letter, threshold, name: (
                next(blackboxes) if name == 'BLACKBOX' else 0
            )
        )
        crafted = []
        base.craft_item = MagicMock(
            side_effect=lambda entry, count, **kwargs: crafted.append((entry, count)) or True)
        base.craft_back = MagicMock(return_value=True)

        self.assertEqual(base.craft_missing(), 'ok')
        self.assertEqual(crafted, [(CRAFT_BLACKBOX, 10)])


if __name__ == '__main__':
    unittest.main()
