"""Přehled vystavených zakázkových listů (PDF ve složce zakázkových listů).

K PDF se při exportu ukládá krátký záznam (počet položek, ceny, materiály) do souboru
`.zakazky.json` ve stejné složce, aby šlo v přehledu ukázat cenu a hledat podle materiálu.
Listy vytvořené dřív (bez záznamu) se v přehledu zobrazí také, jen bez ceny.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import Settings
from .domain import Order
from .storage import order_to_dict

INDEX_NAME = ".zakazky.json"


@dataclass
class OrderRecord:
    path: Path
    number: str
    created: datetime
    items: int | None = None
    total: float | None = None
    total_with_dph: float | None = None
    materials: str = ""
    data: dict | None = None        # uložená zakázka – umožňuje list upravit
    orientation: str = "portrait"

    @property
    def editable(self) -> bool:
        return bool(self.data)

    @property
    def year(self) -> str:
        return self.path.parent.name if self.path.parent.name.isdigit() else str(self.created.year)


def _index_path(folder: Path) -> Path:
    return folder / INDEX_NAME


def _load_index(folder: Path) -> dict:
    p = _index_path(folder)
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _save_index(folder: Path, data: dict) -> None:
    try:
        _index_path(folder).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def record_export(order: Order, pdf: Path, orientation: str = "portrait") -> None:
    """Zapíše záznam o vystaveném listu (volá se po exportu PDF)."""
    data = _load_index(pdf.parent)
    mats = []
    for lst in order.lists:
        for it in lst.items:
            name = it.glass_material.material.strip()
            if name not in mats:
                mats.append(name)
    prev = data.get(pdf.name, {})
    data[pdf.name] = {
        "created": prev.get("created") or datetime.now().isoformat(timespec="seconds"),
        "modified": datetime.now().isoformat(timespec="seconds") if prev else None,
        "orientation": orientation,
        "order": order_to_dict(order),
        "items": sum(len(l.items) * l.order_count for l in order.lists),
        "total": round(order.total, 2),
        "total_with_dph": round(order.total_with_dph, 2),
        "materials": ", ".join(mats),
    }
    _save_index(pdf.parent, data)


def list_orders(settings: Settings) -> list[OrderRecord]:
    """Všechny PDF ve složce zakázkových listů (včetně podsložek let), nejnovější první."""
    root = settings.order_list_save_folder
    if not root.exists():
        return []
    records = []
    indexes: dict[Path, dict] = {}
    for pdf in root.rglob("*.pdf"):
        idx = indexes.setdefault(pdf.parent, _load_index(pdf.parent))
        meta = idx.get(pdf.name, {})
        try:
            created = datetime.fromisoformat(meta["created"]) if "created" in meta \
                else datetime.fromtimestamp(pdf.stat().st_mtime)
        except (OSError, ValueError):
            created = datetime.now()
        records.append(OrderRecord(pdf, pdf.stem, created, meta.get("items"), meta.get("total"),
                                   meta.get("total_with_dph"), meta.get("materials", ""),
                                   meta.get("order"), meta.get("orientation", "portrait")))
    # nejnovější nahoře: podle roku a čísla listu (čísla z data a času se řadí podle času)
    records.sort(key=lambda r: (r.year, int(r.number) if r.number.isdigit() and len(r.number) < 9 else -1,
                                r.created), reverse=True)
    return records


def forget(record: OrderRecord) -> None:
    """Odebere záznam o smazaném listu z indexu."""
    data = _load_index(record.path.parent)
    if data.pop(record.path.name, None) is not None:
        _save_index(record.path.parent, data)
