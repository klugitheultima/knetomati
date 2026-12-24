"""Baugruppen – Teile trennen: Regel-Logik (ohne Blender) und Blender-Lauf mit synthetischen GLBs
(Zylinder mit angeklebter „Treppe“, Würfel mit „Tür“)."""
import json
import math
import struct
from pathlib import Path

import numpy as np
import pytest

from core.motoren import blender
from werkzeuge.blender import _farben as fb
from werkzeuge.blender import _trennen as tr

BLENDER = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")
GRAU, DUNKEL, ROT = "#9a9a9a", "#202020", "#c02020"


# ---------------------------------------------------------------------------
# GLB schreiben / lesen
# ---------------------------------------------------------------------------
def _glb_schreiben(pfad: Path, pos, tris, farben_hex) -> Path:
    """GLB aus Dreiecken; Farbe je Eckpunkt (Hex), Vertexfarbe COLOR_0 linear."""
    pos = np.asarray(pos, dtype="<f4")
    col = np.array([fb.srgb_zu_linear(fb.hex_zu_srgb(h)) for h in farben_hex], dtype="<f4")
    idx = np.asarray(tris, dtype="<u4").reshape(-1)
    pb, cb, ib = pos.tobytes(), col.tobytes(), idx.tobytes()
    blob = pb + cb + ib
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "COLOR_0": 1}, "indices": 2}]}],
         "buffers": [{"byteLength": len(blob)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pb)},
                         {"buffer": 0, "byteOffset": len(pb), "byteLength": len(cb)},
                         {"buffer": 0, "byteOffset": len(pb) + len(cb), "byteLength": len(ib)}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(pos), "type": "VEC3",
                        "min": pos.min(0).tolist(), "max": pos.max(0).tolist()},
                       {"bufferView": 1, "componentType": 5126, "count": len(pos), "type": "VEC3"},
                       {"bufferView": 2, "componentType": 5125, "count": len(idx), "type": "SCALAR"}]}
    jb = json.dumps(j).encode()
    jb += b" " * (-len(jb) % 4)
    blob += b"\0" * (-len(blob) % 4)
    gesamt = 12 + 8 + len(jb) + 8 + len(blob)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, gesamt) + struct.pack("<II", len(jb), 0x4E4F534A) + jb
                     + struct.pack("<II", len(blob), 0x004E4942) + blob)
    return pfad


def _accessor(raw, j, bin0, i):
    acc = j["accessors"][i]
    bv = j["bufferViews"][acc["bufferView"]]
    dt = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[acc["componentType"]]
    k = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    a = np.frombuffer(raw, dt, acc["count"] * k, bin0 + bv.get("byteOffset", 0) + acc.get("byteOffset", 0))
    a = a.reshape(-1, k) if k > 1 else a
    if acc.get("normalized"):
        a = a.astype(np.float64) / {5123: 65535.0, 5121: 255.0}[acc["componentType"]]
    return a


def _glb_lesen(pfad: Path) -> dict:
    """Weltpositionen der Dreiecke (N×3×3), Farbe je Dreieck (sRGB 0..1 oder None), Knoten (erster)."""
    raw = Path(pfad).read_bytes()
    jl = struct.unpack_from("<I", raw, 12)[0]
    j = json.loads(raw[20:20 + jl])
    bin0 = 20 + jl + 8
    tris, farben = [], []
    knoten = next(n for n in j["nodes"] if "mesh" in n)
    t = np.asarray(knoten.get("translation", [0, 0, 0]), float)
    for prim in j["meshes"][knoten["mesh"]]["primitives"]:
        pos = _accessor(raw, j, bin0, prim["attributes"]["POSITION"]).astype(float) + t
        ind = _accessor(raw, j, bin0, prim["indices"]).reshape(-1, 3)
        tris.append(pos[ind])
        if "COLOR_0" in prim["attributes"]:
            c = _accessor(raw, j, bin0, prim["attributes"]["COLOR_0"])[:, :3].astype(float)
            farben.append(fb.linear_zu_srgb(c[ind].mean(1)))
    return {"tris": np.concatenate(tris), "farben": np.concatenate(farben) if farben else None, "knoten": knoten}


