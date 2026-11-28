"""Offline tests for Promilia's no-scroll activity claiming flow."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server
from module.exception import TaskFailed


_IMPORT_SERVER = server.server
try:
    server.set_server('promilia')
    from module.promilia.activity import (ACTIVITY_BOXES, ACTIVITY_OFFSET,  # noqa: E402
                                           PromiliaActivity)
    from module.promilia.assets import (ACTIVITY_BOX_20, ACTIVITY_BOX_40,  # noqa: E402
                                         ACTIVITY_BOX_60, ACTIVITY_BOX_80,
                                         ACTIVITY_CLOSE, ACTIVITY_DAILY_ACTIVE,
                                         ACTIVITY_DAILY_TAB, ACTIVITY_ENTRY,
                                         ACTIVITY_REWARD_CLOSE,
                                         ACTIVITY_REWARD_TITLE,
                                         ACTIVITY_TASK_CLAIM,
                                         ACTIVITY_TASK_ONGOING,
                                         ACTIVITY_TASK_UPDATED,
                                         ACTIVITY_WEEKLY_ACTIVE)
    from module.promilia.page import page_activity, page_main  # noqa: E402
    from module.promilia.promilia_ui import PromiliaUI  # noqa: E402
finally:
    server.set_server(_IMPORT_SERVER)
from module.ui.page import Page  # noqa: E402


def setUpModule():
    server.set_server('promilia')
    assets = (ACTIVITY_DAILY_ACTIVE, ACTIVITY_WEEKLY_ACTIVE, ACTIVITY_DAILY_TAB,
              ACTIVITY_TASK_CLAIM, ACTIVITY_TASK_UPDATED, ACTIVITY_TASK_ONGOING,
              ACTIVITY_REWARD_TITLE, ACTIVITY_REWARD_CLOSE)
    assets += tuple(page_main.check_button) + tuple(page_activity.check_button)
    for asset in assets:
        asset.clear_offset()


def tearDownModule():
    server.set_server(_IMPORT_SERVER)


ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'dev_tools' / 'fixtures' / 'promilia'


def _load(name):
    path = SHOTS / name
    if not path.exists():
        raise FileNotFoundError(f'Missing required Promilia fixture: {path}')
    return load_image(str(path))


def _make_ui(image):
    ui = PromiliaActivity.__new__(PromiliaActivity)
    ui.config = SimpleNamespace(task_delay=MagicMock())
    ui.device = SimpleNamespace(
        image=image,
        has_cached_image=False,
        hierarchy=None,
        stuck_record_add=MagicMock(),
        stuck_record_clear=MagicMock(),
        app_is_running=MagicMock(return_value=True),
        get_orientation=MagicMock(return_value=0),
    )
    clicks = []

    def click(button, **kwargs):
        clicks.append(button)

    ui.device.click = MagicMock(side_effect=click)
    ui.device.swipe = MagicMock()
    clock = SimpleNamespace(value=0)

    def screenshot():
        clock.value += 0.1
        ui.device.has_cached_image = True
        return ui.device.image

    ui.device.screenshot = screenshot
    loop_count = [0]

    def loop(timeout=0):
        for _ in range(max(2, int(timeout / 0.1) + 1)):
            loop_count[0] += 1
            if loop_count[0] == 1:
                yield
            else:
                ui.device.stuck_record_clear()
                yield

    ui.loop = loop
    ui.interval_timer = {}
    return ui, clicks, clock


def _clear_badges(image, indices=()):
    result = image.copy()
    for index in indices:
        badge = ACTIVITY_BOXES[index][1]
        x1, y1, x2, y2 = badge
        result[y1:y2, x1:x2] = 0
    return result


def _rows(*states):
    result = _load('activity_daily_points.png')
    claim = _load('activity_daily_points.png')
    source = _load('activity_daily_boxes.png')
    y_positions = (160, 273, 386, 499)
    for y, state in zip(y_positions, states):
        patch = claim[160:202, 1115:1180] if state == 'claim' else source[y:y + 42, 1115:1180]
        result[y:y + 42, 1115:1180] = patch
    return result


def _weekly_done():
    result = _load('activity_weekly.png')
    source = _load('activity_daily_boxes.png')
    result[160:202, 1115:1180] = source[160:202, 1115:1180]
    return result


class TestPromiliaActivityRecognition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for asset in (ACTIVITY_TASK_CLAIM, ACTIVITY_TASK_UPDATED, ACTIVITY_TASK_ONGOING):
            asset.clear_offset()
            asset.ensure_template()

    def test_activity_task_states_and_claims(self):
        ui, _, _ = _make_ui(_rows('goto', 'claim', 'claim', 'ongoing'))
        states = ui.activity_task_states()

        self.assertEqual([state for _, state in states],
                         ['goto', 'claim', 'claim', 'ongoing'])
        self.assertEqual(len([area for area, state in states if state == 'claim']), 2)

    def test_real_no_claim_daily_screenshot(self):
        image = _load('activity_daily_empty_20261128.png')
        ui, clicks, _ = _make_ui(image)

        self.assertEqual([state for _, state in ui.activity_task_states()],
                         ['goto', 'ongoing', 'ongoing', 'ongoing'])
        ui.activity_claim_points(timeout=1)
        ui.activity_claim_boxes(timeout=1)
        self.assertEqual(clicks, [])


class TestPromiliaActivityTabs(unittest.TestCase):
    def test_ensure_daily_clicks_daily_tab(self):
        ui, clicks, _ = _make_ui(_load('activity_weekly.png'))

        def click(button):
            clicks.append(button)
            ui.device.image = _load('activity_daily_points.png')

        ui.device.click.side_effect = click
        self.assertTrue(ui.activity_ensure_daily(timeout=1))
        self.assertEqual([button.name for button in clicks], [ACTIVITY_DAILY_TAB.name])

    def test_ensure_weekly_clicks_fixed_tab_position(self):
        ui, clicks, _ = _make_ui(_load('activity_daily_points.png'))

        def click(button):
            clicks.append(button)
            ui.device.image = _load('activity_weekly.png')

        ui.device.click.side_effect = click
        self.assertTrue(ui.activity_ensure_weekly(timeout=1))
        self.assertEqual([button.name for button in clicks], [ACTIVITY_WEEKLY_ACTIVE.name])

    def test_close_uses_position_when_weekly_close_template_misses(self):
        ui, clicks, _ = _make_ui(_load('activity_weekly.png'))
        self.assertFalse(ui.appear(ACTIVITY_CLOSE, offset=ACTIVITY_OFFSET))

        def click(button):
            clicks.append(button)
            ui.device.image = _load('activity_world.png')

        ui.device.click.side_effect = click
        self.assertTrue(ui.activity_close(timeout=1))
        self.assertEqual([button.name for button in clicks], [ACTIVITY_CLOSE.name])


class TestPromiliaActivityClaiming(unittest.TestCase):
    def test_claims_all_visible_points_in_row_order(self):
        ui, clicks, _ = _make_ui(_rows('goto', 'claim', 'claim', 'ongoing'))

        def click(button):
            clicks.append(button)
            if button.area[1] == 273:
                ui.device.image = _rows('goto', 'goto', 'claim', 'ongoing')
            elif button.area[1] == 386:
                ui.device.image = _rows('goto', 'goto', 'goto', 'ongoing')

        ui.device.click.side_effect = click
        ui.activity_claim_points(timeout=2)

        self.assertEqual([button.area[1] for button in clicks], [273, 386])
        self.assertTrue(all(button.name == ACTIVITY_TASK_CLAIM.name for button in clicks))

    def test_retries_a_swallowed_point_click(self):
        ui, clicks, _ = _make_ui(_rows('claim', 'ongoing', 'ongoing', 'ongoing'))
        checks = [0]

        def reached():
            checks[0] += 1
            return checks[0] in (1, 3)

        ui.get_interval_timer = MagicMock(
            return_value=SimpleNamespace(reached=reached, reset=MagicMock()))

        def click(button):
            clicks.append(button)
            if len(clicks) >= 2:
                ui.device.image = _rows('goto', 'ongoing', 'ongoing', 'ongoing')

        ui.device.click.side_effect = click
        ui.activity_claim_points(timeout=2)

        self.assertEqual(len(clicks), 2)

    def test_claims_every_lit_box(self):
        ui, clicks, _ = _make_ui(_load('activity_daily_boxes.png'))

        def click(button):
            clicks.append(button)
            cleared = {ACTIVITY_BOX_20.name: (0,), ACTIVITY_BOX_40.name: (0, 1),
                       ACTIVITY_BOX_60.name: (0, 1, 2),
                       ACTIVITY_BOX_80.name: (0, 1, 2, 3)}[button.name]
            ui.device.image = _clear_badges(ui.device.image, cleared)

        ui.device.click.side_effect = click
        ui.activity_claim_boxes(timeout=2)

        self.assertEqual([button.name for button in clicks],
                         [ACTIVITY_BOX_20.name, ACTIVITY_BOX_40.name,
                          ACTIVITY_BOX_60.name, ACTIVITY_BOX_80.name])

    def test_unlit_boxes_are_not_clicked(self):
        ui, clicks, _ = _make_ui(_clear_badges(_load('activity_daily_boxes.png'), range(5)))
        ui.activity_claim_boxes(timeout=1)
        self.assertEqual(clicks, [])

    def test_weekly_points_are_claimed(self):
        ui, clicks, _ = _make_ui(_load('activity_weekly.png'))

        def click(button):
            clicks.append(button)
            ui.device.image = _weekly_done()

        ui.device.click.side_effect = click
        ui.activity_claim_points(timeout=1, weekly=True)
        self.assertEqual([button.name for button in clicks], [ACTIVITY_TASK_CLAIM.name])

    def test_timeout_is_failed_not_successful(self):
        ui, clicks, _ = _make_ui(np.zeros((720, 1280, 3), dtype=np.uint8))
        with self.assertRaises(TaskFailed):
            ui.activity_claim_points(timeout=0.2)
        self.assertEqual(clicks, [])
        ui.config.task_delay.assert_called_once_with(success=False)


class TestPromiliaActivityFullRun(unittest.TestCase):
    def test_daily_then_weekly_without_scrolling(self):
        world = _load('activity_world.png')
        daily_points = _load('activity_daily_points.png')
        daily_boxes = _load('activity_daily_boxes.png')
        weekly = _load('activity_weekly.png')
        weekly_done = _weekly_done()
        ui, clicks, _ = _make_ui(world)

        def click(button):
            clicks.append(button)
            if button.name == ACTIVITY_ENTRY.name:
                ui.device.image = daily_points
            elif button.name == ACTIVITY_TASK_CLAIM.name:
                ui.device.image = daily_boxes if ui.device.image is daily_points else weekly_done
            elif button.name in {item.name for item, _ in ACTIVITY_BOXES}:
                names = [item.name for item, _ in ACTIVITY_BOXES]
                index = names.index(button.name)
                ui.device.image = _clear_badges(ui.device.image, range(index + 1))
            elif button.name == ACTIVITY_WEEKLY_ACTIVE.name:
                ui.device.image = weekly
            elif button.name == ACTIVITY_CLOSE.name:
                ui.device.image = world

        ui.device.click.side_effect = click
        ui.activity_claim()

        names = [button.name for button in clicks]
        self.assertEqual(names, [
            ACTIVITY_ENTRY.name,
            ACTIVITY_TASK_CLAIM.name,
            ACTIVITY_BOX_20.name,
            ACTIVITY_BOX_40.name,
            ACTIVITY_BOX_60.name,
            ACTIVITY_BOX_80.name,
            ACTIVITY_WEEKLY_ACTIVE.name,
            ACTIVITY_TASK_CLAIM.name,
            ACTIVITY_CLOSE.name,
        ])
        ui.device.swipe.assert_not_called()
        ui.config.task_delay.assert_not_called()


class TestPromiliaActivityRewardPopup(unittest.TestCase):
    def test_reward_popup_requires_title_and_close_prompt(self):
        ui, clicks, _ = _make_ui(_load('activity_popup.png'))

        def click(button):
            clicks.append(button)
            ui.device.image = _load('activity_daily_points.png')

        ui.device.click.side_effect = click
        self.assertTrue(ui.handle_activity_reward())
        self.assertFalse(ui.handle_activity_reward())
        self.assertFalse(ui.handle_activity_reward())
        self.assertEqual([button.name for button in clicks], [ACTIVITY_REWARD_CLOSE.name])


class TestPromiliaActivityPageGraph(unittest.TestCase):
    def test_main_activity_graph_is_isolated_and_complete(self):
        self.assertIs(page_main.links[page_activity], ACTIVITY_ENTRY)
        self.assertIs(page_activity.links[page_main], ACTIVITY_CLOSE)
        self.assertEqual(PromiliaUI.pages, (page_main, page_activity))
        with patch.dict(Page.all_pages, {'page_main': page_main, 'page_activity': page_activity}):
            Page.init_connection(page_activity)
            self.assertIs(page_main.parent, page_activity)
            self.assertIsNone(page_activity.parent)

    def test_activity_click_boxes_stay_inside_ui_hitboxes(self):
        # Weekly tab pill: x=656..854, y=24..55
        wx1, wy1, wx2, wy2 = ACTIVITY_WEEKLY_ACTIVE._button
        self.assertGreaterEqual(wx1, 656)
        self.assertLessEqual(wx2, 854)
        self.assertGreaterEqual(wy1, 24)
        self.assertLessEqual(wy2, 55)

        # Daily tab pill: x=432..623, y=24..55
        dx1, dy1, dx2, dy2 = ACTIVITY_DAILY_TAB._button
        self.assertGreaterEqual(dx1, 432)
        self.assertLessEqual(dx2, 623)
        self.assertGreaterEqual(dy1, 24)
        self.assertLessEqual(dy2, 55)

        # Top-right close icon: x=1220..1255, y=20..55
        cx1, cy1, cx2, cy2 = ACTIVITY_CLOSE._button
        self.assertGreaterEqual(cx1, 1220)
        self.assertLessEqual(cx2, 1255)
        self.assertGreaterEqual(cy1, 20)
        self.assertLessEqual(cy2, 55)


if __name__ == '__main__':
    unittest.main()
