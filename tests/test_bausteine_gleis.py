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


def _zungen_abstaende(teile, hub, info=None):
    """Abstand der Zungenköpfe (ohne Wurzel) zu den festen Schienenköpfen in Ruhe und in der Endlage des ersten Clips
    (``hub`` = Verschiebung). Mit ``info`` (Weichen-Info) in der echten Stellung (drehende Zungen), sonst die Zungen
    quer verschoben (Bewegung „schieben“)."""
    fest = np.concatenate([tris(teile["Gleis"], m) for m in ("Rust", "SteelWorn")])
    fest = fest[fest[:, :, 1].min(1) > -0.06]                      # Kopfbereich
    out = {}
    for pose, dx in (("ruhe", 0.0), ("clip", hub)):
        if info is not None:
            t = tris(bg.zungen_pose(teile, info["zungen"], dx))
        else:
            t = tris(teile["Zungen"]) + np.array([dx, 0.0, 0.0])
        t = t[(t[:, :, 1].min(1) > -0.06) & (t[:, :, 2].min(1) > 7.9)]  # ohne Wurzel (Stoß zur Zwischenschiene)
        for seite, m in (("L", t[:, :, 0].mean(1) < 0), ("R", t[:, :, 0].mean(1) >= 0)):
            out[pose + seite] = fl.abstand(t[m], fest, grenze=0.3)
    return out


@pytest.mark.parametrize("art,hub", [("links", -0.12), ("rechts", 0.12), ("y", -0.12)])
@pytest.mark.parametrize("detail", ["voll", "mittel", "einfach"])
def test_zungen_liegen_an_und_stehen_ab(art, hub, detail):
    """Drehende Zungen: je Stellung liegt eine Zunge spaltfrei an (< 1 mm, auch am gebogenen Backenstrang), die
    andere lässt eine freie Spurrille (≥ 5,5 cm an der engsten Stelle, Spitze 12 cm)."""
    teile, info = bg.weiche({"art": art, "detail": detail})
    assert info["zungen"]["bewegung"] == "drehen"
    a = _zungen_abstaende(teile, hub, info)
    for k, r in a.items():
        assert not r["schnitt"], (k, r)
    werte = {k: r["abstand_m"] for k, r in a.items()}
    for pose in ("ruhe", "clip"):
        paar = sorted([werte[pose + "L"], werte[pose + "R"]])
        assert paar[0] < 0.001 and paar[1] >= 0.055, (pose, werte)


@pytest.mark.parametrize("art,hub", [("links", -0.12), ("rechts", 0.12)])
def test_zungen_schieben_wie_bisher(art, hub):
    teile, info = bg.weiche({"art": art, "zungen_bewegung": "schieben"})
    assert set(teile) == {"Gleis", "Zungen", "Antrieb", "Weichensignal", "Zerstoert"}
    a = _zungen_abstaende(teile, hub)
    werte = {k: r["abstand_m"] for k, r in a.items()}
    for pose in ("ruhe", "clip"):
        paar = sorted([werte[pose + "L"], werte[pose + "R"]])
        assert paar[0] < 0.02 and paar[1] >= 0.11, (pose, werte)


