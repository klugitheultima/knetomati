"""Fahrzeug-Wrack-Baukasten (werkzeuge/blender/bausteine_karosserie.py): Karosserie-Loft mit Radläufen, Fenster-
öffnungen und Scheinwerfertopf, Fahrwerk aus rad/achse mit plattem Reifen, Innenraum, Lacktextur/Patina, LOD1 und
Stapler-Teile. Reiner Rechenteil, ohne Blender."""
import json
import struct
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import bausteine_karosserie as bk  # noqa: E402
import pruefbilder  # noqa: E402

_CACHE = {}


def gebaut(plan=None, lod=0):
    k = (json.dumps(plan or {}, sort_keys=True), lod)
    if k not in _CACHE:
        _CACHE[k] = bk.bauen(plan, lod)
    return _CACHE[k]


def _netz_dict(netz):
    T, q = bk.dreiecke_von(netz)
    P = np.asarray(netz.P, float)
    return {"tris": P[T], "knoten": np.zeros(len(T), int),
            "material": np.array([netz.F[f][1] for f in q], dtype=object), "pfade": {0: "Body"}}


def _glb_json(pfad):
    roh = Path(pfad).read_bytes()
    n = struct.unpack_from("<I", roh, 12)[0]
    return json.loads(roh[20:20 + n])


# ----------------------------------------------------------------------------------------------------------------------
def test_plan_fehler():
    with pytest.raises(bk.PlanFehler):
        bk.plan_vollstaendig({"tippfehler": 1})
    with pytest.raises(bk.PlanFehler):
        bk.plan_vollstaendig({"fahrwerk": {"platt": "oben"}})
    with pytest.raises(bk.PlanFehler):
        bk.plan_vollstaendig({"fenster": {"offen": {"mitte_0": 0.5}}})
    p = bk.plan_vollstaendig({"name": "Wagen"})
    assert p["textur"]["material"] == "Wagen_Lack"
    assert p["fahrwerk"]["spur"] == bk.STANDARD_PLAN["fahrwerk"]["spur"]


def test_pchip_ohne_ueberschwingen():
    f = bk.pchip([[0, 0], [1, 0], [2, 1], [3, 1]])
    x = np.linspace(-1, 4, 200)
    y = f(x)
    assert y.min() >= -1e-12 and y.max() <= 1 + 1e-12
    assert np.all(np.diff(y) >= -1e-12)


@pytest.mark.parametrize("lod,budget", [(0, 6500), (1, 980)])
def test_masse_und_budget(lod, budget):
    b = gebaut(None, lod)
    m = b.info["masse"]
    assert abs(m["breite"] - 1.82) / 1.82 < 0.03
    assert abs(m["tiefe"] - 4.2) / 4.2 < 0.03
    assert abs(m["hoehe"] - 1.55) / 1.55 < 0.01
    assert b.info["huelle_min"][1] == pytest.approx(0.0, abs=1e-6)       # Bodenlage
    assert b.info["dreiecke"] <= budget


def test_materialplaetze():
    b = gebaut()
    erlaubt = {"Steel", "SteelDark", "Rust", "GlassDark", "Rubber", "Fabric", "Glass", "Fahrzeug_Lack",
               "Fahrzeug_Scheibe"}
    assert set(b.info["materialien"]) <= erlaubt
    assert {"Fahrzeug_Lack", "Fahrzeug_Scheibe", "GlassDark", "Rubber", "Fabric"} <= set(b.info["materialien"])
    ohne_staub = gebaut({"scheiben": {"staub": 0.0}})
    assert "GlassDark" in ohne_staub.info["materialien"] and "Fahrzeug_Scheibe" not in ohne_staub.info["materialien"]


