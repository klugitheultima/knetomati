"""Strecken-Bausteine (werkzeuge/blender/bausteine_strecke.py): Rechenteil ohne Blender, GLB mit Blender headless."""
import json
import struct
import sys
from pathlib import Path

import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

from core.motoren import blender  # noqa: E402
import bausteine as bs  # noqa: E402

mit_blender = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")
ARTEN = ["profil_zug", "leitplanke", "betonwand", "bordstein", "reifenstapel", "fahrbahnband"]


def glb_json(pfad: Path) -> dict:
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


# ---------- Rechenteil ----------
def test_registriert():
    for a in ARTEN:
        assert a in bs.STANDARD and a in bs.BAUER and a in bs.URSPRUNG


def test_unbekannte_parameter():
    with pytest.raises(ValueError):
        bs.bauen("leitplanke", {"hoehe": 1})
    with pytest.raises(ValueError, match="unbekannte"):
        bs.bauen("profil_zug", {"teile": [{"art": "quader", "farbe": 1}]})


def test_gerade_laenge_und_masse():
    netz, kol, anker, richtung, info, _, _ = bs.bauen("betonwand", {"laenge": 12.0})
    mn, mx = netz.bbox()
    assert mx[0] - mn[0] == pytest.approx(12.0) and mx[2] - mn[2] == pytest.approx(1.0)
    assert info["laenge_m"] == pytest.approx(12.0)
    assert anker["ende"][0] - anker["anfang"][0] == pytest.approx(12.0)
    assert richtung["anfang"][0] == pytest.approx(-1.0) and richtung["ende"][0] == pytest.approx(1.0)


def test_bogen_laenge_und_richtung():
    p = {"pfad": "bogen", "radius": 10.0, "winkel": 90.0, "richtung": 0.0}
    netz, kol, anker, richtung, info, _, _ = bs.bauen("fahrbahnband", p)
    # Sehnenzug (7,5°-Schritte) ist knapp kürzer als der Bogen (5π ≈ 15,708 m)
    assert 15.6 < info["laenge_m"] < 15.71
    # Linkskurve ab +X: das Ende liegt bei (10, 10) in Blender, Richtung dort +Y
    assert anker["ende"][0] == pytest.approx(10.0, abs=1e-6) and anker["ende"][1] == pytest.approx(10.0, abs=1e-6)
    assert richtung["ende"][1] == pytest.approx(1.0, abs=5e-3)   # letzte Sehne, 3,75° vor der Tangente
    _, _, a2, _, _, _, _ = bs.bauen("fahrbahnband", dict(p, winkel=-90.0))
    assert a2["ende"][1] == pytest.approx(-10.0, abs=1e-6)


def test_abschnitte_ganzzahlig_und_uv_wiederholungen():
    netz, _, _, _, info, _, _ = bs.bauen("betonwand", {"laenge": 10.3, "abschnitt_laenge": 1.0})
    assert info["abschnitte"] == 10
    vs = [uv[1] for f in netz.uv for uv in f]
    assert max(vs) == pytest.approx(info["uv_wiederholungen"]) and min(vs) == pytest.approx(0.0)
    assert float(info["uv_wiederholungen"]).is_integer()
    assert netz.materialien[:1] == ["Concrete"] and {"Warnrot", "Weiss"} <= set(netz.materialien)


def test_pfosten_gleichmaessig_und_ende_taucht_ab():
    netz, kol, _, _, info, _, _ = bs.bauen("leitplanke", {"laenge": 20.0})
    assert info["wiederholteile"] == 6                                  # (20 − 0,6) / 4 → 5 Felder, 6 Pfosten
    mn, mx = netz.bbox()
    assert mx[2] == pytest.approx(0.85)                                 # Pfosten sind das Höchste
    # Ende: die Plankenhöhe sinkt am Ende (ende_faktor 0,2): kein Plankenpunkt am Ende über 0,2·0,78
    ende = [v for v in netz.verts if v[0] > 20.0 - 1e-6 and v[2] > 0.0]
    assert ende and max(v[2] for v in ende) < 0.2 * 0.78 + 1e-6


def test_kollision_hoeher_als_optik():
    netz, kol, _, _, info, _, _ = bs.bauen("leitplanke", {"laenge": 8.0})
    assert kol.name == "Leitplanke-colonly"
    assert kol.bbox()[1][2] == pytest.approx(1.5) and netz.bbox()[1][2] == pytest.approx(0.85)
    _, kol2, *_ = bs.bauen("leitplanke", {"laenge": 8.0, "kollision_hoehe": 2.0})
    assert kol2.bbox()[1][2] == pytest.approx(2.0)
    _, kol3, *_ = bs.bauen("bordstein", {"laenge": 4.0})
    assert kol3.bbox()[1][2] == pytest.approx(0.06)                     # keine Angabe = Höhe der Optik
    assert bs.bauen("betonwand", {"kollision": False})[1] is None


