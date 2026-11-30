"""Nastavení aplikace (náhrada za appSettings v .exe.config).

Dva režimy:
* vývoj (python run.py) – config.ini, databáze i zakázkové listy jsou ve složce projektu;
* nainstalovaná aplikace (.exe) – program je v Program Files (jen pro čtení), proto se
  config.ini a databáze při prvním spuštění zkopírují do %APPDATA%\\KalkulaceSkla
  a zakázkové listy se ukládají do Dokumentů.
"""
from __future__ import annotations

import configparser
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "KalkulaceSkla"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Složka s přibalenými soubory (fonty, výchozí databáze, výchozí config)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base)
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def user_dir() -> Path:
    """Zapisovatelná složka s konfigurací a databází."""
    if not is_frozen():
        return resource_dir()
    portable = Path(sys.executable).resolve().parent / "portable.txt"
    if portable.exists():  # přenosná verze – vše vedle .exe
        return portable.parent
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / APP_NAME


def documents_dir() -> Path:
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_PERSONAL = 5 (Dokumenty, i když jsou přesměrované do OneDrive)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Documents"


def ensure_user_files() -> None:
    """Při prvním spuštění nainstalované aplikace zkopíruje výchozí config a databázi."""
    udir = user_dir()
    if udir == resource_dir():
        return
    udir.mkdir(parents=True, exist_ok=True)
    for rel in ("config.ini", "data/sklova.db"):
        dst = udir / rel
        src = resource_dir() / rel
        if not dst.exists() and src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


DEFAULTS = {
    "DatabaseSource": "data/sklova.db",
    "OrderListSaveFolder": "Zakázkové Listy",
    "GenerateYearFolder": "true",
    "GenerateNumberFromLast": "true",
    "OpenAfterGenerate": "true",
    "Location": "Název vaší firmy",
}


@dataclass
class Settings:
    database_source: Path
    order_list_save_folder: Path
    generate_year_folder: bool
    generate_number_from_last: bool
    open_after_generate: bool
    location: str
    config_path: Path


def _resolve(p: str, base: Path) -> Path:
    path = Path(os.path.expandvars(p)).expanduser()
    return path if path.is_absolute() else base / path


def load(path: Path | None = None) -> Settings:
    ensure_user_files()
    path = path or user_dir() / "config.ini"
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str  # zachovat velikost písmen klíčů
    cp["app"] = DEFAULTS
    if path.exists():
        cp.read(path, encoding="utf-8")
    s = cp["app"]
    # zakázkové listy: u nainstalované aplikace relativně k Dokumentům
    orders_base = user_dir() if user_dir() == resource_dir() or (user_dir() / "portable.txt").exists() \
        else documents_dir()
    return Settings(
        database_source=_resolve(s["DatabaseSource"], user_dir()),
        order_list_save_folder=_resolve(s["OrderListSaveFolder"], orders_base),
        generate_year_folder=s.getboolean("GenerateYearFolder"),
        generate_number_from_last=s.getboolean("GenerateNumberFromLast"),
        open_after_generate=s.getboolean("OpenAfterGenerate"),
        location=s["Location"].strip(),
        config_path=path,
    )
