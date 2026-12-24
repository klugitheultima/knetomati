"""Baum-Baustein (werkzeuge/blender/bausteine_baum.py): Skelett, glatte Röhren, Blattkarten, Detailstufen,
Einpassen, Zerstört-Fassung, Kodierung für den Laub-Shader und GLB-Ausgabe. Reiner Rechenteil, ohne Blender."""
import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import bausteine_baum as bb  # noqa: E402
from core.dienste import glb  # noqa: E402

# kleinere Budgets halten die Tests schnell; die Logik ist dieselbe
KLEIN = {"budget": [4800, 610, 104]}
_CACHE = {}


def gebaut(art, ueb, stufe):
    """Gleiche Bauten nur einmal rechnen (Nahstufe dauert einige Sekunden)."""
    k = (art, json.dumps(ueb, sort_keys=True), stufe)
    if k not in _CACHE:
        _CACHE[k] = bb.baue(art, ueb, stufe=stufe)
    return _CACHE[k]


def glb_json(pfad):
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


def test_parameter_und_fehler():
    with pytest.raises(ValueError, match="unbekannte Baumart"):
        bb.parameter("palme")
    with pytest.raises(ValueError, match="unbekannter Parameter"):
        bb.parameter("birke", {"farbe": 1})
    p = bb.parameter("birke", jung=True)
    assert p["hoehe"] == pytest.approx(11.0 * 0.65)
    assert p["_faktor"] == 0.65 and p["breite"] == pytest.approx(2.42)


@pytest.mark.parametrize("art,stufe", [("birke", 0), ("birke", 1), ("birke", 2), ("kiefer", 1), ("kiefer", 2)])
def test_laubbaum_budget_masse_kodierung(art, stufe):
    netz, info, p, aeste, _ = gebaut(art, KLEIN, stufe)
    d = netz.zusammen()
    budget = KLEIN["budget"][stufe]
    assert netz.dreiecke() <= budget
    assert netz.dreiecke() >= budget * 0.6          # Budget wird genutzt, nicht verschenkt
    mn, mx = d["P"].min(0), d["P"].max(0)
    assert mn[1] == pytest.approx(0.0, abs=1e-6) and mx[1] == pytest.approx(p["hoehe"], abs=1e-4)
    assert mx[0] - mn[0] == pytest.approx(p["breite"], abs=1e-3)
    assert mx[2] - mn[2] == pytest.approx(p["tiefe"], abs=1e-3)
    laub, rinde = d["art"] == 1, d["art"] != 1
    assert laub.any() and rinde.any()
    # UV2: Rinde (−2, −2), Karten 0..1
    assert np.allclose(d["uv1"][rinde], -2.0)
    assert d["uv1"][laub].min() >= 0.0 and d["uv1"][laub].max() <= 1.0
    # UV.y Laub = Kronenhöhe 0..1 (steigt mit der Höhe)
    v = d["uv0"][laub, 1]
    assert v.min() == pytest.approx(0.0) and v.max() == pytest.approx(1.0)
    y = d["P"][laub, 1]
    assert np.corrcoef(y, v)[0, 1] > 0.99
    # COLOR_0: Laub rgb neutral, a konstant je Karte und < 1; Rinde a = 1
    C = d["C"]
    assert np.allclose(C[laub, :3], bb.LAUB_RGB)
    a = C[laub, 3].reshape(-1, 4)
    assert np.allclose(a, a[:, :1]) and a.max() < 1.0 and a.min() > 0.0
    assert np.allclose(C[rinde, 3], 1.0)
    assert np.isfinite(d["P"]).all() and np.isfinite(d["N"]).all()


