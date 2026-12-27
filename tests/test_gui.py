"""GUI-Tests (offscreen). Setzt KNETOMATI_WERKSTATT immer auf ein tmp-Verzeichnis; Motor ist eine Attrappe."""

from __future__ import annotations

import json
import os
import shutil
import struct
import sys
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

from app.ansicht3d import vorbereiten  # noqa: E402

vorbereiten()

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])
from app import theme  # noqa: E402

_app.setStyleSheet(theme.qss())


# ---------------------------------------------------------------- Hilfen
def warte(bedingung=None, sek=10.0):
    """Ereignisschleife laufen lassen, bis bedingung() wahr ist (oder Zeit um)."""
    ende = time.time() + sek
    while time.time() < ende:
        loop = QEventLoop()
        QTimer.singleShot(40, loop.quit)
        loop.exec()
        if bedingung is not None and bedingung():
            return True
    return bedingung is None


def glb_wuerfel(pfad: Path):
    """Schreibt einen kleinen GLB-Würfel (12 Dreiecke)."""
    v = [(-.5, 0, -.5), (.5, 0, -.5), (.5, 1, -.5), (-.5, 1, -.5), (-.5, 0, .5), (.5, 0, .5), (.5, 1, .5), (-.5, 1, .5)]
    idx = [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 3, 7, 6, 3, 6, 2, 1, 2, 6, 1, 6, 5, 0, 4, 7, 0, 7, 3]
    pos = b"".join(struct.pack("<3f", *p) for p in v)
    ib = b"".join(struct.pack("<H", i) for i in idx)
    ib += b"\0" * (-len(ib) % 4)
    bin_ = pos + ib
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
         "materials": [{"name": "Material_0"}],
         "buffers": [{"byteLength": len(bin_)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
                         {"buffer": 0, "byteOffset": len(pos), "byteLength": len(ib)}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3", "min": [-.5, 0, -.5], "max": [.5, 1, .5]},
                       {"bufferView": 1, "componentType": 5123, "count": len(idx), "type": "SCALAR"}]}
    jb = json.dumps(j).encode()
    jb += b" " * (-len(jb) % 4)
    gesamt = 12 + 8 + len(jb) + 8 + len(bin_)
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, gesamt) + struct.pack("<I4s", len(jb), b"JSON") + jb
                     + struct.pack("<I4s", len(bin_), b"BIN\0") + bin_)


def png(pfad: Path, farbe="#c08040"):
    img = QImage(200, 160, QImage.Format_RGB32)
    img.fill(QColor(farbe))
    img.save(str(pfad))
    return pfad


class FakeWarteschlange:
    """Attrappe des Motors: erzeugt nach kurzer Zeit eine Version mit Würfel-GLB."""

    def __init__(self, beobachter):
        self.beobachter = beobachter
        self.jobs = {}
        self.comfy = None

    def einreihen(self, art, daten):
        jid = f"fake-{len(self.jobs) + 1}"
        job = {"id": jid, "art": art, "daten": daten, "status": "wartend", "meldung": "Wartet …", "anteil": 0.0}
        self.jobs[jid] = job
        self.beobachter({"typ": "job", "job": dict(job)})
        threading.Thread(target=self._lauf, args=(job,), daemon=True).start()
        return jid

    def _lauf(self, job):
        from core.dienste import auftraege, projekte, versionen
        d = job["daten"]
        time.sleep(0.15)
        job.update(status="laeuft", meldung="Knete …", anteil=0.5)
        self.beobachter({"typ": "job", "job": dict(job)})
        time.sleep(0.15)
        if job["art"] == "kneten":
            n, vd = projekte.neue_version(d["projekt"], d["bereich"], d["modell"])
            glb_wuerfel(vd / "modell.glb")
            (vd / "vorschau").mkdir(exist_ok=True)
            png(vd / "vorschau" / "ansicht_0.png")
            versionen.manifest_schreiben(vd, {"modell": d["modell"], "version": n, "quelle": "ki", "dreiecke": 12,
                                              "masse_m": [1, 1, 1], "materialien": ["Material_0"],
                                              "parameter": {"aufloesung": d["aufloesung"], "dauer_s": 1.0},
                                              "lizenz": {"art": "eigen", "hinweise": []}, "status": "abnahme"})
            if d.get("auftrag"):
                auftraege.status_setzen(d["projekt"], d["auftrag"], "abnahme", "fertig")
            job["ergebnis"] = {"version": n, "pfad": str(vd)}
        job.update(status="fertig", meldung="Fertig", anteil=1.0)
        self.beobachter({"typ": "job", "job": dict(job)})

    def liste(self):
        return list(self.jobs.values())

    def beenden(self):
        pass


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path / "werkstatt"))
    (tmp_path / "werkstatt").mkdir(exist_ok=True)
    return tmp_path


@pytest.fixture
def fenster(ws):
    from app.hauptfenster import Hauptfenster
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    f.resize(1500, 900)
    f.show()
    warte(sek=0.3)
    yield f
    f.close()
    f.deleteLater()
    warte(sek=0.2)


def modell_mit_version(ws, name="Axt"):
    """Legt Projekt/Bereich/Modell/Version über den Kern an."""
    from core.dienste import auftraege, projekte, versionen
    p = projekte.anlegen("Testprojekt", "godot")
    b = projekte.bereich_anlegen(p["id"], "Tests")
    m = projekte.modell_anlegen(p["id"], b, name)
    n, vd = projekte.neue_version(p["id"], b, m)
    glb_wuerfel(vd / "modell.glb")
    (vd / "vorschau").mkdir(exist_ok=True)
    png(vd / "vorschau" / "ansicht_0.png")
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "dreiecke": 12, "masse_m": [1, 1, 1],
                                      "materialien": ["Material_0"], "parameter": {"aufloesung": 1536},
                                      "lizenz": {"art": "eigen", "hinweise": []}, "status": "abnahme"})
    return p["id"], b, m, n, vd


# ---------------------------------------------------------------- Tests
def test_start_leer_zeigt_schnellstart(fenster):
    assert fenster.aktuelle_ansicht() == "werkstatt"
    assert fenster.kontext.projekt == ""
    assert fenster.seiten["werkstatt"].currentIndex() == 0          # Schnellstart
    assert fenster.seiten["werkstatt"].schnell.kneten.text().endswith("Kneten!")


def test_alle_ansichten_ohne_projekt(fenster):
    for key in fenster.seiten:
        fenster.zeige(key)
        warte(sek=0.1)
        assert fenster.aktuelle_ansicht() == key


def tor_vor_jobs(fenster) -> threading.Event:
    """Hält die Jobs der Attrappe an, bis das Tor offen ist (``.set()``). So hängen Tests nicht davon ab, dass sie
    einen Zwischenstand bei hoher CPU-Last innerhalb weniger Zehntelsekunden sehen. Das Programm bleibt unverändert."""
    wsl = fenster.kontext.warteschlange
    tor = threading.Event()
    lauf = wsl._lauf

    def gebremst(job):
        tor.wait(60)
        lauf(job)
    wsl._lauf = gebremst
    return tor


def test_schnellstart_ende_zu_ende(fenster, ws):
    from core.dienste import auftraege, projekte
    bild = png(ws / "wikinger_axt.png")
    s = fenster.seiten["werkstatt"].schnell
    s.setze_bild(bild)
    s.text.setPlainText("Wikinger-Axt mit Wolfskopf")
    tor = tor_vor_jobs(fenster)
    s.kneten.click()
    # Projekt/Bereich/Modell/Auftrag sind sofort da
    assert [p["name"] for p in projekte.liste()] == ["Schnelltests"]
    pid = projekte.liste()[0]["id"]
    a = auftraege.liste(pid)
    assert len(a) == 1 and a[0]["weg"] == "ki" and a[0]["beschreibung"] == "Wikinger-Axt mit Wolfskopf"
    assert a[0]["status"] == "in_arbeit"
    # Fortschritt sichtbar (der Job wartet am Tor, bis das geprüft ist)
    assert warte(lambda: fenster.f_balken.isVisible() or fenster.f_job.text() != "nichts in Arbeit", 30)
    tor.set()
    # danach automatisch zur 3D-Ansicht mit Ergebnis
    assert warte(lambda: fenster.aktuelle_ansicht() == "ansicht", 60)
    k = fenster.kontext
    assert k.modell and k.version == 1
    assert (k.version_dir() / "modell.glb").is_file()
    assert "Wikinger" in fenster.seiten["ansicht"].titel.text() or "v1" in fenster.seiten["ansicht"].titel.text()
    fenster.grab().save("/tmp/knetomati_test_ansicht_nach_kneten.png")


def test_automatische_abholung(fenster, ws):
    """Ein per Kern (wie MCP) angelegter freigegebener KI-Auftrag wird vom offenen Programm selbst gestartet."""
    from core.dienste import auftraege, projekte, schnell
    bild = png(ws / "baum.png")
    info = schnell.schnell_auftrag(bild, "Kiefer, stilisiert")
    assert auftraege.lade(info["projekt"], info["auftrag"])["status"] == "freigegeben"
    fenster._abholen()
    assert auftraege.lade(info["projekt"], info["auftrag"])["status"] in ("in_arbeit", "abnahme")
    assert any(j["art"] == "kneten" for j in fenster.kontext.warteschlange.liste())
    fenster._abholen()                                  # nicht doppelt
    assert len(fenster.kontext.warteschlange.liste()) == 1
    assert warte(lambda: auftraege.lade(info["projekt"], info["auftrag"])["status"] == "abnahme", 10)


