"""Getrennt schaltbare Geometrie (KHR_node_visibility): ausgeblendete Knoten zählen nicht zur sichtbaren Geometrie."""
from core.dienste import glb, glb_geometrie
from tests.demo_glb import _Bau


def _datei(tmp_path, sichtbar_flag):
    b = _Bau()
    meshes = [b.kasten((-1, 0, -1), (1, 2, 1)), b.kasten((0, 0, 0), (5, 0.5, 1))]
    zweit = {"name": "Teil_kaputt", "mesh": 1, "children": [2]}
    if sichtbar_flag is not None:
        zweit["extensions"] = {"KHR_node_visibility": {"visible": sichtbar_flag}}
    nodes = [{"name": "Teil", "mesh": 0}, zweit, {"name": "Kind", "mesh": 1, "translation": [0, 3, 0]}]
    j = {"scene": 0, "scenes": [{"nodes": [0, 1]}], "nodes": nodes, "meshes": meshes,
         "extensionsUsed": ["KHR_node_visibility"]}
    p = tmp_path / f"m_{sichtbar_flag}.glb"
    b.schreiben(p, j)
    return p


def test_ausgeblendet_erkennt_nur_false():
    assert glb.ausgeblendet({"extensions": {"KHR_node_visibility": {"visible": False}}})
    assert not glb.ausgeblendet({"extensions": {"KHR_node_visibility": {"visible": True}}})
    assert not glb.ausgeblendet({"extensions": {"KHR_node_visibility": {}}})
    assert not glb.ausgeblendet({})


def test_info_ohne_ausgeblendete_knoten_und_kinder(tmp_path):
    alle = glb.info(_datei(tmp_path, None))
    sichtbar = glb.info(_datei(tmp_path, True))
    versteckt = glb.info(_datei(tmp_path, False))
    assert alle["dreiecke"] == sichtbar["dreiecke"] == 36
    assert versteckt["dreiecke"] == 12            # nur „Teil“; ausgeblendeter Knoten samt Kind fehlt
    assert versteckt["masse"][0] < alle["masse"][0]


def test_geometrie_ohne_ausgeblendete_knoten(tmp_path):
    tris, _ = glb_geometrie.dreiecke_mit_farben(_datei(tmp_path, False))
    assert len(tris) == 12
