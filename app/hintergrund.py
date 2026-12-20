"""Lange Arbeit nie im GUI-Thread: Funktion in Thread, Ergebnis per queued Signal zurück."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

from app import thread_guard


class Hintergrund(QObject):
    """``hg.starte(fn, args, fertig=cb)``; cb(ok, ergebnis) läuft im GUI-Thread."""

    _fertig = Signal(object, bool, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fertig.connect(self._ende)
        self._offen = 0

    def starte(self, fn, *args, fertig=None, **kw):
        thread_guard.begin()
        self._offen += 1

        def lauf():
            try:
                self._fertig.emit(fertig, True, fn(*args, **kw))
            except Exception as e:  # noqa: BLE001
                self._fertig.emit(fertig, False, f"{type(e).__name__}: {e}")
        threading.Thread(target=lauf, daemon=True).start()

    def _ende(self, cb, ok, ergebnis):
        thread_guard.end()
        self._offen -= 1
        if cb:
            cb(ok, ergebnis)

    def beschaeftigt(self) -> bool:
        return self._offen > 0
