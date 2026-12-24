"""Geskinnte GLB: Auszug, Mesh ersetzen, Gewichte begrenzen, Prüfen und Rig-Vergleich."""
import numpy as np
import pytest

from core.dienste import glb_skin as gs


def _quader(mitte, groesse=0.1):
    c = np.array(mitte, dtype=np.float32)
    h = groesse / 2
    pos = np.array([[x, y, z] for x in (-h, h) for y in (-h, h) for z in (-h, h)], dtype=np.float32) + c
    idx = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
                    [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], dtype=np.uint16)
    return pos, idx


def _testdatei(tmp_path):
    """Rig (Wurzel -> a -> b, Anbaupunkt), zwei geskinnte Meshes, ein Clip."""
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"name": "Rig", "children": [1, 4, 5], "extras": {"id": "x"}},
                   {"name": "a", "translation": [0, 1, 0], "children": [2]},
                   {"name": "b", "translation": [0, 0.5, 0], "rotation": [0, 0, 0.3826834, 0.9238795], "children": [3]},
                   {"name": "Punkt", "translation": [0, 0.1, 0]},
                   {"name": "Teil_A", "mesh": 0, "skin": 0},
                   {"name": "Teil_B", "mesh": 1, "skin": 0, "extras": {"looks": "eins"}}],
         "materials": [{"name": "rot"}, {"name": "blau"}, {"name": "ungenutzt"}],
         "meshes": [], "skins": [], "animations": []}
    g = gs.Glb(j, b"")
    for k, (mitte, mat) in enumerate((([0, 1, 0], 0), ([0, 1.5, 0], 1))):
        pos, idx = _quader(mitte)
        jt = np.zeros((8, 4), dtype=np.uint8)
        jt[:, 0] = k
        wt = np.zeros((8, 4), dtype=np.float32)
        wt[:, 0] = 1
        prim = {"attributes": {"POSITION": g.accessor_neu(pos, minmax=True), "JOINTS_0": g.accessor_neu(jt),
                               "WEIGHTS_0": g.accessor_neu(wt)},
                "indices": g.accessor_neu(idx.reshape(-1)), "material": mat}
        j["meshes"].append({"name": f"M{k}", "primitives": [prim]})
    ibm = np.tile(np.eye(4, dtype=np.float32).reshape(1, 16), (2, 1))
    ibm[0, 13] = -1.0
    ibm[1, 13] = -1.5
    j["skins"].append({"joints": [1, 2], "inverseBindMatrices": g.accessor_neu(ibm)})
    zeiten = g.accessor_neu(np.array([0.0, 0.5, 1.0], dtype=np.float32), minmax=True)
    werte = g.accessor_neu(np.array([[0, 0, 0, 1], [0, 0, 0.38, 0.92], [0, 0, 0, 1]], dtype=np.float32))
    j["animations"].append({"name": "Gehen", "samplers": [{"input": zeiten, "output": werte}],
                            "channels": [{"sampler": 0, "target": {"node": 2, "path": "rotation"}}]})
    p = tmp_path / "rig.glb"
    g.speichern(p)
    return p


def test_speichern_und_pruefen(tmp_path):
    p = _testdatei(tmp_path)
    r = gs.pruefen(p)
    assert r["ok"], r["fehler"]
    assert r["gelenke"] == 2 and r["dreiecke"] == 24 and r["surfaces"] == 2
    assert r["clips"] == {"Gehen": 1.0}
    assert "Rig/a/b/Punkt" in r["knoten"]


def test_auszug_behaelt_rig_und_entfernt_rest(tmp_path):
    p = _testdatei(tmp_path)
    g = gs.Glb.lesen(p)
    a = gs.auszug(g, ["Rig/Teil_B"])
    ziel = tmp_path / "auszug.glb"
    a.speichern(ziel)
    r = gs.pruefen(ziel)
    assert [m["pfad"] for m in r["meshes"]] == ["Rig/Teil_B"]
    assert r["meshes"][0]["extras"] == {"looks": "eins"}
    assert [m["name"] for m in gs.Glb.lesen(ziel).j["materials"]] == ["blau"]
    assert gs.rig_vergleich(p, ziel) == []
    assert ziel.stat().st_size < p.stat().st_size


