"""Schadenszustände: Rechenteil (werkzeuge/blender/_schaden_rechnen.py), GLB-Werkstatt (_glb_bau.py), Lesen/Prüfen/
zustaende.json (core/dienste/schaden.py), Chips (core/dienste/zustaende.py), Prüfliste, MCP und – mit Blender – das
Werkzeug schaden.py samt Baustein-Haken. Synthetische Modelle, keine Projektdaten."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from core.motoren import blender
from tests import demo_glb

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))
import _schaden_rechnen as sr  # noqa: E402
from werkzeuge.blender import _glb_bau as gb  # noqa: E402

BLENDER = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")
REF = (np.array([-0.5, 0.0, -0.05]), np.array([0.5, 1.2, 0.05]))


def _punkte(n=400, seed=0):
    return np.random.default_rng(seed).uniform(REF[0], REF[1], (n, 3))


def _lods(tmp_path, fehler=None):
    a = demo_glb.schadenskiste(tmp_path / "modell.glb", fehler)
    b = demo_glb.schadenskiste(tmp_path / "modell_lod1.glb", fehler)
    return {"lod0": a, "lod1": b}


# ---------------------------------------------------------------------------------------------------------------------
# Rechenteil

def test_spec_pruefung_und_standard():
    s = sr.spec_normalisieren({"zustaende": [{"name": "Platt", "operationen": [{"art": "platt"}]}]})
    assert s["zustaende"][0]["name"] == "platt" and s["zustaende"][0]["operationen"][0]["art"] == "stauchen"
    assert s["zustaende"][0]["operationen"][0]["hoehe_faktor"] == sr.STANDARD["stauchen"]["hoehe_faktor"]
    assert s["bruchkante"]["art"] == "auto" and s["zerstoert_zustand"] == "zerbrochen"
    for falsch, wort in (({"zustaende": []}, "zustaende"),
                         ({"zustaende": [{"name": "kaputt", "operationen": [{"art": "stauchen"}]}]}, "erlaubt"),
                         ({"zustaende": [{"name": "platt", "operationen": [{"art": "stauchen", "hoehe": 1}]}]}, "unbekannte"),
                         ({"zustaende": [{"name": "platt", "operationen": [{"art": "zerbrechen"}, {"art": "stauchen"}]}]}, "letzte"),
                         ({"zustaende": [{"name": "platt", "operationen": [{"art": "falten"}]}]}, "Unbekannte Operation")):
        with pytest.raises(ValueError, match=wort):
            sr.spec_normalisieren(falsch)
    assert sr.budget_von({"lod0": 100, "lod1": 20}, 1) == 20 and sr.budget_von([100], 1) is None


def test_verformungen_deterministisch_und_plausibel():
    P = _punkte()
    for art, extra in (("stauchen", {}), ("umknicken", {"winkel": 80}), ("eindruecken", {"punkt": "vorn"})):
        op = sr.operation_normalisieren({"art": art, **extra})
        a, b = sr.verformen(P, op, REF, 7), sr.verformen(P, op, REF, 7)
        assert np.array_equal(a, b)
        assert a[:, 1].min() >= REF[0][1] - 1e-9          # nichts unter den Boden
    # stauchen: Höhe × Faktor
    op = sr.operation_normalisieren({"art": "stauchen", "hoehe_faktor": 0.25, "ausbeulen": 0, "falten": 0, "rauschen": 0})
    Q = sr.verformen(P, op, REF, 1)
    assert Q[:, 1].max() == pytest.approx(P[:, 1].max() * 0.25)
    # umknicken: unter dem Knick bleibt alles, oben neigt es sich um den Winkel
    op = sr.operation_normalisieren({"art": "umknicken", "knick_hoehe": 0.4, "winkel": 90, "radius": 0.06, "achse": "x"})
    Q = sr.verformen(P, op, REF, 1)
    unten = P[:, 1] <= 0.4
    assert np.allclose(Q[unten], P[unten])
    assert Q[:, 1].max() < 0.4 + 0.2 and np.ptp(Q[:, 2]) > 0.6     # liegt jetzt in Z
    # eindruecken: in der Mitte der Delle genau die Tiefe (± Rauschen), weit weg nichts
    op = sr.operation_normalisieren({"art": "eindruecken", "punkt": [0, 0.6, -0.05], "richtung": [0, 0, 1],
                                     "radius": 0.2, "tiefe": 0.05})
    Q = sr.verformen(np.array([[0, 0.6, -0.05], [0.45, 0.1, -0.05]]), op, REF, 1)
    assert 0.04 < Q[0, 2] + 0.05 < 0.06 and Q[1, 2] == pytest.approx(-0.05)


def test_umknicken_waagrecht_und_stehen_lassen():
    # waagrechter Arm (laengs +x) knickt um z nach unten: Teil hinter dem Knick sinkt, davor bleibt alles
    ref = (np.array([0.0, 1.0, -0.03]), np.array([2.0, 1.06, 0.03]))
    P = np.random.default_rng(2).uniform(ref[0], ref[1], (300, 3))
    op = sr.operation_normalisieren({"art": "umknicken", "laengs": [1, 0, 0], "achse": "z", "knick_rel": 0.5,
                                     "winkel": 30, "richtung": -1, "radius": 0.1, "boden_klemmen": False})
    Q = sr.verformen(P, op, ref, 1)
    vorn = P[:, 0] <= 1.0
    assert np.allclose(Q[vorn], P[vorn])
    assert Q[~vorn][:, 1].min() < 0.75                # Armende hängt deutlich tiefer
    with pytest.raises(ValueError, match="laengs"):
        sr.verformen(P, sr.operation_normalisieren({"art": "umknicken", "laengs": [1, 0, 0], "achse": "x"}), ref, 1)
    # stehen_lassen: ein Stück, das schon am Boden steht, bleibt unverändert; das andere landet am Boden
    op = sr.operation_normalisieren({"art": "zerbrechen", "stehen_lassen": True, "streuung": 0.0})
    w = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
    pfosten, brocken = w * [0.1, 1.0, 0.1], w * [0.3, 0.1, 0.3] + [0.5, 0.6, 0]
    st = [{"punkte": P, "schwerpunkt": P.mean(0), "auflage_normale": np.array([0, -1.0, 0])} for P in (pfosten, brocken)]
    a, b = sr.ruhelagen(st, (np.zeros(3), np.array([1.0, 1.0, 0.3])), op, 3)
    assert np.allclose(a["R"], np.eye(3)) and np.allclose(a["t"], pfosten.mean(0))
    assert ((brocken - brocken.mean(0)) @ b["R"].T + b["t"])[:, 1].min() == pytest.approx(0.0, abs=1e-9)


def test_schnitte_und_keime():
    op = sr.operation_normalisieren({"art": "umknicken", "winkel": 60})
    assert len(sr.schnitte_fuer(op, REF)) >= 2
    op = sr.operation_normalisieren({"art": "zerbrechen", "stuecke": 6})
    K1, K2 = sr.voronoi_keime(op, REF, 3), sr.voronoi_keime(op, REF, 3)
    assert K1.shape == (6, 3) and np.array_equal(K1, K2)
    assert not np.array_equal(K1, sr.voronoi_keime(op, REF, 4))
    assert len(sr.voronoi_ebenen(K1, 0)) == 5


def test_ruhelage_am_boden_ohne_ueberlappung():
    op = sr.operation_normalisieren({"art": "zerbrechen", "streuung": 0.0})
    wuerfel = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
    stuecke = []
    for dx in (0.0, 0.3, 0.6):                      # drei überlappende Brocken in der Luft
        P = wuerfel * [0.4, 0.2, 0.4] + [dx, 0.5, 0]
        stuecke.append({"punkte": P, "schwerpunkt": P.mean(0), "auflage_normale": np.array([0, -1.0, 0])})
    lagen = sr.ruhelagen(stuecke, (np.zeros(3), np.ones(3)), op, 5)
    huellen = []
    for s, l in zip(stuecke, lagen):
        W = (s["punkte"] - s["schwerpunkt"]) @ l["R"].T + l["t"]
        assert W[:, 1].min() == pytest.approx(0.0, abs=1e-9)
        huellen.append((W.min(0), W.max(0)))
    for i in range(3):
        for k in range(i + 1, 3):
            (a0, a1), (b0, b1) = huellen[i], huellen[k]
            assert not all(a0[d] < b1[d] and b0[d] < a1[d] for d in (0, 2))
    # Auflagefläche: liegender Quader bleibt aufrecht, ein Stab kippt auf die Seite
    V = wuerfel * [1.0, 0.1, 1.0]
    F = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                  [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    assert np.allclose(sr.auflageflaeche(V, F, V.mean(0)), [0, -1, 0])
    V = wuerfel * [0.1, 1.0, 0.1]
    assert abs(sr.auflageflaeche(V, F, V.mean(0))[1]) < 0.1
    assert sr.volumen_schwerpunkt(wuerfel, F)[0] == pytest.approx(1.0)
    q = sr.drehung_zu_quat(sr.drehung_zwischen([1, 0, 0], [0, 1, 0]))
    assert np.allclose(q, [0, 0, np.sqrt(0.5), np.sqrt(0.5)])


# ---------------------------------------------------------------------------------------------------------------------
# GLB-Werkstatt

def test_glb_bau_entfernen_aufraeumen_und_unterbaum(tmp_path):
    p = demo_glb.schadenskiste(tmp_path / "k.glb")
    j, b = gb.lesen(p)
    n0 = len(j["meshes"])
    gb.knoten_entfernen(j, {gb.suchen(j, "Kiste_platt")})
    b2 = gb.aufraeumen(j, b)
    assert "Kiste_platt" not in gb.pfade(j) and len(j["meshes"]) == n0 - 1 and len(b2) < len(b)
    assert gb.pfade(j)["Kiste_zerbrochen/Bruch_02"] == j["nodes"][gb.suchen(j, "Kiste_zerbrochen")]["children"][1]
    gb.schreiben(tmp_path / "k2.glb", j, b2)
    from core.dienste import glb
    assert glb.info(tmp_path / "k2.glb")["dreiecke"] == 12      # nur intakt sichtbar
    j, b = gb.lesen(p)
    teil = gb.nur_unterbaum(j, gb.suchen(j, "Kiste_zerbrochen"))
    assert set(gb.pfade(teil)) == {"Kiste_zerbrochen", "Kiste_zerbrochen/Bruch_01", "Kiste_zerbrochen/Bruch_02"}
    assert not any(gb.ausgeblendet(n) for n in teil["nodes"])


def test_netz_uebernehmen_fuehrt_materialien_zusammen(tmp_path):
    a = demo_glb.schadenskiste(tmp_path / "a.glb")
    q = demo_glb.fahrzeug(tmp_path / "q.glb")
    j, b = gb.lesen(a)
    qj, qb = gb.lesen(q)
    qj["materials"].append({"name": "Neu"})
    qj["meshes"][1]["primitives"][0]["material"] = 1
    m_alt = len(j["materials"])
    i = gb.netz_uebernehmen(j, b, qj, qb, 0, {}, name="X")
    k = gb.netz_uebernehmen(j, b, qj, qb, 1, {}, material_extras={"Neu": {"rolle": "bruchkante"}})
    assert j["meshes"][i]["primitives"][0]["material"] == 0 and len(j["materials"]) == m_alt + 1
    assert j["materials"][j["meshes"][k]["primitives"][0]["material"]]["extras"]["rolle"] == "bruchkante"
    gb.knoten_anhaengen(j, {"name": "X", "mesh": i}, gb.suchen(j, "Kiste"))
    gb.schreiben(tmp_path / "neu.glb", j, b)
    assert "Kiste/X" in gb.pfade(gb.lesen(tmp_path / "neu.glb")[0])


# ---------------------------------------------------------------------------------------------------------------------
# Lesen, Vermessen, Prüfen

def test_lesen_und_zustaende_json(tmp_path):
    from core.dienste import schaden
    lods = _lods(tmp_path)
    s = schaden.lesen(lods["lod0"])
    assert s["basis"]["name"] == "Kiste"
    namen = {z["name"]: z for z in s["zustaende"]}
    assert set(namen) == {"intakt", "platt", "zerbrochen", "eingedrueckt"}
    assert namen["eingedrueckt"]["zerstoert"] and namen["eingedrueckt"]["knoten"] == "Kiste_zerstoert"
    assert [f["knoten"] for f in namen["zerbrochen"]["bruchstuecke"]] == ["Kiste_zerbrochen/Bruch_01", "Kiste_zerbrochen/Bruch_02"]
    d = schaden.messen(lods)
    assert d["format"] == 1 and d["ursprung"] == [0, 0, 0]
    z = {x["name"]: x for x in d["zustaende"]}
    assert z["intakt"]["dreiecke"] == {"lod0": 12, "lod1": 12} and z["zerbrochen"]["dreiecke"]["lod0"] == 24
    assert z["platt"]["hoehe_max"] == pytest.approx(0.3) and z["intakt"]["kollision"][0]["groesse"] == [1, 1, 1]
    assert len(z["zerbrochen"]["kollision"]) == 2 and z["eingedrueckt"]["zerstoert"] is True
    assert sum(b["masse_anteil"] for b in z["zerbrochen"]["bruchstuecke"]) == pytest.approx(1.0)
    assert z["zerbrochen"]["bruchstuecke"][0]["schwerpunkt"] == [-0.4, 0.25, 0]
    assert {u["nach"] for u in d["uebergaenge"]} == {"platt", "zerbrochen", "eingedrueckt"}
    # Beilage einer Version
    schaden.beilage_schreiben(tmp_path)
    assert json.loads((tmp_path / "beilagen" / "zustaende.json").read_text())["zustaende"][1]["knoten"] == "Kiste_platt"
    assert schaden.lod_dateien(tmp_path) == lods


def test_pruefen_ok_und_hinweise(tmp_path):
    from core.dienste import schaden
    lods = _lods(tmp_path)
    r = schaden.pruefen(lods, schaden.messen(lods), {"lod0": 30, "lod1": 30})
    assert not r["fehler"], r
    assert r["ok"] is None and any("Grundfläche" in h for h in r["hinweise"])     # platt/zerbrochen breiter
    punkte = {p["punkt"]: p for p in r["punkte"]}
    assert punkte["Zustände: Bruchstücke"]["ok"] and punkte["Zustände: Budget"]["ok"]
    assert schaden.pruefen(lods, None)["punkte"][1]["ok"] is None       # Beilage fehlt: nur Hinweis


@pytest.mark.parametrize("fehler, text", [("sichtbar", "nicht ausgeblendet"), ("schwebt", "schwebt"),
                                          ("durchdringt", "durchdringt"), ("ursprung", "anderen Ursprung"),
                                          ("extras", "extras.zustand"), ("budget", "platt: 36 > 30")])
def test_pruefen_findet_fehler(tmp_path, fehler, text):
    from core.dienste import schaden
    lods = _lods(tmp_path, fehler)
    r = schaden.pruefen(lods, None, {"lod0": 30})
    assert r["ok"] is False and any(text in f for f in r["fehler"]), r["fehler"]


def test_pruefen_json_und_stufen_passen_nicht(tmp_path):
    from core.dienste import schaden
    lods = _lods(tmp_path)
    d = schaden.messen(lods)
    d["zustaende"][1]["dreiecke"]["lod0"] = 99
    d["zustaende"][2]["bruchstuecke"].pop()
    r = schaden.pruefen(lods, d)
    assert any("dreiecke 99" in f for f in r["fehler"]) and any("Bruchstücke in zustaende.json" in f for f in r["fehler"])
    # lod1 ohne Bruchstück-Knoten
    j, b = gb.lesen(lods["lod1"])
    gb.knoten_entfernen(j, {gb.suchen(j, "Kiste_zerbrochen/Bruch_02")})
    gb.schreiben(lods["lod1"], j, b)
    assert any("anders als in lod0" in f for f in schaden.pruefen(lods, None)["fehler"])


def test_keine_zustaende(tmp_path):
    from core.dienste import schaden, zustaende
    g = demo_glb.fahrzeug(tmp_path / "f.glb")
    assert schaden.lesen(g) is None and schaden.chips(g) == [] and not schaden.hat_zustaende(g)
    assert zustaende.ermitteln(g)["schaden"] == []
    assert schaden.pruefpunkte(tmp_path) == []


# ---------------------------------------------------------------------------------------------------------------------
# Chips (für die 3D-Ansicht), Prüfliste, MCP

def test_chips_und_zustaende(tmp_path):
    from core.dienste import zustaende
    g = demo_glb.schadenskiste(tmp_path / "modell.glb")
    d = zustaende.ermitteln(g)
    assert [z["art"] for z in d["zustaende"]] == ["ruhe"]           # Standard: Liste wie bisher
    assert [c["id"] for c in d["schaden"]] == ["schaden:platt", "schaden:zerbrochen", "schaden:eingedrueckt"]
    c = d["schaden"][1]
    assert c["art"] == "schaden" and c["zeigen"] == ["Kiste_zerbrochen"] and "Kiste" in c["verbergen"]
    assert c["bruchstuecke"] == ["Kiste_zerbrochen/Bruch_01", "Kiste_zerbrochen/Bruch_02"]
    voll = zustaende.ermitteln(g, mit_schaden=True)
    assert [z["art"] for z in voll["zustaende"]] == ["ruhe", "schaden", "schaden", "schaden"]
    pose = zustaende.pose_von(c)
    assert pose["knoten"] == "Kiste_zerbrochen" and zustaende.finden(voll, pose)["id"] == "schaden:zerbrochen"
    kopie = zustaende.posiertes_glb(g, c, tmp_path / "pose.glb")
    from core.dienste import glb
    assert glb.info(kopie)["dreiecke"] == 24                       # nur die Bruchstücke, sichtbar


def test_pruefliste_hat_zustandspunkte(tmp_path):
    from core.dienste import schaden, versionen
    vd = tmp_path / "v1"
    vd.mkdir()
    demo_glb.schadenskiste(vd / "modell.glb")
    schaden.beilage_schreiben(vd)
    punkte = {p["punkt"]: p for p in versionen.pruefliste("x", None, vd)}
    assert punkte["Zustände: Aufbau"]["ok"] and punkte["Zustände: Beilage"]["ok"]
    assert punkte["Zustände: Größe"]["ok"] is None
    versionen.manifest_schreiben(vd, {"schaden": {"budget": {"lod0": 20}}})
    assert versionen.pruefliste("x", None, vd)
    assert {p["punkt"]: p for p in versionen.pruefliste("x", None, vd)}["Zustände: Budget"]["ok"] is False


def test_mcp_zustaende_pruefen(tmp_path):
    import mcp_server
    from core.dienste import projekte
    namen = {t["name"] for t in mcp_server.tools()}
    assert {"schaden_erzeugen", "zustaende_pruefen"} <= namen
    pid = projekte.anlegen("Test", "godot")["id"]
    b = projekte.bereich_anlegen(pid, "umgebung")
    m = projekte.modell_anlegen(pid, b, "Kiste")
    n, vd = projekte.neue_version(pid, b, m)
    demo_glb.schadenskiste(vd / "modell.glb")
    r = mcp_server.call_tool("zustaende_pruefen", {"projekt": pid, "bereich": b, "modell": m, "beilage_schreiben": True})
    d = json.loads(r["content"][0]["text"])
    assert d["version"] == n and d["fehler"] == [] and (vd / "beilagen" / "zustaende.json").is_file()
    r = mcp_server.call_tool("schaden_erzeugen", {"projekt": pid, "bereich": b, "modell": m})
    assert r.get("isError") and "spec" in r["content"][0]["text"]


# ---------------------------------------------------------------------------------------------------------------------
# Blender: das Werkzeug selbst

def _zaun(pfad: Path, mit_lod: bool = False) -> Path:
    """Zaunfeld 2 × 1,2 m aus Pfosten und Brettern (geschlossene Quader) – Basis „Feld“, Vertexfarben ohne."""
    bau = demo_glb._Bau()
    teile = [((-1.0, 0, -0.04), (-0.92, 1.2, 0.04)), ((0.92, 0, -0.04), (1.0, 1.2, 0.04))]
    for y in (0.15, 0.55, 0.95):
        teile.append(((-0.92, y, -0.015), (0.92, y + 0.12, 0.015)))
    if mit_lod:
        teile = [((-1.0, 0, -0.04), (1.0, 1.2, 0.04))]
    prims = [bau.kasten(lo, hi)["primitives"][0] for lo, hi in teile]
    bau.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "Feld", "mesh": 0,
                                                                             "extras": {"asset_id": "zaun"}}],
                         "meshes": [{"primitives": prims}]})
    return pfad


def _laufen(spec: dict, tmp_path: Path) -> dict:
    p = tmp_path / "spec.json"
    p.write_text(json.dumps(spec), encoding="utf-8")
    return blender.ausfuehren("schaden.py", p, timeout=900)


SPEC_ZAUN = {"basis": "Feld", "budget": {"lod0": 900, "lod1": 200},
             "zustaende": [
                 {"name": "umgeknickt", "seed": 2, "operationen": [{"art": "umknicken", "knick_hoehe": 0.3, "winkel": 70,
                                                                     "radius": 0.08, "achse": "x"}]},
                 {"name": "platt", "seed": 3, "operationen": [{"art": "stauchen", "hoehe_faktor": 0.3}]},
                 {"name": "eingedrueckt", "seed": 4, "operationen": [{"art": "eindruecken", "punkt": "vorn", "radius": 0.4,
                                                                       "tiefe": 0.1}]},
                 {"name": "zerbrochen", "seed": 5, "operationen": [{"art": "zerbrechen", "modus": "voronoi", "stuecke": 4}]},
             ]}


@BLENDER
def test_blender_zaun_alle_zustaende(tmp_path):
    from core.dienste import schaden
    ein = tmp_path / "ein"
    ein.mkdir()
    _zaun(ein / "modell.glb")
    _zaun(ein / "modell_lod1.glb", mit_lod=True)
    spec = dict(SPEC_ZAUN, eingabe=[str(ein / "modell.glb"), str(ein / "modell_lod1.glb")], ausgabe=str(tmp_path / "aus"))
    erg = _laufen(spec, tmp_path)
    assert erg["pruefung"]["fehler"] == [], erg
    lods = {"lod0": tmp_path / "aus" / "modell.glb", "lod1": tmp_path / "aus" / "modell_lod1.glb"}
    d = json.loads((tmp_path / "aus" / "zustaende.json").read_text())
    r = schaden.pruefen(lods, d, spec["budget"])
    assert r["fehler"] == [], r
    z = {x["name"]: x for x in d["zustaende"]}
    assert set(z) == {"intakt", "umgeknickt", "platt", "eingedrueckt", "zerbrochen"}
    assert z["intakt"]["dreiecke"]["lod0"] == 60                     # Basis unverändert
    assert z["platt"]["hoehe_max"] == pytest.approx(0.36, abs=0.02)
    assert z["umgeknickt"]["hoehe_max"] < 0.9 and z["umgeknickt"]["huelle"]["max"][2] > 0.5   # nach hinten gefallen
    assert len(z["zerbrochen"]["bruchstuecke"]) == 4
    assert all(v <= spec["budget"][k] for x in z.values() for k, v in x["dreiecke"].items())
    # Knoten und extras der Eingabe bleiben, Zustände ausgeblendet, Bruchstücke mit eigenem Ursprung
    j, _ = gb.lesen(lods["lod0"])
    basis = j["nodes"][gb.suchen(j, "Feld")]
    assert basis["extras"] == {"asset_id": "zaun", "zustand": "intakt"}
    assert gb.ausgeblendet(j["nodes"][gb.suchen(j, "Feld_platt")])
    bruch = j["nodes"][gb.suchen(j, "Feld_zerbrochen/Bruch_01")]
    assert bruch["extras"]["bruchstueck"] is True and "translation" in bruch
    # deterministisch: gleicher Seed → gleiche Knotenlagen
    spec2 = dict(spec, ausgabe=str(tmp_path / "aus2"))
    _laufen(spec2, tmp_path)
    j2, _ = gb.lesen(tmp_path / "aus2" / "modell.glb")
    assert [n.get("translation") for n in j["nodes"]] == [n.get("translation") for n in j2["nodes"]]
    # erneut auf die Ausgabe: Zustände werden ersetzt, nicht verdoppelt
    spec3 = {"basis": "Feld", "eingabe": str(tmp_path / "aus" / "modell.glb"), "ausgabe": str(tmp_path / "aus3"),
             "zustaende": [{"name": "platt", "operationen": [{"art": "stauchen", "hoehe_faktor": 0.5}]}]}
    erg3 = _laufen(spec3, tmp_path)
    j3, _ = gb.lesen(tmp_path / "aus3" / "modell.glb")
    assert [n["name"] for n in j3["nodes"]].count("Feld_platt") == 1 and any("ersetzt" in h for h in erg3["hinweise"])


@BLENDER
def test_blender_ebenen_bruchkante_und_zerstoert(tmp_path):
    from core.dienste import schaden
    ein = demo_glb.schadenskiste(tmp_path / "kiste.glb")
    j, b = gb.lesen(ein)                                 # nur Basis und alter Endzustand behalten
    gb.knoten_entfernen(j, {gb.suchen(j, "Kiste_platt"), gb.suchen(j, "Kiste_zerbrochen")})
    gb.schreiben(ein, j, gb.aufraeumen(j, b))
    spec = {"eingabe": str(ein), "ausgabe": str(tmp_path / "aus"), "basis": "Kiste", "zerstoert_zustand": "eingedrueckt",
            "bruchkante": {"art": "material", "material": "Bruch", "farbe": "#d0b080"},
            "zustaende": [{"name": "eingedrueckt", "operationen": [{"art": "eindruecken"}]},
                          {"name": "zerbrochen", "seed": 9, "operationen": [
                              {"art": "zerbrechen", "modus": "ebenen", "ebenen": [{"punkt": [0, 0.5, 0], "normale": [1, 0.1, 0]},
                                                                                {"punkt": [0, 0.5, 0], "normale": [0, 0, 1]}]}]}]}
    erg = _laufen(spec, tmp_path)
    assert any("nicht doppelt" in h for h in erg["hinweise"])
    g = tmp_path / "aus" / "kiste.glb"
    s = schaden.lesen(g)
    namen = [z["name"] for z in s["zustaende"]]
    assert namen.count("eingedrueckt") == 1 and "zerbrochen" in namen
    zb = next(z for z in s["zustaende"] if z["name"] == "zerbrochen")
    assert len(zb["bruchstuecke"]) == 4
    j, _ = gb.lesen(g)
    bruch_mat = [m for m in j["materials"] if m["name"] == "Bruch"]
    assert bruch_mat and bruch_mat[0]["extras"]["rolle"] == "bruchkante"
    r = schaden.pruefen({"lod0": g}, schaden.messen({"lod0": g}))
    assert r["fehler"] == [], r
    # geschlossene Bruchstücke: jede Kante hat zwei Flächen (geprüft über das Volumen ≈ 1/4 des Würfels)
    w = gb.welt(j)
    for f in zb["bruchstuecke"]:
        T = schaden._dreiecke(j, gb.lesen(g)[1], [f["index"]], w)
        assert schaden._volumen_schwerpunkt(T)[0] == pytest.approx(0.25, rel=0.05)


@BLENDER
def test_blender_baustein_mit_schaden(tmp_path):
    ziel = tmp_path / "palette.glb"
    erg = blender.baustein("palette", {"fern": True, "schaden": {"seed": 2, "operationen": [
        {"art": "stauchen", "hoehe_faktor": 0.5, "ausbeulen": 0.0, "falten": 0, "rauschen": 0}]}}, ziel)
    assert erg["info"]["schaden"]["operationen"] == ["stauchen"]
    assert erg["masse_m"][1] == pytest.approx(0.144 * 0.5, abs=0.003)
    with pytest.raises(blender.BlenderFehler, match="zerbrechen"):
        blender.baustein("palette", {"schaden": {"operationen": [{"art": "zerbrechen"}]}}, tmp_path / "x.glb")
