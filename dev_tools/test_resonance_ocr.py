import os
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from module.base.utils import load_image
from module.config import server


def _render_synthetic(text, size=14, bg=(25, 28, 32), fg=(245, 245, 245), pad_left=7, pad_right=7,
                      sparkles=False):
    font_path = r'C:\Windows\Fonts\MiSans-Regular.otf'
    if not os.path.exists(font_path):
        font_path = r'C:\Windows\Fonts\msyh.ttc'
    font = ImageFont.truetype(font_path, size=size)
    dummy = Image.new('RGB', (10, 10))
    bbox = ImageDraw.Draw(dummy).textbbox((0, 0), text or '0', font=font)
    tw, th = (0, 16) if not text else (max(4, bbox[2] - bbox[0]), max(8, bbox[3] - bbox[1]))
    img = Image.new('RGB', (max(48, tw + pad_left + pad_right), th + 10), bg)
    draw = ImageDraw.Draw(img)
    if sparkles:
        for sx, sy in ((20, 6), (60, 18), (105, 9), (140, 20)):
            if sx + 1 < img.width and sy + 1 < img.height:
                draw.rectangle([sx, sy, sx + 1, sy + 1], fill=(175, 225, 250))
    if text:
        draw.text((pad_left - bbox[0], 5 - bbox[1]), text, font=font, fill=fg)
    return np.array(img)


