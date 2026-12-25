"""Gebäude-Baukasten (werkzeuge/blender/bausteine_gebaeude.py): Wände mit Öffnungen, Oberflächen, Fenster, Türen,
Tore, Dachformen, Innenraum, LOD1, Patina und die Grundriss-Beilage aus demselben Plan. Reiner Rechenteil, ohne Blender."""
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

F = {"breite": 1.2, "hoehe": 1.4, "bruestung": 1.1}
WOHNHAUS = {   # Wohnhaus 8 × 7 × 5,6 m: Putz mit freigelegtem Ziegel, Läden, Blechdach, Durchgang vorn → hinten
    "breite": 7.4, "tiefe": 6.6, "dicke": 0.36, "freigelegt": 3, "decke": 3.0,
    "sockel": {"hoehe": 0.4, "oberflaeche": "beton", "vor": 0.025},
    "oeffnungen": [
        {"art": "tuer", "wand": "vorn", "abstand": 3.52, "breite": 1.45, "hoehe": 2.25, "fluegel": 2, "offen": 100},
        dict(F, art="fenster", wand="vorn", abstand=1.22, laeden="offen"),
        dict(F, art="fenster", wand="vorn", abstand=5.82, laeden="versetzt"),
        dict(F, art="fenster", wand="rechts", abstand=3.12, laeden="offen", glas="gesprungen"),
        {"art": "tuer", "wand": "hinten", "abstand": 3.52, "breite": 1.45, "hoehe": 2.25, "fluegel": 2, "offen": 75},
        dict(F, art="fenster", wand="links", abstand=3.12, laeden="einer"),
    ],
    "dach": {"form": "sattel", "first": "z", "traufe": 3.95, "hoehe": 5.6, "ueberstand_traufe": 0.16,
             "ueberstand_ortgang": 0.15, "deckung": "blech"},
    "eingang": 0, "abnutzung": "alt", "seed": 3,
}
_CACHE = {}


def gebaut(plan, lod=0):
    k = (json.dumps(plan, sort_keys=True), lod)
    if k not in _CACHE:
        _CACHE[k] = bg.bauen(plan, lod)
    return _CACHE[k]


def glb_json(pfad):
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


def knoten(bau, name):
    return next(k for k, _ in bau.knoten() if k.name == name)


def test_plan_fehler():
    with pytest.raises(ValueError, match="unbekannter Parameter"):
        bg.plan_vollstaendig({"farbe": 1})
    with pytest.raises(ValueError, match="art muss"):
        bg.plan_vollstaendig({"oeffnungen": [{"art": "luke", "wand": 0}]})
    with pytest.raises(ValueError, match="oberflaeche"):
        bg.plan_vollstaendig({"oberflaeche": "marmor"})
    with pytest.raises(ValueError, match="dach.form"):
        bg.plan_vollstaendig({"dach": {"form": "kuppel"}})
    p = bg.plan_vollstaendig({"oeffnungen": [{"art": "fenster", "wand": "rechts"}]})
    assert [w["name"] for w in p["waende"]] == ["vorn", "rechts", "hinten", "links"]
    assert p["oeffnungen"][0]["wand"] == 1 and p["oeffnungen"][0]["sprossen"] == [1, 1]
    assert bg.plan_vollstaendig(p) is not None          # schon vervollständigt: kein Fehler


def test_wohnhaus_masse_budget_knoten():
    b0, b1 = gebaut(WOHNHAUS, 0), gebaut(WOHNHAUS, 1)
    m0, m1 = bg.messen(b0), bg.messen(b1)
    assert m0["dreiecke"] <= 7400 and m1["dreiecke"] <= 1300
    assert m1["dreiecke"] < m0["dreiecke"] / 4
    breite, hoehe, tiefe = m0["masse_m"]
    assert breite == pytest.approx(8.0, rel=0.1) and tiefe == pytest.approx(7.0, rel=0.1)
    assert hoehe == pytest.approx(5.6, abs=0.06) and m0["bbox_min"][1] == pytest.approx(0.0, abs=1e-6)
    namen = [k.name for k, _ in b0.knoten()]
    assert {"Body", "Roof", "Entry", "Tuer_0", "Tuer_0_L", "Tuer_0_R", "Tuer_4_L"} <= set(namen)
    assert [k.name for k, _ in b1.knoten()] == namen          # gleiche Knoten in beiden Stufen
    for name in ("Tuer_0_L", "Tuer_4_R"):                    # gleiche Drehpunkte in beiden Stufen
        assert knoten(b0, name).t == pytest.approx(knoten(b1, name).t)
    # Standard seit NB6: durchsichtige Scheiben (Platz Glass); die Fernstufe schließt Fenster weiter mit GlassDark
    assert {"Plaster", "Brick", "Concrete", "Wood", "Steel", "Glass"} <= set(m0["materialien"])
    assert "GlassDark" in m1["materialien"]
    entry = knoten(b0, "Entry")
    assert entry.t == pytest.approx([0.0, 0.0, -3.3])


