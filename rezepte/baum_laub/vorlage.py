"""Laubbaum mit Blattkarten (drei Stufen, Jungform, Zerstört) – Vorlage aus dem Rezeptbuch (Rezept „baum_laub“).

Aufruf (headless, nur CPU):
    blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]
Schreibt modell.glb, modell_lod1.glb, modell_lod2.glb, modell_jung*.glb und rezept_ergebnis.json; letzte Zeile der Ausgabe: ERGEBNIS {json}.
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
    "art": "birke",              # Grundart aus bausteine_baum.ARTEN (birke | kiefer | totholz)
    "name": "Laubbaum",          # Knotenname im GLB
    "ueberschreiben": {"hoehe": 12.0},   # z. B. hoehe, breite, kronenansatz, kronenform, budget …
    "budget": {"modell.glb": 6500, "modell_lod1.glb": 610, "modell_lod2.glb": 104},
}

import bausteine_baum as BB  # noqa: E402

aus, P = R.start(PARAMETER, leeren=False)
info = BB.liefern(P["art"], aus, P["ueberschreiben"], name=P["name"], log=lambda *_: None)
R.ergebnis(aus, P["budget"])