def test_abholung_ignoriert_auftrag_ohne_bild(fenster):
    from core.dienste import auftraege, projekte
    p = projekte.anlegen("Leer", "dateien")
    a = auftraege.anlegen(p["id"], {"titel": "Ohne Bild", "weg": "ki", "beschreibung": "x"})
    auftraege.status_setzen(p["id"], a["id"], "freigegeben")
    fenster._abholen()
    assert not fenster.kontext.warteschlange.liste()
    assert auftraege.lade(p["id"], a["id"])["status"] == "freigegeben"


def test_werkstatt_speichert_sofort(fenster, ws):
    """Markierungen, Einstellungen und Anweisung liegen nach kurzer Zeit als Dateien vor."""
    from core.dienste import import_dateien, projekte
    pid, b, m, n, vd = modell_mit_version(ws)
    import_dateien.importieren(pid, b, m, png(ws / "eingabe.png"), "ki_eingabe")
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("werkstatt")
    wb = fenster.seiten["werkstatt"].werkbank
    assert fenster.seiten["werkstatt"].currentIndex() == 1
    assert warte(lambda: wb.canvas.hat_bild(), 3)
    wb.canvas.markierungen.append({"rect": [20, 16, 40, 32], "text": "Augen gelb"})
    wb.canvas.auswahl = 0
    wb.canvas.geaendert.emit()
    wb.beschr.setPlainText("Axt mit Wolfskopf")
    wb.varianten.setValue(2)
    quelle = projekte.modell_pfad(pid, b, m) / "quellen" / "eingabe.png.markierungen.json"
    assert warte(quelle.is_file, 3)
    d = json.loads(quelle.read_text(encoding="utf-8"))
    assert d[0]["nr"] == 1 and d[0]["form"] == "kreis" and d[0]["text"] == "Augen gelb"
    assert 0 < d[0]["x"] < 1 and 0 < d[0]["b"] < 1 and d[0]["erstellt"]
    assert warte(lambda: projekte.modell_lade(pid, b, m).get("anweisung") == "Axt mit Wolfskopf", 3)
    e = projekte.modell_lade(pid, b, m)["einstellungen"]
    assert e["varianten"] == 2 and e["weg"] == "ki" and e["aufloesung"] == 1024 and "max_dreiecke" in e and "textur" in e


def test_an_ki_uebergeben(fenster, ws):
    from core.dienste import auftraege, import_dateien, projekte
    pid, b, m, n, vd = modell_mit_version(ws)
    import_dateien.importieren(pid, b, m, png(ws / "e.png"), "ki_eingabe")
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, n)
    wb = fenster.seiten["werkstatt"].werkbank
    wb.beschr.setPlainText("Bitte Griff dünner")
    wb._uebergeben()
    a = auftraege.liste(pid)
    assert len(a) == 1 and a[0]["status"] == "eingang" and a[0]["weg"] == "ki" and a[0]["absender"] == "timo"
    assert a[0]["beschreibung"] == "Bitte Griff dünner"
    assert projekte.modell_lade(pid, b, m)["status"] == "vorbereitet"
    assert a[0]["id"] in wb.uebergabe_hinweis.text() and "Prüf den Auftrag" in wb.uebergabe_hinweis.text()
    fenster._abholen()                                   # keine automatische Abholung
    assert not fenster.kontext.warteschlange.liste()


def test_neuer_auftrag_dialog_mit_massen(fenster, ws):
    from app.ui.dialoge import NeuerAuftragDialog, parse_wert
    from core.dienste import auftraege, projekte
    assert parse_wert("8–12") == (8.0, 12.0, True) and parse_wert("0,9") == (0.9, None, False)
    p = projekte.anlegen("Spiel", "godot")
    fenster.kontext.setze_projekt(p["id"])
    d = NeuerAuftragDialog(fenster, fenster.kontext)
    d.titel.setText("Baum Kiefer")
    d.was.setPlainText("Kiefer, 8–12 m")
    d.bereich.setEditText("Umgebung")
    d.zeilen[0].wert.setText("8–12")
    d._anlegen()
    a = auftraege.liste(p["id"])[0]
    assert a["titel"] == "Baum Kiefer" and a["masse"][0]["art"] == "bereich" and a["masse"][0]["wert2"] == 12.0
    assert a["status"] == "eingang" and a["bereich"] == "umgebung"


def test_feedback_dialog(fenster):
    from app.ui.dialoge import FeedbackDialog
    from core.dienste import feedback
    d = FeedbackDialog(fenster, fenster.kontext)
    assert d._png and d._png[:4] == b"\x89PNG"                  # Bildschirmfoto per grab()
    d.text.setPlainText("Knopf ist zu klein")
    d._senden()
    eintraege = feedback.liste()
    assert len(eintraege) == 1
    assert "zu klein" in feedback.holen(eintraege[0]["id"])["text"]


def test_import_dialog(fenster, ws):
    from app.ui.dialoge import ImportDialog
    from core.dienste import projekte
    p = projekte.anlegen("Imp", "dateien")
    b = projekte.bereich_anlegen(p["id"], "Umgebung")
    projekte.modell_anlegen(p["id"], b, "Baum")
    fenster.kontext.setze_projekt(p["id"])
    d = ImportDialog(fenster, fenster.kontext, [str(png(ws / "wald.png")), str(ws / "halter.stl")])
    (ws / "halter.stl").write_bytes(b"solid x\nendsolid x\n")
    assert d.tab.cellWidget(1, 2).currentText() == "mm"          # STL: Einheit mm vorgeschlagen
    d.c_mod.setCurrentIndex(0)
    d._los()
    assert warte(lambda: not d.isVisible() or "Probleme" in d.status.text() or d.result() == 1, 5)
    q = projekte.modell_pfad(p["id"], b, "baum") / "quellen"
    assert (q / "wald.png").is_file() and (q / "halter.stl").is_file()


def _auswahl(fenster, ws, **kw):
    pid, b, m, n, vd = modell_mit_version(ws, **kw)
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, n)
    return pid, b, m, n, vd


def test_abnehmen_nur_in_der_gui(fenster, ws):
    """Ohne offene Wünsche: ein Klick nimmt ab und stellt bereit; danach erscheinen Speichern/Ordner/Zurücknehmen."""
    from core.dienste import lieferung, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    assert s.box_offen.isVisibleTo(s) and not s.box_fertig.isVisibleTo(s)
    assert set(s.kacheln) == {"modell", "wuensche", "anpassen"} and s.entscheid_karte.isVisibleTo(s)   # vier Bereiche rechts
    s._abnehmen()
    assert lieferung.liste(pid) and versionen.manifest_lesen(vd)["status"] == "abgenommen"
    assert s.box_fertig.isVisibleTo(s) and not s.box_offen.isVisibleTo(s)
    assert "Abgenommen" in s.status_hinweis.text() and s.meldung.text().startswith("Abgenommen")


def test_abnehmen_mit_offenen_wuenschen_fragt_nach(fenster, ws, monkeypatch):
    from core.dienste import lieferung, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    versionen.markierung_hinzu(vd, "Griff dünner", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    versionen.markierung_hinzu(vd, "Kante runder", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    versionen.markierung_erledigt(vd, 2, True)
    s = fenster.seiten["ansicht"]
    s.neu()
    fragen = []
    antwort = {"ja": False}
    monkeypatch.setattr(s, "_bestaetigen", lambda titel, text, ja, nein="Abbrechen": fragen.append(text) or antwort["ja"])
    s._abnehmen()                                         # Nein -> nichts passiert
    assert fragen == ["Du hast noch 1 offenen Wunsch. Trotzdem abnehmen?"]
    assert versionen.manifest_lesen(vd)["status"] == "abnahme" and not lieferung.liste(pid)
    s.anmerkung.setPlainText("Farbe dunkler")             # freie Anmerkung zählt als offener Wunsch
    s._abnehmen()
    assert fragen[1].startswith("Du hast noch 2 offene Wünsche")
    antwort["ja"] = True
    s._abnehmen()                                         # Ja -> abgenommen
    assert versionen.manifest_lesen(vd)["status"] == "abgenommen" and lieferung.liste(pid)


def test_abnahme_zuruecknehmen(fenster, ws, monkeypatch):
    from core.dienste import auftraege, lieferung, projekte, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    a = auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m, "weg": "ki"})
    auftraege.status_setzen(pid, a["id"], "abnahme")
    s = fenster.seiten["ansicht"]
    s._abnehmen()
    assert auftraege.lade(pid, a["id"])["status"] == "bereitgestellt"
    monkeypatch.setattr(s, "_bestaetigen", lambda *x, **y: True)
    s._zuruecknehmen()
    assert versionen.manifest_lesen(vd)["status"] == "abnahme" and not lieferung.liste(pid)
    assert auftraege.lade(pid, a["id"])["status"] == "abnahme" and projekte.modell_lade(pid, b, m)["status"] == "abnahme"
    assert s.box_offen.isVisibleTo(s) and not s.box_fertig.isVisibleTo(s)


