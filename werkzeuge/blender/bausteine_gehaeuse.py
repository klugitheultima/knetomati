"""Gehäuse-Bausteine: Schaltschrank (stehender Verteiler-/Schaltkasten) mit Tür, Dach, Kabelkanal und Alterung.

Wird von `bausteine.py` geladen und dort registriert (`registrieren(bausteine_modul)`), wie die übrigen Bausteine.
Rechenteil ohne bpy; Abziehbilder, Vertexfarbe (Abnutzung) und das Nachprüfen einseitiger Flächen kommen aus
`bausteine_bau` (`_Bilder`, `streifen_polys`, Objekt-Erzeugung mit COLOR_0).

schaltschrank: Ursprung unten mittig, Front Datei −Z, Y oben. `breite` × `hoehe` × `tiefe` ist die Hülle des ganzen
               Bauteils (Dach mit Überstand, Kabelkanal und eine einen Spalt offene Tür liegen innerhalb).
               Gerechnet wird in Dateiachsen, erst am Ende werden die Punkte nach Blender gedreht.
"""
from __future__ import annotations

import math
import random

bs = None   # Modul bausteine (wird in registrieren gesetzt)
bb = None   # Modul bausteine_bau

STANDARD = {
    "schaltschrank": {
        "breite": 0.75,                # Hülle X (mit Dachüberstand und Kabelkanal)
        "hoehe": 1.25,                 # Hülle Y (Dachvorderkante)
        "tiefe": 0.40,                 # Hülle Z (Dach vorn bis hinten)
        "sockel_hoehe": 0.06,
        "sockel_einzug": 0.015,        # Sockel ist so viel schmaler als der Korpus (je Seite)
        "dach_dicke": 0.045,           # an der Vorderkante
        "dach_neigung": 0.02,          # Dach fällt nach hinten um so viel ab (Regen)
        "dach_ueberstand": 0.02,       # seitlich
        "dach_ueberstand_vorn": 0.06,  # über der Tür (Platz für den Türspalt)
        "dach_ueberstand_hinten": 0.015,
        "dach_ecke": 0.0,              # vordere Dachecke auf der Anschlagseite so weit nach unten gebogen (Meter)
        "kabelkanal": "+x",            # +x | -x | keine (Dateiachse; von vorn gesehen liegt +X links); Türanschlag gegenüber
        "kanal_breite": 0.11,
        "kanal_tiefe": 0.10,
        "kanal_hoehe": 0.85,           # Oberkante (der Kanal kommt aus dem Boden)
        "kanal_offen": False,          # Deckel oben aufgerissen (Klappe absteht, dunkle Öffnung)
        "kabel_abgerissen": False,     # Kabel hängt aus der Öffnung, Ende mit Adern (nur mit kanal_offen)
        "tuer_winkel": 0.0,            # Grad; > 0 = einen Spalt offen (wird auf die Hülle begrenzt)
        "tuer_verzug": 0.0,            # Grad; Tür hängt am Schlossrand nach unten durch (oberes Scharnier lose)
        "scharnier_oben_kaputt": False,  # oberes Scharnier abgerissen (Rest in material_rost)
        "lueftung": True,              # Lüftungsschlitze auf der Seite ohne Kabelkanal
        "lueftung_schlitze": 4,
        "leuchte": True,               # Kontrollleuchte im Rahmen über der Tür
        "leuchte_d": 0.044,
        "warnschild": True,            # Warndreieck mit Blitz auf der Tür
        "warnstreifen": True,          # schräge Streifen am Sockel (vorn und an den Seiten)
        "dellen": [],                  # [{flaeche: tuer|seite, u, v (0..1), tiefe}] nächster Gitterpunkt nach innen
        "einschuesse": [],             # [{flaeche: tuer|seite|kanalseite|hinten|kanal, u, v (0..1), groesse}] Loch mit blankem Rand
        "abnutzung": 0.0,              # 0..1: Vertexfarbe (Schmutz unten, unter dem Dach, Flecken)
        "seed": 1,
        "rost": 0,                     # zufällige Rostflecken (bevorzugt unten und an Kanten)
        "abplatzer": 0,                # abgeplatzter Lack an Kanten (material_grund, teils mit Rostkern)
        "laeufer": 0,                  # Rostläufer unter dem Dach, unter Löchern und Scharnieren
        "schmutzkante": 0.0,           # Höhe der Schmutzkante unten am Korpus (material_schmutz), 0 = keine
        "material_gehaeuse": "Steel",
        "material_grund": "SteelDark",  # Sockel, Scharniere, Griff, Abplatzer
        "material_rost": "Rust",
        "material_warnung": "Hazard",
        "material_warnung2": "SteelDark",
        "material_schmutz": "Grime",   # Schmutzkante, Innenraum, Lüftungsschlitze, Kabel
        "material_leuchte": "LightWarm",
        "material_werte": None,
        "kollision": False,
        "name": "Schaltschrank",
    },
}

URSPRUNG = {"schaltschrank": "unten mittig (Hülle), Front Datei −Z"}


