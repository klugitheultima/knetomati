"""Mauer- bzw. Wallsegment (modular) – Vorlage aus dem Rezeptbuch (Rezept „mauer_segment“).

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
    "laenge": 8.0,               # entlang X, Stoßflächen bei ±laenge/2 – Segmente reihen sich nahtlos
    "hoehe_wand": 4.4,
    "staerke": 1.2,
    "zinnen": 2,                 # 0 = glatte Krone
    "leuchte": True,
    "budget": 2500,
}

aus, P = R.start(PARAMETER)
R.teil("mauerfeld", {k: P[k] for k in ("laenge", "hoehe_wand", "staerke", "zinnen", "leuchte")}, name="Mauer")
R.ende(aus, {"modell.glb": P["budget"]})
