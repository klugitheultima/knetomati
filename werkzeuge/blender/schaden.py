"""Schadenszustände bauen: platt, eingedrückt, umgeknickt, zerbrochen, beschädigt – deterministisch über einen Seed.
Aufruf: blender -b --factory-startup --python schaden.py -- <spec.json>

spec.json:
  {"eingabe": "modell.glb" | ["modell.glb", "modell_lod1.glb"] | {"lod0": …, "lod1": …},
   "ausgabe": "<ordner>",                  # GLBs gleichen Namens + zustaende.json
   "basis": "Body",                        # Basisknoten (intakt); ohne Angabe: der einzige Netz-Knoten der Szene
   "oben": "+Y",
   "budget": {"lod0": 1450, "lod1": 220},  # Dreiecke je Zustand und Stufe (darüber wird reduziert)
   "bruchkante": {"art": "auto|vertexfarbe|material|keine", "farbe": "#6e6253", "material": "WoodRaw"},
   "zerstoert_zustand": "zerbrochen",      # ein vorhandener <basis>_zerstoert gilt als dieser Zustand
   "uebergaenge": [{"von", "nach", "ausloeser"}],   # nur Hinweis für zustaende.json
   "zustaende": [{"name": "platt", "seed": 3, "operationen": [{"art": "stauchen", "hoehe_faktor": 0.3}, …]}, …]}

Operationen und Felder: _schaden_rechnen.STANDARD, Leitfaden planung/technik/schaden.md.

Ablauf je Detailstufe (lod0 zuerst – ihre Hülle ist die Referenz für alle Stufen, ihre Bruchstück-Ruhelagen gelten
für alle Stufen): Basis-Unterbaum laden und zu einem Netz vereinen → je Zustand Auflösungsschnitte, Verformungen,
Zerbrechen (Schnittebenen/Voronoi mit geschlossenen Bruchflächen, Lochfüllen aus teile_trennen.py) → Bruchkanten
einfärben → Budget (objekte_reduzieren aus reduzieren.py) → die neuen Netze als Geschwister des Basisknotens an die
**unveränderte** Eingabe-GLB hängen (_glb_bau.py; Knoten, extras, Clips und Materialien der Eingabe bleiben).
Zum Schluss zustaende.json (core/dienste/schaden.py). ERGEBNIS {dateien, zustaende, hinweise}.

Bausteine nutzen den Weg über ``objekt_verformen`` (Parameter ``schaden`` in bausteine.py).
"""
import json
import math
import os
import sys
import tempfile

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
PROG = os.path.dirname(os.path.dirname(HIER))
if PROG not in sys.path:
    sys.path.insert(1, PROG)
import numpy as np

import _gemeinsam as g
import _glb_bau as gb
import _schaden_rechnen as sr
import _trennen as tr

WINKEL_HART = 35.0


# ----------------------------------------------------------------------------
# Koordinaten (Blender: Z oben; Datei: Y oben, Front −Z)
# ----------------------------------------------------------------------------
def _datei(P, oben="+Y"):
    return tr.zu_datei(np.asarray(P, float).reshape(-1, 3), oben)


def _blender(P, oben="+Y"):
    return tr.zu_blender(np.asarray(P, float).reshape(-1, 3), oben)


def _C(oben="+Y") -> np.ndarray:
    """3×3: Blender → Datei."""
    return _datei(np.eye(3), oben).T


def _linear(hexfarbe: str):
    h = hexfarbe.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c]


# ----------------------------------------------------------------------------
# Eingabe
# ----------------------------------------------------------------------------
def eingaben(spec) -> dict:
    e = spec.get("eingabe")
    if isinstance(e, str):
        return {"lod0": e}
    if isinstance(e, list):
        return {f"lod{i}": p for i, p in enumerate(e)}
    if isinstance(e, dict):
        return dict(sorted(e.items(), key=lambda kv: int(str(kv[0]).replace("lod", ""))))
    raise ValueError("eingabe: Pfad, Liste oder {lod0: …}")


def basis_finden(j: dict, wunsch: str | None) -> int:
    if wunsch:
        return gb.suchen(j, wunsch)
    nodes = j.get("nodes", [])
    kand = [i for i, n in enumerate(nodes) if (n.get("extras") or {}).get("zustand") == "intakt"]
    if len(kand) == 1:
        return kand[0]
    wurzeln = [i for i in gb.wurzeln(j) if not gb.ausgeblendet(nodes[i])]
    mit_netz = [i for i in wurzeln if any("mesh" in nodes[k] for k in gb.unterbaum(j, i))]
    if len(mit_netz) == 1:
        return mit_netz[0]
    raise ValueError("Basisknoten nicht eindeutig – bitte \"basis\" angeben (Kandidaten: "
                     + ", ".join(nodes[i].get("name", "?") for i in mit_netz) + ")")


# ----------------------------------------------------------------------------
# Blender: Quelle laden und vereinen
# ----------------------------------------------------------------------------
def _objekt_von(name: str):
    import bpy
    o = bpy.data.objects.get(name)
    if o is None:     # Import hängt bei Namenskollision .001 an
        o = next((x for x in bpy.data.objects if x.name.split(".")[0] == name), None)
    if o is None:
        raise ValueError(f"Basisknoten „{name}“ nach dem Import nicht gefunden")
    return o


