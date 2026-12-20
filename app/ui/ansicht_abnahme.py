"""Entscheiden: ruhige Übersicht aller Modelle, die auf dein Urteil warten.

Einfachklick auf eine Kachel wählt sie aus und zeigt rechts eine große Vorschau (nichts springt, die Kacheln bleiben an ihrem Platz).
Doppelklick auf eine Kachel oder auf das große Bild öffnet die 3D-Ansicht. Entschieden wird nur dort (Passt so / Nachbessern / Verwerfen),
über dieselbe Logik wie überall (``app.ui.entscheidung``). Abnehmen kann nur Timo hier im Programm, nie die KI.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app import kern
from app.theme import FARBEN, STATUS_FARBEN
from app.ui import entscheidung
from app.ui.bausteine import h2, h3, knopf, label
from app.ui.deko import CYAN, MAGENTA, ORANGE, Flaeche, FlowLayout, alpha, organisch, sechseck
from app.ui.entscheidung import ENTSCHIEDEN, WARTET, fortschritt, versionen_uebersicht, wartende_versionen  # noqa: F401  (Name bleibt hier importierbar)
from app.ui.panel_stil import AmpelChip, BildFeld, Fortschritt, GrosserKnopf, Kachel, _FlaechenKnopf, _Punkt, leeren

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
            "anweisung": ((a or {}).get("beschreibung") or "").strip()}


class _FertigZeichen(QWidget):
    """Großes leuchtendes Sechseck mit Haken für den leeren Zustand."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(120, 120)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(60, 60)
        g = QRadialGradient(c, 58)
        g.setColorAt(0, alpha(CYAN, 0.30))
        g.setColorAt(0.6, alpha(MAGENTA, 0.10))
        g.setColorAt(1, alpha(CYAN, 0))
        p.fillRect(self.rect(), g)
        hex_ = sechseck(c, 40, 30)
        fl = QLinearGradient(c.x() - 40, c.y() - 40, c.x() + 40, c.y() + 40)
        fl.setColorAt(0, alpha(CYAN, 0.28))
        fl.setColorAt(1, alpha(MAGENTA, 0.22))
        p.setBrush(fl)
        p.setPen(QPen(alpha(CYAN, 0.9), 2))
        p.drawPolygon(hex_)
        p.setPen(QPen(QColor("#ffffff"), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(44, 62), QPointF(55, 73), QPointF(78, 47)])


class _LeerZustand(Flaeche):
    """Alles entschieden: freundlicher, leuchtender Leerzustand."""

    def __init__(self, zur_werkstatt):
        super().__init__("karte")
        l = QHBoxLayout(self)
        l.setContentsMargins(34, 24, 34, 24)
        l.setSpacing(26)
        l.addWidget(_FertigZeichen(), 0, Qt.AlignVCenter)
        sp = QVBoxLayout()
        sp.setSpacing(6)
        sp.addStretch(1)
        self.titel = label("Alles entschieden", None)
        self.titel.setStyleSheet("font-size: 26px; font-weight: 700; color: #ffffff;")
        sp.addWidget(self.titel)
        self.text = label("", "dim", wort=True)
        sp.addWidget(self.text)
        self.b_werkstatt = knopf("🖐️ Neues kneten", "primaer", zur_werkstatt)
        sp.addSpacing(6)
        sp.addWidget(self.b_werkstatt, 0, Qt.AlignLeft)
        sp.addStretch(1)
        l.addLayout(sp, 1)

    def setze(self, fertig: int, gesamt: int):
        if gesamt:
            self.titel.setText("Alles entschieden")
            self.text.setText(f"{fertig} von {gesamt} Modellen geschafft. Sobald die KI etwas Neues geknetet hat, erscheint es hier.")
        else:
            self.titel.setText("Gerade wartet nichts auf dich")
            self.text.setText("Sobald ein Modell fertig geknetet ist, erscheint es hier. Neues anstoßen kannst du in der Werkstatt "
                              "(Bild hineinziehen, „Kneten!“).")


