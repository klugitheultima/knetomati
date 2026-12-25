"""Prüfliste (UI13): Welche Wünsche hast du zu den Vorversionen geschrieben – und sind sie umgesetzt?

Gemeinsam für die 3D-Ansicht (oben in „Deine Wünsche“) und „Entscheiden“ (Klick auf „n Anmerkungen offen“).
Daten: ``entscheidung.pruefliste`` (dieselben Markierungen/Anmerkungen wie die „offenen Anmerkungen“, keine Kopie).
Je Eintrag: Haken (nur Timo), Bild der Stelle, Text, Version/Art/Zustand und die Antwort bzw. Verlaufsnotiz der KI.
Ein Klick auf den Eintrag meldet ``gewaehlt`` – die 3D-Ansicht springt dann an die Stelle (Kamera, Zustand, Pose).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app.theme import FARBEN, GROESSE
from app.ui.bausteine import knopf, label
from app.ui.hovercard import karte

STATUS = {"offen": ("☐", "offen", "warn"), "umgesetzt": ("☐", "laut KI umgesetzt – prüfen", "cyan"),
          "geprueft": ("☑", "von dir geprüft", "ok")}


def _knapp(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def kopf_text(zahlen: dict) -> str:
    """„1 offen · 1 laut KI umgesetzt · 2 geprüft“ (nur was vorkommt)."""
    teile = [f"{zahlen['offen']} offen"] if zahlen.get("offen") else []
    if zahlen.get("umgesetzt"):
        teile.append(f"{zahlen['umgesetzt']} laut KI umgesetzt")
    if zahlen.get("geprueft"):
        teile.append(f"{zahlen['geprueft']} geprüft")
    return " · ".join(teile) or "nichts zu prüfen"


class PruefEintrag(QFrame):
    gewaehlt = Signal(dict)
    abhaken = Signal(dict, bool)

    def __init__(self, e: dict, kompakt: bool = True):
        super().__init__()
        self.e = e
        self.setObjectName("pruef_eintrag")
        sym, wort, farbe = STATUS.get(e["status"], STATUS["offen"])
        rand = {"warn": FARBEN["warn"], "cyan": FARBEN["cyan"], "ok": FARBEN["ok"]}[farbe]
        self.setStyleSheet(f"QFrame#pruef_eintrag {{ background: rgba(23, 18, 51, 170); border: 1px solid {rand}; "
                           "border-radius: 10px; } QFrame#pruef_eintrag:hover { background: rgba(0, 229, 255, 26); }")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 6, 8, 6)
        h.setSpacing(8)
        self.b_haken = knopf(sym, "werkzeug", lambda: self.abhaken.emit(self.e, self.e["status"] != "geprueft"),
                             ("Geprüft abhaken", "Du hast nachgesehen: der Wunsch ist umgesetzt. Nochmal klicken nimmt den Haken zurück. "
                              "Abhaken kannst nur du – die KI meldet höchstens „umgesetzt“."))
        self.b_haken.setObjectName("pruef_haken")
        self.b_haken.setFixedSize(32, 30)
        self.b_haken.setStyleSheet(f"font-size: 17px; padding: 0; color: {rand};")
        h.addWidget(self.b_haken, 0, Qt.AlignTop)
        if e.get("bild"):
            pm = QPixmap(str(e["bild"]))
            if not pm.isNull():
                b = QLabel()
                b.setPixmap(pm.scaled(52, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                b.setFixedSize(54, 54)
                b.setAlignment(Qt.AlignCenter)
                b.setStyleSheet(f"border: 1px solid {FARBEN['line']}; border-radius: 6px;")
                b.setAttribute(Qt.WA_TransparentForMouseEvents)
                h.addWidget(b, 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(2)
        from app.ui.aenderung_chips import kurztext
        meta = [f"v{e['version']}" + (f" · Nr. {e['nr']}" if e.get("nr") is not None else " · Anmerkung")]
        if e.get("arten"):
            meta.append(kurztext(e["arten"]))
        if (e.get("pose") or {}).get("name"):
            meta.append(f"◐ {e['pose']['name']}")
        elif e.get("zustand"):
            meta.append(f"🧪 {e['zustand']}")
        if e.get("allgemein") and e.get("nr") is not None:
            meta.append("ohne Stelle")
        meta.append(wort)
        m = label(" · ".join(meta), "klein")
        m.setObjectName("pruef_meta")
        m.setStyleSheet(f"color: {rand}; font-size: {GROESSE['mini']}px; font-weight: 700;")
        v.addWidget(m)
        t = label(_knapp(e["text"], 150 if kompakt else 260), "durchgestrichen" if e["status"] == "geprueft" else "text", wort=True)
        t.setObjectName("pruef_text")
        t.setToolTip(e["text"])
        v.addWidget(t)
        if e.get("antwort"):
            wer = {"notiz": "KI (beim Abhaken)", "chat": "KI", "verlauf": f"KI zu v{e['version'] + 1}"}.get(e.get("antwort_quelle"), "KI")
            a = label(f"↳ {wer}: {_knapp(e['antwort'], 160 if kompakt else 300)}", "dim", wort=True)
            a.setObjectName("pruef_antwort")
            a.setToolTip(e["antwort"])
            a.setStyleSheet(f"font-size: {GROESSE['klein']}px;")
            v.addWidget(a)
        for w in (m, t):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        h.addLayout(v, 1)
        karte(self, f"Wunsch aus v{e['version']}", ("Klick springt in der 3D-Ansicht an die Stelle – mit Blickwinkel, Zustand und Stellung "
                                                     "wie beim Markieren." if e.get("kamera") else "Klick öffnet das Modell in der 3D-Ansicht."))

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.gewaehlt.emit(self.e)
        super().mousePressEvent(ev)


class PrueflisteWidget(QWidget):
    """Kopfzeile „✔ Zu prüfen aus früheren Versionen“ (klappt auf/zu) und die Einträge."""

    gewaehlt = Signal(dict)
    abhaken = Signal(dict, bool)
    umgeklappt = Signal(bool)                            # Liste auf/zu (Entscheiden: Bild macht dann Platz)

    def __init__(self, kompakt: bool = True, titel: str = "✔ Prüfliste – deine Wünsche zu früheren Versionen", max_hoehe: int = 320):
        super().__init__()
        self.setObjectName("pruefliste")
        self.kompakt = kompakt
        self.eintraege: list[dict] = []
        self.karten: list[PruefEintrag] = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.b_kopf = knopf(titel, "werkzeug", checkbar=True, klick=lambda an: self.aufklappen(an),
                            tip=("Prüfliste", "Was du zu den Vorversionen geschrieben hast – zum gezielten Nachsehen, ob es umgesetzt ist."))
        self.b_kopf.setObjectName("pruef_kopf")
        self._titel = titel
        v.addWidget(self.b_kopf)
        innen = QWidget()
        innen.setObjectName("pruef_innen")
        innen.setStyleSheet("QWidget#pruef_innen { background: transparent; }")
        self.lay = QVBoxLayout(innen)
        self.lay.setContentsMargins(0, 0, 6, 0)
        self.lay.setSpacing(6)
        self.liste = QScrollArea()                       # viele Wünsche: rollen statt die Einträge zu quetschen
        self.liste.setWidgetResizable(True)
        self.liste.setFrameShape(QFrame.NoFrame)
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.liste.setStyleSheet("QScrollArea { background: transparent; }")
        self.liste.viewport().setAutoFillBackground(False)
        self.liste.setWidget(innen)
        self.max_hoehe = max_hoehe
        v.addWidget(self.liste)
        self.b_kopf.setChecked(True)
        self.hide()

    def setze(self, eintraege: list[dict], zahlen: dict | None = None):
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.eintraege = list(eintraege)
        self.karten = []
        alt = [e for e in self.eintraege if not e.get("neu")]
        neu = [e for e in self.eintraege if e.get("neu")]
        for gruppe, ueber in ((alt, None), (neu, "Neu zu dieser Version (noch nicht abgeschickt)")):
            if gruppe and ueber and alt:
                u = label(ueber, "klein")
                u.setStyleSheet(f"color: {FARBEN['dim']}; font-weight: 700;")
                self.lay.addWidget(u)
            for e in sorted(gruppe, key=lambda e: ({"offen": 0, "umgesetzt": 1, "geprueft": 2}[e["status"]], e["version"], e.get("nr") or 0)):
                k = PruefEintrag(e, self.kompakt)
                k.gewaehlt.connect(self.gewaehlt)
                k.abhaken.connect(self.abhaken)
                self.lay.addWidget(k)
                self.karten.append(k)
        self.lay.addStretch(1)
        innen = self.liste.widget()
        innen.adjustSize()
        # höchstens max_hoehe, aber nie Mindesthöhe fürs Fenster erzwingen (sonst wächst das ganze Fenster mit)
        self.liste.setMinimumHeight(min(70, self.max_hoehe))
        self.liste.setMaximumHeight(min(self.max_hoehe, max(70, innen.sizeHint().height() + 4)))
        z = zahlen or {}
        self.b_kopf.setText(f"{self._titel}  ({kopf_text(z)})" if z else self._titel)
        self.setVisible(bool(self.eintraege))
        self.aufklappen(self.b_kopf.isChecked())

    def aufklappen(self, an: bool):
        if self.b_kopf.isChecked() != bool(an):
            self.b_kopf.setChecked(bool(an))
        self.liste.setVisible(bool(an))
        t = self.b_kopf.text().lstrip("▾▸ ")
        self.b_kopf.setText(("▾ " if an else "▸ ") + t)
        self.umgeklappt.emit(bool(an) and bool(self.eintraege))