@pytest.mark.parametrize("art", ["links", "rechts", "y"])
def test_zungen_wurzel_fest_ohne_luecke(art):
    """Die Zunge dreht um ihre Wurzel: in jeder Stellung schließt das Wurzelende an die Zwischenschiene an (keine
    Lücke im Gleis), die Spitze wandert um den Hub."""
    teile, info = bg.weiche({"art": art})
    zi = info["zungen"]
    for k in ("L", "R"):
        for v in (0.0, zi["versatz_clip_m"], zi["versatz_clip_m"] / 2):
            st = bg.zungen_stellung(zi, v)
            w = bg._drehen_xz(zi["wurzel_" + k], zi["wurzel_" + k], st[k])
            assert w == pytest.approx(zi["wurzel_" + k], abs=1e-12)
        spitzen = [bg._drehen_xz(zi["spitze_" + k], zi["wurzel_" + k], bg.zungen_stellung(zi, v)[k])[0]
                   for v in (0.0, zi["versatz_clip_m"])]
        assert abs(spitzen[1] - spitzen[0]) == pytest.approx(0.12, abs=1e-9)
    # Wurzelende der Zunge (Ruhe) trifft den Anfang der Zwischenschiene: kleinster Abstand der Köpfe < 1 mm
    gl = tris(teile["Gleis"])
    for k in ("L", "R"):
        z = tris(teile["Zunge_" + k])
        wx, wz = zi["wurzel_" + k]
        nah = z[np.abs(z[:, :, 2].mean(1) - wz) < 0.6]
        g = gl[(gl[:, :, 2].min(1) < wz + 0.6) & (gl[:, :, 2].max(1) > wz - 0.6) & (gl[:, :, 1].min(1) > -0.2)
               & (np.abs(gl[:, :, 0].mean(1) - wx) < 0.3)]
        r = fl.abstand(nah, g, grenze=0.1)
        assert r["abstand_m"] is not None and r["abstand_m"] < 0.001, (k, r)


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


# ---------------------------------------------------------------------------------------------------------------------
# Weichen für die Oberfläche (Weg-UV, Öl, UV aller texturierten Teile), Y-Ruhelage, Zerstört je Stufe, Schultern

def test_uv_weg_gerade_gleich_planar_und_bogen_laeuft_mit():
    w = bg.Weg(25.0)
    a = bg.schotterbett(w, farben=False)
    b = a.kopie().uv_weg(w)
    assert np.allclose(np.array(a.uv, dtype=float), np.array(b.uv, dtype=float), atol=1e-9)
    wb = bg.Weg(25.0, 60.0, "links")
    c = bg.schotterbett(wb, farben=False).uv_weg(wb)
    # Gleismitte (u = 0) überall bei UV-u = 0, am Ende 5 ganze Kacheln (nahtlos zum gedrehten Anschlussgleis)
    for (idx, _, _), uv in zip(c.faces, c.uv):
        for i, (uu, vv) in zip(idx, uv):
            s, q = wb.projektion(c.verts[i][0], c.verts[i][2])
            assert uu == pytest.approx(q / 5.0, abs=1e-9)
            assert vv == pytest.approx((s - 12.5) / 5.0, abs=1e-9)


@pytest.mark.parametrize("art", ["links", "rechts", "y"])
def test_weiche_texturierte_teile_haben_uv(art):
    teile, _ = bg.weiche({"art": art, "schotter_uv": "weg", "schotter_oel": 0.0})
    for name, netz in teile.items():
        for (idx, m, _), uv in zip(netz.faces, netz.uv):
            if m in ("Rust", "Concrete", "Ballast"):
                assert uv is not None and len(uv) == len(idx), (name, m)


def test_weiche_langschwellen_ohne_rostfahnen():
    """Lange Weichenschwellen: Beton-UV gedreht, quer eng um die Kachelmitte (die Rostfahnen der Textur liegen bei
    u = 0,5 ± 0,279 und fallen nicht auf sie)."""
    teile, _ = bg.weiche({"art": "links"})
    g = teile["Gleis"]
    us = []
    for (idx, m, _), uv in zip(g.faces, g.uv):
        xs = [g.verts[i][0] for i in idx]
        if m == "Concrete" and max(xs) - min(xs) > 2.65:                     # nur lange Schwellen sind so lang
            us += [u for u, _ in uv]
    assert us and min(us) > 0.44 and max(us) < 0.56


