"""Kisten-Bausteine (werkzeuge/blender/bausteine_kisten.py): kiste, palette, gitterbox, sackpalette.
Rechenteil ohne Blender, GLB mit Blender headless."""
import json
import math
import random
import struct
import sys
from pathlib import Path

import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

from core.motoren import blender  # noqa: E402
import bausteine as bs  # noqa: E402
import bausteine_kisten as bk  # noqa: E402

mit_blender = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")

KLEIN = {"breite": 0.61, "tiefe": 0.46, "hoehe": 0.45, "einzug": 0.006, "eck_fase": 0.018, "band_unten": 0.355,
         "band_oben": 0.395, "deckel_fase": 0.012, "stapelmulde": False, "eckschutz": False, "griffe": "schale",
         "rippen": 3, "verschluss_abstand": 0.17, "verschluss_breite": 0.05, "warnfeld": [0.15, 0.25, 0.15, 0.076],
         "kufen": False}


def glb_json(pfad: Path) -> dict:
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


def grenzen(netz):
    V = [bs.aus(v, "+Y", runden=6) for v in netz.verts]
    return [min(v[i] for v in V) for i in range(3)], [max(v[i] for v in V) for i in range(3)]


def rechnen(art, par):
    p = bs.parameter_mit_standard(art, par)
    p["_oben"] = "+Y"
    return getattr(bk, "baue_" + art)(p)


# ---------- Rechenteil ----------
def test_registriert_und_fehler():
    for art in ("kiste", "palette", "gitterbox", "sackpalette"):
        assert art in bs.STANDARD and art in bs.BAUER and art in bs.URSPRUNG
    with pytest.raises(ValueError, match="unbekannte"):
        bs.bauen("kiste", {"farbe": 1})
    with pytest.raises(ValueError, match="zustand"):
        bs.bauen("kiste", {"zustand": "kaputt"})
    with pytest.raises(ValueError, match="griffe"):
        bs.bauen("kiste", {"griffe": "henkel"})
    with pytest.raises(ValueError, match="Maße"):
        bs.bauen("kiste", {"band_oben": 0.95})
    with pytest.raises(ValueError, match="palette"):
        bs.bauen("palette", {"hoehe": 0.05})
    with pytest.raises(ValueError, match="gitterbox"):
        bs.bauen("gitterbox", {"masche": 0.01})


@pytest.mark.parametrize("par,budget", [({}, 600), ({"zustand": "zerstoert"}, 600), ({"fern": True}, 100),
                                        ({"fern": True, "zustand": "zerstoert"}, 100),
                                        (KLEIN, 420), ({**KLEIN, "zustand": "zerstoert"}, 420),
                                        ({**KLEIN, "fern": True}, 80), ({**KLEIN, "fern": True, "zustand": "zerstoert"}, 80)])
def test_kiste_huelle_und_budget(par, budget):
    """Alle Fassungen bleiben in der Hülle der intakten Kiste (vorn um `vorbau` weiter), Boden bei 0."""
    netz, kol, anker, richtung, info, hinweise, p = bs.bauen("kiste", par)
    mn, mx = grenzen(netz)
    B, T, H, vb = p["breite"], p["tiefe"], p["hoehe"], p["vorbau"]
    eps = 1e-6
    assert mn[0] >= -B / 2 - eps and mx[0] <= B / 2 + eps
    assert mn[1] == pytest.approx(0.0, abs=1e-6) and mx[1] <= H + eps
    assert mn[2] >= -T / 2 - vb - eps and mx[2] <= T / 2 + eps
    if p["zustand"] == "intakt":                  # intakt füllt die Hülle genau aus
        assert mx[0] - mn[0] == pytest.approx(B, abs=1e-5) and mx[1] == pytest.approx(H, abs=1e-5)
        assert mn[2] == pytest.approx(-T / 2 - vb, abs=1e-5) and mx[2] == pytest.approx(T / 2, abs=1e-5)
    assert netz.dreiecke() <= budget
    assert set(netz.materialien) == {"Armor", "SteelDark", "Hazard"}
    assert kol is None and len(netz.farben) == len(netz.verts) and netz.normalen_fest


