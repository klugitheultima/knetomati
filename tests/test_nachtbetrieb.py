"""Nachtbetrieb: Prüfregeln, Wach-Sperren, Countdown, Ausschalten – immer mit Fake-Befehl und Temp-Werkstatt."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

from app.ansicht3d import vorbereiten  # noqa: E402

vorbereiten()
from PySide6.QtCore import QEventLoop, QObject, QTimer, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])

from core.dienste import nachtbetrieb as nb  # noqa: E402


@pytest.fixture(autouse=True)
def kein_echter_befehl(monkeypatch):
    """Sicherheitsnetz: jeder Befehl landet in der Liste, nie im System."""
    aufrufe = []

    def fake(befehl):
        aufrufe.append(list(befehl))
        return 0, "fake"
    monkeypatch.setattr(nb, "AUSFUEHREN", fake)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail(f"echter Befehl: {a}"))
    return aufrufe


def warte(sek):
    ende = time.time() + sek
    while time.time() < ende:
        loop = QEventLoop()
        QTimer.singleShot(30, loop.quit)
        loop.exec()


def tote_pid() -> int:
    pid = 999_999
    while nb.pid_lebt(pid):
        pid -= 1
    return pid


def sperre(werkstatt, name, **felder):
    d = werkstatt / "wach"
    d.mkdir(exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps({"wer": name, "seit": nb._iso(nb.jetzt()), **felder}), encoding="utf-8")


# ---------------------------------------------------------------------------------------------- Kern
def test_jobs_freigaben_und_sperren_halten_wach(werkstatt_tmp):
    assert nb.pruefen([], 0)["frei"]
    r = nb.pruefen([{"id": "a", "status": "laeuft"}, {"id": "b", "status": "wartend"}, {"id": "c", "status": "fehler"}], 0)
    assert not r["frei"] and r["jobs"] == 2 and r["text"] == "wartet auf: 2 Jobs"
    assert not nb.pruefen([], [("p", "a1")])["frei"]
    nb.wach_halten("FZ6", bis=30)
    r = nb.pruefen([], 0)
    assert not r["frei"] and r["text"] == "wartet auf: 1 Wach-Sperre (FZ6)"
    assert nb.wach_freigeben("FZ6") and nb.pruefen([], 0)["frei"]


def test_abgelaufene_tote_und_alte_sperren_gelten_nicht(werkstatt_tmp):
    t = nb.jetzt()
    sperre(werkstatt_tmp, "abgelaufen", bis=nb._iso(t - timedelta(minutes=1)))
    sperre(werkstatt_tmp, "tot", bis=None, pid=tote_pid())
    sperre(werkstatt_tmp, "alt", seit=nb._iso(t - timedelta(hours=13)), bis=None)
    (werkstatt_tmp / "wach" / "kaputt.json").write_text("{nicht json", encoding="utf-8")
    alle = {s["wer"]: s for s in nb.alle_sperren()}
    assert not any(s["gilt"] for s in alle.values()), alle
    assert alle["abgelaufen"]["grund"] == "abgelaufen" and "lebt nicht" in alle["tot"]["grund"]
    assert nb.pruefen([], 0)["frei"]
    sperre(werkstatt_tmp, "lebt", bis=None, pid=os.getpid())
    sperre(werkstatt_tmp, "offen", bis=None)                   # ohne bis/pid: gilt (höchstens 12 h)
    sperre(werkstatt_tmp, "spaeter", bis=nb._iso(t + timedelta(hours=1)))
    assert {s["wer"] for s in nb.gueltige_sperren()} == {"lebt", "offen", "spaeter"}


def test_waechter_braucht_zwei_freie_pruefungen():
    w = nb.Waechter()
    assert not w.schritt({"frei": True})
    assert not w.schritt({"frei": False})
    assert not w.schritt({"frei": True})
    assert w.schritt({"frei": True})


def test_testumgebung_schaltet_nie_aus(werkstatt_tmp, kein_echter_befehl):
    assert "Test" in nb.ausschalten_gesperrt() or nb.ausschalten_gesperrt()
    assert nb.ausschalten_gesperrt({"KIW": str(nb.ECHTE_WERKSTATT), "KNETOMATI_KEIN_AUSSCHALTEN": "1"})
    assert nb.ausschalten_gesperrt({"KIW": str(nb.ECHTE_WERKSTATT), "QT_QPA_PLATFORM": "offscreen"})
    assert "/tmp" in nb.ausschalten_gesperrt({"KNETOMATI_WERKSTATT": "/tmp/xyz"})
    assert "andere" in nb.ausschalten_gesperrt({"KNETOMATI_WERKSTATT": str(Path.home() / "woanders")})
    assert nb.ausschalten_gesperrt({"KIW": str(nb.ECHTE_WERKSTATT)}) is None      # nur die echte Werkstatt darf
    r = nb.rechner_ausschalten("Test")                                           # echte Umgebung hier = Test
    assert r["gesperrt"] and kein_echter_befehl == []
    assert "würde jetzt ausschalten" in nb.protokoll_pfad().read_text(encoding="utf-8")


def test_ausschaltbefehl_mit_ausweichwegen(werkstatt_tmp):
    aufrufe = []

    def fake(b):
        aufrufe.append(b[0])
        if b[0] == "busctl":
            return 0, 's "yes"'
        return (1, "verweigert") if b[0] == "systemctl" else (0, "")
    r = nb.rechner_ausschalten("alles fertig", fake, umgebung={"KIW": str(nb.ECHTE_WERKSTATT)})
    assert r["ok"] and aufrufe == ["busctl", "systemctl", "loginctl"]
    assert not any("sudo" in " ".join(b) for b in nb.BEFEHLE)
    log = nb.protokoll_pfad().read_text(encoding="utf-8")
    assert "CanPowerOff = yes" in log and "systemctl poweroff → rc 1: verweigert" in log and "alles fertig" in log


def test_zustand_bilanz_und_morgen_zusammenfassung(werkstatt_tmp):
    nb.setze_an(True)
    assert json.loads((werkstatt_tmp / "nachtbetrieb.json").read_text())["an"] is True    # übersteht den Neustart
    nb.job_merken({"id": "j1", "status": "fertig"})
    nb.job_merken({"id": "j1", "status": "fertig"})
    nb.job_merken({"id": "j2", "status": "fehler", "meldung": "Blender abgestürzt", "daten": {"modell": "tor"}})
    nb.nacht_abschliessen(True)
    assert not nb.ist_an()
    t = nb.morgen_zusammenfassung()
    assert t.startswith("Heute Nacht: 1 Auftrag fertig, 1 Fehler, ausgeschaltet um ") and "tor: Blender abgestürzt" in t
    assert nb.morgen_zusammenfassung() is None                                        # nur einmal


# ---------------------------------------------------------------------------------------------- Oberfläche
class _Kontext(QObject):
    job_ereignis = Signal(dict)

    def __init__(self, jobs):
        super().__init__()
        self.warteschlange = _WS(jobs)


class _WS:
    def __init__(self, jobs):
        self.jobs = jobs

    def liste(self):
        return [dict(j) for j in self.jobs]


def _steuerung(jobs=None, freigaben=None, gesperrt=None, countdown_s=1):
    from app.nachtbetrieb import Nachtbetrieb
    k = _Kontext(jobs if jobs is not None else [])
    box = {"meldungen": [], "beendet": 0, "befehle": [], "freigaben": freigaben if freigaben is not None else []}

    def fake(b):
        box["befehle"].append(b)
        return 0, ""
    s = Nachtbetrieb(None, k, melde=lambda t, art=None: box["meldungen"].append(t),
                     beenden=lambda: box.__setitem__("beendet", box["beendet"] + 1),
                     freigaben=lambda: box["freigaben"], intervall_ms=60_000, countdown_s=countdown_s,
                     ausfuehren=fake, gesperrt=gesperrt)
    return s, k, box


def test_mit_arbeit_kein_countdown(werkstatt_tmp):
    s, k, box = _steuerung(jobs=[{"id": "a", "status": "laeuft"}], freigaben=[("p", "x")])
    nb.wach_halten("FZ6", bis=10)
    s.setze(True)
    for _ in range(3):
        r = s.pruefen()
    assert s.countdown is None and r["text"] == "wartet auf: 1 Job, 1 Freigabe, 1 Wach-Sperre (FZ6)"
    k.warteschlange.jobs = []
    box["freigaben"] = []
    s.pruefen()
    s.pruefen()
    assert s.countdown is None                                     # Sperre gilt noch
    nb.wach_freigeben("FZ6")
    s.pruefen()
    assert s.countdown is None                                     # erst eine freie Prüfung
    s.pruefen()
    assert s.countdown is not None
    s.stoppen()


def test_countdown_abbrechen(werkstatt_tmp):
    s, k, box = _steuerung(countdown_s=60, gesperrt=lambda: None)
    aus = []
    s.ausgeschaltet.connect(lambda: aus.append(1))
    s.setze(True)
    s.pruefen()
    assert s.countdown is not None and "2:00" not in s.countdown.text.text()
    assert "schaltet sich in 1:00 aus" in s.countdown.text.text() or "0:59" in s.countdown.text.text()
    s.countdown.knopf.click()                                      # „Nicht ausschalten“
    assert s.countdown is None and not nb.ist_an() and aus == [1]
    assert box["meldungen"] == ["Nachtbetrieb ist aus – der Rechner bleibt an."]
    assert box["befehle"] == [] and box["beendet"] == 0
    warte(0.2)


def test_countdown_text_zwei_minuten(werkstatt_tmp):
    s, k, box = _steuerung(countdown_s=120)
    s.setze(True)
    s.pruefen()
    assert s.countdown.text.text() == "Alles fertig – der Rechner schaltet sich in 2:00 aus"
    s.countdown.dialog.reject()                                    # Esc / Fenster zu = nicht ausschalten
    assert not nb.ist_an()


def test_fehler_job_verhindert_ausschalten_nicht(werkstatt_tmp):
    job = {"id": "j9", "status": "laeuft", "art": "kneten", "daten": {"modell": "turm"}}
    s, k, box = _steuerung(jobs=[job], gesperrt=lambda: None)
    s.setze(True)
    job["status"], job["meldung"] = "fehler", "Kein Grafikspeicher"
    k.job_ereignis.connect(s.job_ereignis)
    k.job_ereignis.emit({"job": dict(job)})
    s.pruefen()
    s.pruefen()
    assert s.countdown is not None
    warte(1.4)                                                     # Countdown (1 s) läuft ab
    assert box["beendet"] == 1                                     # erst sauber beenden …
    assert [b[0] for b in box["befehle"]] == ["busctl", "systemctl"]  # … dann ausschalten (Fake)
    ln = nb.zustand()["letzte_nacht"]
    assert ln["ausgeschaltet"] and ln["fehler"][0]["meldung"] == "Kein Grafikspeicher"
    assert "1 Fehler" in nb.morgen_zusammenfassung()


def test_steuerung_in_testumgebung_nur_meldung(werkstatt_tmp):
    s, k, box = _steuerung()                                       # echte Sperrprüfung: Temp-Werkstatt/offscreen
    s.setze(True)
    s.pruefen()
    s.pruefen()
    warte(1.4)
    assert box["befehle"] == [] and box["beendet"] == 0
    assert box["meldungen"] and box["meldungen"][-1].startswith("Nachtbetrieb: würde jetzt ausschalten")
    assert not nb.ist_an()


def test_neue_arbeit_im_countdown_bricht_ihn_ab(werkstatt_tmp):
    s, k, box = _steuerung(countdown_s=60)
    s.setze(True)
    s.pruefen()
    assert s.countdown is not None
    k.warteschlange.jobs = [{"id": "neu", "status": "wartend"}]
    s.pruefen()
    assert s.countdown is None and nb.ist_an()
    s.stoppen()


def test_hauptfenster_schalter_hat_wirkung(werkstatt_tmp):
    from app.hauptfenster import Hauptfenster
    f = Hauptfenster(warteschlange_fabrik=lambda beob: _WS([{"id": "a", "status": "laeuft", "art": "kneten"}]),
                     autostart=False)
    f.show()
    assert "schaltet danach den Rechner aus" in f.nacht.property("hk_text")
    f.nacht.setChecked(True)
    assert nb.ist_an() and f.nacht.isChecked()
    assert f.f_nacht.isVisible() and "wartet auf: 1 Job" in f.f_nacht.text()
    f.nacht.setChecked(False)
    assert not nb.ist_an() and not f.f_nacht.isVisible()
    f._jetzt_beenden = True
    f.close()
    f.deleteLater()
    warte(0.2)
