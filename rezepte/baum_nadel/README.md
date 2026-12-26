# Nadelbaum mit Nadelschirmen

Nadelbaum (Kiefer-Typ) mit lichter Krone aus Nadelschirmen. Drei Stufen, Jungform und Zerstört-Fassung.

**Bausteine:** `bausteine_baum`
**Dreiecke (Budget):** modell.glb ≤ 6 500, modell_lod1.glb ≤ 610, modell_lod2.glb ≤ 104

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Man muss durch die Krone durchsehen können – lieber weniger, größere Schirme.
- Nadelkarten möglichst waagrecht (karten_neigung).
