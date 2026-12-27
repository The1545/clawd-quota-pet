"""Local, transparent MyClawd clips selected by actual activity."""
from bisect import bisect_right
from collections import deque
from functools import lru_cache
from pathlib import Path
import time

from PySide6.QtCore import QObject, QRectF, Qt, Signal, QTimer
from PySide6.QtGui import QIcon, QImageReader, QPainter, QPixmap

ASSETS = Path(__file__).parent / "assets"
BASE_CLIPS = (
    "idle", "idle-doze", "idle-yawn", "collapse", "lying-sleep", "sleep-sequence", "wake", "ask", "permission", "thinking", "offline",
    "idle-coffee", "idle-book", "idle-look", "idle-heart", "idle-juggle",
    "idle-swag", "hello", "night-owl", "limit-5h", "limit-7d", "celebrate",
    "writing", "reading", "bash", "git", "git-commit", "git-push", "git-pr",
    "search", "web-fetch", "browser", "testing", "build", "deploy",
    "database", "debug", "agent", "tool-failure", "done",
)
# Exact [enter_ms, exit_ms] from codechrisb/MyClawd GIF durations.
TRANSITIONS = {
    "night-owl": (600, 600),
    "thinking": (600, 600),
    "ask": (700, 600),
    "permission": (600, 600),
    "offline": (600, 600),
    "idle-doze": (3600, 1200),
    "idle-yawn": (600, 600),
    "idle-coffee": (600, 600),
    "idle-book": (600, 600),
    "idle-look": (600, 600),
    "idle-heart": (1000, 1000),
    "idle-juggle": (600, 600),
    "idle-swag": (2100, 2100),
    "hello": (600, 600),
    "limit-5h": (600, 600),
    "limit-7d": (600, 600),
    "celebrate": (600, 600),
    "writing": (600, 600),
    "reading": (600, 600),
    "bash": (600, 600),
    "git": (600, 600),
    "git-commit": (600, 600),
    "git-push": (600, 600),
    "git-pr": (600, 600),
    "search": (600, 600),
    "web-fetch": (600, 600),
    "browser": (600, 600),
    "testing": (600, 600),
    "build": (600, 600),
    "deploy": (600, 600),
    "database": (600, 600),
    "debug": (600, 600),
    "agent": (1000, 1000),
    "tool-failure": (600, 600),
    "done": (600, 600),
}
MYCLAWD_CLIPS = BASE_CLIPS + tuple(
    f"{name}-{phase}" for name in TRANSITIONS for phase in ("enter", "exit")
)
IDLE_MORNING_CLIPS = ("idle-coffee", "idle-book")
IDLE_DAY_CLIPS = ("idle-book", "idle-coffee", "idle-look", "idle-heart", "idle-juggle", "idle-swag")
IDLE_NIGHT_CLIPS = ("night-owl",)


def idle_routine(hour):
    """Return (active_clips, sleep_after_seconds) for the given local hour."""
    if 0 <= hour < 6:
        return IDLE_NIGHT_CLIPS, 180      # 3 dk gece kuşu -> uyku
    if 22 <= hour <= 23:
        return IDLE_NIGHT_CLIPS, 360      # 6 dk gece kuşu -> uyku
    if 6 <= hour < 12:
        return IDLE_MORNING_CLIPS, 720    # 12 dk kahve/kitap -> uyku
    return IDLE_DAY_CLIPS, 720            # 12 dk gündüz modu -> uyku


def icon():
    canvas = QPixmap(64, 64)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    source = clip_frame("idle", 0)
    painter.drawImage(QRectF(0, 8, 64, 48), source, QRectF(0, 4, 80, 60))
    painter.end()
    return QIcon(canvas)


@lru_cache(maxsize=120)
def clip(name):
    """Decode once, retaining GIF holds (not every frame lasts 100 ms)."""
    reader = QImageReader(str(ASSETS / "myclawd" / f"{name}.gif"))
    frames, ends, duration = [], [], 0
    while reader.canRead():
        frame = reader.read()
        if frame.isNull():
            raise ValueError(f"Invalid animation: {name}")
        frames.append(frame)
        duration += max(20, reader.nextImageDelay())
        ends.append(duration)
    if not frames:
        raise ValueError(f"Missing animation: {name}")
    return frames, ends, duration


def clip_frame(name, elapsed, loop=True):
    frames, ends, duration = clip(name)
    ms = max(0, int(elapsed * 1000))
    if loop:
        ms %= duration
    elif ms >= duration:
        return frames[-1]
    return frames[bisect_right(ends, ms)]


