"""Beenden ohne Reste und Einzelinstanz je Werkstatt (offscreen, immer mit Temp-Werkstatt)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

from app.ansicht3d import vorbereiten  # noqa: E402

vorbereiten()
from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])


class _WS:
    """Kleine Warteschlangen-Attrappe: merkt sich Abbrüche und das Beenden."""

    def __init__(self, beob, jobs=()):
        self.jobs = [dict(j) for j in jobs]
        self.comfy = None
        self.abgebrochen, self.beendet = [], False

    def liste(self):
        return [dict(j) for j in self.jobs]

    def abbrechen(self, jid):
        self.abgebrochen.append(jid)
        for j in self.jobs:
            if j["id"] == jid:
                j["status"] = "abgebrochen"

    def beenden(self):
        self.beendet = True


def _weg(f):
    """Fenster sauber abbauen (die 3D-Seite braucht ein paar Runden der Ereignisschleife)."""
    from PySide6.QtCore import QEventLoop, QTimer
    f.deleteLater()
    for _ in range(5):
        loop = QEventLoop()
        QTimer.singleShot(40, loop.quit)
        loop.exec()


def _fenster(jobs=()):
    from app.hauptfenster import Hauptfenster
    box = {}

    def fabrik(beob):
        box["ws"] = _WS(beob, jobs)
        return box["ws"]
    f = Hauptfenster(warteschlange_fabrik=fabrik, autostart=False)
    f.show()
    return f, box["ws"]


def test_schliessen_ohne_jobs_beendet_sofort():
    f, ws = _fenster()
    assert f.close() is True                       # keine Frage, sofort zu
    assert ws.beendet and ws.abgebrochen == []
    _weg(f)


def test_schliessen_mit_job_bricht_ab_ohne_bildschirm():
    job = {"id": "j1", "art": "kneten", "status": "laeuft", "anteil": 0.4, "daten": {"modell": "tor"}}
    f, ws = _fenster([job])
    assert f.close() is True                       # offscreen: niemand kann antworten → abbrechen & beenden
    assert ws.abgebrochen == ["j1"] and ws.beendet
    _weg(f)


def test_zurueck_laesst_das_fenster_offen(monkeypatch):
    from app import beenden
    job = {"id": "j1", "art": "kneten", "status": "wartend", "daten": {}}
    f, ws = _fenster([job])
    monkeypatch.setattr(beenden, "frage_beim_schliessen", lambda *a: beenden.ZURUECK)
    assert f.close() is False and f.isVisible() and not ws.beendet
    monkeypatch.setattr(beenden, "frage_beim_schliessen", lambda *a: beenden.FERTIG)
    assert f.close() is False                      # weiter arbeiten, Fenster weg
    assert f._timer_fertig.isActive() and not ws.beendet
    ws.jobs[0]["status"] = "fertig"                # letzter Auftrag fertig → Programm beendet sich selbst
    f._fertig_pruefen()
    assert ws.beendet and not f._timer_fertig.isActive()
    QApplication.instance().setQuitOnLastWindowClosed(True)
    _weg(f)


def test_name_haengt_an_der_werkstatt(tmp_path):
    from app.einzelinstanz import name_fuer
    assert name_fuer(tmp_path / "a") == name_fuer(tmp_path / "a")
    assert name_fuer(tmp_path / "a") != name_fuer(tmp_path / "b")


def test_verwaister_prozess_wird_erkannt(tmp_path):
    from app.einzelinstanz import Einzelinstanz
    # ein „altes Knet-O-MatI“: schläft nur, antwortet nicht
    alt = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "main.py"])
    try:
        ei = Einzelinstanz(tmp_path)
        assert ei.verwaist() is None
        (tmp_path / "knetomati.pid").write_text(f"{alt.pid}\n")
        assert ei.schon_offen() is False and ei.verwaist() == alt.pid
        assert ei.alten_beenden(alt.pid)
        alt.wait(timeout=5)
        assert ei.verwaist() is None
    finally:
        if alt.poll() is None:
            alt.kill()


def test_zweiter_start_holt_ersten_nach_vorn(tmp_path):
    """Echte Programmstarts (offscreen, eigene Temp-Werkstatt): der zweite erkennt den ersten und endet sofort;
    „beenden“ an den ersten schließt ihn ohne Reste."""
    from app.einzelinstanz import Einzelinstanz
    w = tmp_path / "werkstatt"
    w.mkdir(exist_ok=True)
    env = dict(os.environ, KNETOMATI_WERKSTATT=str(w), QT_QPA_PLATFORM="offscreen")
    erster = subprocess.Popen([sys.executable, str(WURZEL / "main.py")], cwd=str(WURZEL), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        ende = time.time() + 90
        ei = Einzelinstanz(w)
        while time.time() < ende and not ei.senden(b"zeigen", 300):
            assert erster.poll() is None, erster.stdout.read().decode(errors="replace")[-2000:]
            time.sleep(0.5)
        assert (w / "knetomati.pid").read_text().split()[0] == str(erster.pid)
        zweiter = subprocess.run([sys.executable, str(WURZEL / "main.py")], cwd=str(WURZEL), env=env,
                                 capture_output=True, text=True, timeout=60)
        assert zweiter.returncode == 0 and "läuft schon" in zweiter.stdout
        assert erster.poll() is None                                   # der erste läuft weiter
        andere = tmp_path / "andere"                                   # andere Werkstatt = unabhängig
        assert Einzelinstanz(andere).schon_offen() is False
        assert ei.senden(b"beenden")
        assert erster.wait(timeout=40) == 0
        assert not (w / "knetomati.pid").exists()
    finally:
        if erster.poll() is None:
            erster.kill()


def test_startet_noch_und_bereit(tmp_path):
    """Sperrdatei mit Stand: ein junges „startet“ ist kein Hänger, „bereit“ ohne Antwort schon."""
    from app.einzelinstanz import Einzelinstanz, alter_s
    jung = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "main.py"])
    try:
        ei = Einzelinstanz(tmp_path)
        (tmp_path / "knetomati.pid").write_text(f"{jung.pid} startet\n")
        assert ei.stand() == "startet" and ei.verwaist() == jung.pid
        assert alter_s(jung.pid) is not None and alter_s(jung.pid) < 60
        assert ei.startet_noch(jung.pid) is True
        (tmp_path / "knetomati.pid").write_text(f"{jung.pid} bereit\n")
        assert ei.startet_noch(jung.pid) is False
        assert ei.warten_bis_offen(5) is False                      # bereit, antwortet aber nicht: hängt
        (tmp_path / "knetomati.pid").write_text(f"{jung.pid}\n")      # alte Datei ohne Stand: nach Alter
        assert ei.stand() == "" and ei.startet_noch(jung.pid) is True
    finally:
        jung.kill()
        jung.wait(timeout=5)
    assert ei.warten_bis_offen(5) is False                          # Prozess weg: selbst starten


def test_freigeben_raeumt_fremde_sperre_nicht_weg(tmp_path):
    from app.einzelinstanz import Einzelinstanz
    ei = Einzelinstanz(tmp_path)
    assert ei.starten()
    assert (tmp_path / "knetomati.pid").read_text().split() == [str(os.getpid()), "startet"]
    ei.bereit()
    assert ei.stand() == "bereit"
    (tmp_path / "knetomati.pid").write_text("999999 bereit\n")      # eine andere Instanz hat übernommen
    ei.freigeben()
    assert (tmp_path / "knetomati.pid").read_text().startswith("999999")


def test_zweiter_start_waehrend_des_starts_wartet(tmp_path):
    """Doppelstart: der zweite kommt, während der erste sein Fenster noch aufbaut – er wartet, holt den ersten nach
    vorn und endet, statt „hängt“ zu melden oder ein zweites Knet-O-MatI zu öffnen."""
    from app.einzelinstanz import Einzelinstanz
    w = tmp_path / "werkstatt"
    w.mkdir(exist_ok=True)
    env = dict(os.environ, KNETOMATI_WERKSTATT=str(w), QT_QPA_PLATFORM="offscreen")
    erster = subprocess.Popen([sys.executable, str(WURZEL / "main.py")], cwd=str(WURZEL), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        ende = time.time() + 60
        while time.time() < ende and not (w / "knetomati.pid").exists():   # erster hat die Sperre, baut noch
            time.sleep(0.05)
        zweiter = subprocess.run([sys.executable, str(WURZEL / "main.py")], cwd=str(WURZEL), env=env,
                                 capture_output=True, text=True, timeout=150)
        assert zweiter.returncode == 0 and "läuft schon" in zweiter.stdout, zweiter.stdout + zweiter.stderr
        assert erster.poll() is None
        assert Einzelinstanz(w).senden(b"beenden")
        assert erster.wait(timeout=40) == 0
    finally:
        if erster.poll() is None:
            erster.kill()
