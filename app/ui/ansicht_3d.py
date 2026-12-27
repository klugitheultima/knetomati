"""Ergebnis ansehen & entscheiden: Modell drehen, Stellen markieren, anpassen – und dann abnehmen, nachbessern oder verwerfen.

Oben steht groß, welches Modell das ist (Projekt › Bereich › Modell · Version, dazu der Auftragstitel).
Rechts stehen vier große Kacheln: 1 Modell & Prüfung, 2 Deine Wünsche, 3 Anpassen & Materialien, 4 Entscheiden.
Ein Klick auf 1–3 öffnet daneben eine breite Schublade zum Bearbeiten; die 3D-Ansicht bleibt sichtbar (zum Markieren).
„Entscheiden“ trägt die großen Knöpfe direkt. Unten die Versionsleiste; „Versionen vergleichen“ zeigt zwei Versionen
nebeneinander (oder zum Wischen übereinander) mit gemeinsamer Kamera und Kennzahlen.
Abnehmen geht nur hier in der Oberfläche (nie per KI/MCP).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import shiboken6

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QScrollArea, QSizePolicy, QSlider, QStackedWidget, QVBoxLayout, QWidget, QWidgetAction)

from app import kern, kneten, protokoll
from app.ansicht3d import Ansicht3D
from app.ui import entscheidung
from app.ui.aenderung_chips import SYMBOL as ART_SYMBOL, AenderungsChips, kurztext as art_kurztext
from app.ui.bausteine import Segment, h2, knopf, label, mit_mikro, rahmen, textfeld, zeile
from app.ui.dialoge import _Dialog
from app.ui.diktat_knopf import wache
from app.ui.material_panel import MaterialAbschnitt
from app.ui.vorbild_anhang import VorbildAnhang, vorbild_zeile
from app.ui.hovercard import karte
from app.ui.listenwahl import ListenWahl, schoen, viele as viele_eintraege
from app.theme import FARBEN, GROESSE
from app.ui.versionsvergleich import kennzahlen, kennzahlen_zeilen, unterschiede, vergleichstext
from app.ui.panel_stil import (BildFeld, Abschnitt, AktionsKnopf, FaltAbschnitt, GrosserKnopf, HauptKachel, Schublade, ampel_zeile,
                               banner, leeren, trennlinie)

REDUZIER_MIN, REDUZIER_MAX = 2_000, 100_000
SPALTE_BREITE = 296          # rechte Kachelspalte
VERSIONEN_KLEIN = 112       # AU4/Vergleich: Versionsleiste mit kleinen Kacheln
VERSIONEN_HOEHE = 124       # Versionsleiste: Kachel 72 + Beschriftung + Rollbalken (LA1: 136 → 124)
SPALTE_MIN = 272             # so schmal darf sie bei wenig Platz werden (die Kacheln brauchen ~266 px)
SCHUBLADE_MAX = 520          # so breit wird die Schublade höchstens (36 % der Seite)
BUEHNE_ZIEL = 300            # AU4: so hoch soll die 3D-Bühne mindestens bleiben (sonst entfällt die Vergleichszeile)
ABSTAND = 10                 # Abstand zwischen Bühne, Schublade und Kachelspalte (hl.setSpacing)


def _meter(v) -> str:
    return f"{v:.2f}".replace(".", ",")


def _tausend(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def _platzhalter_icon(symbol: str, beschriftung: str, groesse=72) -> QIcon:
    """Gedämpfte Kachel mit Symbol für Versionen/Eingaben ohne Vorschaubild."""
    pm = QPixmap(groesse, groesse)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(120, 110, 170, 150), 1.5, Qt.DashLine))
    p.setBrush(QColor(255, 255, 255, 12))
    p.drawRoundedRect(2, 2, groesse - 4, groesse - 4, 10, 10)
    f = QFont(p.font())
    f.setPixelSize(int(groesse * 0.36))
    p.setFont(f)
    p.setPen(QColor(170, 160, 220, 190))
    p.drawText(pm.rect().adjusted(0, 6, 0, -20), Qt.AlignCenter, symbol)
    f.setPixelSize(9)
    p.setFont(f)
    p.drawText(pm.rect().adjusted(0, 0, 0, -6), Qt.AlignHCenter | Qt.AlignBottom, beschriftung)
    p.end()
    return QIcon(pm)


class _GroesseDialog(_Dialog):
    """Größe in Metern festlegen: Höhe und/oder Länge. 0 = nicht ändern."""

    def __init__(self, parent, jetzt: str):
        super().__init__(parent, "Größe festlegen", 420)
        self.l.addWidget(label("Sag, wie groß das Modell in deinem Spiel sein soll (in Metern). "
                               "Es wird gleichmäßig skaliert, die Form bleibt gleich. "
                               "Felder auf „nicht ändern“ lassen, was du nicht festlegen willst.", "dim", wort=True))
        if jetzt:
            self.l.addWidget(label("Jetzt: " + jetzt, "klein"))
        self.hoehe = self._spin()
        self.laenge = self._spin()
        self.feld("Höhe (oben–unten) in Metern")
        self.l.addWidget(self.hoehe)
        self.feld("Länge (längste Seite am Boden) in Metern")
        self.l.addWidget(self.laenge)
        self.fuss("Größe festlegen", self.accept)

    @staticmethod
    def _spin() -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(0.0, 1000.0)
        s.setDecimals(3)
        s.setSingleStep(0.1)
        s.setSpecialValueText("nicht ändern")
        s.setSuffix(" m")
        return s

    def masse(self) -> list[dict]:
        out = []
        for was, feld in (("hoehe", self.hoehe), ("laenge", self.laenge)):
            if feld.value() > 0:
                out.append({"was": was, "wert": feld.value(), "wert2": None, "einheit": "m", "art": "genau"})
        return out


ABGENOMMEN_TEXT = "✓ Abgenommen – Paket liegt bereit"


def _feiern(seite: QWidget, knopf_: QWidget | None = None, text: str = ABGENOMMEN_TEXT):
    """Erfolgs-Moment beim Abnehmen: Konfetti aus dem Knopf heraus (wenn das Hauptfenster das kann), mit lesbarem Schild.
    AB1: Erst NACH der Arbeit aufrufen (dann läuft die Animation flüssig) – das Konfetti liegt als eigenes Fenster
    über der 3D-Ansicht."""
    f = seite.window()
    if hasattr(f, "feiern"):
        mitte = None
        if knopf_ is not None and knopf_.isVisible():
            from PySide6.QtCore import QPointF
            pz = knopf_.mapTo(f.centralWidget(), knopf_.rect().center())
            mitte = QPointF(pz)
        f.feiern(text, mitte)


class _Eingabeansicht(QWidget):
    """Das Eingabebild groß, statt des 3D-Modells – mit deutlichem Weg zurück."""

    zurueck = Signal()

    def __init__(self):
        super().__init__()
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(0)
        self.feld = BildFeld("EINGABE", platzhalter="kein Eingabebild", min_groesse=(300, 160))
        l.addWidget(self.feld, 1)
        self.b_zurueck = knopf("✕ Zurück zum Modell", "primaer", lambda: self.zurueck.emit(),
                               ("Zurück zum Modell", "Schließt das Bild und zeigt wieder die zuletzt gewählte Version in 3D."))
        self.b_zurueck.setParent(self)

    def zeige(self, pfad, knopftext: str):
        self.feld.setze_bild(pfad)
        self.b_zurueck.setText(knopftext)
        self.b_zurueck.adjustSize()
        self._platz()

    def _platz(self):
        self.b_zurueck.move(self.width() - self.b_zurueck.width() - 18, 16)
        self.b_zurueck.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._platz()


class _RollInnen(QWidget):
    """Inhalt eines Scrollbereichs, der nur unterhalb seiner MINDESThöhe rollt. Mit umbrechenden Texten fragt QScrollArea
    sonst ``heightForWidth`` – das ist die Wunschhöhe aller Teile (3D-Ansicht, Versionsleiste …), und die Seite rollte schon
    bei 1080p, obwohl alles hineinpasst."""

    def __init__(self):
        super().__init__()
        self.umbrechend: list[QWidget] = []     # Teile, die bei schmaler Breite in mehr Zeilen umbrechen (Fluss-Leisten, Texte)

    def heightForWidth(self, w: int) -> int:
        """Mindesthöhe – plus das, was umbrechende Leisten bei ihrer jetzigen Breite mehr brauchen (sonst würden Bühne und
        Clip-Leiste unter ihre Mindesthöhe gedrückt und überlappten)."""
        extra = 0
        for eintrag in self.umbrechend:
            t, nachbar = eintrag if isinstance(eintrag, tuple) else (eintrag, None)
            if t.isVisibleTo(self) and t.hasHeightForWidth() and t.width() > 0:
                zeile = max(t.minimumSizeHint().height(), nachbar.minimumSizeHint().height() if nachbar is not None else 0)
                extra += max(0, t.heightForWidth(t.width()) - zeile)     # steht ein höherer Knopf daneben, zählt nur der Rest
        return self.minimumSizeHint().height() + extra


class _KopfTitel(QLabel):
    """Großer Modellname oben in der 3D-Ansicht. Zu lange Namen werden in der Mitte gekürzt (…), der volle Name steht im Tooltip."""

    def __init__(self, text=""):
        super().__init__(text)
        self.setProperty("rolle", "h1")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)

    def minimumSizeHint(self):
        return QSize(80, super().minimumSizeHint().height())

    def setText(self, text: str):
        super().setText(text)
        self.setToolTip(text)

    def sizeHint(self):
        return QSize(min(super().sizeHint().width(), 900), super().sizeHint().height())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setFont(self.font())
        p.setPen(self.palette().color(self.foregroundRole()))
        t = self.fontMetrics().elidedText(self.text(), Qt.ElideMiddle, self.width())
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, t)


# Die vier Bereiche der rechten Spalte: Schlüssel, Nummer, Titel, Unterzeile in der Schublade
BEREICHE = (("modell", "1", "Modell & Prüfung", "Steckbrief der gezeigten Version und was die Prüfung sagt."),
            ("wuensche", "2", "Deine Wünsche", "Stellen am Modell markieren und aufschreiben, was sich ändern soll."),
            ("anpassen", "3", "Anpassen & Materialien", "Materialien prüfen, leichter machen, hinstellen, Größe festlegen. "
                                                        "Jede Änderung ergibt eine neue Version – die alte bleibt."),
            ("entscheiden", "4", "Entscheiden", ""))


class _DanebenWaechter(QObject):
    """KW1: meldet einen Mausklick (Drücken + Loslassen an fast derselben Stelle – Ziehen zählt nicht) im Hauptfenster
    samt dem Widget darunter. Die Seite entscheidet, ob er „neben“ der offenen Wunsch-Eingabe lag.
    Gefiltert wird nur am Fenster (QWindow), nicht anwendungsweit: ein anwendungsweiter Python-Filter bringt die
    WebEngine-Ansicht zum Absturz, und alle Klicks laufen ohnehin zuerst durchs Fenster."""

    def __init__(self, seite: QWidget, rueckruf):
        super().__init__(seite)
        self._seite = seite
        self._rueckruf = rueckruf
        self._druck = None               # (Widget, Fensterposition) beim Drücken
        self._fenster = None             # QWindow, an dem der Filter hängt

    def an(self, ja: bool):
        """Nur während eine Wunsch-Eingabe offen ist, schaut der Wächter auf Klicks."""
        w = self._seite.window().windowHandle() if ja else None
        if w is self._fenster:
            return
        if self._fenster is not None:
            try:
                self._fenster.removeEventFilter(self)
            except RuntimeError:
                pass
        self._fenster, self._druck = w, None
        if w is not None:
            w.installEventFilter(self)

    @property
    def aktiv(self) -> bool:
        return self._fenster is not None

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
            return False
        oben = self._seite.window()
        pos = ev.position().toPoint()
        if t == QEvent.MouseButtonPress:
            self._druck = (oben.childAt(pos), pos)
            return False
        d, self._druck = self._druck, None
        if d is not None and d[0] is not None and (pos - d[1]).manhattanLength() <= 6:
            try:                                         # vor dem Klick-Ziel selbst (ein Knopf daneben wirkt danach)
                if shiboken6.isValid(d[0]):
                    self._rueckruf(d[0])
            except Exception as e:                       # nie die Ereignisschleife stören
                protokoll.log(f"Klick daneben: {e}")
        return False


class Ansicht3DSeite(QWidget):
    wunsch_gespeichert = Signal(dict)            # neuer Wunsch (Markierung) gespeichert – auch für Tests

    def __init__(self, fenster, kontext):
        super().__init__()
        self._neu_ziel = "wuensche"               # wo der Wunsch gerade geschrieben wird: „wuensche“ oder „pruefstand“
        self.fenster, self.kontext = fenster, kontext
        self._ausstehend: dict[str, dict] = {}    # job_id -> Nachbearbeitung (neue Version fertigstellen)
        self._neu_punkt = None                    # (punkt, kamera) der noch unbenannten Markierung
        self._neu_allgemein = False               # neuer Wunsch ohne Stelle (💬)
        self._marken: list[dict] = []
        self._letzter_ordner: Path | None = None  # zuletzt gespeichert (Startordner für „Speichern unter“)
        self._anm_vd: Path | None = None
        self._eingabe_pfad: Path | None = None   # gerade groß gezeigtes Eingabebild (None = 3D-Modell)
        self._geladen_fuer: tuple | None = None  # (Bereich, Modell) des zuletzt geladenen Modells – gleiches Modell: Kamera behalten
        self._vgl_version: int | None = None     # Vergleichsmodus: Version auf der rechten Seite (None = aus)
        self._vgl_fuer: tuple | None = None      # (Projekt, Bereich, Modell), für das der Vergleich gilt
        self._pruef_hinweise = 0
        # LA1: der ganze Inhalt liegt in einem senkrechten Scrollbereich. So bestimmt die Seite nie die Mindesthöhe des
        # Fensters (viele Clips/Zustände, Prüfliste, Runden- und Warteleiste zusammen brauchten bis zu ~1250 px):
        # ist das Fenster niedriger als der Inhalt, rollt die Seite, statt das Fenster aufzuzwingen.
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        aussen.setSpacing(0)
        self.rollbereich = QScrollArea()
        self.rollbereich.setObjectName("ansicht3d_rollbereich")
        self.rollbereich.setWidgetResizable(True)
        self.rollbereich.setFrameShape(QFrame.NoFrame)
        self.rollbereich.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)   # nur Notnagel (Projektbaum + Schublade)
        self.rollbereich.setStyleSheet("QScrollArea#ansicht3d_rollbereich { background: transparent; }")
        self.rollbereich.viewport().setAutoFillBackground(False)
        innen = _RollInnen()
        innen.setObjectName("ansicht3d_innen")
        innen.setAttribute(Qt.WA_TranslucentBackground, True)
        self.rollbereich.setWidget(innen)
        aussen.addWidget(self.rollbereich)
        self._innen = innen
        self._platz_timer = QTimer(self)                   # Inhalt geändert (Zustandsnamen, Leisten): Aufteilung neu prüfen
        self._platz_timer.setSingleShot(True)
        self._platz_timer.setInterval(0)
        self._platz_timer.timeout.connect(self._platz_ordnen)
        innen.installEventFilter(self)
        raster = QVBoxLayout(innen)
        raster.setContentsMargins(0, 0, 0, 0)
        raster.setSpacing(4)                              # LA1: 6 → 4, damit 1080p bei 125 % ohne Rollen passt

        # --- Kopf: welches Modell ist das? Groß und klar (Projekt › Bereich › Modell · Version, dazu der Auftragstitel)
        kopf = QWidget()
        kopf.setObjectName("modellkopf")
        kl = QVBoxLayout(kopf)
        kl.setContentsMargins(8, 0, 4, 0)
        kl.setSpacing(0)
        z1 = QHBoxLayout()
        z1.setSpacing(10)
        self.pfad = label("Ergebnis ansehen", "dim")
        self.pfad.setStyleSheet("font-size: 14px;")
        z1.addWidget(self.pfad, 1)
        self.b_alle = knopf("☰  Alle Modelle", "werkzeug", checkbar=True, klick=self._baum_umschalten,
                            tip=("Alle Modelle", "Blendet links die Liste aller Projekte und Modelle ein. "
                                 "Normalerweise brauchst du sie hier nicht: Oben unter „Wartet auf dich“ springst du von Modell zu Modell.",
                                 "Strg+B"))
        z1.addWidget(self.b_alle)
        kl.addLayout(z1)
        z2 = QHBoxLayout()
        z2.setSpacing(14)
        self.titel = _KopfTitel("Kein Modell gewählt")
        z2.addWidget(self.titel, 0, Qt.AlignBottom)
        self.auftrag_titel = _KopfTitel("")                  # Auftragstitel, z. B. „Demo – Betonsegment 4 m“
        self.auftrag_titel.setProperty("rolle", None)
        self.auftrag_titel.setStyleSheet(f"font-size: {GROESSE['h2'] - 2}px; color: {FARBEN['cyan']}; font-weight: 600;")
        self.auftrag_titel.hide()
        z2.addWidget(self.auftrag_titel, 0, Qt.AlignBottom)
        z2.addStretch(1)
        kl.addLayout(z2)
        from app.ui import ki_fortschritt               # PG1: „Wird gerade von einer KI-Sitzung gebaut“ mit Schritt und Balken
        self.ki_fortschritt = ki_fortschritt.KiFortschritt(rolle="text", balken_breite=260,
                                                           praefix="Wird gerade von einer KI-Sitzung gebaut")
        self.ki_fortschritt.setObjectName("modellkopf_ki")
        kl.addWidget(self.ki_fortschritt)
        ki_fortschritt.stand().neu.connect(self._ki_stand_neu)
        raster.addWidget(kopf)
        self._modellkopf = kopf
        # Warteschlange: „Wartet auf dich: 2 von 3“ mit Vorheriges/Nächstes und Namens-Chips (Reihenfolge wie in „Entscheiden“)
        self._wl_hinweis: tuple[str, tuple] | None = None      # (Text, (Bereich, Modell, Version), für die er gilt)
        self.warteleiste = rahmen("leiste", "fluss", 6, (10, 6, 10, 6))
        self.warteleiste.setObjectName("warteleiste")
        self.warteleiste.hide()
        from app.ui.runden_leiste import RundenLeiste        # RU1: laufende Bewertungsrunde mit „Runde fertig – an die KI“
        self.rundenleiste = RundenLeiste(kontext)
        # AU4: Warte- und Rundenleiste teilen sich EINE Zeile (beide sichtbar: kurze Texte, Runde rechts). Vorher standen sie
        # untereinander und nahmen bei 1080p/125 % zusammen ~90 px – die Bühne war dann nur noch ~190 px hoch.
        self.leisten_reihe = QWidget()
        self.leisten_reihe.setObjectName("leisten_reihe")
        lr = QHBoxLayout(self.leisten_reihe)
        lr.setContentsMargins(0, 0, 0, 0)
        lr.setSpacing(6)
        lr.addWidget(self.warteleiste, 1)
        lr.addWidget(self.rundenleiste, 1)
        self._leisten_kompakt = False
        raster.addWidget(self.leisten_reihe)
        for w_ in (self.warteleiste, self.rundenleiste):
            w_.installEventFilter(self)
        hl = QHBoxLayout()
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(ABSTAND)
        raster.addLayout(hl, 1)

        # --- links: Bühne
        links = QVBoxLayout()
        links.setSpacing(6)
        leiste = rahmen("leiste", "fluss", 4, (8, 6, 8, 6))
        self.modi = QButtonGroup(self)
        self.modi.setExclusive(True)
        self.knoepfe = {}
        for name, text in (("textur", "🎨 Textur"), ("draht", "🕸️ Drahtgitter"), ("ohne_farbe", "⬜ Ohne Farbe")):
            b = knopf(text, "werkzeug", checkbar=True)
            b.clicked.connect(lambda _=False, n=name: self.ansicht.modus(n))
            self.modi.addButton(b)
            leiste.layout().addWidget(b)
            self.knoepfe[name] = b
        self.knoepfe["textur"].setChecked(True)
        for n_, tip_ in (("textur", ("Textur", "Zeigt das Modell mit seinen Farben.")),
                         ("draht", ("Drahtgitter", "Zeigt nur die Linien zwischen den Dreiecken – gut, um die Form zu prüfen.")),
                         ("ohne_farbe", ("Ohne Farbe", "Zeigt das Modell einfarbig grau, damit du nur die Form siehst."))):
            karte(self.knoepfe[n_], *tip_)
        self.b_markieren = knopf("⭕ Markieren", "werkzeug", checkbar=True,
                                 tip=("Markieren", "Klick aufs Modell setzt eine Markierung mit Blickwinkel. Dazu schreibst du, was sich ändern soll.",
                                      "", "Die Markierung steht danach unter „Deine Wünsche“."))
        self.b_markieren.toggled.connect(self._markier_modus)
        leiste.layout().addWidget(self.b_markieren)
        self.b_vergleich = knopf("⇄ Vergleichen", "werkzeug", checkbar=True, klick=self._vergleich_knopf,
                                 tip=("Versionen vergleichen", "Zeigt zwei Versionen nebeneinander. Drehen in einer Hälfte dreht die andere mit.",
                                      "", "Rechtsklick auf eine Version unten: „Mit … vergleichen“."))
        leiste.layout().addWidget(self.b_vergleich)
        self.b_pruefstand = knopf("🧪 Prüfstand", "werkzeug", checkbar=True, klick=self._bewegung_knopf,
                                  tip=("Prüfstand", "Schadenszustände umschalten, Gelenke und Drehpunkte bewegen, Clips abspielen, "
                                       "Durchdringungen finden – und direkt dort Wünsche hinterlassen, die Zustand und Stellung merken.",
                                       "", "Öffnet daneben die Schublade „Prüfstand“."))
        self.b_bewegung = self.b_pruefstand                 # (alter Name: die Bewegungs-Ansicht steckt im Prüfstand)
        leiste.layout().addWidget(self.b_pruefstand)
        # UI13: eigenes Symbol und klare Beschriftung (vorher „👁 Ego“ – gleiches Auge wie „👁 Ansicht ▾“ daneben)
        self.b_ego = knopf("👣 Begehen (Ego)", "werkzeug", checkbar=True, klick=self.ego_umschalten,
                           tip=("Begehen (Ego-Kamera)", "Durch das Modell laufen wie im Ego-Modus eines Spiels: Augenhöhe 1,7 m, "
                                "Start dort, wohin die Ansicht gerade schaut (auf dem Boden darunter).",
                                "", "WASD oder Pfeile laufen (Umschalt = schneller), Maus ziehen = umsehen, Esc = zurück."))
        self.b_ego.setObjectName("knopf_ego")
        leiste.layout().addWidget(self.b_ego)
        self._ego = False
        self._ego_kamera: dict | None = None
        # Ansicht-Optionen: seltener gebraucht, darum in einem Menü
        self.b_optionen = knopf("👁 Ansicht ▾", "werkzeug", tip=("Ansicht-Optionen", "Maßstabsfigur, Kollisionskörper, RTS-Kamera, Bild speichern."))
        self.optionen_menue = QMenu(self)
        self.b_masst = self.optionen_menue.addAction("🧍  Maßstab 1,8 m")
        self.b_masst.setCheckable(True)
        self.b_masst.setToolTip("Stellt eine Figur von 1,8 m neben das Modell, damit du die Größe einschätzen kannst.")
        self.b_masst.toggled.connect(lambda an: self.ansicht.masstab(an))
        self.b_kollision = self.optionen_menue.addAction("🧱  Kollision zeigen")
        self.b_kollision.setCheckable(True)
        self.b_kollision.setToolTip("Zeigt die Kollisionskörper als magentafarbenes Gitter. Sie sind fürs Spiel da und sonst ausgeblendet.")
        self.b_kollision.toggled.connect(lambda an: self.ansicht.kollision_zeigen(an))
        self.optionen_menue.addSeparator()
        self.optionen_menue.addAction("🎥  RTS-Kamera (schräg von oben)").triggered.connect(lambda: self.ansicht.rts_kamera())
        self.optionen_menue.addAction("📸  Bild speichern …").triggered.connect(self._bild_speichern)
        for t in ("💡  Licht (kommt später)", "✏️  Aufmalen (kommt später)"):
            self.optionen_menue.addAction(t).setEnabled(False)
        self.b_optionen.clicked.connect(lambda: self.optionen_menue.exec(self.b_optionen.mapToGlobal(QPoint(0, self.b_optionen.height() + 2))))
        leiste.layout().addWidget(self.b_optionen)
        links.addWidget(leiste)
        self.werkzeugleiste = leiste

        # Zustände (Ruhe, ausgefahren, ausgeklappt …) und Bewegungen (Clips): nur bei Modellen mit Clips oder Gelenken – UI13:
        # als schlanke Clip-Leiste DIREKT UNTER der Bühne (vorher in der Werkzeugleiste, wo sie bei schmalem Fenster oder
        # offener Chat-Leiste abgeschnitten wurde). Ein Klick auf einen Zustand stellt das Modell weich um, die Kamera bleibt.
        # Der Spieler nutzt dieselben Viewer-Befehle wie der Prüfstand (siehe app/ui/clipleiste.py).
        from app.ui.clipleiste import ClipLeiste
        self._zdaten: dict = {"zustaende": []}
        self._zustand_id = "ruhe"
        self._z_glb: Path | None = None          # GLB, für die die Zustände gelten
        self._z_fuer: tuple | None = None        # (Bereich, Modell): anderes Modell = zurück auf Ruhe
        self.zustand_segment: Segment | None = None
        self._clipleiste_ansicht = None          # (wird nach dem Anlegen der 3D-Ansicht gebaut)

        # Vergleichsleiste (nur im Vergleichsmodus): links = gezeigte Version, rechts = Vergleich, Art, Wischregler
        self.vgl_leiste = rahmen("leiste", "fluss", 8, (10, 6, 10, 6))
        self.vgl_leiste.setObjectName("vergleichsleiste")
        vl = self.vgl_leiste.layout()
        vl.addWidget(label("⇄ Vergleich", "fett"))
        self.vgl_links = QComboBox()
        karte(self.vgl_links, "Linke Seite", "Die gezeigte Version. Wünsche und Markierungen gehören zu ihr.")
        self.vgl_links.activated.connect(lambda i: self._vgl_links_gewaehlt(self.vgl_links.itemData(i)))
        vl.addWidget(self.vgl_links)
        vl.addWidget(label("mit", "dim"))
        self.vgl_rechts = QComboBox()
        karte(self.vgl_rechts, "Rechte Seite", "Die Version zum Vergleichen. Auch ein Klick auf eine Version unten setzt sie hier ein.")
        self.vgl_rechts.activated.connect(lambda i: self._vgl_setze(self.vgl_rechts.itemData(i)))
        vl.addWidget(self.vgl_rechts)
        self.vgl_arten = QButtonGroup(self)
        self.vgl_art_knoepfe = {}
        for art, text, tip in (("nebeneinander", "◫ Nebeneinander", "Beide Versionen nebeneinander, gleiche Kamera."),
                               ("wischen", "⇹ Wischen", "Beide Versionen übereinander – mit dem Regler wischst du von der einen zur anderen.")):
            b = knopf(text, "werkzeug", checkbar=True, tip=(text[2:], tip))
            b.clicked.connect(lambda _=False, a=art: self._vgl_art(a))
            self.vgl_arten.addButton(b)
            self.vgl_art_knoepfe[art] = b
            vl.addWidget(b)
        self.vgl_art_knoepfe["nebeneinander"].setChecked(True)
        self.vgl_regler = QSlider(Qt.Horizontal)
        self.vgl_regler.setRange(2, 98)
        self.vgl_regler.setValue(50)
        self.vgl_regler.setFixedWidth(130)
        self.vgl_regler.valueChanged.connect(lambda v: self.ansicht.vergleich_teilung(v / 100))
        karte(self.vgl_regler, "Wischregler", "Schiebt die Trennlinie: links die gezeigte Version, rechts die Vergleichsversion.")
        self.vgl_regler.hide()
        vl.addWidget(self.vgl_regler)
        self.b_vgl_aus = knopf("✕ Beenden", "werkzeug", lambda: self._vergleich_beenden(), ("Vergleich beenden", "Zurück zur normalen Ansicht."))
        vl.addWidget(self.b_vgl_aus)
        self.vgl_leiste.hide()
        links.addWidget(self.vgl_leiste)

        self.ansicht = Ansicht3D()
        self.ansicht.setMinimumSize(320, 160)                      # UI13/LA1: 160 statt 240 – Platz für Clip-Leiste, 1080p bei 125 %
        self.ansicht.markiert.connect(self._markiert)
        self.ansicht.markierung_gewaehlt.connect(self._marke_fokus)
        self.ansicht.webgl_status.connect(self._webgl)
        self.ansicht.ansicht_gewaehlt.connect(self._ansicht_gewaehlt)
        self.ansicht.zustand_stand.connect(self._zustand_stand)
        self.ansicht.geladen.connect(self._zustand_vorschau_planen)
        self._sprung_nr = None                                      # CL1: Chat → nach dem Laden zur Markierung springen
        self.ansicht.geladen.connect(lambda _n: QTimer.singleShot(200, self._sprung_jetzt))
        buehne = rahmen("buehne", "v", 4, (0, 0, 0, 0))            # organischer Rahmen um das WebGL-Feld
        self.eingabe_ansicht = _Eingabeansicht()                   # Eingabebild groß (statt 3D), mit „zurück zum Modell“
        self.eingabe_ansicht.zurueck.connect(self._eingabe_schliessen)
        self.stapel_3d = QStackedWidget()
        self.stapel_3d.addWidget(self.ansicht)
        self.stapel_3d.addWidget(self.eingabe_ansicht)
        # RS1: alles entschieden + Runde offen: mitten im Bild der große Knopf „🏁 Fertig – an die KI geben“ (statt der Bühne –
        # über dem WebGL-Feld liegen keine Kind-Widgets zuverlässig). „Modell wieder zeigen“ blendet ihn für die Runde aus.
        from app.ui.runden_leiste import RundenFertigKarte
        self._fertig_weg: int | None = None                         # Runde, deren Karte Timo weggeklickt hat
        self.fertig_karte = RundenFertigKarte(kontext, anzeigen=self._fertig_karte_anzeigen, zurueck=self._fertig_karte_weg)
        self.fertig_seite = QWidget()
        self.fertig_seite.setObjectName("fertig_seite")
        self.fertig_seite.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)   # Bühne nicht höher zwingen (AU4/LA1)
        fs = QVBoxLayout(self.fertig_seite)
        fs.setContentsMargins(16, 16, 16, 16)
        fs.addStretch(1)
        fz = QHBoxLayout()                                          # ohne Ausrichtungs-Flags: umbrechende Texte bekommen ihre Höhe
        fz.addStretch(1)
        fz.addWidget(self.fertig_karte, 3)
        fz.addStretch(1)
        fs.addLayout(fz)
        fs.addStretch(2)
        self.stapel_3d.addWidget(self.fertig_seite)
        # Ego-Hinweis über der Bühne (nur in der Ego-Kamera): Tasten, Fokus-Tipp, „Dach ausblenden“, Beenden
        self.ego_hinweis = QFrame()
        self.ego_hinweis.setObjectName("ego_hinweis")
        self.ego_hinweis.setStyleSheet(f"QFrame#ego_hinweis {{ background: rgba(0, 229, 255, 34); border: 1px solid {FARBEN['cyan']}; "
                                       "border-radius: 12px; }")
        eh = QHBoxLayout(self.ego_hinweis)
        eh.setContentsMargins(12, 5, 8, 5)
        eh.setSpacing(10)
        self.ego_text = label("👣 <b>Begehen</b> · <b>W A S D</b> / Pfeile laufen · <b>Umschalt</b> schneller · "
                              "<b>Maus ziehen</b> umsehen · <b>Leertaste</b> springen (in der Luft nochmal + halten = Jetpack) · "
                              "<b>C</b> = Fliegen (<b>E</b>/<b>Q</b> hoch/runter) · <b>W</b>/<b>E</b> an Leitern klettern · "
                              "<b>F</b> Tür auf/zu · <b>K</b>: Kollisionskörper zeigen · <b>Esc</b> zurück · Tasten reagieren nicht? Einmal ins Bild klicken.",
                              "text", wort=True)
        self.ego_text.setTextFormat(Qt.RichText)
        self.ego_text.setObjectName("ego_text")
        eh.addWidget(self.ego_text, 1)
        # EG1: Kollision im Begehen (an = an den Kollisionskörpern bzw. der sichtbaren Form abprallen, aus = frei fliegen)
        self.s_ego_kollision = knopf("🧱 Kollision", "werkzeug", checkbar=True,
                                     klick=lambda an: self.ansicht.ego_kollision(bool(an)),
                                     tip=("Kollision beim Begehen", "An: Du prallst an den Kollisionskörpern des Modells ab "
                                          "(ohne Kollisionskörper an der sichtbaren Form), mit Schwerkraft und Stufen bis 0,35 m. "
                                          "Aus: freies Fliegen durch Wände, E/Q hoch/runter.", "", "Taste C im Bild schaltet ebenso um."))
        self.s_ego_kollision.setObjectName("ego_kollision")
        self.s_ego_kollision.setChecked(True)
        eh.addWidget(self.s_ego_kollision, 0, Qt.AlignVCenter)
        self.s_dach = knopf("🏠 Dach ausblenden", "werkzeug", checkbar=True, klick=lambda an: self.ansicht.dach_ausblenden(bool(an)),
                            tip=("Dach ausblenden", "Blendet das Dach (Knoten „Roof“) aus, solange du drinnen herumläufst. "
                                 "Beim Verlassen der Ego-Kamera ist es wieder da."))
        self.s_dach.setObjectName("ego_dach")
        self.s_dach.hide()
        eh.addWidget(self.s_dach, 0, Qt.AlignVCenter)
        self.b_ego_aus = knopf("✕", "werkzeug", lambda: self.ego_umschalten(False), ("Begehen beenden", "Zurück zur normalen Kamera (wie Esc)."))
        self.b_ego_aus.setFixedWidth(34)
        eh.addWidget(self.b_ego_aus, 0, Qt.AlignVCenter)
        self.ego_hinweis.hide()
        eg = QHBoxLayout()
        eg.setContentsMargins(8, 6, 8, 0)
        eg.addWidget(self.ego_hinweis)
        buehne.layout().addLayout(eg)
        buehne.layout().addWidget(self.stapel_3d, 1)
        self.clipleiste = ClipLeiste(self.ansicht)
        self.zustand_leiste = self.clipleiste.zustand_leiste
        self.z_titel, self.z_platz, self.z_hinweis = self.clipleiste.z_titel, self.clipleiste.z_platz, self.clipleiste.z_hinweis
        self.b_abspielen = self.clipleiste.b_play
        self.clipleiste.gestartet.connect(self._clip_gestartet)
        self.clipleiste.beendet.connect(self._clip_beendet)
        self.clipleiste.zweizeilig.connect(lambda _z: self._hilfe_sichtbar())
        self.clipleiste.pose_geaendert.connect(lambda: self._marken_senden())    # CL1: Marker dieser Clip-Stelle voll zeigen
        self.clipleiste.pose_geaendert.connect(self._zustand_sicht_pruefen)     # LA1: Zustandsknopf zeigt die Clip-Pose
        self.clipleiste.angehalten.connect(self._zustand_sicht_pruefen)
        # AU4: Töne aus „Ton kneten“ an Clips – „🔊“ am Clip, 🔇, synchrones Mitspielen (app/ui/clip_ton.py)
        from app.ui.clip_ton import ClipTon, TonKnoepfe
        self.clip_ton = ClipTon(self.ansicht, self)
        self.ton_knoepfe = TonKnoepfe(self, self.clipleiste, self.clip_ton)
        cl = QHBoxLayout()
        cl.setContentsMargins(8, 2, 8, 0)
        cl.addWidget(self.clipleiste)
        buehne.layout().addLayout(cl)
        links.addWidget(buehne, 1)
        fuss = QHBoxLayout()
        fuss.setContentsMargins(14, 0, 10, 2)
        self.info = label("", "klein", wort=True)
        fuss.addWidget(self.info, 1)
        self.b_rechts = knopf("🖱 Rechte Taste: drehen", "werkzeug", checkbar=True, klick=self._rechte_taste,
                              tip=("Rechte Maustaste", "Legt fest, was Ziehen mit der rechten Taste macht: das Modell drehen oder es verschieben.",
                                   "", "Die mittlere Taste verschiebt immer, das Mausrad zoomt. Links ziehen dreht immer."))
        fuss.addWidget(self.ton_knoepfe.b_stumm)          # AU4: Clip-Töne stumm (nur sichtbar, wenn es welche gibt)
        fuss.addWidget(self.b_rechts)
        buehne.layout().addLayout(fuss)
        self._webgl(True, "")
        # Kennzahlen nebeneinander (nur im Vergleich)
        self.kennzahlen = rahmen("karte2", "v", 0, (14, 6, 14, 6))
        self.kennzahlen.setObjectName("kennzahlen")
        self.kz_gitter = QGridLayout()
        self.kz_gitter.setHorizontalSpacing(18)
        self.kz_gitter.setVerticalSpacing(2)
        self.kennzahlen.layout().addLayout(self.kz_gitter)
        self.kennzahlen.hide()
        self.versionen = QListWidget()
        self.versionen.setViewMode(QListWidget.IconMode)
        self.versionen.setFlow(QListWidget.LeftToRight)
        self.versionen.setWrapping(False)
        self.versionen.setGridSize(QSize(100, 108))
        self.versionen.setIconSize(QSize(72, 72))
        self.versionen.setMinimumHeight(VERSIONEN_HOEHE)          # Platz für Kachel + Beschriftung + evtl. Rollbalken
        self.versionen.setMaximumHeight(VERSIONEN_HOEHE + 12)     # LA1: der übrige Platz gehört der 3D-Bühne (vorher ~200 px leer)
        self.versionen.viewport().installEventFilter(self)
        self.versionen.setMouseTracking(True)
        self.versionen.setObjectName("versionen")
        self.versionen.setMovement(QListWidget.Static)
        self.versionen.currentItemChanged.connect(self._version_gewaehlt)
        self.versionen.setContextMenuPolicy(Qt.CustomContextMenu)
        self.versionen.customContextMenuRequested.connect(self._versionen_menue)
        self.vergleich = label("", "klein", wort=True)             # „Was ist anders?“ zur gewählten Version
        self.vergleich.setContentsMargins(14, 0, 10, 0)
        links.addWidget(self.vergleich)
        unten_reihe = QHBoxLayout()                               # Versionsleiste; im Vergleich rechts daneben die Kennzahlen
        unten_reihe.setSpacing(10)
        unten_reihe.addWidget(self.versionen, 2)
        unten_reihe.addWidget(self.kennzahlen, 3)
        links.addLayout(unten_reihe)
        hl.addLayout(links, 1)
        self._links = links
        self._innen.umbrechend = [self.warteleiste, self.rundenleiste, self.werkzeugleiste, self.vgl_leiste, self.vergleich,
                                  (self.info, self.b_rechts), self.ego_hinweis]

        # --- Mitte: Schublade (öffnet sich per Kachel, die 3D-Ansicht bleibt daneben sichtbar)
        self.schublade = Schublade()
        self.schublade.geschlossen.connect(self._kacheln_markieren)
        self.schublade.geschlossen.connect(self._platz_fuer_schublade)
        hl.addWidget(self.schublade)
        sm = {k: self.schublade.seite(k, nr, t, u) for k, nr, t, u in BEREICHE[:3]}
        # 🧪 Prüfstand: eigene Schublade (Schadenszustände, Bewegung mit Gelenken/Clips/Durchdringung, Feedback), 3D daneben
        from app.ui.bewegung import BewegungPanel
        from app.ui.pruefstand import PruefstandPanel
        self.bewegung = BewegungPanel(self.ansicht, getattr(fenster, "hg", None))
        self.pruefstand = PruefstandPanel(self.ansicht, self.bewegung, getattr(fenster, "hg", None))
        self.schublade.seite("pruefstand", "🧪", "Prüfstand", "Hält es was aus, bewegt es sich richtig? Zustände umschalten, "
                             "Gelenke stellen, Clips abspielen – und gleich Wünsche dalassen.").addWidget(self.pruefstand)
        self.schublade.geschlossen.connect(self._bewegung_ende)
        self.pruefstand.wunsch_hier.connect(self._pruefstand_wunsch_hier)
        self.pruefstand.wunsch_abbrechen.connect(lambda: self.wunsch_abbrechen())
        self.pruefstand.neu_box.installEventFilter(self)
        self.pruefstand.neu_text.installEventFilter(self)
        self.pruefstand.wunsch_allgemein.connect(lambda: self.allgemeiner_wunsch(im_pruefstand=True))
        self.pruefstand.wunsch_speichern.connect(lambda: (setattr(self, "_neu_ziel", "pruefstand"), self._marke_anlegen()))
        self.pruefstand.wunsch_gewaehlt.connect(self._springe)
        self.pruefstand.ego_umschalten.connect(self.ego_umschalten)
        self.ansicht.ego_stand.connect(self._ego_stand)
        self.pruefstand.zustand_gewaehlt.connect(lambda _z: self._pruefstand_stand_pruefen())
        self.pruefstand.zustand_gewaehlt.connect(lambda _z: self._pruefkoerper_senden())
        self.pruefstand.zustand_gewaehlt.connect(lambda z: self.clip_ton.zustand_wechsel("pruefstand", z))   # AU5
        self._ps_stand: str | None = None
        self._ps_timer = QTimer(self)                      # Stand (Zustand, Gelenke, Clip) für Wunschtext und blasse Marken
        self._ps_timer.setInterval(400)
        self._ps_timer.timeout.connect(self._pruefstand_stand_pruefen)

        # --- rechts: vier große Kacheln; „Entscheiden“ hat die großen Knöpfe direkt dabei
        spalte_innen = QWidget()
        spalte_innen.setObjectName("kachelspalte")
        rl = QVBoxLayout(spalte_innen)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(10)
        self.kacheln: dict[str, HauptKachel] = {}
        for k_, nr, t, _u in BEREICHE[:3]:
            kach = HauptKachel(nr, t, "", lambda _=False, k_=k_: self.schublade_umschalten(k_))
            karte(kach, t, _u, "", "Klick öffnet die Bearbeitung daneben – die 3D-Ansicht bleibt sichtbar.")
            self.kacheln[k_] = kach
            rl.addWidget(kach)
            if k_ == "wuensche":                     # PL1: eigene Kachel „✔ Zu prüfen“ direkt unter den Wünschen
                from app.ui.pruefliste import PruefKachel
                self.pruef_kachel = PruefKachel(lambda _=False: self.schublade_umschalten("pruefen"))
                rl.addWidget(self.pruef_kachel)
                # AE1: „📝 Was ist neu in vN“ – Änderungsbericht der gezeigten Version (eigene Schublade)
                from app.ui.aenderungsbericht import knopf_text as _ae_text
                self.b_was_neu = knopf(_ae_text(None), "werkzeug", klick=lambda: self.schublade_umschalten("neu"),
                                       tip=("Was ist neu?", "Was die KI an dieser Version geändert hat – Wunsch für Wunsch "
                                            "mit ✓ umgesetzt, ◐ teilweise oder ✗ nicht umgesetzt und wie es gemacht wurde."))
                self.b_was_neu.setObjectName("b_was_neu")
                self.b_was_neu.hide()
                rl.addWidget(self.b_was_neu)
        rl.addStretch(1)
        self.entscheid_karte = rahmen("seiter", "v", 8, (12, 14, 12, 14))
        self.entscheid_karte.setObjectName("entscheiden")
        ek = self.entscheid_karte.layout()
        s4 = Abschnitt("4", "Entscheiden", "")
        s4.titel.setStyleSheet(f"margin-top: 0px; font-size: {GROESSE['gross']}px;")
        self.s4 = s4
        ek.addWidget(s4)
        self.status_hinweis = banner("", "warn")
        s4.add(self.status_hinweis)
        u = s4.inhalt
        rl.addWidget(self.entscheid_karte)
        # LA1: die Kacheln rollen bei niedrigem Fenster (vorher bestimmten sie mit ~560 px die Mindesthöhe der Seite)
        spalte = QScrollArea()
        spalte.setObjectName("kachelspalte_rollbereich")
        spalte.setWidgetResizable(True)
        spalte.setFrameShape(QFrame.NoFrame)
        spalte.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        spalte.setStyleSheet("QScrollArea#kachelspalte_rollbereich { background: transparent; }")
        spalte.viewport().setAutoFillBackground(False)
        spalte_innen.setAttribute(Qt.WA_TranslucentBackground, True)
        spalte.setWidget(spalte_innen)
        spalte.setFixedWidth(SPALTE_BREITE)
        spalte.setMinimumHeight(120)
        hl.addWidget(spalte)
        self.spalte = spalte
        self.spalte_innen = spalte_innen

        # Seite 1: Modell & Prüfung
        m1 = sm["modell"]
        m1.addWidget(label("Steckbrief", "h3"))
        self.kv = QVBoxLayout()
        self.kv.setSpacing(6)
        m1.addLayout(self.kv)
        self.pruef_falter = QWidget()                              # Prüfung: ganz offen, große Zeilen
        pf = QVBoxLayout(self.pruef_falter)
        pf.setContentsMargins(0, 0, 0, 0)
        pf.setSpacing(6)
        self.pruef_titel_label = label("Prüfung", "h3")
        pf.addWidget(self.pruef_titel_label)
        self.pruef = QVBoxLayout()
        self.pruef.setSpacing(6)
        pf.addLayout(self.pruef)
        self.pruef_titel = self.pruef_falter
        m1.addWidget(self.pruef_falter)
        m1.addWidget(label("Gegenüber der vorigen Version", "h3"))
        self.vergleich_lang = label("", "text", wort=True)
        m1.addWidget(self.vergleich_lang)
        self.b_vgl_aus_schublade = knopf("⇄ Mit einer anderen Version vergleichen", klick=lambda: self.vergleich_starten(),
                                         tip=("Versionen vergleichen", "Zeigt diese und die vorige Version nebeneinander, mit gemeinsamer Kamera."))
        m1.addWidget(self.b_vgl_aus_schublade)
        m1.addStretch(1)

        # Seite 2: Deine Wünsche
        m2 = sm["wuensche"]
        # Prüfliste (UI13/PL1): Wünsche zu früheren Versionen stehen in einer eigenen Schublade „Zu prüfen“ (Kachel ✔ rechts,
        # volle Höhe, große Einträge). Hier oben nur ein Verweis dorthin.
        from app.ui.pruefliste import PrueflisteWidget
        self.b_zu_pruefen = knopf("", "werkzeug", klick=lambda: self.schublade_oeffnen("pruefen"),
                                  tip=("Zu prüfen", "Deine Wünsche zu früheren Versionen – mit Bild, Antwort der KI und „Zur Stelle springen“."))
        self.b_zu_pruefen.setObjectName("b_zu_pruefen")
        self.b_zu_pruefen.hide()
        m2.addWidget(self.b_zu_pruefen)
        mp = self.schublade.seite("pruefen", "✔", "Zu prüfen", "Deine Wünsche zu früheren Versionen – ist das in dieser Version "
                                  "umgesetzt? Hinspringen, nachsehen, abhaken.")
        self.pruefliste = PrueflisteWidget(kompakt=False, titel="✔ Zu prüfen aus früheren Versionen", gross=True)
        self.pruefliste.gewaehlt.connect(self._pruef_springe)
        self.pruefliste.abhaken.connect(self._pruef_abhaken)
        self.pruefliste.nicht_umgesetzt.connect(self._pruef_nicht_umgesetzt)
        mp.addWidget(self.pruefliste)
        mp.addStretch(1)
        mn = self.schublade.seite("neu", "📝", "Was ist neu", "Was die KI an dieser Version gegenüber der vorigen geändert hat. "
                                  "Klick auf einen Wunsch springt zur Stelle, die du markiert hattest.")
        from app.ui.aenderungsbericht import AenderungsBericht
        self.was_neu = AenderungsBericht(gross=True)
        self.was_neu.gewaehlt.connect(self._was_neu_springe)
        mn.addWidget(self.was_neu)
        mn.addStretch(1)
        self.wuensche = QVBoxLayout()
        self.wuensche.setSpacing(8)
        m2.addLayout(self.wuensche)
        self.b_stelle = knopf("⭕  Stelle am Modell markieren", "gross", klick=lambda: self.b_markieren.setChecked(True),
                              tip=("Stelle markieren", "Schaltet oben „Markieren“ ein. Danach klickst du auf die Stelle am Modell und schreibst dazu, was sich ändern soll."))
        m2.addWidget(self.b_stelle)
        self.b_allgemein = knopf("💬  + Allgemeiner Wunsch (ohne Stelle)", "gross", klick=lambda: self._allgemein_feld_zeigen(),
                                 tip=("Allgemeiner Wunsch", "Ein Wunsch fürs ganze Modell, ohne eine Stelle anzuklicken: springt zum "
                                      "Feld unten – Text, Diktat, Änderungsarten, dann „＋ Wunsch hinzufügen“."))
        m2.addWidget(self.b_allgemein)
        self.neu_box = rahmen("wunsch", "v", 8, (12, 12, 12, 12))
        nb = self.neu_box.layout()
        self.marke_hinweis = label("", "warn", wort=True)
        kopf = QHBoxLayout()
        kopf.setSpacing(6)
        kopf.addWidget(self.marke_hinweis, 1)
        # KW1: Eingabe ohne Wunsch schließen – ✕, „Abbrechen“, Esc oder Klick daneben; die gesetzte Stelle wird verworfen
        self.b_wunsch_weg = knopf("✕", "werkzeug", klick=lambda: self.wunsch_abbrechen(),
                                  tip=("Schließen", "Ohne Wunsch schließen – die gesetzte Stelle wird verworfen (auch Esc oder "
                                       "ein Klick daneben, solange nichts geschrieben ist)."))
        self.b_wunsch_weg.setObjectName("b_wunsch_weg")
        kopf.addWidget(self.b_wunsch_weg, 0, Qt.AlignTop)
        nb.addLayout(kopf)
        self.neu_text = QLineEdit()
        self.neu_text.setPlaceholderText("Was soll sich an dieser Stelle ändern?")
        # Speichern während des Diktats: erst übertragen, dann mit vollem Text speichern (diktat_knopf.wache)
        marke_speichern = wache(self.neu_text, self._marke_anlegen, lambda: self.b_marke)
        self.neu_text.returnPressed.connect(marke_speichern)
        nb.addWidget(mit_mikro(self.neu_text))
        self.neu_arten = AenderungsChips()                    # was an dieser Stelle anders werden soll
        nb.addWidget(self.neu_arten)
        self.neu_vorbild = VorbildAnhang()                    # BW1: Vorbild-Bild(er) zum Wunsch
        self.neu_vorbild.beobachte(self.neu_text)
        nb.addWidget(self.neu_vorbild)
        self.b_marke = knopf("＋ Wunsch speichern", "primaer", klick=marke_speichern)
        self.b_wunsch_abbrechen = knopf("Abbrechen", klick=lambda: self.wunsch_abbrechen(),
                                        tip=("Abbrechen", "Ohne Wunsch schließen – die gesetzte Stelle wird verworfen (auch Esc)."))
        zs = QHBoxLayout()
        zs.setSpacing(8)
        zs.addWidget(self.b_marke, 1)
        zs.addWidget(self.b_wunsch_abbrechen)
        nb.addLayout(zs)
        for taste in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(taste), self.neu_box, activated=self.b_marke.click, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_Escape), self.neu_box, activated=lambda: self.wunsch_abbrechen(),
                  context=Qt.WidgetWithChildrenShortcut)
        self._daneben = _DanebenWaechter(self, self._wunsch_daneben)    # Klick daneben (nur solange eine Eingabe offen ist)
        self.neu_box.installEventFilter(self)
        self.neu_text.installEventFilter(self)                          # Esc im Feld (auch ohne aktives Fenster)
        self.neu_box.hide()
        m2.addWidget(self.neu_box)
        m2.addSpacing(6)
        # PL1: EIN Weg für allgemeine Wünsche – Feld + „＋ Wunsch hinzufügen“ (Strg+Enter); danach steht er in der Liste oben
        # (💬, „ganzes Modell“), das Feld ist leer. Text, der beim Nachbessern noch im Feld steht, wird automatisch übernommen.
        self.allg_titel = label("💬 Allgemeiner Wunsch (fürs ganze Modell)", "h3")
        m2.addWidget(self.allg_titel)
        self.anmerkung = textfeld(hoehe=96, platzhalter="z. B. Griff zu dick, Klinge matter …")
        self.anmerkung.textChanged.connect(lambda: self._anm_timer.start())
        self.anmerkung.textChanged.connect(self._allg_knopf_aktualisieren)
        m2.addWidget(mit_mikro(self.anmerkung))
        # Während das Diktat läuft, ist „＋ Wunsch hinzufügen“ schon klickbar: ein Klick stoppt die Aufnahme, überträgt
        # und übernimmt den Wunsch (wie „＋ Wunsch speichern“ bei einer Stelle) – kein zweiter Klick auf 🎤 nötig.
        self.anmerkung._diktat_knopf.toggled.connect(lambda _an: self._allg_knopf_aktualisieren())
        m2.addWidget(label("Betrifft (mehrere möglich):", "dim"))
        self.anmerkung_arten = AenderungsChips()
        self.anmerkung_arten.geaendert.connect(lambda _a: self._anm_timer.start())
        m2.addWidget(self.anmerkung_arten)
        self.anm_vorbild = VorbildAnhang()                    # BW1: Vorbild-Bild(er) zum allgemeinen Wunsch
        self.anm_vorbild.beobachte(self.anmerkung)
        m2.addWidget(self.anm_vorbild)
        allg_hinzu = wache(self.anmerkung, self._allgemein_hinzufuegen, lambda: self.b_allg_hinzu)
        self.b_allg_hinzu = knopf("＋ Wunsch hinzufügen", "primaer", klick=allg_hinzu,
                                  tip=("Wunsch hinzufügen", "Legt den Text als allgemeinen Wunsch (ganzes Modell) in die Liste oben. "
                                       "Dort kannst du ihn ändern oder löschen. Läuft gerade das Diktat (🎤), stoppt ein Klick "
                                       "die Aufnahme und übernimmt den gesprochenen Wunsch sofort. Kürzel: Strg+Enter."))
        self.b_allg_hinzu.setEnabled(False)
        m2.addWidget(self.b_allg_hinzu)
        self.anmerkung.installEventFilter(self)              # Strg+Enter = „＋ Wunsch hinzufügen“ (siehe eventFilter)
        m2.addSpacing(4)
        self.ablauf_hinweis = label("1. Wünsche sammeln (Stelle markieren oder allgemein) → 2. „Nachbessern“ schickt alle an die KI",
                                    "dim", wort=True)
        self.ablauf_hinweis.setObjectName("ablauf_hinweis")
        m2.addWidget(self.ablauf_hinweis)
        m2.addStretch(1)
        self._anm_timer = QTimer(self)
        self._anm_timer.setSingleShot(True)
        self._anm_timer.setInterval(700)
        self._anm_timer.timeout.connect(self._anmerkung_speichern)
        self._anm_timer.timeout.connect(self._kacheln_aktualisieren)

        # Seite 3: Anpassen & Materialien
        m3 = sm["anpassen"]
        self.material = MaterialAbschnitt(kontext, self.ansicht, self._meld)
        self.ansicht.flaeche_gewaehlt.connect(self.material.flaeche_gewaehlt)
        m3.addWidget(self.material)
        self.material_linie = trennlinie()                        # (bleibt für Tests/Kompatibilität, unsichtbar)
        self.material_linie.hide()
        s3 = FaltAbschnitt("", "Anpassen", "Verändert das Modell selbst. Es entsteht eine neue Version – die alte bleibt erhalten.", offen=True)
        self.s3 = s3
        self.reduz_regler = QSlider(Qt.Horizontal)
        self.reduz_regler.setRange(REDUZIER_MIN, REDUZIER_MAX)
        self.reduz_regler.setSingleStep(500)
        self.reduz_regler.setPageStep(5_000)
        self.reduz_regler.setValue(8_000)
        self.reduz_regler.valueChanged.connect(self._regler)
        self.reduz_wert = label("", "fett")
        karte(self.reduz_regler, "Dreiecke", "Dreiecke sind die kleinen Flächen, aus denen das Modell besteht. Weniger davon = schnelleres Spiel, gröbere Form.")
        s3.add(zeile(label("Ziel:", "dim"), self.reduz_wert, "|"))
        s3.add(self.reduz_regler)
        self.b_reduz = AktionsKnopf("📉", "Leichter machen fürs Spiel", "", self._reduzieren)
        s3.add(self.b_reduz)
        self.b_ausr = AktionsKnopf("🧭", "Richtig hinstellen", "Boden unten, mittig – gut zu platzieren.", self._ausrichten)
        s3.add(self.b_ausr)
        self.b_masst_setzen = AktionsKnopf("📏", "Größe festlegen …", "Du sagst, wie hoch oder lang es sein soll.", self._masstab_setzen)
        s3.add(self.b_masst_setzen)
        s3.add(AktionsKnopf("🎨", "Textur backen", "Packt die Farben fest in ein Bild.", spaeter=True))
        s3.add(AktionsKnopf("🪜", "LOD (Detailstufen)", "Einfachere Fassungen für die Ferne.", spaeter=True))
        m3.addWidget(s3)
        m3.addStretch(1)
        self._regler(8_000)

        # 4 Entscheiden (Knöpfe direkt in der Karte rechts unten)
        self.box_offen = QWidget()
        bo = QVBoxLayout(self.box_offen)
        bo.setContentsMargins(0, 0, 0, 0)
        bo.setSpacing(8)
        self.b_ok = GrosserKnopf("✓  Passt so – abnehmen", "", "primaer",
                                 wache(self.anmerkung, self._abnehmen, lambda: self.b_ok, leer_ok=True))
        karte(self.b_ok, "Passt so – abnehmen", "Das Modell ist fertig und wird bereitgestellt. Das kannst nur du entscheiden.", "",
              "Danach kannst du es speichern; die Abnahme lässt sich zurücknehmen.")
        bo.addWidget(self.b_ok)
        # VL1: gut genug fürs Spiel, aber noch nicht fertig – liefern, das Modell bleibt in Arbeit
        self.b_vorab = GrosserKnopf(entscheidung.VORAB_KNOPF, "", "neutral",
                                    wache(self.anmerkung, self._vorab_liefern, lambda: self.b_vorab, leer_ok=True))
        self.b_vorab.setObjectName("b_vorab")
        self._vorab_karte(False)
        bo.addWidget(self.b_vorab)
        zwei = QVBoxLayout()                                  # untereinander: volle Breite, nichts bricht um
        zwei.setSpacing(8)
        self.b_nachbessern = GrosserKnopf("↻  Nachbessern", "", "neutral", self._nachbessern_zeigen)
        karte(self.b_nachbessern, "Nachbessern", "Schickt deine Wünsche und Markierungen zurück: neu kneten oder den KI-Assistenten beauftragen.")
        self.b_weg = GrosserKnopf("✗  Verwerfen", "", "gefahr",
                                  wache(self.anmerkung, self._verwerfen, lambda: self.b_weg, leer_ok=True))
        karte(self.b_weg, "Verwerfen", "Das Modell fliegt aus der Warteschlange. Du kannst es später wieder aufnehmen.")
        zwei.addWidget(self.b_nachbessern)
        zwei.addWidget(self.b_weg)
        bo.addLayout(zwei)
        # Nachbessern öffnet ein kleines Menü mit zwei Wegen (spart Platz im Panel)
        self.nachbessern_menue, self.b_neu_kneten, self.b_ki = entscheidung.baue_nachbessern_menue(
            self, wache(self.anmerkung, self._neu_kneten, leer_ok=True), wache(self.anmerkung, self._ki_beauftragen, leer_ok=True))
        u.addWidget(self.box_offen)

        self.box_fertig = QWidget()
        bf = QVBoxLayout(self.box_fertig)
        bf.setContentsMargins(0, 0, 0, 0)
        bf.setSpacing(6)
        # Statuskarte „Bereitgestellt als …“ – bei KI-Aufträgen ist das schon die Übergabe, Speichern ist dann nur noch ein Extra
        self.liefer_karte = banner("", "ok")
        self.liefer_karte.setObjectName("liefer_karte")
        self.liefer_karte.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bf.addWidget(self.liefer_karte)
        self.fertig_text = label("", "dim", wort=True)
        bf.addWidget(self.fertig_text)
        self.b_speichern = GrosserKnopf("💾  Modell speichern unter …", "Kopiert die GLB-Datei dorthin, wo du sie brauchst.", "primaer", self._speichern_unter)
        bf.addWidget(self.b_speichern)
        self.b_notiz = AktionsKnopf("📋", "Übergabe-Notiz kopieren",
                                    "Pfad, Version, Kennzahlen und Änderungen in die Zwischenablage – zum Einfügen in die KI-Sitzung.",
                                    self._notiz_kopieren)
        bf.addWidget(self.b_notiz)
        self.b_ordner = AktionsKnopf("📂", "Ordner öffnen", "Zeigt die fertige Datei im Dateimanager.", self._ordner_oeffnen)
        bf.addWidget(self.b_ordner)
        self.b_paket = AktionsKnopf("📦", "Paket exportieren …",                  # PK1
                                    "Die ganze Lieferung (Detailstufen, Varianten, Beilagen, Prüfsummen) als eine ZIP-Datei "
                                    "mit Paketbeschreibung in einen Ordner deiner Wahl.", self._paket_exportieren)
        bf.addWidget(self.b_paket)
        self.b_speichern_neben = AktionsKnopf("💾", "Zusätzlich woanders speichern …",
                                              "Nicht nötig: die KI holt das Modell aus den Lieferungen. Nur falls du eine eigene Kopie willst.",
                                              self._speichern_unter)
        bf.addWidget(self.b_speichern_neben)
        # VL1: Version ist vorab geliefert – weitere Wünsche schicken oder doch endgültig liefern
        self.b_vorab_wuensche = AktionsKnopf("🤖", "Wünsche an die KI schicken",
                                             "Markierungen und Anmerkung gehen an deine KI-Session. Das Spiel behält bis zur "
                                             "nächsten Lieferung diese Vorab-Fassung.",
                                             wache(self.anmerkung, self._vorab_wuensche, leer_ok=True))
        self.b_vorab_wuensche.setObjectName("b_vorab_wuensche")
        self.b_endgueltig = AktionsKnopf("✓", "Doch fertig – endgültig liefern",
                                         "Diese Version wird die endgültige Fassung; der Auftrag wird abgeschlossen.",
                                         self._endgueltig_liefern)
        self.b_endgueltig.setObjectName("b_endgueltig")
        stelle = bf.indexOf(self.fertig_text) + 1          # gleich unter der Statuskarte, vor Speichern/Paket
        bf.insertWidget(stelle, self.b_endgueltig)
        bf.insertWidget(stelle, self.b_vorab_wuensche)
        self.b_zuruecknehmen = AktionsKnopf("↩", "Abnahme zurücknehmen", "Doch noch nicht fertig? Dann ist es wieder offen.", self._zuruecknehmen)
        bf.addWidget(self.b_zuruecknehmen)
        self.box_fertig.hide()
        u.addWidget(self.box_fertig)

        self.box_verworfen = QWidget()
        bv = QVBoxLayout(self.box_verworfen)
        bv.setContentsMargins(0, 0, 0, 0)
        self.b_aufnehmen = AktionsKnopf("↩", "Wieder aufnehmen", "Das Modell war verworfen – jetzt wieder offen.", self._wieder_aufnehmen)
        bv.addWidget(self.b_aufnehmen)
        self.box_verworfen.hide()
        u.addWidget(self.box_verworfen)
        self.meldung = label("", "ok", wort=True)
        self.meldung.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.meldung.hide()
        u.addWidget(self.meldung)

        kontext.auswahl_geaendert.connect(self.neu)
        kontext.daten_geaendert.connect(self._daten)
        kontext.job_ereignis.connect(self._job)
        self.neu()

    # ---------- Kacheln & Schublade ----------
    def schublade_oeffnen(self, schluessel: str):
        if schluessel != "pruefstand":
            self._bewegung_ende()
        self.schublade.zeige(schluessel)
        self._schublade_breite()
        self._kacheln_markieren()
        self._platz_fuer_schublade()

    def _platz_fuer_schublade(self):
        """Offene Schublade: Hilfezeile und Vergleichszeile unter der Bühne ausblenden (der Text steht in „Modell & Prüfung“),
        damit die schmalere 3D-Ansicht ihre Höhe behält."""
        offen = self.schublade.ist_offen()
        self._hilfe_sichtbar()
        self.vergleich.setVisible(self._vergleich_zeile_erlaubt())
        if not offen:
            self._platz_ordnen()

    def _vergleich_zeile_erlaubt(self) -> bool:
        """Die Zeile „v2 gegenüber v1: …“ über der Versionsleiste – nicht bei offener Schublade, nicht im Vergleich und
        (AU4) nicht, wenn die Bühne sonst unter BUEHNE_ZIEL px Höhe fiele (der Text steht auch in „Modell & Prüfung“)."""
        return not self.schublade.ist_offen() and self._vgl_version is None and not getattr(self, "_hoehe_knapp", False)

    def _hoehe_pruefen(self):
        """AU4: Wird die Bühne niedriger als BUEHNE_ZIEL (z. B. 1080p mit 125 % und Warte- und Rundenleiste), entfällt die
        Vergleichszeile unter der Bühne und die Versionsleiste zeigt kleine Kacheln; ist wieder Platz, kommt beides zurück."""
        if not hasattr(self, "stapel_3d") or not self.isVisible():
            return
        war = getattr(self, "_hoehe_knapp", False)
        normal = self.stapel_3d.height() - (self._knapp_gewinn if war else 0)    # so hoch wäre die Bühne ohne Sparen
        knapp = normal < BUEHNE_ZIEL
        if knapp != war:
            if knapp:
                zeile = (self.vergleich.height() + self._links.spacing()) if self.vergleich.isVisible() else 0
                self._knapp_gewinn = zeile + max(0, self.versionen.height() - VERSIONEN_KLEIN)
            self._hoehe_knapp = knapp
            self.vergleich.setVisible(self._vergleich_zeile_erlaubt())
            self._versionen_klein(knapp or self._vgl_version is not None)

    def _hilfe_sichtbar(self):
        """Hilfezeile unter der Bühne nur, wenn Platz ist: nicht bei offener Schublade, nicht im Begehen (Hinweis oben)
        und nicht, wenn die Clip-Leiste wegen schmaler Bühne zweizeilig ist (sonst wird das Fenster höher, UI13)."""
        cl = getattr(self, "clipleiste", None)
        eng = cl is not None and cl.isVisible() and not getattr(cl, "_einzeilig", True)
        self.info.setVisible(not self.schublade.ist_offen() and not getattr(self, "_ego", False) and not eng)

    # ---------- Bewegung ----------
    def _bewegung_knopf(self, an: bool):
        if an:
            self.pruefstand_starten()
        elif self.schublade.ist_offen("pruefstand"):
            self.schublade.schliessen()

    def pruefstand_starten(self) -> bool:
        """Öffnet die Schublade „Prüfstand“ für die gezeigte Version (Vergleich wird dafür beendet).

        Warum hier: Der Prüfstand braucht die 3D-Bühne groß daneben (Zustände, Drehpunkte und Durchdringungen sieht man
        nur dort) und gehört zur gezeigten Version – wie Markieren und Vergleichen in der Werkzeugleiste darüber."""
        if self._vgl_version is not None:
            self._vergleich_beenden()
        if self.stapel_3d.currentWidget() is not self.ansicht:
            self._eingabe_schliessen()
        self.schublade_oeffnen("pruefstand")
        self.spalte.hide()                        # mehr Platz für die Bühne; die Kacheln kommen beim Schließen zurück
        self.b_pruefstand.setChecked(True)
        self._zustaende_sperren(True)             # die Schublade stellt Gelenke selbst – vorher zurück in die Ruhe
        vd = self.kontext.version_dir()
        self.pruefstand.aktivieren(vd / "modell.glb" if vd is not None else None)
        self.clip_ton.zustand_merken("pruefstand", self.pruefstand.zustand)   # AU5: Start im Grundzustand, ohne Ton
        self.pruefstand.wuensche_zeigen(self._marken, vd=self.kontext.version_dir())
        self._ps_stand = None
        self._pruefstand_stand_pruefen()
        self._ps_timer.start()
        return True

    bewegung_starten = pruefstand_starten          # (alter Name)

    # ---------- Ego-Kamera ----------
    def ego_umschalten(self, an: bool):
        """👁 Ego: Ego-Kamera in Augenhöhe 1,7 m an (Start dort, wohin die Ansicht schaut; sonst vor dem Modell) bzw. zurück zur Orbit-Kamera.
        Esc in der Ansicht oder der Ansichtswürfel führen ebenfalls zurück."""
        an = bool(an) and self.ansicht.hat_webgl() is not False
        if an and self._vgl_version is not None:
            self._vergleich_beenden()
        if an:
            self._pruefkoerper_senden()
        self.ansicht.ego(an)
        if an:                                             # jedes Begehen startet mit Kollision (der Viewer ebenso)
            self.s_ego_kollision.blockSignals(True)
            self.s_ego_kollision.setChecked(True)
            self.s_ego_kollision.blockSignals(False)
        self._ego_anzeigen(an)

    def ego_aktiv(self) -> bool:
        return self._ego

    def _pruefkoerper_senden(self):
        """EG2: Prüfkörper aus den Beilagen der gezeigten Version (zustaende.json bzw. grundriss.json, im Zustand des
        Prüfstands) an den Viewer – das Begehen prallt an ihnen ab, Taste K zeigt sie."""
        vd = self.kontext.version_dir()
        ps = getattr(self, "pruefstand", None)
        zustand = ps.zustand if ps is not None and ps.aktiv else None
        daten = kern.wert("pruefkoerper.lesen", vd, zustand, standard=None) if vd is not None else None
        self.ansicht.pruefkoerper(daten)

    def _ego_stand(self, d: dict):
        """Meldung des Viewers: Ego beendet (Esc, Ansichtswürfel) bzw. Taste C (Kollision/Fliegen) oder K (Kollisionskörper)."""
        if not d.get("aktiv"):
            self._ego_anzeigen(False)
            return
        if "kollision" in d and self.s_ego_kollision.isChecked() != bool(d["kollision"]):
            self.s_ego_kollision.blockSignals(True)
            self.s_ego_kollision.setChecked(bool(d["kollision"]))
            self.s_ego_kollision.blockSignals(False)
        if "kollisionZeigen" in d and self.b_kollision.isChecked() != bool(d["kollisionZeigen"]):
            self.b_kollision.setChecked(bool(d["kollisionZeigen"]))      # Menü „Kollision zeigen“ folgt der Taste K

    def _ego_anzeigen(self, an: bool):
        self._ego = bool(an)
        self.ego_hinweis.setVisible(self._ego)
        self._hilfe_sichtbar()                             # die Tasten stehen dann im Hinweis oben
        vd = self.kontext.version_dir()
        dach = bool(self._ego and vd is not None and kern.wert("glb.dach_knoten", vd / "modell.glb", standard=[]))
        self.s_dach.setVisible(dach)
        if not self._ego and self.s_dach.isChecked():
            self.s_dach.setChecked(False)                  # der Viewer blendet das Dach beim Verlassen selbst wieder ein
        if self.b_ego.isChecked() != self._ego:
            self.b_ego.blockSignals(True)
            self.b_ego.setChecked(self._ego)
            self.b_ego.blockSignals(False)
        if getattr(self, "pruefstand", None) is not None:
            self.pruefstand.ego_zeigen(self._ego)
        self._hilfezeile()
        self._ps_stand = None
        self._pruefstand_stand_pruefen()

    def pruefstand_offen(self) -> bool:
        return bool(getattr(self, "pruefstand", None) is not None and self.pruefstand.aktiv)

    def _bewegung_ende(self):
        if getattr(self, "pruefstand", None) is not None and self.pruefstand.aktiv:
            self.pruefstand.deaktivieren()
            self._ps_timer.stop()
            if self._neu_punkt is not None or self._neu_allgemein:
                self._neu_punkt = None
                self._neu_allgemein = False
            self.b_markieren.setChecked(False)
            self._ps_stand = None
            QTimer.singleShot(0, self._marken_senden)
            self._pruefkoerper_senden()                    # zurück im Grundzustand: dessen Prüfkörper
        if getattr(self, "bewegung", None) is not None and self.bewegung.aktiv:
            self.bewegung.deaktivieren()
        if hasattr(self, "b_bewegung"):
            self.b_bewegung.setChecked(False)
        if hasattr(self, "spalte"):
            self.spalte.show()
            QTimer.singleShot(0, self._platz_ordnen)   # LA1: bei schmalem Fenster bleibt die Spalte ggf. weiter zu
        if hasattr(self, "zustand_leiste"):
            self._zustaende_sperren(False)
        if hasattr(self, "clip_ton"):
            self.clip_ton.zustand_ende("pruefstand")       # AU5: Schadenszustand gilt nicht mehr – seine Schleifen enden

    def schublade_umschalten(self, schluessel: str):
        """Klick auf eine Kachel: öffnet ihre Schublade; ist sie schon offen, klappt sie zu."""
        if self.schublade.ist_offen(schluessel):
            self.schublade.schliessen()
        else:
            self.schublade_oeffnen(schluessel)

    def _schublade_breite(self):
        """Breit genug zum Arbeiten, aber die 3D-Ansicht bleibt daneben gut sichtbar (LA1: siehe ``_platz_ordnen``)."""
        self._platz_ordnen()

    def _buehne_min(self) -> int:
        """Mindestbreite der linken Spalte (Werkzeugleiste, Bühne mit Clip-Leiste, Versionen)."""
        return max(320, self._links.minimumSize().width()) if hasattr(self, "_links") else 320

    def _schublade_min(self) -> int:
        """Mindestbreite der offenen Schublade: Kopf (Nummer, Titel, „✕ Schließen“) und Inhalt der gezeigten Seite samt
        Rollbalken (z. B. die Knopfzeile „Erledigt · Ändern · Löschen“ unter jedem Wunsch). Bei 1184 px bekam sie vorher
        fest 360 px, brauchte aber ~380 – Kopf und Knöpfe ragten unter Kacheln und Chat."""
        kopf = self.schublade.minimumSizeHint().width()
        sc = self.schublade.scroll()
        inhalt = 0
        if sc is not None and sc.widget() is not None:
            fl = self.schublade.flaeche.layout().contentsMargins()
            inhalt = (sc.widget().minimumSizeHint().width() + sc.verticalScrollBar().sizeHint().width()
                      + fl.left() + fl.right() + 2 * sc.frameWidth())
        return max(360, kopf, inhalt)

    def platz_plan(self, breite: int | None = None) -> dict:
        """LA1: Wie wird die Breite der Seite aufgeteilt? Rückgabe {schublade, spalte, spalte_breite, chat_einklappen}.

        Reihenfolge, wenn es eng wird: erst die Kachelspalte etwas schmaler (296 → 272), dann – nur bei offener Schublade –
        die Kachelspalte ausblenden (wie beim Prüfstand; „✕ Schließen“ bringt sie zurück), zuletzt die Chat-Leiste
        vorübergehend einklappen. So überlappt nie etwas; bei 1184 px mit offener Chat-Leiste bekam die Schublade vorher
        360 statt ~380 px und schob sich unter Kacheln und Chat."""
        if breite is None:
            vsb = self.rollbereich.verticalScrollBar()
            b = self.width() - (vsb.sizeHint().width() if vsb.isVisible() else 0)
        else:
            b = int(breite)
        bm, sm = self._buehne_min(), self._schublade_min()
        pruefstand = self.pruefstand_offen()

        def spalte_fuer(rest: int) -> int:
            return max(SPALTE_MIN, min(SPALTE_BREITE, rest))
        if not self.schublade.ist_offen():
            return {"schublade": 0, "spalte": not pruefstand, "spalte_breite": spalte_fuer(b - bm - ABSTAND),
                    "chat_einklappen": False}
        wunsch = min(SCHUBLADE_MAX, int(b * 0.36))
        if not pruefstand:
            frei = b - bm - SPALTE_MIN - 2 * ABSTAND
            if frei >= sm:
                sw = max(sm, min(wunsch, frei))
                return {"schublade": sw, "spalte": True, "spalte_breite": spalte_fuer(b - bm - sw - 2 * ABSTAND),
                        "chat_einklappen": False}
        frei = b - bm - ABSTAND
        if frei >= sm:
            return {"schublade": max(sm, min(max(wunsch, 360), frei)), "spalte": False, "spalte_breite": SPALTE_BREITE,
                    "chat_einklappen": False}
        return {"schublade": sm, "spalte": False, "spalte_breite": SPALTE_BREITE, "chat_einklappen": True}

    def _chat_leiste(self):
        cl = getattr(self.fenster, "chat_leiste", None)
        return cl if cl is not None and hasattr(cl, "ist_offen") and hasattr(cl, "oeffnen") else None

    def _platz_ordnen(self):
        """Schubladenbreite, Kachelspalte und (zur Not) Chat-Leiste so setzen, dass nichts überlappt."""
        if not hasattr(self, "spalte"):
            return
        self._werkzeug_kurz_pruefen()
        self._hoehe_pruefen()
        plan = self.platz_plan()
        if plan["schublade"] and self.schublade.width() != plan["schublade"]:
            self.schublade.setFixedWidth(plan["schublade"])
        if self.spalte.width() != plan["spalte_breite"]:
            self.spalte.setFixedWidth(plan["spalte_breite"])
        self.spalte.setVisible(plan["spalte"])
        cl = self._chat_leiste()
        if cl is None:
            return
        if plan["chat_einklappen"] and cl.isVisible() and cl.ist_offen() and self.isVisible():
            if getattr(self, "_chat_eingeklappt", False):
                # Die Chat-Leiste wurde trotz offener Schublade wieder aufgeklappt: Chat hat Vorrang, die Schublade geht zu
                self._chat_eingeklappt = False
                QTimer.singleShot(0, self.schublade.schliessen)
            else:
                self._chat_eingeklappt = True
                cl.oeffnen(False, merken=False)
        elif getattr(self, "_chat_eingeklappt", False) and not self.schublade.ist_offen():
            self._chat_wieder_auf()

    def _chat_wieder_auf(self):
        """Die vorübergehend eingeklappte Chat-Leiste wieder aufklappen (Schublade zu, Seite verlassen)."""
        self._chat_eingeklappt = False
        cl = self._chat_leiste()
        if cl is not None and not cl.ist_offen():
            cl.oeffnen(True, merken=False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._platz_ordnen()

    def hideEvent(self, e):
        super().hideEvent(e)
        if hasattr(self, "clip_ton"):
            self.clip_ton.alles_stopp()                    # AU4: Seite verlassen – Clip-Töne aus
        if getattr(self, "_chat_eingeklappt", False):
            self._chat_wieder_auf()

    def _kacheln_markieren(self):
        for k_, kach in self.kacheln.items():
            kach.setze_gewaehlt(self.schublade.ist_offen(k_))
        if getattr(self, "pruef_kachel", None) is not None:
            self.pruef_kachel.setze_gewaehlt(self.schublade.ist_offen("pruefen"))

    def _kacheln_aktualisieren(self):
        """Kurzinfos auf den Kacheln (was steckt drin, ohne sie zu öffnen)."""
        tri = getattr(self, "_tri", None)
        h = self._pruef_hinweise
        z1 = f"{_tausend(tri)} Dreiecke" if tri is not None else "Noch nicht gebaut"
        if self.pruef_falter.property("hat"):
            z2 = f"Prüfung: {h} Hinweis{'e' if h != 1 else ''}" if h else "Prüfung: alles in Ordnung"
        else:
            z2 = getattr(self, "_masse_kurz", "")
        self.kacheln["modell"].setze_info(z1 + ("\n" + z2 if z2 else ""), "warn" if h else None)
        offen = sum(1 for m_ in self._marken if not m_.get("erledigt"))
        anm = bool(self.anmerkung.toPlainText().strip())
        if offen:
            t = (f"{offen} offener Wunsch" if offen == 1 else f"{offen} offene Wünsche") + ("\n+ Anmerkung notiert" if anm else "")
        elif anm:
            t = "Anmerkung notiert"
        else:
            t = "Noch keine Wünsche\nStelle am Modell markieren"
        self.kacheln["wuensche"].setze_info(t, "warn" if offen or anm else None)
        z = entscheidung.pruef_zahlen(getattr(self, "_pruef", []))   # Wünsche zu Vorversionen: eigene Kachel (PL1)
        self.pruef_kachel.setze(getattr(self, "_pruef", []), z)
        n_pr = z["offen"] + z["umgesetzt"]
        self.b_zu_pruefen.setText(f"✔ {n_pr} zu prüfen aus früheren Versionen – ansehen ›" if n_pr else "✔ Frühere Wünsche: alles geprüft ›")
        self.b_zu_pruefen.setVisible(any(not e.get("neu") for e in getattr(self, "_pruef", [])))
        n_mat = len((self.material._uebersicht or {}).get("plaetze", []) or [])
        mat = f"{n_mat} Material{'ien' if n_mat != 1 else ''}" if n_mat else "Keine Materialien festgelegt"
        self.kacheln["anpassen"].setze_info(mat + "\nLeichter · Hinstellen · Größe")

    def zustand_fuer_foto(self, zustand: str):
        """Nur für Bildschirmfotos (planung/technik/ui3_bilder): stellt einen typischen Zustand her."""
        self.schublade.schliessen()
        if self._vgl_version is not None and zustand not in ("vergleich", "vergleich_wischen"):
            self._vergleich_beenden()
        if self.b_alle.isChecked() != (zustand == "baum"):
            self._baum_umschalten(zustand == "baum")
        if zustand in ("bewegung", "pruefstand"):
            self.pruefstand_starten()
        elif zustand in self.kacheln:
            self.schublade_oeffnen(zustand)
        elif zustand.startswith("vergleich"):
            self.vergleich_starten()
            if zustand == "vergleich_wischen":
                self._vgl_art("wischen")
                self.vgl_regler.setValue(42)
            else:
                self._vgl_art("nebeneinander")

    # ---------- Laden ----------
    HILFE_RECHTS = {"drehen": "Links oder rechts ziehen = drehen · Mitte ziehen = verschieben · Mausrad = zoomen · W A S D = schieben · "
                              "Würfel oben rechts = Ansicht wählen",
                    "verschieben": "Links ziehen = drehen · Rechts oder Mitte ziehen = verschieben · Mausrad = zoomen · W A S D = schieben · "
                                   "Würfel oben rechts = Ansicht wählen"}

    def _webgl(self, ok, text=""):
        self._webgl_ok = ok
        self._hilfezeile()
        if not ok:
            self.info.setText("3D nicht verfügbar – Vorschaubild statt Modell. " + text)

    HILFE_EGO = ("👁 Ego-Kamera: WASD oder Pfeiltasten = laufen · Umschalt = schneller · Maus ziehen = umsehen · "
                 "Leertaste = springen (in der Luft nochmal + halten = Jetpack) · C = Fliegen (E/Q hoch/runter) · W/E an Leitern = klettern · F = Tür auf/zu · "
                 "K = Kollisionskörper zeigen · Esc = zurück zur normalen Ansicht")

    def _hilfezeile(self):
        if getattr(self, "_ego", False) and getattr(self, "_webgl_ok", True):
            self.info.setText(self.HILFE_EGO)
        elif getattr(self, "_webgl_ok", True):
            self.info.setText(self.HILFE_RECHTS["verschieben" if self.b_rechts.isChecked() else "drehen"])

    def _rechte_taste(self, verschieben: bool):
        self.b_rechts.setText("🖱 Rechte Taste: verschieben" if verschieben else "🖱 Rechte Taste: drehen")
        self.ansicht.rechte_taste("verschieben" if verschieben else "drehen")
        self._hilfezeile()

    def _ansicht_gewaehlt(self, name: str):
        self.kontext.meldung.emit({"einpassen": "Modell eingepasst.", "iso": "Ansicht: schräg (Iso)."}.get(name, f"Ansicht: {name}."))

    def _daten(self):
        self._versionsliste()
        self._entscheidung_zeigen()

    BILDENDUNGEN = (".png", ".jpg", ".jpeg", ".webp")

    def _quellbilder(self, md) -> list[Path]:
        q = md / "quellen" if md is not None else None
        if q is None or not q.is_dir():
            return []
        return [p for p in sorted(q.glob("*")) if p.suffix.lower() in self.BILDENDUNGEN]

    def _versionsliste(self):
        """Versionsleiste unten: „Eingabe“ (ein Eintrag je Bild, klickbar nur wenn es eins gibt) und die Versionen."""
        k = self.kontext
        self.versionen.blockSignals(True)
        self.versionen.clear()
        md = k.modell_dir()
        if md is not None:
            q = self._quellbilder(md)
            if q:
                for i, pfad in enumerate(q):
                    name = "Eingabe" if len(q) == 1 else f"Eingabe {i + 1}"
                    it = QListWidgetItem(QIcon(QPixmap(str(pfad)).scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation)), name)
                    it.setData(Qt.UserRole, str(pfad))
                    it.setToolTip(f"{pfad.name}: Klick zeigt das Bild groß – das Bild, aus dem geknetet wurde.")
                    self.versionen.addItem(it)
                    if self._eingabe_pfad == pfad:
                        self.versionen.setCurrentItem(it)
            else:
                it = QListWidgetItem(_platzhalter_icon("🖼", "kein Bild"), "Eingabe")   # nichts zu zeigen: gedämpft, nicht klickbar, Karte erklärt warum
                it.setData(Qt.UserRole, None)
                it.setFlags(Qt.NoItemFlags)
                it.setToolTip("Kein Eingabebild vorhanden – dieses Modell wurde nicht aus einem Bild geknetet.")
                self.versionen.addItem(it)
            for n in kern.wert("projekte.versionen_liste", md, standard=[]):
                vd = md / "versionen" / f"v{n}"
                vorschau = sorted((vd / "vorschau").glob("*.png")) if (vd / "vorschau").is_dir() else []
                man = kern.wert("versionen.manifest_lesen", vd, standard={})
                seite = ""
                if self._vgl_version is not None:
                    seite = " ◧" if n == k.version else (" ◨" if n == self._vgl_version else "")
                it = QListWidgetItem(f"v{n}" + (" ✓" if man.get("status") == "abgenommen" else "") + seite)
                if vorschau:
                    it.setIcon(QIcon(QPixmap(str(vorschau[0])).scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
                else:
                    it.setIcon(_platzhalter_icon("🧊", "ohne Vorschau"))
                it.setData(Qt.UserRole, n)
                it.setToolTip(f"Version {n}: Klick setzt sie im Vergleich rechts ein." if self._vgl_version is not None else
                              f"Version {n}: Klick zeigt sie in 3D. Rechtsklick: „Mit v{n} vergleichen“.")
                self.versionen.addItem(it)
                if k.version == n and self._eingabe_pfad is None:
                    self.versionen.setCurrentItem(it)
        self.versionen.blockSignals(False)

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Show, QEvent.Hide) and (obj is getattr(self, "neu_box", None) or obj is getattr(
                getattr(self, "pruefstand", None), "neu_box", None)):
            if getattr(self, "_daneben", None) is not None:
                self._daneben.an(bool(self._offene_wunsch_eingaben()))      # KW1: Klick-daneben-Wächter nur bei offener Eingabe
            return False
        if ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape and ev.modifiers() == Qt.NoModifier and (
                obj is getattr(self, "neu_text", None) or obj is getattr(getattr(self, "pruefstand", None), "neu_text", None)):
            self.wunsch_abbrechen()                                      # KW1: Esc schließt die Wunsch-Eingabe
            return True
        if obj is getattr(self, "_innen", None):
            if ev.type() in (QEvent.LayoutRequest, QEvent.Resize):     # AU4: auch Größe (Bühnenhöhe neu prüfen)
                self._platz_timer.start()
            return False
        if obj in (getattr(self, "warteleiste", None), getattr(self, "rundenleiste", None)):
            if ev.type() in (QEvent.ShowToParent, QEvent.HideToParent):     # AU4: eine oder beide Leisten – Zeile neu ordnen
                self._leisten_reihe_ordnen()
            return False
        """Handcursor nur über Einträgen, die auch etwas tun. Strg+Enter im Feld „Allgemeiner Wunsch“ fügt ihn hinzu."""
        if obj is getattr(self, "anmerkung", None) and ev.type() == QEvent.KeyPress \
                and ev.key() in (Qt.Key_Return, Qt.Key_Enter) and ev.modifiers() & Qt.ControlModifier:
            if self.b_allg_hinzu.isEnabled():
                self.b_allg_hinzu.click()
            return True
        if obj is self.versionen.viewport() and ev.type() == QEvent.MouseMove:
            it = self.versionen.itemAt(ev.position().toPoint())
            klickbar = it is not None and bool(it.flags() & Qt.ItemIsSelectable)
            self.versionen.viewport().setCursor(Qt.PointingHandCursor if klickbar else Qt.ArrowCursor)
        return super().eventFilter(obj, ev)

    def versionsleiste_klickbar(self) -> list[tuple[str, bool]]:
        """(Name, klickbar?) je Eintrag – für Tests: klickbar genau dann, wenn eine Aktion dahintersteckt."""
        out = []
        for i in range(self.versionen.count()):
            it = self.versionen.item(i)
            out.append((it.text(), bool(it.flags() & Qt.ItemIsSelectable) and it.data(Qt.UserRole) is not None))
        return out

    def _vergleich_zeigen(self):
        """Eine Zeile über der Versionsleiste: was an der gezeigten Version anders ist als an der vorigen."""
        k = self.kontext
        if self._vgl_version is not None:
            return
        md, vd = k.modell_dir(), k.version_dir()
        if self._eingabe_pfad is not None:
            self.vergleich.setText(f"Eingabebild {self._eingabe_pfad.name} – daraus hat die KI das Modell geknetet. Klick auf eine Version bringt dich zurück zum Modell.")
            return
        if md is None or vd is None or not vd.is_dir() or k.version is None:
            self.vergleich.setText("")
            return
        vs = kern.wert("projekte.versionen_liste", md, standard=[])
        vorige = max([n for n in vs if n < k.version], default=None)
        man = kern.wert("versionen.manifest_lesen", vd, standard={})
        alt = kern.wert("versionen.manifest_lesen", md / "versionen" / f"v{vorige}", standard={}) if vorige is not None else None
        self.vergleich.setText(vergleichstext(man, alt, k.version, vorige))
        self.vergleich_lang.setText(self.vergleich.text())

    def _version_gewaehlt(self, item, _=None):
        if item is None:
            return
        daten = item.data(Qt.UserRole)
        if daten is None:
            return
        if isinstance(daten, str):                         # Eingabebild groß zeigen
            if self._vgl_version is not None:
                self._vergleich_beenden()
            self._eingabe_zeigen(Path(daten))
            return
        if self._vgl_version is not None:                  # im Vergleich: Klick setzt die rechte Seite
            if daten != self.kontext.version:
                self._vgl_setze(daten)
            else:
                self._versionsliste()
            return
        if self._eingabe_pfad is not None:
            self._eingabe_pfad = None
            self.stapel_3d.setCurrentWidget(self.ansicht)
        self.kontext.version = daten
        self.neu()

    def _versionen_menue(self, pos):
        m = self.versionen_menue_fuer(self.versionen.itemAt(pos))
        if m is not None:
            m.exec(self.versionen.viewport().mapToGlobal(pos))

    def versionen_menue_fuer(self, it) -> QMenu | None:
        """Rechtsklick-Menü einer Version: „Mit vN vergleichen“, „vN allein zeigen“, im Vergleich „Vergleich beenden“."""
        n = it.data(Qt.UserRole) if it is not None else None
        m = QMenu(self)
        k = self.kontext
        if isinstance(n, int) and n != k.version:
            m.addAction(f"⇄  Mit v{n} vergleichen").triggered.connect(lambda: self.vergleich_starten(n))
            m.addAction(f"🧊  v{n} allein zeigen").triggered.connect(lambda: self._version_allein(n))
        if self._vgl_version is not None:
            m.addAction("✕  Vergleich beenden").triggered.connect(lambda: self._vergleich_beenden())
        return m if m.actions() else None

    def _version_allein(self, n: int):
        self._vergleich_beenden(neu_laden=False)
        self.kontext.version = n
        self.neu()

    # ---------- Versionen vergleichen ----------
    def _alle_versionen(self) -> list[int]:
        md = self.kontext.modell_dir()
        return kern.wert("projekte.versionen_liste", md, standard=[]) if md is not None else []

    def vergleich_starten(self, mit: int | None = None) -> bool:
        """Vergleichsmodus an: links die gezeigte Version, rechts ``mit`` (ohne Angabe: die vorige, sonst die nächste)."""
        k = self.kontext
        vs = self._alle_versionen()
        if k.version is None or len(vs) < 2:
            self.b_vergleich.setChecked(False)
            k.meldung.emit("Zum Vergleichen braucht dieses Modell mindestens zwei Versionen.")
            return False
        if self.schublade.ist_offen("pruefstand"):        # Vergleich und Prüfstand schließen sich aus
            self.schublade.schliessen()
        if mit not in vs or mit == k.version:
            mit = self._partner(vs)
        if self._eingabe_pfad is not None:
            self._eingabe_pfad = None
            self.stapel_3d.setCurrentWidget(self.ansicht)
        self._vgl_version = mit
        self._vgl_fuer = (k.projekt, k.bereich, k.modell)
        self.b_vergleich.setChecked(True)
        self.clipleiste.vergleich(True)
        self.vgl_leiste.show()
        self.schublade.schliessen()                       # Platz für zwei Ansichten
        self._vergleich_aktualisieren()
        self._vgl_art("wischen" if self.vgl_art_knoepfe["wischen"].isChecked() else "nebeneinander")
        return True

    def _partner(self, vs: list[int]) -> int:
        v = self.kontext.version
        vorige = max([n for n in vs if n < v], default=None)
        return vorige if vorige is not None else min(n for n in vs if n != v)

    def _vergleich_aktualisieren(self):
        """Lädt die rechte Version (Kamera bleibt stehen), füllt Auswahlfelder, Versionsleiste und Kennzahlen."""
        k = self.kontext
        md, vs = k.modell_dir(), self._alle_versionen()
        if md is None or k.version is None or len(vs) < 2:
            self._vergleich_beenden()
            return
        if self._vgl_version not in vs or self._vgl_version == k.version:
            self._vgl_version = self._partner(vs)
        vd_a, vd_b = k.version_dir(), md / "versionen" / f"v{self._vgl_version}"
        self.ansicht.vergleich_laden(vd_b / "modell.glb", f"v{k.version}", f"v{self._vgl_version}")
        for combo, wert in ((self.vgl_links, k.version), (self.vgl_rechts, self._vgl_version)):
            combo.blockSignals(True)
            combo.clear()
            for n in vs:
                combo.addItem(f"v{n}" + ("  (links)" if combo is self.vgl_rechts and n == k.version else ""), n)
            combo.setCurrentIndex(vs.index(wert))
            combo.blockSignals(False)
        self._versionsliste()
        a, b = kennzahlen(vd_a), kennzahlen(vd_b)
        self._kennzahlen_zeigen(a, b, k.version, self._vgl_version)
        liste = unterschiede(b["manifest"], a["manifest"])
        self.vergleich.setText(f"v{self._vgl_version} gegenüber v{k.version}: " + (" · ".join(liste) if liste else
                               "keine messbaren Unterschiede (Maße, Dreiecke, Einstellungen gleich)."))
        self.kennzahlen.setToolTip(self.vergleich.text())
        self._leiste_kompakt(True)

    def _kennzahlen_zeigen(self, a: dict, b: dict, na: int, nb: int):
        g = self.kz_gitter
        leeren(g)
        gross = f"font-size: {GROESSE['basis']}px;"
        for sp, text in ((1, f"◧ v{na}  (links)"), (2, f"◨ v{nb}  (rechts)")):
            t = label(text, "fett")
            t.setStyleSheet(gross + f"color: {FARBEN['cyan'] if sp == 1 else FARBEN['magenta']};")
            g.addWidget(t, 0, sp)
        for z, (name, wa, wb, anders) in enumerate(kennzahlen_zeilen(a, b), start=1):
            n = label(name, "dim")
            n.setStyleSheet(gross)
            g.addWidget(n, z, 0)
            for sp, w in ((1, wa), (2, wb)):
                l_ = label(w, None)
                l_.setStyleSheet(gross + (f"color: {FARBEN['accent2']}; font-weight: 700;" if anders else ""))
                if name == "Materialien":
                    l_.setToolTip(", ".join((a if sp == 1 else b).get("materialien") or []) or "keine")
                g.addWidget(l_, z, sp)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(2, 1)
        self.kennzahlen.show()

    def _vgl_art(self, art: str):
        self.vgl_art_knoepfe[art].setChecked(True)
        self.vgl_regler.setVisible(art == "wischen")
        self.ansicht.vergleich_art(art)
        if art == "wischen":
            self.ansicht.vergleich_teilung(self.vgl_regler.value() / 100)

    def _vgl_setze(self, n):
        if n is None or n == self.kontext.version or self._vgl_version is None:
            return
        self._vgl_version = n
        self._vergleich_aktualisieren()

    def _vgl_links_gewaehlt(self, n):
        k = self.kontext
        if n is None or n == k.version:
            return
        if n == self._vgl_version:                       # Seiten tauschen
            self._vgl_version = k.version
        k.version = n
        self.neu()

    def _vergleich_knopf(self, an: bool):
        if an:
            self.vergleich_starten()
        else:
            self._vergleich_beenden()

    def _vergleich_beenden(self, neu_laden=True):
        war = self._vgl_version is not None
        self._vgl_version = None
        self._vgl_fuer = None
        self.b_vergleich.setChecked(False)
        self.clipleiste.vergleich(False)
        self.vgl_leiste.hide()
        self.kennzahlen.hide()
        self._leiste_kompakt(False)
        if war:
            self.ansicht.vergleich_beenden()
        if neu_laden:
            self._versionsliste()
            self._vergleich_zeigen()

    def _leiste_kompakt(self, an: bool):
        """Im Vergleich braucht die Bühne die Höhe: Versionsleiste kleiner, die Textzeile steckt dann in den Kennzahlen."""
        self.vergleich.setVisible(not an and self._vergleich_zeile_erlaubt())
        self._versionen_klein(an or getattr(self, "_hoehe_knapp", False))
        self.versionen.setMinimumWidth(200 if an else 0)

    def _versionen_klein(self, an: bool):
        """Versionsleiste mit kleinen Kacheln (Vergleich; AU4 auch bei knapper Höhe)."""
        self.versionen.setIconSize(QSize(48, 48) if an else QSize(72, 72))
        self.versionen.setGridSize(QSize(92, 84) if an else QSize(100, 108))
        self.versionen.setMinimumHeight(VERSIONEN_KLEIN if an else VERSIONEN_HOEHE)
        self.versionen.setMaximumHeight(VERSIONEN_KLEIN if an and getattr(self, "_hoehe_knapp", False) else VERSIONEN_HOEHE + 12)

    def vergleich_aktiv(self) -> tuple[int, int] | None:
        """(links, rechts) im Vergleichsmodus, sonst None."""
        return (self.kontext.version, self._vgl_version) if self._vgl_version is not None else None

    # ---------- Projektbaum (hier standardmäßig zu: „Wartet auf dich“ ist der Hauptweg) ----------
    def _baum_umschalten(self, an: bool):
        f = self.fenster
        if hasattr(f, "b_baum") and hasattr(f, "_baum_knopf"):
            f.b_baum.setChecked(an)
            f._baum_knopf(an)

    def _eingabe_zeigen(self, pfad: Path):
        self._eingabe_pfad = pfad
        v = self.kontext.version
        self.eingabe_ansicht.zeige(pfad, f"✕  Zurück zum Modell" + (f" (v{v})" if v is not None else ""))
        self.stapel_3d.setCurrentWidget(self.eingabe_ansicht)
        self._vergleich_zeigen()

    def _eingabe_schliessen(self):
        self._eingabe_pfad = None
        self.stapel_3d.setCurrentWidget(self.ansicht)
        self._versionsliste()
        self._vergleich_zeigen()

    def _auftrag(self):
        """Neuester Auftrag zu diesem Modell (für Prüfliste und Statuswechsel)."""
        return entscheidung.auftrag_zum_modell(self.kontext)

    def _modellstatus(self) -> str:
        k = self.kontext
        return kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}).get("status", "")

    def neu(self):
        k = self.kontext
        md = k.modell_dir()
        self._neu_punkt = None
        self.neu_box.hide()
        self.neu_vorbild.leeren()                          # BW1: angefangene Vorbilder gehören zur alten Eingabe
        self.meldung.hide()
        if self._eingabe_pfad is not None and (md is None or not self._eingabe_pfad.is_file()):
            self._eingabe_pfad = None
            self.stapel_3d.setCurrentWidget(self.ansicht)
        self._kopf_zeigen()
        if self._vgl_fuer is not None and self._vgl_fuer != (k.projekt, k.bereich, k.modell):
            self._vergleich_beenden(neu_laden=False)            # anderes Modell: Vergleich passt nicht mehr
        if md is None:
            self.titel.setText("Kein Modell gewählt")
            self._fuelle_kv([("Wähle oben unter „Wartet auf dich“ oder über „☰ Alle Modelle“ ein Modell.", "")])
            self._fuelle_pruefung([])
            self._was_neu_laden(None)
            self._material_zeigen(None, leer=True)
            self.ansicht.leeren()
            self._zustaende_laden(None)
            self._versionsliste()
            self._zeige_wuensche([])
            self._anm_laden(None)
            self._entscheidung_zeigen()
            self._tri, self._masse_kurz = None, ""
            self._kacheln_aktualisieren()
            return
        if k.version is None:
            vs = kern.wert("projekte.versionen_liste", md, standard=[])
            if vs:
                k.version = vs[-1]
        self._versionsliste()
        vd = k.version_dir()
        mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={})
        if k.version is None or vd is None or not vd.is_dir():
            self.titel.setText(mj.get("name", k.modell) + " · noch nicht gebaut")
            self._fuelle_kv([("Status", "Noch kein 3D-Modell – das ist normal bei neuen Modellen."),
                             ("Weiter", "In der Werkstatt ein Bild wählen und kneten – oder den Auftrag freigeben.")])
            self.vergleich.setText("Noch kein 3D-Modell – das ist bei neuen Modellen normal. Nächster Schritt: links „Werkstatt“, "
                                   "dort ein Bild wählen und kneten oder den Auftrag freigeben.")   # alter Vergleichstext darf nicht stehen bleiben
            self._fuelle_pruefung([])
            self._was_neu_laden(None)
            self._material_zeigen(None, leer=True)
            self.ansicht.leeren()
            self._zustaende_laden(None)
            self._zeige_wuensche([])
            self._anm_laden(None)
            self._entscheidung_zeigen()
            self._tri, self._masse_kurz = None, ""
            self._kacheln_aktualisieren()
            return
        self.titel.setText(f"{mj.get('name', k.modell)} · v{k.version}")
        vorschau = sorted((vd / "vorschau").glob("*.png")) if (vd / "vorschau").is_dir() else []
        gleich = self._geladen_fuer == (k.bereich, k.modell)
        self._geladen_fuer = (k.bereich, k.modell)
        self.ansicht.laden(vd / "modell.glb", vorschau[0] if vorschau else None, kamera_behalten=gleich)
        self._pruefkoerper_senden()                        # EG2: Kollisionsboxen der Beilagen fürs Begehen
        self._zustaende_laden(vd / "modell.glb", gleiches_modell=gleich)
        if self.bewegung.aktiv:                  # Prüfstand offen: Gelenke und Zustände der neuen Version lesen
            self.bewegung.laden(vd / "modell.glb", anwenden=False)
        if self.pruefstand.aktiv:
            self.pruefstand.laden(vd / "modell.glb", anwenden=False)
            self.pruefstand.neu_box.hide()
        man = kern.wert("versionen.manifest_lesen", vd, standard={})
        gi = kern.wert("glb.info", vd / "modell.glb", standard=None) if (vd / "modell.glb").is_file() else None
        zeilen = []
        quelle = {"ki": "KI (TRELLIS.2)", "skript": "Skript (Blender)", "hand": "von Hand", "fremd": "Fremd/Bestand"}.get(man.get("quelle", ""), man.get("quelle", "–"))
        zeilen.append(("Gemacht von", quelle))
        tri = (gi or {}).get("dreiecke", man.get("dreiecke"))
        ziel = k.budgets().get(k.bereich)
        self._tri = tri
        if tri is not None:
            zeilen.append(("Dreiecke", _tausend(tri) + (f" (Ziel {_tausend(ziel)})" if ziel else ""),
                           "warn" if ziel and tri > ziel else None))
            if ziel:
                self.reduz_regler.setValue(max(REDUZIER_MIN, min(REDUZIER_MAX, int(ziel))))
        masse = (gi or {}).get("masse") or man.get("masse_m")
        if masse:
            zeilen.append(("Größe", " × ".join(_meter(x) for x in masse) + " m"))
            self._masse_text = f"{_meter(masse[1])} m hoch, {_meter(max(masse[0], masse[2]))} m lang"
            self._masse_kurz = " × ".join(_meter(x) for x in masse) + " m"
        else:
            self._masse_text = self._masse_kurz = ""
        kz = kennzahlen(vd)
        teile, koll = kz["teile"], kz["kollision"]
        if teile:
            zeilen.append(("Teile", str(teile) + (f" (+ {koll} Kollisionskörper)" if koll else "")))
        self._fuelle_kv(zeilen)
        a = self._auftrag()
        self._fuelle_pruefung(kern.wert("versionen.pruefliste", k.projekt, a["id"] if a else None, vd, standard=[]))
        self._was_neu_laden(vd)
        self._material_zeigen(a)
        self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", vd, standard=[]))
        self._anm_laden(vd)
        self._entscheidung_zeigen()
        self._vergleich_zeigen()
        self._kacheln_aktualisieren()
        if self._vgl_version is not None:
            self._vergleich_aktualisieren()

    def meldungs_zeile(self):
        """Kurzmeldungen erscheinen in der Kopfzeile mit dem Modellnamen (frei neben „pipe_stack · v1 …“)."""
        return self._modellkopf, self._modellkopf.rect()

    def _kopf_zeigen(self):
        """Kopfzeile: Projekt › Bereich › (Modell steht groß darunter); der Auftragstitel, wenn es einen gibt und er anders lautet."""
        k = self.kontext
        teile = []
        if k.projekt:
            pr = kern.wert("projekte.lade", k.projekt, standard={}).get("projekt", {})
            teile.append(pr.get("name", k.projekt))
        if k.bereich:
            b = next((b for b in k.baum().get("bereiche", []) if b["id"] == k.bereich), None) if k.projekt else None
            teile.append(b["name"] if b else k.bereich)
        self.pfad.setText("Ergebnis ansehen" + ("  ·  " + "  ›  ".join(teile) + "  ›" if teile else ""))
        a = self._auftrag() if k.modell else None
        mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}) if k.modell else {}
        at = (a or {}).get("titel", "").strip()
        zeigen = bool(at) and at.lower() != str(mj.get("name", k.modell)).lower()
        self.auftrag_titel.setText(f"„{at}“" if zeigen else "")
        self.auftrag_titel.setToolTip(f"Auftrag: {at}" if zeigen else "")
        self.auftrag_titel.setVisible(zeigen)
        self._ki_auftrag = (a or {}).get("id")
        self._ki_kopf_neu()

    def _ki_stand_neu(self, _daten=None):
        if self.isVisible():
            self._ki_kopf_neu()

    def _ki_kopf_neu(self):
        """PG1: Baut gerade eine KI-Sitzung an diesem Modell? Dann im Kopf wer, Schritt „3/6“, Balken und seit wann."""
        from app.ui import ki_fortschritt
        k = self.kontext
        st = ki_fortschritt.stand()
        aid = getattr(self, "_ki_auftrag", None)
        e = (st.zum_auftrag(k.projekt, aid) if aid else None) or st.zum_modell(k.projekt, k.bereich, k.modell)
        self.ki_fortschritt.setze(e if k.modell else None)

    def _material_zeigen(self, auftrag, leer=False):
        k = self.kontext
        args = (None,) * 5 if leer else (k.projekt, k.bereich, k.modell, k.version, auftrag)
        self.material.zeige(*args)

    def _fuelle_kv(self, zeilen):
        leeren(self.kv)
        for z in zeilen:
            rolle = z[2] if len(z) > 2 else None
            if not z[1]:
                self.kv.addWidget(label(z[0], "text", wort=True))
                continue
            v = label(str(z[1]), rolle or "text", wort=True)
            if rolle:
                v.setStyleSheet(f"font-size: {GROESSE['text']}px;")
            v.setAlignment(Qt.AlignRight)
            n = label(z[0], "dim")
            n.setStyleSheet(f"font-size: {GROESSE['text']}px;")
            self.kv.addWidget(zeile(n, "|", v))

    def _fuelle_pruefung(self, liste):
        leeren(self.pruef)
        self.pruef_falter.setVisible(bool(liste))
        self.pruef_falter.setProperty("hat", bool(liste))
        hinweise = sum(1 for p in liste if p.get("ok") is not True)
        self._pruef_hinweise = hinweise
        self.pruef_titel_label.setText("Prüfung: " + (f"{hinweise} Hinweis{'e' if hinweise != 1 else ''}" if hinweise else "alles in Ordnung"))
        for p in liste:
            self.pruef.addWidget(ampel_zeile(p.get("ok"), p.get("punkt", ""), p.get("text", "")))

    # ---------- Entscheidung ----------
    def _entscheidung_zeigen(self):
        """Zeigt je nach Stand: die drei Entscheidungsknöpfe, die Speicher-Knöpfe (abgenommen) oder „wieder aufnehmen“."""
        k = self.kontext
        self._warteleiste()
        vd = k.version_dir()
        da = vd is not None and vd.is_dir()
        man = kern.wert("versionen.manifest_lesen", vd, standard={}) if da else {}
        ms = self._modellstatus() if da else ""
        st = man.get("status", "")
        verworfen = da and ms == "verworfen"
        fertig = da and st == "abgenommen" and not verworfen
        self.box_offen.setVisible(da and not fertig and not verworfen)
        self.box_fertig.setVisible(fertig)
        self.box_verworfen.setVisible(verworfen)
        for b in (self.b_ok, self.b_vorab, self.b_nachbessern, self.b_weg):
            b.setEnabled(da)
        vorab = entscheidung.vorab_info(k) if da else None             # VL1: Spiel hat eine Vorabfassung
        update = da and entscheidung.ist_vorab_update(k, vorab)
        self.b_ok.titel.setText(entscheidung.FERTIG_KNOPF if update else "✓  Passt so – abnehmen")
        self.b_vorab.titel.setText(entscheidung.VORAB_AKTUALISIEREN if update else entscheidung.VORAB_KNOPF)
        self._vorab_karte(update)
        ist_vorab = fertig and bool(man.get("vorab")) and bool(vorab) and int(vorab["version"]) == int(k.version)
        self.b_vorab_wuensche.setVisible(ist_vorab)
        self.b_endgueltig.setVisible(ist_vorab)
        if not da:
            self.status_hinweis.hide()
            return
        self.status_hinweis.show()
        if verworfen:
            self._banner("✗ Verworfen", "bad")
        elif fertig:
            self._banner("🔄 Vorab geliefert – in Arbeit" if ist_vorab else "✓ Abgenommen – fertig", "ok")
            ziel = entscheidung.lieferung_dir(k)
            bereit = ziel is not None and ziel.is_dir()
            ki = entscheidung.ki_absender(entscheidung.auftrag_zum_modell(k)) if bereit else ""
            if bereit and ist_vorab:
                self.liefer_karte.setText(f"📦 Vorab geliefert als {ziel.name} – vorläufige Fassung fürs Spiel. "
                                          + entscheidung.vorab_zeile(k.projekt, k.bereich, k.modell, vorab) + ".")
            elif bereit:
                self.liefer_karte.setText(f"✓ Bereitgestellt als {ziel.name} – liegt in den Lieferungen des Projekts."
                                          + (f" Die anfragende KI ({ki}) kann es dort abholen." if ki else ""))
            self.liefer_karte.setVisible(bereit)
            self.b_notiz.setVisible(bereit)
            self.b_paket.setVisible(bereit)
            if ki:
                self.fertig_text.setText("Du musst nichts selbst speichern – die KI holt das Modell aus den Lieferungen. "
                                         "Mit der Übergabe-Notiz weiß sie gleich, was drin ist.")
            else:                                     # SV1: Text aus projekte.spiel_verbindung (Ordner, Session oder keins)
                sv = kern.wert("projekte.spiel_verbindung", k.projekt, standard={})
                self.fertig_text.setText(sv.get("fertig_text") or "Speichere das Modell dorthin, wo du es brauchst:")
            if ist_vorab:                                  # VL1: was jetzt geht
                self.fertig_text.setText("Für die nächste Fassung: Stelle markieren oder eine Anmerkung schreiben, dann "
                                         "„Wünsche an die KI schicken“. Ist sie doch fertig: „Doch fertig – endgültig liefern“.")
            self.b_speichern.setVisible(not ki)
            self.b_speichern_neben.setVisible(bool(ki))
            self.b_ordner.setze_text(erklaerung=(f"Öffnet den Lieferungsordner {ziel.name} im Dateimanager." if bereit
                                                 else "Zeigt die Datei im Dateimanager."))
        elif st == "zurueck":
            self._banner("↩ Zurückgegeben – wartet auf Nachbesserung", "warn")
            self.box_offen.setVisible(True)
        else:
            self._banner("⏳ Wartet auf dein Urteil" + (f" · Spiel hat v{vorab['version']} (vorab)" if update else ""), "warn")

    # ---------- Warteschlange ----------
    def _warteleiste(self):
        """Baut die schmale Leiste oben neu: Position in der Warteschlange, Vorheriges/Nächstes, Namens-Chips, Hinweis nach Entscheidung."""
        k = self.kontext
        lay = self.warteleiste.layout()
        leeren(lay)
        liste = entscheidung.wartende_versionen(k) if k.projekt else []
        key = (k.bereich, k.modell)
        keys = [(v["bereich"], v["modell"]) for v in liste]
        hinweis = self._wl_hinweis if self._wl_hinweis and self._wl_hinweis[1] == (k.bereich, k.modell, k.version) else None
        self.wl_zurueck = self.wl_vor = self.wl_uebersicht = self.wl_hinweis = self.wl_braucht = None
        self.wl_chips = []
        # RS1: „Alles entschieden“ gerade für das gezeigte Modell erreicht → großer Fertig-Knopf (wenn eine Runde offen ist)
        if hasattr(self, "fertig_karte"):
            self.fertig_karte.setze_alles(not liste and bool(hinweis) and hinweis[0].startswith("Alles entschieden"))
        if not liste and hinweis is None:
            self.warteleiste.hide()
            return
        if liste:
            if key in keys:
                text = f"Wartet auf dich: {keys.index(key) + 1} von {len(keys)}"
            else:
                text = f"Wartet auf dich: {len(keys)}" + (" Modell" if len(keys) == 1 else " Modelle")
            t = label(text, "fett")
            lay.addWidget(t)
            mehr = len(keys) > 1 or key not in keys
            self.wl_zurueck = knopf("‹ Vorheriges", "werkzeug", lambda: self._wl_gehe(-1), "Das vorige wartende Modell")
            self.wl_vor = knopf("Nächstes ›", "werkzeug", lambda: self._wl_gehe(1), "Das nächste wartende Modell")
            for b in (self.wl_zurueck, self.wl_vor):
                b.setVisible(mehr)
                lay.addWidget(b)
            for v in liste[:12]:
                c = knopf(v["name"], "werkzeug", checkbar=True, tip=f"{v['name']} v{v['version']} in 3D ansehen")
                c.setChecked((v["bereich"], v["modell"]) == key)
                c.clicked.connect(lambda _=False, v=v: self._wl_waehle(v))
                lay.addWidget(c)
                self.wl_chips.append(c)
            if len(liste) > 12:
                lay.addWidget(label(f"+ {len(liste) - 12} weitere", "klein"))
        if hinweis:
            h = banner(hinweis[0], "ok")
            h.setWordWrap(False)
            h.setObjectName("wl_hinweis")
            lay.addWidget(h)
            self.wl_hinweis = h
        if not liste:
            self.wl_uebersicht = knopf("Zurück zur Übersicht", "primaer", lambda: self.kontext.gehe_zu.emit("abnahme"))
            lay.addWidget(self.wl_uebersicht)
            from app.ui.braucht_dich import BrauchtDichKnopf  # LE1: nur, wenn Timo noch etwas tun muss
            self.wl_braucht = BrauchtDichKnopf(self.fenster, k)
            lay.addWidget(self.wl_braucht)
            self.wl_braucht.aktualisieren(k.projekt)
        self.warteleiste.show()
        self._leisten_reihe_ordnen(neu=True)

    def leisten_kompakt(self) -> bool:
        """AU4: stehen Warte- und Rundenleiste gerade gemeinsam (kurz) in einer Zeile?"""
        return self._leisten_kompakt

    def _leisten_reihe_ordnen(self, neu: bool = False):
        """AU4: Sind Warte- und Rundenleiste beide da, teilen sie sich eine Zeile: „Wartet auf dich …“ links (‹ ›
        statt „‹ Vorheriges · Nächstes ›“), rechts die Runde kurz („📋 Runde 2: 1 Rückgabe · 4 min  ✓ Runde fertig“, der
        volle Text steht im Tooltip). Ist nur eine da, bekommt sie die ganze Breite und die langen Texte."""
        if not hasattr(self, "leisten_reihe"):
            return
        beide = not self.warteleiste.isHidden() and not self.rundenleiste.isHidden()
        if beide != self._leisten_kompakt or neu:
            self._leisten_kompakt = beide
            self.rundenleiste.kompakt(beide)
            lr = self.leisten_reihe.layout()
            lr.setStretchFactor(self.rundenleiste, 0 if beide else 1)
            for b, lang, kurz in ((getattr(self, "wl_zurueck", None), "‹ Vorheriges", "‹"),
                                  (getattr(self, "wl_vor", None), "Nächstes ›", "›")):
                if b is not None:
                    b.setText(kurz if beide else lang)
                    b.setMinimumWidth(34 if beide else 0)
        self.leisten_reihe.setVisible(not self.warteleiste.isHidden() or not self.rundenleiste.isHidden())

    WERKZEUG_KURZ = (("b_ego", "👣 Begehen (Ego)", "👣 Begehen"), ("draht", "🕸️ Drahtgitter", "🕸️ Draht"),
                     ("b_vergleich", "⇄ Vergleichen", "⇄ Vergleich"), ("ohne_farbe", "⬜ Ohne Farbe", "⬜ Grau"))

    def _werkzeug_kurz_pruefen(self):
        """AU4: Bräche die Werkzeugleiste mit den langen Beschriftungen in eine zweite Zeile um, werden einige Texte kürzer
        (Begehen, Draht, Vergleich, Grau – die Hovercards erklären weiter). Spart bei 1080p/125 % eine ganze Zeile."""
        leiste = getattr(self, "werkzeugleiste", None)
        if leiste is None or leiste.width() <= 0:
            return
        teile = [(self.knoepfe.get(n) if n in self.knoepfe else getattr(self, n, None), lang, kurz)
                 for n, lang, kurz in self.WERKZEUG_KURZ]
        lay = leiste.layout()
        m = lay.contentsMargins()
        sichtbar = [lay.itemAt(i).widget() for i in range(lay.count())
                    if lay.itemAt(i).widget() is not None and not lay.itemAt(i).widget().isHidden()]
        lang_breite = {b: b.fontMetrics().horizontalAdvance(lang) - b.fontMetrics().horizontalAdvance(b.text())
                       for b, lang, _k in teile if b is not None}
        braucht = (sum(w.sizeHint().width() + lang_breite.get(w, 0) for w in sichtbar)
                   + getattr(lay, "_abstand", lay.spacing()) * max(0, len(sichtbar) - 1) + m.left() + m.right())
        kurz_an = braucht > leiste.width()
        if kurz_an != getattr(self, "_werkzeug_kurz", False):
            self._werkzeug_kurz = kurz_an
            for b, lang, kurz in teile:
                if b is not None:
                    b.setText(kurz if kurz_an else lang)

    def _fertig_karte_anzeigen(self, soll: bool, nr: int | None):
        """RS1: Karte „🏁 Fertig – an die KI geben“ statt der Bühne zeigen (nicht über Eingabebild/Vergleich hinweg)."""
        if not hasattr(self, "fertig_seite"):
            return
        jetzt = self.stapel_3d.currentWidget()
        if soll and nr != self._fertig_weg and getattr(self, "_vgl_version", None) is None and jetzt is not self.eingabe_ansicht:
            if jetzt is not self.fertig_seite:
                self.stapel_3d.setCurrentWidget(self.fertig_seite)
        elif jetzt is self.fertig_seite:
            self.stapel_3d.setCurrentWidget(self.ansicht)

    def _fertig_karte_weg(self):
        self._fertig_weg = self.fertig_karte.runde
        self._fertig_karte_anzeigen(False, None)

    def fertig_karte_sichtbar(self) -> bool:
        return self.stapel_3d.currentWidget() is self.fertig_seite

    def _wl_waehle(self, v: dict):
        self._wl_hinweis = None
        self.kontext.waehle(v["bereich"], v["modell"], v["version"])

    def _wl_gehe(self, schritt: int):
        k = self.kontext
        v = entscheidung.nachbar(entscheidung.wartende_versionen(k), k.bereich, k.modell, schritt)
        if v is not None:
            self._wl_waehle(v)

    def _nach_entscheidung(self, wort: str, folge: dict | None):
        """Nach Passt so / Verwerfen / Nachbessern: automatisch zum nächsten wartenden Modell, oder „Alles entschieden“."""
        k = self.kontext
        if folge is not None:
            text = f"{wort} ✓ – weiter mit {folge['name']}"
            self._wl_hinweis = (text, (folge["bereich"], folge["modell"], folge["version"]))
            k.waehle(folge["bereich"], folge["modell"], folge["version"])
            k.meldung.emit(text)
        elif not entscheidung.wartende_versionen(k):
            self._wl_hinweis = ("Alles entschieden 🎉", (k.bereich, k.modell, k.version))
            self._warteleiste()
            k.meldung.emit("Alles entschieden 🎉")

    def _folge(self) -> dict | None:
        k = self.kontext
        return entscheidung.nachbar(entscheidung.wartende_versionen(k), k.bereich, k.modell, 1)

    def _banner(self, text, ton):
        neu = banner(text, ton)
        self.status_hinweis.setText(text)
        self.status_hinweis.setStyleSheet(neu.styleSheet())

    def _meld(self, text: str, ok=True):
        self.meldung.setText(text)
        self.meldung.setProperty("rolle", "ok" if ok else "warn")
        self.meldung.style().unpolish(self.meldung)
        self.meldung.style().polish(self.meldung)
        self.meldung.show()
        self.kontext.meldung.emit(text.split("\n")[0])

    def _bestaetigen(self, titel: str, text: str, ja: str, nein: str = "Abbrechen") -> bool:
        return entscheidung.frage(self, titel, text, ja, nein)

    def offene_wuensche(self) -> int:
        """Anzahl noch nicht erledigter Wünsche (Markierungen + eine freie Anmerkung, falls geschrieben)."""
        return entscheidung.wunsch_anzahl(None, self.anmerkung.toPlainText(), self._marken)

    def _wunschtext(self) -> str:
        return entscheidung.wunsch_text(None, self.anmerkung.toPlainText(), self._marken)

    def _wuensche(self) -> dict:
        """Wünsche, wie sie gerade zu sehen sind (die Anmerkung ist evtl. noch nicht gespeichert) – für den Chat."""
        frei = self.anmerkung.toPlainText()
        return {"marken": list(self._marken), "frei": frei, "frei_arten": self.anmerkung_arten.arten() if frei.strip() else []}

    def _abnehmen(self):
        folge = self._folge()
        with entscheidung.knopf_arbeitet(self.b_ok) as an:        # AB1: sofort „⏳ wird abgenommen …“
            ok = entscheidung.abnehmen(self.kontext, self._bestaetigen, self._meld, self.offene_wuensche(),
                                       self.anmerkung.toPlainText(), arbeitet=an)
        if ok:
            self._nach_entscheidung("Abgenommen", folge)
            _feiern(self, self.b_ok)                               # nach der Arbeit: Animation läuft flüssig

    def _zuruecknehmen(self):
        entscheidung.zuruecknehmen(self.kontext, self._bestaetigen, self._meld)

    # ---------- VL1: vorab liefern ----------
    def _vorab_karte(self, update: bool):
        if update:
            karte(self.b_vorab, "Vorab-Lieferung aktualisieren",
                  "Das Spiel bekommt diese Version als neue vorläufige Fassung. Das Modell bleibt in Arbeit; deine "
                  "Markierungen und die Anmerkung gehen als Wünsche an die KI.")
            karte(self.b_ok, "Fertig – endgültig liefern",
                  "Diese Version ist die fertige Fassung: Sie wird normal geliefert, der Auftrag wird abgeschlossen. "
                  "Das kannst nur du entscheiden.")
        else:
            karte(self.b_vorab, "Vorab liefern – weiter verbessern",
                  "Gut genug, dass das Spiel schon damit arbeiten kann, aber noch nicht fertig: Die Version wird geliefert "
                  "(vorläufige Fassung), das Modell bleibt in Arbeit. Deine Markierungen und die Anmerkung gehen als Wünsche "
                  "an die KI – ohne Wünsche wartet die Arbeit, bis du welche schickst.")
            karte(self.b_ok, "Passt so – abnehmen", "Das Modell ist fertig und wird bereitgestellt. Das kannst nur du entscheiden.", "",
                  "Danach kannst du es speichern; die Abnahme lässt sich zurücknehmen.")

    def _vorab_liefern(self):
        self._offene_eingaben_uebernehmen()               # PL1: Ungespeichertes geht mit
        folge = self._folge()
        text = self._wunschtext() if self.offene_wuensche() else ""
        with entscheidung.knopf_arbeitet(self.b_vorab, "⏳  wird vorab geliefert …") as an:
            ok = entscheidung.vorab_liefern(self.kontext, self._bestaetigen, self._meld, text,
                                            entscheidung.wunsch_arten(None, self._marken,
                                                                      self.anmerkung_arten.arten() if self.anmerkung.toPlainText().strip() else []),
                                            self._wuensche(), arbeitet=an)
        if ok:
            self._nach_entscheidung("Vorab geliefert", folge)

    def _vorab_wuensche(self):
        frei = self.anmerkung_arten.arten() if self.anmerkung.toPlainText().strip() else []
        entscheidung.vorab_wuensche_schicken(self.kontext, self._meld, self._wunschtext(),
                                             entscheidung.wunsch_arten(None, self._marken, frei), self._wuensche())

    def _endgueltig_liefern(self):
        with entscheidung.knopf_arbeitet(self.b_endgueltig, "⏳  wird geliefert …") as an:
            ok = entscheidung.endgueltig_liefern(self.kontext, self._bestaetigen, self._meld, arbeitet=an)
        if ok:
            _feiern(self, self.b_endgueltig)

    def _verwerfen(self):
        folge = self._folge()
        if entscheidung.verwerfen(self.kontext, self._bestaetigen, self._meld, self.anmerkung.toPlainText()):
            self._nach_entscheidung("Verworfen", folge)

    def _wieder_aufnehmen(self):
        entscheidung.wieder_aufnehmen(self.kontext, self._meld)

    def _nachbessern_arten(self) -> list[str]:
        return self.nachbessern_menue.chips.arten()

    def _nachbessern_zeigen(self):
        self._offene_eingaben_uebernehmen()               # PL1: Ungespeichertes geht nicht verloren, steht danach in der Liste
        m = self.nachbessern_menue
        frei = self.anmerkung_arten.arten() if self.anmerkung.toPlainText().strip() else []
        m.chips.setze(entscheidung.wunsch_arten(None, self._marken, frei))
        m.adjustSize()
        m.exec(self.b_nachbessern.mapToGlobal(QPoint(0, -m.sizeHint().height() - 4)))

    def _ki_beauftragen(self):
        """Schickt die Wünsche als Auftrag an die KI-Session (Status „zurück“ bzw. neuer Auftrag im Eingang) – danach weiter wie bei „Passt so“."""
        folge = self._folge()
        if entscheidung.ki_beauftragen(self.kontext, self._meld, self._wunschtext(), self._nachbessern_arten(), self._wuensche()):
            self._nach_entscheidung("Nachbessern geschickt", folge)

    # ---------- nach der Abnahme ----------
    def _speichern_unter(self):
        k = self.kontext
        vd = k.version_dir()
        if vd is None or not (vd / "modell.glb").is_file():
            self._meld("Hier gibt es keine Modelldatei zum Speichern.", False)
            return
        start = (self._letzter_ordner or Path.home()) / f"{k.modell}_v{k.version}.glb"
        ziel, _ = QFileDialog.getSaveFileName(self, "Modell speichern unter", str(start), "3D-Modell (*.glb)")
        if not ziel:
            return
        self._speichere_nach(Path(ziel))

    def _speichere_nach(self, ziel: Path) -> bool:
        vd = self.kontext.version_dir()
        if vd is None or not (vd / "modell.glb").is_file():
            return False
        if ziel.suffix.lower() != ".glb":
            ziel = ziel.with_name(ziel.name + ".glb")
        try:
            ziel.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(vd / "modell.glb", ziel)
        except OSError as e:
            self._meld(f"Speichern hat nicht geklappt: {e}", False)
            return False
        self._letzter_ordner = ziel.parent
        protokoll.log(f"Modell gespeichert: {ziel}")
        self._meld(f"Gespeichert: {ziel}")
        return True

    def _ordner_oeffnen(self):
        """Öffnet den Lieferungsordner (<Projekt>/lieferungen/<modell>_vN); ohne Lieferung den Versionsordner."""
        k = self.kontext
        ziel = entscheidung.lieferung_dir(k)
        if ziel is None or not ziel.is_dir():
            ziel = k.version_dir()
        if ziel is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(ziel)))

    def _paket_exportieren(self):
        """PK1: Lieferung dieser Version als ZIP-Paket in einen Zielordner (Kern: pakete.pakete_exportieren)."""
        from app.hintergrund import Hintergrund
        from app.ui.pakete_karte import exportieren_dialog
        k = self.kontext
        if not k.projekt or not k.modell or k.version is None:
            return
        if not hasattr(self, "_paket_hg"):
            self._paket_hg = Hintergrund(self)
        exportieren_dialog(self, k.projekt, [{"modell": k.modell, "version": int(k.version)}], False, self._paket_hg,
                           lambda text, ok: self._meld(text, ok))

    def _notiz_kopieren(self):
        from PySide6.QtGui import QGuiApplication
        text = entscheidung.uebergabe_notiz(self.kontext)
        QGuiApplication.clipboard().setText(text)
        protokoll.log("Übergabe-Notiz kopiert: " + text.split("\n")[0])
        self._meld("Übergabe-Notiz kopiert – füg sie in die KI-Sitzung ein.")

    # ---------- Wünsche ----------
    def _anm_laden(self, vd):
        if vd != getattr(self, "_anm_vd", None) and getattr(self, "anm_vorbild", None) is not None:
            self.anm_vorbild.leeren()                      # BW1: andere Version – Vorbilder des Feldes verwerfen
        self._anm_vd = vd
        self.anmerkung.blockSignals(True)
        man = kern.wert("versionen.manifest_lesen", vd, standard={}) if vd is not None else {}
        self.anmerkung.setPlainText(man.get("anmerkung", "") if man.get("status") != "abgenommen" or man.get("anmerkung") else "")
        self.anmerkung.blockSignals(False)
        self.anmerkung.setEnabled(vd is not None)
        self.anmerkung_arten.blockSignals(True)
        self.anmerkung_arten.setze(man.get("anmerkung_arten"))
        self.anmerkung_arten.blockSignals(False)
        self.anmerkung_arten.setEnabled(vd is not None)

    def _anmerkung_speichern(self):
        vd = self._anm_vd
        if vd is not None and vd.is_dir():
            text = self.anmerkung.toPlainText().strip()
            alt = (kern.wert("versionen.manifest_lesen", vd, standard={}).get("anmerkung") or "").strip()
            felder = {"anmerkung_geprueft": False} if text != alt else {}     # geänderte Anmerkung ist wieder offen
            kern.rufe("versionen.manifest_aendern", vd, anmerkung=text, anmerkung_arten=self.anmerkung_arten.arten(), **felder)

    def _markier_modus(self, an):
        if an:
            self.material.waehlen_aus()      # „Diese Fläche = …“ und „Markieren“ nie gleichzeitig
            if self.clipleiste.laeuft():     # CL1: laufende Bewegung anhalten – markiert wird die Pose, die man sieht
                self.clipleiste.pause()
        self.ansicht.markier_modus(an)
        if getattr(self, "pruefstand", None) is not None and self.pruefstand.b_hier.isChecked() != bool(an):
            self.pruefstand.b_hier.setChecked(bool(an))

    def _markiert(self, punkt, kamera):
        self._neu_allgemein = False
        self._neu_punkt = (punkt, kamera)
        self._neu_pose = self.markier_pose()            # CL1: Pose beim Klick (Clip + Zeit bzw. Zustand) merken
        nr = len(self._marken) + 1
        self._marken_senden([{"nr": nr, "text": "(neu)", "punkt": punkt, "erledigt": False}])
        if self.pruefstand_offen():                     # im Prüfstand: Wunsch gleich dort schreiben (Schublade bleibt)
            self._pruefstand_box(f"Stelle {nr} gesetzt – schreib (oder diktiere), was sich hier ändern soll.")
            return
        self._neu_ziel = "wuensche"
        self.marke_hinweis.setText(f"Stelle {nr} gesetzt – schreib (oder diktiere) jetzt, was sich hier ändern soll.")
        self.neu_box.show()
        self.schublade_oeffnen("wuensche")
        self.neu_text.setFocus()

    # ---------- KW1: Wunsch-Eingabe ohne Wunsch schließen ----------
    def _offene_wunsch_eingaben(self):
        """(Feld, Chips, Box) jeder offenen Wunsch-Eingabe (Schublade „Deine Wünsche“, Prüfstand)."""
        out = []
        if not self.neu_box.isHidden():
            out.append((self.neu_text, self.neu_arten, self.neu_box))
        ps = getattr(self, "pruefstand", None)
        if ps is not None and not ps.neu_box.isHidden():
            out.append((ps.neu_text, ps.neu_arten, ps.neu_box))
        return out

    def wunsch_abbrechen(self, melden: bool = True):
        """✕ / „Abbrechen“ / Esc / Klick daneben: Eingabe schließen, ohne einen Wunsch zu speichern. Die gesetzte Stelle
        (der „(neu)“-Marker) wird verworfen. Läuft gerade ein Diktat im Feld, wird es sauber beendet und verworfen."""
        offen = self._offene_wunsch_eingaben()
        hatte = bool(offen) or self._neu_punkt is not None or self._neu_allgemein
        for feld, chips, box in offen:
            k = getattr(feld, "_diktat_knopf", None)
            if k is not None:
                k.verwerfen()
            feld.clear()
            chips.leeren()
            box.hide()
        for anh in self._vorbild_anhaenge():
            anh.leeren()
        self._neu_punkt = None
        self._neu_allgemein = False
        self._ego_kamera = None
        self._marken_senden()
        if hatte and melden:
            self._meld("Wunsch-Eingabe geschlossen – die Stelle wurde verworfen.")
        return hatte

    def _vorbild_anhaenge(self) -> list:
        """BW1: Vorbild-Anhänge der Wunschboxen (Schublade, Prüfstand) – nicht der des allgemeinen Feldes."""
        out = [self.neu_vorbild]
        ps = getattr(self, "pruefstand", None)
        if ps is not None and getattr(ps, "neu_vorbild", None) is not None:
            out.append(ps.neu_vorbild)
        return out

    def _wunsch_inhalt(self) -> bool:
        """Steht in einer offenen Wunsch-Eingabe schon Text (oder ein Vorbild-Bild), oder läuft dort ein Diktat?"""
        for feld, _chips, box in self._offene_wunsch_eingaben():
            k = getattr(feld, "_diktat_knopf", None)
            if feld.text().strip() or (k is not None and k.aktiv()):
                return True
            if any(a.bilder() for a in self._vorbild_anhaenge() if box.isAncestorOf(a)):
                return True
        return False

    def _wunsch_daneben(self, w: QWidget):
        """Klick neben die offene Wunsch-Eingabe schließt sie. Leer: sofort. Mit Text oder laufendem Diktat erst nach
        Rückfrage („Verwerfen“ / „Weiter schreiben“) – sie kommt nach dem Klick (nicht mitten im Mausereignis)."""
        offen = [e for e in self._offene_wunsch_eingaben() if e[2].isVisible()]
        if not offen or QApplication.activePopupWidget() is not None or getattr(self, "_daneben_fragt", False):
            return
        for _feld, _chips, box in offen:
            if w is box or box.isAncestorOf(w) or w.window() is not box.window():
                return
        if self._wunsch_inhalt():
            self._daneben_fragt = True
            QTimer.singleShot(0, self._daneben_rueckfrage)
            return
        self.wunsch_abbrechen()

    def _daneben_rueckfrage(self):
        """„Wunsch verwerfen?“ – bei „Weiter schreiben“ bleibt alles, wie es war (auch ein laufendes Diktat)."""
        try:
            if not self._offene_wunsch_eingaben():
                return                                   # inzwischen anders geschlossen
            if not self._wunsch_inhalt():
                self.wunsch_abbrechen()
                return
            if self._bestaetigen("Wunsch verwerfen?", "Wunsch verwerfen? Der eingegebene Text geht verloren.",
                                 "Verwerfen", "Weiter schreiben"):
                self.wunsch_abbrechen()
        finally:
            self._daneben_fragt = False

    def _allgemein_feld_zeigen(self):
        """„💬 + Allgemeiner Wunsch“: zum Feld „Allgemeiner Wunsch“ unten in der Schublade (ein Weg statt zwei)."""
        if self.kontext.version_dir() is None:
            self._meld("Erst ein Modell mit Version wählen.", False)
            return
        if self._neu_punkt is not None:                  # angefangene Markierung verwerfen
            self._neu_punkt = None
            self._marken_senden()
        self.neu_box.hide()
        self.b_markieren.setChecked(False)
        self.schublade_oeffnen("wuensche")
        sc = self.schublade.scroll("wuensche")
        if sc is not None:
            sc.ensureWidgetVisible(self.b_allg_hinzu, 0, 40)
            sc.ensureWidgetVisible(self.allg_titel, 0, 20)
        self.anmerkung.setFocus()

    def _allg_knopf_aktualisieren(self):
        """„＋ Wunsch hinzufügen“ klickbar, wenn Text im Feld steht oder gerade diktiert wird."""
        k = getattr(self.anmerkung, "_diktat_knopf", None)
        diktat = bool(k is not None and k.aktiv())
        if k is not None and getattr(k, "_danach", None) is not None:
            return                                       # schon gedrückt: Knopf bleibt bis zur Übernahme gesperrt
        self.b_allg_hinzu.setEnabled(diktat or bool(self.anmerkung.toPlainText().strip()))

    def _allgemein_hinzufuegen(self, automatisch: bool = False) -> bool:
        """Text aus „Allgemeiner Wunsch“ als Wunsch ohne Stelle in die Liste (wie eine Markierung, 💬 „ganzes Modell“);
        das Feld wird danach geleert. ``automatisch``: beim Nachbessern übernommen (mit Meldung)."""
        vd = self.kontext.version_dir()
        text = self.anmerkung.toPlainText().strip()
        if vd is None or not text:
            return False
        arten = self.anmerkung_arten.arten()
        self._anm_timer.stop()
        alt_neu_punkt, alt_allg = self._neu_punkt, self._neu_allgemein
        neu_text, neu_arten, neu_vb = self.neu_text.text(), self.neu_arten.arten(), self.neu_vorbild.bilder()
        self._wunsch_ablegen(vd, text, None, None, arten, self.markier_pose(), None, None,
                             vorbilder=self.anm_vorbild.bilder())
        self.anm_vorbild.leeren()
        if alt_neu_punkt is not None or alt_allg:        # eine angefangene Markierung nicht mit wegräumen
            self._neu_punkt, self._neu_allgemein = alt_neu_punkt, alt_allg
            self.neu_text.setText(neu_text)
            self.neu_arten.setze(neu_arten)
            self.neu_vorbild.setze(neu_vb)
            self.neu_box.show()
        self.anmerkung.blockSignals(True)
        self.anmerkung.clear()
        self.anmerkung.blockSignals(False)
        self.anmerkung_arten.blockSignals(True)
        self.anmerkung_arten.leeren()
        self.anmerkung_arten.blockSignals(False)
        self.b_allg_hinzu.setEnabled(False)
        self._anmerkung_speichern()                      # Feld leer = keine freie Anmerkung mehr (steht jetzt als Wunsch da)
        self._kacheln_aktualisieren()
        kurz = text if len(text) <= 60 else text[:60].rsplit(" ", 1)[0] + " …"
        self._meld(("Dein Text im Feld „Allgemeiner Wunsch“ ist als Wunsch übernommen: " if automatisch else
                    "💬 Wunsch hinzugefügt (ganzes Modell): ") + f"„{kurz}“")
        return True

    def _offene_eingaben_uebernehmen(self):
        """Vor dem Nachbessern: nichts Geschriebenes verlieren. Eine angefangene Markierung mit Text wird gespeichert,
        Text im Feld „Allgemeiner Wunsch“ wird als Wunsch übernommen."""
        if not self.neu_box.isHidden() and self.neu_text.text().strip() and (self._neu_punkt is not None or self._neu_allgemein):
            self._neu_ziel = "wuensche"
            self._marke_anlegen()
            self._meld("Deine angefangene Markierung ist als Wunsch gespeichert.")
        if self.anmerkung.toPlainText().strip():
            self._allgemein_hinzufuegen(automatisch=True)

    def allgemeiner_wunsch(self, im_pruefstand: bool = False):
        """Wunsch ohne Stelle: derselbe Wunschdialog (Text, Diktat, Arten), gespeichert ohne Punkt (allgemein: true).
        ``im_pruefstand``: im Prüfstand schreiben (merkt Zustand und Stellung)."""
        if self.kontext.version_dir() is None:
            self._meld("Erst ein Modell mit Version wählen.", False)
            return
        if self._neu_punkt is not None:                  # angefangene Markierung verwerfen (ihr „(neu)“-Marker verschwindet)
            self._neu_punkt = None
            self._marken_senden()
        self.b_markieren.setChecked(False)
        self._neu_allgemein = True
        self._ego_kamera = None
        if self._ego:                                   # in der Ego-Ansicht: Augenposition auch ohne Stelle merken
            self.ansicht.js_wert("JSON.stringify(viewer.kameraInfo())",
                                 lambda t: setattr(self, "_ego_kamera", json.loads(t) if isinstance(t, str) else None))
        if im_pruefstand and self.pruefstand_offen():
            self._pruefstand_box("💬 Allgemeiner Wunsch fürs ganze Modell – schreib (oder diktiere), was sich ändern soll.")
            return
        self._neu_ziel = "wuensche"
        self.marke_hinweis.setText("💬 Allgemeiner Wunsch fürs ganze Modell – schreib (oder diktiere), was sich ändern soll.")
        self.neu_box.show()
        self.schublade_oeffnen("wuensche")
        self.neu_text.setFocus()

    def _marke_anlegen(self):
        k = self.kontext
        ps = self._neu_ziel == "pruefstand" and self.pruefstand_offen()
        feld, chips, box, hinweis = ((self.pruefstand.neu_text, self.pruefstand.neu_arten, self.pruefstand.neu_box,
                                      self.pruefstand.neu_hinweis) if ps else
                                     (self.neu_text, self.neu_arten, self.neu_box, self.marke_hinweis))
        text = feld.text().strip()
        vd = k.version_dir()
        if vd is None:
            return
        if not text:
            hinweis.setText("Bitte schreib, was sich ändern soll.")
            box.show()
            return
        if self._neu_punkt is None and not self._neu_allgemein:
            hinweis.setText("Erst „⭕ Wunsch hier“ einschalten und eine Stelle am Modell anklicken – oder „💬 Allgemeiner "
                            "Wunsch“ wählen." if ps else "Erst oben ⭕ Markieren einschalten und eine Stelle am Modell "
                            "anklicken – oder „💬 Allgemeiner Wunsch (ohne Stelle)“ wählen.")
            box.show()
            return
        punkt, kamera = self._neu_punkt if self._neu_punkt is not None else (None, None)
        if kamera is None and self._ego_kamera and self._ego_kamera.get("ego"):
            kamera = self._ego_kamera
        arten = chips.arten()
        anhang = self.pruefstand.neu_vorbild if ps else self.neu_vorbild
        vorbilder = anhang.bilder()                      # BW1: Vorbild-Bilder (Kopie zur Version beim Ablegen)
        if not ps:
            pose = getattr(self, "_neu_pose", None) if self._neu_punkt is not None else self.markier_pose()
            self._wunsch_ablegen(vd, text, punkt, kamera, arten, pose, None, None, vorbilder=vorbilder)
            return
        # Prüfstand: Schadenszustand, Gelenkstellung bzw. Clip und Zeit, dazu ein Bildausschnitt der 3D-Ansicht
        zustand, pose = self.pruefstand_stand()
        name = f"wunsch_{__import__('time').strftime('%Y%m%d_%H%M%S')}_{len(self._marken) + 1}.png"
        ziel = vd / "markierungen" / name
        ziel.parent.mkdir(parents=True, exist_ok=True)
        feld.clear()
        chips.leeren()
        anhang.leeren()
        box.hide()
        fertig_schon = []

        def ablegen(pfad=None):
            if fertig_schon:
                return
            fertig_schon.append(1)
            bild = f"markierungen/{name}" if pfad and Path(pfad).is_file() else None
            self._wunsch_ablegen(vd, text, punkt, kamera, arten, pose, zustand, bild, vorbilder=vorbilder)
        self._marken_senden()                              # den „(neu)“-Marker nicht mit aufs Bild nehmen
        if not self.ansicht.bild_speichern(ziel, ablegen):
            ablegen(None)
        else:
            QTimer.singleShot(4000, lambda: ablegen(ziel if ziel.is_file() else None))   # falls die Antwort ausbleibt

    def _wunsch_ablegen(self, vd, text, punkt, kamera, arten, pose, zustand, bild, vorbilder=None):
        k = self.kontext
        ok, w = kern.rufe("versionen.markierung_hinzu", vd, text, punkt, kamera, arten=arten, pose=pose,
                          zustand=zustand, bild=bild, **({"vorbilder": list(vorbilder)} if vorbilder else {}))
        if not ok:
            k.meldung.emit("Markierung nicht gespeichert: " + str(w))
            return
        self._wunschbild_aufnehmen(vd, w)
        self.neu_text.clear()
        self.neu_arten.leeren()
        self.neu_vorbild.leeren()
        self._neu_punkt = None
        self._neu_allgemein = False
        self.neu_box.hide()
        self.b_markieren.setChecked(False)
        if k.version_dir() == vd:
            self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", vd, standard=[]))
        self.wunsch_gespeichert.emit(w)

    def _wunschbild_aufnehmen(self, vd: Path, marke: dict):
        """Blick auf die Stelle beim Markieren als Bild merken (<version>/wunschbilder/m<nr>.png) – es geht beim
        Nachbessern mit in den Chat. Ohne 3D (kein WebGL) bleibt es beim Vorschaubild der Version."""
        if not isinstance(marke, dict) or marke.get("nr") is None:
            return
        try:
            ziel = vd / entscheidung.WUNSCHBILDER / f"m{marke['nr']}.png"
            ziel.parent.mkdir(parents=True, exist_ok=True)
            self.ansicht.bild_speichern(ziel)
        except OSError:
            pass

    def _zeige_wuensche(self, liste):
        self._marken = list(liste or [])
        self._pruefliste_laden()
        offen = sum(1 for m_ in self._marken if not m_.get("erledigt"))
        leeren(self.wuensche)
        if not self._marken:
            self.wuensche.addWidget(label("Noch keine Wünsche. Klick auf „Stelle am Modell markieren“ und dann aufs Modell – "
                                         "oder äußere einen allgemeinen Wunsch ohne Stelle.", "text", wort=True))
        for m in self._marken:
            erledigt = bool(m.get("erledigt"))
            f = rahmen("wunsch", "v", 8, (12, 10, 12, 10))
            oben = QHBoxLayout()
            oben.setSpacing(10)
            allg = entscheidung.ist_allgemein(m)
            nr = label("💬" if allg else str(m.get("nr", "")), "nr", erledigt="true" if erledigt else "false")
            if allg:
                nr.setToolTip(f"Allgemeiner Wunsch {m.get('nr', '')} – ohne Stelle am Modell")
            nr.setFixedSize(24, 24)
            nr.setAlignment(Qt.AlignCenter)
            oben.addWidget(nr, 0, Qt.AlignTop)
            t = label(m.get("text", ""), "durchgestrichen" if erledigt else "text", wort=True)
            t.setStyleSheet(f"font-size: {GROESSE['text']}px;")
            oben.addWidget(t, 1)
            if allg:                                               # PL1: Kennzeichen wie bei den Markierungen die Nummer
                tag = label("ganzes Modell", "klein")
                tag.setObjectName("wunsch_ganzes_modell")
                tag.setStyleSheet(f"color: {FARBEN['cyan']}; border: 1px solid {FARBEN['cyan']}; border-radius: 8px; padding: 0 6px;")
                oben.addWidget(tag, 0, Qt.AlignTop)
            f.layout().addLayout(oben)
            aus_ps = bool(m.get("zustand")) or (m.get("pose") or {}).get("quelle") == "pruefstand"
            if aus_ps:                                             # im Prüfstand: Schadenszustand, Stellung bzw. Clip und Zeit
                zp = label("🧪 Prüfstand: " + (kern.wert("pruefstand.pose_text", m.get("pose"), m.get("zustand"), standard="")
                                               or "intakt, Grundstellung") + (" · mit Bild" if m.get("bild") else "")
                           + (" · 👁 Ego" if (m.get("kamera") or {}).get("ego") else ""),
                           "dim", wort=True)
                zp.setContentsMargins(34, 0, 0, 0)
                f.layout().addWidget(zp)
            elif m.get("pose"):                                    # in welchem Zustand markiert wurde
                zp = label(f"◐ in: {m['pose'].get('name', '?')}", "dim", wort=True)       # CL1: „in: Gehen @ 0,8 s“
                zp.setContentsMargins(34, 0, 0, 0)
                f.layout().addWidget(zp)
            vz = vorbild_zeile(self.kontext.version_dir(), m.get("vorbilder")) if m.get("vorbilder") else None
            if vz is not None:                                     # BW1: Vorbild-Bilder (Klick vergrößert)
                f.layout().addWidget(vz)
            if m.get("arten"):                                     # was sich ändern soll, als Symbole mit Namen
                sy = label("Betrifft: " + " · ".join(f"{ART_SYMBOL.get(a, '')} {art_kurztext([a])}" for a in m["arten"]), "dim", wort=True)
                sy.setContentsMargins(34, 0, 0, 0)
                f.layout().addWidget(sy)
            unten = QHBoxLayout()
            unten.setSpacing(6)
            unten.addStretch(1)
            unten.addWidget(knopf("↺ Wieder offen" if erledigt else "✓ Erledigt", "werkzeug", lambda _=False, mm=m: self._erledigt(mm),
                                  "Als erledigt markieren / zurücknehmen"))
            unten.addWidget(knopf("✎ Ändern", "werkzeug", lambda _=False, mm=m: self._wunsch_bearbeiten(mm),
                                  ("Wunsch ändern", "Text dieses Wunsches nachträglich ändern.")))
            unten.addWidget(knopf("🗑 Löschen", "werkzeug", lambda _=False, mm=m: self._wunsch_loeschen(mm),
                                  ("Wunsch löschen", "Entfernt diesen Wunsch. Danach erscheint kurz „Rückgängig“, falls es ein Versehen war.")))
            f.layout().addLayout(unten)
            f.setCursor(Qt.PointingHandCursor)
            if allg:
                karte(f, f"Allgemeiner Wunsch {m.get('nr', '')}", "Gilt fürs ganze Modell, ohne bestimmte Stelle."
                      + (f" Klick stellt den Zustand „{m['pose'].get('name', '')}“ ein." if m.get("pose") else ""))
            else:
                karte(f, f"Wunsch {m.get('nr', '')}", "Klick springt in der 3D-Ansicht zum Blickwinkel dieser Markierung"
                      + (f" und stellt den Zustand „{m['pose'].get('name', '')}“ ein." if m.get("pose") else "."))
            f.mousePressEvent = lambda e, mm=m: self._springe(mm)
            self.wuensche.addWidget(f)
        if getattr(self, "pruefstand", None) is not None:
            self.pruefstand.wuensche_zeigen(self._marken, vd=self.kontext.version_dir())
        self._marken_senden()
        self._kacheln_aktualisieren()

    # ---------- Prüfliste: Wünsche der Vorversionen (UI13) ----------
    def _pruefliste_laden(self):
        k = self.kontext
        md = k.modell_dir() if k.modell else None
        liste = entscheidung.pruefliste(md, k.version, k.projekt) if md is not None and k.version is not None else []
        self._pruef = liste
        self.pruefliste.setze(liste, entscheidung.pruef_zahlen(liste))
        if self.pruefliste.karte_zu(self.pruefliste._aktiv or {}) is None:   # anderes Modell: Ring und Hervorhebung weg
            self.pruefliste.aktiv_setzen(None)
            self.ansicht.zielpunkt(None)
        if not liste and self.schublade.ist_offen("pruefen"):
            self.schublade.schliessen()

    # ---------- AE1: Was ist neu in vN ----------
    def _was_neu_laden(self, vd):
        from app.ui import aenderungsbericht as ae
        daten = ae.bericht_daten(vd, self.kontext.projekt) if vd is not None else None
        self._was_neu_daten = daten
        self.was_neu.setze(daten)
        zeigen = bool(daten) and (daten.get("quell_version") is not None or bool(daten.get("bericht")))
        if daten:
            self.b_was_neu.setText(ae.knopf_text(daten.get("version"))
                                   + ("" if daten.get("bericht") else "  (kein Bericht)"))
        self.b_was_neu.setVisible(zeigen)
        if not zeigen and self.schublade.ist_offen("neu"):
            self.schublade.schliessen()

    def aenderungen_zeigen(self):
        """Von außen (Chat-Statuszeile, Entscheiden): die Schublade „Was ist neu“ öffnen – nach dem Laden der Version."""
        QTimer.singleShot(0, lambda: self.schublade_oeffnen("neu") if not self.b_was_neu.isHidden() else None)

    def was_neu_daten(self) -> dict | None:
        return getattr(self, "_was_neu_daten", None)

    def _was_neu_springe(self, w: dict):
        """Klick auf einen Wunsch im Bericht: Blickwinkel, Zustand und Stellung der Markierung der Vorversion, Ring ◎."""
        if self.stapel_3d.currentWidget() is not self.ansicht:
            self._eingabe_schliessen()
        self._springe({"kamera": w.get("kamera"), "pose": w.get("pose"), "zustand": w.get("zustand"), "punkt": w.get("punkt")})
        self.ansicht.zielpunkt(w.get("punkt") or None)
        nr = f"v{w.get('version')} Nr. {w['markierung']}" if w.get("markierung") is not None else f"v{w.get('version')}"
        if w.get("kamera") or w.get("punkt"):
            self._meld(f"📍 Gesprungen zu deinem Wunsch {nr} – der Ring ◎ zeigt die Stelle.")
        else:
            self._meld(f"Wunsch {nr} gilt fürs ganze Modell (ohne Stelle) – sieh dir das Modell an.")

    def pruef_eintraege(self) -> list[dict]:
        return list(getattr(self, "_pruef", []))

    def _pruef_springe(self, e: dict):
        """Klick auf einen Eintrag der Prüfliste: an die Stelle (◎), mit Blickwinkel, Zustand und Stellung wie beim Markieren."""
        if self.stapel_3d.currentWidget() is not self.ansicht:
            self._eingabe_schliessen()
        m = {"kamera": e.get("kamera"), "pose": e.get("pose"), "zustand": e.get("zustand"), "punkt": e.get("punkt")}
        self._springe(m)
        self.ansicht.zielpunkt(e.get("punkt") or None)
        # PL1: sichtbare Rückmeldung – Liste bleibt offen (außer der Prüfstand musste für Zustand/Stellung aufgehen),
        # der Eintrag ist hervorgehoben, eine Meldung sagt, wohin gesprungen wurde.
        if not self.pruefstand_offen() and not self.schublade.ist_offen("pruefen"):
            self.schublade_oeffnen("pruefen")
        self.pruefliste.aktiv_setzen(e)
        nr = f"v{e.get('version')} Nr. {e['nr']}" if e.get("nr") is not None else f"v{e.get('version')} (Anmerkung)"
        if e.get("kamera") or e.get("punkt"):
            t = f"📍 Gesprungen zu {nr} – der Ring ◎ zeigt die Stelle."
        else:
            t = f"{nr} gilt fürs ganze Modell (ohne Stelle) – sieh dir das Modell an."
        if self.pruefstand_offen():
            t += " Der Prüfstand ist dafür aufgegangen; zurück zur Liste über die Kachel „✔ Zu prüfen“."
        self._meld(t)

    def _pruef_nicht_umgesetzt(self, e: dict):
        """„✗ Noch nicht umgesetzt“: an die Stelle springen und das Wunschfeld mit Bezug öffnen (neuer Wunsch an der
        gezeigten Version, an derselben Stelle; ohne Stelle als allgemeiner Wunsch). Der alte Eintrag bleibt, wie er ist."""
        from app.ui.pruefliste import _knapp
        if self.kontext.version_dir() is None:
            return
        self._pruef_springe(e)
        nr = f"v{e.get('version')} Nr. {e['nr']}" if e.get("nr") is not None else f"v{e.get('version')}"
        if e.get("punkt"):
            self.b_markieren.setChecked(False)
            self._markiert(e["punkt"], e.get("kamera"))
        else:
            self.allgemeiner_wunsch(im_pruefstand=self.pruefstand_offen())
        ps = self.pruefstand_offen()
        feld, chips = (self.pruefstand.neu_text, self.pruefstand.neu_arten) if ps else (self.neu_text, self.neu_arten)
        hinweis = self.pruefstand.neu_hinweis if ps else self.marke_hinweis
        feld.setText(f"Noch nicht umgesetzt ({nr}): ")
        feld.setCursorPosition(len(feld.text()))
        chips.setze(e.get("arten") or [])
        hinweis.setText(f"✗ Bezug: Wunsch {nr} – „{_knapp(e.get('text', ''), 80)}“ ist noch nicht umgesetzt. Schreib dazu, "
                        "was noch fehlt, und speichere – es wird ein neuer Wunsch an dieser Version.")
        feld.setFocus()

    def _pruef_abhaken(self, e: dict, an: bool):
        if entscheidung.pruef_abhaken(e, an):
            self._pruefliste_laden()
            self._kacheln_aktualisieren()
            if e.get("vd") == self.kontext.version_dir():          # Eintrag der gezeigten Version: Wunschliste mitziehen
                self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", e["vd"], standard=[]))
            ab = getattr(self.fenster, "seiten", {}).get("abnahme")
            if ab is not None and hasattr(ab, "neu"):
                getattr(ab, "daten_neu", ab.neu)()                # AB1: versteckt erst beim Zeigen

    def _marken_senden(self, extra: list | None = None):
        """Markierungen an die 3D-Ansicht; die aus einem anderen Zustand erscheinen blass (Klick stellt ihren Zustand ein).
        Im Prüfstand zählen Schadenszustand und Stellung des Prüfstands."""
        ps = self.pruefstand_offen()
        z_jetzt, jetzt = self.pruefstand_stand() if ps else ("intakt", self.markier_pose())
        out = []
        for m in self._marken:
            if not m.get("punkt"):                       # allgemeiner Wunsch: kein Marker am Modell
                continue
            pose = m.get("pose")
            andere = not kern.wert("zustaende.gleich", pose, jetzt, standard=True) or (m.get("zustand") or "intakt") != z_jetzt
            name = kern.wert("pruefstand.pose_text", pose, m.get("zustand"), standard="") if (
                m.get("zustand") or (pose or {}).get("quelle") == "pruefstand") else ((pose or {}).get("name", "") if pose else "")
            out.append({"nr": m["nr"], "text": m.get("text", ""), "punkt": m["punkt"], "erledigt": bool(m.get("erledigt")),
                        "andere": andere, "pose_name": name})
        self.ansicht.setze_markierungen(out + list(extra or []))

    # ---------- Prüfstand: Wünsche mit Zustand und Stellung ----------
    def pruefstand_stand(self) -> tuple[str, dict | None]:
        """(Schadenszustand, Pose) im Prüfstand – das, was ein Wunsch von dort speichert."""
        gel, clip = self.bewegung.stand()
        return self.pruefstand.zustand, kern.wert("pruefstand.pose_aus_stand", gel, clip, standard=None)

    def _pruefstand_stand_pruefen(self):
        if not self.pruefstand_offen():
            return
        z, pose = self.pruefstand_stand()
        t = kern.wert("pruefstand.pose_text", pose, z, standard="")
        schluessel = f"{z}|{t}|{self._ego}"
        if schluessel != self._ps_stand:
            self._ps_stand = schluessel
            t = t or (f"Zustand {z}" if z != "intakt" else "")
            if self._ego:
                t = (t + " · " if t else "") + "Ego-Kamera (Augenposition)"
            self.pruefstand.stand_zeigen(t)
            self._marken_senden([{"nr": len(self._marken) + 1, "text": "(neu)", "punkt": self._neu_punkt[0],
                                  "erledigt": False}] if self._neu_punkt is not None else None)

    def _pruefstand_wunsch_hier(self, an: bool):
        if self.b_markieren.isChecked() != an:
            self.b_markieren.setChecked(an)

    def _pruefstand_box(self, hinweis: str):
        self._neu_ziel = "pruefstand"
        ps = self.pruefstand
        ps.neu_hinweis.setText(hinweis)
        ps.neu_box.show()
        sc = self.schublade.scroll("pruefstand")
        if sc is not None:
            QTimer.singleShot(0, lambda: sc.ensureWidgetVisible(ps.neu_box, 0, 40))
        ps.neu_text.setFocus()

    def _springe(self, m):
        if m.get("zustand") or (m.get("pose") or {}).get("quelle") == "pruefstand" or self.pruefstand_offen():
            # aus dem Prüfstand: genau diesen Zustand und diese Stellung wiederherstellen (Prüfstand öffnet sich dafür)
            if not self.pruefstand_offen():
                self.pruefstand_starten()
            self.pruefstand.zustand_waehlen(m.get("zustand") or "intakt")
            self.bewegung.pose_setzen(m.get("pose"))
            self._kamera_wiederherstellen(m.get("kamera") or {})
            self._ps_stand = None
            self._pruefstand_stand_pruefen()
            return
        pose = m.get("pose")
        if (pose or {}).get("art") == "clip" and pose.get("clip") and pose.get("zeit") is not None and not pose.get("stelle") \
                and self.clipleiste.an_stelle(pose["clip"], float(pose["zeit"])):
            pass                                         # CL1: Clip an genau der Stelle anhalten (Spieler zeigt sie)
        elif not kern.wert("zustaende.gleich", pose, self.markier_pose(), standard=True):
            z = kern.wert("zustaende.finden", self._zdaten, pose, standard=None)
            if z is not None:
                self.zustand_waehlen(z["id"])
            elif pose:                                   # Zustand gibt es in dieser Version nicht als Chip: direkt stellen
                self.clipleiste.stopp(still=True)
                self.ansicht.zustand_setzen(pose)
        self._kamera_wiederherstellen(m.get("kamera") or {})

    def _kamera_wiederherstellen(self, kam: dict):
        """Blickwinkel einer Markierung: Ego-Kamera (Augenposition, Blickziel) oder Orbit-Kamera."""
        if not (kam.get("pos") and kam.get("ziel")):
            return
        if kam.get("ego"):
            self.ansicht.ego_setzen(kam["pos"], kam["ziel"])
            self._ego_anzeigen(True)
        else:
            self.ansicht.kamera_setzen(kam["pos"], kam["ziel"])
            if self._ego:
                self._ego_anzeigen(False)

    def _marke_fokus(self, nr):
        for m in self._marken:
            if m.get("nr") == nr:
                self._springe(m)

    def zu_markierung(self, nr):
        """CL1 – Sprung aus dem Chat: Markierung ``nr`` der gezeigten Version mit Blickwinkel und Pose (Clip + Zeit bzw.
        Zustand) zeigen. Wird das Modell gerade (neu) geladen, erst danach – sonst setzt das Laden Pose und Kamera zurück."""
        self._sprung_nr = nr
        QTimer.singleShot(4000, self._sprung_jetzt)               # falls nichts neu geladen wird

    def _sprung_jetzt(self):
        nr, self._sprung_nr = self._sprung_nr, None
        if nr is None:
            return
        m = next((m for m in self._marken if m.get("nr") == nr), None)
        if m is not None:
            self._springe(m)
            self.ansicht.zielpunkt(m.get("punkt") or None)

    def _erledigt(self, m):
        vd = self.kontext.version_dir()
        if vd is not None:
            kern.rufe("versionen.markierung_erledigt", vd, m["nr"], not m.get("erledigt"))
            self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", vd, standard=[]))

    def _wunsch_loeschen(self, m):
        vd = self.kontext.version_dir()
        if vd is None:
            return
        ok, weg = kern.rufe("versionen.markierung_loeschen", vd, m["nr"])
        if not ok or not weg:
            self._meld("Wunsch konnte nicht gelöscht werden.", False)
            return
        self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", vd, standard=[]))

        def zurueck(vd=vd, weg=weg):
            kern.rufe("versionen.markierung_wiederherstellen", vd, weg)
            if self.kontext.version_dir() == vd:
                self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", vd, standard=[]))
        text = f"Wunsch {weg.get('nr')} gelöscht: „{weg.get('text', '')[:40]}“"
        melde = getattr(self.fenster, "melde", None)
        if melde:
            melde(text, "ok", knopf=("Rückgängig", zurueck))
        else:
            self._meld(text)

    def _wunsch_bearbeiten(self, m):
        from app.ui.dialoge import WunschAendernDialog
        vd = self.kontext.version_dir()
        if vd is None:
            return
        allg = entscheidung.ist_allgemein(m)
        dlg = WunschAendernDialog(self, m.get("nr"), m.get("text", ""),
                                  "Was soll sich am ganzen Modell ändern?" if allg else "Was soll sich an dieser Stelle ändern?")
        ok = dlg.exec() == dlg.DialogCode.Accepted
        neu = dlg.wert()
        if ok and neu:
            kern.rufe("versionen.markierung_aendern", vd, m["nr"], text=neu.strip())
            self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", vd, standard=[]))

    # ---------- Zustände (Ruhe, ausgefahren …) ----------
    def _zustaende_laden(self, glb: Path | None, gleiches_modell: bool = False):
        """Zustände der gezeigten Version ermitteln und als Chips zeigen. Gleiches Modell: der gewählte Zustand bleibt
        (wenn es ihn in der neuen Version gibt), sonst Ruhe."""
        glb = Path(glb) if glb else None
        self._clip_ton_laden(glb)
        alt = self.zustand()
        daten = kern.wert("zustaende.ermitteln", glb, standard=None) if glb is not None and glb.is_file() else None
        self._zdaten = daten or {"zustaende": [], "gelenke": [], "clips": []}
        zs = self._zdaten.get("zustaende", [])
        neu = None
        if gleiches_modell and alt is not None:
            neu = next((z for z in zs if z["id"] == alt["id"]), None) or next((z for z in zs if z["name"] == alt["name"]), None)
        neu = neu or (zs[0] if zs else None)
        geaendert = glb != self._z_glb or (neu or {}).get("id", "ruhe") != self._zustand_id
        self._z_glb = glb
        self._zustand_id = neu["id"] if neu else "ruhe"
        self._zustand_leiste_bauen()
        self.clip_ton.zustand_merken("leiste", neu or "ruhe")      # AU5: Laden ist kein Umschalten – kein Ton
        if geaendert:
            self.ansicht.zustaende_definieren(self._zdaten.get("gelenke"), self._zdaten.get("zustaende"))
            self.ansicht.zustand_setzen(self.zustand_spec(), weich=False)
            self._setze_abspielen(False)

    def _clip_ton_laden(self, glb: Path | None):
        """AU4: Töne der gezeigten Version (beilagen/ton.json) für die Clip-Leiste lesen."""
        k = self.kontext
        if glb is None or not k.projekt or k.version is None:
            self.clip_ton.laden(None, None, None, None)
        else:
            self.clip_ton.laden(k.projekt, k.bereich, k.modell, k.version)

    def _zustand_leiste_bauen(self):
        zs = self._zdaten.get("zustaende", [])
        if self.zustand_segment is not None:
            self.zustand_segment.setParent(None)
            self.zustand_segment.deleteLater()
            self.zustand_segment = None
        self.clipleiste.setze(self._zdaten)
        self.clipleiste.vergleich(self._vgl_version is not None)
        self.ton_knoepfe.aktualisieren()
        self._hilfe_sichtbar()
        if len(zs) < 2:
            self.zustand_leiste.hide()
            self._abspielen_knopf_pruefen()
            return
        texte = [z["name"] + (f" · {z['zusatz']}" if z.get("zusatz") else "") for z in zs]
        start = next((i for i, z in enumerate(zs) if z["id"] == self._zustand_id), 0)
        if viele_eintraege(len(zs)):                     # CL1: viele Zustände – Knopf mit vollem Namen, ◀ ▶ und Liste
            self.zustand_segment = ListenWahl(
                [{"text": t, "detail": z.get("tip", ""), "schluessel": z.get("clip") or z["name"], "fest": z.get("art") == "ruhe"}
                 for t, z in zip(texte, zs)], start, "Zustand wählen", "zustand_liste")
        else:
            self.zustand_segment = Segment(texte, start, [z.get("tip", "") for z in zs])
            self.zustand_segment.setObjectName("zustand_segment")
        for b, z in zip(getattr(self.zustand_segment, "knoepfe", []), zs):
            b.setToolTip("")
            karte(b, z["name"], z.get("tip", ""), "", "Klick stellt das Modell in diesen Zustand. Die Kamera bleibt stehen.")
        self.zustand_segment.geaendert.connect(lambda i: self.zustand_waehlen(self._zdaten["zustaende"][i]["id"]))
        self.z_platz.addWidget(self.zustand_segment)
        self._abspielen_knopf_pruefen()
        self.zustand_leiste.show()
        self._zustand_sicht_pruefen()

    def sicht_text(self) -> str | None:
        """LA1: Was die Bühne gerade zeigt, wenn es KEIN Zustand ist: „Clip: Gehen, Pose 0,8 s“ (Clip angehalten bzw.
        mit dem Regler gezogen), „Clip: Gehen läuft“ oder bei Gelenk-Bewegungen „Bewegung: Ausgefahren @ 0,7 s“.
        None = es gilt der gewählte Zustand."""
        cl = getattr(self, "clipleiste", None)
        if cl is None or self._vgl_version is not None:
            return None
        e = cl.eintrag() or {}
        if cl.laeuft() and e.get("art") == "clip":
            return f"Clip: {schoen(e['name'])} läuft"
        p = cl.pose()
        if not p:
            return None
        if p.get("art") == "clip":
            return f"Clip: {schoen(p['clip'])}, Pose {float(p.get('zeit') or 0):.1f} s".replace(".", ",")
        return f"Bewegung: {p.get('name', '')}"

    def zustand_anzeige(self) -> str:
        """Der Text, den der Zustandsknopf bzw. die Zustands-Chips gerade zeigen (für Tests und Bildschirmfotos)."""
        seg = self.zustand_segment
        if isinstance(seg, ListenWahl):
            return seg.angezeigt()
        if not self.clipleiste.z_sicht.isHidden():
            return self.clipleiste.z_sicht.text()
        return seg.text() if seg is not None else ""

    def _zustand_sicht_pruefen(self, *_):
        """Zustandsknopf/-Chips an das anpassen, was man sieht: steht ein Clip an einer Stelle, nicht mehr den alten Zustand."""
        seg = self.zustand_segment
        t = self.sicht_text()
        z = self.clipleiste.z_sicht
        if isinstance(seg, ListenWahl):
            seg.vorlaeufig(t)
            z.hide()
            self.clipleiste.zeilen_pruefen()
            return
        if seg is not None:
            if t:
                seg.setze_keinen()
            else:
                i = next((i for i, zz in enumerate(self._zdaten.get("zustaende", [])) if zz["id"] == self._zustand_id), 0)
                if seg.index() != i:
                    seg.blockSignals(True)
                    seg.setze(i)
                    seg.blockSignals(False)
        z.setText(f"🎬 {t}" if t else "")
        z.setVisible(bool(t) and seg is not None)
        self.clipleiste.zeilen_pruefen()

    def zustand(self) -> dict | None:
        """Der gewählte Zustand (Eintrag aus zustaende.ermitteln) oder None, wenn das Modell keine Zustände hat."""
        return next((z for z in self._zdaten.get("zustaende", []) if z["id"] == self._zustand_id), None)

    def zustand_spec(self) -> dict | None:
        z = self.zustand()
        return None if z is None or z.get("art") == "ruhe" else z

    def zustand_pose(self) -> dict | None:
        """Was eine neue Markierung von der gerade gezeigten Pose speichert (None = Ruhe)."""
        return kern.wert("zustaende.pose_von", self.zustand(), standard=None)

    def markier_pose(self) -> dict | None:
        """CL1: die Pose, die man gerade sieht – steht die Clip-Leiste an einer Stelle (angehalten, gezogen), Clip und Zeit
        („Gehen @ 0,8 s“), sonst der gewählte Zustand (None = Ruhe)."""
        cl = getattr(self, "clipleiste", None)
        p = cl.pose() if cl is not None else None
        return p if p is not None else self.zustand_pose()

    def zustaende(self) -> list[dict]:
        return list(self._zdaten.get("zustaende", []))

    def zustand_waehlen(self, zid: str, weich: bool = True) -> bool:
        """Zustand per id wählen (auch für Tests und Bildschirmfotos). Eine laufende Bewegung der Clip-Leiste endet dafür."""
        zs = self._zdaten.get("zustaende", [])
        i = next((i for i, z in enumerate(zs) if z["id"] == zid), None)
        if i is None:
            return False
        self.clipleiste.stopp(still=True)
        self.clip_ton.zustand_wechsel("leiste", zs[i])              # AU5: Töne mit „zustand“ (Tür auf/zu …)
        self._zustand_setzen_still(zid)
        self.ansicht.zustand_setzen(self.zustand_spec(), weich=weich)
        self._abspielen_knopf_pruefen()
        return True

    def _zustand_setzen_still(self, zid: str):
        """Gewählten Zustand merken und den Chip setzen – ohne das Modell zu bewegen (das macht gerade ein Clip)."""
        zs = self._zdaten.get("zustaende", [])
        i = next((i for i, z in enumerate(zs) if z["id"] == zid), None)
        if i is None:
            return
        self._zustand_id = zid
        if hasattr(self, "clip_ton"):
            self.clip_ton.zustand_merken("leiste", zs[i])            # AU5: per Clip erreicht – merken, nicht abspielen
        if self.zustand_segment is not None and self.zustand_segment.index() != i:
            self.zustand_segment.blockSignals(True)
            self.zustand_segment.setze(i)
            self.zustand_segment.blockSignals(False)
        self._zustand_sicht_pruefen()
        self._marken_senden()

    def _abspielen_knopf_pruefen(self):
        """Clip-Leiste: den Clip vorwählen, der zum gewählten Zustand führt; Hinweis „Bewegung: …“."""
        z = self.zustand()
        clip = (z or {}).get("abspielen")
        if clip and not self.clipleiste.laeuft():
            self.clipleiste.waehle(z["id"] if clip == "gelenke" else clip)
        self.b_abspielen.setEnabled(bool(self.clipleiste.eintraege) or self.clipleiste.laeuft())
        gesperrt = not self.zustand_leiste.isEnabled() and self.zustand_leiste.isVisible()
        self.z_hinweis.setText("ruht – Prüfstand offen" if gesperrt else
                               ("" if not clip else ("bewegt die Gelenke" if clip == "gelenke" else f"Bewegung: {clip}")))
        self.z_hinweis.setVisible(gesperrt)                 # „Bewegung: …“ steht schon in der Clip-Auswahl daneben

    def _zustand_abspielen(self, clip: str | None = None):
        """▶ (alter Weg, bleibt für Tests/Skripte): Bewegung zum gewählten Zustand bzw. ``clip`` abspielen – über die Clip-Leiste.
        Läuft schon etwas und kein Clip ist genannt: anhalten."""
        if self.clipleiste.laeuft() and clip is None:
            self.clipleiste.pause()
            return
        z = self.zustand()
        name = clip or ((z or {}).get("abspielen") if (z or {}).get("abspielen") != "gelenke" else (z or {}).get("id"))
        if not name and self.clipleiste.eintrag() is not None:
            name = self.clipleiste.eintrag()["name"]
        if name:
            self.clipleiste.spielen(name, neu=True)

    def _clip_gestartet(self, name: str):
        """Clip-Leiste spielt einmal (ohne Schleife): danach steht das Modell im Zustand, in dem der Clip endet – der Chip
        zeigt ihn gleich an. Im Vergleich spielen die Zustände selbst (beide Seiten)."""
        ziel = (self._zdaten.get("clip_ende") or {}).get(name) or name
        if any(z["id"] == ziel for z in self._zdaten.get("zustaende", [])) and not self.pruefstand_offen():
            self._zustand_setzen_still(ziel)
        if self._vgl_version is not None:
            e = self.clipleiste.eintrag() or {}
            self.ansicht.zustand_abspielen(self.zustand_spec(), e.get("name") if e.get("art") == "clip" else None)

    def _clip_beendet(self, name: str):
        """Einmal abgespielt: Clip beenden und im Ziel-Zustand stehen lassen (im Prüfstand bleibt die Endstellung des Clips)."""
        if self.pruefstand_offen():
            return
        ziel = (self._zdaten.get("clip_ende") or {}).get(name) or name
        if any(z["id"] == ziel for z in self._zdaten.get("zustaende", [])):
            self._zustand_setzen_still(ziel)
        e = self.clipleiste.eintrag() or {}
        if e.get("art") == "clip":
            self.ansicht.clip_beenden_in(self.zustand_spec())
        self._abspielen_knopf_pruefen()

    def _setze_abspielen(self, laeuft: bool):
        if not laeuft:
            self.clipleiste.stopp(still=True)

    def _zustand_stand(self, st: dict):
        if not st.get("laeuft"):
            self._abspielen_knopf_pruefen()

    def _zustaende_sperren(self, an: bool):
        """Prüfstand offen: Zustände auf Ruhe und gesperrt (der Prüfstand stellt die Gelenke selbst). Der Spieler der
        Clip-Leiste bleibt bedienbar – er steuert dieselben Clips wie der Prüfstand."""
        if an:
            self.clipleiste.stopp(still=True)
            self.ansicht.zustand_stopp()
            if self._zustand_id != "ruhe" and self.zustand() is not None:
                self.zustand_waehlen("ruhe", weich=False)
        self.zustand_leiste.setEnabled(not an)
        self.z_titel.setToolTip("")
        self._abspielen_knopf_pruefen()

    def _zustand_vorschau_planen(self, _tri=None):
        """Nach dem Laden: hat die Version eine ausgefahrene Stellung, aber noch kein Bild davon, macht die 3D-Ansicht eins
        (unsichtbar) – für „Entscheiden“ und die Vorschauen. Es landet im Cache der Werkstatt, nicht im Versionsordner."""
        glb = self._z_glb
        if glb is not None:
            QTimer.singleShot(500, lambda g=glb: self._zustand_vorschau_machen(g))

    def _zustand_vorschau_machen(self, glb: Path):
        if glb != self._z_glb or not glb.is_file() or self.ansicht.hat_webgl() is not True:
            return
        h = kern.wert("zustaende.hauptzustand", self._zdaten, nur_clips=True, standard=None)
        if not h or kern.wert("zustaende.vorschau_bilder", glb.parent, standard=[]):
            return
        ziel = kern.wert("zustaende.cache_bild", glb, h["name"], standard=None)
        if ziel is not None:
            self.ansicht.zustand_bild(h, ziel, fertig=self._zustand_vorschau_fertig)

    def _zustand_vorschau_fertig(self, pfad):
        if not pfad:
            return
        protokoll.log(f"Zustandsbild gespeichert: {pfad}")
        ab = getattr(self.fenster, "seiten", {}).get("abnahme")     # „Entscheiden“ zeigt es ab jetzt mit
        if ab is not None and hasattr(ab, "neu"):
            getattr(ab, "daten_neu", ab.neu)()                         # AB1: versteckt erst beim Zeigen (kein 7-s-Stocken)

    def _bild_speichern(self):
        k = self.kontext
        vd = k.version_dir()
        ziel, _ = QFileDialog.getSaveFileName(self, "Bild speichern", str((vd / "vorschau") if vd else Path.home()) + "/ansicht.png", "PNG (*.png)")
        if ziel and not self.ansicht.bild_speichern(Path(ziel), lambda p: k.meldung.emit(f"Bild gespeichert: {p.name}")):
            k.meldung.emit("Die 3D-Ansicht ist noch nicht bereit.")

    # ---------- Neu kneten ----------
    def _neu_kneten(self):
        """Neu kneten / nur Farben / Teile an die KI – danach weiter zum nächsten wartenden Modell wie bei „Passt so“."""
        folge = self._folge()
        if entscheidung.neu_kneten(self.kontext, self._meld, self._wunschtext(), self._nachbessern_arten(), self._wuensche()):
            self._nach_entscheidung("Nachbessern geschickt", folge)

    # ---------- Anpassen ----------
    def _regler(self, wert):
        wert = int(round(int(wert) / 500) * 500)
        self.reduz_wert.setText(f"{_tausend(wert)} Dreiecke")
        self.b_reduz.setze_text(erklaerung=f"Verkleinert auf {_tausend(wert)} Dreiecke (neue Version).")

    def _nachbearbeiten(self, art: str, extra: dict, text: str):
        k = self.kontext
        md, vd = k.modell_dir(), k.version_dir()
        ws = k.warteschlange
        if vd is None or not (vd / "modell.glb").is_file():
            self._meld("Dafür braucht es eine Version mit Modell.", False)
            return
        if ws is None:
            self._meld("Die Warteschlange ist noch nicht verfügbar.", False)
            return
        ok, neu = kern.rufe("projekte.neue_version", k.projekt, k.bereich, k.modell)
        if not ok:
            self._meld(str(neu), False)
            return
        n, nd = neu
        daten = {"glb_ein": str(vd / "modell.glb"), "glb_aus": str(nd / "modell.glb"), "projekt": k.projekt,
                 "bereich": k.bereich, "modell": k.modell, **extra}
        try:
            jid = ws.einreihen(art, daten)
        except Exception as e:  # noqa: BLE001
            self._meld(f"Konnte nicht einreihen: {e}", False)
            return
        self._ausstehend[jid] = {"version": n, "dir": nd, "quelle": vd, "text": text}
        self._meld(f"{text} → neue Version v{n} wird erzeugt.")

    def _reduzieren(self, ziel=None):
        ziel = int(ziel) if isinstance(ziel, int) and not isinstance(ziel, bool) and ziel > 0 else int(round(self.reduz_regler.value() / 500) * 500)
        self._nachbearbeiten("reduzieren", {"ziel_dreiecke": ziel}, f"Leichter machen auf {_tausend(ziel)} Dreiecke")

    def _ausrichten(self):
        masse, _ = kneten.masse_des_modells(self.kontext)
        self._nachbearbeiten("anpassen", {"masse": masse}, "Richtig hinstellen")

    def _masstab_setzen(self):
        d = _GroesseDialog(self.fenster, getattr(self, "_masse_text", ""))
        if d.exec() != d.Accepted:
            return
        masse = d.masse()
        if not masse:
            self._meld("Du hast keine Größe eingetragen.", False)
            return
        teile = [("Höhe" if x["was"] == "hoehe" else "Länge") + f" {x['wert']:g} m" for x in masse]
        self._nachbearbeiten("anpassen", {"masse": masse}, "Größe festlegen: " + ", ".join(teile))

    def _job(self, e: dict):
        self.material.job(e)
        job = e.get("job", {})
        info = self._ausstehend.get(job.get("id"))
        if not info or job.get("status") not in ("fertig", "fehler", "abgebrochen"):
            return
        del self._ausstehend[job["id"]]
        k = self.kontext
        nd = info["dir"]
        if job["status"] != "fertig":
            shutil.rmtree(nd, ignore_errors=True)
            self._meld(f"{info['text']} hat nicht geklappt: {job.get('meldung', '')}", False)
            return
        man = dict(kern.wert("versionen.manifest_lesen", info["quelle"], standard={}))
        gi = kern.wert("glb.info", nd / "modell.glb", standard={}) or {}
        man.update({"version": info["version"], "dreiecke": gi.get("dreiecke", man.get("dreiecke")),
                    "masse_m": gi.get("masse", man.get("masse_m")), "status": "abnahme",
                    "dateien": {}})
        man.pop("anmerkung", None)
        kern.rufe("versionen.manifest_schreiben", nd, man)
        k.version = info["version"]
        k.aktualisieren()
        k.auswahl_geaendert.emit()

