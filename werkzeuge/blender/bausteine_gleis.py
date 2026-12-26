"""Gleis-Baukasten: Schiene, Schwellen, Schotterbett, Gleis-Modul, Gleisjoch und Weiche (links, rechts, Y).

Alles wird in **Dateiachsen** gerechnet (glTF: x quer, rechts +; y oben; z längs, Fahrtrichtung −Z). Der Ursprung
liegt auf der Schienenoberkante (SO) in Gleismitte, ein Modul reicht von z = +L/2 (Anschluss A) bis z = −L/2
(Anschluss B). Quer zur Fahrtrichtung zählt u (rechts +), längs die Weglänge s ab A.

Grundidee: Jedes Teil wird zuerst **gerade** gebaut (s, u, v) und dann über einen ``Weg`` (Gerade oder Kreisbogen)
abgebildet. Genau so biegt auch ein Kurvenbauer im Spiel ein gerades Modul („bend_along −z“). Ein Bogen-Modul,
der Zweig einer Weiche und ein im Spiel gebogenes gerades Modul haben deshalb dieselbe Geometrie, die Stöße
stehen senkrecht auf der Gleisachse und sind bündig.

Teile (alle ohne bpy, Rückgabe ``GNetz`` in Dateiachsen):
- ``schiene``         Schienenstrang über ``profil_zug`` (bausteine_strecke) mit dem Schienenprofil, Material je
                      Profilkante (Kopf SteelWorn, Rest Rust), Stützpunkte für den Kurvenbauer.
- ``schwelle``        Beton- oder Holzschwelle (Detail voll/mittel/einfach), Halteplatten nur mit sichtbaren Flächen,
                      Varianten (Abplatzung, Druckstellen, Stirnrisse, Lageversatz) über einen Seed.
- ``schotterbett``    Querschnitt nach Profil, UV planar x/5 und z/5 (nahtlos über Module), Vertexfarben:
                      Ölstreifen, verdichtete Schulter, Variante sauber oder bewachsen (Moos außerhalb des Radlaufs).
- ``gleis``           Modul aus Schotter, Schwellen (Raster L/38, erste Mitte bei Teilung/2) und Schienen.
- ``gleisjoch``       verlegbares Joch (Schienen + Schwellen) als genauer Abschnitt des Streckengleises.
- ``weiche``          links, rechts oder Y: Zungen (Hub), Herzstück mit Flügelschienen, Radlenker, Antrieb,
                      Weichensignal, Weichenschwellen; dazu eine Zerstört-Fassung.

Zusammensetzen als GLB (Knoten, Anschlüsse, Clips, auf Wunsch über eine Vorlage-GLB, deren Knoten, extras und
Clips erhalten bleiben): ``blender -b --factory-startup --python bausteine_gleis.py -- <spec.json>``.
Die Bausteine ``gleis_schiene``, ``gleis_schwelle``, ``schotterbett``, ``gleis``, ``gleisjoch`` und ``weiche``
sind außerdem in bausteine.py registriert (dort als ein Objekt).
"""
from __future__ import annotations

import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

bs = None   # Modul bausteine (registrieren); für profil_zug und Materialien

# ----------------------------------------------------------------------------
# Normwerte (Standard; alle überschreibbar)
# ----------------------------------------------------------------------------
TEILUNG = 25.0 / 38.0

SCHIENE_PROFIL = [(-0.075, -0.18), (0.075, -0.18), (0.075, -0.167), (0.013, -0.144), (0.011, -0.058),
                  (0.036, -0.044), (0.036, 0.0), (-0.036, 0.0), (-0.036, -0.044), (-0.011, -0.058),
                  (-0.013, -0.144), (-0.075, -0.167)]
SCHIENE_MATERIAL = [None, "Rust", "Rust", "Rust", "Rust", "Rust", "SteelWorn", "Rust", "Rust", "Rust", "Rust",
                    "Rust"]
# Fernstufe: gleicher Kopf, vereinfachter Fuß und Steg (8 Punkte)
SCHIENE_PROFIL_FERN = [(-0.075, -0.18), (0.075, -0.18), (0.012, -0.15), (0.036, -0.044), (0.036, 0.0),
                       (-0.036, 0.0), (-0.036, -0.044), (-0.012, -0.15)]
SCHIENE_MATERIAL_FERN = [None, "Rust", "Rust", "Rust", "SteelWorn", "Rust", "Rust", "Rust"]

SCHOTTER_PROFIL = [(-2.6, -0.74), (-2.5, -0.64), (-1.7, -0.24), (0.0, -0.23), (1.7, -0.24), (2.5, -0.64),
                   (2.6, -0.74)]
# Organischer Querschnitt (Standard): gleiche Hülle (5,2 × 0,51 m, Fuß −0,74, Gelände −0,64), aber gerundete Krone
# (kein Knick bei ±1,7) und gewölbte Böschung wie aufgeschütteter Schotter. Mit ``schotter_rauschen`` bekommt jeder
# Querschnitt im Modul eine eigene, unregelmäßige Form; an den Modulenden (Stöße) gilt genau dieses Profil.
SCHOTTER_PROFIL_RUND = [(-2.6, -0.74), (-2.48, -0.628), (-2.02, -0.40), (-1.68, -0.262), (-1.25, -0.2538),
                        (0.0, -0.23), (1.25, -0.2538), (1.68, -0.262), (2.02, -0.40), (2.48, -0.628), (2.6, -0.74)]
# Fernstufe: ohne die Punkte bei ±1,25 (liegen im Grundprofil auf der Geraden zwischen 0 und ±1,68, darum haben alle
# Stufen am Stoß genau denselben Querschnitt; im Inneren tragen sie Rauschen)
SCHOTTER_PROFIL_RUND_FERN = [p for p in SCHOTTER_PROFIL_RUND if abs(abs(p[0]) - 1.25) > 1e-9]
SCHOTTER_FORMEN = ("organisch", "eckig")
SCHOTTER_RAND_M = 1.6             # Auslauf des Rauschens zu den Modulenden (dort exakt SCHOTTER_PROFIL_RUND)

NORM = {
    "spur_mitte": 0.836,          # Schienenmitten x = ±spur_mitte
    "kopf_breite": 0.072,
    "rille": 0.045,               # Spurrille an Radlenker und Flügelschiene
    "schwelle_laenge": 2.6,
    "schwelle_breite": 0.25,
    "schwelle_hoehe": 0.16,
    "schwelle_unten": -0.34,
    "teilung": TEILUNG,           # 38 Schwellen je 25 m
    "modul_laenge": 25.0,
    "planum": -0.64,
    "uv_kachel": 5.0,
    "lichtraum_halb": 2.1,
    "lichtraum_hoehe": 5.2,
    "radius_min": 60.0,
}

MATERIALIEN_GLEIS = {
    "SteelWorn": ("#a9adb2", 0.85, 0.35),
    "Ballast": ("#655f58", 0.0, 0.95),
    "BallastBewachsen": ("#5c5e4a", 0.0, 0.95),
    "Wood": ("#53433a", 0.0, 0.85),
    "Marking": ("#dcdcd4", 0.0, 0.6),
    "Grime": ("#141416", 0.0, 0.95),
}

SCHWELLEN_ARTEN = ("beton", "holz")
SCHWELLE_UV_KACHEL = 3.0          # UV-Kachel des Schwellenkörpers (m); u = x/3 + 0,5
DETAILS = ("voll", "mittel", "einfach")
WEICHEN_ARTEN = ("links", "rechts", "y")


# ----------------------------------------------------------------------------
# Netz in Dateiachsen mit UV (Blender-UV) und Vertexfarbe je Ecke
# ----------------------------------------------------------------------------
class GNetz:
    def __init__(self, name):
        self.name = name
        self.verts = []
        self.faces = []          # (indices, materialname, glatt)
        self.uv = []             # je Fläche Liste (u, v) oder None
        self.farben = []         # je Fläche Liste rgb je Ecke

    @property
    def materialien(self):
        out = []
        for _, m, _ in self.faces:
            if m not in out:
                out.append(m)
        return out

    def punkt(self, p):
        self.verts.append((float(p[0]), float(p[1]), float(p[2])))
        return len(self.verts) - 1

    def flaeche(self, idx, material, uv=None, farbe=None, glatt=False):
        idx = tuple(idx)
        if farbe is None:
            farbe = [(1.0, 1.0, 1.0)] * len(idx)
        elif isinstance(farbe[0], (int, float)):
            farbe = [tuple(farbe)] * len(idx)
        self.faces.append((idx, material, glatt))
        self.uv.append(list(uv) if uv is not None else None)
        self.farben.append([tuple(c) for c in farbe])

    def anhaengen(self, anderes):
        basis = len(self.verts)
        self.verts.extend(anderes.verts)
        for (idx, m, gl), uv, fa in zip(anderes.faces, anderes.uv, anderes.farben):
            self.faces.append((tuple(basis + i for i in idx), m, gl))
            self.uv.append(uv)
            self.farben.append(fa)
        return self

    def abbilden(self, fn):
        self.verts = [tuple(float(c) for c in fn(v)) for v in self.verts]
        return self

    def faerben(self, fn, material=None):
        """Farbe je Ecke mit fn(punkt) -> rgb multiplizieren (optional nur ein Material)."""
        for k, (idx, m, _) in enumerate(self.faces):
            if material is not None and m != material:
                continue
            self.farben[k] = [tuple(a * b for a, b in zip(c, fn(self.verts[i]))) for c, i in zip(self.farben[k], idx)]
        return self

    def uv_planar(self, kachel=5.0, material=None):
        """UV planar aus x und z (Blender-UV: u = x/kachel, v = −z/kachel; im glTF wird daraus v = 1 + z/kachel)."""
        for k, (idx, m, _) in enumerate(self.faces):
            if material is None or m == material:
                self.uv[k] = [(self.verts[i][0] / kachel, -self.verts[i][2] / kachel) for i in idx]
        return self

    def uv_box(self, kachel=1.0, versatz=(0.0, 0.0), nur_leere=True, material=None):
        """UV als Würfelprojektion in Metern/``kachel`` (je Fläche nach der größten Normalenkomponente: oben/unten
        x–z, Längsseiten x–y, Stirnseiten z–y). ``versatz`` verschiebt die Kachel (z. B. je Schwelle anders, damit
        sich eine Detailtextur nicht sichtbar wiederholt). ``nur_leere``: vorhandene UV bleiben. ``material``: nur
        Flächen dieses Materials."""
        du, dv = versatz
        for k, (idx, m, _) in enumerate(self.faces):
            if (nur_leere and self.uv[k] is not None) or (material is not None and m != material):
                continue
            p = [self.verts[i] for i in idx]
            a, b, c = p[0], p[1], p[2]
            n = (abs((b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1])),
                 abs((b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2])),
                 abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])))
            ach = (0, 2) if n[1] >= max(n[0], n[2]) else ((0, 1) if n[2] >= n[0] else (2, 1))
            self.uv[k] = [(q[ach[0]] / kachel + du, q[ach[1]] / kachel + dv) for q in p]
        return self

    def uv_weg(self, weg, kachel=5.0, material=None):
        """UV entlang eines Weges (Gleisachse) statt planar: u = quer/kachel, v = (s − Start)/kachel, mit s und quer
        aus ``weg.projektion``. Auf einem geraden Weg ab z = +L/2 ist das genau ``uv_planar``; auf einem Bogen läuft
        die Kachel mit dem Gleis (wie ein vom Kurvenbauer gebogenes Modul) – Quer-Bänder einer Detailtextur
        (Ölstreifen, Bremsstaub) liegen dann auch im Zweig unter Gleismitte und Schienen."""
        z0 = weg.z0
        for k, (idx, m, _) in enumerate(self.faces):
            if material is None or m == material:
                uv = []
                for i in idx:
                    s, u = weg.projektion(self.verts[i][0], self.verts[i][2])
                    uv.append((u / kachel, (s - z0) / kachel))
                self.uv[k] = uv
        return self

    def dreiecke(self, material=None):
        return sum(len(f[0]) - 2 for f in self.faces if material is None or f[1] == material)

    def bbox(self):
        if not self.verts:
            return [0.0] * 3, [0.0] * 3
        mn = [min(v[i] for v in self.verts) for i in range(3)]
        mx = [max(v[i] for v in self.verts) for i in range(3)]
        return mn, mx

    def kopie(self, name=None):
        return GNetz(name or self.name).anhaengen(self)


def _zusammen(name, *netze):
    n = GNetz(name)
    for x in netze:
        if x is not None:
            n.anhaengen(x)
    return n


# ----------------------------------------------------------------------------
# Weg: Gleisachse (Gerade oder Kreisbogen)
# ----------------------------------------------------------------------------
class Weg:
    """Gleisachse ab ``start`` = (x, z) mit Startrichtung ``richtung`` (Radiant; 0 = −Z, positiv = nach links,
    also um +Y gedreht) und Krümmung k = ±1/radius (+ = Linksbogen). ``punkt(s, u, v)`` liefert den Punkt bei
    Weglänge s, quer u (rechts +) und Höhe v."""

    def __init__(self, laenge, radius=0.0, seite="links", start=(0.0, None), richtung=0.0):
        self.laenge = float(laenge)
        x0, z0 = start
        self.x0 = float(x0)
        self.z0 = float(self.laenge / 2 if z0 is None else z0)
        self.th0 = float(richtung)
        r = float(radius or 0.0)
        if r and r < 0:
            raise ValueError("radius muss positiv sein (Seite über „seite“).")
        if seite not in ("links", "rechts"):
            raise ValueError("seite: links | rechts")
        self.k = 0.0 if not r else (1.0 / r) * (1.0 if seite == "links" else -1.0)
        self.radius = r

    def lage(self, s):
        th = self.th0 + self.k * s
        if abs(self.k) < 1e-12:
            x = self.x0 - s * math.sin(self.th0)
            z = self.z0 - s * math.cos(self.th0)
        else:
            x = self.x0 + (math.cos(th) - math.cos(self.th0)) / self.k
            z = self.z0 - (math.sin(th) - math.sin(self.th0)) / self.k
        return x, z, th

    def punkt(self, s, u=0.0, v=0.0):
        x, z, th = self.lage(s)
        return (x + u * math.cos(th), v, z - u * math.sin(th))

    def ende(self):
        """(x, z, Richtung) am Ende."""
        return self.lage(self.laenge)

    def projektion(self, x, z):
        """(s, u) eines Punktes in Bezug auf die Achse (s außerhalb 0..L möglich)."""
        if abs(self.k) < 1e-12:
            dx, dz = x - self.x0, z - self.z0
            d = (-math.sin(self.th0), -math.cos(self.th0))
            r = (math.cos(self.th0), -math.sin(self.th0))
            return dx * d[0] + dz * d[1], dx * r[0] + dz * r[1]
        R = 1.0 / self.k
        # Mittelpunkt: Start + R · linke Normale (−cos th0, +sin th0)
        cx, cz = self.x0 - R * math.cos(self.th0), self.z0 + R * math.sin(self.th0)
        a0 = math.atan2(self.z0 - cz, self.x0 - cx)
        a = math.atan2(z - cz, x - cx)
        phi = (a0 - a) if self.k > 0 else (a - a0)
        phi = (phi + math.pi) % (2 * math.pi) - math.pi
        s = phi * abs(R)
        u = (math.hypot(x - cx, z - cz) - abs(R)) * (1.0 if self.k > 0 else -1.0)
        return s, u

    def abbildung(self, z_anfang=None):
        """Funktion für gerade gebaute Teile: (x, y, z) mit z längs (z_anfang = Wegbeginn) -> gebogener Punkt."""
        za = self.laenge / 2 if z_anfang is None else z_anfang

        def fn(p):
            return self.punkt(za - p[2], p[0], p[1])
        return fn


def marker_drehung(richtung):
    """Quaternion (x, y, z, w) einer Drehung um +Y um ``richtung`` (Radiant)."""
    return [0.0, math.sin(richtung / 2), 0.0, math.cos(richtung / 2)]


# ----------------------------------------------------------------------------
# Kleine Helfer
# ----------------------------------------------------------------------------
def _rng(seed, *salz):
    return random.Random(hash((int(seed),) + tuple(salz)) & 0xFFFFFFFF)


def _lerp(a, b, t):
    return a + (b - a) * t


def _glatt(a, b, x):
    if b == a:
        return 1.0 if x >= b else 0.0
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def _grau(f):
    return (f, f, f)


def _periodisch(s, laenge, seed, terme=3, amp=1.0):
    """Glatte Schwankung −amp..amp, periodisch über die Modullänge (Anfang = Ende: nahtlos)."""
    r = _rng(seed, 77)
    w = 0.0
    for k in range(1, terme + 1):
        w += math.sin(2 * math.pi * k * s / laenge + r.uniform(0, 2 * math.pi)) / k
    return amp * w / sum(1.0 / k for k in range(1, terme + 1))


def _stationen(laenge, stuetz, extra=()):
    n = max(1, int(round(laenge / stuetz))) if stuetz and stuetz > 0 else 1
    st = {round(laenge * i / n, 9) for i in range(n + 1)}
    st |= {round(e, 9) for e in extra if 0 < e < laenge}
    return sorted(st)


