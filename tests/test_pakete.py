"""Lieferpakete (PK1): ZIP mit paket.json bauen, exportieren, prüfen – deterministisch und ohne private Pfade."""
import hashlib
import json
import time
import zipfile

import pytest

import mcp_server
from core.dienste import lieferung, pakete, projekte, versionen
from tests.test_gui import fenster, warte, ws  # noqa: F401  (Fixtures)
from tests.test_kern import mini_glb


def _lieferung(tmp_path, name="Turm", versionen_zahl=1, mit_allem=True, pid=None):
    """Projekt mit abgenommener, bereitgestellter Version samt Detailstufen, Variante, Beilagen und Textur."""
    pid = pid or projekte.anlegen("P", "dateien")["id"]
    b = projekte.bereich_anlegen(pid, "gebaeude")
    m = projekte.modell_anlegen(pid, b, name)
    for _ in range(versionen_zahl):
        n, vp = projekte.neue_version(pid, b, m)
        mini_glb(vp / "modell.glb", dreiecke=40)
        if mit_allem:
            mini_glb(vp / "modell_lod1.glb", dreiecke=10)
            mini_glb(vp / "modell_jung.glb", dreiecke=20)
            mini_glb(vp / "modell_jung_lod1.glb", dreiecke=5)
            (vp / "beilagen").mkdir(exist_ok=True)
            (vp / "beilagen" / "zustaende.json").write_text(json.dumps(
                {"format": 1, "zustaende": [{"name": "intakt"}, {"name": "zerbrochen"}]}), encoding="utf-8")
            (vp / "beilagen" / "grundriss.json").write_text(json.dumps({"format": 1, "geschosse": []}), encoding="utf-8")
            (vp / "beilagen" / "rinde.png").write_bytes(b"\x89PNG-attrappe")
            (vp / "vorschau").mkdir(exist_ok=True)
            (vp / "vorschau" / "ansicht_0.png").write_bytes(b"\x89PNG-vorschau")
        versionen.manifest_schreiben(vp, {"modell": m, "version": n, "quelle": "ki", "erstellt": "2026-12-24T10:00:00+01:00",
                                          "lizenz": {"art": "CC-BY", "urheber": "Anna"}, "status": "abgenommen"})
        lieferung.bereitstellen(pid, b, m, n)
    return pid, b, m, n


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_datei_arten():
    a = pakete.datei_art
    assert a("modell.glb") == {"art": "glb", "rolle": "nah", "stufe": 0, "variante": None}
    assert a("modell_lod2.glb") == {"art": "glb", "rolle": "lod", "stufe": 2, "variante": None}
    assert a("modell_jung.glb")["variante"] == "jung" and a("modell_jung.glb")["rolle"] == "variante"
    assert a("modell_alt_lod1.glb") == {"art": "glb", "rolle": "variante", "stufe": 1, "variante": "alt"}
    assert a("modell_neu.glb")["variante"] == "neu"
    assert a("beilagen/zustaende.json")["art"] == "beilage"
    assert a("beilagen/rinde.png")["art"] == "textur" and a("beilagen/blatt_vorschau.png")["art"] == "vorschau"
    assert a("vorschau/x.png")["art"] == "vorschau" and a("manifest.json")["art"] == "manifest"
    assert a("pruefsummen.sha256")["art"] == "pruefsummen"


