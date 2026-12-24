"""Fahrzeuge (BG4): Räder an KI-Fahrzeugen (Vorschlag aus der Form), Anker-Knoten, Ziel Three.js,
Grenzschutz beim Reduzieren (zweifarbiger Würfel)."""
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

from core.dienste import baugruppen, glb_geometrie, projekte  # noqa: E402
from core.motoren import blender  # noqa: E402
import _grenzschutz as gs  # noqa: E402

HAT_BLENDER = bool(blender.blender_bin())
braucht_blender = pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")


# ---------------------------------------------------------------------------
# Hilfen: GLB aus Dreiecken schreiben / lesen
# ---------------------------------------------------------------------------
def glb_schreiben(pfad: Path, gruppen: list[tuple[np.ndarray, str | None, np.ndarray | None]]) -> Path:
    """gruppen: [(Dreiecke (n,3,3), Materialname|None, Farben (n,3,3) linear|None)] -> GLB, je Gruppe ein Primitive."""
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "Netz"}],
         "meshes": [{"primitives": []}], "buffers": [], "bufferViews": [], "accessors": [], "materials": []}
    bin_ = b""

    def anhaengen(arr, typ, comp=5126, minmax=False):
        nonlocal bin_
        daten = arr.astype(np.float32 if comp == 5126 else np.uint32).tobytes()
        j["bufferViews"].append({"buffer": 0, "byteOffset": len(bin_), "byteLength": len(daten)})
        acc = {"bufferView": len(j["bufferViews"]) - 1, "componentType": comp, "count": len(arr), "type": typ}
        if minmax:
            acc["min"] = arr.min(0).tolist()
            acc["max"] = arr.max(0).tolist()
        j["accessors"].append(acc)
        bin_ += daten + b"\x00" * (-len(daten) % 4)
        return len(j["accessors"]) - 1

    for tris, mat, farben in gruppen:
        pos = tris.reshape(-1, 3)
        prim = {"attributes": {"POSITION": anhaengen(pos, "VEC3", minmax=True)},
                "indices": anhaengen(np.arange(len(pos)), "SCALAR", 5125)}
        if farben is not None:
            prim["attributes"]["COLOR_0"] = anhaengen(farben.reshape(-1, 3), "VEC3")
        if mat:
            farbe = {"Lack": [0.6, 0.03, 0.02, 1], "Dach": [0.8, 0.75, 0.6, 1]}.get(mat, [0.5, 0.5, 0.5, 1])
            j["materials"].append({"name": mat, "pbrMetallicRoughness": {"baseColorFactor": farbe}})
            prim["material"] = len(j["materials"]) - 1
        j["meshes"][0]["primitives"].append(prim)
    if not j["materials"]:
        del j["materials"]
    j["buffers"] = [{"byteLength": len(bin_)}]
    jb = json.dumps(j).encode()
    jb += b" " * (-len(jb) % 4)
    gesamt = 12 + 8 + len(jb) + 8 + len(bin_)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, gesamt) + struct.pack("<II", len(jb), 0x4E4F534A) + jb
                     + struct.pack("<II", len(bin_), 0x004E4942) + bin_)
    return pfad


def dreiecke_je_material(pfad: Path) -> list[tuple[np.ndarray, str]]:
    j, bin_ = glb_geometrie._chunks(Path(pfad))
    out = []
    for mi, M in glb_geometrie._welt(j):
        for prim in j["meshes"][mi]["primitives"]:
            pos = glb_geometrie._accessor(j, bin_, prim["attributes"]["POSITION"]).astype(float)
            pos = pos @ M[:3, :3].T + M[:3, 3]
            idx = glb_geometrie._accessor(j, bin_, prim["indices"]).reshape(-1, 3).astype(int)
            name = j["materials"][prim["material"]]["name"] if "material" in prim else None
            out.append((pos[idx], name))
    return out