def quelle_laden(glb: str, basis_name: str):
    """GLB laden, die Netze unter dem Basisknoten als ein Objekt in Weltlage (Blender) vereinen.
    Rückgabe (objekt, Weltmatrix des Basisknotens als numpy 4×4, Blender)."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=glb)
    b = _objekt_von(basis_name)
    Mb = np.array(b.matrix_world)
    teile = [o for o in [b] + list(b.children_recursive) if o.type == "MESH"]
    if not teile:
        raise ValueError(f"Unter „{basis_name}“ hängt kein Netz")
    kopien = []
    for o in teile:
        k = o.copy()
        k.data = o.data.copy()
        k.parent = None
        k.matrix_world = o.matrix_world.copy()
        for m in list(k.modifiers):
            k.modifiers.remove(m)
        bpy.context.scene.collection.objects.link(k)
        kopien.append(k)
    bpy.ops.object.select_all(action="DESELECT")
    for k in kopien:
        k.select_set(True)
    bpy.context.view_layer.objects.active = kopien[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(kopien) > 1:
        bpy.ops.object.join()
    q = bpy.context.view_layer.objects.active
    q.name = "SCHADEN_QUELLE"
    me = q.data
    if "custom_normal" in me.attributes:
        me.attributes.remove(me.attributes["custom_normal"])
    # alles andere aus der Szene nehmen (nur die Quelle bleibt; Materialien bleiben als Daten)
    for o in list(bpy.context.scene.objects):
        if o is not q:
            bpy.data.objects.remove(o, do_unlink=True)
    return q, Mb


def _bm_von(o):
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(o.data)
    V = np.array([v.co[:] for v in bm.verts]) if len(bm.verts) else np.zeros((1, 3))
    diag = float(np.linalg.norm(V.max(0) - V.min(0))) or 1.0
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=diag * 1e-6)
    bm.edges.layers.int.new("kt_neu")
    bm.faces.layers.int.new("kt_bruch")
    return bm, diag


# ----------------------------------------------------------------------------
# Schneiden, Verformen
# ----------------------------------------------------------------------------
def _ebene_b(punkt_d, normale_d, oben):
    from mathutils import Vector
    return Vector(_blender(punkt_d, oben)[0]), Vector(_blender(normale_d, oben)[0])


def aufloesung_schneiden(bm, punkt_d, normale_d, box_d, oben, eps):
    """Zusätzliche Kanten (keine Teilung in Stücke): Flächen in der Box, die die Ebene kreuzen, werden geteilt."""
    import bmesh
    p, n = _ebene_b(punkt_d, normale_d, oben)
    lo_b, hi_b = _blender(box_d[0], oben)[0], _blender(box_d[1], oben)[0]
    lo, hi = np.minimum(lo_b, hi_b), np.maximum(lo_b, hi_b)
    pn, nn = np.array(p), np.array(n)
    faces = []
    for f in bm.faces:
        V = np.array([v.co[:] for v in f.verts])
        if np.any(V.max(0) < lo) or np.any(V.min(0) > hi):
            continue
        d = (V - pn) @ nn
        if d.min() < -eps and d.max() > eps:
            faces.append(f)
    if not faces:
        return 0
    verts = list({v for f in faces for v in f.verts})
    edges = list({e for f in faces for e in f.edges})
    r = bmesh.ops.bisect_plane(bm, geom=verts + edges + faces, dist=eps * 0.1, plane_co=p, plane_no=n)
    return len([x for x in r["geom_cut"] if isinstance(x, bmesh.types.BMVert)])


def verformen(bm, op, ref, seed, oben):
    if not len(bm.verts):
        return
    bm.verts.ensure_lookup_table()
    P = _datei([v.co[:] for v in bm.verts], oben)
    Q = sr.verformen(P, op, ref, seed)
    QB = _blender(Q, oben)
    for v, q in zip(bm.verts, QB):
        v.co = q
    bm.normal_update()


def halbraum(bm, punkt_d, normale_d, oben, eps) -> int:
    """Behält die Seite (p − punkt)·normale ≤ 0 und schließt die Schnittfläche (Bruchfläche, kt_bruch = 1).
    Gibt die Zahl der Flächen danach zurück (0 = Stück leer)."""
    import bmesh
    p, n = _ebene_b(punkt_d, normale_d, oben)
    pn, nn = np.array(p), np.array(n)
    d = np.array([(np.array(v.co[:]) - pn) @ nn for v in bm.verts]) if len(bm.verts) else np.zeros(0)
    if not len(d) or d.max() <= eps:
        return len(bm.faces)                    # liegt ganz innen
    if d.min() >= -eps:
        bm.clear()
        return 0                                 # liegt ganz außen
    geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
    bmesh.ops.bisect_plane(bm, geom=geom, dist=eps * 0.1, plane_co=p, plane_no=n, clear_outer=True)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    neue = schnitt_schliessen(bm, pn, nn, eps)
    br = bm.faces.layers.int.get("kt_bruch")
    for f in neue:
        f[br] = 1
    return len(bm.faces)


def _inseln(bm) -> dict:
    """Fläche → Inselnummer (über gemeinsame Kanten verbunden; Teile, die sich nur in einem Punkt berühren, bleiben
    getrennt)."""
    insel = {}
    k = 0
    for f0 in bm.faces:
        if f0 in insel:
            continue
        stapel = [f0]
        insel[f0] = k
        while stapel:
            f = stapel.pop()
            for e in f.edges:
                for x in e.link_faces:
                    if x not in insel:
                        insel[x] = k
                        stapel.append(x)
        k += 1
    return insel


def _ketten(kanten, insel=None):
    """Randkanten zu Ketten (Punktlisten) verbinden, je Insel getrennt (an Punkten, an denen sich Teile berühren,
    geht die Kette im selben Teil weiter); offene Ketten (Ende an einer schon offenen Kante des Netzes, z. B.
    weggelassene Unterseite eines Bretts) werden später gerade geschlossen."""
    from collections import defaultdict
    insel = insel or {}

    def nr(e):
        return insel.get(e.link_faces[0]) if e.link_faces else None
    an = defaultdict(list)
    for e in kanten:
        for v in e.verts:
            an[v].append(e)
    frei = set(kanten)
    ketten = []
    while frei:
        e0 = frei.pop()
        a, b = e0.verts
        kette = [a, b]
        i0 = nr(e0)
        for richtung in (0, 1):                 # erst vorwärts ab b, dann rückwärts ab a
            v = kette[-1] if richtung == 0 else kette[0]
            while True:
                weiter = next((e for e in an[v] if e in frei and nr(e) == i0), None)
                if weiter is None:
                    break
                frei.discard(weiter)
                w = weiter.other_vert(v)
                if richtung == 0:
                    if w is kette[0]:
                        break
                    kette.append(w)
                else:
                    if w is kette[-1]:
                        break
                    kette.insert(0, w)
                v = w
        if len(kette) >= 3:
            ketten.append(kette)
    return ketten


def schnitt_schliessen(bm, pn, nn, eps) -> list:
    """Schnittränder in der Ebene (pn, nn) mit Flächen schließen (Normale +nn, also nach außen der behaltenen Seite).
    Geschlossene und offene Ketten (offene Bauteile wie Bretter ohne Unterseite) werden als Vieleck gefüllt und
    trianguliert; Farbe/UV/Material kommen aus der Nachbarschaft (teile_trennen._nachbar_attribute)."""
    import bmesh
    import teile_trennen as tt
    rand = [e for e in bm.edges if e.is_boundary
            and all(abs((np.array(v.co[:]) - pn) @ nn) < eps * 20 for v in e.verts)]
    neue = []
    for kette in _ketten(rand, _inseln(bm) if rand else None):
        V = np.array([v.co[:] for v in kette])
        flaeche = 0.5 * np.linalg.norm(np.sum(np.cross(V, np.roll(V, -1, axis=0)), axis=0))
        if flaeche < (eps * 10) ** 2 or len(set(kette)) != len(kette):
            continue
        try:
            f = bm.faces.new(kette)
        except ValueError:
            continue
        f.normal_update()
        if np.array(f.normal[:]) @ nn < 0:
            f.normal_flip()
        r = bmesh.ops.triangulate(bm, faces=[f], quad_method="BEAUTY", ngon_method="BEAUTY")
        neue += list(r["faces"])
    if neue:
        tt._nachbar_attribute(bm, neue)
    return neue


def _bm_punkte_datei(bm, oben):
    return _datei([v.co[:] for v in bm.verts], oben) if len(bm.verts) else np.zeros((0, 3))


def _bm_dreiecke(bm, oben):
    """(Punkte Datei n×3, Dreiecke m×3) des bmesh (Fächer je Fläche)."""
    bm.verts.index_update()
    V = _bm_punkte_datei(bm, oben)
    F = []
    for f in bm.faces:
        ix = [v.index for v in f.verts]
        for k in range(1, len(ix) - 1):
            F.append((ix[0], ix[k], ix[k + 1]))
    return V, np.array(F, np.int64).reshape(-1, 3)


def _huelle_normale(bm, oben, schwerpunkt_d, aufrecht=0.5):
    import bmesh
    h = bmesh.new()
    for v in bm.verts:
        h.verts.new(v.co)
    try:
        bmesh.ops.convex_hull(h, input=list(h.verts))
        bmesh.ops.delete(h, geom=[v for v in h.verts if not v.link_faces], context="VERTS")
        bmesh.ops.triangulate(h, faces=list(h.faces))
        V, F = _bm_dreiecke(h, oben)
    finally:
        h.free()
    if not len(F):
        return np.array([0.0, -1.0, 0.0])
    return sr.auflageflaeche(V, F, schwerpunkt_d, aufrecht)


# ----------------------------------------------------------------------------
# Zerbrechen
# ----------------------------------------------------------------------------
def zerbrechen(bm, op, ref, seed, oben, eps, plan: dict | None) -> tuple[list, dict]:
    """Stücke (Liste von bmesh, None = leer in dieser Stufe) und der Plan (in lod0 erzeugt, sonst wiederholt):
    {"art": voronoi|ebenen, "keime"| "teilungen", "stuecke": [{c, R, t, masse_anteil}]}."""
    erzeugen = plan is None
    if erzeugen:
        plan = {"art": op["modus"]}
    if float(op.get("kleinteile_weg") or 0) > 0:
        kleinteile_entfernen(bm, float(op["kleinteile_weg"]))
    if op["modus"] == "teile":
        stuecke = [bm.copy()]
        _lose_abtrennen(stuecke, plan, erzeugen, oben, eps, nur_inseln=True)
        return stuecke, plan
    stuecke = []
    if op["modus"] == "voronoi" and not op.get("ebenen"):
        if erzeugen:
            plan["keime"] = sr.voronoi_keime(op, ref, seed).tolist()
        K = np.asarray(plan["keime"], float)
        for i in range(len(K)):
            s = bm.copy()
            for q, n in sr.voronoi_ebenen(K, i):
                if not halbraum(s, q, n, oben, eps):
                    break
            stuecke.append(s if len(s.faces) else None)
            if not len(s.faces):
                s.free()
    else:
        if erzeugen:
            teilungen = []
            rng = np.random.default_rng([int(seed) & 0xFFFFFFFF, 71])
            if op.get("ebenen"):
                ebenen = [(np.asarray(e["punkt"], float), np.asarray(e["normale"], float) / np.linalg.norm(e["normale"]))
                          for e in op["ebenen"]]
        stuecke = [bm.copy()]
        if erzeugen and op.get("ebenen"):
            for q, n in ebenen:
                for k in range(len(stuecke)):
                    if stuecke[k] is None:
                        continue
                    if _teilen(stuecke, k, q, n, oben, eps):
                        teilungen.append([k, q.tolist(), n.tolist()])
        elif erzeugen:
            versuche = 0
            while len(stuecke) < max(int(op["stuecke"]), 2) and versuche < 8 * int(op["stuecke"]):
                versuche += 1
                groesse = [float(np.linalg.norm(np.ptp(_bm_punkte_datei(s, oben), axis=0))) if s is not None and len(s.verts)
                           else 0.0 for s in stuecke]
                k = int(np.argmax(groesse))
                mitte = _bm_punkte_datei(stuecke[k], oben).mean(0)
                q, n = sr.zufalls_ebene(mitte, rng)
                if _teilen(stuecke, k, q, n, oben, eps):
                    teilungen.append([k, q.tolist(), n.tolist()])
        else:
            for k, q, n in plan["teilungen"]:
                if stuecke[k] is not None:
                    _teilen(stuecke, k, np.asarray(q), np.asarray(n), oben, eps, erzwingen=True)
                else:
                    stuecke.append(None)
        if erzeugen:
            plan["teilungen"] = teilungen
    if op.get("lose_teile") == "abtrennen":
        _lose_abtrennen(stuecke, plan, erzeugen, oben, eps)
    return stuecke, plan


# Lose Teile: Bauteile aus getrennten Netzinseln (Bretter, Rohre, Nagelköpfe) -------------------------------------
def kleinteile_entfernen(bm, groesse: float) -> int:
    """Netzinseln, deren Hülle in jeder Richtung kleiner als ``groesse`` (m) ist (Nagelköpfe, Aufkleber), löschen.
    Im Bruchzustand verlieren sie ihren Träger und schwebten sonst. Gibt die Zahl der gelöschten Inseln zurück."""
    import bmesh
    insel = _inseln(bm)
    gruppen: dict = {}
    for f, k in insel.items():
        gruppen.setdefault(k, []).append(f)
    weg, zahl = [], 0
    for fl in gruppen.values():
        V = np.array([v.co[:] for f in fl for v in f.verts])
        if float(np.ptp(V, axis=0).max()) < groesse:
            weg += fl
            zahl += 1
    if weg:
        bmesh.ops.delete(bm, geom=weg, context="FACES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    return zahl


def inselgruppen(bm) -> list[list[int]]:
    """Flächenindizes je Netzinsel."""
    bm.faces.index_update()
    gruppen: dict = {}
    for f, k in _inseln(bm).items():
        gruppen.setdefault(k, []).append(f.index)
    return list(gruppen.values())


def kontaktgruppen(bm, abstand: float) -> list[list[int]]:
    """Flächenindizes je Gruppe: Netzinseln (über Kanten verbunden), die sich berühren oder näher als ``abstand``
    kommen, bilden eine Gruppe (ein Brett auf einem Klotz, ein Rohr auf dem Querholz)."""
    from mathutils.bvhtree import BVHTree
    bm.faces.index_update()
    insel = _inseln(bm)
    n = (max(insel.values()) + 1) if insel else 0
    fl = [[] for _ in range(n)]
    for f, k in insel.items():
        fl[k].append(f)
    if n <= 1:
        return [[f.index for f in x] for x in fl]
    baeume, proben, lo, hi = [], [], [], []
    for x in fl:
        vs = {v: i for i, v in enumerate({v for f in x for v in f.verts})}
        V = [v.co.copy() for v in vs]
        baeume.append(BVHTree.FromPolygons(V, [[vs[v] for v in f.verts] for f in x]))
        proben.append(V + [f.calc_center_median() for f in x])      # Punkte und Flächenmitten
        P = np.array([v[:] for v in V])
        lo.append(P.min(0))
        hi.append(P.max(0))

    def beruehrt(a, b):
        for x, y in ((a, b), (b, a)):
            for p in proben[x]:
                if np.all(np.array(p[:]) >= lo[y] - abstand) and np.all(np.array(p[:]) <= hi[y] + abstand):
                    r = baeume[y].find_nearest(p, abstand)
                    if r[0] is not None:
                        return True
        return bool(baeume[a].overlap(baeume[b]))
    lo, hi = np.array(lo), np.array(hi)
    eltern = list(range(n))

    def finde(a):
        while eltern[a] != a:
            eltern[a] = eltern[eltern[a]]
            a = eltern[a]
        return a
    for a in range(n):
        for b in range(a + 1, n):
            if finde(a) == finde(b):
                continue
            if np.any(lo[a] > hi[b] + abstand) or np.any(lo[b] > hi[a] + abstand):
                continue
            if beruehrt(a, b):
                eltern[finde(b)] = finde(a)
    gruppen: dict = {}
    for k in range(n):
        gruppen.setdefault(finde(k), []).extend(f.index for f in fl[k])
    return list(gruppen.values())


def _bm_teil(bm, flaechen: set):
    import bmesh
    t = bm.copy()
    t.faces.ensure_lookup_table()
    weg = [f for f in t.faces if f.index not in flaechen]
    if weg:
        bmesh.ops.delete(t, geom=weg, context="FACES")
    bmesh.ops.delete(t, geom=[v for v in t.verts if not v.link_faces], context="VERTS")
    return t


def _lose_abtrennen(stuecke: list, plan: dict, erzeugen: bool, oben: str, eps: float, nur_inseln: bool = False) -> None:
    """Jedes Stück in seine Kontaktgruppen teilen: die größte bleibt das Stück, die übrigen werden eigene Stücke
    (hinten angehängt) und fallen so zu Boden, statt im Stück zu schweben. In lod0 werden die Schwerpunkte der
    Gruppen im Plan gemerkt; gröbere Stufen ordnen ihre Gruppen dem nächsten lod0-Schwerpunkt zu, damit Zahl und
    Reihenfolge der Stücke in allen Stufen gleich sind. ``nur_inseln``: nach Netzinseln statt Kontaktgruppen teilen
    (Modus „teile“: aufeinanderliegende Rohre werden einzelne Stücke)."""
    abstand = max(eps * 50, 0.002)
    if erzeugen:
        plan["lose"] = []
    eintraege = plan.get("lose") or []
    n0 = len(stuecke)
    for k in range(n0):
        s = stuecke[k]
        teile = []
        if s is not None and len(s.faces):
            for g in (inselgruppen(s) if nur_inseln else kontaktgruppen(s, abstand)):
                t = _bm_teil(s, set(g))
                if len(t.faces):
                    teile.append(t)
                else:
                    t.free()
        if erzeugen:
            if len(teile) <= 1:
                for t in teile:
                    t.free()
                continue
            groesse = [float(np.prod(np.maximum(np.ptp(_bm_punkte_datei(t, oben), axis=0), 1e-4))) for t in teile]
            folge = sorted(range(len(teile)), key=lambda i: -groesse[i])
            teile = [teile[i] for i in folge]
            plan["lose"].append({"stueck": k, "mitten": [_bm_punkte_datei(t, oben).mean(0).tolist() for t in teile]})
            s.free()
            stuecke[k] = teile[0]
            stuecke.extend(teile[1:])
            continue
        e = next((x for x in eintraege if x["stueck"] == k), None)
        if e is None:                               # in lod0 nicht geteilt: Stück bleibt, wie es ist
            for t in teile:
                t.free()
            continue
        M = np.asarray(e["mitten"], float)
        ziel: list = [[] for _ in range(len(M))]
        for t in teile:
            i = int(np.argmin(np.linalg.norm(M - _bm_punkte_datei(t, oben).mean(0), axis=1)))
            ziel[i].append(t)
        neu = []
        for ts in ziel:
            if not ts:
                neu.append(None)
                continue
            b = ts[0]
            for t in ts[1:]:                        # mehrere Gruppen derselben Stelle wieder vereinen
                me = __import__("bpy").data.meshes.new("kt_tmp")
                t.to_mesh(me)
                b.from_mesh(me)
                __import__("bpy").data.meshes.remove(me)
                t.free()
            neu.append(b)
        if s is not None:
            s.free()
        stuecke[k] = neu[0]
        stuecke.extend(neu[1:])


def _teilen(stuecke, k, q, n, oben, eps, erzwingen=False) -> bool:
    """Stück k an der Ebene teilen: k = Innenseite, neues Stück hinten angehängt = Außenseite."""
    a = stuecke[k]
    innen, aussen = a.copy(), a.copy()
    fi = halbraum(innen, q, n, oben, eps)
    fa = halbraum(aussen, q, -np.asarray(n), oben, eps)
    if not erzwingen and (not fi or not fa):
        innen.free()
        aussen.free()
        return False
    a.free()
    stuecke[k] = innen if fi else None
    stuecke.append(aussen if fa else None)
    if not fi:
        innen.free()
    if not fa:
        aussen.free()
    return True


def stueck_daten(stuecke, op, oben) -> list:
    """Je Stück (lod0): Punkte, Schwerpunkt, Volumen, Auflagefläche (None für leere Stücke)."""
    daten = []
    for s in stuecke:
        if s is None or not len(s.faces):
            daten.append(None)
            continue
        V, F = _bm_dreiecke(s, oben)
        vol, c = sr.volumen_schwerpunkt(V, F)
        daten.append({"punkte": V, "schwerpunkt": c, "volumen": vol,
                      "auflage_normale": _huelle_normale(s, oben, c, float(op.get("aufrecht", 0.5)))
                      if op.get("kippen", True) else np.array([0, -1.0, 0])})
    return daten


def ruhelagen_planen(daten: list, op, ref, seed, weitere: list | None = None) -> list[dict]:
    """Ruhelagen aus den lod0-Stücken; ``weitere`` = je Stück Punkte der anderen Stufen (für die Abstände, damit
    sich auch gröbere Stufen nicht durchdringen)."""
    echte = []
    for i, d in enumerate(daten):
        if d is None:
            continue
        w = weitere[i] if weitere and i < len(weitere) else None
        echte.append(dict(d, huelle_punkte=np.concatenate([d["punkte"], w]) if w is not None and len(w) else d["punkte"]))
    lagen = sr.ruhelagen(echte, ref, op, seed)
    summe = sum(d["volumen"] for d in echte) or 1.0
    out, k = [], 0
    for d in daten:
        if d is None:
            out.append(None)
            continue
        out.append({"c": d["schwerpunkt"].tolist(), "R": lagen[k]["R"].tolist(), "t": lagen[k]["t"].tolist(),
                    "masse_anteil": d["volumen"] / summe})
        k += 1
    # Anteile auf 4 Stellen, Summe exakt 1
    werte = [o for o in out if o is not None]
    for o in werte:
        o["masse_anteil"] = round(o["masse_anteil"], 4)
    if werte:
        werte[int(np.argmax([o["masse_anteil"] for o in werte]))]["masse_anteil"] += round(1.0 - sum(o["masse_anteil"] for o in werte), 4)
        for o in werte:
            o["masse_anteil"] = round(o["masse_anteil"], 4)
    return out


def vorbereiten(quelle, z: dict, ref, oben: str, plan: dict | None):
    """Netz des Zustands bis vor das Ablegen: Auflösungsschnitte, Verformungen, ggf. Zerbrechen.
    Rückgabe (bm, stuecke | None, plan, eps)."""
    bm, diag = _bm_von(quelle)
    eps = diag * 1e-5
    stuecke = None
    for op in z["operationen"]:
        if op["art"] == "zerbrechen":
            stuecke, plan_neu = zerbrechen(bm, op, ref, z["seed"], oben, eps, (plan or {}).get("bruch"))
            if "bruch" not in (plan or {}):
                plan = dict(plan or {}, bruch=plan_neu, op=op)
            continue
        for q, n, box in sr.schnitte_fuer(op, ref):
            aufloesung_schneiden(bm, q, n, box, oben, eps)
        verformen(bm, op, ref, z["seed"], oben)
    return bm, stuecke, plan, eps


# ----------------------------------------------------------------------------
# Bruchkante, Objekte, Budget, Export
# ----------------------------------------------------------------------------
def kante_einfaerben(bm, me_quelle, kante: dict, art: str) -> str:
    """Bruchflächen (kt_bruch) einfärben. Rückgabe: benutzte Art (vertexfarbe|material|keine)."""
    import bpy
    br = bm.faces.layers.int.get("kt_bruch")
    bruch = [f for f in bm.faces if br is not None and f[br]]
    if art == "keine" or not bruch:
        return art
    if art == "vertexfarbe":
        lay = None
        if bm.loops.layers.color.keys():
            lay = bm.loops.layers.color[bm.loops.layers.color.keys()[0]]
            h = kante["farbe"].lstrip("#")          # Byte-Farben liefert bmesh als sRGB
            farbe = (*[int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], 1.0)
        else:
            if bm.loops.layers.float_color.keys():
                lay = bm.loops.layers.float_color[bm.loops.layers.float_color.keys()[0]]
            else:
                lay = bm.loops.layers.float_color.new("Col")
                for f in bm.faces:
                    for l in f.loops:
                        l[lay] = (1.0, 1.0, 1.0, 1.0)
            farbe = (*_linear(kante["farbe"]), 1.0)
        for f in bruch:
            for l in f.loops:
                l[lay] = farbe
        return art
    name = kante.get("material") or "Bruchkante"
    mats = [m.name if m else "" for m in me_quelle.materials]
    if name not in mats:
        m = bpy.data.materials.get(name)
        if m is None:
            m = bpy.data.materials.new(name)
            m.use_nodes = True
            bsdf = m.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (*_linear(kante["farbe"]), 1.0)
                bsdf.inputs["Roughness"].default_value = 0.9
                bsdf.inputs["Metallic"].default_value = 0.0
            m.diffuse_color = (*_linear(kante["farbe"]), 1.0)
        me_quelle.materials.append(m)
        mats.append(name)
    idx = mats.index(name)
    for f in bruch:
        f.material_index = idx
    return "material"


def objekt_aus_bm(bm, me_quelle, name: str, versatz_b=None):
    """bmesh → neues Objekt an Identität (Materialien wie die Quelle). versatz_b: Punkte um diesen Vektor verschieben
    (Blender-Achsen), z. B. −Schwerpunkt für Bruchstücke."""
    import bmesh
    import bpy
    from mathutils import Vector
    k = bm.copy()
    bmesh.ops.triangulate(k, faces=[f for f in k.faces if len(f.verts) > 3])
    if versatz_b is not None:
        bmesh.ops.translate(k, verts=list(k.verts), vec=Vector(versatz_b))
    me = bpy.data.meshes.new(name)
    k.to_mesh(me)
    k.free()
    for m in me_quelle.materials:
        me.materials.append(m)
    if len(me.color_attributes):
        me.color_attributes.active_color = me.color_attributes[0]
        try:
            me.color_attributes.render_color_index = 0
        except Exception:   # noqa: BLE001
            pass
    for a in ("kt_neu", "kt_bruch"):
        if a in me.attributes:
            me.attributes.remove(me.attributes[a])
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def vereinfachen(bm, grad: float = 1.0) -> None:
    """Hilfsschnitte, die nach dem Verformen eben geblieben sind, wieder auflösen (fast verlustfrei, spart Dreiecke
    vor dem Reduzieren). Material-, UV- und Bruchgrenzen bleiben (UV: sonst verschmelzen ebene Flächen aus
    verschiedenen Bereichen eines Textur-Atlas, und die Textur verschmiert)."""
    import bmesh
    try:
        bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(grad), use_dissolve_boundaries=False,
                                 verts=list(bm.verts), edges=list(bm.edges), delimit={"MATERIAL", "NORMAL", "UV"})
    except TypeError:   # ältere Blender ohne delimit-Satz
        bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(grad), use_dissolve_boundaries=False,
                                 verts=list(bm.verts), edges=list(bm.edges))


def auf_boden(objs, st_info, lagen, boden: float, oben: str) -> None:
    """Bruchstücke nach dem Reduzieren (das die Unterseite verschieben kann) wieder genau auf den Boden setzen:
    die Punkte im Knotenrahmen so verschieben, dass die Weltunterkante = Boden ist (Knotenlage bleibt)."""
    C = _C(oben)
    nach_name = {o.name: o for o in objs}
    lage_von = {f"Bruch_{i + 1:02d}": l for i, l in enumerate(lagen) if l is not None}
    for s in st_info:
        o = nach_name.get(s["name"])
        if o is None or not len(o.data.vertices):
            continue
        R = np.asarray(lage_von[s["name"]]["R"], float)
        t = np.asarray(lage_von[s["name"]]["t"], float)
        co = np.zeros(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", co)
        P = co.reshape(-1, 3) @ C.T                      # Datei, Knotenrahmen
        benutzt = np.zeros(len(P), bool)                 # lose Punkte (nach Decimate) zählen nicht
        for poly in o.data.polygons:
            benutzt[list(poly.vertices)] = True
        if not benutzt.any():
            continue
        y = (P[benutzt] @ R.T + t)[:, 1].min()
        if abs(y - boden) < 1e-6:
            continue
        P = P + R.T @ np.array([0.0, boden - y, 0.0])
        o.data.vertices.foreach_set("co", (P @ C).reshape(-1))
        o.data.update()


HALT = "kt_halt"


def _welt_bm(o, R, t, oben):
    """bmesh des Objekts in Weltlage (Blender) und die Matrix dorthin (Knotenrahmen R, t in Dateiachsen)."""
    import bmesh
    from mathutils import Matrix
    C = _C(oben)
    A = np.eye(4)
    A[:3, :3] = C.T @ R @ C
    A[:3, 3] = C.T @ t
    M = Matrix(A.tolist())
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.transform(M)
    return bm, M


def _lagen_von(lagen):
    return {f"Bruch_{i + 1:02d}": l for i, l in enumerate(lagen or []) if l is not None}


def auflage_merken(objs, lagen, oben: str, tol: float = 0.01) -> None:
    """Vor dem Reduzieren: Flächen von Bauteilen, die aufliegen (Kontakt zur größten Gruppe oder zum Boden), mit
    dem Flächenattribut kt_halt markieren. ``absacken`` senkt danach nur diese ab – was schon vorher frei lag (so
    entworfen), bleibt unberührt."""
    lv = _lagen_von(lagen)
    for o in objs:
        if not len(o.data.polygons):
            continue
        l = lv.get(o.name)
        bm, M = _welt_bm(o, np.asarray(l["R"], float) if l else np.eye(3), np.asarray(l["t"], float) if l else np.zeros(3), oben)
        lay = bm.faces.layers.int.get(HALT) or bm.faces.layers.int.new(HALT)
        boden = min(v.co.z for v in bm.verts)
        gruppen = kontaktgruppen(bm, tol)
        bm.faces.ensure_lookup_table()
        groesste = max(range(len(gruppen)), key=lambda i: len(gruppen[i])) if gruppen else -1
        for k, g in enumerate(gruppen):
            auf = k == groesste or min(v.co.z for i in g for v in bm.faces[i].verts) <= boden + tol
            for i in g:
                bm.faces[i][lay] = int(auf)
        bm.transform(M.inverted())
        bm.to_mesh(o.data)
        bm.free()


def halt_entfernen(objs) -> None:
    for o in objs:
        if HALT in o.data.attributes:
            o.data.attributes.remove(o.data.attributes[HALT])


def _absacken_bm(bm, boden_z: float, tol: float, max_fall: float = 0.1, streng: bool = True) -> int:
    """bmesh in Weltlage (Blender, Z oben): Kontaktgruppen, die weder den Boden noch den Rest berühren (z. B. ein Klotz,
    dessen Auflage das Reduzieren abgetragen hat), wieder anlegen. ``streng`` (ganzes Zustandsnetz): nur Gruppen mit
    kt_halt (lagen vor dem Reduzieren auf), höchstens ``max_fall`` weit an die nächste Stelle des Rests schieben.
    Sonst (Bruchstück): senkrecht absenken, bis sie aufliegen. Gibt die Zahl der bewegten Gruppen zurück."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    gruppen = kontaktgruppen(bm, tol)
    if len(gruppen) <= 1:
        return 0
    bm.faces.ensure_lookup_table()
    halt = bm.faces.layers.int.get(HALT)
    verts_g = [list({v for i in g for v in bm.faces[i].verts}) for g in gruppen]
    unten = [min(v.co.z for v in vs) for vs in verts_g]
    zahl = 0
    for k in sorted(range(len(gruppen)), key=lambda i: unten[i]):
        vs = verts_g[k]
        z0 = min(v.co.z for v in vs)
        if z0 <= boden_z + tol or len(gruppen[k]) == max(len(g) for g in gruppen):
            continue
        if streng and (halt is None or not any(bm.faces[i][halt] for i in gruppen[k])):
            continue                                  # lag schon vor dem Reduzieren nicht auf (so entworfen)
        rest = [f for i, g in enumerate(gruppen) if i != k for f in (bm.faces[j] for j in g)]
        idx = {v: n for n, v in enumerate({v for f in rest for v in f.verts})}
        baum = BVHTree.FromPolygons([v.co.copy() for v in idx], [[idx[v] for v in f.verts] for f in rest]) if rest else None
        if streng:                                    # ganzes Netz: an die nächste Stelle des Rests anlegen
            best = None
            for v in vs if baum is not None else []:
                r = baum.find_nearest(v.co, max_fall)
                if r[0] is not None and (best is None or r[3] < best[0]):
                    best = (r[3], r[0] - v.co)
            if best is not None and best[0] > 1e-5:
                for v in vs:
                    v.co += best[1]
                zahl += 1
            continue
        fall = z0 - boden_z
        if baum is not None:
            for v in vs:
                treffer = baum.ray_cast(v.co + Vector((0, 0, 1e-6)), Vector((0, 0, -1)), fall + 1e-6)
                if treffer[0] is not None:
                    fall = min(fall, treffer[3] - 1e-6)
        if tol < fall and (fall <= max_fall or not streng):
            for v in vs:
                v.co.z -= fall
            zahl += 1
    return zahl


