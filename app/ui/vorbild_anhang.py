"""BW1: „📎 Vorbild-Bild“ zum Wunsch – Timo schickt ein Muster mit („so sieht das aus“).

* ``VorbildAnhang``: Knopf „📎 Vorbild-Bild“ plus Vorschaubilder mit ✕ (mehrere Bilder je Wunsch). Wege zum Anhängen:
  Dateiauswahl, Bild ins Feld ziehen (Datei oder Bilddaten), Strg+V aus der Zwischenablage (z. B. im Browser kopiertes
  Bild). ``beobachte(feld)`` macht das zugehörige Textfeld zum Ziel für Ziehen und Strg+V. Bilder aus der
  Zwischenablage liegen bis zum Speichern in einem temporären Ordner; beim Speichern legt ``versionen.markierung_hinzu``
  eine Kopie unter ``<version>/wunschbilder/vorbild_*`` ab.
* ``vorbild_zeile``: kleine Bilder mit Etikett „Vorbild“ für Wunschlisten; ein Klick öffnet das Bild groß.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app.theme import FARBEN
from app.ui.bausteine import knopf, label

ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
VORSCHAU_KANTE = 64
_tmp: Path | None = None


def _tmp_ordner() -> Path:
    global _tmp
    if _tmp is None or not _tmp.is_dir():
        _tmp = Path(tempfile.mkdtemp(prefix="knetomati_vorbild_"))
    return _tmp


def ist_bilddatei(p) -> bool:
    return bool(p) and Path(str(p)).suffix.lower() in ENDUNGEN and Path(str(p)).is_file()


def _pixmap(pfad: Path, kante: int) -> QPixmap:
    try:
        from app.ui import faul
        pm = QPixmap(faul.vorschau(pfad, kante))
    except Exception:  # noqa: BLE001
        pm = QPixmap(str(pfad))
        if not pm.isNull():
            pm = pm.scaled(kante, kante, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return pm


class VorbildBild(QLabel):
    """Kleines Vorschaubild; Klick öffnet das Bild groß im Bildbetrachter."""

    def __init__(self, pfad: Path, kante: int = VORSCHAU_KANTE):
        super().__init__()
        self.pfad = Path(pfad)
        self.setObjectName("vorbild_bild")
        pm = _pixmap(self.pfad, kante)
        if not pm.isNull():
            self.setPixmap(pm)
        else:
            self.setText("🖼")
        self.setFixedSize(kante + 4, kante + 4)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet(f"QLabel#vorbild_bild {{ border: 1px solid {FARBEN['cyan']}; border-radius: 4px; }}")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"Vorbild: {self.pfad.name} – Klick öffnet es groß")

    def mousePressEvent(self, e):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.pfad)))
        e.accept()


def _mit_etikett(bild: QWidget, weg: QPushButton | None = None) -> QWidget:
    w = QWidget()
    w.setObjectName("vorbild_kachel")
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(1)
    oben = QHBoxLayout()
    oben.setContentsMargins(0, 0, 0, 0)
    oben.setSpacing(2)
    oben.addWidget(bild)
    if weg is not None:
        oben.addWidget(weg, 0, Qt.AlignTop)
    v.addLayout(oben)
    et = label("Vorbild", "klein")
    et.setObjectName("vorbild_etikett")
    et.setStyleSheet(f"color: {FARBEN['cyan']};")
    v.addWidget(et, 0, Qt.AlignLeft)
    return w


def vorbild_zeile(vd: Path | None, rels, kante: int = 56, einrueck: int = 34) -> QWidget | None:
    """Vorbilder eines Wunsches (Pfade relativ zum Versionsordner) als kleine Bilder mit Etikett „Vorbild“."""
    if vd is None:
        return None
    pfade = [Path(vd) / r for r in rels or [] if (Path(vd) / r).is_file()]
    if not pfade:
        return None
    from app.ui.deko import FlowLayout
    w = QWidget()
    w.setObjectName("vorbild_zeile")
    fl = FlowLayout(abstand=6)
    w.setLayout(fl)
    fl.setContentsMargins(einrueck, 0, 0, 0)
    for p in pfade:
        fl.addWidget(_mit_etikett(VorbildBild(p, kante)))
    return w


class VorbildAnhang(QWidget):
    """„📎 Vorbild-Bild“ mit Vorschaubildern (✕ entfernt). Ziehen und Strg+V auf das Widget und beobachtete Felder."""

    geaendert = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("vorbild_anhang")
        self.setAcceptDrops(True)
        self._bilder: list[str] = []
        self._zaehler = 0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        z = QHBoxLayout()
        z.setSpacing(6)
        self.b_bild = knopf("📎 Vorbild-Bild", "werkzeug", self._waehlen,
                            ("Vorbild-Bild anhängen", "Ein Muster mitschicken („so soll es aussehen“): Datei wählen, ein "
                             "Bild ins Feld ziehen oder mit Strg+V einfügen (z. B. im Browser kopiert). Mehrere Bilder "
                             "möglich. Die KI nimmt es als Vorgabe, nicht als Textur."))
        self.b_bild.setObjectName("b_vorbild")
        z.addWidget(self.b_bild)
        self.hinweis = label("oder hineinziehen · Strg+V", "dim")
        z.addWidget(self.hinweis, 1)
        v.addLayout(z)
        self.zeile = QWidget()
        self.zeile_lay = QHBoxLayout(self.zeile)
        self.zeile_lay.setContentsMargins(0, 0, 0, 0)
        self.zeile_lay.setSpacing(6)
        self.zeile.hide()
        v.addWidget(self.zeile)

    # ---------- Daten ----------
    def bilder(self) -> list[str]:
        return list(self._bilder)

    def setze(self, pfade) -> None:
        self._bilder = []
        self.bild_dazu(pfade or [], melden=False)
        self._zeigen()
        self.geaendert.emit()

    def leeren(self) -> None:
        if self._bilder:
            self._bilder = []
            self._zeigen()
            self.geaendert.emit()

    def bild_dazu(self, pfade, melden: bool = True) -> int:
        n = 0
        for p in pfade or []:
            p = str(p)
            if ist_bilddatei(p) and p not in self._bilder:
                self._bilder.append(p)
                n += 1
        if n and melden:
            self._zeigen()
            self.geaendert.emit()
        return n

    def entfernen(self, pfad: str) -> None:
        if pfad in self._bilder:
            self._bilder.remove(pfad)
            self._zeigen()
            self.geaendert.emit()

    def bild_aus_daten(self, bild: QImage) -> bool:
        """Bilddaten (Zwischenablage, aus dem Browser gezogen) als PNG im temporären Ordner merken."""
        if bild is None or bild.isNull():
            return False
        self._zaehler += 1
        ziel = _tmp_ordner() / f"vorbild_{id(self):x}_{self._zaehler}.png"
        if not bild.save(str(ziel), "PNG"):
            return False
        return self.bild_dazu([ziel]) > 0

    def aus_mime(self, mime) -> bool:
        """Bilddateien (URLs) oder Bilddaten aus Zwischenablage/Ziehen übernehmen. True, wenn etwas dazukam."""
        if mime is None:
            return False
        if mime.hasUrls():
            dateien = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
            if self.bild_dazu([d for d in dateien if ist_bilddatei(d)]):
                return True
        if mime.hasImage():
            daten = mime.imageData()
            bild = daten if isinstance(daten, QImage) else (daten.toImage() if isinstance(daten, QPixmap) else QImage())
            return self.bild_aus_daten(bild)
        return False

    @staticmethod
    def mime_hat_bild(mime) -> bool:
        if mime is None:
            return False
        if mime.hasImage():
            return True
        return mime.hasUrls() and any(u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in ENDUNGEN
                                      for u in mime.urls())

    def aus_zwischenablage(self) -> bool:
        return self.aus_mime(QGuiApplication.clipboard().mimeData())

    # ---------- Anzeige ----------
    def _zeigen(self):
        from app.ui.panel_stil import leeren
        leeren(self.zeile_lay)
        for p in self._bilder:
            weg = QPushButton("✕")
            weg.setObjectName("vorbild_weg")
            weg.setFixedSize(20, 20)
            weg.setCursor(Qt.PointingHandCursor)
            weg.setToolTip("Vorbild entfernen")
            weg.clicked.connect(lambda _=False, pp=p: self.entfernen(pp))
            self.zeile_lay.addWidget(_mit_etikett(VorbildBild(Path(p)), weg))
        self.zeile_lay.addStretch(1)
        self.zeile.setVisible(bool(self._bilder))
        self.b_bild.setText(f"📎 Vorbild-Bild ({len(self._bilder)})" if self._bilder else "📎 Vorbild-Bild")

    def _waehlen(self):
        pfade, _ = QFileDialog.getOpenFileNames(self, "Vorbild-Bild anhängen", str(Path.home()),
                                                "Bilder (*.png *.jpg *.jpeg *.webp *.bmp)")
        self.bild_dazu(pfade)

    # ---------- Ziehen & Strg+V ----------
    def dragEnterEvent(self, e):
        if self.mime_hat_bild(e.mimeData()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if self.mime_hat_bild(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        if self.aus_mime(e.mimeData()):
            e.acceptProposedAction()

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Paste) and self.aus_zwischenablage():
            e.accept()
            return
        super().keyPressEvent(e)

    def beobachte(self, *felder) -> None:
        """Textfeld(er) als Ziel: Bild hineinziehen oder Strg+V mit Bild in der Zwischenablage hängt es hier an
        (Text wird wie gewohnt eingefügt)."""
        for f in felder:
            if f is None:
                continue
            f.setAcceptDrops(True)
            f.installEventFilter(self._filter)
            vp = getattr(f, "viewport", None)
            if callable(vp):
                vp().setAcceptDrops(True)
                vp().installEventFilter(self._filter)

    @property
    def _filter(self) -> QObject:
        if not hasattr(self, "_ef"):
            self._ef = _FeldFilter(self)
        return self._ef


class _FeldFilter(QObject):
    def __init__(self, anhang: VorbildAnhang):
        super().__init__(anhang)
        self.anhang = anhang

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.KeyPress and e.matches(QKeySequence.Paste):
            if self.anhang.mime_hat_bild(QGuiApplication.clipboard().mimeData()) and self.anhang.aus_zwischenablage():
                return True
        elif t in (QEvent.DragEnter, QEvent.DragMove):
            if self.anhang.mime_hat_bild(e.mimeData()):
                e.acceptProposedAction()
                return True
        elif t == QEvent.Drop:
            if self.anhang.mime_hat_bild(e.mimeData()) and self.anhang.aus_mime(e.mimeData()):
                e.acceptProposedAction()
                return True
        return False
