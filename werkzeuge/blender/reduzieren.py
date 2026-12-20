"""Reduziert auf ein Dreiecksziel (Decimate-Kollaps, Vertexfarben bleiben), danach Normalen nach Kantenwinkel (35°).
Aufruf: blender -b --python reduzieren.py -- <glb_ein> <glb_aus> <ziel_dreiecke> [oben=+Y]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _gemeinsam as g


WINKEL_HART = 35.0   # Kanten ab diesem Winkel bleiben hart, flachere Übergänge werden glatt


def main():
    import bpy
    a = g.argumente()
    ein, aus, ziel = a[0], a[1], int(a[2])
    oben = a[3] if len(a) > 3 else "+Y"
    objs = g.szene_leeren_und_laden(ein, oben)
    g.transformationen_anwenden(objs)
    vorher = g.dreiecke(objs)
    ausd_vorher = g.ausdehnung(objs)
    # Aufgetrennte Eckpunkte (glTF-Nähte) verschweißen, sonst kann Decimate kaum Kanten zusammenfassen
    import bmesh
    for o in objs:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        bm.to_mesh(o.data)
        bm.free()
    runden = 0
    while g.dreiecke(objs) > ziel and runden < 4:
        ist = g.dreiecke(objs)
        verhaeltnis = min(0.999, ziel / ist * (0.98 if runden else 1.0))
        for o in objs:
            bpy.context.view_layer.objects.active = o
            m = o.modifiers.new("Reduzieren", "DECIMATE")
            m.decimate_type = "COLLAPSE"
            m.ratio = max(verhaeltnis, 0.0005)
            m.use_collapse_triangulate = True
            bpy.ops.object.modifier_apply(modifier=m.name)
        runden += 1
    nachher = g.dreiecke(objs)
    glaetten = g.normalen_nach_kantenwinkel(objs, WINKEL_HART)
    g.exportieren(aus, oben)
    ausd = g.ausdehnung(objs)
    g.ergebnis({"dreiecke_vorher": vorher, "dreiecke": nachher, "ziel": ziel, "runden": runden, "normalen": glaetten, "winkel_hart": WINKEL_HART,
                "masse_m": [round(v, 5) for v in g.dateiachsen(ausd, oben)],
                "abweichung_masse": round(max(abs(ausd[i] - ausd_vorher[i]) for i in range(3)), 6),
                "datei": aus})


try:
    main()
except Exception as e:
    g.fehler_beenden(e)
