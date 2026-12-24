"""Zustände nach vorhandenen Kennzeichen (extras damage_only/build_only/phase_*/state_only, Knotennamen
Damage/Destroyed): ausgeblendet und nicht gezählt, Budget und Hülle je Zustand, Chips, Prüfliste, Regeln."""
import json

import pytest

from core.dienste import glb, kennzeichen, versionen, zustaende
from tests import demo_glb


# Regelsatz wie ihn ein Projekt in projekt.toml unter [konventionen.zustaende] mitbringt (synthetisch)
REGELN = [
    {"id": "wrack", "extras": "damage_only", "art": "schaden", "zustand": "zerstoert", "wirkung": "ersetzt",
     "ersetzt_aus": "replaces"},
    {"id": "geruest", "extras": "build_only", "art": "bau", "zustand": "geruest"},
    {"id": "betrieb", "extras": "state_only", "art": "betrieb", "zustand_aus": "state", "zustand": "betrieb"},
    {"id": "phase", "extras": "phase_id", "art": "phase", "zustand_aus": "phase_id", "text_aus": "phase_name",
     "ordnung_aus": "phase_start", "verborgen": False},
    {"id": "name_zerstoert", "knoten": "destroyed", "art": "schaden", "zustand": "zerstoert", "wirkung": "ersetzt"},
    {"id": "name_schaden", "knoten": "damage", "art": "schaden", "zustand": "beschaedigt"},
]


@pytest.fixture(autouse=True)
def _regeln():
    kennzeichen.regeln_setzen(REGELN)
    yield
    kennzeichen.regeln_setzen(None)


def _projekt_mit_regeln(regeln=REGELN):
    """Projekt in der Test-Werkstatt, Regelsatz in projekt.toml (wie die App ihn schreibt)."""
    from core.dienste import _datei, projekte
    pid = projekte.anlegen("Test", "godot")["id"]
    t = projekte.lade(pid)
    t["konventionen"] = {"zustaende": {"regeln": regeln}}
    _datei.schreiben(projekte.projekt_pfad(pid) / "projekt.toml", _datei.toml_text(t))
    return pid


def _nach_id(d):
    return {z["id"]: z for z in [d["standard"]] + d["zustaende"]}


def test_extras_zustaende_und_zaehlung(tmp_path):
    p = demo_glb.kennzeichenmodell(tmp_path / "anlage.glb")
    assert glb.info(p)["dreiecke"] == 24                  # nur Sockel + Aufbau (Betrieb, Gerüst, Wrack aus)
    z = _nach_id(kennzeichen.zustaende(p))
    assert z["kennzeichen:standard"]["dreiecke"] == 24
    assert sorted(z["kennzeichen:standard"]["verbergen"]) == ["Geruest", "Phase_Oben/Betrieb", "Zerstoert"]
    assert z["kennzeichen:betrieb:laden"]["dreiecke"] == 36
    wrack = z["kennzeichen:schaden:zerstoert"]
    assert wrack["dreiecke"] == 12 and wrack["masse"] == pytest.approx([3, 0.5, 3])
    assert sorted(wrack["verbergen"]) == ["Geruest", "Phase_Oben", "Phase_Unten"]
    p1, p2 = z["kennzeichen:phase:unten"], z["kennzeichen:phase:oben"]
    assert p1["name"] == "Bauphase 1: Sockel" and p1["dreiecke"] == 24      # Sockel + Gerüst
    assert p2["dreiecke"] == 36 and "Phase_Oben/Betrieb" in p2["verbergen"]
    assert "kennzeichen:bau:geruest" not in z                                # Gerüst gehört zu den Phasen
    assert all(x["art"] == "sichtbarkeit" for x in z.values())


def test_namen_damage_destroyed(tmp_path):
    p = demo_glb.kennzeichenmodell(tmp_path / "pumpe.glb", "namen")
    assert glb.info(p)["dreiecke"] == 24
    z = _nach_id(kennzeichen.zustaende(p))
    assert z["kennzeichen:schaden:beschaedigt"]["dreiecke"] == 36            # kommt dazu
    zerst = z["kennzeichen:schaden:zerstoert"]
    assert zerst["dreiecke"] == 12 and sorted(zerst["verbergen"]) == ["Body", "Damage"]   # ersetzt den Rest


def test_ohne_regeln_bleibt_alles_wie_bisher(tmp_path):
    kennzeichen.regeln_setzen(None)                    # Datei außerhalb eines Projekts: nur unser Format
    p = demo_glb.kennzeichenmodell(tmp_path / "anlage.glb")
    assert kennzeichen.regeln(p) == [] and glb.info(p)["dreiecke"] == 60      # alle fünf Kästen
    assert kennzeichen.chips(p) == [] and not kennzeichen.hat_kennzeichen(p)


