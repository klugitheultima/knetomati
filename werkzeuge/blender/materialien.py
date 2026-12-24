"""Materialplätze: Vertexfarben clustern, benannten Plätzen zuordnen, Materialien anlegen, GLB mit extras exportieren.
Aufruf: blender -b --python materialien.py -- <glb_ein> <glb_aus> <konfig.json> [oben=+Y]

konfig.json:
  {"plaetze": [{"name","gruppe","rolle","farbe","erkennung":[{"farbe"|"lab","toleranz"}],"rauheit","metall",
                "emission","emission_staerke","umfaerbbar",
                "bevorzugt_duenn","flaechig","hoehe":[lo,hi],"normale":"oben|seite|unten","geo_gewicht"}],
   "optionen": {"puffer": 2, "glaetten": true, "verschmelzen": 7.0, "glaetten_anteil": 1.0, "glaetten_durchgaenge": 2, "vertexfarben": "entfernen"|"behalten", "seed": 1, "kein_farbe": "#808080",
                "geometrie": true, "bereiche": true, "knickwinkel": 40.0,
                "inseln_min_anteil": 0.0, "inseln_min_flaeche": 0.0, "inseln_teil_anteil": 0.15, "inseln_farbschutz": 12.0,
                "teil_mehrheit": false | true | 0.6, "teil_knickwinkel": 40.0,
                "bereichsregeln": [{"platz": "Team", "art": "box", "min": [..], "max": [..], "richtung": [0,0,-1], "winkel": 45}],
                "farben_aus": "<glb mit Vertexfarben>"}}
  Glättung kleiner Inseln (Schwelle 0 = aus; Standard nur sanft: Flecken unter 15 % eines ebenen Bereichs mit
    ähnlicher Farbe): zusammenhängende Flächen eines Materials unter der Mindestgröße
    (Anteil an der Gesamtfläche, absolute Fläche in Modelleinheiten² oder Anteil am ebenen Bereich, in dem sie liegen)
    übernehmen das Material des Nachbarn mit der längsten gemeinsamen Grenze. `inseln_farbschutz` (Lab-Abstand, 0 = aus):
    nur zu einem Material mit ähnlicher mittlerer Farbe, andersfarbige Kleinteile bleiben.
  teil_mehrheit: je ebenem Bereich (Knickwinkel `teil_knickwinkel`) gewinnt das Material mit der meisten Fläche
    (true = ab 50 %, Zahl = Mindestanteil). Ohne Farbprüfung, daher aus, wenn nicht gesetzt.
  bereichsregeln: Zonen -> Platz, Bereiche wie bei den Trennregeln (`_trennen.py`, Datei-Koordinaten, relativ, und, ohne)
    plus optional `richtung`/`winkel` (Normalenfilter). Spätere Regeln gewinnen; die Glättung ändert sie nicht.
  farben_aus: Farben aus einer anderen GLB (je Fläche die nächstgelegene Fläche dort). So behält eine Version mit
    Materialien ihre eigene Geometrie (Normalen), die Farben kommen aus der Farbquelle.
Ergebnis: {zuordnung:[{platz,gruppe,rolle,gefunden,flaechen,anteil,farbe_mittel,umfaerbbar}], cluster:[…], warnungen:[…], …}
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import _farben as fb
import _gemeinsam as g
import _trennen as tr


def _farbe_flaechen(me):
    """Mittlere Farbe je Fläche (lineares RGB) und Flächeninhalt. Ohne Vertexfarben: None."""
    attr = me.color_attributes.active_color or (me.color_attributes[0] if len(me.color_attributes) else None)
    nf = len(me.polygons)
    start = np.zeros(nf, dtype=np.int64)
    me.polygons.foreach_get("loop_start", start)
    nl = len(me.loops)
    von = np.repeat(np.arange(nf), np.diff(np.append(start, nl)))
    flaeche = np.zeros(nf, dtype=np.float64)
    me.polygons.foreach_get("area", flaeche)
    if attr is None:
        return None, flaeche, start, von
    roh = np.zeros(len(attr.data) * 4, dtype=np.float32)
    attr.data.foreach_get("color", roh)
    roh = roh.reshape(-1, 4)[:, :3].astype(np.float64)
    if attr.domain == "POINT":   # Punktdomäne -> Ecken
        vi = np.zeros(nl, dtype=np.int64)
        me.loops.foreach_get("vertex_index", vi)
        roh = roh[vi]
    summe = np.zeros((nf, 3))
    for c in range(3):
        summe[:, c] = np.bincount(von, weights=roh[:, c], minlength=nf)
    zahl = np.maximum(np.bincount(von, minlength=nf), 1)
    return summe / zahl[:, None], flaeche, start, von


def _farben_aus_datei(pfad: str, objs, oben: str):
    """Mittlere Flächenfarbe je Objekt aus einer anderen GLB: je Fläche die Farbe der nächstgelegenen Fläche dort
    (BVH, Flächenmitte). Die fremden Objekte werden danach wieder entfernt."""
    import math
    import bpy
    import mathutils
    from mathutils.bvhtree import BVHTree
    vorher = set(o.name for o in bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=pfad)
    neu = [o for o in bpy.data.objects if o.name not in vorher]
    netze = [o for o in neu if o.type == "MESH"]
    if not netze:
        raise RuntimeError(f"farben_aus: keine Netze in {pfad}")
    if oben == "+Z":
        rot = mathutils.Matrix.Rotation(-math.radians(90), 4, "X")
        for o in neu:
            if o.parent is None:
                o.matrix_world = rot @ o.matrix_world
        bpy.context.view_layer.update()
    verts, polys, farben, off = [], [], [], 0
    for o in netze:
        me = o.data
        mw = np.array(o.matrix_world)
        co = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3]
        verts.append(co)
        for p in me.polygons:
            polys.append([off + int(v) for v in p.vertices])
        off += len(co)
        f = _farbe_flaechen(me)[0]
        if f is None:
            raise RuntimeError(f"farben_aus: {pfad} hat keine Vertexfarben")
        farben.append(f)
    V, F = np.concatenate(verts), np.concatenate(farben)
    baum = BVHTree.FromPolygons([tuple(v) for v in V.tolist()], polys)
    aus = []
    for o in objs:
        me = o.data
        c = np.zeros(len(me.polygons) * 3)
        me.polygons.foreach_get("center", c)
        idx = np.zeros(len(me.polygons), dtype=np.int64)
        for i, p in enumerate(c.reshape(-1, 3)):
            r = baum.find_nearest(mathutils.Vector(p))
            idx[i] = r[2] if r[2] is not None else 0
        aus.append(F[idx])
    for o in neu:
        bpy.data.objects.remove(o, do_unlink=True)
    return aus


def _material_namen(objs) -> list[str]:
    """Name des bisherigen Materials je Fläche (alle Objekte hintereinander), für Bereichsregeln der Art material."""
    namen = []
    for o in objs:
        me = o.data
        mi = np.zeros(len(me.polygons), dtype=np.int64)
        me.polygons.foreach_get("material_index", mi)
        mats = [m.name if m else "" for m in me.materials]
        namen.extend(mats[i] if 0 <= i < len(mats) else "" for i in mi.tolist())
    return namen


def _geometrie(objs, nachbarn_je_objekt, teile):
    """Geometrie je Fläche (alle Objekte hintereinander): Normale, Höhe 0..1, Dünnheit 0..1, Insel, Bereich-Eingaben.
    Dicke = Strahl von der Flächenmitte nach innen bis zur Gegenseite (BVH), relativ zur Modelldiagonale."""
    from mathutils.bvhtree import BVHTree
    verts, polys, off = [], [], 0
    for o in objs:
        me = o.data
        co = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        verts.append(co.reshape(-1, 3))
        for p in me.polygons:
            polys.append([off + int(v) for v in p.vertices])
        off += len(me.vertices)
    V = np.concatenate(verts)
    lo, hi = V.min(0), V.max(0)
    diag = float(np.linalg.norm(hi - lo)) or 1.0
    baum = BVHTree.FromPolygons([tuple(v) for v in V.tolist()], polys)
    normalen, mitten, flaechen = [], [], []
    for o in objs:
        me = o.data
        n = np.zeros(len(me.polygons) * 3)
        c = np.zeros(len(me.polygons) * 3)
        a = np.zeros(len(me.polygons))
        me.polygons.foreach_get("normal", n)
        me.polygons.foreach_get("center", c)
        me.polygons.foreach_get("area", a)
        normalen.append(n.reshape(-1, 3))
        mitten.append(c.reshape(-1, 3))
        flaechen.append(a)
    N, C, A = np.concatenate(normalen), np.concatenate(mitten), np.concatenate(flaechen)
    eps = diag * 1e-4
    dicke = np.full(len(N), diag)
    from mathutils import Vector
    for i in range(len(N)):
        r = baum.ray_cast(Vector(C[i] - N[i] * eps), Vector(-N[i]), diag)
        if r[0] is not None:
            dicke[i] = r[3] + eps
    hoehe = (C[:, 2] - lo[2]) / ((hi[2] - lo[2]) or 1.0)
    duenn = fb.duenn_wert(dicke / diag)
    # Insel- und Bereichsnummern (je Objekt, dann fortlaufend)
    insel, bereich, nb_alle, pos0, i0, b0 = [], [], [], 0, 0, 0
    for o, nb, t in zip(objs, nachbarn_je_objekt, teile):
        me = o.data
        nf = len(me.polygons)
        vi = np.zeros(len(me.loops), dtype=np.int64)
        me.loops.foreach_get("vertex_index", vi)
        co = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        sw = fb.schweissen(co.reshape(-1, 3))
        ins = fb.inseln(sw[vi], t[3], nf)
        ber = fb.bereiche(nb, N[pos0:pos0 + nf], KNICK[0])
        insel.append(ins + i0)
        bereich.append(ber + b0)
        i0 += int(ins.max()) + 1 if nf else 0
        b0 += int(ber.max()) + 1 if nf else 0
        nb_alle.extend(x + pos0 for x in nb)
        pos0 += nf
    insel, bereich = np.concatenate(insel), np.concatenate(bereich)
    # Teilgröße: kleine Inseln (< 2 % der Fläche) gelten als Anbauteil, auch wenn die Dicke es nicht zeigt
    if insel.max() > 0:
        anteil = np.bincount(insel, weights=A) / (A.sum() or 1.0)
        klein = np.clip((0.04 - anteil[insel]) / 0.03, 0.0, 1.0) * 0.6
        duenn = np.maximum(duenn, klein)
    # eine Runde Nachbarmittel gegen Rauschen
    gl = duenn.copy()
    for f, nb in enumerate(nb_alle):
        if len(nb):
            gl[f] = 0.5 * duenn[f] + 0.5 * duenn[nb].mean()
    return {"normale": N, "hoehe": hoehe, "duenn": gl, "insel": insel, "bereich": bereich, "nachbarn": nb_alle,
            "flaeche": A, "diag": diag}


KNICK = [40.0]



def _material(name: str, platz: dict, bpy):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    farbe = fb.hex_zu_srgb(platz.get("farbe") or "#808080")
    lin = fb.srgb_zu_linear(farbe)
    mat.diffuse_color = (*lin, 1.0)
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
        bsdf.inputs["Roughness"].default_value = float(platz.get("rauheit", 0.8))
        bsdf.inputs["Metallic"].default_value = float(platz.get("metall", 0.0))
        if platz.get("emission"):
            e = fb.srgb_zu_linear(fb.hex_zu_srgb(platz["emission"]))
            bsdf.inputs["Emission Color"].default_value = (*e, 1.0)
            bsdf.inputs["Emission Strength"].default_value = float(platz.get("emission_staerke") or 1.0)
        else:
            bsdf.inputs["Emission Strength"].default_value = 0.0
    kn = {"platz": platz["name"], "gruppe": platz.get("gruppe", ""), "rolle": platz.get("rolle", "fest")}
    if platz.get("umfaerbbar"):   # "team" | "fraktion"
        kn["umfaerbbar"] = platz["umfaerbbar"]
        kn["blankofarbe"] = platz.get("farbe") or "#c8c8c8"
    mat["knetomati"] = kn
    return mat


def _leere_materialien_anhaengen(pfad: str, plaetze: list[dict]) -> None:
    """Der glTF-Export schreibt nur benutzte Materialien. Plätze ohne Fläche werden als leere Materialien
    (ohne Primitive) in die GLB geschrieben, damit das Spiel den Platz über den Namen findet."""
    import struct
    with open(pfad, "rb") as f:
        roh = f.read()
    laenge_j, _ = struct.unpack_from("<II", roh, 12)
    j = json.loads(roh[20:20 + laenge_j].decode("utf-8"))
    rest = roh[20 + laenge_j:]
    mats = j.setdefault("materials", [])
    vorhanden = {m.get("name") for m in mats}
    for p in plaetze:
        if p["name"] in vorhanden:
            continue
        lin = [float(x) for x in fb.srgb_zu_linear(fb.hex_zu_srgb(p.get("farbe") or "#808080"))]
        m = {"name": p["name"], "pbrMetallicRoughness": {"baseColorFactor": [*lin, 1.0], "metallicFactor": float(p.get("metall", 0.0)),
                                                         "roughnessFactor": float(p.get("rauheit", 0.8))}}
        kn = {"platz": p["name"], "gruppe": p.get("gruppe", ""), "rolle": p.get("rolle", "fest"), "leer": True}
        if p.get("umfaerbbar"):
            kn["umfaerbbar"] = p["umfaerbbar"]
            kn["blankofarbe"] = p.get("farbe") or "#c8c8c8"
        m["extras"] = {"knetomati": kn}
        if p.get("emission"):
            m["emissiveFactor"] = [float(x) for x in fb.srgb_zu_linear(fb.hex_zu_srgb(p["emission"]))]
            st = float(p.get("emission_staerke") or 1.0)
            if st != 1.0:
                m.setdefault("extensions", {})["KHR_materials_emissive_strength"] = {"emissiveStrength": st}
                if "KHR_materials_emissive_strength" not in j.setdefault("extensionsUsed", []):
                    j["extensionsUsed"].append("KHR_materials_emissive_strength")
        mats.append(m)
    jb = json.dumps(j, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    jb += b" " * (-len(jb) % 4)
    gesamt = 12 + 8 + len(jb) + len(rest)
    with open(pfad, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, gesamt) + struct.pack("<II", len(jb), 0x4E4F534A) + jb + rest)


def _exportieren(pfad: str, oben: str, behalten: bool) -> None:
    import bpy
    bpy.ops.object.select_all(action="DESELECT")
    for o in g.netze():
        o.select_set(True)
    eig = bpy.ops.export_scene.gltf.get_rna_type().properties
    kw = dict(filepath=pfad, export_format="GLB", use_selection=True, export_yup=(oben == "+Y"), export_apply=False)
    if "export_normals" in eig:
        kw["export_normals"] = True
    if "export_extras" in eig:
        kw["export_extras"] = True   # Material-extras (knetomati.umfaerbbar) mitnehmen
    if "export_vertex_color" in eig:
        kw["export_vertex_color"] = "ACTIVE" if behalten else "NONE"
    bpy.ops.export_scene.gltf(**kw)


def main():
    import bpy
    a = g.argumente()
    ein, aus, konfig_pfad = a[0], a[1], a[2]
    oben = a[3] if len(a) > 3 else "+Y"
    with open(konfig_pfad, encoding="utf-8") as f:
        konfig = json.load(f)
    plaetze = konfig.get("plaetze") or []
    opt = konfig.get("optionen") or {}
    if not plaetze:
        raise ValueError("Keine Materialplätze angegeben.")
    objs = g.szene_leeren_und_laden(ein, oben)
    g.transformationen_anwenden(objs)

    teile = []   # je Objekt: (farben, flaeche, start, von)
    for o in objs:
        teile.append(_farbe_flaechen(o.data))
    if opt.get("farben_aus"):
        fremd = _farben_aus_datei(str(opt["farben_aus"]), objs, oben)
        teile = [(f, t[1], t[2], t[3]) for f, t in zip(fremd, teile)]
    alte_materialien = _material_namen(objs)
    warn = []
    gesamt_f = sum(len(o.data.polygons) for o in objs)
    ohne_farbe = [t[0] is None for t in teile]
    if all(ohne_farbe):
        warn.append("Das Modell hat keine Vertexfarben: alle Flächen gehen an den ersten Platz.")
    farben = np.concatenate([t[0] if t[0] is not None else np.tile(fb.srgb_zu_linear(fb.hex_zu_srgb(opt.get("kein_farbe", "#808080"))), (len(t[1]), 1))
                             for t in teile])
    flaeche = np.concatenate([t[1] for t in teile])
    lab = fb.linear_zu_lab(farben)
    k = min(len(plaetze) + int(opt.get("puffer", 2)), 12)
    zentren, labels = fb.kmeans(lab, flaeche, k, seed=int(opt.get("seed", 1)))
    zentren, labels = fb.cluster_verschmelzen(zentren, labels, flaeche, float(opt.get("verschmelzen", 7.0)))
    summe = flaeche.sum() or 1.0
    anteile = np.array([flaeche[labels == c].sum() / summe for c in range(len(zentren))])
    z = fb.zuordnen(zentren, anteile, plaetze)
    warn += [w for w in z["warnungen"] if "nicht gefunden" not in w]

    # Nachbarflächen je Objekt (einmal), daraus Geometrie-Merkmale
    nachbarn_obj = []
    for o, t in zip(objs, teile):
        me = o.data
        vi = np.zeros(len(me.loops), dtype=np.int64)
        me.loops.foreach_get("vertex_index", vi)
        co = np.zeros(len(me.vertices) * 3, dtype=np.float64)
        me.vertices.foreach_get("co", co)
        nachbarn_obj.append(fb.flaechen_nachbarn(co.reshape(-1, 3), vi, t[3], t[2], len(me.polygons)))
    geometrie = bool(opt.get("geometrie", True))
    KNICK[0] = float(opt.get("knickwinkel", 40.0))
    geo = _geometrie(objs, nachbarn_obj, teile)
    kosten = fb.flaechen_kosten(labels, z, plaetze, geo["duenn"], geo["hoehe"], geo["normale"][:, 2], geometrie)
    label_platz = kosten.argmin(1) if len(labels) else np.zeros(0, dtype=int)
    neu_labels = label_platz.copy()

    # Bereichsregeln (Zonen -> Platz): fest, die Glättung ändert sie nicht
    regel_platz = np.full(len(neu_labels), -1, dtype=int)
    regel_bericht = []
    if opt.get("bereichsregeln"):
        Cb = np.concatenate([np.array([p.center[:] for p in o.data.polygons]).reshape(-1, 3) for o in objs])
        P = tr.zu_datei(Cb, oben)
        Nd = tr.zu_datei(geo["normale"], oben)
        alle = np.concatenate([np.array([v.co[:] for v in o.data.vertices]).reshape(-1, 3) for o in objs])
        ad = tr.zu_datei(alle, oben)
        bmin, bmax = ad.min(0), ad.max(0)
        regeln = fb.bereichsregeln_vorbereiten(opt["bereichsregeln"], [p["name"] for p in plaetze], bmin, bmax, oben)
        regel_platz, regel_bericht = fb.bereichsregeln_anwenden(regeln, P, flaeche, Nd, oben, bmin, bmax,
                                                                {"material": alte_materialien, "farbe_lab": lab})
        for r in regel_bericht:
            r["platz"] = plaetze[r["platz"]]["name"]
            if not r["flaechen"]:
                warn.append(f"Bereichsregel „{r['name']}“ ({r['platz']}) trifft keine Fläche.")
    fest = regel_platz >= 0
    neu_labels[fest] = regel_platz[fest]

    bereich_geaendert = bereich_n = insel_geaendert = insel_n = 0
    if geometrie and opt.get("bereiche", True):
        # Glättung nach Bereichen und Inseln, nur wo die Farbe einheitlich ist
        schuetz = (geo["duenn"] >= 0.6) | fest   # dünne Teile (Stangen, Reifen, Geländer) behalten ihre Zuweisung
        neu_labels, bereich_geaendert, bereich_n = fb.bereich_mehrheit(geo["bereich"], kosten, neu_labels, lab, flaeche, schuetz)
        # Inseln nur, wenn sie ein Teil des Ganzen sind (< 25 % der Fläche); ein Ganzes-Modell-Insel würde
        # Lage und Form (Abdeckung, Fuß) wieder einebnen.
        ia = np.bincount(geo["insel"], weights=flaeche) / summe
        neu_labels, insel_geaendert, insel_n = fb.bereich_mehrheit(geo["insel"], kosten, neu_labels, lab, flaeche, schuetz, nur=ia < 0.25)

    # Mehrheit je ebenem Teil (optional, ohne Farbprüfung)
    teil_geaendert = teil_n = 0
    tm = opt.get("teil_mehrheit", False)
    if tm:
        min_anteil = 0.5 if tm is True else float(tm)
        tk = float(opt.get("teil_knickwinkel", KNICK[0]))
        tb, pos0, b0 = [], 0, 0
        for nb in nachbarn_obj:
            nf = len(nb)
            b = fb.bereiche(nb, geo["normale"][pos0:pos0 + nf], tk)
            tb.append(b + b0)
            b0 += int(b.max()) + 1 if nf else 0
            pos0 += nf
        neu_labels, teil_geaendert, teil_n = fb.teil_mehrheit(np.concatenate(tb), neu_labels, flaeche, min_anteil, fest)

    # Glätten über Nachbarflächen (je Objekt): einzelne Sprenkel
    geglaettet = 0
    pos0 = 0
    if opt.get("glaetten", True):
        for nb, t in zip(nachbarn_obj, teile):
            nf = len(nb)
            neu, n = fb.glaetten(neu_labels[pos0:pos0 + nf], nb, int(opt.get("glaetten_durchgaenge", 2)), float(opt.get("glaetten_anteil", 1.0)),
                                 fest[pos0:pos0 + nf])
            neu_labels[pos0:pos0 + nf] = neu
            geglaettet += n
            pos0 += nf

    # Kleine Materialinseln an den Nachbarn mit der längsten Grenze (je Objekt)
    kl_anteil = float(opt.get("inseln_min_anteil", 0.0) or 0.0)
    kl_flaeche = float(opt.get("inseln_min_flaeche", 0.0) or 0.0)
    kl_teil = float(opt.get("inseln_teil_anteil", 0.15) or 0.0)
    schutz = opt.get("inseln_farbschutz", 12.0)
    schutz = float(schutz) if schutz else None
    klein_f = klein_n = 0
    if kl_anteil > 0 or kl_flaeche > 0 or kl_teil > 0:
        pos0 = 0
        for o, t in zip(objs, teile):
            me = o.data
            nf = len(me.polygons)
            vi = np.zeros(len(me.loops), dtype=np.int64)
            me.loops.foreach_get("vertex_index", vi)
            co = np.zeros(len(me.vertices) * 3, dtype=np.float64)
            me.vertices.foreach_get("co", co)
            fa, fbb, ln = fb.flaechen_kanten(co.reshape(-1, 3), vi, t[3], t[2], nf)
            sl = slice(pos0, pos0 + nf)
            farbe = (lab[sl], schutz) if schutz else (None, None)
            if kl_teil > 0 and nf:   # erst Flecken innerhalb eines ebenen Bereichs
                neu, n1, n2 = fb.kleine_inseln_aufloesen(neu_labels[sl], fa, fbb, ln, flaeche[sl], teile=geo["bereich"][sl] - geo["bereich"][sl].min(),
                                                         teil_anteil=kl_teil, fest=fest[sl], lab=farbe[0], verwandt=farbe[1])
                neu_labels[sl] = neu
                klein_f += n1
                klein_n += n2
            if kl_anteil > 0 or kl_flaeche > 0:   # dann kleine Inseln über Bereichsgrenzen hinweg
                # Mindestanteil bezieht sich auf das ganze Modell, nicht auf das Objekt
                anteil_obj = kl_anteil * summe / max(float(flaeche[sl].sum()), 1e-12)
                neu, n1, n2 = fb.kleine_inseln_aufloesen(neu_labels[sl], fa, fbb, ln, flaeche[sl], kl_flaeche, anteil_obj,
                                                         fest=fest[sl], lab=farbe[0], verwandt=farbe[1])
                neu_labels[sl] = neu
                klein_f += n1
                klein_n += n2
            pos0 += nf
    neu_labels[fest] = regel_platz[fest]

    # Materialien anlegen und Flächen zuweisen. Vorhandene Materialien gleichen Namens (Eingabe hatte schon
    # Materialplätze) weichen, sonst hießen die neuen „Concrete.001“.
    namen = {p["name"] for p in plaetze}
    for m in list(bpy.data.materials):
        if m.name in namen:
            m.name = m.name + "_alt"
    mats = []
    for p in plaetze:
        mats.append(_material(p["name"], p, bpy))
    pos0 = 0
    for o in objs:
        me = o.data
        nf = len(me.polygons)
        me.materials.clear()
        for m in mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", neu_labels[pos0:pos0 + nf].astype(np.int32))
        me.update()
        pos0 += nf
    behalten = opt.get("vertexfarben", "entfernen") == "behalten"
    if not behalten:
        for o in objs:
            me = o.data
            while len(me.color_attributes):
                me.color_attributes.remove(me.color_attributes[0])
    _exportieren(aus, oben, behalten)

    zuordnung = []
    for i, p in enumerate(plaetze):
        m = neu_labels == i
        anteil = float(flaeche[m].sum() / summe)
        farbkosten = float((z["norm"][labels[m], i] * flaeche[m]).sum() / flaeche[m].sum()) if m.any() else None
        gefunden = bool(m.any() and anteil >= 0.001 and farbkosten is not None and farbkosten <= 1.0)
        regel = float(flaeche[m & fest].sum() / flaeche[m].sum()) if m.any() else 0.0
        if m.any() and anteil >= 0.001 and regel >= 0.5:
            gefunden = True   # überwiegend über Bereichsregeln zugeordnet: so gewollt, keine Warnung
        if m.any() and anteil >= 0.001 and not gefunden:
            warn.append(f"„{p['name']}“ nur über Geometrie zugeordnet (Farbabstand {farbkosten:.1f}× Toleranz, {anteil * 100:.1f} % der Fläche).")
        if not (m.any() and anteil >= 0.001):
            warn.append(f"„{p['name']}“ nicht gefunden: keine Fläche passt zu Farbe und Geometrie des Platzes.")
        if m.any():
            mittel = fb.srgb_zu_hex(fb.linear_zu_srgb((farben[m] * flaeche[m, None]).sum(0) / flaeche[m].sum()))
        else:
            mittel = None
        zuordnung.append({"platz": p["name"], "gruppe": p.get("gruppe", ""), "rolle": p.get("rolle", "fest"),
                          "umfaerbbar": p.get("umfaerbbar") or None,
                          "gefunden": gefunden, "flaechen": int(m.sum()), "anteil": round(anteil, 4),
                          "farbe_mittel": mittel, **({"bereichsregel": round(regel, 4)} if regel > 0 else {})})
    leer = [p for p, zz in zip(plaetze, zuordnung) if zz["flaechen"] == 0]
    if leer:
        _leere_materialien_anhaengen(aus, leer)
    cluster = []
    for c in range(len(zentren)):
        cluster.append({"farbe": fb.srgb_zu_hex(fb.lab_zu_srgb(zentren[c])), "anteil": round(float(anteile[c]), 4),
                        "platz": plaetze[z["cluster_platz"][c]]["name"], "abstand": round(z["abstand"][c], 1)})
    cluster.sort(key=lambda x: -x["anteil"])
    g.ergebnis({"zuordnung": zuordnung, "cluster": cluster, "warnungen": warn, "flaechen": int(gesamt_f),
                "geglaettet": geglaettet, "bereiche": {"anzahl": int(len(np.unique(geo["bereich"]))), "inseln": int(len(np.unique(geo["insel"]))),
                "vereinheitlicht": bereich_n, "flaechen_bereich": bereich_geaendert, "inseln_vereinheitlicht": insel_n,
                "flaechen_insel": insel_geaendert, "geometrie": geometrie,
                "teil_mehrheit": teil_n, "flaechen_teil": teil_geaendert,
                "kleine_inseln": klein_n, "flaechen_kleine_inseln": klein_f},
                "bereichsregeln": regel_bericht, "k": int(len(zentren)), "dreiecke": g.dreiecke(objs), "datei": aus})


try:
    main()
except Exception as e:
    g.fehler_beenden(e)
