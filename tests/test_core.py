import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from clawd_pet.domain import (Quota, Snapshot, countdown, parse_antigravity,
                              parse_claude, parse_codex, percent)
from clawd_pet.providers import NoRedirect, ProviderError, request_json
from clawd_pet.storage import Store, write_json


class QuotaTests(unittest.TestCase):
    def test_invalid_percent_is_unknown(self):
        for value in (None, True, -1, 101, float('nan'), float('inf'), 'bad'):
            with self.subTest(value=value):
                self.assertIsNone(percent(value))
        self.assertEqual(percent(0), 0)
        self.assertEqual(percent(100), 100)

    def test_codex_multiple_windows(self):
        snap = parse_codex({'rateLimitsByLimitId': {
            'codex': {'planType': 'plus', 'primary': {'usedPercent': 25, 'windowDurationMins': 300},
                      'secondary': {'usedPercent': 100, 'windowDurationMins': 10080}},
            'review': {'primary': {'usedPercent': 10, 'windowDurationMins': 60}},
        }})
        self.assertEqual(snap.plan, 'plus')
        self.assertEqual([q.remaining for q in snap.quotas], [75, 0, 90])
        self.assertIn('5 saatlik', snap.quotas[0].label)
        self.assertEqual(len({q.key for q in snap.quotas}), 3)

    def test_empty_payload_never_means_full_quota(self):
        for parser in (parse_codex, parse_claude, parse_antigravity):
            snap = parser({})
            self.assertEqual(snap.status, 'unavailable')
            self.assertEqual(snap.quotas, [])

    def test_claude_unknown_reset_and_money_exclusion(self):
        snap = parse_claude({'five_hour': {'utilization': 0, 'resets_at': None},
                             'extra_usage': {'utilization': 55}, 'seven_day': None}, 'pro')
        self.assertEqual(len(snap.quotas), 1)
        self.assertEqual(snap.quotas[0].remaining, 100)
        self.assertIsNone(snap.quotas[0].resets_at)

    def test_antigravity_disabled_is_not_available(self):
        snap = parse_antigravity({'response': {'groups': [{'displayName': 'Gemini Models', 'buckets': [
            {'bucketId': 'week', 'window': 'weekly', 'remainingFraction': 0},
            {'bucketId': '5h', 'window': '5h', 'remainingFraction': 1, 'disabled': True},
            {'bucketId': 'missing'}, None,
        ]}]}}, 'Pro')
        self.assertEqual(len(snap.quotas), 2)
        self.assertEqual(snap.quotas[0].remaining, 0)
        self.assertIsNone(snap.quotas[1].remaining)
        self.assertTrue(snap.quotas[1].disabled)

    def test_remote_fraction_and_reset(self):
        snap = parse_antigravity({'buckets': [{'modelId': 'model', 'remainingFraction': .42,
                                             'resetTime': '2026-12-21T12:00:00Z'}]})
        self.assertAlmostEqual(snap.quotas[0].remaining, 42)
        self.assertGreater(snap.quotas[0].resets_at, 0)

    def test_reset_does_not_refill_unconfirmed_limit(self):
        quota = Quota('week', 'Haftalık', 100, 1000)
        self.assertTrue(quota.expired(now=1001))
        self.assertEqual(quota.remaining, 0)
        self.assertIn('doğrulanıyor', countdown(1000, now=1001))
        self.assertEqual(countdown(1061, now=1000), '2 dk sonra')


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'CLAWD_DATA_DIR': self.temp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_private_cache_and_logout_invalidation(self):
        store = Store()
        store.save_snapshot(Snapshot('codex', 'ok', 'plus', [Quota('q', 'Kota', 25)], time.time()))
        path = Path(self.temp.name) / 'quotas.json'
        if os.name == 'posix':
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(Store().cached['codex'].status, 'cached')
        store.save_snapshot(Snapshot('codex', 'auth'))
        self.assertNotIn('codex', Store().cached)

    def test_corrupt_cache_does_not_prevent_startup(self):
        for value in ([], None, {'codex': {'quotas': None}}, {'unknown': {}}):
            write_json(Path(self.temp.name) / 'quotas.json', value)
            self.assertEqual(Store().cached, {})
        write_json(Path(self.temp.name) / 'settings.json', [])
        self.assertEqual(Store().settings, {})

    def test_atomic_write_preserves_previous_on_invalid_value(self):
        path = Path(self.temp.name) / 'data.json'
        write_json(path, {'valid': 1})
        with self.assertRaises(ValueError):
            write_json(path, {'bad': float('nan')})
        self.assertEqual(json.loads(path.read_text()), {'valid': 1})


class TransportTests(unittest.TestCase):
    def test_redirect_does_not_forward_bearer(self):
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, '', {}, 'https://other.example'))

    def test_http_errors_are_sanitized(self):
        for code, status in [(401, 'auth'), (403, 'unavailable'), (429, 'rate_limited'), (500, 'error')]:
            with patch('urllib.request.OpenerDirector.open', side_effect=HTTPError('https://example', code, 'sensitive-value', {}, None)):
                with self.assertRaises(ProviderError) as caught:
                    request_json('https://example', 'test-token')
                self.assertEqual(caught.exception.status, status)
                self.assertNotIn('sensitive-value', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
