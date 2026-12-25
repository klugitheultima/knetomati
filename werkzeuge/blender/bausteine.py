"""Bauteil-Bibliothek („Baugruppen“): erzeugt dünne, regelmäßige, begehbare Teile prozedural als GLB.

Aufruf: blender -b --python bausteine.py -- <art> <parameter_json | pfad.json> <glb_aus> [oben=+Y]
Arten: wendeltreppe, treppe_gerade, leiter, gelaender, podest, rohr, ringoese (Parameter siehe STANDARD unten und
planung/technik/bausteine.md). Alle Maße in Metern, Winkel in Grad.

Achsen: Innen wird in Blender-Koordinaten gerechnet (Z oben). Die Datei hat mit oben="+Y" Y oben; Blender (x, y, z)
entspricht Datei (x, z, -y). Punkte in Parametern (Polylinien) und alle Anker im Ergebnis sind in Dateiachsen.
Winkel: 0° = +X, 90° = vorne (Datei −Z), von oben gesehen gegen den Uhrzeigersinn.

Ausgabe: je Baustein ein sichtbares Objekt (mehrere Material-Slots) und optional eine Kollisionsform
„<Name>-colonly“ (Godot 4: Knoten-Suffix -colonly → StaticBody3D mit Trimesh-Form, Netz wird nicht angezeigt).
Jedes Objekt trägt extras.knetomati = {baustein, parameter, anker, anker_richtung}.

Der Rechenteil (Pläne, Geometrie als Listen) kommt ohne bpy aus und ist ohne Blender prüfbar.
"""
from __future__ import annotations

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ----------------------------------------------------------------------------
# Materialien (Name -> Farbe, Metall, Rauheit); Farben wie im Standardkatalog
# ----------------------------------------------------------------------------
MATERIALIEN = {
    "SteelDark": ("#3b3e43", 0.7, 0.55),
    "Steel": ("#8a9099", 0.8, 0.4),
    "Grating": ("#55585e", 0.6, 0.7),
    "Hazard": ("#d9a21a", 0.2, 0.6),
    "Rust": ("#8a4a2a", 0.3, 0.8),
    "ConcreteDark": ("#5f5e5c", 0.0, 0.9),
}

# ----------------------------------------------------------------------------
# Standardwerte je Baustein (Meter / Grad)
# ----------------------------------------------------------------------------
STANDARD = {
    "wendeltreppe": {
        "radius_innen": 3.0,          # Innenkante der Treppe (Zylinderradius + Abstand)
        "radius_zylinder": None,      # Wand, an die Stützen und Podest reichen (Standard: radius_innen − 0,1)
        "breite": 0.8,
        "hoehe_start": 0.0,
        "hoehe_ende": 6.0,
        "winkel_start": 0.0,
        "umlauf_grad": None,          # Winkel des Treppenlaufs ohne Podest; None = aus Auftritt
        "drehsinn": "gegen_uhrzeiger",  # von oben gesehen; oder "uhrzeiger"
        "stufenhoehe_max": 0.20,
        "auftritt_min": 0.25,         # an der Lauflinie (Mitte der Laufbreite)
        "auftritt": None,             # Wunsch-Auftritt; None = Schrittmaß 2h + a = 0,63
        "podest_oben": True,
        "podest_laenge": 1.2,         # an der Lauflinie
        "gelaender": "aussen",        # aussen | innen | beide | keine
        "gelaender_hoehe": 1.0,       # über Stufenvorderkante
        "podest_gelaender_hoehe": 1.1,
        "pfosten_abstand": 1.5,
        "stuetzen": True,
        "stuetzen_abstand": 2.0,      # an der Lauflinie
        "wangen_hoehe": 0.25,
        "stufen_dicke": 0.04,
        "kopffreiheit_min": 2.1,
        "material_gelaender": "SteelDark",
        "material_stufen": "Grating",    # Gitterroststufen und Podestplatte
        "material_wangen": "SteelDark",  # Wangen, Podest-Randträger, Konsolen
        "fussleiste": False,          # äußere Wange 0,1 m über die Stufenvorderkanten hochziehen (Fußleiste)
        "bogen_grad": 5.0,            # Unterteilung von Wangen und Geländer entlang des Bogens
        "knieleiste_seiten": 6,       # Seiten des Knieleisten-Rohrs (4 = Flachstahl-Optik, weniger Dreiecke)
        "podest_anschluss_radius": None,  # Podest-Abschluss endet hier ohne eigenen Pfosten (z. B. am Pfosten
                                          # eines Dachgeländers); None = bis kurz vor die Wand mit Pfosten
        "markierte_stufen": [],       # Stufennummern (1 = unterste) mit farbiger Vorderkante, z. B. [1]
        "material_markierung": "Hazard",
        "markierung_tiefe": 0.06,     # Tiefe des Kantenstreifens an der Lauflinie
        "kollision": True,
        "name": "Wendeltreppe",
    },
    "treppe_gerade": {
        "hoehe": 3.0,
        "laenge": None,               # waagrechte Lauflänge; None = aus Auftritt
        "breite": 0.8,
        "stufenhoehe_max": 0.20,
        "auftritt_min": 0.25,
        "auftritt": None,
        "wangen": True,
        "wangen_hoehe": 0.25,
        "stufen_dicke": 0.04,
        "gelaender": "beide",         # beide | links | rechts | keine
        "gelaender_hoehe": 1.0,
        "podest_gelaender_hoehe": 1.1,
        "pfosten_abstand": 1.5,
        "podest_oben": False,
        "podest_laenge": 1.0,
        "podest_stuetzen": True,
        "material_gelaender": "SteelDark",
        "kollision": True,
        "name": "Treppe",
    },
    "leiter": {
        "hoehe": 4.0,                 # Austrittshöhe (oberste Sprosse)
        "breite": 0.5,                # Holm-Mitte zu Holm-Mitte
        "sprossenabstand": 0.28,      # höchstens; wird gleichmäßig verteilt
        "uebersteig": 1.1,            # Holme über die Austrittshöhe hinaus
        "wandabstand": 0.2,           # Sprossenmitte bis Wand
        "wandhalter_abstand": 2.0,
        "rueckenschutz": None,        # None = automatisch ab 3 m Höhe
        "kaefig_start": 2.5,
        "kaefig_radius": 0.36,
        "kaefig_ringabstand": 1.2,
        "kaefig_staebe": 5,
        "material": "SteelDark",
        "kollision": True,
        "name": "Leiter",
    },
    "gelaender": {
        "pfad": "kreis",              # kreis | polylinie
        "radius": 3.0,
        "winkel_start": 0.0,
        "winkel_ende": 360.0,
        "luecken": [],                # [[w1, w2], …] in Grad (Kreis) – z. B. Treppenaustritt
        "hoehe_boden": 0.0,           # Kreis: Höhe der Lauffläche
        "punkte": [],                 # Polylinie: [[x, y, z], …] Dateiachsen, y = Lauffläche
        "geschlossen": False,
        "hoehe": 1.1,
        "knieleiste": True,
        "fussleiste": True,
        "pfosten_abstand": 1.5,
        "handlauf_d": 0.042,
        "bogen_grad": 7.5,            # Kreis: Unterteilung des Bogens
        "knieleiste_seiten": 6,
        "material": "SteelDark",
        "kollision": True,
        "name": "Gelaender",
    },
    "podest": {
        "form": "rechteck",           # rechteck | kreisring
        "breite": 2.0,                # rechteck: X
        "tiefe": 1.5,                 # rechteck: Datei-Z
        "hoehe": 2.0,                 # Oberkante Gitterrost
        "radius_innen": 3.0,          # kreisring
        "radius_aussen": 4.0,
        "winkel_start": 0.0,
        "winkel_ende": 90.0,
        "dicke": 0.04,
        "rahmen_hoehe": 0.12,
        "traeger_abstand": 1.0,
        "stuetzen": True,             # rechteck: Beine zum Boden; kreisring: Konsolen zur Wand
        "gelaender": "keine",         # rechteck: keine | umlaufend | [vorne, hinten, links, rechts]; kreisring: keine | aussen
        "gelaender_luecken": [],      # kreisring: [[w1, w2], …]
        "gelaender_hoehe": 1.1,
        "material_gelaender": "SteelDark",
        "kollision": True,
        "name": "Podest",
    },
    "rohr": {
        "punkte": [[0, 1, 0], [3, 1, 0], [3, 1, -2]],   # Dateiachsen
        "durchmesser": 0.2,
        "bogen_radius": None,         # None = 1,5 × Durchmesser
        "seiten": 12,
        "flansche": "enden",          # enden | keine
        "material": "Steel",
        "material_flansch": "SteelDark",
        "kollision": True,
        "name": "Rohr",
    },
    "ringoese": {
        "innen_d": 0.2,               # lichter Ring-Durchmesser
        "draht": 0.035,               # Drahtstärke
        "hals_hoehe": 0.03,           # sichtbarer Hals zwischen Oberfläche und Ring
        "einbindetiefe": 0.15,        # so tief steckt der Fuß im Beton (unter dem Ursprung)
        "drehung": 0.0,               # um die Hochachse; 0 = Ring in der Datei-X/Y-Ebene
        "segmente": 12,               # um den Ring
        "seiten": 6,                  # um den Draht
        "material": "SteelDark",
        "kollision": False,
        "name": "Ringoese",
    },
}

