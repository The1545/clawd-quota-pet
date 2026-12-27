import json
import tempfile
import time
import unittest
from pathlib import Path

from aiohttp.test_utils import AioHTTPTestCase

from clawd_pet.mobile import create_pairing, decide_pairing, pop_pairing_request, pop_pet_action, public_status
from clawd_pet.mobile_server import COOKIE, make_app
from clawd_pet.storage import write_json


class MobileServerTests(AioHTTPTestCase):
    async def get_application(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        write_json(self.root / 'mobile-status.json', {
            'updated_at': time.time(),
            'state': 'idle',
            'attention': {'provider': 'claude', 'kind': 'permission', 'secret': 'hidden'},
            'providers': [
                {
                    'provider': 'claude',
                    'status': 'ok',
                    'plan': 'pro',
                    'fetched_at': time.time(),
                    'retry_at': 0,
                    'token': 'should-never-leak',
                    'quotas': [{'label': '5 saatlik', 'remaining': 72.0, 'resets_at': time.time() + 3600, 'disabled': False}],
                },
                {'provider': 'unknown', 'status': 'ok', 'quotas': []},
            ],
        })
        return make_app(root=self.root, origin='https://usage.example.com')

    def tearDown(self):
        super().tearDown()
        self.temp.cleanup()

    def _headers(self, post=False):
        headers = {'Host': 'usage.example.com'}
        if post:
            headers['Origin'] = 'https://usage.example.com'
        return headers

    async def test_rejects_wrong_host_and_origin(self):
        resp = await self.client.get('/', headers={'Host': 'evil.example'})
        self.assertEqual(resp.status, 421)
        resp = await self.client.post('/api/pair', json={'code': '12345678'}, headers={'Host': 'usage.example.com', 'Origin': 'https://evil.example'})
        self.assertEqual(resp.status, 403)

    async def test_serves_web_shell_and_assets_with_strict_csp(self):
        for path in ('/', '/app.js', '/style.css', '/sw.js', '/manifest.webmanifest', '/icon.svg', '/valley.svg',
                     '/apple-touch-icon.png', '/icon-192.png', '/icon-512.png',
                     '/assets/idle.gif', '/assets/idle-doze.gif', '/assets/ask.gif', '/assets/permission.gif', '/assets/thinking.gif', '/assets/offline.gif',
                     '/assets/claude.svg', '/assets/codex-white.svg', '/assets/codex-icon.png', '/assets/antigravity.svg'):
            resp = await self.client.get(path, headers=self._headers())
            self.assertEqual(resp.status, 200, path)
            self.assertIn("default-src 'self'", resp.headers.get('Content-Security-Policy', ''))
            expected_cache = 'public, max-age=86400' if path.startswith('/assets/') or path.endswith(('.png', '.svg')) else 'no-store'
            self.assertEqual(resp.headers.get('Cache-Control'), expected_cache, path)

    async def test_pairing_status_sanitization_and_logout(self):
        resp = await self.client.get('/api/status', headers=self._headers())
        self.assertEqual(resp.status, 401)

        code = create_pairing(self.root)
        bad = await self.client.post('/api/pair', json={'code': '00000000' if code != '00000000' else '11111111'}, headers=self._headers(post=True))
        self.assertEqual(bad.status, 401)

        ok = await self.client.post('/api/pair', json={'code': f'{code[:4]} {code[4:]}'}, headers=self._headers(post=True))
        self.assertEqual(ok.status, 200)
        cookie = ok.cookies.get(COOKIE)
        self.assertIsNotNone(cookie)

        status_resp = await self.client.get('/api/status', headers={**self._headers(), 'Cookie': f'{COOKIE}={cookie.value}'})
        self.assertEqual(status_resp.status, 200)
        payload = await status_resp.json()
        self.assertTrue(payload['online'])
        self.assertEqual(payload['state'], 'idle')
        self.assertEqual(payload['attention'], {'provider': 'claude', 'kind': 'permission'})
        self.assertEqual(len(payload['providers']), 1)
        self.assertNotIn('token', payload['providers'][0])

        out = await self.client.post('/api/logout', headers={**self._headers(post=True), 'Cookie': f'{COOKIE}={cookie.value}'})
        self.assertEqual(out.status, 200)
        after = await self.client.get('/api/status', headers={**self._headers(), 'Cookie': f'{COOKIE}={cookie.value}'})
        self.assertEqual(after.status, 401)

    async def test_pair_request_creates_desktop_bubble_signal_and_rate_limits(self):
        resp = await self.client.post('/api/pair/request', headers=self._headers(post=True))
        self.assertEqual(resp.status, 200)
        body = await resp.json()
        self.assertTrue(body['ok'])
        self.assertNotIn('code', body)

        again = await self.client.post('/api/pair/request', headers=self._headers(post=True))
        self.assertEqual(again.status, 429)

        req = pop_pairing_request(self.root)
        self.assertIsNotNone(req)
        code, expires, id_digest = req
        self.assertEqual(len(code), 8)
        self.assertTrue(code.isdigit())
        self.assertGreater(expires, time.time())
        self.assertTrue(id_digest)
        self.assertIsNone(pop_pairing_request(self.root))

        # Pending before desktop click
        req_id = body['request_id']
        pending = await self.client.post('/api/pair/poll', json={'request_id': req_id}, headers=self._headers(post=True))
        self.assertEqual(pending.status, 200)
        self.assertEqual((await pending.json())['status'], 'pending')

        # Approving on desktop grants cookie immediately and clears request
        decide_pairing(self.root, id_digest, True)
        approved = await self.client.post('/api/pair/poll', json={'request_id': req_id}, headers=self._headers(post=True))
        self.assertEqual(approved.status, 200)
        self.assertEqual((await approved.json())['status'], 'approved')
        self.assertIsNotNone(approved.cookies.get(COOKIE))

        # Replaying the same request_id is rejected
        replay = await self.client.post('/api/pair/poll', json={'request_id': req_id}, headers=self._headers(post=True))
        self.assertEqual(replay.status, 410)

        # Manual code pairing still works independently
        manual = create_pairing(self.root)
        ok = await self.client.post('/api/pair', json={'code': manual}, headers=self._headers(post=True))
        self.assertEqual(ok.status, 200)
        cookie = ok.cookies.get(COOKIE)

        # Unauthenticated pet action rejected
        unauth = await self.client.post('/api/pet/action', json={'action': 'sleep'}, headers=self._headers(post=True))
        self.assertEqual(unauth.status, 401)

        # Invalid action rejected
        bad = await self.client.post('/api/pet/action', json={'action': 'dance'}, headers={**self._headers(post=True), 'Cookie': f'{COOKIE}={cookie.value}'})
        self.assertEqual(bad.status, 400)

        # Valid sleep/wake/refresh actions queued for desktop
        slp = await self.client.post('/api/pet/action', json={'action': 'sleep'}, headers={**self._headers(post=True), 'Cookie': f'{COOKIE}={cookie.value}'})
        self.assertEqual(slp.status, 200)
        self.assertEqual(pop_pet_action(self.root), 'sleep')
        self.assertIsNone(pop_pet_action(self.root))

        wk = await self.client.post('/api/pet/action', json={'action': 'wake'}, headers={**self._headers(post=True), 'Cookie': f'{COOKIE}={cookie.value}'})
        self.assertEqual(wk.status, 200)
        self.assertEqual(pop_pet_action(self.root), 'wake')

        rf = await self.client.post('/api/pet/action', json={'action': 'refresh'}, headers={**self._headers(post=True), 'Cookie': f'{COOKIE}={cookie.value}'})
        self.assertEqual(rf.status, 200)
        self.assertEqual(pop_pet_action(self.root), 'refresh')

    async def test_session_read_failure_can_recover_without_pairing(self):
        code = create_pairing(self.root)
        ok = await self.client.post('/api/pair', json={'code': code}, headers=self._headers(post=True))
        headers = {**self._headers(), 'Cookie': f'{COOKIE}={ok.cookies[COOKIE].value}'}
        path = self.root/'mobile-sessions.json'
        saved = path.read_bytes()
        path.write_text('{')
        response = await self.client.get('/api/status', headers=headers)
        self.assertEqual(response.status, 503)
        path.write_bytes(saved)
        response = await self.client.get('/api/status', headers=headers)
        self.assertEqual(response.status, 200)
        write_json(path, {})
        response = await self.client.get('/api/status', headers=headers)
        self.assertEqual(response.status, 401)
        self.assertEqual((await response.json())['code'], 'unpaired')

    async def test_sse_events_requires_auth_and_streams_status(self):
        unauth = await self.client.get('/api/events', headers=self._headers())
        self.assertEqual(unauth.status, 401)

        code = create_pairing(self.root)
        ok = await self.client.post('/api/pair', json={'code': code}, headers=self._headers(post=True))
        self.assertEqual(ok.status, 200)
        cookie = ok.cookies.get(COOKIE)

        write_json(self.root / 'mobile-status.json', {
            'updated_at': time.time(),
            'state': 'idle',
            'clip': 'git-push',
            'active_provider': 'codex',
            'active_count': 2,
            'active_providers': {'codex': 'git-push', 'claude': 'writing', 'evil': 'bash', 'antigravity': 'not-a-clip'},
            'attention': None,
            'providers': [],
        })

        async with self.client.get('/api/events', headers={**self._headers(), 'Cookie': f'{COOKIE}={cookie.value}'}) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn('text/event-stream', resp.headers.get('Content-Type', ''))
            self.assertEqual(resp.headers.get('X-Accel-Buffering'), 'no')
            line = await resp.content.readline()
            self.assertTrue(line.startswith(b'data: '), line)
            payload = json.loads(line[6:].decode('utf-8'))
            self.assertTrue(payload['online'])
            self.assertEqual(payload['active_providers'], {'codex': 'git-push', 'claude': 'writing'})


class MobileSanitizeTests(unittest.TestCase):
    def test_stale_timestamp_marks_offline_and_clears_attention(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / 'mobile-status.json', {
                'updated_at': time.time() - 60,
                'state': 'attention',
                'attention': {'provider': 'codex', 'kind': 'question'},
                'active_providers': {'claude': 'writing'},
                'providers': [],
            })
            data = public_status(root)
            self.assertFalse(data['online'])
            self.assertEqual(data['state'], 'offline')
            self.assertIsNone(data['attention'])
            self.assertEqual(data['active_providers'], {})

    def test_active_providers_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / 'mobile-status.json', {
                'updated_at': time.time(),
                'state': 'idle',
                'active_providers': {'claude': 'testing', 'unknown': 'writing', 'codex': '../../etc/passwd'},
                'providers': [],
            })
            data = public_status(root)
            self.assertEqual(data['active_providers'], {'claude': 'testing'})


if __name__ == '__main__':
    unittest.main()
