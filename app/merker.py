"""Kleine Merkliste der Oberfläche (Einführung gesehen, zuletzt benutzte Befehle, Lieblingsmodelle).

Liegt als lesbare JSON-Datei in der Werkstatt (``oberflaeche.json``) – nicht bei den Projektdaten.
Fehler beim Lesen/Schreiben werden still geschluckt: die Merkliste ist Komfort, nie Pflicht.
"""

from __future__ import annotations

import json
from pathlib import Path

from app import kern

_cache: dict | None = None
_pfad_cache: Path | None = None


def _pfad() -> Path:
    return kern.werkstatt() / "oberflaeche.json"


def _lade() -> dict:
    global _cache, _pfad_cache
    p = _pfad()
    if _cache is None or _pfad_cache != p:
        try:
            _cache = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        except (OSError, ValueError):
            _cache = {}
        _pfad_cache = p
    return _cache


def wert(schluessel: str, standard=None):
    return _lade().get(schluessel, standard)


def setze(schluessel: str, w) -> None:
    d = _lade()
    d[schluessel] = w
    try:
        p = _pfad()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def zuletzt_merken(liste: str, eintrag: str, laenge: int = 8) -> None:
    """Schiebt ``eintrag`` an den Anfang der Liste ``liste`` (ohne Doppelte)."""
    alt = [x for x in wert(liste, []) if x != eintrag]
    setze(liste, [eintrag] + alt[: laenge - 1])


def favorit_umschalten(eintrag: str) -> bool:
    fav = list(wert("favoriten", []))
    if eintrag in fav:
        fav.remove(eintrag)
        an = False
    else:
        fav.insert(0, eintrag)
        an = True
    setze("favoriten", fav)
    return an


def ist_favorit(eintrag: str) -> bool:
    return eintrag in wert("favoriten", [])
