"""Zadání kusu skla – výběr tvaru, rozměry stran, živý náhled a výpočet plochy i ceny."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QDialog, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QListWidget, QListWidgetItem, QRadioButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..domain import GlassMaterial, money, num, parse_number
from ..shapes import SHAPES, SHAPE_BY_KEY, ShapeGeom, build, custom
from . import theme
from .widgets import GlassPane, NumberEdit, button, label

CUSTOM, AREA = "custom", "area"


def shape_icon(geom: ShapeGeom | None, size: int = 40) -> QIcon:
    pm = QPixmap(size, size); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    if geom is None or not geom.sides:
        p.setPen(QPen(QColor(theme.MUTED), 1.4, Qt.DashLine))
        p.drawRect(QRectF(6, 9, size - 12, size - 18))
        f = QFont(p.font()); f.setPointSizeF(theme.pt(7)); p.setFont(f)
        p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, "m²")
    else:
        x0, y0, bw, bh = geom.bbox
        k = (size - 10) / max(bw, bh)
        ox, oy = (size - bw * k) / 2, (size - bh * k) / 2
        path = QPainterPath()
        pts = geom.outline
        path.moveTo(ox + (pts[0][0] - x0) * k, oy + (pts[0][1] - y0) * k)
        for x, y in pts[1:]:
            path.lineTo(ox + (x - x0) * k, oy + (y - y0) * k)
        path.closeSubpath()
        p.fillPath(path, QColor(theme.GLASS))
        p.setPen(QPen(QColor(theme.EDGE), 2)); p.drawPath(path)
    p.end()
    return QIcon(pm)


# ---------------------------------------------------------------------------
class ShapeCanvas(QWidget):
    """Mřížka pro kreslení vlastního tvaru: klik přidá bod, tažením se bod posune (krok 1 cm)."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.points: list[tuple[float, float]] = []
        self._drag: int | None = None
        self.setMinimumSize(theme.px(360), theme.px(300))
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)

    def extent(self) -> float:
        m = max([max(x, y) for x, y in self.points], default=0)
        return max(100.0, math.ceil((m + 30) / 50) * 50)

    def _frame(self):
        e = self.extent()
        side = min(self.width(), self.height()) - 36
        k = side / e
        ox, oy = (self.width() - side) / 2 + 8, (self.height() - side) / 2 + 4
        return e, k, ox, oy

    def _to_screen(self, pt):
        _, k, ox, oy = self._frame()
        return QPointF(ox + pt[0] * k, oy + pt[1] * k)

    def _to_cm(self, pos):
        e, k, ox, oy = self._frame()
        x = round(max(0, min(e, (pos.x() - ox) / k)))
        y = round(max(0, min(e, (pos.y() - oy) / k)))
        return float(x), float(y)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        e, k, ox, oy = self._frame()
        p.fillRect(QRectF(ox, oy, e * k, e * k), QColor(theme.SURFACE))
        step = 10
        for i in range(0, int(e) + 1, step):
            major = i % 50 == 0
            p.setPen(QPen(QColor(theme.RULE if major else theme.GRID), 1))
            p.drawLine(QPointF(ox + i * k, oy), QPointF(ox + i * k, oy + e * k))
            p.drawLine(QPointF(ox, oy + i * k), QPointF(ox + e * k, oy + i * k))
            if major:
                p.setPen(QColor(theme.MUTED))
                f = QFont(p.font()); f.setPointSizeF(theme.pt(7.5)); p.setFont(f)
                p.drawText(QRectF(ox + i * k - 15, oy + e * k + 2, 30, 14), Qt.AlignCenter, str(i))
                if i:
                    p.drawText(QRectF(ox - 30, oy + i * k - 7, 26, 14), Qt.AlignRight | Qt.AlignVCenter, str(i))
        if self.points:
            scr = [self._to_screen(pt) for pt in self.points]
            path = QPainterPath(scr[0])
            for q in scr[1:]:
                path.lineTo(q)
            if len(scr) >= 3:
                closed = QPainterPath(path); closed.closeSubpath()
                p.fillPath(closed, QColor(theme.GLASS))
                p.setPen(QPen(QColor(theme.EDGE), 1.5, Qt.DashLine))
                p.drawLine(scr[-1], scr[0])
            p.setPen(QPen(QColor(theme.EDGE), 2.5)); p.drawPath(path)
            # popisky stran (A, B, …) s délkou
            if len(self.points) >= 2:
                f = QFont(p.font()); f.setPointSizeF(theme.pt(8)); p.setFont(f)
                n = len(self.points)
                cx = sum(q.x() for q in scr) / n; cy = sum(q.y() for q in scr) / n
                count = n if n >= 3 else 1
                for i in range(count):
                    a, b = scr[i], scr[(i + 1) % n]
                    mx, my = (a.x() + b.x()) / 2, (a.y() + b.y()) / 2
                    dx, dy = mx - cx, my - cy
                    d = (dx * dx + dy * dy) ** 0.5 or 1
                    length = math.dist(self.points[i], self.points[(i + 1) % n])
                    p.setPen(QColor(theme.EDGE_DARK))
                    p.drawText(QRectF(mx + dx / d * 16 - 40, my + dy / d * 16 - 8, 80, 16), Qt.AlignCenter,
                               f"{'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[i % 26]} {num(length, 1)}")
            f = QFont(p.font()); f.setPointSizeF(theme.pt(8)); f.setBold(True); p.setFont(f)
            for i, q in enumerate(scr):
                p.setBrush(QColor(theme.EDGE)); p.setPen(Qt.NoPen)
                p.drawEllipse(q, 5, 5)
                p.setPen(QColor(theme.INK))
                p.drawText(QRectF(q.x() + 6, q.y() - 18, 24, 14), Qt.AlignLeft, str(i + 1))
        else:
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(ox, oy, e * k, e * k), Qt.AlignCenter | Qt.TextWordWrap,
                       "Klikáním do mřížky přidávejte rohy skla\n(po směru hodinových ručiček)")
        p.end()

    def _hit(self, pos) -> int | None:
        for i, pt in enumerate(self.points):
            q = self._to_screen(pt)
            if (q.x() - pos.x()) ** 2 + (q.y() - pos.y()) ** 2 < 81:
                return i
        return None

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        hit = self._hit(e.position())
        if hit is not None:
            self._drag = hit
        else:
            self.points.append(self._to_cm(e.position()))
            self._drag = len(self.points) - 1
            self.changed.emit()
        self.update()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            pt = self._to_cm(e.position())
            if pt != self.points[self._drag]:
                self.points[self._drag] = pt
                self.changed.emit(); self.update()
        else:
            self.setCursor(Qt.SizeAllCursor if self._hit(e.position()) is not None else Qt.CrossCursor)

    def mouseReleaseEvent(self, _):
        self._drag = None


