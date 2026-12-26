"""Gebäude-Baukasten, Ergänzung gewachsenes Dach und Klappläden (bausteine_gebaeude_dach.py): Durchhang, Ziegel- und
Holztextur, Sparren, Firstziegel, Schornstein, Rinne mit Haltern, gebrochene Hausecken, Schwellensteine und Läden als
Gelenkknoten. Reiner Rechenteil, ohne Blender."""
import io
import json
import math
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

GRUND = {"name": "Testhaus", "breite": 7.0, "tiefe": 6.0, "dicke": 0.3, "decke": 2.8, "abnutzung": "alt", "seed": 4,
         "oeffnungen": [{"art": "tuer", "wand": "vorn", "abstand": 3.5, "fluegel": 1, "offen": 90, "schwelle": True},
                        {"art": "fenster", "wand": "vorn", "abstand": 1.4, "breite": 1.2, "hoehe": 1.4,
                         "laeden": "halb"},
                        {"art": "fenster", "wand": "rechts", "abstand": 3.0, "laeden": "zu"},
                        {"art": "fenster", "wand": "hinten", "abstand": 5.6, "laeden": "einer"},
                        {"art": "fenster", "wand": "links", "abstand": 3.0, "laeden": "keine"}],
         "glas_bruch": True}
DACH = {"form": "sattel", "first": "z", "traufe": 3.3, "hoehe": 5.0, "deckung": "ziegel",
        "ueberstand_traufe": 0.45, "ueberstand_ortgang": 0.35}
NEU = dict(GRUND, laeden_gelenk=True, kanten_fase=0.035, holz_textur={"groesse": 128},
           dach=dict(DACH, organisch=True, sparren=True, firstziegel=True, lose_ziegel=3, flicken=1,
                     schornstein={"x": -0.8, "z": 1.5}, textur={"groesse": 256}))


def glb_json(pfad):
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


def welt_punkte(bau, name=None, mat=None):
    out = []
    for k, M in bau.knoten():
        if k.netz is None or (name and k.name != name):
            continue
        for m, d in k.netz.daten().items():
            if mat and m != mat:
                continue
            out.append(d["P"] @ M[:3, :3].T + M[:3, 3])
    return np.concatenate(out) if out else np.zeros((0, 3))


@pytest.fixture(scope="module")
def neu0():
    return bg.bauen(NEU, 0)


def test_alter_plan_ohne_neue_teile():
    b = bg.bauen(dict(GRUND, dach=DACH), 0)
    namen = {k.name for k, _ in b.knoten()}
    assert not any(n.startswith("Laden_") for n in namen)
    assert not b.texturen.get("Testhaus_Dach") and not b.texturen.get("Testhaus_Holz")
    assert b.dreiecke() < bg.bauen(NEU, 0).dreiecke()


def test_plan_fehler():
    with pytest.raises(ValueError, match="laeden_gelenk"):
        bg.plan_vollstaendig(dict(GRUND, laeden_gelenk=True, scheiben="dunkel"))
    with pytest.raises(ValueError, match="textur"):
        bg.plan_vollstaendig(dict(GRUND, dach=dict(DACH, deckung="blech", textur=True)))
    with pytest.raises(ValueError, match="firstziegel"):
        bg.plan_vollstaendig(dict(GRUND, dach=dict(DACH, deckung="blech", firstziegel=True)))
    with pytest.raises(ValueError, match="organisch"):
        bg.plan_vollstaendig(dict(GRUND, dach=dict(DACH, organisch={"krumm": 1})))
    with pytest.raises(ValueError, match="eindeutigen"):
        bg.plan_vollstaendig(dict(GRUND, holz_textur={"material": "Wood"}))


