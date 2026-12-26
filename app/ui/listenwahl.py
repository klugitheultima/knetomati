"""Übersichtliche Auswahl für viele Zustände bzw. Clips (CL1).

Bei wenigen Einträgen bleiben die Chips (``bausteine.Segment``). Ab ``VIELE_AB`` Einträgen wären die Chips nur noch
schmale Striche mit „…“ – dann zeigt die Leiste stattdessen **einen** Knopf mit dem vollen Namen des aktiven Eintrags,
daneben ◀ ▶ zum Durchklicken. Ein Klick auf den Knopf öffnet eine Liste mit voller Beschriftung (lange Namen brechen um),
nach Gruppen sortiert (gleicher Namensanfang wie ``Gehen …``, ``Idle_…``, ``Walk_…``) und ab ``SUCHE_AB`` Einträgen
mit Suchfeld. Pfeiltasten: am Knopf ◀/▶ blättern, in der Liste ↑/↓ und Enter.

Die Schnittstelle gleicht ``Segment`` (``geaendert(int)``, ``index()``, ``setze(i)``, ``text()``), damit die 3D-Seite
beide gleich behandeln kann.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from app.theme import FARBEN, GROESSE
from app.ui.hovercard import karte

VIELE_AB = 7          # so viele Einträge (oder mehr): Liste statt Chips
SUCHE_AB = 16         # so viele Einträge (oder mehr): Suchfeld in der Liste
LISTE_BREITE = 360    # px: breit genug für lange Namen, schmal genug für 1184 px Fenster
_WORT = re.compile(r"[A-Za-zÄÖÜäöüß0-9]+")


def viele(n: int) -> bool:
    return n >= VIELE_AB


def schoen(name: str) -> str:
    """„gehen_alt“ → „Gehen alt“, „Walk_Fast“ → „Walk Fast“ (nur für die Anzeige)."""
    t = re.sub(r"[_\s]+", " ", str(name or "")).strip()
    return t[:1].upper() + t[1:] if t else ""


def _stamm(name: str) -> str:
    """Erstes Wort eines Namens (``Idle_Look`` → idle, ``IdleLook`` → idle, ``gehen_alt`` → gehen)."""
    n = str(name or "").strip()
    n = re.sub(r"(?<=[a-zäöüß])(?=[A-ZÄÖÜ])", " ", n)       # CamelCase trennen
    m = _WORT.search(n)
    return m.group(0).lower() if m else ""


def gruppieren(eintraege: list[dict]) -> list[tuple[str, list[int]]]:
    """Gruppen für die Liste: [(Überschrift, [Indizes])]. Einträge mit ``fest`` (z. B. Ruhe) stehen vorn ohne Überschrift;
    Einträge mit gleichem Namensanfang (``schluessel`` oder ``text``) bilden ab zwei eine Gruppe, der Rest steht unter
    „Weitere“. Gibt es gar keine Gruppe, entfällt jede Überschrift. Reihenfolge innerhalb: wie geliefert."""
    vorn = [i for i, e in enumerate(eintraege) if e.get("fest")]
    rest = [i for i, e in enumerate(eintraege) if not e.get("fest")]
    staemme: dict[str, list[int]] = {}
    for i in rest:
        staemme.setdefault(_stamm(eintraege[i].get("schluessel") or eintraege[i].get("text", "")), []).append(i)
    gruppen = [(s, ix) for s, ix in staemme.items() if len(ix) >= 2 and s]
    out: list[tuple[str, list[int]]] = [("", vorn)] if vorn else []
    if not gruppen:
        return out + ([("", rest)] if rest else [])
    einzeln = [i for s, ix in staemme.items() if not (len(ix) >= 2 and s) for i in ix]
    eintrag_text = {s: schoen(eintraege[ix[0]].get("schluessel") or eintraege[ix[0]].get("text", "")).split(" ")[0]
                    for s, ix in gruppen}
    for s, ix in sorted(gruppen, key=lambda g: g[0]):
        out.append((f"{eintrag_text[s]} ({len(ix)})", ix))
    if einzeln:
        out.append((f"Weitere ({len(einzeln)})", sorted(einzeln)))
    return out


class _Liste(QFrame):
    """Die aufklappende Liste (eigenes Popup-Fenster: schließt bei Klick daneben und mit Esc)."""

    gewaehlt = Signal(int)

    def __init__(self, besitzer: "ListenWahl"):
        super().__init__(besitzer, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("listenwahl_liste")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QFrame#listenwahl_liste {{ background: {FARBEN['panel']}; border: 1px solid {FARBEN['accent']}; border-radius: 12px; }}"
            f"QListWidget {{ background: transparent; border: none; outline: none; }}"
            f"QListWidget::item {{ border-radius: 8px; padding: 0px; margin: 1px 2px; }}"
            f"QListWidget::item:selected {{ background: rgba(255, 138, 42, 70); }}"
            f"QListWidget::item:hover {{ background: rgba(255, 255, 255, 18); }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        self.suche = QLineEdit()
        self.suche.setObjectName("listenwahl_suche")
        self.suche.setPlaceholderText("🔎 Suchen …")
        self.suche.setClearButtonEnabled(True)
        self.suche.textChanged.connect(self._filtern)
        self.suche.installEventFilter(self)
        v.addWidget(self.suche)
        self.liste = QListWidget()
        self.liste.setObjectName("listenwahl_eintraege")
        self.liste.setWordWrap(True)
        self.liste.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.liste.itemActivated.connect(self._aktiviert)
        self.liste.itemClicked.connect(self._aktiviert)
        v.addWidget(self.liste, 1)
        self._kopf: list[tuple[QListWidgetItem, list[int]]] = []
        self._items: dict[int, QListWidgetItem] = {}

    def fuellen(self, eintraege: list[dict], aktiv: int):
        self.liste.clear()
        self._kopf, self._items = [], {}
        breite = LISTE_BREITE - 16 - 14
        for titel, ix in gruppieren(eintraege):
            if titel:
                k = QListWidgetItem()
                k.setFlags(Qt.NoItemFlags)
                lab = QLabel(titel)
                lab.setStyleSheet(f"color: {FARBEN['accent2']}; font-weight: 700; font-size: {GROESSE['klein']}px; "
                                  "padding: 6px 6px 1px 6px; background: transparent;")
                lab.ensurePolished()
                k.setSizeHint(QSize(breite, lab.sizeHint().height()))
                self.liste.addItem(k)
                self.liste.setItemWidget(k, lab)
                self._kopf.append((k, ix))
            for i in ix:
                e = eintraege[i]
                it = QListWidgetItem()
                it.setData(Qt.UserRole, i)
                it.setData(Qt.UserRole + 1, f"{e.get('text', '')} {e.get('detail', '')} {e.get('schluessel', '')}".lower())
                ist = i == aktiv
                lab = QLabel()
                lab.setObjectName("listenwahl_zeile")
                lab.setWordWrap(True)
                lab.setTextFormat(Qt.RichText)
                text = _esc(e.get("text", ""))
                detail = _esc(e.get("detail", ""))
                lab.setText((f"<b>● {text}</b>" if ist else text)
                            + (f"<br><span style='color:{FARBEN['dim']}; font-size:{GROESSE['klein']}px'>{detail}</span>"
                               if detail else ""))
                lab.setStyleSheet(f"color: {FARBEN['accent2'] if ist else FARBEN['text']}; font-size: {GROESSE['text']}px; "
                                  "padding: 4px 8px; background: transparent;")
                lab.setFixedWidth(breite)
                lab.ensurePolished()                       # Schriftgröße aus dem Stil, sonst wird die Höhe zu knapp
                it.setSizeHint(QSize(breite, max(lab.heightForWidth(breite), lab.sizeHint().height()) + 4))
                self.liste.addItem(it)
                self.liste.setItemWidget(it, lab)
                self._items[i] = it
        self.suche.setVisible(len(eintraege) >= SUCHE_AB)
        self.suche.clear()
        if aktiv in self._items:
            self.liste.setCurrentItem(self._items[aktiv])

    def _filtern(self, text: str):
        t = text.strip().lower()
        for i, it in self._items.items():
            it.setHidden(bool(t) and t not in (it.data(Qt.UserRole + 1) or ""))
        for k, ix in self._kopf:
            k.setHidden(all(self._items[i].isHidden() for i in ix if i in self._items))
        cur = self.liste.currentItem()
        if cur is None or cur.isHidden():
            sichtbar = [it for it in self._items.values() if not it.isHidden()]
            if sichtbar:
                self.liste.setCurrentItem(sichtbar[0])

    def sichtbare(self) -> list[int]:
        return [i for i, it in self._items.items() if not it.isHidden()]

    def _aktiviert(self, it: QListWidgetItem):
        i = it.data(Qt.UserRole)
        if i is None:
            return
        self.hide()
        self.gewaehlt.emit(int(i))

    def eventFilter(self, obj, ev):
        # Im Suchfeld: ↑/↓ und Enter wirken auf die Liste (man tippt und wählt, ohne die Maus)
        if obj is self.suche and ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Return,
                                                                                Qt.Key_Enter, Qt.Key_PageUp, Qt.Key_PageDown):
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
                if self.liste.currentItem() is not None and not self.liste.currentItem().isHidden():
                    self._aktiviert(self.liste.currentItem())
                return True
            self.liste.setFocus()
            self.liste.keyPressEvent(ev)
            self.suche.setFocus()
            return True
        return super().eventFilter(obj, ev)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and self.liste.currentItem() is not None:
            self._aktiviert(self.liste.currentItem())
            return
        if ev.text() and ev.text().isprintable() and self.suche.isVisible() and not self.suche.hasFocus():
            self.suche.setFocus()
            self.suche.setText(self.suche.text() + ev.text())
            return
        super().keyPressEvent(ev)


def _esc(t: str) -> str:
    return str(t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class ListenWahl(QWidget):
    """[◀] [voller Name ▾] [▶] – Ersatz für die Chips, wenn es viele Einträge gibt.

    ``eintraege``: [{text, detail?, schluessel?, fest?}] – ``text`` voll angezeigt, ``detail`` als zweite (blasse) Zeile in
    der Liste, ``schluessel`` für Gruppen/Suche (z. B. der Clipname), ``fest`` = vorn ohne Gruppe (Ruhe)."""

    geaendert = Signal(int)

    def __init__(self, eintraege: list[dict], start: int = 0, titel: str = "Auswahl", objektname: str = "listenwahl"):
        super().__init__()
        self.setObjectName(objektname)
        self.eintraege = list(eintraege)
        self._i = max(0, min(start, len(self.eintraege) - 1)) if self.eintraege else -1
        self._titel = titel
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(3)
        self.b_zurueck = self._pfeil("◀", -1, f"Voriger Eintrag ({titel})")
        self.knopf = QPushButton()
        self.knopf.setObjectName(objektname + "_knopf")
        self.knopf.setProperty("rolle", "werkzeug")
        self.knopf.setCursor(Qt.PointingHandCursor)
        self.knopf.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)     # nie schmaler als der volle Name
        self.knopf.setStyleSheet(f"QPushButton#{objektname}_knopf {{ text-align: left; padding: 3px 10px; "
                                 f"border: 1px solid {FARBEN['accent']}; color: {FARBEN['text']}; font-weight: 600; }}")
        self.knopf.clicked.connect(self.oeffnen)
        self.knopf.installEventFilter(self)
        karte(self.knopf, titel, "Klick öffnet die Liste mit allen Einträgen in voller Länge, nach Gruppen sortiert"
              + (" und mit Suchfeld." if len(self.eintraege) >= SUCHE_AB else "."), "◀ ▶ bzw. Pfeiltasten",
              "◀ ▶ (oder die Pfeiltasten, wenn der Knopf den Fokus hat) blättern einen Eintrag weiter.")
        self.b_vor = self._pfeil("▶", +1, f"Nächster Eintrag ({titel})")
        h.addWidget(self.b_zurueck)
        h.addWidget(self.knopf, 1)
        h.addWidget(self.b_vor)
        self.liste = _Liste(self)
        self.liste.gewaehlt.connect(self._gewaehlt)
        self._anzeigen()

    def _pfeil(self, text: str, schritt: int, tip: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName(f"{self.objectName()}_{'vor' if schritt > 0 else 'zurueck'}")
        b.setProperty("rolle", "werkzeug")
        b.setCursor(Qt.PointingHandCursor)
        b.setFixedWidth(30)
        b.setAutoRepeat(True)
        b.setAutoRepeatDelay(450)
        b.setAutoRepeatInterval(350)
        b.clicked.connect(lambda: self.blaettern(schritt))
        karte(b, "Weiterblättern", tip + " – stellt ihn gleich ein.")
        return b

    # ---------- Schnittstelle wie Segment ----------
    def index(self) -> int:
        return self._i

    def setze(self, i: int):
        if 0 <= i < len(self.eintraege) and i != self._i:
            self._i = i
            self._anzeigen()

    def text(self) -> str:
        return self.eintraege[self._i]["text"] if 0 <= self._i < len(self.eintraege) else ""

    def vorlaeufig(self, text: str | None):
        """LA1: Statt des gewählten Eintrags vorübergehend etwas anderes zeigen (z. B. „Clip: Gehen, Pose 0,8 s“, wenn die
        Clip-Leiste das Modell gerade in einer Clip-Pose zeigt). ``None`` zeigt wieder den gewählten Eintrag."""
        self._vorlaeufig = text or None
        self._anzeigen()

    def angezeigt(self) -> str:
        """Der Text, der gerade auf dem Knopf steht (ohne ▾)."""
        return self.knopf.text().removesuffix("▾").strip()

    # ---------- Bedienung ----------
    def blaettern(self, schritt: int):
        if not self.eintraege:
            return
        self._gewaehlt((self._i + schritt) % len(self.eintraege))

    def oeffnen(self):
        if not self.eintraege:
            return
        self.liste.fuellen(self.eintraege, self._i)
        fenster = self.window()
        f_oben = fenster.mapToGlobal(QPoint(0, 0)).y() if fenster is not None else 0
        f_unten = f_oben + (fenster.height() if fenster is not None else 800)
        oben = self.mapToGlobal(QPoint(0, 0))
        zeilen = sum(self.liste.liste.sizeHintForRow(r) + 2 for r in range(self.liste.liste.count()))
        wunsch = min(max(160, zeilen + (56 if self.liste.suche.isVisible() else 20)), int((f_unten - f_oben) * 0.62))
        platz_oben = oben.y() - f_oben - 8
        platz_unten = f_unten - (oben.y() + self.height()) - 8
        if platz_oben >= min(wunsch, 260) or platz_oben >= platz_unten:   # die Leiste liegt unten: Liste klappt nach oben auf
            h = min(wunsch, platz_oben)
            y = oben.y() - h - 4
        else:
            h = min(wunsch, platz_unten)
            y = oben.y() + self.height() + 4
        self.liste.resize(LISTE_BREITE, max(h, 120))
        self.liste.move(oben.x(), y)
        self.liste.show()
        self.liste.raise_()
        if self.liste.suche.isVisible():
            self.liste.suche.setFocus()
        else:
            self.liste.liste.setFocus()
        cur = self.liste.liste.currentItem()
        if cur is not None:
            QTimer.singleShot(0, lambda: self.liste.liste.scrollToItem(cur, QListWidget.PositionAtCenter))

    def offen(self) -> bool:
        return self.liste.isVisible()

    def _gewaehlt(self, i: int):
        if not (0 <= i < len(self.eintraege)):
            return
        geaendert = i != self._i or getattr(self, "_vorlaeufig", None) is not None
        self._i = i
        self._vorlaeufig = None
        self._anzeigen()
        if geaendert:
            self.geaendert.emit(i)

    def _anzeigen(self):
        e = self.eintraege[self._i] if 0 <= self._i < len(self.eintraege) else {}
        n = len(self.eintraege)
        v = getattr(self, "_vorlaeufig", None)
        self.knopf.setText(f"{v or e.get('text', '–')}   ▾")
        self.knopf.setAccessibleName(f"{self._titel}: {v or e.get('text', '')}" + ("" if v else f" ({self._i + 1} von {n})"))
        self.knopf.setToolTip("")
        for b in (self.b_zurueck, self.b_vor):
            b.setEnabled(n > 1)

    def eventFilter(self, obj, ev):
        if obj is self.knopf and ev.type() == QEvent.KeyPress:
            if ev.key() in (Qt.Key_Left, Qt.Key_Up):
                self.blaettern(-1)
                return True
            if ev.key() in (Qt.Key_Right, Qt.Key_Down):
                self.blaettern(+1)
                return True
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space, Qt.Key_F4):
                self.oeffnen()
                return True
        return super().eventFilter(obj, ev)
