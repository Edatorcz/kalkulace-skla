"""Hlavní okno – ceník vlevo, rozpracovaná zakázka vpravo, součty dole."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap, QPainter, QPainterPath, QColor, QPen, QKeySequence, QShortcut
from PySide6.QtWidgets import (QTableView, QTabBar, QInputDialog, QFileDialog, QMenu, QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame, QSplitter,
                               QTabWidget, QLineEdit, QComboBox, QScrollArea, QMessageBox, QDialog, QLayout, QSizePolicy)

from .. import __version__
from ..config import Settings
from ..database import Database
from ..domain import Order, OrderMaterial, OrderMaterialList, money, num
from ..colors import ITEM_COLORS
from ..pdf_export import LANDSCAPE, PORTRAIT, export_order
from . import theme
from .admin import material_categories, DphDialog, layers_editor, materials_editor, operations_editor
from .circle import CircleDialog
from .history_dialog import HistoryDialog
from .drafts_dialog import DraftsDialog
from .. import drafts as draft_store
from ..history import OrderRecord
from dataclasses import dataclass
from datetime import datetime
from .transfer_dialog import ExportDialog, ImportDialog
from .. import config as app_config
from ..transfer import EXTENSION, apply_import, read_package
from ..shapes import mirror as mirror_shape
from ..storage import order_from_dict, order_to_dict
from .tour import Step, TourOverlay
from .dialogs import EdgeDialog, MaterialPickerDialog, OperationsDialog
from .shape_dialog import ShapeAdderDialog
from .widgets import (color_menu, swatch_icon, GlassPane, Stepper, button, label, SimpleTableModel, FilterProxy, make_table,
                      selected_object, MATERIAL_COLUMNS, MATERIAL_HINT)


def app_icon() -> QIcon:
    pm = QPixmap(64, 64); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    p.fillRect(10, 14, 44, 36, QColor("#E3F0EE"))
    p.setPen(QPen(QColor("#2E7D72"), 5)); p.drawRect(10, 14, 44, 36)
    p.setPen(QPen(QColor(255, 255, 255, 200), 6)); p.drawLine(36, 18, 24, 46)
    p.end()
    return QIcon(pm)


def _wrap(lbl) -> None:
    """Zalamovaný popisek v kartě: smí se zúžit, ale ne pod 120 px (jinak špatně spočítá výšku)."""
    sp = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    sp.setHeightForWidth(True)
    lbl.setSizePolicy(sp)
    lbl.setMinimumWidth(theme.px(120))


_WINDOWS: list["MainWindow"] = []   # všechna otevřená okna aplikace
RECOVERY = None                      # recovery.Recovery – záloha pro případ pádu (nastaví run.py)
_autosave_timer: QTimer | None = None


def autosave_now() -> None:
    """Zapíše zálohu všech otevřených zakázek (při pádu z ní aplikace obnoví práci)."""
    if RECOVERY is None:
        return
    try:
        RECOVERY.save([w.backup_data() for w in _WINDOWS])
    except Exception:   # záloha nesmí nikdy shodit aplikaci
        pass


def schedule_autosave(delay_ms: int = 2000) -> None:
    """Záloha chvíli po poslední změně (víc změn rychle za sebou = jeden zápis)."""
    global _autosave_timer
    if RECOVERY is None:
        return
    if _autosave_timer is None:
        _autosave_timer = QTimer()
        _autosave_timer.setSingleShot(True)
        _autosave_timer.timeout.connect(autosave_now)
    _autosave_timer.start(delay_ms)


class OrderTabBar(QTabBar):
    """Záložky zakázek; záložka se podbarví barvou zakázky (tabData = klíč barvy)."""

    def __init__(self):
        super().__init__()
        self._press: QPoint | None = None
        self._dragging = False

    def mousePressEvent(self, e):
        self._press = e.position().toPoint() if e.button() == Qt.LeftButton else None
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press is not None and (e.position().toPoint() - self._press).manhattanLength() \
                >= QApplication.startDragDistance():
            self._dragging = True
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self._press, self._dragging = None, False
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._dragging:      # při přesouvání záložek kreslí Qt posunuté karty – barvy počkají
            return
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        for i in range(self.count()):
            key = self.tabData(i)
            if key not in ITEM_COLORS:
                continue
            strong = QColor(ITEM_COLORS[key][1])
            r = self.tabRect(i).adjusted(0, 0, -2, 0)        # margin-right záložky
            rad = theme.px(6)
            path = QPainterPath(); path.addRoundedRect(r.adjusted(0, 0, 0, rad), rad, rad)
            p.save(); p.setClipRect(r)
            tint = QColor(strong); tint.setAlpha(70 if i == self.currentIndex() else 45)
            p.fillPath(path, tint)
            stripe = QPainterPath(); stripe.addRoundedRect(r.adjusted(0, 0, 0, rad), rad, rad)
            p.setClipRect(r.adjusted(0, 0, 0, -(r.height() - theme.px(4))))
            p.fillPath(stripe, strong)
            p.restore()
        p.end()


@dataclass
class Workspace:
    """Jedna otevřená záložka se zakázkou."""
    order: Order
    name: str = ""
    draft_id: str | None = None        # uložená rozpracovaná zakázka
    saved: str = ""                    # otisk při posledním uložení
    editing: OrderRecord | None = None # úprava vystaveného zakázkového listu
    color: str | None = None           # ruční barva záložky; None = podle položek, "none" = bez barvy

    @property
    def tab_color(self) -> str | None:
        if self.color == "none":
            return None
        if self.color:
            return self.color
        return next((l.color for l in self.order.lists if l.color), None)

    @property
    def title(self) -> str:
        if self.name:
            return self.name
        if self.editing is not None:
            return f"Úprava listu č. {self.editing.number}"
        return "Nová zakázka"

    @property
    def dirty(self) -> bool:
        return draft_store.snapshot(self.order) != self.saved


class MainWindow(QMainWindow):
    # aktuální záložka – zbytek okna pracuje s self.order / self.editing jako dřív
    @property
    def order(self) -> Order:
        return self.ws.order

    @order.setter
    def order(self, value: Order) -> None:
        self.ws.order = value

    @property
    def editing(self):
        return self.ws.editing

    @editing.setter
    def editing(self, value) -> None:
        self.ws.editing = value

    def __init__(self, settings: Settings, db: Database, initial: list[Workspace] | None = None,
                 restore: bool = True):
        super().__init__()
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.settings, self.db = settings, db
        self.setWindowTitle("Sklova – kalkulace skla")
        self.setWindowIcon(app_icon())
        self.resize(theme.size(1440, 860))

        self.materials = db.materials()
        self.operations = db.operations()
        self.layers = db.layers()          # sdílený seznam – úpravy ceníku se hned promítnou do zakázky
        self.dph_values = db.dph_values()
        self.workspaces: list[Workspace] = []
        self.ws = initial[0] if initial else self._new_workspace()

        root = QWidget(); self.setCentralWidget(root)
        v = QVBoxLayout(root); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        v.addWidget(self._build_header())
        split = QSplitter(Qt.Horizontal); split.setHandleWidth(1)
        self.split = split
        split.addWidget(self._build_catalogue())
        split.addWidget(self._build_order())
        split.setStretchFactor(0, 5); split.setStretchFactor(1, 6)
        split.setSizes([640, 800])
        v.addWidget(split, 1)
        v.addWidget(self._build_totals())

        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: (self.tabs.setCurrentIndex(0), self.search.setFocus()))
        QShortcut(QKeySequence("Ctrl+P"), self, activated=self._export)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self._save)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._open_drafts)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=lambda: self._add_tab(self._new_workspace()))
        QShortcut(QKeySequence("Ctrl+W"), self, activated=lambda: self._close_tab(self.tabbar.currentIndex()))
        QShortcut(QKeySequence("Ctrl+N"), self, activated=lambda: self._new_window())
        for seq, d in (("Ctrl++", 1), ("Ctrl+=", 1), ("Ctrl+-", -1), ("Ctrl+0", 0)):
            QShortcut(QKeySequence(seq), self, activated=lambda d=d: self._zoom(d))
        for ws in (initial or [self.ws]):
            self._add_tab(ws)
        if initial:
            self._add_tab(initial[0])
        _WINDOWS.append(self)
        if restore:
            self._restore_tabs()

    # ------------------------------------------------------------------ UI
    def _build_header(self) -> QWidget:
        w = QFrame(); w.setObjectName("Header")
        h = QHBoxLayout(w); h.setContentsMargins(20, 10, 16, 10)
        h.addWidget(label("Kalkulace skla", "h1"))
        loc = label(self.settings.location, "muted"); h.addSpacing(12); h.addWidget(loc)
        h.addStretch()
        self.header_tools = QWidget()
        ht = QHBoxLayout(self.header_tools); ht.setContentsMargins(0, 0, 0, 0); ht.setSpacing(2)
        orders = button("Zakázkové listy", "ghost", "Přehled vystavených zakázkových listů – otevřít, upravit, smazat")
        orders.clicked.connect(self._history)
        ht.addWidget(orders)
        transfer = button("Přenos dat", "ghost", "Export a import ceníků, listů a nastavení mezi počítači")
        tm = QMenu(self)
        tm.addAction("Exportovat…", self._export_data)
        tm.addAction("Importovat…", self._import_data)
        transfer.clicked.connect(lambda: tm.exec(transfer.mapToGlobal(transfer.rect().bottomLeft())))
        ht.addWidget(transfer)
        circle = button("Kruh / elipsa", "ghost", "Výpočet plochy a obvodu kruhového nebo oválného skla")
        helpb = button("Nápověda", "ghost", "Krátký průvodce aplikací")
        about = button("O aplikaci", "ghost")
        circle.clicked.connect(lambda: CircleDialog(self).exec())
        helpb.clicked.connect(self.start_tour)
        about.clicked.connect(self._about)
        ht.addWidget(circle); ht.addWidget(helpb); ht.addWidget(about)
        ht.addSpacing(8)
        zoom = QFrame(); zoom.setObjectName("ZoomBox")
        zl = QHBoxLayout(zoom); zl.setContentsMargins(0, 0, 0, 0); zl.setSpacing(2)
        zminus = button("A−", "zoom", "Zmenšit (Ctrl −)")
        self.zoom_btn = button("100 %", "zoomval", "Přiblížení rozhraní – kliknutím vrátíte 100 % (Ctrl 0)")
        zplus = button("A+", "zoom", "Zvětšit (Ctrl +)")
        zminus.clicked.connect(lambda: self._zoom(-1))
        zplus.clicked.connect(lambda: self._zoom(1))
        self.zoom_btn.clicked.connect(lambda: self._zoom(0))
        zl.addWidget(zminus); zl.addWidget(self.zoom_btn); zl.addWidget(zplus)
        ht.addWidget(zoom)
        ht.addSpacing(6)
        self.theme_btn = button("", "theme", "Přepnout světlý / tmavý režim")
        self.theme_btn.clicked.connect(self._toggle_theme)
        ht.addWidget(self.theme_btn)
        h.addWidget(self.header_tools)
        self._update_theme_button()
        self._update_zoom_button()
        return w

    # ------------------------------------------------------------ průvodce
    def start_tour(self) -> None:
        self.tabs.setCurrentIndex(0)
        steps = [
            Step("Ceník",
                 "Tady je ceník materiálů. Hledejte podle názvu i síly (např. <b>čiré 4</b>) nebo "
                 "vyberte kategorii. Ceny jsou v Kč za m².<br><br>Záložky <b>Úkony</b> a "
                 "<b>Vrstvená skla</b> ukazují ostatní ceníky.",
                 lambda: self.catalogue_frame),
            Step("Přidání skla do zakázky",
                 "Vyberte materiál a klikněte na <b>Přidat do zakázky</b> (nebo na řádek dvakrát) – "
                 "nebo na vybraném materiálu <b>rovnou pište rozměr</b>, Tabem přejdete na další stranu "
                 "a Enterem sklo přidáte. "
                 "Tvar skla: obdélník, kruh, půlkruh, trojúhelník, lichoběžníky, zkosený roh, oblouk, "
                 "<b>L</b> a <b>U tvar</b> nebo <b>vlastní tvar</b>; rozměry se zadávají jako strany A, B, C… "
                 "podle nákresu. Tvar jde <b>zrcadlit</b> a rohy <b>zaoblit</b> (rádius v mm). "
                 "Vlastní tvar nakreslíte do mřížky: strany mohou být rovné i <b>obloukové</b> a každý roh může mít "
                 "vlastní rádius. "
                 "Plocha, obvod i cena se spočítají samy.",
                 lambda: self.add_mat_btn),
            Step("Zakázka",
                 "Nahoře jsou <b>záložky</b> – můžete mít otevřených víc zakázek najednou a přepínat mezi nimi "
                 "(+ přidá novou). <b>Uložit</b> (Ctrl+S) zakázku uloží pod názvem, <b>Otevřít…</b> (Ctrl+O) "
                 "ukáže uložené zakázky s náhledem. Tečka u názvu záložky znamená neuložené změny. "
                 "Pravým tlačítkem na záložku ji <b>obarvíte</b> nebo <b>otevřete v novém okně</b> "
                 "(záložka jinak přebírá barvu položky).<br><br>"
                 "Každá položka je karta. U kusu skla najdete:<br>"
                 "• <b>Úkony…</b> – řezání, vrtání, kalení a další práce; kliknutím vyberete i víc úkonů naráz, "
                 "dvojklikem na přidaný úkon změníte jeho množství nebo cenu<br>"
                 "• <b>Hrany…</b> – opracování hran po stranách; na nákresu skla pak svítí zeleně<br>"
                 "• <b>Změnit materiál</b> a <b>Odebrat</b><br><br>"
                 "V hlavičce karty nastavíte <b>počet kusů</b> (šipkami nebo napsáním), přes <b>+ Vrstva</b> "
                 "sestavíte vrstvené sklo a tlačítkem <b>Barva</b> položku podbarvíte (i na zakázkovém listu). "
                 "Oranžově je <b>dorovnání</b> na minimální cenu 50 Kč za kus – u kusů do 0,05 m² platí "
                 "50 Kč na celou položku a vedle je vidět spočítaná cena.",
                 lambda: self.scroll),
            Step("Součty a DPH",
                 "Dole vidíte cenu bez DPH zaokrouhlenou na celé koruny (pod ní nezaokrouhlenou), "
                 "DPH spočítané ze zaokrouhlené ceny a celkovou cenu. Sazbu vyberete v seznamu, "
                 "tlačítkem <b>Sazby…</b> je upravíte.",
                 lambda: self.totals_frame),
            Step("Zakázkový list",
                 "<b>Export do PDF</b> vytvoří zakázkový list ve formátu A6 – vedle tlačítka zvolíte "
                 "<b>na výšku</b> nebo <b>na šířku</b>. Uloží se do složky "
                 "<b>Dokumenty\\Zakázkové Listy</b>, očíslovaný 1, 2, 3… Zkratka <b>Ctrl+P</b>.",
                 lambda: self.export_btn),
            Step("Úprava ceníků",
                 "Ceny materiálů, úkonů i vrstvení změníte tlačítkem <b>Upravit ceník…</b> na každé záložce. "
                 "Neuložené změny jsou zvýrazněné žlutě, dokud řádek neuložíte. Řádkům můžete dát <b>barvu</b> "
                 "a <b>pořadí</b> změníte přetažením za úchyt ⠿.",
                 lambda: self.edit_m_btn),
            Step("Nástroje",
                 "<b>Zakázkové listy</b> ukážou dřív vystavené listy – jde je otevřít, <b>upravit</b> "
                 "(uloží se pod stejným číslem) nebo smazat. "
                 "<b>Přenos dat</b> vytvoří soubor s ceníky, listy a nastavením pro jiný počítač, "
                 "nebo takový soubor naimportuje – vyberete, co převzít. "
                 "<b>Kruh / elipsa</b> spočítá plochu a obvod kulatých skel. "
                 "Tlačítky <b>A− / A+</b> vpravo nahoře celé okno zvětšíte nebo zmenšíte (Ctrl + / Ctrl −), "
                 "přepínačem vedle změníte <b>světlý a tmavý režim</b>. "
                 "Tohohle průvodce kdykoli pustíte znovu tlačítkem <b>Nápověda</b>.",
                 lambda: self.header_tools),
        ]
        TourOverlay(self.centralWidget(), steps).start()

    # ------------------------------------------------------------ režim
    def _update_theme_button(self) -> None:
        dark = theme.MODE == "dark"
        self.theme_btn.setText("☀  Světlý režim" if dark else "☾  Tmavý režim")

    def _toggle_theme(self) -> None:
        theme.apply(QApplication.instance(), "light" if theme.MODE == "dark" else "dark")
        for win in list(_WINDOWS):
            win._update_theme_button()
            win.refresh_order()  # karty obsahují barvy v textu
        for wdg in QApplication.allWidgets():
            wdg.update()

    # ------------------------------------------------------------ přiblížení
    def _update_zoom_button(self) -> None:
        self.zoom_btn.setText(f"{round(theme.ZOOM * 100)} %")

    def _zoom(self, direction: int) -> None:
        z = theme.step_zoom(direction)
        if z == theme.ZOOM:
            return
        theme.set_zoom(QApplication.instance(), z)
        for win in list(_WINDOWS):
            win._apply_zoom()
        self.statusBar().showMessage(f"Přiblížení {round(z * 100)} %", 3000)

    def _apply_zoom(self) -> None:
        """Prvky s pevnou velikostí přepočítat podle nového přiblížení."""
        self._update_zoom_button()
        for t in self.findChildren(QTableView):
            t.verticalHeader().setDefaultSectionSize(theme.px(28))
            t.horizontalHeader().setMinimumSectionSize(theme.px(44))
        self.category.setMinimumWidth(theme.px(170))
        self.dph_combo.setMinimumWidth(theme.px(80))
        self.export_btn.setMinimumHeight(theme.px(38))
        self.orient.setMinimumHeight(theme.px(38))
        total = sum(self.split.sizes()) or self.width()
        share = 0.44 if theme.ZOOM <= 1.1 else (0.40 if theme.ZOOM <= 1.5 else 0.36)
        self.split.setSizes([int(total * share), total - int(total * share)])
        self.refresh_order()
        self.tabbar.update()

    def _build_catalogue(self) -> QWidget:
        w = QFrame(); w.setObjectName("Sidebar")
        self.catalogue_frame = w
        v = QVBoxLayout(w); v.setContentsMargins(16, 10, 16, 12); v.setSpacing(8)
        self.tabs = QTabWidget(); self.tabs.setDocumentMode(True); self.tabs.tabBar().setDrawBase(False)

        # Materiály
        mt = QWidget(); mv = QVBoxLayout(mt); mv.setContentsMargins(0, 10, 0, 0); mv.setSpacing(8)
        row = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Hledat materiál, např. „čiré 4“…")
        self.search.setClearButtonEnabled(True)
        self.category = QComboBox(); self.category.setMinimumWidth(theme.px(170))
        row.addWidget(self.search, 1); row.addWidget(self.category)
        mv.addLayout(row)
        self.mat_model = SimpleTableModel(MATERIAL_COLUMNS, self.materials, numeric_from=2)
        self.mat_proxy = FilterProxy(); self.mat_proxy.setSourceModel(self.mat_model)
        self.mat_table = make_table(self.mat_proxy, 0)
        self.mat_table.doubleClicked.connect(lambda _: self._add_material())
        self.mat_table.installEventFilter(self)   # číslice nebo Enter na vybraném materiálu = přidat
        mv.addWidget(self.mat_table, 1)
        self.mat_empty = label("", "amber"); self.mat_empty.setWordWrap(True); self.mat_empty.hide()
        mv.addWidget(self.mat_empty)
        brow = QHBoxLayout()
        brow.addWidget(label(MATERIAL_HINT, "muted"))
        edit_m = button("Upravit ceník materiálů", "ghost")
        self.edit_m_btn = edit_m
        self.add_mat_btn = button("Přidat do zakázky", "primary")
        brow.addStretch(); brow.addWidget(edit_m); brow.addWidget(self.add_mat_btn)
        mv.addLayout(brow)
        self.tabs.addTab(mt, "Materiály")
        self.search.textChanged.connect(self._filter)
        self.category.currentIndexChanged.connect(self._filter)
        self.add_mat_btn.clicked.connect(self._add_material)
        edit_m.clicked.connect(lambda: self._edit(materials_editor))
        self._fill_categories()

        # Úkony
        ot = QWidget(); ov = QVBoxLayout(ot); ov.setContentsMargins(0, 10, 0, 0); ov.setSpacing(8)
        self.op_model = SimpleTableModel([("Úkon", lambda o: o.operation.strip()), ("Jednotka", lambda o: o.unit),
                                          ("Cena za jednotku", lambda o: num(o.price_per_unit, 3))],
                                         self.operations, numeric_from=2)
        ov.addWidget(make_table(self.op_model, 0), 1)
        orow = QHBoxLayout(); edit_o = button("Upravit ceník úkonů", "ghost")
        orow.addWidget(edit_o); orow.addStretch(); ov.addLayout(orow)
        edit_o.clicked.connect(lambda: self._edit(operations_editor))
        self.tabs.addTab(ot, "Úkony")

        # Vrstvená skla
        lt = QWidget(); lv = QVBoxLayout(lt); lv.setContentsMargins(0, 10, 0, 0); lv.setSpacing(8)
        lv.addWidget(label("Cena práce za každou další vrstvu podle plochy skla (použije se nejbližší plocha).", "muted"))
        self.layer_model = SimpleTableModel([("Plocha (m²)", lambda l: num(l.mat_size, 3)),
                                             ("Cena (Kč/m²)", lambda l: num(l.mat_price))], self.layers, numeric_from=0)
        lv.addWidget(make_table(self.layer_model, 1), 1)
        lrow = QHBoxLayout(); edit_l = button("Upravit ceník vrstvení", "ghost")
        lrow.addWidget(edit_l); lrow.addStretch(); lv.addLayout(lrow)
        edit_l.clicked.connect(lambda: self._edit(layers_editor))
        self.tabs.addTab(lt, "Vrstvená skla")

        v.addWidget(self.tabs)
        return w

    def _build_order(self) -> QWidget:
        w = QWidget(); w.setObjectName("OrderCanvas")
        v = QVBoxLayout(w); v.setContentsMargins(20, 14, 20, 0); v.setSpacing(8)
        # záložky otevřených zakázek
        tabs_row = QHBoxLayout(); tabs_row.setSpacing(4)
        self.tabbar = OrderTabBar()
        self.tabbar.setObjectName("OrderTabs")
        self.tabbar.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabbar.customContextMenuRequested.connect(self._tab_menu)
        self.tabbar.setMovable(True)
        self.tabbar.setExpanding(False); self.tabbar.setElideMode(Qt.ElideRight)
        self.tabbar.setDocumentMode(True); self.tabbar.setDrawBase(False)
        self.tabbar.currentChanged.connect(self._tab_changed)
        self.tabbar.tabCloseRequested.connect(self._close_tab)
        self.tabbar.tabBarDoubleClicked.connect(lambda i: self._rename_tab(i))
        self.tabbar.tabMoved.connect(lambda a, b: self.workspaces.insert(b, self.workspaces.pop(a)))
        plus = button("+", "step", "Nová zakázka (Ctrl+T)")
        plus.clicked.connect(lambda: self._add_tab(self._new_workspace()))
        tabs_row.addWidget(self.tabbar, 1); tabs_row.addWidget(plus)
        v.addLayout(tabs_row)
        top = QHBoxLayout()
        self.order_title = label("Zakázka", "h1")
        top.addWidget(self.order_title)
        self.order_info = label("", "muted"); top.addSpacing(8); top.addWidget(self.order_info)
        top.addStretch()
        open_b = button("Otevřít…", "ghost", "Uložené rozpracované zakázky (Ctrl+O)")
        open_b.clicked.connect(self._open_drafts)
        self.save_btn = button("Uložit", "ghost", "Uložit rozpracovanou zakázku (Ctrl+S)")
        self.save_btn.clicked.connect(self._save)
        save_as = button("Uložit jako…", "ghost", "Uložit pod novým názvem")
        save_as.clicked.connect(lambda: self._save(as_new=True))
        top.addWidget(open_b); top.addWidget(self.save_btn); top.addWidget(save_as)
        self.edit_banner = label("", "amber")
        self.cancel_edit = button("Zrušit úpravy", "ghost", "Vyprázdnit zakázku a vrátit se k nové zakázce")
        self.cancel_edit.clicked.connect(self._cancel_edit)
        top.addWidget(self.edit_banner); top.addWidget(self.cancel_edit)
        self.edit_banner.hide(); self.cancel_edit.hide()
        v.addLayout(top)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True)
        self.cards_host = QWidget(); self.cards_host.setObjectName("OrderCanvas")
        self.cards = QVBoxLayout(self.cards_host); self.cards.setContentsMargins(0, 4, 6, 16); self.cards.setSpacing(14)
        self.cards.setSizeConstraint(QLayout.SetMinimumSize)   # karty se nemačkají, zakázka se posouvá
        self.scroll.setWidget(self.cards_host)
        self.scroll.viewport().installEventFilter(self)   # při změně šířky přepnout kompaktní karty
        self._last_compact = None
        v.addWidget(self.scroll, 1)
        return w

    def _build_totals(self) -> QWidget:
        w = QFrame(); w.setObjectName("Totals")
        self.totals_frame = w
        h = QHBoxLayout(w); h.setContentsMargins(20, 12, 20, 12); h.setSpacing(28)

        def block(title, value_lbl, extra=None):
            b = QVBoxLayout(); b.setSpacing(2)
            b.addWidget(label(title, "muted"))
            r = QHBoxLayout(); r.setSpacing(6); r.addWidget(value_lbl)
            if extra:
                r.addWidget(extra)
            b.addLayout(r)
            h.addLayout(b)

        self.t_net = label("", "h2")
        self.t_net_exact = label("", "muted")
        self.t_net_exact.setToolTip("Cena bez DPH se zaokrouhluje na celé koruny a z ní se počítá DPH.")
        nb = QVBoxLayout(); nb.setSpacing(2)
        nb.addWidget(label("Cena bez DPH", "muted")); nb.addWidget(self.t_net); nb.addWidget(self.t_net_exact)
        h.addLayout(nb)
        self.dph_combo = QComboBox(); self.dph_combo.setMinimumWidth(theme.px(80))
        dph_edit = button("Sazby…", "ghost", "Upravit sazby DPH")
        dph_box = QHBoxLayout(); dph_box.setSpacing(4); dph_box.addWidget(self.dph_combo); dph_box.addWidget(dph_edit)
        b = QVBoxLayout(); b.setSpacing(2); b.addWidget(label("Sazba DPH", "muted")); b.addLayout(dph_box); h.addLayout(b)
        self.t_dph = label("", "h2"); block("DPH", self.t_dph)
        h.addStretch()
        self.t_gross = label("", "grand")
        g = QVBoxLayout(); g.setSpacing(0)
        g.addWidget(label("Cena celkem s DPH", "muted"), alignment=Qt.AlignRight)
        g.addWidget(self.t_gross, alignment=Qt.AlignRight)
        self.t_gross_exact = label("", "muted")
        self.t_gross_exact.setToolTip("Cena s DPH spočítaná z nezaokrouhlené ceny bez DPH.")
        g.addWidget(self.t_gross_exact, alignment=Qt.AlignRight)
        h.addLayout(g)
        h.addSpacing(10)
        self.clear_btn = button("Smazat zakázku", "danger")
        self.export_btn = button("Export do PDF", "primary", "Vytvoří zakázkový list A6 (Ctrl+P)")
        self.export_btn.setMinimumHeight(theme.px(38))
        self.orient = QComboBox()
        self.orient.addItem("A6 na výšku", PORTRAIT); self.orient.addItem("A6 na šířku", LANDSCAPE)
        self.orient.setToolTip("Formát zakázkového listu")
        saved = QSettings("SKLOVA", "KalkulaceSkla").value("pdf_orientation", PORTRAIT)
        self.orient.setCurrentIndex(max(0, self.orient.findData(saved)))
        self.orient.currentIndexChanged.connect(
            lambda _: QSettings("SKLOVA", "KalkulaceSkla").setValue("pdf_orientation", self.orient.currentData()))
        self.orient.setMinimumHeight(theme.px(38))
        h.addWidget(self.clear_btn); h.addWidget(self.orient); h.addWidget(self.export_btn)

        self._fill_dph()
        self.dph_combo.currentIndexChanged.connect(self._dph_changed)
        dph_edit.clicked.connect(self._edit_dph)
        self.clear_btn.clicked.connect(self._clear)
        self.export_btn.clicked.connect(self._export)
        return w

    # ------------------------------------------------------------- katalog
    def _fill_categories(self) -> None:
        cur = self.category.currentText()
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("Všechny kategorie", "")
        for c in material_categories(self.materials):
            self.category.addItem(c, c)
        i = self.category.findText(cur)
        self.category.setCurrentIndex(max(i, 0))
        self.category.blockSignals(False)

    def _filter(self) -> None:
        cat = self.category.currentData() or ""
        self.mat_proxy.set_filter(self.search.text(), cat)
        empty = cat and not any(m.material_category.strip().lower() == cat.lower() for m in self.materials)
        self.mat_empty.setText(f"V kategorii „{cat}“ zatím nic není – přidejte položky tlačítkem "
                               f"„Upravit ceník materiálů“." if empty else "")
        self.mat_empty.setVisible(bool(empty))

    def _reload_catalogue(self) -> None:
        self.materials = self.db.materials(); self.mat_model.set_rows(self.materials)
        self.operations = self.db.operations(); self.op_model.set_rows(self.operations)
        self.layers[:] = self.db.layers(); self.layer_model.set_rows(self.layers)
        self._fill_categories(); self._filter()
        self.refresh_order()

    def _edit(self, factory) -> None:
        dlg = factory(self.db, self)
        dlg.exec()
        if dlg.changed:
            for win in list(_WINDOWS):
                win._reload_catalogue()
            self.statusBar().showMessage("Ceník upraven. Rozpracovaná zakázka si ponechává původní ceny materiálů a úkonů.", 8000)

    # ------------------------------------------------------------- zakázka
    def eventFilter(self, obj, e):
        if obj is getattr(getattr(self, "scroll", None), "viewport", lambda: None)() and e.type() == QEvent.Resize:
            if self._compact() != self._last_compact:
                QTimer.singleShot(0, self.refresh_order)
        if obj is getattr(self, "mat_table", None) and e.type() == QEvent.KeyPress:
            t = e.text()
            if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                self._add_material(); return True
            if t and (t.isdigit() or t in ",.") and selected_object(self.mat_table) is not None:
                self._add_material(t); return True
        return super().eventFilter(obj, e)

    def _add_material(self, initial_text: str = "") -> None:
        m = selected_object(self.mat_table)
        if m is None:
            self.statusBar().showMessage("Nejdřív vyberte materiál v tabulce.", 4000)
            return
        dlg = ShapeAdderDialog(m, self, initial_text)
        if dlg.exec() != QDialog.Accepted or dlg.result_size <= 0:
            return
        lst = OrderMaterialList(self.layers)
        item = OrderMaterial.create(m, self.operations, dlg.result_size,
                                    geom=dlg.result_geom, billing=dlg.result_billing)
        if dlg.result_irregular:
            irregular = next((o for o in item.possible_operations if o.operation.id == 0), None)
            if irregular is not None:
                item.add_from_catalogue(irregular)
        lst.items.append(item)
        self.order.add(lst)
        self.refresh_order()
        self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum())

    def _add_layer(self, lst: OrderMaterialList, copy_first: bool) -> None:
        if copy_first:
            mat = next((m for m in self.materials if m.id == lst.first.glass_material.id), lst.first.glass_material)
        else:
            dlg = MaterialPickerDialog(self.materials, "Přidat vrstvu", "Přidat vrstvu", self)
            if dlg.exec() != QDialog.Accepted:
                return
            mat = dlg.chosen
        lst.new_layer(mat, self.operations)
        self.refresh_order()

    def _change_material(self, item: OrderMaterial) -> None:
        dlg = MaterialPickerDialog(self.materials, "Změna materiálu", "Nahradit", self)
        if dlg.exec() == QDialog.Accepted:
            item.change_material(dlg.chosen)
            self.refresh_order()

    def _remove_item(self, item: OrderMaterial) -> None:
        self.order.remove_item(item)
        self.refresh_order()

    def _operations(self, item: OrderMaterial) -> None:
        OperationsDialog(item, self).exec()
        self.refresh_order()

    def _edges(self, item: OrderMaterial) -> None:
        EdgeDialog(item, self).exec()
        self.refresh_order()

    def _flip_menu(self, lst: OrderMaterialList, btn) -> None:
        menu = QMenu(self)
        menu.addAction("⇋  Zrcadlit vodorovně", lambda: self._flip(lst, True))
        menu.addAction("⇅  Zrcadlit svisle", lambda: self._flip(lst, False))
        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _flip(self, lst: OrderMaterialList, horizontal: bool) -> None:
        for it in lst.items:          # všechny vrstvy mají stejný tvar
            if it.geom is not None:
                it.geom = mirror_shape(it.geom, horizontal)
        self.refresh_order()

    def _pick_color(self, lst: OrderMaterialList, btn) -> None:
        menu = color_menu(self, lst.color, lambda k: self._set_color(lst, k))
        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _set_color(self, lst: OrderMaterialList, key: str | None) -> None:
        lst.color = key
        self.refresh_order()

    def _set_count(self, lst: OrderMaterialList, v: int) -> None:
        lst.order_count = v
        self.refresh_order()

    # ---------------------------------------------------------------- karty
    def refresh_order(self) -> None:
        while self.cards.count():
            it = self.cards.takeAt(0)
            wid = it.widget()
            if wid is not None:
                wid.setParent(None)
                wid.deleteLater()
        if not self.order.lists:
            empty = QFrame(); ev = QVBoxLayout(empty); ev.setContentsMargins(30, 60, 30, 30)
            pane = GlassPane(1.4, 1); pane.set_state(1.4, 1, set()); pane.setFixedSize(theme.px(120), theme.px(90))
            ev.addWidget(pane, alignment=Qt.AlignHCenter)
            t = label("Zakázka je prázdná", "h2"); t.setAlignment(Qt.AlignCenter); ev.addWidget(t)
            s = label("Vyberte materiál v ceníku vlevo a klikněte na „Přidat do zakázky“ (nebo na něj dvakrát klikněte).", "empty")
            s.setWordWrap(True); s.setAlignment(Qt.AlignCenter); ev.addWidget(s)
            self.cards.addWidget(empty)
        self._last_compact = self._compact()
        for i, lst in enumerate(self.order.lists, start=1):
            self.cards.addWidget(self._card(i, lst))
        self.cards.addStretch()
        if hasattr(self, "tabbar"):
            self._update_tabs()
        self._update_totals()

    def _card(self, index: int, lst: OrderMaterialList) -> QWidget:
        card = QFrame(); card.setObjectName("Card")
        # karta se nikdy nezmáčkne pod svou výšku – při víc položkách se zakázka posouvá

        v = QVBoxLayout(card); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        head = QHBoxLayout(); head.setContentsMargins(16, 10, 12, 10); head.setSpacing(8)
        head.addWidget(label(f"Položka {index}", "h2"))
        if len(lst) > 1:
            head.addWidget(label(f"vrstvené sklo, {len(lst)} vrstvy" if len(lst) < 5 else f"vrstvené sklo, {len(lst)} vrstev", "muted"))
        head.addStretch()
        head.addWidget(label("Počet kusů", "muted"))
        st = Stepper(lst.order_count); st.changed.connect(lambda val, l=lst: self._set_count(l, val))
        head.addWidget(st)
        head.addSpacing(8)
        add_l = button("+ Vrstva", "ghost", "Přidat další vrstvu skla stejného rozměru")
        copy_l = button("+ Kopie 1. vrstvy", "ghost", "Přidat vrstvu ze stejného materiálu jako první vrstva")
        add_l.clicked.connect(lambda _=False, l=lst: self._add_layer(l, False))
        copy_l.clicked.connect(lambda _=False, l=lst: self._add_layer(l, True))
        color_btn = button("Barva", "ghost", "Podbarvit položku, aby se v zakázce i na zakázkovém listu lépe hledala")
        color_btn.setIcon(swatch_icon(lst.color))
        color_btn.clicked.connect(lambda _=False, l=lst, b=color_btn: self._pick_color(l, b))
        v.addLayout(head)
        if self._compact():      # při velkém přiblížení tlačítka na druhý řádek
            head2 = QHBoxLayout(); head2.setContentsMargins(16, 0, 12, 8); head2.setSpacing(8)
            head2.addStretch()
            tools = head2
            v.addLayout(head2)
        else:
            tools = head
        tools.addWidget(add_l); tools.addWidget(copy_l); tools.addWidget(color_btn)
        if lst.color in ITEM_COLORS:
            _, strong, light, dark = ITEM_COLORS[lst.color]
            tint = dark if theme.MODE == "dark" else light
            card.setStyleSheet(
                f"QFrame#Card {{ background: {tint}; border: 1px solid {theme.RULE};"
                f" border-left: 6px solid {strong}; border-radius: 6px; }}"
                f" QFrame#Layer {{ background: {tint}; }}")
        for n, item in enumerate(lst.items, start=1):
            v.addWidget(self._layer_row(lst, n, item))
        # souhrn položky
        foot = QFrame(); foot.setObjectName("CardFoot")
        fh = QHBoxLayout(foot); fh.setContentsMargins(16, 8, 16, 8); fh.setSpacing(18)
        left = QVBoxLayout(); left.setSpacing(2)
        area = f"Plocha  <b>{num(lst.area_piece, 4)} m²</b>"
        if lst.order_count > 1:
            area += f" × {lst.order_count} ks = <b>{num(lst.area_total, 4)} m²</b>"
        al = label(area, "muted"); al.setWordWrap(True); _wrap(al)
        left.addWidget(al)
        parts = [("Materiál", lst.price_material), ("Úkony", lst.price_operations)]
        if lst.balance_price:
            parts.append(("Dorovnání", lst.balance_price))
        if len(lst) > 1:
            parts.append(("Vrstvení", lst.layer_price))
        pl = label("    ".join(
            (f"<span style='color:{theme.AMBER}'>{t}  <b>{money(val)}</b></span>" if t == "Dorovnání"
             else f"{t}  <b>{money(val)}</b>") for t, val in parts), "muted")
        pl.setWordWrap(True); _wrap(pl)
        if lst.item_minimum:
            pl.setToolTip("Kusy do 0,05 m²: minimum 50 Kč platí na celou položku, ne na každý kus.")
        left.addWidget(pl)
        fh.addLayout(left, 1)
        right = QVBoxLayout(); right.setSpacing(2)
        tot = label(f"Bez DPH  {money(lst.total)}", "price"); tot.setAlignment(Qt.AlignRight)
        right.addWidget(tot)
        if lst.item_minimum:
            calc = label(f"spočítáno {money(lst.computed_total)} za {lst.order_count} ks", "muted")
            calc.setAlignment(Qt.AlignRight)
            calc.setToolTip("Kusy do 0,05 m² mají minimum 50 Kč na celou položku (všechny kusy dohromady).")
            right.addWidget(calc)
        fh.addLayout(right)
        v.addWidget(foot)
        return card

    def _layer_row(self, lst: OrderMaterialList, n: int, item: OrderMaterial) -> QWidget:
        row = QFrame(); row.setObjectName("Layer")

        g = QGridLayout(row); g.setContentsMargins(16, 10, 12, 10); g.setHorizontalSpacing(14); g.setVerticalSpacing(2)
        pane = GlassPane()
        pane.set_geom(item.geom, item.lit_sides(), item.has_sides)
        pane.setToolTip(("Zeleně jsou hrany s opracováním" if item.has_sides else "Zadáno jen plochou")
                        + (f" – {item.geom.name}" if item.geom is not None else ""))
        g.addWidget(pane, 0, 0, 3, 1, Qt.AlignTop)

        m = item.glass_material
        name = label(f"{m.material.strip()}  <span style='color:{theme.MUTED}'>{num(m.thickness)} mm</span>")
        name.setProperty("role", "price")
        name.setWordWrap(True)
        _wrap(name)   # dlouhý název se zalomí
        dims = f"{num(item.size, 4)} m²" + (" / ks" if lst.order_count > 1 else "") + \
            (f"  ·  {item.side_label} cm" if item.has_sides else "")
        dims_tip = ""
        if item.is_shape and item.billing == "bbox" and abs(item.real_area - item.size) > 1e-9:
            dims += "  ·  dle opsaného obdélníku"
            dims_tip = f"Skutečná plocha tvaru je {num(item.real_area, 4)} m², účtuje se opsaný obdélník."
        if len(lst) > 1:
            dims = f"Vrstva {n}  ·  " + dims
        g.addWidget(name, 0, 1)
        dl = label(dims, "muted"); dl.setWordWrap(True); dl.setToolTip(dims_tip)
        _wrap(dl)
        g.addWidget(dl, 1, 1)
        ops = ", ".join(f"{o.operation.operation.strip()}" for o in item.glass_operations) or "bez úkonů"
        ol = label(ops, "muted"); ol.setWordWrap(True)
        _wrap(ol)
        g.addWidget(ol, 2, 1)
        g.setColumnStretch(1, 1)

        prices = QGridLayout(); prices.setHorizontalSpacing(10); prices.setVerticalSpacing(0)
        cols = [("Materiál", item.price_material, None), ("Úkony", item.price_operations, None),
                ("Dorovnání", item.balance_price, "amber" if item.balance_price else None),
                ("Celkem", item.final_price, "price")]
        for c, (t, val, role) in enumerate(cols):
            tl = label(t, "muted"); tl.setAlignment(Qt.AlignRight)
            vl = label(money(val), role or ""); vl.setAlignment(Qt.AlignRight)
            vl.setMinimumWidth(theme.px(84))
            prices.addWidget(tl, 0, c); prices.addWidget(vl, 1, c)
        if self._compact():      # ceny pod popis, ať má název místo
            g.addLayout(prices, 3, 1, 1, 2, Qt.AlignLeft)
        else:
            g.addLayout(prices, 0, 2, 2, 1, Qt.AlignTop | Qt.AlignRight)

        acts = QHBoxLayout(); acts.setSpacing(2)
        b_ops = button("Úkony…", "ghost", "Přidat nebo odebrat úkony (řezání, vrtání, …)")
        b_ops.clicked.connect(lambda _=False, it=item: self._operations(it))
        acts.addWidget(b_ops)
        if item.has_sides:
            b_edge = button("Hrany…", "ghost", "Opracování hran po stranách A–D")
            b_edge.clicked.connect(lambda _=False, it=item: self._edges(it))
            acts.addWidget(b_edge)
        if item.is_shape and n == 1 and item.geom is not None and len(item.geom.sides) > 1:
            b_flip = button("Zrcadlit", "ghost", "Překlopit tvar skla vodorovně nebo svisle")
            b_flip.clicked.connect(lambda _=False, l=lst, b=b_flip: self._flip_menu(l, b))
            acts.addWidget(b_flip)
        b_mat = button("Změnit materiál", "ghost")
        b_mat.clicked.connect(lambda _=False, it=item: self._change_material(it))
        b_del = button("Odebrat", "danger", "Odebrat tento kus ze zakázky")
        b_del.setProperty("kind", "danger")
        b_del.clicked.connect(lambda _=False, it=item: self._remove_item(it))
        acts.addWidget(b_mat); acts.addWidget(b_del)
        if self._compact():
            g.addLayout(acts, 4, 0, 1, 3, Qt.AlignRight)
            g.setVerticalSpacing(theme.px(4))
        else:
            g.addLayout(acts, 2, 2, Qt.AlignRight | Qt.AlignBottom)
        return row

    def _compact(self) -> bool:
        """Při přiblížení nad 110 % nebo v úzkém okně se karty skládají do více řádků."""
        if theme.ZOOM > 1.1:
            return True
        vp = getattr(self, "scroll", None)
        return vp is not None and vp.viewport().width() < theme.px(740)

    # ---------------------------------------------------------------- součty
    def _fill_dph(self) -> None:
        self.dph_combo.blockSignals(True)
        self.dph_combo.clear()
        for val in self.dph_values:
            self.dph_combo.addItem(f"{num(val)} %", val)
        i = self.dph_values.index(self.order.dph_value) if self.order.dph_value in self.dph_values else 0
        self.dph_combo.setCurrentIndex(i)
        self.dph_combo.blockSignals(False)
        self.order.set_dph(self.dph_combo.currentData() or 0.0)

    def _dph_changed(self) -> None:
        self.order.set_dph(self.dph_combo.currentData() or 0.0)
        self._update_totals()
        self._update_tabs()

    def _edit_dph(self) -> None:
        dlg = DphDialog(self.db, self); dlg.exec()
        if dlg.changed:
            self.dph_values = self.db.dph_values()
            self._fill_dph(); self._update_totals()

    def _update_totals(self) -> None:
        o = self.order
        self.t_net.setText(money(o.total))
        self.t_dph.setText(money(o.dph))
        self.t_gross.setText(money(o.total_with_dph))
        rounded = abs(o.total_exact - o.total) > 0.004
        self.t_net_exact.setText(f"nezaokrouhleně {money(o.total_exact)}" if rounded else "")
        self.t_gross_exact.setText(f"nezaokrouhleně {money(o.total_with_dph_exact)}" if rounded else "")
        self.t_net_exact.setVisible(rounded); self.t_gross_exact.setVisible(rounded)
        pieces = sum(len(l) * l.order_count for l in o.lists)
        self.order_info.setText(f"{len(o.lists)} položek, {pieces} ks skla" if o.lists else "")
        has = bool(o.lists)
        self.export_btn.setEnabled(has); self.clear_btn.setEnabled(has)
        editing = self.editing is not None
        self.export_btn.setText(f"Uložit list č. {self.editing.number}" if editing else "Export do PDF")
        self.edit_banner.setText(f"Upravujete zakázkový list č. {self.editing.number}" if editing else "")
        self.edit_banner.setVisible(editing); self.cancel_edit.setVisible(editing)

    def _clear(self) -> None:
        if QMessageBox.question(self, "Smazat zakázku", "Opravdu smazat celou rozpracovanou zakázku?") == QMessageBox.Yes:
            self.order.clear()
            self.editing = None
            self.refresh_order()

    def _export(self) -> None:
        if not self.order.lists:
            return
        try:
            path = export_order(self.order, self.settings, self.orient.currentData() or PORTRAIT,
                                self.editing.path if self.editing is not None else None)
        except OSError as e:
            QMessageBox.warning(self, "Export se nepovedl",
                                f"Zakázkový list se nepodařilo uložit:\n{e}\n\nZkontrolujte složku v config.ini (OrderListSaveFolder).")
            return
        if self.editing is not None:
            self.statusBar().showMessage(f"Zakázkový list č. {self.editing.number} upraven: {path}", 15000)
            # úprava listu je hotová – záložka se zavře (případný uložený koncept se smaže)
            ws = self.ws
            if ws.draft_id:
                draft_store.delete_draft(ws.draft_id)
            ws.saved = draft_store.snapshot(ws.order)
            self._close_tab(self.workspaces.index(ws), ask=False)
        else:
            self.statusBar().showMessage(f"Zakázkový list uložen: {path}", 15000)
        if not self.settings.open_after_generate:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

    # ------------------------------------------------------------ zakázkové listy
    def _history(self) -> None:
        dlg = HistoryDialog(self.settings, self)
        dlg.exec()
        rec = dlg.result_edit
        if rec is None:
            return
        for i, ws in enumerate(self.workspaces):   # už je otevřený v záložce
            if ws.editing is not None and ws.editing.path == rec.path:
                self.tabbar.setCurrentIndex(i)
                return
        ws = Workspace(order_from_dict(rec.data, self.operations, self.layers), editing=rec)
        ws.saved = draft_store.snapshot(ws.order)
        self._add_tab(ws)
        i = self.orient.findData(rec.orientation)
        if i >= 0:
            self.orient.setCurrentIndex(i)
        if self.order.dph_value in self.dph_values:
            self.dph_combo.setCurrentIndex(self.dph_values.index(self.order.dph_value))
        self.refresh_order()
        self.statusBar().showMessage(
            f"Načten zakázkový list č. {rec.number}. Po úpravách ho uložíte tlačítkem „Uložit list č. {rec.number}“.", 15000)

    # ------------------------------------------------------------ přenos dat
    def _export_data(self) -> None:
        dlg = ExportDialog(self.db, self.settings, self.order, self.orient.currentData() or PORTRAIT, self)
        if dlg.exec() == QDialog.Accepted and dlg.result_path:
            self.statusBar().showMessage(f"Data vyexportována do {dlg.result_path}", 15000)
            QMessageBox.information(self, "Export dat",
                                    f"Hotovo. Soubor:\n{dlg.result_path}\n\nPošlete ho na druhý počítač a tam ho "
                                    "otevřete přes Přenos dat → Importovat.")

    def _import_data(self, path: str | None = None) -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Otevřít export", str(app_config.documents_dir()),
                                                  f"Data Kalkulace skla (*{EXTENSION})")
        if not path:
            return
        try:
            pkg = read_package(path, self.db, self.settings, self.orient.currentData() or PORTRAIT,
                               has_current_order=bool(self.order.lists))
        except ValueError as e:
            QMessageBox.warning(self, "Import dat", str(e))
            return
        dlg = ImportDialog(pkg, self)
        if dlg.exec() != QDialog.Accepted or not dlg.selected:
            return
        res = apply_import(pkg, dlg.selected, self.db, self.settings)
        if res.settings_changed:
            self.settings = app_config.load(self.settings.config_path)
        if res.orientation:
            self.orient.setCurrentIndex(max(0, self.orient.findData(res.orientation)))
        for win in list(_WINDOWS):
            win.settings = self.settings
            win.dph_values = self.db.dph_values()
            win._fill_dph()
            win._reload_catalogue()
        if res.current_order:
            ws = Workspace(order_from_dict(res.current_order, self.operations, self.layers),
                           name=f"Import – {pkg.manifest.get('from') or 'zakázka'}")
            self._add_tab(ws)
        self._update_totals()
        QMessageBox.information(self, "Import dat", "Hotovo – " + res.summary() + ".")

    def _cancel_edit(self) -> None:
        if QMessageBox.question(self, "Zrušit úpravy",
                                f"Zahodit úpravy zakázkového listu č. {self.editing.number}? "
                                "Původní list zůstane beze změny.") == QMessageBox.Yes:
            ws = self.ws
            ws.saved = draft_store.snapshot(ws.order)
            if ws.draft_id:
                draft_store.delete_draft(ws.draft_id)
            self._close_tab(self.workspaces.index(ws), ask=False)

    # ------------------------------------------------------------ záložky a rozpracované zakázky
    def _new_workspace(self) -> Workspace:
        ws = Workspace(Order(dph_value=self.dph_values[0] if self.dph_values else 0.0))
        ws.saved = draft_store.snapshot(ws.order)
        return ws

    def _add_tab(self, ws: Workspace) -> None:
        if ws not in self.workspaces:
            self.workspaces.append(ws)
            self.tabbar.blockSignals(True)
            idx = self.tabbar.addTab(ws.title)
            self.tabbar.setTabButton(idx, QTabBar.RightSide, self._tab_close_button(ws))
            self.tabbar.blockSignals(False)
        self.tabbar.setCurrentIndex(self.workspaces.index(ws))
        self._tab_changed(self.workspaces.index(ws))

    def _tab_close_button(self, ws: Workspace):
        b = button("×", "tabclose", "Zavřít zakázku (Ctrl+W)")
        b.clicked.connect(lambda: self._close_tab(self.workspaces.index(ws)) if ws in self.workspaces else None)
        return b

    def _tab_changed(self, i: int) -> None:
        if not (0 <= i < len(self.workspaces)):
            return
        self.ws = self.workspaces[i]
        if self.ws.order.dph_value in self.dph_values:
            self.dph_combo.blockSignals(True)
            self.dph_combo.setCurrentIndex(self.dph_values.index(self.ws.order.dph_value))
            self.dph_combo.blockSignals(False)
        self.refresh_order()

    def _update_tabs(self) -> None:
        for i, ws in enumerate(self.workspaces):
            self.tabbar.setTabText(i, ("● " if ws.dirty else "") + ws.title)
            self.tabbar.setTabData(i, ws.tab_color)
            self.tabbar.setTabToolTip(i, ws.title + (" – neuložené změny" if ws.dirty else ""))
        self.order_title.setText(self.ws.title)
        self.setWindowTitle(f"{self.ws.title} – Kalkulace skla")
        self.tabbar.update()
        schedule_autosave()

    def _close_tab(self, i: int, ask: bool = True) -> bool:
        if not (0 <= i < len(self.workspaces)):
            return False
        ws = self.workspaces[i]
        if ask and ws.dirty and not self._confirm_unsaved(ws):
            return False
        self.workspaces.pop(i)
        self.tabbar.blockSignals(True)
        self.tabbar.removeTab(i)
        self.tabbar.blockSignals(False)
        if not self.workspaces:
            ws_new = self._new_workspace()
            self.workspaces.append(ws_new)
            self.tabbar.blockSignals(True)
            idx = self.tabbar.addTab("")
            self.tabbar.setTabButton(idx, QTabBar.RightSide, self._tab_close_button(ws_new))
            self.tabbar.blockSignals(False)
        self._tab_changed(self.tabbar.currentIndex())
        return True

    def _confirm_unsaved(self, ws: Workspace) -> bool:
        """Zeptá se na neuložené změny. Vrací False, pokud uživatel akci zrušil."""
        box = QMessageBox(self)
        box.setWindowTitle("Neuložené změny")
        box.setText(f"Zakázka „{ws.title}“ má neuložené změny.")
        box.setInformativeText("Chcete ji uložit mezi rozpracované zakázky?")
        save = box.addButton("Uložit", QMessageBox.AcceptRole)
        discard = box.addButton("Neukládat", QMessageBox.DestructiveRole)
        box.addButton("Zrušit", QMessageBox.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        if box.clickedButton() is save:
            return self._save_ws(ws)
        return box.clickedButton() is discard

    def _ask_name(self, ws: Workspace, title: str) -> str | None:
        default = ws.name or (f"Úprava listu č. {ws.editing.number}" if ws.editing is not None
                              else f"Zakázka {datetime.now():%d.%m. %H:%M}")
        name, ok = QInputDialog.getText(self, title, "Název zakázky (např. zákazník a místo):", text=default)
        return name.strip() if ok and name.strip() else None

    def _save(self, as_new: bool = False) -> None:
        self._save_ws(self.ws, as_new)

    def _save_ws(self, ws: Workspace, as_new: bool = False) -> bool:
        if not ws.order.lists and not ws.draft_id:
            self.statusBar().showMessage("Prázdnou zakázku není co ukládat.", 5000)
            return True
        if ws.draft_id is None or as_new:
            name = self._ask_name(ws, "Uložit jako" if as_new else "Uložit zakázku")
            if name is None:
                return False
            ws.name = name
            if as_new:
                ws.draft_id = None
        ws.draft_id = draft_store.save_draft(ws.order, ws.name, ws.draft_id,
                                             str(ws.editing.path) if ws.editing is not None else None, ws.color)
        ws.saved = draft_store.snapshot(ws.order)
        self._update_tabs()
        self.statusBar().showMessage(f"Zakázka „{ws.name}“ uložena.", 6000)
        return True

    def _rename_tab(self, i: int) -> None:
        if not (0 <= i < len(self.workspaces)):
            return
        ws = self.workspaces[i]
        name, ok = QInputDialog.getText(self, "Přejmenovat zakázku", "Název zakázky:", text=ws.title)
        if ok and name.strip():
            ws.name = name.strip()
            if ws.draft_id:
                draft_store.rename_draft(ws.draft_id, ws.name)
            self._update_tabs()

    def _open_drafts(self) -> None:
        open_ids = {ws.draft_id for win in _WINDOWS for ws in win.workspaces if ws.draft_id}
        dlg = DraftsDialog(open_ids, self)
        accepted = dlg.exec() == QDialog.Accepted
        for win in list(_WINDOWS):
            for ws in win.workspaces:  # přejmenování / smazání na stránce
                if ws.draft_id in getattr(dlg, "renamed", {}):
                    ws.name = dlg.renamed[ws.draft_id]
                if ws.draft_id in getattr(dlg, "deleted", set()):
                    ws.draft_id = None
                    ws.saved = ""   # už není uložená
            win._update_tabs()
        if not accepted:
            return
        if dlg.new_order:
            self._add_tab(self._new_workspace())
            return
        if dlg.chosen is not None:
            if dlg.new_window:
                self._open_draft_window(dlg.chosen.id)
            else:
                self._open_draft(dlg.chosen.id)

    def _find_open(self, draft_id: str):
        """Okno a záložka, kde je zakázka už otevřená (v kterémkoli okně)."""
        for win in _WINDOWS:
            for i, ws in enumerate(win.workspaces):
                if ws.draft_id == draft_id:
                    return win, i
        return None, -1

    def _focus_tab(self, win: "MainWindow", i: int) -> None:
        win.tabbar.setCurrentIndex(i)
        if win is not self:
            win.showNormal() if win.isMinimized() else None
            win.raise_(); win.activateWindow()
            self.statusBar().showMessage("Zakázka je už otevřená v jiném okně – přepnuto na něj.", 5000)

    def _load_workspace(self, draft_id: str) -> Workspace | None:
        d = draft_store.load_draft(draft_id)
        if d is None:
            return None
        editing = None
        if d.editing_path:
            from ..history import list_orders
            editing = next((r for r in list_orders(self.settings) if str(r.path) == d.editing_path), None)
        ws = Workspace(order_from_dict(d.data, self.operations, self.layers), d.name, d.id, editing=editing,
                       color=d.tab_color)
        ws.saved = draft_store.snapshot(ws.order)
        return ws

    def _open_draft(self, draft_id: str, activate: bool = True, replace_empty: bool = False) -> None:
        win, i = self._find_open(draft_id)
        if win is not None:
            if activate:
                self._focus_tab(win, i)
            return
        ws = self._load_workspace(draft_id)
        if ws is None:
            return
        # při obnově po spuštění nahradit úvodní prázdnou záložku; jinak vždy nová záložka
        cur = self.ws
        if replace_empty and not cur.order.lists and not cur.draft_id and cur.editing is None \
                and len(self.workspaces) == 1:
            self.workspaces = []
            self.tabbar.blockSignals(True); self.tabbar.removeTab(0); self.tabbar.blockSignals(False)
        self._add_tab(ws)

    def _open_draft_window(self, draft_id: str) -> None:
        win, i = self._find_open(draft_id)
        if win is not None:
            if len(win.workspaces) > 1:       # otevřená v záložce → přesunout do vlastního okna
                win._detach_tab(i)
            else:
                self._focus_tab(win, i)
            return
        ws = self._load_workspace(draft_id)
        if ws is not None:
            self._new_window([ws])

    def _new_window(self, workspaces: list[Workspace] | None = None) -> "MainWindow":
        win = MainWindow(self.settings, self.db, initial=workspaces or None, restore=False)
        win.orient.setCurrentIndex(self.orient.currentIndex())
        w, h = min(self.width(), theme.px(1440)), min(self.height(), theme.px(860))
        win.resize(int(w * 0.9), int(h * 0.9))
        win.move(self.pos() + QPoint(theme.px(36), theme.px(36)))
        win.show(); win.raise_(); win.activateWindow()
        return win

    def _detach_tab(self, i: int) -> None:
        """Přesune zakázku ze záložky do nového okna (bez ptaní – nic se neztratí)."""
        if not (0 <= i < len(self.workspaces)):
            return
        ws = self.workspaces[i]
        self._close_tab(i, ask=False)
        self._new_window([ws])

    def _tab_menu(self, pos) -> None:
        i = self.tabbar.tabAt(pos)
        if i < 0:
            return
        ws = self.workspaces[i]
        menu = QMenu(self)
        menu.addAction("Přejmenovat…", lambda: self._rename_tab(i))
        colors = menu.addMenu(swatch_icon(ws.tab_color), "Barva záložky")
        auto = colors.addAction("Podle barvy položek")
        auto.setCheckable(True); auto.setChecked(ws.color is None)
        auto.triggered.connect(lambda: self._set_tab_color(ws, None))
        none = colors.addAction(swatch_icon(None), "Bez barvy")
        none.setCheckable(True); none.setChecked(ws.color == "none")
        none.triggered.connect(lambda: self._set_tab_color(ws, "none"))
        colors.addSeparator()
        for key, (name, *_rest) in ITEM_COLORS.items():
            act = colors.addAction(swatch_icon(key), name)
            act.setCheckable(True); act.setChecked(ws.color == key)
            act.triggered.connect(lambda _=False, k=key: self._set_tab_color(ws, k))
        menu.addSeparator()
        win_act = menu.addAction("Otevřít v novém okně", lambda: self._detach_tab(self.workspaces.index(ws)))
        win_act.setEnabled(len(self.workspaces) > 1 or bool(ws.order.lists))
        menu.addAction("Uložit", lambda: self._save_ws(ws))
        menu.addSeparator()
        menu.addAction("Zavřít", lambda: self._close_tab(self.workspaces.index(ws)))
        menu.exec(self.tabbar.mapToGlobal(pos))

    def _set_tab_color(self, ws: Workspace, key: str | None) -> None:
        ws.color = key
        if ws.draft_id:   # barva záložky není změna zakázky – uloží se rovnou
            try:
                draft_store.set_draft_color(ws.draft_id, key)
            except (OSError, ValueError):
                pass
        self._update_tabs()

    def _restore_tabs(self) -> None:
        s = QSettings("SKLOVA", "KalkulaceSkla")
        ids = s.value("open_drafts", []) or []
        if isinstance(ids, str):
            ids = [ids]
        active = s.value("active_draft", "")
        for draft_id in ids:
            self._open_draft(draft_id, activate=False, replace_empty=True)
        for i, ws in enumerate(self.workspaces):
            if ws.draft_id and ws.draft_id == active:
                self.tabbar.setCurrentIndex(i)

    def closeEvent(self, e) -> None:
        for ws in list(self.workspaces):
            if ws.dirty and (ws.order.lists or ws.draft_id):
                self.tabbar.setCurrentIndex(self.workspaces.index(ws))
                if not self._confirm_unsaved(ws):
                    e.ignore()
                    return
        if [w for w in _WINDOWS if w is not self]:
            # zavírá se jen jedno z oken – ostatní běží dál, poslední okno uloží své záložky
            if self in _WINDOWS:
                _WINDOWS.remove(self)
            schedule_autosave(0)
            e.accept()
            return
        s = QSettings("SKLOVA", "KalkulaceSkla")
        s.setValue("open_drafts", [ws.draft_id for ws in self.workspaces if ws.draft_id])
        s.setValue("active_draft", self.ws.draft_id or "")
        if self in _WINDOWS:
            _WINDOWS.remove(self)
        if RECOVERY is not None:   # řádné ukončení – záloha pro případ pádu už není potřeba
            if _autosave_timer is not None:
                _autosave_timer.stop()
            RECOVERY.close_clean()
        e.accept()

    # ------------------------------------------------------------ záloha při pádu
    def backup_data(self) -> list[dict]:
        out = []
        for ws in self.workspaces:
            if not ws.order.lists and not ws.draft_id and ws.editing is None:
                continue          # prázdná nová záložka – není co zálohovat
            out.append({
                "order": order_to_dict(ws.order), "name": ws.name, "draft_id": ws.draft_id,
                "editing_path": str(ws.editing.path) if ws.editing is not None else None,
                "color": ws.color, "saved": ws.saved, "dirty": ws.dirty, "active": ws is self.ws,
            })
        return out

    def _ws_from_backup(self, d: dict) -> Workspace:
        editing = None
        if d.get("editing_path"):
            from ..history import list_orders
            editing = next((r for r in list_orders(self.settings) if str(r.path) == d["editing_path"]), None)
        draft_id = d.get("draft_id")
        if draft_id and draft_store.load_draft(draft_id) is None:
            draft_id = None           # uložená zakázka mezitím zmizela – bude jako nová
        ws = Workspace(order_from_dict(d.get("order", {}), self.operations, self.layers), d.get("name", ""),
                       draft_id, editing=editing, color=d.get("color"))
        ws.saved = d.get("saved", "") if draft_id or not d.get("dirty") else ""
        if d.get("dirty") and ws.saved == draft_store.snapshot(ws.order):
            ws.saved = ""             # změny se musí ukázat jako neuložené
        return ws

    def offer_recovery(self, sessions) -> None:
        """Po pádu: nabídne obnovení zakázek z poslední zálohy."""
        unsaved = [t for c in sessions for t in c.unsaved]
        when = max(c.saved_at for c in sessions)
        lines = []
        for t in unsaved[:12]:
            n = len(t.get("order", {}).get("lists", []))
            name = t.get("name") or "Nová zakázka"
            lines.append(f"• {name} ({n} {'položka' if n == 1 else 'položky' if 1 < n < 5 else 'položek'})")
        if len(unsaved) > 12:
            lines.append(f"• … a další ({len(unsaved) - 12})")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Obnovení po pádu")
        box.setText("Kalkulace skla se minule neočekávaně ukončila.")
        box.setInformativeText(
            f"Poslední záloha je z {when:%d.%m.%Y %H:%M:%S}. Neuložené zakázky:\n\n" + "\n".join(lines) +
            "\n\nObnovit je? Otevřou se v záložkách tak, jak byly – pak je nezapomeňte uložit.")
        restore = box.addButton("Obnovit zakázky", QMessageBox.AcceptRole)
        box.addButton("Zahodit", QMessageBox.DestructiveRole)
        box.setDefaultButton(restore)
        box.exec()
        if box.clickedButton() is not restore:
            if QMessageBox.question(self, "Zahodit zálohu",
                                    "Opravdu zahodit neuložené zakázky z poslední zálohy?\n\n"
                                    "(Kopie zůstane ve složce Obnova\\zahozené.)") != QMessageBox.Yes:
                return self.offer_recovery(sessions)
            for c in sessions:
                RECOVERY.discard(c)
            self._restore_tabs()
            return
        count = 0
        first = True
        for c in sessions:
            for tabs in c.windows:
                if not tabs:
                    continue
                spaces = [self._ws_from_backup(t) for t in tabs]
                active = next((ws for ws, t in zip(spaces, tabs) if t.get("active")), spaces[0])
                count += len(spaces)
                if first:
                    cur = self.ws      # úvodní prázdnou záložku nahradit
                    if not cur.order.lists and not cur.draft_id and cur.editing is None and len(self.workspaces) == 1:
                        self.workspaces = []
                        self.tabbar.blockSignals(True); self.tabbar.removeTab(0); self.tabbar.blockSignals(False)
                    for ws in spaces:
                        self._add_tab(ws)
                    self._add_tab(active)
                    first = False
                else:
                    win = self._new_window(spaces)
                    win._add_tab(active)
            RECOVERY.discard(c)
        autosave_now()
        self.statusBar().showMessage(f"Obnoveno {count} zakázek ze zálohy – uložte je (Ctrl+S).", 20000)

    def _about(self) -> None:
        QMessageBox.about(self, "O aplikaci",
                          f"<b>Kalkulace skla</b> {__version__}<br>"
                          "Přepis původní aplikace SklovaCalculator (C#/WPF) do Pythonu a Qt.<br><br>"
                          "Původní aplikace: Miloslav Drahokoupil (DrahokoupilMil@Centrum.cz)<br>"
                          f"Nastavení: {self.settings.config_path}<br>"
                          f"Databáze: {self.settings.database_source}<br>"
                          f"Zakázkové listy: {self.settings.order_list_save_folder}")
