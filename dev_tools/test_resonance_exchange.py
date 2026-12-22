import unittest
from unittest.mock import Mock, call, patch

import numpy as np

from module.base.utils import load_image
from module.config import server
from module.config.config_generated import GeneratedConfig
from module.exception import TaskFailed


class TestResonanceExchange(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_exit_uses_shop_back_button(self):
        from module.resonance import assets
        from module.resonance.page import page_main, page_resonance_exchange

        self.assertIs(page_resonance_exchange.links[page_main], assets.OP_BACK)

    def test_confirmation_names_from_real_prompt_crops(self):
        from module.resonance.exchange import PROMPT, ResonanceExchange

        cases = {
            'nebula': '星云物质(4钛)',
            'survey': '勘测信标',
            'standard_upgrade': '一般武装改造凭证',
            'special_upgrade': '特殊武装改造特许',
            'arrest': '逮捕令',
            'advertisement': '广告投放券',
            'renegotiation': '再交涉请求书',
            'mint': '银枝薄荷糖',
            'quadratic': '“一元二次”',
            'cardamom': '“豆蔻姜百合”',
        }
        task = ResonanceExchange.__new__(ResonanceExchange)
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        task.device = Mock(image=frame)
        x1, y1, x2, y2 = PROMPT
        for filename, expected in cases.items():
            with self.subTest(offer=expected):
                frame[y1:y2, x1:x2] = load_image(f'dev_tools/fixtures/resonance/exchange_prompts/{filename}.png')
                self.assertEqual(task.read_offer_name(), expected)

    def test_confirmation_retains_legacy_ocr_when_onnx_is_unavailable(self):
        from module.resonance.exchange import PROMPT, ResonanceExchange
        from module.resonance.ocr import get_resonance_ocr

        task = ResonanceExchange.__new__(ResonanceExchange)
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        x1, y1, x2, y2 = PROMPT
        frame[y1:y2, x1:x2] = load_image('dev_tools/fixtures/resonance/exchange_prompts/mint.png')
        task.device = Mock(image=frame)
        with patch.object(get_resonance_ocr(), 'available', return_value=False):
            self.assertEqual(task.read_offer_name(), '银枝薄荷糖')

    def test_only_a_named_offer_can_be_confirmed(self):
        from module.resonance import assets
        from module.resonance.exchange import QUANTITY, ResonanceExchange
        from module.resonance.shop import filter_names

        controls = load_image(assets.SHOP_MAX.file) + load_image(assets.SHOP_CONFIRM.file)
        arrow = load_image(assets.EXCHANGE_MODAL_ARROW.file)
        modal = controls + arrow
        multi_material = controls.copy()
        multi_material[211:287, 734:815] = arrow[211:287, 600:681]
        defaults = GeneratedConfig.ResonanceExchange_Include
        for name, included, accepted, frame, quantities in (
            ('进货采买书', defaults, True, modal, ['1/5', '5/5']),
            ('追加注资申请书', defaults, True, modal, ['1/1']),
            ('自观测胶卷', defaults, False, modal, []),
            ('自观测胶卷', defaults + '\n自观测胶卷', True, modal, ['1/5', '5/5']),
            ('仓库扩建许可证', defaults + '\n仓库扩建许可证', True, multi_material, ['1/1']),
        ):
            with self.subTest(name=name, accepted=accepted):
                task = ResonanceExchange.__new__(ResonanceExchange)
                task.device = Mock()
                task.device.image = frame
                task.interval_timer = {}
                task.wait_until_appear = Mock(return_value=True)
                task.ui_click = Mock()
                task.finish_exchange = Mock()
                task.read_offer_name = Mock(return_value=name)
                wanted = filter_names(included)
                with patch.object(QUANTITY, 'ocr', side_effect=quantities):
                    task.exchange_offer(wanted)
                self.assertNotIn(name, wanted)
                if accepted:
                    expected_clicks = [call(assets.SHOP_MAX)] if len(quantities) > 1 else []
                    self.assertEqual(task.device.click.call_args_list, expected_clicks + [call(assets.SHOP_CONFIRM)])
                    task.finish_exchange.assert_called_once_with(name)
                else:
                    task.device.click.assert_not_called()
                    self.assertIs(task.ui_click.call_args[0][0], assets.SHOP_CANCEL)

    def test_reward_popup_is_dismissed_without_more_confirmations(self):
        from module.resonance import assets
        from module.resonance.exchange import ResonanceExchange

        task = ResonanceExchange.__new__(ResonanceExchange)
        task.device = Mock()
        task.interval_timer = {}
        frames = iter([load_image(assets.LOGIN_REWARD.file), load_image(assets.EXCHANGE_HUB.file)])

        def screenshot():
            task.device.image = next(frames)

        task.device.screenshot.side_effect = screenshot
        task.finish_exchange('进货采买书')
        task.device.click.assert_called_once_with(assets.LOGIN_REWARD)

    def test_unresolved_exchange_never_resubmits(self):
        from module.resonance.exchange import ResonanceExchange

        task = ResonanceExchange.__new__(ResonanceExchange)
        task.device = Mock()
        task.config = Mock()
        task.loop = Mock(return_value=iter(()))
        task.appear = Mock(return_value=False)
        with self.assertRaises(TaskFailed):
            task.finish_exchange('追加注资申请书')
        task.device.click.assert_not_called()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_same_offer_available_requires_same_button_and_picture(self):
        from module.resonance import assets
        from module.resonance.exchange import BUTTONS, ResonanceExchange

        task = ResonanceExchange.__new__(ResonanceExchange)
        task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task.appear = Mock(return_value=True)
        task.image_color_count = Mock(return_value=True)
        button = Mock(area=(1116, 200, 1245, 240), name='EXCHANGE_OFFER_200')
        picture = np.zeros((65, 132, 3), dtype=np.uint8)
        match = Mock(area=(0, 50, 129, 90))
        match.move.return_value = Mock(name=button.name)
        with patch.object(assets.TEMPLATE_EXCHANGE_OPEN, 'match_multi', return_value=[match]):
            task.image_crop = Mock(side_effect=[np.zeros((1, 1, 3)), picture.copy()])
            self.assertTrue(task.same_offer_available(button, picture))
            changed = np.full((65, 132, 3), 20, dtype=np.uint8)
            task.image_crop = Mock(side_effect=[np.zeros((1, 1, 3)), changed])
            self.assertFalse(task.same_offer_available(button, picture))
            task.image_crop = Mock(side_effect=[np.zeros((1, 1, 3)), picture.copy()])
            task.image_color_count.return_value = False
            self.assertFalse(task.same_offer_available(button, picture))
            task.image_color_count.return_value = True
            other = Mock(area=(0, 200, 129, 240))
            with patch.object(assets.TEMPLATE_EXCHANGE_OPEN, 'match_multi', return_value=[other]):
                self.assertFalse(task.same_offer_available(button, picture))
        self.assertEqual(BUTTONS[1], 150)

    def test_swallowed_offer_tap_retries_only_the_same_offer(self):
        from module.resonance import assets
        from module.resonance.exchange import ResonanceExchange
        from module.resonance.shop import filter_names

        task = ResonanceExchange.__new__(ResonanceExchange)
        task.device = Mock()
        task.interval_timer = {}
        task.loop = Mock(return_value=iter(()))
        task.appear = Mock(return_value=False)
        task.wait_until_appear = Mock(side_effect=[False, True])
        task.ui_page_appear = Mock(return_value=True)
        task.same_offer_available = Mock(return_value=True)
        task.ui_click = Mock()
        button = Mock(area=(1116, 200, 1245, 240), name='EXCHANGE_OFFER_200')
        picture = np.zeros((65, 132, 3), dtype=np.uint8)
        task.exchange_offer(filter_names('进货采买书'), button=button, picture=picture)
        task.same_offer_available.assert_called_once_with(button, picture)
        task.device.click.assert_called_once_with(button)
        self.assertIs(task.ui_click.call_args[0][0], assets.SHOP_CANCEL)

    def test_retry_skips_when_same_offer_is_gone(self):
        from module.resonance.exchange import ResonanceExchange
        from module.resonance.shop import filter_names

        task = ResonanceExchange.__new__(ResonanceExchange)
        task.device = Mock()
        task.wait_until_appear = Mock(return_value=False)
        task.ui_page_appear = Mock(return_value=True)
        task.same_offer_available = Mock(return_value=False)
        task.ui_click = Mock()
        button = Mock(area=(1116, 200, 1245, 240), name='EXCHANGE_OFFER_200')
        task.exchange_offer(filter_names('进货采买书'), button=button, picture=None)
        task.device.click.assert_not_called()
        task.ui_click.assert_not_called()

    def test_retry_opens_modal_and_confirms_once(self):
        from module.resonance import assets
        from module.resonance.exchange import QUANTITY, ResonanceExchange
        from module.resonance.shop import filter_names

        task = ResonanceExchange.__new__(ResonanceExchange)
        task.device = Mock()
        task.interval_timer = {}
        task.loop = Mock(return_value=iter([None]))
        task.wait_until_appear = Mock(side_effect=[False, True])
        task.ui_page_appear = Mock(return_value=True)
        task.same_offer_available = Mock(return_value=True)
        task.appear = Mock(side_effect=lambda button, **kw: button in (
            assets.EXCHANGE_MODAL_ARROW, assets.SHOP_CONFIRM))
        task.read_offer_name = Mock(return_value='追加注资申请书')
        task.finish_exchange = Mock()
        wanted = filter_names('追加注资申请书')
        button = Mock(area=(1116, 200, 1245, 240), name='EXCHANGE_OFFER_200')
        with patch.object(QUANTITY, 'ocr', return_value='1/1'):
            task.exchange_offer(wanted, button=button, picture=None)
        self.assertEqual(task.device.click.call_args_list, [call(button), call(assets.SHOP_CONFIRM)])
        task.finish_exchange.assert_called_once_with('追加注资申请书')
        self.assertNotIn('追加注资申请书', wanted)

    def test_exchange_visible_skips_unaffordable_red_cost_rows(self):
        from module.resonance.exchange import ResonanceExchange
        from module.resonance.shop import filter_names

        frame = load_image('dev_tools/fixtures/resonance/exchange_unaffordable_20261222.png')
        task = ResonanceExchange.__new__(ResonanceExchange)
        task.device = Mock(image=frame)
        task.interval_timer = {}
        task.exchange_offer = Mock()
        wanted = filter_names('进货采买书')

        task.exchange_visible(wanted)

        clicked = [click[0][0].name for click in task.device.click.call_args_list]
        self.assertEqual(clicked, ['EXCHANGE_OFFER_214', 'EXCHANGE_OFFER_345', 'EXCHANGE_OFFER_476'])
        self.assertFalse(task.offer_affordable(606))
        self.assertTrue(task.offer_affordable(214))

    def test_same_offer_available_rejects_unaffordable_row(self):
        from module.resonance.exchange import ResonanceExchange

        frame = load_image('dev_tools/fixtures/resonance/exchange_unaffordable_20261222.png')
        task = ResonanceExchange.__new__(ResonanceExchange)
        task.device = Mock(image=frame)
        task.interval_timer = {}
        button = Mock(area=(1128, 606, 1227, 672), name='EXCHANGE_OFFER_606')
        self.assertFalse(task.same_offer_available(button, None))