URSPRUNG = {
    "wendeltreppe": "Zylinderachse auf Höhe 0 (hoehe_start/-ende sind absolut)",
    "treppe_gerade": "unten an der Antrittskante, Mitte der Breite; Lauf steigt nach Datei −Z (vorne)",
    "leiter": "Boden, Mitte der Breite, an der Wand; Leiter steht wandabstand vor der Wand (Datei +Z)",
    "gelaender": "wie die Pfadpunkte (Kreis: Kreismitte auf Höhe 0)",
    "podest": "rechteck: Mitte am Boden unter dem Podest; kreisring: Achse auf Höhe 0",
    "rohr": "wie die Pfadpunkte",
    "ringoese": "unten mittig auf der Betonoberfläche (Fuß reicht einbindetiefe nach unten)",
}

TOL = 1e-9


# ----------------------------------------------------------------------------
# Kleine Vektorrechnung (ohne mathutils)
# ----------------------------------------------------------------------------
def v_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def v_len(a):
    return math.sqrt(v_dot(a, a))


def v_norm(a):
    n = v_len(a)
    return (a[0] / n, a[1] / n, a[2] / n) if n > TOL else (0.0, 0.0, 0.0)


def v_rot(v, achse, winkel):
    """Rodrigues: v um Einheitsachse drehen."""
    c, s = math.cos(winkel), math.sin(winkel)
    k = achse
    return v_add(v_add(v_mul(v, c), v_mul(v_cross(k, v), s)), v_mul(k, v_dot(k, v) * (1 - c)))


def polar(r, phi, z):
    return (r * math.cos(phi), r * math.sin(phi), z)


# ----------------------------------------------------------------------------
# Netz als reine Listen; wird erst am Ende zu einem Blender-Mesh
# ----------------------------------------------------------------------------
class Netz:
    def __init__(self, name):
        self.name = name
        self.verts = []
        self.faces = []          # (indices, material, glatt)
        self.scharf = set()      # Kanten (i, j) mit i < j
        self.materialien = []

    def _mat(self, name):
        if name is None:
            return 0
        if name not in self.materialien:
            self.materialien.append(name)
        return self.materialien.index(name)

    def ringe(self, ringe, material, glatt=False, laengs_scharf=False, deckel=True, geschlossen=False):
        """Verbindet gleich lange Ringe (Querschnitte) zu einem Körper. deckel schließt Anfang/Ende,
        geschlossen verbindet letzten mit erstem Ring (Schleife, dann ohne Deckel)."""
        m = self._mat(material)
        k = len(ringe[0])
        basis = len(self.verts)
        for r in ringe:
            self.verts.extend(r)
        n = len(ringe)
        spannen = n if geschlossen else n - 1
        for i in range(spannen):
            a, b = basis + i * k, basis + ((i + 1) % n) * k
            for j in range(k):
                j2 = (j + 1) % k
                self.faces.append(((a + j, a + j2, b + j2, b + j), m, glatt))
        if laengs_scharf:
            for i in range(spannen):
                a, b = basis + i * k, basis + ((i + 1) % n) * k
                for j in range(k):
                    self.scharf.add((min(a + j, b + j), max(a + j, b + j)))
        if deckel and not geschlossen:
            for ring_i in (0, n - 1):
                idx = [basis + ring_i * k + j for j in range(k)]
                if ring_i == 0:
                    idx = idx[::-1]
                self.faces.append((tuple(idx), m, False))
                for j in range(k):
                    e = (idx[j], idx[(j + 1) % k])
                    self.scharf.add((min(e), max(e)))

    def quader(self, mn, mx, material):
        x0, y0, z0 = mn
        x1, y1, z1 = mx
        r0 = [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)]
        r1 = [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)]
        self.ringe([r0, r1], material, laengs_scharf=True)

    def balken(self, a, b, breite, hoehe, material, oben=(0.0, 0.0, 1.0)):
        """Rechteckbalken von a nach b; Querschnitt breite × hoehe, hoehe zeigt möglichst nach `oben`."""
        self.zug([a, b], rechteck_profil(breite, hoehe), material, oben=oben, laengs_scharf=True)

    def zug(self, punkte, profil, material, oben=(0.0, 0.0, 1.0), glatt=False, laengs_scharf=False,
            geschlossen=False, deckel=True):
        ringe = zug_ringe(punkte, profil, oben=oben, geschlossen=geschlossen)
        self.ringe(ringe, material, glatt=glatt, laengs_scharf=laengs_scharf, deckel=deckel, geschlossen=geschlossen)

    def rohr(self, punkte, radius, material, seiten=6, oben=(0.0, 0.0, 1.0), geschlossen=False):
        self.zug(punkte, kreis_profil(radius, seiten), material, oben=oben, glatt=True, geschlossen=geschlossen)

    def dreiecke(self):
        return sum(len(f[0]) - 2 for f in self.faces)

    def bbox(self):
        mn = [min(v[i] for v in self.verts) for i in range(3)]
        mx = [max(v[i] for v in self.verts) for i in range(3)]
        return mn, mx


def rechteck_profil(b, h):
    """Querschnitt (u = Breite quer, v = Höhe) – Reihenfolge rundum."""
    return [(-b / 2, -h / 2), (b / 2, -h / 2), (b / 2, h / 2), (-b / 2, h / 2)]


def kreis_profil(r, seiten):
    return [(r * math.cos(2 * math.pi * i / seiten), r * math.sin(2 * math.pi * i / seiten)) for i in range(seiten)]


def zug_ringe(punkte, profil, oben=(0.0, 0.0, 1.0), geschlossen=False):
    """Querschnitt entlang einer Polylinie (Gehrung an Ecken, mitgeführtes Bezugssystem ohne Verdrehung).
    Profilpunkte (u, v): v zeigt zur `oben`-Richtung (senkrecht zum Weg projiziert), u quer dazu."""
    pts = [tuple(float(c) for c in p) for p in punkte]
    # doppelte Punkte entfernen
    sauber = [pts[0]]
    for p in pts[1:]:
        if v_len(v_sub(p, sauber[-1])) > 1e-7:
            sauber.append(p)
    pts = sauber
    if geschlossen and len(pts) > 2 and v_len(v_sub(pts[0], pts[-1])) < 1e-7:
        pts = pts[:-1]
    n = len(pts)
    if n < 2:
        raise ValueError("Pfad braucht mindestens zwei verschiedene Punkte.")
    seg = [v_norm(v_sub(pts[(i + 1) % n], pts[i])) for i in range(n if geschlossen else n - 1)]
    # Anfangsrahmen: V = oben senkrecht zum ersten Segment
    d0 = seg[0]
    up = oben
    if abs(v_dot(v_norm(up), d0)) > 0.99:
        up = (1.0, 0.0, 0.0) if abs(d0[0]) < 0.9 else (0.0, 1.0, 0.0)
    V = v_norm(v_sub(up, v_mul(d0, v_dot(up, d0))))
    U = v_cross(d0, V)   # rechtshändig: U × V = d
    rahmen = [(U, V)]
    for i in range(1, len(seg)):
        a, b = seg[i - 1], seg[i]
        achse = v_cross(a, b)
        s = v_len(achse)
        if s > 1e-9:
            w = math.atan2(s, v_dot(a, b))
            ax = v_mul(achse, 1 / s)
            U, V = v_rot(U, ax, w), v_rot(V, ax, w)
        rahmen.append((U, V))
    ringe = []
    for i in range(n):
        p = pts[i]
        if geschlossen:
            si_in, si_out = (i - 1) % n, i
        else:
            si_in = max(i - 1, 0)
            si_out = min(i, len(seg) - 1)
        d_in = seg[si_in]
        d_out = seg[si_out]
        U, V = rahmen[si_in]
        t = v_norm(v_add(d_in, d_out))
        if v_len(t) < 1e-6:
            t = d_in
        ring = []
        for (u, v) in profil:
            o = v_add(v_mul(U, u), v_mul(V, v))
            nen = v_dot(d_in, t)
            sv = -v_dot(o, t) / nen if abs(nen) > 1e-6 else 0.0
            ring.append(v_add(v_add(p, o), v_mul(d_in, sv)))
        ringe.append(ring)
    return ringe


