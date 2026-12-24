"""Gehäuse-Bausteine (werkzeuge/blender/bausteine_gehaeuse.py): schaltschrank.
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

mit_blender = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")

ALT = {"breite": 0.75, "hoehe": 1.25, "tiefe": 0.40, "kanal_offen": True, "kabel_abgerissen": True,
       "tuer_winkel": 3.5, "tuer_verzug": 1.0, "scharnier_oben_kaputt": True, "dach_ecke": 0.03,
       "dach_ueberstand_vorn": 0.075,
       "dellen": [{"flaeche": "seite", "u": 0.35, "v": 0.3, "tiefe": 0.05},
                  {"flaeche": "tuer", "u": 0.3, "v": 0.45, "tiefe": 0.02}],
       "einschuesse": [{"flaeche": "tuer", "u": 0.7, "v": 0.58}, {"flaeche": "seite", "u": 0.72, "v": 0.62}],
       "abnutzung": 0.9, "seed": 3, "rost": 20, "abplatzer": 18, "laeufer": 7, "schmutzkante": 0.1}


def glb_json(pfad: Path) -> dict:
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


def masse_datei(netz):
    """Maße und Grenzen in Dateiachsen (Y oben, Front −Z)."""
    V = [bs.aus(v, "+Y", runden=6) for v in netz.verts]
    mn = [min(v[i] for v in V) for i in range(3)]
    mx = [max(v[i] for v in V) for i in range(3)]
    return [mx[i] - mn[i] for i in range(3)], mn, mx


def test_registriert_und_fehler():
    assert "schaltschrank" in bs.STANDARD and "schaltschrank" in bs.BAUER and "schaltschrank" in bs.URSPRUNG
    with pytest.raises(ValueError, match="unbekannte"):
        bs.bauen("schaltschrank", {"farbe": 1})
    with pytest.raises(ValueError, match="kabelkanal"):
        bs.bauen("schaltschrank", {"kabelkanal": "oben"})
    with pytest.raises(ValueError, match="Maße"):
        bs.bauen("schaltschrank", {"hoehe": 0.3})
    with pytest.raises(ValueError, match="einschuesse"):
        bs.bauen("schaltschrank", {"einschuesse": [{"flaeche": "boden"}]})
    with pytest.raises(ValueError, match="dellen"):
        bs.bauen("schaltschrank", {"dellen": [{"flaeche": "dach"}]})


@pytest.mark.parametrize("par", [{}, ALT, {**ALT, "kabelkanal": "-x"}, {**ALT, "kabelkanal": "keine"}])
def test_huelle_genau_und_ursprung(par):
    netz, kol, anker, richtung, info, hinweise, p = bs.bauen("schaltschrank", par)
    m, mn, mx = masse_datei(netz)
    assert m == pytest.approx([0.75, 1.25, 0.40], abs=1e-6)
    assert mn[1] == pytest.approx(0.0, abs=1e-9)                       # Ursprung unten
    assert (mn[0] + mx[0]) / 2 == pytest.approx(0.0, abs=1e-6)         # mittig in X
    assert (mn[2] + mx[2]) / 2 == pytest.approx(0.0, abs=1e-6)         # mittig in Z
    assert kol is None and netz.dreiecke() <= 1200


def test_kanal_seite_und_tuer():
    netz, _, anker, richtung, info, _, _ = bs.bauen("schaltschrank", ALT)
    # Kanal auf +X, beim Spiegeln auf −X; Türgriff liegt auf der Kanalseite (Anschlag gegenüber)
    assert bs.aus(anker["kanal_unten"])[0] > 0.25 and bs.aus(anker["tuer_griff"])[0] > 0
    n2, _, a2, *_ = bs.bauen("schaltschrank", {**ALT, "kabelkanal": "-x"})
    assert bs.aus(a2["kanal_unten"])[0] < -0.25 and bs.aus(a2["tuer_griff"])[0] < 0
    # Tür einen Spalt offen, Kabel hängt, Leuchte vorn
    assert info["tuer_winkel_grad"] == pytest.approx(3.5) and info["tuer_spalt_m"] > 0.03
    assert bs.aus(richtung["leuchte"]) == pytest.approx([0, 0, -1])
    assert "kabel_ende" in anker and info["dellen"] == 2
    assert {"Steel", "SteelDark", "Rust", "Hazard", "Grime", "LightWarm"} == set(netz.materialien)


def test_tuerwinkel_wird_auf_huelle_begrenzt():
    netz, _, _, _, info, hinweise, _ = bs.bauen("schaltschrank", {"tuer_winkel": 30})
    m, mn, mx = masse_datei(netz)
    assert mn[2] >= -0.2 - 1e-6 and m[2] == pytest.approx(0.4, abs=1e-6)
    assert 0 < info["tuer_winkel_grad"] < 30 and any("begrenzt" in h for h in hinweise)


def test_dellen_druecken_nach_innen():
    ohne, *_ = bs.bauen("schaltschrank", {**ALT, "dellen": []})
    mit, *_ = bs.bauen("schaltschrank", ALT)
    V0 = [bs.aus(v, runden=6) for v in ohne.verts]
    V1 = [bs.aus(v, runden=6) for v in mit.verts]
    # erste Ecken (Korpus) gleich viele; die Delle der Seite (−X) liegt weiter innen
    d = [(i, V1[i][0] - V0[i][0]) for i in range(48) if abs(V1[i][0] - V0[i][0]) > 1e-9]
    assert len(d) == 1 and d[0][1] == pytest.approx(0.05)


def test_alterung_vertexfarbe_und_normalen_soll():
    netz, *_ = bs.bauen("schaltschrank", ALT)
    assert len(netz.farben) == len(netz.verts)
    werte = [c[0] for c in netz.farben]
    assert min(werte) < 0.5 and max(werte) <= 1.0
    # Leuchte bleibt hell
    i_l = netz.materialien.index("LightWarm")
    assert all(netz.farben[i][0] == 1.0 for idx, m, _ in netz.faces if m == i_l for i in idx)
    # jedes Abziehbild hat eine Soll-Normale; die Fläche zeigt (Newell) in diese Richtung
    assert len(netz.normalen_soll) > 50
    for fi, n in netz.normalen_soll.items():
        P = [netz.verts[i] for i in netz.faces[fi][0]]
        nn = [0.0, 0.0, 0.0]
        for k in range(len(P)):
            a, b = P[k], P[(k + 1) % len(P)]
            nn[0] += (a[1] - b[1]) * (a[2] + b[2])
            nn[1] += (a[2] - b[2]) * (a[0] + b[0])
            nn[2] += (a[0] - b[0]) * (a[1] + b[1])
        assert sum(x * y for x, y in zip(nn, n)) > 0
    # ohne Alterung keine Vertexfarbe, wenn keine Abziehbilder mit Farbwerten
    sauber, *_ = bs.bauen("schaltschrank", {})
    assert not getattr(sauber, "farben", None)


def test_kollision_auf_wunsch():
    _, kol, *_ = bs.bauen("schaltschrank", {"kollision": True})
    assert kol is not None and kol.name.endswith("-convcolonly") and 0 < kol.dreiecke() <= 40


@mit_blender
def test_schaltschrank_glb(tmp_path):
    werte = {"LightWarm": {"farbe": "#ffd9a0", "emission": "#ffd9a0", "staerke": 3.0}}
    e = blender.baustein("schaltschrank", {**ALT, "name": "Kasten", "material_werte": werte}, tmp_path / "k.glb")
    assert e["masse_m"] == pytest.approx([0.75, 1.25, 0.40], abs=1e-4)
    j = glb_json(tmp_path / "k.glb")
    namen = [n.get("name") for n in j["nodes"]]
    assert namen == ["Kasten"]
    mats = {m["name"]: m for m in j["materials"]}
    assert set(mats) == {"Steel", "SteelDark", "Rust", "Hazard", "Grime", "LightWarm"}
    assert mats["LightWarm"].get("emissiveFactor")
    mesh = j["meshes"][j["nodes"][0]["mesh"]]
    assert all("COLOR_0" in pr["attributes"] for pr in mesh["primitives"])
    netz, *_ = bs.bauen("schaltschrank", {**ALT, "name": "Kasten"})
    assert e["dreiecke"] == netz.dreiecke()
    # Abziehbilder sind einseitig: nach dem Export müssen sie nach außen zeigen
    import numpy as np
    from core.dienste import glb_geometrie as gg
    jj, b = gg._chunks(tmp_path / "k.glb")
    tris, N = [], []
    for ni, M in gg._welt(jj):
        for pr in jj["meshes"][jj["nodes"][ni]["mesh"]]["primitives"]:
            pos = gg._accessor(jj, b, pr["attributes"]["POSITION"])
            pos = (np.c_[pos, np.ones(len(pos))] @ M.T)[:, :3]
            t = pos[gg._accessor(jj, b, pr["indices"]).reshape(-1, 3)]
            tris.append(t)
            nn = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            N.append(nn / np.maximum(np.linalg.norm(nn, axis=1)[:, None], 1e-12))
    tris, N = np.vstack(tris), np.vstack(N)
    V = np.array(netz.verts)[:, [0, 2, 1]] * np.array([1, 1, -1])        # Blender -> Datei (Y oben)
    falsch = gefunden = 0
    for i, soll in netz.normalen_soll.items():
        P = V[list(netz.faces[i][0])]
        sn = np.array([soll[0], soll[2], -soll[1]])
        # Dreiecke, deren Ecken alle Ecken dieser Fläche sind
        d = np.linalg.norm(tris[:, :, None, :] - P[None, None, :, :], axis=3).min(axis=2)
        k = np.where((d < 1e-4).all(axis=1))[0]
        gefunden += int(len(k) > 0)
        falsch += int(any(N[kk] @ sn < 0 for kk in k))
    assert gefunden == len(netz.normalen_soll)
    assert falsch == 0
    assert math.isclose(e["bbox_min"][1], 0.0, abs_tol=1e-4)


@pytest.mark.parametrize("par", [{}, ALT, {**ALT, "kabelkanal": "-x"}])
def test_koerper_geschlossen(par):
    """Alle Körper außer den Abziehbildern (einseitige Einzelflächen) sind geschlossen: jede Kante genau zweimal."""
    from collections import Counter
    netz, *_ = bs.bauen("schaltschrank", par)
    abz = set(getattr(netz, "normalen_soll", {}))
    c = Counter()
    for fi, (idx, _, _) in enumerate(netz.faces):
        if fi in abz:
            continue
        for k in range(len(idx)):
            e = (idx[k], idx[(k + 1) % len(idx)])
            c[(min(e), max(e))] += 1
    assert all(v == 2 for v in c.values())


def test_dachecke_geknickt_mit_dicke():
    """Die heruntergebogene Dachecke ist eine geschlossene Platte: Ober- und Unterseite senken sich gleich weit ab."""
    netz, *_ = bs.bauen("schaltschrank", ALT)
    V = [bs.aus(v, runden=6) for v in netz.verts]
    ecke = [v for v in V if abs(v[0] + 0.375) < 1e-6 and abs(v[2] + 0.2) < 1e-6]
    ys = sorted(v[1] for v in ecke)
    assert len(ys) == 2                                       # oben und unten, kein loser Punkt
    assert ys[1] == pytest.approx(1.25 - 0.03) and ys[0] == pytest.approx(1.205 - 0.03)
    m, mn, mx = masse_datei(netz)
    assert m == pytest.approx([0.75, 1.25, 0.40], abs=1e-6)
