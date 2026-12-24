"""Baugruppe: mehrere Teil-GLBs zu EINER GLB zusammensetzen (je Teil ein benannter Knoten mit eigenem Mesh).

Aufruf: blender -b --python zusammenbauen.py -- <teile_json> <glb_aus> [oben=+Y] [wurzel=Modell] [ziel=godot]

teile_json ist eine Datei mit einer Liste (Reihenfolge egal, Eltern werden zuerst gebaut):
  {"name": "Tuer_links", "glb": "/pfad/teil.glb", "art": "ki|prozedural|abgetrennt",
   "position": [x, y, z], "drehung": [rx, ry, rz],        # Meter / Grad, Dateiachsen (oben laut `oben`)
   "eltern": "Rumpf" | null,                              # null = direkt unter der Wurzel
   "beweglich": {"art": "scharnier|schiene|drehen", "achse": [..], "punkt": [..], "grenzen": [a, b]} | null,
   "material": {"name": "SteelDark", "farbe": "#rrggbb", "metall": 0.8, "rauheit": 0.4, "umfaerbbar": "team"} | null,
   "kollision": "einfach" | "genau" | null}
  Teil-Art „anker“ braucht keine glb: ein leerer Knoten (Licht, Auspuff, Fahrerkamera …) an position/drehung,
  extras.knetomati = {teil, art: "anker", anker_art, eltern}. Godot: Node3D/Marker3D, Three.js: Object3D.

ziel: godot (Standard) – Kollision als Kindknoten mit Godot-Importsuffix (-convcolonly / -colonly);
      threejs – Suffixe bedeuten dort nichts, deshalb Kollision als leerer Knoten „<Teil>_Kollision“ mit Daten in den
      extras (einfach: Box mitte/groesse, genau: das Netz des Teils selbst); mitgebrachte Kollisionsnetze heißen
      „<Teil>_Kollision“ und tragen extras.knetomati.unsichtbar = true (das Spiel blendet sie aus).

Ergebnis-Hierarchie (Godot-tauglich, siehe planung/technik/baugruppen.md):
  <wurzel>                          (leerer Knoten, extras.knetomati.baugruppe)
    Rumpf                           (Mesh)
      Treppe                        (Mesh, eigene Lage/Drehung)
      Tuer_links_Gelenk             (leerer Knoten genau im Drehpunkt, ohne Drehung)
        Tuer_links                  (Mesh)
          Tuer_links_Kollision-convcolonly   (optional: Box, Godot macht daraus eine Kollisionsform)

Die Geometrie jeder Teil-GLB wird in ihrem eigenen Dateikoordinatensystem übernommen und dann mit
position/drehung platziert. Abgetrennte Teile und der KI-Rest liegen schon richtig (position 0, drehung 0).

Statt einer Liste darf teile_json auch ein Objekt sein: {"teile": [...], "optionen": {...}, "clips": [...]}.
  optionen.wurzel: false     – kein Wurzelknoten; Teile ohne Eltern liegen direkt in der Szene (Pfade wie „Body“,
                               „Turret/BarrelPivot“ relativ zur importierten Szene); die Baugruppen-Daten stehen dann
                               in den Szenen-extras.
  optionen.gelenke: "im_teil" – kein Hilfsknoten <Teil>_Gelenk: der Teilknoten selbst liegt im Drehpunkt (ungedreht,
                               Geometrie relativ dazu); Engines drehen den Teilknoten. Standard "eigener_knoten".
  optionen.kollision: false  – keine Kollisionsknoten (Projektregel, z. B. Fahrzeuge mit Simulationskollision).
  optionen.szene_extras: {…} – freie Daten in die Szenen-extras.
  Teil-Felder dazu: "extras": {…} (freie Knoten-extras neben „knetomati“), "ursprung": [x, y, z] (Knotenursprung in
  Dateiachsen; Geometrie wird relativ dazu gespeichert, der Knoten bleibt ungedreht).
  clips: [{"name": "Scan", "dauer": 4.0, "fps": 24,
           "spuren": [{"teil": "Mast", "achse": [0, 1, 0], "werte": [[0, 0.0], [1, 1.05], [3, -1.05], [4, 0.0]]}]}]
         Drehspuren (Zeit s, Winkel rad, lineare Zwischenwerte je Bild, Achse im Elternraum, Dateiachsen) -> glTF-Animation.
         Spur-Feld "absolut": true = Winkel ist die ganze lokale Drehung um die Achse (statt zusätzlich zur Grunddrehung).
  Teil-Feld "drehung_lokal": [x, y, z, w] (Quaternion, Dateiachsen) = absolute lokale Grunddrehung des Teilknotens
         relativ zu seinem Eltern-Knoten (z. B. Ruhepose eines Arms). Position/Drehpunkt bleiben Weltangaben; die lokale
         Lage wird daraus berechnet, die Geometrie (Weltlage) wird relativ zum gedrehten Knoten eingebacken.
         Im Modus gelenke = "im_teil" haben Kinder gedrehter Knoten ohne eigene Angabe die lokale Drehung 0.
"""
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _gemeinsam as g

