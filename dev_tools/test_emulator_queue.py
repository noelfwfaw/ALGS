import os
import queue
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alas import GameScheduler
from module.config.server import set_server
from module.exception import EmulatorNotRunningError
from module.webui.emulator_queue import EmulatorQueue
from module.webui.fake_pil_module import remove_fake_pil_module
from module.webui.process_manager import ProcessManager

# Importing `process_manager` installs a fake `PIL` module for PyWebIO processes;
# restore the real `PIL` package before other tests import `Button` / `Device`.
remove_fake_pil_module()


class _FakeClock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += float(seconds)
        return self.now


class EmulatorQueueCoreTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.clock = _FakeClock(1000.0)
        self.alive_pids = {101, 102, 103, os.getpid()}
        self.stop_emu = Mock(return_value=True)
        self.queue = EmulatorQueue(
            config_path=os.path.join(self.tmpdir.name, 'queue.json'),
            runtime_path=os.path.join(self.tmpdir.name, 'runtime.json'),
            pid_alive_fn=lambda pid: pid in self.alive_pids,
            now_fn=self.clock,
            target_reader_fn=lambda name: {},
            stop_emulator_fn=self.stop_emu,
        )

    def test_disabled_mode_allows_concurrent_acquire(self):
        self.assertFalse(self.queue.is_enabled())
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'disabled'))
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroRogue', pid=102), (True, 'disabled'))
        self.assertFalse(self.queue.should_yield('alas'))
        self.assertFalse(self.queue.has_waiters(exclude='alas'))

    def test_serial_priority_order_fifo_and_handoff(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero', 'resonance'],
            'close_emulator_on_manual_stop': False,
        })
        self.assertEqual(self.queue.try_acquire('resonance', 'ResonanceMail', pid=103), (True, 'acquired'))
        self.assertTrue(self.queue.is_holding('resonance'))

        self.clock.advance(1)
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (False, 'queued'))
        self.clock.advance(1)
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (False, 'queued'))

        self.assertEqual(self.queue.instance_state('resonance'), 'holding')
        self.assertEqual(self.queue.instance_state('alas'), 'waiting')
        self.assertTrue(self.queue.has_waiters(exclude='resonance'))

        self.queue.release('resonance')
        self.assertFalse(self.queue.is_holding('resonance'))
        # chaoszero has lower priority than alas in configured order
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (False, 'queued'))
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))

        self.queue.release('alas')
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (True, 'acquired'))

    def test_long_task_yield_and_cooldown(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['chaoszero', 'alas'],
        })
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroRogue', pid=102), (True, 'acquired'))
        self.assertFalse(self.queue.should_yield('chaoszero'))

        # Normal task waiting triggers immediate safe-point yield
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (False, 'queued'))
        self.assertTrue(self.queue.should_yield('chaoszero'))

        # After yielding with cooldown, even if chaoszero re-queues first it does not steal ahead of alas
        self.queue.release('chaoszero', yielded=True, yield_cooldown=20.0)
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroRogue', pid=102), (False, 'queued'))
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))

    def test_long_vs_long_timeslice_yield(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['chaoszero', 'resonance'],
        })
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroRogue', pid=102), (True, 'acquired'))
        self.assertEqual(self.queue.try_acquire('resonance', 'ResonanceTrade', pid=103), (False, 'queued'))

        self.clock.advance(60)
        self.assertFalse(self.queue.should_yield('chaoszero', slice_seconds=600))
        self.clock.advance(600)
        self.assertTrue(self.queue.should_yield('chaoszero', slice_seconds=600))

    def test_dead_holder_closes_once_and_next_waiter_runs(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'order': ['alas', 'chaoszero']})
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (False, 'queued'))

        # Simulate fatal crash of holder PID 101
        self.alive_pids.remove(101)
        finished = threading.Event()
        close = self.queue._close_failed

        def close_and_signal(name):
            close(name)
            finished.set()

        with patch.object(self.queue, '_close_failed', side_effect=close_and_signal):
            self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (False, 'queued'))
            self.assertTrue(finished.wait(3))
        self.stop_emu.assert_called_once_with('alas')
        self.assertFalse(self.queue.is_halted())
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (True, 'acquired'))
        self.assertEqual(self.queue.instance_state('alas'), 'failed')

    def test_failure_keeps_slot_during_shutdown_and_clears_on_startup(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 2})
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.queue.try_acquire('other', 'Other', pid=102)
        observed = []

        def stop(name):
            observed.append(self.queue.try_acquire('next', 'Next', pid=103))
            return True

        self.stop_emu.side_effect = stop
        self.queue.fail('alas', 'original error')
        self.queue.fail('alas', 'duplicate exit report')
        self.assertEqual(observed, [(False, 'queued')])
        self.assertTrue(self.queue.is_holding('other'))
        self.assertTrue(self.queue.try_acquire('next', 'Next', pid=103)[0])
        self.queue.resume()
        status = self.queue.get_status()
        self.assertEqual(status['failures']['alas']['task'], 'HazeworldMail')
        self.assertEqual(status['failures']['alas']['reason'], 'original error')
        self.assertEqual(self.queue.instance_state('alas'), 'failed')
        self.assertNotIn('alas', status['waiters'])

        # Simulate script/WebUI restart: clears failure records and drops dead PIDs without stopping emulators
        self.alive_pids.remove(102)
        self.alive_pids.remove(103)
        self.stop_emu.reset_mock()
        self.queue.reset_runtime_on_startup()
        self.stop_emu.assert_not_called()
        status = self.queue.get_status()
        self.assertEqual(status['failures'], {})
        self.assertEqual(status['holders'], {})
        self.assertEqual(self.queue.instance_state('alas'), 'idle')
        self.assertEqual(self.queue.try_acquire('alas', pid=101), (True, 'acquired'))

    def test_dead_waiter_does_not_stop_an_emulator(self):
        self.queue.save_config({'enabled': True})
        self.queue.try_acquire('alas', pid=101)
        self.queue.try_acquire('waiting', pid=102)
        self.alive_pids.remove(102)
        self.assertFalse(self.queue.has_waiters())
        self.assertEqual(self.queue.instance_state('waiting'), 'failed')
        self.stop_emu.assert_not_called()
        self.assertTrue(self.queue.is_holding('alas'))

    def test_changing_membership_or_disabling_clears_failure_and_allows_run(self):
        self.queue.save_config({'enabled': True, 'members': ['alas', 'chaoszero']})
        self.queue.fail('alas', 'config error')
        self.queue.fail('chaoszero', 'other error')
        self.assertEqual(self.queue.instance_state('alas'), 'failed')

        # Removing only 'alas' from members clears 'alas' failure while keeping managed member 'chaoszero'
        self.queue.save_config({'enabled': True, 'members': ['chaoszero']})
        self.assertEqual(self.queue.instance_state('alas'), 'idle')
        self.assertEqual(self.queue.try_acquire('alas'), (True, 'unmanaged'))
        self.assertEqual(self.queue.instance_state('chaoszero'), 'failed')

        # Disabling concurrency clears remaining failures and allows scheduler loop directly
        self.queue.save_config({'enabled': False})
        self.assertEqual(self.queue.get_status()['failures'], {})
        self.assertEqual(self.queue.instance_state('chaoszero'), 'idle')
        self.assertEqual(self.queue.try_acquire('chaoszero'), (True, 'disabled'))
        sched = GameScheduler(config_name='chaoszero')
        sched._emulator_queue = self.queue
        with patch.object(sched, '_loop', return_value=True) as loop:
            self.assertTrue(sched.loop())
            loop.assert_called_once()
        self.stop_emu.assert_not_called()

    def test_clearing_failure_while_closing_still_releases_holder_slot(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1})
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)

        def clear_during_stop(name):
            self.queue.clear_failure(name)
            return True

        self.stop_emu.side_effect = clear_during_stop
        self.queue.fail('alas', 'crash')
        status = self.queue.get_status()
        self.assertEqual(status['holders'], {})
        self.assertEqual(status['failures'], {})
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (True, 'acquired'))

    def test_closing_holder_does_not_halt_on_dead_pid(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'order': ['alas', 'chaoszero']})
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))
        self.queue.mark_holder_closing('alas', pid=101)
        self.alive_pids.remove(101)

        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (True, 'acquired'))
        self.assertFalse(self.queue.is_halted())


class ProcessManagerQueueTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.clock = _FakeClock(2000.0)
        self.queue = EmulatorQueue(
            config_path=os.path.join(self.tmpdir.name, 'queue.json'),
            runtime_path=os.path.join(self.tmpdir.name, 'runtime.json'),
            pid_alive_fn=lambda pid: True,
            now_fn=self.clock,
        )

    def _make_pm(self, name, alive=True):
        pm = ProcessManager.__new__(ProcessManager)
        pm.config_name = name
        pm._renderable_queue = Mock()
        pm.renderables = []
        pm.renderables_max_length = 400
        pm.renderables_reduce_length = 80
        proc = Mock()
        proc.is_alive.return_value = alive
        pm._process = proc
        pm._process_locks = {}
        pm.thd_log_queue_handler = None
        pm._manual_stopping = False
        pm._scheduler = True
        return pm

    def test_process_crash_records_failure_but_allows_individual_and_restart_starts(self):
        self.queue.save_config({'enabled': True})
        pm = self._make_pm('alas', alive=False)
        pm._process.exitcode = 1
        pm._renderable_queue.get_nowait.side_effect = queue.Empty
        with patch('module.webui.process_manager.emulator_queue', self.queue), \
                patch('module.webui.process_manager.Process') as process, \
                patch.object(pm, 'start_log_queue_handler'):
            pm._thread_log_queue_handler()
            self.assertEqual(pm.state, 3)

            # Individual start (e.g. left sidebar) clears failure and starts immediately
            self.assertTrue(pm.start(None))
            process.return_value.start.assert_called_once()
            self.assertFalse(self.queue.get_status()['failures'])

        # Startup runtime reset restores idle state for a fresh ProcessManager
        self.queue.fail('alas', 'previous crash')
        pm_fresh = self._make_pm('alas', alive=False)
        with patch('module.webui.process_manager.emulator_queue', self.queue):
            self.assertEqual(pm_fresh.state, 3)
            self.queue.reset_runtime_on_startup()
            self.assertEqual(pm_fresh.state, 2)

    def test_restart_processes_and_gui_single_start_ignore_stale_failure(self):
        self.addCleanup(remove_fake_pil_module)
        from module.webui.app import AlasGUI
        remove_fake_pil_module()

        self.queue.save_config({'enabled': True})
        self.queue.fail('alas', 'previous crash')
        pm = self._make_pm('alas', alive=False)
        with patch('module.webui.process_manager.emulator_queue', self.queue), \
                patch('module.webui.process_manager.list_mod_instance'), \
                patch('module.webui.process_manager.get_config_mod', return_value='alas'), \
                patch('module.webui.process_manager.Process') as process, \
                patch.object(pm, 'start_log_queue_handler'):
            ProcessManager.restart_processes([pm])
            process.return_value.start.assert_called_once()
            self.assertFalse(self.queue.get_status()['failures'])

        self.queue.fail('alas', 'another crash')
        gui = AlasGUI.__new__(AlasGUI)
        gui.alas = Mock()
        gui._start_single()
        gui.alas.start.assert_called_once()

    def test_manual_stop_keeps_emulator_and_halts_by_default(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero'],
            'close_emulator_on_manual_stop': False,
        })
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102)

        pm = self._make_pm('alas', alive=True)
        with patch('module.webui.process_manager.emulator_queue', self.queue), \
                patch('module.webui.process_manager._stop_emulator_for_config') as stop_emu:
            pm.stop()

        stop_emu.assert_not_called()
        self.assertTrue(self.queue.is_halted_by('alas'))
        self.assertEqual(self.queue.instance_state('chaoszero'), 'halted_waiting')

    def test_manual_stop_queued_instance_does_not_halt(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero'],
            'close_emulator_on_manual_stop': False,
        })
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102)

        pm = self._make_pm('chaoszero', alive=True)
        with patch('module.webui.process_manager.emulator_queue', self.queue):
            pm.stop()

        self.assertFalse(self.queue.is_halted())
        self.assertTrue(self.queue.is_holding('alas'))
        self.assertEqual(self.queue.instance_state('chaoszero'), 'idle')

    def test_manual_stop_closes_emulator_and_releases_when_configured(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero'],
            'close_emulator_on_manual_stop': True,
        })
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102)

        pm = self._make_pm('alas', alive=True)
        done = threading.Event()

        def fake_stop_emu(name):
            done.set()
            return True

        with patch('module.webui.process_manager.emulator_queue', self.queue), \
                patch('module.webui.process_manager._stop_emulator_for_config', side_effect=fake_stop_emu):
            pm.stop()
            self.assertTrue(done.wait(timeout=3))
            # Allow background thread to finish release right after fake_stop_emu returns
            for _ in range(50):
                if not self.queue.is_holding('alas') and not self.queue.get_status()['holders']:
                    break
                threading.Event().wait(0.02)

        self.assertFalse(self.queue.is_halted())
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (True, 'acquired'))


class SchedulerAndYieldTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.clock = _FakeClock(3000.0)
        self.queue = EmulatorQueue(
            config_path=os.path.join(self.tmpdir.name, 'queue.json'),
            runtime_path=os.path.join(self.tmpdir.name, 'runtime.json'),
            pid_alive_fn=lambda pid: True,
            now_fn=self.clock,
        )

    def _make_scheduler(self, config_name, next_run, empty_method='goto_main'):
        sched = GameScheduler(config_name=config_name)
        sched._emulator_queue = self.queue
        future_task = SimpleNamespace(command='HazeworldMail', next_run=next_run)
        cfg = SimpleNamespace(
            Optimization_WhenTaskQueueEmpty=empty_method,
            Emulator_Serial='127.0.0.1:16640',
            start_watching=Mock(),
            should_reload=Mock(return_value=False),
            get_next=Mock(return_value=future_task),
            bind=Mock(),
            task=SimpleNamespace(command='Alas'),
        )
        sched.__dict__['config'] = cfg
        return sched, cfg

    def test_serial_overrides_goto_main_bypasses_180s_and_releases(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'order': ['alas', 'chaoszero']})
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102)

        # Next run is only 60s away (< 180s), and alas is configured with goto_main
        sched, _ = self._make_scheduler('alas', datetime.now() + timedelta(seconds=60), empty_method='goto_main')
        fake_device = Mock()
        fake_device.config = sched.config
        fake_device.get_emulator_target.return_value = '127.0.0.1:16640'
        fake_device.emulator_instance_matches_config.return_value = True
        fake_device.emulator_stop_and_wait.return_value = True
        sched.__dict__['device'] = fake_device
        sched.session_claim = Mock()

        with patch('module.base.resource.release_resources'), \
                patch.object(sched, 'wait_until', return_value=True):
            cmd = sched.get_next_task()

        self.assertEqual(cmd, 'HazeworldMail')
        fake_device.emulator_stop_and_wait.assert_called_once()
        self.assertFalse(self.queue.is_holding('alas'))
        self.assertFalse(self.queue.is_halted())

    def test_serial_halts_if_idle_emulator_stop_fails(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'order': ['alas', 'chaoszero']})
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102)

        sched, _ = self._make_scheduler('alas', datetime.now() + timedelta(seconds=600), empty_method='close_emulator')
        fake_device = Mock()
        fake_device.config = sched.config
        fake_device.get_emulator_target.return_value = '127.0.0.1:16640'
        fake_device.emulator_instance_matches_config.return_value = True
        fake_device.emulator_stop_and_wait.return_value = False
        sched.__dict__['device'] = fake_device
        sched.session_claim = Mock()

        with patch('module.base.resource.release_resources'), \
                patch.object(sched, 'wait_until', return_value=True):
            sched.get_next_task()

        self.assertTrue(self.queue.is_halted_by('alas'))

    def test_wait_until_wakes_early_when_another_instance_waits(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'order': ['alas', 'chaoszero']})
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102)

        sched, _ = self._make_scheduler('alas', datetime.now() + timedelta(seconds=60))
        woke = sched.wait_until(datetime.now() + timedelta(seconds=60), baseline_ready=True, yield_on_waiter=True)
        self.assertFalse(woke)

    def test_chaoszero_rogue_yields_at_lobby_when_waiter_exists(self):
        import module.config.server as server_mod
        prev_server = server_mod.server
        self.addCleanup(set_server, prev_server)
        set_server('chaoszero')
        from module.chaoszero.rogue.task import ChaoszeroRogue

        rogue = ChaoszeroRogue.__new__(ChaoszeroRogue)
        rogue.config = SimpleNamespace(
            config_name='chaoszero',
            ChaoszeroRogue_RogueRuns=0,
            ChaoszeroRogue_RogueCure=False,
            ChaoszeroRogue_RogueLoop=False,
            task_delay=Mock(),
        )
        rogue.stopped_by_beacon = False
        rogue.stopped_by_stuck = False
        rogue.rogue_outside_appear = Mock(side_effect=[True, True])
        rogue.rogue_enter = Mock(return_value=True)
        rogue.rogue_state_save = Mock()
        rogue.rogue_run = Mock()

        with patch('module.webui.emulator_queue.should_yield_emulator', return_value=True):
            rogue.run()

        rogue.rogue_run.assert_called_once_with(fresh_run=True)
        rogue.config.task_delay.assert_called_once_with(minute=1)
        self.assertTrue(getattr(rogue.config, '_serial_yielded', False))

    def test_resonance_caravan_yields_after_selling_when_waiter_exists(self):
        import module.config.server as server_mod
        prev_server = server_mod.server
        self.addCleanup(set_server, prev_server)
        set_server('resonance')
        from module.resonance.caravan import ResonanceCaravan

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='雷索纳斯',
            ResonanceTrade_RaisePercent=20,
            task_delay=Mock(),
        )
        caravan.ui_goto_main = Mock()
        caravan._clean_at_wilderness = Mock(return_value=True)
        caravan._sell_and_record_profit = Mock(return_value=True)
        caravan._read_current_fatigue = Mock(side_effect=AssertionError('should yield before buying next leg'))

        state = {'bought_city': '修格里城', 'target_city': '七号自由港', 'negotiate_sell': False}
        opts = ('profit_per_fatigue', 20, 20, False, False, 'none', False, False, False, {'city': None}, 'auto', None, False, ('all', True, 30), {})

        with patch('module.resonance.caravan.clear_trade_state') as clear_state, \
                patch('module.webui.emulator_queue.should_yield_emulator', return_value=True):
            nxt, assist = caravan._execute_one_leg('七号自由港', {}, {}, state, opts)

        self.assertIsNone(nxt)
        self.assertFalse(assist)
        clear_state.assert_called_once()
        caravan.ui_goto_main.assert_called_once()
        caravan.config.task_delay.assert_called_once_with(minute=1)
        self.assertTrue(getattr(caravan.config, '_serial_yielded', False))


class MemberSelectionTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.clock = _FakeClock(4000.0)
        self.queue = EmulatorQueue(
            config_path=os.path.join(self.tmpdir.name, 'queue.json'),
            runtime_path=os.path.join(self.tmpdir.name, 'runtime.json'),
            pid_alive_fn=lambda pid: True,
            now_fn=self.clock,
        )

    def test_unmanaged_instance_bypasses_serial_and_halt(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero', 'TEST'],
            'members': ['alas', 'chaoszero'],
        })
        self.assertTrue(self.queue.is_managed('alas'))
        self.assertFalse(self.queue.is_managed('TEST'))

        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))
        self.assertEqual(self.queue.try_acquire('TEST', 'PromiliaActivity', pid=104), (True, 'unmanaged'))
        self.assertFalse(self.queue.is_holding('TEST'))
        self.assertFalse(self.queue.has_waiters(exclude='alas'))
        self.assertFalse(self.queue.should_yield('alas'))

        # Even if queue is halted by alas, TEST still runs independently; TEST.halt() is a no-op
        self.queue.halt('alas', kind='error', reason='boom')
        self.assertEqual(self.queue.try_acquire('TEST', 'PromiliaActivity', pid=104), (True, 'unmanaged'))
        self.queue.resume()
        self.queue.halt('TEST', kind='error', reason='ignored')
        self.assertFalse(self.queue.is_halted())

    def test_empty_members_means_all_unmanaged(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'TEST'],
            'members': [],
        })
        self.assertFalse(self.queue.is_managed('alas'))
        self.assertFalse(self.queue.is_managed('TEST'))
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'unmanaged'))

    def test_removing_member_clears_runtime_and_halt(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'TEST'],
            'members': ['alas', 'TEST'],
        })
        self.assertEqual(self.queue.try_acquire('TEST', 'PromiliaActivity', pid=104), (True, 'acquired'))
        self.queue.halt('TEST', kind='error', reason='err')
        self.assertTrue(self.queue.is_halted_by('TEST'))

        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'TEST'],
            'members': ['alas'],
        })
        self.assertFalse(self.queue.is_halted())
        status = self.queue.get_status()
        self.assertNotIn('TEST', status['holders'])
        self.assertNotIn('TEST', status['waiters'])

    def test_unmanaged_instance_scheduler_keeps_own_empty_strategy(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'TEST'],
            'members': ['alas'],
        })
        sched = GameScheduler(config_name='TEST')
        sched._emulator_queue = self.queue
        future_task = SimpleNamespace(command='PromiliaActivity', next_run=datetime.now() + timedelta(seconds=600))
        cfg = SimpleNamespace(
            Optimization_WhenTaskQueueEmpty='stay_there',
            Emulator_Serial='127.0.0.1:16576',
            start_watching=Mock(),
            should_reload=Mock(return_value=False),
            get_next=Mock(return_value=future_task),
            bind=Mock(),
            task=SimpleNamespace(command='Alas'),
        )
        sched.__dict__['config'] = cfg
        fake_device = Mock()
        sched.__dict__['device'] = fake_device
        sched.session_claim = Mock()

        with patch('module.base.resource.release_resources'), \
                patch.object(sched, 'wait_until', return_value=True):
            cmd = sched.get_next_task()

        self.assertEqual(cmd, 'PromiliaActivity')
        fake_device.emulator_stop_and_wait.assert_not_called()
        fake_device.release_during_wait.assert_called_once()

    def test_unmanaged_process_manager_stop_does_not_halt(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'TEST'],
            'members': ['alas'],
            'close_emulator_on_manual_stop': False,
        })
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.queue.try_acquire('TEST', 'PromiliaActivity', pid=104)

        pm = ProcessManager.__new__(ProcessManager)
        pm.config_name = 'TEST'
        pm._renderable_queue = Mock()
        pm.renderables = []
        pm.renderables_max_length = 400
        pm.renderables_reduce_length = 80
        proc = Mock()
        proc.is_alive.return_value = True
        pm._process = proc
        pm._process_locks = {}
        pm.thd_log_queue_handler = None
        pm._manual_stopping = False

        with patch('module.webui.process_manager.emulator_queue', self.queue), \
                patch('module.webui.process_manager._stop_emulator_for_config') as stop_emu:
            pm.stop()

        stop_emu.assert_not_called()
        self.assertFalse(self.queue.is_halted())
        self.assertTrue(self.queue.is_holding('alas'))


class PreScanIdleEmulatorTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.clock = _FakeClock(5000.0)
        self.targets = {
            'alas': {'serial': '127.0.0.1:16640', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-8', 'path': 'C:/MuMu/MuMuNxMain.exe'},
            'chaoszero': {'serial': '127.0.0.1:16448', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-2', 'path': 'C:/MuMu/MuMuNxMain.exe'},
            'TEST': {'serial': '127.0.0.1:16544', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-15.0-6', 'path': 'C:/MuMu/MuMuNxMain.exe'},
        }
        self.running_serials = {'127.0.0.1:16640', '127.0.0.1:16448', '127.0.0.1:16544'}
        self.stopped_calls = []
        self.stop_result = True

        def fake_stop(name):
            self.stopped_calls.append(name)
            if self.stop_result:
                serial = self.targets[name]['serial']
                self.running_serials.discard(serial)
            return self.stop_result

        self.queue = EmulatorQueue(
            config_path=os.path.join(self.tmpdir.name, 'queue.json'),
            runtime_path=os.path.join(self.tmpdir.name, 'runtime.json'),
            pid_alive_fn=lambda pid: True,
            now_fn=self.clock,
            target_reader_fn=lambda name: dict(self.targets.get(name, {})),
            probe_running_fn=lambda target, cache: target.get('serial') in self.running_serials,
            stop_emulator_fn=fake_stop,
        )

    def test_closes_running_unscheduled_member_and_skips_independent(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero', 'TEST'],
            'members': ['alas', 'chaoszero'],
        })
        ok, failed = self.queue.close_idle_member_emulators(exclude_instance='alas')
        self.assertTrue(ok)
        self.assertEqual(failed, '')
        self.assertEqual(self.stopped_calls, ['chaoszero'])
        self.assertIn('127.0.0.1:16640', self.running_serials)
        self.assertIn('127.0.0.1:16544', self.running_serials)

    def test_fatal_scheduler_error_does_not_halt_even_if_shutdown_fails(self):
        self.queue.save_config({'enabled': True, 'members': ['alas', 'chaoszero']})
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.stop_result = False
        sched = GameScheduler(config_name='alas')
        sched._emulator_queue = self.queue
        with patch.object(sched, '_loop', side_effect=ValueError('broken config')), \
                patch.object(sched, 'current_task', return_value=None), \
                patch.object(sched, 'notify'), patch('alas.logger.exception'):
            with self.assertRaises(ValueError):
                sched.loop()
        reason = self.queue.get_status()['failures']['alas']['reason']
        self.assertIn('broken config', reason)
        self.assertIn('未能确认', reason)
        self.assertEqual(self.queue.try_acquire('chaoszero', pid=102), (True, 'acquired'))
        self.assertEqual(self.queue.close_idle_member_emulators(), (True, ''))
        self.assertEqual(self.stopped_calls, ['alas'])
        self.queue.release('chaoszero')
        self.assertTrue(sched._acquire_emulator_slot('HazeworldMail'))
        self.assertEqual(self.queue.get_status()['failures'], {})

    def test_stop_on_task_failure_closes_only_failed_emulator(self):
        self.queue.save_config({'enabled': True, 'members': ['alas', 'chaoszero']})
        self.queue.try_acquire('alas', 'HazeworldMail')
        self.queue.try_acquire('chaoszero', 'ChaoszeroArk')
        sched = GameScheduler(config_name='alas')
        sched._emulator_queue = self.queue
        sched.__dict__['config'] = Mock(Error_HandleError=False)
        sched.__dict__['device'] = Mock()
        with patch('alas.logger.set_file_logger'), patch.object(sched, 'notify'), \
                patch.object(sched, 'get_next_task', return_value='HazeworldMail'), \
                patch.object(sched, 'run', return_value=False):
            self.assertFalse(sched.loop())
        self.assertEqual(self.stopped_calls, ['alas'])
        self.assertIn('Error.HandleError', self.queue.get_status()['failures']['alas']['reason'])
        self.assertEqual(self.queue.try_acquire('chaoszero'), (True, 'acquired'))

    def test_failed_instance_does_not_stop_shared_emulator(self):
        self.targets['chaoszero']['serial'] = 'localhost:16640'
        self.queue.save_config({'enabled': True, 'max_emulators': 2})
        self.queue.try_acquire('alas', pid=101)
        self.queue.try_acquire('chaoszero', pid=102)
        self.queue.fail('alas', 'error')
        self.assertTrue(self.queue.is_holding('chaoszero'))
        self.assertEqual(self.stopped_calls, [])

    def test_skips_member_sharing_serial_with_active_holder(self):
        self.targets['chaoszero'] = dict(self.targets['alas'])
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero'],
            'members': ['alas', 'chaoszero'],
        })
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))
        ok, failed = self.queue.close_idle_member_emulators()
        self.assertTrue(ok)
        self.assertEqual(failed, '')
        self.assertEqual(self.stopped_calls, [])

    def test_noop_when_halted_or_disabled(self):
        self.queue.save_config({'enabled': False, 'members': ['alas', 'chaoszero']})
        self.assertEqual(self.queue.close_idle_member_emulators(exclude_instance='alas'), (True, ''))
        self.assertEqual(self.stopped_calls, [])

        self.queue.save_config({'enabled': True, 'members': ['alas', 'chaoszero']})
        self.queue.halt('chaoszero', kind='error', reason='keep screen')
        self.assertEqual(self.queue.close_idle_member_emulators(exclude_instance='alas'), (True, ''))
        self.assertEqual(self.stopped_calls, [])

    def test_returns_failure_when_stop_fails(self):
        self.stop_result = False
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero'],
            'members': ['alas', 'chaoszero'],
        })
        ok, failed = self.queue.close_idle_member_emulators(exclude_instance='alas')
        self.assertFalse(ok)
        self.assertEqual(failed, 'chaoszero')
        self.assertNotIn('chaoszero', self.queue.get_status()['holders'])

    def test_closing_reservation_blocks_concurrent_acquire(self):
        observed = []

        def stop_checking_acquire(name):
            observed.append(self.queue.try_acquire(name, 'ChaoszeroArk', pid=102))
            return True

        self.queue._stop_emulator = stop_checking_acquire
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero'],
            'members': ['alas', 'chaoszero'],
        })
        ok, failed = self.queue.close_idle_member_emulators(exclude_instance='alas')
        self.assertTrue(ok)
        self.assertEqual(failed, '')
        self.assertEqual(observed, [(False, 'queued')])

    def test_scheduler_loop_runs_prescan_before_device_init_and_halts_on_failure(self):
        self.stop_result = False
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero'],
            'members': ['alas', 'chaoszero'],
        })
        sched = GameScheduler(config_name='alas')
        sched._emulator_queue = self.queue
        stop_ev = threading.Event()
        sched.stop_event = stop_ev
        cfg = SimpleNamespace(
            start_watching=Mock(),
            should_reload=Mock(return_value=False),
            task=SimpleNamespace(command='Alas'),
        )
        device_access = Mock(side_effect=AssertionError('device should not init when pre-scan stop fails'))

        def fake_get_next():
            if self.queue.is_halted():
                stop_ev.set()
            return 'HazeworldMail'

        with patch('alas.logger.set_file_logger'), \
                patch('alas.AlasConfig', return_value=cfg), \
                patch.object(sched, 'get_next_task', side_effect=fake_get_next), \
                patch.object(GameScheduler, 'device', property(device_access)):
            with self.assertRaises(SystemExit) as cm:
                sched._loop()

        self.assertEqual(cm.exception.code, 0)
        device_access.assert_not_called()
        self.assertTrue(self.queue.is_halted_by('alas'))

    def test_mumu12_console_and_id_rejects_mismatched_serial(self):
        from module.webui.emulator_queue import _mumu12_console_and_id

        base = {
            'emulator': 'MuMuPlayer12',
            'path': 'E:/MuMu/nx_main/MuMuNxMain.exe',
        }
        self.assertEqual(
            _mumu12_console_and_id(dict(base, serial='127.0.0.1:16608', name='MuMuPlayer-12.0-7')),
            ('E:/MuMu/nx_main/MuMuManager.exe', 7),
        )
        self.assertEqual(
            _mumu12_console_and_id(dict(base, serial='127.0.0.1:7555', name='MuMuPlayer-12.0-0')),
            ('E:/MuMu/nx_main/MuMuManager.exe', 0),
        )
        self.assertEqual(
            _mumu12_console_and_id(dict(base, serial='127.0.0.1:16608', name='MuMuPlayer-15.0-6')),
            ('', None),
        )

    def test_combined_single_file_mode_stores_runtime_inside_config_json(self):
        import json

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = os.path.join(tmp, 'emulator_queue.json')
            legacy_rt = os.path.join(tmp, 'emulator_queue_runtime.json')
            with open(legacy_rt, 'w', encoding='utf-8') as f:
                json.dump({'halted': True, 'halt_kind': 'error', 'halt_instance': 'alas', 'halt_reason': 'old'}, f)
            with patch('module.webui.emulator_queue.QUEUE_CONFIG_PATH', cfg_file), \
                    patch('module.webui.emulator_queue.QUEUE_RUNTIME_PATH', legacy_rt):
                q = EmulatorQueue(
                    config_path=cfg_file,
                    pid_alive_fn=lambda pid: True,
                    now_fn=lambda: 1000.0,
                )
                self.assertTrue(q.get_status()['halted'])
                q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['alas', 'chaoszero']})
                self.assertFalse(os.path.exists(legacy_rt))
                self.assertTrue(q.is_halted())
                q.resume()
                self.assertEqual(q.try_acquire('alas', 'TaskA', pid=500), (True, 'acquired'))
                self.assertEqual(q.instance_state('alas'), 'holding')
                with open(cfg_file, encoding='utf-8') as f:
                    raw = json.loads(f.read())
                self.assertEqual(raw['members'], ['alas', 'chaoszero'])
                self.assertIn('alas', raw['runtime']['holders'])
                self.assertEqual(sorted(f for f in os.listdir(tmp) if f.endswith('.json')), ['emulator_queue.json'])


if __name__ == '__main__':
    unittest.main()
