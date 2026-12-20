import os
import json
import struct
from pathlib import Path

import pytest

from core import pfade
from core.dienste import (_datei, auftraege, bestand, feedback, glb, import_dateien, lieferung, projekte,
                          versionen)

ECHTES_GLB = Path(os.environ.get("KNETOMATI_ECHTES_GLB", "/nicht/vorhanden.glb"))  # optional: echtes GLB für den Test


def mini_glb(pfad: Path, dreiecke=2, masse=(1.0, 2.0, 0.5)):
    """Winziges GLB: ein Mesh mit Indizes, bbox 0..masse."""
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
         "materials": [{"name": "Mat"}],
         "accessors": [{"count": 4, "componentType": 5126, "type": "VEC3", "min": [0, 0, 0], "max": list(masse)},
                       {"count": dreiecke * 3, "componentType": 5125, "type": "SCALAR"}]}
    b = json.dumps(j).encode()
    b += b" " * (-len(b) % 4)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(b)) + struct.pack("<II", len(b), 0x4E4F534A) + b)
    return pfad


def test_pfade(werkstatt_tmp):
    assert pfade.werkstatt() == werkstatt_tmp
    assert pfade.projekte_dir() == werkstatt_tmp / "daten" / "projekte"
    assert pfade.feedback_dir().name == "feedback"


def test_slug():
    assert _datei.slug("Größe & Maß – Äxte!") == "groesse_mass_aexte"
    assert _datei.slug("***") == "unbenannt"


def test_projekt_baum_versionen():
    p = projekte.anlegen("Mein Spiel 3000", "godot")
    assert p["id"] == "mein_spiel_3000"
    assert projekte.liste() == [p]
    assert projekte.lade(p["id"])["einheiten"]["oben"] == "+Y"
    b = projekte.bereich_anlegen(p["id"], "Gebäude")
    assert b == "gebaeude"
    m = projekte.modell_anlegen(p["id"], b, "Solarfeld")
    n, vp = projekte.neue_version(p["id"], b, m)
    assert n == 1 and vp.is_dir()
    assert projekte.neue_version(p["id"], b, m)[0] == 2
    baum = projekte.baum(p["id"])
    assert baum["bereiche"][0]["modelle"][0]["versionen"] == [1, 2]
    assert projekte.version_pfad(p["id"], b, m, 2).name == "v2"
    assert projekte.modell_anlegen(p["id"], b, "Solarfeld") == "solarfeld_2"
    with pytest.raises(ValueError):
        projekte.anlegen("x", "quatsch")


def test_auftrag_roundtrip_und_einlesen():
    pid = projekte.anlegen("P", "dateien")["id"]
    a = auftraege.anlegen(pid, {"titel": "Solarfeld", "bereich": "gebaeude", "weg": "ki",
                                "masse": [{"was": "hoehe", "wert": 8.0, "einheit": "m", "art": "genau"}],
                                "max_dreiecke": 8000, "beschreibung": "Ein Feld."})
    assert a["status"] == "eingang" and a["id"] == "solarfeld"
    assert "## Maße" in auftraege.markdown(pid, "solarfeld")
    a2 = auftraege.status_setzen(pid, "solarfeld", "freigegeben", "ok")
    assert a2["status"] == "freigegeben"
    assert [x["id"] for x in auftraege.liste(pid, "freigegeben")] == ["solarfeld"]
    assert auftraege.liste(pid, "eingang") == []
    with pytest.raises(ValueError):
        auftraege.status_setzen(pid, "solarfeld", "quatsch")
    # fremde .md
    fremd = pfade.projekte_dir() / pid / "auftraege" / "turm.md"
    fremd.write_text("# Wachturm\nbereich: gebaeude\nweg: skript\n\n## Was\n\nEin hoher Turm.\n\n## Maße\n\n"
                     "- hoehe: 12 m\n- breite: 2–3 m (bereich)\n\n## Vorgaben\n\n- max_dreiecke: 5000\n",
                     encoding="utf-8")
    assert auftraege.einlesen(pid) == 1
    assert auftraege.einlesen(pid) == 0
    t = auftraege.lade(pid, "wachturm")
    assert t["weg"] == "skript" and t["max_dreiecke"] == 5000 and t["beschreibung"] == "Ein hoher Turm."
    assert t["masse"][1]["wert2"] == 3.0 and t["masse"][1]["art"] == "bereich"
    # Ordner mit nur auftrag.md
    ordner = pfade.projekte_dir() / pid / "auftraege" / "2026-12-19_zaun"
    ordner.mkdir()
    (ordner / "auftrag.md").write_text("# Zaun\n\n## Was\n\nEin Zaun.\n", encoding="utf-8")
    assert auftraege.einlesen(pid) == 1
    assert (ordner / "auftrag.json").is_file()


