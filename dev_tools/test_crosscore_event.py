"""Offline tests for the CrosscoreEvent (Winter Chaos event) flow."""

import os
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from module.config import server

server.set_server('crosscore')

from module.crosscore.assets import (  # noqa: E402
    BOOT_BACK, E_5_1, EVENT_BONUS_HELP, EVENT_BONUS_HELP_CLOSE,
    EVENT_BONUS_TOGGLE, EVENT_BONUS_TOGGLE_ON, EVENT_BUY_CLOSE,
    EVENT_BUY_CONFIRM, EVENT_BUY_MAX, EVENT_DEPLOY, EVENT_ENTRY,
    EVENT_EXCHANGE_ITEM, EVENT_EXCHANGE_TITLE, EVENT_HUB_GO, EVENT_HUB_TITLE,
    EVENT_MODE_HARD, EVENT_MODE_NORMAL, EVENT_NO_CURRENCY_CANCEL,
    EVENT_NO_CURRENCY_TITLE, EVENT_STAGE_03, EVENT_STAGE_04,
    EVENT_STAGE_05, EVENT_STAGE_06, EVENT_STAGE_07, EVENT_STAGE_08,
    EVENT_STAGE_09, EVENT_STAGE_10, EVENT_STAGE_RANK, EVENT_SWEEP,
    EVENT_SWEEP_MINUS, EVENT_SWEEP_PLUS, EVENT_SWEEP_START,
    EVENT_SWEEP_UNLIMITED, EVENT_TICKET,
    EXERCISE_RESULT_CLICK, EXPLORE_CONFIRM, EXPLORE_RESULT)
from module.crosscore.event import (  # noqa: E402
    BONUS_TOGGLE_OFFSET, MODE_BANDS, SELECTED_CARD_AREA, STAGE_BAND,
    SWEEP_SLIDER_LEFT_X, SWEEP_SLIDER_RIGHT_X, SWEEP_SLIDER_Y, TICKET_OCR_AFTER,
    CrosscoreEvent, stage_find, warm_pixels)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOT_DIR = os.path.join(REPO_ROOT, 'screenshots', 'crosscore')


def _shot(name):
    path = os.path.join(SHOT_DIR, name)
    if not os.path.exists(path):
        raise unittest.SkipTest('missing screenshot ' + name)
    return np.array(Image.open(path).convert('RGB'))


def _new_task():
    task = CrosscoreEvent.__new__(CrosscoreEvent)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.device.has_cached_image = True
    task.device.screenshot = Mock()
    task.device.click = Mock()
    task.device.swipe = Mock()
    task.device.click_record_clear = Mock()
    task.device.stuck_record_add = Mock()
    task.config = Mock()
    task.interval_timer = {}
    task.handle_item_popup = Mock(return_value=False)
    task.handle_lobby_popup = Mock(return_value=False)
    task.wait_until_still = Mock(return_value=True)
    task.wait_until_appear = Mock(return_value=True)
    task.wait_until_disappear = Mock(return_value=True)
    task.back_to_main = Mock(return_value=True)
    task.ui_ensure = Mock()
    return task


def _play_frames(task, frames):
    """Set `device.image` to frames[0]; every screenshot() moves to the next one."""
    task.device.image = frames[0]
    index = [0]

    def screenshot():
        if index[0] < len(frames) - 1:
            index[0] += 1
        task.device.image = frames[index[0]]

    task.device.screenshot = Mock(side_effect=screenshot)


def _move_pill(frame, dx=33, dy=28):
    """Copy the OFF switch pill to the lower-right position seen under the popup."""
    x1, y1, x2, y2 = 1068, 630, 1146, 660
    patch = frame[y1:y2, x1:x2].copy()
    out = frame.copy()
    out[y1:y2, x1:x2] = (24, 150, 214)
    out[y1 + dy:y2 + dy, x1 + dx:x2 + dx] = patch
    return out


def _click_names(task):
    return [getattr(call[0][0], 'name', str(call[0][0]))
            for call in task.device.click.call_args_list]