def bogen_polylinie(punkte, radius, grad_je_schritt=15.0):
    """Ecken einer Polylinie mit Kreisbögen (Rohrbögen) ausrunden."""
    pts = [tuple(float(c) for c in p) for p in punkte]
    if len(pts) < 3 or radius <= 0:
        return pts
    aus = [pts[0]]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        a = v_norm(v_sub(p0, p1))
        b = v_norm(v_sub(p2, p1))
        cosw = max(-1.0, min(1.0, v_dot(a, b)))
        w = math.acos(cosw)            # Innenwinkel
        knick = math.pi - w            # Richtungsänderung
        if knick < math.radians(1):
            aus.append(p1)
            continue
        t = radius / math.tan(w / 2)
        t = min(t, v_len(v_sub(p0, p1)) * 0.5, v_len(v_sub(p2, p1)) * 0.5)
        r_eff = t * math.tan(w / 2)
        s1 = v_add(p1, v_mul(a, t))
        s2 = v_add(p1, v_mul(b, t))
        bis = v_norm(v_add(a, b))
        mitte = v_add(p1, v_mul(bis, r_eff / math.sin(w / 2)))
        schritte = max(2, int(math.ceil(math.degrees(knick) / grad_je_schritt)))
        r1 = v_sub(s1, mitte)
        r2 = v_sub(s2, mitte)
        achse = v_norm(v_cross(r1, r2))
        for k in range(schritte + 1):
            aus.append(v_add(mitte, v_rot(r1, achse, knick * k / schritte)))
    aus.append(pts[-1])
    return aus


# ----------------------------------------------------------------------------
# Achsen Datei <-> Blender
# ----------------------------------------------------------------------------
def ein(p, oben="+Y"):
    """Dateipunkt -> Blender."""
    x, y, z = (float(c) for c in p)
    return (x, -z, y) if oben == "+Y" else (x, y, z)


def aus(p, oben="+Y", runden=4):
    """Blenderpunkt -> Datei."""
    x, y, z = p
    q = (x, z, -y) if oben == "+Y" else (x, y, z)
    return [round(c + 0.0, runden) for c in q]


# ----------------------------------------------------------------------------
# Pläne (reine Rechnung)
# ----------------------------------------------------------------------------
def parameter_mit_standard(art, parameter):
    if art not in STANDARD:
        raise ValueError(f"Unbekannter Baustein „{art}“ (bekannt: {', '.join(STANDARD)})")
    p = dict(STANDARD[art])
    unbekannt = [k for k in (parameter or {}) if k not in p]
    if unbekannt:
        raise ValueError(f"{art}: unbekannte Parameter {unbekannt}")
    # None heißt „Standard“; nur Parameter mit Standard None (= automatisch) dürfen None bleiben
    p.update({k: v for k, v in (parameter or {}).items() if v is not None})
    return p


def stufen_plan(hoehe, stufenhoehe_max, auftritt_min, auftritt=None, lauflaenge=None):
    """Gleichmäßige Steigungen: n = ceil(H / h_max), Auftritte = n − 1 (die letzte Steigung führt auf die obere Ebene).
    Auftritt: aus Lauflänge, sonst Wunsch, sonst Schrittmaß 2h + a = 0,63 m (nie unter auftritt_min)."""
    if hoehe <= 0:
        raise ValueError("Treppenhöhe muss größer 0 sein.")
    if stufenhoehe_max <= 0:
        raise ValueError("stufenhoehe_max muss größer 0 sein.")
    n = max(1, int(math.ceil(hoehe / stufenhoehe_max - 1e-9)))
    h = hoehe / n
    m = n - 1
    hinweise = []
    if lauflaenge is not None:
        if m < 1:
            raise ValueError("Bei nur einer Steigung gibt es keine Lauflänge.")
        a = lauflaenge / m
        if a < auftritt_min - 1e-9:
            raise ValueError(f"Auftritt {a:.3f} m < auftritt_min {auftritt_min} m: Lauflänge mindestens "
                             f"{auftritt_min * m:.2f} m nötig (oder stufenhoehe_max anpassen).")
    elif auftritt is not None:
        a = max(float(auftritt), auftritt_min)
    else:
        a = max(auftritt_min, 0.63 - 2 * h)
    schritt = 2 * h + a
    if not (0.59 <= schritt <= 0.67):
        hinweise.append(f"Schrittmaß 2h + a = {schritt:.3f} m liegt außerhalb 0,59–0,67 m (unbequem).")
    if stufenhoehe_max > 0.2 + 1e-9:
        hinweise.append("stufenhoehe_max über 0,20 m: für Industrietreppen zu steil.")
    if auftritt_min < 0.25 - 1e-9:
        hinweise.append("auftritt_min unter 0,25 m: zu kurz für sicheres Gehen.")
    return {"steigungen": n, "stufenhoehe": h, "auftritte": m, "auftritt": a, "schrittmass": schritt,
            "neigung_grad": math.degrees(math.atan2(h, a)), "hinweise": hinweise}


def wendel_plan(p):
    ri = float(p["radius_innen"])
    b = float(p["breite"])
    ra = ri + b
    rz = float(p["radius_zylinder"]) if p.get("radius_zylinder") is not None else ri - 0.1
    rl = ri + b / 2
    H = float(p["hoehe_ende"]) - float(p["hoehe_start"])
    lauflaenge = None
    if p.get("umlauf_grad") is not None:
        lauflaenge = rl * math.radians(float(p["umlauf_grad"]))
    plan = stufen_plan(H, float(p["stufenhoehe_max"]), float(p["auftritt_min"]), p.get("auftritt"), lauflaenge)
    dphi = plan["auftritt"] / rl
    umlauf = dphi * plan["auftritte"]
    podest = math.radians(0)
    if p.get("podest_oben"):
        podest = float(p["podest_laenge"]) / rl
    gesamt = umlauf + podest
    kopf = None
    if gesamt > 2 * math.pi - 1e-9:
        steig_umlauf = 2 * math.pi / dphi * plan["stufenhoehe"]
        kopf = steig_umlauf - float(p["wangen_hoehe"]) - float(p["stufen_dicke"])
        if kopf < float(p["kopffreiheit_min"]):
            raise ValueError(f"Kopffreiheit {kopf:.2f} m < {p['kopffreiheit_min']} m: Treppe läuft unter sich selbst "
                             f"durch. Größerer Radius oder steilere Stufen nötig.")
    plan.update({"r_innen": ri, "r_aussen": ra, "r_zylinder": rz, "r_lauf": rl, "dphi": dphi,
                 "umlauf_grad": math.degrees(umlauf), "podest_grad": math.degrees(podest),
                 "gesamt_grad": math.degrees(gesamt), "kopffreiheit_m": kopf,
                 "auftritt_innen": dphi * ri, "auftritt_aussen": dphi * ra})
    return plan


# ----------------------------------------------------------------------------
# Geländer (gemeinsam für alle Bausteine)
# ----------------------------------------------------------------------------
def pfosten_positionen(pfad, abstand, knick_grad=20.0):
    """Pfostenpunkte entlang einer Polylinie: an Enden und echten Ecken (Knick > knick_grad), dazwischen
    gleichmäßig ≤ abstand nach Grundriss-Länge (xy). Bögen aus vielen kurzen Stücken gelten als ein Abschnitt."""
    def richtung(a, b):
        return math.atan2(b[1] - a[1], b[0] - a[0])

    ecken = [0]
    for i in range(1, len(pfad) - 1):
        d = abs((richtung(pfad[i], pfad[i + 1]) - richtung(pfad[i - 1], pfad[i]) + math.pi) % (2 * math.pi) - math.pi)
        if math.degrees(d) > knick_grad:
            ecken.append(i)
    ecken.append(len(pfad) - 1)
    aus_p = [pfad[0]]
    for e0, e1 in zip(ecken[:-1], ecken[1:]):
        stueck = pfad[e0:e1 + 1]
        laengen = [0.0]
        for i in range(1, len(stueck)):
            laengen.append(laengen[-1] + math.hypot(stueck[i][0] - stueck[i - 1][0], stueck[i][1] - stueck[i - 1][1]))
        L = laengen[-1]
        teile = max(1, int(math.ceil(L / abstand - 1e-9)))
        for k in range(1, teile + 1):
            ziel = L * k / teile
            for i in range(1, len(stueck)):
                if laengen[i] >= ziel - 1e-9:
                    t = (ziel - laengen[i - 1]) / max(laengen[i] - laengen[i - 1], 1e-12)
                    aus_p.append(v_add(stueck[i - 1], v_mul(v_sub(stueck[i], stueck[i - 1]), t)))
                    break
    return aus_p


