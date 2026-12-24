"""Bauwerk-Bausteine (werkzeuge/blender/bausteine_bau.py): behaelter und mauerfeld.
Rechenteil ohne Blender, GLB mit Blender headless."""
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
import bausteine_bau as bb  # noqa: E402

mit_blender = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")

WERTE = {
    "Team": {"farbe": "#c8c8c8", "extras": {"platz": "Team", "rolle": "umfaerbbar_team", "umfaerbbar": "team"}},
    "LightWarm": {"farbe": "#ffd9a0", "emission": "#ffd9a0", "staerke": 3.0},
    "Unbenutzt": {"farbe": "#ff0000"},
}


def glb_json(pfad: Path) -> dict:
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


def masse(netz):
    mn, mx = netz.bbox()
    return [mx[i] - mn[i] for i in range(3)], mn, mx


# ---------- Rechenteil ----------
def test_registriert():
    for a in ("behaelter", "mauerfeld"):
        assert a in bs.STANDARD and a in bs.BAUER and a in bs.URSPRUNG
    with pytest.raises(ValueError, match="unbekannte"):
        bs.bauen("mauerfeld", {"farbe": 1})


def test_huelle_wuerfel_und_fasen():
    P, f = bb.huelle(bb.fase_quader_punkte((0, 0, 0), (1, 2, 3), 0.0))
    assert len(f) == 6 and all(len(x) == 4 for x in f)
    # alle Kanten gefast: 6 Flächen + 12 Fasen + 8 Eckdreiecke
    P, f = bb.huelle(bb.fase_quader_punkte((0, 0, 0), (1, 2, 3), 0.1))
    assert len(f) == 26 and sorted(len(x) for x in f).count(3) == 8
    # Stoßfläche -x ohne Fase: bleibt eine Fläche mit gefastem Umriss (8 Ecken), keine Eckdreiecke dort
    P, f = bb.huelle(bb.fase_quader_punkte((0, 0, 0), (1, 2, 3), 0.1, ohne=("-x",)))
    stoss = [x for x in f if all(abs(P[i][0]) < 1e-9 for i in x)]
    assert len(stoss) == 1 and len(stoss[0]) == 8
    assert min(p[0] for p in P) == 0.0 and max(p[0] for p in P) == 1.0


def test_mauerfeld_masse_und_winklig():
    netz, kol, anker, richtung, info, _, _ = bs.bauen("mauerfeld", {})
    m, mn, mx = masse(netz)
    # Blender: x Länge, y Tiefe (Datei z), z Höhe
    assert m == pytest.approx([8.0, 2.1, 5.3])
    assert mn[2] == pytest.approx(0.0)
    assert info["hoehe_abdeckung"] == pytest.approx(4.7)
    assert anker["stoss_links"] == pytest.approx((-4.0, 0.0, 0.0))
    # Stoßflächen eben: kein Punkt außerhalb ±4 m, beide Enden haben Flächen genau auf x = ±4
    xs = [v[0] for v in netz.verts]
    assert min(xs) == pytest.approx(-4.0) and max(xs) == pytest.approx(4.0)
    for s in (-4.0, 4.0):
        assert any(all(abs(netz.verts[i][0] - s) < 1e-9 for i in f[0]) for f in netz.faces)
    # kantig: keine glatt schattierten Flächen
    assert not any(f[2] for f in netz.faces)
    assert kol is not None and kol.dreiecke() < 120
    assert netz.dreiecke() <= 500


def test_mauerfeld_fase_budget_und_materialien():
    netz, *_ = bs.bauen("mauerfeld", {"fase": 0.04, "material_werte": WERTE})
    assert 500 < netz.dreiecke() <= 1500
    assert set(netz.materialien) == {"ConcreteDark", "Steel", "Concrete", "Team", "LightWarm"}
    assert set(netz.material_def) == {"Team", "LightWarm"}      # nur benutzte Materialien
    m, _, _ = masse(netz)
    assert m == pytest.approx([8.0, 2.1, 5.3])


def test_mauerfeld_abnutzung_nur_beton():
    netz, *_ = bs.bauen("mauerfeld", {"abnutzung": 1.0})
    assert len(netz.farben) == len(netz.verts)
    assert min(c[0] for c in netz.farben) < 0.6 and max(c[0] for c in netz.farben) == 1.0
    team = netz.materialien.index("Team")
    for idx, mat, _ in netz.faces:
        if mat == team:
            assert all(netz.farben[i] == (1.0, 1.0, 1.0) for i in idx)
    ohne, *_ = bs.bauen("mauerfeld", {})
    assert not getattr(ohne, "farben", None)


