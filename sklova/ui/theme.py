"""Vizuální styl aplikace – paleta inspirovaná hranou float skla, světlý a tmavý režim.

Barvy jsou modulové proměnné (FROST, INK, EDGE…), které `apply()` při přepnutí režimu
přepíše, takže kreslení (nákres skla, kruh) i styly se hned přebarví.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPalette, QGuiApplication

FONT = "Segoe UI"

LIGHT = dict(
    FROST="#EEF3F2",       # pozadí okna
    SURFACE="#FFFFFF",     # karty, tabulky
    SURFACE_ALT="#F7FAF9", # střídání řádků
    INPUT_RO="#F4F7F6",    # pole jen pro čtení
    INK="#1D2B2A",         # text
    MUTED="#5D706D",       # vedlejší text
    RULE="#C9D8D4",        # linky
    GRID="#E6EEEC",
    EDGE="#2E7D72",        # akcent – barva hrany skla
    EDGE_DARK="#1F5E55",   # akcent pro text a hover
    EDGE_TINT="#DCEBE7",   # výběr, hover
    ON_EDGE="#FFFFFF",     # text na akcentu
    GLASS="#E3F0EE",       # výplň tabule skla v kresbě
    SHEEN="#8CFFFFFF",     # odlesk na skle (#AARRGGBB)
    AMBER="#B7791F",       # dorovnání na minimální cenu
    AMBER_TINT="#FBF1DE",
    DANGER="#B4473A",
    DANGER_TINT="#F8E9E7",
    DISABLED="#9AA8A6",
    DISABLED_BG="#F4F7F6",
    PRIMARY_DISABLED="#9FC2BC",
)

DARK = dict(
    FROST="#121A19",
    SURFACE="#1B2524",
    SURFACE_ALT="#202B2A",
    INPUT_RO="#172120",
    INK="#E4EDEB",
    MUTED="#93A7A3",
    RULE="#33433F",
    GRID="#26322F",
    EDGE="#3E9C8E",
    EDGE_DARK="#7FD1C3",
    EDGE_TINT="#24423D",
    ON_EDGE="#FFFFFF",
    GLASS="#253634",
    SHEEN="#1FFFFFFF",
    AMBER="#E3AA4E",
    AMBER_TINT="#3A2F18",
    DANGER="#E5806F",
    DANGER_TINT="#3A2220",
    DISABLED="#5E6E6B",
    DISABLED_BG="#1A2221",
    PRIMARY_DISABLED="#2D5650",
)

# výchozí hodnoty (před prvním apply)
globals().update(LIGHT)
MODE = "light"

# přiblížení celého rozhraní (1.0 = 100 %)
ZOOM_LEVELS = (0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0)
ZOOM = 1.0


def px(value: float) -> int:
    """Rozměr v pixelech přepočtený podle přiblížení."""
    return int(round(value * ZOOM))


def pt(value: float) -> float:
    """Velikost písma v bodech přepočtená podle přiblížení."""
    return round(value * ZOOM, 2)


def size(w: int, h: int) -> QSize:
    """Výchozí velikost okna podle přiblížení, nejvýš 92 % obrazovky."""
    w, h = px(w), px(h)
    screen = QGuiApplication.primaryScreen()
    if screen is not None:
        g = screen.availableGeometry()
        w, h = min(w, int(g.width() * 0.92)), min(h, int(g.height() * 0.92))
    return QSize(w, h)


def _settings() -> QSettings:
    return QSettings("SKLOVA", "KalkulaceSkla")


def saved_mode() -> str:
    """Uložený režim; při prvním spuštění podle nastavení Windows."""
    m = _settings().value("theme", "")
    if m in ("light", "dark"):
        return m
    try:
        if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark:
            return "dark"
    except Exception:
        pass
    return "light"


def _palette() -> QPalette:
    p = QPalette()
    c = lambda name: QColor(globals()[name])
    for group in (QPalette.Active, QPalette.Inactive):
        p.setColor(group, QPalette.Window, c("FROST"))
        p.setColor(group, QPalette.WindowText, c("INK"))
        p.setColor(group, QPalette.Base, c("SURFACE"))
        p.setColor(group, QPalette.AlternateBase, c("SURFACE_ALT"))
        p.setColor(group, QPalette.Text, c("INK"))
        p.setColor(group, QPalette.Button, c("SURFACE"))
        p.setColor(group, QPalette.ButtonText, c("INK"))
        p.setColor(group, QPalette.Highlight, c("EDGE_TINT"))
        p.setColor(group, QPalette.HighlightedText, c("INK"))
        p.setColor(group, QPalette.ToolTipBase, c("INK"))
        p.setColor(group, QPalette.ToolTipText, c("SURFACE"))
        p.setColor(group, QPalette.PlaceholderText, c("MUTED"))
        p.setColor(group, QPalette.Link, c("EDGE_DARK"))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, c("DISABLED"))
    p.setColor(QPalette.Disabled, QPalette.Base, c("INPUT_RO"))
    p.setColor(QPalette.Disabled, QPalette.Window, c("FROST"))
    p.setColor(QPalette.Disabled, QPalette.Button, c("DISABLED_BG"))
    return p


_QSS = """
* { font-family: "@FONT", "Inter", "DejaVu Sans", sans-serif; font-size: 10pt; color: @INK; }
QMainWindow, QDialog, QMessageBox { background: @FROST; }
QWidget#OrderCanvas { background: @FROST; }
QToolTip { background: @INK; color: @SURFACE; border: none; padding: 4px 6px; }

