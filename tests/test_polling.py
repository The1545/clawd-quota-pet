from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from clawd_pet.domain import Snapshot, Quota
from clawd_pet.polling import PollSchedule
from clawd_pet.providers import ProviderError, fetch, request_json, retry_after


class PollingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.schedule = PollSchedule(self.root, {})

    def tearDown(self):
        self.temp.cleanup()

    def test_retry_after_seconds_date_and_invalid(self):
        self.assertEqual(retry_after('120', now=1000), 1120)
        self.assertEqual(retry_after('Thu, 01 Jan 1970 00:20:00 GMT', now=1000), 1200)
        for invalid in ('bad', '-10', None, 'NaN'):
            self.assertEqual(retry_after(invalid, now=1000), 0)

    def test_http_retry_after_reaches_snapshot(self):
        error = HTTPError('https://example', 429, '', {'Retry-After': '3600'}, None)
        with patch('clawd_pet.providers.time.time', return_value=1000), \
             patch('urllib.request.OpenerDirector.open', side_effect=error), \
             patch.dict('clawd_pet.providers.FETCHERS', {'claude': lambda: request_json('https://example', 'test')}):
            result = fetch('claude')
        self.assertEqual(result.status, 'rate_limited')
        self.assertEqual(result.retry_at, 4600)

    def test_server_deadline_survives_restart_and_manual_refresh(self):
        result = Snapshot('claude', 'rate_limited', retry_at=10000)
        self.schedule.record(result, now=1000)
        restarted = PollSchedule(self.root, {})
        self.assertFalse(restarted.ready('claude', force=True, now=9999))
        self.assertTrue(restarted.ready('claude', force=True, now=10000))
        self.assertEqual(result.retry_at, 10000)

    def test_repeated_429_increases_wait_across_restart(self):
        self.assertEqual(self.schedule.record(Snapshot('claude', 'rate_limited'), now=1000), 900)
        restarted = PollSchedule(self.root, {})
        self.assertEqual(restarted.record(Snapshot('claude', 'rate_limited'), now=1900), 1800)
        self.assertEqual(restarted.record(Snapshot('claude', 'rate_limited'), now=3700), 3600)

    def test_success_resets_backoff_and_manual_has_minimum(self):
        self.schedule.record(Snapshot('claude', 'rate_limited'), now=1000)
        self.schedule.record(Snapshot('claude', 'ok'), now=2000)
        self.assertEqual(self.schedule.state['claude']['failures'], 0)
        self.assertFalse(self.schedule.ready('claude', force=True, now=2299))
        self.assertTrue(self.schedule.ready('claude', force=True, now=2300))
        self.assertFalse(self.schedule.ready('claude', now=2599))
        self.assertTrue(self.schedule.ready('claude', now=2600))

    def test_request_reservation_survives_crash(self):
        self.schedule.reserve('claude', now=1000)
        self.assertFalse(PollSchedule(self.root, {}).ready('claude', force=True, now=1001))

    def test_other_provider_is_not_blocked(self):
        self.schedule.record(Snapshot('claude', 'rate_limited'), now=1000)
        self.assertTrue(self.schedule.ready('codex', now=1001))
        self.assertTrue(self.schedule.ready('antigravity', now=1001))

    def test_recovery_and_backoff_are_scoped_to_error_type(self):
        for delay in (10, 20, 40, 80, 160, 300, 300):
            self.assertEqual(self.schedule.record(Snapshot('codex', 'offline'), now=1000), delay)
        self.assertTrue(self.schedule.ready('codex', force=True, now=1010))
        self.assertFalse(self.schedule.ready('codex', now=1010))
        self.assertEqual(self.schedule.record(Snapshot('codex', 'rate_limited'), now=1300), 900)

    def test_short_explicit_cooldown_is_respected(self):
        self.schedule.record(Snapshot('claude', 'rate_limited', retry_at=1042), now=1000)
        restarted = PollSchedule(self.root, {})
        self.assertFalse(restarted.ready('claude', force=True, now=1041))
        self.assertTrue(restarted.ready('claude', now=1042))

    def test_reset_schedules_one_check_without_polling_expired_windows(self):
        result = Snapshot('codex', 'ok', quotas=[Quota('q', 'Limit', 100, 1120)])
        self.assertEqual(self.schedule.record(result, now=1000), 122)
        self.assertEqual(self.schedule.record(result, now=1122), 300)

    def test_login_does_not_cancel_rate_limit(self):
        self.schedule.record(Snapshot('claude', 'rate_limited'), now=1000)
        self.schedule.signed_in('claude')
        self.assertFalse(self.schedule.ready('claude', force=True, now=1001))

    def test_recent_cache_prevents_immediate_startup_request(self):
        schedule = PollSchedule(self.root, {'claude': Snapshot('claude', 'ok', fetched_at=1000)})
        self.assertFalse(schedule.ready('claude', now=1100))
        self.assertFalse(schedule.ready('claude', force=True, now=1100))
