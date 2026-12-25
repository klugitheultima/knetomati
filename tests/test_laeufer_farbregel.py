"""Farbregel der Läufer-Textur (verschmutzung.py, patina.py, _patina_kern.py):
Albedo linear = baseColorFactor × Textur (sRGB gespeichert, linear gelesen) × COLOR_0; Faktor ≤ 1; keine pauschale
Verdopplung; ungestörte Stellen zeigen genau die alte Farbe, nicht heller."""
import io
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import _patina_kern as K  # noqa: E402
import patina as PA  # noqa: E402
import verschmutzung as V  # noqa: E402
from core.dienste import glb_skin  # noqa: E402

from tests.test_verschmutzung import kasten  # noqa: E402


def test_srgb_umrechnung_eckwerte():
    assert float(K.srgb_zu_linear(0.5)) == pytest.approx(0.214, abs=1e-3)     # sRGB 0,5 ist linear 0,214
    assert int(K.srgb8(0.5)) == 188                                          # linear 0,5 ist sRGB 188
    assert int(K.srgb8(K.srgb_zu_linear(128 / 255))) == 128
    x = np.linspace(0, 1, 101)
    assert np.allclose(K.srgb_zu_linear(K.linear_zu_srgb(x)), x, atol=1e-12)


def test_neutral_gespeichert_aufgerundet_und_stabil():
    code, lin = K.neutral_gespeichert(0.5)
    assert code == 188 and lin == pytest.approx(0.5029, abs=1e-4) and lin >= 0.5
    for n in np.linspace(0.0, 1.0, 257):
        c, l = K.neutral_gespeichert(n)
        assert l >= n - 1e-12 and 0 <= c <= 255
        assert int(K.srgb8(l)) == c                                         # PNG speichert genau diesen Code
        assert K.neutral_gespeichert(l) == (c, l)                           # idempotent
        if c > 0:
            assert float(K.srgb_zu_linear((c - 1) / 255)) < n               # kleinster passender Code


@pytest.mark.parametrize("alt", [(0.03, 0.04, 0.05), (0.2, 0.3, 0.1), (0.5, 0.5, 0.5), (0.8, 0.6, 0.4),
                                 (0.95, 0.9, 0.99), (1.0, 1.0, 1.0)])
def test_faktor_hoechstens_eins_und_ergebnis_exakt(alt):
    n = V.laeufer_neutral([alt])
    assert n >= max(alt) - 1e-12 and n >= 0.5
    f = V.material_faktor(list(alt) + [1.0], n)
    assert max(f[:3]) <= 1.0 and f[3] == 1.0
    # linear: Faktor × gelesener Neutralwert = alte Farbe (nicht heller)
    code = int(K.srgb8(V.laeufer_textur(64, 32, neutral=n)[0, 0, 0]))
    gelesen = float(K.srgb_zu_linear(code / 255))
    end = np.array(f[:3]) * gelesen
    assert np.allclose(end, alt, atol=1e-9) and (end <= np.array(alt) + 1e-9).all()
    # sRGB: sichtbare Farbe in 8 Bit gleich der beabsichtigten
    assert (K.srgb8(end) == K.srgb8(np.array(alt))).all()


def test_dunkle_farbe_bleibt_bei_neutral_05_keine_verdopplung():
    assert V.laeufer_neutral([(0.2, 0.3, 0.1)]) == K.neutral_gespeichert(0.5)[1]
    f = V.material_faktor([0.2, 0.3, 0.1, 1.0])
    assert f[1] < 0.6                                                       # nicht pauschal × 2


def _glb(pfad, farben):
    mats = [{"name": n, "pbrMetallicRoughness": {"baseColorFactor": list(c) + [1]}} for n, c in farben.items()]
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(farben)))}],
         "nodes": [{"name": f"T{i}", "mesh": i} for i in range(len(farben))],
         "meshes": [{"primitives": []} for _ in farben], "materials": mats,
         "buffers": [{"byteLength": 0}], "bufferViews": [], "accessors": []}
    g = glb_skin.Glb(j, b"")
    for i, n in enumerate(farben):
        glb_skin.mesh_ersetzen(g, f"T{i}", [kasten(i * 3, 0, 0, i * 3 + 2, 2.5, 2, n)])
    g.speichern(pfad)
    return pfad


def _textur_linear(g, tex_index):
    from PIL import Image
    src = g.j["textures"][tex_index]["source"]
    img = np.asarray(Image.open(io.BytesIO(g.bild_daten(src))).convert("RGB"))
    return K.srgb_zu_linear(img / 255.0)


def test_glb_dunkel_und_hell_faktor_hoechstens_eins(tmp_path):
    farben = {"Dunkel": (0.05, 0.06, 0.04), "Hell": (0.8, 0.7, 0.55)}
    q = _glb(tmp_path / "a.glb", farben)
    b = PA.patina("gebraucht", {"Dunkel": {"laeufer": True}, "Hell": {"laeufer": True}}).datei(q, tmp_path / "b.glb")
    assert b["laeufer"] == ["Dunkel", "Hell"]
    assert any("Hell" in h for h in b["hinweise"]) and not any("Dunkel" in h for h in b["hinweise"])
    g = glb_skin.Glb.lesen(tmp_path / "b.glb")
    namen = set()
    for m in g.j["materials"]:
        pbr = m["pbrMetallicRoughness"]
        f = pbr["baseColorFactor"]
        assert max(f[:3]) <= 1.0
        tex = _textur_linear(g, pbr["baseColorTexture"]["index"])
        namen.add(g.j["textures"][pbr["baseColorTexture"]["index"]]["name"])
        neutral = tex[0, 0]                                                 # oberste Zeilen sind neutral
        assert np.allclose(tex[:3], neutral)
        end = np.array(f[:3]) * neutral
        alt = np.array(farben[m["name"]])
        assert np.allclose(end, alt, atol=1e-6) and (end <= alt + 1e-6).all()        # linear, nicht heller
        assert (K.srgb8(end) == K.srgb8(alt)).all()                                   # sRGB gleich
        ex = m["extras"]["knetomati"]["laeufer_neutral"]
        assert ex["srgb8"] == int(round(K.linear_zu_srgb(neutral[0]) * 255))
    assert namen == {"Patina_Laeufer", f"Patina_Laeufer_{K.neutral_gespeichert(0.8)[0]}"}
    dunkel = next(m for m in g.j["materials"] if m["name"] == "Dunkel")
    assert dunkel["extras"]["knetomati"]["laeufer_neutral"]["srgb8"] == 188
