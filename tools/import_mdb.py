"""Převod původní Access databáze (Sklova.mdb) do SQLite.

Použití:
    python tools/import_mdb.py "C:\\cesta\\k\\Sklova.mdb" [data/sklova.db]

Na Windows se použije ovladač Microsoft Access (pyodbc), na Linuxu/macOS nástroj
mdb-export z balíčku mdbtools. Cílová databáze se přepíše.
Je-li databáze chráněná heslem, nastavte ho v proměnné prostředí SKLOVA_MDB_PASSWORD.
"""
from __future__ import annotations

import csv
import io
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sklova.database import SCHEMA  # noqa: E402

TABLES = {
    "Material": ["ID", "Material_Category", "Material", "Thickness", "Material_Price_M2", "Cutting_Price_M2",
                 "IrregualShape_Price_M2", "Temperated_Price_M2", "MaterialOrder"],
    "Operation": ["ID", "Operation", "Unit", "Price_Per_Unit"],
    "PriceChanger": ["ID", "Subs", "PValue"],
    "LayersWork": ["ID", "MatSize", "MatPrice"],
}
PASSWORD = os.environ.get("SKLOVA_MDB_PASSWORD", "")  # heslo původní databáze (Windows/pyodbc)


def read_odbc(mdb: Path) -> dict[str, list[list]]:
    import pyodbc  # pip install pyodbc
    con = pyodbc.connect(rf"DRIVER={{Microsoft Access Driver (*.mdb, *.accdb)}};DBQ={mdb};PWD={PASSWORD};")
    out = {}
    for t, cols in TABLES.items():
        out[t] = [list(r) for r in con.cursor().execute(f"SELECT {','.join(cols)} FROM [{t}]")]
    con.close()
    return out


def read_mdbtools(mdb: Path) -> dict[str, list[list]]:
    out = {}
    for t, cols in TABLES.items():
        text = subprocess.run(["mdb-export", str(mdb), t], capture_output=True, text=True, check=True).stdout
        out[t] = [[r[c] for c in cols] for r in csv.DictReader(io.StringIO(text))]
    return out


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    mdb = Path(sys.argv[1])
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "data" / "sklova.db"
    data = read_mdbtools(mdb) if shutil.which("mdb-export") else read_odbc(mdb)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    con = sqlite3.connect(target)
    con.executescript(SCHEMA)
    for t, rows in data.items():
        cols = TABLES[t]
        con.executemany(f"INSERT INTO {t}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", rows)
        print(f"{t}: {len(rows)} řádků")
    con.commit()
    con.close()
    print(f"Hotovo → {target}")


if __name__ == "__main__":
    main()
