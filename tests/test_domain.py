"""Testy výpočtů – hodnoty odpovídají vzorcům z původní C# aplikace."""
import math
import pytest

from sklova.domain import (GlassMaterial, GlassOperation, Layer, Order, OrderMaterial,
                           OrderMaterialList, CircleCalc, layer_price_for, quantity_from_input,
                           EDGE_BALANCE_NAME, parse_number)

CLEAR4 = GlassMaterial("Sklo čiré", "Sklo čiré", 4, 550, 100, 200, 640, 3, id=3)
CONEX4 = GlassMaterial("Čirý CONEX", "Čirý CONEX", 4, 2112, 100, 400, 0, 9, id=8)
GRIND = GlassOperation("Broušená hrana", "mm", 0.1, 1)
DRILL = GlassOperation("Vrtání otvoru 5-10 mm", "ks", 30, 3)
CATALOGUE = [GRIND, DRILL]
LAYERS = [Layer(s, p, i) for i, (s, p) in enumerate(
    [(0.03, 100000), (0.04, 3820), (0.1, 2476), (0.5, 1523), (0.6, 1294), (1, 662)])]


def item(material=CLEAR4, size=0.5, sides=None):
    return OrderMaterial.create(material, CATALOGUE, size, sides)


def possible(om, name):
    return next(o for o in om.possible_operations if o.operation.operation == name)


def test_possible_operations_derived_from_material():
    om = item()
    names = [o.operation.operation for o in om.possible_operations]
    assert names == ["Řezání skla", "Nepravidelný tvar", "Kalení skla", "Broušená hrana", "Vrtání otvoru 5-10 mm"]
    assert possible(om, "Řezání skla").total == 50          # 100 * 0.5
    assert possible(om, "Kalení skla").total == 320         # 640 * 0.5
    assert "Kalení skla" not in [o.operation.operation for o in item(CONEX4).possible_operations]


def test_cutting_minimum_50():
    om = item(size=0.1)
    assert possible(om, "Řezání skla").total == 50          # 10 Kč → min 50


def test_prices_and_minimum_per_piece():
    om = item(size=0.06)                       # nad 0,05 m² → minimum 50 Kč za každý kus
    assert om.price_material == pytest.approx(33)
    assert om.final_price == 50 and om.balance_price == pytest.approx(17)
    om.add_from_catalogue(possible(om, "Řezání skla"))
    assert om.price_operations == 50
    assert om.final_price == pytest.approx(83) and om.balance_price == 0


def test_small_pieces_minimum_per_item():
    """Kusy do 0,05 m²: 50 Kč na celou položku, ne na kus (10 ks 5×5 cm = 50 Kč, spočteno 13,75)."""
    om = item(size=0.0025)
    lst = OrderMaterialList(LAYERS, items=[om], order_count=10)
    assert lst.is_small and lst.computed_total == pytest.approx(13.75)
    assert lst.total == 50 and lst.item_minimum == pytest.approx(36.25)
    assert lst.area_piece == 0.0025 and lst.area_total == pytest.approx(0.025)
    # řezání ani hrany nemají u malých kusů minimum na kus
    om.add_from_catalogue(possible(om, "Řezání skla"))
    assert om.price_operations == pytest.approx(0.25)
    om.add_from_catalogue(possible(om, "Broušená hrana"), 100)
    assert not any(o.is_edge_balance for o in om.glass_operations)
    big = OrderMaterialList(LAYERS, items=[item(size=0.2)], order_count=10)
    assert big.total == pytest.approx(10 * 110) and big.item_minimum == 0
    assert OrderMaterialList(LAYERS, items=[item(size=0.05)], order_count=1).is_small   # hranice patří k malým


def test_rounding_net_then_dph():
    from sklova.domain import round_kc
    assert round_kc(1234.5) == 1235 and round_kc(1234.49) == 1234 and round_kc(2.675) == 3
    o = Order(dph_value=21)
    o.add(OrderMaterialList(LAYERS, items=[item(size=0.2345)]))   # 128,975 Kč
    assert o.total_exact == pytest.approx(128.975) and o.total == 129
    assert o.dph == pytest.approx(27.09) and o.total_with_dph == pytest.approx(156.09)
    assert o.total_with_dph_exact == pytest.approx(128.975 * 1.21)


def test_count_multiplies():
    om = item()
    om.add_from_catalogue(possible(om, "Řezání skla"))
    om.count = 3
    assert om.final_price == pytest.approx((275 + 50) * 3)


