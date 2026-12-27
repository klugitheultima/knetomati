"""Werkstatt-Chat in der Oberfläche: Verlauf wie im Messenger, Eingabe mit Diktat und Bild, Filter.

* ``ChatPanel``: Filter oben, Verlauf, Eingabe unten – in der Chat-Seite und (kompakt) in der Chat-Leiste.
* ``ChatAnsicht``: die Seite „Chat“ in der Navigation.
* ``ChatLeiste``: ausklappbare Leiste rechts in Werkstatt, 3D-Ansicht und Entscheiden, gefiltert auf das aktuelle Modell.
  Sie liegt NEBEN der Seite (verdeckt nichts); zugeklappt ist sie nur ein schmaler Streifen.

Der schwebende Chat auf jeder Seite (CH1) steht in app/ui/chat_schwebend.py und nutzt ``ChatPanel`` im Modus „gespraech“.

Daten: core/dienste/chat.py (JSONL je Projekt, Sperre gegen gleichzeitiges Schreiben von App und MCP).
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from app import kern, merker
from app.theme import FARBEN, GROESSE
from app.ui.bausteine import knopf, label, mit_mikro, textfeld
from app.ui.diktat_knopf import wache
from app.ui.panel_stil import leeren

FARBE_VON = {"timo": FARBEN["accent"], "ki": FARBEN["cyan"], "spiel": FARBEN["magenta"], "system": FARBEN["line"],
             "planer": FARBEN["violett"]}
NAME_VON = {"timo": "Timo", "ki": "KI", "spiel": "Spiel", "system": "Knet-O-MatI", "planer": "Planer"}
SYMBOL_VON = {"planer": "🛠"}      # CH1: Planer-Blasen stehen links wie die KI, nur Farbe und Symbol unterscheiden sie
AN_KI = ("timo", "planer")        # wie core/dienste/chat.py: Nachrichten an die KI (mit Zustellstatus)
ZEIGEN_ANFANG = 60                # CH1: so viele Nachrichten baut der Verlauf zuerst (ältere: „Ältere laden“/Hochscrollen)
ZEIGEN_SCHRITT = 60               # so viele kommen je „Ältere laden“ dazu
LEISTE_BREITE = 300               # Standardbreite der Chat-Leiste (UI13: vorher 360; per Ziehgriff 240 … 520, gemerkt)
LEISTE_MIN, LEISTE_MAX = 240, 520
LEISTE_ZU = 30
KOMPAKT_ZEICHEN = 240             # Leiste: längere Texte (Statusmeldungen, Auftragsbeschreibungen) erst gekürzt, „mehr“ klappt auf
LEISTE_SEITEN = ("werkstatt", "ansicht", "abnahme")
# UI14: Lesbarkeit auf der Chat-Seite (die Gesamtgröße regelt app/zoom.py)
BILD_KANTE_SEITE, BILD_KANTE_KOMPAKT = 340, 140   # Vorschaubilder in den Blasen (Klick öffnet groß)
LESE_ZEICHEN = 88                                 # höchstens so viele Zeichen je Zeile in einer Blase


def chat_schrift_px(kompakt: bool, system: bool = False) -> int:
    """Schriftgröße des Nachrichtentexts: Seite groß, schmale Leiste etwas kleiner, Programm-Meldungen leiser."""
    if system:
        return GROESSE["basis" if not kompakt else "klein"]
    return GROESSE["chat" if not kompakt else "text"]


def lesebreite(kompakt: bool = False) -> int:
    """Höchstbreite einer Blase (px): ca. LESE_ZEICHEN Zeichen in der Chat-Schrift plus Innenrand."""
    from PySide6.QtGui import QFontMetrics
    f = QFont()
    f.setFamilies(["Ubuntu Sans", "Ubuntu", "Noto Sans", "DejaVu Sans"])
    f.setPixelSize(chat_schrift_px(kompakt))
    return QFontMetrics(f).averageCharWidth() * LESE_ZEICHEN + 24


def chat_legende() -> QWidget:
    """Kopfzeile über dem Verlauf: „🤖 KI“ links, „⚙ Programm“ in der Mitte, „🙂 Du“ rechts – wie die Blasen stehen."""
    w = QWidget()
    w.setObjectName("chat_legende")
    h = QHBoxLayout(w)
    h.setContentsMargins(6, 0, 20, 0)
    for i, (text, farbe, tip) in enumerate((
            ("🤖 KI", FARBEN["cyan"], "Links: Nachrichten der KI (magenta: Spiel-Session, violett 🛠: Planer)"),
            ("⚙ Programm", FARBEN["dim"], "Mitte: Meldungen von Knet-O-MatI selbst"),
            ("🙂 Du", FARBEN["accent"], "Rechts: deine Nachrichten"))):
        if i:
            h.addStretch(1)
        l = label(text, "klein")
        l.setObjectName(f"chat_legende_{i}")
        l.setToolTip(tip)
        l.setStyleSheet(f"color: {farbe}; font-weight: 700; font-size: {GROESSE['klein']}px;")
        h.addWidget(l)
    return w


def _rgba(farbe: str, a: int) -> str:
    c = QColor(farbe)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {a})"


def blasen_qss(kompakt: bool) -> str:
    """CH1: EIN Stylesheet am Verlauf statt 5–7 je Blase. Unterschieden wird über objectName und Properties
    (``von`` an Blase und Name, ``system`` am Text, ``zustell`` am Zustellstatus) – Qt muss so nicht für jede Blase
    eigene Regeln parsen und polieren."""
    f, g = FARBEN, GROESSE
    regeln = [f"QFrame#chat_nachricht {{ background: {_rgba(f['line'], 30)}; border: 1px solid {f['line']}; "
              f"border-radius: 12px; }}",
              f"QLabel#chat_name {{ color: {f['dim']}; font-size: {g['klein']}px; font-weight: 700; }}"]
    for von, farbe in FARBE_VON.items():
        if von == "system":
            continue
        regeln.append(f'QFrame#chat_nachricht[von="{von}"] {{ background: {_rgba(farbe, 30)}; border-color: {farbe}; }}')
        regeln.append(f'QLabel#chat_name[von="{von}"] {{ color: {farbe}; }}')
    regeln += [
        f'QFrame#chat_nachricht[von="system"] {{ background: {_rgba(f["panel2"], 150)}; border-color: {_rgba(f["line"], 200)}; }}',
        f'QLabel#chat_text {{ font-size: {chat_schrift_px(kompakt)}px; }}',
        f'QLabel#chat_text[system="true"] {{ font-size: {chat_schrift_px(kompakt, True)}px; }}',
        f"QPushButton#chat_schild {{ background: {_rgba(f['cyan'], 40)}; color: {f['cyan']}; "
        f"border: 1px solid {_rgba(f['cyan'], 140)}; border-radius: 9px; padding: 1px 8px; font-size: {g['mini']}px; "
        f"font-weight: 700; }}",
        f"QPushButton#chat_schild:hover {{ background: {_rgba(f['cyan'], 80)}; }}",
        f"QLabel#chat_arten {{ color: {f['accent2']}; font-size: {g['mini']}px; }}",
        f"QLabel#chat_frage {{ color: {f['warn']}; font-weight: 700; font-size: {g['mini']}px; }}",
        f"QLabel#chat_neu {{ color: {f['cyan']}; font-weight: 700; font-size: {g['mini']}px; }}",
        f"QLabel#chat_zustellung {{ color: {f['dim']}; font-size: {g['mini']}px; }}",
        f'QLabel#chat_zustellung[zustell="abgeholt"] {{ color: {f["cyan"]}; }}',
        f'QLabel#chat_zustellung[zustell="beantwortet"] {{ color: {f["ok"]}; }}',
        f"QLabel#chat_abholhinweis {{ color: {f['warn']}; font-size: {g['mini']}px; }}",
        f"QLabel#chat_bild {{ border: 1px solid {f['line']}; border-radius: 6px; }}",
        # RU1: „📋 Plan zur Runde“ (KI-Antwort auf „Runde abgeschlossen“) hervorgehoben, Rundenabschluss mit Rahmen
        f'QFrame#chat_nachricht[plan="true"] {{ background: {_rgba(f["ok"], 26)}; border: 2px solid {f["ok"]}; }}',
        f'QFrame#chat_nachricht[runde_ende="true"] {{ border: 1px solid {f["cyan"]}; }}',
        f"QLabel#chat_plan {{ color: {f['ok']}; font-weight: 800; font-size: {g['klein']}px; }}",
        f"QLabel#chat_plan_ok {{ color: {f['ok']}; font-size: {g['mini']}px; font-weight: 700; }}",
    ]
    return "\n".join(regeln)


ZWSP = "\u200b"                    # unsichtbare Umbruchstelle (nur Anzeige; Kopieren entfernt sie, siehe BlasenText)
_TRENNER = r"([_/.\\\-?&=#:;,+|@~])"
_WORTSTUECK = 12                   # PF2: so lange Buchstaben-/Ziffernfolgen ohne Trenner bekommen zusätzliche Umbruchstellen


def umbrechbar(text: str, ab: int = 18) -> str:
    """Lange Wörter ohne Leerzeichen (Knotennamen, Pfade, URLs) dürfen umbrechen – sonst ragen sie rechts aus der Blase.
    Nach Trennern (_ / . \\ - ? & = # : …) und in langen Buchstabenfolgen alle ``_WORTSTUECK`` Zeichen steht eine
    unsichtbare Umbruchstelle (U+200B). Nur für die Anzeige: ``BlasenText`` entfernt sie beim Kopieren und Markieren."""
    import re

    def teilen(t):                                   # Buchstabenfolge in Stücke zu _WORTSTUECK Zeichen
        w = t.group(0)
        return ZWSP.join(w[i:i + _WORTSTUECK] for i in range(0, len(w), _WORTSTUECK))

    def wort(m):
        w = re.sub(_TRENNER, "\\1" + ZWSP, m.group(0))
        return re.sub(r"[^\W_]{%d,}" % (_WORTSTUECK + 1), teilen, w)

    return re.sub(r"\S{%d,}" % ab, wort, text or "")


def ohne_umbruchhilfen(text: str) -> str:
    """Text ohne die unsichtbaren Umbruchstellen aus ``umbrechbar`` (zum Kopieren)."""
    return (text or "").replace(ZWSP, "")


def kurzfassung(text: str, grenze: int = KOMPAKT_ZEICHEN) -> str:
    """Erste Zeilen eines langen Textes (höchstens ``grenze`` Zeichen, an einer Wortgrenze) mit „…“."""
    text = text or ""
    if len(text) <= grenze:
        return text
    k = text[:grenze]
    k = k[:k.rfind(" ")] if " " in k[grenze // 2:] else k
    return k.rstrip() + " …"


def zeit_kurz(iso: str) -> str:
    return kern.wert("chat.zeit_kurz", iso, standard="") or ""


ABHOLEN_HINWEIS_S = 120                               # wie core/dienste/chat.py: nach 2 min ohne Abholung ein Hinweis


def alter_s(iso: str) -> float:
    """Sekunden seit dem ISO-Zeitpunkt (0, wenn unlesbar)."""
    from datetime import datetime
    try:
        t = datetime.fromisoformat(iso)
        jetzt = datetime.now(t.tzinfo) if t.tzinfo else datetime.now()
        return max(0.0, (jetzt - t).total_seconds())
    except (TypeError, ValueError):
        return 0.0


def zustell_status(projekt, msgs: list[dict]) -> dict:
    """{id: gesendet|abgeholt|beantwortet} für Nachrichten von Timo und vom Planer in ``msgs`` (UI13, CH1)."""
    if not any(m.get("von") in AN_KI for m in msgs):
        return {}
    ki = kern.wert("chat.ki_lesestand", projekt, standard={"ids": {}}) or {"ids": {}}
    beantwortet = kern.wert("chat.beantwortete_ids", projekt, standard=set()) or set()
    out = {}
    for m in msgs:
        z = kern.wert("chat.zustellung", m, ki, beantwortet, standard="") or ""
        if z:
            out[m["id"]] = z
    return out


# ---------------------------------------------------------------------------------------------- Eine Nachricht
class BlasenText(QLabel):
    """Nachrichtentext (markierbar). PF2: Die Umbruchhilfen (U+200B aus ``umbrechbar``) landen nie in der
    Zwischenablage – eigener Copy-Handler für Strg+C, das Kontextmenü und die Maus-Markierung (X11-Auswahl)."""

    def __init__(self, text: str, voll: str = ""):
        super().__init__(text)
        self._original = voll or ohne_umbruchhilfen(text)   # ganzer Nachrichtentext (für „Nachricht kopieren“)

    def setText(self, text: str, voll: str | None = None):
        super().setText(text)
        if voll is not None:
            self._original = voll

    def markiert(self) -> str:
        """Markierter Text ohne Umbruchhilfen."""
        return ohne_umbruchhilfen(self.selectedText())

    def kopieren(self, ganz: bool = False):
        from PySide6.QtGui import QGuiApplication
        t = self._original if ganz or not self.hasSelectedText() else self.markiert()
        QGuiApplication.clipboard().setText(t)

    def _auswahl_saeubern(self):
        from PySide6.QtGui import QClipboard, QGuiApplication
        cb = QGuiApplication.clipboard()
        if self.hasSelectedText() and cb.supportsSelection():
            cb.setText(self.markiert(), QClipboard.Selection)

    def keyPressEvent(self, e):
        from PySide6.QtGui import QKeySequence
        if e.matches(QKeySequence.Copy) and self.hasSelectedText():
            self.kopieren()
            e.accept()
            return
        super().keyPressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)                         # Qt legt die Markierung (mit U+200B) in die X11-Auswahl …
        self._auswahl_saeubern()                             # … wir ersetzen sie durch den sauberen Text

    def contextMenuEvent(self, e):
        from PySide6.QtWidgets import QMenu
        menue = QMenu(self)
        a = menue.addAction("Kopieren", self.kopieren)
        a.setEnabled(self.hasSelectedText())
        menue.addAction("Ganze Nachricht kopieren", lambda: self.kopieren(ganz=True))
        menue.addSeparator()
        menue.addAction("Alles markieren", lambda: (self.setSelection(0, len(self.text())), self._auswahl_saeubern()))
        menue.exec(e.globalPos())
        e.accept()


class _KurzLabel(QLabel):
    """Einzeiliges Label, dessen Text bei Platzmangel beim Zeichnen mit „…“ gekürzt wird (Tooltip: ganzer Text). Die
    Mindestbreite ist klein – so sprengt ein langer Absendername oder eine lange Änderungsart die schmale Leiste nicht."""

    MIN_BREITE = 48

    def __init__(self, text: str, rolle: str | None = None, **props):
        super().__init__(text)
        if rolle:
            self.setProperty("rolle", rolle)
        for k, v in props.items():
            self.setProperty(k, v)
        self.setTextFormat(Qt.PlainText)
        if text:
            self.setToolTip(text)

    def minimumSizeHint(self):
        s = super().minimumSizeHint()
        return QSize(min(self.sizeHint().width(), self.MIN_BREITE), s.height())

    def paintEvent(self, e):
        if self.width() >= self.sizeHint().width():
            return super().paintEvent(e)
        p = QPainter(self)
        r = self.contentsRect()
        t = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, r.width())
        self.style().drawItemText(p, r, int(self.alignment()), self.palette(), self.isEnabled(), t, self.foregroundRole())


class _KurzKnopf(QPushButton):
    """Knopf (Modell-Schild), dessen Text bei Platzmangel beim Zeichnen mit „…“ gekürzt wird; der Text selbst bleibt."""

    MIN_BREITE = 48

    def minimumSizeHint(self):
        return QSize(min(self.sizeHint().width(), self.MIN_BREITE), super().minimumSizeHint().height())

    def paintEvent(self, _e):
        from PySide6.QtWidgets import QStyle, QStyleOptionButton, QStylePainter
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        voll = self.sizeHint().width()
        if self.width() < voll:
            rand = voll - opt.fontMetrics.horizontalAdvance(opt.text)
            opt.text = opt.fontMetrics.elidedText(opt.text, Qt.ElideRight, max(0, self.width() - rand))
        QStylePainter(self).drawControl(QStyle.CE_PushButton, opt)


class _Bild(QLabel):
    """Vorschaubild in der Nachricht; Klick öffnet das Bild groß im Bildbetrachter."""

    def __init__(self, pfad: Path, kante: int):
        super().__init__()
        self.pfad = pfad
        dpr = max(1.0, self.devicePixelRatioF())             # UI14: bei Zoom (QT_SCALE_FACTOR) scharf statt hochgerechnet
        from app.ui import faul                              # PF1: klein und gemerkt statt bei jedem Neuaufbau voll lesen
        pm = QPixmap(faul.vorschau(pfad, round(kante * dpr)))
        if not pm.isNull():
            if max(pm.width(), pm.height()) < round(kante * dpr):
                pm = pm.scaled(round(kante * dpr), round(kante * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self.setPixmap(pm)
        else:
            self.setText(f"🖼 {pfad.name}")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Klick: Bild groß öffnen")
        self.setObjectName("chat_bild")                      # Stil: blasen_qss am Verlauf

    def mousePressEvent(self, e):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.pfad)))
        e.accept()


def _vorbild_kachel(pfad: Path, kante: int) -> QWidget:
    """BW1: Vorbild-Bild in der Nachricht mit Etikett „Vorbild“ (Klick öffnet groß)."""
    w = QWidget()
    w.setObjectName("chat_vorbild")
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(2)
    b = _Bild(pfad, kante)
    b.setToolTip("Vorbild von Timo – Klick: Bild groß öffnen")
    v.addWidget(b)
    et = label("Vorbild", "klein")
    et.setObjectName("chat_vorbild_etikett")
    et.setStyleSheet(f"color: {FARBEN['cyan']};")
    v.addWidget(et, 0, Qt.AlignLeft)
    return w


class NachrichtBlase(QFrame):
    """Eine Nachricht: Timo rechts (orange), KI/Spiel/Planer links (cyan/magenta/violett), System schmal in der Mitte.

    CH1: keine eigenen Stylesheets – Farben und Größen kommen aus ``blasen_qss`` am Verlauf (objectName + Properties)."""

    schild_geklickt = Signal(dict)       # bezug
    antworten = Signal(dict)             # Nachricht
    umsetzen = Signal(dict)              # CH1: „🛠 so umsetzen“ unter einer Antwort im Frage-Gespräch

    def __init__(self, m: dict, projekt: str | None, neu: bool, kompakt: bool, offen_frage: bool = False,
                 zustell: str = ""):
        super().__init__()
        self.m = m
        self.zustell = zustell
        von = m.get("von", "system")
        self.setObjectName("chat_nachricht")
        self.setProperty("von", von)
        self.setProperty("plan", bool(m.get("plan_runde")))
        self.setProperty("runde_ende", bool(m.get("runde_ende")))
        self.projekt = projekt
        system = von == "system"
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 7, 10, 8)
        v.setSpacing(4)
        # Kopf: Schild „modell vN“, Kategorie, Rückfrage
        if kompakt:                                      # PF2: schmale Leiste – Schild, Änderungsart, Rückfrage umbrechen
            from app.ui.deko import FlowLayout
            kopf = FlowLayout(abstand=6)
        else:
            kopf = QHBoxLayout()
            kopf.setSpacing(6)
        schild = kern.wert("chat.schild", m, standard="")
        if schild:
            b = _KurzKnopf(f"🧊 {schild}")
            b.setObjectName("chat_schild")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"🧊 {schild}: Modell in der 3D-Ansicht öffnen")
            b.clicked.connect(lambda: self.schild_geklickt.emit(dict(m.get("bezug") or {})))
            kopf.addWidget(b)
            if m.get("status") == "abnahme" and (m.get("bezug") or {}).get("version") is not None:
                ae = _KurzKnopf("📝 Was ist neu")             # AE1: Statuszeile „liegt zur Abnahme“ → Änderungsbericht
                ae.setObjectName("chat_schild")
                ae.setProperty("ae", True)
                ae.setCursor(Qt.PointingHandCursor)
                ae.setToolTip(f"📝 Was ist neu in {schild}: Änderungsbericht in der 3D-Ansicht öffnen")
                ae.clicked.connect(lambda: self.schild_geklickt.emit(dict(m.get("bezug") or {}, zeige="aenderungen")))
                kopf.addWidget(ae)
        if m.get("arten"):
            from app.ui.aenderung_chips import kurztext
            k = _KurzLabel(kurztext(m["arten"]), "klein")
            k.setObjectName("chat_arten")
            kopf.addWidget(k)
        if m.get("plan_runde"):
            pl = label(f"📋 Plan zur Runde {m['plan_runde']}", "klein")
            pl.setObjectName("chat_plan")
            pl.setToolTip("Die KI hat alle Rückgaben dieser Bewertungsrunde zusammen gelesen und schreibt hier, was sie je "
                          "Modell ändern will – samt Querbezügen zwischen den Modellen.")
            kopf.addWidget(pl)
        if m.get("frage"):
            q = label("❓ Rückfrage" + (" – offen" if offen_frage else ""), "klein")
            q.setObjectName("chat_frage")
            kopf.addWidget(q)
        if von == "timo" and m.get("an") == "planer":    # CH1: Gespräch mit dem Planer
            an = label("an 🛠 Planer", "klein")
            an.setObjectName("chat_an")
            an.setToolTip("Diese Nachricht ging an den Planer (Programmfragen), nicht an die Modellbau-KI.")
            kopf.addWidget(an)
        if von == "timo" and m.get("gespraech_art"):
            ga = label("❓ Frage" if m["gespraech_art"] == "frage" else "🛠 umsetzen", "klein")
            ga.setObjectName("chat_gespraech_art")
            ga.setToolTip("❓ Frage/Diskussion: nur antworten, nichts bauen." if m["gespraech_art"] == "frage"
                          else "🛠 So umsetzen: jetzt darf gebaut bzw. geändert werden.")
            kopf.addWidget(ga)
        kopf.addStretch(1)
        if kopf.count() > (0 if kompakt else 1):
            v.addLayout(kopf)
        # Absender und Zeit
        wer = m.get("name") or NAME_VON.get(von, von)
        if SYMBOL_VON.get(von) and not wer.startswith(SYMBOL_VON[von]):
            wer = f"{SYMBOL_VON[von]} {wer}"
        zeile = QHBoxLayout()
        zeile.setSpacing(6)
        n = _KurzLabel(wer if not system else "", "fett", von=von)   # PF2: lange Absender mit „…“ gekürzt
        n.setObjectName("chat_name")
        if not system:
            zeile.addWidget(n)
        z = label(zeit_kurz(m.get("zeit", "")), "klein")
        z.setToolTip(m.get("zeit", ""))
        zeile.addWidget(z)
        self.neu_marke = None
        if neu:
            p = label("● neu", "klein")
            p.setObjectName("chat_neu")
            zeile.addWidget(p)
            self.neu_marke = p
        zeile.addStretch(1)
        v.addLayout(zeile)
        voll = m.get("text", "")
        lang = kompakt and len(voll) > KOMPAKT_ZEICHEN
        self._voll = umbrechbar(voll)                   # PF2: auch auf der Chat-Seite (Wörter länger als eine Zeile)
        self._kurz = umbrechbar(kurzfassung(voll)) if lang else self._voll
        t = BlasenText(self._kurz, voll)
        t.setProperty("rolle", "text" if not system else "dim")
        t.setProperty("system", system)
        t.setWordWrap(True)
        t.setTextFormat(Qt.PlainText)
        t.setTextInteractionFlags(Qt.TextSelectableByMouse)
        t.setObjectName("chat_text")                     # UI14: größer, viel gelesener Text (Größe: blasen_qss)
        self.text = t
        v.addWidget(t)
        self.b_mehr = None
        if lang:                                         # schmale Leiste: lange Meldungen erst gekürzt
            self.b_mehr = knopf("mehr ▾", "werkzeug", self._mehr, ("Ganzen Text zeigen", "Klappt die ganze Nachricht auf bzw. wieder zu."))
            self.b_mehr.setObjectName("chat_mehr")
            mz = QHBoxLayout()
            mz.addStretch(1)
            mz.addWidget(self.b_mehr)
            v.addLayout(mz)
        if m.get("pose"):
            pz = label(f"◐ in: {m['pose'].get('name', '?')}", "klein")     # CL1: „in: Gehen @ 0,8 s“
            v.addWidget(pz)
        if m.get("anhaenge"):                            # CH1: Kontext-Chips (hineingezogen / „Aktuelles anhängen“)
            from app.ui.chat_kontext import chip_text
            from app.ui.deko import FlowLayout
            az = FlowLayout(abstand=4)
            for c in m["anhaenge"]:
                b = _KurzKnopf(chip_text(c))
                b.setObjectName("chat_schild")
                b.setProperty("anhang", True)
                if c.get("modell"):
                    b.setCursor(Qt.PointingHandCursor)
                    b.setToolTip(f"{chip_text(c)}: in der 3D-Ansicht öffnen")
                    bz_ = {k: c[k] for k in ("projekt", "bereich", "modell", "version", "markierung") if c.get(k) not in (None, "")}
                    b.clicked.connect(lambda _=False, bz_=bz_: self.schild_geklickt.emit(dict(bz_)))
                elif c.get("pfad"):
                    b.setCursor(Qt.PointingHandCursor)
                    b.setToolTip(f"{c['pfad']}\nKlick: öffnen")
                    b.clicked.connect(lambda _=False, pf=c["pfad"]: QDesktopServices.openUrl(QUrl.fromLocalFile(pf)))
                else:
                    b.setToolTip(chip_text(c))
                az.addWidget(b)
            v.addLayout(az)
        bilder = m.get("bilder") or []
        if bilder:
            if kompakt:                                  # PF2: Bilder brechen in der schmalen Leiste in die nächste Zeile um
                from app.ui.deko import FlowLayout
                bz = FlowLayout(abstand=6)
            else:
                bz = QHBoxLayout()
                bz.setSpacing(6)
            kante = BILD_KANTE_KOMPAKT if kompakt else BILD_KANTE_SEITE
            vorbilder = m.get("vorbilder") or []
            for rel in bilder[:6 if vorbilder else 4]:
                p = kern.wert("chat.bild_pfad", projekt, rel, standard=None)
                if p is None:
                    continue
                if rel in vorbilder:                     # BW1: Vorbild von Timo – kleiner, mit Etikett „Vorbild“
                    bz.addWidget(_vorbild_kachel(Path(p), max(72, kante // 2)))
                else:
                    bz.addWidget(_Bild(Path(p), kante if not system else 110))
            bz.addStretch(1)
            v.addLayout(bz)
        self.b_plan_ok = None
        self.b_umsetzen = None
        if von in ("ki", "spiel") or (von == "planer" and m.get("an") == "planer"):
            fuss = QHBoxLayout()
            fuss.addStretch(1)
            if m.get("plan_runde") and projekt:
                self._plan_knopf(fuss)
            if m.get("_umsetzbar"):                      # CH1: aus der Frage wird ein Wunsch/Auftrag
                self.b_umsetzen = knopf("🛠 so umsetzen", "primaer", lambda: self.umsetzen.emit(dict(m)),
                                        ("So umsetzen", "Macht aus dem Besprochenen einen Wunsch: Die KI (bzw. der Planer) "
                                                        "darf jetzt bauen bzw. ändern – so wie in dieser Antwort beschrieben."))
                self.b_umsetzen.setObjectName("chat_umsetzen")
                fuss.addWidget(self.b_umsetzen)
            b = knopf("↩ Antworten", "werkzeug", lambda: self.antworten.emit(dict(m)),
                      ("Antworten", "Deine nächste Nachricht beantwortet diese – die KI sieht, worauf du dich beziehst."))
            b.setObjectName("chat_antworten")
            fuss.addWidget(b)
            v.addLayout(fuss)
        self.zustell_text = self.abhol_hinweis = None
        if von in AN_KI and zustell:
            self._zustellung(v, zustell)

    def _zustellung(self, v, zustell: str):
        """UI13: Zustellstatus klein unter Timos Nachricht – gesendet → von KI abgeholt → beantwortet. Nach ca. 2 Minuten
        ohne Abholung ein dezenter Hinweis, dass wohl keine Modellbau-Session zuhört."""
        planer = self.m.get("an") == "planer"
        text, tip = ({
            "gesendet": ("✓ gesendet", "Liegt im Chat. Der Planer wurde (noch) nicht benachrichtigt."),
            "abgeholt": ("✓✓ an Planer gemeldet", "Der eingestellte Benachrichtigungsbefehl ist gelaufen."),
            "beantwortet": ("↩ beantwortet", "Der Planer hat auf diese Nachricht geantwortet."),
        } if planer else {
            "gesendet": ("✓ gesendet", "Liegt im Chat. Noch hat keine KI sie abgeholt."),
            "abgeholt": ("✓✓ von KI abgeholt", "Die KI hat die Nachricht bekommen (chat_offen/chat_lesen/chat_warten)."),
            "beantwortet": ("↩ beantwortet", "Die KI hat auf diese Nachricht geantwortet."),
        }).get(zustell, (zustell, ""))
        z = QHBoxLayout()
        z.setSpacing(6)
        if self.m.get("von") == "timo":                  # Timo rechts: Status rechtsbündig; Planer links: linksbündig
            z.addStretch(1)
        lz = label(text, "klein", zustell=zustell)
        lz.setObjectName("chat_zustellung")
        lz.setToolTip(tip)
        z.addWidget(lz)
        if self.m.get("von") != "timo":
            z.addStretch(1)
        v.addLayout(z)
        self.zustell_text = lz
        if zustell == "gesendet" and not planer and alter_s(self.m.get("zeit", "")) >= ABHOLEN_HINWEIS_S:
            h = label("⏳ Noch nicht abgeholt – läuft die Modellbau-Session?", "klein", wort=True)
            h.setObjectName("chat_abholhinweis")
            h.setToolTip("Seit über zwei Minuten hat keine KI diese Nachricht abgeholt. Läuft die Modellbau-Session in Claude "
                         "Code bzw. Codex? Startauftrag: ⚙ Einstellungen → KI-Verbindung.")
            h.setAlignment(Qt.AlignRight if self.m.get("von") == "timo" else Qt.AlignLeft)
            v.addWidget(h)
            self.abhol_hinweis = h


    def _plan_knopf(self, fuss):
        """RU1: „✓ passt, los“ unter dem Plan zur Runde (RS1: ohne Bestätigung startet die KI 10 min nach dem Plan)."""
        if kern.wert("runden.plan_bestaetigt", self.projekt, self.m["plan_runde"], standard=False):
            ok = label("✓ von dir bestätigt", "klein")
            ok.setObjectName("chat_plan_ok")
            fuss.addWidget(ok)
            return
        b = knopf("✓ passt, los", "primaer", self._plan_bestaetigen,
                  ("Plan bestätigen", "Sagt der KI: Der Plan passt, leg los. Ohne Rückmeldung startet sie 10 Minuten nach dem Plan von selbst."))
        b.setObjectName("chat_plan_los")
        fuss.addWidget(b)
        self.b_plan_ok = b

    def _plan_bestaetigen(self):
        ok, w = kern.rufe("runden.plan_bestaetigen", self.projekt, dict(self.m))
        if ok and self.b_plan_ok is not None:
            self.b_plan_ok.setText("✓ bestätigt")
            self.b_plan_ok.setEnabled(False)
        if ok:
            from app.ui.runden_leiste import alle_neu    # RS1: Plan-Hinweis oben verschwindet sofort
            alle_neu()

    def _mehr(self):
        auf = self.text.text() == self._kurz
        self.text.setText(self._voll if auf else self._kurz)
        self.b_mehr.setText("weniger ▴" if auf else "mehr ▾")


# ---------------------------------------------------------------------------------------------- Verlauf
class ChatVerlauf(QScrollArea):
    """Verlauf wie im Messenger. CH1: zuerst nur die letzten ``ZEIGEN_ANFANG`` Nachrichten; ältere kommen per Knopf
    „Ältere laden“ oben oder beim Hochscrollen bis an den Anfang dazu (je ``ZEIGEN_SCHRITT``). Alle Farben und Größen
    stehen in EINEM Stylesheet am Inhalt (``blasen_qss``)."""

    KOPF = 2                      # Zeile 0: „Ältere laden“, Zeile 1: Stretch; die Blasen folgen ab Zeile 2

    def __init__(self, kompakt=False):
        super().__init__()
        self.kompakt = kompakt
        self.anzahl = ZEIGEN_ANFANG
        self.aeltere_n = 0                                   # so viele ältere Nachrichten sind (noch) nicht gebaut
        self._args = None
        self._halten = None                                  # Abstand vom Ende, der nach „Ältere laden“ bleiben soll
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        innen = QWidget()
        innen.setObjectName("chat_verlauf_innen")
        innen.setStyleSheet(blasen_qss(kompakt))
        self.lay = QVBoxLayout(innen)
        self.lay.setContentsMargins(4, 4, 8, 4)
        self.lay.setSpacing(8)
        self.b_aelter = knopf("⤒ Ältere laden", "werkzeug", self.aeltere_laden,
                              ("Ältere Nachrichten", "Holt die nächsten älteren Nachrichten dazu. Geht auch durch "
                                                     "Hochscrollen bis ganz nach oben."))
        self.b_aelter.setObjectName("chat_aeltere")
        self.b_aelter.hide()
        self.lay.addWidget(self.b_aelter, 0, Qt.AlignHCenter)
        self.lay.addStretch(1)
        self.setWidget(innen)
        self.blasen: list[NachrichtBlase] = []
        # Am Ende kleben wie im Messenger: wächst der Inhalt (neue Nachricht, Bilder geladen), bleibt der Blick unten –
        # außer man hat selbst hochgescrollt.
        self._unten = True
        sb = self.verticalScrollBar()
        sb.rangeChanged.connect(self._bereich_geaendert)
        sb.valueChanged.connect(lambda v: setattr(self, "_unten", v >= sb.maximum() - 30))
        # Nur echte Bedienung (Rad, Ziehen, Tasten) lädt beim Anschlag oben nach – nicht ein Sprung durch Neuaufbau
        sb.actionTriggered.connect(lambda _a: (setattr(self, "_halten", None), QTimer.singleShot(0, self._oben_nachladen)))

    def _bereich_geaendert(self, _a, b):
        sb = self.verticalScrollBar()
        if self._halten is not None:
            sb.setValue(max(0, b - self._halten))
        elif self._unten:
            sb.setValue(b)

    def _oben_nachladen(self):
        sb = self.verticalScrollBar()
        if self.aeltere_n and sb.maximum() > 0 and sb.value() <= 0:
            self.aeltere_laden()

    def aeltere_laden(self):
        """Die nächsten ``ZEIGEN_SCHRITT`` älteren Nachrichten oben dazubauen; der Blick bleibt, wo er war."""
        if not self._args or not self.aeltere_n:
            return
        sb = self.verticalScrollBar()
        self.anzahl += ZEIGEN_SCHRITT
        self.zeige(*self._args, halten=sb.maximum() - sb.value())

    def zeige(self, msgs: list[dict], projekt, stand: dict, offen_ids: set, leer_text: str, verbinden,
              zustell: dict | None = None, halten: int | None = None):
        """Verlauf zeigen. PF1: Blasen, die schon stehen und sich nicht geändert haben (gleiche Nachricht, gleicher
        Stand „neu“/offen/Zustellung), bleiben stehen; nur Weggefallenes wird entfernt und ab der ersten Änderung
        neu gebaut. Eine neue Nachricht kostet so eine Blase. CH1: Kommen oben ältere dazu („Ältere laden“), werden
        nur diese vorn eingefügt. ``halten``: Abstand vom Ende, der bleiben soll (sonst springt der Blick ans Ende)."""
        zustell = zustell or {}
        if getattr(self, "_grund", None) and self._grund[0] != projekt:
            self.anzahl = ZEIGEN_ANFANG                      # anderer Chat: wieder nur die letzten
        self._args = (msgs, projekt, stand, offen_ids, leer_text, verbinden, zustell)
        zeigen = msgs[-self.anzahl:]
        self.aeltere_n = len(msgs) - len(zeigen)
        lese = lesebreite(self.kompakt)
        schl = []
        for m in zeigen:
            i = m.get("id")
            z = zustell.get(i, "")
            schl.append((i, not kern.wert("chat.ist_gelesen", m, stand, standard=True), i in offen_ids, z,
                         z == "gesendet" and alter_s(m.get("zeit", "")) >= ABHOLEN_HINWEIS_S, bool(m.get("_umsetzbar"))))
        alt = getattr(self, "_zeilen", None) or []
        grund = (projekt, lese)
        s = p = L = -1
        if zeigen and alt and getattr(self, "_grund", None) == grund:
            # Vergleich ohne „neu“: wird eine Nachricht gelesen, verschwindet nur ihre Marke (kein Neuaufbau)
            alt_ohne = [(k[0],) + k[2:] for k, _b in alt]
            neu_ohne = [(k[0],) + k[2:] for k in schl]
            if neu_ohne[0] in alt_ohne:                      # Anfang steht schon (oben evtl. etwas weggefallen)
                s, p = alt_ohne.index(neu_ohne[0]), 0
            elif alt_ohne[0] in neu_ohne:                    # oben sind ältere dazugekommen
                s, p = 0, neu_ohne.index(alt_ohne[0])
            if s >= 0:
                L = 0
                while s + L < len(alt) and p + L < len(schl) and alt_ohne[s + L] == neu_ohne[p + L] \
                        and (alt[s + L][0][1] or not schl[p + L][1]):    # „neu“ darf nur wegfallen
                    L += 1
        K = self.KOPF
        if s < 0:                                            # ganz neu aufbauen
            for j in range(self.lay.count() - 1, K - 1, -1):
                self._zeile_weg(j)
            if not zeigen:
                l = label(leer_text, "dim", wort=True)
                l.setAlignment(Qt.AlignCenter)
                l.setObjectName("chat_leer")
                self.lay.addWidget(l)
            self._zeilen = []
            p = L = 0
        else:
            for j in range(len(alt) - 1, s + L - 1, -1):     # hinter dem gleichen Stück: weg
                self._zeile_weg(K + j)
            for j in range(s - 1, -1, -1):                   # davor: weg
                self._zeile_weg(K + j)
            vorn = []
            for i, (m, k) in enumerate(zip(zeigen[:p], schl[:p])):   # ältere vorn einfügen
                vorn.append((k, self._zeile_bauen(m, projekt, k[1], k[2], k[3], verbinden, lese, pos=K + i)))
            gleich = []
            for (k_alt, b), k in zip(alt[s:s + L], schl[p:p + L]):
                if k_alt[1] and not k[1] and b.neu_marke is not None:
                    b.neu_marke.hide()                       # gelesen: Marke weg, Blase bleibt
                gleich.append((k, b))
            self._zeilen = vorn + gleich
        self._grund = grund
        for m, k in zip(zeigen[p + L:], schl[p + L:]):
            self._zeilen.append((k, self._zeile_bauen(m, projekt, k[1], k[2], k[3], verbinden, lese)))
        self.blasen = [b for _k, b in self._zeilen]
        self.b_aelter.setText(f"⤒ Ältere laden ({self.aeltere_n})")
        self.b_aelter.setVisible(bool(self.aeltere_n))
        sb = self.verticalScrollBar()
        if halten is None:
            self._halten = None
            self._unten = True                               # neu aufgebaut: ans Ende
        else:
            self._halten = max(0, int(halten))
            self._unten = False
        self.widget().layout().activate()                    # Größen sofort ausrechnen (sonst kurz gestauchte Blasen)
        self.widget().updateGeometry()
        if halten is None:
            QTimer.singleShot(0, lambda: sb.setValue(sb.maximum()) if self._halten is None and self._unten else None)
        else:
            QTimer.singleShot(0, lambda: sb.setValue(max(0, sb.maximum() - self._halten)) if self._halten is not None else None)

    def zu_nachricht(self, mid: str) -> bool:
        """RS1: zur Nachricht ``mid`` scrollen (ältere werden bei Bedarf dazugebaut). Rückgabe: gefunden?"""
        if not self._args:
            return False
        msgs = self._args[0]
        ids = [m.get("id") for m in msgs]
        if mid not in ids:
            return False
        noetig = len(msgs) - ids.index(mid)
        if noetig > len([b for b in self.blasen]):
            self.anzahl = max(self.anzahl, noetig + 2)
            self.zeige(*self._args)
        b = next((x for x in self.blasen if x.m.get("id") == mid), None)
        if b is None:
            return False

        def hin():
            self._unten = False
            self._halten = None
            self.ensureWidgetVisible(b, 0, 60)
        QTimer.singleShot(0, hin)
        QTimer.singleShot(150, hin)                       # nach dem Nachladen von Bildern noch einmal
        return True

    def _zeile_weg(self, pos: int):
        it = self.lay.takeAt(pos)
        if it is None:
            return
        if it.layout() is not None:
            leeren(it.layout())
        elif it.widget() is not None:
            it.widget().hide()
            it.widget().deleteLater()

    def _zeile_bauen(self, m: dict, projekt, neu: bool, offen: bool, zustell: str, verbinden, lese: int,
                     pos: int | None = None):
        b = NachrichtBlase(m, projekt, neu, self.kompakt, offen, zustell)
        verbinden(b)
        reihe = QHBoxLayout()
        reihe.setContentsMargins(0, 0, 0, 0)
        von = m.get("von")
        # Breiten über Dehnfaktoren (Text mit Umbruch würde sonst auf seine Mindestbreite schrumpfen)
        if self.kompakt:
            reihe.addWidget(b, 1)
        elif von == "system":                           # UI14: drei Spalten bleiben, Blasen breiter, Lesebreite begrenzt
            b.setMaximumWidth(round(lese * 0.85))
            reihe.addStretch(1)
            reihe.addWidget(b, 6)
            reihe.addStretch(1)
        elif von == "timo":
            b.setMaximumWidth(lese)
            reihe.addStretch(1)
            reihe.addWidget(b, 4)
        else:                                           # KI, Spiel, Planer: links
            b.setMaximumWidth(lese)
            reihe.addWidget(b, 4)
            reihe.addStretch(1)
        if pos is None:
            self.lay.addLayout(reihe)
        else:
            self.lay.insertLayout(pos, reihe)
        return b


# ---------------------------------------------------------------------------------------------- Eingabe
class ChatEingabe(QWidget):
    """Textfeld mit 🎤 (DiktatKnopf: Senden während des Diktats wartet auf die Übertragung), 📎 Bild, Senden (Enter; Umschalt+Enter = neue Zeile)."""

    senden = Signal(str, list)           # Text, Bildpfade

    def __init__(self, kompakt=False):
        super().__init__()
        self.setAcceptDrops(True)
        self._bilder: list[str] = []
        self.hat_anhaenge = None                      # CH1: () -> bool – Kontext-Chips zählen wie ein Anhang
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.antwort_zeile = QWidget()
        az = QHBoxLayout(self.antwort_zeile)
        az.setContentsMargins(6, 0, 0, 0)
        self.antwort_text = label("", "klein", wort=True)
        az.addWidget(self.antwort_text, 1)
        self.b_antwort_weg = knopf("×", "werkzeug", tip="Doch nicht als Antwort")
        self.b_antwort_weg.setFixedWidth(28)
        az.addWidget(self.b_antwort_weg)
        self.antwort_zeile.hide()
        v.addWidget(self.antwort_zeile)
        self.anhang_zeile = QWidget()
        self.anhang_lay = QHBoxLayout(self.anhang_zeile)
        self.anhang_lay.setContentsMargins(6, 0, 0, 0)
        self.anhang_zeile.hide()
        v.addWidget(self.anhang_zeile)
        self.feld = textfeld(hoehe=64 if kompakt else 76, platzhalter="Nachricht an die KI … (Enter sendet, 🎤 diktieren)")
        self.feld.setObjectName("chat_feld")
        h = QHBoxLayout()
        h.setSpacing(6)
        h.addWidget(mit_mikro(self.feld), 1)
        knoepfe = QVBoxLayout()
        knoepfe.setSpacing(4)
        self.b_bild = knopf("📎", "werkzeug", self._bild_waehlen, ("Bild anhängen", "Ein oder mehrere Bilder mitschicken "
                                                                  "(oder hierher ziehen)."))
        self.b_bild.setFixedWidth(36)
        self.b_senden = knopf("Senden", "primaer", tip=("Senden", "Schickt die Nachricht in den Werkstatt-Chat. Läuft gerade "
                                                           "ein Diktat, wird erst fertig übertragen. Umschalt+Enter macht eine neue Zeile.", "Enter"))
        self.b_senden.setObjectName("chat_senden")
        self.b_senden.clicked.connect(wache(self.feld, self._los, lambda: self.b_senden, leer_ok=True))
        knoepfe.addWidget(self.b_senden)
        knoepfe.addWidget(self.b_bild, 0, Qt.AlignRight)
        h.addLayout(knoepfe)
        v.addLayout(h)
        self.feld.installEventFilter(self)            # Enter sendet (Timo 27.12.), Umschalt+Enter = neue Zeile

    def eventFilter(self, obj, e):
        if obj is self.feld and e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Return, Qt.Key_Enter) \
                and not e.modifiers() & Qt.ShiftModifier:
            self.b_senden.click()
            return True
        return super().eventFilter(obj, e)

    def _los(self):
        text = self.feld.toPlainText().strip()
        if not text and not self._bilder and not (self.hat_anhaenge and self.hat_anhaenge()):
            return
        self.senden.emit(text, list(self._bilder))

    def leeren(self):
        self.feld.clear()
        self._bilder = []
        self._anhaenge_zeigen()

    def bild_dazu(self, pfade):
        for p in pfade:
            if p and Path(p).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp") and p not in self._bilder:
                self._bilder.append(str(p))
        self._anhaenge_zeigen()

    def _bild_waehlen(self):
        pfade, _ = QFileDialog.getOpenFileNames(self, "Bild anhängen", str(Path.home()), "Bilder (*.png *.jpg *.jpeg *.webp *.bmp)")
        self.bild_dazu(pfade)

    def _anhaenge_zeigen(self):
        leeren(self.anhang_lay)
        for p in self._bilder:
            b = knopf(f"🖼 {Path(p).name}  ×", "werkzeug", tip="Anhang entfernen")
            b.clicked.connect(lambda _=False, pp=p: (self._bilder.remove(pp), self._anhaenge_zeigen()))
            self.anhang_lay.addWidget(b)
        self.anhang_lay.addStretch(1)
        self.anhang_zeile.setVisible(bool(self._bilder))

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.bild_dazu([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        e.acceptProposedAction()


# ---------------------------------------------------------------------------------------------- Panel (Filter + Verlauf + Eingabe)
class ChatPanel(QWidget):
    """Gemeinsamer Kern von Chat-Seite und Chat-Leiste.

    ``modus``: „alle“, „modell“ (``self.ziel`` = (bereich, modell, version)), „offen“ (offene Rückfragen an Timo) oder
    „gespraech“ (CH1, schwebender Chat: nur der Faden ``self.gespraech``).
    ``projekt``: Projekt-ID oder None (allgemeiner Chat).
    CH1: ``an`` (modellbau|planer), ``gespraech_art`` (frage|umsetzen) und ``anhaenge_fn`` (liefert die Kontext-Chips)
    gehen beim Senden mit, wenn gesetzt."""

    gelesen = Signal()
    gesendet = Signal(dict)              # CH1: Nachricht wurde geschrieben

    def __init__(self, fenster, kontext, kompakt=False):
        super().__init__()
        self.fenster, self.kontext, self.kompakt = fenster, kontext, kompakt
        self.projekt: str | None = None
        self.modus = "alle"
        self.ziel: tuple | None = None
        self._antwort: dict | None = None
        self._sig = None
        self.an: str | None = None                       # CH1: Gesprächspartner (None: Feld weglassen = Modellbau-KI)
        self.gespraech: str | None = None
        self.gespraech_art: str | None = None
        self.anhaenge_fn = None                          # () -> list[dict]
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.filterleiste = QHBoxLayout()
        self.filterleiste.setSpacing(6)
        v.addLayout(self.filterleiste)
        self.verlauf = ChatVerlauf(kompakt)
        if not kompakt:                                  # UI14: Legende der drei Spalten (wie die Blasen ausgerichtet)
            self.legende = chat_legende()
            v.addWidget(self.legende)
        v.addWidget(self.verlauf, 1)
        self.eingabe = ChatEingabe(kompakt)
        self.eingabe.senden.connect(self._senden)
        self.eingabe.b_antwort_weg.clicked.connect(lambda: self.antworten_auf(None))
        v.addWidget(self.eingabe)

    # ---------- Daten
    def filt(self) -> dict | None:
        if self.modus == "modell" and self.ziel:
            return {"modell": self.ziel[1]}
        if self.modus == "gespraech" and self.gespraech:
            return {"gespraech": self.gespraech}
        return None

    def nachrichten(self) -> list[dict]:
        if self.modus == "keins":                         # Chat-Leiste ohne gewähltes Modell: der ganze Chat steht auf der Seite „Chat“
            return []
        if self.modus == "gespraech" and not self.gespraech:
            return []
        if self.modus == "offen":
            return kern.wert("chat.offen", self.projekt, standard={}).get("fragen_an_timo", [])
        return umsetzbar_markieren(kern.wert("chat.lesen", self.projekt, None, self.filt(), standard=[]) or [])

    def neu_laden(self, erzwingen=False):
        """Verlauf neu aufbauen – nur wenn sich etwas geändert hat (oder ``erzwingen``)."""
        msgs = self.nachrichten()
        stand = kern.wert("chat.lesestand", self.projekt, standard={"bis_nr": 0, "ids": []})
        offen = kern.wert("chat.offen", self.projekt, standard={}) or {}
        offen_ids = {m["id"] for m in offen.get("fragen_an_timo", [])}
        zustell = zustell_status(self.projekt, msgs)
        # Hinweis „noch nicht abgeholt“ erscheint erst nach 2 min: gehört mit in die Signatur
        spaet = tuple(i for i, z in zustell.items() if z == "gesendet"
                      and alter_s(next((m.get("zeit", "") for m in msgs if m["id"] == i), "")) >= ABHOLEN_HINWEIS_S)
        sig = (self.projekt, self.modus, self.ziel, tuple(m["id"] for m in msgs), tuple(sorted(offen_ids)),
               tuple(sorted(zustell.items())), spaet)
        if sig == self._sig and not erzwingen:
            return
        self._sig = sig
        if getattr(self, "_ansicht", None) != (self.projekt, self.modus, self.ziel):
            self._ansicht = (self.projekt, self.modus, self.ziel)
            self.verlauf.anzahl = ZEIGEN_ANFANG          # CH1: anderer Chat/Filter – wieder nur die letzten Nachrichten
        if self.modus == "keins":
            leer = "Kein Modell gewählt. Hier steht immer nur der Chat zum gezeigten Modell – den ganzen Chat findest du auf der Seite „Chat“ (↗)."
        elif self.modus == "offen":
            leer = "Keine offenen Rückfragen an dich. 🎉"
        elif self.modus == "modell" and self.ziel:
            leer = f"Zu „{self.ziel[1]}“ gibt es noch keine Nachrichten. Nach „Nachbessern“ stehen deine Wünsche hier – und später die Antworten."
        elif self.modus == "gespraech":
            leer = ("Neues Gespräch. Frag einfach los – oder zieh ein Modell, einen Auftrag, ein Rezept oder ein Bild hier "
                    "hinein bzw. nimm „📎 Aktuelles anhängen“.")
        else:
            leer = "Noch keine Nachrichten. Hier erscheinen Wünsche, Statuswechsel der Aufträge und Antworten der KI."
        self.verlauf.zeige(msgs, self.projekt, stand, offen_ids, leer, self._verbinden, zustell)
        self.als_gelesen(msgs)

    def als_gelesen(self, msgs=None):
        """Gezeigte Nachrichten gelten als gelesen, wenn das Panel sichtbar ist."""
        if not self.isVisible():
            return
        msgs = self.nachrichten() if msgs is None else msgs
        stand = kern.wert("chat.lesestand", self.projekt, standard={"bis_nr": 0, "ids": []})
        ids = [m["id"] for m in msgs if not kern.wert("chat.ist_gelesen", m, stand, standard=True)]
        if ids:
            kern.rufe("chat.gelesen_setzen", self.projekt, ids)
            self.gelesen.emit()

    def _verbinden(self, b: NachrichtBlase):
        b.schild_geklickt.connect(self._schild)
        b.antworten.connect(self.antworten_auf)
        b.umsetzen.connect(self.so_umsetzen)

    def _schild(self, bezug: dict):
        oeffnen = getattr(self.fenster, "chat_modell_oeffnen", None)
        if oeffnen:
            oeffnen({k: v for k, v in bezug.items() if k != "zeige"})
            s3 = (getattr(self.fenster, "seiten", None) or {}).get("ansicht")
            if bezug.get("zeige") == "aenderungen" and s3 is not None and hasattr(s3, "aenderungen_zeigen"):
                s3.aenderungen_zeigen()                    # AE1: Link „📝 Was ist neu“ der Statuszeile

    def antworten_auf(self, m: dict | None):
        self._antwort = m
        if m:
            t = (m.get("text") or "").replace("\n", " ")
            self.eingabe.antwort_text.setText(f"↩ Antwort auf {m.get('name') or 'KI'}: „{t[:90]}{'…' if len(t) > 90 else ''}“")
            self.eingabe.feld.setFocus()
        self.eingabe.antwort_zeile.setVisible(bool(m))

    # ---------- Senden
    def _bezug(self, anhaenge: list | None = None) -> dict | None:
        if self._antwort and self._antwort.get("bezug"):
            return {k: v for k, v in self._antwort["bezug"].items() if k != "projekt"}
        if self.modus == "modell" and self.ziel:
            b, mo, ver = self.ziel
            return {"bereich": b, "modell": mo, "version": ver}
        return bezug_aus_chips(anhaenge or [], self.projekt)

    def _antwort_ids(self) -> list[str]:
        if self._antwort:
            return [self._antwort["id"]]
        # Genau eine offene Rückfrage im gezeigten Bereich: Timos Nachricht beantwortet sie
        offen = kern.wert("chat.offen", self.projekt, self.filt(), standard={}).get("fragen_an_timo", [])
        return [offen[0]["id"]] if len(offen) == 1 and self.modus in ("modell", "offen") else []

    def _gespraech_felder(self) -> dict:
        """CH1: Gesprächsfelder für das Senden (nur, was gesetzt ist)."""
        out = {}
        if self.an:
            out["an"] = self.an
        if self.gespraech:
            out["gespraech"] = self.gespraech
        if self.gespraech_art:
            out["gespraech_art"] = self.gespraech_art
        return out

    def _senden(self, text: str, bilder: list):
        anhaenge = list(self.anhaenge_fn() or []) if self.anhaenge_fn else []
        bilder = list(bilder) + [c["pfad"] for c in anhaenge if c.get("art") == "bild" and c.get("pfad")
                                 and c["pfad"] not in bilder]
        if not text and anhaenge:
            text = "📎 " + ", ".join(_chip_kurz(c) for c in anhaenge)
        bezug = self._bezug(anhaenge)
        if self.an != "planer" and bezug and bezug.get("modell"):         # PK1: Modell ist geparkt – trotzdem senden?
            from app.ui.entscheidung import geparkt_rueckfrage
            if not geparkt_rueckfrage(self.projekt, bezug.get("bereich"), bezug["modell"]):
                return
        ok, w = kern.rufe("chat.schreiben", self.projekt, "timo", text, name="Timo", bilder=bilder,
                          bezug=bezug, antwort_auf=self._antwort_ids() or None,
                          anhaenge=anhaenge or None, **self._gespraech_felder())
        if not ok:
            self.kontext.meldung.emit(f"Nachricht nicht gesendet: {w}")
            return
        self.eingabe.leeren()
        self.antworten_auf(None)
        self.neu_laden(erzwingen=True)
        self.gesendet.emit(dict(w or {}))

    def so_umsetzen(self, m: dict):
        """CH1: „🛠 so umsetzen“ – aus der Frage/Diskussion wird ein Wunsch an denselben Gesprächspartner (im selben
        Gespräch, mit Bezug und Anhängen der Antwort). Danach gilt das Gespräch als „umsetzen“."""
        felder = {k: m[k] for k in ("an", "gespraech") if m.get(k)}
        bezug = {k: v for k, v in (m.get("bezug") or {}).items() if k != "projekt"} or None
        wer = "der Planer" if m.get("an") == "planer" else "die KI"
        ok, w = kern.rufe("chat.schreiben", self.projekt, "timo", f"🛠 So umsetzen, wie {wer} es eben beschrieben hat.",
                          name="Timo", bezug=bezug, art="wunsch", antwort_auf=[m["id"]], gespraech_art="umsetzen",
                          anhaenge=m.get("anhaenge") or None, **felder)
        if not ok:
            self.kontext.meldung.emit(f"Nicht gesendet: {w}")
            return
        if self.gespraech and self.gespraech == m.get("gespraech"):
            self.gespraech_art = "umsetzen"
        self.neu_laden(erzwingen=True)
        self.gesendet.emit(dict(w or {}))

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, lambda: self.als_gelesen())


def umsetzbar_markieren(msgs: list[dict]) -> list[dict]:
    """CH1: Antworten (KI bzw. Planer) in einem „❓ Frage“-Gespräch bekommen den Knopf „🛠 so umsetzen“ – nur die jüngste
    je Gespräch und nur, solange danach kein „so umsetzen“ von Timo kam. Markiert über das Feld ``_umsetzbar``."""
    letzte: dict[str, dict] = {}
    for m in msgs:
        g = m.get("gespraech")
        if not g:
            continue
        if m.get("von") == "timo" and m.get("gespraech_art") == "umsetzen":
            letzte.pop(g, None)
            letzte[g] = None
        elif (m.get("von") in ("ki", "spiel") or (m.get("von") == "planer" and m.get("an") == "planer")) \
                and m.get("gespraech_art") == "frage":
            letzte[g] = m
    ziel = {id(m) for m in letzte.values() if m is not None}
    for m in msgs:
        if id(m) in ziel:
            m["_umsetzbar"] = True
    return msgs


def _chip_kurz(c: dict) -> str:
    from app.ui.chat_kontext import chip_text
    return chip_text(c)


def bezug_aus_chips(chips: list[dict], projekt: str | None) -> dict | None:
    """CH1: Bezug der Nachricht aus den Kontext-Chips: das erste Modell (mit Version/Markierung) und der erste Auftrag –
    nur aus demselben Projekt wie der Chat."""
    b = {}
    for c in chips:
        if c.get("projekt") and projekt and c["projekt"] != projekt:
            continue
        if c.get("modell") and "modell" not in b:
            for k in ("bereich", "modell", "version", "markierung"):
                if c.get(k) not in (None, ""):
                    b[k] = c[k]
        if c.get("auftrag") and "auftrag" not in b:
            b["auftrag"] = c["auftrag"]
    return b or None


# ---------------------------------------------------------------------------------------------- Seite „Chat“
class ChatAnsicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        self._kopf = QWidget()
        kopf = QHBoxLayout(self._kopf)
        kopf.setContentsMargins(0, 0, 0, 0)
        kopf.setSpacing(12)
        self.titel = label("💭 Werkstatt-Chat", "h1")
        kopf.addWidget(self.titel)
        kopf.addStretch(1)
        self.ki_status = label("", "dim")
        self.ki_status.setObjectName("chat_ki_status")
        kopf.addWidget(self.ki_status)
        b_einst = knopf("⚙ KI-Verbindung", "werkzeug", lambda: fenster.zeige("einstellungen") if hasattr(fenster, "zeige") else None,
                        ("KI-Verbindung", "Einstellungen: KI-Sitzung als MCP-Server einrichten, Startauftrag kopieren."))
        kopf.addWidget(b_einst)
        v.addWidget(self._kopf)
        self.panel = ChatPanel(fenster, kontext, kompakt=False)
        fl = self.panel.filterleiste
        self.quelle = QComboBox()
        self.quelle.setObjectName("chat_quelle")
        self.quelle.setToolTip("Welcher Chat: der des aktiven Projekts oder der allgemeine ohne Projekt")
        self.quelle.activated.connect(lambda _i: self._quelle_gewaehlt())
        fl.addWidget(self.quelle)
        from app.ui.bausteine import Segment
        self.filter = Segment(["Alle", "Ein Modell", "❓ Offene Fragen an mich"], 0,
                              ["Alle Nachrichten dieses Chats", "Nur Nachrichten zu einem Modell", "Rückfragen der KI, die du noch nicht beantwortet hast"])
        self.filter.setObjectName("chat_filter")
        self.filter.geaendert.connect(lambda _i: self._filter_gewaehlt())
        fl.addWidget(self.filter)
        self.modellwahl = QComboBox()
        self.modellwahl.setObjectName("chat_modellwahl")
        self.modellwahl.setMinimumWidth(180)
        self.modellwahl.activated.connect(lambda _i: self._filter_gewaehlt())
        self.modellwahl.hide()
        fl.addWidget(self.modellwahl)
        fl.addStretch(1)
        v.addWidget(self.panel, 1)
        self.panel.gelesen.connect(lambda: fenster._badges() if hasattr(fenster, "_badges") else None)
        kontext.projekt_geaendert.connect(lambda _p: self.neu(projekt_zuerst=True))
        self.neu(projekt_zuerst=True)

    def meldungs_zeile(self):
        """Kurzmeldungen (app/ui/toast.py) erscheinen in der Titelzeile, frei zwischen Titel und KI-Status."""
        return self._kopf, self._kopf.rect()

    def _quellen_fuellen(self, projekt_zuerst=False):
        """Auswahl „Projekt-Chat / Allgemein“; nach einem Projektwechsel steht sie auf dem Projekt."""
        self.quelle.blockSignals(True)
        alt = None if projekt_zuerst else self.quelle.currentData()
        self.quelle.clear()
        def zahl(p):
            n = kern.wert("chat.ungelesen", p, standard=0) or 0
            return f"  ({n} neu)" if n else ""
        if self.kontext.projekt:
            self.quelle.addItem(f"📁 {self.kontext.projekt_name()}{zahl(self.kontext.projekt)}", self.kontext.projekt)
        self.quelle.addItem(f"💬 Allgemein (ohne Projekt){zahl(None)}", "")
        i = self.quelle.findData(alt if alt is not None else self.kontext.projekt)
        self.quelle.setCurrentIndex(max(0, i))
        self.quelle.blockSignals(False)

    def _quelle_gewaehlt(self):
        self.panel.projekt = self.quelle.currentData() or None
        self._modelle_fuellen()
        self.panel.neu_laden(erzwingen=True)

    def _modelle_fuellen(self):
        self.modellwahl.blockSignals(True)
        alt = self.modellwahl.currentData()
        self.modellwahl.clear()
        gesehen = []
        k = self.kontext
        if self.panel.projekt and k.modell and k.projekt == self.panel.projekt:
            gesehen.append((k.bereich, k.modell))
        for m in reversed(kern.wert("chat.lesen", self.panel.projekt, standard=[]) or []):
            b = m.get("bezug") or {}
            if b.get("modell") and (b.get("bereich"), b["modell"]) not in gesehen and b["modell"] not in [x[1] for x in gesehen]:
                gesehen.append((b.get("bereich"), b["modell"]))
        for b, mo in gesehen:
            self.modellwahl.addItem(f"🧊 {mo}", (b, mo))
        i = self.modellwahl.findData(alt) if alt else 0
        self.modellwahl.setCurrentIndex(max(0, i))
        self.modellwahl.blockSignals(False)

    def _filter_gewaehlt(self):
        i = self.filter.index()
        self.panel.modus = ("alle", "modell", "offen")[i]
        self.modellwahl.setVisible(i == 1)
        if i == 1:
            d = self.modellwahl.currentData()
            self.panel.ziel = (d[0], d[1], None) if d else None
        self.panel.neu_laden(erzwingen=True)

    def zeige_modell(self, bereich: str, modell: str):
        """Von außen: Filter auf ein Modell stellen."""
        self._modelle_fuellen()
        i = self.modellwahl.findData((bereich, modell))
        if i < 0:
            self.modellwahl.addItem(f"🧊 {modell}", (bereich, modell))
            i = self.modellwahl.count() - 1
        self.modellwahl.setCurrentIndex(i)
        self.filter.setze(1)
        self._filter_gewaehlt()

    def zeige_nachricht(self, projekt: str | None, mid: str) -> bool:
        """RS1 („Plan ansehen“): Chat des Projekts, Filter „Alle“, an die Nachricht ``mid`` scrollen."""
        self._quellen_fuellen(projekt_zuerst=True)
        i = self.quelle.findData(projekt or "")
        if i >= 0:
            self.quelle.setCurrentIndex(i)
        self.panel.projekt = self.quelle.currentData() or None
        self._modelle_fuellen()
        self.filter.setze(0)
        self.panel.modus = "alle"
        self.modellwahl.hide()
        self.panel.neu_laden(erzwingen=True)
        return self.panel.verlauf.zu_nachricht(mid)

    def zeige_offen(self):
        self.filter.setze(2)
        self._filter_gewaehlt()

    def neu(self, projekt_zuerst=False):
        self._quellen_fuellen(projekt_zuerst)
        self.panel.projekt = self.quelle.currentData() or None
        self._modelle_fuellen()
        self.titel.setText("💭 Werkstatt-Chat" + (f" – {self.kontext.projekt_name()}" if self.panel.projekt else " – Allgemein"))
        self.panel.neu_laden(erzwingen=True)

    def aktualisieren(self):
        """Neue Nachrichten (Zeitgeber im Hauptfenster)."""
        if self.isVisible():
            self.panel.neu_laden()
            self._quellen_fuellen()
        n = len(kern.wert("chat.offen", self.panel.projekt, standard={}).get("fragen_an_timo", []))
        self.filter.knoepfe[2].setText("❓ Offene Fragen an mich" + (f" ({n})" if n else ""))
        st = kern.wert("ki_verbindung.status", standard=None)
        if st:
            self.ki_status.setText(st["text"])

    def showEvent(self, e):
        super().showEvent(e)
        self._modelle_fuellen()
        self.aktualisieren()


# ---------------------------------------------------------------------------------------------- Chat-Leiste rechts
class _ZuStreifen(QPushButton):
    """Zugeklappte Leiste: schmaler Streifen mit 💭, senkrechtem „Chat“ und Zähler ungelesener Nachrichten."""

    def __init__(self):
        super().__init__()
        self.zahl = 0
        self.punkt = ""                                  # UI13: Hör-Status der KI als farbiger Punkt (gruen|gelb|weiss)
        self.setFixedWidth(LEISTE_ZU)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.setMinimumHeight(120)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("chat_leiste_auf")
        self.setToolTip("Chat zu diesem Modell aufklappen")

    def sizeHint(self):
        return QSize(LEISTE_ZU, 200)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        hover = self.underMouse()
        p.setPen(QPen(QColor(FARBEN["cyan"] if hover else FARBEN["line"]), 1))
        p.setBrush(QColor(_hex_alpha(FARBEN["panel2"], 200)))
        p.drawRoundedRect(r, 10, 10)
        from PySide6.QtCore import QPointF
        from app.ui.deko import male_icon
        farbe = QColor(FARBEN["cyan"] if hover else FARBEN["dim"])
        male_icon(p, "chat", QPointF(self.width() / 2, 20), 18, farbe)
        if self.punkt:                                   # hört eine KI zu? grün / gelb / weiß
            p.setPen(QPen(QColor(FARBEN["bg"]), 1.5))
            p.setBrush(QColor(HOER_FARBE.get(self.punkt, FARBEN["dim"])))
            p.drawEllipse(QPointF(self.width() - 8, 9), 5, 5)
        f = QFont(self.font())
        f.setPixelSize(GROESSE["klein"])
        f.setBold(True)
        p.setFont(f)
        p.save()
        p.translate(self.width() / 2 - 5, 40)            # senkrecht von oben nach unten lesbar
        p.rotate(90)
        p.setPen(farbe)
        p.drawText(0, 0, 120, 14, Qt.AlignLeft | Qt.AlignVCenter, "Chat aufklappen")
        p.restore()
        if self.zahl:
            p.setPen(QPen(QColor(FARBEN["bg"]), 2))
            p.setBrush(QColor(FARBEN["cyan"]))
            p.drawRoundedRect(2, self.height() - 26, self.width() - 4, 20, 9, 9)
            p.setPen(QColor(FARBEN["auf_akzent"]))
            p.drawText(2, self.height() - 26, self.width() - 4, 20, Qt.AlignCenter, str(self.zahl))


HOER_FARBE = {"gruen": FARBEN["ok"], "gelb": FARBEN["warn"], "weiss": FARBEN["text"]}
HOER_PUNKT = {"gruen": "🟢", "gelb": "🟡", "weiss": "⚪"}


def _hex_alpha(farbe: str, a: int) -> QColor:
    c = QColor(farbe)
    c.setAlpha(a)
    return c


class _Ziehgriff(QWidget):
    """Schmaler Griff am linken Rand der Chat-Leiste: ziehen ändert die Breite (nach links = breiter)."""

    gezogen = Signal(int)        # neue Breite
    fertig = Signal()

    def __init__(self, leiste):
        super().__init__()
        self.leiste = leiste
        self.setFixedWidth(8)
        self.setCursor(Qt.SizeHorCursor)
        self.setObjectName("chat_leiste_griff")
        self.setToolTip("Ziehen ändert die Breite des Chats")
        self._start = None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._start = (e.globalPosition().x(), self.leiste.breite)

    def mouseMoveEvent(self, e):
        if self._start is not None:
            x0, b0 = self._start
            self.gezogen.emit(int(b0 + (x0 - e.globalPosition().x())))

    def mouseReleaseEvent(self, e):
        if self._start is not None:
            self._start = None
            self.fertig.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        farbe = QColor(FARBEN["cyan"] if self.underMouse() or self._start else FARBEN["line"])
        p.setPen(Qt.NoPen)
        p.setBrush(farbe)
        m = self.height() // 2
        for dy in (-10, 0, 10):                          # drei Punkte als Griff
            p.drawEllipse(QPointF(self.width() / 2, m + dy), 1.6, 1.6)


class ChatLeiste(QWidget):
    """Ausklappbare Chat-Leiste rechts neben Werkstatt, 3D-Ansicht und Entscheiden – NUR der Chat des gezeigten Modells
    (Nachrichten, Wünsche, Antworten der KI). Der ganze Projekt-Chat und der allgemeine Chat stehen auf der Seite „Chat“.

    UI13: schmaler (Standard 300 px statt 360), per Ziehgriff am linken Rand 240 … 520 px breit (gemerkt), mit einem Klick
    zu einem 30 px schmalen Rand mit Zähler für Ungelesenes eingeklappt (gemerkt). Liegt im Layout neben der Seite
    (überdeckt also nichts, auch nicht unten rechts oder die Titelzeile).
    Nach „Nachbessern“ (``anheften``) klappt sie auf und bleibt beim gerade geschickten Modell, auch wenn die Ansicht
    zum nächsten wartenden Modell springt – bis du „Auswahl folgen“ klickst oder selbst ein anderes Modell wählst."""

    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.setObjectName("chat_leiste")
        self._angeheftet: tuple | None = None
        self._auswahl_beim_anheften: tuple | None = None
        self.breite = self._breite_gemerkt()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.streifen = _ZuStreifen()
        self.streifen.setFixedHeight(190)
        self.streifen.clicked.connect(lambda: self.oeffnen(True))
        h.addWidget(self.streifen, 0, Qt.AlignTop)
        self.griff = _Ziehgriff(self)
        self.griff.gezogen.connect(self.breite_setzen)
        self.griff.fertig.connect(lambda: merker.setze("chat_leiste_breite", self.breite))
        h.addWidget(self.griff)
        self.inhalt = QFrame()
        self.inhalt.setObjectName("chat_leiste_inhalt")
        self.inhalt.setStyleSheet(f"QFrame#chat_leiste_inhalt {{ background: {_rgba(FARBEN['panel'], 225)}; "
                                  f"border: 1px solid {FARBEN['line']}; border-radius: 14px; }}")
        iv = QVBoxLayout(self.inhalt)
        iv.setContentsMargins(10, 8, 8, 10)
        iv.setSpacing(6)
        kopf = QHBoxLayout()
        kopf.setSpacing(6)
        t = label("💭 Chat", "fett")
        kopf.addWidget(t)
        self.ziel_text = label("", "klein")
        self.ziel_text.setObjectName("chat_leiste_ziel")
        self.ziel_text.setMinimumWidth(10)
        self.ziel_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        kopf.addWidget(self.ziel_text, 1)
        self.b_alle = knopf("↗", "werkzeug", self._ganzer_chat,
                            ("Ganzer Chat", "Öffnet die Seite „Chat“ – dort stehen alle Nachrichten des Projekts und der allgemeine Chat."))
        self.b_alle.setObjectName("chat_leiste_alle")
        self.b_alle.setFixedWidth(30)
        kopf.addWidget(self.b_alle)
        self.b_zu = knopf("›", "werkzeug", lambda: self.oeffnen(False), ("Chat einklappen", "Die Leiste wird zum schmalen Rand mit Zähler."))
        self.b_zu.setObjectName("chat_leiste_zu")
        self.b_zu.setFixedWidth(30)
        kopf.addWidget(self.b_zu)
        iv.addLayout(kopf)
        # UI13: Hört gerade eine KI zu? Ohne diese Zeile schreibt Timo ins Leere, wenn die Modellbau-Session nicht wartet.
        self.status = QFrame()
        self.status.setObjectName("chat_leiste_status")
        sv = QVBoxLayout(self.status)
        sv.setContentsMargins(8, 5, 8, 6)
        sv.setSpacing(3)
        sz = QHBoxLayout()
        sz.setSpacing(6)
        self.status_punkt = label("", "klein")
        self.status_punkt.setObjectName("chat_status_punkt")
        sz.addWidget(self.status_punkt, 0, Qt.AlignTop)
        self.status_text = label("", "klein", wort=True)
        self.status_text.setObjectName("chat_status_text")
        sz.addWidget(self.status_text, 1)
        sv.addLayout(sz)
        self.status_hinweis = label("", "klein", wort=True)
        self.status_hinweis.setObjectName("chat_status_hinweis")
        self.status_hinweis.setStyleSheet(f"color: {FARBEN['dim']}; font-size: {GROESSE['mini']}px;")
        sv.addWidget(self.status_hinweis)
        self.b_ki_verbindung = knopf("⚙ KI-Verbindung", "werkzeug", self._einstellungen,
                                     ("KI-Verbindung", "Einstellungen → KI-Verbindung: Startauftrag kopieren und im Terminal "
                                                       "in Claude Code bzw. Codex einfügen."))
        self.b_ki_verbindung.setObjectName("chat_status_einstellungen")
        sv.addWidget(self.b_ki_verbindung, 0, Qt.AlignLeft)
        iv.addWidget(self.status)
        self.hoer_stufe = ""
        self.panel = ChatPanel(fenster, kontext, kompakt=True)
        self.b_folgen = knopf("📌 Auswahl folgen", "werkzeug", self.loesen,
                              ("Auswahl folgen", "Die Leiste zeigt gerade das Modell, das du eben nachgebessert hast. "
                                                 "Klick: wieder das gezeigte Modell."))
        self.b_folgen.setObjectName("chat_leiste_folgen")
        self.b_folgen.hide()
        iv.addWidget(self.b_folgen)
        iv.addWidget(self.panel, 1)
        h.addWidget(self.inhalt)
        self.panel.gelesen.connect(self._gelesen)
        self.hoer_zeigen()
        self.oeffnen(bool(merker.wert("chat_leiste_offen", False)), merken=False)

    @staticmethod
    def _breite_gemerkt() -> int:
        try:
            b = int(merker.wert("chat_leiste_breite", LEISTE_BREITE) or LEISTE_BREITE)
        except (TypeError, ValueError):
            b = LEISTE_BREITE
        return max(LEISTE_MIN, min(LEISTE_MAX, b))

    def breite_setzen(self, b: int, merken: bool = False):
        """Breite der aufgeklappten Leiste (240 … 520 px); ``merken``: gleich speichern (der Griff speichert beim Loslassen)."""
        self.breite = max(LEISTE_MIN, min(LEISTE_MAX, int(b)))
        self.inhalt.setFixedWidth(self.breite)
        if self.ist_offen():
            self.setFixedWidth(self.breite + self.griff.width())
        if merken:
            merker.setze("chat_leiste_breite", self.breite)

    def ist_offen(self) -> bool:
        return not self.inhalt.isHidden()

    def oeffnen(self, an: bool, merken: bool = True):
        self.inhalt.setVisible(an)
        self.griff.setVisible(an)
        self.streifen.setVisible(not an)
        self.inhalt.setFixedWidth(self.breite)
        self.setFixedWidth(self.breite + self.griff.width() if an else LEISTE_ZU)
        if merken:
            merker.setze("chat_leiste_offen", bool(an))
        if an:
            self.ziel_pruefen(erzwingen=True)
        else:
            self._zahl()

    def hoer_zeigen(self, st: dict | None = None):
        """Hör-Status der KI oben in der Leiste und als Punkt am eingeklappten Streifen (Zeitgeber im Hauptfenster)."""
        if st is None:
            st = kern.wert("ki_verbindung.hoer_status", standard=None)
        if not st:
            return
        stufe = st.get("stufe", "weiss")
        if (stufe, st.get("text"), st.get("hinweis")) == getattr(self, "_hoer_alt", None):
            return                                       # alle 1,5 s gerufen: nur bei Änderung neu zeichnen
        self._hoer_alt = (stufe, st.get("text"), st.get("hinweis"))
        farbe = HOER_FARBE.get(stufe, FARBEN["dim"])
        self.hoer_stufe = stufe
        self.status.setProperty("stufe", stufe)
        self.status.setStyleSheet(f"QFrame#chat_leiste_status {{ background: {_rgba(farbe, 22)}; "
                                  f"border: 1px solid {_rgba(farbe, 110)}; border-radius: 9px; }}")
        self.status_punkt.setText(HOER_PUNKT.get(stufe, "⚪"))
        self.status_text.setText(st.get("text", ""))
        self.status_text.setStyleSheet(f"color: {farbe if stufe != 'weiss' else FARBEN['text']}; font-weight: 700; "
                                       f"font-size: {GROESSE['klein']}px;")
        weiss = stufe == "weiss"
        self.status_hinweis.setText(st.get("hinweis", "") if weiss else "")
        self.status_hinweis.setVisible(weiss)
        self.b_ki_verbindung.setVisible(weiss)
        self.status.setToolTip(st.get("hinweis", ""))
        if self.streifen.punkt != stufe:              # Punkt und Tooltip nur beim Stufenwechsel (Text tickt im Sekundentakt)
            self.streifen.punkt = stufe
            self.streifen.update()
            self._zahl()

    def _einstellungen(self):
        zeige = getattr(self.fenster, "zeige", None)
        if zeige:
            zeige("einstellungen")

    def _ganzer_chat(self):
        ziel = self._angeheftet or self._auswahl()
        zeige = getattr(self.fenster, "zeige", None)
        if zeige is None:
            return
        zeige("chat")
        seite = getattr(self.fenster, "seiten", {}).get("chat")
        if ziel and seite is not None and hasattr(seite, "zeige_modell"):
            seite.zeige_modell(ziel[0], ziel[1])

    def anheften(self, bereich: str, modell: str, version=None):
        """Nach „Nachbessern“: aufklappen und beim geschickten Modell bleiben. Aufruf NACH dem Sprung zum nächsten Modell
        (Hauptfenster: QTimer.singleShot(0, …)) – die dann gezeigte Auswahl gilt als „noch nicht selbst gewechselt“."""
        self._angeheftet = (bereich, modell, version)
        self._auswahl_beim_anheften = self._auswahl()
        if not self.ist_offen():
            self.oeffnen(True, merken=False)
        self.ziel_pruefen(erzwingen=True)

    def loesen(self):
        self._angeheftet = None
        self.ziel_pruefen(erzwingen=True)

    def _auswahl(self) -> tuple | None:
        f = getattr(self.fenster, "chat_ziel", None)
        return f() if f else ((self.kontext.bereich, self.kontext.modell, self.kontext.version) if self.kontext.modell else None)

    def ziel_pruefen(self, erzwingen=False):
        """Verlauf an das gezeigte Modell anpassen (bzw. an das angeheftete). Ohne Modell: nur ein Hinweis auf die Seite „Chat“."""
        auswahl = self._auswahl()
        vorher = getattr(self, "_auswahl_beim_anheften", None)
        if self._angeheftet and (auswahl or None) and (auswahl[:2] != (vorher or (None, None))[:2]):
            self._angeheftet = None                       # Timo hat selbst ein anderes Modell gewählt
        ziel = self._angeheftet or auswahl
        p = self.panel
        p.projekt = self.kontext.projekt or None
        p.modus = "modell" if ziel else "keins"
        p.ziel = ziel
        self.b_folgen.setVisible(bool(self._angeheftet))
        if ziel:
            self.ziel_text.setText(f"zu {ziel[1]}" + (" (eben nachgebessert)" if self._angeheftet else ""))
            self.ziel_text.setToolTip(f"Nur Nachrichten und Wünsche zu „{ziel[1]}“. Der ganze Chat: ↗")
        else:
            self.ziel_text.setText("kein Modell gewählt")
            self.ziel_text.setToolTip("")
        p.eingabe.setEnabled(bool(ziel))
        if self.ist_offen() and self.isVisible():
            p.neu_laden(erzwingen=erzwingen)
        self._zahl()

    def _zahl(self):
        ziel = self._angeheftet or self._auswahl()
        self.streifen.zahl = (kern.wert("chat.ungelesen", self.kontext.projekt or None, {"modell": ziel[1]}, standard=0) or 0) if ziel else 0
        tip = (f"Chat zu {ziel[1]} aufklappen" + (f" – {self.streifen.zahl} neu" if self.streifen.zahl else "")
               if ziel else "Chat aufklappen")
        if self.hoer_stufe:
            tip += "\n" + HOER_PUNKT.get(self.hoer_stufe, "") + " " + self.status_text.text()
        self.streifen.setToolTip(tip)
        self.streifen.update()

    def _gelesen(self):
        f = getattr(self.fenster, "_badges", None)
        if f:
            f()

    def aktualisieren(self):
        self.ziel_pruefen()
