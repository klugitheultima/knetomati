# Figur (Mensch) – Lücke: kein Baustein

Für Figuren gibt es noch KEINEN Baustein. Die Vorlage baut nur ein Proportions-Gerüst: Skelett mit 18 Knochen (gängige Namen, .L/.R) und starre Segmente als ein geskinntes Netz. Startpunkt für Rig-Namen, Maße und Clips – keine fertige Figur.

**Bausteine:** keine (Lücke)
**Dreiecke (Budget):** modell.glb ≤ 3 000

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Weg A – Figur aus einem vorhandenen Bestand (GLB mit Rig): Nur die Netze bearbeiten und mit core/dienste/glb_skin.py zurückschreiben; Skelett, Bindematrizen und Animationen bleiben byte-gleich (rig_vergleich prüft das).
- Weg B – Roboter/Maschinenwesen: starre Segmente je Knochen, ein geskinntes Netz mit Gewicht 1,0 je Knochen; zum Prüfen eine starre Fassung (Segmente als eigene Netze an den Knochen) für bewegung_pruefen.
- Weg C – organische Figur: Form über die Bild-KI kneten, dann in Blender riggen (Gewichte übertragen, höchstens 4 Einflüsse je Punkt).
- Neue Kleidung/Ausrüstung: Gewichte vom Körper übertragen (nächste Fläche), starre Teile am Ankerknochen.
