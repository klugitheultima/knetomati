"""EG3: Höhe im Ego-Modus – Treppen aus grundriss.json als begehbare Rampen, Leitern zum Hinaufklettern, steile
sichtbare Stufen ohne Beilage, Sprung mit der Leertaste, Türen mit F, Hinweise. Nur neutrale Demodaten."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_eg1 import _bau, _gehe, _setze, _status
from tests.test_eg2 import _beilagen
from tests.test_gui import fenster, warte, ws  # noqa: F401
from tests.test_ui13 import _js, _laden

TREPPE = {"id": "Treppe_A", "art": "treppe", "marker": {"bottom": "Treppe_A_Bottom", "top": "Treppe_A_Top"},
          "stops": [{"pos": [-4.0, -4.0], "height_m": 0.0}, {"pos": [-4.0, 0.0], "height_m": 2.5}]}
LEITER = {"id": "Leiter_B", "art": "leiter", "leiter_xz": [0.0, -0.1],
          "stops": [{"pos": [0.0, -0.5], "height_m": 0.0}, {"pos": [0.0, 0.5], "height_m": 3.0}]}


def _anlage(pfad: Path, marker_versetzt: float = 0.0) -> Path:
    """Boden; Block A (x −5 … −3, z 0 … 2, 2,5 m hoch) ohne sichtbare Treppe, Block B (x −1 … 1, z 0 … 2, 3 m) für die
    Leiter, sichtbare steile Stufen (Steigung 0,2 m, Auftritt 0,25 m) bei x 3 … 5 auf ein Podest in 2 m Höhe.
    Marker-Knoten der Treppe (optional seitlich versetzt), ein Tor mit Scharnier (extras) in einer Mauer bei z = 6."""
    b = _bau()
    meshes, nodes = [], []

    def k(name, lo, hi, **extra):
        meshes.append(b.kasten(lo, hi, 0))
        nodes.append({"name": name, "mesh": len(meshes) - 1, **extra})

    k("Boden", (-8, -0.1, -8), (8, 0, 9))
    k("BlockA", (-5, 0, 0), (-3, 2.5, 2))
    k("BlockB", (-1, 0, 0), (1, 3, 2))
    for i in range(10):
        k(f"Stufe{i}", (3, 0, i * 0.25), (5, (i + 1) * 0.2, 2.5))
    k("Podest", (3, 0, 2.5), (5, 2.0, 4))
    k("MauerL", (-8, 0, 6), (-1, 2.5, 6.2))
    k("MauerR", (1, 0, 6), (8, 2.5, 6.2))
    scharnier = {"knetomati": {"teil": "tuerblatt", "beweglich": {"art": "scharnier", "achse": [0, 1, 0],
                                                                 "punkt": [-1.0, 0.0, 6.1], "grenzen": [-0.0, 100.0]}}}
    meshes.append(b.kasten((0, 0.01, -0.03), (2, 2.2, 0.03), 0))
    nodes.append({"name": "Tor_Blatt", "mesh": len(meshes) - 1, "translation": [-1.0, 0.0, 6.1], "extras": scharnier})
    nodes.append({"name": "Treppe_A_Bottom", "translation": [-4.0 + marker_versetzt, 0.0, -4.0]})
    nodes.append({"name": "Treppe_A_Top", "translation": [-4.0 + marker_versetzt, 2.5, 0.0]})
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes})
    _beilagen(pfad, grundriss={"format": 1, "ladders": [TREPPE, LEITER]})
    return Path(pfad)


def _bis_ende(a3, taste, max_sek=12.0):
    """Taste halten, bis die Leiter verlassen ist (Kletterzustand endet)."""
    e = None
    for _ in range(int(max_sek / 0.1)):
        e = _gehe(a3, taste, 0.1)
        if not e["klettert"]:
            break
    return e


# ---------------------------------------------------------------------------------------------- Lesen (ohne Qt)
def test_aufstiege_und_schwellen_aus_dem_grundriss(tmp_path):
    from core.dienste import pruefkoerper as pk
    from tests.test_grundriss import plan
    g = {"format": 1, "ladders": [
        TREPPE,
        {**LEITER, "stops": LEITER["stops"] + [{"pos": [0.0, 0.5], "height_m": 1.5}]},       # Zwischenhalt, unsortiert
        {"id": "Ohne_Art", "stops": [{"pos": [2.0, 0.0], "height_m": 0.0}, {"pos": [2.0, 1.0], "height_m": 4.0}]},
        {"id": "Kaputt", "art": "treppe", "stops": [{"pos": [0, 0], "height_m": 0}]},              # ein Stop: nichts
        {"id": "Lang", "art": "treppe", "breite": 1.2, "stops": [{"pos": [0, 0], "height_m": 0},
                                                                  {"pos": [3, 0], "height_m": 2},
                                                                  {"pos": [3, 3], "height_m": 4}]}]}
    treppen, leitern = pk.aufstiege(g)
    assert [t["id"] for t in treppen] == ["Treppe_A", "Lang_0", "Lang_1"]
    t = treppen[0]
    assert t["von"] == [-4.0, 0.0, -4.0] and t["nach"] == [-4.0, 2.5, 0.0] and t["breite"] == pk.TREPPE_BREITE
    assert t["marker"] == {"unten": "Treppe_A_Bottom", "oben": "Treppe_A_Top"}
    assert treppen[1]["breite"] == 1.2 and treppen[2]["von"] == [3.0, 2.0, 0.0] and treppen[2]["nach"] == [3.0, 4.0, 3.0]
    lb = leitern[0]
    assert lb["achse"] == [0.0, -0.1] and [h[1] for h in lb["halte"]] == [0.0, 1.5, 3.0]
    assert lb["unten"] == [0.0, 0.0, -0.5] and lb["oben"] == [0.0, 3.0, 0.5]
    oa = leitern[1]                                                        # ohne leiter_xz: 0,45 m vor dem Fuß
    assert oa["id"] == "Ohne_Art" and oa["achse"] == pytest.approx([2.0, pk.LEITER_ABSTAND])
    # Treppen/Leitern gibt es auch ohne Prüfkörper-Quelle (dann Kollision an der sichtbaren Form)
    _beilagen(tmp_path / "modell.glb", grundriss=g)
    d = pk.lesen(tmp_path)
    assert d["quelle"] is None and len(d["treppen"]) == 3 and len(d["leitern"]) == 2
    # Türschwelle: Streifen in Türbreite quer durch die Wand (Dicke + 2 × Überstand), Fenster ohne
    _beilagen(tmp_path / "modell.glb", grundriss=plan())
    d = pk.lesen(tmp_path)
    assert d["quelle"] == "grundriss" and len(d["schwellen"]) == 1 and d["schwellen"][0]["schwelle"]
    xs = [p[0] for p in d["schwellen"][0]["polygon"]]
    zs = [p[1] for p in d["schwellen"][0]["polygon"]]
    assert max(xs) - min(xs) == pytest.approx(1.4) and max(zs) - min(zs) == pytest.approx(0.3 + 2 * pk.SCHWELLE_UEBERSTAND)


# ---------------------------------------------------------------------------------------------- Ego-Modus
def test_treppe_als_rampe_folgt_der_hoehe_ueber_die_stufengrenze(fenster, ws):
    s, a3, _ = _laden(fenster, _anlage, "Anlage")
    s.b_ego.click()
    e = _js(a3, "JSON.stringify(viewer.egoInfo())")
    assert e["quelle"] == "sichtbar" and e["aufstieg"] == {"treppen": 1, "leitern": 1}
    a = _js(a3, "JSON.stringify(viewer.egoAufstiege())")
    assert a["treppen"][0]["von"] == pytest.approx([-4, 0, -4]) and a["treppen"][0]["nach"] == pytest.approx([-4, 2.5, 0])
    _setze(a3, [-4.0, 1.7, -5.0], [-4.0, 1.7, 5.0])
    hoehen = []
    for _ in range(16):
        e = _gehe(a3, "KeyW", 0.25)
        hoehen.append(e["fuss"])
    # stetig hinauf (kein Sprung größer als eine Stufe), oben auf Block A
    assert all(b - a <= 0.35 for a, b in zip([0.0] + hoehen, hoehen))
    assert hoehen[-1] == pytest.approx(2.5, abs=0.01) and e["pos"][2] > 0.3 and e["amBoden"]
    # rückwärts wieder hinunter: man bleibt auf der Rampe (fällt nicht)
    for _ in range(10):
        e = _gehe(a3, "KeyS", 0.25)
        assert e["amBoden"]
    assert 0.0 < e["fuss"] < 2.0
    # K zeigt Rampe und Leiter als Linien
    _js(a3, "viewer.egoKollision(true); 1")
    s.b_kollision.setChecked(True)
    assert warte(lambda: _js(a3, "JSON.stringify(viewer.egoAnzeigeInfo())")["boeden"] >= 2, 3)
    s.b_kollision.setChecked(False)


def test_marker_im_glb_haben_vorrang(fenster, ws):
    s, a3, _ = _laden(fenster, lambda p: _anlage(p, marker_versetzt=0.5), "Anlage")
    s.b_ego.click()
    a = _js(a3, "JSON.stringify(viewer.egoAufstiege())")
    assert a["treppen"][0]["von"] == pytest.approx([-3.5, 0, -4]) and a["treppen"][0]["nach"] == pytest.approx([-3.5, 2.5, 0])


def test_leiter_hinauf_aussteigen_und_wieder_hinunter(fenster, ws):
    s, a3, _ = _laden(fenster, _anlage, "Anlage")
    s.b_ego.click()
    # vor der Leiter, aber weggedreht: W läuft nur (klettert nicht)
    _setze(a3, [0.0, 1.7, -0.8], [0.0, 1.7, -5.0])
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(0.05))")
    assert e["leiterNah"] == "hoch" and "W/E hinaufklettern" in _status(a3)["t"]
    e = _gehe(a3, "KeyW", 0.2)
    assert e["klettert"] is None
    # zur Leiter gedreht: W klettert, oben Ausstieg am obersten Stop
    _setze(a3, [0.0, 1.7, -0.8], [0.0, 1.7, 5.0])
    e = _gehe(a3, "KeyW", 0.5)
    assert e["klettert"] == "Leiter_B" and e["fuss"] > 0.3
    assert "Auf der Leiter" in _status(a3)["t"]
    e = _bis_ende(a3, "KeyW")
    assert e["klettert"] is None and e["fuss"] == pytest.approx(3.0, abs=0.01)
    # Ausstieg am obersten Stop (im selben Schritt geht es mit W noch ein Stück weiter)
    assert e["pos"][0] == pytest.approx(0.0, abs=0.01) and e["pos"][2] == pytest.approx(0.5, abs=0.1) and e["amBoden"]
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(0.5))")
    assert e["fuss"] == pytest.approx(3.0, abs=0.01) and e["leiterNah"] == "runter"
    # Q: hinunter bis zum Fuß
    e = _gehe(a3, "KeyQ", 0.3)
    assert e["klettert"] == "Leiter_B"
    e = _bis_ende(a3, "KeyQ")
    assert e["klettert"] is None and e["fuss"] == pytest.approx(0.0, abs=0.01) and e["pos"][2] == pytest.approx(-0.5, abs=0.01)
    # unterwegs mit A absteigen: weit weg vom Halt = loslassen und fallen
    _setze(a3, [0.0, 1.7, -0.8], [0.0, 1.7, 5.0])
    e = _gehe(a3, "KeyE", 1.5)
    assert e["klettert"] == "Leiter_B"
    e = _gehe(a3, "KeyA", 0.05)
    assert e["klettert"] is None
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(1.5))")
    assert e["fuss"] == pytest.approx(0.0, abs=0.01)


def test_steile_sichtbare_stufen_ohne_beilage(fenster, ws):
    """Stufen 0,2 m hoch, Auftritt 0,25 m (kürzer als der Spielerradius): man steigt hinauf aufs Podest."""
    s, a3, _ = _laden(fenster, _anlage, "Anlage")
    s.b_ego.click()
    _setze(a3, [4.0, 1.7, -1.0], [4.0, 1.7, 5.0])
    e = _gehe(a3, "KeyW", 3.0)
    assert e["fuss"] == pytest.approx(2.0, abs=0.01) and e["pos"][2] > 2.5


def test_sprung_und_kein_doppelsprung(fenster, ws):
    s, a3, _ = _laden(fenster, _anlage, "Anlage")
    s.b_ego.click()
    _setze(a3, [6.0, 1.7, -6.0], [6.0, 1.7, 0.0])
    hoch = _js(a3, "(() => { viewer.egoTaste('Space', true); let m = 0; for (let i = 0; i < 12; i++) "
                   "m = Math.max(m, viewer.egoSchritt(0.05).fuss); viewer.egoTaste('Space', false); return m; })()")
    assert hoch == pytest.approx(0.5, abs=0.03)
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(1.0))")
    assert e["fuss"] == pytest.approx(0.0, abs=1e-3) and e["amBoden"]
    # Taste per Ereignis (Leertaste): springt einmal, im Flug kein zweiter Absprung
    _js(a3, "window.dispatchEvent(new KeyboardEvent('keydown', {code: 'Space', key: ' '})); 1")
    m = _js(a3, "(() => { let m = 0; for (let i = 0; i < 30; i++) m = Math.max(m, viewer.egoSchritt(0.05).fuss); return m; })()")
    _js(a3, "window.dispatchEvent(new KeyboardEvent('keyup', {code: 'Space', key: ' '})); 1")
    assert m < 0.55
    # im freien Flug kein Sprung
    assert _js(a3, "JSON.stringify(viewer.egoSchritt(1.0))")["fuss"] == pytest.approx(0.0, abs=1e-3)
    _js(a3, "viewer.egoKollision(false); 1")
    e = _gehe(a3, "Space", 0.5)
    assert e["fuss"] == pytest.approx(0.0, abs=1e-3)


def test_tuer_mit_f_oeffnen_und_beim_verlassen_zu(fenster, ws):
    s, a3, _ = _laden(fenster, _anlage, "Anlage")
    s.b_ego.click()
    _setze(a3, [0.0, 1.7, 4.8], [0.0, 1.7, 9.0])
    e = _gehe(a3, "KeyW", 1.5)
    assert e["pos"][2] == pytest.approx(5.77, abs=0.03)                 # am geschlossenen Tor (z 6,07 − Radius)
    assert e["tuerNah"] == "auf" and "F: Tür öffnen" in _status(a3)["t"]
    _js(a3, "window.dispatchEvent(new KeyboardEvent('keydown', {code: 'KeyF', key: 'f'})); "
            "window.dispatchEvent(new KeyboardEvent('keyup', {code: 'KeyF', key: 'f'})); 1")
    e = _js(a3, "JSON.stringify(viewer.egoInfo())")
    assert e["tuerenOffen"] == ["Tor_Blatt"]
    e = _gehe(a3, "KeyW", 2.0)
    assert e["pos"][2] > 7.0                                               # durch das offene Tor
    s.b_ego.click()                                                        # verlassen: Tor wieder zu
    warte(sek=0.2)
    assert _js(a3, "JSON.stringify(viewer.egoInfo())")["tuerenOffen"] == []


def _mit_wand(boden_y: float):
    """Anlage mit Prüfkörpern aus grundriss.json: eine Wand quer über die Treppe (z = −1, die Lauflinie kreuzt sie in
    1,9 m Höhe) auf Höhe boden_y, 2,5 m hoch, dazu das Dach von Block A als Bühne."""
    def bau(p):
        _anlage(p)
        g = {"format": 1, "ladders": [TREPPE],
             "buehne": [{"id": "DachA", "boden_y": 2.5, "polygon": [[-5, 0], [-3, 0], [-3, 2], [-5, 2]]}],
             "geschosse": [{"name": "G", "boden_y": boden_y, "hoehe": 2.5, "oeffnungen": [],
                            "waende": [{"von": [-5, -1], "nach": [-3, -1], "dicke": 0.2}]}]}
        _beilagen(p, grundriss=g)
    return bau


def test_treppe_fuehrt_ueber_eine_niedrige_box(fenster, ws):
    """Die Wand unter dem Treppenaustritt (bis 2,5 m) gilt auf der Treppe nicht – mit Hinweis im Bild."""
    s, a3, _ = _laden(fenster, _mit_wand(0.0), "Anlage")
    s.b_ego.click()
    assert _js(a3, "JSON.stringify(viewer.egoInfo())")["quelle"] == "grundriss"
    _setze(a3, [-4.0, 1.7, -5.0], [-4.0, 1.7, 5.0])
    e = _gehe(a3, "KeyW", 4.0)
    assert e["pruefkoerper"]["treppeDurchBox"] == [{"treppe": "Treppe_A", "boxen": 1}]
    assert "Treppe führt über Prüfkörper" in _status(a3)["t"]
    assert e["fuss"] == pytest.approx(2.5, abs=0.01) and e["pos"][2] > 0.3


def test_treppe_endet_an_einer_hohen_wand(fenster, ws):
    """Dieselbe Wand als Obergeschoss (2,5 … 5 m) ohne Tür: dort endet die Treppe wirklich."""
    s, a3, _ = _laden(fenster, _mit_wand(2.5), "Anlage")
    s.b_ego.click()
    _setze(a3, [-4.0, 1.7, -5.0], [-4.0, 1.7, 5.0])
    e = _gehe(a3, "KeyW", 4.0)
    assert e["pruefkoerper"]["treppeDurchBox"] == [] and e["pos"][2] < -1.2


def test_hinweise_springen_fliegen_klettern(fenster, ws):
    s, a3, _ = _laden(fenster, _anlage, "Anlage")
    s.b_ego.click()
    t = s.ego_text.text()
    for wort in ("<b>Leertaste</b> springen", "<b>C</b> = Fliegen (<b>E</b>/<b>Q</b> hoch/runter)",
                 "<b>W</b>/<b>E</b> an Leitern klettern", "<b>F</b> Tür auf/zu"):
        assert wort in t
    assert "C = Fliegen (E/Q hoch/runter)" in s.HILFE_EGO and "Leertaste = springen" in s.HILFE_EGO
    st = _status(a3)["t"]
    assert "C: freies Fliegen (E/Q hoch/runter)" in st and "Leertaste: springen" in st


def test_neue_dateien_ohne_private_namen():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("app/ansicht3d/web/ego.js", "core/dienste/pruefkoerper.py", "tests/test_eg3.py"):
        text = (wurzel / rel).read_text(encoding="utf-8")
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail", "20" + "84", "sied" + "ler", "raffi" + "nerie",
                     "stell" + "werk", "lad" + "der_0", "oi" + "l_"):
            assert wort not in text.lower(), (rel, wort)