def _quader(netz, mn, mx, material, farbe=None, boden=False, ohne=()):
    """Quader (Dateiachsen) mit nach außen zeigenden Flächen. ``ohne``: Seiten weglassen (−x, +x, −y, +y, −z, +z)."""
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    p = [netz.punkt(q) for q in ((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                                  (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))]
    seiten = {"-z": (p[0], p[3], p[2], p[1]), "+z": (p[4], p[5], p[6], p[7]),
              "-x": (p[0], p[4], p[7], p[3]), "+x": (p[1], p[2], p[6], p[5]),
              "+y": (p[3], p[7], p[6], p[2]), "-y": (p[0], p[1], p[5], p[4])}
    for k, f in seiten.items():
        if k in ohne or (k == "-y" and not boden):
            continue
        netz.flaeche(f, material, farbe=farbe)


def _prisma(netz, umriss, y0, y1, material, farbe=None, deckel_unten=False, deckel_oben=True, seite_farbe=None):
    """Senkrechtes Prisma über einem Umriss [(x, z), …] (gegen den Uhrzeigersinn von oben gesehen = x→, z↑ … egal,
    die Richtung wird geprüft) von y0 bis y1."""
    pts = list(umriss)
    a = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if a > 0:            # im (x, z)-System gegen den Uhrzeigersinn -> von oben (+y) gesehen im Uhrzeigersinn
        pts = pts[::-1]
    n = len(pts)
    u = [netz.punkt((x, y0, z)) for x, z in pts]
    o = [netz.punkt((x, y1, z)) for x, z in pts]
    for i in range(n):
        j = (i + 1) % n
        netz.flaeche((u[i], u[j], o[j], o[i]), material, farbe=seite_farbe or farbe)
    if deckel_oben:
        netz.flaeche(tuple(o[::-1]), material, farbe=farbe)
    if deckel_unten:
        netz.flaeche(tuple(u), material, farbe=farbe)


def _ring_zug(netz, ringe, materialien, uv=None, farben=None, deckel=(False, False), deckel_material=None):
    """Ringe gleicher Länge (offenes oder geschlossenes Profil) verbinden. materialien je Profilkante (None = keine
    Fläche); Profil gilt als geschlossen, wenn len(materialien) == len(ring)."""
    k = len(ringe[0])
    kanten = len(materialien)
    ids = [[netz.punkt(p) for p in r] for r in ringe]
    for i in range(len(ringe) - 1):
        for j in range(kanten):
            m = materialien[j]
            if m is None:
                continue
            j2 = (j + 1) % k
            idx = (ids[i][j], ids[i][j2], ids[i + 1][j2], ids[i + 1][j])
            fa = None
            if farben is not None:
                fa = [farben(ringe[i][j]), farben(ringe[i][j2]), farben(ringe[i + 1][j2]), farben(ringe[i + 1][j])]
            netz.flaeche(idx, m, farbe=fa)
    if deckel[0]:
        netz.flaeche(tuple(reversed(ids[0])), deckel_material or materialien[1])
    if deckel[1]:
        netz.flaeche(tuple(ids[-1]), deckel_material or materialien[1])
    return ids


# ----------------------------------------------------------------------------
# Schiene (über profil_zug)
# ----------------------------------------------------------------------------
def _profil_zug_netz(punkte_datei, profil, materialien, kappen):
    """profil_zug (bausteine_strecke) entlang einer Polylinie in Dateiachsen; Rückgabe GNetz in Dateiachsen.
    Kanten mit Material None werden weggelassen (z. B. Schienenfuß unten), Deckel nur mit ``kappen``."""
    if bs is None:
        raise RuntimeError("bausteine_gleis ist nicht registriert (bausteine.py importieren).")
    weg = "_ohne_flaeche"
    p = {"pfad": "punkte", "punkte": [list(q) for q in punkte_datei], "profil": [list(q) for q in profil],
         "profil_materialien": [m or weg for m in materialien], "material": "Rust", "kachel_laenge": 1.0,
         "uv_quer": "umfang", "kollision": False, "name": "Schiene"}
    netz = bs.bauen("profil_zug", p)[0]
    g = GNetz("Schiene")
    g.verts = [(v[0], v[2], -v[1]) for v in netz.verts]          # Blender -> Datei
    k = len(profil)
    # UV in Metern: u = längs (profil_zug: v, Kachel etwa 1 m), v = um das Profil (profil_zug: u, 0..1); so laufen
    # Rostläufer einer Detailtextur (gestreckt entlang v) am Steg senkrecht wie an den Plattenseiten
    umfang = sum(math.dist(profil[i], profil[(i + 1) % k]) for i in range(k))
    for (idx, mi, gl), uv in zip(netz.faces, netz.uv):
        m = netz.materialien[mi]
        if m == weg:
            continue
        if len(idx) == k and not kappen:
            continue
        g.faces.append((tuple(idx), m, gl))
        g.uv.append(list(uv) if len(idx) == k else [(b, a * umfang) for a, b in uv])
        g.farben.append([(1.0, 1.0, 1.0)] * len(idx))
    return _nach_aussen(g)


def _orient_volumen(g):
    """Vorzeichenbehaftetes Volumen (Summe über Dreiecksfächer relativ zur Fußmitte); > 0 heißt
    Flächen zeigen nach außen (gilt näherungsweise auch für Röhren ohne Deckel)."""
    if not g.verts:
        return 0.0
    c = [sum(v[k] for v in g.verts) / len(g.verts) for k in range(3)]
    c[1] = min(v[1] for v in g.verts)        # Bezug in der Fußebene: der offene Schienenfuß zählt dann nicht
    vol = 0.0
    for idx, _, _ in g.faces:
        a = [g.verts[idx[0]][k] - c[k] for k in range(3)]
        for t in range(1, len(idx) - 1):
            b = [g.verts[idx[t]][k] - c[k] for k in range(3)]
            d = [g.verts[idx[t + 1]][k] - c[k] for k in range(3)]
            vol += (a[0] * (b[1] * d[2] - b[2] * d[1]) - a[1] * (b[0] * d[2] - b[2] * d[0])
                    + a[2] * (b[0] * d[1] - b[1] * d[0]))
    return vol / 6.0


def _nach_aussen(g):
    """Umlaufsinn aller Flächen umdrehen, falls das Netz nach innen zeigt (profil_zug liefert je nach Profil- und
    Wegrichtung innen liegende Normalen; im Spiel mit Rückseiten-Culling wäre die Schiene dann unsichtbar)."""
    if _orient_volumen(g) < 0:
        g.faces = [(tuple(reversed(idx)), m, gl) for idx, m, gl in g.faces]
        g.uv = [list(reversed(uv)) if uv is not None else None for uv in g.uv]
        g.farben = [list(reversed(fa)) for fa in g.farben]
    return g


def _schiene_farbe(p):
    """Verschmutzung am Fuß: unten dunkler, zum Kopf hin neutral."""
    t = _glatt(-0.18, -0.09, p[1])
    return _grau(_lerp(0.62, 1.0, t))


def schiene(laenge=25.0, u=0.0, z_anfang=None, stuetz=2.5, profil=None, materialien=None, kappen=False,
            weg=None, stationen=None, farben=True):
    """Ein Schienenstrang, gerade über ``profil_zug`` gebaut (Stützpunkte alle ``stuetz`` m, für den Kurvenbauer)
    und über ``weg`` abgebildet (Standard: gerade Achse von z = +L/2 nach −L/2). ``stationen``: eigene Weglängen
    der Stützpunkte (z. B. dichter in einem Krater)."""
    profil = profil or SCHIENE_PROFIL
    materialien = materialien or (SCHIENE_MATERIAL if profil is SCHIENE_PROFIL else SCHIENE_MATERIAL_FERN)
    if len(materialien) != len(profil):
        raise ValueError("schiene: ein Material je Profilkante.")
    za = laenge / 2 if z_anfang is None else z_anfang
    st = sorted(stationen) if stationen else _stationen(laenge, stuetz)
    pts = [(u, 0.0, za - s) for s in st]
    g = _profil_zug_netz(pts, profil, materialien, kappen)
    if farben:
        g.faerben(_schiene_farbe, "Rust")
    if weg is not None:
        g.abbilden(weg.abbildung(za))
    return g


def schiene_polylinie(punkte, profil=None, materialien=None, kappen=True, farben=True):
    """Schiene entlang einer Polylinie in Dateiachsen (Herzstück, Flügelschienen, Radlenker; Ecken auf Gehrung)."""
    profil = profil or SCHIENE_PROFIL
    materialien = materialien or (SCHIENE_MATERIAL if profil is SCHIENE_PROFIL else SCHIENE_MATERIAL_FERN)
    g = _profil_zug_netz([(p[0], 0.0, p[2]) if len(p) == 3 else (p[0], 0.0, p[1]) for p in punkte], profil,
                         materialien, kappen)
    if farben:
        g.faerben(_schiene_farbe, "Rust")
    return g


# ----------------------------------------------------------------------------
# Schwelle
# ----------------------------------------------------------------------------
def schwellen_lagen(laenge, teilung=TEILUNG, erste=None):
    """Weglängen der Schwellenmitten: erste Mitte bei ``erste`` (Standard Teilung/2), dann alle ``teilung`` m."""
    erste = teilung / 2 if erste is None else erste
    out, s = [], erste
    while s <= laenge - erste + 1e-6:
        out.append(round(s, 9))
        s += teilung
    return out


def _platte(netz, u, y, material, laenge_quer=0.34, unten=0.18, oben=0.10, hoehe=0.022, detail="mittel",
            schrauben=False, farbe=(0.5, 0.5, 0.5)):
    """Halteplatte (Rippenplatte mit Klemme) um Schienenmitte u auf Höhe y (Oberkante Schwelle), quer gestreckt.
    Querschnitt längs (z, y) ein Trapez; ``detail``: flach (nur Deckfläche) | mittel (Deckfläche + Schrägen) |
    voll (dazu Stirnseiten und Schraubenköpfe)."""
    x0, x1 = u - laenge_quer / 2, u + laenge_quer / 2
    zu, zo = unten / 2, oben / 2
    if detail == "flach":
        y1 = y + 0.012
        q = [netz.punkt(p) for p in ((x0, y1, zu), (x1, y1, zu), (x1, y1, -zu), (x0, y1, -zu))]
        netz.flaeche(q, material, farbe=farbe)
        return
    y1 = y + hoehe
    a = [netz.punkt(p) for p in ((x0, y, zu), (x0, y1, zo), (x0, y1, -zo), (x0, y, -zu))]
    b = [netz.punkt(p) for p in ((x1, y, zu), (x1, y1, zo), (x1, y1, -zo), (x1, y, -zu))]
    for j in range(3):
        netz.flaeche((a[j], b[j], b[j + 1], a[j + 1]), material, farbe=farbe)
    if detail == "voll":
        netz.flaeche((a[3], a[2], a[1], a[0]), material, farbe=farbe)
        netz.flaeche((b[0], b[1], b[2], b[3]), material, farbe=farbe)
        if schrauben:
            for sx in (x0 + 0.045, x1 - 0.045):
                r = 0.022
                _prisma(netz, [(sx - r, -r), (sx + r, -r), (sx + r, r), (sx - r, r)], y1 - 0.004, y1 + 0.018,
                        material, farbe=farbe)


def _schraube_kuppe(netz, x, z, y_unten, y_oben, material, r=0.022, farbe=(0.5, 0.5, 0.5)):
    """Schraubenkopf als flache vierseitige Kuppe (4 Dreiecke, ohne Boden), um 45° gedreht."""
    spitze = netz.punkt((x, y_oben, z))
    basis = [netz.punkt((x + dx * r, y_unten, z + dz * r)) for dx, dz in ((1, 0), (0, -1), (-1, 0), (0, 1))]
    for i in range(4):
        _flaeche_nach(netz, (basis[i], basis[(i + 1) % 4], spitze), material,
                      (netz.verts[basis[i]][0] + netz.verts[basis[(i + 1) % 4]][0] - 2 * x, 0.6,
                       netz.verts[basis[i]][2] + netz.verts[basis[(i + 1) % 4]][2] - 2 * z), farbe=farbe)


def _holz_alt_koerper(n, r, detail, laenge, breite, unten, yo, mat, stirnseiten, riss=True):
    """Körper einer alten, benutzten Holzschwelle: Querschnitt mit abgerundeten, je Ring verschieden abgenutzten
    Oberkanten (voll: zwei Facetten je Kante, sonst eine), leicht schwankender Breite und seitlicher Krümmung, an den
    Enden stärker gerundet und ausgefranst (Punkte einzeln versetzt), ein Stirnriss. Die Oberseite bleibt eben auf
    ``yo`` (die Unterlagsplatten liegen auf). Offene Unterseite wie die übrigen Fassungen."""
    L2, B2 = laenge / 2, breite / 2
    xs = {"voll": [-L2, -0.42, 0.42, L2], "mittel": [-L2, 0.0, L2], "einfach": [-L2, L2]}[detail]
    zwei = detail == "voll"
    ringe = []
    for i, x in enumerate(xs):
        ende = i in (0, len(xs) - 1)
        faktor = 1.4 if ende else 1.0
        cl, cr = (r.uniform(0.016, 0.038) * faktor for _ in range(2))
        wl, wr = r.uniform(-0.006, 0.003), r.uniform(-0.006, 0.003)
        dz = r.uniform(-0.007, 0.007)
        quer = [(-B2 - wl, unten), (-B2 - wl, yo - cl)]
        if zwei:
            quer.append((-B2 - wl + 0.29 * cl, yo - 0.29 * cl))
        quer += [(-B2 - wl + cl, yo), (B2 + wr - cr, yo)]
        if zwei:
            quer.append((B2 + wr - 0.29 * cr, yo - 0.29 * cr))
        quer += [(B2 + wr, yo - cr), (B2 + wr, unten)]
        ring = []
        for j, (z, y) in enumerate(quer):
            xx = x
            if ende and j:                             # ausgefranstes, nicht ganz gerades Ende (Fußecke bleibt)
                xx = x - (1 if x > 0 else -1) * r.uniform(0.0, 0.014)
            ring.append((xx, y, max(-B2, min(B2, z + dz))))      # Hülle bleibt 0,25 m tief
        ringe.append(ring)
    ids = [[n.punkt(p) for p in rr] for rr in ringe]
    k = len(ringe[0])
    for i in range(len(ids) - 1):
        for j in range(k - 1):
            n.flaeche((ids[i][j + 1], ids[i + 1][j + 1], ids[i + 1][j], ids[i][j]), mat)
    if detail == "einfach" and not stirnseiten:
        return
    for seite, ring in ((-1, ids[0]), (1, ids[-1])):
        if riss and seite > 0:
            # Stirnriss: Kerbe von oben in die Stirnseite (zwischen den beiden oberen Kantenpunkten)
            o1, o2 = k // 2 - 1, k // 2
            x = sum(n.verts[i][0] for i in ring) / k
            za, zb = n.verts[ring[o1]][2], n.verts[ring[o2]][2]
            zr = _lerp(za, zb, r.uniform(0.35, 0.65))
            tiefe = r.uniform(0.035, 0.06)
            k1, k2 = n.punkt((x, yo, zr - 0.005)), n.punkt((x, yo, zr + 0.005))
            k3, kk = n.punkt((x - 0.03, yo - tiefe, zr)), n.punkt((x, yo - tiefe, zr))
            links = list(ring[:o1 + 1]) + [k1, kk]
            rechts = [kk, k2] + list(ring[o2:])
            for teil in (links, rechts):
                _flaeche_nach(n, tuple(teil), mat, (1.0, 0.0, 0.0))
            _flaeche_nach(n, (k1, k3, kk), mat, (1.0, 0.0, 0.0), farbe=_grau(0.3))
            _flaeche_nach(n, (kk, k3, k2), mat, (1.0, 0.0, 0.0), farbe=_grau(0.3))
            _flaeche_nach(n, (ring[-1], ring[0], kk), mat, (1.0, 0.0, 0.0))
        else:
            _flaeche_nach(n, tuple(ring), mat, (float(seite), 0.0, 0.0))


def schwelle(art="beton", detail="mittel", seed=0, nummer=0, laenge=2.6, breite=0.25, hoehe=0.16, unten=-0.34,
             schienen=(-0.836, 0.836), platten="mittel", material=None, platten_material="Rust", varianten=True,
             farben=True, stirnseiten=False, schultern=False, verwittert=0.0):
    """Eine Schwelle im eigenen Rahmen (Mitte x = z = 0, Höhen absolut zur SO). ``schienen``: u der Halteplatten.
    ``stirnseiten``: auch die Fassung „einfach“ bekommt geschlossene Kopfenden (+4 Dreiecke; ohne sie sieht man
    schräg von außen in die Schwelle hinein).
    ``schultern`` (nur Beton): gegossene Schultern beidseits jeder Halteplatte als Keil (Kante zur Platte 4,5 cm hoch,
    nach außen auslaufend) – ``"voll"``/True mit Stirndreiecken (6 Dreiecke je Schulter), ``"einfach"`` ohne (4).
    Standard False = wie bisher.
    Varianten über (seed, nummer): Beton mit Abplatzung an einer Oberkante und Druckstellen, Holz mit Stirnrissen,
    abgesunkenen Enden und Druckstellen; dazu kleine Lageabweichung (in ``schwelle_lage``).
    ``verwittert`` > 0 (nur Holz): alter, benutzter Balken (``_holz_alt_koerper``: gerundete, abgenutzte Kanten,
    Krümmung, ausgefranste Enden, Stirnriss; Endholz dunkler) mit Schraubenköpfen als flache Kuppen (auch bei Platten
    „mittel“); Standard 0 = wie bisher."""
    if art not in SCHWELLEN_ARTEN:
        raise ValueError(f"schwelle: art {SCHWELLEN_ARTEN}")
    if detail not in DETAILS:
        raise ValueError(f"schwelle: detail {DETAILS}")
    mat = material or ("Concrete" if art == "beton" else "Wood")
    r = _rng(seed, nummer, 1)
    n = GNetz("Schwelle")
    L2, B2 = laenge / 2, breite / 2
    yo = unten + hoehe
    ton = (0.86 if art == "beton" else 0.95) - (r.uniform(0.0, 0.14) if varianten else 0.0)
    oel = r.uniform(0.7, 0.85)

    def farbe_fn(p):
        f = ton
        f *= _lerp(0.62, 1.0, _glatt(unten, yo - 0.02, p[1]))          # unten im Schotter dunkler
        if p[1] > yo - 0.03:
            if abs(p[0]) < 0.55:                                          # Tropfspur zwischen den Schienen
                f *= oel
            if abs(p[0]) > 1.05:                                          # Schotterstaub an den Köpfen
                f *= 0.86
            if varianten:
                for u in schienen:                                        # Druckstellen an den Auflagern
                    if abs(p[0] - u) < 0.25:
                        f *= 0.82
        return _grau(f)

    alt = art == "holz" and verwittert and verwittert > 0
    if alt:
        _holz_alt_koerper(n, r, detail, laenge, breite, unten, yo, mat, stirnseiten)
    elif detail == "einfach":
        q = [n.punkt(p) for p in ((-L2, unten, B2), (L2, unten, B2), (L2, yo, B2), (-L2, yo, B2),
                                   (-L2, unten, -B2), (L2, unten, -B2), (L2, yo, -B2), (-L2, yo, -B2))]
        n.flaeche((q[0], q[1], q[2], q[3]), mat)
        n.flaeche((q[3], q[2], q[6], q[7]), mat)
        n.flaeche((q[5], q[4], q[7], q[6]), mat)
        if stirnseiten:
            n.flaeche((q[1], q[5], q[6], q[2]), mat)
            n.flaeche((q[4], q[0], q[3], q[7]), mat)
    elif detail == "mittel":
        _quader(n, (-L2, unten, -B2), (L2, yo, B2), mat)
        if varianten and art == "beton" and r.random() < 0.45:
            # Abplatzung: eine obere Ecke gebrochen (Punkt nach innen und unten)
            ecke = r.choice([(sx, sz) for sx in (-1, 1) for sz in (-1, 1)])
            for i, v in enumerate(n.verts):
                if abs(v[1] - yo) < 1e-9 and v[0] * ecke[0] > 0 and v[2] * ecke[1] > 0:
                    n.verts[i] = (v[0] - ecke[0] * r.uniform(0.02, 0.05), v[1] - r.uniform(0.015, 0.035),
                                  v[2] - ecke[1] * r.uniform(0.01, 0.03))
        if varianten and art == "holz":
            senk = r.uniform(0.0, 0.012)
            n.verts = [(v[0], v[1] - senk * (abs(v[0]) / L2) ** 2 if v[1] > unten + 1e-9 else v[1], v[2])
                       for v in n.verts]
    else:  # voll
        fase = 0.02
        quer = [(-B2, unten), (-B2, yo - fase), (-B2 + fase, yo), (B2 - fase, yo), (B2, yo - fase), (B2, unten)]
        if art == "beton":
            xs = [-L2, -0.62, -0.5, 0.5, 0.62, L2]
            tief = [0.0, 0.0, 0.025, 0.025, 0.0, 0.0]          # vertiefte Mitte
        else:
            xs = [-L2, L2]
            tief = [0.0, 0.0]
        ringe = []
        for x, t in zip(xs, tief):
            ringe.append([(x, y - (t if y > unten + 1e-9 else 0.0), z) for z, y in quer])
        # Profil liegt in (z, y); Ringe laufen in +x: Kanten von -z über oben nach +z
        ids = [[n.punkt(p) for p in rr] for rr in ringe]
        for i in range(len(ids) - 1):
            for j in range(len(quer) - 1):
                n.flaeche((ids[i][j + 1], ids[i + 1][j + 1], ids[i + 1][j], ids[i][j]), mat)
        if art == "holz" and varianten:
            # Stirnriss: Kerbe von oben in die Stirnseite (ohne Splitter)
            for seite, ring in ((-1, ids[0]), (1, ids[-1])):
                x = seite * L2
                zr = r.uniform(-0.05, 0.05)
                tiefe = r.uniform(0.05, 0.08)
                k1 = n.punkt((x, yo, zr - 0.006))
                k2 = n.punkt((x, yo, zr + 0.006))
                k3 = n.punkt((x - seite * 0.03, yo - tiefe, zr))
                kk = n.punkt((x, yo - tiefe, zr))
                # Stirnfläche als zwei Hälften um die Kerbe
                links = [ring[0], ring[1], ring[2], k1, kk]
                rechts = [kk, k2, ring[3], ring[4], ring[5]]
                for teil in (links, rechts):
                    n.flaeche(tuple(teil) if seite > 0 else tuple(reversed(teil)), mat)
                n.flaeche((k1, k3, kk) if seite > 0 else (kk, k3, k1), mat, farbe=_grau(0.35))
                n.flaeche((kk, k3, k2) if seite > 0 else (k2, k3, kk), mat, farbe=_grau(0.35))
                n.flaeche((ring[5], ring[0], kk) if seite > 0 else (kk, ring[0], ring[5]), mat)
        else:
            n.flaeche(tuple(ids[0]), mat)
            n.flaeche(tuple(reversed(ids[-1])), mat)
        if varianten and art == "beton" and r.random() < 0.45:
            ecke = r.choice([-1, 1])
            for i, v in enumerate(n.verts):
                if abs(abs(v[0]) - L2) < 1e-9 and v[0] * ecke > 0 and v[1] > yo - fase - 1e-9 and v[2] > 0:
                    n.verts[i] = (v[0] - ecke * 0.03, v[1] - 0.02, v[2])
    if farben:
        n.faerben(farbe_fn)
        if alt:
            # Endholz und abgenutzte Enden dunkler (saugt Teeröl und Schmutz)
            n.faerben(lambda p: _grau(_lerp(1.0, 0.72, _glatt(L2 - 0.12, L2, abs(p[0])))))
    if platten and platten != "keine":
        for u in schienen:
            _platte(n, u, yo, platten_material, detail=platten, schrauben=(art == "holz" and not alt))
            if alt and platten in ("voll", "mittel"):
                y1 = yo + 0.022
                for sx in (u - 0.17 + 0.045, u + 0.17 - 0.045):
                    _schraube_kuppe(n, sx, 0.0, y1 - 0.004, y1 + 0.018, platten_material)
    if schultern and art == "beton":
        for u in schienen:
            for seite in (-1.0, 1.0):
                _schulter(n, u + seite * 0.17, seite, yo, mat, mit_stirn=(schultern != "einfach"))
    # UV: Schwellenkörper in Kacheln zu 3 m mit u quer fest (u = x/3 + 0,5, die ganze Schwelle in einer Kachel,
    # damit Rostfahnen der Detailtextur genau unter den Platten liegen), v je Schwelle versetzt (keine sichtbare
    # Wiederholung); übrige Teile (Platten, Schrauben) in Metern
    ruv = _rng(seed, nummer, 3)
    n.uv_box(SCHWELLE_UV_KACHEL, (0.5, ruv.random()), material=mat)
    return n.uv_box(1.0, (ruv.random(), ruv.random()))


def _flaeche_nach(netz, idx, material, soll, farbe=None):
    """Fläche anlegen und so drehen, dass ihre Normale in Richtung ``soll`` zeigt."""
    p = [netz.verts[i] for i in idx]
    a, b, c = p[0], p[1], p[2]
    nrm = ((b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
           (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
           (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
    if sum(x * y for x, y in zip(nrm, soll)) < 0:
        idx = tuple(reversed(idx))
    netz.flaeche(idx, material, farbe=farbe)


def _schulter(netz, x_innen, seite, yo, material, hoehe=0.05, breite=0.07, tiefe=0.16, mit_stirn=True):
    """Gegossene Schulter einer Spannbetonschwelle: Keil neben der Halteplatte (``seite`` −1 links, +1 rechts der
    Platte), senkrechte Fläche zur Platte, Schräge nach außen; Unterkante 1 cm im Beton (die vertiefte Mitte fällt
    dort leicht ab, kein Spalt)."""
    x_aussen = x_innen + seite * breite
    y0, y1 = yo - 0.01, yo + hoehe
    zh = tiefe / 2
    A0, B0, C0 = (netz.punkt((x_innen, y0, -zh)), netz.punkt((x_innen, y1, -zh)), netz.punkt((x_aussen, y0, -zh)))
    A1, B1, C1 = (netz.punkt((x_innen, y0, zh)), netz.punkt((x_innen, y1, zh)), netz.punkt((x_aussen, y0, zh)))
    _flaeche_nach(netz, (A0, B0, B1, A1), material, (-seite, 0.0, 0.0))
    _flaeche_nach(netz, (B0, C0, C1, B1), material, (seite * hoehe, breite, 0.0))
    if mit_stirn:
        _flaeche_nach(netz, (A0, C0, B0), material, (0.0, 0.0, -1.0))
        _flaeche_nach(netz, (A1, B1, C1), material, (0.0, 0.0, 1.0))


def schwelle_lage(seed, nummer, varianten=True):
    """Kleine Lageabweichung je Schwelle: (versatz_laengs, versatz_quer, drehung_rad, senkung)."""
    if not varianten:
        return 0.0, 0.0, 0.0, 0.0
    r = _rng(seed, nummer, 2)
    return r.uniform(-0.012, 0.012), r.uniform(-0.01, 0.01), math.radians(r.uniform(-0.6, 0.6)), r.uniform(0, 0.006)


def verlegen(teil, weg, s, z_anfang=None, lage=(0.0, 0.0, 0.0, 0.0)):
    """Teil im eigenen Rahmen (x quer, z längs zur Mitte) bei Weglänge s auf den Weg legen."""
    dl, dq, dr, senk = lage
    za = weg.laenge / 2 if z_anfang is None else z_anfang
    c, si = math.cos(dr), math.sin(dr)
    fn = weg.abbildung(za)
    t = teil.kopie()

    def f(p):
        x = p[0] * c - p[2] * si + dq
        z = p[0] * si + p[2] * c
        return fn((x, p[1] - senk, za - s + z + dl))
    return t.abbilden(f)


def schwellen(weg, art="beton", detail="mittel", platten="mittel", seed=0, teilung=TEILUNG, erste=None,
              varianten=True, material=None, platten_material="Rust", farben=True, spur_mitte=0.836, senken=True,
              stirnseiten=False):
    """Alle Schwellen eines Weges im Raster (Mitten bei erste + i·teilung). ``senken=False``: keine Senkung der
    Lagevariante (Unterkante genau auf ``schwelle_unten``, z. B. für stapelbare Joche). ``stirnseiten`` siehe
    ``schwelle``."""
    n = GNetz("Schwellen")
    for i, s in enumerate(schwellen_lagen(weg.laenge, teilung, erste)):
        t = schwelle(art, detail, seed, i, schienen=(-spur_mitte, spur_mitte), platten=platten, material=material,
                     platten_material=platten_material, varianten=varianten, farben=farben, stirnseiten=stirnseiten)
        lage = schwelle_lage(seed, i, varianten)
        if not senken:
            lage = (lage[0], lage[1], lage[2], 0.0)
        n.anhaengen(verlegen(t, weg, s, lage=lage))
    return n


# ----------------------------------------------------------------------------
# Schotterbett
# ----------------------------------------------------------------------------
def _profil_einfuegen(profil, zusatz):
    """Zusätzliche Punkte (u) auf der Oberseite einfügen; der Querschnitt bleibt gleich (Punkte liegen auf den
    Kanten)."""
    pts = list(profil)
    for u in sorted(zusatz):
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            if a[0] < u < b[0] and min(a[1], b[1]) > -0.5:
                t = (u - a[0]) / (b[0] - a[0])
                pts.insert(i + 1, (u, a[1] + t * (b[1] - a[1])))
                break
    return pts


def _profil_hoehe(profil, u):
    for i in range(len(profil) - 1):
        a, b = profil[i], profil[i + 1]
        if a[0] - 1e-9 <= u <= b[0] + 1e-9:
            t = 0.0 if b[0] == a[0] else (u - a[0]) / (b[0] - a[0])
            return a[1] + t * (b[1] - a[1])
    return -math.inf


def schotter_farbe(s, u, v, laenge, variante="sauber", seed=0, spur=0.836, oel=1.0, moos=1.0):
    """Vertexfarbe (Multiplikator) des Schotters an (s, u, v). Gemeinsamer Teil für beide Varianten: Ölstreifen in
    Gleismitte, hellere verdichtete Schulter, erdiger Fuß. Bewachsen: Erde und Moosinseln nur außerhalb der Schienen
    (|u| > spur + 0.3), zu den Modulenden hin ausgeblendet (nahtlos zu „sauber“). ``oel``: Stärke des Ölstreifens
    (0, wenn eine Detailtextur den Ölstreifen trägt – sonst wirkt er doppelt). ``moos`` (bewachsen): Stärke des
    Bewuchses (1 = bisher; größer = mehr Fläche und satteres Grün, z. B. über einer grauen Detailtextur)."""
    au = abs(u)
    f = 0.86 + 0.04 * _periodisch(s, laenge, seed + 5)
    oel_anteil = oel * (1.0 - _glatt(0.15, 0.5, au)) * (0.55 + 0.1 * _periodisch(s, laenge, seed + 9))
    f *= 1.0 - 0.45 * oel_anteil
    schulter = math.exp(-((au - 1.7) / 0.25) ** 2)
    f = _lerp(f, 1.0, 0.8 * schulter)
    fuss = _glatt(-0.5, -0.74, v)
    rgb = [f * _lerp(1.0, 0.78, fuss), f * _lerp(1.0, 0.74, fuss), f * _lerp(1.0, 0.7, fuss)]
    if variante == "bewachsen":
        fenster = math.sin(math.pi * min(1.0, max(0.0, s / laenge))) ** 0.6
        aussen = _glatt(spur + 0.25, spur + 0.6, au)
        staerke = float(moos)
        moos = max(0.0, _periodisch(s + 3.1 * u, laenge, seed + 13, terme=4) + 0.25 * (staerke - 1.0)) * 1.6 * staerke
        moos = min(1.0, moos) * aussen * fenster
        erde = 0.25 * fenster
        rgb = [c * (1.0 - erde * k) for c, k in zip(rgb, (0.35, 0.4, 0.45))]
        rgb = [c * _lerp(1.0, m ** staerke, moos) for c, m in zip(rgb, (0.72, 1.0, 0.55))]
    return tuple(min(1.0, max(0.0, c)) for c in rgb)


def _wellen(s, u, seed, kanal, wellen=(2.3, 3.9, 6.7)):
    """Glatte, nicht periodische Schwankung etwa −1..1 längs s (drei Wellen mit zufälliger Phase), quer über u
    entkoppelt (andere Phase je Querlage, stetig in u)."""
    r = _rng(seed, 401, kanal)
    w = summe = 0.0
    for k, lam in enumerate(wellen):
        a = 1.0 / math.sqrt(k + 1)
        w += a * math.sin(2 * math.pi * s / lam + r.uniform(0, 2 * math.pi) + r.uniform(-2.2, 2.2) * u)
        summe += a
    return w / summe


def schotter_fenster(s, laenge, rand=SCHOTTER_RAND_M):
    """0 an den Modulenden, 1 im Inneren (Rauschen läuft zum Stoß hin aus: dort gilt genau das Grundprofil)."""
    r = min(rand, laenge / 3.0)
    return _glatt(0.0, r, s) * _glatt(0.0, r, laenge - s)


def schotter_ring(s, laenge, profil, seed=0, rauschen=1.0):
    """Querschnitt [(u, v)] des organischen Bettes bei Weglänge s: das Profil mit Höhenrauschen (Krone ±1,2 cm nur
    nach unten, Schulter ±4,5 cm, Böschung ±7 cm und ±9 cm quer), ausgefranstem Rand an der Geländelinie (Punkt bei
    v ≈ −0,63: −16 … +8 cm quer, ±2 cm hoch) und leicht nach innen versetztem Fuß. Hülle bleibt: |u| ≤ 2,6,
    v ≤ −0,23, Fuß auf −0,74. Zu den Modulenden (``schotter_fenster``) genau das Profil."""
    f = schotter_fenster(s, laenge) * float(rauschen)
    if f <= 0.0:
        return [(float(u), float(v)) for u, v in profil]
    out = []
    for u, v in profil:
        au, sg = abs(u), (1.0 if u >= 0 else -1.0)
        du = dv = 0.0
        if v <= -0.70:                                          # Fuß unter dem Gelände: nur nach innen
            du = -sg * 0.025 * (1.0 + _wellen(s, u, seed, 1))
        elif v <= -0.58:                                        # Geländelinie: ausgefranster Rand
            du = sg * (0.12 * _wellen(s, u, seed, 2) - 0.04)
            dv = 0.02 * _wellen(s, u, seed, 5)
        else:
            amp = 0.012 if au < 1.3 else (0.045 if au < 1.9 else 0.07)
            dv = amp * _wellen(s, u, seed, 3)
            if au >= 1.9:
                du = sg * 0.09 * _wellen(s, u, seed, 4)
        nu = u + du * f
        nv = min(v + dv * f, SCHOTTER_PROFIL_RUND[5][1])
        out.append((max(-2.6, min(2.6, nu)), nv))
    # Reihenfolge quer erhalten (kein Überhang): jeder Punkt außen mindestens 1 cm weiter als sein innerer Nachbar
    mitte = min(range(len(out)), key=lambda i: abs(profil[i][0]))
    for i in range(mitte + 1, len(out)):
        if out[i][0] < out[i - 1][0] + 0.01:
            out[i] = (min(2.6, out[i - 1][0] + 0.01), out[i][1])
    for i in range(mitte - 1, -1, -1):
        if out[i][0] > out[i + 1][0] - 0.01:
            out[i] = (max(-2.6, out[i + 1][0] - 0.01), out[i][1])
    return out


def _schotter_profil(profil, form):
    if form not in SCHOTTER_FORMEN:
        raise ValueError(f"schotterbett: form {SCHOTTER_FORMEN}")
    if profil:
        return [tuple(p) for p in profil]
    return list(SCHOTTER_PROFIL_RUND if form == "organisch" else SCHOTTER_PROFIL)


def netz_hoehe(netz, material=None):
    """Höhe der höchsten Fläche eines Netzes senkrecht über/unter (x, z) (−inf außerhalb); für Teile, die auf dem
    (organischen) Schotter stehen sollen. Genau wie das gebaute Netz (Dreiecke als Fächer je Fläche)."""
    import numpy as np
    tr = []
    for idx, m, _ in netz.faces:
        if material is not None and m not in (material if isinstance(material, (tuple, list, set)) else (material,)):
            continue
        for k in range(1, len(idx) - 1):
            tr.append((netz.verts[idx[0]], netz.verts[idx[k]], netz.verts[idx[k + 1]]))
    t = np.asarray(tr, dtype=np.float64).reshape(-1, 3, 3)
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    d = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
    ok = np.abs(d) > 1e-12
    d = np.where(ok, d, 1.0)
    lo = np.minimum(np.minimum(a, b), c)
    hi = np.maximum(np.maximum(a, b), c)

    def h(x, z):
        sel = ok & (lo[:, 0] <= x + 1e-9) & (hi[:, 0] >= x - 1e-9) & (lo[:, 2] <= z + 1e-9) & (hi[:, 2] >= z - 1e-9)
        if not sel.any():
            return -math.inf
        aa, bb, cc, dd = a[sel], b[sel], c[sel], d[sel]
        l1 = ((bb[:, 2] - cc[:, 2]) * (x - cc[:, 0]) + (cc[:, 0] - bb[:, 0]) * (z - cc[:, 2])) / dd
        l2 = ((cc[:, 2] - aa[:, 2]) * (x - cc[:, 0]) + (aa[:, 0] - cc[:, 0]) * (z - cc[:, 2])) / dd
        l3 = 1 - l1 - l2
        drin = (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
        if not drin.any():
            return -math.inf
        return float((l1 * aa[:, 1] + l2 * bb[:, 1] + l3 * cc[:, 1])[drin].max())
    return h


def schotterbett(weg, stuetz=2.5, profil=None, zusatz=(-1.15, -0.5, 0.5, 1.15), variante="sauber",
                 material=None, seed=0, uv_kachel=5.0, farben=True, stationen=None, oel=1.0, moos=1.0,
                 form="organisch", rauschen=1.0):
    """Schotterbett entlang ``weg`` (offene Schale ohne Boden und Stirnseiten wie im Bestand). Querschnitt nach
    ``profil`` (Standard je ``form``: ``organisch`` = ``SCHOTTER_PROFIL_RUND`` mit ``schotter_ring``-Rauschen je
    Station, ``eckig`` = ``SCHOTTER_PROFIL`` wie bis 25.12.); ``zusatz`` fügt Punkte auf der Oberseite ein (für
    Ölstreifen und Moos, Querschnitt unverändert). ``rauschen``: Stärke der Unregelmäßigkeit (0 = glatt). An den
    Modulenden liegt immer das Grundprofil (Stöße bündig). UV planar x/5, z/5. ``oel``: Stärke des Ölstreifens in
    der Vertexfarbe (siehe ``schotter_farbe``)."""
    if variante not in ("sauber", "bewachsen"):
        raise ValueError("schotterbett: variante sauber | bewachsen")
    profil = _profil_einfuegen(_schotter_profil(profil, form), zusatz or ())
    mit_rauschen = form == "organisch" and rauschen
    mat = material or ("Ballast" if variante == "sauber" else "BallastBewachsen")
    st = sorted(stationen) if stationen else _stationen(weg.laenge, stuetz)
    n = GNetz("Schotter")
    quer = [schotter_ring(s, weg.laenge, profil, seed, rauschen) if mit_rauschen else profil for s in st]
    ringe = [[weg.punkt(s, u, v) for u, v in q] for s, q in zip(st, quer)]
    ids = [[n.punkt(p) for p in r] for r in ringe]
    for i in range(len(ringe) - 1):
        for j in range(len(profil) - 1):
            idx = (ids[i][j], ids[i][j + 1], ids[i + 1][j + 1], ids[i + 1][j])
            fa = None
            if farben:
                fa = [schotter_farbe(st[a], quer[a][b][0], quer[a][b][1], weg.laenge, variante, seed, oel=oel,
                                     moos=moos)
                      for a, b in ((i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j))]
            n.flaeche(idx, mat, farbe=fa)
    return n.uv_planar(uv_kachel)


def schotter_zweig(ast, basis_hoehe, stuetz=2.5, profil=None, zusatz=(-1.15, -0.5, 0.5, 1.15), material="Ballast",
                   variante="sauber", seed=0, uv_kachel=5.0, von_rechts=False, toleranz=0.02, tauchen=0.04,
                   farben=True, stationen=None, oel=1.0, form="organisch", rauschen=1.0):
    """Schotter eines abzweigenden Gleises, verschnitten mit dem vorhandenen Bett: ``basis_hoehe(x, z)`` = Höhe des
    Bettes (−inf außerhalb; am genauesten ``netz_hoehe(bett)``). Jeder Querschnitt behält alle Profilpunkte (gleiche
    Topologie, keine Löcher); Punkte, die nicht mindestens ``toleranz`` über dem Bett liegen, werden ``tauchen`` m
    unter das Bett gedrückt. Flächen, deren Ecken alle untergetaucht sind, entfallen (Dreiecksbudget). ``von_rechts``
    ist ohne Wirkung (früher Schnittrichtung; bleibt für Aufrufer erhalten). ``oel``, ``form`` und ``rauschen`` wie
    bei ``schotterbett`` (eigenes Rauschen längs des Zweigs, an seinen Enden das Grundprofil)."""
    prof = _profil_einfuegen(_schotter_profil(profil, form), zusatz or ())
    mit_rauschen = form == "organisch" and rauschen
    st = sorted(stationen) if stationen else _stationen(ast.laenge, stuetz)
    n = GNetz("Schotter_Zweig")
    ringe = []
    quer = []
    for s in st:
        ring = []
        q = schotter_ring(s, ast.laenge, prof, seed + 7, rauschen) if mit_rauschen else prof
        quer.append(q)
        for u, v in q:
            p = ast.punkt(s, u, v)
            hb = basis_hoehe(p[0], p[2])
            if v - hb > toleranz:
                ring.append(((p[0], p[1], p[2]), False))
            else:
                # am Abzweiganfang (s = 0) deckungsgleich mit dem Bett, damit der Stoß bündig bleibt
                ring.append(((p[0], hb - tauchen * min(1.0, s / 1.0), p[2]), True))
        ringe.append(ring)
    ids = [[None] * len(prof) for _ in st]
    for i in range(len(st) - 1):
        for j in range(len(prof) - 1):
            ecken = [(i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)]      # Umlauf wie schotterbett
            if all(ringe[a][b][1] for a, b in ecken):
                continue
            idx = []
            for a, b in ecken:
                if ids[a][b] is None:
                    ids[a][b] = n.punkt(ringe[a][b][0])
                idx.append(ids[a][b])
            fa = None
            if farben:
                fa = [schotter_farbe(st[a], quer[a][b][0], quer[a][b][1], ast.laenge, variante, seed, oel=oel)
                      for a, b in ecken]
            n.flaeche(idx, material, farbe=fa)
    return n.uv_planar(uv_kachel)


# ----------------------------------------------------------------------------
# Gleis-Modul und Gleisjoch
# ----------------------------------------------------------------------------
GLEIS_DETAIL = {
    #             Schwelle  Platten   Schienenprofil  Schotter-Zusatz
    "voll":     ("mittel", "mittel", "voll", (-1.15, -0.5, 0.5, 1.15)),
    "mittel":   ("mittel", "keine", "voll", (-0.5, 0.5)),
    "einfach":  ("einfach", "keine", "fern", ()),
}


GLEIS_SCHOTTER_ORGANISCH = {
    # Detail: (Profil, Zusatzpunkte) des organischen Betts – Dreiecke wie beim eckigen Bett etwa gleich
    "voll": (SCHOTTER_PROFIL_RUND, ()),
    "mittel": (SCHOTTER_PROFIL_RUND, ()),
    "einfach": (SCHOTTER_PROFIL_RUND_FERN, ()),
}


def gleis(laenge=25.0, radius=0.0, seite="links", schwelle_art="beton", detail="voll", schotter=True,
          schotter_variante="sauber", seed=0, stuetz=2.5, teilung=TEILUNG, erste=None, varianten=True,
          farben=True, kappen=False, spur_mitte=0.836, schotter_oel=1.0, schotter_form="organisch",
          schotter_rauschen=1.0):
    """Gleis-Modul: {"Schienen", "Schwellen", "Schotter"} (GNetz in Modellkoordinaten) und Info.
    Ein Bogen (radius > 0) ist das gerade Modul, gebogen wie im Kurvenbauer (Start bei A, Richtung −Z).
    ``schotter_oel``: Ölstreifen in der Vertexfarbe des Schotters (0, wenn ``oberflaeche`` ihn als Textur malt).
    ``schotter_form``: organisch (Standard, siehe ``schotterbett``) | eckig (Bett bis 25.12.)."""
    if detail not in GLEIS_DETAIL:
        raise ValueError(f"gleis: detail {tuple(GLEIS_DETAIL)}")
    if radius and radius < NORM["radius_min"] - 1e-9:
        raise ValueError(f"gleis: Radius mindestens {NORM['radius_min']} m")
    sd, pd, rp, zus = GLEIS_DETAIL[detail]
    weg = Weg(laenge, radius, seite)
    profil = SCHIENE_PROFIL if rp == "voll" else SCHIENE_PROFIL_FERN
    sch = GNetz("Schienen")
    for u in (-spur_mitte, spur_mitte):
        sch.anhaengen(schiene(laenge, u, stuetz=stuetz, profil=profil, kappen=kappen, weg=weg, farben=farben))
    sw = schwellen(weg, schwelle_art, sd, pd, seed, teilung, erste, varianten, farben=farben, spur_mitte=spur_mitte,
                   stirnseiten=True)
    teile = {"Schienen": sch, "Schwellen": sw}
    if schotter:
        prof = None
        if schotter_form == "organisch":
            prof, zus = GLEIS_SCHOTTER_ORGANISCH[detail]
        teile["Schotter"] = schotterbett(weg, stuetz, profil=prof, zusatz=zus, variante=schotter_variante, seed=seed,
                                         farben=farben, oel=schotter_oel, form=schotter_form,
                                         rauschen=schotter_rauschen)
    x, z, th = weg.ende()
    info = {"laenge_m": laenge, "radius_m": radius or None, "schwellen": len(schwellen_lagen(laenge, teilung, erste)),
            "anschluesse": {"Anschluss_A": {"translation": [0.0, 0.0, round(laenge / 2, 6)]},
                            "Anschluss_B": {"translation": [round(x, 6), 0.0, round(z, 6)],
                                            **({"rotation": [round(c, 9) for c in marker_drehung(th)]}
                                               if abs(th) > 1e-12 else {})}},
            "dreiecke": {k: v.dreiecke() for k, v in teile.items()}}
    info["dreiecke"]["gesamt"] = sum(info["dreiecke"].values())
    return teile, info


def gleisjoch(laenge=12.5, schwelle_art="beton", detail="voll", seed=0, teilung=TEILUNG, versatz=0.0,
              laschen=True, farben=True, kappen=True, spur_mitte=0.836, stuetz=2.5, profil=None):
    """Verlegbares Gleisjoch: Schienen und Schwellen ohne Schotter, ein genauer Abschnitt des Streckengleises.
    Ursprung SO in Jochmitte, Enden bei z = ±laenge/2. Das Schwellenraster ist das des Streckengleises
    (erste Mitte bei Teilung/2 ab dem Jochende); ``versatz`` verschiebt das Raster (z. B. Joch ab Modulmitte).
    Symmetrisch, wenn laenge ein Vielfaches der Teilung ist (12,5 m = 19 Schwellen = halbes Modul).
    Das Joch ist 0,34 m hoch (Schwellenunterkante bis SO) und lässt sich genau in dieser Teilung stapeln.
    Sparfassung für Fahrzeuge mit vielen Jochen (z. B. Ladung eines Bauzugs): ``stuetz`` = Abstand der
    Schienen-Stützpunkte (ein gerades Joch braucht keine, ``stuetz=laenge`` = ein Abschnitt je Schiene),
    ``profil`` = ``"voll"`` | ``"fern"`` erzwingt das Schienenprofil unabhängig von ``detail``."""
    sd, pd, rp, _ = GLEIS_DETAIL[detail]
    if profil is not None:
        if profil not in ("voll", "fern"):
            raise ValueError("gleisjoch: profil voll | fern")
        rp = profil
    weg = Weg(laenge)
    profil = SCHIENE_PROFIL if rp == "voll" else SCHIENE_PROFIL_FERN
    sch = GNetz("Schienen")
    for u in (-spur_mitte, spur_mitte):
        sch.anhaengen(schiene(laenge, u, stuetz=stuetz, profil=profil, kappen=kappen, weg=weg, farben=farben))
    erste = teilung / 2 + (versatz % teilung)
    # ohne Senkung: Schwellenunterkante genau 0,34 m unter SO, sonst sitzt ein Joch im Stapel im Joch darunter
    sw = schwellen(weg, schwelle_art, sd, pd, seed, teilung, erste, True, farben=farben, spur_mitte=spur_mitte,
                   senken=False)
    if laschen:
        # Laschen am Stoß (je Schienenende innen und außen eine Flachstahl-Lasche), ragen nicht über das Joch hinaus
        for u in (-spur_mitte, spur_mitte):
            for ende in (1, -1):
                z1 = ende * laenge / 2
                z0 = z1 - ende * 0.45
                for seite in (-1, 1):
                    x0 = u + seite * 0.012
                    x1 = u + seite * 0.03
                    mn = (min(x0, x1), -0.14, min(z0, z1))
                    mx = (max(x0, x1), -0.06, max(z0, z1))
                    _quader(sch, mn, mx, "Rust")
    lagen = schwellen_lagen(laenge, teilung, erste)
    info = {"laenge_m": laenge, "schwellen": len(lagen), "erste_mitte_m": round(lagen[0], 6),
            "letzte_mitte_m": round(lagen[-1], 6),
            "symmetrisch": abs(lagen[0] - (laenge - lagen[-1])) < 1e-6,
            "hoehe_m": round(-NORM["schwelle_unten"], 4), "stapel_teilung_m": round(-NORM["schwelle_unten"], 4),
            "anschluesse": {"Anschluss_A": {"translation": [0.0, 0.0, laenge / 2]},
                            "Anschluss_B": {"translation": [0.0, 0.0, -laenge / 2]}},
            "dreiecke": {"Schienen": sch.dreiecke(), "Schwellen": sw.dreiecke()}}
    info["dreiecke"]["gesamt"] = sch.dreiecke() + sw.dreiecke()
    return {"Schienen": sch, "Schwellen": sw}, info


def joch_vorschlag(laenge_joch=12.5, wagen_kasten=16.0, kupplung=17.0, teilung=TEILUNG, modul=25.0):
    """Rechnung zum Bauzug: passt das Joch symmetrisch auf den Wagen, wie viele Joche ergeben ein Modul, wo liegt das
    abgesetzte Joch vor der Kupplung."""
    n_schw = laenge_joch / teilung
    return {
        "joch_m": laenge_joch,
        "schwellen_je_joch": round(n_schw, 6),
        "raster_passt": abs(n_schw - round(n_schw)) < 1e-6,
        "joche_je_modul": round(modul / laenge_joch, 6),
        "ueberstand_je_ende_m": round((wagen_kasten - laenge_joch) / 2, 4),
        "abgesetzt_mitte_z": round(-(kupplung / 2 + laenge_joch / 2), 4),
    }


# ----------------------------------------------------------------------------
# Weiche
# ----------------------------------------------------------------------------
def _schnitt(weg1, u1, weg2, u2, s_von, s_bis):
    """Weglänge s1 auf weg1 (Strang u1), an der der Strang u2 von weg2 gekreuzt wird; dazu s2."""
    def d(s):
        x, _, z = weg1.punkt(s, u1)
        s2, uu = weg2.projektion(x, z)
        return uu - u2, s2
    a, b = s_von, s_bis
    da, _ = d(a)
    db, _ = d(b)
    if da * db > 0:
        return None
    for _ in range(80):
        m = (a + b) / 2
        dm, _ = d(m)
        if da * dm <= 0:
            b = m
        else:
            a, da = m, dm
    s1 = (a + b) / 2
    return s1, d(s1)[1]


def _richtung_xz(weg, s):
    th = weg.lage(s)[2]
    return (-math.sin(th), -math.cos(th))


def _zunge(netz, punkte, breiten, y_oben=0.0, material="SteelWorn", fuss_material="Rust"):
    """Weichenzunge entlang Mittelpunkten [(x, z)] mit Kopfbreite je Punkt (Spitze schmal). Profil: Kopf, Steg,
    schmaler Fuß; Spitze und Wurzel geschlossen."""
    ringe = []
    for i, (x, z) in enumerate(punkte):
        if i == 0:
            dx, dz = punkte[1][0] - x, punkte[1][1] - z
        elif i == len(punkte) - 1:
            dx, dz = x - punkte[i - 1][0], z - punkte[i - 1][1]
        else:
            dx, dz = punkte[i + 1][0] - punkte[i - 1][0], punkte[i + 1][1] - punkte[i - 1][1]
        ln = math.hypot(dx, dz)
        rx, rz = -dz / ln, dx / ln          # rechts der Laufrichtung
        # Laufrichtung meist −Z: rechts = +X
        if (dz < 0 and rx < 0) or (dz > 0 and rx > 0):
            rx, rz = -rx, -rz
        b = breiten[i]
        h_kopf = 0.044
        prof = [(-0.05 * min(1, b / 0.072 + 0.3), -0.18), (0.05 * min(1, b / 0.072 + 0.3), -0.18),
                (0.011, -0.15), (0.011, -0.058), (b / 2, -h_kopf), (b / 2, y_oben), (-b / 2, y_oben),
                (-b / 2, -h_kopf), (-0.011, -0.058), (-0.011, -0.15)]
        ringe.append([(x + rx * u, v, z + rz * u) for u, v in prof])
    mats = [None, fuss_material, fuss_material, fuss_material, fuss_material, material, fuss_material,
            fuss_material, fuss_material, fuss_material]
    z = GNetz("Zunge")
    _ring_zug(z, ringe, mats, deckel=(True, True), deckel_material=fuss_material, farben=_schiene_farbe)
    netz.anhaengen(_nach_aussen(z))


def _antrieb(netz, seite, z_spitze, x_signal, z_signal, y_mast_oben, schotter_hoehe_fn, x_innen=2.15, mast_dz=0.0):
    """Weichenantrieb (Gehäuse auf verlängerten Schwellen), Stellstange zur Zunge, Mast des Weichensignals.
    ``x_innen``: Innenkante des Gehäuses (|x|), ``mast_dz``: Versatz des Mastes in z gegenüber dem Signal."""
    sx = 1.0 if seite > 0 else -1.0
    dx = x_innen - 2.15
    xa, xb = sx * x_innen, sx * (2.78 + dx)
    za, zb = z_spitze - 0.75, z_spitze + 0.25          # bleibt innerhalb des Moduls (z <= L/2 − 0,12)
    yb, yt = -0.30, 0.06
    x0, x1 = min(xa, xb), max(xa, xb)
    _quader(netz, (x0, yb, za), (x1, yt, zb), "SteelDark")
    # Deckel mit Überstand und Griffleiste
    _quader(netz, (x0 - 0.03, yt, za - 0.03), (x1 + 0.03, yt + 0.035, zb + 0.03), "SteelDark", boden=True)
    _quader(netz, (min(sx * (2.4 + dx), sx * (2.55 + dx)), yt + 0.035, z_spitze - 0.03),
            (max(sx * (2.4 + dx), sx * (2.55 + dx)), yt + 0.06, z_spitze + 0.03), "Steel")
    # Handkurbel-Stutzen und Kabelkanal
    xs = sx * (2.785 + dx)
    _quader(netz, (min(xs, xs + sx * 0.08), -0.12, zb - 0.2), (max(xs, xs + sx * 0.08), -0.05, zb - 0.12), "Steel")
    # Kabelkanal liegt auf der Schotterschulter (Unterkante 2 cm im Schotter an der Außenkante)
    xk0, xk1 = sx * (2.4 + dx), sx * (2.5 + dx)
    hk = [schotter_hoehe_fn(x, z) for x in (xk0, xk1) for z in (za - 1.2, za - 0.6, za)]
    yk0, yk1 = min(hk) - 0.02, max(hk) + 0.06
    _quader(netz, (min(xk0, xk1), yk0, za - 1.2), (max(xk0, xk1), yk1, za), "SteelDark", ohne=("-z",))
    # Antriebsstange (fest) vom Gehäuse bis kurz vor die Zunge (unter SO)
    xi = sx * 0.95
    _quader(netz, (min(xi, xa), -0.16, z_spitze - 0.025), (max(xi, xa), -0.11, z_spitze + 0.025), "Steel")
    # Mast des Weichensignals (steht auf der Schotterschulter)
    zm = z_signal + mast_dz
    yb_m = schotter_hoehe_fn(x_signal, zm) - 0.05
    r = 0.04
    _quader(netz, (x_signal - r, yb_m, zm - r), (x_signal + r, y_mast_oben, zm + r), "SteelDark",
            ohne=("-y",))
    _quader(netz, (x_signal - 0.12, yb_m, zm - 0.12), (x_signal + 0.12, yb_m + 0.1, zm + 0.12),
            "Concrete")


def weichensignal(art="links", halter_hinten=0.0):
    """Kopf des Weichensignals im **eigenen Knotenrahmen** (Ursprung = Drehpunkt). Links/rechts: zwei Tafeln über
    Kreuz, die Ansicht wechselt mit 90° um Y: Tafel A (in der xy-Ebene) mit senkrechtem weißem Balken = gerade,
    Tafel B (in der yz-Ebene) mit schrägem Balken zum Abzweig. Y: eine Tafel mit senkrechtem Balken, die sich um Z
    zur Fahrtseite neigt. Ohne Farbe eindeutig: Form des Balkens.
    ``halter_hinten`` > 0 (Y): der Kopf hängt an einem kurzen Halter **auf seiner Drehachse** (z), der Mast steht
    ``halter_hinten`` m dahinter; der Kopf ist dann so klein, dass er in beiden Neigungen (±45°) neben dem Lichtraum
    bleibt (Ausdehnung zur Gleismitte ≤ 0,16 m)."""
    n = GNetz("Weichensignal")
    d = 0.012
    if art == "y":
        b, h, bal = (0.18, 0.26, 0.10) if halter_hinten else (0.22, 0.30, 0.12)
        _quader(n, (-b / 2, -h / 2, -d), (b / 2, h / 2, d), "SteelDark")
        for z, flip in ((d + 0.002, False), (-d - 0.002, True)):
            q = [(-0.035, -bal, z), (0.035, -bal, z), (0.035, bal, z), (-0.035, bal, z)]
            idx = [n.punkt(p) for p in q]
            n.flaeche(tuple(reversed(idx)) if flip else tuple(idx), "Marking")
        if halter_hinten:
            # Halter auf der Drehachse nach hinten (−z) bis 5 mm in den Mast (Mastvorderseite bei −halter + 0,04)
            _quader(n, (-0.022, -0.022, -(halter_hinten - 0.035)), (0.022, 0.022, -d), "SteelDark")
        else:
            _quader(n, (-0.03, -h / 2 - 0.09, -0.03), (0.03, -h / 2, 0.03), "SteelDark")
        return n
    b, h = 0.24, 0.38                         # Oberkante 1,05 m über SO wie der Bestand
    # Tafel A: xy-Ebene, senkrechter Balken
    _quader(n, (-b / 2, -h / 2, -d), (b / 2, h / 2, d), "SteelDark")
    for z, flip in ((d + 0.002, False), (-d - 0.002, True)):
        q = [(-0.035, -0.15, z), (0.035, -0.15, z), (0.035, 0.15, z), (-0.035, 0.15, z)]
        idx = [n.punkt(p) for p in q]
        n.flaeche(tuple(reversed(idx)) if flip else tuple(idx), "Marking")
    # Tafel B: yz-Ebene, schräger Balken (zum Abzweig hin ansteigend, vom Zug aus gesehen)
    _quader(n, (-d, -h / 2, -b / 2), (d, h / 2, b / 2), "SteelDark")
    sg = 1.0 if art == "links" else -1.0      # lokal +z wird in Abzweigstellung zu Welt +x
    w = 0.035
    for x, flip in ((d + 0.002, True), (-d - 0.002, False)):
        a = (x, -0.14, sg * 0.085)
        e = (x, 0.14, -sg * 0.085)
        # Balken als Parallelogramm senkrecht zur Linie a-e
        lz, ly = e[2] - a[2], e[1] - a[1]
        ln = math.hypot(lz, ly)
        nz, ny = -ly / ln * w, lz / ln * w
        q = [(x, a[1] - ny, a[2] - nz), (x, a[1] + ny, a[2] + nz), (x, e[1] + ny, e[2] + nz),
             (x, e[1] - ny, e[2] - nz)]
        idx = [n.punkt(p) for p in q]
        # Normale soll nach außen (±x) zeigen
        p0, p1, p2 = (n.verts[i] for i in idx[:3])
        cr_x = (p1[1] - p0[1]) * (p2[2] - p0[2]) - (p1[2] - p0[2]) * (p2[1] - p0[1])
        if (cr_x > 0) != (x > 0):
            idx = idx[::-1]
        n.flaeche(tuple(idx), "Marking")
    # Halter unten
    _quader(n, (-0.03, -h / 2 - 0.09, -0.03), (0.03, -h / 2, 0.03), "SteelDark")
    return n


WEICHE_STANDARD = {
    "art": "links",
    "laenge": 25.0,
    "radius": 60.0,
    "spur_mitte": 0.836,
    "zungen_hub": 0.12,
    "zungen_versatz": None,       # Verschiebung der Zungen im Clip zur zweiten Stellung (None: links −hub,
                                  # rechts +hub, y −hub); daraus folgt, welche Zunge in Ruhe anliegt. Y: Ruhe =
                                  # Fahrweg nach links (rechte Zunge liegt an), Clip Weiche_Rechts schiebt um −hub
    "zungen_spitze": 0.4,         # Weglänge der Zungenspitze ab A
    "zungen_wurzel": 5.0,         # Weglänge der Zungenwurzel
    "radlenker_laenge": 4.0,
    "fluegel_laenge": 1.6,        # Flügelschiene über den Herzstückpunkt hinaus
    "schwelle_art": "beton",
    "detail": "voll",
    "schotter_variante": "sauber",
    "signal": [2.3, 1.5, 10.9],   # Drehpunkt des Weichensignals im Weiche-Knoten (y lokal, Knoten bei planum)
    "antrieb_seite": None,        # +1 rechts | −1 links; None = gegenüber dem Abzweig (Y: links)
    "antrieb_x": None,            # Innenkante des Antriebsgehäuses (|x|); None: 2,15 (Y: 2,25, weil sich beide Zweige
                                  # vom Antrieb weg- bzw. zu ihm hinbiegen und der Lichtraum sonst verletzt wäre)
    "mast_hinten": None,          # Mast hinter dem Signalkopf (m in −z); None: 0 = Mast unter dem Kopf (Y: 0,09,
                                  # der Kopf hängt an einem Halter auf seiner Drehachse, der Mast reicht darüber)
    "mast_oben": None,            # Mastspitze über dem Drehpunkt (m); None: −0,16 (im Kopf; Y: +0,41 = Höhe des Bestands)
    "planum": -0.64,
    "seed": 0,
    "stuetz_bogen": 3.125,        # Stützpunktabstand gebogener Schienen
    "farben": True,
    "zerstoert_budget": 2200,     # Dreiecke im Zustand zerstört (Zerstoert + Antrieb)
    "budget": None,               # Dreiecke in Ruhe; darüber wird das Zweigbett gröber gebaut (siehe weiche)
    "schotter_oel": 1.0,          # Ölstreifen in der Vertexfarbe (0, wenn eine Detailtextur ihn malt)
    "schotter_uv": "planar",      # planar (x/5, z/5) | weg: UV läuft mit jedem Gleis (Bett und Zweig), so liegen
                                  # Quer-Bänder einer Detailtextur auch im Bogen unter Gleismitte und Schienen
    "schotter_form": "organisch",  # organisch (gerundet, Rauschen, ausgefranster Rand) | eckig (bis 25.12.)
    "schotter_rauschen": 1.0,     # Stärke der Unregelmäßigkeit des organischen Betts
    "schotter_stuetz": None,      # Stationsabstand des Betts (None: 2,5 m; Y: 3,125 m wegen des Budgets)
    "schotter_profil": None,      # organisch: rund | fern (ohne Kronenpunkte ±1,25); None: einfach und Y fern
    "zungen_bewegung": "drehen",  # drehen: jede Zunge dreht um ihre Wurzel (fest an der Zwischenschiene, keine
                                  # Lücke), eigene Knoten Zunge_L/Zunge_R, Verbindungsstange verschiebt sich |
                                  # schieben: beide Zungen gemeinsam quer verschoben (bis 25.12.)
}
ZUNGEN_BEWEGUNGEN = ("drehen", "schieben")


def _weiche_param(p):
    q = dict(WEICHE_STANDARD)
    unbekannt = [k for k in (p or {}) if k not in q]
    if unbekannt:
        raise ValueError(f"weiche: unbekannte Parameter {unbekannt}")
    q.update({k: v for k, v in (p or {}).items() if v is not None})
    if q["art"] not in WEICHEN_ARTEN:
        raise ValueError(f"weiche: art {WEICHEN_ARTEN}")
    if q["radius"] < NORM["radius_min"] - 1e-9:
        raise ValueError(f"weiche: Radius mindestens {NORM['radius_min']} m")
    if q["schotter_uv"] not in ("planar", "weg"):
        raise ValueError("weiche: schotter_uv planar | weg")
    if q["schotter_form"] not in SCHOTTER_FORMEN:
        raise ValueError(f"weiche: schotter_form {SCHOTTER_FORMEN}")
    if q["schotter_profil"] not in (None, "rund", "fern"):
        raise ValueError("weiche: schotter_profil rund | fern")
    if q["zungen_bewegung"] not in ZUNGEN_BEWEGUNGEN:
        raise ValueError(f"weiche: zungen_bewegung {ZUNGEN_BEWEGUNGEN}")
    if q["zungen_versatz"] is None:
        # links/rechts: Ruhe = Abzweig; Y: Ruhe = Fahrweg nach links (die rechte Zunge liegt an der rechten
        # Backenschiene, die Räder laufen in den linken Zweig)
        q["zungen_versatz"] = q["zungen_hub"] if q["art"] == "rechts" else -q["zungen_hub"]
    if q["antrieb_seite"] is None:
        q["antrieb_seite"] = {"links": 1, "rechts": -1, "y": -1}[q["art"]]
    y_ = q["art"] == "y"
    for k, (normal, y_wert) in {"antrieb_x": (2.15, 2.25), "mast_hinten": (0.0, 0.09),
                                "mast_oben": (-0.16, 0.41)}.items():
        if q[k] is None:
            q[k] = y_wert if y_ else normal
    if q["art"] == "rechts" and p and "signal" not in p:
        q["signal"] = [-2.3, 1.5, 10.9]
    if q["art"] == "y" and p and "signal" not in p:
        q["signal"] = [-2.3, 1.5, 10.9]
    if q["art"] in ("rechts", "y") and not p:
        q["signal"] = [-2.3, 1.5, 10.9]
    return q


def weiche_geometrie(p=None):
    """Achsen, Stränge, Herzstück und Anschlüsse der Weiche (reine Rechnung)."""
    q = _weiche_param(p)
    L, R, a = q["laenge"], q["radius"], q["spur_mitte"]
    if q["art"] == "y":
        wl = Weg(L, R, "links")
        wr = Weg(L, R, "rechts")
        # Stränge: links = Zweig links, rechts = Zweig rechts
        aussen_l, aussen_r = (wl, -a), (wr, a)          # Backenschienen (durchgehend)
        innen_l, innen_r = (wl, a), (wr, -a)            # Zungen-/Herzstückstränge
        anschluesse = {"Anschluss_A": (0.0, L / 2, 0.0), "Anschluss_B_L": wl.ende(), "Anschluss_C_R": wr.ende()}
        wege = {"links": wl, "rechts": wr}
    else:
        ws = Weg(L)
        wz = Weg(L, R, q["art"])
        if q["art"] == "links":
            aussen_l, aussen_r = (wz, -a), (ws, a)
            innen_l, innen_r = (ws, -a), (wz, a)
        else:
            aussen_l, aussen_r = (ws, -a), (wz, a)
            innen_l, innen_r = (wz, -a), (ws, a)
        anschluesse = {"Anschluss_A": (0.0, L / 2, 0.0), "Anschluss_B": ws.ende(), "Anschluss_C": wz.ende()}
        wege = {"gerade": ws, "zweig": wz}
    # Herzstück: innen_l kreuzt innen_r
    sch = _schnitt(innen_l[0], innen_l[1], innen_r[0], innen_r[1], 1.0, L - 0.5)
    if sch is None:
        raise ValueError("weiche: kein Herzstück gefunden")
    s_l, s_r = sch
    px, _, pz = innen_l[0].punkt(s_l, innen_l[1])
    dl = _richtung_xz(innen_l[0], s_l)
    dr = _richtung_xz(innen_r[0], s_r)
    alpha = math.acos(max(-1.0, min(1.0, dl[0] * dr[0] + dl[1] * dr[1])))
    out = {"param": q, "wege": wege, "aussen_l": aussen_l, "aussen_r": aussen_r, "innen_l": innen_l,
           "innen_r": innen_r, "herz": {"x": px, "z": pz, "s_l": s_l, "s_r": s_r, "winkel_rad": alpha},
           "anschluesse": {}}
    for k, v in anschluesse.items():
        x, z, th = v
        out["anschluesse"][k] = {"translation": [round(x, 6), 0.0, round(z, 6)]}
        if abs(th) > 1e-12:
            out["anschluesse"][k]["rotation"] = [round(c, 9) for c in marker_drehung(th)]
    return out


def _zungen_linie(strang, backe, s0, s1, schritte, kopf, backe_stationen=None):
    """Anliegende Lage einer Zunge: folgt ihrem Strang, liegt aber höchstens Kopf an Kopf an der Backenschiene an
    (Mittenabstand = halbe Kopfbreite der Backe + halbe Zungenkopfbreite). ``backe_stationen``: Stützpunkte der
    gebauten Backenschiene (Polylinie); dann liegt die Zunge an deren Sehnen an (kein Spalt in der Sehnenmitte eines
    gebogenen Strangs), und die Zunge bekommt an diesen Stellen eigene Punkte."""
    weg, u = strang
    bweg, bu = backe
    pts, breiten = [], []
    # Backenschienen sind die äußeren Stränge: rechts (+1) bei u > 0, links (−1) bei u < 0. (Nicht über u des Zungen-
    # strangs entscheiden – an der Spitze ist u gleich.)
    seite = 1.0 if bu > 0 else -1.0
    ss = [s0 + (s1 - s0) * i / schritte for i in range(schritte + 1)]
    if backe_stationen:
        bst = sorted(backe_stationen)
        ss = sorted(set(round(x, 9) for x in ss) | {round(b, 9) for b in bst if s0 + 0.05 < b < s1 - 0.05})
    for s in ss:
        x, _, z = weg.punkt(s, u)
        # Backenschiene an dieser Stelle (Projektion auf ihren Weg bzw. auf die Sehne der gebauten Polylinie)
        sb, _ = bweg.projektion(x, z)
        if backe_stationen:
            k = max(0, min(len(bst) - 2, next((i for i in range(len(bst) - 1) if bst[i + 1] >= sb), len(bst) - 2)))
            ax, _, az = bweg.punkt(bst[k], bu)
            ex, _, ez = bweg.punkt(bst[k + 1], bu)
            dx, dz = ex - ax, ez - az
            ln = math.hypot(dx, dz)
            t_ = ((x - ax) * dx + (z - az) * dz) / (ln * ln)
            bx, bz = ax + t_ * dx, az + t_ * dz
            r = (-dz / ln, dx / ln)
            if r[0] * (bweg.punkt(sb, bu + 1.0)[0] - bweg.punkt(sb, bu)[0]) + \
                    r[1] * (bweg.punkt(sb, bu + 1.0)[2] - bweg.punkt(sb, bu)[2]) < 0:
                r = (-r[0], -r[1])                                                        # rechts der Backe
        else:
            bx, _, bz = bweg.punkt(sb, bu)
            r = (bweg.punkt(sb, bu + 1.0)[0] - bx, bweg.punkt(sb, bu + 1.0)[2] - bz)      # rechts der Backe
        abstand = (x - bx) * r[0] + (z - bz) * r[1]                                       # >0: Zunge rechts
        t = (s - s0) / max(s1 - s0, 1e-9)
        b = kopf * min(1.0, 0.3 + 0.7 * t / 0.55)        # Zungenkopf: an der Spitze schmal
        soll = -seite * (kopf + b) / 2                    # Kopfflanken berühren sich
        if (seite > 0 and abstand > soll) or (seite < 0 and abstand < soll):
            x, z = bx + r[0] * soll, bz + r[1] * soll
        pts.append((x, z))
        breiten.append(b)
    return pts, breiten


def _links_von(strang, anderer):
    """Liegt ``strang`` am Anfang (s = 0) links von ``anderer``?"""
    return strang[0].punkt(0.0, strang[1])[0] < anderer[0].punkt(0.0, anderer[1])[0]


def _weiche_schienen(geo, profil_haupt, profil_neben, stuetz_b, farben, dicht=None):
    """Alle festen Schienen der Weiche: Backenschienen (durchgehend, Hauptprofil, bündig an A/B/C), Schenkel nach dem
    Herzstück (Hauptprofil, bündig an B/C), Herzstückspitze, Zwischenschienen mit Flügelschiene und Radlenker
    (Nebenprofil). ``dicht(weg, u, s0, s1)`` liefert zusätzliche Stützpunkte (z. B. für Verformungen)."""
    q = geo["param"]
    L = q["laenge"]
    kopf, rille = NORM["kopf_breite"], NORM["rille"]
    herz = geo["herz"]
    al, ar = geo["aussen_l"], geo["aussen_r"]
    il, ir = geo["innen_l"], geo["innen_r"]
    s_w = q["zungen_wurzel"]

    def stationen(weg, u, s0, s1):
        gebogen = abs(weg.k) > 1e-12
        n_seg = max(1, int(math.ceil((s1 - s0) / stuetz_b))) if gebogen else 1
        st = {s0 + (s1 - s0) * i / n_seg for i in range(n_seg + 1)}
        if dicht:
            st |= {x for x in dicht(weg, u, s0, s1) if s0 < x < s1}
        return sorted(st)

    def strang_schiene(strang, s0, s1, profil, kappen):
        weg, u = strang
        return schiene(weg.laenge, u, stationen=stationen(weg, u, s0, s1), profil=profil, kappen=kappen, weg=weg,
                       farben=farben)

    gl = GNetz("Gleis")
    gl.anhaengen(strang_schiene(al, 0.0, L, profil_haupt, False))
    gl.anhaengen(strang_schiene(ar, 0.0, L, profil_haupt, False))
    t2 = math.tan(herz["winkel_rad"] / 2)
    d_kehle = (kopf + rille) / (2 * t2)     # Herzstückpunkt -> Kehle (Ende der Zwischenschiene)
    d_spitze = kopf / (2 * t2)              # Herzstückpunkt -> Beginn der Schenkel (Köpfe berühren sich)
    sl0, sr0 = herz["s_l"] + d_spitze, herz["s_r"] + d_spitze
    gl.anhaengen(strang_schiene(il, sl0, L, profil_haupt, False))
    gl.anhaengen(strang_schiene(ir, sr0, L, profil_haupt, False))
    # Herzstückspitze: Keil vom stumpfen Punkt bis zum Beginn der Schenkel
    px, pz = herz["x"], herz["z"]
    dl, dr = _richtung_xz(il[0], herz["s_l"]), _richtung_xz(ir[0], herz["s_r"])
    bis = (dl[0] + dr[0], dl[1] + dr[1])
    bl = math.hypot(*bis)
    bis = (bis[0] / bl, bis[1] / bl)
    sp = (px + bis[0] * 0.12, pz + bis[1] * 0.12)
    c1 = il[0].punkt(sl0, il[1])
    c2 = ir[0].punkt(sr0, ir[1])
    dx, dz = c2[0] - c1[0], c2[2] - c1[2]
    dn = max(math.hypot(dx, dz), 1e-9)
    e1 = (c1[0] - dx / dn * kopf / 2, c1[2] - dz / dn * kopf / 2)
    e2 = (c2[0] + dx / dn * kopf / 2, c2[2] + dz / dn * kopf / 2)
    _prisma(gl, [sp, e1, e2], -0.17, 0.0, "SteelWorn", seite_farbe=_grau(0.8))
    fl = q["fluegel_laenge"]

    def zwischen_mit_fluegel(strang, s_herz, gegen, s_gegen_herz):
        weg, u = strang
        s_kehle = s_herz - d_kehle
        pts = [weg.punkt(s, u) for s in stationen(weg, u, s_w, s_kehle)]
        # Flügel: parallel zum gegenüberliegenden Schenkel, um (Kopf + Rille) nach außen versetzt (außerhalb des V)
        gw, gu = gegen
        off = (kopf + rille) * (-1.0 if _links_von(strang, gegen) else 1.0)
        f1 = gw.punkt(s_gegen_herz + fl, gu + off)
        f2 = gw.punkt(s_gegen_herz + fl + 0.45, gu + off * 2.2)
        return schiene_polylinie(pts + [f1, f2], profil=profil_neben, kappen=True, farben=farben)

    gl.anhaengen(zwischen_mit_fluegel(il, herz["s_l"], ir, herz["s_r"]))
    gl.anhaengen(zwischen_mit_fluegel(ir, herz["s_r"], il, herz["s_l"]))
    # Radlenker gegenüber dem Herzstück an beiden Backenschienen (innen, Rille 45 mm)
    rl = q["radlenker_laenge"]
    for backe, innen in ((al, 1.0), (ar, -1.0)):
        weg, u = backe
        sb, _ = weg.projektion(px, pz)
        uo = u + innen * (kopf + rille)
        st = [sb - rl / 2 - 0.35, sb - rl / 2, sb + rl / 2, sb + rl / 2 + 0.35]
        if dicht:
            st = sorted(set(st) | {x for x in dicht(weg, uo, st[1], st[2]) if st[1] < x < st[2]})
        pts = [weg.punkt(s, uo + (innen * 0.07 if s in (st[0], st[-1]) else 0.0)) for s in st]
        gl.anhaengen(schiene_polylinie(pts, profil=SCHIENE_PROFIL_FERN, kappen=True, farben=farben))
    return gl


def _strang_stationen(weg, L, stuetz_b):
    """Stützpunkte eines durchgehenden Strangs wie in ``_weiche_schienen`` (gerade: nur die Enden)."""
    n_seg = max(1, int(math.ceil(L / stuetz_b))) if abs(weg.k) > 1e-12 else 1
    return [L * i / n_seg for i in range(n_seg + 1)]


def _drehen_xz(p, pivot, phi):
    """Punkt (x, z) um ``pivot`` (x, z) um +Y drehen (glTF: x' = x·cos + z·sin, z' = −x·sin + z·cos)."""
    dx, dz = p[0] - pivot[0], p[1] - pivot[1]
    c, s = math.cos(phi), math.sin(phi)
    return (pivot[0] + dx * c + dz * s, pivot[1] - dx * s + dz * c)


def zungen_winkel(spitze, wurzel, delta):
    """Drehwinkel (rad, um +Y an der Wurzel), der die Zungenspitze um ``delta`` (m) quer verschiebt."""
    vx, vz = spitze[0] - wurzel[0], spitze[1] - wurzel[1]
    rho = math.hypot(vx, vz)
    return math.asin(max(-1.0, min(1.0, (vx + delta) / rho))) - math.atan2(vx, vz)


def zungen_stellung(zinfo, verschiebung):
    """Stellung beider Zungen für eine Clip-Verschiebung ``verschiebung`` (0 = Ruhe, ``versatz_clip_m`` = andere
    Endlage; dazwischen beliebig): {"L": Winkel, "R": Winkel, "stange_dx": m}. Die Winkel gelten gegenüber der
    **anliegenden** Lage (Geometrie in den Knoten Zunge_L/Zunge_R); die Stange verschiebt sich um den Mittelwert der
    Querbewegung beider Zungen an ihrer Stelle gegenüber der Ruhe."""
    out = {}
    dx = 0.0
    for k in ("L", "R"):
        d = zinfo["offen_versatz_" + k] + verschiebung
        w = zungen_winkel(zinfo["spitze_" + k], zinfo["wurzel_" + k], d)
        w0 = zungen_winkel(zinfo["spitze_" + k], zinfo["wurzel_" + k], zinfo["offen_versatz_" + k])
        out[k] = w
        sp = zinfo["stange_" + k]
        dx += (_drehen_xz(sp, zinfo["wurzel_" + k], w)[0] - _drehen_xz(sp, zinfo["wurzel_" + k], w0)[0]) / 2
    out["stange_dx"] = dx
    return out


def zungen_pose(teile, zinfo, verschiebung):
    """Zungen (ein GNetz in Modellkoordinaten) in der Stellung ``verschiebung`` (0 = Ruhe, ``versatz_clip_m`` =
    Endlage des ersten Clips) – wie die Clips sie zeigen. Bewegung „schieben“: Zungen quer verschoben."""
    if zinfo.get("bewegung") != "drehen":
        return teile["Zungen"].kopie().abbilden(lambda p: (p[0] + verschiebung, p[1], p[2]))
    st = zungen_stellung(zinfo, verschiebung)
    out = GNetz("Zungen")
    for k in ("L", "R"):
        d = st[k] - zinfo["ruhe_winkel_" + k]
        piv = zinfo["wurzel_" + k]
        out.anhaengen(teile["Zunge_" + k].kopie().abbilden(
            lambda p, d=d, piv=piv: (lambda q: (q[0], p[1], q[1]))(_drehen_xz((p[0], p[2]), piv, d))))
    out.anhaengen(teile["Zungen_Stange"].kopie().abbilden(lambda p: (p[0] + st["stange_dx"], p[1], p[2])))
    return out


def _zungen_teile(pl, bl_, pr, br_, vers, zs, bewegung):
    """Zungen bauen. ``pl``/``pr``: anliegende Lage (x, z) beider Zungen von der Spitze zur Wurzel. Ruhe nach
    ``vers`` (< 0: rechte Zunge liegt an, linke offen; sonst umgekehrt).
    drehen: die offene Zunge ist die anliegende, um ihre Wurzel gedreht (Spitze um |vers| von der Backe weg), die
    Wurzel bleibt fest an der Zwischenschiene (keine Lücke); Teile Zunge_L, Zunge_R, Zungen_Stange (Modell-
    koordinaten, Ruhelage) und Zungen (alles zusammen). schieben: wie bis 25.12. (offene Zunge parallel versetzt,
    nur Teil Zungen). Rückgabe (teile, info)."""
    off_l = -vers if vers < 0 else 0.0               # Querversatz der Spitze gegenüber anliegend in Ruhe
    off_r = -vers if vers > 0 else 0.0
    zinfo = {"bewegung": bewegung, "offen_versatz_L": off_l, "offen_versatz_R": off_r}
    if bewegung == "schieben":
        pl_r = [(x + off_l, z) for x, z in pl]
        pr_r = [(x + off_r, z) for x, z in pr]
    else:
        zinfo.update({"wurzel_L": pl[-1], "wurzel_R": pr[-1], "spitze_L": pl[0], "spitze_R": pr[0]})
        wl = zungen_winkel(pl[0], pl[-1], off_l)
        wr = zungen_winkel(pr[0], pr[-1], off_r)
        zinfo.update({"ruhe_winkel_L": wl, "ruhe_winkel_R": wr})
        pl_r = [_drehen_xz(p, pl[-1], wl) for p in pl]
        pr_r = [_drehen_xz(p, pr[-1], wr) for p in pr]
    # Stange: bei z = zs zwischen beiden Zungen (Ruhelage); Punkt je Zunge auf ihrer Linie bei zs
    def bei_z(pts):
        for a, b in zip(pts, pts[1:]):
            if (a[1] - zs) * (b[1] - zs) <= 0 and a[1] != b[1]:
                t = (zs - a[1]) / (b[1] - a[1])
                return (a[0] + t * (b[0] - a[0]), zs)
        return pts[1]
    sl, sr = bei_z(pl_r), bei_z(pr_r)
    if bewegung != "schieben":
        # Stellen der Stange auf der anliegenden Linie (für zungen_stellung)
        zinfo["stange_L"] = _drehen_xz(sl, pl[-1], -zinfo["ruhe_winkel_L"])
        zinfo["stange_R"] = _drehen_xz(sr, pr[-1], -zinfo["ruhe_winkel_R"])
        zinfo["stange_z"] = zs
    zl, zr, st = GNetz("Zunge_L"), GNetz("Zunge_R"), GNetz("Zungen_Stange")
    _zunge(zl, pl_r, bl_)
    _zunge(zr, pr_r, br_)
    xs0, xs1 = sl[0] - 0.03, sr[0] + 0.03          # endet vor dem Steg der Backenschiene
    _quader(st, (min(xs0, xs1), -0.16, zs - 0.02), (max(xs0, xs1), -0.12, zs + 0.02), "Steel")
    for t in (zl, zr, st):
        t.uv_box(1.0)                  # UV in Metern (Detailtextur Rost an Steg und Fuß)
    zn = _zusammen("Zungen", zl, zr, st)
    if bewegung == "schieben":
        return {"Zungen": zn}, zinfo
    return {"Zungen": zn, "Zunge_L": zl, "Zunge_R": zr, "Zungen_Stange": st}, zinfo


def weiche(p=None):
    """Weiche (links, rechts, Y). Rückgabe ({teil: GNetz}, info). Teile: Gleis, Zungen, Antrieb, Weichensignal
    (im Knotenrahmen, Ursprung = Drehpunkt), Zerstoert. Ruhe der Zungen nach ``zungen_versatz``: mit Versatz < 0
    liegt in Ruhe die rechte Zunge an, sonst die linke; die andere steht um den Hub ab.
    Mit ``budget`` (Dreiecke in Ruhe): liegt die Ruhe darüber, wird das Zweigbett gröber gebaut (Stationen 25/7,
    dann 25/6 m) – das organische Rauschen verschiebt, wie viel vom Zweigbett unter dem Hauptbett verschwindet."""
    p = dict(p or {})
    budget = p.get("budget")
    teile, info = _weiche_bauen(p)
    for st_ast in (25 / 7, 25 / 6):
        if budget is None or info["dreiecke"]["ruhe"] <= budget:
            break
        teile, info = _weiche_bauen(dict(p, _stuetz_ast=st_ast))
        info["stuetz_zweigbett_m"] = round(st_ast, 4)
    return teile, info


def _weiche_bauen(p):
    st_ast = p.pop("_stuetz_ast", None)
    geo = weiche_geometrie(p)
    q = geo["param"]
    L, a = q["laenge"], q["spur_mitte"]
    kopf, rille = NORM["kopf_breite"], NORM["rille"]
    seed = q["seed"]
    sd, pd, rp, zus = GLEIS_DETAIL[q["detail"]]
    farben = q["farben"]
    stuetz_b = q["stuetz_bogen"] * {"voll": 1.0, "mittel": 4 / 3, "einfach": 2.0}[q["detail"]]
    if q["art"] == "y":
        stuetz_b *= 1.3             # zwei gebogene Stränge: etwas gröber, damit das Budget hält
    herz = geo["herz"]
    al, ar = geo["aussen_l"], geo["aussen_r"]
    il, ir = geo["innen_l"], geo["innen_r"]
    profil_haupt = SCHIENE_PROFIL if rp == "voll" else SCHIENE_PROFIL_FERN
    gl = _weiche_schienen(geo, profil_haupt, SCHIENE_PROFIL_FERN, stuetz_b, farben)
    s_w = q["zungen_wurzel"]
    px, pz = herz["x"], herz["z"]
    # Zungen
    s_sp = q["zungen_spitze"]
    hub = abs(q["zungen_hub"])
    vers = q["zungen_versatz"]
    n_z = {"voll": 5, "mittel": 4, "einfach": 3}[q["detail"]] - (1 if q["art"] == "y" else 0)
    if q["art"] == "y" and q["detail"] == "voll" and q["zungen_bewegung"] == "drehen":
        n_z -= 1                    # Y: dazu kommt je Zunge ein Punkt an der Sehnenecke der Backe (Budget)
    # linke Zunge = innerer Strang mit u < 0 (liegt an der linken Backenschiene an), rechte entsprechend
    z_links, z_rechts = (il, ir) if il[1] < 0 else (ir, il)
    pl, bl_ = _zungen_linie(z_links, al, s_sp, s_w, n_z, kopf, _strang_stationen(al[0], L, stuetz_b))
    pr, br_ = _zungen_linie(z_rechts, ar, s_sp, s_w, n_z, kopf, _strang_stationen(ar[0], L, stuetz_b))
    zs = z_links[0].punkt(s_sp + (s_w - s_sp) / n_z, z_links[1])[2]      # Stange/Antrieb wie bisher
    teile_z, zinfo = _zungen_teile(pl, bl_, pr, br_, vers, zs, q["zungen_bewegung"])
    zn = teile_z["Zungen"]
    # Schotter: Bett der ersten Achse ganz, die zweite beschnitten
    bett, ast, basis, zweig = _weichen_schotter(geo, q, stuetz_ast=st_ast)
    if q["schotter_uv"] == "weg":
        bett.uv_weg(basis)
        ast.uv_weg(zweig)
    schotter_hoehe = netz_hoehe(_zusammen("s", bett, ast))
    # Antrieb + Signalmast (Kabelkanal und Mast stehen auf der tatsächlichen Schotteroberfläche)
    an = GNetz("Antrieb")
    sx, sy, sz = q["signal"]
    planum = q["planum"]

    def bett_hoehe(x, z):
        h = schotter_hoehe(x, z)
        return h if h > -math.inf else SCHOTTER_PROFIL[0][1]

    _antrieb(an, q["antrieb_seite"], zs, sx, sz, planum + sy + q["mast_oben"], bett_hoehe,
             x_innen=q["antrieb_x"], mast_dz=-q["mast_hinten"])
    an.uv_box(SCHWELLE_UV_KACHEL, material="Concrete")
    an.uv_box(1.0)
    # Weichensignal im Knotenrahmen
    sig = weichensignal(q["art"], halter_hinten=q["mast_hinten"])
    # Schwellen
    sw = _weichen_schwellen(geo, sd, pd, seed, farben, q)
    gl.anhaengen(sw["netz"])
    gl.anhaengen(bett).anhaengen(ast)
    teile = {"Gleis": gl, "Antrieb": an, "Weichensignal": sig}
    teile.update(teile_z)
    # Zerstört-Fassung im Budget (sichtbar: Zerstoert + Antrieb): notfalls mehr Schwellen „weggesprengt“
    for weg_r in (0.75, 0.9, 1.05, 1.2, 1.4):
        teile["Zerstoert"] = weiche_zerstoert(teile, geo, sw, q, weg_r)
        if teile["Zerstoert"].dreiecke() + an.dreiecke() <= q["zerstoert_budget"]:
            break
    info = {"art": q["art"], "anschluesse": geo["anschluesse"],
            "herzstueck": {"x": round(px, 4), "z": round(pz, 4), "winkel_grad": round(math.degrees(herz["winkel_rad"]), 3)},
            "zungen": dict(zinfo, spitze_s=s_sp, wurzel_s=s_w, hub_m=hub, versatz_clip_m=vers,
                           anliegend_in_ruhe="rechts" if vers < 0 else "links"),
            "schwellen": {"weichenschwellen": sw["lang"], "gerade": sw["einzeln_a"], "zweig": sw["einzeln_b"]},
            "dreiecke": {k: v.dreiecke() for k, v in teile.items()}}
    for k in ("Zunge_L", "Zunge_R", "Zungen_Stange"):          # Teile der Zungen (zählen über „Zungen“)
        info["dreiecke"].pop(k, None)
    info["dreiecke"]["ruhe"] = sum(info["dreiecke"][k] for k in ("Gleis", "Zungen", "Antrieb", "Weichensignal"))
    info["dreiecke"]["zerstoert_sichtbar"] = info["dreiecke"]["Zerstoert"] + info["dreiecke"]["Antrieb"]
    return teile, info


def _weichen_schotter(geo, q, stationen=None, zusatz=None, stuetz=None, stuetz_ast=None):
    """Schotter der Weiche: Bett der ersten Achse (gerade bzw. Y-links) ganz, das Bett des Zweigs mit ihm
    verschnitten (Höhe aus dem gebauten Bett, auch mit Rauschen genau). Rückgabe (bett, ast, basis, zweig)."""
    if q["art"] == "y":
        basis, zweig = geo["wege"]["links"], geo["wege"]["rechts"]
    else:
        basis, zweig = geo["wege"]["gerade"], geo["wege"]["zweig"]
    mat_sch = "Ballast" if q["schotter_variante"] == "sauber" else "BallastBewachsen"
    if zusatz is None:
        zusatz = (-0.5, 0.5) if (q["detail"] == "voll" and q["art"] != "y") else ()
    form = q["schotter_form"]
    wahl = q["schotter_profil"] or ("fern" if (q["detail"] == "einfach" or q["art"] == "y") else "rund")
    if stationen is not None:
        wahl = "fern"                       # Zerstört: dichtere Stationen am Krater, dafür das einfachere Profil
    profil = None if form != "organisch" else (SCHOTTER_PROFIL_RUND_FERN if wahl == "fern" else SCHOTTER_PROFIL_RUND)
    st = stuetz or q["schotter_stuetz"] or (3.125 if q["art"] == "y" else 2.5)
    kw = dict(variante=q["schotter_variante"], seed=q["seed"], farben=q["farben"], oel=q["schotter_oel"],
              form=form, rauschen=q["schotter_rauschen"], profil=profil)
    bett = schotterbett(basis, st, zusatz=zusatz, stationen=stationen, **kw)
    ast = schotter_zweig(zweig, netz_hoehe(bett), stuetz_ast or st, zusatz=zusatz, material=mat_sch, **kw)
    return bett, ast, basis, zweig


def _weichen_schwellen(geo, sd, pd, seed, farben, q):
    """Weichenschwellen (lang, quer zur Hauptachse bzw. Winkelhalbierenden) bis zur Trennung der Gleise, danach
    Einzelschwellen je Gleis im Raster. Halteplatten an allen Schienen, die die Schwelle kreuzen."""
    L = q["laenge"]
    a = q["spur_mitte"]
    art = q["art"]
    n = GNetz("Schwellen")
    mat = "Concrete" if q["schwelle_art"] == "beton" else "Wood"
    halb = NORM["schwelle_laenge"] / 2
    B2 = NORM["schwelle_breite"] / 2
    unten = NORM["schwelle_unten"]
    yo = unten + NORM["schwelle_hoehe"]
    lagen = schwellen_lagen(L)
    if art == "y":
        wa, wb = geo["wege"]["links"], geo["wege"]["rechts"]
        achse = Weg(L)                           # Winkelhalbierende = gerade Achse
    else:
        wa, wb = geo["wege"]["gerade"], geo["wege"]["zweig"]
        achse = wa
    # Schienen als Polylinien (xz) für die Halteplatten
    linien = []
    for strang in (geo["aussen_l"], geo["aussen_r"], geo["innen_l"], geo["innen_r"]):
        w, u = strang
        linien.append([(w.punkt(s, u)[0], w.punkt(s, u)[2]) for s in [L * i / 50 for i in range(51)]])
    sep_min = 2 * halb + 0.15

    def mitte_x(w, z):
        """x der Achse w an der Höhe z (Projektion über Iteration)."""
        s = L / 2 - z
        for _ in range(20):
            x, _, zz = w.punkt(s)
            s += (zz - z) / max(math.cos(w.lage(s)[2]), 0.2)
        return w.punkt(s)[0], s

    def trennbar(s_b):
        """Einzelschwelle auf Zweig b bei s_b überdeckt keine Schwelle der anderen Achse."""
        th = wb.lage(s_b)[2]
        innen = 1.0 if (art == "links" or art == "y") else -1.0     # Richtung zur anderen Achse in u
        if art == "y":
            # Zweig rechts: andere Achse liegt links (u < 0)
            innen = -1.0
        ecken = [wb.punkt(s_b + dz, innen * halb) for dz in (-B2, B2)]
        for x, _, z in ecken:
            s_a, u_a = wa.projektion(x, z)
            if abs(u_a) < halb + 0.08 and -0.5 < s_a < L + 0.5:
                return False
        del th
        return True

    # erste trennbare Einzelschwelle auf dem Zweig
    s_trenn = None
    for s in lagen:
        if trennbar(s):
            s_trenn = s
            break
    z_trenn = wb.punkt(s_trenn)[2] if s_trenn is not None else -L
    lang = einzeln_a = einzeln_b = 0

    def platten_auf(p_links, p_rechts, yo_, netz):
        """Halteplatten an den Kreuzungen der Schwellenachse mit den Schienenlinien."""
        (x0, z0), (x1, z1) = p_links, p_rechts
        xs = []
        for lin in linien:
            for k in range(len(lin) - 1):
                (ax, az), (bx, bz) = lin[k], lin[k + 1]
                den = (x1 - x0) * (bz - az) - (z1 - z0) * (bx - ax)
                if abs(den) < 1e-12:
                    continue
                t = ((ax - x0) * (bz - az) - (az - z0) * (bx - ax)) / den
                v = ((ax - x0) * (z1 - z0) - (az - z0) * (x1 - x0)) / den
                if 0 <= t <= 1 and 0 <= v <= 1:
                    xs.append(t)
        xs.sort()
        laenge_ = math.hypot(x1 - x0, z1 - z0)
        zusammen = []
        for t in xs:
            if zusammen and (t - zusammen[-1][-1]) * laenge_ < 0.2:
                zusammen[-1].append(t)
            else:
                zusammen.append([t])
        return [(sum(g) / len(g), (g[-1] - g[0]) * laenge_) for g in zusammen]

    for i, s in enumerate(lagen):
        x0, _, z = achse.punkt(s)
        if art == "y":
            xa, _ = mitte_x(wa, z)
            xb, _ = mitte_x(wb, z)
            xl, xr = min(xa, xb) - halb, max(xa, xb) + halb
        else:
            xb, _ = mitte_x(wb, z)
            xl, xr = min(-halb, xb - halb), max(halb, xb + halb)
        if z >= z_trenn + TEILUNG * 0.5 or s_trenn is None:
            # lange Weichenschwelle quer zur Achse
            if q["antrieb_seite"] and i < 3 and z > L / 2 - 2.2:
                if q["antrieb_seite"] > 0:
                    xr = max(xr, max(2.9, q["antrieb_x"] + 0.75))
                else:
                    xl = min(xl, -max(2.9, q["antrieb_x"] + 0.75))
            t = GNetz("s")
            lage = schwelle_lage(seed, i)
            _quader(t, (xl, unten, -B2), (xr, yo, B2), mat)
            if farben:
                t.faerben(lambda pp: _grau(_lerp(0.72, 1.0, _glatt(unten, yo - 0.02, pp[1]))))
            # Halteplatten
            for tt, breite in platten_auf((xl, z), (xr, z), yo, t):
                xp = xl + tt * (xr - xl)
                _platte(t, xp, yo, "Rust", laenge_quer=0.34 + breite, detail="flach" if pd != "keine" else "keine") \
                    if pd != "keine" else None
            ruv = _rng(seed, i, 3)
            _uv_langschwelle(t, mat, (unten + yo) / 2, ruv.random())
            t.uv_box(1.0, (ruv.random(), ruv.random()))
            # nur kleiner Lageversatz (lange Schwellen liegen ruhiger)
            dl, dq, dr, senk = lage
            n.anhaengen(t.abbilden(lambda pp, z=z, dl=dl, senk=senk: (pp[0], pp[1] - senk * 0.5, pp[2] + z + dl * 0.3)))
            lang += 1
        else:
            # Einzelschwelle auf der Hauptachse (bzw. linker Zweig bei Y)
            wa_ = wa
            sa = s if art != "y" else mitte_x(wa, z)[1]
            if art == "y":
                sa = s
            t = schwelle(q["schwelle_art"], sd, seed, i, schienen=(-a, a), platten=("flach" if pd != "keine" else
                         "keine"), farben=farben)
            n.anhaengen(verlegen(t, wa_, sa, lage=schwelle_lage(seed, i)))
            einzeln_a += 1
    # Einzelschwellen auf dem Zweig (ab der Trennung)
    if s_trenn is not None:
        z_letzte_lang = min((achse.punkt(s)[2] for s in lagen if achse.punkt(s)[2] >= z_trenn + TEILUNG * 0.5),
                            default=L / 2)
        for j, s in enumerate(lagen):
            if s < s_trenn:
                continue
            x, _, z = wb.punkt(s)
            if z > z_letzte_lang - 0.3:
                continue
            t = schwelle(q["schwelle_art"], sd, seed, 100 + j, schienen=(-a, a),
                         platten=("flach" if pd != "keine" else "keine"), farben=farben)
            n.anhaengen(verlegen(t, wb, s, lage=schwelle_lage(seed, 100 + j)))
            einzeln_b += 1
    return {"netz": n, "lang": lang, "einzeln_a": einzeln_a, "einzeln_b": einzeln_b, "s_trenn": s_trenn}


def _uv_langschwelle(t, material, y_mitte, versatz_v, kachel=SCHWELLE_UV_KACHEL):
    """UV einer langen Weichenschwelle (Rahmen: x längs, z quer um 0) für dieselbe Betontextur wie die Einzelschwellen,
    aber **gedreht**: die Schwellenlänge läuft entlang v, quer liegt u eng um die Kachelmitte (0,5 ± 0,05). Die
    Rostfahnen der Textur (Bänder bei u = 0,5 ± Spur/Kachel) fallen so nicht auf die langen Schwellen, deren Platten an
    wechselnden Stellen sitzen – kein Fleck ohne Grund."""
    for k, (idx, m, _) in enumerate(t.faces):
        if m != material or t.uv[k] is not None:
            continue
        p = [t.verts[i] for i in idx]
        a, b, c = p[0], p[1], p[2]
        n = (abs((b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1])),
             abs((b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2])),
             abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])))
        if n[1] >= max(n[0], n[2]):                       # oben/unten
            t.uv[k] = [(0.5 + q[2] / kachel, q[0] / kachel + versatz_v) for q in p]
        elif n[2] >= n[0]:                                # Längsseiten
            t.uv[k] = [(0.5 + (q[1] - y_mitte) / kachel, q[0] / kachel + versatz_v) for q in p]
        else:                                             # Stirnseiten
            t.uv[k] = [(0.5 + q[2] / kachel, q[1] / kachel + versatz_v) for q in p]
    return t


def weiche_zerstoert(teile, geo, sw, q, weg_r=0.75):
    """Zerstört-Fassung aus den Teilen Gleis, Zungen und Weichensignal (der Antrieb bleibt im Modell): Krater mit
    Brandfleck, hochgebogene und verschobene Schienen, verworfene und fehlende Schwellen, umgestürztes Signal,
    Betonbrocken. Deterministisch über den Seed."""
    from_seed = q["seed"] + 31
    r = random.Random(from_seed)
    L = q["laenge"]
    # Kraterlage: zwischen Zungen und Herzstück, leicht zur Seite
    hz = geo["herz"]
    kx = 0.35 * hz["x"] + r.uniform(-0.3, 0.3)
    kz = 0.5 * (hz["z"] + (L / 2 - q["zungen_wurzel"])) + r.uniform(-0.6, 0.6)
    kr = 3.3
    tief = 0.6
    sohle = SCHOTTER_PROFIL[0][1]            # Bettunterkante: der Krater geht nicht tiefer (Hülle wie der Bestand)
    z = GNetz("Zerstoert")

    def krater_dy(x, zz):
        d = math.hypot(x - kx, zz - kz) / kr
        if d >= 1.35:
            return 0.0
        if d < 1.0:
            return -tief * (1 - d * d) ** 2 + 0.12 * math.exp(-((d - 0.95) / 0.12) ** 2)
        return 0.12 * math.exp(-((d - 0.95) / 0.12) ** 2) * (1.35 - d) / 0.35

    # Schotter neu, dichter um den Krater
    farben = q["farben"]
    basis = geo["wege"]["links"] if q["art"] == "y" else geo["wege"]["gerade"]
    s_k, _ = basis.projektion(kx, kz)
    # Fernstufen gröber (Budget je Zustand gilt auch für zerstört): voll wie bisher
    grob = {"voll": 1.0, "mittel": 1.5, "einfach": 2.2}[q["detail"]]
    dicht = [s_k + d for d in ((-3.6, -2.2, -0.8, 0.8, 2.2, 3.6) if grob < 2 else (-3.0, -1.0, 1.0, 3.0))]
    st = _stationen(L, 2.5 if grob < 2 else 3.125, dicht)
    # organisch: einfacheres Profil ohne Zusatzpunkte (die dichten Stationen am Krater kosten genug)
    zus = (-0.5, 0.5) if (grob < 2 and q["schotter_form"] != "organisch") else ()
    # Zweigbett der Fernstufen gröber (das Rauschen verschiebt, wie viel davon unter dem Hauptbett verschwindet)
    bett, ast, basis, zweig = _weichen_schotter(geo, q, stationen=st, zusatz=zus,
                                                stuetz=2.5 if grob < 1.2 else 3.125)
    for netz, weg_uv in ((bett, basis), (ast, zweig)):
        netz.abbilden(lambda p: (p[0], max(sohle, p[1] + krater_dy(p[0], p[2])) if p[1] > sohle + 1e-9 else p[1],
                                 p[2]))
        # Brandfleck: Flächen im Krater Grime
        for k, (idx, m, gl) in enumerate(netz.faces):
            cx = sum(netz.verts[i][0] for i in idx) / len(idx)
            cz = sum(netz.verts[i][2] for i in idx) / len(idx)
            if math.hypot(cx - kx, cz - kz) < kr * 0.62:
                netz.faces[k] = (idx, "Grime", gl)
        netz.faerben(lambda p: _grau(_lerp(0.45, 1.0, _glatt(0.6, 1.5, math.hypot(p[0] - kx, p[2] - kz) / kr))))
        if q["schotter_uv"] == "weg":
            netz.uv_weg(weg_uv)
        else:
            netz.uv_planar(5.0)
        z.anhaengen(netz)
    # Bodenhöhe (verformter Schotter, sonst Gelände) für Trümmer und das umgestürzte Signal
    boden_dreiecke = []
    for netz in (bett, ast):
        for idx, _, _ in netz.faces:
            for k in range(1, len(idx) - 1):
                boden_dreiecke.append((netz.verts[idx[0]], netz.verts[idx[k]], netz.verts[idx[k + 1]]))

    def boden_hoehe(x, zz):
        h = SCHOTTER_PROFIL[1][1]                                          # Gelände am Bettfuß
        for a, b, c in boden_dreiecke:
            if max(a[0], b[0], c[0]) < x or min(a[0], b[0], c[0]) > x or \
                    max(a[2], b[2], c[2]) < zz or min(a[2], b[2], c[2]) > zz:
                continue
            d = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
            if abs(d) < 1e-12:
                continue
            l1 = ((b[2] - c[2]) * (x - c[0]) + (c[0] - b[0]) * (zz - c[2])) / d
            l2 = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (zz - c[2])) / d
            if l1 >= -1e-9 and l2 >= -1e-9 and l1 + l2 <= 1 + 1e-9:
                h = max(h, l1 * a[1] + l2 * b[1] + (1 - l1 - l2) * c[1])
        return h
    # Schwellen: aus dem intakten Netz neu bauen ist teuer -> die intakten Schwellen-Inseln einzeln behandeln
    sch_netz = sw["netz"]
    inseln = _inseln(sch_netz)
    for k, (idx_v, idx_f) in enumerate(inseln):
        pts = [sch_netz.verts[i] for i in idx_v]
        cx = sum(p[0] for p in pts) / len(pts)
        cz = sum(p[2] for p in pts) / len(pts)
        d = math.hypot(cx - kx, cz - kz) / kr
        rr = random.Random(from_seed * 1000 + k)
        if d < weg_r and rr.random() < 0.8:
            continue                              # weggesprengt
        teil = _teil_aus(sch_netz, idx_v, idx_f)
        # flache Halteplatten (eine Fläche, 12 mm über der Schwelle, intakt trägt sie die Schiene) liegen ohne
        # Schiene auf der Schwelle auf: 9 mm absenken (bleibt sichtbar über dem Beton)
        nutzung = {}
        for idx, _, _ in teil.faces:
            for i in idx:
                nutzung[i] = nutzung.get(i, 0) + 1
        for idx, m, _ in teil.faces:
            if m == "Rust" and len(idx) == 4 and all(nutzung[i] == 1 for i in idx):
                for i in idx:
                    x_, y_, z_ = teil.verts[i]
                    teil.verts[i] = (x_, y_ - 0.009, z_)
        # Krater-Absenkung linear entlang der Schwelle (aus ihren Enden): Schwelle und Halteplatten bleiben
        # aufeinander, auch wenn die Schwelle nur an den Enden Punkte hat
        ea = max(pts, key=lambda p: (p[0] - cx) ** 2 + (p[2] - cz) ** 2)
        eb = max(pts, key=lambda p: (p[0] - ea[0]) ** 2 + (p[2] - ea[2]) ** 2)
        ab = ((eb[0] - ea[0]) ** 2 + (eb[2] - ea[2]) ** 2) or 1.0

        def krater_lin(x, zz, ea=ea, eb=eb, ab=ab):
            t = ((x - ea[0]) * (eb[0] - ea[0]) + (zz - ea[2]) * (eb[2] - ea[2])) / ab
            return _lerp(krater_dy(ea[0], ea[2]), krater_dy(eb[0], eb[2]), min(max(t, 0.0), 1.0))
        if d < 1.2:
            w = math.radians(rr.uniform(-35, 35)) * (1.2 - d)
            kipp = math.radians(rr.uniform(-18, 18)) * (1.2 - d)
            weg_x = (cx - kx) / max(d * kr, 0.1) * rr.uniform(0.2, 0.8) * (1.2 - d)
            weg_z = (cz - kz) / max(d * kr, 0.1) * rr.uniform(0.2, 0.8) * (1.2 - d)
            c, s = math.cos(w), math.sin(w)
            ck, sk = math.cos(kipp), math.sin(kipp)

            def f(p, cx=cx, cz=cz, c=c, s=s, ck=ck, sk=sk, wx=weg_x, wz=weg_z):
                x, y, zz = p[0] - cx, p[1] + 0.26, p[2] - cz
                x, y = x * ck - y * sk, x * sk + y * ck
                x, zz = x * c - zz * s, x * s + zz * c
                nx, nz = x + cx + wx, zz + cz + wz
                return (nx, y - 0.26 + krater_lin(p[0], p[2]) * 0.8, nz)
            teil.abbilden(f)
        else:
            teil.abbilden(lambda p: (p[0], p[1] + krater_lin(p[0], p[2]), p[2]))
        tief_y = min(v[1] for v in teil.verts)
        if tief_y < sohle + 0.005:                   # liegt im Krater auf, nicht unter der Bettunterkante
            teil.abbilden(lambda p, d=sohle + 0.005 - tief_y: (p[0], p[1] + d, p[2]))
        z.anhaengen(teil)
    # Schienen und Zungen: verbiegen (hochgedrückt und seitlich weggeschoben am Kraterrand), Gleis ohne Schotter
    # und Schwellen
    def dicht(weg, u, s0, s1):
        """Stützpunkte alle 0,8 m, wo der Strang den Kraterbereich kreuzt."""
        out = []
        s = s0
        while s < s1:
            x, _, zz = weg.punkt(s, u)
            if math.hypot(x - kx, zz - kz) < kr * 1.25:
                out.append(s)
            s += 1.3 * grob
        return out

    teil = _weiche_schienen(geo, SCHIENE_PROFIL_FERN, SCHIENE_PROFIL_FERN, q["stuetz_bogen"] * 1.6 * grob, farben,
                            dicht)
    teil.anhaengen(teile["Zungen"])

    def biegen(p):
        dx, dz = p[0] - kx, p[2] - kz
        d = math.hypot(dx, dz) / kr
        if d > 1.3:
            return p
        f = (1.3 - d) / 1.3
        hoch = 0.75 * f * f * (1 if dx >= 0 else 0.6)
        seit = 0.55 * f * f
        ln = max(math.hypot(dx, dz), 1e-6)
        return (p[0] + dx / ln * seit, p[1] + hoch + krater_dy(p[0], p[2]) * 0.35, p[2] + dz / ln * seit * 0.4)
    teil.abbilden(biegen)
    z.anhaengen(teil)
    # Signalkopf abgerissen, liegt flach neben dem Mast auf dem Boden (nur Drehungen, kein Spiegeln)
    sig = teile["Weichensignal"].kopie()
    sx, sy, sz = q["signal"]
    seite = 1.0 if sx > 0 else -1.0
    gier = math.radians(25.0) * seite
    cg, sg = math.cos(gier), math.sin(gier)
    sig.abbilden(lambda p: (p[0], -p[2], p[1]))                       # um x gekippt: Tafeln liegen flach
    sig.abbilden(lambda p: (p[0] * cg - p[2] * sg, p[1], p[0] * sg + p[2] * cg))
    (mnx, mny, _), (mxx, _, _) = sig.bbox()
    # Außenkante 2,75 m: in der Hülle (Antrieb) und noch auf der Böschung (der organische Bettfuß franst bis zu
    # 16 cm nach innen aus; weiter außen läge der Kopf getrennt vom Modell auf dem Gelände)
    lx = seite * 2.75 - (mxx if seite > 0 else mnx)
    sig.abbilden(lambda p: (p[0] + lx, p[1] - mny, p[2] + sz - 0.35))
    # liegt auf dem Boden auf (folgt der Böschung, 5 mm eingesunken)
    sig.abbilden(lambda p: (p[0], p[1] + boden_hoehe(p[0], p[2]) - 0.005, p[2]))
    z.anhaengen(sig)
    # Betonbrocken (Reste gesprengter Schwellen): liegen auf dem (verformten) Schotter oder auf dem Gelände

    for k in range({1.0: 5, 1.5: 4}.get(grob, 3)):
        rr = random.Random(from_seed * 7 + k)
        for _ in range(40):                          # nur auf dem Schotterbett (bleibt in der Hülle des Modells)
            w = rr.uniform(0, 2 * math.pi)
            d = rr.uniform(0.9, 1.6) * kr
            bx, bz = kx + math.cos(w) * d, kz + math.sin(w) * d
            if boden_hoehe(bx, bz) > SCHOTTER_PROFIL[1][1] + 0.1:
                break
        gx, gy, gz = rr.uniform(0.18, 0.45), rr.uniform(0.08, 0.14), rr.uniform(0.12, 0.25)
        t = GNetz("b")
        _quader(t, (-gx / 2, 0, -gz / 2), (gx / 2, gy, gz / 2), "ConcreteDark")
        c, s = math.cos(w), math.sin(w)
        t.abbilden(lambda p, c=c, s=s, bx=bx, bz=bz: (p[0] * c - p[2] * s + bx, p[1], p[0] * s + p[2] * c + bz))
        # jede Ecke folgt dem Boden (2 cm eingesunken): liegt auch am Böschungshang auf
        t.abbilden(lambda p: (p[0], p[1] + boden_hoehe(p[0], p[2]) - 0.02, p[2]))
        z.anhaengen(t)
    # Koordinaten wie die Teile: Modell (Ursprung SO)
    return z


