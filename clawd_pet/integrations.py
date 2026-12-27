"""Install only Clawd's observational hooks, preserving unrelated settings."""
import argparse
import json
from pathlib import Path
import shlex
import os
import sys
import subprocess

from .storage import write_json

SCRIPT = Path(__file__).with_name('attention_hook.py').resolve()


def command(provider):
    if os.name == 'nt':
        args = ['--hook'] if getattr(sys, 'frozen', False) else [str(SCRIPT)]
        return subprocess.list2cmdline([sys.executable, *args, provider])
    return '/usr/bin/python3 ' + shlex.quote(str(SCRIPT)) + ' ' + provider


def definitions(provider):
    def handler():
        return {'type': 'command', 'command': command(provider), 'timeout': 2}
    def group(matcher=None):
        value = {'hooks': [handler()]}
        if matcher:
            value['matcher'] = matcher
        return [value]
    if provider == 'antigravity':
        return {'clawd-quota-pet': {
            'PreToolUse': group(), 'PostToolUse': group(),
            'PreInvocation': [handler()], 'Stop': [handler()],
        }}
    hooks = {event: group() for event in ('PermissionRequest', 'PreToolUse', 'PostToolUse', 'UserPromptSubmit', 'Stop', 'SessionEnd')}
    if provider == 'claude':
        hooks['Notification'] = group('permission_prompt|elicitation_dialog|agent_needs_input|worker_permission_prompt')
        hooks['PermissionDenied'] = group()
        hooks['PostToolUseFailure'] = group()
        hooks['Elicitation'] = group()
        hooks['ElicitationResult'] = group()
    else:
        hooks['Interrupt'] = group()
    return {'hooks': hooks}


def merge(existing, provider, remove=False):
    value = json.loads(json.dumps(existing))
    if not isinstance(value, dict):
        raise ValueError('Ayar dosyasının biçimi beklenenden farklı; değiştirilmedi.')
    if provider == 'antigravity':
        value.pop('clawd-quota-pet', None)
        if not remove:
            value.update(definitions(provider))
        return value
    hooks = value.setdefault('hooks', {})
    if not isinstance(hooks, dict):
        raise ValueError('Mevcut hooks alanı korunabilmesi için işlem durduruldu.')
    for event, groups in list(hooks.items()):
        kept = []
        for group in groups:
            group = dict(group)
            group['hooks'] = [h for h in group.get('hooks', []) if h.get('command') != command(provider)]
            if group['hooks']:
                kept.append(group)
        if kept:
            hooks[event] = kept
        else:
            hooks.pop(event)
    if not remove:
        for event, groups in definitions(provider)['hooks'].items():
            hooks.setdefault(event, []).extend(groups)
    return value


def install_hooks(home=None, remove=False):
    home = Path(home or Path.home())
    paths = {'claude': home/'.claude/settings.json', 'codex': home/'.codex/hooks.json',
             'antigravity': home/'.gemini/config/hooks.json'}
    for provider, path in paths.items():
        if remove and not path.exists():
            continue
        existing = json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
        updated = merge(existing, provider, remove)
        if existing == updated:
            continue
        if path.exists():
            backup = path.with_name(path.name + '.before-clawd')
            if not backup.exists():
                write_json(backup, existing)
        write_json(path, updated)
        print(provider + ': bildirim bağlantısı ' + ('kaldırıldı' if remove else 'eklendi'))


def popup_settings(restore=False):
    if os.name == 'nt':
        return
    from .storage import data_dir, read_json
    backup = data_dir()/'popup-settings.json'
    state = read_json(backup, {})
    for desktop in ('chatgpt', 'com.anthropic.Claude', 'antigravity'):
        base = ['--file', 'plasmanotifyrc', '--group', 'Applications', '--group', desktop, '--key', 'ShowPopups']
        if restore:
            if desktop in state:
                old = state[desktop]
                args = ['--delete', ''] if old == '__unset__' else [old]
                subprocess.run(['kwriteconfig6', *base, '--notify', *args], check=True)
        else:
            if desktop not in state:
                state[desktop] = subprocess.check_output(['kreadconfig6', *base, '--default', '__unset__'], text=True).strip()
                write_json(backup, state)
            subprocess.run(['kwriteconfig6', *base, '--type', 'bool', '--notify', 'false'], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--remove', action='store_true')
    parser.add_argument('--mini-notifications', action='store_true')
    args = parser.parse_args()
    install_hooks(remove=args.remove)
    if args.mini_notifications:
        popup_settings(restore=args.remove)