def gitter_wuerfel(n=40, kante=2.0) -> np.ndarray:
    """Würfel aus 6 × n × n Quadraten (je zwei Dreiecke), nach außen gewunden."""
    tris = []
    t = np.linspace(-kante / 2, kante / 2, n + 1)
    for achse in range(3):
        for s in (-1.0, 1.0):
            u_ax, v_ax = [a for a in range(3) if a != achse]
            for i in range(n):
                for k in range(n):
                    q = []
                    for (a, b) in ((i, k), (i + 1, k), (i + 1, k + 1), (i, k + 1)):
                        p = [0.0, 0.0, 0.0]
                        p[achse], p[u_ax], p[v_ax] = s * kante / 2, t[a], t[b]
                        q.append(p)
                    if (s > 0) == (achse == 1):   # Windung je Seite so, dass die Normale nach außen zeigt
                        q = q[::-1]
                    tris += [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]
    return np.array(tris)


def seite_a(c: np.ndarray) -> np.ndarray:
    """Wellige Farbgrenze über den Würfel: Farbe A, wo x < 0,3·sin(2,5·z) + 0,2·y."""
    return c[:, 0] < 0.3 * np.sin(2.5 * c[:, 2]) + 0.2 * c[:, 1]


def _fehlflaeche(tris: np.ndarray, ist_a: np.ndarray, ref_c: np.ndarray, ref_a: np.ndarray) -> float:
    """Flächenanteil (%), dessen Bereich nicht zum Original an derselben Stelle passt (nächste Original-Flächenmitte)."""
    c = tris.mean(1)
    fl = 0.5 * np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
    falsch = 0.0
    for i0 in range(0, len(c), 500):
        d = ((c[i0:i0 + 500, None, :] - ref_c[None, :, :]) ** 2).sum(2)
        naechst = d.argmin(1)
        falsch += fl[i0:i0 + 500][ref_a[naechst] != ist_a[i0:i0 + 500]].sum()
    return 100.0 * falsch / fl.sum()


# ---------------------------------------------------------------------------
# Grenzschutz – reine Logik
# ---------------------------------------------------------------------------
def test_grenzschutz_nachbarn_grenzpunkte_und_budget():
    # zwei Dreiecke an einer Kante (Kante 1), dazu ein drittes an Kante 4
    kante = np.array([0, 1, 2, 1, 3, 4, 4, 5, 6])
    flaeche = np.array([0, 0, 0, 1, 1, 1, 2, 2, 2])
    nb = gs.nachbarn_aus_kanten(kante, flaeche, 3)
    assert set(nb[1][nb[1] >= 0]) == {0, 2} and list(nb[0][nb[0] >= 0]) == [1]
    vertex = np.array([0, 1, 2, 2, 1, 3, 3, 1, 4])
    gp = gs.grenzpunkte(flaeche, vertex, np.array([0, 0, 1]), 5)
    assert gp.tolist() == [False, True, False, True, False]   # Punkte der gemeinsamen Kante von Fläche 1 und 2
    assert gs.budget(1000, 250) and not gs.budget(1000, 251)
    # Glätten: eine einzelne andersfarbige Fläche mit drei gleichen Nachbarn wechselt
    nb = np.array([[1, 2, 3], [0, -1, -1], [0, -1, -1], [0, -1, -1]])
    assert gs.glaetten(np.array([5, 1, 1, 1]), nb).tolist() == [1, 1, 1, 1]


# ---------------------------------------------------------------------------
# Grenzschutz in Blender: zweifarbiger Würfel
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def wuerfel_glbs(tmp_path_factory):
    d = tmp_path_factory.mktemp("wuerfel")
    tris = gitter_wuerfel()
    a = seite_a(tris.mean(1))
    zwei_mat = glb_schreiben(d / "zwei_materialien.glb", [(tris[a], "Lack", None), (tris[~a], "Dach", None)])
    farben = np.where(a[:, None, None], np.array([0.8, 0.05, 0.03]), np.array([0.9, 0.85, 0.7]))
    farben = np.broadcast_to(farben, tris.shape).copy()
    vfarbe = glb_schreiben(d / "vertexfarben.glb", [(tris, None, farben)])
    return d, tris, a, zwei_mat, vfarbe


