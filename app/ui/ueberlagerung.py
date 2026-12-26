"""Ebenen über dem ganzen Fenster: Befehlspalette (Strg+K), Tastenkürzel-Übersicht (?), Ablage beim Hineinziehen,
Einführungs-Tour und der kleine Konfetti-Moment beim Abnehmen.

Alle sind Kinder des Hauptfensters (keine eigenen Fenster) – sie erscheinen damit auch in Bildschirmfotos und Tests.
"""

from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from app import merker
from app.theme import FARBEN, GROESSE, kopf_schrift
from app.ui.deko import CYAN, MAGENTA, ORANGE, alpha, male_ablage_symbol, organisch


# ---------------------------------------------------------------------------------------------- Grundlage
class _Ebene(QWidget):
    """Deckt das ganze Elternfenster ab, dunkelt es ab und fängt Klicks (Klick daneben = schließen)."""

    geschlossen = Signal()
    ABDUNKELN = 150

    def __init__(self, eltern: QWidget):
        super().__init__(eltern)
        self.hide()
        self.setAttribute(Qt.WA_StyledBackground, False)
        eltern.installEventFilter(self)
        self._a = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(160)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._schritt)

    def _schritt(self, v):
        self._a = float(v)
        self.update()

    def eventFilter(self, obj, ev):
        if obj is self.parentWidget() and ev.type() == QEvent.Resize and self.isVisible():
            self.setGeometry(self.parentWidget().rect())
            self.anordnen()
        return False

    def anordnen(self):
        pass

    def oeffnen(self):
        self.setGeometry(self.parentWidget().rect())
        self.anordnen()
        self.show()
        self.raise_()
        self._anim.start()

    def schliessen(self):
        if self.isVisible():
            self.hide()
            self.geschlossen.emit()

    def mousePressEvent(self, e):
        self.schliessen()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.schliessen()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(8, 4, 18, int(self.ABDUNKELN * self._a)))


class _Karte(QWidget):
    """Die leuchtende Karte in der Mitte einer Ebene."""

    def __init__(self, eltern, farbe=ORANGE):
        super().__init__(eltern)
        self.farbe = QColor(farbe)

    def mousePressEvent(self, e):
        e.accept()                                          # Klick in die Karte schließt nicht

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(10, 10, -10, -10)
        pfad = organisch(r, 26, 8, 26, 8)
        for breite, a in ((14, 0.05), (8, 0.09), (4, 0.16)):
            p.setPen(QPen(alpha(self.farbe, a), breite))
            p.drawPath(pfad)
        p.fillPath(pfad, QColor(30, 21, 56, 252))
        p.setPen(QPen(alpha(self.farbe, 0.9), 1.4))
        p.drawPath(pfad)


