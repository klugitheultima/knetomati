"""WB1: Bauplan-Archiv (Erzeuger-Skripte je Version) und Rezeptbuch (Bauweisen je Modellart).

Alle Daten synthetisch (Temp-Werkstatt aus conftest, eigene Wurzel über KNETOMATI_WURZEL)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from core.dienste import bauplan, projekte, rezepte, versionen, versionsschutz

PROG = Path(__file__).resolve().parent.parent
REZ = PROG / "rezepte"


# ---------------------------------------------------------------------------------------------- Hilfen
@pytest.fixture
def wurzel(tmp_path, monkeypatch):
    """Eigene „Knet-O-MatI-Wurzel“ mit einem Skriptordner wie bei den Modellbau-Workern."""
    w = tmp_path / "wurzel"
    sk = w / "planung" / "technik" / "xy_skripte"
    sk.mkdir(parents=True)
    (sk / "bauen.py").write_text("import bausteine_gebaeude as BG\nprint('bauen')\n")
    (sk / "lib.py").write_text("X = 1\n")
    (sk / "ablegen.py").write_text("print('ablegen')\n")
    monkeypatch.setenv("KNETOMATI_WURZEL", str(w))
    return w


def _modell(name="haus"):
    p = projekte.anlegen("Testprojekt", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, name)
    return p, b, m


def _version(p, b, m, man_extra=None, status="abnahme"):
    n, vd = projekte.neue_version(p, b, m)
    (vd / "modell.glb").write_bytes(b"glb")
    man = {"modell": m, "version": n, "quelle": "skript", "erstellt": f"2026-12-26T10:00:0{n}+01:00",
           "status": status, **(man_extra or {})}
    versionen.manifest_schreiben(vd, man)
    return n, vd


def _schreibbar(p: Path) -> bool:
    return bool(p.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


# ---------------------------------------------------------------------------------------------- Bauplan
def test_pfade_aus_freitext(wurzel):
    r = bauplan.pfade_aus_text("planung/technik/xy_skripte/bauen.py + ablegen.py (lib.py + bausteine_gebaeude.py, "
                               "numpy) und fehlt.py")
    namen = [p.name for p in r["gefunden"]]
    assert namen == ["bauen.py", "ablegen.py", "lib.py", "bausteine_gebaeude.py"]
    assert bauplan.ist_programm_modul(r["gefunden"][3]) and not bauplan.ist_programm_modul(r["gefunden"][0])
    assert r["fehlt"] == ["fehlt.py"]
    assert bauplan.pfade_aus_text("KG5 (numpy-Netze)") == {"gefunden": [], "fehlt": []}
    # Pfad relativ zu planung/technik (so steht es in manchen Manifesten)
    assert [p.name for p in bauplan.pfade_aus_text("xy_skripte/lib.py")["gefunden"]] == ["lib.py"]


def test_erzeuger_ablegen_kopiert_belegt_und_schuetzt(wurzel):
    p, b, m = _modell()
    n, vd = projekte.neue_version(p, b, m)
    sk = wurzel / "planung/technik/xy_skripte"
    idx = bauplan.erzeuger_ablegen(vd, [sk / "bauen.py", {"pfad": str(sk / "lib.py"), "rolle": "bibliothek"},
                                        "planung/technik/xy_skripte/gibtsnicht.py"],
                                   aufruf="python bauen.py out", notiz="erster Bau", parameter={"hoehe": 3},
                                   rezept="gebaeude_haus")
    od = vd / "erzeuger"
    assert sorted(x.name for x in od.iterdir()) == ["bauen.py", "erzeuger.json", "lib.py"]
    e = {x["datei"]: x for x in idx["dateien"]}
    assert e["bauen.py"]["herkunft"] == "planung/technik/xy_skripte/bauen.py"
    assert e["bauen.py"]["sha256"] == hashlib.sha256((sk / "bauen.py").read_bytes()).hexdigest()
    assert e["lib.py"]["rolle"] == "bibliothek"
    # das Skript importiert bausteine_gebaeude -> als Programm-Modul belegt (nicht kopiert), mit sha256 und Stand
    assert [x["modul"] for x in idx["bausteine"]] == ["bausteine_gebaeude"]
    assert idx["bausteine"][0]["datei"] == "programm/werkzeuge/blender/bausteine_gebaeude.py"
    assert len(idx["bausteine"][0]["sha256"]) == 64 and "programm" in idx
    assert idx["aufruf"] == "python bauen.py out" and idx["parameter"] == {"hoehe": 3} and idx["rezept"] == "gebaeude_haus"
    assert idx["fehlt"] == ["planung/technik/xy_skripte/gibtsnicht.py"]
    assert not _schreibbar(od / "bauen.py") and not _schreibbar(od / "erzeuger.json")
    # Ergänzen: nur neue Dateien, gleiche Inhalte werden nicht doppelt abgelegt
    idx2 = bauplan.erzeuger_ablegen(vd, [sk / "bauen.py", sk / "ablegen.py"], aufruf="python ablegen.py")
    assert [x["datei"] for x in idx2["dateien"]] == ["bauen.py", "lib.py", "ablegen.py"]
    assert idx2["aufrufe"] == ["python bauen.py out", "python ablegen.py"]
    assert versionsschutz.ist_datendatei(vd, od / "bauen.py")       # erzeuger/ zählt zu den Datendateien


def test_manifest_schreiben_legt_bauplan_automatisch_an(wurzel):
    p, b, m = _modell()
    n, vd = _version(p, b, m, {"parameter": {"erzeuger": "planung/technik/xy_skripte/bauen.py + lib.py (numpy)"}})
    man = versionen.manifest_lesen(vd)
    assert man["bauplan"]["dateien"] == 2 and man["bauplan"]["bausteine"] == ["bausteine_gebaeude"]
    idx = bauplan.lesen(vd, mit_inhalt=True)
    assert idx["manifest_erstellt"] == man["erstellt"] and "print('bauen')" in idx["dateien"][0]["inhalt"]
    assert not _schreibbar(vd / "erzeuger" / "bauen.py")
    pl = {z["punkt"]: z for z in versionen.pruefliste(p, None, vd)}
    assert pl["Bauplan"]["ok"] is True and "2 Skript(e)" in pl["Bauplan"]["text"]
    # Fortschreiben desselben Manifests: Bauplan bleibt, keine zweite Kopie
    man["anmerkung"] = "x"
    versionen.manifest_schreiben(vd, man)
    assert bauplan.lesen(vd)["dateien"] == idx["dateien"][:0] + [{k: v for k, v in e.items() if k != "inhalt"}
                                                                 for e in idx["dateien"]]


def test_automatik_abschaltbar_und_hauptskript(wurzel, monkeypatch, tmp_path):
    p, b, m = _modell()
    monkeypatch.setenv("KNETOMATI_BAUPLAN", "aus")
    n, vd = _version(p, b, m, {"parameter": {"erzeuger": "planung/technik/xy_skripte/bauen.py"}})
    assert not (vd / "erzeuger").exists()
    monkeypatch.delenv("KNETOMATI_BAUPLAN")
    # laufendes eigenes Skript (z. B. ablegen.py eines Workers) wird mit abgelegt – die App selbst nicht
    haupt = wurzel / "planung/technik/xy_skripte/ablegen.py"
    monkeypatch.setattr(sys.modules["__main__"], "__file__", str(haupt), raising=False)
    monkeypatch.setattr(sys, "argv", [str(haupt), "--modell", m])
    n2, vd2 = _version(p, b, m)
    idx = bauplan.lesen(vd2)
    assert [(e["datei"], e["rolle"]) for e in idx["dateien"]] == [("ablegen.py", "ablage")]
    assert idx["aufruf"] == f"python planung/technik/xy_skripte/ablegen.py --modell {m}"
    monkeypatch.setattr(sys.modules["__main__"], "__file__", str(PROG / "main.py"), raising=False)
    n3, vd3 = _version(p, b, m)
    assert not (vd3 / "erzeuger").exists()


def test_pruefpunkt_bauplan_fehlt_und_geaendert(wurzel):
    p, b, m = _modell()
    n, vd = _version(p, b, m)                       # Weg „skript“, nichts genannt
    pl = {z["punkt"]: z for z in versionen.pruefliste(p, None, vd)}
    assert pl["Bauplan"]["ok"] is None and pl["Bauplan"]["text"].startswith("Bauplan fehlt")
    # KI-Version ohne Skripte: kein Punkt
    _, vd_ki = projekte.neue_version(p, b, m)
    (vd_ki / "modell.glb").write_bytes(b"g")
    versionen.manifest_schreiben(vd_ki, {"quelle": "ki", "erstellt": "2026-12-26T11:00:00+01:00", "version": 9})
    assert "Bauplan" not in {z["punkt"] for z in versionen.pruefliste(p, None, vd_ki)}
    # geänderte Kopie -> rot
    bauplan.erzeuger_ablegen(vd, [wurzel / "planung/technik/xy_skripte/lib.py"])
    f = vd / "erzeuger" / "lib.py"
    os.chmod(f, 0o644)
    f.write_text("X = 2\n")
    pl = {z["punkt"]: z for z in versionen.pruefliste(p, None, vd)}
    assert pl["Bauplan"]["ok"] is False and "geändert: lib.py" in pl["Bauplan"]["text"]


def test_nachtragen_prueft_zuerst_und_meldet_spaete_aenderung(wurzel):
    p, b, m = _modell()
    os.environ["KNETOMATI_BAUPLAN"] = "aus"
    try:
        n, vd = _version(p, b, m, {"parameter": {"werkzeug": "planung/technik/xy_skripte/bauen.py (lib.py)"},
                                   "skripte": ["planung/technik/xy_skripte/ablegen.py"]}, status="abgenommen")
    finally:
        del os.environ["KNETOMATI_BAUPLAN"]
    plan = bauplan.nachtragen(vd)                         # Standard: nur prüfen
    assert plan["geschrieben"] is False and not (vd / "erzeuger").exists()
    assert sorted(Path(x).name for x in plan["dateien"]) == ["ablegen.py", "bauen.py", "lib.py"]
    assert len(plan["hinweise"]) == 3                     # Skripte sind jünger als das Manifest (10:00 Uhr)
    # abgenommen: ein fehlender Bauplan darf einmal nachgetragen werden …
    plan = bauplan.nachtragen(vd, nur_pruefen=False, wer="WB1")
    assert plan["geschrieben"] is True and plan["bauplan"]["nachgetragen"] is True
    man = versionen.manifest_lesen(vd)
    assert man["bauplan"]["dateien"] == 3 and man["nachtraege"][-1]["datei"] == "erzeuger/erzeuger.json"
    assert bauplan.lesen(vd)["hinweise"]
    # … danach ist er eingefroren
    with pytest.raises(versionsschutz.VersionGeschuetzt):
        bauplan.erzeuger_ablegen(vd, [wurzel / "planung/technik/xy_skripte/lib.py"])
    assert bauplan.nachtragen(vd, nur_pruefen=False)["schon_vorhanden"] is True


def test_ersetzte_version_bekommt_neuen_bauplan(wurzel):
    p, b, m = _modell()
    n, vd = _version(p, b, m, {"parameter": {"erzeuger": "planung/technik/xy_skripte/bauen.py"}})
    versionsschutz.ersetzen_vorbereiten(vd, "neu bauen")
    versionen.manifest_schreiben(vd, {"quelle": "skript", "erstellt": "2026-12-26T12:00:00+01:00", "version": n,
                                      "parameter": {"erzeuger": "planung/technik/xy_skripte/lib.py"}})
    assert [e["datei"] for e in bauplan.lesen(vd)["dateien"]] == ["lib.py"]


# ---------------------------------------------------------------------------------------------- Rezepte: Bestand
def test_mitgelieferte_rezepte_vollstaendig_und_generisch():
    ordner = sorted(o for o in REZ.iterdir() if o.is_dir())
    assert len(ordner) >= 12 and (REZ / "README.md").is_file()
    arten = set()
    for o in ordner:
        r = json.loads((o / "rezept.json").read_text(encoding="utf-8"))
        assert r["id"] == o.name and not rezepte.pruefen_daten(r), o.name
        assert (o / "README.md").is_file() and (o / "vorlage.py").is_file(), o.name
        assert isinstance(r["budgets"], dict) and all(isinstance(v, int) for v in r["budgets"].values())
        arten.add(r["art"])
        compile((o / "vorlage.py").read_text(encoding="utf-8"), str(o / "vorlage.py"), "exec")
    assert {"figur", "baum", "gebaeude", "fahrzeug", "bahn", "kiste", "gehaeuse"} <= arten
    # Repo: keine privaten Pfade, keine E-Mails (generisch geprüft)
    for f in REZ.rglob("*"):
        if f.is_file() and f.suffix in (".py", ".json", ".md"):
            t = f.read_text(encoding="utf-8")
            assert "/home/" not in t and "/media/" not in t and "@" not in t, f
            assert not rezepte.private_hinweise(t), f


def test_luecke_figur_ist_markiert():
    r = rezepte.holen("figur_mensch")
    assert r["luecke"] is True and r["bausteine"] == [] and "skelett" in " ".join(r["schlagwoerter"])


def test_suchen_nach_art_schlagwort_und_volltext():
    assert {r["id"] for r in rezepte.suchen(art="baum")} == {"baum_laub", "baum_nadel", "baum_totholz"}
    assert rezepte.suchen("wendeltreppe")[0]["id"] == "tank_wendeltreppe"
    assert "industrie_buehne" in [r["id"] for r in rezepte.suchen(schlagwort="Leiter")]
    assert rezepte.suchen("gibtesnichtxyz") == []
    assert "baum" in rezepte.schlagwoerter()


# ---------------------------------------------------------------------------------------------- Rezepte: eigene, Vorrang, Freigabe
def test_ki_vorschlag_braucht_freigabe_und_vorrang():
    daten = {"id": "kiste_palette", "titel": "Eigene Kiste", "art": "kiste", "beschreibung": "eigene Bauweise"}
    r = rezepte.anlegen(daten, "print(1)\n", von="ki")
    assert r["freigabe"] == "vorschlag" and r["ort"] == "werkstatt"
    # Für die KI unsichtbar – das mitgelieferte Rezept gleicher id bleibt nutzbar
    assert rezepte.holen("kiste_palette")["ort"] == "mitgeliefert"
    assert rezepte.holen("kiste_palette", fuer_ki=False)["ort"] == "werkstatt"
    rezepte.freigeben("kiste_palette", "werkstatt")
    h = rezepte.holen("kiste_palette")
    assert h["ort"] == "werkstatt" and h["vorlage"] == "print(1)\n" and h["titel"] == "Eigene Kiste"
    # Projekt vor Werkstatt
    p = projekte.anlegen("P", "godot")["id"]
    rezepte.anlegen({**daten, "titel": "Projektkiste"}, projekt=p, ort="projekt", von="timo", freigegeben=True)
    assert rezepte.holen("kiste_palette", p)["titel"] == "Projektkiste"
    assert rezepte.holen("kiste_palette")["titel"] == "Eigene Kiste"
    # Deaktivieren und Löschen
    rezepte.aktiv_setzen("kiste_palette", "werkstatt", False)
    assert rezepte.holen("kiste_palette")["ort"] == "mitgeliefert"
    rezepte.aktiv_setzen("figur_mensch", "mitgeliefert", False)
    assert "figur_mensch" not in [r["id"] for r in rezepte.suchen()]
    with pytest.raises(PermissionError):
        rezepte.holen("figur_mensch")
    with pytest.raises(PermissionError):
        rezepte.loeschen("figur_mensch", "mitgeliefert")
    ziel = rezepte.loeschen("kiste_palette", "werkstatt")
    assert ziel.is_dir() and not (rezepte.werkstatt_dir() / "kiste_palette").exists()


def test_anlegen_prueft_pflichtfelder():
    with pytest.raises(ValueError, match="art"):
        rezepte.anlegen({"titel": "X", "beschreibung": "y", "art": "quatsch"})
    with pytest.raises(ValueError, match="beschreibung fehlt"):
        rezepte.anlegen({"titel": "X", "art": "baum"})
    r = rezepte.anlegen({"titel": "Mein Zaun", "art": "bauwerk", "beschreibung": "Latten"})
    assert r["id"] == "mein_zaun"


# ---------------------------------------------------------------------------------------------- Austausch
def test_export_import_mit_pruefsummen(tmp_path):
    e = rezepte.exportieren(["gebaeude_haus", "kiste_palette"], tmp_path / "paket")
    datei = Path(e["datei"])
    assert datei.name == "paket.knetrezept"
    with zipfile.ZipFile(datei) as zf:
        man = json.loads(zf.read("knetrezept.json"))
        assert man["format"] == "knetrezept" and [r["id"] for r in man["rezepte"]] == ["gebaeude_haus", "kiste_palette"]
        assert "gebaeude_haus/vorschau/vorschau.png" in zf.namelist()
        assert not any(n.endswith("status.json") for n in zf.namelist())
    imp = rezepte.importieren(datei)
    assert [r["freigabe"] for r in imp["rezepte"]] == ["zu_pruefen", "zu_pruefen"] and "fremder Quelle" in imp["hinweis"]
    # importiert, aber ungeprüft: KI nutzt weiter das mitgelieferte
    assert rezepte.holen("gebaeude_haus")["ort"] == "mitgeliefert"
    st = rezepte.finden("gebaeude_haus", ort="werkstatt")
    assert st["status_herkunft"]["art"] == "import" and st["status_herkunft"]["datei"] == "paket.knetrezept"
    # zweiter Import: neue id statt überschreiben
    imp2 = rezepte.importieren(datei)
    assert imp2["rezepte"][0]["id"] == "gebaeude_haus_import"


def _zip(pfad, dateien: dict, manifest: dict):
    with zipfile.ZipFile(pfad, "w") as zf:
        zf.writestr("knetrezept.json", json.dumps(manifest))
        for k, v in dateien.items():
            zf.writestr(k, v)
    return pfad


def test_import_lehnt_manipulierte_dateien_ab(tmp_path):
    rj = json.dumps({"id": "boese", "titel": "B", "art": "kiste", "beschreibung": "x"}).encode()
    sha = hashlib.sha256(rj).hexdigest()
    ok_man = {"format": "knetrezept", "rezepte": [{"id": "boese", "dateien": {"boese/rezept.json": sha}}]}
    falsch = _zip(tmp_path / "a.knetrezept", {"boese/rezept.json": rj + b" "}, ok_man)
    with pytest.raises(ValueError, match="Prüfsumme"):
        rezepte.importieren(falsch)
    weg = {"format": "knetrezept", "rezepte": [{"id": "boese", "dateien": {"boese/rezept.json": sha,
                                                                          "boese/../../x.py": sha}}]}
    with pytest.raises(ValueError, match="unerlaubter Pfad"):
        rezepte.importieren(_zip(tmp_path / "b.knetrezept", {"boese/rezept.json": rj, "boese/../../x.py": rj}, weg))
    with pytest.raises(ValueError, match="kein|keine"):
        rezepte.importieren(_zip(tmp_path / "c.knetrezept", {}, {"format": "knetrezept", "rezepte": []}))
    assert not (tmp_path / "x.py").exists()
    gut = rezepte.importieren(_zip(tmp_path / "d.knetrezept", {"boese/rezept.json": rj}, ok_man))
    assert gut["rezepte"][0]["hat_code"] is False


def test_export_warnt_vor_privaten_daten(tmp_path):
    p = projekte.anlegen("Geheimprojekt", "godot")["id"]
    privat = "/".join(["", "ho" + "me", "jemand", "skripte"])
    rezepte.anlegen({"titel": "Privat", "art": "baum", "beschreibung": "für Geheimprojekt"},
                    f"PFAD = '{privat}'\n", von="timo", freigegeben=True)
    pr = rezepte.export_pruefen(["privat"])
    text = " ".join(pr["warnungen"])
    assert "privater Pfad" in text and "Projektname" in text and p
    with pytest.raises(ValueError, match="angehalten"):
        rezepte.exportieren(["privat"], tmp_path / "x")
    assert Path(rezepte.exportieren(["privat"], tmp_path / "x", trotz_warnungen=True)["datei"]).is_file()


# ---------------------------------------------------------------------------------------------- Vorbilder
def test_vorbilder_eingetragen_und_aus_bauplan(wurzel):
    p, b, m = _modell()
    n, vd = _version(p, b, m, {"parameter": {"erzeuger": "planung/technik/xy_skripte/bauen.py"}})
    (vd / "vorschau").mkdir(exist_ok=True)
    rezepte.vorbild_eintragen(p, "gebaeude_haus", b, m, n, "schöne Fassade")
    v = rezepte.vorbilder("gebaeude_haus", p)
    assert len(v) == 1 and v[0]["notiz"] == "schöne Fassade" and v[0]["bauplan"] and v[0]["skripte"] == ["bauen.py"]
    # automatisch: abgenommene Version, deren Bauplan das Rezept nennt
    _, vd2 = projekte.neue_version(p, b, m)
    (vd2 / "modell.glb").write_bytes(b"g")
    bauplan.erzeuger_ablegen(vd2, [wurzel / "planung/technik/xy_skripte/lib.py"], rezept="gebaeude_haus")
    versionen.manifest_schreiben(vd2, {"quelle": "skript", "erstellt": "2026-12-26T13:00:00+01:00", "version": 2,
                                       "status": "abgenommen"})
    v = rezepte.vorbilder("gebaeude_haus", p)
    assert [(x["version"], x["quelle"]) for x in v] == [(1, "eingetragen"), (2, "bauplan")]
    assert rezepte.holen("gebaeude_haus", p)["vorbilder"][1]["status"] == "abgenommen"
    assert rezepte.vorbild_entfernen(p, "gebaeude_haus", b, m, n)


# ---------------------------------------------------------------------------------------------- MCP
def test_mcp_rezepte_und_bauplan(wurzel):
    import mcp_server

    def text(r):
        assert not r.get("isError"), r
        return json.loads(r["content"][0]["text"])

    s = text(mcp_server.call_tool("rezepte_suchen", {"text": "Baum"}))
    assert s["anzahl"] >= 3 and all("pfad" not in r for r in s["rezepte"])
    h = mcp_server.call_tool("rezept_holen", {"id": "baum_laub"})
    j = json.loads(h["content"][0]["text"])
    assert "BB.liefern" in j["vorlage"] and j["budgets"]["modell.glb"] == 6500
    assert any(c["type"] == "image" for c in h["content"])
    v = text(mcp_server.call_tool("rezept_anlegen", {"rezept": {"titel": "Neue Bank", "art": "sonstiges",
                                                                "beschreibung": "Parkbank"}, "vorlage": "x = 1\n"}))
    assert v["freigabe"] == "vorschlag" and "frei" in v["hinweis"]
    r = mcp_server.call_tool("rezept_holen", {"id": "neue_bank"})
    assert r.get("isError") and "frei" in r["content"][0]["text"]
    p, b, m = _modell()
    os.environ["KNETOMATI_BAUPLAN"] = "aus"
    try:
        n, vd = _version(p, b, m, {"parameter": {"erzeuger": "planung/technik/xy_skripte/bauen.py"}})
    finally:
        del os.environ["KNETOMATI_BAUPLAN"]
    pr = text(mcp_server.call_tool("bauplan_nachtragen", {"projekt": p}))
    assert pr["nur_pruefen"] and pr["zusammenfassung"]["mit_fund"] == 1 and not (vd / "erzeuger").exists()
    a = text(mcp_server.call_tool("bauplan_ablegen", {"projekt": p, "bereich": b, "modell": m, "dateien":
                                                      ["planung/technik/xy_skripte/lib.py"], "aufruf": "python lib.py"}))
    assert a["bauplan"]["dateien"] == 1
    le = text(mcp_server.call_tool("bauplan_lesen", {"projekt": p, "bereich": b, "modell": m, "inhalt": True}))
    assert le["bauplan"]["dateien"][0]["inhalt"] == "X = 1\n"
    vb = text(mcp_server.call_tool("rezept_vorbild", {"projekt": p, "rezept": "gebaeude_haus", "bereich": b,
                                                      "modell": m, "version": n}))
    assert vb["von"] == "ki"


# ---------------------------------------------------------------------------------------------- Oberfläche
def test_wissen_seite_hat_rezepte(tmp_path, monkeypatch):
    from tests.test_gui import _app, warte  # noqa: F401
    from app.hauptfenster import Hauptfenster
    from tests.test_gui import FakeWarteschlange
    from app.ui import rezepte as ui_rez
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    f.resize(1400, 900)
    f.show()
    try:
        f.zeige("wissen")
        w = f.seiten["wissen"]
        w.bereich_zeigen(1)
        warte(sek=0.3)
        rz = w.rezepte
        assert rz.isVisible() and rz.liste.count() >= 12
        rz.art.setCurrentIndex(rz.art.findData("baum"))
        warte(sek=0.1)
        assert rz.liste.count() == 3 and rz.aktuell["art"] == "baum"
        texte = [x.text() for x in rz.detail.findChildren(type(rz.b_import))]
        assert any("Skript ansehen" in t for t in texte) and not any("Freigeben" in t for t in texte)
        warte(sek=0.3)
        if os.environ.get("WB1_BILDER"):
            f.grab().save(str(Path(os.environ["WB1_BILDER"]) / "wissen_rezepte_baum.png"))
        # Import (wie Drag & Drop): Rezept steht auf „zu prüfen“, Freigabe-Knopf und Warnung sichtbar
        datei = rezepte.exportieren(["gleis_modul"], tmp_path / "g")["datei"]
        rezepte.aktiv_setzen("gleis_modul", "mitgeliefert", True)
        erg = rz.importieren_datei(datei)
        assert erg["rezepte"][0]["freigabe"] == "zu_pruefen" and rz._gewaehlt == ("gleis_modul", "werkstatt")
        assert rz.aktuell["freigabe"] == "zu_pruefen"
        texte = [x.text() for x in rz.detail.findChildren(type(rz.b_import))]
        assert "✓ Freigeben" in texte
        assert any("fremder Quelle" in lab.text() for lab in rz.detail.findChildren(ui_rez.QLabel))
        warte(sek=0.3)
        if os.environ.get("WB1_BILDER"):
            f.grab().save(str(Path(os.environ["WB1_BILDER"]) / "wissen_rezepte_import.png"))
        monkeypatch.setattr(ui_rez, "frage", lambda *a, **k: True)
        rz._freigeben()
        assert rezepte.holen("gleis_modul")["ort"] == "werkstatt"
        # Export mit Prüfung (keine Warnungen bei mitgelieferten Rezepten)
        out = rz.exportieren_mit(["kiste_palette"], ziel=str(tmp_path / "k.knetrezept"))
        assert out and Path(out["datei"]).is_file()
        # Code-Dialog: nur lesen
        d = ui_rez.CodeDialog(rz, "x", "print(1)", ui_rez.WARNUNG_FREMD)
        assert d.text.isReadOnly()
        d.deleteLater()
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


# ---------------------------------------------------------------------------------------------- Vorlagen in Blender
BLENDER = os.environ.get("KNETOMATI_BLENDER") or shutil.which("blender") or str(Path.home() / ".local/bin/blender")


@pytest.mark.skipif(not Path(BLENDER).is_file(), reason="Blender fehlt")
@pytest.mark.parametrize("rid", sorted(o.name for o in REZ.iterdir() if o.is_dir()))
def test_vorlage_laeuft_headless_im_budget(rid, tmp_path):
    """Jede Vorlage baut headless (nur CPU) und bleibt im Dreiecksbudget ihres Rezepts."""
    aus = tmp_path / "aus"
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env["CUDA_VISIBLE_DEVICES"] = ""
    r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                        str(REZ / rid / "vorlage.py"), "--", str(aus)], capture_output=True, text=True, timeout=600,
                       env=env, cwd=str(tmp_path))
    zeilen = [z for z in r.stdout.splitlines() if z.startswith("ERGEBNIS ")]
    assert r.returncode == 0 and zeilen, r.stdout[-2000:] + r.stderr[-2000:]
    erg = json.loads(zeilen[-1][9:])
    budgets = json.loads((REZ / rid / "rezept.json").read_text(encoding="utf-8"))["budgets"]
    assert erg["im_budget"] and (aus / "modell.glb").is_file()
    for datei, grenze in budgets.items():
        if datei in erg["dateien"]:
            assert 0 < erg["dateien"][datei] <= grenze, (datei, erg)
