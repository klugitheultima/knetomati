"""Klickgeschwindigkeit (PF1): Vorschaubilder einmal klein laden und merken, versteckte Seiten erst beim Zeigen neu bauen.

* ``vorschau(pfad, kante)``: liefert ein auf ``kante`` Pixel (längste Seite) verkleinertes Bild als QPixmap. Gemerkt wird
  nach Pfad, Änderungszeit und Größe der Datei – ein neu geschriebenes Bild wird also neu gelesen. Vorher las jede Kachel,
  jede Auftragskarte und jede Chat-Blase das volle Bild (640 px, 600 KB) bei *jedem* Neuaufbau von der Platte.
* ``aufschieben(seite)`` / ``nachholen(seite, fn)``: Eine Seite im Seitenstapel des Hauptfensters, die gerade nicht
  gezeigt wird, baut sich bei „Daten geändert“ nicht sofort neu, sondern merkt es sich und holt es nach: beim Zeigen
  oder nach einer Sekunde Ruhe (dann einmal statt bei jedem Ereignis). Vorher bauten bei jedem Ereignis alle Seiten
  gleichzeitig neu (Bibliothek allein mehrere Sekunden).
"""

from __future__ import annotations

import os
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import QStackedWidget, QWidget

_HOECHSTENS = 1500                                   # Einträge im Bildspeicher (je Eintrag nur ein kleines Bild)
_bilder: OrderedDict[tuple, QPixmap] = OrderedDict()


def _schluessel(pfad, kante: int):
    try:
        st = os.stat(pfad)
    except OSError:
        return None
    return (str(pfad), st.st_mtime_ns, st.st_size, int(kante))


def vorschau(pfad: str | Path, kante: int) -> QPixmap:
    """Bild auf höchstens ``kante`` Pixel (längste Seite, Seitenverhältnis bleibt) – aus dem Speicher, wenn schon gelesen.
    Kleinere Bilder werden nicht vergrößert. Fehlt die Datei oder ist sie kaputt: leeres QPixmap."""
    schl = _schluessel(pfad, kante)
    if schl is None:
        return QPixmap()
    pm = _bilder.get(schl)
    if pm is not None:
        _bilder.move_to_end(schl)
        return pm
    r = QImageReader(str(pfad))
    r.setAutoTransform(True)
    gr = r.size()
    if gr.isValid() and max(gr.width(), gr.height()) > kante:
        r.setScaledSize(gr.scaled(QSize(kante, kante), Qt.KeepAspectRatio))
    bild = r.read()
    pm = QPixmap.fromImage(bild) if not bild.isNull() else QPixmap()
    _bilder[schl] = pm
    while len(_bilder) > _HOECHSTENS:
        _bilder.popitem(last=False)
    return pm


def leeren() -> None:
    """Bildspeicher leeren (für Tests)."""
    _bilder.clear()


LEERLAUF_MS = 1000                                   # so lange nach der letzten Änderung baut eine versteckte Seite vor


def aufschieben(seite: QWidget, fn=None) -> bool:
    """True, wenn ``seite`` gerade versteckt im Seitenstapel liegt: dann den Neuaufbau aufschieben (``nachholen`` im
    showEvent). Mit ``fn`` baut die Seite außerdem nach ``LEERLAUF_MS`` ohne weitere Änderung von selbst vor – mehrere
    Änderungen kurz hintereinander kosten so nur einen Aufbau, und der spätere Klick auf die Seite ist sofort da.
    Außerhalb des Stapels (z. B. in Tests einzeln gebaut) wird nie aufgeschoben."""
    if getattr(seite, "_faul_jetzt", False) or not (isinstance(seite.parentWidget(), QStackedWidget) and seite.isHidden()):
        seite._faul_veraltet = False
        return False
    seite._faul_veraltet = True
    if fn is not None:
        t = getattr(seite, "_faul_timer", None)
        if t is None:
            t = seite._faul_timer = QTimer(seite)
            t.setSingleShot(True)
            t.timeout.connect(lambda: _vorbauen(seite, fn))
        t.start(LEERLAUF_MS)
    return True


def _vorbauen(seite: QWidget, fn) -> None:
    if not getattr(seite, "_faul_veraltet", False):
        return
    seite._faul_jetzt = True
    try:
        nachholen(seite, fn)
    finally:
        seite._faul_jetzt = False


def nachholen(seite: QWidget, fn) -> None:
    """Im showEvent: aufgeschobenen Neuaufbau jetzt ausführen."""
    if getattr(seite, "_faul_veraltet", False):
        seite._faul_veraltet = False
        t = getattr(seite, "_faul_timer", None)
        if t is not None:
            t.stop()
        fn()