def test_durchhang_first_nicht_gerade_und_wand_folgt():
    p = bg.plan_vollstaendig(NEU)
    R = bg._rahmen(p)
    df, glatt = bg.DachForm(p, R), bg.DachForm(bg.plan_vollstaendig(dict(NEU, dach=dict(NEU["dach"], organisch=None))),
                                               R)
    zs = np.linspace(df.a_rng[0], df.a_rng[1], 25)
    first = np.array([df.unterseite(df.bm, z) for z in zs])
    gerade = np.array([glatt.unterseite(glatt.bm, z) for z in zs])
    assert np.ptp(gerade) < 1e-9
    assert 0.03 < (first - gerade).max() - (first - gerade).min() < 0.15     # sichtbar, aber kein Einsturz
    assert (first - gerade)[12] < (first - gerade)[0]                       # Mitte tiefer als die Giebel
    # Wandkrone folgt der Dachunterseite (Wand reicht 3 cm hinein, keine Lücke)
    r = R[1]
    oben = bg._wand_oben(p, r, df, r.d / 2)
    for s in np.linspace(0, r.L, 9):
        x, z = r.xz(s, r.d / 2)
        assert oben(s) == pytest.approx(df.unterseite(x, z) + 0.03)


def test_laeden_knoten_winkel_und_lage(neu0):
    p = bg.plan_vollstaendig(NEU)
    laeden = [(k, M) for k, M in neu0.knoten() if k.name.startswith("Laden_")]
    assert len(laeden) == 2 + 2 + 1                     # halb, zu, einer; „keine“ ohne Läden
    R = bg._rahmen(p)
    for k, M in laeden:
        ex = k.extras["knetomati"]
        assert set(ex["winkel"]) == {"zu", "halb", "offen"} and ex["winkel"]["zu"] == 0.0
        assert set(ex["rotation"]) == {"zu", "halb", "offen"}
        assert ex["beweglich"]["art"] == "scharnier" and ex["beweglich"]["gelenk"].endswith(k.name)
        lo, hi = ex["beweglich"]["grenzen"]
        assert lo <= 0.0 <= hi
        # in jeder Stellung vor der Wand (keine Durchdringung), geschlossen vor der Öffnung
        o = p["oeffnungen"][ex["oeffnung"]] if "oeffnung" in ex else None
        P = np.concatenate([np.concatenate(t["P"]) for t in k.netz.teile.values()])
        eltern = next(M2 for k2, M2 in neu0.knoten() if k in k2.kinder)
        wand = min(R, key=lambda r: abs(abs(r.nrm(1) @ eltern[:3, 3]) - r.L * 0 - abs(r.a @ r.n)) if False else
                   abs((eltern[:3, 3][[0, 2]] - r.a) @ r.n))
        for st, q in ex["rotation"].items():
            W = eltern @ bg._matrix(k.t, q)
            Pw = P @ W[:3, :3].T + W[:3, 3]
            t = (Pw[:, [0, 2]] - wand.a) @ wand.n
            assert t.min() > wand.d / 2, (k.name, st, t.min())
        assert o is None


def test_laeden_im_grundriss_und_glb(tmp_path):
    info = bg.liefern(NEU, tmp_path)
    g = json.loads((tmp_path / "beilagen" / "grundriss.json").read_text())
    oe = g["geschosse"][0]["oeffnungen"]
    pfade = [x for e in oe for x in e.get("knoten_laeden", [])]
    assert len(pfade) == 5
    j = glb_json(tmp_path / "modell.glb")
    namen = {n["name"] for n in j["nodes"]}
    assert all(pf.split("/")[-1] in namen for pf in pfade)
    # Materialien: eigene Texturen mit eindeutigen Namen, Faktor 1, extras-Art
    mats = {m["name"]: m for m in j["materials"]}
    for name, art in (("Testhaus_Dach", "dach"), ("Testhaus_Holz", "holz")):
        assert mats[name]["pbrMetallicRoughness"]["baseColorFactor"] == [1.0, 1.0, 1.0, 1.0]
        assert mats[name]["extras"]["knetomati"]["textur"] == art
    from PIL import Image
    d = (tmp_path / "modell.glb").read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    binstart = 20 + n + 8
    for img in j["images"]:
        v = j["bufferViews"][img["bufferView"]]
        bild = Image.open(io.BytesIO(d[binstart + v["byteOffset"]:binstart + v["byteOffset"] + v["byteLength"]]))
        assert max(bild.size) <= 1024
    assert info["stufen"][1]["dreiecke"] < info["stufen"][0]["dreiecke"]
    # LOD1: gleiche Läden-Knoten (gleiche Pivots)
    j1 = glb_json(tmp_path / "modell_lod1.glb")
    l0 = {(n["name"], tuple(n.get("translation", []))) for n in j["nodes"] if n["name"].startswith("Laden_")}
    l1 = {(n["name"], tuple(n.get("translation", []))) for n in j1["nodes"] if n["name"].startswith("Laden_")}
    assert l0 == l1


