"""Sdílené prvky rozhraní."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal, QPointF, QSortFilterProxyModel, QAbstractTableModel, QModelIndex
from PySide6.QtGui import QColor, QPainter, QPen, QFont, QPainterPath, QIcon, QIntValidator, QPixmap
from PySide6.QtWidgets import (QLabel, QLineEdit, QPushButton, QWidget, QHBoxLayout, QSizePolicy,
                               QTableView, QHeaderView, QAbstractItemView, QMenu)

from ..colors import ITEM_COLORS
from ..domain import GlassMaterial, num, parse_number
from ..shapes import ShapeGeom, polygon
from . import theme


def swatch_icon(key: str | None, size: int = 16) -> QIcon:
    """Malý čtvereček barvy (prázdný čárkovaný = bez barvy)."""
    pm = QPixmap(size, size); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(2, 2, size - 4, size - 4)
    if key in ITEM_COLORS:
        _, strong, light, _dark = ITEM_COLORS[key]
        p.setBrush(QColor(light)); p.setPen(QPen(QColor(strong), 2))
    else:
        p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(theme.MUTED), 1.2, Qt.DashLine))
    p.drawRoundedRect(r, 3, 3)
    p.end()
    return QIcon(pm)


def color_tint(key: str | None) -> str | None:
    """Podklad řádku/karty pro barvu podle světlého/tmavého režimu."""
    if key not in ITEM_COLORS:
        return None
    _, _strong, light, dark = ITEM_COLORS[key]
    return dark if theme.MODE == "dark" else light


def color_menu(parent, current: str | None, on_pick) -> QMenu:
    """Nabídka barev: Bez barvy + paleta. on_pick(klíč nebo None)."""
    menu = QMenu(parent)
    none = menu.addAction(swatch_icon(None), "Bez barvy")
    none.triggered.connect(lambda: on_pick(None))
    menu.addSeparator()
    for key, (name, *_rest) in ITEM_COLORS.items():
        act = menu.addAction(swatch_icon(key), name)
        act.setCheckable(True); act.setChecked(current == key)
        act.triggered.connect(lambda _=False, k=key: on_pick(k))
    return menu


def color_of(obj) -> str | None:
    """Barva položky ceníku (u úkonu v zakázce barva úkonu z ceníku)."""
    c = getattr(obj, "color", None)
    if c is None and hasattr(obj, "operation") and not isinstance(getattr(obj, "operation"), str):
        c = getattr(obj.operation, "color", None)
    return c


def button(text: str, kind: str | None = None, tip: str | None = None) -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if kind:
        b.setProperty("kind", kind)
    if tip:
        b.setToolTip(tip)
    return b


def label(text: str = "", role: str | None = None) -> QLabel:
    l = QLabel(text)
    if role:
        l.setProperty("role", role)
    return l


class NumberEdit(QLineEdit):
    """Pole pro číslo – bere čárku i tečku, neplatný vstup jen zvýrazní (bez vyskakovacích oken)."""
    valueChanged = Signal(object)  # float | None

    def __init__(self, placeholder: str = "", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.textChanged.connect(self._on_text)

    def _on_text(self, text: str) -> None:
        v = parse_number(text)
        bad = bool(text.strip()) and v is None
        self.setStyleSheet(f"border-color: {theme.DANGER};" if bad else "")
        self.setToolTip("Zadejte celé nebo desetinné číslo" if bad else "")
        self.valueChanged.emit(v)

    def value(self) -> float | None:
        return parse_number(self.text())

    def set_value(self, v: float | None) -> None:
        self.blockSignals(True)
        self.setText("" if v is None or v == 0 else num(v, 4))
        self.blockSignals(False)


class Stepper(QWidget):
    """[−] hodnota [+] – číslo jde i přímo napsat (potvrdí se Enterem nebo odchodem z pole)."""
    changed = Signal(int)

    def __init__(self, value: int = 1, minimum: int = 1, suffix: str = " ks", parent=None):
        super().__init__(parent)
        self._v, self._min, self._suffix = value, minimum, suffix
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(4)
        self.minus = button("−", "step", "Ubrat")
        self.plus = button("+", "step", "Přidat")
        self.edit = QLineEdit(); self.edit.setAlignment(Qt.AlignCenter)
        self.edit.setFixedWidth(theme.px(52))
        self.edit.setValidator(QIntValidator(minimum, 99999, self.edit))
        self.edit.setToolTip("Počet kusů – napište číslo a potvrďte Enterem")
        self.edit.setProperty("role", "price")
        self.unit = label(suffix.strip(), "muted")
        lay.addWidget(self.minus); lay.addWidget(self.edit); lay.addWidget(self.unit); lay.addWidget(self.plus)
        self.minus.clicked.connect(lambda: self._set(self._v - 1))
        self.plus.clicked.connect(lambda: self._set(self._v + 1))
        self.edit.editingFinished.connect(self._typed)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)   # [−] 12 ks [+] drží pohromadě
        self._render()

    def value(self) -> int:
        return self._v

    def _typed(self) -> None:
        t = self.edit.text().strip()
        if not t.isdigit():
            self._render(); return
        self._set(int(t))

    def _set(self, v: int) -> None:
        v = max(self._min, v)
        if v != self._v:
            self._v = v
            self._render()
            self.changed.emit(v)
        else:
            self._render()

    def _render(self) -> None:
        self.edit.setText(str(self._v))
        self.minus.setEnabled(self._v > self._min)


class GlassPane(QWidget):
    """Kresba tabule skla libovolného tvaru. Hrany s opracováním svítí barvou hrany skla.

    U obdélníku: strana A = horní, B = pravá, C = dolní, D = levá. V interaktivním režimu
    lze na hranu kliknout (signál sideClicked s popiskem strany).
    """
    sideClicked = Signal(str)

    def __init__(self, width_m: float = 1, height_m: float = 1, interactive: bool = False, parent=None):
        super().__init__(parent)
        self.geom: ShapeGeom | None = None
        self.lit: set[str] = set()
        self.interactive = interactive
        self.show_labels = interactive
        self.show_lengths = False
        self.has_sides = True
        self._hover: str | None = None
        self.set_state(width_m, height_m, set())
        self.setMouseTracking(interactive)
        if interactive:
            self.setCursor(Qt.PointingHandCursor)
            self.setMinimumSize(theme.px(320), theme.px(240))
        else:
            self.setFixedSize(theme.px(64), theme.px(52))

    # -- data -------------------------------------------------------------------
    def set_state(self, width_m: float, height_m: float, lit: set[str], has_sides: bool = True) -> None:
        w, h = (width_m or 1) * 100, (height_m or 1) * 100
        self.set_geom(polygon("Obdélník", [(0, 0), (w, 0), (w, h), (0, h)]), lit, has_sides)

    def set_geom(self, geom: ShapeGeom | None, lit: set[str] | None = None, has_sides: bool = True) -> None:
        if geom is None or not geom.sides:   # sklo zadané jen plochou → čárkovaný rámeček s „m²“
            geom, has_sides = polygon("", [(0, 0), (140, 0), (140, 100), (0, 100)]), False
        self.geom = geom
        self.lit = lit or set()
        self.has_sides = has_sides and self.geom is not None
        self.update()

    # -- geometrie na obrazovce -----------------------------------------------
    def _transform(self):
        pad = (40 if self.show_lengths else 30) if self.show_labels else 6
        avail = QRectF(self.rect()).adjusted(pad, pad, -pad, -pad)
        if self.geom is None:
            return avail, (lambda pt: QPointF(*pt))
        x0, y0, bw, bh = self.geom.bbox
        bw, bh = max(bw, 1e-6), max(bh, 1e-6)
        ratio = max(0.2, min(5.0, bw / bh))
        w, h = avail.width(), avail.width() / ratio
        if h > avail.height():
            h = avail.height(); w = h * ratio
        box = QRectF(avail.center().x() - w / 2, avail.center().y() - h / 2, w, h)
        sx, sy = w / bw, h / bh
        return box, (lambda pt: QPointF(box.left() + (pt[0] - x0) * sx, box.top() + (pt[1] - y0) * sy))

    def _paths(self):
        box, tf = self._transform()
        sides = []
        if self.geom is not None:
            for side in self.geom.sides:
                sides.append((side, [tf(pt) for pt in side.points]))
        outline = QPainterPath()
        if sides:
            pts = [q for _, poly in sides for q in poly[:-1]]
            outline.moveTo(pts[0])
            for q in pts[1:]:
                outline.lineTo(q)
            outline.closeSubpath()
        return box, outline, sides

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box, outline, sides = self._paths()
        if not sides:
            p.end(); return
        p.fillPath(outline, QColor(theme.GLASS))
        if self.has_sides:
            p.save(); p.setClipPath(outline)
            sheen = QPainterPath()
            sheen.moveTo(box.left() + box.width() * 0.55, box.top())
            sheen.lineTo(box.left() + box.width() * 0.72, box.top())
            sheen.lineTo(box.left() + box.width() * 0.32, box.bottom())
            sheen.lineTo(box.left() + box.width() * 0.15, box.bottom())
            p.fillPath(sheen, QColor(theme.SHEEN))
            p.restore()
        else:
            p.setPen(QPen(QColor(theme.MUTED)))
            f = QFont(p.font()); f.setPointSizeF(theme.pt(7.5)); p.setFont(f)
            p.drawText(box, Qt.AlignCenter, "m²")
        for side, poly in sides:
            lit = side.label in self.lit
            hov = self.interactive and side.label == self._hover
            color = QColor(theme.EDGE if lit else (theme.EDGE_DARK if hov else theme.RULE))
            width = (6 if self.interactive or self.show_labels else 3.5) if lit else (3 if hov else 1.4)
            pen = QPen(color, 1.2, Qt.DashLine) if not self.has_sides else \
                QPen(color, width, Qt.SolidLine, Qt.FlatCap if len(poly) == 2 else Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            path = QPainterPath(poly[0])
            for q in poly[1:]:
                path.lineTo(q)
            p.drawPath(path)
        if self.show_labels and self.has_sides:
            c = outline.boundingRect().center()
            f = QFont(p.font()); f.setPointSizeF(theme.pt(9.5)); f.setBold(True); p.setFont(f)
            for side, poly in sides:
                mid = _polyline_mid(poly)
                d = mid - c
                n = (d.x() ** 2 + d.y() ** 2) ** 0.5 or 1
                off = QPointF(d.x() / n * 22, d.y() / n * 22)
                text = side.label
                if self.show_lengths:
                    text = f"{side.label}  {num(side.length, 1)}"
                p.setPen(QColor(theme.EDGE_DARK if side.label in self.lit else theme.MUTED))
                # popisek odsunout od hrany podle skutečné šířky textu (u svislých stran víc)
                fm = p.fontMetrics()
                tw, th = fm.horizontalAdvance(text) + 8, fm.height() + 2
                ux, uy = d.x() / n, d.y() / n
                cx = mid.x() + ux * (theme.px(10) + tw / 2 * abs(ux))
                cy = mid.y() + uy * (theme.px(10) + th / 2 * abs(uy))
                x = max(0, min(cx - tw / 2, self.width() - tw)); y = max(0, min(cy - th / 2, self.height() - th))
                p.drawText(QRectF(x, y, tw, th), Qt.AlignCenter, text)
        p.end()

    def _side_at(self, pos) -> str | None:
        _, _, sides = self._paths()
        best, dist = None, 14.0
        for side, poly in sides:
            for a, b in zip(poly, poly[1:]):
                d = _seg_dist(pos, a, b)
                if d < dist:
                    best, dist = side.label, d
        return best

    def mouseMoveEvent(self, e):
        if self.interactive:
            s = self._side_at(e.position())
            if s != self._hover:
                self._hover = s
                self.update()

    def leaveEvent(self, _):
        self._hover = None
        self.update()

    def mousePressEvent(self, e):
        if self.interactive and e.button() == Qt.LeftButton:
            s = self._side_at(e.position())
            if s:
                self.sideClicked.emit(s)


def _polyline_mid(poly: list[QPointF]) -> QPointF:
    total = sum(((b.x() - a.x()) ** 2 + (b.y() - a.y()) ** 2) ** 0.5 for a, b in zip(poly, poly[1:]))
    half, run = total / 2, 0.0
    for a, b in zip(poly, poly[1:]):
        seg = ((b.x() - a.x()) ** 2 + (b.y() - a.y()) ** 2) ** 0.5
        if run + seg >= half and seg > 0:
            t = (half - run) / seg
            return QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)
        run += seg
    return poly[0]


def _seg_dist(p, a, b) -> float:
    ax, ay, bx, by, px, py = a.x(), a.y(), b.x(), b.y(), p.x(), p.y()
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
    qx, qy = ax + t * dx, ay + t * dy
    return ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5


# -- tabulka ceníku materiálů ------------------------------------------------
MATERIAL_COLUMNS = [
    ("Materiál", lambda m: m.material.strip()),
    ("Kategorie", lambda m: m.material_category.strip()),
    ("mm", lambda m: num(m.thickness)),
    ("Sklo", lambda m: num(m.material_price_m2)),
    ("Řezání", lambda m: num(m.cutting_price_m2)),
    ("Nepr. tvar", lambda m: num(m.irregular_shape_price_m2)),
    ("Kalení", lambda m: num(m.tempered_price_m2) if m.tempered_price_m2 else "—"),
]
MATERIAL_HINT = "Ceny v Kč za m² · vyberte materiál a rovnou pište rozměr"


class SimpleTableModel(QAbstractTableModel):
    def __init__(self, columns, rows=None, numeric_from: int = 99):
        super().__init__()
        self.columns, self.rows, self.numeric_from = columns, rows or [], numeric_from

    def set_rows(self, rows):
        self.beginResetModel(); self.rows = list(rows); self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.columns)

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        obj = self.rows[idx.row()]
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return self.columns[idx.column()][1](obj)
        if role == Qt.TextAlignmentRole and idx.column() >= self.numeric_from:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.BackgroundRole:
            tint = color_tint(color_of(obj))
            return QColor(tint) if tint else None
        if role == Qt.DecorationRole and idx.column() == 0 and color_of(obj):
            return swatch_icon(color_of(obj), 12)
        if role == Qt.UserRole:
            return obj
        return None

    def headerData(self, s, o, role=Qt.DisplayRole):
        if o == Qt.Horizontal and role == Qt.DisplayRole:
            return self.columns[s][0]
        if o == Qt.Horizontal and role == Qt.TextAlignmentRole and s >= self.numeric_from:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None


class FilterProxy(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.text, self.category = "", ""
        self.setSortCaseSensitivity(Qt.CaseInsensitive)

    def set_filter(self, text: str, category: str = "") -> None:
        self.text, self.category = text.lower().strip(), category
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        obj = self.sourceModel().rows[row]
        if self.category and isinstance(obj, GlassMaterial) and obj.material_category.strip() != self.category:
            return False
        if not self.text:
            return True
        hay = " ".join(str(c[1](obj)) for c in self.sourceModel().columns).lower()
        return all(t in hay for t in self.text.split())


def make_table(model, stretch_col: int = 1) -> QTableView:
    t = QTableView()
    t.setModel(model)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(theme.px(28))
    t.setShowGrid(False)
    t.setWordWrap(False)
    h = t.horizontalHeader()
    h.setHighlightSections(False)
    h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    h.setSectionResizeMode(QHeaderView.ResizeToContents)
    h.setSectionResizeMode(stretch_col, QHeaderView.Stretch)
    h.setMinimumSectionSize(theme.px(44))
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    t.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    return t


def selected_object(view: QTableView):
    idx = view.currentIndex()
    if not idx.isValid():
        return None
    return view.model().data(idx, Qt.UserRole)