def test_quantity_operation_and_mm_input():
    om = item()
    om.add_from_catalogue(possible(om, "Vrtání otvoru 5-10 mm"), 2)
    assert om.price_operations == 60
    assert quantity_from_input("mm", 100) == 1000
    om.add_from_catalogue(possible(om, "Broušená hrana"), quantity_from_input("mm", 100))
    assert om.price_operations == pytest.approx(160)
    assert not any(o.is_edge_balance for o in om.glass_operations)


def test_edge_minimum_balance():
    om = item()
    om.add_from_catalogue(possible(om, "Broušená hrana"), 200)   # 20 Kč
    bal = [o for o in om.glass_operations if o.is_edge_balance]
    assert len(bal) == 1 and bal[0].total == pytest.approx(30)
    assert bal[0].operation.operation == EDGE_BALANCE_NAME
    om.add_from_catalogue(possible(om, "Broušená hrana"), 400)   # +40 → 60 Kč
    assert not any(o.is_edge_balance for o in om.glass_operations)
    om.delete_operation(om.glass_operations[-1])
    assert sum(o.is_edge_balance for o in om.glass_operations) == 1


def test_conex_cutting_counted_twice():
    om = item(CONEX4)
    om.add_from_catalogue(possible(om, "Řezání skla"))
    assert [o.operation.operation for o in om.glass_operations] == ["Řezání skla", "Řezání skla"]


def test_side_operations():
    om = item(size=0.5, sides=(1.0, 0.5, 1.0, 0.5))
    om.set_side_operation(GRIND, "A", True)
    a = om.side_operation(GRIND, "A")
    assert a.size == 1000 and a.total == pytest.approx(100)
    om.set_side_operation(GRIND, "B", True)
    assert om.lit_sides() == {"A", "B"}
    om.set_side_operation(GRIND, "A", False)
    assert om.lit_sides() == {"B"}
    assert om.price_operations == pytest.approx(50)


def test_change_material_recalculates_derived():
    om = item()
    om.add_from_catalogue(possible(om, "Nepravidelný tvar"))
    om.add_from_catalogue(possible(om, "Broušená hrana"), 100)   # balance 40
    om.change_material(CONEX4)
    irr = om.find_operation_id(0)
    assert irr.total == pytest.approx(400 * 0.5)
    bal = [o for o in om.glass_operations if o.is_edge_balance]
    assert bal[0].total == pytest.approx(40)
    assert om.glass_material is CONEX4


def test_layers_price():
    assert layer_price_for(LAYERS, 0.5) == 1523
    assert layer_price_for(LAYERS, 0.55) in (1523, 1294)
    assert layer_price_for(LAYERS, 5) == 662
    lst = OrderMaterialList(LAYERS)
    lst.items.append(item())
    lst.new_layer(CLEAR4, CATALOGUE)
    lst.order_count = 2
    assert lst.layer_price == pytest.approx(1 * 1523 * 2 * 0.5)
    assert lst.total == pytest.approx(275 * 2 * 2 + 1523)


def test_order_totals_and_dph():
    o = Order(dph_value=21)
    lst = OrderMaterialList(LAYERS); lst.items.append(item()); o.add(lst)
    assert o.total == 275 and o.dph == pytest.approx(57.75) and o.total_with_dph == pytest.approx(332.75)
    o.set_dph(12)
    assert o.dph == pytest.approx(33)
    o.remove_item(lst.items[0])
    assert o.lists == []


def test_circle():
    c = CircleCalc(100, 100, 2)
    assert c.inside_area == pytest.approx(math.pi * 0.25)
    assert c.outside_area == pytest.approx(math.pi * 52 * 52 / 10000)
    assert c.square_area == pytest.approx(1.0816)
    assert c.circumference == pytest.approx(math.pi * 100)
    e = CircleCalc(100, 50, 0)
    assert e.circumference == pytest.approx(math.pi / 2 * (50 + 25 + math.sqrt(2 * (2500 + 625))))


def test_parse_number():
    assert parse_number("1,5") == 1.5 and parse_number("2.25") == 2.25
    assert parse_number("") is None and parse_number("x") is None


# -- tvary -------------------------------------------------------------------
from sklova.shapes import build, custom