def test_mesh_ersetzen_mit_gelenknamen_und_begrenzung(tmp_path):
    p = _testdatei(tmp_path)
    g = gs.Glb.lesen(p)
    pos, idx = _quader([0, 1.2, 0], 0.2)
    # Gruppen in anderer Reihenfolge und mit fremder Gruppe; fünf Einflüsse je Vertex
    namen = ["b", "a", "fremd", "b", "a"]
    gj = np.tile(np.array([0, 1, 2, 3, 4]), (8, 1))
    gw = np.tile(np.array([0.4, 0.3, 0.2, 0.05, 0.05]), (8, 1))
    gs.mesh_ersetzen(g, "Teil_A", [{"material": "rot", "positionen": pos, "indizes": idx.astype(np.int64),
                                    "farben": np.ones((8, 3)), "gelenke": gj, "gewichte": gw}], gelenk_namen=namen)
    ziel = tmp_path / "neu.glb"
    g.speichern(ziel)
    r = gs.pruefen(ziel)
    assert r["ok"], r["fehler"]
    assert r["meshes"][0]["max_einfluesse"] <= 4
    assert gs.rig_vergleich(p, ziel) == []
    daten = gs.mesh_daten(gs.Glb.lesen(ziel), "Teil_A")[0]
    assert np.allclose(daten["positionen"], pos)
    assert np.allclose(daten["gewichte"].sum(axis=1), 1.0)
    # stärkste Einflüsse: Gelenk b (Index 1 im Skin), dann a (Index 0)
    assert daten["gelenke"][0, 0] == 1 and daten["gelenke"][0, 1] == 0
    assert "farben" in daten


def test_mesh_ersetzen_ohne_gewichte_fehlt():
    j = {"nodes": [{"name": "a"}, {"name": "T", "mesh": 0, "skin": 0}], "skins": [{"joints": [0]}],
         "meshes": [{"primitives": []}], "materials": [{"name": "m"}]}
    g = gs.Glb(j, b"")
    pos, idx = _quader([0, 0, 0])
    with pytest.raises(ValueError):
        gs.mesh_ersetzen(g, "T", [{"material": "m", "positionen": pos, "indizes": idx}])


def test_gewichte_normal():
    jt, wt = gs.gewichte_normal(np.array([[1, 2, 3, 4, 5, 6], [0, 0, 0, 0, 0, 0]]),
                                np.array([[0.1, 0.5, 0.0, 0.2, 0.15, 0.05], [0, 0, 0, 0, 0, 0]]))
    assert jt.shape == (2, 4)
    assert list(jt[0][:2]) == [2, 4]
    assert np.allclose(wt.sum(axis=1), 1.0)
    assert list(jt[1]) == [0, 0, 0, 0] and wt[1, 0] == 1.0


def test_rig_vergleich_findet_aenderung(tmp_path):
    p = _testdatei(tmp_path)
    g = gs.Glb.lesen(p)
    g.j["nodes"][2]["translation"] = [0, 0.6, 0]
    g.j["animations"][0]["name"] = "Laufen"
    ziel = tmp_path / "geaendert.glb"
    g.speichern(ziel)
    diff = gs.rig_vergleich(p, ziel)
    assert any("translation" in d for d in diff)
    assert any("Clips" in d for d in diff)