class EntscheidKachel(_FlaechenKnopf):
    """Kompakte Kachel eines wartenden Modells. Einfachklick = auswählen, Doppelklick = 3D (``doppelt``)."""

    ECKEN = (18, 5, 18, 5)

    def __init__(self, v: dict, d: dict, nr: int, von: int, breite=KACHEL_BREITE):
        super().__init__()
        self.version = v
        self.setFixedWidth(breite)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setToolTip("Klick = Vorschau · Doppelklick = in 3D ansehen")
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
        for c in self.findChildren(QWidget):                 # alles durchlässig: der Klick landet immer auf der Kachel
            if c not in self.punkte:
                self._durchlaessig(c)
        for c in self.punkte:
            self._durchlaessig(c)
        self.setFixedHeight(self.sizeHint().height())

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


class _GrossesBild(BildFeld):
    """Das große Vorschaubild: Doppelklick öffnet 3D."""

    doppelt = Signal()

    def mouseDoubleClickEvent(self, e):
        e.accept()
        self.doppelt.emit()


class VorschauPanel(Flaeche):
    """Fester Vorschaubereich rechts: großes Ergebnisbild (mit Durchblättern), Vorlage klein, Zahlen, Prüfampel, Knopf nach 3D."""

    oeffnen = Signal()

    def __init__(self):
        super().__init__("karte")
        self.setFixedWidth(VORSCHAU_BREITE)
        self._bilder: list = []
        self._nr = 0
        l = QVBoxLayout(self)
        l.setContentsMargins(16, 14, 16, 14)
        l.setSpacing(8)
        self.leer = label("Wähle links ein Modell aus.\nHier siehst du es dann groß.", "dim", wort=True)
        self.leer.setAlignment(Qt.AlignCenter)
        l.addWidget(self.leer, 1)
        self.inhalt = QWidget()
        i = QVBoxLayout(self.inhalt)
        i.setContentsMargins(0, 0, 0, 0)
        i.setSpacing(8)
        l.addWidget(self.inhalt, 1)
        self.name = label("", None)
        self.name.setStyleSheet("font-size: 20px; font-weight: 700; color: #ffffff;")
        i.addWidget(self.name)
        self.unter = label("", "klein")
        i.addWidget(self.unter)
        self.gross = _GrossesBild("ERGEBNIS", ORANGE, platzhalter="noch keine Vorschau", min_groesse=(200, 220))
        self.gross.setCursor(Qt.PointingHandCursor)
        self.gross.setToolTip("Doppelklick = in 3D ansehen")
        self.gross.doppelt.connect(self.oeffnen)
        i.addWidget(self.gross, 1)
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
        self.vorlage.setToolTip("Vorlage (das Bild, aus dem geknetet wurde)")
        nav.addWidget(self.vorlage)
        nav.addStretch(1)
        nav.addWidget(self.b_zurueck)
        nav.addWidget(self.zaehler)
        nav.addWidget(self.b_vor)
        nav.addStretch(1)
        i.addLayout(nav)
        self.zahlen = label("", None, wort=True)
        self.zahlen.setStyleSheet("color: #ffffff; font-weight: 600;")
        i.addWidget(self.zahlen)
        self.ampel = QWidget()
        self.ampel_l = FlowLayout(self.ampel, 5)
        i.addWidget(self.ampel)
        self.wuensche = label("", "warn", wort=True)
        i.addWidget(self.wuensche)
        self.b_3d = GrosserKnopf("In 3D ansehen & entscheiden", "Dort drehst du das Modell und entscheidest", "primaer", self.oeffnen)
        i.addWidget(self.b_3d)
        self.timer = QTimer(self)
        self.timer.setInterval(WECHSEL_MS)
        self.timer.timeout.connect(self._auto)
        self.setze(None, None)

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
        if v["modell_status"] == "verworfen":
            st = "verworfen"
        self.unter.setText(f"v{v['version']} · {v['bereich_name']} · {st}")
        self._bilder = list(v.get("vorschauen") or ([v["vorschau"]] if v.get("vorschau") else []))
        self._nr = 0
        self._zeige_bild()
        vm = QPixmap(str(v["quelle"])) if v.get("quelle") else QPixmap()
        self.vorlage.setVisible(not vm.isNull())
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
        n = entscheidung.wunsch_anzahl(d["vd"], marken=d["marken"]) if v["status"] in WARTET else 0     # bei Entschiedenem nicht mehr offen
        self.wuensche.setText(("1 offener Wunsch" if n == 1 else f"{n} offene Wünsche") if n else "")
        self.wuensche.setVisible(bool(n))
        self.b_3d.setze_text("In 3D ansehen & entscheiden" if v["status"] in WARTET and v["modell_status"] != "verworfen" else "In 3D ansehen",
                             "Dort drehst du das Modell und entscheidest" if v["status"] in WARTET else "Dort kannst du speichern oder die Abnahme zurücknehmen")

    def _zeige_bild(self):
        n = len(self._bilder)
        self.gross.setze_bild(self._bilder[self._nr] if n else None)
        mehr = n > 1
        for w in (self.b_zurueck, self.b_vor, self.zaehler):
            w.setVisible(mehr)
        self.zaehler.setText(f"{self._nr + 1} / {n}")
        if mehr:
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


