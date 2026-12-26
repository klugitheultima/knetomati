"""Stahlbühne mit Treppe – Vorlage aus dem Rezeptbuch (Rezept „industrie_buehne“).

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
    "buehne_breite": 3.0,        # X
    "buehne_tiefe": 2.0,         # Z
    "hoehe": 3.0,                # Oberkante Gitterrost
    "treppe_breite": 0.8,
    "leiter_hinten": True,       # zweiter Fluchtweg: Leiter an der Rückseite
    "budget": 3000,
}

aus, P = R.start(PARAMETER)
b, t, h = P["buehne_breite"], P["buehne_tiefe"], P["hoehe"]
# Podest: Ursprung Bodenmitte; vorne (−Z) bleibt das Geländer offen – dort kommt die Treppe an
podest = R.teil("podest", {"form": "rechteck", "breite": b, "tiefe": t, "hoehe": h,
                           "gelaender": ["hinten", "links", "rechts"]}, name="Buehne")
# Treppe: Lauf steigt nach −Z; um 180° gedreht steigt sie nach +Z auf die Bühne zu
treppe = R.teil("treppe_gerade", {"hoehe": h, "breite": P["treppe_breite"], "gelaender": "beide"},
                drehung=180, name="Treppe")
ziel = podest["anker"]["kante_vorne"]
oben = treppe["anker"]["oben_kante"]
R.verschieben(treppe, [ziel[0] - oben[0], 0.0, ziel[2] - oben[2]])
if P["leiter_hinten"]:
    # Leiter: steht wandabstand vor der Wand (+Z); um 180° gedreht an der Hinterkante
    R.teil("leiter", {"hoehe": h, "wandabstand": 0.2}, pos=(b / 4, 0.0, t / 2), drehung=180, name="Leiter")
R.ende(aus, {"modell.glb": P["budget"]}, extra={"anker": {"treppe_unten": treppe["anker"]["unten_antritt"]}})
