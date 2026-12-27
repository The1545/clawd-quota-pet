"""Loopback-only mobile UI, intended for the user's Cloudflare Tunnel."""
import argparse
import asyncio
import hmac
import json
import secrets
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web
from .mobile import digest, public_status, queue_pet_action, request_pairing
from .storage import data_dir, read_json, write_json
from .visuals import MYCLAWD_CLIPS

ROOT = Path(__file__).parent
COOKIE = '__Host-clawd'
COOKIE_AGE = 400 * 86400
SESSION_AGE = 100 * 365 * 86400


def make_app(root=None, origin='https://usage.example.com'):
    root = Path(root) if root is not None else data_dir()
    origin = origin.rstrip('/')
    expected_host = urlsplit(origin).netloc
    attempts = deque()
    pair_requests = deque()
    stopping = asyncio.Event()
    files = {'/': ROOT/'web/index.html', '/app.js': ROOT/'web/app.js',
             '/style.css': ROOT/'web/style.css', '/sw.js': ROOT/'web/sw.js',
             '/manifest.webmanifest': ROOT/'web/manifest.webmanifest',
             '/valley.svg': ROOT/'web/valley.svg',
             '/icon.svg': ROOT/'web/icon.svg',
             '/apple-touch-icon.png': ROOT/'web/apple-touch-icon.png',
             '/apple-touch-icon-precomposed.png': ROOT/'web/apple-touch-icon.png',
             '/icon-192.png': ROOT/'web/icon-192.png',
             '/icon-512.png': ROOT/'web/icon-512.png'}
    for name in MYCLAWD_CLIPS:
        files[f'/assets/{name}.gif'] = ROOT/'assets/myclawd'/f'{name}.gif'
    for name in ('claude', 'codex-white', 'antigravity'):
        files[f'/assets/{name}.svg'] = ROOT/'assets'/f'{name}.svg'
    files['/assets/codex-icon.png'] = ROOT/'assets/codex-icon.png'

    def sessions():
        try:
            records = json.loads((root/'mobile-sessions.json').read_text(encoding='utf-8'))
            if not isinstance(records, dict) or not all(type(v) in (int, float) for v in records.values()):
                raise ValueError
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            raise web.HTTPServiceUnavailable(text='Oturumlar geçici olarak okunamıyor.') from None
        return {k: v for k, v in records.items() if v > time.time()}

    def authenticated(request):
        token = request.cookies.get(COOKIE, '')
        return 20 <= len(token) <= 128 and digest(token) in sessions()

    @web.middleware
    async def guard(request, handler):
        if request.host != expected_host:
            response = web.Response(status=421, text='Geçersiz adres')
        elif request.method == 'POST' and request.headers.get('Origin') != origin:
            response = web.Response(status=403, text='Geçersiz kaynak')
        else:
            try:
                response = await handler(request)
            except web.HTTPException as exc:
                response = web.Response(status=exc.status, text=exc.text)
        cache_control = (
            'public, max-age=86400'
            if request.method in ('GET', 'HEAD') and (request.path.startswith('/assets/') or request.path.endswith(('.png', '.svg')))
            else 'no-store'
        )
        response.headers.update({
            'Cache-Control': cache_control, 'X-Content-Type-Options': 'nosniff',
            'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
            'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; worker-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
        })
        return response

    async def asset(request):
        path = files.get(request.path)
        if path is None:
            raise web.HTTPNotFound()
        content_type = {'.html':'text/html', '.js':'text/javascript', '.css':'text/css',
                        '.svg':'image/svg+xml', '.gif':'image/gif', '.png':'image/png',
                        '.webmanifest':'application/manifest+json'}[path.suffix]
        return web.Response(body=path.read_bytes(), content_type=content_type)

    async def status(request):
        if not authenticated(request):
            return web.json_response({'code': 'unpaired', 'error': 'Eşleştirme gerekli'}, status=401)
        response = web.json_response(public_status(root))
        response.set_cookie(COOKIE, request.cookies[COOKIE], max_age=COOKIE_AGE, secure=True, httponly=True, samesite='Strict', path='/')
        return response

    async def events(request):
        if not authenticated(request):
            return web.json_response({'code': 'unpaired', 'error': 'Eşleştirme gerekli'}, status=401)
        response = web.StreamResponse(
            status=200,
            headers={
                'Content-Type': 'text/event-stream; charset=utf-8',
                'Cache-Control': 'no-store',
                'Connection': 'keep-alive',
                'X-Accel-Buffering': 'no',
            },
        )
        await response.prepare(request)
        last_payload = ''
        last_ping = time.monotonic()
        try:
            while not stopping.is_set() and authenticated(request):
                payload = public_status(root)
                encoded = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
                # A data heartbeat also reaches the browser's EventSource watchdog.
                if encoded != last_payload or time.monotonic() - last_ping >= 15:
                    last_payload = encoded
                    await asyncio.wait_for(response.write(f'data: {encoded}\n\n'.encode('utf-8')), timeout=10)
                    last_ping = time.monotonic()
                try:
                    await asyncio.wait_for(stopping.wait(), timeout=0.5)
                    break
                except asyncio.TimeoutError:
                    pass
        except (asyncio.TimeoutError, ConnectionResetError, BrokenPipeError, RuntimeError, web.HTTPServiceUnavailable):
            pass
        return response

    async def pair_request(request):
        now = time.time()
        while pair_requests and pair_requests[0] < now - 300:
            pair_requests.popleft()
        if pair_requests and now - pair_requests[-1] < 15:
            wait = max(1, int(15 - (now - pair_requests[-1]) + 0.99))
            return web.json_response(
                {'error': f'Yeni kod istemeden önce {wait} sn bekle.', 'cooldown': wait},
                status=429,
                headers={'Retry-After': str(wait)},
            )
        if len(pair_requests) >= 5:
            return web.json_response(
                {'error': 'Çok fazla kod istendi. Birkaç dakika bekle.'},
                status=429,
                headers={'Retry-After': '60'},
            )
        pair_requests.append(now)
        _, expires, req_id = request_pairing(root)
        return web.json_response({'ok': True, 'cooldown': 15, 'request_id': req_id, 'expires': expires})

    def new_session(now):
        records = sessions()
        records = dict(sorted(records.items(), key=lambda item: item[1])[-19:])
        token = secrets.token_urlsafe(32)
        records[digest(token)] = now + SESSION_AGE
        write_json(root/'mobile-sessions.json', records)
        return token

    async def pair_poll(request):
        now = time.time()
        try:
            body = await request.json()
            req_id = str(body.get('request_id', ''))
        except (ValueError, AttributeError, TypeError):
            return web.json_response({'status': 'invalid', 'error': 'Geçersiz istek.'}, status=400)
        if not (20 <= len(req_id) <= 128):
            return web.json_response({'status': 'invalid', 'error': 'Geçersiz istek.'}, status=400)
        entry = read_json(root/'mobile-pairing-approval.json', {})
        if not isinstance(entry, dict) or entry.get('expires', 0) <= now:
            return web.json_response({'status': 'expired', 'error': 'İsteğin süresi doldu. Tekrar dene.'}, status=410)
        if not hmac.compare_digest(entry.get('id_digest', ''), digest(req_id)):
            return web.json_response({'status': 'expired', 'error': 'Yeni bir istek gönderildi.'}, status=409)
        state = entry.get('status')
        if state == 'pending':
            return web.json_response({'status': 'pending'})
        token = new_session(now) if state == 'approved' else None
        write_json(root/'mobile-pairing-approval.json', {})
        write_json(root/'mobile-pairing.json', {})
        try:
            (root/'mobile-pairing-request.json').unlink()
        except OSError:
            pass
        if state != 'approved':
            return web.json_response({'status': 'denied', 'error': 'Bağlantı isteği bilgisayardan reddedildi.'}, status=403)
        response = web.json_response({'status': 'approved', 'ok': True})
        response.set_cookie(COOKIE, token, max_age=COOKIE_AGE, secure=True, httponly=True, samesite='Strict', path='/')
        return response

    async def pair(request):
        now = time.time()
        while attempts and attempts[0] < now-60:
            attempts.popleft()
        if len(attempts) >= 10:
            return web.json_response({'error': 'Bir dakika bekleyip tekrar dene.'}, status=429, headers={'Retry-After': '60'})
        attempts.append(now)
        try:
            body = await request.json()
            code = str(body.get('code', '')).replace(' ', '')
        except (ValueError, AttributeError, TypeError):
            return web.json_response({'error': 'Geçersiz kod'}, status=400)
        entry = read_json(root/'mobile-pairing.json', {})
        valid = (len(code) == 8 and code.isascii() and code.isdigit()
                 and entry.get('expires', 0) > now and entry.get('attempts', 0) < 5
                 and hmac.compare_digest(entry.get('digest', ''), digest(code)))
        if not valid:
            if entry:
                entry['attempts'] = entry.get('attempts', 0)+1
                write_json(root/'mobile-pairing.json', entry)
            return web.json_response({'error': 'Kod geçersiz veya süresi doldu. Clawd’dan yeni kod al.'}, status=401)
        token = new_session(now)
        write_json(root/'mobile-pairing.json', {})
        write_json(root/'mobile-pairing-approval.json', {})
        try:
            (root/'mobile-pairing-request.json').unlink()
        except OSError:
            pass
        response = web.json_response({'ok': True})
        response.set_cookie(COOKIE, token, max_age=COOKIE_AGE, secure=True, httponly=True, samesite='Strict', path='/')
        return response

    async def logout(request):
        records = sessions()
        records.pop(digest(request.cookies.get(COOKIE, '')), None)
        write_json(root/'mobile-sessions.json', records)
        response = web.json_response({'ok': True})
        response.del_cookie(COOKIE, path='/', secure=True, httponly=True, samesite='Strict')
        return response

    async def pet_action(request):
        if not authenticated(request):
            return web.json_response({'code': 'unpaired', 'error': 'Eşleştirme gerekli'}, status=401)
        try:
            body = await request.json()
            action = str(body.get('action', ''))
        except (ValueError, AttributeError, TypeError):
            return web.json_response({'error': 'Geçersiz işlem'}, status=400)
        if not queue_pet_action(root, action):
            return web.json_response({'error': 'Geçersiz işlem'}, status=400)
        return web.json_response({'ok': True, 'action': action})

    async def on_shutdown(_app):
        stopping.set()

    app = web.Application(middlewares=[guard], client_max_size=1024)
    app.on_shutdown.append(on_shutdown)
    app.router.add_get('/api/status', status)
    app.router.add_get('/api/events', events)
    app.router.add_post('/api/pet/action', pet_action)
    app.router.add_post('/api/pair/request', pair_request)
    app.router.add_post('/api/pair/poll', pair_poll)
    app.router.add_post('/api/pair', pair)
    app.router.add_post('/api/logout', logout)
    for path in files:
        app.router.add_get(path, asset)
    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=48761)
    parser.add_argument('--origin', default='https://usage.example.com')
    args = parser.parse_args()
    web.run_app(make_app(origin=args.origin), host='127.0.0.1', port=args.port, access_log=None, print=None)


if __name__ == '__main__':
    main()
