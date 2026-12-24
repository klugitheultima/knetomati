"""Bahn-Bausteine (werkzeuge/blender/bausteine_bahn.py): radsatz, drehgestell, mittelpufferkupplung, untergestell,
und die Bahn-Prüfungen (core/dienste/bahn.py). Rechenteil ohne Blender, GLB mit Blender headless."""
import json
import math
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

from core.motoren import blender  # noqa: E402
from core.dienste import bahn  # noqa: E402
import bausteine as bs  # noqa: E402
import bausteine_bahn as bb  # noqa: E402

mit_blender = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")


def punkte(netz):
    return np.array([bs.aus(v, "+Y", runden=7) for v in netz.verts])


def test_registriert_und_fehler():
    for art in ("radsatz", "drehgestell", "mittelpufferkupplung", "untergestell"):
        assert art in bs.STANDARD and art in bs.BAUER and art in bs.URSPRUNG
    with pytest.raises(ValueError, match="unbekannte"):
        bs.bauen("radsatz", {"farbe": 1})
    with pytest.raises(ValueError, match="segmente"):
        bs.bauen("radsatz", {"segmente": 10})
    with pytest.raises(ValueError, match="achsabstand"):
        bs.bauen("drehgestell", {"achsabstand": 0.8})
    with pytest.raises(ValueError, match="rahmen_ueberstand"):
        bs.bauen("drehgestell", {"rahmen_ueberstand": 0.3})
    with pytest.raises(ValueError, match="richtung"):
        bs.bauen("mittelpufferkupplung", {"richtung": "oben"})
    with pytest.raises(ValueError, match="kupplung_z"):
        bs.bauen("untergestell", {"kupplung_z": 8.0})


@pytest.mark.parametrize("radius,seg", [(0.42, 12), (0.5, 16), (0.46, 8)])
def test_radsatz_steht_auf_der_schiene(radius, seg):
    netz, _, anker, _, info, _, _ = bs.bauen("radsatz", {"radius": radius, "segmente": seg})
    P = punkte(netz)
    # Ursprung = Achsmitte, symmetrisch quer, Drehachse X: Hülle in y und z gleich
    assert P[:, 0].min() == pytest.approx(-P[:, 0].max(), abs=1e-6)
    assert P[:, 1].max() == pytest.approx(-P[:, 1].min(), abs=1e-6)
    # Spurkranz reicht kranz_hoehe unter die SOK (y = −radius)
    assert P[:, 1].min() == pytest.approx(-(radius + 0.03), abs=1e-6)
    # Auf der Aufstandslinie (x = ±0,835) liegt der tiefste Punkt der Lauffläche genau auf dem Laufkreis
    lauf = P[(np.abs(np.abs(P[:, 0]) - 0.835) < 0.1) & (np.abs(P[:, 0]) > info["spurkranz_aussen_x_m"] + 0.005)]
    assert lauf[:, 1].min() == pytest.approx(-radius, abs=1e-6)
    assert bs.aus(anker["aufstand_r"]) == pytest.approx([0.835, -radius, 0.0], abs=1e-4)
    # Spurkranz innen neben dem Schienenkopf (Schiene 1,6 m Spur innen: Kranz außen < 0,8 m)
    assert info["spurkranz_aussen_x_m"] < 0.8
    assert {"Steel", "SteelDark"} == set(netz.materialien)


def test_radsatz_fernstufe_billiger():
    voll = bs.bauen("radsatz", {})[0].dreiecke()
    einfach = bs.bauen("radsatz", {"detail": "einfach", "segmente": 8, "markierung": False})[0].dreiecke()
    assert einfach < 0.5 * voll


@pytest.mark.parametrize("achsen,abstand,radius", [(2, 1.8, 0.42), (2, 1.9, 0.46), (3, 1.6, 0.5)])
def test_drehgestell_achsen_und_luft(achsen, abstand, radius):
    netz, _, anker, _, info, _, _ = bs.bauen("drehgestell", {"achsen": achsen, "achsabstand": abstand,
                                                             "radius": radius})
    zs = info["achs_z_m"]
    assert len(zs) == achsen and zs == sorted(zs)
    assert zs[-1] - zs[0] == pytest.approx((achsen - 1) * abstand)
    assert sum(zs) == pytest.approx(0.0, abs=1e-9)
    for k in range(achsen):
        assert bs.aus(anker[f"achse_{k + 1}"])[1] == pytest.approx(radius)
    # Rahmen schneidet die Radhülle nicht: kein Rahmenpunkt innerhalb des Rads (Zylinder um jede Achse)
    rs = bb.STANDARD["radsatz"]
    _, rm = bb.rad_profil(dict(rs, radius=radius))
    P = punkte(netz)
    for z in zs:
        quer = (np.abs(P[:, 0]) >= rm["xi"] - 1e-6) & (np.abs(P[:, 0]) <= rm["xo"] + rs["achse_ueberstand"] + 1e-6)
        d = np.hypot(P[:, 1] - radius, P[:, 2] - z)
        assert not np.any(quer & (d < radius + 0.03 + 0.019)), "Rahmen zu nah am Rad"
    # Oberkante: alles unter der Drehpfanne, über SOK
    assert P[:, 1].max() <= info["oberkante_m"] + 0.04
    assert P[:, 1].min() > 0.1


