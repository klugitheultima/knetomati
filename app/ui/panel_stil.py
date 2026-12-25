"""Gemeinsame Bausteine für Seitenpanels und Karten im Cyberpunk-Stil (organische Formen, Glow, Orange nur für Hauptaktionen).

Wird von 3D-Ansicht („Ergebnis ansehen & entscheiden“), „Entscheiden“, Aufträge und Projekt genutzt.
Farben kommen ausschließlich aus ``app.theme``.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from app.theme import FARBEN, GROESSE, etikett_stil
from app.ui.bausteine import knopf, label, rahmen
from app.ui.deko import CYAN, MAGENTA, ORANGE, alpha, glow, organisch


# ---------------------------------------------------------------------------------------------- kleine Helfer
def _lokal(w: QWidget, css: str):
    w.setStyleSheet(css)


def trennlinie() -> QWidget:
    """Dünne Leuchtlinie (Cyan -> Magenta) zwischen Abschnitten."""
    w = _Linie()
    w.setFixedHeight(3)
    return w


class _Linie(QWidget):
    def paintEvent(self, _):
        p = QPainter(self)
        g = QLinearGradient(0, 0, self.width(), 0)
        g.setColorAt(0, alpha(CYAN, 0.0))
        g.setColorAt(0.25, alpha(CYAN, 0.35))
        g.setColorAt(0.75, alpha(MAGENTA, 0.30))
        g.setColorAt(1, alpha(MAGENTA, 0.0))
        p.fillRect(0, 1, self.width(), 1, g)


class _Nummer(QWidget):
    """Orange Sechseck-Plakette mit Ziffer (wie die Markierungen am Modell)."""

    def __init__(self, text: str):
        super().__init__()
        self.text = text
        self.setFixedSize(28, 28)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1.5, 1.5, 25, 25)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor("#ffa648"))
        g.setColorAt(1, QColor("#ff6a1e"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPath(organisch(r, 9, 3, 9, 3))
        p.setPen(QColor(FARBEN["auf_akzent"]))
        f = p.font()
        f.setBold(True)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, self.text)


class Abschnitt(QWidget):
    """Abschnitt eines Seitenpanels: Nummer, Titel, eine Erklärzeile, dann der Inhalt (``self.inhalt``)."""

    def __init__(self, nr: str, titel: str, erklaerung: str = ""):
        super().__init__()
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(6)
        kopf = QHBoxLayout()
        kopf.setSpacing(8)
        if nr:
            kopf.addWidget(_Nummer(nr), 0, Qt.AlignTop)
        sp = QVBoxLayout()
        sp.setSpacing(1)
        self.titel = label(titel, "abschnitt")
        self.titel.setStyleSheet("margin-top: 0px;")
        sp.addWidget(self.titel)
        self.erklaerung = label(erklaerung, "unterzeile", wort=True)
        self.erklaerung.setVisible(bool(erklaerung))
        sp.addWidget(self.erklaerung)
        kopf.addLayout(sp, 1)
        l.addLayout(kopf)
        self.inhalt = QVBoxLayout()
        self.inhalt.setSpacing(6)
        self.inhalt.setContentsMargins(0, 2, 0, 0)
        l.addLayout(self.inhalt)

    def add(self, w):
        if isinstance(w, QWidget):
            self.inhalt.addWidget(w)
        else:
            self.inhalt.addLayout(w)
        return w


class _FaltKopf(QAbstractButton):
    """Klickbare Kopfzeile eines einklappbaren Abschnitts: Nummer, Titel, kurze Zusammenfassung, Pfeil."""

    def __init__(self, nr: str, titel: str):
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        l = QHBoxLayout(self)
        l.setContentsMargins(2, 4, 8, 4)
        l.setSpacing(8)
        if nr:
            l.addWidget(self._durch(_Nummer(nr)), 0, Qt.AlignVCenter)
        self.titel = self._durch(label(titel, "abschnitt"))
        self.titel.setStyleSheet("margin-top: 0px;")
        l.addWidget(self.titel)
        self.summe = self._durch(label("", "klein"))
        self.summe.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.summe.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)     # lange Kurztexte schneiden ab statt das Panel zu weiten
        l.addWidget(self.summe, 1)
        self.pfeil = self._durch(label("▾", "dim"))
        l.addWidget(self.pfeil)
        self.toggled.connect(lambda an: self.pfeil.setText("▾" if an else "▸"))

    @staticmethod
    def _durch(w):
        w.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        return w

    def sizeHint(self):
        return QSize(100, 34)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse():
            p.fillPath(organisch(QRectF(self.rect()).adjusted(0, 1, 0, -1), 10, 3, 10, 3), alpha(CYAN, 0.08))
        p.setPen(QPen(alpha(CYAN, 0.35 if self.underMouse() else 0.16), 1))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)


class FaltAbschnitt(QWidget):
    """Nummerierter, einklappbarer Abschnitt eines Seitenpanels. ``add()`` füllt den Inhalt, ``setze_zusammenfassung()``
    zeigt rechts in der Kopfzeile einen Kurztext (auch wenn zugeklappt)."""

    def __init__(self, nr: str, titel: str, erklaerung: str = "", offen=True):
        super().__init__()
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(4)
        self.kopf = _FaltKopf(nr, titel)
        self.titel = self.kopf.titel
        l.addWidget(self.kopf)
        self.rumpf = QWidget()
        rl = QVBoxLayout(self.rumpf)
        rl.setContentsMargins(0, 2, 0, 4)
        rl.setSpacing(6)
        self.erklaerung = label(erklaerung, "unterzeile", wort=True)
        self.erklaerung.setVisible(bool(erklaerung))
        rl.addWidget(self.erklaerung)
        self.inhalt = QVBoxLayout()
        self.inhalt.setSpacing(6)
        self.inhalt.setContentsMargins(0, 0, 0, 0)
        rl.addLayout(self.inhalt)
        l.addWidget(self.rumpf)
        self.kopf.toggled.connect(self.rumpf.setVisible)
        self.kopf.setChecked(offen)
        self.rumpf.setVisible(offen)

    def add(self, w):
        if isinstance(w, QWidget):
            self.inhalt.addWidget(w)
        else:
            self.inhalt.addLayout(w)
        return w

    def setze_zusammenfassung(self, text: str):
        self.kopf.summe.setText(text)

    def ist_offen(self) -> bool:
        return self.kopf.isChecked()

    def setze_offen(self, an: bool):
        self.kopf.setChecked(an)


class Einklappbar(QWidget):
    """Kopfzeile mit Pfeil; ein Klick klappt den Inhalt (``self.inhalt``) auf oder zu. Standardmäßig zu."""

    def __init__(self, titel: str, offen=False):
        super().__init__()
        self._titel = titel
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(6)
        self.kopf = QPushButton()
        self.kopf.setProperty("rolle", "falter")
        self.kopf.setCheckable(True)
        self.kopf.setCursor(Qt.PointingHandCursor)
        self.kopf.toggled.connect(self._umschalten)
        l.addWidget(self.kopf)
        self.rumpf = QWidget()
        self.inhalt = QVBoxLayout(self.rumpf)
        self.inhalt.setContentsMargins(0, 0, 0, 0)
        self.inhalt.setSpacing(6)
        l.addWidget(self.rumpf)
        self.kopf.setChecked(offen)
        self._umschalten(offen)

    def _umschalten(self, an: bool):
        self.kopf.setText(("▾  " if an else "▸  ") + self._titel)
        self.rumpf.setVisible(an)

    def add(self, w):
        self.inhalt.addWidget(w) if isinstance(w, QWidget) else self.inhalt.addLayout(w)
        return w

    def ist_offen(self) -> bool:
        return self.kopf.isChecked()

    def setze_offen(self, an: bool):
        self.kopf.setChecked(an)


def leeren(layout):
    """Entfernt alle Widgets/Unterlayouts aus einem Layout."""
    while layout.count():
        it = layout.takeAt(0)
        if it.widget():
            it.widget().hide()            # sofort weg – deleteLater greift erst später
            it.widget().deleteLater()
        elif it.layout():
            leeren(it.layout())


class SeitenPanel(QWidget):
    """Organisches Seitenpanel: oben scrollbarer Bereich (``self.mitte``), unten fest angeheftet (``self.unten``)."""

    def __init__(self, breite=340):
        super().__init__()
        self.setFixedWidth(breite)
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        self.flaeche = rahmen("seiter", "v", 0, (4, 12, 4, 12))
        aussen.addWidget(self.flaeche)
        fl = self.flaeche.layout()
        self.kopf = QVBoxLayout()
        self.kopf.setContentsMargins(10, 4, 6, 6)
        fl.addLayout(self.kopf)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        self.mitte = QVBoxLayout(inner)
        self.mitte.setContentsMargins(10, 4, 8, 8)
        self.mitte.setSpacing(12)
        self.scroll.setWidget(inner)
        fl.addWidget(self.scroll, 1)
        self.unten = QVBoxLayout()
        self.unten.setContentsMargins(10, 4, 6, 4)
        self.unten.setSpacing(6)
        fl.addLayout(self.unten)


# ---------------------------------------------------------------------------------------------- Knöpfe
class _FlaechenKnopf(QAbstractButton):
    """Basis: Knopf mit eigener organischer Fläche; Inhalt sind Labels in einem Layout."""

    ECKEN = (12, 4, 12, 4)
    doppelt = Signal()                 # Doppelklick (der Einzelklick davor kommt als ``clicked`` wie immer)

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._unter = False
        self.gewaehlt = False

    def setze_gewaehlt(self, an: bool):
        """Hebt die Fläche als ausgewählt hervor (orange Rahmen)."""
        if an != self.gewaehlt:
            self.gewaehlt = an
            self.update()

    def mouseDoubleClickEvent(self, e):
        self._unter = False
        self.update()
        e.accept()
        self.doppelt.emit()

    def _durchlaessig(self, w: QWidget):
        w.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        return w

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        self._unter = True
        self.update()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._unter = False
        self.update()
        super().mouseReleaseEvent(e)

    def hasHeightForWidth(self):
        return self.layout() is not None and self.layout().hasHeightForWidth()

    def heightForWidth(self, w):
        return self.layout().heightForWidth(w) if self.layout() else -1


class AktionsKnopf(_FlaechenKnopf):
    """Zeile mit Symbol, fettem Titel und einer Erklärzeile. Ausgegraut mit „kommt später“ möglich."""

    def __init__(self, symbol: str, titel: str, erklaerung: str, klick=None, spaeter=False):
        super().__init__()
        self.spaeter = spaeter
        l = QHBoxLayout(self)
        l.setContentsMargins(11, 8, 12, 8)
        l.setSpacing(9)
        self.symbol = self._durchlaessig(QLabel(symbol))
        self.symbol.setFixedWidth(24)
        self.symbol.setAlignment(Qt.AlignCenter | Qt.AlignTop)
        self.symbol.setStyleSheet("font-size: 19px;")
        l.addWidget(self.symbol, 0, Qt.AlignTop)
        sp = QVBoxLayout()
        sp.setSpacing(1)
        kopf = QHBoxLayout()
        kopf.setSpacing(6)
        self.titel = self._durchlaessig(label(titel, "fett", wort=True))
        kopf.addWidget(self.titel, 1)
        if spaeter:
            tag = self._durchlaessig(label("kommt später", "etikett"))
            kopf.addWidget(tag, 0, Qt.AlignTop)
        sp.addLayout(kopf)
        self.text = self._durchlaessig(label(erklaerung, "unterzeile_aus" if spaeter else "unterzeile", wort=True))
        sp.addWidget(self.text)
        l.addLayout(sp, 1)
        if spaeter:
            self.setEnabled(False)
            self.setCursor(Qt.ForbiddenCursor)
            self.titel.setStyleSheet(f"color: {FARBEN['aus']}; font-weight: 700;")
            self.symbol.setStyleSheet(f"font-size: 19px; color: {FARBEN['aus']};")
        if klick:
            self.clicked.connect(klick)

    def setze_text(self, titel=None, erklaerung=None):
        if titel is not None:
            self.titel.setText(titel)
        if erklaerung is not None:
            self.text.setText(erklaerung)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pfad = organisch(r, *self.ECKEN)
        an = self.isEnabled()
        hover = an and self.underMouse()
        if an:
            p.fillPath(pfad, alpha(CYAN, 0.18) if self._unter else (alpha(CYAN, 0.11) if hover else QColor(48, 36, 88, 190)))
            p.setPen(QPen(QColor(FARBEN["cyan"]) if hover else QColor("#54448f"), 1.2))
        else:
            p.fillPath(pfad, QColor(23, 18, 51, 70))
            pen = QPen(QColor("#3a3470"), 1)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(pfad)


class GrosserKnopf(_FlaechenKnopf):
    """Große Entscheidungsfläche mit Titel und Unterzeile. ton: "primaer" (orange), "neutral" (cyan), "gefahr" (magenta)."""

    ECKEN = (18, 5, 18, 5)

    def __init__(self, titel: str, unter: str, ton="neutral", klick=None):
        super().__init__()
        self.ton = ton
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 8, 12, 9)
        l.setSpacing(0)
        self.titel = self._durchlaessig(label(titel, None, wort=True))
        self.untertext = self._durchlaessig(label(unter, None, wort=True))
        if ton == "primaer":
            fg, fg2 = FARBEN["auf_akzent"], "#3a1c04"
        else:
            fg, fg2 = "#ffffff", FARBEN["dim"]
        self.titel.setStyleSheet(f"font-size: {GROESSE['gross' if ton == 'primaer' else 'text']}px; font-weight: 800; color: {fg};")
        self.untertext.setStyleSheet(f"font-size: {GROESSE['klein']}px; color: {fg2};")
        l.addWidget(self.titel)
        l.addWidget(self.untertext)
        self.untertext.setVisible(bool(unter))
        if ton == "primaer":
            self._glow = glow(self, ORANGE, 16, 0.45)
        if klick:
            self.clicked.connect(klick)

    def setze_text(self, titel: str, unter: str):
        self.titel.setText(titel)
        self.untertext.setText(unter)
        self.untertext.setVisible(bool(unter))

    def setEnabled(self, an: bool):
        super().setEnabled(an)
        if hasattr(self, "_glow"):
            self._glow.setEnabled(an)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pfad = organisch(r, *self.ECKEN)
        hover = self.isEnabled() and self.underMouse()
        if not self.isEnabled():
            p.fillPath(pfad, QColor(58, 52, 96, 90))
            pen = QPen(QColor("#4a4290"), 1)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawPath(pfad)
            return
        if self.ton == "primaer":
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor("#ffbd72" if hover else "#ffa648"))
            g.setColorAt(1, QColor("#ff8a3c" if hover else "#ff6a1e"))
            p.fillPath(pfad, g)
            p.setPen(QPen(QColor("#ffd2a0" if hover else "#ffb066"), 1.2))
        else:
            farbe = MAGENTA if self.ton == "gefahr" else CYAN
            p.fillPath(pfad, alpha(farbe, 0.20 if self._unter else (0.13 if hover else 0.06)))
            p.setPen(QPen(alpha(farbe, 0.95 if hover else 0.55), 1.3))
        p.setBrush(Qt.NoBrush)
        p.drawPath(pfad)


# ---------------------------------------------------------------------------------------------- Kacheln + Schublade (3D-Ansicht)
class HauptKachel(_FlaechenKnopf):
    """Große Bereichs-Kachel (rechte Spalte der 3D-Ansicht): Nummer, Titel, eine Kurzinfo (``setze_info``), Pfeil.
    Ein Klick öffnet die Schublade dieses Bereichs; die offene Kachel ist orange umrandet (``setze_gewaehlt``)."""

    ECKEN = (18, 6, 18, 6)

    def __init__(self, nr: str, titel: str, info: str = "", klick=None):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(78)
        l = QHBoxLayout(self)
        l.setContentsMargins(14, 12, 12, 12)
        l.setSpacing(12)
        self.nummer = self._durchlaessig(_Nummer(nr))
        l.addWidget(self.nummer, 0, Qt.AlignTop)
        sp = QVBoxLayout()
        sp.setSpacing(3)
        self.titel = self._durchlaessig(label(titel, None))
        self.titel.setStyleSheet(f"font-size: {GROESSE['gross'] - 1}px; font-weight: 800; color: #ffffff;")
        sp.addWidget(self.titel)
        self.info = self._durchlaessig(label(info, None))      # kurze Zeilen (mit \n getrennt), kein Umbruch – nichts wird abgeschnitten
        self.info.setStyleSheet(f"font-size: {GROESSE['basis']}px; color: {FARBEN['dim']};")
        sp.addWidget(self.info)
        l.addLayout(sp, 1)
        self.pfeil = self._durchlaessig(label("›", None))
        self.pfeil.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {FARBEN['dim']};")
        l.addWidget(self.pfeil, 0, Qt.AlignVCenter)
        if klick:
            self.clicked.connect(klick)

    def setze_info(self, text: str, ton: str | None = None):
        """Kurzinfo unter dem Titel; ton „warn“ färbt sie gelb (z. B. offene Hinweise)."""
        self.info.setText(text)
        farbe = FARBEN["warn"] if ton == "warn" else FARBEN["dim"]
        self.info.setStyleSheet(f"font-size: {GROESSE['basis']}px; color: {farbe};")

    def setze_gewaehlt(self, an: bool):
        super().setze_gewaehlt(an)
        self.pfeil.setText("‹" if an else "›")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pfad = organisch(r, *self.ECKEN)
        hover = self.isEnabled() and self.underMouse()
        if self.gewaehlt:
            p.fillPath(pfad, alpha(ORANGE, 0.16))
            p.setPen(QPen(QColor(FARBEN["accent"]), 2))
        else:
            p.fillPath(pfad, alpha(CYAN, 0.16) if self._unter else (alpha(CYAN, 0.10) if hover else QColor(48, 36, 88, 190)))
            p.setPen(QPen(QColor(FARBEN["cyan"]) if hover else QColor("#54448f"), 1.3))
        p.setBrush(Qt.NoBrush)
        p.drawPath(pfad)


class Schublade(QWidget):
    """Breite Bearbeitungs-Schublade neben der 3D-Bühne: Kopf (Nummer, großer Titel, Unterzeile, Schließen) und je Bereich
    eine eigene, scrollbare Seite. ``seite(schluessel, …)`` legt eine Seite an und gibt ihr Layout zurück."""

    geschlossen = Signal()

    def __init__(self):
        super().__init__()
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        self.flaeche = rahmen("seiter", "v", 0, (8, 14, 6, 14))
        aussen.addWidget(self.flaeche)
        fl = self.flaeche.layout()
        kopf = QHBoxLayout()
        kopf.setContentsMargins(14, 2, 10, 10)
        kopf.setSpacing(12)
        self.nummer = _Nummer("")
        kopf.addWidget(self.nummer, 0, Qt.AlignTop)
        sp = QVBoxLayout()
        sp.setSpacing(2)
        self.titel = label("", "h2")
        sp.addWidget(self.titel)
        self.unter = label("", "unterzeile", wort=True)
        sp.addWidget(self.unter)
        kopf.addLayout(sp, 1)
        self.b_zu = knopf("✕  Schließen", "leise", lambda: self.schliessen(),
                          ("Schließen", "Klappt die Schublade wieder zu. Die 3D-Ansicht wird wieder breit."))
        kopf.addWidget(self.b_zu, 0, Qt.AlignTop)
        fl.addLayout(kopf)
        fl.addWidget(trennlinie())
        from PySide6.QtWidgets import QStackedWidget
        self.stapel = QStackedWidget()
        fl.addWidget(self.stapel, 1)
        self._seiten: dict[str, tuple[QScrollArea, str, str, str]] = {}
        self.aktuell: str | None = None
        self.hide()

    def seite(self, schluessel: str, nr: str, titel: str, unter: str = "") -> QVBoxLayout:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(16, 14, 14, 16)
        lay.setSpacing(14)
        scroll.setWidget(inner)
        self.stapel.addWidget(scroll)
        self._seiten[schluessel] = (scroll, nr, titel, unter)
        return lay

    def scroll(self, schluessel: str | None = None) -> QScrollArea | None:
        e = self._seiten.get(schluessel or self.aktuell or "")
        return e[0] if e else None

    def zeige(self, schluessel: str):
        scroll, nr, titel, unter = self._seiten[schluessel]
        self.aktuell = schluessel
        self.nummer.text = nr
        self.nummer.update()
        self.titel.setText(titel)
        self.unter.setText(unter)
        self.unter.setVisible(bool(unter))
        self.stapel.setCurrentWidget(scroll)
        self.show()

    def schliessen(self):
        if self.aktuell is None and self.isHidden():
            return
        self.aktuell = None
        self.hide()
        self.geschlossen.emit()

    def ist_offen(self, schluessel: str | None = None) -> bool:
        return not self.isHidden() and (schluessel is None or self.aktuell == schluessel)


# ---------------------------------------------------------------------------------------------- Prüfliste
def ampel_zeile(ok, punkt: str, text: str = "") -> QWidget:
    """Eine Prüfpunkt-Zeile: farbiger Punkt (grün/gelb/rot), Name, bei Nicht-Grün die Erklärung."""
    farbe = FARBEN["ok"] if ok is True else (FARBEN["bad"] if ok is False else FARBEN["warn"])
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(0, 0, 0, 0)
    l.setSpacing(8)
    punktw = _Punkt(farbe)
    l.addWidget(punktw, 0, Qt.AlignTop)
    t = label(punkt, None, wort=True)
    t.setToolTip(text)
    sp = QVBoxLayout()
    sp.setSpacing(0)
    sp.addWidget(t)
    if ok is not True and text:
        sp.addWidget(label(text, "klein", wort=True))
    l.addLayout(sp, 1)
    return w


class _Punkt(QWidget):
    def __init__(self, farbe: str):
        super().__init__()
        self.farbe = QColor(farbe)
        self.setFixedSize(14, 18)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(7, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(alpha(self.farbe, 0.25))
        p.drawEllipse(c, 6, 6)
        p.setBrush(self.farbe)
        p.drawEllipse(c, 3.6, 3.6)


# ---------------------------------------------------------------------------------------------- Hinweiskarte
class Hinweiskarte(QFrame):
    """Freundliche Karte mit Symbol, Überschrift, Text und optionalem Knopf – statt leerer Tabellen."""

    def __init__(self, symbol: str, titel: str, text: str, knopf_text: str = "", klick=None, gestrichelt=True):
        super().__init__()
        self.setProperty("rolle", "leerbox" if gestrichelt else "karte2")
        self.setObjectName("hinweiskarte")
        l = QHBoxLayout(self)
        l.setContentsMargins(20, 16, 20, 16)
        l.setSpacing(16)
        s = label(symbol, "symbol_gross")
        s.setAlignment(Qt.AlignTop)
        l.addWidget(s, 0, Qt.AlignTop)
        sp = QVBoxLayout()
        sp.setSpacing(5)
        self.titel = label(titel, "h2", wort=True)
        sp.addWidget(self.titel)
        self.text = label(text, "dim", wort=True)
        sp.addWidget(self.text)
        self.knopf = None
        if knopf_text:
            self.knopf = knopf(knopf_text, "primaer", klick)
            sp.addWidget(self.knopf, 0, Qt.AlignLeft)
        l.addLayout(sp, 1)


# ---------------------------------------------------------------------------------------------- Kachel mit Vorschau
class Kachel(_FlaechenKnopf):
    """Kachel mit Vorschaubild, Titel, Unterzeile und Statusetikett. Klick = ``clicked``."""

    ECKEN = (18, 5, 18, 5)

    def __init__(self, bild, titel: str, unter: str, status: str = "", farbe=None, breite=196, vorlage=None):
        super().__init__()
        self.setFixedWidth(breite)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        l = QVBoxLayout(self)
        l.setContentsMargins(10, 10, 10, 10)
        l.setSpacing(4)
        self.bild = self._durchlaessig(QLabel())
        self.bild.setProperty("rolle", "kachelbild")
        self.bild.setFixedSize(breite - 20, 118)
        self.bild.setAlignment(Qt.AlignCenter)
        from app.ui import faul                              # CH1: klein und gemerkt statt bei jedem Neuaufbau voll lesen
        pm = faul.vorschau(bild, max(self.bild.width(), self.bild.height()) * 2) if bild else QPixmap()
        if pm.isNull():
            self.bild.setText("🧊")
        else:
            self.bild.setPixmap(pm.scaled(self.bild.size() - QSize(4, 4), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        l.addWidget(self.bild)
        if vorlage:                                          # Quellbild klein in der Ecke („Vorlage“)
            vm = faul.vorschau(vorlage, 80)
            if not vm.isNull():
                v = self._durchlaessig(QLabel(self.bild))
                v.setFixedSize(40, 40)
                v.setAlignment(Qt.AlignCenter)
                v.setPixmap(vm.scaled(34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                v.setStyleSheet(f"background: rgba(5,4,12,230); border: 1px solid {FARBEN['cyan']}; border-radius: 9px;")
                v.setToolTip("Vorlage (das Bild, aus dem geknetet wurde)")
                v.move(5, self.bild.height() - 45)
        t = self._durchlaessig(label(titel, "fett"))
        t.setToolTip(titel)
        fm = t.fontMetrics()
        t.setText(fm.elidedText(titel, Qt.ElideRight, breite - 24))
        l.addWidget(t)
        self.unterzeile = self._durchlaessig(label(unter, "klein"))
        l.addWidget(self.unterzeile)
        if status:
            st = self._durchlaessig(label(status, "statusetikett"))
            if farbe:
                st.setStyleSheet(etikett_stil(farbe))
            l.addWidget(st, 0, Qt.AlignLeft)
        self.setFixedHeight(self.sizeHint().height())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pfad = organisch(r, *self.ECKEN)
        hover = self.underMouse()
        p.fillPath(pfad, alpha(ORANGE, 0.16) if self.gewaehlt else (alpha(ORANGE, 0.08) if hover else QColor(37, 26, 66, 190)))
        if self.gewaehlt:
            p.setPen(QPen(alpha(ORANGE, 1.0), 2.6))
        else:
            p.setPen(QPen(alpha(ORANGE if hover else QColor("#8170c8"), 0.95 if hover else 0.45), 1.6 if hover else 1.1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(pfad)


def banner(text: str, ton="ok") -> QLabel:
    """Farbiger Hinweisstreifen (ok = grün, warn = gelb, bad = rot, blau = cyan)."""
    farbe = {"ok": FARBEN["ok"], "warn": FARBEN["warn"], "bad": FARBEN["bad"], "blau": FARBEN["cyan"]}.get(ton, FARBEN["ok"])
    l = label(text, None, wort=True)
    c = QColor(farbe)
    l.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},34); border: 1px solid {farbe}; "
                    f"color: {farbe}; padding: 7px 11px; border-top-left-radius: 12px; border-bottom-right-radius: 12px; "
                    f"border-top-right-radius: 4px; border-bottom-left-radius: 4px; font-weight: 700;")
    return l


# ---------------------------------------------------------------------------------------------- Bildfeld
class BildFeld(QWidget):
    """Organisch gerahmtes Bildfeld mit Beschriftung („VORLAGE“, „ERGEBNIS“) und freundlichem Platzhalter."""

    def __init__(self, titel: str, farbe=CYAN, ecken=(22, 6, 22, 6), platzhalter="kein Bild", min_groesse=(160, 200)):
        super().__init__()
        self.titel, self.farbe, self.ecken, self.platzhalter = titel, QColor(farbe), ecken, platzhalter
        self._pm = QPixmap()
        self.setMinimumSize(*min_groesse)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def setze_bild(self, pfad):
        self._pm = QPixmap(str(pfad)) if pfad else QPixmap()
        self.update()

    def hat_bild(self) -> bool:
        return not self._pm.isNull()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        pfad = organisch(r, *self.ecken)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor("#1a1232"))
        g.setColorAt(1, QColor(FARBEN["bild_dunkel"]))
        p.fillPath(pfad, g)
        p.save()
        p.setClipPath(pfad)
        if self._pm.isNull():
            c = r.center()
            p.setPen(QPen(alpha(self.farbe, 0.28), 1.4))
            p.setBrush(Qt.NoBrush)
            from app.ui.deko import sechseck
            p.drawPolygon(sechseck(c, 28, 30))
            p.drawLine(c, QPointF(c.x(), c.y() - 28))
            p.drawLine(c, QPointF(c.x() + 24, c.y() + 14))
            p.drawLine(c, QPointF(c.x() - 24, c.y() + 14))
            p.setPen(QColor(FARBEN["dim"]))
            p.drawText(QRectF(r.left(), c.y() + 38, r.width(), 24), Qt.AlignHCenter | Qt.AlignTop, self.platzhalter)
        else:
            ziel = r.adjusted(8, 8, -8, -8)
            gr = QSize(self._pm.width(), self._pm.height()).scaled(int(ziel.width()), int(ziel.height()), Qt.KeepAspectRatio)
            x = ziel.center().x() - gr.width() / 2
            y = ziel.center().y() - gr.height() / 2
            p.drawPixmap(QRectF(x, y, gr.width(), gr.height()), self._pm, QRectF(self._pm.rect()))
        p.restore()
        rg = QLinearGradient(r.topLeft(), r.bottomRight())
        rg.setColorAt(0, alpha(self.farbe, 0.75))
        rg.setColorAt(1, alpha(self.farbe, 0.18))
        p.setPen(QPen(QBrush(rg), 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawPath(pfad)
        # Beschriftung als kleine Kapsel oben links
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setBold(True)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.2)
        p.setFont(f)
        br = p.fontMetrics().horizontalAdvance(self.titel) + 18
        kap = QRectF(r.left() + 10, r.top() + 10, br, 21)
        p.setPen(QPen(alpha(self.farbe, 0.8), 1))
        p.setBrush(QColor(5, 4, 12, 215))
        p.drawPath(organisch(kap, 9, 3, 9, 3))
        p.setPen(self.farbe)
        p.drawText(kap, Qt.AlignCenter, self.titel)


# ---------------------------------------------------------------------------------------------- Ampel-Chip, Fortschritt
class AmpelChip(QFrame):
    """Kleine Pille mit farbigem Punkt für einen Prüfpunkt; die Erklärung steht im Tooltip."""

    def __init__(self, ok, punkt: str, text: str = ""):
        super().__init__()
        self.setProperty("rolle", "pille")
        self.setObjectName("ampelchip")
        l = QHBoxLayout(self)
        l.setContentsMargins(8, 3, 11, 3)
        l.setSpacing(4)
        farbe = FARBEN["ok"] if ok is True else (FARBEN["bad"] if ok is False else FARBEN["warn"])
        l.addWidget(_Punkt(farbe))
        self.text = label(punkt, "klein")
        self.text.setStyleSheet(f"color: {FARBEN['text']}; font-size: {GROESSE['klein']}px;")
        l.addWidget(self.text)
        self.ok = ok
        self.setToolTip(text or punkt)


class Fortschritt(QWidget):
    """Segmentierter Leuchtbalken: ``fertig`` von ``gesamt`` Stücken sind gefüllt (Orange -> Magenta)."""

    def __init__(self):
        super().__init__()
        self.fertig, self.gesamt = 0, 0
        self.setFixedHeight(10)
        self.setMinimumWidth(120)

    def setze(self, fertig: int, gesamt: int):
        self.fertig, self.gesamt = fertig, gesamt
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = max(self.gesamt, 1)
        luecke = 4.0
        b = (self.width() - luecke * (n - 1)) / n if n <= 24 else self.width() / n
        if n > 24:
            luecke = 0
        for i in range(n):
            r = QRectF(i * (b + luecke), 1, max(b, 2), 8)
            pfad = organisch(r, 4, 2, 4, 2)
            if i < self.fertig:
                g = QLinearGradient(r.topLeft(), r.topRight())
                g.setColorAt(0, QColor("#ff8a2a"))
                g.setColorAt(1, QColor("#ff2bd6"))
                p.fillPath(pfad, g)
            else:
                p.fillPath(pfad, QColor(255, 255, 255, 22))
                p.setPen(QPen(alpha(CYAN, 0.22), 1))
                p.drawPath(pfad)


# ---------------------------------------------------------------------------------------------- Vorher/Nachher
class VorherNachher(QWidget):
    """Zwei Bilder übereinander mit Schieberegler: links „Vorher“ (z. B. Eingabebild), rechts „Nachher“ (Ergebnis).
    Ziehen (oder Klicken) verschiebt die Trennlinie; Pfeiltasten gehen in 5-%-Schritten."""

    def __init__(self, min_groesse=(200, 200)):
        super().__init__()
        self.vorher, self.nachher = QPixmap(), QPixmap()
        self.anteil = 0.5
        self.namen = ("Vorher", "Nachher")
        self.setMinimumSize(*min_groesse)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.SplitHCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

    def setze(self, vorher, nachher, namen=("Vorher", "Nachher")):
        self.vorher = QPixmap(str(vorher)) if vorher else QPixmap()
        self.nachher = QPixmap(str(nachher)) if nachher else QPixmap()
        self.namen = namen
        self.update()

    def setze_anteil(self, a: float):
        self.anteil = max(0.0, min(1.0, a))
        self.update()

    def _ziel(self):
        return QRectF(self.rect()).adjusted(10, 10, -10, -10)

    def mousePressEvent(self, e):
        r = self._ziel()
        self.setze_anteil((e.position().x() - r.left()) / max(1.0, r.width()))

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.mousePressEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Left, Qt.Key_Right):
            self.setze_anteil(self.anteil + (0.05 if e.key() == Qt.Key_Right else -0.05))
        else:
            super().keyPressEvent(e)

    def _male_bild(self, p: QPainter, pm: QPixmap, r: QRectF):
        if pm.isNull():
            return
        gr = QSize(pm.width(), pm.height()).scaled(int(r.width()), int(r.height()), Qt.KeepAspectRatio)
        p.drawPixmap(QRectF(r.center().x() - gr.width() / 2, r.center().y() - gr.height() / 2, gr.width(), gr.height()),
                     pm, QRectF(pm.rect()))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self._ziel()
        pfad = organisch(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 22, 6, 22, 6)
        p.fillPath(pfad, QColor(FARBEN["bild_dunkel"]))
        x = r.left() + r.width() * self.anteil
        p.save()
        p.setClipPath(pfad)
        p.setClipRect(QRectF(r.left() - 10, r.top() - 10, x - r.left() + 10, r.height() + 20), Qt.IntersectClip)
        self._male_bild(p, self.vorher, r)
        p.restore()
        p.save()
        p.setClipPath(pfad)
        p.setClipRect(QRectF(x, r.top() - 10, r.right() - x + 10, r.height() + 20), Qt.IntersectClip)
        self._male_bild(p, self.nachher, r)
        p.restore()
        p.setPen(QPen(alpha(ORANGE, 0.85), 1.4))
        p.drawPath(pfad)
        # Trennlinie mit Griff
        for b_, a_ in ((8, 0.15), (2.5, 1.0)):
            p.setPen(QPen(alpha(QColor("#ffffff") if b_ < 5 else ORANGE, a_), b_))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        c = QPointF(x, r.center().y())
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.setBrush(ORANGE)
        p.drawEllipse(c, 16, 16)
        p.setPen(QPen(QColor(FARBEN["auf_akzent"]), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(c.x() - 4, c.y() - 5), QPointF(c.x() - 9, c.y()), QPointF(c.x() - 4, c.y() + 5)])
        p.drawPolyline([QPointF(c.x() + 4, c.y() - 5), QPointF(c.x() + 9, c.y()), QPointF(c.x() + 4, c.y() + 5)])
        # Beschriftungen
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        for text, links, farbe in ((self.namen[0], True, CYAN), (self.namen[1], False, ORANGE)):
            br = p.fontMetrics().horizontalAdvance(text) + 20
            kap = QRectF(r.left() + 6 if links else r.right() - br - 6, r.top() + 6, br, 24)
            p.setPen(QPen(alpha(farbe, 0.9), 1))
            p.setBrush(QColor(15, 10, 28, 225))
            p.drawPath(organisch(kap, 10, 3, 10, 3))
            p.setPen(farbe)
            p.drawText(kap, Qt.AlignCenter, text)
