"""Offline regressions for Lost Sword's weekly World Boss (LostswordWorldBoss) task."""

import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from module.config import server

_IMPORT_SERVER = server.server
try:
    server.set_server('lostsword')
    from module.lostsword.assets import (  # noqa: E402
        BOSS_BTN_TEAM,
        BOSS_VICTORY,
        WORLD_BOSS_CARD,
        WORLD_BOSS_CHALLENGE,
        WORLD_BOSS_ENTER,
        WORLD_BOSS_SORTIE_CHECK,
    )
    from module.lostsword.lostsword_ui import BOSS_RESULT_TAP, LostswordUI  # noqa: E402
    from module.lostsword.page import (  # noqa: E402
        page_battle,
        page_boss,
        page_copy_stage,
        page_lostsword_world_boss,
        page_lostsword_world_boss_sortie,
    )
    from module.lostsword.world_boss import LostswordWorldBoss  # noqa: E402
finally:
    server.set_server(_IMPORT_SERVER)


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, 'screenshots', 'lostsword')


def _load_rgb_1280(filename):
    path = os.path.join(SHOTS, filename)
    bgr = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if (bgr.shape[1], bgr.shape[0]) != (1280, 720):
        bgr = cv2.resize(bgr, (1280, 720), interpolation=cv2.INTER_CUBIC)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


