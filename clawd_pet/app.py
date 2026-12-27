"""Windows and KDE desktop UI with background quota checks."""

import argparse
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QEasingCurve, QObject, QPoint, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QRegion
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QWidget

from .domain import Snapshot
from .mobile import create_pairing, export_status, pop_pairing_request, pop_pet_action
from .providers import CLI_FLAGS, CodexClient, ProviderError, executable, fetch, session_stamp, start_antigravity
from .storage import Store, read_json
from .polling import PollSchedule

from .widgets import Panel, MiniBubble, PairingBubble, PROVIDERS
from .attention import AttentionMonitor
from .visuals import ClawdAnimation, icon, idle_routine


class Events(QObject):
    result = Signal(object)
    login_done = Signal(str, str)


class Pet(QWidget):
    MIN_SIZE = 100
    MAX_SIZE = 250
    SIZE_STEP = 25
    FEET = QPoint(64, 98)

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.sleeping = True
        self.pinned = controller.store.settings.get("pinned") is True
        self.size_percent = self.MIN_SIZE
        self.animation = ClawdAnimation(self)
        self.animation.changed.connect(self.frame_changed)
        self.animation.play("sleeping" if self.sleeping else "idle")
        self.drag_start = None
        self.dragging = False
        self.drag_offset = QPoint()
        self.setFixedSize(self.animation.frame.size())
        self.setWindowTitle("Clawd Quota Pet")
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setCursor(Qt.PointingHandCursor)
        self.update_hint()
        screen = QApplication.primaryScreen().availableGeometry()
        saved = controller.store.settings.get("position", [screen.right() - 170, screen.bottom() - 130])
        if not isinstance(saved, list) or len(saved) != 2 or not all(type(v) is int for v in saved):
            saved = [screen.right() - 170, screen.bottom() - 130]
        # Positions are stored at the original scale, so changing size at an
        # edge does not permanently shift the user's preferred location.
        self._preferred_feet = QPoint(*saved) + self.FEET
        self.apply_size(controller.store.settings.get("size_percent", self.MIN_SIZE))
        self.walk = QPropertyAnimation(self, b"pos")
        self.walk.setEasingCurve(QEasingCurve.InOutSine)
        self.walk.finished.connect(self.rest)
        self.wander = QTimer(self)
        self.wander.setSingleShot(True)
        self.wander.timeout.connect(self.take_walk)
        if not self.pinned:
            self.wander.start(random.randint(35000, 65000))

    def update_hint(self):
        action = "Konum sabit" if self.pinned else "Sürükleyerek taşı"
        self.setToolTip(f"Clawd · {action} · Sağ tıkla ayarları aç")

    def scaled(self, pixels):
        return round(pixels * self.size_percent / 100)

    def feet_offset(self):
        return QPoint(self.scaled(self.FEET.x()), self.scaled(self.FEET.y()))

    def position_for_save(self):
        feet = self._preferred_feet if self._preferred_feet is not None else self.pos() + self.feet_offset()
        origin = feet - self.FEET
        return [origin.x(), origin.y()]

    def apply_size(self, percent):
        if self._preferred_feet is None:
            self._preferred_feet = self.pos() + self.feet_offset()
        if type(percent) is not int:
            percent = self.MIN_SIZE
        self.size_percent = max(self.MIN_SIZE, min(self.MAX_SIZE, percent))
        size = self.animation.frame.size()
        self.setFixedSize(self.scaled(size.width()), self.scaled(size.height()))
        self.frame_changed()
        screen = QApplication.screenAt(self._preferred_feet) or QApplication.primaryScreen()
        self.place_on_screen(self._preferred_feet - self.feet_offset(), screen.availableGeometry())
        if self.size_percent == self.MIN_SIZE or self.pos() + self.feet_offset() == self._preferred_feet:
            self._preferred_feet = None
        self.follow_bubbles()

    def bubble_geometry(self, point):
        feet = point + self.feet_offset()
        head = point.y() + self.scaled(44)
        center = QPoint(feet.x(), (head + feet.y()) // 2)
        screen = QApplication.screenAt(center) or QApplication.primaryScreen()
        return feet.x(), head, feet.y(), screen.availableGeometry()

    def place_on_screen(self, pos, rect):
        self.move(max(rect.left(), min(pos.x(), rect.right() - self.width())),
                  max(rect.top(), min(pos.y(), rect.bottom() - self.height())))

    def keep_on_screen(self):
        rect = (QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()).availableGeometry()
        self.place_on_screen(self.pos(), rect)

    def frame_changed(self):
        # Scale the original pixels and derive the hit mask from the same image.
        frame = self.animation.frame
        self.display_frame = frame if self.size() == frame.size() else frame.scaled(
            self.size(), Qt.IgnoreAspectRatio, Qt.FastTransformation)
        self.setMask(QRegion(self.display_frame.mask()))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.display_frame)

    def hideEvent(self, event):
        self.animation.set_paused(True)
        super().hideEvent(event)

    def showEvent(self, event):
        self.animation.set_paused(False)
        super().showEvent(event)

    def take_walk(self):
        if self.pinned:
            return
        if self.sleeping or self.animation.state == 'attention' or not self.isVisible() or self.controller.panel.isVisible() or self.drag_start is not None:
            self.wander.start(30000)
            return
        rect = (QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()).availableGeometry()
        target_x = max(rect.left() + 12, min(self.x() + random.choice([-1, 1]) * random.randint(80, 190), rect.right() - self.width() - 12))
        self._preferred_feet = None
        self.walk.setDuration(max(1800, abs(target_x - self.x()) * 35))
        self.walk.setStartValue(self.pos())
        self.walk.setEndValue(QPoint(target_x, self.y()))
        self.animation.set_walking(True)
        self.walk.start()

    def rest(self):
        self.animation.set_walking(False)
        self.update()
        if self.pinned:
            self.wander.stop()
        else:
            self.wander.start(random.randint(120000, 240000))

    def stop_walk(self):
        self.walk.stop()
        self.rest()

    def mousePressEvent(self, event):
        self.stop_walk()
        if event.button() == Qt.RightButton:
            self.controller.toggle_panel(settings=True)
        elif event.button() == Qt.LeftButton:
            self.dragging = False
            self.drag_start = event.globalPosition().toPoint()
            self.drag_offset = self.drag_start - self.pos()

    def mouseMoveEvent(self, event):
        if self.drag_start is not None and not self.pinned:
            pos = event.globalPosition().toPoint()
            if self.dragging or (pos - self.drag_start).manhattanLength() > 5:
                self.dragging = True
                self._preferred_feet = None
                self.move(pos - self.drag_offset)

    def moveEvent(self, event):
        super().moveEvent(event)
        self.follow_bubbles()

    def follow_bubbles(self):
        if self.controller.panel.isVisible():
            self.controller.panel.follow_pet(self.pos())
        if hasattr(self.controller, 'mini') and self.controller.mini.isVisible():
            self.controller.mini.follow_pet(self.pos())
        if hasattr(self.controller, 'pairing_bubble') and self.controller.pairing_bubble.isVisible():
            self.controller.pairing_bubble.follow_pet(self.pos())

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_start = None
            self.controller.panel.hide()
            self.controller.trigger_sleep()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self.drag_start is None:
            return
        moved = self.dragging or (event.globalPosition().toPoint() - self.drag_start).manhattanLength() > 5
        self.drag_start = None
        if moved:
            if not self.pinned:
                self.keep_on_screen()
                self.controller.store.setting("position", self.position_for_save())
        else:
            if self.controller.pet.animation.asleep:
                self.controller.trigger_wake()
            if self.controller.current_attention:
                self.controller.mini.present(self.controller.current_attention)
            else:
                self.controller.toggle_panel()


