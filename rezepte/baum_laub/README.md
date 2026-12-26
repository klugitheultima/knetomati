# Laubbaum mit Blattkarten

Laubbaum aus Skelett (Stamm, Äste, Zweige) und gekreuzten Blattkarten mit Blattmaske. Drei Detailstufen, Jungform und Zerstört-Fassung (umgeknickt) als versteckter Knoten.

**Bausteine:** `bausteine_baum`
**Dreiecke (Budget):** modell.glb ≤ 6 500, modell_lod1.glb ≤ 610, modell_lod2.glb ≤ 104

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Die Laubdichte stellt der Baustein selbst ein, bis das Budget erreicht ist.
- Beurteilen in der 3D-Ansicht der App (dunkler Hintergrund) und aus Augenhöhe – nicht nur von außen.
- Eine neue Baumart ist eine Kopie einer Art mit anderen Parametern.