def test_shape_areas():
    assert build("rect", {"w": 100, "h": 50}).area == pytest.approx(5000)
    assert build("trapezoid", {"a": 100, "b": 60, "h": 50}).area == pytest.approx(4000)
    assert build("rtrapezoid", {"a": 100, "b": 60, "h": 50}).area == pytest.approx(4000)
    assert build("cut", {"w": 100, "h": 60, "cx": 20, "cy": 20}).area == pytest.approx(6000 - 200)
    t = build("triangle", {"a": 3, "b": 4, "c": 5})
    assert t.error == ""  # 3-4-5 je pravoúhlý
    assert build("triangle", {"a": 30, "b": 40, "c": 50}).area == pytest.approx(600)
    assert build("ellipse", {"w": 100, "h": 100}).area == pytest.approx(math.pi * 2500, rel=1e-4)
    arch = build("arch", {"w": 80, "hs": 100, "ha": 40})       # půlkruh nahoře
    assert arch.area == pytest.approx(8000 + math.pi * 1600 / 2, rel=1e-4)
    assert arch.sides[2].length == pytest.approx(math.pi * 40, rel=1e-4)
    assert arch.bbox[2:] == pytest.approx((80, 140))


def test_shape_errors():
    assert build("triangle", {"a": 10, "b": 1, "c": 1}).error
    assert build("cut", {"w": 100, "h": 60, "cx": 120, "cy": 20}).error
    assert custom([(0, 0), (10, 0), (0, 10), (10, 10)]).error        # kříží se
    assert custom([(0, 0), (10, 0)]).error


def test_shape_item_billing_and_edges():
    g = build("rtrapezoid", {"a": 100, "b": 60, "h": 50})
    om = OrderMaterial.create(CLEAR4, CATALOGUE, 0.5, geom=g, billing="bbox")
    assert om.SIDES == ("A", "B", "C", "D")
    assert om.side_length_mm("B") == pytest.approx(math.hypot(40, 50) * 10)
    assert om.real_area == pytest.approx(0.4) and om.price_material == pytest.approx(275)
    assert om.side_label.startswith("Šikmý lichoběžník")
    om.set_side_operation(GRIND, "B", True)
    assert om.lit_sides() == {"B"}
    # vrstva převezme tvar
    lst = OrderMaterialList(LAYERS); lst.items.append(om)
    layer = lst.new_layer(CLEAR4, CATALOGUE)
    assert layer.geom is g and layer.size == 0.5
    # pětiúhelník má 5 stran
    five = OrderMaterial.create(CLEAR4, CATALOGUE, 0.58, geom=build("cut", {"w": 100, "h": 60, "cx": 20, "cy": 20}))
    assert five.SIDES == ("A", "B", "C", "D", "E")


# -- uložení a úprava zakázkových listů -----------------------------------------
import json
from sklova.storage import order_from_dict, order_to_dict


def _sample_order():
    o = Order(dph_value=12)
    g = build("arch", {"w": 80, "hs": 100, "ha": 20})
    a = OrderMaterial.create(CLEAR4, CATALOGUE, 0.96, geom=g, billing="bbox")
    a.add_from_catalogue(possible(a, "Nepravidelný tvar"))
    a.set_side_operation(GRIND, "C", True)
    l1 = OrderMaterialList(LAYERS, color="blue", order_count=2); l1.items.append(a); o.add(l1)
    b = item(size=0.04)
    b.add_from_catalogue(possible(b, "Broušená hrana"), 100)       # vznikne dorovnání hran
    l2 = OrderMaterialList(LAYERS); l2.items.append(b); l2.new_layer(CONEX4, CATALOGUE); o.add(l2)
    o.set_dph(12)
    return o


def test_order_roundtrip_keeps_prices():
    o = _sample_order()
    data = json.loads(json.dumps(order_to_dict(o)))      # musí jít přes JSON
    r = order_from_dict(data, CATALOGUE, LAYERS)
    assert r.total == pytest.approx(o.total) and r.total_with_dph == pytest.approx(o.total_with_dph)
    assert r.dph_value == 12 and r.lists[0].color == "blue" and r.lists[0].order_count == 2
    ra = r.lists[0].first
    assert ra.geom.name == "Oblouk nahoře" and ra.lit_sides() == {"C"}
    assert [x.operation.operation for x in ra.glass_operations] == \
        [x.operation.operation for x in o.lists[0].first.glass_operations]
    assert len(r.lists[1].items) == 2 and r.lists[1].layer_price == pytest.approx(o.lists[1].layer_price)
    # po načtení jde dál upravovat – přidání úkonu přepočítá dorovnání hran
    rb = r.lists[1].first
    rb.add_from_catalogue(possible(rb, "Broušená hrana"), 400)
    assert not any(x.is_edge_balance for x in rb.glass_operations)