def test_huelle_querschnitt_gerundet_und_radlauf():
    hu = gebaut().huelle
    i = hu.station_index(0.0)
    H = hu.H[i]
    assert np.all(np.diff(H[:, 1]) >= -1e-9)                 # Halbprofil läuft von unten nach oben
    assert H[-1, 0] == pytest.approx(0.0) and H[0, 0] == pytest.approx(0.0)
    # Kabine schmaler als die Karosserie (Einzug), Dach auf Sollhöhe
    assert H[hu.profil_index("holm"), 0] < H[hu.profil_index("kabine"), 0] < H[hu.profil_index("schulter_u"), 0]
    assert hu.H[:, -1, 1].max() == pytest.approx(1.55, abs=0.01)
    # Radlauf: über der Achse steigt die Unterkante der Seite über den Reifen
    za = hu.p["fahrwerk"]["achsen"][0]
    assert hu.radlauf_y(za) > hu.p["fahrwerk"]["rad_d"] + 0.02
    assert hu.radlauf_y(0.0) < 0.3
    # Kabinenhöhe 0 vor der Frontscheibe: Kabinenpunkte liegen flach auf der Haube (keine Doppelpunkte)
    H0 = hu.H[hu.station_index(-1.5)]
    k = hu.profil_index("kabine")
    assert np.all(np.diff(H0[k:, 0]) < 0)


def test_huelle_einheitlich_ausgerichtet():
    """Keine Kante wird von zwei Flächen in derselben Richtung benutzt (Hülle, Verkleidung, Laibungen, Stirn)."""
    p = bk.plan_vollstaendig({})
    bau = bk.Bau(p, 0)
    bk._karosserie(bau)
    kanten = Counter()
    for idx, m, _ in bau.netz.F:
        if m in ("GlassDark", "Glass", "Fahrzeug_Scheibe"):
            continue
        for k in range(len(idx)):
            kanten[(idx[k], idx[(k + 1) % len(idx)])] += 1
    assert max(kanten.values()) == 1
    # Dach zeigt nach oben, rechte Seite nach +X
    hu = bau.huelle
    q, n = hu.punkt(0.0, hu.M - 1.2, 1)
    assert n[1] > 0.9
    q, n = hu.punkt(0.0, hu.profil_index("seite_o"), 1)
    assert n[0] > 0.9


def test_oeffnungen_und_scheiben():
    b0, b1 = gebaut(), gebaut(None, 1)
    o = b0.info["oeffnungen"]
    assert {"Frontscheibe", "Heckscheibe", "Seite_rechts_0", "Seite_links_1"} <= set(o)
    assert all(v > 0 for v in o.values())
    assert b1.info["oeffnungen"] == {}
    mats = [m for _, m, _ in b0.netz.F]
    assert mats.count("Fahrzeug_Scheibe") > 20
    # teilweise geöffnete Scheibe: weniger Glasflächen als zu
    zu = gebaut({"fenster": {"offen": {}}})
    offen = gebaut({"fenster": {"offen": {"links_0": 0.5}}})
    assert offen.netz.dreiecke() != zu.netz.dreiecke()


def test_scheinwerfer_topf_fehlt_eine_seite():
    b = gebaut({"scheinwerfer": {"fehlt": "links"}})
    P = np.asarray(b.netz.P)
    rost = [idx for idx, m, _ in b.netz.F if m == "Rust"]
    glas = [idx for idx, m, _ in b.netz.F if m == "Glass" and np.mean(P[list(idx)], axis=0)[2] < -1.9]
    assert len(rost) == 1 and np.mean(P[list(rost[0])], axis=0)[0] < 0         # Topfboden links (fehlt)
    assert len(glas) == 1 and np.mean(P[list(glas[0])], axis=0)[0] > 0          # Streuscheibe rechts


@pytest.mark.parametrize("lod", [0, 1])
def test_verbindungsprobe_ohne_befund(lod):
    v = pruefbilder.verbindungsprobe(netz=_netz_dict(gebaut(None, lod).netz), boden_y=0.0)
    assert v["ok"], v["gemeldet"]


def test_platter_reifen_und_achse_gehen_mit():
    b = gebaut({"fahrwerk": {"platt": "vorn_rechts"}})
    fw = b.plan["fahrwerk"]
    P = np.asarray(b.netz.P)

    def felge_oben(seite):
        sel = set()
        for idx, m, _ in b.netz.F:
            if m == "Steel":
                sel.update(idx)
        Q = P[sorted(sel)]
        m = (np.sign(Q[:, 0]) == seite) & (np.abs(np.abs(Q[:, 0]) - fw["spur"] / 2) < 0.1) & \
            (np.abs(Q[:, 2] - fw["achsen"][0]) < 0.3) & (Q[:, 1] < 0.55)
        return Q[m, 1].max()

    assert felge_oben(-1) - felge_oben(1) == pytest.approx(fw["platt_tiefe"], abs=0.01)
    assert P[:, 1].min() >= -1e-6
    v = pruefbilder.verbindungsprobe(netz=_netz_dict(b.netz), boden_y=0.0)
    assert v["ok"]


