import unittest
from unittest.mock import Mock

from module.base.utils import load_image
from module.exception import GameStuckError
from module.hazeworld.assets import E_1_1, MAIN_ICON_SHOP
from module.hazeworld.battle_pass import HazeworldPass
from module.hazeworld.hazeworldevent import chain_offset
from module.hazeworld.page import page_main, page_friend, page_pass, page_task


class SidebarTest(unittest.TestCase):
    def setUp(self):
        self.task = HazeworldPass.__new__(HazeworldPass)
        self.task.config = Mock()
        self.task.device = Mock()
        self.task.interval_timer = {}
        self.normal = load_image(MAIN_ICON_SHOP.file)
        self.gap = self.normal.copy()
        self.gap[70:440, 1170:1260] = load_image('dev_tools/fixtures/hazeworld/lobby_between_passes.png')
        self.task.device.image = self.gap

    def test_gap_finishes_run_with_daily_schedule(self):
        self.task.run()
        self.task.device.click.assert_not_called()
        self.task.config.task_delay.assert_called_once_with(server_update=True)

    def test_sidebar_clicks_current_row_and_confirms_destination(self):
        for frame, shift in ((self.gap, -87), (self.normal, 0)):
            for page in (page_task, page_friend, page_pass):
                if shift and page is page_pass:
                    continue
                with self.subTest(page=page.name, shift=shift):
                    self.task.device.image = frame
                    button = page_main.links[page]
                    def click(found):
                        self.assertIs(found, button)
                        self.assertEqual(found.button[1], found.area[1] + shift)
                        self.task.device.image = load_image(page.check_button.file)

                    self.task.device.click.reset_mock()
                    self.task.device.click.side_effect = click
                    self.assertTrue(self.task.open_sidebar_page(page))
                    self.task.device.click.assert_called_once()

    def test_activity_entry_matches_both_layouts(self):
        for frame, y in ((self.gap, 89), (self.normal, 176)):
            self.assertTrue(E_1_1.match(frame, offset=chain_offset(E_1_1)))
            self.assertEqual(E_1_1.button[1], y)

    def test_unpainted_sidebar_is_not_a_season_gap(self):
        self.gap[70:440, 1170:1260] = 0
        self.task.loop = Mock(return_value=[self.gap])
        with self.assertRaises(GameStuckError):
            self.task.open_sidebar_page(page_pass)
        self.task.device.click.assert_not_called()


if __name__ == '__main__':
    unittest.main()
