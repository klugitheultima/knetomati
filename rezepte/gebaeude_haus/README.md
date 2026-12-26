# Kleines Haus mit Satteldach

Haus aus EINEM Plan: Wände mit Öffnungen (Tür, Fenster), Satteldach mit Ziegeldeckung, Innenraum mit Decke und Boden, Alterung. Schreibt Nah- und Fernstufe und die Grundriss-Beilage (Wände, Öffnungen, Räume) für die Prüfung in der App.

**Bausteine:** `bausteine_gebaeude`, `bausteine_gebaeude_dach`, `fassade`
**Dreiecke (Budget):** modell.glb ≤ 15 000, modell_lod1.glb ≤ 4 000

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Öffnungen mit lichten Maßen angeben; die Werte gehen unverändert in die Grundriss-Beilage.
- Prüfen: MCP grundriss_pruefen (Wege, Türen, Treppen) und die Rückseiten-Probe.
- Gewachsenes Dach (dach.organisch, sparren, schornstein) und Fensterläden sind Zusätze im selben Plan.
