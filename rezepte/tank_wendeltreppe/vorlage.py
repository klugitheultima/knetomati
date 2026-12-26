"""Tank mit Wendeltreppe und Dachgeländer – Vorlage aus dem Rezeptbuch (Rezept „tank_wendeltreppe“).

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
    "radius": 4.0,               # Tankmantel
    "hoehe": 7.0,                # Mantelhöhe
    "treppe_start_grad": 150,    # wo die Treppe unten beginnt (0° = +X, 90° = vorne)
    "budget": 9000,
}

aus, P = R.start(PARAMETER)
r = P["radius"]
tank = R.teil("behaelter", {"radius": r, "hoehe": P["hoehe"], "dach": "kegel",
                            "stutzen": [{"winkel": 270, "hoehe": 0.8, "durchmesser": 0.4}]}, name="Tank")
info = tank["info"]
dach_rand = float(info["hoehe_dachrand"])          # Laufebene am Dachrand (Kragen mit Aufkantung)
# Wendeltreppe außen um den Mantel bis auf den Dachrand
wt = R.teil("wendeltreppe", {"radius_innen": r + 0.25, "radius_zylinder": r + 0.05, "hoehe_ende": dach_rand,
                             "winkel_start": P["treppe_start_grad"], "gelaender": "aussen"}, name="Wendeltreppe")
# Dachgeländer mit Lücke dort, wo die Treppe ankommt (info.dach_luecke_grad passt direkt in luecken)
R.teil("gelaender", {"pfad": "kreis", "radius": float(info["radius_dachrand"]) - 0.1, "hoehe_boden": dach_rand,
                     "luecken": [wt["info"]["dach_luecke_grad"]]}, name="Dachgelaender")
R.ende(aus, {"modell.glb": P["budget"]}, extra={"dach_rand_y": dach_rand})
