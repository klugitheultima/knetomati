"""Wiedergabe für die Ton-Welt: QMediaPlayer + QAudioOutput mit Positionsmeldung, Schleife und Bereich (A–B).

Fehlt Qt Multimedia oder ein Audio-Ausgang (z. B. offscreen in Tests), läuft alles ohne Ton weiter (``verfuegbar`` False)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal


class Spieler(QObject):
    position = Signal(float)        # Sekunden
    laeuft_geaendert = Signal(bool)
    fertig = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.schleife = False
        self.bereich: tuple[float, float] | None = None       # Schleifenbereich in s (optional)
        self.pfad: Path | None = None
        self._player = None
        self._out = None
        self.grund = ""
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            self._player = QMediaPlayer(self)
            self._out = QAudioOutput(self)
            self._out.setVolume(0.9)
            self._player.setAudioOutput(self._out)
            self._player.positionChanged.connect(self._pos)
            self._player.playbackStateChanged.connect(self._zustand)
            self._player.mediaStatusChanged.connect(self._medium)
        except Exception as e:  # noqa: BLE001
            self._player = None
            self.grund = f"Wiedergabe nicht verfügbar: {e}"
        self._timer = QTimer(self)                           # feinere Positionslinie als positionChanged
        self._timer.setInterval(30)
        self._timer.timeout.connect(lambda: self._pos(self._player.position()) if self._player else None)

    @property
    def verfuegbar(self) -> bool:
        return self._player is not None

    def laden(self, pfad, behalten: bool = False):
        """Datei laden; ``behalten`` springt an dieselbe Stelle und spielt weiter, wenn gerade gespielt wurde."""
        if self._player is None:
            self.pfad = Path(pfad) if pfad else None
            return
        lief = self.laeuft()
        pos = self._player.position()
        self.pfad = Path(pfad) if pfad else None
        self._player.setSource(QUrl.fromLocalFile(str(pfad)) if pfad else QUrl())
        if behalten and pfad:
            self._player.setPosition(pos)
            if lief:
                self._player.play()

    def laeuft(self) -> bool:
        if self._player is None:
            return False
        from PySide6.QtMultimedia import QMediaPlayer
        return self._player.playbackState() == QMediaPlayer.PlayingState

    def abspielen(self):
        if self._player is None or self.pfad is None:
            return
        if self.bereich and not (self.bereich[0] <= self._player.position() / 1000 < self.bereich[1]):
            self._player.setPosition(int(self.bereich[0] * 1000))
        self._player.play()

    def umschalten(self):
        if self.laeuft():
            self.pause()
        else:
            self.abspielen()

    def pause(self):
        if self._player is not None:
            self._player.pause()

    def stop(self):
        if self._player is not None:
            self._player.stop()

    def springen(self, s: float):
        if self._player is not None:
            self._player.setPosition(int(max(0.0, s) * 1000))
        self.position.emit(max(0.0, s))

    def sekunden(self) -> float:
        return self._player.position() / 1000 if self._player is not None else 0.0

    def _pos(self, ms):
        s = ms / 1000
        if self.bereich and self.laeuft() and s >= self.bereich[1]:
            self._player.setPosition(int(self.bereich[0] * 1000))
            s = self.bereich[0]
        self.position.emit(s)

    def _zustand(self, _st):
        an = self.laeuft()
        self._timer.start() if an else self._timer.stop()
        self.laeuft_geaendert.emit(an)

    def _medium(self, st):
        from PySide6.QtMultimedia import QMediaPlayer
        if st == QMediaPlayer.EndOfMedia:
            if self.schleife:
                self._player.setPosition(int((self.bereich[0] if self.bereich else 0) * 1000))
                self._player.play()
            else:
                self.fertig.emit()
