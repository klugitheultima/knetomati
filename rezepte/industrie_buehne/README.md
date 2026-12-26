# Stahlbühne mit Treppe

Begehbare Stahlbühne: Gitterrost-Podest mit Geländer an drei Seiten, gerade Treppe vorne, optional Leiter hinten. Alle Maße normgerecht (Stufenhöhe ≤ 0,20 m, Handlauf 1,0/1,1 m), Kollisionsformen auf Wunsch (-colonly, teil(..., kollision=True)).

**Bausteine:** `podest`, `treppe_gerade`, `leiter`, `gelaender`
**Dreiecke (Budget):** modell.glb ≤ 3 000

## So benutzt du es

1. `vorlage.py` in deinen Skriptordner kopieren (oder direkt starten).
2. Werte oben in `PARAMETER` anpassen – oder eine JSON-Datei mit einzelnen Werten mitgeben.
3. Bauen: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
4. Die letzte Zeile `ERGEBNIS {…}` zeigt Dreiecke je Datei und ob das Budget passt.

## Tipps

- Treppe zuerst an den Ursprung bauen, dann über ihre Anker (oben_kante) an die Podestkante schieben – nie Lagen von Hand ausrechnen.
- Geländer offen lassen, wo eine Treppe oder Leiter ankommt (podest.gelaender als Liste der Seiten).
- Kollisionsformen sind in den Vorlagen aus; mit kollision=True kommen sie als <Name>-colonly dazu (Godot: StaticBody3D).
