"""Werkstatt: Eingaben, einfache Bildbearbeitung, „Kneten“ – plus Schnellstart ohne Projekt."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QColorDialog, QComboBox, QMenu, QPushButton, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QScrollArea, QSlider, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from app import bildwerkzeuge, kern, kneten, protokoll, schnellstart
from app.theme import FARBEN
from app.hintergrund import Hintergrund
from app.ui.bausteine import (Ablage, Optionen, Schritte, Segment, eigenschaft, h2, h3, karte, knopf, label, mit_mikro, rahmen, textfeld,
                              zeile)
from app.ui.diktat_knopf import nach_diktat, wache
from app.ui.anhaenge import AnhangGalerie, AnhangKacheln
from app.ui import anhaenge as anhang_ui
from app.ui.bildcanvas import BildCanvas
from app.ui.bildleiste import ANSICHTEN, Bildleiste, pfade_aus
from app.ui.dialoge import BildWarnDialog, ImportDialog, KiBauDialog, ModellWahlDialog, UebergabeDialog
from app.ui.hovercard import karte
from app.ui.jobanzeige import JobAnzeige
from app.ui import ki_fortschritt
from app.ui.panel_stil import Einklappbar

BREITE_RECHTS = 316
BILD = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
OFFEN = ("eingang", "zurueck")                      # Auftrag wartet noch auf die Freigabe


def skript_rueckfrage(parent) -> bool:
    """„Trotzdem aus Bild kneten …“ bei einem Skript-Auftrag: erst nachfragen (Standard: Nein)."""
    from app.ui.entscheidung import frage
    return frage(parent, "Trotzdem aus dem Bild kneten?",
                 "Dieser Auftrag hat den Weg „Skript“: Eine KI-Sitzung soll ihn mit Blender bauen – nach Maßen, mit sauberen Teilen.\n\n"
                 "Kneten macht aus einem einzigen Bild eine KI-Form. Das passt selten zu einem Skript-Auftrag, und aus "
                 "Übersichtsbildern wird meist ein Klumpen.\n\nNormal ist: „🤖 Von KI bauen lassen“.",
                 "Trotzdem kneten", "Abbrechen")


class WerkstattAnsicht(QStackedWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.hg = Hintergrund(self)
        self.schnell = _Schnellstart(fenster, kontext)
        self.werkbank = _Werkbank(fenster, kontext)
        self.addWidget(self.schnell)
        self.addWidget(self.werkbank)
        kontext.auswahl_geaendert.connect(self._seite)
        kontext.daten_geaendert.connect(self._seite)
        self._seite()

    def _seite(self):
        k = self.kontext
        self.setCurrentIndex(1 if (k.projekt and k.modell) else 0)


# ---------------------------------------------------------------------------
class _Schnellstart(QWidget):
    """Leerzustand: Bild hineinziehen, Anweisung, Kneten! – kein Pflichtdialog."""

    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.bild: Path | None = None
        hull = QVBoxLayout(self)                          # scrollbar, damit auch 1280×800 reicht
        hull.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        innen = QWidget()
        scroll.setWidget(innen)
        hull.addWidget(scroll)
        aussen = QHBoxLayout(innen)
        aussen.addStretch(1)
        karte = rahmen("karte", "v", 10, (34, 28, 34, 30))             # schwebende Karte in der Bildmitte
        mitte = karte.layout()
        aussen.addWidget(karte, 0, Qt.AlignVCenter)
        aussen.addStretch(1)
        kopf = label("Bild hinein – Modell heraus", "titel_gross")
        mitte.addWidget(kopf)
        # Wer schon Projekte hat, will meist nur weiterschauen – nicht neu anfangen
        weiter = QHBoxLayout()
        weiter.setSpacing(8)
        weiter.addWidget(label("Oder weitermachen:", "dim"))
        for text, ziel in (("📋 Aufträge", "auftraege"), ("✅ Entscheiden", "abnahme"), ("📁 Projekt && Dateien", "projekt"),
                           ("🧊 3D-Ansicht", "ansicht")):
            b = knopf(text, "", lambda _=False, z=ziel: self.fenster.zeige(z))
            b.setCursor(Qt.PointingHandCursor)
            weiter.addWidget(b)
        weiter.addStretch(1)
        mitte.addLayout(weiter)
        mitte.addWidget(label("Im Projektbaum links ein Modell anklicken öffnet es direkt hier in der Werkstatt.", "dim", wort=True))
        mitte.addWidget(label("Zieh ein Bild hierher und sag, was daraus werden soll. Den Rest macht das Programm.", "text", wort=True))
        self.schritte = Schritte(["Bild hinein", "Wunsch sagen", "Kneten"])
        mitte.addWidget(self.schritte)
        self.ablage = Ablage("<b>Bild hierher ziehen</b><br><span style='font-size:15px; color:#c4bbe8'>oder klicken zum Auswählen · Strg+V fügt ein</span>", gross=True)
        self.ablage.setMinimumSize(620, 300)
        self.ablage.dateien.connect(self._dateien)
        self.ablage.geklickt.connect(self._waehle)
        mitte.addWidget(self.ablage)
        self.vorschau = QLabel()
        self.vorschau.setAlignment(Qt.AlignCenter)
        self.vorschau.setFixedHeight(220)
        self.vorschau.hide()
        mitte.addWidget(self.vorschau)
        self.dateiname = label("", "dim")
        mitte.addWidget(self.dateiname)
        mitte.addWidget(h3("Anweisung"))
        self.text = textfeld(hoehe=96, platzhalter="Was soll entstehen? z. B. „Wikinger-Axt mit Wolfskopf, Runen leuchten blau“ – 🎤 zum Diktieren")
        self.text.textChanged.connect(self._schritte_neu)
        mitte.addWidget(mit_mikro(self.text))
        self.kneten = knopf("🖐️ Kneten!", "primaer", wache(self.text, self._los, lambda: self.kneten, leer_ok=True),
                            ("Kneten!", "Startet sofort: Projekt, Modell und Auftrag legt das Programm selbst an.", "",
                             "Es braucht dafür nur ein Bild. Der Wunsch hilft, ist aber freiwillig."))
        eigenschaft(self.kneten, gross="true")
        self.kneten.setObjectName("schnell_kneten")
        mitte.addWidget(self.kneten)
        self.status = label("Erst ein Bild hineinziehen – dann leuchtet „Kneten!“. Läuft lokal, ohne Cloud.", "dim", wort=True)
        mitte.addWidget(self.status)
        self._schritte_neu()
        self.job = JobAnzeige(kontext)
        mitte.addWidget(self.job)
        QShortcut(QKeySequence.Paste, self, activated=self._einfuegen, context=Qt.WidgetWithChildrenShortcut)

    def _schritte_neu(self):
        fertig = set()
        if self.bild is not None:
            fertig.add(0)
            if self.text.toPlainText().strip():
                fertig.add(1)
        self.schritte.setze(fertig)
        self.kneten.setEnabled(self.bild is not None)

    def _waehle(self):
        p, _ = QFileDialog.getOpenFileName(self, "Bild wählen", "", "Bilder (*.png *.jpg *.jpeg *.webp *.bmp)")
        if p:
            self.setze_bild(Path(p))

    def _dateien(self, pfade):
        bilder = [p for p in pfade if Path(p).suffix.lower() in BILD]
        if bilder:
            self.setze_bild(Path(bilder[0]))
        else:
            self.status.setText("Für den Schnellstart bitte ein Bild (PNG, JPG, WebP). Andere Dateien gehen über den Import links.")
            self.fenster.importieren(pfade)

    def _einfuegen(self):
        img = QGuiApplication.clipboard().image()
        if img.isNull():
            return
        p = Path(tempfile.mkdtemp(prefix="knetomati_")) / "eingefuegt.png"
        img.save(str(p))
        self.setze_bild(p)

    def setze_bild(self, pfad: Path):
        self.bild = Path(pfad)
        pm = QPixmap(str(pfad))
        if not pm.isNull():
            self.vorschau.setPixmap(pm.scaled(QSize(600, 210), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.vorschau.show()
            self.ablage.setMinimumHeight(110)
            if self.ablage.hero:
                self.ablage.hero.hide()
        self.dateiname.setText("📷 " + self.bild.name)
        self.status.setText("Bild gewählt. Sag noch, was daraus werden soll – und los.")
        self._schritte_neu()

    def _los(self):
        if self.bild is None:
            self.status.setText("Bitte zuerst ein Bild hineinziehen.")
            return
        self.kneten.setEnabled(False)
        ok, text, info = schnellstart.schnellkneten(self.kontext, self.bild, self.text.toPlainText())
        self.kneten.setEnabled(True)
        self.status.setText(text)
        if ok:
            self.bild = None
            self.vorschau.hide()
            if self.ablage.hero:
                self.ablage.hero.show()
                self.ablage.setMinimumHeight(300)
            self.dateiname.setText("")
            self.text.clear()
            self._schritte_neu()
            self.kontext.meldung.emit("Kneten gestartet – du siehst das Ergebnis gleich in der 3D-Ansicht.")


# ---------------------------------------------------------------------------
# Was zu jedem Werkzeug rechts erklärt wird: (Überschrift, Satz)
HINWEISE = {
    "schieben": ("Bild ansehen", "Wähle oben ein Werkzeug. Mausrad = zoomen · Mitte oder Leertaste + Ziehen = verschieben."),
    "zuschneiden": ("Zuschneiden", "Zieh einen Rahmen um den Teil, der bleiben soll. Der Rest wird abgeschnitten."),
    "markieren": ("Markieren", "Zieh einen Kreis um eine Stelle und schreib dazu, was dort sein soll – die KI sieht dann genauer hin."),
    "pinsel": ("Pinsel", "Malt Farbe ins Bild. Damit korrigierst du falsche Farben oder übermalst Störendes, bevor geknetet wird."),
    "pipette": ("Pipette", "Klick ins Bild: Die Farbe an dieser Stelle wird zur Pinselfarbe. Danach malst du damit."),
    "radierer": ("Radierer", "Macht Stellen durchsichtig (Schachbrett). So entfernst du Reste vom Hintergrund."),
    "anpassen": ("Helligkeit und Farbe", "Regler ziehen, das Ergebnis siehst du sofort. „Anwenden“ übernimmt es ins Bild."),
    "freistellen": ("Freistellen", "Entfernt den Hintergrund automatisch (KI). Der KI-Motor startet dafür von selbst – beim ersten Mal dauert das etwa eine Minute."),
}
WERKZEUGE = (  # (Name, Beschriftung, Karte (Titel, Text, Kürzel, Mehr))
    ("zuschneiden", "✂️\nZuschneiden", ("Zuschneiden", "Rahmen aufziehen, Enter schneidet zu.", "C",
                                         "Alles außerhalb des Rahmens wird abgeschnitten. Mit Strg+Z holst du es zurück.")),
    ("markieren", "⭕\nMarkieren", ("Markieren", "Kreis aufziehen und dazuschreiben, was dort sein soll.", "M",
                                    "Die KI liest den Text und schaut an dieser Stelle genauer hin. Löschen: Kreis anklicken, dann Entf oder ✕.")),
    ("pinsel", "🖌️\nPinsel", ("Pinsel", "Malt Farbe ins Bild – zum Korrigieren von Farben oder Übermalen von Störendem.", "B",
                               "Alt + Klick nimmt eine Farbe aus dem Bild auf (Pipette).")),
    ("radierer", "🧽\nRadierer", ("Radierer", "Macht Stellen durchsichtig, z. B. Reste vom Hintergrund.", "E", "")),
    ("anpassen", "☀️\nHelligkeit", ("Helligkeit und Farbe", "Helligkeit, Kontrast und Sättigung ändern.", "H", "")),
    ("freistellen", "🪄\nFreistellen", ("Freistellen", "Hintergrund automatisch entfernen (KI).", "",
                                       "Der KI-Motor startet dafür bei Bedarf von selbst und beendet sich danach wieder.")),
)
KUERZEL = {"zuschneiden": "C", "markieren": "M", "pinsel": "B", "radierer": "E", "anpassen": "H", "pipette": "I"}

DETAIL_STUFEN = [("Wenig – 5 000 Dreiecke (Hintergrund)", 5000), ("Mittel – 20 000 Dreiecke", 20000),
                 ("Viel – 50 000 Dreiecke (Standard)", 50000), ("Alles – ohne Reduktion", 0)]
STANDARD_DETAIL = 50000


def _tausend(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _symbol_mit_stern(p: Path, haupt: bool) -> QPixmap:
    """Vorschau für die Eingaben-Liste; das Hauptbild bekommt ein oranges ★-Schild in die Ecke."""
    from PySide6.QtGui import QFont, QPainter
    pm = QPixmap(str(p)).scaled(132, 76, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    if not haupt or pm.isNull():
        return pm
    mal = QPainter(pm)
    mal.setRenderHint(QPainter.Antialiasing)
    mal.setPen(Qt.NoPen)
    mal.setBrush(QColor(FARBEN["accent"]))
    mal.drawRoundedRect(2, 2, 26, 22, 7, 7)
    f = QFont()
    f.setPixelSize(16)
    f.setBold(True)
    mal.setFont(f)
    mal.setPen(QColor(FARBEN["auf_akzent"]))
    mal.drawText(2, 2, 26, 22, Qt.AlignCenter, "★")
    mal.end()
    return pm


class _EingabenListe(QListWidget):
    """Die Eingaben (Quellen des Modells). Nimmt hineingezogene Dateien an – aus dem Dateimanager, der Anhangsliste oder der Galerie."""

    dateien = Signal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setObjectName("eingaben_liste")
        self.setTextElideMode(Qt.ElideLeft)            # Namen unterscheiden sich meist am Ende („…_vorn.png“, „…_seite.png“)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            eigenschaft(self, ziehen="true")

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        eigenschaft(self, ziehen="false")

    def dropEvent(self, e):
        eigenschaft(self, ziehen="false")
        pf = pfade_aus(e.mimeData())
        if pf:
            e.acceptProposedAction()
            self.dateien.emit(pf)


class _Werkbank(QWidget):
    _frei_status = Signal(str)            # Text aus dem Hintergrund-Thread

    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.hg = Hintergrund(self)
        self._pfad: Path | None = None
        self._frei_aktiv = False
        self._vor_frei: Path | None = None
        self._uebergabe_dialog = None
        self._ki_bau_dialog = None
        self._warn_dialog = None
        raster = QHBoxLayout(self)
        raster.setContentsMargins(0, 0, 0, 0)
        raster.setSpacing(10)

        # --- links: Eingaben
        links = rahmen("seite", "v", 8, (14, 14, 14, 14))
        links.setFixedWidth(204)
        links.layout().addWidget(h2("Eingaben"))
        self.eing_hinweis = label("Klick zeigt ein Bild im Editor. ★ = Hauptbild, das wird geknetet. Originale bleiben erhalten.",
                                  "unterzeile", wort=True)
        links.layout().addWidget(self.eing_hinweis)
        self.ablage = Ablage("⬇ Bild, Skizze, STL …<br>hierher ziehen<br><small>oder einfügen (Strg+V)</small>")
        self.ablage.dateien.connect(self.ablegen)
        self.ablage.geklickt.connect(self._waehle)
        links.layout().addWidget(self.ablage)
        self.liste = _EingabenListe()
        self.liste.dateien.connect(self.ablegen)
        self.liste.setViewMode(QListWidget.IconMode)
        self.liste.setIconSize(QSize(132, 76))
        self.liste.setGridSize(QSize(150, 112))
        self.liste.setResizeMode(QListWidget.Adjust)
        self.liste.setMovement(QListWidget.Static)
        self.liste.setWordWrap(True)
        self.liste.setMinimumHeight(200)
        self.liste.currentItemChanged.connect(self._eingabe_gewaehlt)
        self.liste.itemActivated.connect(self._eingabe_ansehen)
        links.layout().addWidget(self.liste, 1)
        self.anh_titel = h3("Anhänge vom Auftrag")
        links.layout().addWidget(self.anh_titel)
        self.anh_hinweis = label("Klick: im Editor zeigen · nach oben in „Eingaben“ ziehen: übernehmen · Doppelklick: groß", "klein", wort=True)
        links.layout().addWidget(self.anh_hinweis)
        self.anh = AnhangKacheln(36, mit_uebernehmen=True, liste=True)
        self.anh.setMinimumHeight(150)
        self.anh.ansehen.connect(self.anhang_ansehen)
        self.anh.uebernehmen.connect(self.anhang_uebernehmen)
        self.anh.gewaehlt.connect(self.zeige_bild)
        links.layout().addWidget(self.anh, 1)
        raster.addWidget(links)

        # --- Mitte: Werkzeugleiste + Bild
        mitte = QVBoxLayout()
        mitte.setSpacing(8)
        leiste = rahmen("leiste", "fluss", 4, (6, 6, 6, 6))
        self.werkzeuge = {}
        for name, text, tip in WERKZEUGE:
            b = knopf(text, "werkzeug_gross", checkbar=True, tip=tip)
            b.clicked.connect(lambda _=False, n=name: self._werkzeug_klick(n))
            leiste.layout().addWidget(b)
            self.werkzeuge[name] = b
        self.b_freistellen_leiste = self.werkzeuge["freistellen"]
        self.b_bild = knopf("🖼️\nBild", "werkzeug_gross", tip=("Bild", "Drehen, Spiegeln und Einpassen – selten gebraucht, darum im Menü."))
        self.b_bild.setMenu(self._baue_bild_menue())
        leiste.layout().addWidget(self.b_bild)
        mitte.addWidget(leiste)

        self.canvas = BildCanvas()
        self.canvas.zuschnitt_bereit.connect(lambda ok: self.b_zuschnitt.setEnabled(ok))
        self.canvas.markierung_gewaehlt.connect(self._markierung_gewaehlt)
        self.canvas.geaendert.connect(self._geaendert)
        self.canvas.anpassung_geaendert.connect(self._anpassung_synchron)
        self.canvas.farbe_aufgenommen.connect(self._farbe_aufgenommen)
        self.canvas.setAcceptDrops(True)                             # Bild auf den Editor ziehen = übernehmen
        self.canvas.installEventFilter(self)
        self.canvas.blaettern.connect(lambda s: self.bildleiste.blaettern(s))   # ← → blättern, wenn das Bild den Fokus hat
        # Bildleiste: alle Bilder (Eingaben + Anhangbilder), das Bild im Editor ist orange umrandet, ★ = Hauptbild
        self.bildleiste = Bildleiste()
        self.bildleiste.gewaehlt.connect(self.zeige_bild)
        self.bildleiste.hauptbild.connect(self.setze_hauptbild)
        self.bildleiste.ansicht.connect(self.setze_ansicht)
        self.bildleiste.ansehen.connect(self.anhang_ansehen)
        self.bildleiste.dateien.connect(self.ablegen)
        self.bildleiste.plus.connect(self._waehle)
        canvas_seite = QWidget()
        cs = QVBoxLayout(canvas_seite)
        cs.setContentsMargins(0, 0, 0, 0)
        cs.setSpacing(8)
        cs.addWidget(self.bildleiste)
        canvas_rahmen = rahmen("buehne", "v", 0, (0, 0, 0, 0))
        canvas_rahmen.layout().addWidget(self.canvas, 1)
        # Hinweis: eine KI-Sitzung baut gerade (Weg „Skript“) – über Leinwand und Galerie
        self.ki_hinweis = rahmen("ki_hinweis", "h", 10, (14, 8, 14, 8))
        self.ki_hinweis.setObjectName("werkstatt_ki_hinweis")
        self.ki_text = label("", "text", wort=True)
        self.ki_text.setTextFormat(Qt.RichText)
        self.ki_hinweis.layout().addWidget(label("🤖", "symbol_mittel"))
        ki_spalte = QVBoxLayout()
        ki_spalte.setSpacing(4)
        ki_spalte.addWidget(self.ki_text)
        self.ki_fortschritt = ki_fortschritt.KiFortschritt(rolle="text", balken_breite=260)   # PG1: Schritt 3/6, Balken
        ki_spalte.addWidget(self.ki_fortschritt)
        self.ki_hinweis.layout().addLayout(ki_spalte, 1)
        self.ki_hinweis.hide()
        mitte.addWidget(self.ki_hinweis)
        # Weg „Skript“: Hier wird nicht geknetet – eine KI-Sitzung baut. Ein Satz, was zu tun ist, und der Knopf dazu.
        self.skript_leiste = rahmen("ki_hinweis", "h", 10, (14, 8, 10, 8))
        self.skript_leiste.setObjectName("werkstatt_skript_leiste")
        self.skript_leiste.layout().addWidget(label("🤖", "symbol_mittel"), 0, Qt.AlignTop)
        self.skript_text = label("", "text", wort=True)
        self.skript_text.setTextFormat(Qt.RichText)
        self.skript_leiste.layout().addWidget(self.skript_text, 1)
        self.b_skript_bauen = knopf("🤖 Von KI bauen lassen", "primaer", lambda: self.ki_bauen_lassen(),
                                    ("Von KI bauen lassen", "Gibt den Auftrag frei und legt eine Übergabe-Notiz in die Zwischenablage. "
                                     "Die fügst du in deine KI-Sitzung ein – sie baut das Modell mit Blender."))
        self.b_skript_bauen.setObjectName("skript_bauen")
        self.skript_leiste.layout().addWidget(self.b_skript_bauen, 0, Qt.AlignVCenter)
        self.skript_leiste.hide()
        mitte.addWidget(self.skript_leiste)
        # Vorschau eines Anhangs auf der Leinwand – noch nicht übernommen
        self.vorschau_leiste = rahmen("vorschau_leiste", "h", 10, (14, 8, 10, 8))
        self.vorschau_leiste.setObjectName("werkstatt_vorschau_leiste")
        self.vorschau_text = label("", "text", wort=True)
        self.vorschau_text.setTextFormat(Qt.RichText)
        self.vorschau_leiste.layout().addWidget(self.vorschau_text, 1)
        self.b_vorschau_nehmen = knopf("🖐  Damit arbeiten", "primaer", lambda: self.vorschau_uebernehmen(),
                                       ("Damit arbeiten", "Übernimmt das Bild als Quelle (Kopie in quellen/) und macht es zur Eingabe.",
                                        "", "Das passiert auch von selbst, sobald du oben ein Werkzeug benutzt."))
        self.b_vorschau_alle = knopf("🖼  Alle Anhänge", klick=lambda: self.zeige_galerie(True),
                                     tip=("Alle Anhänge", "Zeigt alle Bilder und 3D-Modelle aus dem Auftrag groß."))
        self.vorschau_leiste.layout().addWidget(self.b_vorschau_alle)
        self.vorschau_leiste.layout().addWidget(self.b_vorschau_nehmen)
        self.vorschau_leiste.hide()
        cs.insertWidget(1, self.vorschau_leiste)
        # Bild ist da (eine Eingabe im Editor): klarer nächster Schritt bzw. welches Bild geknetet wird
        self.bereit_leiste = rahmen("bereit_leiste", "h", 10, (14, 8, 10, 8))
        self.bereit_leiste.setObjectName("werkstatt_bereit_leiste")
        self.bereit_symbol = label("✅", "symbol_mittel")
        self.bereit_leiste.layout().addWidget(self.bereit_symbol, 0, Qt.AlignTop)
        bereit_rechts = QVBoxLayout()                                 # oben der Satz in ganzer Breite, darunter die Knöpfe
        bereit_rechts.setSpacing(6)
        self.bereit_text = label("", "text", wort=True)
        self.bereit_text.setTextFormat(Qt.RichText)
        bereit_rechts.addWidget(self.bereit_text)
        bereit_knoepfe = QHBoxLayout()
        bereit_knoepfe.setSpacing(8)
        bereit_knoepfe.addStretch(1)
        bereit_rechts.addLayout(bereit_knoepfe)
        self.bereit_leiste.layout().addLayout(bereit_rechts, 1)
        self.b_ansicht = knopf("Ansicht ▾", tip=("Ansicht", "Was zeigt dieses Bild – vorn, seitlich, hinten …? Hilft dem KI-Assistenten, "
                                                 "mehrere Bilder richtig zu deuten. Geknetet wird trotzdem nur das Hauptbild."))
        self.b_ansicht.setObjectName("werkstatt_ansicht")
        self.b_ansicht.setMenu(QMenu(self.b_ansicht))
        self.b_haupt = knopf("★ Fürs Kneten nehmen", klick=lambda: self.setze_hauptbild(self.im_editor()),
                             tip=("Zum Hauptbild machen", "Geknetet wird immer genau ein Bild – das Hauptbild ★. Die anderen Bilder "
                                  "bleiben als Ansichten dabei (für dich und den KI-Assistenten)."))
        self.b_haupt.setObjectName("werkstatt_hauptbild")
        self.b_bereit_kneten = knopf("🖐 Jetzt kneten", "primaer", lambda: self._kneten_nach_diktat(self.b_bereit_kneten))
        self.b_bereit_kneten.setObjectName("bereit_kneten")
        self.b_bereit_ki = knopf("🤖 An die KI geben", klick=lambda: self._bereit_ki())
        self.b_bereit_ki.setObjectName("bereit_ki")
        for b_ in (self.b_ansicht, self.b_haupt, self.b_bereit_ki, self.b_bereit_kneten):
            bereit_knoepfe.addWidget(b_)
        self.bereit_leiste.hide()
        cs.insertWidget(2, self.bereit_leiste)
        # Bildcheck: Übersicht/Collage statt eines einzelnen Objekts? Warnt nur, blockiert nie.
        self.warn_leiste = rahmen("vorschau_leiste", "h", 10, (14, 8, 10, 8))
        self.warn_leiste.setObjectName("werkstatt_bildwarnung")
        self.warn_leiste.layout().addWidget(label("⚠", "symbol_mittel"), 0, Qt.AlignTop)
        self.warn_text = label("", "text", wort=True)
        self.warn_text.setTextFormat(Qt.RichText)
        self.warn_leiste.layout().addWidget(self.warn_text, 1)
        self.b_warn_zuschneiden = knopf("✂ Zuschneiden", "primaer", lambda: self.zuschneiden_oeffnen(),
                                        ("Zuschneiden", "Öffnet das Zuschneiden-Werkzeug: Zieh einen Rahmen um ein einzelnes Objekt, "
                                         "Enter schneidet zu. Das Original bleibt erhalten."))
        self.b_warn_zuschneiden.setObjectName("bildwarnung_zuschneiden")
        self.warn_leiste.layout().addWidget(self.b_warn_zuschneiden, 0, Qt.AlignVCenter)
        self.warn_leiste.hide()
        cs.insertWidget(3, self.warn_leiste)
        self._warnung: dict | None = None           # Bildcheck des Bildes im Editor
        cs.addWidget(canvas_rahmen, 1)
        self.mitte_stapel = QStackedWidget()                          # 0: Leinwand · 1: Anhänge groß bzw. „Noch keine Version“
        self.mitte_stapel.addWidget(canvas_seite)
        self.mitte_stapel.addWidget(self._baue_leerzustand())
        mitte.addWidget(self.mitte_stapel, 1)
        unten = rahmen("leiste_u", "h", 6, (10, 6, 6, 6))
        self.ansicht_hinweis = label("Mausrad zoomt · Mitte oder Leertaste + Ziehen verschiebt", "klein", wort=True)
        unten.layout().addWidget(self.ansicht_hinweis, 1)
        self.b_anhaenge = knopf("🖼 Anhänge", klick=lambda: self.zeige_galerie(self.mitte_stapel.currentIndex() == 0),
                                tip=("Anhänge vom Auftrag", "Wechselt zwischen dem Bild und der großen Ansicht aller Anhänge."))
        self.b_anhaenge.setObjectName("werkstatt_anhaenge_knopf")
        self.b_anhaenge.hide()
        unten.layout().addWidget(self.b_anhaenge)
        self.b_zurueck = knopf("↶", klick=lambda: self.canvas.rueckgaengig(), tip=("Rückgängig", "Nimmt die letzte Änderung zurück.", "Strg+Z"))
        self.b_vor = knopf("↷", klick=lambda: self.canvas.wiederholen(), tip=("Wiederholen", "Holt die zurückgenommene Änderung wieder.", "Strg+Y"))
        for b_ in (self.b_zurueck, self.b_vor):
            b_.setFixedWidth(40)
            b_.setStyleSheet('font-family: "DejaVu Sans"; font-size: 17px; padding: 3px 0;')
            unten.layout().addWidget(b_)
        unten.layout().addWidget(knopf("⤢", klick=lambda: (self.canvas.einpassen(), self.canvas.update()),
                                       tip=("Einpassen", "Zeigt das ganze Bild und setzt das Zoomen zurück.")))
        self.b_speichern = knopf("💾 Speichern", klick=self._speichern,
                                 tip=("Als Eingabe speichern", "Legt die bearbeitete Fassung als neue Eingabe ab. Das Original bleibt erhalten."))
        self.b_speichern.setEnabled(False)
        unten.layout().addWidget(self.b_speichern)
        mitte.addWidget(unten)
        raster.addLayout(mitte, 1)

        # --- rechts: oben die Einstellungen zum gewählten Werkzeug, darunter „Was soll entstehen?“
        aussen = rahmen("seiter", "v", 6, (14, 14, 14, 14))          # Rahmen: oben scrollbare Einstellungen, unten feste Knöpfe
        aussen.setFixedWidth(BREITE_RECHTS + 32)
        rechts = QWidget()
        rl = QVBoxLayout(rechts)
        rl.setContentsMargins(0, 0, 8, 0)
        rl.setSpacing(8)

        rl.addWidget(self._baue_auftrag_karte())                     # welches Modell, welcher Auftrag – immer sichtbar
        self.opt = rahmen("karte2", "v", 6, (12, 10, 12, 12))        # Werkzeug-Karte: ändert sich mit dem gewählten Werkzeug
        self.opt_titel = label("", "h2")
        self.opt.layout().addWidget(self.opt_titel)
        self.opt_hinweis = label("", "unterzeile", wort=True)
        self.opt.layout().addWidget(self.opt_hinweis)
        self.opt_stapel = QStackedWidget()
        self.opt_stapel.addWidget(QWidget())                         # 0: nichts weiter
        self.opt_stapel.addWidget(self._baue_zuschnitt_seite())      # 1
        self.opt_stapel.addWidget(self._baue_markier_seite())        # 2
        self.opt_stapel.addWidget(self._baue_mal_seite())            # 3: Pinsel, Radierer, Pipette
        self.opt_stapel.addWidget(self._baue_anpass_seite())         # 4: Helligkeit
        self.opt_stapel.addWidget(self._baue_frei_seite())           # 5: Freistellen
        self.opt.layout().addWidget(self.opt_stapel)
        rl.addWidget(self.opt)

        rl.addWidget(h2("Was soll entstehen?"))
        self.beschr = textfeld(hoehe=84, platzhalter="Deine Wünsche, z. B. „Wikinger-Axt mit Wolfskopf, Runen leuchten blau“")
        karte(self.beschr, "Deine Wünsche", "Das ist die Anweisung für die KI. Tippen oder sprechen.")
        rl.addWidget(mit_mikro(self.beschr))

        rl.addWidget(label("Qualität", "dim"))
        self.qual = Segment(["Schnell · Entwurf", "Gut · volle Details"], start=1,
                            tips=["Etwa 1 Minute. Zum Ausprobieren.", "Etwa 3 Minuten. Fürs fertige Modell."])
        rl.addWidget(self.qual)
        self.varianten = QSpinBox()
        self.varianten.setRange(1, 4)
        self.varianten.setFixedWidth(70)
        karte(self.varianten, "Versuche", "Wie viele Varianten die KI knetet (1–4). Jede sieht etwas anders aus, du suchst dir die beste aus.")
        rl.addWidget(zeile(label("Versuche", "dim"), "|", self.varianten))

        mehr = Einklappbar("Mehr Einstellungen")
        mehr.add(label("Detailgrad fürs Spiel", "dim"))
        self.ziel = QComboBox()
        karte(self.ziel, "Detailgrad fürs Spiel", "Wie viele Dreiecke das Modell höchstens bekommt. Weniger läuft flüssiger im Spiel, sieht aber gröber aus.")
        mehr.add(self.ziel)
        mehr.add(label("Wie entsteht das Modell?", "dim"))
        self.weg = Optionen([
            ("Aus dem Bild (KI)", True, ""),
            ("Mit Blender-Skript bauen", False, "kommt später – einfache Formen nach deinen Maßen, ganz ohne KI."),
            ("Eigene 3D-Datei übernehmen", False, "kommt später – du bringst ein fertiges Modell mit."),
            ("Fertiges Asset aus der Bibliothek", False, "kommt später – mit Prüfung der Lizenz.")])
        mehr.add(self.weg)
        mehr.add(label("Farben", "dim"))
        self.textur = Optionen([
            ("Farben aus dem Bild übernehmen", True, ""),
            ("Teamfarben / feste Farbplätze", False, "kommt später – Teile bekommen Farben, die du im Spiel tauschen kannst."),
            ("Echte Bildtextur (Nahansicht)", False, "kommt später – ein scharfes Bild auf der Oberfläche.")])
        mehr.add(self.textur)
        self.mehr = mehr
        rl.addWidget(mehr)

        rl.addStretch(1)
        rechts_scroll = QScrollArea()                                   # Einstellungen scrollbar, damit auch 1280×800 reicht
        rechts_scroll.setWidgetResizable(True)
        rechts_scroll.setFrameShape(QFrame.NoFrame)
        rechts_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rechts_scroll.setWidget(rechts)
        self.rechts_scroll = rechts_scroll
        fl = aussen.layout()
        fl.addWidget(rechts_scroll, 1)

        # feste Knöpfe unten – immer sichtbar
        self.gpu = rahmen("gpu", "h", 8, (8, 3, 8, 3))
        self.gpu_text = label("GPU: Status wird gelesen …", wort=True)
        self.gpu.layout().addWidget(self.gpu_text)
        fl.addWidget(self.gpu)
        self.b_ki_bauen = knopf("🤖 Von KI bauen lassen", "primaer", lambda: self.ki_bauen_lassen(),
                                ("Von KI bauen lassen", "Weg „Skript“: Gibt den Auftrag frei und legt eine Übergabe-Notiz (Projekt, Auftrag, Pfad) "
                                 "in die Zwischenablage. Füge sie in deine KI-Sitzung ein – sie baut das Modell mit Blender.", "",
                                 "Hier wird nichts geknetet."))
        eigenschaft(self.b_ki_bauen, gross="true")
        self.b_ki_bauen.setObjectName("ki_bauen")
        self.b_ki_bauen.hide()
        fl.addWidget(self.b_ki_bauen)
        self.b_kneten = knopf("🖐 Jetzt kneten", "primaer", lambda: self._kneten_nach_diktat(self.b_kneten),
                              ("Jetzt kneten", "Die KI baut aus deinem Bild ein 3D-Modell – hier auf deinem Rechner, etwa 1–2 Minuten.", "",
                               "Die Grafikkarte gehört dabei ganz dem Kneten."))
        eigenschaft(self.b_kneten, gross="true")
        self.b_kneten.setObjectName("kneten")
        fl.addWidget(self.b_kneten)
        self.kneten_info = label("", "klein", wort=True)              # welches Bild geknetet wird – nie raten müssen
        self.kneten_info.setObjectName("kneten_info")
        self.kneten_info.setTextFormat(Qt.RichText)
        fl.addWidget(self.kneten_info)
        self.b_kneten_neben = knopf("Trotzdem aus Bild kneten …", klick=lambda: self._kneten_nach_diktat(self.b_kneten_neben),
                                    tip=("Trotzdem aus Bild kneten", "Ein Skript-Auftrag soll eigentlich von einer KI-Sitzung gebaut werden. "
                                         "Kneten macht aus einem Bild eine KI-Form – vorher kommt eine Rückfrage."))
        self.b_kneten_neben.setObjectName("kneten_neben")
        self.b_kneten_neben.hide()
        fl.addWidget(self.b_kneten_neben)
        self.b_uebergabe = knopf("🤖 KI-Assistent beauftragen", klick=wache(self.beschr, self._uebergeben, lambda: self.b_uebergabe, leer_ok=True),
                                 tip=("KI-Assistent beauftragen", "Legt einen Auftrag an. Dein KI-Assistent (Claude Code / Codex) liest Wünsche und Markierungen, "
                                                                  "bearbeitet das Bild bei Bedarf und knetet dann. Du bekommst einen Satz zum Kopieren.",
                                      "", "Nichts startet von allein – der Assistent holt den Auftrag ab."))
        fl.addWidget(self.b_uebergabe)
        self.uebergabe_hinweis = label("", "ok", wort=True)
        self.uebergabe_hinweis.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.uebergabe_hinweis.hide()
        fl.addWidget(self.uebergabe_hinweis)
        self.job = JobAnzeige(kontext)
        fl.addWidget(self.job)
        raster.addWidget(aussen)

        self._laedt = False
        self._auftrag: dict | None = None
        self._auftrag_wunsch: tuple | None = None    # ((projekt, bereich, modell), auftrag_id) – aus „In der Werkstatt öffnen“
        self._anh_liste: list[dict] = []
        self._quell_info: dict[str, dict] = {}       # Datei → Eintrag aus quellen.json (Herkunft, Ansicht …)
        self._versionen: list = []
        self._anh_dialog = None
        self._vorschau: Path | None = None          # Anhang, der nur angesehen wird (noch nicht übernommen)
        self._galerie_gewollt = False               # Timo hat „Alle Anhänge“ gewählt
        self._mitte_schl = None
        self._ki_timer = QTimer(self)               # Wach-Sperren ändern sich von außen: Hinweis ab und zu neu lesen
        self._ki_timer.setInterval(20000)
        self._ki_timer.timeout.connect(lambda: self.isVisible() and (self._ki_hinweis_neu(), self._leisten_neu()))
        self._ki_timer.start()
        ki_fortschritt.stand().neu.connect(self._ki_stand_neu)      # PG1: Fortschritt der KI im Takt nachziehen
        self._speicher_timer = QTimer(self)
        self._speicher_timer.setSingleShot(True)
        self._speicher_timer.setInterval(400)
        self._speicher_timer.timeout.connect(self._speichere_alles)
        self.beschr.textChanged.connect(self._speicher_timer.start)
        for seg in (self.weg, self.qual, self.textur):
            seg.geaendert.connect(lambda _=0: self._speicher_timer.start())
        self.ziel.currentIndexChanged.connect(lambda _=0: self._speicher_timer.start())
        self.varianten.valueChanged.connect(lambda _=0: self._speicher_timer.start())
        QShortcut(QKeySequence.Paste, self, activated=self._einfuegen, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence.Undo, self, activated=lambda: self.canvas.rueckgaengig(), context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence.Redo, self, activated=lambda: self.canvas.wiederholen(), context=Qt.WidgetWithChildrenShortcut)
        for name, taste in KUERZEL.items():
            QShortcut(QKeySequence(taste), self, activated=lambda n=name: self._werkzeug_klick(n), context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=lambda: self._modus("schieben"), context=Qt.WidgetWithChildrenShortcut)
        kontext.auswahl_geaendert.connect(self.neu_laden)
        kontext.daten_geaendert.connect(self.neu_laden)
        kontext.status_neu.connect(self._gpu)
        self._frei_sek = 0
        self._frei_basis = ""
        self._frei_ticker = QTimer(self)
        self._frei_ticker.setInterval(1000)
        self._frei_ticker.timeout.connect(self._frei_tick)
        self._modus_name = "schieben"
        self._modus("schieben")
        self.neu_laden()

    # ---------- Aufbau-Helfer ----------
    def _baue_bild_menue(self) -> QMenu:
        m = QMenu(self)
        m.addAction("↻  Um 90° drehen", lambda: self._vor_aktion() and self.canvas.drehen(90))
        m.addAction("↔  Waagerecht spiegeln", lambda: self._vor_aktion() and self.canvas.spiegeln())
        m.addSeparator()
        m.addAction("⤢  Einpassen", lambda: (self.canvas.einpassen(), self.canvas.update()))
        return m

    def _seite_mit_layout(self, abstand=6):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 2, 0, 0)
        l.setSpacing(abstand)
        return w, l

    def _baue_zuschnitt_seite(self) -> QWidget:
        w, l = self._seite_mit_layout()
        self.b_zuschnitt = knopf("✓ Zuschnitt anwenden", "primaer", lambda: self.canvas.zuschnitt_anwenden(),
                                 ("Zuschnitt anwenden", "Schneidet das Bild auf den Rahmen zu.", "Enter"))
        self.b_zuschnitt.setEnabled(False)
        l.addWidget(self.b_zuschnitt)
        return w

    def _baue_markier_seite(self) -> QWidget:
        w, l = self._seite_mit_layout()
        self.mark_text = QLineEdit()
        self.mark_text.setPlaceholderText("Was soll an dieser Stelle sein?")
        self.mark_text.textChanged.connect(lambda t: self.canvas.markierung_text(t))
        self.mark_text.setEnabled(False)
        l.addWidget(label("Text zur gewählten Markierung", "dim"))
        l.addWidget(mit_mikro(self.mark_text))
        self.b_mark_loeschen = knopf("✕ Markierung löschen", "gefahr", lambda: self.canvas.markierung_loeschen(),
                                     ("Markierung löschen", "Löscht die gewählte Markierung. Gleich wirkt Entf, wenn du den Kreis angeklickt hast.", "Entf"))
        self.b_mark_loeschen.setEnabled(False)
        l.addWidget(self.b_mark_loeschen)
        l.addWidget(label("Kreis anklicken = auswählen · ✕ am Kreis oder Entf = löschen", "klein", wort=True))
        return w

    def _baue_mal_seite(self) -> QWidget:
        w, l = self._seite_mit_layout(8)
        self.farb_zeile = QWidget()
        fz = QHBoxLayout(self.farb_zeile)
        fz.setContentsMargins(0, 0, 0, 0)
        fz.setSpacing(8)
        self.farbfeld = QPushButton()                                  # große Farbfläche – ein Klick öffnet die Farbwahl
        self.farbfeld.setFixedSize(46, 32)
        self.farbfeld.setCursor(Qt.PointingHandCursor)
        self.farbfeld.clicked.connect(self._pinsel_farbe_waehlen)
        karte(self.farbfeld, "Pinselfarbe", "Klick öffnet die Farbwahl.")
        fz.addWidget(self.farbfeld)
        self.b_farbe = knopf("Farbe wählen", "farbe", self._pinsel_farbe_waehlen, ("Farbe wählen", "Öffnet die Farbwahl für den Pinsel."))
        self.b_pipette = knopf("💧 Pipette", "farbe", lambda: self._modus("pipette"),
                               ("Pipette", "Klick ins Bild nimmt die Farbe an dieser Stelle auf.", "I", "Im Pinsel-Modus geht das auch mit Alt + Klick."))
        fz.addWidget(self.b_farbe)
        fz.addWidget(self.b_pipette)
        fz.addStretch(1)
        l.addWidget(self.farb_zeile)
        self.groesse_zeile = QWidget()
        gz = QHBoxLayout(self.groesse_zeile)
        gz.setContentsMargins(0, 0, 0, 0)
        gz.setSpacing(8)
        gz.addWidget(label("Größe", "dim"))
        self.pinsel_regler = QSlider(Qt.Horizontal)
        self.pinsel_regler.setRange(1, 300)
        self.pinsel_regler.setValue(self.pinsel_start)
        self.pinsel_regler.setMinimumWidth(100)
        self.pinsel_wert = label(f"{self.pinsel_start} px", "dim")
        self.pinsel_wert.setMinimumWidth(48)
        self.pinsel_regler.valueChanged.connect(self._pinsel_groesse)
        gz.addWidget(self.pinsel_regler, 1)
        gz.addWidget(self.pinsel_wert)
        l.addWidget(self.groesse_zeile)
        self._farbfeld_setzen(QColor(FARBEN["accent"]))
        return w

    pinsel_start = 30

    def _baue_anpass_seite(self) -> QWidget:
        w, l = self._seite_mit_layout(4)
        self.regler = {}
        for schluessel, text in (("hell", "Helligkeit"), ("kontrast", "Kontrast"), ("saettigung", "Sättigung")):
            wert = label("0", "dim")
            wert.setAlignment(Qt.AlignRight)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(-100, 100)
            sl.setValue(0)
            sl.valueChanged.connect(lambda v, wl=wert: wl.setText(f"{v:+d}" if v else "0"))
            sl.valueChanged.connect(lambda _=0: self._regler_bewegt())
            sl.mouseDoubleClickEvent = lambda ev, s_=sl: s_.setValue(0)
            l.addWidget(zeile(label(text, "dim"), "|", wert))
            l.addWidget(sl)
            self.regler[schluessel] = (sl, wert)
        l.addWidget(zeile(knopf("Anwenden", "primaer", lambda: self.canvas.anpassung_anwenden(), ("Anwenden", "Übernimmt die Änderung ins Bild.")),
                          knopf("Zurücksetzen", klick=lambda: self.canvas.anpassung_zuruecksetzen(), tip=("Zurücksetzen", "Alle Regler auf 0.")), "|"))
        return w

    def _baue_frei_seite(self) -> QWidget:
        w, l = self._seite_mit_layout(8)
        self.b_freistellen = knopf("🪄 Hintergrund entfernen", "primaer", self._freistellen,
                                   ("Hintergrund entfernen", "Die KI schneidet das Motiv aus. Das Ergebnis wird zur neuen Eingabe, das Original bleibt.",
                                    "", "Der KI-Motor startet dafür bei Bedarf von selbst. Läuft gerade ein Kneten-Auftrag, geht es erst danach."))
        l.addWidget(self.b_freistellen)
        self.frei_leiste = QWidget()
        fl_ = QVBoxLayout(self.frei_leiste)
        fl_.setContentsMargins(0, 0, 0, 0)
        fl_.setSpacing(4)
        self.frei_text = label("", "ok", wort=True)
        self.frei_balken = QProgressBar()
        self.frei_balken.setRange(0, 0)                      # läuft hin und her, solange Zeit unbekannt
        fl_.addWidget(self.frei_text)
        fl_.addWidget(self.frei_balken)
        self.frei_leiste.hide()
        l.addWidget(self.frei_leiste)
        self.b_frei_zurueck = knopf("↶ Freistellen zurücknehmen", None, self._freistellen_zurueck,
                                    ("Freistellen zurücknehmen", "Nimmt wieder das Bild von vorher als Eingabe. Die freigestellte Fassung bleibt in der Liste."))
        self.b_frei_zurueck.hide()
        l.addWidget(self.b_frei_zurueck)
        self._frei_status.connect(self._frei_status_setzen)
        return w

    def _baue_auftrag_karte(self) -> QWidget:
        """Kopf rechts: welches Modell gerade offen ist und – falls vorhanden – der Auftrag dazu (Titel, Maße, Budget, Beschreibung)."""
        k = rahmen("karte2", "v", 4, (12, 10, 12, 12))
        k.setObjectName("werkstatt_auftrag")
        self.a_ort = label("", "klein", wort=True)
        k.layout().addWidget(self.a_ort)
        self.a_titel = label("", "h2", wort=True)
        k.layout().addWidget(self.a_titel)
        self.a_status = label("", "dim", wort=True)
        k.layout().addWidget(self.a_status)
        self.a_daten = QWidget()
        g = QGridLayout(self.a_daten)
        g.setContentsMargins(0, 2, 0, 0)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(2)
        g.setColumnStretch(1, 1)
        self.a_werte = {}
        for i, (schl, name) in enumerate((("masse", "Maße"), ("budget", "Budget"), ("absender", "Von"))):
            g.addWidget(label(name, "dim"), i, 0, Qt.AlignTop)
            w = label("", "fett", wort=True)
            self.a_werte[schl] = w
            g.addWidget(w, i, 1)
        k.layout().addWidget(self.a_daten)
        self.a_beschr = QPlainTextEdit()
        self.a_beschr.setObjectName("werkstatt_auftrag_text")
        self.a_beschr.setReadOnly(True)
        self.a_beschr.setFixedHeight(150)
        karte(self.a_beschr, "Beschreibung aus dem Auftrag", "Nur zum Lesen. Ändern geht unter „Aufträge“ → Bearbeiten.")
        k.layout().addWidget(self.a_beschr)
        self.b_a_frei = knopf("▶ Freigeben", "primaer", lambda: self._freigeben_klick(),
                              ("Auftrag freigeben", "Gibt den Auftrag zum Kneten bzw. Bauen frei."))
        self.b_a_liste = knopf("📋 Zum Auftrag", klick=self._zum_auftrag,
                               tip=("Zum Auftrag", "Zeigt den Auftrag in der Auftragstafel."))
        self.b_a_entscheiden = knopf("✅ Jetzt entscheiden", "primaer", lambda: self.fenster.zeige("abnahme"),
                                     ("Jetzt entscheiden", "Eine fertige Version wartet auf dich: ansehen, abnehmen oder nachbessern lassen."))
        self.b_a_entscheiden.setObjectName("werkstatt_entscheiden")
        self.a_knoepfe = zeile(self.b_a_frei, self.b_a_entscheiden, self.b_a_liste, "|")
        k.layout().addWidget(self.a_knoepfe)
        self.auftrag_karte = k
        return k

    def _baue_leerzustand(self) -> QWidget:
        """Statt einer leeren Fläche: „Noch keine Version“ mit den nächsten Schritten."""
        aussen = QScrollArea()
        aussen.setObjectName("werkstatt_leer")
        aussen.setWidgetResizable(True)
        aussen.setFrameShape(QFrame.NoFrame)
        innen = QWidget()
        aussen.setWidget(innen)
        h = QHBoxLayout(innen)
        h.addStretch(1)
        kk = rahmen("karte", "v", 6, (26, 18, 26, 20))
        kk.setMaximumWidth(640)
        self.leer_karte = kk
        self._leer_h = h
        h.addWidget(kk, 3, Qt.AlignVCenter)
        h.addStretch(1)
        l = kk.layout()
        self.leer_titel = label("Noch keine Version", "titel_gross")
        self.b_galerie_zurueck = knopf("← Zurück zum Bild", klick=lambda: self.zeige_galerie(False),
                                       tip=("Zurück zum Bild", "Zeigt wieder das Bild im Editor."))
        self.b_galerie_zurueck.setObjectName("galerie_zurueck")
        l.addWidget(zeile(self.leer_titel, "|", self.b_galerie_zurueck))
        self.leer_text = label("", "text", wort=True)
        l.addWidget(self.leer_text)
        # Die Anhänge des Auftrags groß – damit man gleich sieht, womit man arbeiten kann
        self.galerie_kopf = label("Vorhandenes aus dem Auftrag", "abschnitt")
        l.addWidget(self.galerie_kopf)
        self.galerie_hinweis = label("„Damit arbeiten“ öffnet ein Bild direkt im Bildeditor (Zuschneiden, Markieren, Pinsel …). "
                                     "Dabei entsteht eine Kopie in quellen/ – der Anhang selbst bleibt unverändert.", "dim", wort=True)
        l.addWidget(self.galerie_hinweis)
        self.galerie = AnhangGalerie()
        self.galerie.arbeiten.connect(self.anhang_arbeiten)
        self.galerie.ansehen.connect(self.anhang_ansehen)
        self.galerie.vergleich.connect(self.anhang_uebernehmen)
        self.galerie.zeigen.connect(self.zeige_bild)
        l.addWidget(self.galerie)
        self.leer_weiter = label("Oder:", "abschnitt")
        l.addWidget(self.leer_weiter)

        self._leer_koepfe = {}
        self._leer_reihe = []                           # (Überschrift, Titel) – nummeriert wird, was gerade sichtbar ist

        def schritt(nr, titel, text):
            kopf = label(f"{nr}  {titel}", "h3")
            l.addWidget(kopf)
            self._leer_reihe.append((kopf, titel))
            t = label(text, "dim", wort=True)
            l.addWidget(t)
            self._leer_koepfe[t] = kopf                # Überschrift wird mit ihrem Text zusammen ein-/ausgeblendet
            return t

        self.leer_s1 = schritt("①", "Referenzbild übernehmen", "Ein Bild aus den Anhängen wird eine Kopie in quellen/ und die Eingabe "
                                                             "zum Kneten. Der Anhang selbst bleibt unverändert.")
        self.b_leer_ref = knopf("🖼  Referenzbild übernehmen ▾", "primaer")
        self.b_leer_ref.setObjectName("leer_referenz")
        self.b_leer_ref.setMenu(QMenu(self.b_leer_ref))
        l.addWidget(self.b_leer_ref)
        kopf2 = label("②  Eigenes Bild hineinziehen", "h3")
        l.addWidget(kopf2)
        self._leer_reihe.append((kopf2, "Eigenes Bild hineinziehen"))
        self.leer_ablage = Ablage("⬇ <b>Foto, Skizze oder Zeichnung hierher ziehen</b><br><small>oder klicken zum Auswählen · Strg+V fügt ein</small>")
        self.leer_ablage.setMinimumHeight(70)
        self.leer_ablage.dateien.connect(self.ablegen)
        self.leer_ablage.geklickt.connect(self._waehle)
        l.addWidget(self.leer_ablage)
        self.leer_s3 = schritt("③", "Bestands-GLB ansehen oder übernehmen",
                               "Vorhandene Modelle aus den Anhängen in 3D ansehen oder als Vergleich/Quelle (fremd_asset) ins Modell kopieren.")
        self.b_leer_glb = knopf("🧊  In 3D ansehen ▾")
        self.b_leer_glb.setObjectName("leer_glb_ansehen")
        self.b_leer_glb.setMenu(QMenu(self.b_leer_glb))
        self.b_leer_glb_nehmen = knopf("⬇  Als Vergleich übernehmen ▾")
        self.b_leer_glb_nehmen.setObjectName("leer_glb_nehmen")
        self.b_leer_glb_nehmen.setMenu(QMenu(self.b_leer_glb_nehmen))
        self.leer_glb_zeile = zeile(self.b_leer_glb, self.b_leer_glb_nehmen, "|")
        l.addWidget(self.leer_glb_zeile)
        self.leer_s4 = schritt("④", "Auftrag freigeben", "")
        self.b_leer_frei = knopf("▶ Auftrag freigeben", None, lambda: self._freigeben_klick())
        self.b_leer_frei.setObjectName("leer_freigeben")
        l.addWidget(self.b_leer_frei)
        return aussen

    # ---------- Auftrag und Anhänge ----------
    def zeige_auftrag(self, auftrag_id: str):
        """Merkt sich, welcher Auftrag zum gewählten Modell gezeigt werden soll (sonst sucht die Werkbank selbst)."""
        k = self.kontext
        self._auftrag_wunsch = ((k.projekt, k.bereich, k.modell), auftrag_id)
        self.neu_laden()

    def _finde_auftrag(self) -> dict | None:
        k = self.kontext
        if not (k.projekt and k.bereich and k.modell):
            return None
        if self._auftrag_wunsch and self._auftrag_wunsch[0] == (k.projekt, k.bereich, k.modell):
            a = kern.wert("auftraege.lade", k.projekt, self._auftrag_wunsch[1], standard=None)
            if a:
                return a
        return kern.wert("auftraege.zum_modell", k.projekt, k.bereich, k.modell, standard=None)

    def _auftrag_zeigen(self, mj: dict, versionen: list, hat_bild: bool):
        from app.ui.ansicht_auftraege import STATUS_NAME, WEG_LANG, budget_text, masse_zeilen
        k = self.kontext
        a = self._auftrag
        name = mj.get("name") or k.modell
        self.auftrag_karte.setVisible(bool(k.modell))
        # Ohne Version ist nichts kaputt – das Modell ist nur noch nicht gebaut
        self.a_ort.setText(f"Modell {name} · Bereich {k.bereich}" + (f" · v{versionen[-1]}" if versionen else " · noch nicht gebaut"))
        if a is None:
            self.a_titel.setText(name)
            self.a_status.setText("Kein Auftrag zu diesem Modell.")
        else:
            self.a_titel.setText(a.get("titel", a["id"]))
            self.a_status.setText(f"Auftrag · {STATUS_NAME.get(a.get('status', ''), a.get('status', ''))} · "
                                  f"{WEG_LANG.get(a.get('weg', ''), a.get('weg', ''))}")
            self.a_werte["masse"].setText("\n".join(masse_zeilen(a)) or "keine Maße vorgegeben")
            self.a_werte["budget"].setText(budget_text(a, k.budgets().get(a.get("bereich", ""))))
            self.a_werte["absender"].setText(a.get("absender") or "–")
            text = (a.get("beschreibung") or "").strip() or "Keine Beschreibung."
            if self.a_beschr.toPlainText() != text:
                self.a_beschr.setPlainText(text)
        for w in (self.a_daten, self.a_beschr, self.a_knoepfe):
            w.setVisible(a is not None)
        darf = a is not None and a.get("status") in ("eingang", "zurueck")
        self.b_a_frei.setEnabled(darf)
        self.b_a_frei.setVisible(darf and not self._ist_skript())   # schon freigegeben: kein grauer Knopf (Status steht darüber);
                                                                     # Skript: „Von KI bauen lassen“ steht oben und rechts
        self.b_a_entscheiden.setVisible(a is not None and a.get("status") == "abnahme")
        self.b_leer_frei.setEnabled(darf)
        # Anhänge links (kleine Liste) und groß in der Mitte (Galerie)
        anh = self._anh_liste
        self.anh.setze(anh)
        self.anh.zeige_uebernommen(set(self._uebernommen_map()))
        for w in (self.anh_titel, self.anh_hinweis, self.anh):
            w.setVisible(bool(anh))
        bilder = [x for x in anh if x["art"] == "bild"]
        glbs = [x for x in anh if x["art"] == "3d"]
        uebernommen = self._uebernommen_map()
        haupt = anhang_ui.hauptbild(anh)
        self.galerie.setze(anh, {x["pfad"] for x in anh if x["pfad"] in uebernommen},
                           haupt["pfad"] if (haupt and len(bilder) > 1 and not hat_bild) else None)
        for w in (self.galerie_kopf, self.galerie_hinweis, self.galerie, self.leer_weiter):
            w.setVisible(bool(anh))
        self.leer_karte.setMaximumWidth(1500 if anh else 640)
        for i, f in enumerate((0, 1, 0) if anh else (1, 3, 1)):         # mit Galerie: ganze Breite, sonst mittige Karte
            self._leer_h.setStretch(i, f)
        self._leer_h.setAlignment(self.leer_karte, Qt.AlignTop if anh else Qt.AlignVCenter)
        # Texte – nie „Noch keine Version“ als Hauptbotschaft: immer der nächste Schritt
        titel_a = f"„{a.get('titel', a['id'])}“" if a is not None else f"„{name}“"
        if hat_bild or self._vorschau is not None:
            self.leer_titel.setText("Anhänge vom Auftrag")
            self.leer_text.setText("Alles, was mit dem Auftrag geliefert wurde. Klick auf ein Bild zeigt es im Editor, "
                                   "„Damit arbeiten“ übernimmt es. Modelle in 3D ansehen oder als Vergleich ablegen.")
        elif self._ki_baut():
            self.leer_titel.setText("Wird gerade gebaut – du musst nichts tun.")
            self.leer_text.setText(f"An {titel_a} arbeitet gerade dein KI-Assistent. Das fertige Modell erscheint unter „Entscheiden“. "
                                   "Du kannst trotzdem Bilder dazulegen.")
        elif versionen:
            self.leer_titel.setText(f"v{versionen[-1]} ist fertig – ohne Bild gebaut")
            self.leer_text.setText(f"{titel_a} hat schon ein 3D-Modell (siehe 3D-Ansicht). Willst du es aus einem Bild neu kneten, "
                                   "zieh ein Bild hierher.")
        else:
            self.leer_titel.setText("Fang mit einem Bild an")
            if a is not None and anh:
                self.leer_text.setText(f"{titel_a} bringt {len(anh)} Anhang{'' if len(anh) == 1 else 'e'} mit, aber kein Bild. "
                                       "Zieh ein Foto oder eine Skizze hinein – oder gib den Auftrag frei, dann baut dein KI-Assistent.")
            elif a is not None:
                self.leer_text.setText(f"{titel_a} ist angelegt. Zieh ein Foto oder eine Skizze hinein – oder gib den Auftrag frei.")
            else:
                self.leer_text.setText(f"Zu {titel_a} gibt es noch kein Bild. Zieh eins hinein, dann kann geknetet werden.")
        self._menue_fuellen(self.b_leer_ref, bilder, self.anhang_arbeiten, "🖼")
        self._menue_fuellen(self.b_leer_glb, glbs, self.anhang_ansehen, "🧊")
        self._menue_fuellen(self.b_leer_glb_nehmen, glbs, self.anhang_uebernehmen, "⬇")
        # Schritte ① und ③ stehen jetzt groß in der Galerie – die Menüknöpfe bleiben nur für Tastatur/Tests
        for w in (self.leer_s1, self._leer_koepfe[self.leer_s1], self.b_leer_ref,
                  self.leer_s3, self._leer_koepfe[self.leer_s3], self.leer_glb_zeile):
            w.setVisible(False)
        for w in (self.leer_s4, self._leer_koepfe[self.leer_s4], self.b_leer_frei):
            w.setVisible(a is not None)
        if a is not None:
            if a.get("weg") == "skript":
                self.leer_s4.setText("Weg „Skript“: Eine KI-Sitzung baut das Modell mit Blender. Der Knopf gibt frei und legt "
                                     "die Übergabe-Notiz in die Zwischenablage. Das Programm knetet hier nichts.")
                self.b_leer_frei.setText("🤖 Von KI bauen lassen")
            else:
                self.leer_s4.setText("Freigegebene KI-Aufträge mit Bild knetet das Programm von selbst, sobald die Grafikkarte frei ist.")
                self.b_leer_frei.setText("▶ Freigeben – kneten lassen")
            if not darf:
                self.leer_s4.setText(f"Der Auftrag steht schon auf „{STATUS_NAME.get(a.get('status', ''), a.get('status', ''))}“ – "
                                     "von dir ist dafür nichts mehr nötig.")
        nr = 0
        for kopf, titel in self._leer_reihe:
            if not kopf.isHidden():
                kopf.setText(f"{'①②③④⑤'[nr]}  {titel}")
                nr += 1
        self._ki_hinweis_neu()
        self._mitte_zeigen()

    def _mitte_zeigen(self):
        """Leinwand oder Galerie/Leerzustand – plus Bildleiste, Vorschau- bzw. Bereit-Leiste und Umschaltknöpfe passend dazu."""
        k = self.kontext
        bild_da = self._vorschau is not None or bool(self._quellbilder())
        anh = self._anh_liste
        if not k.modell:
            seite = 0
        elif self._galerie_gewollt and anh:
            seite = 1
        else:
            seite = 0 if bild_da else 1
        self.mitte_stapel.setCurrentIndex(seite)
        self.vorschau_leiste.setVisible(seite == 0 and self._vorschau is not None)
        if self._vorschau is not None:
            bilder = [x["pfad"] for x in anh if x["art"] == "bild"]
            nr = (f" · Bild {bilder.index(str(self._vorschau)) + 1} von {len(bilder)}"
                  if str(self._vorschau) in bilder and len(bilder) > 1 else "")
            weiter = "Anderes Bild: oben anklicken oder ← →. " if len(self.bildleiste.pfade()) > 1 else ""
            if self._ist_skript():                        # Skript: Anhänge sind Vorlagen für die KI – nichts zu übernehmen
                self.vorschau_text.setText(f"<b>Vorschau: {self._vorschau.name}</b>{nr} – Vorlage für die KI-Sitzung.<br>"
                                           f"<span style='font-size:13px'>{weiter}Übernehmen ist nicht nötig: Die KI sieht alle "
                                           "Anhänge.</span>")
            else:
                self.vorschau_text.setText(f"<b>Vorschau: {self._vorschau.name}</b>{nr} – noch nicht übernommen.<br>"
                                           f"<span style='font-size:13px'>{weiter}„Damit arbeiten“ oder ein Werkzeug "
                                           "übernimmt es.</span>")
        self.b_vorschau_nehmen.setVisible(not self._ist_skript())
        self.b_vorschau_alle.setVisible(len(anh) > 1)
        self.b_vorschau_alle.setText(f"🖼  Alle Anhänge ({len(anh)})")
        self.b_anhaenge.setVisible(bool(anh) and bild_da)
        self.b_anhaenge.setText(f"🖼 Anhänge ({len(anh)})" if seite == 0 else "🖊 Zum Bild")
        self.b_galerie_zurueck.setVisible(seite == 1 and bild_da)
        self._leisten_neu(seite)

    # ---------- Welches Bild ist im Editor, welches wird geknetet? ----------
    def _quellbilder(self) -> list[Path]:
        return [Path(self.liste.item(i).data(Qt.UserRole)) for i in range(self.liste.count())
                if Path(self.liste.item(i).data(Qt.UserRole)).suffix.lower() in BILD]

    def _hauptbild(self) -> Path | None:
        """Das Bild, das geknetet wird: „eingabe“ aus modell.json, sofern es als Quelle vorliegt."""
        k = self.kontext
        md = k.modell_dir()
        if md is None or not k.modell:
            return None
        name = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}).get("eingabe")
        p = md / "quellen" / name if name else None
        return p if (p is not None and p.is_file() and p.suffix.lower() in BILD) else None

    def im_editor(self) -> Path | None:
        """Pfad des Bildes, das gerade im Editor steht (Eingabe oder Anhang-Vorschau)."""
        if self._vorschau is not None:
            return self._vorschau
        return self._pfad if (self._pfad is not None and self.canvas.hat_bild()) else None

    def _leisten_neu(self, seite: int | None = None):
        """Bildleiste, Markierung in Liste/Anhängen/Galerie, Bereit-Leiste und Knet-Hinweis an das Bild im Editor angleichen."""
        k = self.kontext
        seite = self.mitte_stapel.currentIndex() if seite is None else seite
        haupt = self._hauptbild()
        jetzt = self.im_editor()
        info = self._quell_info
        eintraege = [{"pfad": p, "art": "quelle", "haupt": p == haupt, "ansicht": info.get(p.name, {}).get("ansicht", "")}
                     for p in self._quellbilder()]
        uebern = self._uebernommen_map()
        eintraege += [{"pfad": x["pfad"], "art": "anhang", "haupt": False} for x in self._anh_liste
                      if x["art"] == "bild" and x["pfad"] not in uebern]
        self.bildleiste.setze(eintraege, jetzt)
        self.bildleiste.setVisible(bool(k.modell) and bool(eintraege))
        self.anh.markiere(self._vorschau)
        self.galerie.markiere(str(jetzt) if jetzt is not None and self._vorschau is not None else
                              next((o for o, q in uebern.items() if jetzt is not None and q == jetzt), None))
        # Bereit-Leiste: nur, wenn eine Eingabe im Editor steht (Vorschau hat ihre eigene Leiste)
        quelle = jetzt if (jetzt is not None and self._vorschau is None) else None
        baut = self._ki_baut()
        skript = self._ist_skript()
        # Bildcheck (Übersicht/Collage?) für das Bild im Editor – beim Weg „Skript“ erst, wenn doch geknetet werden soll
        self._warnung = None
        if jetzt is not None and seite == 0:
            w = kern.wert("bildcheck.pruefen", str(jetzt), standard=None)
            self._warnung = w if (w and w.get("warnen")) else None
        warn = self._warnung is not None and not skript
        if warn:
            gruende = "Erkannt: " + " · ".join(g.get("kurz") or g["text"] for g in self._warnung["gruende"])
            self.warn_text.setText(f"<b>{self._warnung['text']}</b><br><span style='font-size:13px'>{gruende}</span>")
        self.warn_leiste.setVisible(warn)
        zeigen = seite == 0 and quelle is not None
        if quelle is not None:
            ansicht = info.get(quelle.name, {}).get("ansicht", "")
            self.b_ansicht.setText(("Ansicht: " + ANSICHTEN[ansicht] if ansicht in ANSICHTEN else "Ansicht") + " ▾")
            m = self.b_ansicht.menu()
            m.clear()
            for schl, name in [("", "keine Angabe"), *ANSICHTEN.items()]:
                m.addAction(("✓ " if schl == ansicht else "    ") + name, lambda s=schl, p=quelle: self.setze_ansicht(p, s))
            mehrere = len(eintraege) > 1
            self.b_ansicht.setVisible(mehrere)
            ist_haupt = haupt is not None and quelle == haupt
            self.b_haupt.setVisible(not ist_haupt)
            a = self._auftrag
            frei = a is not None and a.get("status") in OFFEN
            self.b_bereit_ki.setText("▶ Freigeben" if frei else "🤖 An die KI geben")
            self.b_bereit_ki.setVisible(a is None or frei)
            if skript:
                # Weg „Skript“: nichts von „jetzt kneten“ – die Bilder sind Vorlagen für die KI-Sitzung
                eigenschaft(self.bereit_leiste, rolle="vorschau_leiste")
                self.bereit_symbol.setText("🖼")
                self.bereit_text.setText(f"<b>Im Editor: {quelle.name}</b> – Vorlage für die KI-Sitzung.<br>"
                                         "<span style='font-size:13px'>Die KI sieht alle Bilder. Sag ihr mit „Ansicht“, was ein Bild "
                                         "zeigt (vorn, seitlich …).</span>")
                self.b_bereit_kneten.hide()
                self.b_bereit_ki.hide()
                self.b_haupt.hide()
                zeigen = zeigen and mehrere
            elif not ist_haupt:
                eigenschaft(self.bereit_leiste, rolle="vorschau_leiste")
                self.bereit_symbol.setText("🖼")
                self.bereit_text.setText(f"<b>Im Editor: {quelle.name}</b>"
                                         + (f" – geknetet wird ★ {haupt.name}." if haupt is not None else ".")
                                         + "<br><span style='font-size:13px'>Dieses Bild ist eine weitere Ansicht. "
                                         "Soll es geknetet werden, mach es zum Hauptbild.</span>")
                self.b_bereit_kneten.hide()
                self.b_bereit_ki.hide()
            elif not self._versionen:
                zeigen = zeigen and not baut and not warn  # „Wird gebaut“ bzw. die Bildwarnung steht schon da – keine zweite Aufforderung
                eigenschaft(self.bereit_leiste, rolle="bereit_leiste")
                self.bereit_symbol.setText("✅")
                wie = ("„Freigeben“: dein KI-Assistent baut es. „Jetzt kneten“: die KI knetet es hier aus dem Bild (1–3 Min.)."
                       if frei and a.get("weg") == "skript" else
                       "„Jetzt kneten“ baut das Modell hier auf deinem Rechner (1–3 Min.). Vorher zuschneiden oder markieren geht auch.")
                self.bereit_text.setText("<b>Bild bereit – jetzt kneten oder an die KI geben</b><br>"
                                         f"<span style='font-size:13px'>{'★ ' + quelle.name + ' ist das Hauptbild. ' if mehrere else ''}"
                                         f"{wie}</span>")
                self.b_bereit_kneten.show()
            else:
                eigenschaft(self.bereit_leiste, rolle="bereit_leiste")
                self.bereit_symbol.setText("★")
                self.bereit_text.setText(f"<b>Im Editor: {quelle.name}</b> – das Hauptbild fürs Kneten.<br>"
                                         f"<span style='font-size:13px'>v{self._versionen[-1]} ist schon gebaut. Neu kneten legt eine "
                                         "weitere Version an, die alte bleibt.</span>")
                self.b_bereit_kneten.hide()
                self.b_bereit_ki.hide()
        self.bereit_leiste.setVisible(zeigen)
        # Rechts unter „Jetzt kneten“: welches Bild genommen wird
        if haupt is not None:
            self.kneten_info.setText(f"Geknetet wird ★ <b>{haupt.name}</b>" + (" (das Bild im Editor)." if haupt == jetzt else "."))
        elif jetzt is not None:
            self.kneten_info.setText(f"Geknetet wird <b>{jetzt.name}</b>"
                                     + (" – es wird dabei übernommen." if self._vorschau is not None else "."))
        else:
            self.kneten_info.setText("Erst ein Bild hineinziehen oder links eins wählen.")
        self.b_kneten.setEnabled(haupt is not None or jetzt is not None)
        self.b_kneten_neben.setEnabled(self.b_kneten.isEnabled())
        a = self._auftrag
        bauen = skript and a.get("status") in (*OFFEN, "freigegeben", "in_arbeit")
        self.b_ki_bauen.setVisible(bauen)
        self.b_ki_bauen.setText("🤖 Von KI bauen lassen" if (skript and a.get("status") in OFFEN) else "📋 Übergabe-Notiz kopieren")
        self.b_kneten.setVisible(not skript)
        self.b_kneten_neben.setVisible(skript)
        self.b_uebergabe.setVisible(not skript)            # „KI-Assistent beauftragen“ ist beim Skript-Weg dasselbe wie oben
        if skript:
            self.kneten_info.setText("Diesen Auftrag baut eine KI-Sitzung mit Blender. Kneten aus dem Bild nur, wenn du es "
                                     "wirklich willst.")

    def _uebernommen_map(self) -> dict[str, Path]:
        """Anhang-Pfad → Quelle im Modell, für alle schon übernommenen Anhänge.

        Erkannt am gespeicherten Original – oder, falls der Projektordner umgezogen ist, an gleichem Dateinamen mit Herkunft „auftrag“."""
        import json
        md = self.kontext.modell_dir()
        if md is None:
            return {}
        try:
            qs = json.loads((md / "quellen" / "quellen.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        out: dict[str, Path] = {}
        namen = {Path(x["pfad"]).name: x["pfad"] for x in self._anh_liste}
        for q in qs if isinstance(qs, list) else []:
            if not isinstance(q, dict) or not q.get("datei") or not (md / "quellen" / q["datei"]).is_file():
                continue
            o = q.get("original")
            if o:
                out[str(o)] = md / "quellen" / q["datei"]
                if q.get("herkunft") == "auftrag" and Path(o).name in namen and namen[Path(o).name] not in out:
                    out[namen[Path(o).name]] = md / "quellen" / q["datei"]
        return out

    def _uebernommene(self) -> set[str]:
        """Originalpfade der Anhänge, die schon als Quelle im Modell liegen."""
        return set(self._uebernommen_map())

    def zeige_bild(self, pfad) -> bool:
        """Ein Bild in den Editor holen – egal ob aus Bildleiste, Eingaben, Anhangsliste oder Galerie.

        Eingaben werden direkt gezeigt; Anhänge nur als Vorschau (kopiert wird erst bei einer Aktion). Ein schon übernommener
        Anhang zeigt seine Kopie. Ungespeicherte Änderungen am bisherigen Bild werden vorher als neue Fassung gesichert."""
        md = self.kontext.modell_dir()
        if md is None or not pfad:
            return False
        p = Path(pfad)
        if p.parent != md / "quellen":
            p = self._uebernommen_map().get(str(p), p)
        self._galerie_gewollt = False
        if p == self.im_editor():
            self._mitte_zeigen()
            return True
        self._vor_wechsel()
        if p.parent == md / "quellen":
            ok = self._waehle_quelle(p)
        else:
            if p.suffix.lower() not in BILD or not self.canvas.lade(str(p)):
                self._mitte_zeigen()
                return False
            self._vorschau, self._pfad = p, None
            self._anpassung_synchron()
            self.b_speichern.setEnabled(False)
            self.liste.blockSignals(True)
            self.liste.setCurrentRow(-1)
            self.liste.clearSelection()
            self.liste.blockSignals(False)
            ok = True
        self._mitte_zeigen()
        return ok

    def _vor_wechsel(self):
        """Vor einem Bildwechsel: offene Markierungen sofort schreiben, Pixel-Änderungen als neue Fassung sichern."""
        if self._speicher_timer.isActive():
            self._speicher_timer.stop()
            self._speichere_alles()
        self._aenderungen_sichern()

    def _aenderungen_sichern(self) -> Path | None:
        c = self.canvas
        if self._vorschau is not None or self._pfad is None or not c.hat_bild() or not (c.bild_geaendert or c.anpassung_offen()):
            return None
        c.anpassung_anwenden()
        alt = self._pfad
        neu = self._quelle_anlegen(c.als_bild(), self._name_bearbeitet(alt), "bearbeitet", mit_markierungen=True, von=alt)
        if neu is not None:
            c.bild_geaendert = False
            self.kontext.meldung.emit(f"Deine Änderungen an „{alt.name}“ sind als „{neu.name}“ gespeichert – das Original bleibt.")
            QTimer.singleShot(0, self.kontext.aktualisieren)
        return neu

    @staticmethod
    def _name_bearbeitet(alt: Path | None) -> str:
        stamm = alt.stem if alt else "eingabe"
        return (stamm if stamm.endswith("_bearbeitet") else stamm + "_bearbeitet") + ".png"

    def setze_hauptbild(self, pfad) -> Path | None:
        """★ Dieses Bild wird geknetet. Ein Anhang wird dafür übernommen."""
        k = self.kontext
        md = k.modell_dir()
        if md is None or not pfad:
            return None
        p = Path(pfad)
        if p.parent != md / "quellen":
            p = self.anhang_uebernehmen(p, zeigen=False, melden=False)
            if p is None:
                return None
        kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"eingabe": p.name})
        k.aktualisieren()
        k.meldung.emit(f"★ „{p.name}“ ist jetzt das Hauptbild – dieses Bild wird geknetet.")
        return p

    def setze_ansicht(self, pfad, ansicht: str):
        k = self.kontext
        md = k.modell_dir()
        if md is None or not pfad or Path(pfad).parent != md / "quellen":
            return                                        # Ansicht gibt es nur für übernommene Bilder
        ok, e = kern.rufe("import_dateien.ansicht_setzen", k.projekt, k.bereich, k.modell, Path(pfad).name, ansicht)
        if not ok:
            k.meldung.emit("Ansicht nicht gespeichert: " + str(e))
            return
        k.aktualisieren()

    def _bereit_ki(self):
        """Knopf in der Bereit-Leiste: offenen Auftrag freigeben – oder (ohne Auftrag) an den KI-Assistenten geben."""
        a = self._auftrag
        if a is not None and a.get("status") in ("eingang", "zurueck"):
            self.auftrag_freigeben()
        else:
            self._uebergeben()

    def ablegen(self, pfade) -> list[Path]:
        """Hineingezogene Dateien: Anhänge des Auftrags werden direkt übernommen, eigene Bilder gehen über den Import.

        Mehrere Bilder werden alle Eingaben (Ansichten); das zuletzt abgelegte Bild kommt in den Editor."""
        k = self.kontext
        md = k.modell_dir()
        if md is None:
            self._import(pfade)
            return []
        anh = {str(Path(x["pfad"])) for x in self._anh_liste}
        neu: list[Path] = []
        fremd = []
        for p in map(Path, pfade):
            if p.parent == md / "quellen":
                neu.append(p)                                        # liegt schon im Modell: nur zeigen
            elif str(p) in anh:
                z = self.anhang_uebernehmen(p, zeigen=False)
                if z is not None and z.suffix.lower() in BILD:
                    neu.append(z)
            else:
                fremd.append(str(p))
        if fremd:
            vorher = set((md / "quellen").iterdir()) if (md / "quellen").is_dir() else set()
            self._import(fremd)
            nachher = set((md / "quellen").iterdir()) if (md / "quellen").is_dir() else set()
            neu += sorted(p for p in nachher - vorher if p.suffix.lower() in BILD)
            k.aktualisieren()
        if neu:
            self.zeige_bild(neu[-1])
        return neu

    def eventFilter(self, obj, ev):
        """Bild auf den Editor ziehen: wie in die Eingaben."""
        if obj is self.canvas:
            t = ev.type()
            if t in (QEvent.DragEnter, QEvent.DragMove) and ev.mimeData().hasUrls():
                ev.acceptProposedAction()
                if t == QEvent.DragEnter and not self._frei_aktiv:
                    self.canvas.setze_beschaeftigt("⬇ Loslassen – wird als Eingabe übernommen")
                return True
            if t == QEvent.DragLeave:
                if not self._frei_aktiv:
                    self.canvas.setze_beschaeftigt("")
                return True
            if t == QEvent.Drop:
                if not self._frei_aktiv:
                    self.canvas.setze_beschaeftigt("")
                pf = pfade_aus(ev.mimeData())
                if pf:
                    ev.acceptProposedAction()
                    QTimer.singleShot(0, lambda: self.ablegen(pf))     # erst das Ziehen beenden, dann ggf. Dialog
                return True
        return super().eventFilter(obj, ev)

    def zeige_galerie(self, an: bool = True):
        """Anhänge groß zeigen (an) bzw. zurück zur Leinwand."""
        self._galerie_gewollt = bool(an) and bool(self._anh_liste)
        self._mitte_zeigen()

    def _ki_info(self) -> dict:
        a = self._auftrag
        return (kern.wert("auftraege.ki_bearbeitung", a, standard=None) or {}) if a else {}

    def _ki_baut(self, info: dict | None = None) -> bool:
        """Baut gerade eine KI-Sitzung an diesem Modell? Genau eingetragen – oder beim Weg „Skript“ irgendeine aktive Sitzung."""
        a = self._auftrag
        info = self._ki_info() if info is None else info
        st = info.get("stufe")
        return st == "auftrag" or (st == "allgemein" and a is not None and a.get("weg") == "skript")

    def _ki_eintrag(self) -> dict | None:
        """PG1: Fortschritt der KI-Sitzung zu diesem Auftrag bzw. Modell (aus dem gemeinsamen Stand)."""
        k, a = self.kontext, self._auftrag
        st = ki_fortschritt.stand()
        return st.zum_auftrag(k.projekt, a.get("id")) if a else st.zum_modell(k.projekt, k.bereich, k.modell)

    def _ki_stand_neu(self, _daten=None):
        if not self.isVisible():
            return
        e = self._ki_eintrag()
        if bool(e and not e.get("gemeldet_fehlt")) != (self.ki_fortschritt.eintrag is not None and
                                                       not self.ki_fortschritt.eintrag.get("gemeldet_fehlt")):
            self._ki_hinweis_neu()                  # KI hat angefangen bzw. aufgehört: Hinweis ganz neu
        elif self.ki_hinweis.isVisible():
            self.ki_fortschritt.setze(e)

    def _ki_hinweis_neu(self):
        """„Wird gerade gebaut – du musst nichts tun.“ – aus dem Feld „bearbeitung“, dem Status oder den Wach-Sperren."""
        info = self._ki_info()
        e = self._ki_eintrag()
        if e and not e.get("gemeldet_fehlt"):       # frische Meldung (der geladene Auftrag kann älter sein)
            info = {"stufe": "auftrag", "wer": [e["wer"]] if e.get("wer") else [], "seit": e.get("seit")}
        text = ""
        if self._ki_baut(info):
            wer = ", ".join(info.get("wer") or [])
            if info.get("stufe") == "auftrag":
                seit = f" seit {str(info['seit'])[11:16]} Uhr" if info.get("seit") else ""
                genauer = f"{wer} baut das Modell{seit}." if wer else f"Eine KI-Sitzung baut das Modell{seit}."
            else:
                genauer = (f"Gerade aktiv: {wer}. Welche Sitzung genau diesen Auftrag baut, ist nicht eingetragen – "
                           "frag nach, bevor du ihn noch einmal vergibst.")
            text = ("<b>Wird gerade gebaut – du musst nichts tun.</b><br><span style='font-size:13px'>"
                    f"{genauer} Das fertige Modell erscheint unter „Entscheiden“. Schauen und Bilder vorbereiten geht trotzdem.</span>")
        self.ki_text.setText(text)
        self.ki_fortschritt.setze(e if text else None)
        self.ki_hinweis.setVisible(bool(text))
        self._skript_leiste_neu(bool(text))

    @staticmethod
    def _menue_fuellen(b, eintraege: list[dict], aktion, symbol: str):
        m = b.menu()
        m.clear()
        for x in eintraege:
            m.addAction(f"{symbol}  {x['datei']}", lambda p=x["pfad"]: aktion(p))
        b.setEnabled(bool(eintraege))

    def anhang_ansehen(self, pfad):
        """Anhang (oder GLB-Quelle) nur ansehen: Bild, 3D oder Text in einem eigenen Fenster."""
        self._anh_dialog = anhang_ui.zeige(self.window(), pfad)
        return self._anh_dialog

    def _eingabe_ansehen(self, item):
        """Doppelklick auf eine Eingabe: 3D-Quellen (GLB) im Viewer zeigen; Bilder sind ja schon auf der Leinwand."""
        if item is not None and Path(item.data(Qt.UserRole)).suffix.lower() in (".glb", ".gltf"):
            self.anhang_ansehen(item.data(Qt.UserRole))

    def anhang_uebernehmen(self, pfad, zeigen: bool = True, melden: bool = True) -> Path | None:
        """Bild bzw. GLB aus den Anhängen als Quelle ins Modell kopieren (über den normalen Import, Original bleibt).

        Ein Bild wird Hauptbild fürs Kneten, wenn es noch keins gibt – sonst eine weitere Ansicht. Mit ``zeigen`` kommt es in den
        Editor. Schon übernommene Dateien werden nicht doppelt kopiert."""
        from core.dienste.lizenzen import PROJEKT
        k = self.kontext
        md = k.modell_dir()
        if md is None:
            return None
        p = Path(pfad)
        bild = p.suffix.lower() in BILD
        ziel = self._uebernommen_map().get(str(p))
        neu = ziel is None
        if neu:
            ok, e = kern.rufe("import_dateien.importieren", k.projekt, k.bereich, k.modell, str(p),
                              "ki_eingabe" if bild else "fremd_asset", None, "auftrag", PROJEKT)
            if not ok:
                k.meldung.emit("Übernehmen nicht möglich: " + str(e))
                return None
            ziel = md / "quellen" / e["datei"]
        haupt = self._hauptbild()
        wird_haupt = bild and haupt is None
        if wird_haupt:
            kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"eingabe": ziel.name})
            haupt = ziel
        k.aktualisieren()
        if bild and zeigen:
            self.zeige_bild(ziel)
        if melden:
            schon = "" if neu else " (war schon übernommen)"
            if not bild:
                k.meldung.emit(f"„{p.name}“ liegt als Vergleich in den Quellen{schon}.")
            elif haupt == ziel:
                k.meldung.emit(f"„{p.name}“ ist übernommen{schon} – das ist das Hauptbild fürs Kneten.")
            else:
                k.meldung.emit(f"„{p.name}“ ist übernommen{schon} – als weitere Ansicht. Geknetet wird weiter ★ {haupt.name}.")
        protokoll.log(f"Anhang übernommen: {p.name} -> {ziel.name}")
        return ziel

    # ---------- Weg „Skript“: von einer KI-Sitzung bauen lassen ----------
    def _ist_skript(self) -> bool:
        a = self._auftrag
        return a is not None and a.get("weg") == "skript"

    def _freigeben_klick(self):
        """„Freigeben“ in Auftragskarte bzw. Leerzustand: beim Skript-Weg heißt das „Von KI bauen lassen“."""
        return self.ki_bauen_lassen() if self._ist_skript() else self.auftrag_freigeben()

    def uebergabe_notiz(self) -> str:
        """Der Text für die KI-Sitzung: Projekt, Auftrag-ID, Pfad und der Satz „Prüf den Auftrag … und bau ihn mit Blender“."""
        k, a = self.kontext, self._auftrag
        if a is None:
            return ""
        name = k.projekt_name()
        ordner = kern.wert("auftraege.ordner", k.projekt, a["id"], standard="")
        return "\n".join([
            f"Prüf den Auftrag {a['id']} im Projekt {name} und bau ihn mit Blender.",
            "",
            f"Projekt: {name} ({k.projekt})",
            f"Auftrag: {a['id']} – {a.get('titel', a['id'])}",
            f"Pfad: {ordner}",
            f"Modell: {a.get('bereich', '')}/{a.get('modell', '')}",
            "Weg: Skript (Blender) – nicht aus dem Bild kneten. Die Anhänge sind Vorlagen.",
            "Melde dich mit auftrag_bearbeitung an, solange du baust (dann zeigt die Werkstatt „Wird gebaut“).",
        ])

    def ki_bauen_lassen(self) -> bool:
        """Hauptaktion beim Weg „Skript“: Auftrag freigeben und die Übergabe-Notiz in die Zwischenablage legen."""
        k, a = self.kontext, self._auftrag
        if a is None or not self._ist_skript():
            return False
        if self._speicher_timer.isActive():               # Wünsche und Markierungen nicht verlieren
            self._speicher_timer.stop()
            self._speichere_alles()
        frisch = a.get("status") in OFFEN
        if frisch:
            ok, w = kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "freigegeben",
                              "in der Werkstatt freigegeben – eine KI-Sitzung baut (Weg Skript)")
            if not ok:
                k.meldung.emit(str(w))
                return False
        notiz = self.uebergabe_notiz()
        QGuiApplication.clipboard().setText(notiz)
        k.meldung.emit(("Freigegeben. " if frisch else "") + "Die Übergabe-Notiz ist in der Zwischenablage – "
                       "füge sie in deine KI-Sitzung ein (Strg+V).")
        protokoll.log(f"Von KI bauen lassen: {k.projekt}/{a['id']}")
        k.aktualisieren()
        self._ki_bau_dialog = KiBauDialog(self.window(), notiz, frisch)
        self._ki_bau_dialog.open()                         # nicht blockierend
        return True

    def _skript_leiste_neu(self, baut: bool):
        """Kopf der Werkstatt beim Weg „Skript“: in einem Satz, was zu tun ist."""
        a = self._auftrag
        st = a.get("status") if a else ""
        if not self._ist_skript() or baut or st not in (*OFFEN, "freigegeben"):
            self.skript_leiste.hide()
            return
        if st in OFFEN:
            self.skript_text.setText("<b>Diesen Auftrag baut eine KI mit Blender – hier wird nichts geknetet.</b><br>"
                                     "<span style='font-size:13px'>Klick „Von KI bauen lassen“: Der Auftrag wird freigegeben und eine "
                                     "Übergabe-Notiz kommt in die Zwischenablage. Die fügst du in deine KI-Sitzung ein.</span>")
            self.b_skript_bauen.setText("🤖 Von KI bauen lassen")
        else:
            self.skript_text.setText("<b>Freigegeben – wartet auf deine KI-Sitzung.</b><br>"
                                     "<span style='font-size:13px'>Gib ihr die Übergabe-Notiz (Strg+V). Sobald sie anfängt, steht hier "
                                     "„Wird gerade gebaut“.</span>")
            self.b_skript_bauen.setText("📋 Notiz kopieren")
        self.skript_leiste.show()

    def zuschneiden_oeffnen(self):
        """Aus der Bildwarnung: direkt ins Zuschneiden-Werkzeug (eine Anhang-Vorschau wird dafür übernommen)."""
        self._galerie_gewollt = False
        if self.mitte_stapel.currentIndex() != 0:
            self._mitte_zeigen()
        if self._modus_name != "zuschneiden":
            self._werkzeug_klick("zuschneiden")
        self.canvas.setFocus()
        return self._modus_name == "zuschneiden"

    def auftrag_freigeben(self):
        k, a = self.kontext, self._auftrag
        if a is None or a.get("status") not in ("eingang", "zurueck"):
            return False
        ok, w = kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "freigegeben", "in der Werkstatt freigegeben")
        if not ok:
            k.meldung.emit(str(w))
            return False
        k.meldung.emit(f"„{a.get('titel', a['id'])}“ → Freigegeben" + (" – dein KI-Assistent kann jetzt bauen." if a.get("weg") == "skript" else ""))
        k.aktualisieren()
        return True

    def _zum_auftrag(self):
        if self._auftrag is None:
            return
        s = self.fenster.seiten.get("auftraege") if hasattr(self.fenster, "seiten") else None
        if s is not None:
            s.gewaehlt = self._auftrag["id"]
            s.neu()
        self.fenster.zeige("auftraege")

    # ---------- Pinsel / Regler ----------
    def _pinsel_groesse(self, v: int):
        self.pinsel_wert.setText(f"{v} px")
        self.canvas.setze_pinsel(groesse=v)

    def _farbfeld_setzen(self, c: QColor):
        self.farbfeld.setStyleSheet(f"background: {c.name()}; border: 2px solid {FARBEN['text']}; border-radius: 8px;")

    def _pinsel_farbe_waehlen(self):
        c = QColorDialog.getColor(self.canvas.pinsel_farbe, self, "Pinselfarbe")
        if c.isValid():
            self.canvas.setze_pinsel(farbe=c)
            self._farbfeld_setzen(c)

    def _farbe_aufgenommen(self, c: QColor, vom_werkzeug: bool):
        """Pipette hat eine Farbe aus dem Bild aufgenommen: als Pinselfarbe zeigen, vom Werkzeug aus gleich zum Pinsel wechseln."""
        self._farbfeld_setzen(c)
        self.kontext.meldung.emit(f"Farbe {c.name()} aufgenommen.")
        if vom_werkzeug:
            self._modus("pinsel")

    def _regler_bewegt(self):
        self.canvas.setze_anpassung(*(self.regler[k][0].value() for k in ("hell", "kontrast", "saettigung")))

    def _anpassung_synchron(self):
        """Regler an den Zustand der Zeichenfläche angleichen (nach Anwenden, Zurücksetzen, Rückgängig)."""
        for (sl, wert), v in zip((self.regler[k] for k in ("hell", "kontrast", "saettigung")), self.canvas._anp):
            if sl.value() != v:
                sl.blockSignals(True)
                sl.setValue(v)
                sl.blockSignals(False)
                wert.setText(f"{v:+d}" if v else "0")
        self.b_speichern.setEnabled(self.canvas.bild_geaendert or self.canvas.anpassung_offen())

    # ---------- Daten ----------
    def neu_laden(self):
        self._laedt = True
        try:
            self._neu_laden()
        finally:
            self._laedt = False

    def _setze_detail(self, wert):
        """wert: Dreiecke oder None (= alles)."""
        i = self.ziel.findData(0 if wert is None else int(wert))
        if i < 0:
            self.ziel.addItem(f"Gespeichert – {_tausend(int(wert))} Dreiecke", int(wert))
            i = self.ziel.count() - 1
        self.ziel.setCurrentIndex(i)

    def _max_dreiecke(self):
        v = self.ziel.currentData()
        return None if not v else int(v)

    def _neu_laden(self):
        k = self.kontext
        schl = (k.projekt, k.bereich, k.modell)
        if schl != self._mitte_schl:                       # anderes Modell: Auswahl, Galerie-Wunsch und Vorschau vergessen
            self._mitte_schl = schl
            self._galerie_gewollt = False
            self._vorschau = None
            self._pfad = None
        aktuell = self._pfad
        self.liste.blockSignals(True)
        self.liste.clear()
        md = k.modell_dir()
        self._quell_info = {}
        mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}) if k.modell else {}
        haupt_name = mj.get("eingabe")
        if md is not None:
            qj = md / "quellen" / "quellen.json"
            if qj.is_file():
                import json
                try:
                    self._quell_info = {q["datei"]: q for q in json.loads(qj.read_text(encoding="utf-8")) if isinstance(q, dict)}
                except (ValueError, KeyError, OSError, TypeError):
                    self._quell_info = {}
            q = md / "quellen"
            if q.is_dir():
                for p in sorted(q.iterdir()):
                    if p.name == "quellen.json" or p.name.endswith(".markierungen.json"):
                        continue
                    info = self._quell_info.get(p.name, {})
                    ist_bild = p.suffix.lower() in BILD
                    haupt = ist_bild and p.name == haupt_name
                    text = p.name
                    if info.get("ansicht") in ANSICHTEN:
                        text += f"\n({ANSICHTEN[info['ansicht']]})"
                    it = QListWidgetItem(text)
                    it.setData(Qt.UserRole, str(p))
                    tip = []
                    if haupt:
                        tip.append("★ Hauptbild – dieses Bild wird geknetet.")
                    herkunft = info.get("herkunft", "")
                    if herkunft in ("freigestellt", "bearbeitet", "ki-bearbeitet", "auftrag"):
                        tip.append({"freigestellt": "Freigestellt (Hintergrund entfernt)", "bearbeitet": "Von dir bearbeitet",
                                    "ki-bearbeitet": "Vom KI-Assistenten bearbeitet", "auftrag": "Aus dem Auftrag übernommen"}[herkunft])
                    if ist_bild:
                        tip.append("Klick: im Editor zeigen")
                        it.setIcon(QIcon(_symbol_mit_stern(p, haupt)))
                    else:
                        it.setText("📐\n" + p.name)
                        tip.append("Doppelklick: in 3D ansehen")
                    it.setToolTip(p.name + "\n" + "\n".join(tip))
                    self.liste.addItem(it)
        self.liste.setCurrentRow(-1)
        self.liste.blockSignals(False)
        self.beschr.blockSignals(True)
        if self.beschr.toPlainText() != mj.get("anweisung", mj.get("beschreibung", "")):
            self.beschr.setPlainText(mj.get("anweisung", mj.get("beschreibung", "")))
        self.beschr.blockSignals(False)
        # Detailgrad: feste Stufen + Budgets des Projekts
        self.ziel.blockSignals(True)
        self.ziel.clear()
        for text, n in DETAIL_STUFEN:
            self.ziel.addItem(text, n)
        for bereich, grenze in k.budgets().items():
            self.ziel.addItem(f"Projekt „{bereich}“ – {_tausend(grenze)} Dreiecke", grenze)
        self._setze_detail(k.budgets()[k.bereich] if (k.bereich and k.bereich in k.budgets()) else STANDARD_DETAIL)
        e = mj.get("einstellungen") or {}
        if e:
            self.qual.setze(0 if e.get("aufloesung") == 512 else 1)
            self.varianten.setValue(min(4, max(1, int(e.get("varianten", 1)))))
            if "max_dreiecke" in e:
                self._setze_detail(e.get("max_dreiecke"))
        self.ziel.blockSignals(False)
        # Auftrag und Anhänge (vor der Bildwahl: auch Anhangbilder können in den Editor)
        self._auftrag = self._finde_auftrag()
        a = self._auftrag
        self._anh_liste = kern.wert("auftraege.anhaenge", k.projekt, a["id"], standard=[]) if a else []
        if self._vorschau is not None:                       # angesehener Anhang inzwischen übernommen → seine Kopie
            q = self._uebernommen_map().get(str(self._vorschau))
            if q is not None:
                aktuell, self._vorschau = q, None
            elif not self._vorschau.is_file() or str(self._vorschau) not in {x["pfad"] for x in self._anh_liste}:
                self._vorschau = None
                self.canvas.bild = type(self.canvas.bild)()
        pfade = [Path(self.liste.item(i).data(Qt.UserRole)) for i in range(self.liste.count())]
        bilder = [p for p in pfade if p.suffix.lower() in BILD]
        if self._vorschau is not None:
            pass                                             # Vorschau bleibt im Editor (Zoom bleibt)
        elif aktuell is not None and aktuell in bilder:
            self._pfad = aktuell                             # gleiches Bild bleibt – nur die Markierung in der Liste neu setzen
            self.liste.blockSignals(True)
            self.liste.setCurrentRow(pfade.index(aktuell))
            self.liste.blockSignals(False)
            if not self.canvas.hat_bild() and self.canvas.lade(str(aktuell)):
                self._lade_markierungen(aktuell)
        else:
            # Erstes Öffnen: das Hauptbild, sonst das erste Bild der Eingaben, sonst ein Anhangbild als Vorschau
            self._pfad = None
            wunsch = (md / "quellen" / haupt_name) if (md is not None and haupt_name) else None
            ziel = wunsch if wunsch in bilder else (bilder[0] if bilder else None)
            if ziel is not None:
                self.liste.setCurrentRow(pfade.index(ziel))
            else:
                anh_bilder = [x for x in self._anh_liste if x["art"] == "bild"]
                wahl = anhang_ui.hauptbild(self._anh_liste) or (anh_bilder[0] if anh_bilder else None)
                if wahl is not None and k.modell and self.canvas.lade(wahl["pfad"]):
                    self._vorschau = Path(wahl["pfad"])
                    self._anpassung_synchron()
                    self.b_speichern.setEnabled(False)
                else:
                    self.canvas.bild = type(self.canvas.bild)()
                    self.canvas.update()
        hat_bild = bool(bilder)
        self.liste.setVisible(self.liste.count() > 0)          # leer: Platz für die Anhänge
        self._versionen = kern.wert("projekte.versionen_liste", md, standard=[]) if md is not None else []
        self._auftrag_zeigen(mj, self._versionen, hat_bild)

    def _eingabe_gewaehlt(self, item, _=None):
        if item is None:
            return
        p = Path(item.data(Qt.UserRole))
        if p.suffix.lower() in BILD:
            if not self._laedt and p != self._pfad:
                self._vor_wechsel()                   # Markierungen/Änderungen am bisherigen Bild nicht verlieren
            self._pfad = p
            self._vorschau = None
            self.canvas.lade(str(p))
            self._lade_markierungen(p)
            self.b_speichern.setEnabled(False)
            self._anpassung_synchron()
            if not self._laedt:
                self._speicher_timer.start()          # ohne Hauptbild wird das gewählte Bild das Hauptbild
                self._galerie_gewollt = False
                self._mitte_zeigen()

    def _geaendert(self):
        self.b_speichern.setEnabled(self.canvas.bild_geaendert or self.canvas.anpassung_offen())
        self._speicher_timer.start()

    # ---------- Sofort speichern (damit eine KI-Session es per MCP lesen kann) ----------
    def _mark_datei(self, bild: Path) -> Path:
        return bild.with_name(bild.name + ".markierungen.json")

    def _lade_markierungen(self, bild: Path):
        import json
        f = self._mark_datei(bild)
        if f.is_file():
            try:
                self.canvas.setze_markierungen_relativ(json.loads(f.read_text(encoding="utf-8")))
            except (ValueError, KeyError, OSError):
                pass

    def _speichere_alles(self):
        """Markierungen, Einstellungen, Anweisung und gewählte Eingabe nach Datei schreiben."""
        import json
        k = self.kontext
        if not (k.projekt and k.modell) or self._laedt:
            return
        if self._pfad is not None and self.canvas.hat_bild() and not self.canvas.bild_geaendert:
            f = self._mark_datei(self._pfad)
            liste = self.canvas.markierungen_relativ()
            try:
                if liste or f.is_file():
                    f.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError as e:
                k.meldung.emit(f"Markierungen konnten nicht gespeichert werden: {e}")
        daten = {"einstellungen": self.einstellungen(), "anweisung": self.beschr.toPlainText()}
        md = k.modell_dir()
        if (self._pfad is not None and md is not None and self._pfad.parent == md / "quellen" and self._pfad.is_file()
                and self._hauptbild() is None):
            daten["eingabe"] = self._pfad.name               # noch kein Hauptbild: das gezeigte Bild wird es
        kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, daten)

    def einstellungen(self) -> dict:
        return {"aufloesung": 512 if self.qual.index() == 0 else 1024, "max_dreiecke": self._max_dreiecke(),
                "textur": "bildfarben", "varianten": self.varianten.value(), "weg": "ki"}

    def _markierung_gewaehlt(self, i):
        gewaehlt = 0 <= i < len(self.canvas.markierungen)
        self.mark_text.blockSignals(True)
        self.mark_text.setText(self.canvas.markierungen[i]["text"] if gewaehlt else "")
        self.mark_text.blockSignals(False)
        self.mark_text.setEnabled(gewaehlt)
        self.b_mark_loeschen.setEnabled(gewaehlt)
        if gewaehlt and not self.canvas.markierungen[i]["text"]:
            self.mark_text.setFocus()                    # neue Markierung: gleich losschreiben. Angeklickte: Entf löscht den Kreis.

    def _werkzeug_klick(self, name):
        """Ein Klick wählt das Werkzeug, ein zweiter Klick auf dasselbe legt es wieder weg.

        Ist gerade nur eine Vorschau aus den Anhängen offen, wird sie jetzt übernommen (erst bei einer Aktion, nicht beim Ansehen)."""
        if name != self._modus_name and self.mitte_stapel.currentIndex() == 0 and not self._vor_aktion():
            self._modus(self._modus_name)                 # Knopf nicht eingedrückt stehen lassen
            return
        self._modus("schieben" if name == self._modus_name else name)

    def _vor_aktion(self) -> bool:
        """Vor jeder Bearbeitung: Vorschau-Anhang als Quelle übernehmen. False, wenn das nicht ging."""
        if self._vorschau is None:
            return True
        return self.vorschau_uebernehmen() is not None

    def vorschau_uebernehmen(self) -> Path | None:
        if self._vorschau is None:
            return None
        return self.anhang_arbeiten(str(self._vorschau))

    def anhang_arbeiten(self, pfad) -> Path | None:
        """„Damit arbeiten“: Bild übernehmen (Kopie in quellen/, wird Eingabe) und im Bildeditor zeigen."""
        self._galerie_gewollt = False
        ziel = self.anhang_uebernehmen(pfad)
        if ziel is not None:
            self.zeige_bild(ziel)
        return ziel

    def _modus(self, name):
        self._modus_name = name
        for n, b in self.werkzeuge.items():
            b.setChecked(n == name)
        self.canvas.setze_modus("schieben" if name == "freistellen" else name)
        titel, text = HINWEISE.get(name, ("", ""))
        self.opt_titel.setText(titel)
        self.opt_hinweis.setText(text)
        seite = {"zuschneiden": 1, "markieren": 2, "pinsel": 3, "radierer": 3, "pipette": 3, "anpassen": 4, "freistellen": 5}.get(name, 0)
        self.opt_stapel.setCurrentIndex(seite)
        self.opt_stapel.setVisible(seite != 0)
        self.farb_zeile.setVisible(name in ("pinsel", "pipette"))
        self.b_farbe.setVisible(name in ("pinsel", "pipette"))

    # ---------- Import ----------
    def _import(self, pfade):
        self.fenster.importieren(pfade, self.kontext.bereich, self.kontext.modell)

    def _waehle(self):
        pfade, _ = QFileDialog.getOpenFileNames(self, "Bilder oder 3D-Dateien wählen (mehrere gehen auch)")
        if pfade:
            self.ablegen(pfade)

    def _einfuegen(self):
        img = QGuiApplication.clipboard().image()
        if img.isNull():
            return
        p = Path(tempfile.mkdtemp(prefix="knetomati_")) / "eingefuegt.png"
        img.save(str(p))
        self.ablegen([str(p)])

    # ---------- Neue Quelle ablegen ----------
    def _quelle_anlegen(self, bild: QImage | Path, name: str, herkunft: str, mit_markierungen: bool = False,
                        von: Path | None = None) -> Path | None:
        """Legt ein Bild als neue Quelle ab, ohne neu zu laden. Die neue Fassung erbt von ``von`` die Ansicht und – war ``von``
        das Hauptbild oder gibt es noch keins – auch die Rolle als Hauptbild."""
        k = self.kontext
        if not k.modell:
            return None
        tmp = Path(tempfile.mkdtemp(prefix="knetomati_")) / name
        if isinstance(bild, QImage):
            bild.save(str(tmp))
        else:
            import shutil
            shutil.copyfile(bild, tmp)
        haupt = self._hauptbild()
        ok, e = kern.rufe("import_dateien.importieren", k.projekt, k.bereich, k.modell, str(tmp), "ki_eingabe", None, herkunft, "eigen")
        if not ok:
            k.meldung.emit("Speichern nicht möglich: " + str(e))
            return None
        neu = k.modell_dir() / "quellen" / e["datei"]
        import json
        if mit_markierungen and self.canvas.markierungen:
            self._mark_datei(neu).write_text(json.dumps(self.canvas.markierungen_relativ(), ensure_ascii=False, indent=1),
                                             encoding="utf-8")
        ansicht = self._quell_info.get(von.name, {}).get("ansicht") if von is not None else None
        if ansicht:
            kern.rufe("import_dateien.ansicht_setzen", k.projekt, k.bereich, k.modell, neu.name, ansicht)
        if haupt is None or von is None or von == haupt:
            kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"eingabe": e["datei"]})
        return neu

    def _als_quelle_ablegen(self, bild: QImage | Path, name: str, herkunft: str, mit_markierungen: bool = False) -> Path | None:
        """Legt ein Bild als neue Eingabe (Quelle) ab und zeigt sie im Editor. Das Original bleibt unberührt.

        Rückgabe: Pfad der neuen Quelle oder None."""
        neu = self._quelle_anlegen(bild, name, herkunft, mit_markierungen, von=self._pfad)
        if neu is None:
            return None
        self._pfad = None                      # damit neu_laden nicht am alten Bild hängen bleibt
        self.kontext.aktualisieren()
        self._waehle_quelle(neu)
        return neu

    def _waehle_quelle(self, pfad: Path) -> bool:
        for i in range(self.liste.count()):
            if self.liste.item(i).data(Qt.UserRole) == str(pfad):
                if self.liste.currentRow() == i:              # gleiche Zeile: Signal käme nicht – trotzdem (neu) zeigen
                    self.liste.blockSignals(True)
                    self.liste.setCurrentRow(-1)
                    self.liste.blockSignals(False)
                self.liste.setCurrentRow(i)
                return True
        return False

    # ---------- Freistellen ----------
    def _frei_text_setzen(self, text: str, rolle="ok"):
        eigenschaft(self.frei_text, rolle=rolle)
        self.frei_text.setText(text)

    def _frei_status_setzen(self, text: str):
        """Schrittmeldung aus dem Hintergrund-Thread: groß über dem Bild und rechts im Werkzeugfeld, mit Sekundenzähler."""
        self._frei_basis = text
        self._frei_zeige()

    def _frei_zeige(self):
        t = f"{self._frei_basis} ({self._frei_sek} s)" if self._frei_sek else self._frei_basis
        self._frei_text_setzen(t)
        self.canvas.setze_beschaeftigt("🪄 " + t + "\nBitte einen Moment – das Bild bleibt unverändert, bis das Ergebnis da ist.")

    def _frei_tick(self):
        self._frei_sek += 1
        self._frei_zeige()

    def _frei_ende(self):
        self._frei_ticker.stop()
        self.canvas.setze_beschaeftigt("")

    def _freistellen(self):
        k = self.kontext
        if not self._vor_aktion():
            return
        if self._frei_aktiv or not self.canvas.hat_bild() or not (k.projekt and k.modell):
            return
        self._modus("freistellen")                          # Fortschritt und Ergebnis stehen im Werkzeugfeld rechts
        if k.warteschlange is None:
            self._frei_fehler("Der KI-Motor ist nicht verfügbar – Freistellen geht gerade nicht.")
            return
        tmp = Path(tempfile.mkdtemp(prefix="knetomati_"))
        stamm = (self._pfad.stem if self._pfad else "eingabe")
        ein, aus = tmp / (stamm + ".png"), tmp / (stamm + "_freigestellt.png")
        self.canvas.als_bild().save(str(ein))
        self._frei_aktiv = True
        self._vor_frei = self._pfad
        self.b_freistellen.setEnabled(False)
        self.b_frei_zurueck.hide()
        self.frei_balken.show()
        self.frei_leiste.show()
        self._frei_sek = 0
        self._frei_basis = "Einen Moment …"
        self._frei_zeige()
        self._frei_ticker.start()
        protokoll.log("Freistellen gestartet")
        ws = k.warteschlange

        def arbeit():
            return str(bildwerkzeuge.freistellen_ablauf(ws, ein, aus, status=self._frei_status.emit))

        self.hg.starte(arbeit, fertig=self._freistellen_fertig)

    def _frei_fehler(self, text: str):
        self._frei_ende()
        self.frei_balken.hide()
        self._frei_text_setzen("⚠ " + text, "bad")
        self.frei_leiste.show()
        protokoll.log("Freistellen fehlgeschlagen: " + text)
        self.kontext.meldung.emit("Freistellen nicht möglich: " + text)

    def _freistellen_fertig(self, ok, w):
        self._frei_aktiv = False
        self._frei_ende()
        self.b_freistellen.setEnabled(True)
        try:
            if not ok:
                self._frei_fehler(str(w).split(": ", 1)[-1])
                return
            img = QImage(str(w))
            if img.isNull():
                self._frei_fehler("Das Ergebnis konnte nicht gelesen werden.")
                return
            neu = self._als_quelle_ablegen(Path(w), Path(w).name, "freigestellt", mit_markierungen=True)
            if neu is None:
                self._frei_fehler("Das Ergebnis konnte nicht abgelegt werden.")
                return
            self.frei_balken.hide()
            self._frei_text_setzen("✓ Freigestellt – das Ergebnis ist jetzt deine Eingabe. Die alte Fassung bleibt in der Liste.")
            self.b_frei_zurueck.setVisible(self._vor_frei is not None)
            protokoll.log("Freistellen fertig: " + neu.name)
            self.kontext.meldung.emit("Freigestellt – als neue Eingabe gespeichert.")
        except Exception as e:  # noqa: BLE001 – nie mit laufendem Balken stehen bleiben
            self._frei_fehler(f"Unerwarteter Fehler: {type(e).__name__}: {e}")

    def _freistellen_zurueck(self):
        """Wieder die Eingabe von vor dem Freistellen wählen (die freigestellte Datei bleibt erhalten)."""
        if self._vor_frei is None:
            return
        k = self.kontext
        if self._pfad is not None and self._pfad == self._hauptbild():   # das freigestellte war das Hauptbild: altes wieder nehmen
            kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"eingabe": self._vor_frei.name})
        self._waehle_quelle(self._vor_frei)
        self._speicher_timer.stop()
        self._speichere_alles()
        self.b_frei_zurueck.hide()
        self.frei_leiste.show()
        self._frei_text_setzen("↶ Zurückgenommen – die vorherige Eingabe ist wieder aktiv.")
        self._vor_frei = None

    def _speichern(self):
        """Bearbeitete Fassung als neue Eingabe im Modell ablegen (Original bleibt)."""
        k = self.kontext
        if not self.canvas.hat_bild() or not k.modell:
            return None
        self.canvas.anpassung_anwenden()
        neu = self._als_quelle_ablegen(self.canvas.als_bild(), self._name_bearbeitet(self._pfad), "bearbeitet", mit_markierungen=True)
        if neu is None:
            return None
        self.b_speichern.setEnabled(False)
        k.meldung.emit("Als neue Eingabe gespeichert – das Original bleibt erhalten.")
        return neu

    # ---------- Kneten ----------
    def _gpu(self, st: dict):
        if st.get("verfuegbar") is False:
            self.gpu_text.setText("Keine NVIDIA-GPU erkannt – KI-Erzeugung nicht möglich.")
            eigenschaft(self.gpu, rolle="gpu_belegt")
            return
        gesamt, belegt = st.get("gesamt_mb", 0), st.get("belegt_mb", 0)
        frei = st.get("frei", True)
        eigenschaft(self.gpu, rolle="gpu" if frei else "gpu_belegt")
        self.gpu_text.setText(f"GPU {'frei' if frei else 'belegt'} · {(gesamt - belegt) / 1024:.1f} GB verfügbar".replace(".", ","))

    def _kneten_nach_diktat(self, knopf_=None):
        """Läuft noch ein Diktat in „Was soll entstehen?“, erst übertragen, dann kneten (Wunsch ist freiwillig)."""
        nach_diktat(self.beschr, self._kneten, knopf_, leer_ok=True)

    def _kneten(self, skript_ok: bool = False, bild_ok: bool = False):
        """Kneten. Vorher: beim Weg „Skript“ nachfragen, dann der Bildcheck (warnt bei Übersichten, blockiert nicht)."""
        k = self.kontext
        if self._ist_skript() and not skript_ok and not skript_rueckfrage(self.window()):
            return
        if not self._vor_aktion():
            return
        haupt = self._hauptbild()
        if haupt is not None and self._pfad != haupt:
            self.zeige_bild(haupt)                            # geknetet wird das Hauptbild – und genau das sieht man dann
            k.meldung.emit(f"Geknetet wird das Hauptbild ★ {haupt.name}.")
        if not self.canvas.hat_bild():
            k.meldung.emit("Bitte zuerst ein Bild hineinziehen oder links eins wählen.")
            return
        bild = self._pfad
        if self.canvas.bild_geaendert or self.canvas.anpassung_offen() or bild is None:
            bild = self._speichern() or bild
        if bild is None:
            return
        if not bild_ok:
            pruefung = kern.wert("bildcheck.pruefen", str(bild), standard=None)
            if pruefung and pruefung.get("warnen"):
                self._bild_warnen(pruefung)
                return
        # Anweisung am Modell merken
        kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell,
                  {"beschreibung": self.beschr.toPlainText(), "anweisung": self.beschr.toPlainText(), "eingabe": bild.name})
        text = self.beschr.toPlainText().strip()
        wuensche = [m["text"] for m in self.canvas.markierungen if m.get("text")]
        if wuensche:
            text += "\nMarkierungen im Bild: " + "; ".join(wuensche)
        ok, meldung = kneten.einreihen(k, bild, 512 if self.qual.index() == 0 else 1024, self._max_dreiecke(),
                                      self.varianten.value(), text)
        k.meldung.emit(meldung)
        if ok:
            k.schnell_modelle.add((k.projekt, k.modell))

    def _bild_warnen(self, pruefung: dict):
        """Bildcheck schlägt an: fragen (nicht blockierend) – Zuschneiden, von der KI bauen lassen oder trotzdem kneten."""
        a = self._auftrag
        if self._ist_skript():
            mit_ki, ki_text = True, "🤖 Von KI bauen lassen"
        else:
            mit_ki, ki_text = (a is None or a.get("status") in OFFEN), "🤖 An die KI geben"
        d = BildWarnDialog(self.window(), pruefung, mit_ki=mit_ki, ki_text=ki_text)
        self._warn_dialog = d

        def fertig(_=0):
            if d.wahl == d.ZUSCHNEIDEN:
                self.zuschneiden_oeffnen()
            elif d.wahl == d.KI:
                if self._ist_skript():
                    self.ki_bauen_lassen()
                else:
                    self._bereit_ki()
            elif d.wahl == d.KNETEN:
                self._kneten(skript_ok=True, bild_ok=True)
        d.finished.connect(fertig)
        d.open()
        return d

    def _uebergeben(self):
        """Vorbereiten abgeschlossen: Auftrag „Eingang“ für den KI-Assistenten anlegen (keine automatische Abholung)."""
        k = self.kontext
        if not (k.projekt and k.modell):
            k.meldung.emit("Bitte zuerst ein Modell wählen.")
            return
        self._speicher_timer.stop()
        if self._vorschau is not None:
            self.vorschau_uebernehmen()
        if self.canvas.bild_geaendert or self.canvas.anpassung_offen():
            self._speichern()
        self._speichere_alles()
        anweisung = self.beschr.toPlainText().strip()
        kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"status": "vorbereitet"})
        alt = self._auftrag
        if alt is not None and alt.get("status") in ("eingang", "zurueck", "freigegeben", "in_arbeit"):
            # Es gibt schon einen offenen Auftrag: keinen zweiten anlegen, nur den Satz für den Assistenten zeigen
            k.aktualisieren()
            satz = f"Prüf den Auftrag {alt['id']} im Projekt {k.projekt_name()}"
            self.uebergabe_hinweis.setText(f"Der Auftrag liegt schon vor. Sag deiner KI-Session: „{satz}“")
            self.uebergabe_hinweis.show()
            k.meldung.emit(f"Auftrag {alt['id']} gibt es schon – kein zweiter angelegt. Bilder und Wünsche sind gespeichert.")
            self._uebergabe_dialog = UebergabeDialog(self.window(), satz)
            self._uebergabe_dialog.open()
            return
        mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={})
        e = self.einstellungen()
        ok, a = kern.rufe("auftraege.anlegen", k.projekt, {
            "titel": mj.get("name", k.modell), "projekt": k.projekt, "bereich": k.bereich, "modell": k.modell,
            "weg": "ki", "absender": "timo", "beschreibung": anweisung, "masse": [],
            "max_dreiecke": e["max_dreiecke"], "nacht": False})
        if not ok:
            k.meldung.emit("Übergabe nicht möglich: " + str(a))
            return
        k.aktualisieren()
        name = k.projekt_name()
        satz = f"Prüf den Auftrag {a['id']} im Projekt {name}"
        self.uebergabe_hinweis.setText(f"Beauftragt. Sag deiner KI-Session: „{satz}“")
        self.uebergabe_hinweis.show()
        k.meldung.emit(f"Auftrag {a['id']} liegt im Eingang – dein KI-Assistent prüft und gibt frei.")
        protokoll.log(f"An KI übergeben: {k.projekt}/{a['id']}")
        self._uebergabe_dialog = UebergabeDialog(self.window(), satz)
        self._uebergabe_dialog.open()                      # nicht blockierend
