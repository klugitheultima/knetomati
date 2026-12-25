"""Zeichen-Widgets für das Cyberpunk-/Mesh-Aussehen: Netz-Hintergrund, organische Flächen, Logo, Icons, Glow.

Alles hier ist reine Optik. Farben kommen aus ``app.theme``; Funktionen der Oberfläche bleiben unberührt.
"""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QEasingCurve, QLineF, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, QObject, QEvent
from PySide6.QtGui import (QImage, QRegion, QBrush, QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect, QWidget

from app.theme import FARBEN

ORANGE = QColor(FARBEN["accent"])
CYAN = QColor(FARBEN["cyan"])
MAGENTA = QColor(FARBEN["magenta"])
TEXT = QColor(FARBEN["text"])


def alpha(farbe: QColor | str, a: float) -> QColor:
    """Farbe mit Deckkraft 0..1."""
    c = QColor(farbe)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


# ---------------------------------------------------------------------------------------------- Formen
def organisch(r: QRectF, tl=0.0, tr=0.0, br=0.0, bl=0.0) -> QPainterPath:
    """Rechteck mit je Ecke: >0 weiche Rundung, <0 angeschnittene (abgeschrägte) Ecke, 0 spitz."""
    lim = min(r.width(), r.height()) / 2
    tl, tr, br, bl = (math.copysign(min(abs(v), lim), v) for v in (tl, tr, br, bl))
    x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
    k = 0.5523
    p = QPainterPath()

    def ecke(vor, spitze, nach, mass):
        if mass > 0:
            p.lineTo(vor)
            c1 = QPointF(vor.x() + (spitze.x() - vor.x()) * k, vor.y() + (spitze.y() - vor.y()) * k)
            c2 = QPointF(nach.x() + (spitze.x() - nach.x()) * k, nach.y() + (spitze.y() - nach.y()) * k)
            p.cubicTo(c1, c2, nach)
        elif mass < 0:
            p.lineTo(vor)
            p.lineTo(nach)
        else:
            p.lineTo(spitze)

    p.moveTo(x0 + abs(tl), y0)
    ecke(QPointF(x1 - abs(tr), y0), QPointF(x1, y0), QPointF(x1, y0 + abs(tr)), tr)
    ecke(QPointF(x1, y1 - abs(br)), QPointF(x1, y1), QPointF(x1 - abs(br), y1), br)
    ecke(QPointF(x0 + abs(bl), y1), QPointF(x0, y1), QPointF(x0, y1 - abs(bl)), bl)
    ecke(QPointF(x0, y0 + abs(tl)), QPointF(x0, y0), QPointF(x0 + abs(tl), y0), tl)
    p.closeSubpath()
    return p


def sechseck(mitte: QPointF, radius: float, drehung=0.0) -> QPolygonF:
    pts = [QPointF(mitte.x() + radius * math.cos(math.radians(60 * i + drehung)),
                   mitte.y() + radius * math.sin(math.radians(60 * i + drehung))) for i in range(6)]
    return QPolygonF(pts)


# Stil je Rolle: (tl, tr, br, bl), Füllung (oben-links, unten-rechts), Rand-Stärke 0..1, Ornament-Ecke
STILE = {
    "kopf": ((24, 8, 24, 8), 1.0, None),
    "fuss": ((8, 22, 8, 22), 0.8, None),
    "seite": ((10, 30, 10, 30), 0.9, None),
    "seiter": ((30, 10, 30, 10), 0.9, "ol"),
    "karte": ((26, -16, 26, 8), 1.0, None),
    "spalte": ((20, 20, 20, -14), 0.8, None),
    "leiste": ((8, 20, 8, 20), 0.7, None),
    "leiste_u": ((20, 8, 20, 8), 0.7, None),
    "buehne": ((30, -20, 30, 12), 1.0, None),
    "kapsel": ((34, 34, 34, 34), 1.0, None),
    "panel": ((14, 14, 14, 14), 0.7, None),
}


def male_flaeche(w: QWidget, rolle: str, hell=False):
    """Zeichnet die organische Fläche einer Rolle als Hintergrund von ``w`` (Füllung, Neon-Rand, Ornament)."""
    dpr = w.devicePixelRatioF()
    schluessel = (w.width(), w.height(), rolle, dpr)
    zw = getattr(w, "_flaechen_cache", None)
    if zw is None or zw[0] != schluessel:                       # nur bei neuer Größe neu zeichnen (spart CPU)
        pm = QPixmap(int(w.width() * dpr), int(w.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        _male_flaeche_roh(pm, w.rect(), rolle)
        zw = (schluessel, pm)
        w._flaechen_cache = zw
    q = QPainter(w)
    q.drawPixmap(0, 0, zw[1])
    q.end()


def _male_flaeche_roh(ziel, rect, rolle):
    ecken, rand_st, orn = STILE.get(rolle, STILE["panel"])
    p = QPainter(ziel)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(rect).adjusted(1, 1, -1, -1)
    pfad = organisch(r, *ecken)
    f = QLinearGradient(r.topLeft(), r.bottomRight())
    f.setColorAt(0, QColor(40, 28, 74, 228))
    f.setColorAt(0.55, QColor(27, 19, 50, 234))
    f.setColorAt(1, QColor(20, 13, 38, 240))
    p.fillPath(pfad, f)
    # weiches Farbleuchten in zwei Ecken
    p.save()
    p.setClipPath(pfad)
    g = QRadialGradient(r.topLeft() + QPointF(r.width() * 0.1, 0), max(r.width(), r.height()) * 0.55)
    g.setColorAt(0, alpha(CYAN, 0.07))
    g.setColorAt(1, alpha(CYAN, 0))
    p.fillRect(r, g)
    g2 = QRadialGradient(r.bottomRight(), max(r.width(), r.height()) * 0.5)
    g2.setColorAt(0, alpha(MAGENTA, 0.07))
    g2.setColorAt(1, alpha(MAGENTA, 0))
    p.fillRect(r, g2)
    if orn:
        _ornament(p, r, orn)
    p.restore()
    # Neon-Rand mit Verlauf
    rg = QLinearGradient(r.topLeft(), r.bottomRight())
    rg.setColorAt(0, alpha(CYAN, 0.42 * rand_st))
    rg.setColorAt(0.5, alpha("#8b6cff", 0.26 * rand_st))
    rg.setColorAt(1, alpha(MAGENTA, 0.42 * rand_st))
    p.setPen(QPen(QBrush(rg), 1.2))
    p.setBrush(Qt.NoBrush)
    p.drawPath(pfad)
    if rolle in ("kopf", "fuss", "kapsel"):                      # zweiter, weicher Leuchtrand
        wg = QLinearGradient(r.topLeft(), r.topRight() if rolle != "kapsel" else r.bottomLeft())
        wg.setColorAt(0, alpha(CYAN, 0.0))
        wg.setColorAt(0.2, alpha(CYAN, 0.10))
        wg.setColorAt(0.8, alpha(MAGENTA, 0.10))
        wg.setColorAt(1, alpha(MAGENTA, 0.0))
        p.setPen(QPen(QBrush(wg), 4.5))
        p.drawPath(pfad)
    p.end()


def _ornament(p: QPainter, r: QRectF, ecke: str):
    """Kleines Low-Poly-Dreiecksnetz in einer Ecke (sehr dezent)."""
    u = min(60.0, min(r.width(), r.height()) * 0.45)
    if u < 24:
        return
    rechts = ecke[1] == "r"
    oben = ecke[0] in ("o",)
    x0 = r.right() if rechts else r.left()
    y0 = r.top() if oben else r.bottom()
    sx = -1 if rechts else 1
    sy = 1 if oben else -1
    pts = [(0, 0), (1.0, 0.1), (0.55, 0.55), (0.05, 1.0), (1.0, 0.8), (0.35, 0.18), (1.35, 0.4)]
    P = [QPointF(x0 + sx * a * u, y0 + sy * b * u) for a, b in pts]
    p.setPen(QPen(alpha(CYAN, 0.16), 1))
    for i, j in ((0, 1), (1, 2), (2, 3), (0, 2), (2, 4), (1, 4), (0, 5), (5, 2), (1, 6), (4, 6), (5, 1)):
        p.drawLine(P[i], P[j])
    p.setPen(Qt.NoPen)
    p.setBrush(alpha(MAGENTA, 0.07))
    p.drawPolygon(QPolygonF([P[0], P[1], P[2]]))
    p.setBrush(alpha(CYAN, 0.06))
    p.drawPolygon(QPolygonF([P[2], P[4], P[1]]))
    p.setBrush(alpha(CYAN, 0.35))
    for i in (1, 2, 4):
        p.drawEllipse(P[i], 1.6, 1.6)


class Flaeche(QFrame):
    """Organisch geformte, leuchtumrandete Fläche. Die Form hängt an der Eigenschaft ``rolle`` (siehe STILE)."""

    def __init__(self, rolle="panel"):
        super().__init__()
        self.setProperty("rolle", rolle)
        self.setObjectName(rolle)

    def paintEvent(self, e):
        male_flaeche(self, self.property("rolle") or "panel")


# ---------------------------------------------------------------------------------------------- Hintergrund
class MeshHintergrund(QWidget):
    """Tiefer Violett-Verlauf mit feinem Low-Poly-Netz (Alpha ~6–12 %).

    Das Netz wird einmal je Fenstergröße in ein Pixmap vorgerendert und nur ganz langsam verschoben (Driften, 8 fps,
    ein einziger Blit je Bild) – dadurch bleibt die CPU-Last bei ruhendem Fenster minimal. Pausiert, wenn unsichtbar.
    """

    SPALTEN, ZEILEN = 15, 10
    FPS = 1.5
    RAND = 48                                            # Überstand des Pixmaps für die Drift

    def __init__(self):
        super().__init__()
        self._rnd_seed = 11
        self._cache: QImage | None = None
        self._luecken: QRegion | None = None
        self._t = 0.0
        self._an = True
        self._timer = QTimer(self)
        self._timer.setInterval(int(1000 / self.FPS))
        self._timer.timeout.connect(self._tick)

    # --- Steuerung
    def animation(self, an: bool):
        self._an = an
        if an and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()

    def showEvent(self, e):
        super().showEvent(e)
        if self._an:
            self._timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._timer.stop()

    def _tick(self):
        w = self.window()
        if not self.isVisible() or (w is not None and w.isMinimized()):
            return
        self._t += 1.0 / self.FPS
        self._ticks = getattr(self, "_ticks", 0) + 1
        if self._luecken is None or self._ticks % 40 == 0:
            self._luecken = self._berechne_luecken()
        if not self._luecken.isEmpty():
            self.update(self._luecken)          # nur die Lücken zwischen den Panels neu malen (Panels sind fast deckend)

    def _berechne_luecken(self) -> QRegion:
        reg = QRegion(self.rect())
        for w in self.findChildren(QWidget):
            if not w.isVisible():
                continue
            if isinstance(w, Flaeche) or hasattr(w, "_flaechen_cache") or "WebEngineView" in type(w).__name__:
                reg = reg.subtracted(QRegion(QRect(w.mapTo(self, QPoint(0, 0)), w.size()).adjusted(8, 8, -8, -8)))
        return reg

    def resizeEvent(self, e):
        self._cache = None
        self._luecken = None
        super().resizeEvent(e)

    # --- Vorrendern
    def _vorrendern(self) -> QImage:
        m = self.RAND
        w, h = self.width() + 2 * m, self.height() + 2 * m
        pm = QImage(w, h, QImage.Format_RGB32)
        pm.fill(QColor(FARBEN["bg"]))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, w * 0.6, h)
        g.setColorAt(0, QColor("#0d0818"))
        g.setColorAt(0.5, QColor("#140d26"))
        g.setColorAt(1, QColor("#1d1134"))
        p.fillRect(0, 0, w, h, g)
        for (fx, fy, rad, farbe, a) in ((0.08, 0.05, 0.55, "#5a2bd6", 0.20), (0.95, 0.95, 0.5, "#ff2bd6", 0.10),
                                        (0.62, 0.0, 0.35, "#00f0ff", 0.05), (0.02, 0.95, 0.55, "#ff8a2a", 0.11)):
            rg = QRadialGradient(w * fx, h * fy, max(w, h) * rad)
            rg.setColorAt(0, alpha(farbe, a))
            rg.setColorAt(1, alpha(farbe, 0))
            p.fillRect(0, 0, w, h, rg)
        rnd = random.Random(self._rnd_seed)
        S, Z = self.SPALTEN, self.ZEILEN
        zx, zy = w / (S - 3), h / (Z - 3)
        pts = [[QPointF((i - 1 + rnd.uniform(-.38, .38)) * zx, (j - 1 + rnd.uniform(-.38, .38)) * zy) for i in range(S)]
               for j in range(Z)]
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(Qt.NoPen)
        for j in range(Z - 1):
            for i in range(S - 1):
                a, b, c, d = pts[j][i], pts[j][i + 1], pts[j + 1][i + 1], pts[j + 1][i]
                tris = ((a, b, c), (a, c, d)) if (i + j) % 2 else ((a, b, d), (b, c, d))
                for tri in tris:
                    f1, f2 = rnd.random(), rnd.random()
                    if f1 < 0.45:
                        continue
                    farbe = CYAN if f2 < 0.55 else (MAGENTA if f2 < 0.8 else "#7a5cff")
                    p.setBrush(alpha(farbe, 0.010 + 0.032 * f1))
                    p.drawPolygon(QPolygonF(list(tri)))
        p.setRenderHint(QPainter.Antialiasing, True)
        lin_c, lin_m = [], []
        for j in range(Z):
            for i in range(S):
                a = pts[j][i]
                nb = []
                if i + 1 < S:
                    nb.append(pts[j][i + 1])
                if j + 1 < Z:
                    nb.append(pts[j + 1][i])
                    if i + 1 < S and (i + j) % 2:
                        nb.append(pts[j + 1][i + 1])
                    elif i > 0:
                        nb.append(pts[j + 1][i - 1])
                (lin_m if (i * 7 + j * 3) % 9 == 0 else lin_c).extend(QLineF(a, b) for b in nb)
        p.setPen(QPen(alpha(CYAN, 0.075), 1))
        p.drawLines(lin_c)
        p.setPen(QPen(alpha(MAGENTA, 0.06), 1))
        p.drawLines(lin_m)
        p.setPen(Qt.NoPen)
        for j in range(Z):
            for i in range(S):
                if (i * 5 + j * 11) % 4:
                    continue
                p.setBrush(alpha(CYAN, 0.09))
                p.drawEllipse(pts[j][i], 1.8, 1.8)
                if (i + j) % 7 == 0:
                    p.setBrush(alpha(MAGENTA if (i + j) % 2 else CYAN, 0.06))
                    p.drawEllipse(pts[j][i], 6.0, 6.0)
        # große Sechseck-Ornamente
        p.setBrush(Qt.NoBrush)
        for (fx, fy, rad, farbe, a, dr) in ((0.93, 0.88, 210, CYAN, 0.07, 10), (0.935, 0.885, 150, MAGENTA, 0.06, 10),
                                            (0.07, 0.12, 170, MAGENTA, 0.045, 25), (0.5, 1.02, 120, CYAN, 0.04, 0)):
            p.setPen(QPen(alpha(farbe, a), 1.4))
            p.drawPolygon(sechseck(QPointF(w * fx, h * fy), rad, dr))
        p.end()
        return pm

    def paintEvent(self, e):
        if self._cache is None:
            self._cache = self._vorrendern()
        m = self.RAND
        ox = m + 0.8 * m * math.sin(self._t * 0.07)
        oy = m + 0.8 * m * math.sin(self._t * 0.055 + 1.3)
        p = QPainter(self)
        p.setClipRegion(e.region())
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.drawImage(0, 0, self._cache, int(ox), int(oy), self.width(), self.height())
        p.end()


# ---------------------------------------------------------------------------------------------- Logo
class LogoWidget(QWidget):
    """„Knet-O-MatI“: K am Anfang und I am Ende orange (= KI umrahmt das Wort), Rest hell; davor die Knetkugel.

    Das I am Ende ist selbst gezeichnet, mit Querstrichen (Serifen) oben und unten: so ist es eindeutig ein großes I und kein kleines l."""

    TEXT = "Knet-O-MatI"

    def __init__(self):
        super().__init__()
        self.setObjectName("logo")
        f = QFont("DejaVu Sans")
        f.setPixelSize(25)
        f.setBold(True)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 0.3)
        f.setKerning(True)
        self._font = f
        fm = QFontMetricsF(f)
        self._pfad = QPainterPath()
        self._pfad.addText(QPointF(0, 0), f, self.TEXT)          # ein durchgehendes Wort, mit Kerning
        gr = self._pfad.boundingRect()
        self._breite = gr.right()
        # Grenzen der orangen Buchstaben: K vorn; das I hinten wird selbst gezeichnet (mit Serifen), damit es nicht wie ein „l“ aussieht
        k_ende = fm.horizontalAdvance("K")
        i_anf = fm.horizontalAdvance("Knet-O-Mat") - 0.5
        self._hell_weg = QPainterPath()                       # was von der Schrift nicht hell gemalt wird: K und das alte I
        self._hell_weg.addRect(QRectF(-10, -40, k_ende + 10, 60))
        self._hell_weg.addRect(QRectF(i_anf, -40, self._breite - i_anf + 30, 60))
        self._orange = QPainterPath()
        self._orange.addRect(QRectF(-10, -40, k_ende + 10, 60))
        stamm = self._pfad.intersected(self._schnitt(i_anf)).boundingRect()      # der Stamm des Schrift-I
        sw, dick = stamm.width() * 2.5, max(2.0, stamm.width() * 0.34)
        mitte = stamm.center().x() + 3.0                      # etwas Luft zum „t“
        self._i = QPainterPath()
        self._i.addRect(QRectF(mitte - stamm.width() / 2, stamm.top(), stamm.width(), stamm.height()))
        for y in (stamm.top(), stamm.bottom() - dick):        # Querstriche oben und unten
            self._i.addRoundedRect(QRectF(mitte - sw / 2, y, sw, dick), 0.9, 0.9)
        self._i = self._i.simplified()
        self._breite = max(self._breite, mitte + sw / 2)
        self.setFixedSize(QSize(int(self._breite) + 56, 42))

    def _schnitt(self, ab: float) -> QPainterPath:
        p = QPainterPath()
        p.addRect(QRectF(ab, -60, 200, 120))
        return p

    def sizeHint(self):
        return self.size()

    def _leuchten(self, p: QPainter, pfad: QPainterPath, g: QLinearGradient):
        for breite, a in ((7, 0.08), (4.5, 0.14), (2.4, 0.30)):
            p.setPen(QPen(alpha(ORANGE, a), breite, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(pfad)
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPath(pfad)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        _knetkugel(p, QPointF(20, 21), 15)
        p.translate(46, 29)
        g = QLinearGradient(0, -24, 0, 2)
        g.setColorAt(0, QColor("#ffb45a"))
        g.setColorAt(1, QColor("#ff7a1a"))
        # helle Buchstaben
        p.save()
        weg = QPainterPath()
        weg.addRect(QRectF(-20, -50, self._breite + 60, 90))
        p.setClipPath(weg.subtracted(self._hell_weg))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#f1eeff"))
        p.drawPath(self._pfad)
        p.restore()
        # orange K und I mit Neon-Glow
        p.save()
        p.setClipPath(self._orange)
        self._leuchten(p, self._pfad, g)
        p.restore()
        self._leuchten(p, self._i, g)
        p.end()


def _knetkugel(p: QPainter, c: QPointF, r: float):
    """Markenzeichen: eine Knetkugel als Low-Poly-Netz – orange Facetten, cyane Drähte, weich leuchtend."""
    p.save()
    for rad, a in ((r * 2.0, 0.16), (r * 1.5, 0.22)):
        g = QRadialGradient(c, rad)
        g.setColorAt(0, alpha(ORANGE, a))
        g.setColorAt(1, alpha(ORANGE, 0))
        p.fillRect(QRectF(c.x() - rad, c.y() - rad, 2 * rad, 2 * rad), g)
    radien = (1.0, 0.86, 1.06, 0.92, 1.0, 0.84, 1.04)
    ring = []
    for i, rr in enumerate(radien):
        w = math.radians(-100 + i * 360 / len(radien))
        ring.append(QPointF(c.x() + r * rr * math.cos(w), c.y() + r * rr * math.sin(w)))
    mitte = QPointF(c.x() - r * 0.18, c.y() - r * 0.12)
    p.setPen(QPen(alpha("#07070f", 0.5), 0.6))
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        licht = 0.5 + 0.5 * math.cos(math.radians(-100 + (i + 0.5) * 360 / len(ring)) + math.radians(130))
        farbe = QColor("#ff9a3c" if licht > 0.55 else "#ff7a1a")
        farbe = farbe.lighter(100 + int(70 * (licht - 0.5))) if licht > 0.5 else farbe.darker(100 + int(110 * (0.5 - licht)))
        p.setBrush(farbe)
        p.drawPolygon(QPolygonF([mitte, a, b]))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(alpha(CYAN, 0.95), 1.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolygon(QPolygonF(ring))
    p.setPen(QPen(alpha(CYAN, 0.45), 0.8))
    for q in ring:
        p.drawLine(mitte, q)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#e8fdff"))
    for q in ring[::2] + [mitte]:
        p.drawEllipse(q, 1.3, 1.3)
    p.restore()


def male_ablage_symbol(p: QPainter, c: QPointF, aktiv=False):
    """Zwei ineinanderliegende Sechsecke mit Netzlinien und Pfeil nach unten – „hier hineinziehen“."""
    farbe = ORANGE if aktiv else CYAN
    g = QRadialGradient(c, 60)
    g.setColorAt(0, alpha(farbe, 0.28))
    g.setColorAt(1, alpha(farbe, 0))
    p.fillRect(QRectF(c.x() - 60, c.y() - 60, 120, 120), g)
    aussen, innen = sechseck(c, 34, 30), sechseck(c, 20, 30)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(alpha(farbe, 0.8), 1.6))
    p.drawPolygon(aussen)
    p.setPen(QPen(alpha(MAGENTA, 0.55), 1.2))
    p.drawPolygon(innen)
    p.setPen(QPen(alpha(farbe, 0.35), 1))
    for i in range(6):
        p.drawLine(aussen.at(i), innen.at(i))
    p.setPen(QPen(QColor("#ffb066") if aktiv else QColor("#e9e6ff"), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawLine(QPointF(c.x(), c.y() - 9), QPointF(c.x(), c.y() + 8))
    p.drawLine(QPointF(c.x() - 7, c.y() + 1), QPointF(c.x(), c.y() + 9))
    p.drawLine(QPointF(c.x() + 7, c.y() + 1), QPointF(c.x(), c.y() + 9))


# ---------------------------------------------------------------------------------------------- Icons
def male_icon(p: QPainter, art: str, mitte: QPointF, groesse: float, farbe: QColor, leuchten=False):
    """Zeichnet ein kleines Linien-Icon (Neon-Stil) für die Navigation."""
    s = groesse / 2
    p.save()
    p.translate(mitte)
    p.setBrush(Qt.NoBrush)
    stifte = [(QPen(farbe, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))]
    if leuchten:
        stifte.insert(0, QPen(alpha(farbe, 0.22), 5.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    pfad = QPainterPath()
    P = QPointF
    if art == "auftraege":                       # Liste in Sechseck-Ecken
        pfad.addPolygon(sechseck(P(0, 0), s, 30))
        for y in (-0.38, 0.0, 0.38):
            pfad.moveTo(P(-0.42 * s, y * s))
            pfad.lineTo(P(0.42 * s, y * s))
    elif art == "werkstatt":                      # Knetklumpen mit Fingerabdruck
        pfad.moveTo(P(-s * 0.9, s * 0.35))
        pfad.cubicTo(P(-s * 1.1, -s * 0.5), P(-s * 0.2, -s * 1.1), P(s * 0.4, -s * 0.8))
        pfad.cubicTo(P(s * 1.1, -s * 0.6), P(s * 1.2, s * 0.5), P(s * 0.5, s * 0.8))
        pfad.cubicTo(P(0, s * 1.05), P(-s * 0.6, s * 0.9), P(-s * 0.9, s * 0.35))
        pfad.moveTo(P(-s * 0.3, s * 0.1))
        pfad.cubicTo(P(-s * 0.2, -s * 0.35), P(s * 0.35, -s * 0.35), P(s * 0.35, s * 0.05))
        pfad.cubicTo(P(s * 0.35, s * 0.3), P(0, s * 0.4), P(0, s * 0.1))
    elif art == "ansicht":                        # Drahtgitter-Würfel
        a, b = s * 0.55, s * 0.2
        pfad.addPolygon(QPolygonF([P(-s * .8, -b), P(0, -s), P(s * .8, -b), P(s * .8, s * .55), P(0, s), P(-s * .8, s * .55)]))
        pfad.moveTo(P(-s * .8, -b))
        pfad.lineTo(P(0, a * .2))
        pfad.lineTo(P(s * .8, -b))
        pfad.moveTo(P(0, a * .2))
        pfad.lineTo(P(0, s))
    elif art == "abnahme":                        # Haken im Sechseck
        pfad.addPolygon(sechseck(P(0, 0), s, 0))
        pfad.moveTo(P(-s * .42, 0))
        pfad.lineTo(P(-s * .1, s * .35))
        pfad.lineTo(P(s * .45, -s * .3))
    elif art == "projekt":                        # gestapelte Netz-Ebenen
        for dy in (-0.55, 0.0, 0.55):
            pfad.addPolygon(QPolygonF([P(-s, dy * s), P(0, (dy - 0.45) * s), P(s, dy * s), P(0, (dy + 0.45) * s)]))
    elif art == "bibliothek":                     # offene Box
        pfad.addPolygon(QPolygonF([P(-s * .9, -s * .3), P(0, -s * .85), P(s * .9, -s * .3), P(s * .9, s * .55), P(0, s), P(-s * .9, s * .55)]))
        pfad.moveTo(P(0, s)); pfad.lineTo(P(0, s * .05))
        pfad.moveTo(P(-s * .9, -s * .3)); pfad.lineTo(P(0, s * .05)); pfad.lineTo(P(s * .9, -s * .3))
    elif art == "wissen":                         # Knotenmuster
        kn = [P(-s * .8, s * .3), P(-s * .3, -s * .7), P(s * .5, -s * .45), P(s * .85, s * .35), P(0, s * .8), P(0, 0)]
        for a, b in ((0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (5, 0), (5, 1), (5, 2), (5, 3), (5, 4)):
            pfad.moveTo(kn[a]); pfad.lineTo(kn[b])
        for q in kn:
            pfad.addEllipse(q, s * .13, s * .13)
    elif art == "einstellungen":                  # Zahnrad
        import math
        pfad.addEllipse(P(0, 0), s * .32, s * .32)
        pfad.addEllipse(P(0, 0), s * .62, s * .62)
        for i in range(8):
            w = i * math.pi / 4
            pfad.moveTo(P(math.cos(w) * s * .62, math.sin(w) * s * .62))
            pfad.lineTo(P(math.cos(w) * s * .95, math.sin(w) * s * .95))
    else:                                         # chat: Sprechblase
        pfad.moveTo(P(-s * .9, -s * .3))
        pfad.cubicTo(P(-s * .9, -s * .95), P(s * .9, -s * .95), P(s * .9, -s * .3))
        pfad.cubicTo(P(s * .9, s * .35), P(s * .3, s * .45), P(-s * .1, s * .45))
        pfad.lineTo(P(-s * .55, s * .9))
        pfad.lineTo(P(-s * .5, s * .35))
        pfad.cubicTo(P(-s * .8, s * .25), P(-s * .9, 0), P(-s * .9, -s * .3))
    for st in stifte:
        p.setPen(st)
        p.drawPath(pfad)
    p.restore()


# ---------------------------------------------------------------------------------------------- Glow
def glow(widget: QWidget, farbe=ORANGE, radius=18, a=0.55) -> QGraphicsDropShadowEffect:
    e = QGraphicsDropShadowEffect(widget)
    e.setOffset(0, 0)
    e.setBlurRadius(radius)
    e.setColor(alpha(farbe, a))
    widget.setGraphicsEffect(e)
    return e


class GlowKnopf(QObject):
    """Orange Leuchten um einen Knopf: ruhig, stärker bei Hover, pulsierend solange ``puls(True)`` gesetzt ist."""

    RUHE, HOVER = 14.0, 30.0

    def __init__(self, knopf: QWidget, farbe=ORANGE):
        super().__init__(knopf)
        self.knopf = knopf
        self.farbe = QColor(farbe)
        self.effekt = glow(knopf, farbe, self.RUHE, 0.42)
        self._hover = False
        self._pulsiert = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(260)
        self._anim.valueChanged.connect(self._setze)
        self._puls = QVariantAnimation(self)
        self._puls.setStartValue(0.0)
        self._puls.setEndValue(1.0)
        self._puls.setDuration(1500)
        self._puls.setLoopCount(-1)
        self._puls.setEasingCurve(QEasingCurve.InOutSine)
        self._puls.valueChanged.connect(self._pulsschritt)
        knopf.installEventFilter(self)
        knopf._glow = self

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.EnabledChange:                   # deaktivierte Knöpfe leuchten nicht
            self.effekt.setEnabled(self.knopf.isEnabled())
        if ev.type() in (QEvent.Enter, QEvent.Leave) and not self._pulsiert:
            self._hover = ev.type() == QEvent.Enter
            self._anim.stop()
            self._anim.setStartValue(self.effekt.blurRadius())
            self._anim.setEndValue(self.HOVER if self._hover else self.RUHE)
            self._anim.start()
        return False

    def _setze(self, v):
        self.effekt.setBlurRadius(float(v))
        self.effekt.setColor(alpha(self.farbe, 0.42 + 0.3 * (float(v) - self.RUHE) / (self.HOVER - self.RUHE)))

    def _pulsschritt(self, v):
        # Kosinus-Welle: sanft hoch und wieder runter, ohne Richtungswechsel der Animation
        w = 0.5 - 0.5 * math.cos(float(v) * 2 * math.pi)
        self.effekt.setBlurRadius(self.RUHE + (44 - self.RUHE) * w)
        self.effekt.setColor(alpha(self.farbe, 0.40 + 0.5 * w))

    def puls(self, an: bool):
        if an == self._pulsiert:
            return
        self._pulsiert = an
        if an:
            self._puls.setEasingCurve(QEasingCurve.Linear)
            self._puls.start()
        else:
            self._puls.stop()
            self._setze(self.HOVER if self.knopf.underMouse() else self.RUHE)


# ---------------------------------------------------------------------------------------------- Umbruch-Layout
from PySide6.QtCore import QRect, QSize as _QSize  # noqa: E402
from PySide6.QtWidgets import QLayout, QSizePolicy  # noqa: E402


class FlowLayout(QLayout):
    """Ordnet Widgets nebeneinander an und bricht in die nächste Zeile um (Werkzeugleisten, schmale Fenster)."""

    def __init__(self, parent=None, abstand=4):
        super().__init__(parent)
        self._items = []
        self._abstand = abstand

    def addItem(self, item):
        self._items.append(item)

    def addStretch(self, *_):          # API-Kompatibilität zu QBoxLayout: nichts zu tun
        pass

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._lege(QRect(0, 0, w, 0), False)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._lege(r, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        gr = _QSize(0, 0)
        for it in self._items:
            gr = gr.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return gr + _QSize(m.left() + m.right(), m.top() + m.bottom())

    def _lege(self, r, setzen):
        m = self.contentsMargins()
        feld = r.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, zeile = feld.x(), feld.y(), 0
        for it in self._items:
            if it.isEmpty():
                continue
            sh = it.sizeHint()
            if sh.width() > feld.width() > 0:            # breiter als die ganze Zeile: auf Zeilenbreite begrenzen
                sh = _QSize(max(feld.width(), it.minimumSize().width()), it.heightForWidth(feld.width())
                            if it.hasHeightForWidth() else sh.height())
            if x + sh.width() > feld.right() + 1 and zeile > 0:
                x, y, zeile = feld.x(), y + zeile + self._abstand, 0
            if setzen:
                it.setGeometry(QRect(x, y, sh.width(), sh.height()))
            x += sh.width() + self._abstand
            zeile = max(zeile, sh.height())
        return y + zeile - r.y() + m.bottom()


# ---------------------------------------------------------------------------------------------- Knetkugel (Blickfang)
class KugelWidget(QWidget):
    """Große, langsam rotierende Low-Poly-Knetkugel (2D-Projektion) mit Cyan-Drähten und Orange-Leuchten."""

    FPS = 5

    def __init__(self, groesse=170):
        super().__init__()
        self.setFixedSize(groesse, groesse)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        rnd = random.Random(5)
        # Ikosaeder, einmal unterteilt, Radius leicht „geknetet“
        t = (1 + 5 ** 0.5) / 2
        v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
             (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
        f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
             (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
             (8, 6, 7), (9, 8, 1)]
        v = [tuple(c / math.sqrt(sum(q * q for q in p)) for c in p) for p in v]
        cache = {}

        def mitte(a, b):
            k = (min(a, b), max(a, b))
            if k not in cache:
                m = tuple((v[a][i] + v[b][i]) / 2 for i in range(3))
                n = math.sqrt(sum(q * q for q in m))
                v.append(tuple(c / n for c in m))
                cache[k] = len(v) - 1
            return cache[k]
        tris = []
        for a, b, c in f:
            ab, bc, ca = mitte(a, b), mitte(b, c), mitte(c, a)
            tris += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        self._v = [tuple(c * (1 + rnd.uniform(-0.13, 0.13)) for c in p) for p in v]
        self._tris = tris
        self._w = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(int(1000 / self.FPS))
        self._timer.timeout.connect(self._tick)

    def showEvent(self, e):
        super().showEvent(e)
        self._timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._timer.stop()

    def _tick(self):
        w = self.window()
        if self.isVisible() and not (w is not None and w.isMinimized()):
            self._w += 0.35 / self.FPS
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r0 = self.width() / 2
        c = QPointF(r0, r0)
        g = QRadialGradient(c, r0)
        g.setColorAt(0.35, alpha(ORANGE, 0.30))
        g.setColorAt(0.7, alpha(MAGENTA, 0.08))
        g.setColorAt(1, alpha(ORANGE, 0))
        p.fillRect(self.rect(), g)
        ca, sa = math.cos(self._w), math.sin(self._w)
        cb, sb = math.cos(0.45), math.sin(0.45)

        def proj(q):
            x, y, z = q
            x, z = x * ca + z * sa, -x * sa + z * ca             # um Y drehen
            y, z = y * cb - z * sb, y * sb + z * cb               # leicht kippen
            return x, y, z
        pv = [proj(q) for q in self._v]
        rad = r0 * 0.66
        flaechen = []
        for a, b, cc in self._tris:
            pa, pb, pc = pv[a], pv[b], pv[cc]
            z = (pa[2] + pb[2] + pc[2]) / 3
            ux, uy, uz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
            vx, vy, vz = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            n = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
            licht = (-nx * 0.45 - ny * 0.6 + nz * 0.66) / n
            flaechen.append((z, licht, (pa, pb, pc)))
        flaechen.sort(key=lambda t: t[0])
        for z, licht, pts in flaechen:
            if z < -0.15:                                          # Rückseite nur als Drahtgitter
                poly = QPolygonF([QPointF(c.x() + q[0] * rad, c.y() - q[1] * rad) for q in pts])
                p.setPen(QPen(alpha(CYAN, 0.10), 0.8))
                p.setBrush(Qt.NoBrush)
                p.drawPolygon(poly)
                continue
            l = max(0.0, min(1.0, 0.5 + 0.5 * licht))
            farbe = QColor("#ff8a2a")
            farbe = farbe.lighter(100 + int(120 * (l - 0.4))) if l > 0.4 else farbe.darker(100 + int(260 * (0.4 - l)))
            poly = QPolygonF([QPointF(c.x() + q[0] * rad, c.y() - q[1] * rad) for q in pts])
            p.setPen(QPen(alpha(CYAN, 0.55), 0.9))
            p.setBrush(farbe)
            p.drawPolygon(poly)
        p.end()
