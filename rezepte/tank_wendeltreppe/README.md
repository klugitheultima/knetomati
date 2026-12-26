# Tank mit Wendeltreppe und Dachgeländer

Stehender Behälter (Mantel mit Versteifungsbändern, Kragen, Kegeldach) mit Wendeltreppe außen bis auf den Dachrand und umlaufendem Dachgeländer mit Lücke am Treppenaustritt.

**Bausteine:** `behaelter`, `wendeltreppe`, `gelaender`
**Dreiecke (Budget):** modell.glb ≤ 9 000

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Die Treppenhöhe kommt aus behaelter.info.hoehe_dachrand, der Geländerradius aus radius_dachrand.
- wendeltreppe.info.dach_luecke_grad direkt in gelaender.luecken einsetzen – dann passt der Austritt.
- Läuft die Treppe über 360°, prüft der Baustein die Kopffreiheit (Fehler unter 2,1 m).
