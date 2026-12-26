"""Strecken-Abschnitt mit Leitplanke, Betonwand und Reifenstapel – Vorlage aus dem Rezeptbuch (Rezept „strecke_abschnitt“).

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
    "laenge": 30.0,              # gerader Abschnitt entlang +X
    "fahrbahn_breite": 8.0,
    "reifen": True,              # Reifenstapel vor der Betonwand (Dreiecktreiber: ~430 je Stapel)
    "budget": 9000,
}

aus, P = R.start(PARAMETER)
L, B2 = P["laenge"], P["fahrbahn_breite"] / 2
weg = {"pfad": "gerade", "start": [0.0, 0.0, 0.0], "richtung": 0.0, "laenge": L}
R.teil("fahrbahnband", dict(weg, breite=P["fahrbahn_breite"], mittellinie=True), name="Fahrbahn")
# Richtung 0° = +X; links in Laufrichtung ist vorne (−Z), rechts hinten (+Z)
R.teil("leitplanke", dict(weg, start=[0.0, 0.0, -(B2 + 0.6)]), name="Leitplanke")
R.teil("betonwand", dict(weg, start=[0.0, 0.0, B2 + 1.5]), name="Betonwand")
if P["reifen"]:
    R.teil("reifenstapel", dict(weg, start=[0.0, 0.0, B2 + 0.7], laenge=min(L, 10.0), fase=0.0),
           name="Reifenstapel")
R.ende(aus, {"modell.glb": P["budget"]})
