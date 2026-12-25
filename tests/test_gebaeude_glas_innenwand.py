"""Gebäude-Baukasten: durchsichtige Scheiben (Window_<nn>/Glass, BLEND, eine Fläche), Bruchreste (versteckt),
Fensterknoten im Grundriss, Innenwände in Kurzform mit Türöffnung und automatischer Raumteilung, Richtwert-Hinweis
und schlichter Ofen. Reiner Rechenteil, ohne Blender."""
import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import bausteine_gebaeude as bg  # noqa: E402
from core.dienste import grundriss as gr  # noqa: E402

HAUS = {"breite": 7.0, "tiefe": 6.0, "dicke": 0.3, "decke": 2.8, "abnutzung": "alt", "seed": 2,
        "dach": {"form": "sattel", "first": "z", "traufe": 3.3, "deckung": "blech"},
        "oeffnungen": [{"art": "tuer", "wand": "vorn", "abstand": 3.5, "fluegel": 1, "offen": 90},
                       {"art": "fenster", "wand": "vorn", "abstand": 1.4, "breite": 1.2, "hoehe": 1.4},
                       {"art": "fenster", "wand": "hinten", "abstand": 5.6, "breite": 1.2, "hoehe": 1.4},
                       {"art": "fenster", "wand": "rechts", "abstand": 3.0, "glas": "gesprungen"}],
        "glas_bruch": True}


def glb_json(pfad):
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


def knoten_alle(bau, name):
    return [(k, M) for k, M in bau.knoten() if k.name == name]


def test_klare_scheiben_eine_flaeche_je_feld_und_knoten():
    b0, b1 = bg.bauen(HAUS, 0), bg.bauen(HAUS, 1)
    namen0 = [k.name for k, _ in b0.knoten()]
    assert [k.name for k, _ in b1.knoten()] == namen0                 # gleiche Knoten in beiden Stufen
    assert {"Window_01", "Window_02", "Window_03"} <= set(namen0)
    assert namen0.count("Glass") == 3 and namen0.count("Glass_Broken") == 3
    body = next(k for k, _ in b0.knoten() if k.name == "Body")
    assert "Glass" not in body.netz.teile and "GlassDark" not in body.netz.teile   # Scheiben nicht im Body
    for win in [k for k in body.kinder if k.name.startswith("Window_")]:
        assert win.netz is not None and win.netz.dreiecke() > 0                      # Rahmen bleibt im Fensterknoten
        glas = next(c for c in win.kinder if c.name == "Glass")
        assert set(glas.netz.teile) == {"Glass"}
        d = glas.netz.daten()["Glass"]
        if win.extras["knetomati"]["glas"] == "heil":
            # EINE Scheibenebene (keine deckungsgleichen Doppelflächen): alle Punkte auf einer Ebene, Normale nach außen
            n = d["N"][0]
            abst = d["P"] @ n
            assert np.ptp(abst) < 1e-6
            tris = np.sort(d["I"], axis=1)
            assert len(np.unique(tris, axis=0)) == len(tris)
            # Alpha: Feldmitte klar (Faktor × COLOR_0.a in 0,20–0,35), Rand schmutziger
            a = d["A"] * bg.DURCHSICHTIG["Glass"]
            assert 0.20 <= a.min() <= 0.35 and a.max() > 0.45
    m0 = bg.messen(b0)
    assert m0["dreiecke_verborgen"] > 0                                 # Bruchreste zählen nicht zum Grundzustand
    assert "Glass" in m0["materialien"] and "GlassDark" not in m0["materialien"]


def test_glb_glas_blend_doppelseitig_bruch_versteckt(tmp_path):
    info = bg.liefern(HAUS, tmp_path)
    j = glb_json(tmp_path / "modell.glb")
    mats = {m["name"]: m for m in j["materials"]}
    g = mats["Glass"]
    assert g["alphaMode"] == "BLEND" and g["doubleSided"] is True
    fak = g["pbrMetallicRoughness"]["baseColorFactor"]
    assert all(0.0 <= x <= 1.0 for x in fak) and fak[3] == pytest.approx(bg.DURCHSICHTIG["Glass"])
    assert "baseColorTexture" not in g["pbrMetallicRoughness"]          # gemeinsamer Platz, keine eigene Textur
    assert all("alphaMode" not in m for n, m in mats.items() if n != "Glass")   # Rahmen und Rest deckend
    assert "KHR_node_visibility" in j["extensionsUsed"]
    bruch = [n for n in j["nodes"] if n["name"] == "Glass_Broken"]
    assert len(bruch) == 3 and all(n["extensions"]["KHR_node_visibility"]["visible"] is False for n in bruch)
    glas = [n for n in j["nodes"] if n["name"] == "Glass"]
    assert all("extensions" not in n for n in glas)
    assert info["stufen"][0]["dreiecke_verborgen"] > 0