def absacken(objs, st_info, lagen, oben: str, tol: float = 0.01) -> int:
    """Nach dem Reduzieren: schwebende Bauteile in den Stücken (bzw. im Zustandsnetz) absenken (_absacken_bm).
    st_info/lagen: Bruchstücke mit ihren Ruhelagen (None = ein Netz an Identität). Boden = Unterkante je Objekt."""
    lage_von = _lagen_von(lagen)
    zahl = 0
    for o in objs:
        if not len(o.data.polygons):
            continue
        l = lage_von.get(o.name)
        R = np.asarray(l["R"], float) if l else np.eye(3)
        t = np.asarray(l["t"], float) if l else np.zeros(3)
        bm, M = _welt_bm(o, R, t, oben)
        # Bruchstücke: alles im Stück, was frei schwebt, ist ein Artefakt → absenken; ganze Netze: nur, was vorher auflag
        n = _absacken_bm(bm, min(v.co.z for v in bm.verts), tol, streng=l is None)
        if n:
            bm.transform(M.inverted())
            bm.to_mesh(o.data)
            o.data.update()
            zahl += n
        bm.free()
    return zahl


def budget_halten(objs, budget: int | None, original_d: np.ndarray | None = None, oben: str = "+Y",
                  versatz: dict | None = None) -> dict | None:
    """Über dem Budget: reduzieren (reduzieren.objekte_reduzieren). Punkte, die unverändert wie im Original liegen,
    werden geschont (Gewicht 0,1) – reduziert wird vor allem dort, wo Hilfsschnitte, Bruchflächen und Verformung
    Punkte erzeugt haben. versatz: Objektname → Vektor (Datei), der die Objektpunkte in die Originallage bringt
    (Bruchstücke: + Schwerpunkt)."""
    if not budget:
        return None
    ist = g.dreiecke(objs)
    if ist <= budget:
        return None
    import reduzieren as rd
    fn = None
    if original_d is not None and len(original_d):
        from mathutils import kdtree
        kd = kdtree.KDTree(len(original_d))
        for i, p in enumerate(original_d):
            kd.insert(p, i)
        kd.balance()
        tol = 1e-5 * (float(np.linalg.norm(np.ptp(original_d, axis=0))) or 1.0)

        def fn(P, o=None):
            d = np.asarray((versatz or {}).get(o.name if o is not None else "", np.zeros(3)), float)
            return np.array([0.1 if kd.find(p + d)[2] <= tol else 1.0 for p in P])
    r = rd.objekte_reduzieren([o for o in objs if len(o.data.polygons)], int(budget), oben=oben, gewicht_fn=fn)
    import bmesh
    for o in objs:                                       # lose Punkte nach dem Decimate entfernen
        bm = bmesh.new()
        bm.from_mesh(o.data)
        lose = [v for v in bm.verts if not v.link_faces]
        if lose:
            bmesh.ops.delete(bm, geom=lose, context="VERTS")
            bm.to_mesh(o.data)
        bm.free()
    return {"vorher": ist, "nachher": r["dreiecke"], "hinweise": r["hinweise"]}


