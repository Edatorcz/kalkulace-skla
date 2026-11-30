"""Záloha pro případ pádu aplikace.

Každé spuštění má vlastní soubor `relace-<id>.json` ve složce „Obnova“ a k němu zámek
`relace-<id>.lock` (QLockFile), který drží po celou dobu běhu. Aplikace do souboru průběžně
zapisuje všechny otevřené zakázky. Při normálním zavření se soubor i zámek smažou.

Když při startu najdeme soubor relace, jejíž zámek už nikdo nedrží (proces neběží), aplikace
minule spadla – nabídneme obnovu. Běží-li současně dvě okna aplikace (dva procesy), jejich
zámky jsou živé, takže se navzájem za spadlé nepovažují.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLockFile

from .config import user_dir

FOLDER_NAME = "Obnova"
KEEP_DISCARDED = 10


def recovery_dir() -> Path:
    d = user_dir() / FOLDER_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class CrashedSession:
    path: Path
    saved_at: datetime
    windows: list[list[dict]]      # okna → záložky (slovníky z MainWindow.backup_data)
    lock: QLockFile | None = None  # převzatý zámek spadlé relace (uvolní se při discard)

    @property
    def tabs(self) -> list[dict]:
        return [t for w in self.windows for t in w]

    @property
    def unsaved(self) -> list[dict]:
        """Záložky, o které by uživatel přišel: neuložené změny nebo nová neprázdná zakázka."""
        return [t for t in self.tabs if t.get("dirty")]


class Recovery:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or recovery_dir()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.id = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
        self.path = self.folder / f"relace-{self.id}.json"
        self._lock: QLockFile | None = None
        self._last = ""
        self.closed = False

    # -- vlastní relace -------------------------------------------------------
    def start(self) -> None:
        self._lock = QLockFile(str(self.path.with_suffix(".lock")))
        self._lock.setStaleLockTime(0)       # zastaralý jen tehdy, když proces neběží
        self._lock.tryLock(0)

    def save(self, windows: list[list[dict]]) -> bool:
        """Zapíše stav všech oken. Vrací True, když se něco změnilo a zapsalo."""
        if self.closed:
            return False
        body = json.dumps(windows, ensure_ascii=False, sort_keys=True)
        if body == self._last:
            return False
        payload = {"saved_at": datetime.now().isoformat(timespec="seconds"), "windows": windows}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)               # atomicky – i pád během zápisu nechá platnou zálohu
        self._last = body
        return True

    def close_clean(self) -> None:
        """Normální ukončení – záloha není potřeba."""
        self.closed = True
        for p in (self.path, self.path.with_suffix(".tmp")):
            try:
                p.unlink()
            except FileNotFoundError:
                pass
        if self._lock is not None:
            self._lock.unlock()
            self._lock = None

    # -- spadlé relace --------------------------------------------------------
    def find_crashed(self) -> list[CrashedSession]:
        out = []
        for p in sorted(self.folder.glob("relace-*.json")):
            if p == self.path:
                continue
            lock = QLockFile(str(p.with_suffix(".lock")))
            lock.setStaleLockTime(0)
            if not lock.tryLock(0):
                continue                    # relace ještě běží (jiné spuštěné okno aplikace)
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                saved = datetime.fromisoformat(d.get("saved_at"))
                out.append(CrashedSession(p, saved, d.get("windows", []), lock))
            except (OSError, ValueError, TypeError):
                lock.unlock()
                self._archive(p)
        out.sort(key=lambda c: c.saved_at)
        return out

    def discard(self, session: CrashedSession, keep_copy: bool = True) -> None:
        if keep_copy:
            self._archive(session.path)
        else:
            try:
                session.path.unlink()
            except FileNotFoundError:
                pass
        if session.lock is not None:
            session.lock.unlock()
            session.lock = None
            try:
                session.path.with_suffix(".lock").unlink()
            except FileNotFoundError:
                pass

    def _archive(self, p: Path) -> None:
        """Zahozenou zálohu ještě chvíli necháme ve složce „zahozené“ (posledních 10)."""
        arch = self.folder / "zahozené"
        arch.mkdir(exist_ok=True)
        try:
            p.replace(arch / p.name)
        except OSError:
            return
        old = sorted(arch.glob("relace-*.json"))
        for q in old[:-KEEP_DISCARDED]:
            try:
                q.unlink()
            except OSError:
                pass
