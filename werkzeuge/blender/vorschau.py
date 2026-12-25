"""Rendert Vorschaubilder (EEVEE, headless). Aufruf: blender -b --python vorschau.py -- <glb> <ziel_prefix> [winkel,winkel,…]
Dateien: <ziel_prefix>_<i>.png. Gerendert wird der Standardzustand: Knoten mit KHR_node_visibility visible=false
(Zustandsknoten) und Kennzeichen-Knoten nach dem Regelsatz des Projekts bleiben weg."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _gemeinsam as g


def _linear(hexfarbe: str):
    h = hexfarbe.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c]
    return (*c, 1.0)


def _kennzeichen_verborgen(objs, glb: str) -> list:
    """Objekte, die nach dem Regelsatz des Projekts (core/dienste/kennzeichen.py) nur in einem eigenen Zustand
    sichtbar sind (die glTF-extras stehen nach dem Import als Eigenschaften am Objekt), samt Kindern."""
    import re
    import bpy
    try:
        sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")))
        from core.dienste import kennzeichen
        regeln = kennzeichen.regeln(glb)
    except Exception:  # noqa: BLE001
        return []
    if not regeln:
        return []
    weg = set()
    for o in bpy.context.scene.objects:
        knoten = {"name": re.sub(r"\.\d{3}$", "", o.name), "extras": {k: o[k] for k in o.keys() if not k.startswith("_")}}
        try:
            if kennzeichen.verborgen(knoten, regeln):
                weg.add(o)
                weg.update(o.children_recursive)
        except Exception:  # noqa: BLE001
            continue
    return [o for o in objs if o in weg]


def _nur_sichtbare(glb: str, tmp: str) -> str:
    """Pfad einer Kopie ohne die per KHR_node_visibility ausgeblendeten Knoten (Zustandsknoten wie Wracks,
    ``<name>_beschaedigt`` oder ``_aktiv``) – Blenders glTF-Import kennt die Erweiterung nicht und zeigte sonst alle
    Zustände übereinander. Animationen fallen weg: der Import stellte das Modell sonst in die Pose des ersten Clips
    (Vorschau = Ruhestellung; Stellungen zeigt ``zustand_vorschau`` über eine posierte Kopie). Ohne ausgeblendete
    Knoten und ohne Clips bleibt es bei der Datei selbst."""
    try:
        import copy
        import _glb_bau as gb
        j, b = gb.lesen(glb)
        k = gb.ohne_ausgeblendete(j)
        if k is None and j.get("animations"):
            k = copy.deepcopy(j)
        if k is not None:
            k.pop("animations", None)
    except Exception:  # noqa: BLE001 – im Zweifel die Datei wie bisher
        return glb
    if k is None:
        return glb
    return str(gb.schreiben(os.path.join(tmp, "sichtbar.glb"), k, b))


def main():
    import shutil
    import tempfile
    a = g.argumente()
    tmp = tempfile.mkdtemp(prefix="vorschau_")
    try:
        _rendern(a, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _rendern(a, tmp):
    import bpy
    import mathutils
    glb, prefix = a[0], a[1]
    winkel = [float(w) for w in a[2].split(",")] if len(a) > 2 and a[2] else [30, 150]
    px = int(a[3]) if len(a) > 3 else 768
    oben = a[4] if len(a) > 4 else "+Y"
    # Nur der Standardzustand: ausgeblendete Knoten (KHR_node_visibility visible=false) kommen nicht ins Bild
    objs = g.szene_leeren_und_laden(_nur_sichtbare(glb, tmp), oben)
    # Reine Kollisionsknoten einer Baugruppe (Godot-Suffix -colonly/-convcolonly) nicht rendern
    kollision = [o for o in objs if o.name.lower().split(".")[0].endswith(("-colonly", "-convcolonly", "_colonly", "_convcolonly"))]
    for o in kollision:
        o.hide_render = True
    objs = [o for o in objs if o not in kollision] or objs
    # Zustandsknoten nach Kennzeichen (Wrack, Gerüst, Betriebsfahne …) gehören nicht ins Ruhebild
    verborgen = _kennzeichen_verborgen(objs, glb)
    for o in verborgen:
        o.hide_render = True
    objs = [o for o in objs if o not in verborgen] or objs
    mn, mx = g.bbox(objs)
    mn, mx = mathutils.Vector(mn), mathutils.Vector(mx)
    ctr = (mn + mx) / 2
    r = max((mx - mn).length, 1e-6)
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    if os.environ.get("KNETOMATI_VORSCHAU_ENGINE", "").lower() == "cycles":   # ohne GPU (z. B. wenn sie belegt ist)
        sc.render.engine = "CYCLES"
        sc.cycles.device = "CPU"
        sc.cycles.samples = int(os.environ.get("KNETOMATI_VORSCHAU_SAMPLES", "32"))
    sc.render.resolution_x = sc.render.resolution_y = px
    # Dunkler Violett-Grau-Verlauf (um #15121f), passend zur dunklen Oberfläche
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes["Background"]
    bg.inputs[1].default_value = 1.0
    tk = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    rampe = nt.nodes.new("ShaderNodeValToRGB")
    rampe.color_ramp.elements[0].position = 0.0
    rampe.color_ramp.elements[0].color = _linear("#0d0b15")   # unten dunkler
    rampe.color_ramp.elements[1].position = 1.0
    rampe.color_ramp.elements[1].color = _linear("#241f33")   # oben etwas heller
    nt.links.new(tk.outputs["Window"], sep.inputs[0])
    nt.links.new(sep.outputs["Y"], rampe.inputs[0])
    nt.links.new(rampe.outputs[0], bg.inputs[0])
    cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    L = bpy.data.objects.new("l", bpy.data.lights.new("l", "SUN"))
    sc.collection.objects.link(L)
    L.data.energy = 3
    L.rotation_euler = (0.8, 0.2, 0.6)
    # Rim-Licht von hinten/seitlich (kühles Violett), damit dunkle Modelle Kontur behalten
    R = bpy.data.objects.new("rim", bpy.data.lights.new("rim", "SUN"))
    sc.collection.objects.link(R)
    R.data.energy = 4
    R.data.color = (0.75, 0.7, 1.0)
    R.rotation_euler = (math.radians(65), 0, math.radians(200))
    F = bpy.data.objects.new("fuell", bpy.data.lights.new("fuell", "SUN"))
    sc.collection.objects.link(F)
    F.data.energy = 1.2
    F.rotation_euler = (math.radians(70), 0, math.radians(-120))
    dateien = []
    for i, ang in enumerate(winkel):
        t = math.radians(ang)
        cam.location = ctr + mathutils.Vector((math.sin(t) * r * 1.3, -math.cos(t) * r * 1.3, r * 0.5))
        cam.rotation_euler = (ctr - cam.location).to_track_quat("-Z", "Y").to_euler()
        pfad = f"{prefix}_{i}.png"
        sc.render.filepath = pfad
        bpy.ops.render.render(write_still=True)
        dateien.append(pfad)
    g.ergebnis({"dateien": dateien, "dreiecke": g.dreiecke(objs),
                "masse_m": [round(v, 5) for v in g.dateiachsen(g.ausdehnung(objs))]})


try:
    main()
except Exception as e:
    g.fehler_beenden(e)
