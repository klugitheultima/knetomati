"""Gleis-Baukasten (werkzeuge/blender/bausteine_gleis.py): Schiene, Schwellen, Schotterbett, Gleis-Modul, Gleisjoch,
Weichen, und die Gleis-Prüfungen (core/dienste/gleis.py). Rechenteil ohne Blender, GLB mit Blender headless."""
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

from core.motoren import blender  # noqa: E402
from core.dienste import freilauf as fl  # noqa: E402
from core.dienste import gleis as gp  # noqa: E402
import bausteine as bs  # noqa: E402
import bausteine_gleis as bg  # noqa: E402

mit_blender = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")

SPUR = 0.836


def tris(netz, material=None):
    """GNetz -> Dreiecke (n, 3, 3) (Fächer je Fläche)."""
    out = []
    for idx, m, _ in netz.faces:
        if material is not None and m != material:
            continue
        for k in range(1, len(idx) - 1):
            out.append([netz.verts[idx[0]], netz.verts[idx[k]], netz.verts[idx[k + 1]]])
    return np.array(out, dtype=np.float64).reshape(-1, 3, 3)


def alles(teile, ohne=("Zerstoert",), art="links"):
    """Alle Teile in Modellkoordinaten; der Signalkopf (eigener Knotenrahmen) wird an seinen Drehpunkt gesetzt."""
    out = []
    for k, v in teile.items():
        if k in ohne:
            continue
        t = tris(v)
        if k == "Weichensignal":
            sx, sy, sz = bg.WEICHE_STANDARD["signal"]
            if art != "y":                                       # 90° um y wie im Knoten
                t = np.stack([t[..., 2], t[..., 1], -t[..., 0]], axis=-1)
            t = t + np.array([sx, sy + bg.WEICHE_STANDARD["planum"], sz])
        out.append(t)
    return np.concatenate(out)


def _glb_json(pfad):
    d = Path(pfad).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


# ---------------------------------------------------------------------------------------------------------------------
# Rechenteil

def test_registriert():
    for art in ("gleis_schiene", "gleis_schwelle", "schotterbett", "gleis", "gleisjoch", "weiche"):
        assert art in bs.STANDARD and art in bs.BAUER
    with pytest.raises(ValueError, match="Radius"):
        bg.gleis(radius=40.0)
    with pytest.raises(ValueError, match="detail"):
        bg.gleis(detail="hoch")


@pytest.mark.parametrize("detail,budget", [("voll", 1500), ("mittel", 1200), ("einfach", 840)])
@pytest.mark.parametrize("art", ["beton", "holz"])
def test_gleis_budget_und_raster(detail, budget, art):
    teile, info = bg.gleis(detail=detail, schwelle_art=art)
    assert info["dreiecke"]["gesamt"] <= budget
    assert info["schwellen"] == 38
    lagen = bg.schwellen_lagen(25.0)
    assert lagen[0] == pytest.approx(25.0 / 38 / 2, abs=1e-9)
    assert np.diff(lagen) == pytest.approx(np.full(37, 25.0 / 38), abs=1e-9)
    p = np.array(teile["Schotter"].verts)
    assert p[:, 2].max() == pytest.approx(12.5) and p[:, 2].min() == pytest.approx(-12.5)
    assert p[:, 1].min() == pytest.approx(-0.74) and p[:, 0].max() == pytest.approx(2.6)


def test_gleis_schienenmitten_und_lichtraum():
    teile, _ = bg.gleis()
    kopf = tris(teile["Schienen"], "SteelWorn")
    for z in (12.0, 0.3, -12.0):
        assert gp.schienenmitten(kopf, z) == pytest.approx([-SPUR, SPUR], abs=1e-4)
    r = gp.lichtraum(alles(teile))
    assert r["ok"] and r["im_lichtraum"] == 0
    # Bogen: entbogen wieder ±0,836
    t60, _ = bg.gleis(radius=60.0)
    k60 = gp.entbiegen_punkte(tris(t60["Schienen"], "SteelWorn"), 60.0, "links")
    assert gp.schienenmitten(k60, -6.0) == pytest.approx([-SPUR, SPUR], abs=1e-4)