def _kanten(tris: np.ndarray) -> dict:
    """Offene Kanten, nicht-mannigfaltige Kanten und falsch gewickelte Kanten (gerichtet doppelt)."""
    q = np.round(tris.reshape(-1, 3) / 1e-4).astype(np.int64)
    _, nr = np.unique(q, axis=0, return_inverse=True)
    nr = nr.reshape(-1, 3)
    gerichtet = {}
    for a, b, c in nr:
        for x, y in ((a, b), (b, c), (c, a)):
            if x != y:
                gerichtet[(x, y)] = gerichtet.get((x, y), 0) + 1
    ungerichtet = {}
    for (x, y), n in gerichtet.items():
        k = (min(x, y), max(x, y))
        ungerichtet[k] = ungerichtet.get(k, 0) + n
    return {"offen": sum(1 for n in ungerichtet.values() if n == 1),
            "mehrfach": sum(1 for n in ungerichtet.values() if n > 2),
            "falsch": sum(1 for n in gerichtet.values() if n > 1)}


# ---------------------------------------------------------------------------
# Synthetische Modelle (Datei-Koordinaten, Y oben)
# ---------------------------------------------------------------------------
class _Netz:
    def __init__(self):
        self.pos, self.tris, self.farben = [], [], []

    def quad(self, a, b, c, d, farbe):
        i = len(self.pos)
        self.pos += [a, b, c, d]
        self.farben += [farbe] * 4
        self.tris += [(i, i + 1, i + 2), (i, i + 2, i + 3)]

    def tri(self, a, b, c, farbe):
        i = len(self.pos)
        self.pos += [a, b, c]
        self.farben += [farbe] * 3
        self.tris.append((i, i + 1, i + 2))

    def quader(self, lo, hi, farbe):
        x0, y0, z0 = lo
        x1, y1, z1 = hi
        p = lambda x, y, z: (x, y, z)  # noqa: E731
        self.quad(p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1), farbe)   # +z
        self.quad(p(x1, y0, z0), p(x0, y0, z0), p(x0, y1, z0), p(x1, y1, z0), farbe)   # -z
        self.quad(p(x1, y0, z1), p(x1, y0, z0), p(x1, y1, z0), p(x1, y1, z1), farbe)   # +x
        self.quad(p(x0, y0, z0), p(x0, y0, z1), p(x0, y1, z1), p(x0, y1, z0), farbe)   # -x
        self.quad(p(x0, y1, z1), p(x1, y1, z1), p(x1, y1, z0), p(x0, y1, z0), farbe)   # +y
        self.quad(p(x0, y0, z0), p(x1, y0, z0), p(x1, y0, z1), p(x0, y0, z1), farbe)   # -y

    def speichern(self, pfad):
        return _glb_schreiben(pfad, self.pos, self.tris, self.farben)


SEG, RINGE, R, H = 24, 4, 1.0, 2.0
BUCKEL = [(3, 1), (6, 2), (9, 1), (12, 3)]   # (Segment, Ring) der Wandfelder, die als Stufe herausstehen


