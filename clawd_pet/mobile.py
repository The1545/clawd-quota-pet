"""Sanitized desktop-to-mobile status and local one-time pairing codes."""
import hashlib
import secrets
import time
from .storage import read_json, write_json
from .visuals import MYCLAWD_CLIPS


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def create_pairing(root):
    code = f'{secrets.randbelow(100_000_000):08d}'
    expires = time.time() + 300
    write_json(root / 'mobile-pairing.json', {'digest': digest(code), 'expires': expires, 'attempts': 0})
    return code


def request_pairing(root):
    code = create_pairing(root)
    expires = read_json(root / 'mobile-pairing.json', {}).get('expires', time.time() + 300)
    req_id = secrets.token_urlsafe(32)
    req_digest = digest(req_id)
    write_json(root / 'mobile-pairing-approval.json', {'id_digest': req_digest, 'status': 'pending', 'expires': expires})
    write_json(root / 'mobile-pairing-request.json', {'code': code, 'expires': expires, 'id_digest': req_digest})
    return code, expires, req_id


def pop_pairing_request(root):
    path = root / 'mobile-pairing-request.json'
    if not path.exists():
        return None
    data = read_json(path, {})
    try:
        path.unlink()
    except OSError:
        pass
    code = str(data.get('code', '')) if isinstance(data, dict) else ''
    expires = data.get('expires', 0) if isinstance(data, dict) else 0
    id_digest = str(data.get('id_digest', '')) if isinstance(data, dict) else ''
    if len(code) == 8 and code.isascii() and code.isdigit() and isinstance(expires, (int, float)) and expires > time.time():
        return code, float(expires), id_digest
    return None


def decide_pairing(root, id_digest, approved):
    if not id_digest:
        return
    entry = read_json(root / 'mobile-pairing-approval.json', {})
    if isinstance(entry, dict) and entry.get('id_digest') == id_digest and entry.get('status') == 'pending' and entry.get('expires', 0) > time.time():
        entry['status'] = 'approved' if approved else 'denied'
        write_json(root / 'mobile-pairing-approval.json', entry)
    write_json(root / 'mobile-pairing.json', {})


def queue_pet_action(root, action):
    if action not in ('wake', 'sleep', 'refresh'):
        return False
    write_json(root / 'mobile-pet-action.json', {'action': action, 'at': time.time()})
    return True


def pop_pet_action(root):
    path = root / 'mobile-pet-action.json'
    if not path.exists():
        return None
    data = read_json(path, {})
    try:
        path.unlink()
    except OSError:
        pass
    action = data.get('action') if isinstance(data, dict) else None
    at = data.get('at', 0) if isinstance(data, dict) else 0
    if action in ('wake', 'sleep', 'refresh') and isinstance(at, (int, float)) and time.time() - at < 30:
        return action
    return None


def export_status(controller):
    attention = controller.current_attention
    clip_name = getattr(controller.pet.animation, 'current_clip', 'idle-doze')
    att = getattr(controller, 'attention', None)
    active_provider = getattr(att, 'active_provider', '') if att and att.active else ''
    active_count = int(getattr(att, 'active_count', 0)) if att and att.active else 0
    raw_map = getattr(att, 'active_providers', {}) if att and att.active else {}
    active_providers = {
        p: a for p, a in raw_map.items()
        if p in ('claude', 'codex', 'antigravity') and isinstance(a, str) and a in MYCLAWD_CLIPS
    }
    payload = {
        'updated_at': time.time(),
        'refresh_at': min(s['not_before'] for s in controller.schedule.state.values()),
        'state': controller.pet.animation.state,
        'clip': clip_name if clip_name in MYCLAWD_CLIPS else 'idle-doze',
        'active_provider': active_provider if active_provider in ('claude', 'codex', 'antigravity') else '',
        'active_count': max(0, min(99, active_count)),
        'active_providers': active_providers,
        'attention': ({'provider': attention['provider'], 'kind': attention['kind']} if attention else None),
        'providers': [
            {'provider': s.provider, 'status': s.status, 'plan': s.plan,
             'fetched_at': s.fetched_at, 'retry_at': s.retry_at,
             'quotas': [{'label': q.label, 'remaining': q.remaining,
                         'resets_at': q.resets_at, 'disabled': q.disabled} for q in s.quotas]}
            for s in controller.snapshots.values()
        ],
    }
    write_json(controller.store.root / 'mobile-status.json', payload)


def public_status(root):
    """Allowlist twice: never expose raw logs, credentials, errors or session IDs."""
    data = read_json(root / 'mobile-status.json', {})
    now = time.time()
    online = now - data.get('updated_at', 0) < 20
    attention = data.get('attention')
    if not online or not isinstance(attention, dict) or attention.get('provider') not in ('claude', 'codex', 'antigravity'):
        attention = None
    elif attention.get('kind') in ('permission', 'question', 'notice'):
        attention = {k: attention[k] for k in ('provider', 'kind')}
    else:
        attention = None
    clip_name = data.get('clip')
    if not online or clip_name not in MYCLAWD_CLIPS:
        clip_name = 'offline' if not online else 'idle-doze'
    active_provider = data.get('active_provider', '')
    if not online or active_provider not in ('claude', 'codex', 'antigravity'):
        active_provider = ''
    active_count = data.get('active_count', 0)
    active_count = active_count if online and isinstance(active_count, int) and 0 <= active_count <= 99 else 0
    raw_providers = data.get('active_providers', {})
    active_providers = {}
    if online and isinstance(raw_providers, dict):
        for p, a in raw_providers.items():
            if p in ('claude', 'codex', 'antigravity') and isinstance(a, str) and a in MYCLAWD_CLIPS:
                active_providers[p] = a
    result = {'refresh_at': data.get('refresh_at', 0), 'updated_at': data.get('updated_at', 0), 'online': online,
              'state': data.get('state', 'sleeping') if online else 'offline',
              'clip': clip_name,
              'active_provider': active_provider,
              'active_count': active_count,
              'active_providers': active_providers,
              'attention': attention, 'providers': []}
    for p in data.get('providers', []):
        if p.get('provider') not in ('claude', 'codex', 'antigravity'):
            continue
        row = {k: p.get(k) for k in ('provider', 'status', 'plan', 'fetched_at', 'retry_at')}
        row['quotas'] = [{k: q.get(k) for k in ('label', 'remaining', 'resets_at', 'disabled')} for q in p.get('quotas', [])]
        result['providers'].append(row)
    return result
