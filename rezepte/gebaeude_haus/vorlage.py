"""Kleines Haus mit Satteldach, Tür und Fenstern – Vorlage aus dem Rezeptbuch (Rezept „gebaeude_haus“).

Aufruf (headless, nur CPU):
    blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]
Schreibt modell.glb, modell_lod1.glb, beilagen/grundriss.json und rezept_ergebnis.json; letzte Zeile der Ausgabe: ERGEBNIS {json}.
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
    "plan": {
        "name": "Haus",
        "breite": 7.0, "tiefe": 6.0,                     # Außenmaß der Wände; Wände heißen vorn, rechts, hinten, links
        "oberflaeche": "putz",                           # putz | ziegel | klinker | bretter | wellblech
        "dach": {"form": "sattel", "neigung": 35.0, "deckung": "ziegel"},
        "oeffnungen": [
            {"art": "tuer", "wand": "vorn", "abstand": 3.5, "breite": 1.0, "fluegel": 1},
            {"art": "fenster", "wand": "vorn", "abstand": 1.5},
            {"art": "fenster", "wand": "vorn", "abstand": 5.5},
            {"art": "fenster", "wand": "rechts", "abstand": 3.0},
            {"art": "fenster", "wand": "hinten", "abstand": 3.5, "breite": 1.4},
        ],
        "abnutzung": "gebraucht",                        # neu | gebraucht | alt | 0..1
    },
    "budget": {"modell.glb": 15000, "modell_lod1.glb": 4000},
}

import bausteine_gebaeude as BG  # noqa: E402

aus, P = R.start(PARAMETER, leeren=False)
info = BG.liefern(P["plan"], aus, log=lambda *_: None)     # schreibt auch beilagen/grundriss.json
R.ergebnis(aus, P["budget"], extra={"dach_neigung_grad": info.get("dach_neigung_grad")})
