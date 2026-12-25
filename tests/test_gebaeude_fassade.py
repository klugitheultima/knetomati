"""Gebäude-Baukasten mit Putz-Textur (werkzeuge/blender/fassade.py, Plan-Schlüssel ``fassade``) und Patina über den
gemeinsamen Einstieg ``patina(...)``. Reiner Rechenteil, ohne Blender. Kleine Textur (256²) für kurze Laufzeit."""
import io
import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import bausteine_gebaeude as bg  # noqa: E402
import fassade as fs  # noqa: E402
import patina as pt  # noqa: E402
from core.dienste import grundriss as gr  # noqa: E402

F = {"breite": 1.2, "hoehe": 1.4, "bruestung": 1.1}
HAUS = {
    "name": "probehaus", "breite": 7.4, "tiefe": 6.6, "dicke": 0.36, "freigelegt": 2, "decke": 3.0,
    "sockel": {"hoehe": 0.35, "oberflaeche": "beton", "vor": 0.025},
    "oeffnungen": [
        {"art": "tuer", "wand": "vorn", "abstand": 3.52, "breite": 1.45, "hoehe": 2.25, "fluegel": 2, "offen": 100},
        dict(F, art="fenster", wand="vorn", abstand=1.22, laeden="offen"),
        dict(F, art="fenster", wand="rechts", abstand=3.12, laeden="versetzt"),
        {"art": "tuer", "wand": "hinten", "abstand": 3.52, "breite": 1.45, "hoehe": 2.25, "fluegel": 2, "offen": 75},
        dict(F, art="fenster", wand="links", abstand=3.12, laeden="einer", glas="fehlt"),
    ],
    "dach": {"form": "sattel", "first": "z", "traufe": 3.95, "hoehe": 5.6, "ueberstand_traufe": 0.16,
             "ueberstand_ortgang": 0.15, "deckung": "blech"},
    "eingang": 0, "abnutzung": "alt", "seed": 3, "fassade": {"groesse": 256, "rand_px": 4},
}
_CACHE = {}


def gebaut(plan, lod=0):
    k = (json.dumps(plan, sort_keys=True), lod)
    if k not in _CACHE:
        _CACHE[k] = bg.bauen(plan, lod)
    return _CACHE[k]


def glb_lesen(pfad):
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n]), d[20 + n + 8:]


def test_atlas_packt_und_uv_im_platz():
    inseln = {("a",): {"s": (0.0, 8.0), "y": (0.0, 5.0), "dichte": 1.0},
              ("b",): {"s": (0.0, 6.0), "y": (0.0, 3.0), "dichte": 1.0},
              ("c",): {"s": (1.0, 1.6), "y": (0.5, 1.0), "dichte": 2.5}}
    at = fs.atlas_planen(inseln, 512, 4)
    assert at["_k"] > 10
    rects = []
    for k, i in inseln.items():
        pl = at[k]
        assert pl["x0"] >= 4 and pl["y0"] >= 4 and pl["x0"] + pl["w"] <= 508 and pl["y0"] + pl["h"] <= 508
        rects.append((pl["x0"] - 4, pl["y0"] - 4, pl["x0"] + pl["w"] + 4, pl["y0"] + pl["h"] + 4))
        uv = fs.uv(i, pl, 512, [i["s"][0], i["s"][1]], [i["y"][1], i["y"][0]])
        assert np.allclose(uv[0] * 512, [pl["x0"], pl["y0"]], atol=1e-6)            # links oben
        assert np.all(uv[1] * 512 <= [pl["x0"] + pl["w"] + 1e-6, pl["y0"] + pl["h"] + 1e-6])
    assert at[("c",)]["k"] == pytest.approx(2.5 * at["_k"])
    for i in range(len(rects)):                     # keine Überlappung (Saum eingerechnet)
        for j in range(i + 1, len(rects)):
            a, b = rects[i], rects[j]
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_plan_fassade_pruefung():
    with pytest.raises(ValueError, match="fassade: unbekannter"):
        bg.plan_vollstaendig({"fassade": {"farbe": 1}})
    with pytest.raises(ValueError, match="1024"):
        bg.plan_vollstaendig({"fassade": {"groesse": 2048}})
    with pytest.raises(ValueError, match="eindeutigen"):
        bg.plan_vollstaendig({"fassade": {"material": "Plaster"}})
    p = bg.plan_vollstaendig({"name": "haus_x", "fassade": True})
    assert p["fassade"]["material"] == "haus_x_Atlas" and p["fassade"]["groesse"] == 1024
    assert bg.plan_vollstaendig({})["fassade"] is None


