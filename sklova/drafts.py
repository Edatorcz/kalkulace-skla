"""Rozpracované zakázky – uložení, seznam, přejmenování a smazání.

Každá zakázka je jeden JSON soubor ve složce „Rozpracované zakázky“ v datech aplikace
(u nainstalované verze %APPDATA%\\KalkulaceSkla).
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import user_dir
from .domain import Order
from .storage import order_to_dict

FOLDER_NAME = "Rozpracované zakázky"


def drafts_dir() -> Path:
    d = user_dir() / FOLDER_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class Draft:
    id: str
    name: str
    created: datetime
    modified: datetime
    data: dict
    editing_path: str | None = None   # rozpracovaná úprava vystaveného zakázkového listu
    total_with_dph: float | None = None
    tab_color: str | None = None      # ruční barva záložky ("none" = bez barvy, None = podle položek)

    @property
    def color(self) -> str | None:
        """Barva zakázky: ručně zvolená, jinak barva první obarvené položky."""
        if self.tab_color == "none":
            return None
        if self.tab_color:
            return self.tab_color
        return next((l.get("color") for l in self.data.get("lists", []) if l.get("color")), None)

    @property
    def pieces(self) -> int:
        return sum(len(l.get("items", [])) * l.get("count", 1) for l in self.data.get("lists", []))

    @property
    def positions(self) -> int:
        return len(self.data.get("lists", []))


def _path(draft_id: str) -> Path:
    return drafts_dir() / f"{draft_id}.json"


def save_draft(order: Order, name: str, draft_id: str | None = None,
               editing_path: str | None = None, tab_color: str | None = None) -> str:
    """Uloží zakázku; bez draft_id založí novou. Vrací ID."""
    now = datetime.now().isoformat(timespec="microseconds")
    created = now
    if draft_id and _path(draft_id).exists():
        try:
            created = json.loads(_path(draft_id).read_text(encoding="utf-8")).get("created", now)
        except (OSError, ValueError):
            pass
    draft_id = draft_id or uuid.uuid4().hex[:12]
    payload = {"id": draft_id, "name": name.strip() or "Bez názvu", "created": created, "modified": now,
               "editing_path": editing_path, "tab_color": tab_color, "order": order_to_dict(order),
               "total_with_dph": round(order.total_with_dph, 2), "total": round(order.total, 2)}
    tmp = _path(draft_id).with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(_path(draft_id))   # atomicky – při výpadku nezůstane poškozený soubor
    return draft_id


def load_draft(draft_id: str) -> Draft | None:
    try:
        d = json.loads(_path(draft_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return Draft(d["id"], d.get("name", "Bez názvu"), datetime.fromisoformat(d["created"]),
                 datetime.fromisoformat(d["modified"]), d.get("order", {}), d.get("editing_path"),
                 d.get("total_with_dph"), d.get("tab_color"))


def list_drafts() -> list[Draft]:
    out = []
    for p in drafts_dir().glob("*.json"):
        d = load_draft(p.stem)
        if d is not None:
            out.append(d)
    out.sort(key=lambda d: d.modified, reverse=True)
    return out


def _update(draft_id: str, **fields) -> None:
    p = _path(draft_id)
    d = json.loads(p.read_text(encoding="utf-8"))
    d.update(fields)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def rename_draft(draft_id: str, name: str) -> None:
    old = load_draft(draft_id)
    _update(draft_id, name=name.strip() or (old.name if old else "Bez názvu"))


def set_draft_color(draft_id: str, tab_color: str | None) -> None:
    """Ruční barva záložky (None = podle položek, "none" = bez barvy)."""
    _update(draft_id, tab_color=tab_color)


def delete_draft(draft_id: str) -> None:
    try:
        _path(draft_id).unlink()
    except FileNotFoundError:
        pass


def snapshot(order: Order) -> str:
    """Otisk zakázky pro zjištění neuložených změn."""
    return json.dumps(order_to_dict(order), sort_keys=True, ensure_ascii=False)
