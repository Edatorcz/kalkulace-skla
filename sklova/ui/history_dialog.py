"""Okno „Zakázkové listy“ – přehled vystavených PDF, otevření a mazání."""
from __future__ import annotations

from PySide6.QtCore import QFile, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLineEdit, QMessageBox, QVBoxLayout

from ..config import Settings
from ..domain import money
from ..history import OrderRecord, forget, list_orders
from ..pdf_export import open_file
from . import theme
from .widgets import FilterProxy, SimpleTableModel, button, label, make_table


class HistoryDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Zakázkové listy")
        self.resize(theme.size(900, 580))
        lay = QVBoxLayout(self); lay.setContentsMargins(20, 18, 20, 18); lay.setSpacing(10)
        lay.addWidget(label("Zakázkové listy", "h1"))
        self.info = label("", "muted"); lay.addWidget(self.info)

        row = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Hledat číslo, datum nebo materiál…")
        self.search.setClearButtonEnabled(True)
        self.year = QComboBox(); self.year.setMinimumWidth(theme.px(130))
        row.addWidget(self.search, 1); row.addWidget(self.year)
        lay.addLayout(row)

        self.model = SimpleTableModel([
            ("Číslo", lambda r: r.number),
            ("Vystaveno", lambda r: r.created.strftime("%d.%m.%Y %H:%M")),
            ("Materiál", lambda r: r.materials or "—"),
            ("Původ", lambda r: r.path.parent.parent.name.replace("Importováno ", "import ")
             if r.path.parent.parent.name.startswith("Importováno") else ""),
            ("", lambda r: "lze upravit" if r.editable else ""),
            ("Kusů", lambda r: "" if r.items is None else str(r.items)),
            ("Bez DPH", lambda r: "" if r.total is None else money(r.total)),
            ("S DPH", lambda r: "" if r.total_with_dph is None else money(r.total_with_dph)),
        ], [], numeric_from=3)
        self.proxy = YearFilter(); self.proxy.setSourceModel(self.model)
        self.table = make_table(self.proxy, 2)
        self.table.doubleClicked.connect(lambda _: self._open())
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        folder = button("Otevřít složku", "ghost")
        self.delete = button("Smazat", "danger")
        self.edit = button("Upravit", tip="Načíst zakázku zpět do aplikace a po úpravě list uložit pod stejným číslem")
        self.open = button("Otevřít PDF", "primary")
        close = button("Zavřít")
        btns.addWidget(folder); btns.addStretch(); btns.addWidget(self.delete); btns.addWidget(close)
        btns.addWidget(self.edit); btns.addWidget(self.open)
        self.edit.clicked.connect(self._edit)
        self.result_edit: OrderRecord | None = None
        lay.addLayout(btns)

        folder.clicked.connect(self._open_folder)
        self.delete.clicked.connect(self._delete)
        self.open.clicked.connect(self._open)
        close.clicked.connect(self.accept)
        self.search.textChanged.connect(self._filter)
        self.year.currentIndexChanged.connect(self._filter)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._buttons())
        self._reload()
        self.search.setFocus()

    # ------------------------------------------------------------------
    def _reload(self) -> None:
        records = list_orders(self.settings)
        self.model.set_rows(records)
        cur = self.year.currentData()
        self.year.blockSignals(True)
        self.year.clear(); self.year.addItem("Všechny roky", "")
        for y in sorted({r.year for r in records}, reverse=True):
            self.year.addItem(y, y)
        self.year.setCurrentIndex(max(0, self.year.findData(cur)))
        self.year.blockSignals(False)
        self._filter()
        self.info.setText(f"{len(records)} listů ve složce {self.settings.order_list_save_folder}"
                          if records else
                          f"Zatím tu nejsou žádné zakázkové listy. Vytvoříte je tlačítkem Export do PDF "
                          f"(ukládají se do {self.settings.order_list_save_folder}).")

    def _filter(self) -> None:
        self.proxy.year = self.year.currentData() or ""
        self.proxy.set_filter(self.search.text())
        if self.proxy.rowCount() and not self.table.currentIndex().isValid():
            self.table.selectRow(0)
        self._buttons()

    def _buttons(self) -> None:
        r = self._selected()
        has = r is not None
        self.open.setEnabled(has); self.delete.setEnabled(has)
        self.edit.setEnabled(has and r.editable)
        self.edit.setToolTip("Načíst zakázku zpět do aplikace a po úpravě list uložit pod stejným číslem"
                             if not has or r.editable else
                             "Tento list vznikl ve starší verzi bez uložené zakázky – jde jen otevřít nebo smazat.")

    def _selected(self) -> OrderRecord | None:
        idx = self.table.currentIndex()
        if not idx.isValid() or not self.table.selectionModel().hasSelection():
            return None
        return self.proxy.data(idx, Qt.UserRole)

    def _edit(self) -> None:
        r = self._selected()
        if r is not None and r.editable:
            self.result_edit = r
            self.accept()

    def _open(self) -> None:
        r = self._selected()
        if r is not None:
            open_file(r.path)

    def _open_folder(self) -> None:
        folder = self.settings.order_list_save_folder
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _delete(self) -> None:
        r = self._selected()
        if r is None:
            return
        if QMessageBox.question(self, "Smazat zakázkový list",
                                f"Smazat zakázkový list č. {r.number} ze dne {r.created:%d.%m.%Y}?\n\n"
                                "Soubor se přesune do Koše, odkud ho jde případně obnovit.") != QMessageBox.Yes:
            return
        ok = QFile.moveToTrash(str(r.path))
        if not ok:
            try:
                r.path.unlink()
                ok = True
            except OSError as e:
                QMessageBox.warning(self, "Nepodařilo se smazat", f"Soubor se nepodařilo smazat:\n{e}\n\n"
                                    "Není otevřený v prohlížeči PDF?")
        if ok:
            forget(r)
            self._reload()


class YearFilter(FilterProxy):
    def __init__(self):
        super().__init__()
        self.year = ""

    def filterAcceptsRow(self, row, parent):
        rec = self.sourceModel().rows[row]
        if self.year and rec.year != self.year:
            return False
        return super().filterAcceptsRow(row, parent)