def gelaender_lauf(netz, kol, basis, hoehe, material, pfosten=None, knie=True, fuss=True, handlauf_d=0.042,
                   pfosten_abstand=1.5, geschlossen=False, pfosten_unten=None, oben_extra=None, knie_seiten=6,
                   knie_unten=None):
    """Geländer entlang `basis` (Polylinie in Blender-Koordinaten, z = Lauffläche).
    pfosten: eigene Pfostenpunkte (sonst gleichmäßig); pfosten_unten: Funktion Punkt -> z-Unterkante.
    oben_extra: abweichende Handlaufpunkte (Liste gleich lang wie basis) – sonst basis + hoehe.
    knie_unten: Unterkante, auf die sich die Knieleiste (Mitte zwischen Unterkante und Handlauf) bezieht – z. B. die
    Oberkante einer Fußleiste; Standard basis."""
    hand = oben_extra or [(q[0], q[1], q[2] + hoehe) for q in basis]
    netz.rohr(hand, handlauf_d / 2, material, seiten=6, geschlossen=geschlossen)
    if knie:
        ku = knie_unten or basis
        knie_pts = [(q[0], q[1], (u[2] + h[2]) / 2) for q, u, h in zip(basis, ku, hand)]
        netz.rohr(knie_pts, 0.015, material, seiten=max(3, int(knie_seiten)), geschlossen=geschlossen)
    if fuss:
        fuss_pts = [(q[0], q[1], q[2] + 0.05) for q in basis]
        netz.zug(fuss_pts, rechteck_profil(0.01, 0.1), material, laengs_scharf=True, geschlossen=geschlossen)
    pf = pfosten
    if pf is None:
        pfad = list(basis) + ([basis[0]] if geschlossen else [])
        pf = pfosten_positionen(pfad, pfosten_abstand)
        if geschlossen:
            pf = pf[:-1]
    # Höhe des Handlaufs am Pfosten: lineare Suche im Handlauf (nächster Grundrisspunkt)
    for q in pf:
        z0 = pfosten_unten(q) if pfosten_unten else q[2]
        zh = _hoehe_an(q, basis, hand)
        netz.balken((q[0], q[1], z0), (q[0], q[1], zh), 0.04, 0.04, material, oben=(1.0, 0.0, 0.0))
    if kol is not None:
        wand = [(q[0], q[1], q[2] - 0.05) for q in basis]
        # Wand als Zug eines hohen, dünnen Profils (unten an basis, oben am Handlauf)
        mitte = [(q[0], q[1], (q[2] + h[2]) / 2) for q, h in zip(wand, hand)]
        hoch = max(h[2] - q[2] for q, h in zip(wand, hand))
        kol.zug(mitte, rechteck_profil(0.05, hoch), None, laengs_scharf=True, geschlossen=geschlossen)


def _hoehe_an(q, basis, hand):
    best, bz = 1e18, hand[0][2]
    for i in range(len(basis) - 1):
        a, b = basis[i], basis[i + 1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / L2))
        px, py = a[0] + dx * t, a[1] + dy * t
        d = math.hypot(q[0] - px, q[1] - py)
        if d < best - 1e-9:
            best = d
            bz = hand[i][2] + (hand[i + 1][2] - hand[i][2]) * t
    if len(basis) == 1:
        bz = hand[0][2]
    return bz


def bogen_punkte(r, w0, w1, z, max_grad=7.5):
    schritte = max(1, int(math.ceil(abs(w1 - w0) / math.radians(max_grad))))
    return [polar(r, w0 + (w1 - w0) * k / schritte, z) for k in range(schritte + 1)]


# ----------------------------------------------------------------------------
# Bausteine
# ----------------------------------------------------------------------------
def baue_wendeltreppe(p):
    plan = wendel_plan(p)
    s = -1.0 if p["drehsinn"] == "uhrzeiger" else 1.0
    z0 = float(p["hoehe_start"])
    H = float(p["hoehe_ende"])
    h, m, dphi = plan["stufenhoehe"], plan["auftritte"], plan["dphi"]
    ri, ra, rz, rl = plan["r_innen"], plan["r_aussen"], plan["r_zylinder"], plan["r_lauf"]
    phi0 = math.radians(float(p["winkel_start"]))
    wh, td = float(p["wangen_hoehe"]), float(p["stufen_dicke"])
    wd = 0.03                                 # Wangendicke
    mg = p["material_gelaender"]
    m_st, m_wa = p["material_stufen"], p["material_wangen"]
    fl = 0.1 if p["fussleiste"] else None     # Fußleiste: äußere Wange bis 0,1 m über die Vorderkantenlinie
    bg = max(1.0, float(p["bogen_grad"]))
    markiert = {int(k) for k in (p["markierte_stufen"] or [])}
    netz = Netz(p["name"])
    kol = Netz(p["name"] + "-colonly") if p["kollision"] else None

    def W(t):                                  # Winkel nach t Auftritten
        return phi0 + s * dphi * t

    def zc(t):                                 # Mittellinie (durch die Stufenmitten)
        return z0 + h * (0.5 + t)

    def zn(t):                                 # Vorderkantenlinie
        return z0 + h * (1 + t)

    # Stufen (Gitterrost) zwischen den Wangen
    d_mark = s * float(p["markierung_tiefe"]) / rl
    for k in range(1, m + 1):
        a0, a1 = W(k - 1), W(k)
        zt = z0 + k * h
        rr = [(ri + wd / 2, zt), (ra - wd / 2, zt), (ra - wd / 2, zt - td), (ri + wd / 2, zt - td)]
        stuecke = [(a0, a1, m_st)]
        if k in markiert:                     # Vorderkante (Seite zum Antritt) als eigener Streifen
            stuecke = [(a0, a0 + d_mark, p["material_markierung"]), (a0 + d_mark, a1, m_st)]
        for b0, b1, mat in stuecke:
            ringe = [[polar(r, a, z) for (r, z) in rr] for a in (b0, b1)]
            netz.ringe(ringe, mat, laengs_scharf=True)

    # Wangen (Flachstahl-Schrauben) innen und außen
    oben_w, unten_w = wh * 0.45, wh * 0.55
    t_ende = float(m)
    schritte = max(2, int(math.ceil(math.degrees(dphi * t_ende) / bg)))
    t_werte = sorted(set([t_ende * i / schritte for i in range(schritte + 1)]
                         + ([max(0.0, (unten_w / h) - 0.5)] if (unten_w / h) - 0.5 < t_ende else [])))
    for r in (ri, ra):
        ringe = []
        for t in t_werte:
            a = W(t)
            top = zn(t) + fl if (fl is not None and r == ra) else zc(t) + oben_w
            bot = max(z0, zc(t) - unten_w)
            ringe.append([polar(r - wd / 2, a, bot), polar(r + wd / 2, a, bot),
                          polar(r + wd / 2, a, top), polar(r - wd / 2, a, top)])
        netz.ringe(ringe, m_wa, glatt=True, laengs_scharf=True)

    # Podest oben
    a_f = W(m)
    a_e = a_f
    if p["podest_oben"]:
        a_e = a_f + s * math.radians(plan["podest_grad"])
        bp = bogen_punkte(1, a_f, a_e, 0, 5.0)
        winkel = [math.atan2(q[1], q[0]) for q in bp]
        rr = [(rz, H), (ra, H), (ra, H - td), (rz, H - td)]
        netz.ringe([[polar(r, a, z) for (r, z) in rr] for a in winkel], m_st, laengs_scharf=True)
        # Randträger außen (Fußleiste/Rahmen) und unter der Platte radiale Träger
        rr = [(ra - wd / 2, H - 0.15), (ra + wd / 2, H - 0.15), (ra + wd / 2, H + 0.1), (ra - wd / 2, H + 0.1)]
        netz.ringe([[polar(r, a, z) for (r, z) in rr] for a in winkel], m_wa, glatt=True, laengs_scharf=True)
        for a in (a_f, (a_f + a_e) / 2, a_e):
            netz.balken(polar(rz, a, H - td - 0.06), polar(ra, a, H - td - 0.06), 0.06, 0.12, m_wa)
        if kol is not None:
            rr = [(rz, H), (ra, H), (ra, H - 0.15), (rz, H - 0.15)]
            kol.ringe([[polar(r, a, z) for (r, z) in rr] for a in winkel], None, laengs_scharf=True)

    # Geländer
    pfa = float(p["pfosten_abstand"])
    gh, pgh = float(p["gelaender_hoehe"]), float(p["podest_gelaender_hoehe"])
    seiten = {"aussen": [ra], "innen": [ri], "beide": [ri, ra], "keine": []}.get(p["gelaender"])
    if seiten is None:
        raise ValueError("gelaender: aussen | innen | beide | keine")
    r_ans = p.get("podest_anschluss_radius")
    r_ende = float(r_ans) if r_ans is not None else rz + 0.1
    for r in seiten:
        # Basis = Vorderkantenlinie am Lauf; auf dem Podest die Podestfläche
        n_s = max(2, int(math.ceil(math.degrees(dphi * m) / bg)))
        ts = [m * i / n_s for i in range(n_s + 1)]
        basis = [polar(r, W(t), zn(t) if t < m else H) for t in ts]
        hand = [polar(r, W(t), zn(t) + gh) for t in ts]
        hand[-1] = polar(r, W(m), H + pgh)   # Übergang auf Podesthöhe
        if p["podest_oben"] and r == ra:
            bp = bogen_punkte(r, a_f, a_e, H, 5.0)[1:]
            basis += bp
            hand += [(q[0], q[1], H + pgh) for q in bp]
            # Stirnseite des Podests zur Wand hin schließen (oder bis zum Anschluss an ein anderes Geländer)
            ende_innen = polar(r_ende, a_e, H)
            basis.append(ende_innen)
            hand.append((ende_innen[0], ende_innen[1], H + pgh))
            if fl is not None:   # Fußleiste an der Stirnseite (außen trägt sie der Randträger)
                netz.balken(polar(ra, a_e, H + fl / 2), polar(r_ende, a_e, H + fl / 2), 0.01, fl, m_wa)
        # Pfosten: gleichmäßig nach Lauflänge, unten auf der Wange bzw. dem Podest
        L = r * dphi * m
        teile = max(1, int(math.ceil(L / pfa)))
        pf = [polar(r, W(m * i / teile), 0) for i in range(teile + 1)]
        if p["podest_oben"] and r == ra:
            pf += [polar(r, (a_f + a_e) / 2, 0), polar(r, a_e, 0)]
            if r_ans is None:
                pf.append(polar(r_ende, a_e, 0))

        def unten(q, r=r):
            a = math.atan2(q[1], q[0])
            t = ((a - phi0) * s) % (2 * math.pi) / dphi
            if math.hypot(q[0], q[1]) < r - 0.05 or t > m + 1e-6:
                return H
            if fl is not None and r == ra:
                return zn(t) + fl
            return zc(t) + oben_w

        ku = [(q[0], q[1], q[2] + fl) for q in basis] if (fl is not None and r == ra) else None
        gelaender_lauf(netz, kol, basis, gh, mg, pfosten=pf, fuss=False, pfosten_unten=unten, oben_extra=hand,
                       knie_seiten=p["knieleiste_seiten"], knie_unten=ku)

    # Stützen (Konsolen zur Wand) entlang des Laufs und unter dem Podest
    if p["stuetzen"]:
        L = rl * dphi * m
        teile = max(1, int(math.ceil(L / float(p["stuetzen_abstand"]))))
        tlist = [m * i / teile for i in range(1, teile + 1)]
        orte = [(W(t), zc(t) - unten_w) for t in tlist]
        if p["podest_oben"]:
            orte.append((a_e, H - td - 0.12))
        for a, zb in orte:
            if zb - 0.45 < z0:
                continue
            netz.balken(polar(rz, a, zb - 0.05), polar(ra + 0.03, a, zb - 0.05), 0.06, 0.1, m_wa)
            netz.balken(polar(rz, a, zb - 0.1 - 0.7 * (ra - rz)), polar(ra - 0.05, a, zb - 0.08), 0.05, 0.05, m_wa)

    # Kollision: Rampe durch die Stufenmitten (von Boden bis Podesthöhe)
    if kol is not None:
        t0, t1 = -0.5, m + 0.5
        n_k = max(2, int(math.ceil(math.degrees(dphi * (t1 - t0)) / 6.0)))
        ringe = []
        for i in range(n_k + 1):
            t = t0 + (t1 - t0) * i / n_k
            a = W(t)
            z = min(zc(t), H)
            ringe.append([polar(ri, a, z - 0.15), polar(ra, a, z - 0.15), polar(ra, a, z), polar(ri, a, z)])
        kol.ringe(ringe, None, laengs_scharf=True)

    def tangente(a):
        return (-math.sin(a) * s, math.cos(a) * s, 0.0)

    a_mid = (a_f + a_e) / 2
    anker = {
        "unten_antritt": polar(rl, W(-0.5), z0),
        "oben_austritt": polar(rz, a_mid, H) if p["podest_oben"] else polar(rl, W(m + 0.5), H),
        "oben_podest": polar(rl, a_mid, H),
        "achse_unten": (0.0, 0.0, z0),
    }
    richtung = {
        "unten_antritt": tangente(W(0)),
        "oben_austritt": (-math.cos(a_mid), -math.sin(a_mid), 0.0) if p["podest_oben"] else tangente(W(m)),
        "oben_podest": tangente(a_mid),
        "achse_unten": (0.0, 0.0, 1.0),
    }
    info = {k: (round(v, 5) if isinstance(v, float) else v) for k, v in plan.items() if k != "hinweise"}
    breite_austritt = math.degrees(p["podest_laenge"] / max(rz, 0.1)) if p["podest_oben"] else 0
    info["austritt_winkel_grad"] = round(math.degrees(a_mid) % 360, 3)
    # Lücke, die ein Dachgeländer (Radius ≈ radius_zylinder) für den Austritt braucht
    info["dach_luecke_grad"] = [round(math.degrees(min(a_f, a_e)) % 360, 3),
                                round((math.degrees(min(a_f, a_e)) + abs(math.degrees(a_e - a_f))) % 360, 3)]
    info["austritt_breite_grad"] = round(breite_austritt, 3)
    return netz, kol, anker, richtung, info, plan["hinweise"]


