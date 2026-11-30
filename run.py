"""Spuštění aplikace: python run.py"""
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from sklova import config
from sklova.database import Database
from sklova.ui import theme, tour
from sklova.ui.main_window import MainWindow, app_icon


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
    win = MainWindow(settings, Database(settings.database_source))
    win.showMaximized()
    to_import = next((a for a in sys.argv[1:] if a.lower().endswith(".sklova")), None)
    if to_import:  # otevřeno dvojklikem na soubor s exportem
        QTimer.singleShot(400, lambda: win._import_data(to_import))
    elif not tour.tour_done():
        QTimer.singleShot(500, win.start_tour)  # průvodce při prvním spuštění
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