def test_baustein_umrechnung_nach_aussen():
    rad = bk.baustein("rad", {"durchmesser": 0.6, "breite": 0.2, "segmente": 16, "detail": "sparsam"})
    P = np.asarray(rad.P)
    assert np.ptp(P[:, 1]) == pytest.approx(0.6, abs=0.01) and np.ptp(P[:, 2]) == pytest.approx(0.6, abs=0.01)
    T, _ = bk.dreiecke_von(rad)
    c = P.mean(0)
    vol = np.einsum("ij,ij->i", P[T[:, 0]] - c, np.cross(P[T[:, 1]] - c, P[T[:, 2]] - c)).sum() / 6
    assert vol > 0


def test_innenraum_sitze_und_riss():
    b = gebaut()
    assert b.info["innenraum"]["boden_y"] > 0.25
    n = bk.KNetz()
    bk.sitz(n, (0, 0.6, 0), riss=True, boden_y=0.3)
    ohne = bk.KNetz()
    bk.sitz(ohne, (0, 0.6, 0), riss=False, boden_y=0.3)
    assert "Rubber" in n.materialien() and "Rubber" not in ohne.materialien()
    assert np.asarray(n.P)[:, 1].min() == pytest.approx(0.29, abs=1e-6)       # Fuß steht auf dem Boden


def test_stapler_teile():
    g, info = bk.gabeln(0.56)
    P = np.asarray(g.P)
    zinken = P[P[:, 2] < -0.5]
    links, rechts = zinken[zinken[:, 0] < 0], zinken[zinken[:, 0] > 0]
    assert rechts[:, 0].mean() - links[:, 0].mean() == pytest.approx(0.56, abs=1e-6)
    assert info["mittenabstand"] == 0.56
    mast, am = bk.hubmast(2.3, 0.86)
    assert np.ptp(np.asarray(mast.P)[:, 1]) == pytest.approx(2.3, abs=1e-6)
    dach, _ = bk.schutzdach(1.0, 1.2, 2.0)
    assert np.asarray(dach.P)[:, 1].max() > 2.0
    v = pruefbilder.verbindungsprobe(netz=_netz_dict(bk.stapler_teile()), boden_y=0.0)
    assert v["ok"], v["gemeldet"]


def test_liefern_glb_mit_textur_und_patina(tmp_path):
    plan = {"name": "Probewagen", "textur": {"groesse": 128}}
    erg = bk.liefern(plan, tmp_path, budget=(6500, 980), log=lambda *_: None)
    for datei in ("modell.glb", "modell_lod1.glb"):
        j = _glb_json(tmp_path / datei)
        assert [n["name"] for n in j["nodes"]] == ["Body"]
        lack = [m for m in j["materials"] if m["name"] == "Probewagen_Lack"][0]
        assert "baseColorTexture" in lack["pbrMetallicRoughness"]
        assert j["images"][0]["mimeType"] == "image/png"
        assert j["nodes"][0]["extras"]["knetomati"]["patina"]["stufe"] == "alt"
        assert all("COLOR_0" in p["attributes"] for p in j["meshes"][0]["primitives"])
    assert erg["lod0"]["textur"]["rost_anteil"] > 0.0
    assert erg["lod0"]["dreiecke"] <= 6500 and erg["lod1"]["dreiecke"] <= 980


def test_keine_privaten_angaben_im_code():
    text = (PROG / "werkzeuge" / "blender" / "bausteine_karosserie.py").read_text(encoding="utf-8")
    for wort in ("/home/", "/media/", "@gmail", "@users"):
        assert wort not in text


# ----------------------------------------------------------------------------------------------------------------------
# Muster-Rückmeldungen: Dachwölbung, Dachraster, Fugen an Haube/Kofferraum, Sitze unter dem Himmel, Scheibenstaub,
# Unterboden-Rost
def test_dach_woelbung_hebt_die_mitte():
    flach, rund = gebaut().huelle, gebaut({"querschnitt": {"dach_woelbung": 0.03}}).huelle
    i = flach.station_index(0.0)
    jm, jk = flach.profil_index("mitte"), flach.profil_index("kabine")
    assert rund.H[i, jm, 1] - flach.H[i, jm, 1] == pytest.approx(0.03, abs=0.004)
    assert rund.H[i, jk, 1] == pytest.approx(flach.H[i, jk, 1], abs=1e-9)     # Kabinenansatz bleibt
    vorn = flach.station_index(-1.6)                                             # ohne Kabine: flach auf der Haube
    assert np.allclose(rund.H[vorn], flach.H[vorn])


