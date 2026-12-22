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


def _l_shape(p):
    w, h, t, d = p["w"], p["h"], p["t"], p["d"]   # dole, levá, horní šířka, hloubka výřezu
    if min(w, h, t, d) <= 0:
        return _error("L tvar", "Zadejte všechny rozměry.")
    if t >= w or d >= h:
        return _error("L tvar", "Výřez musí být menší než celé sklo (E < A a D < F).")
    return polygon("L tvar", [(0, h), (w, h), (w, d), (t, d), (t, 0), (0, 0)])


def _u_shape(p):
    w, h, l, n, d = p["w"], p["h"], p["l"], p["n"], p["d"]   # dole, boky, levé rameno, výřez, hloubka
    if min(w, h, l, n, d) <= 0:
        return _error("U tvar", "Zadejte všechny rozměry.")
    if l + n >= w:
        return _error("U tvar", "Levé rameno + výřez musí být menší než strana A (zbude pravé rameno).")
    if d >= h:
        return _error("U tvar", "Hloubka výřezu musí být menší než výška boků.")
    return polygon("U tvar", [(0, h), (w, h), (w, 0), (l + n, 0), (l + n, d), (l, d), (l, 0), (0, 0)])


def _half_circle(p):
    w, h = p["w"], p["h"]   # průměr (rovná strana dole), výška oblouku
    if w <= 0 or h <= 0:
        return _error("Půlkruh", "Zadejte průměr a výšku.")
    rx = w / 2
    name = "Půlkruh" if abs(h - rx) < 1e-9 else "Půlelipsa"
    arc = [(rx + rx * math.cos(math.pi * k / 180), h - h * math.sin(math.pi * k / 180)) for k in range(1, 180)]
    g = polygon(name, [(0, h), (w, h)], arcs={1: arc})
    return g


SHAPES: list[ShapeDef] = [
    ShapeDef("rect", "Obdélník", [("w", "Strana A", 100), ("h", "Strana B", 50)], _rect,
             "A = vodorovná strana (nahoře i dole), B = svislá strana."),
    ShapeDef("ellipse", "Kruh / elipsa", [("w", "Průměr vodorovně", 60), ("h", "Průměr svisle", 60)], _ellipse,
             "Pro kruh zadejte oba průměry stejně."),
    ShapeDef("half", "Půlkruh", [("w", "Strana A (průměr)", 80), ("h", "Výška oblouku", 40)], _half_circle,
             "Rovná strana A dole, oblouk B nahoře. Výška = polovina průměru dává přesný půlkruh, jiná výška půlelipsu."),
    ShapeDef("triangle", "Trojúhelník", [("a", "Strana A (základna)", 80), ("b", "Strana B (levá)", 60),
                                         ("c", "Strana C (pravá)", 60)], _triangle),
    ShapeDef("trapezoid", "Lichoběžník", [("a", "Strana A (dole)", 100), ("b", "Strana C (nahoře)", 60),
                                          ("h", "Výška", 50)], _trapezoid,
             "Souměrný lichoběžník – šikmé strany B a D jsou stejně dlouhé."),
    ShapeDef("rtrapezoid", "Šikmý lichoběžník", [("a", "Strana A (dole)", 100), ("b", "Strana C (nahoře)", 60),
                                                  ("h", "Strana D (levá, svislá)", 50)], _right_trapezoid,
             "Levá strana D je svislá, pravá B šikmá – typicky okno u schodů."),
    ShapeDef("cut", "Zkosený roh", [("w", "Strana A (dole)", 100), ("h", "Strana E (levá)", 60),
                                    ("cx", "Zkosení vodorovně", 20), ("cy", "Zkosení svisle", 20)], _cut_corner,
             "Zkosený je pravý horní roh (strana C). Zrcadlením ho dáte na jiný roh."),
    ShapeDef("arch", "Oblouk nahoře", [("w", "Strana A (dole)", 80), ("hs", "Strany B a D (boky)", 100),
                                       ("ha", "Výška oblouku", 20)], _arch, "Horní strana C je kruhový oblouk."),
    ShapeDef("lshape", "L tvar", [("w", "Strana A (dole)", 100), ("h", "Strana F (levá)", 80),
                                  ("t", "Strana E (nahoře)", 40), ("d", "Strana D (hloubka výřezu)", 40)], _l_shape,
             "Výřez je vpravo nahoře. Zrcadlením ho přesunete na jiný roh."),
    ShapeDef("ushape", "U tvar", [("w", "Strana A (dole)", 100), ("h", "Strany B a H (boky)", 80),
                                  ("l", "Strana G (levé rameno)", 30), ("n", "Strana E (šířka výřezu)", 40),
                                  ("d", "Strany D a F (hloubka výřezu)", 40)], _u_shape,
             "Výřez je nahoře; pravé rameno C dopočítá aplikace. Zrcadlením svisle bude výřez dole."),
]
SHAPE_BY_KEY = {s.key: s for s in SHAPES}


