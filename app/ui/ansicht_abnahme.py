"""Entscheiden: ruhige Übersicht aller Modelle, die auf dein Urteil warten.

Einfachklick auf eine Kachel wählt sie aus und zeigt rechts eine große Vorschau (nichts springt, die Kacheln bleiben an ihrem Platz).
Doppelklick auf eine Kachel oder auf das große Bild öffnet die 3D-Ansicht. Entschieden wird nur dort (Passt so / Nachbessern / Verwerfen),
über dieselbe Logik wie überall (``app.ui.entscheidung``). Abnehmen kann nur Timo hier im Programm, nie die KI.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QFrame, QHBoxLayout, QInputDialog, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app import kern
from app.theme import FARBEN, STATUS_FARBEN
from app.ui import entscheidung, faul
from app.ui.bausteine import h2, h3, knopf, label
from app.ui.deko import CYAN, MAGENTA, ORANGE, Flaeche, FlowLayout, alpha, organisch, sechseck
from app.ui.entscheidung import ENTSCHIEDEN, WARTET, fortschritt, versionen_uebersicht, wartende_versionen  # noqa: F401  (Name bleibt hier importierbar)
from app.ui.hovercard import karte
from app.ui.versionsvergleich import vergleichstext
from app.ui.panel_stil import AmpelChip, BildFeld, Fortschritt, GrosserKnopf, Kachel, VorherNachher, _FlaechenKnopf, _Punkt, leeren
from app.ui.deko import KugelWidget
from PySide6.QtWidgets import QStackedWidget

# Kurznamen der Prüfpunkte für die Mini-Ampel (voller Text steht im Tooltip)
KURZ = {"GLB vorhanden": "Datei", "Dreiecke im Budget": "Budget", "Maße laut Auftrag": "Maße", "Lizenz gesetzt": "Lizenz",
        "Maß hoehe": "Höhe", "Maß grundriss": "Grund"}

KACHEL_BREITE = 224
VORSCHAU_BREITE = 430
WECHSEL_MS = 3500          # automatisch weiterblättern, wenn es mehrere Vorschaubilder gibt


def _tausend(n) -> str:
    return f"{int(n):,}".replace(",", ".")


def _meter(v) -> str:
    return f"{v:.2f}".replace(".", ",")


def kachel_daten(kontext, v: dict) -> dict:
    """Alles, was eine Kachel über eine wartende Version zeigt (ohne Oberfläche, gut testbar)."""
    z = entscheidung.zu_ziel(kontext, v["bereich"], v["modell"], v["version"])
    vd = z.version_dir()
    man = kern.wert("versionen.manifest_lesen", vd, standard={}) if vd else {}
    gi = kern.wert("glb.info", vd / "modell.glb", standard=None) if vd and (vd / "modell.glb").is_file() else None
    tri = (gi or {}).get("dreiecke", man.get("dreiecke"))
    masse = (gi or {}).get("masse") or man.get("masse_m")
    a = entscheidung.auftrag_zum_modell(z)
    ziel = kontext.budgets().get(v["bereich"]) or (a or {}).get("max_dreiecke")
    quelle = {"ki": "KI (TRELLIS.2)", "skript": "Skript (Blender)", "hand": "von Hand", "fremd": "Fremd/Bestand"}.get(
        man.get("quelle", ""), man.get("quelle", "–"))
    return {"vd": vd, "tri": tri, "ziel": ziel, "masse": masse, "auftrag": a, "gemacht_von": quelle,
            "pruef": kern.wert("versionen.pruefliste", kontext.projekt, a["id"] if a else None, vd, standard=[]) if vd else [],
            "marken": entscheidung.offene_markierungen(vd), "anmerkung": "" if man.get("status") == "abgenommen" else entscheidung.anmerkung(vd),
            "anweisung": ((a or {}).get("beschreibung") or "").strip(),
            "offene": entscheidung.offene_anmerkungen(vd.parent.parent if vd else None),
            "vorab": entscheidung.vorab_info(z)}                         # VL1: Spiel hat eine Vorabfassung


# ---------------------------------------------------------------------------------------------- Leerzustand (LE1: schlanke Zeile)
KNETEN_TIPP = ("Öffnet die Werkstatt. Dort ziehst du ein eigenes Bild hinein (Foto, Zeichnung, Konzept) und drückst „Kneten!“ – "
               "die lokale KI macht daraus ein 3D-Modell. Ist es fertig, wartet es hier auf dein Urteil.")


class _LeerZustand(Flaeche):
    """Alles entschieden (LE1): eine schlanke Zeile „✓ Alles entschieden · 12 von 12“, daneben klein und gedimmt, was
    noch unterwegs ist (reine Info). Ein Knopf „👉 Braucht dich (n)“ erscheint nur, wenn Timo etwas tun muss
    (app/ui/braucht_dich.py); „🖐️ Eigenes Bild kneten …“ bleibt als kleiner Knopf, die Erklärung steht im Tooltip."""

    def __init__(self, fenster, kontext, zur_werkstatt):
        super().__init__("karte")
        self.setObjectName("leer_zeile")
        senk = QVBoxLayout(self)
        senk.setContentsMargins(16, 8, 12, 8)
        senk.setSpacing(6)
        self._reihe = QHBoxLayout()
        self._reihe.setSpacing(12)
        senk.addLayout(self._reihe)
        self._reihe2 = QHBoxLayout()                          # schmal: die Knöpfe rutschen in eine zweite Zeile
        senk.addLayout(self._reihe2)
        self.titelblock = QWidget()
        tb = QVBoxLayout(self.titelblock)
        tb.setContentsMargins(0, 0, 0, 0)
        tb.setSpacing(0)
        self.titel = label("", "fett")
        self.titel.setObjectName("leer_titel")
        self.titel.setStyleSheet("QLabel#leer_titel { color: #ffffff; font-size: 16px; font-weight: 700; }")
        tb.addWidget(self.titel)
        self.unterwegs = label("", "klein")                   # „Unterwegs: 3 bei der KI · 2 werden geknetet“ (nur Info)
        self.unterwegs.setToolTip("Läuft von selbst – hier musst du nichts tun. Alles steht auf der Auftragstafel.")
        tb.addWidget(self.unterwegs)
        self._reihe.addWidget(self.titelblock, 0)
        self._reihe.addStretch(1)
        self.knoepfe = QWidget()
        kl = QHBoxLayout(self.knoepfe)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.setSpacing(8)
        from app.ui.braucht_dich import BrauchtDichKnopf
        self.b_braucht = BrauchtDichKnopf(fenster, kontext)
        kl.addWidget(self.b_braucht)
        self.b_braucht.geaendert.connect(self._unterwegs_zeigen)
        self.b_werkstatt = knopf("🖐️ Eigenes Bild kneten …", "werkzeug", zur_werkstatt, ("Eigenes Bild in 3D kneten", KNETEN_TIPP))
        kl.addWidget(self.b_werkstatt)
        self._reihe.addWidget(self.knoepfe, 0)
        self._zweizeilig = False
        self.st: dict = {}

    def _ordnen(self):
        """Passt die Zeile nicht in die Breite (schmale linke Spalte), stehen die Knöpfe darunter – nichts wird abgeschnitten."""
        m = self.layout().contentsMargins()
        braucht = (m.left() + m.right() + self.titelblock.sizeHint().width() + self._reihe.spacing() + 24
                   + self.knoepfe.sizeHint().width())
        zwei = braucht > self.width()
        if zwei == self._zweizeilig:
            return
        self._zweizeilig = zwei
        (self._reihe if zwei else self._reihe2).removeWidget(self.knoepfe)
        if zwei:
            self._reihe2.addWidget(self.knoepfe, 0, Qt.AlignLeft)
        else:
            self._reihe.addWidget(self.knoepfe, 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._ordnen()

    def zweizeilig(self) -> bool:
        return self._zweizeilig

    def setze(self, fertig: int, gesamt: int, projekt: str | None = None):
        if gesamt:
            self.titel.setText(f"✓ Alles entschieden · {fertig} von {gesamt}")
        else:
            self.titel.setText("✓ Gerade wartet nichts auf dich")
        self.b_braucht.aktualisieren(projekt)

    def _unterwegs_zeigen(self, st: dict):
        from app.ui.braucht_dich import unterwegs_zeile
        self.st = st
        z = unterwegs_zeile(st.get("unterwegs") or {})
        self.unterwegs.setText(z)
        self.unterwegs.setVisible(bool(z))
        self._ordnen()


# ---------------------------------------------------------------------------------------------- „Schon entschieden“: Filter
ARTEN = (("vorab", "🔄 Vorab geliefert"), ("zurueck", "Zurückgegeben"), ("abgenommen", "Abgenommen"),
         ("bereitgestellt", "Bereitgestellt"), ("verworfen", "Verworfen"))
VORAB_TITEL = "🔄 Vorab geliefert – in Arbeit"         # VL1: eigene Gruppe über „Schon entschieden“
GEPARKT_TITEL = "🅿️ Geparkt"                            # PK1: zur Seite gelegt – eingeklappte Gruppe unter „Wartet auf dich“
GEPARKT_TIPP = ("Diese Modelle hast du zur Seite gelegt: Sie warten nicht auf dich und niemand arbeitet daran. "
                "Zurückholen: Rechtsklick auf die Kachel → „▶ Weiterarbeiten“ (oder in der Auftragstafel).")
SORTIERUNGEN = (("neueste", "Neueste zuerst"), ("aelteste", "Älteste zuerst"), ("name", "Name A–Z"), ("ort", "Projekt / Bereich"))
LETZTE_N = 8                # so viele Abgenommene/Bereitgestellte zeigt die Übersicht, solange „alle zeigen“ aus ist
GEKLAPPT = ("abgenommen", "bereitgestellt")
FILTER_SCHLUESSEL = "entscheiden_filter"
FILTER_STANDARD = {"arten": [a for a, _ in ARTEN], "projekte": "aktuell", "bereich": "", "sortierung": "neueste", "alle_zeigen": False,
                   "arten_bekannt": [a for a, _ in ARTEN]}


def filter_laden() -> dict:
    """Gespeicherter Filter (Einstellungen des Nutzers in ``oberflaeche.json``), fehlende Teile vom Standard."""
    from app import merker
    f = dict(FILTER_STANDARD)
    gespeichert = merker.wert(FILTER_SCHLUESSEL, {})
    if isinstance(gespeichert, dict):
        f.update({k: v for k, v in gespeichert.items() if k in FILTER_STANDARD})
        if "arten" in gespeichert:                 # VL1: neue Arten (z. B. „vorab“) sind beim gespeicherten Filter erst einmal an
            bekannt = set(gespeichert.get("arten_bekannt") or ("zurueck", "abgenommen", "bereitgestellt", "verworfen"))
            f["arten"] = [a for a, _ in ARTEN if a in set(f["arten"]) or a not in bekannt]
    f["arten_bekannt"] = [a for a, _ in ARTEN]
    return f


def filter_speichern(f: dict) -> None:
    from app import merker
    merker.setze(FILTER_SCHLUESSEL, {k: f.get(k, v) for k, v in FILTER_STANDARD.items()})


def art_von(v: dict) -> str:
    """Wie wurde entschieden? verworfen / vorab (VL1: das Spiel hat eine Vorabfassung, das Modell ist weiter in Arbeit) /
    bereitgestellt (abgenommen und ausgeliefert) / abgenommen / zurueck."""
    if v.get("modell_status") == "verworfen":
        return "verworfen"
    if v.get("vorab_info"):
        return "vorab"
    if v.get("status") == "abgenommen":
        return "bereitgestellt" if v.get("modell_status") == "bereitgestellt" else "abgenommen"
    return "zurueck"


def gewaehlte_projekte(f: dict, aktuell: str, alle: list[str]) -> list[str]:
    """Projekt-IDs laut Filter: „aktuell“, „alle“ oder eine Liste (nur noch vorhandene; leer = aktuelles)."""
    p = f.get("projekte", "aktuell")
    if p == "alle":
        return list(alle)
    if isinstance(p, list):
        auswahl = [x for x in p if x in alle]
        if auswahl:
            return auswahl
    return [aktuell] if aktuell else []


class _ProjektSicht:
    """Minimaler Kontext für ``versionen_uebersicht`` eines anderen Projekts (nur lesen)."""

    def __init__(self, pid: str):
        self.projekt = pid

    def baum(self) -> dict:
        return kern.wert("projekte.baum", self.projekt, standard={"bereiche": []})


def entschiedene(kontext, projekte: list[str], namen: dict | None = None) -> list[dict]:
    """Alle entschiedenen Modelle der Projekte (neueste Version je Modell) mit ``projekt``, ``projekt_name``, ``art``, ``zeit``.
    ``zeit`` ist der letzte Stand des Manifests (bei Abnahme/Rückgabe geschrieben) – Grundlage für „neueste zuerst“."""
    namen = namen or {}
    out = []
    for pid in projekte:
        sicht = kontext if pid == kontext.projekt else _ProjektSicht(pid)
        vorab = kern.wert("lieferung.vorab_modelle", pid, standard={}) or {}          # VL1
        for v in versionen_uebersicht(sicht, mit_verworfen=True):
            if not (v["status"] in ENTSCHIEDEN or v["modell_status"] == "verworfen"):
                continue
            if vorab.get(v["modell"]):
                v = dict(v, vorab_info=vorab[v["modell"]])
            ok, md = kern.rufe("projekte.modell_pfad", pid, v["bereich"], v["modell"])
            try:
                zeit = (md / "versionen" / f"v{v['version']}" / "manifest.json").stat().st_mtime if ok else 0.0
            except OSError:
                zeit = 0.0
            out.append(dict(v, projekt=pid, projekt_name=namen.get(pid, pid), art=art_von(v), zeit=zeit))
    return out


def _passt_suche(v: dict, suche: str) -> bool:
    s = suche.strip().lower()
    return not s or any(s in str(v.get(k, "")).lower() for k in ("name", "modell", "bereich_name", "projekt_name"))


def filtern(liste: list[dict], f: dict, suche: str = "") -> tuple[list[dict], int, dict]:
    """Wendet den Filter an. Liefert (gezeigte, versteckte Abgenommene/Bereitgestellte, Anzahl je Art).
    Die Zahlen je Art gelten nach Bereich und Suche (damit die Chips sagen, wie viele es jeweils gibt)."""
    vor = [v for v in liste if (not f.get("bereich") or v.get("bereich_name") == f["bereich"]) and _passt_suche(v, suche)]
    anzahl = {a: sum(1 for v in vor if v["art"] == a) for a, _ in ARTEN}
    arten = set(f.get("arten") or [])
    treffer = [v for v in vor if v["art"] in arten]
    versteckt = 0
    if not f.get("alle_zeigen") and not suche.strip():
        geklappt = sorted((v for v in treffer if v["art"] in GEKLAPPT), key=lambda v: v.get("zeit", 0), reverse=True)
        weg = {id(v) for v in geklappt[LETZTE_N:]}
        versteckt = len(weg)
        treffer = [v for v in treffer if id(v) not in weg]
    s = f.get("sortierung", "neueste")
    if s == "aelteste":
        treffer.sort(key=lambda v: v.get("zeit", 0))
    elif s == "name":
        treffer.sort(key=lambda v: v["name"].lower())
    elif s == "ort":
        treffer.sort(key=lambda v: (v.get("projekt_name", "").lower(), v["bereich_name"].lower(), v["name"].lower()))
    else:
        treffer.sort(key=lambda v: v.get("zeit", 0), reverse=True)
    return treffer, versteckt, anzahl


class FilterLeiste(QWidget):
    """Filter über „Schon entschieden“: Chips je Art, Projekt-Auswahl, Bereich, Suche, Sortierung. Meldet ``geaendert``."""

    geaendert = Signal()

    def __init__(self, f: dict):
        super().__init__()
        self.f = dict(f)
        self._projekte: list[dict] = []
        self._still = False
        fl = FlowLayout(self, 8)
        self.chips: dict = {}
        for art, name in ARTEN:
            b = knopf(name, "chip", checkbar=True,
                      tip=(name, "Ein- oder ausblenden. Abgenommene und Bereitgestellte zeigt die Übersicht nur die letzten "
                                 f"{LETZTE_N}, bis du „alle zeigen“ wählst." if art in GEKLAPPT else "Ein- oder ausblenden."))
            b.setChecked(art in self.f["arten"])
            b.toggled.connect(self._arten_neu)
            fl.addWidget(b)
            self.chips[art] = b
        from PySide6.QtWidgets import QComboBox, QLineEdit, QMenu
        self.b_projekte = knopf("Projekt: aktuelles ▾", "werkzeug", None,
                                ("Projekte", "Welche Projekte die Übersicht zeigt: das aktuelle, alle oder eine Auswahl. "
                                 "Bei mehreren trägt jede Karte ein Projekt-Schild; ein Klick darauf wechselt ins Projekt."))
        self.menue = QMenu(self)
        self.menue.aboutToShow.connect(self._menue_bauen)
        self.b_projekte.setMenu(self.menue)
        fl.addWidget(self.b_projekte)
        self.bereich = QComboBox()
        self.bereich.setToolTip("Nur einen Bereich zeigen")
        self.bereich.currentIndexChanged.connect(self._bereich_neu)
        fl.addWidget(self.bereich)
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("🔍 Suchen …")
        self.suche.setClearButtonEnabled(True)
        self.suche.setFixedWidth(180)
        self.suche.setToolTip("Sucht in Modellname, Bereich und Projekt. Beim Suchen werden alle Treffer gezeigt.")
        self.suche.textChanged.connect(lambda _: self._melde(speichern=False))
        fl.addWidget(self.suche)
        self.sortierung = QComboBox()
        for key, name in SORTIERUNGEN:
            self.sortierung.addItem(name, key)
        self.sortierung.setCurrentIndex(max(0, self.sortierung.findData(self.f["sortierung"])))
        self.sortierung.setToolTip("Reihenfolge der Karten")
        self.sortierung.currentIndexChanged.connect(self._sortierung_neu)
        fl.addWidget(self.sortierung)

    # ---------- von außen ----------
    def setze_daten(self, projekte: list[dict], bereiche: list[str], anzahl: dict):
        """Projektliste, verfügbare Bereiche und Zahlen je Art (ohne ``geaendert`` auszulösen)."""
        self._still = True
        self._projekte = projekte
        from PySide6.QtGui import QFont, QFontMetrics
        for art, name in ARTEN:
            b = self.chips[art]
            b.setText(f"{name} ({anzahl.get(art, 0)})")
            fett = QFont(b.font())                           # angehakt ist die Schrift fetter: Breite danach bemessen
            fett.setWeight(QFont.ExtraBold)
            b.setMinimumWidth(QFontMetrics(fett).horizontalAdvance(b.text()) + 32)
        gewaehlt = self.f.get("bereich", "")
        self.bereich.clear()
        self.bereich.addItem("Alle Bereiche", "")
        for b in bereiche:
            self.bereich.addItem(b, b)
        i = self.bereich.findData(gewaehlt)
        self.bereich.setCurrentIndex(i if i >= 0 else 0)
        self.b_projekte.setText(self._projekt_text())
        self._still = False

    def _projekt_text(self) -> str:
        p = self.f.get("projekte", "aktuell")
        if p == "alle":
            return "Projekte: alle ▾"
        if isinstance(p, list) and p:
            namen = {x["id"]: x["name"] for x in self._projekte}
            da = [x for x in p if x in namen]
            if len(da) == 1:
                return f"Projekt: {namen[da[0]]} ▾"
            if da:
                return f"Projekte: {len(da)} gewählt ▾"
        return "Projekt: aktuelles ▾"

    # ---------- Bedienung ----------
    def _menue_bauen(self):
        self.menue.clear()
        p = self.f.get("projekte", "aktuell")
        for key, text in (("aktuell", "Aktuelles Projekt"), ("alle", "Alle Projekte")):
            a = self.menue.addAction(text)
            a.setCheckable(True)
            a.setChecked(p == key)
            a.triggered.connect(lambda _=False, k_=key: self.setze_projekte(k_))
        self.menue.addSeparator()
        auswahl = set(p) if isinstance(p, list) else set()
        for pr in self._projekte:
            a = self.menue.addAction(pr["name"])
            a.setCheckable(True)
            a.setChecked(pr["id"] in auswahl)
            a.setToolTip("Mehrfachauswahl: jedes angehakte Projekt wird gezeigt")
            a.triggered.connect(lambda an, pid=pr["id"]: self._projekt_umschalten(pid, an))

    def _projekt_umschalten(self, pid: str, an: bool):
        p = self.f.get("projekte")
        auswahl = list(p) if isinstance(p, list) else []
        if an and pid not in auswahl:
            auswahl.append(pid)
        elif not an and pid in auswahl:
            auswahl.remove(pid)
        self.setze_projekte(auswahl or "aktuell")

    def setze_projekte(self, wert):
        self.f["projekte"] = wert
        self.b_projekte.setText(self._projekt_text())
        self._melde()

    def _arten_neu(self, *_):
        self.f["arten"] = [a for a, _ in ARTEN if self.chips[a].isChecked()]
        self._melde()

    def _bereich_neu(self, *_):
        if not self._still:
            self.f["bereich"] = self.bereich.currentData() or ""
            self._melde()

    def _sortierung_neu(self, *_):
        self.f["sortierung"] = self.sortierung.currentData() or "neueste"
        self._melde()

    def setze_alle_zeigen(self, an: bool):
        self.f["alle_zeigen"] = bool(an)
        self._melde()

    def _melde(self, speichern=True):
        if self._still:
            return
        if speichern:
            filter_speichern(self.f)
        self.geaendert.emit()


class EntscheidKachel(_FlaechenKnopf):
    """Kompakte Kachel eines wartenden Modells. Einfachklick = auswählen, Doppelklick = 3D (``doppelt``)."""

    ECKEN = (18, 5, 18, 5)

    def __init__(self, v: dict, d: dict, nr: int, von: int, breite=KACHEL_BREITE):
        super().__init__()
        self.version = v
        self.setFixedWidth(breite)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        karte(self, v["name"], "Klick zeigt das Modell rechts groß und lässt dich entscheiden. Doppelklick öffnet die 3D-Ansicht.")
        l = QVBoxLayout(self)
        l.setContentsMargins(10, 10, 10, 10)
        l.setSpacing(4)
        self.bild = self._durchlaessig(QLabel())
        self.bild.setProperty("rolle", "kachelbild")
        self.bild.setFixedSize(breite - 20, 140)
        self.bild.setAlignment(Qt.AlignCenter)
        pm = QPixmap(str(v["vorschau"])) if v.get("vorschau") else QPixmap()
        if pm.isNull():
            self.bild.setText("🧊")
        else:
            self.bild.setPixmap(pm.scaled(self.bild.size() - QSize(4, 4), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        l.addWidget(self.bild)
        self.vorlage = None
        vm = QPixmap(str(v["quelle"])) if v.get("quelle") else QPixmap()
        if not vm.isNull():                                  # Vorlage klein in der Ecke
            w = self._durchlaessig(QLabel(self.bild))
            w.setFixedSize(42, 42)
            w.setAlignment(Qt.AlignCenter)
            w.setPixmap(vm.scaled(36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            w.setStyleSheet(f"background: rgba(5,4,12,235); border: 1px solid {FARBEN['cyan']}; border-radius: 9px;")
            w.setToolTip("Vorlage (das Bild, aus dem geknetet wurde)")
            w.move(5, self.bild.height() - 47)
            self.vorlage = w
        self.zustand = None
        if v.get("zustand_bild"):                            # Klappteile: die ausgefahrene Stellung klein oben rechts
            zp = zustand_marke(v["zustand_bild"], 76)
            if not zp.isNull():
                w = self._durchlaessig(QLabel(self.bild))
                w.setPixmap(zp)
                w.setFixedSize(zp.size())
                name = entscheidung_zustand_name(v["zustand_bild"])
                w.setToolTip(f"Zustand „{name}“ – so sieht das Modell in dieser Stellung aus")
                w.move(self.bild.width() - zp.width() - 4, 4)
                self.zustand = w
        kopf = QHBoxLayout()
        kopf.setSpacing(6)
        self.name = self._durchlaessig(label("", None))
        self.name.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffffff;")
        self.name.setToolTip(v["name"])
        self.name.setText(self.name.fontMetrics().elidedText(v["name"], Qt.ElideRight, breite - (80 if von > 1 else 30)))
        kopf.addWidget(self.name, 1)
        self.nummer = self._durchlaessig(label(f"{nr}/{von}" if von > 1 else "", "klein"))
        kopf.addWidget(self.nummer)
        l.addLayout(kopf)
        l.addWidget(self._durchlaessig(label(f"v{v['version']} · {v['bereich_name']}", "klein")))
        tri, ziel = d["tri"], d["ziel"]
        unten = QHBoxLayout()
        unten.setSpacing(3)
        self.zahlen = None
        if tri is not None:
            ueber = bool(ziel and tri > ziel)
            self.zahlen = self._durchlaessig(label(f"▲ {_tausend(tri)}", "warn" if ueber else None))
            if not ueber:
                self.zahlen.setStyleSheet("color: #ffffff; font-weight: 600;")
            self.zahlen.setToolTip("Dreiecke" + (f" (Ziel {_tausend(ziel)})" if ziel else ""))
            unten.addWidget(self.zahlen)
        unten.addStretch(1)
        self.punkte = []
        for p in d["pruef"][:5]:                              # Mini-Ampel: nur Punkte, Erklärung im Tooltip
            c = _Punkt(FARBEN["ok"] if p.get("ok") is True else (FARBEN["bad"] if p.get("ok") is False else FARBEN["warn"]))
            c.setToolTip(f"{p.get('punkt', '')}: {p.get('text', '')}")
            unten.addWidget(c)
            self.punkte.append(c)
        l.addLayout(unten)
        self.anmerkungen = None
        self.chip_geklickt = False                           # Klick auf „n Anmerkungen offen“: rechts die Prüfliste aufklappen
        if d.get("offene"):                                  # gespeicherte Wünsche sind sichtbar, auch wenn noch nicht „Nachbessern“ geklickt wurde
            self.anmerkungen = self._durchlaessig(label("✎ " + entscheidung.anmerkungs_chip(len(d["offene"])) + "  ▸", "etikett", art="ki"))
            self.anmerkungen.setToolTip("Klick zeigt rechts, welche Anmerkungen das sind – zum Abhaken und Hinspringen.")
            l.addWidget(self.anmerkungen, 0, Qt.AlignLeft)
        for c in self.findChildren(QWidget):                 # alles durchlässig: der Klick landet immer auf der Kachel
            if c not in self.punkte:
                self._durchlaessig(c)
        for c in self.punkte:
            self._durchlaessig(c)
        self.setFixedHeight(self.sizeHint().height())

    def mousePressEvent(self, e):
        self.chip_geklickt = bool(self.anmerkungen is not None and self.anmerkungen.geometry().adjusted(-4, -4, 4, 4).contains(e.position().toPoint()))
        super().mousePressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        pfad = organisch(r, *self.ECKEN)
        hover = self.underMouse()
        if self.gewaehlt:
            p.fillPath(pfad, alpha(ORANGE, 0.14))
            p.setPen(QPen(alpha(ORANGE, 1.0), 2.8))
        else:
            p.fillPath(pfad, alpha(CYAN, 0.10) if hover else QColor(23, 18, 51, 190))
            p.setPen(QPen(alpha(ORANGE if hover else MAGENTA, 0.8 if hover else 0.45), 1.5 if hover else 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(pfad)


def entscheidung_zustand_name(pfad) -> str:
    return kern.wert("zustaende.bild_name", Path(pfad), standard="Zustand")


def zustand_marke(pfad, groesse=62) -> QPixmap:
    """Kleines Bild einer Stellung mit magentafarbenem Rand und Namen unten (für die Kacheln)."""
    from PySide6.QtGui import QPainter, QPen, QFont
    quelle = QPixmap(str(pfad))
    if quelle.isNull():
        return QPixmap()
    pm = QPixmap(groesse, groesse)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    from PySide6.QtGui import QPainterPath
    pfad_r = QPainterPath()
    pfad_r.addRoundedRect(1, 1, groesse - 2, groesse - 2, 9, 9)
    p.setClipPath(pfad_r)
    p.fillRect(pm.rect(), QColor(5, 4, 12, 235))
    bild = quelle.scaled(groesse, groesse, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    p.drawPixmap((groesse - bild.width()) // 2, (groesse - bild.height()) // 2, bild)
    p.fillRect(0, groesse - 16, groesse, 16, QColor(5, 4, 12, 210))
    f = QFont(p.font())
    f.setPixelSize(10)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#ffffff"))
    text = p.fontMetrics().elidedText(entscheidung_zustand_name(pfad), Qt.ElideRight, groesse - 6)
    p.drawText(0, groesse - 16, groesse, 16, Qt.AlignCenter, text)
    p.setClipping(False)
    p.setPen(QPen(QColor(FARBEN["magenta"]), 1.5))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(1, 1, groesse - 2, groesse - 2, 9, 9)
    p.end()
    return pm


class _GrossesBild(BildFeld):
    """Das große Vorschaubild: Doppelklick öffnet 3D."""

    doppelt = Signal()

    def mouseDoubleClickEvent(self, e):
        e.accept()
        self.doppelt.emit()


class VorschauPanel(Flaeche):
    """Fester Vorschaubereich rechts: großes Ergebnisbild (mit Durchblättern), Vorlage klein, Zahlen, Prüfampel, Knopf nach 3D."""

    oeffnen = Signal()
    nehmen = Signal()                    # „Diese Version nehmen“
    nachbessern = Signal()               # „Keine passt – nachbessern“
    vorab = Signal()                     # VL1: „📦 Vorab liefern – weiter verbessern“ bzw. „Vorab-Lieferung aktualisieren“
    verwerfen = Signal()                 # „Modell verwerfen“
    version_gewaehlt = Signal(object)    # Versionsnummer (int) oder "eingabe"
    was_neu = Signal()                   # AE1: „📝 Was ist neu in vN“

    def __init__(self):
        super().__init__("karte")
        self.setFixedWidth(VORSCHAU_BREITE)
        self._bilder: list = []
        self._nr = 0
        l = QVBoxLayout(self)
        l.setContentsMargins(16, 14, 16, 14)
        l.setSpacing(8)
        self.leer = QWidget()                                 # Leerzustand: leuchtende Knetkugel + nächster Schritt
        ll = QVBoxLayout(self.leer)
        ll.addStretch(1)
        ll.addWidget(KugelWidget(170), 0, Qt.AlignHCenter)
        t_ = label("Wähle links ein Modell", "h2")
        t_.setAlignment(Qt.AlignCenter)
        ll.addWidget(t_)
        u_ = label("Hier siehst du es dann groß – mit allen Ansichten, Zahlen und den Knöpfen zum Entscheiden.", "dim", wort=True)
        u_.setAlignment(Qt.AlignCenter)
        ll.addWidget(u_)
        ll.addStretch(1)
        l.addWidget(self.leer, 1)
        self.inhalt = QWidget()
        i = QVBoxLayout(self.inhalt)
        i.setContentsMargins(0, 0, 0, 0)
        i.setSpacing(8)
        l.addWidget(self.inhalt, 1)
        self.name = label("", None)
        self.name.setProperty("rolle", "h1")
        from app.theme import kopf_schrift
        kopf_schrift(self.name, 28)
        i.addWidget(self.name)
        self.unter = label("", "klein")
        i.addWidget(self.unter)
        self.versionsleiste = QWidget()                      # Eingabe | v1 | v2 … zum Umschalten und Vergleichen
        self.versionen_l = QHBoxLayout(self.versionsleiste)
        self.versionen_l.setContentsMargins(0, 0, 0, 0)
        self.versionen_l.setSpacing(5)
        self.versions_knoepfe: dict = {}
        i.addWidget(self.versionsleiste)
        self.gross = _GrossesBild("ERGEBNIS", ORANGE, platzhalter="noch keine Vorschau", min_groesse=(200, 200))
        self.gross.setCursor(Qt.PointingHandCursor)
        karte(self.gross, "Großes Bild", "Doppelklick öffnet das Modell in der 3D-Ansicht.")
        self.gross.doppelt.connect(self.oeffnen)
        self.vergleicher = VorherNachher((200, 200))           # Vorher/Nachher-Schieber: Eingabebild gegen Ergebnis
        karte(self.vergleicher, "Vorher / Nachher", "Zieh den orangen Griff: links das Eingabebild, rechts das Ergebnis.", "← →")
        self.bild_stapel = QStackedWidget()
        self.bild_stapel.addWidget(self.gross)
        self.bild_stapel.addWidget(self.vergleicher)
        i.addWidget(self.bild_stapel, 1)
        nav = QHBoxLayout()
        nav.setSpacing(8)
        self.b_zurueck = knopf("‹", "werkzeug", lambda: self.blaettere(-1), "Voriges Bild")
        self.b_vor = knopf("›", "werkzeug", lambda: self.blaettere(1), "Nächstes Bild")
        for b in (self.b_zurueck, self.b_vor):
            b.setFixedSize(40, 30)
            b.setStyleSheet("font-size: 18px; font-weight: 700; padding: 0;")
        self.zaehler = label("", "fett")
        self.zaehler.setAlignment(Qt.AlignCenter)
        self.zaehler.setMinimumWidth(54)
        self.vorlage = QLabel()
        self.vorlage.setFixedSize(58, 58)
        self.vorlage.setAlignment(Qt.AlignCenter)
        self.vorlage.setStyleSheet(f"background: rgba(5,4,12,235); border: 1px solid {FARBEN['cyan']}; border-radius: 10px;")
        karte(self.vorlage, "Eingabe", "Das Bild, aus dem geknetet wurde. Zum Vergleichen oben „Eingabe“ wählen.")
        nav.addWidget(self.vorlage)
        self.b_vergleich = knopf("◐ Vorher / Nachher", "werkzeug", checkbar=True,
                                 tip=("Vorher / Nachher", "Legt Eingabebild und Ergebnis übereinander – mit einem Schieber zum Vergleichen."))
        self.b_vergleich.toggled.connect(self._vergleich_umschalten)
        nav.addWidget(self.b_vergleich)
        nav.addStretch(1)
        nav.addWidget(self.b_zurueck)
        nav.addWidget(self.zaehler)
        nav.addWidget(self.b_vor)
        nav.addStretch(1)
        i.addLayout(nav)
        self.vergleich = label("", "klein", wort=True)       # „Was ist anders?“ gegenüber der vorigen Version
        i.addWidget(self.vergleich)
        self.b_was_neu = knopf("📝 Was ist neu", "werkzeug", lambda: self.was_neu.emit(),
                               ("Was ist neu?", "Was die KI an dieser Version geändert hat – Wunsch für Wunsch mit ✓ umgesetzt, "
                                "◐ teilweise oder ✗ nicht umgesetzt und wie es gemacht wurde."))
        self.b_was_neu.setObjectName("b_was_neu")
        self.b_was_neu.hide()
        i.addWidget(self.b_was_neu, 0, Qt.AlignLeft)
        self.zahlen = label("", None, wort=True)
        self.zahlen.setStyleSheet("color: #ffffff; font-weight: 600;")
        i.addWidget(self.zahlen)
        self.ampel = QWidget()
        self.ampel_l = FlowLayout(self.ampel, 5)
        i.addWidget(self.ampel)
        self.wuensche = label("", "warn", wort=True)         # gespeicherte Anmerkungen, auch ohne „Nachbessern“
        self.wuensche.hide()                                  # (UI13: ersetzt durch die Prüfliste darunter; bleibt für alte Aufrufer)
        i.addWidget(self.wuensche)
        from app.ui.pruefliste import PrueflisteWidget
        self.pruefliste = PrueflisteWidget(kompakt=False, titel="✎ Deine Anmerkungen", max_hoehe=150)
        i.addWidget(self.pruefliste)
        self.pruefliste.umgeklappt.connect(self._bild_platz)
        self.pruefliste.aufklappen(False)                     # klappt per Klick auf „n Anmerkungen offen“ auf
        self.b_nehmen = GrosserKnopf("✓  Diese Version nehmen", "", "primaer", self.nehmen)
        karte(self.b_nehmen, "Diese Version nehmen", "Die gerade gezeigte Version ist fertig und wird bereitgestellt. Das kannst nur du entscheiden.")
        self.b_vorab = GrosserKnopf(entscheidung.VORAB_KNOPF, "", "neutral", self.vorab)
        self.b_vorab.setObjectName("b_vorab")
        self.b_nachbessern = GrosserKnopf("↻  Keine passt – nachbessern", "", "neutral", self.nachbessern)
        self.b_verwerfen = GrosserKnopf("✗  Modell verwerfen", "", "gefahr", self.verwerfen)
        karte(self.b_verwerfen, "Modell verwerfen", "Das ganze Modell fliegt aus der Warteschlange. Du kannst es später wieder aufnehmen.")
        for b in (self.b_nehmen, self.b_vorab, self.b_nachbessern, self.b_verwerfen):
            i.addWidget(b)
        self.b_3d = knopf("🧊 In 3D genauer ansehen", None, self.oeffnen,
                          ("In 3D genauer ansehen", "Öffnet die 3D-Ansicht: drehen, zoomen, Stellen markieren. Entscheiden geht auch hier."))
        i.addWidget(self.b_3d)
        self.timer = QTimer(self)
        self.timer.setInterval(WECHSEL_MS)
        self.timer.timeout.connect(self._auto)
        self.setze(None, None)

    def _bild_platz(self, liste_offen: bool):
        """Aufgeklappte Prüfliste: das große Bild darf kleiner werden, statt das ganze Fenster höher zu zwingen."""
        h = 120 if liste_offen else 200
        for w in (self.gross, self.vergleicher):
            w.setMinimumHeight(h)

    def setze(self, v: dict | None, d: dict | None):
        """Zeigt ``v`` (mit Daten ``d`` aus ``kachel_daten``) oder den Leerhinweis."""
        self.leer.setVisible(v is None)
        self.inhalt.setVisible(v is not None)
        self.timer.stop()
        self.version = v
        if v is None:
            return
        self.name.setText(self.name.fontMetrics().elidedText(v["name"], Qt.ElideRight, self.width() - 40 if self.width() > 40 else 380))
        self.name.setToolTip(v["name"])
        st = {"abgenommen": "abgenommen ✓", "zurueck": "zurückgegeben"}.get(v["status"], "wartet auf dein Urteil")
        vorab = (d or {}).get("vorab")                                   # VL1
        if v["status"] == "abgenommen" and vorab and int(vorab["version"]) == int(v["version"]):
            st = "vorab geliefert – in Arbeit"
        elif vorab:
            st += f" · Spiel hat v{vorab['version']} (vorab)"
        if v["modell_status"] == "verworfen":
            st = "verworfen"
        self.unter.setText(f"v{v['version']} · {v['bereich_name']} · {st}")
        self._bilder = list(v.get("vorschauen") or ([v["vorschau"]] if v.get("vorschau") else []))
        self._nr = 0
        self._quelle = v.get("quelle")
        self._zeige_bild()
        vm = QPixmap(str(v["quelle"])) if v.get("quelle") else QPixmap()
        self.vorlage.setVisible(not vm.isNull())
        self.b_vergleich.setVisible(not vm.isNull() and bool(self._bilder))
        if vm.isNull() or not self._bilder:
            self.b_vergleich.setChecked(False)
        if not vm.isNull():
            self.vorlage.setPixmap(vm.scaled(50, 50, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        teile = []
        if d["tri"] is not None:
            teile.append(f"▲ {_tausend(d['tri'])} Dreiecke" + (f" (Ziel {_tausend(d['ziel'])})" if d["ziel"] else ""))
        if d["masse"]:
            teile.append("Maße " + " × ".join(_meter(x) for x in d["masse"]) + " m")
        self.zahlen.setText("   ·   ".join(teile) if teile else "keine Zahlen vorhanden")
        leeren(self.ampel_l)
        for p in d["pruef"]:
            name = p.get("punkt", "")
            kurz = KURZ.get(name, name)
            if name == "Lizenz gesetzt" and p.get("lizenz"):
                kurz = "Lizenz: " + str(p["lizenz"]).split(" – ")[0]           # z. B. „Lizenz: CC-BY-NC“
            self.ampel_l.addWidget(AmpelChip(p.get("ok"), kurz, f"{name}: {p.get('text', '')}"))
        offene = d.get("offene") or [] if v["status"] in WARTET else []
        if offene:
            self.wuensche.setText("✎ " + entscheidung.anmerkungs_chip(len(offene)) + ":\n" +
                                  "\n".join(f"v{n_}: {t}" for n_, t in offene[:4]) + (f"\n… und {len(offene) - 4} weitere" if len(offene) > 4 else ""))
        self.b_nachbessern.untertext.setVisible(False)
        karte(self.b_nachbessern, "Keine Version passt – nachbessern",
              (f"{len(offene)} Anmerkung{'en' if len(offene) != 1 else ''} werden mitgegeben." if offene else
               "Du hast noch nichts notiert. Beim Klick fragt das Programm kurz, was anders werden soll.") +
              " Danach knetet das Programm neu oder dein KI-Assistent übernimmt.")
        offen = v["status"] in WARTET and v["modell_status"] != "verworfen"
        update = bool(vorab) and int(vorab["version"]) != int(v["version"])
        self.b_nehmen.titel.setText(entscheidung.FERTIG_KNOPF if update else "✓  Diese Version nehmen")
        self.b_vorab.titel.setText(entscheidung.VORAB_AKTUALISIEREN if update else entscheidung.VORAB_KNOPF)
        if update:
            karte(self.b_nehmen, "Fertig – endgültig liefern", "Diese Version ist die fertige Fassung: Sie wird normal "
                  "geliefert, der Auftrag wird abgeschlossen. Das kannst nur du entscheiden.")
            karte(self.b_vorab, "Vorab-Lieferung aktualisieren", f"Das Spiel hat v{vorab['version']} vorab. Es bekommt diese "
                  "Version als neue vorläufige Fassung; das Modell bleibt in Arbeit, deine Anmerkungen gehen an die KI.")
        else:
            karte(self.b_nehmen, "Diese Version nehmen", "Die gerade gezeigte Version ist fertig und wird bereitgestellt. "
                  "Das kannst nur du entscheiden.")
            karte(self.b_vorab, "Vorab liefern – weiter verbessern", "Gut genug, dass das Spiel schon damit arbeiten kann, "
                  "aber noch nicht fertig: Die Version wird geliefert (vorläufige Fassung), das Modell bleibt in Arbeit. "
                  "Deine Anmerkungen gehen als Wünsche an die KI – ohne Wünsche wartet die Arbeit, bis du welche schickst.")
        for b in (self.b_nehmen, self.b_vorab, self.b_nachbessern, self.b_verwerfen):
            b.setVisible(offen)
        self.b_3d.setText("🧊 In 3D genauer ansehen" if offen else "🧊 In 3D ansehen (speichern, Abnahme zurücknehmen)")

    def setze_versionen(self, nummern: list[int], gezeigt, abgenommen: set, eingabe: bool, vergleich: str):
        """Umschalter über dem großen Bild: „Eingabe“ (falls vorhanden) und alle Versionen; ``gezeigt`` ist gedrückt."""
        leeren(self.versionen_l)
        self.versions_knoepfe = {}
        eintraege = ([("eingabe", "Eingabe")] if eingabe else []) + [(n, f"v{n}" + (" ✓" if n in abgenommen else "")) for n in nummern]
        for key, text in eintraege:
            b = knopf(text, "werkzeug", checkbar=True, tip=("Eingabebild", "Das Bild, aus dem geknetet wurde – zum Vergleichen mit den Versionen.")
                      if key == "eingabe" else (f"Version {key}", "Zeigt diese Version groß. Der Text darunter sagt, was anders ist als bei der vorigen."))
            b.setChecked(key == gezeigt)
            b.clicked.connect(lambda _=False, k_=key: self.version_gewaehlt.emit(k_))
            self.versionen_l.addWidget(b)
            self.versions_knoepfe[key] = b
        self.versionen_l.addStretch(1)
        self.versionsleiste.setVisible(len(eintraege) > 1)
        self.vergleich.setText(vergleich)
        self.vergleich.setVisible(bool(vergleich))
        self.gross.titel = "EINGABE" if gezeigt == "eingabe" else "ERGEBNIS"
        self.gross.farbe = QColor(CYAN if gezeigt == "eingabe" else ORANGE)
        self.gross.update()

    def setze_was_neu(self, n: int | None, sichtbar: bool, zahlen: str = ""):
        """AE1: Knopf „📝 Was ist neu in vN“ (mit Kurzstand ✓/◐/✗, wenn es einen Bericht gibt)."""
        from app.ui.aenderungsbericht import knopf_text
        self.b_was_neu.setText(knopf_text(n) + (f"  ·  {zahlen}" if zahlen else ""))
        self.b_was_neu.setVisible(sichtbar)

    def setze_bilder(self, bilder: list):
        self._bilder = list(bilder)
        self._nr = 0
        self._zeige_bild()

    def _vergleich_umschalten(self, an: bool):
        self.bild_stapel.setCurrentIndex(1 if an else 0)
        if an:
            self.timer.stop()
            self.vergleicher.setze(getattr(self, "_quelle", None), self._bilder[self._nr] if self._bilder else None, ("Eingabe", "Ergebnis"))
            self.vergleicher.setze_anteil(0.5)
        elif len(self._bilder) > 1:
            self.timer.start()

    def _zeige_bild(self):
        n = len(self._bilder)
        self.gross.setze_bild(self._bilder[self._nr] if n else None)
        if self.gross.titel != "EINGABE":                    # Zustandsbild: Titel sagt, welche Stellung man sieht
            zb = n and entscheidung.ist_zustandsbild(self._bilder[self._nr])
            self.gross.titel = ("ERGEBNIS · " + entscheidung_zustand_name(self._bilder[self._nr]).upper()) if zb else "ERGEBNIS"
            self.gross.update()
        if self.b_vergleich.isChecked():
            self.vergleicher.setze(getattr(self, "_quelle", None), self._bilder[self._nr] if n else None, ("Eingabe", "Ergebnis"))
        mehr = n > 1
        for w in (self.b_zurueck, self.b_vor, self.zaehler):
            w.setVisible(mehr)
        self.zaehler.setText(f"{self._nr + 1} / {n}")
        if mehr and not self.b_vergleich.isChecked():
            self.timer.start()
        else:
            self.timer.stop()

    def blaettere(self, schritt: int):
        if len(self._bilder) > 1:
            self._nr = (self._nr + schritt) % len(self._bilder)
            self._zeige_bild()               # startet den Wechsel-Timer neu: nach eigenem Blättern kurz Ruhe

    def _auto(self):
        if self.isVisible():
            self._nr = (self._nr + 1) % len(self._bilder)
            self._zeige_bild()


class _VorschauScroll(QScrollArea):
    """PF2: Scrollbereich um das Vorschaupanel. Anders als ``widgetResizable`` (das die *bevorzugte* Höhe der
    umbrechenden Texte nimmt und so schon scrollt, wenn ein kleineres großes Bild noch passen würde) bekommt das Panel
    die volle Höhe des Sichtbereichs und erst darunter seine Mindesthöhe – gescrollt wird nur, wenn es wirklich nicht passt."""

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(False)

    def setWidget(self, w):
        super().setWidget(w)
        w.installEventFilter(self)
        self._anpassen()

    def eventFilter(self, obj, e):
        if obj is self.widget() and e.type() == QEvent.LayoutRequest:
            QTimer.singleShot(0, self._anpassen)
        return super().eventFilter(obj, e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._anpassen()

    def _anpassen(self):
        w = self.widget()
        if w is None:
            return
        h = max(self.viewport().height(), w.minimumSizeHint().height())
        if w.height() != h:
            w.resize(w.width(), h)


class AbnahmeAnsicht(QWidget):
    """Seite „Entscheiden“ (Schlüssel bleibt ``abnahme``): feste Kacheln links, große Vorschau rechts; entschieden wird in 3D."""

    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self._wartend: list[dict] = []
        self._fertige: list[dict] = []                         # gezeigte (gefilterte) Entschiedene
        self._alle_fertigen: list[dict] = []                   # alle Entschiedenen der gewählten Projekte
        self._projekte: list[dict] = []
        self._mehrere_projekte = False
        self._gewaehlt: tuple[str, str] | None = None         # (Bereich, Modell) der ausgewählten Kachel
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(14, 12, 14, 14)
        aussen.setSpacing(10)
        kopf = QHBoxLayout()
        kopf.setSpacing(18)
        tl = QVBoxLayout()
        tl.setSpacing(2)
        self.titel = label("Entscheiden", "h1")
        tl.addWidget(self.titel)
        self.hinweis = label("Klick = rechts ansehen und entscheiden  ·  Doppelklick = in 3D. Abnehmen kannst nur du, nie die KI.", "dim", wort=True)
        tl.addWidget(self.hinweis)
        kopf.addLayout(tl, 1)
        fl = QVBoxLayout()
        fl.setSpacing(4)
        self.fortschritt_text = label("", "fett")
        self.fortschritt_text.setAlignment(Qt.AlignRight)
        self.fortschritt = Fortschritt()
        self.fortschritt.setFixedWidth(280)
        self.b_alle = GrosserKnopf("▶  Mit dem ersten beginnen", "Zeigt das erste Modell rechts – nach jeder Entscheidung kommt das nächste",
                                   "primaer", self.beginnen)
        self.b_alle.setFixedWidth(280)
        fl.addWidget(self.fortschritt_text)
        fl.addWidget(self.fortschritt)
        fl.addWidget(self.b_alle)
        kopf.addLayout(fl, 0)
        aussen.addLayout(kopf)
        self._kopf_layout = kopf
        from app.ui.runden_leiste import RundenLeiste        # RU1: laufende Bewertungsrunde mit „Runde fertig – an die KI“
        self.rundenleiste = RundenLeiste(kontext)
        aussen.addWidget(self.rundenleiste)
        mitte = QHBoxLayout()
        mitte.setSpacing(14)
        aussen.addLayout(mitte, 1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        mitte.addWidget(self.scroll, 1)
        inhalt = QWidget()
        self.scroll.setWidget(inhalt)
        l = QVBoxLayout(inhalt)
        l.setContentsMargins(0, 0, 8, 6)
        l.setSpacing(10)
        from app.ui.runden_leiste import RundenFertigKarte   # RS1: alles entschieden + Runde offen: großer Fertig-Knopf
        self.fertig_karte = RundenFertigKarte(kontext)
        l.addWidget(self.fertig_karte)
        self.leer = _LeerZustand(fenster, kontext, lambda: kontext.gehe_zu.emit("werkstatt"))
        l.addWidget(self.leer)
        self.warte_titel = h3("Wartet auf dich")
        l.addWidget(self.warte_titel)
        self.warte = QWidget()
        self.warte_l = FlowLayout(self.warte, 12)
        l.addWidget(self.warte)
        gk = QHBoxLayout()                                    # PK1: „🅿️ Geparkt (n)“, eingeklappt
        gk.setSpacing(10)
        self._geparkt_auf = False
        self.b_geparkt = knopf("", "werkzeug", self._geparkt_umschalten, ("Geparkt", GEPARKT_TIPP))
        self.b_geparkt.setObjectName("geparkt_gruppe")
        gk.addWidget(self.b_geparkt)
        gk.addStretch(1)
        l.addLayout(gk)
        self.geparkt_box = QWidget()
        self.geparkt_l = FlowLayout(self.geparkt_box, 12)
        l.addWidget(self.geparkt_box)
        self._geparkt: list = []
        self._geparkt_kacheln: list = []
        vk = QHBoxLayout()                                    # VL1: eigene Gruppe „🔄 Vorab geliefert – in Arbeit“
        vk.setSpacing(10)
        self.vorab_titel = h3(VORAB_TITEL)
        karte(self.vorab_titel, VORAB_TITEL, "Das Spiel hat von diesen Modellen schon eine vorläufige Fassung; die Arbeit "
              "daran geht weiter. Neue Versionen kommen wie gewohnt unter „Wartet auf dich“.")
        vk.addWidget(self.vorab_titel)
        self.vorab_zahl = label("", "klein")
        vk.addWidget(self.vorab_zahl, 0, Qt.AlignBottom)
        vk.addStretch(1)
        l.addLayout(vk)
        self.vorab = QWidget()
        self.vorab_l = FlowLayout(self.vorab, 12)
        l.addWidget(self.vorab)
        fk = QHBoxLayout()
        fk.setSpacing(10)
        self.fertig_titel = h3("Schon entschieden")
        fk.addWidget(self.fertig_titel)
        self.fertig_zahl = label("", "klein")
        fk.addWidget(self.fertig_zahl, 0, Qt.AlignBottom)
        fk.addStretch(1)
        l.addLayout(fk)
        self.filter = FilterLeiste(filter_laden())
        self.filter.geaendert.connect(self._filter_neu)
        l.addWidget(self.filter)
        self.fertig = QWidget()
        self.fertig_l = FlowLayout(self.fertig, 12)
        l.addWidget(self.fertig)
        self.filter_leer = label("Nichts passt zu diesem Filter. Schalte oben eine Art wieder ein oder leere die Suche.", "dim", wort=True)
        l.addWidget(self.filter_leer)
        self.b_mehr = knopf("", "werkzeug", self._alle_umschalten,
                            ("Alle zeigen", f"Abgenommene und Bereitgestellte zeigt die Übersicht sonst nur die letzten {LETZTE_N}, "
                             "damit sie nicht alles überschwemmen. Die Wahl wird gemerkt."))
        l.addWidget(self.b_mehr, 0, Qt.AlignLeft)
        l.addStretch(1)
        self.vorschau = VorschauPanel()
        self.vorschau.oeffnen.connect(self.oeffne_gewaehlte)
        self.vorschau.version_gewaehlt.connect(self._version_zeigen)
        self.vorschau.nehmen.connect(self._nehmen)
        self.vorschau.nachbessern.connect(self._nachbessern)
        self.vorschau.vorab.connect(self._vorab)
        self.vorschau.verwerfen.connect(self._verwerfen)
        self.vorschau.pruefliste.gewaehlt.connect(self._pruef_oeffnen)
        self.vorschau.was_neu.connect(self._was_neu_oeffnen)
        self.vorschau.pruefliste.abhaken.connect(self._pruef_abhaken)
        self.vorschau.pruefliste.nicht_umgesetzt.connect(lambda e: self._pruef_oeffnen(e, nachhaken=True))   # PL1
        self._gezeigt = None                                   # gerade groß gezeigte Version (int) oder "eingabe"
        # PF2: Das Panel mit gewählter Karte braucht je nach Inhalt (Versionen, Prüfampel, Prüfliste) bis etwa 980 px
        # Höhe; auf kleinen Bildschirmen mit Zoom (z. B. 1368 px bei 150 % = 912 logisch) wird es scrollbar, statt das
        # ganze Fenster höher zu zwingen. Ist genug Platz, wächst es wie bisher mit (großes Bild).
        self.vorschau_scroll = _VorschauScroll()
        self.vorschau_scroll.setObjectName("vorschau_scroll")
        self.vorschau_scroll.setFrameShape(QFrame.NoFrame)
        self.vorschau_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.vorschau_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.vorschau_scroll.setStyleSheet("QScrollArea#vorschau_scroll, QScrollArea#vorschau_scroll > QWidget > QWidget "
                                           "{ background: transparent; }")
        self.vorschau_scroll.setWidget(self.vorschau)
        self._vorschau_breite(VORSCHAU_BREITE)
        mitte.addWidget(self.vorschau_scroll, 0)
        self._kacheln: list = []
        self._fertig_kacheln: list = []
        kontext.daten_geaendert.connect(self.daten_neu)
        kontext.projekt_geaendert.connect(self._projekt_neu)
        self.neu()

    def resizeEvent(self, e):
        """Auf großen Fenstern darf die Vorschau mitwachsen (sonst bleibt rechts viel Leere)."""
        self._vorschau_breite(max(VORSCHAU_BREITE, min(660, int(self.width() * 0.38))))
        super().resizeEvent(e)

    def _vorschau_breite(self, b: int):
        """Breite des Vorschaupanels; der Scrollbereich hält Platz für seinen Balken frei (kein Überdecken)."""
        self.vorschau.setFixedWidth(b)
        self.vorschau_scroll.setFixedWidth(b + self.vorschau_scroll.verticalScrollBar().sizeHint().width())

    # ---------- Aufbau ----------
    def _projekt_neu(self, _=None):
        self._gewaehlt = None
        self.daten_neu()

    def daten_neu(self, *_):
        """AB1: „Daten geändert“ – versteckt (z. B. nach „Passt so“ in der 3D-Ansicht) nur vormerken und beim Zeigen
        neu bauen. Vorher baute die unsichtbare Seite nach jeder Entscheidung alle Kacheln samt Prüflisten neu
        (bei ~120 wartenden Modellen mehrere Sekunden, in denen die Oberfläche stand)."""
        if faul.aufschieben(self):
            return
        self.neu()

    def showEvent(self, e):
        super().showEvent(e)
        faul.nachholen(self, self.neu)

    def neu(self, *_):
        """Baut die Kacheln neu auf (nur bei geänderten Daten, nicht bei Klicks: so springt nichts)."""
        self._faul_veraltet = False
        k = self.kontext
        for lay in (self.warte_l, self.fertig_l, self.geparkt_l):
            leeren(lay)
        self._kacheln, self._fertig_kacheln, self._geparkt_kacheln = [], [], []
        self.titel.setText(f"Entscheiden – {k.projekt_name()}" if k.projekt else "Entscheiden")
        alle = versionen_uebersicht(k, mit_verworfen=True)
        self._gp = entscheidung.geparkte(k)                   # PK1: geparkte Modelle (je Neuaufbau einmal gelesen)
        self._wartend = [v for v in alle if entscheidung.wartet(k, v, self._gp)]
        self._geparkt = [v for v in alle if v.get("modell_status") != "verworfen" and entscheidung.ist_geparkt(k, v, self._gp)]
        self._geparkt_bauen()
        self._fertige = self._fertige_laden()
        nummer, gesamt = fortschritt(k)
        self.fortschritt_text.setText(f"{nummer} von {gesamt} entschieden" if gesamt else "nichts zu entscheiden")
        self.fortschritt.setze(nummer, gesamt)
        self.fortschritt.setVisible(bool(gesamt))
        self.b_alle.setVisible(bool(self._wartend))
        self.leer.setVisible(not self._wartend)
        self.fertig_karte.setze_alles(not self._wartend)
        if not self._wartend:
            self.leer.setze(nummer, gesamt, k.projekt)
        for i, v in enumerate(self._wartend, 1):
            c = EntscheidKachel(v, kachel_daten(k, v), i, len(self._wartend))
            self._verdrahte(c, v)
            self.warte_l.addWidget(c)
            self._kacheln.append(c)
        self._fertige_bauen()
        for w in (self.warte_titel, self.warte):
            w.setVisible(bool(self._wartend))
        self.warte.updateGeometry()
        self.fertig.updateGeometry()
        if self._gewaehlt and self._finde(*self._gewaehlt) is None:
            self._gewaehlt = None
        self._zeige_auswahl()
        if self._gewaehlt is None and self._wartend and getattr(self, "_automatisch_weiter", False):
            self._automatisch_weiter = False
            self.waehle(self._wartend[0]["bereich"], self._wartend[0]["modell"])

    # ---------- „Schon entschieden“ mit Filter ----------
    def _projektliste(self) -> list[dict]:
        return kern.wert("projekte.liste", standard=[]) or []

    def _fertige_laden(self) -> list[dict]:
        """Alle entschiedenen Modelle der gewählten Projekte (ungefiltert); gefiltert wird in ``_fertige_bauen``."""
        k = self.kontext
        self._projekte = self._projektliste()
        ids = gewaehlte_projekte(self.filter.f, k.projekt, [p["id"] for p in self._projekte])
        namen = {p["id"]: p["name"] for p in self._projekte}
        self._alle_fertigen = entschiedene(k, ids, namen)
        self._mehrere_projekte = len(ids) > 1 or any(pid != k.projekt for pid in ids)
        return self._alle_fertigen

    def _fertige_bauen(self):
        """Kacheln unter „Schon entschieden“ laut Filter (ohne die Daten neu zu lesen)."""
        leeren(self.fertig_l)
        leeren(self.vorab_l)
        self._fertig_kacheln = []
        f = self.filter.f
        gezeigt, versteckt, anzahl = filtern(self._alle_fertigen, f, self.filter.suche.text())
        bereiche = sorted({v["bereich_name"] for v in self._alle_fertigen}, key=str.lower)
        self.filter.setze_daten(self._projekte, bereiche, anzahl)
        self._fertige = gezeigt
        gp = getattr(self, "_gp", {}) or {}
        vorab = [v for v in gezeigt if v["art"] == "vorab"
                 and not (v.get("projekt", self.kontext.projekt) == self.kontext.projekt      # PK1: steht unter „Geparkt“
                          and entscheidung.ist_geparkt(self.kontext, v, gp))]
        for v in vorab:
            self.vorab_l.addWidget(self._fertig_kachel(v))
        for v in gezeigt:
            if v["art"] != "vorab":
                self.fertig_l.addWidget(self._fertig_kachel(v))
        gezeigt = [v for v in gezeigt if v["art"] != "vorab" or v in vorab]
        for w in (self.vorab_titel, self.vorab_zahl, self.vorab):
            w.setVisible(bool(vorab))
        self.vorab_zahl.setText(f"{len(vorab)} Modell" + ("" if len(vorab) == 1 else "e") if vorab else "")
        da = bool(self._alle_fertigen)
        for w in (self.fertig_titel, self.fertig_zahl, self.filter):
            w.setVisible(da)
        self.fertig.setVisible(len(gezeigt) > len(vorab))
        self.filter_leer.setVisible(da and not gezeigt)
        self.fertig_zahl.setText(f"{len(gezeigt)} von {len(self._alle_fertigen)} gezeigt" if da else "")
        geklappt = sum(1 for v in self._alle_fertigen if v["art"] in GEKLAPPT and v["art"] in f.get("arten", []))
        if versteckt:
            self.b_mehr.setText(f"▾ Alle zeigen ({versteckt} weitere Abgenommene/Bereitgestellte)")
        else:
            self.b_mehr.setText(f"▴ Nur die letzten {LETZTE_N} Abgenommenen/Bereitgestellten zeigen")
        self.b_mehr.setVisible(da and (versteckt > 0 or (bool(f.get("alle_zeigen")) and geklappt > LETZTE_N)))
        self.fertig.updateGeometry()

    def _fertig_kachel(self, v: dict) -> Kachel:
        text, farbe = {"verworfen": ("verworfen", FARBEN["line"]), "abgenommen": ("abgenommen ✓", STATUS_FARBEN["fertig"]),
                       "bereitgestellt": ("bereitgestellt ✓", STATUS_FARBEN["fertig"])}.get(v["art"], ("zurückgegeben", STATUS_FARBEN["arbeit"]))
        unter = f"v{v['version']} · {v['bereich_name']}"
        if v["art"] == "vorab":                      # VL1: „Spiel hat v5 (vorab) · in Arbeit: …“
            info = v["vorab_info"]
            unter = f"Spiel hat v{info['version']} (vorab) · {v['bereich_name']}"
            arbeit = entscheidung.in_arbeit_text(v.get("projekt") or self.kontext.projekt, v["bereich"], v["modell"])
            text = "in Arbeit"
            farbe = STATUS_FARBEN["vorab"]
        c = Kachel(v["vorschau"], v["name"], unter, text, farbe, vorlage=v.get("quelle"))
        if v["art"] == "vorab":
            c.setObjectName("kachel_vorab")
            c.unterzeile.setText(c.unterzeile.fontMetrics().elidedText(unter, Qt.ElideRight, c.width() - 24))
            c.arbeit = c._durchlaessig(label(arbeit, "klein", wort=True))     # was gerade passiert (KI-Fortschritt)
            c.arbeit.setObjectName("kachel_vorab_arbeit")
            c.layout().addWidget(c.arbeit)
            c.setFixedHeight(c.sizeHint().height())
        fremd = v.get("projekt", self.kontext.projekt) != self.kontext.projekt
        c.setToolTip(("Klick wechselt ins Projekt „" + v["projekt_name"] + "“ und zeigt das Modell · Doppelklick = in 3D ansehen")
                     if fremd else "Klick = Vorschau · Doppelklick = in 3D ansehen")
        if v["art"] == "vorab":
            c.setToolTip(f"{unter} · in Arbeit: {arbeit}\n" + c.toolTip())
        c.projekt_schild = None
        if self._mehrere_projekte:                       # Projekt-Schild, sobald mehr als das aktuelle Projekt gezeigt wird
            s = label("", "etikett", art="skript")
            s.setText(s.fontMetrics().elidedText("▣ " + v["projekt_name"], Qt.ElideRight, 150))
            s.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            c.layout().addWidget(s, 0, Qt.AlignLeft)
            c.setFixedHeight(c.sizeHint().height())
            c.projekt_schild = s
        self._verdrahte(c, v)
        self._fertig_kacheln.append(c)
        return c

    # ---------- PK1: „🅿️ Geparkt (n)“ ----------
    def _geparkt_bauen(self):
        n = len(self._geparkt)
        self.b_geparkt.setText(f"{'▾' if self._geparkt_auf else '▸'} {GEPARKT_TITEL} ({n})")
        self.b_geparkt.setVisible(bool(n))
        self.geparkt_box.setVisible(bool(n) and self._geparkt_auf)
        if not (n and self._geparkt_auf):
            return
        for v in self._geparkt:
            a = self._gp.get((v["bereich"], v["modell"])) or self._gp.get(("", v["modell"]))
            grund = ((a or {}).get("geparkt") or {}).get("grund") or ""
            c = Kachel(v["vorschau"], v["name"], f"v{v['version']} · {v['bereich_name']}", "🅿️ geparkt",
                       STATUS_FARBEN["geparkt"], vorlage=v.get("quelle"))
            c.setObjectName("kachel_geparkt")
            c.setToolTip((f"Grund: {grund}\n" if grund else "") + "Geparkt – niemand arbeitet daran.\n"
                         "Klick = Vorschau · Doppelklick = in 3D · Rechtsklick → „▶ Weiterarbeiten“")
            c.setContextMenuPolicy(Qt.CustomContextMenu)
            c.customContextMenuRequested.connect(lambda pos, v=v, c=c: self._geparkt_menue(v, c.mapToGlobal(pos)))
            c.auftrag_id = (a or {}).get("id")
            self._verdrahte(c, v)
            self.geparkt_l.addWidget(c)
            self._geparkt_kacheln.append(c)

    def _geparkt_umschalten(self):
        self._geparkt_auf = not self._geparkt_auf
        leeren(self.geparkt_l)
        self._geparkt_kacheln = []
        self._geparkt_bauen()
        self._zeige_auswahl()

    def _geparkt_menue(self, v: dict, pos):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.addAction("▶ Weiterarbeiten", lambda: self.ausparken(v))
        m.exec(pos)

    def ausparken(self, v: dict) -> bool:
        """Geparktes Modell zurückholen: Sein (führender) Auftrag wird wieder aufgenommen."""
        k = self.kontext
        a = (self._gp or {}).get((v["bereich"], v["modell"])) or (self._gp or {}).get(("", v["modell"]))
        if not a:
            return False
        ok, w = kern.rufe("auftraege.ausparken", k.projekt, a["id"])
        if not ok:
            k.meldung.emit(str(w))
            return False
        k.meldung.emit(f"▶ „{v['name']}“ ist wieder aufgenommen.")
        k.aktualisieren()
        return True

    def _filter_neu(self):
        """Filter geändert: Projekte neu laden (falls nötig) und die Kacheln neu legen; die Auswahl bleibt, wenn sie noch zu sehen ist."""
        self._fertige_laden()
        self._fertige_bauen()
        if self._gewaehlt and self._finde(*self._gewaehlt) is None:
            self._gewaehlt = None
        self._zeige_auswahl()

    def _alle_umschalten(self):
        self.filter.setze_alle_zeigen(not self.filter.f.get("alle_zeigen"))

    def _verdrahte(self, c, v: dict):
        c.version = v
        c.clicked.connect(lambda _=False, v=v, c=c: self._klick(v, c))
        c.doppelt.connect(lambda v=v: self._doppelt(v))

    def _ins_projekt(self, v: dict) -> bool:
        """Karte aus einem anderen Projekt: erst dorthin wechseln. True, wenn gewechselt wurde."""
        pid = v.get("projekt")
        if pid and pid != self.kontext.projekt:
            self.kontext.setze_projekt(pid)
            return True
        return False

    def _klick(self, v: dict, karte_=None):
        self._ins_projekt(v)
        if karte_ is not None and getattr(karte_, "chip_geklickt", False):
            self.anmerkungen_aufklappen(v["bereich"], v["modell"])
            return
        self.waehle(v["bereich"], v["modell"])

    def _doppelt(self, v: dict):
        if self._ins_projekt(v):
            v = self._finde(v["bereich"], v["modell"]) or v
        self.oeffne(v)

    def _finde(self, bereich: str, modell: str) -> dict | None:
        """Eintrag im aktuellen Projekt (Karten anderer Projekte werden erst nach dem Wechsel auswählbar)."""
        p = self.kontext.projekt
        return next((v for v in self._wartend + self._fertige + getattr(self, "_geparkt", [])
                     if (v["bereich"], v["modell"]) == (bereich, modell) and v.get("projekt", p) == p), None)

    def _zeige_auswahl(self):
        """Hebt die gewählte Kachel hervor und füllt die Vorschau – ohne etwas umzubauen."""
        v = self._finde(*self._gewaehlt) if self._gewaehlt else None
        for c in self._kacheln + self._fertig_kacheln + getattr(self, "_geparkt_kacheln", []):
            c.setze_gewaehlt(v is not None and (c.version["bereich"], c.version["modell"]) == self._gewaehlt)
        self.vorschau.setze(v, kachel_daten(self.kontext, v) if v else None)
        self._pruefliste_zeigen(v)
        if v is not None:
            self._versionen_zeigen(v)

    # ---------- Prüfliste (UI13): welche Anmerkungen sind das? ----------
    def _pruefliste_zeigen(self, v: dict | None, aufklappen: bool | None = None):
        """Rechts unter dem Bild: die Wünsche der Vorversionen (und eigene, noch nicht abgeschickte) – zugeklappt, bis man
        auf „n Anmerkungen offen“ klickt (auf der Karte oder hier)."""
        pl = self.vorschau.pruefliste
        if v is None:
            pl.setze([])
            return
        liste = entscheidung.pruefliste(self._modell_pfad(v), v["version"], self.kontext.projekt, mit_aktueller=True)
        z = entscheidung.pruef_zahlen(liste)
        z["offen"] += sum(1 for e in liste if e.get("neu") and e["status"] == "offen")
        pl.setze(liste, z)
        if aufklappen is not None:
            pl.aufklappen(aufklappen)

    def anmerkungen_aufklappen(self, bereich: str, modell: str):
        """Klick auf „n Anmerkungen offen“ einer Karte: Modell wählen und rechts die Liste aufklappen."""
        self.waehle(bereich, modell)
        v = self._finde(bereich, modell)
        self._pruefliste_zeigen(v, aufklappen=True)

    def _pruef_oeffnen(self, e: dict, nachhaken: bool = False):
        """Eintrag angeklickt: Modell in 3D öffnen und an die Stelle springen (Kamera, Zustand, Pose).
        ``nachhaken`` („✗ Noch nicht umgesetzt“): dort zusätzlich das Wunschfeld mit Bezug öffnen."""
        v = self._finde(*self._gewaehlt) if self._gewaehlt else None
        if v is None:
            return
        self.oeffne(v)
        s3 = getattr(self.fenster, "seiten", {}).get("ansicht") if hasattr(self, "fenster") else None
        if s3 is not None and hasattr(s3, "_pruef_springe"):
            ziel = s3._pruef_nicht_umgesetzt if nachhaken and hasattr(s3, "_pruef_nicht_umgesetzt") else s3._pruef_springe
            QTimer.singleShot(0, lambda: ziel(e))

    def _was_neu_oeffnen(self):
        """AE1: Änderungsbericht der gezeigten Version in einem Fenster. Klick auf einen Wunsch: in 3D öffnen, zur Stelle."""
        from app.ui.aenderungsbericht import BerichtDialog, bericht_daten
        v = self._finde(*self._gewaehlt) if self._gewaehlt else None
        md = self._modell_pfad(v) if v is not None else None
        if md is None:
            return
        n = self._gezeigt if isinstance(self._gezeigt, int) else v["version"]
        self._was_neu_dialog = BerichtDialog(self.window(), bericht_daten(md / "versionen" / f"v{n}", self.kontext.projekt))
        self._was_neu_dialog.gewaehlt.connect(lambda w, v=v, n=n: self._was_neu_springe(v, n, w))
        self._was_neu_dialog.open()

    def _was_neu_springe(self, v: dict, n: int, w: dict):
        k = self.kontext
        k.waehle(v["bereich"], v["modell"], n)
        k.gehe_zu.emit("ansicht")
        s3 = getattr(self.fenster, "seiten", {}).get("ansicht") if hasattr(self, "fenster") else None
        if s3 is not None and hasattr(s3, "_was_neu_springe"):
            s3.aenderungen_zeigen()
            QTimer.singleShot(0, lambda: s3._was_neu_springe(w))

    def _pruef_abhaken(self, e: dict, an: bool):
        if entscheidung.pruef_abhaken(e, an):
            v = self._finde(*self._gewaehlt) if self._gewaehlt else None
            self.neu()
            self._pruefliste_zeigen(self._finde(*self._gewaehlt) if self._gewaehlt else v, aufklappen=True)

    # ---------- Bedienung ----------
    def waehle(self, bereich: str, modell: str):
        """Einfachklick (oder Klick im Projektbaum): Modell auswählen und Vorschau zeigen. Die Seite bleibt, die Kacheln bleiben."""
        v = self._finde(bereich, modell)
        if v is None:
            return
        if self._gewaehlt != (bereich, modell):
            self._gewaehlt = (bereich, modell)
            self._gezeigt = None
            self._zeige_auswahl()
        k = self.kontext
        if (k.bereich, k.modell) != (bereich, modell):
            k.waehle(bereich, modell, v["version"])          # Projektbaum hebt es mit hervor

    def oeffne(self, v: dict):
        """Öffnet die 3D-Ansicht dieser Version."""
        k = self.kontext
        k.waehle(v["bereich"], v["modell"], v["version"])
        k.gehe_zu.emit("ansicht")

    def oeffne_gewaehlte(self):
        v = self._finde(*self._gewaehlt) if self._gewaehlt else None
        if v:
            self.oeffne(v)

    # ---------- Entscheiden direkt hier ----------
    def _modell_pfad(self, v: dict):
        ok, md = kern.rufe("projekte.modell_pfad", self.kontext.projekt, v["bereich"], v["modell"])
        return md if ok else None

    def _versionen_zeigen(self, v: dict):
        """Versionsumschalter, großes Bild und „Was ist anders?“ für die gezeigte Version (Standard: die neueste)."""
        md = self._modell_pfad(v)
        nummern = kern.wert("projekte.versionen_liste", md, standard=[]) if md else []
        if not nummern:
            return
        if self._gezeigt not in nummern and self._gezeigt != "eingabe":
            self._gezeigt = nummern[-1]
        eingabe = entscheidung.quellbild(md, kern.wert("versionen.manifest_lesen", md / "versionen" / f"v{nummern[-1]}", standard={}))
        if self._gezeigt == "eingabe" and eingabe is None:
            self._gezeigt = nummern[-1]
        mans = {n: kern.wert("versionen.manifest_lesen", md / "versionen" / f"v{n}", standard={}) for n in nummern}
        abgenommen = {n for n, m in mans.items() if m.get("status") == "abgenommen"}
        if self._gezeigt == "eingabe":
            vergleich = "Das Bild, aus dem geknetet wurde. Klick auf eine Version zeigt, was daraus geworden ist."
            bilder = [eingabe]
        else:
            n = self._gezeigt
            vorige = max([x for x in nummern if x < n], default=None)
            vergleich = vergleichstext(mans[n], mans.get(vorige), n, vorige)
            vd = md / "versionen" / f"v{n}"
            bilder = entscheidung.bilder_der_version(vd)
        self.vorschau.setze_versionen(nummern, self._gezeigt, abgenommen, eingabe is not None, vergleich)
        if self._gezeigt == "eingabe":
            self.vorschau.setze_was_neu(None, False)
        else:                                            # AE1: Änderungsbericht der gezeigten Version
            from app.ui.aenderungsbericht import zahlen_text
            b = kern.wert("aenderungen.lesen", vd, standard=None)
            self.vorschau.setze_was_neu(n, vorige is not None or bool(b), zahlen_text(b.get("wuensche") or []) if b else "")
        self.vorschau.setze_bilder(bilder)
        pos = [x["bereich"] + x["modell"] for x in self._wartend]
        if v in self._wartend or (v["bereich"] + v["modell"]) in pos:
            self.vorschau.unter.setText(self.vorschau.unter.text() + f" · Modell {pos.index(v['bereich'] + v['modell']) + 1} von {len(pos)}")

    def _version_zeigen(self, key):
        self._gezeigt = key
        self._zeige_auswahl()

    def _ziel(self, version=None):
        v = self._finde(*self._gewaehlt) if self._gewaehlt else None
        if v is None:
            return None, None
        return v, entscheidung.zu_ziel(self.kontext, v["bereich"], v["modell"], v["version"] if version is None else version)

    def _meld(self, text: str, ok=True):
        self.kontext.meldung.emit(text)

    def meldungs_zeile(self):
        """Kurzmeldungen erscheinen in der Titelzeile („Entscheiden – …“), frei zwischen Titel und Fortschritt."""
        k, t = self._kopf_layout.geometry(), self.titel.geometry()
        return self, QRect(k.left(), t.top(), k.width(), t.height())

    def _bestaetigen(self, titel, text, ja, nein="Abbrechen") -> bool:
        return entscheidung.frage(self, titel, text, ja, nein)

    def _nach_entscheidung(self, v: dict, wort: str, folge: dict | None):
        """Nach einer Entscheidung: automatisch zum nächsten offenen Modell (oder „alles entschieden“)."""
        self._gewaehlt = None
        self._gezeigt = None
        self._automatisch_weiter = folge is not None
        if folge is not None:
            self.kontext.meldung.emit(f"{wort} ✓ – weiter mit {folge['name']}")
            self._gewaehlt = (folge["bereich"], folge["modell"])
        self.kontext.aktualisieren()
        self._zeige_auswahl()
        if folge is not None:
            k = self.kontext
            if (k.bereich, k.modell) != (folge["bereich"], folge["modell"]):
                k.waehle(folge["bereich"], folge["modell"], folge["version"])

    def _folge(self, v: dict) -> dict | None:
        return entscheidung.nachbar(entscheidung.wartende_versionen(self.kontext), v["bereich"], v["modell"], 1)

    def _nehmen(self):
        """„Diese Version nehmen“: die gezeigte Version wird abgenommen (Rückfrage bei offenen Wünschen)."""
        v, z = self._ziel(self._gezeigt if isinstance(self._gezeigt, int) else None)
        if v is None:
            return
        folge = self._folge(v)
        offen = len(entscheidung.offene_anmerkungen(self._modell_pfad(v)))
        knopf_ = getattr(self.vorschau, "b_nehmen", None)
        with entscheidung.knopf_arbeitet(knopf_) as an:           # AB1: sofort „⏳ wird abgenommen …“
            ok = entscheidung.abnehmen(z, self._bestaetigen, self._meld, offen, arbeitet=an)
        if ok:
            from app.ui.ansicht_3d import _feiern
            self._nach_entscheidung(v, "Abgenommen", folge)
            _feiern(self, knopf_)

    def _vorab(self):
        """VL1: „📦 Vorab liefern – weiter verbessern“: die gezeigte Version geht vorab ans Spiel; gespeicherte Anmerkungen
        gehen als Wünsche an die KI (ohne Anmerkungen ruht die Arbeit, bis Timo welche schickt)."""
        v, z = self._ziel(self._gezeigt if isinstance(self._gezeigt, int) else None)
        if v is None:
            return
        folge = self._folge(v)
        text = self.anmerkungen_text(v)
        knopf_ = getattr(self.vorschau, "b_vorab", None)
        with entscheidung.knopf_arbeitet(knopf_, "⏳  wird vorab geliefert …") as an:
            ok = entscheidung.vorab_liefern(z, self._bestaetigen, self._meld, text,
                                            entscheidung.modell_wunsch_arten(self._modell_pfad(v)),
                                            {"alle_versionen": True}, arbeitet=an)
        if ok:
            self._nach_entscheidung(v, "Vorab geliefert", folge)

    def _verwerfen(self):
        v, z = self._ziel()
        if v is None:
            return
        folge = self._folge(v)
        if entscheidung.verwerfen(z, self._bestaetigen, self._meld):
            self._nach_entscheidung(v, "Verworfen", folge)

    def _frage_text(self) -> str:
        """Fragt kurz, was anders werden soll (nur wenn noch nichts notiert ist). Leer = abgebrochen."""
        text, ok = QInputDialog.getMultiLineText(self, "Was soll anders werden?", "Schreib kurz, was die nächste Version besser machen soll:")
        return text.strip() if ok else ""

    def anmerkungen_text(self, v: dict) -> str:
        offen = entscheidung.offene_anmerkungen(self._modell_pfad(v))
        nummern = {n for n, _ in offen}
        return "; ".join((f"v{n}: " if len(nummern) > 1 else "") + t for n, t in offen)

    def _nachbessern(self):
        """„Keine passt – nachbessern“: nimmt alle gespeicherten Anmerkungen mit; ohne Anmerkung wird kurz gefragt."""
        v, z = self._ziel()
        if v is None:
            return
        text = self.anmerkungen_text(v)
        if not text:
            text = self._frage_text()
            if not text:
                return
            vd = z.version_dir()
            kern.rufe("versionen.manifest_aendern", vd, anmerkung=text)
            self.kontext.aktualisieren()
            v, z = self._ziel()
        self._nachbessern_text = text
        self._nachbessern_v = v
        menue, self._b_neu, self._b_ki = entscheidung.baue_nachbessern_menue(
            self, self._neu_kneten, self._ki, entscheidung.modell_wunsch_arten(self._modell_pfad(v)))
        self._nachbessern_menue = menue
        b = self.vorschau.b_nachbessern
        menue.adjustSize()
        menue.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def _neu_kneten(self):
        v, z = self._ziel()
        folge = self._folge(v) if v else None
        if v is not None and entscheidung.neu_kneten(z, self._meld, self._nachbessern_text, self._nachbessern_menue.chips.arten(),
                                                        {"alle_versionen": True}):
            self._nach_entscheidung(v, "Nachbessern geschickt", folge)

    def _ki(self):
        v, z = self._ziel()
        folge = self._folge(v) if v else None
        if v is not None and entscheidung.ki_beauftragen(z, self._meld, self._nachbessern_text, self._nachbessern_menue.chips.arten(),
                                                            {"alle_versionen": True}):
            self._nach_entscheidung(v, "Nachbessern geschickt", folge)

    def beginnen(self):
        """„Mit dem ersten beginnen“: das erste wartende Modell rechts zeigen (kein Sprung in die 3D-Ansicht)."""
        if self._wartend:
            self.waehle(self._wartend[0]["bereich"], self._wartend[0]["modell"])

    def in_3d(self):
        """„Alle der Reihe nach ansehen“: das erste wartende Modell in 3D."""
        if self._wartend:
            self.oeffne(self._wartend[0])
