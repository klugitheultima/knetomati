"""Papierkorb: verschieben statt löschen, zurückholen, Aufträge, blockierende Jobs, Oberfläche (offscreen, Temp-Werkstatt)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import pfade  # noqa: E402
from core.dienste import auftraege, papierkorb, projekte  # noqa: E402


@pytest.fixture
def welt():
    """Projekt mit einem Bereich, einem Modell (zwei Versionen) und einem Auftrag dazu."""
    pid = projekte.anlegen("Testspiel", "godot")["id"]
    bid = projekte.bereich_anlegen(pid, "Burg")
    mid = projekte.modell_anlegen(pid, bid, "Tor")
    for _ in range(2):
        n, vp = projekte.neue_version(pid, bid, mid)
        (vp / "modell.glb").write_bytes(b"x" * 1000)
    a = auftraege.anlegen(pid, {"titel": "Tor bauen", "bereich": bid, "modell": mid})
    auftraege.status_setzen(pid, a["id"], "in_arbeit")
    return pid, bid, mid, a["id"]


def _status(pid, aid):
    return auftraege.lade(pid, aid)["status"]


def test_modell_wandert_in_den_papierkorb_und_zurueck(welt):
    pid, bid, mid, aid = welt
    md = projekte.modell_pfad(pid, bid, mid)
    info = papierkorb.vorschau(pid, bid, mid)
    assert info["art"] == "modell" and info["versionen"] == 2 and info["groesse_bytes"] >= 2000
    assert info["auftraege"] == [aid]

    meta = papierkorb.loeschen(pid, bid, mid)
    assert not md.exists()
    ed = pfade.daten() / "papierkorb" / meta["eintrag"]
    assert (ed / "meta.json").is_file() and (ed / "inhalt" / "modell.json").is_file()
    assert meta["original"] == str(md.relative_to(pfade.daten()))
    assert _status(pid, aid) == "verworfen"
    assert "Papierkorb" in auftraege.lade(pid, aid).get("notiz", "")
    assert [m["eintrag"] for m in papierkorb.liste()] == [meta["eintrag"]]

    papierkorb.wiederherstellen(meta["eintrag"])
    assert (md / "modell.json").is_file() and projekte.versionen_liste(md) == [1, 2]
    assert _status(pid, aid) == "in_arbeit"
    assert papierkorb.liste() == []


def test_version_bereich_projekt(welt):
    pid, bid, mid, aid = welt
    md = projekte.modell_pfad(pid, bid, mid)
    mv = papierkorb.loeschen(pid, bid, mid, version=1)
    assert projekte.versionen_liste(md) == [2] and mv["art"] == "version"
    assert _status(pid, aid) == "in_arbeit"          # das Modell selbst bleibt – der Auftrag auch

    mb = papierkorb.loeschen(pid, bid)
    assert mb["art"] == "bereich" and mb["modelle"] == 1
    assert projekte.baum(pid)["bereiche"] == []

    mp = papierkorb.loeschen(pid)
    assert mp["art"] == "projekt" and pid not in [p["id"] for p in projekte.liste()]
    assert len(papierkorb.liste()) == 3

    assert papierkorb.endgueltig_leeren(mv["eintrag"]) == 1
    assert papierkorb.endgueltig_leeren() == 2
    assert papierkorb.liste() == []


def test_laufender_job_blockiert(welt):
    pid, bid, mid, _ = welt
    jobs = [{"id": "j1", "art": "kneten", "status": "laeuft", "daten": {"projekt": pid, "bereich": bid, "modell": mid}}]
    with pytest.raises(papierkorb.Blockiert):
        papierkorb.loeschen(pid, bid, mid, jobs=jobs)
    assert projekte.modell_pfad(pid, bid, mid).is_dir()
    jobs[0]["status"] = "fertig"
    assert papierkorb.loeschen(pid, bid, mid, jobs=jobs)["art"] == "modell"


def test_zurueckholen_nur_wenn_platz_frei(welt):
    pid, bid, mid, _ = welt
    meta = papierkorb.loeschen(pid, bid, mid)
    projekte.modell_anlegen(pid, bid, "Tor")          # gleicher Name, gleicher Ordner
    with pytest.raises(papierkorb.Blockiert):
        papierkorb.wiederherstellen(meta["eintrag"])
    assert papierkorb.liste()                        # nichts verloren


# ---------------------------------------------------------------- Oberfläche
_APP = []          # die QApplication muss die ganze Sitzung leben (sonst hängen globale Helfer an einer gelöschten)


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication
    from app import theme
    if not _APP:
        _APP.append(QApplication.instance() or QApplication([]))
    _APP[0].setStyleSheet(theme.qss())
    return _APP[0]


class _Fenster:
    def __init__(self):
        self.meldungen = []
        self.projektliste_neu = 0

    def melde(self, text, art=None, knopf=None):
        self.meldungen.append((text, art, knopf))

    def aktualisiere_projektliste(self):
        self.projektliste_neu += 1


def test_oberflaeche_rueckfrage_toast_und_rueckgaengig(welt, qapp, monkeypatch):
    from app.kontext import Kontext
    from app.ui import papierkorb as ui
    pid, bid, mid, _ = welt
    k = Kontext()
    k.setze_projekt(pid)
    k.waehle(bid, mid, 2)
    f = _Fenster()
    fragen = []
    monkeypatch.setattr(ui, "bestaetigen", lambda *a, **kw: fragen.append(a) or False)
    assert ui.in_papierkorb(f, k, pid, bid, mid) is None          # „Behalten“: nichts passiert
    assert "2 Versionen" in fragen[0][2]
    assert projekte.modell_pfad(pid, bid, mid).is_dir()

    monkeypatch.setattr(ui, "bestaetigen", lambda *a, **kw: True)
    meta = ui.in_papierkorb(f, k, pid, bid, mid)
    assert meta and k.modell == "" and f.projektliste_neu == 1
    text, art, knopf = f.meldungen[-1]
    assert "Papierkorb" in text and knopf[0] == "Rückgängig"
    knopf[1]()                                                     # Toast-Knopf „Rückgängig“
    assert projekte.modell_pfad(pid, bid, mid).is_dir()
    assert "wieder da" in f.meldungen[-1][0]


def test_oberflaeche_blockiert_durch_job(welt, qapp, monkeypatch):
    from app.kontext import Kontext
    from app.ui import papierkorb as ui
    pid, bid, mid, _ = welt
    k = Kontext()
    k.jobs["j"] = {"id": "j", "status": "wartend", "daten": {"projekt": pid, "bereich": bid, "modell": mid}}
    f = _Fenster()
    monkeypatch.setattr(ui, "bestaetigen", lambda *a, **kw: True)
    assert ui.in_papierkorb(f, k, pid, bid, mid) is None
    assert f.meldungen[-1][1] == "warn"
    assert projekte.modell_pfad(pid, bid, mid).is_dir()


def test_ziel_aus_pfad(welt):
    from app.ui import papierkorb as ui
    pid, bid, mid, _ = welt
    pd = projekte.projekt_pfad(pid)
    assert ui.ziel_aus_pfad(pid, pd) == {}
    assert ui.ziel_aus_pfad(pid, pd / "bereiche" / bid) == {"bereich": bid}
    assert ui.ziel_aus_pfad(pid, pd / "bereiche" / bid / mid) == {"bereich": bid, "modell": mid}
    assert ui.ziel_aus_pfad(pid, pd / "bereiche" / bid / mid / "versionen" / "v2") == {"bereich": bid, "modell": mid, "version": 2}
    assert ui.ziel_aus_pfad(pid, pd / "bereiche" / bid / mid / "quellen") is None
    assert ui.ziel_aus_pfad(pid, pd / "auftraege") is None


def test_papierkorb_dialog_und_menues(welt, qapp, monkeypatch):
    from app.kontext import Kontext
    from app.ui import papierkorb as ui
    from app.ui.projektbaum import Projektbaum
    from PySide6.QtWidgets import QTreeWidgetItemIterator
    pid, bid, mid, _ = welt
    k = Kontext()
    k.setze_projekt(pid)
    baum = Projektbaum(k)
    it = QTreeWidgetItemIterator(baum.baum)
    texte = {}
    while it.value():
        d = it.value().data(0, Qt_UserRole())
        if d:
            m = baum.menue_fuer(it.value())
            texte[d[0]] = [a.text() for a in m.actions()]
        it += 1
    del it        # der Iterator darf den Baum nicht überleben (sonst Speicherfehler beim Beenden)
    assert any("Projekt in den Papierkorb" in t for t in texte["projekt"])
    assert any("Bereich in den Papierkorb" in t for t in texte["bereich"])
    assert any("Modell in den Papierkorb" in t for t in texte["modell"])
    assert any("Nur eine Version" in t for t in texte["modell"])       # zwei Versionen → Einzelversion löschbar

    f = _Fenster()
    papierkorb.loeschen(pid, bid, mid)
    dlg = ui.PapierkorbDialog(None, k)
    dlg.fenster = f
    assert len(dlg.zeilen) == 1 and dlg.b_leeren.isEnabled()
    dlg.zurueck(dlg.zeilen[0].meta["eintrag"])
    assert dlg.zeilen == [] and not dlg.b_leeren.isEnabled()
    papierkorb.loeschen(pid, bid, mid)
    dlg.neu()
    monkeypatch.setattr(ui, "bestaetigen", lambda *a, **kw: False)
    dlg.leeren()
    assert len(papierkorb.liste()) == 1                                   # „Behalten“ gewählt
    monkeypatch.setattr(ui, "bestaetigen", lambda *a, **kw: True)
    dlg.leeren()
    assert papierkorb.liste() == [] and dlg.zeilen == []
    _abbauen(dlg, baum, k)


def _abbauen(*objekte):
    """Widgets und Kontext in fester Reihenfolge abbauen, solange Qt noch lebt (sonst knallt es beim Beenden)."""
    from PySide6.QtCore import QCoreApplication, QEvent
    for o in objekte:
        if hasattr(o, "close"):
            o.close()
        o.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QCoreApplication.processEvents()


def Qt_UserRole():
    from PySide6.QtCore import Qt
    return Qt.UserRole
