"""Offline regressions for Lost Sword's slime race (LostswordSlime) task."""

import datetime
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from module.config import server
from module.exception import TaskFailed

_IMPORT_SERVER = server.server
try:
    server.set_server('lostsword')
    from module.lostsword.assets import (  # noqa: E402
        AFFECTION_TAP,
        MAIN_BTN_VILLAGE,
        MENU_BTN_LOBBY,
        REWARD_POPUP_TITLE,
        SLIME_BET_CLOSE,
        SLIME_BET_CONFIRM_OK,
        SLIME_BET_CONFIRM_TITLE,
        SLIME_BET_ROW1_MAX,
        SLIME_BET_SELECT,
        SLIME_BET_TITLE,
        SLIME_EXIT_BTN,
        SLIME_EXIT_CONFIRM,
        SLIME_EXIT_TITLE,
        SLIME_GUIDE_TAG,
        SLIME_RACE_TALK,
        SLIME_RESULT_CLOSE,
        SLIME_RESULT_TITLE,
        SLIME_VILLAGE_OPTION,
        SLIME_WEEKLY_DONE,
        VILLAGE_BTN_MENU,
        VILLAGE_BTN_TALK,
    )
    from module.lostsword.lostsword_ui import LostswordUI  # noqa: E402
    from module.lostsword.page import (  # noqa: E402
        page_main,
        page_menu,
        page_slime_bet,
        page_slime_bet_confirm,
        page_slime_exit_confirm,
        page_slime_race,
        page_slime_result,
        page_village,
        page_village_menu,
    )
    from module.lostsword.slime import (  # noqa: E402
        SLIME_BET_ROW1_AMOUNT_AREA,
        SLIME_BET_TICKETS_AREA,
        LostswordSlime,
    )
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