def test_history_records(tmp_path):
    from sklova.config import Settings
    from sklova.history import forget, list_orders
    from sklova.pdf_export import LANDSCAPE, export_order
    s = Settings(tmp_path / "db", tmp_path / "Zakázkové Listy", True, True, False, "Test", tmp_path / "c.ini")
    o = _sample_order()
    p1 = export_order(o, s)
    p2 = export_order(o, s, LANDSCAPE)
    assert (p1.stem, p2.stem) == ("1", "2")
    recs = list_orders(s)
    assert [r.number for r in recs] == ["2", "1"] or {r.number for r in recs} == {"1", "2"}
    r1 = next(r for r in recs if r.number == "1")
    assert r1.editable and r1.total_with_dph == pytest.approx(round(o.total_with_dph, 2))
    # úprava listu č. 1 – přepíše se pod stejným číslem
    edited = order_from_dict(r1.data, CATALOGUE, LAYERS)
    edited.lists[0].order_count = 5
    p = export_order(edited, s, r1.orientation, r1.path)
    assert p == r1.path
    r1b = next(r for r in list_orders(s) if r.number == "1")
    assert r1b.total > r1.total and r1b.created == r1.created
    # list bez záznamu (starší verze) je vidět, ale nejde upravit
    (p.parent / "7.pdf").write_bytes(p.read_bytes())
    old = next(r for r in list_orders(s) if r.number == "7")
    assert not old.editable and old.total is None
    p.unlink(); forget(r1b)
    assert "1" not in {r.number for r in list_orders(s)}


def test_db_migration_colors_and_reorder(tmp_path):
    import sqlite3
    from sklova.database import Database
    p = tmp_path / "old.db"
    con = sqlite3.connect(p)   # databáze ve tvaru ze starší verze (bez barev a pořadí úkonů)
    con.executescript("""
      CREATE TABLE Operation(ID INTEGER PRIMARY KEY AUTOINCREMENT, Operation TEXT, Unit TEXT, Price_Per_Unit REAL);
      INSERT INTO Operation(Operation,Unit,Price_Per_Unit) VALUES ('A','ks',1),('B','ks',2),('C','ks',3);""")
    con.commit(); con.close()
    db = Database(p)
    assert [o.operation for o in db.operations()] == ["A", "B", "C"]
    ids = [o.id for o in db.operations()]
    db.reorder("Operation", [ids[2], ids[0], ids[1]])
    db.set_color("Operation", ids[2], "green")
    ops = db.operations()
    assert [o.operation for o in ops] == ["C", "A", "B"] and ops[0].color == "green"
    db.add_operation(GlassOperation("D", "ks", 4))
    assert db.operations()[-1].operation == "D"


