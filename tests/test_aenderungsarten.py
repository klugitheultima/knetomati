"""Änderungsarten („Was soll sich ändern?“): Chips, Speichern je Markierung/Auftrag, Weiche in neu_kneten, alte Daten."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ansicht3d import vorbereiten  # noqa: E402

vorbereiten()
from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])

from core.dienste import auftraege, projekte, versionen  # noqa: E402


class _WS:
    def __init__(self):
        self.eingereiht = []

    def einreihen(self, art, daten):
        self.eingereiht.append((art, daten))
        return f"j{len(self.eingereiht)}"


@pytest.fixture
def k():
    from app.kontext import Kontext
    pid = projekte.anlegen("Spiel", "godot")["id"]
    bid = projekte.bereich_anlegen(pid, "Waffen")
    mid = projekte.modell_anlegen(pid, bid, "Axt")
    (projekte.modell_pfad(pid, bid, mid) / "quellen" / "axt.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    n, vd = projekte.neue_version(pid, bid, mid)
    (vd / "modell.glb").write_bytes(b"glb")
    versionen.manifest_schreiben(vd, {"modell": mid, "version": n, "status": "abnahme", "materialien": ["Holz", "Metall"]})
    a = auftraege.anlegen(pid, {"titel": "Axt", "bereich": bid, "modell": mid, "materialplaetze": ["Holz", "Metall"]})
    auftraege.status_setzen(pid, a["id"], "abnahme")
    kx = Kontext()
    kx.setze_projekt(pid)
    kx.waehle(bid, mid, n)
    kx.warteschlange = _WS()
    kx.auftrag_id = a["id"]
    return kx


def test_chips_mehrfachauswahl_und_normal():
    from app.ui.aenderung_chips import AenderungsChips, normal, nur_oberflaeche
    c = AenderungsChips()
    gesehen = []
    c.geaendert.connect(gesehen.append)
    c.knoepfe["oberflaeche"].click()
    c.knoepfe["teile"].click()
    assert c.arten() == ["oberflaeche", "teile"] and gesehen[-1] == ["oberflaeche", "teile"]
    assert all(b.property("hk_titel") for b in c.knoepfe.values())          # jede Art hat eine Hover-Erklärung
    c.setze(["detailgrad", "quatsch"])
    assert c.arten() == ["detailgrad"]
    assert normal(None) == [] and normal("form") == ["form"]
    assert nur_oberflaeche(["oberflaeche"]) and not nur_oberflaeche(["oberflaeche", "form"]) and not nur_oberflaeche([])


def test_markierung_speichert_arten_und_alte_bleiben_gueltig(k):
    from app.ui import entscheidung
    vd = k.version_dir()
    versionen.markierung_hinzu(vd, "Griff dünner", [0, 0, 0], {})                       # alt: ohne Art
    m = versionen.markierung_hinzu(vd, "Klinge matter", [1, 0, 0], {}, arten=["oberflaeche"])
    assert m["arten"] == ["oberflaeche"]
    alle = versionen.markierungen_lesen(vd)
    assert "arten" not in alle[0]
    assert entscheidung.wunsch_text(vd, "") == "1) Griff dünner; 2) [Oberfläche & Farbe] Klinge matter"
    assert entscheidung.wunsch_arten(vd) == ["oberflaeche"]


def test_auftrag_verlauf_und_text_fuer_die_ki(k):
    from app.ui import entscheidung
    vd = k.version_dir()
    versionen.markierung_hinzu(vd, "Klinge matter", [1, 0, 0], {}, arten=["oberflaeche"])
    assert entscheidung.ki_beauftragen(k, lambda *a: None, entscheidung.wunsch_text(vd, ""), ["oberflaeche"])
    a = auftraege.lade(k.projekt, k.auftrag_id)
    assert a["status"] == "zurueck" and a["arten"] == ["oberflaeche"]
    assert a["verlauf"][-1]["arten"] == ["oberflaeche"]
    md = auftraege.markdown(k.projekt, k.auftrag_id)
    assert "## Was soll sich ändern" in md and "Geometrie nicht neu kneten" in md
    # alte Aufträge/Einträge ohne Art: kein Abschnitt, kein Fehler
    auftraege.status_setzen(k.projekt, k.auftrag_id, "abnahme", "ok")
    a = auftraege.lade(k.projekt, k.auftrag_id)
    assert "arten" not in a["verlauf"][-1] and a["arten"] == ["oberflaeche"]
    auftraege.status_setzen(k.projekt, k.auftrag_id, "zurueck", "Form", arten=["form"])
    assert "Geometrie nicht neu kneten" not in auftraege.markdown(k.projekt, k.auftrag_id)


def test_nur_oberflaeche_knetet_nicht_neu(k):
    from app.ui import entscheidung
    meld = []
    assert entscheidung.neu_kneten(k, lambda t, ok=True: meld.append(t), "Klinge matter", ["oberflaeche"])
    art, d = k.warteschlange.eingereiht[-1]
    assert art == "materialien" and d["version"] == k.version and d["geometrie_der_version"] is True
    assert d["plaetze"] == ["Holz", "Metall"] and "Klinge matter" in d["hinweis"]
    assert "Form bleibt" in meld[-1]
    assert auftraege.lade(k.projekt, k.auftrag_id)["verlauf"][-1]["arten"] == ["oberflaeche"]


def test_form_knetet_wie_bisher(k):
    from app.ui import entscheidung
    assert entscheidung.neu_kneten(k, lambda t, ok=True: None, "länger", ["form", "oberflaeche"])
    art, d = k.warteschlange.eingereiht[-1]
    assert art == "kneten" and "Form / 3D" in d["beschreibung"] and "länger" in d["beschreibung"]
    assert entscheidung.neu_kneten(k, lambda t, ok=True: None, "länger")                  # ohne Art: wie früher
    art, d = k.warteschlange.eingereiht[-1]
    assert art == "kneten" and d["beschreibung"] == "Änderungswünsche: länger"


def test_nachbessern_menue_hat_chips_und_passt_den_knopf_an():
    from app.ui import entscheidung
    menue, b_neu, b_ki = entscheidung.baue_nachbessern_menue(None, lambda: None, lambda: None, ["oberflaeche"])
    assert menue.chips.arten() == ["oberflaeche"]
    assert "Form bleibt" in b_neu.titel.text()
    menue.chips.knoepfe["form"].click()
    assert "neu kneten" in b_neu.titel.text()