# ---------------------------------------------------------------------------
class ShapeAdderDialog(QDialog):
    """Přidání skla: tvar → rozměry → výpočet. Výsledek čte hlavní okno z atributů result_*."""

    def __init__(self, material: GlassMaterial, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Přidání materiálu")
        self.resize(theme.size(1080, 620))
        self.material = material
        self.result_size = 0.0
        self.result_geom: ShapeGeom | None = None
        self.result_billing = "bbox"
        self.result_irregular = False
        self.geom: ShapeGeom | None = None
        self.edits: dict[str, NumberEdit] = {}

        root = QVBoxLayout(self); root.setContentsMargins(20, 18, 20, 18); root.setSpacing(12)
        head = QHBoxLayout()
        head.addWidget(label(material.material.strip(), "h1"))
        head.addSpacing(10)
        head.addWidget(label(f"{num(material.thickness)} mm · sklo {money(material.material_price_m2)}/m² · "
                             f"nepravidelný tvar {money(material.irregular_shape_price_m2)}/m²", "muted"))
        head.addStretch()
        root.addLayout(head)

        body = QHBoxLayout(); body.setSpacing(18)
        # 1) seznam tvarů
        self.shape_list = QListWidget()
        self.shape_list.setIconSize(QSize(40, 40))
        self.shape_list.setFixedWidth(theme.px(210))
        self.shape_list.setSpacing(2)
        for sd in SHAPES:
            it = QListWidgetItem(shape_icon(build(sd.key, {k: v for k, _, v in sd.params})), sd.name)
            it.setData(Qt.UserRole, sd.key); self.shape_list.addItem(it)
        it = QListWidgetItem(shape_icon(custom([(0, 30), (20, 0), (60, 10), (70, 50), (25, 60)])), "Vlastní tvar")
        it.setData(Qt.UserRole, CUSTOM); self.shape_list.addItem(it)
        it = QListWidgetItem(shape_icon(None), "Jen plocha (m²)")
        it.setData(Qt.UserRole, AREA); self.shape_list.addItem(it)
        body.addWidget(self.shape_list)

        # 2) rozměry + výsledky
        mid = QVBoxLayout(); mid.setSpacing(10)
        self.form_host = QWidget(); self.form = QGridLayout(self.form_host)
        self.form.setContentsMargins(0, 0, 0, 0); self.form.setHorizontalSpacing(8); self.form.setVerticalSpacing(8)
        mid.addWidget(self.form_host)
        self.hint = label("", "muted"); self.hint.setWordWrap(True)
        mid.addWidget(self.hint)
        sep = QFrame(); sep.setProperty("role", "sep"); mid.addWidget(sep)
        self.result = label(""); self.result.setWordWrap(True); self.result.setTextFormat(Qt.RichText)
        mid.addWidget(self.result)
        self.billing_box = QWidget(); bl = QVBoxLayout(self.billing_box); bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(label("Účtovat plochu podle", "muted"))
        self.r_bbox = QRadioButton(); self.r_real = QRadioButton()
        self.bill_group = QButtonGroup(self); self.bill_group.addButton(self.r_bbox); self.bill_group.addButton(self.r_real)
        self.r_bbox.setChecked(True)
        bl.addWidget(self.r_bbox); bl.addWidget(self.r_real)
        mid.addWidget(self.billing_box)
        self.irregular = QCheckBox(f"Připočítat nepravidelný tvar ({money(material.irregular_shape_price_m2)}/m²)")
        mid.addWidget(self.irregular)
        self.price = label("", "h2")
        mid.addWidget(self.price)
        mid.addStretch()
        body.addLayout(mid, 4)

        # 3) náhled / kreslení
        self.preview = GlassPane(1, 1, interactive=False)
        self.preview.setMinimumSize(theme.px(380), theme.px(330)); self.preview.setMaximumSize(16777215, 16777215)
        self.preview.show_labels = True; self.preview.show_lengths = True
        self.canvas = ShapeCanvas()
        self.canvas.changed.connect(self._canvas_changed)
        right = QVBoxLayout(); right.addWidget(self.preview, 1); right.addWidget(self.canvas, 1)
        body.addLayout(right, 5)
        root.addLayout(body, 1)

        btns = QHBoxLayout(); btns.addStretch()
        cancel = button("Zrušit"); self.ok = button("Přidat do zakázky", "primary")
        btns.addWidget(cancel); btns.addWidget(self.ok)
        root.addLayout(btns)
        cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self._accept)
        self.r_bbox.toggled.connect(self._update)
        self.irregular.toggled.connect(self._update)
        self.shape_list.currentRowChanged.connect(self._shape_changed)
        self.shape_list.setCurrentRow(0)

    # -- formulář ------------------------------------------------------------
    @property
    def key(self) -> str:
        it = self.shape_list.currentItem()
        return it.data(Qt.UserRole) if it else "rect"

    def _clear_form(self):
        while self.form.count():
            w = self.form.takeAt(0).widget()
            if w is not None:
                w.setParent(None); w.deleteLater()
        self.edits = {}

    def _shape_changed(self, _row):
        self._clear_form()
        key = self.key
        is_custom = key == CUSTOM
        self.canvas.setVisible(is_custom); self.preview.setVisible(not is_custom)
        if key == AREA:
            e = NumberEdit("0"); e.setFixedWidth(theme.px(110)); self.edits["area"] = e
            self.form.addWidget(label("Plocha", "price"), 0, 0); self.form.addWidget(e, 0, 1)
            self.form.addWidget(label("m²", "muted"), 0, 2)
            e.valueChanged.connect(lambda _: self._update())
            self.hint.setText("Sklo bez rozměrů stran – nepůjde u něj volit opracování hran po stranách.")
            self.irregular.setChecked(False)
        elif is_custom:
            self.table = QTableWidget(0, 3)
            self.table.setHorizontalHeaderLabels(["Bod", "X (cm)", "Y (cm)"])
            self.table.verticalHeader().hide()
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            self.table.setSelectionMode(QAbstractItemView.SingleSelection)
            self.table.setMinimumHeight(theme.px(170))
            self.table.itemChanged.connect(self._table_changed)
            self.form.addWidget(self.table, 0, 0, 1, 3)
            undo = button("Odebrat poslední bod"); clear = button("Vymazat", "danger")
            undo.clicked.connect(lambda: (self.canvas.points.pop() if self.canvas.points else None,
                                          self._canvas_changed(), self.canvas.update()))
            clear.clicked.connect(lambda: (self.canvas.points.clear(), self._canvas_changed(), self.canvas.update()))
            row = QHBoxLayout(); row.addWidget(undo); row.addWidget(clear); row.addStretch()
            holder = QWidget(); holder.setLayout(row)
            self.form.addWidget(holder, 1, 0, 1, 3)
            self.hint.setText("Klikáním do mřížky vpravo přidejte rohy skla, tažením je posunete. "
                              "Přesné souřadnice doladíte v tabulce.")
            self._fill_table()
            self.irregular.setChecked(True)
        else:
            sd = SHAPE_BY_KEY[key]
            for row, (k, text, default) in enumerate(sd.params):
                e = NumberEdit("0"); e.setFixedWidth(theme.px(110)); e.set_value(default)
                self.edits[k] = e
                self.form.addWidget(label(text, "price"), row, 0)
                self.form.addWidget(e, row, 1)
                self.form.addWidget(label("cm", "muted"), row, 2)
                e.valueChanged.connect(lambda _: self._update())
            self.form.setColumnStretch(3, 1)
            self.hint.setText(sd.hint)
            self.irregular.setChecked(key != "rect")
            if self.edits:
                first = next(iter(self.edits.values())); first.setFocus(); first.selectAll()
        self._update()

    def _fill_table(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.canvas.points))
        for i, (x, y) in enumerate(self.canvas.points):
            n = QTableWidgetItem(str(i + 1)); n.setFlags(Qt.ItemIsEnabled)
            self.table.setItem(i, 0, n)
            self.table.setItem(i, 1, QTableWidgetItem(num(x, 1)))
            self.table.setItem(i, 2, QTableWidgetItem(num(y, 1)))
        self.table.blockSignals(False)

    def _canvas_changed(self):
        if self.key == CUSTOM:
            self._fill_table()
        self._update()

    def _table_changed(self, item: QTableWidgetItem):
        r, c = item.row(), item.column()
        v = parse_number(item.text())
        if v is None or v < 0 or r >= len(self.canvas.points):
            self._fill_table(); return
        x, y = self.canvas.points[r]
        self.canvas.points[r] = (v, y) if c == 1 else (x, v)
        self.canvas.update(); self._update()

    # -- výpočet -------------------------------------------------------------
    def _params(self) -> dict[str, float]:
        return {k: (e.value() or 0.0) for k, e in self.edits.items()}

    def _update(self):
        key, m = self.key, self.material
        self.geom = None
        area_only = key == AREA
        if area_only:
            size = self._params().get("area", 0.0)
            self.preview.set_geom(None)
            self.billing_box.hide(); self.irregular.setEnabled(False)
            self.result.setText(f"Plocha <b>{num(size, 4)} m²</b>" if size else "")
            billed = size
        else:
            g = custom(self.canvas.points) if key == CUSTOM else build(key, self._params())
            self.geom = g
            self.preview.set_geom(g if g.sides else None, set(), True)
            self.irregular.setEnabled(True)
            if not g.valid:
                self.result.setText(f"<span style='color:{theme.DANGER}'>{g.error or 'Doplňte rozměry.'}</span>")
                self.billing_box.hide(); self.price.setText(""); self.ok.setEnabled(False)
                return
            _, _, bw, bh = g.bbox
            real, box = g.area / 10000, bw * bh / 10000
            is_rect = g.name == "Obdélník"
            sides = ", ".join(f"{s.label} {num(s.length, 1)}" for s in g.sides)
            lines = [f"Plocha <b>{num(real, 4)} m²</b>"]
            if not is_rect:
                lines.append(f"Opsaný obdélník (z čeho se řeže) <b>{num(bw, 1)} × {num(bh, 1)} cm</b> = "
                             f"<b>{num(box, 4)} m²</b>")
            lines.append(f"Obvod <b>{num(g.perimeter, 1)} cm</b>")
            lines.append(f"<span style='color:{theme.MUTED}'>Strany (cm): {sides}</span>")
            self.result.setText("<br>".join(lines))
            self.billing_box.setVisible(not is_rect)
            self.r_bbox.setText(f"opsaného obdélníku – {num(box, 4)} m²")
            self.r_real.setText(f"skutečné plochy – {num(real, 4)} m²")
            billed = real if is_rect or self.r_real.isChecked() else box
        self._billed = billed
        if billed > 0:
            mat = billed * m.material_price_m2
            parts = [f"Sklo {money(mat)}"]
            total = mat
            if self.irregular.isChecked() and self.irregular.isEnabled():
                irr = billed * m.irregular_shape_price_m2
                parts.append(f"nepravidelný tvar {money(irr)}")
                total += irr
            self.price.setText(f"Orientačně {money(total)}")
            self.price.setToolTip(" + ".join(parts) + " (bez dalších úkonů a DPH)")
        else:
            self.price.setText("")
        self.ok.setEnabled(billed > 0)

    def _accept(self):
        if getattr(self, "_billed", 0) <= 0:
            return
        self.result_size = self._billed
        self.result_geom = self.geom if self.key != AREA else None
        self.result_billing = "real" if self.r_real.isChecked() else "bbox"
        self.result_irregular = self.irregular.isChecked() and self.irregular.isEnabled()
        self.accept()
