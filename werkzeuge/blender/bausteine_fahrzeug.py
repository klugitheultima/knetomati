"""Fahrzeug-Bausteine für die Bauteil-Bibliothek: rad, achse, leuchte, fuge, sticker_flaeche, kette.

Wird von `bausteine.py` geladen und dort registriert (`registrieren(bausteine_modul)`), damit Aufruf, Achsen,
Export und extras genau wie bei den übrigen Bausteinen laufen. Reiner Rechenteil ohne bpy.
Innen Blender-Koordinaten (Z oben); Parameterpunkte/-richtungen sind Dateiachsen (Y oben, vorne −Z).
Fahrzeug-Vertrag: vorne = −Z, rechts = +X, oben = +Y; Räder drehen um ihre lokale X-Achse, Ursprung = Nabe.
"""
from __future__ import annotations

import math

bs = None   # das Modul bausteine (wird in registrieren gesetzt, vermeidet einen Kreis-Import)

MATERIALIEN = {
    "Rubber": ("#161616", 0.0, 0.9),
    "Rim": ("#b4b9bf", 0.9, 0.35),
    "Plastic": ("#1b1c1e", 0.0, 0.6),
    "Gap": ("#0a0a0b", 0.0, 0.95),
    "Kettenband": ("#242424", 0.4, 0.75),
    "Laufrolle": ("#3a3c40", 0.6, 0.5),
}

# Lichtfarben (sRGB) und Leuchtstärke je Leuchtenart; die Engine darf die Stärke zum Schalten skalieren
LICHT_ARTEN = {
    "scheinwerfer": ("#fff3d8", 2.0),
    "ruecklicht": ("#cf141c", 1.5),
    "bremslicht": ("#ff1d1d", 2.0),
    "blinker": ("#ff8800", 2.0),
    "rueckfahrlicht": ("#f5f5f5", 1.5),
    "positionslicht": ("#fff8ea", 1.0),
    "warnlicht": ("#2a5cff", 2.0),
    "frei": ("#ffffff", 1.0),
}

STANDARD = {
    "rad": {
        "durchmesser": 0.66,          # Reifen außen (Physik: fest, ändert sich durch Optik nie)
        "breite": 0.21,               # Reifenbreite
        "felge_d": None,              # Felgen-Durchmesser (Reifensitz); None = 0,62 × durchmesser
        "speichen": 5,                # 0 = geschlossene Scheibe
        "profil": "strasse",          # glatt | strasse (zwei Rillen) | stollen (Profilblöcke)
        "stollen_hoehe": None,        # nur stollen: Blockhöhe in m; None = min(0,012, 0,3 × Flanke) (Pkw)
        "stollen_zahl": None,         # nur stollen: Blöcke je Reihe am Umfang; None = segmente / 2 (mindestens 8)
        "seite": "rechts",            # rechts: Felgen-Außenseite zeigt nach +X; links: nach −X (gespiegelt)
        "segmente": 32,               # um die Achse
        "detail": "voll",             # voll | sparsam: sparsam = Reifenquerschnitt mit 6 statt 10 Punkten, Felgenbett
                                      # und Nabe mit halber Teilung, Stollen ohne verdeckte Unterseite; so reichen etwa
                                      # doppelt so viele Segmente (rundere Silhouette) bei gleicher Dreieckszahl
        "material_reifen": "Rubber",
        "material_felge": "Rim",
        # Radnabe und Anschluss an die Achse (alles rotationssymmetrisch: dreht mit, ohne dass man es sieht)
        "nabe_d": None,               # Nabendurchmesser; None = 0,24 × Felgendurchmesser (mindestens 5 cm)
        "nabenkappe": False,          # Kappe außen auf der Nabe (schließt das Achsloch)
        "radmuttern": 0,              # Anzahl Radmuttern auf der Nabenstirn (0 = keine)
        "traeger_d": None,            # Nabenträger/Nabenmotor innen (Trommel), Durchmesser; None = keiner.
                                      # Passt zum Baustein „achse“ mit gleichem traeger_d/traeger_ueberstand
        "traeger_ueberstand": 0.03,   # so weit ragt der Träger innen über die Reifenflanke hinaus
        "material_nabe": None,        # Nabe, Kappe, Muttern, Träger; None = material_felge (kein zusätzlicher Platz)
        "kollision": False,           # Zylinder als -colonly (Fahrphysik nutzt meist Strahlen, keinen Körper)
        "name": "Rad",
    },
    "achse": {
        # Feste Radaufhängung einer Achse (beide Seiten) zwischen Rumpf und Rad: obere/untere Querlenker,
        # Lagerböcke am Rumpf, schräges Federbein. Gehört zum festen Fahrzeugteil (Body oder Axle-Knoten).
        # Lenkachse = Senkrechte durch die Radmitte (Fahrzeug-Vertrag: Steer-Knoten in der Radmitte).
        "spur": 1.6,                  # Abstand der Radmitten (Datei-X)
        "rad_breite": 0.21,           # wie rad.breite
        "traeger_d": 0.2,             # wie rad.traeger_d (Trommel am Rad, zwischen den Lenkern)
        "traeger_ueberstand": 0.03,   # wie rad.traeger_ueberstand
        "lenkbar": False,             # True: Lenker enden in Achsschenkellagern über/unter der Trommel (Lenkachse);
                                      # False: Lenker enden an einem festen Radträger mit Lagerschild innen vor der Trommel
        "rumpf_x": 0.45,              # Abstand der Rumpfwand (Lenkerlager) von der Mitte
        "rumpf_y": [-0.08, 0.10],     # Höhe der Lenkerlager am Rumpf relativ zur Radmitte [unten, oben]
        "gabel": 0.18,                # halber Abstand (Datei-Z) der zwei Lenkerlager je Lenker am Rumpf
        "spalt": 0.012,               # Luft zwischen festen Teilen und Rad/Träger (Prüfung: nichts schneidet in Ruhe)
        "lager_d": None,              # Achsschenkellager; None = 0,25 × traeger_d (mindestens 3 cm)
        "lager_hoehe": None,          # None = 0,25 × traeger_d (Oberkante muss unter dem Felgenbett bleiben)
        "lenker_dicke": None,         # Lenkerquerschnitt (Höhe); None = 0,15 × traeger_d (mindestens 2 cm)
        "daempfer": True,             # Federbein vom unteren Lenker schräg hoch zur Rumpfwand
        "daempfer_oben_y": None,      # Höhe des oberen Federbeinlagers relativ zur Radmitte; None = rumpf_y[1] + 0,1
        "seiten": "beide",            # beide | links | rechts
        "segmente": 8,                # Rundteile (Lager, Federbein)
        "material": "Steel",          # Lenker, Kolbenstange
        "material_dunkel": "SteelDark",   # Lagerböcke, Lager, Dämpferrohr, Radträger
        "name": "Achse",
    },
    "leuchte": {
        "art": "scheinwerfer",        # scheinwerfer | ruecklicht | bremslicht | blinker | rueckfahrlicht |
                                      # positionslicht | warnlicht | frei
        "form": "rund",               # rund | rechteck
        "durchmesser": 0.18,          # rund
        "breite": 0.22,               # rechteck (quer)
        "hoehe": 0.08,                # rechteck
        "ecken_radius": 0.0,          # rechteck: abgerundete Ecken
        "tiefe": 0.035,               # so weit steht die Linse vor der Montagefläche
        "einsenken": None,            # so tief steckt das Gehäuse in der Fläche; None = 0,4 × tiefe
        "richtung": [0, 0, -1],       # Leuchtrichtung (Dateiachsen); Standard vorne
        "oben_richtung": [0, 1, 0],   # Bezug für „oben“ bei rechteckigen Leuchten
        "farbe": None,                # None = Farbe der Art
        "staerke": None,              # Emissionsstärke; None = Wert der Art
        "gehaeuse": True,             # dunkler Gehäusering (Material `material_gehaeuse`)
        "material_gehaeuse": "Plastic",   # z. B. ein vorhandener Platz wie „SteelDark“, wenn nur feste Plätze erlaubt sind
        "segmente": 16,
        "material": None,             # eigener Materialname je Leuchte; None = gleich dem Namen
        "kollision": False,
        "name": "Leuchte",
    },
    "fuge": {
        "punkte": [[0, 0.3, -0.5], [0, 1.0, -0.5], [0, 1.0, 0.5], [0, 0.3, 0.5]],   # auf der Fläche (Dateiachsen)
        "normale": [1, 0, 0],         # Flächennormale (nach außen)
        "normalen": None,             # optional je Punkt eine Normale (gewölbte Flächen)
        "geschlossen": False,
        "breite": 0.008,              # sichtbare Spaltbreite
        "dicke": 0.003,               # Leiste reicht dicke/2 unter und ueberstand über die Fläche
        "ueberstand": 0.0015,
        "ecken_radius": 0.03,         # Ecken der Polylinie ausrunden (0 = spitz)
        "material": "Gap",
        "kollision": False,
        "name": "Fuge",
    },
    "sticker_flaeche": {
        "breite": 0.6,                # entlang u
        "hoehe": 0.4,                 # entlang v
        "normale": [1, 0, 0],         # Blickrichtung des Aufklebers (nach außen)
        "oben_richtung": [0, 1, 0],   # v zeigt dorthin
        "abstand": 0.0015,            # über der Fläche
        "raster": [1, 1],             # Unterteilung [u, v] (für Wölbung)
        "kruemmung": None,            # Radius der Wölbung um die v-Achse (gewölbte Tür); None = eben
        "alpha": 0.0,                 # 0 = unsichtbar, bis das Spiel eine Textur einsetzt
        "material": None,             # None = gleich dem Namen
        "kollision": False,
        "name": "Sticker",
    },
    "kette": {
        "x": 0.0,                     # Bandmitte quer (Datei-X)
        "breite": 0.6,                # Bandbreite (X)
        "dicke": 0.08,                # Banddicke (außen auf die Rollen gelegt)
        "rollen": [                   # Rollen in der Seitenebene: Datei-Y (oben) und Datei-Z (−Z = vorne), Radius in m
            {"name": "Antrieb", "y": 0.6, "z": -2.1, "radius": 0.36},
            {"name": "Leitrad", "y": 0.55, "z": 2.1, "radius": 0.32},
        ],
        "laufrollen": None,           # Kurzform: {"anzahl", "radius", "y", "z_von", "z_bis"} -> Laufrolle_1 … n
        "glied_laenge": 0.3,          # Wunsch-Teilung; angepasst auf ganze Glieder über die Bandlänge
        "uv": True,                   # UV.x in Gliedern entlang des Bandes, UV2 = Rollenachse (Y, Z), UV.x der Rollen =
                                      # Radius in Gliedern (für einen Laufwerk-Shader)
        "bogen_segmente": 24,         # Punkte je vollem Kreis beim Umschlingen der Rollen (Vielfaches von 4)
        "rollen_mesh": True,          # Rollen als Zylinder mitbauen (sonst nur das Band)
        "rollen_seiten": 12,
        "rollen_anliegend": False,    # True: Rollen-n-Eck so groß, dass tiefste/höchste Kante genau auf dem Sollradius liegt
                                      # (bündig am Band); False: 0,97 × Radius (Rolle bleibt sicher unter dem Band)
        "rollen_breite": None,        # None = 0,8 × breite
        "nabe": True,                 # Nabendeckel auf der Außenseite der Rollen
        "seite": None,                # links | rechts: Außenseite für die Naben; None = nach dem Vorzeichen von x
        "material": "Kettenband",
        "material_rollen": "Laufrolle",
        "material_nabe": None,        # None = material_rollen
        "material_werte": None,       # {Materialname: {"farbe": "#rrggbb", "metall": 0.4, "rauheit": 0.7}} (eigene Werte)
        "kollision": False,
        "name": "Kette",
    },
}

