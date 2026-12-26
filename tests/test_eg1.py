"""EG1: Begehen mit Kollision – Zylinder-Spieler (0,3 × 1,8 m), Gleiten, Schwerkraft, Stufen bis 0,35 m; an den
Kollisionskörpern des Modells (Godot-Suffixe) bzw. ohne sie an der sichtbaren Form; C = freies Fliegen, K = Kollisions-
körper zeigen; Lücken-Zähler. Dazu Glas (Boden-Strahl und Klicks gehen hindurch, in „ohne Farbe“ durchsichtig) und der
Zustand „Fensterbruch“ (extras.knetomati.ersetzt). Offscreen, nur neutrale Demodaten."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.test_gui import fenster, warte, ws  # noqa: F401
from tests.test_ui13 import _js, _laden

KHR_AUS = {"extensions": {"KHR_node_visibility": {"visible": False}}}


def _bau():
    from tests.test_grundriss import _Haus
    return _Haus()


def _hof(pfad: Path) -> Path:
    """Drei Gassen (x = −3, 0, +3) mit Blick nach +Z: Wand A mit Kollisionskörper, mitten ein unsichtbarer
    Kollisionskörper ohne sichtbare Form, Wand B ohne Kollisionskörper (Lücke). Ein ausgeblendeter Zustand trägt eine
    Sperre in Gasse A (darf nicht bremsen). Stufe 0,3 m bei z = −2 in Gasse A, Boden als Kollisionskörper."""
    b = _bau()
    meshes, nodes, wurzel = [], [], []

    def k(name, lo, hi, material=0, wurzel_=True, **extra):
        meshes.append(b.kasten(lo, hi, material))
        nodes.append({"name": name, "mesh": len(meshes) - 1, **extra})
        if wurzel_:
            wurzel.append(len(nodes) - 1)
        return len(nodes) - 1

    k("Boden", (-6, -0.1, -6), (6, 0, 6))
    k("Boden_Kollision-colonly", (-6, -0.1, -6), (6, 0, 6))
    k("WandA", (-5, 0, 2), (-1, 3, 2.2))
    k("WandA_Kollision-colonly", (-5.05, 0, 1.95), (-0.95, 3, 2.25))
    k("WandB", (1, 0, 2), (5, 3, 2.2))
    k("Geist-colonly", (-0.8, 0, 0), (0.8, 2, 0.2))
    k("Stufe", (-4, 0, -2), (-2, 0.3, 6))
    k("Stufe_Kollision-colonly", (-4, 0, -2), (-2, 0.3, 6))
    sperre = k("Sperre-colonly", (-4, 0, -1), (-2, 2, -0.8), wurzel_=False)
    nodes.append({"name": "Wrack", "children": [sperre], **KHR_AUS})
    wurzel.append(len(nodes) - 1)
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": wurzel}], "nodes": nodes, "meshes": meshes})
    return Path(pfad)


def _glashaus(pfad: Path) -> Path:
    """Ohne Kollisionskörper: Glaswand (Material „Glass“) vor einer Putzwand, dazu eine 0,2 m hohe Glasplatte am Boden."""
    b = _bau()
    meshes, nodes = [], []
    for name, lo, hi, mat in (("Glaswand", (-2, 0, 2), (2, 2.5, 2.05), 1), ("Putzwand", (-3, 0, 4), (3, 3, 4.2), 0),
                              ("Platte", (-1, 0, -1), (1, 0.2, 1), 1)):
        meshes.append(b.kasten(lo, hi, mat))
        nodes.append({"name": name, "mesh": len(meshes) - 1})
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes})
    return Path(pfad)


def _fensterhaus(pfad: Path) -> Path:
    """Wand mit zwei Fenstern; je Fenster „Glass“ und die ausgeblendete Bruch-Variante „Glass_Broken“ (ersetzt Glass)."""
    b = _bau()
    meshes, nodes = [b.kasten((-3, 0, 0), (3, 3, 0.2))], [{"name": "Body", "mesh": 0, "children": []}]
    for f, x in ((1, -1.5), (2, 1.5)):
        meshes.append(b.kasten((x - 0.5, 1, 0.08), (x + 0.5, 2, 0.12), 1))
        meshes.append(b.kasten((x - 0.5, 1, 0.09), (x + 0.5, 1.4, 0.11), 1))
        g = len(nodes)
        nodes += [{"name": f"Window_0{f}", "children": [g + 1, g + 2]},
                  {"name": "Glass", "mesh": len(meshes) - 2,
                   "extras": {"knetomati": {"teil": "scheibe", "bruch_knoten": "Glass_Broken"}}},
                  {"name": "Glass_Broken", "mesh": len(meshes) - 1,
                   "extras": {"knetomati": {"teil": "scheibe_bruch", "ersetzt": "Glass"}}, **KHR_AUS}]
        nodes[0]["children"].append(g)
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes, "meshes": meshes,
                       "extensionsUsed": ["KHR_node_visibility"]})
    return Path(pfad)


def _gehe(a3, taste, sek, umschalt=False):
    u = "viewer.egoTaste('ShiftLeft', true);" if umschalt else ""
    return _js(a3, f"(() => {{ {u} viewer.egoTaste('{taste}', true); const e = viewer.egoSchritt({sek}); "
                   f"viewer.egoTaste('{taste}', false); viewer.egoTaste('ShiftLeft', false); return JSON.stringify(e); }})()")


def _setze(a3, pos, ziel):
    return _js(a3, f"JSON.stringify(viewer.egoSetzen({json.dumps(pos)}, {json.dumps(ziel)}))")


def _status(a3):
    return _js(a3, "JSON.stringify({t: document.getElementById('ego_status').textContent, "
                   "k: document.getElementById('ego_status').className, "
                   "s: document.getElementById('ego_status').style.display, "
                   "l: document.getElementById('ego_luecke').textContent, "
                   "ls: document.getElementById('ego_luecke').style.display})")


def _taste(a3, code):
    _js(a3, f"window.dispatchEvent(new KeyboardEvent('keydown', {{code: '{code}', key: '{code[-1].lower()}'}})); "
            f"window.dispatchEvent(new KeyboardEvent('keyup', {{code: '{code}', key: '{code[-1].lower()}'}})); 1")


# ---------------------------------------------------------------------------------------------- Rechnung (kollision.js)
def test_kollisionsrechnung_gleiten_stufe_tunnel_und_tempo(fenster, ws):
    """Die reine Rechnung in der Offscreen-WebEngine: Wand stoppt in Radius-Abstand, schräg gleitet man entlang,
    eine 0,3-m-Stufe bremst nicht, eine 5 cm dünne Wand hält auch bei großem Schritt, 200 000 Dreiecke bleiben schnell."""
    from tests.test_gui import glb_wuerfel
    s, a3, _ = _laden(fenster, glb_wuerfel, "Wuerfel")
    assert _js(a3, "JSON.stringify(Object.keys(window.viewerKollision || {}).sort())") == [
        "bewegen", "bodenHoehe", "eindringen", "netzBauen", "streckeTrifft"]
    erg = _js(a3, """(() => {
      const k = window.viewerKollision;
      const box = (x0, y0, z0, x1, y1, z1) => {
        const v = [[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]];
        const i = [0,2,1,0,3,2,4,5,6,4,6,7,0,1,5,0,5,4,3,7,6,3,6,2,1,2,6,1,6,5,0,4,7,0,7,3];
        return i.flatMap(n => v[n]); };
      const wand = [k.netzBauen(new Float32Array(box(-5, 0, 0, 5, 3, 0.2)))];
      const duenn = [k.netzBauen(new Float32Array(box(-5, 0, 0, 5, 3, 0.05)))];
      const stufe = [k.netzBauen(new Float32Array(box(-1, 0, 0, 1, 0.3, 1)))];
      const r = {};
      r.frontal = k.bewegen(wand, 0, -2, 0, 3, 0.35, 1.8, 0.3);
      r.gleiten = k.bewegen(wand, 0, -0.5, 2, 1, 0.35, 1.8, 0.3);
      r.stufe = k.bewegen(stufe, 0, -1, 0, 1.5, 0.35, 1.8, 0.3);
      r.boden = [k.bodenHoehe(stufe, 0, 0.5, 0.35), k.bodenHoehe(stufe, 0, -0.5, 0.35), k.bodenHoehe(stufe, 0, 0.5, 0.2)];
      r.tunnel = k.bewegen(duenn, 0, -1, 0, 4, 0.35, 1.8, 0.3);
      r.strecke = [k.streckeTrifft(wand, [0, 1, -1], [0, 1, 1]), k.streckeTrifft(wand, [0, 1, -1], [0, 1, -0.5])];
      // Tempo: 200 000 kleine Dreiecke (ein Stadtviertel aus Kästen), 1000 Schritte
      const viele = [];
      for (let a = 0; a < 100; a++) for (let b = 0; b < 160; b++) viele.push(...box(a * 2, 0, b * 2, a * 2 + 0.5, 3, b * 2 + 0.5));
      const t0 = performance.now();
      const gross = [k.netzBauen(new Float32Array(viele))];
      const t1 = performance.now();
      let x = 1.2, z = 1.2;
      for (let n = 0; n < 1000; n++) { const g = k.bewegen(gross, x, z, 0.03, 0.05, 0.35, 1.8, 0.3); x = g.x; z = g.z; }
      r.tempo = { dreiecke: gross[0].n, bauen_ms: t1 - t0, schritte_ms: performance.now() - t1 };
      return JSON.stringify(r); })()""")
    assert erg["frontal"]["z"] == pytest.approx(-0.3, abs=1e-3) and erg["frontal"]["blockiert"]
    assert erg["gleiten"]["z"] == pytest.approx(-0.3, abs=1e-3) and erg["gleiten"]["x"] == pytest.approx(2.0, abs=1e-3)
    assert erg["stufe"]["z"] == pytest.approx(0.5, abs=1e-3) and not erg["stufe"]["blockiert"]
    assert erg["boden"][0] == pytest.approx(0.3, abs=1e-4) and erg["boden"][1] is None and erg["boden"][2] == 0     # Unterseite des Kastens
    assert erg["tunnel"]["z"] == pytest.approx(-0.3, abs=1e-3)                  # nicht durch die dünne Wand
    assert erg["strecke"] == [True, False]
    t = erg["tempo"]
    assert t["dreiecke"] == 192000
    assert t["bauen_ms"] < 3000 and t["schritte_ms"] < 1500, t                 # je Schritt ≈ 1 ms und weniger


# ---------------------------------------------------------------------------------------------- sichtbare Form
def test_ohne_kollisionskoerper_prallt_man_an_der_sichtbaren_form_ab(fenster, ws):
    """Haus ohne Kollisionskörper: deutlicher Hinweis, Tür zu = Wand, Tür auf (Clip) = durch, Stufe/Boden, C = Fliegen,
    Hinweise in der Leiste (C, K)."""
    from tests.test_grundriss import haus
    s, a3, _ = _laden(fenster, haus, "Haus")
    s.b_ego.click()
    assert s.ego_aktiv() and s.s_ego_kollision.isVisible() and s.s_ego_kollision.isChecked()
    t = s.ego_text.text()
    for wort in ("W A S D", "Esc", "<b>C</b>", "<b>K</b>: Kollisionskörper zeigen", "ins Bild klicken"):
        assert wort in t
    assert "C = Fliegen (E/Q hoch/runter)" in s.info.text() or s.info.isHidden()
    e = _js(a3, "JSON.stringify(viewer.egoInfo())")
    assert e["kollision"] and e["quelle"] == "sichtbar" and e["koerper"] == 0
    assert e["radius"] == pytest.approx(0.3) and e["hoehe"] == pytest.approx(1.8) and e["stufe"] == pytest.approx(0.35)
    st = _status(a3)
    assert st["s"] == "block" and st["k"] == "warnung"
    assert "Keine Kollisionskörper im Modell – geprüft wird an der sichtbaren Form" in st["t"]
    assert "K: Kollisionskörper zeigen" in st["t"] and "C: freies Fliegen" in st["t"]
    # vor die geschlossene Tür (Lichte x −1,7 … −0,3, Blatt bei z −2,52 … −2,48): man prallt am Türblatt ab
    _setze(a3, [-1.0, 1.7, -4.5], [-1.0, 1.7, 0])
    e = _gehe(a3, "KeyW", 2.0)
    assert e["pos"][2] == pytest.approx(-2.82, abs=0.01) and e["fuss"] == pytest.approx(0, abs=1e-3)
    # schräg gegen die Wand neben der Tür: gleitet an ihr entlang (z bleibt, x wandert)
    _setze(a3, [1.5, 1.7, -3.2], [2.5, 1.7, -2.2])
    e = _gehe(a3, "KeyW", 1.0)
    assert e["pos"][2] == pytest.approx(-2.95, abs=0.01) and e["pos"][0] > 2.2
    # Tür auf (Clip-Ende): jetzt geht es hinein, auf den Boden (Oberkante 0)
    _js(a3, "viewer.zustand({clip: 'Tuer_Oeffnen', stelle: 'ende'}, false); 1")
    _setze(a3, [-1.0, 1.7, -4.5], [-1.0, 1.7, 0])
    e = _gehe(a3, "KeyW", 3.0)
    assert e["pos"][2] > 0 and e["fuss"] == pytest.approx(0, abs=1e-3)
    # die Rückwand (Innenseite z = 2,35) hält
    e = _gehe(a3, "KeyW", 3.0, umschalt=True)
    assert e["pos"][2] == pytest.approx(2.05, abs=0.01)
    # C: freies Fliegen – durch die Wand, E hebt an; Hinweis wechselt
    _taste(a3, "KeyC")
    assert warte(lambda: not s.s_ego_kollision.isChecked(), 3)             # Knopf folgt der Taste
    st = _status(a3)
    assert "Freies Fliegen" in st["t"] and st["k"] == "frei" and "C: Kollision an" in st["t"]
    e = _gehe(a3, "KeyW", 1.0)
    assert e["pos"][2] > 2.6 and not e["kollision"]
    e = _gehe(a3, "KeyE", 1.0)
    assert e["fuss"] == pytest.approx(1.5, abs=1e-3)
    # Knopf schaltet zurück: Schwerkraft bringt einen auf den Boden (hinter dem Haus: Grundebene y = 0)
    s.s_ego_kollision.click()
    warte(sek=0.2)
    e = _gehe(a3, "KeyW", 0.05)
    assert e["kollision"] and e["fuss"] < 1.5
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(2))")
    assert e["fuss"] == pytest.approx(0, abs=1e-3)
    s.b_ego_aus.click()
    warte(sek=0.2)
    assert _status(a3)["s"] == "none"


# ---------------------------------------------------------------------------------------------- Kollisionskörper
def test_mit_kollisionskoerpern_zaehlen_nur_sie_und_luecken_werden_gemeldet(fenster, ws):
    s, a3, _ = _laden(fenster, _hof, "Hof")
    s.b_ego.click()
    e = _js(a3, "JSON.stringify(viewer.egoInfo())")
    assert e["quelle"] == "koerper" and e["koerper"] == 5
    st = _status(a3)
    assert st["k"] == "" and "Kollisionskörpern des Modells ab (5)" in st["t"] and st["ls"] == "none"
    # Gasse A: Stufe (0,3 m) hinauf, ausgeblendete Sperre bremst nicht, Kollisionskörper der Wand hält (z = 1,95 − 0,3)
    _setze(a3, [-3.0, 1.7, -4.0], [-3.0, 1.7, 0])
    e = _gehe(a3, "KeyW", 5.0, umschalt=True)
    assert e["fuss"] == pytest.approx(0.3, abs=1e-3)
    assert e["pos"][2] == pytest.approx(1.65, abs=0.01)
    assert e["luecken"]["durch"] == 0 and e["luecken"]["haengen"] == 0
    # Gasse B: sichtbare Wand ohne Kollisionskörper – man läuft hindurch, der Zähler meldet es
    _setze(a3, [3.0, 1.7, -4.0], [3.0, 1.7, 0])
    e = _gehe(a3, "KeyW", 5.0, umschalt=True)
    assert e["pos"][2] > 3 and e["luecken"]["durch"] == 1 and e["luecken"]["haengen"] == 0
    assert e["luecken"]["orte"][0]["art"] == "durch"
    # Mitte: unsichtbarer Kollisionskörper – man bleibt an „nichts“ hängen
    _setze(a3, [0.0, 1.7, -3.0], [0.0, 1.7, 0])
    e = _gehe(a3, "KeyW", 4.0)
    assert e["pos"][2] == pytest.approx(-0.3, abs=0.01) and e["luecken"]["haengen"] == 1
    st = _status(a3)
    assert st["ls"] == "block" and "Lücke in der Kollision?" in st["l"]
    assert "1× durch eine sichtbare Wand" in st["l"] and "1× an Unsichtbarem hängen geblieben" in st["l"]
    # K: Kollisionskörper als Gitter zeigen – auch beim Begehen, das Menü „Kollision zeigen“ folgt
    assert not s.b_kollision.isChecked()
    _taste(a3, "KeyK")
    assert warte(lambda: s.b_kollision.isChecked(), 3)
    sichtbar = _js(a3, "JSON.stringify(viewer.sichtProbe(['WandA_Kollision-colonly', 'Geist-colonly']))")
    assert _js(a3, "JSON.stringify(viewer.egoInfo())")["kollisionZeigen"] is True and sichtbar == [True, True] and "ausblenden" in _status(a3)["t"]
    _taste(a3, "KeyK")
    assert warte(lambda: not s.b_kollision.isChecked(), 3)
    # Esc beendet, der Zähler verschwindet; neues Begehen beginnt wieder bei null
    _taste(a3, "Escape")
    assert warte(lambda: not s.ego_aktiv(), 3) and _status(a3)["ls"] == "none"
    s.b_ego.click()
    assert _js(a3, "JSON.stringify(viewer.egoInfo())")["luecken"]["durch"] == 0


# ---------------------------------------------------------------------------------------------- Glas
def test_glas_ist_wand_aber_kein_boden_und_klicks_gehen_hindurch(fenster, ws):
    s, a3, _ = _laden(fenster, _glashaus, "Glashaus")
    s.b_ego.click()
    # Glasplatte (0,2 m): auf Glas steht man nie – der Fuß bleibt auf der Grundebene
    _setze(a3, [0.0, 1.7, -0.5], [0.0, 1.7, 3])
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(0.5))")
    assert e["fuss"] == pytest.approx(0, abs=1e-3)
    # die Glaswand hält (Fenster sind zu), ohne Kollisionskörper
    e = _gehe(a3, "KeyW", 3.0)
    assert e["pos"][2] == pytest.approx(1.7, abs=0.01)
    # Klick (Fläche wählen) geht durch die Scheibe auf die Putzwand dahinter
    punkte = []
    a3.flaeche_gewaehlt.connect(punkte.append)
    _js(a3, "viewer.waehlen(true); const el = document.querySelector('canvas'), r = el.getBoundingClientRect(); "
            "const o = {clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, button: 0, bubbles: true}; "
            "el.dispatchEvent(new PointerEvent('pointerdown', o)); el.dispatchEvent(new PointerEvent('pointerup', o)); "
            "viewer.waehlen(false); 1")
    assert warte(lambda: punkte, 5)
    assert punkte[0][2] == pytest.approx(4.0, abs=1e-3)


def test_glas_material_in_den_lehm_modi(fenster, ws):
    s, a3, _ = _laden(fenster, _glashaus, "Glashaus")
    for modus in ("ohne_farbe", "draht", "textur"):
        _js(a3, f"viewer.modus('{modus}'); 1")
        m = _js(a3, "JSON.stringify(viewer.materialProbe(['Glaswand', 'Putzwand']))")
        glas, putz = m["Glaswand"], m["Putzwand"]
        if modus == "textur":
            assert glas["name"] == "Glass"
            continue
        assert glas["transparent"] and glas["opacity"] < 1 and not glas["depthWrite"]
        assert not putz["transparent"] and putz["opacity"] == 1
        assert glas["wireframe"] == putz["wireframe"] == (modus == "draht")


# ---------------------------------------------------------------------------------------------- Fensterbruch
def test_fensterbruch_als_zustand(fenster, ws):
    from core.dienste import pruefstand
    s, a3, (_p, _b, _m, _n, vd) = _laden(fenster, _fensterhaus, "Fensterwand")
    d = pruefstand.schaden_lesen(vd / "modell.glb")
    namen = [z["name"] for z in d["zustaende"]]
    assert namen == ["intakt", "fensterbruch"]
    fb = d["zustaende"][1]
    assert fb["text"] == "Fensterbruch" and fb["ok"]
    assert fb["plan"]["zeigen"] == ["Body/Window_01/Glass_Broken", "Body/Window_02/Glass_Broken"]
    assert sorted(fb["plan"]["verbergen"]) == ["Body/Window_01/Glass", "Body/Window_02/Glass"]
    assert d["zustaende"][0]["plan"]["zeigen"] == ["Body/Window_01/Glass", "Body/Window_02/Glass"]
    sicht = ("JSON.stringify(viewer.sichtProbe(['Body/Window_01/Glass', 'Body/Window_01/Glass_Broken', "
             "'Body/Window_02/Glass', 'Body/Window_02/Glass_Broken']))")
    assert _js(a3, sicht) == [True, False, True, False]                         # Ruhe: heil
    s.pruefstand_starten()
    ps = s.pruefstand
    ps.zustand_waehlen("fensterbruch")
    assert warte(lambda: _js(a3, sicht) == [False, True, False, True], 3)
    ps.zustand_waehlen("intakt")
    assert warte(lambda: _js(a3, sicht) == [True, False, True, False], 3)


def test_neue_dateien_ohne_private_namen():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("app/ansicht3d/web/kollision.js", "app/ansicht3d/web/ego.js", "tests/test_eg1.py"):
        text = (wurzel / rel).read_text(encoding="utf-8")
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail", "20" + "84", "sied" + "ler", "raffi" + "nerie"):
            assert wort not in text.lower(), (rel, wort)
