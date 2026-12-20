"""Debug-Fassung einer GLB mit Materialplätzen: jedes Material bekommt eine Kontrastfarbe (umfärbbare Plätze Magenta).
Aufruf: blender -b --python materialien_debug.py -- <glb_ein> <glb_aus> [oben=+Y]
Danach z. B. mit vorschau.py rendern. Ergebnis: {"legende": {Materialname: "#rrggbb"}}"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _farben as fb
import _gemeinsam as g

PALETTE = ["#e6194b", "#3cb44b", "#ffe119", "#4363d8", "#f58231", "#42d4f4", "#bfef45", "#911eb4", "#9a6324", "#ffffff"]


def main():
    import bpy
    a = g.argumente()
    ein, aus = a[0], a[1]
    oben = a[2] if len(a) > 2 else "+Y"
    g.szene_leeren_und_laden(ein, oben)
    legende = {}
    for i, m in enumerate(bpy.data.materials):
        kn = m.get("knetomati")
        farbe = "#ff00ff" if (kn and kn.get("umfaerbbar")) else PALETTE[i % len(PALETTE)]
        lin = fb.srgb_zu_linear(fb.hex_zu_srgb(farbe))
        bsdf = m.node_tree.nodes.get("Principled BSDF") if m.node_tree else None
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
            bsdf.inputs["Metallic"].default_value = 0.0
            bsdf.inputs["Roughness"].default_value = 0.7
            bsdf.inputs["Emission Strength"].default_value = 0.0
        legende[m.name] = farbe
    for o in g.netze():   # Vertexfarben weg, sonst färben sie den Debugton um
        while len(o.data.color_attributes):
            o.data.color_attributes.remove(o.data.color_attributes[0])
    g.exportieren(aus, oben)
    g.ergebnis({"legende": legende, "datei": aus})


try:
    main()
except Exception as e:
    g.fehler_beenden(e)
