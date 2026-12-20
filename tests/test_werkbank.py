"""Werkbank: Pinsel, Radierer, Helligkeit, Speichern als neue Quelle, Einstellungen, Freistellen (mit Attrappe)."""

from __future__ import annotations

import json

from PySide6.QtGui import QColor, QGuiApplication, QImage

from tests.test_gui import FakeWarteschlange, fenster, modell_mit_version, png, warte, ws  # noqa: F401

from app import bildwerkzeuge
from app.ui.bildcanvas import BildCanvas


def canvas_mit_bild(farbe="#808080", w=100, h=80) -> BildCanvas:
    c = BildCanvas()
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor(farbe))
    c.bild = img
    return c


# ---------------------------------------------------------------- Pinsel / Radierer
def test_pinsel_malt_und_undo_stellt_her():
    c = canvas_mit_bild("#808080")
    c.setze_modus("pinsel")
    c.setze_pinsel(groesse=10, farbe=QColor("#ff0000"))
    vorher = c.bild.copy()
    c.strich([(20, 40), (60, 40)])
    assert c.bild_geaendert and c.bild != vorher
    assert QColor(c.bild.pixel(40, 40)).name() == "#ff0000"
    assert QColor(c.bild.pixel(40, 70)).name() == "#808080"          # weit weg: unverändert
    c.rueckgaengig()
    assert c.bild == vorher
    c.wiederholen()
    assert QColor(c.bild.pixel(40, 40)).name() == "#ff0000"


def test_ein_strich_ist_ein_rueckgaengig_schritt():
    c = canvas_mit_bild()
    c.setze_modus("pinsel")
    c.strich([(10, 10), (30, 10), (30, 30), (50, 50)])
    assert len(c._undo) == 1


def test_radierer_macht_durchsichtig_und_undo():
    c = canvas_mit_bild("#808080")
    c.setze_modus("radierer")
    c.setze_pinsel(groesse=20)
    assert QColor(c.bild.pixel(50, 40)).alpha() == 255
    c.strich([(30, 40), (70, 40)])
    assert QColor.fromRgba(c.bild.pixel(50, 40)).alpha() == 0
    assert QColor.fromRgba(c.bild.pixel(50, 75)).alpha() == 255
    c.rueckgaengig()
    assert QColor.fromRgba(c.bild.pixel(50, 40)).alpha() == 255