@pytest.mark.parametrize("radius,seite", [(0.0, "links"), (60.0, "links"), (60.0, "rechts"), (120.0, "rechts")])
def test_gleis_stoss_buendig(radius, seite):
    teile, info = bg.gleis(radius=radius, seite=seite)
    t = alles(teile)
    ende = gp.bogen_ende(radius, seite)
    b = info["anschluesse"]["Anschluss_B"]["translation"]
    assert [b[0], b[2]] == pytest.approx([ende["x"], ende["z"]], abs=1e-5)
    r = gp.stoss(t, t, ende)
    assert r["ok"], r
    # Der Bogen ist das gerade Modul im Kurvenbauer: gleiche Punkte
    gerade, _ = bg.gleis()
    if radius:
        gebogen = gp.biegen_punkte(alles(gerade), radius, seite)
        assert np.abs(gebogen - t).max() < 1e-6


def test_r60_marker_wie_bestand():
    """Ende B eines 25-m-Moduls auf R60 links (Bestandsmarker Anschluss_C der Weiche)."""
    _, info = bg.gleis(radius=60.0)
    b = info["anschluesse"]["Anschluss_B"]
    assert b["translation"] == pytest.approx([-5.133419, 0.0, -11.782879], abs=1e-5)
    assert b["rotation"] == pytest.approx([0.0, 0.20682956, 0.0, 0.97837698], abs=1e-7)


def test_stoss_erkennt_versatz():
    teile, _ = bg.gleis()
    t = alles(teile)
    r = gp.stoss(t, t + np.array([0.005, 0.0, 0.0]), gp.bogen_ende(0.0))
    assert not r["ok"] and r["max_b_zu_a_m"] == pytest.approx(0.005, abs=1e-4)


def test_biegen_entbiegen():
    p = np.array([[0.836, 0.0, 12.5], [-2.6, -0.74, 0.0], [1.0, 0.2, -12.5]])
    for seite in ("links", "rechts"):
        q = gp.biegen_punkte(p, 60.0, seite)
        assert gp.entbiegen_punkte(q, 60.0, seite) == pytest.approx(p, abs=1e-9)
        assert q[0] == pytest.approx(p[0])           # Anfang A bleibt


def test_schwellen_varianten_und_arten():
    a = bg.schwelle("beton", "voll", seed=1, nummer=3)
    b = bg.schwelle("beton", "voll", seed=2, nummer=3)
    h = bg.schwelle("holz", "voll", seed=1, nummer=3)
    assert a.verts != b.verts or a.farben != b.farben
    assert "Concrete" in a.materialien and "Wood" in h.materialien
    mn, mx = a.bbox()
    assert mn[1] == pytest.approx(-0.34, abs=0.02) and mx[0] - mn[0] == pytest.approx(2.6, abs=0.03)


def test_schotter_bewachsen_nahtlos():
    """Bewachsen färbt nur außerhalb der Schienen und blendet zu den Modulenden aus (nahtlos zu sauber)."""
    for u in (-2.0, 0.0, 2.0):
        for s in (0.0, 25.0):
            assert bg.schotter_farbe(s, u, -0.3, 25.0, "bewachsen") == pytest.approx(
                bg.schotter_farbe(s, u, -0.3, 25.0, "sauber"), abs=1e-9)
    assert bg.schotter_farbe(12.5, 0.0, -0.23, 25.0, "bewachsen") != bg.schotter_farbe(12.5, 0.0, -0.23, 25.0,
                                                                                         "sauber")


def test_normalen_aussen():
    """Schienen (profil_zug) und Zungen zeigen nach außen (Rückseiten-Culling im Spiel)."""
    teile, _ = bg.gleis()
    assert bg._orient_volumen(teile["Schienen"]) > 0
    w, _ = bg.weiche({"art": "links"})
    assert bg._orient_volumen(w["Zungen"]) > 0
    assert bg._orient_volumen(bg.schiene(10.0)) > 0


def test_gleisjoch_symmetrisch():
    teile, info = bg.gleisjoch()
    assert info["schwellen"] == 19 and info["symmetrisch"]
    assert info["hoehe_m"] == pytest.approx(0.34)
    lagen = np.array(bg.schwellen_lagen(12.5))
    assert lagen + lagen[::-1] == pytest.approx(np.full(19, 12.5), abs=1e-9)      # Raster symmetrisch
    sw = np.array(teile["Schwellen"].verts)                  # Lagevarianten je Schwelle: wenige Millimeter
    assert sw[:, 2].max() == pytest.approx(-sw[:, 2].min(), abs=0.01)
    sch = np.array(teile["Schienen"].verts)
    assert sch[:, 2].max() == pytest.approx(-sch[:, 2].min(), abs=1e-6)
    # Joch an Joch: Teilung läuft über den Stoß weiter
    lagen = bg.schwellen_lagen(12.5)
    assert 12.5 - lagen[-1] + lagen[0] == pytest.approx(25.0 / 38, abs=1e-9)
    t = alles(teile)
    assert gp.stoss(t, t, {"x": 0.0, "z": -6.25, "drehung_grad": 0.0}, laenge=12.5)["ok"]
    v = bg.joch_vorschlag()
    assert v["raster_passt"] and v["joche_je_modul"] == 2


