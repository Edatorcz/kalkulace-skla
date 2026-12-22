"""Doménová logika kalkulačky – výpočty cen přenesené 1:1 z původní WPF aplikace.

Pojmy:
* GlassMaterial   – položka ceníku materiálů (sklo, zrcadlo, polykarbonát…)
* GlassOperation  – položka ceníku úkonů (broušení hrany, vrtání…)
* OrderOperation  – úkon přidaný ke konkrétnímu kusu skla
* OrderMaterial   – jeden kus (vrstva) skla v zakázce
* OrderMaterialList – položka zakázky = 1..n vrstev (vrstvené sklo) × počet kusů
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal
from dataclasses import dataclass, field
from typing import Iterable

from .shapes import ShapeGeom, polygon

#: Minimální cena za kus, minimální cena řezání a min. cena opracování hran (Kč)
MIN_PRICE = 50.0
#: Kategorie ceníku materiálů, které se nabízejí vždy (i když v nich zatím nic není)
EXTRA_CATEGORIES = ("Rámování", "Autozrcátka")
#: Kusy do této plochy (m²) nemají minimum na každý kus – 50 Kč platí na celou položku
SMALL_AREA = 0.05


def round_kc(x: float) -> float:
    """Zaokrouhlení na celé koruny (0,50 nahoru)."""
    return float(Decimal(str(round(x, 6))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

# Interní ID "systémových" úkonů, které se odvozují z ceny materiálu
ID_CUTTING = -2
ID_IRREGULAR = 0
ID_TEMPERING = -1

EDGE_BALANCE_NAME = "Dorovnání opracování hran"


@dataclass
class GlassMaterial:
    material_category: str
    material: str
    thickness: float
    material_price_m2: float
    cutting_price_m2: float
    irregular_shape_price_m2: float
    tempered_price_m2: float
    material_order: int = 999
    id: int = 0
    color: str | None = None

    @property
    def is_conex(self) -> bool:
        return "CONEX" in self.material.upper().strip()


@dataclass
class GlassOperation:
    operation: str
    unit: str
    price_per_unit: float
    id: int = 0
    color: str | None = None
    sort_order: int = 0

    @property
    def is_edge(self) -> bool:
        """Úkony účtované po milimetrech (hrany) – pro ně platí min. cena 50 Kč."""
        return self.unit.strip().lower() == "mm"


@dataclass(eq=False)
class OrderOperation:
    operation: GlassOperation
    size: float
    price: float
    is_final_price: bool
    parent: "OrderMaterial | None" = None
    is_edge_balance: bool = False
    side: str | None = None  # "A"–"D" u úkonů hrany zadaných přes kresbu skla

    @property
    def total(self) -> float:
        if self.is_final_price:
            return self.price
        return self.operation.price_per_unit * self.size

    @property
    def unit(self) -> str:
        return self.operation.unit

    def copy(self) -> "OrderOperation":
        return OrderOperation(self.operation, self.size, self.price, self.is_final_price,
                              self.parent, self.is_edge_balance, self.side)


@dataclass(eq=False)
class OrderMaterial:
    """Jeden kus (vrstva) skla. Rozměry stran jsou v metrech, plocha v m²."""
    glass_material: GlassMaterial
    size: float
    count: int = 1
    side_a: float = 0.0
    side_b: float = 0.0
    side_c: float = 0.0
    side_d: float = 0.0
    possible_operations: list[OrderOperation] = field(default_factory=list)
    glass_operations: list[OrderOperation] = field(default_factory=list)
    geom: ShapeGeom | None = None      # tvar skla (obdélník, lichoběžník, vlastní…)
    billing: str = "bbox"              # u tvarů: "bbox" = opsaný obdélník, "real" = skutečná plocha

    @classmethod
    def create(cls, material: GlassMaterial, catalogue: Iterable[GlassOperation], size: float,
               sides: tuple[float, float, float, float] | None = None,
               geom: ShapeGeom | None = None, billing: str = "bbox") -> "OrderMaterial":
        om = cls(material, size)
        if sides:
            om.side_a, om.side_b, om.side_c, om.side_d = sides
            if geom is None:  # obdélník zadaný stranami
                w, h = sides[0] * 100, sides[1] * 100
                geom = polygon("Obdélník", [(0, 0), (w, 0), (w, h), (0, h)])
        if geom is not None:
            om.geom, om.billing = geom, billing
            _, _, bw, bh = geom.bbox
            om.side_a = om.side_c = bw / 100
            om.side_b = om.side_d = bh / 100
        om.possible_operations = om._material_operations()
        for op in catalogue:
            om.possible_operations.append(
                OrderOperation(op, size, op.price_per_unit, is_final_price=False, parent=om))
        return om

    # -- odvozené úkony z ceny materiálu ------------------------------------
    def _material_operations(self) -> list[OrderOperation]:
        m, s = self.glass_material, self.size
        ops = []
        cut = GlassOperation("Řezání skla", "m2", m.cutting_price_m2, ID_CUTTING)
        # řezání má minimální cenu 50 Kč (u malých kusů platí jen minimum na celou položku)
        cut_price = cut.price_per_unit * s
        if s > SMALL_AREA + 1e-12:
            cut_price = max(cut_price, MIN_PRICE)
        ops.append(OrderOperation(cut, s, cut_price, True, self))
        irr = GlassOperation("Nepravidelný tvar", "m2", m.irregular_shape_price_m2, ID_IRREGULAR)
        ops.append(OrderOperation(irr, s, irr.price_per_unit * s, True, self))
        if m.tempered_price_m2 > 0:
            tmp = GlassOperation("Kalení skla", "m2", m.tempered_price_m2, ID_TEMPERING)
            ops.append(OrderOperation(tmp, s, m.tempered_price_m2 * s, True, self))
        return ops

    # -- popisky ------------------------------------------------------------
    @property
    def has_sides(self) -> bool:
        return self.geom is not None or self.side_a != 0

    @property
    def is_shape(self) -> bool:
        """Jiný tvar než obdélník."""
        return self.geom is not None and self.geom.name != "Obdélník"

    @property
    def side_label(self) -> str:
        dims = f"{_fmt_num(self.side_a * 100)} × {_fmt_num(self.side_b * 100)}"
        return f"{self.geom.name} {dims}" if self.is_shape else dims

    @property
    def is_small(self) -> bool:
        """Kus do 0,05 m² – minimum 50 Kč se nepočítá za kus, ale za celou položku."""
        return self.size <= SMALL_AREA + 1e-12

    @property
    def real_area(self) -> float:
        """Skutečná plocha tvaru v m² (u obdélníku = plocha)."""
        return self.geom.area / 10000 if self.geom is not None else self.size

    # -- ceny ---------------------------------------------------------------
    @property
    def price_material(self) -> float:
        return self.size * self.glass_material.material_price_m2 * self.count

    @property
    def price_operations(self) -> float:
        return sum(o.total for o in self.glass_operations) * self.count

    @property
    def balance_price(self) -> float:
        """Dorovnání na minimální cenu 50 Kč za kus (malé kusy řeší minimum položky)."""
        base = self.price_material + self.price_operations
        if self.is_small or base / self.count >= MIN_PRICE:
            return 0.0
        return MIN_PRICE * self.count - base

    @property
    def final_price(self) -> float:
        base = self.price_material + self.price_operations
        if not self.is_small and base / self.count < MIN_PRICE:
            return MIN_PRICE * self.count
        return base

    @property
    def _min_edge_operation(self) -> float:
        if self.is_small:
            return 0.0
        edges = [o for o in self.glass_operations if o.unit == "mm"]
        if not edges:
            return 0.0
        total = sum(o.total for o in edges)
        return MIN_PRICE - total if total < MIN_PRICE else 0.0

    # -- úkony --------------------------------------------------------------
    def _rebalance_edges(self) -> None:
        for o in self.glass_operations:
            if o.is_edge_balance:
                self.glass_operations.remove(o)
                break
        missing = self._min_edge_operation
        if missing > 0:
            op = GlassOperation(EDGE_BALANCE_NAME, "ks", missing)
            self.glass_operations.append(OrderOperation(op, 1.0, missing, True, self, is_edge_balance=True))

    def add_operation(self, operation: OrderOperation) -> None:
        for o in self.glass_operations:
            if o.is_edge_balance:
                self.glass_operations.remove(o)
                break
        operation.parent = self
        self.glass_operations.append(operation)
        self._rebalance_edges()

    def delete_operation(self, operation: OrderOperation) -> None:
        for o in self.glass_operations:
            if o.is_edge_balance:
                self.glass_operations.remove(o)
                break
        if operation in self.glass_operations:
            self.glass_operations.remove(operation)
        self._rebalance_edges()

    def add_from_catalogue(self, possible: OrderOperation, quantity: float | None = None) -> None:
        """Přidá úkon z nabídky. Úkony s pevnou cenou se přidají rovnou, ostatní s množstvím.

        U materiálů CONEX se řezání účtuje dvakrát (stejně jako v původní aplikaci).
        """
        if possible.is_final_price:
            self.add_operation(possible.copy())
            if possible.operation.id == ID_CUTTING and self.glass_material.is_conex:
                self.add_operation(possible.copy())
            return
        if not quantity:
            return
        op = possible.copy()
        op.size = quantity
        self.add_operation(op)

    def find_operation_id(self, op_id: int) -> OrderOperation | None:
        return next((o for o in self.glass_operations
                     if o.operation.id == op_id and not o.is_edge_balance), None)

    # -- hrany po stranách (původní okno "HranoHrátky") ----------------------
    @property
    def SIDES(self) -> tuple[str, ...]:
        if self.geom is not None:
            return tuple(s.label for s in self.geom.sides)
        return ("A", "B", "C", "D")

    def side_length_mm(self, side: str) -> float:
        if self.geom is not None:
            return next(s.length for s in self.geom.sides if s.label == side) * 10.0
        return {"A": self.side_a, "B": self.side_b, "C": self.side_c, "D": self.side_d}[side] * 1000.0

    def edge_catalogue(self) -> list[GlassOperation]:
        return [o.operation for o in self.possible_operations if o.operation.is_edge and o.operation.id > 0]

    def side_operation_id(self, edge_index: int, side: str) -> int:
        n = max(len(self.edge_catalogue()), 1)
        return -100 - (self.SIDES.index(side) * n + edge_index)

    def side_operation(self, edge: GlassOperation, side: str) -> OrderOperation | None:
        return next((o for o in self.glass_operations
                     if o.side == side and o.operation.operation == f"{edge.operation} strana {side}"), None)

    def set_side_operation(self, edge: GlassOperation, side: str, enabled: bool) -> None:
        current = self.side_operation(edge, side)
        if enabled and current is None:
            length = self.side_length_mm(side)
            idx = self.edge_catalogue().index(edge) if edge in self.edge_catalogue() else 0
            op = GlassOperation(f"{edge.operation} strana {side}", edge.unit, edge.price_per_unit,
                                self.side_operation_id(idx, side))
            self.add_operation(OrderOperation(op, length, length * edge.price_per_unit, True, self, side=side))
        elif not enabled and current is not None:
            self.delete_operation(current)

    def lit_sides(self) -> set[str]:
        return {o.side for o in self.glass_operations if o.side}

    def change_material(self, material: GlassMaterial) -> None:
        """Záměna materiálu – přepočítá řezání/nepravidelný tvar/kalení u již přidaných úkonů."""
        catalogue_ops = [o for o in self.possible_operations if o.operation.id > 0]
        self.glass_material = material
        self.possible_operations = self._material_operations() + catalogue_ops
        derived = {o.operation.id: o for o in self.possible_operations
                   if o.operation.id in (ID_CUTTING, ID_IRREGULAR, ID_TEMPERING)}
        for op in list(self.glass_operations):
            if op.is_edge_balance or op.operation.id not in derived:
                continue
            new = derived[op.operation.id]
            op.price = new.price
            op.operation = new.operation
        self._rebalance_edges()


@dataclass
class Layer:
    """Řádek ceníku práce na vrstvených sklech (plocha m² → cena Kč/m²)."""
    mat_size: float
    mat_price: float
    id: int = 0
    color: str | None = None


def layer_price_for(layers: list[Layer], size: float) -> float:
    """Najde cenu pro nejbližší plochu z ceníku (stejně jako původní GiveMeValue)."""
    if not layers:
        return 0.0
    ordered = sorted(layers, key=lambda x: x.mat_size, reverse=True)
    best, best_diff = ordered[0], float("inf")
    for layer in ordered:
        diff = abs(layer.mat_size - size)
        if best_diff > diff:
            best, best_diff = layer, diff
    return best.mat_price


@dataclass(eq=False)
class OrderMaterialList:
    """Položka zakázky: první vrstva + případné další vrstvy, násobené počtem kusů."""
    layers_pricelist: list[Layer]
    dph_value: float = 21.0
    order_count: int = 1
    items: list[OrderMaterial] = field(default_factory=list)
    color: str | None = None   # klíč z colors.ITEM_COLORS – podbarvení položky

    def __len__(self) -> int:
        return len(self.items)

    @property
    def first(self) -> OrderMaterial:
        return self.items[0]

    @property
    def layer_price(self) -> float:
        if len(self.items) > 1:
            s = self.items[0].size
            return (len(self.items) - 1) * layer_price_for(self.layers_pricelist, s) * self.order_count * s
        return 0.0

    @property
    def price_material(self) -> float:
        return sum(i.price_material * self.order_count for i in self.items)

    @property
    def price_operations(self) -> float:
        return sum(i.price_operations * self.order_count for i in self.items)

    @property
    def is_small(self) -> bool:
        """Kusy do 0,05 m²: minimum 50 Kč platí na celou položku (všechny kusy dohromady)."""
        return bool(self.items) and self.first.is_small

    @property
    def area_piece(self) -> float:
        """Plocha jednoho kusu (m²)."""
        return self.first.size if self.items else 0.0

    @property
    def area_total(self) -> float:
        """Plocha všech kusů položky (m²)."""
        return self.area_piece * self.order_count

    @property
    def computed_total(self) -> float:
        """Spočítaná cena bez minima na položku."""
        return sum(i.final_price for i in self.items) * self.order_count + self.layer_price

    @property
    def item_minimum(self) -> float:
        """Dorovnání malých kusů na 50 Kč za celou položku."""
        if not self.is_small:
            return 0.0
        return max(0.0, MIN_PRICE - self.computed_total)

    @property
    def balance_price(self) -> float:
        return sum(i.balance_price * self.order_count for i in self.items) + self.item_minimum

    @property
    def total(self) -> float:
        """Cena bez DPH (GetAllPrice)."""
        return self.computed_total + self.item_minimum

    @property
    def dph(self) -> float:
        return self.total * self.dph_value / 100.0

    @property
    def total_with_dph(self) -> float:
        return self.total + self.dph

    def new_layer(self, material: GlassMaterial, catalogue: Iterable[GlassOperation]) -> OrderMaterial:
        f = self.first
        if f.geom is not None:
            om = OrderMaterial.create(material, catalogue, f.size, geom=f.geom, billing=f.billing)
        else:
            om = OrderMaterial.create(material, catalogue, f.size, (f.side_a, f.side_b, f.side_c, f.side_d))
        self.items.append(om)
        return om


@dataclass
class Order:
    """Celá zakázka (objednávka) – seznam položek a sazba DPH."""
    lists: list[OrderMaterialList] = field(default_factory=list)
    dph_value: float = 21.0

    def set_dph(self, value: float) -> None:
        self.dph_value = value
        for l in self.lists:
            l.dph_value = value

    def add(self, lst: OrderMaterialList) -> None:
        lst.dph_value = self.dph_value
        self.lists.append(lst)

    def remove_item(self, item: OrderMaterial) -> None:
        for lst in list(self.lists):
            if item in lst.items:
                lst.items.remove(item)
                if not lst.items:
                    self.lists.remove(lst)
                return

    def clear(self) -> None:
        self.lists.clear()

    @property
    def total_exact(self) -> float:
        """Cena bez DPH přesně (nezaokrouhlená)."""
        return sum(l.total for l in self.lists)

    @property
    def total(self) -> float:
        """Cena bez DPH zaokrouhlená na celé koruny – z ní se počítá DPH."""
        return round_kc(self.total_exact)

    @property
    def dph(self) -> float:
        return round(self.total * self.dph_value / 100.0, 2)

    @property
    def total_with_dph(self) -> float:
        return self.total + self.dph

    @property
    def dph_exact(self) -> float:
        return self.total_exact * self.dph_value / 100.0

    @property
    def total_with_dph_exact(self) -> float:
        """Cena s DPH spočítaná z nezaokrouhlené ceny."""
        return self.total_exact + self.dph_exact


# ---------------------------------------------------------------------------
# Kalkulačka kruhu / elipsy (rozměry v cm)
# ---------------------------------------------------------------------------


@dataclass
class CircleCalc:
    diameter: float = 0.0      # průměr vodorovně (cm)
    diameter2: float = 0.0     # průměr svisle (cm)
    space: float = 2.0         # přídavek na řezání z každé strany (cm)

    @property
    def inside_area(self) -> float:          # m² – šedá plocha (kruh/elipsa)
        return math.pi * (self.diameter / 2 * (self.diameter2 / 2)) / 10000

    @property
    def outside_area(self) -> float:         # m² – kruh/elipsa včetně přídavku
        return math.pi * ((self.diameter + 2 * self.space) / 2) * ((self.diameter2 + 2 * self.space) / 2) / 10000

    @property
    def square_area(self) -> float:          # m² – opsaný obdélník s přídavkem
        return (self.diameter + 2 * self.space) * (self.diameter2 + 2 * self.space) / 10000

    @property
    def circumference(self) -> float:        # cm – obvod kruhu/elipsy
        d, d2 = self.diameter, self.diameter2
        if d == d2:
            return math.pi * d
        return math.pi / 2 * (d / 2 + d2 / 2 + math.sqrt(2 * (d / 2 * d / 2 + d2 / 2 * d2 / 2)))


def _fmt_num(x: float) -> str:
    r = round(x, 2)
    return str(int(r)) if r == int(r) else f"{r:g}".replace(".", ",")


def quantity_from_input(unit: str, value: float) -> float:
    """Úkony v mm se zadávají v cm (jako v originále) → převod na mm."""
    return value * 10.0 if unit.strip().upper() == "MM" else value


def input_unit(unit: str) -> str:
    return "cm" if unit.strip().upper() == "MM" else unit


def parse_number(text: str) -> float | None:
    """Přijme desetinnou čárku i tečku. Prázdný/neplatný vstup → None."""
    t = text.strip().replace(" ", "").replace(",", ".")
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def money(x: float) -> str:
    s = f"{x:,.2f}".replace(",", " ").replace(".", ",")
    return f"{s} Kč"


def num(x: float, digits: int = 2) -> str:
    r = round(x, digits)
    if r == int(r):
        return str(int(r))
    return f"{r:.{digits}f}".rstrip("0").replace(".", ",")
