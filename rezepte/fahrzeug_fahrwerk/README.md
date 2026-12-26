# Fahrwerk: Räder und Achsen

Vier Räder mit Nabe, Radmuttern und Radträger an zwei sichtbaren Achsen (Doppel-Querlenker, Federbein), vorne lenkbar. Als Bausatz für einen Rumpf aus KI oder Karosserie-Baukasten: die Räder schweben nicht neben dem Rumpf.

**Bausteine:** `rad`, `achse`, `leuchte`, `fuge`, `sticker_flaeche`
**Dreiecke (Budget):** modell.glb ≤ 9 000

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Fahrzeug-Vertrag: vorne −Z, rechts +X, oben +Y; Räder drehen um ihre lokale X-Achse, Ursprung = Nabe.
- detail=sparsam erlaubt mehr Segmente bei gleichem Budget (runder).
- traeger_d von rad und achse gleich wählen, sonst wandert die Trommel beim Lenken aus dem Rad.
- Freilauf beim Lenken mit dem MCP-Werkzeug freilauf_pruefen kontrollieren.
