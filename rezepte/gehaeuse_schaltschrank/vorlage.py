"""Schaltschrank / Verteilerkasten – Vorlage aus dem Rezeptbuch (Rezept „gehaeuse_schaltschrank“).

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
    "breite": 0.75, "hoehe": 1.25, "tiefe": 0.4,
    "abnutzung": 0.5,            # 0 = neu, 1 = stark gealtert (Vertexfarbe)
    "tuer_winkel": 0.0,          # Grad, > 0 = Tür steht offen
    "kabelkanal": "+x",          # Seite des Kabelkanals oder None
    "budget": 1000,
}

aus, P = R.start(PARAMETER)
R.teil("schaltschrank", {k: P[k] for k in ("breite", "hoehe", "tiefe", "abnutzung", "tuer_winkel", "kabelkanal")},
       name="Schaltschrank")
R.ende(aus, {"modell.glb": P["budget"]})
