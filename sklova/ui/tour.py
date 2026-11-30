"""Krátký průvodce aplikací – postupně zvýrazní části okna a vysvětlí je.

Spustí se sám při prvním spuštění, znovu ho lze otevřít tlačítkem „Nápověda“.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEvent, QRect, QRectF, QSettings, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import theme
from .widgets import button, label


@dataclass
class Step:
    title: str
    text: str
    target: Callable[[], QWidget]


def _settings() -> QSettings:
    return QSettings("SKLOVA", "KalkulaceSkla")


def tour_done() -> bool:
    return _settings().value("tour_done", "false") == "true"


def mark_done() -> None:
    _settings().setValue("tour_done", "true")


class TourOverlay(QWidget):
    """Ztmaví okno, vyřízne „okénko“ kolem cílového prvku a vedle zobrazí vysvětlivku."""

    PAD = 8

    def __init__(self, host: QWidget, steps: list[Step]):
        super().__init__(host)
        self.host, self.steps, self.i = host, steps, 0
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.card = QFrame(self)
        self.card.setObjectName("TourCard")
        self.card.setFixedWidth(theme.px(360))
        v = QVBoxLayout(self.card); v.setContentsMargins(18, 16, 18, 14); v.setSpacing(8)
        self.counter = label("", "muted")
        self.title = label("", "h2")
        self.text = QLabel(); self.text.setWordWrap(True); self.text.setTextFormat(Qt.RichText)
        v.addWidget(self.counter); v.addWidget(self.title); v.addWidget(self.text)
        row = QHBoxLayout(); row.setSpacing(6)
        self.skip = button("Přeskočit", "ghost")
        self.back = button("Zpět")
        self.next = button("Další", "primary")
        row.addWidget(self.skip); row.addStretch(); row.addWidget(self.back); row.addWidget(self.next)
        v.addSpacing(4); v.addLayout(row)
        self.skip.clicked.connect(self.finish)
        self.back.clicked.connect(lambda: self.go(self.i - 1))
        self.next.clicked.connect(lambda: self.go(self.i + 1) if self.i < len(self.steps) - 1 else self.finish())
        host.installEventFilter(self)
        self._style_card()

    def _style_card(self) -> None:
        self.card.setStyleSheet(
            f"QFrame#TourCard {{ background: {theme.SURFACE}; border: 1px solid {theme.EDGE};"
            f" border-radius: 8px; }}")

    # -- ovládání ------------------------------------------------------------
    def start(self) -> None:
        self.setGeometry(self.host.rect())
        self.show(); self.raise_(); self.setFocus()
        self.go(0)

    def go(self, i: int) -> None:
        self.i = max(0, min(i, len(self.steps) - 1))
        s = self.steps[self.i]
        self.counter.setText(f"Krok {self.i + 1} z {len(self.steps)}")
        self.title.setText(s.title)
        self.text.setText(s.text)
        self.back.setEnabled(self.i > 0)
        self.next.setText("Hotovo" if self.i == len(self.steps) - 1 else "Další")
        self._style_card()
        self._place()
        self.next.setFocus()

    def finish(self) -> None:
        mark_done()
        self.host.removeEventFilter(self)
        self.hide()
        self.deleteLater()

    # -- rozložení -----------------------------------------------------------
    def _target_rect(self) -> QRect:
        w = self.steps[self.i].target()
        if w is None or not w.isVisible():
            return QRect()
        top_left = w.mapTo(self.host, w.rect().topLeft())
        return QRect(top_left, w.size()).adjusted(-self.PAD, -self.PAD, self.PAD, self.PAD)

    def _place(self) -> None:
        self.card.adjustSize()
        r, cw, ch = self._target_rect(), self.card.width(), self.card.height()
        W, H, m = self.width(), self.height(), 14
        if r.isNull():
            x, y = (W - cw) // 2, (H - ch) // 2
        elif r.right() + m + cw < W:                 # vpravo od cíle
            x, y = r.right() + m, r.top()
        elif r.left() - m - cw > 0:                  # vlevo od cíle
            x, y = r.left() - m - cw, r.top()
        elif r.bottom() + m + ch < H:                # pod cílem
            x, y = r.left(), r.bottom() + m
        else:                                        # nad cílem
            x, y = r.left(), r.top() - m - ch
        x = max(m, min(x, W - cw - m)); y = max(m, min(y, H - ch - m))
        self.card.move(x, y)
        self.update()

    def eventFilter(self, obj, ev):
        if obj is self.host and ev.type() == QEvent.Resize:
            self.setGeometry(self.host.rect())
            self._place()
        return False

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.finish()
        elif e.key() in (Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter):
            self.next.click()
        elif e.key() == Qt.Key_Left and self.i > 0:
            self.go(self.i - 1)

    def mousePressEvent(self, e):
        e.accept()  # kliknutí mimo kartu nic nedělá (okno pod průvodcem je zamčené)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath(); path.addRect(QRectF(self.rect()))
        r = self._target_rect()
        if not r.isNull():
            hole = QPainterPath(); hole.addRoundedRect(QRectF(r), 8, 8)
            path = path.subtracted(hole)
        p.fillPath(path, QColor(0, 0, 0, 165))
        if not r.isNull():
            p.setPen(QPen(QColor(theme.EDGE), 2.5)); p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(r), 8, 8)
        p.end()
