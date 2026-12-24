"""Reduziert auf ein Dreiecksziel (Decimate-Kollaps, Vertexfarben bleiben), danach Normalen nach Kantenwinkel (35°).
Material- und Farbgrenzen werden geschützt (siehe _grenzschutz.py): die Eckpunkte auf den Grenzen bleiben stehen,
damit Zweifarb-Flächen, Streifen und Markierungen nicht zerfransen.
Gewichtete Reduktion nach Bereichen (optional): Quader in Dateiachsen mit einem Gewicht 0…1. Ein Eckpunkt im Quader
bekommt dieses Gewicht (mehrere Quader: das kleinste), alle anderen 1. Kleines Gewicht = wird weniger reduziert
(0 = bleibt stehen), z. B. Kabine 0,3 und flache Ladefläche 1. Das Dreiecksziel gilt weiter für das Ganze.
Aufruf: blender -b --python reduzieren.py -- <glb_ein> <glb_aus> <ziel_dreiecke> [oben=+Y] [grenzschutz=an|aus]
        [gewichte_json: [{"min": [x,y,z], "max": [x,y,z], "gewicht": 0.3}, …]]"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import _farben as fb
import _gemeinsam as g
import _grenzschutz as gs


WINKEL_HART = 35.0   # Kanten ab diesem Winkel bleiben hart, flachere Übergänge werden glatt
GRUPPE = "knet_grenzschutz"


def _schleifen(me):
    nf, nl = len(me.polygons), len(me.loops)
    start = np.zeros(nf, dtype=np.int64)
    me.polygons.foreach_get("loop_start", start)
    von = np.repeat(np.arange(nf), np.diff(np.append(start, nl)))
    vi = np.zeros(nl, dtype=np.int64)
    me.loops.foreach_get("vertex_index", vi)
    ei = np.zeros(nl, dtype=np.int64)
    me.loops.foreach_get("edge_index", ei)
    return von, vi, ei


def _flaechen_farben_lab(me, von, vi):
    """Lab-Farbe je Fläche aus dem aktiven Farbattribut (Blender liefert `color` linear), sonst None."""
    attr = me.color_attributes.active_color or (me.color_attributes[0] if len(me.color_attributes) else None)
    if attr is None:
        return None
    roh = np.zeros(len(attr.data) * 4, dtype=np.float32)
    attr.data.foreach_get("color", roh)
    roh = roh.reshape(-1, 4)[:, :3].astype(np.float64)
    if attr.domain == "POINT":
        roh = roh[vi]
    nf = len(me.polygons)
    summe = np.stack([np.bincount(von, weights=roh[:, c], minlength=nf) for c in range(3)], axis=1)
    zahl = np.maximum(np.bincount(von, minlength=nf), 1)
    return fb.linear_zu_lab(summe / zahl[:, None])


def grenzen_schuetzen(o, ziel: int) -> dict:
    """Vertexgruppe GRUPPE anlegen: Grenzpunkte Gewicht 0 (Decimate lässt sie stehen), alle anderen 1.
    Bereiche: Materialien (wenn mehr als eines benutzt wird), sonst Farbbereiche der Vertexfarben."""
    me = o.data
    nf, nv = len(me.polygons), len(me.vertices)
    if nf == 0:
        return {"art": "keiner", "punkte": 0}
    von, vi, ei = _schleifen(me)
    mats = np.zeros(nf, dtype=np.int64)
    me.polygons.foreach_get("material_index", mats)
    grenze = None
    info = {"art": "keiner", "punkte": 0}
    if len(np.unique(mats)) > 1:
        grenze = gs.grenzpunkte(von, vi, mats, nv)
        info = {"art": "material", "bereiche": int(len(np.unique(mats))), "punkte": int(grenze.sum())}
        if not gs.budget(ziel, int(grenze.sum())):
            info["hinweis"] = "Materialgrenzen brauchen mehr Punkte als das Ziel hergibt – Schutz trotzdem an, Ziel evtl. verfehlt"
    else:
        lab = _flaechen_farben_lab(me, von, vi)
        if lab is not None:
            flaeche = np.zeros(nf)
            me.polygons.foreach_get("area", flaeche)
            nb = gs.nachbarn_aus_kanten(ei, von, nf)
            for schwelle in gs.SCHWELLEN:
                labels = gs.farbbereiche(lab, flaeche, nb, schwelle)
                kand = gs.grenzpunkte(von, vi, labels, nv)
                if gs.budget(ziel, int(kand.sum())):
                    grenze = kand
                    info = {"art": "farbe", "schwelle_lab": schwelle, "bereiche": int(len(np.unique(labels))),
                            "punkte": int(kand.sum())}
                    break
            else:
                info = {"art": "keiner", "punkte": 0,
                        "hinweis": "Farbgrenzen zu fein verteilt für das Dreiecksziel – ohne Grenzschutz reduziert"}
    if grenze is None or not grenze.any():
        return info
    vg = o.vertex_groups.new(name=GRUPPE)
    vg.add(np.flatnonzero(~grenze).tolist(), 1.0, "REPLACE")
    vg.add(np.flatnonzero(grenze).tolist(), 0.0, "REPLACE")
    return info


def bereichs_gewichte(punkte_datei: np.ndarray, bereiche: list[dict]) -> np.ndarray:
    """Gewicht je Punkt (Dateiachsen, n×3): kleinstes Gewicht der Quader, in denen er liegt, sonst 1."""
    w = np.ones(len(punkte_datei))
    for b in bereiche or []:
        mn, mx = np.asarray(b["min"], float), np.asarray(b["max"], float)
        g_ = float(b.get("gewicht", 1.0))
        if not 0.0 <= g_ <= 1.0:
            raise ValueError("gewicht muss zwischen 0 und 1 liegen")
        drin = np.all((punkte_datei >= mn) & (punkte_datei <= mx), axis=1)
        w = np.where(drin, np.minimum(w, g_), w)
    return w


def _gewichte_setzen(o, bereiche, oben, gewicht_fn=None) -> dict:
    """Vertexgruppe GRUPPE aus Bereichsgewichten bzw. gewicht_fn (mit einem vorhandenen Grenzschutz: jeweils das
    Kleinere)."""
    me = o.data
    nv = len(me.vertices)
    co = np.zeros(nv * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    datei = np.stack([co[:, 0], co[:, 2], -co[:, 1]], axis=1) if oben == "+Y" else co
    w = bereichs_gewichte(datei, bereiche) if gewicht_fn is None else np.clip(np.asarray(gewicht_fn(datei, o), float), 0, 1)
    vg = o.vertex_groups.get(GRUPPE)
    if vg is not None:   # Grenzschutz: Grenzpunkte haben 0
        alt = np.ones(nv)
        for v in me.vertices:
            for ge in v.groups:
                if ge.group == vg.index:
                    alt[v.index] = ge.weight
        w = np.minimum(w, alt)
    else:
        vg = o.vertex_groups.new(name=GRUPPE)
    for wert in np.unique(w):
        vg.add(np.flatnonzero(w == wert).tolist(), float(wert), "REPLACE")
    return {"objekt": o.name, "punkte_gewichtet": int((w < 1).sum()), "punkte": nv}


def objekte_reduzieren(objs, ziel: int, schutz_an: bool = True, bereiche=None, oben: str = "+Y",
                       gewicht_fn=None) -> dict:
    """Netze (Transformationen schon angewandt) gemeinsam auf höchstens ``ziel`` Dreiecke bringen: Nähte verschweißen,
    Grenzschutz, Bereichsgewichte, Decimate in Runden. Auch für andere Werkzeuge (z. B. schaden.py: Budget je
    Zustand). gewicht_fn(punkte_datei n×3, objekt) -> Gewicht je Punkt 0…1 (wie Bereichsgewichte, z. B. unveränderte Teile
    schonen). Rückgabe {dreiecke_vorher, dreiecke, runden, grenzschutz, grenzschutz_aufgegeben, hinweise,
    bereichsgewichte}."""
    import bmesh
    import bpy
    vorher = g.dreiecke(objs)
    # Aufgetrennte Eckpunkte (glTF-Nähte) verschweißen, sonst kann Decimate kaum Kanten zusammenfassen
    for o in objs:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        bm.to_mesh(o.data)
        bm.free()
    schutz = []
    if schutz_an and vorher > ziel:
        for o in objs:
            anteil = g.dreiecke([o]) / max(vorher, 1)
            schutz.append({"objekt": o.name, **grenzen_schuetzen(o, int(ziel * anteil))})
    hinweise = [f"{s['objekt']}: {s['hinweis']}" for s in schutz if s.get("hinweis")]
    gewichtet = [_gewichte_setzen(o, bereiche, oben) for o in objs] if bereiche and vorher > ziel else []
    if gewicht_fn is not None and vorher > ziel:
        gewichtet += [_gewichte_setzen(o, None, oben, gewicht_fn) for o in objs]
    runden = 0
    aufgegeben = False
    while g.dreiecke(objs) > ziel and runden < 6:
        ist = g.dreiecke(objs)
        verhaeltnis = min(0.999, ziel / ist * (0.98 if runden else 1.0))
        for o in objs:
            bpy.context.view_layer.objects.active = o
            m = o.modifiers.new("Reduzieren", "DECIMATE")
            m.decimate_type = "COLLAPSE"
            m.ratio = max(verhaeltnis, 0.0005)
            m.use_collapse_triangulate = True
            if not aufgegeben and GRUPPE in o.vertex_groups:
                m.vertex_group = GRUPPE
                m.vertex_group_factor = 1.0
            bpy.ops.object.modifier_apply(modifier=m.name)
        runden += 1
        # Schutz kostet Punkte: kommt das Ziel nach 3 Runden nicht in Reichweite (> 5 % drüber), ohne Schutz weiter
        if runden == 3 and g.dreiecke(objs) > ziel * 1.05 and any(GRUPPE in o.vertex_groups for o in objs):
            # (gilt auch für Bereichsgewichte: das Dreiecksziel hat Vorrang)
            aufgegeben = True
            hinweise.append("Grenzschutz für die letzten Runden aufgehoben, um das Dreiecksziel zu erreichen")
    for o in objs:
        vg = o.vertex_groups.get(GRUPPE)
        if vg is not None:
            o.vertex_groups.remove(vg)
    return {"dreiecke_vorher": vorher, "dreiecke": g.dreiecke(objs), "runden": runden, "grenzschutz": schutz,
            "grenzschutz_aufgegeben": aufgegeben, "hinweise": hinweise, "bereichsgewichte": gewichtet}


def main():
    import bpy
    a = g.argumente()
    ein, aus, ziel = a[0], a[1], int(a[2])
    oben = a[3] if len(a) > 3 else "+Y"
    schutz_an = (a[4] if len(a) > 4 and a[4] else "an") != "aus"
    bereiche = json.loads(a[5]) if len(a) > 5 and a[5] else []
    objs = g.szene_leeren_und_laden(ein, oben)
    g.transformationen_anwenden(objs)
    vorher = g.dreiecke(objs)
    ausd_vorher = g.ausdehnung(objs)
    r = objekte_reduzieren(objs, ziel, schutz_an, bereiche, oben)
    schutz, hinweise, gewichtet, runden, aufgegeben = (r["grenzschutz"], r["hinweise"], r["bereichsgewichte"],
                                                       r["runden"], r["grenzschutz_aufgegeben"])
    nachher = r["dreiecke"]
    glaetten = g.normalen_nach_kantenwinkel(objs, WINKEL_HART)
    g.exportieren(aus, oben, extras=True)   # Material-extras (Platz, umfärbbar) bleiben erhalten
    ausd = g.ausdehnung(objs)
    g.ergebnis({"dreiecke_vorher": vorher, "dreiecke": nachher, "ziel": ziel, "runden": runden, "normalen": glaetten, "winkel_hart": WINKEL_HART,
                "masse_m": [round(v, 5) for v in g.dateiachsen(ausd, oben)],
                "abweichung_masse": round(max(abs(ausd[i] - ausd_vorher[i]) for i in range(3)), 6),
                "grenzschutz": schutz, "grenzschutz_aufgegeben": aufgegeben, "hinweise": hinweise,
                "bereichsgewichte": gewichtet,
                "datei": aus})


if __name__ == "__main__":   # Blender (--python) startet als __main__; Import für Tests ohne Lauf
    try:
        main()
    except Exception as e:
        g.fehler_beenden(e)