def _zylinder_mit_treppe(pfad: Path, lose: bool = True) -> Path:
    """Geschlossener Zylinder (Achse Y), an einigen Wandfeldern fest angeklebte Stufen (zusammenhängend mit dem
    Mantel) und frei stehende, in den Mantel ragende Quader-Stufen (eigene Inseln)."""
    n = _Netz()

    def w(s, k, r=R):
        t = 2 * math.pi * s / SEG
        return (r * math.cos(t), H * k / RINGE, r * math.sin(t))
    for s in range(SEG):
        for k in range(RINGE):
            a, b, c, d = w(s, k), w(s + 1, k), w(s + 1, k + 1), w(s, k + 1)
            if (s, k) in BUCKEL:   # Stufe: Feld nach außen gezogen (r = 1.5), 4 Seiten + Deckel
                A, B, C, D = w(s, k, 1.5), w(s + 1, k, 1.5), w(s + 1, k + 1, 1.5), w(s, k + 1, 1.5)
                n.quad(A, D, C, B, DUNKEL)
                n.quad(a, A, B, b, DUNKEL)
                n.quad(b, B, C, c, DUNKEL)
                n.quad(c, C, D, d, DUNKEL)
                n.quad(d, D, A, a, DUNKEL)
            else:
                n.quad(a, d, c, b, GRAU)
        n.tri((0, 0, 0), w(s, 0), w(s + 1, 0), GRAU)
        n.tri((0, H, 0), w(s + 1, RINGE), w(s, RINGE), GRAU)
    if lose:
        for i in range(4):   # frei stehende Stufen, ragen 5 cm in den Mantel
            t = 2 * math.pi * (14 + i) / SEG
            c, s_ = math.cos(t), math.sin(t)
            mx, mz = 1.2 * c, 1.2 * s_
            n.quader((mx - 0.15, 0.3 + 0.35 * i, mz - 0.15), (mx + 0.15, 0.4 + 0.35 * i, mz + 0.15), DUNKEL)
    return n.speichern(pfad)


def _wuerfel(pfad: Path, teilung: int = 4) -> Path:
    """Würfel −1…1 (jede Seite teilung×teilung Felder), Vorderseite (+Z) rot, sonst grau."""
    n = _Netz()
    st = np.linspace(-1, 1, teilung + 1)
    for i in range(teilung):
        for k in range(teilung):
            u0, u1, v0, v1 = st[i], st[i + 1], st[k], st[k + 1]
            n.quad((u0, v0, 1), (u1, v0, 1), (u1, v1, 1), (u0, v1, 1), ROT)          # +z
            n.quad((u1, v0, -1), (u0, v0, -1), (u0, v1, -1), (u1, v1, -1), GRAU)     # -z
            n.quad((1, v0, u1), (1, v0, u0), (1, v1, u0), (1, v1, u1), GRAU)         # +x
            n.quad((-1, v0, u0), (-1, v0, u1), (-1, v1, u1), (-1, v1, u0), GRAU)     # -x
            n.quad((u0, 1, v1), (u1, 1, v1), (u1, 1, v0), (u0, 1, v0), GRAU)         # +y
            n.quad((u0, -1, v0), (u1, -1, v0), (u1, -1, v1), (u0, -1, v1), GRAU)     # -y
    return n.speichern(pfad)


# ---------------------------------------------------------------------------
# Regel-Logik ohne Blender
# ---------------------------------------------------------------------------
def test_koordinaten_rundlauf():
    p = np.array([[1.0, 2.0, 3.0]])
    assert tr.zu_blender(p).tolist() == [[1.0, -3.0, 2.0]]
    assert np.allclose(tr.zu_datei(tr.zu_blender(p)), p)
    assert np.allclose(tr.zu_datei(p, "+Z"), p)


def test_regeln_pruefen_und_relativ():
    with pytest.raises(tr.RegelFehler):
        tr.regeln_vorbereiten([{"art": "quatsch"}], [0, 0, 0], [1, 1, 1])
    with pytest.raises(tr.RegelFehler):
        tr.regeln_vorbereiten([{"art": "box", "min": [0, 0, 0]}], [0, 0, 0], [1, 1, 1])
    with pytest.raises(tr.RegelFehler):
        tr.regeln_vorbereiten([{"art": "kugel", "radius": 1}], [0, 0, 0], [1, 1, 1])
    with pytest.raises(tr.RegelFehler):
        tr.regeln_vorbereiten([{"art": "box", "min": [0] * 3, "max": [1] * 3, "aktion": "abtrennen", "name": "rest"}],
                              [0, 0, 0], [1, 1, 1])
    r = tr.regeln_vorbereiten([{"art": "box", "relativ": True, "min": [0, 0.5, 0], "max": [1, 1, 1]},
                               {"art": "zylinderschale", "relativ": True, "radius_innen": 1.0, "hoehe": [0.1, 0.9]}],
                              [-2, 0, -1], [2, 10, 1])
    assert r[0]["min"] == [-2, 5, -1] and r[0]["schneiden"] is True and r[0]["aktion"] == "entfernen"
    assert r[1]["radius_innen"] == pytest.approx(2.0)   # halbe größere Grundrisskante (X: 4 m)
    assert r[1]["hoehe"] == pytest.approx([1.0, 9.0]) and r[1]["schneiden"] is False


