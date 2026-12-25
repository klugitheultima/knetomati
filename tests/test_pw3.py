"""PW3: Patina erhält das Alpha von COLOR_0 (RGBA rein, RGBA raus) und eine UV-Konvention für die Atlas-Texturen
(detail_texturen: Blender-UV als Vorgabe, glTF-UV mit Ausgleich an einer Stelle)."""
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import detail_texturen as dt  # noqa: E402
import patina as PA  # noqa: E402
import verschmutzung as V  # noqa: E402
from core.dienste import glb_skin  # noqa: E402

from tests.test_verschmutzung import kasten  # noqa: E402


def _mit_farbe(q, alpha, seed=1):
    q = dict(q)
    n = len(q["positionen"])
    rgb = np.random.default_rng(seed).uniform(0.3, 1.0, (n, 3))
    q["farben"] = np.c_[rgb, np.broadcast_to(np.asarray(alpha, float), (n,))]
    return q


# ---- Patina: Alpha von COLOR_0 ---------------------------------------------------------------------------------------
def test_verschmutzen_rgba_rein_rgba_raus_rgb_wie_vorher():
    alpha = np.linspace(0.1, 0.9, 24)
    q4 = _mit_farbe(kasten(0, 0, 0, 1, 2, 1, "Lack"), alpha)
    q3 = dict(q4, farben=q4["farben"][:, :3])
    P = {"max_kante": None}
    a = V.verschmutzen([q4], P, {"Lack": 1.0})[0]
    b = V.verschmutzen([q3], P, {"Lack": 1.0})[0]
    assert a["farben"].shape == (24, 4) and b["farben"].shape == (24, 3)
    assert np.array_equal(a["farben"][:, :3], b["farben"])            # RGB genau wie bisher
    assert np.allclose(a["farben"][:, 3], alpha)                       # Alpha unverändert
    assert not np.allclose(a["farben"][:, :3], q4["farben"][:, :3])    # Patina wirkt auf RGB
    # ohne Eingangsfarbe bleibt die Ausgabe RGB (wie bisher)
    assert V.verschmutzen([kasten(0, 0, 0, 1, 1, 1)], P)[0]["farben"].shape[1] == 3


def test_verschmutzen_verfeinert_alpha_bleibt():
    q = _mit_farbe(kasten(0, 0, 0, 4, 3, 4, "Glass"), 0.42)
    out = V.verschmutzen([q], {"max_kante": 0.5}, {"Glass": {"staerke": 1.0, "verfeinern": True}})[0]
    assert len(out["positionen"]) > len(q["positionen"])               # wirklich verfeinert
    assert out["farben"].shape[1] == 4 and np.allclose(out["farben"][:, 3], 0.42)


def test_verschmutzen_staerke_null_behaelt_rgba_ganz():
    q = _mit_farbe(kasten(0, 0, 0, 1, 1, 1, "Licht"), 0.3)
    out = V.verschmutzen([q], None, {"Licht": 0.0})[0]
    assert np.allclose(out["farben"], q["farben"])


def _glb(pfad):
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1, 2, 3]}],
         "nodes": [{"name": "Body", "mesh": 0}, {"name": "Scheibe", "mesh": 1, "translation": [0, 1.0, -1.01]},
                   {"name": "Abzieh", "mesh": 2, "translation": [1.01, 0.5, 0]},
                   {"name": "Lampe", "mesh": 3, "translation": [0, 2.0, 0]}],
         "meshes": [{"primitives": []} for _ in range(4)],
         "materials": [{"name": "Lack", "pbrMetallicRoughness": {"baseColorFactor": [0.2, 0.3, 0.1, 1]}},
                       {"name": "Glass", "alphaMode": "BLEND", "doubleSided": True,
                        "pbrMetallicRoughness": {"baseColorFactor": [0.1, 0.1, 0.1, 0.65]}},
                       {"name": "Abzieh_Rost", "alphaMode": "MASK", "alphaCutoff": 0.5,
                        "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]}},
                       {"name": "LightWarm", "pbrMetallicRoughness": {"baseColorFactor": [1, 0.9, 0.7, 1]}}],
         "buffers": [{"byteLength": 0}], "bufferViews": [], "accessors": []}
    g = glb_skin.Glb(j, b"")
    glb_skin.mesh_ersetzen(g, "Body", [_mit_farbe(kasten(-1, 0, -1, 1, 2.5, 1, "Lack"), 1.0)])
    glb_skin.mesh_ersetzen(g, "Scheibe", [_mit_farbe(kasten(-0.5, 0, 0, 0.5, 0.8, 0.01, "Glass"),
                                                     np.r_[[0.42] * 12, [0.62] * 12], seed=2)])
    glb_skin.mesh_ersetzen(g, "Abzieh", [_mit_farbe(kasten(0, 0, -0.3, 0.008, 0.4, 0.3, "Abzieh_Rost"),
                                                    np.linspace(0.0, 0.85, 24), seed=3)])
    glb_skin.mesh_ersetzen(g, "Lampe", [_mit_farbe(kasten(-0.1, 0, -0.1, 0.1, 0.1, 0.1, "LightWarm"), 0.9, seed=4)])
    g.speichern(pfad)
    return pfad


