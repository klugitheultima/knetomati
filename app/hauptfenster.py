"""Hauptfenster von Knet-O-MatI – Aufbau wie planung/entwurf/oberflaeche.html."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QProgressBar,
                               QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from app import hintergrund, kern, protokoll, schnellstart
from app.kontext import Kontext
from app.theme import FARBEN
from app.ui.ansicht_3d import Ansicht3DSeite
from app.ui.ansicht_abnahme import AbnahmeAnsicht
from app.ui.entscheidung import wartende_versionen
from app.ui.ansicht_auftraege import AuftraegeAnsicht
from app.ui.ansicht_projekt import ProjektAnsicht
from app.ui.ansicht_sonstige import BibliothekAnsicht, ChatAnsicht, WissenAnsicht
from app.ui.ansicht_werkstatt import WerkstattAnsicht
from app.ui.bausteine import Pille, Schalter, knopf, label
from app.ui.deko import (CYAN, Flaeche, LogoWidget, MeshHintergrund, ORANGE, alpha, glow, male_icon, organisch)
from app.ui.dialoge import FeedbackDialog, ImportDialog
from app.ui.jobanzeige import AKTIV, job_titel
from app.ui.projektbaum import Projektbaum

ANSICHTEN = [("auftraege", "📋", "Aufträge"), ("werkstatt", "🖐️", "Werkstatt"), ("ansicht", "🧊", "3D-Ansicht"),
             ("abnahme", "✅", "Entscheiden"), ("projekt", "📁", "Projekt &\nDateien"), ("bibliothek", "📦", "Bibliothek"),
             ("wissen", "🧠", "Wissen"), ("chat", "💭", "Chat\nspäter")]


MIN_BREITE = 1184          # Navigation 84 + Seiteninhalt mind. 1064 + Ränder; Projektbaum klappt darunter von selbst zu
BAUM_AB = 1500


class NavKnopf(QToolButton):
    """Seitenleisten-Knopf: Symbol, Text, optional Zähler-Plakette."""

    def __init__(self, schluessel, symbol, text, spaeter=False):
        super().__init__()
        self.schluessel, self.symbol, self.titel = schluessel, symbol, text
        self.zahl = 0
        self.spaeter = spaeter
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedSize(80, 70)
        self.setObjectName("nav_" + schluessel)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        return QSize(80, 70)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        an = self.isChecked()
        hover = self.underMouse() and not an
        if an or hover:
            pill = organisch(QRectF(self.rect()).adjusted(6, 2, -6, -2), 20, 8, 20, 8)
            g = QLinearGradient(0, 0, self.width(), self.height())
            if an:
                g.setColorAt(0, alpha(ORANGE, 0.26))
                g.setColorAt(1, alpha("#ff2bd6", 0.10))
            else:
                g.setColorAt(0, alpha(CYAN, 0.12))
                g.setColorAt(1, alpha(CYAN, 0.03))
            p.fillPath(pill, g)
            p.setPen(QPen(alpha(ORANGE if an else CYAN, 0.55 if an else 0.35), 1))
            p.drawPath(pill)
        if an:                                              # Leuchtpunkt am aktiven Eintrag
            c = QPointF(7, self.height() / 2)
            rg = QRadialGradient(c, 13)
            rg.setColorAt(0, alpha(ORANGE, 0.85))
            rg.setColorAt(0.35, alpha(ORANGE, 0.35))
            rg.setColorAt(1, alpha(ORANGE, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(rg)
            p.drawEllipse(c, 13, 13)
            p.setBrush(QColor("#ffd9b0"))
            p.drawEllipse(c, 2.6, 2.6)
        p.setOpacity(0.45 if self.spaeter else 1.0)
        farbe = QColor("#ffb066") if an else (CYAN if hover else QColor("#b9b4e8"))
        male_icon(p, self.schluessel, QPointF(self.width() / 2, 22), 21, farbe, leuchten=an)
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setBold(an)
        p.setFont(f)
        p.setPen(QColor("#ffffff") if an else QColor(FARBEN["dim"]))
        p.drawText(0, 38, self.width(), 32, Qt.AlignHCenter | Qt.AlignTop, self.titel)
        if self.zahl:
            p.setOpacity(1)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(FARBEN["accent"]))
            p.drawRoundedRect(self.width() - 29, 3, 21, 16, 8, 8)
            p.setPen(QColor(FARBEN["auf_akzent"]))
            f.setBold(True)
            f.setPixelSize(10)
            p.setFont(f)
            p.drawText(self.width() - 29, 3, 21, 16, Qt.AlignCenter, str(self.zahl))


class _Bruecke(QObject):
    """Holt Ereignisse aus fremden Threads sicher ins GUI (queued Signal)."""
    ereignis = Signal(dict)


class _Erklaerungen(QObject):
    """Unterdrückt Erklär-Tooltips, wenn der Schalter „Erklärungen“ aus ist."""

    def __init__(self, fenster):
        super().__init__(fenster)
        self.an = False  # Erklärungen aus

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.ToolTip and not self.an and isinstance(obj, QWidget) and obj.property("erklaerung"):
            return True
        return False


_FILTER: _Erklaerungen | None = None


def hilfe(widget: QWidget, text: str):
    """Erklär-Tooltip, der nur bei eingeschaltetem „Erklärungen“-Schalter erscheint."""
    global _FILTER
    if _FILTER is None:
        _FILTER = _Erklaerungen(None)
    widget.setToolTip(text)
    widget.setProperty("erklaerung", True)
    widget.installEventFilter(_FILTER)


class Hauptfenster(QMainWindow):
    def __init__(self, warteschlange_fabrik=None, autostart=True):
        """warteschlange_fabrik(beobachter) -> Warteschlange; None = echte aus core.motoren (falls vorhanden)."""
        super().__init__()
        self.setWindowTitle("Knet-O-MatI")
        self.resize(1600, 950)
        self.setMinimumWidth(MIN_BREITE)      # fest, damit Projektbaum und Kopfleiste das Fenster nicht aufspannen (sie passen sich an)
        self.kontext = Kontext()
        self.hg = hintergrund.Hintergrund(self)
        self._bruecke = _Bruecke()
        self._bruecke.ereignis.connect(self._job_ereignis)
        self._status_laeuft = False
        self.setAcceptDrops(True)
        self._baue()
        self.kontext.meldung.connect(self._meldung)
        self.kontext.gehe_zu.connect(self.zeige)
        self.kontext.auswahl_geaendert.connect(self._badges)
        self.kontext.daten_geaendert.connect(self._badges)
        self.kontext.projekt_geaendert.connect(lambda p: self._combo_setze(p))
        self._warteschlange_starten(warteschlange_fabrik)
        self._projekte_laden(erste=True)
        scr = QApplication.primaryScreen()
        if scr is not None and scr.availableGeometry().width() < 1500:          # kleiner Bildschirm: Baum zunächst eingeklappt
            self._baum_auto_zu = True
            self.baum.hide()
            self.b_baum.setChecked(False)
        self._timer_abholen = QTimer(self)
        self._timer_abholen.setInterval(5000)
        self._timer_abholen.timeout.connect(self._abholen)
        self._timer_status = QTimer(self)
        self._timer_status.setInterval(5000)
        self._timer_status.timeout.connect(self.status_holen)
        if autostart:
            self._timer_abholen.start()
            self._timer_status.start()
            QTimer.singleShot(300, self.status_holen)
            from app.ui import diktat_knopf
            QTimer.singleShot(8000, diktat_knopf.vorladen)   # Whisper vorab laden (CPU)

    # ---------- Aufbau ----------
    def _baue(self):
        wurzel = MeshHintergrund()
        wurzel.setObjectName("wurzel")
        self.hintergrundnetz = wurzel
        self.setCentralWidget(wurzel)
        senkrecht = QVBoxLayout(wurzel)
        senkrecht.setContentsMargins(12, 10, 12, 10)
        senkrecht.setSpacing(10)

        # Kopfzeile
        kopf = Flaeche("kopf")
        kopf.setObjectName("kopfzeile")
        h = QHBoxLayout(kopf)
        h.setContentsMargins(22, 6, 26, 6)
        h.setSpacing(14)
        h.addWidget(LogoWidget())
        self.combo = QComboBox()
        self.combo.setToolTip("Aktives Projekt")
        self.combo.setPlaceholderText("Noch kein Projekt")
        self.combo.setMinimumWidth(170)
        self.combo.activated.connect(self._combo_gewaehlt)
        self.b_baum = knopf("☰", checkbar=True, klick=self._baum_knopf, tip="Projektbaum ein- oder ausblenden")
        self.b_baum.setObjectName("baum_toggle")
        self.b_baum.setChecked(True)
        h.insertWidget(1, self.b_baum)
        h.addWidget(self.combo)
        h.addStretch(1)
        self.pille_gpu = Pille("GPU: Status wird gelesen …", "dim")
        self._gpu_farbe = "dim"
        hilfe(self.pille_gpu, "GPU-Exklusivbetrieb: zeigt, wer die Grafikkarte gerade belegt. Läuft ein Spiel/Godot, wird KI-Arbeit angehalten statt abzustürzen.")
        self.pille_mcp = Pille("Gesteuert von: niemand (MCP bereit)", "blue")
        hilfe(self.pille_mcp, "Welche KI-Session gerade per MCP verbunden ist. (Im Prototyp noch ohne Live-Anzeige.)")
        self.nacht = Schalter("Nachtbetrieb")
        hilfe(self.nacht, "Arbeitet alle freigegebenen Aufträge ab und schaltet danach den Rechner aus – kommt später, im Prototyp ohne Wirkung.")
        self.b_feedback = knopf("💬 Feedback", klick=self.feedback)
        self.erkl = Schalter("Erklärungen")
        self.erkl.toggled.connect(lambda an: setattr(_FILTER, "an", an))
        for w in (self.pille_gpu, self.pille_mcp, self.nacht, self.b_feedback, self.erkl):
            h.addWidget(w)
        senkrecht.addWidget(kopf)
        # Die Kopfleiste darf das Fenster nicht aufspannen: sie passt ihren Inhalt selbst an die Breite an (_kopf_anpassen)
        kopf.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._kopf = kopf
        self._kopf_stufe = 0
        self._gpu_texte = ("GPU: Status wird gelesen …", "GPU …")

        # Hauptteil
        mitte = QHBoxLayout()
        mitte.setSpacing(10)
        senkrecht.addLayout(mitte, 1)
        nav = Flaeche("kapsel")                       # schwebende Kapsel
        nav.setObjectName("navigation")
        nav.setFixedWidth(84)
        nl = QVBoxLayout(nav)
        nl.setContentsMargins(2, 14, 2, 14)
        nl.setSpacing(2)
        self.nav = {}
        for key, sym, text in ANSICHTEN:
            b = NavKnopf(key, sym, text, spaeter=(key == "chat"))
            b.clicked.connect(lambda _=False, k=key: self.zeige(k))
            nl.addWidget(b)
            self.nav[key] = b
        nl.addStretch(1)
        mitte.addWidget(nav, 0, Qt.AlignTop)
        self.baum = Projektbaum(self.kontext)
        self.baum.dateien.connect(lambda p: self.importieren(p, self.kontext.bereich, self.kontext.modell))
        self.baum.modell_geklickt.connect(self._baum_modell)
        self.baum.modell_doppelt.connect(self._baum_doppelt)
        mitte.addWidget(self.baum)
        self.stapel = QStackedWidget()
        self.seiten = {
            "auftraege": AuftraegeAnsicht(self, self.kontext), "werkstatt": WerkstattAnsicht(self, self.kontext),
            "ansicht": Ansicht3DSeite(self, self.kontext), "abnahme": AbnahmeAnsicht(self, self.kontext),
            "projekt": ProjektAnsicht(self, self.kontext), "bibliothek": BibliothekAnsicht(self, self.kontext),
            "wissen": WissenAnsicht(self, self.kontext), "chat": ChatAnsicht(self, self.kontext)}
        for k, w in self.seiten.items():
            self.stapel.addWidget(w)
        self.seiten["auftraege"].ergebnis_ansehen.connect(self._ergebnis_ansehen)
        mitte.addWidget(self.stapel, 1)

        # Fußzeile
        fuss = Flaeche("fuss")
        fuss.setObjectName("fusszeile")
        f = QHBoxLayout(fuss)
        f.setContentsMargins(24, 7, 24, 7)
        f.setSpacing(14)
        t = label("Warteschlange", "fett")
        f.addWidget(t)
        self.f_job = label("nichts in Arbeit", "mono")
        f.addWidget(self.f_job)
        self.f_balken = QProgressBar()
        self.f_balken.setRange(0, 1000)
        self.f_balken.setFixedWidth(180)
        self.f_balken.hide()
        glow(self.f_balken, "#ff2bd6", 14, 0.7)
        f.addWidget(self.f_balken)
        self.f_danach = label("", "dim")
        f.addWidget(self.f_danach)
        f.addStretch(1)
        self.f_meldung = label("", "warn")
        f.addWidget(self.f_meldung)
        self.f_system = label("", "dim")
        f.addWidget(self.f_system)
        senkrecht.addWidget(fuss)
        self._meldung_timer = QTimer(self)
        self._meldung_timer.setSingleShot(True)
        self._meldung_timer.timeout.connect(lambda: self.f_meldung.setText(""))

    # ---------- Platz sparen ----------
    def _baum_knopf(self, an: bool):
        self._baum_manuell = True
        self.baum.setVisible(an)
        if an and self.width() < BAUM_AB - 60:           # sonst wird der Seiteninhalt zusammengedrückt: Fenster passend verbreitern
            scr = self.screen().availableGeometry().width() if self.screen() else 1920
            self.resize(min(BAUM_AB - 60, scr), self.height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = e.size().width()
        if not hasattr(self, "pille_mcp"):
            return
        if not getattr(self, "_baum_manuell", False):             # schmal: Projektbaum automatisch einklappen
            sichtbar = w >= BAUM_AB
            self.baum.setVisible(sichtbar)
            self.b_baum.setChecked(sichtbar)
        self._kopf_anpassen(w - 24)

    # Stufen der Kopfleiste von „alles“ bis „nur Symbole“; es wird die kleinste Stufe gewählt, bei der alles hineinpasst
    KOPF_STUFEN = 5

    def _kopf_stufe_setzen(self, stufe: int):
        self.pille_mcp.setVisible(stufe < 1)
        self.nacht.setVisible(stufe < 2)
        self.b_feedback.setText("💬" if stufe >= 3 else "💬 Feedback")
        self.b_feedback.setToolTip("Feedback geben" if stufe >= 3 else "")
        self.pille_gpu.setze(self._gpu_texte[1 if stufe >= 4 else 0], self._gpu_farbe)
        self.combo.setMinimumWidth(170 if stufe < 5 else 110)
        self._kopf.layout().invalidate()
        self._kopf.layout().activate()

    def _kopf_anpassen(self, breite: int | None = None):
        """Wählt die Kopfleisten-Stufe nach der Fensterbreite: erst Nebensächliches weg, dann Texte kürzen."""
        if not hasattr(self, "_kopf"):
            return
        lay = self._kopf.layout()
        breite = self._kopf.width() if breite is None else breite
        for stufe in range(self.KOPF_STUFEN + 1):
            self._kopf_stufe_setzen(stufe)
            if lay.minimumSize().width() <= breite or stufe == self.KOPF_STUFEN:
                break
        self._kopf_stufe = stufe

    def _gpu_setzen(self, lang: str, kurz: str, farbe: str):
        self._gpu_texte = (lang, kurz)
        self._gpu_farbe = farbe
        self.pille_gpu.setze(kurz if self._kopf_stufe >= 4 else lang, farbe)
        self._kopf_anpassen()

    # ---------- Warteschlange ----------
    def _warteschlange_starten(self, fabrik):
        beob = lambda e: self._bruecke.ereignis.emit(e)    # kann aus jedem Thread kommen
        try:
            if fabrik is not None:
                ws = fabrik(beob)
            else:
                from core.motoren.warteschlange import Warteschlange
                ws = Warteschlange(kern.werkstatt(), beob)
            self.kontext.warteschlange = ws
            for j in ws.liste():
                self.kontext.jobs[j["id"]] = j
        except Exception as e:  # noqa: BLE001
            self.kontext.warteschlange = None
            protokoll.log(f"Warteschlange nicht verfügbar: {e}")
            self._meldung("Hinweis: Die Warteschlange ist noch nicht verfügbar – Kneten geht erst, wenn der Kern-Baustein da ist.")

    def _job_ereignis(self, e: dict):
        job = e.get("job")
        if not job:
            return
        vorher = self.kontext.jobs.get(job["id"], {}).get("status")
        self.kontext.jobs[job["id"]] = job
        self._fusszeile()
        self.kontext.job_ereignis.emit(e)
        if job["status"] in ("fertig", "fehler", "abgebrochen") and vorher != job["status"]:
            self.kontext.aktualisieren()
            d = job.get("daten", {})
            if job["status"] == "fertig" and job["art"] == "kneten":
                self._meldung(f"Fertig: {job_titel(job)}")
                key = (d.get("projekt"), d.get("modell"))
                if key in self.kontext.schnell_modelle:
                    self.kontext.schnell_modelle.discard(key)
                    n = (job.get("ergebnis") or {}).get("version")
                    self.kontext.setze_projekt(d["projekt"])
                    self.kontext.waehle(d["bereich"], d["modell"], n)
                    self.zeige("ansicht")
            elif job["status"] == "fehler":
                self._meldung(f"Fehler: {job.get('meldung', '')}")

    def _fusszeile(self):
        jobs = [j for j in self.kontext.jobs.values() if j.get("status") in AKTIV]
        laeuft = [j for j in jobs if j["status"] != "wartend"] or jobs
        if laeuft:
            j = laeuft[0]
            self.f_job.setText(f"▶ {job_titel(j)} – {j.get('meldung', '')}")
            self.f_balken.setValue(int(float(j.get("anteil", 0)) * 1000))
            self.f_balken.show()
            rest = [x for x in jobs if x is not j]
            self.f_danach.setText("dann: " + " · ".join(job_titel(x) for x in rest[:3]) if rest else "")
        else:
            self.f_job.setText("nichts in Arbeit")
            self.f_balken.hide()
            self.f_danach.setText("")
        self._puls(bool(laeuft))

    def _puls(self, an: bool):
        """Lässt die „Kneten!“-Knöpfe orange pulsieren, solange ein Auftrag läuft."""
        w = self.seiten.get("werkstatt")
        for b in (getattr(getattr(w, "schnell", None), "kneten", None), getattr(getattr(w, "werkbank", None), "b_kneten", None)):
            g = getattr(b, "_glow", None)
            if g is not None:
                g.puls(an)

    # ---------- Status (GPU & Co) ----------
    def status_holen(self):
        if self._status_laeuft:
            return
        self._status_laeuft = True

        def lesen():
            st = {"gpu": kern.wert("gpu.status", standard={"verfuegbar": False})}
            ws = self.kontext.warteschlange
            comfy = getattr(ws, "comfy", None)
            try:
                st["comfy"] = bool(comfy.laeuft()) if comfy else False
            except Exception:
                st["comfy"] = False
            st["blender"] = bool(kern.wert("pfade.blender_bin", standard=""))
            try:
                st["frei_gb"] = shutil.disk_usage(kern.werkstatt() if kern.werkstatt().exists() else Path.home()).free / 1e9
            except OSError:
                st["frei_gb"] = 0
            return st

        def fertig(ok, st):
            self._status_laeuft = False
            if not ok:
                return
            g = st["gpu"]
            if g.get("verfuegbar") is False:
                self._gpu_setzen("GPU: nicht erkannt", "GPU ?", "warn")
            else:
                gg, bb = g.get("gesamt_mb", 0) / 1024, g.get("belegt_mb", 0) / 1024
                lauf = any(j.get("status") == "laeuft" and j.get("art") == "kneten" for j in self.kontext.jobs.values())
                text = "KI arbeitet" if lauf else ("frei" if g.get("frei", True) else "belegt")
                self._gpu_setzen(f"GPU: {text} · {bb:.1f} / {gg:.0f} GB".replace(".", ","), f"GPU {text}",
                                 "ok" if g.get("frei", True) or lauf else "warn")
            self.f_system.setText(f"ComfyUI {'● lokal' if st['comfy'] else '○ aus'} · Blender {'●' if st['blender'] else '○ fehlt'} · "
                                  f"{st['frei_gb']:.0f} GB frei".replace(".", ","))
            self.kontext.status = g
            self.kontext.status_neu.emit(g)
        self.hg.starte(lesen, fertig=fertig)

    def _abholen(self):
        try:
            schnellstart.abholen(self.kontext)
        except Exception as e:  # noqa: BLE001
            protokoll.log(f"Abholen: {e}")

    # ---------- Navigation ----------
    def zeige(self, key: str):
        w = self.seiten.get(key)
        if w is None:
            return
        self.stapel.setCurrentWidget(w)
        self.nav[key].setChecked(True)
        protokoll.log(f"Ansicht: {key}")

    def aktuelle_ansicht(self) -> str:
        for k, w in self.seiten.items():
            if w is self.stapel.currentWidget():
                return k
        return ""

    def _ergebnis_ansehen(self, bereich, modell):
        vs = [m for b in self.kontext.baum()["bereiche"] if b["id"] == bereich for m in b["modelle"] if m["id"] == modell]
        n = (vs[0].get("versionen") or [None])[-1] if vs else None
        self.kontext.waehle(bereich, modell, n)
        self.zeige("ansicht")

    def _baum_modell(self, bereich, modell, version):
        """Baum-Klick auf ein Modell: In „Entscheiden“ wählt er es in der Übersicht aus und zeigt die Vorschau (andere Seiten bleiben, wie sie sind)."""
        if self.aktuelle_ansicht() == "abnahme":
            self.seiten["abnahme"].waehle(bereich, modell)

    def _baum_doppelt(self, bereich, modell, version):
        """Baum-Doppelklick in „Entscheiden“: das Modell in 3D öffnen."""
        if self.aktuelle_ansicht() == "abnahme" and version is not None:
            self.seiten["abnahme"].waehle(bereich, modell)
            self.kontext.waehle(bereich, modell, version)
            self.zeige("ansicht")

    def _badges(self):
        k = self.kontext
        a = kern.wert("auftraege.liste", k.projekt, standard=[]) if k.projekt else []
        self.nav["auftraege"].zahl = sum(1 for x in a if x.get("status") in ("eingang", "freigegeben", "zurueck"))
        self.nav["abnahme"].zahl = len(wartende_versionen(k))
        for b in self.nav.values():
            b.update()

    # ---------- Projekte ----------
    def _projekte_laden(self, erste=False):
        projekte = kern.wert("projekte.liste", standard=[])
        self.combo.blockSignals(True)
        self.combo.clear()
        for p in projekte:
            self.combo.addItem(f"{p['name']} ({p['engine']})", p["id"])
        self.combo.addItem("+ Neues Projekt …", "+neu")
        self.combo.blockSignals(False)
        if erste:
            if projekte:
                self.kontext.setze_projekt(projekte[0]["id"])
            self.zeige("werkstatt")      # Startansicht: Werkstatt (bei leerem Programm der Schnellstart)
        self._combo_setze(self.kontext.projekt)
        self._badges()

    def _combo_setze(self, pid):
        if pid and self.combo.findData(pid) < 0 and not getattr(self, "_neu_laden", False):
            self._neu_laden = True          # Projekt neu angelegt: Liste einmal neu lesen
            try:
                self._projekte_laden()
            finally:
                self._neu_laden = False
            return
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(self.combo.findData(pid) if pid else -1)
        self.combo.blockSignals(False)

    def _combo_gewaehlt(self, i):
        d = self.combo.itemData(i)
        if d == "+neu":
            self.zeige("projekt")
            self._combo_setze(self.kontext.projekt)
            self.seiten["projekt"].n_name.setFocus()
        else:
            self.kontext.setze_projekt(d)
            self.kontext.aktualisieren()

    def aktualisiere_projektliste(self):
        self._projekte_laden()

    # ---------- Dialoge ----------
    def importieren(self, pfade, bereich="", modell=""):
        if not pfade:
            return
        dlg = ImportDialog(self, self.kontext, [str(p) for p in pfade], bereich, modell)
        dlg.exec()
        self._projekte_laden()

    def feedback(self):
        FeedbackDialog(self, self.kontext).exec()

    def _meldung(self, text: str):
        self.f_meldung.setText(text)
        self._meldung_timer.start(12000)
        protokoll.log(text)

    # ---------- Ziehen auf das ganze Fenster ----------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        pf = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if pf:
            self.importieren(pf, self.kontext.bereich, self.kontext.modell)

    def closeEvent(self, e):
        for t in (self._timer_abholen, self._timer_status):
            t.stop()
        ws = self.kontext.warteschlange
        if ws is not None and hasattr(ws, "beenden"):
            try:
                ws.beenden()
            except Exception:
                pass
        super().closeEvent(e)
