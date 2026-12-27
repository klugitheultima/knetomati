"""CH1: Kontext für den schwebenden Chat – „Sachen hineinziehen“ und „📎 Aktuelles anhängen“.

Ein Kontext-Chip ist ein kleines dict (Format wie ``anhaenge`` in core/dienste/chat.py):
``{art: modell|version|auftrag|rezept|bild|datei|wunsch|seite, titel, projekt, bereich, modell, version, auftrag, rezept,
markierung, pfad, seite}``.

* ``MIME``: eigener Zieh-Typ (JSON-Liste von Chips). Quellen: Projektbaum (Modelle), Rezeptliste (``ziehbar``),
  Auftragskarten (deren eigener Typ ``application/x-knetomati-auftrag`` wird mit verstanden), Bilder und Dateien
  (normale Datei-Links, z. B. aus der Bildleiste oder dem Dateimanager).
* ``chips_aus_mime``: alles, was der Chat annimmt, als Chips.
* ``aktuelles(fenster)``: was gerade auf der Seite gezeigt wird.
"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QEvent, QMimeData, QObject, Qt
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication

from app import kern

MIME = "application/x-knetomati-bezug"
MIME_AUFTRAG = "application/x-knetomati-auftrag"          # wie app/ui/ansicht_auftraege.py (Auftragskarten)
BILD_ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
SYMBOL = {"modell": "🧊", "version": "🧊", "auftrag": "📋", "rezept": "📘", "bild": "🖼", "datei": "📄", "wunsch": "📍",
          "seite": "🗂"}


def chip_text(c: dict) -> str:
    """Kurztext eines Chips, z. B. „🧊 kiste v2“, „📋 Auftrag: Kiste bauen“."""
    art = c.get("art", "")
    sym = SYMBOL.get(art, "📎")
    if art in ("modell", "version"):
        t = str(c.get("titel") or c.get("modell") or "?")
        if c.get("version") not in (None, "") and f"v{c['version']}" not in t:
            t += f" v{c['version']}"
    elif art == "wunsch":
        t = str(c.get("titel") or f"Wunsch {c.get('markierung', '')}".strip())
    elif art in ("bild", "datei"):
        t = str(c.get("titel") or Path(str(c.get("pfad") or "")).name or "?")
    elif art == "auftrag":
        t = "Auftrag: " + str(c.get("titel") or c.get("auftrag") or "?")
    elif art == "rezept":
        t = "Rezept: " + str(c.get("titel") or c.get("rezept") or "?")
    else:
        t = str(c.get("titel") or c.get("seite") or "?")
    return f"{sym} {t}"


def mime_fuer(chips: list[dict]) -> QMimeData:
    md = QMimeData()
    md.setData(MIME, json.dumps(chips, ensure_ascii=False).encode("utf-8"))
    md.setText(", ".join(chip_text(c) for c in chips))
    return md


def ziehen_starten(quelle, chips: list[dict], bild=None) -> None:
    if not chips:
        return
    d = QDrag(quelle)
    d.setMimeData(mime_fuer(chips))
    if bild is not None and not bild.isNull():
        d.setPixmap(bild)
    d.exec(Qt.CopyAction)


def kann(md) -> bool:
    """Nimmt der Chat das an?"""
    return md is not None and (md.hasFormat(MIME) or md.hasFormat(MIME_AUFTRAG) or md.hasUrls())


def _auftrag_chip(projekt: str | None, aid: str) -> dict:
    a = kern.wert("auftraege.lade", projekt, aid, standard=None) if projekt else None
    c = {"art": "auftrag", "auftrag": aid, "titel": (a or {}).get("titel") or aid}
    if projekt:
        c["projekt"] = projekt
    for k in ("bereich", "modell"):
        if (a or {}).get(k):
            c[k] = a[k]
    return c


def chips_aus_mime(md, projekt: str | None = None) -> list[dict]:
    out: list[dict] = []
    if md is None:
        return out
    if md.hasFormat(MIME):
        try:
            roh = json.loads(bytes(md.data(MIME)).decode("utf-8"))
            out += [c for c in roh if isinstance(c, dict) and c.get("art")]
        except ValueError:
            pass
    if md.hasFormat(MIME_AUFTRAG):
        aid = bytes(md.data(MIME_AUFTRAG)).decode("utf-8").split("\n")[0].strip()
        if aid:
            out.append(_auftrag_chip(projekt, aid))
    if md.hasUrls():
        for u in md.urls():
            if not u.isLocalFile():
                continue
            p = Path(u.toLocalFile())
            if p.is_file():
                out.append({"art": "bild" if p.suffix.lower() in BILD_ENDUNGEN else "datei", "pfad": str(p), "titel": p.name})
    return out


# ---------------------------------------------------------------------------------------------- „Aktuelles anhängen“
def _modell_chip(k, bereich, modell, version) -> dict:
    c = {"art": "version" if version not in (None, "") else "modell", "bereich": bereich or "", "modell": modell,
         "titel": modell}
    if version not in (None, ""):
        c["version"] = version
    if getattr(k, "projekt", None):
        c["projekt"] = k.projekt
    return c


def aktuelles(fenster) -> list[dict]:
    """Was gerade auf der Seite gezeigt wird – als Chips. Liest nur (Kontext, gewählter Auftrag/Rezept, Entscheiden-Kachel)."""
    k = getattr(fenster, "kontext", None)
    seite = fenster.aktuelle_ansicht() if hasattr(fenster, "aktuelle_ansicht") else ""
    seiten = getattr(fenster, "seiten", {}) or {}
    out: list[dict] = []
    if seite == "auftraege":
        aid = getattr(seiten.get("auftraege"), "gewaehlt", "") or ""
        if aid and k is not None and k.projekt:
            out.append(_auftrag_chip(k.projekt, aid))
    elif seite == "wissen":
        w = seiten.get("wissen")
        r = getattr(getattr(w, "rezepte", None), "_gewaehlt", None)
        if r and getattr(w, "rezepte", None) is not None and w.rezepte.isVisible():
            out.append({"art": "rezept", "rezept": r[0], "titel": _rezept_titel(w.rezepte, r[0])})
    if not out:
        ziel = fenster.chat_ziel() if hasattr(fenster, "chat_ziel") else None
        if seite in ("werkstatt", "ansicht", "abnahme") or str((ziel or ("", ""))[1] or "").startswith("ton:"):
            if ziel and ziel[1]:
                out.append(_modell_chip(k, ziel[0], ziel[1], ziel[2]))
    if not out and seite:
        from app.hauptfenster import ANSICHTEN, EINSTELLUNGEN
        titel = {key: t.replace("-\n", "").replace("\n", " ") for key, _s, t in ANSICHTEN + [EINSTELLUNGEN]}
        out.append({"art": "seite", "seite": seite, "titel": "Seite „" + titel.get(seite, seite) + "“"})
    return out


def _rezept_titel(ansicht, rid: str) -> str:
    try:
        for i in range(ansicht.liste.count()):
            d = ansicht.liste.item(i).data(Qt.UserRole)
            if d and d[0] == rid:
                return ansicht.liste.item(i).text().split("  ", 1)[-1].strip()
    except (AttributeError, RuntimeError):
        pass
    return rid


# ---------------------------------------------------------------------------------------------- Zieh-Quellen
class _ZiehFilter(QObject):
    """Macht eine Listen-/Baumansicht zur Zieh-Quelle für den Chat, ohne ihr Verhalten sonst zu ändern: Klick und Auswahl
    bleiben, erst eine Bewegung über die Zieh-Schwelle startet das Ziehen der Chips des Eintrags."""

    def __init__(self, ansicht, chips_fn):
        super().__init__(ansicht)
        self.ansicht, self.chips_fn, self._start = ansicht, chips_fn, None

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self._start = e.position().toPoint()
        elif t == QEvent.MouseButtonRelease:
            self._start = None
        elif t == QEvent.MouseMove and self._start is not None and e.buttons() & Qt.LeftButton:
            if (e.position().toPoint() - self._start).manhattanLength() >= QApplication.startDragDistance():
                it = self.ansicht.itemAt(self._start)
                self._start = None
                chips = self.chips_fn(it) if it is not None else []
                if chips:
                    ziehen_starten(self.ansicht, chips)
                    return True
        return False


def ziehbar(ansicht, chips_fn) -> None:
    """``ansicht``: QTreeWidget/QListWidget; ``chips_fn(item) -> list[dict]`` (leer: dieser Eintrag ist nicht ziehbar)."""
    f = _ZiehFilter(ansicht, chips_fn)
    ansicht.viewport().installEventFilter(f)
    ansicht._chat_zieh_filter = f