class TestLostswordSlime(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('lostsword')
        self.now = [1000.0]
        clock = patch('module.base.timer.time', side_effect=lambda: self.now[0])
        clock.start()
        self.addCleanup(clock.stop)

    def _make_slime(self, image, frames=None):
        task = LostswordSlime.__new__(LostswordSlime)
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
            drag=Mock(),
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

    def test_real_screenshots_classify_pages_and_ocr(self):
        expected_pages = (
            ('slime_01_main.jpg', page_main),
            ('slime_02_village_spawn.jpg', page_village),
            ('slime_03_village_wall.jpg', page_village),
            ('slime_04_race_idle.jpg', page_slime_race),
            ('slime_05_bet_zero.jpg', page_slime_bet),
            ('slime_06_bet_selected.jpg', page_slime_bet),
            ('slime_07_bet_confirm.jpg', page_slime_bet_confirm),
            ('slime_08_race_betted.jpg', page_slime_race),
            ('slime_10_result.jpg', page_slime_result),
            ('slime_11_race_announced.jpg', page_slime_race),
            ('slime_12_exit_confirm.jpg', page_slime_exit_confirm),
            ('slime_13_village_menu.jpg', page_village_menu),
        )
        for filename, page in expected_pages:
            path = os.path.join(SHOTS, filename)
            if not os.path.isfile(path):
                self.skipTest(f'{filename} is missing')
            with self.subTest(filename=filename):
                img = _load_rgb_1280(filename)
                task = self._make_slime(img)
                self.assertIs(task.ui_get_current_page(skip_first_screenshot=True), page)

        spawn = _load_rgb_1280('slime_02_village_spawn.jpg')
        wall = _load_rgb_1280('slime_03_village_wall.jpg')
        race = _load_rgb_1280('slime_04_race_idle.jpg')
        bet_zero = _load_rgb_1280('slime_05_bet_zero.jpg')
        option = _load_rgb_1280('slime_14_village_option.jpg')
        weekly_done = _load_rgb_1280('slime_15_weekly_done.jpg')
        self.assertFalse(SLIME_GUIDE_TAG.match(spawn, offset=(80, 40)))
        self.assertTrue(SLIME_GUIDE_TAG.match(wall, offset=(80, 40)))
        self.assertTrue(SLIME_VILLAGE_OPTION.match(option, offset=(120, 40)))
        self.assertFalse(SLIME_VILLAGE_OPTION.match(spawn, offset=(120, 40)))
        self.assertFalse(SLIME_VILLAGE_OPTION.match(wall, offset=(120, 40)))
        self.assertFalse(SLIME_VILLAGE_OPTION.match(race, offset=(120, 40)))
        self.assertTrue(SLIME_WEEKLY_DONE.match(weekly_done, offset=30))
        self.assertTrue(AFFECTION_TAP.match(weekly_done, offset=30))
        self.assertFalse(SLIME_WEEKLY_DONE.match(race, offset=30))
        self.assertFalse(SLIME_WEEKLY_DONE.match(bet_zero, offset=30))
        self.assertFalse(SLIME_WEEKLY_DONE.match(option, offset=30))

        bet_sel = _load_rgb_1280('slime_06_bet_selected.jpg')
        self.assertEqual(LostswordSlime.slime_read_int(bet_zero, SLIME_BET_TICKETS_AREA), 7)
        self.assertEqual(LostswordSlime.slime_read_int(bet_sel, SLIME_BET_TICKETS_AREA), 7)
        self.assertEqual(LostswordSlime.slime_read_int(bet_sel, SLIME_BET_ROW1_AMOUNT_AREA), 7)
        self.assertIn('投注', LostswordSlime.slime_read_status(_load_rgb_1280('slime_04_race_idle.jpg')))
        self.assertIn('投注', LostswordSlime.slime_read_status(_load_rgb_1280('slime_08_race_betted.jpg')))
        self.assertIn('结果', LostswordSlime.slime_read_status(_load_rgb_1280('slime_11_race_announced.jpg')))

    def test_page_graph_order_and_links(self):
        pages = LostswordUI.pages
        self.assertLess(pages.index(page_slime_bet_confirm), pages.index(page_slime_race))
        self.assertLess(pages.index(page_slime_bet), pages.index(page_slime_race))
        self.assertLess(pages.index(page_slime_result), pages.index(page_slime_race))
        self.assertLess(pages.index(page_slime_exit_confirm), pages.index(page_slime_race))
        self.assertLess(pages.index(page_village_menu), pages.index(page_menu))
        self.assertLess(pages.index(page_village), pages.index(page_main))

        self.assertIs(page_main.links[page_village], MAIN_BTN_VILLAGE)
        self.assertIs(page_village.links[page_village_menu], VILLAGE_BTN_MENU)
        self.assertIs(page_village_menu.links[page_main], MENU_BTN_LOBBY)
        self.assertIs(page_slime_race.links[page_slime_exit_confirm], SLIME_EXIT_BTN)
        self.assertIs(page_slime_exit_confirm.links[page_village], SLIME_EXIT_CONFIRM)

    def test_reach_guide_and_enter_race(self):
        spawn = _load_rgb_1280('slime_02_village_spawn.jpg')
        wall = _load_rgb_1280('slime_03_village_wall.jpg')
        race = _load_rgb_1280('slime_04_race_idle.jpg')

        # 2 walk-left drags: spawn -> wall (diff large), wall -> wall (diff=0 & SLIME_GUIDE_TAG -> stop), then talk -> race
        task = self._make_slime(spawn, [wall, wall, race])
        self.assertTrue(task.slime_enter_race())
        self.assertEqual(task.device.drag.call_count, 2)
        self.assertEqual(self._clicks(task), [VILLAGE_BTN_TALK.name])

    def test_enter_race_clicks_radial_slime_option(self):
        spawn = _load_rgb_1280('slime_02_village_spawn.jpg')
        wall = _load_rgb_1280('slime_03_village_wall.jpg')
        option = _load_rgb_1280('slime_14_village_option.jpg')
        race = _load_rgb_1280('slime_04_race_idle.jpg')

        # Cooldown frame on option must NOT fall through to re-click VILLAGE_BTN_TALK.
        task = self._make_slime(spawn, [wall, wall, option, option, race])
        self.assertTrue(task.slime_enter_race())
        self.assertEqual(self._clicks(task), [VILLAGE_BTN_TALK.name, SLIME_VILLAGE_OPTION.name])

    def test_full_run_bets_waits_and_exits_to_lobby(self):
        imgs = {name: _load_rgb_1280(name) for name in (
            'slime_01_main.jpg', 'slime_02_village_spawn.jpg', 'slime_03_village_wall.jpg',
            'slime_04_race_idle.jpg', 'slime_05_bet_zero.jpg', 'slime_06_bet_selected.jpg',
            'slime_07_bet_confirm.jpg', 'slime_08_race_betted.jpg', 'slime_09_reward.jpg',
            'slime_10_result.jpg', 'slime_11_race_announced.jpg', 'slime_12_exit_confirm.jpg',
            'slime_13_village_menu.jpg',
        )}
        transitions = {
            MAIN_BTN_VILLAGE.name: 'slime_02_village_spawn.jpg',
            VILLAGE_BTN_TALK.name: 'slime_04_race_idle.jpg',
            SLIME_RACE_TALK.name: 'slime_05_bet_zero.jpg',
            SLIME_BET_ROW1_MAX.name: 'slime_06_bet_selected.jpg',
            SLIME_BET_SELECT.name: 'slime_07_bet_confirm.jpg',
            SLIME_BET_CONFIRM_OK.name: 'slime_08_race_betted.jpg',
            REWARD_POPUP_TITLE.name.replace('TITLE', 'CLOSE'): 'slime_10_result.jpg',
            SLIME_RESULT_CLOSE.name: 'slime_11_race_announced.jpg',
            SLIME_EXIT_BTN.name: 'slime_12_exit_confirm.jpg',
            SLIME_EXIT_CONFIRM.name: 'slime_03_village_wall.jpg',
            VILLAGE_BTN_MENU.name: 'slime_13_village_menu.jpg',
            MENU_BTN_LOBBY.name: 'slime_01_main.jpg',
        }
        state = {'scene': 'slime_01_main.jpg', 'betted_ticks': 0}
        task = self._make_slime(imgs[state['scene']])

        def on_click(btn):
            if btn.name in transitions:
                state['scene'] = transitions[btn.name]
                task.device.image = imgs[state['scene']]

        def on_drag(*args, **kwargs):
            state['scene'] = 'slime_03_village_wall.jpg'
            task.device.image = imgs[state['scene']]

        def on_screenshot():
            self.now[0] += 0.3
            if state['scene'] == 'slime_08_race_betted.jpg':
                state['betted_ticks'] += 1
                if state['betted_ticks'] >= 5:
                    state['scene'] = 'slime_09_reward.jpg'
                    task.device.image = imgs[state['scene']]
            return task.device.image

        task.device.click.side_effect = on_click
        task.device.drag.side_effect = on_drag
        task.device.screenshot.side_effect = on_screenshot
        task.run()

        clicks = self._clicks(task)
        for expected in (
            MAIN_BTN_VILLAGE.name,
            VILLAGE_BTN_TALK.name,
            SLIME_RACE_TALK.name,
            SLIME_BET_ROW1_MAX.name,
            SLIME_BET_SELECT.name,
            SLIME_BET_CONFIRM_OK.name,
            REWARD_POPUP_TITLE.name.replace('TITLE', 'CLOSE'),
            SLIME_RESULT_CLOSE.name,
            SLIME_EXIT_BTN.name,
            SLIME_EXIT_CONFIRM.name,
            VILLAGE_BTN_MENU.name,
            MENU_BTN_LOBBY.name,
        ):
            self.assertIn(expected, clicks)
        self.assertIs(task.device.image, imgs['slime_01_main.jpg'])
        task.config.task_delay.assert_called_once()
        target = task.config.task_delay.call_args[1]['target']
        self.assertIsInstance(target, datetime.datetime)
        self.assertEqual((target.weekday(), target.hour, target.minute), (0, 0, 0))

    def test_zero_tickets_skips_bet_and_exits_to_lobby(self):
        bet_zero = _load_rgb_1280('slime_05_bet_zero.jpg')
        race_idle = _load_rgb_1280('slime_04_race_idle.jpg')
        task = self._make_slime(bet_zero, [race_idle, race_idle, race_idle])
        task.ui_ensure = Mock()
        task.slime_enter_race = Mock(return_value=True)
        task.slime_open_bet_dialog = Mock(return_value=True)
        task.slime_read_int = Mock(return_value=0)
        task.slime_wait_race_finish = Mock()
        task.ui_goto_main = Mock()

        task.run()

        self.assertIn(SLIME_BET_CLOSE.name, self._clicks(task))
        self.assertNotIn(SLIME_BET_CONFIRM_OK.name, self._clicks(task))
        task.slime_wait_race_finish.assert_not_called()
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once()
        target = task.config.task_delay.call_args[1]['target']
        self.assertEqual((target.weekday(), target.hour, target.minute), (0, 0, 0))

    def test_weekly_done_dialogue_dismisses_exits_and_delays_next_week(self):
        race_idle = _load_rgb_1280('slime_04_race_idle.jpg')
        weekly_done = _load_rgb_1280('slime_15_weekly_done.jpg')
        state = {'scene': 'race'}
        task = self._make_slime(race_idle)
        task.ui_ensure = Mock()
        task.slime_enter_race = Mock(return_value=True)
        task.slime_wait_race_finish = Mock()
        task.ui_goto_main = Mock()

        def on_click(btn):
            if btn.name == SLIME_RACE_TALK.name:
                state['scene'] = 'done'
                task.device.image = weekly_done
            elif btn.name == AFFECTION_TAP.name:
                state['scene'] = 'race'
                task.device.image = race_idle

        task.device.click.side_effect = on_click
        task.run()

        clicks = self._clicks(task)
        self.assertIn(SLIME_RACE_TALK.name, clicks)
        self.assertIn(AFFECTION_TAP.name, clicks)
        self.assertNotIn(SLIME_BET_SELECT.name, clicks)
        task.slime_wait_race_finish.assert_not_called()
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once()
        target = task.config.task_delay.call_args[1]['target']
        self.assertEqual((target.weekday(), target.hour, target.minute), (0, 0, 0))

    def test_weekly_done_dialogue_waits_for_typewriter_animation(self):
        race_idle = _load_rgb_1280('slime_04_race_idle.jpg')
        weekly_done = _load_rgb_1280('slime_15_weekly_done.jpg')
        # Simulate typewriter frame 0: arrow is visible but dialogue line is still empty.
        typing = weekly_done.copy()
        typing[600:645, 40:600] = 0

        frames = [typing, typing, weekly_done, weekly_done]
        task = self._make_slime(typing, frames=frames)

        def on_click(btn):
            if btn.name == AFFECTION_TAP.name:
                task.device.image = race_idle

        task.device.click.side_effect = on_click
        res = task.slime_open_bet_dialog(timeout=30)
        self.assertEqual(res, 'weekly_done')
        clicks = self._clicks(task)
        self.assertIn(AFFECTION_TAP.name, clicks)
        self.assertNotIn(SLIME_RACE_TALK.name, clicks)

    def test_failures_raise_task_failed_and_delay(self):
        task = self._make_slime(_load_rgb_1280('slime_01_main.jpg'))
        task.ui_ensure = Mock()
        task.slime_enter_race = Mock(return_value=False)

        with self.assertRaises(TaskFailed):
            task.run()
        task.config.task_delay.assert_called_once_with(success=False)


if __name__ == '__main__':
    unittest.main()
