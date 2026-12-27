"""CH1: Schwebender Chat zum Mitnehmen – auf jeder Seite unten rechts.

* ``SchwebeChat``: kleines Chatfenster über der Seite (Kind des Zentral-Widgets, wie die Kurzmeldungen).
  - Gesprächspartner oben wählbar: 🤖 Modellbau-KI oder 🛠 Planer (Feld ``an`` an der Nachricht).
  - Gespräche: je Gespräch ein Faden (``gespraech``), „＋ Neu“, der Verlauf bleibt; Auswahl je Chat gemerkt.
  - Art je Gespräch: „❓ Frage“ (Standard: nur antworten, nichts bauen) oder „🛠 Umsetzen“; unter der jüngsten Antwort
    im Frage-Gespräch steht „🛠 so umsetzen“ (app/ui/chat.py).
  - Kontext: Modelle (Projektbaum), Aufträge (Karten), Rezepte, Bilder und Dateien hineinziehen oder
    „📎 Aktuelles anhängen“ – sie liegen als Chips an der nächsten Nachricht (``anhaenge``, app/ui/chat_kontext.py).
  - Verschiebbar (am Kopf ziehen) und in der Größe änderbar (Griff oben links); Ort und Größe werden gemerkt
    (``merker["schwebechat"]``, Abstand zur unteren rechten Ecke der Seite).
  - Liegt nur über dem Seitenbereich: nie über Kopfleiste, Navigation, Projektbaum oder Fußzeile; oben bleibt die
    Titelzeile der Seite frei (``FREI_OBEN``).
  - Esc oder „–“ minimiert.
* ``SchwebeKnopf``: minimiert ein runder Knopf mit Zähler (ungelesen) und Hör-Punkt. Er sucht sich unten rechts eine
  Stelle ohne Knöpfe, Eingabefelder und Auswahllisten der Seite (``knopf_platz``).
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QSizePolicy, QTabBar, QTextEdit, QVBoxLayout, QWidget)

from app import kern, merker
from app.theme import FARBEN, GROESSE
from app.ui.bausteine import Segment, knopf, label
from app.ui.chat import HOER_FARBE, ChatPanel, _rgba
from app.ui import chat_kontext

KNOPF = 54                     # Durchmesser des runden Knopfs
RAND = 10                      # Abstand zum Rand des Seitenbereichs
FREI_OBEN = 56                 # oben im Seitenbereich bleibt die Titel-/Knopfzeile der Seite frei
BREITE, HOEHE = 400, 540       # Standardgröße
MIN_B, MIN_H = 320, 320
MERKER = "schwebechat"
PARTNER = ("modellbau", "planer")
HINDERNISSE = (QAbstractButton, QComboBox, QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QTabBar)


def _hindernis(w: QWidget) -> bool:
    """Darf der runde Knopf hier nicht liegen? Bedienelemente und beschriftete/bebilderte Labels (Status, Hinweise)."""
    if isinstance(w, HINDERNISSE):
        return True
    if isinstance(w, QLabel):
        return bool(w.text().strip()) or (w.pixmap() is not None and not w.pixmap().isNull())
    return False


def _merk() -> dict:
    d = merker.wert(MERKER, {}) or {}
    return dict(d) if isinstance(d, dict) else {}


def _merk_setze(**werte) -> None:
    d = _merk()
    d.update(werte)
    merker.setze(MERKER, d)


# ---------------------------------------------------------------------------------------------- Runder Knopf
class SchwebeKnopf(QAbstractButton):
    """Minimierter Chat: runder Knopf mit 💭, Zähler und Hör-Punkt (grün/gelb/weiß wie in der Chat-Leiste)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.zahl = 0
        self.punkt = ""
        self.setObjectName("schwebechat_knopf")
        self.setFixedSize(KNOPF, KNOPF)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Chat öffnen")

    def sizeHint(self):
        return QSize(KNOPF, KNOPF)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hover = self.underMouse()
        r = self.rect().adjusted(3, 3, -3, -3)
        p.setPen(QPen(QColor(FARBEN["cyan"] if hover else FARBEN["violett"]), 2))
        p.setBrush(QColor(FARBEN["panel2"]))
        p.drawEllipse(r)
        from app.ui.deko import male_icon
        male_icon(p, "chat", QPointF(self.width() / 2, self.height() / 2 + 1), 22,
                  QColor(FARBEN["cyan"] if hover else FARBEN["text"]))
        if self.punkt:
            p.setPen(QPen(QColor(FARBEN["bg"]), 1.5))
            p.setBrush(QColor(HOER_FARBE.get(self.punkt, FARBEN["dim"])))
            p.drawEllipse(QPointF(10, self.height() - 10), 5.5, 5.5)
        if self.zahl:
            t = str(self.zahl) if self.zahl < 100 else "99+"
            f = QFont(self.font())
            f.setPixelSize(GROESSE["mini"])
            f.setBold(True)
            p.setFont(f)
            b = max(20, p.fontMetrics().horizontalAdvance(t) + 10)
            box = QRect(self.width() - b, 0, b, 20)
            p.setPen(QPen(QColor(FARBEN["bg"]), 2))
            p.setBrush(QColor(FARBEN["magenta"]))
            p.drawRoundedRect(box, 10, 10)
            p.setPen(QColor("#ffffff"))
            p.drawText(box, Qt.AlignCenter, t)