class TestCrosscoreEventAssets(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('crosscore')

    def test_page_assets_hit_their_own_pages(self):
        hub = _shot('event_20261219_hub.png')
        main = _shot('event_20261219_main.png')
        stage = _shot('event_20261219_stage_normal.png')
        detail = _shot('event_20261219_stage_detail.png')
        dialog = _shot('event_20261219_sweep_dialog.png')
        exchange = _shot('event_20261219_exchange.png')
        buy = _shot('event_20261219_exchange_buy66.png')
        lobby = _shot('event_20261219_lobby.png')

        self.assertTrue(EVENT_ENTRY.match(lobby, offset=(20, 20)))
        self.assertFalse(EVENT_ENTRY.match(main, offset=(20, 20)))
        self.assertTrue(EVENT_HUB_TITLE.match(hub, offset=(20, 20)))
        self.assertFalse(EVENT_HUB_TITLE.match(main, offset=(20, 20)))
        self.assertTrue(EVENT_HUB_GO.match(hub, offset=(20, 20)))
        self.assertFalse(EVENT_HUB_GO.match(main, offset=(20, 20)))
        self.assertTrue(EVENT_DEPLOY.match(main, offset=(20, 20)))
        self.assertFalse(EVENT_DEPLOY.match(hub, offset=(20, 20)))
        self.assertTrue(EVENT_TICKET.match(main, offset=(20, 20)))
        self.assertTrue(EVENT_EXCHANGE_TITLE.match(exchange, offset=(20, 20)))
        self.assertFalse(EVENT_EXCHANGE_TITLE.match(main, offset=(20, 20)))
        self.assertTrue(EVENT_EXCHANGE_ITEM.match(exchange, offset=(20, 20)))
        self.assertTrue(EVENT_BUY_MAX.match(buy, offset=(20, 20)))
        self.assertTrue(EVENT_BUY_CONFIRM.match(buy, offset=(20, 20)))
        self.assertTrue(EVENT_BUY_CLOSE.match(buy, offset=(20, 20)))
        self.assertTrue(EVENT_STAGE_RANK.match(stage, offset=(20, 20)))
        self.assertFalse(EVENT_STAGE_RANK.match(main, offset=(20, 20)))
        self.assertTrue(EVENT_SWEEP.match(detail, offset=(20, 20)))
        self.assertFalse(EVENT_SWEEP.match(dialog, offset=(20, 20)))
        self.assertTrue(EVENT_SWEEP_UNLIMITED.match(dialog, offset=(20, 20)))
        self.assertFalse(EVENT_SWEEP_UNLIMITED.match(detail, offset=(20, 20)))
        self.assertTrue(EVENT_SWEEP_START.match(dialog, offset=(20, 20)))
        self.assertFalse(EVENT_SWEEP_START.match(detail, offset=(20, 20)))

    def test_mode_templates_only_match_unselected_state(self):
        normal = _shot('event_20261219_stage_normal.png')
        hard = _shot('event_20261219_stage_hard.png')
        # 普通 selected in stage_normal -> its template fails; unselected in stage_hard -> hits.
        self.assertFalse(EVENT_MODE_NORMAL.match(normal, offset=(20, 20)))
        self.assertTrue(EVENT_MODE_NORMAL.match(hard, offset=(20, 20)))
        # 困难 unselected in stage_normal -> hits; selected in stage_hard -> fails.
        self.assertTrue(EVENT_MODE_HARD.match(normal, offset=(20, 20)))
        self.assertFalse(EVENT_MODE_HARD.match(hard, offset=(20, 20)))

    def test_warm_pixel_gates(self):
        detail = _shot('event_20261219_stage_detail.png')
        normal = _shot('event_20261219_stage_normal.png')
        hard = _shot('event_20261219_stage_hard.png')
        buy = _shot('event_20261219_exchange_buy66.png')

        self.assertGreater(warm_pixels(normal, MODE_BANDS['普通模式']), 200)
        self.assertLess(warm_pixels(normal, MODE_BANDS['困难模式']), 200)
        self.assertGreater(warm_pixels(hard, MODE_BANDS['困难模式']), 200)
        self.assertLess(warm_pixels(hard, MODE_BANDS['普通模式']), 200)
        self.assertGreater(warm_pixels(detail, SELECTED_CARD_AREA), 200)
        self.assertLess(warm_pixels(normal, SELECTED_CARD_AREA), 200)
        self.assertGreater(warm_pixels(buy, EVENT_BUY_CONFIRM.area), 200)

    def test_bonus_toggle_templates_and_help_popup(self):
        detail = _shot('event_20261219_stage_detail.png')
        bonus_on = _shot('event_20261219_stage_detail_bonus_on.png')
        help_ = _shot('event_20261219_bonus_help.png')

        self.assertTrue(EVENT_BONUS_TOGGLE.match_template_color(detail, offset=BONUS_TOGGLE_OFFSET))
        self.assertFalse(EVENT_BONUS_TOGGLE.match_template_color(bonus_on, offset=BONUS_TOGGLE_OFFSET))
        self.assertTrue(EVENT_BONUS_TOGGLE_ON.match_template_color(bonus_on, offset=BONUS_TOGGLE_OFFSET))
        self.assertFalse(EVENT_BONUS_TOGGLE_ON.match_template_color(detail, offset=BONUS_TOGGLE_OFFSET))
        self.assertTrue(EVENT_BONUS_HELP.match(help_, offset=(20, 20)))
        self.assertFalse(EVENT_BONUS_HELP.match(detail, offset=(20, 20)))
        # The popup dims the page, so color-checked switch templates do not match while it is open.
        self.assertFalse(EVENT_BONUS_TOGGLE.match_template_color(help_, offset=BONUS_TOGGLE_OFFSET))
        self.assertFalse(EVENT_BONUS_TOGGLE_ON.match_template_color(help_, offset=BONUS_TOGGLE_OFFSET))

    def test_bonus_toggle_matches_shifted_hard_stage_with_border_line(self):
        from module.base.utils import load_image

        self.addCleanup(EVENT_BONUS_TOGGLE.clear_offset)
        self.addCleanup(EVENT_BONUS_TOGGLE_ON.clear_offset)
        off_frame = load_image('dev_tools/fixtures/crosscore/event/detail_bonus_off_20261222.png')
        on_frame = load_image('dev_tools/fixtures/crosscore/event/detail_bonus_on_20261222.png')
        dim_frame = (off_frame.astype(np.float32) * 0.45).astype(np.uint8)

        self.assertTrue(EVENT_BONUS_TOGGLE.match_template_color(off_frame, offset=BONUS_TOGGLE_OFFSET))
        x1, y1, x2, y2 = EVENT_BONUS_TOGGLE.button
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        self.assertTrue(1107 <= cx <= 1131 and 665 <= cy <= 690, (cx, cy))
        self.assertFalse(EVENT_BONUS_TOGGLE_ON.match_template_color(off_frame, offset=BONUS_TOGGLE_OFFSET))

        self.assertTrue(EVENT_BONUS_TOGGLE_ON.match_template_color(on_frame, offset=BONUS_TOGGLE_OFFSET))
        self.assertFalse(EVENT_BONUS_TOGGLE.match_template_color(on_frame, offset=BONUS_TOGGLE_OFFSET))

        # Dimmed backdrop (e.g. help or sweep modal) must not trigger either toggle state.
        self.assertFalse(EVENT_BONUS_TOGGLE.match_template_color(dim_frame, offset=BONUS_TOGGLE_OFFSET))
        self.assertFalse(EVENT_BONUS_TOGGLE_ON.match_template_color(dim_frame, offset=BONUS_TOGGLE_OFFSET))

        task = _new_task()
        _play_frames(task, [off_frame, on_frame])
        self.assertTrue(task.event_enable_bonus())
        self.assertEqual(_click_names(task), ['EVENT_BONUS_TOGGLE'])

    def test_bonus_toggle_follows_shifted_row(self):
        detail = _shot('event_20261219_stage_detail.png')
        shifted = _move_pill(detail)
        self.assertTrue(EVENT_BONUS_TOGGLE.match(shifted, offset=BONUS_TOGGLE_OFFSET))
        x1, y1, x2, y2 = EVENT_BONUS_TOGGLE.button
        self.assertLess(abs((x1 + x2) / 2 - 1119), 3)
        self.assertLess(abs((y1 + y2) / 2 - 674), 3)

    def test_stage_find_binary_match_across_modes(self):
        normal = _shot('event_20261219_stage_normal.png')
        scrolled = _shot('event_20261219_stage_normal_scrolled.png')
        hard = _shot('event_20261219_stage_hard.png')

        for number, button in ((3, EVENT_STAGE_03), (4, EVENT_STAGE_04),
                               (5, EVENT_STAGE_05), (6, EVENT_STAGE_06)):
            found = stage_find(normal, button)
            self.assertIsNotNone(found, number)
            self.assertGreater(found[2], 0.95)
            self.assertLess(abs(found[0] - (40 + 348 * (number - 3))), 4)
            self.assertLess(abs(found[1] - 592), 4)

        for number, button, left in ((7, EVENT_STAGE_07, 20), (8, EVENT_STAGE_08, 326),
                                     (9, EVENT_STAGE_09, 674), (10, EVENT_STAGE_10, 1022)):
            found = stage_find(scrolled, button)
            self.assertIsNotNone(found, number)
            self.assertGreater(found[2], 0.95)
            self.assertLess(abs(found[0] - left), 4)

        # 困难 03/04 are unlocked (white glyphs) and match; 05/06 are dimmed and
        # must not be reported as found.
        self.assertIsNotNone(stage_find(hard, EVENT_STAGE_03))
        self.assertGreater(stage_find(hard, EVENT_STAGE_03)[2], 0.9)
        self.assertIsNotNone(stage_find(hard, EVENT_STAGE_04))
        for button in (EVENT_STAGE_05, EVENT_STAGE_06, EVENT_STAGE_07,
                       EVENT_STAGE_08, EVENT_STAGE_09, EVENT_STAGE_10):
            self.assertIsNone(stage_find(hard, button))
        # Cards not in the current viewport are not found.
        self.assertIsNone(stage_find(normal, EVENT_STAGE_08))


class TestCrosscoreEventFlow(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('crosscore')

    def test_enable_bonus_closes_help_popup_then_clicks_knob(self):
        help_ = _shot('event_20261219_bonus_help.png')
        detail = _shot('event_20261219_stage_detail.png')
        bonus_on = _shot('event_20261219_stage_detail_bonus_on.png')
        task = _new_task()
        _play_frames(task, [help_, detail, bonus_on])
        self.assertTrue(task.event_enable_bonus())
        self.assertEqual(_click_names(task),
                         ['EVENT_BONUS_HELP_CLOSE', 'EVENT_BONUS_TOGGLE'])
        knob = task.device.click.call_args_list[1][0][0].button
        cx, cy = (knob[0] + knob[2]) / 2, (knob[1] + knob[3]) / 2
        self.assertTrue(1074 <= cx <= 1098 and 634 <= cy <= 658)

    def test_enable_bonus_uses_shifted_knob_position(self):
        detail = _shot('event_20261219_stage_detail.png')
        bonus_on = _shot('event_20261219_stage_detail_bonus_on.png')
        shifted_off = _move_pill(detail)
        shifted_on = _move_pill(bonus_on)
        task = _new_task()
        _play_frames(task, [shifted_off, shifted_on, shifted_on])
        self.assertTrue(task.event_enable_bonus())
        self.assertEqual(_click_names(task), ['EVENT_BONUS_TOGGLE'])
        knob = task.device.click.call_args_list[0][0][0].button
        cx, cy = (knob[0] + knob[2]) / 2, (knob[1] + knob[3]) / 2
        self.assertTrue(1107 <= cx <= 1131 and 662 <= cy <= 686)

    def test_select_mode_clicks_unselected_then_sees_underline(self):
        normal = _shot('event_20261219_stage_normal.png')
        hard = _shot('event_20261219_stage_hard.png')
        task = _new_task()
        _play_frames(task, [normal, hard, hard])
        self.assertTrue(task.event_select_mode('困难模式'))
        self.assertEqual(_click_names(task), ['EVENT_MODE_HARD'])
        task.wait_until_still.assert_any_call(STAGE_BAND, timeout=3)

    def test_select_stage_3_clicks_matched_card_and_verifies(self):
        normal = _shot('event_20261219_stage_normal.png')
        detail = _shot('event_20261219_stage_detail.png')
        task = _new_task()
        task.stage_scroll_left = Mock(return_value=True)
        _play_frames(task, [normal, detail, detail])
        self.assertTrue(task.event_select_stage(3))
        self.assertEqual(_click_names(task), ['EVENT_STAGE_CARD'])
        card = task.device.click.call_args_list[0][0][0]
        self.assertLess(abs(card.area[0] - 40), 4)
        self.assertLess(abs(card.area[1] - 592), 4)
        cx = (card.button[0] + card.button[2]) / 2
        self.assertTrue(60 <= cx <= 250)

    def test_select_stage_1_clicks_fixed_left_slot(self):
        normal = _shot('event_20261219_stage_normal.png')
        detail = _shot('event_20261219_stage_detail.png')
        task = _new_task()
        task.stage_scroll_left = Mock(return_value=True)
        _play_frames(task, [normal, detail, detail])
        self.assertTrue(task.event_select_stage(1))
        self.assertEqual(_click_names(task), ['EVENT_STAGE_SLOT'])
        card = task.device.click.call_args_list[0][0][0]
        self.assertEqual(card.button, (66, 585, 234, 665))

    def test_select_stage_missing_after_scroll_returns_false(self):
        normal = _shot('event_20261219_stage_normal.png')
        task = _new_task()
        task.stage_scroll_left = Mock(return_value=True)
        task.stage_scroll_step = Mock(return_value=False)
        task.device.image = normal
        self.assertFalse(task.event_select_stage(10))

    def test_sweep_all_two_rounds_then_zero_tickets(self):
        task = _new_task()
        task.sweep_open_dialog = Mock(return_value=True)
        task.sweep_plan = Mock(side_effect=[(69, 2, 30), (9, 2, 4), (1, 0, 0)])
        task.sweep_set_qty = Mock(return_value=True)
        task.sweep_press_start = Mock(return_value=True)
        task.sweep_wait_finish = Mock(return_value=True)
        task.sweep_close_dialog = Mock(return_value=True)
        self.assertTrue(task.event_sweep_all())
        self.assertEqual(task.sweep_set_qty.call_args_list,
                         [((30,),), ((4,),)])
        self.assertEqual(task.sweep_press_start.call_count, 2)
        self.assertEqual(task.sweep_wait_finish.call_count, 2)
        task.sweep_close_dialog.assert_called_once_with()

    def test_sweep_all_fails_when_start_button_missing(self):
        task = _new_task()
        task.sweep_open_dialog = Mock(return_value=True)
        task.sweep_plan = Mock(return_value=(10, 2, 5))
        task.sweep_set_qty = Mock(return_value=True)
        task.sweep_press_start = Mock(return_value=False)
        task.sweep_close_dialog = Mock(return_value=True)
        self.assertFalse(task.event_sweep_all())
        task.sweep_close_dialog.assert_called_once_with()

    def test_sweep_plan_cost_from_dialog(self):
        dialog = _shot('event_20261219_sweep_dialog.png')
        task = _new_task()
        task.sweep_reset_qty = Mock(return_value=True)
        task.device.image = dialog
        # now=10, qty=1, after=8 -> cost 2, 5 sweeps affordable.
        self.assertEqual(task.sweep_plan(), (10, 2, 5))

    def test_sweep_plan_negative_after_means_no_tickets(self):
        dialog = _shot('event_20261219_sweep_dialog.png').copy()
        x1, y1, x2, y2 = TICKET_OCR_AFTER
        dialog[y1:y2, x1:x2] = (220, 60, 60)
        task = _new_task()
        task.sweep_reset_qty = Mock(return_value=True)
        task.device.image = dialog
        self.assertTrue(task.sweep_after_is_negative())
        self.assertEqual(task.sweep_plan(), (10, 0, 0))

    def test_read_sweep_qty_follows_thumb(self):
        task = _new_task()
        for name, expected in (('event_20261219_sweep_dialog.png', 1),
                               ('event_20261219_sweep_dialog_25.png', 25),
                               ('event_20261219_sweep_dialog_24.png', 24),
                               ('event_20261219_sweep_dialog_30.png', 30)):
            task.device.image = _shot(name)
            self.assertEqual(task.read_sweep_qty(), expected, name)

    def test_sweep_set_qty_small_remainder_clicks_plus_one_by_one(self):
        dialog = _shot('event_20261219_sweep_dialog.png')
        task = _new_task()
        task.device.image = dialog
        task.read_sweep_qty = Mock(side_effect=[1, 2, 3, 4])
        task.sweep_wait_qty_change = Mock(return_value=2)
        self.assertTrue(task.sweep_set_qty(4))
        task.device.swipe.assert_not_called()
        self.assertEqual(task.device.click.call_count, 3)
        self.assertTrue(all(c[0][0] is EVENT_SWEEP_PLUS for c in task.device.click.call_args_list))
        task.device.multi_click.assert_not_called()

    def test_sweep_set_qty_big_batch_drags_to_target_then_verifies(self):
        from unittest.mock import call

        dialog = _shot('event_20261219_sweep_dialog.png')
        task = _new_task()
        task.device.image = dialog
        task.find_slider_thumb = Mock(side_effect=[(299, 368), (427, 496)])
        task.sweep_adjust_qty = Mock(return_value=True)
        self.assertTrue(task.sweep_set_qty(20))
        self.assertEqual(task.device.swipe.call_args_list, [
            call(((299 + 368) // 2, SWEEP_SLIDER_Y),
                 (SWEEP_SLIDER_RIGHT_X, SWEEP_SLIDER_Y), duration=0.6),
            call(((427 + 496) // 2, SWEEP_SLIDER_Y), (418, SWEEP_SLIDER_Y), duration=0.6),
        ])
        task.sweep_adjust_qty.assert_called_once_with(20)
        task.device.multi_click.assert_not_called()

    def test_sweep_set_qty_30_drags_only(self):
        dialog = _shot('event_20261219_sweep_dialog_30.png')
        task = _new_task()
        task.device.image = dialog
        task.read_sweep_qty = Mock(side_effect=[30])
        self.assertTrue(task.sweep_set_qty(30))
        task.device.swipe.assert_called_once()
        task.device.multi_click.assert_not_called()

    def test_sweep_reset_qty_drags_to_left_end(self):
        dialog = _shot('event_20261219_sweep_dialog_30.png')
        task = _new_task()
        task.device.image = dialog
        task.read_sweep_qty = Mock(side_effect=[30, 1])
        self.assertTrue(task.sweep_reset_qty())
        task.device.swipe.assert_called_once_with(
            ((427 + 496) // 2, SWEEP_SLIDER_Y), (SWEEP_SLIDER_LEFT_X, SWEEP_SLIDER_Y), duration=0.6)

    def test_sweep_press_start_clicks_start_button(self):
        dialog = _shot('event_20261219_sweep_dialog.png')
        task = _new_task()
        task.device.image = dialog
        self.assertTrue(task.sweep_press_start())
        self.assertEqual(_click_names(task), ['EVENT_SWEEP_START'])

    def test_sweep_wait_finish_handles_prompt_and_result(self):
        dialog = _shot('event_20261219_sweep_dialog.png')
        prompt = _shot('event_20261219_bonus_prompt.png')
        result = _shot('event_20261219_sweep_result.png')
        task = _new_task()
        _play_frames(task, [dialog, prompt, result])
        self.assertTrue(task.sweep_wait_finish())
        self.assertEqual(_click_names(task), ['EXPLORE_CONFIRM', 'EXPLORE_RESULT'])

    def test_exchange_buy_max_clicks_confirm_when_lit(self):
        buy = _shot('event_20261219_exchange_buy66.png')
        task = _new_task()
        task.wait_buy_result = Mock(return_value=True)
        task.device.image = buy
        self.assertTrue(task.exchange_buy_max())
        self.assertEqual(_click_names(task), ['EVENT_BUY_MAX', 'EVENT_BUY_CONFIRM'])
        task.wait_buy_result.assert_called_once_with()

    def test_exchange_buy_max_skips_grey_confirm(self):
        buy = _shot('event_20261219_exchange_buy66.png').copy()
        x1, y1, x2, y2 = EVENT_BUY_CONFIRM.area
        buy[y1:y2, x1:x2] = (110, 110, 110)
        task = _new_task()
        task.wait_buy_result = Mock(return_value=True)
        task.device.image = buy
        self.assertTrue(task.exchange_buy_max())
        self.assertEqual(_click_names(task), ['EVENT_BUY_MAX'])
        task.wait_buy_result.assert_not_called()

    def test_wait_buy_result_dismisses_item_popup(self):
        popup = _shot('event_20261219_item_popup.png')
        task = _new_task()
        task.device.image = popup
        self.assertTrue(task.wait_buy_result())
        self.assertEqual(_click_names(task), ['EXERCISE_RESULT_CLICK'])

    def test_no_currency_dialog_templates(self):
        dialog = _shot('event_20261219_buy_no_currency.png')
        after_cancel = _shot('event_20261219_buy_after_cancel.png')
        self.assertTrue(EVENT_NO_CURRENCY_TITLE.match(dialog, offset=(20, 20)))
        self.assertTrue(EVENT_NO_CURRENCY_CANCEL.match(dialog, offset=(20, 20)))
        self.assertFalse(EVENT_NO_CURRENCY_TITLE.match(after_cancel, offset=(20, 20)))
        self.assertFalse(EVENT_NO_CURRENCY_CANCEL.match(after_cancel, offset=(20, 20)))
        # While the prompt is on top, the dimmed buy dialog underneath still matches.
        self.assertTrue(EVENT_BUY_CLOSE.match(dialog, offset=(20, 20)))
        self.assertTrue(EVENT_BUY_MAX.match(after_cancel, offset=(20, 20)))

    def test_wait_buy_result_cancels_no_currency_dialog(self):
        dialog = _shot('event_20261219_buy_no_currency.png')
        task = _new_task()
        task.device.image = dialog
        self.assertFalse(task.wait_buy_result())
        self.assertEqual(_click_names(task), ['EVENT_NO_CURRENCY_CANCEL'])

    def test_exchange_leave_closes_dialog_then_backs_out(self):
        buy = _shot('event_20261219_exchange_buy66.png')
        exchange = _shot('event_20261219_exchange.png')
        main = _shot('event_20261219_main.png')
        task = _new_task()
        _play_frames(task, [buy, exchange, main])
        self.assertTrue(task.exchange_leave())
        self.assertEqual(_click_names(task), ['EVENT_BUY_CLOSE', 'BOOT_BACK'])

    def test_exchange_leave_closes_no_currency_layer_by_layer(self):
        dialog = _shot('event_20261219_buy_no_currency.png')
        after_cancel = _shot('event_20261219_buy_after_cancel.png')
        exchange = _shot('event_20261219_exchange.png')
        main = _shot('event_20261219_main.png')
        task = _new_task()
        _play_frames(task, [dialog, after_cancel, exchange, main])
        self.assertTrue(task.exchange_leave())
        self.assertEqual(_click_names(task),
                         ['EVENT_NO_CURRENCY_CANCEL', 'EVENT_BUY_CLOSE', 'BOOT_BACK'])

    def test_run_success_and_failure_delays(self):
        task = _new_task()
        task.config.CrosscoreEvent_Mode = '困难模式'
        task.config.CrosscoreEvent_Stage = '第3关'
        for name in ('event_enter_hub', 'event_enter_main', 'event_exchange',
                     'event_enter_stage', 'event_enable_bonus', 'event_sweep_all'):
            setattr(task, name, Mock(return_value=True))
        task.event_select_mode = Mock(return_value=True)
        task.event_select_stage = Mock(return_value=True)
        task.run()
        task.event_select_mode.assert_called_once_with('困难模式')
        task.event_select_stage.assert_called_once_with(3)
        task.back_to_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)

        task_fail = _new_task()
        task_fail.config.CrosscoreEvent_Mode = 'unknown'
        task_fail.config.CrosscoreEvent_Stage = '第99关'
        task_fail.event_enter_hub = Mock(return_value=False)
        task_fail.run()
        task_fail.back_to_main.assert_called_once_with()
        task_fail.config.task_delay.assert_called_once_with(minute=15)


if __name__ == '__main__':
    unittest.main()