def test_weiche_zweig_uv_und_oel():
    teile, _ = bg.weiche({"art": "links", "schotter_uv": "weg", "schotter_oel": 0.0})
    teile0, _ = bg.weiche({"art": "links"})
    geo = bg.weiche_geometrie({"art": "links"})
    wz = geo["wege"]["zweig"]
    g = teile["Gleis"]
    # Schotter nahe C: UV-u = Querlage zum Zweig (Ölstreifen der Textur unter der Zweigmitte)
    n = 0
    for (idx, m, _), uv in zip(g.faces, g.uv):
        if m != "Ballast":
            continue
        for i, (uu, vv) in zip(idx, uv):
            x, _, z = g.verts[i]
            s, q = wz.projektion(x, z)
            if s > 20 and abs(q) < 2.7 and x < -2.65:            # nur das Zweigbett (außerhalb des Hauptbetts)
                assert uu == pytest.approx(q / 5.0, abs=1e-6)
                n += 1
    assert n > 10
    # ohne Öl in der Vertexfarbe: Gleismitte nicht dunkler als ±0,5 m (mit Öl deutlich dunkler)
    def mitte_zu_rand(t):
        f = {}
        for (idx, m, _), fa in zip(t["Gleis"].faces, t["Gleis"].farben):
            if m != "Ballast":
                continue
            for i, c in zip(idx, fa):
                x, y, z = t["Gleis"].verts[i]
                if 3.0 < z < 10.0 and y > -0.3:
                    f.setdefault(round(x, 2), []).append(c[1])
        return np.mean(f[0.0]) / np.mean(f[0.5])
    assert mitte_zu_rand(teile) > 0.97
    assert mitte_zu_rand(teile0) < 0.8


def test_y_ruhelage_links():
    """Y-Weiche: in Ruhe liegt die rechte Zunge an (Fahrweg nach links, Anschluss_B_L), der Clip schiebt um −Hub."""
    teile, info = bg.weiche({"art": "y"})
    assert info["zungen"]["anliegend_in_ruhe"] == "rechts"
    assert info["zungen"]["versatz_clip_m"] == pytest.approx(-0.12)
    a = _zungen_abstaende(teile, -0.12, info)
    assert a["ruheR"]["abstand_m"] < 0.001 and a["ruheL"]["abstand_m"] >= 0.055
    assert a["clipL"]["abstand_m"] < 0.001 and a["clipR"]["abstand_m"] >= 0.055


@pytest.mark.parametrize("art,budgets", [("links", (2200, 1700, 1350)), ("y", (2200, 1800, 1450))])
def test_weiche_zerstoert_je_stufe_im_budget(art, budgets):
    for detail, b in zip(("voll", "mittel", "einfach"), budgets):
        _, info = bg.weiche({"art": art, "detail": detail, "zerstoert_budget": b})
        assert info["dreiecke"]["zerstoert_sichtbar"] <= b, (detail, info["dreiecke"])


def test_schwelle_schultern():
    ohne = bg.schwelle("beton", "voll", 1, 0, platten="mittel")
    gleich = bg.schwelle("beton", "voll", 1, 0, platten="mittel", schultern=False)
    assert ohne.verts == gleich.verts and ohne.faces == gleich.faces
    for detail, platten, sch, soll in (("voll", "mittel", "voll", 94), ("mittel", "mittel", True, 46),
                                       ("einfach", "flach", "einfach", 30)):
        t = bg.schwelle("beton", detail, 1, 0, platten=platten, platten_material="SteelDark", stirnseiten=True,
                        schultern=sch)
        assert t.dreiecke() == soll
        mn, mx = t.bbox()
        assert mx[1] - mn[1] == pytest.approx(0.21, abs=1e-6)        # Hülle mit Schultern 0,21 m wie verlangt
    k = bg.GNetz("k")
    for seite in (-1.0, 1.0):
        bg._schulter(k, 0.666 * seite, seite, -0.18, "Concrete")
    assert bg._orient_volumen(k) > 0
    # Holz: keine Schultern
    assert bg.schwelle("holz", "voll", 1, 0, schultern="voll").dreiecke() == bg.schwelle("holz", "voll", 1, 0).dreiecke()