def baue_treppe_gerade(p):
    H = float(p["hoehe"])
    plan = stufen_plan(H, float(p["stufenhoehe_max"]), float(p["auftritt_min"]), p.get("auftritt"), p.get("laenge"))
    h, m, a = plan["stufenhoehe"], plan["auftritte"], plan["auftritt"]
    b, wh, td = float(p["breite"]), float(p["wangen_hoehe"]), float(p["stufen_dicke"])
    wd = 0.03
    xl, xr = -b / 2, b / 2
    mg = p["material_gelaender"]
    netz = Netz(p["name"])
    kol = Netz(p["name"] + "-colonly") if p["kollision"] else None
    L = m * a
    # Stufen
    for k in range(1, m + 1):
        netz.quader((xl + wd / 2, (k - 1) * a, k * h - td), (xr - wd / 2, k * a, k * h), "Grating")
    if m == 0:
        L = 0.0

    def zc(y):
        return h * (0.5 + y / a)

    def zn(y):
        return h * (1 + y / a)

    oben_w, unten_w = wh * 0.45, wh * 0.55
    if p["wangen"] and m > 0:
        y_boden = max(0.0, (unten_w / h - 0.5) * a)
        ys = sorted(set([0.0, min(y_boden, L), L]))
        for x in (xl, xr):
            ringe = [[(x - wd / 2, y, max(0.0, zc(y) - unten_w)), (x + wd / 2, y, max(0.0, zc(y) - unten_w)),
                      (x + wd / 2, y, zc(y) + oben_w), (x - wd / 2, y, zc(y) + oben_w)] for y in ys]
            netz.ringe(ringe, "SteelDark", laengs_scharf=True)
    Lp = float(p["podest_laenge"]) if p["podest_oben"] else 0.0
    if p["podest_oben"]:
        netz.quader((xl, L, H - td), (xr, L + Lp, H), "Grating")
        for x in (xl, xr):
            netz.quader((x - wd / 2, L, H - 0.15), (x + wd / 2, L + Lp, H + 0.1), "SteelDark")
        netz.quader((xl, L + Lp - 0.03, H - 0.15), (xr, L + Lp, H - td), "SteelDark")
        if p["podest_stuetzen"] and H > 0.4:
            for x in (xl + 0.03, xr - 0.03):
                for y in (L + 0.03, L + Lp - 0.03):
                    netz.quader((x - 0.03, y - 0.03, 0.0), (x + 0.03, y + 0.03, H - 0.15), "SteelDark")
        if kol is not None:
            kol.quader((xl, L, H - 0.15), (xr, L + Lp, H), None)
    seiten = {"beide": [xl, xr], "links": [xl], "rechts": [xr], "keine": []}.get(p["gelaender"])
    if seiten is None:
        raise ValueError("gelaender: beide | links | rechts | keine")
    gh, pgh = float(p["gelaender_hoehe"]), float(p["podest_gelaender_hoehe"])
    for x in seiten:
        if m == 0:
            break
        basis = [(x, 0.0, zn(0.0)), (x, L, H)]
        hand = [(x, 0.0, zn(0.0) + gh), (x, L, H + pgh)]
        teile = max(1, int(math.ceil(math.hypot(L, H) / float(p["pfosten_abstand"]))))
        pf = [(x, L * i / teile, 0) for i in range(teile + 1)]
        if p["podest_oben"]:
            basis.append((x, L + Lp, H))
            hand.append((x, L + Lp, H + pgh))
            pf.append((x, L + Lp, 0))

        def unten(q):
            return H if q[1] > L - 1e-6 else zc(q[1]) + oben_w

        gelaender_lauf(netz, kol, basis, gh, mg, pfosten=pf, fuss=False, pfosten_unten=unten, oben_extra=hand)
    if kol is not None and m > 0:
        y0, y1 = -0.5 * a, L + 0.5 * a
        ringe = [[(xl, y, zc(y) - 0.15), (xr, y, zc(y) - 0.15), (xr, y, zc(y)), (xl, y, zc(y))] for y in (y0, y1)]
        kol.ringe(ringe, None, laengs_scharf=True)
    anker = {"unten_antritt": (0.0, -0.3, 0.0), "oben_austritt": (0.0, L + Lp, H), "oben_kante": (0.0, L, H)}
    richtung = {k: (0.0, 1.0, 0.0) for k in anker}
    info = {k: (round(v, 5) if isinstance(v, float) else v) for k, v in plan.items() if k != "hinweise"}
    info["lauflaenge"] = round(L, 5)
    return netz, kol, anker, richtung, info, plan["hinweise"]


