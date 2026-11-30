"""Okna pro export a import dat (soubor .sklova)."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout)

from ..config import Settings, documents_dir
from ..database import Database
from ..domain import Order
from ..history import list_orders
from ..transfer import CHANGED, EXTENSION, NEW, SAME, ImportItem, Package, export_package
from . import theme
from .widgets import button, label

GROUPS = [
    ("materials", "Materiály"), ("operations", "Úkony"), ("layers", "Vrstvená skla"), ("dph", "Sazby DPH"),
    ("settings", "Nastavení"), ("orders", "Zakázkové listy"), ("current_order", "Rozpracovaná zakázka"),
]
STATUS_TEXT = {NEW: "nové", CHANGED: "změna", SAME: "stejné"}


class ExportDialog(QDialog):
    def __init__(self, db: Database, settings: Settings, order: Order, orientation: str, parent=None):
        super().__init__(parent)
        self.db, self.settings, self.order, self.orientation = db, settings, order, orientation
        self.result_path = None
        self.result_counts: dict = {}
        self.setWindowTitle("Export dat")
        self.setMinimumWidth(theme.px(520))
        lay = QVBoxLayout(self); lay.setContentsMargins(20, 18, 20, 18); lay.setSpacing(10)
        lay.addWidget(label("Export dat", "h1"))
        t = label("Vytvoří jeden soubor, který pošlete na jiný počítač. Tam ho otevřete přes "
                  "Přenos dat → Importovat a vyberete, co převzít.", "muted")
        t.setWordWrap(True); lay.addWidget(t)
        n_m, n_o, n_l = len(db.materials()), len(db.operations()), len(db.layers())
        n_orders = len(list_orders(settings))
        n_items = sum(len(l.items) for l in order.lists)
        self.c_price = QCheckBox(f"Ceníky – materiály: {n_m}, úkony: {n_o}, ceny vrstvení: {n_l}, sazby DPH")
        self.c_orders = QCheckBox(f"Zakázkové listy – počet: {n_orders}")
        self.c_settings = QCheckBox("Nastavení – hlavička listu, číslování, formát A6")
        self.c_current = QCheckBox(f"Rozpracovaná zakázka – {n_items} ks skla" if n_items
                                   else "Rozpracovaná zakázka – teď je prázdná")
        for c in (self.c_price, self.c_orders, self.c_settings):
            c.setChecked(True)
        self.c_orders.setEnabled(n_orders > 0); self.c_orders.setChecked(n_orders > 0)
        self.c_current.setEnabled(n_items > 0); self.c_current.setChecked(False)
        for c in (self.c_price, self.c_orders, self.c_settings, self.c_current):
            lay.addWidget(c)
        lay.addSpacing(6)
        row = QHBoxLayout(); row.addStretch()
        cancel = button("Zrušit"); self.ok = button("Exportovat…", "primary")
        row.addWidget(cancel); row.addWidget(self.ok)
        lay.addLayout(row)
        cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self._export)
        for c in (self.c_price, self.c_orders, self.c_settings, self.c_current):
            c.toggled.connect(self._update)
        self._update()

    def _update(self):
        self.ok.setEnabled(any(c.isChecked() for c in (self.c_price, self.c_orders, self.c_settings, self.c_current)))

    def _export(self):
        default = documents_dir() / f"Kalkulace skla {datetime.now():%Y-%m-%d}{EXTENSION}"
        path, _ = QFileDialog.getSaveFileName(self, "Uložit export", str(default),
                                              f"Data Kalkulace skla (*{EXTENSION})")
        if not path:
            return
        if not path.lower().endswith(EXTENSION):
            path += EXTENSION
        self.result_counts = export_package(
            path, self.db, self.settings, pricelists=self.c_price.isChecked(), orders=self.c_orders.isChecked(),
            include_settings=self.c_settings.isChecked(),
            current=self.order if self.c_current.isChecked() else None, orientation=self.orientation)
        self.result_path = path
        self.accept()


class ImportDialog(QDialog):
    """Strom se zaškrtávátky: skupiny → položky. Nové jsou předvybrané, změny vybírá uživatel."""

    def __init__(self, pkg: Package, parent=None):
        super().__init__(parent)
        self.pkg = pkg
        self.selected: list[ImportItem] = []
        self.setWindowTitle("Import dat")
        self.resize(theme.size(900, 640))
        lay = QVBoxLayout(self); lay.setContentsMargins(20, 18, 20, 18); lay.setSpacing(10)
        lay.addWidget(label("Import dat", "h1"))
        m = pkg.manifest
        try:
            when = datetime.fromisoformat(m.get("created", "")).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            when = "?"
        src = label(f"Soubor {pkg.path.name} · od: {m.get('from') or '?'} · vytvořeno {when}", "muted")
        lay.addWidget(src)
        hint = label("Zaškrtněte, co chcete převzít. <b>Nové</b> položky jsou předvybrané, "
                     "<b>změny</b> (jiná cena, barva…) vyberte sami – nevybrané zůstanou, jak je máte. "
                     "Zakázkové listy se uloží do zvláštní složky „Importováno …“ s původními čísly.", "muted")
        hint.setWordWrap(True); hint.setTextFormat(Qt.RichText); lay.addWidget(hint)

        tools = QHBoxLayout()
        self.show_same = QCheckBox("Zobrazit i stejné položky")
        all_b = button("Vybrat vše", "ghost"); none_b = button("Nic nevybírat", "ghost")
        tools.addWidget(self.show_same); tools.addStretch(); tools.addWidget(all_b); tools.addWidget(none_b)
        lay.addLayout(tools)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["Položka", "Stav", "Co se změní"])
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.Interactive); h.resizeSection(0, 430)
        h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        lay.addWidget(self.tree, 1)

        foot = QHBoxLayout()
        self.summary = label("", "muted")
        cancel = button("Zrušit"); self.ok = button("Importovat", "primary")
        foot.addWidget(self.summary, 1); foot.addWidget(cancel); foot.addWidget(self.ok)
        lay.addLayout(foot)

        self._build()
        self.tree.itemChanged.connect(lambda *_: self._update())
        self.show_same.toggled.connect(self._toggle_same)
        all_b.clicked.connect(lambda: self._check_all(True))
        none_b.clicked.connect(lambda: self._check_all(False))
        cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self._accept)
        self._toggle_same(False)
        self._update()

    # ------------------------------------------------------------------
    def _build(self):
        bold = QFont(); bold.setBold(True)
        self.leaves: list[tuple[QTreeWidgetItem, ImportItem]] = []
        self.tree.blockSignals(True)
        for key, name in GROUPS:
            items = self.pkg.group(key)
            if not items:
                continue
            n_new = sum(i.status == NEW for i in items)
            n_ch = sum(i.status == CHANGED for i in items)
            parts = []
            if n_new:
                parts.append(f"{n_new} nové")
            if n_ch:
                parts.append(f"{n_ch} změny")
            if not parts:
                parts.append("vše stejné")
            top = QTreeWidgetItem([name, ", ".join(parts), ""])
            top.setFont(0, bold)
            actionable = n_new + n_ch > 0
            top.setFlags(top.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate if actionable
                         else top.flags() & ~Qt.ItemIsUserCheckable)
            self.tree.addTopLevelItem(top)
            if actionable:
                top.setCheckState(0, Qt.Unchecked)
            # nejdřív nové a změněné, stejné na konec
            for it in sorted(items, key=lambda i: {NEW: 0, CHANGED: 1, SAME: 2}[i.status]):
                child = QTreeWidgetItem([it.title, STATUS_TEXT[it.status], it.detail])
                child.setToolTip(0, it.title); child.setToolTip(2, it.detail)
                top.addChild(child)
                if it.status == SAME:
                    # stav musí mít i stejné položky, jinak skupina neukáže zaškrtávátko; v importu se ignorují
                    child.setCheckState(0, Qt.Unchecked)
                    child.setFlags(child.flags() & ~Qt.ItemIsUserCheckable & ~Qt.ItemIsEnabled)
                else:
                    child.setFlags(child.flags() | Qt.ItemIsUserCheckable)
                    default = it.status == NEW and key not in ("settings", "current_order")
                    self.tree.blockSignals(False)   # aby se přepočítal stav skupiny
                    child.setCheckState(0, Qt.Checked if default else Qt.Unchecked)
                    self.tree.blockSignals(True)
                    if it.status == CHANGED:
                        child.setForeground(1, QBrush(QColor(theme.AMBER)))
                        child.setForeground(2, QBrush(QColor(theme.AMBER)))
                    else:
                        child.setForeground(1, QBrush(QColor(theme.EDGE_DARK)))
                self.leaves.append((child, it))
            top.setExpanded(actionable and n_new + n_ch <= 40)
        self.tree.blockSignals(False)

    def _toggle_same(self, show: bool):
        for child, it in self.leaves:
            if it.status == SAME:
                child.setHidden(not show)

    def _check_all(self, on: bool):
        self.tree.blockSignals(True)
        for child, it in self.leaves:
            if it.status != SAME:
                child.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._update()

    def _update(self):
        chosen = [it for child, it in self.leaves if it.status != SAME and child.checkState(0) == Qt.Checked]
        n_new = sum(i.status == NEW and i.group not in ("orders", "settings", "current_order") for i in chosen)
        n_ch = sum(i.status == CHANGED and i.group != "settings" for i in chosen)
        n_ord = sum(i.group == "orders" for i in chosen)
        n_set = sum(i.group == "settings" for i in chosen)
        cur = any(i.group == "current_order" for i in chosen)
        parts = []
        if n_new:
            parts.append(f"nové položky ceníku: {n_new}")
        if n_ch:
            parts.append(f"změny v ceníku: {n_ch}")
        if n_ord:
            parts.append(f"zakázkové listy: {n_ord}")
        if n_set:
            parts.append(f"nastavení: {n_set}")
        if cur:
            parts.append("rozpracovaná zakázka")
        self.summary.setText("Převezme se: " + ", ".join(parts) if parts else "Nic není vybráno.")
        self.ok.setEnabled(bool(parts))
        self._chosen = chosen

    def _accept(self):
        self.selected = list(self._chosen)
        self.accept()
