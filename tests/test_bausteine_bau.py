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


def test_huelle_ohne_innere_punkte():
    """Punkte in einer Fläche oder auf einer Kante sind keine Ecken (sonst einspringende Ecken und Kerben)."""
    pts = []
    for x in (0.0, 0.1):
        pts += [(x, 0.0, 0.0), (x, 1.0, 0.0), (x, 1.0, 1.0), (x, 0.0, 1.0)]
        pts += [(x, 0.5, 0.5), (x, 0.2, 0.6), (x, 0.5, 0.0)]           # innen und auf einer Kante
    P, f = bb.huelle(pts)
    assert len(f) == 6 and all(len(x) == 4 for x in f)
    # Umlauf nach außen bleibt: Normale der Fläche x = 0 zeigt nach −x
    seite = next(x for x in f if all(abs(P[i][0]) < 1e-9 for i in x))
    a, b, c = (P[i] for i in seite[:3])
    n = bs.v_cross(bs.v_sub(b, a), bs.v_sub(c, a))
    assert n[0] < 0
    # Fläche vollständig: Summe der Dreiecksflächen = 1 m² je Seite
    tri = sum(0.5 * bs.v_len(bs.v_cross(bs.v_sub(P[seite[k]], P[seite[0]]), bs.v_sub(P[seite[k + 1]], P[seite[0]])))
              for k in range(1, len(seite) - 1))
    assert abs(tri - 1.0) < 1e-9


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


# ---------- behaelter: Alterung, Details, Kollisionshülle (UM2) ----------
ALT = {"radius": 5.0, "hoehe": 8.0, "baender": [2.5, 5.0], "segmente": 28, "abnutzung": 0.8, "seed": 3,
       "zwischenringe": [1.4], "dellen": [{"winkel": 200, "hoehe": 1.4, "tiefe": 0.06}],
       "stoesse": 3, "niet_abstand": 0.5, "niet_bereiche": [[0, 90]],
       "laeufer": [{"winkel": 40, "hoehe": 2.3, "laenge": 1.0, "breite": 0.3}], "laeufer_zufall": 8,
       "abplatzer": 6, "abplatzer_dach": 4,
       "warnstreifen": [{"flaeche": "sockel", "winkel_von": 10, "winkel_bis": 30}],
       "schilder": [{"winkel": 60, "hoehe": 1.6}], "konsolen": [{"winkel": 70, "hoehe": 2.5, "abstand": 0.2}],
       "stutzen": [{"winkel": 90, "hoehe": 1.0, "durchmesser": 0.5, "laenge": 1.5, "warnung": True}]}


def test_behaelter_standard_unveraendert_ohne_details():
    netz, kol, _, _, info, hinweise, _ = bs.bauen("behaelter", {"radius": 5.0, "hoehe": 8.0, "segmente": 24})
    assert info["dreiecke_details"] == 0 and not hinweise
    assert getattr(netz, "farben", None) is None and not getattr(netz, "normalen_soll", None)
    assert kol.name.endswith("-colonly")


def test_streifen_decken_rechteck_ab():
    polys = bb.streifen_polys(0.0, 2.0, 0.0, 0.3, 0.15, 45.0)
    assert abs(sum(abs(bb._flaeche2(p)) for p, _ in polys) - 0.6) < 1e-9
    nummern = sorted(i for _, i in polys)
    assert nummern == list(range(nummern[0], nummern[-1] + 1))      # lückenlos, abwechselnd zwei Farben
    for p, _ in polys:
        assert all(-1e-9 <= u <= 2.0 + 1e-9 and -1e-9 <= v <= 0.3 + 1e-9 for u, v in p)


