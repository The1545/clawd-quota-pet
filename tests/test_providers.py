import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from clawd_pet.providers import client_error, fetch, ProviderError


class ProviderRecoveryTests(unittest.TestCase):
    def test_client_errors_are_not_all_sign_outs(self):
        for message, status in [('500 server', 'error'), ('connection timeout', 'offline'),
                                ('401 Unauthorized', 'auth'), ('429 too many requests', 'rate_limited')]:
            error = client_error({'message': 'sensitive ' + message})
            self.assertEqual(error.status, status)
            self.assertNotIn('sensitive', error.message)

    @patch('clawd_pet.providers.CodexClient')
    def test_codex_refreshes_once_after_auth_failure(self, client):
        account = {'account': {'planType': 'plus'}}
        c = client.return_value
        c.request.side_effect = [account, ProviderError('auth', 'expired'), account,
                                 {'rateLimits': {'primary': {'usedPercent': 65}}}]
        result = fetch('codex')
        self.assertEqual(result.quotas[0].remaining, 35)
        self.assertEqual(c.request.call_args_list[2].args, ('account/read', {'refreshToken': True}))
        c.close.assert_called_once()

    @patch('clawd_pet.providers.CodexClient')
    def test_codex_no_refresh_after_network_error(self, client):
        c = client.return_value
        c.request.side_effect = ProviderError('offline', 'network')
        self.assertEqual(fetch('codex').status, 'offline')
        c.request.assert_called_once()

    @patch('clawd_pet.providers.claude_session')
    @patch('clawd_pet.providers.executable', return_value='claude')
    @patch('subprocess.run', return_value=SimpleNamespace(stdout=b'{"loggedIn": true}'))
    @patch('clawd_pet.providers.request_json')
    def test_claude_waits_for_rotation_without_using_expired_token(self, request, run, exe, session):
        old = {'accessToken': 'old', 'refreshToken': 'example', 'expiresAt': 1}
        session.return_value = old
        self.assertEqual(fetch('claude').status, 'renewing')
        request.assert_not_called()
        session.side_effect = [old, {'accessToken': 'new'}]
        request.return_value = {'five_hour': {'utilization': 10}}
        self.assertEqual(fetch('claude').status, 'ok')
        self.assertEqual(request.call_args.args[1], 'new')

    @patch('clawd_pet.providers.antigravity_daemons', return_value=[])
    @patch('clawd_pet.providers.executable', return_value='agy')
    @patch('subprocess.run')
    def test_antigravity_native_cli_without_desktop(self, run, exe, daemons):
        bucket = {'id': 'gemini-week', 'window': 'weekly', 'remaining_fraction': 0.75,
                  'reset_time': '2026-12-21T12:00:00Z'}
        group = {'name': 'Gemini Models', 'buckets': [bucket]}
        payload = {'command': {'data': {'groups': [group]}}}
        run.return_value = SimpleNamespace(returncode=0, stdout=json.dumps(payload))
        result = fetch('antigravity')
        self.assertEqual(result.status, 'ok')
        self.assertEqual(result.quotas[0].label, 'Gemini · haftalık')
        self.assertEqual(result.quotas[0].remaining, 75)
        self.assertIsNotNone(result.quotas[0].resets_at)
        self.assertEqual(run.call_args.args[0], ['agy', 'usage', '--json'])

    @patch('clawd_pet.providers.antigravity_daemons', return_value=[{}])
    @patch('clawd_pet.providers.antigravity_local_request')
    @patch('clawd_pet.providers.antigravity_cli')
    def test_antigravity_does_not_bypass_429(self, cli, local, daemons):
        local.side_effect = HTTPError('http://localhost', 429, '', {'Retry-After': '45'}, None)
        self.assertEqual(fetch('antigravity').status, 'rate_limited')
        cli.assert_not_called()