def exportieren(objs, pfad, oben="+Y"):
    import bpy
    g.normalen_nach_kantenwinkel(objs, WINKEL_HART)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    eig = bpy.ops.export_scene.gltf.get_rna_type().properties
    kw = dict(filepath=pfad, export_format="GLB", use_selection=True, export_yup=(oben == "+Y"), export_apply=False)
    if "export_normals" in eig:
        kw["export_normals"] = True
    if "export_vertex_color" in eig:
        kw["export_vertex_color"] = "ACTIVE"
    if "export_animations" in eig:
        kw["export_animations"] = False
    bpy.ops.export_scene.gltf(**kw)


# ----------------------------------------------------------------------------
# GLB zusammensetzen
# ----------------------------------------------------------------------------
def _trs_von(n: dict) -> dict:
    return {k: n[k] for k in ("matrix", "translation", "rotation", "scale") if k in n}


def _trs_aus_matrix(M: np.ndarray) -> dict:
    R = M[:3, :3]
    s = np.linalg.norm(R, axis=0)
    if np.allclose(s, 1.0, atol=1e-6) and np.linalg.det(R) > 0:
        out = {"translation": [round(float(x), 6) for x in M[:3, 3]], "rotation": sr.drehung_zu_quat(R)}
        if np.allclose(out["rotation"], [0, 0, 0, 1], atol=1e-9):
            out.pop("rotation")
        return out
    return {"matrix": [float(x) for x in M.T.reshape(-1)]}


