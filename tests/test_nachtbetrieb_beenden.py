"""Nachtbetrieb beim Schließen des Fensters: im Hintergrund weiter warten (Jobs und Wach-Sperren), dann Countdown.

Immer Temp-Werkstatt, offscreen und Befehls-Attrappe – hier wird nie wirklich ausgeschaltet.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

from app.ansicht3d import vorbereiten  # noqa: E402

vorbereiten()
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

_app = QApplication.instance() or QApplication([])

from core.dienste import nachtbetrieb as nb  # noqa: E402


@pytest.fixture(autouse=True)
def kein_echter_befehl(monkeypatch):
    """Sicherheitsnetz: kein Befehl erreicht das System."""
    aufrufe = []

    def fake(befehl):
        aufrufe.append(list(befehl))
        return 0, "fake"
    monkeypatch.setattr(nb, "AUSFUEHREN", fake)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail(f"echter Befehl: {a}"))
    yield aufrufe
    QApplication.instance().setQuitOnLastWindowClosed(True)


class _WS:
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


def _runden(n=5):
    for _ in range(n):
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


def _weg(f):
    f._jetzt_beenden = True
    f.close()
    f.deleteLater()
    _runden()


def _sperre(werkstatt, name):
    d = werkstatt / "wach"
    d.mkdir(exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps({"wer": name, "seit": nb._iso(nb.jetzt()), "bis": None}),
                                    encoding="utf-8")


def test_ohne_jobs_mit_sperre_wartet_im_hintergrund_und_schaltet_aus(werkstatt_tmp, monkeypatch, kein_echter_befehl):
    from app import beenden
    f, ws = _fenster()
    f.nacht.setChecked(True)
    _sperre(werkstatt_tmp, "CM2")
    fragen = []

    def frage(fenster, jobs, nacht=None):
        fragen.append((list(jobs), nacht))
        return beenden.FERTIG
    monkeypatch.setattr(beenden, "frage_beim_schliessen", frage)
    assert f.close() is False                                     # Fenster weg, Programm läuft weiter
    assert fragen == [([], "wartet auf: 1 Wach-Sperre (CM2)")]
    assert f._timer_fertig.isActive() and not ws.beendet and (f.isMinimized() or not f.isVisible())
    f.nachtbetrieb.pruefen()
    f._fertig_pruefen()
    assert not ws.beendet and nb.ist_an()                         # Sperre gilt → weiter warten
    assert "Nachtbetrieb wartet auf: 1 Wach-Sperre (CM2)" in f.windowTitle()
    (werkstatt_tmp / "wach" / "CM2.json").unlink()                # die andere KI-Sitzung ist fertig
    f.nachtbetrieb.pruefen()
    f._fertig_pruefen()
    assert not ws.beendet                                         # erst eine freie Prüfung
    f.nachtbetrieb.pruefen()
    assert f.nachtbetrieb.countdown is not None                   # Countdown mit „Nicht ausschalten“
    assert f.nachtbetrieb.countdown.text.text() == "Alles fertig – der Rechner schaltet sich in 2:00 aus"
    f.nachtbetrieb.countdown._ende = 0                            # 2 Minuten vorspulen
    f.nachtbetrieb.countdown._tick()
    assert "würde jetzt ausschalten" in nb.protokoll_pfad().read_text(encoding="utf-8")  # Testumgebung: gesperrt
    assert not nb.ist_an() and kein_echter_befehl == []
    f._fertig_pruefen()                                           # Nachtbetrieb fertig → Programm beendet sich
    assert ws.beendet and not f._timer_fertig.isActive()
    _weg(f)


def test_mit_job_fertig_machen_wartet_danach_auf_den_nachtbetrieb(monkeypatch):
    from app import beenden
    job = {"id": "j1", "art": "kneten", "status": "laeuft", "anteil": 0.5, "daten": {"modell": "tor"}}
    f, ws = _fenster([job])
    f.nacht.setChecked(True)
    monkeypatch.setattr(beenden, "frage_beim_schliessen", lambda *a: beenden.FERTIG)
    assert f.close() is False
    f._fertig_pruefen()
    assert "Macht noch fertig" in f.windowTitle()
    ws.jobs[0]["status"] = "fertig"                               # letzter Job fertig
    f.nachtbetrieb.pruefen()
    f._fertig_pruefen()
    assert not ws.beendet and f._timer_fertig.isActive()          # Nachtbetrieb ist an → nicht einfach beenden
    f.nachtbetrieb.pruefen()
    assert f.nachtbetrieb.countdown is not None
    f.nachtbetrieb.countdown.knopf.click()                        # „Nicht ausschalten“
    assert not nb.ist_an()
    f._fertig_pruefen()
    assert ws.beendet                                             # Rechner bleibt an, Programm geht zu
    _weg(f)


def test_neuer_start_holt_das_fenster_zurueck_und_uebernimmt(werkstatt_tmp, monkeypatch):
    from app import beenden
    f, ws = _fenster()
    f.nacht.setChecked(True)
    _sperre(werkstatt_tmp, "AN1")
    monkeypatch.setattr(beenden, "frage_beim_schliessen", lambda *a: beenden.FERTIG)
    assert f.close() is False and (f.isMinimized() or not f.isVisible())
    f.nach_vorn()                                                 # zweiter Programmstart → Einzelinstanz „zeigen“
    assert f.isVisible() and not f.isMinimized() and not f._timer_fertig.isActive()
    assert nb.ist_an() and f.nachtbetrieb.timer.isActive()        # derselbe Nachtbetrieb läuft weiter, kein zweiter
    assert QApplication.instance().quitOnLastWindowClosed()
    _weg(f)


def test_rechner_bleibt_an_schaltet_nachtbetrieb_aus(werkstatt_tmp):
    f, ws = _fenster()
    f.nacht.setChecked(True)
    _sperre(werkstatt_tmp, "FZ7")
    assert f.close() is True                                      # offscreen: niemand antwortet → sofort beenden
    assert ws.beendet and not nb.ist_an()
    assert "Rechner bleibt an" in nb.protokoll_pfad().read_text(encoding="utf-8")
    f.deleteLater()
    _runden()


def test_ohne_nachtbetrieb_und_ohne_jobs_keine_frage(monkeypatch):
    from app import beenden
    f, ws = _fenster()
    monkeypatch.setattr(beenden, "frage_beim_schliessen", lambda *a: pytest.fail("keine Frage erwartet"))
    assert f.close() is True and ws.beendet
    f.deleteLater()
    _runden()


@pytest.mark.parametrize("jobs", [[], [{"id": "j1", "status": "laeuft", "anteil": 0.2, "daten": {"modell": "tor"}}]])
def test_dialog_sagt_deutlich_dass_der_rechner_ausgeht(monkeypatch, jobs):
    from app import beenden
    from app.ui import dialoge
    gesehen = {}

    def exec_(dlg):
        gesehen["texte"] = [l.text() for l in dlg.findChildren(QLabel)]
        gesehen["knoepfe"] = [b.text() for b in dlg.findChildren(QPushButton)]
        next(b for b in dlg.findChildren(QPushButton) if b.text().endswith("Rechner aus")).click()
        return 1
    monkeypatch.setattr(beenden, "niemand_sieht_zu", lambda: False)
    monkeypatch.setattr(dialoge._Dialog, "exec", exec_)
    wahl = beenden.frage_beim_schliessen(None, jobs, "wartet auf: 1 Wach-Sperre (CM2)")
    assert wahl == beenden.FERTIG
    assert beenden.NACHT_HINWEIS in gesehen["texte"]
    assert "Nachtbetrieb ist an – der Rechner geht aus, wenn alles fertig ist." in beenden.NACHT_HINWEIS
    assert any("1 Wach-Sperre (CM2)" in t for t in gesehen["texte"])
    assert any("Rechner bleibt an" in k for k in gesehen["knoepfe"])
    assert "Zurück" in gesehen["knoepfe"]


def test_ausschalten_aus_dem_hintergrund_beendet_erst_sauber(monkeypatch):
    """Ganzer Ablauf mit Befehls-Attrappe: verstecktes Fenster → sauber beenden → Ausschaltbefehl (nur Attrappe)."""
    from app import beenden
    f, ws = _fenster()
    f.nacht.setChecked(True)
    befehle = []
    f.nachtbetrieb._ausfuehren = lambda b: (befehle.append(list(b)), (0, ""))[1]
    f.nachtbetrieb._gesperrt = lambda: None
    monkeypatch.setattr(beenden, "frage_beim_schliessen", lambda *a: beenden.FERTIG)
    assert f.close() is False
    f.nachtbetrieb.pruefen()
    f.nachtbetrieb.pruefen()
    assert f.nachtbetrieb.countdown is not None
    f.nachtbetrieb.countdown._ende = 0
    f.nachtbetrieb.countdown._tick()
    assert ws.beendet and not f._timer_fertig.isActive()          # Warteschlange/ComfyUI sauber beendet …
    assert [b[0] for b in befehle] == ["busctl", "systemctl"]     # … dann ausgeschaltet (Attrappe)
    assert nb.zustand()["letzte_nacht"]["ausgeschaltet"] and not nb.ist_an()
    f.deleteLater()
    _runden()
