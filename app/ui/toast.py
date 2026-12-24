"""Kurzmeldungen („Toasts“) oben mittig in der Titelzeile der aktuellen Ansicht – nie unten rechts.

Eine Meldung erscheint in der freien Mitte der Titelzeile (z. B. neben „pipe_stack · v1 „Rohrlager““ in der 3D-Ansicht),
blendet sich kurz ein und verschwindet von selbst. Sie ist für die Maus durchlässig: Klicks gehen an das, was darunter liegt.
Nur ein optionaler Knopf (z. B. „Rückgängig“) ist anklickbar; er liegt als eigenes kleines Widget in der Meldung.
Es steht immer nur eine Meldung da: die neueste ersetzt die alte. Fehler/Warnungen (und Meldungen mit Knopf) bleiben
aber mindestens ein paar Sekunden stehen, eine neue wartet so lange.

Wo genau? Der Stapel fragt ``anker()`` (vom Hauptfenster) nach Kandidaten-Zeilen (Rechtecke im Elternwidget), z. B.
Titelzeile der Ansicht, danach die freie Mitte der Kopfleiste. Darin sucht er die freie Lücke nahe der Mitte
(Knöpfe, Eingabefelder und Beschriftungen zählen als belegt). Passt nirgends etwas hin, nimmt er oben mittig
in der Ansicht die erste Höhe, an der kein Knopf liegt.

Benutzung:  ``stapel.zeige("Fertig: Axt", art="ok")``  oder  ``stapel.zeige(text, knopf=("Rückgängig", rueckgaengig))``
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QPropertyAnimation, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QGraphicsOpacityEffect,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QTabBar, QTextEdit, QWidget)

from app.theme import FARBEN, GROESSE, STATUS
from app.ui.deko import alpha, organisch

ARTEN = {
    "ok": STATUS["fertig"]["farbe"], "info": FARBEN["cyan"], "warn": STATUS["zurueck"]["farbe"],
    "fehler": STATUS["fehler"]["farbe"], "ki": FARBEN["magenta"], "knete": FARBEN["accent"],
}
SYMBOLE = {"ok": "✓", "info": "i", "warn": "!", "fehler": "⚠", "ki": "✦", "knete": "✋"}
BREITE = 600            # höchstens so breit
MIN_BREITE = 260        # schmaler wird keine Lücke genommen
ABSTAND = 14            # Luft zu belegten Stellen
DAUER = {"fehler": 9000, "warn": 7000}
DAUER_STANDARD = 4500
DAUER_KNOPF = 8000
MINDEST_MS = {"fehler": 3000, "warn": 2500}   # so lange bleibt eine Meldung mindestens, bevor die nächste sie ersetzt
MINDEST_KNOPF_MS = 4000


def art_aus_text(text: str) -> str:
    """Rät die Art einer Meldung aus ihrem Text (für alte Aufrufe, die nur Text schicken)."""
    t = (text or "").lower()
    if t.startswith("fehler") or "fehlgeschlagen" in t or "konnte nicht" in t or "geht nicht" in t:
        return "fehler"
    if t.startswith("fertig") or "abgenommen" in t or "gespeichert" in t or "angelegt" in t or "übernommen" in t \
            or "wiederhergestellt" in t:
        return "ok"
    if t.startswith("hinweis") or "nicht" in t or "bitte" in t or "erst " in t:
        return "warn"
    if "ki" in t.split() or "assistent" in t:
        return "ki"
    return "info"


KLICKBAR = (QAbstractButton, QComboBox, QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QAbstractSlider, QTabBar)


def klickbar(w: QWidget) -> bool:
    """Ist das ein Bedienelement (Knopf, Feld, Regler … oder ein Widget mit Hand-Zeiger)?"""
    if isinstance(w, KLICKBAR):
        return True
    return w.testAttribute(Qt.WA_SetCursor) and w.cursor().shape() == Qt.PointingHandCursor


def _text_rechteck(l: QLabel) -> QRect:
    """Wo im Label tatsächlich Text steht (einzeilige Labels sind oft viel breiter als ihr Text)."""
    r = l.contentsRect()
    if l.wordWrap() or l.textFormat() == Qt.RichText or not l.text() or "\n" in l.text():
        return r if (l.text() or l.pixmap() is not None and not l.pixmap().isNull()) else QRect()
    b = min(r.width(), l.fontMetrics().horizontalAdvance(l.text()) + 2 * max(0, l.indent()) + 4)
    a = l.alignment()
    if a & Qt.AlignRight:
        return QRect(r.right() - b, r.top(), b, r.height())
    if a & Qt.AlignHCenter:
        return QRect(r.center().x() - b // 2, r.top(), b, r.height())
    return QRect(r.left(), r.top(), b, r.height())


class Toast(QWidget):
    """Eine Meldung. Für die Maus durchlässig; ein Knopf liegt als eigenes Widget darüber."""

    def __init__(self, stapel: "ToastStapel", text: str, art: str, knopf=None, dauer_ms: int = DAUER_STANDARD):
        eltern = stapel.parentWidget()
        super().__init__(eltern)
        self.stapel, self.art = stapel, art if art in ARTEN else "info"
        self.farbe = QColor(ARTEN[self.art])
        self.setObjectName("toast")
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)     # Klicks gehen durch
        self.setFocusPolicy(Qt.NoFocus)
        l = QHBoxLayout(self)
        l.setContentsMargins(16, 6, 14, 6)
        l.setSpacing(10)
        sym = QLabel(SYMBOLE[self.art])
        sym.setFixedSize(26, 26)
        sym.setAlignment(Qt.AlignCenter)
        c = self.farbe
        sym.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},60); border: 1px solid {c.name()}; "
                          f"color: {c.lighter(130).name()}; border-radius: 13px; font-weight: 800; font-size: 14px;")
        l.addWidget(sym, 0, Qt.AlignVCenter)
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.PlainText)
        self.text.setStyleSheet(f"color: {FARBEN['text']}; font-size: {GROESSE['text']}px; font-weight: 600;")
        l.addWidget(self.text, 1)
        self.knopf = None
        self._platzhalter = None
        if knopf:
            k_text, k_aktion = knopf
            self.knopf = QPushButton(k_text, eltern)                 # eigenes Widget: als einziges anklickbar
            self.knopf.setCursor(Qt.PointingHandCursor)
            self.knopf.setObjectName("toast_knopf")
            self.knopf.setProperty("rolle", "primaer")
            self.knopf.clicked.connect(lambda: (k_aktion(), self.schliessen()))
            self.knopf.hide()
            self._platzhalter = QWidget()                            # hält in der Meldung den Platz frei
            self._platzhalter.setFixedSize(self.knopf.sizeHint())
            l.addWidget(self._platzhalter, 0, Qt.AlignVCenter)
        self._wirkung = QGraphicsOpacityEffect(self)
        self._wirkung.setOpacity(0.0)
        self.setGraphicsEffect(self._wirkung)
        self._ein = QPropertyAnimation(self._wirkung, b"opacity", self)
        self._ein.setDuration(200)
        self._ein.setStartValue(0.0)
        self._ein.setEndValue(1.0)
        self._weg = QPropertyAnimation(self._wirkung, b"opacity", self)
        self._weg.setDuration(220)
        self._weg.setEndValue(0.0)
        self._weg.finished.connect(self._entfernen)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.schliessen)
        self._dauer = dauer_ms
        self._fort = False
        self._seit = 0.0

    def mindest_ms(self) -> int:
        return max(MINDEST_MS.get(self.art, 0), MINDEST_KNOPF_MS if self.knopf else 0)

    def rest_mindest_ms(self) -> int:
        """Wie lange diese Meldung noch stehen bleiben will, bevor eine neue sie ersetzen darf."""
        return max(0, int(self.mindest_ms() - (time.monotonic() - self._seit) * 1000))

    def zeigen(self):
        self._seit = time.monotonic()
        self.show()
        self.raise_()
        self._knopf_mitnehmen()
        self._ein.start()
        self._timer.start(self._dauer)

    def groesse_fuer(self, breite: int) -> tuple[int, int]:
        """Breite/Höhe der Meldung, wenn höchstens ``breite`` Platz ist (Text bricht um, höchstens so breit wie nötig)."""
        lay = self.layout()
        m = lay.contentsMargins()
        fest = m.left() + m.right() + 26 + lay.spacing() + (lay.spacing() + self._platzhalter.width() if self._platzhalter else 0)
        natur = self.text.fontMetrics().horizontalAdvance(self.text.text().split("\n")[0]) + 8
        if "\n" in self.text.text():
            natur = max(self.text.fontMetrics().horizontalAdvance(z) for z in self.text.text().split("\n")) + 8
        b = max(MIN_BREITE // 2, min(breite, fest + natur))
        th = self.text.heightForWidth(b - fest)
        h = max(38, th + m.top() + m.bottom(), (self._platzhalter.height() + 12) if self._platzhalter else 0)
        return b, h

    def setze_platz(self, r: QRect):
        self.setGeometry(r)
        self._knopf_mitnehmen()

    def _knopf_mitnehmen(self):
        if self.knopf is None or self._platzhalter is None:
            return
        self.layout().activate()
        p = self._platzhalter.mapTo(self.parentWidget(), QPoint(0, 0)) if self._platzhalter.parentWidget() else self.pos()
        self.knopf.setGeometry(QRect(p, self._platzhalter.size()))
        if self.isVisible() and not self._fort:
            self.knopf.show()
            self.knopf.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._knopf_mitnehmen()

    def moveEvent(self, e):
        super().moveEvent(e)
        self._knopf_mitnehmen()

    def schliessen(self, schnell: bool = False):
        if self._fort:
            return
        self._fort = True
        self._timer.stop()
        if self.knopf is not None:
            self.knopf.hide()
        self._weg.setDuration(120 if schnell else 220)
        self._weg.setStartValue(self._wirkung.opacity())
        self._weg.start()

    def _entfernen(self):
        self.stapel._weg(self)
        self.hide()
        if self.knopf is not None:
            self.knopf.deleteLater()
        self.deleteLater()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pfad = organisch(r, 14, 5, 14, 5)
        p.fillPath(pfad, QColor(37, 26, 66, 246))
        p.fillPath(pfad, alpha(self.farbe, 0.10 if self.art in ("fehler", "warn") else 0.06))
        p.setPen(QPen(alpha(self.farbe, 0.95 if self.art in ("fehler", "warn") else 0.8),
                      1.8 if self.art in ("fehler", "warn") else 1.3))
        p.drawPath(pfad)
        p.setPen(Qt.NoPen)                                   # farbige Kante links
        p.setBrush(self.farbe)
        p.drawRoundedRect(QRectF(r.left() + 5, r.top() + 7, 4, max(4.0, r.height() - 14)), 2, 2)


class ToastStapel(QWidget):
    """Unsichtbarer Verwalter: zeigt die Meldung oben mittig in der Titelzeile (siehe Modul-Text).

    ``anker()`` liefert Kandidaten-Zeilen in Elternkoordinaten (beste zuerst) und optional als letztes Element
    ein ``("bereich", QRect)``, in dem oben mittig gesucht wird, wenn keine Zeile Platz hat."""

    def __init__(self, eltern: QWidget, anker=None, abstand_unten: int = 0):   # abstand_unten: nur noch für alte Aufrufe
        super().__init__(eltern)
        self.hide()
        self.anker = anker
        self.toasts: list[Toast] = []
        self._warten: list[tuple] = []
        self._warte_timer = QTimer(self)
        self._warte_timer.setSingleShot(True)
        self._warte_timer.timeout.connect(self._naechste)
        eltern.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == ev.Type.Resize:
            self.neu_ordnen()
        return False

    # ---------- Meldungen ----------
    def zeige(self, text: str, art: str | None = None, knopf=None, dauer_ms: int | None = None) -> Toast | None:
        art = art or art_aus_text(text)
        dauer = dauer_ms or (DAUER.get(art) or (DAUER_KNOPF if knopf else DAUER_STANDARD))
        akt = self.aktuell()
        if akt is not None and akt.text.text() == text:                 # gleicher Text nicht doppelt: nur länger stehen lassen
            akt._timer.start(max(dauer, akt._timer.remainingTime()))
            return akt
        if any(w[0] == text for w in self._warten):
            return None
        rest = akt.rest_mindest_ms() if akt is not None else 0
        if rest > 0 or self._warten:                                   # wichtige Meldung steht noch: hinten anstellen
            self._warten.append((text, art, knopf, dauer))
            self._warten = self._warten[-3:]
            if not self._warte_timer.isActive():
                self._warte_timer.start(max(rest, 1))
            return None
        return self._zeige_jetzt(text, art, knopf, dauer)

    def _zeige_jetzt(self, text, art, knopf, dauer) -> Toast:
        for alt in self.toasts:
            if not alt._fort:
                alt.schliessen(schnell=True)
        t = Toast(self, text, art, knopf, dauer)
        self.toasts.append(t)
        self._platzieren(t)
        t.zeigen()
        QTimer.singleShot(0, self.neu_ordnen)                          # nach dem Neu-Layout der Ansicht noch einmal
        return t

    def _naechste(self):
        if not self._warten:
            return
        akt = self.aktuell()
        rest = akt.rest_mindest_ms() if akt is not None else 0
        if rest > 0:
            self._warte_timer.start(rest)
            return
        text, art, knopf, dauer = self._warten.pop(0)
        self._zeige_jetzt(text, art, knopf, dauer)
        if self._warten:
            self._warte_timer.start(max(1, self.aktuell().rest_mindest_ms() if self.aktuell() else 1))

    def aktuell(self) -> Toast | None:
        return next((t for t in reversed(self.toasts) if not t._fort), None)

    def _weg(self, t: Toast):
        if t in self.toasts:
            self.toasts.remove(t)

    def aktuelle_texte(self) -> list[str]:
        return [t.text.text() for t in self.toasts if not t._fort] + [w[0] for w in self._warten]

    # ---------- Platz finden ----------
    def neu_ordnen(self):
        for t in self.toasts:
            if not t._fort:
                self._platzieren(t)

    def _platzieren(self, t: Toast):
        t.setze_platz(self.platz_fuer(t))
        t.raise_()
        if t.knopf is not None:
            t.knopf.raise_()

    def _belegt(self, bereich: QRect, nur_klickbar: bool = False) -> list[QRect]:
        """Rechtecke (Elternkoordinaten) von Bedienelementen und Beschriftungen, die ``bereich`` schneiden."""
        e = self.parentWidget()
        eigene = {id(x) for t in self.toasts for x in [t, t.knopf] + t.findChildren(QWidget) if x is not None}
        aus = []
        for w in e.findChildren(QWidget):
            if id(w) in eigene or w.isWindow() or not w.isVisible():
                continue
            if klickbar(w):
                r = w.rect()
            elif not nur_klickbar and isinstance(w, QLabel):
                r = _text_rechteck(w)
            else:
                continue
            if r.isEmpty():
                continue
            r = QRect(w.mapTo(e, r.topLeft()), r.size())
            if r.intersects(bereich):
                aus.append(r)
        return aus

    @staticmethod
    def _luecken(links: int, rechts: int, belegt: list[QRect]) -> list[tuple[int, int]]:
        frei = [(links, rechts)]
        for r in belegt:
            a, b = r.left() - ABSTAND, r.right() + ABSTAND
            neu = []
            for x0, x1 in frei:
                if b < x0 or a > x1:
                    neu.append((x0, x1))
                    continue
                if a > x0:
                    neu.append((x0, a))
                if b < x1:
                    neu.append((b, x1))
            frei = neu
        return frei

    def _in_zeile(self, t: Toast, zeile: QRect) -> QRect | None:
        """Bester Platz in einer Zeile: in der Lücke, die der Zeilenmitte am nächsten ist."""
        mitte = zeile.center().x()
        bester = None
        for _ in range(2):                         # zweiter Durchgang mit der tatsächlichen Höhe der Meldung
            hoehe = bester.height() if bester is not None else 40
            band = QRect(zeile.left(), zeile.center().y() - max(hoehe, zeile.height()) // 2, zeile.width(), max(hoehe, zeile.height()))
            kandidaten = []
            for x0, x1 in self._luecken(zeile.left(), zeile.right(), self._belegt(band)):
                if x1 - x0 < MIN_BREITE:
                    continue
                b, h = t.groesse_fuer(min(BREITE, x1 - x0))
                x = min(max(mitte - b // 2, x0), x1 - b)
                kandidaten.append((abs(x + b // 2 - mitte), QRect(x, zeile.center().y() - h // 2, b, h)))
            if not kandidaten:
                return None
            bester = min(kandidaten, key=lambda k: k[0])[1]
        return bester

    def _oben_mittig(self, t: Toast, bereich: QRect) -> QRect:
        """Rückfall: oben mittig im Bereich, auf der ersten Höhe, an der kein Bedienelement liegt."""
        b, h = t.groesse_fuer(min(BREITE, max(MIN_BREITE, bereich.width() - 2 * ABSTAND)))
        x = bereich.center().x() - b // 2
        klickbare = self._belegt(bereich, nur_klickbar=True)
        y = bereich.top() + 6
        grenze = bereich.top() + max(60, bereich.height() // 2)
        while y < grenze:
            r = QRect(x, y, b, h)
            stoerer = [k for k in klickbare if k.adjusted(-4, -4, 4, 4).intersects(r)]
            if not stoerer:
                return r
            y = max(k.bottom() for k in stoerer) + 8
        return QRect(x, bereich.top() + 6, b, h)

    def platz_fuer(self, t: Toast) -> QRect:
        e = self.parentWidget()
        kandidaten = list(self.anker() if self.anker else [])
        rueckfall = QRect(0, 0, e.width(), e.height())
        for k in kandidaten:
            if isinstance(k, tuple):
                rueckfall = k[1]
                continue
            if k is None or k.isEmpty():
                continue
            r = self._in_zeile(t, k)
            if r is not None:
                return r
        return self._oben_mittig(t, rueckfall)
