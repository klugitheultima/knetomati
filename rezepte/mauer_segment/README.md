# Mauer- bzw. Wallsegment (modular)

Gerades Mauerstück entlang X mit geböschtem Fuß, Abdeckung, Zinnen, Mittelstütze, Leuchte, Streifen und Lisenen. Stoßflächen bei ±laenge/2 – Segmente reihen sich nahtlos.

**Bausteine:** `mauerfeld`
**Dreiecke (Budget):** modell.glb ≤ 2 500

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Für lange Mauern dasselbe Segment im Spiel wiederholen, nicht ein langes Modell bauen.
- Außenseite ist Datei −Z.