def test_grundriss_fensterknoten_und_pruefung_gruen(tmp_path):
    bg.liefern(HAUS, tmp_path)
    g = json.loads((tmp_path / "beilagen" / "grundriss.json").read_text())
    assert gr.schema_pruefen(g)["ok"] is True
    oe = g["geschosse"][0]["oeffnungen"]
    f = [o for o in oe if o["art"] == "fenster"]
    assert [o["knoten_glas"] for o in f] == ["Body/Window_01/Glass", "Body/Window_02/Glass", "Body/Window_03/Glass"]
    assert all(o["knoten_fenster"] == o["knoten_glas"].rsplit("/", 1)[0] for o in f)
    assert all(o["knoten_bruch"].endswith("/Glass_Broken") for o in f)
    assert all("knoten" not in o for o in f)                          # ``knoten`` bleibt beweglichen Öffnungen
    assert f[0]["bruestung"] == 1.0 and f[0]["breite"] == 1.2 and f[0]["hoehe"] == 1.4
    erg = gr.pruefen(tmp_path / "modell.glb", g)
    assert erg["ok"] is True, [p for p in erg["punkte"] if p["ok"] is not True]
    # Pfade passen zum GLB
    j = glb_json(tmp_path / "modell.glb")
    namen = {n["name"] for n in j["nodes"]}
    assert {"Window_01", "Window_02", "Window_03", "Glass", "Glass_Broken"} <= namen


def test_durch_die_scheibe_sieht_man_ins_haus():
    """Strahl von außen durch die Fenstermitte: trifft zuerst die Scheibe (Glass), dahinter das Innere; durch zwei
    gegenüberliegende Fenster hindurch trifft er außer Glas nichts Festes."""
    b = bg.bauen(dict(HAUS, oeffnungen=[
        {"art": "fenster", "wand": "vorn", "abstand": 3.5, "breite": 1.2, "hoehe": 1.4, "sprossen": [0, 0]},
        {"art": "fenster", "wand": "hinten", "abstand": 3.5, "breite": 1.2, "hoehe": 1.4, "sprossen": [0, 0]},
        {"art": "tuer", "wand": "rechts", "abstand": 3.0}]), 0)
    tris, mats, _ = bg._dreiecke_welt(b)
    o = np.array([[0.0, 1.7, -6.0]])
    k, t = bg._erster_treffer(o, np.array([[0, 0, 1.0]]), tris)
    assert mats[k[0]] == "Glass"
    fest = mats != "Glass"
    k2, t2 = bg._erster_treffer(o, np.array([[0, 0, 1.0]]), tris[fest])
    assert k2[0] == -1                                                 # nur Glas zwischen außen vorn und außen hinten


def test_rueckseiten_mit_scheiben_null():
    b = bg.bauen(HAUS, 0)
    erg = bg.rueckseiten_probe(b, [(0, 1.7, -7), (0.5, 1.7, 0.5), (6, 1.7, 0)], 1500)
    assert erg["rueckseiten"] == 0, erg["stellen"][:5]


def test_scheiben_dunkel_wie_frueher():
    b = bg.bauen(dict(HAUS, scheiben="dunkel"), 0)
    namen = [k.name for k, _ in b.knoten()]
    assert not any(n.startswith("Window_") or n.startswith("Glass") for n in namen)
    body = next(k for k, _ in b.knoten() if k.name == "Body")
    assert "GlassDark" in body.netz.teile and not b.durchsichtig
    g = bg.grundriss(dict(HAUS, scheiben="dunkel"))
    assert all("knoten_glas" not in o for o in g["geschosse"][0]["oeffnungen"])
    with pytest.raises(ValueError, match="scheiben"):
        bg.plan_vollstaendig({"scheiben": "milchig"})