def test_y_signal_und_antrieb_neben_dem_lichtraum_beider_zweige():
    """Y: Signalkopf (Drehpunkt fest bei x = −2,3) in beiden Neigungen (±45°) und Antrieb bleiben außerhalb des
    Lichtraums beider Zweige (entbogen); der Mast reicht über den Kopf (Hülle ≥ 1,8 m)."""
    for detail in ("voll", "einfach"):
        teile, _ = bg.weiche({"art": "y", "detail": detail})
        sig = tris(teile["Weichensignal"])
        sx, sy, sz = bg.WEICHE_STANDARD["signal"]
        an = tris(teile["Antrieb"])
        for grad in (45.0, -45.0):
            c, s = math.cos(math.radians(grad)), math.sin(math.radians(grad))
            r = np.stack([sig[..., 0] * c - sig[..., 1] * s, sig[..., 0] * s + sig[..., 1] * c, sig[..., 2]], -1)
            r = r + np.array([-sx, sy + bg.WEICHE_STANDARD["planum"], sz])
            t = np.concatenate([r, an])
            for seite in ("links", "rechts"):
                tz = gp.entbiegen_punkte(t.reshape(-1, 3), 60.0, seite).reshape(-1, 3, 3)
                assert gp.lichtraum(tz)["ok"], (detail, grad, seite)
        assert an[..., 1].max() - (-0.74) >= 1.8
    # links/rechts unverändert: Antrieb bei 2,15, Mast unter dem Kopf
    teile, _ = bg.weiche({"art": "links"})
    a = tris(teile["Antrieb"])
    assert a[..., 0].max() == pytest.approx(2.865, abs=1e-6)          # Handkurbel-Stutzen bei 2,785 + 0,08
    assert a[..., 1].max() == pytest.approx(-0.64 + 1.5 - 0.16, abs=1e-6)