def test_fahrbahnband_flaechen_uv_und_randlinie():
    netz, kol, _, _, info, _, _ = bs.bauen("fahrbahnband", {"laenge": 32.0, "breite": 8.0, "randlinien": True})
    us = [uv[0] for f in netz.uv for uv in f]
    assert min(us) == pytest.approx(0.0) and max(us) == pytest.approx(1.0)
    assert info["uv_wiederholungen"] == 2                               # 32 m / 16 m
    assert set(netz.materialien) == {"Asphalt", "Markierung"}
    mn, mx = netz.bbox()
    assert mx[2] == pytest.approx(0.004) and mn[2] == pytest.approx(-0.1)   # Randlinie 4 mm über der Fläche
    assert kol.bbox()[1][2] == pytest.approx(0.0)                      # Kollision = Fahrbahnoberfläche


def test_reifenstapel_reihe():
    netz, kol, _, _, info, _, _ = bs.bauen("reifenstapel", {"laenge": 9.2})
    assert info["wiederholteile"] == 10                                 # (9,2 − 0,88) / 0,92 ≈ 9 Felder → 10 Stapel
    assert "Weiss" in netz.materialien
    assert netz.bbox()[1][2] == pytest.approx(0.9)


def test_budget_dreiecke():
    for a, p, grenze in [("leitplanke", {"laenge": 20}, 200), ("betonwand", {"laenge": 20}, 600),
                         ("bordstein", {"laenge": 20}, 150), ("fahrbahnband", {"laenge": 32}, 120),
                         ("reifenstapel", {"laenge": 10}, 5000)]:
        netz, kol, *_ = bs.bauen(a, p)
        assert netz.dreiecke() < grenze, a
        assert kol.dreiecke() <= 20


def test_profil_zug_polylinie_mit_rundung():
    p = {"pfad": "punkte", "punkte": [[0, 0, 0], [10, 0, 0], [10, 0, -10]], "rundung": 2.0,
         "profil": [[-0.5, 0], [0.5, 0], [0.5, 0.3], [-0.5, 0.3]]}
    netz, _, anker, _, info, _, _ = bs.bauen("profil_zug", p)
    assert 17 < info["laenge_m"] < 20
    assert len(netz.verts) > 8                                          # Rundung erzeugt Zwischenringe
    with pytest.raises(ValueError):
        bs.bauen("profil_zug", {"profil": [[0, 0], [1, 0]]})


# ---------- Blender ----------
@mit_blender
@pytest.mark.parametrize("art,param", [
    ("leitplanke", {"laenge": 12.0}),
    ("betonwand", {"pfad": "bogen", "radius": 15.0, "winkel": 60.0}),
    ("bordstein", {"laenge": 6.0, "typ": "hoch"}),
    ("reifenstapel", {"laenge": 5.0}),
    ("fahrbahnband", {"laenge": 16.0}),
    ("profil_zug", {"laenge": 4.0}),
])
def test_glb_entsteht(tmp_path, art, param):
    glb = tmp_path / f"{art}.glb"
    e = blender.baustein(art, param, glb)
    assert glb.exists() and e["dreiecke"] > 0
    namen = [o["name"] for o in e["objekte"]]
    assert len(namen) == 2 and namen[1] == namen[0] + "-colonly" and e["objekte"][1]["kollision"]
    assert e["dreiecke_kollision"] <= 100
    j = glb_json(glb)
    knoten = {n["name"]: n for n in j["nodes"]}
    assert namen[1] in knoten and knoten[namen[1]]["extras"]["knetomati"]["kollision"] is True
    assert knoten[namen[0]]["extras"]["knetomati"]["baustein"] == art
    # UV auf der Optik, nicht auf der Kollisionsform nötig
    sicht = [m for m in j["meshes"] if m["name"] == namen[0]][0]
    assert all("TEXCOORD_0" in pr["attributes"] for pr in sicht["primitives"])


@mit_blender
def test_masse_und_materialien_in_glb(tmp_path):
    e = blender.baustein("betonwand", {"laenge": 8.0}, tmp_path / "b.glb")
    assert e["masse_m"] == pytest.approx([8.0, 1.0, 0.6], abs=1e-3)
    assert e["objekte"][0]["materialien"] == ["Concrete", "Warnrot", "Weiss"]
    e = blender.baustein("fahrbahnband", {"laenge": 20.0, "breite": 7.0}, tmp_path / "f.glb")
    assert e["masse_m"][0] == pytest.approx(20.0, abs=1e-3) and e["masse_m"][2] == pytest.approx(7.0, abs=1e-3)
    assert e["anker"]["ende"][0] == pytest.approx(20.0, abs=1e-3)
    # Kollisionsform höher als die Optik
    e = blender.baustein("leitplanke", {"laenge": 8.0}, tmp_path / "l.glb")
    assert e["masse_m"][1] == pytest.approx(0.85, abs=1e-3)


@mit_blender
def test_vorschaubilder_ohne_kollision(tmp_path):
    e = blender.baustein("leitplanke", {"laenge": 8.0, "kollision": False}, tmp_path / "l.glb")
    assert [o["name"] for o in e["objekte"]] == ["Leitplanke"]
    bilder = blender.vorschau(tmp_path / "l.glb", tmp_path / "v", (30,))
    assert bilder and bilder[0].exists()