@braucht_blender
def test_reduzieren_schuetzt_materialgrenzen(wuerfel_glbs):
    d, tris, a, zwei_mat, _ = wuerfel_glbs
    ref_c = tris.mean(1)
    ergebnisse = {}
    for schutz in (False, True):
        aus = d / f"mat_{schutz}.glb"
        e = blender.reduzieren(zwei_mat, aus, 1000, grenzschutz=schutz)
        teile = dreiecke_je_material(aus)
        alle = np.concatenate([t for t, _ in teile])
        ist_a = np.concatenate([np.full(len(t), n == "Lack") for t, n in teile])
        ergebnisse[schutz] = (_fehlflaeche(alle, ist_a, ref_c, a), e)
    fehl_ohne, _ = ergebnisse[False]
    fehl_mit, e = ergebnisse[True]
    assert e["grenzschutz"][0]["art"] == "material" and e["grenzschutz"][0]["punkte"] > 50
    assert e["dreiecke"] <= 1000 * 1.05 and not e["grenzschutz_aufgegeben"]
    assert fehl_mit < 0.05 and fehl_ohne > 5 * max(fehl_mit, 0.02), (fehl_ohne, fehl_mit)


@braucht_blender
def test_reduzieren_schuetzt_farbgrenzen(wuerfel_glbs):
    d, tris, a, _, vfarbe = wuerfel_glbs
    ref_c = tris.mean(1)
    fehl = {}
    for schutz in (False, True):
        aus = d / f"farbe_{schutz}.glb"
        e = blender.reduzieren(vfarbe, aus, 1000, grenzschutz=schutz)
        t, f = glb_geometrie.dreiecke_mit_farben(aus)
        rot = f.mean(1)[:, 1] < 0.45          # Farbe A (rot) hat wenig Grün
        fehl[schutz] = _fehlflaeche(t, rot, ref_c, a)
    assert e["grenzschutz"][0]["art"] == "farbe" and e["grenzschutz"][0]["bereiche"] == 2
    assert fehl[True] < 0.5 * fehl[False], fehl


# ---------------------------------------------------------------------------
# Räder an KI-Fahrzeugen
# ---------------------------------------------------------------------------
def rad_dreiecke(mitte_l, radius, q_mitte, breite, l_achse=2, q_achse=0, seg=24, ringe=6):
    """Rad als Ring (Lauffläche) in Dateiachsen, Y oben: Achse entlang q_achse, Lage entlang l_achse."""
    tris = []
    for i in range(seg):
        w0, w1 = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg
        for k in range(ringe):
            q0 = q_mitte - breite / 2 + breite * k / ringe
            q1 = q_mitte - breite / 2 + breite * (k + 1) / ringe

            def p(w, q):
                v = [0.0, 0.0, 0.0]
                v[l_achse] = mitte_l + radius * math.cos(w)
                v[1] = radius + radius * math.sin(w)
                v[q_achse] = q
                return v
            tris += [[p(w0, q0), p(w1, q0), p(w1, q1)], [p(w0, q0), p(w1, q1), p(w0, q1)]]
    return np.array(tris)


def kasten(mn, mx):
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    e = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4),
         (1, 5, 7), (1, 7, 3)]
    return np.array([[e[i] for i in t] for t in f])


