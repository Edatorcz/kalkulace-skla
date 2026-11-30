"""Uložení zakázky do JSON a zpětné načtení (pro úpravu vystaveného zakázkového listu)."""
from __future__ import annotations

from dataclasses import asdict
from typing import Iterable

from .domain import (GlassMaterial, GlassOperation, Layer, Order, OrderMaterial, OrderMaterialList,
                     OrderOperation)
from .shapes import ShapeGeom, Side

VERSION = 1


def _geom_to(g: ShapeGeom | None):
    if g is None:
        return None
    return {"name": g.name, "sides": [{"label": s.label, "points": [list(p) for p in s.points], "arc": s.arc}
                                      for s in g.sides]}


def _geom_from(d) -> ShapeGeom | None:
    if not d:
        return None
    return ShapeGeom(d["name"], [Side(s["label"], [tuple(p) for p in s["points"]], s.get("arc", False))
                                 for s in d["sides"]])


def _op_to(o: OrderOperation) -> dict:
    return {"operation": asdict(o.operation), "size": o.size, "price": o.price, "final": o.is_final_price,
            "balance": o.is_edge_balance, "side": o.side}


def order_to_dict(order: Order) -> dict:
    return {
        "version": VERSION,
        "dph": order.dph_value,
        "lists": [{
            "count": l.order_count,
            "color": l.color,
            "items": [{
                "material": asdict(it.glass_material),
                "size": it.size,
                "count": it.count,
                "sides": [it.side_a, it.side_b, it.side_c, it.side_d],
                "geom": _geom_to(it.geom),
                "billing": it.billing,
                "operations": [_op_to(o) for o in it.glass_operations],
            } for it in l.items],
        } for l in order.lists],
    }


def order_from_dict(data: dict, catalogue: Iterable[GlassOperation], layers: list[Layer]) -> Order:
    """Sestaví zakázku zpět. Ceny materiálů a úkonů zůstávají takové, jaké byly na listu."""
    catalogue = list(catalogue)
    order = Order(dph_value=data.get("dph", 21.0))
    for ld in data.get("lists", []):
        lst = OrderMaterialList(layers, order_count=ld.get("count", 1), color=ld.get("color"))
        for d in ld.get("items", []):
            mat = GlassMaterial(**d["material"])
            geom = _geom_from(d.get("geom"))
            sides = tuple(d.get("sides") or (0, 0, 0, 0))
            if geom is not None:
                item = OrderMaterial.create(mat, catalogue, d["size"], geom=geom, billing=d.get("billing", "bbox"))
            elif sides[0]:
                item = OrderMaterial.create(mat, catalogue, d["size"], sides)
            else:
                item = OrderMaterial.create(mat, catalogue, d["size"])
            item.count = d.get("count", 1)
            item.glass_operations = [
                OrderOperation(GlassOperation(**o["operation"]), o["size"], o["price"], o["final"], item,
                               o.get("balance", False), o.get("side"))
                for o in d.get("operations", [])]
            lst.items.append(item)
        if lst.items:
            order.add(lst)
    order.set_dph(order.dph_value)
    return order