def zusammensetzen(eingabe: str, ausgabe: str, basis_name: str, gebaut: list[dict], zerstoert_zustand: str,
                   hinweise: list) -> None:
    """gebaut: [{zustand, glb (temp), art: einzeln|bruch, stuecke: [{name, M (4×4 lokal zur Gruppe) | None}],
    extras}]. Vorhandene Knoten <basis>_<zustand> werden ersetzt."""
    j, b = gb.lesen(eingabe)
    nodes = j["nodes"]
    bi = gb.suchen(j, basis_name)
    bname = nodes[bi].get("name")
    e = gb.eltern(j)
    geschw = nodes[e[bi]].get("children", []) if bi in e else gb.wurzeln(j)
    neu_namen = {f"{bname}_{z['zustand']}" for z in gebaut}
    alt = {k for k in geschw if nodes[k].get("name") in neu_namen}
    if alt:
        hinweise.append("ersetzt: " + ", ".join(sorted(nodes[k]["name"] for k in alt)))
        gb.knoten_entfernen(j, alt)
        b = gb.aufraeumen(j, b)
        nodes = j["nodes"]
        bi = gb.suchen(j, basis_name)
        e = gb.eltern(j)
    eltern_i = e.get(bi)
    nodes[bi].setdefault("extras", {})
    if not isinstance(nodes[bi]["extras"], dict):
        nodes[bi]["extras"] = {}
    nodes[bi]["extras"]["zustand"] = "intakt"
    geschw = nodes[eltern_i].get("children", []) if eltern_i is not None else gb.wurzeln(j)
    for k in geschw:
        if nodes[k].get("name") == f"{bname}_zerstoert":
            ex = nodes[k].setdefault("extras", {})
            ex["zerstoert"] = True
            ex["zustand"] = zerstoert_zustand
            gb.sichtbarkeit_setzen(j, k, False)
    trs = _trs_von(nodes[bi])
    for z in gebaut:
        q_j, q_b = gb.lesen(z["glb"])
        cache: dict = {}
        mesh_von = gb.mesh_nach_name(q_j)
        name = f"{bname}_{z['zustand']}"
        extras = {"zustand": z["zustand"], **(z.get("extras") or {})}
        mat_ex = {z["bruch_material"]: {"platz": z["bruch_material"], "rolle": "bruchkante"}} if z.get("bruch_material") else None
        if z["art"] == "einzeln":
            knoten = {"name": name, **trs, "extras": extras}
            if "Z" in mesh_von:
                knoten["mesh"] = gb.netz_uebernehmen(j, b, q_j, q_b, mesh_von["Z"], cache, name=name, material_extras=mat_ex)
            ki = gb.knoten_anhaengen(j, knoten, eltern_i)
        else:
            ki = gb.knoten_anhaengen(j, {"name": name, **trs, "extras": extras}, eltern_i)
            for s in z["stuecke"]:
                kn = {"name": s["name"], **_trs_aus_matrix(np.asarray(s["M"], float)),
                      "extras": {"bruchstueck": True, "masse_anteil": s["masse_anteil"]}}
                if s["name"] in mesh_von:
                    kn["mesh"] = gb.netz_uebernehmen(j, b, q_j, q_b, mesh_von[s["name"]], cache,
                                                     name=f"{name}_{s['name']}", material_extras=mat_ex)
                gb.knoten_anhaengen(j, kn, ki)
        gb.sichtbarkeit_setzen(j, ki, False)
    gb.schreiben(ausgabe, j, b)


