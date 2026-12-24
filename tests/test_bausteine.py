"""Bauteil-Bibliothek (werkzeuge/blender/bausteine.py): Rechenteil ohne Blender, GLB-Erzeugung mit Blender headless."""
import json
import math
import struct
import sys
from pathlib import Path

import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

from core.motoren import blender  # noqa: E402
import bausteine as bs  # noqa: E402

HAT_BLENDER = bool(blender.blender_bin())
mit_blender = pytest.mark.skipif(not HAT_BLENDER, reason="Blender nicht gefunden")


def glb_json(pfad: Path) -> dict:
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


# ---------- Rechenteil (ohne Blender) ----------
def test_stufenplan_gleichmaessig_und_grenzen():
    p = bs.stufen_plan(10.2, 0.2, 0.25)
    assert p["steigungen"] == 51 and abs(p["stufenhoehe"] - 0.2) < 1e-9 and p["auftritte"] == 50
    assert p["auftritt"] >= 0.25 and 0.59 <= p["schrittmass"] <= 0.67
    p = bs.stufen_plan(3.0, 0.19, 0.25)
    assert p["stufenhoehe"] <= 0.19 and abs(p["stufenhoehe"] * p["steigungen"] - 3.0) < 1e-9
    with pytest.raises(ValueError):
        bs.stufen_plan(3.0, 0.2, 0.25, lauflaenge=2.0)      # 14 Auftritte × 0,25 = 3,5 m nötig


def test_wendel_kopffreiheit_und_umlauf():
    # kleiner Radius, große Höhe: Treppe liefe unter sich selbst mit zu wenig Kopffreiheit
    with pytest.raises(ValueError, match="Kopffreiheit"):
        bs.wendel_plan(bs.parameter_mit_standard("wendeltreppe", {"radius_innen": 0.1, "breite": 0.6,
                                                                  "hoehe_ende": 8.0}))
    # vorgegebener Umlauf zu klein -> Auftritt zu kurz
    with pytest.raises(ValueError, match="auftritt_min"):
        bs.wendel_plan(bs.parameter_mit_standard("wendeltreppe", {"radius_innen": 3, "hoehe_ende": 6,
                                                                  "umlauf_grad": 60}))
    plan = bs.wendel_plan(bs.parameter_mit_standard("wendeltreppe", {"radius_innen": 6.15, "hoehe_ende": 10.2}))
    assert plan["kopffreiheit_m"] is None and 100 < plan["umlauf_grad"] < 120


def test_unbekannte_parameter_und_arten():
    with pytest.raises(ValueError):
        bs.parameter_mit_standard("wendeltreppe", {"radius": 3})
    with pytest.raises(ValueError):
        bs.parameter_mit_standard("rutsche", {})


def test_luecken_und_pfosten():
    assert bs._luecken_teilen(0, 360, [[80, 100]]) == [(0, 80.0), (100.0, 360)]
    assert bs._luecken_teilen(0, 360, [[350, 10]]) == [(10.0, 350.0)]
    pf = bs.pfosten_positionen(bs.bogen_punkte(3.0, 0, math.pi / 2, 0), 1.5)
    assert len(pf) == 5                                          # Bogen 4,71 m -> 4 Felder ≤ 1,5 m
    pf = bs.pfosten_positionen([(0, 0, 0), (2, 0, 0), (2, 2, 0)], 1.5)
    assert len(pf) == 5                                          # Ecke + je 2 Felder


def test_zug_gehrung_bleibt_im_querschnitt():
    ringe = bs.zug_ringe([(0, 0, 0), (1, 0, 0), (1, 1, 0)], bs.kreis_profil(0.1, 6))
    assert len(ringe) == 3 and all(len(r) == 6 for r in ringe)
    # an der Ecke liegt der Ring in der Winkelhalbierenden-Ebene (x - y = konst.)
    for q in ringe[1]:
        assert abs((q[0] - 1) + q[1]) < 1e-9


def test_alle_bausteine_rechnen_mit_standard():
    for art in bs.STANDARD:
        netz, kol, anker, richtung, info, hinweise, p = bs.bauen(art, {})
        assert netz.dreiecke() > 0 and anker and set(anker) == set(richtung)


