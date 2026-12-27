"""Windows desktop integration. Imported only on Windows."""
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import sys
import winreg


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP = "Clawd Quota Pet"


def launch_command():
    if getattr(sys, "frozen", False):
        return subprocess.list2cmdline([sys.executable])
    python = Path(sys.executable).with_name("pythonw.exe")
    return subprocess.list2cmdline([str(python), str(Path(__file__).parent.parent / "windows_launcher.py")])


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, APP)[0] == launch_command()
    except OSError:
        return False


def set_autostart(enabled):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(key, APP)
            except FileNotFoundError:
                pass


def pid_alive(pid):
    # os.kill(pid, 0) can terminate a process on Windows.
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False
    try:
        return kernel.WaitForSingleObject(handle, 0) == 258  # WAIT_TIMEOUT
    finally:
        kernel.CloseHandle(handle)


def start_antigravity():
    import shutil
    candidates = [Path(os.environ[key]) / folder / "Antigravity.exe"
                  for key, folder in (("LOCALAPPDATA", "Programs/Antigravity"),
                                      ("ProgramFiles", "Antigravity")) if key in os.environ]
    found = shutil.which("Antigravity.exe")
    if found:
        candidates.append(Path(found))
    for path in candidates:
        if path.is_file():
            return subprocess.Popen([str(path)], cwd=path.parent)
    raise FileNotFoundError("Antigravity.exe")


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


def fullscreen_active():
    """Compare client area to monitor, excluding the desktop and maximized frames."""
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = w.HWND
    user.MonitorFromWindow.restype = w.HANDLE
    window = w.HWND(user.GetForegroundWindow())
    if not window or user.IsIconic(window):
        return False
    name = ctypes.create_unicode_buffer(64)
    user.GetClassNameW(window, name, len(name))
    if name.value in {"Progman", "WorkerW", "Shell_TrayWnd"}:
        return False
    monitor = w.HANDLE(user.MonitorFromWindow(window, 0))
    info = MonitorInfo(ctypes.sizeof(MonitorInfo))
    origin, area = w.POINT(), w.RECT()
    if not (monitor and user.GetMonitorInfoW(monitor, ctypes.byref(info))
            and user.GetClientRect(window, ctypes.byref(area))
            and user.ClientToScreen(window, ctypes.byref(origin))):
        return False
    rect = info.monitor
    return (origin.x, origin.y, area.right, area.bottom) == (
        rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
