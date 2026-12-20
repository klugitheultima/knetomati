"""Ergebnis ansehen & entscheiden: Modell drehen, Stellen markieren, anpassen – und dann abnehmen, nachbessern oder verwerfen.

Der Ablauf steht rechts von oben nach unten: 1 Steckbrief, 2 Deine Wünsche, 3 Anpassen, darunter fest die Entscheidung.
Abnehmen geht nur hier in der Oberfläche (nie per KI/MCP).
"""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import QPoint, QSize, QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QSlider, QVBoxLayout, QWidget, QWidgetAction)

from app import kern, kneten, protokoll
from app.ansicht3d import Ansicht3D
from app.ui import entscheidung
from app.ui.bausteine import h2, knopf, label, mit_mikro, rahmen, textfeld, zeile
from app.ui.dialoge import _Dialog
from app.ui.material_panel import MaterialAbschnitt
from app.ui.panel_stil import (Abschnitt, AktionsKnopf, GrosserKnopf, SeitenPanel, ampel_zeile, banner, leeren,
                               trennlinie)

REDUZIER_MIN, REDUZIER_MAX = 2_000, 100_000


def _meter(v) -> str:
    return f"{v:.2f}".replace(".", ",")


def _tausend(n) -> str:
    return f"{int(n):,}".replace(",", " ")


class _GroesseDialog(_Dialog):
    """Größe in Metern festlegen: Höhe und/oder Länge. 0 = nicht ändern."""

    def __init__(self, parent, jetzt: str):
        super().__init__(parent, "Größe festlegen", 420)
        self.l.addWidget(label("Sag, wie groß das Modell in deinem Spiel sein soll (in Metern). "
                               "Es wird gleichmäßig skaliert, die Form bleibt gleich. "
                               "Felder auf „nicht ändern“ lassen, was du nicht festlegen willst.", "dim", wort=True))
        if jetzt:
            self.l.addWidget(label("Jetzt: " + jetzt, "klein"))
        self.hoehe = self._spin()
        self.laenge = self._spin()
        self.feld("Höhe (oben–unten) in Metern")
        self.l.addWidget(self.hoehe)
        self.feld("Länge (längste Seite am Boden) in Metern")
        self.l.addWidget(self.laenge)
        self.fuss("Größe festlegen", self.accept)

    @staticmethod
    def _spin() -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(0.0, 1000.0)
        s.setDecimals(3)
        s.setSingleStep(0.1)
        s.setSpecialValueText("nicht ändern")
        s.setSuffix(" m")
        return s

    def masse(self) -> list[dict]:
        out = []
        for was, feld in (("hoehe", self.hoehe), ("laenge", self.laenge)):
            if feld.value() > 0:
                out.append({"was": was, "wert": feld.value(), "wert2": None, "einheit": "m", "art": "genau"})
        return out


