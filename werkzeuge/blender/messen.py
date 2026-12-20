"""Misst eine GLB: Dreiecke, Eckpunkte, Maße (Dateiachsen), Materialien.
Aufruf: blender -b --python messen.py -- <glb> [oben=+Y]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _gemeinsam as g


def main():
    a = g.argumente()
    glb = a[0]
    oben = a[1] if len(a) > 1 else "+Y"
    objs = g.szene_leeren_und_laden(glb)
    mn, mx = g.bbox(objs)
    ausd = g.ausdehnung(objs)
    # Der glTF-Import rechnet jede Datei von Y-oben nach Blender-Z-oben um. Zurück in Dateiachsen:
    # x_f = X, y_f = Z, z_f = -Y (gilt unabhängig vom Export-Profil).
    dmn = [mn[0], mn[2], -mx[1]]
    dmx = [mx[0], mx[2], -mn[1]]
    dausd = [ausd[0], ausd[2], ausd[1]]
    hoehe = dausd[1] if oben == "+Y" else dausd[2]
    g.ergebnis({
        "dreiecke": g.dreiecke(objs),
        "vertices": g.eckpunkte(objs),
        "masse_m": [round(v, 5) for v in dausd],
        "hoehe_m": round(hoehe, 5),
        "bbox_min": [round(v, 5) for v in dmn],
        "bbox_max": [round(v, 5) for v in dmx],
        "materialien": g.materialien(),
        "farbattribute": [c.name for o in objs for c in o.data.color_attributes],
    })


try:
    main()
except Exception as e:
    g.fehler_beenden(e)