def test_uv_der_texturen_im_bild(neu0):
    for k, M in neu0.knoten():
        if k.netz is None:
            continue
        for m, d in k.netz.daten().items():
            if m in ("Testhaus_Dach", "Testhaus_Holz"):
                assert d["UV"].min() >= 0.0 and d["UV"].max() <= 1.0, (k.name, m)
    holz = [k.name for k, _ in neu0.knoten() if k.netz is not None and "Testhaus_Holz" in k.netz.teile]
    assert "Roof" in holz and any(n.startswith("Laden_") for n in holz) and "Tuer_0_Blatt" in holz


def test_dachteile_sparren_first_schornstein(neu0):
    p = bg.plan_vollstaendig(NEU)
    df = bg.DachForm(p, bg._rahmen(p))
    roof = welt_punkte(neu0, "Roof")
    glatt = bg.bauen(dict(NEU, dach=dict(NEU["dach"], sparren=None, firstziegel=False, schornstein=None,
                                          lose_ziegel=0, flicken=0)), 0)
    assert neu0.dreiecke() > glatt.dreiecke() + 300
    # Schornstein ragt über den First, bleibt aber unter First + 1 m
    y_first = df.traufe + df.B * math.tan(df.alpha) + df.dicke / math.cos(df.alpha)
    assert y_first + 0.3 < roof[:, 1].max() < y_first + 1.0
    # Überstand: Traufe weiter als die Wand
    assert roof[:, 0].max() > 3.5 + 0.4


def test_kanten_fase_und_schwelle(neu0):
    P = welt_punkte(neu0, "Body")
    ecke = np.array([3.5, 3.0])
    oben = P[(P[:, 1] > 1.0) & (P[:, 1] < 3.0)]        # Wandkrone steckt im Dach
    d = np.linalg.norm(oben[:, [0, 2]] - ecke, axis=1)
    assert d.min() > 0.02                                # keine scharfe Außenecke über dem Sockel
    assert P[:, 1].min() >= -1e-6                        # nichts unter dem Boden (Schwelle bündig)
    # Grundriss bleibt grün für Türen (schwellenfrei)
    erg = gr.pruefen(*_glb_und_grundriss(NEU))
    tuer = [pk for pk in erg["punkte"] if pk["punkt"] == "Grundriss: bewegliche Öffnungen"]
    assert tuer and tuer[0]["ok"]


def _glb_und_grundriss(plan, _cache={}):
    import tempfile
    key = json.dumps(plan, sort_keys=True)
    if key not in _cache:
        d = Path(tempfile.mkdtemp())
        bg.liefern(plan, d)
        _cache[key] = (d / "modell.glb", d / "beilagen" / "grundriss.json")
    return _cache[key]


def test_rueckseiten_null(neu0):
    augen = [(0.0, 1.7, 0.0), (1.5, 1.7, -1.0), (0.0, 1.7, -6.0), (5.5, 1.7, 0.5), (-5.0, 2.0, 4.0)]
    erg = bg.rueckseiten_probe(neu0, augen, strahlen_je_auge=1500)
    assert erg["rueckseiten"] == 0, erg["stellen"][:5]