def test_masken_zylinder_winkel_kugel_material_farbe(tmp_path):
    P = np.array([[2.0, 1.0, 0.0],     # 0°, außen
                  [0.0, 1.0, 2.0],     # 90°, außen
                  [-0.5, 1.0, 0.0],    # innen
                  [2.0, 5.0, 0.0],     # außen, zu hoch
                  [0.0, 1.0, -2.0]])   # 270°
    A = np.ones(len(P))
    b = {"art": "zylinderschale", "radius_innen": 1.0, "hoehe": [0, 2]}
    assert tr.maske(b, P, A, "+Y", [-2, 0, -2], [2, 2, 2]).tolist() == [True, True, False, False, True]
    b["mitte"] = [0, 0]
    b["winkel"] = [300, 100]   # über 0° hinweg
    assert tr.maske(b, P, A, "+Y", [0] * 3, [0] * 3).tolist() == [True, True, False, False, False]
    mk = tmp_path / "m.json"
    mk.write_text(json.dumps([{"nr": 1, "punkt": [2, 1, 0]}, {"nr": 2, "punkt": [0, 1, -2], "erledigt": True}]))
    k = {"art": "kugel", "markierungen": str(mk), "radius": 0.5}
    assert tr.maske(k, P, A, "+Y", [0] * 3, [0] * 3).tolist() == [True, False, False, False, False]
    k["auch_erledigte"] = True
    assert tr.maske(k, P, A, "+Y", [0] * 3, [0] * 3).tolist() == [True, False, False, False, True]
    # und/ohne
    u = {"art": "box", "min": [-3, 0, -3], "max": [3, 2, 3], "ohne": [{"art": "kugel", "punkte": [[-0.5, 1, 0]], "radius": 0.1}]}
    assert tr.maske(u, P, A, "+Y", [0] * 3, [0] * 3).tolist() == [True, True, False, False, True]
    kon = {"material": ["Steel", "Beton", "steel", "Beton", "Beton"],
           "farbe_lab": fb.srgb_zu_lab(np.array([[0.8, 0.1, 0.1], [0.5, 0.5, 0.5], [0.8, 0.12, 0.1], [0, 0, 0], [1, 1, 1]]))}
    assert tr.maske({"art": "material", "namen": ["Steel"]}, P, A, "+Y", [0] * 3, [0] * 3, kon).tolist() == [True, False, True, False, False]
    assert tr.maske({"art": "farbe", "farbe": "#cc1a1a", "toleranz": 15}, P, A, "+Y", [0] * 3, [0] * 3, kon).tolist() == \
        [True, False, True, False, False]


def test_mantelprofil_folgt_ellipse():
    t = np.radians(np.arange(0, 360, 2.0))
    rx, rz = 6.0, 5.0
    P = np.stack([rx * np.cos(t), np.full_like(t, 5.0), rz * np.sin(t)], 1)
    ausreisser = np.array([[6.8, 5.0, 0.1], [6.9, 5.1, -0.1]])   # Stufe außen
    Pa = np.vstack([P, ausreisser])
    A = np.ones(len(Pa))
    b = {"art": "zylinderschale", "mantel": "auto", "abstand_innen": 0.3, "mitte": [0, 0], "hoehe": [0, 10]}
    m = tr.maske(b, Pa, A, "+Y", [-7, 0, -5], [7, 10, 5])
    assert not m[:len(P)].any() and m[len(P):].all()