# ---------- Mit Blender ----------
FAELLE = {
    # Testfall Tank (Durchmesser 12,1 m, Dachrand 10,2 m)
    "wendeltreppe": ({"radius_innen": 6.15, "radius_zylinder": 6.05, "hoehe_ende": 10.2, "winkel_start": 150},
                     (1000, 4000)),
    "treppe_gerade": ({"hoehe": 3.0, "podest_oben": True}, (200, 1500)),
    "leiter": ({"hoehe": 5.0}, (300, 2000)),
    "gelaender": ({"radius": 5.95, "hoehe_boden": 10.2, "luecken": [[259.3, 269.8]]}, (500, 3000)),
    "podest": ({"breite": 2.0, "tiefe": 1.5, "hoehe": 2.0, "gelaender": "umlaufend"}, (100, 1500)),
    "rohr": ({"punkte": [[0, 1, 0], [3, 1, 0], [3, 1, -2]], "durchmesser": 0.2}, (100, 1200)),
    "ringoese": ({"innen_d": 0.2, "draht": 0.035}, (60, 300)),
}


@pytest.fixture(scope="module")
def gebaut(tmp_path_factory):
    if not HAT_BLENDER:
        pytest.skip("Blender nicht gefunden")
    ordner = tmp_path_factory.mktemp("bausteine")
    erg = {}
    for art, (par, _) in FAELLE.items():
        glb = ordner / f"{art}.glb"
        erg[art] = (blender.baustein(art, par, glb), glb)
    return erg


@mit_blender
@pytest.mark.parametrize("art", list(FAELLE))
def test_glb_objekte_materialien_extras(gebaut, art):
    e, glb = gebaut[art]
    assert glb.is_file() and glb.stat().st_size > 1000
    lo, hi = FAELLE[art][1]
    assert lo <= e["dreiecke"] <= hi, e["dreiecke"]
    j = glb_json(glb)
    namen = [n.get("name") for n in j["nodes"]]
    haupt = bs.STANDARD[art]["name"]
    assert haupt in namen
    if bs.STANDARD[art]["kollision"]:
        assert f"{haupt}-colonly" in namen and e["dreiecke_kollision"] > 0
    mats = {m["name"] for m in j.get("materials", [])}
    assert mats and mats <= set(bs.MATERIALIEN)
    knoten = next(n for n in j["nodes"] if n.get("name") == haupt)
    ext = knoten["extras"]["knetomati"]
    assert ext["baustein"] == art and "parameter" in ext and ext["anker"] == e["anker"]
    assert e["anker"] and all(len(v) == 3 for v in e["anker"].values())


@mit_blender
def test_wendeltreppe_tank(gebaut):
    e, _ = gebaut["wendeltreppe"]
    z = e["stufen_gemessen"]
    diffs = [b - a for a, b in zip([0.0] + z[:-1], z)]
    assert abs(z[-1] - 10.2) < 1e-3                           # oben = Dachrand (Podest)
    assert max(diffs) <= 0.2 + 1e-3 and max(diffs) - min(diffs) < 2e-3   # gleichmäßig, ≤ 0,20
    assert e["info"]["auftritt"] >= 0.25 and e["info"]["kopffreiheit_m"] is None
    assert {"unten_antritt", "oben_austritt", "oben_podest"} <= set(e["anker"])
    assert abs(e["anker"]["unten_antritt"][1]) < 1e-6 and abs(e["anker"]["oben_austritt"][1] - 10.2) < 1e-6
    # Austritt liegt an der Tankwand (Radius 6,05) – dort setzt das Dachgeländer seine Lücke
    ax, _, az = e["anker"]["oben_austritt"]
    assert abs(math.hypot(ax, az) - 6.05) < 0.01
    l0, l1 = e["info"]["dach_luecke_grad"]
    assert 5 < (l1 - l0) % 360 < 20
    assert e["masse_m"][1] == pytest.approx(10.2 + 1.1, abs=0.05)   # Höhe bis Podest-Handlauf


@mit_blender
def test_treppe_gerade_masse(gebaut):
    e, _ = gebaut["treppe_gerade"]
    i = e["info"]
    z = e["stufen_gemessen"]
    assert abs(z[-1] - 3.0) < 1e-3 and max(b - a for a, b in zip([0.0] + z[:-1], z)) <= 0.2 + 1e-3
    assert e["anker"]["oben_austritt"] == pytest.approx([0.0, 3.0, -(i["lauflaenge"] + 1.0)], abs=1e-3)
    assert e["masse_m"][0] == pytest.approx(0.8, abs=0.06)


