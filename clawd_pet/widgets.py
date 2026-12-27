"""Compact quota popover: measured limits first, secondary controls in the menu."""
from datetime import datetime
import os

from PySide6.QtCore import QSize, QEasingCurve, QPoint, QParallelAnimationGroup, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QProgressBar, QScrollArea, QVBoxLayout, QWidget)

from .attention import ACTIVITY_LABELS
from .domain import Snapshot, countdown
from .visuals import ASSETS
import time

def quota_colors(remaining):
    if remaining <= 15:
        return "#ff8587", "#ff9ea0"
    if remaining <= 40:
        return "#ffb077", "#ffbc8c"
    return "#6bd8bc", "#f7f6fc"


def ordered_windows(quotas):
    if len(quotas) == 2:
        periods = [q.label.split("·")[-1].strip().lower() for q in quotas]
        if periods[0] == "haftalık" and periods[1] in ("5 saat", "5 saatlik"):
            return quotas[::-1]
    return quotas


PROVIDERS = [("claude", "Claude"), ("codex", "Codex"), ("antigravity", "Antigravity")]

STYLE = """
QWidget { color: #f7f6fc; font-family: 'Noto Sans'; font-size: 11px; }
QFrame#shell { background: transparent; border: none; }
QFrame#card { background: #1c1f31; border: 1px solid #303348; border-radius: 14px; }
QLabel { background: transparent; border: none; }
QLabel#title { font-size: 15px; font-weight: 600; }
QLabel#muted { color: #b3b6cd; font-size: 10px; }
QLabel#name { font-size: 14px; font-weight: 600; }
QLabel#brand { font-size: 21px; font-weight: 800; }
QLabel#state { font-size: 11px; font-weight: 500; color: #eeedf9; }
QLabel#live { font-size: 10px; font-weight: 600; color: #83ead0; background: #213b40; border-radius: 6px; padding: 2px 6px; }
QFrame#card[active="true"] { border-color: #41786f; }
QLabel#reset { color: #b3b6cd; font-size: 11px; }
QLabel#window { color: #cbccde; font-size: 11px; font-weight: 500; }
QFrame#divider { background: #313449; border: none; }
QLabel#plan { font-size: 10px; font-weight: 600; color: #d7d8ea; background: #303348; border-radius: 6px; padding: 2px 6px; }
QLabel#percent { font-size: 25px; font-weight: 650; color: #f7f6fc; }
QPushButton { background: #303348; border: 1px solid #424660; border-radius: 6px; padding: 4px 7px; font-size: 10px; }
QPushButton:hover { background: #3c405b; }
QPushButton:pressed { background: #4f5471; }
QPushButton:disabled { color: #8488a2; }
QPushButton#link { color: #ffb38e; background: #392b38; border-color: #644254; }
QPushButton#plain { border: none; background: transparent; color: #b3b6cd; font-size: 16px; padding: 0; }
QPushButton#plain:hover { color: #ffffff; background: #343850; }
QPushButton#circle { padding: 0; border-radius: 15px; background: rgba(18,19,39,174); border: 1px solid rgba(255,255,255,44); }
QPushButton#circle:hover, QPushButton#circle:focus { background: #494569; border-color: #8d88ad; }
QPushButton#circle:checked { background: #426361; border-color: #75dfc0; }
QPushButton#option { text-align: left; padding: 0 12px; font-size: 13px; font-weight: 500; border-radius: 10px; background: #1c1f31; border: 1px solid #303348; }
QPushButton#option:hover, QPushButton#option:focus { background: #292d43; border-color: #525973; }
QFrame#sizeRow { background: #1c1f31; border: 1px solid #303348; border-radius: 10px; }
QLabel#sizeTitle { font-size: 13px; font-weight: 500; }
QPushButton#step { background: #303449; border: none; border-radius: 7px; padding: 0; font-size: 18px; }
QPushButton#step:hover, QPushButton#step:focus { background: #484e69; }
QPushButton#step:disabled { background: #262a3d; color: #757a94; }
QPushButton#sizeValue { font-size: 12px; font-weight: 600; color: #91e8d2; padding: 0; border: none; background: transparent; }
QPushButton#sizeValue:hover, QPushButton#sizeValue:focus { color: white; }
QPushButton#option[exit="true"] { color: #ffaaa9; }
QPushButton#back { text-align: left; padding: 0; background: transparent; border: none; color: #92e6d1; font-size: 12px; font-weight: 600; }
QPushButton#back:hover, QPushButton#back:focus { color: white; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { width: 4px; background: transparent; }
QScrollBar::handle:vertical { background: #757a98; border-radius: 2px; min-height: 20px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #1c1f31; color: #f7f6fc; border: 1px solid #484e67; padding: 5px; }
"""


