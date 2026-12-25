"""Schadenszustände: lose Bauteile (zerbrechen mit ``lose_teile``/``kleinteile_weg``, Modus ``teile``) und das Anlegen
schwebender Bauteile nach dem Reduzieren (``absacken``). Synthetische Modelle, keine Projektdaten."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from core.motoren import blender
from tests import demo_glb

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))
import _schaden_rechnen as sr  # noqa: E402

BLENDER = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")


def test_neue_felder_normalisieren():
    op = sr.operation_normalisieren({"art": "zerbrechen", "modus": "teile"})
    assert op["lose_teile"] == "behalten" and op["kleinteile_weg"] == 0.0
    op = sr.operation_normalisieren({"art": "zerbrechen", "lose_teile": "abtrennen", "kleinteile_weg": 0.03})
    assert op["lose_teile"] == "abtrennen"
    with pytest.raises(ValueError):
        sr.operation_normalisieren({"art": "zerbrechen", "lose_teil": "abtrennen"})


def _gestell(pfad: Path, grob: bool = False) -> Path:
    """Gestell aus getrennten Quadern: zwei Klötze, ein Brett darüber, drei Nagelköpfe (flache Plättchen) auf dem Brett.
    ``grob``: ohne Nagelköpfe (gröbere Stufe)."""
    bau = demo_glb._Bau()
    teile = [((-0.5, 0.0, -0.2), (-0.3, 0.1, 0.2)), ((0.3, 0.0, -0.2), (0.5, 0.1, 0.2)),
             ((-0.6, 0.1, -0.25), (0.6, 0.14, 0.25))]
    if not grob:
        teile += [((x - 0.008, 0.14, -0.008), (x + 0.008, 0.1415, 0.008)) for x in (-0.4, 0.0, 0.4)]
    prims = [bau.kasten(lo, hi)["primitives"][0] for lo, hi in teile]
    bau.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "Body", "mesh": 0}],
                         "meshes": [{"primitives": prims}]})
    return pfad


def _stapel(pfad: Path) -> Path:
    """Drei aufeinanderliegende, getrennte Balken (berühren sich) – Modus „teile“."""
    bau = demo_glb._Bau()
    teile = [((-0.6, 0.0, -1.0), (-0.1, 0.3, 1.0)), ((0.1, 0.0, -1.0), (0.6, 0.3, 1.0)),
             ((-0.35, 0.3, -1.0), (0.35, 0.6, 1.0))]
    prims = [bau.kasten(lo, hi)["primitives"][0] for lo, hi in teile]
    bau.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "Stapel", "mesh": 0}],
                         "meshes": [{"primitives": prims}]})
    return pfad


def _laufen(spec: dict, tmp_path: Path) -> dict:
    p = tmp_path / "spec.json"
    p.write_text(json.dumps(spec), encoding="utf-8")
    return blender.ausfuehren("schaden.py", p, timeout=900)


def _schwebt(glb: Path, knoten: str, tmp: Path) -> list:
    import pruefbilder as pb
    from core.dienste import schaden
    k = schaden.zustand_glb(glb, knoten, tmp / f"{glb.stem}_{knoten.replace('/', '_')}.glb")
    return [x for x in pb.verbindungsprobe(str(k), toleranz=0.01, boden_y=0.0)["gemeldet"] if x["art"] == "schwebt"]


@BLENDER
def test_blender_lose_teile_fallen_und_kleinteile_entfallen(tmp_path):
    from core.dienste import schaden
    ein = tmp_path / "ein"
    ein.mkdir()
    a = _gestell(ein / "modell.glb")
    b = _gestell(ein / "modell_lod1.glb", grob=True)
    # waagrechter Schnitt durch beide Klötze: das untere Stück besteht aus zwei getrennten Klotzhälften ohne Kontakt –
    # mit „abtrennen“ werden daraus zwei eigene Stücke
    spec = {"eingabe": {"lod0": str(a), "lod1": str(b)}, "ausgabe": str(tmp_path / "aus"), "basis": "Body",
            "zustaende": [{"name": "zerbrochen", "seed": 3, "operationen": [
                {"art": "zerbrechen", "modus": "ebenen", "ebenen": [{"punkt": [0.0, 0.05, 0.0], "normale": [0, 1, 0]}],
                 "lose_teile": "abtrennen", "kleinteile_weg": 0.03, "drehen": 0}]}]}
    erg = _laufen(spec, tmp_path)
    assert erg["pruefung"]["ok"] is not False, erg["pruefung"]
    aus = tmp_path / "aus"
    st = schaden.lesen(aus / "modell.glb")
    z = next(x for x in st["zustaende"] if x["name"] == "zerbrochen")
    # oberes Stück + zwei untere Klotzhälften, in beiden Stufen dieselben Knoten
    assert len(z["bruchstuecke"]) == 3
    st1 = schaden.lesen(aus / "modell_lod1.glb")
    z1 = next(x for x in st1["zustaende"] if x["name"] == "zerbrochen")
    assert [f["knoten"] for f in z1["bruchstuecke"]] == [f["knoten"] for f in z["bruchstuecke"]]
    for g in (aus / "modell.glb", aus / "modell_lod1.glb"):
        assert _schwebt(g, "Body_zerbrochen", tmp_path) == []
    # Nagelköpfe sind im Bruchzustand weg: kein Bauteil ist flacher als 2 mm
    import pruefbilder as pb
    k = schaden.zustand_glb(aus / "modell.glb", "Body_zerbrochen", tmp_path / "zb.glb")
    netz = pb.sichtbares_netz(str(k))
    teil = pb.bauteile(netz["tris"])
    for t in set(teil.tolist()):
        P = netz["tris"][teil == t].reshape(-1, 3)
        assert np.ptp(P, axis=0).min() > 0.002


@BLENDER
def test_blender_modus_teile(tmp_path):
    from core.dienste import schaden
    a = _stapel(tmp_path / "modell.glb")
    spec = {"eingabe": str(a), "ausgabe": str(tmp_path / "aus"), "basis": "Stapel",
            "zustaende": [{"name": "zerbrochen", "seed": 1, "operationen": [
                {"art": "zerbrechen", "modus": "teile", "drehen": 0}]}]}
    erg = _laufen(spec, tmp_path)
    assert erg["pruefung"]["ok"] is not False, erg["pruefung"]
    st = schaden.lesen(tmp_path / "aus" / "modell.glb")
    z = next(x for x in st["zustaende"] if x["name"] == "zerbrochen")
    assert len(z["bruchstuecke"]) == 3                 # jede Netzinsel ein Stück, ohne Schnitte
    assert _schwebt(tmp_path / "aus" / "modell.glb", "Stapel_zerbrochen", tmp_path) == []
    # der obere Balken liegt jetzt auf dem Boden
    beilage = schaden.messen({"lod0": tmp_path / "aus" / "modell.glb"})
    zz = next(x for x in beilage["zustaende"] if x["name"] == "zerbrochen")
    assert zz["huelle"]["max"][1] == pytest.approx(0.3, abs=0.01)


@BLENDER
def test_blender_reduzieren_laesst_nichts_schweben(tmp_path):
    """Knappes Budget auf einem Bruchzustand: Bauteile, deren Auflage das Reduzieren abträgt, werden wieder angelegt."""
    ein = tmp_path / "ein"
    ein.mkdir()
    a = _gestell(ein / "modell.glb")
    spec = {"eingabe": str(a), "ausgabe": str(tmp_path / "aus"), "basis": "Body", "budget": {"lod0": 80},
            "zustaende": [{"name": "zerbrochen", "seed": 5, "operationen": [
                {"art": "zerbrechen", "modus": "voronoi", "stuecke": 3, "lose_teile": "abtrennen",
                 "kleinteile_weg": 0.03}]}]}
    erg = _laufen(spec, tmp_path)
    assert erg["pruefung"]["ok"] is not False, erg["pruefung"]
    assert _schwebt(tmp_path / "aus" / "modell.glb", "Body_zerbrochen", tmp_path) == []