GELENK = "_Gelenk"
KOLLISION_EINFACH = "_Kollision-convcolonly"
KOLLISION_GENAU = "_Kollision-colonly"
KOLLISION_THREEJS = "_Kollision"
ZIELE = ("godot", "threejs")


def _reihenfolge(teile: list[dict]) -> list[dict]:
    """Eltern vor Kindern (Fehler bei Kreisen oder unbekannten Eltern)."""
    namen = {t["name"] for t in teile}
    fertig, out = set(), []
    rest = list(teile)
    while rest:
        weiter = []
        for t in rest:
            e = t.get("eltern")
            if e and e not in namen:
                raise ValueError(f"Teil „{t['name']}“: Eltern „{e}“ gibt es nicht")
            if not e or e in fertig:
                out.append(t)
                fertig.add(t["name"])
            else:
                weiter.append(t)
        if len(weiter) == len(rest):
            raise ValueError("Kreis in der Eltern-Kette: " + ", ".join(t["name"] for t in weiter))
        rest = weiter
    return out


def _achsen_matrix(oben: str):
    """3x3: Dateiachsen -> Blender (Z oben). +Y: (x, y, z) -> (x, -z, y)."""
    import mathutils
    if oben == "+Z":
        return mathutils.Matrix.Identity(3)
    return mathutils.Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))


def _platzierung(teil: dict, oben: str):
    """4x4-Weltmatrix (Blender) aus position/drehung in Dateiachsen; Drehung Euler XYZ in Grad."""
    import mathutils
    c = _achsen_matrix(oben)
    rx, ry, rz = (math.radians(float(v)) for v in (teil.get("drehung") or (0, 0, 0)))
    r_datei = mathutils.Euler((rx, ry, rz), "XYZ").to_matrix()
    r_b = c @ r_datei @ c.transposed()
    p_b = c @ mathutils.Vector([float(v) for v in (teil.get("position") or (0, 0, 0))])
    return mathutils.Matrix.Translation(p_b) @ r_b.to_4x4()


_KOLLISION_RE = re.compile(r"[-_$](conv)?colonly(\.\d+)?$", re.I)
_ZAEHLER = [0]


def _temp_name() -> str:
    _ZAEHLER[0] += 1
    return f"__teil_import_{_ZAEHLER[0]}"


def _verbinden(objs):
    import bpy
    if len(objs) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        bpy.ops.object.join()
    return objs[0]