# Local vector icons keep the panel independent of the desktop icon theme.
ICONS = {
    "refresh": 'M20 11a8 8 0 1 0-2 6M20 5v6h-6',
    "settings": 'M10 2h4l.6 2.6 2 1.2 2.6-.8 2 3.5-2 1.9v3.2l2 1.9-2 3.5-2.6-.8-2 1.2L14 22h-4l-.6-2.6-2-1.2-2.6.8-2-3.5 2-1.9v-3.2l-2-1.9 2-3.5 2.6.8 2-1.2z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
    "close": 'M6 6l12 12M6 18 18 6',
    "size": 'M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6M4 4l5 5m6 6 5 5',
    "phone": 'M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2zM11 18h2',
    "pin": 'M8 3h8m-7 0v7l-4 4v1h14v-1l-4-4V3M12 15v6',
    "power": 'M12 2v9M6 5a9 9 0 1 0 12 0',
    "exit": 'M10 4H4v16h6M9 12h12m-5-5 5 5-5 5',
    "back": 'M20 12H4m7-7-7 7 7 7',
    "next": 'M9 6l6 6-6 6',
}


def line_icon(name, color="#f7f6fc"):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path d="{ICONS[name]}" fill="none" stroke="{color}" stroke-width="1.8" '
           'stroke-linejoin="round" stroke-linecap="round"/></svg>')
    pixmap = QPixmap(40, 40)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(pixmap)


