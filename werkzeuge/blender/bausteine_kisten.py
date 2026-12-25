"""Kisten-Bausteine: Hartschalenkiste, Holzpalette, Gitterbox und Sackware auf Palette – eine zusammenpassende Familie
(gleiche Materialplätze für Holz und Stahl, gleiche Machart: harte Kanten, flache Facetten, Alterung über Vertexfarbe).

Wird von `bausteine.py` geladen und dort registriert (`registrieren(bausteine_modul)`), wie die übrigen Bausteine.
Rechenteil ohne bpy. Gerechnet wird in Dateiachsen (X quer, Y oben, Front −Z), erst am Ende wird nach Blender gedreht.
Jede Fläche hat eigene Eckpunkte (flach schattiert, Vertexfarbe je Fläche frei wählbar) und wird mit fester
Umlaufrichtung angelegt (`normalen_fest`): Die Objekt-Erzeugung dreht nichts mehr um.

kiste        Hartschalenkiste mit Deckelband, Eckschutz, Griffmulden (seitlich) oder Griffschale (oben), Rippen,
             Spannverschlüssen, Warnfeld, Scharnieren und Kufen. `zustand = "zerstoert"` baut die zerstörte Fassung
             (aufgerissene Front, eingedrückter und gekippter Deckel, abgerissenes Band, Verschluss ab, Ruß),
             `fern = true` die Fernstufe (gleiche Außenkontur, wenige Dreiecke).
palette      Holzpalette aus Deckbrettern, Querbrettern, Klötzen und Kufen mit Nagelköpfen, Stirnholz und Ausbrüchen
             an den Gabeleinfahrten; `fern = true` für die Fernstufe. `holz_uv = true`: UVs für den Holz-Atlas
             (`detail_texturen.holz_atlas`: jedes Brett ein eigener Maserungsstreifen, Stirnholz an den Enden, Ausbrüche
             auf frischem Holz); die Vertexfarbe trägt dann nur noch Lage-Wirkungen (Schmutz unten).
gitterbox    Drahtgitterbox mit Stapelfüßen, Rahmen, Boden und Gitterwänden (Durchsicht), Scheuerstellen oben.
             `uv_atlas = true`: planare UVs je Wand/Deckfläche für `detail_texturen.rost_atlas` (Rost an Schweißpunkten,
             Kanten, unten, Laufspuren) – `info["atlas"]` beschreibt Regionen und Rostgründe; `holzboden = true`: Boden
             aus Brettern (Holz-Atlas wie die Palette).
sackpalette  Palette mit Säcken (untere Lage n × m, optional ein Sack quer obenauf), Säcke liegen ohne Spalt auf.
             `luecken = true`: der obere Sack ist geschlossen (mit Unterseite), liegt nur auf den Kuppen der unteren
             Säcke auf und überbrückt die Fugen mit leichtem Durchhang (Zwickel zum Durchschauen statt Formschluss).
"""
from __future__ import annotations

import math
import random

bs = None   # Modul bausteine (wird in registrieren gesetzt)
bb = None   # Modul bausteine_bau

_MAT_KISTE = {"material_schale": "Armor", "material_metall": "SteelDark", "material_warnung": "Hazard"}

STANDARD = {
    "kiste": {
        "breite": 1.22,                # Hülle X (Deckelband außen)
        "tiefe": 0.92,                 # Deckelband außen (Z); die Hülle reicht vorn noch um `vorbau` weiter
        "hoehe": 0.90,
        "vorbau": 0.01,                # Verschlüsse und Warnfeld stehen vorn so weit über das Band
        "einzug": 0.012,               # Schale und Deckel liegen so weit innerhalb des Bands
        "eck_fase": 0.035,             # senkrechte Ecken gefast (Grundriss Achteck)
        "band_unten": 0.70,
        "band_oben": 0.79,
        "deckel_fase": 0.022,
        "stapelmulde": True,           # flache Mulde in der Deckeloberseite (Stapeln)
        "eckschutz": True,             # Eckwinkel (material_metall) an Schale und Deckel
        "eckschutz_breite": 0.07,
        "griffe": "mulden",            # mulden (seitlich, tief) | schale (versenkt oben im Deckel) | keine
        "griff_breite": 0.30,
        "griff_hoehe": 0.12,
        "griff_tiefe": 0.05,
        "griff_oben": 0.62,            # Oberkante der seitlichen Mulde
        "rippen": 0,                   # senkrechte Rippen je Seite (±X)
        "verschluesse": 2,
        "verschluss_abstand": 0.30,    # Abstand der Verschlüsse von der Mitte (X)
        "verschluss_breite": 0.08,
        "warnfeld": [0.30, 0.50, 0.30, 0.15],   # Mitte x, Mitte y, Breite, Höhe (Front); None = keins
        "scharniere": 2,
        "kufen": True,                 # zwei Kufen unter dem Boden (material_metall)
        "kufen_hoehe": 0.02,
        "zustand": "intakt",           # intakt | zerstoert
        "fern": False,
        "abnutzung": 0.8,              # 0..1 Vertexfarbe (Schmutz unten, Kantenspuren, Flecken)
        "seed": 1,
        **_MAT_KISTE,
        "material_werte": None,
        "kollision": False,
        "name": "Kiste",
    },
    "palette": {
        "laenge": 1.2,                 # X
        "breite": 0.8,                 # Z
        "hoehe": 0.144,
        "brett_dicke": 0.022,
        "deck_bretter": [0.145, 0.10, 0.145, 0.10, 0.145],   # Breiten von vorn nach hinten
        "quer_breite": 0.145,
        "klotz_x": 0.145,
        "klotz_z": [0.10, 0.145, 0.10],
        "kufen_breiten": [0.10, 0.145, 0.10],
        "naegel": True,
        "ausbrueche": 6,
        "deck_fase": 0.004,            # Fase der oberen Längskanten der Deckbretter (0 = kantig, spart Dreiecke)
        "deck_teilung": True,          # Deckbrett in der Mitte geteilt (Farbverlauf); False spart Dreiecke
        "holz_uv": False,              # UVs für den Holz-Atlas (Maserung je Brett, Stirnholz, frische Ausbrüche)
        "holz_atlas": None,            # Layout {streifen, stirn, laenge_m} (None = Standard von detail_texturen)
        "fern": False,
        "abnutzung": 0.7,
        "seed": 1,
        "material_holz": "Wood",
        "material_nagel": "SteelDark",
        "material_werte": None,
        "kollision": False,
        "name": "Palette",
    },
    "gitterbox": {
        "laenge": 1.2,
        "breite": 0.8,
        "hoehe": 0.98,
        "fuss_hoehe": 0.13,            # Unterkante Rahmen (Gabeleinfahrt darunter frei)
        "fuss": 0.07,
        "pfosten": 0.045,
        "rahmen": 0.04,
        "draht": 0.0055,
        "masche": 0.05,
        "scheuerstellen": 8,
        "uv_atlas": False,             # planare UVs je Wand für einen Rost-Atlas (Scheuerstellen dann in der Textur)
        "holzboden": False,            # Boden aus Brettern (material_holz, Holz-Atlas) statt Blech
        "holz_atlas": None,
        "fern": False,
        "abnutzung": 0.7,
        "seed": 1,
        "material_stahl": "Steel",
        "material_dunkel": "SteelDark",
        "material_rost": "Rust",
        "material_holz": "Wood",
        "material_werte": None,
        "kollision": False,
        "name": "Gitterbox",
    },
    "sackpalette": {
        "palette": {"laenge": 1.2, "breite": 1.0, "hoehe": 0.15,
                    "deck_bretter": [0.10, 0.10, 0.10, 0.10, 0.10, 0.10, 0.10],
                    "klotz_z": [0.10, 0.145, 0.10], "kufen_breiten": [0.10, 0.145, 0.10],
                    "deck_fase": 0.0, "deck_teilung": False},   # Deck liegt fast ganz unter den Säcken
        "saecke": None,                # [{x, z, laenge, breite, hoehe, drehung, material, oben}] None = Standardlage
        "huelle": None,                # [xmin, xmax, zmin, zmax, hoehe] Säcke werden darauf eingepasst (None = frei)
        "luecken": False,              # oberer Sack geschlossen, überbrückt die Fugen (Zwickel) statt sich anzuschmiegen
        "holz_uv": False,              # Palette mit UVs für den Holz-Atlas
        "holz_atlas": None,
        "fern": False,
        "abnutzung": 0.7,
        "seed": 1,
        "material_holz": "Wood",
        "material_nagel": "SteelDark",
        "material_stoff": "Fabric",
        "material_papier": "Paper",
        "material_werte": None,
        "kollision": False,
        "name": "Sackpalette",
    },
}

URSPRUNG = {
    "kiste": "Boden, Mitte des Grundrisses (Band); Front Datei −Z",
    "palette": "Boden, Mitte",
    "gitterbox": "Boden, Mitte",
    "sackpalette": "Boden, Mitte der Palette",
}


# ----------------------------------------------------------------------------
# Kleine Vektorrechnung (Dateiachsen)
# ----------------------------------------------------------------------------
def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _newell(pts):
    n = [0.0, 0.0, 0.0]
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    ln = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
    return (n[0] / ln, n[1] / ln, n[2] / ln) if ln > 1e-14 else (0.0, 0.0, 0.0)


def _mitte(pts):
    k = len(pts)
    return (sum(p[0] for p in pts) / k, sum(p[1] for p in pts) / k, sum(p[2] for p in pts) / k)


def _dreh_x(p, y0, z0, w):
    """Um die X-Achse durch (y0, z0) drehen; w > 0 hebt +z-Seite (Datei: Y oben)."""
    dy, dz = p[1] - y0, p[2] - z0
    c, s = math.cos(w), math.sin(w)
    return (p[0], y0 + dy * c + dz * s, z0 - dy * s + dz * c)


def _dreh_y(p, x0, z0, w):
    dx, dz = p[0] - x0, p[2] - z0
    c, s = math.cos(w), math.sin(w)
    return (x0 + dx * c + dz * s, p[1], z0 - dx * s + dz * c)


def _dreh_z(p, x0, y0, w):
    dx, dy = p[0] - x0, p[1] - y0
    c, s = math.cos(w), math.sin(w)
    return (x0 + dx * c - dy * s, y0 + dx * s + dy * c, p[2])


def _hash(*werte):
    """Deterministisches Rauschen 0..1 aus Koordinaten."""
    h = 0
    for v in werte:
        h = (h * 1000003) ^ int(round(v * 997.0))
    h = (h ^ (h >> 13)) * 1274126177 & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFF) / 65535.0


def _holz_layout(p):
    """Holz-Layout in **Blender-UV** (die Kisten gehen über Blender und dessen glTF-Exporter in die GLB, der v umdreht;
    siehe ``detail_texturen`` „UV-Konvention“). Eine ``richtung`` im Parameter ``holz_atlas`` wird deshalb überstimmt."""
    import detail_texturen as dt
    return dt.holz_layout(**dict(p.get("holz_atlas") or {}, richtung="blender"))


def _norm(v):
    ln = math.sqrt(_dot(v, v)) or 1.0
    return _mul(v, 1.0 / ln)


def holz_uv(bau, ab, mn, mx, laengs, rnd, lay, frisch=(), stirn=True, rand_px=2.0):
    """UVs für ein Holzteil (Brett, Klotz, Kufe) auf dem Holz-Atlas: alle Flächen ab Index ``ab``.
    ``mn``/``mx`` = Hülle des Teils (wie die Punkte), ``laengs`` = Faserachse (0 = x, 1 = y, 2 = z). Flächen quer zur
    Faser (Stirnholz) bekommen eine Stirnholz-Kachel, die übrigen einen zufälligen verwitterten Streifen (Lage, Richtung
    und Ausschnitt je Teil zufällig). Breite Flächen füllen den Streifen quer, schmale (Kanten) liegen am Streifenrand.
    ``frisch`` = Flächenindizes, die auf den Frischholz-Streifen (letzter) kommen."""
    L_m, B_m, S_m = lay["laenge_m"], lay["breite_m"], lay["stirn_m"]
    rand = rand_px / 1024.0                               # Sicherheitsrand (Mipmaps) bei 1024er Atlas
    n_grau = max(1, len(lay["streifen"]) - 1)
    k_str = rnd.randrange(n_grau)
    k_st = rnd.randrange(len(lay["stirn"])) if lay["stirn"] else None
    flip_l, flip_q = rnd.random() < 0.5, rnd.random() < 0.5
    ext = [mx[i] - mn[i] for i in range(3)]
    ext_l = max(1e-6, ext[laengs])
    off_l = rnd.uniform(0.0, max(0.0, 1.0 - ext_l / L_m))
    quer = [i for i in range(3) if i != laengs]
    off_st = [rnd.uniform(0.0, max(0.0, 1.0 - ext[i] / S_m)) for i in quer]
    frisch = set(frisch)
    for fi in range(ab, len(bau.F)):
        idx = bau.F[fi][0]
        pts = [bau.P[k] for k in idx]
        n = _norm(_newell(pts))
        if stirn and k_st is not None and abs(n[laengs]) > 0.75 and fi not in frisch:
            u0, v0, u1, v1 = lay["stirn"][k_st]
            uv = []
            sk = [max(S_m, ext[i]) for i in quer]          # größer als die Kachel: gestaucht
            for q in pts:
                a = min(1.0, (q[quer[0]] - mn[quer[0]]) / sk[0] + off_st[0])
                b = min(1.0, (q[quer[1]] - mn[quer[1]]) / sk[1] + off_st[1])
                uv.append((u0 + rand + a * (u1 - u0 - 2 * rand), v0 + rand + b * (v1 - v0 - 2 * rand)))
            bau.UV[fi] = uv
            continue
        v0, v1 = lay["streifen"][len(lay["streifen"]) - 1 if fi in frisch else k_str]
        v0, v1 = v0 + rand, v1 - rand
        c = min(quer, key=lambda i: abs(n[i]))            # Querachse in der Fläche
        breit = ext[c] >= 0.06
        uv = []
        for q in pts:
            if ext_l <= L_m:
                a = (q[laengs] - mn[laengs]) / L_m + off_l
            else:                                         # länger als der Streifen: gestaucht
                a = (q[laengs] - mn[laengs]) / ext_l
            a = 1.0 - a if flip_l else a
            if breit:
                b = (q[c] - mn[c]) / max(1e-6, ext[c])
            else:
                b = (q[c] - mn[c]) / B_m
            b = 1.0 - b if flip_q else b
            uv.append((max(0.0, min(1.0, a)), v0 + max(0.0, min(1.0, b)) * (v1 - v0)))
        bau.UV[fi] = uv