def _teil_laden(teil: dict, oben: str):
    """Teil-GLB importieren, alle sichtbaren Netze zu EINEM Objekt verbinden (Transformationen eingebacken).
    Mitgebrachte reine Kollisionsnetze (Name …-colonly/-convcolonly, z. B. von Bausteinen) bleiben getrennt.
    Rückgabe: (objekt, kollisionsobjekt|None, konvex: bool, mitgebrachte extras.knetomati)."""
    import bpy
    import mathutils
    vorher = set(bpy.data.objects)
    mats_vorher = set(bpy.data.materials)
    bpy.ops.import_scene.gltf(filepath=teil["glb"])
    neu = [o for o in bpy.data.objects if o not in vorher]
    kollision_ids = {id(o) for o in neu if o.type == "MESH" and _KOLLISION_RE.search(o.name)}
    konvex = all("convcolonly" in o.name.lower() for o in neu if id(o) in kollision_ids)
    mitgebracht = {}
    for o in neu:
        if o.type == "MESH" and id(o) not in kollision_ids and "knetomati" in o.keys():
            try:
                mitgebracht = {k: (v.to_dict() if hasattr(v, "to_dict") else (v.to_list() if hasattr(v, "to_list") else v))
                               for k, v in o["knetomati"].items()}
            except Exception:  # noqa: BLE001 – extras sind Beigabe
                mitgebracht = {}
            break
    for o in neu:   # sofort umbenennen, damit kein Importname einen späteren Teilnamen blockiert
        o.name = _temp_name()
        if o.data is not None and hasattr(o.data, "name"):
            o.data.name = o.name
    alle_netze = [o for o in neu if o.type == "MESH"]
    netze = [o for o in alle_netze if id(o) not in kollision_ids]
    kollision = [o for o in alle_netze if id(o) in kollision_ids]
    if not netze:
        raise RuntimeError(f"Teil „{teil['name']}“: die GLB enthält kein Netz ({teil['glb']})")
    if oben == "+Z":   # Import nimmt Y oben an; Z-oben-Datei zurückdrehen (wie szene_leeren_und_laden)
        rot = mathutils.Matrix.Rotation(-math.radians(90), 4, "X")
        for o in neu:
            if o.parent is None:
                o.matrix_world = rot @ o.matrix_world
        bpy.context.view_layer.update()
    for o in alle_netze:   # aus der importierten Hierarchie lösen, Lage behalten
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    bpy.context.view_layer.update()
    for o in neu:
        if o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)
    for o in alle_netze:   # gemeinsam genutzte Meshdaten vor dem Einbacken trennen
        if o.data.users > 1:
            o.data = o.data.copy()
    g.transformationen_anwenden(alle_netze)
    obj = _verbinden(netze)
    kol = _verbinden(kollision) if kollision else None
    if kol is not None:
        kol.data.materials.clear()
    return obj, kol, konvex, mitgebracht


def _materialien_zusammenlegen(obj) -> list[str]:
    """Gleichnamige Materialien (Import hängt .001 an) auf das zuerst geladene legen: ein Platz = ein Material."""
    import bpy
    gelegt = []
    for slot in obj.material_slots:
        m = slot.material
        if m is None:
            continue
        basis = re.sub(r"\.\d{3}$", "", m.name)
        if basis != m.name and basis in bpy.data.materials:
            slot.material = bpy.data.materials[basis]
            if basis not in gelegt:
                gelegt.append(basis)
    return gelegt


def _material_setzen(obj, spec: dict) -> str:
    """Ganzes Teil bekommt ein benanntes Material. Ein vorhandenes gleichen Namens wird wiederverwendet, wenn es
    schon ein Materialplatz ist (extras „knetomati“, z. B. aus der Materialzuordnung der KI-Form). Ein gleichnamiges
    Material ohne Platz-Daten (Standardfarbe eines Bausteins) bekommt die Werte aus `spec` – sonst gewänne die
    Bausteinfarbe gegen den Katalog (BG6: Ringösen wurden grau statt Roststahl)."""
    import bpy
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _farben as fb
    name = spec["name"]
    mat = bpy.data.materials.get(name)
    if mat is None or "knetomati" not in mat.keys():
        if mat is None:
            mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        lin = [float(x) for x in fb.srgb_zu_linear(fb.hex_zu_srgb(spec.get("farbe") or "#808080"))]
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
            bsdf.inputs["Metallic"].default_value = float(spec.get("metall", 0.0))
            bsdf.inputs["Roughness"].default_value = float(spec.get("rauheit", 0.8))
        kn = {"platz": name, "rolle": spec.get("rolle", "fest")}
        if spec.get("umfaerbbar"):
            kn["umfaerbbar"] = spec["umfaerbbar"]
            kn["blankofarbe"] = spec.get("farbe") or "#c8c8c8"
        mat["knetomati"] = kn
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.material_index = 0
    return name