def _inseln(netz):
    """Zusammenhängende Teile (über gemeinsame Punkte): [(punkt_indizes, flaechen_indizes)]."""
    eltern = list(range(len(netz.verts)))

    def wurzel(i):
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]
            i = eltern[i]
        return i
    for idx, _, _ in netz.faces:
        a = wurzel(idx[0])
        for i in idx[1:]:
            b = wurzel(i)
            if a != b:
                eltern[b] = a
    gruppen = {}
    for k, (idx, _, _) in enumerate(netz.faces):
        g = gruppen.setdefault(wurzel(idx[0]), (set(), []))
        g[0].update(idx)
        g[1].append(k)
    # Halteplatten hängen nicht an der Schwelle: nach Lage zur nächsten Schwelle zusammenfassen
    liste = [(sorted(v), f) for v, f in gruppen.values()]
    gross = [g for g in liste if len(g[0]) >= 8 and _ausdehnung(netz, g[0]) > 1.0]
    klein = [g for g in liste if g not in gross]
    if not gross:
        return liste
    mitten = [_mitte(netz, g[0]) for g in gross]
    zus = [[set(g[0]), list(g[1])] for g in gross]
    def abstand_xz(i, m):
        """0, wenn m im Grundriss der Schwelle liegt (gedrehte Schwellen: Abstand zur Mittellinie), sonst > 0."""
        x0, z0, ex, ez, lang, quer = achsen[i]
        dx, dz = m[0] - x0, m[1] - z0
        a, b = dx * ex + dz * ez, -dx * ez + dz * ex
        return max(abs(a) - lang, 0.0) ** 2 + max(abs(b) - quer, 0.0) ** 2

    achsen = []
    for g in gross:
        pts = [netz.verts[i] for i in g[0]]
        x0, z0 = _mitte(netz, g[0])
        # Längsrichtung: weitester Punkt von der Mitte
        fp = max(pts, key=lambda p: (p[0] - x0) ** 2 + (p[2] - z0) ** 2)
        ln = max(math.hypot(fp[0] - x0, fp[2] - z0), 1e-9)
        ex, ez = (fp[0] - x0) / ln, (fp[2] - z0) / ln
        lang = max(abs((p[0] - x0) * ex + (p[2] - z0) * ez) for p in pts) + 0.02
        quer = max(abs(-(p[0] - x0) * ez + (p[2] - z0) * ex) for p in pts) + 0.02
        achsen.append((x0, z0, ex, ez, lang, quer))
    for g in klein:
        m = _mitte(netz, g[0])
        k = min(range(len(mitten)), key=lambda i: (abstand_xz(i, m), (mitten[i][0] - m[0]) ** 2 * 0.05
                                                   + (mitten[i][1] - m[1]) ** 2))
        zus[k][0].update(g[0])
        zus[k][1].extend(g[1])
    return [(sorted(v), f) for v, f in zus]