# ----------------------------------------------------------------------------
# Hilfen
# ----------------------------------------------------------------------------
class _Seite:
    """Ebene Fläche für Abziehbilder: Punkt = ursprung + u·achse_u + v·achse_v (Dateiachsen), Grenzen [u0,u1]×[v0,v1]."""

    def __init__(self, ursprung, achse_u, achse_v, normale, u0, u1, v0, v1):
        self.o, self.au, self.av, self.n = ursprung, achse_u, achse_v, normale
        self.u0, self.u1, self.v0, self.v1 = u0, u1, v0, v1
        self.sperren = []      # [(u0, u1, v0, v1)] dort nichts kleben (Dellen, Anbauten)

    def frei(self, u, v, r=0.0):
        return all(not (a - r < u < b + r and c - r < v < d + r) for a, b, c, d in self.sperren)

    def uv(self, fu, fv):
        return self.u0 + (self.u1 - self.u0) * fu, self.v0 + (self.v1 - self.v0) * fv


def _fleck(rnd, cu, cv, ru, rv, n=6, drehung=None):
    """Unregelmäßiger, konvexer Fleck (Polygon in u, v)."""
    w0 = rnd.uniform(0, 2 * math.pi) if drehung is None else drehung
    pts = []
    for i in range(n):
        w = w0 + 2 * math.pi * (i + rnd.uniform(-0.25, 0.25)) / n
        f = rnd.uniform(0.75, 1.0)
        pts.append((cu + ru * f * math.cos(w), cv + rv * f * math.sin(w)))
    return bb._huelle2(pts)


def _drehen_y(p, mitte, w):
    """Punkt p um die senkrechte Achse durch mitte (x, z) drehen; w > 0 bewegt +x-Seite nach −z (Tür öffnet)."""
    dx, dz = p[0] - mitte[0], p[2] - mitte[1]
    c, s = math.cos(w), math.sin(w)
    return (mitte[0] + dx * c + dz * s, p[1], mitte[1] + dz * c - dx * s)


def _drehen_z(p, mitte, w):
    """Punkt p in der X/Y-Ebene um mitte (x, y) drehen (w > 0 gegen den Uhrzeigersinn von vorn = +x-Seite hoch)."""
    dx, dy = p[0] - mitte[0], p[1] - mitte[1]
    c, s = math.cos(w), math.sin(w)
    return (mitte[0] + dx * c - dy * s, mitte[1] + dx * s + dy * c, p[2])


def _prisma(netz, mitte, achse, radius, laenge, seiten, material, radius2=None, drehung=0.0):
    """Gerades n-Eck-Prisma (oder Kegelstumpf mit radius2) entlang achse (+x/+y/+z, −x/−y/−z) ab mitte."""
    a = {"x": 0, "y": 1, "z": 2}[achse[-1]]
    sg = -1.0 if achse[0] == "-" else 1.0
    q1, q2 = [i for i in range(3) if i != a]
    ringe = []
    for t, r in ((0.0, radius), (laenge, radius if radius2 is None else radius2)):
        ring = []
        for k in range(seiten):
            w = drehung + 2 * math.pi * k / seiten
            p = list(mitte)
            p[a] += sg * t
            p[q1] += r * math.cos(w)
            p[q2] += r * math.sin(w)
            ring.append(tuple(p))
        ringe.append(ring)
    netz.ringe(ringe, material, laengs_scharf=True)


def _dach_geknickt(netz, material, dx0, dx1, dz0, dz1, H, Hb, dn, T, ecke, a, b):
    """Dachplatte (geschlossen, mit Dicke) mit einer heruntergebogenen vorderen Ecke bei (dx0, dz0): zwei Knicklinien
    quer über die Ecke (s = 1 und s = 0,5 mit s = Δx/a + Δz/b); Ober- und Unterseite senken sich gleich weit ab,
    die Blechstärke bleibt. Knick bei s = 0,5 um 40 %, an der Ecke um `ecke`. Alle Kanten hart."""
    def senkung(x, z):
        s_ = (x - dx0) / a + (z - dz0) / b
        if s_ >= 1.0:
            return 0.0
        if s_ >= 0.5:
            return ecke * 0.8 * (1.0 - s_)
        return ecke * (0.4 + 1.2 * (0.5 - s_))
    umriss = [(dx0, dz0), (dx0 + a / 2, dz0), (dx0 + a, dz0), (dx1, dz0), (dx1, dz1), (dx0, dz1),
              (dx0, dz0 + b), (dx0, dz0 + b / 2)]
    m = netz._mat(material)
    o = len(netz.verts)
    for x, z in umriss:
        netz.verts.append((x, H - dn * (z - dz0) / T - senkung(x, z), z))
    u = len(netz.verts)
    for x, z in umriss:
        netz.verts.append((x, Hb - senkung(x, z), z))
    n = len(umriss)
    oben = [[2, 3, 4, 5, 6], [1, 2, 6, 7], [0, 1, 7]]          # eben: Hauptfläche, Knickstreifen, Ecke
    flaechen = [tuple(o + i for i in f) for f in oben] + [tuple(u + i for i in reversed(f)) for f in oben]
    flaechen += [(o + i, u + i, u + (i + 1) % n, o + (i + 1) % n) for i in range(n)]
    for f in flaechen:
        netz.faces.append((f, m, False))
        for k in range(len(f)):
            e = (f[k], f[(k + 1) % len(f)])
            netz.scharf.add((min(e), max(e)))


