"""Přenos dat mezi počítači – export do souboru .sklova a výběrový import.

Soubor .sklova je ZIP:
    manifest.json        verze, datum, odkud
    pricelists.json      materiály, úkony, vrstvená skla, sazby DPH (včetně barev a pořadí)
    settings.json        hlavička listu, číslování, formát PDF
    current_order.json   rozpracovaná zakázka
    orders/index.json    záznamy zakázkových listů (uložená zakázka, ceny…)
    orders/<rok>/<číslo>.pdf
"""
from __future__ import annotations

import configparser
import json
import re
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from . import __version__
from .config import Settings
from .database import Database
from .domain import GlassMaterial, GlassOperation, Layer, Order, money, num
from .history import INDEX_NAME, list_orders
from .storage import order_to_dict

FORMAT = 1
EXTENSION = ".sklova"

SETTING_LABELS = {
    "Location": "Text v hlavičce zakázkového listu",
    "GenerateYearFolder": "Podsložka pro každý rok",
    "GenerateNumberFromLast": "Číslování listů 1, 2, 3… (jinak datem)",
    "OpenAfterGenerate": "Otevřít PDF po vytvoření",
    "pdf_orientation": "Formát zakázkového listu",
}


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
def settings_dict(settings: Settings, orientation: str) -> dict:
    return {
        "Location": settings.location,
        "GenerateYearFolder": settings.generate_year_folder,
        "GenerateNumberFromLast": settings.generate_number_from_last,
        "OpenAfterGenerate": settings.open_after_generate,
        "pdf_orientation": orientation,
    }


def export_package(path: Path, db: Database, settings: Settings, *, pricelists: bool = True,
                   orders: bool = True, include_settings: bool = True, current: Order | None = None,
                   orientation: str = "portrait") -> dict:
    """Vytvoří soubor .sklova. Vrací počty exportovaných věcí."""
    counts = {}
    path = Path(path)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        manifest = {"format": FORMAT, "app_version": __version__,
                    "created": datetime.now().isoformat(timespec="seconds"), "from": settings.location,
                    "contains": []}
        if pricelists:
            data = {"materials": [asdict(m) for m in db.materials()],
                    "operations": [asdict(o) for o in db.operations()],
                    "layers": [asdict(l) for l in db.layers()],
                    "dph": db.dph_values()}
            z.writestr("pricelists.json", json.dumps(data, ensure_ascii=False, indent=1))
            manifest["contains"].append("pricelists")
            counts.update(materials=len(data["materials"]), operations=len(data["operations"]),
                          layers=len(data["layers"]))
        if include_settings:
            z.writestr("settings.json", json.dumps(settings_dict(settings, orientation), ensure_ascii=False))
            manifest["contains"].append("settings")
        if current is not None and current.lists:
            z.writestr("current_order.json", json.dumps(order_to_dict(current), ensure_ascii=False))
            manifest["contains"].append("current_order")
            counts["current_order"] = 1
        if orders:
            index = {}
            n = 0
            for rec in list_orders(settings):
                arc = f"orders/{rec.year}/{rec.path.name}"
                z.write(rec.path, arc)
                meta = json.loads((rec.path.parent / INDEX_NAME).read_text(encoding="utf-8")) \
                    .get(rec.path.name) if (rec.path.parent / INDEX_NAME).exists() else None
                index[arc] = meta or {"created": rec.created.isoformat(timespec="seconds")}
                n += 1
            z.writestr("orders/index.json", json.dumps(index, ensure_ascii=False))
            if n:
                manifest["contains"].append("orders")
            counts["orders"] = n
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    return counts


# ---------------------------------------------------------------------------
# Import – rozbor souboru a porovnání s tím, co už je u příjemce
# ---------------------------------------------------------------------------
NEW, CHANGED, SAME = "new", "changed", "same"


@dataclass
class ImportItem:
    group: str            # materials | operations | layers | dph | orders | settings | current_order
    title: str
    status: str           # new | changed | same
    detail: str = ""      # popis rozdílu
    payload: object = None
    local: object = None  # odpovídající položka u příjemce (při změně)


@dataclass
class Package:
    path: Path
    manifest: dict
    items: list[ImportItem] = field(default_factory=list)

    def group(self, g: str) -> list[ImportItem]:
        return [i for i in self.items if i.group == g]


def _norm(s: str) -> str:
    return " ".join(str(s).split()).lower()


def _mat_key(m: GlassMaterial):
    return (_norm(m.material), _norm(m.material_category), round(m.thickness, 3))


def _op_key(o: GlassOperation):
    return (_norm(o.operation), _norm(o.unit))


MAT_FIELDS = [("material_price_m2", "Kč/m²"), ("cutting_price_m2", "řezání"),
              ("irregular_shape_price_m2", "nepr. tvar"), ("tempered_price_m2", "kalení"), ("color", "barva")]


