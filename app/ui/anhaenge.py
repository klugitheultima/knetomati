"""Anhänge eines Auftrags: Kacheln (Bild, 3D, Text) und ein Fenster zum Ansehen – alles nur lesen."""

from __future__ import annotations

import json
import re
from pathlib import Path

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QFrame, QLabel, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QScrollArea, QSizePolicy,
                               QTextBrowser, QVBoxLayout, QWidget)

from app import kern
from app.ui.bausteine import knopf, label, zeile
from app.ui.dialoge import _Dialog

SYMBOL = {"bild": "🖼️", "3d": "🧊", "text": "📄", "sonst": "📎"}
ART_TEXT = {"bild": "Bild", "3d": "3D-Modell (GLB)", "text": "Text", "sonst": "Datei"}
_DAUMEN: dict[tuple, QPixmap] = {}         # (pfad, mtime, größe) -> Vorschaubild
_GLB_BILD: dict[tuple, QImage] = {}       # (pfad, mtime, breite, höhe) -> gerenderte 3D-Vorschau
# Name, an dem man „das“ Referenzbild erkennt (referenz.png, reference_front.jpg, hauptbild.webp, vorlage.png …)
HAUPTBILD = re.compile(r"(^|[^a-z])(referenz|reference|ref|haupt|main|vorlage)([^a-z]|$)", re.I)


def art(pfad) -> str:
    return kern.wert("auftraege.anhang_art", pfad, standard="sonst")


