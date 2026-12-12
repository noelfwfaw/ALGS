import unittest
from datetime import datetime, timedelta
from itertools import count
from pathlib import Path
from unittest.mock import Mock, patch

from module.base.utils import load_image
from module.config import server
from module.config.utils import get_server_next_update, read_file
from module.exception import GameStuckError, TaskFailed


FIXTURES = Path(__file__).parent / 'fixtures' / 'resonance' / 'daily_like'


class TestResonanceDailyLike(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.daily_like import ResonanceDailyLike

        self.task = ResonanceDailyLike.__new__(ResonanceDailyLike)
        self.task.device = Mock()
        self.task.config = Mock()
        self.task.interval_timer = {}
        self.frames = {p.stem: load_image(str(p)) for p in FIXTURES.glob('*.png')}

    def play(self, initial, steps):
        task = self.task
        task.device.image = self.frames[initial]
        expected = iter(steps)
        clicks = []

        def click(button):
            name, next_frame = next(expected, (None, None))
            self.assertEqual(button.name, name)
            clicks.append(name)
            task.device.image = self.frames[next_frame]

        task.device.click.side_effect = click
        with patch('module.base.timer.time', side_effect=count(100, 0.15)):
            task.run()
        self.assertEqual(clicks, [name for name, _ in steps])

    def test_pages_and_reward_titles_from_redacted_originals(self):
        from module.resonance.assets import DAILY_LIKE_ALL_ACTIVE, DAILY_LIKE_ALL_INACTIVE, LOGIN_REWARD
        from module.resonance.daily_like import LIKE_QUOTA
        from module.resonance.page import page_main, page_resonance_ranking, page_resonance_revenue_report

        for name, frame in self.frames.items():
            self.task.device.image = frame
            with self.subTest(name=name):
                self.assertEqual(self.task.ui_page_appear(page_main), name == 'main')
                self.assertEqual(self.task.ui_page_appear(page_resonance_revenue_report), name == 'report')
                self.assertEqual(self.task.ui_page_appear(page_resonance_ranking), name in ('friends', 'all_players'))
                self.assertEqual(DAILY_LIKE_ALL_ACTIVE.match(frame, offset=(5, 5)), name == 'all_players')
                self.assertEqual(DAILY_LIKE_ALL_INACTIVE.match(frame, offset=(5, 5)), name == 'friends')
                self.assertEqual(LOGIN_REWARD.match(frame, offset=(5, 5)), name.startswith('reward_'))
        self.assertEqual(LIKE_QUOTA.ocr(self.frames['all_players']), '0/3')

    def test_navigates_and_confirms_each_like_through_its_reward(self):
        self.play('main', [
            ('DAILY_LIKE_TODAY', 'report'),
            ('DAILY_LIKE_RANKING_ENTRY', 'friends'),
            ('DAILY_LIKE_ALL_INACTIVE', 'all_players'),
            ('DAILY_LIKE_THUMB_1', 'reward_1'),
            ('LOGIN_REWARD', 'all_players'),
            ('DAILY_LIKE_THUMB_2', 'reward_2'),
            ('LOGIN_REWARD', 'all_players'),
            ('DAILY_LIKE_THUMB_3', 'reward_3'),
            ('LOGIN_REWARD', 'all_players'),
            ('DAILY_HOME', 'main'),
        ])
        self.task.config.task_delay.assert_called_once_with(server_update=True)

    def test_skips_unavailable_rank_and_waits_for_updated_quota(self):
        from module.resonance.daily_like import LIKE_QUOTA, TOP_THUMBS

        frame = self.frames['all_players'].copy()
        x1, y1, x2, y2 = TOP_THUMBS[0].area
        frame[y1:y2, x1:x2] = frame[y1:y2, x1:x2] * 0.7
        self.frames['rank_1_unavailable'] = frame
        self.frames['rank_2_confirmed'] = frame.copy()
        self.frames['rank_3_confirmed'] = frame.copy()

        def quota(image):
            if image is self.frames['rank_3_confirmed']:
                return '3/3'
            return '2/3' if image is self.frames['rank_2_confirmed'] else '1/3'

        with patch.object(LIKE_QUOTA, 'ocr', side_effect=quota):
            self.play('rank_1_unavailable', [
                ('DAILY_LIKE_THUMB_2', 'rank_2_confirmed'),
                ('DAILY_LIKE_THUMB_3', 'rank_3_confirmed'),
                ('DAILY_HOME', 'main'),
            ])
        self.task.config.task_delay.assert_called_once_with(server_update=True)

    def test_exhausted_quota_exits_even_if_thumbs_are_visible(self):
        from module.resonance.daily_like import LIKE_QUOTA

        with patch.object(LIKE_QUOTA, 'ocr', return_value='3/3'):
            self.play('all_players', [('DAILY_HOME', 'main')])
        self.task.config.task_delay.assert_called_once_with(server_update=True)

    def test_unconfirmed_click_retries_later_without_clicking_again(self):
        self.task.device.image = self.frames['all_players']
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            with self.assertRaisesRegex(TaskFailed, 'rank 1 was not confirmed'):
                self.task.run()
        self.task.device.click.assert_called_once()
        self.assertEqual(self.task.device.click.call_args[0][0].name, 'DAILY_LIKE_THUMB_1')
        self.task.config.task_delay.assert_called_once_with(minute=10)

    def test_waits_for_top_three_before_clicking(self):
        from module.resonance.daily_like import TOP_RANKS

        frame = self.frames['all_players']
        x1, y1, x2, y2 = TOP_RANKS[2].area
        frame[y1:y2, x1:x2] = 0
        self.task.device.image = frame
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            with self.assertRaisesRegex(GameStuckError, 'did not settle'):
                self.task.run()
        self.task.device.click.assert_not_called()
        self.task.config.task_delay.assert_not_called()

    def test_supports_four_daily_likes_and_dynamic_quota(self):
        from module.resonance.assets import DAILY_LIKE_THUMB_4
        from module.resonance.daily_like import LIKE_QUOTA, _parse_like_quota

        self.assertEqual(_parse_like_quota('0/4'), (0, 4))
        self.assertEqual(_parse_like_quota('4/4'), (4, 4))
        self.assertIsNone(_parse_like_quota('0/'))
        self.assertIsNone(_parse_like_quota('5/4'))
        self.assertIsNone(_parse_like_quota(''))

        live_shot = Path('log/error/1796936846112/2026-12-11_05-07-26-051400.png')
        if live_shot.exists():
            shot = load_image(live_shot)
            self.assertEqual(LIKE_QUOTA.ocr(shot), '0/4')
            self.assertTrue(DAILY_LIKE_THUMB_4.match(shot, offset=(5, 5), similarity=0.90))

        base = self.frames['all_players']
        self.assertTrue(DAILY_LIKE_THUMB_4.match(base, offset=(5, 5), similarity=0.90))
        quotas = {
            'quota_0_4': '0/4',
            'quota_1_4': '1/4',
            'quota_2_4': '2/4',
            'quota_3_4': '3/4',
            'quota_4_4': '4/4',
        }
        frame_quota = {}
        for key, value in quotas.items():
            copied = base.copy()
            self.frames[key] = copied
            frame_quota[id(copied)] = value
        self.frames['reward_4'] = self.frames['reward_3'].copy()

        with patch.object(LIKE_QUOTA, 'ocr', side_effect=lambda image: frame_quota.get(id(image), '')):
            self.play('quota_0_4', [
                ('DAILY_LIKE_THUMB_1', 'reward_1'),
                ('LOGIN_REWARD', 'quota_1_4'),
                ('DAILY_LIKE_THUMB_2', 'reward_2'),
                ('LOGIN_REWARD', 'quota_2_4'),
                ('DAILY_LIKE_THUMB_3', 'reward_3'),
                ('LOGIN_REWARD', 'quota_3_4'),
                ('DAILY_LIKE_THUMB_4', 'reward_4'),
                ('LOGIN_REWARD', 'quota_4_4'),
                ('DAILY_HOME', 'main'),
            ])
        self.task.config.task_delay.assert_called_once_with(server_update=True)

        self.task.device.click.reset_mock()
        self.task.config.task_delay.reset_mock()
        self.task.interval_timer = {}
        with patch.object(LIKE_QUOTA, 'ocr', side_effect=lambda image: frame_quota.get(id(image), '')):
            self.play('quota_4_4', [('DAILY_HOME', 'main')])
        self.task.config.task_delay.assert_called_once_with(server_update=True)

    def test_config_and_translations(self):
        from algs import AlGS
        from module.config.config_manual import ManualConfig

        key = 'ResonanceDailyLike'
        menu = read_file('module/config/argument/menu.json')
        self.assertIn(key, menu['Resonance']['tasks'])
        schedule = read_file('module/config/argument/args.json')[key]['Scheduler']
        self.assertFalse(schedule['Enable']['value'])
        self.assertEqual(schedule['Command']['value'], key)
        self.assertIn(key, ManualConfig.SCHEDULER_PRIORITY)
        self.assertTrue(callable(AlGS.resonance_daily_like))
        for language in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            labels = read_file(f'module/config/i18n/{language}.json')['Task'][key]
            self.assertNotEqual(labels['name'], f'Task.{key}.name')
            self.assertIn('05:00', labels['help'])
        with patch('module.config.utils.server_time_offset', return_value=timedelta(0)):
            with patch('module.config.utils.datetime') as clock:
                clock.now.return_value = datetime(2026, 12, 9, 5, 1)
                self.assertEqual(
                    get_server_next_update(schedule['ServerUpdate']['value']), datetime(2026, 12, 10, 5),
                )


if __name__ == '__main__':
    unittest.main()