def test_regelsatz_aus_projekt_toml():
    from core.dienste import projekte
    kennzeichen.regeln_setzen(None)
    pid = _projekt_mit_regeln()
    assert [r["id"] for r in kennzeichen.regeln(pid)] == [r["id"] for r in REGELN]
    b = projekte.bereich_anlegen(pid, "anlagen")
    m = projekte.modell_anlegen(pid, b, "Pumpe")
    n, vd = projekte.neue_version(pid, b, m)
    p = demo_glb.kennzeichenmodell(vd / "modell.glb", "namen")
    assert kennzeichen.regeln(p)[0]["id"] == "wrack"   # über den Pfad gefunden
    assert glb.info(p)["dreiecke"] == 24
    # anderer Regelsatz (anderes Spiel): nur „Turm“ ist ein Zustand, Damage/Destroyed zählen normal
    t = projekte.lade(pid)
    t["konventionen"] = {"zustaende": {"regeln": [{"id": "turm", "knoten": "turm", "art": "bau", "zustand": "turm"}]}}
    from core.dienste import _datei
    _datei.schreiben(projekte.projekt_pfad(pid) / "projekt.toml", _datei.toml_text(t))
    assert glb.info(p)["dreiecke"] == 36
    assert [z["id"] for z in zustaende.ermitteln(p)["schaden"]] == ["kennzeichen:bau:turm"]
    # eigene Werte-Abbildung je Regel
    r = {"id": "x", "extras": "st", "zustand_aus": "st", "namen": {"kaputt": "zerstoert"}, "art": "schaden"}
    j = {"nodes": [{"name": "A", "mesh": 0}, {"name": "B", "mesh": 0, "extras": {"st": "kaputt"}}],
         "scenes": [{"nodes": [0, 1]}]}
    assert [z["zustand"] for z in kennzeichen.zustaende(j, messen=False, regeln_liste=[r])["zustaende"]] == ["zerstoert"]
    assert not kennzeichen.verborgen({"name": "Destroyed", "extras": {"kennzeichen_aus": True}}, REGELN)


def test_chips_pose_und_posiertes_glb(tmp_path):
    p = demo_glb.kennzeichenmodell(tmp_path / "anlage.glb")
    erg = zustaende.ermitteln(p, mit_schaden=True)
    ids = [z["id"] for z in erg["zustaende"]]
    assert "kennzeichen:schaden:zerstoert" in ids and "kennzeichen:phase:oben" in ids
    assert zustaende.ruhe_verbergen(p) == kennzeichen.zustaende(p)["standard"]["verbergen"]
    z = next(z for z in erg["schaden"] if z["id"] == "kennzeichen:betrieb:laden")
    ziel = zustaende.posiertes_glb(p, zustaende.pose_von(z), tmp_path / "laden.glb")
    assert glb.info(ziel)["dreiecke"] == 36
    ziel = zustaende.posiertes_glb(p, {"id": "kennzeichen:schaden:zerstoert", "art": "sichtbarkeit"},
                                   tmp_path / "wrack.glb")
    assert glb.info(ziel)["dreiecke"] == 12


def test_pruefliste_budget_je_zustand(tmp_path):
    vd = tmp_path / "v1"
    vd.mkdir()
    demo_glb.kennzeichenmodell(vd / "modell.glb")
    pp = kennzeichen.pruefpunkte(vd, 30)
    assert len(pp) == 1 and pp[0]["ok"] is False and "Laden 36/30 (zu viel)" in pp[0]["text"]
    assert kennzeichen.pruefpunkte(vd, 30, {"laden": 40, "oben": 40})[0]["ok"] is True
    assert kennzeichen.pruefpunkte(vd, None)[0]["ok"] is None
    pl = versionen.pruefliste("p", {"max_dreiecke": 30, "max_dreiecke_zustaende": {"laden": 40, "oben": 40}}, vd)
    budget = next(x for x in pl if x["punkt"] == "Dreiecke im Budget")
    assert budget["ok"] is True and budget["text"].startswith("24 ")
    assert next(x for x in pl if x["punkt"] == "Zustände: Dreiecke je Zustand")["ok"] is True


def test_fehlender_ersetzter_knoten_und_ohne_kennzeichen(tmp_path):
    p = demo_glb.kennzeichenmodell(tmp_path / "anlage.glb")
    j = glb._json_chunk(p)
    j["nodes"][6]["extras"]["replaces"] = "Phase_Unten,Gibtsnicht"
    d = kennzeichen.zustaende(j, messen=False)
    assert any("Gibtsnicht" in h for h in d["hinweise"])
    vd = tmp_path / "v1"
    vd.mkdir()
    demo_glb.klappwand(vd / "modell.glb")
    assert kennzeichen.pruefpunkte(vd, 100) == [] and kennzeichen.chips(vd / "modell.glb") == []


def test_mcp_zustaende_pruefen_mit_kennzeichen():
    import mcp_server
    from core.dienste import projekte
    kennzeichen.regeln_setzen(None)
    pid = _projekt_mit_regeln()
    b = projekte.bereich_anlegen(pid, "anlagen")
    m = projekte.modell_anlegen(pid, b, "Anlage")
    n, vd = projekte.neue_version(pid, b, m)
    demo_glb.kennzeichenmodell(vd / "modell.glb")
    r = mcp_server.call_tool("zustaende_pruefen", {"projekt": pid, "bereich": b, "modell": m, "budget": {"lod0": 40}})
    assert not r.get("isError"), r
    d = json.loads(r["content"][0]["text"])
    namen = {z["id"]: z["dreiecke"] for z in d["kennzeichen"]["lod0"]["zustaende"]}
    assert namen["kennzeichen:standard"] == 24 and namen["kennzeichen:schaden:zerstoert"] == 12
    assert d["kennzeichen_pruefung"][0]["ok"] is True