def build(key: str, params: dict[str, float], radii: dict[int, float] | None = None) -> ShapeGeom:
    """Předvolený tvar; radii = {index rohu: rádius v cm} zaoblí rohy."""
    g = SHAPE_BY_KEY[key].build(params)
    if radii and g.valid:
        g = fillet(g, radii)
    return g


ARC_STEPS = 48   # bodů na oblouk (kreslení i výpočet délky)


def _unit(v: Point) -> Point:
    d = math.hypot(*v) or 1.0
    return v[0] / d, v[1] / d


def _inside(pt: Point, poly: list[Point]) -> bool:
    """Bod uvnitř mnohoúhelníku (paprsková metoda)."""
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def outward_normal(a: Point, b: Point, poly: list[Point]) -> Point:
    """Jednotková normála strany a→b mířící ven z tvaru."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = _unit((-dy, dx))
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    eps = max(math.hypot(dx, dy) * 1e-3, 1e-4)
    if _inside((mid[0] + n[0] * eps, mid[1] + n[1] * eps), poly):
        n = (-n[0], -n[1])
    return n


def _arc_through(a: Point, b: Point, apex: Point, center: Point, r: float, steps: int = ARC_STEPS) -> list[Point]:
    """Body oblouku z a do b (bez krajních bodů), který prochází bodem apex."""
    aa = math.atan2(a[1] - center[1], a[0] - center[0])
    ab = math.atan2(b[1] - center[1], b[0] - center[0])
    ap = math.atan2(apex[1] - center[1], apex[0] - center[0])
    ccw = (ab - aa) % (2 * math.pi)            # sweep proti směru
    if (ap - aa) % (2 * math.pi) > ccw:        # vrchol neleží na této cestě → jdeme opačně
        ccw -= 2 * math.pi
    return [(center[0] + r * math.cos(aa + ccw * k / steps), center[1] + r * math.sin(aa + ccw * k / steps))
            for k in range(1, steps)]


def bulge_arc(a: Point, b: Point, sagitta: float, normal: Point) -> list[Point]:
    """Oblouk nad tětivou a–b s výškou `sagitta` (kladná = ven ve směru normal)."""
    c = math.dist(a, b)
    s = abs(sagitta)
    if c == 0 or s < 1e-9:
        return []
    sign = 1 if sagitta > 0 else -1
    n = (normal[0] * sign, normal[1] * sign)
    r = (c * c / 4 + s * s) / (2 * s)
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    apex = (mid[0] + n[0] * s, mid[1] + n[1] * s)
    center = (apex[0] - n[0] * r, apex[1] - n[1] * r)
    steps = max(12, min(96, int(ARC_STEPS * (1 + s / c))))
    return _arc_through(a, b, apex, center, r, steps)


def corner_info(g: ShapeGeom) -> list[tuple[int, str, bool]]:
    """Rohy tvaru: (index strany, která v rohu začíná, popisek, jde zaoblit)."""
    n = len(g.sides)
    if n < 2:
        return []
    out = []
    pts = [s.points[0] for s in g.sides]
    x0, y0, bw, bh = g.bbox
    for i in range(n):
        prev, cur = g.sides[i - 1], g.sides[i]
        ok = len(prev.points) == 2 and len(cur.points) == 2 and not prev.arc and not cur.arc
        x, y = pts[i]
        horiz = "levý" if x < x0 + bw / 3 else ("pravý" if x > x0 + bw * 2 / 3 else "")
        vert = "horní" if y < y0 + bh / 3 else ("dolní" if y > y0 + bh * 2 / 3 else "")
        pos = " ".join(t for t in (horiz, vert) if t) or "roh"
        out.append((i, f"{pos} ({prev.label}–{cur.label})", ok))
    return out


def fillet(g: ShapeGeom, radii: dict[int, float] | list[float], name: str | None = None) -> ShapeGeom:
    """Zaoblí rohy. radii[i] (cm) je rádius rohu na začátku strany i; oblouk se rozdělí napůl
    mezi obě sousední strany, takže popisky stran zůstanou a součet délek = obvod."""
    if not g.valid:
        return g
    n = len(g.sides)
    if isinstance(radii, list):
        radii = {i: r for i, r in enumerate(radii)}
    radii = {i: r for i, r in radii.items() if r and r > 0 and 0 <= i < n}
    if not radii:
        return g
    info = {i: (lbl, ok) for i, lbl, ok in corner_info(g)}
    corners: dict[int, tuple[list[Point], list[Point]]] = {}
    need_start = [0.0] * n   # kolik z délky strany spotřebuje zaoblení na začátku / na konci
    need_end = [0.0] * n
    for i, r in radii.items():
        lbl, ok = info[i]
        if not ok:
            return _error(g.name, f"Roh {lbl} nejde zaoblit – sousedí s obloukem.")
        v = g.sides[i].points[0]
        p_prev = g.sides[i - 1].points[0]
        p_next = g.sides[i].points[1]
        u1, u2 = _unit((p_prev[0] - v[0], p_prev[1] - v[1])), _unit((p_next[0] - v[0], p_next[1] - v[1]))
        cos_t = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
        theta = math.acos(cos_t)
        if theta < 1e-6 or abs(theta - math.pi) < 1e-6:
            continue        # rovný „roh“ – není co zaoblovat
        t = r / math.tan(theta / 2)
        need_start[i] += t
        need_end[(i - 1) % n] += t
        bis = _unit((u1[0] + u2[0], u1[1] + u2[1]))
        dc = r / math.sin(theta / 2)
        center = (v[0] + bis[0] * dc, v[1] + bis[1] * dc)
        t1 = (v[0] + u1[0] * t, v[1] + u1[1] * t)
        t2 = (v[0] + u2[0] * t, v[1] + u2[1] * t)
        apex = (center[0] - bis[0] * r, center[1] - bis[1] * r)
        steps = max(8, int(ARC_STEPS * (math.pi - theta) / math.pi) * 2)
        arc = [t1, *_arc_through(t1, t2, apex, center, r, steps), t2]
        h = len(arc) // 2
        corners[i] = (arc[:h + 1], arc[h:])     # první půlka patří předchozí straně, druhá této
    for i in range(n):
        L = g.sides[i].length
        if need_start[i] + need_end[i] > L + 1e-6:
            return _error(g.name, f"Rádius je pro stranu {g.sides[i].label} ({num_cm(L)} cm) příliš velký.")
    sides = []
    for i, s in enumerate(g.sides):
        start = corners[i][1] if i in corners else [s.points[0]]
        j = (i + 1) % n
        end = corners[j][0] if j in corners else [s.points[-1]]
        sides.append(Side(s.label, start + s.points[1:-1] + end, s.arc))
    return ShapeGeom(name or (g.name + " se zaoblenými rohy"), sides)


def num_cm(v: float) -> str:
    return (f"{v:.1f}").rstrip("0").rstrip(".").replace(".", ",")


def mirror(g: ShapeGeom, horizontal: bool = True) -> ShapeGeom:
    """Zrcadlení tvaru vodorovně (zleva doprava) nebo svisle. Popisky zůstávají u svých stran."""
    if not g.valid:
        return g
    x0, y0, bw, bh = g.bbox
    if horizontal:
        f = lambda p: (2 * x0 + bw - p[0], p[1])
    else:
        f = lambda p: (p[0], 2 * y0 + bh - p[1])
    sides = [Side(sd.label, [f(q) for q in reversed(sd.points)], sd.arc) for sd in reversed(g.sides)]
    if len(sides) > 1:   # zachovat začátek obrysu u strany A
        i = next((k for k, sd in enumerate(sides) if sd.label == g.sides[0].label), 0)
        sides = sides[i:] + sides[:i]
    return ShapeGeom(g.name, sides)


def custom(points: list[Point], bulges: list[float] | None = None,
           radii: list[float] | None = None) -> ShapeGeom:
    """Vlastní tvar z vrcholů. bulges[i] = výška oblouku strany i (z bodu i do i+1) v cm,
    kladná ven, záporná dovnitř, 0 = rovná. radii[i] = rádius rohu v bodě i (cm)."""
    if len(points) < 3:
        return _error("Vlastní tvar", "Zadejte alespoň 3 body.")
    if len(set(points)) != len(points):
        return _error("Vlastní tvar", "Dva body mají stejné souřadnice.")
    pts = list(points)
    if _self_intersects(pts):
        return _error("Vlastní tvar", "Strany se kříží – upravte pořadí bodů.")
    n = len(pts)
    bulges = list(bulges or []) + [0.0] * n
    arcs = {}
    for i in range(n):
        s = bulges[i]
        if s:
            a, b = pts[i], pts[(i + 1) % n]
            if abs(s) > math.dist(a, b) * 2:
                return _error("Vlastní tvar", f"Oblouk strany {LETTERS[i % 26]} je vyšší než dvojnásobek její délky.")
            arcs[i] = bulge_arc(a, b, s, outward_normal(a, b, pts))
    g = polygon("Vlastní tvar", pts, arcs)
    if arcs and _self_intersects(g.outline):
        return _error("Vlastní tvar", "Oblouk přesahuje přes jinou stranu – zmenšete ho.")
    if radii and any(r > 0 for r in radii[:n]):
        g = fillet(g, list(radii[:n]), "Vlastní tvar")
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