def test_dach_toleranz_verfeinert_nur_die_kabine():
    grob = gebaut().huelle
    fein = gebaut({"raster": {"dach_toleranz": 0.004}}).huelle
    neu = sorted(set(np.round(fein.z, 6)) - set(np.round(grob.z, 6)))
    assert neu and all(fein.dach_von < z < fein.dach_bis for z in neu)

    def oben(hu, z):
        return hu.f_guertel(z) + hu.kabinen_hoehe(z)
    for a, b in zip(fein.z[:-1], fein.z[1:]):
        if b - a > 0.13 and b > fein.dach_von and a < fein.dach_bis:
            t = np.linspace(0, 1, 11)
            abw = np.abs(oben(fein, a + t * (b - a)) - (oben(fein, a) + t * (oben(fein, b) - oben(fein, a))))
            assert abw.max() <= 0.004 + 1e-9


def test_fugen_flach_und_deckel():
    with pytest.raises(bk.PlanFehler):
        bk.plan_vollstaendig({"fugen": {"art": "rund"}})
    ohne = gebaut()
    mit = gebaut({"haube": {"kante": -1.0}, "kofferraum": {"kante": 0.95, "herab": [0.45, 0.5]}})
    zusatz = mit.netz.dreiecke() - ohne.netz.dreiecke()
    assert 40 < zusatz < 300                                    # flache Streifen: 2 Dreiecke je Abschnitt
    leiste = gebaut({"fugen": {"art": "leiste"}})
    assert leiste.netz.dreiecke() > ohne.netz.dreiecke()       # Kastenprofil kostet mehr
    # Haubenfuge: Querfuge bei z = −1,0 liegt knapp über der Hülle (Strahl von oben)
    P = np.asarray(mit.netz.P)
    hu = mit.huelle
    streifen = [i for idx, m, _ in mit.netz.F if m == "Rubber" and np.all(np.abs(P[list(idx), 2] + 1.0) < 0.006)
                for i in idx]
    Q = P[sorted(set(streifen))]
    quer = Q[(np.abs(Q[:, 0]) < 0.3) & (Q[:, 1] > 0.6)]
    assert len(quer) >= 2
    for q in quer:
        s = hu.M - 1 - 1e-6
        oben = hu.punkt(-1.0, s, 1)[0][1]
        assert 0.0 < q[1] - oben < 0.01
    v = pruefbilder.verbindungsprobe(netz=_netz_dict(mit.netz), boden_y=0.0)
    assert v["ok"], v["gemeldet"]


def test_sitze_stehen_auf_dem_boden_und_bleiben_unter_dem_himmel():
    plan = {"seitenriss": {"dach": [[-0.95, 0.885], [-0.42, 1.48], [0.05, 1.50], [0.52, 1.47], [0.92, 0.93]]},
            "querschnitt": {"einzug": 0.24}, "innenraum": {"rueckbank_z": 0.3}}
    b = gebaut(plan)
    assert b.info["innenraum"]["lehne"] < 0.62                  # niedriges Dach: Lehne gekürzt
    assert b.info["innenraum"]["rueckbank_z"] == 0.3
    assert b.info["masse"]["hoehe"] == pytest.approx(1.50, abs=0.01)   # nichts ragt durchs Dach
    v = pruefbilder.verbindungsprobe(netz=_netz_dict(b.netz), boden_y=0.0)
    assert v["ok"], v["gemeldet"]