# ---------------------------------------------------------------------------------------------- Griffe
class _Kopfgriff(QWidget):
    """Kopfzeile: daran zieht man das Fenster."""

    def __init__(self, fenster_):
        super().__init__()
        self.schwebe = fenster_
        self._start = None
        self.setCursor(Qt.SizeAllCursor)
        self.setToolTip("Ziehen: Chat verschieben")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._start = (e.globalPosition().toPoint(), self.schwebe.pos())

    def mouseMoveEvent(self, e):
        if self._start is not None:
            g0, p0 = self._start
            self.schwebe.verschieben(p0 + (e.globalPosition().toPoint() - g0))

    def mouseReleaseEvent(self, e):
        if self._start is not None:
            self._start = None
            self.schwebe.merken()


class _Eckgriff(QWidget):
    """Griff oben links: Größe ändern (die untere rechte Ecke bleibt stehen)."""

    def __init__(self, schwebe):
        super().__init__(schwebe)
        self.schwebe = schwebe
        self._start = None
        self.setFixedSize(16, 16)
        self.setCursor(Qt.SizeFDiagCursor)
        self.setToolTip("Ziehen: Größe ändern")
        self.setObjectName("schwebechat_eckgriff")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._start = (e.globalPosition().toPoint(), QRect(self.schwebe.geometry()))

    def mouseMoveEvent(self, e):
        if self._start is not None:
            g0, r0 = self._start
            d = e.globalPosition().toPoint() - g0
            self.schwebe.groesse_aendern(r0.width() - d.x(), r0.height() - d.y(), r0)

    def mouseReleaseEvent(self, e):
        if self._start is not None:
            self._start = None
            self.schwebe.merken()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(FARBEN["cyan"] if self.underMouse() or self._start else FARBEN["dim"]), 1.4))
        for i in (4, 8, 12):
            p.drawLine(QPointF(2, i + 1), QPointF(i + 1, 2))


