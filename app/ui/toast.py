"""Benachrichtigungen („Toasts“) unten rechts über der Warteschlange: gleiten herein, verschwinden von selbst.

Jede Art hat eigene Farbe und Symbol (theme.STATUS). Optional mit einem Knopf, z. B. „Rückgängig“.
Benutzung:  ``stapel.zeige("Fertig: Axt", art="ok")``  oder  ``stapel.zeige(text, knopf=("Rückgängig", rueckgaengig))``
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app.theme import FARBEN, GROESSE, STATUS
from app.ui.deko import alpha, organisch

ARTEN = {
    "ok": STATUS["fertig"]["farbe"], "info": FARBEN["cyan"], "warn": STATUS["zurueck"]["farbe"],
    "fehler": STATUS["fehler"]["farbe"], "ki": FARBEN["magenta"], "knete": FARBEN["accent"],
}
SYMBOLE = {"ok": "✓", "info": "i", "warn": "!", "fehler": "⚠", "ki": "✦", "knete": "✋"}
BREITE = 380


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


class Toast(QWidget):
    def __init__(self, stapel: "ToastStapel", text: str, art: str, knopf=None, dauer_ms: int = 5500):
        super().__init__(stapel.parentWidget())
        self.stapel, self.art = stapel, art if art in ARTEN else "info"
        self.farbe = QColor(ARTEN[self.art])
        self.setObjectName("toast")
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.setFixedWidth(BREITE)
        l = QHBoxLayout(self)
        l.setContentsMargins(18, 12, 10, 12)
        l.setSpacing(12)
        sym = QLabel(SYMBOLE[self.art])
        sym.setFixedSize(30, 30)
        sym.setAlignment(Qt.AlignCenter)
        c = self.farbe
        sym.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},50); border: 1px solid {c.name()}; color: {c.lighter(130).name()};"
                          f"border-radius: 15px; font-weight: 800; font-size: 15px;")
        l.addWidget(sym, 0, Qt.AlignTop)
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"color: {FARBEN['text']}; font-size: {GROESSE['text']}px;")
        l.addWidget(self.text, 1)
        self.knopf = None
        if knopf:
            k_text, k_aktion = knopf
            self.knopf = QPushButton(k_text)
            self.knopf.setCursor(Qt.PointingHandCursor)
            self.knopf.setObjectName("toast_knopf")
            self.knopf.setProperty("rolle", "primaer")
            self.knopf.clicked.connect(lambda: (k_aktion(), self.schliessen()))
            l.addWidget(self.knopf, 0, Qt.AlignVCenter)
        zu = QPushButton("✕")
        zu.setProperty("rolle", "leise")
        zu.setFixedSize(28, 28)
        zu.setCursor(Qt.PointingHandCursor)
        zu.setToolTip("Schließen")
        zu.clicked.connect(self.schliessen)
        l.addWidget(zu, 0, Qt.AlignTop)
        self._wirkung = QGraphicsOpacityEffect(self)
        self._wirkung.setOpacity(0.0)
        self.setGraphicsEffect(self._wirkung)
        self._ein = QPropertyAnimation(self._wirkung, b"opacity", self)
        self._ein.setDuration(220)
        self._ein.setStartValue(0.0)
        self._ein.setEndValue(1.0)
        self._weg = QPropertyAnimation(self._wirkung, b"opacity", self)
        self._weg.setDuration(260)
        self._weg.setEndValue(0.0)
        self._weg.finished.connect(self._entfernen)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.schliessen)
        self._dauer = dauer_ms
        self._fort = False
        self.adjustSize()

    def zeigen(self):
        self.show()
        self.raise_()
        self._ein.start()
        self._timer.start(self._dauer)

    def enterEvent(self, e):              # Maus drauf = stehen lassen
        self._timer.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self._fort:
            self._timer.start(2500)
        super().leaveEvent(e)

    def schliessen(self):
        if self._fort:
            return
        self._fort = True
        self._timer.stop()
        self._weg.setStartValue(self._wirkung.opacity())
        self._weg.start()

    def _entfernen(self):
        self.stapel._weg(self)
        self.hide()
        self.deleteLater()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pfad = organisch(r, 18, 6, 18, 6)
        p.fillPath(pfad, QColor(37, 26, 66, 248))
        p.fillPath(pfad, alpha(self.farbe, 0.07))
        p.setPen(QPen(alpha(self.farbe, 0.85), 1.3))
        p.drawPath(pfad)
        p.setPen(Qt.NoPen)                                   # farbige Kante links
        p.setBrush(self.farbe)
        p.drawRoundedRect(QRectF(r.left() + 5, r.top() + 14, 4, r.height() - 28), 2, 2)


class ToastStapel(QWidget):
    """Unsichtbarer Verwalter: ordnet die Toasts unten rechts im Elternfenster übereinander an."""

    MAX = 4

    def __init__(self, eltern: QWidget, abstand_unten: int = 64):
        super().__init__(eltern)
        self.hide()
        self.abstand_unten = abstand_unten
        self.toasts: list[Toast] = []
        eltern.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == ev.Type.Resize:
            self._ordnen(animiert=False)
        return False

    def zeige(self, text: str, art: str | None = None, knopf=None, dauer_ms: int | None = None) -> Toast:
        art = art or art_aus_text(text)
        dauer = dauer_ms or (9000 if art == "fehler" else (8000 if knopf else 5500))
        for alt in self.toasts:                               # gleicher Text nicht doppelt
            if alt.text.text() == text and not alt._fort:
                alt._timer.start(dauer)
                return alt
        t = Toast(self, text, art, knopf, dauer)
        self.toasts.append(t)
        while len([x for x in self.toasts if not x._fort]) > self.MAX:
            next(x for x in self.toasts if not x._fort).schliessen()
        self._ordnen(neu=t)
        t.zeigen()
        return t

    def _weg(self, t: Toast):
        if t in self.toasts:
            self.toasts.remove(t)
        self._ordnen()

    def _ordnen(self, neu: Toast | None = None, animiert=True):
        e = self.parentWidget()
        y = e.height() - self.abstand_unten
        for t in reversed(self.toasts):
            t.adjustSize()
            y -= t.height()
            ziel = QPoint(e.width() - t.width() - 22, y)
            if t is neu:
                t.move(ziel + QPoint(40, 0))
            if animiert:
                a = QPropertyAnimation(t, b"pos", t)
                a.setDuration(260)
                a.setEasingCurve(QEasingCurve.OutCubic)
                a.setEndValue(ziel)
                a.start(QPropertyAnimation.DeleteWhenStopped)
            else:
                t.move(ziel)
            y -= 10

    def aktuelle_texte(self) -> list[str]:
        return [t.text.text() for t in self.toasts if not t._fort]