def test_scheiben_uv_im_atlas_und_textur(tmp_path):
    b = gebaut()
    felder = b.scheiben_felder
    assert [f["name"] for f in felder][:2] == ["Frontscheibe", "Heckscheibe"] and len(felder) == 6
    sp, ze, n = bk._atlas(b.plan)
    assert n == 7 and sp * ze >= n
    uvs = np.array([uv for fi, (_, m, _) in enumerate(b.netz.F) if m == "Fahrzeug_Scheibe" for uv in b.netz.UV[fi]])
    assert uvs.min() >= 0.0 and uvs.max() <= 1.0
    # jede Scheibe bleibt in ihrem Feld (kein Übergriff in Nachbarfelder)
    for fi, (_, m, _) in enumerate(b.netz.F):
        if m == "Fahrzeug_Scheibe":
            zellen = {(int(u * sp), int(v * ze)) for u, v in b.netz.UV[fi]}
            assert len(zellen) == 1
    farbe, rau = bk.scheiben_backen(b, 64)
    assert farbe[:8] == b"\x89PNG\r\n\x1a\n" and rau[:8] == b"\x89PNG\r\n\x1a\n"
    assert 0.2 < b.info["scheiben"]["staub_mittel"] < 0.8
    erg = bk.liefern({"name": "Probewagen", "textur": {"groesse": 64}, "scheiben": {"groesse": 64}}, tmp_path,
                     log=lambda *_: None)
    for datei in ("modell.glb", "modell_lod1.glb"):
        j = _glb_json(tmp_path / datei)
        sch = [m for m in j["materials"] if m["name"] == "Probewagen_Scheibe"][0]
        assert "metallicRoughnessTexture" in sch["pbrMetallicRoughness"]
        assert "baseColorTexture" in sch["pbrMetallicRoughness"]
    assert erg["lod1"]["dreiecke"] <= 980


def test_unterboden_rost():
    mit, ohne = gebaut(), gebaut({"patina": {"unterboden": 0.0}})
    bk.lack_backen(mit, 128)
    bk.lack_backen(ohne, 128)
    assert "unterboden_rost" not in ohne.info["textur"]
    assert 0.2 < mit.info["textur"]["unterboden_rost"] < 0.9
    assert mit.info["textur"]["rost_anteil"] > ohne.info["textur"]["rost_anteil"]


# ----------------------------------------------------------------------------------------------------------------------
# Kabine mit freistehenden Säulen, durchsichtige Scheiben, Scheinwerfer mit Reflektor (Rückmeldung zum Muster)
SAEULEN = {"name": "Probewagen", "kabine": {"art": "saeulen"}, "scheiben": {"transparent": True},
           "scheinwerfer": {"art": "reflektor", "fehlt": "links"}, "raster": {"lod0": 0.66}, "fahrwerk": {"segmente": 18}}


def _strahl(netz, start, richtung):
    """Alle Treffer (Abstand, Material) eines Strahls mit dem Netz, nach Abstand sortiert (Möller–Trumbore)."""
    T, q = bk.dreiecke_von(netz)
    P = np.asarray(netz.P, float)
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    d = np.asarray(richtung, float) / np.linalg.norm(richtung)
    e1, e2 = b - a, c - a
    h = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(det) > 1e-12
    f = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = np.asarray(start, float) - a
    u = f * np.einsum("ij,ij->i", s, h)
    qq = np.cross(s, e1)
    v = f * (qq @ d)
    t = f * np.einsum("ij,ij->i", e2, qq)
    tr = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6)
    return sorted((float(t[i]), netz.F[q[i]][1]) for i in np.nonzero(tr)[0])


def test_saeulen_plan_fehler():
    with pytest.raises(bk.PlanFehler):
        bk.plan_vollstaendig({"kabine": {"art": "glas"}})
    with pytest.raises(bk.PlanFehler):
        bk.plan_vollstaendig({"kabine": {"art": "saeulen"}, "fenster": {"seiten": [[-0.6, 0.5]]}})
    with pytest.raises(bk.PlanFehler):
        bk.plan_vollstaendig({"scheinwerfer": {"art": "laser"}})
    with pytest.raises(bk.PlanFehler):
        bk.plan_vollstaendig({"scheiben": {"transparent": True, "staub": 0.0}})
    p = bk.plan_vollstaendig({})
    assert p["kabine"]["art"] == "huelle" and p["scheinwerfer"]["art"] == "einfach"   # alter Standard bleibt


@pytest.mark.parametrize("lod,budget", [(0, 6500), (1, 980)])
def test_saeulen_masse_budget_verbindung(lod, budget):
    b = gebaut(SAEULEN, lod)
    m = b.info["masse"]
    assert abs(m["breite"] - 1.82) / 1.82 < 0.03 and abs(m["tiefe"] - 4.2) / 4.2 < 0.03
    assert m["hoehe"] == pytest.approx(1.55, abs=0.015)
    assert b.info["huelle_min"][1] == pytest.approx(0.0, abs=0.005)      # 18 Radsegmente: Reifen ±2 mm
    assert b.info["dreiecke"] <= budget
    v = pruefbilder.verbindungsprobe(netz=_netz_dict(b.netz), boden_y=0.0)
    assert v["ok"], v["gemeldet"]


