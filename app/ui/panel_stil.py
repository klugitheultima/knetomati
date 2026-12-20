"""Gemeinsame Bausteine für Seitenpanels und Karten im Cyberpunk-Stil (organische Formen, Glow, Orange nur für Hauptaktionen).

Wird von 3D-Ansicht („Ergebnis ansehen & entscheiden“), „Entscheiden“, Aufträge und Projekt genutzt.
Farben kommen ausschließlich aus ``app.theme``.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from app.theme import FARBEN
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
        self.setFixedSize(26, 26)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1.5, 1.5, 23, 23)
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


def leeren(layout):
    """Entfernt alle Widgets/Unterlayouts aus einem Layout."""
    while layout.count():
        it = layout.takeAt(0)
        if it.widget():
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
        self.symbol.setStyleSheet("font-size: 17px;")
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
            self.titel.setStyleSheet(f"color: {FARBEN['schalter_aus']}; font-weight: 700;")
            self.symbol.setStyleSheet("font-size: 17px; color: #8f89b8;")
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
            p.fillPath(pfad, alpha(CYAN, 0.16) if self._unter else (alpha(CYAN, 0.10) if hover else QColor(31, 25, 70, 175)))
            p.setPen(QPen(QColor(FARBEN["cyan"]) if hover else QColor(FARBEN["line"]), 1.2))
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
        l.setContentsMargins(16, 8, 16, 9)
        l.setSpacing(0)
        self.titel = self._durchlaessig(label(titel, None, wort=True))
        self.untertext = self._durchlaessig(label(unter, None, wort=True))
        if ton == "primaer":
            fg, fg2 = FARBEN["auf_akzent"], "#3a1c04"
        else:
            fg, fg2 = "#ffffff", FARBEN["dim"]
        self.titel.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {fg};")
        self.untertext.setStyleSheet(f"font-size: 11px; color: {fg2};")
        l.addWidget(self.titel)
        l.addWidget(self.untertext)
        if ton == "primaer":
            self._glow = glow(self, ORANGE, 16, 0.45)
        if klick:
            self.clicked.connect(klick)

    def setze_text(self, titel: str, unter: str):
        self.titel.setText(titel)
        self.untertext.setText(unter)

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
        pm = QPixmap(str(bild)) if bild else QPixmap()
        if pm.isNull():
            self.bild.setText("🧊")
        else:
            self.bild.setPixmap(pm.scaled(self.bild.size() - QSize(4, 4), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        l.addWidget(self.bild)
        if vorlage:                                          # Quellbild klein in der Ecke („Vorlage“)
            vm = QPixmap(str(vorlage))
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
                st.setStyleSheet(f"background: {farbe};")
            l.addWidget(st, 0, Qt.AlignLeft)
        self.setFixedHeight(self.sizeHint().height())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pfad = organisch(r, *self.ECKEN)
        hover = self.underMouse()
        p.fillPath(pfad, alpha(ORANGE, 0.14) if self.gewaehlt else (alpha(CYAN, 0.10) if hover else QColor(23, 18, 51, 170)))
        if self.gewaehlt:
            p.setPen(QPen(alpha(ORANGE, 1.0), 2.6))
        else:
            p.setPen(QPen(alpha(ORANGE if hover else CYAN, 0.9 if hover else 0.35), 1.4 if hover else 1.1))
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
        g.setColorAt(0, QColor("#0d0b24"))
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
        f.setPixelSize(10)
        f.setBold(True)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
        p.setFont(f)
        br = p.fontMetrics().horizontalAdvance(self.titel) + 18
        kap = QRectF(r.left() + 10, r.top() + 10, br, 19)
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
        self.text.setStyleSheet("color: #e9e6ff; font-size: 12px;")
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
