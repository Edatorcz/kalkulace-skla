"""Stránka „Rozpracované zakázky“ – karty s náhledem, otevření, přejmenování, smazání."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QMessageBox, QScrollArea, QVBoxLayout, QWidget)

from ..drafts import Draft, delete_draft, list_drafts, rename_draft
from ..domain import money
from ..shapes import polygon
from ..storage import _geom_from
from . import theme
from ..colors import ITEM_COLORS
from .widgets import GlassPane, button, color_tint, label

MAX_PANES = 7


class OrderPreview(QFrame):
    """Náhled zakázky: nákresy skel v barvách položek (bez potřeby ceníku)."""

    def __init__(self, data: dict):
        super().__init__()
        self.setObjectName("DraftPreview")
        self.setFixedHeight(theme.px(96))
        lay = QHBoxLayout(self); lay.setContentsMargins(10, 8, 10, 8); lay.setSpacing(6)
        shown = 0
        total = sum(len(l.get("items", [])) for l in data.get("lists", []))
        for l in data.get("lists", []):
            for it in l.get("items", []):
                if shown >= MAX_PANES:
                    break
                lay.addWidget(self._pane(it, l.get("color"), l.get("count", 1)))
                shown += 1
        if total > shown:
            more = label(f"+{total - shown}", "h2"); more.setAlignment(Qt.AlignCenter)
            lay.addWidget(more)
        if total == 0:
            empty = label("prázdná zakázka", "muted"); empty.setAlignment(Qt.AlignCenter)
            lay.addWidget(empty, 1)
        lay.addStretch()

    @staticmethod
    def _pane(item: dict, color: str | None, count: int) -> QWidget:
        box = QFrame(); box.setObjectName("PreviewItem")
        tint = color_tint(color)
        box.setStyleSheet(f"QFrame#PreviewItem {{ background: {tint or 'transparent'}; border-radius: 6px; }}")
        v = QVBoxLayout(box); v.setContentsMargins(3, 3, 3, 1); v.setSpacing(0)
        pane = GlassPane()
        geom = _geom_from(item.get("geom"))
        sides = item.get("sides") or [0, 0, 0, 0]
        if geom is None and sides[0]:
            w, h = sides[0] * 100, sides[1] * 100
            geom = polygon("Obdélník", [(0, 0), (w, 0), (w, h), (0, h)])
        lit = {o.get("side") for o in item.get("operations", []) if o.get("side")}
        pane.set_geom(geom, lit, geom is not None)
        pane.setFixedSize(theme.px(56), theme.px(46))
        v.addWidget(pane, alignment=Qt.AlignCenter)
        mat = item.get("material", {})
        thick = mat.get("thickness", 0)
        thick_s = (str(int(thick)) if float(thick).is_integer() else str(thick).replace(".", ",")) + " mm"
        cap = QLabel(f"{count}× · {thick_s}" if count > 1 else thick_s)
        cap.setProperty("role", "muted"); cap.setAlignment(Qt.AlignCenter)
        cap.setStyleSheet(f"font-size: {theme.pt(7.5)}pt; background: transparent;")
        v.addWidget(cap)
        box.setToolTip(f"{mat.get('material', '').strip()} {thick_s}" + (f", {count} ks" if count > 1 else ""))
        return box


class DraftCard(QFrame):
    clicked = Signal(object)
    activated = Signal(object)

    def __init__(self, draft: Draft, is_open: bool):
        super().__init__()
        self.draft = draft
        self.setObjectName("DraftCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedWidth(theme.px(300))
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 12); v.setSpacing(4)
        v.addWidget(OrderPreview(draft.data))
        body = QVBoxLayout(); body.setContentsMargins(14, 6, 14, 0); body.setSpacing(3)
        title = label(draft.name, "h2"); title.setWordWrap(True)
        body.addWidget(title)
        meta = f"Upraveno {draft.modified:%d.%m.%Y %H:%M}"
        body.addWidget(label(meta, "muted"))
        pcs = draft.pieces
        body.addWidget(label(f"{pcs} ks skla v {draft.positions} položkách" if pcs else "bez skla", "muted"))
        total = draft.total_with_dph
        row = QHBoxLayout()
        price = label(money(total) + " s DPH" if total is not None else "", "price")
        row.addWidget(price); row.addStretch()
        tags = []
        if is_open:
            tags.append("otevřená")
        if draft.editing_path:
            tags.append("úprava listu")
        if tags:
            row.addWidget(label(" · ".join(tags), "amber"))
        body.addLayout(row)
        v.addLayout(body)
        self.set_selected(False)

    def set_selected(self, on: bool):
        border = theme.EDGE if on else theme.RULE
        width = 2 if on else 1
        color = self.draft.color
        top = f" border-top: 5px solid {ITEM_COLORS[color][1]};" if color in ITEM_COLORS else ""
        self.setStyleSheet(
            f"QFrame#DraftCard {{ background: {theme.SURFACE}; border: {width}px solid {border};{top} border-radius: 8px; }}"
            f" QFrame#DraftPreview {{ background: {theme.FROST}; border: none; border-bottom: 1px solid {theme.RULE};"
            f" border-top-left-radius: 8px; border-top-right-radius: 8px; }}")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.activated.emit(self)


class DraftsDialog(QDialog):
    """Výběr uložené rozpracované zakázky. Výsledek: chosen (Draft) nebo new_order=True."""

    def __init__(self, open_ids: set[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Rozpracované zakázky")
        self.resize(theme.size(1010, 700))
        self.open_ids = open_ids
        self.chosen: Draft | None = None
        self.new_order = False
        self.new_window = False   # otevřít ve zvláštním okně
        self.selected: DraftCard | None = None
        self.cards: list[DraftCard] = []
        lay = QVBoxLayout(self); lay.setContentsMargins(20, 18, 20, 18); lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(label("Rozpracované zakázky", "h1")); head.addStretch()
        new = button("+ Nová zakázka", "ghost"); new.clicked.connect(self._new)
        head.addWidget(new)
        lay.addLayout(head)
        self.search = QLineEdit(); self.search.setPlaceholderText("Hledat podle názvu…")
        self.search.setClearButtonEnabled(True)
        lay.addWidget(self.search)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True)
        self.host = QWidget(); self.host.setObjectName("OrderCanvas")
        self.grid = QGridLayout(self.host); self.grid.setContentsMargins(2, 6, 2, 6)
        self.grid.setHorizontalSpacing(14); self.grid.setVerticalSpacing(14)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll.setWidget(self.host)
        lay.addWidget(self.scroll, 1)
        foot = QHBoxLayout()
        self.info = label("", "muted")
        self.rename_b = button("Přejmenovat"); self.delete_b = button("Smazat", "danger")
        close = button("Zavřít"); self.open_b = button("Otevřít", "primary")
        self.open_win_b = button("Otevřít v novém okně", None, "Zakázka se otevře ve zvláštním okně aplikace")
        foot.addWidget(self.info, 1); foot.addWidget(self.rename_b); foot.addWidget(self.delete_b)
        foot.addWidget(close); foot.addWidget(self.open_win_b); foot.addWidget(self.open_b)
        lay.addLayout(foot)
        self.rename_b.clicked.connect(self._rename)
        self.delete_b.clicked.connect(self._delete)
        self.open_b.clicked.connect(self._open)
        self.open_win_b.clicked.connect(self._open_window)
        close.clicked.connect(self.reject)
        self.search.textChanged.connect(lambda _: self._layout())
        self._reload()
        self.search.setFocus()

    def _reload(self):
        for c in self.cards:
            c.setParent(None); c.deleteLater()
        self.cards = []
        for d in list_drafts():
            card = DraftCard(d, d.id in self.open_ids)
            card.clicked.connect(self._select)
            card.activated.connect(lambda c: (self._select(c), self._open()))
            self.cards.append(card)
        self.selected = None
        self._layout()
        if self.cards:
            self._select(self.cards[0])
        self._buttons()

    def _layout(self):
        while self.grid.count():
            self.grid.takeAt(0)
        q = self.search.text().strip().lower()
        visible = [c for c in self.cards if not q or q in c.draft.name.lower()]
        for c in self.cards:
            c.setVisible(c in visible)
        cols = max(1, (self.scroll.viewport().width() - 10) // (theme.px(300) + 14))
        for i, c in enumerate(visible):
            self.grid.addWidget(c, i // cols, i % cols)
        n = len(self.cards)
        self.info.setText(f"Uložených zakázek: {n}" if n else
                          "Zatím tu nic není. Rozpracovanou zakázku uložíte tlačítkem Uložit (Ctrl+S).")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout()

    def showEvent(self, e):
        super().showEvent(e)
        self._layout()

    def _select(self, card: DraftCard):
        if self.selected is not None:
            self.selected.set_selected(False)
        self.selected = card
        card.set_selected(True)
        self._buttons()

    def _buttons(self):
        has = self.selected is not None
        for b in (self.rename_b, self.delete_b, self.open_b, self.open_win_b):
            b.setEnabled(has)

    def _open(self):
        if self.selected is not None:
            self.chosen = self.selected.draft
            self.accept()

    def _open_window(self):
        self.new_window = True
        self._open()

    def _new(self):
        self.new_order = True
        self.accept()

    def _rename(self):
        if self.selected is None:
            return
        d = self.selected.draft
        name, ok = QInputDialog.getText(self, "Přejmenovat zakázku", "Název zakázky:", text=d.name)
        if ok and name.strip():
            rename_draft(d.id, name)
            self.renamed = getattr(self, "renamed", {}); self.renamed[d.id] = name.strip()
            self._reload()

    def _delete(self):
        if self.selected is None:
            return
        d = self.selected.draft
        extra = "\n\nZakázka je teď otevřená – v záložce zůstane jako neuložená." if d.id in self.open_ids else ""
        if QMessageBox.question(self, "Smazat zakázku",
                                f"Smazat rozpracovanou zakázku „{d.name}“?{extra}") == QMessageBox.Yes:
            delete_draft(d.id)
            self.deleted = getattr(self, "deleted", set()); self.deleted.add(d.id)
            self._reload()