# ---------------------------------------------------------------------------------------------- Befehlspalette
class _ZeilenMaler(QStyledItemDelegate):
    """Zeichnet eine Trefferzeile: Symbol, Titel, Unterzeile, rechts Art und Tastenkürzel."""

    def sizeHint(self, opt, idx):
        return QSize(opt.rect.width(), 54)

    def paint(self, p, opt, idx):
        d = idx.data(Qt.UserRole) or {}
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect).adjusted(4, 2, -4, -2)
        gewaehlt = bool(opt.state & QStyle.State_Selected)
        if d.get("kopf"):                                     # Gruppenüberschrift
            f = QFont(opt.font)
            f.setPixelSize(GROESSE["klein"])
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(FARBEN["accent2"]))
            p.drawText(r.adjusted(14, 0, 0, -4), Qt.AlignLeft | Qt.AlignBottom, d["titel"])
            p.restore()
            return
        if gewaehlt:
            g = QColor(FARBEN["accent"])
            p.fillPath(organisch(r, 14, 4, 14, 4), alpha(g, 0.22))
            p.setPen(QPen(alpha(g, 0.9), 1.2))
            p.drawPath(organisch(r, 14, 4, 14, 4))
        elif opt.state & QStyle.State_MouseOver:
            p.fillPath(organisch(r, 14, 4, 14, 4), alpha(CYAN, 0.08))
        f = QFont(opt.font)
        f.setPixelSize(20)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(r.left() + 8, r.top(), 40, r.height()), Qt.AlignCenter, d.get("symbol", "•"))
        f.setPixelSize(GROESSE["text"])
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(FARBEN["accent2"] if gewaehlt else "#ffffff"))
        unter = d.get("unter", "")
        p.drawText(QRectF(r.left() + 56, r.top() + (5 if unter else 0), r.width() - 200, 24 if unter else r.height()),
                   Qt.AlignLeft | (Qt.AlignTop if unter else Qt.AlignVCenter), d.get("titel", ""))
        if unter:
            f.setBold(False)
            f.setPixelSize(GROESSE["klein"])
            p.setFont(f)
            p.setPen(QColor(FARBEN["dim"]))
            p.drawText(QRectF(r.left() + 56, r.top() + 27, r.width() - 200, 20), Qt.AlignLeft | Qt.AlignTop,
                       p.fontMetrics().elidedText(unter, Qt.ElideRight, int(r.width() - 200)))
        # rechts: Kürzel-Kapsel und Art
        f.setBold(True)
        f.setPixelSize(GROESSE["mini"])
        p.setFont(f)
        x = r.right() - 10
        if d.get("kuerzel"):
            br = p.fontMetrics().horizontalAdvance(d["kuerzel"]) + 16
            kap = QRectF(x - br, r.center().y() - 11, br, 22)
            p.setPen(QPen(alpha(CYAN, 0.8), 1))
            p.setBrush(alpha(CYAN, 0.10))
            p.drawRoundedRect(kap, 8, 8)
            p.setPen(QColor("#9ff8ff"))
            p.drawText(kap, Qt.AlignCenter, d["kuerzel"])
            x -= br + 10
        if d.get("art"):
            p.setPen(QColor(FARBEN["dim"]))
            p.drawText(QRectF(x - 120, r.top(), 120, r.height()), Qt.AlignRight | Qt.AlignVCenter, d["art"])
        if d.get("favorit"):
            p.setPen(QColor(FARBEN["warn"]))
            p.drawText(QRectF(r.left() + 30, r.top() + 4, 20, 16), Qt.AlignCenter, "★")
        p.restore()


def treffer(befehle: list[dict], suche: str, zuletzt: list[str] | None = None) -> list[dict]:
    """Filtert und sortiert Befehle nach Suchtext. Alle Wörter müssen vorkommen (Titel, Unterzeile, Stichwörter)."""
    zuletzt = zuletzt or []
    woerter = [w for w in suche.casefold().split() if w]
    aus = []
    for b in befehle:
        heu = " ".join((b.get("titel", ""), b.get("unter", ""), b.get("stichworte", ""), b.get("art", ""))).casefold()
        if not all(w in heu for w in woerter):
            continue
        t = b.get("titel", "").casefold()
        punkte = 0
        if woerter:
            punkte += 30 if t.startswith(woerter[0]) else (15 if woerter[0] in t else 0)
            punkte += sum(5 for w in woerter if any(x.startswith(w) for x in t.split()))
        if b.get("id") in zuletzt:
            punkte += 12 - zuletzt.index(b["id"])
        if b.get("favorit"):
            punkte += 8
        punkte += {"Aktion": 3, "Seite": 2}.get(b.get("art"), 0)
        aus.append((punkte, b))
    aus.sort(key=lambda x: -x[0])
    return [b for _, b in aus]