def test_nachbessern_per_ki_und_verwerfen(fenster, ws, monkeypatch):
    from core.dienste import auftraege, projekte, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    s = fenster.seiten["ansicht"]
    s._ki_beauftragen()                                   # ohne Wünsche: nichts passiert
    assert versionen.manifest_lesen(vd)["status"] == "abnahme" and "Schreib erst auf" in s.meldung.text()
    s.anmerkung.setPlainText("Griff dünner")
    s._ki_beauftragen()
    assert versionen.manifest_lesen(vd)["status"] == "zurueck" and versionen.manifest_lesen(vd)["anmerkung"] == "Griff dünner"
    a = auftraege.liste(pid)
    assert len(a) == 1 and a[0]["status"] == "eingang" and "Griff dünner" in a[0]["beschreibung"]
    monkeypatch.setattr(s, "_bestaetigen", lambda *x, **y: True)
    s._verwerfen()
    assert projekte.modell_lade(pid, b, m)["status"] == "verworfen" and s.box_verworfen.isVisibleTo(s)
    s._wieder_aufnehmen()
    assert projekte.modell_lade(pid, b, m)["status"] == "abnahme"


def test_bereitgestellt_ki_auftrag_statuskarte_und_notiz(fenster, ws, monkeypatch):
    """KI-Auftrag: nach dem Abnehmen klare Statuskarte, Übergabe-Notiz, Speichern nur als Nebenknopf, Ordner = Lieferung."""
    from PySide6.QtGui import QDesktopServices, QGuiApplication
    from core.dienste import auftraege, projekte, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m, "weg": "ki", "absender": "claude", "beschreibung": "eine Axt"})
    # zweite Version mit Nachbesserung, damit die Notiz Änderungen zeigt
    versionen.manifest_aendern(vd, anmerkung="Griff dünner")
    n2, vd2 = projekte.neue_version(pid, b, m)
    glb_wuerfel(vd2 / "modell.glb")
    versionen.manifest_schreiben(vd2, {"modell": m, "version": n2, "quelle": "ki", "dreiecke": 12, "masse_m": [2, 1, 1],
                                       "materialien": ["Holz"], "parameter": {}, "lizenz": {"art": "eigen", "hinweise": []},
                                       "status": "abnahme", "basis_version": n, "nachbessern_arten": ["form"]})
    fenster.kontext.aktualisieren()
    fenster.kontext.waehle(b, m, n2)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    s._abnehmen()
    warte(sek=0.2)
    ziel = projekte.projekt_pfad(pid) / "lieferungen" / f"{m}_v{n2}"
    assert ziel.is_dir() and s.box_fertig.isVisibleTo(s)
    assert s.liefer_karte.isVisibleTo(s)
    assert s.liefer_karte.text() == (f"✓ Bereitgestellt als {m}_v{n2} – liegt in den Lieferungen des Projekts. "
                                     "Die anfragende KI (claude) kann es dort abholen.")
    assert not s.b_speichern.isVisibleTo(s) and s.b_speichern_neben.isVisibleTo(s) and s.b_notiz.isVisibleTo(s)
    assert "nichts selbst speichern" in s.fertig_text.text()
    _klick(s.b_notiz)
    notiz = QGuiApplication.clipboard().text()
    assert f"Pfad: {ziel}" in notiz and f"Version v{n2}" in notiz and "12 Dreiecke" in notiz and "Holz" in notiz
    assert "Wunsch zu v1: Griff dünner" in notiz and "Maße" in notiz and "(von claude)" in notiz
    geoeffnet = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: geoeffnet.append(url.toLocalFile()) or True))
    _klick(s.b_ordner)
    assert geoeffnet == [str(ziel)]


def test_bereitgestellt_eigener_auftrag_speichern_bleibt_hauptknopf(fenster, ws):
    from core.dienste import auftraege
    pid, b, m, n, vd = _auswahl(fenster, ws)
    auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m, "weg": "ki", "absender": "timo", "beschreibung": "eine Axt"})
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s._abnehmen()
    warte(sek=0.2)
    assert s.liefer_karte.isVisibleTo(s) and "anfragende KI" not in s.liefer_karte.text()
    assert s.b_speichern.isVisibleTo(s) and not s.b_speichern_neben.isVisibleTo(s)


def test_speichern_unter_kopiert_glb(fenster, ws, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    pid, b, m, n, vd = _auswahl(fenster, ws)
    s = fenster.seiten["ansicht"]
    s._abnehmen()
    ziel = ws / "ausgabe" / "meine_axt.glb"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(ziel), "")))
    s._speichern_unter()
    assert ziel.is_file() and ziel.read_bytes() == (vd / "modell.glb").read_bytes()
    assert s._letzter_ordner == ziel.parent and "Gespeichert" in s.meldung.text()
    s._speichere_nach(ws / "ohne_endung")                 # Endung wird ergänzt
    assert (ws / "ohne_endung.glb").is_file()


def test_entscheiden_zeigt_wartende_und_oeffnet_3d(fenster, ws):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from core.dienste import versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    warte(sek=0.2)
    assert not e.leer.isVisibleTo(e) and len(e._kacheln) == 1 and e._kacheln[0].version["modell"] == m
    assert e.b_alle.isVisibleTo(e) and e.warte.isVisibleTo(e)
    assert fenster.nav["abnahme"].zahl == 1 and fenster.nav["abnahme"].titel == "Entscheiden"
    assert e.fortschritt_text.text() == "0 von 1 entschieden"
    fenster.kontext.waehle("", "", None)
    k = e._kacheln[0]
    QTest.mouseDClick(k, Qt.LeftButton, pos=k.rect().center())         # echter Doppelklick irgendwo auf die Kachel
    assert fenster.aktuelle_ansicht() == "ansicht" and fenster.kontext.modell == m and fenster.kontext.version == n
    versionen.manifest_aendern(vd, status="abgenommen")
    fenster.kontext.aktualisieren()
    fenster.zeige("abnahme")                               # AB1: versteckt baut „Entscheiden“ erst beim Zeigen neu
    assert e.leer.isVisibleTo(e) and not e._kacheln and not e.b_alle.isVisibleTo(e)   # jetzt unter „Schon entschieden“
    assert e.fortschritt_text.text() == "1 von 1 entschieden" and e.leer.titel.text() == "✓ Alles entschieden · 1 von 1"

def _auftrag_anlegen(pid, b, m, status="eingang"):
    from core.dienste import auftraege
    a = auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m, "weg": "ki"})
    if status != "eingang":
        auftraege.status_setzen(pid, a["id"], status)
    return a["id"]


def test_auftraege_verschieben_per_ziehen_und_menue(fenster, ws):
    from PySide6.QtCore import QMimeData, QPointF, Qt
    from PySide6.QtGui import QDropEvent
    from app.ui.ansicht_auftraege import MIME
    from core.dienste import auftraege, lieferung, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    aid = _auftrag_anlegen(pid, b, m, "abnahme")
    fenster.kontext.aktualisieren()
    av = fenster.seiten["auftraege"]
    assert aid in av._karten and av._karten[aid].parent() is not None
    # echter Drop-Ereignis-Weg: „Wartet auf dich“ → „Freigegeben“ ist nicht erlaubt (nimmt nicht an) …
    md = QMimeData()
    md.setData(MIME, f"{aid}\nabnahme".encode())
    av.spaltenwidgets[2].dropEvent(QDropEvent(QPointF(10, 10), Qt.MoveAction, md, Qt.LeftButton, Qt.NoModifier))
    warte(sek=0.2)
    assert auftraege.lade(pid, aid)["status"] == "abnahme"
    # … „Wartet auf dich“ → „Bei der KI“ (nachbessern) schon
    av.spaltenwidgets[1].dropEvent(QDropEvent(QPointF(10, 10), Qt.MoveAction, md, Qt.LeftButton, Qt.NoModifier))
    assert warte(lambda: auftraege.lade(pid, aid)["status"] == "zurueck", 2)
    av.setze_status(aid, "freigegeben")
    assert auftraege.lade(pid, aid)["status"] == "freigegeben"
    # Menü-Weg: „Zurück zur Bearbeitung“
    av.setze_status(aid, "zurueck")
    assert auftraege.lade(pid, aid)["status"] == "zurueck"
    # „In Arbeit“ lässt sich nicht als Ziel wählen
    assert av.verschiebe(aid, "in_arbeit") is False and auftraege.lade(pid, aid)["status"] == "zurueck"
    # nach „Bereitgestellt“ nur, wenn abgenommen
    assert av.verschiebe(aid, "bereitgestellt") is False
    versionen.manifest_aendern(vd, status="abgenommen")
    assert av.verschiebe(aid, "bereitgestellt") is True
    assert auftraege.lade(pid, aid)["status"] == "bereitgestellt" and lieferung.liste(pid)
    # zurückschieben nimmt die Abnahme mit zurück
    assert av.verschiebe(aid, "eingang") is True
    assert auftraege.lade(pid, aid)["status"] == "eingang" and not lieferung.liste(pid)
    assert versionen.manifest_lesen(vd)["status"] == "abnahme"
    assert av.spaltenwidgets[0].zahl.text() == "1" and av.d_ansehen.isVisibleTo(av)


