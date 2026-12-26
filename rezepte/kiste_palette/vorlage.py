"""Kiste, Palette, Gitterbox oder Sackpalette – Vorlage aus dem Rezeptbuch (Rezept „kiste_palette“).

Aufruf (headless, nur CPU):
    blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]
Schreibt modell.glb, modell_lod1.glb (+ modell_zerstoert.glb) und rezept_ergebnis.json; letzte Zeile der Ausgabe: ERGEBNIS {json}.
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
    "art": "kiste",              # kiste | palette | gitterbox | sackpalette
    "parameter": {},             # Bausteinparameter (Maße, abnutzung 0..1, seed, griffe …)
    "zerstoert": True,           # nur kiste: Zerstört-Fassung als eigene Datei modell_zerstoert.glb
    "budget": {"modell.glb": 1500, "modell_lod1.glb": 250, "modell_zerstoert.glb": 1500},
}

aus, P = R.start(PARAMETER)
art, par = P["art"], dict(P["parameter"])
name = art.capitalize()
R.teil(art, par, name=name)
R.ende(aus, P["budget"], datei="modell.glb")
R.leeren()
R.teil(art, dict(par, fern=True), name=name)     # Fernstufe: gleiche Außenkontur, wenige Dreiecke
R.ende(aus, P["budget"], datei="modell_lod1.glb")
if art == "kiste" and P["zerstoert"]:
    R.leeren()
    R.teil(art, dict(par, zustand="zerstoert"), name=name + "_zerstoert")
    R.ende(aus, P["budget"], datei="modell_zerstoert.glb")