# ---------------------------------------------------------------------------------------------- Fenster
class SchwebeChat(QFrame):
    """Das schwebende Chatfenster (siehe Moduldoku). ``fenster``: Hauptfenster (Seitenbereich ``stapel``)."""

    offen_geaendert = Signal(bool)

    def __init__(self, fenster, kontext, eltern: QWidget):
        super().__init__(eltern)
        self.fenster, self.kontext = fenster, kontext
        self.setObjectName("schwebechat")
        self.setAcceptDrops(True)
        self.setStyleSheet(f"QFrame#schwebechat {{ background: {FARBEN['panel']}; "
                           f"border: 1px solid {FARBEN['violett']}; border-radius: 14px; }}"
                           f"QFrame#schwebechat[ziel=\"true\"] {{ border: 2px dashed {FARBEN['cyan']}; }}"
                           f"QLabel#schwebechat_hinweis[warn=\"true\"] {{ color: {FARBEN['warn']}; }}")
        self.knopf = SchwebeKnopf(eltern)
        self.knopf.clicked.connect(lambda: self.oeffnen(True))
        self._chips: list[dict] = []
        self._neu_an: dict[str, str] = {}               # Gespräche ohne Nachricht: id -> Partner
        self._art: dict[str, str] = {}                   # gewählte Art je Gespräch (bis die erste Nachricht steht)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 10, 10)
        v.setSpacing(6)
        # Kopf: Titel (Griff), Partner, ganzer Chat, minimieren
        self.kopf = _Kopfgriff(self)
        k = QHBoxLayout(self.kopf)
        k.setContentsMargins(8, 0, 0, 0)
        k.setSpacing(6)
        t = label("💭 Chat", "fett")
        t.setObjectName("schwebechat_titel")
        k.addWidget(t)
        self.partner = Segment(["🤖 Modellbau-KI", "🛠 Planer"], 0,
                               ["Die Modellbau-KI (Codex-/Claude-Session) baut und ändert Modelle",
                                "Der Planer (Entwicklungs-Session) beantwortet Fragen zum Programm"])
        self.partner.setObjectName("schwebechat_partner")
        self.partner.geaendert.connect(self._partner_gewaehlt)
        k.addWidget(self.partner)
        k.addStretch(1)
        self.b_ganz = knopf("↗", "werkzeug", self._ganzer_chat, ("Ganzer Chat", "Öffnet die Seite „Chat“ mit allen Nachrichten."))
        self.b_ganz.setObjectName("schwebechat_ganz")
        self.b_ganz.setFixedWidth(30)
        k.addWidget(self.b_ganz)
        self.b_min = knopf("–", "werkzeug", lambda: self.oeffnen(False), ("Minimieren", "Der Chat wird zum runden Knopf.", "Esc"))
        self.b_min.setObjectName("schwebechat_min")
        self.b_min.setFixedWidth(30)
        k.addWidget(self.b_min)
        v.addWidget(self.kopf)
        # Gespräch: Auswahl und neu; darunter Art und Hinweis
        z = QHBoxLayout()
        z.setSpacing(6)
        from PySide6.QtWidgets import QComboBox as _CB
        self.gespraeche = _CB()
        self.gespraeche.setObjectName("schwebechat_gespraeche")
        self.gespraeche.setToolTip("Gespräch wählen – jedes Gespräch ist ein eigener Faden, der Verlauf bleibt.")
        self.gespraeche.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.gespraeche.setMinimumWidth(60)
        self.gespraeche.activated.connect(lambda _i: self._gespraech_gewaehlt())
        z.addWidget(self.gespraeche, 1)
        self.b_neu = knopf("＋ Neu", "werkzeug", lambda: self.neues_gespraech(),
                           ("Neues Gespräch", "Fängt einen neuen Faden an. Die alten Gespräche bleiben in der Auswahl."))
        self.b_neu.setObjectName("schwebechat_neu")
        z.addWidget(self.b_neu)
        v.addLayout(z)
        z = QHBoxLayout()
        z.setSpacing(8)
        self.art = Segment(["❓ Frage", "🛠 Umsetzen"], 0,
                           ["Frage/Diskussion: Die KI antwortet nur und baut nichts.",
                            "Umsetzen: Die KI darf bauen bzw. ändern (wie „🛠 so umsetzen“)."])
        self.art.setObjectName("schwebechat_art")
        self.art.geaendert.connect(self._art_gewaehlt)
        z.addWidget(self.art, 0, Qt.AlignTop)
        self.hinweis = label("", "klein", wort=True)
        self.hinweis.setObjectName("schwebechat_hinweis")
        self.hinweis.setMinimumWidth(60)
        self.hinweis.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        z.addWidget(self.hinweis, 1)
        v.addLayout(z)
        # Verlauf + Eingabe (ChatPanel), darüber die Kontext-Chips
        self.panel = ChatPanel(fenster, kontext, kompakt=True)
        self.panel.modus = "gespraech"
        self.panel.gespraech_art = "frage"
        self.panel.anhaenge_fn = lambda: list(self._chips)
        self.panel.eingabe.hat_anhaenge = lambda: bool(self._chips)     # nur Anhänge, ohne Text: darf auch los
        self.panel.gesendet.connect(self._gesendet)
        self.panel.gelesen.connect(lambda: fenster._badges() if hasattr(fenster, "_badges") else None)
        self.panel.eingabe.feld.setPlaceholderText("Frag oder diskutiere … (Enter sendet)")
        self.chipzeile = QWidget()
        self.chipzeile.setObjectName("schwebechat_chips")
        from app.ui.deko import FlowLayout
        self.chip_lay = FlowLayout(self.chipzeile, abstand=4)
        self.chip_lay.setContentsMargins(0, 0, 0, 0)
        self.b_aktuell = knopf("📎 Aktuelles anhängen", "werkzeug", self.aktuelles_anhaengen,
                               ("Aktuelles anhängen", "Hängt an, was gerade auf der Seite gezeigt wird: das Modell bzw. die "
                                                      "Version, den gewählten Auftrag oder das Rezept. Du kannst auch Modelle aus dem "
                                                      "Projektbaum, Auftragskarten, Rezepte, Bilder und Dateien hier hineinziehen."))
        self.b_aktuell.setObjectName("schwebechat_aktuell")
        pl = self.panel.layout()
        pl.insertWidget(pl.indexOf(self.panel.eingabe), self.chipzeile)
        v.addWidget(self.panel, 1)
        self.eckgriff = _Eckgriff(self)
        for w in (self.panel.eingabe, self.panel.eingabe.feld, self.panel.eingabe.feld.viewport()):
            w.installEventFilter(self)                   # Ziehen aufs Eingabefeld: als Kontext-Chip, nicht als Text
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=lambda: self.oeffnen(False),
                  context=Qt.WidgetWithChildrenShortcut)
        self._chips_zeigen()
        kontext.projekt_geaendert.connect(lambda _p: self.chat_wechseln())
        self.chat_wechseln()
        self._offen = False
        self.hide()
        self.knopf.hide()

    # ---------- Gespräche
    def _chat(self) -> str | None:
        return self.kontext.projekt or None

    def _schl(self) -> str:
        return self._chat() or ""

    def _liste(self) -> list[dict]:
        return kern.wert("chat.gespraeche", self._chat(), standard=[]) or []

    def _gespraech_info(self, gid: str | None) -> dict | None:
        return next((g for g in self._liste() if g["id"] == gid), None)

    def chat_wechseln(self):
        """Anderes Projekt (bzw. allgemein): das dort zuletzt gewählte Gespräch, sonst das jüngste, sonst ein neues."""
        self.panel.projekt = self._chat()
        gemerkt = (_merk().get("gespraeche") or {}).get(self._schl())
        liste = self._liste()
        if gemerkt and any(g["id"] == gemerkt for g in liste):
            self._setze_gespraech(gemerkt)
        elif liste:
            self._setze_gespraech(liste[0]["id"])
        else:
            self.neues_gespraech(merken=False)

    def neues_gespraech(self, an: str | None = None, merken: bool = True):
        gid = kern.wert("chat.neue_gespraech_id", standard=None) or ""
        if not gid:
            return
        self._neu_an[gid] = an or (PARTNER[self.partner.index()] if self.partner.index() >= 0 else "modellbau")
        self._art[gid] = "frage"
        self._setze_gespraech(gid, merken=merken)
        self.panel.eingabe.feld.setFocus()

    def _setze_gespraech(self, gid: str, merken: bool = True):
        info = self._gespraech_info(gid)
        an = (info or {}).get("an") or self._neu_an.get(gid) or "modellbau"
        art = self._art.get(gid) or (info or {}).get("art") or "frage"
        self.panel.gespraech = gid
        self.panel.an = "planer" if an == "planer" else None
        self.panel.gespraech_art = art
        self.partner.blockSignals(True)
        self.partner.setze(PARTNER.index(an))
        self.partner.blockSignals(False)
        self.art.blockSignals(True)
        self.art.setze(0 if art == "frage" else 1)
        self.art.blockSignals(False)
        if merken:
            g = dict(_merk().get("gespraeche") or {})
            g[self._schl()] = gid
            _merk_setze(gespraeche=g)
        self._auswahl_fuellen()
        self._hinweis_zeigen()
        self.panel.neu_laden(erzwingen=True)

    def _auswahl_fuellen(self):
        cb = self.gespraeche
        cb.blockSignals(True)
        cb.clear()
        liste = self._liste()
        ids = [g["id"] for g in liste]
        if self.panel.gespraech and self.panel.gespraech not in ids:
            sym = "🛠" if self._neu_an.get(self.panel.gespraech) == "planer" else "🤖"
            cb.addItem(f"✨ Neues Gespräch ({sym})", self.panel.gespraech)
        for g in liste:
            sym = "🛠" if g["an"] == "planer" else "🤖"
            cb.addItem(f"{sym} {g['titel'] or 'Gespräch'}  ({g['n']})", g["id"])
            cb.setItemData(cb.count() - 1, g["titel"], Qt.ToolTipRole)
        i = cb.findData(self.panel.gespraech)
        cb.setCurrentIndex(max(0, i))
        cb.blockSignals(False)

    def _gespraech_gewaehlt(self):
        gid = self.gespraeche.currentData()
        if gid and gid != self.panel.gespraech:
            self._setze_gespraech(gid)

    def _partner_gewaehlt(self, i: int):
        an = PARTNER[i]
        gid = self.panel.gespraech
        if self._gespraech_info(gid) is not None:          # Gespräch hat schon Nachrichten: neues mit dem anderen Partner
            self.neues_gespraech(an)
            self.kontext.meldung.emit("Neues Gespräch mit " + ("dem Planer" if an == "planer" else "der Modellbau-KI") + ".")
            return
        self._neu_an[gid] = an
        self._setze_gespraech(gid)

    def _art_gewaehlt(self, i: int):
        art = "frage" if i == 0 else "umsetzen"
        self._art[self.panel.gespraech] = art
        self.panel.gespraech_art = art
        self._hinweis_zeigen()

    def _gesendet(self, m: dict):
        self._chips = []
        self._chips_zeigen()
        gid = self.panel.gespraech
        self._art.pop(gid, None)                           # ab jetzt zählt die Art aus den Nachrichten
        info = self._gespraech_info(gid)
        if info:
            self.panel.gespraech_art = info.get("art") or self.panel.gespraech_art
        self.art.blockSignals(True)
        self.art.setze(0 if self.panel.gespraech_art == "frage" else 1)
        self.art.blockSignals(False)
        self._auswahl_fuellen()
        self._hinweis_zeigen()

    def _hinweis_zeigen(self):
        planer = self.panel.an == "planer"
        warn = False
        if planer:
            if kern.wert("chat.planer_wird_benachrichtigt", standard=False):
                text = "🛠 Der Planer wird bei jeder neuen Nachricht benachrichtigt."
                tip = "Benachrichtigungsbefehl ist eingerichtet (daten/planer_benachrichtigung.json)."
            else:
                text, warn = "⚠ Planer wird nicht automatisch benachrichtigt", True
                tip = ("Deine Nachricht steht im Chat, aber keine Planer-Session wird geweckt. Der Planer kann einen "
                       "Benachrichtigungsbefehl in der Werkstatt einrichten (programm/doku/PLANER_BENACHRICHTIGUNG.md).")
        else:
            st = kern.wert("ki_verbindung.hoer_status", standard=None) or {}
            from app.ui.chat import HOER_PUNKT
            text = (HOER_PUNKT.get(st.get("stufe"), "") + " " + st.get("text", "")).strip()
            tip = st.get("hinweis", "")
            self.knopf.punkt = st.get("stufe", "")
        if self.panel.gespraech_art == "frage":
            tip = "❓ Frage/Diskussion: es wird nur geantwortet, nichts gebaut. „🛠 so umsetzen“ unter der Antwort ändert das.\n" + tip
        self.hinweis.setText(text)
        self.hinweis.setToolTip(tip)
        if self.hinweis.property("warn") != warn:
            self.hinweis.setProperty("warn", warn)
            self.hinweis.style().unpolish(self.hinweis)
            self.hinweis.style().polish(self.hinweis)

    # ---------- Kontext-Chips
    def chips_dazu(self, chips: list[dict]):
        for c in chips:
            if c not in self._chips:
                self._chips.append(c)
        self._chips = self._chips[:12]
        self._chips_zeigen()

    def aktuelles_anhaengen(self):
        chips = chat_kontext.aktuelles(self.fenster)
        if not chips:
            self.kontext.meldung.emit("Hier gibt es gerade nichts zum Anhängen.")
            return
        self.chips_dazu(chips)
        self.panel.eingabe.feld.setFocus()

    def _chips_zeigen(self):
        lay = self.chip_lay
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget() if it is not None else None
            if w is not None and w is not self.b_aktuell:
                w.hide()
                w.deleteLater()
        for c in self._chips:
            b = knopf(chat_kontext.chip_text(c) + "  ×", "werkzeug", tip="Anhang entfernen")
            b.setObjectName("schwebechat_chip")
            b.clicked.connect(lambda _=False, cc=c: (self._chips.remove(cc), self._chips_zeigen()))
            lay.addWidget(b)
        lay.addWidget(self.b_aktuell)
        self.b_aktuell.show()
        self.chipzeile.updateGeometry()

    def _ziehen_annehmen(self, e) -> bool:
        if chat_kontext.kann(e.mimeData()):
            e.acceptProposedAction()
            self._ziel_zeigen(True)
            return True
        return False

    def _ablegen(self, e):
        self._ziel_zeigen(False)
        chips = chat_kontext.chips_aus_mime(e.mimeData(), self._chat())
        if chips:
            self.chips_dazu(chips)
            e.acceptProposedAction()

    def _ziel_zeigen(self, an: bool):
        if bool(self.property("ziel")) != an:
            self.setProperty("ziel", an)
            self.style().unpolish(self)
            self.style().polish(self)

    def dragEnterEvent(self, e):
        if not self._ziehen_annehmen(e):
            e.ignore()

    def dragMoveEvent(self, e):
        if chat_kontext.kann(e.mimeData()):
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._ziel_zeigen(False)

    def dropEvent(self, e):
        self._ablegen(e)

    def eventFilter(self, obj, e):
        from PySide6.QtCore import QEvent
        t = e.type()
        if t in (QEvent.DragEnter, QEvent.DragMove):
            if chat_kontext.kann(e.mimeData()):
                e.acceptProposedAction()
                self._ziel_zeigen(True)
                return True
        elif t == QEvent.DragLeave:
            self._ziel_zeigen(False)
        elif t == QEvent.Drop and chat_kontext.kann(e.mimeData()):
            self._ablegen(e)
            return True
        elif t == QEvent.KeyPress and e.key() == Qt.Key_Escape:       # Esc im Eingabefeld: minimieren
            self.oeffnen(False)
            return True
        return super().eventFilter(obj, e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.oeffnen(False)
            e.accept()
            return
        super().keyPressEvent(e)

    # ---------- Öffnen / Minimieren
    def ist_offen(self) -> bool:
        """Offen gewählt (auf der Seite „Chat“ selbst ist der schwebende Chat trotzdem ausgeblendet)."""
        return self._offen

    def _auf_chatseite(self) -> bool:
        f = getattr(self.fenster, "aktuelle_ansicht", None)
        return bool(f) and f() == "chat"

    def _sichtbarkeit(self):
        """Fenster oder Knopf zeigen – auf der Seite „Chat“ keins von beiden: dort ist die ganze Seite der Chat, und das
        Fenster läge sonst über ihrem Eingabefeld und „Senden“."""
        seite = self._auf_chatseite()
        self.setVisible(self._offen and not seite)
        self.knopf.setVisible(not self._offen and not seite)

    def oeffnen(self, an: bool, merken: bool = True):
        self._offen = bool(an)
        self._sichtbarkeit()
        if merken:
            _merk_setze(offen=bool(an))
        if an:
            self.platzieren()
            self.raise_()
            self.panel.neu_laden(erzwingen=True)
            self._hinweis_zeigen()
            QTimer.singleShot(0, self.panel.als_gelesen)
            self.panel.eingabe.feld.setFocus()
        else:
            self.knopf_platzieren()
            self.knopf.raise_()
        self.offen_geaendert.emit(bool(an))

    def start(self):
        """Nach dem Aufbau des Hauptfensters: gemerkten Zustand herstellen."""
        self.oeffnen(bool(_merk().get("offen", False)), merken=False)

    def _ganzer_chat(self):
        zeige = getattr(self.fenster, "zeige", None)
        if zeige is None:
            return
        zeige("chat")
        seite = getattr(self.fenster, "seiten", {}).get("chat")
        if seite is not None and hasattr(seite, "zeige_nachricht") and self.panel.verlauf.blasen:
            seite.zeige_nachricht(self._chat(), self.panel.verlauf.blasen[-1].m.get("id"))

    # ---------- Ort und Größe
    def bereich(self) -> QRect:
        """Wo der Chat liegen darf (Koordinaten des Zentral-Widgets): der Seitenbereich ohne seine oberste Zeile."""
        st = getattr(self.fenster, "stapel", None)
        eltern = self.parentWidget()
        if st is None or eltern is None:
            return eltern.rect() if eltern is not None else QRect()
        r = QRect(st.mapTo(eltern, QPoint(0, 0)), st.size())
        return r.adjusted(RAND, FREI_OBEN, -RAND, -RAND)

    def _gemerkte_groesse(self, b: QRect) -> tuple[int, int, int, int]:
        d = _merk()
        try:
            w = int(d.get("breite") or BREITE)
            h = int(d.get("hoehe") or HOEHE)
            rechts = int(d.get("rechts") or 0)
            unten = int(d.get("unten") or 0)
        except (TypeError, ValueError):
            w, h, rechts, unten = BREITE, HOEHE, 0, 0
        w = max(min(MIN_B, b.width()), min(w, b.width()))
        h = max(min(MIN_H, b.height()), min(h, b.height()))
        return w, h, max(0, rechts), max(0, unten)

    def platzieren(self):
        b = self.bereich()
        if b.isEmpty():
            return
        w, h, rechts, unten = self._gemerkte_groesse(b)
        x = min(max(b.left(), b.right() + 1 - rechts - w), b.right() + 1 - w)
        y = min(max(b.top(), b.bottom() + 1 - unten - h), b.bottom() + 1 - h)
        self.setGeometry(max(b.left(), x), max(b.top(), y), w, h)
        self.eckgriff.move(2, 2)
        self.eckgriff.raise_()

    def verschieben(self, pos: QPoint):
        b = self.bereich()
        x = min(max(b.left(), pos.x()), b.right() + 1 - self.width())
        y = min(max(b.top(), pos.y()), b.bottom() + 1 - self.height())
        self.move(x, y)

    def groesse_aendern(self, w: int, h: int, r0: QRect):
        """Größe ändern, untere rechte Ecke (von ``r0``) bleibt; nie aus dem Bereich heraus."""
        b = self.bereich()
        rechts, unten = r0.right(), r0.bottom()
        w = max(MIN_B, min(w, rechts - b.left() + 1))
        h = max(MIN_H, min(h, unten - b.top() + 1))
        self.setGeometry(rechts - w + 1, unten - h + 1, w, h)

    def merken(self):
        b = self.bereich()
        g = self.geometry()
        _merk_setze(breite=g.width(), hoehe=g.height(), rechts=max(0, b.right() - g.right()),
                    unten=max(0, b.bottom() - g.bottom()))

    def knopf_platz(self) -> QPoint:
        """Stelle für den runden Knopf: unten rechts im Seitenbereich, wo keine Knöpfe, Felder oder Auswahllisten der Seite
        liegen – sonst schrittweise weiter nach oben, dann nach links."""
        st = getattr(self.fenster, "stapel", None)
        eltern = self.parentWidget()
        if st is None or eltern is None:
            return QPoint(0, 0)
        b = QRect(st.mapTo(eltern, QPoint(0, 0)), st.size()).adjusted(4, FREI_OBEN, -4, -4)
        hindernisse = []
        seite = st.currentWidget()
        if seite is not None:
            for w in seite.findChildren(QWidget):
                if w.isVisible() and w.width() > 0 and _hindernis(w):
                    hindernisse.append(QRect(w.mapTo(eltern, QPoint(0, 0)), w.size()).adjusted(-4, -4, 4, 4))
        def frei(r):
            return not any(r.intersects(h) for h in hindernisse)
        schritt = 8
        x0, y0 = b.right() + 1 - KNOPF, b.bottom() + 1 - KNOPF
        for dx in range(0, max(1, b.width() // 2), KNOPF // 2):
            for dy in range(0, max(1, b.height() - KNOPF), schritt):
                r = QRect(x0 - dx, y0 - dy, KNOPF, KNOPF)
                if frei(r):
                    return r.topLeft()
        return QPoint(x0, y0)

    def knopf_platzieren(self):
        if self.knopf.isHidden():
            return
        self.knopf.move(self.knopf_platz())
        self.knopf.raise_()

    def neu_ordnen(self):
        """Fenstergröße/Seite gewechselt: Fenster im Bereich halten bzw. Knopf neu setzen."""
        self._sichtbarkeit()
        if self.isHidden() and self.knopf.isHidden():
            return
        if self.ist_offen():
            self.platzieren()
            self.raise_()
        else:
            self.knopf_platzieren()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.eckgriff.move(2, 2)
        self.eckgriff.raise_()

    # ---------- Zeitgeber (Hauptfenster.chat_pruefen)
    def knopf_hoeren(self, stufe: str):
        """Alle 1,5 s: Hör-Punkt am Knopf; der minimierte Knopf weicht Knöpfen aus, die inzwischen auf der Seite stehen."""
        if self.knopf.punkt != stufe:
            self.knopf.punkt = stufe
            self.knopf.update()
        if not self.knopf.isHidden():
            ziel = self.knopf_platz()
            if ziel != self.knopf.pos():
                self.knopf.move(ziel)

    def aktualisieren(self, ungelesen: int = 0):
        self.knopf.zahl = int(ungelesen or 0)
        self.knopf.setToolTip("Chat öffnen" + (f" – {self.knopf.zahl} neu" if self.knopf.zahl else ""))
        self.knopf.update()
        if self.isVisible():
            if not self.gespraeche.view().isVisible():  # nicht unter der offenen Auswahl umbauen
                self._auswahl_fuellen()
            self.panel.neu_laden()
            self._hinweis_zeigen()
