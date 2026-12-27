"""Notification-only hook. No stdout, decisions, commands or prompt storage."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import uuid

if __package__:
    from .paths import data_path
else:
    from paths import data_path


def classify_activity(tool_name, tool_input):
    """Map tool metadata in memory to a safe enum; never persist commands, paths or URLs."""
    name = str(tool_name or '').strip()
    low = name.lower()
    if low in {'agent', 'task', 'invoke_subagent', 'run_workflow', 'spawn_agent', 'wait_agent'}:
        return 'agent'
    if low in {'websearch', 'search_web', 'search_marketplace'}:
        return 'search'
    if low in {'webfetch', 'fetch_url', 'read_url_content'}:
        return 'web-fetch'
    if 'browser' in low or 'playwright' in low or 'chrome' in low or 'puppeteer' in low:
        return 'browser'
    if low in {'write', 'edit', 'multiedit', 'notebookedit', 'write_file', 'edit_file', 'replace_in_file', 'apply_patch'}:
        return 'writing'
    if low in {'read', 'glob', 'grep', 'ls', 'read_file', 'list_dir', 'find_by_name', 'grep_search', 'view_image'}:
        return 'reading'
    if low in {'bash', 'run_command', 'shell', 'exec_command', 'terminal', 'exec', 'js_repl'} or 'command' in low:
        cmd = ''
        if isinstance(tool_input, dict):
            cmd = str(tool_input.get('command') or tool_input.get('CommandLine') or tool_input.get('cmd') or tool_input.get('code') or '')
        elif isinstance(tool_input, str):
            cmd = tool_input
        c = cmd.lower()
        if re.search(r'\b(gh\s+pr\b|pull[- ]request)', c):
            return 'git-pr'
        if re.search(r'\bgit\s+push\b', c):
            return 'git-push'
        if re.search(r'\bgit\s+commit\b', c):
            return 'git-commit'
        if re.search(r'\b(git\s+\w+|gh\s+\w+)\b', c):
            return 'git'
        if re.search(r'\b(wrangler\s+deploy|cf\s+deploy|docker\s+compose\s+up|docker\s+push|kubectl\s+apply|systemctl\s+(restart|reload)|vercel\s+(--prod|deploy)|netlify\s+deploy|deploy)\b', c):
            return 'deploy'
        if re.search(r'\b(pytest|unittest|vitest|jest|mocha|npm\s+test|pnpm\s+test|yarn\s+test|cargo\s+test|go\s+test)\b', c):
            return 'testing'
        if re.search(r'\b(npm\s+run\s+build|pnpm\s+build|yarn\s+build|vite\s+build|tsc\b|cargo\s+build|go\s+build|webpack|gradle|cmake|make\b|compileall)\b', c):
            return 'build'
        if re.search(r'\b(psql|sqlite3?|mysql|mariadb|mongosh|prisma|drizzle|alembic|d1\s+execute)\b', c):
            return 'database'
        if re.search(r'\b(pdb|gdb|lldb|strace|journalctl)\b', c):
            return 'debug'
        if re.search(r'\b(curl|wget|httpie)\b', c):
            return 'web-fetch'
        return 'bash'
    if 'd1' in low or 'sql' in low or 'postgres' in low or 'database' in low or 'sqlite' in low:
        return 'database'
    if 'mcp' in low or 'cloudflare' in low:
        return 'deploy'
    return 'thinking'


def normalize(provider, data):
    if provider not in {'claude', 'codex', 'antigravity'} or not isinstance(data, dict):
        return None
    event = data.get('hook_event_name', data.get('hookEventName', ''))
    tool_obj = data.get('toolCall') or {}
    tool = data.get('tool_name', tool_obj.get('name', ''))
    tool_input = data.get('tool_input', tool_obj.get('args', tool_obj.get('input', {})))
    question = bool(re.search(r'AskUserQuestion|ask_question|request_user_input|request_user_input_async', str(tool)))
    notice = data.get('notification_type', '')
    activity = None
    if event == 'PermissionRequest':
        if data.get('permission_mode') in {'bypassPermissions', 'dontAsk'}:
            return None
        kind = 'permission'
    elif event == 'PreToolUse' and question or event == 'Elicitation':
        kind = 'question'
    elif event == 'PreToolUse':
        if data.get('review_only') is True:
            return None
        kind = 'activity'
        activity = classify_activity(tool, tool_input)
    elif event == 'Notification' and notice in {'permission_prompt', 'worker_permission_prompt', 'elicitation_dialog', 'agent_needs_input'}:
        kind = 'permission' if 'permission' in notice else 'question'
    elif event in {'UserPromptSubmit', 'PreInvocation'}:
        kind = 'working'
        activity = 'thinking'
    elif event in {'SessionEnd', 'Interrupt', 'Stop'}:
        kind = 'idle'
    elif event in {'ElicitationResult', 'PermissionDenied'}:
        kind = 'clear'
    elif event == 'PostToolUseFailure':
        if 'request_user_input_async' in str(tool):
            return None
        kind = 'tool-failure'
        activity = 'tool-failure'
    elif event == 'PostToolUse':
        # Async question tools return while the user is still answering.
        if 'request_user_input_async' in str(tool):
            return None
        kind = 'resolved'
    else:
        return None
    def identifier(value):
        return re.sub(r'[^a-zA-Z0-9_.:-]', '', str(value))[:160]
    payload = {'provider': provider, 'kind': kind,
               'ended': event in {'SessionEnd', 'Interrupt'},
               'session': identifier(data.get('session_id', data.get('conversationId', 'desktop'))),
               'call': identifier(data.get('tool_use_id', tool_obj.get('id', ''))),
               'created': time.time()}
    if activity:
        payload['activity'] = activity
    return payload


def publish(event, root=None):
    root = Path(root) if root is not None else data_path()
    inbox = root / 'attention-events'
    inbox.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Only tiny normalized metadata reaches disk, never the input payload.
    fd, temporary = tempfile.mkstemp(prefix='.event-', dir=inbox)
    try:
        with os.fdopen(fd, 'w') as output:
            json.dump(event, output)
        os.replace(temporary, inbox / (uuid.uuid4().hex + '.json'))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    try:
        data = json.loads(sys.stdin.buffer.read(1024 * 1024))
        event = normalize(sys.argv[1], data)
        if event:
            publish(event)
    except Exception:
        pass  # Notification failures must not affect the AI's approval flow.


if __name__ == '__main__':
    main()