# ----------------------------------------------------------------------------
# Netzbau: jede Fläche mit eigenen Punkten, Umlauf von außen gegen den Uhrzeigersinn
# ----------------------------------------------------------------------------
class _Bau:
    def __init__(self, name, p):
        self.netz = bb._netz(name, p)
        self.netz.normalen_fest = True
        self.P = []            # Punkte (Datei)
        self.F = []            # (idx, material, glatt)
        self.C = []            # Grauwert oder (r, g, b) je Punkt (wahrgenommen, wird später linearisiert)
        self.tags = []         # je Fläche ein Stichwort (für Prüfungen)
        self.UV = {}           # Flächenindex -> UV je Ecke (optional, für Texturen)
        self.farbe = lambda q, n, m, tag: 1.0

    def flaeche(self, pts, material, aussen=None, farbe=None, tag=""):
        """pts: ebenes (oder fast ebenes) Vieleck; aussen = Richtung, in die die Fläche zeigen soll."""
        pts = [tuple(float(c) for c in q) for q in pts]
        if len(pts) < 3:
            return None
        n = _newell(pts)
        if n == (0.0, 0.0, 0.0):
            return None
        if aussen is not None and _dot(n, aussen) < 0:
            pts = pts[::-1]
            n = _mul(n, -1)
        b = len(self.P)
        for q in pts:
            self.P.append(q)
            if callable(farbe):
                self.C.append(farbe(q, n))
            elif farbe is not None:
                self.C.append(farbe)
            else:
                self.C.append(self.farbe(q, n, material, tag))
        self.F.append((tuple(range(b, b + len(pts))), material, False))
        self.tags.append(tag)
        return len(self.F) - 1

    def dreiecke_paar(self, a, b, c, d, material, aussen, farbe=None, tag=""):
        """Viereck a-b-c-d als zwei Dreiecke (auch nicht eben / nicht konvex)."""
        t1, t2 = (a, b, c), (a, c, d)
        if not self._gleichsinnig(t1, t2, aussen):
            t1, t2 = (a, b, d), (b, c, d)
        self.flaeche(t1, material, aussen, farbe, tag)
        self.flaeche(t2, material, aussen, farbe, tag)

    @staticmethod
    def _gleichsinnig(t1, t2, aussen):
        n1, n2 = _newell(t1), _newell(t2)
        return _dot(n1, n2) > 0.2 and (aussen is None or (_dot(n1, aussen) > 0) == (_dot(n2, aussen) > 0))

    def quader(self, mn, mx, material, ohne=(), farbe=None, tag=""):
        x0, y0, z0 = mn
        x1, y1, z1 = mx
        seiten = {
            "-x": ([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], (-1, 0, 0)),
            "+x": ([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1, 0, 0)),
            "-y": ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0, -1, 0)),
            "+y": ([(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)], (0, 1, 0)),
            "-z": ([(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)], (0, 0, -1)),
            "+z": ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0, 0, 1)),
        }
        for k, (pts, n) in seiten.items():
            if k not in ohne:
                self.flaeche(pts, material, n, farbe, tag)

    def huelle(self, punkte, material, ohne_unten=False, farbe=None, tag=""):
        """Konvexer Körper aus Punkten; ohne_unten lässt die nach unten zeigende Fläche weg (liegt auf)."""
        P, flaechen = bb.huelle(punkte)
        for f in flaechen:
            pts = [P[i] for i in f]
            n = _newell(pts)
            if ohne_unten and n[1] < -0.99:
                continue
            c = _mitte(P)
            self.flaeche(pts, material, _sub(_mitte(pts), c), farbe, tag)

    def prisma_y(self, profil, y0, y1, material, unten=True, oben=True, farbe=None, tag=""):
        """Senkrechtes Prisma über einem konvexen Grundriss [(x, z)]."""
        c = (sum(q[0] for q in profil) / len(profil), 0.0, sum(q[1] for q in profil) / len(profil))
        k = len(profil)
        for i in range(k):
            (xa, za), (xb, zb) = profil[i], profil[(i + 1) % k]
            m = ((xa + xb) / 2, 0.0, (za + zb) / 2)
            self.flaeche([(xa, y0, za), (xb, y0, zb), (xb, y1, zb), (xa, y1, za)], material, _sub(m, c), farbe, tag)
        if unten:
            self.flaeche([(x, y0, z) for x, z in profil], material, (0, -1, 0), farbe, tag)
        if oben:
            self.flaeche([(x, y1, z) for x, z in profil], material, (0, 1, 0), farbe, tag)

    def ringe(self, ringe, material, achse_punkt, deckel=(True, True), farbe=None, tag="", auslassen=None):
        """Ringe gleicher Punktzahl verbinden; außen = weg von achse_punkt(q) (z. B. Achse durch den Körper)."""
        k = len(ringe[0])
        for r in range(len(ringe) - 1):
            for i in range(k):
                if auslassen and auslassen(r, i):
                    continue
                a, b = ringe[r][i], ringe[r][(i + 1) % k]
                c, d = ringe[r + 1][(i + 1) % k], ringe[r + 1][i]
                m = _mitte([a, b, c, d])
                self.dreiecke_paar(a, b, c, d, material, _sub(m, achse_punkt(m)), farbe, tag)
        for j, an in ((0, deckel[0]), (len(ringe) - 1, deckel[1])):
            if an:
                ring = ringe[j]
                nachbar = ringe[1] if j == 0 else ringe[-2]
                aussen = _sub(_mitte(ring), _mitte(nachbar))
                self.flaeche(ring, material, aussen, farbe, tag)

    def gitter(self, gitter, material, innen_punkt, uv=None, tag="", farbe=None):
        """Glattes Flächengitter mit gemeinsamen Punkten (weich schattiert, z. B. Säcke, Planen).
        gitter[r][i] = Punkt; Vierecke (r, i)-(r, i+1)-(r+1, i+1)-(r+1, i). Außen = weg von innen_punkt(q).
        uv[r][i] = (u, v) optional (Textur-Koordinaten). Rückgabe: Liste der Flächenindizes."""
        R, K = len(gitter), len(gitter[0])
        # Normale je Punkt (zentrale Differenzen im Gitter) für die Vertexfarbe
        def P_(r, i):
            return gitter[max(0, min(R - 1, r))][max(0, min(K - 1, i))]
        idx = []
        b = len(self.P)
        for r in range(R):
            zeile = []
            for i in range(K):
                q = tuple(float(c) for c in gitter[r][i])
                du = _sub(P_(r + 1, i), P_(r - 1, i))
                dv = _sub(P_(r, i + 1), P_(r, i - 1))
                n = (du[1] * dv[2] - du[2] * dv[1], du[2] * dv[0] - du[0] * dv[2], du[0] * dv[1] - du[1] * dv[0])
                aus = _sub(q, innen_punkt(q))
                if _dot(n, aus) < 0:
                    n = _mul(n, -1)
                ln = math.sqrt(_dot(n, n)) or 1.0
                n = _mul(n, 1 / ln)
                self.P.append(q)
                if callable(farbe):
                    self.C.append(farbe(q, n))
                elif farbe is not None:
                    self.C.append(farbe)
                else:
                    self.C.append(self.farbe(q, n, material, tag))
                zeile.append(b + r * K + i)
            idx.append(zeile)
        neu = []
        for r in range(R - 1):
            for i in range(K - 1):
                f = [idx[r][i], idx[r][i + 1], idx[r + 1][i + 1], idx[r + 1][i]]
                pts = [self.P[k] for k in f]
                n = _newell(pts)
                if n == (0.0, 0.0, 0.0):
                    continue
                m = _mitte(pts)
                uvf = [uv[r][i], uv[r][i + 1], uv[r + 1][i + 1], uv[r + 1][i]] if uv else None
                if _dot(n, _sub(m, innen_punkt(m))) < 0:
                    f = f[::-1]
                    uvf = uvf[::-1] if uvf else None
                self.F.append((tuple(f), material, True))
                self.tags.append(tag)
                if uvf:
                    self.UV[len(self.F) - 1] = [tuple(map(float, x)) for x in uvf]
                neu.append(len(self.F) - 1)
        return neu

    def bewegen(self, ab, fn, bis=None):
        """Alle Punkte ab Index `ab` (bis ausschließlich `bis`) mit fn umrechnen (Drehen, Verformen)."""
        for i in range(ab, len(self.P) if bis is None else bis):
            self.P[i] = fn(self.P[i])

    def fertig(self, oben):
        netz = self.netz
        netz.verts = [bs.ein(q, oben) for q in self.P]
        netz.faces = [(idx, netz._mat(m), g) for idx, m, g in self.F]
        netz.farben = []
        for c in self.C:
            if isinstance(c, (int, float)):
                c = (c, c, c)
            netz.farben.append(tuple(max(0.0, min(1.0, float(v))) ** 2.2 for v in c))
        if self.UV:
            netz.uvs = dict(self.UV)
        bb._material_defs_kuerzen(netz)
        return netz


# ----------------------------------------------------------------------------
# Wandflächen mit Mulde, Loch oder Delle (ebenes Rechteck in u/v)
# ----------------------------------------------------------------------------
class _Wand:
    """Rechteck o + u·eu + v·ev mit u ∈ [u0, u1], v ∈ [v0, v1]; n = Außennormale."""

    def __init__(self, o, eu, ev, n, u0, u1, v0, v1):
        self.o, self.eu, self.ev, self.n = o, eu, ev, n
        self.u0, self.u1, self.v0, self.v1 = u0, u1, v0, v1

    def P(self, u, v, w=0.0):
        return _add(_add(self.o, _mul(self.eu, u)), _add(_mul(self.ev, v), _mul(self.n, w)))

    def eben(self, bau, material, farbe=None, tag=""):
        pts = [self.P(self.u0, self.v0), self.P(self.u1, self.v0), self.P(self.u1, self.v1), self.P(self.u0, self.v1)]
        bau.flaeche(pts, material, self.n, farbe, tag)

    def mulde(self, bau, material, ua, ub, va, vb, tiefe, farbe=None, farbe_innen=None, tag=""):
        """Rechteckige Vertiefung (Griffmulde): Rahmen aus vier Streifen, vier Innenwände, Boden."""
        P, n = self.P, self.n
        for a, b, c, d in ((self.u0, self.u1, self.v0, va), (self.u0, self.u1, vb, self.v1),
                           (self.u0, ua, va, vb), (ub, self.u1, va, vb)):
            if b - a > 1e-6 and d - c > 1e-6:
                bau.flaeche([P(a, c), P(b, c), P(b, d), P(a, d)], material, n, farbe, tag)
        fi = farbe_innen if farbe_innen is not None else farbe
        t = -tiefe
        for (a, b), innen in ((((ua, va), (ub, va)), self.ev), (((ub, va), (ub, vb)), _mul(self.eu, -1)),
                              (((ub, vb), (ua, vb)), _mul(self.ev, -1)), (((ua, vb), (ua, va)), self.eu)):
            bau.flaeche([P(*a), P(*b), P(*b, t), P(*a, t)], material, innen, fi, tag + "_mulde")
        bau.flaeche([P(ua, va, t), P(ub, va, t), P(ub, vb, t), P(ua, vb, t)], material, n, fi, tag + "_mulde")

    def _rand_treffer(self, cu, cv, w):
        """Strahl vom Punkt (cu, cv) unter Winkel w bis an den Rand des Rechtecks."""
        du, dv = math.cos(w), math.sin(w)
        ts = []
        if abs(du) > 1e-12:
            ts += [(self.u0 - cu) / du, (self.u1 - cu) / du]
        if abs(dv) > 1e-12:
            ts += [(self.v0 - cv) / dv, (self.v1 - cv) / dv]
        t = min(t for t in ts if t > 1e-9)
        return cu + du * t, cv + dv * t

    def ring(self, bau, material, cu, cv, radien, farbe=None, tag="", loch=True, delle=0.0, fan_farbe=None,
             zwischen=None):
        """Fläche mit einem sternförmigen Innenpolygon um (cu, cv): radien = [(winkel, radius)]. Die vier Ecken des
        Rechtecks bekommen eigene Strahlen (sonst fehlten Eckzwickel). loch=True lässt das Innere offen (zurück:
        Innenpolygon), sonst wird es als Fächer geschlossen; delle drückt den Mittelpunkt um so viel nach innen.
        zwischen (0..1): zusätzlicher Ring auf diesem Anteil des Wegs vom Loch zum Rand (feinerer Farbverlauf)."""
        ecken = [math.atan2(v - cv, u - cu) % (2 * math.pi)
                 for u, v in ((self.u0, self.v0), (self.u1, self.v0), (self.u1, self.v1), (self.u0, self.v1))]
        rad = sorted(((w % (2 * math.pi)), r) for w, r in radien)

        def r_an(w):   # Radius des Innenpolygons zwischen den Stützwinkeln (linear)
            for i in range(len(rad)):
                (wa, ra), (wb, rb) = rad[i], rad[(i + 1) % len(rad)]
                if wb <= wa:
                    wb += 2 * math.pi
                ww = w if w >= wa else w + 2 * math.pi
                if wa <= ww <= wb:
                    t = (ww - wa) / max(wb - wa, 1e-9)
                    return ra + (rb - ra) * t
            return rad[0][1]
        winkel = sorted(set([round(w, 9) for w, _ in rad] + [round(w, 9) for w in ecken]))
        innen, aussen = [], []
        for w in winkel:
            hu, hv = self._rand_treffer(cu, cv, w)
            r = min(r_an(w), 0.85 * math.hypot(hu - cu, hv - cv))     # Innenpolygon bleibt im Rechteck
            innen.append((cu + r * math.cos(w), cv + r * math.sin(w)))
            aussen.append(self._rand_treffer(cu, cv, w))
        k = len(winkel)
        stufen = [aussen]
        if zwischen:
            stufen.append([(hi[0] + (au[0] - hi[0]) * zwischen, hi[1] + (au[1] - hi[1]) * zwischen)
                           for hi, au in zip(innen, aussen)])
        stufen.append(innen)
        for s_a, s_b in zip(stufen[:-1], stufen[1:]):
            for i in range(k):
                j = (i + 1) % k
                bau.dreiecke_paar(self.P(*s_a[i]), self.P(*s_a[j]), self.P(*s_b[j]), self.P(*s_b[i]),
                                  material, self.n, farbe, tag)
        if not loch:
            mitte = self.P(cu, cv, -delle)
            for i in range(k):
                j = (i + 1) % k
                bau.flaeche([self.P(*innen[i]), self.P(*innen[j]), mitte], material, self.n,
                            fan_farbe if fan_farbe is not None else farbe, tag + "_delle")
        return innen


