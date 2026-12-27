import json
import os
from pathlib import Path
import tempfile

from .domain import Snapshot


def data_dir():
    root = Path(os.environ.get("CLAWD_DATA_DIR", Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "clawd-quota-pet"))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".clawd-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as output:
            json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


class Store:
    def __init__(self):
        self.root = data_dir()
        self.settings = read_json(self.root / "settings.json", {})
        if not isinstance(self.settings, dict):
            self.settings = {}
        self.cached = {}
        cached = read_json(self.root / "quotas.json", {})
        for provider, data in (cached.items() if isinstance(cached, dict) else []):
            if provider not in {"claude", "codex", "antigravity"} or not isinstance(data, dict):
                continue
            try:
                snap = Snapshot.from_dict(data)
                if snap.provider != provider or not snap.quotas or not snap.fetched_at:
                    continue
                snap.status = "cached"
                snap.message = "Son kaydedilen bilgi · güncelleniyor"
                self.cached[provider] = snap
            except (ValueError, TypeError, KeyError):
                continue

    def setting(self, key, value):
        self.settings[key] = value
        write_json(self.root / "settings.json", self.settings)

    def save_snapshot(self, snapshot):
        if snapshot.status == "ok":
            self.cached[snapshot.provider] = snapshot
        elif snapshot.status == "auth":
            self.cached.pop(snapshot.provider, None)
        else:
            return
        write_json(self.root / "quotas.json", {key: value.to_dict() for key, value in self.cached.items()})