def test_tuerblatt_drehpunkt_und_gelenk():
    b = gebaut(WOHNHAUS)
    k = knoten(b, "Tuer_0_L")
    gel = k.extras["knetomati"]["beweglich"]
    assert gel["art"] == "scharnier" and gel["achse"] == [0.0, 1.0, 0.0]
    assert gel["punkt"] == pytest.approx(k.t)
    # Scharnier an der lichten Kante (−0,725) auf der Innenfläche (z = −3,3 + 0,36)
    assert k.t == pytest.approx([-0.725, 0.0, -2.94], abs=1e-6)
    # offen nach innen: das Blatt liegt ganz im Haus (z > Innenfläche − Blattdicke)
    W = [M for kk, M in b.knoten() if kk is k][0]
    P = np.concatenate([d["P"] for d in k.netz.daten().values()]) @ W[:3, :3].T + W[:3, 3]
    assert P[:, 2].min() > -2.94 - 0.08 and P[:, 2].max() > -2.4


def test_grundriss_gruen_und_aus_demselben_plan(tmp_path):
    info = bg.liefern(WOHNHAUS, tmp_path, budget=(7400, 1300))
    assert info["stufen"][0]["im_budget"] and info["stufen"][1]["im_budget"]
    g = json.loads((tmp_path / "beilagen" / "grundriss.json").read_text())
    assert gr.schema_pruefen(g)["ok"] is True
    eg = g["geschosse"][0]
    assert eg["hoehe"] == 3.0 and len(eg["waende"]) == 4 and len(eg["oeffnungen"]) == 6
    tuer = eg["oeffnungen"][0]
    assert tuer["art"] == "tuer" and tuer["knoten"] == "Body/Tuer_0" and tuer["breite"] == 1.45
    assert eg["raeume"][0]["polygon"] == [[-3.34, -2.94], [3.34, -2.94], [3.34, 2.94], [-3.34, 2.94]]
    assert g["dach"] == {"knoten": "Roof", "ausblendbar": False}
    erg = gr.pruefen(tmp_path / "modell.glb", g)
    assert erg["ok"] is True, [p for p in erg["punkte"] if p["ok"] is not True]
    gemessen = [o["gemessen"] for o in erg["geschosse"][0]["oeffnungen"] if o["art"] == "tuer"]
    assert all(x["breite"] >= 1.4 and x["hoehe"] >= 2.2 for x in gemessen)
    # LOD1: Türen bleiben begehbar, Fenster sind dunkle Flächen (Fensterprobe dort absichtlich zu)
    erg1 = gr.pruefen(tmp_path / "modell_lod1.glb", g)
    tueren1 = [o for o in erg1["geschosse"][0]["oeffnungen"] if o["art"] == "tuer"]
    assert all(o["ok"] for o in tueren1)
    assert erg1["geschosse"][0]["raeume"][0]["ok"]


def test_glb_inhalt(tmp_path):
    bg.liefern({"oeffnungen": [{"art": "tuer", "wand": 0, "breite": 1.4, "hoehe": 2.2, "fluegel": 1, "offen": 30},
                               {"art": "rolltor", "wand": 2, "breite": 2.6, "hoehe": 2.35, "offen": 0.5},
                               {"art": "schaufenster", "wand": 1, "breite": 2.0, "hoehe": 1.6,
                                "markise": {"tiefe": 1.0}}],
                "breite": 7.0, "tiefe": 6.0}, tmp_path)
    j = glb_json(tmp_path / "modell.glb")
    namen = [n["name"] for n in j["nodes"]]
    assert {"Body", "Roof", "Entry", "Tuer_0", "Tuer_0_Blatt", "Rolltor_1"} <= set(namen)
    mats = {m["name"]: m for m in j["materials"]}
    assert mats["Fabric"].get("doubleSided") is True
    assert all(m["extras"]["knetomati"]["platz"] == n for n, m in mats.items())
    prim = j["meshes"][0]["primitives"][0]
    assert {"POSITION", "NORMAL", "TEXCOORD_0", "COLOR_0"} <= set(prim["attributes"])
    roll = j["nodes"][namen.index("Rolltor_1")]
    assert roll["extras"]["knetomati"]["beweglich"]["art"] == "schiene"
    blatt = j["nodes"][namen.index("Tuer_0_Blatt")]
    assert "rotation" in blatt and blatt["extras"]["knetomati"]["offen_grad"] == 30