def test_inseln_waehlen():
    insel = np.array([0, 0, 0, 1, 2, 2])
    A = np.array([5.0, 5, 5, 1, 0.5, 0.5])
    T = np.ones(6)
    alle = np.ones(6)
    assert tr.inseln_waehlen(insel, A, T, alle, {}, A.sum()).tolist() == [False] * 3 + [True] * 3
    assert tr.inseln_waehlen(insel, A, T, alle, {"max_dreiecke": 1}, A.sum()).tolist() == [False] * 3 + [True, False, False]
    nur = np.array([0, 0, 0, 0, 1, 1.0])
    assert tr.inseln_waehlen(insel, A, T, nur, {}, A.sum()).tolist() == [False] * 4 + [True, True]


# ---------------------------------------------------------------------------
# Blender
# ---------------------------------------------------------------------------
ZYL_DREIECKE = SEG * RINGE * 2 + 2 * SEG   # reiner Zylinder


def _radien(tris):
    c = tris.mean(1)
    return np.hypot(c[:, 0], c[:, 2]), c[:, 1]


@BLENDER
@pytest.mark.parametrize("mantel", ["fest", "auto"])
def test_zylinder_treppe_entfernen(tmp_path, mantel):
    glb = _zylinder_mit_treppe(tmp_path / "tank.glb")
    zyl = ({"radius_innen": 1.08, "mitte": [0, 0]} if mantel == "fest" else {"mantel": "auto", "abstand_innen": 0.08, "mitte": [0, 0]})
    regeln = [{"art": "zylinderschale", "name": "treppe", **zyl},
              {"art": "lose_teile", "name": "reste"}]
    erg = blender.teile_trennen(glb, regeln, tmp_path / "aus")
    rest = _glb_lesen(tmp_path / "aus" / "rest.glb")
    r, h = _radien(rest["tris"])
    wand = (h > 0.01) & (h < H - 0.01)
    assert (r[wand] < R * 1.0 + 1e-3).all() and (r[wand] > 0.95).all()   # nur noch Mantel, keine Stufen
    k = _kanten(rest["tris"])
    assert k == {"offen": 0, "mehrfach": 0, "falsch": 0}
    assert len(rest["tris"]) == ZYL_DREIECKE
    assert erg["rest"]["offene_kanten"] == 0 and erg["rest"]["inseln"] == 1
    assert erg["regeln"][0]["loecher_geschlossen"] >= len(BUCKEL)   # Stufen + Innenreste der losen Quader
    assert erg["regeln"][1]["dreiecke"] > 0   # Innenreste der losen Stufen
    # Füllflächen haben die Farbe der Nachbarschaft (grau), keine Stufenfarbe übrig
    assert np.abs(rest["farben"] - fb.hex_zu_srgb(GRAU)).max() < 0.05
    assert not erg["warnungen"]


@BLENDER
def test_zylinder_treppe_abtrennen_vollstaendig(tmp_path):
    glb = _zylinder_mit_treppe(tmp_path / "tank.glb", lose=False)
    erg = blender.teile_trennen(glb, [{"art": "zylinderschale", "radius_innen": 1.08, "mitte": [0, 0], "aktion": "abtrennen",
                                       "name": "treppe", "dicke": 0}], tmp_path / "aus")
    teil = _glb_lesen(tmp_path / "aus" / "treppe.glb")
    r, _ = _radien(teil["tris"])
    # je Stufe: Deckel (2) + 4 Seiten (8) + Verschluss (2) = 12 Dreiecke, alles geschlossen
    assert len(teil["tris"]) == 12 * len(BUCKEL)
    assert _kanten(teil["tris"]) == {"offen": 0, "mehrfach": 0, "falsch": 0}
    assert erg["teile"][0]["inseln"] == len(BUCKEL) and erg["teile"][0]["loecher_geschlossen"] == len(BUCKEL)
    assert (teil["farben"] - fb.hex_zu_srgb(DUNKEL)).__abs__().max() < 0.05
    rest = _glb_lesen(tmp_path / "aus" / "rest.glb")
    assert _kanten(rest["tris"])["offen"] == 0 and len(rest["tris"]) == ZYL_DREIECKE