def _in_huelle(bau, mn, mx):
    """Alle Punkte (minimal) in die Hülle mn..mx stauchen, je Achse um die Mitte der Hülle (für verformte Fassungen,
    die die Hülle der intakten Fassung nicht überschreiten sollen)."""
    if not bau.P:
        return
    for ax in range(3):
        lo = min(q[ax] for q in bau.P)
        hi = max(q[ax] for q in bau.P)
        if lo >= mn[ax] - 1e-9 and hi <= mx[ax] + 1e-9:
            continue
        a0, a1 = max(lo, mn[ax]), min(hi, mx[ax])
        for i, q in enumerate(bau.P):
            v = list(q)
            v[ax] = a0 + (q[ax] - lo) / (hi - lo) * (a1 - a0)
            bau.P[i] = tuple(v)


def _niet(bau, mitte, eu, ev, n, g, material, farbe=None, tag="niet", hoehe=None):
    """Flache Pyramide (4 Dreiecke) auf einer Fläche: Niet- oder Schraubenkopf."""
    h = g / 2
    ecken = [_add(mitte, _add(_mul(eu, su * h), _mul(ev, sv * h))) for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    spitze = _add(mitte, _mul(n, g * 0.45 if hoehe is None else hoehe))
    for i in range(4):
        tri = [ecken[i], ecken[(i + 1) % 4], spitze]
        bau.flaeche(tri, material, _sub(_mitte(tri), _sub(mitte, _mul(n, g))), farbe, tag)


def _achteck(hx, hz, e):
    return [(hx - e, -hz), (hx, -hz + e), (hx, hz - e), (hx - e, hz),
            (-hx + e, hz), (-hx, hz - e), (-hx, -hz + e), (-hx + e, -hz)]


def _ring3(profil, y):
    return [(x, y, z) for x, z in profil]


def _achse(q):
    return (0.0, q[1], 0.0)


def _zacken(rnd, n, r, streuung=0.35):
    """Zackiges Lochpolygon: n Winkel mit Radien r·(1 ± streuung)."""
    out = []
    w0 = rnd.uniform(0, 2 * math.pi)
    for i in range(n):
        w = w0 + 2 * math.pi * (i + rnd.uniform(-0.2, 0.2)) / n
        f = 1.0 + (streuung if i % 2 == 0 else -streuung * 0.6) * rnd.uniform(0.4, 1.0)
        out.append((w, r * f))
    return out


# ----------------------------------------------------------------------------
# kiste
# ----------------------------------------------------------------------------
def baue_kiste(p):
    o = p["_oben"]
    B, T, H = float(p["breite"]), float(p["tiefe"]), float(p["hoehe"])
    vb, ez, e = float(p["vorbau"]), float(p["einzug"]), float(p["eck_fase"])
    y_b0, y_b1, df = float(p["band_unten"]), float(p["band_oben"]), float(p["deckel_fase"])
    zustand = str(p["zustand"])
    if zustand not in ("intakt", "zerstoert"):
        raise ValueError("zustand: intakt | zerstoert")
    if p["griffe"] not in ("mulden", "schale", "keine"):
        raise ValueError("griffe: mulden | schale | keine")
    if not (0.1 < y_b0 < y_b1 < H - df - 0.01) or e * 2 > min(B, T) * 0.4 or ez <= 0 or vb < 0:
        raise ValueError("kiste: Maße passen nicht zusammen (Band, Deckel, Fasen)")
    kaputt = zustand == "zerstoert"
    fern = bool(p["fern"])
    a = max(0.0, min(1.0, float(p["abnutzung"] or 0.0)))
    rnd = random.Random(int(p["seed"]) + (17 if kaputt else 0))
    m_s, m_m, m_w = p["material_schale"], p["material_metall"], p["material_warnung"]
    bau = _Bau(p["name"], p)
    hx, hz = B / 2 - ez, T / 2 - ez          # Schale / Deckel
    yk = float(p["kufen_hoehe"]) if p["kufen"] else 0.0
    y_s = y_b0 + 0.02                        # Oberkante der Schale (unter dem Band)
    s = min(B, T)                            # Bezugsgröße für Details
    hinweise = []
    # Lochmitte (Front, zerstört), Rußfleck
    loch_c = (-0.18 * B, 0.36 * H)
    loch_r = 0.15 * s

    def russ(q):
        if not kaputt:
            return 1.0
        d = math.hypot(q[0] - loch_c[0], q[1] - loch_c[1]) + max(0.0, q[2] + T / 2) * 1.5
        f = 1.0 - 0.75 * math.exp(-(d / (loch_r * 1.9)) ** 2)
        f *= 1.0 - 0.25 * _hash(q[0] * 3, q[2] * 3)       # Brandspuren fleckig
        return f

    def farbe(q, n, m, tag):
        """Wahrgenommener Grauwert: Grundton 0,9, Kanten heller (Kantenspuren), unten Schmutz, Flecken."""
        f = 0.9
        if "kante" in tag:
            f = 1.0
        f -= a * 0.38 * max(0.0, 1.0 - q[1] / (0.28 * H)) ** 1.5           # Schmutz unten
        f -= a * 0.10 * _hash(q[0] * 7, q[1] * 7, q[2] * 7)                # Flecken
        if "mulde" in tag:
            f *= 0.6
        if m == m_m:
            f = 0.85 - a * 0.25 * max(0.0, 1.0 - q[1] / (0.2 * H)) - a * 0.1 * _hash(q[0] * 5, q[2] * 5, q[1])
        if m == m_w:
            f = 0.95 - a * 0.15 * _hash(q[0] * 11, q[1] * 11)
        return max(0.08, f * russ(q))
    bau.farbe = farbe

    if fern:
        return _kiste_fern(p, bau, B, T, H, vb, hx, hz, y_s, y_b0, y_b1, df, yk, kaputt, hinweise)

    # ---------------- Schale
    ring0 = _achteck(hx - 0.012, hz - 0.012, e)
    ringv = _achteck(hx, hz, e)
    y0, y1, y2 = yk, yk + 0.025, (0.12 if kaputt else 0.30) * H
    ab_schale = len(bau.P)
    bau.flaeche(_ring3(ring0, y0), m_s, (0, -1, 0))
    bau.ringe([_ring3(ring0, y0), _ring3(ringv, y1), _ring3(ringv, y2)], m_s, _achse, deckel=(False, False),
              tag="schale")
    # obere Zone: Seiten einzeln (Griffmulden, Loch, Delle, Rippen)
    yt = y_s
    for i in range(8):
        (xa, za), (xb, zb) = ringv[i], ringv[(i + 1) % 8]
        tag = "kante" if i % 2 == 0 else "schale"
        if i % 2 == 0:
            bau.flaeche([(xa, y2, za), (xb, y2, zb), (xb, yt, zb), (xa, yt, za)], m_s,
                        ((xa + xb) / 2, 0, (za + zb) / 2), tag=tag)
            continue
        n = {1: (1, 0, 0), 3: (0, 0, 1), 5: (-1, 0, 0), 7: (0, 0, -1)}[i]
        # Wand: u entlang der Fläche (von a nach b), v = y
        lu = math.hypot(xb - xa, zb - za)
        eu = ((xb - xa) / lu, 0.0, (zb - za) / lu)
        w = _Wand((xa, 0.0, za), eu, (0, 1, 0), n, 0.0, lu, y2, yt)
        seite = i in (1, 5)
        if seite and p["griffe"] == "mulden":
            gb, gh, gt = float(p["griff_breite"]), float(p["griff_hoehe"]), float(p["griff_tiefe"])
            go = float(p["griff_oben"])
            ua, ub = lu / 2 - gb / 2, lu / 2 + gb / 2
            if kaputt and i == 5:
                # Delle unter der Mulde: Fläche darunter einzeln mit Ring
                w_u = _Wand((xa, 0.0, za), eu, (0, 1, 0), n, 0.0, lu, y2, go - gh)
                w_o = _Wand((xa, 0.0, za), eu, (0, 1, 0), n, 0.0, lu, go - gh, yt)
                w_o.mulde(bau, m_s, ua, ub, go - gh, go, gt, tag="schale")
                w_u.ring(bau, m_s, lu * 0.42, (y2 + go - gh) / 2,
                         [(k * math.pi / 4, 0.09 * s) for k in range(8)], tag="schale", loch=False)
            else:
                w.mulde(bau, m_s, ua, ub, go - gh, go, gt, tag="schale")
            # Griffstange in der Mulde
            g0 = _add((xa, 0, za), _mul(eu, ua + 0.02))
            g1 = _add((xa, 0, za), _mul(eu, ub - 0.02))
            innen = _mul(n, -1)
            bx0 = [min(g0[0], g1[0]), go - 0.035, min(g0[2], g1[2])]
            bx1 = [max(g0[0], g1[0]), go - 0.012, max(g0[2], g1[2])]
            ax = 0 if abs(n[0]) > 0.5 else 2
            wand = g0[ax]
            bx0[ax] = min(wand + innen[ax] * (gt - 0.012), wand + innen[ax] * 0.018)
            bx1[ax] = max(wand + innen[ax] * (gt - 0.012), wand + innen[ax] * 0.018)
            nn = "+x" if n[0] > 0 else "-x"
            gegen = "-x" if n[0] > 0 else "+x"
            bau.quader(bx0, bx1, m_m, ohne=(gegen, "-z", "+z"), tag="griff")
            del nn
        elif i == 7 and kaputt:
            # Front: aufgerissenes Loch (Blech nach innen gebogen), dahinter dunkler Innenraum
            cu = loch_c[0] - xa
            radien = _zacken(rnd, 9 if s > 0.7 else 7, loch_r, 0.4)
            innen = w.ring(bau, m_s, cu, loch_c[1], radien, tag="schale_kaputt", zwischen=0.45)
            wd = 0.012
            w_i = _Wand(_add((xa, 0.0, za), (0, 0, wd)), eu, (0, 1, 0), (0, 0, 1), 0.0, lu, y2, yt)
            w_i.ring(bau, m_m, cu, loch_c[1], radien, farbe=0.12, tag="innen")
            for k in range(len(innen)):
                q0, q1 = innen[k], innen[(k + 1) % len(innen)]
                bau.flaeche([w.P(*q0), w.P(*q1), w_i.P(*q1), w_i.P(*q0)], m_s, (0, -1, 0), farbe=0.75, tag="rand")
            # Lappen (nach innen gebogen)
            for k in range(0, len(innen), 2):
                q0, q1 = innen[k], innen[(k + 1) % len(innen)]
                mu, mv = (q0[0] + q1[0]) / 2, (q0[1] + q1[1]) / 2
                spitze = (mu + (cu - mu) * rnd.uniform(0.3, 0.55), mv + (loch_c[1] - mv) * rnd.uniform(0.3, 0.55))
                pa, pb = w.P(*q0, -0.002), w.P(*q1, -0.002)
                ps = w.P(*spitze, -rnd.uniform(0.05, 0.09))
                bau.flaeche([pa, pb, ps], m_s, (0, 0, -1), farbe=lambda q, n: 0.7 * russ(q) + 0.12, tag="lappen")
        elif seite and p["rippen"]:
            nr = int(p["rippen"])
            rb, rt = 0.022, min(0.008, ez)
            w.eben(bau, m_s, tag="schale")
            for k in range(nr):
                u = lu * (k + 1) / (nr + 1)
                q0 = _add(_add((xa, 0, za), _mul(eu, u - rb / 2)), (0, y1, 0))        # unten an der Fase
                q1 = _add(_add((xa, 0, za), _mul(eu, u + rb / 2)), (0, y_b0 + 0.004, 0))   # oben unter dem Band
                mn = [min(q0[0], q1[0]), q0[1], min(q0[2], q1[2])]
                mx = [max(q0[0], q1[0]), q1[1], max(q0[2], q1[2])]
                if n[0] > 0:
                    mn[0], mx[0] = hx - 0.002, hx + rt
                else:
                    mn[0], mx[0] = -hx - rt, -hx + 0.002
                bau.quader(mn, mx, m_s, ohne=("+x" if n[0] < 0 else "-x", "-y", "+y"), tag="kante")
        else:
            w.eben(bau, m_s, tag="schale")
    if not kaputt:                 # umlaufende Verstärkungsrippe unter der oberen Zone
        bau.prisma_y(_achteck(hx + 0.006, hz + 0.006, e), y2 - 0.016, y2 + 0.004, m_s, tag="kante")
    if kaputt:
        # Innenraum (nur durch das Loch zu sehen): Rückwand, Seiten, Boden innen, dunkel
        wd, wi = 0.012, 0.075          # Front innen dicht hinter dem Blech, Seiten/Rückwand hinter Mulden und Dellen
        hi, zi = hx - wi, hz - wi
        zv = -hz + wd
        bau.flaeche([(-hi, y1, zi), (hi, y1, zi), (hi, yt, zi), (-hi, yt, zi)], m_m, (0, 0, -1), farbe=0.1, tag="innen")
        bau.flaeche([(-hi, y1, zv), (-hi, y1, zi), (-hi, yt, zi), (-hi, yt, zv)], m_m, (1, 0, 0), farbe=0.1,
                    tag="innen")
        bau.flaeche([(hi, y1, zv), (hi, y1, zi), (hi, yt, zi), (hi, yt, zv)], m_m, (-1, 0, 0), farbe=0.12,
                    tag="innen")
        bau.flaeche([(-hi, y1 + 0.01, zv), (hi, y1 + 0.01, zv), (hi, y1 + 0.01, zi), (-hi, y1 + 0.01, zi)], m_m,
                    (0, 1, 0), farbe=0.14, tag="innen")
        # Trümmer im Innern (durch das Loch sichtbar)
        for k in range(3):
            cx = loch_c[0] + rnd.uniform(-0.6, 0.6) * loch_r
            cz = -hz + 0.08 + rnd.uniform(0, 0.15)
            g = rnd.uniform(0.035, 0.06) * s / 0.93
            pts = [(cx + g * rnd.uniform(-1, 1), y1 + 0.01, cz + g * rnd.uniform(-1, 1)) for _ in range(3)]
            pts.append((cx, y1 + 0.01 + g * 0.7, cz))
            bau.huelle(pts, m_s if k % 2 else m_m, ohne_unten=True, farbe=0.3, tag="truemmer")
    # Verformung der zerstörten Schale: Front oben eingedrückt, Delle links
    sink = 0.07 * H if kaputt else 0.0

    def verformen(q):
        x, y, z = q
        if kaputt:
            t = max(0.0, (y - 0.45 * H) / (y_s - 0.45 * H)) if y > 0.45 * H else 0.0
            fz = max(0.0, min(1.0, (hz - z) / (2 * hz)))          # 1 vorn, 0 hinten
            y -= sink * t * fz ** 1.5
            z += 0.025 * t * fz ** 2 * (1 - (x / hx) ** 2)
            # Delle links unten (Seite −X)
            dc = (-hx, (y2 + float(p["griff_oben"]) - float(p["griff_hoehe"])) / 2, -hz + e + 0.42 * (2 * hz - 2 * e))
            d = math.hypot(y - dc[1], z - dc[2])
            if x < -hx + 0.03:
                x += 0.05 * s * math.exp(-(d / (0.07 * s)) ** 2)
        return (x, y, z)
    bau.bewegen(ab_schale, verformen)

    # ---------------- Eckschutz an der Schale
    niet_h = 0.0028

    def eckwinkel(i_ecke, ya, yb, dicke=None, breite=None, unten=False, oben=False, niete=True):
        dicke = ez - niet_h if dicke is None else dicke
        wb = float(p["eckschutz_breite"]) if breite is None else breite
        sx = 1 if i_ecke in (0, 1) else -1
        sz = -1 if i_ecke in (0, 3) else 1
        a_ = (sx * (hx - e - wb), sz * hz)
        p0 = (sx * (hx - e), sz * hz)
        p1 = (sx * hx, sz * (hz - e))
        b_ = (sx * hx, sz * (hz - e - wb))
        nf = (0.0, sz * 1.0)
        nc = (sx / math.sqrt(2), sz / math.sqrt(2))
        ns = (sx * 1.0, 0.0)
        aa = (a_[0] + nf[0] * dicke, a_[1] + nf[1] * dicke)
        bb_ = (b_[0] + ns[0] * dicke, b_[1] + ns[1] * dicke)

        def schnitt(pa, na, pb, nb):   # Linien (Punkt + Normale), versetzt um dicke
            qa = (pa[0] + na[0] * dicke, pa[1] + na[1] * dicke)
            qb = (pb[0] + nb[0] * dicke, pb[1] + nb[1] * dicke)
            # Richtungen der Linien
            da, db = (-na[1], na[0]), (-nb[1], nb[0])
            det = da[0] * (-db[1]) + db[0] * da[1]
            t = ((qb[0] - qa[0]) * (-db[1]) + db[0] * (qb[1] - qa[1])) / det
            return (qa[0] + da[0] * t, qa[1] + da[1] * t)
        q1 = schnitt(p0, nf, p0, nc)
        q2 = schnitt(p1, nc, p1, ns)
        profil = [a_, aa, q1, q2, bb_, b_]
        c = ((a_[0] + b_[0]) / 2, 0.0, (a_[1] + b_[1]) / 2)
        for k in range(5):          # Seiten ohne die Sehne b_ -> a_ (liegt in der Schale)
            (xa, za), (xb, zb) = profil[k], profil[k + 1]
            mm = ((xa + xb) / 2, 0.0, (za + zb) / 2)
            bau.flaeche([(xa, ya, za), (xb, ya, zb), (xb, yb, zb), (xa, yb, za)], m_m, _sub(mm, c), tag="eckschutz")
        if unten:
            bau.flaeche([(x, ya, z) for x, z in profil], m_m, (0, -1, 0), tag="eckschutz")
        if oben:
            bau.flaeche([(x, yb, z) for x, z in profil], m_m, (0, 1, 0), tag="eckschutz")
        if niete and not kaputt:    # je ein Niet auf beiden Schenkeln, oben und unten
            for yy in ((ya + 0.04, yb - 0.04) if yb - ya > 0.2 else ((ya + yb) / 2,)):
                for pb, ecke_, nn in ((aa, q1, (0.0, 0.0, sz * 1.0)), (bb_, q2, (sx * 1.0, 0.0, 0.0))):
                    q = ((pb[0] + ecke_[0]) / 2, yy, (pb[1] + ecke_[1]) / 2)      # Mitte des Schenkels außen
                    eu_ = (abs(nn[2]), 0.0, abs(nn[0]))
                    _niet(bau, q, eu_, (0, 1, 0), nn, 0.015, m_m, tag="niet", hoehe=niet_h)
    if p["eckschutz"]:
        for i_ecke in range(4):
            if kaputt and i_ecke == 3:
                eckwinkel(i_ecke, 0.0, 0.32 * H, oben=True)          # oben abgerissen
            else:
                eckwinkel(i_ecke, 0.0, y_b0 - 0.005)

    # ---------------- Kufen
    if p["kufen"]:
        for sz in (-1, 1):
            zc = sz * hz * 0.6
            x1 = hx * 0.85
            if kaputt and sz < 0:
                bau.quader((-x1, 0.0, zc - 0.03), (x1 * 0.55, yk + 0.002, zc + 0.03), m_m, ohne=("+y",), tag="kufe")
                pts = [(x1 * 0.62, 0.0, zc - 0.03), (x1 * 0.62, 0.0, zc + 0.03), (x1, 0.0, zc - 0.02),
                       (x1 * 0.62, yk * 0.8, zc - 0.03), (x1 * 0.62, yk * 0.8, zc + 0.03), (x1 * 0.97, yk * 0.5, zc)]
                bau.huelle(pts, m_m, ohne_unten=True, tag="kufe")
            else:
                bau.quader((-x1, 0.0, zc - 0.03), (x1, yk + 0.002, zc + 0.03), m_m, ohne=("+y",), tag="kufe")

    # ---------------- Front: Warnfeld, Verschlussunterteile
    zf = -hz
    if p["warnfeld"]:
        wx, wy, wb_, wh = (float(v) for v in p["warnfeld"])
        if kaputt:
            wy -= 0.02
        d1 = min(vb + (T / 2 - hz), 0.022)
        pts = []
        for sx_, sy_ in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            pts.append((wx + sx_ * wb_ / 2, wy + sy_ * wh / 2, zf + 0.002))
            pts.append((wx + sx_ * (wb_ / 2 - 0.006), wy + sy_ * (wh / 2 - 0.006), zf - d1))
        if kaputt:   # ein Stück abgebrochen
            pts = [q for q in pts if not (q[0] < wx - wb_ / 4 and q[1] > wy)]
            pts += [(wx - wb_ / 2, wy + wh * 0.05, zf + 0.002), (wx - wb_ / 6, wy + wh / 2, zf + 0.002),
                    (wx - wb_ / 2 + 0.006, wy + wh * 0.05, zf - d1), (wx - wb_ / 6, wy + wh / 2 - 0.006, zf - d1)]
        bau.huelle(pts, m_w, tag="warnfeld")

    nv = int(p["verschluesse"])
    vbreite = float(p["verschluss_breite"])
    v_x = [0.0] if nv == 1 else ([-float(p["verschluss_abstand"]), float(p["verschluss_abstand"])] if nv == 2 else [])
    z_band = -T / 2
    z_max = -T / 2 - vb
    hebel = []
    for k, vx in enumerate(v_x):
        yb_lo = y_b0 - 0.13 * (H / 0.9) ** 0.5
        # Unterteil (an der Schale)
        bau.quader((vx - vbreite / 2, yb_lo, zf - 0.012), (vx + vbreite / 2, yb_lo + 0.05, zf + 0.002), m_m,
                   ohne=("+z",), tag="verschluss")
        if kaputt and k == 0:
            continue                       # Hebel und Haken abgerissen, nur das Unterteil bleibt
        if kaputt:                         # Hebel aufgesprungen: hängt vom Unterteil nach unten
            pts = [(vx + sx_ * (vbreite / 2 - 0.01), y, z) for sx_ in (-1, 1)
                   for y, z in ((yb_lo + 0.035, zf - 0.012), (yb_lo + 0.035, z_max), (yb_lo - 0.11, z_max + 0.004),
                                (yb_lo - 0.11, zf - 0.018))]
            bau.huelle(pts, m_m, tag="verschluss")
            continue
        hebel.append((vx, yb_lo))
    # ---------------- Scharniere hinten
    for k in range(int(p["scharniere"])):
        sx = (k + 0.5) / int(p["scharniere"]) * 2 - 1
        x = sx * hx * 0.6
        bau.quader((x - 0.04, y_b0 - 0.08, hz - 0.002), (x + 0.04, y_b0 - 0.005, T / 2), m_m, ohne=("-z",),
                   tag="scharnier")

    # ---------------- Deckel mit Band (beim zerstörten Modell gekippt)
    ab_deckel = len(bau.P)
    band = _achteck(B / 2, T / 2, e + ez * 0.4)
    if kaputt:
        # Band vorn: rechter Teil abgerissen und nach unten geklappt
        for i in range(8):
            (xa, za), (xb, zb) = band[i], band[(i + 1) % 8]
            if i == 7:
                xm = 0.05 * B
                bau.flaeche([(xa, y_b0, za), (xm, y_b0, za), (xm, y_b1, za), (xa, y_b1, za)], m_m, (0, 0, -1),
                            tag="band")
                lappen = [(xm + 0.01, y_b0, za - 0.001), (xb, y_b0, za - 0.001), (xb, y_b1, za - 0.001),
                          (xm + 0.01, y_b1, za - 0.001)]
                lappen = [_dreh_z(q, xb, y_b1, math.radians(12)) for q in lappen]
                bau.flaeche(lappen, m_m, (0, 0, -1), tag="band")
            else:
                bau.flaeche([(xa, y_b0, za), (xb, y_b0, zb), (xb, y_b1, zb), (xa, y_b1, za)], m_m,
                            ((xa + xb) / 2, 0, (za + zb) / 2), tag="band")
        bau.flaeche(_ring3(band, y_b0), m_m, (0, -1, 0), tag="band")
        bau.flaeche(_ring3(band, y_b1), m_m, (0, 1, 0), tag="band")
    else:
        bau.prisma_y(band, y_b0, y_b1, m_m, tag="band")
    # Deckel
    dl = _achteck(hx, hz, e)
    y_d1 = H - df
    dt = _achteck(hx - df, hz - df, max(e - df * 0.6, 0.008))
    bau.ringe([_ring3(dl, y_b1), _ring3(dl, y_d1)], m_s, _achse, deckel=(False, False), tag="deckel")
    bau.ringe([_ring3(dl, y_d1), _ring3(dt, H)], m_s, _achse, deckel=(False, False), tag="kante")
    oben_w = _Wand((0, H, 0), (1, 0, 0), (0, 0, -1), (0, 1, 0), -hx + df, hx - df, -hz + df, hz - df)
    if p["griffe"] == "schale" or p["stapelmulde"]:
        # Ring vom Achteck zum inneren Rechteck der Mulde
        if p["griffe"] == "schale":
            mx_, mz_, mt = 0.20 * B, 0.13 * T, 0.045 * (H / 0.45)
        else:
            mx_, mz_, mt = hx - df - 0.06, hz - df - 0.06, 0.008
        mi = _achteck(mx_, mz_, min(0.02, mx_ * 0.2))
        mtag = "deckel_mulde" if p["griffe"] == "schale" else "deckel_stapel"
        for i in range(8):
            a_, b_ = dt[i], dt[(i + 1) % 8]
            c_, d_ = mi[(i + 1) % 8], mi[i]
            bau.flaeche([(a_[0], H, a_[1]), (b_[0], H, b_[1]), (c_[0], H, c_[1]), (d_[0], H, d_[1])], m_s,
                        (0, 1, 0), tag="deckel")
        if kaputt:
            # Mulde mit Delle/Riss: Boden als Ring um die Delle
            bau.ringe([_ring3(mi, H), _ring3(mi, H - mt)], m_s, _achse, deckel=(False, False), tag=mtag)
            pts = _ring3(mi, H - mt)
            c = (0.1 * B, H - mt - 0.05 * H, -0.05 * T)
            for i in range(8):
                bau.flaeche([pts[i], pts[(i + 1) % 8], c], m_s, (0, 1, 0), tag=mtag)
            # Riss quer über den Deckel (dunkel)
            rpts = [(-hx + df + 0.02, -0.12 * T), (-0.2 * B, -0.07 * T), (0.0, -0.1 * T), (0.1 * B, -0.05 * T)]
            for k in range(len(rpts) - 1):
                (xa, za), (xb, zb) = rpts[k], rpts[k + 1]
                ya, yb_ = H + 0.0015, H + 0.0015
                if k == len(rpts) - 2:
                    yb_ = H - mt - 0.0
                bau.flaeche([(xa, ya, za - 0.006), (xb, yb_, zb - 0.004), (xb, yb_, zb + 0.004), (xa, ya, za + 0.006)],
                            m_m, (0, 1, 0), farbe=0.15, tag="riss")
        else:
            bau.ringe([_ring3(mi, H), _ring3(mi, H - mt)], m_s, _achse, deckel=(False, True),
                      tag="deckel_mulde" if p["griffe"] == "schale" else "deckel_stapel")
        if p["griffe"] == "schale":
            # Griff quer in der Schale
            gy = H - mt + 0.004
            bau.quader((-mx_ * 0.75, gy, -0.012), (mx_ * 0.75, H - 0.006, 0.012), m_m, ohne=("-y",), tag="griff")
            for sx in (-1, 1):
                bau.quader((sx * mx_ * 0.75 - 0.012, H - mt, -0.012), (sx * mx_ * 0.75 + 0.012, gy, 0.012), m_m,
                           ohne=("-y", "+y"), tag="griff")
    else:
        oben_w.eben(bau, m_s, tag="deckel")
    # Eckschutz am Deckel (über dem Band, bis unter die Fase)
    if p["eckschutz"]:
        for i_ecke in range(4):
            eckwinkel(i_ecke, y_b1 - 0.002, y_d1 - 0.012, breite=float(p["eckschutz_breite"]) * 0.8, oben=True)
    # Hebel/Haken der Verschlüsse sitzen am Band und gehören zum Deckel
    for k, (vx, yb_lo) in enumerate(hebel):
        y_h0, y_h1 = yb_lo + 0.03, y_b1 - 0.015
        pts = [(vx + sx_ * (vbreite / 2 - 0.008), y, z) for sx_ in (-1, 1)
               for y, z in ((y_h0, zf - 0.012), (y_h0, z_max), (y_h1, z_max + 0.002), (y_h1, z_band))]
        bau.huelle(pts, m_m, tag="verschluss")
    if kaputt:
        w = math.radians(4.2)
        bau.bewegen(ab_deckel, lambda q: _dreh_x(q, y_b0, T / 2, w))   # vorn abgesackt (hinten unten fest)
        _in_huelle(bau, (-B / 2, 0.0, -T / 2 - vb), (B / 2, H, T / 2))
        hinweise.append("zerstoert: Deckel vorn um 4° abgesackt, Front aufgerissen, Band und Verschluss abgerissen")
    info = {"zustand": zustand, "fern": False, "schale_oben": round(y_s, 4)}
    return bau, info, hinweise


def _kiste_fern(p, bau, B, T, H, vb, hx, hz, y_s, y_b0, y_b1, df, yk, kaputt, hinweise):
    """Fernstufe: Rechteckringe mit gleicher Außenkontur (Band, Deckelfase), Warnfeld/Verschlüsse/Mulden als Flächen."""
    m_s, m_m, m_w = p["material_schale"], p["material_metall"], p["material_warnung"]

    def rk(hx_, hz_):
        return [(hx_, -hz_), (hx_, hz_), (-hx_, hz_), (-hx_, -hz_)]
    sink = 0.07 * H if kaputt else 0.0
    bau.flaeche(_ring3(rk(hx - 0.01, hz - 0.01), 0.0), m_s, (0, -1, 0))
    r_s = _ring3(rk(hx, hz), y_s)
    if kaputt:
        r_s = [(x, y - (sink if z < 0 else 0.0), z) for x, y, z in r_s]
    bau.ringe([_ring3(rk(hx - 0.01, hz - 0.01), 0.0), _ring3(rk(hx, hz), 0.03 + yk), _ring3(rk(hx, hz), 0.3 * H), r_s],
              m_s, _achse, deckel=(False, False), tag="schale")
    ab = len(bau.P)
    bau.prisma_y(rk(B / 2, T / 2), y_b0, y_b1, m_m, oben=True, unten=True, tag="band")
    bau.ringe([_ring3(rk(hx, hz), y_b1), _ring3(rk(hx, hz), H - df), _ring3(rk(hx - df, hz - df), H)], m_s, _achse,
              deckel=(False, p["griffe"] != "schale"), tag="kante")
    ab_ende = len(bau.P)

    def kippen(ab_, bis_=None):
        if kaputt:
            bau.bewegen(ab_, lambda q: _dreh_x(q, y_b0, T / 2, math.radians(4.2)), bis_)
    kippen(ab, ab_ende)
    zf = -hz - 0.004
    if p["warnfeld"]:
        wx, wy, wb_, wh = (float(v) for v in p["warnfeld"])
        bau.flaeche([(wx - wb_ / 2, wy - wh / 2, zf), (wx + wb_ / 2, wy - wh / 2, zf), (wx + wb_ / 2, wy + wh / 2, zf),
                     (wx - wb_ / 2, wy + wh / 2, zf)], m_w, (0, 0, -1))
    nv = int(p["verschluesse"])
    vbreite = float(p["verschluss_breite"])
    v_x = [0.0] if nv == 1 else ([-float(p["verschluss_abstand"]), float(p["verschluss_abstand"])] if nv == 2 else [])
    for k, vx in enumerate(v_x):
        y0 = y_b0 - 0.13 * (H / 0.9) ** 0.5
        y1 = y_b1 - 0.015 if not (kaputt) else y0 + 0.05
        bau.flaeche([(vx - vbreite / 2, y0, -T / 2 - vb), (vx + vbreite / 2, y0, -T / 2 - vb),
                     (vx + vbreite / 2, y1, -T / 2 - vb), (vx - vbreite / 2, y1, -T / 2 - vb)], m_m, (0, 0, -1))
    if kaputt:   # Loch als dunkle Fläche
        c = (-0.18 * B, 0.36 * H)
        r = 0.15 * min(B, T)
        pts = [(c[0] + r * math.cos(w), c[1] + r * 0.9 * math.sin(w), zf) for w in
               [k * 2 * math.pi / 6 + 0.3 for k in range(6)]]
        bau.flaeche(pts, m_m, (0, 0, -1), farbe=0.1)
    if p["griffe"] == "mulden":
        gb, gh = float(p["griff_breite"]), float(p["griff_hoehe"])
        go = float(p["griff_oben"])
        for sx in (-1, 1):
            x = sx * (hx + 0.002)
            bau.flaeche([(x, go - gh, -gb / 2), (x, go - gh, gb / 2), (x, go, gb / 2), (x, go, -gb / 2)], m_m,
                        (sx, 0, 0), farbe=0.35)
    if p["griffe"] == "schale":   # Deckel oben: Ring um die Griffschale, Schale als dunkle Fläche
        mx_, mz_ = 0.20 * B, 0.13 * T
        ab_schale = len(bau.P)
        aussen_ = rk(hx - df, hz - df)
        innen_ = rk(mx_, mz_)
        for i in range(4):
            a_, b_ = aussen_[i], aussen_[(i + 1) % 4]
            c_, d_ = innen_[(i + 1) % 4], innen_[i]
            bau.flaeche([(a_[0], H, a_[1]), (b_[0], H, b_[1]), (c_[0], H, c_[1]), (d_[0], H, d_[1])], m_s, (0, 1, 0))
        bau.flaeche([(x, H, z) for x, z in innen_], m_m, (0, 1, 0), farbe=0.35)
        kippen(ab_schale)
    return bau, {"zustand": "zerstoert" if kaputt else "intakt", "fern": True}, hinweise


# ----------------------------------------------------------------------------
# palette
# ----------------------------------------------------------------------------
def _palette_teile(p):
    """Lage aller Bretter/Klötze (Dateiachsen): Liste (art, mn, mx)."""
    L, Bz, H, d = float(p["laenge"]), float(p["breite"]), float(p["hoehe"]), float(p["brett_dicke"])
    deck = [float(v) for v in p["deck_bretter"]]
    kz = [float(v) for v in p["klotz_z"]]
    kufen = [float(v) for v in p["kufen_breiten"]]
    if len(kz) != 3 or len(kufen) != 3 or len(deck) < 2:
        raise ValueError("palette: klotz_z und kufen_breiten brauchen je 3 Werte, deck_bretter mindestens 2")
    hk = H - 3 * d
    if hk < 0.03 or sum(deck) > Bz or float(p["quer_breite"]) * 3 > L:
        raise ValueError("palette: Maße passen nicht zusammen (Höhe, Brettbreiten)")
    teile = []
    spalt = (Bz - sum(deck)) / (len(deck) - 1)
    z = -Bz / 2
    for w in deck:
        teile.append(("deck", (-L / 2, H - d, z), (L / 2, H, z + w)))
        z += w + spalt
    qb, kx = float(p["quer_breite"]), float(p["klotz_x"])
    xs = [-L / 2 + kx / 2, 0.0, L / 2 - kx / 2]
    for x in xs:
        teile.append(("quer", (x - qb / 2, H - 2 * d, -Bz / 2), (x + qb / 2, H - d, Bz / 2)))
    zs = [-Bz / 2 + kz[0] / 2, 0.0, Bz / 2 - kz[2] / 2]
    for j, zc in enumerate(zs):
        for x in xs:
            teile.append(("klotz", (x - kx / 2, d, zc - kz[j] / 2), (x + kx / 2, H - 2 * d, zc + kz[j] / 2)))
        teile.append(("kufe", (-L / 2, 0.0, zc - kufen[j] / 2), (L / 2, d, zc + kufen[j] / 2)))
    return teile, xs, zs


def _palette_bauen(bau, p, versatz=(0.0, 0.0, 0.0), oben_frei=None):
    """Holzpalette in `bau` legen. oben_frei(x, z) -> False = dort liegt Last (Nägel weglassen)."""
    L, Bz, H, d = float(p["laenge"]), float(p["breite"]), float(p["hoehe"]), float(p["brett_dicke"])
    a = max(0.0, min(1.0, float(p["abnutzung"] or 0.0)))
    rnd = random.Random(int(p["seed"]) + 101)
    m_h, m_n = p["material_holz"], p["material_nagel"]
    fern = bool(p["fern"])
    holz = bool(p.get("holz_uv"))
    lay = _holz_layout(p) if holz else None
    rnd_uv = random.Random(int(p["seed"]) + 555)
    ox, oy, oz = versatz
    teile, xs, zs = _palette_teile(p)
    LAENGS = {"deck": 0, "quer": 2, "kufe": 0, "klotz": 2}

    def V(q):
        return (q[0] + ox, q[1] + oy, q[2] + oz)

    def uv_teil(ab, art, mn, mx, frisch=()):
        if holz:
            holz_uv(bau, ab, V(mn), V(mx), LAENGS[art], rnd_uv, lay, frisch=frisch)
    ton = {}   # je Brett ein eigener Ton (verwittert), Stirnholz dunkler und wärmer

    def farbe_holz(i_teil, stirn=False, frisch=False):
        t = ton.setdefault(i_teil, 0.80 - a * 0.14 * rnd.random())     # (auch mit holz_uv: gleiche Zufallsfolge)
        if holz:
            # Maserung, Brettton und Stirnholz stehen in der Textur; die Vertexfarbe trägt nur Lage-Wirkungen
            def fh(q, n):
                if frisch:
                    return 1.0
                g = 1.0 - a * 0.20 * max(0.0, 1.0 - (q[1] - oy) / (H * 0.6)) - a * 0.05 * _hash(q[0] * 9, q[2] * 9, q[1] * 9)
                if n[1] < -0.5:
                    g -= a * 0.10
                return g
            return fh

        def f(q, n):
            g = t - a * 0.22 * max(0.0, 1.0 - (q[1] - oy) / (H * 0.6)) - a * 0.06 * _hash(q[0] * 9, q[2] * 9, q[1] * 9)
            if n[1] < -0.5:
                g -= a * 0.12
            if frisch:
                return (1.0, 0.97, 0.9)
            if stirn:
                return (g * 0.78, g * 0.70, g * 0.62)
            return g
        return f
    if fern:
        # Deck als eine Platte, Klötze ohne Deckel/Boden, Kufen
        if holz:
            # Deckplatte ohne Boden, oben je Brett eine Fläche (eigener Maserungsstreifen, Fugen offen)
            y0, y1 = H - 2 * d, H
            ab = len(bau.F)
            bau.quader(V((-L / 2, y0, -Bz / 2)), V((L / 2, y1, Bz / 2)), m_h, ohne=("-y", "+y"), farbe=farbe_holz(0))
            uv_teil(ab, "deck", (-L / 2, y0, -Bz / 2), (L / 2, y1, Bz / 2))
            for art, mn, mx in teile:
                if art != "deck":
                    continue
                ab = len(bau.F)
                bau.flaeche([V((mn[0], y1, mn[2])), V((mn[0], y1, mx[2])), V((mx[0], y1, mx[2])), V((mx[0], y1, mn[2]))],
                            m_h, (0, 1, 0), farbe=farbe_holz(0))
                uv_teil(ab, "deck", (mn[0], y0, mn[2]), (mx[0], y1, mx[2]))
        else:
            ab = len(bau.F)
            bau.quader(V((-L / 2, H - 2 * d, -Bz / 2)), V((L / 2, H, Bz / 2)), m_h, farbe=farbe_holz(0))
            uv_teil(ab, "deck", (-L / 2, H - 2 * d, -Bz / 2), (L / 2, H, Bz / 2))
        for i, (art, mn, mx) in enumerate(teile):
            ab = len(bau.F)
            if art == "klotz":
                bau.quader(V(mn), V(mx), m_h, ohne=("-y", "+y"), farbe=farbe_holz(i, stirn=True))
            elif art == "kufe":
                bau.quader(V(mn), V(mx), m_h, ohne=("-y",), farbe=farbe_holz(i))
            else:
                continue
            uv_teil(ab, art, mn, mx)
        return {"oberkante": round(H + oy, 4)}
    # Ausbrüche: Ecken an den Gabeleinfahrten (Klötze und Kufen außen), als schräg abgeschnittene Kante, frisch hell
    kandidaten = [i for i, (art, mn, mx) in enumerate(teile) if art in ("klotz", "kufe", "deck")
                  and (art != "deck" or abs(mn[2]) > Bz / 2 - 0.01 or abs(mx[2]) > Bz / 2 - 0.01)]
    rnd.shuffle(kandidaten)
    ausbruch = {}
    for i in kandidaten[:int(p["ausbrueche"])]:
        art, mn, mx = teile[i]
        ausbruch[i] = (rnd.choice((-1, 1)), rnd.choice((-1, 1)), rnd.uniform(0.012, 0.022))
    for i, (art, mn, mx) in enumerate(teile):
        f = farbe_holz(i)
        fs = farbe_holz(i, stirn=True)
        ab = len(bau.F)
        if art == "deck":
            # Deckbrett: Mitte geteilt (Farbverlauf), Stirnholz an den Enden, obere Längskanten leicht gefast
            fa = float(p.get("deck_fase", 0.004) or 0.0)
            x0, x1 = mn[0], mx[0]
            y0, y1 = mn[1], mx[1] - 0.0004
            z0, z1 = mn[2], mx[2]
            if fa > 0:
                prof = [(z0, y0), (z1, y0), (z1, y1 - fa), (z1 - fa, y1), (z0 + fa, y1), (z0, y1 - fa)]
            else:
                prof = [(z0, y0), (z1, y0), (z1, y1), (z0, y1)]
            teilung = (x0 + x1) / 2 - 0.2 * L * rnd.random()
            xsplit = [x0, teilung, x1] if p.get("deck_teilung", True) else [x0, x1]
            ringe = [[V((x, y, z)) for z, y in prof] for x in xsplit]
            for r in range(len(ringe) - 1):
                for k in range(len(prof)):
                    a_, b_ = ringe[r][k], ringe[r][(k + 1) % len(prof)]
                    c_, d_ = ringe[r + 1][(k + 1) % len(prof)], ringe[r + 1][k]
                    m = _mitte([a_, b_, c_, d_])
                    zm, ym = (mn[2] + mx[2]) / 2 + oz, (y0 + y1) / 2 + oy
                    if k == 0:
                        continue          # Unterseite liegt auf den Querbrettern (zwischen ihnen kaum sichtbar)
                    bau.flaeche([a_, b_, c_, d_], m_h, (0, m[1] - ym, m[2] - zm), farbe=f)
            # Unterseite nur zwischen den Querbrettern (durch die Einfahrten sichtbar)
            qb = float(p["quer_breite"])
            for xa, xb in ((xs[0] + qb / 2, xs[1] - qb / 2), (xs[1] + qb / 2, xs[2] - qb / 2)):
                bau.flaeche([V((xa, y0, z0)), V((xb, y0, z0)), V((xb, y0, z1)), V((xa, y0, z1))], m_h, (0, -1, 0),
                            farbe=f)
            for x, s_ in ((x0, -1), (x1, 1)):
                bau.flaeche([V((x, y, z)) for z, y in prof], m_h, (s_, 0, 0), farbe=fs)
            uv_teil(ab, art, mn, mx)
            continue
        if i in ausbruch and art in ("klotz", "kufe"):
            sx, sz, g = ausbruch[i]
            if art == "kufe":
                sz = -1 if mn[2] < 0 else 1   # Außenseite
            ecke = (mx[0] if sx > 0 else mn[0], mx[2] if sz > 0 else mn[2])
            pts = []
            for x in (mn[0], mx[0]):
                for z in (mn[2], mx[2]):
                    for y in (mn[1], mx[1]):
                        if (x, z) == ecke and (art == "kufe" or y == mx[1] or True):
                            continue
                        pts.append(V((x, y, z)))
            yy = (mn[1], mx[1])
            for y in yy:
                pts.append(V((ecke[0] - sx * g, y, ecke[1])))
                pts.append(V((ecke[0], y, ecke[1] - sz * g)))
            P, flaechen = bb.huelle(pts)
            c = _mitte(P)
            frisch = []
            for fl in flaechen:
                q = [P[k] for k in fl]
                n = _newell(q)
                if (art == "klotz" and abs(n[1]) > 0.99) or (art == "kufe" and n[1] < -0.99):
                    continue
                schraeg = abs(n[0]) > 0.2 and abs(n[2]) > 0.2
                stirn = art == "klotz" and abs(n[2]) > 0.9
                k_ = bau.flaeche(q, m_h, _sub(_mitte(q), c), farbe=farbe_holz(i, stirn=stirn, frisch=schraeg))
                if schraeg and k_ is not None:
                    frisch.append(k_)
            uv_teil(ab, art, mn, mx, frisch)
            continue
        if art == "klotz":
            # Klotz: Stirnholz vorn/hinten, Seiten normal; oben/unten verdeckt
            x0, y0, z0 = V(mn)
            x1, y1, z1 = V(mx)
            bau.flaeche([(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)], m_h, (0, 0, -1), farbe=fs)
            bau.flaeche([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], m_h, (0, 0, 1), farbe=fs)
            bau.flaeche([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], m_h, (-1, 0, 0), farbe=f)
            bau.flaeche([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], m_h, (1, 0, 0), farbe=f)
            uv_teil(ab, art, mn, mx)
        elif art == "kufe":
            bau.quader(V(mn), V(mx), m_h, ohne=("-y", "-x", "+x"), farbe=f)
            x0, y0, z0 = V(mn)
            x1, y1, z1 = V(mx)
            bau.flaeche([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], m_h, (-1, 0, 0), farbe=fs)
            bau.flaeche([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], m_h, (1, 0, 0), farbe=fs)
            uv_teil(ab, art, mn, mx)
        else:   # quer
            bau.quader(V(mn), V(mx), m_h, ohne=("+y", "-z", "+z"), farbe=f)
            x0, y0, z0 = V(mn)
            x1, y1, z1 = V(mx)
            bau.flaeche([(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)], m_h, (0, 0, -1), farbe=fs)
            bau.flaeche([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], m_h, (0, 0, 1), farbe=fs)
            uv_teil(ab, art, mn, mx)
    # Nagelköpfe: auf jedem Deckbrett über jedem Querbrett, dunkle kleine Quadrate genau auf Oberkante
    n_naegel = 0
    # eigener Nagel-Platz: helle Vertexfarbe; Nägel im Holzmaterial (weniger Surfaces): dunkle Vertexfarbe
    farbe_nagel = (0.30, 0.27, 0.25) if m_n == m_h else 0.7
    if p["naegel"]:
        g = 0.007
        for art, mn, mx in teile:
            if art != "deck":
                continue
            w = mx[2] - mn[2]
            nz = 3 if w > 0.12 else 2
            for x in xs:
                for k in range(nz):
                    zc = mn[2] + w * (k + 1) / (nz + 1) + rnd.uniform(-0.006, 0.006)
                    xc = x + rnd.uniform(-0.03, 0.03)
                    if oben_frei is not None and not oben_frei(xc + ox, zc + oz):
                        continue
                    y = H
                    bau.flaeche([V((xc - g, y, zc - g)), V((xc - g, y, zc + g)), V((xc + g, y, zc + g)),
                                 V((xc + g, y, zc - g))], m_n, (0, 1, 0), farbe=farbe_nagel, tag="nagel")
                    n_naegel += 1
    return {"oberkante": round(H + oy, 4), "naegel": n_naegel, "ausbrueche": len(ausbruch)}


def baue_palette(p):
    bau = _Bau(p["name"], p)
    info = _palette_bauen(bau, p)
    info["fern"] = bool(p["fern"])
    return bau, info, []


# ----------------------------------------------------------------------------
# gitterbox
# ----------------------------------------------------------------------------
def baue_gitterbox(p):
    L, Bz, H = float(p["laenge"]), float(p["breite"]), float(p["hoehe"])
    hf, fu, po, ra = float(p["fuss_hoehe"]), float(p["fuss"]), float(p["pfosten"]), float(p["rahmen"])
    dr, ma = float(p["draht"]), float(p["masche"])
    fern = bool(p["fern"])
    if hf + ra * 3 > H or po * 3 > Bz or ma < dr * 3:
        raise ValueError("gitterbox: Maße passen nicht zusammen")
    a = max(0.0, min(1.0, float(p["abnutzung"] or 0.0)))
    rnd = random.Random(int(p["seed"]) + 7)
    m_s, m_d, m_r = p["material_stahl"], p["material_dunkel"], p["material_rost"]
    m_h = p["material_holz"]
    atlas = bool(p.get("uv_atlas"))
    holzb = bool(p.get("holzboden"))
    bau = _Bau(p["name"], p)

    def farbe(q, n, m, tag):
        if atlas:      # Lack, Rost und Dunkelteile stehen in der Textur; Vertexfarbe nur Schmutz am Boden
            if m == m_h:
                return 0.95 - a * 0.08 * _hash(q[0] * 7, q[2] * 7)
            return max(0.1, 1.0 - a * 0.15 * max(0.0, 1.0 - q[1] / (0.3 * H)) - a * 0.04 * _hash(q[0] * 13, q[1] * 13, q[2] * 13))
        f = 0.92 - a * 0.3 * max(0.0, 1.0 - q[1] / (0.5 * H)) - a * 0.1 * _hash(q[0] * 13, q[1] * 13, q[2] * 13)
        if tag == "boden":
            f -= a * 0.15 * _hash(q[0] * 4, q[2] * 4)
        if m == m_d:
            f = 0.85 - a * 0.2 * max(0.0, 1.0 - q[1] / (0.2 * H))
        if m == m_r:
            f = 0.9 - 0.25 * _hash(q[0] * 31, q[2] * 31)
        return max(0.1, f)
    bau.farbe = farbe
    x0, x1, z0, z1 = -L / 2, L / 2, -Bz / 2, Bz / 2
    y_r0, y_r1 = hf, hf + ra                       # Bodenrahmen
    y_t1 = H - 0.012                               # Oberkante oberer Rahmen (Eckkappen bis H)
    y_t0 = y_t1 - ra
    ecken = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
    # Füße (dunkel) unten an den Ecken, Pfosten (Stahl) bis oben, Eckkappen (dunkel) oben
    for k, (ex, ez_) in enumerate(ecken):
        sx, sz = (1 if ex > 0 else -1), (1 if ez_ > 0 else -1)
        fx = (ex - sx * fu, ex) if sx > 0 else (ex, ex + fu)
        fz = (ez_ - sz * fu, ez_) if sz > 0 else (ez_, ez_ + fu)
        px = (ex - sx * po, ex) if sx > 0 else (ex, ex + po)
        pz = (ez_ - sz * po, ez_) if sz > 0 else (ez_, ez_ + po)
        if fern:
            bau.quader((px[0], 0.0, pz[0]), (px[1], H, pz[1]), m_s, ohne=("-y",))
            continue
        bau.quader((fx[0], 0.0, fz[0]), (fx[1], y_r1 + 0.01, fz[1]), m_d, ohne=("+y",), tag="fuss")
        bau.quader((px[0], y_r1 + 0.01, pz[0]), (px[1], y_t0, pz[1]), m_s, ohne=("-y", "+y"), tag="pfosten")
        bau.quader((fx[0] + sx * 0.0, y_t0, fz[0]), (fx[1], H, fz[1]), m_d, tag="kappe")
        # Unterseite des Fußes
        bau.flaeche([(fx[0], 0.0, fz[0]), (fx[1], 0.0, fz[0]), (fx[1], 0.0, fz[1]), (fx[0], 0.0, fz[1])], m_d,
                    (0, -1, 0), farbe=0.5)
    # Rahmen unten und oben (Vierkant), zwischen den Ecken
    inset = fu if not fern else po
    for (ya, yb), mat in (((y_r0, y_r1), m_d), ((y_t0, y_t1), m_s)):
        if fern and mat == m_d:
            mat = m_s
        for sz in (-1, 1):
            z_a = z0 if sz < 0 else z1 - ra
            bau.quader((x0 + inset, ya, z_a), (x1 - inset, yb, z_a + ra), mat, ohne=("-x", "+x"), tag="rahmen")
        for sx in (-1, 1):
            x_a = x0 if sx < 0 else x1 - ra
            bau.quader((x_a, ya, z0 + inset), (x_a + ra, yb, z1 - inset), mat, ohne=("-z", "+z"), tag="rahmen")
    # Boden (Blech oder Bretter) auf dem unteren Rahmen
    yb_ = y_r1 + 0.004
    lay = _holz_layout(p) if holzb else None
    rnd_uv = random.Random(int(p["seed"]) + 555)
    if holzb:
        # Bretter längs X, liegen auf den Seitenrahmen und den Querträgern, frei vor den senkrechten Drähten
        dk = 0.02
        rand_ = ra * 0.5 + dr + 0.001
        bx0, bx1, bz0, bz1 = x0 + rand_, x1 - rand_, z0 + rand_, z1 - rand_
        nb, spalt = 6, 0.008
        wb = (bz1 - bz0 - spalt * (nb - 1)) / nb
        if fern:
            # eine Unterseite, oben je Brett eine Fläche (Maserung je Brett), Fugen nur in der Textur angedeutet
            ab = len(bau.F)
            bau.flaeche([(bx0, y_r1, bz0), (bx1, y_r1, bz0), (bx1, y_r1, bz1), (bx0, y_r1, bz1)], m_h, (0, -1, 0),
                        tag="holzboden")
            holz_uv(bau, ab, (bx0, y_r1, bz0), (bx1, y_r1 + dk, bz1), 0, rnd_uv, lay)
            for k in range(nb):
                za, zb = bz0 + k * (wb + spalt), bz0 + k * (wb + spalt) + wb + (spalt if k < nb - 1 else 0.0)
                ab = len(bau.F)
                bau.flaeche([(bx0, y_r1 + dk, za), (bx0, y_r1 + dk, zb), (bx1, y_r1 + dk, zb), (bx1, y_r1 + dk, za)],
                            m_h, (0, 1, 0), tag="holzboden")
                holz_uv(bau, ab, (bx0, y_r1, za), (bx1, y_r1 + dk, zb), 0, rnd_uv, lay)
        else:
            for k in range(nb):
                za = bz0 + k * (wb + spalt)
                ab = len(bau.F)
                bau.quader((bx0, y_r1, za), (bx1, y_r1 + dk, za + wb), m_h, ohne=("-y",), tag="holzboden")
                holz_uv(bau, ab, (bx0, y_r1, za), (bx1, y_r1 + dk, za + wb), 0, rnd_uv, lay)
    elif fern:
        bau.quader((x0 + ra * 0.5, y_r1, z0 + ra * 0.5), (x1 - ra * 0.5, yb_, z1 - ra * 0.5), m_s,
                   ohne=("-x", "+x", "-z", "+z"), tag="boden")
    else:
        bau.quader((x0 + ra * 0.5, y_r1, z0 + ra * 0.5), (x1 - ra * 0.5, yb_, z1 - ra * 0.5), m_s, tag="boden")
    if not fern:
        # Querträger unter dem Boden (sichtbar durch die Gabeleinfahrt)
        for xq in (-L / 6, L / 6):
            bau.quader((xq - 0.02, y_r0 + 0.006, z0 + ra), (xq + 0.02, y_r1, z1 - ra), m_d, ohne=("-z", "+z", "+y"),
                       tag="rahmen")
    # Gitter: senkrechte Drähte innen, waagrechte Drahtringe außen davor
    w_y0, w_y1 = y_r1, y_t0
    if fern:
        ma_f, dr_f = 0.2, 0.012
        nh = max(2, int(round((w_y1 - w_y0) / ma_f)) - 1)
        for k in range(nh):
            y = w_y0 + (w_y1 - w_y0) * (k + 1) / (nh + 1)
            for sz in (-1, 1):
                z = z0 if sz < 0 else z1
                bau.flaeche([(x0 + po, y - dr_f / 2, z), (x1 - po, y - dr_f / 2, z), (x1 - po, y + dr_f / 2, z),
                             (x0 + po, y + dr_f / 2, z)], m_s, (0, 0, sz))
            for sx in (-1, 1):
                x = x0 if sx < 0 else x1
                bau.flaeche([(x, y - dr_f / 2, z0 + po), (x, y - dr_f / 2, z1 - po), (x, y + dr_f / 2, z1 - po),
                             (x, y + dr_f / 2, z0 + po)], m_s, (sx, 0, 0))
        for (u0, u1), feste, achse, s_ in (((x0 + po, x1 - po), (z0, z1), "x", None),
                                          ((z0 + po, z1 - po), (x0, x1), "z", None)):
            n = max(2, int(round((u1 - u0) / ma_f)) - 1)
            for k in range(n):
                u = u0 + (u1 - u0) * (k + 1) / (n + 1)
                for f_ in feste:
                    sg = 1 if f_ > 0 else -1
                    if achse == "x":
                        bau.flaeche([(u - dr_f / 2, w_y0, f_), (u + dr_f / 2, w_y0, f_), (u + dr_f / 2, w_y1, f_),
                                     (u - dr_f / 2, w_y1, f_)], m_s, (0, 0, sg))
                    else:
                        bau.flaeche([(f_, w_y0, u - dr_f / 2), (f_, w_y0, u + dr_f / 2), (f_, w_y1, u + dr_f / 2),
                                     (f_, w_y1, u - dr_f / 2)], m_s, (sg, 0, 0))
        info = {"fern": True}
        if atlas:
            info["atlas"] = _gitter_atlas(bau, p, {}, [], (m_s, m_d, m_r))
        return bau, info, []
    t = dr / 2
    ins_v = ra * 0.5                     # senkrechte Drähte etwas innerhalb der Rahmenaußenkante
    n_draehte = 0
    senk = {}                            # Wand -> Lagen der senkrechten Drähte (für die Schweißpunkte im Atlas)
    # senkrecht: an jeder Wand
    for (u0, u1), f_, achse in (((x0 + fu, x1 - fu), z0 + ins_v, "x"), ((x0 + fu, x1 - fu), z1 - ins_v, "x"),
                                ((z0 + fu, z1 - fu), x0 + ins_v, "z"), ((z0 + fu, z1 - fu), x1 - ins_v, "z")):
        n = max(1, int(round((u1 - u0) / ma)))
        for k in range(1, n):
            u = u0 + (u1 - u0) * k / n
            senk.setdefault((achse, f_ > 0), []).append(u)
            if achse == "x":
                bau.quader((u - t, w_y0, f_ - t), (u + t, w_y1, f_ + t), m_s, ohne=("-y", "+y"), tag="draht")
            else:
                bau.quader((f_ - t, w_y0, u - t), (f_ + t, w_y1, u + t), m_s, ohne=("-y", "+y"), tag="draht")
            n_draehte += 1
    # waagrecht: Ringe außen vor den senkrechten Drähten (berühren sie)
    nh = max(1, int(round((w_y1 - w_y0) / ma)))
    ringe = []
    for k in range(1, nh):
        y = w_y0 + (w_y1 - w_y0) * k / nh
        ringe.append(y)
        for sz in (-1, 1):
            zc = (z0 + ins_v - dr) if sz < 0 else (z1 - ins_v + dr)
            bau.quader((x0 + po, y - t, zc - t), (x1 - po, y + t, zc + t), m_s, ohne=("-x", "+x"), tag="draht")
        for sx in (-1, 1):
            xc = (x0 + ins_v - dr) if sx < 0 else (x1 - ins_v + dr)
            bau.quader((xc - t, y - t, z0 + po), (xc + t, y + t, z1 - po), m_s, ohne=("-z", "+z"), tag="draht")
        n_draehte += 4
    # Scheuerstellen (Rost) auf der Oberkante des oberen Rahmens (im Atlas-Modus stehen sie in der Textur)
    for k in range(0 if atlas else int(p["scheuerstellen"])):
        lang = rnd.random() < 0.6
        g = rnd.uniform(0.03, 0.08)
        y = y_t1 + 0.0008
        if lang:
            sz = rnd.choice((-1, 1))
            xc = rnd.uniform(x0 + fu + g, x1 - fu - g)
            za, zb = (z0, z0 + ra) if sz < 0 else (z1 - ra, z1)
            pts = [(xc - g, y, za + 0.004), (xc + g * 0.8, y, za + 0.002), (xc + g, y, zb - 0.006), (xc - g * 0.7, y, zb - 0.003)]
        else:
            sx = rnd.choice((-1, 1))
            zc = rnd.uniform(z0 + fu + g, z1 - fu - g)
            xa, xb = (x0, x0 + ra) if sx < 0 else (x1 - ra, x1)
            pts = [(xa + 0.004, y, zc - g), (xb - 0.003, y, zc - g * 0.8), (xb - 0.005, y, zc + g), (xa + 0.002, y, zc + g * 0.6)]
        bau.flaeche(pts, m_r, (0, 1, 0), tag="rost")
    info = {"fern": False, "draehte": n_draehte, "maschen_hoehe": nh}
    if atlas:
        info["atlas"] = _gitter_atlas(bau, p, senk, ringe, (m_s, m_d, m_r))
    return bau, info, []


def _gitter_atlas(bau, p, senk, ringe, metall, pad=0.012):
    """Planare UVs je Wand/Deckfläche für die Metallflächen der Gitterbox und die Beschreibung der Atlas-Regionen mit
    Rostgründen (für ``detail_texturen.rost_atlas``). Atlas in Metern: oben vorn | hinten, darunter links | rechts,
    unten Deckflächen oben | unten. Drähte nehmen die Wand ihrer Lage (auch Seitenflächen: schmale Streifen)."""
    L, Bz, H = float(p["laenge"]), float(p["breite"]), float(p["hoehe"])
    hf, fu, po, ra = float(p["fuss_hoehe"]), float(p["fuss"]), float(p["pfosten"]), float(p["rahmen"])
    x0, x1, z0, z1 = -L / 2, L / 2, -Bz / 2, Bz / 2
    y_r0, y_r1 = hf, hf + ra
    y_t1 = H - 0.012
    y_t0 = y_t1 - ra
    Wm, Hm = 2 * L + pad, 2 * H + Bz + 2 * pad
    lage = {"vorn": (0.0, 0.0, L, H), "hinten": (L + pad, 0.0, L, H), "links": (0.0, H + pad, Bz, H),
            "rechts": (Bz + pad, H + pad, Bz, H), "oben": (0.0, 2 * H + 2 * pad, L, Bz),
            "unten": (L + pad, 2 * H + 2 * pad, L, Bz)}

    def proj(reg, q):
        x, y, z = q
        return {"vorn": (x - x0, y), "hinten": (x1 - x, y), "links": (z - z0, y), "rechts": (z1 - z, y),
                "oben": (x - x0, z1 - z), "unten": (x - x0, z1 - z)}[reg]

    def uv(reg, a, b):
        ox, oy, A, B = lage[reg]
        a = max(0.0, min(A, a))
        b = max(0.0, min(B, b))
        return ((ox + a) / Wm, 1.0 - (oy + (B - b)) / Hm)
    for fi, (idx, m, g) in enumerate(bau.F):
        if m not in metall:
            continue
        pts = [bau.P[k] for k in idx]
        c = _mitte(pts)
        n = _norm(_newell(pts))
        if bau.tags[fi] == "draht":
            d = {"vorn": c[2] - z0, "hinten": z1 - c[2], "links": c[0] - x0, "rechts": x1 - c[0]}
            reg = min(d, key=d.get)
        elif abs(n[1]) > 0.7:
            reg = "oben" if c[1] > H / 2 else "unten"
        elif abs(n[2]) >= abs(n[0]):
            reg = "vorn" if c[2] < 0 else "hinten"
        else:
            reg = "links" if c[0] < 0 else "rechts"
        bau.UV[fi] = [uv(reg, *proj(reg, q)) for q in pts]
    regionen = []
    for reg, (ox, oy, A, B) in lage.items():
        r = {"name": reg, "uv": (ox / Wm, 1.0 - (oy + B) / Hm, (ox + A) / Wm, 1.0 - oy / Hm), "groesse_m": (A, B)}
        if reg in ("vorn", "hinten", "links", "rechts"):
            us = senk.get(("x" if reg in ("vorn", "hinten") else "z", reg in ("hinten", "rechts")), [])
            if reg in ("vorn", "hinten"):
                aa = [(u - x0) if reg == "vorn" else (x1 - u) for u in us]
            else:
                aa = [(u - z0) if reg == "links" else (z1 - u) for u in us]
            r.update({
                "schwerkraft": True, "boden_b": 0.0,
                "dunkel": [(0, 0, fu, y_r1 + 0.01), (A - fu, 0, A, y_r1 + 0.01), (0, y_r0, A, y_r1),
                           (0, y_t0, fu, H), (A - fu, y_t0, A, H)],
                "schweiss": [(a_, y) for a_ in aa for y in ringe] + [(a_, y) for a_ in aa for y in (y_r1, y_t0)]
                            + [(a_, y) for a_ in (po, A - po) for y in ringe],
                "kanten": [(fu, y_t0, A - fu, y_t0), (fu, y_t1, A - fu, y_t1), (fu, y_r1, A - fu, y_r1),
                           (po, y_r1, po, y_t0), (A - po, y_r1, A - po, y_t0), (0, y_r1 + 0.01, fu, y_r1 + 0.01),
                           (A - fu, y_r1 + 0.01, A, y_r1 + 0.01)],
            })
        elif reg == "oben":
            r.update({"schwerkraft": False,
                      "dunkel": [(0, 0, fu, fu), (A - fu, 0, A, fu), (0, B - fu, fu, B), (A - fu, B - fu, A, B)],
                      "scheuer": [(fu, B - ra, A - fu, B), (fu, 0, A - fu, ra), (0, fu, ra, B - fu), (A - ra, fu, A, B - fu)]})
        else:
            r.update({"schwerkraft": False, "dunkel": [(0, 0, A, B)], "grundrost": 0.35})
        regionen.append(r)
    return {"regionen": regionen, "groesse_m": (Wm, Hm)}


# ----------------------------------------------------------------------------
# sackpalette
# ----------------------------------------------------------------------------
class _Sack:
    """Gefüllter Sack (Kissen) als glattes Gitter: Länge entlang u (lokal), Breite v, Höhe h.

    Form wie ein echter Schüttgutsack: Querschnitt mit runder, leicht flacher Oberseite und steilen, nach außen
    gewölbten Flanken (Bauch), zu den vernähten Enden hin flach auslaufend; an den vier Ecken stehen Zipfel ab.
    Unregelmäßige Beulen (glattes Rauschen je Sack), Falten zu den Ecken, Druckmulde, wo ein Sack obenauf liegt.
    Der Sack liegt mit seinem Rand genau auf der Auflage (``unterlage(x, z)``); die Unterseite wird nicht gebaut.
    Gemeinsame Punkte + weiche Schattierung: rund trotz weniger Dreiecke (nah 9 × 8 Vierecke, fern 3 × 3)."""

    S_NAH = [-1.0, -0.9, -0.7, -0.46, -0.22, 0.0, 0.22, 0.46, 0.7, 0.9, 1.0]
    T_NAH = [-1.0, -0.92, -0.72, -0.4, 0.0, 0.4, 0.72, 0.92, 1.0]
    S_FERN = [-1.0, -0.45, 0.45, 1.0]
    T_FERN = [-1.0, -0.55, 0.55, 1.0]

    def __init__(self, cx, cz, laenge, breite, hoehe, drehung, material, unterlage, rnd, fern=False):
        self.cx, self.cz, self.L, self.B, self.H = cx, cz, laenge, breite, hoehe
        self.w = math.radians(drehung)
        self.m = material
        self.unter = unterlage          # f(x, z) -> Höhe der Auflage
        self.rnd = rnd
        self.fern = fern
        self.falten = [rnd.uniform(-0.5, 0.5) for _ in range(2)]
        self.beulen = [(rnd.uniform(-0.8, 0.8), rnd.uniform(-0.7, 0.7), rnd.uniform(-1, 1)) for _ in range(4)]
        self.zipfel = [rnd.uniform(0.6, 1.4) for _ in range(4)]
        self.druck = []                 # [(x, z, laenge, breite, drehung, tiefe)] Mulden, wo etwas aufliegt
        self.liegt_auf_saecken = False
        self.brueckt = False            # geschlossen, liegt auf den Kuppen und überbrückt Fugen (Zwickel)
        self.presse = 0.004             # so tief drückt sich die Unterseite an den Auflagen ein (weich)
        self.durchhang = 0.035          # Durchhang über einer Fuge (m)
        self._ebene = None
        self._traeger = None

    def welt(self, u, v):
        c, s = math.cos(self.w), math.sin(self.w)
        return self.cx + u * c - v * s, self.cz + u * s + v * c

    def lokal(self, x, z):
        c, s = math.cos(-self.w), math.sin(-self.w)
        dx, dz = x - self.cx, z - self.cz
        return dx * c - dz * s, dx * s + dz * c

    def dicke(self, u):
        """Höhenfaktor je Längenposition: in der Mitte voll, zu den Nähten hin flach."""
        t = min(1.0, abs(u) / (self.L / 2))
        return max(0.0, 1 - t ** 3.2) ** 0.55

    def halbbreite(self, s):
        return self.B / 2 * (1.0 + 0.05 * (1 - s * s))

    @staticmethod
    def quer(tv):
        """Querschnitt (0 = Mitte, 1 = Rand): rund, oben leicht flach, Flanken steil."""
        return max(0.0, 1 - tv ** 2.4) ** 0.55

    def beule(self, s, t):
        """Glatte Unregelmäßigkeit der Oberseite (Faktor um 1)."""
        f = 1.0
        for su, tv, a in self.beulen:
            f += 0.07 * a * math.exp(-((s - su) ** 2 + (t - tv) ** 2) / 0.18)
        return f

    def mulde(self, x, z):
        """Eindrückung (m) durch aufliegende Last."""
        d = 0.0
        for (mx, mz, ml, mb, mw, tiefe) in self.druck:
            c, sn = math.cos(-math.radians(mw)), math.sin(-math.radians(mw))
            dx, dz = x - mx, z - mz
            a_, b_ = dx * c - dz * sn, dx * sn + dz * c
            ta, tb = abs(a_) / (ml / 2), abs(b_) / (mb / 2)
            if ta < 1 and tb < 1:
                d = max(d, tiefe * (1 - ta ** 4) * (1 - tb ** 2) ** 2)
        return d

    def basis(self, u, v):
        x, z = self.welt(u, v)
        return self.unter(x, z)

    def ebene(self, u, v):
        """Bezugshöhe der Oberseite: Auflage geglättet (der Sack hängt durch, die Oberseite bleibt ruhig)."""
        if self._ebene is None:
            hs = [self.basis(a * self.L / 2, b * self.B / 2) for a in (-0.7, 0.0, 0.7) for b in (-0.7, 0.0, 0.7)]
            self._ebene = sum(hs) / len(hs)
        return max(self._ebene, self.basis(u, v) - 0.6 * self.H * self.dicke(u) * self.quer(abs(v) / (self.B / 2)))

    def hoehe(self, u, v):
        """Oberseite über der Auflage (m) an lokaler Stelle (ohne Bauch-Versatz)."""
        s = max(-1.0, min(1.0, u / (self.L / 2)))
        t = max(-1.0, min(1.0, v / self.halbbreite(s)))
        return self.H * self.dicke(u) * self.quer(abs(t)) * self.beule(s, t)

    def oben(self, x, z):
        """Höhe der Oberseite über (x, z) (für einen Sack obendrauf) oder None."""
        u, v = self.lokal(x, z)
        if abs(u) > self.L / 2 or abs(v) > self.halbbreite(u / (self.L / 2)):
            return None
        return self.ebene(u, v) + self.hoehe(u, v) - self.mulde(x, z)

    # ---- überbrückender Sack (oben): Unterseite liegt auf den Kuppen, spannt über die Fugen ----
    @staticmethod
    def _huelle_oben(xs, ys):
        """Obere konvexe Hülle eines Profils (gespannte Schnur über die Kuppen), an den xs ausgewertet."""
        h = []
        for p_ in zip(xs, ys):
            while len(h) >= 2 and ((h[-1][0] - h[-2][0]) * (p_[1] - h[-2][1])
                                   - (h[-1][1] - h[-2][1]) * (p_[0] - h[-2][0])) >= 0:
                h.pop()
            h.append(p_)
        out, k = [], 0
        for x in xs:
            while k < len(h) - 2 and h[k + 1][0] < x:
                k += 1
            (x0, y0), (x1, y1) = h[k], h[min(k + 1, len(h) - 1)]
            out.append(y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0))
        return out

    NS, NT = 41, 25

    def _traeger_rechnen(self):
        """Unterseite U(s, t) auf einem Raster: max(Auflage − presse, gespannte Hülle − Durchhang in den Fugen)."""
        NS, NT = self.NS, self.NT
        ss = [-1 + 2 * i / (NS - 1) for i in range(NS)]
        ts = [-1 + 2 * j / (NT - 1) for j in range(NT)]
        A = [[self.basis(s_ * self.L / 2, t_ * self.B / 2) for t_ in ts] for s_ in ss]
        Eu = [[0.0] * NT for _ in range(NS)]
        Ev = [[0.0] * NT for _ in range(NS)]
        for j in range(NT):
            col = self._huelle_oben(ss, [A[i][j] for i in range(NS)])
            for i in range(NS):
                Eu[i][j] = col[i]
        for i in range(NS):
            row = self._huelle_oben(ts, A[i])
            for j in range(NT):
                Ev[i][j] = row[j]
        # Diagonalen: die Kuppen an den Ecken spannen auch über die Mitte (sonst Sattel über dem Fugenkreuz)
        Ed = [[max(Eu[i][j], Ev[i][j]) for j in range(NT)] for i in range(NS)]
        for vz in (1, -1):
            for k in range(-(NT - 1), NS + NT):
                lin = [(i, (i - k) * vz if vz > 0 else k - i) for i in range(NS)]
                lin = [(i, j) for i, j in lin if 0 <= j < NT]
                if len(lin) < 3:
                    continue
                env = self._huelle_oben(list(range(len(lin))), [A[i][j] for i, j in lin])
                for (i, j), e_ in zip(lin, env):
                    Ed[i][j] = max(Ed[i][j], e_)
        U = [[0.0] * NT for _ in range(NS)]
        T = [[0.0] * NT for _ in range(NS)]
        for i in range(NS):
            for j in range(NT):
                e = Ed[i][j]
                luecke = e - A[i][j]
                g = min(1.0, max(0.0, luecke / 0.06))
                g = g * g * (3 - 2 * g)
                U[i][j] = max(A[i][j] - self.presse, e - self.durchhang * g)
                T[i][j] = e - 0.5 * self.durchhang * g            # Oberseite hängt nur halb so stark durch
        for _ in range(3):                                         # Oberseite ruhig (gefüllter Sack, kein Abdruck)
            T = [[sum(T[min(NS - 1, max(0, i + a))][min(NT - 1, max(0, j + b))] for a in (-1, 0, 1) for b in (-1, 0, 1))
                  / 9.0 for j in range(NT)] for i in range(NS)]
        self._traeger = (U, T)

    def _raster(self, feld, s, t):
        NS, NT = self.NS, self.NT
        x = (max(-1.0, min(1.0, s)) + 1) / 2 * (NS - 1)
        y = (max(-1.0, min(1.0, t)) + 1) / 2 * (NT - 1)
        i, j = min(NS - 2, int(x)), min(NT - 2, int(y))
        fx, fy = x - i, y - j
        return ((feld[i][j] * (1 - fy) + feld[i][j + 1] * fy) * (1 - fx)
                + (feld[i + 1][j] * (1 - fy) + feld[i + 1][j + 1] * fy) * fx)

    def unterseite(self, u, v):
        if self._traeger is None:
            self._traeger_rechnen()
        return self._raster(self._traeger[0], u / (self.L / 2), v / (self.B / 2))

    def _oberseite_bezug(self, u, v):
        if self._traeger is None:
            self._traeger_rechnen()
        return self._raster(self._traeger[1], u / (self.L / 2), v / (self.B / 2))

    def punkt_unten(self, s, t):
        """Punkt der Unterseite (nur ``brueckt``): gleiche Grundrisslage wie oben, Höhe = Unterseite."""
        u, v = s * self.L / 2, t * self.halbbreite(s)
        if abs(s) >= 0.999 and abs(t) >= 0.999:
            k = (0 if s < 0 else 2) + (0 if t < 0 else 1)
            u += math.copysign(0.018, s) * self.zipfel[k]
            v += math.copysign(0.022, t) * self.zipfel[k]
        x, z = self.welt(u, v)
        return (x, self.unterseite(u, v), z)

    def punkt(self, s, t):
        """Gitterpunkt (Datei) für Längenparameter s und Querparameter t (je −1..1)."""
        L2 = self.L / 2
        hb = self.halbbreite(s)
        u = s * L2
        v = t * hb
        h = self.hoehe(u, v)
        # Bauch: Flanken wölben sich auf halber Höhe nach außen
        if abs(t) > 0.5:
            v += math.copysign(1, t) * 0.10 * self.H * self.dicke(u) * math.sin(math.pi * min(1.0, self.quer(abs(t)) * 1.4))
        # Zipfel an den Ecken: Naht ragt etwas heraus
        if abs(s) >= 0.999 and abs(t) >= 0.999:
            k = (0 if s < 0 else 2) + (0 if t < 0 else 1)
            u += math.copysign(0.018, s) * self.zipfel[k]
            v += math.copysign(0.022, t) * self.zipfel[k]
        # Falten zu den Ecken (abwechselnd hoch/tief nahe der Naht)
        if not self.fern and 0.6 < abs(s) < 0.999 and 0.1 < abs(t) < 0.999:
            ts_ = self.T_BRUECKE_NAH if self.brueckt else self.T_NAH
            i = ts_.index(t) if t in ts_ else 0
            h += (0.010 if i % 2 else -0.008) * (1 - abs(t)) * (1.4 + self.falten[0 if s < 0 else 1])
        x, z = self.welt(u, v)
        if self.brueckt:
            un = self.unterseite(u, v)
            if abs(s) >= 0.999 or abs(t) >= 0.999:
                return (x, un, z)                     # Rand: Ober- und Unterseite treffen sich (Naht)
            return (x, max(self._oberseite_bezug(u, v) + h, un + 0.015), z)
        b0 = self.basis(u, v)
        if abs(s) >= 0.999 or abs(t) >= 0.999:
            y = b0 + (0.004 if abs(s) >= 0.999 and abs(t) < 0.999 else 0.0)      # Naht und Rand liegen auf
            if self.liegt_auf_saecken:
                y -= 0.012          # in die unteren Säcke eingedrückt (kein Lichtspalt)
        else:
            y = max(self.ebene(u, v) + h - self.mulde(x, z), b0 + 0.015)
        return (x, y, z)

    T_BRUECKE_NAH = [-1.0, -0.84, -0.5, 0.0, 0.5, 0.84, 1.0]      # oben (Rand liegt nicht am Boden: weniger Spalten)
    T_UNTEN_NAH = [0.6, 0.0, -0.6]
    T_UNTEN_FERN = [0.55, -0.55]

    def bauen(self, bau):
        ss = self.S_FERN if self.fern else self.S_NAH
        ts = self.T_FERN if self.fern else (self.T_BRUECKE_NAH if self.brueckt else self.T_NAH)
        if not self.fern:
            ss = [s + (0.03 * self.falten[0] if 0 < i < len(ss) - 1 else 0.0) for i, s in enumerate(ss)]
        gitter = [[self.punkt(s, t) for t in ts] for s in ss]
        if self.brueckt:
            # geschlossen: hinter dem Rand (t = 1) läuft die Unterseite zurück bis t = −1 (Spalte doppelt = Naht)
            unten = self.T_UNTEN_FERN if self.fern else self.T_UNTEN_NAH
            for r, s in enumerate(ss):
                gitter[r] = gitter[r] + [self.punkt_unten(s, t) for t in unten] + [gitter[r][0]]
        # Stoffkoordinaten in Metern (Bogenlänge), für eine kachelbare Gewebe-/Papiertextur
        uv = []
        for r, zeile in enumerate(gitter):
            acc, row = 0.0, []
            for i, q in enumerate(zeile):
                if i:
                    acc += math.dist(q, zeile[i - 1])
                row.append([acc, 0.0])
            uv.append(row)
        for i in range(len(ts)):
            acc = 0.0
            for r in range(len(gitter)):
                if r:
                    acc += math.dist(gitter[r][i], gitter[r - 1][i])
                uv[r][i][1] = acc
        cx, cz = self.cx, self.cz

        def innen(q):
            u, _ = self.lokal(q[0], q[2])
            x_, z_ = self.welt(u * 0.8, 0.0)
            if self.brueckt:
                un = self.unterseite(u * 0.8, 0.0)
                return (x_, un + 0.5 * (self.punkt(u * 0.8 / (self.L / 2), 0.0)[1] - un), z_)
            return (x_, self.basis(u * 0.8, 0.0) + self.H * 0.15, z_)
        bau.gitter(gitter, self.m, innen, uv=uv, tag="sack")
        return self


