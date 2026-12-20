"""
Schutz für Hintergrund-Threads mit Python-Code.

Problem (gefunden 2026-11-08, Absturz in den GUI-Tests): Pythons zyklische
Speicherbereinigung (gc) läuft in *dem* Thread, der gerade Speicher anfordert.
Läuft sie im Export- oder Import-Thread, räumt sie dort auch Qt-Objekte aus
alten Referenzzyklen ab (z. B. entfernte Rahmen-Items mit ihren Griffen) —
außerhalb des GUI-Threads. Das zerstört Speicher, der Absturz kommt später an
zufälliger Stelle (bei uns in ``QGraphicsScene.render``).

Abhilfe: vor dem Start im GUI-Thread aufräumen und die zyklische Bereinigung
pausieren, bis alle Threads fertig sind; danach wieder im GUI-Thread
aufräumen. Die Worker erzeugen keine Zyklen (numpy/PIL/Bytes), die Pause
kostet also nichts.
"""

from __future__ import annotations

import gc

_active = 0


def begin():
    """Im GUI-Thread vor ``thread.start()`` aufrufen."""
    global _active
    if _active == 0:
        gc.collect()
        gc.disable()
    _active += 1


def end():
    """Im GUI-Thread aufrufen, wenn der Thread fertig ist."""
    global _active
    if _active <= 0:
        return
    _active -= 1
    if _active == 0:
        gc.enable()
        gc.collect()
