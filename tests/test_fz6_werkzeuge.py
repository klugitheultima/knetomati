"""FZ6: sparsames Rad (rundere Silhouette bei weniger Dreiecken), Gehäusematerial der Leuchte, Bereichsgewichte
fürs Reduzieren (reine Funktion, Spec-Prüfung, Weitergabe ans Budget) und die Teilart „datei“."""
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

from core.dienste import baugruppen, glb  # noqa: E402
from core.motoren import blender  # noqa: E402
import bausteine as bs  # noqa: E402
import reduzieren as red  # noqa: E402


def test_rad_sparsam_runder_bei_weniger_dreiecken():
    basis = {"durchmesser": 1.2, "breite": 0.46, "felge_d": 0.7, "speichen": 6, "profil": "stollen"}
    alt, *_, info_alt, _, _ = bs.bauen("rad", dict(basis, segmente=12))
    neu, *_, info_neu, _, _ = bs.bauen("rad", dict(basis, segmente=24, detail="sparsam", stollen_hoehe=0.03,
                                                   stollen_zahl=8))
    assert neu.dreiecke() <= alt.dreiecke()
    assert info_neu["abweichung_kreis_m"] < info_alt["abweichung_kreis_m"] / 2
    assert info_neu["detail"] == "sparsam" and info_alt["detail"] == "voll"
    mn, mx = neu.bbox()                        # Stollen enden beim Außenradius
    assert 1.17 < mx[2] - mn[2] <= 1.2 + 1e-6 and mx[0] - mn[0] == pytest.approx(0.46, abs=1e-6)
    with pytest.raises(ValueError):
        bs.bauen("rad", dict(basis, detail="fein"))


def test_leuchte_gehaeuse_material():
    netz = bs.bauen("leuchte", {"name": "Scheinwerfer_L"})[0]
    assert "Plastic" in netz.materialien                       # Standard bleibt
    netz = bs.bauen("leuchte", {"name": "Scheinwerfer_L", "material_gehaeuse": "SteelDark"})[0]
    assert "SteelDark" in netz.materialien and "Plastic" not in netz.materialien


def test_bereichs_gewichte_kleinstes_gewicht_gilt():
    p = np.array([[0, 0, 0], [0.5, 0.5, 0.5], [2, 2, 2]], float)
    w = red.bereichs_gewichte(p, [{"min": [-1, -1, -1], "max": [1, 1, 1], "gewicht": 0.5},
                                  {"min": [0.4, 0.4, 0.4], "max": [0.6, 0.6, 0.6], "gewicht": 0.0}])
    assert w.tolist() == [0.5, 0.0, 1.0]
    assert red.bereichs_gewichte(p, []).tolist() == [1.0, 1.0, 1.0]
    with pytest.raises(ValueError):
        red.bereichs_gewichte(p, [{"min": [0, 0, 0], "max": [1, 1, 1], "gewicht": 2}])


def test_export_reduktion_gewichte_pruefen():
    ex = baugruppen.export_normal({"reduktion_gewichte": [{"min": [0, 0, 0], "max": [1, 2, 3], "gewicht": 0.3}]})
    assert ex["reduktion_gewichte"] == [{"min": [0.0, 0.0, 0.0], "max": [1.0, 2.0, 3.0], "gewicht": 0.3}]
    for falsch in ({"min": [0, 0, 0], "max": [1, 1, 1], "gewicht": 1.5},
                   {"min": [2, 0, 0], "max": [1, 1, 1]}, {"min": [0, 0], "max": [1, 1, 1]}, "quader"):
        with pytest.raises(ValueError):
            baugruppen.export_normal({"reduktion_gewichte": [falsch]})
    with pytest.raises(ValueError):
        baugruppen.export_normal({"reduktion_gewichte": {"min": [0, 0, 0]}})


def test_budget_gibt_gewichte_weiter(tmp_path, monkeypatch):
    infos = {"rest": 1000, "rad": 300}
    monkeypatch.setattr(glb, "info", lambda pfad: {"dreiecke": infos[Path(pfad).stem.replace("budget_", "")]})
    aufrufe = []

    def reduzieren(ein, aus, ziel, oben="+Y", grenzschutz=True, gewichte=None):
        aufrufe.append(gewichte)
        infos[Path(aus).stem.replace("budget_", "")] = int(ziel)

    monkeypatch.setattr(blender, "reduzieren", reduzieren)
    teile = [{"name": "rest", "art": "ki"}, {"name": "rad", "art": "prozedural"}]
    g = [{"min": [0, 0, 0], "max": [1, 1, 1], "gewicht": 0.0}]
    baugruppen.budget_einhalten(teile, {k: tmp_path / f"{k}.glb" for k in infos}, 900, tmp_path, "+Y",
                                grenzschutz=False, gewichte=g)
    assert aufrufe == [g]


def test_teilart_datei(tmp_path):
    teil = tmp_path / "Arm.glb"
    with pytest.raises(ValueError):
        baugruppen.normalisieren([{"name": "Body", "art": "ki"}, {"name": "Arm", "art": "datei", "glb": str(teil)}])
    teil.write_bytes(b"glTF")
    t = baugruppen.normalisieren([{"name": "Body", "art": "ki"},
                                  {"name": "Arm", "art": "datei", "glb": str(teil), "verbinden": True,
                                   "eltern": "Body"}])
    arm = next(x for x in t if x["name"] == "Arm")
    assert arm["art"] == "datei" and arm["glb"] == str(teil)
    with pytest.raises(ValueError):
        baugruppen.normalisieren([{"name": "Body", "art": "ki"},
                                  {"name": "Arm", "art": "datei", "glb": str(tmp_path / "arm.obj")}])
