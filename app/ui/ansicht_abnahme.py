"""Entscheiden: ruhige Übersicht aller Modelle, die auf dein Urteil warten.

Einfachklick auf eine Kachel wählt sie aus und zeigt rechts eine große Vorschau (nichts springt, die Kacheln bleiben an ihrem Platz).
Doppelklick auf eine Kachel oder auf das große Bild öffnet die 3D-Ansicht. Entschieden wird nur dort (Passt so / Nachbessern / Verwerfen),
über dieselbe Logik wie überall (``app.ui.entscheidung``). Abnehmen kann nur Timo hier im Programm, nie die KI.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QFrame, QHBoxLayout, QInputDialog, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app import kern
from app.theme import FARBEN, STATUS_FARBEN
from app.ui import entscheidung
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
            "offene": entscheidung.offene_anmerkungen(vd.parent.parent if vd else None)}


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
        self.titel.setProperty("rolle", "h1")
        from app.theme import kopf_schrift
        kopf_schrift(self.titel, 32)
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
        if d.get("offene"):                                  # gespeicherte Wünsche sind sichtbar, auch wenn noch nicht „Nachbessern“ geklickt wurde
            self.anmerkungen = self._durchlaessig(label("✎ " + entscheidung.anmerkungs_chip(len(d["offene"])), "etikett", art="ki"))
            l.addWidget(self.anmerkungen, 0, Qt.AlignLeft)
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
    verwerfen = Signal()                 # „Modell verwerfen“
    version_gewaehlt = Signal(object)    # Versionsnummer (int) oder "eingabe"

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
        self.zahlen = label("", None, wort=True)
        self.zahlen.setStyleSheet("color: #ffffff; font-weight: 600;")
        i.addWidget(self.zahlen)
        self.ampel = QWidget()
        self.ampel_l = FlowLayout(self.ampel, 5)
        i.addWidget(self.ampel)
        self.wuensche = label("", "warn", wort=True)         # gespeicherte Anmerkungen, auch ohne „Nachbessern“
        i.addWidget(self.wuensche)
        self.b_nehmen = GrosserKnopf("✓  Diese Version nehmen", "", "primaer", self.nehmen)
        karte(self.b_nehmen, "Diese Version nehmen", "Die gerade gezeigte Version ist fertig und wird bereitgestellt. Das kannst nur du entscheiden.")
        self.b_nachbessern = GrosserKnopf("↻  Keine passt – nachbessern", "", "neutral", self.nachbessern)
        self.b_verwerfen = GrosserKnopf("✗  Modell verwerfen", "", "gefahr", self.verwerfen)
        karte(self.b_verwerfen, "Modell verwerfen", "Das ganze Modell fliegt aus der Warteschlange. Du kannst es später wieder aufnehmen.")
        for b in (self.b_nehmen, self.b_nachbessern, self.b_verwerfen):
            i.addWidget(b)
        self.b_3d = knopf("🧊 In 3D genauer ansehen", None, self.oeffnen,
                          ("In 3D genauer ansehen", "Öffnet die 3D-Ansicht: drehen, zoomen, Stellen markieren. Entscheiden geht auch hier."))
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
            self.wuensche.setText("✎ " + entscheidung.anmerkungs_chip(len(offene)) + " (noch nicht abgeschickt):\n" +
                                  "\n".join(f"v{n_}: {t}" for n_, t in offene[:4]) + (f"\n… und {len(offene) - 4} weitere" if len(offene) > 4 else ""))
        self.wuensche.setVisible(bool(offene))
        self.b_nachbessern.untertext.setVisible(False)
        karte(self.b_nachbessern, "Keine Version passt – nachbessern",
              (f"{len(offene)} Anmerkung{'en' if len(offene) != 1 else ''} werden mitgegeben." if offene else
               "Du hast noch nichts notiert. Beim Klick fragt das Programm kurz, was anders werden soll.") +
              " Danach knetet das Programm neu oder dein KI-Assistent übernimmt.")
        offen = v["status"] in WARTET and v["modell_status"] != "verworfen"
        for b in (self.b_nehmen, self.b_nachbessern, self.b_verwerfen):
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
        self.vorschau.version_gewaehlt.connect(self._version_zeigen)
        self.vorschau.nehmen.connect(self._nehmen)
        self.vorschau.nachbessern.connect(self._nachbessern)
        self.vorschau.verwerfen.connect(self._verwerfen)
        self._gezeigt = None                                   # gerade groß gezeigte Version (int) oder "eingabe"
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
        self._wartend = [v for v in alle if entscheidung.wartet(k, v)]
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
        if self._gewaehlt is None and self._wartend and getattr(self, "_automatisch_weiter", False):
            self._automatisch_weiter = False
            self.waehle(self._wartend[0]["bereich"], self._wartend[0]["modell"])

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
        if v is not None:
            self._versionen_zeigen(v)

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
        if entscheidung.abnehmen(z, self._bestaetigen, self._meld, offen):
            from app.ui.ansicht_3d import _feiern
            _feiern(self, getattr(self.vorschau, "b_nehmen", None))
            self._nach_entscheidung(v, "Abgenommen", folge)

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
        if v is not None and entscheidung.neu_kneten(z, self._meld, self._nachbessern_text, self._nachbessern_menue.chips.arten()):
            self._nach_entscheidung(v, "Nachbessern geschickt", folge)

    def _ki(self):
        v, z = self._ziel()
        folge = self._folge(v) if v else None
        if v is not None and entscheidung.ki_beauftragen(z, self._meld, self._nachbessern_text, self._nachbessern_menue.chips.arten()):
            self._nach_entscheidung(v, "Nachbessern geschickt", folge)

    def beginnen(self):
        """„Mit dem ersten beginnen“: das erste wartende Modell rechts zeigen (kein Sprung in die 3D-Ansicht)."""
        if self._wartend:
            self.waehle(self._wartend[0]["bereich"], self._wartend[0]["modell"])

    def in_3d(self):
        """„Alle der Reihe nach ansehen“: das erste wartende Modell in 3D."""
        if self._wartend:
            self.oeffne(self._wartend[0])
