import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from module.base.utils import load_image
from module.config import server


class TestResonancePrison(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        self.fixtures = Path(__file__).parent / 'fixtures' / 'resonance'
        state_dir = TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        state_path = patch('module.resonance.prison_state.prison_state_path',
                           side_effect=lambda name: Path(state_dir.name) / f'{name}.json')
        state_path.start()
        self.addCleanup(state_path.stop)

    def test_wiki_inventory_balance_and_power_reserve(self):
        from module.resonance.prison_data import CLOTH_PRODUCTION, RAW_RECIPE_DATA, TEXTILE_RECIPES
        from module.resonance.prison_plan import (
            choose_needed_raw_material, compute_raw_target_quantity, plan_workshop_recipe_order,
            raw_hourly_rate, raw_power_reserve_for_needs, raw_workshop_speed, resolve_raw_needs,
            select_overloaded_daily_order_indices,
        )

        self.assertEqual((len(TEXTILE_RECIPES), len(CLOTH_PRODUCTION), len(RAW_RECIPE_DATA)), (27, 15, 14))
        self.assertEqual(resolve_raw_needs({'羽绒服': 5}), {'羽绒': 3, '尼龙': 3, '缝纫工具包': 3})
        self.assertEqual(raw_hourly_rate(raw_workshop_speed('绣线', 9)), 13.5)
        self.assertEqual(raw_hourly_rate(raw_workshop_speed('羊毛', 9)), 9)
        stock = {'亚麻': 298, '棉花': 0, '羊毛': 0, '缝纫工具包': 40}
        storage = (350, 1350)
        needs = {'亚麻': 500, '棉花': 60, '羊毛': 40}
        self.assertEqual(choose_needed_raw_material('plant', needs, stock, storage), '棉花')
        self.assertEqual(compute_raw_target_quantity('亚麻', needs, storage, stock=298, hourly_rate=9), 0)
        self.assertEqual(compute_raw_target_quantity('棉花', needs, storage, hourly_rate=2), 48)
        reserve = raw_power_reserve_for_needs(needs, workers={'plant': 9, 'animal': 9},
                                             stock=stock, storage=storage, unit_power={'棉花': 100})
        self.assertEqual(reserve, 2700)
        self.assertEqual(raw_power_reserve_for_needs({'羊毛': 40}, workers={'animal': 9}), 1800)
        self.assertEqual(raw_power_reserve_for_needs({'羊毛': 40}, workers={'animal': 9},
                                                    active_materials={'animal': '羽绒'},
                                                    unit_power={'羽绒': 120}), 720)
        self.assertEqual(raw_power_reserve_for_needs({'羊毛': 40}, active_materials={'animal': '羊毛'}), 0)

        names = ('法兰绒', '棉花枕头', '牛仔布', '蕾丝花边', '牛仔裤')
        self.assertEqual(plan_workshop_recipe_order(names, known_stock=stock, raw_storage=storage)[0], '蕾丝花边')
        orders = [dict(index=i, name=name, amount=60, stock=0) for i, name in enumerate(names)]
        self.assertEqual(select_overloaded_daily_order_indices(orders, owned_recipes=names, slot_count=5,
                                                               known_stock=stock, raw_storage=storage), [0, 1])

    def test_weekly_icon_matches_previous_quality_but_not_modals(self):
        from module.resonance import assets, prison

        shots = self.fixtures / 'prison_shots'
        for name in ('weekly_open', 'weekly_after', 'weekly_accept_modal', 'weekly_accept_modal_owned'):
            with self.subTest(name=name):
                image = load_image(shots / f'{name}.png')
                self.assertEqual(assets.PRISON_WEEKLY.match(image, offset=prison.OFFSET),
                                 name in ('weekly_open', 'weekly_after'))

    def test_weekly_receipt_credits_confirmed_delivery_once(self):
        from module.resonance import assets, prison
        from module.resonance.prison_plan import WeeklyOrder
        from module.resonance.profit_log import load_profit_days, record_trade_profit

        shots = self.fixtures / 'prison_shots'
        receipt = load_image(shots / 'weekly_receipt.png')
        after = load_image(shots / 'weekly_after.png')
        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task._state_name = 'weekly_regression'
        task.device = SimpleNamespace(image=after, stuck_record_clear=Mock())
        task.appear_then_click = lambda button, **kw: button is assets.PRISON_WEEKLY_CONFIRM
        task.handle_reward_popup = lambda: task.device.image is receipt

        def appear(button, **kwargs):
            if button is assets.PRISON_WEEKLY_AMOUNT:
                return task.device.image is after
            return button.match(task.device.image, **kwargs)

        def frames(**kwargs):
            for frame in (receipt, receipt, after):
                task.device.image = frame
                yield

        task.appear = appear
        task.loop = frames
        self.assertIsNone(task._read_weekly_coins())
        order = WeeklyOrder('牛仔布', 60, 0, 120, 60, True)
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'profit.json'
            with patch.object(prison.WEEKLY_QUANTITY, 'ocr', return_value='60/60'), \
                    patch.object(prison.WEEKLY_PROGRESS, 'ocr', side_effect=['60/120', '0/120']), \
                    patch.object(prison, 'record_trade_profit',
                                 side_effect=lambda *args, **kw: record_trade_profit(*args, path=path, **kw)):
                self.assertTrue(task.deliver_weekly(order))
                self.assertFalse(task.deliver_weekly(order))
            entries = list(load_profit_days(task._state_name, path=path).values())
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]['total'], 162162)
            self.assertEqual(entries[0]['count'], 1)
            trade, = entries[0]['trades']
            self.assertEqual((trade['kind'], trade['order'], trade['order_type']), ('prison', '牛仔布', 'weekly'))

    def _staffing_task(self):
        from module.resonance import assets, prison

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.config = SimpleNamespace(ResonancePrison_LeaderRole='none')
        task.device = SimpleNamespace(image=load_image(self.fixtures / 'prison_center.png'), click=Mock())
        task._staff_level, task._staff_residents = 27, (120, 132)
        task._known_stock, task._recipe_ratios, task._material_needs = {}, {}, {}
        task._abundant_materials, task._idle_workshops, task._planned_product = set(), set(), 0
        task.open_first_workshop = Mock(return_value=True)
        task.workshop_collection_button = Mock(return_value=None)
        task._open_workshop_editor = Mock(return_value=True)
        task.read_workshop_grid = Mock(return_value=({}, ''))
        task._open_seat_picker = Mock(return_value=True)
        task._scan_picker_candidates = Mock(return_value=([], 0, True, []))
        task.appear = lambda button, **kwargs: button is assets.PRISON_EDITOR
        task.appear_then_click = Mock(return_value=True)
        task.interval_clear = Mock()
        task.ui_page_appear = lambda page, **kwargs: page is prison.page_resonance_prison_workshop
        task.loop = lambda **kwargs: [None] if kwargs['timeout'] == 4 else []
        task.ui_ensure = Mock()
        task.staff_empty_workshop = Mock(wraps=task.staff_empty_workshop)
        return task

    def test_workshop_staff_snapshot_survives_reload_until_day_or_inputs_change(self):
        from datetime import datetime
        from tempfile import TemporaryDirectory

        from module.resonance.prison_state import load_prison_state, prisoner_maintenance_day

        task = self._staffing_task()
        task._state_name = 'prison-test'
        now = datetime(2026, 12, 8, 4, 59)

        def schedule(recipe='牛仔裤', index=0):
            task._picker_exhausted_mfg = False
            task._prison_state = load_prison_state(task._state_name)
            task._schedule_workshops([index], [recipe], {recipe: 1}, True, False, True, False, [])

        with TemporaryDirectory() as directory, \
                patch('module.resonance.prison_state.prison_state_path',
                      return_value=Path(directory) / 'state.json'), \
                patch('module.resonance.prison.prisoner_maintenance_day',
                      side_effect=lambda: prisoner_maintenance_day(now)):
            schedule()
            state = load_prison_state(task._state_name)
            self.assertEqual(state['staff_arranged']['0'], {
                'day': '2026-12-07', 'residents': [120, 132], 'role': '剪',
                'leader_pref': 'none', 'rearrange': True, 'level': 27,
            })
            schedule()
            task.staff_empty_workshop.assert_called_once_with(workshop_role='剪')
            schedule(index=1)
            self.assertEqual(task.staff_empty_workshop.call_count, 2)
            now = now.replace(hour=5, minute=0)
            schedule()
            self.assertEqual(task.staff_empty_workshop.call_count, 3)
            for residents in ((121, 132), (120, 132), (120, 140)):
                task._staff_residents = residents
                count = task.staff_empty_workshop.call_count
                schedule()
                self.assertEqual(task.staff_empty_workshop.call_count, count + 1)
            schedule('牛仔布')
            self.assertEqual(task.staff_empty_workshop.call_count, 7)
            task.staff_empty_workshop.assert_called_with(workshop_role='织')
            task.config.ResonancePrison_LeaderRole = 'auto'
            schedule('牛仔布')
            task.config.ResonancePrison_RearrangeWorkshop = False
            schedule('牛仔布')
            task._staff_level = 28
            schedule('牛仔布')
            self.assertEqual(task.staff_empty_workshop.call_count, 10)
            schedule('牛仔布')
            self.assertEqual(task.staff_empty_workshop.call_count, 10)

    def test_workshop_staff_snapshot_invalidates_on_medical_and_shared_breakout(self):
        from module.resonance import assets, prison
        from module.resonance.resonance_ui import ResonanceUI

        task = self._staffing_task()
        with patch.object(prison, '_has_medical_event', return_value=False):
            task.start_batch(['牛仔裤'], staff=True)
            self.assertFalse(task.handle_workshop_medical())
        self.assertIn('0', task._get_prison_state()['staff_arranged'])
        with patch.object(prison, '_has_medical_event', return_value=True), \
                patch.object(prison.Timer, 'reached', return_value=True), \
                patch.object(task, 'loop', return_value=[None]):
            self.assertTrue(task.handle_workshop_medical())
        self.assertNotIn('staff_arranged', task._get_prison_state())
        task.start_batch(['牛仔裤'], staff=True)
        self.assertEqual(task.staff_empty_workshop.call_count, 2)

        other_task = ResonanceUI.__new__(ResonanceUI)
        other_task.device = task.device
        other_task.appear = Mock(return_value=True)
        other_task.get_interval_timer = Mock()
        other_task.get_interval_timer.return_value.reached_and_reset.side_effect = [False, True]
        self.assertTrue(other_task.handle_prison_breakout_briefing())
        task.start_batch(['牛仔裤'], staff=True)
        self.assertEqual(task.staff_empty_workshop.call_count, 2)
        self.assertTrue(other_task.handle_prison_breakout_briefing())
        task.device.click.assert_called_with(assets.PRISON_BREAKOUT_BRIEFING)
        task.start_batch(['牛仔裤'], staff=True)
        self.assertEqual(task.staff_empty_workshop.call_count, 3)
        self.assertFalse(task.device._prison_breakout_seen)
        task.start_batch(['牛仔裤'], staff=True)
        self.assertEqual(task.staff_empty_workshop.call_count, 3)

    def test_handle_workshop_incident_before_medical_and_stop_when_unchanged(self):
        import numpy as np

        from module.resonance import prison

        def make_frame(medical=False, incident=False):
            img = np.zeros((720, 1280, 3), dtype=np.uint8)
            if medical:
                img[610:660, 320:374] = (220, 30, 30)
            if incident:
                img[610:660, 415:469] = (220, 30, 30)
            return img

        # (a) Incident slot cleared first, then medical slot cleared
        task = self._staffing_task()
        task._state_name = 'prison-incident-test'
        task.start_batch(['牛仔裤'], staff=True)
        self.assertIn('0', task._get_prison_state()['staff_arranged'])
        frames = [
            make_frame(medical=True, incident=True),
            make_frame(medical=True, incident=False),
            make_frame(medical=False, incident=False),
        ]
        idx = [0]
        clicked = []

        def fake_click(btn):
            clicked.append(btn.name)
            idx[0] = min(idx[0] + 1, len(frames) - 1)
            task.device.image = frames[idx[0]]

        task.device.image = frames[0]
        task.device.click = fake_click
        task.loop = lambda **kw: iter(range(10))
        with patch.object(prison.Timer, 'reached', return_value=True):
            self.assertTrue(task.handle_workshop_medical())
        self.assertEqual(clicked, ['PRISON_INCIDENT_HANDLE', 'PRISON_MEDICAL_HANDLE'])
        self.assertNotIn('staff_arranged', task._get_prison_state())

        # (b) Unchanged medical alert stops after 2 clicks and stays skipped on next workshop
        task_med = self._staffing_task()
        task_med._state_name = 'prison-medical-blocked-test'
        task_med.start_batch(['牛仔裤'], staff=True)
        med_clicked = []
        task_med.device.image = make_frame(medical=True, incident=False)
        task_med.device.click = lambda btn: med_clicked.append(btn.name)
        task_med.loop = lambda **kw: iter(range(10))
        with patch.object(prison.Timer, 'reached', return_value=True):
            self.assertFalse(task_med.handle_workshop_medical())
            self.assertEqual(med_clicked, ['PRISON_MEDICAL_HANDLE', 'PRISON_MEDICAL_HANDLE'])
            self.assertTrue(task_med._medical_handle_blocked)
            self.assertIn('0', task_med._get_prison_state()['staff_arranged'])
            self.assertFalse(task_med.handle_workshop_medical())
            self.assertEqual(len(med_clicked), 2)

        # (c) Unchanged incident alert stops after 2 clicks without touching medical
        task_inc = self._staffing_task()
        inc_clicked = []
        task_inc.device.image = make_frame(medical=True, incident=True)
        task_inc.device.click = lambda btn: inc_clicked.append(btn.name)
        task_inc.loop = lambda **kw: iter(range(10))
        with patch.object(prison.Timer, 'reached', return_value=True):
            self.assertFalse(task_inc.handle_workshop_medical())
            self.assertEqual(inc_clicked, ['PRISON_INCIDENT_HANDLE', 'PRISON_INCIDENT_HANDLE'])
            self.assertTrue(task_inc._incident_handle_blocked)
            self.assertFalse(task_inc.handle_workshop_medical())
            self.assertEqual(len(inc_clicked), 2)

    def test_staff_snapshot_changes_on_admission_but_not_release_from_transport_queue(self):
        from module.resonance import prison

        task = self._staffing_task()
        task.start_batch(['牛仔裤'], staff=True)
        task.admit_local_prisoners = Mock(return_value=True)
        task.device.stuck_record_clear = Mock()
        with patch.object(prison.RESIDENTS, 'ocr', return_value='121/132'), \
                patch.object(task, 'loop', return_value=[None]):
            residents = task._maintain_local_residents((120, 132))
        self.assertEqual(residents, (121, 132))
        self.assertNotIn('staff_arranged', task._get_prison_state())
        task.start_batch(['牛仔裤'], staff=True)
        self.assertEqual(task._get_prison_state()['staff_arranged']['0']['residents'], [121, 132])

        task.config.ResonancePrison_PrisonerFilter = 'blue'
        task.open_transfer_center = Mock(return_value=True)
        task.release_common_prisoners = Mock(return_value=2)
        task.read_transfer_routes = Mock(return_value=({}, False))
        residents, _ = task._run_transfer_center('岚心城', residents, False, False, 'none')
        self.assertEqual(residents, (121, 132))
        self.assertEqual(task._get_prison_state()['staff_arranged']['0']['residents'], [121, 132])

    def test_workshop_staff_snapshot_requires_completed_editor(self):
        for failure in ('editor', 'picker', 'scan', 'leader', 'save', 'return'):
            with self.subTest(failure=failure):
                task = self._staffing_task()
                if failure == 'editor':
                    task._open_workshop_editor.return_value = False
                elif failure == 'picker':
                    task._open_seat_picker.return_value = False
                elif failure == 'scan':
                    task._scan_picker_candidates.return_value = ([], None, False, [])
                elif failure == 'leader':
                    task.ensure_workshop_leader = Mock(return_value=None)
                elif failure == 'save':
                    task.ensure_workshop_leader = Mock(return_value=True)
                    task.appear_then_click.side_effect = lambda button, **kwargs: button.name != 'PRISON_TEAM_APPLY'
                else:
                    task.ui_page_appear = Mock(return_value=False)
                task.start_batch(['牛仔裤'], staff=True)
                self.assertNotIn('staff_arranged', task._get_prison_state())

    def test_prisoner_filter_colors_and_scrolled_card(self):
        from module.resonance.prison import find_common_prisoner_release, prisoner_rarity

        root = self.fixtures / 'prison_shots'
        strips = load_image(root / 'release_rarity_strips.png')
        self.assertEqual([prisoner_rarity(strips[y:y + 10, 39:158]) for y in (0, 12, 24)],
                         ['rainbow', 'purple', 'blue'])
        mixed_strip = strips[24:34, 39:158].copy()
        mixed_strip[:3] = strips[12:15, 39:158]
        self.assertEqual(prisoner_rarity(mixed_strip), 'purple')
        picker = load_image(root / 'release_picker.png')
        self.assertEqual(find_common_prisoner_release(picker).button, (383, 512, 468, 533))

        scrolled = picker.copy()
        scrolled[136:575, 159:1122] = 0
        scrolled[287:419, 645:1122] = picker[418:550, 645:1122]
        target = find_common_prisoner_release(scrolled)
        self.assertEqual(target.button[1], 381)
        self.assertGreater(target.button[0], 850)

        scrolled[401:407, 682:746] = strips[0:6, 48:112]
        scrolled[407:410, 682:746] = 0
        self.assertIsNone(find_common_prisoner_release(scrolled))
        self.assertIsNone(find_common_prisoner_release(load_image(root / 'release_confirm.png')))

        # Bottom-edge right-column card (button top y=546) after a fractional scroll still matches.
        import cv2
        import numpy as np

        bottom_right = np.zeros_like(picker)
        bottom_right[452:575, 645:1122] = cv2.warpAffine(
            picker[418:550, 645:1122], np.float32([[1, 0, 0], [0, 1, 0.5]]), (477, 132),
        )[:123]
        # Restore a clean rarity stripe right down to the viewport bottom at y=575.
        bottom_right[566:575, 682:746] = strips[24:33, 48:112]
        edge_target = find_common_prisoner_release(bottom_right)
        self.assertIsNotNone(edge_target)
        self.assertGreater(edge_target.button[0], 850)
        self.assertEqual(edge_target.button[1], 546)

    def test_admission_replays_filter_list_and_transfer_screens(self):
        from module.resonance import assets
        from module.resonance.prison import (
            ADMISSION_FILTER_OPTIONS, ADMISSION_OCCUPANCY, AVAILABLE, OFFSET,
            admission_cards, admission_filter_selected, admission_selected_count,
        )

        root = self.fixtures / 'prison_shots'
        initial = load_image(root / 'admission_list.png')
        modal = load_image(root / 'admission_filter.png')
        empty = load_image(root / 'admission_empty.png')
        filtered = load_image(root / 'admission_filtered.png')
        self.assertEqual(AVAILABLE.ocr(initial), '19/32')
        self.assertEqual(ADMISSION_OCCUPANCY.ocr(initial), '132/132')
        self.assertEqual(admission_selected_count(initial), 0)
        self.assertTrue(assets.PRISON_ADMISSION_FILTER_CONFIRM.match(modal, offset=OFFSET))
        self.assertFalse(assets.PRISON_ADMISSION_FILTER.match(modal, offset=OFFSET))
        self.assertTrue(admission_filter_selected(modal, *ADMISSION_FILTER_OPTIONS['全部']))
        self.assertFalse(admission_filter_selected(modal, *ADMISSION_FILTER_OPTIONS['细致']))
        self.assertTrue(assets.PRISON_ADMISSION_EMPTY.match(empty, offset=OFFSET))
        self.assertEqual(admission_cards(empty), [])
        self.assertEqual([rarity for _, rarity in admission_cards(initial)], ['purple'] * 6)
        self.assertEqual([rarity for _, rarity in admission_cards(filtered)], ['purple'] * 3)
        for name in ('transfer_full', 'transfer_scrolled'):
            transfer = load_image(root / (name + '.png'))
            self.assertTrue(assets.PRISON_RELEASE_LIST.match(transfer, offset=OFFSET, similarity=0.92))
            self.assertFalse(assets.PRISON_ADMISSION_FILTER.match(transfer, offset=OFFSET))

    def test_admission_prioritizes_good_prisoners_and_fills_with_mild_trait(self):
        from module.resonance import assets, prison

        root = self.fixtures / 'prison_shots'
        empty = load_image(root / 'admission_empty.png')
        filtered = load_image(root / 'admission_filtered.png')
        strips = load_image(root / 'release_rarity_strips.png')
        blue = filtered.copy()
        for x, y in ((58, 221), (58, 401), (680, 221)):
            blue[y:y + 10, x:x + 90] = strips[24:34, 53:143]
        rainbow = blue.copy()
        rainbow[221:231, 680:770] = strips[:10, 53:143]
        self.assertEqual([rarity for _, rarity in prison.admission_cards(blue)], ['blue'] * 3)
        self.assertEqual([rarity for _, rarity in prison.admission_cards(rainbow)], ['blue', 'blue', 'rainbow'])

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = SimpleNamespace(image=empty, click_record_clear=Mock(), swipe=Mock())
        task.appear = lambda button, **kw: button.match(task.device.image, **kw)
        task.ui_ensure = Mock()
        task.wait_until_settled = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        trait_views = {'热情': [(blue, rainbow), (blue,)], '幽默': [(rainbow,)], '消极': [(filtered,)]}
        staged = []

        def set_filter(trait):
            pool = trait_views.get(trait)
            frames = pool.pop(0) if pool else (empty,)
            task.device.image = frames[0]
            task.device.swipe.side_effect = (lambda *a, **kw: setattr(task.device, 'image', frames[-1]))
            staged.append(trait)
            return True

        count = 129
        admitted = []

        def submit(candidates, residents):
            nonlocal count
            self.assertEqual(residents, (count, 132))
            self.assertEqual(len(candidates), 1)
            self.assertIn(dict((button.area, rarity) for button, rarity in
                               prison.admission_cards(task.device.image))[candidates[0].area], ('purple', 'rainbow'))
            admitted.append(staged[-1])
            count += 1
            return True

        task._filter_admission_trait = Mock(side_effect=set_filter)
        task._submit_admission = Mock(side_effect=submit)
        with patch.object(prison.ADMISSION_OCCUPANCY, 'ocr', side_effect=lambda _: '%d/132' % count):
            self.assertTrue(task.admit_local_prisoners((129, 132)))
        self.assertEqual(admitted, ['热情', '幽默', '消极'])
        self.assertEqual(staged, ['细致', '热情', '热情', '幽默', '幽默', '孤僻', '贪吃', '消极'])
        task.device.swipe.assert_called()

    def test_admission_filter_confirms_one_trait_only_after_highlight(self):
        from module.resonance import assets, prison

        root = self.fixtures / 'prison_shots'
        modal = load_image(root / 'admission_filter.png')
        chosen = modal.copy()
        x, y = prison.ADMISSION_FILTER_OPTIONS['冲动']
        chosen[y - 22:y - 16, x - 12:x + 12] = modal[170:176, 349:373]
        chosen[170:176, 349:373] = 25
        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = SimpleNamespace(image=load_image(root / 'admission_list.png'))

        def click(button):
            if button is assets.PRISON_ADMISSION_FILTER:
                task.device.image = modal
            elif button is assets.PRISON_ADMISSION_FILTER_CONFIRM:
                task.device.image = load_image(root / 'admission_filtered.png')
            else:
                self.assertEqual(button.button, (x - 35, y - 12, x + 35, y + 12))
                task.device.image = chosen

        task.device.click = Mock(side_effect=click)
        task.appear = lambda button, **kw: button.match(task.device.image, **kw)
        task.appear_then_click = lambda button, offset, **kw: (
            (task.device.click(button), True)[1] if task.appear(button, offset=offset) else False)
        task.wait_until_settled = lambda button, offset, **kw: task.appear(button, offset=offset)
        task.wait_until_still = Mock(return_value=True)
        task.loop = lambda **kw: [task.device.image]
        self.assertTrue(task._filter_admission_trait('冲动'))
        self.assertEqual([item[0][0].name for item in task.device.click.call_args_list], [
            assets.PRISON_ADMISSION_FILTER.name, 'PRISON_ADMISSION_FILTER_OPTION',
            assets.PRISON_ADMISSION_FILTER_CONFIRM.name,
        ])

    def test_admission_full_preserves_queue_until_a_place_opens(self):
        from module.resonance import prison

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.ui_ensure = Mock()
        task._filter_admission_trait = Mock()
        task.device = SimpleNamespace(image=None)
        for residents in ((132, 132), (133, 132)):
            self.assertFalse(task.admit_local_prisoners(residents))
        task.ui_ensure.assert_not_called()
        task._filter_admission_trait.assert_not_called()

    def test_admission_requires_matching_selection_count_before_confirming(self):
        from module.resonance import assets, prison

        image = load_image(self.fixtures / 'prison_shots' / 'admission_filtered.png')
        candidate = prison.admission_cards(image)[0][0]
        selected = image.copy()
        x1, y1, x2, y2 = candidate.area
        selected[y1:y2, x1:x2] = assets.TEMPLATE_PRISON_ADMISSION_SELECTED.image

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = SimpleNamespace(image=image, click=Mock())
        task.appear = lambda button, **kw: button.match(task.device.image, **kw)
        task.appear_then_click = Mock()
        task.loop = lambda **kw: [selected]
        with patch.object(prison, 'admission_selected_count', return_value=2):
            self.assertFalse(task._submit_admission([candidate], (131, 132)))
        task.device.click.assert_called_once_with(candidate)
        task.appear_then_click.assert_not_called()

    def test_disabled_prisoner_transport_skips_filter_and_dispatch(self):
        from module.resonance.prison import prisoner_transport_status

        root = self.fixtures / 'prison_shots'
        disabled = load_image(root / 'transfer_prisoners_disabled.png')
        enabled = load_image(root / 'release_transfer.png')
        self.assertEqual(prisoner_transport_status(disabled), 'disabled')
        self.assertEqual(prisoner_transport_status(enabled), 'enabled')
        self.assertIsNone(prisoner_transport_status(load_image(root / 'transfer_prisoners_modal.png')))

        task, _ = self._replay_prisoner_filter([])
        task.device.image = disabled
        task.loop = Mock(side_effect=AssertionError('disabled entry should never wait'))
        with patch('module.resonance.prison.logger') as logger:
            self.assertIsNone(task.release_common_prisoners())
            self.assertTrue(task._prison_release_disabled)
            self.assertFalse(task.transport_prisoners_from_city(
                '海角城', (131, 132), True))
            self.assertEqual(logger.info.call_count, 2)
            logger.warning.assert_not_called()
        task.device.click.assert_not_called()
        task.config.task_delay.assert_not_called()

    def test_disabled_station_does_not_lock_out_blue_release_elsewhere(self):
        from tempfile import TemporaryDirectory
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_state import load_prison_state

        disabled = load_image(self.fixtures / 'prison_shots' / 'transfer_prisoners_disabled.png')
        for transport_enabled in (True, False):
            with self.subTest(transport_enabled=transport_enabled), TemporaryDirectory() as temp, \
                    patch('module.resonance.prison_state.prison_state_path',
                          return_value=Path(temp) / 'state.json'), \
                    patch('module.resonance.prison.prisoner_maintenance_day', return_value='2026-12-11'):
                task = ResonancePrison.__new__(ResonancePrison)
                task.config = SimpleNamespace(
                    ResonancePrison_PrisonerFilter='blue',
                    ResonancePrison_TransportPrisoners=transport_enabled,
                    task_delay=Mock(),
                )
                task.device = SimpleNamespace(image=disabled, click=Mock(), swipe=Mock(), drag=Mock())
                task._state_name = 'prison-test'
                task.appear = lambda btn, **kw: btn.match(task.device.image, offset=kw.get('offset', (5, 5)))
                task.open_transfer_center = Mock(return_value=True)
                task.read_transfer_routes = Mock(return_value=({'汇流塔': (0, 350)}, True))
                task.transport_graduate_goods = Mock()

                task._run_transfer_center('汇流塔', (124, 132), False, False, 'auto')
                state = load_prison_state(task._state_name)
                self.assertNotIn('release', state.get('prisoner_maintenance', {}))
                self.assertIn('汇流塔', state.get('prisoner_transfer_empty_until', {}))

                task.release_common_prisoners = Mock(return_value=3)
                task.transport_prisoners_from_city = Mock(return_value=False)
                residents, _ = task._run_transfer_center('海角城', (124, 132), False, False, 'auto')
                task.release_common_prisoners.assert_called_once_with(retry_minutes=15)
                self.assertEqual(residents, (124, 132))
                state = load_prison_state(task._state_name)
                self.assertNotIn('release', state.get('prisoner_maintenance', {}))

    def test_raw_balance_tracks_confirmed_inputs_and_last_stock(self):
        from tempfile import TemporaryDirectory
        from module.resonance import prison_state
        from module.resonance.prison import ResonancePrison

        with TemporaryDirectory() as directory, patch.object(
                prison_state, 'prison_state_path', return_value=Path(directory) / 'prison.json'), patch(
                    'module.resonance.prison_state.time.time', return_value=1000):
            task = ResonancePrison.__new__(ResonancePrison)
            task._state_name = 'test'
            task._record_batch_materials('羊毛布料', [(0, 2)], output=3)
            inputs = task._observe_batch_stock('棉花枕头', [(20, 3), (48, 8), (0, 6)])
            self.assertEqual(inputs, {'棉花': 8, '绣线': 6})
            self.assertIsNone(task._observe_batch_stock('棉花枕头', [(12, 4)]))
            task._mark_workshop_started(0, '棉花枕头', 18, 'short', raw_inputs=inputs)
            task._mark_workshop_started(0, '纯棉布料', 10, 'short', raw_inputs={'棉花': 4})
            task._mark_workshop_started(1, '牛仔布', 10, 'short')
            task._mark_raw_started('plant', '棉花', 0, duration_minutes=60, speed=(16, 2))
            task._mark_raw_idle('sewing')
            state = prison_state.load_prison_state('test')

        self.assertEqual(prison_state.format_raw_balance({}), [])
        rows = {row['item']: row for row in prison_state.format_raw_balance(state, now=1100)}
        cotton = rows['棉花']
        self.assertEqual((cotton['stock'], cotton['supply'], cotton['demand'], cotton['net'], cotton['status']),
                         (48, 8, 8 / 3 + 2, 3.33, 'Surplus'))
        self.assertTrue(cotton['stock_time'] and cotton['line_time'])
        self.assertEqual((rows['绣线']['stock'], rows['绣线']['net'], rows['绣线']['status']), (0, -2, 'Deficit'))
        self.assertEqual((rows['亚麻']['supply'], rows['亚麻']['demand']), (0, None))
        self.assertEqual((rows['羊毛']['stock'], rows['羊毛']['supply']), (0, None))
        expired = {row['item']: row for row in prison_state.format_raw_balance(state, now=12000)}
        self.assertEqual((expired['棉花']['supply'], expired['棉花']['demand']), (None, 0))

    def _replay_prisoner_filter(self, steps):
        from unittest.mock import Mock
        from module.resonance.prison import ResonancePrison

        root = self.fixtures / 'prison_shots'
        transfer = load_image(root / 'release_transfer.png')
        steps = iter(steps)
        task = ResonancePrison.__new__(ResonancePrison)
        task.config = SimpleNamespace(task_delay=Mock())
        task.device = Mock(image=transfer)
        pending_frames = iter(())
        clock = SimpleNamespace(now=100.0)
        timer_patch = patch('module.base.timer.time', side_effect=lambda: clock.now)
        timer_patch.start()
        self.addCleanup(timer_patch.stop)

        def transition(name):
            nonlocal pending_frames
            action, image = next(steps)
            self.assertEqual(name, action)
            if isinstance(image, tuple):
                pending_frames = iter(image)
            else:
                pending_frames = iter(())
                task.device.image = image

        def frames(skip_first=False, timeout=4):
            for _ in range(int(timeout * 4)):
                clock.now += 0.25
                task.device.image = next(pending_frames, task.device.image)
                yield task.device.image

        task.device.click.side_effect = lambda button: transition(button.name)
        task.device.swipe.side_effect = lambda *args, **kwargs: transition('scroll')
        task.device.drag.side_effect = lambda *args, **kwargs: transition('scroll')
        task.loop = frames
        return task, steps

    def test_blue_release_uses_controlled_drag_outside_select_column(self):
        root = self.fixtures / 'prison_shots'
        transfer = load_image(root / 'release_transfer.png')
        protected = load_image(root / 'release_picker.png').copy()
        protected[411:575, 159:1122] = 0
        for method in ('minitouch', 'ADB'):
            with self.subTest(method=method):
                task, steps = self._replay_prisoner_filter([
                    ('PRISON_RELEASE_ENTRY', protected),
                    ('scroll', protected), ('scroll', protected),
                    ('PRISON_RELEASE_LIST', transfer),
                ])
                task.config.Emulator_ControlMethod = method
                self.assertEqual(task.release_common_prisoners(), 0)
                self.assertEqual(list(steps), [])
                if method == 'minitouch':
                    task.device.drag.assert_called_with(
                        (530, 450), (530, 270), segments=4, shake=(0, 0),
                        point_random=(0, 0, 0, 0), shake_random=(0, 0, 0, 0),
                        hold_duration=0.25, name='PRISON_RELEASE_SCROLL',
                    )
                    task.device.swipe.assert_not_called()
                else:
                    task.device.swipe.assert_called_with(
                        (530, 450), (530, 270), duration=0.7, name='PRISON_RELEASE_SCROLL',
                    )
                    task.device.drag.assert_not_called()

    def test_prisoner_filter_scrolls_and_rescans_after_each_release(self):
        from module.resonance import assets

        root = self.fixtures / 'prison_shots'
        transfer = load_image(root / 'release_transfer.png')
        mixed = load_image(root / 'release_picker.png')
        confirm = load_image(root / 'release_confirm.png')
        protected = mixed.copy()
        protected[411:575, 159:1122] = 0
        shifted = protected.copy()
        shifted[277:409, 160:637] = mixed[418:550, 645:1122]
        task, steps = self._replay_prisoner_filter([
            ('PRISON_RELEASE_ENTRY', protected), ('scroll', mixed),
            ('PRISON_RELEASE_CARD', confirm), ('PRISON_RELEASE_CONFIRM', shifted),
            ('PRISON_RELEASE_CARD', confirm), ('PRISON_RELEASE_CONFIRM', protected),
            ('scroll', protected), ('scroll', protected), ('PRISON_RELEASE_LIST', transfer),
        ])
        card_positions = []
        transition = task.device.click.side_effect

        def click(button):
            if button is assets.PRISON_RELEASE_CARD:
                card_positions.append(button.button[:2])
            transition(button)

        task.device.click.side_effect = click
        self.assertEqual(task.release_common_prisoners(), 2)
        self.assertEqual([y for _, y in card_positions], [512, 371])
        self.assertEqual(list(steps), [])
        task.config.task_delay.assert_not_called()

    def test_prisoner_filter_retries_confirmation_and_waits_for_refreshed_list(self):
        from module.base import timer

        root = self.fixtures / 'prison_shots'
        transfer = load_image(root / 'release_transfer.png')
        picker = load_image(root / 'release_picker.png')
        confirm = load_image(root / 'release_confirm.png')
        refreshed = picker.copy()
        refreshed[411:575, 159:1122] = 0
        fading = refreshed.copy()
        fading[470:533, 892:1022] = confirm[470:533, 892:1022]
        task, steps = self._replay_prisoner_filter([
            ('PRISON_RELEASE_ENTRY', picker),
            ('PRISON_RELEASE_CARD', (confirm, picker, confirm)),
            ('PRISON_RELEASE_CONFIRM', confirm),
            ('PRISON_RELEASE_CONFIRM', (fading,) * 4 + (picker,) * 4 + (refreshed,)),
            ('scroll', refreshed), ('scroll', refreshed), ('PRISON_RELEASE_LIST', transfer),
        ])
        click = task.device.click.side_effect
        clicks = {}

        def record(button):
            clicks.setdefault(button.name, []).append(timer.time())
            click(button)

        swipe = task.device.swipe.side_effect

        def scroll(*args, **kwargs):
            self.assertIs(task.device.image, refreshed)
            swipe(*args, **kwargs)

        task.device.click.side_effect = record
        task.device.swipe.side_effect = scroll
        self.assertEqual(task.release_common_prisoners(), 1)
        first, second = clicks['PRISON_RELEASE_CONFIRM']
        self.assertGreaterEqual(first - clicks['PRISON_RELEASE_CARD'][0], 1.25)
        self.assertGreaterEqual(second - first, 1.5)
        self.assertEqual(list(steps), [])
        task.config.task_delay.assert_not_called()

    def test_prisoner_filter_reports_a_stuck_confirmation_without_closing_the_list(self):
        from unittest.mock import call
        from module.exception import GameStuckError
        from module.resonance import assets

        root = self.fixtures / 'prison_shots'
        picker = load_image(root / 'release_picker.png')
        confirm = load_image(root / 'release_confirm.png')
        task, steps = self._replay_prisoner_filter([
            ('PRISON_RELEASE_ENTRY', picker), ('PRISON_RELEASE_CARD', confirm),
        ])
        click = task.device.click.side_effect

        def ignore_confirm(button):
            if button is not assets.PRISON_RELEASE_CONFIRM:
                click(button)

        task.device.click.side_effect = ignore_confirm
        with self.assertRaises(GameStuckError):
            task.release_common_prisoners()
        self.assertGreater(task.device.click.call_args_list.count(call(assets.PRISON_RELEASE_CONFIRM)), 1)
        task.device.swipe.assert_not_called()
        task.device.drag.assert_not_called()
        self.assertEqual(list(steps), [])
        task.config.task_delay.assert_not_called()

    def test_prisoner_filter_handles_empty_and_stops_on_unconfirmed_release(self):
        from module.exception import TaskFailed

        root = self.fixtures / 'prison_shots'
        transfer = load_image(root / 'release_transfer.png')
        picker = load_image(root / 'release_picker.png')
        confirm = load_image(root / 'release_confirm.png')
        dispatch = load_image(root / 'transfer_prisoners_confirm.png')
        empty = picker.copy()
        empty[136:575, 159:1122] = 0
        for steps in (
            [('PRISON_RELEASE_ENTRY', transfer)],
            [('PRISON_RELEASE_ENTRY', empty), ('scroll', empty), ('scroll', empty),
             ('PRISON_RELEASE_LIST', transfer)],
        ):
            task, remaining = self._replay_prisoner_filter(steps)
            with patch('module.resonance.prison.logger') as logger:
                self.assertEqual(task.release_common_prisoners(), None if len(steps) == 1 else 0)
            if len(steps) == 1:
                logger.warning.assert_called_once()
                logger.info.assert_not_called()
                task.device.swipe.assert_not_called()
                task.device.drag.assert_not_called()
            else:
                logger.warning.assert_not_called()
                logger.info.assert_called_once()
            self.assertEqual(list(remaining), [])
        for steps in (
            [('PRISON_RELEASE_ENTRY', picker), ('PRISON_RELEASE_CARD', dispatch)],
            [('PRISON_RELEASE_ENTRY', picker), ('PRISON_RELEASE_CARD', confirm), ('PRISON_RELEASE_CONFIRM', picker)],
        ):
            task, remaining = self._replay_prisoner_filter(steps)
            with self.assertRaises(TaskFailed):
                task.release_common_prisoners()
            task.config.task_delay.assert_called_once_with(minute=15)
            self.assertEqual(list(remaining), [])

    def test_prisoner_filter_task_option_and_resident_refresh(self):
        from module.resonance.prison import ResonancePrison

        with patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                patch('module.resonance.prison.RESIDENTS.ocr') as occupancy:
            for option, freight, count, wanted in (
                ('none', False, 132, False),
                ('blue', False, 132, False),
                ('blue', True, 130, False),
                ('blue', False, 130, True),
            ):
                with self.subTest(option=option, freight=freight, count=count):
                    task = ResonancePrison.__new__(ResonancePrison)
                    task.config = SimpleNamespace(
                        ResonancePrison_PrisonerFilter=option, ResonancePrison_WeeklyOrder=False,
                        ResonancePrison_DailyOrder=False, ResonancePrison_StartRaw=False,
                        ResonancePrison_Procure=False, task_delay=Mock(),
                    )
                    task.device = Mock()
                    for name in ('_clear_prison_overlay', 'collect_ready_raw', 'collect_workshop_products',
                                 'procure_materials', 'ui_ensure', 'ui_goto_main'):
                        setattr(task, name, Mock(return_value=False))
                    task.goto_prison = Mock(return_value=True)
                    task.get_current_city = Mock(return_value='岚心城')
                    events = Mock()
                    task._schedule_workshops = events.schedule
                    events.schedule.return_value = False, []
                    task.open_transfer_center = events.open
                    events.open.return_value = True
                    task.release_common_prisoners = events.release
                    events.release.return_value = 1
                    task.read_transfer_routes = events.routes
                    events.routes.return_value = {}, True
                    task.transport_prisoners_from_city = events.prisoners
                    events.prisoners.return_value = True
                    occupancy.reset_mock()
                    occupancy.return_value = f'{count}/132'
                    with patch('module.resonance.caravan.load_trade_state', return_value=freight):
                        task.run()
                    self.assertEqual(task.open_transfer_center.call_count, int(wanted))
                    self.assertEqual(task.transport_prisoners_from_city.call_count, int(wanted))
                    occupancy.assert_called_once()
                    task.ui_ensure.assert_not_called()
                    if wanted:
                        self.assertEqual([call[0] for call in events.method_calls],
                                         ['schedule', 'open', 'routes', 'release', 'routes', 'prisoners'])
                        task.transport_prisoners_from_city.assert_called_once_with('岚心城', (130, 132), True)
                        self.assertEqual(task._get_prison_state()['summary']['residents'], [130, 132])
                    else:
                        self.assertFalse(task._get_prison_state().get('prisoner_maintenance'))

    def test_prisoner_screening_repeats_across_cities_and_after_empty_cooldown(self):
        from datetime import datetime, timedelta
        from tempfile import TemporaryDirectory

        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_state import load_prison_state, prisoner_maintenance_day

        task = ResonancePrison.__new__(ResonancePrison)
        task.config = SimpleNamespace(ResonancePrison_PrisonerFilter='blue')
        task.device = SimpleNamespace()
        task._state_name = 'prison-test'
        task._get_prison_state()['prisoner_maintenance'] = {
            'release': '2026-12-07', 'transport': '2026-12-07', 'transport:岚心城': '2026-12-07',
        }
        task.open_transfer_center = Mock(return_value=True)
        task.release_common_prisoners = Mock(side_effect=[None, None, 0, 0, 0, 0, 0])
        task._prison_release_on_transfer_page = Mock(side_effect=[False, True])
        task.read_transfer_routes = Mock(return_value=({'岚心城': (0, 350)}, False))
        task.transport_prisoners_from_city = Mock(side_effect=[None, True, True, False, True, True])
        task.transport_graduate_goods = Mock()

        def visit(sell=False, city='岚心城', residents=(122, 132)):
            return task._run_transfer_center(city, residents, sell, False, 'auto')

        now = datetime(2026, 12, 8, 4, 59)
        with TemporaryDirectory() as temp, \
                patch('module.resonance.prison_state.prison_state_path', return_value=Path(temp) / 'state.json'), \
                patch('module.resonance.prison.time.time', side_effect=lambda: now.timestamp()), \
                patch('module.resonance.prison.prisoner_maintenance_day',
                      side_effect=lambda: prisoner_maintenance_day(now)):
            visit()
            task.read_transfer_routes.assert_called_once()
            task.transport_prisoners_from_city.assert_not_called()
            task.read_transfer_routes.return_value = {'岚心城': (0, 350)}, True
            visit()
            task.transport_prisoners_from_city.assert_called_once_with('岚心城', (122, 132), True)
            visit()
            self.assertNotIn('prisoner_transfer_empty_until', task._prison_state)
            visit(residents=(129, 132))
            self.assertEqual(task.open_transfer_center.call_count, 4)
            task.transport_prisoners_from_city.assert_called_with('岚心城', (129, 132), True)
            visit(residents=(132, 132))
            self.assertEqual(task.open_transfer_center.call_count, 4)
            self.assertEqual(task.release_common_prisoners.call_count, 4)
            self.assertEqual(task.transport_prisoners_from_city.call_count, 3)

            visit()
            self.assertEqual(task.transport_prisoners_from_city.call_count, 4)
            task._prison_state = load_prison_state(task._state_name)
            self.assertIn('岚心城', task._prison_state['prisoner_transfer_empty_until'])
            visit()
            self.assertEqual(task.open_transfer_center.call_count, 5)
            visit(sell=True)
            task.transport_graduate_goods.assert_called_once()
            self.assertEqual(task.transport_prisoners_from_city.call_count, 4)
            self.assertEqual(task.release_common_prisoners.call_count, 5)
            visit(city='海角城')
            self.assertEqual(task.transport_prisoners_from_city.call_count, 5)
            self.assertEqual(task.release_common_prisoners.call_count, 6)

            now += timedelta(minutes=15)
            visit()
            self.assertEqual(task.release_common_prisoners.call_count, 7)
            self.assertEqual(task.transport_prisoners_from_city.call_count, 6)
            self.assertEqual(task._prison_state['prisoner_maintenance']['release'], '2026-12-07')
            task.release_common_prisoners.reset_mock()
            task.transport_prisoners_from_city.reset_mock()
            task.transport_graduate_goods.reset_mock()
            task._prison_state['prisoner_maintenance'].clear()
            self.assertEqual(visit(sell=True, residents=(132, 132)), ((132, 132), False))
            task.release_common_prisoners.assert_not_called()
            task.transport_prisoners_from_city.assert_not_called()
            task.transport_graduate_goods.assert_called_once()

    def test_local_admission_resumes_after_same_day_release_before_scheduling(self):
        from module.resonance.prison import PRISON_CITY, ResonancePrison, page_resonance_prison
        from module.resonance.prison_state import empty_prison_state

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = Mock()
        task.config = SimpleNamespace(
            config_name='prison-test', task_delay=Mock(), ResonancePrison_Admit=True,
            ResonancePrison_WeeklyOrder=False, ResonancePrison_DailyOrder=False,
            ResonancePrison_Procure=False, ResonancePrison_StartRaw=False,
        )
        task.get_current_city = Mock(return_value=PRISON_CITY)
        task.goto_prison = Mock(return_value=True)
        task._clear_prison_overlay = Mock()
        task.handle_prison_daily_report = Mock(return_value=False)
        task.collect_ready_raw = Mock()
        task.collect_workshop_products = Mock(return_value=False)
        task.admit_local_prisoners = Mock(return_value=True)
        task.loop = Mock(return_value=[None])
        task.ui_goto_main = Mock()
        task.ui_ensure = Mock()
        task.open_transfer_center = Mock()
        task._schedule_workshops = Mock(return_value=(False, []))
        events = Mock()
        events.attach_mock(task.admit_local_prisoners, 'admit')
        events.attach_mock(task.ui_ensure, 'dashboard')
        events.attach_mock(task._schedule_workshops, 'schedule')
        state = empty_prison_state()
        state['prisoner_maintenance'] = {'full': '2026-12-08'}
        state['staff_arranged'] = {'0': {
            'day': '2026-12-08', 'residents': [132, 132], 'role': '剪',
            'leader_pref': 'none', 'rearrange': True, 'level': 27,
        }}

        def admit(_):
            self.assertNotIn('staff_arranged', state)
            return True

        task.admit_local_prisoners.side_effect = admit
        with patch('module.resonance.prison.load_prison_state', return_value=state), \
                patch('module.resonance.prison.save_prison_state'), \
                patch('module.resonance.prison.prisoner_maintenance_day', return_value='2026-12-08'), \
                patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                patch('module.resonance.prison.RESIDENTS.ocr', side_effect=['132/132', '130/132', '132/132']):
            task.run()
            task.run()

        self.assertEqual([call[0] for call in events.method_calls], ['schedule', 'admit', 'dashboard', 'schedule'])
        task.admit_local_prisoners.assert_called_once_with((130, 132))
        task.ui_ensure.assert_called_once_with(page_resonance_prison, skip_first_screenshot=False)
        task.open_transfer_center.assert_not_called()

    def test_modes_keep_level_60_construction_on_orders(self):
        from module.resonance.prison import GRADUATE_RECIPES, recipe_priority

        self.assertEqual(recipe_priority(26, True, ['牛仔布', '蕾丝花边'])[0], '牛仔布')
        self.assertEqual(recipe_priority(60, False, ['纯棉布料'])[0], '纯棉布料')
        self.assertEqual(recipe_priority(60, True, ['纯棉布料']), GRADUATE_RECIPES)

    def test_dashboard_and_production_from_original_screens(self):
        from module.resonance import assets
        from module.resonance.prison import LEVEL, RESIDENTS, ResonancePrison, prison_fraction, prison_number

        center = load_image(str(self.fixtures / 'prison_center.png'))
        self.assertTrue(assets.PRISON_CENTER.match(center, offset=(5, 5)))
        self.assertEqual(prison_number(LEVEL.ocr(center)), 26)
        self.assertEqual(prison_fraction(RESIDENTS.ocr(center)), (0, 132))

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(stuck_record_add=lambda _: None)
        for fixture, allowed in (('prison_preview.png', True), ('prison_shortage.png', False)):
            with self.subTest(fixture=fixture):
                task.device.image = load_image(str(self.fixtures / fixture))
                self.assertEqual(task.verify_batch(), allowed)

    def test_prison_business_entry_reaches_level_28_dashboard(self):
        from unittest.mock import Mock
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison, page_resonance_prison_hub
        from module.resonance.resonance_ui import ResonanceUI

        hub = load_image(str(self.fixtures / 'prison_business.png'))
        center = load_image(str(self.fixtures / 'prison_center_level_28.png'))
        self.assertTrue(assets.PRISON_HUB.match(hub, offset=(30, 30)))
        self.assertFalse(assets.ACTIVITY_LIMITED_TAB.match(hub, offset=(30, 30)))
        self.assertTrue(assets.PRISON_CENTER.match(center, offset=(5, 5)))

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock(image=hub)
        ui.interval_timer = {}
        self.assertIs(ui.ui_get_current_page(), page_resonance_prison_hub)

        frames = iter((hub, center, center))
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))
        self.assertTrue(ui.ui_ensure(page_resonance_prison, skip_first_screenshot=False))
        self.assertIs(ui.ui_current, page_resonance_prison)
        ui.device.click.assert_called_once_with(assets.PRISON_ENTER)

    def test_stock_and_warehouse_guards(self):
        from module.resonance.prison import order_is_deliverable, raw_fits_warehouse

        self.assertTrue(order_is_deliverable(60, 60, '交付订单'))
        self.assertFalse(order_is_deliverable(60, 59, '交付订单'))
        self.assertFalse(order_is_deliverable(60, 60, '物资不足'))
        self.assertFalse(order_is_deliverable(60, None, '交付订单'))
        self.assertTrue(raw_fits_warehouse((90, 100), '8+2'))
        self.assertFalse(raw_fits_warehouse((90, 100), '8+3'))
        self.assertFalse(raw_fits_warehouse((90, 100), '8+?'))

    def test_workshop_collect_only_targets_collection(self):
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=load_image(str(self.fixtures / 'prison_preview.png')))
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr',
                   side_effect=[['车间编辑', '生产', '全部加速'], ['车间编辑', '生产', '一键领取']]):
            self.assertIsNone(task.workshop_collection_button())
            self.assertEqual(task.workshop_collection_button().name, 'PRISON_COLLECT_PRODUCTS')

    def test_workshop_actions_ready_requires_full_label_and_collect_waits_fade_in(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['辑', '', '']):
            self.assertFalse(ResonancePrison._workshop_actions_non_empty(image))
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['车', '辑', '', '']):
            self.assertFalse(ResonancePrison._workshop_actions_non_empty(image))
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['编辑', '', '绒取']):
            self.assertTrue(ResonancePrison._workshop_actions_non_empty(image))

        task = ResonancePrison.__new__(ResonancePrison)
        clicks = []
        task.device = SimpleNamespace(
            image=image,
            screenshot=lambda: None,
            click=lambda button: clicks.append(button.name),
        )
        task.open_first_workshop = lambda index=0: True
        task.handle_workshop_medical = lambda: False
        task.workshop_collection_button = Mock(
            side_effect=[None, assets.PRISON_WORKSHOP_EDIT, None],
        )
        task.loop = lambda **kwargs: iter([0])
        task.ui_page_appear = lambda page, **kwargs: True
        task.appear_then_click = lambda *args, **kwargs: False
        task.handle_reward_popup = lambda: False
        task._mark_workshop_idle = lambda *args, **kwargs: None

        self.assertTrue(task.collect_workshop_products(0))
        self.assertEqual(clicks, ['PRISON_WORKSHOP_EDIT'])

    def test_workshop2_screenshot_detects_collection_after_render(self):
        import numpy as np
        from PIL import Image
        from module.resonance.prison import ResonancePrison

        path = 'screenshots/resonance/workshop2_20261219.png'
        if not os.path.exists(path):
            return
        image = np.array(Image.open(path).convert('RGB'))
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=image)
        self.assertTrue(ResonancePrison._workshop_actions_non_empty(image))
        self.assertEqual(task.workshop_collection_button().name, 'PRISON_COLLECT_PRODUCTS')

    def test_production_screenshot_finds_all_idle_workers(self):
        import numpy as np
        from PIL import Image
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        path = 'screenshots/resonance/workshop_production_20261220.png'
        if not os.path.exists(path):
            return
        state = {'selected': 0}
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(
            image=np.array(Image.open(path).convert('RGB')),
            click=lambda button: state.__setitem__('selected', state['selected'] + 1),
            screenshot=lambda: None,
        )
        task.appear = lambda btn, **kw: btn is assets.PRISON_PRODUCTION
        task.loop = lambda **kw: range(1)
        task._selected_workers = lambda image: (state['selected'], 18)
        picked = task.choose_idle_workers()
        self.assertEqual(len(picked), 14)
        self.assertEqual(state['selected'], 14)

    def test_prison_plan_rules(self):
        from module.resonance.prison_plan import (
            WeeklyOrder, choose_weekly_orders, expand_recipe_chain,
            material_deficits, move_for_claim, order_prisoner_candidates, reserve_orders,
            resolve_raw_needs, weekly_quantity,
        )

        accepted = WeeklyOrder('纯棉布料', stock=150, progress=60, total=1200, step=60, accepted=True)
        full_ready = WeeklyOrder('牛仔布', stock=600, progress=0, total=600, step=60, accepted=False)
        milestone_ready = WeeklyOrder('纯棉T恤', stock=130, progress=0, total=1200, step=60, accepted=False)
        non_leveling = WeeklyOrder('天鹅绒椅披', stock=180, progress=0, total=1200, step=60, accepted=False)

        self.assertEqual(weekly_quantity(accepted), 120)
        self.assertEqual(weekly_quantity(accepted, reserve=40), 60)
        self.assertEqual(reserve_orders([accepted, full_ready]), {'纯棉布料': 1140})

        chosen = choose_weekly_orders([accepted, full_ready, milestone_ready, non_leveling], 2, {})
        self.assertEqual([o.name for o in chosen], ['牛仔布', '纯棉T恤'])
        self.assertEqual([o.name for o in choose_weekly_orders([full_ready, milestone_ready], 2, {}, leveling_only=False)], ['牛仔布'])

        self.assertEqual(material_deficits('纯棉T恤', [(5, 10), (2, 1)]), {'纯棉布料': 5})
        self.assertEqual(
            resolve_raw_needs({'纯棉T恤': 5, '蕾丝连衣裙': 3}),
            {'棉花': 1, '绣线': 2, '亚麻': 2, '缝纫工具包': 3},
        )
        chain = expand_recipe_chain(('纯棉T恤', '牛仔裤'))
        self.assertEqual(chain[:2], ('纯棉T恤', '牛仔裤'))
        self.assertIn('纯棉布料', chain)
        self.assertIn('牛仔布', chain)

        self.assertEqual(move_for_claim((1056, 1100), 100, (125, 1100), 210, 0), 56)
        self.assertEqual(move_for_claim((1056, 1100), 100, (125, 1100), 40, 10), 30)
        self.assertEqual(move_for_claim((1056, 1100), 40, (125, 1100), 210, 0), 0)


        ordered_mfg = order_prisoner_candidates([
            ('懒惰', True, 10, 'lazy'),
            ('冲动', True, 12, 'bad1'),
            ('细致', False, 8, 'good1'),
            ('贪吃', False, 10, 'bad2'),
            ('热情', True, 9, 'good2'),
        ], raw=False)
        self.assertEqual(ordered_mfg, ['good1', 'bad2', 'good2', 'bad1'])
        ordered_raw = order_prisoner_candidates([
            ('懒惰', True, 10, 'lazy'),
            ('细致', True, 8, 'good1'),
        ], raw=True)
        self.assertEqual(ordered_raw, ['lazy', 'good1'])

    def test_run_defers_when_passenger_checkpoint_active(self):
        from module.resonance.prison import ResonancePrison

        for key in ('formation', 'target', 'action'):
            with self.subTest(key=key):
                task = ResonancePrison.__new__(ResonancePrison)
                delays = []
                task.config = SimpleNamespace(config_name='ut', task_delay=lambda **kw: delays.append(kw))
                task.goto_prison = lambda: self.fail('should not enter prison when passenger active')
                with patch('module.resonance.passenger_state.passenger_state', return_value={key: True}):
                    task.run()
                self.assertEqual(delays, [{'minute': 15}])

    def test_accept_weekly_guards_unowned_recipe(self):
        from itertools import count
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        for modal_text, require_owned, expected in (
            ('订单一经选择无法撤销（列车长未拥有此订单的配方）', True, False),
            ('订单一经选择无法撤销（列车长未拥有此订单的配方）', False, True),
            ('订单一经选择无法撤销', True, True),
        ):
            with self.subTest(modal_text=modal_text, require_owned=require_owned):
                task = ResonancePrison.__new__(ResonancePrison)
                task.interval_timer = {}
                task.device = SimpleNamespace(image=None, screenshot=lambda: None)
                clicked = []

                def fake_appear(btn, **kw):
                    if btn is assets.PRISON_WEEKLY:
                        return any(b in clicked for b in (
                            assets.PRISON_WEEKLY_ACCEPT_CONFIRM, assets.PRISON_WEEKLY_ACCEPT_CANCEL,
                        ))
                    return btn is assets.PRISON_WEEKLY_ACCEPT_CHECK

                task.appear_then_click = lambda btn, **kw: (clicked.append(btn), True)[1]
                task.wait_until_appear = lambda btn, **kw: True
                task.appear = fake_appear
                with patch('module.resonance.prison.WEEKLY_MODAL_TEXT.ocr', return_value=modal_text), \
                        patch('module.base.timer.time', side_effect=count(100, 0.5)):
                    self.assertEqual(task.accept_weekly(require_owned=require_owned), expected)
                if expected:
                    self.assertIn(assets.PRISON_WEEKLY_ACCEPT_CONFIRM, clicked)
                else:
                    self.assertIn(assets.PRISON_WEEKLY_ACCEPT_CANCEL, clicked)

    def test_accept_weekly_matches_centered_owned_modal(self):
        from itertools import count
        from module.resonance import assets
        from module.resonance.prison import OFFSET, ResonancePrison, WEEKLY_ACCEPT_CHECK_OFFSET

        live_dir = self.fixtures / 'prison_shots'
        open_img = load_image(str(live_dir / 'weekly_open.png'))
        unowned_img = load_image(str(live_dir / 'weekly_accept_modal.png'))
        owned_img = load_image(str(live_dir / 'weekly_accept_modal_owned.png'))
        after_img = load_image(str(live_dir / 'weekly_after.png'))
        # Simulate mid-animation modal frame: text is already visible while confirm button has not settled yet.
        anim_img = owned_img.copy()
        anim_img[470:535, 890:1025] = 0

        self.assertTrue(assets.PRISON_WEEKLY_ACCEPT_CHECK.match(unowned_img, offset=WEEKLY_ACCEPT_CHECK_OFFSET))
        self.assertTrue(assets.PRISON_WEEKLY_ACCEPT_CHECK.match(owned_img, offset=WEEKLY_ACCEPT_CHECK_OFFSET))
        self.assertTrue(assets.PRISON_WEEKLY_ACCEPT_CHECK.match(anim_img, offset=WEEKLY_ACCEPT_CHECK_OFFSET))
        self.assertFalse(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.match(anim_img, offset=OFFSET))
        self.assertFalse(assets.PRISON_WEEKLY_ACCEPT_CHECK.match(open_img, offset=WEEKLY_ACCEPT_CHECK_OFFSET))
        self.assertFalse(assets.PRISON_WEEKLY.match(owned_img, offset=OFFSET))

        for first_modal_img, settled_modal_img, expected_ok, expected_clicks in (
            (unowned_img, unowned_img, False, ['PRISON_WEEKLY_ACCEPT', 'PRISON_WEEKLY_ACCEPT_CANCEL']),
            (owned_img, owned_img, True, ['PRISON_WEEKLY_ACCEPT', 'PRISON_WEEKLY_ACCEPT_CONFIRM']),
            (anim_img, owned_img, True, ['PRISON_WEEKLY_ACCEPT', 'PRISON_WEEKLY_ACCEPT_CONFIRM']),
        ):
            clicks = []
            task = ResonancePrison.__new__(ResonancePrison)
            task.interval_timer = {}

            def fake_click(btn):
                clicks.append(btn.name)
                if btn is assets.PRISON_WEEKLY_ACCEPT:
                    task.device.image = first_modal_img
                elif btn is assets.PRISON_WEEKLY_ACCEPT_CANCEL:
                    task.device.image = open_img
                elif btn is assets.PRISON_WEEKLY_ACCEPT_CONFIRM:
                    task.device.image = after_img

            def fake_screenshot():
                if task.device.image is anim_img:
                    task.device.image = settled_modal_img

            task.device = SimpleNamespace(
                image=open_img, click=fake_click, screenshot=fake_screenshot,
                stuck_record_add=lambda *a, **kw: None, stuck_record_clear=lambda *a, **kw: None,
            )
            with patch('module.base.timer.time', side_effect=count(100, 0.5)):
                self.assertEqual(task.accept_weekly(require_owned=True), expected_ok)
            self.assertEqual(clicks, expected_clicks)

    def test_open_first_workshop_marks_missing_cleanly(self):
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=load_image(str(self.fixtures / 'prison_center.png')))
        task.ui_ensure = lambda *a, **kw: True
        with patch.object(assets.TEMPLATE_PRISON_WORKSHOP_LABEL, 'match_multi', return_value=[]):
            self.assertFalse(task.open_first_workshop(0))
        self.assertTrue(task._workshop_missing)

    def test_maintain_raw_workshops_backs_out_without_ui_ensure_raw(self):
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison_raw
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task._material_needs = {'棉花': 10}
        task.device = SimpleNamespace(image=load_image(str(self.fixtures / 'prison_center.png')),
                                      click=lambda btn: None, screenshot=lambda: None)
        task.raw_room = lambda cat: cat == 'plant'
        task.select_raw_recipe = lambda mat: True
        task.fill_team_picker = Mock(return_value=False)
        task.start_raw_batch = lambda mat: False
        task.wait_until_appear = lambda *a, **kw: True
        task.loop = lambda **kw: [0, 1]

        def fail_raw_ui_ensure(page, **kw):
            if page is page_resonance_prison_raw:
                raise AssertionError('must not ui_ensure page_resonance_prison_raw')
            return True

        task.ui_ensure = fail_raw_ui_ensure
        backed = []

        def fake_appear(btn, **kw):
            return btn is assets.PRISON_RAW and bool(backed)

        def fake_appear_then_click(btn, **kw):
            if btn is assets.PRISON_RAW_SELECT_TEAM:
                return True
            if btn is assets.OP_BACK:
                backed.append(btn)
                return True
            return False

        task.appear = fake_appear
        task.appear_then_click = fake_appear_then_click
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='0/9'), \
                patch('module.resonance.prison.RAW_START.ocr', return_value='开始生产'):
            self.assertFalse(task.maintain_raw_workshops())
        self.assertEqual(backed, [assets.OP_BACK])

    def test_batch_materials_reads_red_shortage_fractions(self):
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=load_image(str(self.fixtures / 'prison_shortage.png')))
        self.assertEqual(task.batch_materials(), [(18, 2), (0, 2)])

    def test_read_raw_amount_appends_orange_bonus(self):
        import numpy as np
        from module.resonance.prison import read_raw_amount

        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch('module.resonance.prison.RAW_AMOUNT.ocr', return_value='1168'), \
                patch('module.resonance.prison.RAW_BONUS.ocr', return_value='+102'):
            self.assertEqual(read_raw_amount(img), '1168')
            img[335:345, 250:255] = (240, 150, 40)
            self.assertEqual(read_raw_amount(img), '1168+102')

        local_raw = Path(__file__).resolve().parent.parent / 'screenshots' / 'resonance' / 'prison-live' / 'local_raw.png'
        if local_raw.exists():
            self.assertEqual(read_raw_amount(load_image(str(local_raw))), '1168+102')

    def test_start_batch_skips_worker_popping_on_zero_material_and_names_slots(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison, prison_button

        task = ResonancePrison.__new__(ResonancePrison)
        task._material_needs = {}
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
        clicked = []
        selected_counts = iter([(0, 18), (1, 18), (2, 18), (2, 18)])
        task.device.click = lambda btn: clicked.append(btn.name)
        task.appear = lambda btn, **kw: btn is assets.PRISON_PRODUCTION
        task.loop = lambda **kw: range(3)
        task._selected_workers = lambda image: next(selected_counts, (2, 18))

        empty_calls = {'n': 0}

        def fake_match_empty(region):
            idx = empty_calls['n']
            empty_calls['n'] += 1
            return (0.2 if idx < 2 else 0.99, None)

        idle_calls = {'n': 0}

        def fake_match_idle_seq(badge):
            idx = idle_calls['n']
            idle_calls['n'] += 1
            return (0.95 if idx < 2 else 0.2, None)

        with patch.object(assets.TEMPLATE_PRISON_MACHINE_EMPTY, 'match_result', side_effect=fake_match_empty), \
                patch.object(assets.TEMPLATE_PRISON_IDLE, 'match_result', side_effect=fake_match_idle_seq):
            picked = task.choose_idle_workers()
        self.assertEqual([btn.name for btn in picked], ['PRISON_IDLE_WORKER_0_0', 'PRISON_IDLE_WORKER_0_1'])
        self.assertEqual(clicked, ['PRISON_IDLE_WORKER_0_0', 'PRISON_IDLE_WORKER_0_1'])

        task2 = ResonancePrison.__new__(ResonancePrison)
        task2._material_needs = {}
        popped_clicks = []
        task2.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8),
                                       click=lambda btn: popped_clicks.append(btn.name), screenshot=lambda: None)
        task2.open_first_workshop = lambda index=0: True
        task2.workshop_collection_button = lambda: None
        task2.loop = lambda **kw: [0]
        task2.ui_page_appear = lambda *a, **kw: True
        task2.ui_ensure = lambda *a, **kw: True
        task2.appear = lambda btn, **kw: True
        task2.choose_idle_workers = lambda limit=None: [
            prison_button('PRISON_IDLE_WORKER_0_0', (1, 1, 2, 2)),
            prison_button('PRISON_IDLE_WORKER_0_1', (3, 3, 4, 4)),
        ]
        recipes_seen = []
        task2.select_recipe = lambda pref: (recipes_seen.append(pref), pref[0] if pref else None)[1]
        task2.verify_batch = lambda: False
        task2.batch_materials = lambda: [(0, 6), (2, 2)]
        task2._selected_workers = lambda image: (2, 18)

        self.assertFalse(task2.start_batch(('纯棉T恤',), staff=False))
        self.assertEqual(popped_clicks, [])
        self.assertEqual(task2._material_needs.get('纯棉布料'), 6)
        self.assertEqual(recipes_seen, [('纯棉T恤',)])

    def test_workshops_share_confirmed_shortages_but_keep_local_failures_retryable(self):
        from module.resonance import prison

        for counters, short_verified, blocked in (
                ([(0, 8)], True, True), ([(1, 4)], True, True),
                ([(1, 8)], True, False), ([(0, 8)], False, False), ([(2, 4)], True, False)):
            with self.subTest(counters=counters, short_verified=short_verified):
                task = prison.ResonancePrison.__new__(prison.ResonancePrison)
                task.config = SimpleNamespace(ResonancePrison_BatchDuration='short')
                task.device = Mock(image=None)
                task._material_needs = {}
                task._abundant_materials = set()
                task._recipe_ratios = {}
                task._known_stock = {}
                task._planned_product = 0
                task._idle_workshops = set()
                task.open_first_workshop = Mock(return_value=True)
                task.handle_workshop_medical = Mock()
                task.workshop_collection_button = Mock(return_value=None)
                task.loop = lambda **kw: [None]
                task.ui_page_appear = Mock(return_value=True)
                task.choose_idle_workers = Mock(return_value=[Mock(), Mock()])
                task._selected_workers = Mock(return_value=(2, 18))
                task._select_duration_tier = Mock(return_value=short_verified)
                task.appear_then_click = Mock(return_value=True)
                task.wait_until_appear = Mock(return_value=True)
                attempted = []
                selected = None

                def select(preferred):
                    nonlocal selected
                    index = task.open_first_workshop.call_args[0][0]
                    selected = preferred[0]
                    attempted.append((index, selected))
                    if selected == '纯棉布料' and index < 2:
                        return None
                    return selected

                task.select_recipe = select
                task.batch_materials = lambda: counters if selected == '牛仔布' else [(20, 4)]
                task.verify_batch = lambda: selected == '纯棉布料'
                with patch.object(prison.PRODUCT_WAREHOUSE, 'ocr',
                                  side_effect=lambda *_: '200/200' if selected == '牛仔布' else '20/200'), \
                        patch.object(prison.OUTPUT, 'ocr', return_value='20'), \
                        patch.object(prison.BATCH_POWER, 'ocr', return_value='5'), \
                        patch.object(prison, '_read_power', return_value=(30, 100)):
                    first = task._schedule_workshops(
                        range(2), ('牛仔布',), {'牛仔布': 20}, False, False, False, False, [],
                    )
                    indices_opened = [args[0][0] for args in task.open_first_workshop.call_args_list]
                    remaining = task._schedule_workshops(
                        range(2, 6), ('牛仔布', '纯棉布料'), {'牛仔布': 20, '纯棉布料': 20},
                        False, False, False, False, [],
                    )
                self.assertEqual(first, (False, []))
                self.assertTrue(remaining[0])
                self.assertEqual(indices_opened, [0] if blocked else [0, 1])
                self.assertEqual([i for i, name in attempted if name == '牛仔布'],
                                 [0] if blocked else list(range(6)))
                self.assertIn((2, '纯棉布料'), attempted)

    def test_prison_run_collects_untracked_raw_first_and_retries_only_after_delivery(self):
        import numpy as np
        from module.resonance import prison

        for refill in ('none', 'raw', 'procurement'):
            with self.subTest(refill=refill):
                task = prison.ResonancePrison.__new__(prison.ResonancePrison)
                task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
                task.config = SimpleNamespace(config_name='', task_delay=Mock())
                events = []
                task._clear_prison_overlay = Mock()
                task.goto_prison = Mock(return_value=True)
                task.get_current_city = Mock(return_value='云岫桥基地')
                task.ui_goto_main = Mock()
                task.ui_ensure = Mock()
                task.wait_until_still = Mock()
                task.appear = lambda button, **kw: button is prison.assets.PRISON_RAW_CLAIM
                task.raw_room = lambda category: category == 'sewing'
                task._claim_current_raw_room = lambda category: events.append(('raw_claim', category)) or True
                def weekly(*args, **kwargs):
                    events.append('weekly')
                    task._weekly_deficits = {'法兰绒': 6}
                    return {'法兰绒': 20, '粗羊毛': 50}

                task.handle_weekly_orders = weekly
                task.collect_workshop_products = lambda i: events.append(('collect', i)) or i < 5
                task.deliver_daily_orders = lambda *a, **kw: events.append('daily') or ['牛仔裤']
                task.open_transfer_center = Mock()

                def schedule(indices, preferred, demands, *args):
                    events.append(('schedule', list(indices), set(task._unbuildable_recipes)))
                    self.assertEqual(demands, {'法兰绒': 6, '牛仔裤': 1})
                    task._unbuildable_recipes.add('法兰绒')
                    task._idle_workshops.add(2)
                    return False, []

                def procure(reserved, spend):
                    self.assertEqual(reserved, {'法兰绒': 20, '粗羊毛': 50})
                    events.append(('procure', spend))
                    task._claimed_procurement = refill == 'procurement'
                    return spend

                def maintain(staff):
                    events.append('maintain')
                    task._claimed_raw_during_maintain = refill == 'raw'
                    return True

                task._schedule_workshops = schedule
                task.procure_materials = procure
                task.maintain_raw_workshops = maintain
                with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                        patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                        patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                        patch.object(prison.LEVEL, 'ocr', return_value='27'), \
                        patch.object(prison.RESIDENTS, 'ocr', return_value='100/132'), \
                        patch.object(prison.assets.TEMPLATE_PRISON_RAW_READY, 'match_multi', return_value=[]), \
                        patch.object(prison, 'read_raw_amount', return_value='14'), \
                        patch.object(prison, '_raw_is_running', return_value=True):
                    task.run()

                expected = [('raw_claim', 'sewing')]
                expected.extend(('collect', i) for i in range(6))
                expected.extend(['weekly', 'daily', ('schedule', list(range(6)), set()), ('procure', True), 'maintain'])
                if refill != 'none':
                    expected.append(('schedule', [2], set()))
                self.assertEqual(events, expected)
                task.open_transfer_center.assert_not_called()

    def test_raw_room_finds_left_shifted_label_without_panning_again(self):
        import numpy as np
        from module.resonance import prison

        label = prison.assets.TEMPLATE_PRISON_RAW_SEWING.image
        height, width = label.shape[:2]
        x, y = 331, 570
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        image[y:y + height, x:x + width] = label
        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = Mock(image=image)
        task.ui_ensure = Mock()
        task.loop = lambda **kwargs: [image]
        task.appear = lambda button, **kwargs: button in (prison.assets.PRISON_CENTER, prison.assets.PRISON_RAW)
        self.assertTrue(task.raw_room('sewing'))
        self.assertEqual(task.device.click.call_args[0][0].area, (x, y, x + width, y + height))
        task.device.swipe.assert_not_called()

    def test_procurement_only_reports_confirmed_stock_gain(self):
        import numpy as np
        from module.resonance import prison

        for received in (False, True):
            with self.subTest(received=received):
                task = prison.ResonancePrison.__new__(prison.ResonancePrison)
                task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
                task._material_needs = {}
                task._get_prison_state()['procurement_pending'] = ['棉花']
                task._procurement_name = Mock(return_value='棉花')
                task.ui_ensure = Mock()
                task.wait_until_still = Mock()
                task.loop = lambda **kw: range(3)
                task.appear = Mock(return_value=True)
                task.appear_then_click = Mock(return_value=False)
                task.handle_reward_popup = Mock(return_value=False)
                button = Mock()
                task.procurement_cards = lambda _: [] if task.device.click.called else [(800, button)]

                def stock(_):
                    return '20/100' if received and task.device.click.called else '10/100'

                with patch.object(prison.PROCURE_CAPACITY, 'ocr', side_effect=stock), \
                        patch.object(prison.PROCURE_AMOUNT, 'ocr', return_value=['10']):
                    self.assertFalse(task.procure_materials({}, spend=False))
                task.device.click.assert_called_once_with(button)
                self.assertEqual(task._claimed_procurement, received)
                self.assertEqual(task._get_prison_state()['procurement_pending'], [] if received else ['棉花'])

    def test_procurement_scans_after_scroll_with_animated_header(self):
        import numpy as np
        from module.resonance import prison

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task._material_needs = {'羊毛': 60}
        task.ui_ensure = Mock()
        task.loop = lambda **kw: range(1)
        task.appear = lambda button, **kw: button is prison.assets.PRISON_PROCURE
        task._procurement_name = Mock(return_value='羊毛')
        ready, buy = Mock(), Mock()
        task.verify_procurement_claim = Mock(return_value=True)
        task.verify_procurement_start = Mock(return_value=True)

        def screenshot():
            image = task.device.image.copy()
            image[93:105, 600:1246] = 255 - image[93:105, 600:1246]
            image[642:694, 590:1263] = 100
            image[546:610, 764:824] = np.arange(60, dtype=np.uint8)[None, :, None]
            task.device.image = image

        def cards(template):
            if not task.device.image[650, 600, 0]:
                return []
            if template is prison.assets.TEMPLATE_PRISON_PROCURE_READY:
                return [(892, ready)] if not task.verify_procurement_claim.called else []
            return [(892, buy)] if not task.verify_procurement_start.called else []

        task.device.screenshot.side_effect = screenshot
        task.procurement_cards = cards
        with patch.object(prison.PROCURE_CAPACITY, 'ocr', return_value='100/1350'), \
                patch.object(prison.PROCURE_AMOUNT, 'ocr', return_value=['60']), \
                patch.object(prison.PROCURE_COUNT, 'ocr', return_value=['60/61']):
            self.assertTrue(task.procure_materials({}))
        self.assertTrue(task._claimed_procurement)
        self.assertEqual([call[0][0] for call in task.device.click.call_args_list], [ready, buy])
        self.assertEqual(task.device.swipe.call_count, 2)

    def test_procurement_wool_zero_stock_requires_sheep(self):
        import numpy as np
        from module.resonance import prison

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        image[546:610, 764:824] = np.arange(60, dtype=np.uint8)[None, :, None]
        task.device = Mock(image=image)
        task._material_needs = {'羊毛': 60}
        task._procurement_name = Mock(return_value='羊毛')

        with patch.object(prison.PROCURE_AMOUNT, 'ocr', return_value=['60']), \
                patch.object(prison.PROCURE_COUNT, 'ocr', side_effect=[['60/0'], ['60/60'], ['60/60']]), \
                patch.object(prison.logger, 'info') as info:
            self.assertFalse(task.procurement_fits(892, (100, 1350), {}))
            info.assert_called_once_with('采购 %s 缺少 %s（需要 %s，持有 %s）', '羊毛', '绵羊', 60, 0)
            self.assertFalse(task.procurement_fits(892, (100, 1350), {'绵羊': 1}))
            self.assertTrue(task.procurement_fits(892, (100, 1350), {}))

    def test_fill_team_picker_handles_delayed_counter_and_confirms(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=np.full((720, 1280, 3), 200, dtype=np.uint8))
        clicked = []
        task.device.click = lambda btn: clicked.append(btn.name)
        task.loop = lambda **kw: [0, 1]
        task.appear = lambda btn, **kw: btn is assets.PRISON_TEAM_SELECT
        task.appear_then_click = lambda btn, **kw: (clicked.append(btn.name), True)[1]
        picked_seq = iter(['0/18', '0/18', '1/18'])
        with patch('module.resonance.prison.PICKED_TEAM.ocr', side_effect=lambda *a, **kw: next(picked_seq)), \
                patch('module.resonance.prison.CARD_STATUS.ocr', return_value=['空闲']), \
                patch('module.resonance.prison.CARD_DAYS.ocr', return_value=['7']), \
                patch('module.resonance.prison.CARD_ROLE.ocr', return_value=['剪裁']), \
                patch('module.resonance.prison.CARD_TRAIT.ocr', return_value=['细致']):
            self.assertTrue(task.fill_team_picker(1))
        self.assertIn('PRISON_TEAM_MEMBER_0', clicked)
        self.assertIn(assets.PRISON_TEAM_CONFIRM.name, clicked)

    def test_raw_picker_verifies_last_worker_against_workshop_capacity(self):
        from module.resonance import assets, prison

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = SimpleNamespace(image=Mock(), click=Mock(), swipe=Mock())
        task.loop = Mock(return_value=[None] * 4)
        task.appear = Mock(return_value=True)
        task.appear_then_click = Mock(return_value=True)
        task._read_picker_card = Mock(return_value={
            'trait': '细致', 'role_match': False, 'days': 7, 'area': (28, 85, 214, 292),
        })
        with patch.object(prison, 'find_picker_rows', return_value=[85]), \
                patch.object(prison.PICKED_TEAM, 'ocr', side_effect=['9/10', '10/1', '10/11', '9/10', '10/10']):
            self.assertTrue(task.fill_team_picker(10, raw=True, capacity=10))
        task.device.click.assert_called_once()
        task.device.swipe.assert_not_called()
        task.appear_then_click.assert_called_once_with(assets.PRISON_TEAM_CONFIRM, offset=prison.OFFSET, interval=2)

        task.device.click.reset_mock()
        task.appear_then_click.reset_mock()
        with patch.object(prison, 'find_picker_rows', return_value=[85]), \
                patch.object(prison.PICKED_TEAM, 'ocr', side_effect=['9/10'] + ['10/11'] * 4):
            self.assertFalse(task.fill_team_picker(10, raw=True, capacity=10))
        task.device.click.assert_called_once()
        task.device.swipe.assert_not_called()
        task.appear_then_click.assert_not_called()
        self.assertFalse(getattr(task, '_picker_exhausted_raw', False))

        task.device.click.reset_mock()
        with patch.object(prison.PICKED_TEAM, 'ocr', return_value='0/1'):
            self.assertFalse(task.fill_team_picker(10, raw=True, capacity=10))
        task.device.click.assert_not_called()

    def test_picked_team_ocr_includes_fifth_digit_position(self):
        import numpy as np

        from module.resonance.prison import PICKED_TEAM

        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        # Original picker glyphs arranged as 10/10 so the last glyph crosses x=230.
        image[654:686, 173:256] = load_image(self.fixtures / 'prison_shots' / 'picker_counter_10_of_10.png')
        self.assertEqual(PICKED_TEAM.ocr(image), '10/10')

    def test_picker_rewind_only_removes_settled_gestures_from_click_guard(self):
        from collections import deque

        import numpy as np

        from module.device.device import Device
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = device = Device.__new__(Device)
        device.click_record = deque(['PRISON_SEAT_ADD'], maxlen=15)
        device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        device.image[85:292, 28:214] = 180
        device.stuck_record_clear = Mock()
        task.appear = Mock(return_value=True)
        task.loop = lambda **kwargs: [device.image] * 3
        task._save_picker_scroll_diagnostics = Mock()

        def swipe(*args, name, **kwargs):
            device.click_record_add(name)
            device.click_record_check()
            device.image[85:292, 28:214] ^= 32

        device.swipe = Mock(side_effect=swipe)
        for _ in range(6):
            self.assertTrue(task._scroll_picker())
        self.assertTrue(task._rewind_picker_top(steps=6))
        self.assertEqual(device.swipe.call_count, 12)
        self.assertEqual(list(device.click_record), ['PRISON_SEAT_ADD'])

        device.swipe.side_effect = lambda *args, name, **kwargs: device.click_record_add(name)
        self.assertTrue(task._rewind_picker_top(steps=6))
        self.assertEqual(device.swipe.call_count, 13)

        moving = device.image.copy()
        moving[85:292, 28:214] = 0
        moving[140:347, 28:214] = 180
        task.loop = lambda **kwargs: [device.image, moving]
        self.assertFalse(task._rewind_picker_top(steps=6))
        self.assertEqual(device.swipe.call_count, 14)
        self.assertEqual(list(device.click_record), ['PRISON_SEAT_ADD', 'PRISON_PICKER_REWIND'])

    def _workshop_picker(self, pages):
        task = self._staffing_task()
        task.device.swipe = Mock()
        task._picker_at_top = Mock(return_value=True)
        task._scroll_picker = Mock(return_value=False)
        task._confirm_single_seat = Mock(return_value=True)
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task._workshop_picker_page = Mock(side_effect=[([
            dict(key=key, id=key, trait=trait, area=(i, 1, i + 1, 2), button=key)
            for i, (key, trait) in enumerate(page)
        ], True) for page in pages])
        del task._scan_picker_candidates
        return task

    def test_workshop_miss_replans_only_safe_remaining_seats(self):
        good = [('100001', '细致'), ('100002', '热情'), ('100003', '幽默')]
        severe = [('200001', '暴戾')]
        task = self._workshop_picker([good + severe, severe, severe])
        grid = {(1, 2): {'trait': '冲动', 'busy': True}}
        task.read_workshop_grid.return_value = grid, ''
        task.staff_and_arrange_workshop()
        self.assertEqual(task._workshop_picker_page.call_count, 3)
        self.assertEqual(task._open_seat_picker.call_count, 3)
        task._confirm_single_seat.assert_called_once_with((0, 1, 1, 2), '200001')
        from module.resonance.prison_plan import grid_violations
        self.assertFalse(grid_violations(grid)['bad_pairs'])

    def test_workshop_stops_when_only_unsuitable_traits_remain(self):
        for replacement in ([], [('200001', '暴戾')]):
            with self.subTest(replacement=replacement):
                task = self._workshop_picker([[('100001', '消极'), ('100002', '胆小')], replacement])
                grid = {(r, c): {'trait': '贪吃', 'busy': True}
                        for r in range(3) for c in range(6) if (r, c) not in ((0, 0), (0, 2))}
                task.read_workshop_grid.return_value = grid, ''
                task.staff_and_arrange_workshop()
                task._open_seat_picker.assert_called_once()
                task._confirm_single_seat.assert_not_called()
                self.assertEqual(task._workshop_picker_page.call_count, 2)

    def test_workshop_uses_actual_fallback_once_and_keeps_its_traits(self):
        backup = [('100002', '热情')]
        task = self._workshop_picker([[('100001', '细致')] + backup, backup])
        grid = {}
        task.read_workshop_grid.return_value = grid, ''
        task.staff_and_arrange_workshop()
        task._confirm_single_seat.assert_called_once_with((0, 1, 1, 2), '100002')
        self.assertEqual([card['trait'] for card in grid.values()], ['热情'])
        self.assertEqual(task._workshop_picker_page.call_count, 2)
        self.assertTrue(task._picker_exhausted_mfg)

    def test_workshop_uncertain_scan_never_proves_exhaustion(self):
        for moved, readable in ((None, True), (True, True), (False, False)):
            with self.subTest(moved=moved, readable=readable):
                task = self._workshop_picker([])
                task._workshop_picker_page = Mock(return_value=([], readable))
                task._scroll_picker.return_value = moved
                self.assertFalse(task.staff_and_arrange_workshop())
                self.assertFalse(getattr(task, '_picker_exhausted_mfg', False))
                self.assertFalse(getattr(task, '_picker_no_good_traits', False))

    def test_workshop_picker_recovers_mid_list_and_excludes_placed_and_lazy(self):
        task = self._workshop_picker([])
        del task._workshop_picker_page
        task._picker_at_top.side_effect = [False, False, True, True]
        task._scroll_picker.side_effect = [True, False]
        cards = [dict(key='100001', trait='细致'), dict(key='100002', trait='懒惰'),
                 dict(key='100003', trait='热情'), {'days': None}, {'trait': ''}, None]
        task._read_picker_card = Mock(side_effect=cards)
        with patch('module.resonance.prison.find_picker_rows', return_value=[85]):
            pool, _, complete, _ = task._scan_picker_candidates('剪', {'100001'})
        self.assertEqual([card['key'] for card in pool], ['100003'])
        self.assertFalse(complete)
        task._scroll_picker.assert_any_call(rewind=True)

    def test_workshop_failed_swap_keeps_original_neighbor_and_other_candidates(self):
        good = [('100001', '细致'), ('100002', '幽默')]
        task = self._workshop_picker([good, [], good[1:]])
        task._scroll_picker.side_effect = [False, None]
        grid = {(0, 0): {'trait': '暴戾', 'busy': False}, (0, 1): {'trait': '冲动', 'busy': True}}
        task.read_workshop_grid.return_value = grid, ''
        self.assertFalse(task.staff_and_arrange_workshop())
        self.assertEqual(grid[0, 0]['trait'], '暴戾')
        self.assertIn('幽默', [c['trait'] for c in grid.values()])
        task._confirm_single_seat.assert_called_once_with((0, 1, 1, 2), '100002')
        self.assertFalse(getattr(task, '_picker_exhausted_mfg', False))

    def test_workshop_does_not_seat_bad_next_to_an_unfinished_swap(self):
        task = self._workshop_picker([[('100001', '暴戾')]])
        grid = {(0, 1): {'trait': '冲动'}, (0, 2): {'trait': '叛逆', 'busy': True}}
        locked = {(r, c) for r in range(3) for c in range(6)} - set(grid) - {(0, 0)}
        task._fill_workshop_seats(grid, {(0, 2): grid[0, 2]}, locked, 3, '剪', 'none', (0, 0))
        task._confirm_single_seat.assert_not_called()
        self.assertNotIn((0, 0), grid)

    def test_single_seat_picker_scroll_ignores_animated_background(self):
        import numpy as np

        from module.resonance.prison import ResonancePrison

        strip = load_image(self.fixtures / 'prison_shots' / 'picker_card_strip.png')

        def frame(y, backdrop, glow=0):
            image = np.full((720, 1280, 3), backdrop, dtype=np.uint8)
            image[y:y + 207, 28:140] = strip
            card_art = image[y + 16:y + 130, 32:140]
            card_art[:] = np.minimum(card_art.astype(np.int16) + glow, 255)
            return image

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=frame(85, 30), swipe=Mock(),
                                      stuck_record_clear=Mock(), click_record_remove=Mock())
        task.appear = Mock(return_value=True)
        task._picker_at_top = Mock(return_value=True)
        task._confirm_single_seat = Mock(return_value=True)
        candidate = {'key': 'next', 'trait': '细致', 'job': '质量主管', 'area': (28, 155, 214, 362)}
        final_frame = frame(155, 70, 16)

        def replay(**kwargs):
            for image in (frame(130, 20), frame(155, 40), frame(155, 50, 8), final_frame):
                task.device.image = image
                yield image

        task.loop = replay
        task._read_picker_card = lambda image, row, col, *args, **kw: (
            candidate if image is final_frame and col == 0 else None)
        with patch('module.resonance.prison.find_picker_rows', side_effect=[[85], [155]]):
            self.assertTrue(task._pick_single_seat_candidate(candidate))
        task.device.swipe.assert_called_once()
        task.device.click_record_remove.assert_called_once_with('PRISON_PICKER_SCROLL')
        task._confirm_single_seat.assert_called_once_with(candidate['area'], 'PRISON_PICK_CARD_155_0')

    def test_picker_timeout_saves_only_id_free_card_strips(self):
        from tempfile import TemporaryDirectory

        import numpy as np

        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        before = np.zeros((720, 1280, 3), dtype=np.uint8)
        before[85:292, 28:214] = 180
        before[259:283, 148:213] = 255  # Prisoner ID coordinates.
        after = np.roll(before, 60, axis=0)
        task.device = SimpleNamespace(image=before, drag=Mock(), swipe=Mock(),
                                      stuck_record_clear=Mock(), click_record_remove=Mock())
        task.appear = Mock(return_value=True)
        task.loop = Mock(return_value=[before, after])
        with TemporaryDirectory() as folder:
            task.config = SimpleNamespace(SCREEN_SHOT_SAVE_FOLDER=folder, Emulator_ControlMethod='MaaTouch')
            self.assertIsNone(task._scroll_picker())
            paths = list((Path(folder) / 'prison_picker_scroll').glob('*.png'))
            self.assertEqual(len(paths), 1)
            diagnostic = load_image(paths[0])
        self.assertEqual(diagnostic.shape, (1120, 600, 3))
        self.assertEqual(diagnostic.max(), 180)
        np.testing.assert_array_equal(diagnostic[560:, :100], after[72:632, 40:140])
        task.device.drag.assert_called_once()
        task.device.swipe.assert_not_called()
        task.device.click_record_remove.assert_not_called()

    def test_picker_never_uses_fallback_coordinates_after_unsettled_scroll(self):
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=load_image(self.fixtures / 'prison_center.png'), swipe=Mock())
        task._read_picker_card = Mock(return_value={'key': '1', 'trait': '细致', 'area': (1, 2, 3, 4)})
        task._confirm_single_seat = Mock(return_value=True)
        task._picker_at_top = Mock(return_value=True)
        task._scroll_picker = Mock(return_value=None)
        task.appear_then_click = Mock()
        task.wait_until_appear = Mock()

        self.assertFalse(task._pick_single_seat_candidate({'trait': '细致', 'job': '质量主管'}))
        task._confirm_single_seat.assert_not_called()
        task._scroll_picker.assert_called_once()
        task.appear_then_click.assert_called_once()

    def test_prison_sub_options_respect_config_flags(self):
        import numpy as np
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
        task.config = SimpleNamespace(
            config_name='ut',
            ResonancePrison_WeeklyOrder=False,
            ResonancePrison_DailyOrder=False,
            ResonancePrison_Procure=False,
            ResonancePrison_TransferStorage=False,
            ResonancePrison_AutoStaff=False,
            ResonancePrison_StartRaw=False,
            ResonancePrison_RawBackupStaff=False,
            ResonancePrison_DeleteBadDailyOrder=False,
            ResonancePrison_RearrangeWorkshop=False,
            ResonancePrison_LeaderRole='none',
            ResonancePrison_BatchDuration='short',
            ResonancePrison_TransportPrisoners=False,
            ResonancePrison_TransportSell='none',
            ResonancePrison_Admit=False,
            ResonancePrison_Graduate=False,
            task_delay=lambda **kw: None,
        )
        task._clear_prison_overlay = lambda: None
        task.get_current_city = lambda: '铁盟哨站'
        task.goto_prison = lambda: True
        task.ui_goto_main = lambda: None
        task.collect_ready_raw = lambda: None
        task.collect_workshop_products = lambda index=0: False
        calls = []
        task.handle_weekly_orders = lambda *a, **kw: (calls.append('weekly'), {})[1]
        task.deliver_daily_orders = lambda *a, **kw: (calls.append('daily'), [])[1]
        task.open_transfer_center = lambda: (calls.append('transfer'), False)[1]
        task.start_batch = lambda preferred, staff=False, index=0, limit=None: (
            calls.append(('start_batch', staff)), setattr(task, '_workshop_missing', True), False
        )[-1]
        procure_spends = []
        task.procure_materials = lambda reserved, spend=True: (procure_spends.append(spend), False)[1]
        task.maintain_raw_workshops = lambda staff=True: (calls.append(('raw', staff)), False)[1]

        with patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                patch('module.resonance.prison.LEVEL.ocr', return_value='26'), \
                patch('module.resonance.prison.RESIDENTS.ocr', return_value='5/132'):
            task.run()

        self.assertFalse(task._allow_move)
        self.assertEqual(procure_spends, [])
        self.assertEqual(calls, [('start_batch', False)])

    def test_weekly_orders_strict_leveling_and_jacket(self):
        from module.resonance.prison_plan import WEEKLY_LEVELING_RECIPES, WeeklyOrder, choose_weekly_orders

        self.assertIn('冲锋衣', WEEKLY_LEVELING_RECIPES)
        orders = [
            WeeklyOrder('纯白斗篷', 1200, 0, 1200, 300, False),
            WeeklyOrder('冲锋衣', 600, 0, 1200, 300, False),
            WeeklyOrder('纯棉T恤', 900, 0, 800, 200, False),
        ]
        selected = choose_weekly_orders(orders, remaining_slots=3, daily_reserve={}, leveling_only=True)
        names = [order.name for order in selected]
        self.assertIn('纯棉T恤', names)
        self.assertIn('冲锋衣', names)
        self.assertNotIn('纯白斗篷', names)

        selected_grad = choose_weekly_orders(orders, remaining_slots=3, daily_reserve={}, leveling_only=False)
        self.assertIn('纯白斗篷', [order.name for order in selected_grad])

    def test_diversify_recipes_and_procure_tier2(self):
        from module.resonance.prison import PROCURE_INPUTS
        from module.resonance.prison_plan import diversify_recipe_priority

        pref = ('纯棉T恤', '牛仔布', '棉花枕头')
        self.assertEqual(diversify_recipe_priority(pref, ['纯棉T恤']), ('牛仔布', '棉花枕头', '纯棉T恤'))
        self.assertEqual(diversify_recipe_priority(('纯棉T恤',), ['纯棉T恤']), ('纯棉T恤',))
        self.assertEqual(PROCURE_INPUTS.get('西服面料'), ('羊毛',))
        self.assertEqual(PROCURE_INPUTS.get('丝绸布料'), ('蚕丝',))
        self.assertNotIn('蚕丝', PROCURE_INPUTS)

    def test_checkerboard_five_tiers_lazy_exclusion_and_violations(self):
        from module.resonance.prison_plan import (
            grid_violations,
            is_bad_trait,
            plan_workshop_grid,
        )

        self.assertTrue(is_bad_trait(''))
        self.assertFalse(is_bad_trait('懒惰'))

        existing = {
            (0, 0): {'trait': '暴戾', 'busy': True, 'job': '安全主管', 'rate': 5, 'days': 4},
            (0, 1): {'trait': '贪婪', 'busy': False, 'job': '', 'rate': 2, 'days': 4},
            (0, 2): {'trait': '懒惰', 'busy': False, 'job': '安全主管', 'rate': 7, 'days': 5},
            (1, 0): {'trait': '冲动', 'busy': True, 'job': '', 'rate': 1, 'days': 2},
        }
        v = grid_violations(existing)
        self.assertEqual(v['lazy_cells'], [(0, 2)])
        self.assertIn((0, 2), v['removable'])
        self.assertIn((0, 1), v['removable'])
        self.assertNotIn((0, 0), v['removable'])
        self.assertNotIn((1, 0), v['removable'])

        # Simulate removing idle violators before planning
        kept = {k: val for k, val in existing.items() if k not in v['removable']}
        cands = [
            {'id': f'g{i}', 'trait': '细致' if i < 4 else ('孤僻' if i < 7 else '热情'),
             'job': '包工头' if i == 0 else '', 'role_match': True, 'rate': 8, 'days': 6}
            for i in range(9)
        ] + [
            {'id': 'lazy1', 'trait': '懒惰', 'job': '质量主管', 'role_match': True, 'rate': 9, 'days': 6},
        ] + [
            {'id': f'b{i}', 'trait': '叛逆' if i % 2 else '', 'job': '', 'role_match': True, 'rate': 3, 'days': 5}
            for i in range(9)
        ]
        placements = plan_workshop_grid(cands, existing_cells=kept, target=18)
        self.assertTrue(all(c['trait'] != '懒惰' for _, _, c in placements))

        final_grid = dict(kept)
        for r, c, cand in placements:
            final_grid[(r, c)] = cand
        final_v = grid_violations(final_grid)
        self.assertEqual(final_v['lazy_cells'], [])
        # (0,0) and (1,0) were both pre-existing busy bad cells; no new bad adjacency should exist
        self.assertEqual(final_v['bad_pairs'], [((0, 0), (1, 0))])

        # Tier 3 (15 good, including 4 孤僻) puts 孤僻 on corners
        t3_cands = (
            [{'id': f'x{i}', 'trait': '细致', 'job': '', 'role_match': True, 'rate': 5, 'days': 5} for i in range(11)]
            + [{'id': f'u{i}', 'trait': '孤僻', 'job': '', 'role_match': True, 'rate': 5, 'days': 5} for i in range(4)]
            + [{'id': f'd{i}', 'trait': '胆小', 'job': '', 'role_match': False, 'rate': 2, 'days': 5} for i in range(3)]
        )
        t3 = {(r, c): cand for r, c, cand in plan_workshop_grid(t3_cands, existing_cells={}, target=18)}
        self.assertEqual(len(t3), 18)
        self.assertEqual(grid_violations(t3)['bad_pairs'], [])
        self.assertEqual({t3[pos]['trait'] for pos in ((0, 0), (0, 5), (2, 0), (2, 5))}, {'孤僻'})

        # Tier 5: all-细致 ranks above other traits when >=18 good available
        t5_cands = (
            [{'id': f's{i}', 'trait': '细致', 'job': '', 'role_match': False, 'rate': 5, 'days': 5} for i in range(18)]
            + [{'id': f'r{i}', 'trait': '幽默', 'job': '', 'role_match': True, 'rate': 9, 'days': 5} for i in range(4)]
        )
        t5 = plan_workshop_grid(t5_cands, existing_cells={}, target=18)
        self.assertTrue(all(cand['trait'] == '细致' for _, _, cand in t5))

    def test_leader_duration_and_transfer_helpers(self):
        from module.resonance.prison_plan import (
            choose_batch_duration_tier,
            choose_transfer_city,
            choose_workshop_leader,
        )

        grid = {
            (0, 0): {'job': '安全主管', 'rate': 7, 'days': 5},
            (0, 1): {'job': '质量主管', 'rate': 5, 'days': 5},
            (1, 2): {'job': '包工头', 'rate': 3, 'days': 5},
        }
        self.assertEqual(choose_workshop_leader(grid, 'auto'), (1, 2))
        self.assertEqual(choose_workshop_leader(grid, 'quality'), (0, 1))
        self.assertEqual(choose_workshop_leader(grid, 'safety'), (0, 0))
        self.assertIsNone(choose_workshop_leader(grid, 'none'))

        self.assertEqual(choose_batch_duration_tier('auto', graduate=False), 'short')
        self.assertEqual(choose_batch_duration_tier('auto', graduate=True), 'medium')
        self.assertEqual(choose_batch_duration_tier('long', graduate=False), 'long')

        routes = {'海角城': (0, 400), '岚心城': (100, 800)}
        self.assertEqual(choose_transfer_city('cape', routes), '海角城')
        self.assertEqual(choose_transfer_city('lanxin', routes), '岚心城')
        self.assertEqual(choose_transfer_city('auto', routes), '岚心城')
        self.assertIsNone(choose_transfer_city('none', routes))

    def test_workshop_edit_button_active_and_daily_bad_order_deletion(self):
        import numpy as np
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
        task.appear = lambda btn, offset=0: False
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['查看', '车间编辑', '生产', '']):
            btn = task.workshop_edit_button()
        self.assertIsNotNone(btn)
        self.assertEqual(btn.area[0], 1012)

        # Daily order deletion skips leveling orders and deletes unmet non-leveling order once
        task2 = ResonancePrison.__new__(ResonancePrison)
        task2.config = SimpleNamespace(ResonancePrison_Graduate=False)
        task2.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
        task2.appear = lambda btn, offset=0: True
        task2.ui_ensure = lambda *a, **kw: None
        task2.wait_until_still = lambda *a, **kw: None
        clicked = []
        task2.device.click = lambda btn: clicked.append(getattr(btn, 'name', ''))
        deleted = []
        task2._delete_bad_daily_order = lambda idx, name: (deleted.append((idx, name)), True)[1]
        row_seq = iter(['进行中', '进行中'] + ['暂无'] * 10)
        name_seq = iter(['蕾丝花边', '纯棉T恤'])
        with patch('module.resonance.prison.ORDER_ROW.ocr', side_effect=lambda *a, **kw: [next(row_seq)]), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', side_effect=lambda *a, **kw: next(name_seq)), \
                patch('module.resonance.prison.ORDER_STOCK.ocr', return_value='5'), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', return_value='200'), \
                patch('module.resonance.prison.ORDER_ACTION.ocr', return_value='材料不足'):
            wanted = task2.deliver_daily_orders(delete_bad=True)
        self.assertEqual(deleted, [(0, '蕾丝花边')])
        self.assertEqual(wanted, ['纯棉T恤'])

    def test_fill_team_picker_scrolls_across_pages(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        page1 = np.zeros((720, 1280, 3), dtype=np.uint8)
        page2 = np.zeros((720, 1280, 3), dtype=np.uint8)
        # Mark row 0 col 0 on page 1 and page 2 distinct so page signature changes on swipe
        page1[85:297, 28:226] = 200
        page1[210:230, 50:190] = (40, 180, 80)  # busy green badge -> skipped cleanly after first card read? Let's keep 2 idle cards per page
        page1[210:230, 50:190] = 200
        page1[85:297, 235:433] = 200
        page2[85:297, 28:226] = 160
        page2[85:297, 235:433] = 160

        clicked = []
        swipes = []

        class _Dev:
            image = page1

            def click(self, btn):
                clicked.append(getattr(btn, 'name', ''))

            def swipe(self, *a, **kw):
                swipes.append(a)
                self.image = page2

            def screenshot(self):
                return self.image

        task.device = _Dev()
        task.device.stuck_record_clear = Mock()
        task.device.click_record_remove = Mock()
        task.appear = lambda btn, offset=0: btn in (assets.PRISON_TEAM_SELECT, assets.PRISON_TEAM_CONFIRM)
        task.wait_until_appear = lambda *a, **kw: True
        task.appear_then_click = lambda btn, offset=0, interval=0: (clicked.append(getattr(btn, 'name', '')), True)[1]
        picked_seq = iter(['0/8', '1/8', '2/8', '2/8', '3/8'])

        with patch('module.resonance.prison.find_picker_rows', return_value=[85]), \
                patch('module.resonance.prison.PICKED_TEAM.ocr', side_effect=lambda img: next(picked_seq)), \
                patch.object(task, '_read_picker_card', side_effect=[
                    {'key': 'k1', 'trait': '细致', 'role_match': True, 'days': 5, 'job': '', 'area': (28, 85, 226, 297)},
                    {'key': 'k2', 'trait': '热情', 'role_match': True, 'days': 5, 'job': '', 'area': (235, 85, 433, 297)},
                    None, None, None, None,
                    {'key': 'k3', 'trait': '孤僻', 'role_match': True, 'days': 5, 'job': '', 'area': (28, 85, 226, 297)},
                    None, None, None, None, None,
                ]):
            ok = task.fill_team_picker(limit=3, raw=False)
        self.assertTrue(ok)
        self.assertEqual(len(swipes), 1)
        self.assertIn(assets.PRISON_TEAM_CONFIRM.name, clicked)

    def test_transfer_hooks_run_when_enabled(self):
        import numpy as np
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
        task.config = SimpleNamespace(
            ResonancePrison_WeeklyOrder=False,
            ResonancePrison_DailyOrder=False,
            ResonancePrison_DeleteBadDailyOrder=False,
            ResonancePrison_Procure=False,
            ResonancePrison_TransferStorage=False,
            ResonancePrison_AutoStaff=False,
            ResonancePrison_RearrangeWorkshop=False,
            ResonancePrison_LeaderRole='auto',
            ResonancePrison_BatchDuration='auto',
            ResonancePrison_StartRaw=False,
            ResonancePrison_RawBackupStaff=False,
            ResonancePrison_TransportPrisoners=True,
            ResonancePrison_TransportSell='auto',
            ResonancePrison_Admit=False,
            ResonancePrison_Graduate=True,
            task_delay=lambda **kw: None,
        )
        task._clear_prison_overlay = lambda: None
        task.get_current_city = lambda: '铁盟哨站'
        task.goto_prison = lambda: True
        task.ui_goto_main = lambda: None
        task.collect_ready_raw = lambda: None
        task.collect_workshop_products = lambda index=0: False
        task.start_batch = lambda *a, **kw: (setattr(task, '_workshop_missing', True), False)[1]
        task.procure_materials = lambda reserved, spend=True: False
        tx_calls = []
        task.open_transfer_center = lambda: (tx_calls.append('open'), True)[1]
        task.read_transfer_routes = lambda: ({'岚心城': (0, 600)}, True)
        task.transport_prisoners_from_city = lambda city, res, idle: (tx_calls.append(('prisoner', city)), False)[1]
        task.transport_graduate_goods = lambda setting, routes, idle: (tx_calls.append(('sell', setting)), True)[1]

        with patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}):
            prisoner_route = ['open', ('prisoner', '铁盟哨站')]
            for level, residents, expected in (
                    ('60', '20/132', prisoner_route + [('sell', 'auto')]),
                    ('60', '0/132', prisoner_route + [('sell', 'auto')]),
                    ('', '20/132', prisoner_route),
                    ('', '132/132', []),
            ):
                with self.subTest(level=level, residents=residents), \
                        patch('module.resonance.prison.LEVEL.ocr', return_value=level), \
                        patch('module.resonance.prison.RESIDENTS.ocr', return_value=residents):
                    tx_calls.clear()
                    task.run()
                    self.assertEqual(tx_calls, expected)

    def test_leader_job_ocr_and_picker_same_view_helpers(self):
        import numpy as np
        from module.resonance.prison import (
            ResonancePrison, _picker_card_strips, _picker_edges, _picker_same_view, parse_leader_job,
        )

        self.assertEqual(parse_leader_job('质主管'), '质量主管')
        self.assertEqual(parse_leader_job('包头'), '包工头')
        self.assertEqual(parse_leader_job('资源经'), '人力资源经理')
        self.assertEqual(parse_leader_job('安全主管'), '安全主管')

        img_a = np.full((720, 1280, 3), 80, dtype=np.uint8)
        img_a[85:292, 28:214] = 180
        img_b = img_a.copy()
        img_b[101, 102] = 181
        before = _picker_card_strips(img_a)
        edges = _picker_edges(before)
        self.assertTrue(_picker_same_view(before, _picker_card_strips(img_b), edges))
        img_c = img_a.copy()
        img_c[85:292, 28:214] = 220
        self.assertFalse(_picker_same_view(before, _picker_card_strips(img_c), edges))

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=np.full((720, 1280, 3), 80, dtype=np.uint8))
        task.device.image[84:108, 200:252] = 245
        task.device.image[85:115, 85:110] = (63, 126, 251)
        with patch('module.resonance.prison.TRANSFER_ROUTE_CITY.ocr', return_value=['修格里城', '每角城', '甸金乐园', '岚心城', '', '']), \
                patch('module.resonance.prison.TRANSFER_ROUTE_CAP.ocr', return_value=['475/475', '341/350', '64/500', '0/350', '', '']):
            routes, idle_fleet = task.read_transfer_routes()
        self.assertEqual(
            routes,
            {'修格里城': (475, 475), '海角城': (341, 350), '淘金乐园': (64, 500), '岚心城': (0, 350)},
        )
        self.assertTrue(idle_fleet)

    def test_raw_deposit_and_workshop_nav_helpers(self):
        from module.resonance.prison_plan import (
            parse_workshop_index, raw_deposit_slider_x, workshop_nav_card_box,
        )

        self.assertEqual(raw_deposit_slider_x(1, 26466), 500)
        self.assertEqual(raw_deposit_slider_x(26466, 26466), 772)
        self.assertEqual(raw_deposit_slider_x(50000, 26466), 772)
        self.assertEqual(raw_deposit_slider_x(500, 1), 772)
        mid = raw_deposit_slider_x(13233, 26466)
        self.assertTrue(500 < mid < 772)

        self.assertEqual(parse_workshop_index('1号生产车间'), 0)
        self.assertEqual(parse_workshop_index('5号生产车间'), 4)
        self.assertEqual(parse_workshop_index('6號生產車間'), 5)
        self.assertEqual(parse_workshop_index('4 车间'), 3)
        self.assertIsNone(parse_workshop_index('植物纤维原料车间'))
        self.assertIsNone(parse_workshop_index(''))

        self.assertEqual(workshop_nav_card_box(0), (205, 292, 345, 442))
        self.assertEqual(workshop_nav_card_box(5)[0], 964)
        self.assertIsNone(workshop_nav_card_box(-1))
        self.assertIsNone(workshop_nav_card_box(6))

    def test_raw_deposit_flow_and_start_raw_batch(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        def _make_task(mode='needed'):
            task = ResonancePrison.__new__(ResonancePrison)
            task.config = SimpleNamespace(ResonancePrison_RawDeposit=mode)
            task.device = SimpleNamespace(
                image=np.zeros((720, 1280, 3), dtype=np.uint8),
                stuck_record_add=lambda _: None,
                screenshot=lambda: None,
            )
            task.interval_clear = lambda *a, **kw: None
            task.wait_until_still = lambda *a, **kw: True
            task.loop = lambda **kw: [0, 1, 2, 3, 4]
            return task

        # 1. needed mode adjusts slider and confirms without ever clicking max
        task = _make_task('needed')
        clicks = []
        state = {'modal': False, 'balance': 0, 'qty': '1/50000'}

        def fake_appear(btn, **kw):
            if btn is assets.PRISON_RAW:
                return not state['modal']
            if btn is assets.PRISON_WEEKLY_CONFIRM:
                return state['modal']
            if btn is assets.PRISON_WEEKLY_CANCEL:
                return state['modal']
            return False

        def fake_appear_then_click(btn, **kw):
            clicks.append(btn.name)
            if btn is assets.PRISON_RAW_DEPOSIT:
                state['modal'] = True
                return True
            if btn is assets.PRISON_WEEKLY_CONFIRM:
                state['modal'] = False
                state['balance'] = 10000
                return True
            if btn is assets.PRISON_WEEKLY_CANCEL:
                state['modal'] = False
                return True
            return False

        def fake_click(btn):
            clicks.append(btn.name)
            if btn.name == 'PRISON_RAW_DEPOSIT_SLIDER':
                state['qty'] = '10000/50000'
            elif btn.name == 'PRISON_RAW_START':
                state['started'] = True

        task.appear = fake_appear
        task.appear_then_click = fake_appear_then_click
        task.device.click = fake_click
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='9/9'), \
                patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='100/1100'), \
                patch('module.resonance.prison.POWER.ocr', return_value='1000/2000'), \
                patch('module.resonance.prison.RAW_POWER_COST.ocr', return_value='100'), \
                patch('module.resonance.prison.RAW_CYCLE_COST.ocr', return_value='8000'), \
                patch('module.resonance.prison.RAW_YIELD.ocr', return_value='100'), \
                patch('module.resonance.prison.RAW_DEPOSIT.ocr', side_effect=lambda *a: str(state['balance'])), \
                patch('module.resonance.prison.RAW_DEPOSIT_TITLE.ocr', return_value='铁盟币'), \
                patch('module.resonance.prison.RAW_DEPOSIT_AMOUNT.ocr', side_effect=lambda *a: state['qty']), \
                patch('module.resonance.prison.RAW_START.ocr',
                      side_effect=lambda *a: '生产中' if state.get('started') else '开始生产'):
            self.assertTrue(task.start_raw_batch('棉花'))
        self.assertIn('PRISON_RAW_DEPOSIT_SLIDER', clicks)
        self.assertNotIn('PRISON_RAW_DEPOSIT_MAX', clicks)
        self.assertIn(assets.PRISON_WEEKLY_CONFIRM.name, clicks)

        # 2. needed mode must cancel (never fall back to max) if slider stays below deficit
        task_short = _make_task('needed')
        short_clicks = []
        state_short = {'modal': False}
        task_short.appear = lambda btn, **kw: ((not state_short['modal']) if btn is assets.PRISON_RAW else state_short['modal'])
        task_short.appear_then_click = lambda btn, **kw: (
            short_clicks.append(btn.name),
            state_short.__setitem__('modal', True if btn is assets.PRISON_RAW_DEPOSIT else False),
            True,
        )[-1]
        task_short.device.click = lambda btn: short_clicks.append(btn.name)
        with patch('module.resonance.prison.RAW_DEPOSIT_TITLE.ocr', return_value='铁盟币'), \
                patch('module.resonance.prison.RAW_DEPOSIT_AMOUNT.ocr', return_value='500/50000'):
            self.assertFalse(task_short.deposit_raw_coins(8000, mode='needed', before_balance=0))
        self.assertIn(assets.PRISON_WEEKLY_CANCEL.name, short_clicks)
        self.assertNotIn('PRISON_RAW_DEPOSIT_MAX', short_clicks)
        self.assertNotIn(assets.PRISON_WEEKLY_CONFIRM.name, short_clicks)

        # 3. total player coins below deficit cancels cleanly without clicking confirm
        task_poor = _make_task('max')
        poor_clicks = []
        state_poor = {'modal': False}
        task_poor.appear = lambda btn, **kw: ((not state_poor['modal']) if btn is assets.PRISON_RAW else state_poor['modal'])
        task_poor.appear_then_click = lambda btn, **kw: (
            poor_clicks.append(btn.name),
            state_poor.__setitem__('modal', True if btn is assets.PRISON_RAW_DEPOSIT else False),
            True,
        )[-1]
        task_poor.device.click = lambda btn: poor_clicks.append(btn.name)
        with patch('module.resonance.prison.RAW_DEPOSIT_TITLE.ocr', return_value='铁盟币'), \
                patch('module.resonance.prison.RAW_DEPOSIT_AMOUNT.ocr', return_value='1/5000'):
            self.assertFalse(task_poor.deposit_raw_coins(8000, mode='max', before_balance=0))
        self.assertIn(assets.PRISON_WEEKLY_CANCEL.name, poor_clicks)
        self.assertNotIn(assets.PRISON_WEEKLY_CONFIRM.name, poor_clicks)

        # 4. max mode taps 最多 and confirms balance gain
        task_max = _make_task('max')
        max_clicks = []
        state_max = {'modal': False, 'balance': 0, 'qty': '1/26466'}
        task_max.appear = lambda btn, **kw: ((not state_max['modal']) if btn is assets.PRISON_RAW else state_max['modal'])
        task_max.appear_then_click = lambda btn, **kw: (
            max_clicks.append(btn.name),
            state_max.__setitem__('modal', True if btn is assets.PRISON_RAW_DEPOSIT else False),
            state_max.__setitem__('balance', 26466 if btn is assets.PRISON_WEEKLY_CONFIRM else state_max['balance']),
            True,
        )[-1]
        task_max.device.click = lambda btn: (
            max_clicks.append(btn.name),
            state_max.__setitem__('qty', '26466/26466' if btn.name == 'PRISON_RAW_DEPOSIT_MAX' else state_max['qty']),
        )
        with patch('module.resonance.prison.RAW_DEPOSIT_TITLE.ocr', return_value='铁盟币'), \
                patch('module.resonance.prison.RAW_DEPOSIT_AMOUNT.ocr', side_effect=lambda *a: state_max['qty']), \
                patch('module.resonance.prison.RAW_DEPOSIT.ocr', side_effect=lambda *a: str(state_max['balance'])):
            self.assertTrue(task_max.deposit_raw_coins(8000, mode='max', before_balance=0))
        self.assertIn('PRISON_RAW_DEPOSIT_MAX', max_clicks)
        self.assertIn(assets.PRISON_WEEKLY_CONFIRM.name, max_clicks)

        # 5. RawDeposit='none' leaves start_raw_batch returning False without depositing
        task_none = _make_task('none')
        task_none.deposit_raw_coins = lambda *a, **kw: (_ for _ in ()).throw(AssertionError('must not deposit'))
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='9/9'), \
                patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='100/1100'), \
                patch('module.resonance.prison.POWER.ocr', return_value='1000/2000'), \
                patch('module.resonance.prison.RAW_POWER_COST.ocr', return_value='100'), \
                patch('module.resonance.prison.RAW_CYCLE_COST.ocr', return_value='8000'), \
                patch('module.resonance.prison.RAW_YIELD.ocr', return_value='100'), \
                patch('module.resonance.prison.RAW_DEPOSIT.ocr', return_value='0'):
            self.assertFalse(task_none.start_raw_batch('棉花'))

    def test_open_first_workshop_uses_nav_and_detects_locked(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison, page_resonance_prison_workshop
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_plan import workshop_nav_card_box

        def _nav_image(unlocked_count=5):
            img = np.full((720, 1280, 3), 40, dtype=np.uint8)
            for idx in range(unlocked_count):
                x0, y0, x1, y1 = workshop_nav_card_box(idx)
                img[300:435, x0 + 10:x1 - 10] = (67, 92, 141)
            return img

        task = ResonancePrison.__new__(ResonancePrison)
        clicks = []
        state = {'cur': 0, 'nav_open': False}
        workshop_img = np.full((720, 1280, 3), 40, dtype=np.uint8)
        nav_img = _nav_image(unlocked_count=5)
        task.device = SimpleNamespace(
            image=workshop_img,
            stuck_record_add=lambda _: None,
            screenshot=lambda: None,
        )
        task.interval_clear = lambda *a, **kw: None
        task.loop = lambda **kw: [0, 1, 2]
        ensured = []
        task.ui_ensure = lambda page, **kw: (
            (_ for _ in ()).throw(AssertionError('must not return to prison center'))
            if page is page_resonance_prison else ensured.append(page) or True
        )
        task.ui_page_appear = lambda page, **kw: page is page_resonance_prison_workshop

        def fake_appear_then_click(btn, **kw):
            clicks.append(btn.name)
            if btn is assets.PRISON_WORKSHOP:
                state['nav_open'] = True
                task.device.image = nav_img
                return True
            return False

        def fake_click(btn):
            clicks.append(btn.name)
            if btn.name.startswith('PRISON_WORKSHOP_NAV_') and btn.name[-1].isdigit():
                state['cur'] = int(btn.name[-1]) - 1
                state['nav_open'] = False
                task.device.image = workshop_img
            elif btn.name == 'PRISON_WORKSHOP_NAV_CLOSE':
                state['nav_open'] = False
                task.device.image = workshop_img

        task.appear = lambda btn, **kw: btn is assets.PRISON_WORKSHOP
        task.appear_then_click = fake_appear_then_click
        task.device.click = fake_click

        with patch('module.resonance.prison.WORKSHOP_HEADER.ocr', side_effect=lambda *a: f'{state["cur"] + 1}号生产车间'), \
                patch('module.resonance.prison.WORKSHOP_NAV_TITLE.ocr', return_value='车间导航'), \
                patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['查看', '车间编辑', '生产']):
            # Already on target workshop -> 0 clicks
            self.assertTrue(task.open_first_workshop(0))
            self.assertEqual(clicks, [])
            # Switch 0 -> 1 -> 4 inside workshop without leaving to prison center
            self.assertTrue(task.open_first_workshop(1))
            self.assertTrue(task.open_first_workshop(4))
            self.assertEqual(state['cur'], 4)
            self.assertFalse(task._workshop_missing)
            self.assertIn('PRISON_WORKSHOP_NAV_2', clicks)
            self.assertIn('PRISON_WORKSHOP_NAV_5', clicks)
            # Slot 6 locked -> closes nav modal and sets _workshop_missing = True
            self.assertFalse(task.open_first_workshop(5))
            self.assertTrue(task._workshop_missing)
            self.assertIn('PRISON_WORKSHOP_NAV_CLOSE', clicks)

    def test_live_deposit_and_nav_screenshots_and_config(self):
        import json
        import cv2
        from module.config.config_generated import GeneratedConfig
        from module.resonance import assets
        from module.resonance.prison import (
            RAW_DEPOSIT_AMOUNT, RAW_DEPOSIT_TITLE, WORKSHOP_HEADER, ResonancePrison,
        )

        self.assertTrue(hasattr(GeneratedConfig, 'ResonancePrison_RawDeposit'))
        self.assertEqual(GeneratedConfig.ResonancePrison_RawDeposit, 'none')
        for lang in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            i18n = json.loads(Path(f'module/config/i18n/{lang}.json').read_text(encoding='utf-8'))
            entry = i18n['ResonancePrison']['RawDeposit']
            self.assertIn('needed', entry)
            self.assertIn('max', entry)

        live_dir = Path('screenshots/resonance/prison-live')
        if not (live_dir / 'raw_deposit_modal.jpg').is_file():
            return
        raw_img = load_image(str(live_dir / 'local_raw.png'))
        dep_img = cv2.cvtColor(
            cv2.resize(cv2.imread(str(live_dir / 'raw_deposit_modal.jpg')), (1280, 720)),
            cv2.COLOR_BGR2RGB,
        )
        self.assertTrue(assets.PRISON_RAW_DEPOSIT.match(raw_img, offset=(5, 5)))
        self.assertFalse(assets.PRISON_RAW_DEPOSIT.match(dep_img, offset=(5, 5)))
        self.assertTrue(assets.PRISON_WEEKLY_CONFIRM.match(dep_img, offset=(20, 20)))
        self.assertTrue(assets.PRISON_WEEKLY_CANCEL.match(dep_img, offset=(20, 20)))
        self.assertIn('盟', RAW_DEPOSIT_TITLE.ocr(dep_img))
        self.assertEqual(RAW_DEPOSIT_AMOUNT.ocr(dep_img), '1/26466')

        wk_img = load_image(str(live_dir / 'workshop.png'))
        nav_img = cv2.cvtColor(
            cv2.resize(cv2.imread(str(live_dir / 'workshop_nav_modal.jpg')), (1280, 720)),
            cv2.COLOR_BGR2RGB,
        )
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=wk_img)
        self.assertEqual(task.current_workshop_index(), 0)
        self.assertFalse(task._workshop_nav_open(wk_img))
        self.assertTrue(task._workshop_nav_open(nav_img))
        for idx in range(5):
            self.assertTrue(task._workshop_nav_slot_unlocked(nav_img, idx))
        self.assertFalse(task._workshop_nav_slot_unlocked(nav_img, 5))
        self.assertIn('车间', WORKSHOP_HEADER.ocr(wk_img))

    def test_max_feasible_workers_and_nav_transition_and_overflow_guard(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison_workshop
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_plan import max_feasible_workers, workshop_nav_card_box

        self.assertEqual(max_feasible_workers(15, [(2, 30)], 60, 100), 1)
        self.assertEqual(max_feasible_workers(15, [(30, 30)], 60, 26), 6)
        self.assertEqual(max_feasible_workers(15, [(0, 30)], 60, 100), 0)
        self.assertEqual(max_feasible_workers(0, [(10, 2)], 10, 100), 0)

        # switch_workshop_via_nav ignores transition frames where cur is None until cur == index
        nav_img = np.full((720, 1280, 3), 40, dtype=np.uint8)
        for idx in range(5):
            x0, _, x1, _ = workshop_nav_card_box(idx)
            nav_img[300:435, x0 + 10:x1 - 10] = (67, 92, 141)
        wk_img = np.full((720, 1280, 3), 40, dtype=np.uint8)
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(
            image=wk_img,
            stuck_record_add=lambda _: None,
            click=lambda btn: setattr(task.device, 'image', wk_img),
            screenshot=lambda: None,
        )
        task.interval_clear = lambda *a, **kw: None
        task.loop = lambda **kw: list(range(5))
        task.appear = lambda btn, **kw: btn is assets.PRISON_WORKSHOP
        task.appear_then_click = lambda btn, **kw: (setattr(task.device, 'image', nav_img), True)[1]
        task.ui_page_appear = lambda page, **kw: page is page_resonance_prison_workshop
        hdr_seq = iter([None, None, 1])
        with patch('module.resonance.prison.WORKSHOP_NAV_TITLE.ocr', return_value='车间导航'), \
                patch.object(task, 'current_workshop_index', side_effect=lambda: next(hdr_seq, 1)), \
                patch.object(task, '_workshop_actions_non_empty', return_value=True):
            self.assertTrue(task.switch_workshop_via_nav(1))
        self.assertFalse(task._workshop_missing)

        # collect_workshop_products handles overflow cancel cleanly, and start_batch never clicks PRISON_PRODUCTION_ENTRY
        task2 = ResonancePrison.__new__(ResonancePrison)
        task2.device = SimpleNamespace(
            image=wk_img,
            stuck_record_add=lambda _: None,
            click=lambda btn: clicked.append(btn.name),
            screenshot=lambda: None,
        )
        clicked = []
        ov_seq = iter([True, False, False])
        task2.open_first_workshop = lambda index=0: True
        task2.workshop_collection_button = lambda: assets.PRISON_WORKSHOP_EDIT
        task2.loop = lambda **kw: [0, 1, 2]
        task2.ui_page_appear = lambda page, **kw: page is page_resonance_prison_workshop
        task2.handle_reward_popup = lambda: False

        def fake_ov_click(btn, **kw):
            if btn is assets.PRISON_OVERFLOW and next(ov_seq, False):
                clicked.append(btn.name)
                return True
            return False

        task2.appear_then_click = fake_ov_click
        self.assertTrue(task2.collect_workshop_products(1))
        self.assertIn(assets.PRISON_OVERFLOW.name, clicked)
        clicked.clear()
        self.assertFalse(task2.start_batch(('纯棉布料',), staff=False, index=1))
        self.assertNotIn(assets.PRISON_PRODUCTION_ENTRY.name, clicked)

    def test_daily_blue_action_smart_trim_editor_cache_weekly_and_procure_stop(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison_production
        from module.resonance.prison import ResonancePrison, prison_button

        # 1. Daily order: skips single-char noise 'o', delivers blue button even when OCR returns ''
        blue_daily = np.zeros((720, 1280, 3), dtype=np.uint8)
        blue_daily[606:648, 885:1028] = (65, 135, 235)
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(
            image=blue_daily,
            stuck_record_add=lambda _: None,
            stuck_record_clear=lambda: None,
            click=lambda btn: daily_clicks.append(btn.name),
            screenshot=lambda: None,
        )
        daily_clicks = []
        task.ui_ensure = lambda *a, **kw: None
        task.wait_until_still = lambda *a, **kw: None
        task.loop = lambda **kw: [0]
        task.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        task.appear_then_click = lambda btn, **kw: False
        task.handle_reward_popup = lambda: False
        rows = iter(['o', '牛仔布'] + ['暂无'] * 8)
        names = iter(['牛仔布', '牛仔布'])
        stocks = iter(['80', '20'])
        with patch('module.resonance.prison.ORDER_ROW.ocr', side_effect=lambda *a, **kw: [next(rows, '暂无')]), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', side_effect=lambda *a: next(names)), \
                patch('module.resonance.prison.ORDER_STOCK.ocr', side_effect=lambda *a: next(stocks)), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', return_value='60'), \
                patch('module.resonance.prison.ORDER_ACTION.ocr', return_value=''), \
                patch('module.resonance.prison.ORDER_ACTION_BRIGHT.ocr', return_value=''):
            wanted = task.deliver_daily_orders(delete_bad=False)
        self.assertEqual(wanted, [])
        self.assertIn('PRISON_ORDER_DELIVER', daily_clicks)
        self.assertEqual(daily_clicks.count('PRISON_DAILY_ORDER'), 1)

        # 2. start_batch: swaps away from starved recipe to alternate recipe that fits all workers
        task_b = ResonancePrison.__new__(ResonancePrison)
        task_b._material_needs = {}
        task_b.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            stuck_record_add=lambda _: None,
            click=lambda btn: None,
            screenshot=lambda: None,
        )
        task_b.open_first_workshop = lambda index=0: True
        task_b.workshop_collection_button = lambda: None
        task_b.loop = lambda **kw: [0]
        task_b.ui_page_appear = lambda page, **kw: page is page_resonance_prison_production
        task_b.appear = lambda btn, **kw: True
        task_b.appear_then_click = lambda btn, **kw: True
        task_b.wait_until_appear = lambda *a, **kw: True
        task_b._select_duration_tier = lambda tier: True
        workers = [prison_button(f'W{i}', (1, 1, 2, 2)) for i in range(10)]
        task_b.choose_idle_workers = lambda limit=None: list(workers)
        task_b._selected_workers = lambda image: (10, 18)
        chosen_seq = []

        def fake_select(pref):
            if not pref:
                return None
            chosen_seq.append(pref[0])
            return pref[0]

        task_b.select_recipe = fake_select
        task_b.verify_batch = lambda: chosen_seq[-1] == '牛仔布'
        task_b.batch_materials = lambda: [(2, 20)] if chosen_seq[-1] == '纯棉布料' else [(40, 20)]
        with patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='100/1300'), \
                patch('module.resonance.prison.OUTPUT.ocr', return_value='40'):
            self.assertTrue(task_b.start_batch(('纯棉布料', '牛仔布'), staff=False))
        self.assertEqual(chosen_seq, ['纯棉布料', '牛仔布'])
        self.assertEqual(task_b._last_started_recipe, '牛仔布')
        self.assertEqual(task_b._material_needs.get('棉花'), 18)

        # 3. staff_and_arrange_workshop skips rewind when assignments empty & caches no_good_traits
        task_e = ResonancePrison.__new__(ResonancePrison)
        task_e.config = SimpleNamespace(ResonancePrison_RearrangeWorkshop=True, ResonancePrison_LeaderRole='none')
        task_e._picker_no_good_traits = False
        task_e.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None)
        task_e.ui_ensure = lambda *a, **kw: True
        task_e.interval_clear = lambda *a, **kw: None
        task_e.appear = lambda btn, **kw: False
        task_e._open_workshop_editor = lambda: True
        full_bad = {
            (r, c): {'trait': '暴戾', 'busy': False, 'job': '', 'rate': 1, 'days': 5}
            for r in range(3) for c in range(6)
        }
        task_e.read_workshop_grid = lambda: (full_bad, '')
        open_calls = []
        rewinds = []
        task_e._open_seat_picker = lambda *a, **kw: (open_calls.append(1), True)[1]
        task_e._scan_picker_candidates = lambda **kw: ([{'trait': '贪吃', 'job': '', 'days': 5, 'role_match': True}],
                                                      2, True, [])
        task_e._rewind_picker_top = lambda **kw: rewinds.append(kw)
        task_e.staff_and_arrange_workshop(target=18)
        self.assertTrue(task_e._picker_no_good_traits)
        self.assertEqual(rewinds, [])
        self.assertEqual(len(open_calls), 1)
        task_e.staff_and_arrange_workshop(target=18)
        self.assertEqual(len(open_calls), 1)

        # 4. weekly_row stock empty fallback & procure_materials stops when swipe unchanged
        task_w = ResonancePrison.__new__(ResonancePrison)
        task_w.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            stuck_record_add=lambda _: None,
            click=lambda btn: None,
        )
        task_w.wait_until_still = lambda *a, **kw: True
        task_w.appear = lambda btn, **kw: btn in (assets.PRISON_WEEKLY, assets.PRISON_WEEKLY_ACCEPT)
        with patch('module.resonance.prison.WEEKLY_NAME.ocr', return_value='丝绸布料'), \
                patch('module.resonance.prison.WEEKLY_PROGRESS.ocr', return_value='0/1200'), \
                patch('module.resonance.prison.WEEKLY_STOCK.ocr', return_value=''), \
                patch('module.resonance.prison.WEEKLY_STEP.ocr', return_value='每交付60份'), \
                patch('module.resonance.prison.WEEKLY_ACTION.ocr', return_value='物资不足'):
            row = task_w.weekly_row(1)
        self.assertIsNotNone(row)
        self.assertEqual(row.stock, 0)

        task_p = ResonancePrison.__new__(ResonancePrison)
        swipes = []
        task_p.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            stuck_record_add=lambda _: None,
            swipe=lambda *a, **kw: swipes.append(a),
        )
        task_p._material_needs = {}
        task_p.ui_ensure = lambda *a, **kw: True
        task_p.wait_until_still = lambda *a, **kw: True
        task_p.loop = lambda **kw: [0]
        task_p.appear = lambda btn, **kw: btn is assets.PRISON_PROCURE
        task_p.procurement_cards = lambda *a, **kw: []
        with patch('module.resonance.prison.PROCURE_CAPACITY.ocr', return_value='1278/1300'):
            task_p.procure_materials({}, spend=False)
        self.assertEqual(len(swipes), 1)
        self.assertEqual(swipes[0], ((1170, 475), (870, 475)))

    def test_empty_workshop_seat_waits_for_the_add_control_and_retries_a_missed_tap(self):
        from module.resonance import assets as a
        from module.resonance.prison import ResonancePrison

        editor = load_image(str(self.fixtures / 'prison_shots' / 'editor_empty_seat.png'))
        entering = editor.copy()
        entering[582:646] = 0
        picker = load_image(a.PRISON_TEAM_CONFIRM.file)
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = Mock(image=editor)
        task.interval_timer = {}
        task.ui_additional = Mock(return_value=False)
        task.wait_until_still = Mock()
        clock = [100]

        def frames(**kwargs):
            for frame in (entering, editor, editor, picker):
                clock[0] += 2
                task.device.image = frame
                yield

        task.loop = frames
        with patch('module.base.timer.time', side_effect=lambda: clock[0]):
            self.assertTrue(task._open_seat_picker(2, 5))
        clicked = [call[0][0] for call in task.device.click.call_args_list]
        self.assertEqual(clicked[0].name, 'PRISON_EDITOR_CELL_2_5')
        self.assertEqual(clicked[1:], [a.PRISON_SEAT_ADD, a.PRISON_SEAT_ADD])
        self.assertEqual(a.PRISON_SEAT_ADD.button, (96, 605, 120, 631))

    def test_locked_workshop_cells_unlock_modal_prod_settle_and_gold_daily(self):
        from pathlib import Path
        import numpy as np
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison_production
        from module.resonance.prison import (
            ORDER_ACTION_DARK, ResonancePrison, _daily_action_gold, _is_locked_workshop_card, prison_button,
        )
        from module.resonance.prison_plan import plan_workshop_grid

        hazard = np.full((116, 193, 3), 40, dtype=np.uint8)
        hazard[:85, :10] = (230, 185, 20)
        hazard[:85, -10:] = (230, 185, 20)
        self.assertTrue(_is_locked_workshop_card(hazard))

        selected_empty = np.full((116, 193, 3), 40, dtype=np.uint8)
        selected_empty[:85, :3] = (230, 185, 20)
        selected_empty[88:115, 102:191] = (230, 185, 20)
        self.assertFalse(_is_locked_workshop_card(selected_empty))

        live_dir = Path('screenshots/resonance/prison-live')
        for fname in ('workshop_editor.png', 'production_current.png', 'production_preview.png'):
            if (live_dir / fname).is_file():
                rgb = load_image(str(live_dir / fname))
                for r in range(3):
                    for c in range(6):
                        x, y = 41 + 200 * c, 98 + 120 * r
                        self.assertFalse(_is_locked_workshop_card(rgb[y:y + 116, x:x + 193]), f'{fname} ({r},{c})')
        for fname in ('live_editor_5_locked.png', 'live_prod_5_locked.png'):
            if (live_dir / fname).is_file():
                rgb = load_image(str(live_dir / fname))
                for r in range(3):
                    for c in range(6):
                        x, y = 41 + 200 * c, 98 + 120 * r
                        expected = c >= 2
                        self.assertEqual(_is_locked_workshop_card(rgb[y:y + 116, x:x + 193]), expected, f'{fname} ({r},{c})')

        locked = {(r, c) for r in range(3) for c in range(2, 6)}
        pool = [{'trait': '热情', 'job': '包工头', 'rate': 6, 'days': 10, 'role': '织造', 'id': str(i)} for i in range(8)]
        planned = plan_workshop_grid(pool, existing_cells={}, target=18, locked_cells=locked)
        self.assertEqual(len(planned), 6)
        self.assertTrue(all((r, c) not in locked for r, c, _ in planned))

        task_l = ResonancePrison.__new__(ResonancePrison)
        task_l.config = SimpleNamespace(ResonancePrison_RearrangeWorkshop=True, ResonancePrison_LeaderRole='none')
        task_l._picker_no_good_traits = False
        task_l.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None)
        task_l.ui_ensure = lambda *a, **kw: True
        task_l.interval_clear = lambda *a, **kw: None
        task_l.appear = lambda btn, **kw: False
        task_l._open_workshop_editor = lambda: True
        occupied_6 = {
            (r, c): {'trait': '热情', 'busy': False, 'job': '', 'rate': 6, 'days': 10}
            for r in range(3) for c in range(2)
        }
        picker_calls = []

        def fake_read():
            task_l._editor_locked_cells = set(locked)
            return occupied_6, ''

        task_l.read_workshop_grid = fake_read
        task_l._open_seat_picker = lambda *a, **kw: (picker_calls.append(a), True)[1]
        task_l.staff_and_arrange_workshop(target=18)
        self.assertEqual(picker_calls, [])

        unlock_img = np.full((720, 1280, 3), 30, dtype=np.uint8)
        unlock_img[535:580, 100:450] = (90, 90, 89)
        unlock_img[535:580, 750:1150] = (67, 121, 228)
        self.assertTrue(ResonancePrison._unlock_area_modal(unlock_img))
        self.assertFalse(ResonancePrison._unsaved_editor_modal(unlock_img))
        if (live_dir / 'live_error_150005.png').is_file():
            err_img = load_image(str(live_dir / 'live_error_150005.png'))
            self.assertTrue(ResonancePrison._unlock_area_modal(err_img))
        if (live_dir / 'live_editor_5_locked.png').is_file():
            self.assertFalse(ResonancePrison._unlock_area_modal(load_image(str(live_dir / 'live_editor_5_locked.png'))))

        ov_clicks = []
        task_ov = ResonancePrison.__new__(ResonancePrison)
        task_ov.device = SimpleNamespace(
            image=unlock_img,
            screenshot=lambda: None,
            click=lambda btn: ov_clicks.append(btn.name),
        )
        task_ov.appear = lambda *a, **kw: False
        task_ov.appear_then_click = lambda *a, **kw: False
        task_ov._clear_prison_overlay()
        self.assertIn('PRISON_UNLOCK_CANCEL', ov_clicks)

        task_s = ResonancePrison.__new__(ResonancePrison)
        task_s._material_needs = {}
        task_s.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            stuck_record_add=lambda _: None,
            click=lambda btn: None,
            screenshot=lambda: None,
        )
        task_s.open_first_workshop = lambda index=0: True
        task_s.workshop_collection_button = lambda: None
        task_s.loop = lambda **kw: [0, 1, 2]
        task_s.ui_page_appear = lambda page, **kw: page is page_resonance_prison_production
        task_s.appear = lambda *a, **kw: True
        task_s.appear_then_click = lambda *a, **kw: True
        task_s.wait_until_appear = lambda *a, **kw: True
        task_s._select_duration_tier = lambda tier: True
        sel_seq = iter([None, None, (2, 6), (2, 6), (2, 6)])
        task_s._selected_workers = lambda image: next(sel_seq, (2, 6))
        workers = [prison_button(f'W{i}', (1, 1, 2, 2)) for i in range(2)]
        choose_calls = []

        def fake_choose(limit=None):
            res = task_s._selected_workers(task_s.device.image)
            choose_calls.append(res)
            return list(workers) if res else []

        task_s.choose_idle_workers = fake_choose
        task_s.select_recipe = lambda pref: pref[0]
        task_s.verify_batch = lambda: True
        with patch('module.resonance.prison.OUTPUT.ocr', return_value='10'):
            self.assertTrue(task_s.start_batch(('牛仔布',), staff=False))
        self.assertEqual(choose_calls, [(2, 6)])

        gold_img = np.full((720, 1280, 3), 240, dtype=np.uint8)
        gold_img[606:648, 885:1028] = (207, 151, 7)
        gray_img = np.full((720, 1280, 3), 240, dtype=np.uint8)
        gray_img[606:648, 885:1028] = (118, 118, 117)
        self.assertTrue(_daily_action_gold(gold_img))
        self.assertFalse(_daily_action_gold(gray_img))
        if (live_dir / 'live_daily_deliverable.png').is_file():
            deliv = load_image(str(live_dir / 'live_daily_deliverable.png'))
            self.assertTrue(_daily_action_gold(deliv))
            self.assertIn('交付', ORDER_ACTION_DARK.ocr(deliv))
        if (live_dir / 'daily_denim.png').is_file():
            insufficient = load_image(str(live_dir / 'daily_denim.png'))
            self.assertFalse(_daily_action_gold(insufficient))
            self.assertNotIn('交付', ORDER_ACTION_DARK.ocr(insufficient))

    def test_start_batch_fallback_cap_power_2x_and_transfer_bubble_guard(self):
        from pathlib import Path
        import numpy as np
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison_production
        from module.resonance.prison import ResonancePrison, _read_power, prison_button

        # 1. start_batch falls back to deferred recipe on attempt == 3 even if more starved recipes remain
        task_b = ResonancePrison.__new__(ResonancePrison)
        task_b._material_needs = {}
        task_b.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            stuck_record_add=lambda _: None,
            click=lambda btn: None,
            screenshot=lambda: None,
        )
        task_b.open_first_workshop = lambda index=0: True
        task_b.workshop_collection_button = lambda: None
        task_b.loop = lambda **kw: [0]
        task_b.ui_page_appear = lambda page, **kw: page is page_resonance_prison_production
        task_b.appear = lambda btn, **kw: True
        task_b.appear_then_click = lambda btn, **kw: True
        task_b.wait_until_appear = lambda *a, **kw: True
        task_b._select_duration_tier = lambda tier: True
        workers = [prison_button(f'W{i}', (1, 1, 2, 2)) for i in range(8)]
        selected_count = [8]
        task_b.choose_idle_workers = lambda limit=None: list(workers)
        task_b._selected_workers = lambda image: (selected_count[0], 18)

        def fake_trim(sel, target):
            del sel[target:]
            selected_count[0] = target
            return True

        task_b._trim_selected_workers = fake_trim
        chosen_seq = []

        def fake_select(pref):
            if not pref:
                return None
            chosen_seq.append(pref[0])
            return pref[0]

        task_b.select_recipe = fake_select
        task_b.verify_batch = lambda: chosen_seq[-1] == '牛仔布' and selected_count[0] <= 2
        task_b.batch_materials = lambda: [(100, 16)] if chosen_seq[-1] == '牛仔布' else [(0, 16)]
        with patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='1273/1300'), \
                patch('module.resonance.prison.OUTPUT.ocr', side_effect=lambda *a: str(selected_count[0] * 10)):
            self.assertTrue(task_b.start_batch(('牛仔布', '纯棉布料', '法兰绒', '岚心锦'), staff=False))
        self.assertEqual(chosen_seq, ['牛仔布', '纯棉布料', '法兰绒', '牛仔布'])
        self.assertEqual(selected_count[0], 2)
        self.assertEqual(task_b._last_started_recipe, '牛仔布')

        # 2. _read_power falls back to POWER_2X when POWER loses '/'
        sample = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch('module.resonance.prison.POWER.ocr', return_value='2170025800'), \
                patch('module.resonance.prison.POWER_2X.ocr', return_value=['21700/25800']):
            self.assertEqual(_read_power(sample), (21700, 25800))
        live_raw = Path('screenshots/resonance/prison-live/local_raw.png')
        if live_raw.is_file():
            self.assertEqual(_read_power(load_image(str(live_raw))), (21400, 25800))

        # 3. open_transfer_center locates room across bands (tolerating noisy OCR & 电力中心 offset)
        from module.resonance.prison import (
            RAW_BACKUP_WORKERS, _find_transfer_room_box, _raw_action_startable, _transfer_open_ready,
        )

        base_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        bubble_img = base_img.copy()
        bubble_img[296:344, 710:874] = (245, 190, 20)
        self.assertFalse(_transfer_open_ready(base_img))
        self.assertTrue(_transfer_open_ready(bubble_img))
        self.assertTrue(_raw_action_startable('开始生产'))
        self.assertTrue(_raw_action_startable('开生产'))
        self.assertFalse(_raw_action_startable('生产中'))
        if live_raw.is_file():
            self.assertEqual(RAW_BACKUP_WORKERS.ocr(load_image(str(live_raw))), '0/4')
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['电力中', '', '', '', '', '']):
            self.assertEqual(_find_transfer_room_box(base_img), (760, 595, 855, 635))

        frames = [base_img, base_img, bubble_img, bubble_img]
        state = {'idx': 0, 'opened': False}
        clicks = []
        swipes = []

        def fake_click(btn):
            clicks.append(btn.name)
            if btn.name == 'PRISON_TRANSFER_OPEN':
                state['opened'] = True

        task_t = ResonancePrison.__new__(ResonancePrison)
        task_t.device = SimpleNamespace(
            image=base_img,
            stuck_record_add=lambda _: None,
            swipe=lambda *a, **kw: swipes.append(a),
            click=fake_click,
        )
        task_t.ui_ensure = lambda *a, **kw: True
        task_t.wait_until_still = lambda *a, **kw: None

        def fake_loop(**kw):
            for idx, frame in enumerate(frames):
                task_t.device.image = frame
                state['idx'] = idx
                yield idx

        task_t.loop = fake_loop
        task_t.appear = lambda btn, **kw: (
            btn is assets.PRISON_TRANSFER if state['opened'] else btn is assets.PRISON_CENTER
        )
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr',
                   side_effect=[[''] * 6, ['电力中', '', '', '', '–中a', '']]):
            self.assertTrue(task_t.open_transfer_center())
        self.assertEqual(len(swipes), 1)
        self.assertEqual(clicks, ['PRISON_TRANSFER_ROOM', 'PRISON_TRANSFER_OPEN'])

    def test_transfer_room_ignores_power_center_suffix_and_tracks_panned_label(self):
        import numpy as np
        from module.resonance import assets, prison

        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        noisy = ['19/1', '07心', '3', '1', '1/13', '']
        with patch.object(prison.TRANSFER_FIELD, 'ocr', return_value=noisy) as ocr:
            self.assertIsNone(prison._find_transfer_room_box(image))
            ocr.return_value = noisy[:4] + ['缝运心', '']
            self.assertEqual(prison._find_transfer_room_box(image), (760, 596, 855, 636))
            label = assets.PRISON_TRANSFER_ROOM_LABEL
            self.addCleanup(label.clear_offset)
            image[539:560, 726:799] = load_image(label.file, label.area)
            self.assertEqual(prison._find_transfer_room_box(image), (797, 580, 892, 620))
            self.assertEqual(ocr.call_count, 2)

    def test_transfer_room_does_not_click_unverified_coordinates(self):
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.ui_ensure = Mock()
        task.appear = Mock(return_value=True)
        task.device = Mock()
        task._pan_to_transfer_room = Mock(return_value=None)
        self.assertFalse(task.open_transfer_center())
        task.device.click.assert_not_called()

    def test_non_graduate_overflow_transfer_sell_and_reserved_protection(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_plan import choose_transfer_city, should_transfer_overflow_products

        # 1. Decision helpers
        self.assertFalse(should_transfer_overflow_products((600, 1300), overflowed=False))
        self.assertTrue(should_transfer_overflow_products((1105, 1300), overflowed=False))
        self.assertTrue(should_transfer_overflow_products((380, 500), overflowed=False))
        self.assertTrue(should_transfer_overflow_products(None, overflowed=True))

        routes = {'海角城': (350, 350), '岚心城': (350, 350), '荒原站': (100, 475), '淘金乐园': (64, 500)}
        self.assertIsNone(choose_transfer_city('none', routes, fallback_any=False))
        self.assertEqual(choose_transfer_city('none', routes, fallback_any=True), '淘金乐园')
        routes_with_sell = dict(routes, 岚心城=(0, 350))
        self.assertEqual(choose_transfer_city('none', routes_with_sell, fallback_any=True), '岚心城')
        self.assertEqual(choose_transfer_city('cape', {'海角城': (100, 350), '岚心城': (0, 350)}, fallback_any=True), '海角城')

        # 2. transport_graduate_goods in overflow_mode with reserved uses fixed modal, skips reserved & ships excess
        modal_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        for col in range(2):
            x, y = 562 + 91 * col, 216
            modal_img[y:y + 86, x:x + 86] = np.arange(86, dtype=np.uint8)[None, :, None]
        tx_clicks = []
        state = {'screen': 'transfer', 'item': 0}

        def fake_click(btn):
            tx_clicks.append(btn.name)
            if btn.name == 'PRISON_TRANSFER_GOODS':
                state['screen'] = 'modal'
            elif btn.name.startswith('PRISON_TRANSFER_ITEM_'):
                state['screen'] = 'amount'
                state['item'] = int(btn.name.rsplit('_', 1)[-1])
            elif btn in (assets.PRISON_STORE_CANCEL, assets.PRISON_WEEKLY_CANCEL,
                         assets.PRISON_STORE_CONFIRM, assets.PRISON_WEEKLY_CONFIRM):
                state['screen'] = 'modal'
            elif btn is assets.PRISON_TRANSFER_CONFIRM:
                state['screen'] = 'transfer'

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(
            image=modal_img,
            stuck_record_add=lambda _: None,
            click=fake_click,
            screenshot=lambda: None,
            swipe=lambda *a, **kw: None,
        )
        task.wait_until_appear = lambda *a, **kw: True
        task.wait_until_still = lambda *a, **kw: None
        task.loop = lambda **kw: [0, 1]
        task._clear_prison_overlay = lambda: None

        def fake_appear(btn, **kw):
            if state['screen'] == 'transfer':
                return btn is assets.PRISON_TRANSFER
            if state['screen'] == 'amount':
                return btn in (assets.PRISON_STORE_AMOUNT, assets.PRISON_STORE_CANCEL, assets.PRISON_STORE_CONFIRM)
            return btn in (assets.PRISON_TRANSFER_GOODS_MODAL, assets.PRISON_TRANSFER_CONFIRM)

        def fake_appear_click(btn, **kw):
            if fake_appear(btn):
                fake_click(btn)
                return True
            return False

        task.appear = fake_appear
        task.appear_then_click = fake_appear_click
        with patch('module.resonance.prison.TRANSFER_MODAL_CITY_DARK.ocr', return_value=['海角城']), \
                patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['海角城']), \
                patch('module.resonance.prison.STORE_NAME.ocr', side_effect=lambda *a: '西服面料' if state['item'] == 0 else '牛仔布'), \
                patch('module.resonance.prison.STORE_AMOUNT.ocr', side_effect=lambda *a: '1/200' if state['item'] == 0 else '80/80'):
            ok = task.transport_graduate_goods(
                'none', {'海角城': (0, 350)}, True, overflow_mode=True, reserved={'西服面料': 500},
            )
        self.assertTrue(ok)
        self.assertNotIn('PRISON_TRANSFER_MAX_RADIO', tx_clicks)
        self.assertIn(assets.PRISON_STORE_CANCEL.name, tx_clicks)
        self.assertIn(assets.PRISON_STORE_CONFIRM.name, tx_clicks)

        # 3. run() invokes overflow transfer when Graduate=False, TransportOverflowSell=True, and warehouse overflows
        delays = []
        run_tx = []
        task_r = ResonancePrison.__new__(ResonancePrison)
        task_r.config = SimpleNamespace(
            config_name='test_cfg',
            ResonancePrison_WeeklyOrder=False,
            ResonancePrison_DailyOrder=False,
            ResonancePrison_DeleteBadDailyOrder=False,
            ResonancePrison_Procure=False,
            ResonancePrison_TransferStorage=False,
            ResonancePrison_AutoStaff=False,
            ResonancePrison_RearrangeWorkshop=False,
            ResonancePrison_LeaderRole='none',
            ResonancePrison_BatchDuration='auto',
            ResonancePrison_StartRaw=False,
            ResonancePrison_RawBackupStaff=False,
            ResonancePrison_TransportPrisoners=False,
            ResonancePrison_TransportSell='none',
            ResonancePrison_TransportOverflowSell=True,
            ResonancePrison_Admit=False,
            ResonancePrison_Graduate=False,
            task_delay=lambda **kw: delays.append(kw),
        )
        task_r._clear_prison_overlay = lambda: None
        task_r.device = SimpleNamespace(image=None)
        task_r.get_current_city = lambda: '云岫桥基地'
        task_r.goto_prison = lambda: True
        task_r.ui_goto_main = lambda: None
        task_r.collect_ready_raw = lambda: None
        task_r.collect_workshop_products = lambda index=0: (setattr(task_r, '_product_overflowed', True), False)[1]
        task_r.start_batch = lambda *a, **kw: (setattr(task_r, '_workshop_missing', True), False)[1]
        task_r.procure_materials = lambda *a, **kw: False
        task_r.open_transfer_center = lambda: True
        task_r.read_transfer_routes = lambda: ({'荒原站': (0, 475)}, True)
        task_r.transport_graduate_goods = lambda setting, routes, idle, **kw: (
            run_tx.append((setting, kw.get('overflow_mode'), kw.get('reserved'))), True
        )[1]
        with patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                patch('module.resonance.prison.RESIDENTS.ocr', return_value='32/132'):
            task_r.run()
        self.assertEqual(run_tx, [('none', True, {})])
        self.assertEqual(delays, [{'minute': 60}])

    def test_prisoner_modal_close_waits_and_run_reuses_valid_routes(self):
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        waits = []
        clicks = []
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(
            image=load_image(self.fixtures / 'prison_shots' / 'release_transfer.png'),
            click=lambda btn: clicks.append(btn.name),
        )
        task.appear = lambda btn, **kw: btn in (assets.PRISON_TRANSFER, assets.PRISON_RELEASE_LIST)
        task.appear_then_click = lambda *a, **kw: False
        task.loop = lambda **kw: [0]
        task.wait_until_still = lambda box, **kw: waits.append(box)
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', side_effect=[[''], ['32/132'], ['']]):
            self.assertFalse(task.transport_prisoners_from_city('修格里城', (32, 132), True))
        self.assertIn(assets.PRISON_RELEASE_LIST.name, clicks)
        self.assertIn((880, 240, 1265, 480), waits)

        # When both prisoner and overflow sell are needed and prisoner returns False,
        # run() reuses the already-read valid routes instead of re-OCR'ing a closing modal frame.
        read_calls = []
        sell_calls = []
        task_r = ResonancePrison.__new__(ResonancePrison)
        task_r.config = SimpleNamespace(
            config_name='test_cfg',
            ResonancePrison_WeeklyOrder=False,
            ResonancePrison_DailyOrder=False,
            ResonancePrison_DeleteBadDailyOrder=False,
            ResonancePrison_Procure=False,
            ResonancePrison_TransferStorage=False,
            ResonancePrison_AutoStaff=False,
            ResonancePrison_RearrangeWorkshop=False,
            ResonancePrison_LeaderRole='none',
            ResonancePrison_BatchDuration='auto',
            ResonancePrison_StartRaw=False,
            ResonancePrison_RawBackupStaff=False,
            ResonancePrison_TransportPrisoners=True,
            ResonancePrison_TransportSell='none',
            ResonancePrison_TransportOverflowSell=True,
            ResonancePrison_Admit=False,
            ResonancePrison_Graduate=False,
            task_delay=lambda **kw: None,
        )
        task_r._clear_prison_overlay = lambda: None
        task_r.device = SimpleNamespace(image=None)
        task_r.get_current_city = lambda: '修格里城'
        task_r.goto_prison = lambda: True
        task_r.ui_goto_main = lambda: None
        task_r.collect_ready_raw = lambda: None
        task_r.collect_workshop_products = lambda index=0: (setattr(task_r, '_product_overflowed', True), False)[1]
        task_r.start_batch = lambda *a, **kw: (setattr(task_r, '_workshop_missing', True), False)[1]
        task_r.procure_materials = lambda *a, **kw: False
        task_r.open_transfer_center = lambda: True
        task_r.read_transfer_routes = lambda: (
            read_calls.append(1),
            ({'修格里城': (75, 475), '荒原站': (0, 475)}, True) if len(read_calls) == 1 else ({}, False),
        )[1]
        task_r.transport_prisoners_from_city = lambda *a, **kw: False
        task_r.transport_graduate_goods = lambda setting, routes, idle, **kw: (
            sell_calls.append((routes, idle, kw.get('overflow_mode'))), True
        )[1]
        with patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                patch('module.resonance.prison.RESIDENTS.ocr', return_value='32/132'):
            task_r.run()
        self.assertEqual(len(read_calls), 1)
        self.assertEqual(sell_calls, [({'修格里城': (75, 475), '荒原站': (0, 475)}, True, True)])

    def test_guide_staffing_anti_steal_mild_formation_raw_hp_and_role_match(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import (
            CARD_HP, ResonancePrison, _is_picker_card_stationed, find_picker_rows, prison_number,
        )
        from module.resonance.prison_plan import (
            bad_pair_is_severe, grid_violations, order_prisoner_candidates,
            plan_workshop_grid, workshop_role_for_recipes,
        )

        # 1. Stationed house+number badge detection (synthetic + live screenshots)
        blank_card = np.full((207, 186, 3), 200, dtype=np.uint8)
        self.assertFalse(_is_picker_card_stationed(blank_card))
        stationed_card = np.full((207, 186, 3), 200, dtype=np.uint8)
        stationed_card[146:170, 144:180] = (90, 95, 110)
        stationed_card[150:166, 152:168] = (240, 240, 240)
        self.assertTrue(_is_picker_card_stationed(stationed_card))

        live_dir = Path('screenshots/resonance/prison-live')
        if (live_dir / 'raw_workers.png').is_file():
            raw_img = load_image(str(live_dir / 'raw_workers.png'))
            row_y = find_picker_rows(raw_img)[0]
            for col in (0, 1):
                x = 28 + 207 * col
                self.assertTrue(_is_picker_card_stationed(raw_img[row_y:row_y + 207, x:x + 186]))
        if (live_dir / 'quick_team.png').is_file():
            qt_img = load_image(str(live_dir / 'quick_team.png'))
            row_y = find_picker_rows(qt_img)[0]
            for col in (0, 1, 2):
                x = 28 + 207 * col
                card = qt_img[row_y:row_y + 207, x:x + 186]
                self.assertFalse(_is_picker_card_stationed(card))
                if col == 0:
                    import cv2
                    hp_crop = cv2.resize(card[34:58, 34:72], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                    self.assertEqual(prison_number(CARD_HP.ocr([hp_crop], direct_ocr=True)[0]), 90)

        # 2. Recipe-driven workshop role matching
        self.assertEqual(workshop_role_for_recipes(('纯棉布料', '牛仔布')), '织')
        self.assertEqual(workshop_role_for_recipes(('纯棉T恤', '阿妮塔连体衣')), '剪')
        self.assertEqual(workshop_role_for_recipes(()), '剪')

        # 3. Raw workshop candidate ranking: lazy/severe before mild before good, higher HP first
        ordered = order_prisoner_candidates([
            {'trait': '细致', 'days': 15, 'hp': 120, 'payload': 'good'},
            {'trait': '贪吃', 'days': 10, 'hp': 110, 'payload': 'mild_hi'},
            {'trait': '暴戾', 'days': 5, 'hp': 80, 'payload': 'severe_lo'},
            {'trait': '暴戾', 'days': 5, 'hp': 120, 'payload': 'severe_hi'},
            {'trait': '懒惰', 'days': 6, 'hp': 100, 'payload': 'lazy'},
        ], raw=True)
        self.assertEqual(ordered, ['severe_hi', 'lazy', 'severe_lo', 'mild_hi', 'good'])

        # 4. Mild bad traits vs severe pairs & Formation 1 fallback + role match preference
        self.assertFalse(bad_pair_is_severe('贪吃', '消极'))
        self.assertTrue(bad_pair_is_severe('贪吃', '暴戾'))

        mild_grid = {
            (0, 0): {'trait': '贪吃', 'busy': False},
            (0, 1): {'trait': '消极', 'busy': False},
            (1, 0): {'trait': '胆小', 'busy': False},
        }
        self.assertEqual(grid_violations(mild_grid)['bad_pairs'], [])

        # Plan with 0 good traits: fills mild traits into adjacent slots without placing severe pairs adjacent
        cands_f1 = [
            {'id': 's1', 'trait': '暴戾', 'job': '', 'role': '织造', 'rate': 9, 'days': 10},
            {'id': 's2', 'trait': '冲动', 'job': '', 'role': '织造', 'rate': 9, 'days': 10},
        ] + [
            {'id': f'm{i}', 'trait': ('贪吃', '消极', '胆小')[i % 3], 'job': '', 'role': '织造', 'rate': 5, 'days': 8}
            for i in range(6)
        ]
        f1_plan = plan_workshop_grid(cands_f1, existing_cells={}, target=6, workshop_role='织',
                                     locked_cells={(r, c) for r in range(3) for c in range(2, 6)})
        f1_grid = {(r, c): cand for r, c, cand in f1_plan}
        self.assertEqual(len(f1_grid), 6)
        self.assertEqual(grid_violations(f1_grid)['bad_pairs'], [])
        # First bad slot picks mild over severe, and workshop_role='织' beats '剪'
        role_cands = [
            {'id': 'cut', 'trait': '细致', 'job': '', 'role': '剪裁', 'rate': 8, 'days': 10},
            {'id': 'weave', 'trait': '细致', 'job': '', 'role': '织造', 'rate': 5, 'days': 10},
        ]
        role_plan = plan_workshop_grid(role_cands, existing_cells={}, target=1,
                                       locked_cells={(r, c) for r in range(3) for c in range(6) if (r, c) != (1, 2)},
                                       workshop_role='织')
        self.assertEqual(role_plan[0][2]['id'], 'weave')

        # 5. Exhaustion cache skips scanning/picking in subsequent workshops and raw rooms
        task_m = ResonancePrison.__new__(ResonancePrison)
        task_m.config = SimpleNamespace(ResonancePrison_RearrangeWorkshop=True, ResonancePrison_LeaderRole='auto')
        task_m._picker_no_good_traits = False
        task_m._picker_exhausted_mfg = False
        task_m.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None)
        task_m.ui_ensure = lambda *a, **kw: True
        task_m.interval_clear = lambda *a, **kw: None
        task_m.appear = lambda btn, **kw: False
        task_m._open_workshop_editor = lambda: True
        read_grid_calls = []
        open_picker_calls = []
        task_m.read_workshop_grid = lambda: (read_grid_calls.append(1), ({(0, 0): {'trait': '细致', 'busy': False, 'job': '包工头', 'rate': 5, 'days': 5, 'is_leader': True}}, '包工头'))[1]
        task_m._open_seat_picker = lambda *a, **kw: (open_picker_calls.append(1), True)[1]
        task_m._scan_picker_candidates = lambda **kw: ([], 0, True, [])
        task_m.staff_and_arrange_workshop(target=18, workshop_role='织')
        self.assertTrue(task_m._picker_exhausted_mfg)
        self.assertEqual(len(read_grid_calls), 1)
        self.assertEqual(len(open_picker_calls), 1)

        with patch('module.resonance.prison.EDITOR_LEADER_TOP.ocr', return_value='包工头'):
            task_m.staff_and_arrange_workshop(target=18, workshop_role='织')
        self.assertEqual(len(read_grid_calls), 1)
        self.assertEqual(len(open_picker_calls), 1)

        task_r = ResonancePrison.__new__(ResonancePrison)
        task_r._picker_exhausted_raw = False
        task_r.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None)
        task_r.appear = lambda btn, **kw: btn is assets.PRISON_TEAM_SELECT
        raw_clicks = []
        task_r.appear_then_click = lambda btn, **kw: (raw_clicks.append(btn.name), True)[1]
        task_r.wait_until_appear = lambda *a, **kw: True
        task_r.loop = lambda **kw: [0]
        with patch('module.resonance.prison.PICKED_TEAM.ocr', return_value='0/9'), \
                patch('module.resonance.prison.find_picker_rows', return_value=[]):
            self.assertFalse(task_r.fill_team_picker(9, raw=True))
        self.assertTrue(task_r._picker_exhausted_raw)
        task_r._fill_raw_tab(9, is_backup=False)
        self.assertEqual(raw_clicks, [])

    def test_graduate_city_prices_and_recipe_availability(self):
        from module.resonance.columba import load_columba_data
        from module.resonance.prison_plan import graduate_recipe_order, plan_workshop_recipe_order

        products = load_columba_data()['products']
        order, scores = graduate_recipe_order('lanxin', set(), products, {})
        self.assertEqual(order[:3], ('阿妮塔连体衣', '蕾丝连衣裙', '羊绒衫'))
        self.assertEqual(scores['蕾丝连衣裙'], 1525)
        cape, scores = graduate_recipe_order('cape', set(), products, {})
        self.assertEqual(cape[0], '羊绒衫')
        self.assertNotIn('蕾丝连衣裙', scores)
        low = {'蕾丝连衣裙': {'sell': {'海角城': {'price': 1010}}}}
        self.assertEqual(graduate_recipe_order('cape', set(), products, low)[0][-1], '蕾丝连衣裙')
        live = {'真丝睡衣': {'sell': {'岚心城': {'price': 6000}}}}
        self.assertEqual(graduate_recipe_order('lanxin', set(), products, live)[0][0], '真丝睡衣')
        self.assertEqual(graduate_recipe_order('auto', {'西服', '西服面料'}, products, {})[0][0], '西服')
        self.assertEqual(plan_workshop_recipe_order(
            order, known_stock={name: 60 for name in order}, graduate=True), order)

    def test_graduate_price_failure_and_drawer_fallback(self):
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task._graduate_mode = True
        with patch('module.resonance.columba.fetch_prices', side_effect=OSError('offline')) as fetch:
            order = task._graduate_priority('lanxin')
            self.assertEqual(order, task._graduate_priority('none'))
            fetch.assert_called_once()
        task.select_recipe = Mock(side_effect=[None, order[1]])
        task.appear = Mock(return_value=True)
        self.assertEqual(task._select_batch_recipe(order), order[1])
        self.assertEqual([call[0][0] for call in task.select_recipe.call_args_list], [order[:1], order[1:]])
        task.select_recipe = Mock(return_value=None)
        task.appear.return_value = False
        self.assertIsNone(task._select_batch_recipe(order))
        task.select_recipe.assert_called_once_with(order[:1])

    def test_unlock_hint_uses_recorded_inventory_and_research_threshold(self):
        from module.resonance.prison_plan import LEVELING_RECIPES, recipe_unlock_hint
        from module.resonance.prison_state import format_prison_status

        owned = set(LEVELING_RECIPES) - {'蕾丝连衣裙'}
        self.assertFalse(recipe_unlock_hint(36, set()))
        self.assertFalse(recipe_unlock_hint(35, owned))
        status = format_prison_status({'summary': {'level': 36}, 'owned_recipes': sorted(owned)})
        self.assertIn('蕾丝连衣裙', status['meta_line'])
        self.assertIn('研发中心 Lv36', ''.join(status['overview_lines']))
        self.assertFalse(recipe_unlock_hint(36, LEVELING_RECIPES))
        self.assertIn('7号自由港', recipe_unlock_hint(60, LEVELING_RECIPES))

    def test_profit_recipe_priority_proactive_procure_and_raw_defaults(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison, recipe_priority
        from module.resonance.prison_plan import (
            GRADUATE_RECIPES, LEVELING_FALLBACK_RECIPES, LEVELING_RECIPES, RAW_ROOMS,
        )

        # 1. Profit-ranked graduate and leveling fallback recipes
        self.assertEqual(GRADUATE_RECIPES[:2], ('真丝睡衣', '阿妮塔连体衣'))
        for name in ('西服', '羽绒服', '蕾丝连衣裙', '羊绒衫'):
            self.assertIn(name, GRADUATE_RECIPES)
        self.assertEqual(set(LEVELING_FALLBACK_RECIPES), set(LEVELING_RECIPES))
        self.assertEqual(recipe_priority(26, False, [])[0], '真丝睡衣')
        self.assertEqual(recipe_priority(26, False, ['牛仔布'])[:2], ('牛仔布', '真丝睡衣'))

        # 2. Raw defaults aligned to guide
        self.assertEqual(max(RAW_ROOMS['plant'], key=lambda _: 1), '棉花')
        self.assertEqual(max(RAW_ROOMS['animal'], key=lambda _: 1), '蚕丝')
        self.assertEqual(max(RAW_ROOMS['sewing'], key=lambda _: 1), '缝纫工具包')
        self.assertEqual(max(RAW_ROOMS['artificial'], key=lambda _: 1), '太空棉')
        task = ResonancePrison.__new__(ResonancePrison)
        task._graduate_recipes = GRADUATE_RECIPES
        task._material_needs, task._known_stock, task._recipe_ratios = {}, {}, {}
        task._refresh_material_needs({}, [], True)
        self.assertEqual(set(task._material_needs), {'亚麻', '蚕丝', '绣线', '缝纫工具包', '太空棉', '芳纶纤维'})

        # 3. Proactive high-value procurement respects warehouse headroom, reserves, and 蚕丝 exclusion
        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        img[546:610, 748 + 8:748 + 68] = np.arange(60, dtype=np.uint8)[None, :, None]
        task_p = ResonancePrison.__new__(ResonancePrison)
        task_p.device = SimpleNamespace(image=img)
        task_p._material_needs = {}
        task_p._planned_raw = 0

        with patch('module.resonance.prison.PROCURE_TITLE.ocr', return_value=['丝绸布料订单']), \
                patch('module.resonance.prison.PROCURE_AMOUNT.ocr', return_value=['60']), \
                patch('module.resonance.prison.PROCURE_COUNT.ocr', return_value=['60/200']):
            # Allowed proactively when free_raw (900) leaves >= 15%/100 headroom after buying 60
            self.assertTrue(task_p.procurement_fits(884, (400, 1300), reserved={}, raw_needs={}))
            self.assertEqual(task_p._procure_plan, ('丝绸布料', 60))
            # Rejected proactively when headroom drops below buffer (1300-1200-60 = 40 < 195)
            self.assertFalse(task_p.procurement_fits(884, (1200, 1300), reserved={}, raw_needs={}))
            # Allowed when urgently needed as long as free_raw >= 60
            self.assertTrue(task_p.procurement_fits(884, (1200, 1300), reserved={}, raw_needs={'丝绸布料': 10}))
            # Rejected if input 蚕丝 is reserved by an order (200 - 60 = 140 < 180)
            self.assertFalse(task_p.procurement_fits(884, (400, 1300), reserved={'蚕丝': 180}, raw_needs={}))

        with patch('module.resonance.prison.PROCURE_TITLE.ocr', return_value=['蚕丝订单']), \
                patch('module.resonance.prison.PROCURE_AMOUNT.ocr', return_value=['60']), \
                patch('module.resonance.prison.PROCURE_COUNT.ocr', return_value=['60/200']):
            self.assertFalse(task_p.procurement_fits(884, (400, 1300), reserved={}, raw_needs={}))

        # 4. select_recipe prefers longest match so 西服面料 is not shadowed by 西服
        card_img = np.full((720, 1280, 3), 200, dtype=np.uint8)
        clicks = []

        class _SelDev:
            image = card_img

            def click(self, btn):
                clicks.append((btn.name, btn.area))

            def screenshot(self):
                return self.image

        task_s = ResonancePrison.__new__(ResonancePrison)
        task_s.device = _SelDev()
        task_s.interval_clear = lambda *a, **kw: None
        task_s.wait_until_still = lambda *a, **kw: None
        task_s.loop = lambda **kw: [0, 1]
        state_s = {'folded': True}

        def fake_appear(btn, **kw):
            if btn is assets.PRISON_FOLD:
                return state_s['folded']
            if btn is assets.PRISON_EXPAND:
                return not state_s['folded']
            return False

        def fake_click_match(btn, **kw):
            if btn is assets.PRISON_FOLD:
                state_s['folded'] = False
                return True
            return False

        task_s.appear = fake_appear
        task_s.appear_then_click = fake_click_match
        with patch.object(assets.TEMPLATE_PRISON_RECIPE_LOCK, 'match_result', return_value=(0.1, None)), \
                patch('module.resonance.prison.RECIPE_LABELS.ocr',
                      side_effect=[['西服面料剪裁法'] + [''] * 20]):
            picked = task_s.select_recipe(('西服', '西服面料'))
        self.assertEqual(picked, '西服面料')
        self.assertEqual(len(clicks), 1)

    def test_workshop_medical_handling_and_transfer_settle_retry(self):
        import cv2
        import numpy as np
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison_workshop
        from module.resonance.prison import ResonancePrison, _has_medical_event

        # 1. _has_medical_event detection on synthetic and real screenshots
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.assertFalse(_has_medical_event(blank))
        med_img = blank.copy()
        med_img[605:665, 315:380] = (220, 30, 30)
        self.assertTrue(_has_medical_event(med_img))

        live_dir = Path('screenshots/resonance/prison-live')
        if (live_dir / 'workshop.png').is_file():
            self.assertFalse(_has_medical_event(load_image(str(live_dir / 'workshop.png'))))
        if (live_dir / 'workshop_medical.jpg').is_file():
            m_real = cv2.cvtColor(
                cv2.resize(cv2.imread(str(live_dir / 'workshop_medical.jpg')), (1280, 720)),
                cv2.COLOR_BGR2RGB,
            )
            self.assertTrue(_has_medical_event(m_real))

        # 2. handle_workshop_medical clicks until alert disappears, and no-ops when absent
        task_noop = ResonancePrison.__new__(ResonancePrison)
        task_noop.device = SimpleNamespace(image=blank)
        self.assertFalse(task_noop.handle_workshop_medical())

        task_med = ResonancePrison.__new__(ResonancePrison)
        clicks = []
        state = {'remaining': 2}

        def fake_click_med(btn):
            clicks.append(btn.name)
            state['remaining'] -= 1
            if state['remaining'] <= 0:
                task_med.device.image = blank

        task_med.device = SimpleNamespace(image=med_img.copy(), click=fake_click_med)
        task_med.ui_page_appear = lambda page, **kw: page is page_resonance_prison_workshop
        task_med.loop = lambda **kw: [0, 1, 2]
        with patch('module.resonance.prison.Timer.reached', return_value=True):
            self.assertTrue(task_med.handle_workshop_medical())
        self.assertEqual(clicks, ['PRISON_MEDICAL_HANDLE', 'PRISON_MEDICAL_HANDLE'])

        # 3. open_transfer_center waits for panel settle; read_transfer_routes retries once if sliding
        waits = []
        bubble_img = blank.copy()
        bubble_img[296:344, 710:874] = (245, 190, 20)
        tx_state = {'opened': False}

        def fake_click_tx(btn):
            if btn.name == 'PRISON_TRANSFER_OPEN':
                tx_state['opened'] = True

        task_tx = ResonancePrison.__new__(ResonancePrison)
        task_tx.device = SimpleNamespace(image=blank, swipe=lambda *a, **kw: None, click=fake_click_tx)
        task_tx.ui_ensure = lambda *a, **kw: True
        task_tx.wait_until_still = lambda box, **kw: waits.append(box)
        task_tx.loop = lambda **kw: [setattr(task_tx.device, 'image', f) or i for i, f in enumerate([blank, bubble_img, bubble_img])]
        task_tx.appear = lambda btn, **kw: btn is assets.PRISON_TRANSFER if tx_state['opened'] else btn is assets.PRISON_CENTER
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['', '', '', '', '转运中心', '']):
            self.assertTrue(task_tx.open_transfer_center())
        self.assertIn((880, 240, 1275, 480), waits)

        settled_frame = blank.copy()
        settled_frame[84:108, 200:252] = 245
        settled_frame[85:115, 85:110] = (63, 126, 251)
        task_r = ResonancePrison.__new__(ResonancePrison)
        task_r.device = SimpleNamespace(image=blank)
        route_waits = []

        def settle_route(box, **kw):
            route_waits.append(box)
            task_r.device.image = settled_frame

        task_r.wait_until_still = settle_route
        with patch('module.resonance.prison.TRANSFER_ROUTE_CITY.ocr',
                   side_effect=[['里城', '城', '站', '立乐园', '林场', ',城'],
                                ['修格里城', '海角城', '荒原站', '淘金乐园', '维蒂林场', '岚心城']]), \
                patch('module.resonance.prison.TRANSFER_ROUTE_CAP.ocr',
                      side_effect=[['5/475', '1/350', '0/475', '4/500', '0/0', '/350'],
                                   ['475/475', '341/350', '0/475', '64/500', '0/0', '0/350']]):
            routes, idle_fleet = task_r.read_transfer_routes()
        self.assertEqual(route_waits, [(880, 240, 1275, 480)])
        self.assertEqual(routes.get('海角城'), (341, 350))
        self.assertEqual(routes.get('岚心城'), (0, 350))
        self.assertTrue(idle_fleet)

    @unittest.skipIf(os.environ.get('GITHUB_ACTIONS') == 'true', 'OCR output differs with the upstream toolkit')
    def test_live_transfer_goods_modal_bands_and_item_grid(self):
        import cv2
        from module.base.utils import load_image
        from module.resonance.prison import (
            TRANSFER_FIELD, TRANSFER_MODAL_CITY_DARK, _find_transfer_modal_city_bands, parse_transfer_city,
        )

        shot = self.fixtures / 'prison_shots' / 'transfer_goods_modal.png'
        img = load_image(shot)
        bands = _find_transfer_modal_city_bands(img)
        self.assertEqual(len(bands), 5)
        self.assertEqual([b[2] for b in bands], [False, False, False, False, True])

        cities = []
        for y0, y1, is_blue in bands:
            crop = cv2.resize(img[y0:min(y1, y0 + 40), 235:435], None, fx=2, fy=2)
            ocr = TRANSFER_FIELD if is_blue else TRANSFER_MODAL_CITY_DARK
            raw = ocr.ocr([crop], direct_ocr=True)
            cities.append(parse_transfer_city(raw[0] if raw else ''))
        self.assertEqual(cities, ['修格里城', '海角城', '荒原站', '淘金乐园', '维蒂林场'])

        occupied = []
        for row in range(3):
            for col in range(6):
                x, y = 562 + 91 * col, 216 + 92 * row
                if y + 86 <= 500 and float(img[y:y + 86, x:x + 86].std()) >= 22.0:
                    occupied.append((row, col))
        self.assertEqual(occupied, [(0, 0), (0, 1)])

        # Live transfer_main_routes.png: full city/capacity numbers and fleet readiness without mocks
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison
        routes_shot = self.fixtures / 'prison_shots' / 'transfer_main_routes.png'
        routes_img = load_image(routes_shot)
        task_p = ResonancePrison.__new__(ResonancePrison)
        parsed_routes, idle_fleet = task_p._parse_transfer_routes(routes_img)
        self.assertEqual(parsed_routes, {
            '修格里城': (475, 500),
            '海角城': (341, 350),
            '荒原站': (475, 475),
            '淘金乐园': (64, 500),
            '岚心城': (0, 350),
        })
        self.assertTrue(idle_fleet)

        # Controlled drag (zero-fling) scrolls smoothly until 岚心城 appears
        import numpy as np
        page0 = np.zeros((720, 1280, 3), dtype=np.uint8)
        page1 = np.ones((720, 1280, 3), dtype=np.uint8) * 20
        page1[216:302, 562:648] = np.arange(86, dtype=np.uint8)[None, :, None]
        drags = []
        clicks = []
        task_d = ResonancePrison.__new__(ResonancePrison)

        def fake_drag(p1, p2, **kw):
            drags.append((p1, p2, kw.get('hold_duration')))
            task_d.device.image = page1

        def fake_click(btn):
            clicks.append(btn.name)
            if btn is assets.PRISON_TRANSFER_CONFIRM:
                task_d.device.image = routes_img

        task_d.device = SimpleNamespace(
            image=page0,
            click=fake_click,
            drag=fake_drag,
            screenshot=lambda: None,
        )
        task_d.appear = lambda btn, **kw: (
            btn is assets.PRISON_TRANSFER if clicks and clicks[-1] == assets.PRISON_TRANSFER_CONFIRM.name
            else btn in (assets.PRISON_TRANSFER, assets.PRISON_TRANSFER_GOODS_MODAL, assets.PRISON_TRANSFER_CONFIRM)
        )
        task_d.appear_then_click = lambda btn, **kw: (fake_click(btn), True)[1] if task_d.appear(btn) else False
        task_d.wait_until_appear = lambda *a, **kw: True
        task_d.wait_until_still = lambda *a, **kw: None
        task_d.loop = lambda **kw: [0, 1]
        task_d._clear_prison_overlay = lambda: None
        with patch('module.resonance.prison.TRANSFER_MODAL_CITY_DARK.ocr',
                   side_effect=['修格里城', '海角城', '荒原站', '淘金乐园', '维蒂林场', '海角城', '岚心城', '维蒂林场', '', '']):
            ok = task_d.transport_graduate_goods('none', parsed_routes, True, overflow_mode=True)
        self.assertTrue(ok)
        self.assertEqual(drags, [((320, 460), (320, 260), 0.15)])
        self.assertIn('PRISON_TRANSFER_CITY_岚心城', clicks)

        # Secondary freight-cost confirmation popup on native 1280x720 screenshot
        from module.resonance.prison import OFFSET
        goods_confirm_img = load_image(
            self.fixtures / 'prison_shots' / 'transfer_goods_confirm.png'
        )
        self.assertTrue(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.match(goods_confirm_img, offset=OFFSET))
        self.assertFalse(assets.PRISON_TRANSFER_GOODS_MODAL.match(goods_confirm_img, offset=OFFSET))
        self.assertFalse(assets.PRISON_TRANSFER.match(goods_confirm_img, offset=OFFSET))

        confirm_clicks = []
        task_g = ResonancePrison.__new__(ResonancePrison)
        task_g.interval_timer = {}

        def fake_click_g(btn):
            confirm_clicks.append(btn.name)
            if btn.name == 'PRISON_TRANSFER_GOODS':
                task_g.device.image = img
            elif btn is assets.PRISON_TRANSFER_CONFIRM:
                task_g.device.image = goods_confirm_img
            elif btn is assets.PRISON_WEEKLY_ACCEPT_CONFIRM:
                task_g.device.image = routes_img

        task_g.device = SimpleNamespace(image=routes_img, click=fake_click_g, screenshot=lambda: None)
        task_g.appear = lambda btn, **kw: btn.match(task_g.device.image, offset=kw.get('offset', OFFSET))
        task_g.appear_then_click = (
            lambda btn, **kw: (fake_click_g(btn), True)[1] if task_g.appear(btn, **kw) else False
        )
        task_g.wait_until_appear = lambda *a, **kw: True
        task_g.wait_until_still = lambda *a, **kw: None
        task_g.loop = lambda **kw: [0, 1, 2]
        task_g._clear_prison_overlay = lambda: None
        ok2 = task_g.transport_graduate_goods('cape', {'海角城': (341, 350)}, True)
        self.assertTrue(ok2)
        self.assertIn(assets.PRISON_TRANSFER_CONFIRM.name, confirm_clicks)
        self.assertIn(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.name, confirm_clicks)

    @unittest.skipIf(os.environ.get('GITHUB_ACTIONS') == 'true',
                     'runner cnocr drops traits on the transport modal')
    def test_transfer_candidates_recognize_new_skin_release_card(self):
        import numpy as np

        from module.resonance import assets, prison
        from module.resonance.prison import ADMISSION_TRAITS, transfer_prisoner_candidates

        diag = load_image(self.fixtures / 'prison_shots' / 'transfer_target_20261220.png')
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[264:348, 768:1112] = diag
        self.assertTrue(assets.PRISON_RELEASE_CARD_NEW.match(
            frame, offset=(480, 49, 490, 138), similarity=0.88))
        with patch.object(prison, 'prisoner_rarity', return_value='purple'), \
                patch.object(prison.TRANSFER_FIELD, 'ocr', return_value=['消极']):
            candidates = transfer_prisoner_candidates(frame)
        self.assertEqual(candidates, [(1088, 316, ADMISSION_TRAITS.index('消极'))])

    def test_transfer_candidates_match_left_column_bottom_card(self):
        import numpy as np

        from module.resonance import prison
        from module.resonance.prison import ADMISSION_TRAITS, transfer_prisoner_candidates

        diag = load_image(self.fixtures / 'prison_shots' / 'transfer_target_20261220_2221.png')
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[490:574, 283:627] = diag
        with patch.object(prison, 'prisoner_rarity', return_value='purple'), \
                patch.object(prison.TRANSFER_FIELD, 'ocr', return_value=['消极']):
            candidates = transfer_prisoner_candidates(frame)
        self.assertEqual(candidates, [(603, 544, ADMISSION_TRAITS.index('消极'))])

    def test_transfer_prisoner_candidates_replay(self):
        from module.resonance.prison import ADMISSION_TRAITS, ResonancePrison, TRANSFER_FIELD, transfer_prisoner_candidates

        root = self.fixtures / 'prison_shots'
        for name, expected in (
            ('transfer_mixed_rarities', ['冲动', '贪婪', '消极', '贪婪']),
            ('transfer_scrolled', ['贪婪', '冲动', '胆小', '贪婪', '懒惰', '孤僻']),
            ('transfer_prisoners_modal', ['执拗', '贪婪', '执拗', '暴戾', '冲动', '贪吃']),
        ):
            with self.subTest(name=name):
                frame = load_image(root / (name + '.png'))
                actual = transfer_prisoner_candidates(frame)
                self.assertEqual([ADMISSION_TRAITS[rank] for _, _, rank in actual], expected)
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=frame)
        self.assertEqual(task._transfer_fee(), 0)
        with patch.object(TRANSFER_FIELD, 'ocr', return_value=['孤4'] + ['?'] * 5):
            self.assertEqual([ADMISSION_TRAITS[rank] for _, _, rank in transfer_prisoner_candidates(frame)], ['孤僻'])

    def test_transfer_right_column_card_survives_fractional_scroll(self):
        import cv2
        import numpy as np

        from module.resonance.prison import TRANSFER_FIELD, transfer_prisoner_candidates

        root = self.fixtures / 'prison_shots'
        frame = load_image(root / 'transfer_scrolled.png')
        transform = np.float32([[1, 0, 0], [0, 1, -62.125]])
        returned = cv2.warpAffine(frame, transform, (1280, 720))
        mixed = load_image(root / 'transfer_mixed_rarities.png')
        with patch.object(TRANSFER_FIELD, 'ocr', side_effect=lambda crops, **kw: ['细致'] * len(crops)):
            self.assertIn((1088, 359, 0), transfer_prisoner_candidates(frame))
            self.assertIn((1088, 297, 0), transfer_prisoner_candidates(returned))
            self.assertNotIn((1088, 512, 0), transfer_prisoner_candidates(mixed))

    def test_weekly_then_six_daily_rows_keep_only_unverified_clicks(self):
        from collections import deque

        import numpy as np

        from module.device.device import Device
        from module.exception import GameTooManyClickError
        from module.resonance import assets, prison

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        device = task.device = Device.__new__(Device)
        device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        device.click_record = deque(maxlen=15)
        task.wait_until_still = Mock(return_value=True)
        task.ui_ensure = Mock()
        task._save_prison_state = Mock()
        page = assets.PRISON_WEEKLY
        task.appear = lambda button, **kwargs: button is page
        confirmed = True

        def click(button):
            device.click_record_add(button)
            device.click_record_check()
            if confirmed:
                y = button.area[1] - (5 if page is assets.PRISON_WEEKLY else 7)
                device.image[:, 1105:1175] = 0
                device.image[y + 27:y + 36, 1105:1175] = (65, 125, 250)

        device.click = Mock(side_effect=click)
        with patch.object(prison.WEEKLY_NAME, 'ocr', return_value='棉花枕头'), \
                patch.object(prison.WEEKLY_PROGRESS, 'ocr', return_value='0/120'), \
                patch.object(prison.WEEKLY_STOCK, 'ocr', return_value='0'), \
                patch.object(prison.WEEKLY_STEP, 'ocr', return_value='60'), \
                patch.object(prison.WEEKLY_ACTION, 'ocr', return_value='物资不足'):
            for index in (0, 1, 2, 3, 4, 0):
                self.assertIsNotNone(task.weekly_row(index))

        page = assets.PRISON_DAILY
        confirmed = True
        device.click.reset_mock()
        with patch.object(prison.ORDER_ROW, 'ocr', side_effect=[['棉花枕头']] * 6 + [['暂无']] * 2), \
                patch.object(prison.ORDER_NAMES, 'ocr', return_value='棉花枕头'), \
                patch.object(prison.ORDER_AMOUNT, 'ocr', return_value='10'), \
                patch.object(prison.ORDER_STOCK, 'ocr', return_value='0'), \
                patch.object(prison.ORDER_ACTION, 'ocr', return_value='物资不足'), \
                patch.object(prison.ORDER_ACTION_DARK, 'ocr', return_value='物资不足'), \
                patch.object(prison.ORDER_ACTION_BRIGHT, 'ocr', return_value='物资不足'):
            self.assertEqual(task.deliver_daily_orders(allowed_recipes=['棉花枕头']), ['棉花枕头'] * 6)
        self.assertEqual(device.click.call_count, 6)
        self.assertEqual(list(device.click_record), [])

        confirmed = False
        device.click_record.extend(['PRISON_WEEKLY_ROW'] * 11)
        page = assets.PRISON_WEEKLY
        with self.assertRaises(GameTooManyClickError):
            task.weekly_row(1)

    def test_transfer_scroll_undo_single_stationary_mistap(self):
        import numpy as np
        from module.resonance.prison import ResonancePrison, _transfer_mistap

        before, after = np.vsplit(load_image(self.fixtures / 'prison_shots/transfer_mistap.png'), 2)
        self.assertEqual(_transfer_mistap(before, after), 374)
        self.assertIsNone(_transfer_mistap(after, before))
        self.assertIsNone(_transfer_mistap(before, np.roll(after, 20, axis=0)))
        task = ResonancePrison.__new__(ResonancePrison)
        task.appear = task.wait_until_still = Mock(return_value=True)
        task.device = Mock(image=before)
        frames = iter([after, before])
        task.device.drag.side_effect = lambda *a, **kw: setattr(task.device, 'image', next(frames))
        task.device.click.side_effect = lambda btn: setattr(task.device, 'image', before)
        with TemporaryDirectory() as tmp:
            task.config = SimpleNamespace(SCREEN_SHOT_SAVE_FOLDER=tmp, Emulator_ControlMethod='minitouch')
            self.assertEqual(task._scroll_transfer_prisoners(1), 0)
            self.assertEqual(task.device.click.call_args[0][0].button, (595, 366, 611, 382))
            self.assertEqual([c[0][0][0] for c in task.device.drag.call_args_list], [230, 715])
            task.device.click.side_effect = None
            frames = iter([after])
            self.assertIsNone(task._scroll_transfer_prisoners(1))
            self.assertEqual(task.device.drag.call_count, 3)

    def test_transfer_scroll_saves_failed_frame_pair(self):
        from tempfile import TemporaryDirectory

        import numpy as np

        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        before = np.zeros((720, 1280, 3), dtype=np.uint8)
        after = np.full_like(before, 80)
        task.device = Mock(image=before)
        task.appear = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task.device.drag.side_effect = lambda *args, **kwargs: setattr(task.device, 'image', after)
        with TemporaryDirectory() as temp:
            task.config = SimpleNamespace(SCREEN_SHOT_SAVE_FOLDER=temp, Emulator_ControlMethod='minitouch')
            self.assertIsNone(task._scroll_transfer_prisoners(-1))
            snapshot, = (Path(temp) / 'prison_transfer_scroll').glob('*.png')
            saved = load_image(snapshot)
            np.testing.assert_array_equal(saved[:720], before)
            np.testing.assert_array_equal(saved[720:], after)
        task.device.click_record_remove.assert_not_called()

    def test_transfer_scroll_verifies_overlap_after_a_long_drag(self):
        import cv2
        import numpy as np

        from module.resonance.prison import PRISON_RELEASE_VIEW, _transfer_scroll_delta

        x1, y1, x2, y2 = PRISON_RELEASE_VIEW
        before = load_image(self.fixtures / 'prison_shots' / 'transfer_full.png')[y1:y2, x1:x2].copy()
        after = before.copy()
        distance = 260
        after[:-distance] = before[distance:]
        after[:8] = 0  # The fixed viewport edge does not move with the cards.
        self.assertEqual(_transfer_scroll_delta(before, after, -1), -distance)
        self.assertEqual(_transfer_scroll_delta(after, before, 1), distance)
        self.assertEqual(_transfer_scroll_delta(before, before, 1), 0)
        noisy = before.copy()
        noisy[:, ::2] = np.minimum(noisy[:, ::2].astype(np.uint16) + 1, 255)
        self.assertGreater(cv2.absdiff(before, noisy).mean(), 0.35)
        self.assertEqual(_transfer_scroll_delta(before, noisy, 1), 0)
        self.assertEqual(_transfer_scroll_delta(before, noisy, -1), 0)
        after[:len(after) - distance] = 0
        self.assertIsNone(_transfer_scroll_delta(before, after, -1))
        fractional = cv2.warpAffine(
            before, np.float32([[1, 0, 0], [0, 1, -260.5]]), (x2 - x1, y2 - y1),
        )
        self.assertIn(_transfer_scroll_delta(before, fractional, -1), (-261, -260))
        self.assertIn(_transfer_scroll_delta(fractional, before, 1), (260, 261))

    def test_transfer_scroll_uses_the_whole_overlap_to_distinguish_similar_rows(self):
        import numpy as np

        from module.resonance.prison import _transfer_scroll_delta

        before, after = np.vsplit(load_image(self.fixtures / 'prison_shots' / 'transfer_scroll_overlap.png'), 2)
        self.assertEqual(_transfer_scroll_delta(before, after, -1), -166)

    def test_transfer_scroll_replays_both_live_selection_glows(self):
        import numpy as np

        from module.resonance.prison import _transfer_scroll_delta

        root = self.fixtures / 'prison_shots'
        for stamp, distance in (('1796788990508', 153), ('1796789722826', 152)):
            with self.subTest(stamp=stamp):
                before, after = np.vsplit(load_image(root / ('transfer_scroll_' + stamp + '.png')), 2)
                self.assertEqual(_transfer_scroll_delta(before, after, -1), -distance)
                self.assertEqual(_transfer_scroll_delta(after, before, 1), distance)

    def test_transfer_scroll_avoids_repeating_row_alias_and_stationary_highlight(self):
        import cv2
        import numpy as np

        from module.resonance.prison import PRISON_RELEASE_VIEW, _transfer_scroll_delta

        x1, y1, x2, y2 = PRISON_RELEASE_VIEW
        picker = load_image(self.fixtures / 'prison_shots' / 'release_picker.png')[y1:y2, x1:x2]
        # Repeat identical rows across the 76 px template band while keeping row 4 distinct at y=420..560.
        row_a, row_b = picker[140:280], picker[280:420]
        tile = np.vstack([row_a, row_a, row_a, row_b, row_a])
        h, w = picker.shape[:2]
        base = tile[:h]
        for shift, exp_down, exp_up in (
            (139.5, (-140, -139), (139, 140)),
            (140.0, (-140,), (140,)),
            (140.5, (-141, -140), (140, 141)),
        ):
            after = cv2.warpAffine(tile, np.float32([[1, 0, 0], [0, 1, -shift]]), (w, tile.shape[0]))[:h]
            self.assertIn(_transfer_scroll_delta(base, after, -1), exp_down)
            self.assertIn(_transfer_scroll_delta(after, base, 1), exp_up)

        # Simulated accidental card highlight without scrolling must not match a 140/280 px alias.
        highlighted = base.copy()
        cv2.rectangle(highlighted, (32, 144), (348, 274), (245, 225, 160), 4)
        self.assertGreater(cv2.absdiff(base[:, 30:350], highlighted[:, 30:350]).mean(), 1.0)
        self.assertIsNone(_transfer_scroll_delta(base, highlighted, 1))
        self.assertIsNone(_transfer_scroll_delta(base, highlighted, -1))

    def test_transfer_selects_an_overlapping_edge_card_once_when_scroll_rounds(self):
        import numpy as np

        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task._transfer_fee = Mock(side_effect=[0, 745])
        task._scroll_transfer_prisoners = Mock(side_effect=[0, 0, -140, 0, 0])
        task.appear = Mock(return_value=True)
        task.loop = Mock(return_value=[None])

        def select(button):
            x1, y1, x2, y2 = button.button
            task.device.image[y1:y2, x1:x2] = 255

        task.device.click.side_effect = select
        with patch('module.resonance.prison.transfer_prisoner_candidates',
                   side_effect=[[(603, 329, 0)]] + [[(603, 193, 0)]] * 3):
            self.assertEqual(task._select_transfer_prisoners(2), 1)
        task.device.click.assert_called_once()

    def test_transfer_target_mismatch_saves_only_card_controls_and_prevents_click(self):
        from tempfile import TemporaryDirectory

        import numpy as np

        from module.resonance.prison import ResonancePrison

        frame = load_image(self.fixtures / 'prison_shots' / 'transfer_scrolled.png')
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = Mock(image=frame)
        task.appear = Mock(return_value=True)
        task._transfer_fee = Mock(return_value=0)
        task._scroll_transfer_prisoners = Mock(return_value=0)
        with TemporaryDirectory() as temp:
            task.config = SimpleNamespace(SCREEN_SHOT_SAVE_FOLDER=temp)
            with patch('module.resonance.prison.transfer_prisoner_candidates',
                       side_effect=[[(1088, 296, 0)], [(1088, 296, 0)], [(1088, 296, 5)]]):
                self.assertIsNone(task._select_transfer_prisoners(1))
            snapshot, = (Path(temp) / 'prison_transfer_target').glob('*.png')
            np.testing.assert_array_equal(load_image(snapshot), frame[243:327, 768:1112])
        task.device.click.assert_not_called()
        task._transfer_fee.assert_called_once()

    def test_transfer_selects_live_right_column_card_at_y546(self):
        import numpy as np

        from module.resonance.prison import (
            ADMISSION_TRAITS, PRISON_RELEASE_VIEW, ResonancePrison, transfer_prisoner_candidates,
        )

        root = self.fixtures / 'prison_shots'
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[492:576, 768:1112] = load_image(root / 'transfer_target_y546.png')
        # The diagnostic omits the portrait. Replay an eligible rarity stripe from a full card.
        reference = load_image(root / 'transfer_scrolled.png')
        frame[566:575, 682:746] = reference[379:388, 682:746]
        self.assertEqual(transfer_prisoner_candidates(frame), [(1088, 546, ADMISSION_TRAITS.index('消极'))])
        self.assertEqual(transfer_prisoner_candidates(np.roll(frame, 1, axis=0)), [])

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = Mock(image=np.roll(frame, -1, axis=0))
        task._transfer_fee = Mock(side_effect=[0, 2193])
        task._scroll_transfer_prisoners = Mock(return_value=0)
        task.appear = Mock(return_value=True)
        task.loop = Mock(return_value=[None])

        def scroll(direction):
            if direction < 0:
                task.device.image = frame
            return 0

        def select(button):
            self.assertEqual(button.button, (1079, 500, 1097, 518))
            self.assertLessEqual(PRISON_RELEASE_VIEW[1], 546 - 54)
            self.assertLessEqual(546 - 21, PRISON_RELEASE_VIEW[3])
            x1, y1, x2, y2 = button.button
            frame[y1:y2, x1:x2] = 255

        task._scroll_transfer_prisoners.side_effect = scroll
        task.device.click.side_effect = select
        self.assertEqual(task._select_transfer_prisoners(1), 1)
        task.device.click.assert_called_once()
        self.assertEqual(task._transfer_fee.call_count, 2)

    def test_transfer_dispatch_preview_allows_only_a_verified_transport(self):
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        root = self.fixtures / 'prison_shots'
        routes = load_image(root / 'transfer_main_routes.png')
        modal = load_image(root / 'transfer_prisoners_modal.png')
        preview = load_image(root / 'transfer_prisoners_confirm.png')
        release = load_image(root / 'release_confirm.png')
        done = load_image(root / 'transfer_prisoners_dispatched.png')
        for residents, modal_res, vacancies, message, dialog, expected in (
            ((129, 132), '128/132', 4, '是否消耗4483将4 名囚犯送至云岫桥基地', preview, True),
            ((128, 132), '129/132', 3, '是否消耗3362将3名囚犯送至云岫桥基地', preview, True),
            ((129, 132), '128/133', 3, '是否消耗3362将3奖囚犯送至云岫桥基地', preview, True),
            ((113, 132), '113/132', 19, '是否消耗41656将19%囚犯送至云岫桥基地', preview, True),
            ((116, 132), '116/132', 16, '是否消耗35078将15奖囚犯送至云岫桥基地', preview, None),
            ((116, 132), '116/132', 16, '是否消耗35078将16奖囚犯送至岚心城', preview, None),
            ((116, 132), '116/132', 16, '是否放生并将16奖囚犯送至云岫桥基地', preview, None),
            ((116, 132), '116/132', 16, '是否消耗35078将16奖囚犯送至云岫桥基地', release, None),
        ):
            with self.subTest(residents=residents, modal_res=modal_res, message=message, release=dialog is release):
                task = ResonancePrison.__new__(ResonancePrison)
                task.wait_until_still = Mock(return_value=True)
                task.wait_until_appear = Mock(return_value=True)
                task._select_transfer_prisoners = Mock(return_value=vacancies)
                task.loop = Mock(return_value=range(3))
                task.device = Mock(image=routes)
                clicks = []

                def click(button):
                    clicks.append(button.name)
                    if button.name == 'PRISON_TRANSFER_PRISONERS':
                        task.device.image = modal
                    elif button.name == 'PRISON_TRANSFER_PRISONERS_CONFIRM':
                        task.device.image = dialog
                    elif button is assets.PRISON_WEEKLY_ACCEPT_CONFIRM:
                        task.device.image = done
                    elif button is assets.PRISON_WEEKLY_ACCEPT_CANCEL:
                        task.device.image = modal

                def click_if_visible(button, offset, interval):
                    if not task.appear(button, offset=offset):
                        return False
                    click(button)
                    return True

                task.device.click.side_effect = click
                task.appear_then_click = click_if_visible
                with patch('module.resonance.prison.TRANSFER_FIELD.ocr',
                           side_effect=[[''], [modal_res], [message]]) as ocr:
                    self.assertIs(task.transport_prisoners_from_city('七号自由港', residents, True), expected)
                    self.assertEqual(ocr.call_count, 2 if dialog is release else 3)
                task._select_transfer_prisoners.assert_called_once_with(vacancies)
                self.assertEqual(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.name in clicks, expected is True)
                self.assertEqual(assets.PRISON_WEEKLY_ACCEPT_CANCEL.name in clicks, expected is None)

    def test_transfer_waits_for_prisoner_convoy_even_with_an_idle_fleet(self):
        from module.resonance.prison import ResonancePrison

        root = self.fixtures / 'prison_shots'
        routes = load_image(root / 'transfer_main_routes.png')
        dispatched = load_image(root / 'transfer_prisoners_dispatched.png')
        idle = routes.copy()
        idle[74:218, :804] = routes[226:370, :804]
        empty = idle.copy()
        empty[74:218, :804] = 210
        goods_second_slot = idle.copy()
        goods_second_slot[226:370, :804] = routes[74:218, :804]
        task = ResonancePrison.__new__(ResonancePrison)
        task.config = SimpleNamespace()
        task.device = SimpleNamespace()
        task.open_transfer_center = Mock(return_value=True)
        task.appear = Mock(return_value=False)
        for name, image, jobs, can_dispatch in (
            ('idle with unreadable label', idle, [], True),
            ('empty and locked slots', empty, [], True),
            ('goods with unreadable label', routes, [], True),
            ('goods in second slot', goods_second_slot, [], True),
            ('prisoners outbound', dispatched, ['囚犯运输-去程'], False),
            ('prisoners returning', dispatched, ['囚犯运输-返程'], False),
            ('active and unreadable', dispatched, [''], False),
            ('active and OCR missed row', dispatched, [], False),
        ):
            with self.subTest(name=name), \
                    patch('module.resonance.prison.TRANSFER_ROUTE_CITY.ocr', return_value=['岚心城']), \
                    patch('module.resonance.prison.TRANSFER_ROUTE_CAP.ocr', return_value=['0/350']), \
                    patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=jobs) as ocr, \
                    patch('module.resonance.prison.prisoner_transport_status', return_value='enabled') as status:
                task.device.image = image
                task._run_transfer_center('岚心城', (129, 132), False, False, 'none')
                self.assertEqual(status.call_count, int(can_dispatch))
                if can_dispatch:
                    ocr.assert_not_called()
                else:
                    self.assertEqual(len(ocr.call_args[0][0]), 1)

    def test_transport_prisoners_scroll_select_and_verify_dispatch_count(self):
        import numpy as np

        from module.resonance import assets
        from module.resonance.prison import OFFSET, TRANSFER_FIELD, ResonancePrison

        root = self.fixtures / 'prison_shots'
        routes_img = load_image(root / 'transfer_main_routes.png')
        modal_img = load_image(root / 'transfer_prisoners_modal.png')
        confirm_img = load_image(root / 'transfer_prisoners_confirm.png')
        done_img = load_image(root / 'transfer_prisoners_dispatched.png')

        self.assertTrue(assets.PRISON_TRANSFER.match(modal_img, offset=OFFSET))
        self.assertTrue(assets.PRISON_TRANSFER.match(done_img, offset=OFFSET))
        self.assertTrue(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.match(confirm_img, offset=OFFSET))
        self.assertFalse(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.match(modal_img, offset=OFFSET))
        self.assertFalse(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.match(done_img, offset=OFFSET))

        fourth_row = load_image(root / 'transfer_full.png')[419:559, 159:1122]
        listing = np.concatenate((modal_img[136:559, 159:1122], fourth_row,
                                  modal_img[559:575, 159:1122]))
        top = 140
        selected = []
        clicks = []
        task = ResonancePrison.__new__(ResonancePrison)
        task.config = SimpleNamespace(Emulator_ControlMethod='minitouch')
        task.interval_timer = {}

        def render():
            task.device.image = modal_img.copy()
            task.device.image[136:575, 159:1122] = listing[top:top + 439]

        def drag(start, end, **kwargs):
            nonlocal top
            top = 140 if end[1] < start[1] else 0
            render()

        def fake_click(btn):
            clicks.append(btn.name)
            if btn.name == 'PRISON_TRANSFER_PRISONERS':
                render()
            elif btn.name == 'PRISON_TRANSFER_SELECT_CARD':
                selected.append(btn.button)
                x1, y1, x2, y2 = btn.button
                task.device.image[y1:y2, x1:x2] = 255
            elif btn.name == 'PRISON_TRANSFER_PRISONERS_CONFIRM':
                task.device.image = confirm_img
            elif btn is assets.PRISON_WEEKLY_ACCEPT_CONFIRM:
                task.device.image = done_img
            elif btn is assets.PRISON_WEEKLY_ACCEPT_CANCEL:
                render()

        task.device = Mock(image=routes_img, click=fake_click, drag=Mock(side_effect=drag))
        task.appear = lambda btn, **kw: btn.match(task.device.image, offset=kw.get('offset', OFFSET))
        task.appear_then_click = lambda btn, **kw: (fake_click(btn), True)[1] if task.appear(btn, **kw) else False
        task.wait_until_still = lambda *a, **kw: True
        task.wait_until_appear = lambda *a, **kw: True
        task._transfer_fee = lambda: 745 * len(selected)
        task.loop = lambda **kw: [0, 1, 2]

        transfer_ocr = TRANSFER_FIELD.ocr

        def read_transfer_field(crops, **kwargs):
            if crops[0].shape[:2] == (31, 85) and modal_img is not full_img:
                return [modal_res]
            return transfer_ocr(crops, **kwargs)

        full_img = load_image(root / 'transfer_full.png')
        modal_res = '131/132'
        with patch.object(TRANSFER_FIELD, 'ocr', side_effect=read_transfer_field):
            self.assertTrue(task.transport_prisoners_from_city('七号自由港', (131, 132), True))
        task.device.drag.assert_any_call((230, 288), (230, 432), segments=4, shake=(0, 0),
                                         point_random=(0, 0, 0, 0), shake_random=(0, 0, 0, 0),
                                         hold_duration=0.25, name='PRISON_TRANSFER_SCROLL')
        task.device.swipe.assert_not_called()
        # 孤僻 in the fourth row outranks every initially visible candidate.
        self.assertEqual(selected, [(1079, 466, 1097, 484)])
        self.assertEqual(clicks, [
            'PRISON_TRANSFER_PRISONERS',
            'PRISON_TRANSFER_SELECT_CARD',
            'PRISON_TRANSFER_PRISONERS_CONFIRM',
            assets.PRISON_WEEKLY_ACCEPT_CONFIRM.name,
        ])

        clicks.clear()
        selected.clear()
        task.device.image = routes_img
        modal_res = '128/132'
        with patch.object(TRANSFER_FIELD, 'ocr', side_effect=read_transfer_field):
            self.assertIsNone(task.transport_prisoners_from_city('七号自由港', (129, 132), True))
        self.assertEqual(len(selected), 4)
        self.assertIn(assets.PRISON_WEEKLY_ACCEPT_CANCEL.name, clicks)
        self.assertNotIn(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.name, clicks)

        clicks.clear()
        modal_img = full_img
        task.device.image = routes_img
        self.assertIsNone(task.transport_prisoners_from_city('七号自由港', (131, 132), True))
        self.assertEqual(clicks, ['PRISON_TRANSFER_PRISONERS', assets.PRISON_RELEASE_LIST.name])

        # A toast leaves the candidate list unopened.
        clicks2 = []
        task2 = ResonancePrison.__new__(ResonancePrison)
        task2.device = SimpleNamespace(image=routes_img, click=lambda btn: clicks2.append(btn.name))
        task2.appear = lambda btn, **kw: btn is assets.PRISON_TRANSFER
        task2.wait_until_still = lambda *a, **kw: None
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['暂无可运回的囚犯']):
            self.assertFalse(task2.transport_prisoners_from_city('修格里城', (32, 132), True))
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['暂无可用车队']):
            self.assertIsNone(task2.transport_prisoners_from_city('修格里城', (32, 132), True))
        self.assertEqual(clicks2, ['PRISON_TRANSFER_PRISONERS'] * 2)

    def test_raw_workers_and_transfer_city_fuzzy_fallbacks(self):
        import numpy as np
        from module.resonance.prison import _read_raw_workers, parse_transfer_city

        self.assertEqual(parse_transfer_city('_岚沁'), '岚心城')
        self.assertEqual(parse_transfer_city('岚心'), '岚心城')

        blank = np.zeros((320, 820, 3), dtype=np.uint8)
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='99'), \
                patch('module.resonance.prison.RAW_WORKERS_2X.ocr', return_value=['99']):
            self.assertEqual(_read_raw_workers(blank), (9, 9))
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='39'), \
                patch('module.resonance.prison.RAW_WORKERS_2X.ocr', return_value=['39']):
            self.assertEqual(_read_raw_workers(blank, known_max=9), (3, 9))
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value=''), \
                patch('module.resonance.prison.RAW_WORKERS_2X.ocr', return_value=['9/9']):
            self.assertEqual(_read_raw_workers(blank), (9, 9))

    def test_workshop_edit_button_skips_garbled_and_active_bars(self):
        import numpy as np
        from module.resonance.prison import ResonancePrison

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
        task.appear = lambda btn, offset=0: False
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['车', 'i', '', '颁']):
            self.assertIsNone(task.workshop_edit_button())
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['瓣i', '', '领取']):
            self.assertIsNone(task.workshop_edit_button())
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['', '车编', '生产', '']):
            btn = task.workshop_edit_button()
            self.assertIsNotNone(btn)
            self.assertEqual(btn.area[0], 1012)

    def test_nav_dimmed_raw_start_empty_animal_pan_and_transfer_grace(self):
        import numpy as np
        from pathlib import Path
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison_workshop
        from module.resonance.prison import RAW_CYCLE_COST, ResonancePrison
        from module.resonance.prison_plan import workshop_nav_card_box

        # 1. Workshop nav switch & close work when dimmed modal hides PRISON_WORKSHOP template
        nav_img = np.full((720, 1280, 3), 40, dtype=np.uint8)
        for idx in range(5):
            x0, _, x1, _ = workshop_nav_card_box(idx)
            nav_img[300:435, x0 + 10:x1 - 10] = (67, 92, 141)
        ws_img = np.full((720, 1280, 3), 40, dtype=np.uint8)

        task_nav = ResonancePrison.__new__(ResonancePrison)
        nav_clicks = []
        nav_state = {'cur': 0}

        def click_nav(btn):
            nav_clicks.append(btn.name)
            if btn.name == 'PRISON_WORKSHOP_NAV_2':
                nav_state['cur'] = 1
                task_nav.device.image = ws_img
            elif btn.name == 'PRISON_WORKSHOP_NAV_CLOSE':
                task_nav.device.image = ws_img

        task_nav.device = SimpleNamespace(image=nav_img, click=click_nav)
        task_nav.loop = lambda **kw: [0, 1, 2]
        task_nav.ui_page_appear = lambda page, **kw: page is page_resonance_prison_workshop
        task_nav.appear = lambda btn, **kw: btn is assets.OP_BACK
        with patch('module.resonance.prison.WORKSHOP_NAV_TITLE.ocr', return_value='车间导航'), \
                patch('module.resonance.prison.WORKSHOP_HEADER.ocr', side_effect=lambda *a: f'{nav_state["cur"] + 1}号生产车间'), \
                patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['车间编辑', '生产']):
            self.assertTrue(task_nav.switch_workshop_via_nav(1))
            self.assertIn('PRISON_WORKSHOP_NAV_2', nav_clicks)
            task_nav.device.image = nav_img
            with patch('module.resonance.prison.Timer.reached', return_value=True):
                self.assertTrue(task_nav._close_workshop_nav())
            self.assertIn('PRISON_WORKSHOP_NAV_CLOSE', nav_clicks)

        # 2. start_raw_batch confirms when RAW_START turns empty for 3 frames, stays False if '开始生产' remains
        def _make_raw_task():
            t = ResonancePrison.__new__(ResonancePrison)
            t.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None)
            t.appear = lambda btn, **kw: btn is assets.PRISON_RAW
            t.loop = lambda **kw: range(4)
            t._planned_raw = 0
            t._raw_workers_max = 9
            return t

        t_ok = _make_raw_task()
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='9/9'), \
                patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='100/1300'), \
                patch('module.resonance.prison.POWER.ocr', return_value='20000/27000'), \
                patch('module.resonance.prison.RAW_POWER_COST.ocr', return_value='900'), \
                patch('module.resonance.prison.RAW_DEPOSIT.ocr', return_value='1500000'), \
                patch('module.resonance.prison.RAW_CYCLE_COST.ocr', return_value='75'), \
                patch('module.resonance.prison.RAW_YIELD.ocr', return_value='467'), \
                patch('module.resonance.prison.PRISON_FIELD.ocr', return_value=['', '']), \
                patch('module.resonance.prison.RAW_START.ocr', side_effect=['开始生产', '开始生产', '', '', '']):
            self.assertTrue(t_ok.start_raw_batch('棉花'))
            self.assertEqual(t_ok._planned_raw, 18)

        t_stay = _make_raw_task()
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='9/9'), \
                patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='100/1300'), \
                patch('module.resonance.prison.POWER.ocr', return_value='20000/27000'), \
                patch('module.resonance.prison.RAW_POWER_COST.ocr', return_value='900'), \
                patch('module.resonance.prison.RAW_DEPOSIT.ocr', return_value='1500000'), \
                patch('module.resonance.prison.RAW_CYCLE_COST.ocr', return_value='75'), \
                patch('module.resonance.prison.RAW_YIELD.ocr', return_value='467'), \
                patch('module.resonance.prison.RAW_START.ocr', return_value='开始生产'):
            self.assertFalse(t_stay.start_raw_batch('棉花'))
            self.assertEqual(t_stay._planned_raw, 0)

        for raw_name in ('raw_tools.png', 'local_raw.png'):
            fp = Path('screenshots/resonance/prison-live') / raw_name
            if fp.is_file():
                self.assertEqual(RAW_CYCLE_COST.ocr(load_image(str(fp))), '0')

        # 3. raw_room('animal') pans left when template sits on right edge (x2 >= 1240)
        from module.base.button import Button
        edge_btn = Button(area={'resonance': (1204, 276, 1276, 296)}, color={'resonance': (0, 0, 0)},
                          button={'resonance': (1204, 276, 1276, 296)}, name='TEMPLATE_PRISON_RAW_ANIMAL')
        panned_btn = Button(area={'resonance': (650, 276, 722, 296)}, color={'resonance': (0, 0, 0)},
                            button={'resonance': (650, 276, 722, 296)}, name='TEMPLATE_PRISON_RAW_ANIMAL')
        raw_swipes = []
        raw_clicks = []
        raw_state = {'entered': False}

        def click_raw(btn):
            raw_clicks.append(btn.area)
            raw_state['entered'] = True

        task_raw = ResonancePrison.__new__(ResonancePrison)
        task_raw.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            swipe=lambda *a, **kw: raw_swipes.append(kw.get('name')),
            click=click_raw,
        )
        task_raw.ui_ensure = lambda *a, **kw: True
        task_raw.wait_until_still = lambda *a, **kw: None
        task_raw.loop = lambda **kw: [0, 1]
        task_raw.appear = lambda btn, **kw: btn is assets.PRISON_RAW if raw_state['entered'] else btn is assets.PRISON_CENTER
        task_raw.appear_then_click = lambda *a, **kw: False
        with patch.object(assets.TEMPLATE_PRISON_RAW_ANIMAL, 'match_result',
                          side_effect=[(0.99, edge_btn), (0.99, panned_btn)]):
            self.assertTrue(task_raw.raw_room('animal'))
        self.assertEqual(raw_swipes, ['PRISON_PAN_RAW'])
        self.assertEqual(raw_clicks, [(650, 451, 722, 471)])

        # 4. open_transfer_center must NOT click OP_BACK on transient loading frame after PRISON_TRANSFER_OPEN
        base_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        bubble_img = base_img.copy()
        bubble_img[296:344, 710:874] = (245, 190, 20)
        tx_frames = [bubble_img, base_img, base_img]
        tx_step = {'i': 0, 'clicked_open': False, 'back_clicked': False}
        tx_clicks = []

        task_tx = ResonancePrison.__new__(ResonancePrison)
        task_tx.device = SimpleNamespace(
            image=base_img,
            swipe=lambda *a, **kw: None,
            click=lambda btn: (tx_clicks.append(btn.name),
                               tx_step.__setitem__('clicked_open', True) if btn.name == 'PRISON_TRANSFER_OPEN' else None),
        )
        task_tx.ui_ensure = lambda *a, **kw: True
        task_tx.wait_until_still = lambda *a, **kw: None

        def tx_loop(**kw):
            for idx, frame in enumerate(tx_frames):
                tx_step['i'] = idx
                task_tx.device.image = frame
                yield idx

        def tx_appear(btn, **kw):
            # Step 0: zoomed room with bubble -> PRISON_CENTER=True
            # Step 1: transient loading frame right after clicking PRISON_TRANSFER_OPEN -> all center/transfer False
            # Step 2: arrived on PRISON_TRANSFER
            if btn is assets.PRISON_TRANSFER:
                return tx_step['i'] == 2
            if btn is assets.PRISON_CENTER:
                return not tx_step['clicked_open']
            return False

        def tx_appear_then_click(btn, **kw):
            if btn is assets.OP_BACK:
                tx_step['back_clicked'] = True
                tx_clicks.append('OP_BACK')
                return True
            return False

        task_tx.loop = tx_loop
        task_tx.appear = tx_appear
        task_tx.appear_then_click = tx_appear_then_click
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['', '', '', '', '转运中心', '']):
            self.assertTrue(task_tx.open_transfer_center())
        self.assertFalse(tx_step['back_clicked'])
        self.assertNotIn('OP_BACK', tx_clicks)
        self.assertIn('PRISON_TRANSFER_OPEN', tx_clicks)

    def test_fill_raw_tab_retries_switch_aborts_wrong_tab_and_recognizes_full_picker(self):
        import numpy as np
        from pathlib import Path
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison_team
        from module.resonance.prison import ResonancePrison

        full_shot = Path('screenshots/resonance/prison_team_full_20261204.png')
        if full_shot.is_file():
            img_full = load_image(str(full_shot))
            self.assertTrue(any(btn.match(img_full, offset=(5, 5)) for btn in page_resonance_prison_team.check_button))

        main_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        main_img[278:316, 540:880] = 240
        backup_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        backup_img[278:316, 885:1225] = 240

        # 1. Backup tab never switches -> must return early without opening PRISON_RAW_SELECT_TEAM
        t_abort = ResonancePrison.__new__(ResonancePrison)
        t_abort.device = SimpleNamespace(image=main_img)
        t_abort.loop = lambda **kw: [0, 1]
        abort_clicks = []
        t_abort.appear_then_click = lambda btn, **kw: abort_clicks.append(btn.name) or True
        t_abort._fill_raw_tab(4, is_backup=True)
        self.assertEqual(abort_clicks, ['PRISON_RAW_RESERVE_TAB', 'PRISON_RAW_RESERVE_TAB'])

        # 2. First tap swallowed, second tap switches -> opens full picker where PRISON_TEAM_SELECT=False
        #    and exits cleanly via PRISON_TEAM_CONFIRM when 0 workers added
        t_retry = ResonancePrison.__new__(ResonancePrison)
        t_retry.device = SimpleNamespace(image=main_img)
        t_retry.loop = lambda **kw: [0, 1, 2]
        retry_state = {'tab_taps': 0, 'in_picker': False, 'clicks': []}

        def retry_appear_then_click(btn, **kw):
            retry_state['clicks'].append(btn.name)
            if btn is assets.PRISON_RAW_RESERVE_TAB:
                retry_state['tab_taps'] += 1
                if retry_state['tab_taps'] >= 2:
                    t_retry.device.image = backup_img
                return True
            if btn is assets.PRISON_RAW_SELECT_TEAM:
                retry_state['in_picker'] = True
                return True
            if btn is assets.PRISON_TEAM_CONFIRM:
                retry_state['in_picker'] = False
                return True
            if btn is assets.PRISON_RAW_TEAM_TAB:
                t_retry.device.image = main_img
                return True
            return False

        t_retry.appear_then_click = retry_appear_then_click
        t_retry.appear = lambda btn, **kw: (
            (btn is assets.PRISON_TEAM_CONFIRM if retry_state['in_picker'] else btn is assets.PRISON_RAW)
        )
        t_retry.wait_until_appear = lambda btn, **kw: (
            True if btn is assets.PRISON_TEAM_CONFIRM else False
        )
        t_retry.fill_team_picker = Mock(return_value=False)
        t_retry._fill_raw_tab(4, is_backup=True)
        self.assertEqual(retry_state['tab_taps'], 2)
        self.assertIn('PRISON_RAW_SELECT_TEAM', retry_state['clicks'])
        self.assertIn('PRISON_TEAM_CONFIRM', retry_state['clicks'])
        self.assertIn('PRISON_RAW_TEAM_TAB', retry_state['clicks'])

    def test_cross_run_ledger_reconciliation_power_reserve_and_precise_scheduling(self):
        import numpy as np
        import tempfile
        import time
        from pathlib import Path
        from module.resonance import prison_state
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_plan import (
            compute_prison_delay_minutes, max_feasible_workers, plan_workshop_recipe_order,
            raw_power_reserve_for_needs, remaining_order_deficits,
        )

        # 1. Quantitative deficits & cross-run anti-duplication ordering
        base = ('法兰绒', '纯棉布料', '牛仔裤', '牛仔布')
        demands = {'法兰绒': 60, '纯棉布料': 120}
        self.assertEqual(remaining_order_deficits(demands, {'法兰绒': 60}), {'纯棉布料': 120})
        ordered_covered = plan_workshop_recipe_order(base, demands, {'法兰绒': 60}, {'法兰绒': 1})
        self.assertEqual(ordered_covered[:3], ('纯棉布料', '牛仔裤', '牛仔布'))
        self.assertEqual(ordered_covered[-1], '法兰绒')

        # Still short on 法兰绒 (180 - 60 = 120), but 纯棉布料 has 0 workshops -> 纯棉布料 first, then 法兰绒
        ordered_partial = plan_workshop_recipe_order(base, {'法兰绒': 180, '纯棉布料': 120}, {'法兰绒': 60}, {'法兰绒': 1})
        self.assertEqual(ordered_partial[0], '纯棉布料')
        self.assertEqual(ordered_partial[1], '法兰绒')

        # 2. Persistent ledger roundtrip across restarts + stale pruning
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / 'resonance_prison_ut.json'
            with patch('module.resonance.prison_state.prison_state_path', return_value=state_file):
                now = 1_700_000_000.0
                st = prison_state.load_prison_state('ut')
                self.assertEqual(st, {'workshops': {}, 'raw_workshops': {}})
                prison_state.record_workshop_batch(st, 0, '法兰绒', 60, 'short', 120, now=now)
                prison_state.record_raw_batch(st, 'sewing', '绣线', 200, duration_minutes=60, now=now)
                prison_state.save_prison_state('ut', st)

                reloaded = prison_state.load_prison_state('ut')
                self.assertEqual(prison_state.in_flight_recipe_output(reloaded, now=now + 60), {'法兰绒': 60})
                self.assertEqual(prison_state.in_flight_recipe_counts(reloaded, now=now + 60), {'法兰绒': 1})
                self.assertEqual(prison_state.active_raw_categories(reloaded, now=now + 60), {'sewing'})

                # Precise delay scheduling from ledger
                self.assertEqual(
                    compute_prison_delay_minutes(False, False, [], state=reloaded, now=now + 35 * 60),
                    27,  # raw finishes at +60m -> 25m left + 2m buffer
                )
                prison_state.clear_raw_batch(reloaded, 'sewing')
                self.assertEqual(
                    compute_prison_delay_minutes(True, False, [], state=reloaded, now=now + 95 * 60),
                    27,  # workshop 0 finishes in 25m (< 60m raw delay)
                )
                self.assertEqual(
                    compute_prison_delay_minutes(True, False, [], state=reloaded, now=now + 10 * 60),
                    60,  # workshop 0 in 110m > 60m -> keep 60m
                )

                # Overdue pruning
                self.assertTrue(prison_state.prune_stale_entries(reloaded, now=now + 120 * 60 + 8000))
                self.assertIsNone(compute_prison_delay_minutes(False, False, [], state=reloaded, now=now + 120 * 60 + 8000))

                # Full two-run persistence check through ResonancePrison.run()
                run1 = ResonancePrison.__new__(ResonancePrison)
                run1.config = SimpleNamespace(
                    config_name='ut',
                    ResonancePrison_WeeklyOrder=False, ResonancePrison_DailyOrder=True,
                    ResonancePrison_DeleteBadDailyOrder=False, ResonancePrison_Procure=True,
                    ResonancePrison_StartRaw=False, ResonancePrison_AutoStaff=False,
                    ResonancePrison_TransportPrisoners=False, ResonancePrison_TransportSell='none',
                    ResonancePrison_TransportOverflowSell=False, ResonancePrison_Admit=False,
                    ResonancePrison_TransferStorage=False, ResonancePrison_Graduate=False,
                    task_delay=lambda **kw: None,
                )
                run1.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
                run1._clear_prison_overlay = lambda: None
                run1.get_current_city = lambda: '云岫桥基地'
                run1.goto_prison = lambda: True
                run1.collect_ready_raw = lambda: None
                run1.procure_materials = lambda *a, **kw: False
                run1.collect_workshop_products = lambda idx: idx == 0
                run1.deliver_daily_orders = lambda *a, **kw: (
                    setattr(run1, '_daily_deficits', {'法兰绒': 60, '纯棉布料': 120}) or ['法兰绒', '纯棉布料']
                )
                run1.ui_goto_main = lambda: None

                def start_ws0(order_pref, **kw):
                    run1._mark_workshop_started(0, '法兰绒', 60, 'short')
                    run1._last_started_recipe = '法兰绒'
                    run1._last_started_tier = 'short'
                    return True

                run1.start_batch = start_ws0
                with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                        patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                        patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                        patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                        patch('module.resonance.prison.RESIDENTS.ocr', return_value='20/132'):
                    run1.run()

                # Simulated restart sees 法兰绒=60 already covered in ledger and prioritizes 纯棉布料
                run2_orders = []
                run2_delays = []
                run2 = ResonancePrison.__new__(ResonancePrison)
                run2.config = SimpleNamespace(
                    config_name='ut',
                    ResonancePrison_WeeklyOrder=False, ResonancePrison_DailyOrder=True,
                    ResonancePrison_DeleteBadDailyOrder=False, ResonancePrison_Procure=False,
                    ResonancePrison_StartRaw=False, ResonancePrison_AutoStaff=False,
                    ResonancePrison_TransportPrisoners=False, ResonancePrison_TransportSell='none',
                    ResonancePrison_TransportOverflowSell=False, ResonancePrison_Admit=False,
                    ResonancePrison_TransferStorage=False, ResonancePrison_Graduate=False,
                    task_delay=lambda **kw: run2_delays.append(kw),
                )
                run2.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
                run2._clear_prison_overlay = lambda: None
                run2.get_current_city = lambda: '云岫桥基地'
                run2.goto_prison = lambda: True
                run2.collect_ready_raw = lambda: None
                run2.procure_materials = lambda *a, **kw: False
                run2.collect_workshop_products = lambda idx: idx == 0
                run2.deliver_daily_orders = lambda *a, **kw: (
                    setattr(run2, '_daily_deficits', {'法兰绒': 60, '纯棉布料': 120}) or ['法兰绒', '纯棉布料']
                )
                run2.ui_goto_main = lambda: None
                run2.start_batch = lambda order_pref, **kw: run2_orders.append(order_pref) or False
                with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                        patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                        patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                        patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                        patch('module.resonance.prison.RESIDENTS.ocr', return_value='20/132'):
                    run2.run()
                self.assertEqual(run2_orders[0][0], '纯棉布料')
                self.assertIn('minute', run2_delays[0])
                self.assertTrue(115 <= run2_delays[0]['minute'] <= 125)

        # 3. Manual intervention reconciliation & '全部速' edit guard
        task_rec = ResonancePrison.__new__(ResonancePrison)
        task_rec._prison_state = {'workshops': {}, 'raw_workshops': {}}
        prison_state.record_workshop_batch(task_rec._prison_state, 0, '法兰绒', 60, 'short', 120, now=time.time())
        task_rec.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task_rec.open_first_workshop = lambda idx: True
        task_rec.handle_workshop_medical = lambda: False
        task_rec.appear = lambda *a, **kw: False
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['', '车编', '生产', '全部速']):
            self.assertIsNone(task_rec.workshop_edit_button())
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['', '车间编辑', '生产']):
            self.assertTrue(task_rec.collect_workshop_products(0))
        self.assertNotIn('0', task_rec._prison_state['workshops'])

        # 4. Raw power reservation & verify_batch/max_feasible_workers trimming
        self.assertEqual(raw_power_reserve_for_needs({'绣线': 20}), 1080)
        self.assertEqual(raw_power_reserve_for_needs({'绣线': 20}, active_raw_cats={'sewing'}), 0)
        self.assertEqual(raw_power_reserve_for_needs({'绣线': 20, '羊毛': 10}), 2880)
        self.assertEqual(max_feasible_workers(6, [(500, 12)], 18, 500, batch_power=600, free_power=550), 5)
        self.assertEqual(max_feasible_workers(12, [(500, 24)], 36, 500, batch_power=1200, free_power=1100), 11)

        task_vb = ResonancePrison.__new__(ResonancePrison)
        task_vb.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task_vb._batch_tier = 'short'
        task_vb._raw_power_reserve = 900
        task_vb.appear = lambda *a, **kw: True
        task_vb.batch_materials = lambda: [(500, 10)]
        with patch('module.resonance.prison._read_power', return_value=(26200, 27000)), \
                patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='500/1300'), \
                patch('module.resonance.prison.OUTPUT.ocr', return_value='20'):
            # previewed 26200 (= base 25600 + batch 600) + reserve 900 = 27100 > 27000 -> rejected until reserve=0
            self.assertFalse(task_vb.verify_batch())
            task_vb._raw_power_reserve = 0
            self.assertTrue(task_vb.verify_batch())
        with patch('module.resonance.prison._read_power', return_value=(26950, 27000)), \
                patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='500/1300'), \
                patch('module.resonance.prison.OUTPUT.ocr', return_value='20'):
            # Previewed power already includes batch_power (25650 + 1300 = 26950 <= 27000); must not double-count
            task_vb._raw_power_reserve = 0
            self.assertTrue(task_vb.verify_batch())
            task_vb._raw_power_reserve = 900
            self.assertFalse(task_vb.verify_batch())

    def test_power_crop_raw_yield_collect_rong_raw_retry_and_transfer_goods_retry(self):
        import numpy as np
        from module.base.button import Button
        from module.resonance import assets
        from module.resonance.prison import POWER, ResonancePrison, _read_power

        # 1. Tight POWER crop reads prison_preview.png and synthetic '000' power strings without zero collapse
        preview = load_image(str(self.fixtures / 'prison_preview.png'))
        self.assertEqual(POWER.ocr(preview), '21450/25800')
        self.assertEqual(_read_power(preview), (21450, 25800))
        bg = preview[18:51, 1106:1116].copy()
        glyphs = {
            '0': preview[18:51, 1168:1177],
            '2': preview[18:51, 1131:1140],
            '5': preview[18:51, 1159:1168],
            '/': preview[18:51, 1177:1184],
        }
        for target_str, expected in (('20000/25000', (20000, 25000)), ('25000/25000', (25000, 25000))):
            synthetic = preview.copy()
            canvas = np.tile(bg, (1, 14, 1))[:, :129].copy()
            x = 25
            for ch in target_str:
                patch_img = glyphs[ch]
                canvas[:, x:x + patch_img.shape[1]] = patch_img
                x += patch_img.shape[1]
            synthetic[18:51, 1106:1235] = canvas
            self.assertEqual(_read_power(synthetic), expected)

        # 2. start_raw_batch allows multi-hour total yield > free raw storage, but blocks when warehouse is full
        t_raw = ResonancePrison.__new__(ResonancePrison)
        t_raw.config = SimpleNamespace(ResonancePrison_RawDeposit='none')
        t_raw.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None)
        t_raw.appear = lambda btn, **kw: btn is assets.PRISON_RAW
        t_raw.loop = lambda **kw: range(4)
        t_raw._planned_raw = 0
        t_raw._planned_procure_raw = 0
        t_raw._raw_workers_max = 9
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='9/9'), \
                patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='741/1300'), \
                patch('module.resonance.prison.POWER.ocr', return_value='20000/27000'), \
                patch('module.resonance.prison.RAW_POWER_COST.ocr', return_value='900'), \
                patch('module.resonance.prison.RAW_DEPOSIT.ocr', return_value='1500000'), \
                patch('module.resonance.prison.RAW_CYCLE_COST.ocr', return_value='9'), \
                patch('module.resonance.prison.RAW_YIELD.ocr', return_value='2055'), \
                patch('module.resonance.prison.RAW_START.ocr', side_effect=['开始生产', '生产中']):
            self.assertTrue(t_raw.start_raw_batch('绣线'))
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='9/9'), \
                patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='1300/1300'), \
                patch('module.resonance.prison.POWER.ocr', return_value='20000/27000'), \
                patch('module.resonance.prison.RAW_POWER_COST.ocr', return_value='900'), \
                patch('module.resonance.prison.RAW_DEPOSIT.ocr', return_value='1500000'), \
                patch('module.resonance.prison.RAW_CYCLE_COST.ocr', return_value='9'), \
                patch('module.resonance.prison.RAW_YIELD.ocr', return_value='2055'), \
                patch('module.resonance.prison.RAW_START.ocr', return_value='开始生产'):
            self.assertFalse(t_raw.start_raw_batch('绣线'))

        # 3. Workshop action OCR handles '绒' truncation of '领' in both collection and edit guard
        t_rong = ResonancePrison.__new__(ResonancePrison)
        t_rong.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        t_rong.appear = lambda *a, **kw: False
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['', '', '绒']):
            btn = t_rong.workshop_collection_button()
            self.assertIsNotNone(btn)
            self.assertEqual(btn.name, 'PRISON_COLLECT_PRODUCTS')
        with patch('module.resonance.prison.WORKSHOP_ACTIONS.ocr', return_value=['', '车编', '生产', '绒']):
            self.assertIsNone(t_rong.workshop_edit_button())

        # 4. raw_room retries clicking raw room on PRISON_CENTER when first click didn't open bubble
        matched_btn = Button(area={'resonance': (120, 400, 220, 420)}, color={'resonance': (0, 0, 0)},
                             button={'resonance': (120, 400, 220, 420)}, name='TEMPLATE_PRISON_RAW_SEWING')
        retry_clicks = []
        room_state = {'entered': False}

        def click_retry(btn):
            retry_clicks.append(btn.name)
            if len(retry_clicks) >= 2:
                room_state['entered'] = True

        t_retry = ResonancePrison.__new__(ResonancePrison)
        t_retry.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            swipe=lambda *a, **kw: None,
            click=click_retry,
        )
        t_retry.ui_ensure = lambda *a, **kw: True
        t_retry.wait_until_still = lambda *a, **kw: None
        t_retry.loop = lambda **kw: [0, 1]
        t_retry.appear = lambda btn, **kw: btn is assets.PRISON_RAW if room_state['entered'] else btn is assets.PRISON_CENTER
        t_retry.appear_then_click = lambda *a, **kw: False
        with patch('module.resonance.prison.Timer.reached', return_value=True), \
                patch.object(assets.TEMPLATE_PRISON_RAW_SEWING, 'match_result', return_value=(0.99, matched_btn)):
            self.assertTrue(t_retry.raw_room('sewing'))
        self.assertGreaterEqual(len(retry_clicks), 2)

        # 5. Transfer busy-fleet exclusion + goods modal retry/toast abort
        t_fleet = ResonancePrison.__new__(ResonancePrison)
        t_fleet.device = SimpleNamespace(image=np.full((720, 1280, 3), 210, dtype=np.uint8))
        t_fleet.device.image[85:115, 85:110] = (246, 180, 7)
        t_fleet.device.image[237:267, 85:110] = (246, 180, 7)
        with patch('module.resonance.prison.TRANSFER_ROUTE_CITY.ocr', return_value=['海角城', '', '', '', '', '']), \
                patch('module.resonance.prison.TRANSFER_ROUTE_CAP.ocr', return_value=['341/350', '', '', '', '', '']), \
                patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['运―去程', '运―去']):
            _, idle_busy = t_fleet._parse_transfer_routes(t_fleet.device.image)
            self.assertFalse(idle_busy)
        t_fleet.device.image[237:267, 85:110] = (63, 126, 251)
        with patch('module.resonance.prison.TRANSFER_ROUTE_CITY.ocr', return_value=['海角城', '', '', '', '', '']), \
                patch('module.resonance.prison.TRANSFER_ROUTE_CAP.ocr', return_value=['341/350', '', '', '', '', '']), \
                patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['运―去程']):
            _, idle_ready = t_fleet._parse_transfer_routes(t_fleet.device.image)
            self.assertTrue(idle_ready)

        t_toast = ResonancePrison.__new__(ResonancePrison)
        t_toast.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            click=lambda btn: None,
        )
        t_toast.appear = lambda btn, **kw: btn is assets.PRISON_TRANSFER
        t_toast.loop = lambda **kw: [0, 1]
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['暂无可用车队']):
            self.assertFalse(t_toast.transport_graduate_goods('cape', {'海角城': (0, 350)}, True))

        # 6. Stale prisoner toast ('暂无西') must not abort transport_graduate_goods before goods modal opens
        modal_state = {'open': False, 'step': 0}
        t_stale = ResonancePrison.__new__(ResonancePrison)
        t_stale._last_transfer_toast = '暂无西'
        t_stale.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            click=lambda btn: modal_state.__setitem__('clicked', btn.name),
            screenshot=lambda: None,
        )
        t_stale._clear_prison_overlay = lambda: None
        t_stale.wait_until_still = lambda *a, **kw: None
        t_stale.loop = lambda **kw: range(4)

        def stale_appear(btn, **kw):
            if btn is assets.PRISON_TRANSFER_GOODS_MODAL:
                return modal_state['open']
            return btn is assets.PRISON_TRANSFER

        def stale_ocr(crops, **kw):
            modal_state['step'] += 1
            if modal_state['step'] >= 2:
                modal_state['open'] = True
            return ['暂无西']

        t_stale.appear = stale_appear
        t_stale.appear_then_click = lambda *a, **kw: False
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', side_effect=stale_ocr), \
                patch('module.resonance.prison.TRANSFER_MODAL_CITY_DARK.ocr', return_value=['海角城']):
            # Modal opens on step 2 without aborting on stale '暂无西'; returns False after empty modal grid
            self.assertFalse(t_stale.transport_graduate_goods('cape', {'海角城': (0, 350)}, True))
        self.assertTrue(modal_state['open'])
        self.assertEqual(t_stale._last_transfer_toast, '')

        # 7. run() seeds _planned_product from active ledger workshops and _mark_workshop_idle decrements it
        import tempfile
        import time
        from module.resonance import prison_state

        with tempfile.TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / 'resonance_prison_cross_wh.json'
            with patch('module.resonance.prison_state.prison_state_path', return_value=state_file):
                seed_state = prison_state.empty_prison_state()
                prison_state.record_workshop_batch(seed_state, 0, '法兰绒', 39, 'short', 120, now=time.time())
                prison_state.record_workshop_batch(seed_state, 1, '纯棉布料', 52, 'short', 120, now=time.time())
                prison_state.record_workshop_batch(seed_state, 2, '牛仔布', 90, 'short', 120, now=time.time())
                prison_state.record_workshop_batch(seed_state, 3, '纯棉布料', 8, 'short', 120, now=time.time())
                prison_state.save_prison_state('cross_wh', seed_state)

                seen_planned = []
                task_wh = ResonancePrison.__new__(ResonancePrison)
                task_wh.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
                task_wh.config = SimpleNamespace(
                    config_name='cross_wh',
                    ResonancePrison_WeeklyOrder=False,
                    ResonancePrison_DailyOrder=False,
                    ResonancePrison_Procure=False,
                    ResonancePrison_TransferStorage=False,
                    ResonancePrison_AutoStaff=False,
                    ResonancePrison_StartRaw=False,
                    ResonancePrison_TransportPrisoners=False,
                    ResonancePrison_TransportSell='none',
                    ResonancePrison_TransportOverflowSell=False,
                    ResonancePrison_Admit=False,
                    ResonancePrison_Graduate=False,
                    task_delay=lambda **kw: None,
                )
                task_wh._clear_prison_overlay = lambda: None
                task_wh.get_current_city = lambda: '修格里城'
                task_wh.goto_prison = lambda: True
                task_wh.collect_ready_raw = lambda: None
                task_wh.procure_materials = lambda *a, **kw: False
                task_wh.collect_workshop_products = lambda idx: True
                task_wh.ui_goto_main = lambda: None
                task_wh.start_batch = lambda *a, **kw: (
                    seen_planned.append(task_wh._planned_product),
                    setattr(task_wh, '_workshop_missing', True),
                    False,
                )[-1]
                with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                        patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                        patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                        patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                        patch('module.resonance.prison.RESIDENTS.ocr', return_value='106/132'):
                    task_wh.run()
                self.assertEqual(seen_planned, [189])
                task_wh._mark_workshop_idle(0)
                self.assertEqual(task_wh._planned_product, 150)

    def test_weekly_shortage_reserves_daily_row_retry_confirm_cooldown_and_early_overflow(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        # 1. weekly_row recognizes accepted '物资不足' order -> populates _reserved and _weekly_deficits
        t_wk = ResonancePrison.__new__(ResonancePrison)
        t_wk.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None)
        t_wk.ui_ensure = lambda *a, **kw: True
        t_wk.wait_until_still = lambda *a, **kw: None
        t_wk.appear = lambda btn, **kw: btn is assets.PRISON_WEEKLY  # accept=False, deliver=False
        with patch('module.resonance.prison.WEEKLY_SLOTS.ocr', return_value='1/3'), \
                patch('module.resonance.prison.WEEKLY_NAME.ocr', side_effect=['西服面料', '', '', '', '']), \
                patch('module.resonance.prison.WEEKLY_PROGRESS.ocr', return_value='240/1200'), \
                patch('module.resonance.prison.WEEKLY_STOCK.ocr', return_value='30'), \
                patch('module.resonance.prison.WEEKLY_STEP.ocr', return_value='每交付60份奖励物品'), \
                patch('module.resonance.prison.WEEKLY_ACTION.ocr', return_value='物资不足'):
            reserved = t_wk.handle_weekly_orders(graduate=False, spend=False)
        self.assertEqual(reserved, {'西服面料': 960})
        self.assertEqual(t_wk._weekly_deficits, {'西服面料': 930})

        # 2. _build_overflow_reserved merges weekly, daily, and direct crafted intermediates
        t_res = ResonancePrison.__new__(ResonancePrison)
        t_res._reserved = {}
        t_res._daily_reserved = {}
        self.assertEqual(t_res._build_overflow_reserved(), {})
        t_res._reserved = {'西服面料': 960}
        t_res._daily_reserved = {'法兰绒': 180, '牛仔裤': 60}
        merged = t_res._build_overflow_reserved()
        self.assertEqual(merged.get('西服面料'), 960)
        self.assertEqual(merged.get('法兰绒'), 180)
        self.assertEqual(merged.get('牛仔裤'), 60)
        self.assertEqual(merged.get('牛仔布'), 20)

        # 3. deliver_daily_orders retries row 2 click when detail name stayed stuck on row 1, not on true duplicates
        t_daily = ResonancePrison.__new__(ResonancePrison)
        daily_clicks = []
        t_daily.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            click=lambda btn: daily_clicks.append(btn.area),
        )
        t_daily.ui_ensure = lambda *a, **kw: True
        t_daily.wait_until_still = lambda *a, **kw: None
        t_daily.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        rows = iter(['法兰绒', '纯棉布料', '纯棉布料'] + ['暂无'] * 10)
        names = iter(['法兰绒', '法兰绒', '纯棉布料', '纯棉布料'])
        with patch('module.resonance.prison.ORDER_ROW.ocr', side_effect=lambda *a, **kw: [next(rows, '暂无')]), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', side_effect=lambda *a, **kw: next(names)), \
                patch('module.resonance.prison.ORDER_STOCK.ocr', return_value='10'), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', return_value='120'), \
                patch('module.resonance.prison.ORDER_ACTION.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_DARK.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_BRIGHT.ocr', return_value='物资不足'):
            wanted = t_daily.deliver_daily_orders(delete_bad=False)
        self.assertEqual(wanted, ['法兰绒', '纯棉布料', '纯棉布料'])
        # Row 0 clicked once, Row 1 clicked twice (retry refreshed detail), Row 2 clicked once (same item no retry)
        self.assertEqual(len(daily_clicks), 4)
        self.assertEqual(t_daily._daily_reserved, {'法兰绒': 120, '纯棉布料': 240})

        # 4. fill_team_picker clears PRISON_TEAM_CONFIRM cooldown before confirming
        t_pick = ResonancePrison.__new__(ResonancePrison)
        cleared = []
        t_pick.interval_timer = {}
        t_pick.interval_clear = lambda btn: cleared.append(btn)
        t_pick.device = SimpleNamespace(image=np.full((720, 1280, 3), 200, dtype=np.uint8), click=lambda btn: None)
        t_pick.loop = lambda **kw: [0, 1]
        t_pick.appear = lambda btn, **kw: btn is assets.PRISON_TEAM_SELECT
        t_pick.appear_then_click = lambda btn, **kw: True
        picked = iter(['0/4', '0/4', '1/4'])
        with patch('module.resonance.prison.PICKED_TEAM.ocr', side_effect=lambda *a, **kw: next(picked)), \
                patch('module.resonance.prison.CARD_STATUS.ocr', return_value=['空闲']), \
                patch('module.resonance.prison.CARD_DAYS.ocr', return_value=['7']), \
                patch('module.resonance.prison.CARD_HP.ocr', return_value=['100']), \
                patch('module.resonance.prison.CARD_TRAIT.ocr', return_value=['孤僻']):
            self.assertTrue(t_pick.fill_team_picker(1, raw=True))
        self.assertEqual(cleared, [assets.PRISON_TEAM_CONFIRM])

        # 5. Early overflow combines transfers, then re-collects before reading live orders.
        events = []
        t_early = ResonancePrison.__new__(ResonancePrison)
        t_early.config = SimpleNamespace(
            config_name='early_ovf',
            ResonancePrison_WeeklyOrder=True,
            ResonancePrison_DailyOrder=True,
            ResonancePrison_DeleteBadDailyOrder=False,
            ResonancePrison_Procure=False,
            ResonancePrison_TransferStorage=False,
            ResonancePrison_AutoStaff=False,
            ResonancePrison_StartRaw=False,
            ResonancePrison_TransportPrisoners=True,
            ResonancePrison_PrisonerFilter='blue',
            ResonancePrison_TransportSell='none',
            ResonancePrison_TransportOverflowSell=True,
            ResonancePrison_Admit=False,
            ResonancePrison_Graduate=False,
            task_delay=lambda **kw: None,
        )
        t_early._clear_prison_overlay = lambda: None
        t_early.device = SimpleNamespace(image=None)
        t_early.get_current_city = lambda: '修格里城'
        t_early.goto_prison = lambda: True
        t_early.collect_ready_raw = lambda: None
        t_early.handle_weekly_orders = lambda *a, **kw: (events.append(('weekly',)), {})[1]
        t_early.deliver_daily_orders = lambda *a, **kw: (events.append(('daily',)), [])[1]
        t_early.procure_materials = lambda *a, **kw: False
        collect_round = {'n': 0}

        def fake_collect(index):
            events.append(('collect', collect_round['n'], index))
            if collect_round['n'] == 0 and index == 0:
                t_early._product_overflowed = True
                return False
            return False

        t_early.collect_workshop_products = fake_collect
        t_early.open_transfer_center = lambda: (events.append(('open_tx',)), True)[1]
        t_early.read_transfer_routes = lambda: ({'岚心城': (0, 350)}, True)
        t_early.release_common_prisoners = lambda **kw: (events.append(('release',)), 1)[1]
        t_early.transport_prisoners_from_city = lambda city, residents, idle: (
            events.append(('prisoners', residents)), True,
        )[1]

        def fake_tx_goods(*a, **kw):
            events.append(('tx_goods', kw.get('overflow_mode'), kw.get('reserved')))
            collect_round['n'] += 1
            return True

        t_early.transport_graduate_goods = fake_tx_goods
        t_early.start_batch = lambda *a, **kw: (
            events.append(('start_batch',)),
            setattr(t_early, '_workshop_missing', True),
            False,
        )[-1]
        t_early.ui_goto_main = lambda: None
        state = {'orders': {'daily': [{'name': '纯棉布料', 'amount': 50, 'status': '待交付'}]}}
        with patch('module.resonance.prison.load_prison_state', return_value=state), \
                patch('module.resonance.prison.save_prison_state'), \
                patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                patch('module.resonance.prison.RESIDENTS.ocr', return_value='106/132'):
            t_early.run()
        self.assertEqual(
            events,
            [('collect', 0, 0), ('open_tx',), ('release',), ('prisoners', (106, 132)),
             ('tx_goods', True, {'纯棉布料': 50}), ('collect', 1, 0), ('weekly',), ('daily',), ('start_batch',)],
        )

    def test_raw_craft_complete_popup_and_wait_raw_claim(self):
        from itertools import count
        from types import SimpleNamespace
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison
        from module.resonance.resonance_ui import ResonanceUI

        popup_img = load_image(self.fixtures / 'prison_shots' / 'prison_raw_craft_complete_20261204.png')
        login_reward_img = load_image(assets.LOGIN_REWARD.file)
        prison_preview_img = load_image(self.fixtures / 'prison_preview.png')

        # 1) Template matches PRISON_CRAFT_COMPLETE only on its popup, not LOGIN_REWARD or prison dashboard
        self.assertTrue(assets.PRISON_CRAFT_COMPLETE.match(popup_img, offset=(5, 5)))
        self.assertFalse(assets.PRISON_CRAFT_COMPLETE.match(login_reward_img, offset=(5, 5)))
        self.assertFalse(assets.PRISON_CRAFT_COMPLETE.match(prison_preview_img, offset=(5, 5)))

        # Exact popup dismissed by ui_additional -> PRISON_CRAFT_COMPLETE button
        ui_clicks = []
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.interval_timer = {}
        ui.device = SimpleNamespace(
            image=popup_img,
            click=lambda btn: ui_clicks.append(btn.name),
            stuck_record_add=lambda *_: None,
        )
        with patch('module.base.timer.time', side_effect=count(10, 0.5)):
            self.assertTrue(ui.ui_additional())
        self.assertEqual(ui_clicks, ['PRISON_CRAFT_COMPLETE'])

        # Vertically shifted (dy=+60) popup dismissed via handle_reward_popup -> _reward_close_btn
        shifted = prison_preview_img.copy()
        x1, y1, x2, y2 = assets.PRISON_CRAFT_COMPLETE.area
        shifted[y1 + 60:y2 + 60, x1:x2] = load_image(assets.PRISON_CRAFT_COMPLETE.file, assets.PRISON_CRAFT_COMPLETE.area)
        shifted_clicks = []
        ui_shifted = ResonanceUI.__new__(ResonanceUI)
        ui_shifted.interval_timer = {}
        ui_shifted.device = SimpleNamespace(
            image=shifted,
            click=lambda btn: shifted_clicks.append(btn.button),
            stuck_record_add=lambda *_: None,
        )
        with patch('module.base.timer.time', side_effect=count(10, 0.5)):
            self.assertTrue(ui_shifted.handle_reward_popup())
        self.assertEqual(shifted_clicks, [ResonanceUI._reward_close_btn.button])

        raw_settled = load_image(assets.PRISON_RAW.file)
        overflow_img = load_image(assets.PRISON_OVERFLOW.file)

        # 2) wait_raw_claim waits across initial 0.5s gap before popup fades in, dismisses popup, returns True
        claim_clicks = []
        seq = [raw_settled, raw_settled, raw_settled, popup_img, raw_settled, raw_settled, raw_settled]
        idx = {'i': 0}

        def fake_screenshot():
            frame = seq[min(idx['i'], len(seq) - 1)]
            idx['i'] += 1
            t_wait.device.image = frame

        t_wait = ResonancePrison.__new__(ResonancePrison)
        t_wait.interval_timer = {}
        t_wait.device = SimpleNamespace(
            image=raw_settled,
            click=lambda btn: claim_clicks.append(btn.name),
            screenshot=fake_screenshot,
            stuck_record_add=lambda *_: None,
        )
        with patch('module.base.timer.time', side_effect=count(100, 0.25)):
            self.assertTrue(t_wait.wait_raw_claim())
        self.assertEqual(claim_clicks, ['PRISON_CRAFT_COMPLETE'])

        # 3) No popup: exits True after grace window + 4 settled PRISON_RAW frames
        t_grace = ResonancePrison.__new__(ResonancePrison)
        t_grace.interval_timer = {}
        t_grace.device = SimpleNamespace(
            image=raw_settled,
            click=lambda btn: None,
            screenshot=lambda: None,
            stuck_record_add=lambda *_: None,
        )
        with patch('module.base.timer.time', side_effect=count(100, 0.6)):
            self.assertTrue(t_grace.wait_raw_claim())

        # 4) PRISON_OVERFLOW: dismisses overflow and returns False
        ov_clicks = []
        ov_seq = [overflow_img, raw_settled, raw_settled]
        ov_idx = {'i': 0}

        def fake_ov_screenshot():
            frame = ov_seq[min(ov_idx['i'], len(ov_seq) - 1)]
            ov_idx['i'] += 1
            t_ov.device.image = frame

        t_ov = ResonancePrison.__new__(ResonancePrison)
        t_ov.interval_timer = {}
        t_ov.device = SimpleNamespace(
            image=overflow_img,
            click=lambda btn: ov_clicks.append(btn.name),
            screenshot=fake_ov_screenshot,
            stuck_record_add=lambda *_: None,
        )
        with patch('module.base.timer.time', side_effect=count(100, 0.25)):
            self.assertFalse(t_ov.wait_raw_claim())
        self.assertEqual(ov_clicks, ['PRISON_OVERFLOW'])

    def test_owned_recipes_order_filter_real_deficits_power_cutoff_and_refresh_delay(self):
        import numpy as np
        from itertools import count
        from module.resonance import assets, prison_state
        from module.resonance.page import page_resonance_prison_production
        from module.resonance.prison import ResonancePrison, prison_button
        from module.resonance.prison_plan import (
            compute_prison_delay_minutes, match_recipe_label, parse_order_filter, plan_workshop_recipe_order,
        )

        # 1. owned_recipes persistence, partial-scan guard, parse_order_filter, match_recipe_label & select_recipe
        st = prison_state.empty_prison_state()
        self.assertFalse(prison_state.record_owned_recipes(st, ['纯棉布料'], complete=False))
        self.assertEqual(prison_state.get_owned_recipes(st), set())
        self.assertTrue(prison_state.record_owned_recipes(st, ['纯棉布料', '牛仔裤'], complete=True))
        self.assertEqual(prison_state.get_owned_recipes(st), {'纯棉布料', '牛仔裤'})
        self.assertTrue(prison_state.record_owned_recipes(st, ['法兰绒'], complete=False))
        self.assertEqual(prison_state.get_owned_recipes(st), {'纯棉布料', '牛仔裤', '法兰绒'})

        self.assertEqual(parse_order_filter('纯棉布料，牛仔裤\n法兰绒, 纯棉布料'), ('纯棉布料', '牛仔裤', '法兰绒'))
        self.assertEqual(match_recipe_label('龙晴雨伞缝制法'), '尼龙晴雨伞')

        card_img = np.full((720, 1280, 3), 200, dtype=np.uint8)
        t_sel = ResonancePrison.__new__(ResonancePrison)
        t_sel.interval_timer = {}
        t_sel._prison_state = prison_state.empty_prison_state()
        t_sel._prison_state_dirty = False
        t_sel.device = SimpleNamespace(image=card_img, click=lambda btn: None, screenshot=lambda: None,
                                       swipe=lambda *a, **kw: None)
        t_sel.loop = lambda **kw: [0]
        t_sel.wait_until_still = lambda *a, **kw: None
        t_sel.appear = lambda btn, **kw: btn in (assets.PRISON_FOLD, assets.PRISON_EXPAND)
        t_sel.appear_then_click = lambda btn, **kw: False
        lock_calls = {'n': 0}

        def fake_lock_match(patch_img):
            lock_calls['n'] += 1
            return (0.95, (0, 0)) if lock_calls['n'] >= 3 else (0.1, (0, 0))

        with patch.object(assets.TEMPLATE_PRISON_RECIPE_LOCK, 'match_result', side_effect=fake_lock_match), \
                patch('module.resonance.prison.RECIPE_LABELS.ocr', side_effect=[['龙晴雨伞缝制%', '牛仔裤缝制法']]):
            picked = t_sel.select_recipe(('牛仔裤',))
        self.assertEqual(picked, '牛仔裤')
        self.assertTrue(t_sel._prison_state_dirty)
        self.assertEqual(prison_state.get_owned_recipes(t_sel._prison_state), {'尼龙晴雨伞', '牛仔裤'})

        # 2. deliver_daily_orders deletes unowned & non-whitelist orders, never clicks 立即获取新订单 on deleted screenshot
        t_daily = ResonancePrison.__new__(ResonancePrison)
        t_daily._prison_state = {'workshops': {}, 'raw_workshops': {}, 'owned_recipes': ['纯棉布料', '牛仔裤']}
        t_daily.interval_timer = {}
        t_daily.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None,
                                         screenshot=lambda: None, stuck_record_add=lambda *_: None)
        t_daily.ui_ensure = lambda *a, **kw: None
        t_daily.wait_until_still = lambda *a, **kw: None
        t_daily.loop = lambda **kw: [0]
        t_daily.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        deleted_items = []
        t_daily._delete_bad_daily_order = lambda idx, name: (deleted_items.append((idx, name)), True)[1]
        rows = iter(['灯芯绒休闲裤', '纯棉布料', '棉花枕头', '牛仔裤', '纯棉T恤', '暂无', '暂无', '暂无', '暂无'])
        names = iter(['灯芯绒休闲裤', '纯棉布料', '棉花枕头', '牛仔裤', '纯棉T恤'])
        with patch('module.resonance.prison.ORDER_ROW.ocr', side_effect=lambda *a, **kw: [next(rows, '暂无')]), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', side_effect=lambda *a: next(names)), \
                patch('module.resonance.prison.ORDER_STOCK.ocr', return_value='0'), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', return_value='60'), \
                patch('module.resonance.prison.ORDER_ACTION.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_DARK.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_BRIGHT.ocr', return_value='物资不足'):
            wanted = t_daily.deliver_daily_orders(delete_bad=True)
        self.assertEqual(wanted, ['纯棉布料', '牛仔裤'])
        self.assertEqual([n for _, n in deleted_items], ['灯芯绒休闲裤', '棉花枕头', '纯棉T恤'])
        self.assertEqual(t_daily._daily_deleted_count, 3)

        # Explicit OrderFilter whitelist keeps only 纯棉布料
        t_daily2 = ResonancePrison.__new__(ResonancePrison)
        t_daily2._prison_state = {'workshops': {}, 'raw_workshops': {}, 'owned_recipes': ['纯棉布料', '牛仔裤']}
        t_daily2.device = t_daily.device
        t_daily2.ui_ensure = lambda *a, **kw: None
        t_daily2.wait_until_still = lambda *a, **kw: None
        t_daily2.loop = lambda **kw: [0]
        t_daily2.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        deleted_wl = []
        t_daily2._delete_bad_daily_order = lambda idx, name: (deleted_wl.append(name), True)[1]
        rows2 = iter(['牛仔裤', '纯棉布料', '暂无', '暂无', '暂无', '暂无', '暂无', '暂无', '暂无'])
        names2 = iter(['牛仔裤', '纯棉布料'])
        with patch('module.resonance.prison.ORDER_ROW.ocr', side_effect=lambda *a, **kw: [next(rows2, '暂无')]), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', side_effect=lambda *a: next(names2)), \
                patch('module.resonance.prison.ORDER_STOCK.ocr', return_value='0'), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', return_value='60'), \
                patch('module.resonance.prison.ORDER_ACTION.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_DARK.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_BRIGHT.ocr', return_value='物资不足'):
            wanted2 = t_daily2.deliver_daily_orders(delete_bad=True, allowed_recipes=('纯棉布料',))
        self.assertEqual(wanted2, ['纯棉布料'])
        self.assertEqual(deleted_wl, ['牛仔裤'])

        # Deleted order slot screenshot (gold 立即获取新订单 button) must confirm delete cleanly & never deliver
        deleted_shot = load_image(self.fixtures / 'prison_shots' / 'prison_daily_deleted_20261204.jpg')
        if deleted_shot.shape[:2] != (720, 1280):
            import cv2 as _cv2
            deleted_shot = _cv2.resize(deleted_shot, (1280, 720))
        del_clicks = []
        t_del = ResonancePrison.__new__(ResonancePrison)
        t_del.device = SimpleNamespace(image=deleted_shot, click=lambda btn: del_clicks.append(btn.name))
        t_del.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        t_del.loop = lambda **kw: [0]
        self.assertTrue(t_del._delete_bad_daily_order(4, '灯芯绒休闲裤'))
        self.assertEqual(del_clicks, ['PRISON_DAILY_DELETE'])

        gold_clicks = []
        t_gold = ResonancePrison.__new__(ResonancePrison)
        t_gold.device = SimpleNamespace(image=deleted_shot, click=lambda btn: gold_clicks.append(btn.name),
                                        screenshot=lambda: None, stuck_record_add=lambda *_: None)
        t_gold.ui_ensure = lambda *a, **kw: None
        t_gold.wait_until_still = lambda *a, **kw: None
        t_gold.loop = lambda **kw: [0]
        t_gold.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        rows_gold = iter(['订单测试', '暂无'])
        with patch('module.resonance.prison.ORDER_ROW.ocr', side_effect=lambda *a, **kw: [next(rows_gold, '暂无')]), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', return_value=''):
            t_gold.deliver_daily_orders(delete_bad=True)
        self.assertNotIn('PRISON_ORDER_DELIVER', gold_clicks)

        # 3. plan_workshop_recipe_order + start_batch: abundant intermediate is not prioritized; genuine deficit is
        ranked = plan_workshop_recipe_order(
            ('牛仔裤', '法兰绒', '牛仔布'),
            demands={'牛仔裤': 60},
            in_flight_output={},
            in_flight_counts={},
            material_needs={'绣线': 26},
            abundant_materials={'牛仔布'},
        )
        self.assertEqual(ranked, ('牛仔裤', '法兰绒', '牛仔布'))
        ranked_short_cloth = plan_workshop_recipe_order(
            ('牛仔裤', '法兰绒', '牛仔布'),
            demands={'牛仔裤': 60},
            in_flight_output={},
            in_flight_counts={},
            material_needs={'牛仔布': 20},
            abundant_materials=set(),
        )
        self.assertEqual(ranked_short_cloth, ('牛仔裤', '牛仔布', '法兰绒'))

        # OrderOnlyProduction skips idle fallbacks when no order demands remain
        self.assertEqual(
            plan_workshop_recipe_order(
                ('牛仔裤', '法兰绒', '牛仔布'),
                demands={'牛仔裤': 60},
                in_flight_output={'牛仔裤': 60},
                in_flight_counts={'牛仔裤': 1},
                order_only=True,
            ),
            (),
        )

        # start_batch on 牛仔裤 seeing (820/26 牛仔布, 0/26 绣线): marks 牛仔布 abundant & records 绣线=26, picks 法兰绒
        t_sb = ResonancePrison.__new__(ResonancePrison)
        t_sb._material_needs = {}
        t_sb._abundant_materials = set()
        t_sb._unbuildable_recipes = set()
        t_sb._current_remaining_demands = {'牛仔裤': 60}
        t_sb._power_blocked = False
        t_sb.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None,
                                      screenshot=lambda: None, stuck_record_add=lambda *_: None)
        t_sb.open_first_workshop = lambda index=0: True
        t_sb.workshop_collection_button = lambda: None
        t_sb.loop = lambda **kw: [0]
        t_sb.ui_page_appear = lambda page, **kw: page is page_resonance_prison_production
        t_sb.appear = lambda btn, **kw: True
        t_sb.appear_then_click = lambda btn, **kw: True
        t_sb.wait_until_appear = lambda *a, **kw: True
        t_sb._select_duration_tier = lambda tier: True
        t_sb.choose_idle_workers = lambda limit=None: [prison_button(f'W{i}', (1, 1, 2, 2)) for i in range(13)]
        t_sb._selected_workers = lambda image: (13, 18)
        seq_sb = []
        t_sb.select_recipe = lambda pref: (seq_sb.append(pref[0]), pref[0])[1] if pref else None
        t_sb.verify_batch = lambda: seq_sb[-1] == '法兰绒'
        t_sb.batch_materials = lambda: [(820, 26), (0, 26)] if seq_sb[-1] == '牛仔裤' else [(50, 26)]
        t_sb._mark_workshop_started = lambda *a, **kw: None
        with patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='500/1300'), \
                patch('module.resonance.prison.OUTPUT.ocr', return_value='50'):
            self.assertTrue(t_sb.start_batch(('牛仔裤', '牛仔布', '法兰绒'), staff=False))
        self.assertEqual(seq_sb, ['牛仔裤', '法兰绒'])
        self.assertEqual(t_sb._material_needs, {'绣线': 26})
        self.assertIn('牛仔布', t_sb._abundant_materials)

        # 4 & 5. Power exhaustion cutoff (_power_blocked) & Scheme A 6m refresh delay
        t_pwr = ResonancePrison.__new__(ResonancePrison)
        t_pwr._material_needs = {}
        t_pwr._abundant_materials = set()
        t_pwr._unbuildable_recipes = set()
        t_pwr._power_blocked = False
        t_pwr.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), click=lambda btn: None,
                                       screenshot=lambda: None, stuck_record_add=lambda *_: None)
        t_pwr.open_first_workshop = lambda index=0: True
        t_pwr.workshop_collection_button = lambda: None
        t_pwr.loop = lambda **kw: [0]
        t_pwr.ui_page_appear = lambda page, **kw: page is page_resonance_prison_production
        t_pwr.appear = lambda btn, **kw: True
        t_pwr.appear_then_click = lambda btn, **kw: True
        t_pwr.wait_until_appear = lambda *a, **kw: True
        t_pwr._select_duration_tier = lambda tier: True
        t_pwr.choose_idle_workers = lambda limit=None: [prison_button('W0', (1, 1, 2, 2))]
        t_pwr._selected_workers = lambda image: (1, 18)
        t_pwr.select_recipe = lambda pref: pref[0] if pref else None
        t_pwr.verify_batch = lambda: False
        t_pwr.batch_materials = lambda: [(50, 10)]
        with patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='500/1300'), \
                patch('module.resonance.prison.OUTPUT.ocr', return_value='10'), \
                patch('module.resonance.prison._read_power', return_value=(27500, 27000)), \
                patch('module.resonance.prison.BATCH_POWER.ocr', return_value='500'):
            self.assertFalse(t_pwr.start_batch(('法兰绒',), staff=False))
        self.assertTrue(t_pwr._power_blocked)

        self.assertEqual(compute_prison_delay_minutes(False, False, [], state=None, deleted_refresh=True), 6)
        self.assertEqual(compute_prison_delay_minutes(False, False, [], state=None, deleted_refresh=False), None)

        # End-to-end run() checks: OrderOnlyProduction + Scheme A 6m delay, and _power_blocked cutoff
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / 'prison_order_only.json'
            with patch('module.resonance.prison_state.prison_state_path', return_value=state_file), \
                    patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                    patch('module.resonance.caravan.load_trade_state', return_value={}), \
                    patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                    patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                    patch('module.resonance.prison.RESIDENTS.ocr', return_value='106/132'):
                delays_a = []
                sb_calls_a = []
                r_only = ResonancePrison.__new__(ResonancePrison)
                r_only.config = SimpleNamespace(
                    config_name='ut_only',
                    ResonancePrison_WeeklyOrder=False, ResonancePrison_DailyOrder=True,
                    ResonancePrison_DeleteBadDailyOrder=True, ResonancePrison_OrderFilter='纯棉布料',
                    ResonancePrison_OrderOnlyProduction=True, ResonancePrison_Procure=False,
                    ResonancePrison_StartRaw=False, ResonancePrison_AutoStaff=False,
                    ResonancePrison_Admit=False, ResonancePrison_Graduate=False,
                    ResonancePrison_TransferStorage=False, ResonancePrison_TransportPrisoners=False,
                    ResonancePrison_TransportSell='none', ResonancePrison_TransportOverflowSell=False,
                    task_delay=lambda **kw: delays_a.append(kw),
                )
                r_only.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8),
                                                screenshot=lambda: None)
                r_only._clear_prison_overlay = lambda: None
                r_only.get_current_city = lambda: '修格里城'
                r_only.goto_prison = lambda: True
                r_only.collect_ready_raw = lambda: None
                r_only.procure_materials = lambda *a, **kw: False
                r_only.collect_workshop_products = lambda idx: idx == 0
                r_only.open_transfer_center = lambda: False

                def fake_daily_a(*a, **kw):
                    r_only._daily_deleted_count = 1
                    return []

                r_only.deliver_daily_orders = fake_daily_a
                r_only.start_batch = lambda pref, **kw: sb_calls_a.append(pref) or False
                r_only.ui_goto_main = lambda: None
                r_only.run()
                self.assertEqual(sb_calls_a, [])
                self.assertEqual(delays_a, [{'minute': 6}])

                delays_p = []
                sb_calls_p = []
                r_pwr = ResonancePrison.__new__(ResonancePrison)
                r_pwr.config = SimpleNamespace(
                    config_name='ut_pwr',
                    ResonancePrison_WeeklyOrder=False, ResonancePrison_DailyOrder=True,
                    ResonancePrison_DeleteBadDailyOrder=True, ResonancePrison_OrderFilter='',
                    ResonancePrison_OrderOnlyProduction=False, ResonancePrison_Procure=False,
                    ResonancePrison_StartRaw=False, ResonancePrison_AutoStaff=False,
                    ResonancePrison_Admit=False, ResonancePrison_Graduate=False,
                    ResonancePrison_TransferStorage=False, ResonancePrison_TransportPrisoners=False,
                    ResonancePrison_TransportSell='none', ResonancePrison_TransportOverflowSell=False,
                    task_delay=lambda **kw: delays_p.append(kw),
                )
                r_pwr.device = r_only.device
                r_pwr._clear_prison_overlay = lambda: None
                r_pwr.get_current_city = lambda: '修格里城'
                r_pwr.goto_prison = lambda: True
                r_pwr.collect_ready_raw = lambda: None
                r_pwr.procure_materials = lambda *a, **kw: False
                r_pwr.collect_workshop_products = lambda idx: True
                r_pwr.open_transfer_center = lambda: False

                def fake_daily_p(*a, **kw):
                    r_pwr._daily_deleted_count = 1
                    return []

                def fake_sb_p(pref, **kw):
                    sb_calls_p.append(kw.get('index'))
                    r_pwr._power_blocked = True
                    return False

                r_pwr.deliver_daily_orders = fake_daily_p
                r_pwr.start_batch = fake_sb_p
                r_pwr.ui_goto_main = lambda: None
                r_pwr.run()
                self.assertEqual(sb_calls_p, [0])
                self.assertEqual(delays_p, [{'server_update': True}])

    def test_transfer_exit_zoom_pan_back_and_amount_ocr_recovery(self):
        import cv2
        import numpy as np
        from module.base.timer import Timer
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison, page_resonance_prison_workshop
        from module.resonance.prison import ResonancePrison, STORE_AMOUNT
        from module.resonance.resonance_ui import ResonanceUI

        center_img = load_image(str(self.fixtures / 'prison_center.png'))

        # 1. Zoomed-in prison room dismisses blank wall via ui_additional(), without triggering on overview or transfer modal.
        zoomed_path = Path('screenshots/resonance/prison_transfer_zoomed_20261204.jpg')
        if zoomed_path.exists():
            zoomed_img = cv2.cvtColor(cv2.imread(str(zoomed_path)), cv2.COLOR_BGR2RGB)
            zoomed_img = cv2.resize(zoomed_img, (1280, 720))
            clicks = []
            task_ui = ResonancePrison.__new__(ResonancePrison)
            task_ui.interval_timer = {}
            task_ui.device = SimpleNamespace(image=center_img, click=lambda btn: clicks.append(btn.name))
            task_ui.appear = lambda btn, offset=(20, 20), **kw: btn.match(task_ui.device.image, offset=offset)
            with patch.object(ResonanceUI, 'ui_additional', return_value=False):
                self.assertFalse(task_ui.ui_additional())
                self.assertEqual(clicks, [])
                task_ui.device.image = zoomed_img
                self.assertTrue(task_ui.ui_additional())
                self.assertEqual(clicks, ['PRISON_ROOM_DISMISS'])
                # Interval guard rate-limits immediate repeat taps.
                self.assertFalse(task_ui.ui_additional())

            tx_path = Path('screenshots/resonance/prison-live/transfer_main_routes.png')
            tx_img = load_image(str(tx_path)) if tx_path.exists() else center_img
            task_tx = ResonancePrison.__new__(ResonancePrison)
            task_tx.interval_timer = {}
            task_tx.device = SimpleNamespace(image=tx_img, click=lambda btn: clicks.append(btn.name))
            task_tx.appear = lambda btn, offset=(20, 20), **kw: btn.match(task_tx.device.image, offset=offset)
            with patch.object(ResonanceUI, 'ui_additional', return_value=False):
                self.assertFalse(task_tx.ui_additional())

        # 2. open_first_workshop pans back up-left when prison canvas remained panned away from workshops.
        live_lower = Path('screenshots/resonance/prison-live/center_lower.png')
        live_center = Path('screenshots/resonance/prison-live/center.png')
        has_live_pair = live_lower.exists() and live_center.exists()
        panned_img = load_image(str(live_lower)) if has_live_pair else center_img.copy()
        target_center = load_image(str(live_center)) if has_live_pair else center_img
        if not has_live_pair:
            panned_img[92:, :] = 0
        swipes = []
        ws_clicks = []
        ws_state = {'entered': False}

        task_pan = ResonancePrison.__new__(ResonancePrison)
        task_pan.ui_ensure = lambda *a, **kw: True
        task_pan.wait_until_still = lambda *a, **kw: None
        task_pan.current_workshop_index = lambda: 0
        task_pan._wait_workshop_actions_ready = lambda timeout=1.5: True

        def fake_ws_swipe(src, dst, duration=0.8, name=''):
            swipes.append((name, src, dst))
            task_pan.device.image = target_center

        def fake_ws_click(btn):
            ws_clicks.append(btn.name)
            ws_state['entered'] = True

        task_pan.device = SimpleNamespace(image=panned_img, swipe=fake_ws_swipe, click=fake_ws_click)
        task_pan.appear = lambda btn, offset=(20, 20), **kw: btn.match(task_pan.device.image, offset=offset)
        task_pan._page_visible = lambda page: ws_state['entered'] if page is page_resonance_prison_workshop else False
        task_pan.loop = lambda **kw: [0]

        if has_live_pair:
            self.assertTrue(task_pan.open_first_workshop(0))
        else:
            from module.base.button import Button
            fake_btn = Button(area=(60, 20, 120, 40), color=(), button=(60, 20, 120, 40), name='WS_LABEL')
            with patch.object(
                assets.TEMPLATE_PRISON_WORKSHOP_LABEL, 'match_multi',
                side_effect=lambda *a, **kw: [fake_btn] if swipes else [],
            ):
                self.assertTrue(task_pan.open_first_workshop(0))
        self.assertFalse(task_pan._workshop_missing)
        self.assertEqual(swipes[0][0], 'PRISON_PAN_WORKSHOP')
        self.assertTrue(ws_clicks)

        # 3. Transfer amount OCR (802 vs 302 misread) recovers via 2x upscale and respects reserved ceiling.
        ware_path = Path('screenshots/resonance/prison-live/warehouse_amount.png')
        if ware_path.exists():
            self.assertEqual(STORE_AMOUNT.ocr(load_image(str(ware_path))), '1/150')

        task_amt = ResonancePrison.__new__(ResonancePrison)
        dummy_modal = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch('module.resonance.prison.STORE_AMOUNT.ocr', return_value='302/980'), \
                patch('module.resonance.prison.STORE_AMOUNT_2X.ocr', return_value=['802/980']):
            self.assertEqual(task_amt._read_fixed_modal_qty(dummy_modal, expected=800), (802, 980))
            # Keeps non-discrepant reading without unnecessary 2x override.
            self.assertEqual(task_amt._read_fixed_modal_qty(dummy_modal, expected=303), (302, 980))

        # Slider -> 302(2x->802) -> two '-' steps -> 800/980 -> confirm.
        seq_1x = iter(['1/980', '302/980', '801/980', '800/980'])
        amt_clicks = []
        amt_screen = {'done': False}

        def fake_amt_appear(btn, **kw):
            if amt_screen['done']:
                return btn is assets.PRISON_TRANSFER_GOODS_MODAL
            return btn in (assets.PRISON_STORE_AMOUNT, assets.PRISON_STORE_CONFIRM, assets.PRISON_STORE_CANCEL)

        def fake_amt_click(btn):
            name = getattr(btn, 'name', str(btn))
            amt_clicks.append(name)
            if name == assets.PRISON_STORE_CONFIRM.name:
                amt_screen['done'] = True

        task_amt.device = SimpleNamespace(image=dummy_modal, click=fake_amt_click, screenshot=lambda: None)
        task_amt.wait_until_still = lambda *a, **kw: None
        task_amt.loop = lambda **kw: [0, 1]
        task_amt.appear = fake_amt_appear
        task_amt.appear_then_click = lambda btn, **kw: (fake_amt_click(btn) or True) if fake_amt_appear(btn) else False
        with patch('module.resonance.prison.STORE_NAME.ocr', return_value='牛仔布'), \
                patch('module.resonance.prison.STORE_AMOUNT.ocr', side_effect=lambda *a: next(seq_1x, '800/980')), \
                patch('module.resonance.prison.STORE_AMOUNT_2X.ocr', return_value=['802/980']):
            self.assertTrue(task_amt._pick_transfer_fixed_item({'牛仔布': 180}))
        self.assertIn('PRISON_STORE_SLIDER', amt_clicks)
        self.assertIn(assets.PRISON_STORE_CONFIRM.name, amt_clicks)
        self.assertNotIn(assets.PRISON_STORE_CANCEL.name, amt_clicks)

        # Within 10 below excess confirms safely; exceeding excess (touching reserved) cancels.
        for final_read, expect_ok in (('796/980', True), ('805/980', False)):
            sub_clicks = []
            sub_screen = {'done': False}
            seq_sub = iter(['1/980'] + [final_read] * 15)
            task_sub = ResonancePrison.__new__(ResonancePrison)
            task_sub.wait_until_still = lambda *a, **kw: None
            task_sub.loop = lambda **kw: [0, 1]

            def sub_appear(btn, **kw):
                if sub_screen['done']:
                    return btn is assets.PRISON_TRANSFER_GOODS_MODAL
                return btn in (assets.PRISON_STORE_AMOUNT, assets.PRISON_STORE_CONFIRM, assets.PRISON_STORE_CANCEL)

            def sub_click(btn):
                name = getattr(btn, 'name', str(btn))
                sub_clicks.append(name)
                if name in (assets.PRISON_STORE_CONFIRM.name, assets.PRISON_STORE_CANCEL.name):
                    sub_screen['done'] = True

            task_sub.device = SimpleNamespace(image=dummy_modal, click=sub_click, screenshot=lambda: None)
            task_sub.appear = sub_appear
            task_sub.appear_then_click = lambda btn, **kw: (sub_click(btn) or True) if sub_appear(btn) else False
            with patch('module.resonance.prison.STORE_NAME.ocr', return_value='牛仔布'), \
                    patch('module.resonance.prison.STORE_AMOUNT.ocr', side_effect=lambda *a: next(seq_sub, final_read)):
                res = task_sub._pick_transfer_fixed_item({'牛仔布': 180})
            self.assertEqual(res, expect_ok)
            if expect_ok:
                self.assertIn(assets.PRISON_STORE_CONFIRM.name, sub_clicks)
            else:
                self.assertIn(assets.PRISON_STORE_CANCEL.name, sub_clicks)

    def test_prison_status_formatting_order_persistence_and_batch_crop(self):
        import tempfile
        import time
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison, WeeklyOrder
        from module.resonance.prison_state import (
            empty_prison_state, format_prison_status, load_prison_state, record_daily_orders,
            record_prison_summary, record_raw_batch, record_weekly_orders, record_workshop_batch,
            save_prison_state,
        )

        # 1. State schema preserves empty_prison_state() and formats orders + active/done batches cleanly.
        self.assertEqual(empty_prison_state(), {'workshops': {}, 'raw_workshops': {}})
        now = 1796400000.0
        state = empty_prison_state()
        record_workshop_batch(state, 0, '牛仔布', 170, 'short', 120, now=now - 600)
        record_workshop_batch(state, 3, '牛仔布', 70, 'short', 120, now=now - 7500)
        record_raw_batch(state, 'animal', '羊毛', 463, duration_minutes=60, now=now - 1200)
        record_weekly_orders(
            state,
            [
                WeeklyOrder('西服面料', 30, 240, 1200, 60, True),
                WeeklyOrder('天鹅绒椅披', 0, 0, 1200, 60, False),
            ],
            delivered={'西服面料': 60},
            now=now - 60,
        )
        record_daily_orders(
            state,
            [
                {'name': '纯棉布料', 'amount': 180, 'stock': 0, 'status': '待生产'},
                {'name': '牛仔裤', 'amount': 120, 'stock': 120, 'status': '已交付'},
                {'name': '牛仔裤', 'amount': 60, 'stock': 0, 'status': '待生产'},
                {'name': '废单', 'amount': 30, 'stock': 0, 'status': '已删除'},
            ],
            now=now - 30,
        )
        record_prison_summary(
            state, level=27, residents=(113, 132), product_warehouse=(1027, 1300),
            raw_warehouse=(580, 1300), now=now,
        )

        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / 'prison_status.json'
            with patch('module.resonance.prison_state.prison_state_path', return_value=state_file):
                save_prison_state('ut_ui', state)
                loaded = load_prison_state('ut_ui')

        status = format_prison_status(loaded, now=now)
        self.assertTrue(status['has_data'])
        self.assertIn('Lv27', status['meta_line'])
        self.assertIn('成品仓 1027/1300', status['meta_line'])
        self.assertIn('原料仓 580/1300', status['meta_line'])
        self.assertEqual([w['item'] for w in status['active_workshops']], ['牛仔布', '牛仔布'])
        self.assertEqual([w['output'] for w in status['active_workshops']], [170, 70])
        self.assertFalse(status['active_workshops'][0]['done'])
        self.assertTrue(status['active_workshops'][1]['done'])
        self.assertEqual(status['active_workshops'][1]['eta'], '已完工待领')
        self.assertEqual(status['active_raw'][0]['item'], '羊毛')
        self.assertEqual(status['active_raw'][0]['output'], 463)
        self.assertEqual(status['weekly_orders'][0]['name'], '西服面料')
        self.assertIn('本轮交付60', status['weekly_orders'][0]['status'])
        self.assertEqual(len(status['overview_lines']), 2)
        self.assertIn('1号 牛仔布×170', status['overview_lines'][0])
        self.assertIn('动物纤维 羊毛×463', status['overview_lines'][0])
        self.assertIn('周单 西服面料(240/1200)', status['overview_lines'][1])
        self.assertIn('纯棉布料×180', status['overview_lines'][1])
        self.assertNotIn('废单', status['overview_lines'][1])

        # 2. handle_weekly_orders & deliver_daily_orders persist scanned orders into _prison_state.
        task_ord = ResonancePrison.__new__(ResonancePrison)
        task_ord._state_name = ''
        task_ord._prison_state = empty_prison_state()
        task_ord.ui_ensure = lambda *a, **kw: None
        task_ord.device = SimpleNamespace(image=load_image(str(self.fixtures / 'prison_center.png')),
                                          click=lambda *a: None)
        weekly_rows = [WeeklyOrder('西服面料', 30, 240, 1200, 60, True), None, None, None, None]
        task_ord.weekly_row = lambda idx: weekly_rows[idx]
        with patch('module.resonance.prison.WEEKLY_SLOTS.ocr', return_value='1/3'):
            task_ord.handle_weekly_orders(graduate=False, spend=False)
        self.assertEqual(task_ord._prison_state['orders']['weekly'][0]['name'], '西服面料')
        self.assertTrue(task_ord._prison_state['orders']['weekly'][0]['accepted'])

        task_daily = ResonancePrison.__new__(ResonancePrison)
        task_daily._state_name = ''
        task_daily._prison_state = empty_prison_state()
        task_daily.ui_ensure = lambda *a, **kw: None
        task_daily.wait_until_still = lambda *a, **kw: None
        task_daily.device = SimpleNamespace(image=load_image(str(self.fixtures / 'prison_center.png')),
                                            click=lambda *a: None)
        task_daily.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        daily_names = iter(['纯棉布料', '牛仔裤'])
        with patch('module.resonance.prison.ORDER_ROW.ocr', side_effect=[['纯棉布料'], ['牛仔裤'], [''], [''], [''], [''], [''], ['']]), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', side_effect=lambda *a: next(daily_names)), \
                patch('module.resonance.prison.ORDER_STOCK.ocr', return_value='0'), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', return_value='180'), \
                patch('module.resonance.prison.ORDER_ACTION.ocr', return_value='物资不足'):
            wanted = task_daily.deliver_daily_orders({}, delete_bad=False)
        self.assertEqual(wanted, ['纯棉布料', '牛仔裤'])
        self.assertEqual(
            [(o['name'], o['amount'], o['status']) for o in task_daily._prison_state['orders']['daily']],
            [('纯棉布料', 180, '待生产'), ('牛仔裤', 180, '待生产')],
        )

        # 3. Widened batch_materials crop still reads 14/2 and 18/2, 0/2 cleanly on fixtures.
        task_mat = ResonancePrison.__new__(ResonancePrison)
        task_mat.device = SimpleNamespace(image=load_image(str(self.fixtures / 'prison_preview.png')))
        self.assertEqual(task_mat.batch_materials(), [(14, 2)])
        task_mat.device.image = load_image(str(self.fixtures / 'prison_shortage.png'))
        self.assertEqual(task_mat.batch_materials(), [(18, 2), (0, 2)])

    @unittest.skipIf(os.environ.get('GITHUB_ACTIONS') == 'true', 'OCR output differs with the upstream toolkit')
    def test_numeric_ocr_stock_gold_mask_yield_and_route_icon_strip(self):
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        from module.resonance.prison import (
            ORDER_STOCK, RAW_CYCLE_COST, WEEKLY_STOCK, ResonancePrison, _read_raw_yield,
        )

        # 1. Widened & preprocessed ORDER_STOCK / WEEKLY_STOCK & gold-masked RAW_CYCLE_COST on live shots
        daily_path = Path('screenshots/resonance/prison-live/live_daily_deliverable.png')
        if daily_path.exists():
            self.assertEqual(ORDER_STOCK.ocr(load_image(str(daily_path))), '80')
        weekly_path = Path('screenshots/resonance/prison-live/weekly_delivery.png')
        if weekly_path.exists():
            self.assertEqual(WEEKLY_STOCK.ocr(load_image(str(weekly_path))), '210')
        raw_path = Path('screenshots/resonance/prison-live/local_raw.png')
        if raw_path.exists():
            self.assertEqual(RAW_CYCLE_COST.ocr(load_image(str(raw_path))), '0')

        # 2. GoldMaskedOcr removes bright yellow coin icon so '9' never turns into '09'
        coin_canvas = np.full((720, 1280, 3), 30, dtype=np.uint8)
        pil_crop = Image.fromarray(coin_canvas[536:568, 330:480])
        draw = ImageDraw.Draw(pil_crop)
        draw.ellipse([96, 6, 114, 24], fill=(235, 195, 55), outline=(140, 100, 20))
        font = None
        for font_path in (r'C:\Windows\Fonts\MiSans-Regular.otf', r'C:\Windows\Fonts\arial.ttf'):
            if Path(font_path).exists():
                font = ImageFont.truetype(font_path, 15)
                break
        if font is None:
            self.skipTest('no TrueType font available for OCR digit fixture')
        draw.text((130, 8), '9', font=font, fill=(245, 245, 245))
        coin_canvas[536:568, 330:480] = np.array(pil_crop)
        self.assertEqual(RAW_CYCLE_COST.ocr(coin_canvas), '9')

        # 3. _read_raw_yield verifies unusually large >1500 readings with 2x upscale
        dummy_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch('module.resonance.prison.RAW_YIELD.ocr', return_value='5500'), \
                patch('module.resonance.prison.RAW_YIELD_2X.ocr', return_value=['550']):
            self.assertEqual(_read_raw_yield(dummy_img), 550)

        # 4. _parse_transfer_routes strips cube icon cleanly on transfer_main_routes.png
        routes_path = self.fixtures / 'prison_shots' / 'transfer_main_routes.png'
        if routes_path.exists():
            import cv2
            from module.resonance.prison import TRANSFER_ROUTE_CAP, _strip_route_cap_icon

            rt_img = load_image(str(routes_path))
            cap_crops = [
                cv2.resize(_strip_route_cap_icon(rt_img[y:y + 36, 1135:1255]), None, fx=2, fy=2,
                           interpolation=cv2.INTER_CUBIC)
                for y in [240 + 40 * i for i in range(6)]
            ]
            self.assertEqual(
                TRANSFER_ROUTE_CAP.ocr(cap_crops, direct_ocr=True),
                ['475/500', '341/350', '475/475', '64/500', '0/0', '0/350'],
            )
            task_rt = ResonancePrison.__new__(ResonancePrison)
            routes, idle_fleet = task_rt._parse_transfer_routes(rt_img)
            self.assertTrue(idle_fleet)
            self.assertEqual(routes.get('修格里城'), (475, 500))
            self.assertEqual(routes.get('海角城'), (341, 350))
            self.assertEqual(routes.get('岚心城'), (0, 350))
            self.assertNotIn('维蒂林场', routes)

    @unittest.skipIf(os.environ.get('GITHUB_ACTIONS') == 'true', 'OCR output differs with the upstream toolkit')
    def test_raw_speed_quantity_control_and_stop(self):
        import cv2
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import (
            RAW_CYCLE_COST, RAW_DEPOSIT, RAW_POWER_COST, RAW_WAREHOUSE, RAW_WORKERS, ResonancePrison,
            _raw_is_running, _read_raw_speed, _read_raw_yield, _read_selected_raw_material,
        )
        from module.resonance.prison_plan import (
            compute_raw_target_quantity, estimate_raw_eta_minutes, parse_raw_speed, raw_hourly_rate,
            should_stop_raw_workshop,
        )
        from module.resonance.prison_state import empty_prison_state, format_prison_status, record_raw_batch

        # 1. Pure speed & target/stop planners
        self.assertEqual(parse_raw_speed('9/1小时'), (9, 1))
        self.assertEqual(parse_raw_speed('18 / 2小时'), (18, 2))
        self.assertIsNone(parse_raw_speed(''))
        self.assertAlmostEqual(raw_hourly_rate((9, 1)), 9.0)
        self.assertEqual(raw_hourly_rate(None), 0.0)

        self.assertEqual(
            compute_raw_target_quantity('棉花', {'棉花': 180}, (580, 1350), hourly_rate=9.0),
            120,
        )
        self.assertEqual(
            compute_raw_target_quantity('棉花', {'棉花': 5}, (580, 1350), hourly_rate=9.0),
            24,
        )
        self.assertEqual(
            compute_raw_target_quantity('棉花', {'棉花': 500}, (1200, 1350), hourly_rate=9.0),
            42,
        )
        self.assertEqual(
            compute_raw_target_quantity('棉花', {'棉花': 100}, (1260, 1350), hourly_rate=9.0),
            0,
        )
        self.assertEqual(
            estimate_raw_eta_minutes(180, 19, 9.0, storage=(580, 1350)),
            1074,
        )
        self.assertEqual(
            estimate_raw_eta_minutes(45, 0, 9.0, storage=(580, 1350)),
            300,
        )
        self.assertTrue(
            should_stop_raw_workshop('棉花', 19, 180, storage=(1235, 1350), hourly_rate=9.0)[0]
        )
        self.assertTrue(
            should_stop_raw_workshop('棉花', 180, 180, storage=(580, 1350), hourly_rate=9.0)[0]
        )
        self.assertTrue(
            should_stop_raw_workshop('棉花', 19, 0, storage=(580, 1350), hourly_rate=9.0)[0]
        )
        self.assertFalse(
            should_stop_raw_workshop('棉花', 19, 180, storage=(580, 1350), hourly_rate=9.0)[0]
        )

        # 2. Running raw workshop screenshot verification (prison_raw_running_20261205.jpg)
        run_path = self.fixtures / 'prison_shots' / 'prison_raw_running_20261205.jpg'
        self.assertTrue(run_path.exists())
        run_img = cv2.resize(load_image(str(run_path)), (1280, 720))
        self.assertTrue(_raw_is_running(run_img))
        self.assertEqual(_read_raw_speed(run_img), (9, 1))
        self.assertEqual(_read_raw_yield(run_img), 19)
        self.assertEqual(_read_selected_raw_material(run_img, ('棉花', '亚麻')), '棉花')
        self.assertEqual(RAW_WORKERS.ocr(run_img), '9/9')
        self.assertEqual(RAW_WAREHOUSE.ocr(run_img), '580/1350')
        self.assertEqual(RAW_POWER_COST.ocr(run_img), '900')
        self.assertEqual(RAW_CYCLE_COST.ocr(run_img), '3375')
        self.assertEqual(RAW_DEPOSIT.ocr(run_img), '1543700')

        # Idle fixtures must never trigger _raw_is_running
        for idle_rel in (
            'screenshots/resonance/prison-live/local_raw.png',
            'screenshots/resonance/prison-live/raw_tools.png',
            'screenshots/resonance/prison-live/raw_assign.png',
        ):
            p = Path(idle_rel)
            if p.exists():
                self.assertFalse(_raw_is_running(load_image(str(p))), msg=idle_rel)

        # 3. stop_raw_workshop() handles confirm dialog -> returns to PRISON_RAW idle & clears ledger
        idle_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        stop_state = {'step': 0}
        stop_clicks = []

        def stop_click(btn):
            stop_clicks.append(btn.name)
            if btn.name == 'PRISON_RAW_STOP':
                stop_state['step'] = 1
            elif btn is assets.PRISON_WEEKLY_ACCEPT_CONFIRM:
                stop_state['step'] = 2

        t_stop = ResonancePrison.__new__(ResonancePrison)
        t_stop._state_name = ''
        t_stop._prison_state = empty_prison_state()
        record_raw_batch(t_stop._prison_state, 'plant', '棉花', 180, speed=(9, 1), target=180, produced=19)
        t_stop.device = SimpleNamespace(click=stop_click, image=run_img)

        def fake_stop_loop(**kw):
            for i in range(4):
                t_stop.device.image = idle_img if stop_state['step'] >= 2 else run_img
                yield i

        t_stop.loop = fake_stop_loop
        t_stop.appear = lambda btn, **kw: (
            (btn is assets.PRISON_WEEKLY_ACCEPT_CONFIRM) if stop_state['step'] == 1 else (btn is assets.PRISON_RAW)
        )
        t_stop.appear_then_click = lambda btn, **kw: (
            (stop_click(btn), True)[1]
            if (btn is assets.PRISON_WEEKLY_ACCEPT_CONFIRM and stop_state['step'] == 1)
            else False
        )
        t_stop.handle_reward_popup = lambda: False
        with patch('module.resonance.prison.RAW_START.ocr', return_value='开始生产'):
            self.assertTrue(t_stop.stop_raw_workshop('plant', '棉花', reason='已达目标产量'))
        self.assertIn('PRISON_RAW_STOP', stop_clicks)
        self.assertNotIn('plant', t_stop._prison_state['raw_workshops'])

        # 4. maintain_raw_workshops keeps needed under-target running workshop & updates progress/speed,
        # and stops running workshop once no longer needed.
        t_keep = ResonancePrison.__new__(ResonancePrison)
        t_keep._state_name = ''
        t_keep._prison_state = empty_prison_state()
        t_keep._material_needs = {'棉花': 180}
        t_keep._planned_raw = 0
        t_keep._power_blocked = False
        t_keep.config = SimpleNamespace(ResonancePrison_RawBackupStaff=False)
        t_keep.device = SimpleNamespace(image=run_img, click=lambda *a: None)
        t_keep.appear = lambda btn, **kw: btn is assets.PRISON_RAW
        t_keep.appear_then_click = lambda *a, **kw: False
        t_keep.raw_room = lambda cat: cat == 'plant'
        self.assertFalse(t_keep.maintain_raw_workshops())
        plant_entry = t_keep._prison_state['raw_workshops']['plant']
        self.assertEqual(plant_entry['material'], '棉花')
        self.assertEqual(plant_entry['speed'], [9, 1])
        self.assertEqual(plant_entry['produced'], 19)
        self.assertEqual(plant_entry['target'], 120)

        t_halt = ResonancePrison.__new__(ResonancePrison)
        t_halt._state_name = ''
        t_halt._prison_state = empty_prison_state()
        record_raw_batch(t_halt._prison_state, 'plant', '棉花', 180, speed=(9, 1), target=180, produced=19)
        t_halt._material_needs = {}
        t_halt._planned_raw = 0
        t_halt._power_blocked = False
        t_halt.config = SimpleNamespace(ResonancePrison_RawBackupStaff=False)
        t_halt.device = SimpleNamespace(image=run_img, click=lambda *a: None)
        t_halt.appear = lambda btn, **kw: btn is assets.PRISON_RAW
        t_halt.appear_then_click = lambda *a, **kw: False
        t_halt.raw_room = lambda cat: cat == 'plant'
        stopped_calls = []
        t_halt.stop_raw_workshop = lambda cat, mat, reason='': (stopped_calls.append((cat, mat, reason)), True)[1]
        self.assertFalse(t_halt.maintain_raw_workshops())
        self.assertEqual(len(stopped_calls), 1)
        self.assertEqual(stopped_calls[0][:2], ('plant', '棉花'))

        # 5. format_prison_status displays speed and target progress
        st_fmt = empty_prison_state()
        record_raw_batch(st_fmt, 'plant', '棉花', 180, duration_minutes=300, now=1000,
                         speed=(9, 1), target=180, produced=19)
        fmt = format_prison_status(st_fmt, now=1000)
        self.assertEqual(fmt['active_raw'][0]['speed_label'], '原料 · 9/1小时')
        self.assertEqual(fmt['active_raw'][0]['qty_text'], '19 / 180')
        self.assertIn('植物纤维 棉花 19/180(9/1h)', fmt['overview_lines'][0])

    def test_recipe_io_ratios_stock_deduction_worker_trim_and_warehouse_equilibrium(self):
        import cv2
        import numpy as np
        from module.resonance.page import page_resonance_prison_production
        from module.resonance.prison import OUTPUT, PRODUCT_WAREHOUSE, ResonancePrison, prison_button
        from module.resonance.prison_plan import (
            compute_intermediate_deficits, plan_workshop_recipe_order, product_warehouse_crowded,
            recipe_ingredient_need, resolve_raw_needs, workers_for_target_output,
        )

        # 1. Exact recipe IO math: 120 牛仔裤 -> 40 牛仔布 + 40 绣线 -> 8 亚麻
        self.assertEqual(recipe_ingredient_need('牛仔裤', 120), {'牛仔布': 40, '绣线': 40})
        self.assertEqual(recipe_ingredient_need('牛仔布', 40), {'亚麻': 8})
        self.assertEqual(resolve_raw_needs({'牛仔裤': 120}), {'亚麻': 8, '绣线': 40})
        self.assertEqual(
            resolve_raw_needs({'牛仔裤': 120}, known_stock={'牛仔布': 1027}),
            {'绣线': 40},
        )
        self.assertEqual(recipe_ingredient_need('灯芯绒休闲裤', 120), {'灯芯绒': 54, '缝纫工具包': 54})
        self.assertEqual(recipe_ingredient_need('灯芯绒', 54), {'棉花': 36})
        self.assertEqual(recipe_ingredient_need('纯棉布料', 180), {'棉花': 90})

        # Intermediate deficits subtract known_stock and spare in_flight_output
        self.assertEqual(
            compute_intermediate_deficits({'牛仔裤': 120}, known_stock={'牛仔布': 1027}),
            {},
        )
        self.assertEqual(
            compute_intermediate_deficits({'牛仔裤': 120}, known_stock={}),
            {'牛仔布': 40},
        )
        self.assertEqual(
            compute_intermediate_deficits({'牛仔裤': 120}, in_flight_output={'牛仔布': 40}),
            {},
        )

        # 2. workers_for_target_output scales down workers cleanly
        self.assertEqual(workers_for_target_output(17, 170, 40), 4)
        self.assertEqual(workers_for_target_output(11, 66, 60), 10)
        self.assertEqual(workers_for_target_output(11, 132, 120), 10)
        self.assertEqual(workers_for_target_output(15, 90, 54), 9)
        self.assertEqual(workers_for_target_output(10, 60, 120), 10)

        # 3. Crowded warehouse equilibrium blocks fallback & high-stock items
        self.assertTrue(product_warehouse_crowded((1027, 1350), planned_product=0))
        self.assertFalse(product_warehouse_crowded((500, 1350), planned_product=0))
        self.assertEqual(
            plan_workshop_recipe_order(
                ('牛仔裤', '牛仔布', '法兰绒'),
                demands={'牛仔裤': 60},
                in_flight_output={'牛仔裤': 60},
                in_flight_counts={'牛仔裤': 1},
                allow_fallback=False,
            ),
            (),
        )
        self.assertEqual(
            plan_workshop_recipe_order(
                ('牛仔裤', '牛仔布', '法兰绒'),
                demands={'牛仔裤': 60},
                in_flight_output={'牛仔裤': 60},
                in_flight_counts={'牛仔裤': 1},
                known_stock={'牛仔布': 1027},
                allow_fallback=True,
            ),
            ('法兰绒',),
        )

        # 4. start_batch trims 17w -> 4w for 牛仔布 (target=40) and 11w -> 10w for 牛仔裤 (target=60)
        for recipe_name, initial_w, out_per_w, target_need, expected_w in (
            ('牛仔布', 17, 10, 40, 4),
            ('牛仔裤', 11, 6, 60, 10),
        ):
            t_trim = ResonancePrison.__new__(ResonancePrison)
            t_trim._material_needs = {}
            t_trim._abundant_materials = set()
            t_trim._unbuildable_recipes = set()
            t_trim._known_stock = {}
            t_trim._recipe_ratios = {}
            t_trim._recipe_targets = {recipe_name: target_need}
            t_trim._current_remaining_demands = {recipe_name: target_need}
            t_trim._power_blocked = False
            t_trim._graduate_mode = False
            t_trim.config = SimpleNamespace(ResonancePrison_BatchDuration='short')
            t_trim.device = SimpleNamespace(
                image=np.zeros((720, 1280, 3), dtype=np.uint8),
                click=lambda btn: None, screenshot=lambda: None, stuck_record_add=lambda *_: None,
            )
            t_trim.open_first_workshop = lambda index=0: True
            t_trim.workshop_collection_button = lambda: None
            t_trim.loop = lambda **kw: [0]
            t_trim.ui_page_appear = lambda page, **kw: page is page_resonance_prison_production
            t_trim.appear = lambda btn, **kw: True
            t_trim.appear_then_click = lambda btn, **kw: True
            t_trim.wait_until_appear = lambda *a, **kw: True
            t_trim._select_duration_tier = lambda tier: True
            workers = [prison_button(f'W{i}', (1, 1, 2, 2)) for i in range(initial_w)]
            sel_cnt = [initial_w]
            t_trim.choose_idle_workers = lambda limit=None: list(workers)
            t_trim._selected_workers = lambda image: (sel_cnt[0], 18)

            def make_trim(cnt_ref):
                def _trim(sel, target):
                    del sel[target:]
                    cnt_ref[0] = target
                    return True
                return _trim

            t_trim._trim_selected_workers = make_trim(sel_cnt)
            t_trim.select_recipe = lambda pref, rec=recipe_name: rec
            t_trim.verify_batch = lambda: True
            t_trim.batch_materials = lambda: [(1000, sel_cnt[0] * 2)]
            t_trim._mark_workshop_started = lambda *a, **kw: None
            with patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='1027/1350'), \
                    patch('module.resonance.prison.OUTPUT.ocr', side_effect=lambda *a, ref=sel_cnt, opw=out_per_w: str(ref[0] * opw)):
                self.assertTrue(t_trim.start_batch((recipe_name,), staff=False))
            self.assertEqual(sel_cnt[0], expected_w)
            self.assertEqual(t_trim._last_started_output, expected_w * out_per_w)

        # 5. OCR verification on uploaded jeans screenshots
        s11 = Path('screenshots/resonance/prison_jeans_11w_2h_20261205.jpg')
        if s11.exists():
            im11 = cv2.resize(load_image(str(s11)), (1280, 720))
            t_o11 = ResonancePrison.__new__(ResonancePrison)
            t_o11.device = SimpleNamespace(image=im11)
            self.assertEqual(PRODUCT_WAREHOUSE.ocr(im11), '1027/1350')
            self.assertEqual(OUTPUT.ocr(im11), '66')
            self.assertEqual(t_o11.batch_materials()[0], (1027, 22))
        s4h = Path('screenshots/resonance/prison_jeans_10w_4h_20261205.jpg')
        if s4h.exists():
            im4h = cv2.resize(load_image(str(s4h)), (1280, 720))
            t_o4h = ResonancePrison.__new__(ResonancePrison)
            t_o4h.device = SimpleNamespace(image=im4h)
            self.assertEqual(PRODUCT_WAREHOUSE.ocr(im4h), '1107/1350')
            self.assertEqual(OUTPUT.ocr(im4h), '120')
            self.assertEqual(t_o4h.batch_materials()[0], (1107, 40))

    @unittest.skipIf(os.environ.get('GITHUB_ACTIONS') == 'true', 'OCR output differs with the upstream toolkit')
    def test_sewing_raw_claim_switch_and_multi_batch_same_workshop(self):
        import time
        import cv2
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import (
            RAW_WAREHOUSE, ResonancePrison, _raw_is_running, _read_raw_speed,
            _read_selected_raw_material, read_raw_amount,
        )
        from module.resonance.prison_plan import RECIPE_INPUTS
        from module.resonance.prison_state import (
            clear_workshop_batch, empty_prison_state, format_prison_status,
            in_flight_recipe_output, record_workshop_batch,
        )

        # 1. Recipe inputs: 灯芯绒休闲裤 needs 缝纫工具包 (not 绣线)
        self.assertEqual(RECIPE_INPUTS['灯芯绒休闲裤'], ('灯芯绒', '缝纫工具包'))

        # 2. OCR & detection on saved sewing raw workshop screenshot (可领取 81+6, 开始生产)
        sew_path = self.fixtures / 'prison_shots' / 'prison_raw_sewing_ready_20261205.jpg'
        self.assertTrue(sew_path.exists())
        sew_img = cv2.resize(load_image(str(sew_path)), (1280, 720))
        self.assertTrue(assets.PRISON_RAW.match(sew_img, offset=(5, 5)))
        self.assertTrue(assets.PRISON_RAW_CLAIM.match(sew_img, offset=(5, 5)))
        self.assertFalse(_raw_is_running(sew_img))
        self.assertEqual(_read_raw_speed(sew_img), (27, 2))
        self.assertEqual(RAW_WAREHOUSE.ocr(sew_img), '640/1350')
        self.assertEqual(_read_selected_raw_material(sew_img, ('缝纫工具包', '绣线')), '绣线')
        self.assertTrue(read_raw_amount(sew_img).startswith('81'))

        # 3. maintain_raw_workshops claims idle 绣线 (81+6=87), deducts 绣线 deficit, and switches to 缝纫工具包
        idle_sew_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        t_sew = ResonancePrison.__new__(ResonancePrison)
        t_sew._state_name = ''
        t_sew._prison_state = empty_prison_state()
        t_sew._material_needs = {'绣线': 40, '缝纫工具包': 30}
        t_sew._known_stock = {}
        t_sew._recipe_ratios = {}
        t_sew._planned_raw = 0
        t_sew._power_blocked = False
        t_sew._claimed_raw_during_maintain = False
        t_sew.config = SimpleNamespace(ResonancePrison_RawBackupStaff=False)
        t_sew.device = SimpleNamespace(image=sew_img, click=lambda *a: None)
        t_sew.raw_room = lambda cat: cat == 'sewing'
        t_sew.appear = lambda btn, **kw: (
            (btn is assets.PRISON_RAW_CLAIM) if t_sew.device.image is sew_img else False
        ) or (btn is assets.PRISON_RAW)
        claimed_calls = []

        def fake_claim(cat=None, storage=None):
            claimed_calls.append(cat)
            t_sew.device.image = idle_sew_img
            return True

        t_sew._claim_current_raw_room = fake_claim
        selected_mats = []
        started_mats = []
        t_sew.select_raw_recipe = lambda mat: (selected_mats.append(mat), True)[1]
        t_sew.start_raw_batch = lambda mat: (
            started_mats.append(mat),
            setattr(t_sew, '_last_raw_speed', (18, 2)),
            setattr(t_sew, '_last_raw_amount', 100),
            True,
        )[-1]
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='9/9'), \
                patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='727/1350'), \
                patch('module.resonance.prison.RAW_START.ocr', return_value='开始生产'):
            self.assertTrue(t_sew.maintain_raw_workshops(staff=False))
        self.assertEqual(claimed_calls, ['sewing'])
        self.assertTrue(t_sew._claimed_raw_during_maintain)
        self.assertEqual(selected_mats, ['缝纫工具包'])
        self.assertEqual(started_mats, ['缝纫工具包'])

        # 4. Concurrent multi-batch state tracking & clearing in same workshop
        now = time.time()
        st = empty_prison_state()
        k1 = record_workshop_batch(st, 0, '牛仔裤', 60, 'short', 120, now=now)
        k2 = record_workshop_batch(st, 0, '纯棉布料', 32, 'short', 120, now=now)
        self.assertEqual((k1, k2), ('0', '0:1'))
        self.assertEqual(in_flight_recipe_output(st, now=now), {'牛仔裤': 60, '纯棉布料': 32})
        fmt = format_prison_status(st, now=now)
        self.assertEqual([w['room'] for w in fmt['active_workshops']], ['1号生产车间', '1号生产车间'])
        self.assertEqual([w['item'] for w in fmt['active_workshops']], ['牛仔裤', '纯棉布料'])
        st['workshops'][k1]['finish_at'] = now - 600
        self.assertTrue(clear_workshop_batch(st, 0, only_expired=True, now=now))
        self.assertNotIn('0', st['workshops'])
        self.assertIn('0:1', st['workshops'])
        self.assertTrue(clear_workshop_batch(st, 0))
        self.assertEqual(st['workshops'], {})

        # 5. _schedule_workshops starts a 2nd batch in the SAME workshop when idle prisoners remain
        t_multi = ResonancePrison.__new__(ResonancePrison)
        t_multi._state_name = ''
        t_multi._prison_state = empty_prison_state()
        t_multi._material_needs = {}
        t_multi._abundant_materials = set()
        t_multi._known_stock = {'牛仔布': 1027}
        t_multi._recipe_ratios = {}
        t_multi._idle_workshops = set()
        t_multi._has_idle_workshop = False
        t_multi._planned_product = 0
        t_multi._power_blocked = False
        t_multi._workshop_missing = False
        t_multi._product_warehouse = (1027, 1350)
        sb_runs = []

        def fake_multi_start(pref, staff=False, index=0):
            sb_runs.append((index, pref, staff))
            if index == 0 and len(sb_runs) == 1:
                t_multi._last_started_recipe = '牛仔裤'
                t_multi._last_started_tier = 'short'
                t_multi._last_remaining_idle = 8
                record_workshop_batch(t_multi._prison_state, index, '牛仔裤', 60, 'short', 120, now=now)
                return True
            if index == 0 and len(sb_runs) == 2:
                t_multi._last_started_recipe = '纯棉布料'
                t_multi._last_started_tier = 'short'
                t_multi._last_remaining_idle = 0
                record_workshop_batch(t_multi._prison_state, index, '纯棉布料', 32, 'short', 120, now=now)
                return True
            return False

        t_multi.start_batch = fake_multi_start
        started, tiers = t_multi._schedule_workshops(
            [0], ('牛仔裤', '纯棉布料'), {'牛仔裤': 60, '纯棉布料': 32},
            True, True, False, False, [],
        )
        self.assertTrue(started)
        self.assertEqual(len(tiers), 2)
        self.assertEqual(len(sb_runs), 2)
        self.assertTrue(sb_runs[0][2])
        self.assertFalse(sb_runs[1][2])
        self.assertEqual(in_flight_recipe_output(t_multi._prison_state, now=now), {'牛仔裤': 60, '纯棉布料': 32})

    def test_select_recipe_scrolls_up_from_locked_bottom_and_matches_marquee_labels(self):
        import cv2
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_plan import match_recipe_label
        from module.resonance.prison_state import empty_prison_state, get_owned_recipes

        # 1. Marquee-scrolled recipe labels still match uniquely without false positives
        self.assertEqual(match_recipe_label('雨伞缝制法'), '尼龙晴雨伞')
        self.assertEqual(match_recipe_label('林闲裤剪裁法'), '灯芯绒休闲裤')
        self.assertEqual(match_recipe_label('靠垫缝制法法'), '法兰绒靠垫')
        self.assertEqual(match_recipe_label('高级女装剪裁法'), '高级女装')

        bot_path = self.fixtures / 'prison_shots' / 'prison_recipe_bottom_locked_20261205.jpg'
        top_path = self.fixtures / 'prison_shots' / 'prison_recipe_top_unlocked_20261205.jpg'
        self.assertTrue(bot_path.exists())
        self.assertTrue(top_path.exists())
        bot_img = cv2.resize(load_image(str(bot_path)), (1280, 720))
        top_img = cv2.resize(load_image(str(top_path)), (1280, 720))

        # 2. Opening scrolled down onto locked cards swipes UP to top_unlocked and matches marquee label
        swipes = []
        clicks = []
        state_rec = {'folded': True}

        def fake_swipe(src, dst, duration=0.45, name=''):
            swipes.append(name)
            if name == 'PRISON_RECIPE_SCROLL_TOP':
                t_rec.device.image = top_img

        def fake_click(btn):
            clicks.append(btn.name)
            if btn.name == 'PRISON_RECIPE':
                state_rec['folded'] = False

        t_rec = ResonancePrison.__new__(ResonancePrison)
        t_rec.interval_timer = {}
        t_rec._prison_state = empty_prison_state()
        t_rec._prison_state_dirty = False
        t_rec.device = SimpleNamespace(
            image=bot_img, click=fake_click, screenshot=lambda: None, swipe=fake_swipe,
        )
        t_rec.loop = lambda **kw: [0]
        t_rec.wait_until_still = lambda *a, **kw: None
        t_rec.appear = lambda btn, **kw: (
            state_rec['folded'] if btn is assets.PRISON_FOLD else (not state_rec['folded'])
        )
        t_rec.appear_then_click = lambda btn, **kw: False
        picked = t_rec.select_recipe(('灯芯绒休闲裤', '牛仔裤'))
        self.assertEqual(picked, '灯芯绒休闲裤')
        self.assertIn('PRISON_RECIPE_SCROLL_TOP', swipes)
        self.assertNotIn('PRISON_RECIPE_SCROLL', swipes)
        owned = get_owned_recipes(t_rec._prison_state)
        self.assertIn('灯芯绒休闲裤', owned)
        self.assertIn('尼龙晴雨伞', owned)
        self.assertIn('法兰绒靠垫', owned)
        self.assertIn('牛仔裤', owned)

        # 3. Unowned search on top_unlocked stops on saw_locked without scrolling down into locked cards
        swipes_unowned = []
        state_un = {'folded': True}
        t_un = ResonancePrison.__new__(ResonancePrison)
        t_un.interval_timer = {}
        t_un._prison_state = empty_prison_state()
        t_un._prison_state_dirty = False
        t_un.device = SimpleNamespace(
            image=top_img, click=lambda *a: None, screenshot=lambda: None,
            swipe=lambda src, dst, duration=0.45, name='': swipes_unowned.append(name),
        )
        t_un.loop = lambda **kw: [0]
        t_un.wait_until_still = lambda *a, **kw: None
        t_un.appear = lambda btn, **kw: state_un['folded'] if btn is assets.PRISON_FOLD else True
        t_un.appear_then_click = lambda btn, **kw: (
            state_un.__setitem__('folded', False) or True
        ) if btn is assets.PRISON_FOLD else False
        self.assertIsNone(t_un.select_recipe(('西服面料',)))
        self.assertNotIn('PRISON_RECIPE_SCROLL', swipes_unowned)

    def test_four_digit_transfer_net_warehouse_delta_marquee_and_nav(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison_production, page_resonance_prison_workshop
        from module.resonance.prison import ResonancePrison, STORE_AMOUNT
        from module.resonance.prison_plan import (
            batch_net_warehouse_delta, match_recipe_label, plan_workshop_recipe_order,
        )
        from module.resonance.prison_state import empty_prison_state

        # 1. STORE_AMOUNT wide ROI + 4-digit _pick_transfer_fixed_item + destination route cap budget
        self.assertEqual(STORE_AMOUNT.buttons, [(550, 371, 730, 401)])
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        pick_clicks = []
        pick_state = {'done': False}
        t_pick = ResonancePrison.__new__(ResonancePrison)
        t_pick.device = SimpleNamespace(image=blank, click=lambda btn: (
            pick_clicks.append(btn.name),
            pick_state.__setitem__('done', True) if btn.name == assets.PRISON_STORE_CONFIRM.name else None,
        ), screenshot=lambda: None)
        t_pick.wait_until_still = lambda *a, **kw: None
        t_pick.loop = lambda **kw: [0, 1]
        t_pick.appear = lambda btn, **kw: (
            btn is assets.PRISON_TRANSFER_GOODS_MODAL if pick_state['done']
            else btn in (assets.PRISON_STORE_AMOUNT, assets.PRISON_STORE_CONFIRM, assets.PRISON_STORE_CANCEL)
        )
        t_pick.appear_then_click = lambda btn, **kw: (
            t_pick.device.click(btn) or True
        ) if t_pick.appear(btn) else False
        seq_4d = iter(['1/1310', '1253/1310', '1250/1310'])
        with patch('module.resonance.prison.STORE_NAME.ocr', return_value='牛仔布'), \
                patch('module.resonance.prison.STORE_AMOUNT.ocr', side_effect=lambda *a: next(seq_4d, '1250/1310')):
            self.assertTrue(t_pick._pick_transfer_fixed_item({'牛仔布': 60}))
        self.assertEqual(t_pick._last_transfer_picked, 1250)
        self.assertIn(assets.PRISON_STORE_CONFIRM.name, pick_clicks)

        # Capped by max_qty=159 (海角城 remaining cap) and transport_graduate_goods stops once budget reaches 0
        routes_img = blank.copy()
        modal_img = blank.copy()
        for col in range(2):
            x = 562 + 91 * col
            modal_img[216:302, x:x + 86] = np.arange(86, dtype=np.uint8)[None, :, None]
        tx_picks = []
        tx_state = {'screen': 'routes'}

        def fake_tx_click(btn):
            if btn.name == 'PRISON_TRANSFER_GOODS':
                tx_state['screen'] = 'modal'
                t_tx.device.image = modal_img
            elif btn is assets.PRISON_TRANSFER_CONFIRM:
                tx_state['screen'] = 'routes'
                t_tx.device.image = routes_img

        t_tx = ResonancePrison.__new__(ResonancePrison)
        t_tx.interval_timer = {}
        t_tx.device = SimpleNamespace(image=routes_img, click=fake_tx_click, screenshot=lambda: None)
        t_tx.wait_until_still = lambda *a, **kw: None
        t_tx.loop = lambda **kw: [0, 1]
        t_tx._clear_prison_overlay = lambda: None

        def fake_tx_appear(btn, **kw):
            if tx_state['screen'] == 'routes':
                return btn is assets.PRISON_TRANSFER
            return btn in (assets.PRISON_TRANSFER_GOODS_MODAL, assets.PRISON_TRANSFER_CONFIRM)

        t_tx.appear = fake_tx_appear
        t_tx.appear_then_click = lambda btn, **kw: (fake_tx_click(btn) or True) if fake_tx_appear(btn) else False

        def fake_fixed_pick(reserved, max_qty=None):
            tx_picks.append(max_qty)
            t_tx._last_transfer_picked = int(max_qty or 0)
            return True

        t_tx._pick_transfer_fixed_item = fake_fixed_pick
        with patch('module.resonance.prison._find_transfer_modal_city_bands', return_value=[(240, 290, True)]), \
                patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['海角城']):
            ok_tx = t_tx.transport_graduate_goods(
                'cape', {'海角城': (341, 500)}, True, overflow_mode=True, reserved={'牛仔布': 60},
            )
        self.assertTrue(ok_tx)
        self.assertEqual(tx_picks, [159])

        # 2. batch_net_warehouse_delta + verify_batch + run() post-transfer follow-up scheduling
        self.assertEqual(batch_net_warehouse_delta('牛仔裤', 30, [(1310, 10), (73, 10)]), 20)
        self.assertEqual(batch_net_warehouse_delta('牛仔布', 30, [(519, 10)]), 30)

        t_vb = ResonancePrison.__new__(ResonancePrison)
        t_vb.device = SimpleNamespace(image=blank)
        t_vb._batch_tier = 'short'
        t_vb._raw_power_reserve = 0
        t_vb._planned_product = 15
        t_vb._active_batch_recipe = '牛仔裤'
        t_vb.appear = lambda *a, **kw: True
        t_vb.batch_materials = lambda: [(1310, 10), (73, 10)]
        with patch('module.resonance.prison._read_power', return_value=(26650, 28200)), \
                patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='1310/1350'), \
                patch('module.resonance.prison.OUTPUT.ocr', return_value='30'):
            # free_wh = 1350 - 1310 - 15 = 25; net = 30 - 10 = 20 <= 25 -> allowed
            self.assertTrue(t_vb.verify_batch())
            t_vb._active_batch_recipe = '牛仔布'
            t_vb.batch_materials = lambda: [(519, 10)]
            # Non-consuming recipe has net = 30 > 25 -> rejected
            self.assertFalse(t_vb.verify_batch())

        schedule_passes = []
        t_run = ResonancePrison.__new__(ResonancePrison)
        t_run.config = SimpleNamespace(
            config_name='',
            ResonancePrison_Graduate=False,
            ResonancePrison_OrderFilter='',
            ResonancePrison_OrderOnlyProduction=False,
            ResonancePrison_WeeklyOrder=False,
            ResonancePrison_DailyOrder=False,
            ResonancePrison_Admit=False,
            ResonancePrison_TransportPrisoners=False,
            ResonancePrison_TransportSell='none',
            ResonancePrison_TransportOverflowSell=True,
            ResonancePrison_AutoStaff=False,
            ResonancePrison_StartRaw=False,
            ResonancePrison_Procure=False,
            ResonancePrison_TransferStorage=True,
            task_delay=lambda **kw: None,
        )
        t_run.device = SimpleNamespace(image=blank)
        t_run._get_prison_state = lambda: t_run._prison_state
        t_run._save_prison_state = lambda: None
        t_run._clear_prison_overlay = lambda: None
        t_run.get_current_city = lambda: '修格里城'
        t_run.goto_prison = lambda: True
        t_run.collect_ready_raw = lambda: None
        t_run.procure_materials = lambda *a, **kw: False
        t_run.collect_workshop_products = lambda idx: True
        t_run.ui_goto_main = lambda: None

        def fake_schedule(indices, *a, **kw):
            schedule_passes.append(list(indices))
            if len(schedule_passes) == 1:
                t_run._unbuildable_recipes.add('牛仔布')
                t_run._has_idle_workshop = True
                t_run._idle_workshops.add(1)
                t_run._product_warehouse = (1310, 1350)
                return False, []
            self.assertEqual(t_run._unbuildable_recipes, {'牛仔布'})
            return True, ['short']

        t_run._schedule_workshops = fake_schedule
        t_run._run_transfer_center = lambda city, residents, *a, **kw: (residents, True)
        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                patch('module.resonance.prison.RESIDENTS.ocr', return_value='100/132'):
            t_run.run()
        self.assertEqual(schedule_passes, [[0, 1, 2, 3, 4, 5]])

        # 3. Live 16-label marquee matching + direct order ahead of unverified intermediate
        expected_marquee = {
            '缝制法尼龙晴': '尼龙晴雨伞',
            '棉花枕头缝制法': '棉花枕头',
            '纯棉T恤剪裁法': '纯棉T恤',
            '牛仔裤缝制法': '牛仔裤',
            '纯棉布料织造法': '纯棉布料',
            '牛仔布织造法': '牛仔布',
            '冲锋衣缝制法': '冲锋衣',
            '无纺布粘制法': '无纺布',
            '灯芯绒织造法': '灯芯绒',
            '剪裁法灯芯绒': '灯芯绒休闲裤',
            '羊毛布料织造法': '羊毛布料',
            '法兰绒织造法': '法兰绒',
            '缝制法法兰绒': '法兰绒靠垫',
            '岚心锦织造法': '岚心锦',
            '羽绒睡袋缝制法': '羽绒睡袋',
            '鹅绒被缝制法': '鹅绒被',
            '剪裁法花呢': '花呢上衣',
            '西服面料剪裁法': '西服面料',
        }
        for label, want in expected_marquee.items():
            self.assertEqual(match_recipe_label(label), want, msg=label)

        base_prio = ('牛仔裤', '灯芯绒休闲裤', '牛仔布', '灯芯绒')
        unverified_order = plan_workshop_recipe_order(
            base_prio,
            demands={'牛仔裤': 120},
            in_flight_output={'牛仔裤': 42},
            in_flight_counts={'牛仔裤': 1},
            intermediate_deficits={'牛仔布': 26},
            known_stock={},
        )
        self.assertLess(unverified_order.index('牛仔裤'), unverified_order.index('牛仔布'))
        proven_short_order = plan_workshop_recipe_order(
            base_prio,
            demands={'牛仔裤': 120},
            in_flight_output={'牛仔裤': 42},
            in_flight_counts={'牛仔裤': 1},
            intermediate_deficits={'牛仔布': 26},
            known_stock={'牛仔布': 0},
        )
        self.assertLess(proven_short_order.index('牛仔布'), proven_short_order.index('牛仔裤'))

        # 4. open_first_workshop returns to workshop nav instead of prison overview when in production page
        nav_calls = []
        ensure_calls = []
        t_nav = ResonancePrison.__new__(ResonancePrison)
        t_nav.device = SimpleNamespace(image=blank)
        t_nav._page_visible = lambda page: page is page_resonance_prison_production
        t_nav.ui_ensure = lambda page, **kw: ensure_calls.append(page)
        t_nav._workshop_nav_open = lambda img: False
        t_nav.current_workshop_index = lambda: 2
        t_nav.switch_workshop_via_nav = lambda idx: (nav_calls.append(idx) or True)
        self.assertTrue(t_nav.open_first_workshop(4))
        self.assertEqual(ensure_calls, [page_resonance_prison_workshop])
        self.assertEqual(nav_calls, [4])

        # 5. open_first_workshop recovers via vertical-first + bidirectional horizontal swipe when overshot
        from module.base.button import Button
        pan_swipes = []
        pan_clicks = []
        pan_state = {'entered': False}
        fake_ws_btn = Button(area=(840, 200, 920, 240), color=(), button=(840, 200, 920, 240), name='WS_LABEL')
        t_bidir = ResonancePrison.__new__(ResonancePrison)
        t_bidir.ui_ensure = lambda *a, **kw: True
        t_bidir.wait_until_still = lambda *a, **kw: None
        t_bidir.current_workshop_index = lambda: 0
        t_bidir._wait_workshop_actions_ready = lambda timeout=1.5: True
        t_bidir.device = SimpleNamespace(
            image=blank,
            swipe=lambda src, dst, duration=0.8, name='': pan_swipes.append(name),
            click=lambda btn: (pan_clicks.append(btn.name), pan_state.__setitem__('entered', True)),
        )
        t_bidir.appear = lambda btn, **kw: btn is assets.PRISON_CENTER
        t_bidir._page_visible = lambda page: pan_state['entered'] if page is page_resonance_prison_workshop else False
        t_bidir.loop = lambda **kw: [0]
        t_bidir._find_workshop_labels = lambda img: [fake_ws_btn] if 'PRISON_PAN_WORKSHOP_RIGHT' in pan_swipes else []
        self.assertTrue(t_bidir.open_first_workshop(0))
        self.assertEqual(pan_swipes, ['PRISON_PAN_WORKSHOP', 'PRISON_PAN_WORKSHOP_UL', 'PRISON_PAN_WORKSHOP_RIGHT'])
        self.assertEqual(pan_clicks, ['WS_LABEL'])

    def test_daily_orders_shared_stock_deduction_across_duplicate_recipes(self):
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_state import empty_prison_state
        import numpy as np

        blank = np.zeros((720, 1280, 3), dtype=np.uint8)

        # Case A: Two undeliverable 牛仔裤 orders (120 + 60) with stock 42 -> net deficit 138 (not 96)
        t_a = ResonancePrison.__new__(ResonancePrison)
        t_a._prison_state = empty_prison_state()
        t_a._get_prison_state = lambda: t_a._prison_state
        t_a._save_prison_state = lambda: None
        t_a.ui_ensure = lambda *a, **kw: True
        t_a.wait_until_still = lambda *a, **kw: None
        t_a.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        t_a.device = SimpleNamespace(image=blank, click=lambda *a, **kw: None)
        with patch('module.resonance.prison.ORDER_ROW.ocr',
                   side_effect=[['牛仔裤'], ['牛仔裤'], ['暂无'], ['暂无'], ['暂无'], ['暂无'], ['暂无'], ['暂无']]), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', side_effect=['牛仔裤', '牛仔裤']), \
                patch('module.resonance.prison.ORDER_STOCK.ocr', side_effect=['42', '42']), \
                patch('module.resonance.prison.ORDER_ACTION.ocr', side_effect=['物资不足', '物资不足']), \
                patch('module.resonance.prison.ORDER_ACTION_DARK.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_BRIGHT.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', side_effect=['120', '60']):
            wanted_a = t_a.deliver_daily_orders(reserved={}, delete_bad=False)
        self.assertEqual(wanted_a, ['牛仔裤', '牛仔裤'])
        self.assertEqual(t_a._daily_deficits['牛仔裤'], 138)
        self.assertEqual(t_a._daily_reserved['牛仔裤'], 180)

        # Case B: First 牛仔裤 (120) unmet at stock 70, second (60) delivered leaving stock 10 -> deficit 110
        tap_once = {'clicked': False}
        t_b = ResonancePrison.__new__(ResonancePrison)
        t_b._prison_state = empty_prison_state()
        t_b._known_stock = {}
        t_b._get_prison_state = lambda: t_b._prison_state
        t_b._save_prison_state = lambda: None
        t_b.ui_ensure = lambda *a, **kw: True
        t_b.wait_until_still = lambda *a, **kw: None
        t_b.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        t_b.appear_then_click = lambda btn, **kw: (
            (tap_once.__setitem__('clicked', True) or True)
            if (btn is assets.TAP_BLANK_EXIT and not tap_once['clicked']) else False
        )
        t_b.handle_reward_popup = lambda: False
        t_b.loop = lambda **kw: [0, 1]
        t_b.device = SimpleNamespace(image=blank, click=lambda *a, **kw: None, stuck_record_clear=lambda: None)
        with patch('module.resonance.prison.ORDER_ROW.ocr',
                   side_effect=[['牛仔裤'], ['牛仔裤'], ['牛仔裤']] + [['暂无']] * 7), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', side_effect=['牛仔裤', '牛仔裤', '空置', '牛仔裤']), \
                patch('module.resonance.prison.ORDER_STOCK.ocr', side_effect=['70', '70', '10', '10']), \
                patch('module.resonance.prison.ORDER_ACTION.ocr', side_effect=['物资不足', '交付订单', '物资不足']), \
                patch('module.resonance.prison.ORDER_ACTION_DARK.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_BRIGHT.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', side_effect=['120', '60', '120']):
            wanted_b = t_b.deliver_daily_orders(reserved={}, delete_bad=False)
        self.assertEqual(wanted_b, ['牛仔裤'])
        self.assertEqual(t_b._daily_deficits['牛仔裤'], 110)
        self.assertEqual(t_b._daily_reserved['牛仔裤'], 120)
        self.assertEqual(t_b._known_stock['牛仔裤'], 10)

    def test_daily_orders_record_coin_reward_once_per_confirmed_delivery(self):
        import numpy as np
        from module.resonance import assets, prison

        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        image[462:591, 600:1055] = load_image(self.fixtures / 'prison_shots' / 'daily_coin_reward.png')
        self.assertEqual(prison.ORDER_REWARD.ocr(image), '24381')
        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task._state_name = 'TEST'
        task._save_prison_state = Mock()
        task.device = SimpleNamespace(image=image, click=Mock(), stuck_record_clear=Mock())
        task.ui_ensure = Mock()
        task.wait_until_still = Mock()
        task.appear = lambda button, **kw: button is assets.PRISON_DAILY
        task.loop = Mock(side_effect=[range(2), range(3), range(4)])
        task.appear_then_click = Mock(side_effect=[True, False, True, True, False, True, False, False, False])
        task.handle_reward_popup = lambda: False
        with patch.object(prison.ORDER_ROW, 'ocr', side_effect=[['牛仔布'], ['棉花枕头'], ['棉花枕头']]), \
                patch.object(prison.ORDER_NAMES, 'ocr', side_effect=[
                    '牛仔布', '棉花枕头', '棉花枕头', '棉花枕头', '棉花枕头', '', '棉花枕头', '棉花枕头',
                ]), \
                patch.object(prison.ORDER_STOCK, 'ocr', side_effect=['80', '150', '150', '90', '90', '', '90', '90']), \
                patch.object(prison.ORDER_AMOUNT, 'ocr', return_value='60'), \
                patch.object(prison.ORDER_ACTION, 'ocr', return_value='交付订单'), \
                patch.object(prison, 'record_trade_profit') as ledger:
            task.deliver_daily_orders()

        self.assertEqual([(args, kw) for args, kw in ledger.call_args_list], [
            (('TEST', 24381), {'prison_order': '牛仔布'}),
            (('TEST', 24381), {'prison_order': '棉花枕头'}),
        ])
        self.assertEqual([entry['status'] for entry in task._prison_state['orders']['daily']],
                         ['已交付', '已交付', '待交付'])

    def test_daily_orders_rescan_from_top_after_delivery(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_state import empty_prison_state

        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        t = ResonancePrison.__new__(ResonancePrison)
        t._prison_state = empty_prison_state()
        t._known_stock = {}
        t._get_prison_state = lambda: t._prison_state
        t._save_prison_state = lambda: None
        t.ui_ensure = lambda *a, **kw: True
        t.wait_until_still = lambda *a, **kw: None
        t.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        t.appear_then_click = lambda btn, **kw: False
        t.handle_reward_popup = lambda: False
        t.loop = lambda **kw: [0, 1]
        row_clicks = []

        def fake_click(btn):
            if btn.name == 'PRISON_DAILY_ORDER':
                row_clicks.append(btn.area[1])

        t.device = SimpleNamespace(image=blank, click=fake_click, screenshot=lambda: None,
                                   stuck_record_clear=lambda: None)

        with patch('module.resonance.prison.ORDER_ROW.ocr',
                   side_effect=[
                       ['纯棉布料'], ['牛仔裤'],
                       ['棉花枕头'], ['纯棉布料'], ['灯芯绒休闲裤'],
                   ] + [['暂无']] * 5), \
                patch('module.resonance.prison.ORDER_NAMES.ocr',
                      side_effect=['纯棉布料', '牛仔裤'] + ['棉花枕头'] * 3 + ['纯棉布料', '灯芯绒休闲裤']), \
                patch('module.resonance.prison.ORDER_STOCK.ocr',
                      side_effect=['0', '80'] + ['0'] * 5), \
                patch('module.resonance.prison.ORDER_ACTION.ocr',
                      side_effect=['物资不足', '交付订单', '物资不足', '物资不足', '物资不足']), \
                patch('module.resonance.prison.ORDER_ACTION_DARK.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_BRIGHT.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', return_value='60'):
            wanted = t.deliver_daily_orders(reserved={}, delete_bad=False)

        self.assertEqual(wanted, ['棉花枕头', '纯棉布料', '灯芯绒休闲裤'])
        self.assertEqual(t._daily_reserved, {'棉花枕头': 60, '纯棉布料': 60, '灯芯绒休闲裤': 60})
        self.assertEqual(t._daily_deficits, {'棉花枕头': 60, '纯棉布料': 60, '灯芯绒休闲裤': 60})
        # Clicked row 0 (94), row 1 (168) -> delivered -> restarted at row 0 (94), row 1 (168), row 2 (242)
        self.assertEqual(row_clicks, [94, 168, 94, 168, 242])
        self.assertEqual(
            [(o['name'], o['status']) for o in t._prison_state['orders']['daily']],
            [
                ('牛仔裤', '已交付'),
                ('棉花枕头', '待生产'),
                ('纯棉布料', '待生产'),
                ('灯芯绒休闲裤', '待生产'),
            ],
        )

        # Rescan after delivery with delete_bad=True also catches newly spawned unowned row-0 orders
        t_del = ResonancePrison.__new__(ResonancePrison)
        t_del._prison_state = {'workshops': {}, 'raw_workshops': {}, 'owned_recipes': ['纯棉布料', '牛仔裤']}
        t_del._known_stock = {}
        t_del._get_prison_state = lambda: t_del._prison_state
        t_del._save_prison_state = lambda: None
        t_del.ui_ensure = lambda *a, **kw: True
        t_del.wait_until_still = lambda *a, **kw: None
        t_del.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        t_del.appear_then_click = lambda btn, **kw: False
        t_del.handle_reward_popup = lambda: False
        t_del.loop = lambda **kw: [0, 1]
        t_del.device = SimpleNamespace(image=blank, click=lambda *a, **kw: None, screenshot=lambda: None,
                                       stuck_record_clear=lambda: None)
        deleted = []
        t_del._delete_bad_daily_order = lambda idx, nm: (deleted.append((idx, nm)), True)[1]

        with patch('module.resonance.prison.ORDER_ROW.ocr',
                   side_effect=[['纯棉布料'], ['牛仔裤'], ['蕾丝花边'], ['纯棉布料']] + [['暂无']] * 7), \
                patch('module.resonance.prison.ORDER_NAMES.ocr',
                      side_effect=['纯棉布料', '牛仔裤', '蕾丝花边', '蕾丝花边', '蕾丝花边', '纯棉布料']), \
                patch('module.resonance.prison.ORDER_STOCK.ocr',
                      side_effect=['0', '80', '0', '0', '0', '0']), \
                patch('module.resonance.prison.ORDER_ACTION.ocr',
                      side_effect=['物资不足', '交付订单', '物资不足', '物资不足']), \
                patch('module.resonance.prison.ORDER_ACTION_DARK.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_BRIGHT.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', return_value='60'):
            wanted_del = t_del.deliver_daily_orders(reserved={}, delete_bad=True)

        self.assertEqual(deleted, [(0, '蕾丝花边')])
        self.assertEqual(wanted_del, ['纯棉布料'])
        self.assertEqual(t_del._daily_deleted_count, 1)

    def test_committed_freight_keeps_orders_and_workshops_running_and_caps_delay(self):
        import time
        import numpy as np
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_state import empty_prison_state, record_raw_batch

        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        now = time.time()
        events = []
        delays = []

        t_f = ResonancePrison.__new__(ResonancePrison)
        t_f._prison_state = empty_prison_state()
        record_raw_batch(t_f._prison_state, 'plant', '棉花', 150, duration_minutes=485, now=now)
        t_f._prison_state['procurement_pending'] = ['棉花']
        t_f._get_prison_state = lambda: t_f._prison_state
        t_f._save_prison_state = lambda: None
        t_f._clear_prison_overlay = lambda: None
        t_f.device = SimpleNamespace(image=blank, screenshot=lambda: None)
        t_f.config = SimpleNamespace(
            config_name='prison-test',
            ResonancePrison_WeeklyOrder=True,
            ResonancePrison_DailyOrder=True,
            ResonancePrison_DeleteBadDailyOrder=False,
            ResonancePrison_Procure=True,
            ResonancePrison_TransferStorage=True,
            ResonancePrison_AutoStaff=False,
            ResonancePrison_StartRaw=True,
            ResonancePrison_TransportPrisoners=True,
            ResonancePrison_PrisonerFilter='blue',
            ResonancePrison_TransportSell='auto',
            ResonancePrison_TransportOverflowSell=True,
            ResonancePrison_Admit=False,
            ResonancePrison_Graduate=False,
            ResonancePrison_OrderOnlyProduction=False,
            ResonancePrison_OrderFilter='',
            task_delay=lambda **kw: delays.append(kw),
        )
        t_f.get_current_city = lambda: '荒原站'
        t_f.goto_prison = lambda: True
        t_f.ui_goto_main = lambda: None
        t_f.collect_ready_raw = lambda: events.append('collect_raw')
        t_f.collect_workshop_products = lambda idx: False
        t_f.handle_weekly_orders = lambda grad, spend=True, **kw: (events.append(('weekly', spend)), {})[1]
        t_f.deliver_daily_orders = lambda *a, **kw: (events.append('daily'), ['牛仔裤'])[1]
        t_f.procure_materials = lambda reserved, spend=True: (events.append(('procure', spend)), False)[1]
        t_f.maintain_raw_workshops = lambda staff=True: (events.append('maintain_raw'), False)[1]
        t_f._schedule_workshops = lambda *a, **kw: (events.append('schedule'), (False, []))[1]
        t_f._run_transfer_center = lambda *a, **kw: (events.append('transfer'), (False, False))[1]

        with patch('module.resonance.prison.load_prison_state', return_value=t_f._prison_state), \
                patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.caravan.load_trade_state', return_value={'bought_city': '修格里城'}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
                patch('module.resonance.prison.RESIDENTS.ocr', return_value='113/132'):
            t_f.run()

        self.assertTrue(t_f._allow_move)
        self.assertTrue(t_f._has_committed_freight)
        self.assertFalse(t_f.deposit_raw_coins(5000))
        self.assertIn(('weekly', True), events)
        self.assertIn('daily', events)
        self.assertIn('schedule', events)
        self.assertIn('maintain_raw', events)
        self.assertIn(('procure', False), events)
        self.assertNotIn(('procure', True), events)
        self.assertNotIn('transfer', events)
        self.assertNotIn('prisoner_maintenance', t_f._prison_state)
        self.assertEqual(delays, [{'minute': 15}])

    def test_dynamic_raw_buffer_and_crowded_warehouse(self):
        from module.resonance.prison_plan import choose_idle_raw_material, compute_raw_target_quantity

        self.assertEqual(choose_idle_raw_material('plant', ['牛仔裤'], storage=(350, 1000)), ('亚麻', 24))
        self.assertEqual(choose_idle_raw_material('plant', ['牛仔裤'], {'亚麻': 20}, (350, 1000)), (None, 0))
        self.assertEqual(choose_idle_raw_material('plant', ['牛仔裤'], storage=(530, 1000)), ('亚麻', 20))
        self.assertEqual(compute_raw_target_quantity('亚麻', {'亚麻': 20}, (530, 1000),
                                                     hourly_rate=15, prestock=True), 20)
        self.assertEqual(compute_raw_target_quantity('绣线', {'绣线': 5}, (650, 1000), planned_raw=50), 5)

    def test_repeated_daily_orders_compete_only_when_overloaded(self):
        from module.resonance.prison_plan import LEVELING_RECIPES, select_overloaded_daily_order_indices

        rows = [dict(index=i, name=name, amount=60, stock=0)
                for i, name in enumerate(('牛仔裤', '牛仔裤', '纯棉布料'))]
        self.assertEqual(select_overloaded_daily_order_indices(rows[:2], LEVELING_RECIPES), [])
        self.assertEqual(select_overloaded_daily_order_indices(rows, LEVELING_RECIPES), [1])

    def test_parallel_workshops_prioritize_ready_orders_and_missing_cloth(self):
        from module.resonance.prison_plan import plan_workshop_recipe_order

        self.assertEqual(plan_workshop_recipe_order(
            ('牛仔裤', '牛仔布', '法兰绒睡衣'), {'牛仔裤': 60, '法兰绒睡衣': 60},
            known_stock={'牛仔布': 0}, intermediate_deficits={'牛仔布': 20}),
            ('法兰绒睡衣', '牛仔布', '牛仔裤'))
        self.assertEqual(plan_workshop_recipe_order(
            ('牛仔裤', '牛仔布'), known_stock={'牛仔裤': 20}, in_flight_output={'牛仔裤': 40}),
            ('牛仔布',))

    def test_pending_batches_update_fallback_and_order_material_targets(self):
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_state import empty_prison_state, record_workshop_batch

        task = ResonancePrison.__new__(ResonancePrison)
        task._prison_state = empty_prison_state()
        task._recipe_ratios = {}
        task._recipe_targets = {}
        task._known_stock = {'牛仔布': 10}
        task._material_needs = {'亚麻': 100}
        record_workshop_batch(task._prison_state, 0, '牛仔布', 30, 'short', 120)
        self.assertEqual(task._target_output_for_recipe('牛仔布'), 20)
        task._reserved = {'牛仔布': 40}
        demands = {'牛仔布': 30, '牛仔裤': 60}
        task._refresh_material_needs(demands, ['牛仔裤'], False)
        self.assertEqual(task._material_needs, {'亚麻': 4, '绣线': 20})
        record_workshop_batch(task._prison_state, 1, '牛仔裤', 60, 'short', 120)
        task._refresh_material_needs(demands, ['牛仔裤'], False)
        self.assertEqual(task._material_needs, {})

    def test_order_workload_consumes_shared_stock_once(self):
        from module.resonance.prison_plan import _order_workload

        stock = {'法兰绒睡衣': 5, '法兰绒': 1, '羊毛': 2}
        raw, hours = _order_workload('法兰绒睡衣', 10, stock)
        self.assertEqual(raw, {'绣线': 2, '羊毛': 2})
        self.assertEqual((hours['production'], hours['animal'], hours['sewing']), (4, 0, 2))
        _, hours = _order_workload('法兰绒睡衣', 10, stock)
        self.assertEqual((hours['production'], hours['animal'], hours['sewing']), (10, 6, 4))

    def test_weekly_load_and_inflight_change_daily_selection(self):
        from module.resonance.prison_plan import LEVELING_RECIPES, select_overloaded_daily_order_indices

        rows = [dict(index=i, name=n, amount=60, stock=0)
                for i, n in enumerate(('法兰绒睡衣', '法兰绒', '羊毛布料'))]
        weekly = {'灯芯绒休闲裤': 300}
        stock = {'灯芯绒休闲裤': 60}
        self.assertEqual(select_overloaded_daily_order_indices(
            rows, LEVELING_RECIPES, weekly_reserved=weekly, known_stock=stock), [0])
        self.assertEqual(select_overloaded_daily_order_indices(
            rows, LEVELING_RECIPES, weekly_reserved=weekly, known_stock=stock,
            in_flight={'灯芯绒休闲裤': 240}), [1])
        self.assertEqual(stock, {'灯芯绒休闲裤': 60})

    def test_weekly_pajamas_keep_tweed_and_drop_duplicate_daily(self):
        from module.resonance.prison_plan import LEVELING_RECIPES, select_overloaded_daily_order_indices

        rows = [dict(index=0, name='花呢上衣', amount=60, stock=28),
                dict(index=1, name='牛仔裤', amount=180, stock=3)]
        rows.extend(dict(index=i, name='法兰绒睡衣', amount=120, stock=18) for i in range(2, 5))
        self.assertEqual(select_overloaded_daily_order_indices(
            rows, LEVELING_RECIPES, slot_count=8, weekly_reserved={'法兰绒睡衣': 300},
            known_stock={'羊毛': 106, '绣线': 89, '缝纫工具包': 90, '亚麻': 2}), [4])

    def test_weekly_xp_breaks_ties_after_delivery_readiness(self):
        from module.resonance.prison_plan import WeeklyOrder, choose_weekly_orders

        dress = WeeklyOrder('蕾丝连衣裙', 60, 0, 1200, 60, False)
        suit = WeeklyOrder('西服', 60, 0, 1200, 60, False)
        self.assertEqual(choose_weekly_orders([suit, dress], 1, {}), [dress])
        full = suit._replace(stock=1200)
        self.assertEqual(choose_weekly_orders([full, dress], 1, {}), [full])

    def test_daily_order_raw_room_balancing(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_plan import (
            recipe_primary_raw_room, select_overloaded_daily_order_indices,
        )

        # User's 5-order plant overload board: 棉花枕头, 纯棉布料, 灯芯绒休闲裤 x2, 牛仔裤
        orders = [
            {'index': 0, 'name': '棉花枕头', 'amount': 60, 'stock': 0},
            {'index': 1, 'name': '纯棉布料', 'amount': 60, 'stock': 4},
            {'index': 2, 'name': '灯芯绒休闲裤', 'amount': 60, 'stock': 0},
            {'index': 3, 'name': '灯芯绒休闲裤', 'amount': 60, 'stock': 0},
            {'index': 4, 'name': '牛仔裤', 'amount': 60, 'stock': 0},
        ]
        three_room_owned = {'棉花枕头', '纯棉布料', '灯芯绒休闲裤', '牛仔裤', '法兰绒', '尼龙晴雨伞'}
        self.assertEqual(recipe_primary_raw_room('棉花枕头'), 'plant')
        self.assertEqual(recipe_primary_raw_room('法兰绒'), 'animal')
        self.assertEqual(recipe_primary_raw_room('尼龙晴雨伞'), 'artificial')

        # 3 rooms owned, 5 slots -> cap=2 per room; keeps 牛仔裤 (4 亚麻) & one 灯芯绒休闲裤 (18 棉花), deletes 0/1/3
        overloaded = select_overloaded_daily_order_indices(
            orders, owned_recipes=three_room_owned, slot_count=5,
        )
        self.assertEqual(overloaded, [0, 1, 3])

        # Single-room owned pool or unknown owned_recipes disables cross-room deletion safely
        self.assertEqual(
            select_overloaded_daily_order_indices(orders, owned_recipes={'棉花枕头', '纯棉布料', '牛仔裤'}, slot_count=5),
            [],
        )
        self.assertEqual(select_overloaded_daily_order_indices(orders, owned_recipes=None, slot_count=5), [])

        # Order >=35% stocked or backed by stocked intermediate 灯芯绒 is protected over lighter orders
        overloaded_prot = select_overloaded_daily_order_indices(
            [
                {'index': 0, 'name': '棉花枕头', 'amount': 60, 'stock': 30},
                {'index': 1, 'name': '纯棉布料', 'amount': 60, 'stock': 0},
                {'index': 2, 'name': '灯芯绒休闲裤', 'amount': 60, 'stock': 0},
                {'index': 3, 'name': '牛仔裤', 'amount': 60, 'stock': 0},
            ],
            owned_recipes=three_room_owned, slot_count=5, known_stock={'灯芯绒': 30},
        )
        # Index 2 (0 net room raw with 30 灯芯绒) and index 0 (50% stocked) are kept; index 1 & 3 are excess
        self.assertEqual(overloaded_prot, [1, 3])

        # Integration in deliver_daily_orders(delete_bad=True): deletes 3, 1, 0 in descending order
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        t = ResonancePrison.__new__(ResonancePrison)
        t._prison_state = {'workshops': {}, 'raw_workshops': {}, 'owned_recipes': sorted(three_room_owned)}
        t._known_stock = {'纯棉布料': 4}
        t._get_prison_state = lambda: t._prison_state
        t._save_prison_state = lambda: None
        t.ui_ensure = lambda *a, **kw: True
        t.wait_until_still = lambda *a, **kw: None
        t.appear = lambda btn, **kw: btn is assets.PRISON_DAILY
        t.loop = lambda **kw: [0]
        t.device = SimpleNamespace(image=blank, click=lambda *a, **kw: None, screenshot=lambda: None)
        deleted = []
        t._delete_bad_daily_order = lambda idx, nm: (deleted.append((idx, nm)), True)[1]

        row_seq = ['棉花枕头', '纯棉布料', '灯芯绒休闲裤', '灯芯绒休闲裤', '牛仔裤', '整顿中心解锁', '整顿中心解锁', '整顿中心解锁']
        # Initial scan reads names for rows 0..4, then descending overloaded deletion verifies rows 3, 1, 0
        name_seq = ['棉花枕头', '纯棉布料', '灯芯绒休闲裤', '灯芯绒休闲裤', '牛仔裤', '灯芯绒休闲裤', '纯棉布料', '棉花枕头']
        stock_seq = ['0', '4', '0', '0', '0']
        with patch('module.resonance.prison.ORDER_ROW.ocr', side_effect=[[r] for r in row_seq]), \
                patch('module.resonance.prison.ORDER_NAMES.ocr', side_effect=name_seq), \
                patch('module.resonance.prison.ORDER_STOCK.ocr', side_effect=stock_seq), \
                patch('module.resonance.prison.ORDER_AMOUNT.ocr', return_value='60'), \
                patch('module.resonance.prison.ORDER_ACTION.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_DARK.ocr', return_value='物资不足'), \
                patch('module.resonance.prison.ORDER_ACTION_BRIGHT.ocr', return_value='物资不足'):
            wanted = t.deliver_daily_orders(reserved={}, delete_bad=True)

        self.assertEqual(deleted, [(3, '灯芯绒休闲裤'), (1, '纯棉布料'), (0, '棉花枕头')])
        self.assertEqual(t._daily_deleted_count, 3)
        self.assertEqual(wanted, ['灯芯绒休闲裤', '牛仔裤'])
        self.assertEqual(t._daily_reserved, {'灯芯绒休闲裤': 60, '牛仔裤': 60})

    def test_weekly_orders_diversify_primary_raw_rooms(self):
        from module.resonance.prison_plan import WeeklyOrder, choose_weekly_orders

        # Accepted plant order -> equal milestone candidates prefer animal/artificial over another plant order
        orders = [
            WeeklyOrder('灯芯绒休闲裤', 0, 120, 1200, 60, True),
            WeeklyOrder('棉花枕头', 120, 0, 1200, 60, False),
            WeeklyOrder('法兰绒', 120, 0, 1200, 60, False),
            WeeklyOrder('无纺布', 120, 0, 1200, 60, False),
        ]
        chosen = choose_weekly_orders(orders, remaining_slots=2, daily_reserve={}, leveling_only=True)
        self.assertEqual([o.name for o in chosen], ['法兰绒', '无纺布'])

        # Full-covered orders still beat partial cross-room milestones
        orders_full = [
            WeeklyOrder('灯芯绒休闲裤', 0, 120, 1200, 60, True),
            WeeklyOrder('纯棉布料', 1200, 0, 1200, 60, False),
            WeeklyOrder('法兰绒', 120, 0, 1200, 60, False),
        ]
        chosen_full = choose_weekly_orders(orders_full, remaining_slots=1, daily_reserve={}, leveling_only=True)
        self.assertEqual([o.name for o in chosen_full], ['纯棉布料'])

    def test_idle_raw_room_prestocking(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison
        from module.resonance.prison_plan import choose_idle_raw_material
        from module.resonance.prison_state import empty_prison_state

        owned = {'棉花枕头', '纯棉布料', '法兰绒', '西服', '尼龙晴雨伞'}
        mat, tgt = choose_idle_raw_material('animal', owned_recipes=owned, known_stock={}, storage=(300, 1000))
        self.assertEqual((mat, tgt), ('羊毛', 60))
        # Warehouse >=55%, power_blocked, or stock >=120 stops prestocking cleanly
        self.assertEqual(choose_idle_raw_material('animal', owned_recipes=owned, storage=(560, 1000)), (None, 0))
        self.assertEqual(choose_idle_raw_material('animal', owned_recipes=owned, power_blocked=True, storage=(300, 1000)), (None, 0))
        self.assertEqual(choose_idle_raw_material('animal', owned_recipes=owned, known_stock={'羊毛': 120}, storage=(300, 1000)), (None, 0))
        self.assertEqual(choose_idle_raw_material('animal', owned_recipes=set(), storage=(300, 1000)), (None, 0))

        # Integration in maintain_raw_workshops: plant busy on 棉花, idle animal pre-stocks 羊毛
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        t = ResonancePrison.__new__(ResonancePrison)
        t._state_name = ''
        t._prison_state = empty_prison_state()
        t._prison_state['owned_recipes'] = sorted(owned)
        t._known_stock = {'棉花': 0, '羊毛': 10}
        t._material_needs = {'棉花枕头': 60}
        t._raw_warehouse = (300, 1000)
        t._power_blocked = False
        t.config = SimpleNamespace(ResonancePrison_RawBackupStaff=False)
        t._get_prison_state = lambda: t._prison_state
        t._save_prison_state = lambda: None
        t.device = SimpleNamespace(image=blank, screenshot=lambda: None)
        t.appear = lambda btn, **kw: False
        started_mats = []
        t.raw_room = lambda cat: cat in ('plant', 'animal')
        t.select_raw_recipe = lambda m: True
        t.start_raw_batch = lambda m: (started_mats.append(m), True)[1]

        with patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='300/1000'), \
                patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='2/2'), \
                patch('module.resonance.prison.RAW_START.ocr', return_value='开始生产'), \
                patch('module.resonance.prison._read_raw_speed', return_value=(12, 1)), \
                patch('module.resonance.prison.compute_prison_delay_minutes', return_value=60):
            self.assertTrue(t.maintain_raw_workshops(staff=False))
        self.assertEqual(started_mats, ['棉花', '羊毛'])

    def test_breakout_briefing_matches_static_header(self):
        from module.resonance import assets

        popup = assets.PRISON_BREAKOUT_BRIEFING
        frame = load_image(self.fixtures / 'prison_breakout_briefing.png')
        self.assertTrue(popup.match(frame, offset=(10, 10)))
        frame[30:169, 594:1008] = 0
        frame[169:671, 272:1008] = 0
        self.assertTrue(popup.match(frame, offset=(10, 10)))
        self.assertEqual(popup.button, (608, 699, 696, 708))
        for other in (self.fixtures / 'prison_center.png', assets.PRISON_LEVEL_UP.file,
                      self.fixtures / 'prison_shots' / 'release_confirm.png'):
            self.assertFalse(popup.match(load_image(other), offset=(10, 10)))

    def test_breakout_briefing_dismissed_during_navigation(self):
        from unittest.mock import Mock
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison
        from module.resonance.prison import ResonancePrison

        popup = load_image(self.fixtures / 'prison_breakout_briefing.png')
        center = load_image(self.fixtures / 'prison_center.png')
        task = ResonancePrison.__new__(ResonancePrison)
        task.interval_timer = {}
        task.device = Mock(image=popup, has_cached_image=True)
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', center)

        self.assertIs(task.ui_get_current_page(), page_resonance_prison)
        task.device.click.assert_called_once_with(assets.PRISON_BREAKOUT_BRIEFING)

    def test_breakout_briefing_dismissed_during_prison_loop(self):
        from unittest.mock import Mock
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        popup = load_image(self.fixtures / 'prison_breakout_briefing.png')
        center = load_image(self.fixtures / 'prison_center.png')
        task = ResonancePrison.__new__(ResonancePrison)
        task.interval_timer = {}
        task.device = Mock(image=center)
        replay = iter((popup, popup, center))
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(replay))

        with patch('module.base.timer.time', return_value=100):
            frames = task.loop(timeout=4)
            self.assertIs(next(frames), center)
            self.assertIs(next(frames), center)
        task.device.click.assert_called_once_with(assets.PRISON_BREAKOUT_BRIEFING)
        self.assertEqual(task.device.screenshot.call_count, 3)

    def test_prison_daily_report_dismissed_during_navigation(self):
        from module.resonance import assets
        from module.resonance.page import page_resonance_prison
        from module.resonance.prison import ResonancePrison

        report = load_image(self.fixtures / 'prison_shots' / 'daily_report.png')
        center = load_image(self.fixtures / 'prison_center.png')
        popup = assets.PRISON_DAILY_REPORT
        self.assertTrue(popup.match(report, offset=(10, 10)))
        self.assertFalse(popup.match(center, offset=(10, 10)))
        self.assertFalse(popup.match(load_image(self.fixtures / 'prison_breakout_briefing.png'), offset=(10, 10)))

        task = ResonancePrison.__new__(ResonancePrison)
        task.interval_timer = {}
        task.device = Mock(image=report, has_cached_image=True)
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', center)

        task.ui_goto(page_resonance_prison)
        self.assertIs(task.ui_current, page_resonance_prison)
        task.device.click.assert_called_once_with(popup)

    def test_prison_midday_report_is_closed_before_reading_residents(self):
        from module.resonance import assets, prison

        report = load_image(self.fixtures / 'prison_shots' / 'daily_report_midday.png')
        center = load_image(self.fixtures / 'prison_center.png')
        hub = load_image(assets.PRISON_HUB.file)
        popup = assets.PRISON_DAILY_REPORT

        for entry in ('clear_overlay', 'wait_for_residents'):
            with self.subTest(entry=entry):
                task = prison.ResonancePrison.__new__(prison.ResonancePrison)
                task.interval_timer = {}
                task.device = Mock(image=report)
                # Replay a retained frame after the tap, followed by the cleared overview.
                frames = iter([report, report, center])
                if entry == 'clear_overlay':
                    task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
                    task._clear_prison_overlay()
                else:
                    task._clear_prison_overlay = Mock()
                    task.ui_ensure = Mock()
                    task.device.image = hub
                    task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
                    with patch.object(prison.RESIDENTS, 'ocr', wraps=prison.RESIDENTS.ocr) as ocr:
                        self.assertTrue(task.goto_prison())
                        self.assertEqual(ocr.call_count, 1)
                        self.assertIs(ocr.call_args[0][0], center)
                self.assertIs(task.device.image, center)
                task.device.click.assert_called_once_with(popup)

    def test_prison_level_up_popup_dismissed_by_handle_reward_popup(self):
        from unittest.mock import Mock
        from module.resonance import assets
        from module.resonance.resonance_ui import ResonanceUI

        frame = load_image(assets.PRISON_LEVEL_UP.file)
        self.assertTrue(assets.PRISON_LEVEL_UP.match(frame, offset=(10, 10), similarity=0.78))
        for other in (assets.PRISON_WEEKLY.file, assets.PRISON_DAILY.file, assets.PRISON_RAW.file):
            self.assertFalse(assets.PRISON_LEVEL_UP.match(load_image(other), offset=(10, 10), similarity=0.78))

        live_shot = Path('screenshots/resonance/prison_level_up_20261205.png')
        if live_shot.exists():
            frame = load_image(live_shot)
            self.assertTrue(assets.PRISON_LEVEL_UP.match(frame, offset=(10, 10), similarity=0.78))

        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock(image=frame)
        ui.interval_timer = {}
        ui.appear_then_click = Mock(side_effect=lambda btn, **kwargs: btn is assets.PRISON_LEVEL_UP)
        ui.appear = Mock(return_value=False)
        self.assertTrue(ui.handle_reward_popup())
        ui.appear_then_click.assert_any_call(assets.PRISON_LEVEL_UP, offset=(10, 10), similarity=0.78, interval=2)
        self.assertEqual(assets.PRISON_LEVEL_UP.button, (565, 666, 713, 703))

        ui_add = ResonanceUI.__new__(ResonanceUI)
        ui_add.device = Mock(image=frame)
        ui_add.interval_timer = {}
        ui_add.handle_network_reconnect = Mock(return_value=False)
        ui_add.handle_update_popup = Mock(return_value=False)
        ui_add.handle_silver_branch_modal = Mock(return_value=False)
        ui_add.appear_then_click = Mock(side_effect=lambda btn, **kwargs: btn is assets.PRISON_LEVEL_UP)
        ui_add.appear = Mock(return_value=False)
        self.assertTrue(ui_add.ui_additional())
        ui_add.appear_then_click.assert_any_call(assets.PRISON_LEVEL_UP, offset=(10, 10), similarity=0.78, interval=2)

    def test_raw_workers_two_digit_tab_and_cost_crosscheck(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison, _read_raw_workers

        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='1/11'), \
                patch('module.resonance.prison.RAW_WORKERS_TAB.ocr', return_value='工作名单11/11'):
            self.assertEqual(_read_raw_workers(blank), (11, 11))

        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='1/11'), \
                patch('module.resonance.prison.RAW_WORKERS_TAB.ocr', return_value='工作名单1/11'):
            self.assertEqual(_read_raw_workers(blank), (1, 11))

        task = ResonancePrison.__new__(ResonancePrison)
        task.config = SimpleNamespace(ResonancePrison_RawDeposit='none')
        task.device = SimpleNamespace(image=blank, click=lambda btn: None)
        task.appear = lambda btn, **kw: btn is assets.PRISON_RAW
        task.loop = lambda **kw: range(4)
        task._planned_raw = 0
        task._planned_procure_raw = 0
        task._raw_workers_max = 11
        task._live_raw_unit_power = {}
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='1/11'), \
                patch('module.resonance.prison.RAW_WORKERS_TAB.ocr', return_value='工作名单1/11'), \
                patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='507/1350'), \
                patch('module.resonance.prison.POWER.ocr', return_value='29250/30600'), \
                patch('module.resonance.prison.RAW_POWER_COST.ocr', return_value='1100'), \
                patch('module.resonance.prison.RAW_DEPOSIT.ocr', return_value='1203950'), \
                patch('module.resonance.prison.RAW_CYCLE_COST.ocr', return_value='4125'), \
                patch('module.resonance.prison.RAW_YIELD.ocr', return_value='291'), \
                patch('module.resonance.prison.RAW_START.ocr', side_effect=['开始生产', '生产中']):
            self.assertTrue(task.start_raw_batch('棉花'))
        self.assertEqual(task._last_raw_speed, (11, 1))
        self.assertEqual(task._live_raw_unit_power.get('棉花'), 100)

    def test_raw_worker_slash_drop_and_recipe_label_ocr_drift(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import (
            ResonancePrison, _match_raw_material_label, _read_raw_workers, _read_selected_raw_material,
        )
        from module.resonance.prison_state import empty_prison_state

        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        with patch('module.resonance.prison.RAW_WORKERS.ocr', return_value='11'), \
                patch('module.resonance.prison.RAW_WORKERS_2X.ocr', return_value=['111']), \
                patch('module.resonance.prison.RAW_WORKERS_TAB.ocr', return_value='工作名单 11/11'):
            self.assertEqual(_read_raw_workers(blank), (11, 11))

        self.assertEqual(_match_raw_material_label('绣绒制造法', ('绣线',)), '绣线')
        self.assertEqual(_match_raw_material_label('绣绒制造法', ('缝纫工具包', '绣线')), '绣线')
        self.assertIsNone(_match_raw_material_label('羊绒取制法', ('羊毛',)))
        self.assertIsNone(_match_raw_material_label('羊X取制法', ('羊毛', '羊绒')))

        highlighted = blank.copy()
        highlighted[120:130, 576:718] = (220, 180, 30)
        with patch('module.resonance.prison.PRISON_FIELD.ocr', return_value=['绣绒制造法']):
            self.assertEqual(_read_selected_raw_material(highlighted, ('绣线',)), '绣线')

        running = blank.copy()
        running[652:694, 52:255] = (200, 80, 80)
        running[652:694, 270:482] = (220, 160, 20)
        stopped = blank.copy()
        task = ResonancePrison.__new__(ResonancePrison)
        task._state_name = ''
        task._prison_state = empty_prison_state()
        task._material_needs = {'绣线': 40}
        task._known_stock = {'绣线': 0, '缝纫工具包': 31}
        task._recipe_ratios = {}
        task._planned_raw = 0
        task._power_blocked = False
        task._claimed_raw_during_maintain = False
        task.config = SimpleNamespace(ResonancePrison_RawBackupStaff=False)
        task.device = SimpleNamespace(image=running, click=lambda *a: None)
        task.raw_room = lambda cat: cat == 'sewing'
        task.appear = lambda btn, **kw: btn is assets.PRISON_RAW
        task.stop_raw_workshop = lambda *a, **kw: (setattr(task.device, 'image', stopped), True)[1]
        task.select_raw_recipe = Mock(return_value=True)
        started_mats = []
        task.start_raw_batch = lambda mat: (
            started_mats.append(mat),
            setattr(task, '_last_raw_speed', (11, 2)),
            setattr(task, '_last_raw_amount', 100),
            True,
        )[-1]
        with patch('module.resonance.prison.RAW_WORKERS.ocr', side_effect=['11/11', '11']), \
                patch('module.resonance.prison.RAW_WORKERS_2X.ocr', return_value=['11']), \
                patch('module.resonance.prison.RAW_WORKERS_TAB.ocr', return_value='11'), \
                patch('module.resonance.prison.RAW_WAREHOUSE.ocr', return_value='518/1350'), \
                patch('module.resonance.prison._read_selected_raw_material', return_value='缝纫工具包'), \
                patch('module.resonance.prison._read_raw_speed', return_value=(11, 2)), \
                patch('module.resonance.prison.read_raw_amount', return_value='0'), \
                patch('module.resonance.prison._read_raw_yield', return_value=0), \
                patch('module.resonance.prison.RAW_START.ocr', return_value='开始生产'):
            self.assertTrue(task.maintain_raw_workshops(staff=False))
        task.select_raw_recipe.assert_called_once_with('绣线')
        self.assertEqual(started_mats, ['绣线'])

    def test_item_detail_modal_handled_by_ui_additional_and_procure(self):
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison
        from module.resonance.resonance_ui import ResonanceUI

        modal_only = load_image(assets.ITEM_DETAIL_MODAL.file)
        ui_no_bar = ResonanceUI.__new__(ResonanceUI)
        ui_no_bar.device = Mock(image=modal_only)
        ui_no_bar.interval_timer = {}
        self.assertFalse(ui_no_bar.handle_item_detail_modal())
        ui_no_bar.device.click.assert_not_called()

        with_bar = modal_only.copy()
        with_bar[168:171, 100:1180] = (53, 101, 199)
        ui = ResonanceUI.__new__(ResonanceUI)
        ui.device = Mock(image=with_bar)
        ui.interval_timer = {}
        self.assertTrue(ui.handle_item_detail_modal())
        ui.device.click.assert_called_once_with(assets.ITEM_DETAIL_MODAL)
        self.assertEqual(assets.ITEM_DETAIL_MODAL.button, (560, 620, 720, 680))

        # procure_materials dismisses ITEM_DETAIL_MODAL if triggered during swipe
        p = ResonancePrison.__new__(ResonancePrison)
        swipes = []
        p.device = SimpleNamespace(
            image=with_bar.copy(),
            stuck_record_add=lambda _: None,
            stuck_record_clear=lambda: None,
            swipe=lambda *a, **kw: swipes.append(a),
            click=Mock(),
        )
        p._material_needs = {}
        p._prison_state = {'procurement_pending': []}
        p._get_prison_state = lambda: p._prison_state
        p._save_prison_state = lambda: None
        p.ui_ensure = lambda *a, **kw: True
        p.wait_until_still = lambda *a, **kw: True
        p.interval_timer = {}
        p.loop = lambda **kw: [0]
        p.procurement_cards = lambda *a, **kw: []
        procure_screen = load_image(assets.PRISON_PROCURE.file)
        p.appear = lambda btn, **kw: btn is assets.PRISON_PROCURE or (btn is assets.ITEM_DETAIL_MODAL and swipes)
        with patch('module.resonance.prison.PROCURE_CAPACITY.ocr', return_value='324/1600'):
            p.procure_materials({}, spend=False)
        self.assertEqual(swipes, [((1170, 475), (870, 475))])
        p.device.click.assert_called_once_with(assets.ITEM_DETAIL_MODAL)
        _ = procure_screen

    def test_raw_room_fade_in_and_recipe_highlight_verification(self):
        import numpy as np
        from module.resonance import assets, prison

        # 1. raw_room() waits for left action bar fade-in instead of returning on first PRISON_RAW frame
        label = assets.TEMPLATE_PRISON_RAW_SEWING.image
        h, w = label.shape[:2]
        center = np.zeros((720, 1280, 3), dtype=np.uint8)
        center[570:570 + h, 331:331 + w] = label
        fading = np.zeros((720, 1280, 3), dtype=np.uint8)
        running = np.zeros((720, 1280, 3), dtype=np.uint8)
        running[652:694, 52:255] = (220, 100, 100)
        running[652:694, 270:482] = (235, 170, 10)

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = Mock(image=center)
        task.ui_ensure = Mock()
        wait_frames = [fading, running]

        def fake_loop(**kw):
            if kw.get('timeout') == 9:
                task.device.image = fading
                yield fading
            else:
                for frm in wait_frames:
                    task.device.image = frm
                    yield frm

        task.loop = fake_loop
        task.appear = lambda btn, **kw: (
            btn is assets.PRISON_CENTER if task.device.image is center else btn is assets.PRISON_RAW
        )
        with patch('module.resonance.prison.RAW_START.ocr', return_value=''):
            self.assertTrue(task.raw_room('sewing'))
        self.assertIs(task.device.image, running)

        # 2. select_raw_recipe() confirms via slot gold border without failing on click-flash OCR distortion
        unselected = np.zeros((720, 1280, 3), dtype=np.uint8)
        selected = unselected.copy()
        selected[120:130, 576 + 152:576 + 152 + 142] = (220, 180, 30)

        t_sel = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t_sel.device = Mock(image=unselected)
        t_sel.appear = lambda btn, **kw: btn is assets.PRISON_RAW
        t_sel.wait_until_still = Mock()

        def sel_loop(**kw):
            t_sel.device.image = selected
            yield selected

        t_sel.loop = sel_loop
        with patch('module.resonance.prison.PRISON_FIELD.ocr',
                   side_effect=[['羽绒取制法', '羊毛取制法', '鹅绒取制法', '蚕丝取制法'], ['羊75%']]):
            self.assertTrue(t_sel.select_raw_recipe('羊毛'))
        t_sel.device.click.assert_called_once()
        # Already-selected slot returns True without extra click
        t_sel.device.click.reset_mock()
        with patch('module.resonance.prison.PRISON_FIELD.ocr',
                   return_value=['羽绒取制法', '羊毛取制法', '鹅绒取制法', '蚕丝取制法']):
            self.assertTrue(t_sel.select_raw_recipe('羊毛'))
        t_sel.device.click.assert_not_called()

    def test_editor_dark_helmet_detection_and_op_back_retry(self):
        import numpy as np
        from module.resonance import assets, prison

        # Dark-helmet occupied card: low head contrast (<38), colored uniform torso (sat>=8)
        dark_prisoner = np.full((116, 193, 3), 42, dtype=np.uint8)
        dark_prisoner[65:114, 15:85] = (45, 78, 148)
        self.assertFalse(prison._is_empty_workshop_card(dark_prisoner))

        # Monochrome grey silhouette empty card -> True
        mono_empty = np.full((116, 193, 3), 50, dtype=np.uint8)
        mono_empty[20:80, 22:76] = 65
        self.assertTrue(prison._is_empty_workshop_card(mono_empty))

        # Live production screenshot if present: all 14 prisoners False, all 4 empty seats True
        live_prod = Path('screenshots/resonance/workshop_production_20261220.png')
        if live_prod.is_file():
            img = load_image(str(live_prod))
            empty_cells = []
            for r in range(3):
                for c in range(6):
                    x, y = 41 + 200 * c, 98 + 120 * r
                    if prison._is_empty_workshop_card(img[y:y + 116, x:x + 193]):
                        empty_cells.append((r, c))
            self.assertEqual(empty_cells, [(1, 4), (2, 0), (2, 1), (2, 5)])

        # staff_and_arrange_workshop uses offset=(20, 20) for OP_BACK and retries inside loop
        task = self._staffing_task()
        task.read_workshop_grid = Mock(return_value=({(r, c): {'trait': '热情', 'busy': False}
                                                     for r in range(3) for c in range(6)}, ''))
        op_back_calls = []

        def fake_atc(btn, **kw):
            if btn is assets.OP_BACK:
                op_back_calls.append(kw.get('offset'))
                return len(op_back_calls) >= 2
            return True

        task.appear_then_click = fake_atc
        task.ui_page_appear = lambda page, **kw: page is prison.page_resonance_prison_workshop and len(op_back_calls) >= 2
        task.loop = lambda **kw: [0, 1, 2]
        self.assertTrue(task.staff_and_arrange_workshop())
        self.assertEqual(op_back_calls, [(20, 20), (20, 20)])

    def test_start_batch_prunes_shared_zero_raw_skips_trim_and_extends_search(self):
        import numpy as np
        from module.resonance import prison
        from module.resonance.page import page_resonance_prison_production

        # 1. Zero 绣线 on 棉花枕头 propagates to all 绣线 recipes and avoids trimming workers first
        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task._material_needs = {}
        task._abundant_materials = set()
        task._unbuildable_recipes = set()
        task._recipe_targets = {'棉花枕头': 30, '法兰绒靠垫': 30, '无纺布': 20}
        task._known_stock = {}
        task._power_blocked = False
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8),
                                      click=lambda btn: None, screenshot=lambda: None,
                                      stuck_record_add=lambda *_: None)
        task.open_first_workshop = lambda index=0: True
        task.handle_workshop_medical = lambda: False
        task.workshop_collection_button = lambda: None
        task.loop = lambda **kw: [0]
        task.ui_page_appear = lambda page, **kw: page is page_resonance_prison_production
        task.appear = lambda btn, **kw: True
        task.appear_then_click = lambda btn, **kw: True
        task.wait_until_appear = lambda *a, **kw: True
        task._select_duration_tier = lambda tier: True
        workers = [prison.prison_button(f'W{i}', (1, 1, 2, 2)) for i in range(18)]
        sel_cnt = [18]
        trims = []
        task.choose_idle_workers = lambda limit=None: list(workers)
        task._selected_workers = lambda image: (sel_cnt[0], 18)

        def record_trim(sel, target):
            trims.append((task._active_batch_recipe, target))
            del sel[target:]
            sel_cnt[0] = target
            return True

        task._trim_selected_workers = record_trim
        picked_seq = []

        def fake_select(pref):
            if not pref:
                return None
            picked_seq.append(pref[0])
            return pref[0]

        task.select_recipe = fake_select
        task.verify_batch = lambda: picked_seq[-1] == '无纺布'
        task.batch_materials = lambda: [(77, 54), (122, 54), (0, 54)] if picked_seq[-1] == '棉花枕头' else [(60, 20)]
        task._mark_workshop_started = lambda *a, **kw: None
        with patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='500/1600'), \
                patch('module.resonance.prison.OUTPUT.ocr', side_effect=lambda *a: str(sel_cnt[0] * 4)), \
                patch('module.resonance.prison.BATCH_POWER.ocr', return_value='900'), \
                patch('module.resonance.prison._read_power', return_value=(20000, 43600)):
            ok = task.start_batch(('棉花枕头', '法兰绒靠垫', '法兰绒睡衣', '纯棉T恤', '无纺布'), staff=False)
        self.assertTrue(ok)
        self.assertEqual(picked_seq, ['棉花枕头', '无纺布'])
        self.assertIn('纯棉T恤', task._unbuildable_recipes)
        self.assertIn('法兰绒睡衣', task._unbuildable_recipes)
        # Never trimmed workers on zero-material 棉花枕头; trimmed only on buildable 无纺布
        self.assertEqual([r for r, _ in trims], ['无纺布'])

        # 2. Empty choose_idle_workers removes workshop from _idle_workshops
        t_empty = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t_empty._idle_workshops = {1}
        t_empty.open_first_workshop = lambda index=0: True
        t_empty.handle_workshop_medical = lambda: False
        t_empty.workshop_collection_button = lambda: None
        t_empty.loop = lambda **kw: [0]
        t_empty.ui_page_appear = lambda page, **kw: page is page_resonance_prison_production
        t_empty._selected_workers = lambda image: (0, 18)
        t_empty.choose_idle_workers = lambda limit=None: []
        t_empty.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        self.assertFalse(t_empty.start_batch(('无纺布',), staff=False, index=1))
        self.assertNotIn(1, t_empty._idle_workshops)

    def test_weekly_staging_targets_and_no_6m_thrashing_on_raw_shortage(self):
        import tempfile
        import numpy as np
        from module.resonance import prison
        from module.resonance.prison_plan import WeeklyOrder, plan_weekly_staging_targets
        from module.resonance.prison_state import empty_prison_state

        orders = [
            WeeklyOrder('真丝睡衣', 0, 0, 1200, 60, False),
            WeeklyOrder('蕾丝连衣裙', 10, 0, 1200, 60, False),
            WeeklyOrder('蕾丝花边', 15, 0, 1200, 60, False),
            WeeklyOrder('法兰绒睡衣', 17, 0, 1200, 60, False),
            WeeklyOrder('冲锋衣', 21, 0, 1200, 60, False),
        ]
        owned = {'蕾丝连衣裙', '蕾丝花边', '法兰绒睡衣', '冲锋衣'}
        staging = plan_weekly_staging_targets(orders, remaining_slots=3, owned_recipes=owned)
        self.assertEqual(staging, {'蕾丝连衣裙': 50, '法兰绒睡衣': 43, '冲锋衣': 39})
        self.assertEqual(plan_weekly_staging_targets(orders, remaining_slots=0, owned_recipes=owned), {})

        # handle_weekly_orders with 0/3 populates staging _weekly_deficits without altering reserved
        t_wk = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t_wk._state_name = ''
        t_wk._prison_state = empty_prison_state()
        t_wk._prison_state['owned_recipes'] = sorted(owned)
        t_wk.ui_ensure = lambda *a, **kw: None
        t_wk.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        t_wk.weekly_row = lambda idx: orders[idx]
        with patch('module.resonance.prison.WEEKLY_SLOTS.ocr', return_value='0/3'):
            reserved = t_wk.handle_weekly_orders(graduate=False, spend=False)
        self.assertEqual(reserved, {})
        self.assertEqual(t_wk._weekly_deficits, {'蕾丝连衣裙': 50, '法兰绒睡衣': 43, '冲锋衣': 39})

        # run() with OrderOnlyProduction=False stalled on raw shortage must NOT thrash every 6 minutes
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / 'prison_no_thrash.json'
            with patch('module.resonance.prison_state.prison_state_path', return_value=state_file), \
                    patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                    patch('module.resonance.caravan.load_trade_state', return_value={}), \
                    patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                    patch('module.resonance.prison.LEVEL.ocr', return_value='37'), \
                    patch('module.resonance.prison.RESIDENTS.ocr', return_value='180/180'):
                delays = []
                r = prison.ResonancePrison.__new__(prison.ResonancePrison)
                r.config = SimpleNamespace(
                    config_name='ut_no_thrash',
                    ResonancePrison_WeeklyOrder=False, ResonancePrison_DailyOrder=True,
                    ResonancePrison_DeleteBadDailyOrder=True, ResonancePrison_OrderFilter='',
                    ResonancePrison_OrderOnlyProduction=False, ResonancePrison_Procure=False,
                    ResonancePrison_StartRaw=False, ResonancePrison_AutoStaff=False,
                    ResonancePrison_Admit=False, ResonancePrison_Graduate=False,
                    ResonancePrison_TransferStorage=False, ResonancePrison_TransportPrisoners=False,
                    ResonancePrison_TransportSell='none', ResonancePrison_TransportOverflowSell=False,
                    task_delay=lambda **kw: delays.append(kw),
                )
                r.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
                r._clear_prison_overlay = lambda: None
                r.get_current_city = lambda: '岚心城'
                r.goto_prison = lambda: True
                r.collect_ready_raw = lambda: None
                r.procure_materials = lambda *a, **kw: False
                r.collect_workshop_products = lambda idx: idx == 0
                r.open_transfer_center = lambda: False

                def fake_daily(*a, **kw):
                    r._daily_deleted_count = 1
                    r._daily_deficits = {'蕾丝连衣裙': 60}
                    return ['蕾丝连衣裙']

                def fake_sb(pref, **kw):
                    r._has_idle_workshop = True
                    r._idle_workshops.add(0)
                    r._unbuildable_recipes.add('蕾丝连衣裙')
                    return False

                r.deliver_daily_orders = fake_daily
                r.start_batch = fake_sb
                r.ui_goto_main = lambda: None
                r.run()
                self.assertEqual(delays, [{'server_update': True}])

    def test_choose_idle_workers_handles_leaked_timers_and_busy_dimming(self):
        import numpy as np
        from module.resonance import assets, prison

        # 1. Synthetic image with 3 occupied cards:
        #    (0,0): normal idle (--:--:-- matched)
        #    (0,1): leaked-timer idle (TEMPLATE_PRISON_IDLE < 0.91, bright badge=112, bright wall=64)
        #    (0,2): genuinely busy (TEMPLATE_PRISON_IDLE < 0.91, dimmed badge=70, dimmed wall=38)
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        # (0,1) leaked-timer idle card
        x1, y1 = 41 + 200 * 1, 98
        image[y1 + 10:y1 + 35, x1 + 110:x1 + 185] = 64
        image[y1 + 88:y1 + 115, x1 + 102:x1 + 191] = 112
        # (0,2) genuinely busy dimmed card
        x2, y2 = 41 + 200 * 2, 98
        image[y2 + 10:y2 + 35, x2 + 110:x2 + 185] = 38
        image[y2 + 88:y2 + 115, x2 + 102:x2 + 191] = 70

        self.assertFalse(prison._is_busy_production_card(image[y1:y1 + 116, x1:x1 + 193]))
        self.assertTrue(prison._is_busy_production_card(image[y2:y2 + 116, x2:x2 + 193]))

        clicked = []
        state = {'selected': 0}
        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = SimpleNamespace(
            image=image,
            click=lambda btn: (clicked.append(btn.name), state.__setitem__('selected', state['selected'] + 1)),
            screenshot=lambda: None,
        )
        task.appear = lambda btn, **kw: btn is assets.PRISON_PRODUCTION
        task.loop = lambda **kw: range(1)
        task._selected_workers = lambda img: (state['selected'], 18)

        empty_idx = {'n': 0}

        def fake_empty(region):
            i = empty_idx['n']
            empty_idx['n'] += 1
            return (0.15 if i < 3 else 0.95, None)

        idle_idx = {'n': 0}

        def fake_idle(badge):
            i = idle_idx['n']
            idle_idx['n'] += 1
            return (0.98 if i == 0 else 0.66, None)

        with patch.object(assets.TEMPLATE_PRISON_MACHINE_EMPTY, 'match_result', side_effect=fake_empty), \
                patch.object(assets.TEMPLATE_PRISON_IDLE, 'match_result', side_effect=fake_idle):
            picked = task.choose_idle_workers()
        self.assertEqual([b.name for b in picked], ['PRISON_IDLE_WORKER_0_0', 'PRISON_IDLE_WORKER_0_1'])
        self.assertEqual(clicked, ['PRISON_IDLE_WORKER_0_0', 'PRISON_IDLE_WORKER_0_1'])

        # 2. Delayed red alert after workshop switch is re-checked after the 1.5s collection settle loop
        med_calls = []
        t_col = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t_col.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), screenshot=lambda: None)
        t_col.open_first_workshop = lambda index=0: True
        t_col.handle_workshop_medical = lambda: (med_calls.append(1), False)[1]
        t_col.workshop_collection_button = lambda: None
        t_col._workshop_action_labels = lambda: ['', '车间编辑', '生产']
        t_col._mark_workshop_idle = lambda idx: None
        t_col.loop = lambda **kw: [0]
        self.assertTrue(t_col.collect_workshop_products(1))
        self.assertEqual(len(med_calls), 2)

        # 3. Single-char OCR '小' maps to '胆小'
        self.assertEqual(prison.parse_trait('小'), '胆小')

    def test_select_recipe_does_not_overwrite_fabric_with_garment_substring(self):
        import numpy as np
        from module.resonance import assets, prison

        # Repro 2026-12-23: when '花呢上衣' is removed from preferred, scanning
        # card '花呢上衣剪裁法' after '花呢织造法' must NOT overwrite recipes['花呢']!
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        for col in (2, 3):
            x, y = 24 + 179 * col, 189 + 173 * 2
            image[y + 4:y + 17, x + 6:x + 75] = 200
        clicked = []
        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = SimpleNamespace(
            image=image,
            click=lambda btn: clicked.append(btn.button),
            screenshot=lambda: None,
        )
        task._prison_state = None
        task.appear = lambda btn, **kw: btn in (assets.PRISON_FOLD, assets.PRISON_EXPAND)
        task.interval_clear = lambda *a, **kw: None
        task.loop = lambda **kw: [0]

        with patch.object(assets.TEMPLATE_PRISON_RECIPE_LOCK, 'match_result', return_value=(0.1, None)), \
                patch.object(prison.RECIPE_LABELS, 'ocr', return_value=['花呢织造法', '花呢上衣剪裁法']):
            chosen = task.select_recipe(('花呢', '法兰绒'))

        self.assertEqual(chosen, '花呢')
        # Col 2 (花呢织造法): x = 24 + 179*2 = 382 -> click box x1 = 418 (NOT col 3 x1 = 597!)
        self.assertEqual(clicked, [(382 + 36, 535 + 34, 382 + 114, 535 + 108)])

    def test_batch3_trait_priority_rate_percent_edit_guard_and_raw_budget(self):
        import numpy as np
        from module.resonance import prison
        from module.resonance.prison_plan import choose_idle_raw_material

        # B5: Bad traits (especially 懒惰) must beat leading good-trait OCR misreads.
        self.assertEqual(prison.parse_trait('幽惰'), '懒惰')
        self.assertEqual(prison.parse_trait('消惰'), '懒惰')
        self.assertEqual(prison.parse_trait('热逆'), '叛逆')
        self.assertEqual(prison.parse_trait('消热'), '消极')
        self.assertEqual(prison.parse_trait('热情'), '热情')
        self.assertEqual(prison.parse_trait('幽默'), '幽默')
        self.assertEqual(prison.parse_trait('小'), '胆小')

        # B5: CARD_RATE '%' misread as trailing '0' (50 -> 5, 70 -> 7), while real '7%' stays 7.
        self.assertEqual(prison.parse_card_rate('50'), 5)
        self.assertEqual(prison.parse_card_rate('70'), 7)
        self.assertEqual(prison.parse_card_rate('7%'), 7)
        self.assertEqual(prison.parse_card_rate('10%'), 10)
        self.assertEqual(prison.parse_card_rate('12'), 12)

        # B6: workshop_edit_button blocks truncated '全部加' (from '全部加速').
        t_edit = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t_edit.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        t_edit.appear = lambda btn, **kw: False
        with patch.object(prison.WORKSHOP_ACTIONS, 'ocr', return_value=['', '车间编', '生产', '全部加']):
            self.assertIsNone(t_edit.workshop_edit_button())

        # B4: plant pre-stock still starts a small batch when storage < 50% and 亚麻 <= 15
        # even if other long-running raw workshops reserve 350 planned_raw.
        owned = {'棉花枕头', '纯棉布料', '法兰绒', '西服', '牛仔裤', '蕾丝花边'}
        mat, tgt = choose_idle_raw_material(
            'plant', owned_recipes=owned, known_stock={'亚麻': 11, '棉花': 80},
            storage=(575, 1600), planned_raw=350,
        )
        self.assertEqual(mat, '亚麻')
        self.assertGreaterEqual(tgt, 15)

        # B9: urgently needed 120-unit raw procurement (e.g. 羊毛订单 120) succeeds when stock=10.
        t_proc = prison.ResonancePrison.__new__(prison.ResonancePrison)
        p_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        p_img[546:610, 764:824] = np.arange(60, dtype=np.uint8)[None, :, None]
        t_proc.device = SimpleNamespace(image=p_img)
        t_proc._material_needs = {'羊毛': 60}
        t_proc._known_stock = {'羊毛': 10}
        t_proc._procurement_name = Mock(return_value='羊毛')
        t_proc._get_prison_state = Mock(return_value={})
        with patch.object(prison.PROCURE_AMOUNT, 'ocr', return_value=['120']), \
                patch.object(prison.PROCURE_COUNT, 'ocr', return_value=['60/100']):
            self.assertTrue(t_proc.procurement_fits(892, (575, 1600), {}))
            # Non-needed value procurement still respects the 120 ceiling.
            t_proc._material_needs = {}
            self.assertFalse(t_proc.procurement_fits(892, (575, 1600), {}))

    def test_batch3_raw_reserve_excludes_working_fingerprints_and_switches_back(self):
        import numpy as np
        from module.resonance import assets, prison

        # B1: fill_team_picker excludes fingerprints picked for working list so reserve never poaches them.
        t = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t.device = SimpleNamespace(image=np.full((720, 1280, 3), 200, dtype=np.uint8))
        clicked = []
        t.device.click = lambda btn: clicked.append(btn.button)
        t.loop = lambda **kw: [0, 1]
        t.appear = lambda btn, **kw: btn is assets.PRISON_TEAM_CONFIRM
        t.appear_then_click = lambda btn, **kw: True
        picked_seq = iter(['2/7', '3/7'])
        entries = [
            {'trait': '消极', 'role': '', 'role_match': False, 'days': 5, 'hp': 91, 'area': (10, 10, 20, 20)},
            {'trait': '叛逆', 'role': '', 'role_match': False, 'days': 92, 'hp': 62, 'area': (30, 10, 40, 20)},
            {'trait': '暴戾', 'role': '', 'role_match': False, 'days': 18, 'hp': 72, 'area': (50, 10, 60, 20)},
        ]
        idx = {'i': 0}

        def fake_read(*a, **kw):
            if idx['i'] < len(entries):
                e = entries[idx['i']]
                idx['i'] += 1
                return e
            return None

        with patch('module.resonance.prison.find_picker_rows', return_value=[85]), \
                patch.object(t, '_read_picker_card', side_effect=fake_read), \
                patch('module.resonance.prison.PICKED_TEAM.ocr', side_effect=lambda *a, **kw: next(picked_seq, '3/7')):
            t.fill_team_picker(
                3, raw=True, capacity=7,
                exclude_fingerprints={('消极', 5, 91), ('叛逆', 92, 62)},
            )
        self.assertEqual(clicked, [(50, 10, 60, 20)])

        # B1: _fill_raw_tab switches back from reserve tab even when inverted PRISON_RAW_TEAM_TAB template misses.
        main_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        main_img[278:316, 540:880] = 240
        backup_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        backup_img[278:316, 885:1225] = 240
        t2 = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t2.device = SimpleNamespace(image=backup_img)
        raw_clicks = []

        def fake_raw_click(btn):
            raw_clicks.append(btn.name)
            if btn is assets.PRISON_RAW_TEAM_TAB:
                t2.device.image = main_img

        t2.device.click = fake_raw_click
        t2.loop = lambda **kw: [0, 1]
        t2.appear = lambda btn, **kw: btn is assets.PRISON_RAW
        t2.appear_then_click = lambda btn, **kw: False
        t2._fill_raw_tab(7, is_backup=True)
        self.assertIn('PRISON_RAW_TEAM_TAB', raw_clicks)
        self.assertFalse(t2._raw_backup_tab_selected(t2.device.image))

    def test_batch3_start_batch_uses_fallback_recipes_and_filters_zero_targets(self):
        import numpy as np
        from module.resonance import assets, prison

        # B8: all preferred recipes having target_out == 0 skip opening the workshop cleanly.
        t_zero = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t_zero._recipe_targets = {'花呢': 0}
        t_zero._graduate_mode = False
        t_zero._idle_workshops = set()
        t_zero.open_first_workshop = Mock(return_value=True)
        self.assertFalse(t_zero.start_batch(['花呢'], staff=False, index=2))
        t_zero.open_first_workshop.assert_not_called()
        self.assertIn(2, t_zero._idle_workshops)

        # B8: _observe_batch_stock guards against dropped leading digit (106 -> 06).
        t_obs = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t_obs._known_stock = {'棉花': 106}
        t_obs._get_prison_state = Mock(return_value={})
        t_obs._save_prison_state = Mock()
        t_obs._observe_batch_stock('纯棉布料', [(6, 22)])
        self.assertEqual(t_obs._known_stock['棉花'], 106)

        # B3: when select_recipe returns None on narrowed active_preferred, fallback_recipes is tried.
        t_fb = prison.ResonancePrison.__new__(prison.ResonancePrison)
        t_fb.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        t_fb.config = SimpleNamespace(ResonancePrison_BatchDuration='short')
        t_fb._graduate_mode = False
        t_fb._recipe_targets = None
        t_fb._known_stock = {}
        t_fb._material_needs = {}
        t_fb._abundant_materials = set()
        t_fb._unbuildable_recipes = set()
        t_fb._idle_workshops = set()
        t_fb._planned_product = 0
        t_fb._raw_power_reserve = 0
        t_fb._get_prison_state = Mock(return_value={})
        t_fb.open_first_workshop = Mock(return_value=True)
        t_fb.handle_workshop_medical = Mock()
        t_fb.workshop_collection_button = Mock(return_value=None)
        t_fb._consume_prison_breakout = Mock()
        t_fb.ui_page_appear = lambda page, **kw: page is prison.page_resonance_prison_production
        t_fb.loop = lambda **kw: [0]
        t_fb.appear = lambda btn, **kw: btn is assets.PRISON_PRODUCTION
        t_fb.appear_then_click = Mock(return_value=True)
        t_fb.wait_until_appear = Mock(return_value=True)
        t_fb._selected_workers = Mock(return_value=(18, 18))
        t_fb.choose_idle_workers = Mock(return_value=[Mock() for _ in range(18)])
        t_fb._select_duration_tier = Mock(return_value=True)
        t_fb._trim_selected_workers = Mock(return_value=True)
        t_fb._mark_workshop_started = Mock()
        t_fb._observe_batch_stock = Mock(return_value=None)
        select_calls = []

        def fake_select(pref):
            select_calls.append(tuple(pref))
            if pref == ('花呢',):
                return None
            return '法兰绒'

        t_fb._select_batch_recipe = fake_select
        verify_seq = iter([False, True, True, True, True])
        t_fb.verify_batch = Mock(side_effect=lambda *a, **kw: next(verify_seq, True))
        t_fb.batch_materials = Mock(return_value=[(10, 54)])
        with patch.object(prison.PRODUCT_WAREHOUSE, 'ocr', return_value='100/1600'), \
                patch.object(prison.OUTPUT, 'ocr', return_value='144'), \
                patch.object(prison, '_read_power', return_value=(1000, 40000)), \
                patch.object(prison.BATCH_POWER, 'ocr', return_value='100'):
            self.assertTrue(t_fb.start_batch(['法兰绒', '花呢'], staff=False, index=0))
        self.assertEqual(select_calls, [('法兰绒', '花呢'), ('花呢',), ('法兰绒',)])
