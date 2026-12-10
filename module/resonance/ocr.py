"""Simplified Chinese + numeric/fraction ONNX OCR for 雷索纳斯 (`module/resonance`).

Uses the dedicated self-contained model `./bin/ocr_models/resonance_sc_rec.onnx`
trained with `cnocr` (`densenet_lite_136-gru`, `preprocess='cnocr_gray_32_01'`),
with `onnxruntime` offline inference and constrained-alphabet CTC decoding.
Falls back to `module.ocr.ocr.Ocr` if the ONNX model or `onnxruntime` is absent.
"""

import json
import os
import time

import cv2
import numpy as np

from module.base.button import Button
from module.base.utils import crop, extract_letters, float2str
from module.logger import logger

MODEL_FILE = './bin/ocr_models/resonance_sc_rec.onnx'
CNOCR_HEIGHT = 32
REC_MAX_WIDTH = 1200
MIN_LINE_HEIGHT = 6


def preprocess_cnocr(image):
    """Convert RGB/BGRA/gray single-line crop -> ((1, 1, 32, W) float32 [0, 1], target_w)."""
    if image.ndim == 3:
        if image.shape[2] == 4:
            gray = cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
        else:
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    else:
        gray = image
    height, width = gray.shape[:2]
    target = int(round(CNOCR_HEIGHT * (width / float(height))))
    target = max(16, min(REC_MAX_WIDTH, target))
    resized = cv2.resize(gray, (target, CNOCR_HEIGHT), interpolation=cv2.INTER_LINEAR)
    array = (resized.astype(np.float32) / 255.0)[None, None, :, :]
    return array, target


class ResonanceRecOcr:
    """Dedicated Resonance single-line ONNX recognizer with lazy initialization."""

    def __init__(self, model=None):
        self.model_file = model or MODEL_FILE
        self.session = None
        self.chars = None
        self.char_to_idx = {}
        self.blank = 0
        self.failed = False
        self._alphabet_keep_cache = {}

    def available(self):
        """Return True when the ONNX model file exists and `onnxruntime` is importable."""
        if self.failed:
            return False
        if not os.path.exists(self.model_file):
            return False
        try:
            import onnxruntime  # noqa: F401
        except ImportError:
            return False
        return True

    def _load(self):
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.log_severity_level = 3
        options.intra_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(self.model_file, sess_options=options)
        meta = self.session.get_modelmeta().custom_metadata_map or {}
        if meta.get('preprocess') != 'cnocr_gray_32_01' or not meta.get('character'):
            self.failed = True
            raise RuntimeError('Invalid Resonance OCR ONNX metadata: %s' % self.model_file)
        chars = [' ' if ch == '<space>' else ch for ch in meta['character'].splitlines()]
        self.chars = chars
        self.char_to_idx = {ch: idx for idx, ch in enumerate(chars)}
        self.blank = len(chars)
        self._alphabet_keep_cache = {}
        logger.info('Resonance dedicated OCR model loaded, %s chars' % len(self.chars))

    def _allowed_mask(self, alphabet, num_classes):
        mask = self._alphabet_keep_cache.get((alphabet, num_classes))
        if mask is None:
            mask = np.zeros(num_classes, dtype=bool)
            if self.blank < num_classes:
                mask[self.blank] = True
            for ch in alphabet:
                idx = self.char_to_idx.get(ch)
                if idx is not None and idx < num_classes:
                    mask[idx] = True
            self._alphabet_keep_cache[(alphabet, num_classes)] = mask
        return mask

    def line(self, image, alphabet=None):
        """Recognize one single-line image and return decoded text."""
        if image is None or getattr(image, 'size', 0) == 0 or image.shape[0] < MIN_LINE_HEIGHT or image.shape[1] < 2:
            return ''
        if self.session is None:
            if not self.available():
                self.failed = True
                return ''
            self._load()
        batch, target_w = preprocess_cnocr(image)
        output = self.session.run(
            None,
            {'x': batch, 'input_lengths': np.array([target_w], dtype=np.int64)},
        )[0]
        return self.decode(output, alphabet=alphabet)

    def lines(self, images, alphabet=None):
        return [self.line(image, alphabet=alphabet) for image in images]

    def decode(self, output, alphabet=None):
        """Optional logit masking by `alphabet` (suppressing strong CJK spikes), then CTC collapse."""
        logits = output[0]
        raw_indices = None
        if alphabet:
            if not any('\u4e00' <= ch <= '\u9fff' for ch in alphabet):
                raw_indices = logits.argmax(axis=1)
            mask = self._allowed_mask(alphabet, logits.shape[1])
            logits = logits.copy()
            logits[:, ~mask] = -1e9
        indices = logits.argmax(axis=1)
        result = []
        last = -1
        blank = self.blank
        n_chars = len(self.chars)
        for t, item in enumerate(indices):
            item = int(item)
            if raw_indices is not None and item != blank:
                raw_idx = int(raw_indices[t])
                if raw_idx < n_chars and '\u4e00' <= self.chars[raw_idx] <= '\u9fff':
                    if float(output[0, t, raw_idx] - output[0, t, item]) > 3.0:
                        item = blank
            if item != last and item != blank:
                if item < n_chars:
                    result.append(self.chars[item])
            last = item
        return ''.join(result)


