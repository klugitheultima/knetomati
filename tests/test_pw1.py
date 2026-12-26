"""PW1: Gelenkprüfung mit gekoppelten Zylindern, doppelseitige Materialien in der Rückseiten-Probe, Grundriss-Felder
für Fenster, Bühnen, Leitern, Standplätze und Marker, ``dach: null`` und das Budget je LOD-Stufe."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

from core.dienste import grundriss as gr
from tests import demo_glb
from tests.test_grundriss import FENSTER, _Haus, haus, plan

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import pruefbilder as PB  # noqa: E402


# ---------------------------------------------------------------------------------------------------------------------
# 1) Gelenkprüfung: Hydraulikzylinder mit „folgt“ werden nachgeführt

def _zylinder_glb(pfad: Path, partner: bool = True) -> Path:
    """Mulde „Bin“ (Scharnier um X bei z = 2, 0 … 10°), daran die Kolbenstange „RamRod“ (Auge bei z = −1), am Boden
    das hohle Rohr „Ram“ (Drehpunkt unten). Stange und Rohr folgen der Mulde (extras.folgt)."""
    b = _Haus()
    bin_ = b.kasten((-0.5, 1.1, -1.2), (0.5, 1.3, 2.0))
    stange = b.kasten((-0.03, 0.3, -1.03), (0.03, 1.1, -0.97))
    wand = [((-0.06, 0.2, -1.06), (0.06, 0.9, -1.045)), ((-0.06, 0.2, -0.955), (0.06, 0.9, -0.94)),
            ((-0.06, 0.2, -1.045), (-0.045, 0.9, -0.955)), ((0.045, 0.2, -1.045), (0.06, 0.9, -0.955))]
    rohr = {"primitives": [b.kasten(lo, hi)["primitives"][0] for lo, hi in wand]}
    zyl = {"art": "drehen", "achse": [1, 0, 0]}
    rohr_name = "Ram" if partner else "Zylinder"         # ohne Gegenstück: anderer Name, folgt etwas anderem
    rod_ex = {"folgt": "Bin", "knetomati": {"teil": "RamRod", "beweglich": {**zyl, "punkt": [0, 1.1, -1.0]}}}
    ram_ex = {"folgt": "Bin" if partner else "Gibts",
              "knetomati": {"teil": rohr_name, "beweglich": {**zyl, "punkt": [0, 0.2, -1.0]}}}
    j = {"scene": 0, "scenes": [{"nodes": [0, 2]}], "meshes": [bin_, stange, rohr],
         "nodes": [{"name": "Bin", "mesh": 0, "children": [1], "extras": {"knetomati": {"teil": "Bin", "beweglich": {
                       "art": "scharnier", "achse": [1, 0, 0], "punkt": [0, 1.1, 2.0], "grenzen": [0, 10]}}}},
                   {"name": "RamRod", "mesh": 1, "extras": rod_ex},
                   {"name": rohr_name, "mesh": 2, "extras": ram_ex}]}
    b.schreiben(pfad, j)
    return pfad


def test_kopplungen_partner_ueber_namen_und_gemeinsames_folgt():
    from core.dienste import gelenke
    gl = [{"name": "TipRam", "art": "drehen", "folgt": "CargoBin"},
          {"name": "TipRamRod", "art": "drehen", "folgt": "CargoBin"},
          {"name": "Zyl_A", "art": "drehen", "folgt": "Arm"}, {"name": "Zyl_B", "art": "drehen", "folgt": "Arm"},
          {"name": "Allein", "art": "drehen", "folgt": "Nichts"}, {"name": "CargoBin", "art": "scharnier"}]
    k = {x["gelenk"]: x["partner"] for x in gelenke.kopplungen(gl)}
    assert k == {"TipRam": "TipRamRod", "TipRamRod": "TipRam", "Zyl_A": "Zyl_B", "Zyl_B": "Zyl_A", "Allein": None}


def test_gelenkpruefung_fuehrt_zylinder_nach(tmp_path):
    from core.dienste import gelenke
    glb = _zylinder_glb(tmp_path / "z.glb")
    info = {g["name"]: g for g in gelenke.lesen(glb)["gelenke"]}
    assert info["Ram"]["folgt"] == "Bin" and info["RamRod"]["folgt"] == "Bin"
    alt = gelenke.gelenk_pruefen(glb, "Bin", schritt=2.5, gekoppelt=False)
    assert alt["posen_mit_schnitt"] > 0
    assert {(x["teil"], x["gegen"]) for x in alt["betroffen"]} & {("Ram", "RamRod")}
    neu = gelenke.gelenk_pruefen(glb, "Bin", schritt=2.5)
    assert neu["posen_mit_schnitt"] == 0 and neu["frei"]
    assert {(k["gelenk"], k["partner"]) for k in neu["gekoppelt"]} == {("Ram", "RamRod"), ("RamRod", "Ram")}
    for p in neu["posen"]:                              # Rohr und Stange bleiben auf einer Linie
        n = p["nachgefuehrt"]
        assert n["RamRod"] + p["pose"] == pytest.approx(n["Ram"], abs=1e-4)
    assert neu["posen"][0]["nachgefuehrt"] == {"Ram": 0.0, "RamRod": 0.0}
    assert neu["posen"][-1]["nachgefuehrt"]["Ram"] != 0.0
    # Werte aus der Stellung (z. B. alle Regler der Oberfläche) gelten für gekoppelte Zylinder nicht
    mit = gelenke.gelenk_pruefen(glb, "Bin", schritt=2.5, stellung={"Ram": 0.0, "RamRod": 0.0})
    assert mit["posen_mit_schnitt"] == 0


def test_gelenkpruefung_ohne_gegenstueck_meldet_es(tmp_path):
    from core.dienste import gelenke
    glb = _zylinder_glb(tmp_path / "z.glb", partner=False)
    r = gelenke.gelenk_pruefen(glb, "Bin", schritt=5)
    assert r["gekoppelt"] == [] and set(r["nicht_nachgefuehrt"]) == {"Zylinder", "RamRod"}


# ---------------------------------------------------------------------------------------------------------------------
# 2) Rückseiten-Probe: doppelseitige Materialien ausgenommen

def _offener_kasten(tmp_path, doppelseitig: bool) -> Path:
    from tests.test_pruefbilder import _glb
    from tests.test_verschmutzung import kasten
    k = kasten(-1, 0, -1, 1, 1.2, 1)
    k["indizes"] = np.delete(k["indizes"], [8, 9], axis=0)                 # Fläche +Z fehlt: Innenseiten sichtbar
    q = _glb(tmp_path / f"k{int(doppelseitig)}.glb", {"Kasten": [k]})
    if doppelseitig:
        j, rest = PB._lesen(q)
        for m in j["materials"]:
            m["doubleSided"] = True
        PB._schreiben(q, j, rest)
    return q


def test_doppelseitige_materialien_gelesen(tmp_path):
    q = _offener_kasten(tmp_path, True)
    assert PB.doppelseitige_materialien(q) == ["Lack"]
    assert PB.doppelseitige_materialien(_offener_kasten(tmp_path, False)) == []
    b = PB.pruefbilder(q, tmp_path / "aus", name="probe", rendern=False)
    assert b["rueckseiten_ausgenommen"] == ["Lack"]


def test_rueckseiten_probe_ueberspringt_doppelseitig(tmp_path):
    from core.motoren import blender
    if not blender.blender_bin():
        pytest.skip("Blender nicht gefunden")
    q = _offener_kasten(tmp_path, True)
    b = PB.pruefbilder(q, tmp_path / "aus", name="glas", px=120, samples=2, uebersicht=False, threads=2)
    anteil = {e["name"]: e.get("magenta_anteil") for e in b["bilder"]}
    assert anteil["ego_hinten"] < 0.001 and b["rueckseiten_auffaellig"] == []


# ---------------------------------------------------------------------------------------------------------------------
# 3) Grundriss: Fensterknoten, dach: null, Bühnen, Leitern, Perches, Marker

def _p(erg) -> dict:
    return {p["punkt"]: p for p in erg["punkte"]}


def test_fensterknoten_sind_keine_bewegliche_oeffnung(tmp_path):
    glb = haus(tmp_path / "h.glb")
    pl = plan()
    pl["geschosse"][0]["oeffnungen"] = [dict(FENSTER, knoten_fenster="Sprosse", knoten_glas="Scheibe")]
    erg = gr.pruefen(glb, pl)
    p = _p(erg)
    assert "Grundriss: bewegliche Öffnungen" not in p
    assert p["Grundriss: Fensterknoten"]["ok"] is True and p["Grundriss: Öffnungen frei"]["ok"] is True
    pl["geschosse"][0]["oeffnungen"][0]["knoten_bruch"] = "Scheibe_Bruch"
    p = _p(gr.pruefen(glb, pl))
    assert p["Grundriss: Fensterknoten"]["ok"] is False and "Scheibe_Bruch" in p["Grundriss: Fensterknoten"]["text"]
    pl["geschosse"][0]["oeffnungen"][0]["knoten_glas"] = ""
    assert any("knoten_glas" in f for f in gr.schema_pruefen(pl)["fehler"])


def test_fensterknoten_alte_namen_werden_erkannt(tmp_path):
    glb = haus(tmp_path / "h.glb")
    pl = plan()
    pl["geschosse"][0]["oeffnungen"][1].update(fenster_knoten="Sprosse", glas="Scheibe")
    s = gr.schema_pruefen(pl)
    assert s["ok"] is None and any("knoten_fenster" in h for h in s["hinweise"])
    n = gr.normalisieren(pl)["geschosse"][0]["oeffnungen"][1]
    assert n["knoten_fenster"] == "Sprosse" and n["knoten_glas"] == "Scheibe" and "glas" not in n
    assert "glas" in pl["geschosse"][0]["oeffnungen"][1]                    # Eingabe bleibt unverändert
    assert _p(gr.pruefen(glb, pl))["Grundriss: Fensterknoten"]["ok"] is True


def test_dach_null_fuer_offene_anlagen(tmp_path):
    glb = haus(tmp_path / "h.glb")
    pl = plan()
    pl["dach"] = None
    assert gr.schema_pruefen(pl)["ok"] is True
    p = _p(gr.pruefen(glb, pl))
    assert p["Grundriss: Dach"]["ok"] is True and "offene Anlage" in p["Grundriss: Dach"]["text"]
    del pl["dach"]
    assert any("null" in f for f in gr.schema_pruefen(pl)["fehler"])
    assert gr.grundriss_aus_waenden([], dach_knoten=None)["dach"] is None


PODEST = [[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0]]


def _anlage(pfad: Path, hindernis: bool = False, ohne_marker: bool = False) -> Path:
    """Podest 2 × 2 m (Oberkante 3,0 m) auf vier Stützen, Leiter an der Westseite (x = −0,2), Marker als leere Knoten."""
    b = _Haus()
    meshes = [b.kasten((0.0, 2.9, 0.0), (2.0, 3.0, 2.0))]
    nodes = [{"name": "Podest", "mesh": 0}]
    for x, z in ((0.0, 0.0), (1.9, 0.0), (0.0, 1.9), (1.9, 1.9)):
        meshes.append(b.kasten((x, 0.0, z), (x + 0.1, 2.9, z + 0.1)))
        nodes.append({"name": f"Stuetze_{len(nodes)}", "mesh": len(meshes) - 1})
    if hindernis:                                    # Rohr quer durch den Steigraum
        meshes.append(b.kasten((-0.7, 1.5, 0.8), (-0.3, 1.6, 1.2)))
        nodes.append({"name": "Rohr", "mesh": len(meshes) - 1})
    marker = {"L1_Bottom": [-0.7, 0.0, 1.0], "L1_Top": [0.5, 3.0, 1.0], "Port": [2.0, 1.0, 1.0]}
    for n, t in marker.items():
        if ohne_marker and n == "Port":
            continue
        nodes.append({"name": n, "translation": t})
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes})
    return pfad


def _anlage_plan(**aend) -> dict:
    d = {"format": 1, "dach": None,
         "geschosse": [{"name": "Boden", "boden_y": 0.0, "hoehe": 3.0, "waende": []}],
         "buehne": {"name": "Podest", "boden_y": 3.0, "polygon": PODEST, "knoten": "Podest"},
         "ladders": [{"id": "L1", "units": ["commander"], "leiter_xz": [-0.2, 1.0],
                      "marker": {"bottom": "L1_Bottom", "top": "L1_Top"},
                      "stops": [{"pos": [-0.7, 1.0], "height_m": 0.0, "perch": ""},
                                {"pos": [0.5, 1.0], "height_m": 3.0, "perch": "P1"}]}],
         "perches": [{"id": "P1", "pos": [1.0, 1.0], "height_m": 3.0, "access": "leiter", "places": 1,
                      "ladder": "L1", "buehne": "Podest"}],
         "marker": {"Port": {"pos": [2.0, 1.0], "height_m": 1.0}}}
    d.update(aend)
    return d


def test_buehne_wird_liste_und_schema_ist_gruen(tmp_path):
    d = _anlage_plan()
    assert gr.schema_pruefen(d)["ok"] is True
    n = gr.normalisieren(d)
    assert isinstance(n["buehne"], list) and n["buehne"][0]["name"] == "Podest"
    vd = tmp_path / "v1"
    gr.schreiben(vd, d)
    assert isinstance(json.loads((vd / "beilagen" / "grundriss.json").read_text())["buehne"], list)


@pytest.mark.parametrize("aendern, text", [
    (lambda d: d["ladders"][0]["stops"].reverse(), "von unten nach oben"),
    (lambda d: d["perches"].append(dict(d["perches"][0])), "doppelt"),
    (lambda d: d["ladders"][0]["stops"][1].update(perch="P9"), "„P9“ gibt es nicht"),
    (lambda d: d["perches"][0].update(height_m=2.0), "passt nicht zu Perch"),
    (lambda d: d["perches"][0].update(buehne="Gibts"), "Bühne „Gibts“"),
    (lambda d: d["ladders"][0].update(stops=d["ladders"][0]["stops"][:1]), "mindestens Fuß"),
    (lambda d: d.update(marker={"Port": {"pos": [1, 2, 3], "height_m": 1}}), "marker „Port“"),
])
def test_schema_fehler_begehbar(aendern, text):
    d = json.loads(json.dumps(_anlage_plan()))
    aendern(d)
    s = gr.schema_pruefen(d)
    assert s["ok"] is False and any(text in f for f in s["fehler"]), s["fehler"]


def test_schema_hinweis_fuss_mit_perch():
    d = _anlage_plan()
    d["ladders"][0]["stops"][0]["perch"] = "P1"
    assert any("Fuß mit Perch" in h for h in gr.schema_pruefen(d)["hinweise"])


def test_anlage_gegen_glb_gruen(tmp_path):
    glb = _anlage(tmp_path / "a.glb")
    erg = gr.pruefen(glb, _anlage_plan())
    p = _p(erg)
    for k in ("Grundriss: Bühnen", "Grundriss: Leitern", "Grundriss: Standplätze", "Grundriss: Marker",
              "Grundriss: Dach"):
        assert p[k]["ok"] is True, p[k]
    L = erg["begehbar"]["leitern"][0]
    assert L["steigraum"]["ok"] and L["ausstiege"][0]["ok"] and L["stops"][1]["boden_gemessen"] == 3.0
    assert {m["name"] for m in erg["begehbar"]["marker"]} == {"L1_Bottom", "L1_Top", "Port"}
    linien = gr.overlay_linien(_anlage_plan(), erg)
    arten = {x["art"] for x in linien}
    assert {"buehne", "leiter", "perch", "marker"} <= arten
    assert not any(x["ok"] is False for x in linien)


def test_anlage_findet_hindernis_marker_und_perch_ohne_boden(tmp_path):
    glb = _anlage(tmp_path / "a.glb", hindernis=True, ohne_marker=True)
    d = _anlage_plan()
    d["perches"][0]["pos"] = [3.0, 1.0]                  # neben dem Podest: kein Boden
    d["ladders"][0]["stops"][1]["pos"] = [3.0, 1.0]
    erg = gr.pruefen(glb, d)
    p = _p(erg)
    assert p["Grundriss: Leitern"]["ok"] is False and "Steigraum" in p["Grundriss: Leitern"]["text"]
    assert "Rohr" in erg["begehbar"]["leitern"][0]["steigraum"]["im_weg"]
    assert p["Grundriss: Standplätze"]["ok"] is False
    assert p["Grundriss: Marker"]["ok"] is False and "Port" in p["Grundriss: Marker"]["text"]
    rot = {x["art"] for x in gr.overlay_linien(d, erg) if x["ok"] is False}
    assert {"leiter", "perch"} <= rot


def test_marker_lage_und_leiter_ohne_leiter_xz(tmp_path):
    glb = _anlage(tmp_path / "a.glb")
    d = _anlage_plan()
    d["marker"]["Port"]["height_m"] = 2.0                # Marker liegt 1 m tiefer als angegeben
    del d["ladders"][0]["leiter_xz"]                     # Lage aus dem Fuß-Marker bzw. Richtung zum obersten Halt
    erg = gr.pruefen(glb, d)
    p = _p(erg)
    assert p["Grundriss: Marker"]["ok"] is False and "neben der angegebenen Lage" in p["Grundriss: Marker"]["text"]
    assert erg["begehbar"]["leitern"][0]["steigraum"] is not None


def test_echte_beilage_ohne_begehbares_bleibt_wie_bisher(tmp_path):
    glb = haus(tmp_path / "h.glb")
    erg = gr.pruefen(glb, plan())
    assert "begehbar" not in erg and erg["ok"] is not False


# ---------------------------------------------------------------------------------------------------------------------
# 4) Budget je LOD-Stufe für zustaende_pruefen

def _version(pid=None):
    from core.dienste import projekte, versionen
    pid = pid or projekte.anlegen("Budget", "godot")["id"]
    b = projekte.bereich_anlegen(pid, "gebaeude")
    m = projekte.modell_anlegen(pid, b, "Kiste")
    n, vd = projekte.neue_version(pid, b, m)
    versionen.manifest_schreiben(vd, {"modell": m, "version": n})
    demo_glb.schadenskiste(vd / "modell.glb")
    shutil.copy(vd / "modell.glb", vd / "modell_lod1.glb")
    return pid, b, m, vd


def _budget_punkt(erg) -> dict:
    return next(p for p in erg["punkte"] if p["punkt"] == "Zustände: Budget")


def test_budget_ohne_angaben_gelb():
    from core.dienste import schaden
    _pid, _b, _m, vd = _version()
    assert schaden.budget_der_version(vd) == ({}, {})
    p = _budget_punkt(schaden.version_pruefen(vd))
    assert p["ok"] is None and "kein Budget je Stufe gefunden" in p["text"]


def test_budget_aus_auftrag_und_manifest_je_stufe():
    from core.dienste import auftraege, schaden, versionen
    pid, b, m, vd = _version()
    auftraege.anlegen(pid, {"titel": "Kiste", "bereich": b, "modell": m, "max_dreiecke": 5000})
    versionen.manifest_aendern(vd, lod1={"datei": "modell_lod1.glb", "budget": 4000})
    werte, quelle = schaden.budget_der_version(vd)
    assert werte == {"lod0": 5000, "lod1": 4000}
    assert quelle["lod0"] == "Auftrag max_dreiecke" and quelle["lod1"] == "Manifest"
    erg = schaden.version_pruefen(vd)
    p = _budget_punkt(erg)
    assert p["ok"] is True and "Budget 5000 aus Auftrag" in p["text"] and "Budget 4000 aus Manifest" in p["text"]
    assert erg["budget"]["je_stufe"] == {"lod0": 5000, "lod1": 4000}
    # Angabe beim Aufruf und Manifest schaden.budget gehen vor
    assert schaden.budget_der_version(vd, {"lod0": 7})[0]["lod0"] == 7
    versionen.manifest_aendern(vd, schaden={"budget": {"lod0": 6000}})
    assert schaden.budget_der_version(vd)[0] == {"lod0": 6000, "lod1": 4000}
    assert _budget_punkt(schaden.version_pruefen(vd, {"lod1": 5}))["ok"] is False


def test_budget_nah_fern_und_projekt_toml():
    from core.dienste import projekte, schaden, versionen
    pid, b, _m, vd = _version()
    versionen.manifest_aendern(vd, budget={"nah": 7400, "fern": 1300})
    assert schaden.budget_der_version(vd)[0] == {"lod0": 7400, "lod1": 1300}
    versionen.manifest_aendern(vd, budget=None)
    projekte._abschnitte_schreiben(pid, {"budgets": {b: 900}})
    werte, quelle = schaden.budget_der_version(vd)
    assert werte == {"lod0": 900} and quelle["lod0"] == "projekt.toml [budgets]"


def test_mcp_zustaende_pruefen_nennt_budget():
    import mcp_server
    from core.dienste import auftraege
    pid, b, m, _vd = _version()
    auftraege.anlegen(pid, {"titel": "Kiste", "bereich": b, "modell": m, "max_dreiecke": 5000})
    r = mcp_server.call_tool("zustaende_pruefen", {"projekt": pid, "bereich": b, "modell": m,
                                                   "beilage_schreiben": True})
    d = json.loads(r["content"][0]["text"])
    assert d["budget"]["je_stufe"]["lod0"] == 5000
    assert next(p for p in d["punkte"] if p["punkt"] == "Zustände: Budget")["ok"] is True


# ---------------------------------------------------------------------------------------------------------------------
# Öffentliches Repo: keine Namen oder Pfade aus der Werkstatt in den geänderten Dateien

def test_keine_privaten_pfade_in_geaenderten_dateien():
    import re
    for rel in ("core/dienste/gelenke.py", "core/dienste/grundriss.py", "core/dienste/schaden.py",
                "werkzeuge/blender/pruefbilder.py", "tests/test_pw1.py"):
        t = (PROG / rel).read_text(encoding="utf-8")
        assert "/" + "home/" not in t and "/" + "media/" not in t, rel
        assert not re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", t), rel


def test_geschlossene_laeden_zaehlen_nicht_als_hindernis(tmp_path):
    """Klappläden (``knoten_laeden``) lassen sich öffnen – wie Glas zählen sie bei „Öffnungen frei“ nicht."""
    glb = haus(tmp_path / "h.glb", laden_zu=True)
    pl = plan()
    assert _p(gr.pruefen(glb, pl))["Grundriss: Öffnungen frei"]["ok"] is False
    pl["geschosse"][0]["oeffnungen"][1]["knoten_laeden"] = ["Laden"]
    assert gr.schema_pruefen(pl)["fehler"] == []
    assert _p(gr.pruefen(glb, pl))["Grundriss: Öffnungen frei"]["ok"] is True
    pl["geschosse"][0]["oeffnungen"][1]["knoten_laeden"] = "Laden"
    assert any("knoten_laeden" in f for f in gr.schema_pruefen(pl)["fehler"])


def test_zustandsknoten_nach_kennzeichen_zaehlen_nicht(tmp_path):
    """Ein Wrack-Knoten (extras.damage_only nach den Projekt-Kennzeichen) ist im Grundzustand nicht da und versperrt
    darum auch keine Öffnung."""
    from core.dienste import kennzeichen
    glb = haus(tmp_path / "h.glb", laden_zu=True, laden_extras={"damage_only": True})
    pl = plan()
    kennzeichen.regeln_setzen(None)
    assert _p(gr.pruefen(glb, pl))["Grundriss: Öffnungen frei"]["ok"] is False      # ohne Regeln: Hindernis
    kennzeichen.regeln_setzen([{"id": "wrack", "extras": "damage_only", "art": "schaden", "zustand": "zerstoert"}])
    try:
        assert _p(gr.pruefen(glb, pl))["Grundriss: Öffnungen frei"]["ok"] is True
    finally:
        kennzeichen.regeln_setzen(None)