class Befehlspalette(_Ebene):
    """„Was willst du tun?“ – Seiten, Modelle und Aktionen per Tastatur finden. Öffnen mit Strg+K."""

    ABDUNKELN = 170

    def __init__(self, eltern: QWidget, quelle):
        """quelle() -> Liste von Befehlen: {id, titel, unter, symbol, art, stichworte, kuerzel, aktion, favorit}."""
        super().__init__(eltern)
        self.quelle = quelle
        self.setObjectName("befehlspalette")
        self.karte = _Karte(self)
        l = QVBoxLayout(self.karte)
        l.setContentsMargins(30, 26, 30, 22)
        l.setSpacing(12)
        kopf = QHBoxLayout()
        frage = QLabel("Was willst du tun?")
        frage.setProperty("rolle", "h1")
        kopf_schrift(frage, 26)
        kopf.addWidget(frage)
        kopf.addStretch(1)
        hinweis = QLabel("↑↓ wählen · Enter ausführen · Esc schließen")
        hinweis.setProperty("rolle", "dim")
        kopf.addWidget(hinweis)
        l.addLayout(kopf)
        self.feld = QLineEdit()
        self.feld.setObjectName("befehl_suche")
        self.feld.setPlaceholderText("Tippe los: „3D“, „Axt“, „neuer Auftrag“, „Feedback“ …")
        self.feld.setStyleSheet(f"font-size: 19px; padding: 12px 16px; border: 2px solid {FARBEN['accent']}; background: {FARBEN['eingabe_fokus']};")
        self.feld.textChanged.connect(self._fuellen)
        self.feld.installEventFilter(self)
        l.addWidget(self.feld)
        self.liste = QListWidget()
        self.liste.setObjectName("befehl_liste")
        self.liste.setItemDelegate(_ZeilenMaler(self.liste))
        self.liste.setMouseTracking(True)
        self.liste.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.liste.setStyleSheet("QListWidget::item, QListWidget::item:selected, QListWidget::item:hover { background: transparent; border: 0; }")
        self.liste.itemClicked.connect(lambda it: self._ausfuehren(it))
        l.addWidget(self.liste, 1)
        self.leer = QLabel("Nichts gefunden. Versuch ein anderes Wort – oder zieh einfach ein Bild ins Fenster.")
        self.leer.setProperty("rolle", "dim")
        self.leer.setAlignment(Qt.AlignCenter)
        self.leer.hide()
        l.addWidget(self.leer)
        self._befehle: list[dict] = []

    def anordnen(self):
        w = min(720, self.width() - 80)
        h = min(560, self.height() - 140)
        self.karte.setGeometry((self.width() - w) // 2, 90, w, h)

    def oeffnen(self, text: str = ""):
        self._befehle = self.quelle()
        super().oeffnen()
        self.feld.setText(text)
        self._fuellen(text)
        self.feld.setFocus()

    def eventFilter(self, obj, ev):
        if obj is self.feld and ev.type() == QEvent.KeyPress:
            k = ev.key()
            if k in (Qt.Key_Down, Qt.Key_Up):
                self._schritt_auswahl(1 if k == Qt.Key_Down else -1)
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self._ausfuehren(self.liste.currentItem())
                return True
            if k == Qt.Key_Escape:
                self.schliessen()
                return True
        return super().eventFilter(obj, ev)

    def _schritt_auswahl(self, d: int):
        n = self.liste.count()
        i = self.liste.currentRow()
        for _ in range(n):
            i = (i + d) % max(n, 1)
            it = self.liste.item(i)
            if it and not (it.data(Qt.UserRole) or {}).get("kopf"):
                self.liste.setCurrentRow(i)
                return

    def _zeile(self, d: dict):
        it = QListWidgetItem()
        it.setData(Qt.UserRole, d)
        it.setText(d.get("titel", ""))
        if d.get("kopf"):
            it.setFlags(Qt.NoItemFlags)
            it.setSizeHint(QSize(10, 34))
        self.liste.addItem(it)

    def _fuellen(self, text: str):
        self.liste.clear()
        zuletzt = merker.wert("zuletzt_befehle", [])
        if not text.strip():
            nach_id = {b["id"]: b for b in self._befehle}
            oben = [nach_id[i] for i in zuletzt if i in nach_id][:4]
            fav = [b for b in self._befehle if b.get("favorit") and b not in oben][:4]
            if oben:
                self._zeile({"kopf": True, "titel": "Zuletzt benutzt"})
                for b in oben:
                    self._zeile(b)
            if fav:
                self._zeile({"kopf": True, "titel": "Deine Lieblingsmodelle"})
                for b in fav:
                    self._zeile(b)
            self._zeile({"kopf": True, "titel": "Häufig gebraucht"})
            for b in [b for b in self._befehle if b.get("art") in ("Aktion", "Seite") and b not in oben][:9]:
                self._zeile(b)
        else:
            for b in treffer(self._befehle, text, zuletzt)[:30]:
                self._zeile(b)
        self.leer.setVisible(self.liste.count() == 0)
        self.liste.setVisible(self.liste.count() > 0)
        self.liste.setCurrentRow(-1)
        self._schritt_auswahl(1)

    def _ausfuehren(self, it):
        if it is None:
            return
        d = it.data(Qt.UserRole) or {}
        if d.get("kopf") or not d.get("aktion"):
            return
        merker.zuletzt_merken("zuletzt_befehle", d["id"])
        self.schliessen()
        QTimer.singleShot(0, d["aktion"])

    def ausfuehren_text(self, text: str) -> bool:
        """Für Tests/MCP-freie Bedienung: führt den besten Treffer zu ``text`` aus."""
        self.oeffnen(text)
        it = self.liste.currentItem()
        if it is None:
            self.schliessen()
            return False
        self._ausfuehren(it)
        return True


# ---------------------------------------------------------------------------------------------- Tastenkürzel
KUERZEL_LISTE = [
    ("Überall", [("Strg+K", "Befehle und Modelle suchen"), ("?  oder  F1", "Diese Übersicht"),
                 ("Strg+1 … 7", "Seite wechseln (Aufträge … Wissen)"), ("Strg+B", "Projektbaum ein/aus"),
                 ("Strg+I", "Bild hineinholen (neues Modell)"), ("Esc", "Fenster/Übersicht schließen"),
                 ("Strg+Plus / Strg+Minus", "Schrift größer · kleiner (Zoom)"), ("Strg+0", "Zoom automatisch")]),
    ("Werkstatt", [("C / M", "Zuschneiden · Markieren"), ("B / E / I", "Pinsel · Radierer · Pipette"),
                   ("H", "Helligkeit und Farbe"), ("Esc", "Werkzeug weglegen"),
                   ("Strg+Z / Strg+Y", "Rückgängig · Wiederholen"), ("Strg+V", "Bild aus der Zwischenablage"),
                   ("Leertaste + Ziehen", "Bild verschieben"), ("Mausrad", "Zoomen")]),
    ("3D-Ansicht", [("Linke Maustaste", "Modell drehen"), ("Mittlere Maustaste", "Verschieben"),
                    ("Mausrad", "Zoomen"), ("Würfel oben rechts", "Ansicht wählen")]),
]


class KuerzelUebersicht(_Ebene):
    ABDUNKELN = 170

    def __init__(self, eltern: QWidget, liste=None):
        super().__init__(eltern)
        self.setObjectName("kuerzel_uebersicht")
        self.karte = _Karte(self, CYAN)
        l = QVBoxLayout(self.karte)
        l.setContentsMargins(36, 28, 36, 26)
        l.setSpacing(10)
        kopf = QHBoxLayout()
        t = QLabel("Tastenkürzel")
        t.setProperty("rolle", "h1")
        kopf_schrift(t, 30)
        kopf.addWidget(t)
        kopf.addStretch(1)
        zu = QPushButton("Schließen")
        zu.setCursor(Qt.PointingHandCursor)
        zu.clicked.connect(self.schliessen)
        kopf.addWidget(zu)
        l.addLayout(kopf)
        spalten = QHBoxLayout()
        spalten.setSpacing(28)
        for gruppe, eintraege in (liste or KUERZEL_LISTE):
            sp = QVBoxLayout()
            sp.setSpacing(7)
            g = QLabel(gruppe)
            g.setProperty("rolle", "h3")
            kopf_schrift(g, 19, 700)
            sp.addWidget(g)
            for taste, was in eintraege:
                z = QHBoxLayout()
                z.setSpacing(10)
                k = QLabel(taste)
                k.setStyleSheet(f"background: rgba(0,229,255,22); border: 1px solid {FARBEN['cyan']}; color: #b8fbff; border-radius: 8px;"
                                f"padding: 3px 9px; font-weight: 700; font-size: {GROESSE['klein']}px;")
                z.addWidget(k, 0)
                w = QLabel(was)
                w.setWordWrap(True)
                z.addWidget(w, 1)
                sp.addLayout(z)
            sp.addStretch(1)
            spalten.addLayout(sp, 1)
        l.addLayout(spalten, 1)
        fuss = QLabel("Tipp: Fahr mit der Maus über einen Knopf – eine Karte erklärt, was er tut.")
        fuss.setProperty("rolle", "dim")
        l.addWidget(fuss)

    def anordnen(self):
        w = min(980, self.width() - 80)
        h = min(470, self.height() - 120)
        self.karte.setGeometry((self.width() - w) // 2, max(60, (self.height() - h) // 2 - 30), w, h)


# ---------------------------------------------------------------------------------------------- Ablage über dem Fenster
class AblageEbene(QWidget):
    """Erscheint, sobald eine Datei über das Fenster gezogen wird: „Loslassen = neues Modell“."""

    def __init__(self, eltern: QWidget):
        super().__init__(eltern)
        self.hide()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.text = "Loslassen – daraus wird ein neues Modell"
        self.unter = "Bilder, Skizzen, STL, OBJ, GLB oder .blend"
        self._phase = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1800)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._schritt)

    def _schritt(self, v):
        self._phase = float(v)
        self.update()

    def zeigen(self, text: str = "", unter: str = ""):
        if text:
            self.text = text
        if unter:
            self.unter = unter
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self._anim.start()

    def verstecken(self):
        self._anim.stop()
        self.hide()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(10, 5, 20, 185))
        r = QRectF(self.rect()).adjusted(40, 40, -40, -40)
        pfad = organisch(r, 48, 14, 48, 14)
        cg = QConicalGradient(r.center(), self._phase * 360)
        cg.setColorAt(0, ORANGE)
        cg.setColorAt(0.33, MAGENTA)
        cg.setColorAt(0.66, CYAN)
        cg.setColorAt(1, ORANGE)
        p.setPen(QPen(QBrush(cg), 16))
        p.setOpacity(0.18)
        p.drawPath(pfad)
        p.setOpacity(1)
        p.setPen(QPen(QBrush(cg), 3.5, Qt.DashLine))
        p.drawPath(pfad)
        c = QPointF(r.center().x(), r.center().y() - 50)
        p.save()
        p.translate(c)
        p.scale(1.9, 1.9)
        male_ablage_symbol(p, QPointF(0, 0), aktiv=True)
        p.restore()
        f = QFont(self.font())
        f.setFamilies(["Ubuntu", "Ubuntu Sans"])
        f.setStretch(QFont.Condensed)
        f.setWeight(QFont.ExtraBold)
        f.setPixelSize(40)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(r.left(), c.y() + 90, r.width(), 52), Qt.AlignCenter, self.text)
        f.setStretch(QFont.Unstretched)
        f.setWeight(QFont.Normal)
        f.setPixelSize(18)
        p.setFont(f)
        p.setPen(QColor(FARBEN["dim"]))
        p.drawText(QRectF(r.left(), c.y() + 146, r.width(), 30), Qt.AlignCenter, self.unter)


