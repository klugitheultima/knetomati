"""Ein Knet-O-MatI je Werkstatt.

Ein zweiter Start mit derselben Werkstatt holt nur das schon offene Fenster nach vorn (QLocalServer,
Name aus dem gehashten Werkstattpfad). Test-Instanzen mit eigener KNETOMATI_WERKSTATT haben einen
anderen Namen und bleiben unabhängig.

Die Sperrdatei ``<werkstatt>/knetomati.pid`` merkt sich die PID und den Stand (``startet`` bis das Fenster steht,
dann ``bereit``). Antwortet der Server nicht, lebt der Prozess aber noch, ist es entweder ein Knet-O-MatI, das gerade
noch startet (Stand ``startet`` und jung – dann warten, siehe ``startet_noch``/``warten_bis_offen``), oder ein
verwaistes altes Knet-O-MatI (z. B. unsichtbar hängen geblieben).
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
START_HOECHSTENS_S = 180                             # so lange gilt ein „startet“ als Start und nicht als Hänger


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


def alter_s(pid: int) -> float | None:
    """Sekunden seit dem Start des Prozesses (Linux /proc), sonst None."""
    try:
        felder = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        start_ticks = int(felder[19])                # Feld 22 (starttime), nach „)“ ab Feld 3 gezählt
        uptime = float(Path("/proc/uptime").read_text().split()[0])
        return max(0.0, uptime - start_ticks / os.sysconf("SC_CLK_TCK"))
    except (OSError, ValueError, IndexError):
        return None


class Einzelinstanz(QObject):
    zeigen = Signal()
    beenden = Signal()

    def __init__(self, werkstatt: Path, parent=None):
        super().__init__(parent)
        self.werkstatt = Path(werkstatt)
        self.name = name_fuer(self.werkstatt)
        self.sperre = self.werkstatt / "knetomati.pid"
        self.server: QLocalServer | None = None
        self._bereit = False                          # erst nach bereit(): „zeigen“ quittieren, Befehle ausführen
        self._wartend: list[bytes] = []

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

    def stand(self) -> str:
        """Stand aus der Sperrdatei: ``startet``, ``bereit`` oder ``""`` (alte Datei ohne Stand / keine Datei)."""
        try:
            teile = self.sperre.read_text().split()
        except OSError:
            return ""
        return teile[1] if len(teile) > 1 else ""

    def startet_noch(self, pid: int) -> bool:
        """True, wenn das andere Knet-O-MatI gerade erst startet (Fenster noch im Aufbau) – dann nicht als Hänger
        behandeln, sondern warten."""
        if self.stand() == "bereit":
            return False
        a = alter_s(pid)
        return a is not None and a < START_HOECHSTENS_S

    def warten_bis_offen(self, sekunden: float = 90.0, takt=None) -> bool:
        """Wiederholt „zeigen“, bis die andere Instanz antwortet (True) oder die Zeit um ist bzw. sie nicht mehr
        startet (False). ``takt`` wird zwischendurch aufgerufen (z. B. processEvents für einen Startbildschirm)."""
        ende = time.time() + sekunden
        while time.time() < ende:
            if self.senden(b"zeigen", warten_ms=500):
                return True
            pid = self.verwaist()
            if pid is None:
                return False                          # beendet: selbst starten
            if self.stand() == "bereit" and not self.senden(b"zeigen", warten_ms=1500):
                return False                          # fertig gestartet, antwortet trotzdem nicht: hängt
            if takt is not None:
                takt()
            time.sleep(0.3)
        return False

    # ---------- erste Instanz ----------
    def starten(self) -> bool:
        QLocalServer.removeServer(self.name)          # Rest eines abgestürzten Laufs
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        ok = self.server.listen(self.name)
        self.server.newConnection.connect(self._neu)
        try:
            self.werkstatt.mkdir(parents=True, exist_ok=True)
            self.sperre.write_text(f"{os.getpid()} startet\n", encoding="utf-8")
        except OSError:
            pass
        return ok

    def bereit(self):
        """Fenster steht, Ereignisschleife läuft: ab jetzt antwortet diese Instanz (vorher gemerkte Befehle laufen
        jetzt)."""
        self._bereit = True
        wartend, self._wartend = self._wartend, []
        for b in wartend:
            (self.zeigen if b == b"zeigen" else self.beenden).emit()
        try:
            if self.sperre.read_text().split()[0] == str(os.getpid()):
                self.sperre.write_text(f"{os.getpid()} bereit\n", encoding="utf-8")
        except (OSError, IndexError):
            pass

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
            if befehl not in BEFEHLE:
                continue
            if not self._bereit:
                # Das Fenster wird noch gebaut (z. B. processEvents des Startbildschirms): „zeigen“ noch nicht
                # quittieren – der zweite Start wartet dann weiter; „beenden“ merken und nach bereit() ausführen.
                if befehl == b"beenden":
                    self._wartend.append(befehl)
                    c.write(b"ok\n")
                else:
                    c.write(b"startet\n")
                c.flush()
                continue
            c.write(b"ok\n")
            c.flush()
            (self.zeigen if befehl == b"zeigen" else self.beenden).emit()

    def freigeben(self):
        eigene = False
        try:
            eigene = self.sperre.read_text().split()[0] == str(os.getpid())
        except (OSError, IndexError):
            pass
        if self.server is not None:
            self.server.close()
            self.server = None
            if eigene:                                # nicht den Server einer anderen Instanz wegräumen
                QLocalServer.removeServer(self.name)
        if eigene:
            try:
                self.sperre.unlink()
            except OSError:
                pass