@BLENDER
def test_wuerfel_tuer_abtrennen_mit_drehpunkt(tmp_path):
    glb = _wuerfel(tmp_path / "w.glb")
    tuer = {"art": "box", "min": [-0.5, -0.8, 0.9], "max": [0.5, 0.6, 1.1], "aktion": "abtrennen", "name": "tuer",
            "dicke": 0.05, "drehpunkt": [-0.5, 0.0, 1.0], "drehachse": [0, 1, 0]}
    erg = blender.teile_trennen(glb, [tuer], tmp_path / "aus")
    t = _glb_lesen(tmp_path / "aus" / "tuer.glb")
    assert t["knoten"]["translation"] == pytest.approx([-0.5, 0.0, 1.0], abs=1e-5)
    assert t["knoten"]["extras"]["knetomati_teil"]["drehachse"] == [0, 1, 0]
    p = t["tris"].reshape(-1, 3)
    assert p.min(0) == pytest.approx([-0.5, -0.8, 0.95], abs=1e-4)
    assert p.max(0) == pytest.approx([0.5, 0.6, 1.0], abs=1e-4)
    assert _kanten(t["tris"]) == {"offen": 0, "mehrfach": 0, "falsch": 0}
    assert np.abs(t["farben"] - fb.hex_zu_srgb(ROT)).max() < 0.05   # Rückseite/Ränder in Türfarbe
    rest = _glb_lesen(tmp_path / "aus" / "rest.glb")
    assert _kanten(rest["tris"]) == {"offen": 0, "mehrfach": 0, "falsch": 0}
    c = rest["tris"].mean(1)
    in_tuer = (np.abs(c[:, 0]) < 0.49) & (c[:, 1] > -0.79) & (c[:, 1] < 0.59)
    assert not (in_tuer & (c[:, 2] > 0.99)).any()          # vorne in der Türfläche nichts mehr
    assert (in_tuer & (np.abs(c[:, 2] - 0.95) < 1e-3)).any()   # Taschenboden 5 cm tiefer
    assert erg["rest"]["offene_kanten"] == 0 and erg["teile"][0]["offene_kanten"] == 0
    assert erg["regeln"][0]["schnittpunkte"] > 0


@BLENDER
def test_material_regel_und_warnungen(tmp_path):
    glb = _wuerfel(tmp_path / "w.glb")
    erg = blender.teile_trennen(glb, [{"art": "farbe", "farbe": ROT, "name": "front", "toleranz": 10},
                                      {"art": "box", "min": [5, 5, 5], "max": [6, 6, 6], "name": "nichts"}],
                                tmp_path / "aus")
    assert erg["regeln"][0]["flaechenanteil"] == pytest.approx(1 / 6, rel=0.01)
    assert erg["regeln"][0]["loecher_geschlossen"] == 1
    assert any("trifft nichts" in w for w in erg["warnungen"])
    rest = _glb_lesen(tmp_path / "aus" / "rest.glb")
    assert _kanten(rest["tris"])["offen"] == 0
    erg2 = blender.teile_trennen(glb, [{"art": "box", "min": [-2, -2, -2], "max": [2, 0.5, 2], "name": "viel"}],
                                 tmp_path / "aus2")
    assert any("mehr als 50 %" in w for w in erg2["warnungen"])