QLabel[role="h1"] { font-size: 15pt; font-weight: 600; }
QLabel[role="h2"] { font-size: 11.5pt; font-weight: 600; }
QLabel[role="muted"] { color: @MUTED; }
QLabel[role="amber"] { color: @AMBER; }
QLabel[role="price"] { font-weight: 600; }
QLabel[role="grand"] { font-size: 22pt; font-weight: 600; color: @EDGE_DARK; }
QLabel[role="empty"] { color: @MUTED; font-size: 11pt; }

QFrame#Header { background: @SURFACE; border-bottom: 1px solid @RULE; }
QFrame#Card { background: @SURFACE; border: 1px solid @RULE; border-radius: 6px; }
QFrame#CardFoot { background: @FROST; border-top: 1px solid @RULE;
    border-bottom-left-radius: 6px; border-bottom-right-radius: 6px; }
QFrame#Layer { background: @SURFACE; border-top: 1px solid @RULE; }
QFrame#Totals { background: @SURFACE; border-top: 2px solid @EDGE; }
QFrame#Sidebar { background: @SURFACE; border-right: 1px solid @RULE; }
QFrame[role="sep"] { background: @RULE; border: none; max-height: 1px; min-height: 1px; }
QStatusBar { background: @SURFACE; color: @MUTED; }
QSplitter::handle { background: @RULE; }

QPushButton {
    background: @SURFACE; border: 1px solid @RULE; border-radius: 4px;
    padding: 5px 12px; min-height: 18px;
}
QPushButton:hover { border-color: @EDGE; background: @EDGE_TINT; }
QPushButton:pressed { background: @RULE; }
QPushButton:focus { outline: none; border: 1px solid @EDGE; }
QPushButton:disabled { color: @DISABLED; background: @DISABLED_BG; border-color: @RULE; }
QPushButton[kind="primary"] { background: @EDGE; border-color: @EDGE; color: @ON_EDGE; font-weight: 600; }
QPushButton[kind="primary"]:hover { background: @EDGE_DARK; border-color: @EDGE_DARK; }
QPushButton[kind="primary"]:disabled { background: @PRIMARY_DISABLED; border-color: @PRIMARY_DISABLED; color: @ON_EDGE; }
QPushButton[kind="ghost"] { background: transparent; border-color: transparent; color: @EDGE_DARK; padding: 3px 8px; }
QPushButton[kind="ghost"]:hover { background: @EDGE_TINT; }
QPushButton[kind="ghost"]:disabled { color: @DISABLED; background: transparent; border-color: transparent; }
QPushButton[kind="danger"] { color: @DANGER; }
QPushButton[kind="danger"]:hover { border-color: @DANGER; background: @DANGER_TINT; }
QPushButton[kind="step"] { padding: 2px 0px; min-width: 26px; max-width: 26px; font-weight: 600; }
QPushButton[kind="theme"] { background: transparent; border: 1px solid @RULE; border-radius: 13px;
    color: @INK; padding: 3px 12px; }
QFrame#ZoomBox { background: transparent; border: 1px solid @RULE; border-radius: 13px; }
QPushButton[kind="zoom"], QPushButton[kind="zoomval"] { background: transparent; border: none;
    border-radius: 11px; padding: 3px 8px; color: @INK; }
QPushButton[kind="zoom"] { font-weight: 600; }
QPushButton[kind="zoomval"] { color: @MUTED; min-width: 40px; padding: 3px 2px; }
QPushButton[kind="zoom"]:hover, QPushButton[kind="zoomval"]:hover { background: @EDGE_TINT; color: @INK; }
QPushButton[kind="theme"]:hover { border-color: @EDGE; background: @EDGE_TINT; }

QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {
    background: @SURFACE; color: @INK; border: 1px solid @RULE; border-radius: 4px; padding: 4px 6px;
    selection-background-color: @EDGE; selection-color: @ON_EDGE;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid @EDGE; }
QLineEdit:read-only { background: @INPUT_RO; color: @MUTED; }
QLineEdit[changed="true"] { background: @AMBER_TINT; border-color: @AMBER; }
QComboBox::drop-down { border: none; width: 18px; }
QMenu { background: @SURFACE; color: @INK; border: 1px solid @RULE; padding: 4px; }
QMenu::item { padding: 5px 18px 5px 8px; border-radius: 3px; }
QMenu::item:selected { background: @EDGE_TINT; color: @INK; }
QMenu::separator { height: 1px; background: @RULE; margin: 4px 6px; }
QComboBox QAbstractItemView {
    background: @SURFACE; color: @INK; border: 1px solid @RULE; outline: 0;
    selection-background-color: @EDGE_TINT; selection-color: @INK; padding: 2px;
}
QComboBox QAbstractItemView::item { min-height: 24px; padding: 2px 6px; color: @INK; }
QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover {
    background: @EDGE_TINT; color: @INK; }