def _mitte(netz, idx):
    return (sum(netz.verts[i][0] for i in idx) / len(idx), sum(netz.verts[i][2] for i in idx) / len(idx))


def _ausdehnung(netz, idx):
    xs = [netz.verts[i][0] for i in idx]
    zs = [netz.verts[i][2] for i in idx]
    return max(max(xs) - min(xs), max(zs) - min(zs))


def _teil_aus(netz, idx_v, idx_f):
    t = GNetz("teil")
    karte = {}
    for i in idx_v:
        karte[i] = t.punkt(netz.verts[i])
    for k in idx_f:
        idx, m, gl = netz.faces[k]
        t.faces.append((tuple(karte[i] for i in idx), m, gl))
        t.uv.append(netz.uv[k])
        t.farben.append(netz.farben[k])
    return t


# ----------------------------------------------------------------------------
# Baupläne für GLB: Teile, Knotenpfade, Knoten ohne Vorlage
# ----------------------------------------------------------------------------
ARTEN_GLB = ("gleis", "gleisjoch", "weiche", "schwelle", "schotterbett")

KNOTEN_STANDARD = {
    "gleis": {"Schienen": "Gleis/Schienen", "Schwellen": "Gleis/Schwellen", "Schotter": "Gleis/Schotter"},
    "gleisjoch": {"Schienen": "Gleisjoch/Schienen", "Schwellen": "Gleisjoch/Schwellen"},
    "weiche": {"Gleis": "Weiche/Gleis", "Zungen": "Weiche/Zungen", "Antrieb": "Weiche/Antrieb",
               "Weichensignal": "Weiche/Weichensignal", "Zerstoert": "Zerstoert",
               "Zunge_L": "Weiche/Zungen/Zunge_L", "Zunge_R": "Weiche/Zungen/Zunge_R",
               "Zungen_Stange": "Weiche/Zungen/Zungen_Stange"},
    "schwelle": {"Schwelle": "Schwelle"},
    "schotterbett": {"Schotter": "Schotter"},
}
LOKALE_TEILE = {"Weichensignal"}      # Geometrie schon im Knotenrahmen (Drehpunkt)


