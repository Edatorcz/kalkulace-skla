"""Kalkulačka kruhu / elipsy – plocha a obvod pro kruhová skla."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QFont
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ..domain import CircleCalc, num
from . import theme
from .widgets import NumberEdit, button, label


class CircleDrawing(QWidget):
    def __init__(self, calc: CircleCalc):
        super().__init__()
        self.calc = calc
        self.setMinimumSize(theme.px(300), theme.px(260))

    def paintEvent(self, _):
        c = self.calc
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        d1, d2, s = c.diameter or 100, c.diameter2 or c.diameter or 100, c.space
        ow, oh = d1 + 2 * s, d2 + 2 * s
        avail = QRectF(self.rect()).adjusted(24, 24, -24, -24)
        k = min(avail.width() / ow, avail.height() / oh)
        outer = QRectF(0, 0, ow * k, oh * k); outer.moveCenter(avail.center())
        inner = QRectF(0, 0, d1 * k, d2 * k); inner.moveCenter(avail.center())
        # obdélník k nařezání (s přídavkem) – červený rámeček jako v originále
        p.setPen(QPen(QColor(theme.DANGER), 1.5, Qt.DashLine)); p.setBrush(QColor(theme.DANGER_TINT))
        p.drawRect(outer)
        p.setPen(QPen(QColor(theme.RULE), 1)); p.setBrush(QColor(theme.SURFACE))
        p.drawEllipse(outer)
        p.setPen(QPen(QColor(theme.EDGE), 2.5)); p.setBrush(QColor(theme.GLASS))
        p.drawEllipse(inner)
        p.setPen(QColor(theme.MUTED))
        f = QFont(p.font()); f.setPointSizeF(theme.pt(9)); p.setFont(f)
        p.drawText(QRectF(outer.left(), outer.top() - 20, outer.width(), 18), Qt.AlignCenter,
                   f"{num(ow)} cm")
        p.drawText(inner, Qt.AlignCenter, f"⌀ {num(d1)} × {num(d2)} cm")
        p.end()


class CircleDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Kruh / elipsa")
        self.resize(theme.size(720, 400))
        self.calc = CircleCalc()
        root = QVBoxLayout(self); root.setContentsMargins(20, 18, 20, 18); root.setSpacing(12)
        root.addWidget(label("Kruh a elipsa", "h1"))
        body = QHBoxLayout(); body.setSpacing(20)
        grid = QGridLayout(); grid.setVerticalSpacing(8); grid.setHorizontalSpacing(10)
        self.d1, self.d2, self.sp = NumberEdit("0"), NumberEdit("0"), NumberEdit("2")
        self.sp.set_value(2)
        for e in (self.d1, self.d2, self.sp):
            e.setFixedWidth(theme.px(100))
        rows = [("Průměr vodorovně", self.d1, "cm"), ("Průměr svisle", self.d2, "cm  (u kruhu stejný)"),
                ("Přídavek na řez", self.sp, "cm z každé strany")]
        for i, (t, e, u) in enumerate(rows):
            grid.addWidget(label(t), i, 0); grid.addWidget(e, i, 1); grid.addWidget(label(u, "muted"), i, 2)
        grid.setRowMinimumHeight(3, 10)
        self.out = {}
        for i, (key, t) in enumerate([("inside", "Plocha skla (zelená)"), ("outside", "Plocha s přídavkem"),
                                      ("square", "Obdélník k nařezání (červený)"), ("circ", "Obvod skla")], start=4):
            v = label("—", "price"); v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.out[key] = v
            grid.addWidget(label(t, "muted"), i, 0); grid.addWidget(v, i, 1)
        grid.setRowStretch(9, 1)
        body.addLayout(grid)
        self.drawing = CircleDrawing(self.calc)
        body.addWidget(self.drawing, 1)
        root.addLayout(body)
        close = button("Zavřít"); close.clicked.connect(self.accept)
        root.addWidget(close, alignment=Qt.AlignRight)

        self.d1.valueChanged.connect(self._d1)
        self.d2.valueChanged.connect(lambda v: self._set(diameter2=v or 0))
        self.sp.valueChanged.connect(lambda v: self._set(space=v or 0))
        self._set()
        self.d1.setFocus()

    def _d1(self, v) -> None:
        self.d2.set_value(v)  # druhý průměr se kopíruje (kruh), lze přepsat na elipsu
        self._set(diameter=v or 0, diameter2=v or 0)

    def _set(self, **kw) -> None:
        for k, v in kw.items():
            setattr(self.calc, k, v)
        c = self.calc
        ok = c.diameter > 0 and c.diameter2 > 0
        self.out["inside"].setText(f"{num(c.inside_area)} m²" if ok else "—")
        self.out["outside"].setText(f"{num(c.outside_area)} m²" if ok else "—")
        self.out["square"].setText(f"{num(c.square_area)} m²" if ok else "—")
        self.out["circ"].setText(f"{num(c.circumference)} cm" if ok else "—")
        self.drawing.update()
