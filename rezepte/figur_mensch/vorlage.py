"""Figur (Mensch): Proportions-Gerüst mit Skelett – LÜCKE, kein Baustein – Vorlage aus dem Rezeptbuch (Rezept „figur_mensch“).

Aufruf (headless, nur CPU):
    blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]
Schreibt modell.glb und rezept_ergebnis.json; letzte Zeile der Ausgabe: ERGEBNIS {json}.
Parameter: siehe PARAMETER unten (eine JSON-Datei als 2. Argument überschreibt einzelne Werte).
Achsen wie überall: Meter, Y oben, vorne −Z, Ursprung am Boden.
"""
import os
import sys
from pathlib import Path


def _bausteine() -> Path:
    """Ordner der Bausteine: KNETOMATI_BAUSTEINE oder oberhalb dieser Datei suchen (Repo oder Skriptordner)."""
    kand = [Path(os.environ["KNETOMATI_BAUSTEINE"])] if os.environ.get("KNETOMATI_BAUSTEINE") else []
    for p in Path(__file__).resolve().parents:
        kand += [p / "werkzeuge" / "blender", p / "programm" / "werkzeuge" / "blender"]
    for k in kand:
        if (k / "bausteine.py").is_file():
            return k
    raise SystemExit("Bausteine nicht gefunden: KNETOMATI_BAUSTEINE=<programm>/werkzeuge/blender setzen")


sys.path.insert(0, str(_bausteine()))
import _rezept as R  # noqa: E402

# Es gibt (noch) keinen Figur-Baustein. Diese Vorlage baut nur ein Gerüst aus starren Segmenten an einem Skelett
# (ein geskinntes Netz, Gewicht 1,0 je Knochen) – als Startpunkt für Proportionen, Rig-Namen und Clips, nicht als
# fertige Figur. Siehe README.md: wie bisherige Figuren entstanden sind.
PARAMETER = {
    "groesse": 1.80,             # Körpergröße in m (Proportionen skalieren mit)
    "schulter_breite": 0.42,
    "budget": 3000,
}

import bpy  # noqa: E402
import bmesh  # noqa: E402

aus, P = R.start(PARAMETER)
s = P["groesse"] / 1.80
sb = P["schulter_breite"] * s / 2


def F(p):  # Dateiachsen (Y oben, vorne −Z) -> Blender (Z oben)
    return (p[0], -p[2], p[1])


# Knochen: name: (kopf, ende, eltern) in Dateiachsen; Namen wie gängige Rigs (.L/.R)
KN = {"root": ((0, 0, 0), (0, 0.2 * s, 0), None),
      "hips": ((0, 0.95 * s, 0), (0, 1.08 * s, 0), "root"),
      "spine": ((0, 1.08 * s, 0), (0, 1.30 * s, 0), "hips"),
      "chest": ((0, 1.30 * s, 0), (0, 1.48 * s, 0), "spine"),
      "neck": ((0, 1.48 * s, 0), (0, 1.58 * s, 0), "chest"),
      "head": ((0, 1.58 * s, 0), (0, 1.80 * s, 0), "neck")}
for k, x in (("L", sb), ("R", -sb)):
    KN[f"upper_arm.{k}"] = ((x, 1.44 * s, 0), (x, 1.14 * s, 0), "chest")
    KN[f"forearm.{k}"] = ((x, 1.14 * s, 0), (x, 0.88 * s, 0), f"upper_arm.{k}")
    KN[f"hand.{k}"] = ((x, 0.88 * s, 0), (x, 0.70 * s, 0), f"forearm.{k}")
    xb = x * 0.45
    KN[f"thigh.{k}"] = ((xb, 0.95 * s, 0), (xb, 0.52 * s, 0), "hips")
    KN[f"shin.{k}"] = ((xb, 0.52 * s, 0), (xb, 0.08 * s, 0), f"thigh.{k}")
    KN[f"foot.{k}"] = ((xb, 0.08 * s, 0), (xb, 0.03 * s, -0.20 * s), f"shin.{k}")

arm_d = bpy.data.armatures.new("FigurRig")
arm = bpy.data.objects.new("Figur", arm_d)
bpy.context.scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
for n, (h, t, p) in KN.items():
    b = arm_d.edit_bones.new(n)
    b.head, b.tail = F(h), F(t)
    if p:
        b.parent = arm_d.edit_bones[p]
bpy.ops.object.mode_set(mode="OBJECT")

# Segmente: Achtkant-Zylinder je Knochen (Rumpf/Kopf breiter); Material „Body“ (Platz zum Umfärben)
DICKE = {"hips": 0.17, "spine": 0.15, "chest": 0.19, "neck": 0.06, "head": 0.10, "upper_arm": 0.055,
         "forearm": 0.045, "hand": 0.04, "thigh": 0.08, "shin": 0.06, "foot": 0.05}
mat = bpy.data.materials.new("Body")
me = bpy.data.meshes.new("Figur_Mesh")
bm = bmesh.new()
gruppen = {}
for n, (h, t, p) in KN.items():
    r = DICKE.get(n.split(".")[0])
    if not r:
        continue
    import mathutils
    a, e = mathutils.Vector(F(h)), mathutils.Vector(F(t))
    achse = e - a
    erg = bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=r * s, radius2=r * s * 0.85,
                                depth=achse.length)
    bmesh.ops.rotate(bm, verts=erg["verts"], cent=(0, 0, 0), matrix=achse.to_track_quat("Z", "Y").to_matrix())
    bmesh.ops.translate(bm, verts=erg["verts"], vec=(a + e) / 2)
    gruppen[n] = [v for v in erg["verts"]]
bm.verts.index_update()
idx = {n: [v.index for v in vs] for n, vs in gruppen.items()}
bm.to_mesh(me)
bm.free()
me.materials.append(mat)
koerper = bpy.data.objects.new("Figur_Mesh", me)
bpy.context.scene.collection.objects.link(koerper)
for n, ids in idx.items():
    koerper.vertex_groups.new(name=n).add(ids, 1.0, "REPLACE")
koerper.parent = arm
koerper.modifiers.new("Armature", "ARMATURE").object = arm

for o in bpy.context.scene.objects:
    o.select_set(True)
bpy.ops.export_scene.gltf(filepath=os.path.join(aus, "modell.glb"), export_format="GLB", use_selection=True,
                          export_yup=True, export_extras=True, export_skins=True, export_animations=False)
R.ergebnis(aus, {"modell.glb": P["budget"]}, extra={"knochen": len(KN)})
