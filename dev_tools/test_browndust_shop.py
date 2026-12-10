import unittest
from unittest.mock import Mock

import numpy as np

from module.config import server


class TestBrowndustShop(unittest.TestCase):
    def test_purchase_only_waits_for_receipt_if_confirm_is_enabled(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')
        from module.browndust.shop import (
            EventShop, SHOP_AMOUNT_MAX, SHOP_BUY_DONE, SHOP_BUY_PANEL, SHOP_CONFIRM, SHOP_DONE_OK,
        )

        for background, enabled in (((103, 102, 98), False), ((238, 229, 207), True)):
            with self.subTest(enabled=enabled):
                shop = EventShop.__new__(EventShop)
                image = np.zeros((720, 1280, 3), dtype=np.uint8)
                image[496:524, 837:1005] = background
                shop.device = Mock(image=image)
                shop.shop_dismiss_dialog = Mock(return_value=True)
                shop.shop_wait_paint = Mock(return_value=True)
                shop.wait_until_appear = Mock(return_value=True)
                shop.wait_until_still = Mock(return_value=True)
                shop.wait_until_disappear = Mock(return_value=True)
                item = Mock()

                self.assertIs(shop.shop_buy(item), enabled)
                clicks = [call[0][0] for call in shop.device.click.call_args_list]
                waits = [call[0][0] for call in shop.wait_until_appear.call_args_list]
                self.assertEqual(clicks, [item.icon, SHOP_AMOUNT_MAX] + ([SHOP_CONFIRM, SHOP_DONE_OK] if enabled else []))
                self.assertEqual(waits, [SHOP_BUY_PANEL] + ([SHOP_BUY_DONE] if enabled else []))
                self.assertEqual(shop.shop_dismiss_dialog.call_count, 1 if enabled else 2)
