import unittest
from unittest.mock import Mock, patch
from dashboard_sync import SyncRunner, tick_sync
from types import SimpleNamespace
import threading

class SyncSchedulingTests(unittest.TestCase):
    def test_cached_legacy_runner_without_tick_or_timer(self):
        runner = SimpleNamespace(lock=threading.Lock(), process=None, start=Mock(return_value=True))
        with patch('dashboard_sync.time.monotonic', return_value=100):
            self.assertTrue(tick_sync(runner, 60))
            self.assertFalse(tick_sync(runner, 60))
        runner.start.assert_called_once()

    def test_cached_legacy_runner_preserves_active_process(self):
        process = Mock()
        process.poll.return_value = None
        runner = SimpleNamespace(lock=threading.Lock(), process=process, start=Mock())
        self.assertFalse(tick_sync(runner, 60))
        self.assertIs(runner.process, process)
        runner.start.assert_not_called()

    def test_first_tick_starts_then_waits(self):
        runner = SyncRunner()
        with patch.object(runner, 'start', return_value=True) as start, patch('dashboard_sync.time.monotonic', return_value=100):
            self.assertTrue(runner.tick(60))
            self.assertFalse(runner.tick(60))
            start.assert_called_once()

    def test_running_sync_prevents_overlap_and_delays_retry(self):
        runner = SyncRunner()
        runner.process = Mock()
        runner.process.poll.return_value = None
        with patch.object(runner, 'start', return_value=True) as start:
            with patch('dashboard_sync.time.monotonic', return_value=100):
                self.assertFalse(runner.tick(60))
            runner.process.poll.return_value = 1
            with patch('dashboard_sync.time.monotonic', return_value=159):
                self.assertFalse(runner.tick(60))
            with patch('dashboard_sync.time.monotonic', return_value=160):
                self.assertTrue(runner.tick(60))
            start.assert_called_once()
