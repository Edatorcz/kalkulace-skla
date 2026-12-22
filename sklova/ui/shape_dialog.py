"""Zadání kusu skla – výběr tvaru, rozměry stran, živý náhled a výpočet plochy i ceny."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QDialog, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QListWidget, QListWidgetItem, QRadioButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..domain import GlassMaterial, money, num, parse_number
from ..shapes import SHAPES, SHAPE_BY_KEY, ShapeGeom, build, corner_info, custom, mirror, outward_normal
from . import theme
from .widgets import GlassPane, NumberEdit, _polyline_mid, button, label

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
SNAP_PX = 8          # přichycení k ose jiného bodu (px)
ANGLE_STEP = 15      # krok úhlu se Shiftem (°)


class ShapeCanvas(QWidget):
    """Kreslení vlastního tvaru.

    • klik do mřížky přidá bod, tažením se bod posune (krok 1 cm)
    • bod se sám zarovná na stejnou výšku / svislici jako jiný bod (vodicí čára)
    • se Shiftem se strana drží vodorovně, svisle nebo v násobcích 15°
    • kosočtverec uprostřed strany – tažením se ze strany stane oblouk (ven i dovnitř)
    • dvojklik na stranu vloží bod, pravé tlačítko nabídne oblouk, rádius rohu, smazání
    """
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.points: list[tuple[float, float]] = []
        self.bulges: list[float] = []    # výška oblouku strany i (cm), + ven / − dovnitř
        self.radii: list[float] = []     # rádius rohu v bodě i (mm)
        self.selected: int | None = None
        self._drag: tuple[str, int] | None = None
        self._guides: list[tuple[str, float]] = []
        self._frame_cache = None
        self.setMinimumSize(theme.px(380), theme.px(330))
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setCursor(Qt.CrossCursor)

    # -- data ------------------------------------------------------------------
    def set_data(self, points, bulges=None, radii=None):
        self.points = [tuple(map(float, p)) for p in points]
        n = len(self.points)
        self.bulges = (list(bulges or []) + [0.0] * n)[:n]
        self.radii = (list(radii or []) + [0.0] * n)[:n]
        self.selected = None
        self._emit()

    def insert_point(self, i: int, pt) -> None:
        self.points.insert(i, pt); self.radii.insert(i, 0.0)
        # strana i-1 se rozdělí – oblouk původní strany se zruší
        if self.bulges:
            self.bulges[(i - 1) % max(len(self.bulges), 1)] = 0.0
        self.bulges.insert(i, 0.0)
        self.selected = i

    def remove_point(self, i: int) -> None:
        if not (0 <= i < len(self.points)):
            return
        self.points.pop(i); self.radii.pop(i); self.bulges.pop(i)
        if self.bulges:
            self.bulges[(i - 1) % len(self.bulges)] = 0.0
        self.selected = None

    def clear(self):
        self.points, self.bulges, self.radii, self.selected = [], [], [], None
        self._emit()

    def geometry(self) -> ShapeGeom:
        return custom(self.points, self.bulges, [r / 10 for r in self.radii])

    def _display_geom(self) -> ShapeGeom | None:
        """Co nejvěrnější obrys i při chybě (bez zaoblení, případně bez oblouků)."""
        if len(self.points) < 3:
            return None
        for g in (self.geometry(), custom(self.points, self.bulges), custom(self.points)):
            if g.valid:
                return g
        return None

    def _emit(self):
        self._frame_cache = None
        self.changed.emit(); self.update()

    # -- souřadnice ------------------------------------------------------------
    def _frame(self):
        if self._drag is not None and self._frame_cache is not None:
            return self._frame_cache          # během tažení se měřítko nemění
        g = self._display_geom()
        pts = g.outline if g else self.points
        lo = min([0.0] + [min(x, y) for x, y in pts])
        hi = max([0.0] + [max(x, y) for x, y in pts])
        lo = math.floor(lo / 10) * 10
        e0 = lo
        e1 = max(lo + 100.0, math.ceil((hi + 30) / 50) * 50)
        side = min(self.width() - theme.px(44), self.height() - theme.px(28))
        k = side / (e1 - e0)
        ox = (self.width() - side) / 2 + theme.px(10) - e0 * k
        oy = (self.height() - side) / 2 + theme.px(2) - e0 * k
        self._frame_cache = (e0, e1, k, ox, oy)
        return self._frame_cache

    def _to_screen(self, pt) -> QPointF:
        _, _, k, ox, oy = self._frame()
        return QPointF(ox + pt[0] * k, oy + pt[1] * k)

    def _raw_cm(self, pos):
        _, _, k, ox, oy = self._frame()
        return (pos.x() - ox) / k, (pos.y() - oy) / k

    def _snap(self, pos, index: int | None, shift: bool):
        """Poloha myši → cm s přichycením. index = posouvaný bod (None = nový bod na konci)."""
        e0, e1, k, _, _ = self._frame()
        x, y = self._raw_cm(pos)
        self._guides = []
        others = [p for j, p in enumerate(self.points) if j != index]
        if index is None:
            anchor = self.points[-1] if self.points else None
        else:
            anchor = self.points[index - 1] if len(self.points) > 1 else None
        if shift and anchor is not None:
            dx, dy = x - anchor[0], y - anchor[1]
            ang = math.degrees(math.atan2(-dy, dx))
            ang = round(ang / ANGLE_STEP) * ANGLE_STEP
            length = round(math.hypot(dx, dy))
            x = anchor[0] + length * math.cos(math.radians(ang))
            y = anchor[1] - length * math.sin(math.radians(ang))
            x, y = round(x, 1), round(y, 1)
            if ang % 180 == 0:
                self._guides.append(("h", y))
            elif ang % 90 == 0:
                self._guides.append(("v", x))
        else:
            x, y = round(x), round(y)
            tol = SNAP_PX / k
            bx = min(others, key=lambda p: abs(p[0] - x), default=None)
            if bx is not None and abs(bx[0] - x) <= tol:
                x = bx[0]; self._guides.append(("v", x))
            by = min(others, key=lambda p: abs(p[1] - y), default=None)
            if by is not None and abs(by[1] - y) <= tol:
                y = by[1]; self._guides.append(("h", y))
        x = max(e0 - 1000, x); y = max(e0 - 1000, y)
        return float(x), float(y)

    # -- zásahy ----------------------------------------------------------------
    def _side_mid(self, i: int):
        """Úchyt oblouku strany i – vrchol oblouku (nebo střed rovné strany) a normála ven."""
        n = len(self.points)
        a, b = self.points[i], self.points[(i + 1) % n]
        nrm = outward_normal(a, b, self.points)
        s = self.bulges[i] if i < len(self.bulges) else 0.0
        mid = ((a[0] + b[0]) / 2 + nrm[0] * s, (a[1] + b[1]) / 2 + nrm[1] * s)
        return mid, nrm

    def _hit(self, pos):
        r2 = theme.px(9) ** 2
        for i, pt in enumerate(self.points):
            q = self._to_screen(pt)
            if (q.x() - pos.x()) ** 2 + (q.y() - pos.y()) ** 2 < r2:
                return ("point", i)
        if len(self.points) >= 3:
            for i in range(len(self.points)):
                q = self._to_screen(self._side_mid(i)[0])
                if (q.x() - pos.x()) ** 2 + (q.y() - pos.y()) ** 2 < r2:
                    return ("bulge", i)
        side = self._side_at(pos)
        if side is not None:
            return ("side", side)
        return None

    def _side_at(self, pos) -> int | None:
        g = self._display_geom()
        if g is None or len(g.sides) != len(self.points):
            return None
        best, best_d = None, theme.px(7)
        for i, sd in enumerate(g.sides):
            scr = [self._to_screen(p) for p in sd.points]
            for a, b in zip(scr, scr[1:]):
                d = _seg_dist(pos, a, b)
                if d < best_d:
                    best, best_d = i, d
        return best

    def mousePressEvent(self, e):
        self.setFocus()
        pos = e.position()
        hit = self._hit(pos)
        if e.button() == Qt.RightButton:
            self._context(hit, e.globalPosition().toPoint())
            return
        if e.button() != Qt.LeftButton:
            return
        self._frame()
        if hit and hit[0] in ("point", "bulge"):
            self._drag = hit
            if hit[0] == "point":
                self.selected = hit[1]
        elif hit is None:
            pt = self._snap(pos, None, bool(e.modifiers() & Qt.ShiftModifier))
            if pt in self.points:
                return
            self.insert_point(len(self.points), pt)
            self._drag = ("point", len(self.points) - 1)
            self._emit()
        self.update()

    def mouseDoubleClickEvent(self, e):
        hit = self._hit(e.position())
        if e.button() == Qt.LeftButton and hit and hit[0] == "side":
            self._frame()
            pt = self._snap(e.position(), None, False)
            if pt not in self.points:
                self.insert_point(hit[1] + 1, pt)
                self._emit()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            kind, i = self._drag
            if kind == "point":
                pt = self._snap(e.position(), i, bool(e.modifiers() & Qt.ShiftModifier))
                if pt != self.points[i] and pt not in self.points:
                    self.points[i] = pt
                    self.changed.emit()
            else:   # oblouk: průmět myši na normálu strany
                n = len(self.points)
                a, b = self.points[i], self.points[(i + 1) % n]
                nrm = outward_normal(a, b, self.points)
                x, y = self._raw_cm(e.position())
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                s = (x - mid[0]) * nrm[0] + (y - mid[1]) * nrm[1]
                s = round(s * 2) / 2                      # krok 0,5 cm
                if abs(s) < 1:
                    s = 0.0                               # u nuly přichytit na rovnou stranu
                s = max(-math.dist(a, b) * 2, min(math.dist(a, b) * 2, s))
                if s != self.bulges[i]:
                    self.bulges[i] = s
                    self.changed.emit()
            self.update()
        else:
            hit = self._hit(e.position())
            cur = {"point": Qt.SizeAllCursor, "bulge": Qt.SizeVerCursor,
                   "side": Qt.PointingHandCursor}.get(hit[0] if hit else None, Qt.CrossCursor)
            self.setCursor(cur)

    def mouseReleaseEvent(self, _):
        self._drag = None
        self._guides = []
        self._emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.selected is not None:
            self.remove_point(self.selected); self._emit()
        else:
            super().keyPressEvent(e)

    def _context(self, hit, gpos):
        from PySide6.QtWidgets import QInputDialog, QMenu
        menu = QMenu(self)
        if hit and hit[0] == "point":
            i = hit[1]

            def ask_radius():
                v, ok = QInputDialog.getDouble(self, "Rádius rohu", f"Rádius rohu v bodě {i + 1} (mm, 0 = ostrý roh):",
                                               self.radii[i], 0, 100000, 1)
                if ok:
                    self.radii[i] = v; self._emit()
            menu.addAction(f"Rádius rohu… ({num(self.radii[i])} mm)" if self.radii[i] else "Zaoblit roh (rádius)…",
                           ask_radius)
            if self.radii[i]:
                menu.addAction("Ostrý roh", lambda: (self.radii.__setitem__(i, 0.0), self._emit()))
            menu.addSeparator()
            menu.addAction("Smazat bod", lambda: (self.remove_point(i), self._emit()))
        elif hit and hit[0] in ("side", "bulge") and len(self.points) >= 3:
            i = hit[1]
            n = len(self.points)
            lbl = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[i % 26]
            chord = math.dist(self.points[i], self.points[(i + 1) % n])

            def ask_arc(sign):
                cur = abs(self.bulges[i]) or round(chord / 6, 1)
                v, ok = QInputDialog.getDouble(self, "Oblouk", f"Výška oblouku strany {lbl} (cm):", cur, 0.1,
                                               chord * 2, 1)
                if ok:
                    self.bulges[i] = sign * v; self._emit()
            menu.addAction("Rovná strana", lambda: (self.bulges.__setitem__(i, 0.0), self._emit()))
            menu.addAction("Oblouk ven…", lambda: ask_arc(1))
            menu.addAction("Oblouk dovnitř…", lambda: ask_arc(-1))
            menu.addAction("Půlkruh ven", lambda: (self.bulges.__setitem__(i, round(chord / 2, 2)), self._emit()))
            menu.addSeparator()

            def split():
                a, b = self.points[i], self.points[(i + 1) % n]
                mid = (round((a[0] + b[0]) / 2, 1), round((a[1] + b[1]) / 2, 1))
                if mid not in self.points:
                    self.insert_point(i + 1, mid); self._emit()
            menu.addAction("Vložit bod doprostřed strany", split)
        else:
            return
        menu.exec(gpos)

    # -- kreslení --------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        e0, e1, k, ox, oy = self._frame()
        size = (e1 - e0) * k
        x0s, y0s = ox + e0 * k, oy + e0 * k
        p.fillRect(QRectF(x0s, y0s, size, size), QColor(theme.SURFACE))
        f = QFont(p.font()); f.setPointSizeF(theme.pt(7.5)); p.setFont(f)
        step = 10 if (e1 - e0) <= 400 else 50
        i = int(e0)
        while i <= e1:
            major = i % 50 == 0
            p.setPen(QPen(QColor(theme.RULE if major else theme.GRID), 1))
            p.drawLine(QPointF(ox + i * k, y0s), QPointF(ox + i * k, y0s + size))
            p.drawLine(QPointF(x0s, oy + i * k), QPointF(x0s + size, oy + i * k))
            if major:
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(ox + i * k - 18, y0s + size + 2, 36, 14), Qt.AlignCenter, str(i))
                p.drawText(QRectF(x0s - 34, oy + i * k - 7, 30, 14), Qt.AlignRight | Qt.AlignVCenter, str(i))
            i += step
        if not self.points:
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(x0s, y0s, size, size), Qt.AlignCenter | Qt.TextWordWrap,
                       "Klikáním do mřížky přidávejte rohy skla.\nShift = rovně / po 15°.\n"
                       "Kosočtverec uprostřed strany udělá oblouk.")
            p.end(); return
        scr_pts = [self._to_screen(pt) for pt in self.points]
        g = self._display_geom()
        broken = len(self.points) >= 3 and (g is None or not self.geometry().valid)
        if g is not None:
            path = QPainterPath()
            outline = [self._to_screen(q) for q in g.outline]
            path.moveTo(outline[0])
            for q in outline[1:]:
                path.lineTo(q)
            path.closeSubpath()
            p.fillPath(path, QColor(theme.GLASS))
            p.setPen(QPen(QColor(theme.DANGER if broken else theme.EDGE), 2.5)); p.drawPath(path)
        else:
            path = QPainterPath(scr_pts[0])
            for q in scr_pts[1:]:
                path.lineTo(q)
            p.setPen(QPen(QColor(theme.DANGER if broken else theme.EDGE), 2.5)); p.drawPath(path)
            if len(scr_pts) >= 3:
                p.setPen(QPen(QColor(theme.EDGE), 1.5, Qt.DashLine)); p.drawLine(scr_pts[-1], scr_pts[0])
        # vodicí čáry
        p.setPen(QPen(QColor(theme.AMBER), 1, Qt.DashLine))
        for kind, v in self._guides:
            if kind == "h":
                p.drawLine(QPointF(x0s, oy + v * k), QPointF(x0s + size, oy + v * k))
            else:
                p.drawLine(QPointF(ox + v * k, y0s), QPointF(ox + v * k, y0s + size))
        # popisky stran
        f = QFont(p.font()); f.setPointSizeF(theme.pt(8)); p.setFont(f)
        n = len(self.points)
        cx = sum(q.x() for q in scr_pts) / n; cy = sum(q.y() for q in scr_pts) / n
        if g is not None and len(g.sides) == n:
            for sd in g.sides:
                mid = _polyline_mid([self._to_screen(q) for q in sd.points])
                dx, dy = mid.x() - cx, mid.y() - cy
                d = (dx * dx + dy * dy) ** 0.5 or 1
                p.setPen(QColor(theme.EDGE_DARK))
                p.drawText(QRectF(mid.x() + dx / d * 18 - 45, mid.y() + dy / d * 18 - 8, 90, 16), Qt.AlignCenter,
                           f"{sd.label} {num(sd.length, 1)}")
        elif n >= 2:
            for i in range(n - 1):
                a, b = scr_pts[i], scr_pts[i + 1]
                p.setPen(QColor(theme.EDGE_DARK))
                p.drawText(QRectF((a.x() + b.x()) / 2 - 45, (a.y() + b.y()) / 2 - 20, 90, 16), Qt.AlignCenter,
                           f"{'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[i % 26]} {num(math.dist(self.points[i], self.points[i + 1]), 1)}")
        # úchyty oblouků
        if n >= 3:
            for i in range(n):
                m, _ = self._side_mid(i)
                q = self._to_screen(m)
                r = theme.px(5)
                dia = QPainterPath(QPointF(q.x(), q.y() - r))
                dia.lineTo(q.x() + r, q.y()); dia.lineTo(q.x(), q.y() + r); dia.lineTo(q.x() - r, q.y()); dia.closeSubpath()
                active = bool(self.bulges[i])
                p.fillPath(dia, QColor(theme.EDGE if active else theme.SURFACE))
                p.setPen(QPen(QColor(theme.EDGE), 1.4)); p.drawPath(dia)
        # body
        f = QFont(p.font()); f.setPointSizeF(theme.pt(8)); f.setBold(True); p.setFont(f)
        for i, q in enumerate(scr_pts):
            sel = i == self.selected
            p.setBrush(QColor(theme.EDGE_DARK if sel else theme.EDGE)); p.setPen(Qt.NoPen)
            p.drawEllipse(q, theme.px(6 if sel else 5), theme.px(6 if sel else 5))
            p.setPen(QColor(theme.INK))
            txt = str(i + 1) + (f" R{num(self.radii[i])}" if self.radii[i] else "")
            p.drawText(QRectF(q.x() + 7, q.y() - 19, 80, 14), Qt.AlignLeft, txt)
        p.end()


def _seg_dist(p, a, b) -> float:
    ax, ay, bx, by, px_, py = a.x(), a.y(), b.x(), b.y(), p.x(), p.y()
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px_ - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px_ - (ax + t * dx), py - (ay + t * dy))


# ---------------------------------------------------------------------------
class ShapeAdderDialog(QDialog):
    """Přidání skla: tvar → rozměry → výpočet. Výsledek čte hlavní okno z atributů result_*."""

    def __init__(self, material: GlassMaterial, parent=None, initial_text: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Přidání materiálu")
        self._initial_text = initial_text
        self.mirror_h = self.mirror_v = False
        self.resize(theme.size(1080, 700))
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
        it = QListWidgetItem(shape_icon(custom([(0, 30), (20, 0), (60, 10), (70, 50), (25, 60)], [0, 0, 10, 0, 0],
                                               [0, 0, 0, 0, 60])), "Vlastní tvar")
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
        flips = QHBoxLayout(); flips.setSpacing(6); flips.addStretch()
        self.flip_h = button("⇋  Zrcadlit vodorovně", "ghost", "Překlopit tvar zleva doprava")
        self.flip_v = button("⇅  Zrcadlit svisle", "ghost", "Překlopit tvar shora dolů")
        for b in (self.flip_h, self.flip_v):
            b.setAutoDefault(False)
            flips.addWidget(b)
        self.flip_h.clicked.connect(lambda: self._flip(True))
        self.flip_v.clicked.connect(lambda: self._flip(False))
        right.addLayout(flips)
        body.addLayout(right, 5)
        root.addLayout(body, 1)

        btns = QHBoxLayout(); btns.addStretch()
        cancel = button("Zrušit"); self.ok = button("Přidat do zakázky", "primary")
        cancel.setAutoDefault(False)
        self.ok.setDefault(True)   # Enter v poli s rozměrem = přidat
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
        self.round_chk = None

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._focus_first)

    def _focus_first(self) -> None:
        """Po otevření rovnou psát první rozměr (případně s číslicí napsanou v ceníku)."""
        if not self.edits:
            return
        first = next(iter(self.edits.values()))
        first.setFocus()
        if self._initial_text:
            first.setText(self._initial_text); first.setCursorPosition(len(self._initial_text))
            self._initial_text = ""
        else:
            first.selectAll()

    def _flip(self, horizontal: bool) -> None:
        if self.key == CUSTOM:
            c = self.canvas
            if not c.points:
                return
            xs, ys = [p[0] for p in c.points], [p[1] for p in c.points]
            if horizontal:
                c.points = [(round(max(xs) + min(xs) - x, 2), y) for x, y in c.points]
            else:
                c.points = [(x, round(max(ys) + min(ys) - y, 2)) for x, y in c.points]
            c._emit()
            return
        if horizontal:
            self.mirror_h = not self.mirror_h
        else:
            self.mirror_v = not self.mirror_v
        self._sync_flip_buttons()
        self._update()

    def _sync_flip_buttons(self) -> None:
        for b, on in ((self.flip_h, self.mirror_h), (self.flip_v, self.mirror_v)):
            b.setProperty("kind", "primary" if on and self.key != CUSTOM else "ghost")
            b.style().unpolish(b); b.style().polish(b)

    def _shape_changed(self, _row):
        self._clear_form()
        key = self.key
        self.mirror_h = self.mirror_v = False
        self._sync_flip_buttons()
        for b in (self.flip_h, self.flip_v):
            b.setVisible(key not in (AREA, "rect", "ellipse"))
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
            self.table = QTableWidget(0, 5)
            self.table.setHorizontalHeaderLabels(["Bod", "X (cm)", "Y (cm)", "Oblouk (cm)", "Rádius (mm)"])
            tips = ["Pořadí bodu a strana, která z něj vede k dalšímu bodu",
                    "Vodorovná poloha bodu", "Svislá poloha bodu (dolů přibývá)",
                    "Výška oblouku strany vedoucí z bodu k dalšímu: kladná = ven, záporná = dovnitř, 0 = rovná",
                    "Zaoblení rohu v tomto bodě (0 = ostrý roh)"]
            for c, t in enumerate(tips):
                self.table.horizontalHeaderItem(c).setToolTip(t)
            self.table.verticalHeader().hide()
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            self.table.setSelectionMode(QAbstractItemView.SingleSelection)
            self.table.setMinimumHeight(theme.px(170))
            self.table.itemChanged.connect(self._table_changed)
            self.form.addWidget(self.table, 0, 0, 1, 3)
            # další bod zadaný délkou a směrem
            step = QHBoxLayout(); step.setSpacing(6)
            step.addWidget(label("Další bod:", "muted"))
            self.step_len = NumberEdit("délka"); self.step_len.setFixedWidth(theme.px(70))
            step.addWidget(self.step_len); step.addWidget(label("cm", "muted"))
            for arrow, ang, tip in (("→", 0, "doprava"), ("↓", 270, "dolů"), ("←", 180, "doleva"), ("↑", 90, "nahoru")):
                b = button(arrow, "step", f"Přidat bod {tip} o zadanou délku")
                b.clicked.connect(lambda _=False, a=ang: self._add_step(a))
                step.addWidget(b)
            self.step_ang = NumberEdit("úhel"); self.step_ang.setFixedWidth(theme.px(58))
            self.step_ang.setToolTip("Úhel ve stupních: 0° doprava, 90° nahoru, 180° doleva, 270° dolů")
            step.addWidget(self.step_ang); step.addWidget(label("°", "muted"))
            ang_b = button("Přidat", None, "Přidat bod v zadané délce a úhlu")
            ang_b.clicked.connect(lambda: self._add_step(self.step_ang.value() or 0.0))
            step.addWidget(ang_b); step.addStretch()
            sh = QWidget(); sh.setLayout(step)
            self.form.addWidget(sh, 1, 0, 1, 3)
            undo = button("Odebrat poslední bod"); clear = button("Vymazat", "danger")
            undo.clicked.connect(lambda: self.canvas.remove_point(len(self.canvas.points) - 1)
                                 or self.canvas._emit())
            clear.clicked.connect(self.canvas.clear)
            row = QHBoxLayout(); row.addWidget(undo); row.addWidget(clear); row.addStretch()
            holder = QWidget(); holder.setLayout(row)
            self.form.addWidget(holder, 2, 0, 1, 3)
            self.hint.setText("Klikáním do mřížky přidejte rohy skla, tažením je posunete – bod se sám zarovná "
                              "s ostatními, se <b>Shiftem</b> drží stranu rovně (po 15°). Tažením <b>kosočtverce</b> "
                              "uprostřed strany z ní uděláte oblouk. <b>Dvojklik</b> na stranu vloží bod, "
                              "<b>pravé tlačítko</b> nabídne oblouk, rádius rohu nebo smazání (i klávesa Delete).")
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
            self._build_rounding(len(sd.params))
            self.hint.setText(sd.hint)
            self.irregular.setChecked(key != "rect")
            if self.edits and self.isVisible():
                self._focus_first()
        self._update()

    def _build_rounding(self, row: int) -> None:
        """Zaoblené rohy u předvoleného tvaru: jeden rádius pro všechny, nebo každý roh zvlášť."""
        self.round_edits: dict[int, NumberEdit] = {}
        g = build(self.key, self._params())
        corners = [(i, lbl) for i, lbl, ok in corner_info(g) if ok] if g.valid else []
        if not corners:
            self.round_chk = None
            return
        self.round_chk = QCheckBox("Zaoblené rohy")
        self.round_r = NumberEdit("rádius"); self.round_r.setFixedWidth(theme.px(110)); self.round_r.set_value(10)
        self.round_each = QCheckBox("každý roh zvlášť")
        self.form.addWidget(self.round_chk, row, 0)
        self.form.addWidget(self.round_r, row, 1)
        self.form.addWidget(label("mm", "muted"), row, 2)
        self.form.addWidget(self.round_each, row + 1, 0, 1, 3)
        self.round_box = QWidget(); rg = QGridLayout(self.round_box)
        rg.setContentsMargins(theme.px(18), 0, 0, 0); rg.setHorizontalSpacing(8); rg.setVerticalSpacing(4)
        for r, (i, lbl) in enumerate(corners):
            e = NumberEdit("0"); e.setFixedWidth(theme.px(80)); e.set_value(10)
            rg.addWidget(label(lbl[0].upper() + lbl[1:], "muted"), r, 0)
            rg.addWidget(e, r, 1); rg.addWidget(label("mm", "muted"), r, 2)
            e.valueChanged.connect(lambda _: self._update())
            self.round_edits[i] = e
        self.form.addWidget(self.round_box, row + 2, 0, 1, 4)

        def sync():
            on = self.round_chk.isChecked()
            each = self.round_each.isChecked()
            self.round_r.setEnabled(on and not each)
            self.round_each.setVisible(on)
            self.round_box.setVisible(on and each)
            self._update()
        self.round_chk.toggled.connect(lambda on: (self.irregular.setChecked(True) if on else None, sync()))
        self.round_each.toggled.connect(lambda _: sync())
        self.round_r.valueChanged.connect(lambda _: self._update())
        self.round_each.setVisible(False); self.round_box.setVisible(False); self.round_r.setEnabled(False)

    def _radii(self) -> dict[int, float] | None:
        """Rádiusy rohů v cm (pole jsou v mm)."""
        if not getattr(self, "round_chk", None) or not self.round_chk.isChecked():
            return None
        if self.round_each.isChecked():
            return {i: (e.value() or 0) / 10 for i, e in self.round_edits.items()}
        r = (self.round_r.value() or 0) / 10
        return {i: r for i in self.round_edits}

    def _fill_table(self):
        c = self.canvas
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        self.table.blockSignals(True)
        self.table.setRowCount(len(c.points))
        for i, (x, y) in enumerate(c.points):
            n = QTableWidgetItem(f"{i + 1}  ({letters[i % 26]})" if len(c.points) >= 3 else str(i + 1))
            n.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(i, 0, n)
            self.table.setItem(i, 1, QTableWidgetItem(num(x, 1)))
            self.table.setItem(i, 2, QTableWidgetItem(num(y, 1)))
            self.table.setItem(i, 3, QTableWidgetItem(num(c.bulges[i], 1) if c.bulges[i] else "0"))
            self.table.setItem(i, 4, QTableWidgetItem(num(c.radii[i], 1) if c.radii[i] else "0"))
        self.table.blockSignals(False)

    def _add_step(self, angle: float) -> None:
        length = self.step_len.value() or 0
        if length <= 0:
            self.step_len.setFocus(); return
        c = self.canvas
        if not c.points:
            c.insert_point(0, (0.0, 0.0))
        x, y = c.points[-1]
        nx = round(x + length * math.cos(math.radians(angle)), 1)
        ny = round(y - length * math.sin(math.radians(angle)), 1)
        if (nx, ny) in c.points:
            return
        c.insert_point(len(c.points), (nx, ny))
        mx, my = min(p[0] for p in c.points), min(p[1] for p in c.points)
        if mx < 0 or my < 0:   # tvar se posune, aby souřadnice zůstaly kladné
            dx, dy = -min(mx, 0), -min(my, 0)
            c.points = [(round(px_ + dx, 1), round(py + dy, 1)) for px_, py in c.points]
        c._emit()

    def _canvas_changed(self):
        if self.key == CUSTOM:
            self._fill_table()
        self._update()

    def _table_changed(self, item: QTableWidgetItem):
        r, col = item.row(), item.column()
        cv = self.canvas
        v = parse_number(item.text())
        if v is None or r >= len(cv.points) or (col in (1, 2, 4) and v < 0):
            self._fill_table(); return
        if col in (1, 2):
            x, y = cv.points[r]
            new = (v, y) if col == 1 else (x, v)
            if new in cv.points and new != cv.points[r]:
                self._fill_table(); return
            cv.points[r] = new
        elif col == 3:
            cv.bulges[r] = v
        elif col == 4:
            cv.radii[r] = v
        cv._frame_cache = None
        cv.update(); self._update()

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
            g = self.canvas.geometry() if key == CUSTOM else build(key, self._params(), self._radii())
            if key != CUSTOM and g.valid:
                if self.mirror_h:
                    g = mirror(g, True)
                if self.mirror_v:
                    g = mirror(g, False)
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