class ClawdAnimation(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.frame = QPixmap(224, 108)
        self.frame.fill(Qt.transparent)
        self.state = ""
        self.attention_kind = "question"
        self.activity_clip = "thinking"
        self.pairing_mode = False
        self.asleep = False
        clips, _ = idle_routine(time.localtime().tm_hour)
        self.idle_clip = clips[0]
        self.current_clip = self.idle_clip
        self.started = time.monotonic()
        self.paused = False
        self.walking = False
        self.yawn = False
        self.collapsing = False
        self.waking = False
        self.done_pending = False
        self.queue = deque()
        self.stage_started = self.started
        self.stage_clip = ""
        self.stage_duration = 0.0
        self.target_loop = self.idle_clip
        self.previous = None
        self.transition_started = self.started
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.update_frame)
        self.timer.start()
        self.play("sleeping")

    def begin_transition(self):
        self.previous = self.frame.copy() if self.state else None
        self.transition_started = time.monotonic()

    def play(self, state):
        if state == self.state:
            return
        self.begin_transition()
        self.yawn = state == "sleeping" and bool(self.state)
        self.state = state
        self.started = time.monotonic()
        self.update_frame()

    def set_walking(self, walking):
        if walking == self.walking:
            return
        self.begin_transition()
        self.walking = walking
        self.update_frame()

    def set_pairing(self, active):
        active = bool(active)
        if active == self.pairing_mode:
            return
        self.begin_transition()
        self.pairing_mode = active
        self.started = time.monotonic()
        self.update_frame()

    def _queue_transition(self, target, force_enter=True, prepend=(), skip_exit=False):
        old_base = self.target_loop
        if old_base == target and not prepend:
            return
        self.queue.clear()
        self.stage_clip = ""
        self.stage_duration = 0.0
        if old_base == "lying-sleep" and target not in ("collapse", "lying-sleep"):
            self.queue.append(("wake", 1.15))
        elif not skip_exit and old_base in TRANSITIONS and old_base != target:
            self.queue.append((f"{old_base}-exit", TRANSITIONS[old_base][1] / 1000.0))
        for item in prepend:
            self.queue.append(item)
        if force_enter and target in TRANSITIONS:
            self.queue.append((f"{target}-enter", TRANSITIONS[target][0] / 1000.0))
        self.target_loop = target
        if self.queue:
            self.stage_clip, self.stage_duration = self.queue.popleft()
            self.stage_started = time.monotonic()

    def set_activity(self, name):
        if name not in BASE_CLIPS:
            name = "thinking"
        self.activity_clip = name
        self.update_frame()

    def set_idle_clip(self, name, yawn=False, collapse=False, wake=False):
        if name not in BASE_CLIPS or name == self.idle_clip:
            return
        prev = self.idle_clip
        self.idle_clip = name
        self.asleep = name in ("idle-doze", "lying-sleep")
        if self.state == "sleeping" and not self.pairing_mode:
            self.yawn = bool(yawn)
            self.collapsing = bool(collapse)
            self.waking = bool(wake)
            self.started = time.monotonic()
            prepend = []
            if yawn:
                prepend = [
                    ("idle-yawn-enter", 0.6),
                    ("idle-yawn", 2.4),
                    ("idle-yawn-exit", 0.6),
                ]
            elif collapse:
                prepend = [("collapse", 1.2)]
                self._queue_transition(name, force_enter=False, prepend=prepend, skip_exit=True)
                self.update_frame()
                return
            elif wake and prev != "lying-sleep":
                prepend = []
            self._queue_transition(name, force_enter=True, prepend=prepend, skip_exit=(prev == "lying-sleep"))
        self.update_frame()

    def set_paused(self, value):
        self.paused = value
        self.timer.stop() if value else self.timer.start()

    def update_frame(self):
        now = time.monotonic()
        elapsed = now - self.started
        desired = None
        if self.pairing_mode:
            desired = "permission"
        elif self.state == "attention":
            desired = "permission" if self.attention_kind == "permission" else "ask"
        elif self.state == "idle":
            desired = "idle" if self.walking else self.activity_clip
        if desired is not None:
            if desired != self.target_loop:
                self._queue_transition(desired, force_enter=desired in TRANSITIONS)
        elif self.target_loop != self.idle_clip:
            prepend = []
            if self.done_pending:
                prepend = [("done-enter", 0.6), ("done", 3.2), ("done-exit", 0.6)]
                self.done_pending = False
            elif self.yawn:
                prepend = [("idle-yawn-enter", 0.6), ("idle-yawn", 2.4), ("idle-yawn-exit", 0.6)]
            self._queue_transition(self.idle_clip, force_enter=self.idle_clip in TRANSITIONS, prepend=prepend)
        while self.stage_clip and (now - self.stage_started) >= self.stage_duration:
            if self.queue:
                self.stage_clip, self.stage_duration = self.queue.popleft()
                self.stage_started = now
            else:
                self.stage_clip = ""
                self.stage_duration = 0.0
                self.yawn = False
                self.collapsing = False
                self.waking = False
        if self.stage_clip:
            name = self.stage_clip
            clip_elapsed = now - self.stage_started
            loop_clip = False
        else:
            name = self.target_loop
            clip_elapsed = elapsed
            loop_clip = True
        self.current_clip = name
        source = clip_frame(name, clip_elapsed, loop=loop_clip)
        current = QPixmap(self.frame.size())
        current.fill(Qt.transparent)
        p = QPainter(current)
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        # The head remains at (64, 47), directly underneath both speech bubbles.
        # Render the complete 192x64 scene; do not crop raised hands or props.
        p.drawImage(24, 39, source)
        if self.walking and self.state == "idle":
            # Walking is tied to actual window movement, never played at rest.
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(40, 83, 48, 14, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            phase = int(time.monotonic() / .24) % 2
            p.setBrush(source.pixelColor(20, 12))
            p.setPen(Qt.NoPen)
            for i, x in enumerate((40, 52, 64, 76)):
                lift = 3 if i % 2 == phase else 0
                p.drawRect(x, 83, 6, 12-lift)
        p.end()
        self.frame.fill(Qt.transparent)
        p = QPainter(self.frame)
        blend = min(1., (time.monotonic()-self.transition_started) / .18)
        if self.previous is not None and blend < 1:
            p.setOpacity(1-blend)
            p.drawPixmap(0, 0, self.previous)
            p.setOpacity(blend)
        else:
            self.previous = None
        p.drawPixmap(0, 0, current)
        p.end()
        self.changed.emit()
