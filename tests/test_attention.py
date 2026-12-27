import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from clawd_pet.attention import AttentionMonitor, desktop_event
from clawd_pet.attention_hook import normalize, publish
from clawd_pet.integrations import SCRIPT, install_hooks, merge


class AttentionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.monitor = AttentionMonitor(self.root, desktop=False)

    def tearDown(self):
        self.monitor.close()
        self.temp.cleanup()

    def event(self, provider='claude', kind='permission', session='test', **extra):
        return dict(provider=provider, kind=kind, session=session, call='call1', created=time.time()-1, **extra)

    def test_permission_hook_never_stores_prompt_or_command(self):
        event = normalize('claude', {'hook_event_name': 'PermissionRequest', 'session_id': 'test',
                                    'tool_input': {'command': 'PRIVATE'}, 'prompt': 'PRIVATE'})
        publish(event, self.root)
        text = next((self.root/'attention-events').glob('*.json')).read_text()
        self.assertNotIn('PRIVATE', text)
        self.assertEqual(json.loads(text)['kind'], 'permission')

    def test_hook_exits_silently_without_approval_output(self):
        result = subprocess.run([sys.executable, str(SCRIPT), 'claude'],
            input=json.dumps({'hook_event_name': 'PermissionRequest', 'session_id': 'test'}),
            text=True, capture_output=True, env={**os.environ, 'CLAWD_DATA_DIR': str(self.root)})
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))

    def test_idle_prompt_is_not_a_question(self):
        self.assertIsNone(normalize('claude', {'hook_event_name': 'Notification', 'notification_type': 'idle_prompt'}))

    def test_antigravity_native_schema(self):
        event = normalize('antigravity', {'hookEventName': 'PreToolUse', 'conversationId': 'a',
                                         'toolCall': {'name': 'ask_question', 'id': 'b', 'args': {'private': 'value'}}})
        self.assertEqual((event['kind'], event['session'], event['call']), ('question', 'a', 'b'))

    def test_fast_auto_approval_never_raises_alert(self):
        changes = []
        self.monitor.changed.connect(changes.append)
        event = self.event(); event['created'] = time.time()
        self.monitor.accept(event)
        self.monitor.accept({**event, 'kind': 'resolved'})
        self.assertEqual(changes, [])

    def test_unrelated_session_cannot_clear_alert(self):
        self.monitor.accept(self.event())
        self.monitor.accept(self.event(kind='clear', session='other'))
        self.assertIsNotNone(self.monitor.last_shown)
        self.monitor.accept(self.event(kind='clear'))
        self.assertIsNone(self.monitor.last_shown)

    def test_async_question_survives_tool_return_and_stop(self):
        self.assertIsNone(normalize('codex', {'hook_event_name': 'PostToolUse', 'tool_name': 'request_user_input_async'}))
        self.monitor.accept(self.event(kind='question'))
        self.monitor.accept(self.event(kind='idle'))
        self.assertIsNotNone(self.monitor.last_shown)
        self.monitor.accept(self.event(kind='working'))
        self.assertIsNone(self.monitor.last_shown)

    def test_all_sessions_must_stop_before_sleeping(self):
        self.monitor.accept(self.event(kind='working'))
        self.monitor.accept(self.event(provider='antigravity', kind='working'))
        self.monitor.accept(self.event(kind='idle'))
        self.assertTrue(self.monitor.active)
        self.monitor.accept(self.event(provider='antigravity', kind='idle'))
        self.assertFalse(self.monitor.active)

    def test_non_ai_desktop_notifications_ignored(self):
        payload = {'member': 'Notify', 'payload': {'data': ['Other app', 0, '', 'Claude izin bekliyor', '', [], {}]}}
        self.assertIsNone(desktop_event(payload))
        payload['payload']['data'][0] = 'Claude'
        self.assertEqual(desktop_event(payload)['kind'], 'permission')

    def test_hook_install_is_idempotent_and_preserves_other_settings(self):
        original = {'theme': 'dark', 'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'existing'}]}]}}
        once = merge(original, 'claude')
        self.assertEqual(once, merge(once, 'claude'))
        self.assertEqual(merge(once, 'claude', remove=True), original)
        install_hooks(self.root)
        for path in (self.root/'.claude/settings.json', self.root/'.codex/hooks.json', self.root/'.gemini/config/hooks.json'):
            if os.name == 'posix':
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            else:
                self.assertTrue(path.is_file())

    def test_stale_notifications_not_replayed(self):
        event = self.event(); event['created'] -= 3600
        self.monitor.accept(event)
        self.assertIsNone(self.monitor.last_shown)

    def test_tool_activity_classification_and_privacy(self):
        cases = [
            ('claude', {'hook_event_name': 'PreToolUse', 'tool_name': 'Edit', 'tool_input': {'file_path': '/secret.py'}}, 'writing'),
            ('claude', {'hook_event_name': 'PreToolUse', 'tool_name': 'Read', 'tool_input': {'file_path': '/secret.py'}}, 'reading'),
            ('claude', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'git commit -m "PRIVATE"'}}, 'git-commit'),
            ('claude', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'git push origin main PRIVATE'}}, 'git-push'),
            ('claude', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'gh pr create PRIVATE'}}, 'git-pr'),
            ('claude', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'git status PRIVATE'}}, 'git'),
            ('claude', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'pytest -q PRIVATE'}}, 'testing'),
            ('claude', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'npm run build PRIVATE'}}, 'build'),
            ('claude', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'wrangler deploy PRIVATE'}}, 'deploy'),
            ('antigravity', {'hookEventName': 'PreToolUse', 'conversationId': 's1', 'toolCall': {'name': 'run_command', 'id': 'c1', 'args': {'CommandLine': 'ls -la PRIVATE'}}}, 'bash'),
            ('antigravity', {'hookEventName': 'PreToolUse', 'conversationId': 's1', 'toolCall': {'name': 'search_web', 'id': 'c2', 'args': {'query': 'PRIVATE'}}}, 'search'),
        ]
        for provider, raw, expected in cases:
            event = normalize(provider, raw)
            self.assertEqual(event['kind'], 'activity', (provider, expected))
            self.assertEqual(event['activity'], expected, (provider, raw))
            self.assertNotIn('PRIVATE', json.dumps(event))

    def test_multi_ai_activity_priority_arbitration(self):
        t = time.time() - 1
        self.monitor.accept(dict(provider='antigravity', kind='activity', activity='reading', session='a', call='1', created=t))
        self.assertEqual((self.monitor.active_provider, self.monitor.current_activity, self.monitor.active_count), ('antigravity', 'reading', 1))

        # Higher-priority tool from Codex overrides lower-priority reading from Antigravity
        self.monitor.accept(dict(provider='codex', kind='activity', activity='git-push', session='b', call='2', created=t + 0.1))
        self.assertEqual((self.monitor.active_provider, self.monitor.current_activity, self.monitor.active_count), ('codex', 'git-push', 2))

        # Lower-priority writing from Claude does NOT steal display from git-push
        self.monitor.accept(dict(provider='claude', kind='activity', activity='writing', session='c', call='3', created=t + 0.2))
        self.assertEqual((self.monitor.active_provider, self.monitor.current_activity, self.monitor.active_count), ('codex', 'git-push', 3))
        self.assertEqual(self.monitor.active_providers, {'antigravity': 'reading', 'codex': 'git-push', 'claude': 'writing'})

        # Tool failure preempts everything active
        self.monitor.accept(dict(provider='claude', kind='tool-failure', activity='tool-failure', session='c', call='3', created=t + 0.3))
        self.assertEqual((self.monitor.active_provider, self.monitor.current_activity), ('claude', 'tool-failure'))

        # Clearing sessions yields done briefly when last session stops
        self.monitor.ephemeral = None
        self.monitor.accept(dict(provider='codex', kind='idle', session='b', call='', created=t + 0.4))
        self.assertEqual((self.monitor.active_provider, self.monitor.current_activity), ('claude', 'writing'))
        self.assertEqual(self.monitor.active_providers, {'antigravity': 'reading', 'claude': 'writing'})
        self.monitor.accept(dict(provider='claude', kind='idle', session='c', call='', created=t + 0.5))
        self.assertEqual((self.monitor.active_provider, self.monitor.current_activity), ('antigravity', 'reading'))
        self.assertEqual(self.monitor.active_providers, {'antigravity': 'reading'})
        self.monitor.accept(dict(provider='antigravity', kind='idle', session='a', call='', created=t + 0.6))
        self.assertFalse(self.monitor.active)
        self.assertEqual(self.monitor.current_activity, 'done')
        self.assertEqual(self.monitor.active_providers, {})

    def test_desktop_notifications_avoid_false_permissions_and_clear(self):
        for body in ('İzin ve onay akışı eklendi', 'Approval workflow updated', 'Soru yanıtlandı'):
            msg = {'member': 'Notify', 'payload': {'data': ['ChatGPT', 0, '', 'Tamamlandı', body, [], {}]}}
            self.assertEqual(desktop_event(msg)['kind'], 'notice', body)
        prompt = {'member': 'Notify', 'payload': {'data': ['ChatGPT', 0, '', 'Codex', 'Onay bekliyor', [], {}]}}
        ev = desktop_event(prompt)
        self.assertEqual(ev['kind'], 'permission')
        ev['created'] = time.time() - 1
        self.monitor.accept(ev)
        self.assertIsNotNone(self.monitor.last_shown)
        # Real session activity clears stale desktop permission prompt for the same provider.
        self.monitor.accept(self.event(provider='codex', kind='activity', activity='bash', session='uuid-1'))
        self.assertIsNone(self.monitor.last_shown)

    def test_codex_permission_without_call_id_and_hook_filters(self):
        self.assertIsNone(normalize('codex', {'hook_event_name': 'PermissionRequest', 'permission_mode': 'bypassPermissions', 'session_id': 's1', 'tool_name': 'Bash'}))
        self.assertIsNone(normalize('codex', {'hook_event_name': 'PreToolUse', 'review_only': True, 'session_id': 's1', 'tool_name': 'exec'}))
        self.assertEqual(normalize('claude', {'hook_event_name': 'PermissionDenied', 'session_id': 's1'})['kind'], 'clear')
        self.assertEqual(normalize('codex', {'hook_event_name': 'PreToolUse', 'session_id': 's1', 'tool_name': 'exec'})['activity'], 'bash')
        self.assertEqual(normalize('codex', {'hook_event_name': 'PreToolUse', 'session_id': 's1', 'tool_name': 'apply_patch'})['activity'], 'writing')

        changes = []
        self.monitor.changed.connect(changes.append)
        t = time.time()
        self.monitor.accept({'provider': 'codex', 'kind': 'permission', 'session': 's1', 'call': '', 'created': t})
        self.monitor.accept({'provider': 'codex', 'kind': 'resolved', 'session': 's1', 'call': 'call_99', 'created': t + 0.1})
        self.assertEqual(changes, [])

    def test_codex_rollout_reconciles_large_turns_and_orphaned_hooks(self):
        from datetime import datetime
        codex_dir = self.root / 'codex-sessions'
        day_dir = codex_dir / datetime.now().strftime('%Y/%m/%d')
        day_dir.mkdir(parents=True)
        sid = '00000000-0000-7000-8000-000000000001'
        rollout = day_dir / f'rollout-2026-12-21T11-47-26-{sid}.jsonl'
        pad = json.dumps({'type': 'response_item', 'payload': {'type': 'message', 'text': 'x' * 5000}}) + '\n'
        lines = [
            json.dumps({'type': 'session_meta', 'payload': {'id': sid}}) + '\n',
            json.dumps({'type': 'event_msg', 'payload': {'type': 'task_started'}}) + '\n',
            pad * 70,  # >350 KB so old 256 KB tail scan would have missed task_started
            json.dumps({'type': 'response_item', 'payload': {'type': 'custom_tool_call', 'name': 'exec'}}) + '\n',
        ]
        rollout.write_text(''.join(lines))

        mon = AttentionMonitor(self.root, desktop=False, codex_dir=codex_dir, claude_dir=self.root / 'empty-claude')
        try:
            mon.accept({'provider': 'codex', 'kind': 'working', 'session': sid, 'call': '', 'created': time.time() - 5})
            mon.read_codex_activity()
            mon.update_current()
            self.assertTrue(mon.active)
            self.assertEqual(mon.active_count, 1)  # Hook + rollout merged onto one canonical key
            self.assertEqual(mon.current_activity, 'bash')

            # Simulate Stop hook missed: rollout task_complete still cleans up working state
            with rollout.open('a') as f:
                f.write(json.dumps({'type': 'event_msg', 'payload': {'type': 'task_complete'}}) + '\n')
            mon.read_codex_activity()
            mon.update_current()
            self.assertFalse(mon.active)
            self.assertEqual(mon.current_activity, 'done')
        finally:
            mon.close()

    def test_claude_session_file_reconciles_busy_idle_and_dead_pid(self):
        claude_dir = self.root / 'claude-sessions'
        claude_dir.mkdir()
        session_file = claude_dir / '999999.json'
        session_file.write_text(json.dumps({'pid': 999999, 'sessionId': 'claude-s1', 'status': 'busy'}))

        mon = AttentionMonitor(self.root, desktop=False, codex_dir=self.root / 'empty-codex', claude_dir=claude_dir)
        mon._pid_alive = lambda pid: pid == 999999
        try:
            mon.read_claude_activity()
            mon.update_current()
            self.assertTrue(mon.active)
            self.assertEqual(mon.active_provider, 'claude')

            session_file.write_text(json.dumps({'pid': 999999, 'sessionId': 'claude-s1', 'status': 'idle'}))
            mon.read_claude_activity()
            mon.update_current()
            self.assertFalse(mon.active)
            self.assertEqual(mon.current_activity, 'done')

            # Dead PID clears an orphaned busy session
            mon.accept({'provider': 'claude', 'kind': 'working', 'session': 'claude-s1', 'call': '', 'created': time.time() - 5})
            self.assertTrue(mon.active)
            session_file.write_text(json.dumps({'pid': 999999, 'sessionId': 'claude-s1', 'status': 'busy'}))
            mon._pid_alive = lambda _pid: False
            mon.read_claude_activity()
            mon.update_current()
            self.assertFalse(mon.active)
        finally:
            mon.close()