def test_gleisjoch_sparfassung():
    """Fahrzeugladung: ein Abschnitt je Schiene und Fernprofil - gleiche Hülle, gleiches Raster, gleicher Stoß."""
    voll, iv = bg.gleisjoch(detail="mittel", laschen=False)
    spar, isp = bg.gleisjoch(detail="mittel", laschen=False, stuetz=12.5, profil="fern")
    assert isp["dreiecke"]["gesamt"] < iv["dreiecke"]["gesamt"]
    assert isp["dreiecke"]["Schwellen"] == iv["dreiecke"]["Schwellen"]
    assert isp["schwellen"] == 19 and isp["symmetrisch"]
    a, b = alles(voll), alles(spar)
    assert b.reshape(-1, 3).min(0) == pytest.approx(a.reshape(-1, 3).min(0), abs=1e-6)
    assert b.reshape(-1, 3).max(0) == pytest.approx(a.reshape(-1, 3).max(0), abs=1e-6)
    assert gp.stoss(b, b, {"x": 0.0, "z": -6.25, "drehung_grad": 0.0}, laenge=12.5)["ok"]
    # stapelbar: Unterkante genau 0,34 m unter SO (keine Senkung der Lagevarianten)
    assert a.reshape(-1, 3)[:, 1].min() == pytest.approx(-0.34, abs=1e-9)
    with pytest.raises(ValueError):
        bg.gleisjoch(profil="dick")


@pytest.mark.parametrize("art", ["links", "rechts", "y"])
@pytest.mark.parametrize("detail,budget", [("voll", 2100), ("mittel", 1700), ("einfach", 1350)])
def test_weiche_budget(art, detail, budget):
    _, info = bg.weiche({"art": art, "detail": detail})
    assert info["dreiecke"]["ruhe"] <= budget
    assert info["dreiecke"]["zerstoert_sichtbar"] <= 2200


def test_weiche_anschluesse():
    _, li = bg.weiche({"art": "links"})
    _, re = bg.weiche({"art": "rechts"})
    c = li["anschluesse"]["Anschluss_C"]
    assert c["translation"] == pytest.approx([-5.133419, 0.0, -11.782879], abs=1e-5)
    assert c["rotation"] == pytest.approx([0.0, 0.20682956, 0.0, 0.97837698], abs=1e-7)
    cr = re["anschluesse"]["Anschluss_C"]["translation"]
    assert cr == pytest.approx([5.133419, 0.0, -11.782879], abs=1e-5)
    _, y = bg.weiche({"art": "y"})
    assert set(y["anschluesse"]) == {"Anschluss_A", "Anschluss_B_L", "Anschluss_C_R"}


def _zungen_abstaende(teile, hub):
    z = tris(teile["Zungen"])
    fest = np.concatenate([tris(teile["Gleis"], m) for m in ("Rust", "SteelWorn")])
    fest = fest[fest[:, :, 1].min(1) > -0.06]                      # Kopfbereich
    z = z[(z[:, :, 1].min(1) > -0.06) & (z[:, :, 2].min(1) > 7.9)]  # ohne Wurzel (Stoß zur Zwischenschiene)
    out = {}
    for pose, dx in (("ruhe", 0.0), ("clip", hub)):
        t = z + np.array([dx, 0.0, 0.0])
        for seite, m in (("L", t[:, :, 0].mean(1) < 0), ("R", t[:, :, 0].mean(1) >= 0)):
            out[pose + seite] = fl.abstand(t[m], fest, grenze=0.3)
    return out