class AbnahmeAnsicht(QWidget):
    """Seite „Entscheiden“ (Schlüssel bleibt ``abnahme``): feste Kacheln links, große Vorschau rechts; entschieden wird in 3D."""

    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self._wartend: list[dict] = []
        self._fertige: list[dict] = []
        self._gewaehlt: tuple[str, str] | None = None         # (Bereich, Modell) der ausgewählten Kachel
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(14, 12, 14, 14)
        aussen.setSpacing(10)
        kopf = QHBoxLayout()
        kopf.setSpacing(18)
        tl = QVBoxLayout()
        tl.setSpacing(2)
        self.titel = h2("Entscheiden")
        tl.addWidget(self.titel)
        tl.addWidget(label("Hier siehst du alle Modelle auf einen Blick. Entscheiden (Passt so, Nachbessern, Verwerfen) kannst du in der 3D-Ansicht. "
                           "Abnehmen kannst nur du, nie die KI.", "dim", wort=True))
        self.hinweis = label("Klick = Vorschau  ·  Doppelklick = in 3D ansehen", None)
        self.hinweis.setStyleSheet(f"color: {FARBEN['cyan']}; font-size: 13px; font-weight: 600; padding-top: 3px;")
        tl.addWidget(self.hinweis)
        kopf.addLayout(tl, 1)
        fl = QVBoxLayout()
        fl.setSpacing(4)
        self.fortschritt_text = label("", "fett")
        self.fortschritt_text.setAlignment(Qt.AlignRight)
        self.fortschritt = Fortschritt()
        self.fortschritt.setFixedWidth(280)
        self.b_alle = GrosserKnopf("▶  Alle der Reihe nach ansehen", "Öffnet das erste wartende Modell in 3D – danach geht es von selbst weiter",
                                   "primaer", self.in_3d)
        self.b_alle.setFixedWidth(280)
        fl.addWidget(self.fortschritt_text)
        fl.addWidget(self.fortschritt)
        fl.addWidget(self.b_alle)
        kopf.addLayout(fl, 0)
        aussen.addLayout(kopf)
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
        self.leer = _LeerZustand(lambda: kontext.gehe_zu.emit("werkstatt"))
        l.addWidget(self.leer)
        self.warte_titel = h3("Wartet auf dich")
        l.addWidget(self.warte_titel)
        self.warte = QWidget()
        self.warte_l = FlowLayout(self.warte, 12)
        l.addWidget(self.warte)
        self.fertig_titel = h3("Schon entschieden")
        l.addWidget(self.fertig_titel)
        self.fertig = QWidget()
        self.fertig_l = FlowLayout(self.fertig, 12)
        l.addWidget(self.fertig)
        l.addStretch(1)
        self.vorschau = VorschauPanel()
        self.vorschau.oeffnen.connect(self.oeffne_gewaehlte)
        mitte.addWidget(self.vorschau, 0)
        self._kacheln: list = []
        self._fertig_kacheln: list = []
        kontext.daten_geaendert.connect(self.neu)
        kontext.projekt_geaendert.connect(self._projekt_neu)
        self.neu()

    def resizeEvent(self, e):
        """Auf großen Fenstern darf die Vorschau mitwachsen (sonst bleibt rechts viel Leere)."""
        self.vorschau.setFixedWidth(max(VORSCHAU_BREITE, min(660, int(self.width() * 0.38))))
        super().resizeEvent(e)

    # ---------- Aufbau ----------
    def _projekt_neu(self, _=None):
        self._gewaehlt = None
        self.neu()

    def neu(self, *_):
        """Baut die Kacheln neu auf (nur bei geänderten Daten, nicht bei Klicks: so springt nichts)."""
        k = self.kontext
        for lay in (self.warte_l, self.fertig_l):
            leeren(lay)
        self._kacheln, self._fertig_kacheln = [], []
        self.titel.setText(f"Entscheiden – {k.projekt_name()}" if k.projekt else "Entscheiden")
        alle = versionen_uebersicht(k, mit_verworfen=True)
        self._wartend = [v for v in alle if v["status"] in WARTET and v["modell_status"] != "verworfen"]
        self._fertige = [v for v in alle if v["status"] in ENTSCHIEDEN or v["modell_status"] == "verworfen"][:24]
        nummer, gesamt = fortschritt(k)
        self.fortschritt_text.setText(f"{nummer} von {gesamt} entschieden" if gesamt else "nichts zu entscheiden")
        self.fortschritt.setze(nummer, gesamt)
        self.fortschritt.setVisible(bool(gesamt))
        self.b_alle.setVisible(bool(self._wartend))
        self.leer.setVisible(not self._wartend)
        self.leer.setze(nummer, gesamt)
        for i, v in enumerate(self._wartend, 1):
            c = EntscheidKachel(v, kachel_daten(k, v), i, len(self._wartend))
            self._verdrahte(c, v)
            self.warte_l.addWidget(c)
            self._kacheln.append(c)
        for v in self._fertige:
            if v["modell_status"] == "verworfen":
                text, farbe = "verworfen", FARBEN["line"]
            elif v["status"] == "abgenommen":
                text, farbe = "abgenommen ✓", STATUS_FARBEN["fertig"]
            else:
                text, farbe = "zurückgegeben", STATUS_FARBEN["arbeit"]
            c = Kachel(v["vorschau"], v["name"], f"v{v['version']} · {v['bereich_name']}", text, farbe, vorlage=v.get("quelle"))
            c.setToolTip("Klick = Vorschau · Doppelklick = in 3D ansehen")
            self._verdrahte(c, v)
            self.fertig_l.addWidget(c)
            self._fertig_kacheln.append(c)
        for w in (self.warte_titel, self.warte):
            w.setVisible(bool(self._wartend))
        for w in (self.fertig_titel, self.fertig):
            w.setVisible(bool(self._fertige))
        self.warte.updateGeometry()
        self.fertig.updateGeometry()
        if self._gewaehlt and self._finde(*self._gewaehlt) is None:
            self._gewaehlt = None
        self._zeige_auswahl()

    def _verdrahte(self, c, v: dict):
        c.version = v
        c.clicked.connect(lambda _=False, v=v: self.waehle(v["bereich"], v["modell"]))
        c.doppelt.connect(lambda v=v: self.oeffne(v))

    def _finde(self, bereich: str, modell: str) -> dict | None:
        return next((v for v in self._wartend + self._fertige if (v["bereich"], v["modell"]) == (bereich, modell)), None)

    def _zeige_auswahl(self):
        """Hebt die gewählte Kachel hervor und füllt die Vorschau – ohne etwas umzubauen."""
        v = self._finde(*self._gewaehlt) if self._gewaehlt else None
        for c in self._kacheln + self._fertig_kacheln:
            c.setze_gewaehlt(v is not None and (c.version["bereich"], c.version["modell"]) == self._gewaehlt)
        self.vorschau.setze(v, kachel_daten(self.kontext, v) if v else None)

    # ---------- Bedienung ----------
    def waehle(self, bereich: str, modell: str):
        """Einfachklick (oder Klick im Projektbaum): Modell auswählen und Vorschau zeigen. Die Seite bleibt, die Kacheln bleiben."""
        v = self._finde(bereich, modell)
        if v is None:
            return
        if self._gewaehlt != (bereich, modell):
            self._gewaehlt = (bereich, modell)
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

    def in_3d(self):
        """„Alle der Reihe nach ansehen“: das erste wartende Modell in 3D."""
        if self._wartend:
            self.oeffne(self._wartend[0])
