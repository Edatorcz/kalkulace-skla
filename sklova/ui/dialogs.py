"""Dialogy pro sestavení zakázky."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLineEdit, QCheckBox,
                               QDialogButtonBox, QFrame, QComboBox)

from ..domain import (GlassMaterial, OrderMaterial, OrderOperation, input_unit, money, num,
                      quantity_from_input)
from . import theme
from .widgets import (GlassPane, NumberEdit, button, label, SimpleTableModel, FilterProxy, make_table,
                      selected_object, MATERIAL_COLUMNS)


def _title(dlg: QDialog, text: str, sub: str | None = None) -> QVBoxLayout:
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(12)
    lay.addWidget(label(text, "h1"))
    if sub:
        lay.addWidget(label(sub, "muted"))
    return lay


# ---------------------------------------------------------------------------
class CountDialog(QDialog):
    """Zadání množství u úkonu s cenou za jednotku."""

    def __init__(self, op: OrderOperation, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Množství")
        self.op = op
        self.quantity = 0.0
        u = input_unit(op.unit)
        lay = _title(self, op.operation.operation.strip(), f"{num(op.operation.price_per_unit, 3)} Kč / {op.unit}")
        row = QHBoxLayout()
        self.edit = NumberEdit("0"); self.edit.setFixedWidth(theme.px(120))
        row.addWidget(label(f"Počet / velikost ({u})")); row.addWidget(self.edit); row.addStretch()
        lay.addLayout(row)
        self.preview = label("", "muted"); lay.addWidget(self.preview)
        bb = QDialogButtonBox()
        self.ok = button("Přidat úkon", "primary"); cancel = button("Zrušit")
        bb.addButton(cancel, QDialogButtonBox.RejectRole); bb.addButton(self.ok, QDialogButtonBox.AcceptRole)
        lay.addWidget(bb)
        self.edit.valueChanged.connect(self._update)
        bb.rejected.connect(self.reject); self.ok.clicked.connect(self.accept)
        self._update(None)
        self.edit.setFocus()

    def _update(self, v) -> None:
        v = v or 0
        self.quantity = quantity_from_input(self.op.unit, v)
        self.ok.setEnabled(v != 0)
        self.preview.setText(f"= {num(self.quantity, 3)} {self.op.unit} · {money(self.quantity * self.op.operation.price_per_unit)}" if v else "")


# ---------------------------------------------------------------------------
class OperationsDialog(QDialog):
    """Výběr úkonů k jednomu kusu skla (původní okno AddOperation)."""

    def __init__(self, item: OrderMaterial, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Úkony")
        self.resize(theme.size(940, 560))
        self.item = item
        m = item.glass_material
        lay = _title(self, f"Úkony – {m.material.strip()} {num(m.thickness)} mm",
                     f"Plocha {num(item.size, 4)} m²" + (f" · {item.side_label} cm" if item.has_sides else ""))
        cols = QHBoxLayout(); cols.setSpacing(16)

        left = QVBoxLayout()
        left.addWidget(label("Nabídka úkonů", "h2"))
        self.search = QLineEdit(); self.search.setPlaceholderText("Hledat úkon…")
        left.addWidget(self.search)
        self.src_model = SimpleTableModel([
            ("Úkon", lambda o: o.operation.operation.strip()),
            ("Jednotka", lambda o: o.unit),
            ("Cena / jedn.", lambda o: num(o.operation.price_per_unit, 3)),
            ("Cena", lambda o: money(o.total) if o.is_final_price else "dle množství"),
        ], item.possible_operations, numeric_from=2)
        self.src_proxy = FilterProxy(); self.src_proxy.setSourceModel(self.src_model)
        self.src = make_table(self.src_proxy, 0)
        left.addWidget(self.src)
        self.add_btn = button("Přidat úkon", "primary")
        left.addWidget(self.add_btn, alignment=Qt.AlignRight)
        cols.addLayout(left, 5)

        right = QVBoxLayout()
        right.addWidget(label("Na tomto kusu", "h2"))
        self.dst_model = SimpleTableModel([
            ("Úkon", lambda o: o.operation.operation.strip()),
            ("Množství", lambda o: f"{num(o.size, 3)} {o.unit}"),
            ("Cena", lambda o: money(o.total)),
        ], [], numeric_from=1)
        self.dst = make_table(self.dst_model, 0)
        right.addWidget(self.dst)
        foot = QHBoxLayout()
        self.sum_lbl = label("", "price")
        self.del_btn = button("Odebrat", "danger")
        foot.addWidget(self.sum_lbl); foot.addStretch(); foot.addWidget(self.del_btn)
        right.addLayout(foot)
        cols.addLayout(right, 4)
        lay.addLayout(cols)

        close = button("Hotovo"); close.clicked.connect(self.accept)
        lay.addWidget(close, alignment=Qt.AlignRight)

        self.search.textChanged.connect(lambda t: self.src_proxy.set_filter(t))
        self.add_btn.clicked.connect(self._add)
        self.src.doubleClicked.connect(lambda _: self._add())
        self.del_btn.clicked.connect(self._delete)
        self._refresh()

    def _refresh(self) -> None:
        self.dst_model.set_rows(self.item.glass_operations)
        self.sum_lbl.setText(f"Úkony za kus: {money(sum(o.total for o in self.item.glass_operations))}")
        self.del_btn.setEnabled(bool(self.item.glass_operations))

    def _add(self) -> None:
        op = selected_object(self.src)
        if op is None:
            return
        if op.is_final_price:
            self.item.add_from_catalogue(op)
        else:
            dlg = CountDialog(op, self)
            if dlg.exec() == QDialog.Accepted and dlg.quantity:
                self.item.add_from_catalogue(op, dlg.quantity)
        self._refresh()

    def _delete(self) -> None:
        op = selected_object(self.dst)
        if op is None and self.item.glass_operations:
            op = self.item.glass_operations[-1]
        if op is not None and not op.is_edge_balance:
            self.item.delete_operation(op)
        self._refresh()


# ---------------------------------------------------------------------------
class EdgeDialog(QDialog):
    """Opracování hran po stranách (původně "HranoHrátky")."""

    def __init__(self, item: OrderMaterial, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Hrany")
        self.resize(theme.size(820, 470))
        self.item = item
        self.edges = item.edge_catalogue()
        lay = _title(self, "Opracování hran",
                     "Vyberte úkon a klikněte na hrany v nákresu, nebo je zaškrtněte vpravo.")
        body = QHBoxLayout(); body.setSpacing(18)

        self.pane = GlassPane(item.side_a, item.side_b, interactive=True)
        self.pane.show_lengths = True
        self.pane.set_geom(item.geom)
        self.pane.sideClicked.connect(self._toggle_side)
        body.addWidget(self.pane, 5)

        right = QVBoxLayout(); right.setSpacing(10)
        right.addWidget(label("Úkon", "h2"))
        self.combo = QComboBox()
        for e in self.edges:
            self.combo.addItem(f"{e.operation.strip()}  ({num(e.price_per_unit, 3)} Kč/mm)")
        right.addWidget(self.combo)
        grid = QGridLayout(); grid.setVerticalSpacing(6)
        self.checks: dict[str, QCheckBox] = {}
        for i, s in enumerate(item.SIDES):
            cb = QCheckBox(f"Strana {s}")
            self.checks[s] = cb
            grid.addWidget(cb, i, 0)
            grid.addWidget(label(f"{num(item.side_length_mm(s) / 10)} cm", "muted"), i, 1)
            cb.toggled.connect(lambda on, side=s: self._set(side, on))
        right.addLayout(grid)
        self.all = QCheckBox("Všechny strany")
        self.all.toggled.connect(self._set_all)
        right.addWidget(self.all)
        right.addSpacing(8)
        self.summary = label("", "muted"); self.summary.setWordWrap(True)
        right.addWidget(self.summary)
        right.addStretch()
        body.addLayout(right, 3)
        lay.addLayout(body)
        done = button("Hotovo", "primary"); done.clicked.connect(self.accept)
        lay.addWidget(done, alignment=Qt.AlignRight)

        self.combo.currentIndexChanged.connect(lambda _: self._sync())
        if not self.edges:
            self.combo.addItem("V ceníku není žádný úkon v mm")
            self.combo.setEnabled(False)
            for cb in self.checks.values():
                cb.setEnabled(False)
            self.all.setEnabled(False)
        self._sync()

    def _edge(self):
        i = self.combo.currentIndex()
        return self.edges[i] if 0 <= i < len(self.edges) else None

    def _sync(self) -> None:
        edge = self._edge()
        on = {s: bool(edge and self.item.side_operation(edge, s)) for s in self.item.SIDES}
        for s, cb in self.checks.items():
            cb.blockSignals(True); cb.setChecked(on[s]); cb.blockSignals(False)
        self.all.blockSignals(True); self.all.setChecked(all(on.values())); self.all.blockSignals(False)
        self.pane.set_geom(self.item.geom, {s for s, v in on.items() if v})
        lines = [f"{o.operation.operation.strip()}:  {money(o.total)}"
                 for o in self.item.glass_operations if o.side or o.is_edge_balance]
        self.summary.setText("\n".join(lines) if lines else "Zatím bez opracování hran.")

    def _set(self, side: str, on: bool) -> None:
        edge = self._edge()
        if edge:
            self.item.set_side_operation(edge, side, on)
        self._sync()

    def _set_all(self, on: bool) -> None:
        edge = self._edge()
        if edge:
            for s in self.item.SIDES:
                self.item.set_side_operation(edge, s, on)
        self._sync()

    def _toggle_side(self, side: str) -> None:
        edge = self._edge()
        if edge:
            self._set(side, self.item.side_operation(edge, side) is None)


# ---------------------------------------------------------------------------
class MaterialPickerDialog(QDialog):
    """Výběr materiálu pro novou vrstvu nebo záměnu materiálu."""

    def __init__(self, materials: list[GlassMaterial], title: str, action: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(theme.size(900, 520))
        self.chosen: GlassMaterial | None = None
        lay = _title(self, title)
        self.search = QLineEdit(); self.search.setPlaceholderText("Hledat materiál…")
        lay.addWidget(self.search)
        self.model = SimpleTableModel(MATERIAL_COLUMNS, materials, numeric_from=2)
        self.proxy = FilterProxy(); self.proxy.setSourceModel(self.model)
        self.table = make_table(self.proxy, 0)
        lay.addWidget(self.table)
        row = QHBoxLayout(); row.addStretch()
        cancel = button("Zrušit"); self.ok = button(action, "primary")
        row.addWidget(cancel); row.addWidget(self.ok)
        lay.addLayout(row)
        self.search.textChanged.connect(lambda t: self.proxy.set_filter(t))
        cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self._choose)
        self.table.doubleClicked.connect(lambda _: self._choose())
        self.search.setFocus()

    def _choose(self) -> None:
        m = selected_object(self.table)
        if m is not None:
            self.chosen = m
            self.accept()
