# Fahrzeug-Wrack (Karosserie als Loft)

Pkw-Karosserie aus einem Plan (Seitenriss, Draufsicht, Kabine) als Loft, mit Fahrwerk, Scheiben, Leuchten und Innenraum; Nah- und Fernstufe mit demselben Knoten und gleicher Bodenlage. Mit dem App-Python zusätzlich Lacktextur und Wrack-Patina.

**Bausteine:** `bausteine_karosserie`
**Dreiecke (Budget):** modell.glb ≤ 6 500, modell_lod1.glb ≤ 980

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- In Blender fehlt Pillow – dann ohne Lacktextur. Für die fertige Fassung die Vorlage mit dem App-Python starten (python vorlage.py <ordner>).
- Den Seitenriss nach einem Referenzfoto von der Seite abnehmen (Punkte [z, y], vorne −Z).