class Option(QPushButton):
    def __init__(self, icon, label, checkable=False):
        super().__init__("  " + label)
        self.setObjectName("option")
        self.setAccessibleName(label)
        self.setProperty("exit", icon == "exit")
        self.setIcon(line_icon(icon, "#ffaaa9" if icon == "exit" else "#b5b9d4"))
        self.setIconSize(QSize(18, 18))
        self.setFixedHeight(45)
        self.setCheckable(checkable)
        self.setCursor(Qt.PointingHandCursor)
        self.arrow = line_icon("next", "#b5b9d4") if icon == "phone" else None

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        if self.isCheckable():
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            x, y = self.width() - 48, (self.height() - 19) / 2
            painter.setBrush(QColor("#75dfc0" if self.isChecked() else "#484c66"))
            painter.drawRoundedRect(QRectF(x, y, 34, 19), 9.5, 9.5)
            painter.setBrush(QColor("#142b2b" if self.isChecked() else "#e0e1ed"))
            painter.drawEllipse(QRectF(x + (18 if self.isChecked() else 3), y + 3, 13, 13))
        elif self.arrow:
            self.arrow.paint(painter, self.width() - 32, (self.height() - 18) // 2, 18, 18)


class QuotaBar(QProgressBar):
    """Keep the measured value accessible while drawing the mobile segmented meter."""
    def __init__(self):
        super().__init__()
        self.setRange(0, 1000)
        self.setTextVisible(False)
        self.setFixedHeight(6)
        self.color = QColor("#6bd8bc")

    def set_color(self, color):
        if self.color != QColor(color):
            self.color = QColor(color)
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        end = round(self.width() * max(0, self.value()) / self.maximum())
        for i in range(20):
            x = round(i * (self.width() + 2) / 20)
            width = round((i + 1) * (self.width() + 2) / 20) - x - 2
            painter.fillRect(x, 0, width, self.height(), QColor("#393d54"))
            if end > x:
                painter.fillRect(x, 0, min(width, end - x), self.height(), self.color)


def reset_caption(epoch):
    remaining = countdown(epoch)
    if epoch <= time.time():
        return remaining
    at = datetime.fromtimestamp(epoch)
    day = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")[at.weekday()]
    prefix = day + " " if at.date() != datetime.now().date() else ""
    return f"{remaining.removesuffix(' sonra')} · {prefix}{at:%H:%M}"


class QuotaCard(QFrame):
    def __init__(self, provider, name, controller):
        super().__init__()
        self.provider, self.controller = provider, controller
        self.snapshot = Snapshot(provider)
        self.rows = []
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(7)
        if provider == "codex":
            logo = QLabel()
            logo.setFixedSize(22, 22)
            pixmap = QPixmap(str(ASSETS / "codex-icon.png")).scaled(22, 22, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            logo.setPixmap(pixmap)
            logo.setAccessibleName("Codex")
            header.addWidget(logo)
            title = QLabel(name)
            title.setObjectName("name")
            header.addWidget(title)
        else:
            logo = QSvgWidget(str(ASSETS / f"{provider}.svg"))
            logo.setFixedSize(22, 22)
            logo.setAccessibleName(name)
            header.addWidget(logo)
            title = QLabel(name)
            title.setObjectName("name")
            header.addWidget(title)
        header.addStretch()
        self.live = QLabel()
        self.live.setObjectName("live")
        self.live.hide()
        header.addWidget(self.live)
        self.plan = QLabel()
        self.plan.setObjectName("plan")
        self.plan.hide()
        header.addWidget(self.plan)
        layout.addLayout(header)
        self.body = QGridLayout()
        self.body.setHorizontalSpacing(10)
        self.body.setVerticalSpacing(11)
        layout.addLayout(self.body)
        self.note = QLabel("Bağlantı kontrol ediliyor…")
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        layout.addWidget(self.note)
        self.connect_button = QPushButton("Giriş yap  ↗")
        self.connect_button.setObjectName("link")
        self.connect_button.clicked.connect(lambda: controller.login(provider))
        self.connect_button.hide()
        layout.addWidget(self.connect_button)

    def set_activity(self, activity):
        self.live.setText("●  " + ACTIVITY_LABELS.get(activity, "Çalışıyor"))
        self.live.setVisible(bool(activity))
        if bool(self.property("active")) != bool(activity):
            self.setProperty("active", bool(activity))
            self.style().unpolish(self)
            self.style().polish(self)

    def update_snapshot(self, snapshot):
        self.snapshot = snapshot
        while self.body.count():
            item = self.body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.rows.clear()
        self.plan.setText(snapshot.plan.replace("_", " ").upper())
        self.plan.setVisible(bool(snapshot.plan))
        for index, quota in enumerate(ordered_windows(snapshot.quotas)):
            widget = QWidget()
            layout = QVBoxLayout(widget)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(3)
            title = QLabel(quota.label)
            title.setObjectName("window")
            title.setWordWrap(True)
            layout.addWidget(title)
            percentage = QLabel()
            percentage.setObjectName("percent")
            layout.addWidget(percentage)
            bar = QuotaBar()
            bar.setAccessibleName(quota.label + " kalan yüzde")
            layout.addWidget(bar)
            reset = QLabel()
            reset.setObjectName("reset")
            reset.setWordWrap(True)
            layout.addWidget(reset)
            if index % 2:
                divider = QFrame()
                divider.setObjectName("divider")
                divider.setFixedWidth(1)
                self.body.addWidget(divider, index // 2, 1)
            column = 2 * (index % 2)
            span = 3 if column == 0 and index == len(snapshot.quotas) - 1 else 1
            self.body.addWidget(widget, index // 2, column, 1, span)
            self.body.setColumnStretch(column, 1)
            self.rows.append((quota, percentage, bar, reset, title))
        self.connect_button.setVisible(snapshot.status in {"auth", "renewing"})
        self.connect_button.setText("Giriş yap  ↗" if snapshot.status == "auth" else "Yenile  ↗")
        self.tick()
        if hasattr(self.controller, "panel"):
            QTimer.singleShot(0, self.controller.panel.fit_content)

    def tick(self):
        snap = self.snapshot
        blocking = next((q for q in snap.quotas if q.remaining == 0 and not q.disabled and not q.expired()), None)
        is_stale = snap.status not in ("ok", "cached") or (time.time() - snap.fetched_at) > 900
        for quota, percentage, bar, reset, _title in self.rows:
            remaining, expired = quota.remaining, quota.expired()
            percentage.setText("—" if remaining is None or expired or quota.disabled else f"%{remaining:.0f}")
            blocked = blocking is not None and blocking is not quota and quota.resets_at is None
            if is_stale or expired or quota.disabled or remaining is None or blocked:
                bar_color, text_color = "#797d9a", "#b3b6cd"
            else:
                bar_color, text_color = quota_colors(remaining)
            percentage.setStyleSheet(f"color: {text_color};")
            bar.set_color(bar_color)
            bar.setValue(0 if remaining is None or expired else round(remaining * 10))
            if quota.disabled:
                reset_text = "Geçici olarak pasif"
            elif quota.resets_at is not None:
                reset_text = reset_caption(quota.resets_at)
            elif blocked:
                reset_text = "Haftalık limit dolu" if "hafta" in blocking.label.lower() else "Üst limiti bekliyor"
            elif remaining == 100:
                reset_text = "Kullanım başlamadı"
            else:
                reset_text = ""
            reset.setText(reset_text)
            reset.setVisible(bool(reset_text))
            percentage.setToolTip("Kullanılan: " + ("bilinmiyor" if quota.used is None else f"%{quota.used:g}"))
        self.note.setToolTip("")
        if self.provider in self.controller.logins:
            self.note.setText("Girişin tamamlanması bekleniyor…")
            self.note.show()
        elif snap.status in {"ok", "cached"}:
            text = "Eski ölçüm · yeniden kontrol ediliyor" if time.time() - snap.fetched_at > 900 else ""
            self.note.setText(text)
            self.note.setVisible(bool(text))
        elif snap.status == "rate_limited":
            wait = countdown(snap.retry_at).replace("Yenilenme doğrulanıyor…", "Şimdi yeniden kontrol ediliyor…")
            self.note.setText("Güncelleme bekliyor · " + wait + ("\nSon ölçüm gösteriliyor." if snap.quotas else ""))
            self.note.setToolTip("Hizmetin istek sınırına ulaşıldı. Bekleme süresi dolunca otomatik denenecek.")
            self.note.show()
        else:
            message = snap.message
            if snap.status in {"offline", "error", "unavailable"} and snap.retry_at:
                seconds = max(0, int(snap.retry_at - time.time() + .99))
                message = ("Bağlantı kesildi" if snap.status == "offline" else "Ölçüm alınamadı")
                message += f" · {seconds} sn sonra tekrar" if seconds else " · Kontrol ediliyor…"
                self.note.setToolTip(snap.message)
            self.note.setText(message + (" Son ölçüm gösteriliyor." if snap.quotas else ""))
            self.note.show()
        self.connect_button.setEnabled(self.provider not in self.controller.logins)


class Panel(QWidget):
    TAIL = 14
    SCENE = 94

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.pet_point = None
        self.tail_below = True
        self.tail_x = 270
        self.closing = False
        self.settled_pos = QPoint()
        self.transition = QParallelAnimationGroup(self)
        self.fade = QPropertyAnimation(self, b"windowOpacity")
        self.slide = QPropertyAnimation(self, b"pos")
        self.transition.addAnimation(self.fade)
        self.transition.addAnimation(self.slide)
        self.transition.finished.connect(self.finish_transition)
        self.setWindowTitle("Clawd · Limitler")
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.setFixedWidth(340)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, self.TAIL)
        shell = QFrame()
        shell.setObjectName("shell")
        outer.addWidget(shell)
        layout = QVBoxLayout(shell)
        self.landscape = QPixmap(str(ASSETS.parent / "web" / "valley.svg"))
        layout.setContentsMargins(12, 0, 12, 12)
        layout.setSpacing(7)
        hero = QHBoxLayout()
        hero.setContentsMargins(3, 10, 0, 0)
        hero.setSpacing(6)
        brand = QLabel("Clawd")
        brand.setObjectName("brand")
        hero.addWidget(brand)
        self.status = QLabel('<span style="color:#79e7c9">●</span>  Dinleniyor')
        self.status.setObjectName("state")
        hero.addWidget(self.status, 1)
        self.refresh = self.icon_button("refresh", "Limitleri yenile", lambda: controller.refresh(force=True))
        self.settings = self.icon_button("settings", "Ayarlar", self.show_settings)
        self.settings.setCheckable(True)
        for button in (self.refresh, self.settings, self.icon_button("close", "Paneli kapat", self.dismiss)):
            hero.addWidget(button)
        scene = QWidget()
        scene.setFixedHeight(self.SCENE - layout.spacing())
        hero.setAlignment(Qt.AlignTop)
        scene.setLayout(hero)
        layout.addWidget(scene)

        heading = QHBoxLayout()
        heading.setContentsMargins(3, 0, 3, 1)
        self.title = QLabel("Kalan limitler")
        self.title.setObjectName("title")
        heading.addWidget(self.title)
        heading.addStretch()
        self.freshness = QLabel()
        self.freshness.setObjectName("muted")
        heading.addWidget(self.freshness)
        back = QPushButton(line_icon("back", "#92e6d1"), " Limitler")
        back.setObjectName("back")
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(lambda: self.show_settings(False))
        back.hide()
        self.back = back
        heading.addWidget(back)
        layout.addLayout(heading)
        self.heading = heading
        self.shell_layout = layout
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setObjectName("contents")
        self.content.setStyleSheet("QWidget#contents {background: transparent;}")
        self.cards_layout = QVBoxLayout(self.content)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(7)
        self.cards = {}
        for provider, name in PROVIDERS:
            card = QuotaCard(provider, name, controller)
            self.cards[provider] = card
            self.cards_layout.addWidget(card)
        self.scroll.setWidget(self.content)
        layout.addWidget(self.scroll)
        self.options = QWidget()
        options = QVBoxLayout(self.options)
        options.setContentsMargins(0, 0, 0, 0)
        options.setSpacing(6)
        self.pair = Option("phone", "Telefon eşleştir")
        self.pair.clicked.connect(controller.show_mobile_pairing)
        self.pin = Option("pin", "Yerini sabitle", True)
        self.pin.clicked.connect(controller.set_pinned)
        self.startup = Option("power", "Açılışta başlat", True)
        self.startup.clicked.connect(controller.set_autostart)
        quit_button = Option("exit", "Clawd’dan çık")
        quit_button.clicked.connect(controller.quit)
        for option in (self.pair, self.size_row(), self.pin, self.startup, quit_button):
            options.addWidget(option)
        self.options.hide()
        self.cards_layout.addWidget(self.options)
        self.resize(340, 360)

    def size_row(self):
        row = QFrame()
        row.setObjectName("sizeRow")
        row.setFixedHeight(45)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 0, 10, 0)
        layout.setSpacing(4)
        icon = QLabel()
        icon.setPixmap(line_icon("size", "#b5b9d4").pixmap(18, 18))
        layout.addWidget(icon)
        layout.addSpacing(6)
        label = QLabel("Clawd boyutu")
        label.setObjectName("sizeTitle")
        layout.addWidget(label, 1)
        self.smaller = QPushButton("−")
        self.size_value = QPushButton()
        self.larger = QPushButton("+")
        for button, hint in ((self.smaller, "Clawd’ı küçült"), (self.size_value, "İlk boyuta dön"),
                             (self.larger, "Clawd’ı büyüt")):
            reset = button is self.size_value
            button.setObjectName("sizeValue" if reset else "step")
            button.setAccessibleName(hint)
            button.setToolTip(hint)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(46 if reset else 28, 28)
            layout.addWidget(button)
        self.smaller.clicked.connect(lambda: self.change_size(-1))
        self.larger.clicked.connect(lambda: self.change_size(1))
        self.size_value.clicked.connect(lambda: self.controller.set_pet_size(self.controller.pet.MIN_SIZE))
        return row

    def change_size(self, direction):
        pet = self.controller.pet
        self.controller.set_pet_size(pet.size_percent + direction * pet.SIZE_STEP)

    def update_size_controls(self):
        pet = self.controller.pet
        self.size_value.setText(f"%{pet.size_percent}")
        self.smaller.setEnabled(pet.size_percent > pet.MIN_SIZE)
        self.larger.setEnabled(pet.size_percent < pet.MAX_SIZE)

    @staticmethod
    def icon_button(name, label, action):
        button = QPushButton()
        button.setIcon(line_icon(name))
        button.setObjectName("circle")
        button.setAccessibleName(label)
        button.setToolTip(label)
        button.setFixedSize(30, 30)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(action)
        return button

    def show_settings(self, enabled):
        self.settings.setChecked(enabled)
        self.title.setText("Ayarlar" if enabled else "Kalan limitler")
        self.back.setVisible(enabled)
        self.freshness.setVisible(not enabled)
        for card in self.cards.values():
            card.setVisible(not enabled)
        self.options.setVisible(enabled)
        if enabled:
            self.update_size_controls()
            self.pin.setChecked(self.controller.pet.pinned)
            self.startup.setChecked(self.controller.autostart_enabled())
        self.scroll.verticalScrollBar().setValue(0)
        self.fit_content()

    def fit_content(self):
        width = self.width() - 24
        items = [self.options] if self.settings.isChecked() else list(self.cards.values())
        heights = []
        for card in items:
            card.layout().invalidate()
            card.layout().activate()
            heights.append(max(card.minimumSizeHint().height(), card.heightForWidth(width)))
        height = sum(heights) + self.cards_layout.spacing() * (len(heights) - 1)
        chrome = (self.SCENE + self.heading.sizeHint().height() + self.shell_layout.spacing()
                  + self.shell_layout.contentsMargins().bottom() + self.TAIL)
        point = self.pet_point or self.controller.pet.pos()
        center, head, feet, rect = self.controller.pet.bubble_geometry(point)
        above = head - 3 - (rect.top() + 8)
        below = rect.bottom() - 8 - (feet + 3)
        desired = min(height + 2 + chrome, 590)
        self.tail_below = above >= desired or above >= below
        space = above if self.tail_below else below
        max_height = min(590, max(150, space))
        self.layout().setContentsMargins(0, 0 if self.tail_below else self.TAIL,
                                        0, self.TAIL if self.tail_below else 0)
        self.scroll.setFixedHeight(max(1, min(height + 2, max_height - chrome)))
        self.setFixedHeight(chrome + self.scroll.height())
        x = max(rect.left() + 8, min(center - 270, rect.right() - self.width() - 8))
        y = head - 3 - self.height() if self.tail_below else feet + 3
        self.tail_x = max(24, min(center - x, self.width() - 24))
        self.settled_pos = QPoint(x, y)
        if self.transition.state() != QParallelAnimationGroup.Running:
            self.move(self.settled_pos)
        else:
            offset = QPoint(0, 10 if self.tail_below else -10) if self.closing else QPoint()
            self.slide.setEndValue(self.settled_pos + offset)
        self.update()

    def bubble_path(self):
        top = 0 if self.tail_below else self.TAIL
        body = QRectF(.5, top + .5, self.width() - 1, self.height() - self.TAIL - 1)
        path = QPainterPath()
        path.addRoundedRect(body, 15, 15)
        tail = QPainterPath()
        base = body.bottom() - 1 if self.tail_below else body.top() + 1
        tip = self.height() - 1 if self.tail_below else 1
        tail.moveTo(self.tail_x - 11, base)
        tail.lineTo(self.tail_x, tip)
        tail.lineTo(self.tail_x + 11, base)
        tail.closeSubpath()
        return path.united(tail)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = self.bubble_path()
        painter.fillPath(path, QColor("#111321"))
        painter.save()
        painter.setClipPath(path)
        y = 0 if self.tail_below else self.TAIL
        painter.drawPixmap(-134, y, self.landscape)
        # Keep the stars out of the wordmark without masking the sunset.
        ink = QLinearGradient(0, y + 28, 0, y + 44)
        ink.setColorAt(0, QColor(22, 23, 46, 195))
        ink.setColorAt(1, QColor(22, 23, 46, 0))
        painter.fillRect(0, y, self.width(), 47, ink)
        painter.restore()
        painter.strokePath(path, QPen(QColor("#414561"), 1))

    def follow_pet(self, point):
        self.pet_point = QPoint(point)
        self.fit_content()

    def animate_to(self, opacity, position, duration):
        self.transition.stop()
        for animation, start, end in [(self.fade, self.windowOpacity(), opacity),
                                       (self.slide, self.pos(), position)]:
            animation.setDuration(duration)
            animation.setEasingCurve(QEasingCurve.OutCubic)
            animation.setStartValue(start)
            animation.setEndValue(end)
        self.transition.start()

    def dismiss(self):
        if not self.isVisible() or self.closing:
            return
        self.closing = True
        self.animate_to(0., self.settled_pos + QPoint(0, 10 if self.tail_below else -10), 130)

    def finish_transition(self):
        if self.closing:
            self.hide()

    def hideEvent(self, event):
        self.transition.stop()
        self.closing = False
        self.setWindowOpacity(1.)
        super().hideEvent(event)

    def open_near(self, point, settings=False):
        was_visible = self.isVisible()
        self.transition.stop()
        self.closing = False
        self.pet_point = QPoint(point)
        self.show_settings(settings)
        if not was_visible:
            self.setWindowOpacity(0.)
            self.move(self.settled_pos + QPoint(0, 10 if self.tail_below else -10))
        self.show()
        self.raise_()
        self.activateWindow()
        self.animate_to(1., self.settled_pos, 190)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.settings.isChecked():
            self.show_settings(False)
        elif event.key() == Qt.Key_Escape:
            self.dismiss()
        else:
            super().keyPressEvent(event)


class MiniBubble(QWidget):
    """Non-focusing attention bubble attached above/below Clawd's body."""
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.tail_below = True
        self.tail_x = 165
        self.setWindowTitle('Clawd · Bildirim')
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(STYLE)
        self.setFixedSize(224, 78)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 10, 22)
        self.label = QLabel()
        self.label.setTextFormat(Qt.PlainText)
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        if os.name != "nt":
            open_button = QPushButton('Aç')
            open_button.clicked.connect(controller.open_attention)
            layout.addWidget(open_button)
        dismiss = QPushButton('×')
        dismiss.setObjectName('plain')
        dismiss.setFixedSize(20, 24)
        dismiss.setToolTip('Bildirimi gördüm')
        dismiss.clicked.connect(lambda: controller.attention.acknowledge())
        layout.addWidget(dismiss)

    def present(self, event):
        from .attention import NAMES
        kind = {'permission': 'İzin bekliyor', 'question': 'Sana bir sorusu var', 'notice': 'Yeni bildirim var'}[event['kind']]
        self.label.setText(NAMES[event['provider']] + '\n' + kind)
        self.follow_pet(self.controller.pet.pos())
        self.show()
        self.raise_()

    def follow_pet(self, point):
        center, head, feet, rect = self.controller.pet.bubble_geometry(point)
        self.tail_below = head - self.height() - 2 >= rect.top()+8
        x = max(rect.left()+8, min(center - 165, rect.right()-self.width()-8))
        y = head - self.height() - 2 if self.tail_below else feet + 2
        self.tail_x = max(20, min(center - x, self.width()-20))
        self.layout().setContentsMargins(12, 8 if self.tail_below else 22, 10, 22 if self.tail_below else 8)
        self.move(x, y)
        self.update()

    def paintEvent(self, event):
        top = 0 if self.tail_below else 14
        path = QPainterPath()
        path.addRoundedRect(QRectF(.5, top+.5, self.width()-1, self.height()-15), 12, 12)
        tail = QPainterPath()
        base = self.height()-15 if self.tail_below else 15
        tail.moveTo(self.tail_x-9, base)
        tail.lineTo(self.tail_x, self.height()-1 if self.tail_below else 1)
        tail.lineTo(self.tail_x+9, base)
        tail.closeSubpath()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor('#1c1f31'))
        p.setPen(QPen(QColor('#af796d'), 1))
        p.drawPath(path.united(tail))