def test_bereitstellen_baut_paket_deterministisch(tmp_path):
    pid, b, m, n = _lieferung(tmp_path)
    z = pakete.zip_pfad(pid, m, n)
    assert z.is_file() and z.parent.name == "lieferungen" and z.name == f"{m}_v{n}.zip"
    h1 = _sha(z)
    time.sleep(1.1)                                      # andere Uhrzeit → trotzdem gleiche Bytes
    pakete.paket_bauen(pid, m, n)
    assert _sha(z) == h1
    with zipfile.ZipFile(z) as zf:
        namen = zf.namelist()
        assert namen == sorted(namen, key=lambda s: (s != f"{m}_v{n}/paket.json", s.encode()))
        assert all(i.date_time == pakete.ZIP_ZEIT for i in zf.infolist())
        roh = zf.read(f"{m}_v{n}/paket.json").decode()
    pj = json.loads(roh)
    assert str(tmp_path) not in roh and "/home/" not in roh       # keine privaten Pfade
    assert pj["format"] == "knetomati-paket" and pj["format_version"] == 1 and pj["art"] == "lieferung"
    assert pj["programm"]["name"] == "Knet-O-MatI" and pj["programm"]["version"]
    assert pj["projekt"]["id"] == pid and pj["modell"]["id"] == m and pj["version"] == n
    assert pj["zeit"] == "2026-12-24T10:00:00+01:00"
    assert pj["detailstufen"] == [0, 1] and pj["varianten"] == ["jung"]
    assert {x["schema"]: x.get("format") for x in pj["beilagen"]} == {"zustaende": 1, "grundriss": 1}
    assert pj["zustaende"] == {"format": 1, "namen": ["intakt", "zerbrochen"]}
    assert pj["lizenz"]["art"] == "CC-BY" and pj["lizenz"]["urheber"] == "Anna"
    assert pj["credits"] and pj["credits"][0].startswith(f"{m} v{n}:")
    arten = {e["pfad"]: e["art"] for e in pj["dateien"]}
    assert arten["beilagen/rinde.png"] == "textur" and arten["vorschau/ansicht_0.png"] == "vorschau"
    lief = pakete.lieferung_pfad(pid, m, n)
    for e in pj["dateien"]:
        assert e["sha256"] == _sha(lief / e["pfad"]) and e["groesse"] == (lief / e["pfad"]).stat().st_size
    assert pakete.paket_pruefen(z)["ok"]
    assert lieferung.liste(pid)[0]["name"] == f"{m}_v{n}"          # ZIP stört die Lieferliste nicht


def test_einstellung_und_zuruecknehmen(tmp_path):
    pid, b, m, n = _lieferung(tmp_path, mit_allem=False)
    assert pakete.automatisch(pid) is True
    assert pakete.zip_pfad(pid, m, n).is_file()
    lieferung.zuruecknehmen(pid, b, m, n)
    assert not pakete.zip_pfad(pid, m, n).exists()               # ZIP verschwindet mit der Lieferung
    pakete.automatisch_setzen(pid, False)
    assert pakete.automatisch(pid) is False and projekte.lade(pid)["projekt"]["name"] == "P"
    versionen.manifest_aendern(projekte.version_pfad(pid, b, m, n), status="abgenommen")
    lieferung.bereitstellen(pid, b, m, n)
    assert not pakete.zip_pfad(pid, m, n).exists()
    # verwaistes ZIP (Lieferung von Hand gelöscht) räumt der Aufräumer weg
    (pakete.zip_pfad(pid, "weg", 3)).write_bytes(b"x")
    assert pakete.aufraeumen(pid) == ["weg_v3.zip"]


def test_export_einzeln_alle_sammel_und_pruefen(tmp_path):
    pid, b, m, n = _lieferung(tmp_path, versionen_zahl=2)          # turm_v1 und turm_v2
    _lieferung(tmp_path, name="Mauer", pid=pid, mit_allem=False)
    l = pakete.liste(pid)
    assert [(e["name"], e["neueste"], e["aktuell"]) for e in l] == [
        ("mauer_v1", True, True), ("turm_v1", False, True), ("turm_v2", True, True)]
    assert all("pfad" not in e for e in l)
    ziel = tmp_path / "export"
    r = pakete.pakete_exportieren(["turm_v1"], ziel, projekt=pid)
    assert [p.split("/")[-1] for p in r["dateien"]] == ["turm_v1.zip"] and (ziel / "turm_v1.zip").is_file()
    r = pakete.pakete_exportieren("alle", ziel / "alle", projekt=pid)
    assert r["pakete"] == ["mauer_v1", "turm_v2"]                  # neueste Version je Modell
    r = pakete.pakete_exportieren("alle", ziel, projekt=pid, sammel=True)
    s = ziel / f"{pid}_pakete.zip"
    assert r["dateien"] == [str(s)]
    h = _sha(s)
    pakete.pakete_exportieren("alle", ziel, projekt=pid, sammel=True)
    assert _sha(s) == h                                            # auch das Sammel-ZIP ist deterministisch
    with zipfile.ZipFile(s) as zf:
        g = json.loads(zf.read("paket.json"))
        assert g["art"] == "sammlung" and [p["ordner"] for p in g["pakete"]] == ["mauer_v1", "turm_v2"]
        assert "turm_v2/paket.json" in zf.namelist() and "turm_v2/modell_jung.glb" in zf.namelist()
    e = pakete.paket_pruefen(s)
    assert e["ok"] and e["art"] == "sammlung" and len(e["pakete"]) == 2
    with pytest.raises(ValueError):
        pakete.pakete_exportieren([], ziel, projekt=pid)