def test_import_und_bestand(tmp_path):
    spiel = tmp_path / "spiel"
    (spiel / "assets").mkdir(parents=True)
    mini_glb(spiel / "assets" / "baum.glb")
    pid = projekte.anlegen("P", "godot", spielordner=str(spiel))["id"]
    b = projekte.bereich_anlegen(pid, "natur")
    m = projekte.modell_anlegen(pid, b, "Axt")
    assert import_dateien.vorschlag("x.stl")["einheit"] == "mm"
    bild = tmp_path / "axt.png"
    bild.write_bytes(b"png")
    e = import_dateien.importieren(pid, b, m, bild, "ki_eingabe")
    assert bild.exists() and e["sha256"] and e["datei"] == "axt.png"
    e2 = import_dateien.importieren(pid, b, m, bild, "referenz")
    assert e2["datei"] == "axt_2.png"
    qj = json.loads((projekte.modell_pfad(pid, b, m) / "quellen" / "quellen.json").read_text())
    assert len(qj) == 2
    with pytest.raises(ValueError):
        import_dateien.importieren(pid, b, m, bild, "quatsch")
    scan = bestand.scannen(pid)
    assert len(scan) == 1 and scan[0]["groesse"] > 0
    r = bestand.uebernehmen(pid, b, scan[0]["pfad"])
    assert r["version"] == 0 and Path(r["pfad"]).is_file()
    assert Path(scan[0]["pfad"]).exists()
    man = versionen.manifest_lesen(projekte.version_pfad(pid, b, r["modell"], 0))
    assert man["status"] == "uebernommen" and man["dreiecke"] == 2
    assert projekte.baum(pid)["bereiche"][0]["modelle"][-1]["status"] == "uebernommen"


def test_glb_mini(tmp_path):
    i = glb.info(mini_glb(tmp_path / "a.glb", dreiecke=5, masse=(1, 2, 3)))
    assert i["dreiecke"] == 5 and i["vertices"] == 4 and i["masse"] == [1, 2, 3]
    assert i["materialien"] == ["Mat"]
    with pytest.raises(ValueError):
        (tmp_path / "x.glb").write_bytes(b"nix nix nix nix nix")
        glb.info(tmp_path / "x.glb")


@pytest.mark.skipif(not ECHTES_GLB.is_file(), reason="Echtes GLB nicht vorhanden")
def test_glb_echt():
    i = glb.info(ECHTES_GLB)
    assert abs(i["dreiecke"] - 299922) < 3000
    assert i["masse"][0] == pytest.approx(0.16, abs=0.01)
    assert i["masse"][1] == pytest.approx(0.972, abs=0.01)
    assert i["masse"][2] == pytest.approx(0.985, abs=0.01)


def _modell_mit_version(tmp_path, dreiecke=100, masse=(1.0, 8.0, 1.0), lizenz="eigen"):
    pid = projekte.anlegen("P", "dateien")["id"]
    b = projekte.bereich_anlegen(pid, "gebaeude")
    m = projekte.modell_anlegen(pid, b, "Turm")
    n, vp = projekte.neue_version(pid, b, m)
    mini_glb(vp / "modell.glb", dreiecke=dreiecke, masse=masse)
    versionen.manifest_schreiben(vp, {"modell": m, "version": n, "quelle": "ki", "lizenz": {"art": lizenz},
                                      "status": "abnahme"})
    return pid, b, m, n, vp


