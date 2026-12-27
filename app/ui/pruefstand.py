"""🧪 Prüfstand in der 3D-Ansicht: Schadenszustände und Bewegungen der gezeigten Version durchprobieren und gleich
Rückmeldung geben.

Oben „⭕ Wunsch hier“ / „💬 Allgemeiner Wunsch“ mit dem Eingabefeld, darunter drei Teile – in einer Schublade neben der
Bühne (die 3D-Ansicht bleibt daneben groß sichtbar):

1. **Schadenszustände** – Chips je Zustand, der im Modell vorkommt (intakt, beschädigt, eingedrückt, umgeknickt, platt,
   zerbrochen). Ein Klick blendet die Zustandsknoten um (``KHR_node_visibility`` / ``extras.zustand``). Dazu je Zustand
   Dreiecke, Höhe, Grundfläche und die Prüfungen nach dem Format; Schalter für die Kollisionsboxen aus
   ``beilagen/zustaende.json`` (gelbes Drahtgitter) und farbig abgesetzte Bruchstücke. Daten: ``core.dienste.pruefstand``.
2. **Bewegung und Drehpunkte** – die Bewegungs-Ansicht (``app.ui.bewegung.BewegungPanel``) unverändert eingebettet:
   Gelenke mit Drehpunkt, Achse und Bereich, Regler, Clips mit Zeitleiste und Tempo, Durchdringung (auch live im Clip).
Dazu „Ansicht und Overlays“: die Ego-Kamera (👁 Ego, Augenhöhe 1,7 m) und die Stelle für weitere Einblendungen
(``overlay_hinzu``, z. B. ein Grundriss als Draufsicht).

3. **Feedback** – „Wunsch hier“ (oben) setzt eine Markierung, die Schadenszustand, Gelenkstellung bzw. Clip und Zeit und
   einen Bildausschnitt speichert; „Allgemeiner Wunsch“ ohne Stelle. Die Wunschliste darunter stellt beim Klick genau
   diesen Stand wieder her. Speichern und Wiederherstellen erledigt die 3D-Seite (``Ansicht3DSeite``).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from app import kern
from app.theme import FARBEN, GROESSE
from app.ui.aenderung_chips import AenderungsChips
from app.ui.bausteine import Schalter, knopf, label, mit_mikro, rahmen
from app.ui.hovercard import karte
from app.ui.panel_stil import Abschnitt, leeren

def _extras_erklaerung(z: dict) -> str:
    n = z.get("name", "")
    if n == "intakt":
        return "Fertiges, unbeschädigtes Modell: Wrack, Gerüst und Betriebsteile ausgeblendet."
    if n == "zerstoert":
        return "Wrack (extras.damage_only bzw. Knoten „Zerstoert“/„Destroyed“) ersetzt die genannten Teile."
    if n == "beschaedigt":
        return "Schaden-Zusatz (Knoten „Damage“) zusätzlich zum intakten Modell."
    if n.startswith("phase_"):
        return "Bauphase: alle Phasen bis hier und das Gerüst (extras.phase_*, build_only)."
    return f"Betriebszustand „{n}“ (extras.state_only mit state = „{n}“)."


ERKLAERUNG = {
    "intakt": "Unbeschädigt – der Basisknoten.",
    "beschaedigt": "Leicht beschädigt (Dellen, Kratzer, fehlende Kleinteile).",
    "eingedrueckt": "Eingedrückt, z. B. von einem Aufprall.",
    "umgeknickt": "Umgeknickt bzw. umgefallen.",
    "platt": "Plattgefahren bzw. zusammengedrückt.",
    "zerbrochen": "In Bruchstücke zerfallen (Kinder „Bruch_…“ mit Masseanteil).",
    "zerstoert": "Alter Endzustand „…_zerstoert“.",
}


def _m(v) -> str:
    return f"{float(v):.2f} m".replace(".", ",")


def _tausend(n) -> str:
    return f"{int(n):,}".replace(",", ".")


class PruefstandPanel(QWidget):
    """Inhalt der Schublade „Prüfstand“. ``aktivieren(glb)`` liest die Daten und zeigt Zustand intakt."""

    zustand_gewaehlt = Signal(str)            # Schadenszustand umgeschaltet
    wunsch_hier = Signal(bool)                # „Wunsch hier“ an/aus (Klick aufs Modell setzt die Stelle)
    wunsch_allgemein = Signal()
    wunsch_speichern = Signal()
    wunsch_abbrechen = Signal()               # KW1: ✕ / Abbrechen / Esc – Eingabe schließen, Stelle verwerfen
    wunsch_gewaehlt = Signal(dict)            # Klick auf einen Wunsch in der Liste → Stand wiederherstellen
    ego_umschalten = Signal(bool)             # „👁 Ego“ im Prüfstand (gleich wie der Knopf in der Werkzeugleiste)

    def __init__(self, ansicht, bewegung, hintergrund=None):
        super().__init__()
        self.ansicht = ansicht
        self.bewegung = bewegung
        self.hg = hintergrund
        self.aktiv = False
        self.glb = None
        self.daten: dict = {"zustaende": []}
        self.zustand = "intakt"
        self._chips: dict[str, object] = {}
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(14)
        self.kopf = label("", "dim", wort=True)
        l.addWidget(self.kopf)

        # Feedback oben (immer greifbar): „Wunsch hier“ / „Allgemeiner Wunsch“, darunter das Eingabefeld
        self.fb_leiste = rahmen("wunsch", "v", 6, (12, 10, 12, 10))
        self.stand_text = label("", "dim", wort=True)
        self.fb_leiste.layout().addWidget(self.stand_text)
        zk = QHBoxLayout()
        zk.setSpacing(8)
        self.b_hier = knopf("⭕  Wunsch hier", "werkzeug", checkbar=True, klick=lambda an: self.wunsch_hier.emit(bool(an)),
                            tip=("Wunsch hier", "Danach auf die Stelle am Modell klicken und schreiben, was sich ändern soll.",
                                 "", "Gespeichert werden Schadenszustand, Gelenkstellung bzw. Clip und Zeit und ein Bild."))
        zk.addWidget(self.b_hier)
        self.b_allgemein = knopf("💬  Allgemeiner Wunsch", "werkzeug", lambda: self.wunsch_allgemein.emit(),
                                 ("Allgemeiner Wunsch", "Ein Wunsch ohne Stelle am Modell – mit dem gleichen Zustand und der Stellung."))
        zk.addWidget(self.b_allgemein)
        zk.addStretch(1)
        self.fb_leiste.layout().addLayout(zk)
        self.neu_box = rahmen("leer", "v", 8, (0, 6, 0, 0))
        nb = self.neu_box.layout()
        self.neu_hinweis = label("", "warn", wort=True)
        kopf = QHBoxLayout()
        kopf.setSpacing(6)
        kopf.addWidget(self.neu_hinweis, 1)
        self.b_neu_weg = knopf("✕", "werkzeug", klick=lambda: self.wunsch_abbrechen.emit(),
                               tip=("Schließen", "Ohne Wunsch schließen – die gesetzte Stelle wird verworfen (auch Esc)."))
        self.b_neu_weg.setObjectName("b_wunsch_weg")
        kopf.addWidget(self.b_neu_weg, 0, Qt.AlignTop)
        nb.addLayout(kopf)
        self.neu_text = QLineEdit()
        self.neu_text.setPlaceholderText("Was soll sich ändern?")
        from app.ui.diktat_knopf import wache
        speichern = wache(self.neu_text, lambda: self.wunsch_speichern.emit(), lambda: self.b_speichern)
        self.neu_text.returnPressed.connect(speichern)
        nb.addWidget(mit_mikro(self.neu_text))
        self.neu_arten = AenderungsChips()
        nb.addWidget(self.neu_arten)
        from app.ui.vorbild_anhang import VorbildAnhang     # BW1: Vorbild-Bild(er) zum Wunsch
        self.neu_vorbild = VorbildAnhang()
        self.neu_vorbild.beobachte(self.neu_text)
        nb.addWidget(self.neu_vorbild)
        self.b_speichern = knopf("＋ Wunsch speichern", "primaer", klick=speichern)
        self.b_abbrechen = knopf("Abbrechen", klick=lambda: self.wunsch_abbrechen.emit(),
                                 tip=("Abbrechen", "Ohne Wunsch schließen – die gesetzte Stelle wird verworfen (auch Esc)."))
        zs = QHBoxLayout()
        zs.setSpacing(8)
        zs.addWidget(self.b_speichern, 1)
        zs.addWidget(self.b_abbrechen)
        nb.addLayout(zs)
        for taste in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(taste), self.neu_box, activated=self.b_speichern.click, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_Escape), self.neu_box, activated=lambda: self.wunsch_abbrechen.emit(),
                  context=Qt.WidgetWithChildrenShortcut)
        self.neu_box.hide()
        self.fb_leiste.layout().addWidget(self.neu_box)
        l.addWidget(self.fb_leiste)

        # Ansicht: Ego-Kamera und Overlays (Draufsicht, Grundriss … – Stelle für weitere Einblendungen)
        self.a_ansicht = Abschnitt("", "Ansicht und Overlays", "Ego-Kamera in Augenhöhe 1,7 m: WASD oder Pfeiltasten laufen "
                                   "(Umschalt = schneller), Maus ziehen sieht sich um, Esc führt zurück. „Wunsch hier“ "
                                   "funktioniert auch dort und merkt sich die Augenposition.")
        ak = QHBoxLayout()
        ak.setSpacing(8)
        self.b_ego = knopf("👣  Begehen (Ego)", "werkzeug", checkbar=True, klick=lambda an: self.ego_umschalten.emit(bool(an)),
                           tip=("Ego-Kamera", "Durch das Modell laufen wie im Ego-Modus eines Spiels (Augenhöhe 1,7 m).",
                                "", "WASD/Pfeile, Umschalt schneller, Maus ziehen = umsehen, Esc = zurück."))
        ak.addWidget(self.b_ego)
        ak.addStretch(1)
        self.a_ansicht.add(ak)
        # Overlays: weitere Einblendungen (z. B. Grundriss aus beilagen/grundriss.json als Draufsicht) hängen sich hier
        # über ``overlay_hinzu(widget)`` ein – je Overlay eine Zeile mit Schalter; der Viewer-Teil gehört in web/.
        self.overlay_liste = QVBoxLayout()
        self.overlay_liste.setSpacing(6)
        self.a_ansicht.add(self.overlay_liste)
        l.addWidget(self.a_ansicht)
        # Overlay „Grundriss zeigen“: nur, wenn die Version beilagen/grundriss.json hat (core/dienste/grundriss.py)
        self.grundriss_zeile = rahmen("leer", "v", 4, (0, 0, 0, 0))
        self.s_grundriss = Schalter("Grundriss zeigen")
        self.s_grundriss.toggled.connect(lambda _an: self._grundriss_zeigen())
        karte(self.s_grundriss, "Grundriss zeigen", "Zeichnet Wände, Öffnungen, Räume und Treppen aus "
              "beilagen/grundriss.json als Linien über das Modell, dazu Bühnen (gelb), Leitern (weiß), Standplätze "
              "(rosa) und Marker (türkis). Was die Grundriss-Prüfung bemängelt, ist rot.")
        self.grundriss_zeile.layout().addWidget(self.s_grundriss)
        self.grundriss_info = label("", "klein", wort=True)
        self.grundriss_zeile.layout().addWidget(self.grundriss_info)
        self.overlay_hinzu(self.grundriss_zeile)
        self.grundriss_zeile.hide()
        self._grundriss: dict | None = None

        # 1 Schadenszustände
        self.a_schaden = Abschnitt("", "Schadenszustände", "Klick auf einen Zustand blendet ihn im 3D ein. Objekte, die diesen "
                                   "Zustand nicht haben, bleiben intakt.")
        self.chip_rahmen = rahmen("leer", "fluss", 6, (0, 0, 0, 0))
        self.chip_gruppe = QButtonGroup(self)
        self.chip_gruppe.setExclusive(True)
        self.a_schaden.add(self.chip_rahmen)
        sch = QHBoxLayout()
        sch.setSpacing(16)
        self.s_boxen = Schalter("Kollisionsboxen")
        self.s_boxen.toggled.connect(lambda _an: self._boxen_zeigen())
        karte(self.s_boxen, "Kollisionsboxen", "Blendet die vorgeschlagenen Kollisionsboxen des gewählten Zustands aus "
              "beilagen/zustaende.json als gelbes Drahtgitter ein.")
        sch.addWidget(self.s_boxen)
        self.s_bruch = Schalter("Bruchstücke farbig")
        self.s_bruch.toggled.connect(lambda an: self.ansicht.bruch_farbig(an))
        karte(self.s_bruch, "Bruchstücke farbig", "Setzt jedes Bruchstück (extras.bruchstueck) in einer eigenen Farbe ab.")
        sch.addWidget(self.s_bruch)
        sch.addStretch(1)
        self.a_schaden.add(sch)
        self.kennzahl = label("", None, wort=True)
        self.kennzahl.setStyleSheet(f"font-size: {GROESSE['text']}px; font-weight: 700; color: {FARBEN['accent2']};")
        self.a_schaden.add(self.kennzahl)
        self.pruef_liste = QVBoxLayout()
        self.pruef_liste.setSpacing(3)
        self.a_schaden.add(self.pruef_liste)
        self.schaden_leer = label("", "text", wort=True)
        self.a_schaden.add(self.schaden_leer)
        l.addWidget(self.a_schaden)

        # 2 Bewegung und Drehpunkte (die Bewegungs-Ansicht, eingebettet)
        self.a_bewegung = Abschnitt("", "Bewegung und Drehpunkte",
                                    "Drehpunkte, Achsen und Bereiche im 3D, Regler je Gelenk, Clips abspielen. Grenzen aus der "
                                    "Datei (auch yaw_/pitch_min_deg …), sonst aus den Clips abgeleitet, sonst ±180°.")
        self.a_bewegung.add(bewegung)
        l.addWidget(self.a_bewegung)

        # 3 Wünsche aus dem Prüfstand (Klick stellt Zustand und Stellung wieder her)
        self.a_feedback = Abschnitt("", "Wünsche aus dem Prüfstand", "Jeder Wunsch merkt sich Schadenszustand, Stellung bzw. Clip "
                                    "und Zeit und einen Bildausschnitt. Ein Klick stellt genau das wieder her.")
        self.wunsch_liste = QVBoxLayout()
        self.wunsch_liste.setSpacing(6)
        self.a_feedback.add(self.wunsch_liste)
        self.wunsch_leer = label("Noch keine. Oben „⭕ Wunsch hier“ und dann aufs Modell klicken.", "klein", wort=True)
        self.a_feedback.add(self.wunsch_leer)
        l.addWidget(self.a_feedback)
        l.addStretch(1)
        ansicht.geladen.connect(self._modell_geladen)
        self._aufbauen()

    def overlay_hinzu(self, widget) -> None:
        """Weiteres Overlay (Schalter/Zeile) im Abschnitt „Ansicht und Overlays“ einhängen."""
        self.overlay_liste.addWidget(widget)

    def ego_zeigen(self, an: bool):
        if self.b_ego.isChecked() != bool(an):
            self.b_ego.blockSignals(True)
            self.b_ego.setChecked(bool(an))
            self.b_ego.blockSignals(False)

    # ---------- Ein/Aus ----------
    def aktivieren(self, glb):
        self.aktiv = True
        self.bewegung.aktivieren(glb)
        self.laden(glb)

    def deaktivieren(self):
        if not self.aktiv:
            return
        self.aktiv = False
        self.bewegung.deaktivieren()
        self.ansicht.schaden_setzen(self.grund(), self._plan(self.grund()))
        self.ansicht.kollisions_boxen([])
        self.ansicht.bruch_farbig(False)
        for s in (self.s_boxen, self.s_bruch):
            s.blockSignals(True)
            s.setChecked(False)
            s.blockSignals(False)
        self.b_hier.setChecked(False)
        self.neu_box.hide()
        self.neu_vorbild.leeren()
        self.zustand = self.grund()
        self.s_grundriss.blockSignals(True)
        self.s_grundriss.setChecked(False)
        self.s_grundriss.blockSignals(False)
        self.ansicht.grundriss_linien([])

    def laden(self, glb, anwenden=True):
        from pathlib import Path
        glb = Path(glb) if glb else None
        neu = glb != self.glb
        self.glb = glb
        if neu:
            ok, d = kern.rufe("pruefstand.schaden_lesen", glb) if glb is not None and glb.is_file() else (False, "keine GLB")
            self.daten = d if ok else {"zustaende": [], "fehler": d}
            if self.zustand not in self.namen():
                self.zustand = self.grund()
            self._aufbauen()
            self._grundriss = None
            hat = self._grundriss_pfad() is not None
            self.grundriss_zeile.setVisible(hat)
            if not hat and self.s_grundriss.isChecked():
                self.s_grundriss.blockSignals(True)
                self.s_grundriss.setChecked(False)
                self.s_grundriss.blockSignals(False)
        if self.aktiv and anwenden:
            self._an_viewer()

    def _plan(self, name: str) -> dict | None:
        z = self.eintrag(name)
        return z.get("plan") if z else None

    def _an_viewer(self):
        self.ansicht.schaden_setzen(self.zustand, self._plan(self.zustand))
        self.ansicht.bruch_farbig(self.s_bruch.isChecked())
        self._boxen_zeigen()
        self._grundriss_zeigen()

    # ---------- Overlay: Grundriss ----------
    def _grundriss_pfad(self):
        if self.glb is None:
            return None
        p = self.glb.parent / "beilagen" / "grundriss.json"
        return p if p.is_file() else None

    def _grundriss_zeigen(self):
        """Linien der Grundriss-Beilage über das Modell (Fehler der Prüfung rot) bzw. wieder ausblenden."""
        if not (self.aktiv and self.s_grundriss.isChecked() and self._grundriss_pfad() is not None):
            self.ansicht.grundriss_linien([])
            if self._grundriss_pfad() is not None:
                self.grundriss_info.setText("")
            return
        if self._grundriss is None:
            ok, d = kern.rufe("grundriss.overlay_der_version", self.glb.parent)
            self._grundriss = d if ok and d else {"linien": [], "fehler_text": str(d) if not ok else "keine Beilage"}
        g = self._grundriss
        self.ansicht.grundriss_linien(g.get("linien") or [])
        if g.get("fehler_text"):
            self.grundriss_info.setText(f"⚠ Grundriss nicht lesbar: {g['fehler_text']}")
        else:
            n, rot = len(g.get("linien") or []), int(g.get("fehler") or 0)
            self.grundriss_info.setText(f"{n} Linienzüge" + (f" · {rot} rot (laut Prüfung fehlerhaft)" if rot else
                                                             " · Prüfung ohne Fehler"))

    def _modell_geladen(self, _tri):
        if self.aktiv:
            self._an_viewer()

    # ---------- Schadenszustände ----------
    def namen(self) -> list[str]:
        return [z["name"] for z in self.daten.get("zustaende", [])]

    def grund(self) -> str:
        """Grundzustand des Modells: intakt bzw. der erste Zustand (z. B. „aus“ bei eigenen Zustandsnamen)."""
        n = self.namen()
        return "intakt" if not n or "intakt" in n else n[0]

    def eintrag(self, name: str | None = None) -> dict | None:
        name = name or self.zustand
        return next((z for z in self.daten.get("zustaende", []) if z["name"] == name), None)

    def _aufbauen(self):
        for b in list(self._chips.values()):
            self.chip_gruppe.removeButton(b)
        leeren(self.chip_rahmen.layout())
        self._chips = {}
        zs = self.daten.get("zustaende", [])
        for z in zs:
            ok = z.get("ok", True)
            b = knopf(("" if ok else "⚠ ") + z.get("text", z["name"]), "werkzeug", checkbar=True)
            b.setObjectName("schaden_" + z["name"])
            b.clicked.connect(lambda _=False, n=z["name"]: self.zustand_waehlen(n))
            karte(b, z.get("text", z["name"]), (_extras_erklaerung(z) if z.get("art") == "extras" else ERKLAERUNG.get(z["name"], "Zustand aus der Datei.")),
                  "", f"{_tausend(z['dreiecke'].get('lod0', 0))} Dreiecke · Höhe {_m(z.get('hoehe_max', 0))}")
            self.chip_gruppe.addButton(b)
            self.chip_rahmen.layout().addWidget(b)
            self._chips[z["name"]] = b
        hat = bool(zs)
        for w in (self.chip_rahmen, self.s_boxen, self.s_bruch, self.kennzahl):
            w.setVisible(hat)
        self.s_bruch.setVisible(any(z.get("bruchstuecke") for z in zs))
        self.s_boxen.setVisible(any(z.get("kollision") for z in zs))
        if self.daten.get("fehler"):
            self.schaden_leer.setText("Die Zustände konnten nicht gelesen werden: " + str(self.daten["fehler"]))
        elif not hat:
            self.schaden_leer.setText("Dieses Modell hat keine Schadenszustände. Sie stehen als Geschwisterknoten "
                                      "„<name>_beschaedigt“, „…_platt“ usw. mit extras.zustand in der GLB.")
        else:
            n_obj = len(self.daten.get("objekte", []))
            teile = [f"{n_obj} Objekt{'e' if n_obj != 1 else ''} mit Zuständen"] if n_obj else []
            if self.daten.get("extras_zustaende") or any(z.get("plan_quelle") == "werkzeug" for z in zs):
                teile.append("Zustände über extras bzw. Knotennamen (damage_only, build_only, phase_*, state_only, "
                             "Damage/Destroyed)" + (" – Sichtbarkeit vom Schaden-Werkzeug" if self.daten.get("plaene_werkzeug") else ""))
            if not self.daten.get("beilage"):
                teile.append("keine beilagen/zustaende.json")
            if self.daten.get("beilage_fehler"):
                teile.append(self.daten["beilage_fehler"])
            self.schaden_leer.setText(" · ".join(teile))
        self._chip_markieren()
        self._kennzahlen()
        self._kopf()

    def _kopf(self):
        n = len(self.daten.get("zustaende", []))
        g = len([x for x in self.bewegung.info.get("gelenke", []) if x.get("art") != "knochen"])
        c = len(self.bewegung.info.get("clips", []))
        teile = []
        if n:
            teile.append(f"{n} Schadenszustände")
        if g:
            teile.append(f"{g} Gelenk{'e' if g != 1 else ''}")
        if c:
            teile.append(f"{c} Clip{'s' if c != 1 else ''}")
        self.kopf.setText(("Prüfstand für die gezeigte Version: " + " · ".join(teile) + ".") if teile else
                          "Prüfstand für die gezeigte Version. Dieses Modell hat weder Schadenszustände noch Gelenke oder Clips.")

    def _chip_markieren(self):
        b = self._chips.get(self.zustand)
        if b is not None and not b.isChecked():
            b.setChecked(True)

    def _kennzahlen(self):
        leeren(self.pruef_liste)
        z = self.eintrag()
        if z is None:
            self.kennzahl.setText("")
            return
        d = z.get("dreiecke") or {}
        tri = " / ".join(_tausend(d[k]) for k in ("lod0", "lod1", "lod2") if d.get(k) is not None)
        gf = z.get("grundflaeche") or [0, 0]
        dm = (z.get("dreiecke_modell") or {}).get("lod0")
        self.kennzahl.setText(f"{z.get('text', z['name'])}: {tri} Dreiecke{' (LOD0/1/2)' if len(d) > 1 else ''} · "
                              f"Höhe {_m(z.get('hoehe_max', 0))} · Grundfläche "
                              + f"{gf[0]:.2f} × {gf[1]:.2f} m".replace(".", ",")
                              + (f"\nganzes Modell so sichtbar: {_tausend(dm)} Dreiecke" if dm and dm != d.get("lod0") else ""))
        gesamt = self.daten.get("pruefung_gesamt") or []
        liste = list(z.get("pruefung", []))
        if gesamt:
            liste += [{"ok": None, "text": "— Gesamtprüfung des Schaden-Werkzeugs (alle Zustände und LODs):", "kopf": True}] + gesamt
        if z.get("kollision_vorschlag"):
            liste.append({"ok": None, "text": "Kollisionsboxen: Vorschlag des Werkzeugs (keine beilagen/zustaende.json)"})
        for p in liste:
            if p.get("kopf"):
                self.pruef_liste.addWidget(label(p["text"], "klein", wort=True))
                continue
            ok = p.get("ok")
            farbe = FARBEN["ok"] if ok is True else (FARBEN["bad"] if ok is False else FARBEN["warn"])
            zl = QHBoxLayout()
            zl.setSpacing(6)
            punkt = QLabel("✓" if ok is True else ("✗" if ok is False else "!"))
            punkt.setStyleSheet(f"color: {farbe}; font-weight: 800;")
            punkt.setFixedWidth(14)
            zl.addWidget(punkt, 0, Qt.AlignTop)
            zl.addWidget(label(p.get("text", ""), "klein", wort=True), 1)
            self.pruef_liste.addLayout(zl)

    def _boxen_zeigen(self):
        z = self.eintrag()
        if not self.s_boxen.isChecked() or z is None:
            self.ansicht.kollisions_boxen([])
            return
        boxen = [b for b in (kern.wert("pruefstand.kollision_welt", x, standard=None) for x in z.get("kollision", [])) if b]
        self.ansicht.kollisions_boxen(boxen)

    def zustand_waehlen(self, name: str) -> bool:
        """Schadenszustand zeigen (auch für Tests und Wiederherstellen)."""
        if name not in self.namen():
            name = self.grund()
        self.zustand = name
        self._chip_markieren()
        self.ansicht.schaden_setzen(name, self._plan(name))
        self._boxen_zeigen()
        self._kennzahlen()
        self.zustand_gewaehlt.emit(name)
        return True

    # ---------- Feedback ----------
    def stand_zeigen(self, text: str):
        self.stand_text.setText("Ein Wunsch merkt sich jetzt: " + (text or "intakt, Grundstellung") + ".")

    def wuensche_zeigen(self, marken: list[dict], aktiv_fn=None, vd=None):
        """Wünsche aus dem Prüfstand (mit Zustand bzw. Pose) – Klick stellt ihren Stand wieder her.
        ``vd``: Versionsordner (für die Vorbild-Bilder, BW1)."""
        leeren(self.wunsch_liste)
        eigene = [m for m in marken if m.get("zustand") or (m.get("pose") or {}).get("quelle") == "pruefstand"
                  or (m.get("kamera") or {}).get("ego")]
        self.wunsch_leer.setVisible(not eigene)
        if not eigene:
            return
        for m in eigene:
            f = rahmen("wunsch", "v", 4, (10, 8, 10, 8))
            oben = QHBoxLayout()
            oben.setSpacing(8)
            nr = label("💬" if not m.get("punkt") else str(m.get("nr", "")), "nr",
                       erledigt="true" if m.get("erledigt") else "false")
            nr.setFixedSize(24, 24)
            nr.setAlignment(Qt.AlignCenter)
            oben.addWidget(nr, 0, Qt.AlignTop)
            oben.addWidget(label(m.get("text", ""), "durchgestrichen" if m.get("erledigt") else "text", wort=True), 1)
            f.layout().addLayout(oben)
            st = kern.wert("pruefstand.pose_text", m.get("pose"), m.get("zustand"), standard="")
            if (m.get("kamera") or {}).get("ego"):
                st = (st + " · " if st else "") + "👁 Ego-Kamera"
            if st:
                zl = label("🧪 " + st, "dim", wort=True)
                zl.setContentsMargins(32, 0, 0, 0)
                f.layout().addWidget(zl)
            if m.get("vorbilder"):                                 # BW1: Vorbild-Bilder (Klick vergrößert)
                from app.ui.vorbild_anhang import vorbild_zeile
                vz = vorbild_zeile(vd, m["vorbilder"], 48, 32)
                if vz is not None:
                    f.layout().addWidget(vz)
            f.setCursor(Qt.PointingHandCursor)
            karte(f, f"Wunsch {m.get('nr', '')}", "Klick stellt Zustand und Stellung dieses Wunsches wieder her"
                  + (" und springt zum Blickwinkel." if m.get("kamera") else "."))
            f.mousePressEvent = lambda _e, mm=m: self.wunsch_gewaehlt.emit(mm)
            self.wunsch_liste.addWidget(f)
