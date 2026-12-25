"""Patina (werkzeuge/blender/patina.py): gemeinsamer Einstieg für Abnutzung und Verschmutzung, gemeinsamer
Rechenkern (_patina_kern.py) und Weiterleitungen der alten Namen."""
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import _patina_kern as K  # noqa: E402
import abnutzung as A  # noqa: E402
import patina as PA  # noqa: E402
import verschmutzung as V  # noqa: E402
from core.dienste import glb_skin  # noqa: E402

from tests.test_verschmutzung import kasten  # noqa: E402


def punkte(n=3000, seed=2):
    return np.random.RandomState(seed).uniform(-3, 3, (n, 3))


# ---- gemeinsamer Kern und Weiterleitungen ---------------------------------------------------------------------------
def test_rauschen_weiterleitungen_gleich_kern():
    p = punkte()
    assert np.array_equal(A.rauschen(p, 3.0, 5), K.rauschen(p, 3.0, 5, 4, (1, 1, 1), "quintisch"))
    assert np.array_equal(A.wertrauschen(p, 4), K.wertrauschen(p, 4, "quintisch"))
    assert np.array_equal(V.rauschen(p, (0.9, 0.35, 0.9), 3), K.rauschen(p, 1.0, 3, 1, (0.9, 0.35, 0.9), "kubisch"))
    a, b = K.rauschen(p, 2.0, 1, 3, art="quintisch"), K.rauschen(p, 2.0, 1, 3, art="kubisch")
    assert not np.allclose(a, b)
    for r in (a, b):
        assert r.min() >= 0 and r.max() <= 1 and 0.3 < r.mean() < 0.7
    with pytest.raises(ValueError):
        K.wertrauschen(p, 0, "falsch")


def test_scharfe_kanten_beide_schreibweisen():
    k = kasten(0, 0, 0, 1, 1, 1)
    T = k["positionen"][k["indizes"]]
    alle = V.scharfe_kanten(T)                                   # alte Form: Dreiecke, zusammengelegt
    assert len(alle) == 12
    P, Tr, _ = A.verschweissen(T.reshape(-1, 3), np.arange(len(T) * 3).reshape(-1, 3))
    konvex, konkav = A.scharfe_kanten(P, Tr)                    # alte Form: verschweißt, getrennt
    assert len(konvex) == 12 and len(konkav) == 0
    kv, kk = K.scharfe_kanten(T, None, 30.0, genau=1e-4)          # Kern direkt
    assert len(kv) == 12 and len(kk) == 0
    # ohne Zusammenlegen sind alle 36 Dreieckskanten Randkanten
    assert len(K.scharfe_kanten(T, None, 30.0, genau=None, getrennt=False)) == 36


def test_innenecke_konkav_im_kern():
    P = np.array([(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1), (0, 1, 0), (0, 1, 1)], float)
    T = np.array([(0, 3, 2), (0, 2, 1), (0, 4, 5), (0, 5, 3)])
    kv, kk = K.scharfe_kanten(P, T, 25.0)
    assert len(kk) == 1 and np.allclose(kk[0][:, :2], 0)


def test_abstand_weiterleitungen():
    s = np.array([[[0, 0, 0], [1, 0, 0]]], float)
    p = np.array([[0.5, 0.1, 0], [2, 0, 0]])
    assert np.allclose(A.abstand_zu_strecken(p, s, radius=0.5), [0.1, 0.5])
    assert np.allclose(V.abstand_zu_strecken(p, s, grenze=0.5), [0.1, 0.5])
    assert np.allclose(K.abstand_zu_strecken(p, s, 0.5), [0.1, 0.5])


# ---- Stufen und Regeln ----------------------------------------------------------------------------------------------
def test_stufen_namen_und_zahlen():
    assert PA.stufe_daten("neu")["wert"] == A.STUFEN["neu"]
    assert PA.stufe_daten("alt")["wert"] == A.STUFEN["alt"]
    m = PA.stufe_daten(0.5)
    assert m["name"] == "gebraucht" and m["spuren"] == pytest.approx(1.0)
    z = PA.stufe_daten(0.7)
    assert PA.STUFEN["gebraucht"]["spuren"] < z["spuren"] < PA.STUFEN["alt"]["spuren"]
    with pytest.raises(ValueError):
        PA.stufe_daten("halb")