def test_patina_glb_erhaelt_alpha_blend_und_mask(tmp_path):
    q = _glb(tmp_path / "a.glb")
    vorher = {k: glb_skin.mesh_daten(glb_skin.Glb.lesen(q), k)[0]["farben"]
              for k in ("Body", "Scheibe", "Abzieh", "Lampe")}
    PA.patina("alt", {"Abzieh_Rost": {"staerke": 0.5, "kanten": False, "verfeinern": False}}).datei(
        q, tmp_path / "b.glb")
    g = glb_skin.Glb.lesen(tmp_path / "b.glb")
    nach = {k: glb_skin.mesh_daten(g, k)[0]["farben"] for k in vorher}
    for k in ("Scheibe", "Abzieh", "Lampe"):                              # nicht verfeinert: gleiche Eckpunkte
        assert nach[k].shape == vorher[k].shape
        assert np.array_equal(nach[k][:, 3], vorher[k][:, 3]), k          # Alpha genau gleich (16 Bit)
    assert np.allclose(nach["Body"][:, 3], 1.0)
    # Glas und Abziehbild bekommen trotzdem Patina auf RGB (Faktor <= 1: nie heller)
    for k in ("Scheibe", "Abzieh"):
        assert (nach[k][:, :3] <= vorher[k][:, :3] + 1e-4).all() and (nach[k][:, :3] < vorher[k][:, :3] - 1e-3).any()
    assert np.array_equal(nach["Lampe"], vorher["Lampe"])                 # Stärke 0: Farbe ganz unverändert
    mats = {m["name"]: m for m in g.j["materials"]}
    assert mats["Glass"]["alphaMode"] == "BLEND" and mats["Abzieh_Rost"]["alphaMode"] == "MASK"
    assert mats["Glass"]["pbrMetallicRoughness"]["baseColorFactor"][3] == pytest.approx(0.65)


# ---- detail_texturen: UV-Konvention ------------------------------------------------------------------------------------
def test_uv_richtung_hilfen():
    assert dt.uv_richtung([(0.25, 0.1)]) == [(0.25, 0.9)]
    a = np.array([[0.0, 0.0], [1.0, 0.25]])
    assert np.array_equal(dt.uv_richtung(a, "gltf", "blender"), [[0.0, 1.0], [1.0, 0.75]])
    assert dt.uv_richtung(a, "gltf", "gltf") is a
    assert dt.uv_rechteck_richtung((0.1, 0.2, 0.3, 0.5)) == pytest.approx((0.1, 0.5, 0.3, 0.8))
    with pytest.raises(ValueError, match="UV-Richtung"):
        dt.uv_richtung(a, "oben", "gltf")
    with pytest.raises(ValueError, match="UV-Richtung"):
        dt.holz_layout(richtung="unten")


