"""Oberfläche des Gleis-Baukastens: kachelnde Detailtexturen (detail_texturen.py), UV der Schwellen und Schienen,
Ölstreifen-Schalter, Stirnseiten der einfachen Schwelle, ``bausteine_gleis.oberflaeche`` (Patina ohne Verfeinern +
Texturen) und die Längsblicke im Prüfbilder-Werkzeug."""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

from core.motoren import blender  # noqa: E402
from core.dienste import glb_skin as gs  # noqa: E402
import bausteine  # noqa: E402,F401  (registriert bausteine_gleis)
import bausteine_gleis as bg  # noqa: E402
import detail_texturen as dt  # noqa: E402
import pruefbilder  # noqa: E402

mit_blender = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")


def _naht(bild):
    """Sprung über die Kachelkante im Verhältnis zum mittleren Sprung zwischen Nachbarspalten/-zeilen."""
    a = np.asarray(bild, dtype=np.float64)
    innen_x = np.abs(np.diff(a, axis=1)).mean()
    innen_y = np.abs(np.diff(a, axis=0)).mean()
    rand_x = np.abs(a[:, 0] - a[:, -1]).mean()
    rand_y = np.abs(a[0] - a[-1]).mean()
    return rand_x / innen_x, rand_y / innen_y


@pytest.mark.parametrize("art", ["schotter", "rost", "beton"])
def test_texturen_kacheln_nahtlos(art):
    t = dt.ARTEN[art](256, seed=4)
    assert t["rgb"].shape == (256, 256, 3) and t["hoehe"].shape == (256, 256)
    assert 0.0 <= t["rgb"].min() and t["rgb"].max() <= 1.0
    for k in ("rgb", "hoehe", "rauheit"):
        nx, ny = _naht(t[k])
        assert nx < 2.5 and ny < 2.5, (k, nx, ny)


def test_zellen_periodisch_und_verzerrt():
    f1, f2, ids, _, _ = dt.zellen(64, 64, 8, 8, seed=1, verzerrung=0.3, gewicht=0.2)
    assert (f2 >= f1).all() and ids.max() < 64
    nx, ny = _naht(f1)
    assert nx < 3.0 and ny < 3.0


def test_schotter_baender_liegen_quer_richtig():
    """Ölstreifen um u = 0 (Gleismitte, Kachel 5 m): dort deutlich dunkler als an der Schulter (u = 1,7 m)."""
    t = dt.schotter(512, 5.0, seed=2, baender=bg.schotter_baender())
    hell = t["rgb"].mean(axis=(0, 2))
    spalte = lambda x: int(round((x % 5.0) / 5.0 * 512)) % 512  # noqa: E731
    mitte = hell[[spalte(x) for x in np.linspace(-0.2, 0.2, 9)]].mean()
    schulter = hell[[spalte(x) for x in np.linspace(1.6, 1.9, 9)]].mean()
    assert mitte < 0.7 * schulter
    with pytest.raises(ValueError):
        dt.schotter(64, baender=[dt.Band(0.0, 0.5, "farbe")])


def test_beton_rostfahnen_unter_den_platten():
    k = bg.SCHWELLE_UV_KACHEL
    t = dt.beton(384, k, seed=3, baender=bg.schwellen_baender())
    r_g = t["rgb"][..., 0] / np.maximum(t["rgb"][..., 2], 1e-6)       # rötlich = Rost
    spalte = lambda x: int(round((x / k + 0.5) * 384)) % 384  # noqa: E731
    unter = r_g[:, [spalte(0.836), spalte(-0.836)]].mean()
    mitte = r_g[:, spalte(0.0)].mean()
    assert unter > mitte * 1.1


def test_normalen_und_bilder():
    t = dt.rost(64, seed=1)
    n = dt.normalen(t["hoehe"], t["kachel_m"])
    v = n * 2 - 1
    assert np.allclose(np.linalg.norm(v, axis=-1), 1.0, atol=1e-6) and (v[..., 2] > 0).all()
    (fb, fm), (ob, _), (nb, _) = dt.bilder(t, neben_teiler=2)
    assert fm == "image/jpeg" and fb[:2] == b"\xff\xd8" and len(ob) > 0 and len(nb) > 0


