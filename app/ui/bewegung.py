"""Modus „Bewegung“ in der 3D-Ansicht: Gelenke analysieren.

Zeigt alle Gelenke des Modells (aus der GLB, teile.json und dem Skelett) mit Achse, Grenzen und Elternteil, je Gelenk
einen Schieberegler (innerhalb der Grenzen) und „Bereich abfahren“. Im 3D erscheinen Drehpunkt, Achse und der erlaubte
Bereich als Fächer. Animations-Clips lassen sich abspielen (Play/Pause, Zeitleiste, Tempo), bei Figuren auch mit
eingeblendetem Skelett. „Durchdringung prüfen“ misst mit ``core.dienste.gelenke`` (numpy, keine GPU), wo Teile sich
beim Bewegen schneiden, und färbt die betroffenen Teile rot.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QSizePolicy, QSlider, QVBoxLayout,
                               QWidget)

from app import kern
from app.theme import FARBEN, GROESSE
from app.ui.bausteine import Schalter, knopf, label, rahmen
from app.ui.hovercard import karte
from app.ui.panel_stil import Abschnitt, leeren

TEMPI = ((0.25, "¼×"), (0.5, "½×"), (1.0, "1×"), (2.0, "2×"))
FEIN = 10                      # Schieberegler in Zehntelgrad bzw. Millimetern


def _zahl(v: float, nach=1) -> str:
    t = f"{v:+.{nach}f}".replace(".", ",").replace("-", "−")
    return t if v else t.lstrip("+")


def wert_text(g: dict, v: float) -> str:
    if g["art"] == "schiene":
        return f"{_zahl(v * 1000, 0)} mm"
    return f"{_zahl(v, 1)}°"


def bereich_text(g: dict) -> str:
    if g["art"] == "knochen":
        return "Knochen · beugt im Regler um die eigene X-Achse"
    gr = g.get("grenzen")
    if not gr:
        return "frei drehbar (keine Grenzen)" if g["art"] != "schiene" else "Schiene ohne Grenzen"
    herkunft = {"clip": " (aus den Clips abgeleitet)", "extras": " (aus extras)"}.get(g.get("grenzen_quelle") or "", "")
    return f"{wert_text(g, gr[0])} … {wert_text(g, gr[1])}{herkunft}"


def beschreibung(g: dict) -> str:
    """Zweite Zeile einer Gelenkkarte: Achse, woran es hängt, Bereich."""
    teile = []
    if g["art"] == "knochen":
        teile.append("Skelett")
    else:
        teile.append(("schiebt entlang " if g["art"] == "schiene" else "dreht um ") + g.get("achse_text", "?"))
    an = g.get("eltern_gelenk") or g.get("eltern_teil")
    if an:
        teile.append(f"hängt an {an}")
    if g["art"] != "knochen":
        teile.append(bereich_text(g))
    return " · ".join(teile)


class _GelenkKarte(QFrame):
    """Eine Zeile je Gelenk: Name, Beschreibung, Regler mit Wert, „Bereich abfahren“."""

    gewaehlt = Signal(str)
    wert = Signal(str, float)
    abfahren = Signal(str)

    def __init__(self, g: dict):
        super().__init__()
        self.g = g
        self.setProperty("rolle", "karte2")
        self.setCursor(Qt.PointingHandCursor)
        l = QVBoxLayout(self)
        l.setContentsMargins(12, 8, 12, 8)
        l.setSpacing(3)
        z1 = QHBoxLayout()
        z1.setSpacing(8)
        self.name = label(g["name"], "fett")
        self.name.setStyleSheet(f"font-weight: 700; font-size: {GROESSE['text']}px;")
        z1.addWidget(self.name, 1)
        self.wert_l = label("0", None)
        self.wert_l.setStyleSheet(f"color: {FARBEN['accent2']}; font-weight: 700; font-size: {GROESSE['text']}px;")
        z1.addWidget(self.wert_l)
        l.addLayout(z1)
        self.text = label(beschreibung(g), "klein", wort=True)
        l.addWidget(self.text)
        self.hinweis = label("", "klein", wort=True)
        self.hinweis.setStyleSheet(f"color: {FARBEN['warn']};")
        self.hinweis.hide()
        l.addWidget(self.hinweis)
        z2 = QHBoxLayout()
        z2.setSpacing(8)
        self.regler = QSlider(Qt.Horizontal)
        lo, hi = self.bereich()
        self.regler.setRange(round(lo * self.faktor), round(hi * self.faktor))
        self.regler.setValue(0)
        self.regler.valueChanged.connect(self._regler)
        karte(self.regler, g["name"], "Schiebt das Gelenk innerhalb seiner Grenzen. Das Modell im 3D bewegt sich mit.")
        z2.addWidget(self.regler, 1)
        self.b_fahren = knopf("↔", "werkzeug", lambda: self.abfahren.emit(self.g["name"]),
                              ("Bereich abfahren", "Fährt dieses Gelenk einmal ganz von der unteren zur oberen Grenze und zurück."))
        self.b_fahren.setFixedWidth(40)
        z2.addWidget(self.b_fahren)
        l.addLayout(z2)
        self._zeige(0.0)
        self.setze_gewaehlt(False)

    @property
    def faktor(self) -> float:
        return 1000.0 if self.g["art"] == "schiene" else FEIN

    def bereich(self) -> tuple[float, float]:
        if self.g.get("grenzen"):
            return tuple(self.g["grenzen"])
        if self.g["art"] == "schiene":
            return 0.0, 1.0
        return (-90.0, 90.0) if self.g["art"] == "knochen" else (-180.0, 180.0)

    def wert_jetzt(self) -> float:
        return self.regler.value() / self.faktor

    def setze_wert(self, v: float, still=True):
        self.regler.blockSignals(still)
        self.regler.setValue(round(v * self.faktor))
        self.regler.blockSignals(False)
        self._zeige(self.wert_jetzt())

    def setze_untergrenze(self, lo: float | None, von: str = ""):
        """Abhängige Untergrenze (z. B. Rohr senken je nach Turmwinkel). Der Regler hält sich daran."""
        b_lo, b_hi = self.bereich()
        neu = b_lo if lo is None else max(b_lo, lo)
        if lo is not None and lo > b_lo + 1e-9:
            self.hinweis.setText(f"Untergrenze jetzt {wert_text(self.g, neu)} – hängt von {von} ab")
            self.hinweis.show()
        else:
            self.hinweis.hide()
        self.regler.setMinimum(round(neu * self.faktor))
        return neu, b_hi

    def _regler(self, v):
        self._zeige(v / self.faktor)
        self.wert.emit(self.g["name"], v / self.faktor)

    def _zeige(self, v: float):
        self.wert_l.setText(wert_text(self.g, v))

    def setze_gewaehlt(self, an: bool):
        self.setStyleSheet("" if not an else
                           f"QFrame[rolle=\"karte2\"] {{ border: 2px solid {FARBEN['accent']}; background: rgba(255, 138, 42, 28); }}")

    def mousePressEvent(self, e):
        self.gewaehlt.emit(self.g["name"])
        super().mousePressEvent(e)


class _ErgebnisZeile(QFrame):
    """Ergebnis einer Durchdringungsprüfung: Ampel, Text, „Zeigen“."""

    zeigen = Signal(dict)

    def __init__(self, erg: dict, titel: str, text: str, ok):
        super().__init__()
        self.erg = erg
        self.setProperty("rolle", "karte2")
        l = QHBoxLayout(self)
        l.setContentsMargins(10, 6, 8, 6)
        l.setSpacing(8)
        farbe = FARBEN["ok"] if ok is True else (FARBEN["bad"] if ok is False else FARBEN["warn"])
        punkt = QLabel("●" if ok is not False else "✗")
        punkt.setStyleSheet(f"color: {farbe}; font-size: 16px; font-weight: 800;")
        l.addWidget(punkt, 0, Qt.AlignTop)
        sp = QVBoxLayout()
        sp.setSpacing(1)
        t = label(titel, None, wort=True)
        t.setStyleSheet("font-weight: 700;")
        sp.addWidget(t)
        sp.addWidget(label(text, "klein", wort=True))
        l.addLayout(sp, 1)
        if erg.get("betroffen") or erg.get("schlechteste_pose") is not None or erg.get("schlechteste_zeit_s") is not None:
            b = knopf("Zeigen", "werkzeug", lambda: self.zeigen.emit(self.erg),
                      ("Zeigen", "Stellt die schlechteste Stellung ein und färbt die betroffenen Teile rot."))
            l.addWidget(b, 0, Qt.AlignVCenter)


def _cm(m) -> str:
    return "über 30 cm" if m is None else (f"{m * 100:.1f} cm".replace(".", ","))


def ergebnis_text(erg: dict) -> tuple[str, bool | None]:
    """Kurztext und Ampel (True frei, False Schnitt, None knapp) für ein Prüfergebnis."""
    luft = erg.get("luft_m", 0) or 0
    if "clip" in erg:
        if erg.get("bilder_mit_schnitt"):
            teile = ", ".join(sorted({f"{b['gegen']} ↔ {b['teil']}" if b.get("gegen") else b["teil"]
                                      for b in erg.get("betroffen", [])})) or "?"
            return (f"Durchdringung in {erg['bilder_mit_schnitt']} von {len(erg['bilder'])} Bildern, "
                    f"zuerst bei {erg['schlechteste_zeit_s']:.2f} s – betroffen: {teile}".replace(".", ","), False)
        k = erg.get("kleinster_abstand_m")
        return f"frei – kleinster Abstand {_cm(k)} (bei {(erg.get('schlechteste_zeit_s') or 0):.2f} s)".replace(".", ","), \
            (True if k is None or k >= luft else None)
    g = {"art": erg.get("art", "drehen")}
    if erg.get("posen_mit_schnitt"):
        bei = [p for p in erg.get("beruehrt_bei", [])]
        teile = ", ".join(sorted({b["teil"] for b in erg.get("betroffen", [])})) or "?"
        spanne = f"{wert_text(g, min(bei))} … {wert_text(g, max(bei))}" if bei else ""
        return f"berührt {teile} bei {spanne} ({erg['posen_mit_schnitt']} von {len(erg['posen'])} Stellungen)", False
    k = erg.get("kleinster_abstand_m")
    knapp = k is not None and k < luft
    if k is None:
        return "frei – nirgends näher als 30 cm", True
    return (f"frei – kleinster Abstand {_cm(k)} bei {wert_text(g, erg['schlechteste_pose'])}"
            + (f" (weniger als {_cm(luft)} Luft)" if knapp else "")), (None if knapp else True)


class BewegungPanel(QWidget):
    """Inhalt der Schublade „Bewegung“. ``aktivieren(glb)`` zeigt das Modell, ``deaktivieren()`` stellt alles zurück."""

    def __init__(self, ansicht, hintergrund=None):
        super().__init__()
        self.ansicht = ansicht
        if hintergrund is None:
            from app.hintergrund import Hintergrund
            hintergrund = Hintergrund(self)
        self.hg = hintergrund
        self.aktiv = False
        self.glb: Path | None = None
        self.info: dict = {"gelenke": [], "clips": [], "figur": False}
        self.karten: dict[str, _GelenkKarte] = {}
        self.gewaehlt: str | None = None
        self.ergebnisse: list[dict] = []
        self._pruefung_laeuft = 0
        self._clip_dauer = 0.0
        self.clip_jetzt: dict = {"name": "", "zeit": 0.0, "dauer": 0.0, "laeuft": False}
        self._live: dict[str, dict | None] = {}        # Clip → Ergebnis von clip_pruefen (None = läuft gerade)
        self._live_rot: tuple | None = None
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(14)
        self.kopf = label("", "dim", wort=True)
        l.addWidget(self.kopf)
        sch = QHBoxLayout()
        sch.setSpacing(16)
        self.s_helfer = Schalter("Achsen & Bereiche")
        self.s_helfer.setChecked(True)
        self.s_helfer.toggled.connect(lambda an: self.ansicht.helfer_zeigen(an))
        karte(self.s_helfer, "Achsen & Bereiche", "Zeigt im 3D je Gelenk den Drehpunkt (weiße Kugel), die Achse (Pfeil) und den "
              "erlaubten Bereich als Fächer. Orange = jetzige Stellung, Magenta = Grenzen.")
        sch.addWidget(self.s_helfer)
        self.s_skelett = Schalter("Skelett")
        self.s_skelett.toggled.connect(lambda an: self.ansicht.skelett_zeigen(an))
        karte(self.s_skelett, "Skelett", "Blendet bei Figuren die Knochen als Linien ein.")
        sch.addWidget(self.s_skelett)
        sch.addStretch(1)
        l.addLayout(sch)

        # 1 Gelenke
        self.a_gelenke = Abschnitt("", "Gelenke", "Klick wählt ein Gelenk (im 3D hervorgehoben). Regler = Stellung.")
        self.gelenk_liste = QVBoxLayout()
        self.gelenk_liste.setSpacing(6)
        self.a_gelenke.add(self.gelenk_liste)
        z = QHBoxLayout()
        z.setSpacing(8)
        self.b_alle = knopf("▶  Ganzen Bereich abfahren", "werkzeug", self._alle_abfahren,
                            ("Ganzen Bereich abfahren", "Fährt nacheinander jedes Gelenk einmal über seinen ganzen Bereich – "
                             "oder nur das gewählte, wenn eins gewählt ist."))
        z.addWidget(self.b_alle)
        self.b_zurueck = knopf("⟲  Grundstellung", "werkzeug", self.grundstellung,
                               ("Grundstellung", "Stellt alle Gelenke zurück auf die Stellung aus der Datei."))
        z.addWidget(self.b_zurueck)
        z.addStretch(1)
        self.a_gelenke.add(z)
        l.addWidget(self.a_gelenke)

        # 2 Animationen
        self.a_clips = Abschnitt("", "Animationen", "Clips aus der Datei abspielen.")
        zc = QHBoxLayout()
        zc.setSpacing(8)
        self.clip_wahl = QComboBox()
        self.clip_wahl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.clip_wahl.activated.connect(lambda _i: self._clip_play(neu=True))
        zc.addWidget(self.clip_wahl, 1)
        self.b_play = knopf("▶ Abspielen", "werkzeug", lambda: self._clip_play())
        zc.addWidget(self.b_play)
        self.b_stopp = knopf("■", "werkzeug", self._clip_stopp, ("Stopp", "Hält an und stellt die Grundstellung wieder her."))
        self.b_stopp.setFixedWidth(40)
        zc.addWidget(self.b_stopp)
        self.a_clips.add(zc)
        zt = QHBoxLayout()
        zt.setSpacing(8)
        self.zeitleiste = QSlider(Qt.Horizontal)
        self.zeitleiste.setRange(0, 1000)
        self.zeitleiste.sliderMoved.connect(self._zeit_gezogen)
        karte(self.zeitleiste, "Zeitleiste", "Ziehen springt an diese Stelle im Clip (hält dabei an).")
        zt.addWidget(self.zeitleiste, 1)
        self.zeit = label("0,00 / 0,00 s", "klein")
        self.zeit.setMinimumWidth(96)
        zt.addWidget(self.zeit)
        self.tempo = QComboBox()
        for f, t in TEMPI:
            self.tempo.addItem(t, f)
        self.tempo.setCurrentIndex(2)
        self.tempo.currentIndexChanged.connect(lambda _i: self.ansicht.clip_tempo(self.tempo.currentData()))
        karte(self.tempo, "Tempo", "Abspielgeschwindigkeit des Clips.")
        zt.addWidget(self.tempo)
        self.a_clips.add(zt)
        zlv = QHBoxLayout()
        zlv.setSpacing(8)
        self.s_live = Schalter("Durchdringung live")
        self.s_live.setChecked(True)
        self.s_live.toggled.connect(self._live_umgeschaltet)
        karte(self.s_live, "Durchdringung live", "Prüft den gespielten Clip einmal im Hintergrund (wie „Gewählten Clip“) und "
              "färbt beim Abspielen und Ziehen der Zeitleiste die Teile rot, die sich zum aktuellen Zeitpunkt schneiden.")
        zlv.addWidget(self.s_live)
        self.live_text = label("", "klein", wort=True)
        zlv.addWidget(self.live_text, 1)
        self.a_clips.add(zlv)
        l.addWidget(self.a_clips)

        # 3 Durchdringung
        self.a_pruef = Abschnitt("", "Durchdringung prüfen",
                                 "Bewegt Teile Schritt für Schritt und misst, ob sie andere schneiden. Teile, die sich schon in der "
                                 "Grundstellung berühren (Gelenkverbindung), zählen nicht. Andere Gelenke bleiben, wie du sie gestellt hast.")
        zl = QHBoxLayout()
        zl.setSpacing(8)
        zl.addWidget(label("Mindestabstand", "dim"))
        self.luft = QDoubleSpinBox()
        self.luft.setRange(0.0, 50.0)
        self.luft.setDecimals(1)
        self.luft.setSingleStep(0.5)
        self.luft.setValue(1.5)
        self.luft.setSuffix(" cm")
        karte(self.luft, "Mindestabstand", "So viel Luft soll mindestens zwischen den Teilen bleiben. Weniger wird gelb gemeldet.")
        zl.addWidget(self.luft)
        zl.addStretch(1)
        self.a_pruef.add(zl)
        zp = QHBoxLayout()
        zp.setSpacing(8)
        self.b_pruef_gelenk = knopf("Gewähltes Gelenk", "werkzeug", lambda: self.pruefen("gelenk"))
        self.b_pruef_alle = knopf("Alle Gelenke", "werkzeug", lambda: self.pruefen("alle"))
        self.b_pruef_clip = knopf("Gewählten Clip", "werkzeug", lambda: self.pruefen("clip"))
        for b in (self.b_pruef_gelenk, self.b_pruef_alle, self.b_pruef_clip):
            zp.addWidget(b)
        zp.addStretch(1)
        self.a_pruef.add(zp)
        self.pruef_status = label("", "klein", wort=True)
        self.a_pruef.add(self.pruef_status)
        self.ergebnis_liste = QVBoxLayout()
        self.ergebnis_liste.setSpacing(6)
        self.a_pruef.add(self.ergebnis_liste)
        self.b_rot_aus = knopf("Rote Markierung aufheben", "leise", lambda: self.ansicht.teile_markieren([], []))
        self.a_pruef.add(self.b_rot_aus)
        l.addWidget(self.a_pruef)
        l.addStretch(1)

        ansicht.geladen.connect(self._modell_geladen)
        ansicht.gelenk_wert.connect(self._wert_von_js)
        ansicht.clip_stand.connect(self._clip_stand)
        self._aufbauen()

    # ---------- Ein/Aus ----------
    def aktivieren(self, glb):
        self.aktiv = True
        self.laden(glb)

    def deaktivieren(self):
        if not self.aktiv:
            return
        self.aktiv = False
        self.ansicht.bewegung_aus()
        for k in self.karten.values():
            k.setze_wert(0.0)
        self.s_skelett.blockSignals(True)
        self.s_skelett.setChecked(False)
        self.s_skelett.blockSignals(False)

    def laden(self, glb, anwenden=True):
        """Gelenke der gezeigten Version lesen (die GLB lädt die 3D-Ansicht selbst).
        anwenden=False: die GLB wird gerade neu geladen – angewendet wird nach „geladen“."""
        glb = Path(glb) if glb else None
        neu = glb != self.glb
        self.glb = glb
        if neu or not self.info.get("gelenke"):
            ok, info = kern.rufe("gelenke.lesen", glb) if glb and glb.is_file() else (False, "keine GLB")
            self.info = info if ok else {"gelenke": [], "clips": [], "figur": False, "fehler": info}
            self.ergebnisse = []
            self.gewaehlt = None
            self._live = {}
            self._live_rot = None
            self._aufbauen()
        if self.aktiv and anwenden:
            self._an_viewer()

    def _an_viewer(self):
        js = [{k: g.get(k) for k in ("name", "knoten", "art", "achse", "punkt", "grenzen")}
              for g in self.info.get("gelenke", []) if g.get("knoten")]
        self.ansicht.bewegung_an(js)
        self.ansicht.helfer_zeigen(self.s_helfer.isChecked())
        if self.s_skelett.isChecked():
            self.ansicht.skelett_zeigen(True)
        for k in self.karten.values():            # Stellungen aus dem Panel wieder anwenden
            if abs(k.wert_jetzt()) > 1e-9:
                self.ansicht.gelenk_setzen(k.g["name"], k.wert_jetzt())
        self._abhaengige_aktualisieren()
        if self.gewaehlt:
            self.ansicht.gelenk_waehlen(self.gewaehlt)

    def _modell_geladen(self, _tri):
        if self.aktiv:
            self._an_viewer()

    # ---------- Aufbau ----------
    def _aufbauen(self):
        leeren(self.gelenk_liste)
        leeren(self.ergebnis_liste)
        self.karten = {}
        gl = self.info.get("gelenke", [])
        clips = self.info.get("clips", [])
        figur = bool(self.info.get("figur"))
        teile = []
        if gl:
            n_k = sum(1 for g in gl if g["art"] == "knochen")
            n_g = len(gl) - n_k
            if n_g:
                teile.append(f"{n_g} Gelenk{'e' if n_g != 1 else ''}")
            if n_k:
                teile.append(f"{n_k} Knochen")
        if clips:
            teile.append(f"{len(clips)} Animation{'en' if len(clips) != 1 else ''}")
        if self.info.get("fehler"):
            self.kopf.setText("Die Gelenke konnten nicht gelesen werden: " + str(self.info["fehler"]))
        elif teile:
            self.kopf.setText(" · ".join(teile) + (" · Figur mit Skelett. Ein Knochen-Regler beugt um die eigene "
                                                   "X-Achse (zum Ausprobieren, ohne Grenzen)." if figur else ""))
        else:
            self.kopf.setText("Dieses Modell hat keine Gelenke und keine Animationen. Bewegliche Teile entstehen über "
                              "Baugruppen (Teil mit „beweglich“) oder ein Skelett.")
        for g in gl:
            k = _GelenkKarte(g)
            k.gewaehlt.connect(self.waehle)
            k.wert.connect(self._wert_vom_regler)
            k.abfahren.connect(lambda n: self.ansicht.abfahren(n, 3.0))
            if g.get("fehlt_in_glb"):
                k.regler.setEnabled(False)
                k.b_fahren.setEnabled(False)
                k.hinweis.setText("steht in teile.json, fehlt aber in der GLB")
                k.hinweis.show()
            self.gelenk_liste.addWidget(k)
            self.karten[g["name"]] = k
        hat_gelenk = any(g["art"] != "knochen" for g in gl)
        self.a_gelenke.setVisible(bool(gl))
        self.b_alle.setEnabled(hat_gelenk)
        self.a_clips.setVisible(bool(clips))
        self.clip_wahl.clear()
        for c in clips:
            self.clip_wahl.addItem(f"{c['name']}  ·  {c['dauer_s']:.2f} s".replace(".", ","), c["name"])
        self.s_skelett.setVisible(figur)
        self.b_pruef_gelenk.setEnabled(hat_gelenk)
        self.b_pruef_alle.setEnabled(hat_gelenk)
        self.b_pruef_clip.setEnabled(bool(clips) and not figur)
        self.a_pruef.setVisible(hat_gelenk or (bool(clips) and not figur) or figur)
        self.pruef_status.setText("Für Figuren mit Skelett gibt es die Durchdringungsprüfung noch nicht." if figur and not hat_gelenk else "")
        self._clip_stand({"name": "", "zeit": 0, "dauer": 0, "laeuft": False})

    # ---------- Gelenke ----------
    def waehle(self, name: str | None):
        self.gewaehlt = None if name == self.gewaehlt else name
        for n, k in self.karten.items():
            k.setze_gewaehlt(n == self.gewaehlt)
        self.ansicht.gelenk_waehlen(self.gewaehlt)

    def stellung(self) -> dict[str, float]:
        return {n: k.wert_jetzt() for n, k in self.karten.items() if k.g["art"] != "knochen"}

    def setze(self, name: str, wert: float):
        """Gelenk stellen (Regler und 3D)."""
        k = self.karten.get(name)
        if k is None:
            return
        k.setze_wert(wert, still=False)

    def _wert_vom_regler(self, name, wert):
        self.ansicht.gelenk_setzen(name, wert)
        self._abhaengige_aktualisieren(name)

    def _wert_von_js(self, name, wert):
        k = self.karten.get(name)
        if k is not None:
            k.setze_wert(wert)
            self._abhaengige_aktualisieren(name)

    def _abhaengige_aktualisieren(self, von: str | None = None):
        from core.dienste.gelenke import untergrenze_bei
        for n, k in self.karten.items():
            ab = k.g.get("abhaengig")
            if not ab or not ab.get("von") or (von and ab["von"] != von):
                continue
            eltern = self.karten.get(ab["von"])
            lo = untergrenze_bei(k.g, eltern.wert_jetzt()) if eltern else None
            vorher = k.wert_jetzt()
            grenzen = k.setze_untergrenze(lo, ab["von"])
            self.ansicht.gelenk_grenzen(n, list(grenzen))
            if abs(k.wert_jetzt() - vorher) > 1e-9:          # Regler hat sich an die neue Grenze gehalten
                self.ansicht.gelenk_setzen(n, k.wert_jetzt())

    def _alle_abfahren(self):
        self.ansicht.abfahren(self.gewaehlt if self.gewaehlt and self.karten[self.gewaehlt].g["art"] != "knochen" else None, 3.0)

    def grundstellung(self):
        self.ansicht.gelenke_zurueck()
        for k in self.karten.values():
            k.setze_wert(0.0)
        self._abhaengige_aktualisieren()
        self.ansicht.teile_markieren([], [])

    # ---------- Clips ----------
    def _clip_play(self, neu=False):
        name = self.clip_wahl.currentData()
        if not name:
            return
        if self.b_play.property("laeuft") and not neu:
            self.ansicht.clip_pause(True)
            return
        for k in self.karten.values():
            k.setze_wert(0.0)
        self.ansicht.clip_tempo(self.tempo.currentData())
        self.ansicht.clip_schleife(True)                  # Prüfstand: zum Prüfen in Schleife (die Clip-Leiste zeigt das mit 🔁)
        self.ansicht.clip_spielen(name)
        self._setze_play(True)
        self._live_starten(name)

    def _clip_stopp(self):
        self.ansicht.clip_stopp()
        self._setze_play(False)
        self._live_aus()

    def _setze_play(self, laeuft: bool):
        self.b_play.setProperty("laeuft", laeuft)
        self.b_play.setText("❚❚ Pause" if laeuft else "▶ Abspielen")

    def _zeit_gezogen(self, v):
        if self._clip_dauer > 0:
            self.ansicht.clip_zeit(self._clip_dauer * v / 1000)

    def _clip_stand(self, st: dict):
        self._clip_dauer = float(st.get("dauer") or 0)
        z = float(st.get("zeit") or 0)
        self.clip_jetzt = {"name": st.get("name") or "", "zeit": z, "dauer": self._clip_dauer, "laeuft": bool(st.get("laeuft"))}
        if self.aktiv:
            self._live_zeigen()
        self.zeit.setText(f"{z:.2f} / {self._clip_dauer:.2f} s".replace(".", ","))
        if not self.zeitleiste.isSliderDown():
            self.zeitleiste.blockSignals(True)
            self.zeitleiste.setValue(int(1000 * z / self._clip_dauer) if self._clip_dauer else 0)
            self.zeitleiste.blockSignals(False)
        self._setze_play(bool(st.get("laeuft")))

    # ---------- Durchdringung ----------
    def pruefen(self, was: str, fertig=None):
        """was: gelenk | alle | clip. Läuft im Hintergrund; ``fertig(ergebnisse)`` danach (für Tests)."""
        if self.glb is None or self._pruefung_laeuft:
            return False
        luft = self.luft.value() / 100.0
        stellung = self.stellung()
        aufgaben = []
        if was == "clip":
            name = self.clip_wahl.currentData()
            if not name:
                return False
            aufgaben.append(("clip", name))
        else:
            namen = [self.gewaehlt] if was == "gelenk" and self.gewaehlt else \
                [n for n, k in self.karten.items() if k.g["art"] != "knochen" and not k.g.get("fehlt_in_glb")]
            if was == "gelenk" and not self.gewaehlt:
                self.pruef_status.setText("Erst ein Gelenk anklicken – oder „Alle Gelenke“ prüfen.")
                return False
            aufgaben += [("gelenk", n) for n in namen if self.karten[n].g["art"] != "knochen"]
        if not aufgaben:
            return False
        glb = self.glb
        # Bereich so, wie der Regler ihn gerade erlaubt (abhängige Grenzen, z. B. Rohr je nach Turmwinkel, eingeschlossen)
        bereiche = {n: (k.regler.minimum() / k.faktor, k.regler.maximum() / k.faktor) for n, k in self.karten.items()}
        self._pruefung_laeuft = len(aufgaben)
        self.ergebnisse = []
        leeren(self.ergebnis_liste)
        self.pruef_status.setText(f"Prüfe {len(aufgaben)} {'Bewegung' if len(aufgaben) == 1 else 'Bewegungen'} …")
        for b in (self.b_pruef_gelenk, self.b_pruef_alle, self.b_pruef_clip):
            b.setEnabled(False)

        def lauf(art, name):
            from core.dienste import gelenke
            if art == "clip":
                return gelenke.clip_pruefen(glb, name, 24, luft)
            von, bis = bereiche.get(name, (None, None))
            return gelenke.gelenk_pruefen(glb, name, None, luft, von=von, bis=bis, stellung=stellung)

        def zurueck(ok, erg, art=None, name=None):
            self._pruefung_laeuft -= 1
            if ok and glb == self.glb:
                self.ergebnisse.append(erg)
                self._ergebnis_zeigen(erg)
            elif not ok:
                self.ergebnis_liste.addWidget(_ErgebnisZeile({}, name or "?", str(erg), None))
            if self._pruefung_laeuft <= 0:
                self._pruefung_laeuft = 0
                schlecht = [e for e in self.ergebnisse if not e.get("frei")]
                self.pruef_status.setText("Alles frei." if not schlecht else
                                          f"{len(schlecht)} von {len(self.ergebnisse)} Bewegungen berühren etwas oder sind zu knapp – "
                                          "„Zeigen“ stellt die engste Stelle ein und färbt die Teile rot.")
                self._aufbauen_knoepfe()
                if schlecht:
                    self.zeigen(schlecht[0])
                if fertig:
                    fertig(list(self.ergebnisse))

        for art, name in aufgaben:
            self.hg.starte(lauf, art, name, fertig=lambda ok, e, a=art, n=name: zurueck(ok, e, a, n))
        return True

    def _aufbauen_knoepfe(self):
        hat_gelenk = any(k.g["art"] != "knochen" for k in self.karten.values())
        self.b_pruef_gelenk.setEnabled(hat_gelenk)
        self.b_pruef_alle.setEnabled(hat_gelenk)
        self.b_pruef_clip.setEnabled(bool(self.info.get("clips")) and not self.info.get("figur"))

    def _ergebnis_zeigen(self, erg: dict):
        text, ok = ergebnis_text(erg)
        if "clip" in erg:
            titel = f"Clip {erg['clip']}"
        else:
            titel = erg["gelenk"]
            if erg.get("stellung"):
                st = [f"{n} {wert_text(self.karten[n].g, v)}" for n, v in erg["stellung"].items()
                      if abs(v) > 1e-9 and n in self.karten]
                if st:
                    titel += "  (bei " + ", ".join(st) + ")"
        z = _ErgebnisZeile(erg, titel, text, ok)
        z.zeigen.connect(self.zeigen)
        self.ergebnis_liste.addWidget(z)

    def zeigen(self, erg: dict):
        """Schlechteste Stellung einstellen, betroffene Teile rot, Berührstellen als Punkte."""
        if "clip" in erg:
            i = self.clip_wahl.findData(erg["clip"])
            if i >= 0:
                self.clip_wahl.setCurrentIndex(i)
            self.ansicht.clip_spielen(erg["clip"])
            self.ansicht.clip_zeit(erg.get("schlechteste_zeit_s") or 0.0)
            self._setze_play(False)
        else:
            for n, v in (erg.get("stellung") or {}).items():
                if n in self.karten:
                    self.setze(n, v)
            if erg.get("schlechteste_pose") is not None:
                self.setze(erg["gelenk"], float(erg["schlechteste_pose"]))
            if self.gewaehlt != erg["gelenk"]:
                self.waehle(erg["gelenk"])
        betroffen = erg.get("betroffen") or []
        namen = sorted({b["teil"] for b in betroffen} | {b["gegen"] for b in betroffen if b.get("gegen")})
        punkte = [b["punkt"] for b in betroffen if b.get("punkt")]
        self.ansicht.teile_markieren(namen, punkte)

    # ---------- Durchdringung live im Clip (Prüfstand) ----------
    def _live_umgeschaltet(self, an: bool):
        if an and self.clip_jetzt.get("name"):
            self._live_starten(self.clip_jetzt["name"])
            self._live_zeigen()
        elif not an:
            self._live_aus()

    def _live_starten(self, name: str, fertig=None):
        """clip_pruefen für den gespielten Clip einmal im Hintergrund (Ergebnis je Clip gemerkt)."""
        if not self.s_live.isChecked() or not name or self.glb is None or self.info.get("figur"):
            return False
        if name in self._live:
            if fertig and self._live[name] is not None:
                fertig(self._live[name])
            return True
        self._live[name] = None
        glb, luft = self.glb, self.luft.value() / 100.0
        self.live_text.setText("prüft den Clip …")

        def lauf():
            from core.dienste import gelenke
            return gelenke.clip_pruefen(glb, name, 24, luft)

        def zurueck(ok, erg):
            if glb != self.glb:
                return
            self._live[name] = erg if ok else {"fehler": str(erg), "bilder": []}
            self._live_zeigen()
            if fertig:
                fertig(self._live[name])
        self.hg.starte(lauf, fertig=zurueck)
        return True

    def live_bild(self, name: str, zeit: float) -> dict | None:
        """Bild aus der Clip-Prüfung, das dem Zeitpunkt am nächsten liegt (oder None)."""
        erg = self._live.get(name)
        if not erg or not erg.get("bilder"):
            return None
        return min(erg["bilder"], key=lambda b: abs(float(b.get("zeit_s") or 0) - float(zeit)))

    def _live_zeigen(self):
        name = self.clip_jetzt.get("name")
        if not self.s_live.isChecked() or not name:
            return
        erg = self._live.get(name)
        if erg is None:
            return
        if erg.get("fehler"):
            self.live_text.setText("Prüfung nicht möglich: " + erg["fehler"])
            return
        b = self.live_bild(name, self.clip_jetzt.get("zeit", 0.0))
        if b is None:
            return
        luft = float(erg.get("luft_m") or 0)
        zeit = f"{float(b['zeit_s']):.2f} s".replace(".", ",")
        knapp = b.get("abstand_m") is not None and b["abstand_m"] < luft
        if b.get("schnitt") or knapp:
            partner = sorted({x["teil"] for x in erg.get("betroffen", []) if x.get("gegen") == b.get("teil")})
            namen = sorted({b["teil"]} | set(partner)) if b.get("teil") else partner
            text = (f"bei {zeit}: {b.get('teil') or '?'} " + ("schneidet " if b.get("schnitt") else "zu knapp an ")
                    + (", ".join(partner) or "ein anderes Teil"))
            self.live_text.setText(text)
            self.live_text.setStyleSheet(f"color: {FARBEN['bad'] if b.get('schnitt') else FARBEN['warn']};")
            stand = (tuple(namen), tuple(b.get("punkt") or ()))
            if stand != self._live_rot:
                self._live_rot = stand
                self.ansicht.teile_markieren(namen, [b["punkt"]] if b.get("punkt") else [])
        else:
            frei = "frei" if b.get("abstand_m") is None else f"frei, {_cm(b['abstand_m'])} Luft"
            self.live_text.setText(f"bei {zeit}: {frei}")
            self.live_text.setStyleSheet(f"color: {FARBEN['ok']};")
            if self._live_rot:
                self._live_rot = None
                self.ansicht.teile_markieren([], [])

    def _live_aus(self):
        self.live_text.setText("")
        if self._live_rot:
            self._live_rot = None
            self.ansicht.teile_markieren([], [])

    # ---------- Stand für Wünsche (Prüfstand) ----------
    def stand(self) -> tuple[dict[str, float], dict | None]:
        """(Gelenkstellungen, Clip {name, zeit} oder None) – was ein Wunsch aus dem Prüfstand speichert."""
        clip = dict(self.clip_jetzt) if self.clip_jetzt.get("name") else None
        return ({} if clip else self.stellung()), clip

    def pose_setzen(self, pose: dict | None):
        """Gespeicherte Pose wiederherstellen: Clip an der Stelle (angehalten) oder Gelenkstellungen."""
        pose = pose or {}
        if pose.get("art") == "clip" and pose.get("clip"):
            i = self.clip_wahl.findData(pose["clip"])
            if i >= 0:
                self.clip_wahl.setCurrentIndex(i)
            dauer = next((c["dauer_s"] for c in self.info.get("clips", []) if c["name"] == pose["clip"]), 0.0)
            t = {"ende": dauer, "mitte": dauer / 2, "anfang": 0.0}.get(pose.get("stelle"), float(pose.get("zeit") or 0))
            for k in self.karten.values():
                k.setze_wert(0.0)
            self.ansicht.clip_spielen(pose["clip"])
            self.ansicht.clip_zeit(t)
            self.clip_jetzt = {"name": pose["clip"], "zeit": t, "dauer": dauer, "laeuft": False}
            self._setze_play(False)
            self._live_starten(pose["clip"])
            return
        if self.clip_jetzt.get("name"):
            self._clip_stopp()
            self.clip_jetzt = {"name": "", "zeit": 0.0, "dauer": 0.0, "laeuft": False}
        self.grundstellung()
        for n, w in (pose.get("gelenke") or {}).items():
            self.setze(n, float(w))