def baue_sackpalette(p):
    a = max(0.0, min(1.0, float(p["abnutzung"] or 0.0)))
    rnd = random.Random(int(p["seed"]) + 3)
    fern = bool(p["fern"])
    pal = dict(STANDARD["palette"])
    pal.update(p["palette"] or {})
    pal.update({"fern": fern, "abnutzung": a, "seed": p["seed"], "material_holz": p["material_holz"],
                "material_nagel": p["material_nagel"], "material_werte": p["material_werte"],
                "holz_uv": bool(p.get("holz_uv")), "holz_atlas": p.get("holz_atlas")})
    luecken = bool(p.get("luecken"))
    L, Bz, Hp = float(pal["laenge"]), float(pal["breite"]), float(pal["hoehe"])
    bau = _Bau(p["name"], p)
    m_f, m_p = p["material_stoff"], p["material_papier"]
    saecke = p["saecke"] or [
        {"x": -0.30, "z": -0.25, "laenge": 0.62, "breite": 0.50, "hoehe": 0.245, "drehung": 1.5, "material": "papier"},
        {"x": 0.31, "z": -0.245, "laenge": 0.62, "breite": 0.50, "hoehe": 0.24, "drehung": -1.0, "material": "papier"},
        {"x": -0.30, "z": 0.26, "laenge": 0.62, "breite": 0.50, "hoehe": 0.24, "drehung": -1.5, "material": "stoff"},
        {"x": 0.30, "z": 0.255, "laenge": 0.62, "breite": 0.50, "hoehe": 0.245, "drehung": 2.0, "material": "stoff"},
        {"x": 0.02, "z": 0.03, "laenge": 0.62, "breite": 0.48, "hoehe": 0.25, "drehung": 84.0, "material": "stoff",
         "oben": True},
    ]
    unten = []

    def deck(x, z):
        return Hp

    def auflage(x, z):
        h = Hp
        for s_ in unten:
            o_ = s_.oben(x, z)
            if o_ is not None and o_ > h:
                h = o_
        return h

    gebaut = []
    oben_saecke = [sd for sd in saecke if sd.get("oben")]
    for sd in saecke:
        mat = m_p if sd.get("material") == "papier" else m_f
        s_ = _Sack(float(sd["x"]), float(sd["z"]), float(sd["laenge"]), float(sd["breite"]), float(sd["hoehe"]),
                   float(sd.get("drehung", 0.0)), mat, auflage if sd.get("oben") else deck, rnd, fern)
        s_.liegt_auf_saecken = bool(sd.get("oben"))
        s_.brueckt = luecken and bool(sd.get("oben"))
        gebaut.append((s_, bool(sd.get("oben"))))
        if not sd.get("oben"):
            s_.druck = [(float(o["x"]), float(o["z"]), float(o["laenge"]) * 0.95, float(o["breite"]) * 0.8,
                         float(o.get("drehung", 0.0)), 0.015 if luecken else 0.025) for o in oben_saecke]
            unten.append(s_)
    ab_saecke = len(bau.P)
    for s_, ist_oben in gebaut:
        ton = 0.92 - a * 0.1 * rnd.random()

        def f(q, n, m, tag, s_=s_, ton=ton):
            c, s2 = math.cos(-s_.w), math.sin(-s_.w)
            dx, dz = q[0] - s_.cx, q[2] - s_.cz
            u = (dx * c - dz * s2) / (s_.L / 2)
            g = ton
            if abs(u) > 0.9:
                g -= 0.18                               # Saum/Naht dunkler
            g -= a * 0.25 * max(0.0, 1.0 - (q[1] - Hp) / 0.08)   # Staub/Schmutz unten
            g -= a * 0.08 * _hash(q[0] * 17, q[1] * 17, q[2] * 17)
            if n[1] > 0.6:
                g += 0.03
            return max(0.2, min(1.0, g))
        bau.farbe = f
        s_.bauen(bau)
    ab_pal = len(bau.P)
    if p["huelle"]:            # Säcke in die gewünschte Hülle einpassen (die Palette bleibt, wie sie ist)
        _einpassen(bau, ab_saecke, ab_pal, [float(v) for v in p["huelle"]], Hp)

    def frei(x, z):
        return all(s_.oben(x, z) is None for s_ in unten)
    info_pal = _palette_bauen(bau, pal, oben_frei=frei)
    info = {"fern": fern, "saecke": len(gebaut), **info_pal}
    return bau, info, []


