"""Grunddrehung (Ruhepose) für Teilknoten (`drehung_lokal`, absolute Clip-Spuren) und der Baustein `kette`
(geschlossenes Band um Antrieb, Laufrollen und Leitrad, mit UV in Gliedern, UV2 für Rollen und Rollen-Ankern)."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

from core.dienste import baugruppen, glb, glb_geometrie  # noqa: E402
from core.motoren import blender  # noqa: E402
from test_baugruppen import knoten, quader_glb  # noqa: E402

HAT_BLENDER = bool(blender.blender_bin())
braucht_blender = pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")


def _q_x(w):
    return [math.sin(w / 2), 0.0, 0.0, math.cos(w / 2)]


# ---------------------------------------------------------------------------
# drehung_lokal: Spec
# ---------------------------------------------------------------------------
def test_drehung_lokal_schreibweisen_sind_gleich():
    a = baugruppen.drehung_lokal_normal({"achse": [1, 0, 0], "winkel_rad": 0.62})
    b = baugruppen.drehung_lokal_normal({"achse": [2, 0, 0], "winkel": math.degrees(0.62)})
    c = baugruppen.drehung_lokal_normal([math.degrees(0.62), 0, 0])
    d = baugruppen.drehung_lokal_normal([-v for v in _q_x(0.62)])       # gleiche Drehung, anderes Vorzeichen
    for q in (a, b, c, d):
        assert q == pytest.approx(_q_x(0.62), abs=1e-7)
    # Euler XYZ: erst X, dann Y -> Y-Drehung um 180° mit X-Kippung
    e = baugruppen.drehung_lokal_normal([0, 180, 0])
    assert e == pytest.approx([0, 1, 0, 0], abs=1e-7)
    assert baugruppen.drehung_lokal_normal(None) is None
    with pytest.raises(ValueError):
        baugruppen.drehung_lokal_normal({"achse": [0, 0, 0], "winkel": 10})
    with pytest.raises(ValueError):
        baugruppen.drehung_lokal_normal([1, 2])
    t = baugruppen.normalisieren([{"name": "Body", "art": "ki"},
                                  {"name": "/Arm", "art": "anker", "position": [0, 1, 0]},
                                  {"name": "Arm/Shoulder", "art": "anker", "position": [0, 2, 0],
                                   "drehung_lokal": {"achse": [1, 0, 0], "winkel_rad": 0.62}}])
    assert t[2]["drehung_lokal"] == pytest.approx(_q_x(0.62), abs=1e-7)
    clips = baugruppen.clips_normal([{"name": "Pose", "dauer": 1, "spuren": [
        {"teil": "Shoulder", "achse": [1, 0, 0], "absolut": True, "werte": [[0, 0.62], [1, 0.2]]}]}], t)
    assert clips[0]["spuren"][0]["absolut"] is True


# ---------------------------------------------------------------------------
# drehung_lokal: Zusammenbau (Arm-Kette mit Ruhepose)
# ---------------------------------------------------------------------------
@braucht_blender
def test_zusammenbauen_grunddrehung_lokal_und_absoluter_clip(tmp_path):
    w1 = 0.62
    schulter = [0.0, 1.5, 0.0]
    d = [0.0, math.sin(w1), -math.cos(w1)]                     # lokal −Z nach der Drehung um X
    ellbogen = [schulter[i] + 2.0 * d[i] for i in range(3)]
    rumpf = quader_glb(tmp_path / "rumpf.glb", (2, 1, 2), (0, 0.5, 0), material="Lack")
    mitte_oa = [schulter[i] + 1.0 * d[i] for i in range(3)]   # Oberarm in Weltlage (Mitte des Segments)
    oberarm = quader_glb(tmp_path / "oberarm.glb", (0.2, 0.2, 0.2), tuple(mitte_oa), material="Lack")
    erg = blender.zusammenbauen([
        {"name": "Body", "glb": rumpf, "art": "ki"},
        {"name": "Arm", "art": "anker", "position": [0, 1.0, 0], "eltern": None},
        {"name": "Shoulder", "glb": oberarm, "art": "abgetrennt", "eltern": "Arm",
         "beweglich": {"art": "drehen", "achse": [1, 0, 0], "punkt": schulter},
         "drehung_lokal": _q_x(w1)},
        {"name": "Elbow", "art": "anker", "eltern": "Shoulder", "position": ellbogen},
    ], tmp_path / "aus.glb", wurzel=None, optionen={"wurzel": False, "gelenke": "im_teil", "kollision": False},
        clips=[{"name": "Ausklappen", "dauer": 1.0, "fps": 4, "spuren": [
            {"teil": "Shoulder", "achse": [1, 0, 0], "absolut": True, "werte": [[0, w1], [1, 0.2]]}]}])
    assert [c["name"] for c in erg["clips"]] == ["Ausklappen"]
    k = knoten(tmp_path / "aus.glb")
    sh = k["Shoulder"][0]
    assert k["Shoulder"][1] == "Arm" and sh["translation"] == pytest.approx([0, 0.5, 0], abs=1e-5)
    assert sh["rotation"] == pytest.approx(_q_x(w1), abs=1e-5)           # absolute lokale Grunddrehung
    el = k["Elbow"][0]
    assert el["translation"] == pytest.approx([0, 0, -2.0], abs=1e-5)    # lokal wie in einer Strukturvorgabe
    assert el.get("rotation", [0, 0, 0, 1]) == pytest.approx([0, 0, 0, 1], abs=1e-5)
    # Geometrie bleibt in Weltlage (Oberarm-Würfel um seine Mitte)
    info = glb.info(tmp_path / "aus.glb")
    assert info["bbox_max"][1] == pytest.approx(mitte_oa[1] + 0.1, abs=1e-3)
    # absoluter Clip: Schlüssel = ganze lokale Drehung (nicht auf die Grunddrehung addiert)
    j, bin_ = glb_geometrie._chunks(tmp_path / "aus.glb")
    an = j["animations"][0]
    kanal = next(c for c in an["channels"] if j["nodes"][c["target"]["node"]]["name"] == "Shoulder")
    werte = glb_geometrie._accessor(j, bin_, an["samplers"][kanal["sampler"]]["output"]).reshape(-1, 4)
    assert werte[0] == pytest.approx(_q_x(w1), abs=1e-4) and werte[-1] == pytest.approx(_q_x(0.2), abs=1e-4)


def test_ruhelage_bleibt_wenn_clips_nicht_in_ruhe_beginnen(tmp_path):
    """Mehrere Clips, die nicht in der Grundstellung beginnen: die Knoten tragen trotzdem die Grunddrehung."""
    w1 = 0.62
    rumpf = quader_glb(tmp_path / "rumpf.glb", (2, 1, 2), (0, 0.5, 0), material="Lack")
    oberarm = quader_glb(tmp_path / "oberarm.glb", (0.2, 0.2, 0.2), (0, 2.0, -0.8), material="Lack")
    blender.zusammenbauen([
        {"name": "Body", "glb": rumpf, "art": "ki"},
        {"name": "Shoulder", "glb": oberarm, "art": "abgetrennt",
         "beweglich": {"art": "drehen", "achse": [1, 0, 0], "punkt": [0, 1.5, 0]}, "drehung_lokal": _q_x(w1)},
    ], tmp_path / "aus.glb", wurzel=None, optionen={"wurzel": False, "gelenke": "im_teil", "kollision": False},
        clips=[{"name": "Arbeiten", "dauer": 1.0, "fps": 4, "spuren": [
                   {"teil": "Shoulder", "achse": [1, 0, 0], "absolut": True, "werte": [[0, 0.2], [1, 0.3]]}]},
               {"name": "Wippen", "dauer": 1.0, "fps": 4, "spuren": [
                   {"teil": "Shoulder", "achse": [1, 0, 0], "werte": [[0, 0.1], [1, 0.0]]}]}])
    k = knoten(tmp_path / "aus.glb")
    assert k["Shoulder"][0]["rotation"] == pytest.approx(_q_x(w1), abs=1e-5)
    j, bin_ = glb_geometrie._chunks(tmp_path / "aus.glb")
    assert sorted(a["name"] for a in j["animations"]) == ["Arbeiten", "Wippen"]
    an = next(a for a in j["animations"] if a["name"] == "Arbeiten")
    werte = glb_geometrie._accessor(j, bin_, an["samplers"][an["channels"][0]["sampler"]]["output"]).reshape(-1, 4)
    assert werte[0] == pytest.approx(_q_x(0.2), abs=1e-4)


# ---------------------------------------------------------------------------
# Baustein kette
# ---------------------------------------------------------------------------
def test_kette_pfad_rechnung():
    import bausteine_fahrzeug as bf
    r = 0.3
    rollen = [{"y": 0.4, "z": -2.0, "radius": r}, {"y": 0.4, "z": 2.0, "radius": r}]
    innen, nrm = bf.kette_pfad(rollen, 0.05, 64)
    # Start: vorderes Ende des unteren Laufs, dann nach hinten (gegen den Uhrzeigersinn in (z, y))
    assert innen[0][1] == pytest.approx(0.1, abs=1e-9) and innen[0][0] == pytest.approx(-2.0, abs=1e-9)
    assert innen[1][0] > innen[0][0] and innen[1][1] == pytest.approx(0.1, abs=1e-9)
    umfang = sum(math.dist(innen[i], innen[(i + 1) % len(innen)]) for i in range(len(innen)))
    assert umfang == pytest.approx(2 * 4.0 + 2 * math.pi * r, rel=0.01)
    assert all(abs(math.hypot(*v)) >= 1.0 - 1e-9 for v in nrm)       # Außennormalen mit Gehrung ≥ 1
    with pytest.raises(ValueError):
        bf._rollen_liste({"rollen": [{"y": 0, "z": 0, "radius": 0.3}]})


def _uv_daten(pfad):
    j, bin_ = glb_geometrie._chunks(pfad)
    out = {}
    for prim in j["meshes"][0]["primitives"]:
        a = prim["attributes"]
        name = j["materials"][prim["material"]]["name"]
        out[name] = tuple(glb_geometrie._accessor(j, bin_, a[k]).astype(float)
                          for k in ("POSITION", "TEXCOORD_0", "TEXCOORD_1"))
    return out


@braucht_blender
def test_kette_band_rollen_uv_und_anker(tmp_path):
    ziel = tmp_path / "kette.glb"
    erg = blender.baustein("kette", {
        "x": -1.5, "breite": 0.8, "dicke": 0.07, "glied_laenge": 0.3,
        "rollen": [{"name": "Antrieb", "y": 0.6, "z": -2.1, "radius": 0.36},
                   {"name": "Leitrad", "y": 0.55, "z": 2.1, "radius": 0.32}],
        "laufrollen": {"anzahl": 4, "radius": 0.27, "y": 0.34, "z_von": -1.2, "z_bis": 1.2},
        "material": "Band", "material_rollen": "Rolle", "material_werte": {"Band": {"farbe": "#202020"}}}, ziel)
    info = erg["info"]
    assert info["glieder"] * info["glied_laenge_m"] == pytest.approx(info["band_laenge_m"], abs=1e-3)
    assert info["unten_m"] == pytest.approx(0.0, abs=1e-6)                 # Band steht auf dem Boden
    assert set(erg["anker"]) == {"Antrieb", "Leitrad", "Laufrolle_1", "Laufrolle_2", "Laufrolle_3", "Laufrolle_4"}
    assert erg["anker"]["Antrieb"] == pytest.approx([-1.5, 0.6, -2.1], abs=1e-4)
    assert erg["masse_m"][0] == pytest.approx(0.8, abs=1e-3)
    d = _uv_daten(ziel)
    assert set(d) == {"Band", "Rolle"}                                     # ein Mesh, zwei Surfaces
    P, U, U2 = d["Band"]
    assert U[:, 0].min() == pytest.approx(0, abs=1e-5) and U[:, 0].max() == pytest.approx(info["glieder"], abs=1e-4)
    assert np.allclose(U2, 0)
    unten = np.abs(P[:, 1] - 0.07) < 1e-4                                     # Innenseite des unteren Laufs
    vorn = unten & (np.abs(P[:, 2] + 1.2) < 1e-3) & (U[:, 0] < 0.5)          # vorderes Ende des unteren Laufs: u = 0
    hinten = unten & (np.abs(P[:, 2] - 1.2) < 1e-3)                          # 2,4 m weiter hinten
    assert vorn.any() and U[vorn, 0] == pytest.approx(0, abs=1e-5)
    assert U[hinten, 0] == pytest.approx(2.4 / info["glied_laenge_m"], rel=0.005)   # Mittellinie mit Gehrung
    P, U, U2 = d["Rolle"]
    antrieb = np.abs(U2[:, 1] + 2.1) < 1e-4
    assert antrieb.any() and np.allclose(U2[antrieb, 0], 0.6, atol=1e-5)    # UV2 = Achse (Y, Z)
    assert np.allclose(U[antrieb, 0], 0.36 / info["glied_laenge_m"], atol=1e-4)   # UV.x = Radius in Gliedern
    assert np.allclose(np.hypot(P[antrieb, 1] - 0.6, P[antrieb, 2] + 2.1).max(), 0.36 * 0.97, atol=1e-3)
    ohne = blender.baustein("kette", {"rollen": [{"y": 0.5, "z": -1, "radius": 0.3}, {"y": 0.5, "z": 1, "radius": 0.3}],
                                      "uv": False, "rollen_mesh": False}, tmp_path / "ohne.glb")
    assert ohne["dreiecke"] == ohne["info"]["dreiecke_band"] and ohne["hinweise"]


@braucht_blender
def test_kette_rollen_anliegend(tmp_path):
    p = {"x": -1.5, "breite": 0.8, "dicke": 0.07, "glied_laenge": 0.3, "rollen_seiten": 12,
         "rollen": [{"name": "Antrieb", "y": 0.6, "z": -2.1, "radius": 0.36}, {"name": "Leitrad", "y": 0.55, "z": 2.1, "radius": 0.32}],
         "material": "Band", "material_rollen": "Rolle"}
    standard = blender.baustein("kette", p, tmp_path / "a.glb")
    anliegend = blender.baustein("kette", {**p, "rollen_anliegend": True}, tmp_path / "b.glb")
    Pa = _uv_daten(tmp_path / "a.glb")["Rolle"][0]
    Pb = _uv_daten(tmp_path / "b.glb")["Rolle"][0]
    for P, faktor in ((Pa, 0.97), (Pb, None)):
        sel = np.abs(P[:, 2] + 2.1) < 0.4
        sel &= np.abs(P[:, 1] - 0.6) < 0.4
        unten = (P[sel, 1] - 0.6).min()
        if faktor:
            assert unten == pytest.approx(-0.36 * 0.97 * math.sin(math.pi / 2), abs=1e-3)
        else:
            assert unten == pytest.approx(-0.36, abs=1e-3)           # tiefste Kante genau auf dem Sollradius
    assert standard["dreiecke"] == anliegend["dreiecke"]