def test_schwellen_uv_quer_fest_und_versetzt():
    a = bg.schwelle("beton", "mittel", seed=1, nummer=0)
    b = bg.schwelle("beton", "mittel", seed=1, nummer=1)
    assert all(uv is not None for uv in a.uv)
    k = bg.SCHWELLE_UV_KACHEL
    for g in (a, b):
        for (idx, m, _), uv in zip(g.faces, g.uv):
            if m != "Concrete":
                continue
            p = [g.verts[i] for i in idx]
            n = np.cross(np.subtract(p[1], p[0]), np.subtract(p[2], p[0]))
            if abs(n[0]) < max(abs(n[1]), abs(n[2])):           # alle Flächen außer den Kopfenden: u = x/3 + 0,5
                assert [round(q[0], 9) for q in uv] == [round(v[0] / k + 0.5, 9) for v in p]
    va = [uv[0][1] for (idx, m, _), uv in zip(a.faces, a.uv) if m == "Concrete"]
    vb = [uv[0][1] for (idx, m, _), uv in zip(b.faces, b.uv) if m == "Concrete"]
    assert va != vb                                              # je Schwelle anderer Ausschnitt


def test_schiene_uv_quer_in_metern():
    g = bg.schiene(5.0)
    us = [u for uv in g.uv if uv for u, _ in uv]
    vs = [v for uv in g.uv if uv for _, v in uv]
    umfang = sum(math.dist(bg.SCHIENE_PROFIL[i], bg.SCHIENE_PROFIL[(i + 1) % 12]) for i in range(12))
    assert max(vs) == pytest.approx(umfang, rel=1e-6) and min(vs) >= -1e-9       # v = um das Profil
    assert max(us) - min(us) == pytest.approx(5.0, rel=1e-6)                       # u = längs in Metern


def test_schotter_oel_abschaltbar_und_stirnseiten():
    mit = bg.schotter_farbe(5.0, 0.0, -0.23, 25.0)
    ohne = bg.schotter_farbe(5.0, 0.0, -0.23, 25.0, oel=0.0)
    assert sum(ohne) > sum(mit)
    assert bg.schotter_farbe(5.0, 2.0, -0.5, 25.0, oel=0.0) == bg.schotter_farbe(5.0, 2.0, -0.5, 25.0)
    e = bg.schwelle("beton", "einfach")
    es = bg.schwelle("beton", "einfach", stirnseiten=True)
    assert es.dreiecke() == e.dreiecke() + 4
    teile, info = bg.gleis(detail="einfach")
    assert info["dreiecke"]["gesamt"] <= 840 and teile["Schwellen"].dreiecke() == 38 * 10


def test_laengsblick_fuer_lange_dinge():
    lo, hi = [-2.6, -0.74, -12.5], [2.6, 0.0, 12.5]
    k = pruefbilder.kameras_planen(lo, hi, boden_y=-0.64)
    namen = [c["name"] for c in k]
    assert "ego_laengs_rechts" in namen and "ego_laengs_links" in namen
    r = next(c for c in k if c["name"] == "ego_laengs_rechts")
    assert r["pos"][0] == pytest.approx(3.0) and r["pos"][1] == pytest.approx(1.06) and r["ziel"][2] < r["pos"][2]
    kurz = pruefbilder.kameras_planen([-1, 0, -1], [1, 2, 1])
    assert not any(c["name"].startswith("ego_laengs") for c in kurz)
    z = pruefbilder.kameras_planen([-1, 0, -1], [1, 2, 1], zusatz=[{"name": "eigen", "pos": [0, 1.7, 5],
                                                                     "ziel": [0, 1, 0]}])
    assert any(c["name"] == "eigen" and c["art"] == "aussen" and c["linse_mm"] == 24 for c in z)


@mit_blender
def test_oberflaeche_auf_gleis_glb(tmp_path):
    roh = tmp_path / "roh.glb"
    spec = {"art": "gleis", "parameter": {"detail": "einfach", "seed": 1, "schotter_oel": 0.0}, "ausgabe": str(roh)}
    blender.ausfuehren("bausteine_gleis.py", json.dumps(spec))
    ziel = tmp_path / "fertig.glb"
    b = bg.oberflaeche(roh, ziel, groesse={"schotter": 128, "beton": 128, "rost": 64})
    vorher, nachher = gs.Glb.lesen(roh), gs.Glb.lesen(ziel)
    # Dreiecke und Knoten unverändert (Patina ohne Verfeinern)
    for p, k in b["patina"]["knoten"].items():
        assert k["dreiecke_vorher"] == k["dreiecke_nachher"], p
    assert vorher.pfade() == nachher.pfade()
    mats = {m["name"]: m for m in nachher.j["materials"]}
    for name in ("Ballast", "Rust", "Concrete"):
        pbr = mats[name]["pbrMetallicRoughness"]
        assert pbr["baseColorFactor"] == [1.0, 1.0, 1.0, 1.0] and "baseColorTexture" in pbr
        assert "normalTexture" in mats[name] and mats[name]["extras"]["knetomati"]["detailtextur"]["art"]
    assert "baseColorTexture" not in mats["SteelWorn"]["pbrMetallicRoughness"]     # Schienenkopf blank
    # Schotter: Vertexfarbe des Baukastens bleibt (Patina aus), Schienenkopf ohne Patina
    alt = {q["material"]: q for q in gs.mesh_daten(vorher, "Gleis/Schotter")}
    neu = {q["material"]: q for q in gs.mesh_daten(nachher, "Gleis/Schotter")}
    assert np.allclose(alt["Ballast"]["farben"], neu["Ballast"]["farben"], atol=1e-6)
    with pytest.raises(ValueError):                       # Patina nur einmal
        bg.oberflaeche(ziel, tmp_path / "doppelt.glb", texturen=False)


