"""Aufträge: Spalten nach Status, Detail mit auftrag.md, Neuer Auftrag."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPen, QTextCursor, QTextFormat
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox,
                               QProgressBar, QScrollArea, QSizePolicy, QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from app import kern
from app.theme import FARBEN, GROESSE, STATUS, etikett_stil, status_art, status_klasse
from app.ui.bausteine import h2, h3, karte, knopf, label, textfeld, zeile
from app.ui.deko import STILE, Flaeche, alpha, organisch
from app.ui.dialoge import NeuerAuftragDialog, _Dialog
from app.ui.jobanzeige import AKTIV
from app.ui import ki_fortschritt
from app.ui.panel_stil import BildFeld, Hinweiskarte
from app.ui import anhaenge as anhang_ui
from app.ui import faul
from app.ui.anhaenge import AnhangKacheln
from app.ui import hovercard

MIME = "application/x-knetomati-auftrag"

# (Name, Status beim Ablegen, angezeigte Status, Erklärung in einer Zeile)
SPALTEN = [
    ("Eingang", "eingang", ("eingang",), "Neu angelegt – noch nichts passiert. Prüfen und freigeben."),
    ("Bei der KI", "zurueck", ("zurueck",),
     "Du hast nachbessern lassen – deine KI-Session arbeitet daran. Sag ihr: „Prüf den Auftrag …“"),
    ("Freigegeben", "freigegeben", ("freigegeben",), "Darf loslegen – das Programm startet es selbst, sobald die Grafikkarte frei ist."),
    ("In Arbeit", "in_arbeit", ("in_arbeit",), "Wird gerade geknetet. Das setzt nur das Programm, nicht du."),
    ("Wartet auf dich", "abnahme", ("abnahme",), "Ergebnis ist fertig und wartet auf dein Urteil."),
    ("Geparkt", "geparkt", (),
     "Zur Seite gelegt: Niemand arbeitet daran, nichts wartet auf dich – auch nicht in „Entscheiden“ oder in den Runden "
     "der KI. Karte hierher ziehen = parken, wieder herausziehen = weiterarbeiten (Status bleibt, wie er war)."),
    ("Bereitgestellt", "bereitgestellt", ("vorab", "bereitgestellt"),
     "Fertig und abgenommen; liegt zum Abholen bereit bzw. bei Schnelltests: fertig gespeichert. Oben als eigene Gruppe "
     "„🔄 Vorab geliefert – in Arbeit“: Das Spiel hat schon eine vorläufige Fassung, die Arbeit am Modell geht weiter."),
]
# VL1: Gruppe in der Spalte „Bereitgestellt“ (eine eigene Spalte wäre bei 1184 px zu breit)
VORAB_GRUPPE = ("🔄 Vorab geliefert – in Arbeit",
                "Das Spiel hat schon eine vorläufige Fassung (vorab geliefert); die Arbeit am Modell geht weiter. Mit deinen "
                "Wünschen baut die KI die nächste Version – die lieferst du dann als neue Vorab-Fassung oder endgültig.")
STATUS_NAME = {"eingang": "Eingang", "zurueck": "Bei der KI", "freigegeben": "Freigegeben", "in_arbeit": "In Arbeit",
               "abnahme": "Wartet auf dich", "bereitgestellt": "Bereitgestellt", "verworfen": "Verworfen",
               "zusammengefuehrt": "Zusammengeführt", "vorab": "Vorab geliefert – in Arbeit", "geparkt": "🅿️ Geparkt"}   # lebt in einem neueren Auftrag desselben Modells weiter (keine Spalte)
# Wohin eine Karte von Hand gezogen werden darf (alles andere geht nur über die Knöpfe/das Programm).
# „In Arbeit“ setzt nur das Programm; „Wartet auf dich“/„Bereitgestellt“ entstehen durch Kneten bzw. Abnehmen.
ERLAUBT = {
    "eingang": ("zurueck", "freigegeben"),
    "zurueck": ("eingang", "freigegeben"),
    "freigegeben": ("eingang",),
    "abnahme": ("zurueck",),            # = nachbessern lassen
    "bereitgestellt": ("abnahme",),     # = Abnahme zurücknehmen
}
# PK1: Parken geht bei allen offenen Aufträgen (Spalte „Geparkt“ bzw. Rechtsklick „🅿️ Parken“). Ziehen in die Spalte parkt,
# Herausziehen holt zurück: in die Spalte des eigenen Status (oder wohin der Status sonst wechseln darf).
PARKBAR = ("eingang", "freigegeben", "in_arbeit", "zurueck", "abnahme", "vorab")
GEPARKT = "geparkt"
SPALTE_MIN = 150          # Breite einer Spalte mit Karten
SPALTE_ZU = 50            # eingeklappte leere Spalte (wenn nicht alle nebeneinander passen)
WEG_TEXT = {"ki": "KI knetet", "skript": "🤖 KI baut", "hand": "Hand", "fremd": "Fremd"}
# Weg „Skript“: Eine KI-Sitzung baut das Modell mit Blender – nicht aus dem Bild kneten
SKRIPT_TIPP = ("Weg „Skript“: Diesen Auftrag baut eine KI-Sitzung mit Blender – nicht aus dem Bild kneten. "
               "Doppelklick öffnet ihn in der Werkstatt, dort „🤖 Von KI bauen lassen“.")


MD_CSS = """
body { color: #f6f2ff; font-size: 15px; }
h1 { color: #ffffff; font-size: 24px; }
h2 { color: #ffb066; font-size: 17px; }
a { color: #ff8a2a; }
code { color: #ffb066; font-family: "DejaVu Sans Mono"; }
td { padding: 3px 14px 3px 0; }
"""

WEG_LANG = {"ki": "KI (TRELLIS.2)", "skript": "🤖 KI baut (Blender-Skript)", "hand": "von Hand", "fremd": "Fremd/Bestand"}
MASS_NAME = {"hoehe": "Höhe", "breite": "Breite", "tiefe": "Tiefe", "laenge": "Länge", "grundriss": "Grundriss"}
BILD_ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def _zahl(v) -> str:
    return f"{v:g}".replace(".", ",") if isinstance(v, (int, float)) else str(v)


def datum_text(iso: str) -> str:
    """„2026-12-19T21:24:48+01:00“ -> „19.12.2026, 21:24“ (bei Unlesbarem der Rohtext)."""
    try:
        d, _, z = iso.partition("T")
        j, m, t = d.split("-")
        return f"{t}.{m}.{j}" + (f", {z[:5]}" if z else "")
    except ValueError:
        return iso or "–"


def masse_zeilen(a: dict) -> list[str]:
    """Maßforderungen des Auftrags als lesbare Zeilen: „Höhe 1,8 m“, „Breite höchstens 2 m“, „Länge 3–4 m“."""
    out = []
    for m in a.get("masse") or []:
        wert = _zahl(m.get("wert")) + (f"–{_zahl(m['wert2'])}" if m.get("wert2") is not None else "")
        art = {"hoechstens": "höchstens ", "mindestens": "mindestens "}.get(m.get("art", "genau"), "")
        out.append(f"{MASS_NAME.get(m.get('was'), m.get('was', '?'))} {art}{wert} {m.get('einheit', 'm')}")
    return out


def budget_text(a: dict, bereichs_budget=None) -> str:
    n = a.get("max_dreiecke") or bereichs_budget
    if not n:
        return "kein Budget festgelegt"
    return f"höchstens {int(n):,} Dreiecke".replace(",", ".") + ("" if a.get("max_dreiecke") else " (Vorgabe des Bereichs)")


def letzter_verlauf(a: dict, laenge=150) -> str:
    v = (a.get("verlauf") or [])
    if not v:
        return ""
    e = v[-1]
    notiz = " ".join((e.get("notiz") or "").split())
    notiz = notiz[:laenge] + " …" if len(notiz) > laenge else notiz
    return f"{datum_text(e.get('zeit', ''))}: {STATUS_NAME.get(e.get('status', ''), e.get('status', ''))}" + (f" – {notiz}" if notiz else "")


def steckbrief_daten(a: dict, bereichs_budget=None) -> dict:
    """Aufbereitete Texte für den Steckbrief (ohne Oberfläche, gut testbar)."""
    text, farbe = status_klasse(a.get("status", ""))
    return {"titel": a.get("titel", a.get("id", "")), "status": STATUS_NAME.get(a.get("status", ""), text), "farbe": farbe,
            "weg": WEG_LANG.get(a.get("weg", ""), a.get("weg", "–")), "absender": a.get("absender") or "–",
            "datum": datum_text(a.get("erstellt", "")), "ort": " · ".join(x for x in (a.get("bereich"), a.get("modell")) if x) or "–",
            "masse": masse_zeilen(a), "budget": budget_text(a, bereichs_budget), "nacht": bool(a.get("nacht")),
            "anweisung": (a.get("beschreibung") or "").strip(), "zuletzt": letzter_verlauf(a)}


def anhang_bild(projekt_id: str, a: dict):
    """Erstes Bild aus den Anhängen des Auftrags, sonst das Quellbild des Modells (oder None)."""
    pd = kern.projekt_dir(projekt_id)
    if pd is not None and (pd / "auftraege").is_dir():
        for ordner in sorted((pd / "auftraege").iterdir()):
            if ordner.name.split("_", 1)[-1] == a.get("id"):
                for n in a.get("anhaenge") or []:
                    p = ordner / "anhaenge" / n
                    if p.is_file() and p.suffix.lower() in BILD_ENDUNGEN:
                        return p
    if a.get("bereich") and a.get("modell"):
        ok, md = kern.rufe("projekte.modell_pfad", projekt_id, a["bereich"], a["modell"])
        if ok and (md / "quellen").is_dir():
            for p in sorted((md / "quellen").iterdir()):
                if p.suffix.lower() in BILD_ENDUNGEN:
                    return p
    return None


def markdown_faerben(doc):
    """setMarkdown ignoriert Stylesheets: Überschriften, Fett und Code nachträglich in Theme-Farben färben."""
    cur = QTextCursor(doc)
    block = doc.begin()
    while block.isValid():
        stufe = block.blockFormat().headingLevel()
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.isValid():
                cf = frag.charFormat()
                if stufe == 1:
                    farbe, gr = "#ffffff", 20
                elif stufe:
                    farbe, gr = FARBEN["cyan"], 13
                elif cf.fontFixedPitch() or "mono" in str(cf.fontFamilies()).lower():
                    farbe, gr = FARBEN["accent2"], 0
                elif cf.fontWeight() > QFont.Normal:
                    farbe, gr = "#ffffff", 0
                else:
                    farbe, gr = FARBEN["text"], 0
                cur.setPosition(frag.position())
                cur.setPosition(frag.position() + frag.length(), QTextCursor.KeepAnchor)
                f = cur.charFormat()
                f.setForeground(QColor(farbe))
                if gr:
                    f.setFontPointSize(gr * 0.75)
                cur.mergeCharFormat(f)
            it += 1
        block = block.next()


class Steckbrief(QWidget):
    """Der Auftrag als Steckbrief: Vorlagebild links, rechts Status, Weg, Absender, Datum, Maße, Budget und die Anweisung."""

    def __init__(self):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 4, 0, 0)
        h.setSpacing(18)
        self.bild = BildFeld("VORLAGE", FARBEN["cyan"], (20, 6, 20, 6), "kein Bild dabei", (230, 190))
        self.bild.setFixedWidth(270)
        h.addWidget(self.bild, 0)
        r = QVBoxLayout()
        r.setSpacing(8)
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.status = label("", "fett")
        self.weg = label("", "etikett")
        self.nacht = label("🌙 Nachtbetrieb", "klein")
        for w in (self.status, self.weg, self.nacht):
            chips.addWidget(w)
        chips.addStretch(1)
        r.addLayout(chips)
        self.raster = QGridLayout()
        self.raster.setHorizontalSpacing(16)
        self.raster.setVerticalSpacing(5)
        self.raster.setColumnStretch(1, 1)
        self.werte: dict[str, QLabel] = {}
        for i, (k, name) in enumerate((("absender", "Absender"), ("datum", "Erstellt"), ("ort", "Bereich · Modell"),
                                       ("masse", "Maße"), ("budget", "Budget"))):
            self.raster.addWidget(label(name, "dim"), i, 0, Qt.AlignTop)
            w = label("", "fett", wort=True)
            w.setStyleSheet("font-weight: 600;")
            self.werte[k] = w
            self.raster.addWidget(w, i, 1)
        r.addLayout(self.raster)
        r.addWidget(label("Anweisung", "h3"))
        self.anweisung = label("", None, wort=True)
        self.anweisung.setProperty("rolle", "zitat")
        self.anweisung.setTextInteractionFlags(Qt.TextSelectableByMouse)
        r.addWidget(self.anweisung)
        self.zuletzt = label("", "klein", wort=True)
        r.addWidget(self.zuletzt)
        r.addStretch(1)
        h.addLayout(r, 1)

    def zeige(self, d: dict, bild):
        self.bild.setze_bild(bild)
        self.status.setText(d["status"])
        self.status.setStyleSheet(etikett_stil(d["farbe"]) + "font-size: 14px; padding: 3px 12px; border-radius: 11px;")
        self.weg.setText(d["weg"])
        self.weg.setProperty("art", {v: k for k, v in WEG_LANG.items()}.get(d["weg"], ""))
        self.weg.style().unpolish(self.weg)
        self.weg.style().polish(self.weg)
        self.nacht.setVisible(d["nacht"])
        for k in ("absender", "datum", "ort", "budget"):
            self.werte[k].setText(d[k])
        self.werte["masse"].setText("\n".join(d["masse"]) if d["masse"] else "keine Maße vorgegeben")
        self.anweisung.setText(d["anweisung"] or "Keine Anweisung geschrieben.")
        self.zuletzt.setText(("Zuletzt: " + d["zuletzt"]) if d["zuletzt"] else "")
        self.zuletzt.setVisible(bool(d["zuletzt"]))


def md_aufbereiten(text: str) -> str:
    """Macht aus auftrag.md etwas Lesbares: Kopfdaten als Tabelle, leere Abschnitte fallen weg."""
    zeilen = text.splitlines()
    titel, kopf, abschnitte, aktuell = "", [], [], None
    for z in zeilen:
        if z.startswith("## "):
            aktuell = [z[3:].strip(), []]
            abschnitte.append(aktuell)
        elif aktuell is not None:
            aktuell[1].append(z)
        elif z.startswith("# ") and not titel:
            titel = z[2:].strip()
        elif ":" in z and z.split(":", 1)[0].strip().replace("_", "").isalnum():
            k, v = z.split(":", 1)
            if v.strip():
                kopf.append((k.strip(), v.strip()))
    out = [f"# {titel}" if titel else ""]
    if kopf:
        out += [""] + [f"- **{k}:** {v}" for k, v in kopf]
    for name, inhalt in abschnitte:
        body = "\n".join(inhalt).strip()
        if body:
            out += ["", f"## {name}", "", body]
    return "\n".join(out)




def absender_text(absender) -> str:
    """AE1: Absender für die Karte: „von Spiel-Session · Paket X, auf Timos Wunsch …“ – Hauptname zuerst, der Zusatz
    in Klammern danach (die Karte kürzt am Ende mit „…“; der ganze Text steht im Tooltip der Karte)."""
    t = " ".join(str(absender or "").split())
    if t.lower() == "timo":
        t = "Timo"
    haupt, _, rest = t.partition(" (")
    rest = rest.rstrip(")").strip()
    return "von " + haupt.strip() + (f" · {rest}" if rest else "")


class _GekuerztLabel(QLabel):
    """Einzeiliges Label, das bei Platzmangel mit „…“ gekürzt gezeichnet wird und die Karte nie verbreitert."""

    def __init__(self, text: str, rolle: str | None = None):
        super().__init__(text)
        if rolle:
            self.setProperty("rolle", rolle)
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(10)

    def paintEvent(self, e):
        if self.width() >= self.sizeHint().width():
            return super().paintEvent(e)
        p = QPainter(self)
        r = self.contentsRect()
        t = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, r.width())
        self.style().drawItemText(p, r, int(self.alignment()), self.palette(), self.isEnabled(), t, self.foregroundRole())


class _Karte(QFrame):
    """Auftragskarte: Klick = wählen, Doppelklick = öffnen (Werkstatt bzw. Ergebnis), Ziehen = in andere Spalte, Rechtsklick = Menü."""

    geklickt = Signal()
    doppelt = Signal()
    menue = Signal(QPoint)

    def __init__(self, auftrag_id: str, ziehbar=True, status: str = ""):
        super().__init__()
        self.auftrag_id = auftrag_id
        self.status = status
        self._ziehbar = ziehbar
        self._start = None
        self._gezogen = False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        lay = self.layout()
        if lay is not None and lay.hasHeightForWidth():            # umbrochene Titel nicht abschneiden
            h = lay.heightForWidth(self.width())
            if h > 0 and abs(h - self.minimumHeight()) > 1:
                self.setMinimumHeight(h)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._start = e.position().toPoint()
            self._gezogen = False

    def mouseMoveEvent(self, e):
        if self._start is None or not (e.buttons() & Qt.LeftButton) or not self._ziehbar:
            return
        if (e.position().toPoint() - self._start).manhattanLength() < QApplication.startDragDistance():
            return
        self._gezogen = True
        md = QMimeData()
        md.setData(MIME, f"{self.auftrag_id}\n{self.status}".encode("utf-8"))
        d = QDrag(self)
        d.setMimeData(md)
        pm = self.grab()
        d.setPixmap(pm)
        d.setHotSpot(self._start)
        self._start = None
        d.exec(Qt.MoveAction)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._start is not None and not self._gezogen:
            self.geklickt.emit()
        self._start = None

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.doppelt.emit()

    def contextMenuEvent(self, e):
        self.geklickt.emit()
        self.menue.emit(e.globalPos())


class _Spalte(Flaeche):
    """Eine Statusspalte: Kopf mit Erklärzeile, Karten, nimmt per Ziehen Karten an."""

    abgelegt = Signal(str, str)         # Auftrags-ID, Zielstatus

    def __init__(self, name: str, ziel: str, erklaerung: str, stati: tuple = ()):
        super().__init__("spalte")
        self.ziel = ziel
        self.name = name
        self.stati = tuple(stati)
        self.farbe = QColor(STATUS[status_art(ziel)]["farbe"])
        self._drueber = False
        self.eingeklappt = False
        self.setAcceptDrops(True)
        self.setMinimumWidth(SPALTE_MIN)
        self.setMinimumHeight(250)
        l = QVBoxLayout(self)
        l.setContentsMargins(10, 10, 10, 14)
        l.setSpacing(6)
        kopf = QHBoxLayout()
        kopf.setSpacing(6)
        sym = STATUS[status_art(ziel)]["symbol"]
        self.symbol = sym
        self.kopf = label(f"{sym} {name}", "abschnitt")
        self.kopf.setStyleSheet(f"margin-top: 0px; color: {self.farbe.lighter(115).name()};")
        hovercard.karte(self.kopf, name, erklaerung)
        self.zahl = label("0", None)
        self.zahl.setAlignment(Qt.AlignCenter)
        self.zahl.setMinimumWidth(24)
        self.zahl.setFixedHeight(20)
        c = self.farbe
        self.zahl.setStyleSheet(f"background: {c.name()}; color: {FARBEN['auf_akzent']}; border-radius: 10px; font-weight: 800;"
                                f"font-size: {GROESSE['mini']}px; padding: 0 6px;")
        kopf.addWidget(self.kopf)
        kopf.addStretch(1)
        kopf.addWidget(self.zahl)
        l.addLayout(kopf)
        self.erklaerung = label(erklaerung, "klein", wort=True)       # steht jetzt in der Hover-Karte am Spaltenkopf
        self.erklaerung.hide()
        l.addWidget(self.erklaerung)
        self.inhalt = QVBoxLayout()
        self.inhalt.setSpacing(7)
        l.addLayout(self.inhalt)
        l.addStretch(1)
        self._kopf_layout = kopf

    def einklappen(self, an: bool):
        """PK1: Leere Spalte schmal (nur Symbol, Name senkrecht) – so passen alle Spalten auch bei 1184 px nebeneinander.
        Sie nimmt weiter Karten an."""
        an = bool(an)
        if an == self.eingeklappt:
            return
        self.eingeklappt = an
        self.kopf.setText(self.symbol if an else f"{self.symbol} {self.name}")
        self.zahl.setVisible(not an)
        for i in range(self.inhalt.count()):
            w = self.inhalt.itemAt(i).widget()
            if w is not None:
                w.setVisible(not an)
        m = self.layout().contentsMargins()
        self.layout().setContentsMargins(4 if an else 10, m.top(), 4 if an else 10, m.bottom())
        if an:
            self.setFixedWidth(SPALTE_ZU)
            self.setToolTip(f"{self.name} – leer. Karten hierher ziehen.")
        else:
            self.setMinimumWidth(SPALTE_MIN)
            self.setMaximumWidth(16777215)
            self.setToolTip("")
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.eingeklappt:                                    # Name senkrecht, damit nichts unbemerkt verschwindet
            p1 = QPainter(self)
            p1.setRenderHint(QPainter.Antialiasing)
            p1.setPen(self.farbe.lighter(115))
            f = p1.font()
            f.setBold(True)
            p1.setFont(f)
            p1.translate(self.width() / 2 + p1.fontMetrics().ascent() / 2 - 2, 46)
            p1.rotate(90)
            p1.drawText(0, 0, f"{self.name} · 0")
            p1.end()
        p0 = QPainter(self)                                     # Statusfarbe als leuchtende Kante oben
        p0.setRenderHint(QPainter.Antialiasing)
        for b_, a_ in ((6, 0.12), (2.5, 0.9)):
            p0.setPen(QPen(alpha(self.farbe, a_), b_, Qt.SolidLine, Qt.RoundCap))
            p0.drawLine(QPointF(24, 2.5), QPointF(min(self.width() - 24, 110), 2.5))
        p0.end()
        if self._drueber:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
            pfad = organisch(r, *STILE["spalte"][0])
            p.fillPath(pfad, alpha(FARBEN["cyan"], 0.07))
            p.setPen(QPen(alpha(FARBEN["cyan"], 0.9), 2))
            p.drawPath(pfad)

    def _darf(self, e) -> bool:
        """Nur Spalten, in die die gezogene Karte wirklich darf, nehmen sie an (sonst Verbots-Zeiger)."""
        if not e.mimeData().hasFormat(MIME):
            return False
        teile = bytes(e.mimeData().data(MIME)).decode("utf-8").split("\n")
        status = teile[1] if len(teile) > 1 else ""
        return darf_ablegen(status, self.ziel, self.stati)

    def dragEnterEvent(self, e):
        if self._darf(e):
            e.acceptProposedAction()
            self._drueber = True
            self.update()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if self._darf(e):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._drueber = False
        self.update()

    def dropEvent(self, e):
        self._drueber = False
        self.update()
        if self._darf(e):
            e.acceptProposedAction()
            self.abgelegt.emit(bytes(e.mimeData().data(MIME)).decode("utf-8").split("\n")[0], self.ziel)


def darf_ablegen(karte_status: str, ziel: str, ziel_stati: tuple = ()) -> bool:
    """Darf eine Karte (Status bzw. „geparkt:<Status>“) in die Spalte ``ziel``? PK1: Offenes darf in „Geparkt“; Geparktes
    darf zurück in die Spalte seines Status oder dorthin, wohin der Status sonst wechseln darf."""
    if karte_status.startswith(GEPARKT + ":"):
        st = karte_status.split(":", 1)[1]
        return ziel != GEPARKT and (st in ziel_stati or ziel in ERLAUBT.get(st, ()))
    if ziel == GEPARKT:
        return karte_status in PARKBAR
    return ziel in ERLAUBT.get(karte_status, ())


class _BearbeitenDialog(_Dialog):
    def __init__(self, parent, auftrag: dict):
        super().__init__(parent, "Auftrag bearbeiten")
        self.feld("Titel")
        self.titel = QLineEdit(auftrag.get("titel", ""))
        self.l.addWidget(self.titel)
        self.feld("Beschreibung")
        self.text = textfeld(auftrag.get("beschreibung", ""), 120)
        self.l.addWidget(self.text)
        self.nacht = QCheckBox("im Nachtbetrieb abarbeiten")
        self.nacht.setChecked(bool(auftrag.get("nacht")))
        self.l.addWidget(self.nacht)
        self.fuss("Speichern", self.accept)


NUR_ICH_TEXT = "👉 Nur was mich braucht"
NUR_ICH_STATI = ("eingang", "abnahme")       # Spalten, in denen Timo etwas tun muss (LE1, app/ui/braucht_dich.py)
HINWEIS_ALLE = ("Karten ziehen oder rechts anklicken, um den Status zu ändern. Doppelklick öffnet das Ergebnis – "
                "oder, solange es noch keins gibt, den Auftrag in der Werkstatt.")
HINWEIS_NUR_ICH = ("Nur was dich braucht: Aufträge im Eingang prüfen und freigeben, fertige Ergebnisse beurteilen. "
                   "Was bei der KI ist oder geknetet wird, läuft von selbst – „Alle“ zeigt die ganze Tafel.")


def _ohne_bearbeitung(liste: list[dict]) -> list[dict]:
    return [{k: v for k, v in a.items() if k != "bearbeitung"} for a in liste]


class AuftraegeAnsicht(QWidget):
    ergebnis_ansehen = Signal(str, str)     # bereich, modell
    gehe_abnahme = ergebnis_ansehen         # alter Name
    in_werkstatt = Signal(str, str, str)    # bereich, modell, auftrag_id – Auftrag in der Werkstatt öffnen

    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.gewaehlt = ""
        self._auftraege: list[dict] = []
        self._karten: dict[str, _Karte] = {}
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 14, 14, 14)
        self.titel = label("Aufträge", "h1")
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("Suchen …")
        self.suche.setFixedWidth(200)
        self.suche.textChanged.connect(self.neu)
        self.b_neu = knopf("+ Neuer Auftrag", "primaer", self._neu)
        from app.ui.bausteine import Segment             # LE1: „Nur was mich braucht“ – nur Spalten, in denen du etwas tun musst
        self._nur_ich = False
        self.nur_ich = Segment(["Alle", NUR_ICH_TEXT], 0,
                               ["Die ganze Tafel: auch was bei der KI ist, freigegeben ist oder gerade geknetet wird",
                                "Nur, wo du etwas tun musst: Aufträge im Eingang prüfen und freigeben, Ergebnisse beurteilen"])
        self.nur_ich.setObjectName("auftrag_filter")
        self.nur_ich.geaendert.connect(lambda i: self.setze_nur_ich(i == 1))
        l.addWidget(zeile(self.titel, "|", self.nur_ich, self.suche, self.b_neu))
        self.hinweis = label(HINWEIS_ALLE, "dim", wort=True)
        l.addWidget(self.hinweis)
        # Tafel oben (scrollt bei vielen Karten), Detail unten – dazwischen ein Teiler, damit das Detail lesbar bleibt
        self.tafel = QWidget()
        self.spalten = QHBoxLayout(self.tafel)
        self.spalten.setContentsMargins(0, 0, 0, 0)
        self.spalten.setSpacing(8)
        tafel_scroll = QScrollArea()
        tafel_scroll.setObjectName("auftrag_tafel")
        tafel_scroll.setWidgetResizable(True)
        tafel_scroll.setFrameShape(QFrame.NoFrame)
        tafel_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)   # PK1: lieber scrollen als abschneiden
        tafel_scroll.setWidget(self.tafel)
        self.tafel_scroll = tafel_scroll
        tafel_scroll.viewport().installEventFilter(self)
        tafel_scroll.setMinimumHeight(260)
        self.teiler = QSplitter(Qt.Vertical)
        self.teiler.setObjectName("auftrag_teiler")
        self.teiler.setChildrenCollapsible(False)
        self.teiler.addWidget(tafel_scroll)
        l.addWidget(self.teiler, 1)
        self.spaltenwidgets: list[_Spalte] = []
        for name, ziel, stati, erkl in SPALTEN:
            sp = _Spalte(name, ziel, erkl, stati)
            sp.abgelegt.connect(self._abgelegt)
            self.spalten.addWidget(sp, 1)
            self.spaltenwidgets.append(sp)
        # Kompatibilität: alte Namen
        self.spaltenkoepfe = [s.kopf for s in self.spaltenwidgets]
        self.spaltenlayouts = [s.inhalt for s in self.spaltenwidgets]
        self.detail = karte()
        self.detail.setProperty("rolle", "karte")
        self.d_titel = h2("")
        self.d_status = label("", "dim")
        self.d_ansehen = knopf("🧊 Ergebnis ansehen", "primaer", self._ansehen_gewaehlt)
        self.d_werkstatt = knopf("🖐 In der Werkstatt öffnen", None, self._werkstatt_gewaehlt,
                                 ("In der Werkstatt öffnen", "Wählt das Modell, zeigt Auftragsdaten und Anhänge daneben – "
                                  "dort übernimmst du ein Referenzbild oder ziehst ein eigenes hinein."))
        self.d_werkstatt.setObjectName("auftrag_werkstatt")
        self.d_bearbeiten = knopf("Bearbeiten", klick=self._bearbeiten)
        self.d_menue = knopf("Status ändern ▾")
        self.d_menue.clicked.connect(self._detail_menue)
        self.d_freigeben = knopf("Freigeben", klick=self._freigeben)
        self.d_verwerfen = knopf("Verwerfen", "gefahr", self._verwerfen)
        self.d_roh = knopf("Rohtext", checkbar=True, tip="Zwischen Steckbrief und dem Rohtext (auftrag.md) umschalten")
        self.d_roh.toggled.connect(self._roh)
        self.detail.layout().addWidget(zeile(self.d_titel, self.d_status, "|", self.d_ansehen, self.d_werkstatt, self.d_bearbeiten, self.d_menue, self.d_roh))
        self.d_steck = Steckbrief()                              # Steckbrief (Standard)
        self.d_ansicht = QTextBrowser()                          # Markdown der auftrag.md (Knopf „Rohtext“)
        self.d_ansicht.setObjectName("auftrag_md")
        self.d_ansicht.setOpenExternalLinks(False)
        self.d_ansicht.setMinimumHeight(220)
        self.d_ansicht.document().setDefaultStyleSheet(MD_CSS)
        self.d_ansicht.hide()
        self.detail.layout().addWidget(self.d_steck)
        self.d_anh_titel = label("Anhänge – Doppelklick zum Ansehen (nur lesen)", "h3")
        self.d_anh = AnhangKacheln(72)
        self.d_anh.setFixedHeight(128)
        self.d_anh.ansehen.connect(self._anhang_ansehen)
        self.detail.layout().addWidget(self.d_anh_titel)
        self.detail.layout().addWidget(self.d_anh)
        self.detail.layout().addWidget(self.d_ansicht, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.detail)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMinimumHeight(240)
        self.detail_scroll = scroll
        self.teiler.addWidget(scroll)
        self.teiler.setStretchFactor(0, 3)
        self.teiler.setStretchFactor(1, 2)
        self.leer = Hinweiskarte("📋", "Noch keine Aufträge", "Ein Auftrag sagt, was gebaut werden soll – mit Bild, Maßen und "
                                 "Wünschen. Du kannst auch einfach ein Bild ins Fenster ziehen: dann entsteht er von selbst.",
                                 "+ Ersten Auftrag anlegen", self._neu)
        l.addWidget(self.leer)
        l.addStretch(0)
        kontext.daten_geaendert.connect(self.neu)
        kontext.projekt_geaendert.connect(lambda _: self.neu())
        kontext.job_ereignis.connect(self._job_ereignis)
        self._job_stati: dict = {}                       # PF1: job_id -> letzter Status (Fortschritt ohne Neuaufbau)
        self._stand = None
        self._wacht = QTimer(self)                       # Änderungen von außen (KI/MCP schreibt auftrag.json) sparsam nachladen
        self._wacht.setInterval(3000)
        self._wacht.timeout.connect(self._pruefe_aussen)
        self._ki_stand = ki_fortschritt.stand()          # PG1: Fortschritt der KI-Sitzungen je Karte, ohne Neuaufbau
        self._ki_stand.neu.connect(self._ki_neu)
        self.neu()

    def eventFilter(self, obj, e):
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.Resize and obj is self.tafel_scroll.viewport():
            self._spalten_anpassen()
        return super().eventFilter(obj, e)

    def _spalten_anpassen(self):
        """PK1: Passen nicht alle sichtbaren Spalten mit SPALTE_MIN nebeneinander, werden leere Spalten schmal
        eingeklappt; reicht auch das nicht, scrollt die Tafel waagerecht (nie unbemerkt abgeschnitten)."""
        sichtbar = [sp for sp in self.spaltenwidgets if not sp.isHidden()]
        if not sichtbar:
            return
        breite = self.tafel_scroll.viewport().width()
        abstand = self.spalten.spacing() * (len(sichtbar) - 1)
        eng = len(sichtbar) * (SPALTE_MIN + 10) + abstand > breite
        for sp in self.spaltenwidgets:
            sp.einklappen(eng and not sp.isHidden() and sp.zahl.text() == "0")

    def meldungs_zeile(self):
        """Kurzmeldungen erscheinen in der Titelzeile, frei zwischen Titel und Knöpfen."""
        z = self.titel.parentWidget()
        return z, z.rect()

    def _fingerabdruck(self):
        k = self.kontext
        if not k.projekt:
            return None
        try:
            from core.dienste import auftraege
            dd = auftraege._dir(k.projekt)
            if not dd.is_dir():
                return ()
            return tuple(sorted((p.name, p.stat().st_mtime_ns) for p in dd.glob("*/auftrag.json")))
        except OSError:
            return None

    def _pruefe_aussen(self):
        if not self.isVisible():
            return
        fa = self._fingerabdruck()
        if fa == self._stand:
            return
        k = self.kontext
        if self._stand is not None and k.projekt:
            # PG1: Hat die KI nur ihren Fortschritt gemeldet (Feld „bearbeitung“), bleiben die Karten stehen –
            # nur die Balken ziehen nach. Alles andere baut die Tafel neu.
            neu_liste = kern.wert("auftraege.liste", k.projekt, standard=None)
            if neu_liste is not None and _ohne_bearbeitung(neu_liste) == _ohne_bearbeitung(self._auftraege) and \
                    all(getattr(self._karten.get(a["id"]), "_ki", None) is not None or not a.get("bearbeitung")
                        for a in neu_liste):
                self._stand, self._auftraege = fa, neu_liste
                self._ki_stand.aktualisieren()
                return
        self.neu()

    def _ki_neu(self, _daten=None):
        """PG1: Balken, Schritt und „seit …“ der KI auf den Karten nachziehen (Takt des gemeinsamen Stands)."""
        p = self.kontext.projekt
        for aid, c in list(self._karten.items()):
            w = getattr(c, "_ki", None)
            if w is not None:
                try:
                    w.setze(self._ki_stand.zum_auftrag(p, aid))
                except RuntimeError:              # Karte gerade gelöscht
                    pass

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_teiler_gesetzt", False):        # anfangs: Tafel etwa 60 %, Detail 40 % der Höhe
            self._teiler_gesetzt = True
            h = max(600, self.teiler.height())
            self.teiler.setSizes([int(h * 0.6), int(h * 0.4)])
        self._wacht.start()
        self._pruefe_aussen()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._wacht.stop()

    # ---------- Aufbau ----------
    def _job_ereignis(self, e: dict):
        """PF1: Ein laufender Job meldet nur Fortschritt (gleicher Status) → nur Balken und Text der Karte nachziehen.
        Erst ein Statuswechsel baut die Tafel neu (vorher: bei jedem Fortschrittsschritt alle Karten, ~0,6 s)."""
        job = e.get("job") or {}
        jid, st = job.get("id"), job.get("status")
        alt = self._job_stati.get(jid)
        self._job_stati[jid] = st
        if jid is not None and alt == st and st in AKTIV:
            c = self._karten.get((job.get("daten") or {}).get("auftrag"))
            fs = getattr(c, "_fortschritt", None)
            if fs is not None:
                anteil = float(job.get("anteil", 0) or 0)
                fs[0].setText(f"{job.get('meldung', '')} · {int(anteil * 100)} %")
                fs[1].setValue(int(anteil * 1000))
            return
        self.neu()

    def setze_nur_ich(self, an: bool):
        """LE1: Filter „Nur was mich braucht“ an/aus (der Schalter oben zeigt ihn)."""
        an = bool(an)
        if self.nur_ich.index() != (1 if an else 0):
            self.nur_ich.setze(1 if an else 0)
        if an != self._nur_ich:
            self._nur_ich = an
            self.neu()

    def nur_ich_an(self) -> bool:
        return self._nur_ich

    def neu(self, *_):
        k = self.kontext
        self._ki_stand.aktualisieren()                   # frische KI-Fortschritte für die Karten
        self.titel.setText(f"Aufträge – {k.projekt_name()}" if k.projekt else "Aufträge")
        self._stand = self._fingerabdruck()
        self._auftraege = kern.wert("auftraege.liste", k.projekt, standard=[]) if k.projekt else []
        such = self.suche.text().strip().lower()
        for sp in self.spaltenwidgets:
            while sp.inhalt.count():
                w = sp.inhalt.takeAt(0).widget()
                if w:
                    w.deleteLater()
        self._karten = {}
        cache: dict = {}
        from app.ui.braucht_dich import auftrag_braucht_dich
        nur_ich = self._nur_ich
        mich = [a for a in self._auftraege if auftrag_braucht_dich(a)]
        b1 = self.nur_ich.knoepfe[1]
        b1.setText(NUR_ICH_TEXT + (f" ({len(mich)})" if mich else ""))
        b1.setMinimumWidth(b1.fontMetrics().horizontalAdvance(b1.text()) + 40)   # Emoji wird sonst zu schmal gemessen
        self.hinweis.setText(HINWEIS_NUR_ICH if nur_ich else HINWEIS_ALLE)
        for i, (name, ziel, stati, _erkl) in enumerate(SPALTEN):
            sp = self.spaltenwidgets[i]
            sp.einklappen(False)
            sp.setVisible(not nur_ich or any(st in NUR_ICH_STATI for st in stati))
            # PK1: Geparktes steht nur in „Geparkt“ (nicht in der Spalte seines Status)
            treffer = [a for a in (mich if nur_ich else self._auftraege)
                       if (bool(a.get("geparkt")) if ziel == GEPARKT else (a.get("status") in stati and not a.get("geparkt")))
                       and (not such or such in (a.get("titel", "") + a.get("beschreibung", "")).lower())]
            sp.zahl.setText(str(len(treffer)))
            if not treffer:
                leer = ({"Eingang": "Nichts zu prüfen ✓", "Wartet auf dich": "Nichts zu beurteilen ✓"}.get(name, "Hierher ziehen")
                        if nur_ich else
                        {"In Arbeit": "Nichts in Arbeit", "Bei der KI": "Nichts zum Nachbessern",
                         "Geparkt": "Hierher ziehen = zur Seite legen"}.get(name, "Hierher ziehen"))
                sp.inhalt.addWidget(label(leer, "unterzeile_aus", wort=True))
            gruppen = ziel != GEPARKT and any(a.get("status") == "vorab" for a in treffer)
            treffer.sort(key=lambda a: a.get("status") != "vorab")             # VL1: Vorab-Gruppe oben
            zuletzt = None
            for a in treffer:
                g = a.get("status") == "vorab"
                if gruppen and g != zuletzt:
                    kopf = label(VORAB_GRUPPE[0] if g else "✓ Fertig geliefert", "klein", wort=True)
                    kopf.setObjectName("gruppe_vorab" if g else "gruppe_fertig")
                    kopf.setStyleSheet(f"font-weight: 800; color: {STATUS['vorab' if g else 'fertig']['farbe']};")
                    if g:
                        hovercard.karte(kopf, *VORAB_GRUPPE)
                    sp.inhalt.addWidget(kopf)
                    zuletzt = g
                c = self._job(a, cache)
                self._karten[a["id"]] = c
                sp.inhalt.addWidget(c)
        self._spalten_anpassen()
        self.leer.setVisible(not self._auftraege)
        self.detail.setVisible(bool(self._auftraege))
        self.detail_scroll.setVisible(bool(self._auftraege))
        if self._auftraege and self.gewaehlt not in [a["id"] for a in self._auftraege]:
            self.gewaehlt = self._auftraege[0]["id"]
        if nur_ich and self._karten and self.gewaehlt not in self._karten:     # LE1: Detail zu einer sichtbaren Karte
            self.gewaehlt = next(iter(self._karten))
        self._markiere_auswahl()
        self._zeige_detail()

    def _version_von(self, a: dict, cache: dict | None = None):
        """(neueste Versionsnummer, Vorschaubild) zum Modell des Auftrags, sonst (None, None)."""
        k = self.kontext
        if not (k.projekt and a.get("bereich") and a.get("modell")):
            return None, None
        schl = (a["bereich"], a["modell"])
        if cache is not None and schl in cache:
            return cache[schl]
        res = (None, None)
        ok, md = kern.rufe("projekte.modell_pfad", k.projekt, a["bereich"], a["modell"])
        if ok:
            vs = kern.wert("projekte.versionen_liste", md, standard=[])
            if vs:
                vd = md / "versionen" / f"v{vs[-1]}"
                vor = sorted((vd / "vorschau").glob("*.png")) if (vd / "vorschau").is_dir() else []
                res = (vs[-1], vor[0] if vor else None)
        if cache is not None:
            cache[schl] = res
        return res

    def _job(self, a: dict, cache: dict | None = None) -> _Karte:
        st = a.get("status", "")
        geparkt = bool(a.get("geparkt"))
        ziehbar = geparkt or ((bool(ERLAUBT.get(st)) or st in PARKBAR) and not (st == "in_arbeit" and self._laeuft(a)))
        f = _Karte(a["id"], ziehbar=ziehbar, status=f"{GEPARKT}:{st}" if geparkt else st)
        f.setProperty("rolle", "karte2")
        f.setCursor(Qt.OpenHandCursor if ziehbar else Qt.PointingHandCursor)   # nur Ziehbares zeigt die Hand zum Greifen
        n, vorschau = self._version_von(a, cache)
        h = QHBoxLayout(f)
        h.setContentsMargins(7, 7, 7, 7)
        h.setSpacing(7)
        if vorschau is not None:
            bild = label("", "kachelbild")
            pm = faul.vorschau(vorschau, 44)          # PF1: klein und gemerkt statt jedes Mal 640 px lesen
            bild.setFixedSize(48, 48)
            bild.setAlignment(Qt.AlignCenter)
            bild.setPixmap(pm)
            bild.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            h.addWidget(bild, 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(3)
        h.addLayout(v, 1)
        t = label(a.get("titel", a["id"]), "fett", wort=True)
        v.addWidget(t)
        meta = QHBoxLayout()
        meta.setSpacing(6)
        m = label(WEG_TEXT.get(a.get("weg", ""), a.get("weg", "")), "etikett", art=a.get("weg", ""))
        m.setObjectName("karte_weg")
        if a.get("weg") == "skript":
            m.setToolTip(SKRIPT_TIPP)
        meta.addWidget(m)
        if a.get("nacht"):
            meta.addWidget(label("🌙 Nacht", "klein"))
        meta.addStretch(1)
        v.addLayout(meta)
        if str(a.get("absender") or "").strip():       # AE1: Absender in eigener Zeile, bei Platzmangel mit „…“ gekürzt
            absender = _GekuerztLabel(absender_text(a.get("absender")), "klein")
            absender.setObjectName("karte_absender")
            v.addWidget(absender)
        if geparkt:                                      # PK1: seit wann, warum, welcher Status bleibt
            g = a["geparkt"]
            war = "vorab geliefert" if st == "vorab" else STATUS_NAME.get(st, st)
            pz = label(f"🅿️ seit {datum_text(g.get('zeit', ''))[:6]} · war: {war}", "klein", wort=True)
            pz.setObjectName("karte_geparkt")
            v.addWidget(pz)
            if g.get("grund"):
                gz = label(g["grund"], "klein", wort=True)
                gz.setObjectName("karte_geparkt_grund")
                v.addWidget(gz)
        if a.get("weg") == "skript" and st in ("eingang", "zurueck") and not geparkt:
            tun = label("Nicht kneten – Doppelklick, dann „Von KI bauen lassen“", "klein", wort=True)
            tun.setObjectName("karte_skript_hinweis")
            v.addWidget(tun)
        if n is not None:
            hinweis = label(f"🧊 v{n} ansehen", "klein")
            hinweis.setToolTip("Doppelklick auf die Karte öffnet das Ergebnis")
            v.addWidget(hinweis)
        if a.get("status") == "in_arbeit":
            for j in self.kontext.jobs.values():
                d = j.get("daten", {})
                if j.get("status") in AKTIV and d.get("auftrag") == a["id"]:
                    fl = label(f"{j.get('meldung', '')} · {int(float(j.get('anteil', 0)) * 100)} %", "klein", wort=True)
                    v.addWidget(fl)
                    bar = QProgressBar()
                    bar.setRange(0, 1000)
                    bar.setValue(int(float(j.get("anteil", 0)) * 1000))
                    v.addWidget(bar)
                    f._fortschritt = (fl, bar)
                    break
        vorab_tipp = ""
        if st == "vorab" and not geparkt:                               # VL1: „Spiel hat v5 (vorab) · in Arbeit: …“
            from app.ui.entscheidung import in_arbeit_text, vorab_zeile
            info = kern.wert("lieferung.vorab_stand", self.kontext.projekt, a.get("modell") or "", standard=None) \
                or ({"version": a["vorab_version"]} if a.get("vorab_version") else None)
            vorab_tipp = vorab_zeile(self.kontext.projekt, a.get("bereich") or "", a.get("modell") or "", info, a)
            if info:
                vz = label(f"Spiel hat v{info['version']} (vorab)", "klein", wort=True)
                vz.setObjectName("karte_vorab")
                v.addWidget(vz)
            if not self._ki_stand.zum_auftrag(self.kontext.projekt, a["id"]):     # sonst zeigt der KI-Balken die Arbeit
                wz = label("in Arbeit: " + in_arbeit_text(self.kontext.projekt, a.get("bereich") or "",
                                                          a.get("modell") or "", a), "klein", wort=True)
                wz.setObjectName("karte_vorab_arbeit")
                v.addWidget(wz)
        if st in ("eingang", "zurueck", "freigegeben", "in_arbeit", "vorab") and not geparkt:
            # PG1: Fortschritt der KI-Sitzung (MCP auftrag_bearbeitung) – Balken, Schritt „3/6“, wer, seit wann
            ki = ki_fortschritt.KiFortschritt()
            ki.setze(self._ki_stand.zum_auftrag(self.kontext.projekt, a["id"]))
            v.addWidget(ki)
            f._ki = ki
        for w in f.findChildren(QWidget):
            w.setAttribute(Qt.WA_TransparentForMouseEvents, True)      # Maus-Ereignisse gehören der Karte
        tipp = [SKRIPT_TIPP] if a.get("weg") == "skript" else []     # Kinder lassen die Maus durch: Tipp an der Karte
        if str(a.get("absender") or "").strip():
            tipp.append(f"Absender: {a['absender']}")
        if vorab_tipp:
            tipp.append(vorab_tipp)
        if geparkt:
            tipp.append("🅿️ Geparkt – niemand arbeitet daran. Zurückholen: aus der Spalte ziehen oder Rechtsklick → "
                        "„▶ Weiterarbeiten“.")
        if tipp:
            f.setToolTip("\n\n".join(tipp))
        f.geklickt.connect(lambda a=a: self._waehle(a))
        f.doppelt.connect(lambda a=a: self._oeffnen(a))
        f.menue.connect(lambda pos, a=a: self._menue(a, pos))
        return f

    def _markiere_auswahl(self):
        for aid, c in self._karten.items():
            c.setStyleSheet(f"QFrame[rolle=\"karte2\"] {{ border: 2px solid {FARBEN['accent']}; }}" if aid == self.gewaehlt else "")

    def _waehle(self, a):
        self.gewaehlt = a["id"]
        self._markiere_auswahl()
        self._zeige_detail()

    def _auftrag(self, aid=None):
        aid = aid or self.gewaehlt
        for a in self._auftraege:
            if a["id"] == aid:
                return a
        return None

    # ---------- Ergebnis ansehen ----------
    def _ansehen(self, a: dict):
        if a and a.get("bereich") and a.get("modell") and self._version_von(a)[0] is not None:
            self.ergebnis_ansehen.emit(a["bereich"], a["modell"])

    def _ansehen_gewaehlt(self):
        self._ansehen(self._auftrag())

    def _oeffnen(self, a: dict):
        """Doppelklick: Gibt es schon eine Version, das Ergebnis in 3D – sonst den Auftrag in der Werkstatt."""
        if a and self._version_von(a)[0] is not None:
            self._ansehen(a)
        else:
            self.in_werkstatt_oeffnen(a)

    def in_werkstatt_oeffnen(self, a: dict | None):
        if not a:
            return False
        if not (a.get("bereich") and a.get("modell")):
            self.kontext.meldung.emit(f"„{a.get('titel', a['id'])}“ hat noch keinen Bereich bzw. kein Modell – "
                                      "über „Bearbeiten“ oder deinen KI-Assistenten nachtragen.")
            return False
        self.gewaehlt = a["id"]
        self.in_werkstatt.emit(a["bereich"], a["modell"], a["id"])
        return True

    def _werkstatt_gewaehlt(self):
        self.in_werkstatt_oeffnen(self._auftrag())

    def _anhang_ansehen(self, pfad):
        self._anh_dialog = anhang_ui.zeige(self.window(), pfad)

    def _zeige_detail(self):
        a = self._auftrag()
        if a is None:
            return
        k = self.kontext
        self.d_titel.setText(a.get("titel", a["id"]))
        self.d_status.setText("· " + STATUS_NAME.get(a.get("status", ""), a.get("status", ""))
                              + (" · 🅿️ geparkt" if a.get("geparkt") else ""))
        budget = k.budgets().get(a.get("bereich", "")) if k.projekt else None
        self.d_steck.zeige(steckbrief_daten(a, budget), anhang_bild(k.projekt, a) if k.projekt else None)
        roh = kern.wert("auftraege.markdown", k.projekt, a["id"], standard="(auftrag.md nicht lesbar)")
        self.d_ansicht.setMarkdown(md_aufbereiten(roh))
        markdown_faerben(self.d_ansicht.document())
        self.d_ansehen.setVisible(self._version_von(a)[0] is not None)
        self.d_werkstatt.setEnabled(bool(a.get("bereich") and a.get("modell")))
        anh = kern.wert("auftraege.anhaenge", k.projekt, a["id"], standard=[]) if k.projekt else []
        self.d_anh.setze(anh)
        self.d_anh_titel.setVisible(bool(anh))
        self.d_anh.setVisible(bool(anh))
        self.d_freigeben.setEnabled(a.get("status") in ("eingang", "zurueck") and not a.get("geparkt"))
        self.d_verwerfen.setEnabled(a.get("status") not in ("verworfen", "bereitgestellt"))

    def _roh(self, an: bool):
        self.d_ansicht.setVisible(an)
        self.d_steck.setVisible(not an)

    # ---------- Status ändern ----------
    def _menue(self, a: dict, pos):
        self.menue_fuer(a).exec(pos)

    def menue_fuer(self, a: dict) -> QMenu:
        """Rechtsklick-Menü einer Auftragskarte (auch für „Status ändern ▾“)."""
        m = QMenu(self)
        st = a.get("status")
        if self._version_von(a)[0] is not None:
            m.addAction("🧊 Ergebnis ansehen", lambda: self._ansehen(a))
        if a.get("bereich") and a.get("modell"):
            m.addAction("🖐 In der Werkstatt öffnen", lambda: self.in_werkstatt_oeffnen(a))
        if not m.isEmpty():
            m.addSeparator()
        if a.get("geparkt"):                               # PK1: geparkt – nur zurückholen oder verwerfen
            m.addAction("▶ Weiterarbeiten", lambda: self.ausparken(a["id"]))
            m.addAction("🗑 Verwerfen", lambda: self.setze_status(a["id"], "verworfen"))
            return m
        if st in PARKBAR:
            m.addAction("🅿️ Parken (zur Seite legen)", lambda: self.parken(a["id"]))
        if st not in ("eingang", "zurueck", "in_arbeit"):
            m.addAction("↩ Zurück zur Bearbeitung", lambda: self.setze_status(a["id"], "zurueck"))
        if st not in ("freigegeben", "in_arbeit"):
            m.addAction("▶ Freigeben", lambda: self.setze_status(a["id"], "freigegeben"))
        if st != "verworfen":
            m.addAction("🗑 Verwerfen", lambda: self.setze_status(a["id"], "verworfen"))
        return m

    def _detail_menue(self):
        a = self._auftrag()
        if a:
            self._menue(a, self.d_menue.mapToGlobal(QPoint(0, self.d_menue.height())))

    def _abgelegt(self, aid: str, ziel: str):
        QTimer.singleShot(0, lambda: self.verschiebe(aid, ziel))      # erst nach dem Ziehen, sonst stirbt die Karte mitten im Drag

    def _laeuft(self, a: dict) -> bool:
        return any(j.get("status") in AKTIV and j.get("daten", {}).get("auftrag") == a["id"] for j in self.kontext.jobs.values())

    def _abgenommene_version(self, a: dict):
        k = self.kontext
        ok, md = kern.rufe("projekte.modell_pfad", k.projekt, a.get("bereich", ""), a.get("modell", ""))
        if not ok:
            return None
        for n in reversed(kern.wert("projekte.versionen_liste", md, standard=[])):
            if kern.wert("versionen.manifest_lesen", md / "versionen" / f"v{n}", standard={}).get("status") == "abgenommen":
                return n
        return None

    def verschiebe(self, aid: str, ziel: str) -> bool:
        """Verschiebt einen Auftrag in eine Spalte (Zielstatus). Gibt zurück, ob etwas geändert wurde."""
        k = self.kontext
        a = self._auftrag(aid)
        if a is None:
            return False
        alt = a.get("status")
        if ziel == GEPARKT:
            return self.parken(aid)
        if a.get("geparkt"):                               # PK1: aus „Geparkt“ herausgezogen = weiterarbeiten
            if not self.ausparken(aid, still=True):
                return False
            sp = next((x for x in self.spaltenwidgets if x.ziel == ziel), None)
            if sp is not None and alt in sp.stati:
                k.meldung.emit(f"▶ „{a.get('titel', aid)}“ ist wieder aufgenommen ({STATUS_NAME.get(alt, alt)}).")
                return True
            a = dict(a)
            a.pop("geparkt", None)
        if ziel == "in_arbeit":
            k.meldung.emit("„In Arbeit“ setzt nur das Programm selbst, sobald es knetet. Gib den Auftrag frei, dann geht es von allein los.")
            return False
        if alt == "in_arbeit" and self._laeuft(a):
            k.meldung.emit("Dieser Auftrag wird gerade geknetet – warte, bis er fertig ist.")
            return False
        if ziel == alt:
            return False
        n_abg = self._abgenommene_version(a) if (a.get("bereich") and a.get("modell")) else None
        if ziel == "bereitgestellt":
            if n_abg is None:
                k.meldung.emit("Bereitstellen geht erst nach dem Abnehmen. Öffne das Ergebnis (Doppelklick) und entscheide dort.")
                return False
            ok, w = kern.rufe("lieferung.bereitstellen", k.projekt, a["bereich"], a["modell"], n_abg)
            if not ok:
                k.meldung.emit(f"Bereitstellen ging nicht: {w}")
                return False
            if kern.wert("auftraege.lade", k.projekt, aid, standard={}).get("status") != "bereitgestellt":
                kern.rufe("auftraege.status_setzen", k.projekt, aid, "bereitgestellt", "in der Oberfläche verschoben")
        else:
            if alt == "bereitgestellt" and n_abg is not None:        # zurückschieben nimmt auch die Abnahme zurück
                kern.rufe("lieferung.zuruecknehmen", k.projekt, a["bereich"], a["modell"], n_abg)
            if ziel != "abnahme" or alt != "bereitgestellt":
                ok, w = kern.rufe("auftraege.status_setzen", k.projekt, aid, ziel, "in der Oberfläche verschoben")
                if not ok:
                    k.meldung.emit(str(w))
                    return False
            if ziel == "zurueck" and a.get("modell") and a.get("bereich"):
                kern.rufe("projekte.modell_speichern", k.projekt, a["bereich"], a["modell"], {"status": ziel})
        self.gewaehlt = aid
        k.meldung.emit(f"„{a.get('titel', aid)}“ → {STATUS_NAME.get(ziel, ziel)}")
        k.aktualisieren()
        return True

    def parken(self, aid: str, grund: str = "") -> bool:
        """PK1: Auftrag zur Seite legen – Spalte „Geparkt“; niemand arbeitet daran, nichts wartet auf Timo."""
        k = self.kontext
        a = self._auftrag(aid)
        if a is None or a.get("geparkt"):
            return False
        if a.get("status") == "in_arbeit" and self._laeuft(a):
            k.meldung.emit("Dieser Auftrag wird gerade geknetet – warte, bis er fertig ist.")
            return False
        ok, w = kern.rufe("auftraege.parken", k.projekt, aid, grund)
        if not ok:
            k.meldung.emit(str(w))
            return False
        self.gewaehlt = aid
        k.meldung.emit(f"🅿️ „{a.get('titel', aid)}“ ist geparkt – niemand arbeitet daran, bis du es zurückholst.")
        k.aktualisieren()
        return True

    def ausparken(self, aid: str, still: bool = False) -> bool:
        """PK1: Geparkten Auftrag zurückholen (Status bleibt, wie er war)."""
        k = self.kontext
        a = self._auftrag(aid)
        if a is None or not a.get("geparkt"):
            return False
        ok, w = kern.rufe("auftraege.ausparken", k.projekt, aid)
        if not ok:
            k.meldung.emit(str(w))
            return False
        self.gewaehlt = aid
        if not still:
            k.meldung.emit(f"▶ „{a.get('titel', aid)}“ ist wieder aufgenommen ({STATUS_NAME.get(a.get('status'), a.get('status'))}).")
        k.aktualisieren()
        return True

    def setze_status(self, aid: str, status: str):
        a = self._auftrag(aid)
        if a is None:
            return
        if status == "verworfen":
            m = QMessageBox(self)
            m.setWindowTitle("Verwerfen")
            m.setText(f"Auftrag „{a.get('titel', aid)}“ wirklich verwerfen?")
            ja = m.addButton("Ja, verwerfen", QMessageBox.AcceptRole)
            nein = m.addButton("Abbrechen", QMessageBox.RejectRole)
            m.setDefaultButton(nein)
            m.exec()
            if m.clickedButton() is not ja:
                return
            ok, w = kern.rufe("auftraege.status_setzen", self.kontext.projekt, aid, "verworfen", "in der Oberfläche verworfen")
            if not ok:
                self.kontext.meldung.emit(str(w))
            self.kontext.aktualisieren()
            return
        if status == "zurueck":
            self._zurueck(a)
        else:
            self.verschiebe(aid, status)

    def _zurueck(self, a: dict):
        """„Zurück zur Bearbeitung“: Status „zurück“ (steht in der Spalte Eingang)."""
        k = self.kontext
        if a.get("status") in ("eingang", "zurueck"):
            return False
        n_abg = self._abgenommene_version(a) if a.get("status") == "bereitgestellt" else None
        if n_abg is not None:
            kern.rufe("lieferung.zuruecknehmen", k.projekt, a["bereich"], a["modell"], n_abg)
        ok, w = kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "zurueck", "in der Oberfläche zurück zur Bearbeitung")
        if not ok:
            k.meldung.emit(str(w))
            return False
        if a.get("modell") and a.get("bereich"):
            kern.rufe("projekte.modell_speichern", k.projekt, a["bereich"], a["modell"], {"status": "zurueck"})
        k.meldung.emit(f"„{a.get('titel', a['id'])}“ ist zurück in der Bearbeitung.")
        k.aktualisieren()
        return True

    def _neu(self):
        d = NeuerAuftragDialog(self.fenster, self.kontext)
        if d.exec() == QDialog.Accepted and d.ergebnis:
            self.gewaehlt = d.ergebnis["id"]
            self.neu()

    def _bearbeiten(self):
        a = self._auftrag()
        if not a:
            return
        d = _BearbeitenDialog(self.fenster, a)
        if d.exec() == QDialog.Accepted:
            ok, w = kern.rufe("auftraege.aendern", self.kontext.projekt, a["id"], titel=d.titel.text().strip() or a["titel"],
                              beschreibung=d.text.toPlainText().strip(), nacht=d.nacht.isChecked())
            if not ok:
                self.kontext.meldung.emit(str(w))
            self.kontext.aktualisieren()

    def _freigeben(self):
        a = self._auftrag()
        if a:
            self.verschiebe(a["id"], "freigegeben")

    def _verwerfen(self):
        a = self._auftrag()
        if a:
            self.setze_status(a["id"], "verworfen")