def test_transfer_export_import(tmp_path):
    import shutil
    from pathlib import Path
    from sklova.config import Settings
    from sklova.database import Database
    from sklova.history import list_orders
    from sklova.pdf_export import export_order
    from sklova.transfer import CHANGED, NEW, SAME, apply_import, export_package, read_package
    src_db = Path(__file__).resolve().parent.parent / "data" / "sklova.db"
    # odesílatel
    a_dir, b_dir = tmp_path / "A", tmp_path / "B"
    for d in (a_dir, b_dir):
        d.mkdir(); shutil.copy(src_db, d / "db.sqlite")
        (d / "c.ini").write_text("[app]\n; komentář\nLocation = Firma " + d.name + "\n", encoding="utf-8")
    sa = Settings(a_dir / "db.sqlite", a_dir / "listy", True, True, False, "Firma A", a_dir / "c.ini")
    sb = Settings(b_dir / "db.sqlite", b_dir / "listy", True, True, False, "Firma B", b_dir / "c.ini")
    dba, dbb = Database(sa.database_source), Database(sb.database_source)
    m = dba.materials()[3]; m.material_price_m2 = 999; m.color = "blue"; dba.update_material(m)
    dba.add_material(GlassMaterial("Nové", "Úplně nové sklo", 5, 1234, 100, 200, 0))
    dba.add_dph(15)
    export_order(_sample_order(), sa)
    pkg_path = tmp_path / "data.sklova"
    counts = export_package(pkg_path, dba, sa, current=_sample_order())
    assert counts["orders"] == 1 and counts["current_order"] == 1
    # příjemce – už má list č. 1
    export_order(_sample_order(), sb)
    pkg = read_package(pkg_path, dbb, sb, "portrait", has_current_order=False)
    mats = pkg.group("materials")
    changed = [i for i in mats if i.status == CHANGED]
    new = [i for i in mats if i.status == NEW]
    assert len(changed) == 1 and "550 → 999" in changed[0].detail and "barva" in changed[0].detail
    assert len(new) == 1 and new[0].payload.material == "Úplně nové sklo"
    assert all(i.status == SAME for i in pkg.group("operations"))
    assert [i.title for i in pkg.group("dph") if i.status == NEW] == ["15 %"]
    sett = {i.title: i for i in pkg.group("settings")}
    assert sett["Text v hlavičce zakázkového listu"].status == CHANGED
    # vybrat: nový materiál, DPH, list, nastavení hlavičky – změnu ceny NE
    chosen = new + [i for i in pkg.group("dph") if i.status == NEW] + pkg.group("orders") + \
        [sett["Text v hlavičce zakázkového listu"]] + pkg.group("current_order")
    res = apply_import(pkg, chosen, dbb, sb)
    names = [x.material for x in dbb.materials()]
    assert "Úplně nové sklo" in names
    assert dbb.materials()[3].material_price_m2 != 999          # změnu jsme nevybrali
    assert 15 in dbb.dph_values()
    assert "Location = Firma A" in (b_dir / "c.ini").read_text(encoding="utf-8")
    assert "; komentář" in (b_dir / "c.ini").read_text(encoding="utf-8")
    nums = sorted(r.number for r in list_orders(sb))
    assert nums == ["1", "1"] and res.orders == 1 and res.orders_folder.name.startswith("Importováno")
    assert res.current_order is not None
    # teď i změnu ceny
    pkg2 = read_package(pkg_path, dbb, sb, "portrait")
    ch = [i for i in pkg2.group("materials") if i.status == CHANGED]
    apply_import(pkg2, ch, dbb, sb)
    assert any(x.material_price_m2 == 999 and x.color == "blue" for x in dbb.materials())
    assert all(i.status == SAME for i in read_package(pkg_path, dbb, sb, "portrait").group("materials"))


def test_drafts_save_load_rename_delete(tmp_path, monkeypatch):
    from sklova import drafts
    monkeypatch.setattr(drafts, "user_dir", lambda: tmp_path)
    o = _sample_order()
    did = drafts.save_draft(o, "Novák – kuchyň")
    d = drafts.load_draft(did)
    assert d.name == "Novák – kuchyň" and d.pieces == 4 and d.positions == 2
    assert d.total_with_dph == pytest.approx(round(o.total_with_dph, 2))
    r = order_from_dict(d.data, CATALOGUE, LAYERS)
    assert drafts.snapshot(r) == drafts.snapshot(o)       # po načtení beze změn
    r.lists[0].order_count = 3
    assert drafts.snapshot(r) != drafts.snapshot(o)
    created = d.created
    drafts.save_draft(r, "Novák – kuchyň", did)            # přepsání zachová datum vytvoření
    assert drafts.load_draft(did).created == created and drafts.load_draft(did).pieces == 5
    drafts.save_draft(Order(), "Prázdná")
    assert [x.name for x in drafts.list_drafts()][0] == "Prázdná"
    drafts.rename_draft(did, "Novák – okna")
    assert drafts.load_draft(did).name == "Novák – okna"
    drafts.delete_draft(did)
    assert drafts.load_draft(did) is None and len(drafts.list_drafts()) == 1


def test_draft_tab_color(tmp_path, monkeypatch):
    from sklova import drafts
    monkeypatch.setattr(drafts, "user_dir", lambda: tmp_path)
    from sklova.domain import Order
    o = Order(dph_value=21)
    i = drafts.save_draft(o, "A", tab_color="blue")
    assert drafts.load_draft(i).color == "blue"
    drafts.set_draft_color(i, "none")
    assert drafts.load_draft(i).color is None
    drafts.set_draft_color(i, None)
    drafts.rename_draft(i, "B")
    d = drafts.load_draft(i)
    assert d.name == "B" and d.tab_color is None


def test_zoom_qss():
    from sklova.ui import theme
    theme.ZOOM = 1.5
    try:
        q = theme.qss()
        assert "font-size: 15pt" in q and "border: 1px" in q and "padding: 8px 18px" in q
    finally:
        theme.ZOOM = 1.0
    assert theme.step_zoom(1) == 1.1 and theme.step_zoom(0) == 1.0


