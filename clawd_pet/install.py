"""User-level launcher installation. No system package changes, no autostart by default."""
import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def desktop_entry():
    # Exec is the Desktop Entry grammar, not a shell command.
    launcher = str(ROOT / "run.sh").replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return ("[Desktop Entry]\nType=Application\nName=Clawd Quota Pet\n"
            "Comment=Claude, Codex ve Antigravity limitlerin, masaüstünde\n"
            f'Exec="{launcher}"\nIcon=clawd-quota-pet\nTerminal=false\n'
            "Categories=Utility;\nStartupNotify=false\nStartupWMClass=Clawd Quota Pet\n")


def set_autostart(enabled):
    if os.name == "nt":
        from .windows import set_autostart as set_windows_autostart
        return set_windows_autostart(enabled)
    path = Path.home() / ".config/autostart/clawd-quota-pet.desktop"
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(desktop_entry())
    else:
        path.unlink(missing_ok=True)


def install():
    if os.name == "nt":
        print("Windows için ClawdQuotaPet.exe veya windows_launcher.py kullanın.")
        return
    applications = Path.home() / ".local/share/applications"
    applications.mkdir(parents=True, exist_ok=True)
    (applications / "clawd-quota-pet.desktop").write_text(desktop_entry())
    icons = Path.home() / ".local/share/icons/hicolor/scalable/apps"
    icons.mkdir(parents=True, exist_ok=True)
    (icons / "clawd-quota-pet.svg").write_bytes((ROOT / "clawd_pet/assets/clawd-static-base.svg").read_bytes())
    print("Clawd Quota Pet uygulama menüsüne eklendi.")


def uninstall():
    from .integrations import install_hooks, popup_settings
    install_hooks(remove=True)
    popup_settings(restore=True)
    set_autostart(False)
    if os.name == "nt":
        return
    for path in [Path.home() / ".local/share/applications/clawd-quota-pet.desktop",
                 Path.home() / ".local/share/icons/hicolor/scalable/apps/clawd-quota-pet.svg"]:
        path.unlink(missing_ok=True)
    print("Başlatıcı kaldırıldı. Kaynak kodu ve yerel tercihler korundu.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    uninstall() if args.uninstall else install()