class PairingBubble(QWidget):
    """Speech bubble attached above/below Clawd for one-time phone pairing and instant approval."""
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.tail_below = True
        self.tail_x = 185
        self.code = ''
        self.expires = 0.0
        self.id_digest = ''
        self.setWindowTitle('Clawd · Eşleştirme')
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(STYLE)
        self.setFixedSize(256, 126)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 10, 12, 22)
        outer.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.title = QLabel('Telefon eşleştirme kodu')
        self.title.setObjectName('muted')
        top.addWidget(self.title)
        top.addStretch()
        dismiss = QPushButton('×')
        dismiss.setObjectName('plain')
        dismiss.setFixedSize(20, 20)
        dismiss.setToolTip('Kapat')
        dismiss.clicked.connect(self.reject_or_dismiss)
        top.addWidget(dismiss)
        outer.addLayout(top)
        middle = QHBoxLayout()
        middle.setSpacing(8)
        self.code_label = QLabel()
        self.code_label.setTextFormat(Qt.PlainText)
        self.code_label.setStyleSheet("font-size: 19px; font-weight: 700; color: #f7f6fc; letter-spacing: 2px;")
        middle.addWidget(self.code_label, 1)
        copy_btn = QPushButton('Kopyala')
        copy_btn.clicked.connect(self.copy_code)
        middle.addWidget(copy_btn)
        outer.addLayout(middle)
        self.decision_row = QWidget()
        decision = QHBoxLayout(self.decision_row)
        decision.setContentsMargins(0, 0, 0, 0)
        decision.setSpacing(6)
        approve_btn = QPushButton('Onayla')
        approve_btn.setStyleSheet("QPushButton { background: #75dfc0; color: #10242a; border: 1px solid #81eacb; font-weight: 700; padding: 5px 10px; } QPushButton:hover { background: #99f4dc; }")
        approve_btn.clicked.connect(lambda: self.decide(True))
        reject_btn = QPushButton('Reddet')
        reject_btn.setStyleSheet("QPushButton { background: #392b38; color: #ff9b8e; border: 1px solid #644254; font-weight: 600; padding: 5px 10px; } QPushButton:hover { background: #533645; }")
        reject_btn.clicked.connect(lambda: self.decide(False))
        decision.addWidget(approve_btn, 1)
        decision.addWidget(reject_btn, 1)
        outer.addWidget(self.decision_row)

    def present(self, code, expires, id_digest=''):
        self.code = code
        self.expires = expires
        self.id_digest = id_digest
        has_approval = bool(id_digest)
        self.title.setText('Telefon bağlanmak istiyor' if has_approval else 'Telefon eşleştirme kodu')
        self.code_label.setText(f'{code[:4]} {code[4:]}')
        self.decision_row.setVisible(has_approval)
        self.setFixedHeight(126 if has_approval else 96)
        self.controller.pet.animation.set_pairing(has_approval)
        self.controller.export_mobile()
        self.follow_pet(self.controller.pet.pos())
        self.show()
        self.raise_()

    def decide(self, approved):
        if self.id_digest:
            from .mobile import decide_pairing
            decide_pairing(self.controller.store.root, self.id_digest, approved)
        self.dismiss()

    def reject_or_dismiss(self):
        if self.id_digest:
            self.decide(False)
        else:
            self.dismiss()

    def copy_code(self):
        if self.code:
            QApplication.clipboard().setText(self.code)

    def dismiss(self):
        self.code = ''
        self.expires = 0.0
        self.id_digest = ''
        self.controller.pet.animation.set_pairing(False)
        self.controller.export_mobile()
        self.hide()

    def follow_pet(self, point):
        center, head, feet, rect = self.controller.pet.bubble_geometry(point)
        self.tail_below = head - self.height() - 2 >= rect.top() + 8
        x = max(rect.left() + 8, min(center - 185, rect.right() - self.width() - 8))
        y = head - self.height() - 2 if self.tail_below else feet + 2
        self.tail_x = max(20, min(center - x, self.width() - 20))
        self.layout().setContentsMargins(14, 10 if self.tail_below else 24, 12, 22 if self.tail_below else 10)
        self.move(x, y)
        self.update()

    def paintEvent(self, event):
        top = 0 if self.tail_below else 14
        path = QPainterPath()
        path.addRoundedRect(QRectF(.5, top + .5, self.width() - 1, self.height() - 15), 12, 12)
        tail = QPainterPath()
        base = self.height() - 15 if self.tail_below else 15
        tail.moveTo(self.tail_x - 9, base)
        tail.lineTo(self.tail_x, self.height() - 1 if self.tail_below else 1)
        tail.lineTo(self.tail_x + 9, base)
        tail.closeSubpath()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor('#1c1f31'))
        p.setPen(QPen(QColor('#af796d'), 1))
        p.drawPath(path.united(tail))