def test_raeder_vorschlag_auto_vier_raeder(tmp_path):
    # Auto: vorne −Z, Radstand 2,6 m, Spur 1,5 m, Rad Ø 0,64 m; Karosserie schwebt darüber
    teile = [kasten((-0.9, 0.35, -2.2), (0.9, 1.4, 2.2))]
    for z in (-1.3, 1.3):
        for x in (-0.75, 0.75):
            teile.append(rad_dreiecke(z, 0.32, x, 0.22, l_achse=2, q_achse=0))
    glb = glb_schreiben(tmp_path / "auto.glb", [(np.concatenate(teile), None, None)])
    v = baugruppen.fahrzeug_raeder_vorschlag(glb, {"vorne": "-z"})
    namen = {r["name"]: r for r in v["raeder"]}
    assert set(namen) == {"Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"}
    assert v["achsen"]["laengsachse"] == "z" and v["achsen"]["radstand"] == pytest.approx(2.6, abs=0.03)
    assert v["achsen"]["spur"] == pytest.approx(1.5, abs=0.03)
    fl = namen["Wheel_FL"]
    assert fl["mitte"] == pytest.approx([-0.75, 0.32, -1.3], abs=0.02)   # vorne links: −Z, links = −X
    assert fl["durchmesser"] == pytest.approx(0.64, abs=0.03) and fl["seite"] == "links"
    assert namen["Wheel_RR"]["mitte"][0] > 0 and namen["Wheel_RR"]["mitte"][2] > 0
    spec = baugruppen.normalisieren(v["teile"])
    rad = next(t for t in spec if t["name"] == "Wheel_FL")
    assert rad["baustein"] == "rad" and rad["beweglich"]["art"] == "drehen" and rad["beweglich"]["achse"] == [1, 0, 0]
    assert rad["ersetzt"][0]["art"] == "zylinderschale" and rad["ersetzt"][0]["achse"] == "x"
    assert rad["rad"]["durchmesser"] == pytest.approx(0.64, abs=0.03) and rad["drehung"] == [0, 0, 0]
    # Vorgaben haben Vorrang
    v2 = baugruppen.fahrzeug_raeder_vorschlag(glb, {"vorne": "-z", "durchmesser": 0.7, "radstand": 2.5})
    assert all(r["durchmesser"] == 0.7 for r in v2["raeder"]) and v2["achsen"]["radstand"] == pytest.approx(2.5)


def test_raeder_vorschlag_zweirad_laengs_x_mit_staender(tmp_path):
    # Zweirad entlang X (wie das E-Motorrad), Ständer in der Mitte, Vorderrad schwebt 2 cm
    vorne = rad_dreiecke(0.8, 0.29, 0.0, 0.2, l_achse=0, q_achse=2)
    vorne[..., 1] += 0.02
    teile = [kasten((-1.0, 0.4, -0.3), (1.0, 1.0, 0.3)), rad_dreiecke(-0.8, 0.29, 0.0, 0.25, l_achse=0, q_achse=2),
             vorne, kasten((-0.02, 0.0, 0.1), (0.02, 0.45, 0.13))]
    glb = glb_schreiben(tmp_path / "rad2.glb", [(np.concatenate(teile), None, None)])
    v = baugruppen.fahrzeug_raeder_vorschlag(glb, {"vorne": "+x"})
    assert [r["name"] for r in sorted(v["raeder"], key=lambda r: r["name"])] == ["Wheel_F", "Wheel_R"]
    assert v["achsen"]["zweirad"] and v["achsen"]["laengsachse"] == "x" and v["achsen"]["querachse"] == "z"
    f = next(r for r in v["raeder"] if r["name"] == "Wheel_F")
    assert f["mitte"][0] == pytest.approx(0.8, abs=0.03) and f["schwebt_m"] == pytest.approx(0.02, abs=0.006)
    assert any("Ständer" in h for h in v["hinweise"]) and any("vorne = −Z" in h for h in v["hinweise"])
    teil = next(t for t in v["teile"] if t["name"] == "Wheel_F")
    assert teil["drehung"] == [0, -90, 0] and teil["beweglich"]["achse"] == [0, 0, 1]
    assert teil["position"][1] == pytest.approx(f["durchmesser"] / 2, abs=1e-3)   # steht auf dem Boden


