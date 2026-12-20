"""Dreht bei Breite+Tiefe ggf. um 90° (Hochachse), skaliert nach Maßen aus dem Auftrag (gleichmäßig, bei genauen Maßen je Achse um höchstens 10 % abweichend), Ursprung unten mittig.
Aufruf: blender -b --python anpassen.py -- <glb_ein> <glb_aus> <masse_json> [oben=+Y] [einheit=m]
masse: [{was: hoehe|laenge|breite|tiefe|grundriss, wert, wert2, einheit, art: genau|hoechstens|mindestens|bereich}]"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _gemeinsam as g


def main():
    a = g.argumente()
    ein, aus = a[0], a[1]
    masse = json.loads(a[2]) if len(a) > 2 and a[2] else []
    oben = a[3] if len(a) > 3 else "+Y"
    einheit = a[4] if len(a) > 4 else "m"
    if oben not in ("+Y", "+Z"):
        raise ValueError(f"Nicht unterstützte Oben-Achse: {oben}")
    objs = g.szene_leeren_und_laden(ein)
    g.transformationen_anwenden(objs)
    import bpy, math, mathutils
    gedreht = False
    if g.braucht_drehung(masse, g.ausdehnung(objs)):
        # Längere Modellachse passt nicht zur längeren Soll-Achse: 90° um die Hochachse (Blender Z = Datei-Y)
        rot = mathutils.Matrix.Rotation(math.radians(90), 4, "Z")
        for o in objs:
            if o.parent is None:
                o.matrix_world = rot @ o.matrix_world
        bpy.context.view_layer.update()
        g.transformationen_anwenden(objs)
        gedreht = True
    ausd0 = g.ausdehnung(objs)
    f = g.faktor_bereich(masse, ausd0, einheit)
    af = g.achsen_faktoren(masse, ausd0, einheit)
    s = af["gleichmaessig"]
    fx, fy, fz = af["faktoren"]
    # Skalieren um den Ursprung (Achsen einzeln, höchstens 10 % vom gleichmäßigen Faktor weg), dann Ursprung unten mittig
    for o in objs:
        o.scale = (o.scale[0] * fx, o.scale[1] * fy, o.scale[2] * fz)
    g.transformationen_anwenden(objs)
    mn, mx = g.bbox(objs)
    dx, dy, dz = -(mn[0] + mx[0]) / 2, -(mn[1] + mx[1]) / 2, -mn[2]
    for o in objs:
        o.location = (o.location[0] + dx, o.location[1] + dy, o.location[2] + dz)
    g.transformationen_anwenden(objs)
    g.exportieren(aus, oben)
    ausd = g.ausdehnung(objs)
    geprueft = g.bereich_geprueft(masse, ausd, einheit)
    g.ergebnis({"faktor": round(s, 6), "konflikt": f["konflikt"],
                "achsenfaktoren": [round(v, 6) for v in g.dateiachsen((fx, fy, fz), oben)],
                "achsen_einzeln": af["einzeln"], "verzerrt": af["verzerrt"], "hinweise": af["hinweise"],
                "masse_m": [round(v, 5) for v in g.dateiachsen(ausd, oben)],
                "hoehe_m": round(ausd[2], 5), "dreiecke": g.dreiecke(objs),
                "masse_pruefung": geprueft, "alle_ok": all(p["ok"] for p in geprueft),
                "ursprung": "unten_mittig", "gedreht_90": gedreht, "oben": oben, "datei": aus})


try:
    main()
except Exception as e:
    g.fehler_beenden(e)
