"""Prüfbilder-Werkzeug (werkzeuge/blender/pruefbilder.py): Verbindungsprobe, Kameras, Rückseiten-Probe, Kontaktbogen."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import pruefbilder as PB  # noqa: E402
from core.dienste import glb_skin  # noqa: E402

from tests.test_verschmutzung import kasten  # noqa: E402


def _glb(pfad, teile, versteckt=()):
    """GLB mit einem Knoten je Teil: teile = {name: [prim, …]}; versteckt = Namen mit KHR_node_visibility false."""
    namen = list(teile)
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(namen)))}],
         "nodes": [{"name": n, "mesh": i} for i, n in enumerate(namen)],
         "meshes": [{"primitives": []} for _ in namen],
         "materials": [{"name": "Lack", "pbrMetallicRoughness": {"baseColorFactor": [0.5, 0.45, 0.4, 1]}}],
         "buffers": [{"byteLength": 0}], "bufferViews": [], "accessors": []}
    for i, n in enumerate(namen):
        if n in versteckt:
            j["nodes"][i]["extensions"] = {"KHR_node_visibility": {"visible": False}}
    if versteckt:
        j["extensionsUsed"] = ["KHR_node_visibility"]
    g = glb_skin.Glb(j, b"")
    for n in namen:
        glb_skin.mesh_ersetzen(g, n, teile[n])
    g.speichern(pfad)
    return pfad


def test_punkt_dreieck_abstand_und_strecken():
    T = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], float)
    P = np.array([[0.2, 0.2, 0.5], [2, 0, 0], [-1, -1, 0], [0.5, 0.5, 0]])
    d = PB.punkt_dreieck_abstand(P, T)
    assert np.allclose(d, [0.5, 1.0, np.sqrt(2), 0.0], atol=1e-9)
    assert PB.strecken_treffen(np.array([[0.2, 0.2, -1]]), np.array([[0.2, 0.2, 1]]), T)
    assert not PB.strecken_treffen(np.array([[0.8, 0.8, -1]]), np.array([[0.8, 0.8, 1]]), T)


def test_bauteile_trennt_lose_kaesten():
    a, b = kasten(0, 0, 0, 1, 1, 1), kasten(2, 0, 0, 3, 1, 1)
    T = np.concatenate([a["positionen"][a["indizes"]], b["positionen"][b["indizes"]]])
    teil = PB.bauteile(T)
    assert teil.max() == 1 and len(set(teil[:12])) == 1 and teil[0] != teil[-1]


def test_verbindungsprobe_findet_schwebende_und_getrennte_teile(tmp_path):
    teile = {
        "Sockel": [kasten(-1, 0, -1, 1, 1, 1)],
        "Aufsatz": [kasten(-0.3, 1, -0.3, 0.3, 1.5, 0.3)],              # liegt genau auf
        "Stange": [kasten(0.8, 0.5, -0.05, 1.6, 0.6, 0.05)],            # steckt im Sockel (Durchdringung)
        "Brett": [kasten(-0.9, 1.0, 0.5, 0.9, 1.05, 0.7)],              # liegt auf, Kante auf Fläche
        "Bügel": [kasten(-0.2, 1.8, -0.2, 0.2, 1.9, 0.2)],              # schwebt 0,3 m über dem Aufsatz
        "Kiste": [kasten(3, 0, 0, 3.5, 0.5, 0.5)],                       # steht daneben am Boden
        "Wrack": [kasten(-0.5, 3, -0.5, 0.5, 3.5, 0.5)],                 # ausgeblendet: zählt nicht
    }
    q = _glb(tmp_path / "a.glb", teile, versteckt=("Wrack",))
    vp = PB.verbindungsprobe(q)
    arten = {e["knoten"][0]: e for e in vp["gemeldet"]}
    assert set(arten) == {"Bügel", "Kiste"}
    assert arten["Bügel"]["art"] == "schwebt" and arten["Bügel"]["abstand_zum_rest"] == pytest.approx(0.3, abs=1e-3)
    assert arten["Kiste"]["art"] == "getrennt"
    assert vp["gruppen"] == 3 and not vp["ok"]
    vp2 = PB.verbindungsprobe(q, ignorieren=["Bü*", "Kiste"])
    assert vp2["ok"]
    vp3 = PB.verbindungsprobe(q, alle=True)                               # mit Wrack: der schwebt auch
    assert "Wrack" in {e["knoten"][0] for e in vp3["gemeldet"]}


def test_kreuzende_kanten_gelten_als_kontakt(tmp_path):
    # Balken längs z, Brett quer darüber: keine Ecke liegt auf der anderen Fläche, nur die Kanten berühren sich
    teile = {"Balken": [kasten(-0.1, 0, -2, 0.1, 0.2, 2)], "Brett": [kasten(-1, 0.2, -0.1, 1, 0.22, 0.1)]}
    vp = PB.verbindungsprobe(_glb(tmp_path / "b.glb", teile))
    assert vp["ok"], vp["gemeldet"]


def test_kameras_aussen_und_innen():
    lo, hi = np.array([-2.0, 0.0, -3.0]), np.array([2.0, 4.0, 3.0])
    gr = {"format": 1, "geschosse": [{"name": "OG", "boden_y": 2.8, "hoehe": 2.5, "waende": [], "oeffnungen": [],
                                      "raeume": [{"name": "Kammer", "polygon": [[-1, -1], [1, -1], [1, 2], [-1, 2]]},
                                                 {"name": "Schacht", "polygon": [[1, 2], [2, 2], [2, 3]],
                                                  "begehbar": False}]}]}
    k = PB.kameras_planen(lo, hi, gr)
    aussen = [c for c in k if c["art"] == "aussen"]
    assert [c["name"] for c in aussen] == ["ego_vorn", "ego_rechts", "ego_hinten", "ego_links"]
    for c in aussen:
        assert c["pos"][1] == pytest.approx(1.7)
    vorn = aussen[0]
    assert vorn["pos"][2] == pytest.approx(-6.0) and vorn["ziel"][2] == pytest.approx(-3.0)
    innen = [c for c in k if c["art"] == "innen"]
    assert len(innen) == 2 and all(c["pos"][1] == pytest.approx(4.5) for c in innen)
    assert all(-1 < c["pos"][0] < 1 and -1 < c["pos"][2] < 2 for c in innen)
    assert any(c["art"] == "uebersicht" for c in k)


def test_nur_probe_ohne_blender(tmp_path):
    q = _glb(tmp_path / "c.glb", {"Sockel": [kasten(-1, 0, -1, 1, 1, 1)]})
    b = PB.pruefbilder(q, tmp_path / "aus", name="probe", rendern=False)
    assert b["verbindung"]["ok"] and Path(b["schwebe_bild"]).is_file()
    assert json.loads((tmp_path / "aus" / "probe_pruefbilder.json").read_text())["ego_aussen"] == 4


def test_rendern_rueckseiten_und_kontaktbogen(tmp_path):
    from core.motoren import blender
    if not blender.blender_bin():
        pytest.skip("Blender nicht gefunden")
    # Kasten ohne Rückwand (+Z): von hinten sieht man die Innenseiten = Rückseiten der Flächen
    k = kasten(-1, 0, -1, 1, 1.2, 1)
    k["indizes"] = np.delete(k["indizes"], [8, 9], axis=0)                 # Fläche +Z (4. Paar) entfernen
    q = _glb(tmp_path / "d.glb", {"Kasten": [k], "Bügel": [kasten(-0.2, 1.6, -0.2, 0.2, 1.7, 0.2)]})
    b = PB.pruefbilder(q, tmp_path / "aus", name="offen", px=160, samples=2, uebersicht=True, threads=2)
    anteil = {e["name"]: e.get("magenta_anteil") for e in b["bilder"]}
    assert anteil["ego_hinten"] > 0.01 and anteil["ego_vorn"] < 0.001
    assert b["rueckseiten_auffaellig"] == ["ego_hinten"]
    assert [e["knoten"] for e in b["verbindung"]["gemeldet"]] == [["Bügel"]]
    from PIL import Image
    bogen = Image.open(b["kontaktbogen"])
    assert bogen.width > 600 and bogen.height > 600
    assert all(Path(e["datei"]).is_file() for e in b["bilder"])


def test_proben_kanten_bleiben_paare():
    # zwei Dreiecke, deren Kanten bei Einzel-Sortierung der Koordinaten vermischt würden
    T = np.array([[[0, 1, 0], [1, 0, 0], [1, 1, 1]]], float)
    _, kanten = PB._proben(T)
    echt = {frozenset(map(tuple, (T[0, i], T[0, (i + 1) % 3]))) for i in range(3)}
    assert len(kanten) == 3
    assert {frozenset(map(tuple, k)) for k in kanten} == echt


def test_schwebendes_teil_ueber_schraegen_kanten_wird_gemeldet(tmp_path):
    # Dreieck mit gegenläufigen Koordinaten: die gemischten Kanten lägen im Sockel, die echten schweben 5 cm darüber
    sockel = kasten(-1, 0, -1, 1, 1, 1)
    dach = {"positionen": np.array([[0.5, 1.05, -0.5], [-0.5, 1.05, 0.5], [0.5, 1.45, 0.5]], np.float32),
            "indizes": np.array([0, 1, 2], np.uint32), "material": "Lack"}
    for k in ("positionen", "indizes"):
        assert k in sockel
    vp = PB.verbindungsprobe(_glb(tmp_path / "s.glb", {"Sockel": [sockel], "Dach": [dach]}))
    assert {e["knoten"][0] for e in vp["gemeldet"]} == {"Dach"}
