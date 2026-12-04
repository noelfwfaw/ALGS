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
        names = iter(['牛仔布', '棉花枕头'])
        stocks = iter(['80', '20'])
        with patch('module.resonance.prison.ORDER_ROW.ocr', side_effect=lambda *a, **kw: [next(rows)]), \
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
        task_e._scan_picker_candidates = lambda **kw: ([{'trait': '贪吃', 'job': '', 'days': 5, 'role_match': True}], 2)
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
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        waits = []
        clicks = []
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), dtype=np.uint8),
            click=lambda btn: clicks.append(btn.name),
        )
        task.appear = lambda btn, **kw: btn is assets.PRISON_TRANSFER
        task.appear_then_click = lambda *a, **kw: False
        task.loop = lambda **kw: [0]
        task.wait_until_still = lambda box, **kw: waits.append(box)
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', side_effect=[[''], ['选择需要运输的囚犯'], ['32/132']]):
            self.assertFalse(task.transport_prisoners_from_city('修格里城', (32, 132), {'修格里城': (75, 475)}, True))
        self.assertIn('PRISON_TRANSFER_MODAL_CLOSE', clicks)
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
        task_m._scan_picker_candidates = lambda **kw: ([], 0)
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

    def test_profit_recipe_priority_proactive_procure_and_raw_defaults(self):
        import numpy as np
        from module.resonance import assets
        from module.resonance.prison import GRADUATE_RAW_SEED, ResonancePrison, recipe_priority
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
        self.assertNotIn('绣线', GRADUATE_RAW_SEED)
        self.assertEqual(set(GRADUATE_RAW_SEED), {'棉花', '蚕丝', '缝纫工具包', '太空棉', '芳纶纤维'})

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
        settled_frame[122:168, 180:350] = 168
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
                                   ['475/475', '341/350', '0/475', '64/500', '0/0', '0/350']]), \
                patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['', '']):
            routes, idle_fleet = task_r.read_transfer_routes()
        self.assertEqual(route_waits, [(880, 240, 1275, 480)])
        self.assertEqual(routes.get('海角城'), (341, 350))
        self.assertEqual(routes.get('岚心城'), (0, 350))
        self.assertTrue(idle_fleet)

    def test_live_transfer_goods_modal_bands_and_item_grid(self):
        from pathlib import Path
        import cv2
        from module.base.utils import load_image
        from module.resonance.prison import (
            TRANSFER_FIELD, TRANSFER_MODAL_CITY_DARK, _find_transfer_modal_city_bands, parse_transfer_city,
        )

        shot = Path(__file__).resolve().parents[1] / 'screenshots' / 'resonance' / 'prison-live' / 'transfer_goods_modal.png'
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
        routes_shot = Path(__file__).resolve().parents[1] / 'screenshots' / 'resonance' / 'prison-live' / 'transfer_main_routes.png'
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
            Path(__file__).resolve().parents[1] / 'screenshots' / 'resonance' / 'prison-live' / 'transfer_goods_confirm.png'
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

    def test_transport_prisoners_select_all_and_confirm(self):
        from pathlib import Path
        from module.base.utils import load_image
        from module.resonance import assets
        from module.resonance.prison import OFFSET, ResonancePrison

        root = Path(__file__).resolve().parents[1] / 'screenshots' / 'resonance' / 'prison-live'
        routes_img = load_image(root / 'transfer_main_routes.png')
        modal_img = load_image(root / 'transfer_prisoners_modal.png')
        confirm_img = load_image(root / 'transfer_prisoners_confirm.png')
        done_img = load_image(root / 'transfer_prisoners_dispatched.png')

        self.assertTrue(assets.PRISON_TRANSFER.match(modal_img, offset=OFFSET))
        self.assertTrue(assets.PRISON_TRANSFER.match(done_img, offset=OFFSET))
        self.assertTrue(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.match(confirm_img, offset=OFFSET))
        self.assertFalse(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.match(modal_img, offset=OFFSET))
        self.assertFalse(assets.PRISON_WEEKLY_ACCEPT_CONFIRM.match(done_img, offset=OFFSET))

        # 1) Full native flow: routes -> modal -> 一键全选 -> 确认派发 -> 确认 -> dispatched
        clicks = []
        task = ResonancePrison.__new__(ResonancePrison)
        task.interval_timer = {}

        def fake_click(btn):
            clicks.append(btn.name)
            if btn.name == 'PRISON_TRANSFER_PRISONERS':
                task.device.image = modal_img
            elif btn.name == 'PRISON_TRANSFER_PRISONERS_CONFIRM':
                task.device.image = confirm_img
            elif btn is assets.PRISON_WEEKLY_ACCEPT_CONFIRM:
                task.device.image = done_img

        task.device = SimpleNamespace(image=routes_img, click=fake_click)
        task.appear = lambda btn, **kw: btn.match(task.device.image, offset=kw.get('offset', OFFSET))
        task.appear_then_click = lambda btn, **kw: (fake_click(btn), True)[1] if task.appear(btn, **kw) else False
        task.wait_until_still = lambda *a, **kw: None
        task.loop = lambda **kw: [0, 1, 2]

        self.assertTrue(task.transport_prisoners_from_city('修格里城', (32, 132), {'修格里城': (475, 500)}, True))
        self.assertEqual(clicks, [
            'PRISON_TRANSFER_PRISONERS',
            'PRISON_TRANSFER_SELECT_ALL',
            'PRISON_TRANSFER_PRISONERS_CONFIRM',
            assets.PRISON_WEEKLY_ACCEPT_CONFIRM.name,
        ])

        # 2) Toast rejection returns False before touching 一键全选
        clicks2 = []
        task2 = ResonancePrison.__new__(ResonancePrison)
        task2.device = SimpleNamespace(image=routes_img, click=lambda btn: clicks2.append(btn.name))
        task2.appear = lambda btn, **kw: btn is assets.PRISON_TRANSFER
        task2.wait_until_still = lambda *a, **kw: None
        with patch('module.resonance.prison.TRANSFER_FIELD.ocr', return_value=['暂无可运回的囚犯']):
            self.assertFalse(task2.transport_prisoners_from_city('修格里城', (32, 132), {'修格里城': (475, 500)}, True))
        self.assertEqual(clicks2, ['PRISON_TRANSFER_PRISONERS'])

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
            self.assertEqual(t_ok._planned_raw, 467)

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
        edge_btn = Button(area={'resonance': (414, 276, 486, 296)}, color={'resonance': (0, 0, 0)},
                          button={'resonance': (414, 276, 486, 296)}, name='TEMPLATE_PRISON_RAW_ANIMAL')
        panned_btn = Button(area={'resonance': (300, 276, 372, 296)}, color={'resonance': (0, 0, 0)},
                            button={'resonance': (300, 276, 372, 296)}, name='TEMPLATE_PRISON_RAW_ANIMAL')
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
        t_retry.fill_team_picker = lambda limit, raw=False: False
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
                with patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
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
                with patch('module.resonance.prison.LEVEL.ocr', return_value='27'), \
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
        self.assertEqual(raw_power_reserve_for_needs({'绣线': 20}), 900)
        self.assertEqual(raw_power_reserve_for_needs({'绣线': 20}, active_raw_cats={'sewing'}), 0)
        self.assertEqual(raw_power_reserve_for_needs({'绣线': 20, '羊毛': 10}), 1800)
        self.assertEqual(max_feasible_workers(6, [(500, 12)], 18, 500, batch_power=600, free_power=550), 5)
        self.assertEqual(max_feasible_workers(12, [(500, 24)], 36, 500, batch_power=1200, free_power=1100), 11)

        task_vb = ResonancePrison.__new__(ResonancePrison)
        task_vb.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task_vb._batch_tier = 'short'
        task_vb._raw_power_reserve = 900
        task_vb.appear = lambda *a, **kw: True
        task_vb.batch_materials = lambda: [(500, 10)]
        with patch('module.resonance.prison._read_power', return_value=(25600, 27000)), \
                patch('module.resonance.prison.PRODUCT_WAREHOUSE.ocr', return_value='500/1300'), \
                patch('module.resonance.prison.OUTPUT.ocr', return_value='20'), \
                patch('module.resonance.prison.BATCH_POWER.ocr', return_value='600'):
            # 25600 + 600 + 900 = 27100 > 27000 -> rejected until trimmed or reserve=0
            self.assertFalse(task_vb.verify_batch())
            task_vb._raw_power_reserve = 0
            self.assertTrue(task_vb.verify_batch())
