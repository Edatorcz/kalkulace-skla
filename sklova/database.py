"""Přístup k databázi (SQLite). Struktura tabulek odpovídá původnímu Sklova.mdb."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .domain import GlassMaterial, GlassOperation, Layer

SCHEMA = """
CREATE TABLE IF NOT EXISTS Material(
    ID INTEGER PRIMARY KEY AUTOINCREMENT,
    Material_Category TEXT NOT NULL DEFAULT '',
    Material TEXT NOT NULL DEFAULT '',
    Thickness REAL NOT NULL DEFAULT 0,
    Material_Price_M2 REAL NOT NULL DEFAULT 0,
    Cutting_Price_M2 REAL NOT NULL DEFAULT 0,
    IrregualShape_Price_M2 REAL NOT NULL DEFAULT 0,
    Temperated_Price_M2 REAL NOT NULL DEFAULT 0,
    MaterialOrder INTEGER NOT NULL DEFAULT 999);
CREATE TABLE IF NOT EXISTS Operation(
    ID INTEGER PRIMARY KEY AUTOINCREMENT,
    Operation TEXT NOT NULL DEFAULT '',
    Unit TEXT NOT NULL DEFAULT '',
    Price_Per_Unit REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS PriceChanger(
    ID INTEGER PRIMARY KEY AUTOINCREMENT,
    Subs TEXT NOT NULL,
    PValue REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS LayersWork(
    ID INTEGER PRIMARY KEY AUTOINCREMENT,
    MatSize REAL NOT NULL DEFAULT 0,
    MatPrice REAL NOT NULL DEFAULT 0);
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)
            self._migrate(c)

    @staticmethod
    def _migrate(c) -> None:
        """Doplní sloupce přidané v novějších verzích (barva, pořadí úkonů)."""
        def cols(t):
            return {r[1] for r in c.execute(f"PRAGMA table_info({t})")}
        for t in ("Material", "Operation", "LayersWork"):
            if "Color" not in cols(t):
                c.execute(f"ALTER TABLE {t} ADD COLUMN Color TEXT")
        if "SortOrder" not in cols("Operation"):
            c.execute("ALTER TABLE Operation ADD COLUMN SortOrder INTEGER NOT NULL DEFAULT 0")
            c.execute("UPDATE Operation SET SortOrder = ID")

    @contextmanager
    def _conn(self):
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        finally:
            con.close()

    # -- materiály ----------------------------------------------------------
    def materials(self) -> list[GlassMaterial]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM Material ORDER BY MaterialOrder, ID").fetchall()
        return [GlassMaterial(r["Material_Category"], r["Material"], r["Thickness"],
                              r["Material_Price_M2"], r["Cutting_Price_M2"],
                              r["IrregualShape_Price_M2"], r["Temperated_Price_M2"],
                              r["MaterialOrder"], r["ID"], r["Color"]) for r in rows]

    def add_material(self, m: GlassMaterial) -> int:
        with self._conn() as c:
            order = c.execute("SELECT COALESCE(MAX(MaterialOrder), 0) + 1 FROM Material "
                              "WHERE MaterialOrder < 999").fetchone()[0]
            cur = c.execute(
                "INSERT INTO Material(Material_Category,Material,Thickness,Material_Price_M2,"
                "Cutting_Price_M2,IrregualShape_Price_M2,Temperated_Price_M2,MaterialOrder,Color)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (m.material_category, m.material, m.thickness, m.material_price_m2,
                 m.cutting_price_m2, m.irregular_shape_price_m2, m.tempered_price_m2, order, m.color))
            return cur.lastrowid

    def update_material(self, m: GlassMaterial) -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE Material SET Material_Category=?,Material=?,Thickness=?,Material_Price_M2=?,"
                "Cutting_Price_M2=?,IrregualShape_Price_M2=?,Temperated_Price_M2=?,MaterialOrder=?,Color=? WHERE ID=?",
                (m.material_category, m.material, m.thickness, m.material_price_m2, m.cutting_price_m2,
                 m.irregular_shape_price_m2, m.tempered_price_m2, m.material_order, m.color, m.id))

    def delete_material(self, material_id: int) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM Material WHERE ID=?", (material_id,))

    # -- úkony --------------------------------------------------------------
    def operations(self) -> list[GlassOperation]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM Operation ORDER BY SortOrder, ID").fetchall()
        return [GlassOperation(r["Operation"], r["Unit"], r["Price_Per_Unit"], r["ID"], r["Color"], r["SortOrder"])
                for r in rows]

    def add_operation(self, o: GlassOperation) -> int:
        with self._conn() as c:
            order = c.execute("SELECT COALESCE(MAX(SortOrder), 0) + 1 FROM Operation").fetchone()[0]
            cur = c.execute("INSERT INTO Operation(Operation,Unit,Price_Per_Unit,Color,SortOrder) VALUES (?,?,?,?,?)",
                            (o.operation, o.unit, o.price_per_unit, o.color, order))
            return cur.lastrowid

    def update_operation(self, o: GlassOperation) -> None:
        with self._conn() as c:
            c.execute("UPDATE Operation SET Operation=?,Unit=?,Price_Per_Unit=?,Color=? WHERE ID=?",
                      (o.operation, o.unit, o.price_per_unit, o.color, o.id))

    def delete_operation(self, op_id: int) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM Operation WHERE ID=?", (op_id,))

    # -- vrstvená skla ------------------------------------------------------
    def layers(self) -> list[Layer]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM LayersWork ORDER BY MatSize").fetchall()
        return [Layer(r["MatSize"], r["MatPrice"], r["ID"], r["Color"]) for r in rows]

    def add_layer(self, l: Layer) -> int:
        with self._conn() as c:
            return c.execute("INSERT INTO LayersWork(MatSize,MatPrice,Color) VALUES (?,?,?)",
                             (l.mat_size, l.mat_price, l.color)).lastrowid

    def update_layer(self, l: Layer) -> None:
        with self._conn() as c:
            c.execute("UPDATE LayersWork SET MatSize=?,MatPrice=?,Color=? WHERE ID=?",
                      (l.mat_size, l.mat_price, l.color, l.id))

    # -- barvy a pořadí -----------------------------------------------------
    def set_color(self, table: str, row_id: int, color: str | None) -> None:
        assert table in ("Material", "Operation", "LayersWork")
        with self._conn() as c:
            c.execute(f"UPDATE {table} SET Color=? WHERE ID=?", (color, row_id))

    def reorder(self, table: str, ids: list[int]) -> None:
        """Uloží pořadí položek podle seznamu ID (pořadí po přetažení)."""
        column = {"Material": "MaterialOrder", "Operation": "SortOrder"}[table]
        with self._conn() as c:
            c.executemany(f"UPDATE {table} SET {column}=? WHERE ID=?",
                          [(i + 1, rid) for i, rid in enumerate(ids)])

    def delete_layer(self, layer_id: int) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM LayersWork WHERE ID=?", (layer_id,))

    # -- DPH a minimální ceny ----------------------------------------------
    def dph_values(self) -> list[float]:
        with self._conn() as c:
            rows = c.execute("SELECT PValue FROM PriceChanger WHERE Subs='DPH_Value' ORDER BY ID").fetchall()
        return [r[0] for r in rows]

    def add_dph(self, value: float) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO PriceChanger(Subs,PValue) VALUES ('DPH_Value',?)", (value,))

    def delete_dph(self, value: float) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM PriceChanger WHERE Subs='DPH_Value' AND PValue=?", (value,))