@pytest.mark.parametrize("art,hub", [("links", -0.12), ("rechts", 0.12), ("y", 0.12)])
def test_zungen_liegen_an_und_stehen_ab(art, hub):
    teile, _ = bg.weiche({"art": art})
    a = _zungen_abstaende(teile, hub)
    for k, r in a.items():
        assert not r["schnitt"], (k, r)
    werte = {k: r["abstand_m"] for k, r in a.items()}
    # je Stellung eine Zunge anliegend (< 2 cm), die andere offen (>= 11 cm)
    for pose in ("ruhe", "clip"):
        paar = sorted([werte[pose + "L"], werte[pose + "R"]])
        assert paar[0] < 0.02 and paar[1] >= 0.11, (pose, werte)


@pytest.mark.parametrize("art", ["links", "rechts", "y"])
def test_weiche_lichtraum_und_stoss(art):
    teile, info = bg.weiche({"art": art})
    t = alles(teile, art=art)
    assert gp.lichtraum(t)["ok"]
    g, _ = bg.gleis()
    tg = alles(g)
    # Gleis B -> Weiche A und Weiche-Ausgänge -> Gleis A bündig
    assert gp.stoss(tg, t, gp.bogen_ende(0.0))["ok"]
    for name, a in info["anschluesse"].items():
        if name == "Anschluss_A":
            continue
        x, _, z = a["translation"]
        w = 0.0
        if "rotation" in a:
            w = math.degrees(2 * math.atan2(a["rotation"][1], a["rotation"][3]))
        r = gp.stoss(t, tg, {"x": x, "z": z, "drehung_grad": w}, toleranz=1e-3)
        assert r["ok"], (name, r)


def test_weiche_zerstoert_signal_am_boden():
    teile, _ = bg.weiche({"art": "links"})
    z = np.array(teile["Zerstoert"].verts)
    assert z[:, 2].max() <= 12.5 + 1e-6
    a = np.array(teile["Antrieb"].verts)
    assert a[:, 2].max() <= 12.5 and a[:, 2].min() >= -12.5


# ---------------------------------------------------------------------------------------------------------------------
# GLB (Blender)

@mit_blender
def test_glb_weiche_ohne_vorlage(tmp_path):
    glb = tmp_path / "w.glb"
    spec = {"art": "weiche", "parameter": {"art": "links", "detail": "mittel"}, "ausgabe": str(glb)}
    info = blender.ausfuehren("bausteine_gleis.py", json.dumps(spec))
    assert not info["nicht_zugeordnet"]
    j = _glb_json(glb)
    namen = {n["name"]: n for n in j["nodes"]}
    for k in ("Weiche", "Gleis", "Zungen", "Antrieb", "Weichensignal", "Weiche_zerstoert",
              "Anschluss_A", "Anschluss_B", "Anschluss_C"):
        assert k in namen
    z = namen["Weiche_zerstoert"]
    assert z["extras"]["zustand"] == "zerstoert"
    assert z["extensions"]["KHR_node_visibility"]["visible"] is False
    assert {a["name"] for a in j["animations"]} == {"Weiche_Gerade", "Weiche_Abzweig"}
    mk = gp.anschluesse(glb)
    assert mk["Anschluss_C"]["lage"] == pytest.approx([-5.133419, 0.0, -11.782879], abs=1e-5)
    assert mk["Anschluss_C"]["drehung_grad"] == pytest.approx(math.degrees(25.0 / 60.0), abs=1e-4)
    t = fl.dreiecke(glb, ["Weiche"])
    assert len(t) <= 1700 and gp.lichtraum(t)["ok"]


@mit_blender
def test_glb_gleis_zwei_module(tmp_path):
    glb = tmp_path / "g.glb"
    spec = {"art": "gleis", "parameter": {}, "ausgabe": str(glb)}
    info = blender.ausfuehren("bausteine_gleis.py", json.dumps(spec))
    assert info["dreiecke"]["gesamt"] <= 1500
    t = fl.dreiecke(glb, ["Gleis"])
    assert gp.stoss(t, t, gp.bogen_ende(0.0))["ok"]
    tb = gp.biegen_punkte(t, 60.0, "links")
    assert gp.stoss(tb, tb, gp.bogen_ende(60.0, "links"))["ok"]
    m = gp.dreiecke_nach_material(glb, ["Gleis"])
    assert gp.schienenmitten(m["SteelWorn"], 0.3) == pytest.approx([-SPUR, SPUR], abs=1e-4)
    j = _glb_json(glb)
    prim = j["meshes"][0]["primitives"][0]
    assert "TEXCOORD_0" in prim["attributes"] and "COLOR_0" in prim["attributes"]
