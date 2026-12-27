"""Local attention events; never approves an action or sends an AI response."""
import json
import os
from pathlib import Path
import re
import time

from PySide6.QtCore import QObject, QProcess, QTimer, Signal


NAMES = {'claude': 'Claude', 'codex': 'Codex', 'antigravity': 'Antigravity'}

_UUID_RE = re.compile(r'([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})$')
_ROLLOUT_TAIL_BYTES = 16 * 1024 * 1024
_ACTIVE_SILENT_TTL = 600

# Match only explicit prompt phrases so completed-turn summaries never raise fake alerts.
_PERMISSION_PROMPT_RE = re.compile(
    r'\b(?:permission (?:required|needed|request(?:ed)?)|wants?(?: your)? permission'
    r'|(?:awaiting|requires?|waiting for)(?: your)? (?:permission|approval)'
    r'|approve or deny|izin bekliyor|izin istiyor|izin gerekiyor'
    r'|onay bekliyor|onay istiyor|onay gerekiyor)\b'
)
_QUESTION_PROMPT_RE = re.compile(
    r'\b(?:needs?(?: your)? input'
    r'|waiting for (?:you|your input|your reply|your response|an answer)'
    r'|has a question for you|soru soruyor|yanıt bekliyor|cevap bekliyor'
    r'|sizden (?:yanıt|cevap) bekliyor)\b'
)

_CODEX_TOOL_ACTIVITIES = {
    'exec': 'bash', 'shell': 'bash', 'bash': 'bash', 'exec_command': 'bash',
    'js_repl': 'bash', 'apply_patch': 'writing', 'write_file': 'writing',
    'edit_file': 'writing', 'read_file': 'reading', 'view_image': 'reading',
    'list_dir': 'reading', 'web_search': 'search', 'search_web': 'search',
    'spawn_agent': 'agent', 'wait_agent': 'agent',
}

# Multi-AI arbitration priority (higher wins; ties broken by most recent event).
ACTIVITY_PRIORITY = {
    'permission': 100,
    'question': 90,
    'tool-failure': 75,
    'deploy': 60,
    'git-push': 58,
    'git-pr': 56,
    'git-commit': 54,
    'git': 50,
    'testing': 46,
    'build': 44,
    'debug': 42,
    'database': 40,
    'browser': 38,
    'agent': 36,
    'search': 34,
    'web-fetch': 32,
    'bash': 30,
    'writing': 26,
    'reading': 22,
    'thinking': 15,
    'done': 10,
}

ACTIVITY_LABELS = {
    'writing': 'Kod yazıyor',
    'reading': 'Dosya okuyor',
    'bash': 'Terminalde',
    'git': 'Git işlemi',
    'git-commit': 'Commit atıyor',
    'git-push': 'Push gönderiyor',
    'git-pr': 'PR işlemi',
    'search': 'Web arıyor',
    'web-fetch': 'Sayfa getiriyor',
    'browser': 'Tarayıcıda',
    'testing': 'Test çalıştırıyor',
    'build': 'Derliyor',
    'deploy': 'Deploy ediyor',
    'database': 'Veritabanında',
    'debug': 'Hata ayıklıyor',
    'agent': 'Alt ajan çalışıyor',
    'tool-failure': 'Araç hatası',
    'done': 'Tamamlandı!',
    'thinking': 'Çalışıyor',
}


def desktop_event(message):
    if message.get('member') != 'Notify':
        return None
    args = (message.get('payload') or {}).get('data', [])
    if len(args) < 7:
        return None
    hints = args[6] if isinstance(args[6], dict) else {}
    identity = str(args[0]).lower() + ' ' + str(hints.get('desktop-entry', '')).lower()
    provider = next((p for p, aliases in {'codex': ['codex', 'chatgpt'], 'claude': ['claude'],
                                         'antigravity': ['antigravity']}.items()
                     if any(a in identity for a in aliases)), None)
    if not provider:
        return None
    text = (str(args[3]) + ' ' + str(args[4])).lower()
    if _PERMISSION_PROMPT_RE.search(text):
        kind = 'permission'
    elif _QUESTION_PROMPT_RE.search(text):
        kind = 'question'
    else:
        kind = 'notice'
    return {'provider': provider, 'kind': kind, 'session': 'desktop', 'call': '', 'created': time.time()}


