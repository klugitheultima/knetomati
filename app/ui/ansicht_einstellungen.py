"""Seite „⚙ Einstellungen“. Zwei Reiter: „KI-Verbindung“ und „Oberfläche“ (Schriftgröße / Zoom, UI14 – app/zoom.py).

* Status aus dem Herzschlag der MCP-Sitzungen (core/dienste/ki_verbindung.py).
* Einrichten: Befehle für Claude Code und Codex (Pfade ermittelt das Programm selbst) und der Startauftrag
  (Datei frei wählbar, Standard ``<werkstatt>/../planung/modellbau_session.md``; fehlt sie: allgemeines Beispiel).
* „Session starten“ kommt später (nur als ausgegrauter Hinweis).
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout, QPlainTextEdit, QScrollArea,
                               QStackedWidget, QVBoxLayout, QWidget)

from app import kern, merker
from app.theme import FARBEN, GROESSE
from app.ui.bausteine import knopf, label


def _code(text: str, hoehe: int) -> QPlainTextEdit:
    t = QPlainTextEdit(text)
    t.setReadOnly(True)
    t.setFixedHeight(hoehe)
    f = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    f.setPixelSize(GROESSE["klein"])
    f.setStyleStrategy(QFont.PreferNoShaping)          # keine Ligaturen: „--scope“ bleibt zwei Striche
    t.setFont(f)
    t.setLineWrapMode(QPlainTextEdit.WidgetWidth)
    return t


def _karte() -> QFrame:
    f = QFrame()
    f.setProperty("rolle", "karte2")
    f.setObjectName("einst_karte")
    QVBoxLayout(f).setContentsMargins(16, 12, 16, 14)
    f.layout().setSpacing(8)
    return f


class EinstellungenAnsicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(14, 12, 14, 12)
        aussen.setSpacing(10)
        self._kopf = QWidget()
        kl = QHBoxLayout(self._kopf)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.addWidget(label("⚙ Einstellungen", "h1"))
        kl.addStretch(1)
        aussen.addWidget(self._kopf)
        reiter = QHBoxLayout()
        self.reiter_gruppe = QButtonGroup(self)
        self.reiter_gruppe.setExclusive(True)
        self.reiter_knoepfe = {}
        for i, (schl, text) in enumerate((("ki", "🤖 KI-Verbindung"), ("oberflaeche", "🖥 Oberfläche"))):
            b = knopf(text, "werkzeug", checkbar=True)
            b.setObjectName(f"reiter_{schl}")
            b.setChecked(i == 0)
            self.reiter_gruppe.addButton(b, i)
            self.reiter_knoepfe[schl] = b
            reiter.addWidget(b)
        reiter.addStretch(1)
        aussen.addLayout(reiter)
        self.reiter_stapel = QStackedWidget()
        aussen.addWidget(self.reiter_stapel, 1)
        self.reiter_gruppe.idClicked.connect(self.reiter_stapel.setCurrentIndex)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        innen = QWidget()
        v = QVBoxLayout(innen)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(12)
        scroll.setWidget(innen)
        self.reiter_stapel.addWidget(scroll)

        # --- Status
        k = _karte()
        k.layout().addWidget(label("Status", "h3"))
        self.status = label("", "text", wort=True)
        self.status.setObjectName("ki_status_text")
        self.status.setStyleSheet(f"font-size: {GROESSE['gross']}px; font-weight: 700;")
        k.layout().addWidget(self.status)
        self.status_mehr = label("", "dim", wort=True)
        k.layout().addWidget(self.status_mehr)
        v.addWidget(k)

        # --- 1. MCP eintragen
        k = _karte()
        k.layout().addWidget(label("1. Knet-O-MatI als MCP-Server eintragen", "h3"))
        k.layout().addWidget(label("Einmal im Terminal ausführen. Danach hat jede neue KI-Sitzung die Knet-O-MatI-Werkzeuge "
                                   "(Chat, Aufträge, Modelle). Die Pfade hat das Programm selbst ermittelt.", "dim", wort=True))
        self.befehle = kern.wert("ki_verbindung.befehle", standard={}) or {}
        for titel, schl, hoehe in (("Claude Code", "claude", 58), ("Codex", "codex", 58),
                                   ("Codex – oder in ~/.codex/config.toml eintragen", "codex_toml", 112)):
            zeile = QHBoxLayout()
            zeile.addWidget(label(titel, "fett"))
            zeile.addStretch(1)
            b = knopf("📋 Kopieren", "werkzeug", lambda _=False, s=schl, t=titel: self._kopieren(self.befehle.get(s, ""), t))
            b.setObjectName(f"kopieren_{schl}")
            zeile.addWidget(b)
            k.layout().addLayout(zeile)
            feld = _code(self.befehle.get(schl, ""), hoehe)
            feld.setObjectName(f"befehl_{schl}")
            k.layout().addWidget(feld)
        v.addWidget(k)

        # --- 2. Startauftrag
        k = _karte()
        k.layout().addWidget(label("2. Startauftrag für die Modellbau-Sitzung", "h3"))
        k.layout().addWidget(label("Diesen Text als erste Nachricht in eine neue KI-Sitzung geben. Sie meldet sich dann an, "
                                   "liest offene Wünsche im Chat und arbeitet sie ab.", "dim", wort=True))
        zeile = QHBoxLayout()
        self.sa_pfad = label("", "klein", wort=True)
        self.sa_pfad.setObjectName("startauftrag_pfad")
        zeile.addWidget(self.sa_pfad, 1)
        zeile.addWidget(knopf("📂 Andere Datei …", "werkzeug", self._datei_waehlen,
                              ("Startauftrag-Datei wählen", "Eine Markdown- oder Textdatei mit dem Startauftrag.")))
        zeile.addWidget(knopf("↺ Standard", "werkzeug", self._standard, ("Standard", "Wieder die Standard-Datei verwenden.")))
        k.layout().addLayout(zeile)
        self.sa_hinweis = label("", "warn", wort=True)
        self.sa_hinweis.setObjectName("startauftrag_hinweis")
        k.layout().addWidget(self.sa_hinweis)
        self.sa_text = _code("", 220)
        self.sa_text.setObjectName("startauftrag_text")
        k.layout().addWidget(self.sa_text)
        zeile = QHBoxLayout()
        zeile.addStretch(1)
        b = knopf("📋 Startauftrag kopieren", "primaer", lambda: self._kopieren(self.sa_text.toPlainText(), "Startauftrag"))
        b.setObjectName("kopieren_startauftrag")
        zeile.addWidget(b)
        k.layout().addLayout(zeile)
        v.addWidget(k)

        # --- 3. Session starten (kommt später)
        k = _karte()
        k.layout().addWidget(label("3. Sitzung starten", "h3"))
        b = knopf("▶ Session starten – kommt später", "werkzeug")
        b.setEnabled(False)
        b.setObjectName("session_starten")
        k.layout().addWidget(b, 0, Qt.AlignLeft)
        k.layout().addWidget(label("Bis dahin: Terminal öffnen, „claude“ bzw. „codex“ starten und den Startauftrag einfügen.",
                                   "dim", wort=True))
        v.addWidget(k)
        v.addStretch(1)
        self.reiter_stapel.addWidget(self._oberflaeche_bauen())

        self._timer = QTimer(self)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(self.status_neu)
        self.startauftrag_laden()
        self.status_neu()

    # ---------- Oberfläche: Schriftgröße / Zoom (UI14)
    def _oberflaeche_bauen(self) -> QWidget:
        from app import zoom
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        innen = QWidget()
        v = QVBoxLayout(innen)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(12)
        scroll.setWidget(innen)
        k = _karte()
        k.setMaximumWidth(900)
        k.layout().addWidget(label("Schriftgröße / Zoom", "h3"))
        k.layout().addWidget(label("Macht die ganze Oberfläche größer oder kleiner – Schriften, Abstände, Symbole und Bilder. "
                                   "„Automatisch“ richtet sich nach deinem Bildschirm. Tastenkürzel überall: Strg+Plus, "
                                   "Strg+Minus, Strg+0 (automatisch).", "dim", wort=True))
        zeile = QHBoxLayout()
        zeile.setSpacing(8)
        self.zoom_wahl = QComboBox()
        self.zoom_wahl.setObjectName("zoom_wahl")
        self.zoom_wahl.addItem("Automatisch", zoom.AUTO)
        for st in zoom.STUFEN:
            self.zoom_wahl.addItem(f"{st} %", st)
        self.zoom_wahl.setMinimumWidth(200)
        self.zoom_wahl.activated.connect(self._zoom_gewaehlt)
        zeile.addWidget(self.zoom_wahl)
        b = knopf("−", "werkzeug", lambda: self.fenster.zoom_schritt(-1), ("Kleiner", "Eine Stufe kleiner.", "Strg+Minus"))
        b.setObjectName("zoom_minus")
        zeile.addWidget(b)
        b = knopf("+", "werkzeug", lambda: self.fenster.zoom_schritt(1), ("Größer", "Eine Stufe größer.", "Strg+Plus"))
        b.setObjectName("zoom_plus")
        zeile.addWidget(b)
        zeile.addStretch(1)
        k.layout().addLayout(zeile)
        self.zoom_info = label("", "dim", wort=True)
        self.zoom_info.setObjectName("zoom_info")
        k.layout().addWidget(self.zoom_info)
        self.zoom_status = label("", "text", wort=True)
        self.zoom_status.setObjectName("zoom_status")
        k.layout().addWidget(self.zoom_status)
        zeile = QHBoxLayout()
        self.b_neustart = knopf("↻ Jetzt neu starten", "primaer", lambda: self.fenster.neu_starten(),
                                ("Neu starten", "Beendet Knet-O-MatI und startet es gleich wieder – dann passt alles zur "
                                                "neuen Größe. Läuft noch etwas, wirst du vorher gefragt."))
        self.b_neustart.setObjectName("zoom_neustart")
        zeile.addWidget(self.b_neustart)
        zeile.addStretch(1)
        k.layout().addLayout(zeile)
        v.addWidget(k)
        v.addStretch(1)
        self.zoom_anzeigen()
        return scroll

    def _zoom_gewaehlt(self, _i=None):
        from app import zoom
        zoom.setzen(self.zoom_wahl.currentData())
        if hasattr(self.fenster, "zoom_geaendert"):
            self.fenster.zoom_geaendert()
        else:
            zoom.live_anwenden()
            self.zoom_anzeigen()

    def zoom_anzeigen(self):
        """Auswahl, Empfehlung und Neustart-Hinweis passend zur gespeicherten Einstellung zeigen."""
        from app import zoom
        e = zoom.einstellung()
        self.zoom_wahl.setItemText(0, f"Automatisch ({zoom.auto_wert()} %)")
        i = self.zoom_wahl.findData(e)
        self.zoom_wahl.setCurrentIndex(max(0, i))
        b = zoom.bildschirm()
        if b:
            self.zoom_info.setText(f"Dein Bildschirm: {b['breite']} × {b.get('hoehe', '?')} Pixel nutzbar – "
                                   f"empfohlen: {zoom.auto_wert()} %.")
        else:
            self.zoom_info.setText(f"Bildschirm noch nicht gemessen – automatisch: {zoom.auto_wert()} %.")
        self.zoom_status.setText(zoom.text_status())
        self.b_neustart.setVisible(zoom.gewuenscht() != zoom.angewandt())

    def meldungs_zeile(self):
        """Kurzmeldungen („… kopiert“) erscheinen in der Titelzeile."""
        return self._kopf, self._kopf.rect()

    # ---------- Status
    def status_neu(self):
        st = kern.wert("ki_verbindung.status", standard=None) or {"text": "Status nicht lesbar", "weitere": 0}
        self.status.setText(st["text"])
        self.status.setStyleSheet(f"font-size: {GROESSE['gross']}px; font-weight: 700; "
                                  f"color: {FARBEN['ok'] if st.get('verbunden') else FARBEN['dim']};")
        mehr = []
        if st.get("weitere"):
            mehr.append(f"Dazu {st['weitere']} weitere KI-Sitzung(en) mit Knet-O-MatI-Werkzeugen, die sich nicht als "
                        "Modellbau-KI angemeldet haben.")
        if not st.get("verbunden"):
            mehr.append("Deine Nachrichten und Wünsche bleiben im Chat liegen, bis eine KI sich anmeldet (ki_anmelden) "
                        "und sie mit chat_offen abholt.")
        self.status_mehr.setText(" ".join(mehr))
        self.status_mehr.setVisible(bool(mehr))
        return st

    # ---------- Startauftrag
    def startauftrag_laden(self):
        pfad = merker.wert("startauftrag_pfad", "") or None
        sa = kern.wert("ki_verbindung.startauftrag", pfad, standard=None) or {"text": "", "pfad": "", "da": False, "hinweis": ""}
        self.sa_pfad.setText(f"Datei: {sa['pfad']}")
        self.sa_hinweis.setText(sa["hinweis"])
        self.sa_hinweis.setVisible(not sa["da"])
        self.sa_text.setPlainText(sa["text"])
        return sa

    def _datei_waehlen(self):
        alt = merker.wert("startauftrag_pfad", "") or ""
        start = str(Path(alt).parent) if alt else str(Path.home())
        p, _ = QFileDialog.getOpenFileName(self, "Startauftrag wählen", start, "Text (*.md *.txt);;Alle Dateien (*)")
        if p:
            merker.setze("startauftrag_pfad", p)
            self.startauftrag_laden()

    def _standard(self):
        merker.setze("startauftrag_pfad", "")
        self.startauftrag_laden()

    def _kopieren(self, text: str, was: str):
        QGuiApplication.clipboard().setText(text)
        self.kontext.meldung.emit(f"{was} kopiert – im Terminal mit Strg+Umschalt+V einfügen.")

    def showEvent(self, e):
        super().showEvent(e)
        self.startauftrag_laden()
        self.status_neu()
        self._timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._timer.stop()