def test_behaelter_alterung_details():
    netz, kol, _, _, info, _, pv = bs.bauen("behaelter", ALT)
    assert info["dreiecke_details"] > 150
    # Vertexfarbe für jeden Eckpunkt, dunkler als weiß, aber nie schwarz
    assert len(netz.farben) == len(netz.verts)
    werte = [c[0] for c in netz.farben]
    assert 0.0 < min(werte) < 0.6 and max(werte) <= 1.0 and len({round(w, 3) for w in werte}) > 50
    # Materialien der Details sind Plätze des Behälters
    assert {"Rust", "Hazard", "SteelDark", "Steel", "ConcreteDark", "Grime"} <= set(netz.materialien)
    # jedes Abziehbild liegt knapp vor seiner Facette und zeigt nach außen bzw. oben
    seg, d = 28, math.radians(360 / 28)
    radien = (5.0, info["radius_kragen"], info["radius_sockel"])
    senkrecht = 0
    for i, n in netz.normalen_soll.items():
        idx = netz.faces[i][0]
        assert len(idx) >= 3
        mitte = [sum(netz.verts[j][a] for j in idx) / len(idx) for a in range(3)]
        if abs(n[2]) < 0.5:                    # Mantel, Sockel, Kragen, Stutzen: Normale zeigt von der Achse weg
            assert n[0] * mitte[0] + n[1] * mitte[1] > 0
        elif mitte[2] > info["hoehe_dachrand"]:  # Dach: nach oben (Nietköpfe an der Wand haben schräge Flächen)
            assert n[2] > 0
        if abs(n[2]) > 1e-6:
            continue
        v = netz.verts[idx[0]]
        k = math.floor(math.atan2(v[1], v[0]) % (2 * math.pi) / d)
        nn = (math.cos((k + 0.5) * d), math.sin((k + 0.5) * d))
        if abs(nn[0] * n[0] + nn[1] * n[1] - 1) < 1e-9:          # Abziehbild auf einer Facette des Drehkörpers
            abst = min(abs(nn[0] * v[0] + nn[1] * v[1] - r * math.cos(d / 2)) for r in radien)
            assert 0.005 < abst < 0.0125
            senkrecht += 1
    assert senkrecht > 30
    # Delle: ein Eckpunkt des Zwischenrings liegt innen
    rs = [math.hypot(x, y) for x, y, z in netz.verts if abs(z - 1.4) < 1e-9]
    assert min(rs) == pytest.approx(5.0 - 0.06, abs=1e-6)
    # gleich mit gleichem seed, anders mit anderem
    netz2, *_ = bs.bauen("behaelter", ALT)
    netz3, *_ = bs.bauen("behaelter", {**ALT, "seed": 4})
    assert netz2.verts == netz.verts and netz3.verts != netz.verts


def test_behaelter_kollision_huelle_und_fehler():
    netz, kol, _, _, info, _, _ = bs.bauen("behaelter", {**ALT, "kollision_form": "huelle"})
    assert kol.name.endswith("-convcolonly") and kol.dreiecke() < 250
    # konvex: alle Punkte liegen hinter jeder Fläche (Normale aus der Windung kann innen oder außen zeigen)
    P = kol.verts
    for idx, _, _ in kol.faces:
        a, b, c = (P[i] for i in idx[:3])
        n = bs.v_cross(bs.v_sub(b, a), bs.v_sub(c, a))
        if bs.v_len(n) < 1e-12:
            continue
        s = [bs.v_dot(n, bs.v_sub(q, a)) for q in P]
        assert max(s) < 1e-6 or min(s) > -1e-6
    _, mn, mx = masse(kol)
    assert mx[2] == pytest.approx(info["hoehe_spitze"]) and mn[2] == pytest.approx(0.0)
    with pytest.raises(ValueError, match="Zwischenring"):
        bs.bauen("behaelter", {**ALT, "dellen": [{"winkel": 0, "hoehe": 3.3}]})
    with pytest.raises(ValueError, match="Zwischenring"):
        bs.bauen("behaelter", {**ALT, "zwischenringe": [2.5]})          # liegt im Band
    with pytest.raises(ValueError, match="kollision_form"):
        bs.bauen("behaelter", {**ALT, "kollision_form": "kugel"})


@mit_blender
def test_behaelter_alterung_glb(tmp_path):
    p = {**ALT, "name": "Tank", "kollision_form": "huelle"}
    e = blender.baustein("behaelter", p, tmp_path / "t.glb")
    j = glb_json(tmp_path / "t.glb")
    namen = [n.get("name") for n in j["nodes"]]
    assert "Tank" in namen and "Tank-convcolonly" in namen
    tank = j["meshes"][j["nodes"][namen.index("Tank")]["mesh"]]
    assert all("COLOR_0" in pr["attributes"] for pr in tank["primitives"])
    # Abziehbilder sind einseitig: nach dem Export müssen sie nach außen zeigen
    import numpy as np
    from core.dienste import glb_geometrie as gg
    jj, b = gg._chunks(tmp_path / "t.glb")
    T, N = [], []
    for ni, M in gg._welt(jj):
        if jj["nodes"][ni].get("name") != "Tank":
            continue
        for pr in jj["meshes"][jj["nodes"][ni]["mesh"]]["primitives"]:
            pos = gg._accessor(jj, b, pr["attributes"]["POSITION"])
            pos = (np.c_[pos, np.ones(len(pos))] @ M.T)[:, :3]
            t = pos[gg._accessor(jj, b, pr["indices"]).reshape(-1, 3)]
            T.append(t.mean(1))
            nn = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            N.append(nn / np.linalg.norm(nn, axis=1)[:, None])
    T, N = np.vstack(T), np.vstack(N)
    netz, *_ = bs.bauen("behaelter", p)
    V = np.array(netz.verts)
    falsch = 0
    for i, soll in netz.normalen_soll.items():
        q = V[list(netz.faces[i][0])]
        c = q.mean(0)
        c = np.array([c[0], c[2], -c[1]])                      # Blender -> Datei (Y oben)
        sn = np.array([soll[0], soll[2], -soll[1]])
        k = np.linalg.norm(T - c, axis=1).argmin()
        falsch += int(N[k] @ sn < 0)
    assert falsch == 0
    assert e["dreiecke"] == netz.dreiecke()
