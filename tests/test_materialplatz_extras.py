"""Prüfpunkt „Materialplätze“: Plätze, die das Modell selbst über ``materials[].extras.knetomati.platz`` ausweist,
gelten als zugeordnet (auch ohne ``manifest.materialzuordnung``); Hinweis bei Material ohne Farbtextur."""
from __future__ import annotations

import json
import struct
from pathlib import Path

from core.dienste import versionen


def _glb(pfad: Path, materialien: list[dict]) -> Path:
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "materials": materialien}
    jb = json.dumps(j).encode()
    jb += b" " * (-len(jb) % 4)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(jb)) + struct.pack("<I4s", len(jb), b"JSON") + jb)
    return pfad


def _mat(name, platz=None, textur=True):
    m = {"name": name, "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}} if textur else {}}
    if platz:
        m["extras"] = {"knetomati": {"platz": platz}}
    return m


def test_glb_plaetze_liest_extras(tmp_path):
    g = _glb(tmp_path / "v1" / "modell.glb", [_mat("asset_Wood", "Wood"), _mat("asset_Steel", "Steel", False),
                                             _mat("Sonstiges")])
    p = versionen.glb_plaetze(g)
    assert set(p) == {"wood", "steel"}
    assert p["wood"]["textur"] is True and p["steel"]["textur"] is False
    assert p["wood"]["materialien"] == ["asset_Wood"]
    assert versionen.glb_plaetze(tmp_path / "fehlt.glb") == {}


def test_auftrag_plaetze_ueber_extras_erfuellt(tmp_path):
    vd = tmp_path / "v1"
    _glb(vd / "modell.glb", [_mat("a_Wood", "Wood"), _mat("a_Rust", "Rust")])
    p = versionen._punkt_materialplaetze({"materialplaetze": ["Wood", "Rust"]}, {}, vd)
    assert p["ok"] is True and "extras.knetomati.platz" in p["text"]
    p = versionen._punkt_materialplaetze({"materialplaetze": ["Wood", "Concrete"]}, {}, vd)
    assert p["ok"] is False and "Concrete" in p["text"]


def test_extras_ergaenzen_materialzuordnung_und_textur_hinweis(tmp_path):
    vd = tmp_path / "v1"
    _glb(vd / "modell.glb", [_mat("a_Plaster", "Plaster", textur=False)])
    man = {"materialzuordnung": {"plaetze": ["Wood"], "nicht_gefunden": ["Plaster"]}}
    p = versionen._punkt_materialplaetze({"materialplaetze": ["Wood", "Plaster"]}, man, vd)
    assert p["ok"] is True and "ohne Farbtextur: Plaster" in p["text"]


def test_ohne_auftrag_zeigt_ausgewiesene_plaetze(tmp_path):
    vd = tmp_path / "v1"
    _glb(vd / "modell.glb", [_mat("a_Steel", "Steel")])
    p = versionen._punkt_materialplaetze(None, {}, vd)
    assert p["ok"] is True
    _glb(vd / "modell.glb", [_mat("ohne")])
    assert versionen._punkt_materialplaetze(None, {}, vd) is None
