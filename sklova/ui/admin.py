"""Úprava ceníků – materiály, úkony, vrstvená skla a sazby DPH."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem, QLineEdit,
                               QHeaderView, QAbstractItemView, QMessageBox, QListWidget, QComboBox, QCompleter)

from ..database import Database
from ..domain import EXTRA_CATEGORIES, GlassMaterial, GlassOperation, Layer, num, parse_number
from . import theme
from .widgets import button, label, NumberEdit, color_menu, swatch_icon


@dataclass
class Field:
    header: str
    attr: str
    kind: str = "float"   # text | float | int
    width: int = 90


MATERIAL_FIELDS = [Field("Kategorie", "material_category", "text", 170), Field("Materiál", "material", "text", 200),
                   Field("Síla (mm)", "thickness"), Field("Kč/m²", "material_price_m2"),
                   Field("Řezání Kč/m²", "cutting_price_m2", width=100),
                   Field("Nepr. tvar Kč/m²", "irregular_shape_price_m2", width=110),
                   Field("Kalení Kč/m²", "tempered_price_m2", width=100)]
OPERATION_FIELDS = [Field("Úkon", "operation", "text", 320), Field("Jednotka", "unit", "text", 90),
                    Field("Cena za jednotku", "price_per_unit", width=120)]
LAYER_FIELDS = [Field("Plocha (m²)", "mat_size", width=120), Field("Cena (Kč/m²)", "mat_price", width=120)]


def _fmt(v, kind):
    if kind == "text":
        return str(v)
    return num(v, 4)


def _parse(text: str, kind: str):
    if kind == "text":
        return text
    v = parse_number(text) if text.strip() else 0.0
    if v is None:
        return None
    if kind == "int":
        return int(v) if v == int(v) else None
    return v


class PriceListEditor(QDialog):
    """Tabulka, kde se dá přímo přepisovat. Změněná pole se zvýrazní, dokud se řádek neuloží."""

    def __init__(self, title: str, fields: list[Field], load: Callable[[], list], save: Callable,
                 delete: Callable, add: Callable, factory: Callable[[], object], parent=None,
                 set_color: Callable | None = None, reorder: Callable[[list[int]], None] | None = None,
                 note: str = "", suggestions: dict[str, Callable[[], list[str]]] | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.fields, self.load, self.save_fn, self.delete_fn, self.add_fn, self.factory = \
            fields, load, save, delete, add, factory
        self.set_color_fn, self.reorder_fn = set_color, reorder
        self.suggestions = suggestions or {}
        self.C0 = 1  # první sloupec je barva
        self.changed = False
        self.resize(min(1250, 260 + sum(f.width + 14 for f in fields)), 640)
        lay = QVBoxLayout(self); lay.setContentsMargins(20, 18, 20, 18); lay.setSpacing(10)
        lay.addWidget(label(title, "h1"))
        hint = "Upravte hodnotu přímo v tabulce. Žlutě označená pole ještě nejsou uložená."
        if reorder:
            hint += " Pořadí změníte přetažením řádku za úchyt ⠿ vlevo."
        if note:
            hint += " " + note
        lay.addWidget(label(hint, "muted"))

        self.table = QTableWidget(0, len(fields) + 3)
        self.table.setHorizontalHeaderLabels(["Barva"] + [f.header for f in fields] + ["", ""])
        vh = self.table.verticalHeader()
        vh.setDefaultSectionSize(theme.px(34))
        if reorder:
            vh.setSectionsMovable(True)
            vh.setSectionResizeMode(QHeaderView.Fixed)
            vh.setFixedWidth(theme.px(30))
            vh.setCursor(Qt.OpenHandCursor)
            vh.setToolTip("Přetáhněte řádek nahoru nebo dolů")
            vh.sectionMoved.connect(self._moved)
        else:
            vh.hide()
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        h = self.table.horizontalHeader()
        h.resizeSection(0, 64)
        for i, f in enumerate(fields):
            h.resizeSection(i + self.C0, f.width + 14)
        text_cols = [i for i, f in enumerate(fields) if f.kind == "text"]
        if text_cols:  # nejširší textový sloupec se roztáhne
            h.setSectionResizeMode(max(text_cols, key=lambda i: fields[i].width) + self.C0, QHeaderView.Stretch)
        h.resizeSection(len(fields) + self.C0, 84); h.resizeSection(len(fields) + self.C0 + 1, 84)
        lay.addWidget(self.table, 1)

        lay.addWidget(label("Nová položka", "h2"))
        new_row = QHBoxLayout(); new_row.setSpacing(6)
        self.new_edits: list[QLineEdit] = []
        for f in fields:
            if f.attr in self.suggestions:   # rozbalovací nabídka (např. kategorie) – jde i napsat nová
                e = QComboBox(); e.setEditable(True); e.setInsertPolicy(QComboBox.NoInsert)
                e.addItems(self.suggestions[f.attr]()); e.setCurrentIndex(-1)
                e.lineEdit().setPlaceholderText(f.header); e.setFixedWidth(theme.px(f.width + 8))
            else:
                e = QLineEdit(); e.setPlaceholderText(f.header); e.setFixedWidth(theme.px(f.width + 8))
                if f.kind != "text":
                    e.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.new_edits.append(e); new_row.addWidget(e)
        self.add_btn = button("Přidat", "primary")
        new_row.addWidget(self.add_btn); new_row.addStretch()
        lay.addLayout(new_row)
        self.msg = label("", "muted"); lay.addWidget(self.msg)
        close = button("Zavřít"); close.clicked.connect(self.accept)
        lay.addWidget(close, alignment=Qt.AlignRight)
        self.add_btn.clicked.connect(self._add)
        self._fill()

    # ------------------------------------------------------------------
    def _fill(self) -> None:
        self.rows = self.load()
        vh = self.table.verticalHeader()
        vh.blockSignals(True)
        self.table.setRowCount(len(self.rows))
        for logical in range(len(self.rows)):   # zrušit případné přesunutí řádků z minula
            visual = vh.visualIndex(logical)
            if visual != logical:
                vh.moveSection(visual, logical)
        vh.blockSignals(False)
        self.row_edits: list[list[QLineEdit]] = []
        for r, obj in enumerate(self.rows):
            if self.reorder_fn:
                grip = QTableWidgetItem("⠿"); grip.setTextAlignment(Qt.AlignCenter)
                self.table.setVerticalHeaderItem(r, grip)
            cb = button("", "ghost", "Barva řádku v ceníku")
            cb.setIcon(swatch_icon(getattr(obj, "color", None)))
            cb.clicked.connect(lambda _=False, row=r, b=cb: self._pick_color(row, b))
            self.table.setCellWidget(r, 0, cb)
            edits = []
            for c, f in enumerate(self.fields):
                e = QLineEdit(_fmt(getattr(obj, f.attr), f.kind))
                e.setFrame(False)
                if f.attr in self.suggestions:
                    comp = QCompleter(self.suggestions[f.attr](), e)
                    comp.setCaseSensitivity(Qt.CaseInsensitive); comp.setFilterMode(Qt.MatchContains)
                    e.setCompleter(comp)
                if f.kind != "text":
                    e.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                e.textChanged.connect(lambda _t, row=r: self._mark(row))
                self.table.setCellWidget(r, c + self.C0, e)
                edits.append(e)
            self.row_edits.append(edits)
            save = button("Uložit", "ghost"); save.setEnabled(False)
            save.clicked.connect(lambda _=False, row=r: self._save(row))
            dele = button("Smazat", "danger")
            dele.clicked.connect(lambda _=False, row=r: self._delete(row))
            self.table.setCellWidget(r, len(self.fields) + self.C0, save)
            self.table.setCellWidget(r, len(self.fields) + self.C0 + 1, dele)

    def _mark(self, row: int) -> None:
        obj, dirty, valid = self.rows[row], False, True
        for f, e in zip(self.fields, self.row_edits[row]):
            v = _parse(e.text(), f.kind)
            bad = v is None
            changed = bad or v != getattr(obj, f.attr)
            e.setProperty("changed", "true" if changed else "false")
            e.setToolTip("Hodnota musí být číslo" if bad else "")
            e.style().unpolish(e); e.style().polish(e)
            dirty |= changed; valid &= not bad
        self.table.cellWidget(row, len(self.fields) + self.C0).setEnabled(dirty and valid)

    def _pick_color(self, row: int, btn) -> None:
        obj = self.rows[row]

        def pick(key):
            obj.color = key
            if self.set_color_fn:
                self.set_color_fn(obj)
            btn.setIcon(swatch_icon(key))
            self.changed = True
            self.msg.setText("Barva uložena.")
        color_menu(self, getattr(obj, "color", None), pick).exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _moved(self, *_):
        vh = self.table.verticalHeader()
        ids = [self.rows[vh.logicalIndex(v)].id for v in range(len(self.rows))]
        self.reorder_fn(ids)
        self.changed = True
        self.msg.setText("Pořadí uloženo.")

    def _save(self, row: int) -> None:
        obj = self.rows[row]
        for f, e in zip(self.fields, self.row_edits[row]):
            setattr(obj, f.attr, _parse(e.text(), f.kind))
        self.save_fn(obj)
        self.changed = True
        self.msg.setText("Změny uloženy.")
        self._fill()

    def _delete(self, row: int) -> None:
        obj = self.rows[row]
        name = _fmt(getattr(obj, self.fields[0].attr), self.fields[0].kind)
        if QMessageBox.question(self, "Smazat položku", f"Opravdu smazat položku „{name.strip()}“?") \
                == QMessageBox.Yes:
            self.delete_fn(obj)
            self.changed = True
            self.msg.setText("Položka smazána.")
            self._fill()

    def _add(self) -> None:
        obj = self.factory()
        for f, e in zip(self.fields, self.new_edits):
            v = _parse(e.currentText() if isinstance(e, QComboBox) else e.text(), f.kind)
            if v is None:
                self.msg.setText(f"Pole „{f.header}“ musí být číslo.")
                e.setFocus(); return
            setattr(obj, f.attr, v)
        if self.fields[0].kind == "text" and not str(getattr(obj, self.fields[0].attr)).strip():
            self.msg.setText(f"Vyplňte pole „{self.fields[0].header}“."); return
        self.add_fn(obj)
        for e in self.new_edits:
            if isinstance(e, QComboBox):
                e.setCurrentIndex(-1); e.clearEditText()
            else:
                e.clear()
        self.changed = True
        self.msg.setText("Položka přidána.")
        self._fill()
        self.table.scrollToBottom()


def materials_editor(db: Database, parent=None) -> PriceListEditor:
    return PriceListEditor("Ceník materiálů", MATERIAL_FIELDS, db.materials, db.update_material,
                           lambda m: db.delete_material(m.id), db.add_material,
                           lambda: GlassMaterial("", "", 0, 0, 0, 0, 0, 999), parent,
                           set_color=lambda m: db.set_color("Material", m.id, m.color),
                           reorder=lambda ids: db.reorder("Material", ids),
                           suggestions={"material_category": lambda: material_categories(db.materials())})


def material_categories(materials) -> list[str]:
    """Kategorie z ceníku + vždy nabízené (Rámování, Autozrcátka), bez duplicit."""
    out: list[str] = []
    for c in [m.material_category.strip() for m in materials] + list(EXTRA_CATEGORIES):
        if c and c.lower() not in [x.lower() for x in out]:
            out.append(c)
    return out


def operations_editor(db: Database, parent=None) -> PriceListEditor:
    return PriceListEditor("Ceník úkonů", OPERATION_FIELDS, db.operations, db.update_operation,
                           lambda o: db.delete_operation(o.id), db.add_operation,
                           lambda: GlassOperation("", "", 0), parent,
                           set_color=lambda o: db.set_color("Operation", o.id, o.color),
                           reorder=lambda ids: db.reorder("Operation", ids))


def layers_editor(db: Database, parent=None) -> PriceListEditor:
    return PriceListEditor("Ceník práce na vrstvených sklech", LAYER_FIELDS, db.layers, db.update_layer,
                           lambda l: db.delete_layer(l.id), db.add_layer, lambda: Layer(0, 0), parent,
                           set_color=lambda l: db.set_color("LayersWork", l.id, l.color),
                           note="Řádky jsou seřazené podle plochy – podle ní se hledá cena.")


class DphDialog(QDialog):
    """Správa sazeb DPH. První sazba v seznamu je výchozí."""

    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        self.changed = False
        self.setWindowTitle("Sazby DPH")
        self.resize(theme.size(360, 380))
        lay = QVBoxLayout(self); lay.setContentsMargins(20, 18, 20, 18); lay.setSpacing(10)
        lay.addWidget(label("Sazby DPH", "h1"))
        lay.addWidget(label("První sazba se při spuštění vybere jako výchozí.", "muted"))
        self.list = QListWidget(); lay.addWidget(self.list, 1)
        self.del_btn = button("Smazat vybranou", "danger"); lay.addWidget(self.del_btn, alignment=Qt.AlignRight)
        row = QHBoxLayout()
        self.edit = NumberEdit("např. 21"); self.edit.setFixedWidth(theme.px(100))
        self.add_btn = button("Přidat sazbu", "primary")
        row.addWidget(self.edit); row.addWidget(label("%")); row.addStretch(); row.addWidget(self.add_btn)
        lay.addLayout(row)
        close = button("Zavřít"); close.clicked.connect(self.accept)
        lay.addWidget(close, alignment=Qt.AlignRight)
        self.edit.valueChanged.connect(lambda v: self.add_btn.setEnabled(v is not None))
        self.add_btn.clicked.connect(self._add)
        self.del_btn.clicked.connect(self._delete)
        self.add_btn.setEnabled(False)
        self._fill()

    def _fill(self) -> None:
        self.values = self.db.dph_values()
        self.list.clear()
        for v in self.values:
            self.list.addItem(f"{num(v)} %")
        self.del_btn.setEnabled(bool(self.values))

    def _add(self) -> None:
        v = self.edit.value()
        if v is not None:
            self.db.add_dph(v); self.edit.clear(); self.changed = True; self._fill()

    def _delete(self) -> None:
        i = self.list.currentRow()
        if 0 <= i < len(self.values):
            self.db.delete_dph(self.values[i]); self.changed = True; self._fill()