def _einpassen(bau, ab, bis, huelle, boden):
    """Punkte [ab, bis) in x/z/Höhe auf die Hülle strecken (Boden bleibt)."""
    xmin, xmax, zmin, zmax, hmax = huelle
    pts = bau.P[ab:bis]
    mnx, mxx = min(q[0] for q in pts), max(q[0] for q in pts)
    mnz, mxz = min(q[2] for q in pts), max(q[2] for q in pts)
    mxy = max(q[1] for q in pts)
    for i in range(ab, bis):
        x, y, z = bau.P[i]
        x = xmin + (x - mnx) / (mxx - mnx) * (xmax - xmin)
        z = zmin + (z - mnz) / (mxz - mnz) * (zmax - zmin)
        y = boden + (y - boden) / (mxy - boden) * (hmax - boden)
        bau.P[i] = (x, y, z)


# ----------------------------------------------------------------------------
# Registrierung: Bauer liefern (bau, info, hinweise) -> Netz für bausteine.py
# ----------------------------------------------------------------------------
def _bauer(fn):
    def baue(p):
        bau, info, hinweise = fn(p)
        netz = bau.fertig(p["_oben"])
        info = dict(info, dreiecke=netz.dreiecke())
        kol = None
        if p.get("kollision"):
            kol = bs.Netz(p["name"] + "-convcolonly")
            mn, mx = netz.bbox()
            bb.koerper(kol, [(x, y, z) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])], None)
        # Anker (Blender-Achsen): Auflage oben (Stapeln/Fracht, Mitte der Hülle) und Standpunkt unten
        mn, mx = netz.bbox()
        oben = info.get("oberkante", bs.aus(mx, p["_oben"])[1])
        anker = {"oben": bs.ein((0.0, oben, 0.0), p["_oben"]), "boden": bs.ein((0.0, 0.0, 0.0), p["_oben"])}
        richtung = {"oben": bs.ein((0.0, 1.0, 0.0), p["_oben"]), "boden": bs.ein((0.0, -1.0, 0.0), p["_oben"])}
        return netz, kol, anker, richtung, info, hinweise
    return baue


BAUER = {"kiste": _bauer(baue_kiste), "palette": _bauer(baue_palette), "gitterbox": _bauer(baue_gitterbox),
         "sackpalette": _bauer(baue_sackpalette)}


def registrieren(modul) -> None:
    global bs, bb
    bs = modul
    import bausteine_bau
    bb = bausteine_bau
    if bb.bs is None:
        bb.registrieren(modul)
    modul.STANDARD.update(STANDARD)
    modul.BAUER.update(BAUER)
    modul.URSPRUNG.update(URSPRUNG)
