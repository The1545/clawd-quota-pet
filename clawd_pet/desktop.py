"""KDE fullscreen notifications, including native Wayland windows.

The transient script only sends a boolean. No window titles or content leave KWin.
"""
from pathlib import Path

from PySide6.QtCore import ClassInfo, QObject, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage


SCRIPT = """
function report() {
    const window = workspace.activeWindow;
    callDBus('io.clawd.QuotaPet', '/Pet', 'io.clawd.QuotaPet', 'setFullscreen',
             Boolean(window && window.fullScreen));
}
function watch(window) {
    if (String(window.resourceClass).toLowerCase().indexOf('clawd') >= 0 ||
        String(window.desktopFileName) === 'clawd-quota-pet') {
        window.skipTaskbar = true;
        window.skipPager = true;
        window.skipSwitcher = true;
    }
    window.fullScreenChanged.connect(report);
}
workspace.windowList().forEach(watch);
workspace.windowAdded.connect(watch);
workspace.windowActivated.connect(report);
workspace.windowRemoved.connect(report);
report();
"""


@ClassInfo(**{"D-Bus Interface": "io.clawd.QuotaPet"})
class DesktopWatcher(QObject):
    changed = Signal(bool)

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.bus = QDBusConnection.sessionBus()
        self.loaded = False
        self.last_state = False
        if not self.bus.isConnected() or not self.bus.registerService("io.clawd.QuotaPet"):
            return
        self.bus.registerObject("/Pet", self, QDBusConnection.ExportAllSlots)
        self.scripting = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self.bus)
        if not self.scripting.isValid():
            return
        path = root / "fullscreen.js"
        path.write_text(SCRIPT)
        self.scripting.call("unloadScript", "clawd-quota-fullscreen")
        result = self.scripting.call("loadScript", str(path), "clawd-quota-fullscreen")
        if result.type() == QDBusMessage.ErrorMessage or not result.arguments() or int(result.arguments()[0]) < 0:
            return
        script_id = int(result.arguments()[0])
        interface = QDBusInterface("org.kde.KWin", f"/Scripting/Script{script_id}", "org.kde.kwin.Script", self.bus)
        run = interface.call("run")
        self.loaded = run.type() != QDBusMessage.ErrorMessage

    @Slot(bool)
    def setFullscreen(self, value):
        self.last_state = value
        self.changed.emit(value)

    def close(self):
        if self.loaded:
            self.scripting.call("unloadScript", "clawd-quota-fullscreen")
        self.bus.unregisterObject("/Pet")
        self.bus.unregisterService("io.clawd.QuotaPet")
