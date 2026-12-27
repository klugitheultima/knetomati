"""Hauptfenster von Knet-O-MatI – Aufbau wie planung/entwurf/oberflaeche.html, Gestaltung: planung/technik/ds1_gestaltung.md."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QLinearGradient, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QStackedWidget, QTextEdit, QToolButton,
                               QVBoxLayout, QWidget)

from app import hintergrund, kern, merker, protokoll, schnellstart
from app.kontext import Kontext
from app.theme import FARBEN, GROESSE, STATUS
from app.ui.ansicht_3d import Ansicht3DSeite
from app.ui.ansicht_abnahme import AbnahmeAnsicht
from app.ui.entscheidung import wartende_versionen
from app.ui.ansicht_auftraege import AuftraegeAnsicht
from app.ui.ansicht_projekt import ProjektAnsicht
from app.ui.ansicht_einstellungen import EinstellungenAnsicht
from app.ui.ansicht_sonstige import BibliothekAnsicht, WissenAnsicht
from app.ui.chat import LEISTE_SEITEN, ChatAnsicht, ChatLeiste
from app.ui.ansicht_werkstatt import WerkstattAnsicht
from app.ui.bausteine import Pille, Schalter, Segment, knopf, label
from app.ui.deko import (CYAN, Flaeche, LogoWidget, MAGENTA, MeshHintergrund, ORANGE, alpha, glow, male_icon, organisch)
from app.ui import hovercard
from app.ui.dialoge import FeedbackDialog, ImportDialog
from app.ui.jobanzeige import AKTIV, job_titel
from app.ui.ki_fortschritt import KiLeiste
from app.ui.projektbaum import Projektbaum
from app.ui.toast import ToastStapel, art_aus_text
from app.ui.ueberlagerung import AblageEbene, Befehlspalette, Konfetti, KuerzelUebersicht, Tour
from app.ui.ton import TON_ANSICHTEN, TON_LEISTE, TON_SEITEN_TEXT, seiten_bauen as ton_seiten_bauen   # AU1: Welt „Ton kneten“

ANSICHTEN =[("auftraege", "📋", "Aufträge"), ("werkstatt", "🖐️", "Werkstatt"), ("ansicht", "🧊", "3D-Ansicht"),
             ("abnahme", "✅", "Entscheiden"), ("projekt", "📁", "Projekt &\nDateien"), ("bibliothek", "📦", "Bibliothek"),
             ("wissen", "🧠", "Wissen"), ("chat", "💭", "Chat")]
# Unten in der Navigation, abgesetzt: Einstellungen (KI-Verbindung)
EINSTELLUNGEN = ("einstellungen", "⚙", "Einstel-\nlungen")
SEITEN_TEXT = {"auftraege": "Alle Aufträge als Tafel", "werkstatt": "Bild vorbereiten und kneten", "ansicht": "Ergebnis in 3D ansehen",
               "abnahme": "Fertige Modelle annehmen oder nachbessern", "projekt": "Projektordner, Spiel verbinden, neues Projekt",
               "bibliothek": "Alle Modelle als Kacheln", "wissen": "Notizen und Projektwissen durchsuchen", "chat": "Werkstatt-Chat mit der Modellbau-KI",
               "einstellungen": "KI-Verbindung einrichten, Oberfläche (Schriftgröße / Zoom)"}

# AU1: zwei Welten. Gemeinsam (in beiden Navigationen): Chat und Einstellungen.
WELTEN = {"3d": [k for k, _s, _t in ANSICHTEN], "ton": [k for k, _s, _t in TON_ANSICHTEN] + ["chat"]}
WELT_START = {"3d": "auftraege", "ton": "ton_uebersicht"}
SEITEN_TEXT.update(TON_SEITEN_TEXT)

NAV_MIN_HOEHE = 58        # LA1: so niedrig dürfen die Knöpfe der Navigation werden
MIN_BREITE = 1184          # Navigation 84 + Seiteninhalt mind. 1064 + Ränder; Projektbaum klappt darunter von selbst zu
BAUM_AB = 1500

# Stufen eines Knetlaufs (aus dem Fortschritt der Warteschlange abgeleitet, siehe core/motoren/warteschlange.py)
KNET_STUFEN = [(0.05, "Vorbereiten"), (0.78, "Kneten"), (0.89, "Anpassen"), (1.01, "Feinschliff")]


def stufe_von(anteil: float) -> int:
    for i, (grenze, _) in enumerate(KNET_STUFEN):
        if anteil < grenze:
            return i
    return len(KNET_STUFEN) - 1


def restzeit_text(sekunden: float | None) -> str:
    if sekunden is None or sekunden < 0:
        return ""
    if sekunden < 50:
        return "gleich fertig"
    m = round(sekunden / 60)
    return f"noch etwa {m} Min." if m < 60 else f"noch etwa {m // 60} Std. {m % 60} Min."


class NavKnopf(QToolButton):
    """Seitenleisten-Knopf: Symbol, Text, optional Zähler-Plakette. Die aktive Fläche malt die NavLeiste."""

    def __init__(self, schluessel, symbol, text, spaeter=False):
        super().__init__()
        self.schluessel, self.symbol, self.titel = schluessel, symbol, text
        self.zahl = 0
        self.spaeter = spaeter
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedWidth(80)                 # LA1: Höhe 72, bei niedrigem Fenster bis 58 (sonst zwang die Leiste ~700 px auf)
        self.setMinimumHeight(NAV_MIN_HOEHE)
        self.setMaximumHeight(72)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        self.setObjectName("nav_" + schluessel)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)

    def sizeHint(self):
        return QSize(80, 72)

    def minimumSizeHint(self):
        return QSize(80, NAV_MIN_HOEHE)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        an = self.isChecked()
        hover = self.underMouse() and not an
        eng = max(0, min(6, (72 - self.height()) // 2))          # LA1: niedriger Knopf – Symbol und Text rücken hoch
        if hover:
            pill = organisch(QRectF(self.rect()).adjusted(6, 2, -6, -2), 20, 8, 20, 8)
            p.fillPath(pill, alpha(CYAN, 0.10))
            p.setPen(QPen(alpha(CYAN, 0.45), 1))
            p.drawPath(pill)
        p.setOpacity(0.45 if self.spaeter else 1.0)
        farbe = QColor(FARBEN["auf_akzent"]) if an else (CYAN if hover else QColor("#d4ccf5"))
        if self.schluessel.startswith("ton_"):                          # AU1: Ton-Welt mit Symbolen statt Linien-Icons
            fs = QFont(self.font())
            fs.setPixelSize(22)
            p.setFont(fs)
            p.drawText(QRectF(0, 8 - eng, self.width(), 30), Qt.AlignCenter, self.symbol)
        else:
            male_icon(p, self.schluessel, QPointF(self.width() / 2, 23 - eng), 22, farbe, leuchten=False)
        f = QFont(self.font())
        f.setPixelSize(GROESSE["mini"])
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(FARBEN["auf_akzent"]) if an else (QColor("#ffffff") if hover else QColor(FARBEN["dim"])))
        p.drawText(0, 39 - eng, self.width(), 32, Qt.AlignHCenter | Qt.AlignTop, self.titel)
        if self.zahl:
            p.setOpacity(1)
            p.setPen(QPen(QColor(FARBEN["bg"]), 2))
            p.setBrush(QColor(STATUS["abnahme"]["farbe"] if self.schluessel == "abnahme" else FARBEN["cyan"]))
            p.drawRoundedRect(QRectF(self.width() - 30, 2, 24, 18), 9, 9)
            p.setPen(QColor(FARBEN["auf_akzent"]))
            f.setPixelSize(GROESSE["mini"])
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRectF(self.width() - 30, 2, 24, 18), Qt.AlignCenter, str(self.zahl))


class NavLeiste(Flaeche):
    """Die schwebende Navigations-Kapsel. Hinter dem aktiven Eintrag liegt ein oranger, leuchtender Knet-Tropfen,
    der beim Seitenwechsel weich zum neuen Eintrag gleitet und sich dabei kurz streckt – wie Knete."""

    def __init__(self):
        super().__init__("kapsel")
        self._y = -1.0
        self._von = 0.0
        self._ziel: QWidget | None = None
        self._streck = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.OutBack)
        self._anim.valueChanged.connect(self._schritt)

    def gehe_zu(self, knopf_: QWidget):
        self._ziel = knopf_
        y = float(knopf_.y())
        if self._y < 0 or not self.isVisible():
            self._y = y
            self.update()
            return
        self._von = self._y
        self._anim.stop()
        self._anim.setStartValue(self._y)
        self._anim.setEndValue(y)
        self._anim.start()

    def _schritt(self, v):
        self._y = float(v)
        ende = float(self._anim.endValue() or 0)
        weg = abs(ende - self._von) or 1.0
        self._streck = min(1.0, abs(ende - self._y) / weg) * min(1.0, weg / 150)
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._ziel is not None:
            self._y = float(self._ziel.y())

    def showEvent(self, e):
        super().showEvent(e)
        if self._ziel is not None:
            QTimer.singleShot(0, lambda: (setattr(self, "_y", float(self._ziel.y())), self.update()))

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._ziel is None or self._y < 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        st = 16 * self._streck
        r = QRectF(self._ziel.x() + 5, self._y + 1 - st / 2, self._ziel.width() - 10, self._ziel.height() - 2 + st)
        pfad = organisch(r, 22, 9, 22, 9)
        for breite, a in ((14, 0.06), (8, 0.11), (3.5, 0.22)):          # Leuchten
            p.setPen(QPen(alpha(ORANGE, a), breite))
            p.drawPath(pfad)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor("#ffb556"))
        g.setColorAt(0.6, QColor("#ff8a2a"))
        g.setColorAt(1, QColor("#ff5a1f"))
        p.setPen(QPen(QColor("#ffd3a3"), 1))
        p.setBrush(g)
        p.drawPath(pfad)
        p.setPen(Qt.NoPen)                                              # Glanzlicht
        p.setBrush(QColor(255, 255, 255, 80))
        p.drawRoundedRect(QRectF(r.left() + 10, r.top() + 4, r.width() * 0.42, 4), 2, 2)


class SuchKnopf(QPushButton):
    """Kopfleiste: „Was willst du tun?“ – öffnet die Befehlspalette (Strg+K). Sieht aus wie ein Suchfeld."""

    def __init__(self):
        super().__init__("")
        self.setObjectName("suchknopf")
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.kurz = False
        self.setFixedSize(270, 38)

    def sizeHint(self):
        return QSize(44 if self.kurz else 300, 38)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        hover = self.underMouse()
        pfad = organisch(r, 16, 6, 16, 6)
        p.fillPath(pfad, QColor(FARBEN["eingabe_hover"] if hover else FARBEN["eingabe"]))
        p.setPen(QPen(QColor(FARBEN["accent"]) if hover else QColor(FARBEN["feld_rand"]), 1.4 if hover else 1))
        p.drawPath(pfad)
        c = QPointF(22, r.center().y())                                  # Lupe
        p.setPen(QPen(QColor(FARBEN["accent2"]), 2.0, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c + QPointF(-2, -2), 6, 6)
        p.drawLine(c + QPointF(2.5, 2.5), c + QPointF(7, 7))
        if self.kurz:
            return
        f = QFont(self.font())
        f.setPixelSize(GROESSE["text"])
        p.setFont(f)
        p.setPen(QColor(FARBEN["platzhalter"] if not hover else "#ffffff"))
        p.drawText(QRectF(40, 0, r.width() - 110, r.height()), Qt.AlignVCenter | Qt.AlignLeft, "Was willst du tun?")
        f.setPixelSize(GROESSE["mini"])
        f.setBold(True)
        p.setFont(f)
        kap = QRectF(r.right() - 64, r.center().y() - 11, 56, 22)
        p.setPen(QPen(alpha(CYAN, 0.7), 1))
        p.setBrush(alpha(CYAN, 0.10))
        p.drawRoundedRect(kap, 8, 8)
        p.setPen(QColor("#a8faff"))
        p.drawText(kap, Qt.AlignCenter, "Strg K")


class Warteleiste(Flaeche):
    """Fußleiste „Warteschlange“: laufender Auftrag mit Stufen-Anzeige, Fortschritt, Restzeit und was danach kommt."""

    def __init__(self):
        super().__init__("fuss")
        self.setObjectName("fusszeile")
        self.stufe = -1
        self.laeuft = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._tick)
        self.stufen_rect = QRectF()

    def setze_lauf(self, laeuft: bool, stufe: int):
        self.laeuft, self.stufe = laeuft, stufe
        if laeuft and not self._timer.isActive():
            self._timer.start()
        elif not laeuft:
            self._timer.stop()
        self.update()

    def _tick(self):
        if not self.isVisible():
            return
        self._phase = (self._phase + 0.02) % 1.0
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.laeuft or self.stufen_rect.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.stufen_rect
        n = len(KNET_STUFEN)
        breite = r.width() / n
        f = QFont(self.font())
        f.setPixelSize(GROESSE["mini"])
        f.setBold(True)
        p.setFont(f)
        for i, (_, name) in enumerate(KNET_STUFEN):
            z = QRectF(r.left() + i * breite + 2, r.top(), breite - 4, r.height())
            pf = organisch(z, 10, 3, 10, 3)
            if i < self.stufe:
                p.fillPath(pf, alpha(STATUS["fertig"]["farbe"], 0.22))
                p.setPen(QPen(alpha(STATUS["fertig"]["farbe"], 0.8), 1))
                p.drawPath(pf)
                p.setPen(QColor("#bff7df"))
                p.drawText(z, Qt.AlignCenter, "✓ " + name)
            elif i == self.stufe:
                g = QLinearGradient(z.topLeft(), z.topRight())
                w = self._phase
                g.setColorAt(0, alpha(ORANGE, 0.35))
                g.setColorAt(max(0.0, w - 0.15), alpha(ORANGE, 0.35))
                g.setColorAt(w, alpha("#ffb066", 0.85))
                g.setColorAt(min(1.0, w + 0.15), alpha(ORANGE, 0.35))
                g.setColorAt(1, alpha(ORANGE, 0.35))
                p.fillPath(pf, g)
                p.setPen(QPen(QColor(FARBEN["accent2"]), 1.2))
                p.drawPath(pf)
                p.setPen(QColor("#ffffff"))
                p.drawText(z, Qt.AlignCenter, name)
            else:
                p.setPen(QPen(alpha("#8170c8", 0.6), 1, Qt.DashLine))
                p.drawPath(pf)
                p.setPen(QColor(FARBEN["aus"]))
                p.drawText(z, Qt.AlignCenter, name)


class _Bruecke(QObject):
    """Holt Ereignisse aus fremden Threads sicher ins GUI (queued Signal)."""
    ereignis = Signal(dict)


def hilfe(widget: QWidget, text: str):
    """Erklär-Karte, die nur bei eingeschaltetem „Erklärungen“-Schalter erscheint (Hover-Karte, app/ui/hovercard.py)."""
    hovercard.karte(widget, "", text, nur_mit_schalter=True)


def _tippt(w) -> bool:
    return isinstance(w, (QLineEdit, QPlainTextEdit, QTextEdit)) or (isinstance(w, QComboBox) and w.isEditable())


class Hauptfenster(QMainWindow):
    def __init__(self, warteschlange_fabrik=None, autostart=True):
        """warteschlange_fabrik(beobachter) -> Warteschlange; None = echte aus core.motoren (falls vorhanden)."""
        super().__init__()
        self.setWindowTitle("Knet-O-MatI")
        hovercard.installieren()
        self.resize(1600, 950)
        self.setMinimumWidth(MIN_BREITE)      # fest, damit Projektbaum und Kopfleiste das Fenster nicht aufspannen (sie passen sich an)
        self.kontext = Kontext()
        self._autostart = autostart
        self.hg = hintergrund.Hintergrund(self)
        self._bruecke = _Bruecke()
        self._bruecke.ereignis.connect(self._job_ereignis)
        self._status_laeuft = False
        self._job_start: dict[str, tuple[float, float]] = {}      # job_id -> (Startzeit, Anteil beim Start)
        self.setAcceptDrops(True)
        self._baue()
        self._baue_ebenen()
        self._kuerzel()
        self.kontext.meldung.connect(self._meldung)
        self.kontext.gehe_zu.connect(self.zeige)
        # PF1: Zähler nach einem Auswahl-Klick kurz danach (einmal) nachziehen – sie kosten ~0,1 s und bremsten jeden Klick
        self._badges_timer = QTimer(self)
        self._badges_timer.setSingleShot(True)
        self._badges_timer.setInterval(150)
        self._badges_timer.timeout.connect(self._badges)
        self.kontext.auswahl_geaendert.connect(self._badges_timer.start)
        self.kontext.daten_geaendert.connect(self._badges)
        self.kontext.projekt_geaendert.connect(lambda p: self._combo_setze(p))
        self._warteschlange_starten(warteschlange_fabrik)
        self._projekte_laden(erste=True)
        self._chat_einrichten()
        self._fusszeile()
        if merker.wert("welt", "3d") == "ton":          # AU1: zuletzt gewählte Welt
            self.welt_setzen("ton")
        QTimer.singleShot(0, self.schwebechat.start)    # CH1: offen/minimiert wie zuletzt
        from app import nachtbetrieb
        self.nachtbetrieb = nachtbetrieb.einrichten(self, autostart)
        scr = QApplication.primaryScreen()
        if scr is not None and scr.availableGeometry().width() < 1500:          # kleiner Bildschirm: Baum zunächst eingeklappt
            self._baum_auto_zu = True
            self.baum.hide()
            self.b_baum.setChecked(False)
        self._timer_abholen = QTimer(self)
        self._timer_abholen.setInterval(5000)
        self._timer_abholen.timeout.connect(self._abholen)
        self._timer_status = QTimer(self)
        self._timer_status.setInterval(5000)
        self._timer_status.timeout.connect(self.status_holen)
        if autostart:
            self._timer_abholen.start()
            self._timer_status.start()
            QTimer.singleShot(300, self.status_holen)
            from app.ui import diktat_knopf
            QTimer.singleShot(8000, diktat_knopf.vorladen)   # Whisper vorab laden (CPU)
            if not merker.wert("tour_gesehen", False):
                QTimer.singleShot(900, self.tour_starten)     # Einführung beim ersten Start

    # ---------- Aufbau ----------
    def _baue(self):
        wurzel = MeshHintergrund()
        wurzel.setObjectName("wurzel")
        self.hintergrundnetz = wurzel
        self.setCentralWidget(wurzel)
        senkrecht = QVBoxLayout(wurzel)
        senkrecht.setContentsMargins(12, 10, 12, 10)
        senkrecht.setSpacing(10)

        # Kopfzeile
        kopf = Flaeche("kopf")
        kopf.setObjectName("kopfzeile")
        h = QHBoxLayout(kopf)
        h.setContentsMargins(22, 7, 26, 7)
        h.setSpacing(12)
        h.addWidget(LogoWidget())
        self.combo = QComboBox()
        self.combo.setToolTip("Aktives Projekt")
        self.combo.setPlaceholderText("Noch kein Projekt")
        self.combo.setMinimumWidth(190)
        self.combo.activated.connect(self._combo_gewaehlt)
        # LA1: ändert sich der Inhalt der Kopfleiste (Projektname), die Stufe neu wählen – sonst ragte sie bei 1184 px hinaus
        self.combo.currentTextChanged.connect(lambda _t: QTimer.singleShot(0, self._kopf_anpassen))
        self.combo.model().rowsInserted.connect(lambda *_: QTimer.singleShot(0, self._kopf_anpassen))
        self.b_baum = knopf("☰", checkbar=True, klick=self._baum_knopf,
                            tip=("Projektbaum", "Blendet die Liste aller Projekte und Modelle links ein oder aus.", "Strg+B"))
        self.b_baum.setObjectName("baum_toggle")
        self.b_baum.setFixedSize(40, 38)
        self.b_baum.setChecked(True)
        h.insertWidget(1, self.b_baum)
        self.welt = "3d"                                   # AU1: „🧊 3D kneten“ / „🔊 Ton kneten“
        self._welt_seite = dict(WELT_START)                # zuletzt gezeigte Seite je Welt
        self.welt_schalter = Segment(["🧊 3D kneten", "🔊 Ton kneten"],
                                     tips=["3D-Modelle aus Bildern kneten", "Geräusche, Stimmen und Musik kneten"])
        self.welt_schalter.setObjectName("weltschalter")
        self.welt_schalter.geaendert.connect(lambda i: self.welt_setzen("ton" if i == 1 else "3d"))
        h.addWidget(self.welt_schalter)
        h.addWidget(self.combo)
        self.b_suche = SuchKnopf()
        self.b_suche.clicked.connect(lambda: self.befehle_oeffnen())
        hovercard.karte(self.b_suche, "Was willst du tun?", "Finde Seiten, Modelle und Aktionen, indem du einfach lostippst.", "Strg+K")
        h.addWidget(self.b_suche)
        h.addStretch(1)
        self.pille_gpu = Pille("GPU: Status wird gelesen …", "dim")
        self._gpu_farbe = "dim"
        hilfe(self.pille_gpu, "GPU-Exklusivbetrieb: zeigt, wer die Grafikkarte gerade belegt. Läuft ein Spiel/Godot, wird KI-Arbeit angehalten statt abzustürzen.")
        self.pille_mcp = Pille("KI-Steuerung: bereit", "blue")
        hilfe(self.pille_mcp, "Welche KI-Session gerade per MCP verbunden ist. (Im Prototyp noch ohne Live-Anzeige.)")
        self.nacht = Schalter("Nachtbetrieb")
        from app.nachtbetrieb import HILFE as NACHT_HILFE
        hilfe(self.nacht, NACHT_HILFE)
        self.b_feedback = knopf("💬 Feedback", klick=self.feedback)
        self.b_hilfe = knopf("?", klick=lambda: self.kuerzel_zeigen(),
                             tip=("Hilfe & Tastenkürzel", "Zeigt alle Tastenkürzel. Die Einführung startest du über Strg+K → „Einführung“.", "?"))
        self.b_hilfe.setObjectName("hilfeknopf")
        self.b_hilfe.setFixedSize(38, 38)
        self.b_hilfe.setStyleSheet("font-size: 17px; font-weight: 800; padding: 0;")
        self.erkl = Schalter("Erklärungen")
        self.erkl.toggled.connect(hovercard.setze_ausfuehrlich)
        hovercard.setze_ausfuehrlich(self.erkl.isChecked())
        hovercard.karte(self.erkl, "Erklärungen", "Macht die Hilfe-Karten ausführlicher: zu jedem Knopf kommt eine längere Erklärung.")
        for w in (self.pille_gpu, self.pille_mcp, self.nacht, self.b_feedback, self.b_hilfe, self.erkl):
            h.addWidget(w)
        senkrecht.addWidget(kopf)
        from app.ui.runden_leiste import PlanHinweis       # RS1: „📋 Plan zur Runde n wartet auf dich“ über allen Ansichten
        self.plan_hinweis = PlanHinweis(self, self.kontext)
        senkrecht.addWidget(self.plan_hinweis)
        # Die Kopfleiste darf das Fenster nicht aufspannen: sie passt ihren Inhalt selbst an die Breite an (_kopf_anpassen)
        kopf.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._kopf = kopf
        self._kopf_stufe = 0
        self._gpu_texte = ("GPU: Status wird gelesen …", "GPU …")

        # Hauptteil
        mitte = QHBoxLayout()
        mitte.setSpacing(10)
        senkrecht.addLayout(mitte, 1)
        nav = NavLeiste()                              # schwebende Kapsel mit gleitendem Knet-Tropfen
        nav.setObjectName("navigation")
        nav.setFixedWidth(84)
        self.navleiste = nav
        nl = QVBoxLayout(nav)
        nl.setContentsMargins(2, 14, 2, 14)
        nl.setSpacing(2)
        self.nav = {}
        for i, (key, sym, text) in enumerate(ANSICHTEN):
            if key == "chat":                          # AU1: Navigation der Ton-Welt (versteckt in der 3D-Welt), vor dem Chat
                for j, (tk, ts, tt) in enumerate(TON_ANSICHTEN):
                    tb = NavKnopf(tk, ts, tt)
                    tb.clicked.connect(lambda _=False, k=tk: self.zeige(k))
                    hovercard.karte(tb, tt.replace("\n", " "), SEITEN_TEXT.get(tk, ""), f"Strg+{j + 1}")
                    tb.hide()
                    nl.addWidget(tb)
                    self.nav[tk] = tb
            b = NavKnopf(key, sym, text)
            b.clicked.connect(lambda _=False, k=key: self.zeige(k))
            tasten = f"Strg+{i + 1}" if i < 7 else ""
            hovercard.karte(b, text.replace("\n", " ").replace("& ", "& "), SEITEN_TEXT.get(key, ""), tasten)
            nl.addWidget(b)
            self.nav[key] = b
        nl.addStretch(1)
        key, sym, text = EINSTELLUNGEN
        b = NavKnopf(key, sym, text)
        b.clicked.connect(lambda _=False, k=key: self.zeige(k))
        hovercard.karte(b, "Einstellungen", SEITEN_TEXT[key])
        nl.addWidget(b)
        self.nav[key] = b
        mitte.addWidget(nav, 0, Qt.AlignTop)
        self.baum = Projektbaum(self.kontext)
        self.baum.dateien.connect(lambda p: self.importieren(p, self.kontext.bereich, self.kontext.modell))
        self.baum.modell_geklickt.connect(self._baum_modell)
        self.baum.modell_doppelt.connect(self._baum_doppelt)
        mitte.addWidget(self.baum)
        self.stapel = QStackedWidget()
        self.seiten = {
            "auftraege": AuftraegeAnsicht(self, self.kontext), "werkstatt": WerkstattAnsicht(self, self.kontext),
            "ansicht": Ansicht3DSeite(self, self.kontext), "abnahme": AbnahmeAnsicht(self, self.kontext),
            "projekt": ProjektAnsicht(self, self.kontext), "bibliothek": BibliothekAnsicht(self, self.kontext),
            "wissen": WissenAnsicht(self, self.kontext), "chat": ChatAnsicht(self, self.kontext),
            "einstellungen": EinstellungenAnsicht(self, self.kontext)}
        self.seiten.update(ton_seiten_bauen(self, self.kontext))          # AU1: Seiten der Ton-Welt
        for k, w in self.seiten.items():
            self.stapel.addWidget(w)
        self.seiten["auftraege"].ergebnis_ansehen.connect(self._ergebnis_ansehen)
        self.seiten["auftraege"].in_werkstatt.connect(self.auftrag_in_werkstatt)
        # Von außen angelegt (KI/MCP): Projektliste, Entscheiden und Versionsleiste ebenfalls nachladen
        self.baum.von_aussen.connect(lambda: (self._projekte_laden(), self.seiten["abnahme"].neu(), self.seiten["ansicht"]._daten()))
        mitte.addWidget(self.stapel, 1)
        # Chat-Leiste rechts (nur Werkstatt, 3D-Ansicht, Entscheiden): liegt neben der Seite, verdeckt also nichts
        self.chat_leiste = ChatLeiste(self, self.kontext)
        self.chat_leiste.hide()
        mitte.addWidget(self.chat_leiste)

        # Fußzeile: Warteschlange mit Stufen, Fortschritt und Restzeit
        fuss = Warteleiste()
        self.fuss = fuss
        f = QHBoxLayout(fuss)
        f.setContentsMargins(24, 7, 24, 7)
        f.setSpacing(14)
        t = label("🖐️ Kneten:", "fett")                   # LE1: eindeutig das lokale Kneten (daneben: 🤖 KI-Sitzungen)
        t.setToolTip("Warteschlange des lokalen Knetens (die eigene Grafikkarte). Woran die KI-Sitzungen arbeiten, "
                     "steht rechts daneben bei 🤖.")
        self.f_titel = t
        f.addWidget(t)
        self.f_job = label("nichts in Arbeit", "dim")
        self.f_job.setMinimumWidth(10)
        self.f_job.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        f.addWidget(self.f_job, 2)
        self.f_stufen = QWidget()                          # Platzhalter: die Stufen malt die Warteleiste selbst
        self.f_stufen.setFixedSize(400, 26)
        self.f_stufen.hide()
        f.addWidget(self.f_stufen)
        self.f_balken = QProgressBar()
        self.f_balken.setRange(0, 1000)
        self.f_balken.setFixedWidth(150)
        self.f_balken.hide()
        glow(self.f_balken, "#ff2bd6", 14, 0.7)
        f.addWidget(self.f_balken)
        self.f_rest = label("", "fett")
        self.f_rest.setStyleSheet(f"color: {FARBEN['accent2']};")
        f.addWidget(self.f_rest)
        self.f_danach = label("", "dim")
        f.addWidget(self.f_danach)
        self.f_ki = KiLeiste()                             # PG1: woran die KI-Sitzungen gerade arbeiten (Klick: Liste)
        self.f_ki.oeffnen.connect(self.ki_eintrag_oeffnen)
        f.addWidget(self.f_ki, 3)
        f.addStretch(1)
        self.f_meldung = label("", "warn")                 # alte Statuszeile: Meldungen kommen jetzt als Toast
        self.f_meldung.hide()
        f.addWidget(self.f_meldung)
        self.f_nacht = label("", "fett")                   # Nachtbetrieb: worauf gewartet wird (app/nachtbetrieb.py)
        self.f_nacht.setStyleSheet(f"color: {FARBEN['accent2']};")
        self.f_nacht.hide()
        f.addWidget(self.f_nacht)
        self.f_system = label("", "dim")
        f.addWidget(self.f_system)
        senkrecht.addWidget(fuss)
        self._meldung_timer = QTimer(self)
        self._meldung_timer.setSingleShot(True)
        self._meldung_timer.timeout.connect(lambda: self.f_meldung.setText(""))

    def _baue_ebenen(self):
        w = self.centralWidget()
        self.toasts = ToastStapel(w, anker=self._meldungs_anker)      # Meldungen oben mittig in der Titelzeile
        self.stapel.currentChanged.connect(lambda _i: QTimer.singleShot(0, self.toasts.neu_ordnen))
        self.palette = Befehlspalette(w, self._befehle)
        self.kuerzel_ansicht = KuerzelUebersicht(w)
        self.ablage_ebene = AblageEbene(w)
        self.konfetti = Konfetti(w)
        self.tour = None
        from app.ui.chat_schwebend import SchwebeChat       # CH1: schwebender Chat auf jeder Seite (unten rechts)
        self.schwebechat = SchwebeChat(self, self.kontext, w)
        self.schwebechat.offen_geaendert.connect(lambda _an: self._chat_leiste_folgen())
        self.stapel.currentChanged.connect(lambda _i: QTimer.singleShot(0, self.schwebechat.neu_ordnen))

    def _kuerzel(self):
        QShortcut(QKeySequence("Ctrl+K"), self, activated=lambda: self.befehle_oeffnen())
        QShortcut(QKeySequence("Ctrl+P"), self, activated=lambda: self.befehle_oeffnen())
        QShortcut(QKeySequence(Qt.Key_F1), self, activated=self.kuerzel_zeigen)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=lambda: (self.b_baum.toggle(), self._baum_knopf(self.b_baum.isChecked())))
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self._bild_holen)
        for i in range(7):                     # AU1: Strg+1…7 gelten für die Navigation der aktiven Welt
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda i=i: self._strg_zahl(i))
        # „?“ öffnet die Kürzel-Übersicht. Textfelder beanspruchen druckbare Tasten selbst (ShortcutOverride),
        # beim Tippen in ein Feld passiert also nichts.
        QShortcut(QKeySequence("?"), self, activated=self._fragezeichen)
        QShortcut(QKeySequence("Shift+?"), self, activated=self._fragezeichen)
        # UI14: Schriftgröße / Zoom der ganzen Oberfläche (auch Ziffernblock; „Strg+=“ für Tastaturen ohne eigene Plus-Taste)
        for folge in ("Ctrl++", "Ctrl+="):
            QShortcut(QKeySequence(folge), self, activated=lambda: self.zoom_schritt(1))
        QShortcut(QKeySequence("Ctrl+-"), self, activated=lambda: self.zoom_schritt(-1))
        QShortcut(QKeySequence("Ctrl+0"), self, activated=lambda: self.zoom_schritt(0))
        for taste, r in ((Qt.Key_Plus, 1), (Qt.Key_Minus, -1), (Qt.Key_0, 0)):
            QShortcut(QKeySequence(Qt.CTRL | Qt.KeypadModifier | taste), self, activated=lambda r=r: self.zoom_schritt(r))

    # ---------- Schriftgröße / Zoom (UI14, app/zoom.py) ----------
    def zoom_schritt(self, richtung: int):
        """Strg+Plus / Strg+Minus: eine Stufe größer/kleiner; Strg+0: zurück auf „Automatisch“."""
        from app import zoom
        zoom.schritt(richtung)
        self.zoom_geaendert()

    def zoom_geaendert(self):
        """Nach jeder Änderung der Einstellung: Einstellungsseite nachziehen, Bescheid sagen, Neustart anbieten.

        Kein Sofort-Restyling mehr (26.12.): ``app.setStyleSheet`` über die ganze Oberfläche ließ das Programm minutenlang
        hängen (jeder Tastendruck ein kompletter Neuaufbau aller Stile). Der Zoom wirkt nach dem Neustart."""
        from app import zoom
        seite = self.seiten.get("einstellungen") if hasattr(self, "seiten") else None
        if seite is not None and hasattr(seite, "zoom_anzeigen"):
            seite.zoom_anzeigen()
        auto = " (automatisch)" if zoom.einstellung() == zoom.AUTO else ""
        if zoom.gewuenscht() == zoom.angewandt():
            self._meldung(f"Schriftgröße / Zoom: {zoom.gewuenscht()} %{auto}", "info")
        else:
            self._meldung(f"Schriftgröße / Zoom: {zoom.gewuenscht()} %{auto} – wirkt nach einem Neustart", "info",
                          knopf=("↻ Neu starten", self.neu_starten))

    def neu_starten(self):
        """Programm beenden und gleich wieder starten (main.py übernimmt den Start). Fragt wie beim Schließen,
        wenn noch etwas läuft."""
        from app import zoom
        zoom.neustart_gewuenscht = True
        if not self.close():
            zoom.neustart_gewuenscht = False

    def _fragezeichen(self):
        if not _tippt(QApplication.focusWidget()) and not self.palette.isVisible():
            self.kuerzel_zeigen()

    # ---------- Platz sparen ----------
    def _baum_knopf(self, an: bool):
        if self.aktuelle_ansicht() == "ansicht":                  # in der 3D-Ansicht merkt sich der Baum seinen eigenen Zustand
            self._baum_3d = an
        else:
            self._baum_manuell = True
        self.baum.setVisible(an)
        self._baum_knopf_sync()
        if an and self.width() < BAUM_AB - 60:           # sonst wird der Seiteninhalt zusammengedrückt: Fenster passend verbreitern
            scr = self.screen().availableGeometry().width() if self.screen() else 1920
            self.resize(min(BAUM_AB - 60, scr), self.height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = e.size().width()
        if not hasattr(self, "pille_mcp"):
            return
        if not getattr(self, "_baum_manuell", False) and self.aktuelle_ansicht() != "ansicht" \
                and getattr(self, "welt", "3d") == "3d":   # schmal: Projektbaum automatisch einklappen (Ton-Welt: nie)
            sichtbar = w >= BAUM_AB
            self.baum.setVisible(sichtbar)
            self.b_baum.setChecked(sichtbar)
        self._kopf_anpassen(w - 24)
        self._fuss_anordnen()
        if hasattr(self, "schwebechat"):
            QTimer.singleShot(0, self.schwebechat.neu_ordnen)

    # Stufen der Kopfleiste von „alles“ bis „nur Symbole“; es wird die kleinste Stufe gewählt, bei der alles hineinpasst
    KOPF_STUFEN = 5

    def _kopf_stufe_setzen(self, stufe: int):
        self.pille_mcp.setVisible(stufe < 1)
        self.nacht.setVisible(stufe < 2)
        self.b_suche.kurz = stufe >= 2
        self.b_suche.setFixedWidth(44 if stufe >= 2 else (270 if stufe == 0 else 240))
        self.b_feedback.setText("💬" if stufe >= 3 else "💬 Feedback")
        self.b_feedback.setToolTip("Feedback geben" if stufe >= 3 else "")
        self.pille_gpu.setze(self._gpu_texte[1 if stufe >= 4 else 0], self._gpu_farbe)
        self.combo.setMinimumWidth(190 if stufe < 5 else 120)
        kurz = stufe >= 3                                          # AU1: Welt-Umschalter kürzer
        self.welt_schalter.knoepfe[0].setText("🧊 3D" if kurz else "🧊 3D kneten")
        self.welt_schalter.knoepfe[1].setText("🔊 Ton" if kurz else "🔊 Ton kneten")
        # LA1: die Teile mit eigenem Layout (Pillen, Welt-Schalter) sofort neu messen – sonst galt beim Wählen der Stufe noch
        # die alte (kurze) Breite der GPU-Pille, und die Kopfleiste ragte bei 1536 px (1920 bei 125 %) über sich hinaus
        for w in (self.pille_gpu, self.pille_mcp, self.welt_schalter):
            if w.layout() is not None:
                w.layout().invalidate()
                w.layout().activate()
        self._kopf.layout().invalidate()
        self._kopf.layout().activate()

    def _kopf_anpassen(self, breite: int | None = None):
        """Wählt die Kopfleisten-Stufe nach der Fensterbreite: erst Nebensächliches weg, dann Texte kürzen."""
        if not hasattr(self, "_kopf"):
            return
        lay = self._kopf.layout()
        breite = self._kopf.width() if breite is None else breite
        for stufe in range(self.KOPF_STUFEN + 1):
            self._kopf_stufe_setzen(stufe)
            if lay.minimumSize().width() <= breite or stufe == self.KOPF_STUFEN:
                break
        self._kopf_stufe = stufe

    def _gpu_setzen(self, lang: str, kurz: str, farbe: str):
        self._gpu_texte = (lang, kurz)
        self._gpu_farbe = farbe
        self.pille_gpu.setze(kurz if self._kopf_stufe >= 4 else lang, farbe)
        self._kopf_anpassen()

    # ---------- Warteschlange ----------
    def _warteschlange_starten(self, fabrik):
        beob = lambda e: self._bruecke.ereignis.emit(e)    # kann aus jedem Thread kommen
        try:
            if fabrik is not None:
                ws = fabrik(beob)
            else:
                from core.motoren.warteschlange import Warteschlange
                ws = Warteschlange(kern.werkstatt(), beob)
            self.kontext.warteschlange = ws
            for j in ws.liste():
                self.kontext.jobs[j["id"]] = j
        except Exception as e:  # noqa: BLE001
            self.kontext.warteschlange = None
            protokoll.log(f"Warteschlange nicht verfügbar: {e}")
            self._meldung("Hinweis: Die Warteschlange ist noch nicht verfügbar – Kneten geht erst, wenn der Kern-Baustein da ist.")

    def _job_ereignis(self, e: dict):
        job = e.get("job")
        if not job:
            return
        vorher = self.kontext.jobs.get(job["id"], {}).get("status")
        self.kontext.jobs[job["id"]] = job
        if job["status"] == "laeuft" and job["id"] not in self._job_start:
            self._job_start[job["id"]] = (time.monotonic(), float(job.get("anteil", 0) or 0))
        self._fusszeile()
        self.kontext.job_ereignis.emit(e)
        if job["status"] in ("fertig", "fehler", "abgebrochen") and vorher != job["status"]:
            self._job_start.pop(job["id"], None)
            d = job.get("daten", {})
            if job["status"] != "fertig" and d.get("basis_version") is not None:
                # Nachbessern ist schiefgegangen: die alte Version wartet wieder auf Timo
                self.kontext.weggeschickt.discard((d.get("projekt"), d.get("bereich"), d.get("modell"), int(d["basis_version"])))
            self.kontext.aktualisieren()
            if job["status"] == "fertig" and job["art"] == "kneten":
                self._meldung(f"Fertig: {job_titel(job)}", art="ok")
                key = (d.get("projekt"), d.get("modell"))
                if key in self.kontext.schnell_modelle:
                    self.kontext.schnell_modelle.discard(key)
                    n = (job.get("ergebnis") or {}).get("version")
                    self.kontext.setze_projekt(d["projekt"])
                    self.kontext.waehle(d["bereich"], d["modell"], n)
                    self.zeige("ansicht")
            elif job["status"] == "fehler":
                self._meldung(f"Fehler: {job.get('meldung', '')}", art="fehler")

    def restzeit(self, job: dict) -> float | None:
        """Schätzt die Restzeit in Sekunden aus bisheriger Dauer und Fortschritt (None, solange zu wenig bekannt)."""
        start = self._job_start.get(job.get("id"))
        a = float(job.get("anteil", 0) or 0)
        if not start or a <= start[1] + 0.03:
            return None
        verstrichen = time.monotonic() - start[0]
        return verstrichen * (1 - a) / (a - start[1])

    def _fusszeile(self):
        jobs = [j for j in self.kontext.jobs.values() if j.get("status") in AKTIV]
        laeuft = [j for j in jobs if j["status"] != "wartend"] or jobs
        if laeuft:
            j = laeuft[0]
            a = float(j.get("anteil", 0) or 0)
            self.f_job.setText(f"▶ {job_titel(j)} – {j.get('meldung', '')}")
            self._f_job_breit(True)
            self.f_job.setProperty("rolle", "fett")
            self.f_balken.setValue(int(a * 1000))
            self.f_balken.show()
            kneten = j.get("art") == "kneten"
            self.f_stufen.setVisible(kneten)
            self.f_rest.setText(restzeit_text(self.restzeit(j)) if j["status"] == "laeuft" else "wartet")
            rest = [x for x in jobs if x is not j]
            self.f_danach.setText(f"danach: {', '.join(job_titel(x) for x in rest[:2])}" + (f" +{len(rest) - 2}" if len(rest) > 2 else "")
                                  if rest else "")
            self.fuss.setze_lauf(kneten, stufe_von(a))
        else:
            self.f_job.setText("nichts in Arbeit")           # LE1: kurz; wie es losgeht, steht im Tooltip
            self._f_job_breit(False)
            self.f_job.setToolTip("Zieh ein Bild ins Fenster, dann knetet es los." if getattr(self, "welt", "3d") == "3d" else "")
            self.f_balken.hide()
            self.f_stufen.hide()
            self.f_rest.setText("")
            self.f_danach.setText("")
            self.fuss.setze_lauf(False, -1)
        QTimer.singleShot(0, self._fuss_anordnen)
        self._puls(bool(laeuft))

    def _f_job_breit(self, an: bool):
        """LE1: Läuft etwas, bekommt die Kneten-Anzeige Platz; sonst nur so breit wie „nichts in Arbeit“ (die KI-Anzeige
        daneben wird dann nicht abgeschnitten)."""
        lay = self.fuss.layout()
        self.f_job.setSizePolicy(QSizePolicy.Ignored if an else QSizePolicy.Preferred, QSizePolicy.Preferred)
        lay.setStretchFactor(self.f_job, 2 if an else 0)

    def _fuss_anordnen(self):
        if hasattr(self, "f_stufen") and self.f_stufen.isVisible():
            self.fuss.stufen_rect = QRectF(self.f_stufen.geometry())
        else:
            self.fuss.stufen_rect = QRectF()
        self.fuss.update()

    def _puls(self, an: bool):
        """Lässt die „Kneten!“-Knöpfe orange pulsieren, solange ein Auftrag läuft."""
        w = self.seiten.get("werkstatt")
        for b in (getattr(getattr(w, "schnell", None), "kneten", None), getattr(getattr(w, "werkbank", None), "b_kneten", None)):
            g = getattr(b, "_glow", None)
            if g is not None:
                g.puls(an)

    # ---------- Status (GPU & Co) ----------
    def status_holen(self):
        if self._status_laeuft:
            return
        self._status_laeuft = True

        def lesen():
            st = {"gpu": kern.wert("gpu.status", standard={"verfuegbar": False})}
            ws = self.kontext.warteschlange
            comfy = getattr(ws, "comfy", None)
            try:
                st["comfy"] = bool(comfy.laeuft()) if comfy else False
            except Exception:
                st["comfy"] = False
            st["blender"] = bool(kern.wert("pfade.blender_bin", standard=""))
            try:
                st["frei_gb"] = shutil.disk_usage(kern.werkstatt() if kern.werkstatt().exists() else Path.home()).free / 1e9
            except OSError:
                st["frei_gb"] = 0
            return st

        def fertig(ok, st):
            self._status_laeuft = False
            if not ok:
                return
            g = st["gpu"]
            if g.get("verfuegbar") is False:
                self._gpu_setzen("GPU: nicht erkannt", "GPU ?", "warn")
            else:
                gg, bb = g.get("gesamt_mb", 0) / 1024, g.get("belegt_mb", 0) / 1024
                lauf = any(j.get("status") == "laeuft" and j.get("art") == "kneten" for j in self.kontext.jobs.values())
                text = "KI arbeitet" if lauf else ("frei" if g.get("frei", True) else "belegt")
                self._gpu_setzen(f"GPU: {text} · {bb:.1f} / {gg:.0f} GB".replace(".", ","), f"GPU {text}",
                                 "ok" if g.get("frei", True) or lauf else "warn")
            self.f_system.setText(f"ComfyUI {'● lokal' if st['comfy'] else '○ aus'} · Blender {'●' if st['blender'] else '○ fehlt'} · "
                                  f"{st['frei_gb']:.0f} GB frei".replace(".", ","))
            self.kontext.status = g
            self.kontext.status_neu.emit(g)
        self.hg.starte(lesen, fertig=fertig)

    def _abholen(self):
        try:
            schnellstart.abholen(self.kontext)
        except Exception as e:  # noqa: BLE001
            protokoll.log(f"Abholen: {e}")

    # ---------- Navigation ----------
    def zeige(self, key: str):
        w = self.seiten.get(key)
        if w is None:
            return
        welt = self._welt_von(key)                     # AU1: Seite der anderen Welt → Welt wechselt mit
        if welt and welt != self.welt:
            self.welt_setzen(welt, seite=key)
            return
        self.stapel.setCurrentWidget(w)
        self.nav[key].setChecked(True)
        self.navleiste.gehe_zu(self.nav[key])
        self._baum_fuer_seite(key)
        if hasattr(self, "chat_leiste"):
            self._chat_leiste_folgen(key)
        if key in WELTEN[self.welt]:
            self._welt_seite[self.welt] = key
        protokoll.log(f"Ansicht: {key}")

    def _chat_leiste_folgen(self, key: str | None = None):
        """Chat-Leiste rechts nur auf ihren Seiten – und nicht, solange der schwebende Chat offen ist (CH1: sie tritt
        dann zurück, sonst stünde derselbe Chat zweimal da)."""
        key = key or self.aktuelle_ansicht()
        schwebt = hasattr(self, "schwebechat") and self.schwebechat.ist_offen()
        self.chat_leiste.setVisible((key in LEISTE_SEITEN or key in TON_LEISTE) and not schwebt)
        self.chat_leiste.aktualisieren()
        if hasattr(self, "schwebechat"):
            QTimer.singleShot(0, self.schwebechat.neu_ordnen)

    # ---------- Zwei Welten (AU1): „🧊 3D kneten“ / „🔊 Ton kneten“ ----------
    @staticmethod
    def _welt_von(key: str) -> str | None:
        """Zu welcher Welt gehört eine Seite? None = gemeinsam (Chat, Einstellungen)."""
        if key in ("chat", "einstellungen"):
            return None
        return "ton" if key.startswith("ton_") else "3d"

    def welt_setzen(self, welt: str, seite: str | None = None):
        """Zwischen 3D und Ton umschalten: eigene Navigation und Seiten je Welt; der Zustand wird gemerkt."""
        welt = "ton" if welt == "ton" else "3d"
        if not hasattr(self, "_welt_seite"):
            self._welt_seite = dict(WELT_START)
        wechsel = welt != self.welt
        self.welt = welt
        for k, b in self.nav.items():
            if k in ("chat", "einstellungen"):
                continue
            b.setVisible(k in WELTEN[welt])
        self.welt_schalter.blockSignals(True)
        self.welt_schalter.setze(1 if welt == "ton" else 0)
        self.welt_schalter.blockSignals(False)
        ton = welt == "ton"
        if wechsel and ton:                            # Projektbaum zeigt 3D-Modelle: in der Ton-Welt weg
            self._baum_vor_ton = not self.baum.isHidden()
            self.baum.hide()
        elif wechsel and getattr(self, "_baum_vor_ton", None) is not None:
            self.baum.setVisible(self._baum_vor_ton)
            self.b_baum.setChecked(self._baum_vor_ton)
            self._baum_vor_ton = None
        self.b_baum.setVisible(not ton)
        merker.setze("welt", welt)
        ziel = seite or self._welt_seite.get(welt) or WELT_START[welt]
        if ziel not in self.seiten or (self._welt_von(ziel) not in (None, welt)):
            ziel = WELT_START[welt]
        self.zeige(ziel)
        QTimer.singleShot(0, lambda: self.navleiste.gehe_zu(self.nav[self.aktuelle_ansicht()])
                          if self.aktuelle_ansicht() in self.nav else None)
        self._fusszeile()

    def _strg_zahl(self, i: int):
        """Strg+1…7: i-te Seite der Navigation der aktiven Welt."""
        liste = WELTEN[self.welt]
        if i < len(liste):
            self.zeige(liste[i])

    def ton_oeffnen(self, tid: str, version: int | None = None):
        """Ton-Objekt im Detail öffnen (auch „ton:<id>“, z. B. aus Chat oder Auftrag)."""
        from core.dienste.ton import ton_id
        self.zeige("ton_detail")
        self.seiten["ton_detail"].oeffnen(ton_id(tid), version)

    def _baum_fuer_seite(self, key: str):
        """In der 3D-Ansicht ist der Projektbaum standardmäßig zu: Dort ist „Wartet auf dich“ oben der Hauptweg,
        der Name steht groß im Kopf. „☰ Alle Modelle“ (oder Strg+B) holt ihn bei Bedarf; beim Verlassen kommt der alte Zustand zurück."""
        if not hasattr(self, "baum"):
            return
        alt = getattr(self, "_seite_fuer_baum", None)
        if key == "ansicht" and alt != "ansicht":
            self._baum_vorher = not self.baum.isHidden()
            an = getattr(self, "_baum_3d", False)
            self.baum.setVisible(an)
            self.b_baum.setChecked(an)
        elif key != "ansicht" and alt == "ansicht":
            vorher = getattr(self, "_baum_vorher", None)
            if vorher is not None:
                self.baum.setVisible(vorher)
                self.b_baum.setChecked(vorher)
        self._seite_fuer_baum = key
        self._baum_knopf_sync()

    def _baum_knopf_sync(self):
        s = self.seiten.get("ansicht") if hasattr(self, "seiten") else None
        if s is not None and hasattr(s, "b_alle"):
            s.b_alle.blockSignals(True)
            s.b_alle.setChecked(not self.baum.isHidden())
            s.b_alle.blockSignals(False)

    def aktuelle_ansicht(self) -> str:
        for k, w in self.seiten.items():
            if w is self.stapel.currentWidget():
                return k
        return ""

    def _ergebnis_ansehen(self, bereich, modell):
        vs = [m for b in self.kontext.baum()["bereiche"] if b["id"] == bereich for m in b["modelle"] if m["id"] == modell]
        n = (vs[0].get("versionen") or [None])[-1] if vs else None
        self.kontext.waehle(bereich, modell, n)
        self.zeige("ansicht")

    def ki_eintrag_oeffnen(self, e: dict):
        """PG1: Eintrag aus der KI-Liste der Fußzeile: Projekt wählen, dann wie Doppelklick auf der Auftragstafel – das
        Ergebnis in 3D, sonst den Auftrag in der Werkstatt; ohne Modell den Auftrag auf der Tafel."""
        if not e or not e.get("projekt"):
            return
        k = self.kontext
        if k.projekt != e["projekt"]:
            k.setze_projekt(e["projekt"])
        a = kern.wert("auftraege.lade", e["projekt"], e.get("id"), standard=None)
        tafel = self.seiten["auftraege"]
        if a is None:
            self.zeige("auftraege")
            return
        tafel.gewaehlt = a["id"]
        if a.get("bereich") and a.get("modell"):
            tafel._oeffnen(a)
        else:
            self.zeige("auftraege")
            tafel.neu()

    def auftrag_in_werkstatt(self, bereich: str, modell: str, auftrag_id: str = "") -> bool:
        """Auftrag in der Werkstatt öffnen: Modell wählen (fehlt es noch, wird es leer angelegt), Auftrag und Anhänge daneben zeigen."""
        k = self.kontext
        if str(modell).startswith("ton:"):             # AU1: Auftrag für ein Ton-Objekt → Ton-Welt
            self.ton_oeffnen(modell)
            return True
        ok, md = kern.rufe("projekte.modell_pfad", k.projekt, bereich, modell)
        if not ok:
            kern.rufe("projekte.bereich_anlegen", k.projekt, bereich)
            ok, mid = kern.rufe("projekte.modell_anlegen", k.projekt, bereich, modell)
            if not ok or mid != modell:
                self._meldung(f"Das Modell „{modell}“ zum Auftrag fehlt und konnte nicht angelegt werden: {mid}")
                return False
            self._meldung(f"Modell „{modell}“ war noch nicht angelegt – jetzt ist es da (noch leer).")
            k.aktualisieren()
            md = kern.wert("projekte.modell_pfad", k.projekt, bereich, modell)
        vs = kern.wert("projekte.versionen_liste", md, standard=[])
        wb = self.seiten["werkstatt"].werkbank
        wb._auftrag_wunsch = ((k.projekt, bereich, modell), auftrag_id) if auftrag_id else None
        merker.zuletzt_merken("zuletzt_modelle", f"{k.projekt}/{bereich}/{modell}")
        k.waehle(bereich, modell, vs[-1] if vs else None)
        self.zeige("werkstatt")
        return True

    def _baum_modell(self, bereich, modell, version):
        """Baum-Klick auf ein Modell: In „Entscheiden“ wählt er es in der Übersicht aus und zeigt die Vorschau (andere Seiten bleiben, wie sie sind)."""
        merker.zuletzt_merken("zuletzt_modelle", f"{self.kontext.projekt}/{bereich}/{modell}")
        if self.aktuelle_ansicht() == "abnahme":
            self.seiten["abnahme"].waehle(bereich, modell)

    def _baum_doppelt(self, bereich, modell, version):
        """Baum-Doppelklick in „Entscheiden“: das Modell in 3D öffnen."""
        if self.aktuelle_ansicht() == "abnahme" and version is not None:
            self.seiten["abnahme"].waehle(bereich, modell)
            self.kontext.waehle(bereich, modell, version)
            self.zeige("ansicht")

    def _badges(self):
        k = self.kontext
        a = kern.wert("auftraege.liste", k.projekt, standard=[]) if k.projekt else []
        self.nav["auftraege"].zahl = sum(1 for x in a if x.get("status") in ("eingang", "freigegeben", "zurueck"))
        self.nav["abnahme"].zahl = len(wartende_versionen(k))
        self.nav["chat"].zahl = self.chat_ungelesen()
        for b in self.nav.values():
            b.update()

    # ---------- Werkstatt-Chat ----------
    def _chat_einrichten(self):
        """Übernahme alter Auftragsverläufe (einmal je Projekt), Zeitgeber für neue Nachrichten, Nachbessern → Leiste."""
        def uebernahme():
            ok, w = kern.rufe("chat.uebernahme_alle")
            if ok and any(w.values()):
                protokoll.log(f"Chat: Verlauf übernommen {w}")
        if self._autostart:                  # echter Start: im Hintergrund (bei vielen Aufträgen dauert es ein paar Sekunden)
            import threading
            threading.Thread(target=uebernahme, name="chat-uebernahme", daemon=True).start()
        else:
            uebernahme()
        self._chat_sig = None
        self._timer_chat = QTimer(self)
        self._timer_chat.setInterval(1500)
        self._timer_chat.timeout.connect(self.chat_pruefen)
        self._timer_chat.start()
        self.kontext.projekt_geaendert.connect(lambda _p: self._chat_projekt())
        self.kontext.auswahl_geaendert.connect(lambda: self.chat_leiste.aktualisieren() if self.chat_leiste.isVisible() else None)
        self.kontext.chat_gesendet.connect(self._chat_gesendet)
        self.pille_mcp.mousePressEvent = lambda e: self.zeige("einstellungen")
        self.pille_mcp.setCursor(Qt.PointingHandCursor)
        self.chat_pruefen()

    def _chat_projekt(self):
        if self.kontext.projekt and kern.wert("chat.uebernahme_noetig", self.kontext.projekt, standard=False):
            kern.rufe("chat.uebernahme", self.kontext.projekt)
        self._chat_sig = None
        self.chat_pruefen()

    def chat_ungelesen(self) -> int:
        p = self.kontext.projekt or None
        n = kern.wert("chat.ungelesen", p, standard=0) or 0
        return n + ((kern.wert("chat.ungelesen", None, standard=0) or 0) if p else 0)

    def chat_pruefen(self):
        """Alle 1,5 s: Hat sich eine Chat-Datei geändert (App oder MCP)? Nur dann neu lesen. Dazu der KI-Status oben."""
        sig = []
        for p in {self.kontext.projekt or None, None}:
            try:
                st = kern.wert("chat.pfad", p, standard=None)
                st = st.stat() if st is not None and st.exists() else None
                sig.append((p, st.st_size, st.st_mtime_ns) if st else (p, None))
                g = kern.wert("chat.chat_dir", p, standard=None)
                for datei in ("chat_gelesen.json", "chat_ki_gelesen.json"):    # UI13: auch „von KI abgeholt“
                    gs = (g / datei).stat() if g is not None and (g / datei).exists() else None
                    sig.append((datei, gs.st_mtime_ns if gs else None))
            except OSError:
                sig.append((p, None))
        st = kern.wert("ki_verbindung.status", standard=None)
        if st:
            self.pille_mcp.setze(("KI: " + st["kurz"]) if st["verbunden"] else "KI: keine verbunden", "ok" if st["verbunden"] else "dim")
            self.pille_mcp.setToolTip(st["text"] + "\nKlick: Einstellungen → KI-Verbindung")
        self.chat_leiste.hoer_zeigen()                # UI13: hört eine KI zu? (auch eingeklappt als Punkt)
        if hasattr(self, "schwebechat"):              # CH1: Hör-Punkt am runden Knopf; Knopf weicht neuen Knöpfen aus
            self.schwebechat.knopf_hoeren(self.chat_leiste.hoer_stufe)
        sig.append(("minute", int(time.time() // 60)))   # Hinweis „noch nicht abgeholt“ nach 2 min ohne neue Datei
        if self.chat_leiste.isVisible():          # in „Entscheiden“ wechselt die Auswahl ohne Signal: mit vergleichen
            sig.append(("ziel", self.chat_ziel()))
        sig = tuple(sorted(sig, key=str))
        if sig == self._chat_sig:
            return
        self._chat_sig = sig
        self._badges()
        self.seiten["chat"].aktualisieren()
        if self.chat_leiste.isVisible():
            self.chat_leiste.aktualisieren()
        if hasattr(self, "schwebechat"):
            self.schwebechat.aktualisieren(self.chat_ungelesen())

    def chat_ziel(self) -> tuple | None:
        """(Bereich, Modell, Version) für die Chat-Leiste: in „Entscheiden“ die gewählte Kachel, sonst die Auswahl."""
        k = self.kontext
        if self.aktuelle_ansicht() == "abnahme":
            g = getattr(self.seiten["abnahme"], "_gewaehlt", None)
            if g:
                return (g[0], g[1], None)
        if getattr(self, "welt", "3d") == "ton":       # AU1: in der Ton-Welt das gezeigte Ton-Objekt („ton:<id>“)
            d = self.seiten.get("ton_detail")
            return ("ton", "ton:" + d.tid, d.version) if d is not None and d.tid else None
        return (k.bereich, k.modell, k.version) if k.modell else None

    def _chat_gesendet(self, bezug: dict):
        """Nach „Nachbessern“: Leiste aufklappen und beim geschickten Modell bleiben (nach dem Sprung zum nächsten)."""
        if bezug.get("modell"):
            QTimer.singleShot(0, lambda: self.chat_leiste.anheften(bezug.get("bereich", ""), bezug["modell"], bezug.get("version")))
        self._chat_sig = None
        QTimer.singleShot(0, self.chat_pruefen)

    def chat_modell_oeffnen(self, bezug: dict):
        """Klick aufs Schild „modell vN“: Modell (in dieser Version) in der 3D-Ansicht öffnen."""
        k = self.kontext
        if bezug.get("projekt") and bezug["projekt"] != k.projekt:
            k.setze_projekt(bezug["projekt"])
        mo = bezug.get("modell")
        if str(mo or "").startswith("ton:"):           # AU1: Schild eines Ton-Objekts → Ton-Detail
            self.ton_oeffnen(mo, bezug.get("version"))
            return
        treffer = [(b, m) for b, _bn, mid, m in k.modelle_flach() if mid == mo and (not bezug.get("bereich") or b == bezug["bereich"])]
        if not treffer:
            self._meldung(f"Das Modell „{mo}“ gibt es (in diesem Projekt) nicht mehr.")
            return
        b, m = treffer[0]
        vs = m.get("versionen") or []
        n = bezug.get("version") if bezug.get("version") in vs else (vs[-1] if vs else None)
        k.waehle(b, mo, n)
        self.zeige("ansicht" if n is not None else "werkstatt")
        s = self.seiten.get("ansicht") if n is not None else None
        if bezug.get("markierung") and s is not None and hasattr(s, "zu_markierung"):
            s.zu_markierung(bezug["markierung"])            # CL1: Wunsch aus dem Chat – an die Stelle, in seiner Pose

    # ---------- Befehlspalette, Kürzel, Tour, Erfolg ----------
    def _befehle(self) -> list[dict]:
        """Alles, was die Befehlspalette (Strg+K) findet: Seiten, Aktionen, Modelle des aktiven Projekts."""
        b = []
        for i, (key, sym, text) in enumerate(ANSICHTEN + [EINSTELLUNGEN]):
            b.append({"id": f"seite:{key}", "titel": text.replace("\n", " "), "unter": SEITEN_TEXT.get(key, ""), "symbol": sym,
                      "art": "Seite", "kuerzel": f"Strg+{i + 1}" if i < 7 else "", "aktion": lambda k=key: self.zeige(k),
                      "stichworte": {"ansicht": "3d modell drehen ergebnis", "abnahme": "abnehmen annehmen prüfen",
                                     "werkstatt": "bild kneten pinsel markieren", "auftraege": "tafel liste",
                                     "projekt": "ordner spiel godot neues projekt", "chat": "nachrichten ki fragen antworten",
                                     "einstellungen": "ki verbindung mcp claude codex startauftrag oberfläche schrift "
                                                      "zoom größe"}.get(key, "")})
        for i, (key, sym, text) in enumerate(TON_ANSICHTEN):          # AU1: Seiten der Ton-Welt
            b.append({"id": f"seite:{key}", "titel": "Ton: " + text.replace("\n", " "), "unter": SEITEN_TEXT.get(key, ""),
                      "symbol": sym, "art": "Seite", "kuerzel": "", "aktion": lambda k=key: self.zeige(k),
                      "stichworte": "ton sound audio geräusch stimme musik aufnahme mikrofon"})
        b.append({"id": "aktion:welt", "titel": "Welt wechseln: 3D ↔ Ton", "unter": "Zwischen „3D kneten“ und „Ton kneten“",
                  "symbol": "🔀", "art": "Aktion", "kuerzel": "",
                  "aktion": lambda: self.welt_setzen("3d" if self.welt == "ton" else "ton"), "stichworte": "ton 3d welt umschalten"})
        aktionen = [
            ("neues_modell", "🖼️", "Bild hineinholen – neues Modell", "Bild auswählen und daraus ein Modell kneten", "Strg+I",
             self._bild_holen, "import datei bild neu kneten"),
            ("neuer_auftrag", "➕", "Neuer Auftrag", "Auftrag mit Maßen und Anweisung anlegen", "",
             lambda: (self.zeige("auftraege"), self.seiten["auftraege"]._neu()),
             "auftrag anlegen ki"),
            ("neues_projekt", "📁", "Neues Projekt anlegen", "Für ein neues Spiel oder Vorhaben", "",
             lambda: (self.zeige("projekt"), self.seiten["projekt"].n_name.setFocus()), "projekt anlegen"),
            ("baum", "☰", "Projektbaum ein- oder ausblenden", "", "Strg+B",
             lambda: (self.b_baum.toggle(), self._baum_knopf(self.b_baum.isChecked())), "liste links"),
            ("erklaerungen", "💡", "Erklärungen ein/aus", "Ausführlichere Hilfe-Karten", "", self.erkl.toggle, "hilfe tooltip"),
            ("kuerzel", "⌨️", "Tastenkürzel anzeigen", "", "?", self.kuerzel_zeigen, "hilfe tasten"),
            ("zoom_plus", "🔍", "Schrift größer (Zoom +)", "Ganze Oberfläche eine Stufe größer", "Strg+Plus",
             lambda: self.zoom_schritt(1), "schriftgröße zoom vergrößern lesbar"),
            ("zoom_minus", "🔍", "Schrift kleiner (Zoom −)", "Ganze Oberfläche eine Stufe kleiner", "Strg+Minus",
             lambda: self.zoom_schritt(-1), "schriftgröße zoom verkleinern"),
            ("zoom_auto", "🔍", "Schriftgröße automatisch", "Zoom passend zum Bildschirm", "Strg+0",
             lambda: self.zoom_schritt(0), "schriftgröße zoom standard zurücksetzen"),
            ("tour", "🧭", "Einführung starten", "Kurze Tour durch das Programm", "", self.tour_starten, "hilfe tour anleitung"),
            ("feedback", "💬", "Feedback geben", "Lob, Fehler, Wünsche an die Entwickler", "", self.feedback, "fehler melden"),
            ("papierkorb", "🗑️", "Papierkorb öffnen", "Gelöschtes wiederherstellen oder endgültig leeren", "", self.papierkorb_zeigen,
             "löschen wiederherstellen"),
        ]
        for i_, sym, titel, unter, kz, fn, sw in aktionen:
            b.append({"id": f"aktion:{i_}", "titel": titel, "unter": unter, "symbol": sym, "art": "Aktion", "kuerzel": kz,
                      "aktion": fn, "stichworte": sw})
        k = self.kontext
        for bid, bname, mid, m in k.modelle_flach():
            schl = f"{k.projekt}/{bid}/{mid}"
            n = (m.get("versionen") or [None])[-1]
            fav = merker.ist_favorit(schl)
            b.append({"id": f"modell:{schl}", "titel": m.get("name", mid), "unter": f"{bname} · {m.get('status', '')}" + (f" · v{n}" if n else ""),
                      "symbol": "🧊", "art": "Modell in 3D", "favorit": fav, "stichworte": f"modell {bname}",
                      "aktion": lambda bi=bid, mi=mid, nn=n: (self.kontext.waehle(bi, mi, nn), self.zeige("ansicht" if nn else "werkstatt"))})
            b.append({"id": f"werkstatt:{schl}", "titel": f"{m.get('name', mid)} bearbeiten", "unter": f"In der Werkstatt öffnen · {bname}",
                      "symbol": "🖐️", "art": "Modell", "stichworte": f"werkstatt bild {bname}",
                      "aktion": lambda bi=bid, mi=mid, nn=n: (self.kontext.waehle(bi, mi, nn), self.zeige("werkstatt"))})
            b.append({"id": f"fav:{schl}", "titel": f"{m.get('name', mid)} {'nicht mehr ' if fav else ''}als Liebling merken",
                      "unter": "Lieblinge stehen in Strg+K ganz oben", "symbol": "★" if not fav else "☆", "art": "Liebling",
                      "stichworte": "favorit stern", "aktion": lambda s_=schl, nm=m.get("name", mid): self._favorit(s_, nm)})
        return b

    def _favorit(self, schl: str, name: str):
        an = merker.favorit_umschalten(schl)
        self._meldung(f"„{name}“ ist jetzt ein Liebling – steht in Strg+K oben." if an else f"„{name}“ ist kein Liebling mehr.", art="info")

    def befehle_oeffnen(self, text: str = ""):
        self.kuerzel_ansicht.schliessen()
        self.palette.oeffnen(text)

    def kuerzel_zeigen(self):
        if self.kuerzel_ansicht.isVisible():
            self.kuerzel_ansicht.schliessen()
        else:
            self.kuerzel_ansicht.oeffnen()
            self.kuerzel_ansicht.setFocus()

    def tour_starten(self):
        schritte = [
            (None, "Willkommen in deinem Knetlabor!", "Hier wird aus einem Bild ein 3D-Modell für dein Spiel. "
                                                      "Fünf kurze Schritte – dann weißt du, wo alles ist."),
            (self.navleiste, "Links: deine Seiten", "Von oben nach unten: Aufträge, Werkstatt, 3D-Ansicht, Entscheiden, "
                                                    "Projekt, Bibliothek, Wissen. Der orange Tropfen zeigt, wo du bist."),
            (self.stapel, "In der Mitte wird gearbeitet", "Zieh ein Bild irgendwo ins Fenster – daraus knetet das Programm "
                                                          "ein Modell. Wünsche schreibst oder sprichst du einfach dazu."),
            (self.b_suche, "Alles finden mit Strg+K", "Tipp los, was du willst: „3D“, den Namen eines Modells, „neuer Auftrag“. "
                                                      "Enter – schon passiert es."),
            (self.fuss, "Unten: was gerade läuft", "Hier siehst du beim Kneten jede Stufe und wie lange es noch dauert. "
                                                   "Meldungen erscheinen kurz unten rechts."),
        ]
        self.tour = Tour(self.centralWidget(), schritte)
        self.tour.oeffnen()

    def feiern(self, text: str = "✓ Abgenommen – Paket liegt bereit", mitte: QPointF | None = None):
        """Kurzer Erfolgs-Moment (Konfetti + Leuchtring + lesbares Schild), z. B. nach dem Abnehmen.
        Liegt als eigenes Fenster über allem, auch über der 3D-Ansicht (AB1)."""
        self.konfetti.feuern(mitte, text)

    def papierkorb_zeigen(self):
        try:
            from app.ui.papierkorb import PapierkorbDialog
        except ImportError:
            self._meldung("Den Papierkorb gibt es in dieser Fassung noch nicht.", art="warn")
            return
        PapierkorbDialog(self, self.kontext).exec()

    # ---------- Projekte ----------
    def _projekte_laden(self, erste=False):
        projekte = kern.wert("projekte.liste", standard=[])
        self.combo.blockSignals(True)
        self.combo.clear()
        for p in projekte:
            self.combo.addItem(f"{p['name']} ({p['engine']})", p["id"])
        self.combo.addItem("+ Neues Projekt …", "+neu")
        self.combo.blockSignals(False)
        if erste:
            if projekte:
                self.kontext.setze_projekt(projekte[0]["id"])
            # Startansicht: Gibt es schon Projekte, geht es dort weiter, wo gearbeitet wird (Aufträge).
            # Nur ein ganz leeres Programm startet mit dem Schnellstart „Bild hinein – Modell heraus“.
            self.zeige("auftraege" if projekte else "werkstatt")
        self._combo_setze(self.kontext.projekt)
        self._badges()

    def _combo_setze(self, pid):
        if pid and self.combo.findData(pid) < 0 and not getattr(self, "_neu_laden", False):
            self._neu_laden = True          # Projekt neu angelegt: Liste einmal neu lesen
            try:
                self._projekte_laden()
            finally:
                self._neu_laden = False
            return
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(self.combo.findData(pid) if pid else -1)
        self.combo.blockSignals(False)

    def _combo_gewaehlt(self, i):
        d = self.combo.itemData(i)
        if d == "+neu":
            self.zeige("projekt")
            self._combo_setze(self.kontext.projekt)
            self.seiten["projekt"].n_name.setFocus()
        else:
            self.kontext.setze_projekt(d)
            self.kontext.aktualisieren()

    def aktualisiere_projektliste(self):
        self._projekte_laden()

    # ---------- Dialoge ----------
    def importieren(self, pfade, bereich="", modell=""):
        if not pfade:
            return
        dlg = ImportDialog(self, self.kontext, [str(p) for p in pfade], bereich, modell)
        dlg.exec()
        self._projekte_laden()

    def _bild_holen(self):
        from PySide6.QtWidgets import QFileDialog
        pf, _ = QFileDialog.getOpenFileNames(self, "Bild oder 3D-Datei wählen", str(Path.home()),
                                             "Bilder und 3D (*.png *.jpg *.jpeg *.webp *.stl *.obj *.glb *.gltf *.blend);;Alle Dateien (*)")
        if pf:
            self.importieren(pf, self.kontext.bereich, self.kontext.modell)

    def feedback(self):
        FeedbackDialog(self, self.kontext).exec()

    def _meldungs_anker(self) -> list:
        """Wo Kurzmeldungen hinkommen (Koordinaten im Zentral-Widget), beste zuerst: die Titelzeile der aktuellen Ansicht,
        dann die freie Mitte der Kopfleiste; zuletzt als Rückfall der Bereich der Ansicht (dort oben mittig)."""
        w = self.centralWidget()
        aus = []
        seite = self.stapel.currentWidget() if hasattr(self, "stapel") else None
        zeile = getattr(seite, "meldungs_zeile", None)
        z = zeile() if callable(zeile) else None
        if z:
            bezug, r = z
            r = QRect(bezug.mapTo(w, r.topLeft()), r.size()) if bezug.isVisible() and not r.isEmpty() else QRect()
            sr = QRect(seite.mapTo(w, QPoint(0, 0)), seite.size())
            if not r.isEmpty() and sr.contains(r.center()):              # z. B. weggescrollt: nicht nehmen
                aus.append(r)
        if hasattr(self, "_kopf") and self._kopf.isVisible():
            k = self._kopf
            links = self.b_suche.mapTo(w, QPoint(self.b_suche.width(), 0)).x() if self.b_suche.isVisible() else k.mapTo(w, QPoint(0, 0)).x()
            rechte = [x.mapTo(w, QPoint(0, 0)).x() for x in (self.pille_gpu, self.pille_mcp, self.nacht, self.b_feedback,
                                                             self.b_hilfe, self.erkl) if x.isVisible()]
            rechts = min(rechte) if rechte else k.mapTo(w, QPoint(k.width(), 0)).x()
            oben = k.mapTo(w, QPoint(0, 0)).y()
            if rechts > links:
                aus.append(QRect(links, oben, rechts - links, k.height()))
        if seite is not None and seite.isVisible():
            aus.append(("bereich", QRect(seite.mapTo(w, QPoint(0, 0)), seite.size())))
        return aus

    def _meldung(self, text: str, art: str | None = None, knopf=None):
        """Kurzmeldung: erscheint oben mittig in der Titelzeile der Ansicht (und steht im Protokoll)."""
        self.f_meldung.setText(text)
        self._meldung_timer.start(12000)
        protokoll.log(text)
        if text:
            self.toasts.zeige(text, art or art_aus_text(text), knopf=knopf)

    def melde(self, text: str, art: str | None = None, knopf=None):
        self._meldung(text, art, knopf)

    # ---------- Ziehen auf das ganze Fenster ----------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            n = len(e.mimeData().urls())
            if getattr(self, "welt", "3d") == "ton":       # AU1
                self.ablage_ebene.zeigen("Loslassen – Musik übernehmen" if self.aktuelle_ansicht() == "ton_musik"
                                         else "Loslassen – daraus wird ein neuer Ton")
            elif self._offene_werkbank() is not None:
                self.ablage_ebene.zeigen(f"Loslassen – kommt in die Eingaben von „{self.kontext.modell}“")
            else:
                self.ablage_ebene.zeigen("Loslassen – daraus wird ein neues Modell" if n == 1 else f"Loslassen – {n} Dateien übernehmen")

    def dragLeaveEvent(self, e):
        self.ablage_ebene.verstecken()

    def dropEvent(self, e):
        self.ablage_ebene.verstecken()
        pf = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        wb = self._offene_werkbank()
        if pf and getattr(self, "welt", "3d") == "ton":   # AU1: Tondateien in die Ton-Welt
            ziel = self.seiten["ton_musik" if self.aktuelle_ansicht() == "ton_musik" else "ton_uebersicht"]
            ziel.ablegen(pf)
        elif pf and wb is not None:
            wb.ablegen(pf)                       # Werkstatt mit Modell: Anhänge direkt übernehmen, eigene Bilder in die Eingaben
        elif pf:
            self.importieren(pf, self.kontext.bereich, self.kontext.modell)

    def _offene_werkbank(self):
        """Die Werkbank, falls gerade die Werkstatt mit einem Modell zu sehen ist (sonst None)."""
        w = getattr(self, "seiten", {}).get("werkstatt")
        if w is None or self.aktuelle_ansicht() != "werkstatt" or not (self.kontext.projekt and self.kontext.modell):
            return None
        return getattr(w, "werkbank", None)

    # ---------- Beenden ----------
    def closeEvent(self, e):
        """Fenster zu = Programm zu. Läuft noch etwas oder ist der Nachtbetrieb an, fragt das Programm:
        abbrechen, fertig machen (mit Nachtbetrieb: im Hintergrund warten, dann Rechner aus) oder zurück."""
        from app import beenden
        ws = self.kontext.warteschlange
        if not getattr(self, "_jetzt_beenden", False):
            aktiv = beenden.aktive_jobs(ws)
            nacht = self._nacht_wartet_auf()
            if aktiv or nacht is not None:
                wahl = beenden.frage_beim_schliessen(self, aktiv, nacht)
                if wahl == beenden.ZURUECK:
                    e.ignore()
                    return
                if wahl == beenden.FERTIG:
                    e.ignore()
                    self._fertig_machen()
                    return
                if nacht is not None and getattr(self, "nachtbetrieb", None) is not None:
                    self.nachtbetrieb.setze(False, "beim Beenden: „Rechner bleibt an“ gewählt")
                if aktiv:
                    self._meldung("Breche ab …", "warn")
                    beenden.abbrechen_und_warten(ws)
        self._aufraeumen()
        super().closeEvent(e)

    def _aufraeumen(self):
        for t in (self._timer_abholen, self._timer_status, getattr(self, "_timer_fertig", None)):
            if t is not None:
                t.stop()
        if getattr(self, "nachtbetrieb", None) is not None:
            self.nachtbetrieb.stoppen()
        ws = self.kontext.warteschlange
        if ws is not None and hasattr(ws, "beenden"):
            try:
                ws.beenden()                      # stoppt den Arbeiter und ComfyUI – nur, wenn wir es gestartet haben
            except Exception:
                pass
        tray = getattr(self, "_tray", None)
        if tray is not None:
            tray.hide()

    def _nacht_wartet_auf(self, frisch: bool = True) -> str | None:
        """None = Nachtbetrieb aus; sonst worauf er noch wartet („wartet auf: …“, leer = noch nicht geprüft).
        ``frisch=False`` nimmt die letzte Prüfung des Nachtbetriebs (alle 30 s) statt neu zu prüfen."""
        nb = getattr(self, "nachtbetrieb", None)
        if nb is None or not nb.ist_an():
            return None
        try:
            return str((nb._stand() if frisch else nb.letzte or {}).get("text") or "")
        except Exception:  # noqa: BLE001
            return ""

    def _fertig_machen(self):
        """„Fertig machen, dann beenden“: Fenster weg, Arbeit läuft weiter, danach beendet sich das Programm selbst.
        Mit Nachtbetrieb läuft das Programm nach dem letzten Job unsichtbar weiter, bis auch Freigaben und
        Wach-Sperren fertig sind; dann übernimmt der Nachtbetrieb (Countdown mit „Nicht ausschalten“, Ausschalten).
        Ein neuer Programmstart holt das Fenster zurück (kein zweiter Wächter)."""
        from PySide6.QtWidgets import QMenu, QSystemTrayIcon
        nacht = self._nacht_wartet_auf() is not None
        QApplication.instance().setQuitOnLastWindowClosed(False)
        self._tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = QSystemTrayIcon(self.windowIcon(), self)
            m = QMenu()
            m.addAction("Fenster wieder zeigen").triggered.connect(self.nach_vorn)
            if nacht:
                m.addAction("Nachtbetrieb aus (Rechner bleibt an)").triggered.connect(
                    lambda: self.nachtbetrieb.setze(False, "im Systembereich ausgeschaltet"))
            m.addAction("Jetzt abbrechen & beenden").triggered.connect(self._jetzt_abbrechen)
            self._tray_menue = m
            self._tray.setContextMenu(m)
            self._tray.activated.connect(lambda *_: self.nach_vorn())
            self._tray.show()
            if nacht:
                self._tray.showMessage("Nachtbetrieb ist an",
                                       "Knet-O-MatI arbeitet im Hintergrund weiter. Wenn alles fertig ist, "
                                       "geht der Rechner aus (vorher 2 Minuten Countdown mit „Nicht ausschalten“).",
                                       QSystemTrayIcon.Information, 10000)
            else:
                self._tray.showMessage("Knet-O-MatI macht noch fertig",
                                       "Nach dem letzten Auftrag beendet sich das Programm selbst.",
                                       QSystemTrayIcon.Information, 6000)
            self.hide()
        else:
            self.showMinimized()              # ohne Systembereich: klein in der Leiste, Titel zeigt den Fortschritt
        self._timer_fertig = QTimer(self)
        self._timer_fertig.setInterval(1500)
        self._timer_fertig.timeout.connect(self._fertig_pruefen)
        self._timer_fertig.start()
        self._fertig_pruefen()

    def _fertig_pruefen(self):
        from app import beenden
        aktiv = beenden.aktive_jobs(self.kontext.warteschlange)
        nacht = self._nacht_wartet_auf(frisch=False)
        if not aktiv and nacht is not None:                # Nachtbetrieb übernimmt: warten, Countdown, Ausschalten
            text = f"Nachtbetrieb {nacht or 'prüft …'} – danach geht der Rechner aus"
            self.setWindowTitle(f"Knet-O-MatI – {text}")
            if getattr(self, "_tray", None) is not None:
                self._tray.setToolTip(text)
            return
        if not aktiv:
            self._timer_fertig.stop()
            self._jetzt_beenden = True
            self.setWindowTitle("Knet-O-MatI")
            self.close()
            QApplication.instance().quit()
            return
        laeuft = next((j for j in aktiv if j.get("status") != "wartend"), aktiv[0])
        text = f"Macht noch fertig: {job_titel(laeuft)} – {int(100 * float(laeuft.get('anteil') or 0))} %, noch {len(aktiv)}"
        self.setWindowTitle(f"Knet-O-MatI – {text}")
        if getattr(self, "_tray", None) is not None:
            self._tray.setToolTip(text)

    def _jetzt_abbrechen(self):
        from app import beenden
        beenden.abbrechen_und_warten(self.kontext.warteschlange)
        self._jetzt_beenden = True
        self.close()
        QApplication.instance().quit()

    def nach_vorn(self):
        """Zweiter Programmstart oder Klick im Systembereich: dieses Fenster nach vorn holen."""
        if getattr(self, "_timer_fertig", None) is not None and self._timer_fertig.isActive():
            self._timer_fertig.stop()          # „Fertig machen“ ist vorbei, das Fenster bleibt wieder offen
            QApplication.instance().setQuitOnLastWindowClosed(True)
            self.setWindowTitle("Knet-O-MatI")
            if getattr(self, "_tray", None) is not None:
                self._tray.hide()
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