def daumen(pfad, kante=72) -> QPixmap | None:
    """Quadratisches Vorschaubild (Mitte des Bildes), verkleinert schon beim Lesen – schnell auch bei großen Fotos; zwischengespeichert."""
    p = Path(pfad)
    try:
        schl = (str(p), p.stat().st_mtime_ns, kante)
    except OSError:
        return None
    if schl in _DAUMEN:
        return _DAUMEN[schl]
    r = QImageReader(str(p))
    r.setAutoTransform(True)
    g = r.size()
    if g.isValid() and (g.width() > kante or g.height() > kante):
        r.setScaledSize(g.scaled(kante, kante, Qt.KeepAspectRatioByExpanding))
    img = r.read()
    if img.isNull():
        return None
    s = min(img.width(), img.height())
    img = img.copy((img.width() - s) // 2, (img.height() - s) // 2, s, s)
    pm = QPixmap.fromImage(img)
    _DAUMEN[schl] = pm
    return pm


def vorschau(pfad, breite=300, hoehe=210) -> QPixmap | None:
    """Ganzes Bild verkleinert (Seitenverhältnis bleibt), schon beim Lesen verkleinert; zwischengespeichert."""
    p = Path(pfad)
    try:
        schl = (str(p), p.stat().st_mtime_ns, breite, hoehe, "v")
    except OSError:
        return None
    if schl in _DAUMEN:
        return _DAUMEN[schl]
    r = QImageReader(str(p))
    r.setAutoTransform(True)
    g = r.size()
    if g.isValid() and (g.width() > breite or g.height() > hoehe):
        r.setScaledSize(g.scaled(breite, hoehe, Qt.KeepAspectRatio))
    img = r.read()
    if img.isNull():
        return None
    pm = QPixmap.fromImage(img)
    _DAUMEN[schl] = pm
    return pm


def bildgroesse(pfad) -> tuple[int, int] | None:
    g = QImageReader(str(pfad)).size()
    return (g.width(), g.height()) if g.isValid() else None


def hauptbild(anhaenge: list[dict]) -> dict | None:
    """Das eine Bild, mit dem man sofort anfangen kann: das einzige Bild – oder genau eins heißt wie „referenz…“.

    Bei mehreren gleichwertigen Bildern None (dann wählt Timo in der Galerie)."""
    bilder = [a for a in anhaenge if a.get("art") == "bild"]
    if len(bilder) == 1:
        return bilder[0]
    treffer = [a for a in bilder if HAUPTBILD.search(Path(a["datei"]).stem)]
    return treffer[0] if len(treffer) == 1 else None


def glb_bild(pfad, breite=300, hoehe=210, hintergrund="#1a1230") -> QImage | None:
    """Kleine 3D-Vorschau einer GLB ohne GPU: Dreiecke schräg von vorn-oben, flach schattiert (Maler-Verfahren).

    Läuft auch im Hintergrund-Thread (nur QImage/QPainter). Zwischengespeichert; None, wenn die Datei nicht lesbar ist."""
    import numpy as np
    p = Path(pfad)
    try:
        schl = (str(p), p.stat().st_mtime_ns, breite, hoehe)
    except OSError:
        return None
    if schl in _GLB_BILD:
        return _GLB_BILD[schl]
    try:
        from core.dienste.glb_geometrie import dreiecke_mit_farben
        tris, cols = dreiecke_mit_farben(p)
    except Exception:  # noqa: BLE001 – kaputte/fremde GLB: dann eben ohne Vorschau
        return None
    tris = tris[np.isfinite(tris).all(axis=(1, 2))]
    if not len(tris):
        return None
    flaeche = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
    if len(tris) > 60000:                                   # sehr große Modelle: die kleinsten Dreiecke weglassen
        wahl = np.argsort(flaeche)[-60000:]
        tris, flaeche = tris[wahl], flaeche[wahl]
        cols = cols[wahl] if cols is not None else None
    lo, hi = tris.reshape(-1, 3).min(0), tris.reshape(-1, 3).max(0)
    v = tris - (lo + hi) / 2
    gier, nick = np.radians(-35.0), np.radians(22.0)        # schräg von vorn rechts, leicht von oben (glTF: Y oben, vorn +Z)
    ry = np.array([[np.cos(gier), 0, np.sin(gier)], [0, 1, 0], [-np.sin(gier), 0, np.cos(gier)]])
    rx = np.array([[1, 0, 0], [0, np.cos(nick), -np.sin(nick)], [0, np.sin(nick), np.cos(nick)]])
    v = v @ (rx @ ry).T
    pl = v.reshape(-1, 3)
    ausd = max(float(np.ptp(pl[:, 0])) / breite, float(np.ptp(pl[:, 1])) / hoehe, 1e-9)
    skala = 0.84 / ausd
    mitte = (pl[:, :2].min(0) + pl[:, :2].max(0)) / 2
    n = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    licht = np.array([-0.35, 0.75, 0.55])
    licht /= np.linalg.norm(licht)
    hell = 0.30 + 0.70 * np.abs(n @ licht)
    if cols is not None:
        basis = np.clip(cols.mean(axis=1), 0, 1) ** (1 / 2.2)          # linear -> sRGB
    else:
        basis = np.tile(np.array([0.74, 0.70, 0.86]), (len(v), 1))
    rgb = np.clip(basis * hell[:, None] * 255, 0, 255).astype(int)
    reihe = np.argsort(v[:, :, 2].mean(axis=1))                         # hinten zuerst (Betrachter bei +Z)
    f = 2                                                               # doppelt so groß zeichnen, dann glatt verkleinern
    img = QImage(breite * f, hoehe * f, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(hintergrund))
    xy = (v[:, :, :2] - mitte) * skala * f
    xy[:, :, 1] *= -1
    xy += np.array([breite * f / 2, hoehe * f / 2])
    mal = QPainter(img)
    mal.setRenderHint(QPainter.Antialiasing, False)
    for i in reihe:
        c = QColor(int(rgb[i, 0]), int(rgb[i, 1]), int(rgb[i, 2]))
        mal.setPen(QPen(c, 1))
        mal.setBrush(c)
        a, b, cc = xy[i]
        mal.drawPolygon(QPolygonF([QPointF(a[0], a[1]), QPointF(b[0], b[1]), QPointF(cc[0], cc[1])]))
    mal.end()
    img = img.scaled(breite, hoehe, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    _GLB_BILD[schl] = img
    return img


def _groesse(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} MB".replace(".", ",") if n >= 1024 * 1024 else f"{max(1, round(n / 1024))} KB"


class AnhangKacheln(QListWidget):
    """Anhänge als Kacheln. Doppelklick (oder Enter) = ansehen, Rechtsklick = Menü.

    Signale: ``ansehen(pfad)``; ``uebernehmen(pfad)`` nur, wenn ``mit_uebernehmen`` an ist (Bild/GLB als Quelle ins Modell);
    ``gewaehlt(pfad)`` bei einem einfachen Klick auf ein Bild (Werkstatt: im Editor zeigen).
    Mit ``mit_uebernehmen`` lassen sich die Einträge auch herausziehen (als Datei-Links, z. B. in die Eingaben)."""

    ansehen = Signal(str)
    uebernehmen = Signal(str)
    gewaehlt = Signal(str)

    def __init__(self, kante=64, mit_uebernehmen=False, liste=False):
        super().__init__()
        self.kante = kante
        self.mit_uebernehmen = mit_uebernehmen
        self.als_liste = liste                       # schmale Spalte: Zeilen mit kleinem Bild und Namen statt Kacheln
        self.setObjectName("anhang_kacheln")
        self.setIconSize(QSize(kante, kante))
        self.setTextElideMode(Qt.ElideMiddle)
        if liste:
            self.setViewMode(QListWidget.ListMode)
            self.setSpacing(2)
        else:
            self.setViewMode(QListWidget.IconMode)
            self.setGridSize(QSize(kante + 40, kante + 40))
            self.setResizeMode(QListWidget.Adjust)
            self.setMovement(QListWidget.Static)
            self.setWordWrap(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menue)
        self.itemActivated.connect(lambda it: self.ansehen.emit(it.data(Qt.UserRole)))
        self.itemClicked.connect(lambda it: it.data(Qt.UserRole + 1) == "bild" and self.gewaehlt.emit(it.data(Qt.UserRole)))
        self.currentItemChanged.connect(lambda it, _=None: it is not None and self.hasFocus() and it.data(Qt.UserRole + 1) == "bild"
                                        and self.gewaehlt.emit(it.data(Qt.UserRole)))      # Pfeiltasten blättern mit
        if mit_uebernehmen:
            self.setDragEnabled(True)
            self.setDragDropMode(QListWidget.DragOnly)
            self.setDefaultDropAction(Qt.CopyAction)
        self._liste: list[dict] = []

    def mimeData(self, items):                      # Ziehen: ganz normale Datei-Links, wie aus dem Dateimanager
        from app.ui.bildleiste import mime_fuer
        return mime_fuer([it.data(Qt.UserRole) for it in items])

    def mimeTypes(self):
        return ["text/uri-list"]

    def supportedDropActions(self):
        return Qt.CopyAction

    def zeige_uebernommen(self, pfade: set[str]):
        """„✓“ vor Anhängen, die schon als Quelle im Modell liegen."""
        for i in range(self.count()):
            it = self.item(i)
            a = next((x for x in self._liste if x["pfad"] == it.data(Qt.UserRole)), None)
            if a is None or it.icon().isNull():
                continue
            it.setText(("✓ " if a["pfad"] in pfade else "") + a["datei"])

    def markiere(self, pfad):
        """Zeigt, welcher Anhang gerade im Editor ist (oder keiner)."""
        self.blockSignals(True)
        try:
            for i in range(self.count()):
                if self.item(i).data(Qt.UserRole) == (str(pfad) if pfad else None):
                    self.setCurrentRow(i)
                    return
            self.setCurrentRow(-1)
            self.clearSelection()
        finally:
            self.blockSignals(False)

    def setze(self, anhaenge: list[dict]):
        """anhaenge: Liste aus ``auftraege.anhaenge`` ({datei, pfad, art, bytes})."""
        if [a["pfad"] for a in anhaenge] == [a["pfad"] for a in self._liste]:
            return                                        # unverändert: nicht flackern
        self._liste = list(anhaenge)
        self.clear()
        for a in anhaenge:
            it = QListWidgetItem(a["datei"])
            it.setData(Qt.UserRole, a["pfad"])
            it.setData(Qt.UserRole + 1, a["art"])
            it.setToolTip(f"{a['datei']}\n{ART_TEXT.get(a['art'], 'Datei')} · {_groesse(a.get('bytes', 0))}\n"
                          + ("Klick: im Editor zeigen · Doppelklick: groß ansehen" if self.mit_uebernehmen and a["art"] == "bild" else "Doppelklick: ansehen")
                          + ("\nIn „Eingaben“ oder auf das Bild ziehen: übernehmen" if self.mit_uebernehmen and a["art"] in ("bild", "3d") else ""))
            pm = daumen(a["pfad"], self.kante) if a["art"] == "bild" else None
            if pm is not None:
                it.setIcon(QIcon(pm))
            else:
                it.setText(f"{SYMBOL.get(a['art'], '📎')} {a['datei']}" if self.als_liste else f"{SYMBOL.get(a['art'], '📎')}\n{a['datei']}")
            self.addItem(it)

    def pfade(self, art_: str | None = None) -> list[str]:
        return [a["pfad"] for a in self._liste if art_ is None or a["art"] == art_]

    def menue_fuer(self, it) -> QMenu | None:
        if it is None:
            return None
        pfad, a = it.data(Qt.UserRole), it.data(Qt.UserRole + 1)
        m = QMenu(self)
        m.addAction({"bild": "🖼  Bild ansehen", "3d": "🧊  In 3D ansehen", "text": "📄  Text lesen"}.get(a, "Ansehen"),
                    lambda: self.ansehen.emit(pfad))
        if self.mit_uebernehmen and a in ("bild", "3d"):
            m.addAction("⬇  Als Eingabe übernehmen" if a == "bild" else "⬇  Als Vergleich/Quelle übernehmen",
                        lambda: self.uebernehmen.emit(pfad))
        return m

    def _menue(self, pos):
        m = self.menue_fuer(self.itemAt(pos))
        if m is not None:
            m.exec(self.viewport().mapToGlobal(pos))


class AnhangDialog(_Dialog):
    """Zeigt einen Anhang an: Bild als Vorschau, GLB im 3D-Viewer, Markdown/JSON/Text als Text. Ändert nichts."""

    def __init__(self, parent, pfad, titel: str | None = None):
        self.pfad = Path(pfad)
        self.art = art(self.pfad)
        super().__init__(parent, titel or f"{SYMBOL.get(self.art, '📎')} {self.pfad.name}", 900)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.resize(980, 720)
        self.l.addWidget(label("Nur ansehen – die Datei bleibt, wie sie ist.", "dim"))
        self.inhalt = None
        self.viewer = None
        try:
            groesse = self.pfad.stat().st_size
        except OSError:
            groesse = -1
        if groesse < 0:
            self.inhalt = label("Datei nicht gefunden.", "bad", wort=True)
        elif self.art == "bild":
            self.inhalt = self._bild()
        elif self.art == "3d":
            self.inhalt = self._dreid()
        elif self.art == "text":
            self.inhalt = self._text()
        else:
            self.inhalt = label(f"{self.pfad.name} ({_groesse(groesse)}) lässt sich hier nicht anzeigen.", "dim", wort=True)
        self.l.addWidget(self.inhalt, 1)
        self.l.addWidget(zeile(label(str(self.pfad), "klein"), "|", knopf("Schließen", "primaer", self.accept)))

    def _bild(self):
        pm = QPixmap(str(self.pfad))
        f = QScrollArea()
        f.setWidgetResizable(True)
        f.setAlignment(Qt.AlignCenter)
        b = QLabel()
        b.setObjectName("anhang_bild")
        b.setAlignment(Qt.AlignCenter)
        if pm.isNull():
            b.setText("Bild konnte nicht gelesen werden.")
        else:
            b.setPixmap(pm.scaled(QSize(920, 580), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                        if pm.width() > 920 or pm.height() > 580 else pm)
            b.setToolTip(f"{pm.width()} × {pm.height()} Pixel")
        f.setWidget(b)
        self.bild = b
        return f

    def _dreid(self):
        from app.ansicht3d import Ansicht3D
        self.viewer = Ansicht3D(self)
        self.viewer.setMinimumHeight(520)
        self.viewer.laden(self.pfad)
        return self.viewer

    def _text(self):
        roh = self.pfad.read_text(encoding="utf-8", errors="replace")
        e = self.pfad.suffix.lower()
        if e == ".md":
            from app.ui.ansicht_auftraege import MD_CSS, markdown_faerben
            t = QTextBrowser()
            t.setOpenExternalLinks(False)
            t.document().setDefaultStyleSheet(MD_CSS)
            t.setMarkdown(roh)
            markdown_faerben(t.document())
        else:
            if e == ".json":
                try:
                    roh = json.dumps(json.loads(roh), ensure_ascii=False, indent=2)
                except ValueError:
                    pass
            t = QPlainTextEdit(roh)
            t.setStyleSheet('font-family: "DejaVu Sans Mono"; font-size: 13px;')
        t.setReadOnly(True)
        t.setObjectName("anhang_text")
        self.text = t
        return t

    def done(self, r):
        if self.viewer is not None:
            try:
                self.viewer.leeren()
            except Exception:  # noqa: BLE001
                pass
        super().done(r)


def zeige(parent, pfad) -> AnhangDialog:
    """Öffnet das Anzeige-Fenster (nicht blockierend) und gibt es zurück."""
    d = AnhangDialog(parent, pfad)
    d.open()
    return d


# ---------------------------------------------------------------------------------------------- große Galerie
KACHEL_B, KACHEL_H = 400, 280          # so groß werden Vorschauen gelesen/gezeichnet (angezeigt: passend zur Breite)
KACHEL_MIN, KACHEL_MAX = 250, 400      # Breite der Bildfläche – die Galerie füllt die Zeile damit gleichmäßig


class _Bildflaeche(QLabel):
    """Vorschaufläche einer Kachel: Klick löst ``geklickt`` aus, Ziehen nimmt die Datei mit (z. B. in die Eingaben)."""
    geklickt = Signal()

    def __init__(self):
        super().__init__()
        self.pfad: str | None = None
        self._druck = None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._druck = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        from PySide6.QtWidgets import QApplication
        if self._druck is not None and self.pfad and \
                (e.position().toPoint() - self._druck).manhattanLength() >= QApplication.startDragDistance():
            self._druck = None
            from app.ui.bildleiste import ziehen_starten
            ziehen_starten(self, [self.pfad], self.pixmap())
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._druck is not None:
            self._druck = None
            self.geklickt.emit()
        super().mouseReleaseEvent(e)


class AnhangKachel(QFrame):
    """Eine große Kachel: Vorschau (Bild oder gerenderte GLB), Name, Art/Größe und klare Knöpfe."""

    def __init__(self, galerie: "AnhangGalerie", a: dict, uebernommen=False, haupt=False):
        from app.ui.bausteine import knopf, label, zeile
        super().__init__()
        self.a = a
        self.pfad = a["pfad"]
        self.setProperty("rolle", "karte2")
        self.setObjectName("anhang_kachel")
        self._roh: QPixmap | None = None                 # Vorschau in voller Größe, wird passend verkleinert
        self._breite = 0
        l = QVBoxLayout(self)
        l.setContentsMargins(12, 12, 12, 12)
        l.setSpacing(6)
        self.bild = _Bildflaeche()
        self.bild.setObjectName("anhang_kachel_bild")
        self.bild.setProperty("rolle", "kachelbild")
        self.bild.setAlignment(Qt.AlignCenter)
        self.bild.setCursor(Qt.PointingHandCursor)
        self.bild.pfad = self.pfad if a["art"] in ("bild", "3d") else None
        # Bild: Klick zeigt es im Editor (Galerie geht zu). 3D und Text: Klick öffnet das Ansehen-Fenster.
        self.bild.geklickt.connect(lambda: (galerie.zeigen if a["art"] == "bild" else galerie.ansehen).emit(self.pfad))
        l.addWidget(self.bild)
        art_ = a["art"]
        info = ART_TEXT.get(art_, "Datei") + " · " + _groesse(a.get("bytes", 0))
        if art_ == "bild":
            pm = vorschau(self.pfad, KACHEL_B, KACHEL_H)
            if pm is not None:
                self._roh = pm
                g = bildgroesse(self.pfad)
                if g:
                    info += f" · {g[0]} × {g[1]} px"
            else:
                self.bild.setText("🖼️\nnicht lesbar")
            self.bild.setToolTip("Klick: im Editor zeigen · Ziehen: in „Eingaben“ übernehmen")
        elif art_ == "3d":
            self.bild.setText("🧊\n3D-Vorschau wird gezeichnet …")
            self.bild.setToolTip("Klick: in 3D ansehen (drehen, zoomen)")
        else:                                              # Text: die ersten Zeilen als kleine Leseprobe
            self.bild.setText(SYMBOL.get(art_, "📎"))
            if art_ == "text":
                try:
                    with open(self.pfad, encoding="utf-8", errors="replace") as fh:
                        probe = [z.rstrip() for _, z in zip(range(14), fh)]
                    self.bild.setText("\n".join(z[:70] for z in probe if z.strip())[:900] or "📄")
                    self.bild.setAlignment(Qt.AlignLeft | Qt.AlignTop)
                    self.bild.setProperty("probe", "true")
                except OSError:
                    pass
            self.bild.setToolTip("Klick: lesen")
        kopf = zeile(label(a["datei"], "fett"), "|")
        self.name = kopf.layout().itemAt(0).widget()
        self.name.setToolTip(a["datei"])
        self.marke = label("✓ übernommen" if uebernommen else ("★ Hauptbild" if haupt else ""), "etikett", art="skript" if uebernommen else "ki")
        self.marke.setVisible(uebernommen or haupt)
        kopf.layout().addWidget(self.marke)
        self.im_editor = label("● im Editor", "etikett")
        self.im_editor.setObjectName("kachel_im_editor")
        self.im_editor.hide()
        kopf.layout().addWidget(self.im_editor)
        l.addWidget(kopf)
        l.addWidget(label(info, "klein"))
        self.knoepfe = {}
        if art_ == "bild":
            b1 = knopf("🖐  Damit arbeiten", "primaer", lambda: galerie.arbeiten.emit(self.pfad),
                       ("Damit arbeiten", "Übernimmt das Bild als Quelle und öffnet es im Bildeditor: Zuschneiden, Markieren, Pinsel …",
                        "", "Es wird eine Kopie in quellen/ (Lizenz „von Projekt geliefert“). Der Anhang selbst bleibt unverändert."))
            b2 = knopf("🔍 Groß", klick=lambda: galerie.ansehen.emit(self.pfad), tip=("Groß ansehen", "Nur ansehen – nichts wird kopiert."))
            b2.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            l.addWidget(zeile(b1, b2))
            self.knoepfe = {"arbeiten": b1, "ansehen": b2}
        elif art_ == "3d":
            b1 = knopf("🧊  In 3D ansehen", None, lambda: galerie.ansehen.emit(self.pfad),
                       ("In 3D ansehen", "Öffnet das Modell im 3D-Fenster. Nur ansehen – nichts wird kopiert."))
            b2 = knopf("⬇  Als Vergleich übernehmen", None, lambda: galerie.vergleich.emit(self.pfad),
                       ("Als Vergleich übernehmen", "Kopiert die GLB als Vergleich/Quelle (fremd_asset) ins Modell. Der Anhang bleibt unverändert."))
            l.addWidget(b1)
            l.addWidget(b2)
            self.knoepfe = {"ansehen": b1, "vergleich": b2}
        else:
            b1 = knopf("📄  Lesen" if art_ == "text" else "Ansehen", None, lambda: galerie.ansehen.emit(self.pfad))
            l.addWidget(b1)
            self.knoepfe = {"ansehen": b1}

        self.setze_breite(300)

    def setze_breite(self, b: int):
        """Breite der Bildfläche (Höhe 7:10); Vorschau und Name passen sich an."""
        if b == self._breite:
            return
        self._breite = b
        h = round(b * (0.7 if self.a["art"] in ("bild", "3d") else 0.42))
        self.bild.setFixedSize(b, h)
        self.setFixedWidth(b + 24)
        if self._roh is not None:
            self.bild.setPixmap(self._roh.scaled(QSize(b - 2, h - 2), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        rest = b - (self.marke.sizeHint().width() + 8 if not self.marke.isHidden() else 0)
        self.name.setText(self.name.fontMetrics().elidedText(self.a["datei"], Qt.ElideMiddle, max(60, rest)))

    def setze_3d(self, img: QImage | None):
        if img is None:
            self.bild.setText("🧊\nkeine Vorschau möglich")
        else:
            self._roh = QPixmap.fromImage(img)
            b, self._breite = self._breite, 0
            self.setze_breite(b)


class AnhangGalerie(QWidget):
    """Alle Anhänge eines Auftrags groß nebeneinander (bricht um). Signale: arbeiten, ansehen, vergleich, zeigen (je Pfad).

    ``zeigen``: Klick auf die Vorschau eines Bildes – die Werkstatt zeigt es im Editor (nur ansehen, nichts wird kopiert)."""

    arbeiten = Signal(str)
    ansehen = Signal(str)
    vergleich = Signal(str)
    zeigen = Signal(str)

    def __init__(self, parent=None):
        from app.hintergrund import Hintergrund
        from app.ui.deko import FlowLayout
        super().__init__(parent)
        self.setObjectName("anhang_galerie")
        self._fluss = FlowLayout(self, 14)
        self._fluss.setContentsMargins(0, 0, 0, 0)
        self.kacheln: dict[str, AnhangKachel] = {}
        self._schl = None
        self.hg = Hintergrund(self)

    def setze(self, anhaenge: list[dict], uebernommen: set[str] | None = None, haupt: str | None = None):
        uebernommen = uebernommen or set()
        schl = ([a["pfad"] for a in anhaenge], sorted(uebernommen), haupt)
        if schl == self._schl:
            return                                    # unverändert: nicht flackern, 3D-Vorschau nicht neu zeichnen
        self._schl = schl
        anhaenge = sorted(anhaenge, key=lambda a: ("bild", "3d", "text").index(a["art"]) if a["art"] in ("bild", "3d", "text") else 3)
        while self._fluss.count():
            it = self._fluss.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self.kacheln = {}
        for a in anhaenge:
            k = AnhangKachel(self, a, a["pfad"] in uebernommen, a["pfad"] == haupt)
            self._fluss.addWidget(k)
            self.kacheln[a["pfad"]] = k
            k.setze_breite(self._kachel_breite())
            if a["art"] == "3d":
                self.hg.starte(glb_bild, a["pfad"], KACHEL_B, KACHEL_H,
                               fertig=lambda ok, img, p=a["pfad"]: self._glb_fertig(p, img if ok else None))
        self.updateGeometry()

    def _kachel_breite(self, w: int | None = None) -> int:
        """So breit, dass die Kacheln die Zeile gleichmäßig füllen (zwischen KACHEL_MIN und KACHEL_MAX)."""
        w = (w if w is not None else self.width()) or 700
        abst, rand = 14, 24
        n = max(1, (w + abst) // (KACHEL_MIN + rand + abst))
        b = (w - abst * (n - 1)) // n - rand
        return int(max(KACHEL_MIN - 40, min(KACHEL_MAX, b)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        b = self._kachel_breite(e.size().width())
        for k in self.kacheln.values():
            k.setze_breite(b)

    def markiere(self, pfad):
        """„● im Editor“ an der Kachel des Bildes, das gerade im Editor ist."""
        for p, k in self.kacheln.items():
            k.im_editor.setVisible(p == (str(pfad) if pfad else None))

    def _glb_fertig(self, pfad, img):
        k = self.kacheln.get(pfad)
        if k is not None:
            k.setze_3d(img)
