"""Zusatz-Zustände (``extras.zusatz`` / ``wirkung = "zusaetzlich"``): ein Schadensnetz kommt zum sichtbaren Körper dazu
statt ihn zu ersetzen. Basis ist ein leerer Knoten, Hülle, Boden und Budget gelten für Basis plus Zusatz.
Synthetische Modelle, keine Projektdaten."""
import json
from pathlib import Path

from tests import demo_glb
from werkzeuge.blender import _glb_bau as gb

AUS = {"KHR_node_visibility": {"visible": False}}


def _fahrzeug(pfad: Path, zusatz: bool = True) -> Path:
    """Körper (am Boden) mit immer sichtbarem Aufbau als Kind und der Zusatz-Gruppe Schaden / Schaden_beschaedigt
    (flaches Netz auf dem Aufbau, schwebt allein betrachtet). Je Kasten 12 Dreiecke."""
    b = demo_glb._Bau()
    m = [b.kasten((-1, 0, -2), (1, 1, 2)),              # 0 Körper
         b.kasten((-0.8, 1, -1.5), (0.8, 2, 1.5)),      # 1 Aufbau
         b.kasten((-0.3, 2.0, -0.3), (0.3, 2.01, 0.3))]  # 2 Schadensnetz (liegt auf dem Aufbau)
    kenn = {"zusatz": True, "wirkung": "zusaetzlich"} if zusatz else {}
    nodes = [
        {"name": "Body", "mesh": 0, "children": [1, 2, 3]},
        {"name": "Aufbau", "mesh": 1},
        {"name": "Schaden", "extras": {"zustand": "aus", **kenn}},
        {"name": "Schaden_beschaedigt", "mesh": 2, "extras": {"zustand": "beschaedigt", **kenn}, "extensions": AUS},
    ]
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes, "meshes": m,
                       "extensionsUsed": ["KHR_node_visibility"]})
    return Path(pfad)


def _version(tmp_path, **kw) -> Path:
    vd = tmp_path / "v1"
    vd.mkdir(exist_ok=True)
    _fahrzeug(vd / "modell.glb", **kw)
    _fahrzeug(vd / "modell_lod1.glb", **kw)
    return vd


def test_zusatz_struktur_messen_pruefen(tmp_path):
    from core.dienste import schaden
    vd = _version(tmp_path)
    lods = schaden.lod_dateien(vd)
    j, _ = gb.lesen(lods["lod0"])
    s = schaden.struktur(j)
    assert s["grundzustand"] == "aus" and s["gruppen"][0]["zusatz"] is True
    z = {x["name"]: x for x in s["zustaende"]}
    assert z["beschaedigt"]["zusatz"] is True and z["aus"]["zusatz"] is False
    # Budget je sichtbarem Zustand: Körper + Aufbau (24), beschädigt zusätzlich das Schadensnetz (36)
    assert schaden.zustand_dreiecke(j, s, "aus") == 24 and schaden.zustand_dreiecke(j, s, "beschaedigt") == 36
    d = schaden.messen(lods)
    e = {x["name"]: x for x in d["zustaende"]}
    assert e["beschaedigt"]["zusatz"] is True and e["beschaedigt"]["wirkung"] == "zusaetzlich"
    assert e["beschaedigt"]["haengt_an"] == "Body" and "zusatz" not in e["aus"]
    assert e["beschaedigt"]["dreiecke"] == {"lod0": 36, "lod1": 36}
    assert e["beschaedigt"]["huelle"]["min"][1] == 0.0          # Unterkante vom ganzen Modell, nicht vom Netz
    r = schaden.pruefen(lods, d, {"lod0": 36, "lod1": 36})
    assert r["ok"] is True, r
    r = schaden.pruefen(lods, d, {"lod0": 30})
    assert r["ok"] is False and any("beschaedigt: 36 > 30" in f for f in r["fehler"])


def test_zusatz_kennung_muss_zur_beilage_passen(tmp_path):
    from core.dienste import schaden
    vd = _version(tmp_path)
    lods = schaden.lod_dateien(vd)
    d = schaden.messen(lods)
    for e in d["zustaende"]:
        e.pop("zusatz", None)
        e.pop("wirkung", None)
    r = schaden.pruefen(lods, d)
    assert r["ok"] is False and any("zusatz-Kennung" in f for f in r["fehler"])


def test_ohne_zusatz_kennung_bleibt_es_ein_ersatz(tmp_path):
    """Ohne Kennung gilt das alte Verhalten: nur die Zustandsknoten zählen, das leere „aus“ hat keine Geometrie."""
    from core.dienste import schaden
    vd = _version(tmp_path, zusatz=False)
    r = schaden.pruefen(schaden.lod_dateien(vd), None)
    assert r["ok"] is False and any("keine Geometrie" in f for f in r["fehler"])


def test_beilage_behaelt_eigene_angaben(tmp_path):
    from core.dienste import schaden
    vd = _version(tmp_path)
    schaden.beilage_schreiben(vd)
    p = vd / "beilagen" / "zustaende.json"
    d = json.loads(p.read_text())
    next(e for e in d["zustaende"] if e["name"] == "beschaedigt")["bleibt_sichtbar"] = ["Body", "Body/Aufbau"]
    p.write_text(json.dumps(d))
    schaden.beilage_schreiben(vd)
    d2 = json.loads(p.read_text())
    e = next(e for e in d2["zustaende"] if e["name"] == "beschaedigt")
    assert e["bleibt_sichtbar"] == ["Body", "Body/Aufbau"] and e["zusatz"] is True
    assert schaden.version_pruefen(vd)["ok"] is True


def test_zustand_glb_und_chips_mit_zusatz(tmp_path):
    from core.dienste import schaden
    g = _fahrzeug(tmp_path / "modell.glb")
    k = schaden.zustand_glb(g, "Body/Schaden_beschaedigt", tmp_path / "besch.glb")
    j, _ = gb.lesen(k)
    namen = {n["name"] for n in j["nodes"]}
    assert {"Body", "Aufbau", "Schaden_beschaedigt"} <= namen
    assert not any(gb.ausgeblendet(n) for n in j["nodes"])
    c = {x["zustand"]: x for x in schaden.chips(g)}
    assert c["beschaedigt"]["zeigen"] == ["Body/Schaden_beschaedigt"] and c["beschaedigt"]["verbergen"] == ["Body/Schaden"]


def test_pruefstand_zaehlt_zusatz_mit_dem_ganzen_modell(tmp_path):
    from core.dienste import pruefstand, schaden
    vd = _version(tmp_path)
    schaden.beilage_schreiben(vd)
    d = pruefstand.schaden_lesen(vd / "modell.glb")
    z = {e["name"]: e for e in d["zustaende"]}
    assert z["beschaedigt"]["dreiecke"]["lod0"] == 36 and z["aus"]["dreiecke"]["lod0"] == 24
    assert z["beschaedigt"]["unterkante"] == 0.0 and z["beschaedigt"]["ok"] is True, z["beschaedigt"]["pruefung"]
    assert d["ok_gesamt"] is True, d.get("pruefung_gesamt")
    # die Beilage nennt Pfade (Body/Schaden …): kein Hinweis „Knoten passt nicht“
    assert all(x["ok"] is True for e in d["zustaende"] for x in e["pruefung"]), [e["pruefung"] for e in d["zustaende"]]