LADEN = {"breite": 10.0, "tiefe": 7.0, "dicke": 0.3, "decke": 2.8, "abnutzung": "neu",
         "dach": {"form": "flach", "traufe": 3.2},
         "innenwaende": [{"x": 1.0, "dicke": 0.12, "name": "Lager"}],
         "oeffnungen": [{"art": "tuer", "wand": "vorn", "abstand": 3.0, "fluegel": 1},
                        {"art": "tuer", "wand": "Lager", "abstand": 3.5, "fluegel": 1, "offen": 80},
                        {"art": "fenster", "wand": "vorn", "abstand": 7.5}]}


def test_innenwand_kurzform_mit_tuer_und_raeumen(tmp_path):
    p = bg.plan_vollstaendig(LADEN)
    iw = p["waende"][4]
    assert iw["innenwand"] and iw["name"] == "Lager" and iw["von"] == [1.0, -3.35] and iw["nach"] == [1.0, 3.35]
    bg.liefern(LADEN, tmp_path)
    g = json.loads((tmp_path / "beilagen" / "grundriss.json").read_text())
    eg = g["geschosse"][0]
    assert len(eg["waende"]) == 5 and eg["waende"][4]["dicke"] == 0.12
    tuer = eg["oeffnungen"][1]
    assert tuer["art"] == "tuer" and tuer["wand"] == 4 and tuer["mitte"] == [1.0, 0.15] and tuer["knoten"] == "Body/Tuer_1"
    namen = [r["name"] for r in eg["raeume"]]
    assert namen == ["Raum_1", "Raum_2"]
    xs = [sorted({q[0] for q in r["polygon"]}) for r in eg["raeume"]]
    assert xs[0][-1] == pytest.approx(0.94) and xs[1][0] == pytest.approx(1.06)   # an den Wandflächen geteilt
    erg = gr.pruefen(tmp_path / "modell.glb", g)
    assert erg["ok"] is True, [q for q in erg["punkte"] if q["ok"] is not True]


def test_innenwand_fehler_und_richtwert_hinweis():
    with pytest.raises(ValueError, match="genau eines"):
        bg.plan_vollstaendig({"innenwaende": [{"x": 0.0, "z": 0.0}]})
    with pytest.raises(ValueError, match="schneidet"):
        bg.plan_vollstaendig({"innenwaende": [{"x": 9.0}]})
    with pytest.raises(ValueError, match="gibt es nicht"):
        bg.plan_vollstaendig({"oeffnungen": [{"art": "tuer", "wand": "Lager"}]})
    gross = {"breite": 10.0, "tiefe": 7.5, "dach": {"form": "flach", "traufe": 3.2}, "abnutzung": "neu",
             "oeffnungen": [{"art": "tuer", "wand": 0}]}
    assert any("ohne Innenwand" in h for h in bg.bauen(gross).hinweise)
    assert not any("ohne Innenwand" in h for h in bg.bauen(dict(gross, innenwaende=[{"z": 0.0}])).hinweise)
    assert not any("ohne Innenwand" in h for h in bg.bauen(HAUS).hinweise)       # 42 m²: ein Raum genügt


def test_ofen_an_der_wand_rohr_in_der_wand():
    plan = dict(HAUS, einrichtung=[{"art": "ofen", "wand": "hinten", "abstand": 2.0}])
    b0, b1 = bg.bauen(plan, 0), bg.bauen(plan, 1)
    d0 = bg.messen(b0)["dreiecke_je_knoten"]["Body"] - bg.messen(bg.bauen(HAUS, 0))["dreiecke_je_knoten"]["Body"]
    assert 60 <= d0 <= 250
    assert bg.messen(b1)["dreiecke"] == bg.messen(bg.bauen(HAUS, 1))["dreiecke"]   # nur LOD0
    body = next(k for k, _ in b0.knoten() if k.name == "Body")
    P = np.concatenate([d["P"] for m, d in body.netz.daten().items() if m in ("SteelDark",)])
    # Wand hinten: Achse z = 2,85, Innenfläche 2,7, Außenfläche 3,0; Ofen bei x = 3,35 − 2,0 = 1,35
    nah = np.abs(P[:, 0] - 1.35) < 0.45
    assert P[nah, 2].max() < 3.0 - 0.02                               # Rohr endet in der Wand, nicht außen
    assert P[nah, 2].max() > 2.7                                       # … und steckt in ihr
    assert P[nah, 1].min() == pytest.approx(0.0, abs=1e-6)             # steht auf dem Boden
    with pytest.raises(ValueError, match="einrichtung"):
        bg.plan_vollstaendig({"einrichtung": [{"art": "sofa", "wand": 0}]})