def test_pruefliste_und_markierungen(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path)
    auftraege.anlegen(pid, {"titel": "Turm", "bereich": b, "max_dreiecke": 200,
                            "masse": [{"was": "hoehe", "wert": 8.1, "einheit": "m"}]})
    pl = versionen.pruefliste(pid, "turm", vp)
    assert all(x["ok"] for x in pl), pl
    assert any(x["punkt"].startswith("Maß") for x in pl)
    a = auftraege.lade(pid, "turm")
    a["max_dreiecke"] = 50
    a["masse"] = [{"was": "hoehe", "wert": 4, "einheit": "m", "art": "genau"}]
    pl = versionen.pruefliste(pid, a, vp)
    assert [x["ok"] for x in pl if x["punkt"] in ("Dreiecke im Budget", "Maß hoehe")] == [False, False]
    pl = versionen.pruefliste(pid, None, vp)
    assert any(x["ok"] is None for x in pl)
    m1 = versionen.markierung_hinzu(vp, "Loch", [0, 1, 2], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    m2 = versionen.markierung_hinzu(vp, "Kante", [0, 1, 2], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    assert (m1["nr"], m2["nr"]) == (1, 2) and len(versionen.markierungen_lesen(vp)) == 2


def test_lieferung(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path)
    with pytest.raises(PermissionError):
        lieferung.bereitstellen(pid, b, m, n)
    versionen.manifest_aendern(vp, status="abgenommen")
    (vp / "vorschau" / "a.png").write_bytes(b"png")
    z = lieferung.bereitstellen(pid, b, m, n)
    assert z.name == "turm_v1"
    assert (z / "modell.glb").is_file() and (z / "vorschau" / "a.png").is_file()
    assert "modell.glb" in (z / "pruefsummen.sha256").read_text()
    assert lieferung.liste(pid)[0]["version"] == 1


def test_abnahme_zuruecknehmen(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path)
    a = auftraege.anlegen(pid, {"titel": "Turm", "bereich": b, "modell": m, "weg": "ki"})
    auftraege.status_setzen(pid, a["id"], "abnahme")
    versionen.manifest_aendern(vp, status="abgenommen")
    z = lieferung.bereitstellen(pid, b, m, n)
    assert auftraege.lade(pid, a["id"])["status"] == "bereitgestellt"
    lieferung.zuruecknehmen(pid, b, m, n)
    assert versionen.manifest_lesen(vp)["status"] == "abnahme" and not z.exists()
    assert auftraege.lade(pid, a["id"])["status"] == "abnahme"
    assert projekte.modell_lade(pid, b, m)["status"] == "abnahme"
    with pytest.raises(PermissionError):
        lieferung.bereitstellen(pid, b, m, n)


def test_spielordner_setzen(tmp_path):
    p = projekte.anlegen("Spiel", "godot")
    ordner = tmp_path / "meinspiel"
    with pytest.raises(FileNotFoundError):
        projekte.spielordner_setzen(p["id"], ordner)
    ordner.mkdir()
    t = projekte.spielordner_setzen(p["id"], ordner)
    assert projekte.lade(p["id"])["projekt"]["spielordner"] == str(ordner) == t["projekt"]["spielordner"]
    assert projekte.lade(p["id"])["projekt"]["engine"] == "godot" and projekte.lade(p["id"])["einheiten"]["laenge"] == "m"
    projekte.spielordner_setzen(p["id"], None)
    assert "spielordner" not in projekte.lade(p["id"])["projekt"]


def test_feedback():
    fid = feedback.senden("fehler", "Knopf kaputt", b"\x89PNG", "log")
    assert len(fid) == 6
    assert (pfade.feedback_dir()).is_dir()
    l = feedback.liste()
    assert l[0]["id"] == fid and l[0]["status"] == "neu"
    h = feedback.holen(fid)
    assert h["text"] == "Knopf kaputt" and h["protokoll"] == "log" and Path(h["bild_pfad"]).is_file()
    feedback.status_setzen(fid, "erledigt", "gefixt")
    assert feedback.liste("neu") == []
    assert feedback.holen(fid)["antwort"] == "gefixt"
    assert feedback.senden("idee", "x", None, "") != fid
