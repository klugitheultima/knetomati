"""Clip-Leiste direkt unter der 3D-Bühne (UI13): Zustände und Bewegungen eines Modells sofort sichtbar und abspielbar.

Links die Zustände (Ruhe, „Oeffnen – Ende“, ausgeklappt …, aus core/dienste/zustaende.py), rechts der Spieler:
Clip-Name, Abspielen/Pause, Zeitregler und Schleife. Die Leiste erscheint nur bei Modellen mit Clips oder Gelenken.

Gleiche Logik wie im Prüfstand: Clips laufen über dieselben Viewer-Befehle (``viewer.clipSpielen/clipPause/clipZeit/
clipSchleife/clipStopp`` in web/bewegung.js), die auch das Bewegungspanel des Prüfstands benutzt – beide zeigen also
denselben Stand (Signal ``clip_stand``). Gelenk-Zustände ohne Clip (nur ``knetomati.beweglich``) fährt die Leiste über
``viewer.zustandAnteil`` (web/zustaende.js) zwischen Ruhe und Zustand. Nur im Vergleich (zwei Modelle) spielt sie über
``viewer.zustandAbspielen``, weil nur das beide Seiten bewegt; Regler und Schleife ruhen dann.

AU4: Töne am Clip – „🔊“ hinter der Clip-Auswahl (``ton_knoepfe``), „🔊“ an Clips mit Ton in der Auswahl
(``ton_markieren``) und ▼-Marken auf dem Zeitregler (``ton_marken``); Logik und Wiedergabe in app/ui/clip_ton.py.
"""
from __future__ import annotations

import re
import time

from PySide6.QtCore import QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPolygonF
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QSizePolicy, QSlider, QStyle, QStyleOptionSlider, QVBoxLayout, QWidget

from app.theme import FARBEN, GROESSE
from app.ui.bausteine import knopf, label
from app.ui.hovercard import karte
from app.ui.listenwahl import ListenWahl, schoen, viele

GELENK_DAUER = 1.4            # s: so lange fährt ein Gelenk-Zustand ohne Clip von Ruhe in den Zustand
ZWEI_ZEILEN_UNTER = 700       # px: schmaler als das, steht der Spieler in einer zweiten Zeile


def _sek(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


class _Regler(QSlider):
    """Zeitregler mit kleinen Marken (AU4): wo im Clip ein Ton erklingt (▼ über der Rille)."""

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.marken: list[float] = []          # Anteile 0 … 1

    def setze_marken(self, anteile: list[float]):
        neu = [max(0.0, min(1.0, float(a))) for a in anteile]
        if neu != self.marken:
            self.marken = neu
            self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.marken:
            return
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        rille = self.style().subControlRect(QStyle.CC_Slider, opt, QStyle.SC_SliderGroove, self)
        griff = self.style().subControlRect(QStyle.CC_Slider, opt, QStyle.SC_SliderHandle, self)
        x0, breite = rille.x() + griff.width() / 2, max(1, rille.width() - griff.width())
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(FARBEN["cyan"]))
        for a in self.marken:
            x = x0 + a * breite
            p.drawPolygon(QPolygonF([QPointF(x - 5, 0), QPointF(x + 5, 0), QPointF(x, 7)]))
        p.end()