def teile_bauen(art, parameter=None):
    """(teile, info) für ein GLB nach Art."""
    p = dict(parameter or {})
    if art == "gleis":
        return gleis(**p)
    if art == "gleisjoch":
        return gleisjoch(**p)
    if art == "weiche":
        return weiche(p)
    if art == "schwelle":
        t = schwelle(**{k: v for k, v in p.items() if k != "schwelle_y"})
        return {"Schwelle": t}, {"dreiecke": {"Schwelle": t.dreiecke()}}
    if art == "schotterbett":
        laenge = p.pop("laenge", 25.0)
        w = Weg(laenge, p.pop("radius", 0.0), p.pop("seite", "links"))
        t = schotterbett(w, **p)
        return {"Schotter": t}, {"dreiecke": {"Schotter": t.dreiecke()}}
    raise ValueError(f"Unbekannte Art „{art}“ (bekannt: {', '.join(ARTEN_GLB)})")


def _knoten(name, **kw):
    n = {"name": name}
    n.update({k: v for k, v in kw.items() if v is not None})
    return n


def geruest_ohne_vorlage(art, info, parameter=None):
    """Knoten (glTF-JSON) für ein Modell ohne Vorlage: Anschlüsse, Gruppenknoten auf dem Planum, Teilknoten.
    Zustände im Standardformat (``<name>_<zustand>``, extras.zustand, KHR_node_visibility)."""
    p = dict(parameter or {})
    planum = NORM["planum"]
    nodes, wurzeln = [], []

    def add(n, eltern=None):
        nodes.append(n)
        i = len(nodes) - 1
        if eltern is None:
            wurzeln.append(i)
        else:
            nodes[eltern].setdefault("children", []).append(i)
        return i

    for name, a in (info.get("anschluesse") or {}).items():
        add(_knoten(name, translation=a["translation"], rotation=a.get("rotation"),
                    extras={"role": "anschluss", "bend_along": "-z"}))
    if art == "gleis":
        g = add(_knoten("Gleis", translation=[0.0, planum, 0.0],
                        extras={"sleepers": info.get("schwellen"), "layers": "Schotter,Schwellen,Schienen",
                                "piece_len_m": info.get("laenge_m"), "bend_along": "-z"}))
        for t in ("Schienen", "Schotter", "Schwellen"):
            add(_knoten(t), g)
    elif art == "gleisjoch":
        g = add(_knoten("Gleisjoch", extras={"sleepers": info.get("schwellen"), "piece_len_m": info.get("laenge_m"),
                                             "stack_pitch_m": info.get("stapel_teilung_m")}))
        for t in ("Schienen", "Schwellen"):
            add(_knoten(t), g)
    elif art == "weiche":
        q = _weiche_param(p)
        w = add(_knoten("Weiche", translation=[0.0, planum, 0.0], extras={"branch_side": q["art"]}))
        for t in ("Antrieb", "Gleis"):
            add(_knoten(t), w)
        if q["art"] == "y":
            rot = [0.0, 0.0, math.sin(math.pi / 8), math.cos(math.pi / 8)]
        else:
            rot = [0.0, math.sin(math.pi / 4), 0.0, math.cos(math.pi / 4)]
        add(_knoten("Weichensignal", translation=list(q["signal"]), rotation=rot), w)
        add(_knoten("Zungen", extras={"swing_m": abs(q["zungen_hub"])}), w)
        add(_knoten("Weiche_zerstoert", translation=[0.0, planum, 0.0],
                    extras={"zustand": "zerstoert", "ersetzt": "Weiche/Gleis,Weiche/Zungen,Weiche/Weichensignal"},
                    extensions={"KHR_node_visibility": {"visible": False}}))
    elif art == "schwelle":
        add(_knoten("Schwelle"))
    elif art == "schotterbett":
        add(_knoten("Schotter", translation=[0.0, planum, 0.0]))
    j = {"asset": {"version": "2.0", "generator": "Knet-O-MatI bausteine_gleis"}, "scene": 0,
         "scenes": [{"nodes": wurzeln}], "nodes": nodes}
    if any("extensions" in n for n in nodes):
        j["extensionsUsed"] = ["KHR_node_visibility"]
    return j


