"""Tvary skla – geometrie pro výpočet plochy, délek stran a opsaného obdélníku.

Všechny rozměry jsou v centimetrech, souřadnice mají počátek vlevo nahoře (y roste dolů),
aby odpovídaly kreslení na obrazovce.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

Point = tuple[float, float]


@dataclass
class Side:
    label: str            # A, B, C… (popisek strany v nákresu i na zakázce)
    points: list[Point]   # lomená čára strany (oblouk = více bodů)
    arc: bool = False

    @property
    def length(self) -> float:   # cm
        return sum(math.dist(a, b) for a, b in zip(self.points, self.points[1:]))


@dataclass
class ShapeGeom:
    name: str
    sides: list[Side]
    error: str = ""

    @property
    def outline(self) -> list[Point]:
        pts: list[Point] = []
        for s in self.sides:
            pts.extend(s.points[:-1])
        return pts

    @property
    def area(self) -> float:     # cm² (shoelace)
        pts = self.outline
        if len(pts) < 3:
            return 0.0
        a = 0.0
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            a += x1 * y2 - x2 * y1
        return abs(a) / 2

    @property
    def bbox(self) -> tuple[float, float, float, float]:   # x0, y0, šířka, výška
        pts = self.outline
        if not pts:
            return 0, 0, 0, 0
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)

    @property
    def perimeter(self) -> float:
        return sum(s.length for s in self.sides)

    @property
    def valid(self) -> bool:
        return not self.error and self.area > 0


LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def polygon(name: str, pts: list[Point], arcs: dict[int, list[Point]] | None = None) -> ShapeGeom:
    """Mnohoúhelník z vrcholů; strana i vede z bodu i do i+1. `arcs` nahradí stranu obloukem."""
    sides = []
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        if arcs and i in arcs:
            sides.append(Side(LETTERS[i % 26], [a, *arcs[i], b], arc=True))
        else:
            sides.append(Side(LETTERS[i % 26], [a, b]))
    return ShapeGeom(name, sides)


def _error(name: str, msg: str) -> ShapeGeom:
    return ShapeGeom(name, [], msg)


# ---------------------------------------------------------------------------
# Předvolby tvarů. Každá má parametry (klíč, popisek, výchozí cm) a funkci geometrie.
# ---------------------------------------------------------------------------
@dataclass
class ShapeDef:
    key: str
    name: str
    params: list[tuple[str, str, float]]
    build: object = field(repr=False)
    hint: str = ""


def _rect(p):
    w, h = p["w"], p["h"]
    if w <= 0 or h <= 0:
        return _error("Obdélník", "Zadejte šířku a výšku.")
    return polygon("Obdélník", [(0, 0), (w, 0), (w, h), (0, h)])


def _ellipse(p):
    w, h = p["w"], p["h"]
    if w <= 0 or h <= 0:
        return _error("Kruh / elipsa", "Zadejte průměr.")
    name = "Kruh" if abs(w - h) < 1e-9 else "Elipsa"
    rx, ry = w / 2, h / 2
    pts = [(rx + rx * math.cos(2 * math.pi * k / 360), ry + ry * math.sin(2 * math.pi * k / 360))
           for k in range(361)]
    return ShapeGeom(name, [Side("A", pts, arc=True)])


def _triangle(p):
    a, b, c = p["a"], p["b"], p["c"]   # a = základna, b = levá, c = pravá
    if min(a, b, c) <= 0:
        return _error("Trojúhelník", "Zadejte všechny tři strany.")
    if a + b <= c or a + c <= b or b + c <= a:
        return _error("Trojúhelník", "Z těchto délek nejde trojúhelník sestavit.")
    x = (a * a + b * b - c * c) / (2 * a)    # vrchol nad základnou
    h = math.sqrt(max(b * b - x * x, 0))
    g = polygon("Trojúhelník", [(0, h), (a, h), (x, 0)])
    # popisky: A základna, B pravá, C levá – přejmenujeme podle zadání
    g.sides[0].label, g.sides[1].label, g.sides[2].label = "A", "C", "B"
    return g


def _trapezoid(p):
    a, b, h = p["a"], p["b"], p["h"]   # dole, nahoře, výška
    if a <= 0 or b <= 0 or h <= 0:
        return _error("Lichoběžník", "Zadejte obě základny a výšku.")
    d = (a - b) / 2
    return polygon("Lichoběžník", [(0, h), (a, h), (a - d, 0), (d, 0)])


def _right_trapezoid(p):
    a, b, h = p["a"], p["b"], p["h"]   # dole, nahoře, výška (levá strana svislá)
    if a <= 0 or b <= 0 or h <= 0:
        return _error("Šikmý lichoběžník", "Zadejte obě šířky a výšku.")
    return polygon("Šikmý lichoběžník", [(0, h), (a, h), (b, 0), (0, 0)])


def _cut_corner(p):
    w, h, cx, cy = p["w"], p["h"], p["cx"], p["cy"]   # zkosený pravý horní roh
    if w <= 0 or h <= 0:
        return _error("Zkosený roh", "Zadejte šířku a výšku.")
    if cx <= 0 or cy <= 0 or cx >= w or cy >= h:
        return _error("Zkosený roh", "Zkosení musí být menší než šířka i výška.")
    return polygon("Zkosený roh", [(0, h), (w, h), (w, cy), (w - cx, 0), (0, 0)])


def _arch(p):
    w, hs, ha = p["w"], p["hs"], p["ha"]   # šířka, výška boků, výška oblouku
    if w <= 0 or hs <= 0 or ha <= 0:
        return _error("Oblouk nahoře", "Zadejte šířku, výšku boků a výšku oblouku.")
    if ha > w / 2:
        return _error("Oblouk nahoře", "Výška oblouku může být nejvýš polovina šířky.")
    # kruhová úseč nad tětivou šířky w s výškou ha; vrchol oblouku je v y = 0
    r = (w * w / 4 + ha * ha) / (2 * ha)
    cx, cy = w / 2, r
    start, end = math.atan2(ha - cy, w - cx), math.atan2(ha - cy, -cx)
    if end > start:
        end -= 2 * math.pi
    arc_pts = [(cx + r * math.cos(start + (end - start) * k / 120),
                cy + r * math.sin(start + (end - start) * k / 120)) for k in range(1, 120)]
    H = ha + hs
    return polygon("Oblouk nahoře", [(0, H), (w, H), (w, ha), (0, ha)], arcs={2: arc_pts})


SHAPES: list[ShapeDef] = [
    ShapeDef("rect", "Obdélník", [("w", "Šířka (strana A)", 100), ("h", "Výška (strana B)", 50)], _rect),
    ShapeDef("ellipse", "Kruh / elipsa", [("w", "Průměr vodorovně", 60), ("h", "Průměr svisle", 60)], _ellipse,
             "Pro kruh zadejte oba průměry stejně."),
    ShapeDef("triangle", "Trojúhelník", [("a", "Základna A", 80), ("b", "Levá strana", 60), ("c", "Pravá strana", 60)],
             _triangle),
    ShapeDef("trapezoid", "Lichoběžník", [("a", "Šířka dole", 100), ("b", "Šířka nahoře", 60), ("h", "Výška", 50)],
             _trapezoid),
    ShapeDef("rtrapezoid", "Šikmý lichoběžník", [("a", "Šířka dole", 100), ("b", "Šířka nahoře", 60),
                                                  ("h", "Výška (levá strana)", 50)], _right_trapezoid,
             "Levá strana je svislá, pravá šikmá – typicky okno u schodů."),
    ShapeDef("cut", "Zkosený roh", [("w", "Šířka", 100), ("h", "Výška", 60), ("cx", "Zkosení vodorovně", 20),
                                    ("cy", "Zkosení svisle", 20)], _cut_corner, "Zkosený je pravý horní roh."),
    ShapeDef("arch", "Oblouk nahoře", [("w", "Šířka", 80), ("hs", "Výška boků", 100), ("ha", "Výška oblouku", 20)],
             _arch, "Horní strana je kruhový oblouk."),
]
SHAPE_BY_KEY = {s.key: s for s in SHAPES}


def build(key: str, params: dict[str, float]) -> ShapeGeom:
    return SHAPE_BY_KEY[key].build(params)


def custom(points: list[Point]) -> ShapeGeom:
    """Vlastní tvar z naklikaných / zadaných vrcholů."""
    if len(points) < 3:
        return _error("Vlastní tvar", "Zadejte alespoň 3 body.")
    if len(set(points)) != len(points):
        return _error("Vlastní tvar", "Dva body mají stejné souřadnice.")
    g = polygon("Vlastní tvar", list(points))
    if _self_intersects(g.outline):
        g.error = "Strany se kříží – upravte pořadí bodů."
    return g


def _self_intersects(pts: list[Point]) -> bool:
    def ccw(a, b, c):
        return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])

    def inter(p1, p2, p3, p4):
        d1, d2 = ccw(p3, p4, p1), ccw(p3, p4, p2)
        d3, d4 = ccw(p1, p2, p3), ccw(p1, p2, p4)
        return (d1 * d2 < 0) and (d3 * d4 < 0)

    n = len(pts)
    edges = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if abs(i - j) <= 1 or (i == 0 and j == n - 1):
                continue
            if inter(*edges[i], *edges[j]):
                return True
    return False