@mit_blender
def test_leiter_masse(gebaut):
    e, _ = gebaut["leiter"]
    assert e["info"]["sprossenabstand"] <= 0.28 + 1e-9 and e["info"]["rueckenschutz"] is True
    assert e["masse_m"][1] == pytest.approx(5.0 + 1.1, abs=0.01)
    assert e["anker"]["oben_austritt"] == pytest.approx([0.0, 5.0, 0.0])


@mit_blender
def test_gelaender_kreis_mit_luecke(gebaut):
    e, _ = gebaut["gelaender"]
    assert e["masse_m"][1] == pytest.approx(1.1 + 0.021, abs=0.01)
    assert e["bbox_min"][1] == pytest.approx(10.2, abs=1e-3)
    assert "luecke0_mitte" in e["anker"] and len(e["info"]["laeufe"]) == 2


@mit_blender
def test_podest_rohr_oese(gebaut):
    e, _ = gebaut["podest"]
    assert e["masse_m"][0] == pytest.approx(2.0, abs=0.05) and e["masse_m"][2] == pytest.approx(1.5, abs=0.05)
    assert e["bbox_max"][1] == pytest.approx(2.0 + 1.1 + 0.021, abs=0.01)
    e, _ = gebaut["rohr"]
    assert e["anker"]["anfang"] == pytest.approx([0, 1, 0], abs=1e-3)
    assert e["anker"]["ende"] == pytest.approx([3, 1, -2], abs=1e-3)
    e, _ = gebaut["ringoese"]
    assert e["dreiecke"] <= 300 and e["anker"]["unten_mitte"] == [0.0, 0.0, 0.0]
    assert e["bbox_min"][1] == pytest.approx(-0.15, abs=1e-3)       # Einbindetiefe
    assert e["info"]["ring_aussen_d"] == pytest.approx(0.27)


@mit_blender
def test_fehler_wird_gemeldet(tmp_path):
    with pytest.raises(blender.BlenderFehler, match="Kopffreiheit"):
        blender.baustein("wendeltreppe", {"radius_innen": 0.1, "breite": 0.6, "hoehe_ende": 8.0}, tmp_path / "x.glb")


# ---------- Fahrzeug-Bausteine (BG4): rad, leuchte, fuge, sticker_flaeche ----------
def test_fahrzeug_bausteine_rechnen():
    netz, _, anker, richtung, info, _, p = bs.bauen("rad", {"durchmesser": 0.7, "breite": 0.25})
    mn, mx = netz.bbox()
    assert mx[0] - mn[0] == pytest.approx(0.25, abs=1e-6)                   # Achse X = Breite
    assert mx[1] - mn[1] == pytest.approx(0.7, abs=1e-6) and mx[2] - mn[2] == pytest.approx(0.7, abs=1e-6)
    assert anker["nabe"] == (0.0, 0.0, 0.0) and anker["aufstand"] == (0.0, 0.0, -0.35)
    assert set(netz.materialien) == {"Rubber", "Rim"} and info["felge_d_m"] == pytest.approx(0.434)
    for profil in ("glatt", "stollen"):                                     # Profil ändert den Durchmesser nicht
        n2 = bs.bauen("rad", {"durchmesser": 0.7, "profil": profil, "speichen": 0})[0]
        mn, mx = n2.bbox()
        assert mx[2] - mn[2] <= 0.7 + 1e-6 and mx[2] - mn[2] > 0.69
    links = bs.bauen("rad", {"seite": "links"})[0]
    assert min(v[0] for v in links.verts) < -0.09 and links.dreiecke() == bs.bauen("rad", {})[0].dreiecke()
    with pytest.raises(ValueError):
        bs.bauen("rad", {"felge_d": 0.9, "durchmesser": 0.6})
    # Leuchte: eigenes Material je Name, Richtung nach hinten (+Z Datei = −Y Blender)
    netz, _, anker, richtung, info, _, _ = bs.bauen("leuchte", {"art": "ruecklicht", "richtung": [0, 0, 1],
                                                                "name": "Ruecklicht_L"})
    assert netz.materialien[0] == "Ruecklicht_L" and netz.material_def["Ruecklicht_L"]["emission"] == info["farbe"]
    assert richtung["licht"] == pytest.approx((0, -1, 0)) and netz.dreiecke() < 250
    assert bs.bauen("leuchte", {"form": "rechteck"})[0].dreiecke() <= 40
    # Fuge: Leiste entlang der Punkte, Normale +X
    netz, *_ = bs.bauen("fuge", {"punkte": [[0, 0, 0], [0, 1, 0]], "ecken_radius": 0})
    mn, mx = netz.bbox()
    assert mx[0] == pytest.approx(0.0015) and mn[0] == pytest.approx(-0.0015)
    # Sticker: eine Fläche, UV 0..1
    netz, *_ = bs.bauen("sticker_flaeche", {"raster": [2, 1]})
    assert netz.dreiecke() == 4 and len(netz.uvs) == 2 and netz.normalen_fest
    uv = [c for f in netz.uvs.values() for c in f]
    assert min(u for u, _ in uv) == 0 and max(u for u, _ in uv) == 1 and max(v for _, v in uv) == 1


