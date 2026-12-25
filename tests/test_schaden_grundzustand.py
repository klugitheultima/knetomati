"""Schadenszustände mit modellspezifischen Zustandsnamen (z. B. aus / aktiv / beschaedigt / zerstoert, Standard „aus“)
und mehreren Zustandsgruppen in einem Modell (Basis + Geschwister ``<basis>_<zustand>``, auch verschachtelt).
Synthetische Modelle, keine Projektdaten."""
import json
from pathlib import Path

import pytest

from tests import demo_glb
from werkzeuge.blender import _glb_bau as gb

AUS = {"KHR_node_visibility": {"visible": False}}


def _anlage(pfad: Path, fehler: str | None = None, lampe: bool = False) -> Path:
    """Anlage auf einer immer sichtbaren Platte (6 × 6 m): Basis „Anlage“ (Zustand aus) mit „Anlage_beschaedigt“ und
    „Anlage_zerstoert“ (ragt 0,2 m über die Anlage hinaus, bleibt aber auf der Platte), dazu ein bewegtes Teil „Arm“
    mit „Arm_zerstoert“ (eigene Lage, abgestürzt). ``lampe``: verschachtelte Gruppe „Lampe“/„Lampe_aktiv“ in der
    Anlage. Je Kasten 12 Dreiecke. fehler: ohne_zustand | sichtbar | ursprung | grund"""
    b = demo_glb._Bau()
    m = [b.kasten((-3, 0, -3), (3, 0.1, 3)),            # 0 Platte
         b.kasten((-1, 0, -1), (1, 2, 1)),              # 1 Anlage
         b.kasten((-1, 0, -1), (1, 1.8, 1)),            # 2 beschädigt
         b.kasten((-1.2, 0, -1), (1, 0.6, 1)),          # 3 zerstört (breiter)
         b.kasten((-0.5, 0, -0.1), (0.5, 0.3, 0.1)),    # 4 Arm
         b.kasten((-0.5, 0, -0.1), (0.5, 0.1, 0.1)),    # 5 Arm zerstört
         b.kasten((-0.2, 2, -0.2), (0.2, 2.2, 0.2))]    # 6 Lampe
    z_zerst = {} if fehler == "ohne_zustand" else {"zustand": "zerstoert"}
    nodes = [
        {"name": "Platte", "mesh": 0},
        {"name": "Anlage", "mesh": 1, "extras": {"zustand": "aus" if fehler != "grund" else "an"}},
        {"name": "Anlage_beschaedigt", "mesh": 2, "extras": {"zustand": "beschaedigt"}, "extensions": AUS,
         **({"translation": [0.3, 0, 0]} if fehler == "ursprung" else {})},
        {"name": "Anlage_zerstoert", "mesh": 3, "extras": {**z_zerst, "zerstoert": True}, "extensions": AUS},
        {"name": "Arm", "mesh": 4, "translation": [1.5, 0, 0], "extras": {"zustand": "aus"}},
        {"name": "Arm_zerstoert", "mesh": 5, "translation": [1.4, 0, 0.5], "rotation": demo_glb._quat((0, 1, 0), 20),
         "extras": {"zustand": "zerstoert", "zerstoert": True}, **({} if fehler == "sichtbar" else {"extensions": AUS})},
    ]
    if lampe:
        nodes[1]["children"] = [6, 7]
        nodes += [{"name": "Lampe", "mesh": 6, "extras": {"zustand": "aus"}},
                  {"name": "Lampe_aktiv", "mesh": 6, "extras": {"zustand": "aktiv"}, "extensions": AUS}]
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0, 1, 2, 3, 4, 5],
                                              "extras": {"knetomati": {"zustaende": [{"name": "aus"}, {"name": "aktiv"},
                                                                                     {"name": "beschaedigt"},
                                                                                     {"name": "zerstoert"}]}}}],
                       "nodes": nodes, "meshes": m, "extensionsUsed": ["KHR_node_visibility"]})
    return Path(pfad)


def _version(tmp_path, **kw) -> Path:
    vd = tmp_path / "v1"
    vd.mkdir(exist_ok=True)
    _anlage(vd / "modell.glb", **kw)
    _anlage(vd / "modell_lod1.glb", **kw)
    return vd


def test_grundzustand_aus_beilage_und_basisknoten(tmp_path):
    from core.dienste import schaden
    g = _anlage(tmp_path / "modell.glb")
    j, _ = gb.lesen(g)
    assert schaden.grundzustand(j) == "aus"                                   # vom sichtbaren Basisknoten
    assert schaden.grundzustand(j, {"zusatz": {"grundzustand": "ruhe"}}) == "ruhe"   # Beilage geht vor
    assert schaden.grundzustand(j, {"standard": "x"}) == "x" and schaden.grundzustand(j, {"default": "y"}) == "y"
    assert schaden.grundzustand(j, {"zustaende": [{"name": "aus"}, {"name": "z", "standard": True}]}) == "z"
    s = schaden.struktur(j)
    assert s["grundzustand"] == "aus" and s["basis"]["pfad"] == "Anlage"
    assert [z["name"] for z in s["zustaende"]] == ["aus", "beschaedigt", "zerstoert"]
    z = {x["name"]: x for x in s["zustaende"]}
    assert z["aus"]["knoten_alle"] == ["Anlage", "Arm"]
    assert z["zerstoert"]["knoten"] == "Anlage_zerstoert" and z["zerstoert"]["zerstoert"]
    assert z["zerstoert"]["knoten_alle"] == ["Anlage_zerstoert", "Arm_zerstoert"]