def test_auftraege_spalte_bei_der_ki(fenster, ws):
    import os
    from app.ui.ansicht_auftraege import SPALTEN, STATUS_NAME
    from core.dienste import auftraege
    pid, b, m, n, vd = _auswahl(fenster, ws)
    assert [s[0] for s in SPALTEN][:3] == ["Eingang", "Bei der KI", "Freigegeben"] and STATUS_NAME["zurueck"] == "Bei der KI"
    a1 = _auftrag_anlegen(pid, b, m, "eingang")
    a2 = _auftrag_anlegen(pid, b, m, "zurueck")
    fenster.kontext.aktualisieren()
    av = fenster.seiten["auftraege"]
    assert av.spaltenwidgets[0].zahl.text() == "1" and av.spaltenwidgets[1].zahl.text() == "1"
    assert a2 in av._karten and av._karten[a2] in av.spaltenwidgets[1].findChildren(type(av._karten[a2]))
    av._waehle(av._auftrag(a2))
    assert av.d_freigeben.isEnabled()
    # Ablegen: Bei der KI setzt zurueck, Eingang setzt eingang
    assert av.verschiebe(a1, "zurueck") and auftraege.lade(pid, a1)["status"] == "zurueck"
    assert av.verschiebe(a1, "eingang") and auftraege.lade(pid, a1)["status"] == "eingang"
    # Änderung von außen (Datei) wird vom Wächter bemerkt
    fenster.zeige("auftraege")
    av._pruefe_aussen()
    auftraege.status_setzen(pid, a1, "zurueck", "von der KI")
    p = auftraege._finde(pid, a1) / "auftrag.json"
    os.utime(p, ns=(p.stat().st_atime_ns, p.stat().st_mtime_ns + 5_000_000_000))
    av._pruefe_aussen()
    assert av.spaltenwidgets[1].zahl.text() == "2"


def test_auftraege_ergebnis_ansehen_knopf(fenster, ws):
    pid, b, m, n, vd = _auswahl(fenster, ws)
    aid = _auftrag_anlegen(pid, b, m, "abnahme")
    fenster.kontext.aktualisieren()
    fenster.zeige("auftraege")
    av = fenster.seiten["auftraege"]
    av._waehle(av._auftrag(aid))
    fenster.kontext.waehle("", "", None)
    av.d_ansehen.click()
    assert fenster.aktuelle_ansicht() == "ansicht" and fenster.kontext.modell == m and fenster.kontext.version == n


def test_projekt_spielordner_verbinden(fenster, ws):
    from core.dienste import projekte
    p = projekte.anlegen("Schnelltests", "dateien")
    fenster.kontext.setze_projekt(p["id"])
    fenster.kontext.aktualisieren()
    pa = fenster.seiten["projekt"]
    assert not pa.bestand_karte.isVisibleTo(pa)                   # ohne Spielordner kein „Bestand übernehmen“
    assert pa.verbindung.count() == 1 and "Kein Spielprojekt verbunden" in pa.verbindung.itemAt(0).widget().titel.text()
    spiel = ws / "meinspiel"
    spiel.mkdir()
    (spiel / "baum.glb").write_bytes(b"glTF")
    assert pa._spielordner_setzen(spiel)
    assert projekte.lade(p["id"])["projekt"]["spielordner"] == str(spiel)
    assert pa.bestand_karte.isVisibleTo(pa)
    pa._spielordner_loesen()
    assert "spielordner" not in projekte.lade(p["id"])["projekt"] and not pa.bestand_karte.isVisibleTo(pa)
    assert pa.baum.topLevelItemCount() == 1 and pa.baum.topLevelItem(0).childCount() >= 4   # echter Baum


def test_3d_ansicht_laedt_und_markiert(fenster, ws):
    """WebGL: GLB laden, Markier-Modus, Klick -> Signal mit Punkt + Kamera, Markierung wird gespeichert."""
    from core.dienste import versionen
    pid, b, m, n, vd = modell_mit_version(ws)
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    seite = fenster.seiten["ansicht"]
    a3 = seite.ansicht
    assert warte(lambda: a3.hat_webgl() is not None, 15)
    if not a3.hat_webgl():
        pytest.skip("WebGL nicht verfügbar – Vorschau-Fallback aktiv")
    geladen = []
    a3.geladen.connect(geladen.append)
    seite.neu()
    assert warte(lambda: geladen, 10) and geladen[0] == 12
    seite.b_markieren.setChecked(True)
    treffer = []
    a3.markiert.connect(lambda p, kam: treffer.append((p, kam)))
    js = ("(()=>{const c=document.querySelector('canvas');const r=c.getBoundingClientRect();"
          "const o={clientX:r.left+r.width/2,clientY:r.top+r.height/2,button:0,bubbles:true,pointerId:1};"
          "c.dispatchEvent(new PointerEvent('pointerdown',o));c.dispatchEvent(new PointerEvent('pointerup',o));})()")
    a3.view().page().runJavaScript(js)
    assert warte(lambda: treffer, 5)
    punkt, kam = treffer[0]
    assert len(punkt) == 3 and set(kam) == {"pos", "ziel"}
    seite.neu_text.setText("Ecke runder")
    seite._marke_anlegen()
    ms = versionen.markierungen_lesen(vd)
    assert ms[0]["text"] == "Ecke runder" and ms[0]["punkt"] == punkt
    for modus in ("draht", "ohne_farbe", "textur"):
        a3.modus(modus)
    fenster.grab().save("/tmp/knetomati_test_3d_mit_markierung.png")


def test_3d_fallback_ohne_webgl(ws):
    """Ohne WebGL zeigt Ansicht3D das Vorschaubild statt abzustürzen."""
    from app.ansicht3d import Ansicht3D
    a = Ansicht3D()
    a.resize(400, 300)
    a.show()
    png(ws / "v.png")
    a._webgl = None
    a._kein_webgl("WebGL fehlt.")
    a.laden(ws / "nichtda.glb", ws / "v.png")
    assert a.hat_webgl() is False and a._fallback.isVisible() and not a._fallback.pixmap().isNull()
    a.close()


def test_diktat_knopf_ohne_mikro_stuerzt_nicht_ab(fenster, monkeypatch):
    from PySide6.QtWidgets import QLineEdit
    import app.ui.diktat_knopf as dk
    from app.ui.diktat_knopf import DiktatKnopf

    class KeinMikro:
        def verfuegbar(self):
            return False, "Kein Mikrofon gefunden."
    monkeypatch.setattr(dk, "_diktat", KeinMikro())
    z = QLineEdit()
    knopf = DiktatKnopf(z)
    knopf.setChecked(True)
    warte(sek=1.5)
    assert "nicht möglich" in knopf.toolTip() and not knopf.isChecked()   # bleibt klickbar für neuen Versuch


def test_projekt_anlegen_und_baum(fenster):
    p = fenster.seiten["projekt"]
    p.n_name.setText("Raketenrennen")
    p._anlegen()
    warte(sek=0.3)
    assert fenster.kontext.projekt == "raketenrennen"
    assert fenster.combo.currentData() == "raketenrennen"
    assert "Raketenrennen" in fenster.baum.baum.topLevelItem(0).text(0)


def _zweites_modell(ws, pid, b, name="zweit"):
    from core.dienste import projekte, versionen
    m2 = projekte.modell_anlegen(pid, b, name)
    n2, vd2 = projekte.neue_version(pid, b, m2)
    glb_wuerfel(vd2 / "modell.glb")
    versionen.manifest_schreiben(vd2, {"modell": m2, "version": n2, "quelle": "ki", "dreiecke": 12, "masse_m": [1, 1, 1],
                                       "materialien": [], "parameter": {}, "lizenz": {"art": "eigen", "hinweise": []}, "status": "abnahme"})
    return m2, n2, vd2


def _klick(w):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(w, Qt.LeftButton, pos=w.rect().center())


def _doppelklick(w):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseDClick(w, Qt.LeftButton, pos=w.rect().center())