def baue_leiter(p):
    H = float(p["hoehe"])
    b, w = float(p["breite"]), float(p["wandabstand"])
    n = max(1, int(math.ceil(H / float(p["sprossenabstand"]) - 1e-9)))
    sab = H / n
    ue = float(p["uebersteig"])
    mat = p["material"]
    netz = Netz(p["name"])
    kol = Netz(p["name"] + "-colonly") if p["kollision"] else None
    y = -w
    hd, hb = 0.065, 0.02           # Holm: Tiefe (y) × Breite (x)
    for x in (-b / 2, b / 2):
        netz.quader((x - hb / 2, y - hd / 2, 0.0), (x + hb / 2, y + hd / 2, H + ue), mat)
    for k in range(1, n + 1):
        z = k * sab
        netz.rohr([(-b / 2, y, z), (b / 2, y, z)], 0.015, mat, seiten=6)
    # Wandhalter
    zs = []
    z = min(float(p["wandhalter_abstand"]), H)
    while z < H + 1e-6:
        zs.append(z)
        z += float(p["wandhalter_abstand"])
    zs.append(H + 0.3)
    for z in zs:
        for x in (-b / 2, b / 2):
            netz.quader((x - 0.025, y + hd / 2, z - 0.03), (x + 0.025, 0.0, z + 0.03), mat)
    rs = p["rueckenschutz"]
    if rs is None:
        rs = H > 3.0
    kaefig = None
    if rs:
        rk = float(p["kaefig_radius"])
        yc = y - (0.7 - rk)                 # Käfigrücken 0,7 m hinter der Sprossenebene
        z_start = min(float(p["kaefig_start"]), H)
        z_ende = H + ue
        teile = max(1, int(math.ceil((z_ende - z_start) / float(p["kaefig_ringabstand"]))))
        reifen_z = [z_start + (z_ende - 0.03 - z_start) * i / teile for i in range(teile + 1)]   # Flachstahl bündig oben

        def reifen(z):
            bogen = [(rk * math.cos(math.radians(w_)), yc + rk * math.sin(math.radians(w_)), z)
                     for w_ in range(0, -181, -15)]
            return [(b / 2, y, z)] + bogen + [(-b / 2, y, z)]

        for z in reifen_z:
            netz.zug(reifen(z), rechteck_profil(0.01, 0.05), mat, laengs_scharf=True)
        nst = max(3, int(p["kaefig_staebe"]))
        for i in range(nst):
            wst = math.radians(-180 * (i + 0.5) / nst)
            q = (rk * math.cos(wst), yc + rk * math.sin(wst))
            netz.quader((q[0] - 0.02, q[1] - 0.005, z_start), (q[0] + 0.02, q[1] + 0.005, z_ende), mat)
        kaefig = {"start": z_start, "ende": z_ende, "reifen": len(reifen_z), "staebe": nst}
    if kol is not None:
        kol.quader((-b / 2 - 0.03, y - 0.04, 0.0), (b / 2 + 0.03, y + 0.04, H + ue), None)
    anker = {"unten_antritt": (0.0, y - 0.5, 0.0), "oben_austritt": (0.0, 0.0, H), "wand_unten": (0.0, 0.0, 0.0)}
    richtung = {"unten_antritt": (0.0, 1.0, 0.0), "oben_austritt": (0.0, 1.0, 0.0), "wand_unten": (0.0, -1.0, 0.0)}
    info = {"sprossen": n, "sprossenabstand": round(sab, 5), "rueckenschutz": bool(rs), "kaefig": kaefig}
    hinweise = []
    if H > 3.0 and not rs:
        hinweise.append("Leiter über 3 m ohne Rückenschutz.")
    return netz, kol, anker, richtung, info, hinweise


def _luecken_teilen(w0, w1, luecken):
    """Bereich [w0, w1] (Grad) ohne Lücken -> Liste zusammenhängender Läufe."""
    laeufe = [(w0, w1)]
    for l0, l1 in luecken or []:
        l0, l1 = float(l0), float(l1)
        if l1 < l0:
            l1 += 360
        neu = []
        for a, b in laeufe:
            # Lücke auch um ±360° verschoben prüfen
            for sh in (-360, 0, 360):
                g0, g1 = l0 + sh, l1 + sh
                if g1 <= a or g0 >= b:
                    continue
                if g0 > a:
                    neu.append((a, g0))
                a = max(a, g1)
            if a < b:
                neu.append((a, b))
        laeufe = [(a, b) for a, b in neu if b - a > 0.5]
    return laeufe


def baue_gelaender(p):
    netz = Netz(p["name"])
    kol = Netz(p["name"] + "-colonly") if p["kollision"] else None
    hoehe = float(p["hoehe"])
    mat = p["material"]
    bg = max(1.0, float(p["bogen_grad"]))
    anker, richtung = {}, {}
    laeufe_info = []
    if p["pfad"] == "kreis":
        r = float(p["radius"])
        z = float(p["hoehe_boden"])
        w0, w1 = float(p["winkel_start"]), float(p["winkel_ende"])
        voll = abs(w1 - w0) >= 360 - 1e-6 and not p["luecken"]
        if voll:
            pts = bogen_punkte(r, math.radians(w0), math.radians(w0 + 360), z, bg)[:-1]
            gelaender_lauf(netz, kol, pts, hoehe, mat, knie=p["knieleiste"], fuss=p["fussleiste"],
                           handlauf_d=p["handlauf_d"], pfosten_abstand=p["pfosten_abstand"], geschlossen=True,
                           knie_seiten=p["knieleiste_seiten"])
            laeufe_info.append([w0, w0 + 360])
            anker["anfang"] = polar(r, math.radians(w0), z)
        else:
            laeufe = _luecken_teilen(w0, w1, p["luecken"])
            for a, b in laeufe:
                pts = bogen_punkte(r, math.radians(a), math.radians(b), z, bg)
                gelaender_lauf(netz, kol, pts, hoehe, mat, knie=p["knieleiste"], fuss=p["fussleiste"],
                               handlauf_d=p["handlauf_d"], pfosten_abstand=p["pfosten_abstand"],
                               knie_seiten=p["knieleiste_seiten"])
                laeufe_info.append([round(a, 3), round(b, 3)])
            if not laeufe:
                raise ValueError("Geländer: kein Stück übrig (Lücken decken alles ab).")
            anker["anfang"] = polar(r, math.radians(laeufe[0][0]), z)
            anker["ende"] = polar(r, math.radians(laeufe[-1][1]), z)
            for i, (l0, l1) in enumerate(p["luecken"] or []):
                l0, l1 = float(l0), float(l1)
                if l1 < l0:
                    l1 += 360
                wm = math.radians((l0 + l1) / 2)
                anker[f"luecke{i}_mitte"] = polar(r, wm, z)
                richtung[f"luecke{i}_mitte"] = (-math.cos(wm), -math.sin(wm), 0.0)
        anker["mitte"] = (0.0, 0.0, z)
    elif p["pfad"] == "polylinie":
        pts = [ein(q, p["_oben"]) for q in p["punkte"]]
        if len(pts) < 2:
            raise ValueError("Geländer-Polylinie braucht mindestens zwei Punkte.")
        gelaender_lauf(netz, kol, pts, hoehe, mat, knie=p["knieleiste"], fuss=p["fussleiste"],
                       handlauf_d=p["handlauf_d"], pfosten_abstand=p["pfosten_abstand"], geschlossen=p["geschlossen"],
                       knie_seiten=p["knieleiste_seiten"])
        anker["anfang"] = pts[0]
        anker["ende"] = pts[-1]
        laeufe_info.append(len(pts))
    else:
        raise ValueError("gelaender.pfad: kreis | polylinie")
    for k in anker:
        richtung.setdefault(k, (0.0, 0.0, 1.0))
    return netz, kol, anker, richtung, {"laeufe": laeufe_info}, []