def test_eigene_namen_mehrere_gruppen_pruefung_ok(tmp_path):
    from core.dienste import schaden
    vd = _version(tmp_path)
    lods = schaden.lod_dateien(vd)
    d = schaden.messen(lods)
    assert d["grundzustand"] == "aus" and {u["von"] for u in d["uebergaenge"]} == {"aus"}
    z = {x["name"]: x for x in d["zustaende"]}
    # je Gruppe der gezeigte Knoten: aus = Anlage + Arm, beschädigt = Anlage_beschaedigt + Arm, zerstört = beide Wracks
    assert z["aus"]["dreiecke"] == {"lod0": 24, "lod1": 24} and z["beschaedigt"]["dreiecke"]["lod0"] == 24
    assert z["zerstoert"]["zerstoert"] is True and z["zerstoert"]["knoten_alle"] == ["Anlage_zerstoert", "Arm_zerstoert"]
    r = schaden.pruefen(lods, d)
    assert r["ok"] is True, r
    # Beilage von Hand: „zerstoert“ ohne Kennung, Grundzustand unter zusatz, knoten nur als Name – gilt
    for e in d["zustaende"]:
        e.pop("zerstoert", None)
    d.pop("grundzustand")
    d["zusatz"] = {"grundzustand": "aus"}
    assert schaden.pruefen(lods, d)["ok"] is True
    # Grundfläche: das Wrack ist breiter als die Anlage, bleibt aber auf der immer sichtbaren Platte → kein Hinweis
    assert not r["hinweise"]
    # über Version und Beilage
    schaden.beilage_schreiben(vd)
    assert json.loads((vd / "beilagen" / "zustaende.json").read_text())["grundzustand"] == "aus"
    assert schaden.version_pruefen(vd)["ok"] is True


@pytest.mark.parametrize("fehler, text", [("ohne_zustand", "Anlage_zerstoert ohne gültiges extras.zustand"),
                                          ("sichtbar", "Arm_zerstoert ist nicht ausgeblendet"),
                                          ("ursprung", "anderen Ursprung als aus")])
def test_eigene_namen_fehler_werden_gemeldet(tmp_path, fehler, text):
    from core.dienste import schaden
    vd = _version(tmp_path, fehler=fehler)
    r = schaden.pruefen(schaden.lod_dateien(vd), None)
    assert r["ok"] is False and any(text in f for f in r["fehler"]), r["fehler"]


def test_beilage_mit_anderem_grundzustand_meldet_basis(tmp_path):
    from core.dienste import schaden
    vd = _version(tmp_path, fehler="grund")           # Basis trägt „an“, die Beilage sagt „aus“
    lods = schaden.lod_dateien(vd)
    r = schaden.pruefen(lods, {"format": 1, "grundzustand": "aus", "ursprung": [0, 0, 0], "zustaende": []})
    assert r["ok"] is False


def test_zerstoert_ist_gueltiger_endzustand_im_alten_format(tmp_path):
    """Auch neben „intakt“ ist extras.zustand = "zerstoert" am Knoten <name>_zerstoert gültig."""
    from core.dienste import schaden
    g = demo_glb.schadenskiste(tmp_path / "modell.glb")
    j, b = gb.lesen(g)
    j["nodes"][gb.suchen(j, "Kiste_zerstoert")]["extras"]["zustand"] = "zerstoert"
    gb.schreiben(g, j, b)
    lods = {"lod0": g}
    s = schaden.lesen(g)
    assert s["grundzustand"] == "intakt" and "zerstoert" in [z["name"] for z in s["zustaende"]]
    r = schaden.pruefen(lods, schaden.messen(lods))
    assert not r["fehler"], r


def test_chips_mit_verschachtelter_gruppe(tmp_path):
    from core.dienste import schaden
    g = _anlage(tmp_path / "modell.glb", lampe=True)
    c = {x["zustand"]: x for x in schaden.chips(g)}
    assert set(c) == {"aktiv", "beschaedigt", "zerstoert"}                # ohne den Grundzustand
    assert c["aktiv"]["name"] == "Aktiv"
    assert sorted(c["aktiv"]["zeigen"]) == ["Anlage", "Anlage/Lampe_aktiv", "Arm"]
    assert "Anlage/Lampe" in c["aktiv"]["verbergen"] and "Anlage_zerstoert" in c["aktiv"]["verbergen"]
    assert sorted(c["zerstoert"]["zeigen"]) == ["Anlage/Lampe", "Anlage_zerstoert", "Arm_zerstoert"]
    assert "Anlage" in c["zerstoert"]["verbergen"] and "Arm" in c["zerstoert"]["verbergen"]
    # sichtbare Knoten je Zustand (für Hülle und Boden): die Lampe hängt an der ausgeblendeten Anlage
    j, _ = gb.lesen(g)
    s = schaden.struktur(j)
    ps = {i: p for p, i in gb.pfade(j).items()}
    assert sorted(ps[i] for i in schaden.zustand_knoten(j, s, "zerstoert")) == ["Anlage_zerstoert", "Arm_zerstoert"]
    assert sorted(ps[i] for i in schaden.modell_knoten(j, s, "aktiv")) == ["Anlage", "Anlage/Lampe_aktiv", "Arm",
                                                                           "Platte"]


def test_mcp_zustaende_pruefen_eigene_namen(tmp_path):
    import mcp_server
    from core.dienste import projekte
    pid = projekte.anlegen("Test", "godot")["id"]
    b = projekte.bereich_anlegen(pid, "gebaeude")
    m = projekte.modell_anlegen(pid, b, "Anlage")
    n, vd = projekte.neue_version(pid, b, m)
    _anlage(vd / "modell.glb")
    r = mcp_server.call_tool("zustaende_pruefen", {"projekt": pid, "bereich": b, "modell": m, "beilage_schreiben": True})
    d = json.loads(r["content"][0]["text"])
    assert d["ok"] is True and d["fehler"] == [] and d["zustaende"]["grundzustand"] == "aus"