def test_regeln_vorgaben_und_fehler():
    p = PA.patina("alt", {"Lack": {"art": "textur"}, "Steel*": 0.5})
    assert p.regel("LightWarm")["art"] == "aus"
    assert p.regel("Glass")["staerke"] < 1 and not p.regel("Glass")["verfeinern"]
    assert p.regel("SteelDark")["staerke"] == 0.5
    assert p.regel("Lack")["art"] == "textur"
    assert p.regel("Holz")["art"] == "vertex"
    with pytest.raises(ValueError):
        PA.patina("alt", {"Lack": {"art": "textur", "laeufer": True}})      # doppelter Farbfaktor
    with pytest.raises(ValueError):
        PA.patina("alt", {"Lack": {"farbe": 1}})
    with pytest.raises(ValueError):
        PA.patina("alt", parameter={"gibtsnicht": 1})


# ---- kein Fleck ohne Grund ------------------------------------------------------------------------------------------
def _wand(n=4000, seed=3):
    """Punkte auf einer freien senkrechten Wand 4 × 3 m (x 0..4, y 0..3, z = 0), Normale −Z."""
    rng = np.random.RandomState(seed)
    p = np.c_[rng.uniform(0, 4, n), rng.uniform(0, 3, n), np.zeros(n)]
    return p, np.tile([0.0, 0.0, -1.0], (n, 1))


def test_keine_flecken_ohne_grund():
    p, n = _wand()
    rand = np.minimum(np.minimum(p[:, 0], 4 - p[:, 0]), 3 - p[:, 1])     # Abstand zu Seiten- und Oberkante
    frei = (rand > 0.4) & (p[:, 1] > 1.2)                                # weit weg von Kanten und Boden
    pat = PA.patina("alt")
    mk = pat.masken(p, n, kante=rand, boden=0.0, hoehe=3.0)
    for k in ("abplatzer", "kratzer", "rost", "laufspur"):
        assert mk[k][frei].max() < 0.02, k
    # ohne Grundfeld (alte Masken) gibt es dort Abplatzer/Kratzer/Laufspuren
    alt = A.masken(p, n, pat.wert, kante=rand, boden=0.0, hoehe=3.0, seed=pat.seed)
    assert max(alt[k][frei].max() for k in ("abplatzer", "kratzer", "laufspur")) > 0.3
    # an der Kante und unten gibt es weiterhin Spuren
    assert mk["abrieb"][rand < 0.005].max() > 0.5
    assert mk["schmutz"][p[:, 1] < 0.2].mean() > 0.3


def test_tropfkante_und_griff_sind_gruende():
    p, n = _wand()
    pat = PA.patina("alt", parameter={"griffstellen": [(2.0, 1.8, 0.0, 0.2)]})
    tropf = np.where((np.abs(p[:, 0] - 1.0) < 0.01) & (p[:, 1] > 1.6) & (p[:, 1] < 2.2), 1.0, 0.0)
    mk = pat.masken(p, n, kante=np.full(len(p), 1.0), tropf=tropf, boden=0.0, hoehe=3.0)
    assert mk["grund"][tropf > 0].min() == pytest.approx(1.0)
    griff = np.linalg.norm(p - [2.0, 1.8, 0.0], axis=1) < 0.05
    assert mk["abrieb"][griff].mean() > 0.3                              # blank gegriffen
    assert mk["grund"][(np.linalg.norm(p - [2.0, 1.8, 0.0], axis=1) > 0.5) & (tropf == 0) & (p[:, 1] > 1.2)].max() \
        < 0.05


def test_masken_ohne_grund_unveraendert():
    p, n = _wand(500)
    a = A.masken(p, n, 0.6, kante=p[:, 0], seed=4)
    b = A.masken(p, n, 0.6, kante=p[:, 0], seed=4, grund=None)
    assert all(np.array_equal(a[k], b[k]) for k in a)


# ---- Vertexschicht --------------------------------------------------------------------------------------------------
def _hell(prims):
    return float(np.mean(np.concatenate([q["farben"][:, :3].mean(1) for q in prims])))


def test_stufen_dunkeln_in_reihenfolge_und_textur_bleibt_neutral():
    prims = [kasten(0, 0, 0, 3, 2.5, 6, "Lack"), kasten(3, 0, 0, 3.05, 2.5, 6, "Blech")]
    h = [_hell(PA.patina(s).vertexfarben(prims)) for s in ("neu", "gebraucht", "alt")]
    assert h[0] > h[1] > h[2]
    neu = PA.patina("alt", {"Blech": {"art": "textur"}}).vertexfarben(prims)
    blech = next(q for q in neu if q["material"] == "Blech")
    assert np.allclose(blech["farben"], 1.0)                             # Farbregel 1: keine doppelte Abdunklung
    assert len(blech["indizes"]) == len(prims[1]["indizes"].reshape(-1))   # nicht verfeinert


