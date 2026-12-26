# Kiste, Palette, Gitterbox oder Sackpalette

Eine Familie aus Ladungsträgern mit gleicher Machart (harte Kanten, Alterung über Vertexfarbe, gleiche Materialplätze). Baut die Nahstufe, eine Fernstufe mit gleicher Außenkontur und bei Kisten eine Zerstört-Fassung.

**Bausteine:** `kiste`, `palette`, `gitterbox`, `sackpalette`
**Dreiecke (Budget):** modell.glb ≤ 1 500, modell_lod1.glb ≤ 250, modell_zerstoert.glb ≤ 1 500

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Standardwerte: Kiste 512 Dreiecke (fern 66), Palette 382 (fern 114), Gitterbox 1 192 (fern 164), Sackpalette ≈ 1 040.
- Verschiedene seed-Werte geben Varianten derselben Kiste.
- Im Projekt kommt die Zerstört-Fassung meist als versteckter Geschwisterknoten <name>_zerstoert ins Modell; die Vorlage schreibt sie der Einfachheit halber als eigene Datei.