FAHRZEUG = {
    "rad": {"durchmesser": 0.66, "breite": 0.21},
    "leuchte": {"art": "blinker", "name": "Blinker_VL"},
    "fuge": {},
    "sticker_flaeche": {"name": "Sticker_Tuer_L", "normale": [-1, 0, 0]},
}


@pytest.fixture(scope="module")
def fahrzeug_gebaut(tmp_path_factory):
    if not HAT_BLENDER:
        pytest.skip("Blender nicht gefunden")
    ordner = tmp_path_factory.mktemp("fahrzeug")
    return {art: (blender.baustein(art, par, ordner / f"{art}.glb"), ordner / f"{art}.glb") for art, par in FAHRZEUG.items()}


@mit_blender
def test_rad_glb(fahrzeug_gebaut):
    e, glb = fahrzeug_gebaut["rad"]
    assert e["masse_m"] == pytest.approx([0.21, 0.66, 0.66], abs=1e-4) and 1000 < e["dreiecke"] < 2500
    j = glb_json(glb)
    assert {m["name"] for m in j["materials"]} == {"Rubber", "Rim"}
    assert e["anker"]["aufstand"] == pytest.approx([0, -0.33, 0]) and e["info"]["achse"] == "x"
    assert not any(n["name"].endswith("-colonly") for n in j["nodes"])


@mit_blender
def test_leuchte_glb_emissiv_eigenes_material(fahrzeug_gebaut):
    e, glb = fahrzeug_gebaut["leuchte"]
    j = glb_json(glb)
    mat = next(m for m in j["materials"] if m["name"] == "Blinker_VL")
    assert mat["emissiveFactor"][0] > 0.9 and mat["emissiveFactor"][2] < 0.05            # orange
    assert mat["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"] == pytest.approx(2.0)
    assert mat["extras"]["knetomati"]["rolle"] == "leuchte"
    assert e["dreiecke"] < 250 and e["anker"]["licht"][2] < 0                           # leuchtet nach vorne (−Z)


@mit_blender
def test_fuge_und_sticker_glb(fahrzeug_gebaut):
    e, glb = fahrzeug_gebaut["fuge"]
    assert {m["name"] for m in glb_json(glb)["materials"]} == {"Gap"} and e["masse_m"][0] == pytest.approx(0.003, abs=1e-4)
    e, glb = fahrzeug_gebaut["sticker_flaeche"]
    j = glb_json(glb)
    prim = j["meshes"][0]["primitives"][0]
    assert "TEXCOORD_0" in prim["attributes"] and e["dreiecke"] == 2
    mat = j["materials"][0]
    assert mat["name"] == "Sticker_Tuer_L" and mat["alphaMode"] == "BLEND"
    assert mat["pbrMetallicRoughness"]["baseColorFactor"][3] < 0.01
    assert e["anker_richtung"]["mitte"] == pytest.approx([-1, 0, 0])
    assert e["bbox_min"][0] == pytest.approx(-0.0015, abs=1e-4)                           # 1,5 mm vor der Fläche


# ---------- Wendeltreppe/Geländer: Fußleiste, Anschluss, Markierung, Unterteilung (UM2) ----------
TANKTREPPE = {"radius_innen": 6.08, "radius_zylinder": 5.74, "breite": 0.7, "hoehe_ende": 10.06, "winkel_start": 29.0}


