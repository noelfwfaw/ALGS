"""Offline regressions for the Lostsword daily roulette task."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from module.base.utils import load_image
from module.config import server
from module.exception import TaskFailed

_IMPORT_SERVER = server.server
try:
    server.set_server('lostsword')
    from module.lostsword.assets import (
        ACTIVITY_TITLE, ARENA_BTN_CLOSE, MENU_BTN_ACTIVITY, REWARD_POPUP_TITLE,
        ROULETTE_PUSH, ROULETTE_TAB, ROULETTE_TITLE,
    )
    from module.lostsword.lostsword_ui import (
        LostswordUI, page_lostsword_activity, page_lostsword_roulette,
        page_main, page_menu,
    )
    from module.lostsword.roulette import (
        ROULETTE_FREE_COUNT, ROULETTE_TICKET_COUNT, LostswordRoulette,
    )
finally:
    server.set_server(_IMPORT_SERVER)

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'dev_tools/fixtures/lostsword'
MENU_SHOT = SHOTS / 'roulette_menu.png'
ROULETTE_SHOT = SHOTS / 'roulette_free.png'
PAID_ROULETTE_SHOT = SHOTS / 'roulette_paid.png'
BINGO_SHOT = SHOTS / 'roulette_bingo.png'
BUTTONS = (ACTIVITY_TITLE, ARENA_BTN_CLOSE, MENU_BTN_ACTIVITY,
           REWARD_POPUP_TITLE, ROULETTE_PUSH, ROULETTE_TAB, ROULETTE_TITLE)


class LostswordRouletteTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('lostsword')
        for button in BUTTONS:
            button.clear_offset()
            self.addCleanup(button.clear_offset)

    def _task(self, image=None):
        task = LostswordRoulette.__new__(LostswordRoulette)
        task.device = SimpleNamespace(image=image, stuck_record_clear=Mock(),
                                      stuck_record_add=Mock(), adb_shell=Mock())
        task.config = Mock()
        return task

    def _run_task(self, *frames):
        task = self._task()
        task.ui_goto = Mock()
        task.ui_goto_main = Mock()

        def loop(timeout):
            for image in frames:
                task.device.image = image
                yield image

        task.loop = Mock(side_effect=loop)
        task.roulette_read_count = Mock(return_value=0)
        task.roulette_spin_once = Mock(return_value=True)
        return task

    def test_real_roulette_assets_match_the_measured_pages(self):
        menu = load_image(MENU_SHOT)
        roulette = load_image(ROULETTE_SHOT)
        self.assertTrue(MENU_BTN_ACTIVITY.match(menu, offset=20))
        for button in (ACTIVITY_TITLE, ROULETTE_TITLE, ROULETTE_PUSH, ARENA_BTN_CLOSE):
            with self.subTest(button=button.name):
                self.assertTrue(button.match(roulette, offset=20))
        paid = load_image(PAID_ROULETTE_SHOT)
        self.assertTrue(ROULETTE_PUSH.match(paid, offset=20))

    def test_real_ocr_reads_one_free_spin_and_five_tickets(self):
        image = load_image(ROULETTE_SHOT)
        task = self._task(image)
        task.loop = Mock(side_effect=lambda timeout: iter([image, image]))

        self.assertEqual(task.roulette_read_count(
            ROULETTE_FREE_COUNT, (235, 235, 235), 'ROULETTE_FREE_COUNT'), 1)
        self.assertEqual(task.roulette_read_count(
            ROULETTE_TICKET_COUNT, (240, 230, 210), 'ROULETTE_TICKET_COUNT'), 5)

    def test_count_requires_two_stable_frames_and_rejects_unstable_zero(self):
        task = self._task(load_image(PAID_ROULETTE_SHOT))
        digit = Mock()
        digit.ocr.side_effect = [1, 0, 1]
        task.loop = Mock(return_value=iter([None, None, None]))
        with patch('module.ocr.ocr.Digit', return_value=digit):
            self.assertIsNone(task.roulette_read_count((0, 0, 1, 1), (1, 1, 1), 'TEST'))

        digit.ocr.side_effect = [0, 0]
        task.loop = Mock(return_value=iter([None, None]))
        with patch('module.ocr.ocr.Digit', return_value=digit):
            self.assertEqual(task.roulette_read_count((0, 0, 1, 1), (1, 1, 1), 'TEST'), 0)

    def test_free_counter_waits_for_the_matching_push_layout(self):
        task = self._task(load_image(ROULETTE_SHOT))
        task.loop = Mock(return_value=range(4))
        with patch('module.ocr.ocr.Digit') as digit:
            digit.return_value.ocr.side_effect = [0, 0, 1, 1]
            self.assertEqual(task.roulette_read_count(ROULETTE_FREE_COUNT, (235, 235, 235), 'FREE'), 1)
            task.device.image = load_image(PAID_ROULETTE_SHOT)
            digit.return_value.ocr.side_effect = [1, 1, 0, 0]
            self.assertEqual(task.roulette_read_count(ROULETTE_FREE_COUNT, (235, 235, 235), 'FREE'), 0)

    def test_ticket_refresh_waits_for_two_lower_readings_without_spinning_again(self):
        task = self._task(load_image(PAID_ROULETTE_SHOT))
        task.loop = Mock(return_value=range(6))
        with patch('module.ocr.ocr.Digit') as digit:
            digit.return_value.ocr.side_effect = [2, 2, 0, 2, 1, 1]
            self.assertEqual(task.roulette_read_count(ROULETTE_TICKET_COUNT, (240, 230, 210), 'T', before=2), 1)
            digit.return_value.ocr.side_effect = [2] * 6
            self.assertIsNone(task.roulette_read_count(ROULETTE_TICKET_COUNT, (240, 230, 210), 'T', before=2))
        task.device.adb_shell.assert_not_called()

    def test_spin_waits_for_reward_and_settled_roulette(self):
        task = self._task()
        task.loop = Mock(return_value=iter([None]))
        task.appear = Mock(return_value=True)
        task.tap_asset = Mock()
        task.handle_reward_popup = Mock(return_value=True)
        task.wait_overlay_settle = Mock(return_value=True)

        self.assertTrue(task.roulette_spin_once())
        task.tap_asset.assert_called_once_with(ROULETTE_PUSH)
        task.handle_reward_popup.assert_called_once_with(timeout=8)
        task.wait_overlay_settle.assert_called_once_with(ROULETTE_PUSH, timeout=8)
        task.device.stuck_record_clear.assert_called_once_with()

    def test_spin_does_not_tap_without_push_or_ignore_missing_reward(self):
        task = self._task()
        task.tap_asset = Mock()
        task.appear = Mock(return_value=False)
        self.assertFalse(task.roulette_spin_once())
        task.tap_asset.assert_not_called()

        task.appear = Mock(side_effect=[True, False, False])
        task.tap_asset = Mock()
        task.loop = Mock(return_value=iter([None, None]))
        task.handle_reward_popup = Mock()
        self.assertFalse(task.roulette_spin_once())
        task.handle_reward_popup.assert_not_called()

    def test_free_spin_then_every_ticket_is_spent(self):
        task = self._run_task(load_image(ROULETTE_SHOT))
        task.roulette_read_count.side_effect = [1, 2, 1, 0]

        task.run()

        task.ui_goto.assert_called_once_with(page_lostsword_activity)
        self.assertEqual(task.roulette_spin_once.call_count, 3)
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_already_on_old_roulette_page_finishes_without_tapping(self):
        task = self._run_task(load_image(ROULETTE_SHOT))

        task.run()

        task.device.adb_shell.assert_not_called()
        task.roulette_spin_once.assert_not_called()
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_bingo_taps_roulette_at_466_then_reads_on_the_roulette_page(self):
        bingo = load_image(BINGO_SHOT)
        roulette = load_image(ROULETTE_SHOT)
        task = self._run_task(bingo, bingo, roulette)

        def read_count(*args):
            self.assertIs(task.device.image, roulette)
            return 0

        task.roulette_read_count.side_effect = read_count
        self.assertTrue(ACTIVITY_TITLE.match(bingo, offset=(30, 30)))
        task.run()

        task.device.adb_shell.assert_called_once_with(['input', 'tap', '121', '466'])
        self.assertEqual(task.roulette_read_count.call_count, 2)
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_roulette_entry_search_also_covers_the_old_height(self):
        bingo = load_image(BINGO_SHOT)
        x1, y1, x2, y2 = ROULETTE_TAB.area
        bingo[287:311, x1:x2] = bingo[y1:y2, x1:x2]
        bingo[y1:y2, x1:x2] = 0
        task = self._run_task(bingo, load_image(ROULETTE_SHOT))

        task.run()

        task.device.adb_shell.assert_called_once_with(['input', 'tap', '121', '299'])

    def test_entry_clicked_but_page_stays_on_bingo_schedules_retry(self):
        bingo = load_image(BINGO_SHOT)
        task = self._run_task(bingo, bingo, bingo)

        with self.assertRaisesRegex(TaskFailed, 'Roulette page did not open'):
            task.run()

        task.device.adb_shell.assert_called_once_with(['input', 'tap', '121', '466'])
        task.roulette_read_count.assert_not_called()
        task.roulette_spin_once.assert_not_called()
        task.config.task_delay.assert_called_once_with(success=False)

    def test_missing_entry_schedules_retry_without_clicks_or_ocr(self):
        bingo = load_image(BINGO_SHOT)
        x1, y1, x2, y2 = ROULETTE_TAB.area
        bingo[y1:y2, x1:x2] = 0
        task = self._run_task(bingo, bingo)

        with self.assertRaisesRegex(TaskFailed, 'Roulette tab not found'):
            task.run()

        task.device.adb_shell.assert_not_called()
        task.roulette_read_count.assert_not_called()
        task.roulette_spin_once.assert_not_called()
        task.config.task_delay.assert_called_once_with(success=False)

    def test_unreadable_or_undecreased_ticket_count_fails_the_task(self):
        for readings in ([None], [0, 1, 1]):
            with self.subTest(readings=readings):
                task = self._run_task(load_image(ROULETTE_SHOT))
                task.roulette_read_count.side_effect = readings

                with self.assertRaises(TaskFailed):
                    task.run()
                task.config.task_delay.assert_called_once_with(success=False)
                task.ui_goto_main.assert_not_called()

    def test_page_graph_and_specificity_cover_the_activity_centre(self):
        self.assertIs(page_menu.links[page_lostsword_activity], MENU_BTN_ACTIVITY)
        self.assertNotIn(page_lostsword_roulette, page_lostsword_activity.links)
        self.assertIs(page_lostsword_roulette.check_button, ROULETTE_TITLE)
        self.assertIs(page_lostsword_activity.links[page_menu], ARENA_BTN_CLOSE)
        self.assertIs(page_lostsword_roulette.links[page_menu], ARENA_BTN_CLOSE)
        pages = LostswordUI.pages
        self.assertLess(pages.index(page_lostsword_roulette),
                        pages.index(page_lostsword_activity))
        self.assertLess(pages.index(page_lostsword_activity), pages.index(page_menu))
        self.assertIn(page_main, pages)

    def test_task_scheduler_and_translations_are_wired(self):
        task_yaml = (ROOT / 'module/config/argument/task.yaml').read_text(encoding='utf-8')
        priority = (ROOT / 'module/config/config_manual.py').read_text(encoding='utf-8')
        wrappers = (ROOT / 'algs.py').read_text(encoding='utf-8')
        self.assertIn('    LostswordRoulette:\n      - Scheduler\n', task_yaml)
        self.assertIn('> LostswordTask > LostswordRoulette >', priority)
        self.assertLess(priority.index('LostswordRoulette'), priority.index('LostswordPass'))
        self.assertIn('def lostsword_roulette(self):', wrappers)
        for language in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            with self.subTest(language=language):
                import json
                path = ROOT / 'module/config/i18n' / (language + '.json')
                data = json.loads(path.read_text(encoding='utf-8'))
                self.assertIn('LostswordRoulette', data['Task'])


if __name__ == '__main__':
    unittest.main()