class _Matcher:
    """Páruje příchozí položky s místními podle klíče; při více shodách (duplicitní názvy)
    přiřadí každou místní položku nejvýš jednou a přednost dá položce se stejným ID."""

    def __init__(self, items, key):
        self.key = key
        self.pool: dict = {}
        for it in items:
            self.pool.setdefault(key(it), []).append(it)

    def take(self, incoming):
        cands = self.pool.get(self.key(incoming), [])
        if not cands:
            return None
        pick = next((c for c in cands if getattr(c, "id", None) == getattr(incoming, "id", None)), cands[0])
        cands.remove(pick)
        return pick


def _diff(local, incoming, fields) -> str:
    out = []
    for attr, name in fields:
        a, b = getattr(local, attr), getattr(incoming, attr)
        if a != b:
            if attr == "color":
                from .colors import ITEM_COLORS
                nm = lambda c: ITEM_COLORS[c][0].lower() if c in ITEM_COLORS else "bez barvy"
                out.append(f"barva {nm(a)} → {nm(b)}")
            elif isinstance(a, float) or isinstance(b, float):
                out.append(f"{name} {num(a or 0, 3)} → {num(b or 0, 3)}")
            else:
                out.append(f"{name} {a or '–'} → {b or '–'}")
    return ", ".join(out)


def read_package(path: Path, db: Database, settings: Settings, orientation: str,
                 has_current_order: bool = False) -> Package:
    path = Path(path)
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise ValueError(f"Soubor nejde otevřít – nejde o export z Kalkulace skla ({e}).")
    with z:
        names = set(z.namelist())
        if "manifest.json" not in names:
            raise ValueError("Soubor neobsahuje data Kalkulace skla.")
        manifest = json.loads(z.read("manifest.json"))
        if manifest.get("format", 0) > FORMAT:
            raise ValueError("Soubor pochází z novější verze aplikace – nejdřív si aplikaci aktualizujte.")
        pkg = Package(path, manifest)

        if "pricelists.json" in names:
            data = json.loads(z.read("pricelists.json"))
            local_m = _Matcher(db.materials(), _mat_key)
            for d in data.get("materials", []):
                m = GlassMaterial(**d)
                title = f"{m.material.strip()} {num(m.thickness)} mm"
                cat = m.material_category.strip()
                if cat and _norm(cat) != _norm(m.material):
                    title += f"  ({cat})"
                loc = local_m.take(m)
                if loc is None:
                    pkg.items.append(ImportItem("materials", title, NEW, f"{money(m.material_price_m2)}/m²", m))
                else:
                    d_ = _diff(loc, m, MAT_FIELDS)
                    pkg.items.append(ImportItem("materials", title, CHANGED if d_ else SAME, d_, m, loc))
            local_o = _Matcher(db.operations(), _op_key)
            for d in data.get("operations", []):
                o = GlassOperation(**d)
                title = f"{o.operation.strip()} ({o.unit})"
                loc = local_o.take(o)
                if loc is None:
                    pkg.items.append(ImportItem("operations", title, NEW,
                                                f"{num(o.price_per_unit, 3)} Kč/{o.unit}", o))
                else:
                    d_ = _diff(loc, o, [("price_per_unit", "cena"), ("color", "barva")])
                    pkg.items.append(ImportItem("operations", title, CHANGED if d_ else SAME, d_, o, loc))
            local_l = _Matcher(db.layers(), lambda l: round(l.mat_size, 4))
            for d in data.get("layers", []):
                l = Layer(**d)
                title = f"Plocha {num(l.mat_size, 3)} m²"
                loc = local_l.take(l)
                if loc is None:
                    pkg.items.append(ImportItem("layers", title, NEW, f"{num(l.mat_price)} Kč/m²", l))
                else:
                    d_ = _diff(loc, l, [("mat_price", "Kč/m²"), ("color", "barva")])
                    pkg.items.append(ImportItem("layers", title, CHANGED if d_ else SAME, d_, l, loc))
            local_dph = set(db.dph_values())
            for v in data.get("dph", []):
                pkg.items.append(ImportItem("dph", f"{num(v)} %", SAME if v in local_dph else NEW, "", v))

        if "settings.json" in names:
            incoming = json.loads(z.read("settings.json"))
            mine = settings_dict(settings, orientation)
            for key, label in SETTING_LABELS.items():
                if key not in incoming:
                    continue
                a, b = mine.get(key), incoming[key]
                fmt = {"portrait": "A6 na výšku", "landscape": "A6 na šířku", True: "ano", False: "ne"}
                show = lambda v: fmt.get(v, v) if isinstance(v, (bool, str)) else v
                pkg.items.append(ImportItem("settings", label, SAME if a == b else CHANGED,
                                            "" if a == b else f"{show(a)} → {show(b)}", (key, b)))

        if "current_order.json" in names:
            data = json.loads(z.read("current_order.json"))
            n = sum(len(l.get("items", [])) for l in data.get("lists", []))
            pkg.items.append(ImportItem(
                "current_order", f"Rozpracovaná zakázka – {n} ks skla", NEW,
                "nahradí vaši rozpracovanou zakázku" if has_current_order else "", data))

        if "orders/index.json" in names:
            index = json.loads(z.read("orders/index.json"))
            for arc in sorted(n for n in names if n.startswith("orders/") and n.endswith(".pdf")):
                meta = index.get(arc, {})
                parts = arc.split("/")
                year, number = parts[1], Path(parts[-1]).stem
                created = meta.get("created", "")
                try:
                    when = datetime.fromisoformat(created).strftime("%d.%m.%Y")
                except ValueError:
                    when = ""
                price = f" – {money(meta['total_with_dph'])}" if meta.get("total_with_dph") is not None else ""
                pkg.items.append(ImportItem("orders", f"Zakázkový list č. {number} ({year}) {when}{price}", NEW,
                                            meta.get("materials", ""), (arc, meta)))
    return pkg