def test_putzflaechen_im_atlas_ohne_ziegelgeometrie():
    b = gebaut(HAUS)
    d = next(k for k, _ in b.knoten() if k.name == "Body").netz.daten()
    mat = "probehaus_Atlas"
    assert mat in d
    assert "Brick" not in d                                    # Ziegelstellen sind gemalt, keine Steine
    uv = d[mat]["UV"]
    assert uv.min() >= 0.0 and uv.max() <= 1.0                  # alle Flächen in Atlas-Koordinaten
    assert np.allclose(d[mat]["C"], 1.0)                        # Farbregel: COLOR_0 neutral bei eigener Textur
    arten = {k[0] for k in b.fassade["inseln"]}
    assert arten == {"aussen", "feld", "innen", "decke", "boden"}
    tief = [f for w in b.fassade["waende"].values() for f in w["felder"] if f["tief"]]
    assert tief and all(f["y0"] >= 0.35 for f in tief)          # über dem Sockel
    gruende = {f["grund"] for w in b.fassade["waende"].values() for f in w["felder"]}
    assert gruende <= {"unter_fensterbank", "tuerlaibung", "spritzwasser", "ecke_oben"}


def test_glb_textur_eingebettet_und_lod_gleich(tmp_path):
    info = bg.liefern(HAUS, tmp_path, budget=(7400, 1300), log=lambda *_: None)
    assert info["stufen"][0]["im_budget"] and info["stufen"][1]["im_budget"]
    bilder = []
    for datei in ("modell.glb", "modell_lod1.glb"):
        j, binr = glb_lesen(tmp_path / datei)
        m = next(m for m in j["materials"] if m["name"] == "probehaus_Atlas")
        assert m["pbrMetallicRoughness"]["baseColorFactor"] == [1.0, 1.0, 1.0, 1.0]
        tex = j["textures"][m["pbrMetallicRoughness"]["baseColorTexture"]["index"]]
        im = j["images"][tex["source"]]
        assert im["mimeType"] == "image/png"
        v = j["bufferViews"][im["bufferView"]]
        png = binr[v["byteOffset"]:v["byteOffset"] + v["byteLength"]]
        from PIL import Image
        assert Image.open(io.BytesIO(png)).size == (256, 256)
        bilder.append(png)
        # Patina nur einmal: Knoten und Materialien tragen die Kennung, ein zweiter Lauf wird verweigert
        body = next(n for n in j["nodes"] if n["name"] == "Body")
        assert body["extras"]["knetomati"]["patina"]["stufe"] == "alt"
        assert m["extras"]["knetomati"]["patina"]["schicht"] == "textur"
    assert bilder[0] == bilder[1]                               # LOD0 und LOD1 teilen dasselbe Bild
    with pytest.raises(ValueError, match="schon angewendet"):
        pt.patina("alt").datei(tmp_path / "modell.glb", tmp_path / "zweimal.glb")
    g = json.loads((tmp_path / "beilagen" / "grundriss.json").read_text())
    erg = gr.pruefen(tmp_path / "modell.glb", g)
    assert erg["ok"], [p for p in erg["punkte"] if not p["ok"]]


