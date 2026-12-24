"""Baugruppen-Export für Spiel-Engines: Knotenpfade („A/B/C“, „/A“), ohne Wurzelknoten, Drehpunkt im Teil, freie
extras, ohne Kollisionsknoten, Clips als glTF-Animationen, verbundene Bausteine, Budget mit/ohne Grenzschutz,
Surfaces-Zählung, Bereichsregeln, Lizenzart „von Projekt geliefert“, Stollenhöhe am Rad."""
import json
import sys
from pathlib import Path

import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.dienste import baugruppen, glb, lizenzen, projekte, versionen  # noqa: E402
from core.motoren import blender  # noqa: E402
from test_baugruppen import _projekt_mit_ki_version, ersatz_motoren, knoten, quader_glb  # noqa: E402,F401

HAT_BLENDER = bool(blender.blender_bin())
braucht_blender = pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")


# ---------------------------------------------------------------------------
# Spec ohne Blender
# ---------------------------------------------------------------------------
def test_knotenpfade_werden_zu_name_und_eltern():
    teile = baugruppen.normalisieren([
        {"name": "Body", "art": "ki"},
        {"name": "/Axle_F", "art": "anker", "position": [0, 0.5, -2]},
        {"name": "Axle_F/Steer_FL", "art": "anker", "position": [-1, 0.5, -2]},
        {"name": "Axle_F/Steer_FL/Wheel_FL", "art": "prozedural", "baustein": "rad", "position": [-1.3, 0.5, -2]},
        {"name": "Marker", "art": "anker", "position": [0, 1, 0]},
    ])
    n = {t["name"]: t for t in teile}
    assert n["Axle_F"]["eltern"] is None                     # „/“ = oberste Ebene, nicht unter dem KI-Teil
    assert n["Steer_FL"]["eltern"] == "Axle_F" and n["Wheel_FL"]["eltern"] == "Steer_FL"
    assert n["Marker"]["eltern"] == "Body"                    # ohne Pfad wie bisher: unter dem KI-Teil
    assert baugruppen.knotenpfad("Wheel_FL", n) == "Axle_F/Steer_FL/Wheel_FL"


def test_spec_export_und_clips_pruefen():
    spec = {"teile": [{"name": "Body", "art": "ki"},
                      {"name": "/Rad", "art": "prozedural", "baustein": "rad", "position": [1, 0.4, 0],
                       "beweglich": {"art": "drehen", "achse": [1, 0, 0], "punkt": [1, 0.4, 0]},
                       "extras": {"wheel_radius_m": 0.4}}],
            "clips": [{"name": "Fahren", "dauer": 1, "spuren": [{"teil": "Rad", "achse": [1, 0, 0],
                                                                 "werte": [[0, 0], [1, -6.283]]}]}],
            "export": {"wurzel": False, "gelenke": "im_teil", "kollision": False, "grenzschutz": False,
                       "max_dreiecke": 500, "szene_extras": {"asset_id": "x"}}}
    s = baugruppen.spec_normalisieren(spec)
    assert s["export"] == {"wurzel": False, "kollision": False, "grenzschutz": False, "gelenke": "im_teil",
                           "szene_extras": {"asset_id": "x"}, "max_dreiecke": 500}
    assert s["clips"][0]["name"] == "Fahren" and s["teile"][1]["extras"] == {"wheel_radius_m": 0.4}
    with pytest.raises(ValueError, match="Unbekannte Exportoptionen"):
        baugruppen.export_normal({"wurzelknoten": False})
    with pytest.raises(ValueError, match="gelenke"):
        baugruppen.export_normal({"gelenke": "irgendwo"})
    with pytest.raises(ValueError):
        baugruppen.clips_normal([{"name": "X", "dauer": 1, "spuren": [{"teil": "Fehlt", "achse": [1, 0, 0],
                                                                      "werte": [[0, 0]]}]}], s["teile"])
    with pytest.raises(ValueError):
        baugruppen.normalisieren([{"name": "Body", "art": "ki", "extras": {"knetomati": {}}}])


