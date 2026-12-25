"""Schild- und Schrift-Baustein (werkzeuge/blender/schild.py): Schrift als Textur, Mindestgröße, Kontrast, Parole,
Einsetzen in eine GLB (sticker_flaeche)."""
import io
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import schild as S  # noqa: E402
from core.dienste import glb_skin  # noqa: E402

pytestmark = pytest.mark.skipif(not any((o / S.SCHRIFT_NAME).is_file() for o in S.SCHRIFT_ORTE),
                                reason="DejaVu-Schrift nicht installiert")


def test_kontrast_nach_wcag():
    assert S.kontrast("#FFFFFF", "#000000") == pytest.approx(21.0, abs=0.01)
    assert S.kontrast("#777777", "#777777") == pytest.approx(1.0)
    assert S.kontrast((255, 255, 255), (1.0, 1.0, 1.0)) == pytest.approx(1.0)      # 0..255 und 0..1
    assert 3.0 < S.kontrast("#F2F2EE", "#3D7F45") < 4.5                           # große Schrift: reicht
    assert S.mindest_versal_m(3.0) == pytest.approx(0.03)


def test_bild_seitenverhaeltnis_und_schrift_vorhanden():
    s = S.schild_textur("FAHRPLAN", breite_m=1.2, hoehe_m=0.4, farbe_text="#101010", farbe_grund="#F0F0F0")
    assert s["breite_px"] == 1024 and abs(s["hoehe_px"] / s["breite_px"] - 0.4 / 1.2) < 0.01
    rgb = s["rgb"]
    dunkel = rgb.mean(-1) < 0.1
    assert 0.05 < dunkel.mean() < 0.6                                   # Schrift da, Grund überwiegt
    zeilen = np.nonzero(dunkel.any(1))[0]
    assert abs((zeilen.min() + zeilen.max()) / 2 - s["hoehe_px"] / 2) < 0.08 * s["hoehe_px"]   # senkrecht mittig
    i = s["info"]
    assert i["ok"] and i["versal_m"] >= 0.03 and i["schrift"] == S.SCHRIFT_NAME
    from PIL import Image
    assert Image.open(io.BytesIO(s["png"])).size == (s["breite_px"], s["hoehe_px"])


def test_mindestgroesse_kontrast_und_zeilen_werden_geprueft():
    with pytest.raises(S.SchildFehler, match="zu klein"):
        S.schild_textur("TYPSCHILD", breite_m=0.10, hoehe_m=0.03)
    with pytest.raises(S.SchildFehler, match="Kontrast"):
        S.schild_textur("GRAU", breite_m=1.0, hoehe_m=0.3, farbe_text="#777777", farbe_grund="#888888")
    with pytest.raises(S.SchildFehler, match="Zeilen"):
        S.schild_textur(["A", "B", "C"], breite_m=1.0, hoehe_m=1.0, max_zeilen=2)
    s = S.schild_textur("GRAU", breite_m=1.0, hoehe_m=0.3, farbe_text="#777777", farbe_grund="#888888",
                        pruefen=False)
    assert not s["info"]["ok"] and s["info"]["fehler"]
    # aus 1 m Abstand reicht 1 cm
    assert S.schild_textur("KLEIN", breite_m=0.10, hoehe_m=0.03, lese_abstand_m=1.0, min_texel=8)["info"]["ok"]


def test_umbruch_nur_wenn_deutlich_groesser():
    breit = S.schild_textur("ZWEI WORTE", breite_m=3.0, hoehe_m=0.4)
    assert breit["info"]["zeilen"] == ["ZWEI WORTE"]
    hoch = S.schild_textur("ZWEI WORTE", breite_m=1.0, hoehe_m=0.8)
    assert hoch["info"]["zeilen"] == ["ZWEI", "WORTE"]
    assert S.schild_textur("ZWEI WORTE", breite_m=1.0, hoehe_m=0.8, umbrechen=False)["info"]["zeilen"] == \
        ["ZWEI WORTE"]


def test_umlaut_wird_nicht_abgeschnitten():
    sa = S.schild_textur("AAA", breite_m=1.0, hoehe_m=0.8, umbrechen=False)
    sb = S.schild_textur("ÄÄÄ", breite_m=1.0, hoehe_m=0.8, umbrechen=False)
    assert sa["info"]["versal_px"] == sb["info"]["versal_px"]             # Breite begrenzt: gleiche Größe
    a, b = sa["rgb"].mean(-1) < 0.3, sb["rgb"].mean(-1) < 0.3
    # sehr hohe Schrift (Höhe begrenzt): die Punkte passen trotzdem aufs Schild
    hoch = S.schild_textur("ÄÄÄ", breite_m=1.0, hoehe_m=0.4, umbrechen=False)["rgb"].mean(-1) < 0.3
    assert not hoch[0].any() and not hoch[-1].any()
    assert b.sum() > a.sum() * 1.03                                      # Punkte sind da
    assert np.nonzero(b.any(1))[0].min() < np.nonzero(a.any(1))[0].min()  # und ragen über die Versalien


