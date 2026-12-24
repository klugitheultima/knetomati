"""Baugruppen: Teile aus einer (KI-)Form entfernen oder als eigene GLB abtrennen, Schnittlöcher schließen.
Aufruf: blender -b --python teile_trennen.py -- <glb_ein> <ziel_ordner> <regeln.json> [oben=+Y]

regeln.json: {"regeln": [ {art, aktion, name, …}, … ], "optionen": {…}}  (Regel-Felder: siehe _trennen.py und
planung/technik/teile_trennen.md). Die Regeln laufen nacheinander auf dem jeweils verbliebenen Rest.

Ergebnis: ziel_ordner/rest.glb + ziel_ordner/<name>.glb je abgetrenntem Teil, ERGEBNIS {rest, teile, regeln, warnungen}.
Vertexfarben und Materialien bleiben erhalten; Füllflächen bekommen Farbe/Material der Nachbarschaft.
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import _farben as fb
import _gemeinsam as g
import _trennen as tr

WINKEL_HART = 35.0          # wie reduzieren.py: Normalen nach Kantenwinkel
EBEN_GRENZE = 0.04          # Planarität, bis zu der ein Loch als ebenes Vieleck trianguliert wird
GEWOELBT_GRENZE = 0.25      # gewölbter, aber in der Projektion einfacher Rand: auch als Vieleck, sonst Fächer


# ----------------------------------------------------------------------------
# bmesh-Hilfen
# ----------------------------------------------------------------------------
def _flaechen_daten(bm, oben):
    """Flächenmitten (Datei-Koordinaten), Flächeninhalte, Dreieckszahl je Fläche."""
    n = len(bm.faces)
    C = np.zeros((n, 3))
    A = np.zeros(n)
    T = np.zeros(n)
    for i, f in enumerate(bm.faces):
        C[i] = f.calc_center_median()
        A[i] = f.calc_area()
        T[i] = len(f.verts) - 2
    return tr.zu_datei(C, oben), A, T


def _bbox_datei(bm, oben):
    if not len(bm.verts):
        return [0.0] * 3, [0.0] * 3
    V = tr.zu_datei(np.array([v.co[:] for v in bm.verts]), oben)
    return V.min(0).tolist(), V.max(0).tolist()


def _farb_schichten(bm):
    ls = [bm.loops.layers.color[k] for k in bm.loops.layers.color.keys()]
    ls += [bm.loops.layers.float_color[k] for k in bm.loops.layers.float_color.keys()]
    uvs = [bm.loops.layers.uv[k] for k in bm.loops.layers.uv.keys()]
    vs = [bm.verts.layers.color[k] for k in bm.verts.layers.color.keys()]
    vs += [bm.verts.layers.float_color[k] for k in bm.verts.layers.float_color.keys()]
    return ls, uvs, vs


def _flaechen_farben(bm, mat_farben):
    """Mittlere Farbe je Fläche als Lab (Vertexfarbe, sonst Grundfarbe des Materials). None ohne beides.
    bmesh liefert Byte-Farben als sRGB, Float-Farben und Materialfarben linear."""
    n = len(bm.faces)
    byte_l = [bm.loops.layers.color[k] for k in bm.loops.layers.color.keys()]
    float_l = [bm.loops.layers.float_color[k] for k in bm.loops.layers.float_color.keys()]
    byte_v = [bm.verts.layers.color[k] for k in bm.verts.layers.color.keys()]
    float_v = [bm.verts.layers.float_color[k] for k in bm.verts.layers.float_color.keys()]
    out = np.zeros((n, 3))
    if byte_l or float_l:
        s = (byte_l or float_l)[0]
        for i, f in enumerate(bm.faces):
            out[i] = np.mean([l[s][:3] for l in f.loops], axis=0)
        return fb.srgb_zu_lab(out) if byte_l else fb.linear_zu_lab(out)
    if byte_v or float_v:
        s = (byte_v or float_v)[0]
        for i, f in enumerate(bm.faces):
            out[i] = np.mean([v[s][:3] for v in f.verts], axis=0)
        return fb.srgb_zu_lab(out) if byte_v else fb.linear_zu_lab(out)
    if not mat_farben:
        return None
    for i, f in enumerate(bm.faces):
        out[i] = mat_farben[f.material_index] if f.material_index < len(mat_farben) else (0.5, 0.5, 0.5)
    return fb.linear_zu_lab(out)


def _schnitt(bm, ebenen_datei, oben, tol):
    """Netz an den Ebenen der Regel aufschneiden, aber nur Flächen nahe am Bereich (alle anderen Ebenen
    mindestens teilweise innen), damit z. B. eine Türkontur nicht das ganze Auto zerschneidet."""
    import bmesh
    from mathutils import Vector
    E = []
    for e in ebenen_datei:
        n = np.asarray(e["normale"], float)
        n = n / np.linalg.norm(n)
        E.append((tr.zu_blender(np.asarray(e["punkt"], float), oben), tr.zu_blender(n, oben)))
    neu = 0
    for i, (p, n) in enumerate(E):
        andere = [E[j] for j in range(len(E)) if j != i]
        faces = []
        for f in bm.faces:
            V = np.array([v.co[:] for v in f.verts])
            d = (V - p) @ n
            if d.min() >= -tol or d.max() <= tol:
                continue   # liegt ganz auf einer Seite: nichts zu schneiden
            if all(((V - q) @ m).max() >= -tol for q, m in andere):
                faces.append(f)
        if not faces:
            continue
        verts = list({v for f in faces for v in f.verts})
        edges = list({e for f in faces for e in f.edges})
        r = bmesh.ops.bisect_plane(bm, geom=verts + edges + faces, dist=tol * 0.1, plane_co=Vector(p), plane_no=Vector(n))
        neu += len([x for x in r["geom_cut"] if isinstance(x, bmesh.types.BMVert)])
    return neu


def _nachbar_attribute(bm, neue_faces):
    """Füllflächen: Farbe/UV je Ecke = Mittel der alten Ecken desselben Eckpunkts, Material = häufigstes der Nachbarn."""
    ls, uvs, vs = _farb_schichten(bm)
    neu = set(neue_faces)
    mittel = {}
    for f in neue_faces:
        for l in f.loops:
            v = l.vert
            if v in mittel:
                continue
            alt = [x for x in v.link_loops if x.face not in neu]
            if alt:
                mittel[v] = ([np.mean([x[s][:] for x in alt], axis=0) for s in ls],
                             [np.mean([x[s].uv[:] for x in alt], axis=0) for s in uvs])
    # Eckpunkte ohne alte Ecken (Fächermitte, eingezogene Taschen): Mittel der Nachbarpunkte mit Werten
    for _ in range(3):
        for f in neue_faces:
            for v in f.verts:
                if v in mittel:
                    continue
                nb = [mittel[e.other_vert(v)] for e in v.link_edges if e.other_vert(v) in mittel]
                if nb:
                    mittel[v] = ([np.mean([x[0][k] for x in nb], axis=0) for k in range(len(ls))],
                                 [np.mean([x[1][k] for x in nb], axis=0) for k in range(len(uvs))])
    for f in neue_faces:
        mats = Counter(x.material_index for e in f.edges for x in e.link_faces if x not in neu)
        if mats:
            f.material_index = mats.most_common(1)[0][0]
        for l in f.loops:
            w = mittel.get(l.vert)
            if not w:
                continue
            for s, c in zip(ls, w[0]):
                l[s] = tuple(float(x) for x in c)
            for s, c in zip(uvs, w[1]):
                l[s].uv = tuple(float(x) for x in c)
    for s in vs:   # Punktfarben: neue Punkte (Fächermitte) aus den Nachbarn
        for f in neue_faces:
            for v in f.verts:
                if all(x.face in neu for x in v.link_loops):
                    nb = [e.other_vert(v)[s][:] for e in v.link_edges]
                    v[s] = tuple(float(x) for x in np.mean(nb, axis=0))


def _loecher_schliessen(bm, kante_neu, dicke=0.0, richtung=None):
    """Offene Ränder aus markierten (neuen) Kanten schließen. dicke > 0: Rand erst um `dicke` entgegen `richtung`
    einziehen (Tasche/Wandstärke), dann schließen. Gibt (Anzahl Löcher, neue Flächen, ungeschlossene Kanten) zurück."""
    import bmesh
    from mathutils import Vector
    rand = [e for e in bm.edges if e.is_boundary and e[kante_neu]]
    if not rand:
        return 0, [], 0
    neue = []
    if dicke and richtung is not None:
        r = bmesh.ops.extrude_edge_only(bm, edges=rand)
        nv = [x for x in r["geom"] if isinstance(x, bmesh.types.BMVert)]
        bmesh.ops.translate(bm, verts=nv, vec=Vector(-np.asarray(richtung) * dicke))
        neue += [x for x in r["geom"] if isinstance(x, bmesh.types.BMFace)]
        rand = [x for x in r["geom"] if isinstance(x, bmesh.types.BMEdge) and x.is_boundary]
        for e in rand:
            e[kante_neu] = 1
    loecher = 0
    for schleife in _randschleifen(rand):
        loecher += 1
        neue += _schleife_fuellen(bm, schleife)
    _wicklung_angleichen(neue)
    _nachbar_attribute(bm, neue)
    offen = sum(1 for e in bm.edges if e.is_boundary and e[kante_neu])
    return loecher, neue, offen


def _nachfaerben(bm, punkte, radius, fest_material=True):
    """Narben um einen Schnitt einfärben: Flächen, deren Mitte näher als `radius` an einem Schnittpunkt liegt, bekommen
    Farbe (Laplace-Auffüllen von außen nach innen) und Material (Mehrheit am Narbenrand) der Umgebung.
    Gibt die Zahl umgefärbter Flächen zurück."""
    from mathutils import kdtree
    if not punkte or radius <= 0:
        return 0
    kd = kdtree.KDTree(len(punkte))
    for i, p in enumerate(punkte):
        kd.insert(p, i)
    kd.balance()
    narbe = {f for f in bm.faces if kd.find(f.calc_center_median())[2] <= radius}
    if not narbe:
        return 0
    ls, _, vs = _farb_schichten(bm)
    frei = [v for f in narbe for v in f.verts if all(x in narbe for x in v.link_faces)]
    frei = list(dict.fromkeys(frei))
    fest = {v for f in narbe for v in f.verts} - set(frei)
    for s in ls:
        farbe = {}
        for v in fest:
            alt = [l[s][:] for l in v.link_loops if l.face not in narbe]
            farbe[v] = np.mean(alt, axis=0) if alt else np.mean([l[s][:] for l in v.link_loops], axis=0)
        if not farbe:
            continue
        mittel = np.mean(list(farbe.values()), axis=0)
        for v in frei:
            farbe[v] = mittel.copy()
        for _ in range(60):   # Laplace: freie Punkte = Mittel der Nachbarn
            for v in frei:
                farbe[v] = np.mean([farbe.get(e.other_vert(v), farbe[v]) for e in v.link_edges], axis=0)
        for f in narbe:
            for l in f.loops:
                l[s] = tuple(float(x) for x in farbe[l.vert])
    for s in vs:
        farbe = {v: np.asarray(v[s][:]) for v in fest}
        for _ in range(60):
            for v in frei:
                nb = [farbe[e.other_vert(v)] for e in v.link_edges if e.other_vert(v) in farbe]
                if nb:
                    farbe[v] = np.mean(nb, axis=0)
        for v in frei:
            if v in farbe:
                v[s] = tuple(float(x) for x in farbe[v])
    if fest_material:
        rand = Counter(x.material_index for f in narbe for e in f.edges for x in e.link_faces if x not in narbe)
        if rand:
            m = rand.most_common(1)[0][0]
            for f in narbe:
                f.material_index = m
    return len(narbe)


def _querschnitt(bm, oben, achse, wert, quer, h, mn, mx):
    """Schnitt des Netzes mit der Ebene achse = wert als 2D-Strecken (quer, hoch), nur im Box-Bereich (mit Rand)."""
    V = tr.zu_datei(np.array([v.co[:] for v in bm.verts]).reshape(-1, 3), oben)
    rand = 0.25 * max(mx[quer] - mn[quer], mx[h] - mn[h])
    strecken = []
    for f in bm.faces:
        idx = [v.index for v in f.verts]
        P = V[idx]
        d = P[:, achse] - wert
        if d.min() > 0 or d.max() < 0:
            continue
        pts = []
        for i in range(len(idx)):
            j = (i + 1) % len(idx)
            if (d[i] <= 0 < d[j]) or (d[j] <= 0 < d[i]):
                t = d[i] / (d[i] - d[j])
                q = P[i] + t * (P[j] - P[i])
                pts.append((q[quer], q[h]))
        if len(pts) >= 2:
            a2, b2 = np.array(pts[0]), np.array(pts[1])
            mitte = (a2 + b2) / 2
            if (mn[quer] - rand <= mitte[0] <= mx[quer] + rand) and (mn[h] - rand <= mitte[1] <= mx[h] + rand):
                strecken.append((a2, b2))
    return np.array(strecken).reshape(-1, 2, 2)


def _naechster(strecken, p):
    """Nächster Punkt auf einer Menge 2D-Strecken."""
    a, b = strecken[:, 0], strecken[:, 1]
    ab = b - a
    t = np.clip(np.einsum("ij,ij->i", p - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-20), 0, 1)
    q = a + t[:, None] * ab
    d = np.einsum("ij,ij->i", q - p, q - p)
    return q[int(d.argmin())]


def _profil_bruecke(bm, r, oben, fuell=None):
    """Profil über die entfernte Stelle ziehen (für Profilformen wie Wandkronen, Schienen, Rohre): Der Querschnitt des
    Netzes direkt vor und hinter der Box (entlang `achse`) ist das Profil. Jeder Eckpunkt in der Box wird auf den
    nächsten Punkt dieser beiden Profile gezogen (linear dazwischen nach Lage entlang der Achse). Vorher werden die
    Füllflächen fein geteilt (`profil_raster`, Standard 1/6 der Boxlänge), damit Fasen/Kanten Stützpunkte haben.
    Punkte, die mehr als `profil_max_hub` (Standard 0.1 m) wandern müssten, bleiben. Gibt die Zahl der Punkte zurück."""
    import bmesh
    from mathutils import Vector
    achse = tr.ACHSE[r["profil_bruecke"]]
    h = tr.ACHSE[tr.hochachse(oben)]
    if achse == h:
        raise ValueError("profil_bruecke: Achse muss waagerecht sein")
    quer = [i for i in range(3) if i not in (achse, h)][0]
    mn, mx = np.asarray(r["min"], float), np.asarray(r["max"], float)
    ziel_laenge = float(r.get("profil_raster", (mx[achse] - mn[achse]) / 6.0))
    max_hub = float(r.get("profil_max_hub", 0.1))

    def in_box(f):
        c = tr.zu_datei(np.array(f.calc_center_median()[:]), oben)
        return bool(np.all((c >= mn - 1e-9) & (c <= mx + 1e-9)))
    for _ in range(4):
        flaechen = [f for f in bm.faces if in_box(f)]
        lang = list({e for f in flaechen for e in f.edges if e.calc_length() > ziel_laenge})
        if not lang:
            break
        bmesh.ops.subdivide_edges(bm, edges=lang, cuts=1, use_grid_fill=True)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3 and in_box(f)])
    bm.verts.index_update()
    delta = max(1e-3, 0.02 * (mx[achse] - mn[achse]))
    s0 = _querschnitt(bm, oben, achse, mn[achse] - delta, quer, h, mn, mx)
    s1 = _querschnitt(bm, oben, achse, mx[achse] + delta, quer, h, mn, mx)
    if not len(s0) or not len(s1):
        return 0
    V = tr.zu_datei(np.array([v.co[:] for v in bm.verts]).reshape(-1, 3), oben)
    drin = np.all((V >= mn - 1e-9) & (V <= mx + 1e-9), axis=1)
    verts = list(bm.verts)
    geaendert = []
    for i in np.nonzero(drin)[0]:
        p = np.array([V[i, quer], V[i, h]])
        q0, q1 = _naechster(s0, p), _naechster(s1, p)
        t = (V[i, achse] - mn[achse]) / max(mx[achse] - mn[achse], 1e-12)
        q = q0 * (1 - t) + q1 * t
        if np.linalg.norm(q - p) > max_hub or np.linalg.norm(q - p) < 1e-7:
            continue
        ziel = V[i].copy()
        ziel[quer], ziel[h] = q
        verts[i].co = Vector(tr.zu_blender(ziel, oben))
        geaendert.append(verts[i])
    if geaendert:
        kanten = list({e for v in geaendert for e in v.link_edges})
        bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=kanten)
    return len(geaendert)


def _falsch_gewickelt(f, x, e) -> bool:
    """Gleiche Laufrichtung der gemeinsamen Kante in beiden Flächen = Wicklung passt nicht."""
    lf = next((y for y in f.loops if y.edge is e), None)
    lx = next((y for y in x.loops if y.edge is e), None)
    return lf is not None and lx is not None and lf.vert is lx.vert


def _randschleifen(rand):
    """Offene Ränder zu Schleifen verketten. Jede Schleife = Liste von Eckpunkten in Füllrichtung (entgegen der
    Laufrichtung der angrenzenden Fläche, damit die Füllung richtig gewickelt ist). Klemmpunkte (ein Eckpunkt mit
    mehreren Rändern) sind erlaubt."""
    aus_punkt = {}
    for e in rand:
        f = e.link_faces[0]
        l = next(x for x in f.loops if x.edge is e)
        a, b = l.vert, l.link_loop_next.vert     # Fläche läuft a -> b, Füllung b -> a
        aus_punkt.setdefault(b, []).append((e, a))
    benutzt = set()
    schleifen = []
    for e0 in rand:
        if e0 in benutzt:
            continue
        f = e0.link_faces[0]
        l = next(x for x in f.loops if x.edge is e0)
        start, v = l.link_loop_next.vert, l.vert
        benutzt.add(e0)
        kette = [start]
        sicher = 0
        while v is not start and sicher < 1_000_000:
            sicher += 1
            kette.append(v)
            weiter = [(e, w) for e, w in aus_punkt.get(v, []) if e not in benutzt]
            if not weiter:
                kette = None   # Rand endet (offener Bogen): nicht schließbar
                break
            e, w = weiter[0]
            benutzt.add(e)
            v = w
        if kette and len(kette) >= 3:
            schleifen.append(kette)
    return schleifen


def _schleife_fuellen(bm, kette):
    """Eine Randschleife schließen: einfaches, ebenes Vieleck -> Fläche + Triangulierung, sonst Fächer um die Mitte.
    Die Reihenfolge der Kette ergibt schon die richtige Wicklung."""
    import bmesh
    from mathutils import Vector
    V = np.array([v.co[:] for v in kette])
    einfach = len(set(kette)) == len(kette)
    if einfach and (len(kette) == 3 or tr.planaritaet(V) <= EBEN_GRENZE
                    or (tr.planaritaet(V) <= GEWOELBT_GRENZE and tr.einfaches_vieleck(V))):
        try:
            f = bm.faces.new(kette)
        except ValueError:   # Fläche gibt es schon (z. B. doppelte Wand): Fächer
            f = None
        if f is not None:
            if len(kette) == 3:
                return [f]
            return list(bmesh.ops.triangulate(bm, faces=[f], quad_method="BEAUTY", ngon_method="BEAUTY")["faces"])
    m = bm.verts.new(Vector(V.mean(0)))
    neu = []
    for i in range(len(kette)):
        a, b = kette[i], kette[(i + 1) % len(kette)]
        if a is b:
            continue
        try:
            neu.append(bm.faces.new((a, b, m)))
        except ValueError:
            pass
    return neu


def _wicklung_angleichen(neue):
    """Füllflächen so wickeln, dass sie zu den alten Nachbarflächen passen: Breitensuche ab einer Füllfläche
    mit altem Nachbarn (an ihm ausgerichtet), dann von Füllfläche zu Füllfläche weiter."""
    neu = set(neue)
    fertig = set()
    for start in neue:
        if start in fertig:
            continue
        alt = next(((e, x) for e in start.edges for x in e.link_faces if x not in neu and len(e.link_faces) == 2), None)
        if alt is None:
            continue
        if _falsch_gewickelt(start, alt[1], alt[0]):
            start.normal_flip()
        stapel = [start]
        fertig.add(start)
        while stapel:
            f = stapel.pop()
            for e in f.edges:
                if len(e.link_faces) != 2:
                    continue
                for x in e.link_faces:
                    if x is f or x not in neu or x in fertig:
                        continue
                    if _falsch_gewickelt(f, x, e):
                        x.normal_flip()
                    fertig.add(x)
                    stapel.append(x)


def _statistik(bm, flaeche0, oben):
    tri = sum(len(f.verts) - 2 for f in bm.faces)
    fl = sum(f.calc_area() for f in bm.faces)
    mn, mx = _bbox_datei(bm, oben)
    offen = sum(1 for e in bm.edges if e.is_boundary)
    nm = sum(1 for e in bm.edges if not e.is_manifold and not e.is_boundary and e.link_faces)
    inseln = 0
    if len(bm.faces):
        bm.verts.index_update()
        bm.faces.index_update()
        vi, fv = [], []
        for f in bm.faces:
            for v in f.verts:
                vi.append(v.index)
                fv.append(f.index)
        inseln = int(fb.inseln(np.array(vi), np.array(fv), len(bm.faces)).max()) + 1
    return {"dreiecke": int(tri), "flaechenanteil": round(fl / max(flaeche0, 1e-12), 5),
            "bbox_min": [round(x, 4) for x in mn], "bbox_max": [round(x, 4) for x in mx],
            "masse_m": [round(b - a, 4) for a, b in zip(mn, mx)],
            "offene_kanten": int(offen), "nicht_mannigfaltige_kanten": int(nm), "inseln": inseln}


def _exportieren(bm, quelle_me, pfad, oben, name, extras=None, ursprung=None):
    """bmesh als eigenes Objekt (Materialien wie die Quelle) exportieren. ursprung (Blender-Koord.): Objekt-Ursprung
    dorthin legen (Drehpunkt), Weltlage bleibt gleich."""
    import bpy
    from mathutils import Matrix, Vector
    me = bpy.data.meshes.new(name)
    bmesh_kopie = bm.copy()
    import bmesh
    bmesh.ops.triangulate(bmesh_kopie, faces=[f for f in bmesh_kopie.faces if len(f.verts) > 3])
    bmesh_kopie.to_mesh(me)
    bmesh_kopie.free()
    for m in quelle_me.materials:
        me.materials.append(m)
    if len(me.color_attributes):
        me.color_attributes.active_color = me.color_attributes[0]
        try:
            me.color_attributes.render_color_index = 0
        except Exception:
            pass
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if ursprung is not None:
        me.transform(Matrix.Translation(-Vector(ursprung)))
        ob.location = Vector(ursprung)
    if extras:
        ob["knetomati_teil"] = extras
    g.normalen_nach_kantenwinkel([ob], WINKEL_HART)
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    eig = bpy.ops.export_scene.gltf.get_rna_type().properties
    kw = dict(filepath=pfad, export_format="GLB", use_selection=True, export_yup=(oben == "+Y"), export_apply=False)
    if "export_normals" in eig:
        kw["export_normals"] = True
    if "export_extras" in eig:
        kw["export_extras"] = True
    if "export_vertex_color" in eig:
        kw["export_vertex_color"] = "ACTIVE"
    bpy.ops.export_scene.gltf(**kw)
    bpy.data.objects.remove(ob)


# ----------------------------------------------------------------------------
def main():
    import bmesh
    import bpy
    a = g.argumente()
    ein, ziel, regel_pfad = a[0], a[1], a[2]
    oben = a[3] if len(a) > 3 else "+Y"
    with open(regel_pfad, encoding="utf-8") as f:
        auftrag = json.load(f)
    if isinstance(auftrag, list):
        auftrag = {"regeln": auftrag}
    opt = auftrag.get("optionen") or {}
    os.makedirs(ziel, exist_ok=True)

    objs = g.szene_leeren_und_laden(ein, oben)
    g.transformationen_anwenden(objs)
    if len(objs) > 1:   # alles in ein Netz (Materialplätze werden zusammengeführt)
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        bpy.ops.object.join()
    ob = g.netze()[0]
    me = ob.data
    if "custom_normal" in me.attributes:   # eigene Normalen passen nach dem Schneiden nicht mehr
        me.attributes.remove(me.attributes["custom_normal"])
    mat_farben = []
    for m in me.materials:
        c = (0.5, 0.5, 0.5)
        if m is not None:
            bsdf = m.node_tree.nodes.get("Principled BSDF") if m.use_nodes and m.node_tree else None
            c = tuple(bsdf.inputs["Base Color"].default_value[:3]) if bsdf else tuple(m.diffuse_color[:3])
        mat_farben.append(c)
    mat_namen = [m.name if m else "" for m in me.materials]

    bm = bmesh.new()
    bm.from_mesh(me)
    V0 = np.array([v.co[:] for v in bm.verts])
    diag = float(np.linalg.norm(V0.max(0) - V0.min(0))) or 1.0
    tol = diag * 1e-6
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=float(opt.get("schweissen", tol)))
    kante_neu = bm.edges.layers.int.new("kt_neu")
    wahl = bm.faces.layers.int.new("kt_wahl")

    flaeche0 = sum(f.calc_area() for f in bm.faces)
    offen0 = sum(1 for e in bm.edges if e.is_boundary)
    dreiecke0 = sum(len(f.verts) - 2 for f in bm.faces)
    bmin, bmax = _bbox_datei(bm, oben)
    regeln = tr.regeln_vorbereiten(auftrag.get("regeln") or [], bmin, bmax, oben)

    warn, regel_info, teile = [], [], []
    loecher_rest = 0
    for r in regeln:
        info = {"name": r["name"], "art": r["art"], "aktion": r["aktion"], "warnungen": []}
        if r.get("schneiden"):
            info["schnittpunkte"] = _schnitt(bm, tr.ebenen_fuer_schnitt(r), oben, max(tol * 100, diag * 1e-5))
        bm.faces.ensure_lookup_table()
        P, A, T = _flaechen_daten(bm, oben)
        kontext = {"normalen": tr.zu_datei(np.array([f.normal[:] for f in bm.faces]).reshape(-1, 3), oben),
                   "material": [mat_namen[f.material_index] if f.material_index < len(mat_namen) else "" for f in bm.faces]}
        if any(b.get("art") == "farbe" for b in [r] + (r.get("und") or []) + (r.get("ohne") or [])):
            kontext["farbe_lab"] = _flaechen_farben(bm, mat_farben)
        if r["auswahl"] == "mitte" or r["art"] == "lose_teile":
            m = tr.maske(r, P, A, oben, bmin, bmax, kontext)
        else:   # Bereich an den Eckpunkten auswerten, Fläche zählt bei einem bzw. allen Eckpunkten
            bm.verts.index_update()
            kontext["flaechen"] = (P, A, kontext["normalen"])
            VP = tr.zu_datei(np.array([v.co[:] for v in bm.verts]).reshape(-1, 3), oben)
            vm = tr.maske(r, VP, np.ones(len(VP)), oben, bmin, bmax, kontext)
            jede = r["auswahl"] == "alle_eckpunkte"
            m = np.array([all(vm[v.index] for v in f.verts) if jede else any(vm[v.index] for v in f.verts)
                          for f in bm.faces], dtype=bool)
        if r["art"] == "lose_teile":
            bm.verts.index_update()
            vi, fv = [], []
            for i, f in enumerate(bm.faces):
                for v in f.verts:
                    vi.append(v.index)
                    fv.append(i)
            insel = fb.inseln(np.array(vi), np.array(fv), len(bm.faces))
            m = tr.inseln_waehlen(insel, A, T, m.astype(float), r, flaeche0)
            info["inseln"] = int(insel.max()) + 1 if len(insel) else 0
        if "mantel_profil" in kontext:
            info["mantel_profil"] = kontext["mantel_profil"][-1]
        gew = [f for f, x in zip(bm.faces, m) if x]
        info["dreiecke"] = int(T[m].sum())
        info["flaechenanteil"] = round(float(A[m].sum()) / max(flaeche0, 1e-12), 5)
        if not gew:
            info["warnungen"].append(f"Regel „{r['name']}“ trifft nichts.")
        elif info["flaechenanteil"] > float(r["warnen_ab"]):
            info["warnungen"].append(f"Regel „{r['name']}“ trifft {info['flaechenanteil'] * 100:.0f} % der Fläche "
                                     f"(mehr als {float(r['warnen_ab']) * 100:.0f} %) – Bereich prüfen.")
        if gew and len(gew) == len(bm.faces):
            info["warnungen"].append(f"Regel „{r['name']}“ trifft alles – übersprungen.")
            gew = []
        if gew:
            for f in bm.faces:
                f[wahl] = 0
            for f in gew:
                f[wahl] = 1
            for e in bm.edges:
                e[kante_neu] = 0
            for f in gew:
                for e in f.edges:
                    if any(x[wahl] == 0 for x in e.link_faces):
                        e[kante_neu] = 1
            # Richtung für eingezogene Ränder: mittlere Normale der gewählten Flächen
            nsum = np.sum([np.asarray(f.normal[:]) * f.calc_area() for f in gew], axis=0)
            nrm = nsum / (np.linalg.norm(nsum) or 1.0)
            gew_bb = np.array([v.co[:] for f in gew for v in f.verts])
            dicke = r.get("dicke", "auto" if r["aktion"] == "abtrennen" else 0.0)
            if dicke == "auto":
                ist_eben = tr.planaritaet(gew_bb) < 0.01
                dicke = 0.03 * float(np.linalg.norm(np.ptp(gew_bb, axis=0))) if ist_eben else 0.0
            dicke = float(dicke or 0.0)
            info["dicke"] = round(dicke, 4)
            if r["aktion"] == "abtrennen":
                teil = bm.copy()
                kn = teil.edges.layers.int.get("kt_neu")
                wl = teil.faces.layers.int.get("kt_wahl")
                bmesh.ops.delete(teil, geom=[f for f in teil.faces if f[wl] == 0], context="FACES")
                bmesh.ops.delete(teil, geom=[v for v in teil.verts if not v.link_faces], context="VERTS")
                n_l, _, offen_t = _loecher_schliessen(teil, kn, dicke, nrm) if r["loecher_schliessen"] else (0, [], 0)
                st = _statistik(teil, flaeche0, oben)
                st["loecher_geschlossen"] = n_l
                if offen_t:
                    info["warnungen"].append(f"Teil „{r['name']}“: {offen_t} Schnittkanten nicht geschlossen.")
                extras = {"name": r["name"], "regel": r["art"]}
                ursprung = None
                if r.get("drehpunkt") is not None:
                    extras["drehpunkt"] = [float(x) for x in r["drehpunkt"]]
                    ursprung = tr.zu_blender(np.asarray(r["drehpunkt"], float), oben)
                if r.get("drehachse") is not None:
                    extras["drehachse"] = [float(x) for x in r["drehachse"]]
                pfad = os.path.join(ziel, r["name"] + ".glb")
                _exportieren(teil, me, pfad, oben, r["name"], extras, ursprung)
                teil.free()
                teile.append({"name": r["name"], "datei": pfad, **st,
                              **{k: extras[k] for k in ("drehpunkt", "drehachse") if k in extras}})
            bmesh.ops.delete(bm, geom=gew, context="FACES")
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
            schnitt_punkte = [v.co.copy() for e in bm.edges if e.is_boundary and e[kante_neu] for v in e.verts]
            if r["loecher_schliessen"]:
                n_l, fuell_r, offen_r = _loecher_schliessen(bm, kante_neu, dicke if r["aktion"] == "abtrennen" else 0.0, nrm)
            else:   # Öffnung bleibt offen (z. B. weil ein Baustein sie abdeckt)
                n_l, fuell_r, offen_r = 0, [], 0
            if r.get("profil_bruecke") and r["art"] == "box":
                info["profil_bruecke_punkte"] = _profil_bruecke(bm, r, oben, fuell_r)
            if float(r.get("nachfaerben") or 0) > 0:
                info["nachgefaerbt"] = _nachfaerben(bm, schnitt_punkte, float(r["nachfaerben"]))
            loecher_rest += n_l
            info["loecher_geschlossen"] = n_l
            info["offene_schnittkanten"] = int(offen_r)   # können spätere Regeln (lose_teile) noch wegnehmen
        warn += info["warnungen"]
        regel_info.append(info)

    if not len(bm.faces):
        raise RuntimeError("Nach den Regeln bleibt vom Modell nichts übrig.")
    rest = _statistik(bm, flaeche0, oben)
    rest["loecher_geschlossen"] = loecher_rest
    if rest["offene_kanten"] > offen0:
        warn.append(f"Rest: {rest['offene_kanten'] - offen0} offene Kanten mehr als vorher (Schnitt nicht ganz geschlossen).")
    rest["datei"] = os.path.join(ziel, "rest.glb")
    _exportieren(bm, me, rest["datei"], oben, "rest")
    bm.free()
    g.ergebnis({"rest": rest, "teile": teile, "regeln": regel_info, "warnungen": warn,
                "dreiecke_vorher": int(dreiecke0), "offene_kanten_vorher": int(offen0), "bbox_vorher": {"min": [round(x, 4) for x in bmin],
                                                                   "max": [round(x, 4) for x in bmax]}})


if __name__ == "__main__":   # Blender (--python) startet als __main__; schaden.py importiert die Lochfüll-Hilfen
    try:
        main()
    except Exception as e:
        g.fehler_beenden(e)