def test_gelenke_anhaengen_und_kanal_setzen(tmp_path):
    p = _testdatei(tmp_path)
    g = gs.Glb.lesen(p)
    neu = gs.gelenke_anhaengen(g, [
        {"name": "z1", "eltern": "b", "translation": [0, 0.2, 0], "extras": {"zusatz": True}},
        {"name": "z2", "eltern": "z1", "translation": [0, 0.2, 0]}])
    assert len(neu) == 2
    zeiten = [0.0, 0.5, 1.0]
    gs.kanal_setzen(g, "Gehen", "z1", "rotation", zeiten, [[0, 0, 0, 1], [0.2, 0, 0, 0.98], [0, 0, 0, 1]])
    gs.kanal_setzen(g, "Gehen", "z1", "rotation", zeiten, [[0, 0, 0, 1], [0.1, 0, 0, 0.995], [0, 0, 0, 1]])
    ziel = tmp_path / "zusatz.glb"
    g.speichern(ziel)
    r = gs.pruefen(ziel)
    assert r["ok"], r["fehler"]
    assert r["gelenke"] == 4
    assert r["skins"][0]["gelenke"][:2] == ["Rig/a", "Rig/a/b"]
    assert r["skins"][0]["gelenke"][2:] == ["Rig/a/b/z1", "Rig/a/b/z1/z2"]
    # alte Bindematrizen unverändert, neue = Inverse der Ruhepose
    h = gs.Glb.lesen(ziel)
    ibm = h.wert(h.j["skins"][0]["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    alt = gs.Glb.lesen(p)
    assert np.allclose(ibm[:2].transpose(0, 2, 1).reshape(2, 16), alt.wert(alt.j["skins"][0]["inverseBindMatrices"]))
    welt = gs.welt_matrizen(h)
    for k, ji in enumerate(h.j["skins"][0]["joints"][2:], start=2):
        assert np.allclose(ibm[k] @ welt[ji], np.eye(4), atol=1e-5)
    # Kanal ersetzt statt verdoppelt
    an = h.j["animations"][0]
    assert sum(1 for c in an["channels"] if c["target"]["node"] == neu[0]) == 1
    # Vergleich: streng verschieden, mit erlaubten Zusätzen gleich
    assert gs.rig_vergleich(p, ziel) != []
    assert gs.rig_vergleich(p, ziel, zusaetze_erlaubt=True) == []
    # Änderung an einem alten Gelenk fällt auch mit erlaubten Zusätzen auf
    gs.kanal_setzen(h, "Gehen", "a", "rotation", zeiten, [[0, 0, 0, 1]] * 3)
    h.speichern(tmp_path / "zusatz2.glb")
    assert any("Kanäle" in d for d in gs.rig_vergleich(p, tmp_path / "zusatz2.glb", zusaetze_erlaubt=True))


def test_gelenke_anhaengen_name_doppelt(tmp_path):
    g = gs.Glb.lesen(_testdatei(tmp_path))
    with pytest.raises(ValueError):
        gs.gelenke_anhaengen(g, [{"name": "a", "eltern": "Rig"}])
    with pytest.raises(ValueError):
        gs.kanal_setzen(g, "Gehen", "a", "rotation", [0.0, 0.0], [[0, 0, 0, 1]] * 2)


def test_bilder_bleiben_beim_neu_packen(tmp_path):
    """Eingebettete Bilder (images[].bufferView) überleben Speichern/Lesen und mesh_ersetzen; neue Bilder lassen sich
    einbetten."""
    g = gs.Glb.lesen(_testdatei(tmp_path))
    png = b"\x89PNG\r\n\x1a\n" + bytes(range(37))
    i = g.bild_neu(png, name="probe")
    g.j["textures"] = [{"source": i}]
    p = g.speichern(tmp_path / "mit_bild.glb")
    h = gs.Glb.lesen(p)
    assert h.bild_daten(0) == png and h.j["images"][0]["mimeType"] == "image/png"
    # erneut packen (z. B. nach mesh_ersetzen): Bild bleibt, bufferView zeigt auf die richtigen Bytes
    pos, idx = _quader([0, 2, 0])
    gs.mesh_ersetzen(h, "Teil_A", [{"material": "rot", "positionen": pos, "indizes": idx,
                                    "gelenke": np.zeros((8, 1), np.uint8), "gewichte": np.ones((8, 1), np.float32)}],
                     gelenk_namen=["a"])
    q = gs.Glb.lesen(h.speichern(tmp_path / "wieder.glb"))
    assert q.bild_daten(0) == png
    assert gs.pruefen(q)["ok"]