@pytest.mark.parametrize("oberflaeche,material", [("putz", "Plaster"), ("ziegel", "Brick"), ("klinker", "Brick"),
                                                  ("bretter", "Wood"), ("wellblech", "Steel")])
def test_oberflaechen(oberflaeche, material):
    plan = {"oberflaeche": oberflaeche, "sockel": {"hoehe": 0.6, "oberflaeche": "ziegel", "vor": 0.0},
            "oeffnungen": [{"art": "fenster", "wand": 0}, {"art": "durchgang", "wand": 2}], "dach": None,
            "decke": None, "wand_hoehe": 3.0, "abnutzung": "neu"}
    b = gebaut(plan)
    d = knoten(b, "Body").netz.daten()
    assert material in d and "Brick" in d                 # Sockel aus Ziegel (Bretter auf Ziegelsockel)
    if oberflaeche == "klinker":                          # Klinker = Brick, dunkel getönt
        assert d["Brick"]["C"].mean() < 0.6
    m = bg.messen(b)
    haut = bg.OBERFLAECHEN[oberflaeche]["haut"]
    assert m["masse_m"][0] == pytest.approx(6.0 + 2 * haut, abs=0.03)


def test_wand_oeffnung_laibung_geschlossen():
    """Strahl durch die Fenstermitte: trifft nur Glas/Sprossen; Strahl knapp neben der Öffnung trifft die Laibung."""
    plan = {"oeffnungen": [{"art": "fenster", "wand": 0, "abstand": 2.85, "sprossen": [0, 0], "glas": "fehlt"}],
            "dach": None, "decke": None, "abnutzung": "neu", "sockel": None}
    b = gebaut(plan)
    tris, mats, _ = bg._dreiecke_welt(b)
    # Wand vorn: Achse z = −2.35, Dicke 0.3, Fenster x 0..1 → Mitte x=0, y=1.6
    o = np.array([[0.0, 1.6, -4.0], [0.48, 1.6, -2.35 - 0.1]])
    d = np.array([[0, 0, 1.0], [1.0, 0, 0]])
    k, t = bg._erster_treffer(o, d, tris)
    assert t[0] > 1.8                                      # frei bis zur Rückwand (keine Fläche in der Öffnung)
    assert t[1] == pytest.approx(0.02, abs=1e-3)           # seitliche Laibung bei x = 0.5


@pytest.mark.parametrize("dach", [{"form": "sattel", "first": "x", "deckung": "wellblech"},
                                  {"form": "pult", "schief": 4.0, "deckung": "pappe", "hoch": "-x", "first": "z"},
                                  {"form": "flach", "deckung": "pappe", "rinne": False},
                                  {"form": "sattel", "deckung": "ziegel"}])
def test_dachformen_unterseite_geschlossen(dach):
    plan = {"dach": dict(dach, traufe=3.0), "decke": 2.7, "abnutzung": "gebraucht",
            "oeffnungen": [{"art": "tuer", "wand": 0, "offen": 90}]}
    b = gebaut(plan)
    roof = knoten(b, "Roof")
    assert roof.netz.dreiecke() > 20
    tris, mats, kn = bg._dreiecke_welt(b)
    # von unten in den Überstand: erste Fläche gehört zum Dach und zeigt nach unten (Untersicht)
    pts = np.array([[3.1, 0.5, 0.0], [-3.1, 0.5, 0.0], [0.0, 0.5, 2.6], [0.0, 0.5, -2.6]])
    k, t = bg._erster_treffer(pts, np.tile([0, 1.0, 0], (4, 1)), tris)
    getroffen = k >= 0
    assert getroffen.sum() >= 2
    assert set(kn[k[getroffen]]) == {"Roof"}
    n = np.cross(tris[k[getroffen], 1] - tris[k[getroffen], 0], tris[k[getroffen], 2] - tris[k[getroffen], 0])
    assert (n[:, 1] < 0).all()
    # Wände reichen bis unter die Dachfläche: kein Spalt an der Traufe (Strahl waagerecht unter dem Dach)
    erg = bg.rueckseiten_probe(b, [(0, 1.7, -7), (6, 3.0, 5), (0, 1.6, 0.0)], 1200)
    assert erg["rueckseiten"] == 0, erg["stellen"][:5]