# ----------------------------------------------------------------------------
# Hauptlauf
# ----------------------------------------------------------------------------
def zustand_bauen(quelle, z: dict, ref, oben: str, kante: dict, kante_art: str, lod: int, plan: dict | None,
                  Mb_b: np.ndarray, tmp: str, budget_spec) -> tuple[dict, dict | None, list]:
    """Einen Zustand für eine Stufe bauen und als temporäre GLB exportieren."""
    import bpy
    hinweise = []
    bm, stuecke, plan, eps = vorbereiten(quelle, z, ref, oben, plan)
    if stuecke is not None and plan.get("lagen") is None:
        plan["lagen"] = ruhelagen_planen(stueck_daten(stuecke, plan["op"], oben), plan["op"], ref, z["seed"])
    if stuecke is None:
        vereinfachen(bm)
    Mb_inv = np.linalg.inv(Mb_b)
    objs = []
    if stuecke is None:
        if np.allclose(Mb_b, np.eye(4)):
            k = bm
        else:
            k = bm.copy()
            k.transform(__import__("mathutils").Matrix(Mb_inv.tolist()))
        kante_einfaerben(k, quelle.data, kante, kante_art)
        objs.append(objekt_aus_bm(k, quelle.data, "Z"))
        if k is not bm:
            k.free()
        info = {"art": "einzeln"}
    else:
        C = _C(oben)
        st_info = []
        for i, (s, lage) in enumerate(zip(stuecke, plan["lagen"])):
            name = f"Bruch_{i + 1:02d}"
            if lage is None:
                continue                          # in lod0 leer: gibt es nicht
            if s is not None and len(s.faces):
                vereinfachen(s)
            R = np.asarray(lage["R"], float)
            c = np.asarray(lage["c"], float)
            t = np.asarray(lage["t"], float)
            versatz_d = -c
            if s is not None and len(s.faces):
                if lod > 0:                         # eigene Stufe auf den Boden setzen (Lage bleibt die aus lod0)
                    P = _bm_punkte_datei(s, oben)
                    y = ((P - c) @ R.T + t)[:, 1].min()
                    versatz_d = -c + R.T @ np.array([0.0, float(ref[0][1]) - y, 0.0])
                kante_einfaerben(s, quelle.data, kante, kante_art)
                objs.append(objekt_aus_bm(s, quelle.data, name, (C.T @ versatz_d).tolist()))
            W = np.eye(4)
            W[:3, :3] = R
            W[:3, 3] = t
            Mb_d = np.eye(4)
            Mb_d[:3, :3] = C @ Mb_b[:3, :3] @ C.T
            Mb_d[:3, 3] = C @ Mb_b[:3, 3]
            st_info.append({"name": name, "M": (np.linalg.inv(Mb_d) @ W).tolist(), "masse_anteil": lage["masse_anteil"]})
        for s in stuecke:
            if s is not None:
                s.free()
        info = {"art": "bruch", "stuecke": st_info}
    bm.free()
    original = _datei([v.co[:] for v in quelle.data.vertices], oben) if np.allclose(Mb_b, np.eye(4)) else None
    versatz = ({f"Bruch_{i + 1:02d}": l["c"] for i, l in enumerate(plan["lagen"]) if l is not None}
               if stuecke is not None else None)
    lagen_ab = plan["lagen"] if stuecke is not None else None
    mit_halt = bool(objs) and (stuecke is not None or np.allclose(Mb_b[:3, :3], np.eye(3)))
    if mit_halt and stuecke is None and (g.dreiecke(objs) > (sr.budget_von(z.get("budget") or budget_spec, lod) or 10 ** 9)):
        auflage_merken(objs, lagen_ab, oben)
    red = budget_halten(objs, sr.budget_von(z.get("budget") or budget_spec, lod), original, oben, versatz)
    if red:
        hinweise.append(f"{z['name']} lod{lod}: auf Budget reduziert {red['vorher']} → {red['nachher']}")
    if stuecke is not None:
        auf_boden(objs, info["stuecke"], plan["lagen"], float(ref[0][1]), oben)
    if (red or stuecke is not None) and mit_halt:
        n_ab = absacken(objs, info.get("stuecke"), lagen_ab, oben)
        if n_ab:
            hinweise.append(f"{z['name']} lod{lod}: {n_ab} Bauteil(e) nach dem Reduzieren auf ihre Auflage abgesenkt")
    halt_entfernen(objs)
    pfad = os.path.join(tmp, f"{z['name']}_lod{lod}.glb")
    if objs:
        exportieren(objs, pfad, oben)
    else:
        gb.schreiben(pfad, {"asset": {"version": "2.0"}, "scenes": [{"nodes": []}], "scene": 0, "nodes": []}, b"")
    info.update({"zustand": z["name"], "glb": pfad, "dreiecke": g.dreiecke(objs) if objs else 0,
                 "extras": {"knetomati": {"schaden": {"seed": z["seed"], "operationen": z["operationen"]}}}})
    if kante_art == "material":
        info["bruch_material"] = kante.get("material") or "Bruchkante"
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)
    return info, plan, hinweise