class TestResonanceOcr(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_training_corpus_includes_exchange_labels_and_characters(self):
        from dev_tools.ocr_train_resonance.build_corpus import collect_corpus

        chars, lines = collect_corpus()
        self.assertTrue({'申', '荷'}.issubset(chars))
        self.assertTrue({
            '进货采买书×1', '追加注资申请书×1', '特殊武装改造特许×1', '银枝薄荷糖×1',
        }.issubset(text for text, _ in lines))

    def test_exported_exchange_vocabulary_and_application_label(self):
        from module.resonance.ocr import ResonanceRecOcr

        rec = ResonanceRecOcr()
        expected = '追加注资申请书×12'
        image = _render_synthetic(expected, size=20, bg=(0, 0, 0), pad_left=245, pad_right=100)
        self.assertEqual(rec.line(image), expected)
        vocab_path = os.path.splitext(rec.model_file)[0] + '.vocab.txt'
        with open(vocab_path, encoding='utf-8') as source:
            expected_chars = [' ' if char == '<space>' else char for char in source.read().splitlines()]
        self.assertEqual(rec.chars, expected_chars)
        self.assertTrue(set('“”姜申荷').issubset(rec.char_to_idx))
        self.assertEqual(rec.blank, len(expected_chars))

    def test_real_prison_fixtures(self):
        from module.resonance import assets, prison
        from module.resonance.ocr import ResonanceRecOcr

        rec = ResonanceRecOcr()
        self.assertTrue(rec.available())

        preview = load_image('dev_tools/fixtures/resonance/prison_preview.png')
        self.assertEqual(prison.POWER.ocr(preview), '21450/25800')
        self.assertEqual(prison.PRODUCT_WAREHOUSE.ocr(preview), '125/1100')

        task = prison.ResonancePrison.__new__(prison.ResonancePrison)
        task.device = Mock(image=preview)
        self.assertEqual(task.batch_materials(), [(14, 2)])

        shortage = load_image('dev_tools/fixtures/resonance/prison_shortage.png')
        task.device = Mock(image=shortage)
        self.assertEqual(task.batch_materials(), [(18, 2), (0, 2)])
        self.assertIsNotNone(assets.TEMPLATE_PRISON_NO_MATERIAL)

    def test_constrained_alphabet_and_hard_cases(self):
        from module.resonance.ocr import ResonanceRecOcr

        rec = ResonanceRecOcr()
        # Synthetic hard numeric/fraction + Simplified Chinese cases
        cases = [
            ('623/14', 13, (25, 28, 32), (245, 245, 245), '0123456789/'),
            ('623/8', 13, (25, 28, 32), (245, 245, 245), '0123456789/'),
            ('25/14', 13, (25, 28, 32), (245, 245, 245), '0123456789/'),
            ('9/9', 15, (238, 232, 224), (80, 50, 50), '0123456789/'),
            ('119', 16, (240, 242, 245), (40, 40, 40), '0123456789'),
            ('21700/27000', 15, (30, 34, 40), (240, 240, 240), '0123456789/'),
            ('岚心城', 16, (238, 240, 244), (35, 35, 35), None),
            ('法兰绒织造法', 15, (35, 38, 44), (240, 240, 240), None),
            ('车间编辑', 16, (30, 34, 40), (240, 240, 240), None),
            ('交付订单', 16, (240, 196, 68), (35, 35, 35), None),
        ]
        for expected, size, bg, fg, alpha in cases:
            patch_img = _render_synthetic(expected, size=size, bg=bg, fg=fg)
            got = rec.line(patch_img, alphabet=alpha)
            self.assertEqual(got, expected)

        # Right-aligned wide left margin + empty dark box regressions
        self.assertEqual(
            rec.line(_render_synthetic('画材', size=18, bg=(26, 40, 52), fg=(235, 242, 248), pad_left=180, pad_right=6, sparkles=True)),
            '画材',
        )
        self.assertEqual(
            rec.line(_render_synthetic('0/22', size=13, bg=(25, 28, 32), fg=(235, 235, 235), pad_left=50, pad_right=6), alphabet='0123456789/'),
            '0/22',
        )
        self.assertEqual(
            rec.line(_render_synthetic('22400/27000', size=15, bg=(30, 34, 40), fg=(240, 240, 240), pad_left=45, pad_right=6), alphabet='0123456789/'),
            '22400/27000',
        )
        self.assertEqual(
            rec.line(_render_synthetic('', size=16, bg=(26, 36, 46), fg=(245, 245, 245), pad_left=80, pad_right=80, sparkles=True)),
            '',
        )

        # Constrained decode strictly enforces allowed characters
        rec._load()
        logits = np.full((1, 3, len(rec.chars) + 1), -5.0, dtype=np.float32)
        logits[0, 0, rec.blank] = 1.0
        logits[0, 0, rec.char_to_idx['岚']] = 5.0
        logits[0, 1, rec.char_to_idx['1']] = 2.0
        logits[0, 2, rec.char_to_idx['/']] = 2.0
        self.assertEqual(rec.decode(logits, alphabet='0123456789/'), '1/')

        # Strong CJK logit spike collapses to blank rather than forcing a fake digit,
        # while ASCII lookalike 'O' still maps cleanly to '0'.
        logits_cjk = np.full((1, 4, len(rec.chars) + 1), -5.0, dtype=np.float32)
        logits_cjk[0, 0, rec.blank] = -2.0
        logits_cjk[0, 0, rec.char_to_idx['8']] = 0.0
        logits_cjk[0, 0, rec.char_to_idx['岚']] = 6.0
        logits_cjk[0, 1, rec.char_to_idx['O']] = 6.0
        logits_cjk[0, 1, rec.char_to_idx['0']] = 0.0
        logits_cjk[0, 1, rec.blank] = -2.0
        logits_cjk[0, 2, rec.char_to_idx['/']] = 2.0
        logits_cjk[0, 3, rec.char_to_idx['9']] = 2.0
        self.assertEqual(rec.decode(logits_cjk, alphabet='0123456789/'), '0/9')

        # Hard numeric 8<->3 & icon-distractor regressions
        for expected in ('802/980', '809/980', '302/980', '309/980'):
            patch_img = _render_synthetic(expected, size=15, bg=(28, 32, 38), fg=(242, 242, 242), pad_left=20)
            self.assertEqual(rec.line(patch_img, alphabet='0123456789/'), expected)

    def test_return_type_contract_and_fallback(self):
        from module.resonance.ocr import ResonanceOcr, ResonanceRecOcr

        preview = load_image('dev_tools/fixtures/resonance/prison_preview.png')
        single = ResonanceOcr((900, 19, 1001, 44), alphabet='0123456789/', name='SINGLE')
        single.SHOW_LOG = False
        self.assertIsInstance(single.ocr(preview), str)
        self.assertEqual(single.ocr(preview), '125/1100')

        multi_empty_btns = ResonanceOcr([], alphabet='0123456789/', name='DIRECT_LIST')
        multi_empty_btns.SHOW_LOG = False
        crop = preview[19:44, 900:1001]
        res_direct = multi_empty_btns.ocr([crop], direct_ocr=True)
        self.assertEqual(res_direct, ['125/1100'])

        multi_two = ResonanceOcr([(900, 19, 1001, 44), (1106, 18, 1235, 51)], alphabet='0123456789/', name='TWO')
        multi_two.SHOW_LOG = False
        self.assertEqual(multi_two.ocr(preview), ['125/1100', '21450/25800'])

        # Missing model triggers fallback to module.ocr.ocr.Ocr
        missing_rec = ResonanceRecOcr(model='./bin/ocr_models/does_not_exist.onnx')
        self.assertFalse(missing_rec.available())
        fake_fallback = Mock()
        fake_fallback.ocr.return_value = 'FALLBACK_OK'
        with patch('module.resonance.ocr.get_resonance_ocr', return_value=missing_rec), \
                patch.object(single, '_get_fallback', return_value=fake_fallback):
            self.assertEqual(single.ocr(preview), 'FALLBACK_OK')
        fake_fallback.ocr.assert_called_once_with(preview, direct_ocr=False)

        # A direct crop must reach the fallback as one image, not as an array of rows.
        fake_fallback.reset_mock()
        with patch('module.resonance.ocr.get_resonance_ocr', return_value=missing_rec), \
                patch.object(multi_empty_btns, '_get_fallback', return_value=fake_fallback):
            self.assertEqual(multi_empty_btns.ocr(crop, direct_ocr=True), 'FALLBACK_OK')
        fake_fallback.ocr.assert_called_once_with([crop], direct_ocr=True)

    def test_live_trade_buy_lanxin_screenshot_if_present(self):
        path = 'screenshots/resonance/trade_buy_lanxin_20261204.png'
        if not os.path.exists(path):
            self.skipTest('Local trade_buy_lanxin_20261204 screenshot not present')
        from module.resonance import trade

        img = load_image(path)
        t_obj = trade.ResonanceTrade.__new__(trade.ResonanceTrade)
        t_obj.device = Mock(image=img)
        names = [name for name, _, _, _ in t_obj.visible_buy_cards()]
        for expected in ('画材', '纳豆', '杯面'):
            self.assertIn(expected, names)
        self.assertEqual(t_obj.read_cargo(), (15, 0, 939))