class Ansicht3DSeite(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self._ausstehend: dict[str, dict] = {}    # job_id -> Nachbearbeitung (neue Version fertigstellen)
        self._neu_punkt = None                    # (punkt, kamera) der noch unbenannten Markierung
        self._marken: list[dict] = []
        self._letzter_ordner: Path | None = None  # zuletzt gespeichert (für „Ordner öffnen“)
        self._anm_vd: Path | None = None
        raster = QVBoxLayout(self)
        raster.setContentsMargins(0, 0, 0, 0)
        raster.setSpacing(6)
        kopf = zeile(h2("Ergebnis ansehen & entscheiden"),
                     label("Dreh das Modell, markiere Stellen, die sich ändern sollen – und entscheide dann rechts unten.", "dim"), "|")
        kopf.setContentsMargins(6, 0, 0, 0)
        raster.addWidget(kopf)
        # Warteschlange: „Wartet auf dich: 2 von 3“ mit Vorheriges/Nächstes und Namens-Chips (Reihenfolge wie in „Entscheiden“)
        self._wl_hinweis: tuple[str, tuple] | None = None      # (Text, (Bereich, Modell, Version), für die er gilt)
        self.warteleiste = rahmen("leiste", "fluss", 6, (10, 6, 10, 6))
        self.warteleiste.setObjectName("warteleiste")
        self.warteleiste.hide()
        raster.addWidget(self.warteleiste)
        hl = QHBoxLayout()
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(10)
        raster.addLayout(hl, 1)

        # --- links: Bühne
        links = QVBoxLayout()
        links.setSpacing(8)
        leiste = rahmen("leiste", "fluss", 4, (8, 6, 8, 6))
        self.modi = QButtonGroup(self)
        self.modi.setExclusive(True)
        self.knoepfe = {}
        for name, text in (("textur", "🎨 Textur"), ("draht", "🕸️ Drahtgitter"), ("ohne_farbe", "⬜ Ohne Farbe")):
            b = knopf(text, "werkzeug", checkbar=True)
            b.clicked.connect(lambda _=False, n=name: self.ansicht.modus(n))
            self.modi.addButton(b)
            leiste.layout().addWidget(b)
            self.knoepfe[name] = b
        self.knoepfe["textur"].setChecked(True)
        self.b_markieren = knopf("⭕ Markieren", "werkzeug", checkbar=True, tip="Klick aufs Modell setzt eine Markierung mit Blickwinkel")
        self.b_markieren.toggled.connect(self._markier_modus)
        leiste.layout().addWidget(self.b_markieren)
        b = knopf("✏️ Aufmalen", "werkzeug", tip="kommt später")
        b.setEnabled(False)
        leiste.layout().addWidget(b)
        self.b_masst = knopf("🧍 Maßstab 1,8 m", "werkzeug", checkbar=True)
        self.b_masst.toggled.connect(lambda an: self.ansicht.masstab(an))
        leiste.layout().addWidget(self.b_masst)
        leiste.layout().addWidget(knopf("🎥 RTS-Kamera", "werkzeug", lambda: self.ansicht.rts_kamera(), "Schräg von oben wie im Strategiespiel"))
        b = knopf("💡 Licht", "werkzeug", tip="kommt später")
        b.setEnabled(False)
        leiste.layout().addWidget(b)
        leiste.layout().addWidget(knopf("📸 Bild speichern", "werkzeug", self._bild_speichern))
        leiste.layout().addStretch(1)
        links.addWidget(leiste)
        self.ansicht = Ansicht3D()
        self.ansicht.setMinimumSize(420, 340)
        self.ansicht.markiert.connect(self._markiert)
        self.ansicht.markierung_gewaehlt.connect(self._marke_fokus)
        self.ansicht.webgl_status.connect(self._webgl)
        buehne = rahmen("buehne", "v", 4, (0, 0, 0, 0))            # organischer Rahmen um das WebGL-Feld
        buehne.layout().addWidget(self.ansicht, 1)
        links.addWidget(buehne, 1)
        self.info = label("Ziehen = drehen · Mausrad = zoomen · Rechtsklick = verschieben", "klein")
        self.info.setContentsMargins(14, 0, 10, 0)
        buehne.layout().addWidget(self.info)
        self.versionen = QListWidget()
        self.versionen.setViewMode(QListWidget.IconMode)
        self.versionen.setFlow(QListWidget.LeftToRight)
        self.versionen.setWrapping(False)
        self.versionen.setGridSize(QSize(100, 104))
        self.versionen.setIconSize(QSize(72, 72))
        self.versionen.setFixedHeight(118)
        self.versionen.setObjectName("versionen")
        self.versionen.setMovement(QListWidget.Static)
        self.versionen.currentItemChanged.connect(self._version_gewaehlt)
        links.addWidget(self.versionen)
        hl.addLayout(links, 1)

        # --- rechts: Panel im gleichen organischen Stil wie der Rest
        self.panel = SeitenPanel(352)
        hl.addWidget(self.panel)
        self.titel = h2("Kein Modell gewählt")
        self.titel.setWordWrap(True)
        self.titel.setContentsMargins(0, 6, 0, 0)
        self.panel.kopf.addWidget(self.titel)
        self.status_hinweis = banner("", "warn")
        self.panel.kopf.addWidget(self.status_hinweis)
        m = self.panel.mitte

        # 1 Steckbrief
        s1 = Abschnitt("1", "Steckbrief", "Das ist das Modell, das die KI geknetet hat.")
        self.kv = QVBoxLayout()
        self.kv.setSpacing(2)
        s1.add(self.kv)
        self.pruef_titel = label("Mini-Prüfung", "klein")
        s1.add(self.pruef_titel)
        self.pruef = QVBoxLayout()
        self.pruef.setSpacing(3)
        s1.add(self.pruef)
        m.addWidget(s1)
        m.addWidget(trennlinie())

        # M Materialien (nur sichtbar, wenn das Modell Materialplätze hat)
        self.material = MaterialAbschnitt(kontext, self.ansicht, self._meld)
        self.ansicht.flaeche_gewaehlt.connect(self.material.flaeche_gewaehlt)
        m.addWidget(self.material)
        self.material_linie = trennlinie()
        m.addWidget(self.material_linie)

        # 2 Deine Wünsche
        s2 = Abschnitt("2", "Deine Wünsche", "Was soll anders werden? Markiere Stellen am Modell oder schreib es allgemein auf.")
        self.wuensche = QVBoxLayout()
        self.wuensche.setSpacing(5)
        s2.add(self.wuensche)
        self.b_stelle = knopf("⭕ Stelle am Modell markieren", klick=lambda: self.b_markieren.setChecked(True),
                              tip="Schaltet oben „Markieren“ ein – dann klickst du auf die Stelle am Modell")
        s2.add(self.b_stelle)
        self.neu_box = QWidget()
        nb = QVBoxLayout(self.neu_box)
        nb.setContentsMargins(0, 0, 0, 0)
        nb.setSpacing(5)
        self.marke_hinweis = label("", "warn", wort=True)
        nb.addWidget(self.marke_hinweis)
        self.neu_text = QLineEdit()
        self.neu_text.setPlaceholderText("Was soll sich an dieser Stelle ändern?")
        self.neu_text.returnPressed.connect(self._marke_anlegen)
        nb.addWidget(mit_mikro(self.neu_text))
        self.b_marke = knopf("＋ Wunsch speichern", klick=self._marke_anlegen)
        nb.addWidget(self.b_marke)
        self.neu_box.hide()
        s2.add(self.neu_box)
        s2.add(label("Allgemeine Anmerkung (gilt fürs ganze Modell)", "klein"))
        self.anmerkung = textfeld(hoehe=64, platzhalter="z. B. Griff zu dick, Klinge matter …")
        self.anmerkung.textChanged.connect(lambda: self._anm_timer.start())
        s2.add(mit_mikro(self.anmerkung))
        self._anm_timer = QTimer(self)
        self._anm_timer.setSingleShot(True)
        self._anm_timer.setInterval(700)
        self._anm_timer.timeout.connect(self._anmerkung_speichern)
        m.addWidget(s2)
        m.addWidget(trennlinie())

        # 3 Anpassen
        s3 = Abschnitt("3", "Anpassen", "Verändert das Modell selbst. Dabei entsteht eine neue Version – die alte bleibt erhalten.")
        self.reduz_regler = QSlider(Qt.Horizontal)
        self.reduz_regler.setRange(REDUZIER_MIN, REDUZIER_MAX)
        self.reduz_regler.setSingleStep(500)
        self.reduz_regler.setPageStep(5_000)
        self.reduz_regler.setValue(8_000)
        self.reduz_regler.valueChanged.connect(self._regler)
        self.reduz_wert = label("", "fett")
        s3.add(label("Dreiecke sind die kleinen Flächen, aus denen das Modell besteht. Weniger davon = schnelleres Spiel, gröbere Form.", "klein", wort=True))
        s3.add(zeile(label("Ziel:", "dim"), self.reduz_wert, "|"))
        s3.add(self.reduz_regler)
        self.b_reduz = AktionsKnopf("📉", "Leichter machen fürs Spiel", "", self._reduzieren)
        s3.add(self.b_reduz)
        self.b_ausr = AktionsKnopf("🧭", "Richtig hinstellen (Boden unten, mittig)",
                                   "Damit es im Spiel gut zu platzieren ist.", self._ausrichten)
        s3.add(self.b_ausr)
        self.b_masst_setzen = AktionsKnopf("📏", "Größe festlegen …", "Du sagst, wie hoch oder lang es sein soll.", self._masstab_setzen)
        s3.add(self.b_masst_setzen)
        s3.add(AktionsKnopf("🎨", "Textur backen", "Packt die Farben fest in ein Bild.", spaeter=True))
        s3.add(AktionsKnopf("🪜", "LOD (Detailstufen)", "Einfachere Fassungen für die Ferne.", spaeter=True))
        m.addWidget(s3)
        m.addStretch(1)
        self._regler(8_000)

        # 4 Deine Entscheidung (fest unten)
        u = self.panel.unten
        u.addWidget(trennlinie())
        s4 = Abschnitt("4", "Deine Entscheidung", "")
        u.addWidget(s4)
        u = s4.inhalt
        self.box_offen = QWidget()
        bo = QVBoxLayout(self.box_offen)
        bo.setContentsMargins(0, 0, 0, 0)
        bo.setSpacing(6)
        self.b_ok = GrosserKnopf("✓  Passt so – abnehmen", "Fertig – wird bereitgestellt.", "primaer", self._abnehmen)
        bo.addWidget(self.b_ok)
        zwei = QHBoxLayout()
        zwei.setSpacing(6)
        self.b_nachbessern = GrosserKnopf("↻  Nachbessern", "mit deinen Wünschen", "neutral", self._nachbessern_zeigen)
        self.b_weg = GrosserKnopf("✗  Verwerfen", "weg damit", "gefahr", self._verwerfen)
        zwei.addWidget(self.b_nachbessern)
        zwei.addWidget(self.b_weg)
        bo.addLayout(zwei)
        # Nachbessern öffnet ein kleines Menü mit zwei Wegen (spart Platz im Panel)
        self.nachbessern_menue, self.b_neu_kneten, self.b_ki = entscheidung.baue_nachbessern_menue(self, self._neu_kneten, self._ki_beauftragen)
        u.addWidget(self.box_offen)

        self.box_fertig = QWidget()
        bf = QVBoxLayout(self.box_fertig)
        bf.setContentsMargins(0, 0, 0, 0)
        bf.setSpacing(6)
        self.fertig_text = label("", "dim", wort=True)
        bf.addWidget(self.fertig_text)
        self.b_speichern = GrosserKnopf("💾  Modell speichern unter …", "Kopiert die GLB-Datei dorthin, wo du sie brauchst.", "primaer", self._speichern_unter)
        bf.addWidget(self.b_speichern)
        self.b_ordner = AktionsKnopf("📂", "Ordner öffnen", "Zeigt die fertige Datei im Dateimanager.", self._ordner_oeffnen)
        bf.addWidget(self.b_ordner)
        self.b_zuruecknehmen = AktionsKnopf("↩", "Abnahme zurücknehmen", "Doch noch nicht fertig? Dann ist es wieder offen.", self._zuruecknehmen)
        bf.addWidget(self.b_zuruecknehmen)
        self.box_fertig.hide()
        u.addWidget(self.box_fertig)

        self.box_verworfen = QWidget()
        bv = QVBoxLayout(self.box_verworfen)
        bv.setContentsMargins(0, 0, 0, 0)
        self.b_aufnehmen = AktionsKnopf("↩", "Wieder aufnehmen", "Das Modell war verworfen – jetzt wieder offen.", self._wieder_aufnehmen)
        bv.addWidget(self.b_aufnehmen)
        self.box_verworfen.hide()
        u.addWidget(self.box_verworfen)
        self.meldung = label("", "ok", wort=True)
        self.meldung.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.meldung.hide()
        u.addWidget(self.meldung)

        kontext.auswahl_geaendert.connect(self.neu)
        kontext.daten_geaendert.connect(self._daten)
        kontext.job_ereignis.connect(self._job)
        self.neu()

    # ---------- Laden ----------
    def _webgl(self, ok, text):
        self.info.setText("Ziehen = drehen · Mausrad = zoomen · Rechtsklick = verschieben" if ok else
                          "3D nicht verfügbar – Vorschaubild statt Modell. " + text)

    def _daten(self):
        self._versionsliste()
        self._entscheidung_zeigen()

    def _versionsliste(self):
        k = self.kontext
        self.versionen.blockSignals(True)
        self.versionen.clear()
        md = k.modell_dir()
        if md is not None:
            q = [p for p in sorted((md / "quellen").glob("*")) if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")] if (md / "quellen").is_dir() else []
            if q:
                it = QListWidgetItem(QIcon(QPixmap(str(q[0])).scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation)), "Eingabe")
                it.setData(Qt.UserRole, -1)
                it.setFlags(it.flags() & ~Qt.ItemIsSelectable)
                self.versionen.addItem(it)
            for n in kern.wert("projekte.versionen_liste", md, standard=[]):
                vd = md / "versionen" / f"v{n}"
                vorschau = sorted((vd / "vorschau").glob("*.png")) if (vd / "vorschau").is_dir() else []
                man = kern.wert("versionen.manifest_lesen", vd, standard={})
                it = QListWidgetItem(f"v{n}" + (" ✓" if man.get("status") == "abgenommen" else ""))
                if vorschau:
                    it.setIcon(QIcon(QPixmap(str(vorschau[0])).scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
                it.setData(Qt.UserRole, n)
                self.versionen.addItem(it)
                if k.version == n:
                    self.versionen.setCurrentItem(it)
        self.versionen.blockSignals(False)

    def _auftrag(self):
        """Neuester Auftrag zu diesem Modell (für Prüfliste und Statuswechsel)."""
        return entscheidung.auftrag_zum_modell(self.kontext)

    def _modellstatus(self) -> str:
        k = self.kontext
        return kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}).get("status", "")

    def neu(self):
        k = self.kontext
        md = k.modell_dir()
        self._neu_punkt = None
        self.neu_box.hide()
        self.meldung.hide()
        if md is None:
            self.titel.setText("Kein Modell gewählt")
            self._fuelle_kv([("Wähle links im Baum ein Modell", "")])
            self._fuelle_pruefung([])
            self._material_zeigen(None, leer=True)
            self.ansicht.leeren()
            self._versionsliste()
            self._zeige_wuensche([])
            self._anm_laden(None)
            self._entscheidung_zeigen()
            return
        if k.version is None:
            vs = kern.wert("projekte.versionen_liste", md, standard=[])
            if vs:
                k.version = vs[-1]
        self._versionsliste()
        vd = k.version_dir()
        mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={})
        if k.version is None or vd is None or not vd.is_dir():
            self.titel.setText(mj.get("name", k.modell) + " · noch keine Version")
            self._fuelle_kv([("Status", "Noch nichts geknetet")])
            self._fuelle_pruefung([])
            self._material_zeigen(None, leer=True)
            self.ansicht.leeren()
            self._zeige_wuensche([])
            self._anm_laden(None)
            self._entscheidung_zeigen()
            return
        self.titel.setText(f"{mj.get('name', k.modell)} · v{k.version}")
        vorschau = sorted((vd / "vorschau").glob("*.png")) if (vd / "vorschau").is_dir() else []
        self.ansicht.laden(vd / "modell.glb", vorschau[0] if vorschau else None)
        man = kern.wert("versionen.manifest_lesen", vd, standard={})
        gi = kern.wert("glb.info", vd / "modell.glb", standard=None) if (vd / "modell.glb").is_file() else None
        zeilen = []
        quelle = {"ki": "KI (TRELLIS.2)", "skript": "Skript (Blender)", "hand": "von Hand", "fremd": "Fremd/Bestand"}.get(man.get("quelle", ""), man.get("quelle", "–"))
        zeilen.append(("Gemacht von", quelle))
        tri = (gi or {}).get("dreiecke", man.get("dreiecke"))
        ziel = k.budgets().get(k.bereich)
        self._tri = tri
        if tri is not None:
            zeilen.append(("Dreiecke", _tausend(tri) + (f" (Ziel {_tausend(ziel)})" if ziel else ""),
                           "warn" if ziel and tri > ziel else None))
            if ziel:
                self.reduz_regler.setValue(max(REDUZIER_MIN, min(REDUZIER_MAX, int(ziel))))
        masse = (gi or {}).get("masse") or man.get("masse_m")
        if masse:
            zeilen.append(("Größe", " × ".join(_meter(x) for x in masse) + " m"))
            self._masse_text = f"{_meter(masse[1])} m hoch, {_meter(max(masse[0], masse[2]))} m lang"
        else:
            self._masse_text = ""
        self._fuelle_kv(zeilen)
        a = self._auftrag()
        self._fuelle_pruefung(kern.wert("versionen.pruefliste", k.projekt, a["id"] if a else None, vd, standard=[]))
        self._material_zeigen(a)
        self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", vd, standard=[]))
        self._anm_laden(vd)
        self._entscheidung_zeigen()

    def _material_zeigen(self, auftrag, leer=False):
        k = self.kontext
        args = (None,) * 5 if leer else (k.projekt, k.bereich, k.modell, k.version, auftrag)
        self.material_linie.setVisible(bool(self.material.zeige(*args)))

    def _fuelle_kv(self, zeilen):
        leeren(self.kv)
        for z in zeilen:
            rolle = z[2] if len(z) > 2 else None
            if not z[1]:
                self.kv.addWidget(label(z[0], "dim", wort=True))
                continue
            v = label(str(z[1]), rolle, wort=True)
            v.setAlignment(Qt.AlignRight)
            self.kv.addWidget(zeile(label(z[0], "dim"), "|", v))

    def _fuelle_pruefung(self, liste):
        leeren(self.pruef)
        self.pruef_titel.setVisible(bool(liste))
        for p in liste:
            self.pruef.addWidget(ampel_zeile(p.get("ok"), p.get("punkt", ""), p.get("text", "")))

    def _version_gewaehlt(self, item, _=None):
        if item is None or item.data(Qt.UserRole) in (None, -1):
            return
        self.kontext.version = item.data(Qt.UserRole)
        self.neu()

    # ---------- Entscheidung ----------
    def _entscheidung_zeigen(self):
        """Zeigt je nach Stand: die drei Entscheidungsknöpfe, die Speicher-Knöpfe (abgenommen) oder „wieder aufnehmen“."""
        k = self.kontext
        self._warteleiste()
        vd = k.version_dir()
        da = vd is not None and vd.is_dir()
        man = kern.wert("versionen.manifest_lesen", vd, standard={}) if da else {}
        ms = self._modellstatus() if da else ""
        st = man.get("status", "")
        verworfen = da and ms == "verworfen"
        fertig = da and st == "abgenommen" and not verworfen
        self.box_offen.setVisible(da and not fertig and not verworfen)
        self.box_fertig.setVisible(fertig)
        self.box_verworfen.setVisible(verworfen)
        for b in (self.b_ok, self.b_nachbessern, self.b_weg):
            b.setEnabled(da)
        if not da:
            self.status_hinweis.hide()
            return
        self.status_hinweis.show()
        if verworfen:
            self._banner("✗ Verworfen", "bad")
        elif fertig:
            self._banner("✓ Abgenommen – fertig", "ok")
            pr = kern.wert("projekte.lade", k.projekt, standard={}).get("projekt", {})
            ziel = kern.projekt_dir(k.projekt) / "lieferungen" / f"{k.modell}_v{k.version}" if kern.projekt_dir(k.projekt) else None
            if pr.get("spielordner"):
                self.fertig_text.setText("Das Paket liegt zum Abholen bereit – deine Spiel-Session holt es dort ab. Du kannst es auch selbst speichern:")
            else:
                self.fertig_text.setText("Dieses Projekt hat keinen Spielordner. Speichere das Modell dorthin, wo du es brauchst:")
            self.b_ordner.setze_text(erklaerung="Zeigt die Datei im Dateimanager" + (f" ({ziel.name})." if ziel else "."))
        elif st == "zurueck":
            self._banner("↩ Zurückgegeben – wartet auf Nachbesserung", "warn")
            self.box_offen.setVisible(True)
        else:
            self._banner("⏳ Wartet auf dein Urteil", "warn")

    # ---------- Warteschlange ----------
    def _warteleiste(self):
        """Baut die schmale Leiste oben neu: Position in der Warteschlange, Vorheriges/Nächstes, Namens-Chips, Hinweis nach Entscheidung."""
        k = self.kontext
        lay = self.warteleiste.layout()
        leeren(lay)
        liste = entscheidung.wartende_versionen(k) if k.projekt else []
        key = (k.bereich, k.modell)
        keys = [(v["bereich"], v["modell"]) for v in liste]
        hinweis = self._wl_hinweis if self._wl_hinweis and self._wl_hinweis[1] == (k.bereich, k.modell, k.version) else None
        self.wl_zurueck = self.wl_vor = self.wl_uebersicht = self.wl_hinweis = None
        self.wl_chips = []
        if not liste and hinweis is None:
            self.warteleiste.hide()
            return
        if liste:
            if key in keys:
                text = f"Wartet auf dich: {keys.index(key) + 1} von {len(keys)}"
            else:
                text = f"Wartet auf dich: {len(keys)}" + (" Modell" if len(keys) == 1 else " Modelle")
            t = label(text, "fett")
            lay.addWidget(t)
            mehr = len(keys) > 1 or key not in keys
            self.wl_zurueck = knopf("‹ Vorheriges", "werkzeug", lambda: self._wl_gehe(-1), "Das vorige wartende Modell")
            self.wl_vor = knopf("Nächstes ›", "werkzeug", lambda: self._wl_gehe(1), "Das nächste wartende Modell")
            for b in (self.wl_zurueck, self.wl_vor):
                b.setVisible(mehr)
                lay.addWidget(b)
            for v in liste[:12]:
                c = knopf(v["name"], "werkzeug", checkbar=True, tip=f"{v['name']} v{v['version']} in 3D ansehen")
                c.setChecked((v["bereich"], v["modell"]) == key)
                c.clicked.connect(lambda _=False, v=v: self._wl_waehle(v))
                lay.addWidget(c)
                self.wl_chips.append(c)
            if len(liste) > 12:
                lay.addWidget(label(f"+ {len(liste) - 12} weitere", "klein"))
        if hinweis:
            h = banner(hinweis[0], "ok")
            h.setWordWrap(False)
            h.setObjectName("wl_hinweis")
            lay.addWidget(h)
            self.wl_hinweis = h
        if not liste:
            self.wl_uebersicht = knopf("Zurück zur Übersicht", "primaer", lambda: self.kontext.gehe_zu.emit("abnahme"))
            lay.addWidget(self.wl_uebersicht)
        self.warteleiste.show()

    def _wl_waehle(self, v: dict):
        self._wl_hinweis = None
        self.kontext.waehle(v["bereich"], v["modell"], v["version"])

    def _wl_gehe(self, schritt: int):
        k = self.kontext
        v = entscheidung.nachbar(entscheidung.wartende_versionen(k), k.bereich, k.modell, schritt)
        if v is not None:
            self._wl_waehle(v)

    def _nach_entscheidung(self, wort: str, folge: dict | None):
        """Nach Passt so / Verwerfen: automatisch zum nächsten wartenden Modell, oder „Alles entschieden“."""
        k = self.kontext
        if folge is not None:
            text = f"{wort} ✓ – weiter mit {folge['name']}"
            self._wl_hinweis = (text, (folge["bereich"], folge["modell"], folge["version"]))
            k.waehle(folge["bereich"], folge["modell"], folge["version"])
            k.meldung.emit(text)
        elif not entscheidung.wartende_versionen(k):
            self._wl_hinweis = ("Alles entschieden 🎉", (k.bereich, k.modell, k.version))
            self._warteleiste()
            k.meldung.emit("Alles entschieden 🎉")

    def _folge(self) -> dict | None:
        k = self.kontext
        return entscheidung.nachbar(entscheidung.wartende_versionen(k), k.bereich, k.modell, 1)

    def _banner(self, text, ton):
        neu = banner(text, ton)
        self.status_hinweis.setText(text)
        self.status_hinweis.setStyleSheet(neu.styleSheet())

    def _meld(self, text: str, ok=True):
        self.meldung.setText(text)
        self.meldung.setProperty("rolle", "ok" if ok else "warn")
        self.meldung.style().unpolish(self.meldung)
        self.meldung.style().polish(self.meldung)
        self.meldung.show()
        self.kontext.meldung.emit(text.split("\n")[0])

    def _bestaetigen(self, titel: str, text: str, ja: str, nein: str = "Abbrechen") -> bool:
        return entscheidung.frage(self, titel, text, ja, nein)

    def offene_wuensche(self) -> int:
        """Anzahl noch nicht erledigter Wünsche (Markierungen + eine freie Anmerkung, falls geschrieben)."""
        return entscheidung.wunsch_anzahl(None, self.anmerkung.toPlainText(), self._marken)

    def _wunschtext(self) -> str:
        return entscheidung.wunsch_text(None, self.anmerkung.toPlainText(), self._marken)

    def _abnehmen(self):
        folge = self._folge()
        if entscheidung.abnehmen(self.kontext, self._bestaetigen, self._meld, self.offene_wuensche(), self.anmerkung.toPlainText()):
            self._nach_entscheidung("Abgenommen", folge)

    def _zuruecknehmen(self):
        entscheidung.zuruecknehmen(self.kontext, self._bestaetigen, self._meld)

    def _verwerfen(self):
        folge = self._folge()
        if entscheidung.verwerfen(self.kontext, self._bestaetigen, self._meld, self.anmerkung.toPlainText()):
            self._nach_entscheidung("Verworfen", folge)

    def _wieder_aufnehmen(self):
        entscheidung.wieder_aufnehmen(self.kontext, self._meld)

    def _nachbessern_zeigen(self):
        m = self.nachbessern_menue
        m.adjustSize()
        m.exec(self.b_nachbessern.mapToGlobal(QPoint(0, -m.sizeHint().height() - 4)))

    def _ki_beauftragen(self):
        """Schickt die Wünsche als Auftrag an die KI-Session (Status „zurück“ bzw. neuer Auftrag im Eingang)."""
        entscheidung.ki_beauftragen(self.kontext, self._meld, self._wunschtext())

    # ---------- nach der Abnahme ----------
    def _speichern_unter(self):
        k = self.kontext
        vd = k.version_dir()
        if vd is None or not (vd / "modell.glb").is_file():
            self._meld("Hier gibt es keine Modelldatei zum Speichern.", False)
            return
        start = (self._letzter_ordner or Path.home()) / f"{k.modell}_v{k.version}.glb"
        ziel, _ = QFileDialog.getSaveFileName(self, "Modell speichern unter", str(start), "3D-Modell (*.glb)")
        if not ziel:
            return
        self._speichere_nach(Path(ziel))

    def _speichere_nach(self, ziel: Path) -> bool:
        vd = self.kontext.version_dir()
        if vd is None or not (vd / "modell.glb").is_file():
            return False
        if ziel.suffix.lower() != ".glb":
            ziel = ziel.with_name(ziel.name + ".glb")
        try:
            ziel.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(vd / "modell.glb", ziel)
        except OSError as e:
            self._meld(f"Speichern hat nicht geklappt: {e}", False)
            return False
        self._letzter_ordner = ziel.parent
        protokoll.log(f"Modell gespeichert: {ziel}")
        self._meld(f"Gespeichert: {ziel}")
        return True

    def _ordner_oeffnen(self):
        k = self.kontext
        ziel = self._letzter_ordner
        if ziel is None:
            pd = kern.projekt_dir(k.projekt)
            ziel = (pd / "lieferungen" / f"{k.modell}_v{k.version}") if pd else None
        if ziel is None or not ziel.is_dir():
            ziel = k.version_dir()
        if ziel is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(ziel)))

    # ---------- Wünsche ----------
    def _anm_laden(self, vd):
        self._anm_vd = vd
        self.anmerkung.blockSignals(True)
        man = kern.wert("versionen.manifest_lesen", vd, standard={}) if vd is not None else {}
        self.anmerkung.setPlainText(man.get("anmerkung", "") if man.get("status") != "abgenommen" or man.get("anmerkung") else "")
        self.anmerkung.blockSignals(False)
        self.anmerkung.setEnabled(vd is not None)

    def _anmerkung_speichern(self):
        vd = self._anm_vd
        if vd is not None and vd.is_dir():
            kern.rufe("versionen.manifest_aendern", vd, anmerkung=self.anmerkung.toPlainText().strip())

    def _markier_modus(self, an):
        if an:
            self.material.waehlen_aus()      # „Diese Fläche = …“ und „Markieren“ nie gleichzeitig
        self.ansicht.markier_modus(an)

    def _markiert(self, punkt, kamera):
        self._neu_punkt = (punkt, kamera)
        nr = len(self._marken) + 1
        self.ansicht.setze_markierungen(self._marken + [{"nr": nr, "text": "(neu)", "punkt": punkt, "erledigt": False}])
        self.marke_hinweis.setText(f"Stelle {nr} gesetzt – schreib (oder diktiere) jetzt, was sich hier ändern soll.")
        self.neu_box.show()
        self.neu_text.setFocus()

    def _marke_anlegen(self):
        k = self.kontext
        text = self.neu_text.text().strip()
        vd = k.version_dir()
        if vd is None:
            return
        if not text:
            self.marke_hinweis.setText("Bitte schreib, was sich ändern soll.")
            self.neu_box.show()
            return
        if self._neu_punkt is None:
            self.marke_hinweis.setText("Erst oben ⭕ Markieren einschalten und eine Stelle am Modell anklicken.")
            self.neu_box.show()
            return
        punkt, kamera = self._neu_punkt
        ok, w = kern.rufe("versionen.markierung_hinzu", vd, text, punkt, kamera)
        if not ok:
            k.meldung.emit("Markierung nicht gespeichert: " + str(w))
            return
        self.neu_text.clear()
        self._neu_punkt = None
        self.neu_box.hide()
        self.b_markieren.setChecked(False)
        self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", vd, standard=[]))

    def _zeige_wuensche(self, liste):
        self._marken = list(liste or [])
        leeren(self.wuensche)
        if not self._marken:
            self.wuensche.addWidget(label("Noch keine Wünsche. Klick auf „Stelle am Modell markieren“ und dann aufs Modell.", "klein", wort=True))
        for m in self._marken:
            f = rahmen("wunsch", "h", 6, (6, 6, 6, 6))
            nr = label(str(m.get("nr", "")), "nr", erledigt="true" if m.get("erledigt") else "false")
            nr.setFixedSize(18, 18)
            nr.setAlignment(Qt.AlignCenter)
            f.layout().addWidget(nr, 0, Qt.AlignTop)
            t = label(m.get("text", ""), "durchgestrichen" if m.get("erledigt") else None, wort=True)
            f.layout().addWidget(t, 1)
            f.layout().addWidget(knopf("✓", klick=lambda _=False, mm=m: self._erledigt(mm), tip="Als erledigt markieren / zurücknehmen"))
            f.setCursor(Qt.PointingHandCursor)
            f.mousePressEvent = lambda e, mm=m: self._springe(mm)
            self.wuensche.addWidget(f)
        self.ansicht.setze_markierungen([{"nr": m["nr"], "text": m.get("text", ""), "punkt": m["punkt"],
                                          "erledigt": bool(m.get("erledigt"))} for m in self._marken])

    def _springe(self, m):
        kam = m.get("kamera") or {}
        if kam.get("pos") and kam.get("ziel"):
            self.ansicht.kamera_setzen(kam["pos"], kam["ziel"])

    def _marke_fokus(self, nr):
        for m in self._marken:
            if m.get("nr") == nr:
                self._springe(m)

    def _erledigt(self, m):
        vd = self.kontext.version_dir()
        if vd is not None:
            kern.rufe("versionen.markierung_erledigt", vd, m["nr"], not m.get("erledigt"))
            self._zeige_wuensche(kern.wert("versionen.markierungen_lesen", vd, standard=[]))

    def _bild_speichern(self):
        k = self.kontext
        vd = k.version_dir()
        ziel, _ = QFileDialog.getSaveFileName(self, "Bild speichern", str((vd / "vorschau") if vd else Path.home()) + "/ansicht.png", "PNG (*.png)")
        if ziel and not self.ansicht.bild_speichern(Path(ziel), lambda p: k.meldung.emit(f"Bild gespeichert: {p.name}")):
            k.meldung.emit("Die 3D-Ansicht ist noch nicht bereit.")

    # ---------- Neu kneten ----------
    def _neu_kneten(self):
        entscheidung.neu_kneten(self.kontext, self._meld, self._wunschtext())

    # ---------- Anpassen ----------
    def _regler(self, wert):
        wert = int(round(int(wert) / 500) * 500)
        self.reduz_wert.setText(f"{_tausend(wert)} Dreiecke")
        self.b_reduz.setze_text(erklaerung=f"Verkleinert auf {_tausend(wert)} Dreiecke (neue Version).")

    def _nachbearbeiten(self, art: str, extra: dict, text: str):
        k = self.kontext
        md, vd = k.modell_dir(), k.version_dir()
        ws = k.warteschlange
        if vd is None or not (vd / "modell.glb").is_file():
            self._meld("Dafür braucht es eine Version mit Modell.", False)
            return
        if ws is None:
            self._meld("Die Warteschlange ist noch nicht verfügbar.", False)
            return
        ok, neu = kern.rufe("projekte.neue_version", k.projekt, k.bereich, k.modell)
        if not ok:
            self._meld(str(neu), False)
            return
        n, nd = neu
        daten = {"glb_ein": str(vd / "modell.glb"), "glb_aus": str(nd / "modell.glb"), "projekt": k.projekt,
                 "bereich": k.bereich, "modell": k.modell, **extra}
        try:
            jid = ws.einreihen(art, daten)
        except Exception as e:  # noqa: BLE001
            self._meld(f"Konnte nicht einreihen: {e}", False)
            return
        self._ausstehend[jid] = {"version": n, "dir": nd, "quelle": vd, "text": text}
        self._meld(f"{text} → neue Version v{n} wird erzeugt.")

    def _reduzieren(self, ziel=None):
        ziel = int(ziel) if isinstance(ziel, int) and not isinstance(ziel, bool) and ziel > 0 else int(round(self.reduz_regler.value() / 500) * 500)
        self._nachbearbeiten("reduzieren", {"ziel_dreiecke": ziel}, f"Leichter machen auf {_tausend(ziel)} Dreiecke")

    def _ausrichten(self):
        masse, _ = kneten.masse_des_modells(self.kontext)
        self._nachbearbeiten("anpassen", {"masse": masse}, "Richtig hinstellen")

    def _masstab_setzen(self):
        d = _GroesseDialog(self.fenster, getattr(self, "_masse_text", ""))
        if d.exec() != d.Accepted:
            return
        masse = d.masse()
        if not masse:
            self._meld("Du hast keine Größe eingetragen.", False)
            return
        teile = [("Höhe" if x["was"] == "hoehe" else "Länge") + f" {x['wert']:g} m" for x in masse]
        self._nachbearbeiten("anpassen", {"masse": masse}, "Größe festlegen: " + ", ".join(teile))

    def _job(self, e: dict):
        self.material.job(e)
        job = e.get("job", {})
        info = self._ausstehend.get(job.get("id"))
        if not info or job.get("status") not in ("fertig", "fehler", "abgebrochen"):
            return
        del self._ausstehend[job["id"]]
        k = self.kontext
        nd = info["dir"]
        if job["status"] != "fertig":
            shutil.rmtree(nd, ignore_errors=True)
            self._meld(f"{info['text']} hat nicht geklappt: {job.get('meldung', '')}", False)
            return
        man = dict(kern.wert("versionen.manifest_lesen", info["quelle"], standard={}))
        gi = kern.wert("glb.info", nd / "modell.glb", standard={}) or {}
        man.update({"version": info["version"], "dreiecke": gi.get("dreiecke", man.get("dreiecke")),
                    "masse_m": gi.get("masse", man.get("masse_m")), "status": "abnahme",
                    "dateien": {}})
        man.pop("anmerkung", None)
        kern.rufe("versionen.manifest_schreiben", nd, man)
        k.version = info["version"]
        k.aktualisieren()
        k.auswahl_geaendert.emit()