def _glb(pfad):
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}],
         "nodes": [{"name": "Body", "mesh": 0}, {"name": "Haube", "mesh": 1, "translation": [0, 2.5, 0]}],
         "meshes": [{"primitives": []}, {"primitives": []}],
         "materials": [{"name": "Lack", "pbrMetallicRoughness": {"baseColorFactor": [0.2, 0.3, 0.1, 1]}},
                       {"name": "Glass", "pbrMetallicRoughness": {"baseColorFactor": [0.1, 0.1, 0.1, 1]}}],
         "buffers": [{"byteLength": 0}], "bufferViews": [], "accessors": []}
    g = glb_skin.Glb(j, b"")
    glb_skin.mesh_ersetzen(g, "Body", [kasten(-1, 0, -2, 1, 2.5, 2, "Lack")])
    glb_skin.mesh_ersetzen(g, "Haube", [kasten(-0.5, 0, -1, 0.5, 0.4, 1, "Glass")])
    g.speichern(pfad)
    return pfad


def test_glb_einmal_mit_laeufer_und_extras(tmp_path):
    q = _glb(tmp_path / "a.glb")
    pat = PA.patina("alt", {"Lack": {"laeufer": True}})
    b = pat.datei(q, tmp_path / "b.glb")
    assert b["laeufer"] == ["Lack"] and b["kanten"] > 0
    assert b["knoten"]["Body"]["dreiecke_nachher"] > b["knoten"]["Body"]["dreiecke_vorher"]
    g = glb_skin.Glb.lesen(tmp_path / "b.glb")
    lack = next(m for m in g.j["materials"] if m["name"] == "Lack")
    # Faktor = alt / gelesener Neutralwert (sRGB 188 -> 0,5029), nicht pauschal alt × 2 (Farbregel 2)
    assert lack["pbrMetallicRoughness"]["baseColorFactor"][:3] == pytest.approx(
        list(np.array([0.2, 0.3, 0.1]) / K.neutral_gespeichert(0.5)[1]))
    assert "baseColorTexture" in lack["pbrMetallicRoughness"]
    assert lack["extras"]["knetomati"]["patina"]["schicht"] == "vertex+laeufer"
    d = glb_skin.mesh_daten(g, "Body")[0]
    assert d["farben"] is not None and d["uv"] is not None and d["farben"][:, :3].min() < 0.9
    with pytest.raises(ValueError, match="schon angewendet"):
        pat.glb(g)                                                       # Farbregel 3: nur einmal


def test_glb_textur_material_verweigert_laeufer(tmp_path):
    q = _glb(tmp_path / "a.glb")
    g = glb_skin.Glb.lesen(q)
    g.j["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
    with pytest.raises(ValueError, match="Grundfarb-Textur"):
        PA.patina("gebraucht", {"Lack": {"laeufer": True}}).glb(g)


# ---- Texturschicht in Blender ---------------------------------------------------------------------------------------
_BACKEN = r'''
import bpy, json, sys
sys.path.insert(0, sys.argv[-2])
import patina
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.5))
o = bpy.context.object
m = bpy.data.materials.new("Lack"); m.use_nodes = True
m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.2, 0.25, 0.1, 1)
o.data.materials.append(m)
o.data.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
c = o.data.color_attributes["Col"]
for d in c.data:
    d.color = (0.5, 0.5, 0.5, 1)
o.data.color_attributes.active_color = c
erg = patina.patina("alt", {"Lack": {"art": "textur"}}).backen([o], groesse=64, endung="_Alt")
farben = [tuple(d.color) for d in o.data.color_attributes.active_color.data]
mat = o.data.materials[0]
json.dump({"erg": erg, "mat": mat.name, "bilder": [n.image.name for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"],
           "vertex_min": min(min(f[:3]) for f in farben), "extras": mat.get("knetomati_patina")},
          open(sys.argv[-1], "w"))
'''


def test_backen_in_blender(tmp_path):
    import json
    import subprocess

    from core.motoren import blender
    exe = blender.blender_bin()
    if not exe:
        pytest.skip("Blender nicht gefunden")
    skript = tmp_path / "backen.py"
    skript.write_text(_BACKEN)
    aus = tmp_path / "erg.json"
    r = subprocess.run([str(exe), "-b", "--factory-startup", "-noaudio", "--python", str(skript), "--",
                        str(PROG / "werkzeuge" / "blender"), str(aus)], capture_output=True, text=True, timeout=300)
    assert aus.exists(), r.stdout[-2000:] + r.stderr[-2000:]
    d = json.loads(aus.read_text())
    assert d["mat"] == "Lack_Alt" and d["erg"]["Lack"] == "Lack_Alt"
    assert len(d["bilder"]) == 3 and d["erg"]["_bilder"]["belegt"] > 0.2
    assert d["vertex_min"] == pytest.approx(1.0)                         # Farbregel 1
    assert json.loads(d["extras"])["schicht"] == "textur"
