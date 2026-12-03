import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from module.base.utils import load_image
from module.config import server


class TestResonancePrison(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        self.fixtures = Path(__file__).parent / 'fixtures' / 'resonance'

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

    def test_prison_plan_rules(self):
        from module.resonance.prison_plan import (
            WeeklyOrder, admission_need, choose_weekly_orders, expand_recipe_chain,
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
            {'棉花': 5, '绣线': 5, '亚麻': 3, '缝纫工具包': 3},
        )
        chain = expand_recipe_chain(('纯棉T恤', '牛仔裤'))
        self.assertEqual(chain[:2], ('纯棉T恤', '牛仔裤'))
        self.assertIn('纯棉布料', chain)
        self.assertIn('牛仔布', chain)

        self.assertEqual(move_for_claim((1056, 1100), 100, (125, 1100), 210, 0), 56)
        self.assertEqual(move_for_claim((1056, 1100), 100, (125, 1100), 40, 10), 30)
        self.assertEqual(move_for_claim((1056, 1100), 40, (125, 1100), 210, 0), 0)

        self.assertEqual(admission_need((0, 132), 26, 0), 132)
        self.assertEqual(admission_need((140, 160), 26, 0), 4)
        self.assertEqual(admission_need((140, 160), 26, 12), 16)

        ordered_mfg = order_prisoner_candidates([
            ('懒惰', True, 10, 'lazy'),
            ('冲动', True, 12, 'bad1'),
            ('细致', False, 8, 'good1'),
            ('贪吃', False, 10, 'bad2'),
            ('热情', True, 9, 'good2'),
        ], raw=False)
        self.assertEqual(ordered_mfg, ['good1', 'bad1', 'good2', 'bad2'])
        ordered_raw = order_prisoner_candidates([
            ('懒惰', True, 10, 'lazy'),
            ('细致', True, 8, 'good1'),
        ], raw=True)
        self.assertEqual(ordered_raw, ['good1', 'lazy'])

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
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        for modal_text, require_owned, expected in (
            ('订单一经选择无法撤销（列车长未拥有此订单的配方）', True, False),
            ('订单一经选择无法撤销（列车长未拥有此订单的配方）', False, True),
            ('订单一经选择无法撤销', True, True),
        ):
            with self.subTest(modal_text=modal_text, require_owned=require_owned):
                task = ResonancePrison.__new__(ResonancePrison)
                task.device = SimpleNamespace(image=None)
                clicked = []
                task.appear_then_click = lambda btn, **kw: (clicked.append(btn), True)[1]
                task.wait_until_appear = lambda btn, **kw: True
                task.wait_until_disappear = lambda btn, **kw: True
                task.appear = lambda btn, **kw: btn is assets.PRISON_WEEKLY_ACCEPT_CHECK
                with patch('module.resonance.prison.WEEKLY_MODAL_TEXT.ocr', return_value=modal_text):
                    self.assertEqual(task.accept_weekly(require_owned=require_owned), expected)
                if expected:
                    self.assertIn(assets.PRISON_WEEKLY_ACCEPT_CONFIRM, clicked)
                else:
                    self.assertIn(assets.PRISON_WEEKLY_ACCEPT_CANCEL, clicked)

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
        task.fill_team_picker = lambda limit, raw=False: False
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
        self.assertEqual(recipes_seen, [('纯棉T恤',), ()])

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
        self.assertEqual(procure_spends, [False])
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
        page2[85:297, 28:226] = 210
        page2[85:297, 235:433] = 210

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
        task.appear = lambda btn, offset=0: True
        task.wait_until_still = lambda *a, **kw: None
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
            config_name='ut',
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
        task.transport_prisoners_from_city = lambda city, res, routes, idle: (tx_calls.append(('prisoner', city)), False)[1]
        task.transport_graduate_goods = lambda setting, routes, idle: (tx_calls.append(('sell', setting)), True)[1]

        with patch('module.resonance.passenger_state.passenger_state', return_value={}), \
                patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.smart_state._read_json_dict', return_value={}), \
                patch('module.resonance.prison.LEVEL.ocr', return_value='60'), \
                patch('module.resonance.prison.RESIDENTS.ocr', return_value='20/132'):
            task.run()

        self.assertEqual(tx_calls, ['open', ('prisoner', '铁盟哨站'), ('sell', 'auto')])

    def test_leader_job_ocr_and_picker_same_view_helpers(self):
        import numpy as np
        from module.resonance.prison import ResonancePrison, _picker_same_view, parse_leader_job

        self.assertEqual(parse_leader_job('质主管'), '质量主管')
        self.assertEqual(parse_leader_job('包头'), '包工头')
        self.assertEqual(parse_leader_job('资源经'), '人力资源经理')
        self.assertEqual(parse_leader_job('安全主管'), '安全主管')

        img_a = np.full((720, 1280, 3), 120, dtype=np.uint8)
        img_b = img_a.copy()
        img_b[100, 100] = 121
        self.assertTrue(_picker_same_view(img_a, img_b))
        img_c = np.full((720, 1280, 3), 180, dtype=np.uint8)
        self.assertFalse(_picker_same_view(img_a, img_c))

        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(image=np.full((720, 1280, 3), 80, dtype=np.uint8))
        task.device.image[122:168, 180:350] = 168
        with patch('module.resonance.prison.TRANSFER_ROUTE_CITY.ocr', return_value=['修格里城', '每角城', '甸金乐园', '岚心城', '', '']), \
                patch('module.resonance.prison.TRANSFER_ROUTE_CAP.ocr', return_value=['475/475', '341/350', '64/500', '0/350', '', '']), \
                patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['', '']):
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
                patch('module.resonance.prison.WORKSHOP_NAV_TITLE.ocr', return_value='车间导航'):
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