def test_pruefen_findet_fehler(tmp_path):
    pid, b, m, n = _lieferung(tmp_path)
    z = pakete.zip_pfad(pid, m, n)
    kaputt = tmp_path / "kaputt.zip"
    with zipfile.ZipFile(z) as alt, zipfile.ZipFile(kaputt, "w") as neu:
        for i in alt.infolist():
            daten = alt.read(i)
            if i.filename.endswith("modell_lod1.glb"):
                daten = daten + b"x"                              # verändert
            if i.filename.endswith("vorschau/ansicht_0.png"):
                continue                                          # fehlt
            neu.writestr(i, daten)
        neu.writestr(f"{m}_v{n}/fremd.txt", b"?")                 # nicht beschrieben
    e = pakete.paket_pruefen(kaputt)
    alle = " ".join(e["fehler"] + e["pakete"][0]["fehler"])
    assert not e["ok"]
    assert "Fehlt: vorschau/ansicht_0.png" in alle and "Prüfsumme stimmt nicht: modell_lod1.glb" in alle
    assert "fremd.txt" in alle and "pruefsummen.sha256 passt nicht zu modell_lod1.glb" in alle
    (tmp_path / "kein.zip").write_bytes(b"nix")
    assert pakete.paket_pruefen(tmp_path / "kein.zip")["fehler"] == ["Keine gültige ZIP-Datei"]
    assert not pakete.paket_pruefen(tmp_path / "gibtsnicht.zip")["ok"]


def test_mcp_pakete(tmp_path):
    pid, b, m, n = _lieferung(tmp_path, mit_allem=False)

    def ruf(werkzeug, **a):
        r = mcp_server.call_tool(werkzeug, a)
        assert not r.get("isError"), r
        return json.loads(r["content"][0]["text"])
    assert ruf("paket_bauen", projekt=pid, modell=m, version=n)["paket"] == f"{m}_v{n}.zip"
    assert ruf("paket_bauen", projekt=pid)[0]["paket"] == f"{m}_v{n}.zip"
    r = ruf("pakete_exportieren", projekt=pid, auswahl="alle", ziel_ordner=str(tmp_path / "ex"), sammel=True, name="alles")
    assert r["dateien"][0].endswith("alles.zip")
    assert ruf("paket_pruefen", zip=r["dateien"][0])["ok"]
    assert ruf("paket_pruefen", zip=f"{m}_v{n}.zip", projekt=pid)["ok"]
    assert mcp_server.call_tool("paket_bauen", {"projekt": pid, "modell": "gibtsnicht", "version": 1}).get("isError")


def test_projektansicht_paketkarte(fenster, ws):  # noqa: F811
    pid, b, m, n = _lieferung(ws, mit_allem=False)
    fenster.kontext.setze_projekt(pid)
    fenster.kontext.aktualisieren()
    pa = fenster.seiten["projekt"]
    k = pa.pakete
    assert k.rahmen.isVisibleTo(pa) and k.tab.rowCount() == 1 and k.b_export.isEnabled()
    assert k.tab.item(0, 3).text().startswith("✓") and k.auto.isChecked()
    k.tab.cellWidget(0, 0).setChecked(True)
    assert k.markierte() == [f"{m}_v{n}"]
    k.auto.setChecked(False)
    assert pakete.automatisch(pid) is False
    k.pruefen(str(pakete.zip_pfad(pid, m, n)))
    assert warte(lambda: "in Ordnung" in k.status.text(), 5)
    # Rechtsklick auf den Lieferungsordner bietet den Export an
    top = pa.baum.topLevelItem(0)
    lief = next(top.child(i) for i in range(top.childCount()) if top.child(i).text(0).endswith("lieferungen"))
    ordner = next(lief.child(i) for i in range(lief.childCount()) if lief.child(i).text(0).endswith(f"{m}_v{n}"))
    menue = pa.menue_fuer(ordner)
    texte = [a.text() for a in menue.actions()]
    assert any("Als Paket exportieren" in t for t in texte)


def test_3d_ansicht_paket_exportieren(fenster, ws, monkeypatch):  # noqa: F811
    from PySide6.QtWidgets import QFileDialog
    from tests.test_gui import _auswahl, _klick
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    assert not s.b_paket.isVisibleTo(s)
    s._abnehmen()
    warte(sek=0.2)
    assert s.b_paket.isVisibleTo(s) and pakete.zip_pfad(pid, m, n).is_file()
    ziel = ws / "export"
    ziel.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(ziel)))
    _klick(s.b_paket)
    assert warte(lambda: (ziel / f"{m}_v{n}.zip").is_file() and "Paket" in s.meldung.text(), 5)
    assert pakete.paket_pruefen(ziel / f"{m}_v{n}.zip")["ok"]