URSPRUNG = {
    "rad": "Nabe (Radmitte); Drehachse lokal X, Felgen-Außenseite +X (seite=rechts) bzw. −X (links)",
    "achse": "Achsmitte zwischen den Radmitten (Höhe der Nabe); Räder bei x = ±spur/2",
    "leuchte": "Montagepunkt auf der Fläche (Mitte); die Linse steht `tiefe` in `richtung` davor",
    "fuge": "wie die Pfadpunkte (Dateiachsen)",
    "sticker_flaeche": "Mitte des Aufklebers auf der Fläche (die Fläche liegt `abstand` darüber)",
    "kette": "Fahrzeugursprung: x und die Rollenlagen (y, z) gelten unverändert (Teil an Position 0 setzen); "
             "Rollenachsen parallel X",
}


# ----------------------------------------------------------------------------
# Hilfen
# ----------------------------------------------------------------------------
def _rahmen(richtung, oben):
    """Orthonormales Bezugssystem (d, o, r): d = richtung, o = oben senkrecht dazu, r = o × d (rechts vom Betrachter,
    der gegen d auf die Fläche schaut)."""
    d = bs.v_norm(richtung)
    if bs.v_len(d) < 0.5:
        raise ValueError("Richtung darf nicht (0, 0, 0) sein")
    o = bs.v_sub(oben, bs.v_mul(d, bs.v_dot(oben, d)))
    if bs.v_len(o) < 1e-6:   # oben parallel zur Richtung: irgendeine Senkrechte
        o = (1.0, 0.0, 0.0) if abs(d[0]) < 0.9 else (0.0, 1.0, 0.0)
        o = bs.v_sub(o, bs.v_mul(d, bs.v_dot(o, d)))
    o = bs.v_norm(o)
    r = bs.v_cross(o, d)
    return d, o, r


def _richtung_ein(v, oben):
    """Dateirichtung -> Blender (wie Punkte)."""
    return bs.ein(v, oben)


def drehkoerper(netz, profil, material, segmente, scharf_j=(), glatt=True):
    """Drehkörper um die X-Achse: profil = geschlossene Schleife [(x, r), …] (r > 0). scharf_j: Profilpunkte, an
    denen die Umfangskante hart sein soll (Profilknick)."""
    m = netz._mat(material)
    k = len(profil)
    basis = len(netz.verts)
    for i in range(segmente):
        t = 2 * math.pi * i / segmente
        c, s = math.cos(t), math.sin(t)
        netz.verts.extend((x, r * c, r * s) for (x, r) in profil)
    for i in range(segmente):
        a, b = basis + i * k, basis + ((i + 1) % segmente) * k
        for j in range(k):
            j2 = (j + 1) % k
            netz.faces.append(((a + j, b + j, b + j2, a + j2), m, glatt))
    for j in scharf_j:
        for i in range(segmente):
            a, b = basis + i * k + j, basis + ((i + 1) % segmente) * k + j
            netz.scharf.add((min(a, b), max(a, b)))


def _quader_frei(netz, mitte, achsen, halb, material):
    """Gedrehter Quader: achsen = drei Einheitsvektoren, halb = halbe Kantenlängen."""
    (a, b, c), (ha, hb, hc) = achsen, halb

    def p(sa, sb, sc):
        return bs.v_add(mitte, bs.v_add(bs.v_add(bs.v_mul(a, sa * ha), bs.v_mul(b, sb * hb)), bs.v_mul(c, sc * hc)))

    r0 = [p(-1, -1, -1), p(-1, 1, -1), p(-1, 1, 1), p(-1, -1, 1)]
    r1 = [p(1, -1, -1), p(1, 1, -1), p(1, 1, 1), p(1, -1, 1)]
    netz.ringe([r0, r1], material, laengs_scharf=True)