class TestLostswordWorldBoss(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('lostsword')
        self.now = [1000.0]
        clock = patch('module.base.timer.time', side_effect=lambda: self.now[0])
        clock.start()
        self.addCleanup(clock.stop)

    def _make_task(self, image, frames=None):
        task = LostswordWorldBoss.__new__(LostswordWorldBoss)
        task.config = SimpleNamespace(
            BUTTON_OFFSET=(30, 30),
            Emulator_ControlMethod='minitouch',
            Emulator_ScreenshotMethod='nemu_ipc',
            task_delay=Mock(),
        )
        task.interval_timer = {}
        iterator = iter(frames) if frames is not None else None
        task.device = SimpleNamespace(
            image=image,
            has_cached_image=True,
            click=Mock(),
            screenshot=Mock(),
            stuck_record_add=Mock(),
            stuck_record_clear=Mock(),
            click_record_clear=Mock(),
            click_record_remove=Mock(),
            app_is_running=Mock(return_value=True),
            get_orientation=Mock(),
        )

        def screenshot():
            self.now[0] += 0.3
            if iterator is not None:
                try:
                    task.device.image = next(iterator)
                except StopIteration:
                    pass
            return task.device.image

        task.device.screenshot.side_effect = screenshot
        return task

    def _clicks(self, task):
        return [c[0][0].name for c in task.device.click.call_args_list]

    def test_real_screenshots_pages_cards_and_stages(self):
        img_battle = _load_rgb_1280('world_boss_01_battle.jpg')
        img_hub_1 = _load_rgb_1280('world_boss_02_hub_s1.jpg')
        img_sortie = _load_rgb_1280('world_boss_03_sortie.jpg')
        img_victory = _load_rgb_1280('world_boss_05_victory.jpg')
        img_hub_2 = _load_rgb_1280('world_boss_06_hub_s2.jpg')
        img_sortie_s5 = _load_rgb_1280('world_boss_07_sortie_s5.jpg')

        task = self._make_task(img_battle)
        self.assertEqual(LostswordUI.ui_get_current_page(task, skip_first_screenshot=True), page_battle)
        card_pos = task.battle_find_card(WORLD_BOSS_CARD)
        self.assertIsNotNone(card_pos)
        self.assertGreater(card_pos[0], 450)

        task.device.image = img_hub_1
        self.assertEqual(
            LostswordUI.ui_get_current_page(task, skip_first_screenshot=True),
            page_lostsword_world_boss,
        )
        self.assertEqual(task.world_boss_active_stage(), 1)
        self.assertTrue(task.appear(WORLD_BOSS_ENTER, offset=30))
        self.assertFalse(task.appear(WORLD_BOSS_CHALLENGE, offset=30))

        # Both stage 1 and stage 5 sortie screens share `| 现状` and must classify
        # before `page_copy_stage` and `page_boss`.
        for sortie_img in (img_sortie, img_sortie_s5):
            task.device.image = sortie_img
            self.assertTrue(task.appear(BOSS_BTN_TEAM, offset=30))
            detected = LostswordUI.ui_get_current_page(task, skip_first_screenshot=True)
            self.assertEqual(detected, page_lostsword_world_boss_sortie)
            self.assertNotIn(detected, (page_boss, page_copy_stage))
            self.assertTrue(task.appear(WORLD_BOSS_SORTIE_CHECK, offset=30))
            self.assertTrue(task.appear(WORLD_BOSS_CHALLENGE, offset=30))
            self.assertFalse(task.appear(WORLD_BOSS_ENTER, offset=30))

        task.device.image = img_victory
        self.assertTrue(task.appear(BOSS_VICTORY, offset=30))

        task.device.image = img_hub_2
        self.assertEqual(
            LostswordUI.ui_get_current_page(task, skip_first_screenshot=True),
            page_lostsword_world_boss,
        )
        self.assertEqual(task.world_boss_active_stage(), 2)

    def test_fight_once_from_sortie_to_hub_victory(self):
        img_sortie = _load_rgb_1280('world_boss_03_sortie.jpg')
        img_combat = _load_rgb_1280('world_boss_04_combat.jpg')
        img_victory = _load_rgb_1280('world_boss_05_victory.jpg')
        img_hub_2 = _load_rgb_1280('world_boss_06_hub_s2.jpg')

        frames = [img_sortie, img_combat, img_combat, img_combat, img_victory, img_hub_2]
        task = self._make_task(img_sortie, frames=frames)
        outcome = task.world_boss_fight_once(timeout=60)
        self.assertEqual(outcome, 'victory')
        clicks = self._clicks(task)
        self.assertIn(WORLD_BOSS_CHALLENGE.name, clicks)
        self.assertIn(BOSS_RESULT_TAP.name, clicks)
        self.assertGreaterEqual(task.device.stuck_record_clear.call_count, 3)

    def test_run_clears_all_five_stages_and_delays_weekly(self):
        img_hub_1 = _load_rgb_1280('world_boss_02_hub_s1.jpg')
        task = self._make_task(img_hub_1)
        stages = iter([1, 2, 2, 3, 3, 4, 4, 5, 5])
        task.world_boss_goto_page = Mock()
        task.wait_until_appear = Mock(return_value=True)
        task.appear = Mock(side_effect=lambda btn, **kw: btn == WORLD_BOSS_ENTER)
        task.world_boss_active_stage = Mock(side_effect=lambda: next(stages, None))
        task.world_boss_enter_sortie = Mock(return_value='sortie')
        task.world_boss_fight_once = Mock(return_value='victory')
        task.ui_goto_main = Mock()
        task.delay_next_week = Mock()

        task.run()

        self.assertEqual(task.world_boss_fight_once.call_count, 5)
        task.ui_goto_main.assert_called_once()
        task.delay_next_week.assert_called_once_with(label='World boss next reset')

    def test_run_stops_immediately_on_explicit_defeat(self):
        img_hub_1 = _load_rgb_1280('world_boss_02_hub_s1.jpg')
        task = self._make_task(img_hub_1)
        stages = iter([1, 2, 2])
        outcomes = iter(['victory', 'defeat'])
        task.world_boss_goto_page = Mock()
        task.wait_until_appear = Mock(return_value=True)
        task.appear = Mock(side_effect=lambda btn, **kw: btn == WORLD_BOSS_ENTER)
        task.world_boss_active_stage = Mock(side_effect=lambda: next(stages))
        task.world_boss_enter_sortie = Mock(return_value='sortie')
        task.world_boss_fight_once = Mock(side_effect=lambda: next(outcomes))
        task.ui_goto_main = Mock()
        task.delay_next_week = Mock()

        task.run()

        self.assertEqual(task.world_boss_fight_once.call_count, 2)
        task.ui_goto_main.assert_called_once()
        task.delay_next_week.assert_called_once_with(label='World boss next reset')

    def test_run_stops_when_stage_does_not_advance(self):
        img_hub_1 = _load_rgb_1280('world_boss_02_hub_s1.jpg')
        task = self._make_task(img_hub_1)
        stages = iter([2, 2])
        task.world_boss_goto_page = Mock()
        task.wait_until_appear = Mock(return_value=True)
        task.appear = Mock(side_effect=lambda btn, **kw: btn == WORLD_BOSS_ENTER)
        task.world_boss_active_stage = Mock(side_effect=lambda: next(stages))
        task.world_boss_enter_sortie = Mock(return_value='sortie')
        task.world_boss_fight_once = Mock(return_value='returned')
        task.ui_goto_main = Mock()
        task.delay_next_week = Mock()

        task.run()

        self.assertEqual(task.world_boss_fight_once.call_count, 1)
        task.ui_goto_main.assert_called_once()
        task.delay_next_week.assert_called_once()

    def test_run_skips_when_already_cleared_or_closed(self):
        img_hub_1 = _load_rgb_1280('world_boss_02_hub_s1.jpg')
        task = self._make_task(img_hub_1)
        task.world_boss_goto_page = Mock()
        task.wait_until_appear = Mock(return_value=True)
        task.appear = Mock(return_value=False)
        task.world_boss_active_stage = Mock(return_value=None)
        task.world_boss_fight_once = Mock()
        task.ui_goto_main = Mock()
        task.delay_next_week = Mock()

        task.run()
        task.world_boss_fight_once.assert_not_called()
        task.ui_goto_main.assert_called_once()
        task.delay_next_week.assert_called_once()

        task2 = self._make_task(img_hub_1)
        task2.world_boss_goto_page = Mock()
        task2.wait_until_appear = Mock(return_value=True)
        task2.appear = Mock(side_effect=lambda btn, **kw: btn == WORLD_BOSS_ENTER)
        task2.world_boss_active_stage = Mock(return_value=1)
        task2.world_boss_enter_sortie = Mock(return_value='closed')
        task2.world_boss_fight_once = Mock()
        task2.ui_goto_main = Mock()
        task2.delay_next_week = Mock()

        task2.run()
        task2.world_boss_fight_once.assert_not_called()
        task2.ui_goto_main.assert_called_once()
        task2.delay_next_week.assert_called_once()


if __name__ == '__main__':
    unittest.main()