def test_drehgestell_ungerade_wiege_ueber_rad():
    netz, _, _, _, info, _, _ = bs.bauen("drehgestell", {"achsen": 3, "achsabstand": 1.6, "radius": 0.5})
    assert info["oberkante_m"] >= 0.5 + 0.53 + 0.02 + 0.12 - 1e-9


def test_kupplung_hinter_der_ebene_und_spiegelbar():
    v = punkte(bs.bauen("mittelpufferkupplung", {"richtung": "vorn"})[0])
    h = punkte(bs.bauen("mittelpufferkupplung", {"richtung": "hinten"})[0])
    # vorn: Kopf zeigt nach −Z, alles bei z ≥ 0 (hinter dem Kupplungspunkt); hinten umgekehrt
    assert v[:, 2].min() == pytest.approx(0.0, abs=1e-9) and v[:, 2].max() > 0.5
    assert h[:, 2].max() == pytest.approx(0.0, abs=1e-9) and h[:, 2].min() < -0.5
    # Klaue rechts reicht bis an die Ebene, links Aussparung
    vor = v[np.abs(v[:, 2]) < 1e-9]
    assert vor[:, 0].min() >= -1e-9


def test_untergestell_kupplung_und_drehgestell_luft():
    netz, _, anker, _, info, _, _ = bs.bauen("untergestell", {"kasten_laenge": 16, "kupplung_z": 8.5,
                                                              "drehgestell_oberkante": 0.86})
    P = punkte(netz)
    assert P[:, 2].min() == pytest.approx(-8.5, abs=1e-6) and P[:, 2].max() == pytest.approx(8.5, abs=1e-6)
    assert bs.aus(anker["kupplung_vorn"]) == pytest.approx([0, 1.05, -8.5])
    assert bs.aus(anker["kupplung_hinten"]) == pytest.approx([0, 1.05, 8.5])
    # Über den Drehzapfen (±1,6 m längs, ±1,25 m quer) bleibt der Kasten über der Drehgestell-Oberkante + Luft
    for zc in (-5.25, 5.25):
        m = (np.abs(P[:, 2] - zc) < 1.5) & (np.abs(P[:, 0]) < 1.25)
        assert P[m][:, 1].min() >= 0.86 + 0.02 - 1e-9
    assert info["drehgestell_luft_m"] == pytest.approx(0.02)


def test_bogen_rechnung():
    b = bahn.bogen(60.0, 10.5, 16.0, 17.0, 3.4)
    assert b["drehwinkel_grad"] == pytest.approx(math.degrees(math.asin(5.25 / 60)), abs=1e-3)
    assert b["mitte_innen_m"] == pytest.approx(60 - math.sqrt(3600 - 5.25 ** 2), abs=1e-4)
    assert b["ende_aussen_m"] > 0
    gleich = bahn.kupplung_bogen(60.0, *[{"drehzapfen_abstand": 10.5, "kupplung_abstand": 17, "kasten_laenge": 16,
                                          "breite": 3.4}] * 2)
    assert gleich["versatz_m"] == pytest.approx(0.0, abs=1e-9)
    assert gleich["kasten_abstand_gerade_m"] == pytest.approx(1.0)
    assert 0 < gleich["kasten_abstand_innen_m"] < 1.0 < gleich["kasten_abstand_aussen_m"]
    gemischt = bahn.kupplung_bogen(60.0, {"drehzapfen_abstand": 8, "kupplung_abstand": 15, "kasten_laenge": 14,
                                          "breite": 3.6},
                                   {"drehzapfen_abstand": 10.5, "kupplung_abstand": 17, "kasten_laenge": 16,
                                    "breite": 3.4})
    assert 0 < gemischt["versatz_m"] < 0.1


def _glb_json(p):
    d = Path(p).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n])


@mit_blender
def test_glb_radsatz_aufstand_und_pfade(tmp_path):
    """Radsatz als GLB: in einen Knoten auf Achshöhe gesetzt steht er auf y = 0 (bahn.aufstand), Pfade prüfbar."""
    glb = tmp_path / "rs.glb"
    erg = blender.baustein("radsatz", {"radius": 0.42, "name": "Achse"}, glb, oben="+Y")
    assert erg["dreiecke"] > 0
    j = _glb_json(glb)
    assert [n["name"] for n in j["nodes"]] == ["Achse"]
    # Knoten auf Achshöhe heben (Datei bleibt sonst gleich) und Aufstand messen
    d = bytearray(glb.read_bytes())
    n = struct.unpack("<I", d[12:16])[0]
    j["nodes"][0]["translation"] = [0, 0.42, 0]
    text = json.dumps(j).encode()
    while len(text) % 4:
        text += b" "
    rest = bytes(d[20 + n:])
    neu = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(text) + len(rest)) + struct.pack("<II", len(text),
                                                                                          0x4E4F534A) + text + rest
    g2 = tmp_path / "rs2.glb"
    g2.write_bytes(neu)
    a = bahn.aufstand(g2, "Achse", 0.835)
    assert a["links"] == pytest.approx(0.0, abs=1e-4) and a["rechts"] == pytest.approx(0.0, abs=1e-4)
    assert bahn.pfade_pruefen(g2, ["Achse"])["ok"]
    assert bahn.pfade_pruefen(g2, ["Bogie/Achse"])["fehlt"] == ["Bogie/Achse"]
