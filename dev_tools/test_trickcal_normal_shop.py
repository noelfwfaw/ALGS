import unittest
from unittest.mock import MagicMock, call

import cv2
import numpy as np

from module.config.server import set_server

set_server('trickcal')

from module.trickcal.assets import (NORMAL_SHOP_BUY_ALL, NORMAL_SHOP_SOLD, NORMAL_SHOP_TAB_DAILY,
                                    SHOP_BUY_CANCEL, SHOP_BUY_CONFIRM)
from module.trickcal.normal_shop import TrickcalNormalShop


def frame(*buttons):
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    for button in buttons:
        button.ensure_template()
        x, y, right, bottom = button.area
        image[y:bottom, x:right] = button.image
    return image


class TestNormalShop(unittest.TestCase):
    def setUp(self):
        self.shop = TrickcalNormalShop.__new__(TrickcalNormalShop)
        self.shop.device = MagicMock()
        self.shop.interval_timer = {}
        self.ready = frame(NORMAL_SHOP_TAB_DAILY, NORMAL_SHOP_BUY_ALL)
        self.dim = np.uint8(self.ready * 0.6)
        self.dialog = self.dim.copy()
        # 实测一键购买弹窗比礼包弹窗高 20px。
        for button in (SHOP_BUY_CANCEL, SHOP_BUY_CONFIRM):
            button.ensure_template()
            x, y, right, bottom = button.area
            self.dialog[y - 20:bottom - 20, x:right] = button.image

    def purchase(self, *frames):
        def replay(timeout):
            for image in frames:
                self.shop.device.image = image
                self.shop.interval_timer.clear()
                yield image

        self.shop.loop = replay
        return self.shop.normal_shop_purchase()

    def test_insufficient_gold_cancels_and_waits_for_shop(self):
        x, y, right, bottom = SHOP_BUY_CONFIRM.area
        grey = cv2.cvtColor(SHOP_BUY_CONFIRM.image, cv2.COLOR_RGB2GRAY)
        self.dialog[y - 20:bottom - 20, x:right] = np.uint8(grey * (163 / grey.mean()))[:, :, None]
        self.assertTrue(self.purchase(self.ready, self.dialog, self.dim, self.ready))
        self.assertEqual(self.shop.device.click.call_args_list, [call(NORMAL_SHOP_BUY_ALL), call(SHOP_BUY_CANCEL)])

    def test_confirm_waits_for_sold_stamp(self):
        self.assertTrue(self.purchase(self.ready, self.dialog, self.ready, frame(NORMAL_SHOP_SOLD)))
        self.assertEqual(self.shop.device.click.call_args_list, [call(NORMAL_SHOP_BUY_ALL), call(SHOP_BUY_CONFIRM)])

    def test_dimmed_shop_is_not_clickable(self):
        self.assertFalse(self.purchase(self.dim))
        self.shop.device.click.assert_not_called()

    def test_unresponsive_shop_stops_retrying(self):
        self.assertFalse(self.purchase(*[self.ready] * 15))
        self.assertEqual(self.shop.device.click.call_args_list, [call(NORMAL_SHOP_BUY_ALL)] * 3)
