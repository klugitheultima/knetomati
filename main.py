"""Knet-O-MatI – lokales Programm, das aus Bildern/Dateien spielfertige 3D-Modelle macht.

Start:  python main.py            (Oberfläche)
        python main.py --offscreen-test   (baut das Fenster, speichert je Ansicht ein Bild nach /tmp, beendet)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent
sys.path.insert(0, str(WURZEL))


def offscreen_test(fenster, app) -> int:
    from PySide6.QtCore import QEventLoop, QTimer

    def warte(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    fenster.show()
    warte(400)
    for key in ("auftraege", "werkstatt", "ansicht", "abnahme", "projekt", "bibliothek", "wissen", "chat"):
        fenster.zeige(key)
        warte(2500 if key == "ansicht" else 600)
        ziel = f"/tmp/knetomati_{key}.png"
        fenster.grab().save(ziel)
        print("Bild:", ziel)
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    test = "--offscreen-test" in argv
    if test:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from app.ansicht3d import vorbereiten
    vorbereiten()                       # knet://-Schema anmelden, vor QApplication
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    app = QApplication([sys.argv[0]] + [a for a in argv if a != "--offscreen-test"])
    app.setApplicationName("Knet-O-MatI")
    from app import theme
    app.setStyleSheet(theme.qss())
    from PySide6.QtGui import QColor, QPalette
    pal = app.palette()                 # kein Standard-Blau als Markierung (z. B. Baum-Rand links)
    pal.setColor(QPalette.ColorRole.Highlight, QColor(255, 138, 42, 90))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app.setPalette(pal)
    from app.hauptfenster import Hauptfenster
    fenster = Hauptfenster(autostart=not test)
    if test:
        code = offscreen_test(fenster, app)
        fenster.close()
        return code
    fenster.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