def test_holz_schwelle_textur_nahtlos_und_dunkel():
    t = bg.holz_schwelle_textur(256, seed=3)
    assert t["rgb"].shape == (256, 256, 3) and 0.0 <= t["rgb"].min() and t["rgb"].max() <= 1.0
    for k in ("rgb", "rauheit"):
        nx, ny = _naht(t[k])
        assert nx < 2.5 and ny < 2.5, (k, nx, ny)
    mittel = dt.linear_zu_srgb(dt.mittelfarbe(t)) * 255
    assert np.allclose(mittel, bg.HOLZ_SCHWELLE_SRGB, atol=6)
    # Fasern entlang u: längs (Bildbreite) ruhiger als quer
    assert np.abs(np.diff(t["rgb"].mean(2), axis=1)).mean() < np.abs(np.diff(t["rgb"].mean(2), axis=0)).mean()
    assert bg.OBERFLAECHE_TEXTUREN["Wood"] == "holz"


def test_schotter_textur_nahtlos_bunt_und_oelband():
    """Neue Schottertextur: nahtlos, mehr Farbe als die bisherige, Ölband (wenn gewünscht) dunkler in Gleismitte."""
    t = bg.schotter_textur(256, seed=5)
    assert t["rgb"].shape == (256, 256, 3) and 0.0 <= t["rgb"].min() and t["rgb"].max() <= 1.0
    for k in ("rgb", "hoehe", "rauheit"):
        nx, ny = _naht(t[k])
        assert nx < 2.5 and ny < 2.5, (k, nx, ny)
    alt = dt.schotter(256, 5.0, seed=5)
    buntheit = lambda b: float(np.std(b["rgb"] - b["rgb"].mean(2, keepdims=True)))  # noqa: E731
    assert buntheit(t) > buntheit(alt)
    # ohne Bänder: keine Längsspur (Spaltenmittel quer gleichmäßig), mit Ölband: Mitte dunkler
    hell = t["rgb"].mean(axis=(0, 2))
    assert hell.max() - hell.min() < 0.12
    mo = bg.schotter_textur(256, seed=5, baender=bg.schotter_baender(oel=1.0))["rgb"].mean(axis=(0, 2))
    spalte = lambda x: int(round((x % 5.0) / 5.0 * 256)) % 256  # noqa: E731
    mitte = mo[[spalte(x) for x in np.linspace(-0.2, 0.2, 9)]].mean()
    schulter = mo[[spalte(x) for x in np.linspace(1.6, 1.9, 9)]].mean()
    assert mitte < 0.8 * schulter


def test_holz_verwittert_nahtlos_rost_und_standard_unveraendert():
    t0 = bg.holz_schwelle_textur(128, seed=3)
    t0b = bg.holz_schwelle_textur(128, seed=3, verwittert=0.0)
    assert np.array_equal(t0["rgb"], t0b["rgb"])            # Standard bleibt (Bahnübergang, Brücke, Prellbock)
    t = bg.holz_schwelle_textur(256, seed=3, verwittert=1.0)
    for k in ("rgb", "rauheit", "hoehe"):
        nx, ny = _naht(t[k])
        assert nx < 2.5 and ny < 2.5, (k, nx, ny)
    assert not np.allclose(t["rgb"], bg.holz_schwelle_textur(256, seed=3)["rgb"])
    # Rost unter den Befestigungen (u = 0,5 ± spur_mitte/3): röter als zwischen den Schienen
    rgb = t["rgb"]
    spalte = lambda x: int(round((x / 3.0 + 0.5) * 256)) % 256  # noqa: E731
    rot = lambda s: float((rgb[:, s, 0] - rgb[:, s, 2]).mean())  # noqa: E731
    assert rot(spalte(0.836)) > rot(spalte(0.0)) + 0.01