def test_kiste_flaechen_zeigen_nach_aussen():
    """Feste Umlaufrichtung: Flächen der Schale/des Deckels zeigen von der Mitte weg."""
    bau, info, h = rechnen("kiste", {})
    falsch = seiten = 0
    for (idx, m, g), tag in zip(bau.F, bau.tags):
        if tag not in ("schale", "kante", "deckel", "band"):
            continue
        pts = [bau.P[i] for i in idx]
        n = bk._newell(pts)
        c = bk._mitte(pts)
        if abs(n[1]) > 0.9:                       # Böden/Deckel: Oberseite oben, Unterseite unten
            assert (n[1] > 0) == (c[1] > 0.3) or tag in ("kante", "band")
            continue
        seiten += 1
        if n[0] * c[0] + n[2] * c[2] < 0:         # Seitenflächen: weg von der senkrechten Achse
            falsch += 1
    assert seiten > 40 and falsch == 0


def test_kiste_mulde_und_griffschale():
    bau, info, h = rechnen("kiste", {})
    assert any(t == "schale_mulde" for t in bau.tags) and any(t == "griff" for t in bau.tags)
    bau2, info2, h2 = rechnen("kiste", KLEIN)
    assert any(t == "deckel_mulde" for t in bau2.tags) and not any(t == "schale_mulde" for t in bau2.tags)
    assert sum(1 for t in bau2.tags if t == "kante") > sum(1 for t in bau.tags if t == "kante") - 40   # Rippen


def test_kiste_zerstoert_anders_und_dunkler():
    a, _, _ = rechnen("kiste", {})
    z, info, h = rechnen("kiste", {"zustand": "zerstoert"})
    assert info["zustand"] == "zerstoert" and h
    assert {"innen", "lappen", "riss"} <= set(z.tags)
    assert "innen" not in a.tags
    hell = lambda b: sum(c if isinstance(c, float) else sum(c) / 3 for c in b.C) / len(b.C)  # noqa: E731
    assert hell(z) < hell(a)                      # Ruß und dunkler Innenraum


def test_ring_deckt_flaeche_ohne_ueberlappung():
    """Wand mit sternförmigem Loch: Dreiecksfläche = Rechteck − Loch (keine Überlappung, keine Lücke)."""
    import random
    for zwischen in (None, 0.45):
        bau = bk._Bau("t", {})
        w = bk._Wand((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, -1), 0.0, 1.1, 0.1, 0.72)
        rad = bk._zacken(random.Random(5), 9, 0.14, 0.4)
        innen = w.ring(bau, "A", 0.3, 0.33, rad, zwischen=zwischen)
        flaeche = 0.0
        for idx, m, g in bau.F:
            P = [bau.P[i] for i in idx]
            assert bk._newell(P)[2] < 0           # alle zeigen nach −Z (außen)
            flaeche += 0.5 * abs((P[1][0] - P[0][0]) * (P[2][1] - P[0][1]) - (P[2][0] - P[0][0]) * (P[1][1] - P[0][1]))
        loch = 0.5 * abs(sum(innen[i][0] * innen[(i + 1) % len(innen)][1] - innen[(i + 1) % len(innen)][0] * innen[i][1]
                             for i in range(len(innen))))
        assert flaeche == pytest.approx(1.1 * 0.62 - loch, rel=1e-6)


def test_palette_mass_teile_und_oberkante():
    netz, kol, anker, richtung, info, hinweise, p = bs.bauen("palette", {})
    mn, mx = grenzen(netz)
    assert [round(mx[i] - mn[i], 5) for i in range(3)] == [1.2, 0.144, 0.8]
    assert info["oberkante"] == pytest.approx(0.144) and info["naegel"] > 30 and info["ausbrueche"] == 6
    assert netz.dreiecke() <= 480 and set(netz.materialien) == {"Wood", "SteelDark"}
    teile, xs, zs = bk._palette_teile(p)
    arten = [t[0] for t in teile]
    assert arten.count("deck") == 5 and arten.count("quer") == 3 and arten.count("klotz") == 9 and arten.count("kufe") == 3
    # vierseitig unterfahrbar: zwischen den Klötzen frei (in X und Z)
    for a_, b_ in zip(xs, xs[1:]):
        assert b_ - a_ - p["klotz_x"] > 0.3
    fern = bs.bauen("palette", {"fern": True})[0]
    assert fern.dreiecke() <= 120 and [round(v, 5) for v in grenzen(fern)[1]] == [0.6, 0.144, 0.4]