def test_entscheiden_einfachklick_zeigt_vorschau_doppelklick_oeffnet_3d(fenster, ws):
    pid, b, m, n, vd = _auswahl(fenster, ws)
    m2, n2, vd2 = _zweites_modell(ws, pid, b)
    (vd2 / "vorschau").mkdir(exist_ok=True)
    for i in range(3):                                      # mehrere Vorschaubilder zum Durchblättern
        img = QImage(64, 48, QImage.Format_RGB32)
        img.fill(QColor("#336699"))
        img.save(str(vd2 / "vorschau" / f"ansicht_{i}.png"))
    fenster.kontext.waehle("", "", None)
    fenster.kontext.aktualisieren()
    fenster.zeige("abnahme")
    warte(sek=0.2)
    e = fenster.seiten["abnahme"]
    reihenfolge = [k.version["modell"] for k in e._kacheln]
    assert sorted(reihenfolge) == sorted([m, m2]) and e.fortschritt_text.text() == "0 von 2 entschieden"
    assert e.vorschau.leer.isVisibleTo(e) and not e.vorschau.inhalt.isVisibleTo(e)      # ohne Auswahl: Leerhinweis
    kacheln = list(e._kacheln)
    zweite = kacheln[reihenfolge.index(m2)]
    _klick(zweite)                                          # Einfachklick: Auswahl + Vorschau, Seite bleibt, nichts wird neu gebaut
    assert fenster.aktuelle_ansicht() == "abnahme" and zweite.gewaehlt and not any(k.gewaehlt for k in kacheln if k is not zweite)
    assert e.vorschau.inhalt.isVisibleTo(e) and e.vorschau.name.text() == "zweit" and len(e.vorschau._bilder) == 3
    assert e.vorschau.b_vor.isVisibleTo(e) and e.vorschau.zaehler.text() == "1 / 3"
    assert [k.version["modell"] for k in e._kacheln] == reihenfolge and all(a is b_ for a, b_ in zip(kacheln, e._kacheln))
    _klick(e.vorschau.b_vor)
    assert e.vorschau.zaehler.text() == "2 / 3"
    _klick(e.vorschau.b_zurueck)
    _klick(e.vorschau.b_zurueck)
    assert e.vorschau.zaehler.text() == "3 / 3"             # rundum
    assert fenster.kontext.modell == m2                     # Auswahl wird auch dem Projektbaum gemeldet
    _doppelklick(e.vorschau.gross)                          # Doppelklick auf das große Bild: 3D mit diesem Modell
    assert fenster.aktuelle_ansicht() == "ansicht" and fenster.kontext.modell == m2
    fenster.zeige("abnahme")
    erste = e._kacheln[1 - reihenfolge.index(m2)]
    _doppelklick(erste)                                     # Doppelklick auf eine Kachel: 3D mit diesem Modell
    assert fenster.aktuelle_ansicht() == "ansicht" and fenster.kontext.modell == erste.version["modell"]
    assert [k.version["modell"] for k in e._kacheln] == reihenfolge
    fenster.zeige("abnahme")
    _klick(e.b_alle)                                        # „Mit dem ersten beginnen“: zeigt es rechts, kein Sprung nach 3D
    assert fenster.aktuelle_ansicht() == "abnahme" and fenster.kontext.modell == reihenfolge[0]
    assert e.vorschau.name.text() in ("zweit", "Axt") and e._gewaehlt[1] == reihenfolge[0]
    from core.dienste import versionen
    versionen.manifest_aendern(vd2, status="abgenommen")
    fenster.kontext.aktualisieren()
    assert e.fortschritt_text.text() == "1 von 2 entschieden" and len(e._kacheln) == 1 and len(e._fertig_kacheln) == 1
    fenster.zeige("abnahme")
    _klick(e._fertig_kacheln[0])                            # auch „Schon entschieden“: Klick = Vorschau, Doppelklick = 3D
    assert fenster.aktuelle_ansicht() == "abnahme" and e.vorschau.name.text() == "zweit" and e._fertig_kacheln[0].gewaehlt
    fenster.kontext.waehle(b, m, n)
    _doppelklick(e._fertig_kacheln[0])
    assert fenster.aktuelle_ansicht() == "ansicht" and fenster.kontext.modell == m2
    assert not e.vorschau.leer.isVisible()


def test_3d_warteleiste_vor_zurueck_und_chips(fenster, ws):
    pid, b, m, n, vd = _auswahl(fenster, ws)
    m2, n2, vd2 = _zweites_modell(ws, pid, b)
    m3, n3, vd3 = _zweites_modell(ws, pid, b, "dritt")
    fenster.kontext.aktualisieren()
    from app.ui import entscheidung
    ordnung = [v["modell"] for v in entscheidung.wartende_versionen(fenster.kontext)]
    assert len(ordnung) == 3
    fenster.kontext.waehle(b, ordnung[0], 1)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    assert s.warteleiste.isVisibleTo(s) and [c.text() for c in s.wl_chips] == [fenster.kontext.baum() and v["name"] for v in entscheidung.wartende_versionen(fenster.kontext)]
    assert s.wl_chips[0].isChecked() and not s.wl_chips[1].isChecked()
    _klick(s.wl_vor)
    warte(sek=0.2)
    assert fenster.kontext.modell == ordnung[1] and s.wl_chips[1].isChecked()
    _klick(s.wl_zurueck)
    warte(sek=0.2)
    assert fenster.kontext.modell == ordnung[0]
    _klick(s.wl_zurueck)                                    # rundum: vor dem ersten kommt das letzte
    warte(sek=0.2)
    assert fenster.kontext.modell == ordnung[2]
    _klick(s.wl_chips[1])
    warte(sek=0.2)
    assert fenster.kontext.modell == ordnung[1] and s.titel.text().startswith(entscheidung.wartende_versionen(fenster.kontext)[1]["name"])