def _block_offen(netz, mitte, achsen, halb, material):
    """Wie _quader_frei, aber ohne die Unterseite (−c), die im Reifen steckt: 5 Flächen, 10 Dreiecke."""
    (a, b, c), (ha, hb, hc) = achsen, halb
    m = netz._mat(material)

    def p(sa, sb, sc):
        return bs.v_add(mitte, bs.v_add(bs.v_add(bs.v_mul(a, sa * ha), bs.v_mul(b, sb * hb)), bs.v_mul(c, sc * hc)))

    i0 = len(netz.verts)
    for sa in (-1, 1):
        for sb in (-1, 1):
            for sc in (-1, 1):
                netz.verts.append(p(sa, sb, sc))
    v = lambda sa, sb, sc: i0 + ((sa > 0) * 4 + (sb > 0) * 2 + (sc > 0))
    flaechen = [(v(-1, -1, 1), v(1, -1, 1), v(1, 1, 1), v(-1, 1, 1)),      # oben (Lauffläche)
                (v(-1, -1, -1), v(1, -1, -1), v(1, -1, 1), v(-1, -1, 1)),  # vorn/hinten am Umfang
                (v(-1, 1, 1), v(1, 1, 1), v(1, 1, -1), v(-1, 1, -1)),
                (v(-1, -1, -1), v(-1, -1, 1), v(-1, 1, 1), v(-1, 1, -1)),  # Seiten
                (v(1, -1, 1), v(1, -1, -1), v(1, 1, -1), v(1, 1, 1))]
    for f in flaechen:
        netz.faces.append((f, m, False))
        for k in range(4):
            e = (f[k], f[(k + 1) % 4])
            netz.scharf.add((min(e), max(e)))


def _keil(netz, punkte_innen, punkte_aussen, material):
    """Prisma aus zwei gleich langen Querschnitten (innen/außen), Kanten hart."""
    netz.ringe([punkte_innen, punkte_aussen], material, laengs_scharf=True)


def _spiegeln_x(netz, ab_vertex=0):
    netz.verts[ab_vertex:] = [(-x, y, z) for (x, y, z) in netz.verts[ab_vertex:]]


def _gerundetes_rechteck(b, h, r, je_ecke=3):
    """Umriss (u, v) eines Rechtecks mit runden Ecken, gegen den Uhrzeigersinn."""
    r = max(0.0, min(r, b / 2 - 1e-4, h / 2 - 1e-4))
    if r <= 1e-5:
        return bs.rechteck_profil(b, h)
    pts = []
    for (cx, cy, w0) in ((b / 2 - r, -h / 2 + r, -90), (b / 2 - r, h / 2 - r, 0), (-b / 2 + r, h / 2 - r, 90),
                         (-b / 2 + r, -h / 2 + r, 180)):
        for k in range(je_ecke + 1):
            w = math.radians(w0 + 90 * k / je_ecke)
            pts.append((cx + r * math.cos(w), cy + r * math.sin(w)))
    return pts


# ----------------------------------------------------------------------------
# rad
# ----------------------------------------------------------------------------
def _traeger_fase(rd):
    return min(0.03, 0.15 * rd)


def traeger_innen(rad_breite, traeger_d, traeger_ueberstand):
    """Wie weit der Nabenträger des Rades (rad.traeger_d) innen über die Radmitte hinausragt (m, positiv)."""
    return rad_breite / 2 + traeger_ueberstand