# ----------------------------------------------------------------------------
# schaltschrank
# ----------------------------------------------------------------------------
def baue_schaltschrank(p):
    o = p["_oben"]
    B, H, T = float(p["breite"]), float(p["hoehe"]), float(p["tiefe"])
    hs = float(p["sockel_hoehe"])
    dd, dn = float(p["dach_dicke"]), float(p["dach_neigung"])
    us, uv_, uh = float(p["dach_ueberstand"]), float(p["dach_ueberstand_vorn"]), float(p["dach_ueberstand_hinten"])
    kanal = p["kabelkanal"]
    if kanal not in ("+x", "-x", "keine"):
        raise ValueError("kabelkanal: +x | -x | keine")
    kb = float(p["kanal_breite"]) if kanal != "keine" else 0.0
    # Korpus
    xl = -B / 2 + us
    xr = B / 2 - kb if kb > 0 else B / 2 - us
    zf, zb = -T / 2 + uv_, T / 2 - uh
    Hb = H - dd
    if not (0 < hs < Hb - 0.3) or xr - xl < 0.2 or zb - zf < 0.1 or dn >= dd:
        raise ValueError("schaltschrank: Maße passen nicht zusammen (Sockel, Dach, Kanal, Überstände)")
    a = max(0.0, min(1.0, float(p["abnutzung"] or 0.0)))
    rnd = random.Random(int(p["seed"]))
    rausch = bb._rauschen(int(p["seed"]) + 7)
    netz = bb._netz(p["name"], p)
    bilder = bb._Bilder(netz, 4, abstand=0.002)
    hinweise = []
    m_geh, m_gr, m_rost = p["material_gehaeuse"], p["material_grund"], p["material_rost"]
    m_w1, m_w2, m_sch, m_l = p["material_warnung"], p["material_warnung2"], p["material_schmutz"], p["material_leuchte"]
    lage = [0]   # Abziehbilder leicht gestaffelt (kein Z-Fighting bei Überlappung)

    def kleben(seite, poly, material, farbe=1.0, auf=0.0, werte=None):
        poly = bb._rechteck_clip(list(poly), seite.u0, seite.u1, seite.v0, seite.v1)
        if len(poly) < 3 or abs(bb._flaeche2(poly)) < 1e-8:
            return
        lage[0] = (lage[0] + 1) % 5
        alt = bilder.abstand
        bilder.abstand = 0.0015 + 0.0001 * lage[0] + auf      # Schichten über `auf` (Schritte ≥ 0,0006)
        pts = [bs.v_add(seite.o, bs.v_add(bs.v_mul(seite.au, q[0]), bs.v_mul(seite.av, q[1]))) for q in poly]
        fw = [werte(q) for q in poly] if callable(werte) else [farbe] * len(poly)
        bilder._flaeche(pts, seite.n, material, fw)
        bilder.abstand = alt

    # --- Flächen (Dateiachsen)
    ring_y = [hs + (Hb - hs) * f for f in (0.0, 0.17, 0.4, 0.63, 0.86, 1.0)]
    zm1, zm2 = zf + (zb - zf) / 3, zf + 2 * (zb - zf) / 3
    ring = [(xl, zf), (xr, zf), (xr, zm1), (xr, zm2), (xr, zb), (xl, zb), (xl, zm2), (xl, zm1)]
    S = {
        "seite": _Seite((xl, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0), -zb, -zf, hs, Hb),
        "kanalseite": _Seite((xr, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0), zf, zb, hs, Hb),
        "hinten": _Seite((0.0, 0.0, zb), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), -xr, -xl, hs, Hb),
        "vorn": _Seite((0.0, 0.0, zf), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0), xl, xr, hs, Hb),
    }

    # --- Korpus (Ringe für Farbverlauf und Dellen)
    i_korpus = len(netz.verts)
    netz.ringe([[(x, y, z) for (x, z) in ring] for y in ring_y], m_geh, laengs_scharf=True)
    dellen_ecken = {}
    for dl in p["dellen"] or []:
        fl = dl.get("flaeche", "seite")
        if fl != "seite":
            continue
        fu, fv = float(dl.get("u", 0.5)), float(dl.get("v", 0.5))
        u, v = S["seite"].uv(fu, fv)
        # Gitterpunkte der Seite: Ringe 1..4, Punkte zm1 (Index 7) und zm2 (Index 6)
        kand = [(abs(ring_y[r] - v) + abs(-zz - u), r, k) for r in range(1, 5) for k, zz in ((7, zm1), (6, zm2))]
        _, r, k = min(kand)
        vi = i_korpus + r * len(ring) + k
        x, y, z = netz.verts[vi]
        t = float(dl.get("tiefe", 0.02))
        netz.verts[vi] = (x + t, y, z)
        dellen_ecken[vi] = t
        zz = netz.verts[vi][2]
        S["seite"].sperren.append((-zz - (zb - zf) / 3, -zz + (zb - zf) / 3, ring_y[r - 1], ring_y[r + 1]))

    # --- Sockel
    se = float(p["sockel_einzug"])
    sx0, sx1, sz0, sz1 = xl + se, xr - se, zf + se, zb - se
    netz.quader((sx0, 0.0, sz0), (sx1, hs, sz1), m_gr)
    if p["warnstreifen"]:
        sv = _Seite((0.0, 0.0, sz0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0), sx0, sx1, 0.004, hs - 0.004)
        sl = _Seite((sx0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0), -sz1, -sz0, 0.004, hs - 0.004)
        sr = _Seite((sx1, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0), sz0, sz1, 0.004, hs - 0.004)
        for sei in (sv, sl, sr):
            for poly, i in bb.streifen_polys(sei.u0, sei.u1, sei.v0, sei.v1, 0.05, 50.0):
                if i % 2 == 0:
                    kleben(sei, poly, m_w1, 1.0)

    # --- Dach (vorn H, hinten H − Neigung); vordere Ecke auf der Anschlagseite ggf. heruntergebogen
    dx0, dx1 = xl - us, xr + us
    dz0, dz1 = -T / 2, T / 2
    ecke = float(p["dach_ecke"])
    if ecke > 0:
        _dach_geknickt(netz, m_geh, dx0, dx1, dz0, dz1, H, Hb, dn, T, ecke,
                       a=0.35 * (dx1 - dx0), b=0.95 * (zf - dz0))
    else:
        bb.koerper(netz, [(x, y, z) for x in (dx0, dx1) for z in (dz0, dz1)
                          for y in (Hb, H if z < 0 else H - dn)], m_geh)

    # --- Tür (geschlossen gebaut, dann um das Scharnier gedreht)
    anschlag_x = xl + 0.02       # Scharnierseite (gegenüber dem Kabelkanal)
    tx0, tx1 = anschlag_x, xr - 0.02
    ty0, ty1 = hs + 0.035, Hb - 0.11
    tz_b = zf - 0.002
    td = 0.018
    tz_f = tz_b - td
    breite_t = tx1 - tx0
    # Innenraum dunkel (sieht man durch den Spalt)
    kleben(S["vorn"], [(tx0 + 0.006, ty0 + 0.006), (tx1 - 0.006, ty0 + 0.006), (tx1 - 0.006, ty1 - 0.006),
                       (tx0 + 0.006, ty1 - 0.006)], m_sch, 0.6, auf=-0.0008)
    S["vorn"].sperren.append((tx0, tx1, ty0, ty1))
    i_tuer_v, i_tuer_f = len(netz.verts), len(netz.faces)
    t_cols = [tx0, tx0 + breite_t / 3, tx0 + 2 * breite_t / 3, tx1]
    t_rows = [ty0 + (ty1 - ty0) * f for f in (0.0, 0.25, 0.5, 0.75, 1.0)]
    t_ring = [(x, tz_f) for x in t_cols] + [(x, tz_b) for x in reversed(t_cols)]   # Rückseite mit Gitter (Dellen)
    i_tv = len(netz.verts)
    netz.ringe([[(x, y, z) for (x, z) in t_ring] for y in t_rows], m_geh, laengs_scharf=True)
    tuer = _Seite((0.0, 0.0, tz_f), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0), tx0, tx1, ty0, ty1)
    for dl in p["dellen"] or []:
        if dl.get("flaeche", "seite") != "tuer":
            continue
        u, v = tuer.uv(float(dl.get("u", 0.5)), float(dl.get("v", 0.5)))
        kand = [(abs(t_rows[r] - v) + abs(t_cols[k] - u), r, k) for r in range(1, 4) for k in (1, 2)]
        _, r, k = min(kand)
        vi = i_tv + r * len(t_ring) + k
        t = float(dl.get("tiefe", 0.015))
        for vj in (vi, i_tv + r * len(t_ring) + 2 * len(t_cols) - 1 - k):   # vorn und hinten gleich weit
            x, y, z = netz.verts[vj]
            netz.verts[vj] = (x, y, z + t)
        dellen_ecken[vi] = t
        tuer.sperren.append((t_cols[k - 1], t_cols[k + 1], t_rows[r - 1], t_rows[r + 1]))
    # Griff und Schloss am freien Rand
    gx = tx1 - 0.055
    gy = ty0 + (ty1 - ty0) * 0.5
    netz.quader((gx - 0.011, gy - 0.075, tz_f - 0.018), (gx + 0.011, gy + 0.065, tz_f + 0.001), m_gr)
    _prisma(netz, (gx, gy + 0.11, tz_f + 0.001), "-z", 0.013, 0.012, 6, m_gr)
    tuer.sperren += [(gx - 0.02, gx + 0.02, gy - 0.085, gy + 0.13)]
    # Warnschild (Dreieck mit Rand, Blitz)
    if p["warnschild"]:
        cx, cy, s = (tx0 + tx1) / 2, ty0 + (ty1 - ty0) * 0.76, 0.17
        hh = s * math.sqrt(3) / 2
        aussen = [(cx - s / 2, cy - hh / 3), (cx + s / 2, cy - hh / 3), (cx, cy + 2 * hh / 3)]
        f = 0.8
        innen = [(cx + (q[0] - cx) * f, cy + (q[1] - cy) * f) for q in aussen]
        kleben(tuer, aussen, m_w2, 1.0)
        kleben(tuer, innen, m_w1, 1.0, auf=0.0006)
        k = s / 0.17
        # Blitz (von vorn gesehen oben rechts nach unten links; von vorn liegt +X links, daher h = −x)
        def h(hv, yv):
            return (cx - hv * k, cy + yv * k)
        blitz1 = [h(-0.002, 0.058), h(0.016, 0.058), h(-0.002, 0.012), h(-0.018, 0.012)]
        blitz2 = [h(-0.010, 0.019), h(0.014, 0.019), h(-0.012, -0.034)]
        kleben(tuer, blitz1, m_w2, 1.0, auf=0.0014)
        kleben(tuer, blitz2, m_w2, 1.0, auf=0.0014)
        tuer.sperren.append((cx - s / 2, cx + s / 2, cy - hh / 3, cy + 2 * hh / 3))

    # --- Alterung: Hilfen für Löcher, Läufer, Flecken
    def loch(seite, u, v, g):
        kleben(seite, _fleck(rnd, u, v, g * 1.5, g * 1.4, 7), m_geh, 1.25, auf=0.0006)     # blanker Rand
        kleben(seite, _fleck(rnd, u, v, g * 0.75, g * 0.7, 6), m_sch, 0.35, auf=0.0012)    # Loch
        laeufer(seite, u, v - g * 1.2, 0.06 + rnd.uniform(0, 0.08), g * 1.4)

    def laeufer(seite, u, v_top, laenge, breite_):
        v_lo = max(seite.v0 + 0.005, v_top - laenge)
        if v_top - v_lo < 0.02:
            return
        d = rnd.uniform(-0.15, 0.15) * breite_
        poly = [(u - breite_ / 2, v_top), (u + breite_ / 2, v_top), (u + d + breite_ * 0.12, v_lo),
                (u + d - breite_ * 0.12, v_lo)]

        def werte(q):
            t = (v_top - q[1]) / max(v_top - v_lo, 1e-6)
            return 0.6 + 0.3 * t          # dunkler Kern oben, läuft heller aus
        kleben(seite, poly, m_rost, werte=werte, auf=0.0002)

    def rostfleck(seite, groesse):
        for _ in range(12):
            u = seite.u0 + (seite.u1 - seite.u0) * rnd.random()
            v = seite.v0 + (seite.v1 - seite.v0) * rnd.random() ** 2.2
            if rnd.random() < 0.35:      # an die senkrechten Kanten
                u = rnd.choice((seite.u0 + groesse * 0.4, seite.u1 - groesse * 0.4))
            if seite.frei(u, v, groesse):
                kleben(seite, _fleck(rnd, u, v, groesse, groesse * rnd.uniform(0.5, 0.9), 7), m_rost,
                       rnd.uniform(0.75, 1.0))
                if rnd.random() < 0.5:
                    kleben(seite, _fleck(rnd, u, v, groesse * 0.45, groesse * 0.35, 5), m_rost, 0.55, auf=0.0006)
                return

    def abplatzer_(seite, groesse):
        for _ in range(12):
            kante = rnd.randrange(4)
            u = seite.u0 + (seite.u1 - seite.u0) * rnd.random()
            v = seite.v0 + (seite.v1 - seite.v0) * rnd.random()
            if kante == 0:
                u = seite.u0 + groesse * 0.3
            elif kante == 1:
                u = seite.u1 - groesse * 0.3
            elif kante == 2:
                v = seite.v0 + groesse * 0.3
            else:
                v = seite.v1 - groesse * 0.3
            if seite.frei(u, v, groesse):
                kleben(seite, _fleck(rnd, u, v, groesse, groesse * rnd.uniform(0.4, 0.8), 6), m_gr, 1.0)
                if rnd.random() < 0.45:
                    kleben(seite, _fleck(rnd, u, v, groesse * 0.45, groesse * 0.3, 5), m_rost, 0.9, auf=0.0006)
                return

    def schmutzkante(seite, h):
        n = max(3, int((seite.u1 - seite.u0) / 0.06))
        oben = [(seite.u1 - (seite.u1 - seite.u0) * i / n, seite.v0 + h * (0.55 + 0.45 * rausch(rnd.uniform(0, 360))))
                for i in range(n + 1)]
        # konvexe Stücke (Trapeze), damit jede Fläche eben und einfach bleibt
        for i in range(n):
            (u1_, v1_), (u0_, v0_) = oben[i], oben[i + 1]
            kleben(seite, [(u0_, seite.v0), (u1_, seite.v0), (u1_, v1_), (u0_, v0_)], m_sch, 0.85)

    gewicht = {"tuer": 0.34, "seite": 0.2, "kanalseite": 0.12, "hinten": 0.18, "kanal": 0.16}

    def verteilen(anzahl, fn, flaechen, groesse):
        namen = [n for n in gewicht if n in flaechen]
        w = [gewicht[n] for n in namen]
        for _ in range(int(anzahl)):
            fn(flaechen[rnd.choices(namen, w)[0]], groesse * rnd.uniform(0.6, 1.3))

    # Türbereich (wird mitgedreht)
    sch_h = float(p["schmutzkante"])
    if sch_h > 0:
        schmutzkante(tuer, sch_h * 0.5)
        tuer.sperren.append((tx0, tx1, ty0, ty0 + sch_h * 0.5))
    for e in p["einschuesse"] or []:
        if e.get("flaeche", "tuer") == "tuer":
            u, v = tuer.uv(float(e.get("u", 0.5)), float(e.get("v", 0.5)))
            loch(tuer, u, v, float(e.get("groesse", 0.008)))
    n_t = lambda n: int(round(n * gewicht["tuer"]))  # noqa: E731
    for _ in range(n_t(p["rost"])):
        rostfleck(tuer, rnd.uniform(0.02, 0.05))
    for _ in range(n_t(p["abplatzer"])):
        abplatzer_(tuer, rnd.uniform(0.012, 0.03))
    for _ in range(n_t(p["laeufer"])):
        laeufer(tuer, tx0 + 0.03 + rnd.random() * (breite_t - 0.06), ty1 - 0.002, rnd.uniform(0.06, 0.2),
                rnd.uniform(0.008, 0.02))
    i_tuer_v1, i_tuer_f1 = len(netz.verts), len(netz.faces)

    # Tür drehen: erst durchhängen (um das untere Scharnier), dann öffnen
    w_wunsch = math.radians(max(0.0, float(p["tuer_winkel"])))
    w_v = math.radians(float(p["tuer_verzug"]))
    achse_xz = (tx0 - 0.004, tz_f)
    s_unten = ty0 + (ty1 - ty0) * 0.18
    s_oben = ty0 + (ty1 - ty0) * 0.82

    def tuer_T(q, vektor=False, w=None):
        m1 = (0.0, 0.0) if vektor else (achse_xz[0], s_unten)
        m2 = (0.0, 0.0) if vektor else achse_xz
        q = _drehen_z(q, m1, -w_v)
        return _drehen_y(q, m2, w_auf if w is None else w)

    def z_min(w):
        return min(tuer_T(netz.verts[i], w=w)[2] for i in range(i_tuer_v, i_tuer_v1))
    w_auf = w_wunsch
    if w_wunsch > 0 and z_min(w_wunsch) < -T / 2:
        lo, hi = 0.0, w_wunsch                 # größter Winkel, bei dem Tür und Griff in der Hülle bleiben
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if z_min(mid) >= -T / 2 else (lo, mid)
        w_auf = lo
        hinweise.append(f"tuer_winkel auf {math.degrees(w_auf):.1f}° begrenzt (Tür bleibt in der Hülle)")
    for i in range(i_tuer_v, i_tuer_v1):
        netz.verts[i] = tuer_T(netz.verts[i])
    soll = getattr(netz, "normalen_soll", {})
    for fi in list(soll):
        if i_tuer_f <= fi < i_tuer_f1:
            soll[fi] = tuer_T(soll[fi], vektor=True)
    spalt = (breite_t + 0.004) * math.sin(w_auf)

    # Scharniere (am Korpus, Achse vor dem Rahmen)
    for ys, kaputt in ((s_unten, False), (s_oben, bool(p["scharnier_oben_kaputt"]))):
        lang = 0.035 if kaputt else 0.075
        _prisma(netz, (achse_xz[0], ys - lang / 2, achse_xz[1] + 0.004), "+y", 0.009, lang, 6,
                m_rost if kaputt else m_gr)
        netz.quader((xl - 0.002, ys - lang / 2, zf - 0.008), (achse_xz[0], ys + lang / 2, zf + 0.001),
                    m_rost if kaputt else m_gr)
        if kaputt and float(p["laeufer"]) > 0:
            laeufer(S["vorn"], xl + 0.012, ys - lang / 2, 0.16, 0.016)

    # --- Kontrollleuchte im Rahmen über der Tür
    anker = {"unten_mitte": (0.0, 0.0, 0.0)}
    richtung = {"unten_mitte": (0.0, 1.0, 0.0)}
    if p["leuchte"]:
        ld = float(p["leuchte_d"])
        lx, ly = xr - 0.07, (ty1 + Hb) / 2
        _prisma(netz, (lx, ly, zf + 0.001), "-z", ld * 0.72, 0.013, 6, m_gr, drehung=math.pi / 6)
        _prisma(netz, (lx, ly, zf - 0.012), "-z", ld * 0.5, 0.016, 8, m_l, radius2=ld * 0.34)
        anker["leuchte"] = (lx, ly, zf - 0.028)
        richtung["leuchte"] = (0.0, 0.0, -1.0)
        S["vorn"].sperren.append((lx - ld, lx + ld, ly - ld, ly + ld))
        kleben(S["vorn"], [(xl + 0.05, ly - 0.022), (xl + 0.15, ly - 0.022), (xl + 0.15, ly + 0.022),
                           (xl + 0.05, ly + 0.022)], m_gr, 1.0)      # Typschild ohne Schrift
        S["vorn"].sperren.append((xl + 0.05, xl + 0.15, ly - 0.022, ly + 0.022))

    # --- Lüftung (Seite ohne Kanal): schräge Lamellen vor dunklen Schlitzen
    if p["lueftung"]:
        n_l = max(1, int(p["lueftung_schlitze"]))
        lu0, lu1 = -zm2 + 0.01, -zm1 - 0.01
        lv0 = Hb - 0.1 - n_l * 0.034
        kleben(S["seite"], [(lu0, lv0), (lu1, lv0), (lu1, lv0 + n_l * 0.034), (lu0, lv0 + n_l * 0.034)], m_sch, 0.7)
        for i in range(n_l):
            y0 = lv0 + i * 0.034 + 0.004
            pts = []
            for z in (-lu0, -lu1):
                pts += [(xl + 0.001, y0, z), (xl + 0.001, y0 + 0.028, z), (xl - 0.013, y0 - 0.002, z)]
            bb.koerper(netz, pts, m_geh)
        S["seite"].sperren.append((lu0 - 0.01, lu1 + 0.01, lv0 - 0.005, lv0 + n_l * 0.034 + 0.01))

    # --- Kabelkanal (aus dem Boden an der Seite hoch bis in den Korpus)
    if kb > 0:
        kt = float(p["kanal_tiefe"])
        kh = float(p["kanal_hoehe"])
        if not (0.2 < kh < Hb - 0.05):
            raise ValueError("kanal_hoehe muss zwischen 0,2 m und der Dachunterkante liegen")
        zc = (zf + zb) / 2
        kz0, kz1 = zc - kt / 2, zc + kt / 2
        kx0, kx1 = xr, B / 2 - 0.005            # Schellen und Flansch stehen 5 mm über (bis B/2)
        ky = [0.0, kh * 0.35, kh * 0.7, kh]
        netz.ringe([[(kx0, y, kz0), (kx1, y, kz0), (kx1, y, kz1), (kx0, y, kz1)] for y in ky], m_geh,
                   laengs_scharf=True)
        S["kanalseite"].sperren.append((kz0 - 0.01, kz1 + 0.01, hs, kh + 0.03))
        kanal_s = _Seite((0.0, 0.0, kz0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0), kx0, kx1, 0.0, kh)
        # Deckel-Kanten (Falz) und Schellen
        dz = kz0 - 0.003
        offen = bool(p["kanal_offen"])
        o_lo, o_hi = kh - 0.27, kh - 0.05
        stuecke = [(0.0, o_lo), (o_hi, kh)] if offen else [(0.0, kh)]
        for y0, y1 in stuecke:
            netz.quader((kx0 + 0.008, y0, dz), (kx1 - 0.008, y1, kz0 + 0.001), m_geh)
        for ys in (kh * 0.22, kh * 0.52):
            netz.quader((kx0 - 0.0005, ys, kz0 - 0.007), (kx1 + 0.004, ys + 0.022, kz1 + 0.004), m_gr)
        netz.quader((kx0 - 0.0005, kh - 0.02, kz0 - 0.008), (kx1 + 0.005, kh, kz1 + 0.005), m_gr)   # Flansch
        kanal_s.o = (0.0, 0.0, dz)
        kanal_s.u0, kanal_s.u1 = kx0 + 0.008, kx1 - 0.008
        kanal_s.sperren += [(kx0, kx1, kh * 0.22 - 0.01, kh * 0.22 + 0.03), (kx0, kx1, kh * 0.52 - 0.01, kh * 0.52 + 0.03),
                            (kx0, kx1, kh - 0.03, kh)]
        if offen:
            kanal_s.sperren.append((kx0, kx1, o_lo - 0.01, o_hi + 0.01))
            # dunkle Öffnung und eine aufgebogene Deckelklappe (Scharnier an der Außenkante)
            ko = _Seite((0.0, 0.0, kz0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0), kx0, kx1, o_lo, o_hi)
            kleben(ko, [(kx0 + 0.006, o_lo), (kx1 - 0.006, o_lo), (kx1 - 0.006, o_hi), (kx0 + 0.006, o_hi)], m_sch, 0.4)
            w_k = math.radians(38)
            mitte = (kx1 - 0.008, dz)
            klappe = []
            for x in (kx0 + 0.012, kx1 - 0.008):
                for z in (dz, dz + 0.003):
                    for y in (o_hi - 0.16, o_hi - 0.005):
                        q = _drehen_y((x, y, z), mitte, -w_k)
                        klappe.append(q)
            bb.koerper(netz, klappe, m_geh)
            laeufer(ko, kx0 + 0.03, o_lo - 0.003, 0.0, 0.02)
            if p["kabel_abgerissen"]:
                xc = (kx0 + kx1) / 2 - 0.01
                zk = kz0
                pk = [(xc, o_hi - 0.06, zk + 0.03), (xc, o_hi - 0.075, zk - 0.02), (xc - 0.004, o_hi - 0.13, zk - 0.055),
                      (xc - 0.01, o_hi - 0.22, zk - 0.07), (xc - 0.012, o_hi - 0.31, zk - 0.062),
                      (xc - 0.008, o_hi - 0.38, zk - 0.05)]
                netz.rohr(pk, 0.011, m_sch, seiten=6)
                ende = pk[-1]
                for k_, (dx_, dz_) in enumerate(((0.005, 0.0), (-0.004, 0.004), (0.0, -0.005))):
                    spitze = (ende[0] + dx_ * 3, ende[1] - 0.03 - 0.008 * k_, ende[2] + dz_ * 3)
                    basis = (ende[0] + dx_, ende[1] + 0.004, ende[2] + dz_)
                    bb.koerper(netz, [basis, (basis[0] + 0.003, basis[1], basis[2]),
                                      (basis[0], basis[1], basis[2] + 0.003), spitze], m_rost)
                anker["kabel_ende"] = (ende[0], ende[1] - 0.03, ende[2])
                richtung["kabel_ende"] = (0.0, -1.0, 0.0)
        S["kanal"] = kanal_s
        anker["kanal_unten"] = ((kx0 + kx1) / 2, 0.0, zc)
        richtung["kanal_unten"] = (0.0, -1.0, 0.0)
    elif p["kanal_offen"] or p["kabel_abgerissen"]:
        hinweise.append("kanal_offen/kabel_abgerissen ohne Kabelkanal: ignoriert")

    # --- Alterung auf dem Korpus (Seiten, hinten, Kanal)
    fl = {k: v for k, v in S.items() if k in ("seite", "kanalseite", "hinten", "kanal")}
    if sch_h > 0:
        for k in ("seite", "kanalseite", "hinten"):
            s_ = S[k]
            schmutzkante(s_, sch_h)
            s_.sperren.append((s_.u0, s_.u1, s_.v0, s_.v0 + sch_h))
    for e in p["einschuesse"] or []:
        f_ = e.get("flaeche", "tuer")
        if f_ == "tuer":
            continue
        if f_ not in fl:
            raise ValueError(f"einschuesse: unbekannte Fläche „{f_}“ (tuer | seite | hinten | kanal)")
        u, v = fl[f_].uv(float(e.get("u", 0.5)), float(e.get("v", 0.5)))
        loch(fl[f_], u, v, float(e.get("groesse", 0.008)))
    for dl in p["dellen"] or []:
        if dl.get("flaeche", "seite") not in ("seite", "tuer"):
            raise ValueError("dellen: flaeche tuer | seite")
    rest = {k: v for k, v in fl.items()}
    verteilen(int(p["rost"]) - n_t(p["rost"]), rostfleck, rest, 0.035)
    verteilen(int(p["abplatzer"]) - n_t(p["abplatzer"]), abplatzer_, rest, 0.02)
    for _ in range(int(p["laeufer"]) - n_t(p["laeufer"])):
        s_ = rnd.choice([fl[k] for k in ("seite", "hinten", "kanalseite") if k in fl])
        u = s_.u0 + 0.02 + rnd.random() * (s_.u1 - s_.u0 - 0.04)
        if s_.frei(u, s_.v1 - 0.05, 0.01):
            laeufer(s_, u, s_.v1 - 0.002, rnd.uniform(0.08, 0.3), rnd.uniform(0.008, 0.022))

    # --- Vertexfarbe (Abnutzung): Grauwert nach Lage × Wert der Abziehbilder
    if a > 1e-6:
        farben = []
        i_leuchte = {i for idx, m, _ in netz.faces if netz.materialien[m] == m_l for i in idx}
        for i, (x, y, z) in enumerate(netz.verts):
            if i in i_leuchte:
                farben.append(1.0)
                continue
            w = 1.0
            w -= a * 0.42 * max(0.0, 1.0 - y / 0.5) ** 1.5                        # Spritzwasser, Erde
            w -= a * 0.16 * max(0.0, min(1.0, (y - (Hb - 0.2)) / 0.2)) * (1.0 if y <= Hb + 1e-6 else 0.0)  # unter dem Dach
            if y > Hb + 1e-6:
                w -= a * 0.18 * rausch(x * 240 + 30)                                # Dach: Flecken
            w -= a * 0.14 * rausch(x * 310 + z * 170 + y * 90)                     # Flecken
            if i in dellen_ecken:
                w -= 0.25 * a
            w *= bilder.farben.get(i, 1.0)
            farben.append(max(0.25, min(1.0, w)))
        netz.farben = [(f ** 2.2,) * 3 for f in farben]
    bb._material_defs_kuerzen(netz)
    if bilder.dreiecke:
        hinweise.append(f"Details/Abziehbilder: {bilder.dreiecke} Dreiecke")

    # --- Spiegeln (Kanal auf −X) und nach Blender drehen
    sp = -1.0 if kanal == "-x" else 1.0

    def F(q):
        return bs.ein((q[0] * sp, q[1], q[2]), o)
    netz.verts = [F(v) for v in netz.verts]
    if hasattr(netz, "normalen_soll"):
        netz.normalen_soll = {k: F(v) for k, v in netz.normalen_soll.items()}
    anker["tuer_griff"] = tuer_T((gx, gy, tz_f - 0.018))
    richtung["tuer_griff"] = tuer_T((0.0, 0.0, -1.0), vektor=True)
    anker = {k: F(v) for k, v in anker.items()}
    richtung = {k: F(v) for k, v in richtung.items()}
    kol = None
    if p["kollision"]:
        kol = bs.Netz(p["name"] + "-convcolonly")
        P = [F((x, y, z)) for x in (xl, xr) for y in (0.0, H) for z in (zf - td, zb)]
        if kb > 0:
            P += [F((B / 2, y, z)) for y in (0.0, float(p["kanal_hoehe"])) for z in (zf, zb)]
        bb.koerper(kol, P, None)
    info = {"tuer_winkel_grad": round(math.degrees(w_auf), 3), "tuer_spalt_m": round(spalt, 4),
            "korpus": {"x": [round(xl * sp, 4), round(xr * sp, 4)], "z": [round(zf, 4), round(zb, 4)],
                       "hoehe": round(Hb, 4)},
            "dreiecke_details": bilder.dreiecke, "dellen": len(dellen_ecken)}
    return netz, kol, anker, richtung, info, hinweise


BAUER = {"schaltschrank": baue_schaltschrank}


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
