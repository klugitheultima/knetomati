# Strecken-Abschnitt mit Fahrbahn, Leitplanke und Betonwand

Gerader Abschnitt: Fahrbahnband mit Rand- und Mittellinie, Leitplanke auf der einen, Betonwand (New-Jersey-Profil mit Warnstreifen) auf der anderen Seite, optional Reifenstapel. Alle Teile sind Profilzüge entlang eines gemeinsamen Wegs.

**Bausteine:** `fahrbahnband`, `leitplanke`, `betonwand`, `reifenstapel`, `bordstein`, `profil_zug`
**Dreiecke (Budget):** modell.glb ≤ 9 000

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Weg als gerade (start, richtung, laenge), bogen (radius, winkel) oder punkte – für alle Teile denselben Weg nehmen.
- Reifenstapel sind der Dreiecktreiber (≈ 430 je Stapel); für lange Reihen fase=0 oder loch_radius=0.
- kollision_hoehe darf über der Optik liegen, damit hüpfende Fahrzeuge nicht darüberfliegen.