def test_alterung_nur_an_kanten_und_schrauben():
    s = S.schild_textur("WARNUNG", breite_m=1.0, hoehe_m=0.5, farbe_text="#101010", farbe_grund="#E8B010",
                        stufe="alt", schrauben=[(0.1, 0.9)], max_px=512)
    rgb, neu = s["rgb"], S.schild_textur("WARNUNG", breite_m=1.0, hoehe_m=0.5, farbe_text="#101010",
                                          farbe_grund="#E8B010", max_px=512)["rgb"]
    H, W = rgb.shape[:2]
    diff = np.abs(rgb - neu).max(-1)
    innen = diff[int(0.3 * H):int(0.7 * H), int(0.3 * W):int(0.7 * W)]
    rand = np.concatenate([diff[:6].ravel(), diff[-6:].ravel(), diff[:, :6].ravel(), diff[:, -6:].ravel()])
    assert rand.mean() > 5 * max(innen.mean(), 1e-4)                    # kein Fleck ohne Grund mitten im Schild
    assert s["info"]["stufe"] == "alt"


def test_parole_regeln():
    p = S.parole("modell_x", "EINS ZWEI DREI", "#F2F2EE", "#3D7F45", breite_m=2.4, hoehe_m=1.3, max_px=384)
    assert p["material"] == "modell_x_Parole"
    assert len(p["info"]["zeilen"]) <= 2 and p["extras"]["leuchtet"] is False
    assert p["extras"]["farbe_grund"] == "#3D7F45"
    with pytest.raises(S.SchildFehler, match="Großbuchstaben"):
        S.parole("modell_x", "klein", "#FFFFFF", "#000000", breite_m=2.0, hoehe_m=1.0)
    with pytest.raises(S.SchildFehler):
        S.parole("modell_x", "A\nB\nC", "#FFFFFF", "#000000", breite_m=2.0, hoehe_m=1.0)


def _glb_mit_flaeche(pfad, uv=True):
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "Schild", "mesh": 0}],
         "meshes": [{"primitives": []}],
         "materials": [{"name": "Typschild", "alphaMode": "BLEND",
                        "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 0.001]}}],
         "buffers": [{"byteLength": 0}], "bufferViews": [], "accessors": []}
    g = glb_skin.Glb(j, b"")
    prim = {"material": "Typschild", "positionen": np.array([[0, 0, 0], [1, 0, 0], [1, 0.5, 0], [0, 0.5, 0]], float),
            "indizes": np.array([[0, 1, 2], [0, 2, 3]]), "normalen": np.tile([0, 0, 1.0], (4, 1))}
    if uv:
        prim["uv"] = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], float)
    glb_skin.mesh_ersetzen(g, "Schild", [prim])
    g.speichern(pfad)
    return glb_skin.Glb.lesen(pfad)


def test_auf_glb_setzt_deckende_textur(tmp_path):
    g = _glb_mit_flaeche(tmp_path / "a.glb")
    s = S.schild_textur("TYP 7", breite_m=1.0, hoehe_m=0.5)
    S.auf_glb(g, "Typschild", s)
    g.speichern(tmp_path / "b.glb")
    g2 = glb_skin.Glb.lesen(tmp_path / "b.glb")
    m = g2.j["materials"][0]
    assert m["alphaMode"] == "OPAQUE" and m["pbrMetallicRoughness"]["baseColorFactor"] == [1, 1, 1, 1]
    tex = g2.j["textures"][m["pbrMetallicRoughness"]["baseColorTexture"]["index"]]
    assert g2.bild_daten(tex["source"])[:4] == b"\x89PNG"
    assert m["extras"]["knetomati"]["schild"]["text"] == "TYP 7"
    with pytest.raises(ValueError, match="nicht in der GLB"):
        S.auf_glb(g2, "Fehlt", s)
    ohne = _glb_mit_flaeche(tmp_path / "c.glb", uv=False)
    with pytest.raises(ValueError, match="ohne UV"):
        S.auf_glb(ohne, "Typschild", s)


def test_sticker_flaeche_mit_schild_in_blender(tmp_path):
    from core.motoren import blender
    if not blender.blender_bin():
        pytest.skip("Blender nicht gefunden")
    ziel = tmp_path / "sticker.glb"
    erg = blender.baustein("sticker_flaeche", {"breite": 1.2, "hoehe": 0.4, "normale": [0, 0, -1],
                                               "material": "muster_Parole", "name": "Parole"}, ziel)
    assert erg["dreiecke"] == 2
    g = glb_skin.Glb.lesen(ziel)
    p = S.parole("muster", "EINS ZWEI", "#F2F2EE", "#3D7F45", breite_m=1.2, hoehe_m=0.4)
    S.auf_glb(g, p["material"], p)
    g.speichern(tmp_path / "fertig.glb")
    m = next(x for x in glb_skin.Glb.lesen(tmp_path / "fertig.glb").j["materials"] if x["name"] == "muster_Parole")
    assert m["alphaMode"] == "OPAQUE" and m["extras"]["knetomati"]["schild"]["rolle"] == "parole"
