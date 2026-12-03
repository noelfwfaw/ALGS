"""赛季难度页及队伍页的存档上限 OCR。"""

import collections
import re

import cv2
import numpy as np

from module.chaoszero.rogue import cards as rogue_cards

SEASON_SAVE_PT_AREA = (885, 274, 1200, 310)
SEASON_SAVE_PT_SCAN_YS = (235, 255, 274, 295, 315, 335)
SEASON_TEAM_SAVE_PT_AREA = (1150, 570, 1224, 604)


class RogueSaveCap:
    """读取 device.image，复用任务延迟初始化的 card_reader。"""

    @staticmethod
    def _parse_save_pt_text(text):
        """Extract the save data cap integer from an OCR line of `存檔資料儲存上限 XXXpt`."""
        if not text:
            return None
        if '%' in text and '上限' not in text and '存檔' not in text and '存档' not in text:
            return None
        match = (
            re.search(r'(?:上限|儲存上?限|存[檔档][^\dOolI]{0,6})\D{0,3}([0-9OolI]{2,3})', text)
            or re.search(r'([0-9OolI]{2,3})\s*[pP][tT]', text)
        )
        if not match:
            return None
        digits = match.group(1).translate(str.maketrans({'O': '0', 'o': '0', 'I': '1', 'l': '1'}))
        if not digits.isdigit():
            return None
        val = int(digits)
        return val if 50 <= val <= 350 else None

    @staticmethod
    def _enhance_save_pt_band(raw_image, buf, area):
        """
        Boost light-green `XXXpt` text on white card into crisp black-on-white grayscale.

        Returns `(crop, norm)` where `crop` is the original RGB patch and `norm` is
        the stretched `min(R, B)` uint8 patch (dark text on bright background).
        """
        x1, y1, x2, y2 = area
        crop = raw_image[y1:y2, x1:x2]
        if not crop.size:
            return None, None
        rb = np.minimum(crop[:, :, 0], crop[:, :, 2])
        lo = float(np.percentile(rb, 1))
        hi = float(np.percentile(rb, 90))
        norm = np.clip((rb.astype(np.float32) - lo) / max(1.0, hi - lo) * 255.0,
                       0, 255).astype(np.uint8)
        buf[y1:y2, x1:x2] = np.stack([norm] * 3, axis=2)
        return crop, norm

    @staticmethod
    def _single_row_green_mask(crop):
        """Return mask of `XXXpt` green digits restricted to the top green text row."""
        gmask = ((crop[:, :, 1].astype(int) - crop[:, :, 0].astype(int) > 25)
                 & (crop[:, :, 1].astype(int) - crop[:, :, 2].astype(int) > 20))
        gy = np.where(gmask.any(axis=1))[0]
        if not len(gy):
            return gmask
        cuts = np.where(np.diff(gy) > 2)[0]
        if len(cuts):
            gmask = gmask.copy()
            gmask[gy[cuts[0]] + 1:, :] = False
        return gmask

    @staticmethod
    def _mid_digit_holes(tight_bw):
        """Count enclosed interior holes of the middle digit blob (`3` -> 0, `8` -> 2)."""
        mask = (tight_bw < 175).astype(np.uint8)
        col_sum = mask.sum(axis=0)
        spans, in_col, start = [], False, 0
        for i, count in enumerate(col_sum):
            if count > 0 and not in_col:
                start, in_col = i, True
            elif count == 0 and in_col:
                if i - start >= 3:
                    spans.append((start, i))
                in_col = False
        if in_col and len(col_sum) - start >= 3:
            spans.append((start, len(col_sum)))
        if len(spans) < 2:
            return None
        left, right = spans[1]
        if not (6 <= right - left <= 13):
            return None
        digit = mask[:, left:right]
        rows = np.where(digit.sum(axis=1) > 0)[0]
        if not len(rows):
            return None
        digit = digit[rows.min():rows.max() + 1, :]
        _, hier = cv2.findContours(digit, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if hier is None:
            return 0
        return sum(1 for node in hier[0] if node[3] != -1)

    def _read_save_pt_row(self, raw_image, buf, area):
        """Read and cross-check `XXXpt` from one normalized row via multi-pass voting."""
        crop, norm = self._enhance_save_pt_band(raw_image, buf, area)
        if crop is None:
            return None
        gmask = self._single_row_green_mask(crop)
        has_green = np.count_nonzero(gmask) >= 15
        cht = self.card_reader._get_cht() if hasattr(self.card_reader, '_get_cht') else None
        if has_green and cht is not None:
            ys, xs = np.where(gmask)
            x0 = max(0, int(xs.min()) - 4)
            x1_c = min(crop.shape[1], int(xs.max()) + 5)
            y0 = max(0, int(ys.min()) - 4)
            y1_c = min(crop.shape[0], int(ys.max()) + 5)
            tight_bw = norm[y0:y1_c, x0:x1_c]
            if tight_bw.shape[0] < 16:
                return None
            pad_bw = cv2.copyMakeBorder(tight_bw, 8, 8, 12, 12,
                                        cv2.BORDER_CONSTANT, value=255)
            up_bw = cv2.resize(pad_bw, (0, 0), fx=2, fy=2,
                               interpolation=cv2.INTER_LINEAR)
            strips = [pad_bw, up_bw, 255 - norm[y0:y1_c, :], norm[y0:y1_c, :]]
            votes = []
            for item in cht.lines(strips):
                text = item.get('text', '') if isinstance(item, dict) else item
                val = self._parse_save_pt_text(text)
                if val is not None:
                    votes.append(val)
            if not votes:
                return None
            top = collections.Counter(votes).most_common(2)
            if len(top) > 1 and top[0][1] == top[1][1]:
                # Resolve pure `X30` vs `X80` ties via pixel hole count before giving up.
                pair = {top[0][0], top[1][0]}
                holes = self._mid_digit_holes(tight_bw)
                if pair in ({130, 180}, {230, 280}) and holes is not None:
                    return min(pair) if holes == 0 else max(pair)
                return None
            best = top[0][0]
            if best in (180, 280) and self._mid_digit_holes(tight_bw) == 0:
                best -= 50
            return best

        line = self.card_reader.read_name(buf, area, scale=2, raw=True)
        pt_line = self._parse_save_pt_text(line)
        if pt_line is None:
            return None
        votes = [pt_line]
        if has_green:
            ys, xs = np.where(gmask)
            x1, y1, _, _ = area
            tight_area = (max(0, int(xs.min()) + x1 - 4),
                          max(0, int(ys.min()) + y1 - 4),
                          min(1280, int(xs.max()) + x1 + 6),
                          min(720, int(ys.max()) + y1 + 4))
            tight = self.card_reader.read_name(buf, tight_area, scale=3, raw=True)
            pt_tight = self._parse_save_pt_text(tight)
            if pt_tight is not None:
                votes.append(pt_tight)
        top = collections.Counter(votes).most_common(2)
        if len(top) > 1 and top[0][1] == top[1][1]:
            return None
        return top[0][0]

    def rogue_season_read_team_save_pt(self):
        """Read bottom-right `存檔資料儲存上限` (pt) on `配置隊伍`.

        Stops at x=1224 to exclude the `(i)` icon and includes any +10pt Dream Mode bonus.
        """
        if self.card_reader is None:
            self.card_reader = rogue_cards.CardReader()
        x1, y1, x2, y2 = SEASON_TEAM_SAVE_PT_AREA
        crop = self.device.image[y1:y2, x1:x2]
        if not crop.size:
            return None
        blue = crop[:, :, 2].astype(np.float32)
        lo = float(np.percentile(blue, 15))
        hi = float(np.percentile(blue, 99.5))
        st = np.clip((blue - lo) / max(1.0, hi - lo) * 255.0, 0, 255).astype(np.uint8)
        votes = []
        cht = self.card_reader._get_cht() if hasattr(self.card_reader, '_get_cht') else None
        if cht is not None:
            for item in cht.lines([st, 255 - st]):
                text = item.get('text', '') if isinstance(item, dict) else item
                val = self._parse_save_pt_text(text)
                if val is not None:
                    votes.append(val)
        if not votes:
            buf = self.device.image.copy()
            buf[y1:y2, x1:x2] = np.stack([255 - st] * 3, axis=2)
            text = self.card_reader.read_name(buf, SEASON_TEAM_SAVE_PT_AREA, scale=2, raw=True)
            val = self._parse_save_pt_text(text)
            if val is not None:
                votes.append(val)
        if not votes:
            return None
        top = collections.Counter(votes).most_common(2)
        if len(top) > 1 and top[0][1] == top[1][1]:
            return None
        return top[0][0]

    def rogue_season_read_save_pt(self):
        """Read `存檔資料儲存上限` (pt) from the right card on the Season Chaos page."""
        if self.card_reader is None:
            self.card_reader = rogue_cards.CardReader()
        image = self.device.image
        buf = image.copy()
        pt = self._read_save_pt_row(image, buf, SEASON_SAVE_PT_AREA)
        if pt is not None:
            return pt
        for y in SEASON_SAVE_PT_SCAN_YS:
            pt = self._read_save_pt_row(image, buf, (885, y, 1200, y + 36))
            if pt is not None:
                return pt
        return None
