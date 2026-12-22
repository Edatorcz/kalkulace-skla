"""Dialogy pro sestavení zakázky."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
                               QLineEdit, QCheckBox, QDialogButtonBox, QFrame, QComboBox, QScrollArea)

from ..domain import (ID_CUTTING, MIN_PRICE, GlassMaterial, OrderMaterial, OrderOperation, input_unit, money,
                      num, quantity_from_input)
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
class _UndoableItemDialog(QDialog):
    """Okno, které mění úkony kusu skla: Hotovo = ponechat, Zrušit / zavření = vrátit (po dotazu)."""

    def _snapshot(self) -> None:
        it = self.item
        self._snap = ([(o, o.size, o.price, o.operation) for o in it.glass_operations], list(it.glass_operations))

    def _changed(self) -> bool:
        ops, order = self._snap
        if order != self.item.glass_operations:
            return True
        return any((o.size, o.price, o.operation) != (s, p, op) for o, s, p, op in ops)

    def _restore(self) -> None:
        ops, order = self._snap
        for o, size, price, op in ops:
            o.size, o.price, o.operation = size, price, op
        self.item.glass_operations[:] = order

    def _cancel(self) -> None:
        self._restore()
        super().reject()

    def reject(self) -> None:   # Esc nebo křížek
        if not self._changed():
            return super().reject()
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle("Neuložené změny"); box.setText("Ponechat provedené změny úkonů?")
        keep = box.addButton("Ponechat", QMessageBox.AcceptRole)
        drop = box.addButton("Zahodit změny", QMessageBox.DestructiveRole)
        box.addButton("Zpět", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is keep:
            self.accept()
        elif box.clickedButton() is drop:
            self._cancel()


def selected_objects(view) -> list:
    """Všechny vybrané řádky tabulky (v pořadí, jak jsou v tabulce)."""
    sm = view.selectionModel()
    if sm is None:
        return []
    rows = sorted(sm.selectedRows(), key=lambda i: i.row())
    return [view.model().data(i, Qt.UserRole) for i in rows]


class CountDialog(QDialog):
    """Zadání množství u jednoho nebo více úkonů s cenou za jednotku."""

    def __init__(self, ops, parent=None):
        super().__init__(parent)
        ops = ops if isinstance(ops, list) else [ops]
        self.ops = ops
        self.setWindowTitle("Množství")
        self.quantities: dict[int, float] = {}
        if len(ops) == 1:
            op = ops[0]
            lay = _title(self, op.operation.operation.strip(), f"{num(op.operation.price_per_unit, 3)} Kč / {op.unit}")
        else:
            lay = _title(self, "Množství úkonů", "Zadejte množství u každého úkonu. Prázdné pole = úkon se nepřidá.")
        grid = QGridLayout(); grid.setHorizontalSpacing(10); grid.setVerticalSpacing(6)
        self.edits: list[tuple[OrderOperation, NumberEdit, QLabel]] = []
        for r, op in enumerate(ops):
            u = input_unit(op.unit)
            e = NumberEdit("0"); e.setFixedWidth(theme.px(110))
            pv = label("", "muted")
            name = op.operation.operation.strip() if len(ops) > 1 else "Počet / velikost"
            grid.addWidget(label(name), r, 0)
            grid.addWidget(e, r, 1)
            grid.addWidget(label(u, "muted"), r, 2)
            grid.addWidget(pv, r, 3)
            e.valueChanged.connect(lambda _v: self._update())
            self.edits.append((op, e, pv))
        grid.setColumnStretch(3, 1)
        grid.setColumnMinimumWidth(3, theme.px(190))
        lay.addLayout(grid)
        row = QHBoxLayout(); row.addStretch()
        self.ok = button("Přidat úkon" if len(ops) == 1 else "Přidat úkony", "primary"); cancel = button("Zrušit")
        cancel.setAutoDefault(False); self.ok.setDefault(True)
        row.addWidget(cancel); row.addWidget(self.ok)
        lay.addLayout(row)
        cancel.clicked.connect(self.reject); self.ok.clicked.connect(self.accept)
        self.setMinimumWidth(theme.px(520))
        self._update()
        self.edits[0][1].setFocus()

    @property
    def quantity(self) -> float:
        """Množství prvního úkonu (pro jednoduché použití)."""
        return self.quantities.get(0, 0.0)

    def _update(self) -> None:
        self.quantities = {}
        for i, (op, e, pv) in enumerate(self.edits):
            v = e.value() or 0
            if v:
                q = quantity_from_input(op.unit, v)
                self.quantities[i] = q
                pv.setText(f"= {num(q, 3)} {op.unit} · {money(q * op.operation.price_per_unit)}")
            else:
                pv.setText("")
        self.ok.setEnabled(bool(self.quantities))


class EditOperationDialog(QDialog):
    """Úprava už přidaného úkonu – množství a cena za jednotku, cena se hned přepočítá."""

    def __init__(self, op: OrderOperation, item: OrderMaterial, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Upravit úkon")
        self.op, self.item = op, item
        lay = _title(self, op.operation.operation.strip(), "Změna se projeví jen v této zakázce, ceník zůstane beze změny.")
        grid = QGridLayout(); grid.setHorizontalSpacing(10); grid.setVerticalSpacing(8)
        self.u = input_unit(op.unit)
        shown = op.size / 10.0 if op.unit.strip().upper() == "MM" else op.size
        self.qty = NumberEdit("0"); self.qty.setFixedWidth(theme.px(120)); self.qty.set_value(shown)
        self.ppu = NumberEdit("0"); self.ppu.setFixedWidth(theme.px(120)); self.ppu.set_value(op.operation.price_per_unit)
        grid.addWidget(label("Množství"), 0, 0); grid.addWidget(self.qty, 0, 1); grid.addWidget(label(self.u, "muted"), 0, 2)
        grid.addWidget(label("Cena za jednotku"), 1, 0); grid.addWidget(self.ppu, 1, 1)
        grid.addWidget(label(f"Kč / {op.unit}", "muted"), 1, 2)
        grid.setColumnStretch(3, 1)
        lay.addLayout(grid)
        self.preview = label("", "price"); lay.addWidget(self.preview)
        self.note = label("", "muted"); self.note.setWordWrap(True); lay.addWidget(self.note)
        row = QHBoxLayout(); row.addStretch()
        self.ok = button("Uložit změnu", "primary"); cancel = button("Zrušit")
        cancel.setAutoDefault(False); self.ok.setDefault(True)
        row.addWidget(cancel); row.addWidget(self.ok)
        lay.addLayout(row)
        cancel.clicked.connect(self.reject); self.ok.clicked.connect(self._save)
        self.setMinimumWidth(theme.px(460))
        self.qty.valueChanged.connect(lambda _: self._update())
        self.ppu.valueChanged.connect(lambda _: self._update())
        self._update()
        self.qty.setFocus(); self.qty.selectAll()

    def _values(self):
        q, p = self.qty.value(), self.ppu.value()
        if q is None or p is None or q <= 0 or p < 0:
            return None
        return quantity_from_input(self.op.unit, q), p

    def _price(self, qty: float, ppu: float) -> float:
        price = qty * ppu
        if self.op.operation.id == ID_CUTTING and not self.item.is_small:
            price = max(price, MIN_PRICE)
        return price

    def _update(self) -> None:
        v = self._values()
        self.ok.setEnabled(v is not None)
        if v is None:
            self.preview.setText("Zadejte množství a cenu."); self.note.setText(""); return
        q, p = v
        price = self._price(q, p)
        self.preview.setText(f"Cena úkonu: {money(price)}")
        self.note.setText("Řezání má minimální cenu 50 Kč." if price > q * p + 1e-9 else "")

    def _save(self) -> None:
        v = self._values()
        if v is None:
            return
        q, p = v
        op = self.op
        op.size = q
        op.operation = replace(op.operation, price_per_unit=p)   # kopie – ceník se nemění
        if op.is_final_price:
            op.price = self._price(q, p)
        self.item._rebalance_edges()
        self.accept()


# ---------------------------------------------------------------------------
class OperationsDialog(_UndoableItemDialog):
    """Výběr úkonů k jednomu kusu skla (původní okno AddOperation)."""

    def __init__(self, item: OrderMaterial, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Úkony")
        self.resize(theme.size(980, 580))
        self.item = item
        self._snapshot()
        m = item.glass_material
        lay = _title(self, f"Úkony – {m.material.strip()} {num(m.thickness)} mm",
                     f"Plocha {num(item.size, 4)} m²" + (f" · {item.side_label} cm" if item.has_sides else ""))
        cols = QHBoxLayout(); cols.setSpacing(16)

        left = QVBoxLayout()
        left.addWidget(label("Nabídka úkonů", "h2"))
        self.search = QLineEdit(); self.search.setPlaceholderText("Hledat úkon…")
        self.search.setClearButtonEnabled(True)
        left.addWidget(self.search)
        self.src_model = SimpleTableModel([
            ("Úkon", lambda o: o.operation.operation.strip()),
            ("Jednotka", lambda o: o.unit),
            ("Cena / jedn.", lambda o: num(o.operation.price_per_unit, 3)),
            ("Cena", lambda o: money(o.total) if o.is_final_price else "dle množství"),
        ], item.possible_operations, numeric_from=2)
        self.src_proxy = FilterProxy(); self.src_proxy.setSourceModel(self.src_model)
        self.src = make_table(self.src_proxy, 0)
        self.src.setSelectionMode(QAbstractItemView.MultiSelection)   # klik = přidat do výběru
        left.addWidget(self.src)
        srow = QHBoxLayout()
        srow.addWidget(label("Kliknutím vyberete i víc úkonů najednou.", "muted"))
        srow.addStretch()
        self.clear_sel = button("Zrušit výběr", "ghost")
        self.add_btn = button("Přidat úkon", "primary")
        srow.addWidget(self.clear_sel); srow.addWidget(self.add_btn)
        left.addLayout(srow)
        cols.addLayout(left, 5)

        right = QVBoxLayout()
        right.addWidget(label("Na tomto kusu", "h2"))
        self.dst_model = SimpleTableModel([
            ("Úkon", lambda o: o.operation.operation.strip()),
            ("Množství", lambda o: f"{num(o.size, 3)} {o.unit}"),
            ("Cena", lambda o: money(o.total)),
        ], [], numeric_from=1)
        self.dst = make_table(self.dst_model, 0)
        self.dst.setToolTip("Dvojklikem úkon upravíte")
        right.addWidget(self.dst)
        foot = QHBoxLayout()
        self.sum_lbl = label("", "price")
        self.edit_btn = button("Upravit…", "ghost", "Změnit množství nebo cenu vybraného úkonu")
        self.del_btn = button("Odebrat", "danger")
        foot.addWidget(self.sum_lbl); foot.addStretch(); foot.addWidget(self.edit_btn); foot.addWidget(self.del_btn)
        right.addLayout(foot)
        cols.addLayout(right, 4)
        lay.addLayout(cols)

        bottom = QHBoxLayout(); bottom.addStretch()
        cancel = button("Zrušit", None, "Zavřít a vrátit úkony do stavu před otevřením okna")
        close = button("Hotovo", "primary")
        cancel.setAutoDefault(False); close.setAutoDefault(False)
        cancel.clicked.connect(self._cancel); close.clicked.connect(self.accept)
        bottom.addWidget(cancel); bottom.addWidget(close)
        lay.addLayout(bottom)

        self.search.textChanged.connect(lambda t: self.src_proxy.set_filter(t))
        self.add_btn.clicked.connect(self._add)
        self.clear_sel.clicked.connect(self.src.clearSelection)
        self.src.doubleClicked.connect(self._add_one)
        self.src.selectionModel().selectionChanged.connect(lambda *_: self._sel_changed())
        self.del_btn.clicked.connect(self._delete)
        self.edit_btn.clicked.connect(self._edit)
        self.dst.doubleClicked.connect(lambda _: self._edit())
        self.dst.selectionModel().currentChanged.connect(lambda *_: self._refresh_buttons())
        self._refresh()
        self._sel_changed()

    def _sel_changed(self) -> None:
        n = len(selected_objects(self.src))
        self.add_btn.setText(f"Přidat {n} úkony" if 1 < n < 5 else f"Přidat {n} úkonů" if n >= 5 else "Přidat úkon")
        self.add_btn.setEnabled(n > 0)
        self.clear_sel.setVisible(n > 1)

    def _refresh(self) -> None:
        self.dst_model.set_rows(self.item.glass_operations)
        self.sum_lbl.setText(f"Úkony za kus: {money(sum(o.total for o in self.item.glass_operations))}")
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        cur = selected_object(self.dst)
        self.del_btn.setEnabled(bool(self.item.glass_operations))
        self.edit_btn.setEnabled(cur is not None and not cur.is_edge_balance)

    def _add_ops(self, ops: list[OrderOperation]) -> None:
        fixed = [o for o in ops if o.is_final_price]
        counted = [o for o in ops if not o.is_final_price]
        for op in fixed:
            self.item.add_from_catalogue(op)
        if counted:
            dlg = CountDialog(counted, self)
            if dlg.exec() == QDialog.Accepted:
                for i, q in dlg.quantities.items():
                    self.item.add_from_catalogue(counted[i], q)
        self.src.clearSelection()
        self._refresh()

    def _add(self) -> None:
        ops = selected_objects(self.src)
        if ops:
            self._add_ops(ops)

    def _add_one(self, index) -> None:
        op = self.src.model().data(index, Qt.UserRole)
        if op is not None:
            self._add_ops([op])

    def _edit(self) -> None:
        op = selected_object(self.dst)
        if op is None or op.is_edge_balance:
            return
        if EditOperationDialog(op, self.item, self).exec() == QDialog.Accepted:
            self._refresh()

    def _delete(self) -> None:
        op = selected_object(self.dst)
        if op is None and self.item.glass_operations:
            op = self.item.glass_operations[-1]
        if op is not None and not op.is_edge_balance:
            self.item.delete_operation(op)
        self._refresh()


# ---------------------------------------------------------------------------
class EdgeDialog(_UndoableItemDialog):
    """Opracování hran po stranách (původně "HranoHrátky")."""

    def __init__(self, item: OrderMaterial, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Hrany")
        self.resize(theme.size(860, 540))
        self.item = item
        self._snapshot()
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
        self.summary.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        sa = QScrollArea(); sa.setWidgetResizable(True); sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(self.summary); sa.setStyleSheet("QScrollArea { background: transparent; }")
        sa.viewport().setAutoFillBackground(False); self.summary.setAutoFillBackground(False)
        right.addWidget(sa, 1)
        body.addLayout(right, 3)
        lay.addLayout(body)
        bottom = QHBoxLayout(); bottom.addStretch()
        cancel = button("Zrušit", None, "Zavřít a vrátit hrany do stavu před otevřením okna")
        done = button("Hotovo", "primary")
        cancel.clicked.connect(self._cancel); done.clicked.connect(self.accept)
        bottom.addWidget(cancel); bottom.addWidget(done)
        lay.addLayout(bottom)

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