QTabWidget::pane { border: none; }
QTabBar#OrderTabs::tab { background: transparent; border: 1px solid transparent; border-bottom: none;
    border-top-left-radius: 6px; border-top-right-radius: 6px; padding: 6px 10px 6px 12px;
    margin-right: 2px; color: @MUTED; max-width: 220px; }
QTabBar#OrderTabs::tab:selected { background: @SURFACE; border-color: @RULE; color: @INK; font-weight: 600; }
QTabBar#OrderTabs::tab:hover:!selected { background: @EDGE_TINT; color: @INK; }
QPushButton[kind="tabclose"] { background: transparent; border: none; border-radius: 9px; color: @MUTED;
    padding: 0px; min-width: 18px; max-width: 18px; min-height: 18px; max-height: 18px; font-size: 12pt; }
QPushButton[kind="tabclose"]:hover { background: @DANGER_TINT; color: @DANGER; }
QTabBar::tab {
    background: transparent; border: none; border-bottom: 2px solid transparent;
    padding: 7px 14px; color: @MUTED;
}
QTabBar::tab:selected { color: @INK; border-bottom: 2px solid @EDGE; font-weight: 600; }
QTabBar::tab:hover { color: @INK; }

QTableView, QTableWidget {
    background: @SURFACE; color: @INK; border: 1px solid @RULE; border-radius: 4px;
    gridline-color: @GRID; selection-background-color: @EDGE_TINT; selection-color: @INK;
    alternate-background-color: @SURFACE_ALT;
}
QTableView::item:selected, QTableView::item:selected:!active { background: @EDGE_TINT; color: @INK; }
QTableCornerButton::section { background: @SURFACE; border: none; }
QListWidget { background: @SURFACE; border: 1px solid @RULE; border-radius: 4px; }
QListWidget::item:selected { background: @EDGE_TINT; color: @INK; }
QHeaderView { background: @SURFACE; }
QHeaderView::section {
    background: @SURFACE; border: none; border-bottom: 1px solid @RULE;
    padding: 6px 6px; color: @MUTED; font-weight: 600; text-align: left;
}
QHeaderView::section:vertical { color: @MUTED; border: none; border-bottom: 1px solid @GRID;
    padding: 0px; font-size: 13pt; text-align: center; }
QScrollArea { border: none; background: @FROST; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: @RULE; border-radius: 4px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: @RULE; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QCheckBox { spacing: 6px; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid @RULE; border-radius: 3px; background: @SURFACE; }
QCheckBox::indicator:checked { background: @EDGE; border-color: @EDGE; }
"""


def _scale(m: re.Match) -> str:
    v, unit = float(m.group(1)), m.group(2)
    if unit == "pt":
        return f"{pt(v):g}pt"
    if v <= 2:          # tenké linky zůstávají ostré
        return m.group(0)
    return f"{px(v)}px"


def qss() -> str:
    g = globals()
    keys = [k for k in LIGHT] + ["FONT"]
    s = _QSS
    for key in sorted(keys, key=len, reverse=True):  # EDGE_TINT dřív než EDGE
        s = s.replace("@" + key, g[key])
    if ZOOM != 1.0:
        s = re.sub(r"(\d+(?:\.\d+)?)(pt|px)\b", _scale, s)
    return s


def saved_zoom() -> float:
    try:
        z = float(_settings().value("zoom", 1.0))
    except (TypeError, ValueError):
        z = 1.0
    return min(ZOOM_LEVELS, key=lambda lv: abs(lv - z))


def set_zoom(app, zoom: float, save: bool = True) -> None:
    """Změní přiblížení a znovu použije styly (písmo, odsazení, prvky)."""
    global ZOOM
    ZOOM = min(ZOOM_LEVELS, key=lambda lv: abs(lv - zoom))
    app.setFont(QFont(FONT, 10 * ZOOM))
    app.setStyleSheet(qss())
    if save:
        _settings().setValue("zoom", ZOOM)


def step_zoom(direction: int) -> float:
    """Další / předchozí úroveň přiblížení (0 = 100 %)."""
    if direction == 0:
        return 1.0
    i = ZOOM_LEVELS.index(ZOOM) if ZOOM in ZOOM_LEVELS else 2
    return ZOOM_LEVELS[max(0, min(len(ZOOM_LEVELS) - 1, i + direction))]


def apply(app, mode: str, save: bool = True) -> None:
    """Přepne světlý/tmavý režim pro celou aplikaci."""
    global MODE
    MODE = "dark" if mode == "dark" else "light"
    globals().update(DARK if MODE == "dark" else LIGHT)
    app.setPalette(_palette())
    app.setStyleSheet(qss())
    if save:
        _settings().setValue("theme", MODE)


QSS = qss()  # zpětná kompatibilita (světlý režim)
