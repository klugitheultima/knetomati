"""Fahrwerk: Räder und Achsen für einen Fahrzeugrumpf – Vorlage aus dem Rezeptbuch (Rezept „fahrzeug_fahrwerk“).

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
    "rad_durchmesser": 0.9,      # festes Datum der Fahrphysik
    "rad_breite": 0.3,
    "spur": 1.8,                 # Radmitte zu Radmitte (X)
    "radstand": 3.2,             # Vorderachse zu Hinterachse (Z)
    "profil": "stollen",         # glatt | strasse | stollen
    "vorne_lenkbar": True,
    "budget": 9000,
}

aus, P = R.start(PARAMETER)
r = P["rad_durchmesser"] / 2
traeger = round(min(0.4 * P["rad_durchmesser"], 0.5), 3)
for name, z, lenk in (("Achse_V", -P["radstand"] / 2, P["vorne_lenkbar"]), ("Achse_H", P["radstand"] / 2, False)):
    R.teil("achse", {"spur": P["spur"], "rad_breite": P["rad_breite"], "traeger_d": traeger, "lenkbar": lenk},
           pos=(0.0, r, z), name=name)
    for seite, x in (("links", -P["spur"] / 2), ("rechts", P["spur"] / 2)):
        R.teil("rad", {"durchmesser": P["rad_durchmesser"], "breite": P["rad_breite"], "profil": P["profil"],
                       "seite": seite, "detail": "sparsam", "segmente": 24, "traeger_d": traeger,
                       "nabe_d": 0.25 * P["rad_durchmesser"], "radmuttern": 5},
               pos=(x, r, z), name=f"Rad_{name[-1]}{seite[0].upper()}")
R.ende(aus, {"modell.glb": P["budget"]})
