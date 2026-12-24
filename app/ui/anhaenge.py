"""Anhänge eines Auftrags: Kacheln (Bild, 3D, Text) und ein Fenster zum Ansehen – alles nur lesen."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import QLabel, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QScrollArea, QTextBrowser

from app import kern
from app.ui.bausteine import knopf, label, zeile
from app.ui.dialoge import _Dialog

SYMBOL = {"bild": "🖼️", "3d": "🧊", "text": "📄", "sonst": "📎"}
ART_TEXT = {"bild": "Bild", "3d": "3D-Modell (GLB)", "text": "Text", "sonst": "Datei"}
_DAUMEN: dict[tuple, QPixmap] = {}         # (pfad, mtime, größe) -> Vorschaubild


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


def _groesse(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} MB".replace(".", ",") if n >= 1024 * 1024 else f"{max(1, round(n / 1024))} KB"


class AnhangKacheln(QListWidget):
    """Anhänge als Kacheln. Doppelklick (oder Enter) = ansehen, Rechtsklick = Menü.

    Signale: ``ansehen(pfad)``; ``uebernehmen(pfad)`` nur, wenn ``mit_uebernehmen`` an ist (Bild/GLB als Quelle ins Modell)."""

    ansehen = Signal(str)
    uebernehmen = Signal(str)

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
        self._liste: list[dict] = []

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
                          "Doppelklick: ansehen" + (" · Rechtsklick: übernehmen" if self.mit_uebernehmen and a["art"] in ("bild", "3d") else ""))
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