# ---------------------------------------------------------------------------
# Anker-Knoten und Ziel Three.js
# ---------------------------------------------------------------------------
def test_anker_teil_normalisieren_und_exportziel():
    spec = baugruppen.normalisieren([{"name": "Rumpf", "art": "ki"},
                                     {"name": "Anker Auspuff", "art": "anker", "anker_art": "auspuff",
                                      "position": [0, 0.3, 2.1], "kollision": "einfach", "material": "Steel"}])
    a = spec[1]
    assert a["name"] == "Anker_Auspuff" and a["eltern"] == "Rumpf" and a["anker_art"] == "auspuff"
    assert a["kollision"] is None and a["material"] is None
    with pytest.raises(ValueError, match="Anker"):
        baugruppen.normalisieren([{"name": "A", "art": "anker", "baustein": "rad"}])
    p_web = projekte.anlegen("Web", "web")["id"]
    p_godot = projekte.anlegen("Godot", "godot")["id"]
    assert baugruppen.exportziel(p_web) == "threejs" and baugruppen.exportziel(p_godot) == "godot"
    assert baugruppen.exportziel(None) == "godot"


def _knoten(pfad) -> dict:
    from core.dienste import glb
    j = glb._json_chunk(Path(pfad))
    nodes = j["nodes"]
    eltern = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    return {n["name"]: (n, nodes[eltern[i]]["name"] if i in eltern else None) for i, n in enumerate(nodes)}


@braucht_blender
@pytest.mark.parametrize("ziel", ["godot", "threejs"])
def test_zusammenbauen_anker_und_ziel(tmp_path, ziel):
    rumpf = glb_schreiben(tmp_path / "rumpf.glb", [(kasten((-1, 0.3, -2), (1, 1.3, 2)), "Lack", None)])
    rad = tmp_path / "rad.glb"
    blender.baustein("rad", {"durchmesser": 0.6, "breite": 0.2, "seite": "links"}, rad)
    erg = blender.zusammenbauen([
        {"name": "Karosserie", "glb": rumpf, "art": "ki", "kollision": "einfach"},
        {"name": "Wheel_FL", "glb": rad, "art": "prozedural", "baustein": "rad", "position": [-0.8, 0.3, -1.3],
         "eltern": "Karosserie", "beweglich": {"art": "drehen", "achse": [1, 0, 0], "punkt": [-0.8, 0.3, -1.3]},
         "kollision": "genau", "rad": {"durchmesser": 0.6}},
        {"name": "Anker_Kamera_Fahrer", "art": "anker", "anker_art": "kamera", "position": [-0.4, 1.2, -0.2],
         "eltern": "Karosserie"},
    ], tmp_path / f"auto_{ziel}.glb", wurzel="Auto", ziel=ziel)
    assert erg["ziel"] == ziel and [t["dreiecke"] for t in erg["teile"]][2] == 0
    k = _knoten(tmp_path / f"auto_{ziel}.glb")
    anker, eltern = k["Anker_Kamera_Fahrer"]
    assert eltern == "Karosserie" and "mesh" not in anker
    assert anker["translation"] == pytest.approx([-0.4, 1.2, -0.2], abs=1e-5)
    assert anker["extras"]["knetomati"]["art"] == "anker" and anker["extras"]["knetomati"]["anker_art"] == "kamera"
    assert k["Wheel_FL"][1] == "Wheel_FL_Gelenk" and k["Wheel_FL"][0]["extras"]["knetomati"]["rad"]["durchmesser"] == 0.6
    assert k["Auto"][0]["extras"]["knetomati"]["ziel"] == ziel
    if ziel == "godot":
        assert "Karosserie_Kollision-convcolonly" in k and "Wheel_FL_Kollision-colonly" in k
    else:
        box, e = k["Karosserie_Kollision"]
        assert e == "Karosserie" and "mesh" not in box
        assert box["extras"]["knetomati"]["form"] == "box"
        assert box["extras"]["knetomati"]["groesse"] == pytest.approx([2, 1, 4], abs=1e-4)
        assert box["translation"] == pytest.approx([0, 0.8, 0], abs=1e-4)
        netz = k["Wheel_FL_Kollision"][0]
        assert "mesh" not in netz and netz["extras"]["knetomati"] == {"kollision_fuer": "Wheel_FL", "form": "netz",
                                                                       "netz": "Wheel_FL"}
        assert not any("colonly" in n for n in k)
