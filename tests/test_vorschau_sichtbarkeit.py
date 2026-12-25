"""Vorschaubilder zeigen nur den Standardzustand: Knoten mit KHR_node_visibility visible=false (Zustandsknoten wie
Wracks) bleiben weg, die Kennzeichen-Regeln eines Projekts (Damage/Destroyed …) gelten weiter.
Synthetische Modelle, keine Projektdaten."""
import pytest

from core.motoren import blender
from tests import demo_glb
from werkzeuge.blender import _glb_bau as gb

BLENDER = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")
AUS = {"KHR_node_visibility": {"visible": False}}


def test_ohne_ausgeblendete(tmp_path):
    g = demo_glb.schadenskiste(tmp_path / "k.glb")
    j, _ = gb.lesen(g)
    k = gb.ohne_ausgeblendete(j)
    assert [n["name"] for n in k["nodes"]] == ["Kiste"] and len(k["meshes"]) == 1
    assert len(j["nodes"]) == 6                                   # das Original bleibt unverändert
    assert gb.ohne_ausgeblendete(k) is None                        # nichts ausgeblendet
    # alles ausgeblendet: lieber die Datei wie sie ist
    j2 = {"nodes": [{"name": "A", "mesh": 0, "extensions": AUS}], "meshes": [{"primitives": []}], "scenes": [{"nodes": [0]}]}
    assert gb.ohne_ausgeblendete(j2) is None


def _mit_wrack(pfad):
    """Kennzeichen-Modell (Body mit Turm, Damage, Destroyed – je Kasten 12 Dreiecke) plus ein großes, per
    KHR_node_visibility ausgeblendetes Wrack „Body_zerstoert“ weit daneben."""
    demo_glb.kennzeichenmodell(pfad, "namen")
    j, b = gb.lesen(pfad)
    quelle = demo_glb._Bau()
    wrack = quelle.kasten((10, 0, -4), (18, 6, 4))
    # Kasten in die Datei übernehmen: eigener Binärteil hinten anhängen
    versatz = len(b) + (-len(b) % 4)
    b = bytearray(b) + b"\0" * (versatz - len(b)) + quelle.bin
    nv = len(j["bufferViews"])
    for v in quelle.views:
        j["bufferViews"].append({**v, "byteOffset": v["byteOffset"] + versatz})
    na = len(j["accessors"])
    for a in quelle.acc:
        j["accessors"].append({**a, "bufferView": a["bufferView"] + nv})
    prim = wrack["primitives"][0]
    prim["attributes"] = {"POSITION": prim["attributes"]["POSITION"] + na}
    prim["indices"] += na
    prim.pop("material", None)
    j["meshes"].append(wrack)
    j["nodes"].append({"name": "Body_zerstoert", "mesh": len(j["meshes"]) - 1, "extensions": AUS,
                       "extras": {"zustand": "zerstoert", "zerstoert": True}})
    j["scenes"][0]["nodes"].append(len(j["nodes"]) - 1)
    j.setdefault("extensionsUsed", []).append("KHR_node_visibility")
    gb.schreiben(pfad, j, b)
    return pfad


@BLENDER
def test_vorschau_nur_standardzustand(tmp_path, monkeypatch):
    from core.dienste import kennzeichen, projekte
    from tests.test_kennzeichen import REGELN, _projekt_mit_regeln
    monkeypatch.setenv("KNETOMATI_VORSCHAU_ENGINE", "cycles")
    monkeypatch.setenv("KNETOMATI_VORSCHAU_SAMPLES", "1")
    kennzeichen.regeln_setzen(None)
    pid = _projekt_mit_regeln(REGELN)
    b = projekte.bereich_anlegen(pid, "gebaeude")
    m = projekte.modell_anlegen(pid, b, "Pumpe")
    _n, vd = projekte.neue_version(pid, b, m)
    g = _mit_wrack(vd / "modell.glb")
    erg = blender.ausfuehren("vorschau.py", g, tmp_path / "ansicht", "30", 64, "+Y")
    # nur Body + Turm: das ausgeblendete Wrack (KHR) und Damage/Destroyed (Kennzeichen) fehlen
    assert erg["dreiecke"] == 24, erg
    assert erg["masse_m"] == pytest.approx([2, 2, 2], abs=1e-3)
    assert (tmp_path / "ansicht_0.png").is_file()
    # ohne Regelsatz (Datei außerhalb des Projekts): Damage/Destroyed sind sichtbar, das KHR-Wrack bleibt trotzdem weg
    frei = _mit_wrack(tmp_path / "frei.glb")
    erg = blender.ausfuehren("vorschau.py", frei, tmp_path / "frei", "30", 64, "+Y")
    assert erg["dreiecke"] == 48 and erg["masse_m"][0] < 8, erg
