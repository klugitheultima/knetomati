"""SV1: Zweite Verbindungsart „Spiel-Session“ (Lieferung als ZIP-Paket) neben dem Spielordner.

Eine Quelle für alle Anzeigen: ``projekte.spiel_verbindung``. Bei Session-Verbindung wird der Spielordner nie gelesen
und nirgends „kein Spielordner“ gemeldet. ``projekt.toml`` wird beim Setzen nur abschnittsweise geändert (Kommentare und
``[[konventionen…]]``-Listen bleiben)."""
from __future__ import annotations

import json
import tomllib

import pytest

from core.dienste import bestand, projekte
from tests.test_gui import _auswahl, fenster, warte, ws  # noqa: F401

TOML_MIT_KONVENTIONEN = """[projekt]
name = "Testprojekt"
engine = "dateien"

[einheiten]
laenge = "m"
oben = "+Y"

[budgets]

# Kommentar zu den Konventionen – muss stehen bleiben
[[konventionen.zustaende.regeln]]
id = "a"
extras = "a_only"
art = "schaden"

[[konventionen.zustaende.regeln]]
id = "b"
extras = "b_only"
verborgen = false
"""


def _projekt_mit_text(text: str) -> str:
    pid = projekte.anlegen("Testprojekt", "dateien")["id"]
    (projekte.projekt_pfad(pid) / "projekt.toml").write_text(text, encoding="utf-8")
    return pid


# ---------------------------------------------------------------------------------------------- Dienst
def test_keine_verbindung():
    pid = projekte.anlegen("P", "dateien")["id"]
    v = projekte.spiel_verbindung(pid)
    assert v["art"] == "keine" and not v["verbunden"] and v["schreibt_ins_spiel"] is False
    assert v["text"].startswith("⚪") and "mit keinem Spiel verbunden" in v["fertig_text"]
    assert v["lieferordner"].endswith("lieferungen")


def test_spielordner_rueckwaertskompatibel(tmp_path):
    ordner = tmp_path / "spiel"
    ordner.mkdir()
    pid = projekte.anlegen("P", "godot", spielordner=str(ordner))["id"]
    v = projekte.spiel_verbindung(pid)                  # nur [projekt] spielordner, kein [spiel]: = verbindung "ordner"
    assert v["art"] == "ordner" and v["verbunden"] and v["spielordner"] == str(ordner) and v["liest_spielordner"]
    assert v["text"].startswith("🟢 verbunden über Spielordner")


def test_session_setzen_und_lesen(tmp_path):
    pid = projekte.anlegen("P", "dateien")["id"]
    v = projekte.spiel_verbindung_setzen(pid, "session", "Testspiel", "sitzung:abc")
    assert v == projekte.spiel_verbindung(pid)
    assert v["art"] == "session" and v["verbunden"] and v["name"] == "Testspiel" and v["adresse"] == "sitzung:abc"
    assert v["lieferung"] == "pakete" and v["text"] == "🟢 verbunden über Spiel-Session – Lieferung als ZIP-Paket"
    assert "Wird als Paket für die Spiel-Session" in v["fertig_text"] and "Spielordner" not in v["fertig_text"]
    assert "fasst den Spielordner nicht an" in v["erklaerung"]
    sp = projekte.lade(pid)["spiel"]
    assert sp == {"verbindung": "session", "name": "Testspiel", "adresse": "sitzung:abc", "lieferung": "pakete"}
    # lösen
    v = projekte.spiel_verbindung_setzen(pid, "keine")
    assert v["art"] == "keine" and "spiel" not in projekte.lade(pid)
    with pytest.raises(ValueError):
        projekte.spiel_verbindung_setzen(pid, "brieftaube")


def test_session_liest_spielordner_nie(tmp_path):
    ordner = tmp_path / "spiel"
    ordner.mkdir()
    (ordner / "alt.glb").write_bytes(b"glTF")
    pid = projekte.anlegen("P", "dateien", spielordner=str(ordner))["id"]
    assert len(bestand.scannen(pid)) == 1
    v = projekte.spiel_verbindung_setzen(pid, "session", "S", "x")
    assert v["art"] == "session" and v["spielordner"] == "" and not v["liest_spielordner"]
    assert bestand.scannen(pid) == []                   # Session: Spielordner wird nicht angefasst
    projekte.spielordner_setzen(pid, ordner)            # zurück zum Ordner: Session-Eintrag wird zu „ordner“
    v = projekte.spiel_verbindung(pid)
    assert v["art"] == "ordner" and projekte.lade(pid)["spiel"]["verbindung"] == "ordner" and len(bestand.scannen(pid)) == 1


def test_toml_bleibt_erhalten():
    pid = _projekt_mit_text(TOML_MIT_KONVENTIONEN)
    pfad = projekte.projekt_pfad(pid) / "projekt.toml"
    vorher = tomllib.loads(TOML_MIT_KONVENTIONEN)
    projekte.spiel_verbindung_setzen(pid, "session", "Spiel A", "adr:1")
    text = pfad.read_text(encoding="utf-8")
    t = tomllib.loads(text)
    assert "# Kommentar zu den Konventionen – muss stehen bleiben" in text
    assert t["konventionen"] == vorher["konventionen"] and t["einheiten"] == vorher["einheiten"]
    assert text.index("[spiel]") < text.index("[einheiten]")          # neue Tabelle direkt hinter [projekt]
    projekte.spiel_verbindung_setzen(pid, "session", "Spiel B", "adr:2")   # ersetzen statt doppelt
    text2 = pfad.read_text(encoding="utf-8")
    assert text2.count("[spiel]") == 1 and tomllib.loads(text2)["spiel"]["name"] == "Spiel B"
    projekte.spiel_verbindung_setzen(pid, "keine")
    assert pfad.read_text(encoding="utf-8") == TOML_MIT_KONVENTIONEN   # wörtlich wie vorher


