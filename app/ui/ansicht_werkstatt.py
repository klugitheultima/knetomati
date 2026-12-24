"""Werkstatt: Eingaben, einfache Bildbearbeitung, „Kneten“ – plus Schnellstart ohne Projekt."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QColorDialog, QComboBox, QMenu, QPushButton, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QScrollArea, QSlider, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from app import bildwerkzeuge, kern, kneten, protokoll, schnellstart
from app.theme import FARBEN
from app.hintergrund import Hintergrund
from app.ui.bausteine import (Ablage, Optionen, Schritte, Segment, eigenschaft, h2, h3, karte, knopf, label, mit_mikro, rahmen, textfeld,
                              zeile)
from app.ui.anhaenge import AnhangGalerie, AnhangKacheln
from app.ui import anhaenge as anhang_ui
from app.ui.bildcanvas import BildCanvas
from app.ui.dialoge import ImportDialog, ModellWahlDialog, UebergabeDialog
from app.ui.hovercard import karte
from app.ui.jobanzeige import JobAnzeige
from app.ui.panel_stil import Einklappbar

BREITE_RECHTS = 316
BILD = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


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
        self.kneten = knopf("🖐️ Kneten!", "primaer", self._los,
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
        raster = QHBoxLayout(self)
        raster.setContentsMargins(0, 0, 0, 0)
        raster.setSpacing(10)

        # --- links: Eingaben
        links = rahmen("seite", "v", 8, (14, 14, 14, 14))
        links.setFixedWidth(204)
        links.layout().addWidget(h2("Eingaben"))
        links.layout().addWidget(label("Das gewählte Bild wird geknetet. Das Original bleibt immer erhalten.", "unterzeile", wort=True))
        self.ablage = Ablage("⬇ Bild, Skizze, STL …<br>hierher ziehen<br><small>oder einfügen (Strg+V)</small>")
        self.ablage.dateien.connect(self._import)
        self.ablage.geklickt.connect(self._waehle)
        links.layout().addWidget(self.ablage)
        self.liste = QListWidget()
        self.liste.setViewMode(QListWidget.IconMode)
        self.liste.setIconSize(QSize(96, 96))
        self.liste.setGridSize(QSize(160, 128))
        self.liste.setResizeMode(QListWidget.Adjust)
        self.liste.setMovement(QListWidget.Static)
        self.liste.setWordWrap(True)
        self.liste.setMinimumHeight(200)
        self.liste.currentItemChanged.connect(self._eingabe_gewaehlt)
        self.liste.itemActivated.connect(self._eingabe_ansehen)
        links.layout().addWidget(self.liste, 1)
        self.anh_titel = h3("Anhänge vom Auftrag")
        links.layout().addWidget(self.anh_titel)
        self.anh_hinweis = label("Doppelklick: ansehen · Rechtsklick: übernehmen", "klein", wort=True)
        links.layout().addWidget(self.anh_hinweis)
        self.anh = AnhangKacheln(36, mit_uebernehmen=True, liste=True)
        self.anh.setMinimumHeight(150)
        self.anh.ansehen.connect(self.anhang_ansehen)
        self.anh.uebernehmen.connect(self.anhang_uebernehmen)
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
        canvas_rahmen = rahmen("buehne", "v", 0, (0, 0, 0, 0))
        canvas_rahmen.layout().addWidget(self.canvas, 1)
        # Hinweis: eine KI-Sitzung baut gerade (Weg „Skript“) – über Leinwand und Galerie
        self.ki_hinweis = rahmen("ki_hinweis", "h", 10, (14, 8, 14, 8))
        self.ki_hinweis.setObjectName("werkstatt_ki_hinweis")
        self.ki_text = label("", "text", wort=True)
        self.ki_text.setTextFormat(Qt.RichText)
        self.ki_hinweis.layout().addWidget(label("🤖", "symbol_mittel"))
        self.ki_hinweis.layout().addWidget(self.ki_text, 1)
        self.ki_hinweis.hide()
        mitte.addWidget(self.ki_hinweis)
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
        mitte.addWidget(self.vorschau_leiste)
        self.mitte_stapel = QStackedWidget()                          # 0: Leinwand · 1: Anhänge groß bzw. „Noch keine Version“
        self.mitte_stapel.addWidget(canvas_rahmen)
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
        self.b_kneten = knopf("🖐 Jetzt kneten", "primaer", self._kneten,
                              ("Jetzt kneten", "Die KI baut aus deinem Bild ein 3D-Modell – hier auf deinem Rechner, etwa 1–2 Minuten.", "",
                               "Die Grafikkarte gehört dabei ganz dem Kneten."))
        eigenschaft(self.b_kneten, gross="true")
        self.b_kneten.setObjectName("kneten")
        fl.addWidget(self.b_kneten)
        self.b_uebergabe = knopf("🤖 KI-Assistent beauftragen", klick=self._uebergeben,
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
        self._anh_dialog = None
        self._vorschau: Path | None = None          # Anhang, der nur angesehen wird (noch nicht übernommen)
        self._galerie_gewollt = False               # Timo hat „Alle Anhänge“ gewählt
        self._mitte_schl = None
        self._ki_timer = QTimer(self)               # Wach-Sperren ändern sich von außen: Hinweis ab und zu neu lesen
        self._ki_timer.setInterval(20000)
        self._ki_timer.timeout.connect(lambda: self.isVisible() and self._ki_hinweis_neu())
        self._ki_timer.start()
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
        self.b_a_frei = knopf("▶ Freigeben", "primaer", self.auftrag_freigeben,
                              ("Auftrag freigeben", "Gibt den Auftrag zum Kneten bzw. Bauen frei."))
        self.b_a_liste = knopf("📋 Zum Auftrag", klick=self._zum_auftrag,
                               tip=("Zum Auftrag", "Zeigt den Auftrag in der Auftragstafel."))
        self.a_knoepfe = zeile(self.b_a_frei, self.b_a_liste, "|")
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
        self.leer_ablage.dateien.connect(self._import)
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
        self.b_leer_frei = knopf("▶ Auftrag freigeben", None, self.auftrag_freigeben)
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
        self.a_ort.setText(f"Modell {name} · Bereich {k.bereich}" + (f" · v{versionen[-1]}" if versionen else " · noch keine Version"))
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
        self.b_leer_frei.setEnabled(darf)
        # Anhänge links (kleine Liste) und groß in der Mitte (Galerie)
        anh = kern.wert("auftraege.anhaenge", k.projekt, a["id"], standard=[]) if a else []
        self._anh_liste = anh
        self.anh.setze(anh)
        for w in (self.anh_titel, self.anh_hinweis, self.anh):
            w.setVisible(bool(anh))
        schl = (k.projekt, k.bereich, k.modell)
        if schl != self._mitte_schl:                       # anderes Modell: Galerie-Wunsch und Vorschau vergessen
            self._mitte_schl = schl
            self._galerie_gewollt = False
            self._vorschau = None
        bilder = [x for x in anh if x["art"] == "bild"]
        glbs = [x for x in anh if x["art"] == "3d"]
        uebernommen = self._uebernommene()
        haupt = anhang_ui.hauptbild(anh)
        self.galerie.setze(anh, {x["pfad"] for x in anh if x["pfad"] in uebernommen},
                           haupt["pfad"] if (haupt and len(bilder) > 1) else None)
        for w in (self.galerie_kopf, self.galerie_hinweis, self.galerie, self.leer_weiter):
            w.setVisible(bool(anh))
        self.leer_karte.setMaximumWidth(1500 if anh else 640)
        for i, f in enumerate((0, 1, 0) if anh else (1, 3, 1)):         # mit Galerie: ganze Breite, sonst mittige Karte
            self._leer_h.setStretch(i, f)
        self._leer_h.setAlignment(self.leer_karte, Qt.AlignTop if anh else Qt.AlignVCenter)
        # Ein klares Hauptbild gleich im Editor zeigen – nur ansehen, kopiert wird erst bei einer Aktion
        vorher = self._vorschau
        if not hat_bild and haupt is not None and k.modell:
            p = Path(haupt["pfad"])
            if p != self._vorschau or not self.canvas.hat_bild():
                if self.canvas.lade(str(p)):
                    self._vorschau = p
                    self._anpassung_synchron()
                    self.b_speichern.setEnabled(False)
                else:
                    self._vorschau = None
        else:
            self._vorschau = None
            if vorher is not None and not hat_bild:
                self.canvas.bild = type(self.canvas.bild)()
                self.canvas.update()
        # Texte
        ohne = 'kein Bild und kein Modell' if not versionen else 'kein Bild als Eingabe'
        if hat_bild or self._vorschau is not None:
            self.leer_titel.setText("Anhänge vom Auftrag")
            self.leer_text.setText("Alles, was mit dem Auftrag geliefert wurde. Ein anderes Bild übernehmen, ein Modell in 3D "
                                   "ansehen oder als Vergleich ablegen.")
        else:
            self.leer_titel.setText("Noch keine Version" if not versionen else "Noch kein Eingabebild")
            if a is not None and anh:
                self.leer_text.setText(f"„{a.get('titel', a['id'])}“ ist angelegt, aber es gibt noch {ohne}. "
                                       f"Fang mit einem der {len(anh)} mitgelieferten Anhänge an:" if len(anh) > 1 else
                                       f"„{a.get('titel', a['id'])}“ ist angelegt, aber es gibt noch {ohne}. Fang mit dem Anhang an:")
            elif a is not None:
                self.leer_text.setText(f"„{a.get('titel', a['id'])}“ ist angelegt, aber es gibt noch {ohne}. So geht es weiter:")
            else:
                self.leer_text.setText(f"Zu „{name}“ gibt es noch {ohne}. Zieh ein Bild hinein, dann kann geknetet werden.")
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
                self.leer_s4.setText("Weg „Skript“: Nach dem Freigeben baut dein KI-Assistent das Modell mit Blender "
                                     "(sag ihm „Prüf den Auftrag …“). Das Programm startet das nicht selbst.")
                self.b_leer_frei.setText("▶ Freigeben – bauen lassen")
            else:
                self.leer_s4.setText("Freigegebene KI-Aufträge mit Bild knetet das Programm von selbst, sobald die Grafikkarte frei ist.")
                self.b_leer_frei.setText("▶ Freigeben – kneten lassen")
            if not darf:
                self.leer_s4.setText(f"Der Auftrag steht schon auf „{STATUS_NAME.get(a.get('status', ''), a.get('status', ''))}“.")
        nr = 0
        for kopf, titel in self._leer_reihe:
            if not kopf.isHidden():
                kopf.setText(f"{'①②③④⑤'[nr]}  {titel}")
                nr += 1
        self._ki_hinweis_neu()
        self._mitte_zeigen()

    def _mitte_zeigen(self):
        """Leinwand oder Galerie/Leerzustand – plus Vorschau-Leiste und Umschaltknöpfe passend dazu."""
        k = self.kontext
        bild_da = self._vorschau is not None or any(Path(self.liste.item(i).data(Qt.UserRole)).suffix.lower() in BILD
                                                    for i in range(self.liste.count()))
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
            self.vorschau_text.setText(f"<b>Vorschau: {self._vorschau.name}</b> – noch nicht übernommen.<br>"
                                       "<span style='font-size:13px'>Ein Werkzeug oben übernimmt es von selbst als Eingabe.</span>")
        self.b_vorschau_alle.setVisible(len(anh) > 1)
        self.b_vorschau_alle.setText(f"🖼  Alle Anhänge ({len(anh)})")
        self.b_anhaenge.setVisible(bool(anh) and bild_da)
        self.b_anhaenge.setText(f"🖼 Anhänge ({len(anh)})" if seite == 0 else "🖊 Zum Bild")
        self.b_galerie_zurueck.setVisible(seite == 1 and bild_da)

    def zeige_galerie(self, an: bool = True):
        """Anhänge groß zeigen (an) bzw. zurück zur Leinwand."""
        self._galerie_gewollt = bool(an) and bool(self._anh_liste)
        self._mitte_zeigen()

    def _uebernommene(self) -> set[str]:
        """Originalpfade der Anhänge, die schon als Quelle im Modell liegen."""
        import json
        md = self.kontext.modell_dir()
        if md is None:
            return set()
        try:
            return {q.get("original") for q in json.loads((md / "quellen" / "quellen.json").read_text(encoding="utf-8"))
                    if q.get("original") and (md / "quellen" / q.get("datei", "")).is_file()}
        except (OSError, ValueError, TypeError, AttributeError):
            return set()

    def _ki_hinweis_neu(self):
        """„Wird gerade von einer KI-Sitzung gebaut“ – aus dem Feld „bearbeitung“, dem Status oder den Wach-Sperren."""
        a = self._auftrag
        info = kern.wert("auftraege.ki_bearbeitung", a, standard=None) if a else None
        text = ""
        if info and info.get("stufe") == "auftrag":
            wer = ", ".join(info.get("wer") or [])
            seit = ""
            if info.get("seit"):
                seit = " seit " + str(info["seit"])[11:16]
            text = (f"<b>Wird gerade von einer KI-Sitzung gebaut</b>{f' ({wer}{seit})' if wer else seit}. "
                    "Du kannst trotzdem schauen und Bilder vorbereiten – das fertige Modell erscheint dann unter „Entscheiden“.")
        elif info and info.get("stufe") == "allgemein" and a.get("weg") == "skript":
            wer = ", ".join(info.get("wer") or [])
            text = (f"<b>KI-Sitzungen arbeiten gerade</b> ({wer}). Ob eine davon diesen Auftrag baut, ist nicht eingetragen – "
                    "frag sie, bevor du ihn noch einmal vergibst.")
        self.ki_text.setText(text)
        self.ki_hinweis.setVisible(bool(text))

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

    def anhang_uebernehmen(self, pfad) -> Path | None:
        """Bild bzw. GLB aus den Anhängen als Quelle ins Modell kopieren (über den normalen Import, Original bleibt).

        Bilder werden gleich zur Eingabe. Schon übernommene Dateien werden nicht doppelt kopiert."""
        import json
        from core.dienste.lizenzen import PROJEKT
        k = self.kontext
        md = k.modell_dir()
        if md is None:
            return None
        p = Path(pfad)
        bild = p.suffix.lower() in BILD
        ziel = None
        try:
            for q in json.loads((md / "quellen" / "quellen.json").read_text(encoding="utf-8")):
                if q.get("original") == str(p) and (md / "quellen" / q.get("datei", "")).is_file():
                    ziel = md / "quellen" / q["datei"]
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        neu = ziel is None
        if neu:
            ok, e = kern.rufe("import_dateien.importieren", k.projekt, k.bereich, k.modell, str(p),
                              "ki_eingabe" if bild else "fremd_asset", None, "auftrag", PROJEKT)
            if not ok:
                k.meldung.emit("Übernehmen nicht möglich: " + str(e))
                return None
            ziel = md / "quellen" / e["datei"]
        if bild:
            kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"eingabe": ziel.name})
            self._pfad = None
        k.aktualisieren()
        if bild:
            self._waehle_quelle(ziel)
        k.meldung.emit((f"„{p.name}“ ist jetzt die Eingabe" if bild else f"„{p.name}“ liegt als Vergleich in den Quellen")
                       + ("." if neu else " (war schon übernommen)."))
        protokoll.log(f"Anhang übernommen: {p.name} -> {ziel.name}")
        return ziel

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
        aktuell = self._pfad
        self.liste.blockSignals(True)
        self.liste.clear()
        md = k.modell_dir()
        herkunft = {}
        if md is not None:
            qj = md / "quellen" / "quellen.json"
            if qj.is_file():
                import json
                try:
                    herkunft = {q["datei"]: q.get("herkunft", "") for q in json.loads(qj.read_text(encoding="utf-8"))}
                except (ValueError, KeyError, OSError):
                    herkunft = {}
            q = md / "quellen"
            if q.is_dir():
                for p in sorted(q.iterdir()):
                    if p.name == "quellen.json" or p.name.endswith(".markierungen.json"):
                        continue
                    it = QListWidgetItem(p.name)
                    it.setData(Qt.UserRole, str(p))
                    if herkunft.get(p.name) in ("freigestellt", "bearbeitet", "ki-bearbeitet"):
                        it.setToolTip({"freigestellt": "Freigestellt (Hintergrund entfernt)", "bearbeitet": "Von dir bearbeitet",
                                       "ki-bearbeitet": "Vom KI-Assistenten bearbeitet"}[herkunft[p.name]])
                    if p.suffix.lower() in BILD:
                        it.setIcon(QIcon(QPixmap(str(p)).scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
                    else:
                        it.setText("📐\n" + p.name)
                    self.liste.addItem(it)
        self.liste.blockSignals(False)
        mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}) if k.modell else {}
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
        # Eingabe wählen: bisherige, sonst die in modell.json, sonst die erste
        if aktuell is None or not any(self.liste.item(i).data(Qt.UserRole) == str(aktuell) for i in range(self.liste.count())):
            self._pfad = None
            wunsch = (md / "quellen" / mj["eingabe"]) if (md is not None and mj.get("eingabe")) else None
            reihe = -1
            for i in range(self.liste.count()):
                pi = Path(self.liste.item(i).data(Qt.UserRole))
                if pi.suffix.lower() in BILD:
                    if reihe < 0:
                        reihe = i
                    if wunsch is not None and pi == wunsch:
                        reihe = i
                        break
            if reihe >= 0:
                self._vorschau = None
                self.liste.setCurrentRow(reihe)
            elif self._vorschau is None:
                self.canvas.bild = type(self.canvas.bild)()
                self.canvas.update()
        # Auftrag, Anhänge und – ohne Bild – der Zustand „Noch keine Version“
        hat_bild = any(Path(self.liste.item(i).data(Qt.UserRole)).suffix.lower() in BILD for i in range(self.liste.count()))
        self.liste.setVisible(self.liste.count() > 0)          # leer: Platz für die Anhänge
        versionen = kern.wert("projekte.versionen_liste", md, standard=[]) if md is not None else []
        self._auftrag = self._finde_auftrag()
        self._auftrag_zeigen(mj, versionen, hat_bild)

    def _eingabe_gewaehlt(self, item, _=None):
        if item is None:
            return
        p = Path(item.data(Qt.UserRole))
        if p.suffix.lower() in BILD:
            self._pfad = p
            self.canvas.lade(str(p))
            self._lade_markierungen(p)
            self.b_speichern.setEnabled(False)
            self._anpassung_synchron()
            if not self._laedt:
                self._speicher_timer.start()          # gewähltes Bild wird die Eingabe (modell.json „eingabe“)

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
        if self._pfad is not None and md is not None and self._pfad.parent == md / "quellen" and self._pfad.is_file():
            daten["eingabe"] = self._pfad.name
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
            self._vorschau = None
            self._mitte_zeigen()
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
        pfade, _ = QFileDialog.getOpenFileNames(self, "Dateien wählen")
        if pfade:
            self._import(pfade)

    def _einfuegen(self):
        img = QGuiApplication.clipboard().image()
        if img.isNull():
            return
        p = Path(tempfile.mkdtemp(prefix="knetomati_")) / "eingefuegt.png"
        img.save(str(p))
        self._import([str(p)])

    # ---------- Neue Quelle ablegen ----------
    def _als_quelle_ablegen(self, bild: QImage | Path, name: str, herkunft: str, mit_markierungen: bool = False) -> Path | None:
        """Legt ein Bild als neue Eingabe (Quelle) ab, macht es zur aktuellen Eingabe und wählt es in der Liste.

        Das Original bleibt unberührt. Rückgabe: Pfad der neuen Quelle oder None.
        """
        k = self.kontext
        if not k.modell:
            return None
        tmp = Path(tempfile.mkdtemp(prefix="knetomati_")) / name
        if isinstance(bild, QImage):
            bild.save(str(tmp))
        else:
            import shutil
            shutil.copyfile(bild, tmp)
        ok, e = kern.rufe("import_dateien.importieren", k.projekt, k.bereich, k.modell, str(tmp), "ki_eingabe", None, herkunft, "eigen")
        if not ok:
            k.meldung.emit("Speichern nicht möglich: " + str(e))
            return None
        neu = k.modell_dir() / "quellen" / e["datei"]
        import json
        if mit_markierungen and self.canvas.markierungen:
            self._mark_datei(neu).write_text(json.dumps(self.canvas.markierungen_relativ(), ensure_ascii=False, indent=1),
                                             encoding="utf-8")
        kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"eingabe": e["datei"]})
        self._pfad = None                      # damit neu_laden die neue Quelle wählt
        k.aktualisieren()
        self._waehle_quelle(neu)
        return neu

    def _waehle_quelle(self, pfad: Path):
        for i in range(self.liste.count()):
            if self.liste.item(i).data(Qt.UserRole) == str(pfad):
                self.liste.setCurrentRow(i)
                return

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
        stamm = self._pfad.stem if self._pfad else "eingabe"
        if not stamm.endswith("_bearbeitet"):
            stamm += "_bearbeitet"
        neu = self._als_quelle_ablegen(self.canvas.als_bild(), stamm + ".png", "bearbeitet", mit_markierungen=True)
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

    def _kneten(self):
        k = self.kontext
        if not self._vor_aktion():
            return
        if not self.canvas.hat_bild():
            k.meldung.emit("Bitte links ein Bild als Eingabe wählen.")
            return
        bild = self._pfad
        if self.canvas.bild_geaendert or self.canvas.anpassung_offen() or bild is None:
            bild = self._speichern() or bild
        if bild is None:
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
