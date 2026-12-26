"""Wellenform-Anzeige der Ton-Welt: Hüllkurve (min/max je Pixel), Zeitraster, Positionslinie, Wunsch-Marken,
gewählte Stelle und Trimm-Bereiche. Klick setzt eine Stelle („bei 1,2 s …“) und springt dorthin."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.theme import FARBEN, GROESSE
from app.ui.deko import CYAN, MAGENTA, ORANGE, alpha, organisch


def _zeit(s: float) -> str:
    return f"{s:.1f} s".replace(".", ",") if s < 60 else f"{int(s // 60)}:{s % 60:04.1f}".replace(".", ",")


class Wellenform(QWidget):
    geklickt = Signal(float)              # Sekunden

    def __init__(self, hoehe: int = 170, klein: bool = False):
        super().__init__()
        self.huelle = None                # numpy [n, 2]
        self.vergleich = None             # Hüllkurve der Vorversion (A/B), blass dahinter
        self.laenge = 0.0
        self.pos = 0.0
        self.stelle: float | None = None
        self.marken: list[tuple[int, float, bool]] = []      # (nr, zeit_s, erledigt)
        self.trimm = (0.0, 0.0)            # Anfang/Ende weg (s)
        self.schleife: tuple[float, float] | None = None
        self.klein = klein
        self.text_leer = "Noch kein Ton"
        self.setMinimumHeight(hoehe)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed if klein else QSizePolicy.Preferred)
        if klein:
            self.setFixedHeight(hoehe)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self._maus_x = None

    def setze(self, huelle, laenge: float, vergleich=None):
        self.huelle, self.laenge, self.vergleich = huelle, float(laenge or 0), vergleich
        self.pos = 0.0
        self.update()

    def position_setzen(self, s: float):
        self.pos = s
        self.update()

    def klick_bei(self, s: float):
        """Stelle setzen wie ein Klick (auch für Tests)."""
        self.stelle = max(0.0, min(self.laenge, s))
        self.update()
        self.geklickt.emit(self.stelle)

    def _x(self, s: float, r: QRectF) -> float:
        return r.left() + (s / self.laenge) * r.width() if self.laenge > 0 else r.left()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.laenge > 0:
            r = self._flaeche()
            s = (e.position().x() - r.left()) / max(1.0, r.width()) * self.laenge
            self.klick_bei(s)

    def mouseMoveEvent(self, e):
        self._maus_x = e.position().x()
        self.update()

    def leaveEvent(self, e):
        self._maus_x = None
        self.update()

    def _flaeche(self) -> QRectF:
        return QRectF(self.rect()).adjusted(10, 8 if self.klein else 22, -10, -8)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        aussen = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pf = organisch(aussen, 16, 5, 16, 5) if not self.klein else organisch(aussen, 10, 3, 10, 3)
        p.fillPath(pf, QColor(FARBEN.get("bild_dunkel", "#120c22")))
        p.setPen(QPen(alpha("#8170c8", 0.5), 1))
        p.drawPath(pf)
        r = self._flaeche()
        f = QFont(self.font())
        f.setPixelSize(GROESSE["mini"])
        p.setFont(f)
        if self.huelle is None or self.laenge <= 0:
            p.setPen(QColor(FARBEN["dim"]))
            p.drawText(aussen, Qt.AlignCenter, self.text_leer)
            return
        if not self.klein:                                        # Zeitraster
            schritt = next((x for x in (0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60) if self.laenge / x <= 12), 120)
            t = 0.0
            while t <= self.laenge + 1e-6:
                x = self._x(t, r)
                p.setPen(QPen(alpha("#8170c8", 0.25), 1))
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                p.setPen(QColor(FARBEN["dim"]))
                p.drawText(QRectF(x + 3, 2, 70, 18), Qt.AlignLeft | Qt.AlignVCenter, _zeit(t))
                t += schritt
        mitte = r.center().y()
        halb = r.height() / 2 - 2
        a, e = self.trimm
        if a > 0:
            p.fillRect(QRectF(r.left(), r.top(), self._x(a, r) - r.left(), r.height()), QColor(0, 0, 0, 120))
        if e > 0:
            x = self._x(self.laenge - e, r)
            p.fillRect(QRectF(x, r.top(), r.right() - x, r.height()), QColor(0, 0, 0, 120))
        if self.schleife:
            x1, x2 = self._x(self.schleife[0], r), self._x(self.schleife[1], r)
            p.fillRect(QRectF(x1, r.top(), x2 - x1, r.height()), alpha(CYAN, 0.08))
        for huelle, farbe in ((self.vergleich, alpha("#8fb3d9", 0.35)), (self.huelle, ORANGE)):
            if huelle is None or not len(huelle):
                continue
            n = len(huelle)
            pfad = QPainterPath()
            oben, unten = [], []
            for i in range(n):
                x = r.left() + (i + 0.5) / n * r.width()
                lo, hi = float(huelle[i][0]), float(huelle[i][1])
                oben.append(QPointF(x, mitte - hi * halb))
                unten.append(QPointF(x, mitte - lo * halb))
            pfad.moveTo(oben[0])
            for q in oben[1:]:
                pfad.lineTo(q)
            for q in reversed(unten):
                pfad.lineTo(q)
            pfad.closeSubpath()
            p.setPen(QPen(QColor(farbe), 1))
            p.setBrush(alpha(farbe, 0.55) if farbe is ORANGE else QColor(farbe))
            p.drawPath(pfad)
        for nr, t, erledigt in self.marken:                        # Wünsche im Zeitverlauf
            x = self._x(t, r)
            c = QColor(FARBEN["ok"]) if erledigt else MAGENTA
            p.setPen(QPen(c, 2, Qt.DashLine))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawEllipse(QPointF(x, r.top() + 2), 9, 9)
            p.setPen(QColor(FARBEN["auf_akzent"]))
            p.drawText(QRectF(x - 9, r.top() - 7, 18, 18), Qt.AlignCenter, str(nr))
        if self.stelle is not None:
            x = self._x(self.stelle, r)
            p.setPen(QPen(CYAN, 2))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            if not self.klein:
                p.setPen(QColor("#a8faff"))
                p.drawText(QRectF(x + 4, r.bottom() - 18, 90, 16), Qt.AlignLeft, "📍 " + _zeit(self.stelle))
        x = self._x(self.pos, r)                                   # Positionslinie
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.drawLine(QPointF(x, r.top() - 2), QPointF(x, r.bottom() + 2))
        if self._maus_x is not None and not self.klein and r.left() <= self._maus_x <= r.right():
            s = (self._maus_x - r.left()) / r.width() * self.laenge
            p.setPen(QPen(alpha("#ffffff", 0.35), 1, Qt.DotLine))
            p.drawLine(QPointF(self._maus_x, r.top()), QPointF(self._maus_x, r.bottom()))
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(self._maus_x + 4, r.top(), 80, 16), Qt.AlignLeft, _zeit(s))
