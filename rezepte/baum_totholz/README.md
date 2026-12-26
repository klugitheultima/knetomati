# Totholz / abgestorbener Baum

Abgestorbener, kahler Baum mit Rindentextur, Bruchenden und drei Stufen; Zerstört-Fassung mit gezackter Bruchkante.

**Bausteine:** `bausteine_baum`
**Dreiecke (Budget):** modell.glb ≤ 2 000, modell_lod1.glb ≤ 400, modell_lod2.glb ≤ 150

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Ohne Laub: das Budget geht ganz in Äste – Feinzweige fallen als erstes weg, wenn es knapp wird.
