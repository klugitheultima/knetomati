"""Nachbessern respektiert die Basisversion: Baugruppen behalten ihre Teile, Seed/Auflösung/Budget kommen aus der Version,
neue Versionen tragen basis_version und nachbessern_arten (Fall Betonsegment v6 → v7)."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ansicht3d import vorbereiten  # noqa: E402

vorbereiten()
from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])

from core.dienste import auftraege, projekte, versionen  # noqa: E402
from core.motoren import blender, warteschlange  # noqa: E402
from tests.test_baugruppen import SEGMENT_SPEC, ersatz_motoren, quader_glb  # noqa: E402,F401

braucht_blender = pytest.mark.skipif(not blender.blender_bin(), reason="Blender fehlt")
PLAETZE = ["Concrete", "SteelDark", "Hazard"]


class _WS:
    def __init__(self):
        self.eingereiht = []

    def einreihen(self, art, daten):
        self.eingereiht.append((art, json.loads(json.dumps(daten))))
        return f"j{len(self.eingereiht)}"


def _kontext(pid, bid, mid, n):
    from app.kontext import Kontext
    kx = Kontext()
    kx.setze_projekt(pid)
    kx.waehle(bid, mid, n)
    kx.warteschlange = _WS()
    return kx


@pytest.fixture
def segment():
    """Wie das echte Betonsegment: v1 KI-Rumpf (Seed 42, Stufe 1024, 50 000 Dreiecke, Materialien), v2 Baugruppe aus v1.
    Der Auftrag trägt noch den alten Wert max_dreiecke 1000."""
    pid = projekte.anlegen("Spiel", "godot")["id"]
    bid = projekte.bereich_anlegen(pid, "Umgebung")
    mid = projekte.modell_anlegen(pid, bid, "Segment")
    md = projekte.modell_pfad(pid, bid, mid)
    (md / "quellen" / "referenz.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    n1, v1 = projekte.neue_version(pid, bid, mid)
    (v1 / "modell.glb").write_bytes(b"glb")
    versionen.manifest_schreiben(v1, {
        "modell": mid, "version": n1, "quelle": "ki", "status": "zurueck", "eingaben": ["quellen/referenz.png"],
        "parameter": {"aufloesung": 1024, "aufloesung_gewuenscht": 1024, "seed": 42, "max_dreiecke": 50000},
        "materialzuordnung": {"quelle_version": n1, "plaetze": PLAETZE, "optionen": {"glaetten": 1}}})
    n2, v2 = projekte.neue_version(pid, bid, mid)
    (v2 / "modell.glb").write_bytes(b"glb")
    (v2 / "teile.json").write_text(json.dumps(SEGMENT_SPEC), encoding="utf-8")
    versionen.manifest_schreiben(v2, {"modell": mid, "version": n2, "quelle": "baugruppe", "quell_version": n1,
                                      "status": "abnahme", "eingaben": ["quellen/referenz.png"], "parameter": {"oben": "+Y"},
                                      "materialien": ["SteelDark", "Concrete"]})
    a = auftraege.anlegen(pid, {"titel": "Segment", "bereich": bid, "modell": mid, "weg": "ki", "max_dreiecke": 1000})
    auftraege.status_setzen(pid, a["id"], "abnahme")
    return pid, bid, mid, n1, n2, a["id"]


def test_baugruppe_form_knetet_nur_den_rumpf_mit_dessen_werten(segment):
    from app.ui import entscheidung
    pid, bid, mid, n1, n2, aid = segment
    k = _kontext(pid, bid, mid, n2)
    meld = []
    assert entscheidung.neu_kneten(k, lambda t, ok=True: meld.append(t), "Ösen kräftiger", ["form"])
    art, d = k.warteschlange.eingereiht[-1]
    assert art == "kneten"
    assert d["seed"] == 42 and d["aufloesung"] == 1024 and d["max_dreiecke"] == 50000      # nicht 43 / 512 / 1000
    assert d["teile"] == SEGMENT_SPEC and d["rumpf_version"] == n1
    assert d["materialplaetze"] == PLAETZE and d["material_optionen"] == {"glaetten": 1}
    assert d["basis_version"] == n2 and d["nachbessern_arten"] == ["form"]
    assert d["bild"].endswith("quellen/referenz.png") and d["auftrag"] == aid
    assert "KI-Rumpf" in meld[-1] and "Seed 42" in meld[-1]


def test_baugruppe_oberflaeche_nur_materialschritt_auf_dem_rumpf(segment):
    from app.ui import entscheidung
    pid, bid, mid, n1, n2, aid = segment
    k = _kontext(pid, bid, mid, n2)
    meld = []
    assert entscheidung.neu_kneten(k, lambda t, ok=True: meld.append(t), "Beton heller", ["oberflaeche"])
    art, d = k.warteschlange.eingereiht[-1]
    assert art == "materialien" and d["version"] == n1 and d["teile"] == SEGMENT_SPEC
    assert d["plaetze"] == PLAETZE and d["optionen"] == {"glaetten": 1} and d["geometrie_der_version"] is True
    assert d["basis_version"] == n2 and d["nachbessern_arten"] == ["oberflaeche"]
    assert "Baugruppe" in meld[-1]


def test_baugruppe_teile_geht_an_die_ki(segment):
    from app.ui import entscheidung
    pid, bid, mid, n1, n2, aid = segment
    k = _kontext(pid, bid, mid, n2)
    meld = []
    assert entscheidung.neu_kneten(k, lambda t, ok=True: meld.append(t), "dritte Öse in der Mitte", ["teile", "form"])
    assert k.warteschlange.eingereiht == []                                   # nichts geknetet
    a = auftraege.lade(pid, aid)
    assert a["status"] == "zurueck" and "teile" in a["arten"] and "dritte Öse" in a["verlauf"][-1]["notiz"]
    assert "teile.json" in meld[-1] and "KI" in meld[-1]


def test_normale_version_nimmt_werte_der_basis_nicht_alte_standards(segment):
    """Ohne Baugruppe wie bisher neu kneten – aber Stufe und Budget aus der Version (v7-Fehler: 512 und 1000)."""
    from app.ui import entscheidung
    pid, bid, mid, n1, n2, aid = segment
    n3, v3 = projekte.neue_version(pid, bid, mid)
    (v3 / "modell.glb").write_bytes(b"glb")
    versionen.manifest_schreiben(v3, {"modell": mid, "version": n3, "quelle": "ki", "status": "abnahme",
                                      "materialien": ["Concrete", "SteelDark"], "eingaben": ["quellen/referenz.png"],
                                      "parameter": {"aufloesung": 512, "aufloesung_gewuenscht": 1024, "seed": 43,
                                                    "max_dreiecke": 50000}})
    k = _kontext(pid, bid, mid, n3)
    assert entscheidung.neu_kneten(k, lambda t, ok=True: None, "Wand gerader", ["form"])
    art, d = k.warteschlange.eingereiht[-1]
    assert art == "kneten" and "teile" not in d
    assert d["aufloesung"] == 1024 and d["max_dreiecke"] == 50000 and d["seed"] == 44
    assert d["basis_version"] == n3 and d["nachbessern_arten"] == ["form"]
    # nur Oberfläche auf normaler Version: Materialschritt auf der Version selbst, mit Basisfeldern
    assert entscheidung.neu_kneten(k, lambda t, ok=True: None, "", ["oberflaeche"])
    art, d = k.warteschlange.eingereiht[-1]
    assert art == "materialien" and d["version"] == n3 and "teile" not in d and d["basis_version"] == n3


def test_budget_ohne_wert_in_der_version_modell_vor_auftrag(segment):
    from app.ui import entscheidung
    pid, bid, mid, n1, n2, aid = segment
    k = _kontext(pid, bid, mid, n2)
    assert entscheidung.dreiecks_ziel(k) == 1000                               # nur der Auftrag hat einen Wert
    projekte.modell_speichern(pid, bid, mid, {"einstellungen": {"max_dreiecke": 50000, "aufloesung": 1024}})
    assert entscheidung.dreiecks_ziel(k) == 50000                              # Werkstatt-Einstellung gewinnt
    assert entscheidung.knet_werte(k, {"parameter": {}}) == {"aufloesung": 1024, "max_dreiecke": 50000}


def test_baugruppe_der_version_folgt_der_kette(segment):
    from app.ui import entscheidung
    pid, bid, mid, n1, n2, aid = segment
    md = projekte.modell_pfad(pid, bid, mid)
    n3, v3 = projekte.neue_version(pid, bid, mid)                               # Baugruppe aus einer Baugruppe
    (v3 / "teile.json").write_text(json.dumps(SEGMENT_SPEC), encoding="utf-8")
    versionen.manifest_schreiben(v3, {"modell": mid, "version": n3, "quelle": "baugruppe", "quell_version": n2})
    r = entscheidung.baugruppe_der_version(md, v3)
    assert r["version"] == n1 and r["manifest"]["parameter"]["seed"] == 42
    assert entscheidung.baugruppe_der_version(md, md / "versionen" / f"v{n1}") is None
    (v3 / "teile.json").unlink()
    assert entscheidung.baugruppe_der_version(md, v3) is None                    # ohne teile.json keine Baugruppe


# ---------------------------------------------------------------------------------------------- Warteschlange (Fake-Motor)
def _warte(ws, jid, sek=180):
    ende = time.time() + sek
    while time.time() < ende:
        j = next(x for x in ws.liste() if x["id"] == jid)
        if j["status"] in ("fertig", "fehler", "abgebrochen"):
            return j
        time.sleep(0.2)
    raise AssertionError("Zeitüberschreitung")


@braucht_blender
def test_kette_baut_baugruppe_neu_und_schreibt_basis(tmp_path, ersatz_motoren, monkeypatch, werkstatt_tmp):
    from tests.test_motoren import FalscherComfy
    p = projekte.anlegen("Testwelt", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Segment")
    bild = tmp_path / "bild.png"
    bild.write_bytes(b"png")
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])
    ws = warteschlange.Warteschlange(werkstatt_tmp, comfy=FalscherComfy(tmp_path))
    try:
        j = _warte(ws, ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "bild": str(bild), "aufloesung": 512,
                                               "max_dreiecke": 100, "seed": 42, "teile": SEGMENT_SPEC,
                                               "basis_version": 6, "nachbessern_arten": ["form"]}))
        assert j["status"] == "fertig", j
        assert j["ergebnis"]["versionen"] == [1, 2]
        rumpf = versionen.manifest_lesen(projekte.version_pfad(p, b, m, 1))
        bg = versionen.manifest_lesen(projekte.version_pfad(p, b, m, 2))
        assert rumpf["basis_version"] == 6 and rumpf["nachbessern_arten"] == ["form"] and rumpf["parameter"]["seed"] == 42
        assert bg["quelle"] == "baugruppe" and bg["quell_version"] == 1 and bg["rumpf_version"] == 1
        assert bg["basis_version"] == 6 and bg["nachbessern_arten"] == ["form"]
        assert [t["name"] for t in bg["teile"]] == ["Rumpf", "Ringoese_L", "Ringoese_R"]
    finally:
        ws.beenden()


@braucht_blender
def test_materialjob_auf_rumpf_baut_baugruppe_mit_denselben_teilen(tmp_path, ersatz_motoren, monkeypatch, werkstatt_tmp):
    from tests.test_materialien import FARBEN, _glb_quader
    p = projekte.anlegen("Testwelt", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Segment")
    n, vd = projekte.neue_version(p, b, m)
    _glb_quader(vd / "modell.glb", list(FARBEN.values()))
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "status": "abnahme", "materialien": []})
    a = auftraege.anlegen(p, {"titel": "Segment", "bereich": b, "modell": m, "weg": "ki"})
    auftraege.status_setzen(p, a["id"], "in_arbeit")
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])

    class OhneComfy:
        pid = None

        def stoppen(self):
            pass
    ws = warteschlange.Warteschlange(werkstatt_tmp, comfy=OhneComfy())
    try:
        j = _warte(ws, ws.einreihen("materialien", {"projekt": p, "bereich": b, "modell": m, "version": n,
                                                    "plaetze": ["Concrete", "SteelDark"], "geometrie_der_version": True,
                                                    "teile": SEGMENT_SPEC, "basis_version": 5,
                                                    "nachbessern_arten": ["oberflaeche"], "auftrag": a["id"]}))
        assert j["status"] == "fertig", j
        assert j["ergebnis"]["rumpf_version"] == 2 and j["ergebnis"]["version"] == 3
        farben = versionen.manifest_lesen(projekte.version_pfad(p, b, m, 2))
        bg = versionen.manifest_lesen(projekte.version_pfad(p, b, m, 3))
        assert farben["basis_version"] == 5 and "Concrete" in farben["materialien"]
        assert bg["quelle"] == "baugruppe" and bg["quell_version"] == 2 and bg["basis_version"] == 5
        assert bg["nachbessern_arten"] == ["oberflaeche"] and len(bg["teile"]) == 3
        assert (projekte.version_pfad(p, b, m, 3) / "teile.json").is_file()
        assert auftraege.lade(p, a["id"])["status"] == "abnahme"
    finally:
        ws.beenden()
