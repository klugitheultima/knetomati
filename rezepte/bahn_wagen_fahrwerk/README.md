# Wagen-Fahrwerk: Untergestell, Drehgestelle, Radsätze

Fahrwerk eines Schienenfahrzeugs: Untergestell mit Langträgern, Fischbauch und Mittelpufferkupplungen, zwei Drehgestelle an den Drehzapfen und je zwei Radsätze an den Achsankern. Alle Wagen einer Reihe stehen so gleich auf dem Gleis und kuppeln gleich.

**Bausteine:** `untergestell`, `drehgestell`, `radsatz`, `mittelpufferkupplung`
**Dreiecke (Budget):** modell.glb ≤ 14 000

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Radsätze nicht von Hand setzen, sondern an die Anker achse_1 … des Drehgestells.
- Schienenoberkante liegt bei y = 0 – passt zum Gleis-Modul.
- Wagenkasten (KI oder eigener Bau) obendrauf auf boden_oben.
