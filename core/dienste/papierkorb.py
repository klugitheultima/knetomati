"""Papierkorb: Projekte, Bereiche, Modelle oder einzelne Versionen werden nie gelöscht, sondern verschoben.

Ablage:  <werkstatt>/daten/papierkorb/<zeitstempel>_<art>_<name>/
           inhalt/      – der verschobene Ordner
           meta.json    – Art, Namen, Originalpfad (relativ zu daten/), Größe, Zeitpunkt, betroffene Aufträge

``wiederherstellen(eintrag)`` legt den Ordner zurück an seinen alten Platz (wenn der frei ist).
``endgueltig_leeren()`` ist der einzige Weg, wirklich zu löschen – nur auf ausdrücklichen Wunsch.
Ein laufender oder wartender Auftrag der Warteschlange für das betroffene Modell blockiert das Löschen.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from core import pfade
from core.dienste import _datei as d
from core.dienste import auftraege, projekte

AKTIVE_JOBS = ("wartend", "laeuft", "wartet_gpu")


class Blockiert(RuntimeError):
    """Löschen geht gerade nicht (z. B. weil ein Auftrag für das Modell läuft)."""


def wurzel() -> Path:
    return pfade.daten() / "papierkorb"


def _groesse(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def _ziel(projekt: str, bereich=None, modell=None, version=None) -> tuple[str, Path, str]:
    """(Art, Pfad, Anzeigename) des zu löschenden Ordners."""
    if version is not None:
        if not (bereich and modell):
            raise ValueError("Für eine Version braucht es Bereich und Modell.")
        p = projekte.version_pfad(projekt, bereich, modell, int(version))
        name = projekte.modell_lade(projekt, bereich, modell).get("name", modell)
        return "version", p, f"{name} v{int(version)}"
    if modell:
        p = projekte.modell_pfad(projekt, bereich, modell)
        return "modell", p, projekte.modell_lade(projekt, bereich, modell).get("name", modell)
    if bereich:
        p = projekte.projekt_pfad(projekt) / "bereiche" / bereich
        if not p.is_dir():
            raise FileNotFoundError(f"Bereich nicht gefunden: {bereich}")
        return "bereich", p, d.json_lesen(p / "bereich.json", {}).get("name", bereich)
    p = projekte.projekt_pfad(projekt)
    return "projekt", p, projekte.lade(projekt).get("projekt", {}).get("name", projekt)


def _gespeicherte_jobs() -> list[dict]:
    jd = pfade.daten() / "jobs"
    out = []
    if jd.is_dir():
        for p in jd.glob("*.json"):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
    return out


def blockierende_jobs(projekt: str, bereich=None, modell=None, version=None, jobs=None) -> list[dict]:
    """Aktive Aufträge der Warteschlange, die das Ziel betreffen (``jobs`` = Liste aus dem offenen Programm, sonst die Ablage)."""
    aus = []
    for j in (jobs if jobs is not None else _gespeicherte_jobs()):
        if j.get("status") not in AKTIVE_JOBS:
            continue
        dd = j.get("daten") or {}
        if dd.get("projekt") != projekt:
            continue
        if bereich and dd.get("bereich") not in (None, bereich):
            continue
        if modell and dd.get("modell") not in (None, modell):
            continue
        aus.append(j)
    return aus


def vorschau(projekt: str, bereich=None, modell=None, version=None) -> dict:
    """Was würde gelöscht? {art, name, pfad, versionen, modelle, groesse_bytes, auftraege}"""
    art, p, name = _ziel(projekt, bereich, modell, version)
    versionen = modelle = 0
    if art == "version":
        versionen = 1
    elif art == "modell":
        versionen = len(projekte.versionen_liste(p))
        modelle = 1
    else:
        for mj in p.rglob("modell.json"):
            modelle += 1
            versionen += len(projekte.versionen_liste(mj.parent))
    return {"art": art, "name": name, "pfad": str(p), "versionen": versionen, "modelle": modelle,
            "groesse_bytes": _groesse(p), "auftraege": [a["id"] for a in _betroffene_auftraege(projekt, art, bereich, modell)]}


def _betroffene_auftraege(projekt: str, art: str, bereich, modell) -> list[dict]:
    if art in ("projekt", "version"):
        return []                         # Projekt: Aufträge wandern mit; Version: das Modell bleibt
    try:
        alle = auftraege.liste(projekt)
    except FileNotFoundError:
        return []
    return [a for a in alle if a.get("bereich") == bereich and (art == "bereich" or a.get("modell") == modell)
            and a.get("status") != "verworfen"]


def loeschen(projekt: str, bereich=None, modell=None, version=None, jobs=None) -> dict:
    """Verschiebt das Ziel in den Papierkorb. Gibt den Papierkorb-Eintrag (meta) zurück."""
    blo = blockierende_jobs(projekt, bereich, modell, version, jobs)
    if blo:
        raise Blockiert("Für dieses Modell läuft gerade ein Auftrag. Warte, bis er fertig ist, oder brich ihn ab.")
    art, p, name = _ziel(projekt, bereich, modell, version)
    info = vorschau(projekt, bereich, modell, version)
    betroffen = _betroffene_auftraege(projekt, art, bereich, modell)
    stempel = datetime.now().strftime("%Y%m%d-%H%M%S")
    eintrag = d.eindeutig(f"{stempel}_{art}_{d.slug(name)}", lambda k: (wurzel() / k).exists())
    ed = wurzel() / eintrag
    ed.mkdir(parents=True)
    meta = {"eintrag": eintrag, "art": art, "name": name, "projekt": projekt, "bereich": bereich, "modell": modell,
            "version": int(version) if version is not None else None,
            "original": str(p.relative_to(pfade.daten())), "geloescht": d.jetzt(),
            "groesse_bytes": info["groesse_bytes"], "versionen": info["versionen"], "modelle": info["modelle"],
            "auftraege": [{"id": a["id"], "status": a.get("status", "")} for a in betroffen]}
    d.json_schreiben(ed / "meta.json", meta)
    try:
        shutil.move(str(p), str(ed / "inhalt"))
    except Exception:
        shutil.rmtree(ed, ignore_errors=True)            # nichts halb verschoben zurücklassen
        raise
    for a in betroffen:                                  # Aufträge zeigen sonst ins Leere
        try:
            auftraege.status_setzen(projekt, a["id"], "verworfen", f"Modell „{name}“ liegt im Papierkorb.")
        except Exception:
            pass
    return meta


def sicherung_anlegen(version_dir: Path, grund: str = "") -> dict:
    """Kopie einer Version in den Papierkorb (Art „sicherung“), bevor sie bewusst überschrieben wird (VS1).

    Das Original bleibt liegen. ``wiederherstellen`` klappt erst, wenn am alten Platz nichts mehr liegt (Version vorher
    selbst in den Papierkorb legen); ``endgueltig_leeren`` räumt die Sicherung wie jeden Eintrag weg."""
    p = Path(version_dir)
    if not p.is_dir():
        raise FileNotFoundError(f"Version nicht gefunden: {p}")
    modell_dir = p.parent.parent
    try:
        original = str(p.relative_to(pfade.daten()))
    except ValueError:
        original = str(p)
    teile = Path(original).parts
    projekt = teile[1] if len(teile) > 1 and teile[0] == "projekte" else None
    bereich = teile[3] if len(teile) > 3 and teile[2] == "bereiche" else None
    stempel = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{modell_dir.name} {p.name}"
    eintrag = d.eindeutig(f"{stempel}_sicherung_{d.slug(name)}", lambda k: (wurzel() / k).exists())
    ed = wurzel() / eintrag
    ed.mkdir(parents=True)
    try:
        shutil.copytree(p, ed / "inhalt", symlinks=True)
    except Exception:
        shutil.rmtree(ed, ignore_errors=True)
        raise
    meta = {"eintrag": eintrag, "art": "sicherung", "name": name, "projekt": projekt, "bereich": bereich,
            "modell": modell_dir.name, "version": int(p.name[1:]) if p.name[1:].isdigit() else None,
            "original": original, "geloescht": d.jetzt(), "grund": str(grund or ""),
            "groesse_bytes": _groesse(ed / "inhalt"), "versionen": 1, "modelle": 0, "auftraege": []}
    d.json_schreiben(ed / "meta.json", meta)
    return meta


def liste() -> list[dict]:
    """Alle Einträge, neueste zuerst."""
    w = wurzel()
    if not w.is_dir():
        return []
    aus = []
    for ed in w.iterdir():
        m = d.json_lesen(ed / "meta.json", None) if ed.is_dir() else None
        if m:
            aus.append(m)
    return sorted(aus, key=lambda m: m.get("eintrag", ""), reverse=True)


def wiederherstellen(eintrag: str) -> dict:
    """Legt den Eintrag an seinen alten Platz zurück; Aufträge bekommen ihren alten Status wieder."""
    ed = wurzel() / eintrag
    m = d.json_lesen(ed / "meta.json", None)
    if not m or not (ed / "inhalt").exists():
        raise FileNotFoundError(f"Nicht im Papierkorb: {eintrag}")
    ziel = pfade.daten() / m["original"]
    if ziel.exists():
        raise Blockiert(f"Am alten Platz liegt inzwischen etwas anderes: {m['original']}")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(ed / "inhalt"), str(ziel))
    for a in m.get("auftraege", []):
        try:
            st = a.get("status") or "eingang"
            auftraege.status_setzen(m["projekt"], a["id"], st, "Aus dem Papierkorb wiederhergestellt.")
        except Exception:
            pass
    shutil.rmtree(ed, ignore_errors=True)
    return m


def endgueltig_leeren(eintrag: str | None = None) -> int:
    """Löscht wirklich – einen Eintrag oder (ohne Angabe) alle. Gibt die Anzahl der gelöschten Einträge zurück."""
    w = wurzel()
    if not w.is_dir():
        return 0
    ziele = [w / eintrag] if eintrag else [p for p in w.iterdir() if p.is_dir()]
    n = 0
    for p in ziele:
        if p.is_dir() and p.parent == w:
            shutil.rmtree(p)
            n += 1
    return n


def groesse_text(n: int) -> str:
    for einheit, f in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if n >= f:
            return f"{n / f:.1f} {einheit}".replace(".", ",")
    return f"{n} Bytes"