def _mauer_mit_zapfen(pfad: Path) -> Path:
    """Mauer 4 × 1 × 0.4 m (Felder 0.25 m), oben mittig ein dunkler Zapfen (eigene Insel, 5 cm eingesteckt)."""
    n = _Netz()
    lo, hi = np.array([-2.0, 0.0, -0.2]), np.array([2.0, 1.0, 0.2])
    teil = 16
    st = np.linspace(-1, 1, teil + 1)

    def p(x, y, z):   # Einheitswürfel −1…1 -> Mauer
        return tuple(lo + (np.array([x, y, z]) + 1) / 2 * (hi - lo))
    for i in range(teil):
        for k in range(teil):
            u0, u1, v0, v1 = st[i], st[i + 1], st[k], st[k + 1]
            n.quad(p(u0, v0, 1), p(u1, v0, 1), p(u1, v1, 1), p(u0, v1, 1), GRAU)
            n.quad(p(u1, v0, -1), p(u0, v0, -1), p(u0, v1, -1), p(u1, v1, -1), GRAU)
            n.quad(p(1, v0, u1), p(1, v0, u0), p(1, v1, u0), p(1, v1, u1), GRAU)
            n.quad(p(-1, v0, u0), p(-1, v0, u1), p(-1, v1, u1), p(-1, v1, u0), GRAU)
            n.quad(p(u0, 1, v1), p(u1, 1, v1), p(u1, 1, v0), p(u0, 1, v0), GRAU)
            n.quad(p(u0, -1, v0), p(u1, -1, v0), p(u1, -1, v1), p(u0, -1, v1), GRAU)
    n.quader((-0.06, 0.95, -0.08), (0.06, 1.3, 0.08), DUNKEL)
    return n.speichern(pfad)


@BLENDER
def test_zapfen_entfernen_krone_eben_und_nachgefaerbt(tmp_path):
    glb = _mauer_mit_zapfen(tmp_path / "mauer.glb")
    regeln = [{"art": "box", "name": "zapfen", "min": [-0.2, 0.9, -0.5], "max": [0.2, 2.0, 0.5],
               "profil_bruecke": "x", "nachfaerben": 0.15},
              {"art": "lose_teile", "name": "reste"}]
    erg = blender.teile_trennen(glb, regeln, tmp_path / "aus")
    rest = _glb_lesen(tmp_path / "aus" / "rest.glb")
    p = rest["tris"].reshape(-1, 3)
    assert p[:, 1].max() == pytest.approx(1.0, abs=1e-4)              # nichts mehr über der Krone
    oben = p[(np.abs(p[:, 0]) < 0.2) & (p[:, 1] > 0.85)]
    krone = oben[np.abs(oben[:, 2]) < 0.19]          # Punkte innerhalb der Kronenbreite (nicht auf den Seitenwänden)
    assert np.abs(krone[:, 1] - 1.0).max() < 1e-3   # Krone über dem Zapfen eben
    seite = oben[np.abs(oben[:, 2]) >= 0.19]
    assert np.abs(np.abs(seite[:, 2]) - 0.2).max() < 1e-3   # Seitenwände bleiben senkrecht
    assert _kanten(rest["tris"]) == {"offen": 0, "mehrfach": 0, "falsch": 0}
    assert erg["regeln"][0]["profil_bruecke_punkte"] > 0 and erg["rest"]["inseln"] == 1
    assert np.abs(rest["farben"] - fb.hex_zu_srgb(GRAU)).max() < 0.05      # Betonfarbe, kein Zapfen-Dunkel
    assert erg["rest"]["masse_m"] == pytest.approx([4.0, 1.0, 0.4], abs=1e-3)


@BLENDER
def test_loecher_offen_lassen(tmp_path):
    """loecher_schliessen = False: die Schnittöffnung bleibt offen (z. B. weil ein Baustein sie abdeckt)."""
    glb = _wuerfel(tmp_path / "w.glb")
    oben_weg = {"art": "box", "min": [-2, 0.5, -2], "max": [2, 2, 2], "name": "deckel"}
    zu = blender.teile_trennen(glb, [oben_weg], tmp_path / "zu")
    offen = blender.teile_trennen(glb, [{**oben_weg, "loecher_schliessen": False}], tmp_path / "offen")
    assert zu["rest"]["offene_kanten"] == 0 and zu["regeln"][0]["loecher_geschlossen"] >= 1
    assert offen["rest"]["offene_kanten"] > 0 and offen["regeln"][0]["loecher_geschlossen"] == 0
    c = _glb_lesen(tmp_path / "offen" / "rest.glb")["tris"].mean(1)
    assert c[:, 1].max() <= 0.5 + 1e-6 and not (np.abs(c[:, 1] - 0.5) < 1e-4).any()   # keine Füllfläche im Schnitt