# ---------------------------------------------------------------------------
# Import – zápis vybraných položek
# ---------------------------------------------------------------------------
@dataclass
class ImportResult:
    added: int = 0
    updated: int = 0
    orders_folder: Path | None = None
    orders: int = 0
    settings_changed: bool = False
    current_order: dict | None = None
    orientation: str | None = None

    def summary(self) -> str:
        parts = []
        if self.added:
            parts.append(f"přidáno {self.added} položek ceníku")
        if self.updated:
            parts.append(f"upraveno {self.updated} položek ceníku")
        if self.orders:
            parts.append(f"{self.orders} zakázkových listů do složky „{self.orders_folder.name}“")
        if self.settings_changed:
            parts.append("změněno nastavení")
        if self.current_order:
            parts.append("načtena rozpracovaná zakázka")
        return ", ".join(parts) or "nic nebylo vybráno"


def apply_import(pkg: Package, selected: list[ImportItem], db: Database, settings: Settings) -> ImportResult:
    res = ImportResult()
    for it in selected:
        if it.group == "materials":
            m: GlassMaterial = it.payload
            if it.status == NEW:
                db.add_material(m); res.added += 1
            elif it.status == CHANGED:
                loc: GlassMaterial = it.local
                for attr, _ in MAT_FIELDS:
                    setattr(loc, attr, getattr(m, attr))
                db.update_material(loc); res.updated += 1
        elif it.group == "operations":
            o: GlassOperation = it.payload
            if it.status == NEW:
                db.add_operation(o); res.added += 1
            elif it.status == CHANGED:
                loc = it.local
                loc.price_per_unit, loc.color = o.price_per_unit, o.color
                db.update_operation(loc); res.updated += 1
        elif it.group == "layers":
            l: Layer = it.payload
            if it.status == NEW:
                db.add_layer(l); res.added += 1
            elif it.status == CHANGED:
                loc = it.local
                loc.mat_price, loc.color = l.mat_price, l.color
                db.update_layer(loc); res.updated += 1
        elif it.group == "dph" and it.status == NEW:
            db.add_dph(it.payload); res.added += 1
        elif it.group == "settings" and it.status == CHANGED:
            key, value = it.payload
            if key == "pdf_orientation":
                res.orientation = value
            else:
                write_setting(settings.config_path, key, value)
            res.settings_changed = True
        elif it.group == "current_order":
            res.current_order = it.payload

    order_items = [i for i in selected if i.group == "orders"]
    if order_items:
        src = pkg.manifest.get("from") or "jiného počítače"
        safe = re.sub(r'[<>:"/\\|?*]', "", src).strip() or "jiný počítač"
        folder = settings.order_list_save_folder / f"Importováno {datetime.now():%Y-%m-%d} – {safe}"
        res.orders_folder = folder
        with zipfile.ZipFile(pkg.path) as z:
            indexes: dict[Path, dict] = {}
            for it in order_items:
                arc, meta = it.payload
                year, name = arc.split("/")[1], Path(arc).name
                target_dir = folder / year
                target_dir.mkdir(parents=True, exist_ok=True)
                (target_dir / name).write_bytes(z.read(arc))
                indexes.setdefault(target_dir, {})[name] = meta
                res.orders += 1
            for d, entries in indexes.items():
                idx_path = d / INDEX_NAME
                try:
                    existing = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else {}
                except ValueError:
                    existing = {}
                existing.update(entries)
                idx_path.write_text(json.dumps(existing, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def write_setting(config_path: Path, key: str, value) -> None:
    """Změní jednu hodnotu v config.ini a zachová komentáře."""
    text = config_path.read_text(encoding="utf-8") if config_path.exists() else "[app]\n"
    val = ("true" if value else "false") if isinstance(value, bool) else str(value)
    pattern = re.compile(rf"^(\s*{re.escape(key)}\s*=).*$", re.MULTILINE)
    if pattern.search(text):
        text = pattern.sub(lambda m: f"{m.group(1)} {val}", text, count=1)
    else:
        if "[app]" not in text:
            text = "[app]\n" + text
        text = text.rstrip("\n") + f"\n{key} = {val}\n"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(text, encoding="utf-8")
    # kontrola, že soubor jde pořád přečíst
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(config_path, encoding="utf-8")
