"""Einfache Bildbearbeitung für die Werkstatt: anzeigen, zuschneiden, drehen/spiegeln, Markierungen mit Text.

Vorbild: Cut-O-Mat (canvas/) – hier bewusst klein gehalten (Prototyp).
"""

from __future__ import annotations

import copy

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QTransform

from app import bildwerkzeuge
from PySide6.QtWidgets import QWidget

from app.theme import FARBEN

ORANGE = QColor(FARBEN["accent"])


class BildCanvas(QWidget):
    geaendert = Signal()                  # Bild oder Markierungen verändert
    markierung_gewaehlt = Signal(int)     # Index oder -1
    zuschnitt_bereit = Signal(bool)
    anpassung_geaendert = Signal()        # Regler-Vorschau (Helligkeit …) hat sich geändert
    blaettern = Signal(int)               # ← / → ohne Zusatztaste: voriges / nächstes Bild (Werkstatt-Bildleiste)
    farbe_aufgenommen = Signal(QColor, bool)   # Pipette: Farbe aus dem Bild, True = vom Pipetten-Werkzeug (nicht Alt-Klick)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 300)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.bild = QImage()
        self.markierungen: list[dict] = []     # {"rect":[x,y,w,h], "text":str} in Bildpixeln
        self.modus = "schieben"                # schieben (ohne Werkzeug) | zuschneiden | markieren | pinsel | radierer | pipette | anpassen
        self._leertaste = False                # Leertaste gedrückt: Ziehen verschiebt das Bild (in jedem Werkzeug)
        self.beschaeftigt_text = ""            # steht groß über dem Bild, solange etwas im Hintergrund läuft
        self.pinsel_groesse = 30               # Durchmesser in Bildpixeln
        self.pinsel_farbe = QColor(ORANGE)
        self._maus: QPointF | None = None      # Mausposition im Widget (für den Pinsel-Kreis)
        self._letzter: QPointF | None = None   # letzter Punkt des laufenden Pinselstrichs (Bildpixel)
        self._anp = (0, 0, 0)                  # Helligkeit, Kontrast, Sättigung (Vorschau, noch nicht angewendet)
        self._anp_vorschau: QImage | None = None
        self.zoom = 1.0
        self.versatz = QPointF(0, 0)
        self.auswahl = -1
        self._zug = None                       # (Startpunkt Bild, Startpunkt Widget, Art)
        self._rahmen: QRectF | None = None     # Zuschneiden / neue Markierung (Bildkoordinaten)
        self._undo: list = []
        self._redo: list = []
        self.geaendert_seit_laden = False
        self.bild_geaendert = False            # Pixel verändert (nicht nur Markierungen)

    # ---------- Zustand ----------
    def lade(self, pfad: str) -> bool:
        img = QImage(str(pfad))
        if img.isNull():
            return False
        self.bild = img.convertToFormat(QImage.Format_ARGB32)
        self.markierungen = []
        self._anp, self._anp_vorschau = (0, 0, 0), None
        self._undo.clear()
        self._redo.clear()
        self.auswahl = -1
        self._rahmen = None
        self.geaendert_seit_laden = False
        self.bild_geaendert = False
        self.einpassen()
        self.update()
        return True

    def hat_bild(self) -> bool:
        return not self.bild.isNull()

    def setze_modus(self, m: str):
        if self.modus == "anpassen" and m != "anpassen":
            self.anpassung_anwenden()                  # was man sieht, wird übernommen
        self.modus = m
        self._rahmen = None
        self.zuschnitt_bereit.emit(False)
        self._cursor_setzen()
        self.update()

    def _cursor_setzen(self):
        if self._leertaste:
            self.setCursor(Qt.OpenHandCursor)
        elif self.modus in ("pinsel", "radierer"):
            self.setCursor(Qt.BlankCursor)             # der Pinselkreis wird selbst gezeichnet
        elif self.modus in ("zuschneiden", "markieren", "pipette"):
            self.setCursor(Qt.CrossCursor)
        else:
            self.setCursor(Qt.OpenHandCursor)

    def setze_beschaeftigt(self, text: str = ""):
        """Zeigt einen Hinweis über dem Bild (z. B. beim Freistellen); leerer Text blendet ihn aus."""
        self.beschaeftigt_text = text
        self.update()

    # ---------- Pipette ----------
    def farbe_an(self, bx: float, by: float) -> QColor | None:
        """Farbe des Bildpunkts (Bildpixel) – None, wenn außerhalb oder durchsichtig."""
        if not self.hat_bild():
            return None
        x, y = int(bx), int(by)
        if not (0 <= x < self.bild.width() and 0 <= y < self.bild.height()):
            return None
        c = QColor.fromRgba(self.bild.pixel(x, y))
        if c.alpha() < 16:
            return None
        c.setAlpha(255)
        return c

    def farbe_aufnehmen(self, bx: float, by: float, vom_werkzeug: bool = True) -> bool:
        """Nimmt die Farbe an diesem Bildpunkt als Pinselfarbe auf."""
        c = self.farbe_an(bx, by)
        if c is None:
            return False
        self.pinsel_farbe = c
        self.farbe_aufgenommen.emit(c, vom_werkzeug)
        self.update()
        return True

    def _merke_roh(self):
        self._undo.append((self.bild.copy(), copy.deepcopy(self.markierungen)))
        del self._undo[:-40]
        self._redo.clear()

    def _merke(self):
        """Vor jeder Änderung aufrufen: legt einen Rückgängig-Schritt an (offene Regler-Änderung zuerst festschreiben)."""
        if self.anpassung_offen():
            self.anpassung_anwenden()
        self._merke_roh()

    # ---------- Helligkeit / Kontrast / Sättigung ----------
    def anpassung_offen(self) -> bool:
        return not bildwerkzeuge.ist_neutral(*self._anp)

    def setze_anpassung(self, hell: int, kontrast: int, saettigung: int):
        """Live-Vorschau (auf verkleinerter Kopie, damit die Regler flüssig bleiben); Bild selbst bleibt unberührt."""
        self._anp = (int(hell), int(kontrast), int(saettigung))
        if not self.hat_bild() or not self.anpassung_offen():
            self._anp_vorschau = None
        else:
            klein = self.bild
            if max(klein.width(), klein.height()) > 1024:
                klein = klein.scaled(1024, 1024, Qt.KeepAspectRatio, Qt.FastTransformation)
            self._anp_vorschau = bildwerkzeuge.anpassen(klein, *self._anp)
        self.anpassung_geaendert.emit()
        self.update()

    def anpassung_anwenden(self) -> bool:
        if not self.hat_bild() or not self.anpassung_offen():
            return False
        self._merke_roh()
        self.bild = bildwerkzeuge.anpassen(self.bild, *self._anp)
        self._anp, self._anp_vorschau = (0, 0, 0), None
        self._veraendert()
        self.anpassung_geaendert.emit()
        return True

    def anpassung_zuruecksetzen(self):
        self.setze_anpassung(0, 0, 0)

    # ---------- Pinsel / Radierer ----------
    def setze_pinsel(self, groesse: int | None = None, farbe: QColor | None = None):
        if groesse is not None:
            self.pinsel_groesse = max(1, int(groesse))
        if farbe is not None:
            self.pinsel_farbe = QColor(farbe)
        self.update()

    def _male(self, von: QPointF, nach: QPointF):
        """Ein Stück Strich ins Bild malen; der Radierer macht die Pixel durchsichtig."""
        p = QPainter(self.bild)
        p.setRenderHint(QPainter.Antialiasing)
        radierer = self.modus == "radierer"
        if radierer:
            p.setCompositionMode(QPainter.CompositionMode_Clear)
        farbe = QColor(0, 0, 0, 255) if radierer else QColor(self.pinsel_farbe)
        d = float(self.pinsel_groesse)
        p.setPen(QPen(farbe, d, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if von == nach:
            p.setPen(Qt.NoPen)
            p.setBrush(farbe)
            p.drawEllipse(nach, d / 2, d / 2)
        else:
            p.drawLine(von, nach)
        p.end()

    def strich(self, punkte: list[tuple[float, float]]):
        """Ein kompletter Strich in Bildpixeln (für Skripte/Tests): ein Rückgängig-Schritt."""
        if not self.hat_bild() or not punkte or self.modus not in ("pinsel", "radierer"):
            return
        self._merke()
        vorher = QPointF(*punkte[0])
        self._male(vorher, vorher)
        for x, y in punkte[1:]:
            nach = QPointF(x, y)
            self._male(vorher, nach)
            vorher = nach
        self._veraendert()

    def rueckgaengig(self):
        if self.anpassung_offen():
            self.anpassung_zuruecksetzen()
            return
        if self._undo:
            self._redo.append((self.bild.copy(), copy.deepcopy(self.markierungen)))
            self.bild, self.markierungen = self._undo.pop()
            self.auswahl = -1
            self.geaendert.emit()
            self.update()

    def wiederholen(self):
        if self._redo:
            self._undo.append((self.bild.copy(), copy.deepcopy(self.markierungen)))
            self.bild, self.markierungen = self._redo.pop()
            self.auswahl = -1
            self.geaendert.emit()
            self.update()

    def _veraendert(self, pixel=True):
        self.geaendert_seit_laden = True
        if pixel:
            self.bild_geaendert = True
        self.geaendert.emit()
        self.update()

    # ---------- Bearbeiten ----------
    def drehen(self, grad=90):
        if not self.hat_bild():
            return
        self._merke()
        t = QTransform().rotate(grad)
        w, h = self.bild.width(), self.bild.height()
        neu = []
        for m in self.markierungen:   # Markierungen mitdrehen (90°-Schritte)
            x, y, rw, rh = m["rect"]
            if grad % 360 == 90:
                m["rect"] = [h - y - rh, x, rh, rw]
            elif grad % 360 == 270:
                m["rect"] = [y, w - x - rw, rh, rw]
            neu.append(m)
        self.bild = self.bild.transformed(t, Qt.SmoothTransformation)
        self.einpassen()
        self._veraendert()

    def spiegeln(self):
        if not self.hat_bild():
            return
        self._merke()
        w = self.bild.width()
        for m in self.markierungen:
            x, y, rw, rh = m["rect"]
            m["rect"] = [w - x - rw, y, rw, rh]
        self.bild = self.bild.mirrored(True, False)
        self._veraendert()

    def zuschnitt_anwenden(self):
        r = self._rahmen
        if not self.hat_bild() or r is None or r.width() < 4 or r.height() < 4 or self.modus != "zuschneiden":
            return False
        r = r.intersected(QRectF(self.bild.rect()))
        self._merke()
        ri = r.toRect()
        self.bild = self.bild.copy(ri)
        for m in self.markierungen:
            m["rect"][0] -= ri.x()
            m["rect"][1] -= ri.y()
        self._rahmen = None
        self.zuschnitt_bereit.emit(False)
        self.einpassen()
        self._veraendert()
        return True

    def ersetze_bild(self, img: QImage):
        """z. B. nach dem Freistellen."""
        self._merke()
        self.bild = img.convertToFormat(QImage.Format_ARGB32)
        self._veraendert()

    def markierung_text(self, text: str):
        if 0 <= self.auswahl < len(self.markierungen):
            self.markierungen[self.auswahl]["text"] = text
            self.geaendert_seit_laden = True
            self.geaendert.emit()
            self.update()

    def markierung_loeschen(self):
        if 0 <= self.auswahl < len(self.markierungen):
            self._merke()
            del self.markierungen[self.auswahl]
            self.auswahl = -1
            self.markierung_gewaehlt.emit(-1)
            self._veraendert(pixel=False)

    # ---------- Koordinaten ----------
    def einpassen(self):
        if not self.hat_bild() or self.width() < 10:
            return
        self.zoom = min((self.width() - 60) / self.bild.width(), (self.height() - 60) / self.bild.height(), 4.0)
        self.zoom = max(self.zoom, 0.02)
        self.versatz = QPointF((self.width() - self.bild.width() * self.zoom) / 2,
                               (self.height() - self.bild.height() * self.zoom) / 2)

    def _zu_bild(self, p: QPointF) -> QPointF:
        return QPointF((p.x() - self.versatz.x()) / self.zoom, (p.y() - self.versatz.y()) / self.zoom)

    def _zu_widget(self, r: QRectF) -> QRectF:
        return QRectF(r.x() * self.zoom + self.versatz.x(), r.y() * self.zoom + self.versatz.y(),
                      r.width() * self.zoom, r.height() * self.zoom)

    def resizeEvent(self, e):
        self.einpassen()

    # ---------- Maus ----------
    def wheelEvent(self, e):
        if not self.hat_bild():
            return
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        p = e.position()
        bp = self._zu_bild(p)
        self.zoom = min(max(self.zoom * f, 0.02), 20)
        self.versatz = QPointF(p.x() - bp.x() * self.zoom, p.y() - bp.y() * self.zoom)
        self.update()

    def _kreuz_rect(self, r: QRectF) -> QRectF:
        """Das kleine ✕ zum Löschen sitzt am Rand der gewählten Markierung (Widget-Koordinaten)."""
        w = self._zu_widget(r)
        c = QPointF(w.center().x() + w.width() / 2 * 0.7071, w.center().y() - w.height() / 2 * 0.7071)
        return QRectF(c.x() - 10, c.y() - 10, 20, 20)

    def _starte_schieben(self, e):
        self._zug = (self._zu_bild(e.position()), e.position(), "schieben", QPointF(self.versatz))
        self.setCursor(Qt.ClosedHandCursor)

    def mousePressEvent(self, e):
        if not self.hat_bild():
            return
        self.setFocus()
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and self._leertaste):
            self._starte_schieben(e)                     # mittlere Taste oder Leertaste + Ziehen: Bild verschieben
            return
        if e.button() != Qt.LeftButton:
            return
        bp = self._zu_bild(e.position())
        if self.modus == "pipette" or (self.modus == "pinsel" and e.modifiers() & Qt.AltModifier):
            self.farbe_aufnehmen(bp.x(), bp.y(), vom_werkzeug=self.modus == "pipette")
            return
        if self.modus in ("pinsel", "radierer"):
            self._merke()
            self._letzter = bp
            self._zug = (bp, e.position(), "mal", None)
            self._male(bp, bp)
            self.update()
            return
        if self.modus in ("schieben", "anpassen"):
            self._starte_schieben(e)
        elif self.modus == "zuschneiden":
            self._zug = (bp, e.position(), "rahmen", None)
            self._rahmen = QRectF(bp, bp)
        elif self.modus == "markieren":
            if 0 <= self.auswahl < len(self.markierungen):      # ✕ an der gewählten Markierung löscht sie
                if self._kreuz_rect(QRectF(*self.markierungen[self.auswahl]["rect"])).contains(e.position()):
                    self.markierung_loeschen()
                    return
            for i in range(len(self.markierungen) - 1, -1, -1):   # vorhandene anklicken
                x, y, w, h = self.markierungen[i]["rect"]
                if QRectF(x, y, w, h).contains(bp):
                    self.auswahl = i
                    self.markierung_gewaehlt.emit(i)
                    self.update()
                    return
            self._zug = (bp, e.position(), "markierung", None)
            self._rahmen = QRectF(bp, bp)

    def mouseMoveEvent(self, e):
        self._maus = e.position()
        if not self._zug:
            if self.modus in ("pinsel", "radierer", "pipette"):
                self.update()
            return
        bp0, wp0, art, v0 = self._zug
        if art == "mal":
            bp = self._zu_bild(e.position())
            self._male(self._letzter, bp)
            self._letzter = bp
            self.update()
            return
        if art == "schieben":
            self.versatz = v0 + (e.position() - wp0)
        else:
            self._rahmen = QRectF(bp0, self._zu_bild(e.position())).normalized()
        self.update()

    def mouseReleaseEvent(self, e):
        if not self._zug:
            return
        art = self._zug[2]
        self._zug = None
        if art == "mal":
            self._letzter = None
            self._veraendert()
            return
        if art == "schieben":
            self._cursor_setzen()
        elif art == "rahmen":
            ok = self._rahmen is not None and self._rahmen.width() > 4 and self._rahmen.height() > 4
            self.zuschnitt_bereit.emit(ok)
        elif art == "markierung":
            r = self._rahmen
            self._rahmen = None
            if r and r.width() > 6 and r.height() > 6:
                self._merke()
                self.markierungen.append({"rect": [r.x(), r.y(), r.width(), r.height()], "text": ""})
                self.auswahl = len(self.markierungen) - 1
                self.markierung_gewaehlt.emit(self.auswahl)
                self._veraendert(pixel=False)
            elif self.auswahl >= 0:                      # Klick ins Leere: Auswahl aufheben
                self.auswahl = -1
                self.markierung_gewaehlt.emit(-1)
        self.update()

    def leaveEvent(self, e):
        self._maus = None
        self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._leertaste = True
            self._cursor_setzen()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.zuschnitt_anwenden()
        elif e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.modus == "markieren":
            self.markierung_loeschen()
        elif e.key() in (Qt.Key_Left, Qt.Key_Right) and not e.modifiers():
            self.blaettern.emit(-1 if e.key() == Qt.Key_Left else 1)
        elif e.key() == Qt.Key_Escape:
            self._rahmen = None
            self.zuschnitt_bereit.emit(False)
            self.update()

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._leertaste = False
            self._cursor_setzen()

    def enterEvent(self, e):
        self.setFocus()                                  # damit Leertaste und Entf sofort ankommen
        super().enterEvent(e)

    # ---------- Zeichnen ----------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        # Schachbrett wie im Entwurf
        kachel = 24
        a, b = QColor(FARBEN["schach_a"]), QColor(FARBEN["schach_b"])
        for y in range(0, self.height() // kachel + 1):
            for x in range(0, self.width() // kachel + 1):
                p.fillRect(x * kachel, y * kachel, kachel, kachel, a if (x + y) % 2 == 0 else b)
        if not self.hat_bild():
            p.setPen(QColor(FARBEN["dim"]))
            p.drawText(self.rect(), Qt.AlignCenter, "Noch kein Bild gewählt.\nLinks eine Eingabe anklicken oder Datei hineinziehen.")
            return
        ziel = self._zu_widget(QRectF(self.bild.rect()))
        p.fillRect(ziel.adjusted(-0, -0, 0, 0), QColor(0, 0, 0, 60))
        if self._anp_vorschau is not None:
            p.drawImage(ziel, self._anp_vorschau)          # Live-Vorschau der Regler
        else:
            p.drawImage(ziel, self.bild)
        for i, m in enumerate(self.markierungen):
            self._zeichne_markierung(p, QRectF(*m["rect"]), m["text"], i == self.auswahl)
        if self.modus == "markieren" and 0 <= self.auswahl < len(self.markierungen):
            k = self._kreuz_rect(QRectF(*self.markierungen[self.auswahl]["rect"]))
            p.setPen(QPen(QColor("white"), 1.5))
            p.setBrush(QColor(FARBEN["bad"]))
            p.drawEllipse(k.adjusted(1, 1, -1, -1))
            m_ = k.center()
            p.drawLine(QPointF(m_.x() - 4, m_.y() - 4), QPointF(m_.x() + 4, m_.y() + 4))
            p.drawLine(QPointF(m_.x() - 4, m_.y() + 4), QPointF(m_.x() + 4, m_.y() - 4))
        if self._rahmen is not None:
            if self.modus == "zuschneiden":
                r = self._zu_widget(self._rahmen)
                p.setBrush(QColor(0, 0, 0, 120))
                p.setPen(Qt.NoPen)
                dunkel = QRectF(self.rect())
                for teil in (QRectF(0, 0, dunkel.width(), r.top()), QRectF(0, r.bottom(), dunkel.width(), dunkel.height() - r.bottom()),
                             QRectF(0, r.top(), r.left(), r.height()), QRectF(r.right(), r.top(), dunkel.width() - r.right(), r.height())):
                    p.drawRect(teil)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(ORANGE, 2, Qt.DashLine))
                p.drawRect(r)
                p.setPen(QColor("white"))
                p.drawText(r.adjusted(4, 4, 0, 0), Qt.AlignTop | Qt.AlignLeft,
                           f"{int(self._rahmen.width())} × {int(self._rahmen.height())}  (Enter = zuschneiden)")
            else:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(ORANGE, 2, Qt.DashLine))
                p.drawEllipse(self._zu_widget(self._rahmen))
        if self.modus in ("pinsel", "radierer") and self._maus is not None:
            self._zeichne_pinselkreis(p)
        if self.modus == "pipette" and self._maus is not None:
            bp = self._zu_bild(self._maus)
            c = self.farbe_an(bp.x(), bp.y())
            p.setPen(QPen(QColor("white"), 2))
            p.setBrush(c if c is not None else QColor(0, 0, 0, 0))
            p.drawEllipse(self._maus + QPointF(16, -16), 13, 13)
            if c is not None:
                p.setPen(QColor("white"))
                p.setBrush(Qt.NoBrush)
                f = QFont(p.font())
                f.setPixelSize(11)
                p.setFont(f)
                p.drawText(self._maus + QPointF(34, -12), c.name())
        if self.beschaeftigt_text:
            p.fillRect(self.rect(), QColor(5, 4, 14, 150))
            f = QFont(p.font())
            f.setPixelSize(16)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("white"))
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self.beschaeftigt_text)

    def _zeichne_pinselkreis(self, p: QPainter):
        r = max(self.pinsel_groesse * self.zoom / 2, 1.5)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 200), 3))
        p.drawEllipse(self._maus, r, r)
        p.setPen(QPen(QColor("white") if self.modus == "radierer" else self.pinsel_farbe.lighter(130), 1.5))
        p.drawEllipse(self._maus, r, r)

    def _zeichne_markierung(self, p: QPainter, r: QRectF, text: str, aktiv: bool):
        w = self._zu_widget(r)
        p.setBrush(QColor(232, 131, 58, 40) if aktiv else Qt.NoBrush)
        p.setPen(QPen(ORANGE, 3 if aktiv else 2))
        p.drawEllipse(w)
        if text:
            f = QFont(p.font())
            f.setPixelSize(11)
            p.setFont(f)
            fm = p.fontMetrics()
            t = "„" + text + "“"
            br = fm.horizontalAdvance(t) + 12
            tag = QRectF(w.left(), w.top() - 22, br, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(ORANGE)
            p.drawRoundedRect(tag, 5, 5)
            p.setPen(QColor(FARBEN["auf_akzent"]))
            p.drawText(tag, Qt.AlignCenter, t)

    def markierungen_relativ(self) -> list[dict]:
        """Markierungen als [{nr, form, x, y, b, h, text, erstellt}] mit Werten 0..1 relativ zum Bild."""
        import time
        w, h = max(self.bild.width(), 1), max(self.bild.height(), 1)
        out = []
        for i, m in enumerate(self.markierungen):
            x, y, bw, bh = m["rect"]
            out.append({"nr": i + 1, "form": m.get("form", "kreis"), "x": round(x / w, 5), "y": round(y / h, 5),
                        "b": round(bw / w, 5), "h": round(bh / h, 5), "text": m.get("text", ""),
                        "erstellt": m.get("erstellt") or time.strftime("%Y-%m-%dT%H:%M:%S")})
        return out

    def setze_markierungen_relativ(self, liste: list[dict]):
        w, h = self.bild.width(), self.bild.height()
        self.markierungen = [{"rect": [m["x"] * w, m["y"] * h, m["b"] * w, m["h"] * h], "text": m.get("text", ""),
                              "form": m.get("form", "kreis"), "erstellt": m.get("erstellt", "")} for m in liste or []]
        self.auswahl = -1
        self.update()

    def als_bild(self) -> QImage:
        """Aktuelles Bild; eine noch offene Regler-Einstellung wird mit eingerechnet."""
        if self.anpassung_offen():
            return bildwerkzeuge.anpassen(self.bild, *self._anp)
        return self.bild