@pytest.mark.parametrize("art", ["links", "rechts", "y"])
def test_kabelkanal_liegt_auf_der_schotterschulter(art):
    """Der Kabelkanal neben dem Antrieb schwebt nicht: Unterkante unter der Schotteroberfläche an seiner Außenkante,
    Oberkante darüber."""
    teile, _ = bg.weiche({"art": art})
    q = bg._weiche_param({"art": art})
    sx = 1.0 if q["antrieb_seite"] > 0 else -1.0
    dx = q["antrieb_x"] - 2.15
    v = np.asarray(teile["Antrieb"].verts)
    xa = v[:, 0] * sx
    sel = v[(xa > 2.4 + dx - 1e-6) & (xa < 2.5 + dx + 1e-6) & (v[:, 1] < -0.2)]
    assert len(sel) >= 6
    schotter = tris(teile["Gleis"], "Ballast")

    def hoehe(x, z):          # höchste Schotterfläche senkrecht über/unter (x, z)
        a, b, c = schotter[:, 0], schotter[:, 1], schotter[:, 2]
        d = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
        ok = np.abs(d) > 1e-12
        d = np.where(ok, d, 1.0)
        l1 = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / d
        l2 = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / d
        l3 = 1 - l1 - l2
        drin = ok & (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
        return (l1 * a[:, 1] + l2 * b[:, 1] + l3 * c[:, 1])[drin].max()
    z0, z1 = sel[:, 2].min(), sel[:, 2].max()
    for z in (z0 + 0.01, (z0 + z1) / 2, z1 - 0.01):
        aussen = hoehe(sx * (2.5 + dx) - sx * 0.005, z)
        innen = hoehe(sx * (2.4 + dx) + sx * 0.005, z)
        assert sel[:, 1].min() < aussen and sel[:, 1].max() > innen, (z, aussen, innen)


def _hoehe_ueber(dreiecke, x, z):
    """Höchste Fläche aus ``dreiecke`` senkrecht über/unter (x, z), sonst −inf."""
    a, b, c = dreiecke[:, 0], dreiecke[:, 1], dreiecke[:, 2]
    d = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
    ok = np.abs(d) > 1e-12
    d = np.where(ok, d, 1.0)
    l1 = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / d
    l2 = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / d
    l3 = 1 - l1 - l2
    drin = ok & (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
    h = (l1 * a[:, 1] + l2 * b[:, 1] + l3 * c[:, 1])[drin]
    return h.max() if len(h) else -math.inf


@pytest.mark.parametrize("art", ["links", "y"])
@pytest.mark.parametrize("detail", ["voll", "einfach"])
def test_zerstoert_brocken_liegen_auf(art, detail):
    """Betonbrocken schweben nicht: jede Ecke liegt 2 cm im Schotter bzw. im Gelände (Bettfuß −0,64)."""
    teile, _ = bg.weiche({"art": art, "detail": detail})
    z = teile["Zerstoert"]
    boden = np.concatenate([tris(z, "Ballast"), tris(z, "Grime")])
    gelaende = bg.SCHOTTER_PROFIL[1][1]
    v = np.array([z.verts[i] for idx, m, _ in z.faces if m == "ConcreteDark" for i in idx])
    unten = v[np.isclose(v[:, 1], v[:, 1])]
    n = 0
    for p in unten:
        h = max(_hoehe_ueber(boden, p[0], p[2]), gelaende)
        if p[1] < h - 0.019 and p[1] > h - 0.021:
            n += 1
    assert n >= 4 * {"voll": 5, "einfach": 3}[detail]        # die vier Bodenecken jedes Brockens


def _platten_abstaende(z):
    """Abstand jeder losen Halteplatte (eine Rost-Fläche mit 4 Punkten) zum nächsten Beton."""
    eltern = list(range(len(z.verts)))

    def w(i):
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]
            i = eltern[i]
        return i
    for idx, _, _ in z.faces:
        for i in idx[1:]:
            eltern[w(i)] = w(idx[0])
    gruppen = {}
    for idx, m, _ in z.faces:
        gruppen.setdefault(w(idx[0]), []).append((idx, m))
    beton = tris(z, "Concrete")
    out = []
    for fl_ in gruppen.values():
        if len(fl_) == 1 and fl_[0][1] == "Rust" and len(fl_[0][0]) == 4:
            idx = fl_[0][0]
            platte = np.array([[z.verts[idx[0]], z.verts[idx[k]], z.verts[idx[k + 1]]] for k in (1, 2)])
            a = fl.abstand(platte, beton, grenze=0.2)["abstand_m"]
            out.append(1.0 if a is None else a)
    return out


@pytest.mark.parametrize("art", ["links", "y"])
def test_zerstoert_halteplatten_bleiben_auf_ihrer_schwelle(art):
    """Zerstört: die losen Halteplatten (intakt 12 mm über der Schwelle, unter der Schiene) liegen auf ihrer Schwelle."""
    teile, _ = bg.weiche({"art": art})
    intakt, zerst = _platten_abstaende(teile["Gleis"]), _platten_abstaende(teile["Zerstoert"])
    assert intakt and zerst
    assert max(zerst) <= max(intakt) - 0.008, (max(zerst), max(intakt))     # ohne Schiene 9 mm tiefer: liegt auf


def test_schotter_moos_staerke():
    """``moos`` = 1 ändert nichts; stärker: außerhalb der Schienen grüner (G/R größer), innen unverändert."""
    for s, u in ((3.0, 2.0), (12.5, -1.5), (7.0, 1.9), (12.5, 0.0)):
        assert bg.schotter_farbe(s, u, -0.3, 25.0, "bewachsen", 0) == \
            bg.schotter_farbe(s, u, -0.3, 25.0, "bewachsen", 0, moos=1.0)
    def gruen(moos):
        werte = [bg.schotter_farbe(s * 0.25, u, -0.3, 25.0, "bewachsen", 0, moos=moos)
                 for s in range(20, 81) for u in (-2.0, -1.6, 1.6, 2.0)]
        return sum(c[1] / max(c[0], 1e-6) for c in werte) / len(werte)
    assert gruen(2.0) > gruen(1.0) + 0.1
    assert bg.schotter_farbe(12.5, 0.0, -0.23, 25.0, "bewachsen", 0, moos=2.0) == \
        bg.schotter_farbe(12.5, 0.0, -0.23, 25.0, "bewachsen", 0)
    assert bg.schotter_farbe(12.5, 2.0, -0.4, 25.0, "sauber", 0, moos=2.0) == \
        bg.schotter_farbe(12.5, 2.0, -0.4, 25.0, "sauber", 0)


@pytest.mark.parametrize("art", ["links", "rechts", "y"])
@pytest.mark.parametrize("detail", ["voll", "einfach"])
def test_zerstoert_bleibt_in_der_huelle_des_intakten_modells(art, detail):
    """Krater nicht unter die Bettunterkante, Trümmer nicht neben das Bett: die Zerstört-Fassung bleibt in der Hülle
    (x, y) der intakten Weiche (Signal und Antrieb eingeschlossen)."""
    teile, _ = bg.weiche({"art": art, "detail": detail})
    q = bg._weiche_param({"art": art})
    sx, sy, sz = q["signal"]
    sig = tris(teile["Weichensignal"]) + np.array([sx, sy + q["planum"], sz])
    intakt = np.concatenate([tris(teile["Gleis"]), tris(teile["Zungen"]), tris(teile["Antrieb"]), sig]).reshape(-1, 3)
    z = tris(teile["Zerstoert"]).reshape(-1, 3)
    assert z[:, 1].min() >= bg.SCHOTTER_PROFIL[0][1] - 1e-6
    assert z[:, 0].min() >= intakt[:, 0].min() - 1e-6 and z[:, 0].max() <= intakt[:, 0].max() + 1e-6
    assert z[:, 1].max() <= intakt[:, 1].max()


def test_signal_oberkante_wie_bestand():
    """Weichensignal: links/rechts Oberkante 1,05 m über SO, Y-Mast 1,27 m (Höhen der Vorlage)."""
    for art, soll in (("links", 1.05), ("rechts", 1.05)):
        teile, _ = bg.weiche({"art": art})
        q = bg._weiche_param({"art": art})
        assert tris(teile["Weichensignal"])[..., 1].max() + q["signal"][1] + q["planum"] == pytest.approx(soll, abs=1e-6)
    teile, _ = bg.weiche({"art": "y"})
    assert tris(teile["Antrieb"])[..., 1].max() == pytest.approx(1.27, abs=1e-6)


@pytest.mark.parametrize("art", ["links", "y"])
def test_zerstoert_signal_liegt_auf(art):
    """Das umgestürzte Weichensignal liegt auf dem Boden (Ecken 5 mm im Schotter bzw. Gelände), es schwebt nicht."""
    teile, _ = bg.weiche({"art": art})
    z = teile["Zerstoert"]
    mk = np.array([z.verts[i] for idx, m, _ in z.faces if m == "Marking" for i in idx])
    lo, hi = mk.min(0) - 0.25, mk.max(0) + 0.25
    v = np.array([z.verts[i] for idx, m, _ in z.faces if m in ("Marking", "SteelDark") for i in idx])
    v = v[(v >= lo).all(1) & (v <= hi).all(1)]
    boden = np.concatenate([tris(z, "Ballast"), tris(z, "Grime")])
    gelaende = bg.SCHOTTER_PROFIL[1][1]
    auf = [p for p in v if abs(p[1] - (max(_hoehe_ueber(boden, p[0], p[2]), gelaende) - 0.005)) < 1e-4]
    assert len(auf) >= 4


# --- organischer Schotter, alte Holzschwelle, drehende Zungen (26.12.) ---

def _querschnitt(t, z, tol=1e-6):
    """Punkte (x, y) des Netzes auf der Ebene z (gerundet, sortiert)."""
    p = t.reshape(-1, 3)
    sel = p[np.abs(p[:, 2] - z) < tol]
    return sorted({(round(float(x), 5), round(float(y), 5)) for x, y, _ in sel})


@pytest.mark.parametrize("profil", [bg.SCHOTTER_PROFIL_RUND, bg.SCHOTTER_PROFIL_RUND_FERN])
def test_schotter_organisch_enden_wie_grundprofil(profil):
    """Stoßfähig: an beiden Modulenden genau das Grundprofil, dazwischen unregelmäßig (Höhe und Rand)."""
    w = bg.Weg(25.0)
    t = tris(bg.schotterbett(w, 2.5, profil=profil, zusatz=(), seed=3))
    soll = sorted((round(u, 5), round(v, 5)) for u, v in profil)
    for z in (12.5, -12.5):
        assert _querschnitt(t, z) == soll
    p = t.reshape(-1, 3)
    assert np.allclose(p.min(0)[:2], [-2.6, -0.74]) and np.allclose(p.max(0)[:2], [2.6, -0.23])
    assert np.isclose(p[:, 2].min(), -12.5) and np.isclose(p[:, 2].max(), 12.5)
    # innen: Schulterhöhe streut, Geländelinie (v ≈ −0,63) franst quer aus
    schulter = p[(np.abs(p[:, 0]) > 1.6) & (np.abs(p[:, 0]) < 2.2) & (np.abs(p[:, 2]) < 10)]
    assert schulter[:, 1].std() > 0.03
    rand = p[(p[:, 1] < -0.55) & (p[:, 1] > -0.7) & (np.abs(p[:, 2]) < 10)]
    assert np.ptp(np.abs(rand[:, 0])) > 0.05


def test_schotter_organisch_ohne_ueberhang_und_abschaltbar():
    w = bg.Weg(25.0)
    for seed in range(4):
        b = bg.schotterbett(w, 2.5, profil=bg.SCHOTTER_PROFIL_RUND, zusatz=(), seed=seed)
        ringe = {}
        for x, y, z in b.verts:
            ringe.setdefault(round(z, 6), []).append((x, y))
        for ring in ringe.values():
            # in Profilreihenfolge streng von links nach rechts (kein Überhang), Füße auf −0,74, Rest darüber
            xs = [x for x, _ in ring]
            assert all(xs[i] < xs[i + 1] for i in range(len(xs) - 1)), xs
            ys = [y for _, y in ring]
            assert ys[0] == pytest.approx(-0.74) and ys[-1] == pytest.approx(-0.74)
            assert max(ys) <= -0.23 + 1e-9 and min(ys[1:-1]) > -0.74
    # rauschen=0 und eckig: glatt wie das Grundprofil
    glatt = tris(bg.schotterbett(w, 2.5, profil=bg.SCHOTTER_PROFIL_RUND, zusatz=(), rauschen=0.0))
    assert set(np.round(glatt[:, :, 1].ravel(), 5)) <= {round(v, 5) for _, v in bg.SCHOTTER_PROFIL_RUND}
    eckig = bg.schotterbett(w, 2.5, form="eckig")
    ringe = {}
    for x, y, z in eckig.verts:                               # eckig: jede Station derselbe Querschnitt
        ringe.setdefault(round(z, 6), []).append((round(x, 6), round(y, 6)))
    assert len({tuple(r) for r in ringe.values()}) == 1


def test_netz_hoehe_genau():
    w = bg.Weg(25.0)
    b = bg.schotterbett(w, 2.5, profil=bg.SCHOTTER_PROFIL_RUND, zusatz=(), seed=2)
    h = bg.netz_hoehe(b)
    assert h(0.0, 12.5) == pytest.approx(-0.23, abs=1e-6)
    assert h(9.0, 0.0) == -math.inf
    t = tris(b)
    # Schwerpunkt jedes Dreiecks liegt genau auf der Höhe (Oberfläche ohne Überhang)
    for d in t[::17]:
        c = d.mean(0)
        assert h(c[0], c[2]) >= c[1] - 1e-6


def test_gleis_organisch_im_budget_und_stoss():
    for detail, budget in (("voll", 1500), ("mittel", 1200), ("einfach", 840)):
        teile, _ = bg.gleis(detail=detail, seed=1, schotter_oel=0.0)
        assert sum(n.dreiecke() for n in teile.values()) <= budget
        t = np.concatenate([tris(n) for n in teile.values()])
        assert gp.stoss(t, t, gp.bogen_ende(0.0))["ok"]


@pytest.mark.parametrize("detail,budget,platten", [("voll", 100, "voll"), ("mittel", 64, "mittel"),
                                                   ("einfach", 32, "flach")])
def test_holzschwelle_verwittert(detail, budget, platten):
    """Alter Balken: im Budget, Hülle wie der Bestand (2,6 × 0,25, Oberkante −0,14 bzw. Schraubenköpfe),
    Oberseite eben, Querschnitt nicht mehr rechteckig (gerundete Kanten), Enden ausgefranst; Standard unverändert."""
    n = bg.schwelle("holz", detail, seed=1, platten=platten, platten_material="SteelDark", stirnseiten=True,
                    verwittert=1.0)
    assert n.dreiecke() <= budget
    mn, mx = n.bbox()
    assert np.allclose([mx[0] - mn[0], mx[2] - mn[2]], [2.6, 0.25], atol=1e-6)
    assert mn[1] == pytest.approx(-0.34) and mx[1] <= -0.14 + 0.065
    holz = tris(n, "Wood")
    assert holz[:, :, 1].max() == pytest.approx(-0.18)
    ys = np.round(holz[:, :, 1].ravel(), 4)
    assert len(set(ys.tolist())) > 2                        # Fasen an den Oberkanten
    enden = holz.reshape(-1, 3)
    enden = enden[np.abs(enden[:, 0]) > 1.2]
    assert np.ptp(np.abs(enden[:, 0])) > 0.003              # Stirnseiten nicht eben abgeschnitten
    alt = bg.schwelle("holz", detail, seed=1, platten=platten, platten_material="SteelDark", stirnseiten=True)
    alt2 = bg.schwelle("holz", detail, seed=1, platten=platten, platten_material="SteelDark", stirnseiten=True,
                       verwittert=0.0)
    assert alt.verts == alt2.verts


@mit_blender
def test_weiche_glb_ohne_vorlage_drehende_zungen_und_clips(tmp_path):
    """Ohne Vorlage: Knoten Zunge_L/Zunge_R/Zungen_Stange unter Weiche/Zungen, Clips 2 s, erstes Bild = Gegenlage,
    letztes Bild = benannte Lage; Weichensignal im selben Clip."""
    from core.dienste import glb_skin as gs
    ziel = tmp_path / "w.glb"
    spec = {"art": "weiche", "parameter": {"art": "links", "detail": "einfach", "seed": 1}, "ausgabe": str(ziel)}
    sp = tmp_path / "s.json"
    sp.write_text(json.dumps(spec))
    import subprocess
    r = subprocess.run([blender.blender_bin(), "-b", "--factory-startup", "--python",
                        str(PROG / "werkzeuge/blender/bausteine_gleis.py"), "--", str(sp)],
                       capture_output=True, text=True, timeout=600)
    assert ziel.exists(), r.stdout[-2000:] + r.stderr[-2000:]
    g = gs.Glb.lesen(ziel)
    pf = {v: k for k, v in g.pfade().items()}
    for k in ("Weiche/Zungen/Zunge_L", "Weiche/Zungen/Zunge_R", "Weiche/Zungen/Zungen_Stange"):
        assert k in pf
    anim = {a["name"]: a for a in g.j["animations"]}
    assert set(anim) == {"Weiche_Gerade", "Weiche_Abzweig"}
    ruhe_l = g.j["nodes"][pf["Weiche/Zungen/Zunge_L"]]["rotation"]
    ende = {}
    for name, a in anim.items():
        e = {}
        for c in a["channels"]:
            s = a["samplers"][c["sampler"]]
            v, t = g.wert(s["output"]), g.wert(s["input"]).reshape(-1)
            assert t.max() == pytest.approx(2.0)
            e[g.j["nodes"][c["target"]["node"]]["name"] + "_" + c["target"]["path"]] = (v[0], v[-1])
        assert {"Weichensignal_rotation", "Zunge_L_rotation", "Zunge_R_rotation",
                "Zungen_Stange_translation"} <= set(e)
        ende[name] = e
    for kanal in ende["Weiche_Gerade"]:
        a0, a1 = ende["Weiche_Gerade"][kanal]
        b0, b1 = ende["Weiche_Abzweig"][kanal]
        assert np.allclose(a0, b1, atol=1e-5) and np.allclose(a1, b0, atol=1e-5)
    # Grundstellung Abzweig: Ruhe = Ende von Weiche_Abzweig
    assert np.allclose(ende["Weiche_Abzweig"]["Zunge_L_rotation"][1], ruhe_l, atol=1e-5)