class Controller(QObject):
    def __init__(self, app, args):
        super().__init__()
        self.app, self.args = app, args
        self.store = Store()
        self.snapshots = {key: replace(self.store.cached.get(key, Snapshot(key))) for key, *_ in PROVIDERS}
        self.schedule = PollSchedule(self.store.root, self.store.cached)
        for key, snap in self.snapshots.items():
            state = self.schedule.state[key]
            status = state["status"]
            if status in {"auth", "renewing", "offline", "error", "rate_limited", "unavailable"}:
                snap.status = status
                snap.retry_at = state["next_at"]
                snap.message = {"auth": "Hesaba giriş gerekiyor.", "renewing": "Oturum yenilenmesi bekleniyor."}.get(
                    status, "Otomatik olarak tekrar denenecek.")
                if status in {"auth", "renewing"} and not args.no_network:
                    self.schedule.signed_in(key)
        self.events = Events()
        self.events.result.connect(self.received)
        self.events.login_done.connect(self.login_done)
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="clawd-quota")
        self.busy, self.logins = set(), set()
        self.login_processes = {}
        self.session_stamps = {}
        self.refresh_hint = QTimer(self)
        self.refresh_hint.setSingleShot(True)
        self.refresh_hint.timeout.connect(self.update_rest_state)
        self.panel = Panel(self)
        self.update_freshness()
        self.current_attention = None
        self.pet = Pet(self)
        self.mini = MiniBubble(self)
        self.pairing_bubble = PairingBubble(self)
        self.attention = AttentionMonitor(self.store.root, self, desktop=not args.no_network)
        self.attention.changed.connect(self.attention_changed)
        self.attention.activity_changed.connect(lambda _: self.update_rest_state())
        if self.attention.process:
            self.attention.process.started.connect(lambda: self.configure_popups(False))
            self.attention.process.errorOccurred.connect(lambda _: self.configure_popups(True))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self._mobile_tick = 0
        self.idle_since = time.monotonic()
        self.idle_clip_changed_at = self.idle_since
        self.sleep_after_override = None
        self.doze_duration = 25
        self.idle_rotate = QTimer(self)
        self.idle_rotate.timeout.connect(self.update_idle_mood)
        self.idle_rotate.start(1000)
        self.pet.show()
        self.hidden_by_user = False
        self.fullscreen = False
        self.desktop = None
        if app.platformName() == "xcb" and not args.screenshot:
            from .desktop import DesktopWatcher
            self.desktop = DesktopWatcher(self.store.root, self)
            self.desktop.changed.connect(self.fullscreen_changed)
            if not self.desktop.loaded:
                self.panel.status.setToolTip("Tam ekran algılama kullanılamıyor")
        for key, snap in self.snapshots.items():
            self.panel.cards[key].update_snapshot(snap)
        self.native_antigravity = None
        if not args.no_network and os.name != "nt":
            try:
                from .integrations import install_hooks
                install_hooks()
            except (OSError, ValueError):
                pass
        if not args.no_network:
            self.refresh()
        if args.panel:
            self.toggle_panel()
        QApplication.primaryScreen().availableGeometryChanged.connect(lambda _: self.pet.keep_on_screen())
        self.app.screenAdded.connect(lambda _: self.pet.keep_on_screen())
        self.app.screenRemoved.connect(lambda _: QTimer.singleShot(300, self.pet.keep_on_screen))
        self.export_mobile()

    def trigger_wake(self):
        if self.pet.animation.pairing_mode or self.pet.animation.state != "sleeping" or self.attention.active:
            return
        was_asleep = self.pet.animation.idle_clip in ("idle-doze", "lying-sleep")
        now = time.monotonic()
        self.idle_since = now
        self.idle_clip_changed_at = now
        self.sleep_after_override = None
        self.doze_duration = 25
        clips, _ = idle_routine(time.localtime().tm_hour)
        self.pet.animation.yawn = False
        self.pet.animation.collapsing = False
        self.pet.animation.asleep = False
        self.pet.animation.set_idle_clip(clips[0], wake=was_asleep)
        self.export_mobile()
        if was_asleep:
            QTimer.singleShot(1300, self.export_mobile)

    def trigger_sleep(self):
        if self.pet.animation.pairing_mode or self.pet.animation.state != "sleeping" or self.attention.active:
            return
        self.pet.stop_walk()
        now = time.monotonic()
        self.idle_since = now
        self.idle_clip_changed_at = now
        self.sleep_after_override = 0
        self.doze_duration = 12
        self.pet.animation.collapsing = False
        self.pet.animation.idle_clip = ""
        self.pet.animation.set_idle_clip("idle-doze", yawn=True)
        self.export_mobile()
        QTimer.singleShot(3800, self.export_mobile)

    def update_idle_mood(self):
        if self.pet.animation.state != "sleeping" or self.pet.animation.pairing_mode or self.pet.animation.walking:
            self.idle_since = time.monotonic()
            self.idle_clip_changed_at = self.idle_since
            self.sleep_after_override = None
            self.doze_duration = 25
            return
        now = time.monotonic()
        clips, default_sleep_after = idle_routine(time.localtime().tm_hour)
        sleep_after = default_sleep_after if self.sleep_after_override is None else self.sleep_after_override
        idle_elapsed = now - self.idle_since
        if idle_elapsed >= sleep_after + self.doze_duration:
            if self.pet.animation.idle_clip != "lying-sleep":
                self.pet.animation.set_idle_clip("lying-sleep", collapse=True)
                self.idle_clip_changed_at = now
                self.export_mobile()
                QTimer.singleShot(1350, self.export_mobile)
            return
        if idle_elapsed >= sleep_after:
            if self.pet.animation.idle_clip != "idle-doze":
                self.pet.animation.set_idle_clip("idle-doze", yawn=True)
                self.idle_clip_changed_at = now
                self.export_mobile()
                QTimer.singleShot(2500, self.export_mobile)
            return
        current = self.pet.animation.idle_clip
        if current not in clips or now - self.idle_clip_changed_at >= 150:
            choices = [name for name in clips if name != current]
            next_clip = random.choice(choices) if choices else clips[0]
            if next_clip != current:
                self.pet.animation.set_idle_clip(next_clip)
                self.idle_clip_changed_at = now
                self.export_mobile()

    def export_mobile(self):
        try:
            export_status(self)
        except OSError:
            pass

    def show_mobile_pairing(self):
        code = create_pairing(self.store.root)
        expires = read_json(self.store.root / "mobile-pairing.json", {}).get("expires", time.time() + 300)
        self.panel.hide()
        self.mini.hide()
        self.pet.stop_walk()
        self.pairing_bubble.present(code, expires)

    def refresh(self, force=False):
        if self.args.no_network:
            return
        now = time.time()
        for provider in self.snapshots:
            if provider in self.busy or provider in self.logins:
                continue
            if self.schedule.state[provider]["status"] in {"auth", "renewing"}:
                stamp = session_stamp(provider)
                if self.session_stamps.setdefault(provider, stamp) != stamp:
                    self.session_stamps[provider] = stamp
                    self.schedule.signed_in(provider, delay=2)
            if not self.schedule.ready(provider, force, now):
                continue
            self.schedule.reserve(provider, now)
            self.busy.add(provider)
            future = self.pool.submit(fetch, provider)
            future.add_done_callback(lambda done: self.events.result.emit(done.result()) if not done.cancelled() else None)
        if force and not self.busy:
            wait = min(state["not_before"] for state in self.schedule.state.values()) - now
            self.panel.status.setText(f"Yenileme · {max(1, int(wait + 0.99))} sn sonra")
            self.refresh_hint.start(3500)
        self.panel.refresh.setEnabled(not self.busy)
        self.panel.refresh.setToolTip("Güncelleniyor…" if self.busy else "Limitleri yenile")

    def received(self, snapshot):
        provider = snapshot.provider
        previous = self.snapshots[provider]
        try:
            self.store.save_snapshot(snapshot)
        except OSError:
            self.panel.freshness.setToolTip("Son ölçüm diske kaydedilemedi.")
        if snapshot.status not in {"ok", "auth"}:
            snapshot.fetched_at = 0
        if snapshot.status not in {"ok", "auth"} and previous.quotas:
            snapshot.quotas = previous.quotas
            snapshot.fetched_at = previous.fetched_at
            snapshot.plan = previous.plan
        self.snapshots[provider] = snapshot
        self.busy.discard(provider)
        self.schedule.record(snapshot)
        if snapshot.status in {"auth", "renewing"}:
            self.session_stamps[provider] = session_stamp(provider)
        self.panel.cards[provider].update_snapshot(snapshot)
        self.panel.refresh.setEnabled(not self.busy)
        self.panel.refresh.setToolTip("Güncelleniyor…" if self.busy else "Limitleri yenile")
        self.update_freshness()
        self.export_mobile()
        self.pet.update()

    def update_freshness(self):
        latest = max((s.fetched_at for s in self.snapshots.values()), default=0)
        self.panel.freshness.setText(datetime.fromtimestamp(latest).strftime("Son ölçüm · %H:%M") if latest else "")

    def tick(self):
        if self.app.platformName() == "windows" and not self.args.screenshot:
            from .windows import fullscreen_active
            active = fullscreen_active()
            if self.fullscreen != active:
                self.fullscreen_changed(active)
        if self.panel.isVisible():
            for card in self.panel.cards.values():
                card.tick()
        action = pop_pet_action(self.store.root)
        if action == "wake":
            self.trigger_wake()
        elif action == "sleep":
            self.trigger_sleep()
        elif action == "refresh":
            self.refresh(force=True)
            self.export_mobile()
        req = pop_pairing_request(self.store.root)
        if req is not None:
            code, expires, id_digest = req
            if not self.fullscreen and not self.hidden_by_user:
                self.panel.hide()
                self.mini.hide()
                self.pet.stop_walk()
                self.pairing_bubble.present(code, expires, id_digest)
        elif self.pairing_bubble.isVisible():
            entry = read_json(self.store.root / "mobile-pairing.json", {})
            if time.time() >= self.pairing_bubble.expires or not entry.get("digest"):
                self.pairing_bubble.dismiss()
        self._mobile_tick += 1
        if self._mobile_tick >= 5:
            self._mobile_tick = 0
            self.export_mobile()
        self.refresh()

    def toggle_panel(self, settings=False):
        if self.panel.isVisible() and not self.panel.closing and not settings:
            self.panel.dismiss()
        else:
            self.mini.hide()
            self.pairing_bubble.dismiss()
            self.pet.stop_walk()
            self.panel.open_near(self.pet.pos(), settings=settings)
            self.refresh()

    def fullscreen_changed(self, value):
        self.fullscreen = value
        self.pet.stop_walk()
        self.pet.setVisible(not value and not self.hidden_by_user)
        if value:
            self.panel.hide()
            self.mini.hide()
            self.pairing_bubble.hide()
        elif self.current_attention and not self.hidden_by_user:
            self.mini.present(self.current_attention)

    def toggle_pet(self):
        self.hidden_by_user = not self.hidden_by_user
        self.pet.setVisible(not self.hidden_by_user and not self.fullscreen)

    def attention_changed(self, event):
        self.current_attention = event
        self.update_rest_state()
        if event and not self.fullscreen and not self.hidden_by_user:
            self.panel.hide()
            self.mini.present(event)
        else:
            self.mini.hide()

    def update_rest_state(self):
        needs_input = self.current_attention and self.current_attention['kind'] in {'permission', 'question'}
        if needs_input:
            self.pet.animation.attention_kind = self.current_attention['kind']
        state = 'attention' if needs_input else ('idle' if self.attention.active else 'sleeping')
        self.pet.sleeping = state == 'sleeping'
        if state == 'idle':
            self.pet.animation.set_activity(self.attention.current_activity)
        if state != self.pet.animation.state:
            self.pet.stop_walk()
            if state == 'sleeping':
                now = time.monotonic()
                self.idle_since = now
                self.idle_clip_changed_at = now
                clips, _ = idle_routine(time.localtime().tm_hour)
                self.pet.animation.collapsing = False
                self.pet.animation.idle_clip = clips[0]
                self.pet.animation.done_pending = (self.attention.current_activity == 'done')
            self.pet.animation.play(state)
        for provider, card in self.panel.cards.items():
            card.set_activity(self.attention.active_providers.get(provider))
        count = len(self.attention.active_providers)
        text = f"{count} AI aktif" if count else "Dinleniyor"
        self.panel.status.setText(f'<span style="color:#79e7c9">●</span>  {text}')
        self.export_mobile()

    def open_attention(self):
        if not self.current_attention:
            return
        desktop = {'claude': 'com.anthropic.Claude', 'codex': 'chatgpt', 'antigravity': 'antigravity'}[self.current_attention['provider']]
        subprocess.Popen(['gtk-launch', desktop], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.attention.acknowledge()

    def configure_popups(self, restore):
        from .integrations import popup_settings
        try:
            popup_settings(restore=restore)
        except (OSError, subprocess.SubprocessError):
            pass

    def set_pinned(self, value):
        self.pet.pinned = value
        self.pet.drag_start = None
        self.pet.stop_walk()
        self.pet.update_hint()
        self.store.settings["position"] = self.pet.position_for_save()
        self.store.setting("pinned", value)

    def set_pet_size(self, percent):
        self.pet.stop_walk()
        self.pet.apply_size(percent)
        self.panel.update_size_controls()
        self.store.settings["position"] = self.pet.position_for_save()
        self.store.setting("size_percent", self.pet.size_percent)

    @staticmethod
    def autostart_enabled():
        if os.name == "nt":
            from .windows import autostart_enabled
            return autostart_enabled()
        return (Path.home() / ".config/autostart/clawd-quota-pet.desktop").exists()

    def set_autostart(self, enabled):
        from .install import set_autostart
        try:
            set_autostart(enabled)
        except OSError:
            self.panel.startup.setChecked(self.autostart_enabled())
            self.panel.status.setText("Ayar kaydedilemedi")
            self.refresh_hint.start(3500)

    def login(self, provider):
        if provider in self.logins:
            return
        if provider == "antigravity":
            # Native sign-in owns OAuth renewal; no workspace trust is granted.
            try:
                self.native_antigravity = start_antigravity()
                if self.native_antigravity is None:
                    subprocess.Popen(["gtk-launch", "antigravity"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self.panel.cards[provider].note.setText("Antigravity uygulaması açılamadı.")
                return
            self.panel.cards[provider].note.setText("Antigravity’de giriş yapılınca bağlantı otomatik kontrol edilecek.")
            self.schedule.signed_in(provider, delay=10)
            return
        self.logins.add(provider)
        self.panel.cards[provider].note.setText("Giriş sayfası açılıyor…")
        self.panel.cards[provider].tick()
        def run():
            client = None
            try:
                if provider == "claude":
                    process = subprocess.Popen([executable("claude"), "auth", "login", "--claudeai"],
                                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                               creationflags=CLI_FLAGS)
                    self.login_processes[provider] = process
                    code = process.wait(timeout=600)
                    message = "" if code == 0 else "Giriş tamamlanmadı. Yeniden deneyebilirsin."
                else:
                    client = CodexClient()
                    self.login_processes[provider] = client.process
                    login = client.request("account/login/start", {"type": "chatgpt"})
                    from urllib.parse import urlparse
                    url = login.get("authUrl", "")
                    host = urlparse(url).hostname or ""
                    if urlparse(url).scheme != "https" or not any(host == domain or host.endswith("." + domain) for domain in ["openai.com", "chatgpt.com"]):
                        raise ProviderError("error", "Giriş adresi doğrulanamadı.")
                    if os.name == "nt":
                        os.startfile(url)
                    else:
                        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    deadline = time.monotonic() + 600
                    message = "Giriş zaman aşımına uğradı."
                    while time.monotonic() < deadline:
                        try:
                            event = client.next_message(20)
                        except ProviderError as exc:
                            if client.process.poll() is None:
                                continue
                            raise exc
                        if event.get("method") == "account/login/completed":
                            message = "" if event.get("params", {}).get("success") else "Giriş tamamlanmadı."
                            break
                self.events.login_done.emit(provider, message)
            except Exception:
                self.events.login_done.emit(provider, "Giriş tamamlanmadı. Yeniden deneyebilirsin.")
            finally:
                if client:
                    client.close()
                process = self.login_processes.pop(provider, None)
                if process and process.poll() is None:
                    process.terminate()
        threading.Thread(target=run, name=f"clawd-login-{provider}", daemon=True).start()

    def login_done(self, provider, message):
        self.logins.discard(provider)
        if message:
            self.panel.cards[provider].note.setText(message)
        if not message:
            self.schedule.signed_in(provider)
        self.refresh()

    def quit(self):
        self.timer.stop()
        self.idle_rotate.stop()
        self.attention.close()
        self.mini.hide()
        self.pairing_bubble.hide()
        if not self.args.no_network:
            self.configure_popups(True)
        if self.desktop:
            self.desktop.close()
        self.store.setting("position", self.pet.position_for_save())
        for process in list(self.login_processes.values()):
            if process.poll() is None:
                process.terminate()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.app.quit()


def main():
    parser = argparse.ArgumentParser(description="Clawd · Masaüstü kota arkadaşı")
    parser.add_argument("--panel", action="store_true", help="Kullanım panelini aç")
    parser.add_argument("--no-network", action="store_true", help="Yalnızca yerel önbellek (test)")
    parser.add_argument("--screenshot", type=Path, help="Paneli PNG olarak kaydet (test)")
    parser.add_argument("--quit-after", type=int, help="Belirtilen saniye sonra çık (test)")
    args = parser.parse_args()
    if sys.platform.startswith("linux") and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Clawd Quota Pet")
    app.setDesktopFileName("clawd-quota-pet")
    app.setWindowIcon(icon())
    app.setQuitOnLastWindowClosed(False)
    if os.name == "nt":
        import hashlib
        user_id = hashlib.sha256(str(Path.home()).casefold().encode()).hexdigest()[:20]
    else:
        user_id = str(os.getuid())
    server_name = "clawd-quota-pet-" + user_id
    if not args.screenshot:
        socket = QLocalSocket()
        socket.connectToServer(server_name)
        if socket.waitForConnected(400):
            socket.write(b"show")
            socket.waitForBytesWritten(400)
            return
        QLocalServer.removeServer(server_name)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    if not args.screenshot:
        server.listen(server_name)
    controller = Controller(app, args)
    def show_existing():
        connection = server.nextPendingConnection()
        if connection:
            connection.close()
        if not controller.panel.isVisible():
            controller.toggle_panel()
    server.newConnection.connect(show_existing)
    signal.signal(signal.SIGTERM, lambda *_: controller.quit())
    signal.signal(signal.SIGINT, lambda *_: controller.quit())
    if args.screenshot:
        def capture():
            controller.panel.open_near(controller.pet.pos())
            args.screenshot.parent.mkdir(parents=True, exist_ok=True)
            controller.panel.grab().save(str(args.screenshot))
        QTimer.singleShot(2000 if args.no_network else 12000, capture)
    if args.quit_after:
        QTimer.singleShot(args.quit_after * 1000, controller.quit)
    app.exec()


if __name__ == "__main__":
    main()