def test_textur_spuren_mit_grund():
    """Außenwand: unten (Feuchte, Spritzschmutz) dunkler als in der Mitte; unter der Fensterbank dunkler als
    daneben; Ziegelfeld rötlich; innen heller als außen (gekalkt)."""
    b = gebaut(HAUS)
    fa = b.fassade
    key = ("aussen", 0)
    ins = fa["inseln"][key]
    from PIL import Image
    bild = np.asarray(Image.open(io.BytesIO(b.texturen["probehaus_Atlas"])).convert("RGB"), float) / 255
    pl, n = fa["atlas"][key], 256

    def farbe(s, y, ins=ins, pl=pl):
        u = fs.uv(ins, pl, n, [s], [y])[0] * n
        return bild[int(u[1]), int(u[0])]
    sock = ins["y"][0]
    unten = np.mean([farbe(s, sock + 0.08) for s in np.linspace(0.3, 7.0, 25)], 0)
    mitte = np.mean([farbe(s, 3.2) for s in np.linspace(0.3, 7.0, 25)], 0)
    assert unten.mean() < mitte.mean() - 0.03
    # Fenster vorn bei abstand 1.22: Fensterbank-Enden bei 1.22 ± 0.64, darunter Laufspur
    lauf = np.mean([farbe(s, 0.85) for s in (0.58, 0.6, 1.84, 1.86)], 0)
    frei = np.mean([farbe(s, 0.85) for s in (2.6, 2.7, 4.6, 4.7)], 0)
    assert lauf.mean() < frei.mean()
    w0 = fa["waende"][0]
    feld = next((f for f in w0["felder"] if f["tief"]), None) or next(
        f for w in fa["waende"].values() for f in w["felder"] if f["tief"])
    ri = next(r for r, w in fa["waende"].items() if feld in w["felder"])
    kf = next(k for k in fa["inseln"] if k[0] == "feld" and k[1] == ri)
    insf, plf = fa["inseln"][kf], fa["atlas"][kf]
    mitte_feld = fs.uv(insf, plf, n, [(feld["s0"] + feld["s1"]) / 2], [(feld["y0"] + feld["y1"]) / 2])[0] * n
    q = bild[int(mitte_feld[1]) - 3:int(mitte_feld[1]) + 4, int(mitte_feld[0]) - 3:int(mitte_feld[0]) + 4]
    assert q[..., 0].mean() > q[..., 2].mean() + 0.05            # Ziegel/Grobputz statt Putzfarbe
    ki = ("innen", 0, -1)
    inn = fs.uv(fa["inseln"][ki], fa["atlas"][ki], n, [2.0], [2.0])[0] * n
    assert bild[int(inn[1]), int(inn[0])].mean() > mitte.mean()


def test_ohne_fassade_wie_bisher():
    """Ohne ``fassade`` bleibt alles beim Alten: Ziegel als Geometrie, keine Textur, Dachraster 0,6 m."""
    plan = {k: v for k, v in HAUS.items() if k != "fassade"}
    b = gebaut(plan)
    d = next(k for k, _ in b.knoten() if k.name == "Body").netz.daten()
    assert "Brick" in d and not b.texturen
    assert "Plaster" in d
    assert bg._profil_quer("blech", 0.0, 2.08, 0) == bg._profil_quer("blech", 0.0, 2.08, 0, 0)
    fein = bg._profil_quer("blech", 0.0, 2.08, 0, 1)
    assert len(fein) == len(bg._profil_quer("blech", 0.0, 2.08, 0)) + 4       # ein Zwischenpunkt je Bahn


def test_patina_ueber_gemeinsamen_einstieg():
    """_patina nutzt patina.patina: Stufe und Regeln kommen von dort (Textur-Material neutral, Glas schwach)."""
    b = gebaut(HAUS)
    assert isinstance(b.patina, pt.Patina)
    assert b.patina.stufe["name"] == "alt"
    assert b.patina.regel("probehaus_Atlas")["art"] == "textur"
    assert b.patina.regel("GlassDark")["staerke"] == pytest.approx(0.25)
    assert b.patina.parameter["griffstellen"]                     # Türgriffe als Griffstellen