def test_karten_haben_luecken_und_sind_gekreuzt():
    """Nahstufe: viele Büschel aus je zwei gekreuzten Karten (nicht ein Volumen)."""
    netz, info, p, aeste, _ = gebaut("birke", KLEIN, 0)
    d = netz.zusammen()
    laub = d["art"] == 1
    n_karten = int(laub.sum() // 4)
    assert n_karten >= 150
    P = d["P"][laub].reshape(-1, 4, 3)
    n = np.cross(P[:, 1] - P[:, 0], P[:, 3] - P[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    paare = np.abs((n[0::2] * n[1::2]).sum(1))           # zwei Karten je Büschel
    assert np.median(paare) < 0.2                        # stehen etwa senkrecht zueinander


def test_glatte_roehre_weiche_normalen():
    """Gegen „kantig“: Röhren haben gemeinsame Ringpunkte und radiale Normalen (weich schattiert)."""
    p = bb.parameter("totholz")
    aeste = bb.skelett(p)
    n = bb.Netz()
    bb.roehre(n, p, aeste[0], 10, 0.4, p["hoehe"], ende="offen")
    d = n.zusammen()
    achse = aeste[0]
    # Normale zeigt von der Achse weg
    aussen = []
    for P, N in zip(d["P"][:200], d["N"][:200]):
        i = np.argmin(np.linalg.norm(achse.pts - P, axis=1))
        r = P - achse.pts[i]
        r[1] = 0
        if np.linalg.norm(r) > 1e-6:
            aussen.append(float(N @ (r / np.linalg.norm(r))))
    assert np.median(aussen) > 0.9
    # jeder Ring hat seiten+1 Punkte (Naht doppelt für die UV), Dreiecke teilen sich Ecken
    assert len(d["P"]) < len(d["I"]) * 3 / 2


def test_totholz_huelle_exakt_material_und_stufen():
    p = bb.parameter("totholz")
    for stufe, budget in enumerate(p["budget"]):
        netz, info, p2, aeste, _ = bb.baue("totholz", stufe=stufe)
        d = netz.zusammen()
        assert netz.dreiecke() <= budget
        mn, mx = d["P"].min(0), d["P"].max(0)
        assert mn[0] == pytest.approx(p["huelle_min"][0], abs=2e-3)
        assert mx[0] == pytest.approx(p["huelle_max"][0], abs=2e-3)
        assert mn[2] == pytest.approx(p["huelle_min"][1], abs=2e-3)
        assert mx[2] == pytest.approx(p["huelle_max"][1], abs=2e-3)
        assert mx[1] == pytest.approx(p["hoehe"], abs=1e-4)
        assert not (d["art"] == 1).any()                 # kein Laub
        assert (d["art"] == 2).any() or stufe == 2       # helle Bruchenden
    # Stammfuß bei x/z = 0
    assert np.allclose(aeste[0].pts[0][[0, 2]], 0.0, atol=1e-6)
    assert bb.material_fuer(p)["name"] == "DeadWood"


@pytest.mark.parametrize("art", ["birke", "totholz"])
def test_zerstoert_stumpf_und_liegendes_oberteil(art):
    ueb = KLEIN if art != "totholz" else None
    netz, info, p, aeste, (abb, krone) = bb.baue(art, ueb, stufe=1)
    z = bb.baue_zerstoert(p, aeste, 1, abb, krone, p["budget"][1], info["dichte"])
    d = z.zusammen()
    assert z.dreiecke() <= p["budget"][1]
    assert d["P"][:, 1].min() >= -0.05
    # Nichts ragt mehr bis zur alten Höhe: der Stumpf endet am Bruch, das Oberteil liegt
    assert d["P"][:, 1].max() < p["hoehe"] * 0.6


def test_blattmaske_ecke_rinde_und_alpha():
    for art in ("birke", "kiefer"):
        m = bb.blattmaske(art, 128, stufe=0, ss=2)
        assert m.shape == (128, 128, 4)
        assert (m[0, 0] == 255).all()                        # Rinde (−2,−2) → Eckpixel deckend weiß
        a = m[..., 3]
        assert (a == 0).mean() > 0.2 and (a > 128).mean() > 0.03   # Blätter und Lücken
        gruen = m[a > 128][:, :3].astype(int)
        assert (gruen[:, 1] > gruen[:, 0]).mean() > 0.6     # grün, nicht weiß/grau
    with pytest.raises(ValueError):
        bb.blattmaske("totholz", 32)


def test_png_ist_gueltig():
    bild = np.zeros((8, 8, 4), np.uint8)
    bild[..., 1] = 200
    d = bb.png(bild)
    assert d[:8] == b"\x89PNG\r\n\x1a\n" and b"IHDR" in d and d.endswith(b"IEND\xaeB`\x82")


def test_liefern_glb_aufbau(tmp_path, monkeypatch):
    """Ganze Lieferung (kleine Budgets, kleine Maske): Dateien, Knoten, Sichtbarkeit, Material, Textur über UV2."""
    echt = bb.blattmaske
    monkeypatch.setattr(bb, "blattmaske", lambda art, n=1024, stufe=0, **k: echt(art, 64, stufe=stufe, ss=1))
    ue = bb.liefern("kiefer", str(tmp_path), {"budget": [4200, 610, 104]}, log=lambda *_: None)
    for datei in bb.DATEIEN.values():
        pf = tmp_path / datei
        assert pf.is_file()
        j = glb_json(pf)
        namen = [n["name"] for n in j["nodes"]]
        assert namen == ["kiefer", "kiefer_zerstoert"]
        assert j["scenes"][0]["nodes"] == [0, 1]                       # Geschwister an der Wurzel
        z = j["nodes"][1]
        assert z["extensions"]["KHR_node_visibility"]["visible"] is False and z["extras"]["zerstoert"] is True
        assert j["nodes"][0]["extras"]["zerstoert"] is False
        assert j["nodes"][0]["extras"]["zustand"] == "intakt" and z["extras"]["zustand"] == "umgeknickt"
        assert "KHR_node_visibility" in j["extensionsUsed"] and "extensionsRequired" not in j
        assert len(j["materials"]) == 1 and j["materials"][0]["name"] == "Vegetation"
        m = j["materials"][0]
        assert m["alphaMode"] == "MASK" and m["pbrMetallicRoughness"]["baseColorTexture"]["texCoord"] == 1
        assert j["samplers"][0]["wrapS"] == 33071
        for me in j["meshes"]:
            assert len(me["primitives"]) == 1
            at = me["primitives"][0]["attributes"]
            assert {"POSITION", "NORMAL", "TEXCOORD_0", "TEXCOORD_1", "COLOR_0"} <= set(at)
            assert j["accessors"][at["COLOR_0"]]["type"] == "VEC4"
        info = glb.info(pf)                                            # Prüfung der App zählt nur sichtbare
        e = ue["dateien"][datei]
        assert info["dreiecke"] == e["intakt"] <= e["budget"]
    assert (tmp_path / "blattmaske.png").is_file() and (tmp_path / "baum_info.json").is_file()
    j0 = glb_json(tmp_path / "modell.glb")
    assert j0["asset"]["extras"]["knetomati"]["baustein"] == "bausteine_baum"


def test_material_ohne_maske():
    p = bb.parameter("kiefer", {"blattmaske_im_glb": False})
    m = bb.material_fuer(p, mit_maske=False)
    assert "alphaMode" not in m and "textur" not in m and m["name"] == "Vegetation"