def test_saeulen_scheiben_einlagig_und_durchsichtig():
    b = gebaut(SAEULEN)
    o = b.info["oeffnungen"]
    assert set(o) == {"Frontscheibe", "Heckscheibe", "Seite_rechts_0", "Seite_links_0", "Seite_rechts_1",
                      "Seite_links_1"}
    assert [f["name"] for f in b.scheiben_felder] == ["Frontscheibe", "Heckscheibe", "Seite_rechts_0",
                                                     "Seite_links_0", "Seite_rechts_1", "Seite_links_1"]
    # eine Fläche je Stelle: keine deckungsgleichen Doppelscheiben (innen/außen)
    P = np.asarray(b.netz.P)
    mitten = [tuple(np.round(P[list(idx)].mean(0), 3)) for idx, m, _ in b.netz.F if m == "Probewagen_Scheibe"]
    assert len(mitten) == len(set(mitten)) == sum(o.values())
    assert "GlassDark" not in [m for idx, m, _ in b.netz.F if np.asarray(P[list(idx)])[:, 1].min() > 1.0]
    # Blick durch die vordere Seitenscheibe: erst Scheibe, dann Innenraum, dann die gegenüberliegende Scheibe
    kp = b.info["kabine"]
    z = 0.5 * (kp["z_front"] + kp["b_saeule"][0]) + 0.15
    treffer = [m for _, m in _strahl(b.netz, (3.0, 1.12, z), (-1, 0, 0))]
    assert treffer[0] == "Probewagen_Scheibe" and treffer.count("Probewagen_Scheibe") >= 2
    assert "Probewagen_Lack" not in treffer[:treffer.index("Probewagen_Scheibe", 1)]
    # Blick durch Front- und Heckscheibe längs der Wagenmitte (über den Sitzen)
    treffer = [m for _, m in _strahl(b.netz, (0.0, 1.32, -3.0), (0, -0.04, 1))]
    assert treffer[0] == "Probewagen_Scheibe"


def test_saeulen_a_saeule_frei_und_schlank():
    """Zwischen Frontscheibe und Seitenscheibe liegt nur die schmale A-Säule (Rahmen), keine breite Hüllfläche."""
    b = gebaut(SAEULEN)
    kp = b.info["kabine"]
    z = 0.5 * (kp["z_front"] + kp["z_dach"][0])
    kf = b.kabine
    # quer über die Kabine bei z: der Lack-Anteil (Säule) zwischen Glas innen und Glas außen ist schmal
    lack, glas = [], 0
    for t in np.linspace(0.08, 1.0, 121):
        q, n = kf.S(z, t, 1), kf.N(z, t, 1)
        hits = _strahl(b.netz, q + n * 0.3, -n)
        if hits and hits[0][1] in ("Probewagen_Lack", "Rubber"):
            lack.append(q)
        elif hits and hits[0][1] == "Probewagen_Scheibe":
            glas += 1
    assert glas > 80                                          # sonst Glas: Frontscheibe innen, Seitenscheibe außen
    assert lack, "keine Säule gefunden"
    breite = max(np.linalg.norm(np.asarray(a) - np.asarray(c)) for a in lack for c in lack)
    assert breite < 0.15


def test_saeulen_huelle_offen_ueber_der_guertellinie():
    b = gebaut(SAEULEN)
    hu = b.huelle
    jk = hu.profil_index("kabine")
    P = np.asarray(b.netz.P)
    G = hu.G
    # kein Hüllpunkt oberhalb der Gürtellinie zwischen Front- und Heckscheibe wird von einer Lack-Fläche benutzt
    kp = b.info["kabine"]
    ids = set()
    for i, z in enumerate(hu.z):
        if kp["z_front"] + 0.01 < z < kp["z_heck"] - 0.01:
            for r in range(jk + 1, hu.R - jk):
                ids.add(tuple(np.round(G[i, r], 6)))
    for idx, m, _ in b.netz.F:
        if m == "Probewagen_Lack":
            for i in idx:
                assert tuple(np.round(P[i], 6)) not in ids