def test_wendeltreppe_fussleiste_anschluss_markierung():
    alt, *_ = bs.bauen("wendeltreppe", TANKTREPPE)
    p = {**TANKTREPPE, "fussleiste": True, "podest_anschluss_radius": 5.79, "markierte_stufen": [1],
         "material_stufen": "Steel", "bogen_grad": 7.5, "knieleiste_seiten": 4}
    netz, kol, anker, richtung, info, _, pv = bs.bauen("wendeltreppe", p)
    assert "Grating" not in netz.materialien and {"Steel", "Hazard", "SteelDark"} <= set(netz.materialien)
    assert netz.dreiecke() < alt.dreiecke()                       # gröbere Bögen, Knieleiste vierkantig
    h = info["stufenhoehe"]
    ra = 6.08 + 0.7
    # äußere Wange reicht 0,1 m über die Vorderkantenlinie: höchster Wangenpunkt bei ra über der ersten Stufe
    rad = [(math.hypot(x, y), z) for x, y, z in netz.verts]
    w0 = math.radians(29.0)
    oben = max(z for (x, y, z), (r, _) in zip(netz.verts, rad)
               if abs(r - ra - 0.015) < 0.02 and abs(math.atan2(y, x) - w0) < 1e-6)
    assert oben == pytest.approx(h + 0.1, abs=1e-4)
    # Podest-Abschluss endet genau am Anschlussradius (dort steht kein eigener Pfosten)
    a_e = math.radians(info["dach_luecke_grad"][1])
    nahe = [r for (x, y, z), (r, _) in zip(netz.verts, rad) if abs(math.atan2(y, x) - a_e) < 0.02 and z > 10.5]
    assert min(nahe) == pytest.approx(5.79, abs=0.03)
    pfosten_innen = [(x, y) for (x, y, z), (r, _) in zip(netz.verts, rad) if r < 5.82 and z > 10.9]
    assert all(math.hypot(x, y) > 5.77 for x, y in pfosten_innen)      # nur Handlauf-/Knieleistenende, kein Pfosten bei 5,84
    # ohne Anschluss: Abschluss bis kurz vor die Wand
    n2, *_ = bs.bauen("wendeltreppe", {**p, "podest_anschluss_radius": None})
    assert min(math.hypot(x, y) for x, y, z in n2.verts if z > 10.9) == pytest.approx(5.84 - 0.021, abs=0.03)


def test_gelaender_bogen_und_knieleiste():
    grob, *_ = bs.bauen("gelaender", {"radius": 5.8, "hoehe_boden": 10.0, "bogen_grad": 15.0, "knieleiste_seiten": 4,
                                      "fussleiste": False})
    fein, *_ = bs.bauen("gelaender", {"radius": 5.8, "hoehe_boden": 10.0, "fussleiste": False})
    assert grob.dreiecke() < fein.dreiecke()
    mn, mx = grob.bbox()
    assert mx[2] == pytest.approx(10.0 + 1.1 + 0.021, abs=5e-3)


# ---------- Radnabe und Achse (Räder sichtbar am Fahrzeug angeschlossen) ----------
RAD_GROSS = {"durchmesser": 1.24, "breite": 0.5, "felge_d": 0.74, "segmente": 20, "detail": "sparsam", "speichen": 6,
             "profil": "stollen", "stollen_hoehe": 0.04, "stollen_zahl": 9}
NABE = {"nabe_d": 0.22, "nabenkappe": True, "radmuttern": 4, "traeger_d": 0.40, "traeger_ueberstand": 0.03}


def _dreiecke(netz, versatz=(0.0, 0.0, 0.0), drehung_z=0.0):
    """Netz (Blender-Koordinaten) -> Dreiecke (n, 3, 3), optional um die Hochachse gedreht und verschoben."""
    import numpy as np
    c, s = math.cos(drehung_z), math.sin(drehung_z)
    v = np.array(netz.verts, float)
    v = np.stack([c * v[:, 0] - s * v[:, 1], s * v[:, 0] + c * v[:, 1], v[:, 2]], 1) + np.array(versatz)
    tris = [[v[f[0]], v[f[i]], v[f[i + 1]]] for f, _, _ in netz.faces for i in range(1, len(f) - 1)]
    return np.array(tris)


def test_rad_nabe_traeger_ohne_angaben_unveraendert():
    alt = bs.bauen("rad", RAD_GROSS)[0]
    gleich = bs.bauen("rad", {**RAD_GROSS, "nabenkappe": False, "radmuttern": 0, "traeger_d": None})[0]
    assert alt.dreiecke() == gleich.dreiecke() and alt.verts == gleich.verts