def knoten_ohne_vorlage(art):
    m = dict(KNOTEN_STANDARD[art])
    if art == "weiche":
        m["Zerstoert"] = "Weiche_zerstoert"
    return m


def _glatt_schritt(t):
    return t * t * (3 - 2 * t)


def clips_weiche(j, bin_, parameter=None, dauer=2.0, bilder=48, zinfo=None):
    """Clips der Weiche anlegen (ersetzt vorhandene Animationen): Zungen bewegen, Signal drehen. Links/rechts:
    Weiche_Gerade/Weiche_Abzweig; Y: Weiche_Rechts/Weiche_Links. Je Clip ``dauer`` s, erster Frame = Gegenlage,
    letzter = benannte Endlage. Signal: von der Ruhedrehung des Knotens zur anderen Stellung. Zungen: mit ``zinfo``
    (Bewegung „drehen“) drehen Zunge_L/Zunge_R um ihre Wurzel und die Zungen_Stange verschiebt sich, sonst wird der
    Knoten Zungen quer verschoben (bis 25.12.)."""
    import struct
    q = _weiche_param(parameter or {})
    pf = {}
    for i, n in enumerate(j["nodes"]):
        pf[n.get("name")] = i
    zi, si = pf.get("Zungen"), pf.get("Weichensignal")      # fehlende Knoten: deren Kanäle entfallen
    ruhe_rot = j["nodes"][si].get("rotation", [0.0, 0.0, 0.0, 1.0]) if si is not None else [0.0, 0.0, 0.0, 1.0]
    vers = q["zungen_versatz"]
    drehen = bool(zinfo) and zinfo.get("bewegung") == "drehen" and all(t in pf for t in ZUNGEN_TEILE)
    if q["art"] == "y":
        andere = [0.0, 0.0, -ruhe_rot[2], ruhe_rot[3]]          # gespiegelte Neigung um Z
        namen = ("Weiche_Rechts", "Weiche_Links")
    else:
        andere = [0.0, 0.0, 0.0, 1.0]
        namen = ("Weiche_Gerade", "Weiche_Abzweig")

    def slerp(a, b, t):
        d = sum(x * y for x, y in zip(a, b))
        if d < 0:
            b, d = [-x for x in b], -d
        if d > 0.9995:
            r = [x + (y - x) * t for x, y in zip(a, b)]
        else:
            w = math.acos(d)
            r = [(math.sin((1 - t) * w) * x + math.sin(t * w) * y) / math.sin(w) for x, y in zip(a, b)]
        ln = math.sqrt(sum(x * x for x in r))
        return [x / ln for x in r]

    def acc(daten, typ, n_comp, mn=None, mx=None):
        nonlocal bin_
        while len(bin_) % 4:
            bin_ += b"\0"
        off = len(bin_)
        bin_ += struct.pack("<%df" % len(daten), *daten)
        j.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": off, "byteLength": 4 * len(daten)})
        a = {"bufferView": len(j["bufferViews"]) - 1, "componentType": 5126, "count": len(daten) // n_comp,
             "type": typ}
        if mn is not None:
            a["min"], a["max"] = mn, mx
        j.setdefault("accessors", []).append(a)
        return len(j["accessors"]) - 1

    zeiten = [dauer * k / bilder for k in range(bilder + 1)]
    t_acc = acc(zeiten, "SCALAR", 1, [0.0], [dauer])
    anims = []
    for name, hin in ((namen[0], True), (namen[1], False)):
        kanaele = {}                     # (knoten, pfad) -> werte
        for t in zeiten:
            f = _glatt_schritt(t / dauer)
            f = f if hin else 1 - f
            if si is not None:
                kanaele.setdefault((si, "rotation"), []).extend(slerp(ruhe_rot, andere, f))
            if drehen:
                st = zungen_stellung(zinfo, vers * f)
                for k in ("L", "R"):
                    kanaele.setdefault((pf["Zunge_" + k], "rotation"), []).extend(marker_drehung(st[k]))
                kanaele.setdefault((pf["Zungen_Stange"], "translation"), []).extend([st["stange_dx"], 0.0, 0.0])
            elif zi is not None:
                kanaele.setdefault((zi, "translation"), []).extend([vers * f, 0.0, 0.0])
        samplers, channels = [], []
        for (knoten, pfad), werte in kanaele.items():
            a_out = acc(werte, "VEC4" if pfad == "rotation" else "VEC3", 4 if pfad == "rotation" else 3)
            samplers.append({"input": t_acc, "output": a_out, "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": knoten, "path": pfad}})
        anims.append({"name": name, "samplers": samplers, "channels": channels})
    j["animations"] = anims
    return bin_