def test_holz_layout_gltf_ist_gespiegelt_und_trifft_die_bildzeilen():
    b = dt.holz_layout()
    g = dt.holz_layout(richtung="gltf")
    assert "richtung" not in b and g["richtung"] == "gltf"               # Vorgabe unverändert
    assert g["streifen"] == [pytest.approx((1 - v1, 1 - v0)) for v0, v1 in b["streifen"]]
    assert g["stirn"] == [pytest.approx((u0, 1 - v1, u1, 1 - v0)) for u0, v0, u1, v1 in b["stirn"]]
    # glTF: Streifen 0 liegt oben im Bild (v ab 0), die Stirnholz-Kacheln unten (bis v = 1)
    assert g["streifen"][0][0] == pytest.approx(0.0) and max(r[3] for r in g["stirn"]) == pytest.approx(1.0)
    t = dt.holz_atlas(256, seed=2)
    tg = dt.holz_atlas(256, seed=2, richtung="gltf")
    assert np.array_equal(t["rgb"], tg["rgb"]) and tg["layout"] == g     # Pixel gleich, nur die UV-Zahlen anders
    # Abtasten wie glTF (Zeile = v · H): Streifen 0 und Stirnkachel 0 treffen ihre Bildbereiche
    H = 256
    zh = H // g["zeilen"]
    v0, v1 = g["streifen"][0]
    assert int(v0 * H) == 0 and int(round(v1 * H)) == zh
    u0, s0, u1, s1 = g["stirn"][0]
    assert int(round(s0 * H)) == 6 * zh                                    # erste Stirnreihe unter den 6 Streifen


def test_rost_atlas_gltf_regionen_pixelgleich():
    reg = {"uv": (0.0, 0.5, 0.5, 1.0), "groesse_m": (1.0, 1.0), "schwerkraft": True, "grundrost": 0.6,
           "schweiss": [(0.3, 0.4)], "dunkel": [(0.0, 0.0, 0.3, 1.0)]}
    a = dt.rost_atlas([reg], 128, seed=4)
    b = dt.rost_atlas([dict(reg, uv=dt.uv_rechteck_richtung(reg["uv"]))], 128, seed=4, richtung="gltf")
    assert np.array_equal(a["rgb"], b["rgb"]) and np.array_equal(a["metall"], b["metall"])


def test_kisten_bleiben_in_blender_uv():
    import bausteine  # noqa: F401  (registriert die Kisten)
    import bausteine_kisten as bk
    assert bk._holz_layout({"holz_atlas": {"streifen": 4, "richtung": "gltf"}}) == dt.holz_layout(4)
    assert bk._holz_layout({}) == dt.holz_layout()


_UV_PROBE = r'''
import bpy, json, struct, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
me = bpy.data.meshes.new("q")
me.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
uv = me.uv_layers.new(name="UVMap")
for i, l in enumerate(me.loops):
    uv.data[i].uv = [(0.0, 0.0), (1.0, 0.0), (1.0, 0.75), (0.0, 0.75)][l.vertex_index]
ob = bpy.data.objects.new("q", me)
bpy.context.scene.collection.objects.link(ob)
pfad = sys.argv[-1] + ".glb"
bpy.ops.export_scene.gltf(filepath=pfad, export_format="GLB")
d = open(pfad, "rb").read()
n = struct.unpack("<I", d[12:16])[0]
j = json.loads(d[20:20 + n])
binr = d[20 + n + 8:]
a = j["accessors"][j["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]]
o = j["bufferViews"][a["bufferView"]].get("byteOffset", 0) + a.get("byteOffset", 0)
json.dump(sorted(round(struct.unpack("<2f", binr[o + 8 * i:o + 8 * i + 8])[1], 4) for i in range(a["count"])),
          open(sys.argv[-1], "w"))
'''


def test_blender_exporter_dreht_v(tmp_path):
    """Grundlage der Konvention: Blender-UV v wird im glTF zu 1 − v (Bildzeile 0 = glTF v 0 = Blender v 1)."""
    import json
    import subprocess

    from core.motoren import blender
    exe = blender.blender_bin()
    if not exe:
        pytest.skip("Blender nicht gefunden")
    skript = tmp_path / "uv.py"
    skript.write_text(_UV_PROBE)
    aus = tmp_path / "uv.json"
    r = subprocess.run([str(exe), "-b", "--factory-startup", "-noaudio", "--python", str(skript), "--", str(aus)],
                       capture_output=True, text=True, timeout=300)
    assert aus.exists(), r.stdout[-2000:] + r.stderr[-2000:]
    assert json.loads(aus.read_text()) == pytest.approx([0.25, 0.25, 1.0, 1.0])
