"""EG2: Begehen prallt an den Prüfkörpern aus den Beilagen ab (zustaende.json-Boxen, sonst Wandboxen aus grundriss.json),
mit Vorrang vor Kollisionsknoten im GLB und der sichtbaren Form; Türflügel folgen ihrem Knoten, begehbare Flächen aus
grundriss.json sind Boden; Taste K zeigt die Boxen; der Lücken-Zähler vergleicht mit ihnen. Nur neutrale Demodaten."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from tests.test_eg1 import _gehe, _hof, _setze, _status
from tests.test_gui import fenster, warte, ws  # noqa: F401
from tests.test_ui13 import _js, _laden


def _beilagen(pfad: Path, zustaende: dict | None = None, grundriss: dict | None = None):
    bl = Path(pfad).parent / "beilagen"
    bl.mkdir(parents=True, exist_ok=True)
    if zustaende is not None:
        (bl / "zustaende.json").write_text(json.dumps(zustaende), encoding="utf-8")
    if grundriss is not None:
        (bl / "grundriss.json").write_text(json.dumps(grundriss), encoding="utf-8")


# ---------------------------------------------------------------------------------------------- Lesen (ohne Qt)
def test_pruefkoerper_lesen_quellen_und_formen(tmp_path):
    from core.dienste import pruefkoerper as pk
    from tests.test_grundriss import plan
    assert pk.lesen(tmp_path)["quelle"] is None and pk.lesen(None)["quelle"] is None
    # grundriss.json allein: Wandboxen (Tür frei, Sturz bleibt, Fenster zu), Türflügel, Boden
    g = plan()
    g["buehne"] = [{"id": "Podest", "boden_y": 1.2, "polygon": [[0, 0], [1, 0], [1, 1]]}]
    _beilagen(tmp_path / "modell.glb", grundriss=g)
    d = pk.lesen(tmp_path)
    assert d["quelle"] == "grundriss" and d["fluegel"] == [{"knoten": "Tuer", "art": "tuer"}]
    w0 = [b for b in d["boxen"] if b["name"] == "EG/Wand0"]
    assert len(w0) == 3                                                  # links, Sturz über der Tür, rechts
    sturz = next(b for b in w0 if b["groesse"][0] == pytest.approx(1.4))
    assert sturz["mitte"][1] == pytest.approx((2.2 + 2.6) / 2) and sturz["groesse"][1] == pytest.approx(0.4)
    assert sum(b["groesse"][0] for b in w0) == pytest.approx(6.3)        # 6 m Achse + 2 × halbe Dicke
    w2 = [b for b in d["boxen"] if b["name"] == "EG/Wand2"]
    assert len(w2) == 1 and w2[0]["groesse"][0] == pytest.approx(6.3)    # Fenster zu: eine durchgehende Box
    w1 = next(b for b in d["boxen"] if b["name"] == "EG/Wand1")          # Wand entlang +Z → um −90° gedreht
    assert w1["drehung_y"] == pytest.approx(-math.pi / 2) and w1["mitte"] == pytest.approx([3.0, 1.3, 0.0])
    assert [b["boden_y"] for b in d["boeden"]] == [0.0, 1.2] and d["boeden"][1]["buehne"]
    assert d["text"] == "Prüfkörper aus grundriss.json (6 Wandboxen, 1 Türflügel)"
    # zustaende.json hat Vorrang; Grundzustand aus zusatz.grundzustand, sonst intakt; Knotenbezug bleibt
    z = {"format": "1", "zusatz": {"grundzustand": "aus"}, "zustaende": [
        {"name": "aus", "kollision": [{"mitte": [0, 1, 0], "groesse": [1, 2, 1], "drehung_y": 0.0},
                                      {"mitte": [1, 1, 0], "groesse": [1, 2, 0.1], "drehung_y": 0.5, "knoten": "Tuer"}]},
        {"name": "zerstoert", "kollision": [{"mitte": [0, 0.5, 0], "groesse": [2, 1, 2], "drehung_y": 0.0},
                                            {"mitte": [0, 0], "groesse": [1, 1, 1]}]}]}
    _beilagen(tmp_path / "modell.glb", zustaende=z)
    d = pk.lesen(tmp_path)
    assert d["quelle"] == "beilage" and d["zustand"] == "aus" and len(d["boxen"]) == 2
    assert d["boxen"][1]["knoten"] == "Tuer" and d["fluegel"] == [] and len(d["boeden"]) == 2
    assert d["text"] == "Kollision aus Beilage (2 Boxen, davon 1 Türflügel)"
    d = pk.lesen(tmp_path, "zerstoert")
    assert d["zustand"] == "zerstoert" and len(d["boxen"]) == 1 and d["text"] == "Kollision aus Beilage (1 Box)"
    assert pk.lesen(tmp_path, "gibt_es_nicht")["zustand"] == "aus"


# ---------------------------------------------------------------------------------------------- Prüfkörper aus grundriss.json
def _haus_mit_grundriss(pfad: Path) -> Path:
    from tests.test_grundriss import haus, plan
    haus(pfad)
    _beilagen(pfad, grundriss=plan())
    return Path(pfad)


def test_begehen_an_wandboxen_aus_dem_grundriss_tuerfluegel_folgt_dem_clip(fenster, ws):
    s, a3, _ = _laden(fenster, _haus_mit_grundriss, "Haus")
    s.b_ego.click()
    e = _js(a3, "JSON.stringify(viewer.egoInfo())")
    assert e["quelle"] == "grundriss"
    pk = e["pruefkoerper"]
    assert pk["boxen"] == 6 and pk["fluegel"] == 1 and pk["boeden"] == 1
    st = _status(a3)
    assert "Prüfkörper aus grundriss.json (6 Wandboxen, 1 Türflügel)" in st["t"] and st["k"] == ""
    # Wand neben der Tür hält (Außenseite z = −2,65)
    _setze(a3, [1.5, 1.7, -5.0], [1.5, 1.7, 0])
    assert _gehe(a3, "KeyW", 3.0)["pos"][2] == pytest.approx(-2.95, abs=0.01)
    # Tür zu: der Flügel-Prüfkörper (Hülle des Türblatts, z −2,52 … −2,48) hält
    _setze(a3, [-1.0, 1.7, -5.0], [-1.0, 1.7, 0])
    assert _gehe(a3, "KeyW", 3.0)["pos"][2] == pytest.approx(-2.82, abs=0.01)
    # Tür auf (Clip-Ende): der Flügel dreht mit, der Durchgang ist frei
    _js(a3, "viewer.zustand({clip: 'Tuer_Oeffnen', stelle: 'ende'}, false); 1")
    _setze(a3, [-1.0, 1.7, -5.0], [-1.0, 1.7, 0])
    e = _gehe(a3, "KeyW", 4.0)
    assert e["pos"][2] > 0.5 and e["fuss"] == pytest.approx(0, abs=1e-3)
    assert e["luecken"]["durch"] == 0                                   # Türblatt und Flügel-Prüfkörper gehen zusammen
    # Fenster sind zu: von innen an die Fensterwand (Innenseite z = 2,35)
    _setze(a3, [0.5, 1.7, 0.0], [0.5, 1.7, 5])
    assert _gehe(a3, "KeyW", 3.0)["pos"][2] == pytest.approx(2.05, abs=0.01)
    # K bzw. „Kollision zeigen“: die Prüfkörper als Kanten, der Boden als Umriss
    s.b_kollision.setChecked(True)
    assert warte(lambda: _js(a3, "JSON.stringify(viewer.egoAnzeigeInfo())")["sichtbar"], 3)
    a = _js(a3, "JSON.stringify(viewer.egoAnzeigeInfo())")
    assert a["quader"] == 7 and a["boeden"] == 1
    s.b_kollision.setChecked(False)
    assert warte(lambda: not _js(a3, "JSON.stringify(viewer.egoAnzeigeInfo())")["sichtbar"], 3)


# ---------------------------------------------------------------------------------------------- zustaende.json
def _haus_mit_boxen(pfad: Path) -> Path:
    from tests.test_grundriss import haus, plan
    haus(pfad)
    g = plan()
    g["geschosse"][0]["waende"] = []                    # grundriss nur für den Boden (zustaende.json hat Vorrang)
    _beilagen(pfad, grundriss=g, zustaende={"format": "1", "zustaende": [{"name": "intakt", "kollision": [
        {"mitte": [-2.5, 1.3, -2.5], "groesse": [1.6, 2.6, 0.3], "drehung_y": 0.0},
        {"mitte": [-1.0, 1.095, -2.5], "groesse": [1.36, 2.17, 0.04], "drehung_y": 0.0, "knoten": "Tuer"}]}]})
    return Path(pfad)


def test_beilagen_boxen_mit_knotenbezug_folgen_der_tuer(fenster, ws):
    s, a3, _ = _laden(fenster, _haus_mit_boxen, "Haus")
    s.b_ego.click()
    e = _js(a3, "JSON.stringify(viewer.egoInfo())")
    assert e["quelle"] == "beilage" and e["pruefkoerper"]["beweglich"] == 1 and e["pruefkoerper"]["boeden"] == 1
    assert "Kollision aus Beilage (2 Boxen, davon 1 Türflügel)" in _status(a3)["t"]
    _setze(a3, [-2.5, 1.7, -5.0], [-2.5, 1.7, 0])
    assert _gehe(a3, "KeyW", 3.0)["pos"][2] == pytest.approx(-2.95, abs=0.01)
    _setze(a3, [-1.0, 1.7, -5.0], [-1.0, 1.7, 0])
    assert _gehe(a3, "KeyW", 3.0)["pos"][2] == pytest.approx(-2.82, abs=0.01)
    _js(a3, "viewer.zustand({clip: 'Tuer_Oeffnen', stelle: 'ende'}, false); 1")
    _setze(a3, [-1.0, 1.7, -5.0], [-1.0, 1.7, 0])
    assert _gehe(a3, "KeyW", 4.0)["pos"][2] > 0.5
    # die übrige sichtbare Wand hat hier keine Box: der Zähler meldet es
    _setze(a3, [1.5, 1.7, -5.0], [1.5, 1.7, 0])
    e = _gehe(a3, "KeyW", 3.0)
    assert e["pos"][2] > -2 and e["luecken"]["durch"] >= 1


def _hof_mit_beilage(pfad: Path) -> Path:
    _hof(pfad)
    _beilagen(pfad, zustaende={"zustaende": [{"name": "intakt", "kollision": [
        {"mitte": [3.0, 1.5, 2.1], "groesse": [4.0, 3.0, 0.2], "drehung_y": 0.0}]}]},
        grundriss={"format": 1, "geschosse": [], "buehne": [{"id": "Rampe", "boden_y": 0.3,
                                                            "polygon": [[-4, -2], [-2, -2], [-2, 6], [-4, 6]]}]})
    return Path(pfad)


def test_beilage_geht_vor_kollisionsknoten_und_buehne_ist_boden(fenster, ws):
    s, a3, _ = _laden(fenster, _hof_mit_beilage, "Hof")
    s.b_ego.click()
    e = _js(a3, "JSON.stringify(viewer.egoInfo())")
    assert e["quelle"] == "beilage" and e["koerper"] == 5                # Kollisionsknoten im GLB: da, aber nicht benutzt
    st = _status(a3)
    assert "Kollision aus Beilage (1 Box)" in st["t"] and "Kollisionsknoten im GLB nicht benutzt" in st["t"]
    # Gasse B: jetzt hält die Beilagen-Box (Vorderseite z = 2,0)
    _setze(a3, [3.0, 1.7, -4.0], [3.0, 1.7, 0])
    e = _gehe(a3, "KeyW", 5.0, umschalt=True)
    assert e["pos"][2] == pytest.approx(1.7, abs=0.01) and e["luecken"]["durch"] == 0
    # Gasse A: Wand A hat nur einen GLB-Kollisionsknoten, keine Beilagen-Box → hindurch, Zähler meldet es;
    # die Bühne aus grundriss.json (0,3 m) ist Boden
    _setze(a3, [-3.0, 1.7, -4.0], [-3.0, 1.7, 0])
    e = _gehe(a3, "KeyW", 1.5, umschalt=True)
    assert e["pos"][2] == pytest.approx(2.75, abs=0.01) and e["fuss"] == pytest.approx(0.3, abs=1e-3)
    assert e["luecken"]["durch"] == 1
    # die unsichtbare „Geist“-Box (nur GLB) hält nicht mehr
    _setze(a3, [0.0, 1.7, -3.0], [0.0, 1.7, 0])
    assert _gehe(a3, "KeyW", 3.0)["pos"][2] > 1


# ---------------------------------------------------------------------------------------------- Zustand des Prüfstands
def _kasten_mit_zustaenden(pfad: Path) -> Path:
    from tests import demo_glb
    demo_glb.extras_zustaende(pfad)
    _beilagen(pfad, zustaende={"zustaende": [
        {"name": "intakt", "kollision": [{"mitte": [2, 1.75, 2], "groesse": [4, 3.5, 4], "drehung_y": 0.0}]},
        {"name": "zerstoert", "kollision": [{"mitte": [2, 0.5, 2], "groesse": [5.5, 1.0, 5.5], "drehung_y": 0.0},
                                            {"mitte": [1.5, 1.25, 1.5], "groesse": [1, 0.5, 1], "drehung_y": 0.0}]}]})
    return Path(pfad)


def test_pruefkoerper_folgen_dem_zustand_im_pruefstand(fenster, ws):
    s, a3, _ = _laden(fenster, _kasten_mit_zustaenden, "Kasten")
    s.b_ego.click()
    assert _js(a3, "JSON.stringify(viewer.egoInfo())")["pruefkoerper"]["zustand"] == "intakt"
    s.pruefstand_starten()
    s.pruefstand.zustand_waehlen("zerstoert")
    assert warte(lambda: (_js(a3, "JSON.stringify(viewer.egoInfo())")["pruefkoerper"] or {}).get("zustand") == "zerstoert", 3)
    assert _js(a3, "JSON.stringify(viewer.egoInfo())")["pruefkoerper"]["boxen"] == 2


def test_neue_dateien_ohne_private_namen():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("core/dienste/pruefkoerper.py", "tests/test_eg2.py"):
        text = (wurzel / rel).read_text(encoding="utf-8").lower()
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail", "20" + "84", "sied" + "ler", "raffi" + "nerie"):
            assert wort not in text, (rel, wort)