def test_rad_nabe_traeger_masse_und_materialien():
    for seite, sx in (("rechts", 1), ("links", -1)):
        netz, _, anker, richtung, info, _, _ = bs.bauen("rad", {**RAD_GROSS, **NABE, "seite": seite})
        assert set(netz.materialien) == {"Rubber", "Rim"}            # Nabe/Träger ohne eigenen Materialplatz
        assert info["traeger"]["d_m"] == pytest.approx(0.40) and info["nabe_d_m"] == pytest.approx(0.22)
        innen = bs.BAUER["achse"].__globals__["traeger_innen"](0.5, 0.40, 0.03)
        assert info["traeger"]["innen_m"] == pytest.approx(innen)
        assert anker["traeger_innen"][0] == pytest.approx(-sx * innen) and richtung["traeger_innen"][0] == -sx
        xs = [v[0] for v in netz.verts]
        assert (min(xs) if sx > 0 else -max(xs)) == pytest.approx(-innen, abs=1e-6)   # Träger ragt innen heraus
        mn, mx = netz.bbox()                                          # Außenmaß bleibt der Reifen
        assert mx[2] - mn[2] == pytest.approx(1.24, abs=1e-3)
    netz_mit = bs.bauen("rad", {**RAD_GROSS, **NABE})[0]
    assert 150 < netz_mit.dreiecke() - bs.bauen("rad", RAD_GROSS)[0].dreiecke() < 400
    with pytest.raises(ValueError):
        bs.bauen("rad", {**RAD_GROSS, "traeger_d": 0.74})                 # größer als das Felgenbett
    with pytest.raises(ValueError):
        bs.bauen("rad", {**RAD_GROSS, "nabe_d": 0.9})


@pytest.mark.parametrize("lenkbar", [True, False])
def test_achse_haengt_am_rad_ohne_schnitt(lenkbar):
    """Querlenker, Lager und Federbein reichen vom Rumpf bis ans Rad; bei vollem Lenkeinschlag schneidet nichts."""
    from core.dienste import freilauf as fl
    spur, rumpf_x = 2.84, 0.82
    achse, _, anker, _, info, hinweise, _ = bs.bauen("achse", {
        "spur": spur, "rad_breite": 0.5, "traeger_d": 0.40, "traeger_ueberstand": 0.03, "lenkbar": lenkbar,
        "rumpf_x": rumpf_x, "rumpf_y": [-0.12, 0.20], "gabel": 0.26, "segmente": 6})
    assert set(achse.materialien) == {"Steel", "SteelDark"} and not hinweise
    assert anker["nabe_rechts"] == pytest.approx((spur / 2, 0.0, 0.0))
    xs = [abs(v[0]) for v in achse.verts]
    assert min(xs) < rumpf_x + 0.01                                  # reicht bis an die Rumpfwand
    assert max(xs) > spur / 2 - info["trommel_innen_m"] - 0.05        # und bis ans Rad (Trommel)
    ta = _dreiecke(achse)
    winkel = (-0.45, -0.2, 0.0, 0.2, 0.45) if lenkbar else (0.0,)
    for seite, sx in (("rechts", 1), ("links", -1)):
        rad = bs.bauen("rad", {**RAD_GROSS, **NABE, "seite": seite})[0]
        for w in winkel:
            r = fl.abstand(_dreiecke(rad, (sx * spur / 2, 0.0, 0.0), w), ta, 0.5)
            assert not r["schnitt"], (seite, w)
            assert r["abstand_m"] is not None and r["abstand_m"] >= 0.009, (seite, w, r["abstand_m"])
    # nur eine Seite: halb so viele Dreiecke
    halb = bs.bauen("achse", {"spur": spur, "rad_breite": 0.5, "traeger_d": 0.40, "lenkbar": lenkbar,
                              "rumpf_x": rumpf_x, "seiten": "links", "segmente": 6})[0]
    assert 2 * halb.dreiecke() == achse.dreiecke()


def test_achse_rumpf_zu_nah_am_rad():
    with pytest.raises(ValueError, match="rumpf_x"):
        bs.bauen("achse", {"spur": 1.6, "rad_breite": 0.21, "traeger_d": 0.2, "rumpf_x": 0.75})
