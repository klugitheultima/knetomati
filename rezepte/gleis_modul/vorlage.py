"""Gleis-Modul (gerade oder Bogen) – Vorlage aus dem Rezeptbuch (Rezept „gleis_modul“).

Aufruf (headless, nur CPU):
    blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]
Schreibt modell.glb und rezept_ergebnis.json; letzte Zeile der Ausgabe: ERGEBNIS {json}.
Parameter: siehe PARAMETER unten (eine JSON-Datei als 2. Argument überschreibt einzelne Werte).
Achsen wie überall: Meter, Y oben, vorne −Z, Ursprung am Boden.
"""
import os
import sys
from pathlib import Path


def _bausteine() -> Path:
    """Ordner der Bausteine: KNETOMATI_BAUSTEINE oder oberhalb dieser Datei suchen (Repo oder Skriptordner)."""
    kand = [Path(os.environ["KNETOMATI_BAUSTEINE"])] if os.environ.get("KNETOMATI_BAUSTEINE") else []
    for p in Path(__file__).resolve().parents:
        kand += [p / "werkzeuge" / "blender", p / "programm" / "werkzeuge" / "blender"]
    for k in kand:
        if (k / "bausteine.py").is_file():
            return k
    raise SystemExit("Bausteine nicht gefunden: KNETOMATI_BAUSTEINE=<programm>/werkzeuge/blender setzen")


sys.path.insert(0, str(_bausteine()))
import _rezept as R  # noqa: E402

PARAMETER = {
    "laenge": 25.0,              # Weglänge des Moduls (Anschluss A bei z = +L/2, B bei −L/2)
    "radius": 0.0,               # 0 = gerade, sonst Bogenradius in m
    "seite": "links",            # Bogenrichtung
    "schwelle_art": "beton",     # beton | holz
    "schotter": True,
    "budget": 12000,
}

aus, P = R.start(PARAMETER)
R.teil("gleis", {k: P[k] for k in ("laenge", "radius", "seite", "schwelle_art", "schotter")}, name="Gleis")
R.ende(aus, {"modell.glb": P["budget"]})
