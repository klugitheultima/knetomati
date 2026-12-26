"""Wagen-Fahrwerk: Untergestell, Drehgestelle, Radsätze, Kupplungen – Vorlage aus dem Rezeptbuch (Rezept „bahn_wagen_fahrwerk“).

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
    "kasten_laenge": 16.0,
    "drehzapfen_z": 5.25,        # Abstand Wagenmitte – Drehzapfen
    "achsabstand": 1.8,
    "rad_radius": 0.42,
    "budget": 14000,
}

aus, P = R.start(PARAMETER)
R.teil("untergestell", {"kasten_laenge": P["kasten_laenge"], "drehzapfen_z": P["drehzapfen_z"],
                        "kupplungen": True}, name="Untergestell")
for i, z in enumerate((-P["drehzapfen_z"], P["drehzapfen_z"]), 1):
    dg = R.teil("drehgestell", {"achsabstand": P["achsabstand"], "radius": P["rad_radius"]}, pos=(0.0, 0.0, z),
                name=f"Drehgestell_{i}")
    for k, punkt in sorted(dg["anker"].items()):
        if k.startswith("achse_"):
            R.teil("radsatz", {"radius": P["rad_radius"]}, pos=punkt, name=f"Radsatz_{i}_{k[-1]}")
R.ende(aus, {"modell.glb": P["budget"]})