class ClipLeiste(QWidget):
    """Schlanke Leiste unter der Bühne. ``zustand_leiste`` (Titel + Platz für die Zustands-Chips) füllt die 3D-Seite."""

    gestartet = Signal(str)      # Clip (bzw. Zustands-ID bei Gelenken) läuft einmal an – die Seite stellt den Ziel-Zustand ein
    beendet = Signal(str)        # einmal abgespielt und am Ende angekommen
    angehalten = Signal()        # vom Nutzer gestoppt/neu gewählt
    zweizeilig = Signal(bool)    # schmale Bühne: Spieler in der zweiten Zeile (die Seite spart dann die Hilfezeile ein)
    pose_geaendert = Signal()    # CL1: angehaltene Stelle (Clip + Zeit) hat sich geändert – Marker neu einfärben

    def __init__(self, ansicht):
        super().__init__()
        self.ansicht = ansicht
        self.setObjectName("clipleiste")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#clipleiste { background: rgba(255, 138, 42, 16); "
                           "border: 1px solid rgba(255, 138, 42, 110); border-radius: 14px; }")
        self.eintraege: list[dict] = []          # {art: clip|gelenke, name, dauer, (zustand)}
        self._ton_anzahl: dict[str, int] = {}    # AU4: Clip -> Zahl der zugeordneten Töne (🔊 in der Auswahl)
        self.b_ton = None                        # AU4: von app/ui/clip_ton.TonKnoepfe eingesetzt
        self._vergleich = False
        self._stand: dict = {"name": "", "zeit": 0.0, "dauer": 0.0, "laeuft": False}
        self._beendet_bei: str | None = None     # nach „einmal abspielen“: Name, Regler bleibt am Ende stehen
        self._vgl_spielt = False
        # Gelenk-Zustand ohne Clip: eigener kleiner Takt
        self._g_k = 0.0
        self._g_richtung = 1
        self._g_t = 0.0
        self._g_takt = QTimer(self)
        self._g_takt.setInterval(33)
        self._g_takt.timeout.connect(self._gelenk_schritt)

        v = QVBoxLayout(self)
        v.setContentsMargins(10, 3, 8, 3)
        v.setSpacing(2)
        self.zeile1 = QHBoxLayout()
        self.zeile1.setSpacing(8)
        self.zeile2 = QHBoxLayout()
        self.zeile2.setSpacing(8)
        v.addLayout(self.zeile1)
        v.addLayout(self.zeile2)

        # --- Zustände (die 3D-Seite setzt die Chips in z_platz)
        self.zustand_leiste = QWidget()
        self.zustand_leiste.setObjectName("zustandsleiste")
        zl = QHBoxLayout(self.zustand_leiste)
        zl.setContentsMargins(0, 0, 0, 0)
        zl.setSpacing(8)
        self.z_titel = label("◐ Zustand", "fett")
        self.z_titel.setStyleSheet(f"color: {FARBEN['accent2']}; font-size: {GROESSE['text']}px;")
        karte(self.z_titel, "Zustand", "Klappteile liegen in der Datei meist eingeklappt. Hier zeigst du das Modell in seinen "
              "anderen Stellungen – gewonnen aus den Bewegungen (Clips) bzw. Gelenken der Datei.", "",
              "Gilt auch im Vergleich für beide Seiten. Markierungen merken sich den Zustand.")
        zl.addWidget(self.z_titel)
        self.z_platz = QHBoxLayout()
        self.z_platz.setContentsMargins(0, 0, 0, 0)
        zl.addLayout(self.z_platz)
        # LA1: zeigt die Bühne gerade eine Clip-Pose statt eines Zustands, steht das hier (die Chips sind dann alle aus)
        self.z_sicht = label("", "fett")
        self.z_sicht.setObjectName("zustand_sicht")
        self.z_sicht.setStyleSheet(f"color: {FARBEN['accent2']}; font-size: {GROESSE['text']}px;")
        self.z_sicht.hide()
        zl.addWidget(self.z_sicht)

        # --- Spieler
        self.spieler = QWidget()
        self.spieler.setObjectName("clipspieler")
        sl = QHBoxLayout(self.spieler)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(4)                      # AU4: 6 → 4, Platz für „🔊“ am Clip (1184 px mit Chat)
        self.titel = label("🎬", "fett")
        self.titel.setStyleSheet(f"color: {FARBEN['accent2']}; font-size: {GROESSE['text']}px;")
        karte(self.titel, "Bewegungen", "Die Clips aus der Datei (z. B. Tür öffnen/schließen) – abspielen, anhalten, mit dem Regler "
              "an jede Stelle ziehen. Dieselben Clips steuert auch der Prüfstand.")
        sl.addWidget(self.titel)
        self.wahl = QComboBox()
        self.wahl.setObjectName("clipwahl")
        self.wahl.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.wahl.setMinimumWidth(90)
        self.wahl.activated.connect(lambda _i: self.spielen(neu=True))
        self.wahl.currentIndexChanged.connect(self._liste_nachziehen)
        karte(self.wahl, "Bewegung wählen", "Wählt einen Clip (oder eine Gelenk-Bewegung) und spielt ihn ab.")
        sl.addWidget(self.wahl)
        self._sl = sl
        self.wahl_liste: ListenWahl | None = None    # CL1: bei vielen Clips Liste mit vollen Namen statt Ausklappfeld
        self._pose_schluessel = None
        self.b_play = knopf("▶", "werkzeug", lambda: self.umschalten(),
                            ("Abspielen / Pause", "Spielt die gewählte Bewegung ab. Nochmal klicken hält sie an der Stelle an."))
        self.b_play.setObjectName("clip_play")
        self.b_play.setMinimumWidth(40)
        sl.addWidget(self.b_play)
        self.regler = _Regler()
        self.regler.setObjectName("clipregler")
        self.regler.setRange(0, 1000)
        self.regler.setMinimumWidth(40)
        self.regler.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.regler.sliderMoved.connect(self._gezogen)
        karte(self.regler, "Zeitregler", "Ziehen stellt das Modell an diese Stelle der Bewegung (hält dabei an).")
        sl.addWidget(self.regler, 1)
        self.zeit = label("0,0 / 0,0 s", "klein")
        sl.addWidget(self.zeit)
        self.b_schleife = knopf("🔁", "werkzeug", checkbar=True, klick=self._schleife,
                                tip=("Schleife", "An: die Bewegung läuft immer wieder. Aus: einmal, danach steht das Modell im "
                                     "Zustand, in dem der Clip endet (z. B. Tür offen)."))
        self.b_schleife.setObjectName("clip_schleife")
        self.b_schleife.setFixedWidth(40)
        sl.addWidget(self.b_schleife)
        self.z_hinweis = label("", "klein")
        self.z_hinweis.hide()
        self.ansicht.clip_stand.connect(self._clip_stand)
        self.ansicht.zustand_stand.connect(self._zustand_stand)
        self._zeilen(einzeilig=True)
        self.hide()

    # ---------- Daten ----------
    def setze(self, zdaten: dict | None):
        """Zustände/Clips der gezeigten Version (``zustaende.ermitteln``). Ohne Clips und Gelenk-Zustände: unsichtbar."""
        self.stopp(still=True)
        zd = zdaten or {}
        clips = [{"art": "clip", "name": c["name"], "dauer": float(c.get("dauer") or 0)} for c in zd.get("clips", [])]
        gel = [] if clips else [{"art": "gelenke", "name": f"Ruhe → {z['name']}", "zustand": z, "dauer": GELENK_DAUER}
                                for z in zd.get("zustaende", []) if z.get("abspielen") == "gelenke"]
        self.eintraege = clips + gel
        self.wahl.blockSignals(True)
        self.wahl.clear()
        for e in self.eintraege:
            self.wahl.addItem(self._eintrag_text(e), e["name"])
        self.wahl.blockSignals(False)
        self._liste_bauen()
        self.spieler.setVisible(bool(self.eintraege))
        self._anzeigen(0.0, self.eintraege[0]["dauer"] if self.eintraege else 0.0, False)
        self.setVisible(bool(self.eintraege) or len(zd.get("zustaende", [])) >= 2)

    def eintrag(self) -> dict | None:
        i = self.wahl.currentIndex()
        return self.eintraege[i] if 0 <= i < len(self.eintraege) else None

    def waehle(self, name: str | None) -> bool:
        """Clip (bzw. „Ruhe → Zustand“) in der Auswahl vorwählen, ohne abzuspielen."""
        if not name:
            return False
        for i, e in enumerate(self.eintraege):
            if e["name"] == name or (e["art"] == "gelenke" and e["zustand"].get("id") == name):
                if i != self.wahl.currentIndex():
                    self.stopp(still=True)
                    self.wahl.setCurrentIndex(i)
                    self._anzeigen(0.0, e["dauer"], False)
                return True
        return False

    def schleife(self) -> bool:
        return self.b_schleife.isChecked()

    def laeuft(self) -> bool:
        return bool(self.b_play.property("laeuft"))

    def stand(self) -> dict:
        """{name, zeit, dauer, laeuft, schleife} – für Tests und Bildschirmfotos."""
        return {**self._stand, "schleife": self.schleife(), "eintrag": (self.eintrag() or {}).get("name")}

    def vergleich(self, an: bool):
        """Im Vergleich spielt die Leiste über die Zustände (beide Seiten); Regler und Schleife ruhen."""
        self._vergleich = bool(an)
        self.stopp(still=True)
        self.regler.setEnabled(not an)
        self.b_schleife.setEnabled(not an)

    # ---------- Viele Clips: Liste statt Ausklappfeld (CL1) ----------
    def _liste_bauen(self):
        if self.wahl_liste is not None:
            self.wahl_liste.setParent(None)
            self.wahl_liste.deleteLater()
            self.wahl_liste = None
        if not viele(len(self.eintraege)):
            self.wahl.show()
            return
        eintr = [{"text": schoen(e["name"]) if e["art"] == "clip" else e["name"],
                  "schluessel": e["name"],
                  "detail": (f"Clip „{e['name']}“ · {_sek(e['dauer'])} s" + self._ton_detail(e) if e["art"] == "clip"
                             else "Gelenk-Bewegung")}
                 for e in self.eintraege]
        self.wahl_liste = ListenWahl(eintr, max(self.wahl.currentIndex(), 0), "Bewegung wählen", "clipliste")
        self.wahl_liste.geaendert.connect(self._aus_liste)
        self._sl.insertWidget(self._sl.indexOf(self.wahl) + 1, self.wahl_liste)
        self.wahl.hide()

    # ---------- Ton am Clip (AU4) ----------
    def _ton_zusatz(self, e: dict) -> str:
        return "  🔊" if self._ton_anzahl.get(e["name"]) else ""

    def _ton_detail(self, e: dict) -> str:
        n = self._ton_anzahl.get(e["name"], 0)
        return f" · 🔊 {n} {'Ton' if n == 1 else 'Töne'}" if n else ""

    def _eintrag_text(self, e: dict) -> str:
        return f"{e['name']}  ·  {_sek(e['dauer'])} s{self._ton_zusatz(e)}" if e["art"] == "clip" else e["name"]

    def ton_knoepfe(self, b_ton):
        """„🔊“ direkt hinter die Clip-Auswahl. (🔇 steht unter der Bühne neben „Rechte Taste“ – in der Leiste wäre bei
        1184 px mit Chat kein Platz mehr.)"""
        self.b_ton = b_ton
        self._sl.insertWidget(self._sl.indexOf(self.wahl_liste if self.wahl_liste is not None else self.wahl) + 1, b_ton)

    def ton_markieren(self, anzahl: dict[str, int]):
        """Clips mit Ton tragen „🔊“ in der Auswahl (Ausklappfeld bzw. Liste)."""
        anzahl = {k: int(v) for k, v in (anzahl or {}).items() if v}
        if anzahl == self._ton_anzahl:
            return
        self._ton_anzahl = anzahl
        for i, e in enumerate(self.eintraege):
            self.wahl.setItemText(i, self._eintrag_text(e))
        if self.wahl_liste is not None:
            self._liste_bauen()

    def ton_marken(self, zeiten: list[float]):
        """Marken auf dem Zeitregler: hier erklingt ein Ton (Sekunden im gewählten Clip)."""
        e = self.eintrag()
        d = float((e or {}).get("dauer") or 0.0)
        self.regler.setze_marken([z / d for z in zeiten] if d > 0 else [])

    def ton_anzahl(self) -> dict[str, int]:
        return dict(self._ton_anzahl)

    def _aus_liste(self, i: int):
        self.wahl.setCurrentIndex(i)
        self.spielen(neu=True)

    def _liste_nachziehen(self, i: int):
        if self.wahl_liste is not None:
            self.wahl_liste.setze(i)

    # ---------- Pose für Markierungen (CL1) ----------
    def pose(self) -> dict | None:
        """Die Stelle, an der der Spieler gerade steht: {art: clip, clip, zeit, name: „Gehen @ 0,8 s“} bzw. bei
        Gelenk-Bewegungen die Zwischenstellung. None, wenn kein Clip an einer Stelle steht (dann gilt der Zustand)."""
        if self._vergleich:
            return None
        e = self.eintrag()
        if e is None:
            return None
        if e["art"] == "gelenke":
            k = self._g_k
            if not (0.0 < k < 1.0):
                return None
            z = e["zustand"]
            gel = {n: round(float(w) * k, 4) for n, w in (z.get("gelenke") or {}).items()}
            return {"art": "gelenke", "gelenke": gel, "quelle": "clip",
                    "name": f"{z.get('name', '')} @ {_sek(k * e['dauer'])} s"} if gel else None
        name = self._stand.get("name")
        if not name or self._beendet_bei:
            return None
        zeit = round(float(self._stand.get("zeit") or 0.0), 3)
        return {"art": "clip", "clip": name, "zeit": zeit, "quelle": "clip", "name": f"{schoen(name)} @ {_sek(zeit)} s"}

    def an_stelle(self, name: str, zeit: float) -> bool:
        """Clip wählen und an der Stelle ``zeit`` anhalten (Sprung zu einer Markierung)."""
        i = next((i for i, e in enumerate(self.eintraege) if e["art"] == "clip" and e["name"] == name), -1)
        if i < 0:
            return False
        self._g_takt.stop()
        self._beendet_bei = None
        self.wahl.setCurrentIndex(i)
        e = self.eintraege[i]
        t = max(0.0, min(float(zeit or 0.0), e["dauer"] or float(zeit or 0.0)))
        self.ansicht.clip_schleife(self.schleife())
        self.ansicht.clip_zeit(t, name)
        self._stand = {"name": name, "zeit": t, "dauer": e["dauer"], "laeuft": False}
        self._anzeigen(t, e["dauer"], False)
        self._pose_pruefen()
        return True

    def _pose_pruefen(self):
        if self._stand.get("laeuft") or self._g_takt.isActive():
            s = ("laeuft",)                            # während des Abspielens nur einmal melden
        else:
            p = self.pose()
            s = None if p is None else (p.get("clip"), p.get("zeit"), str(p.get("gelenke")))
        if s != self._pose_schluessel:
            self._pose_schluessel = s
            self.pose_geaendert.emit()

    # ---------- Bedienung ----------
    def umschalten(self):
        if self.laeuft():
            self.pause()
        else:
            self.spielen()

    def spielen(self, name: str | None = None, neu: bool = False):
        """▶: gewählte Bewegung abspielen (bzw. ``name``). Nach Pause geht es an derselben Stelle weiter."""
        if name is not None:
            self.waehle(name)
        e = self.eintrag()
        if e is None:
            return False
        if neu:
            self.stopp(still=True)
        self._beendet_bei = None
        if self._vergleich:                                     # beide Seiten: über die Zustände, einmal
            self._vgl_spielt = True
            self.gestartet.emit(e["name"] if e["art"] == "clip" else e["zustand"]["id"])
            self._play_knopf(True)
            return True
        if e["art"] == "gelenke":
            if self._g_k >= 1.0 and not self.schleife():
                self._g_k = 0.0
            self._g_richtung = 1 if self._g_k < 1.0 else -1
            self._g_t = time.monotonic()
            if not self.schleife():
                self.gestartet.emit(e["zustand"]["id"])
            self._g_takt.start()
            self._play_knopf(True)
            return True
        self.ansicht.clip_schleife(self.schleife())
        if not self.schleife():
            self.gestartet.emit(e["name"])
        self.ansicht.clip_spielen(e["name"])
        self._play_knopf(True)
        return True

    def pause(self):
        e = self.eintrag()
        if self._g_takt.isActive():
            self._g_takt.stop()
        elif e is not None and e["art"] == "clip" and not self._vergleich:
            self.ansicht.clip_pause(True)
            self._stand["laeuft"] = False
        self._play_knopf(False)
        self._pose_pruefen()

    def stopp(self, still: bool = False):
        """Bewegung beenden. ``still``: ohne Signal (die Seite stellt den Zustand danach selbst ein)."""
        was = self._stand.get("name") or self._g_takt.isActive() or self._g_k > 0 or self.laeuft()
        self._g_takt.stop()
        self._g_k = 0.0
        if self._stand.get("name"):
            self.ansicht.clip_stopp()
        self._beendet_bei = None
        self._vgl_spielt = False
        self._stand = {"name": "", "zeit": 0.0, "dauer": 0.0, "laeuft": False}
        e = self.eintrag()
        self._anzeigen(0.0, e["dauer"] if e else 0.0, False)
        self._pose_pruefen()
        if was and not still:
            self.angehalten.emit()

    def _schleife(self, an: bool):
        e = self.eintrag()
        if e is not None and e["art"] == "clip" and not self._vergleich:
            self.ansicht.clip_schleife(an)

    def _gezogen(self, v: int):
        e = self.eintrag()
        if e is None or self._vergleich:
            return
        k = v / 1000
        self._beendet_bei = None
        if e["art"] == "gelenke":
            self._g_takt.stop()
            self._g_k = k
            self.ansicht.zustand_anteil(e["zustand"], k)
            self._anzeigen(k * e["dauer"], e["dauer"], False)
            self._pose_pruefen()
            return
        self.ansicht.clip_schleife(self.schleife())
        self.ansicht.clip_zeit(k * e["dauer"], e["name"])
        self._play_knopf(False)

    # ---------- Rückmeldungen aus dem Viewer ----------
    def _clip_stand(self, st: dict):
        """Stand aus web/bewegung.js (auch wenn der Prüfstand den Clip spielt)."""
        name = st.get("name") or ""
        if not name and self._beendet_bei:                     # nach dem Ende: Regler bleibt rechts stehen
            return
        self._stand = {"name": name, "zeit": float(st.get("zeit") or 0), "dauer": float(st.get("dauer") or 0),
                       "laeuft": bool(st.get("laeuft"))}
        if name:
            i = next((i for i, e in enumerate(self.eintraege) if e["name"] == name), -1)
            if i >= 0 and i != self.wahl.currentIndex():
                self.wahl.setCurrentIndex(i)
        if "schleife" in st and bool(st["schleife"]) != self.schleife():
            self.b_schleife.blockSignals(True)
            self.b_schleife.setChecked(bool(st["schleife"]))
            self.b_schleife.blockSignals(False)
        e = self.eintrag()
        self._anzeigen(self._stand["zeit"], self._stand["dauer"] or (e["dauer"] if e else 0.0), self._stand["laeuft"])
        if st.get("ende") and name:
            self._beendet_bei = name
            self.beendet.emit(name)
        self._pose_pruefen()

    def _zustand_stand(self, st: dict):
        if self._vgl_spielt and not st.get("laeuft"):
            self._vgl_spielt = False
            self._play_knopf(False)

    def _gelenk_schritt(self):
        e = self.eintrag()
        if e is None or e["art"] != "gelenke":
            self._g_takt.stop()
            return
        jetzt = time.monotonic()
        dt, self._g_t = jetzt - self._g_t, jetzt
        self._g_k += self._g_richtung * dt / max(e["dauer"], 0.05)
        fertig = False
        if self._g_k >= 1.0:
            if self.schleife():
                self._g_k, self._g_richtung = 1.0, -1
            else:
                self._g_k, fertig = 1.0, True
        elif self._g_k <= 0.0 and self._g_richtung < 0:
            self._g_k, self._g_richtung = 0.0, 1
        self.ansicht.zustand_anteil(e["zustand"], self._g_k)
        self._anzeigen(self._g_k * e["dauer"], e["dauer"], not fertig)
        if fertig:
            self._g_takt.stop()
            self._play_knopf(False)
            self._pose_pruefen()
            self.beendet.emit(e["zustand"]["id"])

    # ---------- Anzeige ----------
    def _anzeigen(self, zeit: float, dauer: float, laeuft: bool):
        t = f"{_sek(zeit)} / {_sek(dauer)} s"
        self.zeit.setText(t)
        muster = re.sub(r"[0-9]", "0", f"{_sek(dauer)} / {_sek(dauer)} s")      # feste Breite je Clip (kein Zappeln)
        self.zeit.setMinimumWidth(self.zeit.fontMetrics().horizontalAdvance(muster) + 6)
        if not self.regler.isSliderDown():
            self.regler.blockSignals(True)
            self.regler.setValue(int(1000 * zeit / dauer) if dauer else 0)
            self.regler.blockSignals(False)
        self._play_knopf(laeuft or (self._vgl_spielt and self.laeuft()))

    def _play_knopf(self, laeuft: bool):
        self.b_play.setProperty("laeuft", bool(laeuft))
        self.b_play.setText("❚❚" if laeuft else "▶")

    def _zeilen(self, einzeilig: bool):
        """Breite Bühne: alles in einer Zeile. Schmal: Zustände oben, Spieler darunter."""
        for w in (self.zustand_leiste, self.spieler, self.z_hinweis):
            for z in (self.zeile1, self.zeile2):
                z.removeWidget(w)
        self.zeile1.addWidget(self.zustand_leiste)
        if einzeilig:
            self.zeile1.addWidget(self.spieler, 1)
            self.zeile1.addWidget(self.z_hinweis)
        else:
            self.zeile1.addWidget(self.z_hinweis)
            self.zeile2.addWidget(self.spieler, 1)
        self._einzeilig = einzeilig
        self.zweizeilig.emit(not einzeilig)

    def _rand(self) -> int:
        m = self.layout().contentsMargins()
        return m.left() + m.right()

    def _summe(self, teile) -> int:
        sichtbar = [w for w in teile if w is not None and not w.isHidden()]
        return sum(w.minimumSizeHint().width() for w in sichtbar) + self.zeile1.spacing() * max(0, len(sichtbar) - 1)

    def einzeilig_braucht(self) -> int:
        """LA1: so breit muss die Leiste sein, damit Zustände und Spieler in EINE Zeile passen."""
        return self._summe([self.zustand_leiste, self.spieler, self.z_hinweis]) + self._rand()

    def minimumSizeHint(self):
        """LA1: Mindestbreite ist die der zweizeiligen Form. Vorher galt die der aktuellen Form – stand die Leiste einmal
        einzeilig, konnte sie nicht mehr schmaler werden als beide Teile nebeneinander (die Bühne drückte dann Schublade
        und Kacheln zusammen). AU4: erste Zeile = Zustände + Hinweis nebeneinander."""
        s = super().minimumSizeHint()
        zwei = max(self._summe([self.zustand_leiste, self.z_hinweis]),
                   self.spieler.minimumSizeHint().width() if not self.spieler.isHidden() else 0) + self._rand()
        return QSize(zwei, s.height())

    def _breit_genug(self) -> bool:
        return self.width() >= max(ZWEI_ZEILEN_UNTER, self.einzeilig_braucht())

    def zeilen_pruefen(self):
        """Ein- oder zweizeilig – je nach Breite und Inhalt (lange Zustandsnamen brauchen mehr Platz)."""
        if self._breit_genug() != getattr(self, "_einzeilig", None):
            QTimer.singleShot(0, self._zeilen_jetzt)

    def _zeilen_jetzt(self):
        b = self._breit_genug()
        if b != getattr(self, "_einzeilig", None):
            self._zeilen(b)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.zeilen_pruefen()