ZUNGEN_TEILE = ("Zunge_L", "Zunge_R", "Zungen_Stange")


def zungen_knoten_anlegen(j, zungen_index, zinfo, q):
    """Unter dem Knoten Zungen die Knoten Zunge_L und Zunge_R (Drehpunkt = Zungenwurzel, Ruhedrehung = Stellung in
    Ruhe; Geometrie im Knoten = anliegende Lage) und Zungen_Stange anlegen; das Netz von Zungen entfällt (die Teile
    hängen an den Kindern). Vorhandene Kinder gleichen Namens werden neu gesetzt. Notiz am Knoten Zungen."""
    n_z = j["nodes"][zungen_index]
    n_z.pop("mesh", None)
    kinder = {j["nodes"][c].get("name"): c for c in n_z.get("children", [])}
    vers = q["zungen_versatz"]
    for teil in ZUNGEN_TEILE:
        knoten = {"name": teil}
        if teil != "Zungen_Stange":
            k = teil[-1]
            wx, wz = zinfo["wurzel_" + k]
            offen = zungen_winkel(zinfo["spitze_" + k], zinfo["wurzel_" + k], abs(vers) * (1 if k == "L" else -1))
            knoten["translation"] = [round(wx, 6), 0.0, round(wz, 6)]
            knoten["rotation"] = [round(c, 9) for c in marker_drehung(zinfo["ruhe_winkel_" + k])]
            knoten["extras"] = {"pivot": "Zungenwurzel (fest an der Zwischenschiene)", "anliegend_rad": 0.0,
                                "offen_rad": round(offen, 6)}
        else:
            knoten["extras"] = {"note": "verschiebt sich in x mit den Zungen"}
        if teil in kinder:
            alt = j["nodes"][kinder[teil]]
            alt.clear()
            alt.update(knoten)
        else:
            _knoten_anhaengen(j, knoten, zungen_index)
    ex = n_z.setdefault("extras", {})
    if q["art"] == "y":
        ruhe = "links (rechte Zunge liegt an, Fahrweg nach Anschluss_B_L)"
        clip = "Weiche_Rechts: linke Zunge legt sich an (Fahrweg nach Anschluss_C_R), Weiche_Links zurück"
    else:
        ruhe = "Abzweig (Zunge des Zweigs liegt an)"
        clip = "Weiche_Gerade: die andere Zunge legt sich an, Weiche_Abzweig zurück"
    ex["note"] = (f"Grundstellung = {ruhe}; {clip}. Zunge_L/Zunge_R drehen um ihre Wurzel (Spitze um swing_m), "
                  f"Zungen_Stange verschiebt sich mit, Weichensignal dreht im selben Clip.")


def _knoten_anhaengen(j, knoten, eltern_index):
    nodes = j.setdefault("nodes", [])
    nodes.append(knoten)
    nodes[eltern_index].setdefault("children", []).append(len(nodes) - 1)
    return len(nodes) - 1


# ----------------------------------------------------------------------------
# Registrierung in bausteine.py (ein Objekt je Baustein)
# ----------------------------------------------------------------------------
STANDARD_BAUSTEINE = {
    "gleis_schiene": {"laenge": 25.0, "radius": 0.0, "seite": "links", "u": 0.0, "stuetz": 2.5, "detail": "voll",
                      "kappen": False, "kollision": False, "name": "Schiene"},
    "gleis_schwelle": {"art": "beton", "detail": "voll", "platten": "voll", "seed": 0, "nummer": 0,
                       "material": None, "platten_material": "SteelDark", "varianten": True, "kollision": False,
                       "name": "Schwelle"},
    "schotterbett": {"laenge": 25.0, "radius": 0.0, "seite": "links", "variante": "sauber", "stuetz": 2.5,
                     "zusatz": [-1.15, -0.5, 0.5, 1.15], "seed": 0, "kollision": False, "name": "Schotter"},
    "gleis": {"laenge": 25.0, "radius": 0.0, "seite": "links", "schwelle_art": "beton", "detail": "voll",
              "schotter": True, "schotter_variante": "sauber", "seed": 0, "kollision": False, "name": "Gleis"},
    "gleisjoch": {"laenge": 12.5, "schwelle_art": "beton", "detail": "voll", "seed": 0, "versatz": 0.0,
                  "laschen": True, "kollision": False, "name": "Gleisjoch"},
    "weiche": dict({k: v for k, v in WEICHE_STANDARD.items()}, kollision=False, name="Weiche",
                   teile=["Gleis", "Zungen", "Antrieb"]),
}
URSPRUNG_BAUSTEINE = {
    "gleis_schiene": "SO in Gleismitte; Strang bei u, von z = +L/2 (A) nach −L/2 (B)",
    "gleis_schwelle": "Schwellenmitte auf SO-Höhe (Unterkante bei −0,34)",
    "schotterbett": "SO in Gleismitte (Bett unter dem Planum-Ursprung)",
    "gleis": "SO in Gleismitte, Modul von z = +L/2 (A) nach −L/2 (B)",
    "gleisjoch": "SO in Jochmitte, Enden bei z = ±L/2",
    "weiche": "SO in Gleismitte am Stamm, A bei z = +L/2",
}


class _BausteinNetz:
    """Netz in Blender-Achsen für bausteine.netz_zu_objekt (mit UV und Farben)."""

    def __init__(self, g):
        self.name = g.name
        self.verts = [(v[0], -v[2], v[1]) for v in g.verts]
        self.materialien = g.materialien
        self.faces = [(idx, self.materialien.index(m), gl) for idx, m, gl in g.faces]
        self.uv = g.uv
        self.farben = g.farben
        self.scharf = set()

    def dreiecke(self):
        return sum(len(f[0]) - 2 for f in self.faces)

    def bbox(self):
        mn = [min(v[i] for v in self.verts) for i in range(3)]
        mx = [max(v[i] for v in self.verts) for i in range(3)]
        return mn, mx


def _anker(info):
    anker, richtung = {}, {}
    for k, a in (info.get("anschluesse") or {}).items():
        x, y, z = a["translation"]
        anker[k] = (x, -z, y)
        q = a.get("rotation") or [0, 0, 0, 1]
        th = 2 * math.atan2(q[1], q[3])
        d = (-math.sin(th), 0.0, -math.cos(th)) if k != "Anschluss_A" else (0.0, 0.0, 1.0)
        richtung[k] = (d[0], -d[2], d[1])
    if not anker:
        anker["ursprung"] = (0.0, 0.0, 0.0)
        richtung["ursprung"] = (0.0, 0.0, 1.0)
    return anker, richtung


def _baustein(art):
    def bauen(p):
        q = {k: v for k, v in p.items() if k not in ("_oben", "kollision", "name")}
        if art == "gleis_schiene":
            prof = SCHIENE_PROFIL if q.pop("detail") == "voll" else SCHIENE_PROFIL_FERN
            w = Weg(q["laenge"], q.pop("radius"), q.pop("seite"))
            g = schiene(q["laenge"], q["u"], stuetz=q["stuetz"], profil=prof, kappen=q["kappen"], weg=w)
            info = {"laenge_m": q["laenge"]}
        elif art == "gleis_schwelle":
            g = schwelle(q["art"], q["detail"], q["seed"], q["nummer"], platten=q["platten"], material=q["material"],
                         platten_material=q["platten_material"], varianten=q["varianten"])
            info = {}
        elif art == "schotterbett":
            w = Weg(q["laenge"], q["radius"], q["seite"])
            g = schotterbett(w, q["stuetz"], zusatz=q["zusatz"], variante=q["variante"], seed=q["seed"])
            info = {"laenge_m": q["laenge"]}
        elif art == "gleis":
            teile, info = gleis(**q)
            g = _zusammen("Gleis", *teile.values())
        elif art == "gleisjoch":
            teile, info = gleisjoch(**q)
            g = _zusammen("Gleisjoch", *teile.values())
        else:
            wahl = q.pop("teile")
            teile, info = weiche(q)
            g = _zusammen("Weiche", *(teile[t] for t in wahl if t in teile and t not in LOKALE_TEILE))
        g.name = p["name"]
        anker, richtung = _anker(info)
        info = dict(info, dreiecke_gesamt=g.dreiecke())
        return _BausteinNetz(g), None, anker, richtung, info, []
    return bauen


def objekt_aus_gnetz(g, name, mod=None, lokal=None):
    """Blender-Objekt aus einem GNetz (Dateiachsen -> Blender), UV-Schicht „UVMap“ und Farbschicht „Col“
    (Ecken). ``lokal``: Funktion auf die Punkte (Dateiachsen) vorher, z. B. in den Knotenrahmen."""
    import bmesh
    import bpy
    mod = mod or bs
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    pts = [lokal(v) for v in g.verts] if lokal else g.verts
    bv = [bm.verts.new((p[0], -p[2], p[1])) for p in pts]
    uvl = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.float_color.new("Col")
    mats = g.materialien
    for (idx, m, gl), uv, fa in zip(g.faces, g.uv, g.farben):
        try:
            f = bm.faces.new([bv[i] for i in idx])
        except ValueError:
            continue
        f.material_index = mats.index(m)
        f.smooth = gl
        for n, lo in enumerate(f.loops):
            if uv is not None:
                lo[uvl].uv = uv[n]
            c = fa[n]
            lo[col] = (c[0], c[1], c[2], 1.0)
    bm.to_mesh(me)
    bm.free()
    for mn in mats:
        me.materials.append(mod._material(mn))
    me.color_attributes.active_color = me.color_attributes.get("Col")
    try:
        me.color_attributes.render_color_index = me.color_attributes.active_color_index
    except Exception:  # noqa: BLE001
        pass
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def _netz_zu_objekt_farbe(netz, extras, mod):
    g = GNetz(netz.name)
    g.verts = [(v[0], v[2], -v[1]) for v in netz.verts]
    g.faces = [(idx, netz.materialien[m], gl) for idx, m, gl in netz.faces]
    g.uv, g.farben = netz.uv, netz.farben
    o = objekt_aus_gnetz(g, netz.name, mod)
    o["knetomati"] = mod._json_sauber(extras)
    return o


def registrieren(mod):
    """In bausteine.py einhängen: Standardwerte, Bauer, Ursprung, Materialien, Objekt mit Farben."""
    global bs
    bs = mod
    import bausteine_strecke
    if bausteine_strecke.zug_ringe is None:
        bausteine_strecke.registrieren(mod)
    mod.STANDARD.update(STANDARD_BAUSTEINE)
    mod.BAUER.update({k: _baustein(k) for k in STANDARD_BAUSTEINE})
    mod.URSPRUNG.update(URSPRUNG_BAUSTEINE)
    for k, v in MATERIALIEN_GLEIS.items():
        mod.MATERIALIEN.setdefault(k, v)
    if not getattr(mod, "_gleis_farbe", False):
        orig = mod.netz_zu_objekt

        def netz_zu_objekt(netz, extras):
            if isinstance(netz, _BausteinNetz):          # nur eigene Netze; andere Bausteine unverändert
                return _netz_zu_objekt_farbe(netz, extras, mod)
            return orig(netz, extras)
        mod.netz_zu_objekt = netz_zu_objekt
        mod._gleis_farbe = True


# ----------------------------------------------------------------------------
# GLB bauen (Blender): Teile in Knoten einer Vorlage oder eines neuen Gerüsts
# ----------------------------------------------------------------------------
def _matrix_inv_fn(M):
    import numpy as np
    Mi = np.linalg.inv(np.asarray(M, float))

    def f(p):
        v = Mi @ np.array([p[0], p[1], p[2], 1.0])
        return (float(v[0]), float(v[1]), float(v[2]))
    return f


def glb_bauen(spec):
    """spec: {art, parameter, ausgabe, vorlage (optional), knoten (optional {teil: pfad}), teile_weglassen}.
    Mit Vorlage bleiben deren Knoten, Pivots, extras, Clips und Materialien erhalten; nur die Netze der
    zugeordneten Knoten werden ersetzt. Rückgabe: Info mit Dreiecken je Teil und Knoten."""
    import tempfile
    import bpy
    import _glb_bau as gb
    art = spec["art"]
    parameter = spec.get("parameter") or {}
    teile, info = teile_bauen(art, parameter)
    for t in spec.get("teile_weglassen") or []:
        teile.pop(t, None)
    vorlage = spec.get("vorlage")
    if vorlage:
        j, bin_ = gb.lesen(vorlage)
        knoten = dict(KNOTEN_STANDARD[art])
    else:
        j, bin_ = geruest_ohne_vorlage(art, info, parameter), bytearray()
        knoten = knoten_ohne_vorlage(art)
    knoten.update(spec.get("knoten") or {})
    zinfo = (info.get("zungen") or {}) if art == "weiche" else {}
    drehen = zinfo.get("bewegung") == "drehen"
    if drehen and ("Zungen" not in teile or knoten.get("Zungen") not in gb.pfade(j)):
        # Zungen weggelassen oder kein Knoten Zungen in der Vorlage: wie bisher ohne eigene Zungenknoten
        drehen = False
        for t in ZUNGEN_TEILE:
            teile.pop(t, None)
    if drehen:
        # Zungen drehen um ihre Wurzel: Kinder unter dem Knoten Zungen, dessen eigenes Netz entfällt
        pf0 = gb.pfade(j)
        zungen_knoten_anlegen(j, pf0[knoten["Zungen"]], zinfo, _weiche_param(parameter))
        for t in ZUNGEN_TEILE:
            knoten[t] = knoten["Zungen"] + "/" + t
        teile.pop("Zungen", None)
    else:
        for t in ZUNGEN_TEILE:
            knoten.pop(t, None)
            teile.pop(t, None)
    pf = gb.pfade(j)
    W = gb.welt(j)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    zuordnung = {}
    fehlt = []
    for k, (teil, g) in enumerate(teile.items()):
        pfad = knoten.get(teil)
        if pfad is None or pfad not in pf:
            fehlt.append(teil)
            continue
        i = pf[pfad]
        lokal = None if teil in LOKALE_TEILE else _matrix_inv_fn(W[i])
        name = f"KNT_{k}"
        objekt_aus_gnetz(g, name, lokal=lokal)
        zuordnung[name] = (i, teil, pfad)
    tmp = os.path.join(tempfile.mkdtemp(prefix="gleis_"), "teile.glb")
    bpy.ops.object.select_all(action="DESELECT")
    for o in bpy.context.scene.objects:
        o.select_set(True)
    kw = dict(filepath=tmp, export_format="GLB", use_selection=True, export_yup=True, export_apply=False)
    eig = bpy.ops.export_scene.gltf.get_rna_type().properties
    if "export_normals" in eig:
        kw["export_normals"] = True
    if "export_vertex_color" in eig:
        kw["export_vertex_color"] = "ACTIVE"
    bpy.ops.export_scene.gltf(**kw)
    qj, qb = gb.lesen(tmp)
    mesh_von = gb.mesh_nach_name(qj)
    cache = {}
    for name, (i, teil, pfad) in zuordnung.items():
        if name not in mesh_von:
            continue
        mi = gb.netz_uebernehmen(j, bin_, qj, qb, mesh_von[name], cache, name=pfad.split("/")[-1])
        j["nodes"][i]["mesh"] = mi
    if art == "weiche" and (not vorlage or drehen):
        # ohne Vorlage: Clips neu; mit Vorlage und drehenden Zungen: Clips ersetzen (Namen und Zeiten wie die
        # Spielvorgabe: je Zielstellung 2 s, letzter Frame = benannte Endlage, erster = Gegenlage)
        bin_ = clips_weiche(j, bin_, parameter, zinfo=zinfo if drehen else None)
    neu_bin = gb.aufraeumen(j, bin_)
    gb.schreiben(spec["ausgabe"], j, neu_bin)
    info = dict(info, datei=spec["ausgabe"], knoten={t: p for _, t, p in zuordnung.values()}, nicht_zugeordnet=fehlt,
                vorlage=vorlage)
    return info