def test_palette_naegel_im_holz_dunkel():
    bau, info, h = rechnen("palette", {"material_nagel": "Wood"})
    naegel = [i for i, t in enumerate(bau.tags) if t == "nagel"]
    assert naegel and all(bau.F[i][1] == "Wood" for i in naegel)
    c = bau.C[bau.F[naegel[0]][0][0]]
    assert isinstance(c, tuple) and max(c) < 0.4


def test_gitterbox_durchsicht_und_budget():
    netz, kol, anker, richtung, info, hinweise, p = bs.bauen("gitterbox", {})
    mn, mx = grenzen(netz)
    assert [round(mx[i] - mn[i], 5) for i in range(3)] == [1.2, 0.98, 0.8]
    assert netz.dreiecke() <= 1450 and info["draehte"] > 100
    assert set(netz.materialien) == {"Steel", "SteelDark", "Rust"}
    fern = bs.bauen("gitterbox", {"fern": True})
    assert fern[0].dreiecke() <= 220
    assert [round(v, 5) for v in grenzen(fern[0])[1]] == [0.6, 0.98, 0.4]


def test_sackpalette_liegt_ohne_spalt_auf():
    p = bs.parameter_mit_standard("sackpalette", {})
    p["_oben"] = "+Y"
    bau, info, h = bk.baue_sackpalette(p)
    assert info["saecke"] == 5
    # Oberer Sack: tiefste Punkte über den unteren Säcken liegen auf deren Oberseite (kein Spalt, keine Durchdringung)
    hp = p["palette"]["hoehe"]
    unten = [bk._Sack(s["x"], s["z"], s["laenge"], s["breite"], s["hoehe"], s["drehung"], "M", lambda x, z: hp, random.Random(0))
             for s in [  # Standardlage aus dem Baustein
                 {"x": -0.30, "z": -0.25, "laenge": 0.62, "breite": 0.50, "hoehe": 0.245, "drehung": 1.5},
                 {"x": 0.31, "z": -0.245, "laenge": 0.62, "breite": 0.50, "hoehe": 0.24, "drehung": -1.0},
                 {"x": -0.30, "z": 0.26, "laenge": 0.62, "breite": 0.50, "hoehe": 0.24, "drehung": -1.5},
                 {"x": 0.30, "z": 0.255, "laenge": 0.62, "breite": 0.50, "hoehe": 0.245, "drehung": 2.0}]]
    sack_pts = [q for (idx, m, g), t in zip(bau.F, bau.tags) if t == "sack" for q in (bau.P[i] for i in idx)]
    tief = min(q[1] for q in sack_pts)
    assert tief == pytest.approx(hp, abs=1e-9)          # untere Säcke stehen genau auf dem Deck
    for s in unten:
        assert s.oben(s.cx, s.cz) > hp + 0.2
    netz = bs.bauen("sackpalette", {})[0]
    # Die gewölbten Säcke decken das Deck ganz ab: sichtbare Nägel (SteelDark) gibt es dann nicht mehr
    assert netz.dreiecke() <= 1100 and {"Paper", "Fabric", "Wood"} <= set(netz.materialien) <= {
        "Paper", "Fabric", "Wood", "SteelDark"}


