"""Schnellauftrag: Bild + Anweisung -> freigegebener KI-Auftrag in einem Schritt."""
from __future__ import annotations

from pathlib import Path

from core.dienste import _datei as d
from core.dienste import auftraege, import_dateien, projekte

HINWEIS = "Das geöffnete Knet-O-MatI holt freigegebene Aufträge automatisch ab."


QUALITAET = {"schnell": 512, "entwurf": 512, "gut": 1024, "standard": 1024, "fein": 1024}


def schnell_auftrag(bild, anweisung: str = "", projekt_name: str = "Schnelltests", qualitaet=None,
                    max_dreiecke=None, masse=None, materialplaetze=None, teile=None) -> dict:
    """qualitaet: "schnell" (512) | "gut" (1024, Standard) | Zahl; masse: [{was, wert, wert2, einheit, art}];
    materialplaetze: Liste benannter Plätze (z. B. ["Concrete", "Team"]) oder Text „A, B“;
    teile: Baugruppen-Spec (core/dienste/baugruppen.py) – nach dem Kneten wird daraus eine zusätzliche Version gebaut."""
    bild = Path(bild).expanduser()
    if not bild.is_file():
        raise FileNotFoundError(f"Bild nicht gefunden: {bild}")
    pid = d.slug(projekt_name)
    if not any(p["id"] == pid for p in projekte.liste()):
        pid = projekte.anlegen(projekt_name, "dateien")["id"]
    bereich = projekte.bereich_anlegen(pid, "Allgemein")
    modell = projekte.modell_anlegen(pid, bereich, bild.stem)
    import_dateien.importieren(pid, bereich, modell, bild, "ki_eingabe")
    a = auftraege.anlegen(pid, {"titel": bild.stem, "bereich": bereich, "modell": modell, "weg": "ki",
                                "beschreibung": anweisung, "masse": list(masse or []),
                                "max_dreiecke": int(max_dreiecke) if max_dreiecke else None,
                                "materialplaetze": auftraege.plaetze_normal(materialplaetze), "teile": teile or []})
    adir = auftraege._finde(pid, a["id"]) / "anhaenge"
    d.kopieren(bild, adir / bild.name)
    auftraege.aendern(pid, a["id"], anhaenge=[bild.name])
    einst = {}
    if qualitaet not in (None, ""):
        aufl = QUALITAET.get(str(qualitaet).lower()) or int(qualitaet)
        einst["aufloesung"] = 512 if aufl < 1024 else min(2048, aufl)
    if max_dreiecke:
        einst["max_dreiecke"] = int(max_dreiecke)
    if einst:
        from core.dienste import vorbereitung
        a = vorbereitung.auftrag_freigeben(pid, a["id"], einst, None)
    else:
        a = auftraege.status_setzen(pid, a["id"], "freigegeben", "Schnellauftrag")
    return {"projekt": pid, "bereich": bereich, "modell": modell, "auftrag": a["id"], "hinweis": HINWEIS}