_RESONANCE_OCR = None


def get_resonance_ocr():
    """Return the process-wide cached `ResonanceRecOcr` instance."""
    global _RESONANCE_OCR
    if _RESONANCE_OCR is None:
        _RESONANCE_OCR = ResonanceRecOcr()
    return _RESONANCE_OCR


class ResonanceOcr:
    """Drop-in `Ocr` replacement backed by `resonance_sc_rec.onnx` with `Ocr` fallback."""

    SHOW_LOG = True

    def __init__(self, buttons, lang='cnocr', letter=(255, 255, 255), threshold=128,
                 alphabet=None, name=None, use_preprocess=False):
        self.name = str(buttons) if isinstance(buttons, Button) else name
        self._buttons = buttons
        self.lang = lang
        self.letter = letter
        self.threshold = threshold
        self.alphabet = alphabet
        self.use_preprocess = use_preprocess
        self._fallback = None

    @property
    def buttons(self):
        buttons = self._buttons
        buttons = buttons if isinstance(buttons, list) else [buttons]
        return [button.area if isinstance(button, Button) else button for button in buttons]

    @buttons.setter
    def buttons(self, value):
        self._buttons = value

    def _get_fallback(self):
        if self._fallback is None:
            from module.ocr.ocr import Ocr

            self._fallback = Ocr(
                self._buttons,
                lang=self.lang,
                letter=self.letter,
                threshold=self.threshold,
                alphabet=self.alphabet,
                name=self.name,
            )
            self._fallback.SHOW_LOG = self.SHOW_LOG
        return self._fallback

    def pre_process(self, image):
        if self.use_preprocess:
            return extract_letters(image, letter=self.letter, threshold=self.threshold).astype(np.uint8)
        return image

    def after_process(self, result):
        return result

    def ocr(self, image, direct_ocr=False):
        """Recognize crop(s) matching `module.ocr.ocr.Ocr.ocr` return-type semantics."""
        rec = get_resonance_ocr()
        if not rec.available():
            if direct_ocr and isinstance(image, np.ndarray):
                image = [image]
            return self._get_fallback().ocr(image, direct_ocr=direct_ocr)

        start_time = time.time()
        if direct_ocr:
            raw_list = [image] if isinstance(image, np.ndarray) and image.ndim >= 2 else list(image)
            image_list = [self.pre_process(img) for img in raw_list]
        else:
            image_list = [self.pre_process(crop(image, area)) for area in self.buttons]

        result_list = []
        dump_dir = os.environ.get('RESONANCE_OCR_DUMP_DIR', '').strip()
        for img in image_list:
            proc_img = img
            if self.use_preprocess and getattr(img, 'ndim', 0) == 2 and img.size:
                cols = np.where((img < 240).any(axis=0))[0]
                if len(cols) == 0:
                    result_list.append(self.after_process(''))
                    continue
                proc_img = img[:, max(0, int(cols[0]) - 6):min(img.shape[1], int(cols[-1]) + 7)]
            text = self.after_process(rec.line(proc_img, alphabet=self.alphabet))
            if dump_dir and self.alphabet and getattr(proc_img, 'size', 0):
                self._dump_sample(dump_dir, proc_img, text)
            result_list.append(text)

        if len(self.buttons) == 1:
            result_list = result_list[0]
        if self.SHOW_LOG:
            logger.attr(name='%s %ss' % (self.name, float2str(time.time() - start_time)),
                        text=str(result_list))
        return result_list

    def _dump_sample(self, dump_dir, img, text):
        try:
            os.makedirs(dump_dir, exist_ok=True)
            stamp = int(time.time() * 1000)
            fname = f'{stamp}_{abs(hash((self.name, text))) % 100000:05d}.png'
            out_img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR) if img.ndim == 3 else img
            cv2.imwrite(os.path.join(dump_dir, fname), out_img)
            with open(os.path.join(dump_dir, 'meta.jsonl'), 'a', encoding='utf-8') as f:
                f.write(json.dumps({
                    'file': fname, 'name': self.name, 'alphabet': self.alphabet, 'pred': text,
                }, ensure_ascii=False) + '\n')
        except Exception:
            pass