class AttentionMonitor(QObject):
    changed = Signal(object)
    activity_changed = Signal(bool)

    def __init__(self, root, parent=None, desktop=True, codex_dir=None, claude_dir=None):
        super().__init__(parent)
        self.root = Path(root) / 'attention-events'
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.pending = {}
        self.last_shown = None
        self.working = {}
        self.activities = {}
        self.hook_working_at = {}
        self.hook_idle_at = {}
        self.ephemeral = None  # (activity, provider, expires_at)
        self.active = False
        self.current_activity = 'thinking'
        self.active_provider = ''
        self.active_count = 0
        self.active_providers = {}
        self.codex_files = {}
        self.claude_files = {}
        self.codex_dir = Path(codex_dir) if codex_dir is not None else Path.home() / '.codex/sessions'
        self.claude_dir = Path(claude_dir) if claude_dir is not None else Path.home() / '.claude/sessions'
        self.scan_count = 0
        self.track_codex = desktop
        self.buffer = b''
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(700)
        self.process = None
        if desktop and os.name != 'nt':
            self.process = QProcess(self)
            self.process.setProgram('busctl')
            self.process.setArguments(['--user', '--json=short',
                '--match=type=method_call,interface=org.freedesktop.Notifications,member=Notify', 'monitor'])
            self.process.readyReadStandardOutput.connect(self.read_desktop)
            self.process.start()

    def read_desktop(self):
        self.buffer += bytes(self.process.readAllStandardOutput())
        while b'\n' in self.buffer:
            line, self.buffer = self.buffer.split(b'\n', 1)
            try:
                event = desktop_event(json.loads(line))
                if event:
                    self.accept(event)
            except (ValueError, TypeError, AttributeError):
                pass
        if len(self.buffer) > 262144:
            self.buffer = b''

    def _clear_pending(self, provider, session, kind, call='', ended=False):
        for key, old in list(self.pending.items()):
            same_session = key[:2] == (provider, session)
            stale_desktop = session != 'desktop' and key[:2] == (provider, 'desktop')
            if not (same_session or stale_desktop):
                continue
            if kind == 'idle' and not ended and old['kind'] == 'question':
                continue
            if stale_desktop and kind in {'resolved', 'tool-failure'} and old['kind'] == 'question':
                continue
            if same_session and kind in {'resolved', 'tool-failure'} and call:
                if old.get('call') and old.get('call') != call:
                    continue
                if not old.get('call') and old['kind'] == 'question':
                    continue
            self.pending.pop(key, None)

    def _finish_session(self, key, aborted=False, now=None):
        now = time.time() if now is None else now
        was_working = key in self.working
        self.working.pop(key, None)
        self.activities.pop(key, None)
        self._clear_pending(key[0], key[1], 'idle', ended=aborted)
        if was_working and not aborted and not self.working:
            self.ephemeral = ('done', key[0], now + 3.2)

    @staticmethod
    def _pid_alive(pid):
        if not isinstance(pid, int) or pid <= 0:
            return False
        if os.name == 'nt':
            from .windows import pid_alive
            return pid_alive(pid)
        return os.path.exists(f'/proc/{pid}')

    def accept(self, event):
        if not isinstance(event, dict) or event.get('provider') not in NAMES:
            return
        created = event.get('created', 0)
        if not isinstance(created, (float, int)) or not time.time()-120 <= created <= time.time()+5:
            return
        provider, session, kind = event['provider'], str(event.get('session', 'desktop')), event.get('kind')
        call = str(event.get('call', ''))
        if kind in {'clear', 'resolved', 'working', 'idle', 'activity', 'tool-failure'}:
            self._clear_pending(provider, session, kind, call, bool(event.get('ended')))
            now = time.time()
            key = (provider, session)
            if kind in {'working', 'resolved', 'activity', 'tool-failure'}:
                self.working[key] = now
                self.hook_working_at[key] = max(self.hook_working_at.get(key, 0.0), float(created))
                if self.ephemeral and self.ephemeral[0] == 'done':
                    self.ephemeral = None
                if kind == 'activity':
                    act = event.get('activity', 'thinking')
                    if act in ACTIVITY_PRIORITY:
                        self.activities[key] = (act, now)
                elif kind == 'working':
                    self.activities.setdefault(key, ('thinking', now))
                elif kind == 'tool-failure':
                    self.ephemeral = ('tool-failure', provider, now + 4.0)
            elif kind == 'idle':
                self.hook_idle_at[key] = max(self.hook_idle_at.get(key, 0.0), float(created))
                self._finish_session(key, aborted=bool(event.get('ended')), now=now)
        elif kind in {'permission', 'question', 'notice'}:
            if session == 'desktop' and any(v['provider'] == provider and v['kind'] == kind for v in self.pending.values()):
                return
            if session != 'desktop':
                self.pending = {k: v for k, v in self.pending.items()
                                if not (v['provider'] == provider and v['kind'] == kind and v['session'] == 'desktop')}
            key = (provider, session, kind, call)
            self.pending.setdefault(key, {**event, 'key': key})
        self.update_current()

    def update_current(self):
        now = time.time()
        self.pending = {k: v for k, v in self.pending.items() if now-v['created'] < (8 if v['kind'] == 'notice' else 3600)}
        self.working = {k: v for k, v in self.working.items() if now-v < _ACTIVE_SILENT_TTL}
        self.activities = {k: v for k, v in self.activities.items() if k in self.working}
        self.hook_working_at = {k: v for k, v in self.hook_working_at.items() if now-v < 3600}
        self.hook_idle_at = {k: v for k, v in self.hook_idle_at.items() if now-v < 3600}
        if self.ephemeral and now >= self.ephemeral[2]:
            self.ephemeral = None
        # Arbitrate winning activity across all simultaneous AI sessions.
        winner_act, winner_provider = 'thinking', ''
        per_provider = {}
        if self.working:
            best = None
            for key in self.working:
                act, ts = self.activities.get(key, ('thinking', self.working[key]))
                # Decay specific tool activities back to thinking after 45s of silence.
                if act != 'thinking' and now - ts > 45:
                    act = 'thinking'
                score = (ACTIVITY_PRIORITY.get(act, 0), ts)
                prov = key[0]
                if prov not in per_provider or score > per_provider[prov][0]:
                    per_provider[prov] = (score, act)
                if best is None or score > best[0]:
                    best = (score, act, prov)
            if best:
                winner_act, winner_provider = best[1], best[2]
        if self.ephemeral and (self.ephemeral[0] == 'tool-failure' or not self.working):
            winner_act, winner_provider = self.ephemeral[0], self.ephemeral[1]
        active_providers = {p: info[1] for p, info in per_provider.items()}
        prev_sig = (self.active, self.current_activity, self.active_provider, self.active_count, tuple(sorted(self.active_providers.items())))
        self.current_activity = winner_act
        self.active_provider = winner_provider
        self.active_count = len(self.working)
        self.active_providers = active_providers
        active = bool(self.working)
        self.active = active
        new_sig = (self.active, self.current_activity, self.active_provider, self.active_count, tuple(sorted(self.active_providers.items())))
        if new_sig != prev_sig:
            self.activity_changed.emit(active)
        # Fast auto-approval/answered questions disappear before any animation.
        ready = [v for v in self.pending.values() if now-v['created'] >= .8]
        event = max(ready, key=lambda x: (ACTIVITY_PRIORITY.get(x['kind'], 0), -x['created'])) if ready else None
        key = event['key'] if event else None
        if key != self.last_shown:
            self.last_shown = key
            self.changed.emit(event)

    def acknowledge(self):
        if self.last_shown:
            self.pending.pop(self.last_shown, None)
        self.update_current()

    def poll(self):
        paths = sorted(self.root.glob('*.json'), key=lambda p: p.name)[:200]
        events = []
        for path in paths:
            try:
                if not path.is_symlink() and path.stat().st_size <= 4096:
                    events.append(json.loads(path.read_text(encoding='utf-8-sig')))
                path.unlink()
            except (OSError, ValueError):
                continue
        for event in sorted((e for e in events if isinstance(e, dict)), key=lambda e: e.get('created', 0)):
            self.accept(event)
        if self.track_codex:
            self.scan_count += 1
            self.read_codex_activity()
            self.read_claude_activity()
        self.update_current()

    @staticmethod
    def _fallback_codex_sid(path):
        m = _UUID_RE.search(path.stem)
        return m.group(1) if m else path.stem

    def read_codex_activity(self):
        # Read lifecycle & tool names only. Never inspect or store message text,
        # tool arguments, prompts, reasoning or credentials.
        from datetime import datetime, timedelta
        now = time.time()
        paths = []
        for day in (datetime.now(), datetime.now()-timedelta(days=1)):
            paths.extend((self.codex_dir/day.strftime('%Y/%m/%d')).glob('*.jsonl'))
        paths = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)[:20]
        for path in paths:
            try:
                stat = path.stat()
                if now - stat.st_mtime > 3600 and path not in self.codex_files:
                    continue
                prev = self.codex_files.get(path)
                if prev and prev['size'] == stat.st_size and prev['mtime_ns'] == stat.st_mtime_ns:
                    continue
                if prev and prev['size'] <= stat.st_size:
                    entry = dict(prev)
                    offset = prev['size']
                else:
                    entry = {
                        'sid': self._fallback_codex_sid(path),
                        'state': 'idle',
                        'aborted': False,
                        'tool': None,
                        'tool_ts': 0.0,
                    }
                    offset = max(0, stat.st_size - _ROLLOUT_TAIL_BYTES) if stat.st_size > _ROLLOUT_TAIL_BYTES else 0
                with path.open('rb') as stream:
                    if not prev and offset > 0:
                        head = stream.readline()
                        try:
                            meta = json.loads(head)
                            if meta.get('type') == 'session_meta':
                                sid = (meta.get('payload') or {}).get('id')
                                if isinstance(sid, str) and sid:
                                    entry['sid'] = sid
                        except (ValueError, TypeError, AttributeError):
                            pass
                    stream.seek(offset)
                    if offset > 0 and not prev:
                        stream.readline()
                    for line in stream:
                        if b'"event_msg"' not in line and b'"session_meta"' not in line and b'"response_item"' not in line:
                            continue
                        try:
                            data = json.loads(line)
                            dtype = data.get('type')
                            payload = data.get('payload', {})
                            if not isinstance(payload, dict):
                                continue
                            if dtype == 'session_meta':
                                sid = payload.get('id')
                                if isinstance(sid, str) and sid:
                                    entry['sid'] = sid
                            elif dtype == 'event_msg':
                                name = payload.get('type')
                                if name == 'task_started':
                                    entry['state'] = 'active'
                                    entry['aborted'] = False
                                elif name in {'task_complete', 'turn_aborted'}:
                                    entry['state'] = 'idle'
                                    entry['aborted'] = (name == 'turn_aborted')
                                    entry['tool'] = None
                            elif dtype == 'response_item' and payload.get('type') in {'function_call', 'custom_tool_call'}:
                                act = _CODEX_TOOL_ACTIVITIES.get(str(payload.get('name', '')).lower())
                                if act:
                                    entry['tool'] = act
                                    entry['tool_ts'] = stat.st_mtime
                        except (ValueError, TypeError, AttributeError):
                            continue
                entry['size'] = stat.st_size
                entry['mtime_ns'] = stat.st_mtime_ns
                entry['mtime'] = stat.st_mtime
                self.codex_files[path] = entry
            except OSError:
                continue

        latest_by_sid = {}
        for entry in self.codex_files.values():
            sid = entry['sid']
            cur = latest_by_sid.get(sid)
            if cur is None or entry['mtime'] > cur['mtime']:
                latest_by_sid[sid] = entry

        for sid, entry in latest_by_sid.items():
            key = ('codex', sid)
            mtime = entry['mtime']
            if entry['state'] == 'active' and now - mtime < _ACTIVE_SILENT_TTL:
                idle_at = self.hook_idle_at.get(key, 0.0)
                if mtime >= idle_at + 0.5 or key not in self.hook_idle_at:
                    self.working[key] = max(self.working.get(key, 0.0), mtime)
                    if self.ephemeral and self.ephemeral[0] == 'done':
                        self.ephemeral = None
                    self._clear_pending('codex', sid, 'working')
                    cur_act, cur_ts = self.activities.get(key, ('thinking', 0.0))
                    if entry['tool'] and (cur_act == 'thinking' or (mtime >= cur_ts and mtime - cur_ts > 2.0)):
                        self.activities[key] = (entry['tool'], mtime)
            else:
                if key in self.working and self.hook_working_at.get(key, 0.0) <= mtime + 0.5:
                    self._finish_session(key, aborted=entry['aborted'], now=now)

    def read_claude_activity(self):
        # Read only PID, sessionId and status enums from Claude sessions.
        if not self.claude_dir.exists():
            return
        now = time.time()
        try:
            paths = sorted(self.claude_dir.glob('*.json'), key=lambda p: p.stat().st_mtime, reverse=True)[:20]
        except OSError:
            return
        for path in paths:
            try:
                stat = path.stat()
                if now - stat.st_mtime > 3600 and path not in self.claude_files:
                    continue
                prev = self.claude_files.get(path)
                if prev and prev['size'] == stat.st_size and prev['mtime_ns'] == stat.st_mtime_ns:
                    entry = prev
                else:
                    data = json.loads(path.read_text(encoding='utf-8-sig'))
                    sid = str(data.get('sessionId', ''))
                    pid = data.get('pid')
                    status = str(data.get('status', ''))
                    if not sid:
                        continue
                    entry = {'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns, 'mtime': stat.st_mtime,
                             'sid': sid, 'pid': pid, 'status': status}
                    self.claude_files[path] = entry
                key = ('claude', entry['sid'])
                mtime = entry['mtime']
                alive = self._pid_alive(entry['pid'])
                if not alive:
                    if key in self.working:
                        self._finish_session(key, aborted=True, now=now)
                elif entry['status'] in {'busy', 'shell'} and now - mtime < _ACTIVE_SILENT_TTL:
                    idle_at = self.hook_idle_at.get(key, 0.0)
                    if mtime >= idle_at + 0.5 or key not in self.hook_idle_at:
                        self.working[key] = max(self.working.get(key, 0.0), mtime)
                        if self.ephemeral and self.ephemeral[0] == 'done':
                            self.ephemeral = None
                        self._clear_pending('claude', entry['sid'], 'working')
                elif entry['status'] == 'idle':
                    if key in self.working and self.hook_working_at.get(key, 0.0) <= mtime + 0.5:
                        self._finish_session(key, aborted=False, now=now)
            except (OSError, ValueError, TypeError, AttributeError):
                continue

    def close(self):
        self.timer.stop()
        if self.process and self.process.state() != QProcess.NotRunning:
            self.process.terminate()
            if not self.process.waitForFinished(500):
                self.process.kill()
                self.process.waitForFinished(500)