def test_mauerfeld_seiten_und_fehler():
    netz, *_ = bs.bauen("mauerfeld", {"fuss_seiten": "aussen", "stuetze_seiten": "aussen",
                                      "leuchte_seiten": "aussen", "streifen_seiten": "aussen"})
    _, mn, mx = masse(netz)
    assert mx[1] == pytest.approx(1.05) and mn[1] > -0.8      # Böschung nur außen (Datei −Z = Blender +Y)
    with pytest.raises(ValueError):
        bs.bauen("mauerfeld", {"fuss_hoehe": 5.0})


def test_behaelter_masse_profil_und_dach():
    p = {"radius": 5.0, "hoehe": 8.0, "baender": [2.0, 4.0, 6.0], "dachaufbauten": [], "segmente": 24}
    netz, kol, anker, richtung, info, _, pv = bs.bauen("behaelter", p)
    m, mn, mx = masse(netz)
    assert m[0] == pytest.approx(2 * 5.3) and m[1] == pytest.approx(2 * 5.3)   # Sockel = radius + 0,3
    assert mn[2] == pytest.approx(0.0) and mx[2] == pytest.approx(info["hoehe_spitze"])
    assert info["hoehe_dachrand"] == pytest.approx(7.9) and info["hoehe_spitze"] == pytest.approx(8.5)
    geo = {"r_dachrand": info["radius_dachrand"], "z_dachrand": info["hoehe_dachrand"], "z_spitze": info["hoehe_spitze"]}
    hs = [bb.dach_z(geo, pv, r) for r in (0.0, 1.0, 2.5, 4.0, info["radius_dachrand"])]
    assert hs[0] == pytest.approx(8.5) and hs[-1] == pytest.approx(7.9)
    assert all(a >= b for a, b in zip(hs, hs[1:]))
    # Mantel glatt, Bänder stehen vor
    rs = {round(math.hypot(v[0], v[1]), 3) for v in netz.verts}
    assert 5.06 in rs and 5.1 in rs
    assert kol is not None and kol.dreiecke() > 0
    assert anker["dach_mitte"] == pytest.approx((0.0, 0.0, 8.5))


def test_behaelter_anbauten_und_fehler():
    p = {"radius": 5.0, "hoehe": 8.0, "stutzen": [{"winkel": 90, "hoehe": 1.0, "durchmesser": 0.5, "laenge": 1.5}],
         "mannloecher": [{"winkel": 0, "hoehe": 1.2}], "dachaufbauten": [{"art": "luke", "winkel": 45, "abstand": 2}]}
    netz, *_ = bs.bauen("behaelter", p)
    _, mn, mx = masse(netz)
    assert mx[1] == pytest.approx(6.5 + 0.0, abs=1e-6)         # Stutzen bis radius + laenge nach vorne (Blender +Y)
    with pytest.raises(ValueError, match="Band"):
        bs.bauen("behaelter", {"radius": 5.0, "hoehe": 8.0, "baender": [7.5]})
    with pytest.raises(ValueError, match="dachaufbauten"):
        bs.bauen("behaelter", {"dachaufbauten": [{"art": "kran"}]})


# ---------- Blender ----------
@mit_blender
def test_mauerfeld_glb_materialien_vertexfarbe(tmp_path):
    e = blender.baustein("mauerfeld", {"fase": 0.04, "abnutzung": 0.8, "material_werte": WERTE, "name": "Wall"},
                         tmp_path / "w.glb")
    assert e["masse_m"] == pytest.approx([8.0, 5.3, 2.1], abs=1e-3)
    j = glb_json(tmp_path / "w.glb")
    namen = [n.get("name") for n in j["nodes"]]
    assert "Wall" in namen and "Wall-colonly" in namen
    mats = {m["name"]: m for m in j["materials"]}
    assert mats["Team"]["extras"]["knetomati"]["umfaerbbar"] == "team"
    assert mats["LightWarm"].get("emissiveFactor")
    wall = j["meshes"][j["nodes"][namen.index("Wall")]["mesh"]]
    assert all("COLOR_0" in p["attributes"] for p in wall["primitives"])


@mit_blender
def test_behaelter_glb(tmp_path):
    e = blender.baustein("behaelter", {"radius": 3.0, "hoehe": 5.0, "baender": 2, "kollision": True}, tmp_path / "b.glb")
    assert e["masse_m"][0] == pytest.approx(6.6, abs=1e-3) and e["dreiecke_kollision"] > 0
    j = glb_json(tmp_path / "b.glb")
    assert {"Rust", "Hazard", "Steel", "ConcreteDark"} <= {m["name"] for m in j["materials"]}