def test_3d_nach_abnehmen_geht_es_weiter(fenster, ws, monkeypatch):
    from core.dienste import projekte, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    m2, n2, vd2 = _zweites_modell(ws, pid, b)
    fenster.kontext.aktualisieren()
    from app.ui import entscheidung
    o = entscheidung.wartende_versionen(fenster.kontext)
    namen = [v["name"] for v in o]
    fenster.kontext.waehle(o[0]["bereich"], o[0]["modell"], o[0]["version"])
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    versionen.markierung_hinzu(o[0] and entscheidung.zu_ziel(fenster.kontext).version_dir(), "Griff dünner", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    s.neu()
    fragen = []
    monkeypatch.setattr(s, "_bestaetigen", lambda titel, text, ja, nein="Abbrechen": fragen.append(text) or True)
    _klick(s.b_ok)                                          # echter Klick auf „Passt so“, Rückfrage zu offenen Wünschen: Ja
    warte(sek=0.3)
    assert fragen and "offenen Wunsch" in fragen[0]
    assert versionen.manifest_lesen(entscheidung.zu_ziel(fenster.kontext, o[0]["bereich"], o[0]["modell"], o[0]["version"]).version_dir())["status"] == "abgenommen"
    assert fenster.kontext.modell == o[1]["modell"]          # automatisch beim nächsten
    assert s.wl_hinweis.text() == f"Abgenommen ✓ – weiter mit {namen[1]}"
    assert s.box_offen.isVisibleTo(s) and "1 von 1" in s.warteleiste.findChildren(type(s.pfad))[0].text()
    # letztes Modell verwerfen: nichts mehr offen
    _klick(s.b_weg)
    warte(sek=0.3)
    assert fenster.kontext.modell == o[1]["modell"] and not entscheidung.wartende_versionen(fenster.kontext)
    assert s.wl_hinweis.text() == "Alles entschieden 🎉" and s.wl_uebersicht.isVisibleTo(s)
    _klick(s.wl_uebersicht)
    assert fenster.aktuelle_ansicht() == "abnahme"


def _mit_quellbild(fenster, b, m):
    """Gibt dem Modell ein Eingabebild, damit „neu kneten“ etwas einreihen kann."""
    md = entscheidung_ziel(fenster, b, m).modell_dir()
    (md / "quellen").mkdir(exist_ok=True)
    png(md / "quellen" / "bild.png")


def entscheidung_ziel(fenster, b, m, n=1):
    from app.ui import entscheidung
    return entscheidung.zu_ziel(fenster.kontext, b, m, n)


def test_3d_nachbessern_ki_geht_weiter(fenster, ws):
    """Nachbessern (KI) springt wie „Passt so“ zum nächsten wartenden Modell, mit Toast „Nachbessern geschickt – weiter mit …“."""
    from app.ui import entscheidung
    pid, b, m, n, vd = _auswahl(fenster, ws)
    m2, n2, vd2 = _zweites_modell(ws, pid, b)
    fenster.kontext.aktualisieren()
    o = entscheidung.wartende_versionen(fenster.kontext)
    fenster.kontext.waehle(o[0]["bereich"], o[0]["modell"], o[0]["version"])
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    meldungen = []
    fenster.kontext.meldung.connect(meldungen.append)
    s.anmerkung.setPlainText("Griff dünner")
    s._ki_beauftragen()
    warte(sek=0.3)
    assert fenster.kontext.modell == o[1]["modell"]
    text = f"Nachbessern geschickt ✓ – weiter mit {o[1]['name']}"
    assert s.wl_hinweis.text() == text and text in meldungen
    assert any("Prüf den Auftrag" in t for t in meldungen)        # der KI-Hinweis geht nicht verloren
    assert [v["modell"] for v in entscheidung.wartende_versionen(fenster.kontext)] == [o[1]["modell"]]


def test_3d_nachbessern_neu_kneten_geht_weiter_und_kommt_nicht_sofort_wieder(fenster, ws, monkeypatch):
    """Neu kneten: das alte Modell bleibt „abnahme“, taucht aber nicht als Nächstes wieder auf – erst die neue Version wartet."""
    from app.ui import entscheidung
    pid, b, m, n, vd = _auswahl(fenster, ws)
    m2, n2, vd2 = _zweites_modell(ws, pid, b)
    m3, n3, vd3 = _zweites_modell(ws, pid, b, "dritt")
    fenster.kontext.aktualisieren()
    o = entscheidung.wartende_versionen(fenster.kontext)
    assert len(o) == 3
    erstes = o[0]
    _mit_quellbild(fenster, erstes["bereich"], erstes["modell"])
    # die Fake-Warteschlange soll erst später liefern: Job merken statt laufen lassen
    eingereiht = []
    monkeypatch.setattr(fenster.kontext.warteschlange, "einreihen", lambda art, daten: eingereiht.append((art, daten)) or "job-x")
    fenster.kontext.waehle(erstes["bereich"], erstes["modell"], erstes["version"])
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    s.anmerkung.setPlainText("Klinge länger")
    s._neu_kneten()
    warte(sek=0.3)
    assert eingereiht and eingereiht[0][0] == "kneten"
    assert fenster.kontext.modell == o[1]["modell"]
    assert s.wl_hinweis.text() == f"Nachbessern geschickt ✓ – weiter mit {o[1]['name']}"
    assert erstes["modell"] not in [v["modell"] for v in entscheidung.wartende_versionen(fenster.kontext)]
    assert fenster.nav["abnahme"].zahl == 2
    monkeypatch.setattr(s, "_bestaetigen", lambda *a, **kw: True)
    _klick(s.b_ok)                                          # Passt so: weiter zum dritten, nicht zurück zum ersten
    warte(sek=0.3)
    assert fenster.kontext.modell == o[2]["modell"]
    _klick(s.b_ok)                                          # letztes: alles entschieden (das erste knetet ja noch)
    warte(sek=0.3)
    assert s.wl_hinweis.text() == "Alles entschieden 🎉" and not entscheidung.wartende_versionen(fenster.kontext)
    # Job schlägt fehl: die alte Version wartet wieder
    d = eingereiht[0][1]
    fenster._job_ereignis({"job": {"id": "job-x", "art": "kneten", "status": "fehler", "meldung": "kaputt", "daten": d}})
    assert [v["modell"] for v in entscheidung.wartende_versionen(fenster.kontext)] == [erstes["modell"]]


def test_3d_nachbessern_neue_version_wartet_wieder(fenster, ws):
    """Mit der (Fake-)Warteschlange: nach dem Neukneten kommt v2 und steht wieder unter „Wartet auf dich“."""
    from app.ui import entscheidung
    pid, b, m, n, vd = _auswahl(fenster, ws)
    _mit_quellbild(fenster, b, m)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    s.anmerkung.setPlainText("Griff dünner")
    tor = tor_vor_jobs(fenster)                      # v2 kommt erst, wenn „Alles entschieden“ gesehen wurde
    s._neu_kneten()
    assert warte(lambda: s.wl_hinweis.text() == "Alles entschieden 🎉", 30), s.wl_hinweis.text()
    tor.set()

    def wartend():
        return [(v["modell"], v["version"]) for v in entscheidung.wartende_versionen(fenster.kontext)]
    assert warte(lambda: wartend() == [(m, n + 1)], 60), wartend()


def test_entscheiden_nachbessern_geht_weiter(fenster, ws):
    """In „Entscheiden“ dasselbe: Nachbessern (neu kneten / KI) springt zum nächsten, das eben geschickte kommt nicht wieder."""
    from app.ui import entscheidung
    pid, b, m, n, vd = _auswahl(fenster, ws)
    m2, n2, vd2 = _zweites_modell(ws, pid, b)
    m3, n3, vd3 = _zweites_modell(ws, pid, b, "dritt")
    fenster.kontext.aktualisieren()
    o = entscheidung.wartende_versionen(fenster.kontext)
    for v in o:
        _mit_quellbild(fenster, v["bereich"], v["modell"])
    fenster.kontext.warteschlange.einreihen = lambda art, daten: "job-x"
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    e.neu()
    e.waehle(o[0]["bereich"], o[0]["modell"])
    meldungen = []
    fenster.kontext.meldung.connect(meldungen.append)

    def nachbessern(weg):
        e._nachbessern_text = "Griff dünner"
        e._nachbessern_menue, _, _ = entscheidung.baue_nachbessern_menue(e, e._neu_kneten, e._ki)
        weg()
        warte(sek=0.2)

    nachbessern(e._neu_kneten)
    assert e._gewaehlt == (o[1]["bereich"], o[1]["modell"]) and fenster.kontext.modell == o[1]["modell"]
    assert f"Nachbessern geschickt ✓ – weiter mit {o[1]['name']}" in meldungen
    assert [v["modell"] for v in e._wartend] == [o[1]["modell"], o[2]["modell"]]
    nachbessern(e._ki)
    assert e._gewaehlt == (o[2]["bereich"], o[2]["modell"])        # nicht zurück zum ersten
    nachbessern(e._ki)
    assert not e._wartend and not entscheidung.wartende_versionen(fenster.kontext)


def test_baumklick_in_entscheiden_oeffnet_3d(fenster, ws):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from app.ui import entscheidung
    pid, b, m, n, vd = _auswahl(fenster, ws)
    m2, n2, vd2 = _zweites_modell(ws, pid, b)
    fenster.kontext.aktualisieren()
    fenster.show()
    fenster.baum.setVisible(True)
    warte(sek=0.2)

    def modell_item(mid):
        bi = fenster.baum.baum.topLevelItem(0).child(0)
        return next(bi.child(i) for i in range(bi.childCount()) if bi.child(i).data(0, Qt.UserRole)[2] == mid)

    def klick(mid):
        it = modell_item(mid)
        vp = fenster.baum.baum.viewport()
        QTest.mouseClick(vp, Qt.LeftButton, pos=fenster.baum.baum.visualItemRect(it).center())
        warte(sek=0.1)

    def doppelklick(mid):
        it = modell_item(mid)
        # QTest.mouseDClick liefert dem Baum keinen Doppelklick; deshalb die echte Ereignisfolge: Klick, dann Doppelklick-Ereignis + Loslassen
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication
        vp = fenster.baum.baum.viewport()
        pos = fenster.baum.baum.visualItemRect(it).center()
        QTest.mouseClick(vp, Qt.LeftButton, pos=pos)
        for typ in (QEvent.MouseButtonDblClick, QEvent.MouseButtonRelease):
            QApplication.sendEvent(vp, QMouseEvent(typ, QPointF(pos), vp.mapToGlobal(QPointF(pos)), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
        warte(sek=0.1)

    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    reihenfolge = [k.version["modell"] for k in e._kacheln]
    klick(m2)                                               # Baum-Klick: Auswahl + Vorschau, keine Seite gewechselt
    assert fenster.aktuelle_ansicht() == "abnahme" and fenster.kontext.modell == m2
    assert e.vorschau.name.text() == "zweit" and [k.gewaehlt for k in e._kacheln] == [x == m2 for x in reihenfolge]
    assert [k.version["modell"] for k in e._kacheln] == reihenfolge
    doppelklick(m)                                          # Baum-Doppelklick: 3D mit diesem Modell
    assert fenster.aktuelle_ansicht() == "ansicht" and fenster.kontext.modell == m
    fenster.zeige("projekt")                                # andere Seiten bleiben, wo sie sind
    klick(m2)
    assert fenster.aktuelle_ansicht() == "projekt" and fenster.kontext.modell == m2
    from core.dienste import versionen
    versionen.manifest_aendern(vd, status="abgenommen")
    fenster.kontext.aktualisieren()
    fenster.zeige("abnahme")
    klick(m)                                                # schon entschieden: bleibt in „Entscheiden“, zeigt die Vorschau
    assert fenster.aktuelle_ansicht() == "abnahme" and e.vorschau.inhalt.isVisibleTo(e)


def test_3d_ohne_wuensche_nimmt_direkt_ab(fenster, ws, monkeypatch):
    from core.dienste import lieferung, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    s = fenster.seiten["ansicht"]
    monkeypatch.setattr(s, "_bestaetigen", lambda *a, **k: pytest.fail("keine Rückfrage erwartet"))
    s._abnehmen()
    assert versionen.manifest_lesen(vd)["status"] == "abgenommen" and lieferung.liste(pid)


def test_3d_nachbessern_ki_und_verwerfen_mit_uebersicht(fenster, ws, monkeypatch):
    from core.dienste import auftraege, projekte, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    e = fenster.seiten["abnahme"]
    s = fenster.seiten["ansicht"]
    s._ki_beauftragen()                                     # ohne Wünsche passiert nichts
    assert versionen.manifest_lesen(vd)["status"] == "abnahme" and "Schreib erst auf" in s.meldung.text()
    s.anmerkung.setPlainText("Griff dünner")
    s._ki_beauftragen()
    assert versionen.manifest_lesen(vd)["status"] == "zurueck" and versionen.manifest_lesen(vd)["anmerkung"] == "Griff dünner"
    a = auftraege.liste(pid)
    assert len(a) == 1 and a[0]["status"] == "eingang" and "Griff dünner" in a[0]["beschreibung"]
    fenster.zeige("abnahme")                               # AB1: versteckt baut „Entscheiden“ erst beim Zeigen neu
    assert e.leer.isVisibleTo(e) and not e._kacheln        # zurückgegeben = entschieden, liegt unter „Schon entschieden“
    assert e.fortschritt_text.text() == "1 von 1 entschieden"
    m2, n2, vd2 = _zweites_modell(ws, pid, b)
    fenster.kontext.aktualisieren()
    fenster.kontext.waehle(b, m2, n2)
    fragen = []
    monkeypatch.setattr(s, "_bestaetigen", lambda titel, text, ja, nein="Abbrechen": fragen.append(titel) or False)
    s._verwerfen()
    assert fragen == ["Verwerfen"] and projekte.modell_lade(pid, b, m2)["status"] != "verworfen"
    monkeypatch.setattr(s, "_bestaetigen", lambda *a, **k: True)
    s._verwerfen()
    assert projekte.modell_lade(pid, b, m2)["status"] == "verworfen" and e.leer.isVisibleTo(e)


def test_entscheiden_kachel_daten_und_quellbild(fenster, ws):
    from app.ui import ansicht_abnahme, entscheidung
    from core.dienste import versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    md = vd.parent.parent
    assert entscheidung.quellbild(md) is None
    (md / "quellen").mkdir(exist_ok=True)
    img = QImage(8, 8, QImage.Format_RGB32)
    img.fill(QColor("#ff8800"))
    img.save(str(md / "quellen" / "vorlage.png"))
    assert entscheidung.quellbild(md).name == "vorlage.png"
    versionen.markierung_hinzu(vd, "Griff dünner", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    v = ansicht_abnahme.wartende_versionen(fenster.kontext)[0]
    assert v["quelle"].name == "vorlage.png"
    d = ansicht_abnahme.kachel_daten(fenster.kontext, v)
    assert d["tri"] == 12 and len(d["marken"]) == 1 and any(p["punkt"] == "Dreiecke im Budget" for p in d["pruef"])
    assert entscheidung.wunsch_text(vd, "frei") == "1) Griff dünner; frei" and entscheidung.wunsch_anzahl(vd, "") == 1


def test_entscheiden_leer_ohne_modelle(fenster, ws):
    e = fenster.seiten["abnahme"]
    assert e.leer.isVisibleTo(e) and e.fortschritt_text.text() == "nichts zu entscheiden"


def test_auftrags_steckbrief_texte():
    from app.ui.ansicht_auftraege import budget_text, datum_text, masse_zeilen, steckbrief_daten
    assert datum_text("2026-12-19T21:24:48+01:00") == "19.12.2026, 21:24" and datum_text("kaputt") == "kaputt"
    a = {"id": "x", "titel": "Axt", "status": "abnahme", "weg": "ki", "absender": "timo", "erstellt": "2026-01-02T03:04:05+01:00",
         "masse": [{"was": "hoehe", "wert": 1.8, "wert2": None, "einheit": "m", "art": "genau"},
                   {"was": "breite", "wert": 2, "wert2": None, "einheit": "m", "art": "hoechstens"},
                   {"was": "laenge", "wert": 3, "wert2": 4, "einheit": "m", "art": "bereich"}],
         "max_dreiecke": 20000, "beschreibung": " Eine Axt ", "bereich": "allgemein", "modell": "axt",
         "verlauf": [{"zeit": "2026-01-02T03:04:05+01:00", "status": "abnahme", "notiz": "fertig"}]}
    assert masse_zeilen(a) == ["Höhe 1,8 m", "Breite höchstens 2 m", "Länge 3–4 m"]
    assert budget_text(a) == "höchstens 20.000 Dreiecke" and budget_text({}) == "kein Budget festgelegt"
    assert budget_text({}, 8000) == "höchstens 8.000 Dreiecke (Vorgabe des Bereichs)"
    d = steckbrief_daten(a)
    assert d["status"] == "Wartet auf dich" and d["weg"] == "KI (TRELLIS.2)" and d["anweisung"] == "Eine Axt"
    assert d["zuletzt"] == "02.01.2026, 03:04: Wartet auf dich – fertig" and d["ort"] == "allgemein · axt"


def test_auftraege_zeigt_steckbrief_und_rohtext(fenster, ws):
    from core.dienste import auftraege
    pid, b, m, n, vd = _auswahl(fenster, ws)
    auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m, "weg": "ki", "beschreibung": "Wikinger-Axt",
                            "masse": [{"was": "hoehe", "wert": 1.8}], "max_dreiecke": 9000})
    fenster.kontext.aktualisieren()
    fenster.zeige("auftraege")
    s = fenster.seiten["auftraege"]
    st = s.d_steck
    assert st.isVisibleTo(s) and not s.d_ansicht.isVisibleTo(s)
    assert st.werte["masse"].text() == "Höhe 1,8 m" and st.werte["budget"].text() == "höchstens 9.000 Dreiecke"
    assert st.anweisung.text() == "Wikinger-Axt" and st.werte["absender"].text() == "timo"
    s.d_roh.setChecked(True)                                # Rohtext: Markdown der auftrag.md
    assert s.d_ansicht.isVisibleTo(s) and not st.isVisibleTo(s)
    assert "id:" in s.d_ansicht.toPlainText() or "Axt" in s.d_ansicht.toPlainText()
    ueberschrift = s.d_ansicht.document().begin().begin().fragment().charFormat().foreground().color().name()
    assert ueberschrift == "#ffffff"                         # Theme-Farben greifen auch im Markdown


def test_kopfleiste_passt_sich_an_und_fenster_wird_schmal(fenster):
    from app.hauptfenster import MIN_BREITE
    assert MIN_BREITE <= 1280 and fenster.minimumWidth() <= 1280
    fenster.show()
    fenster.resize(1280, 800)
    warte(sek=0.3)
    assert fenster.width() <= 1280 and fenster.minimumSizeHint().width() <= 1280
    fenster._kopf_anpassen(700)                              # sehr schmal: alles Nebensächliche weg, Texte kurz
    assert fenster._kopf_stufe >= 3 and not fenster.pille_mcp.isVisibleTo(fenster) and not fenster.nacht.isVisibleTo(fenster)
    assert fenster.b_feedback.text() == "💬"
    fenster._kopf_anpassen(2048)                             # AU1: mit Welt-Umschalter passt Stufe 0 ab 2560 px bei 125 %
    assert fenster._kopf_stufe == 0 and fenster.b_feedback.text() == "💬 Feedback"
    fenster._gpu_setzen("GPU: frei · 0,5 / 10 GB", "GPU frei", "ok")
    fenster._kopf_anpassen(700)
    assert fenster.pille_gpu._text.text() == "GPU frei"


def test_logo_hat_serifen_i():
    from app.ui.deko import LogoWidget
    w = LogoWidget()
    r = w._i.boundingRect()
    stamm = w._i.intersected(w._schnitt(r.center().x() - 0.5)).boundingRect()
    assert r.width() > stamm.width() * 1.3 + 4 or r.width() > 9      # breiter als der Stamm: Querstriche oben und unten
    assert w.width() >= int(r.right()) + 56 - 1


# ---------------------------------------------------------------- MAT3: Materialien in der 3D-Ansicht
def _echte_schlange(tmp_path):
    from core.motoren.warteschlange import Warteschlange
    return lambda beobachter: Warteschlange(tmp_path / "werkstatt", beobachter=beobachter)


def test_3d_materialliste_zeigen_und_flaeche_lernen(ws):
    """Ganzer Ablauf offscreen mit echter Warteschlange und Blender: zuordnen, Liste, Materialien zeigen, Fläche lernen."""
    from core.dienste import auftraege, materialien, projekte, versionen
    from core.motoren import blender
    if not blender.blender_bin():
        pytest.skip("Blender nicht gefunden")
    from app.hauptfenster import Hauptfenster
    from tests.test_materialien import FARBEN, _glb_quader
    plaetze = ["Concrete", "SteelDark", "Hazard", "Team", "Light"]
    p = projekte.anlegen("Testprojekt", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Tests")
    m = projekte.modell_anlegen(p, b, "Anlage")
    n, vd = projekte.neue_version(p, b, m)
    _glb_quader(vd / "modell.glb", list(FARBEN.values()))
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "dreiecke": 60, "masse_m": [9, 1, 1],
                                      "materialien": ["Material_0"], "lizenz": {"art": "eigen", "hinweise": []}, "status": "abnahme"})
    auftraege.anlegen(p, {"titel": "Anlage", "bereich": b, "modell": m, "materialplaetze": plaetze})
    f = Hauptfenster(warteschlange_fabrik=_echte_schlange(ws), autostart=False)
    f.resize(1500, 1180)
    f.show()
    try:
        warte(sek=0.3)
        k = f.kontext
        k.setze_projekt(p)
        k.aktualisieren()
        k.waehle(b, m, n)
        f.zeige("ansicht")
        s = f.seiten["ansicht"]
        mat = s.material
        s.schublade_oeffnen("anpassen")                    # Materialien stecken in der Schublade „Anpassen & Materialien“
        warte(sek=0.3)
        # 1) Plätze verlangt, Materialien noch nicht angewendet: Abschnitt da, Knopf „zuordnen“
        assert mat.isVisibleTo(s) and mat.b_zuordnen.isVisibleTo(s) and not mat.b_zeigen.isVisibleTo(s)
        _klick(mat.b_zuordnen)
        assert warte(lambda: k.version == 2, 90), "Neue Version nach dem Zuordnen erwartet"
        warte(sek=0.5)
        # 2) Liste mit Anteilen, Team als umfärbbar
        namen = [z.platz["platz"] for z in mat._zeilen]
        assert namen == plaetze and len(mat._zeilen) == 5
        assert all(z.platz["anteil"] > 0 for z in mat._zeilen)           # jeder der fünf Würfel hat seinen Platz
        team = next(z for z in mat._zeilen if z.platz["platz"] == "Team")
        assert team.platz["umfaerbbar"] == "team"
        assert abs(sum(z.platz["anteil"] for z in mat._zeilen) - 1.0) < 0.01
        assert mat.b_zeigen.isVisibleTo(s) and not mat.b_zuordnen.isVisibleTo(s) and mat.b_flaeche.isVisibleTo(s)
        assert any(x["punkt"] == "Materialplätze" for x in versionen.pruefliste(p, auftraege.liste(p)[0]["id"], k.version_dir()))
        _speichere(f, "mat3_liste")
        # 3) Materialien zeigen: Kontrastfarben aus dem Zwischenspeicher, Version unverändert
        vor = sorted(x.name for x in k.version_dir().iterdir())
        mat.b_zeigen.setChecked(True)
        assert warte(lambda: mat._debug is not None, 60)
        assert "cache" in mat._debug["pfad"] and sorted(x.name for x in k.version_dir().iterdir()) == vor
        assert team.chip.name().lower() == "#ff00ff"
        warte(sek=1.0)
        _speichere(f, "mat3_zeigen")
        mat.b_zeigen.setChecked(False)
        assert mat._debug is None
        # 4) Diese Fläche = …: Klick im Viewer -> Punkt -> Farbe aus der Quellversion -> lernen -> neue Version
        a3 = s.ansicht
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        mat.b_flaeche.setChecked(True)
        punkte = []
        a3.flaeche_gewaehlt.connect(punkte.append)
        if a3.hat_webgl():
            warte(sek=1.0)
            js = ("(()=>{const c=document.querySelector('canvas');const r=c.getBoundingClientRect();"
                  "const o={clientX:r.left+r.width/2,clientY:r.top+r.height/2,button:0,bubbles:true,pointerId:1};"
                  "c.dispatchEvent(new PointerEvent('pointerdown',o));c.dispatchEvent(new PointerEvent('pointerup',o));})()")
            a3.view().page().runJavaScript(js)
            assert warte(lambda: punkte, 8)
        else:
            a3.flaeche_gewaehlt.emit([4.5, 1.0, 0.5])
        assert mat.box.isVisibleTo(s) and mat._farbe and mat._farbe.startswith("#")
        mat.wahl.setEditText("Wachturm")
        farbe = mat._farbe
        assert fb_abstand(farbe, FARBEN["Warnung"]) < 1.5       # die Mitte des Bildes liegt auf dem Warn-Würfel
        _speichere(f, "mat3_flaeche")
        _klick(mat.b_lernen)
        assert warte(lambda: k.version == 3, 90), "Neue Version nach „Lernen und neu zuordnen“ erwartet"
        warte(sek=0.5)
        man = versionen.manifest_lesen(k.version_dir())
        assert "Wachturm" in man["materialzuordnung"]["plaetze"] and man["materialzuordnung"]["quelle_version"] == 1
        assert [z.platz["platz"] for z in mat._zeilen][-1] == "Wachturm"
        gelernt = materialien.laden(p)["materialien"]["Wachturm"]
        assert farbe in (gelernt.get("farbe"), (gelernt.get("gelernt") or [{}])[0].get("farbe"))   # die Farbe der Stelle ist gelernt
        assert projekte.versionen_liste(projekte.modell_pfad(p, b, m)) == [1, 2, 3]
        _speichere(f, "mat3_nach_lernen")
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def fb_abstand(a: str, b: str) -> float:
    from werkzeuge.blender import _farben as fb
    return float(fb.abstand(fb.hex_zu_lab(a), fb.hex_zu_lab(b)))


def _speichere(f, name):
    """Bildschirmfoto nach planung/technik/materialsystem_bilder/ (nur wenn KNETOMATI_BILDER gesetzt, sonst /tmp)."""
    ziel = os.environ.get("KNETOMATI_BILDER")
    pfad = Path(ziel) / f"{name}.png" if ziel else Path("/tmp") / f"knetomati_test_{name}.png"
    s = f.seiten["ansicht"]
    s.schublade_oeffnen("anpassen")
    sc = s.schublade.scroll("anpassen")
    sc.ensureWidgetVisible(s.material.box if s.material.box.isVisibleTo(s) else s.material.liste.itemAt(0).widget() if s.material.liste.count() else s.material)
    sc.verticalScrollBar().setValue(sc.verticalScrollBar().value() + 120)
    warte(sek=0.4)
    f.grab().save(str(pfad))


def test_baum_mehrere_projekte_offen(fenster, ws):
    """Mehrere Projekte dürfen gleichzeitig aufgeklappt sein; Klick auf ein Modell im anderen Projekt wechselt dorthin."""
    from core.dienste import projekte
    a = projekte.anlegen("Projekt A", "godot")
    b = projekte.anlegen("Projekt B", "godot")
    for p in (a, b):
        bid = projekte.bereich_anlegen(p["id"], "Teile")
        projekte.modell_anlegen(p["id"], bid, "Kiste")
    k = fenster.kontext
    k.setze_projekt(a["id"])
    k.aktualisieren()
    warte(sek=0.2)
    baum = fenster.baum.baum
    tops = {baum.topLevelItem(i).text(0): baum.topLevelItem(i) for i in range(baum.topLevelItemCount())}
    assert tops["Projekt A"].isExpanded() and not tops["Projekt B"].isExpanded()
    assert tops["Projekt B"].childCount() == 1                       # Inhalt ist da, nur zugeklappt
    tops["Projekt B"].setExpanded(True)
    fenster.baum.neu()
    tops = {baum.topLevelItem(i).text(0): baum.topLevelItem(i) for i in range(baum.topLevelItemCount())}
    assert tops["Projekt A"].isExpanded() and tops["Projekt B"].isExpanded()   # beide bleiben offen
    modell_b = tops["Projekt B"].child(0).child(0)
    fenster.baum._klick(modell_b, 0)
    warte(sek=0.2)
    assert k.projekt == b["id"] and k.modell
    tops = {baum.topLevelItem(i).text(0): baum.topLevelItem(i) for i in range(baum.topLevelItemCount())}
    assert tops["Projekt A"].isExpanded() and tops["Projekt B"].isExpanded()


def test_tour_karte_bleibt_im_fenster_und_esc_beendet(fenster, qapp=None):
    """Die Tour darf nie hängen: Karte samt Knöpfen immer sichtbar, Esc/Klick daneben helfen weiter."""
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    for groesse in ((1500, 900), (1184, 760), (1280, 800)):
        fenster.resize(*groesse)
        fenster.show()
        QApplication.processEvents()
        fenster.tour_starten()
        t = fenster.tour
        for i in range(len(t.schritte)):
            QApplication.processEvents()
            k = t.karte.geometry()
            assert t.rect().contains(k), (groesse, i, k, t.rect())
            t.weiter() if i < len(t.schritte) - 1 else None
        QApplication.sendEvent(t, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        assert not t.isVisible()


def test_start_mit_projekten_zeigt_auftraege(ws):
    from core.dienste import projekte
    from app.hauptfenster import Hauptfenster
    projekte.anlegen("Testprojekt", "godot")
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    assert f.aktuelle_ansicht() == "auftraege"
    f.close()
    f.deleteLater()
    warte(sek=0.2)


def test_start_ohne_projekte_zeigt_schnellstart(ws):
    from app.hauptfenster import Hauptfenster
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    assert f.aktuelle_ansicht() == "werkstatt"
    f.close()
    f.deleteLater()
    warte(sek=0.2)


def test_3d_wunsch_loeschen_mit_rueckgaengig(fenster, ws):
    """Ein versehentlicher Wunsch lässt sich in der 3D-Ansicht löschen – und per Toast zurückholen."""
    from core.dienste import versionen
    pid, b, m, n, vd = modell_mit_version(ws)
    versionen.markierung_hinzu(vd, "aus Versehen", [0, 0, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    seite = fenster.seiten["ansicht"]
    seite._zeige_wuensche(versionen.markierungen_lesen(vd))
    gemerkt = {}
    fenster.melde = lambda text, art=None, knopf=None: gemerkt.update(text=text, knopf=knopf)
    seite._wunsch_loeschen(seite._marken[0])
    assert versionen.markierungen_lesen(vd) == []
    assert "gelöscht" in gemerkt["text"] and gemerkt["knopf"][0] == "Rückgängig"
    gemerkt["knopf"][1]()
    assert versionen.markierungen_lesen(vd)[0]["text"] == "aus Versehen"
    assert len(seite._marken) == 1
