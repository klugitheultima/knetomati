"""Materialien in der 3D-Ansicht: Liste mit Anteilen, „Materialien zeigen“ (Kontrastfarben) und „Diese Fläche = …“.

Alles Rechnen steckt in core/dienste/materialien.py. Hier ist nur die Oberfläche:
  * Liste: Farbchip, Platzname, Anteil in Prozent; umfärbbare Team-Plätze tragen ein Etikett.
  * Materialien zeigen: Blender färbt eine Kopie der GLB pro Material in Kontrastfarben (Zwischenspeicher, nie in der Version).
  * Diese Fläche = …: Klick aufs Modell, Platz wählen -> Farbe aus der Quellversion lernen -> Materialien neu anwenden
    (Job in der Warteschlange, es entsteht eine neue Version).
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QVBoxLayout, QWidget

from app import kern, protokoll
from app.theme import FARBEN
from app.ui.bausteine import knopf, label
from app.ui.deko import CYAN, MAGENTA, alpha
from app.ui.hovercard import karte
from app.ui.panel_stil import FaltAbschnitt, leeren

BLANKO = "#c8c8c8"


def prozent(anteil: float) -> str:
    """0.8634 -> „86,3 %“, winzige Anteile als „< 0,1 %“, nichts als „0 %“."""
    if anteil <= 0:
        return "0 %"
    if anteil < 0.001:
        return "< 0,1 %"
    return f"{anteil * 100:.1f}".replace(".", ",") + " %"


class _PlatzZeile(QWidget):
    """Eine Zeile der Materialliste: Chip, Name, (umfärbbar), Anteil, dünner Anteilsbalken darunter."""

    def __init__(self, platz: dict, chipfarbe: str):
        super().__init__()
        self.platz = platz
        self.chip = QColor(chipfarbe)
        self.setFixedHeight(30)
        karte(self, self.platz["platz"], self._tipp())

    def _tipp(self) -> str:
        p = self.platz
        t = f"{prozent(p['anteil'])} der Oberfläche haben dieses Material."
        if p.get("umfaerbbar"):
            t += " Teamfarbe: Das Spiel setzt hier die Farbe des jeweiligen Teams ein."
        if not p.get("gefunden", True):
            t += " Im Modell wurde keine passende Fläche gefunden."
        return t

    def setze_chip(self, farbe: str):
        self.chip = QColor(farbe)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        d = self.platz
        leer = d["anteil"] <= 0
        chip = QRectF(1, 3, 16, 16)
        p.setPen(QPen(QColor(MAGENTA) if d.get("umfaerbbar") else alpha("#ffffff", 0.45), 1.2))
        p.setBrush(QBrush(alpha(self.chip, 0.35) if leer else self.chip))
        p.drawRoundedRect(chip, 5, 3)
        if d.get("umfaerbbar"):                                   # Schrägstrich = „wird im Spiel umgefärbt“
            p.setPen(QPen(alpha(MAGENTA, 0.9), 1.4))
            p.drawLine(chip.bottomLeft(), chip.topRight())
        f = self.font()
        f.setPixelSize(13)
        p.setFont(f)
        rechts = self.width() - 2
        text = prozent(d["anteil"])
        br = p.fontMetrics().horizontalAdvance(text)
        p.setPen(QColor(FARBEN["dim"] if leer else FARBEN["text"]))
        p.drawText(QRectF(rechts - br - 2, 0, br + 4, 22), Qt.AlignVCenter | Qt.AlignRight, text)
        x = 24.0
        p.drawText(QRectF(x, 0, rechts - br - x - 6, 22), Qt.AlignVCenter | Qt.AlignLeft, d["platz"])
        if d.get("umfaerbbar"):
            nb = p.fontMetrics().horizontalAdvance(d["platz"])
            f2 = self.font()
            f2.setPixelSize(10)
            p.setFont(f2)
            w = p.fontMetrics().horizontalAdvance("Teamfarbe") + 12
            r = QRectF(x + nb + 8, 4, w, 14)
            p.setPen(QPen(alpha(MAGENTA, 0.9), 1))
            p.setBrush(alpha(MAGENTA, 0.16))
            p.drawRoundedRect(r, 6, 3)
            p.setPen(QColor("#ff9be9"))
            p.drawText(r, Qt.AlignCenter, "Teamfarbe")
        # Anteilsbalken
        breite = max(self.width() - 26, 1) * min(max(d["anteil"], 0.0), 1.0)
        p.setPen(Qt.NoPen)
        p.setBrush(alpha("#ffffff", 0.07))
        p.drawRoundedRect(QRectF(24, 24, max(self.width() - 26, 1), 3), 1.5, 1.5)
        if breite > 0:
            p.setBrush(alpha(self.chip, 0.9))
            p.drawRoundedRect(QRectF(24, 24, max(breite, 2), 3), 1.5, 1.5)


class _Hintergrund(QObject):
    """Führt eine Funktion in einem Thread aus und meldet das Ergebnis im Oberflächen-Thread."""
    fertig = Signal(int, object, str)

    def starte(self, nr: int, f):
        def lauf():
            try:
                self.fertig.emit(nr, f(), "")
            except Exception as e:  # noqa: BLE001
                self.fertig.emit(nr, None, f"{type(e).__name__}: {e}")
        threading.Thread(target=lauf, daemon=True, name="knetomati-material").start()


class MaterialAbschnitt(FaltAbschnitt):
    """Der Abschnitt „Materialien“ im Seitenpanel der 3D-Ansicht."""

    def __init__(self, kontext, ansicht, melde):
        super().__init__("", "Materialien", "Das Spiel braucht benannte Materialien wie Beton, Stahl oder Teamfarbe. "
                                           "Hier siehst du, welche Fläche welches Material bekommt.", offen=False)
        self.kontext, self.ansicht, self._melde = kontext, ansicht, melde
        self._uebersicht: dict | None = None
        self._ctx: tuple | None = None            # (projekt, bereich, modell, version)
        self._zeilen: list[_PlatzZeile] = []
        self._debug: dict | None = None           # {"pfad", "legende"} der aktuellen Version
        self._punkt: list[float] | None = None
        self._farbe: str | None = None
        self._jobs: dict[str, str] = {}
        self._zaehler = 0
        self._art = ""
        self._hg = _Hintergrund()
        self._hg.fertig.connect(self._hintergrund_fertig)

        self.schritt = 1                           # 1 Ansehen · 2 Korrigieren · 3 Ergebnis
        self.leer_text = label("", "dim", wort=True)       # Leerzustand: erklärt, was zu tun ist
        self.add(self.leer_text)
        self.schritt_leiste = QWidget()
        sl = QHBoxLayout(self.schritt_leiste)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(4)
        self._schritt_chips = []
        for nr, text, tip in ((1, "Ansehen", "Liste der Materialien. Mit „Materialien zeigen“ färbst du jedes Material im Bild in eine eigene, grelle Farbe."),
                              (2, "Korrigieren", "Stimmt eine Fläche nicht? Klick sie am Modell an und sag, welches Material sie sein soll."),
                              (3, "Ergebnis", "Danach entsteht eine neue Version mit der verbesserten Zuordnung. Die alte bleibt erhalten.")):
            c = label(f"{nr}  {text}", "etikett")
            karte(c, text, tip)
            sl.addWidget(c)
            self._schritt_chips.append(c)
        sl.addStretch(1)
        self.add(self.schritt_leiste)
        self.liste = QVBoxLayout()
        self.liste.setSpacing(1)
        self.add(self.liste)
        self.warnung = label("", "klein", wort=True)
        self.add(self.warnung)
        self.zuordnen_text = label("", "unterzeile", wort=True)
        self.add(self.zuordnen_text)
        self.b_zuordnen = knopf("▶ Materialien jetzt zuordnen", "primaer", self._zuordnen,
                                ("Materialien zuordnen", "Sortiert die Flächen des Modells nach den Materialien aus dem Auftrag. Es entsteht eine neue Version.",
                                 "", "Das braucht das Spiel, damit es später Beton von Stahl und Teamfarbe unterscheiden kann."))
        self.add(self.b_zuordnen)
        self.b_zeigen = knopf("🧱 Materialien zeigen", "werkzeug", checkbar=True,
                              tip=("Materialien zeigen", "Färbt jedes Material im Bild in eine eigene, grelle Farbe (Teamfarbe = Magenta). Nur zum Ansehen: Die Datei bleibt unverändert."))
        self.b_zeigen.toggled.connect(self._zeigen)
        self.add(self.b_zeigen)

        self.b_flaeche = knopf("🎯 Falsche Fläche korrigieren", "werkzeug", checkbar=True,
                               tip=("Fläche korrigieren", "Klick am Modell auf eine Stelle und wähle, welches Material sie sein soll. Das Programm merkt sich die Farbe dieser Stelle für das Material.",
                                    "", "Danach wird neu zugeordnet. Das gilt auch für spätere Modelle."))
        self.b_flaeche.toggled.connect(self._waehlen)
        self.add(self.b_flaeche)
        self.box = QWidget()
        bl = QVBoxLayout(self.box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(5)
        self.punkt_text = label("", "klein", wort=True)
        bl.addWidget(self.punkt_text)
        zl = QHBoxLayout()
        zl.setSpacing(6)
        self.chip = QWidget()
        self.chip.setFixedSize(18, 18)
        zl.addWidget(self.chip)
        zl.addWidget(label("Diese Fläche ist", "dim"))
        self.wahl = QComboBox()
        self.wahl.setEditable(True)
        karte(self.wahl, "Material wählen", "Aus der Liste wählen oder einen neuen Namen eintippen.")
        zl.addWidget(self.wahl, 1)
        bl.addLayout(zl)
        self.b_lernen = knopf("✓ Merken und neu zuordnen", "primaer", self._lernen,
                              ("Merken und neu zuordnen", "Merkt sich die Farbe dieser Stelle für das Material und ordnet danach alles neu zu. Es entsteht eine neue Version."))
        bl.addWidget(self.b_lernen)
        self.b_abbrechen = knopf("✕ Abbrechen", "gefahr", lambda: self.b_flaeche.setChecked(False),
                                 ("Abbrechen", "Verwirft die Auswahl. Es wird nichts geändert."))
        bl.addWidget(self.b_abbrechen)
        self.box.hide()
        self.add(self.box)
        self.status = label("", "klein", wort=True)
        self.add(self.status)
        self._schritt_setzen(1)

    def _schritt_setzen(self, nr: int):
        """Zeigt, in welchem Schritt man ist (1 Ansehen, 2 Korrigieren, 3 Ergebnis)."""
        self.schritt = nr
        for i, c in enumerate(self._schritt_chips, start=1):
            c.setStyleSheet("" if i != nr else f"background: {FARBEN['accent']}; color: {FARBEN['auf_akzent']}; font-weight: 700; "
                                              "border: 1px solid #ffb066;")
            c.setContentsMargins(4, 1, 4, 1)

    # ---------- Anzeige ----------
    def zeige(self, projekt, bereich, modell, version, auftrag) -> bool:
        """Neu aufbauen für eine Version (Aufruf bei jedem Wechsel). Ohne Plätze und Materialien: Abschnitt versteckt.
        Gibt zurück, ob der Abschnitt sichtbar ist."""
        self._ctx = (projekt, bereich, modell, version)
        self.b_zeigen.blockSignals(True)
        self.b_zeigen.setChecked(False)
        self.b_zeigen.blockSignals(False)
        self._debug = None
        self.b_flaeche.blockSignals(True)
        self.b_flaeche.setChecked(False)
        self.b_flaeche.blockSignals(False)
        self.ansicht.waehl_modus(False)
        self._punkt_loeschen()
        self.status.setText("")
        u = None
        if projekt and version is not None:
            u = kern.wert("materialien.uebersicht", projekt, bereich, modell, version, auftrag, standard=None)
        self._uebersicht = u
        self.setVisible(True)
        self._baue_liste()
        leer = not u
        self.leer_text.setVisible(leer)
        self.erklaerung.setVisible(not leer)          # im Leerzustand sagt der Text darunter schon alles – spart Platz im Panel
        self.schritt_leiste.setVisible(not leer)
        for w in (self.b_zuordnen, self.b_zeigen, self.b_flaeche, self.zuordnen_text, self.warnung):
            w.setVisible(False)
        if leer:
            self.leer_text.setText("Für dieses Modell sind keine Materialien festgelegt. Schreib sie im Auftrag unter „Materialplätze“ auf "
                                   "(z. B. Beton, Stahl, Teamfarbe) und lass neu kneten – dann erscheinen sie hier." if projekt and version is not None
                                   else "Wähle ein Modell mit einer Version, dann siehst du hier seine Materialien.")
            self.setze_zusammenfassung("keine")
            self.setze_offen(False)
            return False
        self.setze_offen(True)
        self._schritt_setzen(1)
        self.setze_zusammenfassung(f"{len(u['plaetze'])} Materialien")
        self.b_zuordnen.setVisible(not u["angewendet"])
        self.zuordnen_text.setVisible(not u["angewendet"])
        self.zuordnen_text.setText("Noch nicht zugeordnet: Der Auftrag verlangt " + ", ".join(u["angefordert"][:5]) +
                                   ("…" if len(u["angefordert"]) > 5 else "") + ". Mit dem Knopf sortiert das Programm die Flächen danach (neue Version)."
                                   if u["angefordert"] else "")
        self.b_zeigen.setVisible(u["angewendet"])
        self.b_flaeche.setVisible(u["kann_lernen"])
        w = u["warnungen"]
        self.warnung.setVisible(bool(w))
        self.warnung.setText("⚠ " + "\n⚠ ".join(w[:3]) + (f"\n… und {len(w) - 3} weitere" if len(w) > 3 else ""))
        self.wahl.clear()
        namen = list(dict.fromkeys(u["angefordert"] + self._katalog_namen()))
        self.wahl.addItems(namen)
        return True

    def _katalog_namen(self) -> list[str]:
        k = kern.wert("materialien.laden", self._ctx[0], standard={"materialien": {}})
        return sorted(k.get("materialien", {}))

    def _baue_liste(self):
        leeren(self.liste)
        self._zeilen = []
        u = self._uebersicht
        if not u:
            return
        for p in u["plaetze"]:
            z = _PlatzZeile(p, BLANKO if p.get("umfaerbbar") and not p["anteil"] else p["farbe"])
            self._zeilen.append(z)
            self.liste.addWidget(z)

    # ---------- Materialien zeigen ----------
    def _zeigen(self, an: bool):
        if not self._ctx or not self._uebersicht:
            return
        if not an:
            self._debug = None
            self._chips_zuruecksetzen()
            self._lade_normal()
            return
        self.status.setText("Färbe die Materialien … (einige Sekunden)")
        self._zaehler += 1
        self._art = "debug"
        c = self._ctx
        self._hg.starte(self._zaehler, lambda: kern.rufe("materialien.debug_ansicht", *c))

    def _lade_normal(self):
        projekt, bereich, modell, version = self._ctx
        vd = kern.wert("projekte.version_pfad", projekt, bereich, modell, version)
        if vd is not None:
            self.ansicht.laden(vd / "modell.glb", None)

    def _chips_zuruecksetzen(self):
        for z, p in zip(self._zeilen, self._uebersicht["plaetze"] if self._uebersicht else []):
            z.setze_chip(BLANKO if p.get("umfaerbbar") and not p["anteil"] else p["farbe"])

    def _hintergrund_fertig(self, nr: int, ergebnis, fehler: str):
        if nr != self._zaehler:
            return                                            # veraltet (Version inzwischen gewechselt)
        if self._art == "debug":
            ok, wert = ergebnis if ergebnis else (False, fehler)
            if fehler or not ok:
                self.b_zeigen.blockSignals(True)
                self.b_zeigen.setChecked(False)
                self.b_zeigen.blockSignals(False)
                self.status.setText("Materialansicht nicht möglich: " + str(wert if not fehler else fehler))
                return
            self._debug = wert
            self.status.setText("Jede Farbe = ein Material (Magenta = umfärbbar).")
            from pathlib import Path
            self.ansicht.laden(Path(wert["pfad"]), None)
            leg = wert["legende"]
            for z in self._zeilen:
                if z.platz["platz"] in leg:
                    z.setze_chip(leg[z.platz["platz"]])
                else:
                    z.setze_chip("#555555")                    # Platz ohne Fläche steht nicht im Bild

    # ---------- Diese Fläche = … ----------
    def _waehlen(self, an: bool):
        self.ansicht.waehl_modus(an)
        if an:
            self._schritt_setzen(2)
            self.status.setText("Klick im 3D-Bild auf die Stelle, deren Material du festlegen willst.")
        else:
            self._punkt_loeschen()
            if self.schritt == 2:
                self._schritt_setzen(1)
                self.status.setText("")

    def waehlen_aus(self):
        """Von außen: Fläche-wählen ausschalten (z. B. wenn „Markieren“ eingeschaltet wird)."""
        if self.b_flaeche.isChecked():
            self.b_flaeche.setChecked(False)

    def _punkt_loeschen(self):
        self._punkt, self._farbe = None, None
        self.box.hide()
        self.ansicht.zielpunkt(None)

    def flaeche_gewaehlt(self, punkt):
        """Signal der 3D-Ansicht: Farbe der Fläche aus der Quellversion lesen und die Auswahl zeigen."""
        if not self._ctx or not self.b_flaeche.isChecked():
            return
        ok, farbe = kern.rufe("materialien.farbe_der_flaeche", *self._ctx, punkt)
        if not ok:
            self.status.setText("Die Farbe dieser Stelle lässt sich nicht lesen: " + str(farbe))
            return
        self._punkt, self._farbe = list(punkt), str(farbe)
        self.ansicht.zielpunkt(punkt)
        self.chip.setStyleSheet(f"background: {farbe}; border: 1px solid #ffffff88; border-radius: 5px;")
        self.punkt_text.setText(f"Stelle gewählt, Farbe {farbe}. Welches Material soll das sein?")
        self.status.setText("")
        self.box.show()

    def plaetze_fuer_neu(self, platz: str) -> list[str]:
        """Angeforderte Plätze plus der gewählte (falls neu)."""
        liste = list(self._uebersicht["angefordert"]) if self._uebersicht else []
        if platz.strip() and not any(kern.wert("materialien.norm", platz) == kern.wert("materialien.norm", p) for p in liste):
            liste.append(platz.strip())
        return liste

    def _lernen(self):
        if not self._ctx or not self._farbe:
            return
        platz = self.wahl.currentText().strip()
        if not platz:
            self.status.setText("Bitte ein Material wählen oder einen Namen eintippen.")
            return
        projekt, bereich, modell, version = self._ctx
        ok, r = kern.rufe("materialien.lernen", projekt, platz, self._farbe, f"fläche gewählt {modell} v{version}")
        if not ok:
            self.status.setText("Lernen hat nicht geklappt: " + str(r))
            return
        art = {"neu": "neu gelernt", "verschmolzen": "zu einer bekannten Farbe dazugelernt", "bekannt": "war dem Platz schon bekannt"}.get(r["art"], r["art"])
        plaetze = self.plaetze_fuer_neu(platz)
        ws = self.kontext.warteschlange
        if ws is None:
            self.status.setText("Die Warteschlange ist noch nicht verfügbar.")
            return
        try:
            jid = ws.einreihen("materialien", {"projekt": projekt, "bereich": bereich, "modell": modell,
                                               "version": int(version), "plaetze": plaetze})
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"Konnte nicht einreihen: {e}")
            return
        self._jobs[jid] = f"{platz}: {self._farbe} {art}"
        protokoll.log(f"Materialien: {platz} = {self._farbe} ({art}), Job {jid}")
        farbe_txt = self._farbe
        self.b_flaeche.setChecked(False)
        self._schritt_setzen(3)
        self.status.setText(f"{farbe_txt} → {platz} ({art}). Materialien werden neu zugeordnet – eine neue Version entsteht …")

    def _zuordnen(self):
        """Materialien aus dem Auftrag auf die gezeigte Version anwenden (wenn sie noch keine hat)."""
        if not self._ctx or not self._uebersicht or not self._uebersicht["angefordert"]:
            return
        projekt, bereich, modell, version = self._ctx
        ws = self.kontext.warteschlange
        if ws is None:
            self.status.setText("Die Warteschlange ist noch nicht verfügbar.")
            return
        jid = ws.einreihen("materialien", {"projekt": projekt, "bereich": bereich, "modell": modell,
                                           "version": int(version), "plaetze": self._uebersicht["angefordert"]})
        self._jobs[jid] = "Materialien zuordnen"
        self._schritt_setzen(3)
        self.status.setText("Materialien werden zugeordnet – eine neue Version entsteht …")

    # ---------- Jobs ----------
    def job(self, e: dict):
        j = e.get("job", {})
        text = self._jobs.get(j.get("id"))
        if text is None or j.get("status") not in ("fertig", "fehler", "abgebrochen"):
            return
        del self._jobs[j["id"]]
        if j["status"] != "fertig":
            self._melde(f"Materialien: {text} hat nicht geklappt: {j.get('meldung', '')}", False)
            self.status.setText("Hat nicht geklappt: " + str(j.get("meldung", "")))
            return
        n = (j.get("ergebnis") or {}).get("version")
        self._melde(f"Materialien neu zugeordnet → neue Version v{n} ({text})", True)
        k = self.kontext
        k.version = n
        k.aktualisieren()
        k.auswahl_geaendert.emit()
