"""Fahrzeug-Wrack (Karosserie als Loft) – Vorlage aus dem Rezeptbuch (Rezept „fahrzeug_wrack“).

Aufruf (headless, nur CPU):
    blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]
Schreibt modell.glb, modell_lod1.glb und rezept_ergebnis.json; letzte Zeile der Ausgabe: ERGEBNIS {json}.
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
    "plan": {"laenge": 4.2, "breite": 1.82, "hoehe": 1.55},   # alles Weitere: bausteine_karosserie.STANDARD_PLAN
    "patina": False,             # True: Vertex-Patina wie im Programm (braucht core/ aus dem Programmordner)
    "budget": {"modell.glb": 6500, "modell_lod1.glb": 980},
}

import bausteine_karosserie as BK  # noqa: E402

aus, P = R.start(PARAMETER, leeren=False)
try:
    import PIL  # noqa: F401  – Lacktextur backen braucht Pillow (App-Python); Blenders Python hat es meist nicht
    BK.liefern(P["plan"], aus, patina_anwenden=P["patina"], log=lambda *_: None)
    hinweis = "mit Lacktextur"
except ImportError:
    for lod, datei in ((0, "modell.glb"), (1, "modell_lod1.glb")):
        BK.glb_schreiben(os.path.join(aus, datei), BK.bauen(P["plan"], lod))
    hinweis = "ohne Lacktextur (Pillow fehlt) – für die Textur mit dem App-Python starten: python vorlage.py <ordner>"
R.ergebnis(aus, P["budget"], extra={"hinweis": hinweis})