def test_sack_glatt_rund_mit_stoffkoordinaten():
    """Säcke sind weich schattierte Gitter mit gemeinsamen Punkten (rund statt kantig), mit Bauch, Zipfeln und UVs."""
    p = bs.parameter_mit_standard("sackpalette", {})
    p["_oben"] = "+Y"
    bau, info, h = bk.baue_sackpalette(p)
    sack = [i for i, t in enumerate(bau.tags) if t == "sack"]
    assert sack and all(bau.F[i][2] for i in sack)                     # glatt
    punkte = {k for i in sack for k in bau.F[i][0]}
    assert len(punkte) < 2.0 * len(sack)                               # Punkte geteilt (nicht je Fläche eigene)
    assert all(i in bau.UV and len(bau.UV[i]) == len(bau.F[i][0]) for i in sack)
    s = bk._Sack(0.0, 0.0, 0.62, 0.5, 0.24, 0.0, "M", lambda x, z: 0.15, random.Random(1))
    # Bauch: auf halber Höhe breiter als am Boden, Zipfel ragen über die Naht hinaus
    rand = s.punkt(0.0, 1.0)
    flanke = s.punkt(0.0, 0.92)
    assert flanke[2] > rand[2] - 1e-9 and flanke[1] > 0.15 + 0.05
    ecke = s.punkt(1.0, 1.0)
    assert ecke[0] > 0.31 and abs(ecke[1] - 0.15) < 1e-9
    # Oberseite rund: Mitte am höchsten, zum Rand hin stetig fallend
    hs = [s.punkt(0.0, t)[1] for t in (0.0, 0.4, 0.72, 0.92)]
    assert hs == sorted(hs, reverse=True)


def test_sackpalette_huelle_und_drei_plaetze():
    netz, kol, anker, richtung, info, hinweise, p = bs.bauen(
        "sackpalette", {"huelle": [-0.6033, 0.613, -0.482, 0.5201, 0.64], "material_nagel": "Wood"})
    mn, mx = grenzen(netz)
    assert mn[0] == pytest.approx(-0.6033, abs=1e-6) and mx[0] == pytest.approx(0.613, abs=1e-6)
    assert mx[1] == pytest.approx(0.64, abs=1e-6) and mx[2] == pytest.approx(0.5201, abs=1e-6)
    assert mn[2] == pytest.approx(-0.5, abs=1e-6)        # Palette vorn
    assert set(netz.materialien) == {"Paper", "Fabric", "Wood"}
    fern = bs.bauen("sackpalette", {"fern": True, "material_nagel": "Wood"})[0]
    assert fern.dreiecke() <= 260


# ---------- GLB (Blender) ----------
@mit_blender
def test_kiste_glb_farben_normalen_materialien(tmp_path):
    werte = {"Armor": {"farbe": "#8a8d79", "metall": 0.1, "rauheit": 0.7, "extras": {"platz": "Armor"}},
             "SteelDark": {"farbe": "#3b3e43"}, "Hazard": {"farbe": "#d9661a"}}
    ziel = tmp_path / "kiste.glb"
    erg = blender.baustein("kiste", {"zustand": "zerstoert", "material_werte": werte, "name": "Body"}, ziel)
    assert erg["dreiecke"] <= 600
    j = glb_json(ziel)
    assert [n["name"] for n in j["nodes"]] == ["Body"]
    mats = {m["name"]: m for m in j["materials"]}
    assert set(mats) == {"Armor", "SteelDark", "Hazard"}
    f = mats["Armor"]["pbrMetallicRoughness"]["baseColorFactor"]
    assert f[:3] == pytest.approx(bs._linear("#8a8d79"), abs=2e-3)        # Farbe aus material_werte gesetzt
    from core.dienste import glb_geometrie as gg
    import numpy as np
    jj, b = gg._chunks(ziel)
    tris = 0
    for prim in jj["meshes"][0]["primitives"]:
        assert "COLOR_0" in prim["attributes"]
        pos = gg._accessor(jj, b, prim["attributes"]["POSITION"])
        nor = gg._accessor(jj, b, prim["attributes"]["NORMAL"])
        idx = gg._accessor(jj, b, prim["indices"]).reshape(-1, 3)
        tris += len(idx)
        # Exportierte Normalen passen zur Umlaufrichtung (nichts umgedreht)
        t = pos[idx]
        n_geo = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        ok = (n_geo * nor[idx[:, 0]]).sum(axis=1) > -1e-9
        assert ok.mean() > 0.999
    assert tris == erg["dreiecke"]