def _ohne_none(d: dict) -> dict:
    """IDProperties kennen kein None: leere Felder weglassen (rekursiv)."""
    out = {}
    for k, v in d.items():
        if v is None:
            continue
        out[k] = _ohne_none(v) if isinstance(v, dict) else v
    return out


def _box_mesh(name: str, obj):
    """Achsparallele Box um die Netzdaten (lokale Koordinaten des Teils)."""
    import bpy
    vs = [v.co for v in obj.data.vertices]
    mn = [min(v[i] for v in vs) for i in range(3)]
    mx = [max(v[i] for v in vs) for i in range(3)]
    ecken = [(x, y, z) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
    flaechen = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(ecken, [], flaechen)
    me.update()
    return me


def _leer(name: str):
    import bpy
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "PLAIN_AXES"
    e.empty_display_size = 0.25
    bpy.context.scene.collection.objects.link(e)
    if e.name != name:
        raise RuntimeError(f"Knotenname doppelt: {name}")
    return e


def _an_eltern(kind, eltern, welt) -> None:
    """Kind unter Eltern hängen (None = direkt in die Szene), Weltlage `welt` behalten (Eltern-Inverse bleibt Identität)."""
    import bpy
    kind.parent = eltern
    if eltern is not None:
        kind.matrix_parent_inverse.identity()
    bpy.context.view_layer.update()
    kind.matrix_world = welt
    bpy.context.view_layer.update()


def _box_lokal(obj):
    """(mitte, groesse) der achsparallelen Box um die Netzdaten, lokale Blender-Koordinaten des Teils."""
    vs = [v.co for v in obj.data.vertices]
    mn = [min(v[i] for v in vs) for i in range(3)]
    mx = [max(v[i] for v in vs) for i in range(3)]
    return [(a + b) / 2 for a, b in zip(mn, mx)], [b - a for a, b in zip(mn, mx)]


def _drehung_lokal_matrix(q, oben: str):
    """Quaternion [x, y, z, w] in Dateiachsen -> 3x3-Drehung in Blender-Achsen."""
    import mathutils
    c = _achsen_matrix(oben)
    r = mathutils.Quaternion((float(q[3]), float(q[0]), float(q[1]), float(q[2]))).to_matrix()
    return c @ r @ c.transposed()


def _gedreht(obj) -> bool:
    """True, wenn der Knoten in der Welt eine Drehung hat (z. B. Ruhepose eines Eltern-Arms)."""
    import mathutils
    if obj is None:
        return False
    d = obj.matrix_world.to_3x3().normalized() - mathutils.Matrix.Identity(3)
    return any(abs(d[i][j]) > 1e-6 for i in range(3) for j in range(3))


def _lokal_setzen(obj, eltern, welt, drehung, ist_anker: bool) -> None:
    """Knoten unter `eltern` hängen: Ursprung = Lage aus `welt` (Weltmatrix ohne Grunddrehung), lokale Drehung genau
    `drehung` (3x3, Blender) bzw. keine. Die Netzdaten (bisher relativ zu `welt`) werden relativ zum neuen Knoten
    eingebacken, damit die Geometrie in der Welt liegen bleibt."""
    import bpy
    import mathutils
    p_welt = eltern.matrix_world.copy() if eltern is not None else mathutils.Matrix.Identity(4)
    t_lokal = p_welt.inverted() @ welt.to_translation()
    basis = mathutils.Matrix.Translation(t_lokal) @ (drehung or mathutils.Matrix.Identity(3)).to_4x4()
    if not ist_anker and obj.data is not None:
        obj.data.transform((p_welt @ basis).inverted() @ welt)
        obj.data.update()
    obj.parent = eltern
    obj.matrix_parent_inverse.identity()
    obj.matrix_basis = basis
    bpy.context.view_layer.update()


def _kollision_threejs(name: str, obj, art: str, oben: str) -> str:
    """Three.js: leerer Knoten <Teil>_Kollision mit den Kollisionsdaten in extras (kein sichtbares Netz)."""
    import mathutils
    kname = name + KOLLISION_THREEJS
    k = _leer(kname)
    if art == "einfach":
        mitte, groesse = _box_lokal(obj)
        _an_eltern(k, obj, obj.matrix_world @ mathutils.Matrix.Translation(mitte))
        k["knetomati"] = {"kollision_fuer": name, "form": "box",
                          "groesse": [round(v, 5) for v in g.dateiachsen(groesse, oben)]}
    else:
        _an_eltern(k, obj, obj.matrix_world.copy())
        k["knetomati"] = {"kollision_fuer": name, "form": "netz", "netz": name}
    return kname


def _dreiecke(obj) -> int:
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def _exportieren(pfad: str, oben: str, animationen: bool = False) -> None:
    """Alle Objekte (Netze UND leere Knoten) mit extras exportieren; mit Clips als glTF-Animationen (NLA-Spuren)."""
    import bpy
    bpy.ops.object.select_all(action="DESELECT")
    for o in bpy.context.scene.objects:
        o.select_set(True)
    kw = dict(filepath=pfad, export_format="GLB", use_selection=True, export_yup=(oben == "+Y"), export_apply=False)
    eig = bpy.ops.export_scene.gltf.get_rna_type().properties
    if "export_animations" in eig:
        kw["export_animations"] = bool(animationen)
    if animationen:
        for k, v in (("export_animation_mode", "NLA_TRACKS"), ("export_merge_animation", "NLA_TRACK"),
                     ("export_force_sampling", True), ("export_optimize_animation_size", False),
                     ("export_anim_slide_to_zero", False), ("export_current_frame", False)):
            if k in eig:
                kw[k] = v
    if "export_normals" in eig:
        kw["export_normals"] = True
    if "export_vertex_color" in eig:
        kw["export_vertex_color"] = "ACTIVE"
    if "export_extras" in eig:
        kw["export_extras"] = True
    bpy.ops.export_scene.gltf(**kw)


def _winkel(werte, t: float) -> float:
    """Linear zwischen den Stützstellen [[t, winkel], …] (sortiert); außerhalb: erster/letzter Wert."""
    if t <= werte[0][0]:
        return float(werte[0][1])
    for (t0, w0), (t1, w1) in zip(werte, werte[1:]):
        if t <= t1:
            f = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
            return float(w0) + f * (float(w1) - float(w0))
    return float(werte[-1][1])


def _clips_anlegen(clips: list[dict], knoten: dict, oben: str) -> list[dict]:
    """Je Clip und Teil eine Action mit Quaternion-Schlüsseln je Bild, als NLA-Spur mit dem Clipnamen abgelegt
    (der Export legt gleichnamige Spuren zu einer glTF-Animation zusammen). Ruhelage bleibt unverändert."""
    import bpy
    import mathutils
    c = _achsen_matrix(oben)
    bericht = []
    sc = bpy.context.scene
    for clip in clips:
        name = str(clip["name"])
        fps = int(clip.get("fps") or 24)
        dauer = float(clip["dauer"])
        sc.render.fps = fps
        bilder = max(1, int(round(dauer * fps)))
        teile = []
        for sp in clip.get("spuren") or []:
            obj = knoten.get(sp["teil"])
            if obj is None:
                raise ValueError(f"Clip „{name}“: Teil „{sp['teil']}“ gibt es nicht")
            werte = sorted(([float(t), float(w)] for t, w in sp["werte"]), key=lambda x: x[0])
            achse_b = (c @ mathutils.Vector([float(v) for v in sp["achse"]])).normalized()
            obj.rotation_mode = "QUATERNION"
            q0 = obj.rotation_quaternion.copy()
            q_basis = mathutils.Quaternion() if sp.get("absolut") else q0   # absolut: Winkel = ganze lokale Drehung
            ad = obj.animation_data_create()
            act = bpy.data.actions.new(f"{name}__{obj.name}")
            ad.action = act
            for f in range(bilder + 1):
                obj.rotation_quaternion = mathutils.Quaternion(achse_b, _winkel(werte, f / fps)) @ q_basis
                obj.keyframe_insert("rotation_quaternion", frame=f)
            ad.action = None
            spur = ad.nla_tracks.new()
            spur.name = name
            spur.strips.new(name, 0, act)
            spur.mute = True   # Ruhelage beim Export = Grundstellung, nicht Bild 0 aller Spuren zusammen
            obj.rotation_quaternion = q0
            teile.append(obj.name)
        bericht.append({"name": name, "dauer": dauer, "fps": fps, "teile": teile})
    sc.frame_start, sc.frame_end = 0, max([int(round(float(k["dauer"]) * int(k.get("fps") or 24))) for k in clips] or [1])
    sc.frame_set(0)
    return bericht


def main():
    import bpy
    a = g.argumente()
    with open(a[0], encoding="utf-8") as f:
        roh = json.load(f)
    optionen = dict(roh.get("optionen") or {}) if isinstance(roh, dict) else {}
    clips = list(roh.get("clips") or []) if isinstance(roh, dict) else []
    teile = roh.get("teile") if isinstance(roh, dict) else roh
    aus = a[1]
    oben = a[2] if len(a) > 2 and a[2] else "+Y"
    wurzel_name = a[3] if len(a) > 3 and a[3] else "Modell"
    ziel = a[4] if len(a) > 4 and a[4] else "godot"
    if ziel not in ZIELE:
        raise ValueError(f"Unbekanntes Ziel: {ziel} (erlaubt: {', '.join(ZIELE)})")
    if oben not in ("+Y", "+Z"):
        raise ValueError(f"Nicht unterstützte Oben-Achse: {oben}")
    if not teile:
        raise ValueError("Keine Teile angegeben")
    namen = [t["name"] for t in teile]
    if len(set(namen)) != len(namen):
        raise ValueError("Teilenamen sind nicht eindeutig: " + ", ".join(sorted({n for n in namen if namen.count(n) > 1})))

    mit_wurzel = optionen.get("wurzel", True) is not False
    im_teil = optionen.get("gelenke", "eigener_knoten") == "im_teil"
    mit_kollision = optionen.get("kollision", True) is not False
    bpy.ops.wm.read_factory_settings(use_empty=True)
    wurzel = _leer(wurzel_name) if mit_wurzel else None
    knoten = {}            # Teilname -> Mesh-Objekt
    bericht = []
    zusammengelegt: list[str] = []
    c = _achsen_matrix(oben)
    import mathutils
    sichtbar = []          # Mesh-Objekte (ohne Anker)
    for teil in _reihenfolge(teile):
        name = teil["name"]
        ist_anker = teil.get("art") == "anker"
        mat_name = None
        if ist_anker:   # leerer Knoten, keine Geometrie
            obj, kol_mit, kol_konvex, mitgebracht = _leer(name), None, False, {}
            obj.empty_display_type = "ARROWS"
            obj.empty_display_size = 0.1
        else:
            obj, kol_mit, kol_konvex, mitgebracht = _teil_laden(teil, oben)
            for m in _materialien_zusammenlegen(obj):
                if m not in zusammengelegt:
                    zusammengelegt.append(m)
            if teil.get("material"):
                mat_name = _material_setzen(obj, teil["material"])
            obj.name = name
            obj.data.name = name
            if obj.name != name:
                raise RuntimeError(f"Knotenname doppelt: {name}")
            sichtbar.append(obj)
        welt = _platzierung(teil, oben)
        eltern_obj = knoten[teil["eltern"]] if teil.get("eltern") else wurzel
        bew = teil.get("beweglich")
        gelenk = None
        ursprung = teil.get("ursprung")
        if ursprung is None and bew and im_teil:
            ursprung = bew.get("punkt")
        if ursprung is not None and not ist_anker:
            # Knotenursprung setzen: Geometrie relativ dazu einbacken, Knoten ungedreht im Ursprung
            p_b = c @ mathutils.Vector([float(v) for v in ursprung])
            obj.data.transform(mathutils.Matrix.Translation(-p_b) @ welt)
            obj.data.update()
            welt = mathutils.Matrix.Translation(p_b)
        dl = teil.get("drehung_lokal")
        drehung_l = _drehung_lokal_matrix(dl, oben) if dl is not None else None
        if bew and not im_teil:
            gelenk = _leer(name + GELENK)
            punkt_b = c @ mathutils.Vector([float(v) for v in bew.get("punkt") or (0, 0, 0)])
            _an_eltern(gelenk, eltern_obj, mathutils.Matrix.Translation(punkt_b))
            gelenk["knetomati"] = _ohne_none({"gelenk_fuer": name, "art": bew.get("art"),
                                              "achse": [float(v) for v in bew.get("achse") or (0, 1, 0)],
                                              "punkt": [float(v) for v in bew.get("punkt") or (0, 0, 0)],
                                              "grenzen": [float(v) for v in bew["grenzen"]] if bew.get("grenzen") else None})
            ziel_eltern = gelenk
        else:
            ziel_eltern = eltern_obj
        if drehung_l is not None or (im_teil and _gedreht(ziel_eltern)):
            # Grunddrehung (absolut, lokal) bzw. Kind eines gedrehten Knotens: lokale Lage ausrechnen
            _lokal_setzen(obj, ziel_eltern, welt, drehung_l, ist_anker)
        else:
            _an_eltern(obj, ziel_eltern, welt)
        kn = {"teil": name, "art": teil.get("art", "ki"), "material": mat_name,
              "umfaerbbar": bool(teil.get("umfaerbbar") or (teil.get("material") or {}).get("umfaerbbar")),
              "eltern": teil.get("eltern"), "kollision": teil.get("kollision")}
        if bew:
            kn["beweglich"] = _ohne_none({"art": bew.get("art"), "achse": [float(v) for v in bew.get("achse") or (0, 1, 0)],
                                          "punkt": [float(v) for v in bew.get("punkt") or (0, 0, 0)],
                                          "grenzen": [float(v) for v in bew["grenzen"]] if bew.get("grenzen") else None,
                                          "gelenk": gelenk.name if gelenk else name})
        if teil.get("baustein"):
            kn["baustein"] = teil["baustein"]
        if dl is not None:
            kn["drehung_lokal"] = [float(v) for v in dl]
        if ist_anker:
            kn.pop("material", None)
            kn.pop("kollision", None)
            kn.pop("umfaerbbar", None)
            if teil.get("anker_art"):
                kn["anker_art"] = teil["anker_art"]
        for k in ("rad", "fahrzeug"):   # Fahrzeugdaten (Raddurchmesser, Lage …) unverändert durchreichen
            if isinstance(teil.get(k), dict):
                kn[k] = teil[k]
        for k in ("anker", "anker_richtung", "parameter"):   # Beigaben der Bausteine (lokale Teilkoordinaten)
            if mitgebracht.get(k) is not None:
                kn[k] = mitgebracht[k]
        obj["knetomati"] = _ohne_none(kn)
        for k, v in (teil.get("extras") or {}).items():   # freie Knoten-extras (z. B. Daten für das Spiel)
            if k != "knetomati" and v is not None:
                obj[k] = _ohne_none(v) if isinstance(v, dict) else v
        if not mit_kollision:
            if kol_mit is not None:   # mitgebrachte Kollisionsform verwerfen
                bpy.data.objects.remove(kol_mit, do_unlink=True)
            kol_mit = None
            if teil.get("kollision"):
                kn_k = dict(obj["knetomati"].to_dict())
                kn_k.pop("kollision", None)
                obj["knetomati"] = kn_k
        kollision_knoten = None
        if kol_mit is not None:   # mitgebrachte Kollisionsform (z. B. Treppenrampe) hat Vorrang
            if ziel == "threejs":
                kname = name + KOLLISION_THREEJS
            else:
                kname = name + (KOLLISION_EINFACH if kol_konvex else KOLLISION_GENAU)
            kol_mit.name = kname
            kol_mit.data.name = kname
            if kol_mit.name != kname:
                raise RuntimeError(f"Knotenname doppelt: {kname}")
            _an_eltern(kol_mit, obj, obj.matrix_world.copy())
            kol_mit["knetomati"] = {"kollision_fuer": name, "form": "mitgebracht"}
            if ziel == "threejs":
                kol_mit["knetomati"] = {"kollision_fuer": name, "form": "mitgebracht", "konvex": bool(kol_konvex),
                                        "unsichtbar": True}
            kollision_knoten = kname
        elif ist_anker:
            pass
        elif not mit_kollision:
            pass
        elif ziel == "threejs" and teil.get("kollision") in ("einfach", "genau"):
            kollision_knoten = _kollision_threejs(name, obj, teil["kollision"], oben)
        elif teil.get("kollision") in ("einfach", "genau"):
            if teil["kollision"] == "einfach":
                kname = name + KOLLISION_EINFACH
                daten = _box_mesh(kname, obj)
            else:
                kname = name + KOLLISION_GENAU
                daten = obj.data   # gleiches Mesh, in der GLB nur einmal gespeichert
            k = bpy.data.objects.new(kname, daten)
            bpy.context.scene.collection.objects.link(k)
            if k.name != kname:
                raise RuntimeError(f"Knotenname doppelt: {kname}")
            _an_eltern(k, obj, obj.matrix_world.copy())
            k["knetomati"] = {"kollision_fuer": name, "form": teil["kollision"]}
            kollision_knoten = k.name
        verbunden = None
        if teil.get("verbinden") and not ist_anker and eltern_obj is not None and eltern_obj.type == "MESH":
            # Geometrie ins Eltern-Netz übernehmen (kein eigener Knoten); gleichnamige Materialien legt join zusammen
            n_tri = _dreiecke(obj)
            for k in list(obj.children):
                bpy.data.objects.remove(k, do_unlink=True)
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            eltern_obj.select_set(True)
            bpy.context.view_layer.objects.active = eltern_obj
            bpy.ops.object.join()
            sichtbar.remove(obj)
            verbunden = eltern_obj.name
            bericht.append({"name": name, "art": teil.get("art", "ki"), "dreiecke": n_tri, "eltern": teil.get("eltern"),
                            "gelenk": None, "kollision": None, "material": mat_name, "verbunden": verbunden,
                            "materialien": []})
            continue
        knoten[name] = obj
        bericht.append({"name": name, "art": teil.get("art", "ki"), "dreiecke": 0 if ist_anker else _dreiecke(obj),
                        "eltern": teil.get("eltern"), "gelenk": gelenk.name if gelenk else None,
                        "kollision": kollision_knoten, "material": mat_name,
                        "materialien": [] if ist_anker else [s.material.name for s in obj.material_slots if s.material]})
    daten_wurzel = {"baugruppe": True, "teile": [t["name"] for t in bericht], "oben": oben, "schema": 1, "ziel": ziel}
    if not mit_wurzel:
        daten_wurzel["wurzel"] = False
    if im_teil:
        daten_wurzel["gelenke"] = "im_teil"
    if wurzel is not None:
        wurzel["knetomati"] = daten_wurzel
    else:
        bpy.context.scene["knetomati"] = daten_wurzel
    for k, v in (optionen.get("szene_extras") or {}).items():
        if k != "knetomati" and v is not None:
            bpy.context.scene[k] = v
    clip_bericht = _clips_anlegen(clips, knoten, oben) if clips else []

    bpy.context.view_layer.update()
    os.makedirs(os.path.dirname(os.path.abspath(aus)), exist_ok=True)
    _exportieren(aus, oben, animationen=bool(clips))
    if not sichtbar:
        raise ValueError("Die Baugruppe hat kein sichtbares Teil (nur Anker)")
    ausd = g.ausdehnung(sichtbar)
    g.ergebnis({"datei": aus, "teile": bericht, "dreiecke": sum(t["dreiecke"] for t in bericht),
                "masse_m": [round(v, 5) for v in g.dateiachsen(ausd, oben)],
                "materialien": sorted({m for t in bericht for m in t["materialien"]}),
                "materialien_zusammengelegt": zusammengelegt, "wurzel": wurzel.name if wurzel else None, "oben": oben,
                "ziel": ziel, "clips": clip_bericht,
                "surfaces": sum(len({s.material.name if s.material else "" for s in o.material_slots}) or 1 for o in sichtbar)})


try:
    main()
except Exception as e:
    g.fehler_beenden(e)
