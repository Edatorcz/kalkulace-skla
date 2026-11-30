"""Spuštění aplikace: python run.py"""
import faulthandler
import sys
import time
import traceback
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from sklova import config
from sklova.database import Database
from sklova.ui import theme, tour
from sklova import recovery
from sklova.ui import main_window
from sklova.ui.main_window import MainWindow, app_icon

_last_error_box = 0.0


def _log_path():
    return config.user_dir() / "chyby.log"


def _install_crash_handlers() -> None:
    """Neošetřená chyba: zapsat do chyby.log, hned zazálohovat zakázky a dát vědět – aplikace běží dál.
    Tvrdý pád (např. chyba v Qt) zapíše faulthandler do stejného souboru."""
    try:
        log = open(_log_path(), "a", encoding="utf-8")
        faulthandler.enable(log)
        sys._sklova_fault_log = log   # soubor musí zůstat otevřený
    except OSError:
        pass

    def hook(exc_type, exc, tb):
        global _last_error_box
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            with open(_log_path(), "a", encoding="utf-8") as f:
                f.write(f"\n=== {datetime.now():%d.%m.%Y %H:%M:%S} ===\n{text}")
        except OSError:
            pass
        main_window.autosave_now()
        sys.__excepthook__(exc_type, exc, tb)
        if QApplication.instance() is not None and time.monotonic() - _last_error_box > 10:
            _last_error_box = time.monotonic()
            QMessageBox.warning(None, "Neočekávaná chyba",
                                f"V aplikaci nastala chyba: {exc}\n\nRozpracované zakázky jsou zálohované. "
                                f"Podrobnosti jsou v souboru:\n{_log_path()}")
    sys.excepthook = hook


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Kalkulace skla")
    app.setWindowIcon(app_icon())
    app.setStyle("Fusion")  # stejný vzhled na všech verzích Windows
    theme.ZOOM = theme.saved_zoom()
    app.setFont(QFont(theme.FONT, 10 * theme.ZOOM))
    theme.apply(app, theme.saved_mode(), save=False)
    settings = config.load()
    if not settings.database_source.exists():
        QMessageBox.critical(None, "Chybí databáze",
                             f"Databáze nebyla nalezena:\n{settings.database_source}\n\n"
                             "Zkontrolujte DatabaseSource v config.ini.")
        return 1
    _install_crash_handlers()
    # záloha pro případ pádu: najít spadlé relace a založit vlastní
    rec = recovery.Recovery()
    crashed = rec.find_crashed()
    rec.start()
    main_window.RECOVERY = rec
    lost = [c for c in crashed if c.unsaved]
    for c in crashed:
        if not c.unsaved:
            rec.discard(c, keep_copy=False)   # nic neuloženého – běžné obnovení záložek stačí
    win = MainWindow(settings, Database(settings.database_source), restore=not lost)
    win.showMaximized()
    timer = QTimer(win)
    timer.timeout.connect(main_window.autosave_now)
    timer.start(30_000)                       # pojistka – záloha nejpozději každých 30 s
    app.aboutToQuit.connect(main_window.autosave_now)
    if lost:
        QTimer.singleShot(300, lambda: win.offer_recovery(lost))
    to_import = next((a for a in sys.argv[1:] if a.lower().endswith(".sklova")), None)
    if to_import:  # otevřeno dvojklikem na soubor s exportem
        QTimer.singleShot(400, lambda: win._import_data(to_import))
    elif not tour.tour_done() and not lost:
        QTimer.singleShot(500, win.start_tour)  # průvodce při prvním spuštění
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
