"""Ein Knet-O-MatI je Werkstatt.

Ein zweiter Start mit derselben Werkstatt holt nur das schon offene Fenster nach vorn (QLocalServer,
Name aus dem gehashten Werkstattpfad). Test-Instanzen mit eigener KNETOMATI_WERKSTATT haben einen
anderen Namen und bleiben unabhängig.

Die Sperrdatei ``<werkstatt>/knetomati.pid`` merkt sich die PID. Antwortet der Server nicht, lebt der
Prozess aber noch, ist es ein verwaistes altes Knet-O-MatI (z. B. unsichtbar hängen geblieben).
"""

from __future__ import annotations

import hashlib
import os
import signal
import time
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

BEFEHLE = (b"zeigen", b"beenden")


def name_fuer(werkstatt: Path) -> str:
    h = hashlib.sha1(str(Path(werkstatt).expanduser().resolve()).encode()).hexdigest()[:16]
    return f"knetomati-{os.getuid() if hasattr(os, 'getuid') else 0}-{h}"


def _lebt(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    st = Path(f"/proc/{pid}/stat")
    if st.is_file():
        try:
            if st.read_text().rsplit(")", 1)[1].split()[0] == "Z":   # Zombie zählt nicht
                return False
        except (OSError, IndexError):
            pass
    return True


def _ist_knetomati(pid: int) -> bool:
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
    except OSError:
        return True                                   # ohne /proc: der PID-Datei glauben
    return "main.py" in cmd or "knetomati" in cmd.lower() or "knet-o-mat" in cmd.lower()


class Einzelinstanz(QObject):
    zeigen = Signal()
    beenden = Signal()

    def __init__(self, werkstatt: Path, parent=None):
        super().__init__(parent)
        self.werkstatt = Path(werkstatt)
        self.name = name_fuer(self.werkstatt)
        self.sperre = self.werkstatt / "knetomati.pid"
        self.server: QLocalServer | None = None

    # ---------- zweiter Start ----------
    def senden(self, befehl: bytes = b"zeigen", warten_ms: int = 800) -> bool:
        """Schickt den Befehl an eine laufende Instanz. True = es gibt eine, die antwortet."""
        s = QLocalSocket()
        s.connectToServer(self.name)
        if not s.waitForConnected(warten_ms):
            return False
        s.write(befehl + b"\n")
        s.flush()
        s.waitForBytesWritten(warten_ms)
        s.waitForReadyRead(warten_ms)                 # Quittung „ok“ (alte Instanz lebt wirklich)
        antwort = bytes(s.readAll())
        s.disconnectFromServer()
        return antwort.startswith(b"ok")              # verbunden, aber stumm = hängt (siehe verwaist())

    def schon_offen(self) -> bool:
        return self.senden(b"zeigen")

    def verwaist(self) -> int | None:
        """PID eines alten, nicht antwortenden Knet-O-MatI derselben Werkstatt (sonst None)."""
        try:
            pid = int(self.sperre.read_text().split()[0])
        except (OSError, ValueError, IndexError):
            return None
        if pid == os.getpid() or not _lebt(pid) or not _ist_knetomati(pid):
            return None
        return pid

    @staticmethod
    def alten_beenden(pid: int, warten_s: float = 5.0) -> bool:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                return True
            ende = time.time() + warten_s
            while time.time() < ende:
                if not _lebt(pid):
                    return True
                time.sleep(0.1)
        return not _lebt(pid)

    # ---------- erste Instanz ----------
    def starten(self) -> bool:
        QLocalServer.removeServer(self.name)          # Rest eines abgestürzten Laufs
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        ok = self.server.listen(self.name)
        self.server.newConnection.connect(self._neu)
        try:
            self.werkstatt.mkdir(parents=True, exist_ok=True)
            self.sperre.write_text(f"{os.getpid()}\n", encoding="utf-8")
        except OSError:
            pass
        return ok

    def _neu(self):
        while self.server is not None and self.server.hasPendingConnections():
            c = self.server.nextPendingConnection()
            c.readyRead.connect(lambda c=c: self._lesen(c))
            c.disconnected.connect(c.deleteLater)
            if c.bytesAvailable():
                self._lesen(c)

    def _lesen(self, c: QLocalSocket):
        for zeile in bytes(c.readAll()).split(b"\n"):
            befehl = zeile.strip()
            if befehl in BEFEHLE:
                c.write(b"ok\n")
                c.flush()
                (self.zeigen if befehl == b"zeigen" else self.beenden).emit()

    def freigeben(self):
        if self.server is not None:
            self.server.close()
            self.server = None
            QLocalServer.removeServer(self.name)
        try:
            if self.sperre.read_text().split()[0] == str(os.getpid()):
                self.sperre.unlink()
        except (OSError, IndexError):
            pass
