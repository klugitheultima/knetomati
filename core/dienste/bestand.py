"""Bestand: vorhandene GLB im Spielordner finden (nur lesen) und übernehmen (kopieren)."""
from __future__ import annotations

from pathlib import Path

from core.dienste import _datei as d
from core.dienste import glb, projekte, versionen


def scannen(projekt_id: str) -> list[dict]:
    v = projekte.spiel_verbindung(projekt_id)       # Spiel-Session: der Spielordner wird nie gelesen
    ordner = v["spielordner"] if v["art"] == "ordner" else ""
    if not ordner or not Path(ordner).is_dir():
        return []
    out = []
    for p in sorted(Path(ordner).rglob("*.glb")):
        if p.is_file():
            out.append({"pfad": str(p), "groesse": p.stat().st_size})
    return out


def uebernehmen(projekt_id: str, bereich_id: str, pfad) -> dict:
    quelle = Path(pfad)
    if not quelle.is_file():
        raise FileNotFoundError(f"Datei nicht gefunden: {quelle}")
    if not (projekte.projekt_pfad(projekt_id) / "bereiche" / bereich_id).is_dir():
        projekte.bereich_anlegen(projekt_id, bereich_id)
    mid = projekte.modell_anlegen(projekt_id, bereich_id, quelle.stem)
    md = projekte.modell_pfad(projekt_id, bereich_id, mid)
    v0 = md / "versionen" / "v0"
    (v0 / "vorschau").mkdir(parents=True)
    ziel = d.kopieren(quelle, v0 / "modell.glb")
    try:
        gi = glb.info(ziel)
    except ValueError:
        gi = {"dreiecke": None, "masse": None, "materialien": []}
    versionen.manifest_schreiben(v0, {
        "modell": mid, "version": 0, "quelle": "fremd", "erstellt": d.jetzt(),
        "eingaben": [], "parameter": {}, "dreiecke": gi["dreiecke"], "masse_m": gi["masse"],
        "materialien": gi["materialien"],
        "lizenz": {"art": "unbekannt", "hinweise": [f"Bestand aus {quelle}"]},
        "dateien": {"modell.glb": d.sha256_datei(ziel)}, "status": "uebernommen"})
    projekte.modell_speichern(projekt_id, bereich_id, mid, {"status": "uebernommen", "masse": gi["masse"] or []})
    return {"modell": mid, "bereich": bereich_id, "version": 0, "pfad": str(ziel)}
