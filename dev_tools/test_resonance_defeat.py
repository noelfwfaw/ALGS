import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server


FIXTURES = Path(__file__).parent / 'fixtures' / 'resonance' / 'operations'


def frame_with(*buttons):
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    for button in buttons:
        x1, y1, x2, y2 = button.area
        image[y1:y2, x1:x2] = load_image(button.file, button.area)
    return image


class TestResonanceDefeat(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        self.defeat = load_image(str(FIXTURES / 'defeat.png'))

    def task(self, cls, *frames):
        task = cls.__new__(cls)
        task.device = Mock(image=frames[0])
        task.interval_timer = {}
        task.config = Mock(
            ResonanceOperations_ArrestPrisoners=True,
            ResonanceBookMaze_ArrestPrisoners=True,
        )
        remaining = iter(frames[1:])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(remaining))
        return task

    def assert_clicks(self, task, *names):
        self.assertEqual([args[0].name for args, _ in task.device.click.call_args_list], list(names))

    def test_loss_fixture_template_and_brightness_checks(self):
        from module.resonance import assets
        from module.resonance.resonance_ui import ResonanceUI

        ui = self.task(ResonanceUI, self.defeat)
        self.assertTrue(ui.operation_defeat_ready())
        self.assertFalse(ui.operation_victory_ready())
        self.assertFalse(ui.appear(assets.OP_NEXT, offset=(6, 6)))
        self.assertTrue(ui.ui_additional())
        self.assertFalse(ui.handle_operation_defeat())
        self.assert_clicks(ui, 'OP_DEFEAT_NEXT')
        self.assertEqual(ui.device.click.call_args[0][0].button, (1090, 624, 1230, 659))

        dimmed = self.defeat.copy()
        x1, y1, x2, y2 = assets.OP_DEFEAT_NEXT.area
        dimmed[y1:y2, x1:x2] //= 2
        ui.device.image = dimmed
        self.assertTrue(ui.appear(assets.OP_DEFEAT_NEXT, offset=(6, 6)))
        self.assertFalse(ui.operation_defeat_ready())
        for buttons in (
            (assets.OP_DEFEAT,),
            (assets.OP_DEFEAT_NEXT,),
            (assets.OP_PAUSE,),
            (assets.DIVE_BATTLE_LOSE, assets.DIVE_LOSE_NEXT),
        ):
            with self.subTest(buttons=buttons):
                ui.device.image = frame_with(*buttons)
                self.assertFalse(ui.operation_defeat_ready())

        ui.device.image = load_image(str(FIXTURES / 'victory.png'))
        self.assertFalse(ui.handle_operation_defeat())
        self.assertTrue(ui.operation_victory_ready())
        self.assertTrue(ui.handle_operation_victory())
        self.assert_clicks(ui, 'OP_DEFEAT_NEXT', 'OP_NEXT')

    def test_transit_and_docking_resume_after_loss(self):
        from module.resonance import assets
        from module.resonance.map_nav import ResonanceMapNav
        from module.resonance.page import page_main
        from module.resonance.profile import ResonanceProfile

        arrived = frame_with(assets.MAIN_CHECK, assets.MAIN_VISIT_CITY)
        driving = frame_with()
        nav = self.task(ResonanceMapNav, frame_with(assets.MAP_DEPART), driving,
                        self.defeat, driving, arrived, arrived)
        nav._depart_and_wait_arrival('destination', timeout=30)
        self.assertIs(nav.ui_current, page_main)
        self.assert_clicks(nav, 'MAP_DEPART', 'OP_DEFEAT_NEXT')

        profile = self.task(ResonanceProfile, driving, self.defeat, driving, arrived, arrived)
        profile.wait_until_docked(timeout=30)
        self.assertIs(profile.ui_current, page_main)
        self.assert_clicks(profile, 'OP_DEFEAT_NEXT')

    def test_terminal_navigation_waits_for_the_entry_button(self):
        from module.resonance import assets
        from module.resonance.page import page_resonance_terminal
        from module.resonance.resonance_ui import ResonanceUI

        partial_main = frame_with(assets.MAIN_CHECK)
        main = frame_with(assets.MAIN_CHECK, assets.MAIN_TERMINAL)
        terminal = frame_with(assets.TERMINAL_CHECK)
        ui = self.task(ResonanceUI, partial_main, main, terminal, terminal)
        clicked_frames = []
        ui.device.click.side_effect = lambda button: clicked_frames.append(ui.device.image)

        ui.ui_ensure(page_resonance_terminal)

        self.assert_clicks(ui, 'MAIN_TERMINAL')
        self.assertIs(clicked_frames[0], main)

    def test_terminal_navigation_recovers_from_regional_operations(self):
        from module.resonance import assets
        from module.resonance.page import page_resonance_terminal
        from module.resonance.resonance_ui import ResonanceUI

        regional = load_image(str(FIXTURES / 'regional_operations.png'))
        main = frame_with(assets.MAIN_TERMINAL)
        terminal = frame_with(assets.TERMINAL_CHECK)
        ui = self.task(ResonanceUI, regional, main, main, terminal, terminal)

        ui.ui_ensure(page_resonance_terminal)

        self.assert_clicks(ui, 'DAILY_HOME', 'MAIN_TERMINAL')
        self.assertIs(ui.ui_current, page_resonance_terminal)

    def test_operations_stops_category_without_arrest_or_counting_defeat(self):
        from module.resonance import assets
        from module.resonance.operations import ResonanceOperations
        from module.resonance.page import page_resonance_operations

        hub = frame_with(assets.OP_HUB)
        task = self.task(ResonanceOperations, self.defeat, hub, hub)
        task.select_category = Mock()
        task.read_remaining = Mock(return_value=3)
        task.find_stage = Mock(return_value=('Blade', {'Blade'}))
        task.start_battle = Mock(return_value='started')
        with patch('module.resonance.operations.handle_battle_arrest') as arrest:
            self.assertEqual(task.run_category('siege', 3, 'Blade'), 'defeat')
        arrest.assert_not_called()
        task.find_stage.assert_called_once()
        task.start_battle.assert_called_once()
        task.read_remaining.assert_called_once()
        self.assertIs(task.ui_current, page_resonance_operations)
        self.assert_clicks(task, 'OP_DEFEAT_NEXT')

    def test_material_planner_records_defeat_without_checking_victory_attempts(self):
        from module.resonance import assets
        from module.resonance.material_planner import ResonanceMaterialPlanner
        from module.resonance.page import page_resonance_operations

        hub = frame_with(assets.OP_HUB)
        task = self.task(ResonanceMaterialPlanner, self.defeat, hub, hub)
        task.find_stage = Mock(return_value=('Think', {'Think'}))
        task.start_battle = Mock(return_value='started')
        task.read_remaining = Mock()
        with patch('module.resonance.material_planner.dispatch_day', return_value='today'):
            self.assertEqual(task.farm_material('FireControl', 3, 3, 'today'), ('Defeat', 3))
        task.read_remaining.assert_not_called()
        self.assertIs(task.ui_current, page_resonance_operations)
        self.assert_clicks(task, 'OP_DEFEAT_NEXT')

    def test_maze_settles_defeat_without_reopening_the_battle(self):
        from module.resonance import assets
        from module.resonance.book_maze import ResonanceBookMaze

        task = self.task(ResonanceBookMaze, self.defeat, frame_with(assets.BOOK_MAZE_ABORTED),
                         frame_with(assets.BOOK_MAZE_HUB_CHECK))
        with patch('module.resonance.book_maze.handle_battle_arrest') as arrest:
            self.assertEqual(task._run_maze_loop(), 'defeat')
        arrest.assert_not_called()
        self.assert_clicks(task, 'OP_DEFEAT_NEXT', 'BOOK_MAZE_ABORTED')

    def test_friend_loss_returns_to_island_and_skips_that_friend(self):
        from module.resonance import assets
        from module.resonance.island_friends import _clear_monsters_on_friend, _wait_friend_battle
        from module.resonance.resonance_ui import ResonanceUI

        task = self.task(ResonanceUI, self.defeat, frame_with(assets.ISLAND_FRIEND_CHECK))
        with patch('module.resonance.island_friends.handle_battle_arrest') as arrest:
            self.assertEqual(_wait_friend_battle(task, arrest=True), 'defeat')
        arrest.assert_not_called()
        self.assert_clicks(task, 'OP_DEFEAT_NEXT')

        with patch('module.resonance.island_friends.detect_friend_monsters', return_value=[(10, 10), (20, 20)]), \
                patch('module.resonance.island_friends._click_and_fight_monster', return_value='defeat') as fight:
            self.assertEqual(_clear_monsters_on_friend(task, 3, arrest=True), 3)
        fight.assert_called_once()

    def test_volleyball_dismisses_common_defeat(self):
        from module.resonance import assets
        from module.resonance.island_volleyball import play_single_volleyball_match
        from module.resonance.resonance_ui import ResonanceUI

        task = self.task(ResonanceUI, self.defeat, frame_with(assets.VB_MODE_MATCH))
        self.assertTrue(play_single_volleyball_match(task))
        self.assert_clicks(task, 'OP_DEFEAT_NEXT')

    def test_preparation_stops_auto_crusade_after_defeat(self):
        from module.resonance import assets
        from module.resonance.preparation import ResonancePreparation

        running = frame_with(assets.SURVEY_SETTING, assets.SURVEY_AUTO_STOP)
        stopped = frame_with(assets.SURVEY_SETTING, assets.SURVEY_AUTO_START)
        task = self.task(ResonancePreparation, self.defeat, running, stopped)
        self.assertEqual(task.run_auto_crusade(), 'defeat')
        self.assert_clicks(task, 'OP_DEFEAT_NEXT', 'SURVEY_AUTO_STOP')


if __name__ == '__main__':
    unittest.main()