def test_saeulen_glb_alpha_blend(tmp_path):
    import io
    from PIL import Image
    erg = bk.liefern(dict(SAEULEN, textur={"groesse": 64}, scheiben={"transparent": True, "groesse": 128}), tmp_path,
                     budget=(6500, 980), log=lambda *_: None)
    roh = (tmp_path / "modell.glb").read_bytes()
    j = _glb_json(tmp_path / "modell.glb")
    mats = {m["name"]: m for m in j["materials"]}
    for name in ("Probewagen_Scheibe", "Probewagen_Streuscheibe", "Glass"):
        assert mats[name]["alphaMode"] == "BLEND" and mats[name]["doubleSided"] is True
    assert mats["Glass"]["pbrMetallicRoughness"]["baseColorFactor"][3] == pytest.approx(bk.GLASS_ALPHA)
    assert "alphaMode" not in mats["Probewagen_Leuchten"]
    assert mats["Probewagen_Leuchten"]["pbrMetallicRoughness"]["metallicRoughnessTexture"]
    # Scheibentextur trägt Alpha: klare Mitte (0,20 … 0,35), Schmutz am Rand
    n = struct.unpack_from("<I", roh, 12)[0]
    binaer = roh[20 + n + 8:]
    tex = mats["Probewagen_Scheibe"]["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    bv = j["bufferViews"][j["images"][j["textures"][tex]["source"]]["bufferView"]]
    bild = Image.open(io.BytesIO(binaer[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]))
    assert bild.mode == "RGBA"
    a = erg["lod0"]["scheiben"]["alpha"]
    assert 0.2 <= a["min"] <= 0.35 and a["median"] <= 0.4 and a["anteil_klar"] > 0.4
    assert erg["lod0"]["dreiecke"] <= 6500 and erg["lod1"]["dreiecke"] <= 980
    # Leuchten-Plätze bekommen keine Vertex-Patina darüber (Textur trägt den Schmutz)
    j1 = _glb_json(tmp_path / "modell_lod1.glb")
    assert {m["name"] for m in j1["materials"]} >= {"Probewagen_Scheibe"}


def test_scheinwerfer_reflektor_und_leere_fassung():
    b = gebaut(SAEULEN)
    leu, sglas = bk.leuchten_namen(b.plan)
    P = np.asarray(b.netz.P)

    def flaechen(mat, vorn=True):
        out = []
        for idx, m, _ in b.netz.F:
            c = P[list(idx)].mean(0)
            if m == mat and (c[2] < -1.8 if vorn else c[2] > 1.8):
                out.append(c)
        return np.array(out).reshape(-1, 3)

    glas = flaechen(sglas)
    assert (glas[:, 0] > 0).sum() >= 20                     # gewölbte Streuscheibe rechts
    assert 1 <= (glas[:, 0] < 0).sum() <= 5                 # links nur Scherben (und der Blinker)
    refl = flaechen(leu)
    assert (refl[:, 0] > 0).sum() >= 30 and (refl[:, 0] < 0).sum() >= 20    # Schalen beidseitig (Reste links)
    rost = flaechen("Rust")
    assert len(rost) and np.all(rost[:, 0] < 0)               # Rost am Grund der leeren Fassung
    assert len(flaechen(leu, vorn=False)) == 2                # Rückleuchten (Atlas)
    birne = flaechen("Glass")
    assert len(birne) and np.all(birne[:, 0] > 0)             # Glühlampe (klares Glas) nur in der intakten Lampe
    assert 1 <= (glas[:, 0] < 0).sum() and (glas[:, 0] > 0).sum() > (glas[:, 0] < 0).sum()
    # UVs der Atlas-Plätze bleiben im Bild
    for fi, (_, m, _) in enumerate(b.netz.F):
        if m in (leu, sglas):
            uv = np.asarray(b.netz.UV[fi])
            assert uv.min() >= 0.0 and uv.max() <= 1.0
    tex = bk.leuchten_backen(b, 64)
    assert set(tex) == {leu, sglas} and all(f[:8] == b"\x89PNG\r\n\x1a\n" for pair in tex.values() for f in pair)
    assert 0.2 <= b.info["leuchten"]["streuscheibe_alpha_median"] <= 0.5