def test_rounded_corners_and_arcs():
    import math
    from sklova.shapes import build, custom, corner_info
    g = build("rect", {"w": 100, "h": 50}, {0: 10, 1: 10, 2: 10, 3: 10})
    assert g.valid and g.name.endswith("zaoblenými rohy")
    assert abs(g.area - (5000 - (400 - 100 * math.pi))) < 1          # 4 rohy po čtvrtkruhu
    assert abs(g.perimeter - (300 - 80 + 20 * math.pi)) < 0.5
    assert [s.label for s in g.sides] == ["A", "B", "C", "D"]
    assert g.bbox[2:] == (100, 50)
    assert not build("rect", {"w": 100, "h": 50}, {1: 30, 2: 30}).valid   # strana B 50 < 30 + 30
    # oblouk nahoře: horní rohy u oblouku zaoblit nejdou
    assert [ok for _, _, ok in corner_info(build("arch", {"w": 80, "hs": 100, "ha": 20}))] == [True, True, False, False]
    sq = [(0, 0), (100, 0), (100, 50), (0, 50)]
    out = custom(sq, [0, 0, 10, 0]); inn = custom(sq, [0, 0, -10, 0])
    assert out.valid and inn.valid and out.bbox[3] == 60 and inn.bbox[3] == 50
    assert abs((out.area - 5000) - (5000 - inn.area)) < 1 and out.area > 5600
    semi = custom(sq, [0, 25, 0, 0])                                    # půlkruh na pravé straně
    assert abs(semi.area - (5000 + math.pi * 25 ** 2 / 2)) < 5
    assert custom(sq, [0, 0, 0, 0], [5, 5, 5, 5]).valid
    assert not custom(sq, [0, 0, 10, 0], [0, 0, 5, 0]).valid           # rádius vedle oblouku
    assert not custom([(0, 0), (100, 0), (0, 50), (100, 50)]).valid    # kříží se


def test_recovery_sessions(tmp_path):
    from sklova.recovery import Recovery
    a = Recovery(tmp_path); a.start()
    assert a.save([[{"name": "X", "dirty": True, "order": {"lists": [{}]}}]])
    assert not a.save([[{"name": "X", "dirty": True, "order": {"lists": [{}]}}]])   # beze změny nezapisuje
    b = Recovery(tmp_path)
    assert b.find_crashed() == []                 # relace A běží (drží zámek) → není spadlá
    # „pád“: soubor zůstal, zámek nikdo nedrží
    a._lock.unlock(); a._lock = None
    crashed = b.find_crashed()
    assert len(crashed) == 1 and crashed[0].unsaved[0]["name"] == "X"
    b.discard(crashed[0])
    assert b.find_crashed() == [] and list((tmp_path / "zahozené").glob("*.json"))
    c = Recovery(tmp_path); c.start(); c.save([[]]); c.close_clean()
    assert not c.path.exists() and not c.save([[{"dirty": True}]])
    assert Recovery(tmp_path).find_crashed() == []


def test_l_u_half_and_mirror():
    import math
    from sklova.shapes import build, mirror
    L = build("lshape", {"w": 100, "h": 80, "t": 40, "d": 40})
    assert L.valid and L.area == 100 * 80 - 60 * 40 and [s.label for s in L.sides] == list("ABCDEF")
    U = build("ushape", {"w": 100, "h": 80, "l": 30, "n": 40, "d": 40})
    assert U.valid and U.area == 8000 - 40 * 40 and len(U.sides) == 8
    assert not build("ushape", {"w": 100, "h": 80, "l": 60, "n": 40, "d": 40}).valid   # nezbude pravé rameno
    H = build("half", {"w": 80, "h": 40})
    assert H.name == "Půlkruh" and abs(H.area - math.pi * 40 ** 2 / 2) < 1 and H.bbox[2:] == (80, 40.0)
    M = mirror(L, True)
    assert M.area == L.area and M.bbox == L.bbox and sorted(s.label for s in M.sides) == list("ABCDEF")
    assert dict((s.label, round(s.length, 6)) for s in M.sides) == dict((s.label, round(s.length, 6)) for s in L.sides)
    assert (0, 40) in M.outline and (100, 0) in M.outline          # výřez je teď vlevo nahoře
    V = mirror(L, False)
    assert (100, 40) in V.outline and (40, 80) in V.outline        # výřez vpravo dole
    R = build("lshape", {"w": 100, "h": 80, "t": 40, "d": 40}, {i: 5 for i in range(6)})
    assert R.valid and R.area < L.area