def test_bereichsregeln_fuer_export(tmp_path):
    p = projekte.anlegen("Regelwelt", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Fahrzeuge")
    projekte.bereich_speichern(p, b, {"baugruppen": {"kollision": False, "wurzel": False, "gelenke": "im_teil"}})
    assert projekte.bereich_lade(p, b)["baugruppen"]["gelenke"] == "im_teil"
    regeln = baugruppen.export_regeln(p, b)
    assert regeln == {"kollision": False, "wurzel": False, "gelenke": "im_teil"}
    assert baugruppen.export_regeln(p, None) == {}


def test_lizenzart_von_projekt_geliefert():
    assert lizenzen.PROJEKT in lizenzen.ARTEN and lizenzen.PROJEKT == "von Projekt geliefert"


# ---------------------------------------------------------------------------
# Zusammenbau in Blender
# ---------------------------------------------------------------------------
@braucht_blender
def test_zusammenbauen_ohne_wurzel_drehpunkt_im_teil_extras_clips(tmp_path):
    rumpf = quader_glb(tmp_path / "rumpf.glb", (2, 1, 4), (0, 1, 0), material="Lack")
    rad = quader_glb(tmp_path / "rad.glb", (0.2, 0.8, 0.8), (0, 0, 0), material="Gummi")       # lokal um 0
    turm = quader_glb(tmp_path / "turm.glb", (1, 0.4, 1), (0, 1.7, 0.5), material="Lack")     # Weltlage
    kiste = quader_glb(tmp_path / "kiste.glb", (0.4, 0.4, 0.4), (0, 1.7, -1.5), material="Lack")
    erg = blender.zusammenbauen([
        {"name": "Body", "glb": rumpf, "art": "ki", "kollision": "einfach", "extras": {"asset_id": "a1"}},
        {"name": "Axle_F", "art": "anker", "position": [0, 0.4, -1.5], "eltern": None},
        {"name": "Wheel_FL", "glb": rad, "art": "prozedural", "baustein": "rad", "eltern": "Axle_F",
         "position": [-1.1, 0.4, -1.5], "beweglich": {"art": "drehen", "achse": [1, 0, 0], "punkt": [-1.1, 0.4, -1.5]},
         "extras": {"wheel_radius_m": 0.4}},
        {"name": "Turret", "glb": turm, "art": "abgetrennt", "eltern": None,
         "beweglich": {"art": "drehen", "achse": [0, 1, 0], "punkt": [0, 1.5, 0.5]}},
        {"name": "Cargo", "glb": kiste, "art": "abgetrennt", "eltern": None, "ursprung": [0, 1.5, -1.5]},
    ], tmp_path / "aus.glb", wurzel=None,
        optionen={"wurzel": False, "gelenke": "im_teil", "kollision": False, "szene_extras": {"asset_id": "a1"}},
        clips=[{"name": "Fahren", "dauer": 1.0, "fps": 8, "schleife": True,
                "spuren": [{"teil": "Wheel_FL", "achse": [1, 0, 0], "werte": [[0, 0.0], [1.0, -3.0]]}]}])
    assert erg.get("wurzel") is None and [c["name"] for c in erg["clips"]] == ["Fahren"]
    k = knoten(tmp_path / "aus.glb")
    # keine Wurzel: Body, Axle_F, Turret, Cargo liegen oben; keine _Gelenk- und keine Kollisionsknoten
    assert k["Body"][1] is None and k["Axle_F"][1] is None and k["Turret"][1] is None and k["Cargo"][1] is None
    assert not any(n.endswith("_Gelenk") or "colonly" in n or "Kollision" in n for n in k)
    # Drehpunkt im Teilknoten: Rad lokal zur Achse, Turm im Drehpunkt, Ladung im gewünschten Ursprung
    assert k["Wheel_FL"][1] == "Axle_F" and k["Wheel_FL"][0]["translation"] == pytest.approx([-1.1, 0, 0], abs=1e-5)
    assert k["Turret"][0]["translation"] == pytest.approx([0, 1.5, 0.5], abs=1e-5)
    assert k["Cargo"][0]["translation"] == pytest.approx([0, 1.5, -1.5], abs=1e-5)
    # freie extras neben knetomati
    assert k["Wheel_FL"][0]["extras"]["wheel_radius_m"] == 0.4 and k["Body"][0]["extras"]["asset_id"] == "a1"
    assert k["Wheel_FL"][0]["extras"]["knetomati"]["beweglich"]["gelenk"] == "Wheel_FL"
    # Geometrie bleibt in Weltlage: Gesamtbox unverändert
    info = glb.info(tmp_path / "aus.glb")
    assert info["bbox_max"][1] == pytest.approx(1.9, abs=1e-4) and info["bbox_min"][1] == pytest.approx(0, abs=1e-4)
    assert info["surfaces"] == 4          # Body, Rad, Turm, Ladung je ein Material
    j = glb._json_chunk(tmp_path / "aus.glb")
    assert [a["name"] for a in j["animations"]] == ["Fahren"]
    assert j["scenes"][0]["extras"]["asset_id"] == "a1" and j["scenes"][0]["extras"]["knetomati"]["wurzel"] is False


@braucht_blender
def test_zusammenbauen_verbinden_legt_baustein_ins_eltern_mesh(tmp_path):
    rumpf = quader_glb(tmp_path / "rumpf.glb", (2, 1, 2), (0, 0.5, 0), material="Lack")
    stab = quader_glb(tmp_path / "stab.glb", (0.05, 0.6, 0.05), (0.8, 1.3, 0.8), material="Stahl")
    erg = blender.zusammenbauen([
        {"name": "Body", "glb": rumpf, "art": "ki"},
        {"name": "Antenne", "glb": stab, "art": "prozedural", "baustein": "rohr", "eltern": "Body", "verbinden": True},
    ], tmp_path / "aus.glb", wurzel=None, optionen={"wurzel": False, "kollision": False})
    k = knoten(tmp_path / "aus.glb")
    assert "Antenne" not in k and k["Body"][1] is None
    eintrag = next(t for t in erg["teile"] if t["name"] == "Antenne")
    assert eintrag.get("verbunden") == "Body"
    info = glb.info(tmp_path / "aus.glb")
    assert info["dreiecke"] == 24 and sorted(info["materialien"]) == ["Lack", "Stahl"]
    assert info["bbox_max"][1] == pytest.approx(1.6, abs=1e-4)


@braucht_blender
def test_baugruppe_budget_ohne_grenzschutz_und_manifest(tmp_path, ersatz_motoren, monkeypatch):
    p, b, m, n = _projekt_mit_ki_version(tmp_path)
    projekte.bereich_speichern(p, b, {"baugruppen": {"kollision": False, "wurzel": False, "gelenke": "im_teil"}})
    aufrufe = []

    def reduzieren(ein, aus, ziel, oben="+Y", grenzschutz=True):
        aufrufe.append((int(ziel), grenzschutz))
        Path(aus).write_bytes(Path(ein).read_bytes())
        return {"datei": str(aus)}

    monkeypatch.setattr(blender, "reduzieren", reduzieren)
    spec = {"teile": [{"name": "Rumpf", "art": "ki", "extras": {"asset_id": "seg"}},
                      {"name": "/Klappe", "art": "abgetrennt",
                       "quelle": {"art": "box", "min": [1.9, 0, -0.5], "max": [2.2, 1, 0.5]},
                       "beweglich": {"art": "drehen", "achse": [0, 0, 1], "punkt": [2.05, 0.9, 0]}}],
            "export": {"max_dreiecke": 200, "grenzschutz": False, "max_surfaces": 1}}
    erg = baugruppen.baugruppe_bauen(p, b, m, n, spec)
    vdir = Path(erg["pfad"])
    k = knoten(vdir / "modell.glb")
    assert k["Rumpf"][1] is None and k["Klappe"][1] is None and not any("_Gelenk" in x for x in k)
    assert k["Klappe"][0]["translation"] == pytest.approx([2.05, 0.9, 0], abs=1e-5)
    man = versionen.manifest_lesen(vdir)
    assert man["parameter"]["export"]["grenzschutz"] is False and man["parameter"]["export"]["wurzel"] is False
    assert man["surfaces"] == erg["surfaces"] >= 2
    assert any("max_surfaces" in h or "Surfaces" in h for h in man.get("hinweise", []))
    assert {t["name"]: t["pfad"] for t in man["teile"]}["Klappe"] == "Klappe"
    teile_json = json.loads((vdir / "teile.json").read_text())
    assert teile_json["export"]["grenzschutz"] is False and "gelenke" not in teile_json["export"]   # Regeln kommen vom Bereich
    assert aufrufe == []            # 24 Dreiecke passen ins Budget: nichts reduziert


def test_budget_einhalten_reicht_grenzschutz_durch(tmp_path, monkeypatch):
    infos = {"rest": 1000, "turm": 200, "rad": 300}
    monkeypatch.setattr(glb, "info", lambda pfad: {"dreiecke": infos[Path(pfad).stem.replace("budget_", "")]})
    aufrufe = []

    def reduzieren(ein, aus, ziel, oben="+Y", grenzschutz=True):
        aufrufe.append((Path(ein).stem, int(ziel), grenzschutz))
        infos[Path(aus).stem.replace("budget_", "")] = int(ziel)

    monkeypatch.setattr(blender, "reduzieren", reduzieren)
    teile = [{"name": "rest", "art": "ki"}, {"name": "turm", "art": "abgetrennt"}, {"name": "rad", "art": "prozedural"}]
    dateien = {k: tmp_path / f"{k}.glb" for k in infos}
    hinweise = baugruppen.budget_einhalten(teile, dateien, 900, tmp_path, "+Y", grenzschutz=False)
    assert [a[0] for a in aufrufe] == ["rest", "turm"] and all(a[2] is False for a in aufrufe)
    assert sum(a[1] for a in aufrufe) + 300 <= 900 and "Faktor" in hinweise[0]
    assert dateien["rad"] == tmp_path / "rad.glb"   # Bausteine bleiben


@braucht_blender
def test_rad_stollen_hoehe_und_zahl(tmp_path):
    flach = tmp_path / "flach.glb"
    grob = tmp_path / "grob.glb"
    blender.baustein("rad", {"durchmesser": 1.2, "breite": 0.4, "profil": "stollen", "segmente": 12}, flach)
    blender.baustein("rad", {"durchmesser": 1.2, "breite": 0.4, "profil": "stollen", "segmente": 12,
                             "stollen_hoehe": 0.05, "stollen_zahl": 8}, grob)
    a, b = glb.info(flach), glb.info(grob)
    # Stollen enden beim Außenradius: Größe bleibt, die Form ändert sich
    assert b["masse"][1] == pytest.approx(a["masse"][1], abs=0.01) and a["masse"][1] == pytest.approx(1.2, abs=0.03)
    assert flach.read_bytes() != grob.read_bytes()
    with pytest.raises(Exception):
        blender.baustein("rad", {"durchmesser": 1.2, "breite": 0.4, "profil": "stollen", "stollen_hoehe": 0.5},
                         tmp_path / "falsch.glb")


def test_mcp_baugruppe_mit_clips_und_export_pruefen():
    import mcp_server
    schema = next(t for t in mcp_server.tools() if t["name"] == "baugruppe_bauen")["inputSchema"]["properties"]
    assert {"clips", "export"} <= set(schema)
    r = mcp_server.call_tool("baugruppe_bauen", {
        "projekt": "x", "bereich": "y", "modell": "z", "nur_pruefen": True,
        "teile": [{"name": "Body", "art": "ki"}, {"name": "/Turret", "art": "abgetrennt",
                                                  "quelle": {"art": "box", "min": [-1, 1, -1], "max": [1, 2, 1]},
                                                  "beweglich": {"art": "drehen", "achse": [0, 1, 0], "punkt": [0, 1, 0]}}],
        "clips": [{"name": "Drehen", "dauer": 2, "spuren": [{"teil": "Turret", "achse": [0, 1, 0],
                                                             "werte": [[0, 0], [2, 1]]}]}],
        "export": {"wurzel": False, "gelenke": "im_teil"}})
    daten = json.loads(r["content"][0]["text"])
    assert daten["export"] == {"wurzel": False, "gelenke": "im_teil"} and daten["clips"][0]["name"] == "Drehen"
    assert {t["name"]: t["eltern"] for t in daten["teile"]}["Turret"] is None
    r = mcp_server.call_tool("baugruppe_bauen", {"projekt": "x", "bereich": "y", "modell": "z", "nur_pruefen": True,
                                                 "teile": [{"name": "Body", "art": "ki"}], "export": {"falsch": 1}})
    assert r.get("isError")
