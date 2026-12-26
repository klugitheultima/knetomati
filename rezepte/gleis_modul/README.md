# Gleis-Modul (gerade oder Bogen)

Gleis-Modul mit Schienen, Schwellen (Beton oder Holz) und Schotterbett, gerade oder als Bogen. Anschlüsse A/B als Knoten; gerade Module lassen sich im Spiel biegen und passen bündig an Bogenmodule.

**Bausteine:** `gleis`, `gleis_schiene`, `gleis_schwelle`, `schotterbett`, `gleisjoch`, `weiche`
**Dreiecke (Budget):** modell.glb ≤ 12 000

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Ursprung auf Schienenoberkante in Gleismitte, A bei z = +L/2, B bei −L/2.
- Für Weichen den Baustein weiche nehmen (links, rechts, Y) – mit Zungen-Clips.