def baue_podest(p):
    netz = Netz(p["name"])
    kol = Netz(p["name"] + "-colonly") if p["kollision"] else None
    H, d, rh = float(p["hoehe"]), float(p["dicke"]), float(p["rahmen_hoehe"])
    mg = p["material_gelaender"]
    gh = float(p["gelaender_hoehe"])
    anker, richtung = {}, {}
    if p["form"] == "rechteck":
        bx, ty = float(p["breite"]), float(p["tiefe"])
        x0, x1, y0, y1 = -bx / 2, bx / 2, -ty / 2, ty / 2
        netz.quader((x0 + 0.02, y0 + 0.02, H - d), (x1 - 0.02, y1 - 0.02, H), "Grating")
        # Rahmen (Randträger, oben 0,1 m als Fußleiste)
        for (a, b) in [((x0, y0, H - rh), (x1, y0 + 0.03, H + 0.1)), ((x0, y1 - 0.03, H - rh), (x1, y1, H + 0.1)),
                       ((x0, y0, H - rh), (x0 + 0.03, y1, H + 0.1)), ((x1 - 0.03, y0, H - rh), (x1, y1, H + 0.1))]:
            netz.quader(a, b, "SteelDark")
        teile = max(1, int(math.ceil(bx / float(p["traeger_abstand"]))))
        for i in range(1, teile):
            x = x0 + bx * i / teile
            netz.quader((x - 0.03, y0, H - d - rh), (x + 0.03, y1, H - d), "SteelDark")
        if p["stuetzen"] and H > 0.3:
            nx = max(1, int(math.ceil(bx / 3.0)))
            ny = max(1, int(math.ceil(ty / 3.0)))
            for i in range(nx + 1):
                for j in range(ny + 1):
                    if 0 < i < nx and 0 < j < ny:
                        continue
                    x = x0 + 0.05 + (bx - 0.1) * i / nx
                    y = y0 + 0.05 + (ty - 0.1) * j / ny
                    netz.quader((x - 0.04, y - 0.04, 0.0), (x + 0.04, y + 0.04, H - rh), "SteelDark")
        if kol is not None:
            kol.quader((x0, y0, H - 0.15), (x1, y1, H), None)
        g = p["gelaender"]
        kanten = {"vorne": [(x1, y1), (x0, y1)], "hinten": [(x0, y0), (x1, y0)],
                  "links": [(x0, y1), (x0, y0)], "rechts": [(x1, y0), (x1, y1)]}
        if g == "umlaufend":
            pts = [(x0, y0, H), (x1, y0, H), (x1, y1, H), (x0, y1, H)]
            gelaender_lauf(netz, kol, pts, gh, mg, fuss=False, geschlossen=True)
        elif isinstance(g, (list, tuple)):
            for seite in g:
                if seite not in kanten:
                    raise ValueError("podest.gelaender-Seiten: vorne | hinten | links | rechts")
                pts = [(q[0], q[1], H) for q in kanten[seite]]
                gelaender_lauf(netz, kol, pts, gh, mg, fuss=False)
        elif g not in ("keine", None, False):
            raise ValueError("podest.gelaender: keine | umlaufend | [Seiten]")
        anker["oben_mitte"] = (0.0, 0.0, H)
        anker["kante_vorne"] = (0.0, y1, H)
        anker["kante_hinten"] = (0.0, y0, H)
        anker["kante_links"] = (x0, 0.0, H)
        anker["kante_rechts"] = (x1, 0.0, H)
        richtung = {"oben_mitte": (0.0, 0.0, 1.0), "kante_vorne": (0.0, 1.0, 0.0), "kante_hinten": (0.0, -1.0, 0.0),
                    "kante_links": (-1.0, 0.0, 0.0), "kante_rechts": (1.0, 0.0, 0.0)}
    elif p["form"] == "kreisring":
        ri, ra = float(p["radius_innen"]), float(p["radius_aussen"])
        w0, w1 = math.radians(float(p["winkel_start"])), math.radians(float(p["winkel_ende"]))
        voll = abs(w1 - w0) >= 2 * math.pi - 1e-6
        bp = bogen_punkte(1, w0, w1, 0, 5.0)
        if voll:
            bp = bp[:-1]
        winkel = [math.atan2(q[1], q[0]) for q in bp]

        def ringzug(rr, mat, ziel):
            ziel.ringe([[polar(r, a, z) for (r, z) in rr] for a in winkel], mat, laengs_scharf=True,
                       geschlossen=voll, glatt=True)

        ringzug([(ri, H), (ra, H), (ra, H - d), (ri, H - d)], "Grating", netz)
        ringzug([(ra - 0.03, H - rh), (ra, H - rh), (ra, H + 0.1), (ra - 0.03, H + 0.1)], "SteelDark", netz)
        L = ra * abs(w1 - w0)
        teile = max(1, int(math.ceil(L / float(p["traeger_abstand"]))))
        for i in range(teile + (0 if voll else 1)):
            a = w0 + (w1 - w0) * i / teile
            netz.balken(polar(ri, a, H - d - rh / 2), polar(ra, a, H - d - rh / 2), 0.06, rh, "SteelDark")
            if p["stuetzen"] and i % 2 == 0 and H > 0.6:
                netz.balken(polar(ri, a, H - d - rh - 0.6 * (ra - ri)), polar(ra - 0.05, a, H - d - rh), 0.05, 0.05,
                            "SteelDark")
        if kol is not None:
            ringzug([(ri, H), (ra, H), (ra, H - 0.15), (ri, H - 0.15)], None, kol)
        if p["gelaender"] == "aussen":
            r = ra - 0.015
            for a, b in _luecken_teilen(math.degrees(w0), math.degrees(w1), p["gelaender_luecken"]):
                pts = bogen_punkte(r, math.radians(a), math.radians(b), H)
                if voll and not p["gelaender_luecken"]:
                    gelaender_lauf(netz, kol, pts[:-1], gh, mg, fuss=False, geschlossen=True)
                else:
                    gelaender_lauf(netz, kol, pts, gh, mg, fuss=False)
        elif p["gelaender"] not in ("keine", None, False):
            raise ValueError("podest.gelaender (kreisring): keine | aussen")
        wm = (w0 + w1) / 2
        anker["oben_mitte"] = polar((ri + ra) / 2, wm, H)
        anker["anfang"] = polar((ri + ra) / 2, w0, H)
        anker["ende"] = polar((ri + ra) / 2, w1, H)
        richtung = {"oben_mitte": (0.0, 0.0, 1.0), "anfang": (math.sin(w0), -math.cos(w0), 0.0),
                    "ende": (-math.sin(w1), math.cos(w1), 0.0)}
    else:
        raise ValueError("podest.form: rechteck | kreisring")
    return netz, kol, anker, richtung, {}, []


def baue_rohr(p):
    netz = Netz(p["name"])
    kol = Netz(p["name"] + "-colonly") if p["kollision"] else None
    D = float(p["durchmesser"])
    R = float(p["bogen_radius"]) if p.get("bogen_radius") is not None else 1.5 * D
    pts = [ein(q, p["_oben"]) for q in p["punkte"]]
    if len(pts) < 2:
        raise ValueError("Rohr braucht mindestens zwei Punkte.")
    pfad = bogen_polylinie(pts, R)
    netz.rohr(pfad, D / 2, p["material"], seiten=int(p["seiten"]))
    laenge = sum(v_len(v_sub(pfad[i + 1], pfad[i])) for i in range(len(pfad) - 1))
    if p["flansche"] == "enden":
        t = 0.02 + 0.1 * D
        for ende, nach in ((pfad[0], pfad[1]), (pfad[-1], pfad[-2])):
            d = v_norm(v_sub(nach, ende))
            netz.rohr([v_sub(ende, v_mul(d, 0.002)), v_add(ende, v_mul(d, t))], 0.8 * D, p["material_flansch"],
                      seiten=int(p["seiten"]))
    elif p["flansche"] not in ("keine", None, False):
        raise ValueError("rohr.flansche: enden | keine")
    if kol is not None:
        kol.zug(pfad, kreis_profil(D / 2, 6), None)
    anker = {"anfang": pfad[0], "ende": pfad[-1]}
    richtung = {"anfang": v_norm(v_sub(pfad[0], pfad[1])), "ende": v_norm(v_sub(pfad[-1], pfad[-2]))}
    return netz, kol, anker, richtung, {"laenge_m": round(laenge, 4), "bogen_radius": round(R, 4)}, []