def baue_rad(p):
    D, B = float(p["durchmesser"]), float(p["breite"])
    if D <= 0.05 or B <= 0.01:
        raise ValueError("rad: durchmesser > 0,05 m und breite > 0,01 m nötig")
    R, w = D / 2, B / 2
    rf = float(p["felge_d"]) / 2 if p.get("felge_d") is not None else 0.62 * R
    if not 0.2 * R <= rf <= 0.95 * R:
        raise ValueError(f"rad: felge_d muss zwischen 0,4 × und 1,9 × Radius liegen (ist {2 * rf:.3f} m)")
    seg = max(12, int(p["segmente"]))
    seite = p["seite"]
    if seite not in ("rechts", "links"):
        raise ValueError("rad.seite: rechts | links")
    profil = p["profil"]
    if profil not in ("glatt", "strasse", "stollen"):
        raise ValueError("rad.profil: glatt | strasse | stollen")
    detail = p.get("detail") or "voll"
    if detail not in ("voll", "sparsam"):
        raise ValueError("rad.detail: voll | sparsam")
    sparsam = detail == "sparsam"
    mr, mf = p["material_reifen"], p["material_felge"]
    netz = bs.Netz(p["name"])
    h = R - rf                                  # Flankenhöhe
    # --- Reifen: Querschnitt als geschlossene Schleife (x quer, r radial), außen herum
    hb = min(0.012, 0.3 * h) if profil == "stollen" else 0.0   # Stollenhöhe: Blöcke enden genau bei R
    if profil == "stollen" and p.get("stollen_hoehe") is not None:
        hb = float(p["stollen_hoehe"])
        if not 0.002 <= hb <= 0.6 * h:
            raise ValueError(f"rad.stollen_hoehe: 0,002 m bis 0,6 × Flankenhöhe ({0.6 * h:.3f} m)")
    Rk = R - hb                                 # Lauffläche der Karkasse
    lauf = [(-0.78 * w, Rk), (0.78 * w, Rk)]
    rillen = []
    if profil == "strasse":
        g, tief = min(0.006, 0.05 * B), min(0.008, 0.25 * h)
        lauf = [(-0.78 * w, R)]
        for xr in (-0.3 * w, 0.3 * w):
            lauf += [(xr - g, R), (xr - g, R - tief), (xr + g, R - tief), (xr + g, R)]
            rillen.append(xr)
        lauf.append((0.78 * w, R))
    if sparsam and profil != "strasse":
        # Wulst, Flankenbauch, Schulter: die Silhouette von vorn/oben bleibt, nur die feine Flankenkrümmung fällt weg
        reifen = [(-0.86 * w, rf + 0.002), (-w, rf + 0.55 * h), (-0.9 * w, Rk)] + [(0.9 * w, Rk), (w, rf + 0.55 * h),
                                                                                  (0.86 * w, rf + 0.002)]
    else:
        reifen = ([(-0.86 * w, rf + 0.002), (-w, rf + 0.30 * h), (-0.99 * w, rf + 0.72 * h), (-0.93 * w, Rk - 0.08 * h)]
                  + lauf
                  + [(0.93 * w, Rk - 0.08 * h), (0.99 * w, rf + 0.72 * h), (w, rf + 0.30 * h), (0.86 * w, rf + 0.002)])
    scharf = [0, len(reifen) - 1]
    if profil == "strasse":
        scharf += list(range(5, 5 + 8))
    n0 = len(netz.faces)
    drehkoerper(netz, reifen, mr, seg, scharf_j=scharf)
    if profil == "stollen":
        nb = max(4, int(p["stollen_zahl"])) if p.get("stollen_zahl") else max(8, seg // 2)
        lb = 2 * math.pi * R / nb * 0.55       # Blocklänge am Umfang
        for i in range(nb):
            for reihe, xm in enumerate((-0.42 * w, 0.42 * w)):
                t = 2 * math.pi * (i + 0.5 * reihe) / nb
                radial = (0.0, math.cos(t), math.sin(t))
                tang = (0.0, -math.sin(t), math.cos(t))
                rm = math.sqrt(R * R - (lb / 2) ** 2) - hb / 2 - 0.002   # Blockecken enden genau bei R
                mitte = (xm, rm * radial[1], rm * radial[2])
                if sparsam:
                    _block_offen(netz, mitte, ((1.0, 0.0, 0.0), tang, radial), (0.36 * w, lb / 2, hb / 2 + 0.002), mr)
                else:
                    _quader_frei(netz, mitte, ((1.0, 0.0, 0.0), tang, radial), (0.36 * w, lb / 2, hb / 2 + 0.002), mr)
    tri_reifen = sum(len(f[0]) - 2 for f in netz.faces[n0:])
    # --- Felge: Felgenbett mit Hörnern, Nabe, Speichen oder Scheibe (Außenseite +X)
    n1 = len(netz.faces)
    wb = 0.86 * w
    t = max(0.008, 0.03 * rf)                   # Wandstärke Felgenbett
    horn = min(0.014, 0.25 * h)
    bett = [(-wb, rf - t), (-wb, rf + horn), (-wb + 0.6 * horn, rf + horn), (-wb + 0.6 * horn, rf),
            (wb - 0.6 * horn, rf), (wb - 0.6 * horn, rf + horn), (wb, rf + horn), (wb, rf - t)]
    seg_f = max(12, seg // 2) if sparsam else seg
    if sparsam:   # Bett mit äußerem Horn; der innere Wulst des Reifens deckt die gröbere Teilung ab
        bett = [(-wb, rf - t), (-wb, rf), (wb - 0.6 * horn, rf), (wb, rf + horn), (wb, rf - t)]
    drehkoerper(netz, bett, mf, seg_f, scharf_j=range(len(bett)), glatt=False)
    rn = max(0.12 * rf, 0.025)                  # Nabe
    if p.get("nabe_d") is not None:
        rn = float(p["nabe_d"]) / 2
        if not 0.01 <= rn <= 0.75 * rf:
            raise ValueError(f"rad.nabe_d: 2 cm bis 1,5 × Felgenradius ({1.5 * rf:.3f} m)")
    ra = 0.35 * rn                              # Achsloch
    xs = 0.45 * wb                              # Ebene der Speichen (zur Außenseite versetzt)
    seg_n = max(8, seg // 4) if sparsam else max(8, seg // 2)
    nabe = [(xs - 0.5 * wb, ra), (xs - 0.5 * wb, rn), (xs + 0.55 * wb, rn), (xs + 0.55 * wb, ra)]
    drehkoerper(netz, nabe, mf, seg_n, scharf_j=range(4), glatt=False)
    ns = int(p["speichen"])
    if ns < 0:
        raise ValueError("rad.speichen: 0 (Scheibe) oder mehr")
    st = max(0.012, 0.09 * wb)                  # Speichendicke (axial)
    if ns == 0:
        scheibe = [(xs - st / 2, rn * 0.98), (xs - st / 2, rf - t * 0.5), (xs + st / 2, rf - t * 0.5),
                   (xs + st / 2, rn * 0.98)]
        drehkoerper(netz, scheibe, mf, seg_f, scharf_j=range(4), glatt=False)
    else:
        for i in range(ns):
            phi = 2 * math.pi * i / ns + math.pi / 2
            rad_ = (0.0, math.cos(phi), math.sin(phi))
            tang = (0.0, -math.sin(phi), math.cos(phi))
            r0, r1 = rn * 0.9, rf - t * 0.5
            b0 = min(0.6 * rn, 0.8 * 2 * math.pi * rn / ns)
            b1 = min(0.45 * 2 * math.pi * rf / ns, 0.5 * rf)

            def quer(r, b, x_aussen):
                c = bs.v_mul(rad_, r)
                return [bs.v_add(c, bs.v_add(bs.v_mul(tang, -b / 2), (xs - st / 2, 0.0, 0.0))),
                        bs.v_add(c, bs.v_add(bs.v_mul(tang, b / 2), (xs - st / 2, 0.0, 0.0))),
                        bs.v_add(c, bs.v_add(bs.v_mul(tang, b / 2), (x_aussen, 0.0, 0.0))),
                        bs.v_add(c, bs.v_add(bs.v_mul(tang, -b / 2), (x_aussen, 0.0, 0.0)))]

            _keil(netz, quer(r0, b0, xs + st / 2 + 0.3 * st), quer(r1, b1, xs + st / 2), mf)
    tri_felge = sum(len(f[0]) - 2 for f in netz.faces[n1:])
    # --- Radnabe: Kappe, Muttern, Nabenträger innen (alles rotationssymmetrisch bzw. am Rad befestigt)
    n2 = len(netz.faces)
    mn = p.get("material_nabe") or mf
    x_stirn = xs + 0.55 * wb                    # Außenstirn der Nabe
    eps = 0.002                                 # Profilpunkte auf der Achse (geschlossener Drehkörper)
    if p.get("nabenkappe"):
        rk = 0.55 * rn
        drehkoerper(netz, [(x_stirn - 0.005, eps), (x_stirn - 0.005, rk), (x_stirn + 0.22 * rn, 0.75 * rk),
                           (x_stirn + 0.28 * rn, eps)], mn, seg_n, scharf_j=(1, 2), glatt=False)
    nm = int(p.get("radmuttern") or 0)
    if nm < 0:
        raise ValueError("rad.radmuttern: 0 oder mehr")
    if nm:
        rm, hm = 0.80 * rn, 0.13 * rn           # Lochkreis, Mutterngröße
        for i in range(nm):
            phi = 2 * math.pi * (i + 0.5) / nm
            radial = (0.0, math.cos(phi), math.sin(phi))
            tang = (0.0, -math.sin(phi), math.cos(phi))
            mitte = (x_stirn + hm / 2, rm * radial[1], rm * radial[2])
            _block_offen(netz, mitte, (radial, tang, (1.0, 0.0, 0.0)), (hm / 2, hm / 2, hm / 2), mn)
    traeger = None
    if p.get("traeger_d") is not None:
        rd = float(p["traeger_d"]) / 2
        ue = float(p.get("traeger_ueberstand") or 0.0)
        if not rn < rd <= rf - t - 0.01:
            raise ValueError(f"rad.traeger_d: größer als die Nabe ({2 * rn:.3f} m) und mindestens 2 cm kleiner als "
                             f"das Felgenbett ({2 * (rf - t):.3f} m)")
        x_a = xs - st / 2 - 0.004               # bis an die Speichen bzw. Radscheibe
        x_i = -(w + ue)                         # innen über die Reifenflanke hinaus
        f = _traeger_fase(rd)
        # Trommel mit Fase innen und Mulde in der Mitte (innen offen zur Nabe hin, kein verdeckter Deckel)
        drehkoerper(netz, [(x_a, 0.9 * rn), (x_a, rd), (x_i + f, rd), (x_i, rd - f), (x_i, 0.45 * rd)], mn,
                    max(10, seg_f), scharf_j=range(0, 5), glatt=False)
        traeger = {"d_m": round(2 * rd, 5), "innen_m": round(-x_i, 5), "aussen_m": round(x_a, 5)}   # ab Radmitte
    tri_nabe = sum(len(f[0]) - 2 for f in netz.faces[n2:])
    if seite == "links":
        _spiegeln_x(netz)
    sx = 1.0 if seite == "rechts" else -1.0
    kol = None
    if p["kollision"]:
        kol = bs.Netz(p["name"] + "-colonly")
        kol.rohr([(-w, 0.0, 0.0), (w, 0.0, 0.0)], R, None, seiten=12, oben=(0.0, 0.0, 1.0))
    anker = {"nabe": (0.0, 0.0, 0.0), "aufstand": (0.0, 0.0, -R), "aussen": (sx * w, 0.0, 0.0)}
    richtung = {"nabe": (sx, 0.0, 0.0), "aufstand": (0.0, 0.0, -1.0), "aussen": (sx, 0.0, 0.0)}
    if traeger:
        anker["traeger_innen"] = (-sx * traeger["innen_m"], 0.0, 0.0)
        richtung["traeger_innen"] = (-sx, 0.0, 0.0)
    info = {"radius_m": round(R, 5), "durchmesser_m": round(D, 5), "breite_m": round(B, 5),
            "felge_d_m": round(2 * rf, 5), "umfang_m": round(2 * math.pi * R, 5), "achse": "x",
            "dreiecke_reifen": tri_reifen, "dreiecke_felge": tri_felge, "rillen": len(rillen), "detail": detail,
            "abweichung_kreis_m": round(R * (1 - math.cos(math.pi / seg)), 5), "nabe_d_m": round(2 * rn, 5),
            "dreiecke_nabe": tri_nabe}
    if traeger:
        info["traeger"] = traeger
    return netz, kol, anker, richtung, info, []


# ----------------------------------------------------------------------------
# achse (feste Radaufhängung zwischen Rumpf und Rad)
# ----------------------------------------------------------------------------
def baue_achse(p):
    """Querlenker-Aufhängung für beide Räder einer Achse. Alles fest (gehört zum Rumpf bzw. Axle-Knoten); das Rad
    trägt die rotationssymmetrische Trommel (rad.traeger_d), deshalb sieht man beim Rollen nichts drehen.
    lenkbar: Lenker enden in Achsschenkellagern genau über/unter der Trommel auf der Lenkachse (Senkrechte durch die
    Radmitte) – beim Lenken dreht die Trommel zwischen den Lagern, alle Abstände bleiben gleich.
    Sonst: Lenker enden an einem festen Radträger mit Lagerschild, `spalt` vor der Trommel-Innenseite."""
    oben = p["_oben"]
    h = float(p["spur"]) / 2
    w = float(p["rad_breite"]) / 2
    rd = float(p["traeger_d"]) / 2
    ue = float(p["traeger_ueberstand"])
    sp = float(p["spalt"])
    if h <= 0 or w <= 0 or rd <= 0 or sp < 0:
        raise ValueError("achse: spur, rad_breite, traeger_d > 0 und spalt ≥ 0 nötig")
    innen = traeger_innen(2 * w, 2 * rd, ue)     # Trommel-Innenseite ab Radmitte
    rl = max(0.015, float(p["lager_d"]) / 2) if p.get("lager_d") is not None else max(0.015, 0.125 * 2 * rd)
    lh = float(p["lager_hoehe"]) if p.get("lager_hoehe") is not None else 0.25 * 2 * rd
    dl = float(p["lenker_dicke"]) if p.get("lenker_dicke") is not None else max(0.02, 0.15 * 2 * rd)
    yl = rd + sp + lh / 2                       # Lenkerhöhe an der Lenkachse (±)
    u_rumpf = float(p["rumpf_x"]) - h           # Rumpfwand, vom Rad aus (negativ = innen)
    u_knie = -(innen + sp + 0.6 * dl + 0.02)    # hier gabelt sich der Lenker
    if u_rumpf > u_knie - dl:
        raise ValueError(f"achse: rumpf_x ({p['rumpf_x']}) liegt zu nah am Rad – höchstens "
                         f"{h + u_knie - dl:.3f} m (Trommel innen bei {h - innen:.3f} m)")
    ry = [float(v) for v in p["rumpf_y"]]
    if len(ry) != 2:
        raise ValueError("achse.rumpf_y: [unten, oben]")
    gabel = float(p["gabel"])
    lenkbar = bool(p["lenkbar"])
    seiten = {"beide": (-1, 1), "links": (-1,), "rechts": (1,)}.get(p["seiten"])
    if seiten is None:
        raise ValueError("achse.seiten: beide | links | rechts")
    n = max(6, int(p["segmente"]))
    m, md = p["material"], p["material_dunkel"]
    netz = bs.Netz(p["name"])
    oben_b = (0.0, 0.0, 1.0)

    def zyl(a, b, r, mat, seg=n, deckel=True):
        """Zylinder a -> b (Blenderpunkte)."""
        d = bs.v_norm(bs.v_sub(b, a))
        o = (1.0, 0.0, 0.0) if abs(d[2]) > 0.9 else oben_b
        netz.zug([a, b], bs.kreis_profil(r, seg), mat, oben=o, glatt=True, laengs_scharf=False, deckel=deckel)

    for s in seiten:
        P = lambda u, y, z, s=s: bs.ein((s * (h + u), y, z), oben)    # u: vom Rad aus nach außen
        u_end = 0.0 if lenkbar else -(innen + sp + 0.6 * dl)          # Lenkerende (Lager bzw. Radträger)
        for sy, y_r in ((1, ry[1]), (-1, ry[0])):
            y = sy * yl
            # gerader Lenkerarm aus dem Rad heraus bis zum Knie, dann Gabel zu zwei Lagern am Rumpf
            netz.balken(P(u_end, y, 0.0), P(u_knie, y, 0.0), 1.3 * dl, dl, m, oben=oben_b)
            for sz in (-1, 1):   # Enden stecken im Knie bzw. in der Lagerleiste: ohne Deckel
                netz.zug([P(u_knie, y, 0.0), P(u_rumpf + 0.5 * dl, y_r, sz * gabel)], bs.rechteck_profil(dl, 0.9 * dl),
                         m, oben=oben_b, laengs_scharf=True, deckel=False)
            # Lagerleiste am Rumpf (steckt halb in der Wand) für beide Gabelenden
            netz.quader(*_box(P, (u_rumpf - 0.6 * dl, y_r - 0.9 * dl, -gabel - 0.9 * dl),
                              (u_rumpf + 0.9 * dl, y_r + 0.9 * dl, gabel + 0.9 * dl)), md)
            if lenkbar:
                # Achsschenkellager: Zylinder auf der Lenkachse, `spalt` über bzw. unter der Trommel
                y0, y1 = sy * (rd + sp), sy * (rd + sp + lh)
                zyl(P(0.0, y0, 0.0), P(0.0, y1, 0.0), rl, md)
        if not lenkbar:
            # fester Radträger: senkrechte Platte zwischen den Lenkerenden, Lagerschild vor der Trommel
            u0, u1 = -(innen + sp + 1.2 * dl), -(innen + sp)
            netz.quader(*_box(P, (u0, -yl - 0.5 * dl, -0.8 * dl), (u1, yl + 0.5 * dl, 0.8 * dl)), md)
            zyl(P(u1, 0.0, 0.0), P(u0 - 0.2 * dl, 0.0, 0.0), 0.7 * rd, md, seg=max(n, 10))
        if p["daempfer"]:
            y_do = float(p["daempfer_oben_y"]) if p.get("daempfer_oben_y") is not None else ry[1] + 0.1
            a = P(u_knie, -yl, 0.0)
            b = P(u_rumpf + 0.6 * dl, y_do, 0.0)
            mitte = bs.v_add(a, bs.v_mul(bs.v_sub(b, a), 0.45))
            zyl(a, mitte, 0.35 * dl, m, deckel=False)                    # Kolbenstange (Enden verdeckt)
            zyl(bs.v_add(a, bs.v_mul(bs.v_sub(b, a), 0.35)), b, 0.7 * dl, md)   # Dämpferrohr
            netz.quader(*_box(P, (u_rumpf - 0.6 * dl, y_do - 0.9 * dl, -0.9 * dl),
                              (u_rumpf + 0.9 * dl, y_do + 0.9 * dl, 0.9 * dl)), md)
    anker = {"mitte": (0.0, 0.0, 0.0), "nabe_links": bs.ein((-h, 0.0, 0.0), oben),
             "nabe_rechts": bs.ein((h, 0.0, 0.0), oben)}
    richtung = {"mitte": bs.ein((0.0, 1.0, 0.0), oben), "nabe_links": bs.ein((-1.0, 0.0, 0.0), oben),
                "nabe_rechts": bs.ein((1.0, 0.0, 0.0), oben)}
    info = {"spur_m": round(2 * h, 5), "lenkbar": lenkbar, "trommel_innen_m": round(innen, 5),
            "lenker_y_m": round(yl, 5), "knie_m": round(h + u_knie, 5), "rumpf_x_m": round(h + u_rumpf, 5),
            "spalt_m": sp, "lager_d_m": round(2 * rl, 5)}
    hinweise = []
    if lenkbar and (sp < 0.005):
        hinweise.append("achse: spalt unter 5 mm – beim Lenken kann die Trommel die Lager streifen")
    return netz, None, anker, richtung, info, hinweise


def _box(P, mn, mx):
    """Achsparallele Kiste in Rad-Koordinaten (u, y, z) -> (min, max) in Blender (Spiegelung beachtet)."""
    a, b = P(*mn), P(*mx)
    return tuple(min(x, y) for x, y in zip(a, b)), tuple(max(x, y) for x, y in zip(a, b))


# ----------------------------------------------------------------------------
# leuchte
# ----------------------------------------------------------------------------
def baue_leuchte(p):
    oben = p["_oben"]
    art = p["art"]
    if art not in LICHT_ARTEN:
        raise ValueError(f"leuchte.art: {' | '.join(LICHT_ARTEN)}")
    form = p["form"]
    if form not in ("rund", "rechteck"):
        raise ValueError("leuchte.form: rund | rechteck")
    farbe = p.get("farbe") or LICHT_ARTEN[art][0]
    staerke = float(p["staerke"]) if p.get("staerke") is not None else LICHT_ARTEN[art][1]
    tiefe = float(p["tiefe"])
    eins = float(p["einsenken"]) if p.get("einsenken") is not None else 0.4 * tiefe
    d, o, r = _rahmen(_richtung_ein(p["richtung"], oben), _richtung_ein(p["oben_richtung"], oben))
    mat = p.get("material") or p["name"]
    netz = bs.Netz(p["name"])
    netz.material_def = {mat: {"farbe": farbe, "metall": 0.0, "rauheit": 0.12, "emission": farbe,
                               "staerke": staerke,
                               "extras": {"platz": mat, "rolle": "leuchte",
                                          "leuchte": {"art": art, "farbe": farbe, "staerke": staerke}}}}

    def P(u, v, t):   # lokale (u quer, v oben, t entlang der Richtung) -> Blender
        return bs.v_add(bs.v_add(bs.v_mul(r, u), bs.v_mul(o, v)), bs.v_mul(d, t))

    if form == "rund":
        rad = float(p["durchmesser"]) / 2
        n = max(6, int(p["segmente"]))
        umriss = [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]
        ru = rv = rad
    else:
        n = None
        ru, rv = float(p["breite"]) / 2, float(p["hoehe"]) / 2
        umr = _gerundetes_rechteck(2 * ru, 2 * rv, float(p["ecken_radius"]))
        umriss = [(u / ru, v / rv) for (u, v) in umr]

    def ring(skala, t):
        return [P(u * ru * skala, v * rv * skala, t) for (u, v) in umriss]

    # Linse: leicht gewölbt (drei Ringe, vorne kleiner), Deckel als Vieleck
    netz.ringe([ring(1.0, 0.55 * tiefe), ring(1.0, 0.9 * tiefe), ring(0.8, tiefe)], mat, glatt=True)
    if p["gehaeuse"]:
        rand = max(0.006, 0.1 * min(ru, rv))
        sk = (min(ru, rv) + rand) / min(ru, rv)
        netz.ringe([ring(sk, -eins), ring(sk, 0.62 * tiefe)], p.get("material_gehaeuse") or "Plastic", glatt=form == "rund",
                   laengs_scharf=form != "rund")
    else:
        netz.ringe([ring(1.0, -eins), ring(1.0, 0.55 * tiefe)], mat, glatt=form == "rund")
    kol = None
    if p["kollision"]:
        kol = bs.Netz(p["name"] + "-colonly")
        kol.ringe([[P(-ru, -rv, -eins), P(ru, -rv, -eins), P(ru, rv, -eins), P(-ru, rv, -eins)],
                   [P(-ru, -rv, tiefe), P(ru, -rv, tiefe), P(ru, rv, tiefe), P(-ru, rv, tiefe)]], None)
    anker = {"montage": (0.0, 0.0, 0.0), "licht": P(0.0, 0.0, tiefe)}
    richtung = {"montage": bs.v_mul(d, -1.0), "licht": d}
    info = {"material": mat, "art": art, "farbe": farbe, "staerke": staerke, "form": form}
    return netz, kol, anker, richtung, info, []


# ----------------------------------------------------------------------------
# fuge
# ----------------------------------------------------------------------------
def baue_fuge(p):
    oben = p["_oben"]
    pts = [bs.ein(q, oben) for q in p["punkte"]]
    if len(pts) < 2:
        raise ValueError("fuge: mindestens zwei Punkte")
    n_all = p.get("normalen")
    if n_all is not None and len(n_all) != len(pts):
        raise ValueError("fuge.normalen: genau eine Normale je Punkt")
    nrm = [bs.v_norm(_richtung_ein(v, oben)) for v in n_all] if n_all else [bs.v_norm(_richtung_ein(p["normale"], oben))] * len(pts)
    if any(bs.v_len(v) < 0.5 for v in nrm):
        raise ValueError("fuge: Normale darf nicht (0, 0, 0) sein")
    breite, dicke, ueber = float(p["breite"]), float(p["dicke"]), float(p["ueberstand"])
    versatz = ueber - dicke / 2               # Mitte der Leiste über der Fläche
    pts = [bs.v_add(q, bs.v_mul(n_, versatz)) for q, n_ in zip(pts, nrm)]
    geschlossen = bool(p["geschlossen"])
    if float(p["ecken_radius"]) > 0:
        if geschlossen:   # Schleife: Anfang/Ende mitrunden (Anfangspunkt doppelt, dann wieder entfernen)
            pfad = bs.bogen_polylinie(pts + [pts[0], pts[1]], float(p["ecken_radius"]), 15.0)
            pfad = pfad[1:-1]
        else:
            pfad = bs.bogen_polylinie(pts, float(p["ecken_radius"]), 15.0)
    else:
        pfad = pts
    mitte_n = bs.v_norm(bs.v_add(*nrm[:2]) if len(nrm) > 1 else nrm[0])
    netz = bs.Netz(p["name"])
    netz.zug(pfad, bs.rechteck_profil(breite, dicke), p["material"], oben=mitte_n, laengs_scharf=True,
             geschlossen=geschlossen)
    laenge = sum(bs.v_len(bs.v_sub(pfad[i + 1], pfad[i])) for i in range(len(pfad) - 1))
    if geschlossen:
        laenge += bs.v_len(bs.v_sub(pfad[0], pfad[-1]))
    kol = None
    anker = {"anfang": pts[0], "ende": pts[-1]}
    richtung = {"anfang": nrm[0], "ende": nrm[-1]}
    hinweise = []
    if any(abs(bs.v_dot(bs.v_norm(bs.v_sub(pfad[i + 1], pfad[i])), mitte_n)) > 0.5 for i in range(len(pfad) - 1)):
        hinweise.append("fuge: Teile der Linie verlaufen steil zur Normale – liegen die Punkte auf der Fläche?")
    return netz, kol, anker, richtung, {"laenge_m": round(laenge, 4)}, hinweise


# ----------------------------------------------------------------------------
# sticker_flaeche
# ----------------------------------------------------------------------------
def baue_sticker_flaeche(p):
    oben = p["_oben"]
    b, h = float(p["breite"]), float(p["hoehe"])
    if b <= 0 or h <= 0:
        raise ValueError("sticker_flaeche: breite und hoehe > 0")
    n, o, r = _rahmen(_richtung_ein(p["normale"], oben), _richtung_ein(p["oben_richtung"], oben))
    nu, nv = (max(1, int(x)) for x in (p["raster"] or [1, 1]))
    rho = float(p["kruemmung"]) if p.get("kruemmung") else None
    if rho is not None and rho < b / math.pi:
        raise ValueError("sticker_flaeche.kruemmung: Radius zu klein für die Breite")
    a = float(p["abstand"])
    mat = p.get("material") or p["name"]
    netz = bs.Netz(p["name"])
    netz.normalen_fest = True      # einseitige Fläche: Normale = `normale`, nicht automatisch drehen
    netz.uvs = {}
    netz.material_def = {mat: {"farbe": "#ffffff", "metall": 0.0, "rauheit": 0.5, "alpha": float(p["alpha"]),
                               "extras": {"platz": mat, "rolle": "sticker", "uv": "u 0..1 nach rechts, v 0..1 nach oben"}}}
    m = netz._mat(mat)

    def punkt(u, v):
        x = (u - 0.5) * b
        y = (v - 0.5) * h
        if rho:
            al = x / rho
            q = bs.v_add(bs.v_mul(r, rho * math.sin(al)), bs.v_mul(n, rho * math.cos(al) - rho))
        else:
            q = bs.v_mul(r, x)
        return bs.v_add(bs.v_add(q, bs.v_mul(o, y)), bs.v_mul(n, a))

    basis = len(netz.verts)
    for j in range(nv + 1):
        for i in range(nu + 1):
            netz.verts.append(punkt(i / nu, j / nv))
    for j in range(nv):
        for i in range(nu):
            k = basis + j * (nu + 1) + i
            idx = (k, k + 1, k + nu + 2, k + nu + 1)   # gegen den Uhrzeigersinn von vorne gesehen (r rechts, o oben)
            netz.uvs[len(netz.faces)] = ((i / nu, j / nv), ((i + 1) / nu, j / nv), ((i + 1) / nu, (j + 1) / nv),
                                         (i / nu, (j + 1) / nv))
            netz.faces.append((idx, m, rho is not None))
    anker = {"mitte": punkt(0.5, 0.5), "uv00": punkt(0, 0), "uv11": punkt(1, 1)}
    richtung = {"mitte": n, "uv00": n, "uv11": n}
    info = {"material": mat, "uv_u": "rechts (von vorne gesehen)", "uv_v": "oben", "flaeche_m2": round(b * h, 5)}
    return netz, None, anker, richtung, info, []


# ----------------------------------------------------------------------------
# kette
# ----------------------------------------------------------------------------
def _huelle_2d(punkte):
    """Konvexe Hülle (Andrew), gegen den Uhrzeigersinn, ohne kollineare Punkte. punkte = [(a, b), …]."""
    p = sorted(set((round(a, 9), round(b, 9)) for a, b in punkte))
    if len(p) < 3:
        return p

    def kreuz(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    unten, oben = [], []
    for q in p:
        while len(unten) >= 2 and kreuz(unten[-2], unten[-1], q) <= 1e-12:
            unten.pop()
        unten.append(q)
    for q in reversed(p):
        while len(oben) >= 2 and kreuz(oben[-2], oben[-1], q) <= 1e-12:
            oben.pop()
        oben.append(q)
    return unten[:-1] + oben[:-1]


def _rollen_liste(p):
    rollen = [dict(r) for r in (p.get("rollen") or [])]
    lr = p.get("laufrollen")
    if lr:
        n = int(lr["anzahl"])
        if n < 1:
            raise ValueError("kette.laufrollen.anzahl: mindestens 1")
        z0, z1 = float(lr["z_von"]), float(lr["z_bis"])
        for i in range(n):
            z = z0 if n == 1 else z0 + (z1 - z0) * i / (n - 1)
            rollen.append({"name": f"Laufrolle_{i + 1}", "y": float(lr["y"]), "z": z, "radius": float(lr["radius"])})
    out = []
    for i, r in enumerate(rollen):
        try:
            y, z, rad = float(r["y"]), float(r["z"]), float(r["radius"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"kette.rollen[{i}]: y, z und radius (Zahlen) nötig") from None
        if rad <= 0.005:
            raise ValueError(f"kette.rollen[{i}]: radius > 0,005 m nötig")
        out.append({"name": str(r.get("name") or f"Rolle_{i + 1}"), "y": y, "z": z, "radius": rad,
                    **({"breite": float(r["breite"])} if r.get("breite") is not None else {})})
    if len(out) < 2:
        raise ValueError("kette: mindestens zwei Rollen (z. B. Antrieb und Leitrad)")
    namen = [r["name"] for r in out]
    if len(set(namen)) != len(namen):
        raise ValueError("kette: Rollennamen müssen eindeutig sein")
    return out


def kette_pfad(rollen, dicke, bogen_segmente=24):
    """Bandverlauf um die Rollen (reine Rechnung, Seitenebene (z, y)).
    Rückgabe: (innen, normalen, start) – innen = Hüllpunkte auf den Rollen (gegen den Uhrzeigersinn in (z, y), also
    unten von vorn (−z) nach hinten), normalen = Außennormale je Punkt (mit Gehrungsfaktor), Liste beginnt am
    vorderen Ende des unteren Laufs."""
    k = max(8, int(round(bogen_segmente / 4.0)) * 4)
    pts = []
    for r in rollen:
        for i in range(k):
            w = 2 * math.pi * i / k
            pts.append((r["z"] + r["radius"] * math.cos(w), r["y"] + r["radius"] * math.sin(w)))
    h = _huelle_2d(pts)
    if len(h) < 3:
        raise ValueError("kette: Rollen liegen auf einer Linie")
    y_min = min(q[1] for q in h)
    start = min((i for i, q in enumerate(h) if q[1] <= y_min + 1e-6), key=lambda i: h[i][0])
    h = h[start:] + h[:start]
    n = len(h)
    normalen = []
    for i in range(n):
        a, b, c = h[i - 1], h[i], h[(i + 1) % n]
        n1 = (b[1] - a[1], -(b[0] - a[0]))       # außen bei Lauf gegen den Uhrzeigersinn
        n2 = (c[1] - b[1], -(c[0] - b[0]))
        l1, l2 = math.hypot(*n1) or 1.0, math.hypot(*n2) or 1.0
        n1, n2 = (n1[0] / l1, n1[1] / l1), (n2[0] / l2, n2[1] / l2)
        m = (n1[0] + n2[0], n1[1] + n2[1])
        lm = math.hypot(*m) or 1.0
        m = (m[0] / lm, m[1] / lm)
        gehrung = 1.0 / max(0.3, m[0] * n1[0] + m[1] * n1[1])
        normalen.append((m[0] * gehrung, m[1] * gehrung))
    return h, normalen


def baue_kette(p):
    oben = p["_oben"]
    x0 = float(p["x"])
    B, D = float(p["breite"]), float(p["dicke"])
    if B <= 0.02 or D <= 0.002:
        raise ValueError("kette: breite > 0,02 m und dicke > 0,002 m nötig")
    rollen = _rollen_liste(p)
    innen, nrm = kette_pfad(rollen, D, int(p["bogen_segmente"]))
    n = len(innen)
    mitte = [(q[0] + v[0] * D / 2, q[1] + v[1] * D / 2) for q, v in zip(innen, nrm)]
    s = [0.0]
    for i in range(n):
        a, b = mitte[i], mitte[(i + 1) % n]
        s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    laenge = s[-1]
    wunsch = float(p["glied_laenge"] or 0.0)
    glieder = max(1, int(round(laenge / wunsch))) if wunsch > 0 else 0
    teilung = laenge / glieder if glieder else 0.0
    mit_uv = bool(p["uv"]) and teilung > 0
    netz = bs.Netz(p["name"])
    netz.uvs, netz.uvs2 = {}, {}

    def P(x, z, y):   # Dateipunkt -> Blender
        return bs.ein((x, y, z), oben)

    xa, xb = x0 - B / 2, x0 + B / 2
    ringe = []
    for (z, y), (nz, ny) in zip(innen, nrm):
        zo, yo = z + nz * D, y + ny * D
        ringe.append([P(xa, z, y), P(xb, z, y), P(xb, zo, yo), P(xa, zo, yo)])
    f0 = len(netz.faces)
    netz.ringe(ringe, p["material"], glatt=False, laengs_scharf=True, deckel=False, geschlossen=True)
    if mit_uv:
        v_prof = [0.0, 1.0, 1.0, 0.0]          # A innen x0, B innen x1, C außen x1, D außen x0
        for i in range(n):
            ua, ub = s[i] / teilung, s[i + 1] / teilung   # letzter Abschnitt endet bei „glieder“ (Naht)
            for j in range(4):
                j2 = (j + 1) % 4
                fi = f0 + i * 4 + j
                # Flächenecken wie Netz.ringe: (a+j, a+j2, b+j2, b+j); glTF-V = 1 − Blender-V
                netz.uvs[fi] = [(ua, 1.0 - v_prof[j]), (ua, 1.0 - v_prof[j2]), (ub, 1.0 - v_prof[j2]), (ub, 1.0 - v_prof[j])]
                netz.uvs2[fi] = [(0.0, 1.0)] * 4
    tri_band = sum(len(f[0]) - 2 for f in netz.faces[f0:])
    # --- Rollen (Zylinder um X), optional Nabendeckel außen
    f1 = len(netz.faces)
    seite = p.get("seite") or ("links" if x0 < 0 else "rechts")
    if seite not in ("links", "rechts"):
        raise ValueError("kette.seite: links | rechts")
    sx = -1.0 if seite == "links" else 1.0
    seiten = max(6, int(p["rollen_seiten"]))
    rb_std = float(p["rollen_breite"]) if p.get("rollen_breite") is not None else 0.8 * B
    m_nabe = p.get("material_nabe") or p["material_rollen"]
    info_rollen = []
    if p.get("rollen_anliegend"):
        tief = max(-math.sin(2 * math.pi * i / seiten) for i in range(seiten))
        rfaktor = 1.0 / tief
    else:
        rfaktor = 0.97
    if p["rollen_mesh"]:
        for r in rollen:
            rb = r.get("breite", rb_std)
            # Rolle so weit innen, dass sie unter dem Band bleibt (Radius ohne Banddicke)
            stuecke = [(x0 - rb / 2, x0 + rb / 2, r["radius"] * rfaktor, p["material_rollen"])]
            if p["nabe"]:
                xa_n = x0 + sx * rb / 2
                stuecke.append((min(xa_n, xa_n + sx * 0.04), max(xa_n, xa_n + sx * 0.04), r["radius"] * 0.45, m_nabe))
            for (u0, u1, rr, mat) in stuecke:
                kreis = [(r["z"] + rr * math.cos(2 * math.pi * i / seiten), r["y"] + rr * math.sin(2 * math.pi * i / seiten))
                         for i in range(seiten)]
                fa = len(netz.faces)
                netz.ringe([[P(u0, z, y) for z, y in kreis], [P(u1, z, y) for z, y in kreis]], mat, glatt=True)
                if mit_uv:
                    for fi in range(fa, len(netz.faces)):
                        k = len(netz.faces[fi][0])
                        netz.uvs[fi] = [(r["radius"] / teilung, 1.0)] * k
                        netz.uvs2[fi] = [(r["y"], 1.0 - r["z"])] * k
    tri_rollen = sum(len(f[0]) - 2 for f in netz.faces[f1:])
    for r in rollen:
        info_rollen.append({"name": r["name"], "y": round(r["y"], 5), "z": round(r["z"], 5), "radius": round(r["radius"], 5),
                            **({"radius_glieder": round(r["radius"] / teilung, 5)} if teilung else {})})
    werte = p.get("material_werte") or {}
    if not isinstance(werte, dict):
        raise ValueError("kette.material_werte: {Materialname: {farbe, metall, rauheit}}")
    netz.material_def = {k: dict(v) for k, v in werte.items() if k in netz.materialien and isinstance(v, dict)}
    anker = {r["name"]: P(x0, r["z"], r["y"]) for r in rollen}
    richtung = {r["name"]: (sx, 0.0, 0.0) for r in rollen}
    info = {"band_laenge_m": round(laenge, 5), "glieder": glieder, "glied_laenge_m": round(teilung, 5),
            "x_m": round(x0, 5), "breite_m": round(B, 5), "dicke_m": round(D, 5), "uv": mit_uv,
            "dreiecke_band": tri_band, "dreiecke_rollen": tri_rollen, "rollen": info_rollen,
            "unten_m": round(min(q[1] for q in innen) - D, 5)}
    hinweise = []
    if not mit_uv:
        hinweise.append("kette ohne UV/UV2 (uv aus oder glied_laenge 0): kein Laufwerk-Shader möglich")
    return netz, None, anker, richtung, info, hinweise


BAUER = {
    "rad": baue_rad,
    "achse": baue_achse,
    "leuchte": baue_leuchte,
    "fuge": baue_fuge,
    "sticker_flaeche": baue_sticker_flaeche,
    "kette": baue_kette,
}


# ----------------------------------------------------------------------------
# Blender-Teil: eigene Materialien (Emission, Alpha), UV, feste Normalen
# ----------------------------------------------------------------------------
def _material_eigen(name, spec):
    """Material mit eigener Farbe/Emission/Alpha (Leuchte, Sticker); extras.knetomati aus spec["extras"]."""
    import bpy
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    lin = (*bs._linear(spec.get("farbe") or "#808080"), 1.0)
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = lin
        bsdf.inputs["Metallic"].default_value = float(spec.get("metall", 0.0))
        bsdf.inputs["Roughness"].default_value = float(spec.get("rauheit", 0.5))
        if spec.get("emission"):
            sock = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
            if sock is not None:
                sock.default_value = (*bs._linear(spec["emission"]), 1.0)
            if bsdf.inputs.get("Emission Strength") is not None:
                bsdf.inputs["Emission Strength"].default_value = float(spec.get("staerke", 1.0))
        alpha = spec.get("alpha")
        if alpha is not None and float(alpha) < 1.0:
            # genau 0 exportiert der glTF-Exporter als MASK; 0,001 ergibt BLEND (weiche Aufkleberkanten) und bleibt unsichtbar
            bsdf.inputs["Alpha"].default_value = max(float(alpha), 0.001)
            if hasattr(m, "surface_render_method"):
                m.surface_render_method = "BLENDED"
            if hasattr(m, "blend_method"):
                try:
                    m.blend_method = "BLEND"
                except TypeError:
                    pass
    m.diffuse_color = lin
    if spec.get("extras"):
        m["knetomati"] = bs._json_sauber(spec["extras"])
    return m


def netz_zu_objekt_fahrzeug(netz, extras):
    """Wie bausteine.netz_zu_objekt, zusätzlich: UV je Fläche (netz.uvs), eigene Materialien (netz.material_def),
    feste Normalen (netz.normalen_fest: einseitige Flächen nicht automatisch umdrehen)."""
    import bmesh
    import bpy
    me = bpy.data.meshes.new(netz.name)
    bm = bmesh.new()
    bv = [bm.verts.new(v) for v in netz.verts]
    uvs = getattr(netz, "uvs", None) or {}
    uvs2 = getattr(netz, "uvs2", None) or {}
    uvl = bm.loops.layers.uv.new("UVMap") if uvs else None
    uvl2 = bm.loops.layers.uv.new("UV2") if uvs2 else None   # zweite UV-Schicht -> glTF TEXCOORD_1
    for fi, (idx, mat, glatt) in enumerate(netz.faces):
        try:
            f = bm.faces.new([bv[i] for i in idx])
        except ValueError:
            continue
        f.material_index = mat
        f.smooth = glatt
        for schicht, daten in ((uvl, uvs), (uvl2, uvs2)):
            if schicht is not None and fi in daten:
                nach_vert = {bv[i]: daten[fi][n] for n, i in enumerate(idx)}
                for lo in f.loops:
                    lo[schicht].uv = nach_vert[lo.vert]
    bm.verts.ensure_lookup_table()
    for (i, j) in netz.scharf:
        e = bm.edges.get((bv[i], bv[j]))
        if e is not None:
            e.smooth = False
    if not getattr(netz, "normalen_fest", False):
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    eigen = getattr(netz, "material_def", None) or {}
    for name in netz.materialien:
        me.materials.append(_material_eigen(name, eigen[name]) if name in eigen else bs._material(name))
    o = bpy.data.objects.new(netz.name, me)
    bpy.context.scene.collection.objects.link(o)
    o["knetomati"] = bs._json_sauber(extras)
    return o


def registrieren(modul) -> None:
    """Bausteine in die Registry von bausteine.py eintragen (STANDARD, BAUER, URSPRUNG, MATERIALIEN) und die
    Objekt-Erzeugung um UV/Emission/Alpha erweitern (nur für Netze mit diesen Angaben, andere unverändert)."""
    global bs
    bs = modul
    modul.STANDARD.update(STANDARD)
    modul.BAUER.update(BAUER)
    modul.URSPRUNG.update(URSPRUNG)
    for k, v in MATERIALIEN.items():
        modul.MATERIALIEN.setdefault(k, v)
    if not getattr(modul, "_fahrzeug_objekte", False):
        vorher = modul.netz_zu_objekt

        def netz_zu_objekt(netz, extras):
            if any(getattr(netz, a, None) for a in ("uvs", "material_def", "normalen_fest")):
                return netz_zu_objekt_fahrzeug(netz, extras)
            return vorher(netz, extras)

        modul.netz_zu_objekt = netz_zu_objekt
        modul._fahrzeug_objekte = True