# ---------------------------------------------------------------------------------------------- Einführungs-Tour
class Tour(_Ebene):
    """Kurze Einführung beim ersten Start: Scheinwerfer auf je einen Bereich, dazu eine Karte mit Weiter/Überspringen."""

    ABDUNKELN = 0                      # malt selbst (mit Loch für den Scheinwerfer)
    fertig = Signal()

    def __init__(self, eltern: QWidget, schritte: list[tuple]):
        """schritte = [(widget_oder_None, Titel, Text), …]"""
        super().__init__(eltern)
        self.setObjectName("tour")
        self.setFocusPolicy(Qt.StrongFocus)
        self.schritte = schritte
        self.i = 0
        self.karte = _Karte(self, ORANGE)
        l = QVBoxLayout(self.karte)
        l.setContentsMargins(30, 24, 30, 22)
        l.setSpacing(8)
        self.zaehler = QLabel()
        self.zaehler.setProperty("rolle", "dim")
        l.addWidget(self.zaehler)
        self.titel = QLabel()
        self.titel.setProperty("rolle", "h1")
        self.titel.setWordWrap(True)
        kopf_schrift(self.titel, 26)
        l.addWidget(self.titel)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"font-size: {GROESSE['text']}px; color: {FARBEN['text']};")
        l.addWidget(self.text, 1)
        unten = QHBoxLayout()
        self.nie = QCheckBox("Nicht mehr zeigen")
        self.nie.setChecked(True)
        unten.addWidget(self.nie)
        unten.addStretch(1)
        self.b_weg = QPushButton("Überspringen")
        self.b_weg.setProperty("rolle", "leise")
        self.b_weg.setCursor(Qt.PointingHandCursor)
        self.b_weg.clicked.connect(self.beenden)
        unten.addWidget(self.b_weg)
        self.b_weiter = QPushButton("Weiter")
        self.b_weiter.setProperty("rolle", "primaer")
        self.b_weiter.setCursor(Qt.PointingHandCursor)
        self.b_weiter.clicked.connect(self.weiter)
        unten.addWidget(self.b_weiter)
        l.addLayout(unten)

    def oeffnen(self):
        self.i = 0
        super().oeffnen()
        self._zeige()
        self.setFocus()                                     # Esc/Enter/Pfeile funktionieren sofort

    def mousePressEvent(self, e):
        e.accept()                                          # Klick neben die Karte = weiter (nie festhängen)
        if not self.karte.geometry().contains(e.position().toPoint()):
            self.weiter()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.beenden()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Right, Qt.Key_Space):
            self.weiter()
        elif e.key() == Qt.Key_Left and self.i > 0:
            self.i -= 1
            self._zeige()
        else:
            super().keyPressEvent(e)

    def _ziel_rect(self) -> QRect | None:
        w = self.schritte[self.i][0]
        if w is None or not w.isVisible():
            return None
        return QRect(w.mapTo(self.parentWidget(), w.rect().topLeft()), w.size()).adjusted(-8, -8, 8, 8)

    def _zeige(self):
        _, titel, text = self.schritte[self.i]
        self.zaehler.setText(f"Schritt {self.i + 1} von {len(self.schritte)}  ·  Enter = weiter, Esc = beenden")
        self.titel.setText(titel)
        self.text.setText(text)
        letzter = self.i == len(self.schritte) - 1
        self.b_weiter.setText("Los geht’s!" if letzter else "Weiter")
        self.anordnen()
        self.update()

    def anordnen(self):
        w, h = 440, 270
        z = self._ziel_rect() if self.schritte else None
        if z is None:
            self.karte.setGeometry((self.width() - w) // 2, (self.height() - h) // 2, w, h)
            return
        x = z.right() + 24 if z.right() + 24 + w < self.width() else max(20, z.left() - w - 24)
        if z.width() > self.width() * 0.5 and z.height() > self.height() * 0.5:
            x, y = z.center().x() - w // 2, z.center().y() - h // 2     # großes Ziel (Mitte): Karte hinein
        elif z.width() > self.width() * 0.6:                # breites Ziel (Kopfleiste/Fußzeile): darunter oder darüber
            x = z.center().x() - w // 2
            y = z.bottom() + 20 if z.bottom() + 20 + h < self.height() else z.top() - h - 20
        else:
            y = z.top()
        # Karte bleibt IMMER ganz im Fenster – sonst wären „Weiter“/„Überspringen“ unerreichbar
        x = min(max(20, x), max(20, self.width() - w - 20))
        y = min(max(20, y), max(20, self.height() - h - 20))
        self.karte.setGeometry(x, y, w, h)

    def weiter(self):
        if self.i < len(self.schritte) - 1:
            self.i += 1
            self._zeige()
        else:
            self.beenden()

    def beenden(self):
        if self.nie.isChecked():
            merker.setze("tour_gesehen", True)
        self.schliessen()
        self.fertig.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        aussen = QPainterPath()
        aussen.addRect(QRectF(self.rect()))
        z = self._ziel_rect()
        if z is not None:
            loch = organisch(QRectF(z), 22, 8, 22, 8)
            aussen = aussen.subtracted(loch)
        p.fillPath(aussen, QColor(8, 4, 18, int(190 * self._a)))
        if z is not None:
            for breite, a in ((12, 0.10), (6, 0.22), (2.2, 0.95)):
                p.setPen(QPen(alpha(ORANGE, a), breite))
                p.drawPath(organisch(QRectF(z), 22, 8, 22, 8))


# ---------------------------------------------------------------------------------------------- Erfolgs-Moment
# AB1: Auf diesen Plattformen liegt das Konfetti als eigenes, durchsichtiges Fenster ÜBER dem Hauptfenster. Als Kind-Widget
# lag es hinter der 3D-Ansicht (WebEngine/GPU wird extra zusammengesetzt): man sah nur halb verdeckte weiße Buchstaben.
EIGENES_FENSTER = ("xcb", "windows", "cocoa", "offscreen", "minimal")


def _als_fenster() -> bool:
    from PySide6.QtGui import QGuiApplication
    return QGuiApplication.platformName() in EIGENES_FENSTER


class Konfetti(QWidget):
    """Kurzer Erfolgs-Moment: Knet-Krümel in Orange/Cyan/Magenta fliegen aus einem Punkt, dazu ein Leuchtring und
    ein gut lesbares Schild mit dem Text (dunkle Pille, weiße Schrift).

    AB1: Wo möglich ein eigenes rahmenloses, durchsichtiges Fenster genau über ``eltern`` (für Klicks durchlässig,
    nimmt keinen Fokus) – so liegt es auch über der 3D-Ansicht. Sonst (z. B. Wayland) ein Kind-Widget wie früher."""

    DAUER = 2.4                      # gesamt; das Schild steht davon ~1,6 s voll da
    TEXT_VOLL = 0.65                 # Anteil der Dauer, in dem das Schild voll sichtbar ist

    def __init__(self, eltern: QWidget):
        self.fenster_modus = _als_fenster()
        if self.fenster_modus:
            super().__init__(eltern, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput
                             | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self.setAttribute(Qt.WA_NoSystemBackground, True)
        else:
            super().__init__(eltern)
        self._eltern = eltern
        self.hide()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._teile = []
        self._start = 0.0
        self._mitte = QPointF()
        self.text = ""
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def feuern(self, mitte: QPointF | None = None, text: str = ""):
        """``mitte`` in Koordinaten von ``eltern`` (Mitte, wenn None)."""
        e = self._eltern
        if self.fenster_modus:
            self.setGeometry(QRect(e.mapToGlobal(e.rect().topLeft()), e.size()))
        else:
            self.setGeometry(e.rect())
        self._mitte = mitte if mitte is not None else QPointF(e.width() / 2, e.height() / 2)
        self.text = text
        rnd = random.Random()
        farben = [ORANGE, QColor(FARBEN["accent2"]), CYAN, MAGENTA, QColor(FARBEN["ok"])]
        self._teile = []
        for _ in range(90):
            w = rnd.uniform(0, 2 * math.pi)
            v = rnd.uniform(260, 720)
            self._teile.append({"vx": math.cos(w) * v, "vy": math.sin(w) * v - 260, "f": rnd.choice(farben),
                                "r": rnd.uniform(3, 7), "dreh": rnd.uniform(-8, 8), "form": rnd.random()})
        self._start = time.monotonic()
        self.show()
        self.raise_()
        self._timer.start()

    def _tick(self):
        if time.monotonic() - self._start > self.DAUER:
            self._timer.stop()
            self.hide()
            return
        self.update()

    def paintEvent(self, _):
        t = time.monotonic() - self._start
        k = min(1.0, t / self.DAUER)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ring = 60 + 420 * (1 - (1 - k) ** 3)
        g = QRadialGradient(self._mitte, ring)
        g.setColorAt(0, alpha(ORANGE, 0.0))
        g.setColorAt(0.85, alpha(ORANGE, 0.20 * (1 - k)))
        g.setColorAt(1, alpha(ORANGE, 0))
        p.fillRect(self.rect(), g)
        for d in self._teile:
            x = self._mitte.x() + d["vx"] * t
            y = self._mitte.y() + d["vy"] * t + 620 * t * t
            p.save()
            p.translate(x, y)
            p.rotate(d["dreh"] * t * 60)
            p.setOpacity(max(0.0, 1 - k * 1.1))
            p.setPen(Qt.NoPen)
            p.setBrush(d["f"])
            r = d["r"]
            if d["form"] < 0.5:
                p.drawEllipse(QPointF(0, 0), r, r * 0.8)
            else:
                p.drawRect(QRectF(-r, -r * 0.45, 2 * r, r * 0.9))
            p.restore()
        if self.text:
            p.setOpacity(self.text_deckkraft(k))
            self._schild(p, k)

    @classmethod
    def text_deckkraft(cls, k: float) -> float:
        """Deckkraft des Schilds bei Fortschritt ``k`` (0…1): erst voll, im letzten Drittel ausblenden."""
        if k <= cls.TEXT_VOLL:
            return 1.0
        return max(0.0, 1 - (k - cls.TEXT_VOLL) / (1 - cls.TEXT_VOLL))

    def schild_rechteck(self, k: float = 0.0) -> QRectF:
        """Wo das Schild steht: waagrecht mittig, über dem Startpunkt, ganz im Fenster."""
        fm = self._schrift_metrik()
        b = min(self.width() - 24, fm.horizontalAdvance(self.text) + 64)
        h = fm.height() + 28
        y = self._mitte.y() - 40 - h - 24 * k
        y = max(12.0, min(y, self.height() - h - 12.0))
        return QRectF((self.width() - b) / 2, y, b, h)

    def _schrift(self) -> QFont:
        f = QFont(self.font())
        f.setFamilies(["Ubuntu", "Ubuntu Sans"])
        f.setWeight(QFont.ExtraBold)
        f.setPixelSize(34)
        return f

    def _schrift_metrik(self):
        from PySide6.QtGui import QFontMetrics
        return QFontMetrics(self._schrift())

    def _schild(self, p: QPainter, k: float):
        """Dunkle Pille mit orangem Rand, darauf weiße Schrift – lesbar über jedem Hintergrund (auch hellen Modellen)."""
        rr = self.schild_rechteck(k)
        pfad = QPainterPath()
        pfad.addRoundedRect(rr, rr.height() / 2, rr.height() / 2)
        p.setPen(QPen(alpha(ORANGE, 0.95), 3))
        p.setBrush(alpha(QColor(FARBEN["bg"]), 0.92))
        p.drawPath(pfad)
        p.setFont(self._schrift())
        p.setPen(QColor(FARBEN["text"]))
        p.drawText(rr, Qt.AlignCenter, self.text)