def baue_ringoese(p):
    netz = Netz(p["name"])
    kol = Netz(p["name"] + "-colonly") if p["kollision"] else None
    di, dr = float(p["innen_d"]), float(p["draht"])
    R = di / 2 + dr / 2                       # Mittellinie des Rings
    hals, tief = float(p["hals_hoehe"]), float(p["einbindetiefe"])
    dreh = math.radians(float(p["drehung"]))
    seg, seiten = max(6, int(p["segmente"])), max(4, int(p["seiten"]))
    zm = hals + R + dr / 2                    # Ringmitte über der Oberfläche
    c, s_ = math.cos(dreh), math.sin(dreh)

    def rot(q):
        return (q[0] * c - q[1] * s_, q[0] * s_ + q[1] * c, q[2])

    # Ring senkrecht in der X/Z-Ebene (Blender), vor der Drehung
    mitte = [(R * math.sin(2 * math.pi * i / seg), 0.0, zm - R * math.cos(2 * math.pi * i / seg)) for i in range(seg)]
    netz.rohr([rot(q) for q in mitte], dr / 2, p["material"], seiten=seiten, oben=(0.0, 1.0, 0.0), geschlossen=True)
    # Hals/Fuß: kurzer senkrechter Bolzen von unter der Oberfläche bis in den Ring
    netz.rohr([(0.0, 0.0, -tief), (0.0, 0.0, hals + dr * 0.5)], dr * 0.6, p["material"], seiten=seiten,
              oben=(1.0, 0.0, 0.0))
    # Ankerplatte am Fußende (im Beton, hält den Bolzen)
    netz.rohr([(0.0, 0.0, -tief), (0.0, 0.0, -tief + 0.012)], dr * 1.4, p["material"], seiten=seiten,
              oben=(1.0, 0.0, 0.0))
    if kol is not None:
        kol.quader(rot((-R - dr / 2, -dr / 2, 0.0)), rot((R + dr / 2, dr / 2, zm + R + dr / 2)), None)
    anker = {"unten_mitte": (0.0, 0.0, 0.0), "haken": (0.0, 0.0, zm + R)}
    richtung = {"unten_mitte": (0.0, 0.0, 1.0), "haken": (0.0, 0.0, 1.0)}
    info = {"ring_aussen_d": round(di + 2 * dr, 4), "ueberstand_m": round(zm + R + dr / 2, 4)}
    return netz, kol, anker, richtung, info, []


BAUER = {
    "wendeltreppe": baue_wendeltreppe,
    "treppe_gerade": baue_treppe_gerade,
    "leiter": baue_leiter,
    "gelaender": baue_gelaender,
    "podest": baue_podest,
    "rohr": baue_rohr,
    "ringoese": baue_ringoese,
}


def bauen(art, parameter, oben="+Y"):
    """Reiner Rechenteil: (netz, kol, anker, richtung, info, hinweise, parameter_voll)."""
    p = parameter_mit_standard(art, parameter)
    p["_oben"] = oben
    netz, kol, anker, richtung, info, hinweise = BAUER[art](p)
    p.pop("_oben", None)
    return netz, kol, anker, richtung, info, hinweise, p


# ----------------------------------------------------------------------------
# Blender-Teil
# ----------------------------------------------------------------------------
def _linear(hexfarbe):
    h = hexfarbe.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c]


def _material(name):
    import bpy
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    farbe, metall, rauh = MATERIALIEN.get(name, ("#808080", 0.0, 0.7))
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*_linear(farbe), 1.0)
        bsdf.inputs["Metallic"].default_value = metall
        bsdf.inputs["Roughness"].default_value = rauh
    m.diffuse_color = (*_linear(farbe), 1.0)
    return m


def _json_sauber(o):
    """Für Blender-ID-Properties: None weglassen, Tupel zu Listen."""
    if isinstance(o, dict):
        return {str(k): _json_sauber(v) for k, v in o.items() if v is not None}
    if isinstance(o, (list, tuple)):
        return [_json_sauber(v) for v in o]
    return o


def netz_zu_objekt(netz, extras):
    import bmesh
    import bpy
    me = bpy.data.meshes.new(netz.name)
    bm = bmesh.new()
    bv = [bm.verts.new(v) for v in netz.verts]
    for idx, mat, glatt in netz.faces:
        try:
            f = bm.faces.new([bv[i] for i in idx])
        except ValueError:
            continue
        f.material_index = mat
        f.smooth = glatt
    bm.verts.ensure_lookup_table()
    for (i, j) in netz.scharf:
        e = bm.edges.get((bv[i], bv[j]))
        if e is not None:
            e.smooth = False
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    for name in netz.materialien:
        me.materials.append(_material(name))
    o = bpy.data.objects.new(netz.name, me)
    bpy.context.scene.collection.objects.link(o)
    o["knetomati"] = _json_sauber(extras)
    return o


def exportieren(pfad, oben="+Y"):
    import bpy
    bpy.ops.object.select_all(action="DESELECT")
    for o in bpy.context.scene.objects:
        if o.type == "MESH":
            o.select_set(True)
    kw = dict(filepath=pfad, export_format="GLB", use_selection=True, export_yup=(oben == "+Y"),
              export_apply=False, export_extras=True)
    eig = bpy.ops.export_scene.gltf.get_rna_type().properties
    if "export_normals" in eig:
        kw["export_normals"] = True
    bpy.ops.export_scene.gltf(**kw)


def main():
    import bpy
    import _gemeinsam as g
    a = g.argumente()
    art = a[0]
    roh = a[1] if len(a) > 1 else ""
    if roh and not roh.lstrip().startswith("{") and os.path.isfile(roh):
        with open(roh, encoding="utf-8") as fh:
            roh = fh.read()
    parameter = json.loads(roh) if roh else {}
    schaden_param = parameter.pop("schaden", None)   # optional {seed, operationen}: verformte Fassung (schaden.py)
    glb = a[2]
    oben = a[3] if len(a) > 3 else "+Y"
    if oben not in ("+Y", "+Z"):
        raise ValueError(f"Nicht unterstützte Oben-Achse: {oben}")
    netz, kol, anker, richtung, info, hinweise, p = bauen(art, parameter, oben)
    anker_d = {k: aus(v, oben) for k, v in anker.items()}
    richtung_d = {k: aus(v, oben) for k, v in richtung.items()}
    extras = {"baustein": art, "parameter": p, "anker": anker_d, "anker_richtung": richtung_d}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if schaden_param:
        extras["schaden"] = schaden_param
    o = netz_zu_objekt(netz, extras)
    if schaden_param:
        import schaden as sch
        info = dict(info, schaden=sch.objekt_verformen(o, schaden_param, oben))
    objs = [o]
    if kol is not None and kol.verts:
        objs.append(netz_zu_objekt(kol, dict(extras, kollision=True)))
    os.makedirs(os.path.dirname(os.path.abspath(glb)), exist_ok=True)
    exportieren(glb, oben)
    objekte = []
    for ob in objs:
        objekte.append({"name": ob.name, "dreiecke": g.dreiecke([ob]),
                        "materialien": [m.name for m in ob.data.materials if m],
                        "kollision": ob.name.endswith("-colonly")})
    mn, mx = g.bbox([o])
    ausd = [mx[i] - mn[i] for i in range(3)]
    g.ergebnis({
        "baustein": art, "datei": glb, "oben": oben,
        "dreiecke": g.dreiecke([o]),
        "dreiecke_kollision": g.dreiecke(objs[1:]) if len(objs) > 1 else 0,
        "masse_m": [round(v, 5) for v in g.dateiachsen(ausd, oben)],
        "bbox_min": aus(mn, oben), "bbox_max": aus(mx, oben),
        "objekte": objekte, "anker": anker_d, "anker_richtung": richtung_d,
        "ursprung": URSPRUNG[art], "info": info, "hinweise": hinweise,
        "stufen_gemessen": _trittflaechen(o) if art in ("wendeltreppe", "treppe_gerade") else None,
        "parameter": _json_sauber(p),
    })


def _trittflaechen(o):
    """Höhen der nach oben zeigenden Gitterrost-Flächen (Stufen + Podest), aus dem fertigen Netz gemessen."""
    me = o.data
    idx = [i for i, m in enumerate(me.materials) if m and m.name == "Grating"]
    hoehen = set()
    for poly in me.polygons:
        if poly.material_index in idx and poly.normal.z > 0.99:
            hoehen.add(round(poly.center.z, 4))
    return sorted(hoehen)


import bausteine_strecke; bausteine_strecke.registrieren(sys.modules[__name__])  # Strecken-Bausteine (BG5)
import bausteine_fahrzeug; bausteine_fahrzeug.registrieren(sys.modules[__name__])  # rad, leuchte, fuge, sticker_flaeche, kette (BG4)
import bausteine_bau; bausteine_bau.registrieren(sys.modules[__name__])  # behaelter, mauerfeld (Bauwerke)
import bausteine_gehaeuse; bausteine_gehaeuse.registrieren(sys.modules[__name__])  # schaltschrank (Gehäuse)
import bausteine_kisten; bausteine_kisten.registrieren(sys.modules[__name__])  # kiste, palette, gitterbox, sackpalette
import bausteine_bahn; bausteine_bahn.registrieren(sys.modules[__name__])  # radsatz, drehgestell, mittelpufferkupplung, untergestell (Bahn)
import bausteine_gleis; bausteine_gleis.registrieren(sys.modules[__name__])  # gleis_schiene, gleis_schwelle, schotterbett, gleis, gleisjoch, weiche (Gleis-Baukasten)

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import _gemeinsam as g
        g.fehler_beenden(e)
