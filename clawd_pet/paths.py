"""Shared by the desktop, mobile server and standalone notification hook."""
import os
from pathlib import Path


def data_path():
    if os.environ.get("CLAWD_DATA_DIR"):
        return Path(os.environ["CLAWD_DATA_DIR"])
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(base) / "clawd-quota-pet"
