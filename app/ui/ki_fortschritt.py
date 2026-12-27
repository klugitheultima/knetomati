"""PG1: Woran arbeitet die KI gerade, und wie weit ist sie? Fortschritt der KI-Sitzungen (MCP ``auftrag_bearbeitung``)
für die Fußzeile, die Karten der Auftragstafel und die Auftrags-Köpfe in Werkstatt und 3D.

Die Daten kommen aus ``auftraege.ki_warteschlange`` (nur lesen). ``stand()`` liefert einen gemeinsamen Beobachter, der
sie alle paar Sekunden neu liest und ``neu`` sendet – so bewegen sich Balken und „seit …“ ohne Neuladen der Seiten."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from app import kern
from app.ui.bausteine import label

TAKT_MS = 5000          # so oft liest der Beobachter die Aufträge neu (gelesen wird aus dem Speicher von „auftraege“)
LEER = {"in_arbeit": [], "als_naechstes": []}


# ---------------------------------------------------------------------------------------------- Texte (ohne Qt)
def schritt_text(e: dict) -> str:
    """„Clips prüfen (3/6)“ – oder ein Ersatz, wenn noch kein Schritt gemeldet ist."""
    nr, von = e.get("nr"), e.get("von")
    zahl = f"{nr}/{von}" if nr and von else (f"Schritt {nr}" if nr else "")
    if e.get("prozent") is not None:
        zahl = (zahl + " · " if zahl else "") + f"{int(round(float(e['prozent'])))} %"
    s = e.get("schritt") or ""
    if s and zahl:
        return f"{s} ({zahl})"
    if s or zahl:
        return s or zahl
    return "noch keine Fortschrittsmeldung" if e.get("gemeldet_fehlt") else "läuft"


def uhrzeit(iso) -> str:
    """ISO-Zeit → „12:05“ (bei anderem Tag „26.12. 23:40“); leer bei Unlesbarem."""
    if not iso:
        return ""
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return ""
    t = t.astimezone() if t.tzinfo else t
    heute = datetime.now().astimezone().date() if t.tzinfo else datetime.now().date()
    return t.strftime("%H:%M") if t.date() == heute else t.strftime("%d.%m. %H:%M")


def seit_text(e: dict) -> str:
    u = uhrzeit(e.get("seit"))
    return f"seit {u}" if u else ""


def still_text(e: dict) -> str:
    """„keine Meldung seit 25 min“, wenn die Sitzung länger als 20 min nichts gemeldet hat (sonst leer)."""
    m = e.get("still_min")
    if m is None or e.get("gemeldet_fehlt"):
        return ""
    return f"keine Meldung seit {m} min" if m < 120 else f"keine Meldung seit {m // 60} h"


def kloetzchen(e: dict, n: int = 6) -> str:
    """Kleiner Textbalken „▓▓▓░░░“: Schritt nr von von (bzw. Anteil); leer, wenn nichts bekannt ist."""
    nr, von = e.get("nr"), e.get("von")
    if isinstance(nr, int) and isinstance(von, int) and 0 < von <= 12 and e.get("prozent") is None:
        return "▓" * min(nr, von) + "░" * max(0, von - nr)
    a = e.get("anteil")
    if a is None:
        return ""
    voll = int(round(float(a) * n))
    return "▓" * voll + "░" * (n - voll)


def wer_text(e: dict) -> str:
    return e.get("wer") or "KI-Sitzung"


def name_text(e: dict) -> str:
    return e.get("titel") or e.get("modell") or e.get("id") or "Auftrag"


def zeile_text(e: dict, mit_name: bool = True, praefix: str = "") -> str:
    """Eine Zeile für Karte bzw. Kopf: „🤖 FZ6 · Clips prüfen (3/6) · seit 12:05 · keine Meldung seit 25 min“."""
    teile = ([name_text(e)] if mit_name else []) + [wer_text(e), schritt_text(e), seit_text(e), still_text(e)]
    return "🤖 " + (f"{praefix}: " if praefix else "") + " · ".join(t for t in teile if t)


def fuss_text(daten: dict) -> str:
    """Kompakt für die Fußzeile: „🤖 KI arbeitet an 3 · Name: Schritt (3/6) ▓▓▓░░░ · +5 in der Warteschlange“."""
    arbeit, warte = daten.get("in_arbeit") or [], daten.get("als_naechstes") or []
    if not arbeit and not warte:
        return ""
    if not arbeit:
        return f"🤖 KI: nichts in Arbeit · {len(warte)} in der Warteschlange"
    e = next((x for x in arbeit if not x.get("gemeldet_fehlt")), arbeit[0])
    k = kloetzchen(e)
    t = f"🤖 KI arbeitet an {len(arbeit)} · {name_text(e)}: {schritt_text(e)}" + (f" {k}" if k else "")
    s = still_text(e)
    if s:
        t += f" · ⚠ {s}"
    if warte:
        t += f" · +{len(warte)} in der Warteschlange"
    return t


STATUS_WARTE = {"zurueck": "zurück mit Wünschen", "vorab": "vorab geliefert, mit Wünschen", "freigegeben": "freigegeben",
                "eingang": "Eingang"}


# ---------------------------------------------------------------------------------------------- gemeinsamer Stand
class KiStand(QObject):
    """Liest die KI-Warteschlange alle TAKT_MS neu und sendet ``neu(daten)``. Ein Stand für alle Anzeigen."""
    neu = Signal(dict)

    def __init__(self):
        super().__init__()
        self.daten: dict = dict(LEER)
        self._timer = QTimer(self)
        self._timer.setInterval(TAKT_MS)
        self._timer.timeout.connect(self.aktualisieren)

    def starten(self):
        if not self._timer.isActive():
            self._timer.start()

    def aktualisieren(self) -> dict:
        self.daten = kern.wert("auftraege.ki_warteschlange", standard=None) or dict(LEER)
        self.neu.emit(self.daten)
        return self.daten

    def zum_auftrag(self, projekt, auftrag_id) -> dict | None:
        return next((e for e in self.daten.get("in_arbeit", []) if e["projekt"] == projekt and e["id"] == auftrag_id), None)

    def zum_modell(self, projekt, bereich, modell) -> dict | None:
        if not modell:
            return None
        return next((e for e in self.daten.get("in_arbeit", [])
                     if e["projekt"] == projekt and e.get("modell") == modell and (not bereich or e.get("bereich") == bereich)), None)


_STAND: KiStand | None = None


def stand() -> KiStand:
    """Der gemeinsame Stand (beim ersten Aufruf angelegt, liest sofort und läuft dann im Takt)."""
    global _STAND
    if _STAND is None:
        _STAND = KiStand()
        if QApplication.instance() is not None:
            _STAND.setParent(QApplication.instance())
        _STAND.aktualisieren()
        _STAND.starten()
    return _STAND


# ---------------------------------------------------------------------------------------------- Bausteine
class KiBalken(QProgressBar):
    """Schmaler Balken: Anteil 0..1 – oder unbestimmt, wenn kein Wert bekannt ist.

    Unbestimmt gleitet ein kurzes Stück ruhig von links nach rechts und beginnt dann wieder links (wie Qts
    „Beschäftigt“-Anzeige, aber langsam – Timo 27.12.: die eingebaute Animation war viel zu hektisch, Hin-und-Her
    wirkte unlogisch). Ein gemeinsamer Takt für alle Balken; ein Durchlauf dauert ``DURCHLAUF_S`` Sekunden."""

    DURCHLAUF_S = 6.0
    TAKT_MS = 40
    STUECK = 0.3                                   # Länge des gleitenden Stücks (Anteil der Breite)
    _alle: "list[KiBalken]" = []
    _takt: QTimer | None = None
    _phase = 0.0                                   # 0..1: Lage des Stücks im Durchlauf

    def __init__(self, breite: int | None = None):
        super().__init__()
        self.setObjectName("ki_balken")
        self.setTextVisible(False)
        self.setRange(0, 1000)
        self._unbestimmt = False
        if breite:
            self.setFixedWidth(breite)
        KiBalken._alle.append(self)

    @classmethod
    def _ticken(cls):
        cls._phase = (cls._phase + cls.TAKT_MS / 1000.0 / cls.DURCHLAUF_S) % 1.0
        lebend = []
        for b in cls._alle:
            try:
                if b._unbestimmt:
                    b.update()
                lebend.append(b)
            except RuntimeError:                   # Widget schon gelöscht
                pass
        cls._alle = lebend
        if not any(b._unbestimmt for b in lebend) and cls._takt is not None:
            cls._takt.stop()

    @classmethod
    def _takt_an(cls):
        if cls._takt is None:
            cls._takt = QTimer()
            cls._takt.setInterval(cls.TAKT_MS)
            cls._takt.timeout.connect(cls._ticken)
        if not cls._takt.isActive():
            cls._takt.start()

    def stueck(self) -> tuple[float, float]:
        """Lage des gleitenden Stücks als (von, bis) in Anteilen der Breite, auf 0..1 beschnitten."""
        start = KiBalken._phase * (1.0 + self.STUECK) - self.STUECK
        return max(0.0, start), min(1.0, start + self.STUECK)

    def paintEvent(self, e):
        if not self._unbestimmt:
            return super().paintEvent(e)
        from PySide6.QtGui import QColor, QLinearGradient, QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        radius = min(4.0, r.height() / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 22))
        p.drawRoundedRect(r, radius, radius)
        von, bis = self.stueck()
        if bis > von:
            x0, x1 = r.left() + von * r.width(), r.left() + bis * r.width()
            g = QLinearGradient(x0, 0, x1, 0)
            g.setColorAt(0.0, QColor("#ff8a2a"))
            g.setColorAt(0.6, QColor("#ff4f9a"))
            g.setColorAt(1.0, QColor("#ff2bd6"))
            p.setBrush(g)
            from PySide6.QtCore import QRectF
            p.drawRoundedRect(QRectF(x0, r.top(), x1 - x0, r.height()), radius, radius)
        p.end()

    def setze(self, anteil):
        self.setRange(0, 1000)
        if anteil is None:
            self._unbestimmt = True
            self.setValue(0)
            KiBalken._takt_an()
        else:
            self._unbestimmt = False
            self.setValue(int(max(0.0, min(1.0, float(anteil))) * 1000))
        self.update()

    def unbestimmt(self) -> bool:
        return self._unbestimmt


class KiFortschritt(QWidget):
    """Text + Balken für eine Karte oder einen Auftrags-Kopf. ``setze(None)`` versteckt ihn."""

    def __init__(self, mit_name: bool = False, rolle: str = "klein", balken_breite: int | None = None, praefix: str = ""):
        super().__init__()
        self.setObjectName("ki_fortschritt")
        self.mit_name, self.praefix = mit_name, praefix
        self._rolle = rolle
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 2, 0, 0)
        l.setSpacing(3)
        self.text = label("", rolle, wort=True)
        self.text.setObjectName("ki_fortschritt_text")
        self.balken = KiBalken(balken_breite)
        l.addWidget(self.text)
        l.addWidget(self.balken)
        self.eintrag: dict | None = None
        self.hide()

    def setze(self, e: dict | None):
        self.eintrag = e
        if not e:
            self.hide()
            return
        self.text.setText(zeile_text(e, self.mit_name, self.praefix))
        verlauf = [f"{uhrzeit(s.get('zeit'))}  {schritt_text(s)}" for s in (e.get("schritte") or [])[-6:]]
        self.setToolTip("Letzte Schritte:\n" + "\n".join(verlauf) if verlauf else "")
        rolle = "warn" if still_text(e) else self._rolle
        if self.text.property("rolle") != rolle:
            self.text.setProperty("rolle", rolle)
            self.text.style().unpolish(self.text)
            self.text.style().polish(self.text)
        self.balken.setze(e.get("anteil"))
        self.show()


class _Eintrag(QPushButton):
    """Eine Zeile der ausgeklappten Liste – Klick öffnet den Auftrag bzw. das Modell."""

    def __init__(self, e: dict, arbeit: bool):
        super().__init__()
        self.setObjectName("ki_liste_eintrag")
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self.eintrag = e
        l = QVBoxLayout(self)
        l.setContentsMargins(10, 6, 10, 6)
        l.setSpacing(2)
        if arbeit:
            kopf = label(f"<b>{name_text(e)}</b> · {wer_text(e)} · {seit_text(e) or '–'}", "text")
            l.addWidget(kopf)
            unter = label(schritt_text(e) + (f" · ⚠ {still_text(e)}" if still_text(e) else ""),
                          "warn" if still_text(e) else "dim", wort=True)
            l.addWidget(unter)
            self.balken = KiBalken()
            self.balken.setze(e.get("anteil"))
            l.addWidget(self.balken)
        else:
            l.addWidget(label(f"{name_text(e)} · {STATUS_WARTE.get(e.get('status'), e.get('status', ''))}", "dim"))
        for w in self.findChildren(QWidget):
            w.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setMinimumHeight(l.sizeHint().height())


class KiListe(QFrame):
    """Ausgeklappte Liste: je Auftrag Name, wer, Schritt, Balken, seit wann – darunter „Als Nächstes“."""
    gewaehlt = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("ki_liste")
        self.setProperty("rolle", "karte")
        self.setMinimumWidth(460)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(12, 10, 12, 10)
        self.lay.setSpacing(4)
        self.eintraege: list[_Eintrag] = []

    def fuellen(self, daten: dict, naechste_max: int = 8):
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.eintraege = []
        arbeit, warte = daten.get("in_arbeit") or [], daten.get("als_naechstes") or []
        self.lay.addWidget(label(f"🤖 KI arbeitet an {len(arbeit)}" if arbeit else "🤖 KI arbeitet gerade an nichts", "h3"))
        for e in arbeit:
            self._eintrag(e, True)
        self.lay.addWidget(label("Als Nächstes" + (f" ({len(warte)})" if warte else ""), "h3"))
        if not warte:
            self.lay.addWidget(label("Nichts in der Warteschlange.", "dim"))
        for e in warte[:naechste_max]:
            self._eintrag(e, False)
        if len(warte) > naechste_max:
            self.lay.addWidget(label(f"… und {len(warte) - naechste_max} weitere", "dim"))
        self.adjustSize()

    def _eintrag(self, e: dict, arbeit: bool):
        b = _Eintrag(e, arbeit)
        b.clicked.connect(lambda _=False, e=e: (self.hide(), self.gewaehlt.emit(e)))
        self.lay.addWidget(b)
        self.eintraege.append(b)


class KiLeiste(QWidget):
    """Fußzeile: kompakte Anzeige der KI-Arbeit; Klick klappt die Liste aus. Versteckt, wenn nichts ansteht."""
    oeffnen = Signal(dict)

    def __init__(self, beobachter: KiStand | None = None):
        super().__init__()
        self.setObjectName("ki_leiste")
        l = QHBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(8)
        self.knopf = QPushButton("")
        self.knopf.setObjectName("ki_leiste_knopf")
        self.knopf.setFlat(True)
        self.knopf.setCursor(Qt.PointingHandCursor)
        self.knopf.setToolTip("Woran die KI gerade arbeitet – klicken für die Liste mit allen Schritten und „Als Nächstes“")
        self.knopf.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.knopf.setMinimumWidth(60)
        self.knopf.clicked.connect(self.ausklappen)
        self.balken = KiBalken(90)
        l.addWidget(self.knopf, 1)
        l.addWidget(self.balken)
        self.liste = KiListe(self)
        self.liste.gewaehlt.connect(self.oeffnen)
        self.daten: dict = dict(LEER)
        self.beobachter = beobachter or stand()
        self.beobachter.neu.connect(self.setze)
        self.setze(self.beobachter.daten)

    def setze(self, daten: dict):
        self.daten = daten or dict(LEER)
        t = fuss_text(self.daten)
        self.knopf.setText(t)
        arbeit = self.daten.get("in_arbeit") or []
        e = next((x for x in arbeit if not x.get("gemeldet_fehlt")), arbeit[0] if arbeit else None)
        self.balken.setVisible(e is not None)
        if e is not None:
            self.balken.setze(e.get("anteil"))
        self.setVisible(bool(t))
        if self.liste.isVisible():
            self.liste.fuellen(self.daten)

    def ausklappen(self):
        self.liste.fuellen(self.daten)
        h = self.liste.sizeHint().height()
        pos = self.mapToGlobal(QPoint(0, -h - 6))
        self.liste.move(pos)
        self.liste.show()
