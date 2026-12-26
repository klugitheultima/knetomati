# Schaltschrank / Verteilerkasten

Stehender Schalt- oder Verteilerkasten mit Tür, Dach mit Überstand, Lüftung, Kabelkanal, Warnschild und Alterung (Rost, Abplatzer, Dellen, Einschüsse auf Wunsch).

**Bausteine:** `schaltschrank`
**Dreiecke (Budget):** modell.glb ≤ 1 000

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Standard 484 Dreiecke, mit allen Schäden ≈ 920.
- Schäden über dellen, einschuesse, rost, abplatzer, laeufer – alles im selben Baustein.