# ----------------------------------------------------------------------------
# Oberfläche (ohne Blender, App-Python): Patina-Vertexschicht + kachelnde Detailtexturen
# ----------------------------------------------------------------------------
OBERFLAECHE_TEXTUREN = {"Ballast": "schotter", "BallastBewachsen": "schotter", "Rust": "rost", "Concrete": "beton",
                        "Wood": "holz"}
OBERFLAECHE_GROESSE = {"schotter": 2048, "rost": 1024, "beton": 2048, "holz": 1024}
HOLZ_SCHWELLE_SRGB = (64, 51, 41)        # imprägnierte (teerölgetränkte) Holzschwelle, dunkelbraun


def holz_schwelle_textur(groesse=1024, kachel_m=SCHWELLE_UV_KACHEL, seed=1, basis_srgb=HOLZ_SCHWELLE_SRGB,
                        verwittert=0.0, spur_mitte=0.836):
    """Kachelnde Textur einer imprägnierten Holzschwelle (für die Schwellen-UV: u = x/3 + 0,5 längs, v quer), nahtlos
    in beiden Richtungen: Fasern als gestrecktes Rauschen entlang u, dunklere Spätholzstreifen, wenige Äste (entlang
    der Faser gestreckt), Trockenrisse entlang der Faser, Teerölbraun mit leichten Wolken. Ohne Lagebezug
    (Druckstellen und Schmutz stehen in der Vertexfarbe).
    ``verwittert`` (0..1, Standard 0 = unverändert): alter, benutzter Balken – mehr, breitere und tiefere Risse,
    ausgewaschene silbergraue Stellen, wo das Teeröl fehlt, frische glänzende Teerflecken, ausgewaschene Faserrillen
    (Höhe) und Rostfahnen unter den Unterlagsplatten (Bänder bei u = Kachelmitte ± ``spur_mitte``, wie die Rostfahnen
    der Betonschwelle)."""
    import numpy as np
    import detail_texturen as dt
    n = int(groesse)
    rng = np.random.default_rng(seed)
    k = float(kachel_m)
    faser = dt.rauschen(n, n, 4, 220, seed, 3)
    streifen = dt.rauschen(n, n, 3, 46, seed + 1, 2)
    spaet = dt._glatt(0.55, 0.75, streifen)
    wolke = dt.rauschen(n, n, 3, 5, seed + 2, 3)
    fein = dt.rauschen(n, n, 60, 300, seed + 3, 2)
    v_m = (np.arange(n) + 0.5) / n * k                       # Bildzeile -> Meter quer
    u_m = (np.arange(n) + 0.5) / n * k
    U, V = np.meshgrid(u_m, v_m)
    dunkel = np.zeros((n, n))
    hoehe = 0.0003 * (faser - 0.5) - 0.0002 * spaet
    for _ in range(9):                                       # Äste
        au, av = rng.uniform(0, k), rng.uniform(0, k)
        r = rng.uniform(0.008, 0.02)
        du = (U - au + k / 2) % k - k / 2
        dv = (V - av + k / 2) % k - k / 2
        d = np.sqrt((du / rng.uniform(1.6, 2.4)) ** 2 + dv ** 2)
        dunkel = np.maximum(dunkel, 0.7 * (1 - dt._glatt(r * 0.6, r, d)))
        dunkel = np.maximum(dunkel, 0.25 * np.exp(-((d - r) / (r * 0.35)) ** 2))
    for _ in range(26):                                      # Trockenrisse entlang der Faser
        av, au = rng.uniform(0, k), rng.uniform(0, k)
        lg = rng.uniform(0.12, 0.7)
        du = (U - au + k / 2) % k - k / 2
        welle = 0.004 * np.sin(du / rng.uniform(0.05, 0.12) + rng.uniform(0, 6.3))
        dv = np.abs(((V - av + k / 2) % k - k / 2) - welle)
        lauf = dt._glatt(-lg / 2, -lg / 2 + 0.05, du) * (1 - dt._glatt(lg / 2 - 0.05, lg / 2, du))
        breite = k / n * rng.uniform(0.8, 1.8)
        riss = (1 - dt._glatt(0.0, breite, dv)) * lauf
        dunkel = np.maximum(dunkel, 0.75 * riss)
        hoehe = hoehe - 0.002 * riss
    vw = float(verwittert)
    if vw > 0:
        # Maßstab: eine Schwelle zeigt nur 0,25 m (Oberseite) bzw. 0,16 m (Seite) der 3-m-Kachel quer – die
        # Alterungsmerkmale sind deshalb quer klein (Wolken ~8 cm, Risse dicht), sonst wirkt der Balken einfarbig
        for _ in range(int(round(110 * vw))):                # zusätzliche, breite Schwundrisse (Alter)
            av, au = rng.uniform(0, k), rng.uniform(0, k)
            lg = rng.uniform(0.25, 1.4)
            du = (U - au + k / 2) % k - k / 2
            welle = 0.006 * np.sin(du / rng.uniform(0.06, 0.16) + rng.uniform(0, 6.3))
            dv = np.abs(((V - av + k / 2) % k - k / 2) - welle)
            lauf = dt._glatt(-lg / 2, -lg / 2 + 0.12, du) * (1 - dt._glatt(lg / 2 - 0.12, lg / 2, du))
            breite = k / n * rng.uniform(1.5, 4.5) * (0.5 + vw)
            riss = (1 - dt._glatt(0.0, breite, dv)) * lauf
            dunkel = np.maximum(dunkel, 0.85 * riss)
            hoehe = hoehe - 0.004 * riss
        # ausgewaschene Faserrillen: grobe Fasern als Höhe (Normalenkarte), weiche Holzteile tiefer
        faser_grob = dt.rauschen(n, n, 6, 90, seed + 7, 3)
        hoehe = hoehe - 0.0016 * vw * dt._glatt(0.4, 0.8, faser_grob) - 0.0008 * vw * spaet
    basis = dt.srgb_zu_linear(np.array(basis_srgb) / 255.0)
    f = (0.78 + 0.34 * faser) * (1.0 - 0.22 * spaet) * (0.9 + 0.2 * wolke) * (0.94 + 0.12 * fein) * (1 - dunkel)
    f = f / max(float(f.mean()), 1e-6)
    warm = (0.97 + 0.06 * wolke)[..., None] * np.array([1.0, 0.985, 0.96])        # Teeröl: Wolken leicht wärmer
    rgb = np.clip(basis[None, None, :] * f[..., None] * warm, 0.0, 1.0)
    rau = np.clip(0.82 + 0.08 * spaet - 0.06 * (1 - dunkel) * wolke, 0.5, 1.0)
    if vw > 0:
        # ausgewaschen: Teeröl fehlt, Holz vergraut (silbergrau, faserig); in Rissen bleibt es dunkel
        aus = dt._glatt(0.45, 0.75, dt.rauschen(n, n, 16, 40, seed + 8, 4)) * (0.55 + 0.45 * faser) * vw
        aus = aus * (1 - dunkel)
        grau = dt.srgb_zu_linear(np.array([112, 106, 98]) / 255.0) * (0.8 + 0.4 * faser)[..., None]
        rgb = rgb * (1 - 0.75 * aus[..., None]) + grau * 0.75 * aus[..., None]
        rau = np.clip(rau + 0.1 * aus, 0.5, 1.0)
        # frische Teerflecken: fast schwarz, glänzender
        teer = dt._glatt(0.64, 0.8, dt.rauschen(n, n, 20, 36, seed + 9, 4)) * vw
        teer_f = dt.srgb_zu_linear(np.array([26, 21, 17]) / 255.0)
        rgb = rgb * (1 - 0.8 * teer[..., None]) + teer_f * 0.8 * teer[..., None]
        rau = np.clip(rau - 0.35 * teer, 0.35, 1.0)
        # Rostfahnen unter den Unterlagsplatten (laufen über die Oberseite und die Seiten nach unten)
        for u0 in (k / 2 - spur_mitte, k / 2 + spur_mitte):
            d = np.abs(((U - u0) + k / 2) % k - k / 2)
            wackel = (dt.rauschen(n, n, 3, 11, seed + 10, 3) - 0.5) * 0.12
            band = 1 - dt._glatt(0.12, 0.26, d + wackel)
            band = band * (0.4 + 0.6 * dt._glatt(0.3, 0.7, dt.rauschen(n, n, 14, 6, seed + 11, 3))) * vw
            rost = dt.srgb_zu_linear(np.array([112, 58, 30]) / 255.0) * (0.75 + 0.5 * fein)[..., None]
            rgb = rgb * (1 - 0.6 * band[..., None]) + rost * 0.6 * band[..., None]
        rgb = np.clip(rgb, 0.0, 1.0)
    return {"name": "holz_schwelle", "rgb": rgb, "rauheit": rau, "metall": np.zeros((n, n)), "hoehe": hoehe,
            "kachel_m": (k, k)}


SCHOTTER_FARBEN_BUNT = [(98, 98, 100), (124, 120, 114), (128, 120, 110), (108, 97, 90), (72, 72, 74), (146, 142, 136),
                        (120, 106, 92), (100, 104, 108)]
SCHOTTER_GEWICHTE_BUNT = [0.2, 0.2, 0.12, 0.08, 0.14, 0.1, 0.06, 0.1]


def schotter_textur(groesse=2048, kachel_m=5.0, seed=1, baender=(), helligkeit=1.0, korn_m=0.058,
                    steinhoehe_m=0.032, fugen=0.12, schleier=0.5):
    """Gleisschotter mit gut erkennbaren Einzelsteinen (Nachfolger von ``detail_texturen.schotter`` für den Gleis-
    Baukasten): gebrochene Steine in zwei Korngrößen mit kräftigeren Farbunterschieden (Granit, Basalt, Porphyr,
    rostfleckige und helle Steine), tiefere dunkle Fugen, weniger Staubschleier (``schleier`` = Anteil des bisherigen
    Schleiers), höhere Steine für die Normalenkarte, dazu großflächige Farbwolken (Erde, Rost, Staub) statt einer
    gleichmäßigen Fläche. Keine gerichteten Schatten (nur Hohlraum zur Fuge). ``baender`` wie bei
    ``detail_texturen.schotter`` (Ölstreifen, Bremsstaub). Kachelt nahtlos."""
    import numpy as np
    import detail_texturen as dt
    h = w = int(groesse)
    n = max(4, int(round(kachel_m / korn_m)))
    hg, kg, idg, fg, seite_g = dt._steine(h, w, n, seed, 0.3, 0.28)
    nk = int(round(n * 2.2))
    hk, kk, idk, fk, seite_k = dt._steine(h, w, nk, seed + 31, 0.3, 0.2)
    klein = (hk * 0.55 > hg) & (fk > 0.05)
    hoehe = np.where(klein, hk * 0.55, hg)
    form = np.where(klein, fk, fg)
    kante = np.where(klein, kk, kg)
    seite = np.where(klein, seite_k, seite_g)
    rgb_g, _ = dt._palette(idg, SCHOTTER_FARBEN_BUNT, SCHOTTER_GEWICHTE_BUNT, seed + 11)
    rgb_k, _ = dt._palette(idk, SCHOTTER_FARBEN_BUNT, SCHOTTER_GEWICHTE_BUNT, seed + 12)
    rgb = np.where(klein[..., None], rgb_k * 0.9, rgb_g)
    korn = dt.rauschen(h, w, n * 5.0, n * 5.0, seed + 5, 2)
    rgb *= (0.8 + 0.4 * korn)[..., None]
    rgb *= np.where(seite, 1.06, 0.9)[..., None]                       # zwei Bruchflächen je Stein
    hohlraum = (0.45 + 0.55 * dt._glatt(0.0, 0.7, hoehe)) * (0.75 + 0.25 * dt._glatt(0.05, 0.9, kante))
    rgb *= hohlraum[..., None]
    fbreite = fugen * (0.35 + 1.4 * dt.rauschen(h, w, 9, 9, seed + 21, 3) ** 1.5)
    fuge = 1.0 - dt._glatt(fbreite * 0.2, fbreite, kante)
    hohl = dt._glatt(0.6, 0.78, dt.rauschen(h, w, n * 0.45, n * 0.45, seed + 23, 3)) * (1 - dt._glatt(0.15, 0.45, kante))
    fuge = np.maximum(fuge, hohl)
    sprenkel = dt.rauschen(h, w, n * 3.0, n * 3.0, seed + 3, 2)
    fein = dt.srgb_zu_linear(np.array([30, 27, 24]) / 255.0) * (0.6 + 0.8 * sprenkel)[..., None]
    rgb = rgb * (1 - fuge[..., None]) + fein * fuge[..., None]
    # großflächige Farbwolken (nahtlos): Erde/Staub hell-warm, Rost rotbraun, feuchte dunkle Stellen
    staub = dt.rauschen(h, w, 5, 5, seed + 13, 4)
    erde = dt._glatt(0.55, 0.85, dt.rauschen(h, w, 3, 3, seed + 41, 4))
    rostw = dt._glatt(0.6, 0.85, dt.rauschen(h, w, 4, 4, seed + 43, 4))
    rgb *= (0.88 + 0.24 * staub)[..., None]
    schleier_f = dt.srgb_zu_linear(np.array([116, 106, 92]) / 255.0)
    sm = ((0.18 + 0.22 * staub) * schleier + 0.18 * erde)[..., None] * (0.55 + 0.45 * fuge[..., None])
    rgb = rgb * (1 - sm) + schleier_f * sm
    rost_f = dt.srgb_zu_linear(np.array([104, 62, 40]) / 255.0)
    rm = (0.15 * rostw * (0.4 + 0.6 * (1 - form)))[..., None]
    rgb = rgb * (1 - rm) + rost_f * rm
    hoehe = (hoehe * (1 - fuge) + 0.04 * sprenkel * fuge) * steinhoehe_m
    rau = 0.88 + 0.1 * korn
    for k, b in enumerate(baender):
        m = dt._band_maske(w, h, kachel_m, b, seed + 100 + k)
        if b.art == "oel":
            tief = 1.0 - 0.5 * dt._glatt(0.1, 0.8, hoehe / steinhoehe_m)
            mm = np.clip(m * (0.65 + 0.6 * tief), 0, 1)[..., None]
            oel = dt.srgb_zu_linear(np.array([30, 25, 20]) / 255.0) * (0.8 + 0.4 * korn)[..., None]
            rgb = rgb * (1 - 0.9 * mm) + oel * 0.9 * mm
            rau = rau - 0.3 * mm[..., 0]
        elif b.art == "rost":
            mm = (m * (0.5 + 0.5 * (1 - form)))[..., None]
            rostf = dt.srgb_zu_linear(np.array([92, 58, 38]) / 255.0) * (0.8 + 0.4 * sprenkel)[..., None]
            rgb = rgb * (1 - 0.6 * mm) + rostf * 0.6 * mm
        elif b.art == "staub":
            mm = m[..., None]
            staubf = dt.srgb_zu_linear(np.array([140, 128, 110]) / 255.0)
            rgb = rgb * (1 - 0.35 * mm) + staubf * 0.35 * mm
        else:
            raise ValueError(f"Band-Art {b.art!r}: oel | rost | staub")
    rgb = np.clip(rgb * helligkeit, 0, 1)
    return {"name": "schotter", "rgb": rgb, "rauheit": np.clip(rau, 0.3, 1.0), "metall": np.zeros((h, w)),
            "hoehe": hoehe, "kachel_m": (kachel_m, kachel_m)}


def oberflaeche_regeln():
    """Patina-Regeln für Gleisteile: Schienenkopf blank (aus), Schotter ohne Vertexschicht (Körnung, Öl und
    Bremsstaub in der Detailtextur, Schulter/Fuß schon in der Vertexfarbe des Baukastens), sonst Vertexschicht
    **ohne Verfeinern** – die Dreieckszahl bleibt gleich (Budget je Zustand)."""
    ohne = {"art": "aus"}
    return {"SteelWorn": ohne, "Ballast": ohne, "BallastBewachsen": ohne,
            "Rust": {"staerke": 0.8, "verfeinern": False},
            "Concrete": {"staerke": 1.0, "verfeinern": False},
            "_standard": {"staerke": 0.8, "verfeinern": False}}


def schotter_baender(spur_mitte=0.836, oel=1.0, bremsstaub=0.7):
    """Quer-Bänder der Schottertextur (Lage über die planare UV x/5): Ölstreifen in Gleismitte, Bremsstaub
    (rotbraun) an beiden Schienen."""
    import detail_texturen as dt
    out = []
    if oel:
        out.append(dt.Band(0.0, 0.55, "oel", oel, 0.3))
    if bremsstaub:
        out += [dt.Band(-spur_mitte, 0.2, "rost", bremsstaub, 0.15), dt.Band(spur_mitte, 0.2, "rost", bremsstaub, 0.15)]
    return out


def schwellen_baender(spur_mitte=0.836, rost=0.8):
    """Quer-Bänder der Betontextur auf den Schwellen (UV u = x/3 + 0,5, Kachel ``SCHWELLE_UV_KACHEL`` = 3 m):
    Rostfahnen unter den Halteplatten beider Schienen."""
    import detail_texturen as dt
    if not rost:
        return []
    k = SCHWELLE_UV_KACHEL
    return [dt.Band(k / 2 + u, 0.2, "rost", rost, 0.08) for u in (-spur_mitte, spur_mitte)]


def oberflaeche(quelle, ziel, stufe="gebraucht", texturen=None, regeln=None, parameter=None, seed=1, groesse=None,
                baender=None, jpeg=True, uv_kachel=5.0, spur_mitte=0.836, schotter="neu", schotter_oel=0.35,
                holz_verwittert=0.0):
    """Fertige Gleis-GLB (aus ``glb_bauen``) altern: ``patina(stufe)`` als Vertexschicht (Regeln
    ``oberflaeche_regeln``, Boden = Planum, Spritzschmutz nur bis 0,45 m, schmale Kanten), danach kachelnde
    Detailtexturen je Material (``OBERFLAECHE_TEXTUREN``: Schotter mit Ölstreifen/Bremsstaub, Rost, Beton).
    Knoten, extras, Clips und Dreiecke bleiben unverändert. ``texturen``: {material: art} oder False (keine).
    ``schotter``: neu (``schotter_textur``: deutlichere Einzelsteine, mehr Farbe; Standard seit 26.12.) | alt
    (``detail_texturen.schotter`` wie bis 25.12.). ``schotter_oel``: Stärke des (unregelmäßigen) Ölstreifens in der
    Schottertextur, wenn ``baender`` nicht gesetzt ist (0 = keiner; früher 1,0 = dunkler Mittelstreifen).
    ``holz_verwittert``: 0..1 Alterung der Holzschwellen-Textur (siehe ``holz_schwelle_textur``).
    Gibt einen Bericht zurück (Patina, Texturen mit Mittelfarbe und Bildgröße)."""
    import detail_texturen as dt
    import patina as pt
    gs = pt._glb_skin()
    g = gs.Glb.lesen(quelle)
    par = {"boden_y": NORM["planum"], "schmutz_hoehe": 0.45, "kanten_breite": 0.05}
    par.update(parameter or {})
    p = pt.patina(stufe, regeln or oberflaeche_regeln(), par, seed)
    bericht = {"patina": p.glb(g), "texturen": {}}
    zuordnung = OBERFLAECHE_TEXTUREN if texturen is None else (texturen or {})
    namen = {m["name"] for m in g.j.get("materials", [])}
    gr = dict(OBERFLAECHE_GROESSE, **(groesse or {}))
    cache = {}
    for mat, art in zuordnung.items():
        if mat not in namen:
            continue
        if art not in cache:
            if art == "schotter":
                if schotter not in ("neu", "alt"):
                    raise ValueError("oberflaeche: schotter neu | alt")
                if schotter == "alt":
                    cache[art] = dt.schotter(gr[art], uv_kachel, seed=seed + 2, helligkeit=1.12,
                                             baender=schotter_baender(spur_mitte) if baender is None else baender)
                else:
                    bd = schotter_baender(spur_mitte, oel=schotter_oel) if baender is None else baender
                    cache[art] = schotter_textur(gr[art], uv_kachel, seed=seed + 2, helligkeit=1.08, baender=bd)
            elif art == "beton":
                cache[art] = dt.beton(gr[art], SCHWELLE_UV_KACHEL, seed=seed + 3,
                                      baender=schwellen_baender(spur_mitte))
            elif art == "holz":
                cache[art] = holz_schwelle_textur(gr[art], seed=seed + 4, verwittert=holz_verwittert)
            else:
                cache[art] = dt.ARTEN[art](gr[art], seed=seed + 3)
        dt.auf_glb(g, mat, cache[art], jpeg=jpeg)
        bericht["texturen"][mat] = {"art": art, "groesse": gr[art],
                                    "mittelfarbe": [round(float(c), 4) for c in dt.mittelfarbe(cache[art])]}
    g.speichern(ziel)
    return bericht


def main():
    import _gemeinsam as g
    a = g.argumente()
    roh = a[0]
    if not roh.lstrip().startswith("{") and os.path.isfile(roh):
        with open(roh, encoding="utf-8") as fh:
            roh = fh.read()
    spec = json.loads(roh)
    import bausteine  # noqa: F401  (registriert alles, auch das Modul bausteine_gleis)
    import bausteine_gleis as bg
    info = bg.glb_bauen(spec)
    g.ergebnis(_json_fertig(info))


def _json_fertig(o):
    if isinstance(o, dict):
        return {str(k): _json_fertig(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_json_fertig(v) for v in o]
    if isinstance(o, float):
        return round(o, 6)
    return o


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import _gemeinsam as g
        g.fehler_beenden(e)
