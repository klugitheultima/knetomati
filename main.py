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
    from app import merker
    welt_vorher = merker.wert("welt", "3d")            # AU1: der Rundgang wechselt die Welt – gemerkte Welt bleibt
    for key in ("auftraege", "werkstatt", "ansicht", "abnahme", "projekt", "bibliothek", "wissen", "chat",
                "ton_uebersicht", "ton_detail", "ton_aufnahme", "ton_stimmen", "ton_musik"):          # AU1: Ton-Welt
        fenster.zeige(key)
        warte(2500 if key == "ansicht" else 600)
        ziel = f"/tmp/knetomati_{key}.png"
        fenster.grab().save(ziel)
        print("Bild:", ziel)
    merker.setze("welt", welt_vorher)
    return 0


def _startbild(app, text: str):
    """Kleiner Startbildschirm, solange das Hauptfenster aufgebaut wird (sonst sieht ein Start wie „nichts passiert“
    aus und man startet ein zweites Mal)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QSplashScreen
    bild = QPixmap(str(WURZEL / "daten" / "symbol" / "knetomati_256.png"))
    if bild.isNull():
        bild = QPixmap(256, 256)
        bild.fill(Qt.GlobalColor.darkGray)
    s = QSplashScreen(bild.scaled(256, 256, Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation))
    s.showMessage(text, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter, Qt.GlobalColor.white)
    s.show()
    app.processEvents()
    return s


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    test = "--offscreen-test" in argv
    if test:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from app.ansicht3d import vorbereiten
    vorbereiten()                       # knet://-Schema anmelden, vor QApplication
    from app import zoom
    zoom.vor_qapplication()             # Schriftgröße / Zoom (QT_SCALE_FACTOR) – geht nur vor QApplication
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    app = QApplication([sys.argv[0]] + [a for a in argv if a != "--offscreen-test"])
    app.setApplicationName("Knet-O-MatI")
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
    QLocale.setDefault(QLocale(QLocale.German, QLocale.Germany))
    _uebersetzer = []                   # Qt-eigene Texte (Rechtsklick-Menü, Dialoge) auf Deutsch
    for _name in ("qtbase_de", "qt_de"):
        _t = QTranslator(app)
        if _t.load(_name, QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(_t)
            _uebersetzer.append(_t)
    app.setDesktopFileName("knetomati")   # passt zur Startmenü-Verknüpfung (knetomati.desktop)
    from PySide6.QtGui import QIcon
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "daten" / "symbol" / "knetomati_256.png")))
    from app import theme
    app.setStyleSheet(theme.qss())
    zoom.nach_qapplication(app)         # Bildschirm merken (für „Automatisch“ beim nächsten Start)
    from PySide6.QtGui import QColor, QPalette
    pal = app.palette()                 # kein Standard-Blau als Markierung (z. B. Baum-Rand links)
    pal.setColor(QPalette.ColorRole.Highlight, QColor(255, 138, 42, 90))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app.setPalette(pal)
    einzel = None
    if not test:                        # ein Knet-O-MatI je Werkstatt (Test-Instanzen mit eigener Werkstatt bleiben frei)
        from app.einzelinstanz import Einzelinstanz
        from core import pfade
        einzel = Einzelinstanz(pfade.werkstatt())
        if einzel.schon_offen():
            print("Knet-O-MatI läuft schon – das Fenster wurde nach vorn geholt.")
            return 0
        alt = einzel.verwaist()
        if alt and einzel.startet_noch(alt):        # das erste Knet-O-MatI baut sein Fenster noch auf: warten
            warte = _startbild(app, "Knet-O-MatI startet schon –\nFenster kommt gleich …")
            offen = einzel.warten_bis_offen(90, takt=app.processEvents)
            warte.close()
            if offen:
                print("Knet-O-MatI läuft schon – das Fenster wurde nach vorn geholt.")
                return 0
            alt = einzel.verwaist()
        if alt:
            from PySide6.QtWidgets import QMessageBox
            frage = QMessageBox(QMessageBox.Question, "Knet-O-MatI",
                                "Ein altes Knet-O-MatI läuft noch unsichtbar – beenden?",
                                QMessageBox.Yes | QMessageBox.No)
            frage.setInformativeText("Es reagiert nicht mehr und belegt vermutlich Rechenleistung. "
                                     "„Ja“ beendet es und startet dann neu.")
            frage.setDefaultButton(QMessageBox.Yes)
            if frage.exec() != QMessageBox.Yes:
                return 0                            # „Nein“: kein zweites Knet-O-MatI auf derselben Werkstatt
            einzel.alten_beenden(alt)
        einzel.starten()
    start = None if test else _startbild(app, "Knet-O-MatI startet …")
    from app.hauptfenster import Hauptfenster
    fenster = Hauptfenster(autostart=not test)
    if start is not None:
        start.close()
    if einzel is not None:
        einzel.zeigen.connect(fenster.nach_vorn)
        einzel.beenden.connect(fenster.close)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, einzel.bereit)         # läuft erst in der Ereignisschleife: ab dann antworten wir
    if test:
        code = offscreen_test(fenster, app)
        fenster.close()
        return code
    fenster.show()
    fehler_pakete = os.environ.pop("KNETOMATI_ABHAENGIGKEITEN_FEHLER", "")   # von start.sh (Nachinstallieren klappte nicht)
    if fehler_pakete:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(2500, lambda: fenster.toasts.zeige(fehler_pakete, "fehler", dauer_ms=60000))
    # Hauptfenster zu = Programm zu. Sonst lief der Prozess unsichtbar weiter,
    # wenn noch ein verstecktes Fenster oder ein Hintergrund-Thread lebte.
    app.setQuitOnLastWindowClosed(True)
    fenster.destroyed.connect(app.quit)
    _alt_close = fenster.closeEvent

    def _close(e):
        _alt_close(e)
        if e.isAccepted():
            app.quit()
    fenster.closeEvent = _close
    code = app.exec()
    try:                                # Reste aufräumen: Blender-Läufe, Sperrdatei, lokaler Server
        from app.beenden import kinder_beenden
        kinder_beenden(warten_s=2.0)
        if einzel is not None:
            einzel.freigeben()
    except Exception:                   # noqa: BLE001
        pass
    if zoom.neustart_gewuenscht and code == 0:          # „Jetzt neu starten“ (z. B. nach geändertem Zoom)
        try:
            import subprocess
            subprocess.Popen([sys.executable, str(WURZEL / "main.py"), *argv], start_new_session=True,
                             stdin=subprocess.DEVNULL)           # Ausgaben weiter ins selbe Protokoll
        except OSError:
            pass
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)   # haengende Nicht-Daemon-Threads duerfen das Beenden nicht blockieren


if __name__ == "__main__":
    sys.exit(main())