def test_spielordner_setzen_behaelt_kommentare(tmp_path):
    pid = _projekt_mit_text(TOML_MIT_KONVENTIONEN)
    ordner = tmp_path / "spiel"
    ordner.mkdir()
    projekte.spielordner_setzen(pid, ordner)
    text = (projekte.projekt_pfad(pid) / "projekt.toml").read_text(encoding="utf-8")
    assert "# Kommentar zu den Konventionen" in text and "[[konventionen.zustaende.regeln]]" in text
    assert tomllib.loads(text)["projekt"]["spielordner"] == str(ordner)


def test_unbekannte_art_gilt_als_keine():
    pid = _projekt_mit_text(TOML_MIT_KONVENTIONEN + '\n[spiel]\nverbindung = "rauchzeichen"\n')
    assert projekte.spiel_verbindung(pid)["art"] == "keine"


# ---------------------------------------------------------------------------------------------- MCP
def test_mcp_spiel_verbindung():
    import mcp_server
    pid = projekte.anlegen("P", "dateien")["id"]
    projekte.spiel_verbindung_setzen(pid, "session", "Testspiel", "sitzung:abc")
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "spiel_verbindung", "arguments": {"projekt": pid}}})["result"]
    d = json.loads(r["content"][0]["text"])
    assert d["art"] == "session" and d["adresse"] == "sitzung:abc" and d["name"] == "Testspiel" and d["verbunden"]
    namen = {t["name"] for t in mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]}
    assert "spiel_verbindung" in namen


# ---------------------------------------------------------------------------------------------- Oberfläche
def test_projektseite_session(fenster, ws, monkeypatch):  # noqa: F811
    from PySide6.QtGui import QDesktopServices
    p = projekte.anlegen("Schnelltests", "dateien")
    fenster.kontext.setze_projekt(p["id"])
    fenster.kontext.aktualisieren()
    pa = fenster.seiten["projekt"]
    karte = pa.verbindung.itemAt(0).widget()
    assert pa.verbindung.count() == 1 and "Kein Spielprojekt verbunden" in karte.titel.text()
    pa.art_wahl.setCurrentIndex(pa.art_wahl.findData("session"))
    assert pa.s_name.isVisibleTo(pa) and pa.s_adresse.isVisibleTo(pa)
    pa.s_name.setText("Testspiel")
    pa.s_adresse.setText("sitzung:abc")
    assert pa._session_speichern()
    v = projekte.spiel_verbindung(p["id"])
    assert v["art"] == "session" and v["adresse"] == "sitzung:abc"
    karte = pa.verbindung.itemAt(0).widget()
    assert "Verbunden" in karte.titel.text()
    assert pa.verbindung_status.text() == "🟢 verbunden über Spiel-Session – Lieferung als ZIP-Paket"
    assert pa.art_wahl.currentData() == "session" and pa.s_name.text() == "Testspiel"
    assert "fasst den Spielordner nicht an" in pa.einleitung.text() and "keinem Spiel" not in pa.einleitung.text()
    assert not pa.bestand_karte.isVisibleTo(pa)
    geoeffnet = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: geoeffnet.append(url.toLocalFile()) or True))
    pa.b_lieferordner.click()
    assert geoeffnet and geoeffnet[-1].endswith("lieferungen")
    assert pa._verbindung_loesen()
    assert projekte.spiel_verbindung(p["id"])["art"] == "keine"
    assert "Kein Spielprojekt verbunden" in pa.verbindung.itemAt(0).widget().titel.text()


def test_fertig_bereich_session_ohne_warnung(fenster, ws):  # noqa: F811
    pid, b, m, n, vd = _auswahl(fenster, ws)
    projekte.spiel_verbindung_setzen(pid, "session", "Testspiel", "sitzung:abc")
    fenster.kontext.aktualisieren()
    fenster.kontext.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    s._abnehmen()
    warte(sek=0.2)
    assert s.box_fertig.isVisibleTo(s)
    t = s.fertig_text.text()
    assert "Wird als Paket für die Spiel-Session" in t and "keinen Spielordner" not in t and "keinem Spiel" not in t


def test_keine_namen_im_code():
    """Keine Spiel-/Projektnamen oder Sitzungs-IDs im neuen Code (Prüfmuster ohne die Namen selbst)."""
    import re
    from pathlib import Path
    wurzel = Path(__file__).resolve().parents[1]
    dateien = [wurzel / "core/dienste/projekte.py", wurzel / "app/ui/ansicht_projekt.py", Path(__file__)]
    uuid = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
    jahreszahl_als_name = re.compile(r"\b(19|20)\d\d\b")
    for p in dateien:
        text = p.read_text(encoding="utf-8")
        assert not uuid.search(text), p
        assert not jahreszahl_als_name.search(text), p
        assert all("/" + w + "/" not in text for w in ("home", "media")), p