def test_pinsel_mit_maus(qtbot=None):
    """Echte Mausereignisse (Press/Move/Release) malen ins Bild."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    c = canvas_mit_bild("#202020", 200, 200)
    c.resize(400, 400)
    c.einpassen()
    c.setze_modus("pinsel")
    c.setze_pinsel(groesse=12, farbe=QColor("#00ff00"))
    a = QPointF(c.versatz.x() + 20 * c.zoom, c.versatz.y() + 100 * c.zoom)
    b = QPointF(c.versatz.x() + 160 * c.zoom, c.versatz.y() + 100 * c.zoom)

    def ev(t, p, tasten):
        return QMouseEvent(t, p, p, Qt.LeftButton, tasten, Qt.NoModifier)
    c.mousePressEvent(ev(QEvent.MouseButtonPress, a, Qt.LeftButton))
    c.mouseMoveEvent(ev(QEvent.MouseMove, b, Qt.LeftButton))
    c.mouseReleaseEvent(ev(QEvent.MouseButtonRelease, b, Qt.NoButton))
    assert QColor(c.bild.pixel(90, 100)).name() == "#00ff00"
    assert len(c._undo) == 1


# ---------------------------------------------------------------- Helligkeit / Kontrast / Sättigung
def test_helligkeit_vorschau_aendert_bild_erst_beim_anwenden():
    c = canvas_mit_bild("#404040")
    c.setze_anpassung(50, 0, 0)
    assert c.anpassung_offen() and QColor(c.bild.pixel(5, 5)).name() == "#404040"     # nur Vorschau
    assert QColor(c.als_bild().pixel(5, 5)).red() >= 0x60
    assert c.anpassung_anwenden()
    assert QColor(c.bild.pixel(5, 5)).red() >= 0x60 and not c.anpassung_offen()
    c.rueckgaengig()
    assert QColor(c.bild.pixel(5, 5)).name() == "#404040"


def test_anpassung_behaelt_durchsichtigkeit_und_saettigung():
    img = QImage(10, 10, QImage.Format_ARGB32)
    img.fill(QColor(200, 100, 50, 0))
    img.setPixelColor(2, 2, QColor(200, 100, 50, 255))
    grau = bildwerkzeuge.anpassen(img, 0, 0, -100)
    p = QColor.fromRgba(grau.pixel(2, 2))
    assert p.alpha() == 255 and abs(p.red() - p.green()) < 3 and abs(p.green() - p.blue()) < 3
    assert QColor.fromRgba(grau.pixel(8, 8)).alpha() == 0
    k = bildwerkzeuge.anpassen(img, 0, 60, 0)
    assert k.size() == img.size()


def test_anpassung_zuruecksetzen_und_undo_verwirft_vorschau():
    c = canvas_mit_bild("#404040")
    c.setze_anpassung(0, 0, -50)
    c.rueckgaengig()                          # verwirft zuerst die offene Vorschau
    assert not c.anpassung_offen() and c._anp_vorschau is None


# ---------------------------------------------------------------- Werkbank: Speichern, Einstellungen
def werkbank(fenster, ws):
    from core.dienste import import_dateien
    pid, b, m, n, vd = modell_mit_version(ws)
    import_dateien.importieren(pid, b, m, png(ws / "eingabe.png"), "ki_eingabe")
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("werkstatt")
    wb = fenster.seiten["werkstatt"].werkbank
    assert warte(lambda: wb.canvas.hat_bild(), 3)
    return wb, (pid, b, m)


def test_speichern_legt_neue_quelle_an_original_bleibt(fenster, ws):
    from core.dienste import projekte
    wb, (pid, b, m) = werkbank(fenster, ws)
    qd = projekte.modell_pfad(pid, b, m) / "quellen"
    original = (qd / "eingabe.png").read_bytes()
    wb._modus("pinsel")
    wb.canvas.setze_pinsel(groesse=20, farbe=QColor("#00ff00"))
    wb.canvas.strich([(50, 50), (120, 80)])
    assert wb.b_speichern.isEnabled()
    neu = wb._speichern()
    assert neu is not None and neu.name == "eingabe_bearbeitet.png"
    assert (qd / "eingabe.png").read_bytes() == original
    q = json.loads((qd / "quellen.json").read_text(encoding="utf-8"))
    eintrag = [e for e in q if e["datei"] == neu.name][0]
    assert eintrag["herkunft"] == "bearbeitet" and eintrag["art"] == "ki_eingabe"
    assert projekte.modell_lade(pid, b, m)["eingabe"] == neu.name
    gespeichert = QImage(str(neu))
    assert QColor(gespeichert.pixel(80, 65)).name() == "#00ff00"
    assert wb._pfad == neu                         # neue Quelle ist gewählt
    assert not wb.b_speichern.isEnabled()


def test_speichern_rechnet_offene_helligkeit_ein(fenster, ws):
    wb, (pid, b, m) = werkbank(fenster, ws)
    wb._modus("anpassen")
    wb.regler["hell"][0].setValue(60)
    assert wb.canvas.anpassung_offen() and wb.b_speichern.isEnabled()
    neu = wb._speichern()
    assert QColor(QImage(str(neu)).pixel(5, 5)).red() > 0xc0                 # Quelle war #c08040


def test_einstellungen_landen_in_modell_json(fenster, ws):
    from core.dienste import projekte
    wb, (pid, b, m) = werkbank(fenster, ws)
    assert wb.weg.index() == 0 and not any(bt.isEnabled() for bt in wb.weg.knoepfe[1:])
    assert not any(bt.isEnabled() for bt in wb.textur.knoepfe[1:])
    assert wb._max_dreiecke() == 50000                              # Standard „Viel“
    wb.qual.setze(0)
    wb.ziel.setCurrentIndex(0)                                      # Wenig – 5 000
    wb.varianten.setValue(3)
    wb.beschr.setPlainText("Axt mit Wolfskopf")
    assert warte(lambda: projekte.modell_lade(pid, b, m).get("anweisung") == "Axt mit Wolfskopf", 3)
    mj = projekte.modell_lade(pid, b, m)
    e = mj["einstellungen"]
    assert e["aufloesung"] == 512 and e["max_dreiecke"] == 5000 and e["varianten"] == 3 and e["weg"] == "ki"
    assert mj["eingabe"] == "eingabe.png"
    wb.ziel.setCurrentIndex(wb.ziel.findData(0))                    # Alles – ohne Reduktion
    wb.qual.setze(1)
    assert warte(lambda: projekte.modell_lade(pid, b, m)["einstellungen"]["max_dreiecke"] is None, 3)
    assert projekte.modell_lade(pid, b, m)["einstellungen"]["aufloesung"] == 1024
    assert wb.varianten.maximum() == 4


def test_einstellungen_werden_wieder_geladen(fenster, ws):
    from core.dienste import projekte
    wb, (pid, b, m) = werkbank(fenster, ws)
    projekte.modell_speichern(pid, b, m, {"einstellungen": {"aufloesung": 512, "max_dreiecke": 20000, "varianten": 2, "weg": "ki"},
                                          "anweisung": "Schild"})
    fenster.kontext.aktualisieren()
    assert wb.qual.index() == 0 and wb._max_dreiecke() == 20000 and wb.varianten.value() == 2
    assert wb.beschr.toPlainText() == "Schild"


def test_uebergabe_dialog_mit_kopieren(fenster, ws):
    wb, (pid, b, m) = werkbank(fenster, ws)
    wb.beschr.setPlainText("Bitte Griff dünner")
    wb._uebergeben()
    d = wb._uebergabe_dialog
    assert d is not None and "Prüf den Auftrag" in d.satz
    d._kopieren()
    assert QGuiApplication.clipboard().text() == d.satz
    d.close()


# ---------------------------------------------------------------- Freistellen mit Attrappe
class FakeComfy:
    def __init__(self, laeuft=False, fehler=None):
        self._laeuft, self.fehler = laeuft, fehler
        self.pid = None
        self.gestartet = self.gestoppt = self.freigegeben = 0
        self.eingaben = []

    def laeuft(self):
        return self._laeuft

    def starten(self, timeout=120):
        self.gestartet += 1
        self._laeuft = True
        self.pid = 4242

    def stoppen(self):
        self.gestoppt += 1
        self._laeuft = False
        self.pid = None

    def freigeben(self):
        self.freigegeben += 1

    def freistellen(self, bild, ziel):
        self.eingaben.append(bild)
        if self.fehler:
            raise RuntimeError(self.fehler)
        img = QImage(str(bild)).convertToFormat(QImage.Format_ARGB32)
        for x in range(img.width() // 2):                       # linke Hälfte = „Hintergrund“ → durchsichtig
            for y in range(img.height()):
                img.setPixelColor(x, y, QColor(0, 0, 0, 0))
        img.save(str(ziel))
        return ziel


def frei_vorbereiten(fenster, ws, comfy):
    wb, ids = werkbank(fenster, ws)
    fenster.kontext.warteschlange.comfy = comfy
    return wb, ids


def test_freistellen_startet_motor_legt_quelle_an_und_ist_umkehrbar(fenster, ws, monkeypatch):
    from core.dienste import projekte
    from core.motoren import gpu
    monkeypatch.setattr(gpu, "fremde_prozesse", lambda *a, **k: [])
    comfy = FakeComfy()
    wb, (pid, b, m) = frei_vorbereiten(fenster, ws, comfy)
    qd = projekte.modell_pfad(pid, b, m) / "quellen"
    original = (qd / "eingabe.png").read_bytes()
    wb._freistellen()
    assert wb.frei_leiste.isVisible() or not wb.b_freistellen.isEnabled()      # sichtbarer Fortschritt / gesperrt
    assert warte(lambda: wb._pfad is not None and "freigestellt" in wb._pfad.name, 8)
    assert comfy.gestartet == 1 and comfy.gestoppt == 1 and comfy.freigegeben == 1   # selbst gestartet → wieder beendet
    q = json.loads((qd / "quellen.json").read_text(encoding="utf-8"))
    assert [e for e in q if e["datei"] == wb._pfad.name][0]["herkunft"] == "freigestellt"
    assert projekte.modell_lade(pid, b, m)["eingabe"] == wb._pfad.name
    assert QColor.fromRgba(wb.canvas.bild.pixel(5, 40)).alpha() == 0 and QColor.fromRgba(wb.canvas.bild.pixel(150, 40)).alpha() == 255
    assert (qd / "eingabe.png").read_bytes() == original
    assert wb.b_frei_zurueck.isVisibleTo(wb) and "Freigestellt" in wb.frei_text.text()
    wb._freistellen_zurueck()
    assert wb._pfad.name == "eingabe.png"
    assert projekte.modell_lade(pid, b, m)["eingabe"] == "eingabe.png"
    assert not wb.b_frei_zurueck.isVisibleTo(wb)


def test_freistellen_laufender_motor_wird_nicht_beendet(fenster, ws, monkeypatch):
    comfy = FakeComfy(laeuft=True)
    wb, _ = frei_vorbereiten(fenster, ws, comfy)
    wb._freistellen()
    assert warte(lambda: wb._pfad is not None and "freigestellt" in wb._pfad.name, 8)
    assert comfy.gestartet == 0 and comfy.gestoppt == 0


def test_freistellen_gpu_belegt_klare_meldung(fenster, ws, monkeypatch):
    from core.motoren import gpu
    monkeypatch.setattr(gpu, "fremde_prozesse", lambda *a, **k: [{"pid": 1, "name": "/usr/bin/blender", "mb": 6000}])
    comfy = FakeComfy()
    wb, _ = frei_vorbereiten(fenster, ws, comfy)
    wb._freistellen()
    assert warte(lambda: wb.b_freistellen.isEnabled() and "belegt" in wb.frei_text.text(), 8)
    assert "blender" in wb.frei_text.text() and comfy.gestartet == 0
    assert wb._pfad.name == "eingabe.png"


def test_freistellen_waehrend_kneten_klare_meldung(fenster, ws):
    comfy = FakeComfy(laeuft=True)
    wb, _ = frei_vorbereiten(fenster, ws, comfy)
    fenster.kontext.warteschlange.jobs["x"] = {"id": "x", "art": "kneten", "status": "laeuft"}
    wb._freistellen()
    assert warte(lambda: "Kneten-Auftrag" in wb.frei_text.text(), 8)
    assert comfy.eingaben == []


def test_freistellen_fehler_des_motors(fenster, ws):
    comfy = FakeComfy(laeuft=True, fehler="ComfyFehler: kaputt")
    wb, _ = frei_vorbereiten(fenster, ws, comfy)
    wb._freistellen()
    assert warte(lambda: "kaputt" in wb.frei_text.text(), 8)
    assert wb.b_freistellen.isEnabled()
