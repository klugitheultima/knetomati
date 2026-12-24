"""Dateien in ein Modell importieren (kopieren, nie verschieben)."""
from __future__ import annotations

import shutil
from pathlib import Path

from core.dienste import _datei as d
from core.dienste import projekte

ART = ["referenz", "ki_eingabe", "vorlage", "rohform", "textur", "fremd_asset"]

_BILD = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
_MESH = {".stl", ".obj", ".ply", ".fbx", ".glb", ".gltf", ".blend"}


def vorschlag(pfad) -> dict:
    p = Path(pfad)
    e = p.suffix.lower()
    if e in _BILD:
        return {"art": "ki_eingabe", "einheit": None, "hinweis": "Bild: als Eingabe für die KI-Erzeugung oder als Referenz."}
    if e == ".stl":
        return {"art": "rohform", "einheit": "mm",
                "hinweis": "STL hat keine Einheit; üblich ist Millimeter (CAD/3D-Druck). Bitte prüfen."}
    if e in (".glb", ".gltf"):
        return {"art": "fremd_asset", "einheit": "m", "hinweis": "glTF ist in Metern definiert."}
    if e in (".obj", ".ply", ".fbx", ".blend"):
        return {"art": "rohform", "einheit": "m", "hinweis": "Einheit unbekannt; Meter angenommen. Bitte prüfen."}
    if e in _MESH:
        return {"art": "rohform", "einheit": "m", "hinweis": ""}
    return {"art": "referenz", "einheit": None, "hinweis": "Unbekannter Dateityp: als Referenz abgelegt."}


def importieren(projekt_id: str, bereich_id: str, modell_id: str, pfad, art: str,
                einheit=None, herkunft: str = "eigen", lizenz: str = "eigen",
                urheber: str = "", quelle_url: str = "") -> dict:
    if art not in ART:
        raise ValueError(f"Unbekannte Art: {art} (erlaubt: {', '.join(ART)})")
    quelle = Path(pfad)
    if not quelle.is_file():
        raise FileNotFoundError(f"Datei nicht gefunden: {quelle}")
    qd = projekte.modell_pfad(projekt_id, bereich_id, modell_id) / "quellen"
    qd.mkdir(exist_ok=True)
    name = quelle.name
    ziel = qd / name
    n = 2
    while ziel.exists():
        ziel = qd / f"{quelle.stem}_{n}{quelle.suffix}"
        n += 1
    d.kopieren(quelle, ziel)
    eintrag = {"datei": ziel.name, "art": art, "einheit": einheit or vorschlag(quelle)["einheit"],
               "herkunft": herkunft, "lizenz": lizenz, "sha256": d.sha256_datei(ziel),
               "original": str(quelle), "importiert": d.jetzt()}
    if urheber:
        eintrag["urheber"] = urheber
    if quelle_url:
        eintrag["quelle_url"] = quelle_url
    qj = qd / "quellen.json"
    daten = d.json_lesen(qj, [])
    daten.append(eintrag)
    d.json_schreiben(qj, daten)
    return eintrag


# Ansichten: mehrere Bilder eines Modells (vorn, seitlich …). Geknetet wird nur das Hauptbild (modell.json „eingabe“),
# die übrigen Ansichten sind Vorlage für dich bzw. den KI-Assistenten (modell_lesen liefert sie mit).
ANSICHTEN = {"vorn": "Vorn", "seite": "Seitlich", "hinten": "Hinten", "oben": "Oben", "unten": "Unten", "detail": "Detail"}


def ansicht_setzen(projekt_id: str, bereich_id: str, modell_id: str, datei: str, ansicht: str | None) -> dict:
    """Merkt sich an einer Quelle, welche Ansicht sie zeigt (``ansicht`` aus ANSICHTEN, leer/None = keine Angabe)."""
    ansicht = (ansicht or "").strip().lower()
    if ansicht and ansicht not in ANSICHTEN:
        raise ValueError(f"Unbekannte Ansicht: {ansicht} (erlaubt: {', '.join(ANSICHTEN)})")
    qj = projekte.modell_pfad(projekt_id, bereich_id, modell_id) / "quellen" / "quellen.json"
    daten = d.json_lesen(qj, [])
    treffer = None
    for q in daten:
        if q.get("datei") == datei:
            treffer = q
            if ansicht:
                q["ansicht"] = ansicht
            else:
                q.pop("ansicht", None)
    if treffer is None:
        raise FileNotFoundError(f"Quelle {datei} ist nicht eingetragen")
    d.json_schreiben(qj, daten)
    return treffer
