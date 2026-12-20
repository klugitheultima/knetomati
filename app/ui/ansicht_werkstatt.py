"""Werkstatt: Eingaben, einfache Bildbearbeitung, „Kneten“ – plus Schnellstart ohne Projekt."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QColorDialog, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QScrollArea, QSlider, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from app import bildwerkzeuge, kern, kneten, protokoll, schnellstart
from app.theme import FARBEN
from app.hintergrund import Hintergrund
from app.ui.bausteine import (Ablage, Optionen, Segment, eigenschaft, h2, h3, karte, knopf, label, mit_mikro, rahmen, textfeld,
                              zeile)
from app.ui.bildcanvas import BildCanvas
from app.ui.dialoge import ImportDialog, ModellWahlDialog, UebergabeDialog
from app.ui.jobanzeige import JobAnzeige

BREITE_RECHTS = 340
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
        kopf = label("🖐️ Bild hinein – Modell heraus", "titel_gross")
        mitte.addWidget(kopf)
        mitte.addWidget(label("Zieh ein Bild hierher (oder Strg+V zum Einfügen), sag in ein, zwei Sätzen, was daraus werden soll, "
                              "und klick auf „Kneten!“. Alles Weitere macht das Programm selbst.", "dim", wort=True))
        self.ablage = Ablage("⬇ <b>Bild hierher ziehen</b><br><span style='font-size:14px'>oder klicken zum Auswählen · Strg+V fügt aus der Zwischenablage ein</span>", gross=True)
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
        self.text = textfeld(hoehe=84, platzhalter="Was soll entstehen? z. B. „Wikinger-Axt mit Wolfskopf, Runen leuchten blau“ (🎤 zum Diktieren)")
        mitte.addWidget(mit_mikro(self.text))
        self.kneten = knopf("🖐️ Kneten!", "primaer", self._los)
        eigenschaft(self.kneten, gross="true")
        self.kneten.setObjectName("schnell_kneten")
        mitte.addWidget(self.kneten)
        self.status = label("Läuft lokal. Keine Cloud, keine Token-Kosten.", "klein", wort=True)
        mitte.addWidget(self.status)
        self.job = JobAnzeige(kontext)
        mitte.addWidget(self.job)
        QShortcut(QKeySequence.Paste, self, activated=self._einfuegen, context=Qt.WidgetWithChildrenShortcut)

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
        self.status.setText("Bild gewählt. Jetzt noch die Anweisung – und los.")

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
            self.kontext.meldung.emit("Kneten gestartet – du siehst das Ergebnis gleich in der 3D-Ansicht.")


# ---------------------------------------------------------------------------
HINWEISE = {
    "schieben": "Bild mit der Maus verschieben, mit dem Mausrad zoomen.",
    "zuschneiden": "Rahmen aufziehen, dann „✓ Zuschnitt“ klicken (oder Enter).",
    "markieren": "Kreis um eine Stelle ziehen und unten dazuschreiben, was dort sein soll – die KI sieht dann genauer hin.",
    "pinsel": "Mit gedrückter Maustaste ins Bild malen. Strg+Z nimmt den letzten Strich zurück (↶).",
    "radierer": "Macht die Stellen durchsichtig (Schachbrett) – so entfernst du Reste vom Hintergrund.",
    "anpassen": "Regler ziehen – du siehst das Ergebnis sofort. „Anwenden“ übernimmt es ins Bild.",
}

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
        links.setFixedWidth(242)
        links.layout().addWidget(h2("Eingaben"))
        links.layout().addWidget(label("Das markierte Bild wird geknetet. Neue Fassungen (freigestellt, bearbeitet) landen auch hier – das Original bleibt immer erhalten.",
                                       "unterzeile", wort=True))
        self.ablage = Ablage("⬇ Bild, Skizze, STL …<br>hierher ziehen<br><small>oder einfügen (Strg+V)</small>")
        self.ablage.dateien.connect(self._import)
        self.ablage.geklickt.connect(self._waehle)
        links.layout().addWidget(self.ablage)
        self.liste = QListWidget()
        self.liste.setViewMode(QListWidget.IconMode)
        self.liste.setIconSize(QSize(96, 96))
        self.liste.setGridSize(QSize(104, 120))
        self.liste.setResizeMode(QListWidget.Adjust)
        self.liste.setMovement(QListWidget.Static)
        self.liste.setWordWrap(True)
        self.liste.setMinimumHeight(200)
        self.liste.currentItemChanged.connect(self._eingabe_gewaehlt)
        links.layout().addWidget(self.liste, 1)
        raster.addWidget(links)

        # --- Mitte: Werkzeuge + Bild
        mitte = QVBoxLayout()
        mitte.setSpacing(8)
        leiste = rahmen("leiste", "fluss", 4, (6, 6, 6, 6))
        self.werkzeuge = {}
        for name, text, tip in (("schieben", "✋ Verschieben", "Bild verschieben, Mausrad zoomt"),
                                ("zuschneiden", "✂️ Zuschneiden", "Rahmen aufziehen, Enter wendet an"),
                                ("markieren", "⭕ Markieren", "Kreis aufziehen und Text dazu schreiben – sagt der KI „hier genauer hinsehen“"),
                                ("pinsel", "🖌️ Pinsel", "Ins Bild malen"),
                                ("radierer", "🧽 Radierer", "Stellen durchsichtig machen"),
                                ("anpassen", "☀️ Helligkeit", "Helligkeit, Kontrast und Sättigung ändern")):
            b = knopf(text, "werkzeug", checkbar=True, tip=tip)
            b.clicked.connect(lambda _=False, n=name: self._modus(n))
            leiste.layout().addWidget(b)
            self.werkzeuge[name] = b
        self.b_freistellen = knopf("🪄 Freistellen", "werkzeug", self._freistellen,
                                   "Hintergrund automatisch entfernen (KI). Der KI-Motor startet dafür bei Bedarf von selbst.")
        leiste.layout().addWidget(self.b_freistellen)
        self.b_frei_zurueck = knopf("↶ Freistellen zurück", "werkzeug", self._freistellen_zurueck,
                                    "Wieder das Bild von vorher als Eingabe nehmen")
        self.b_frei_zurueck.hide()
        leiste.layout().addWidget(self.b_frei_zurueck)
        self.b_zuschnitt = knopf("✓ Zuschnitt", "werkzeug", lambda: self.canvas.zuschnitt_anwenden())
        self.b_zuschnitt.setEnabled(False)
        self.b_zuschnitt.hide()                               # nur im Modus „Zuschneiden“ sichtbar
        leiste.layout().addWidget(self.b_zuschnitt)
        for text, fn, tip in (("↻ Drehen", lambda: self.canvas.drehen(90), "90° drehen"),
                              ("↔️ Spiegeln", lambda: self.canvas.spiegeln(), "Waagerecht spiegeln"),
                              ("↶", lambda: self.canvas.rueckgaengig(), "Rückgängig (Strg+Z)"),
                              ("↷", lambda: self.canvas.wiederholen(), "Wiederholen (Strg+Y)")):
            leiste.layout().addWidget(knopf(text, "werkzeug", fn, tip))
        leiste.layout().addStretch(1)
        mitte.addWidget(leiste)

        # Fortschritt beim Freistellen
        self.frei_leiste = rahmen("leiste_u", "v", 4, (16, 6, 12, 6))
        self.frei_text = label("", "ok", wort=True)
        self.frei_balken = QProgressBar()
        self.frei_balken.setRange(0, 0)                      # läuft hin und her, solange Zeit unbekannt
        self.frei_leiste.layout().addWidget(self.frei_text)
        self.frei_leiste.layout().addWidget(self.frei_balken)
        self.frei_leiste.hide()
        mitte.addWidget(self.frei_leiste)
        self._frei_status.connect(self._frei_text_setzen)

        # Einstellungen zum gewählten Werkzeug
        self.opt = rahmen("leiste_u", "v", 4, (16, 6, 12, 6))
        self.opt_hinweis = label("", "unterzeile", wort=True)
        self.opt.layout().addWidget(self.opt_hinweis)
        self.opt_stapel = QStackedWidget()
        self.opt_stapel.addWidget(QWidget())                  # 0: nichts
        self.opt_stapel.addWidget(self._baue_mal_seite())     # 1: Pinsel/Radierer
        self.opt_stapel.addWidget(self._baue_anpass_seite())  # 2: Helligkeit …
        self.opt.layout().addWidget(self.opt_stapel)
        mitte.addWidget(self.opt)

        self.canvas = BildCanvas()
        self.canvas.zuschnitt_bereit.connect(self.b_zuschnitt.setEnabled)
        self.canvas.markierung_gewaehlt.connect(self._markierung_gewaehlt)
        self.canvas.geaendert.connect(self._geaendert)
        self.canvas.anpassung_geaendert.connect(self._anpassung_synchron)
        canvas_rahmen = rahmen("buehne", "v", 0, (0, 0, 0, 0))
        canvas_rahmen.layout().addWidget(self.canvas, 1)
        mitte.addWidget(canvas_rahmen, 1)
        unten = rahmen("leiste_u", "h", 6, (6, 6, 6, 6))
        unten.layout().addWidget(label("Markierung:", "dim"))
        self.mark_text = QLineEdit()
        self.mark_text.setPlaceholderText("Text zur gewählten Markierung, z. B. „Augen sollen gelb leuchten“")
        self.mark_text.textChanged.connect(lambda t: self.canvas.markierung_text(t))
        unten.layout().addWidget(mit_mikro(self.mark_text), 1)
        unten.layout().addWidget(knopf("🗑", klick=lambda: self.canvas.markierung_loeschen(), tip="Gewählte Markierung löschen"))
        self.b_speichern = knopf("💾 Als Eingabe speichern", klick=self._speichern,
                                 tip="Bearbeitete Fassung als neue Eingabe ablegen. Das Original bleibt erhalten.")
        self.b_speichern.setEnabled(False)
        unten.layout().addWidget(self.b_speichern)
        mitte.addWidget(unten)
        raster.addLayout(mitte, 1)

        # --- rechts: Wünsche und Einstellungen
        aussen = rahmen("seiter", "v", 6, (14, 14, 14, 14))          # Rahmen: oben scrollbare Einstellungen, unten feste Knöpfe
        aussen.setFixedWidth(BREITE_RECHTS + 32)
        rechts = QWidget()
        rl = QVBoxLayout(rechts)
        rl.setContentsMargins(0, 0, 8, 0)
        rl.setSpacing(4)
        rl.addWidget(h2("Was soll entstehen?"))
        rl.addWidget(label("Deine Wünsche in eigenen Worten – tippen oder sprechen. Das ist die Anweisung für die KI.",
                           "unterzeile", wort=True))
        self.beschr = textfeld(hoehe=96, platzhalter="z. B. „Wikinger-Axt mit Wolfskopf, Runen leuchten blau“")
        rl.addWidget(mit_mikro(self.beschr))

        self._abschnitt(rl, "Wie entsteht das Modell?", "Im Moment baut die KI das Modell aus deinem Bild. Die anderen Wege folgen.")
        self.weg = Optionen([
            ("Aus dem Bild (KI)", True, ""),
            ("Mit Blender-Skript bauen", False, "kommt später – ein Programm baut einfache Formen nach deinen Maßen, ganz ohne KI."),
            ("Eigene 3D-Datei übernehmen", False, "kommt später – du bringst ein fertiges Modell mit, es wird nur angepasst."),
            ("Fertiges Asset aus der Bibliothek", False, "kommt später – ein vorhandenes Modell, mit Prüfung der Lizenz.")])
        rl.addWidget(self.weg)

        self._abschnitt(rl, "Qualität", "Zum Ausprobieren reicht der Entwurf. Fürs fertige Modell nimmst du „Gut“.")
        self.qual = Optionen([("Schnell – Entwurf (≈ 1 Min.)", True, ""), ("Gut – volle Details (≈ 3 Min.)", True, "")], start=1)
        rl.addWidget(self.qual)

        self._abschnitt(rl, "Detailgrad fürs Spiel", "Wie viele Dreiecke das Modell höchstens bekommt. Weniger läuft flüssiger im Spiel, sieht aber gröber aus.")
        self.ziel = QComboBox()
        rl.addWidget(self.ziel)

        self._abschnitt(rl, "Farben", "Woher das Modell seine Farben bekommt.")
        self.textur = Optionen([
            ("Farben aus dem Bild übernehmen", True, ""),
            ("Teamfarben / feste Farbplätze", False, "kommt später – Teile des Modells bekommen Farben, die du im Spiel austauschen kannst."),
            ("Echte Bildtextur (für Nahansicht)", False, "kommt später – ein scharfes Bild auf der Oberfläche, wenn man ganz nah herangeht.")])
        rl.addWidget(self.textur)

        self._abschnitt(rl, "Versuche", "Wie viele Versuche? (1–4) – jeder Versuch sieht etwas anders aus, danach suchst du dir den besten aus.")
        self.varianten = QSpinBox()
        self.varianten.setRange(1, 4)
        self.varianten.setFixedWidth(90)
        rl.addWidget(zeile(self.varianten, "|"))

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
        self.gpu = rahmen("gpu", "h", 8, (8, 4, 8, 4))
        self.gpu_text = label("GPU: Status wird gelesen …", wort=True)
        self.gpu.layout().addWidget(self.gpu_text)
        fl.addWidget(self.gpu)
        self.b_kneten = knopf("🖐 Jetzt kneten", "primaer", self._kneten)
        eigenschaft(self.b_kneten, gross="true")
        self.b_kneten.setObjectName("kneten")
        fl.addWidget(self.b_kneten)
        fl.addWidget(label("läuft hier auf deinem Rechner, ≈ 1–2 Min.", "unterzeile", wort=True))
        self.b_uebergabe = knopf("🤖 KI-Assistent beauftragen", klick=self._uebergeben,
                                 tip="Legt einen Auftrag an. Nichts startet von allein – dein KI-Assistent holt ihn ab.")
        fl.addWidget(self.b_uebergabe)
        fl.addWidget(label("Claude Code / Codex liest deine Wünsche und Markierungen, bearbeitet das Bild bei Bedarf und knetet dann. "
                           "Du bekommst einen Satz zum Kopieren.", "unterzeile", wort=True))
        self.uebergabe_hinweis = label("", "ok", wort=True)
        self.uebergabe_hinweis.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.uebergabe_hinweis.hide()
        fl.addWidget(self.uebergabe_hinweis)
        self.job = JobAnzeige(kontext)
        fl.addWidget(self.job)
        raster.addWidget(aussen)

        self._laedt = False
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
        kontext.auswahl_geaendert.connect(self.neu_laden)
        kontext.daten_geaendert.connect(self.neu_laden)
        kontext.status_neu.connect(self._gpu)
        self._modus("schieben")
        self.neu_laden()

    # ---------- Aufbau-Helfer ----------
    @staticmethod
    def _abschnitt(layout, titel: str, unter: str):
        layout.addWidget(label(titel, "abschnitt"))
        layout.addWidget(label(unter, "unterzeile", wort=True))

    def _baue_mal_seite(self) -> QWidget:
        w = QWidget()
        l = QHBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(8)
        l.addWidget(label("Größe", "dim"))
        self.pinsel_regler = QSlider(Qt.Horizontal)
        self.pinsel_regler.setRange(1, 300)
        self.pinsel_regler.setValue(self.pinsel_start)
        self.pinsel_regler.setMinimumWidth(160)
        self.pinsel_wert = label(f"{self.pinsel_start} px", "dim")
        self.pinsel_wert.setMinimumWidth(48)
        self.pinsel_regler.valueChanged.connect(self._pinsel_groesse)
        l.addWidget(self.pinsel_regler, 1)
        l.addWidget(self.pinsel_wert)
        self.b_farbe = knopf("Farbe wählen", "farbe", self._pinsel_farbe_waehlen, "Farbe des Pinsels")
        self.farbfeld = QLabel()
        self.farbfeld.setFixedSize(22, 22)
        self._farbfeld_setzen(QColor(FARBEN["accent"]))
        l.addWidget(self.farbfeld)
        l.addWidget(self.b_farbe)
        return w

    pinsel_start = 30

    def _baue_anpass_seite(self) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(2)
        self.regler = {}
        for sp, (schluessel, text) in enumerate((("hell", "Helligkeit"), ("kontrast", "Kontrast"), ("saettigung", "Sättigung"))):
            kopf = label(text, "dim")
            wert = label("0", "dim")
            wert.setAlignment(Qt.AlignRight)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(-100, 100)
            sl.setValue(0)
            sl.setMinimumWidth(110)
            sl.valueChanged.connect(lambda v, wl=wert: wl.setText(f"{v:+d}" if v else "0"))
            sl.valueChanged.connect(lambda _=0: self._regler_bewegt())
            sl.mouseDoubleClickEvent = lambda ev, s_=sl: s_.setValue(0)
            g.addWidget(kopf, 0, sp * 1)
            g.addWidget(wert, 0, sp * 1, Qt.AlignRight)
            g.addWidget(sl, 1, sp)
            g.setColumnStretch(sp, 1)
            self.regler[schluessel] = (sl, wert)
        g.addWidget(knopf("Anwenden", "primaer", lambda: self.canvas.anpassung_anwenden(), "Änderung ins Bild übernehmen"), 1, 3)
        g.addWidget(knopf("Zurücksetzen", klick=lambda: self.canvas.anpassung_zuruecksetzen(), tip="Regler auf 0"), 1, 4)
        return w

    # ---------- Pinsel / Regler ----------
    def _pinsel_groesse(self, v: int):
        self.pinsel_wert.setText(f"{v} px")
        self.canvas.setze_pinsel(groesse=v)

    def _farbfeld_setzen(self, c: QColor):
        self.farbfeld.setStyleSheet(f"background: {c.name()}; border: 1px solid {FARBEN['line']}; border-radius: 6px;")

    def _pinsel_farbe_waehlen(self):
        c = QColorDialog.getColor(self.canvas.pinsel_farbe, self, "Pinselfarbe")
        if c.isValid():
            self.canvas.setze_pinsel(farbe=c)
            self._farbfeld_setzen(c)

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
                self.liste.setCurrentRow(reihe)
            else:
                self.canvas.bild = type(self.canvas.bild)()
                self.canvas.update()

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
        self.mark_text.blockSignals(True)
        self.mark_text.setText(self.canvas.markierungen[i]["text"] if i >= 0 else "")
        self.mark_text.blockSignals(False)
        self.mark_text.setFocus()

    def _modus(self, name):
        for n, b in self.werkzeuge.items():
            b.setChecked(n == name)
        self.canvas.setze_modus(name)
        self.opt_hinweis.setText(HINWEISE.get(name, ""))
        self.opt_stapel.setCurrentIndex(1 if name in ("pinsel", "radierer") else 2 if name == "anpassen" else 0)
        self.opt_stapel.setVisible(name in ("pinsel", "radierer", "anpassen"))
        self.b_zuschnitt.setVisible(name == "zuschneiden")
        self.b_farbe.setVisible(name == "pinsel")
        self.farbfeld.setVisible(name == "pinsel")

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

    def _freistellen(self):
        k = self.kontext
        if self._frei_aktiv or not self.canvas.hat_bild() or not (k.projekt and k.modell):
            return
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
        self._frei_text_setzen("Einen Moment …")
        self.frei_balken.show()
        self.frei_leiste.show()
        ws = k.warteschlange

        def arbeit():
            return str(bildwerkzeuge.freistellen_ablauf(ws, ein, aus, status=self._frei_status.emit))

        self.hg.starte(arbeit, fertig=self._freistellen_fertig)

    def _frei_fehler(self, text: str):
        self.frei_balken.hide()
        self._frei_text_setzen("⚠ " + text, "bad")
        self.frei_leiste.show()
        self.kontext.meldung.emit("Freistellen nicht möglich: " + text)

    def _freistellen_fertig(self, ok, w):
        self._frei_aktiv = False
        self.b_freistellen.setEnabled(True)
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
        self.kontext.meldung.emit("Freigestellt – als neue Eingabe gespeichert.")

    def _freistellen_zurueck(self):
        """Wieder die Eingabe von vor dem Freistellen wählen (die freigestellte Datei bleibt erhalten)."""
        if self._vor_frei is None:
            return
        self._waehle_quelle(self._vor_frei)
        self._speicher_timer.stop()
        self._speichere_alles()
        self.b_frei_zurueck.hide()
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
