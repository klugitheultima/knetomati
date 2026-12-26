"""Bibliothek und Wissen (der Chat liegt in app/ui/chat.py)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QScrollArea,
                               QStackedWidget, QVBoxLayout, QWidget, QLabel)

from app import kern, merker
from app.theme import FARBEN, STATUS, etikett_stil
from app.ui.bausteine import h2, karte, knopf, label, mit_mikro, zeile
from app.ui import faul
from app.ui.diktat_knopf import wache
from app.ui.deko import CYAN, ORANGE, alpha, organisch
from app.ui.hovercard import karte as hoverkarte
from app.ui.panel_stil import Hinweiskarte, _FlaechenKnopf

KACHEL_B = 252


class BibKachel(_FlaechenKnopf):
    """Große Vorschau-Kachel. Fährt die Maus darüber, dreht sich das Modell (die Vorschaubilder laufen reihum).
    Klick öffnet es in 3D, der Stern merkt es als Liebling."""

    ECKEN = (22, 6, 22, 6)

    def __init__(self, name, lic, n, bilder, gesperrt, schluessel):
        super().__init__()
        # PF1: nur Pfade merken; gelesen wird klein und erst beim Malen (das erste Bild sofort, die übrigen beim Drehen)
        self.name, self.bilder, self.schluessel = name, list(bilder), schluessel
        self.nr = 0
        self.setFixedSize(KACHEL_B, 262)
        self._timer = QTimer(self)
        self._timer.setInterval(220)
        self._timer.timeout.connect(self._weiter)
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 188, 14, 12)
        l.setSpacing(4)
        kopf = QHBoxLayout()
        t = self._durchlaessig(label(name, "fett"))
        t.setStyleSheet("font-size: 16px;")
        t.setText(t.fontMetrics().elidedText(name, Qt.ElideRight, KACHEL_B - 70))
        kopf.addWidget(t, 1)
        self.stern = QPushButton("★" if merker.ist_favorit(schluessel) else "☆")
        self.stern.setProperty("rolle", "leise")
        self.stern.setFixedSize(30, 28)
        self.stern.setCursor(Qt.PointingHandCursor)
        self.stern.setStyleSheet(f"font-size: 18px; padding: 0; color: {FARBEN['warn']};")
        hoverkarte(self.stern, "Liebling", "Lieblinge stehen in der Befehlssuche (Strg+K) ganz oben.")
        self.stern.clicked.connect(self._stern)
        kopf.addWidget(self.stern)
        l.addLayout(kopf)
        farbe = STATUS["fehler"]["farbe"] if gesperrt or lic == "unbekannt" else STATUS["fertig"]["farbe"]
        chip = self._durchlaessig(label(f"{lic} · v{n}" + (" · gesperrt" if gesperrt else ""), None))
        chip.setStyleSheet(etikett_stil(farbe))
        l.addWidget(chip, 0, Qt.AlignLeft)
        hoverkarte(self, name, ("Lizenz erlaubt keine Lieferung ins Spiel. " if gesperrt else "") +
                   "Klick öffnet das Modell in 3D. Maus drüber lassen: es dreht sich.")

    def _bild(self, nr: int):
        """Vorschaubild Nr. ``nr`` in Kachelgröße (aus dem Bildspeicher); None, wenn keins da oder unlesbar."""
        if not self.bilder:
            return None
        dpr = max(1.0, self.devicePixelRatioF())
        pm = faul.vorschau(self.bilder[nr % len(self.bilder)], round(KACHEL_B * dpr))
        return None if pm.isNull() else pm

    def _stern(self):
        an = merker.favorit_umschalten(self.schluessel)
        self.stern.setText("★" if an else "☆")

    def enterEvent(self, e):
        if len(self.bilder) > 1:
            self._timer.start()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._timer.stop()
        self.nr = 0
        self.update()
        super().leaveEvent(e)

    def _weiter(self):
        self.nr = (self.nr + 1) % len(self.bilder)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        pfad = organisch(r, *self.ECKEN)
        hover = self.underMouse()
        p.fillPath(pfad, QColor(40, 28, 74, 220) if not hover else alpha(ORANGE, 0.10))
        bild = QRectF(r.left() + 8, r.top() + 8, r.width() - 16, 170)
        bp = organisch(bild, 16, 4, 16, 4)
        p.fillPath(bp, QColor(FARBEN["bild_dunkel"]))
        pm = self._bild(self.nr)
        if pm is not None:
            p.save()
            p.setClipPath(bp)
            gr = QSize(pm.width(), pm.height()).scaled(int(bild.width()), int(bild.height()), Qt.KeepAspectRatioByExpanding)
            p.drawPixmap(QRectF(bild.center().x() - gr.width() / 2, bild.center().y() - gr.height() / 2, gr.width(), gr.height()),
                         pm, QRectF(pm.rect()))
            p.restore()
        else:
            p.setPen(QColor(FARBEN["dim"]))
            f = p.font()
            f.setPixelSize(44)
            p.setFont(f)
            p.drawText(bild, Qt.AlignCenter, "🧊")
        if hover and len(self.bilder) > 1:                        # kleine Punkte: welches Bild gerade zu sehen ist
            for i in range(len(self.bilder)):
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(FARBEN["accent"]) if i == self.nr else QColor(255, 255, 255, 90))
                p.drawEllipse(QRectF(bild.left() + 12 + i * 12, bild.bottom() - 14, 7, 7))
        p.setPen(QPen(alpha(ORANGE if hover else QColor("#8170c8"), 0.95 if hover else 0.5), 1.8 if hover else 1.1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(pfad)


class BibliothekAnsicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 14, 14, 14)
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("Suchen: „Kiste“, „Zaun“ …")
        self.suche.setFixedWidth(240)
        self.lizenz = QComboBox()
        self.lizenz.addItems(["Alle Lizenzen", "nur CC0", "CC0 + CC-BY", "nur eigene", "ohne NC/ND (Spiele)", "mit Warnung"])
        l.addWidget(zeile(label("Bibliothek", "h1"), "|", self.suche, self.lizenz,
                          knopf("⬇ Importieren …", klick=self._importieren,
                                tip=("Importieren", "Fremde 3D-Dateien oder Bilder ins Projekt holen. Die Lizenz wird dabei geprüft."))))
        l.addWidget(label("Alle Modelle deines Projekts. Maus drüber = drehen, Klick = in 3D öffnen, ☆ = Liebling.", "dim", wort=True))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        self.innen = QWidget()
        self.raster = QGridLayout(self.innen)
        self.raster.setSpacing(14)
        self.raster.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._spalten = 4
        sc.setWidget(self.innen)
        l.addWidget(sc, 1)
        self.suche.textChanged.connect(self.neu)
        self.lizenz.currentIndexChanged.connect(self.neu)
        kontext.daten_geaendert.connect(self.neu)
        kontext.projekt_geaendert.connect(lambda _: self.neu())
        self.neu()

    def _importieren(self):
        pfade, _ = QFileDialog.getOpenFileNames(self, "Dateien importieren")
        if pfade:
            self.fenster.importieren(pfade)

    def neu(self, *_):
        if faul.aufschieben(self, self.neu):                   # PF1: versteckte Seite baut erst beim Zeigen neu
            return
        k = self.kontext
        while self.raster.count():
            w = self.raster.takeAt(0).widget()
            if w:
                w.deleteLater()
        such, lf = self.suche.text().strip().lower(), self.lizenz.currentIndex()
        eintraege = []
        for bid, bname, mid, m in k.modelle_flach():
            md = kern.wert("projekte.modell_pfad", k.projekt, bid, mid)
            if md is None or not m.get("versionen"):
                continue
            n = m["versionen"][-1]
            vd = md / "versionen" / f"v{n}"
            man = kern.wert("versionen.manifest_lesen", vd, standard={})
            lic = (man.get("lizenz") or {}).get("art", "unbekannt")
            if such and such not in m["name"].lower():
                continue
            lic = kern.wert("lizenzen.normal", lic, standard=lic)
            stufe = (kern.wert("lizenzen.info", lic, standard={}) or {}).get("stufe", "warnung")
            if lf == 1 and lic != "CC0" or lf == 2 and lic not in ("CC0", "CC-BY") or lf == 3 and lic != "eigen":
                continue
            if lf == 4 and ("NC" in lic or "ND" in lic or stufe == "warnung") or lf == 5 and stufe != "warnung":
                continue
            eintraege.append((m["name"], lic, n, vd, bid, mid))
        fav = merker.wert("favoriten", [])
        eintraege.sort(key=lambda e_: (f"{k.projekt}/{e_[4]}/{e_[5]}" not in fav, e_[0].lower()))     # Lieblinge zuerst
        sp = self._spalten = max(1, (self._breite() - 40) // (KACHEL_B + 14)) if self._breite() > 100 else 4
        for i, (name, lic, n, vd, bid, mid) in enumerate(eintraege):
            vor = sorted((vd / "vorschau").glob("*.png")) if (vd / "vorschau").is_dir() else []
            c = BibKachel(name, lic, n, vor, "NC" in lic, f"{k.projekt}/{bid}/{mid}")
            c.clicked.connect(lambda _=False, b_=bid, m_=mid, n_=n: (self.kontext.waehle(b_, m_, n_), self.kontext.gehe_zu.emit("ansicht")))
            self.raster.addWidget(c, i // sp, i % sp)
        if not eintraege:
            leer = Hinweiskarte("📦", "Die Bibliothek ist noch leer" if not such else "Nichts gefunden",
                                "Fertige Modelle erscheinen hier als große Kacheln. Fang mit einem Bild an – oder hol fremde Assets über „Importieren“."
                                if not such else "Versuch ein anderes Wort oder stell den Lizenz-Filter auf „Alle Lizenzen“.",
                                "🖐️ Zur Werkstatt" if not such else "", lambda: self.kontext.gehe_zu.emit("werkstatt"))
            leer.setMaximumWidth(720)
            self.raster.addWidget(leer, 0, 0)

    def _breite(self) -> int:
        """Breite für die Spaltenzahl. Versteckt im Seitenstapel behält die Seite ihre alte Größe (nur die gezeigte Seite
        wird mitgezogen) – dann zählt die Breite des Stapels, sonst baute sie beim Zeigen gleich noch einmal neu (PF1)."""
        el = self.parentWidget()
        if self.isHidden() and el is not None and el.width() > 100:
            return el.width()
        return self.width()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if max(1, (self._breite() - 40) // (KACHEL_B + 14)) != self._spalten:
            self.neu()

    def showEvent(self, e):
        super().showEvent(e)
        faul.nachholen(self, self.neu)


class WissenAnsicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.kontext = kontext
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(14, 14, 14, 14)
        aussen.addWidget(label("Wissen", "h1"))
        # WB1: zwei Bereiche – Notizen (Projektwissen) und Rezepte (Bauweisen je Modellart)
        self.b_notizen = knopf("📝 Notizen", klick=lambda: self.bereich_zeigen(0), checkbar=True,
                               tip=("Notizen", "Budgets und Textnotizen deines Projekts."))
        self.b_rezepte = knopf("📖 Rezepte", klick=lambda: self.bereich_zeigen(1), checkbar=True,
                               tip=("Rezepte", "Erprobte Bauweisen je Modellart – mit Vorlage-Skript und Vorbildern."))
        aussen.addWidget(zeile(self.b_notizen, self.b_rezepte, "|"))
        self.stapel = QStackedWidget()
        aussen.addWidget(self.stapel, 1)
        notizen = QWidget()
        l = QVBoxLayout(notizen)
        l.setContentsMargins(0, 6, 0, 0)
        l.addWidget(label("Notizen, Budgets und Erfahrungen deines Projekts – für dich und für deine KI-Assistenten.", "dim", wort=True))
        self.frage = QLineEdit()
        self.frage.setPlaceholderText("Frag etwas: „Welche Polygonzahl für Gebäude?“")
        suchen = wache(self.frage, self.neu, lambda: self.b_suchen, leer_ok=True)          # erst Diktat übertragen, dann suchen
        self.frage.returnPressed.connect(suchen)
        self.b_suchen = knopf("Suchen", "primaer", suchen)
        l.addWidget(zeile(mit_mikro(self.frage), self.b_suchen))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        self.innen = QWidget()
        self.spalte = QVBoxLayout(self.innen)
        self.spalte.setAlignment(Qt.AlignTop)
        sc.setWidget(self.innen)
        sc.setMaximumWidth(900)
        l.addWidget(sc, 1)
        l.addWidget(label("Deine KI-Assistenten können dieses Wissen auch abfragen (MCP).", "klein", wort=True))
        self.stapel.addWidget(notizen)
        from app.ui.rezepte import RezepteAnsicht
        self.rezepte = RezepteAnsicht(fenster, kontext)
        self.stapel.addWidget(self.rezepte)
        self.bereich_zeigen(0)
        kontext.daten_geaendert.connect(self.neu)
        kontext.projekt_geaendert.connect(lambda _: self.neu())
        self.neu()

    def neu(self, *_):
        if faul.aufschieben(self, self.neu):                   # PF1: versteckte Seite baut erst beim Zeigen neu
            return
        k = self.kontext
        while self.spalte.count():
            w = self.spalte.takeAt(0).widget()
            if w:
                w.deleteLater()
        karten = []
        if k.projekt:
            b = k.budgets()
            if b:
                karten.append((f"{k.projekt_name()} · Budgets", "aus Profil",
                               ", ".join(f"{n} ≤ {g:,} Dreiecke".replace(",", " ") for n, g in b.items())))
            pd = kern.projekt_dir(k.projekt)
            if pd and (pd / "wissen").is_dir():
                for p in sorted((pd / "wissen").glob("*.md")):
                    try:
                        karten.append((p.stem, "Projektwissen", p.read_text(encoding="utf-8")[:1500]))
                    except OSError:
                        pass
        suche = self.frage.text().strip().lower()
        if suche:
            karten = [c for c in karten if suche in (c[0] + c[2]).lower()]
        for titel, quelle, text in karten:
            c = karte()
            kopf = label(titel, "h3")
            q = label(quelle, None)
            q.setStyleSheet(etikett_stil(FARBEN["cyan"]))
            c.layout().addWidget(zeile(kopf, q, "|"))
            t = label(text, "text", wort=True)
            c.layout().addWidget(t)
            self.spalte.addWidget(c)
        if not karten:
            if suche:
                self.spalte.addWidget(Hinweiskarte("🔎", "Nichts gefunden", f"Zu „{self.frage.text().strip()}“ steht noch nichts im Projektwissen."))
            else:
                self.spalte.addWidget(Hinweiskarte(
                    "🧠", "Noch kein Wissen gespeichert",
                    "Leg Notizen als Textdateien (.md) in den Ordner „wissen“ deines Projekts – z. B. Stilregeln oder Größen. "
                    "Dann findest du sie hier, und deine KI-Assistenten halten sich daran.",
                    "📂 Wissensordner öffnen" if k.projekt else "", self._ordner))

    def showEvent(self, e):
        super().showEvent(e)
        faul.nachholen(self, self.neu)

    def bereich_zeigen(self, i: int):
        """0 = Notizen, 1 = Rezepte."""
        self.stapel.setCurrentIndex(i)
        self.b_notizen.setChecked(i == 0)
        self.b_rezepte.setChecked(i == 1)

    def _ordner(self):
        pd = kern.projekt_dir(self.kontext.projekt) if self.kontext.projekt else None
        if pd:
            (pd / "wissen").mkdir(exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pd / "wissen")))