def _bruch_zustaende(spec, vorhanden, bname):
    return [z for z in spec["zustaende"] if any(o["art"] == "zerbrechen" for o in z["operationen"])
            and not (z["name"] == spec["zerstoert_zustand"] and f"{bname}_zerstoert" in vorhanden)]


def bruch_vorlauf(spec, ein, oben, plaene) -> tuple:
    """Bei mehreren Stufen: die Bruchstücke aller Stufen vorab schneiden, damit die Ruhelagen (aus lod0) so weit
    auseinanderliegen, dass sich auch gröbere Stufen nicht durchdringen. Füllt ``plaene``; gibt (ref, basis) zurück."""
    ref, basis_name = None, None
    daten0, weitere = {}, {}
    for lod_key, pfad in ein.items():
        lod = int(str(lod_key).replace("lod", ""))
        j, _ = gb.lesen(pfad)
        bi = basis_finden(j, spec.get("basis") or basis_name)
        basis_name = basis_name or gb.pfad_von(j, bi)
        bname = j["nodes"][bi].get("name")
        zs = _bruch_zustaende(spec, {n.get("name") for n in j.get("nodes", [])}, bname)
        if not zs:
            if lod == 0:
                quelle, _ = quelle_laden(pfad, bname)
                V = _datei([v.co[:] for v in quelle.data.vertices], oben)
                return (V.min(0), V.max(0)), basis_name
            continue
        quelle, _ = quelle_laden(pfad, bname)
        if ref is None:
            V = _datei([v.co[:] for v in quelle.data.vertices], oben)
            ref = (V.min(0), V.max(0))
        for z in zs:
            bm, stuecke, plan, _ = vorbereiten(quelle, z, ref, oben, plaene.get(z["name"]))
            plaene[z["name"]] = plan
            if lod == 0:
                daten0[z["name"]] = stueck_daten(stuecke, plan["op"], oben)
            else:
                for i, s in enumerate(stuecke):
                    weitere.setdefault(z["name"], [[] for _ in stuecke])
                    if s is not None and len(s.verts):
                        weitere[z["name"]][i].append(_bm_punkte_datei(s, oben))
            for s in stuecke:
                if s is not None:
                    s.free()
            bm.free()
    for z in spec["zustaende"]:
        if z["name"] in daten0:
            w = [np.concatenate(x) if x else None for x in weitere.get(z["name"], [])]
            plaene[z["name"]]["lagen"] = ruhelagen_planen(daten0[z["name"]], plaene[z["name"]]["op"], ref, z["seed"], w)
    return ref, basis_name


