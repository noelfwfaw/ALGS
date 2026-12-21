import unittest
from itertools import count
from pathlib import Path
from unittest.mock import Mock, call, patch

import cv2
import numpy as np

from module.base.utils import load_image
from module.config import server
from module.exception import TaskFailed


FIXTURES = Path(__file__).parent / 'fixtures' / 'resonance' / 'battle_pass'


def fixture(name):
    return load_image(str(FIXTURES / (name + '.png')))


def frame_with(*buttons):
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    for button in buttons:
        frame += load_image(button.file)
    return frame


def with_claim(frame, button, brightness=1):
    frame = frame.copy()
    x1, y1, x2, y2 = button.area
    crop = load_image(button.file)[y1:y2, x1:x2]
    frame[y1:y2, x1:x2] = crop * brightness
    return frame


class TestResonancePass(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def make_task(self, image):
        from module.resonance.battle_pass import ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        task.interval_timer = {}
        task.device = Mock(image=image)
        task.config = Mock()
        task.ui_ensure = Mock()
        task.ui_goto_main = Mock()
        return task

    def test_low_quality_book_selection(self):
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        task = self.make_task(frame)
        for index in range(3):
            frame[110:348, :210] = fixture('low_selected_%d' % (index + 1))
            self.assertEqual(task.selected_book(), index)
        frame[110:186, :210] = fixture('low_selected_1')[:76]
        self.assertIsNone(task.selected_book())

        for name, index in (('two_books_first', 0), ('three_books_first', 0), ('two_books_second', 1)):
            for size in ((960, 540), (640, 360)):
                small = cv2.resize(fixture(name), size, interpolation=cv2.INTER_AREA)
                frame[:] = cv2.resize(small, (1280, 720))
                self.assertEqual(task.selected_book(), index, (name, size))

    def test_real_reward_layouts(self):
        from module.resonance.assets import PASS_REWARDS_SELECTED
        from module.resonance.battle_pass import BOOKS
        from module.resonance.page import page_main, page_resonance_pass

        for name, available, selected in (
            ('three_books_first', [True, True, True], 0),
            ('two_books_first', [True, True, False], 0),
            ('two_books_second', [True, True, False], 1),
        ):
            with self.subTest(name=name):
                task = self.make_task(fixture(name))
                self.assertIs(task._pass_view(), PASS_REWARDS_SELECTED)
                self.assertTrue(task.ui_page_appear(page_resonance_pass))
                self.assertIn(page_resonance_pass, task.pages)
                self.assertIn(page_resonance_pass, page_main.links)
                self.assertEqual([task.book_available(i) for i in range(len(BOOKS))], available)
                self.assertEqual(task.selected_book(), selected)
        for book in BOOKS:
            x1, y1, x2, y2 = book.area
            bx1, by1, bx2, by2 = book.button
            self.assertTrue(x1 <= bx1 < bx2 <= x2 and y1 <= by1 < by2 <= y2)

    def test_single_book_and_flat_frames(self):
        from module.resonance.battle_pass import BOOKS

        task = self.make_task(fixture('two_books_first'))
        task.device.image[192:350, :210] = 0
        self.assertEqual([task.book_available(i) for i in range(len(BOOKS))], [True, False, False])
        self.assertEqual(task.selected_book(), 0)
        for color in (0, 255):
            task.device.image[:] = color
            self.assertFalse(any(task.book_available(i) for i in range(len(BOOKS))))
            self.assertIsNone(task.selected_book())

    def test_three_book_run_with_tab_and_reward_transitions(self):
        from module.resonance import assets
        from module.resonance.battle_pass import BOOKS

        first = fixture('three_books_first')
        rewards = [first, first.copy(), first.copy()]
        for index, top in ((1, 194), (2, 269)):
            frame = rewards[index]
            frame[115:193, :208] = fixture('two_books_second')[115:193, :208]
            frame[top:top + 3, 24:180] = 255
            frame[top + 2:top + 70, 22:25] = 255
        daily = frame_with(assets.DAILY_HOME, assets.PASS_TASKS_SELECTED, assets.PASS_REWARDS_TAB,
                           assets.PASS_DAILY_SELECTED, assets.PASS_WEEKLY_TAB)
        weekly = frame_with(assets.DAILY_HOME, assets.PASS_TASKS_SELECTED, assets.PASS_REWARDS_TAB,
                            assets.PASS_WEEKLY_SELECTED, assets.PASS_DAILY_TAB)
        popup = frame_with(assets.LOGIN_REWARD)
        task = self.make_task(daily)
        for index, frame in enumerate(rewards):
            task.device.image = frame
            self.assertEqual(task.selected_book(), index)
        task.device.image = daily
        book = 0
        in_weekly = False
        after_popup = None

        def click(button):
            nonlocal book, in_weekly, after_popup
            if button in BOOKS:
                book = BOOKS.index(button)
                task.device.image = rewards[book]
            elif button is assets.PASS_TASKS_TAB:
                in_weekly = False
                after_popup = daily
                task.device.image = with_claim(daily, assets.PASS_CLAIM_ALL)
            elif button is assets.PASS_WEEKLY_TAB:
                in_weekly = True
                after_popup = weekly
                task.device.image = with_claim(weekly, assets.PASS_CLAIM_ALL)
            elif button is assets.PASS_REWARDS_TAB:
                after_popup = rewards[book]
                task.device.image = with_claim(rewards[book], assets.PASS_CLAIM_ALL) if in_weekly else rewards[book]
                in_weekly = False
            elif button is assets.PASS_CLAIM_ALL:
                task.device.image = popup
            elif button is assets.LOGIN_REWARD:
                task.device.image = after_popup
            else:
                self.fail(f'Unexpected click {button}')

        task.device.click.side_effect = click
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            task.run()
        claim_calls = [call(assets.PASS_CLAIM_ALL), call(assets.LOGIN_REWARD)]
        per_book = [
            call(assets.PASS_TASKS_TAB), *claim_calls,
            call(assets.PASS_WEEKLY_TAB), *claim_calls,
            call(assets.PASS_REWARDS_TAB), *claim_calls,
        ]
        self.assertEqual(task.device.click.call_args_list, [
            call(assets.PASS_REWARDS_TAB), *per_book, call(BOOKS[1]), *per_book, call(BOOKS[2]), *per_book,
        ])
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_single_book_without_border_must_confirm_selection(self):
        from module.resonance.battle_pass import BOOKS

        task = self.make_task(fixture('two_books_first'))
        task.device.image[192:350, :210] = 0
        task.selected_book = Mock(return_value=None)
        task.claim_book = Mock()
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            with self.assertRaisesRegex(TaskFailed, 'book 1 could not be selected'):
                task.run()
        self.assertIn(call(BOOKS[0]), task.device.click.call_args_list)
        self.assertEqual({clicked[0][0] for clicked in task.device.click.call_args_list}, {BOOKS[0]})
        task.claim_book.assert_not_called()
        task.ui_goto_main.assert_not_called()
        task.config.task_delay.assert_called_once_with(success=False)

    def test_book_list_must_settle_before_use(self):
        task = self.make_task(fixture('two_books_first'))
        latest = fixture('three_books_first')
        frames = iter([latest, latest])

        def screenshot():
            task.device.image = next(frames)

        task.device.screenshot.side_effect = screenshot
        with patch('module.base.timer.time', side_effect=count(100, 0.2)):
            self.assertEqual(task._detect_books(), [0, 1, 2])
        self.assertEqual(task.device.screenshot.call_count, 2)

    def test_unrecognized_overlay_blocks_book_tab_and_claim_clicks(self):
        from module.resonance import assets

        frame = with_claim(fixture('three_books_first'), assets.PASS_CLAIM_ALL)
        dimmed = (frame * 0.55).astype(np.uint8)
        self.assertTrue(assets.PASS_CLAIM_ALL.match(dimmed, offset=(5, 5)))
        self.assertTrue(assets.PASS_REWARDS_SELECTED.match(dimmed, offset=(5, 5)))
        task = self.make_task(dimmed)
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            self.assertFalse(task.open_book(2))
            with self.assertRaises(TaskFailed):
                task.select_view(assets.PASS_TASKS_TAB, assets.PASS_TASKS_SELECTED)
            with self.assertRaises(TaskFailed):
                task.claim_view(assets.PASS_REWARDS_SELECTED, book=0)
        task.device.click.assert_not_called()

    def test_dim_claim_is_skipped_and_wrong_book_is_rejected(self):
        from module.resonance import assets

        frame = with_claim(fixture('three_books_first'), assets.PASS_CLAIM_ALL, brightness=0.6)
        task = self.make_task(frame)
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            task.claim_view(assets.PASS_REWARDS_SELECTED, book=0)
        task.device.image = with_claim(fixture('three_books_first'), assets.PASS_CLAIM_ALL)
        with patch('module.base.timer.time', side_effect=count(500, 0.5)):
            with self.assertRaises(TaskFailed):
                task.claim_view(assets.PASS_REWARDS_SELECTED, book=2)
        task.device.click.assert_not_called()