def test_rueckseiten_wohnhaus():
    b = gebaut(WOHNHAUS)
    erg = bg.rueckseiten_probe(b, [(0, 1.7, -8), (-8, 1.7, 0), (6, 1.0, 6), (0.5, 1.7, -1.5), (-2.5, 1.7, 2.5),
                                   (4.6, 1.8, 0.4)], 1500)
    assert erg["treffer"] > 3000
    assert erg["rueckseiten"] == 0, erg["stellen"][:5]


def test_ego_hinweis_und_innenwand():
    plan = {"breite": 8.0, "tiefe": 6.0, "dach": {"form": "flach", "traufe": 3.0}, "decke": 2.6,
            "waende": [{"von": [-3.85, -2.85], "nach": [3.85, -2.85]}, {"von": [3.85, -2.85], "nach": [3.85, 2.85]},
                       {"von": [3.85, 2.85], "nach": [-3.85, 2.85]}, {"von": [-3.85, 2.85], "nach": [-3.85, -2.85]},
                       {"von": [0.0, -2.85], "nach": [0.0, 2.85], "innenwand": True, "dicke": 0.12, "name": "mitte"}],
            "oeffnungen": [{"art": "tuer", "wand": 0, "abstand": 2.0, "breite": 0.9, "hoehe": 2.0, "fluegel": 1},
                           {"art": "durchgang", "wand": "mitte", "abstand": 2.85, "breite": 1.4, "hoehe": 2.2}],
            "raeume": [{"name": "Links", "polygon": [[-3.7, -2.7], [-0.06, -2.7], [-0.06, 2.7], [-3.7, 2.7]]},
                       {"name": "Rechts", "polygon": [[0.06, -2.7], [3.7, -2.7], [3.7, 2.7], [0.06, 2.7]]}]}
    b = gebaut(plan)
    assert any("unter 1.4 × 2.2" in h for h in b.hinweise)
    g = bg.grundriss(plan, b.info["knoten_pfade"])
    assert gr.schema_pruefen(g)["ok"] in (True, None)
    assert [r["name"] for r in g["geschosse"][0]["raeume"]] == ["Links", "Rechts"]
    assert g["geschosse"][0]["oeffnungen"][1]["art"] == "durchgang"


def test_patina_mit_grund():
    """Schmutz unten, Laufspur unter der Fensterbank, sauberer oben; Stufe neu heller als alt."""
    plan = {"oeffnungen": [{"art": "fenster", "wand": 0, "abstand": 2.85, "bruestung": 1.4}], "dach": None,
            "decke": None, "wand_hoehe": 3.2, "sockel": None, "freigelegt": None}
    werte = {}
    for stufe in ("neu", "alt"):
        b = bg.bauen(dict(plan, abnutzung=stufe))
        d = knoten(b, "Body").netz.daten()["Plaster"]
        P, C, N = d["P"], d["C"].mean(1), d["N"]
        vorn = (N[:, 2] < -0.9) & (P[:, 2] < -2.49)                       # Außenfläche der Vorderwand
        unten = vorn & (P[:, 1] < 0.2)
        oben = vorn & (P[:, 1] > 2.6)
        # Schmutznasen an den Enden der Fensterbank (x = ±0,5) gegenüber freier Wand daneben
        unter_bank = vorn & (P[:, 1] > 0.7) & (P[:, 1] < 1.3) & (np.abs(np.abs(P[:, 0]) - 0.5) < 0.05)
        neben = vorn & (P[:, 1] > 0.7) & (P[:, 1] < 1.3) & (np.abs(P[:, 0]) > 1.4) & (np.abs(P[:, 0]) < 2.6)
        werte[stufe] = C[vorn].mean()
        assert C[unten].mean() < C[oben].mean()
        if stufe == "alt":
            assert len(b.tropfkanten) >= 1
            assert C[unter_bank].mean() < C[neben].mean()
    assert werte["neu"] > werte["alt"]


def test_freigelegt_ziegel_nur_mit_grund():
    plan = {"freigelegt": "auto", "dach": None, "decke": None, "abnutzung": "alt",
            "oeffnungen": [{"art": "fenster", "wand": 0, "abstand": 2.85, "bruestung": 1.4}]}
    b = gebaut(plan)
    d = knoten(b, "Body").netz.daten()
    assert "Brick" in d
    P = d["Brick"]["P"]
    assert P[:, 1].min() >= 0.35 - 1e-6                    # über dem Sockel (Spritzwasserzone)
    # Ziegel liegen als Steine vor der Putzfläche (nicht in der Luft): Abstand zur Wandfläche ≤ 1 cm
    t = np.abs(np.abs(P[:, 2]) - 2.5)
    x = np.abs(np.abs(P[:, 0]) - 3.0)
    assert np.minimum(t, x).max() <= 0.0101