def schaden_bauen(spec: dict) -> dict:
    spec = sr.spec_normalisieren(spec)
    oben = spec.get("oben") or "+Y"
    ein = eingaben(spec)
    aus = spec.get("ausgabe")
    if not aus:
        raise ValueError("ausgabe fehlt")
    os.makedirs(aus, exist_ok=True)
    hinweise, dateien = [], {}
    ref = None
    plaene: dict = {}
    ergebnis_z: dict = {}
    basis_name = None
    if len(ein) > 1:
        ref, basis_name = bruch_vorlauf(spec, ein, oben, plaene)
    with tempfile.TemporaryDirectory(prefix="schaden_") as tmp:
        for lod_key, pfad in ein.items():
            lod = int(str(lod_key).replace("lod", ""))
            j, _ = gb.lesen(pfad)
            bi = basis_finden(j, spec.get("basis") or basis_name)
            basis_name = basis_name or gb.pfad_von(j, bi)
            bname = j["nodes"][bi].get("name")
            vorhanden = {n.get("name") for n in j.get("nodes", [])}
            quelle, Mb = quelle_laden(pfad, bname)
            if ref is None:
                V = _datei([v.co[:] for v in quelle.data.vertices], oben)
                ref = (V.min(0), V.max(0))
            kante = spec["bruchkante"]
            kante_art = kante["art"]
            if kante_art == "auto":
                kante_art = "vertexfarbe" if len(quelle.data.color_attributes) else "material"
            gebaut = []
            for z in spec["zustaende"]:
                if z["name"] == spec["zerstoert_zustand"] and f"{bname}_zerstoert" in vorhanden:
                    if lod == 0:
                        hinweise.append(f"{z['name']}: vorhandener {bname}_zerstoert gilt als dieser Zustand – nicht doppelt angelegt")
                    continue
                info, plan, h = zustand_bauen(quelle, z, ref, oben, kante, kante_art, lod, plaene.get(z["name"]),
                                              Mb, tmp, spec.get("budget"))
                plaene[z["name"]] = plan
                hinweise += h
                gebaut.append(info)
                ergebnis_z.setdefault(z["name"], {"dreiecke": {}})["dreiecke"][f"lod{lod}"] = info["dreiecke"]
                if info["art"] == "bruch":
                    ergebnis_z[z["name"]]["bruchstuecke"] = len(info["stuecke"])
            ziel = os.path.join(aus, os.path.basename(pfad))
            zusammensetzen(pfad, ziel, basis_name, gebaut, spec["zerstoert_zustand"], hinweise)
            dateien[f"lod{lod}"] = ziel
    from core.dienste import schaden as cs
    zj = cs.json_schreiben(os.path.join(aus, "zustaende.json"), cs.messen(dateien, spec.get("uebergaenge")))
    pruefung = cs.pruefen(dateien, json.loads(open(zj, encoding="utf-8").read()), spec.get("budget"))
    return {"dateien": dateien, "zustaende_json": str(zj), "basis": basis_name, "zustaende": ergebnis_z,
            "referenz": {"min": [round(float(x), 4) for x in ref[0]], "max": [round(float(x), 4) for x in ref[1]]},
            "pruefung": {"ok": pruefung["ok"], "fehler": pruefung["fehler"], "hinweise": pruefung["hinweise"]},
            "hinweise": hinweise}


# ----------------------------------------------------------------------------
# Für Bausteine: ein Objekt verformen (ohne Zerbrechen)
# ----------------------------------------------------------------------------
def glatt_schattieren(o, winkel_grad: float = 35.0) -> None:
    """Glatt schattieren, Kanten mit mehr als ``winkel_grad`` zwischen den Flächen bleiben hart."""
    import math
    import bmesh
    grenze = math.radians(float(winkel_grad))
    bm = bmesh.new()
    bm.from_mesh(o.data)
    for f in bm.faces:
        f.smooth = True
    for e in bm.edges:
        e.smooth = not (len(e.link_faces) != 2 or e.calc_face_angle(0.0) > grenze)
    bm.to_mesh(o.data)
    bm.free()


def objekt_verformen(o, schaden: dict, oben: str = "+Y") -> dict:
    """Verformt das Blender-Objekt ``o`` (Netz an Identität, Z oben) nach ``schaden`` = {"seed": n, "operationen": [...]}
    (stauchen, umknicken, eindruecken; Referenz = Hülle des Objekts). Für bausteine.py (Parameter ``schaden``).

    Optional ``glatt``: true bzw. ``glatt_winkel`` (Grad, Standard 35): danach glatt schattieren, Kanten über dem Winkel
    bleiben hart – sonst zeichnen sich die Hilfsschnitte der Dellen als helle Kacheln ab.
    Mit gebackener Textur (patina.backen) erst backen, dann verformen: Die Textur liegt dann auf dem unverformten Netz,
    und die Hilfsschnitte übernehmen die UV interpoliert (UV-Ebenen bleiben erhalten)."""
    ops = [sr.operation_normalisieren(x) for x in (schaden or {}).get("operationen") or []]
    winkel = (schaden or {}).get("glatt_winkel")
    if winkel is None and (schaden or {}).get("glatt"):
        winkel = 35.0
    if winkel is not None and not (isinstance(winkel, (int, float)) and not isinstance(winkel, bool) and 0 < winkel <= 180):
        raise ValueError("glatt_winkel muss eine Zahl zwischen 0 und 180 (Grad) sein")
    if any(x["art"] == "zerbrechen" for x in ops):
        raise ValueError("schaden im Baustein: zerbrechen geht nur über schaden.py auf der fertigen GLB")
    seed = int((schaden or {}).get("seed", 1))
    bm, diag = _bm_von(o)
    eps = diag * 1e-5
    V = _bm_punkte_datei(bm, oben)
    ref = (V.min(0), V.max(0))
    for op in ops:
        for q, n, box in sr.schnitte_fuer(op, ref):
            aufloesung_schneiden(bm, q, n, box, oben, eps)
        verformen(bm, op, ref, seed, oben)
    vorher = g.dreiecke([o])
    for a in ("kt_neu", "kt_bruch"):
        lay = bm.edges.layers.int.get(a) if a == "kt_neu" else bm.faces.layers.int.get(a)
        if lay is not None:
            (bm.edges if a == "kt_neu" else bm.faces).layers.int.remove(lay)
    bm.to_mesh(o.data)
    bm.free()
    if winkel is not None:
        glatt_schattieren(o, winkel)
    return {"operationen": [x["art"] for x in ops], "seed": seed, "dreiecke_vorher": vorher, "dreiecke": g.dreiecke([o]),
            "glatt_winkel": winkel}


def main():
    a = g.argumente()
    if not a:
        raise ValueError("Aufruf: blender -b --python schaden.py -- <spec.json>")
    roh = a[0]
    if not roh.lstrip().startswith("{"):
        with open(roh, encoding="utf-8") as f:
            roh = f.read()
    g.ergebnis(schaden_bauen(json.loads(roh)))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        g.fehler_beenden(e)
