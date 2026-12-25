"""Bauwerk-Bausteine: stehender Behälter (Tankmantel) und gerades Mauerfeld.

Wird von `bausteine.py` geladen und dort registriert (`registrieren(bausteine_modul)`), wie die Strecken- und
Fahrzeug-Bausteine. Rechenteil ohne bpy (Netz als Listen), nur die Objekt-Erzeugung braucht Blender.

behaelter: Drehkörper aus einem Profil (Sockel, Mantel mit Versteifungsbändern, Kragen mit Aufkantung, Dach als
           Kegel oder flache Kuppel), dazu Stutzen, Mannlöcher und Dachaufbauten. Ursprung: Achse am Boden.
mauerfeld: kantiges Mauerstück entlang X (Stoßflächen bei ±laenge/2): geböschter Fuß, Wandkörper, Abdeckung mit
           Überstand, Aufsätze (Zinnen), Mittelstütze, Leuchte, Streifen, Lisenen an den Stößen. Optional Fasen und
           eine Abnutzung als Vertexfarbe. Ursprung: Boden, Mitte. Außenseite Datei −Z.

Achsen wie in bausteine.py: gerechnet wird in Blender-Koordinaten (Z oben); Datei (x, y, z) = Blender (x, z, −y).
Winkel: 0° = +X, 90° = vorne (Datei −Z), von oben gesehen gegen den Uhrzeigersinn.
Materialien: Namen frei; `material_werte` {Name: {farbe, metall, rauheit, emission, staerke, extras}} setzt eigene
Werte (z. B. Katalogfarben eines Projekts, Emission einer Leuchte, extras.knetomati für umfärbbare Plätze).
"""
from __future__ import annotations

import itertools
import math
import random

bs = None   # Modul bausteine (wird in registrieren gesetzt)

MATERIALIEN = {
    "Concrete": ("#9b9a96", 0.0, 0.9),
    "Team": ("#c8c8c8", 0.0, 0.6),
    "LightWarm": ("#ffd9a0", 0.0, 0.8),
    "Grime": ("#2e2a26", 0.0, 1.0),
}

STANDARD = {
    "behaelter": {
        "radius": 5.0,                 # Mantel (außen)
        "hoehe": 8.0,                  # Oberkante Kragen-Aufkantung (= Lauffläche am Dachrand + aufkantung)
        "segmente": 32,
        "sockel_hoehe": 0.4,
        "sockel_ueberstand": 0.3,      # Sockelradius = radius + ueberstand
        "sockel_fase": 0.08,
        "schmutz_hoehe": 0.4,          # Schmutzkante unten am Mantel (0 = keine)
        "baender": 3,                  # Anzahl gleichmäßig verteilter Versteifungsbänder oder Liste von Höhen
        "band_hoehe": 0.2,
        "band_tiefe": 0.06,
        "kragen_hoehe": 0.9,           # Kragen oben am Mantel (bis `hoehe`)
        "kragen_ueberstand": 0.1,
        "aufkantung": 0.1,             # Kragen ragt so weit über den Dachrand (Fußleiste)
        "kragen_breite": 0.12,         # Wandstärke der Aufkantung (nach innen)
        "dach": "kuppel",              # kegel | kuppel | flach
        "dach_hoehe": 0.6,             # Stich des Dachs über dem Dachrand
        "dach_ringe": 3,               # kuppel: Zwischenringe
        "stutzen": [],                 # [{winkel, hoehe, durchmesser, laenge, flansch, stuetze}]
        "mannloecher": [],             # [{winkel, hoehe, durchmesser}]
        "dachaufbauten": [],           # [{art: luefter|luke, winkel, abstand, durchmesser|groesse, hoehe}]
        "material_sockel": "ConcreteDark",
        "material_mantel": "Rust",
        "material_schmutz": "Grime",
        "material_baender": "SteelDark",
        "material_kragen": "Hazard",
        "material_dach": "Steel",
        "material_aufbau": "SteelDark",
        "material_rohr": "Steel",
        "material_werte": None,
        "kollision": True,
        "kollision_segmente": 16,
        "kollision_form": "genau",     # genau (Drehkörper, Trimesh -colonly) | huelle (konvex, -convcolonly)
        # --- Alterung und Details (alles aus = Standard) ---
        "zwischenringe": [],           # zusätzliche Ringe im Mantel (Höhen) – für Dellen und Farbverläufe
        "dellen": [],                  # [{winkel, hoehe (= Zwischenring), tiefe}] Eckpunkt nach innen drücken
        "abnutzung": 0.0,              # 0..1: Vertexfarbe (Schmutz unten, unter Bändern/Kragen, senkrechte Schlieren)
        "seed": 1,                     # Zufallsfolge für Schlieren, Läufer und Abplatzer (gleiches Ergebnis je seed)
        "stoesse": 0,                  # senkrechte Plattenstöße (Schweißnähte) je Mantelschuss, versetzt
        "stoss_winkel": 0.0,           # Lage des ersten Stoßes
        "stoss_breite": 0.04,
        "niet_abstand": 0.0,           # Nietreihe auf den Stößen (0 = keine)
        "niet_bereiche": None,         # [[w1, w2], …] nur dort Niete (None = überall)
        "niet_groesse": 0.035,
        "laeufer": [],                 # [{winkel, hoehe (Oberkante), laenge, breite, flaeche mantel|kragen|sockel, material}]
        "laeufer_zufall": 0,           # so viele Läufer zusätzlich unter Bändern und Kragen verteilen
        "abplatzer": 0,                # abgeplatzte Farbe am Kragen (Flecken in material_abplatzer)
        "abplatzer_dach": 0,           # Flecken auf dem Dach
        "warnstreifen": [],            # [{flaeche sockel|kragen|mantel, winkel_von, winkel_bis, hoehe_von, hoehe_bis,
                                       #   breite, neigung}] schräge Streifen material_warnung / material_warnung2
        "schilder": [],                # [{winkel, hoehe, breite, hoehe_platte}] Typschild (ohne Schrift) mit 4 Nieten
        "konsolen": [],                # [{winkel, hoehe, abstand}] kleine Halter von der Wand (z. B. für ein Rohr)
        "material_naehte": "SteelDark",
        "material_laeufer": "Rust",
        "material_abplatzer": "Rust",
        "material_warnung": "Hazard",
        "material_warnung2": "SteelDark",
        "material_schild": "Steel",
        "name": "Behaelter",
    },
    "mauerfeld": {
        "laenge": 8.0,                 # entlang X, Stoßflächen bei ±laenge/2
        "staerke": 1.2,                # Wandkörper (Datei-Z)
        "hoehe_wand": 4.4,             # Oberkante Wandkörper
        "fuss_hoehe": 1.2,             # Oberkante der Böschung (trifft dort die Wandfläche)
        "fuss_breite": 2.1,            # Gesamtbreite am Boden
        "fuss_sockel": 0.15,           # senkrechter Anlauf unten an der Böschung
        "fuss_seiten": "beide",        # beide | aussen | innen
        "abdeckung_hoehe": 0.3,
        "abdeckung_ueberstand": 0.15,
        "zinnen": 2,
        "zinne_laenge": 2.2,
        "zinne_tiefe": 0.6,
        "zinne_hoehe": 0.6,
        "zinnen_abstand": None,        # Mittenabstand; None = laenge / zinnen
        "stuetze": True,               # Mittelstütze (Pilaster) bei x = 0
        "stuetze_breite": 0.9,
        "stuetze_vorsprung": 0.25,     # vor der Wandfläche, je Seite
        "stuetze_ueber": 0.05,         # über der Abdeckung
        "stuetze_seiten": "beide",
        "leuchte": True,
        "leuchte_hoehe": 3.85,         # Mitte
        "leuchte_groesse": [0.3, 0.2],
        "leuchte_seiten": "beide",
        "streifen": True,
        "streifen_hoehe": [3.2, 3.55],
        "streifen_rand": 0.4,          # Abstand zu den Stößen
        "streifen_abstand": 0.3,       # Abstand zur Stütze
        "streifen_vorsprung": 0.03,
        "streifen_seiten": "beide",
        "lisenen": True,               # schmale Vorlagen an beiden Stößen
        "lisene_breite": 0.15,
        "lisene_vorsprung": 0.05,
        "fase": 0.0,                   # Fasen an sichtbaren Kanten (Meter), 0 = scharf
        "abnutzung": 0.0,              # 0..1: Vertexfarbe (unten dunkler, unter der Abdeckung Laufspuren)
        "material_wand": "ConcreteDark",
        "material_fuss": "ConcreteDark",
        "material_stuetze": "Concrete",
        "material_abdeckung": "Steel",
        "material_zinnen": "Concrete",
        "material_streifen": "Team",
        "material_leuchte": "LightWarm",
        "material_gehaeuse": "Steel",
        "material_lisenen": "ConcreteDark",
        "material_werte": None,
        "kollision": True,
        "name": "Mauerfeld",
    },
}

URSPRUNG = {
    "behaelter": "Behälterachse am Boden",
    "mauerfeld": "Boden, Mitte des Felds; Länge entlang X, Außenseite Datei −Z",
}


# ----------------------------------------------------------------------------
# Hilfen
# ----------------------------------------------------------------------------
def _netz(name, p):
    n = bs.Netz(name)
    werte = p.get("material_werte") or {}
    if not isinstance(werte, dict):
        raise ValueError("material_werte: {Materialname: {farbe, metall, rauheit, emission, staerke, extras}}")
    n.material_def = {k: dict(v) for k, v in werte.items() if isinstance(v, dict)}
    return n


def _material_defs_kuerzen(netz):
    """Nur Materialien behalten, die das Netz benutzt (sonst legt die Objekt-Erzeugung sie nicht an)."""
    d = getattr(netz, "material_def", None) or {}
    netz.material_def = {k: v for k, v in d.items() if k in netz.materialien}


def huelle(punkte, eps=1e-7):
    """Konvexe Hülle weniger Punkte (≤ ~60) als Polygone (Indexlisten, außen gegen den Uhrzeigersinn)."""
    P = [tuple(float(c) for c in q) for q in punkte]
    n = len(P)
    if n < 4:
        raise ValueError("Hülle braucht mindestens 4 Punkte")
    ebenen = []
    for i, j, k in itertools.combinations(range(n), 3):
        nv = bs.v_cross(bs.v_sub(P[j], P[i]), bs.v_sub(P[k], P[i]))
        ln = bs.v_len(nv)
        if ln < 1e-12:
            continue
        nv = bs.v_mul(nv, 1 / ln)
        d = bs.v_dot(nv, P[i])
        s = [bs.v_dot(nv, q) - d for q in P]
        if all(x <= eps for x in s):
            pass
        elif all(x >= -eps for x in s):
            nv, d = bs.v_mul(nv, -1), -d
        else:
            continue
        if any(bs.v_dot(nv, e[0]) > 1 - 1e-9 and abs(d - e[1]) < 1e-6 for e in ebenen):
            continue
        ebenen.append((nv, d))
    flaechen = []
    for nv, d in ebenen:
        idx = [m for m in range(n) if abs(bs.v_dot(nv, P[m]) - d) < 1e-6]
        c = bs.v_mul(tuple(sum(P[m][a] for m in idx) for a in range(3)), 1 / len(idx))
        u = bs.v_norm(bs.v_sub(P[idx[0]], c))
        w = bs.v_cross(nv, u)
        idx.sort(key=lambda m: math.atan2(bs.v_dot(bs.v_sub(P[m], c), w), bs.v_dot(bs.v_sub(P[m], c), u)))
        flaechen.append(_nur_ecken(idx, P, c, u, w))
    return P, flaechen


def _nur_ecken(idx, P, c, u, w, eps=1e-9):
    """Nur die echten Ecken einer ebenen Fläche (2D-Hülle, gegen den Uhrzeigersinn wie ``idx``): Punkte, die in der
    Fläche oder auf einer Kante liegen, kämen sonst als einspringende Ecken ins Polygon, und die Triangulierung
    ließe Kerben (Löcher) in der Fläche."""
    if len(idx) <= 3:
        return idx
    q = {m: (bs.v_dot(bs.v_sub(P[m], c), u), bs.v_dot(bs.v_sub(P[m], c), w)) for m in idx}
    reihe = sorted(idx, key=lambda m: q[m])

    def kreuz(o, a, b):
        return (q[a][0] - q[o][0]) * (q[b][1] - q[o][1]) - (q[a][1] - q[o][1]) * (q[b][0] - q[o][0])
    unten, oben = [], []
    for m in reihe:
        while len(unten) >= 2 and kreuz(unten[-2], unten[-1], m) <= eps:
            unten.pop()
        unten.append(m)
    for m in reversed(reihe):
        while len(oben) >= 2 and kreuz(oben[-2], oben[-1], m) <= eps:
            oben.pop()
        oben.append(m)
    ecken = unten[:-1] + oben[:-1]
    if len(ecken) < 3:
        return idx
    # Anfang wie in idx (erste verbliebene Ecke in Winkelreihenfolge), Umlauf bleibt gegen den Uhrzeigersinn
    start = next(m for m in idx if m in ecken)
    k = ecken.index(start)
    return ecken[k:] + ecken[:k]


def koerper(netz, punkte, material, glatt=False):
    """Konvexen Körper aus Punkten (Blender-Koordinaten) ins Netz legen, alle Kanten hart."""
    P, flaechen = huelle(punkte)
    m = netz._mat(material)
    b = len(netz.verts)
    netz.verts.extend(P)
    for f in flaechen:
        idx = tuple(b + i for i in f)
        netz.faces.append((idx, m, glatt))
        for a in range(len(idx)):
            e = (idx[a], idx[(a + 1) % len(idx)])
            netz.scharf.add((min(e), max(e)))


def fase_quader_punkte(mn, mx, fase, ohne=()):
    """Eckpunkte eines Quaders mit gefasten Kanten (Blender-Koordinaten). `ohne`: Flächen ohne Fase, z. B. "-x", "+z"
    (Kanten an diesen Flächen bleiben scharf, die Fläche selbst bekommt den gefasten Umriss – Stoßflächen und
    Auflager bleiben eben)."""
    ecken = list(itertools.product((0, 1), repeat=3))
    if fase <= 1e-6:
        return [tuple((mn, mx)[s[a]][a] for a in range(3)) for s in ecken]
    pts = set()
    for s in ecken:
        ecke = [(mn, mx)[s[a]][a] for a in range(3)]
        innen = [(-1 if s[a] else 1) for a in range(3)]
        frei = [a for a in range(3) if ("+" if s[a] else "-") + "xyz"[a] not in ohne]
        if len(frei) == 3:          # drei Fasen treffen sich: Eckdreieck
            for a in range(3):
                q = list(ecke)
                for b in range(3):
                    if b != a:
                        q[b] += innen[b] * fase
                pts.add(tuple(round(c, 9) for c in q))
        elif len(frei) == 2:        # eine Fase läuft auf eine ungefaste Fläche aus
            for b in frei:
                q = list(ecke)
                q[b] += innen[b] * fase
                pts.add(tuple(round(c, 9) for c in q))
        else:
            pts.add(tuple(round(c, 9) for c in ecke))
    return sorted(pts)


def _seiten(wert):
    return {"beide": (-1, 1), "aussen": (-1,), "innen": (1,)}.get(wert, (-1, 1))


# ----------------------------------------------------------------------------
# behaelter
# ----------------------------------------------------------------------------
def behaelter_profil(p):
    """Profil (r, z, material_zum_naechsten, scharf) von der Bodenmitte bis zur Dachspitze (Blender-z = oben)."""
    R = float(p["radius"])
    H = float(p["hoehe"])
    hs = float(p["sockel_hoehe"])
    rs = R + float(p["sockel_ueberstand"])
    fs = min(float(p["sockel_fase"]), hs * 0.5, float(p["sockel_ueberstand"]) * 0.9)
    kh, ku = float(p["kragen_hoehe"]), float(p["kragen_ueberstand"])
    auf, kb = float(p["aufkantung"]), float(p["kragen_breite"])
    rk = R + ku
    zk0 = H - kh
    zd = H - auf
    rd = rk - kb
    if not (0 < hs < zk0) or rk <= 0 or rd <= 0.5:
        raise ValueError("behaelter: Höhen/Radien passen nicht zusammen (Sockel < Kragen < Höhe)")
    bh, bt = float(p["band_hoehe"]), float(p["band_tiefe"])
    mS, mM, mG, mB, mK, mD = (p["material_sockel"], p["material_mantel"], p["material_schmutz"],
                              p["material_baender"], p["material_kragen"], p["material_dach"])
    pr = [(0.0, 0.0, mS, True), (rs, 0.0, mS, True)]
    if fs > 1e-4:
        pr += [(rs, hs - fs, mS, True), (rs - fs, hs, mS, True)]
    else:
        pr += [(rs, hs, mS, True)]
    # Mantel: Schmutzkante, Bänder
    sh = float(p["schmutz_hoehe"])
    baender = p["baender"]
    if isinstance(baender, (int, float)):
        nb = int(baender)
        baender = [hs + (zk0 - hs) * (i + 1) / (nb + 1) for i in range(nb)]
    baender = sorted(float(b) for b in baender)
    if sh > 1e-4:
        pr.append((R, hs, mG, True))
        pr.append((R, hs + sh, mM, False))
    else:
        pr.append((R, hs, mM, True))
    zwischen = sorted(float(z) for z in (p.get("zwischenringe") or []))
    for zb in baender:
        z0, z1 = zb - bh / 2, zb + bh / 2
        if z0 <= hs + sh + 0.01 or z1 >= zk0 - 0.01:
            raise ValueError(f"behaelter: Band bei {zb:.2f} m liegt nicht frei am Mantel")
    for zw in zwischen:
        if not (hs + sh + 0.05 < zw < zk0 - 0.05) or any(abs(zw - zb) < bh / 2 + 0.05 for zb in baender):
            raise ValueError(f"behaelter: Zwischenring bei {zw:.2f} m liegt nicht frei am Mantel")
    # Mantel von unten nach oben: Zwischenringe und Bänder in Höhenfolge
    folge = sorted([(z, "ring") for z in zwischen] + [(zb, "band") for zb in baender])
    for z, art in folge:
        if art == "ring":
            pr.append((R, z, mM, False))
        else:
            z0, z1 = z - bh / 2, z + bh / 2
            pr += [(R, z0, mB, True), (R + bt, z0, mB, True), (R + bt, z1, mB, True), (R, z1, mM, True)]
    pr += [(R, zk0, mK, True), (rk, zk0, mK, True), (rk, H, mK, True), (rd, H, mK, True), (rd, zd, mD, True)]
    # Mantelschüsse (frei zwischen Sockel, Bändern und Kragen) – Flächen für Nähte und Läufer
    grenzen = [hs] + [g for zb in baender for g in (zb - bh / 2, zb + bh / 2)] + [zk0]
    schuesse = [(grenzen[i], grenzen[i + 1]) for i in range(0, len(grenzen), 2)]
    # Dach
    st = float(p["dach_hoehe"]) if p["dach"] != "flach" else 0.0
    if p["dach"] == "kuppel" and st > 0:
        n = max(1, int(p["dach_ringe"]))
        for i in range(1, n + 1):
            r = rd * (1 - i / (n + 1))
            pr.append((r, zd + st * (1 - (r / rd) ** 2), mD, False))
    pr.append((0.0, zd + st, mD, False))
    return pr, {"r_sockel": rs, "r_kragen": rk, "r_dachrand": rd, "z_dachrand": zd, "z_spitze": zd + st,
                "z_kragen_unten": zk0, "baender": baender, "schuesse": schuesse, "zwischenringe": zwischen,
                "sockel_fase": fs}


def dach_z(geo, p, r):
    """Höhe der Dachfläche bei Radius r (Blender-z)."""
    rd, zd = geo["r_dachrand"], geo["z_dachrand"]
    st = geo["z_spitze"] - zd
    r = min(max(r, 0.0), rd)
    if p["dach"] == "kuppel":
        # Profil ist ein Polygonzug durch die Parabel – lineare Interpolation zwischen den Ringen
        n = max(1, int(p["dach_ringe"]))
        rs = [rd * (1 - i / (n + 1)) for i in range(n + 2)]
        zs = [zd + st * (1 - (x / rd) ** 2) for x in rs]
        for i in range(len(rs) - 1):
            if rs[i + 1] <= r <= rs[i] + 1e-9:
                t = (rs[i] - r) / max(rs[i] - rs[i + 1], 1e-9)
                return zs[i] + (zs[i + 1] - zs[i]) * t
        return zs[-1]
    if p["dach"] == "kegel":
        return zd + st * (1 - r / rd)
    return zd


def drehkoerper(netz, profil, seg, phi0=0.0):
    """Profil (r, z, material, scharf) um die Z-Achse drehen; r = 0 wird ein einzelner Punkt (Boden/Spitze)."""
    ringe = []
    for r, z, _, _ in profil:
        if r < 1e-9:
            ringe.append([len(netz.verts)])
            netz.verts.append((0.0, 0.0, z))
        else:
            b = len(netz.verts)
            for k in range(seg):
                a = phi0 + 2 * math.pi * k / seg
                netz.verts.append((r * math.cos(a), r * math.sin(a), z))
            ringe.append(list(range(b, b + seg)))
    ergebnis = ringe
    for i in range(len(profil) - 1):
        m = netz._mat(profil[i][2])
        A, B = ringe[i], ringe[i + 1]
        flach = abs(profil[i][1] - profil[i + 1][1]) < 1e-9   # waagrechte Ringfläche: flach schattieren
        for k in range(seg):
            k2 = (k + 1) % seg
            if len(A) == 1 and len(B) == 1:
                continue
            if len(A) == 1:
                f = (A[0], B[k], B[k2])
            elif len(B) == 1:
                f = (A[k], A[k2], B[0])
            else:
                f = (A[k], A[k2], B[k2], B[k])
            netz.faces.append((f, m, not flach))
    for i, (r, z, _, scharf) in enumerate(profil):
        if scharf and len(ringe[i]) > 1:
            R_ = ringe[i]
            for k in range(seg):
                e = (R_[k], R_[(k + 1) % seg])
                netz.scharf.add((min(e), max(e)))
    return ergebnis


def _radial(netz, phi, z, r0, r1, radius, seiten, material):
    a = (r0 * math.cos(phi), r0 * math.sin(phi), z)
    b = (r1 * math.cos(phi), r1 * math.sin(phi), z)
    netz.zug([a, b], bs.kreis_profil(radius, seiten), material, oben=(0.0, 0.0, 1.0), glatt=True)


def _senkrecht(netz, x, y, z0, z1, radius, seiten, material):
    netz.zug([(x, y, z0), (x, y, z1)], bs.kreis_profil(radius, seiten), material, oben=(1.0, 0.0, 0.0), glatt=True)


# ----------------------------------------------------------------------------
# behaelter: Abziehbilder (Nähte, Läufer, Abplatzer, Warnstreifen) und Abnutzung
# ----------------------------------------------------------------------------
def _clip(poly, a, b, c):
    """Konvexes Polygon [(u, v)] auf die Halbebene a·u + b·v <= c schneiden (Sutherland–Hodgman)."""
    aus_ = []
    n = len(poly)
    for i in range(n):
        p0, p1 = poly[i], poly[(i + 1) % n]
        d0 = a * p0[0] + b * p0[1] - c
        d1 = a * p1[0] + b * p1[1] - c
        if d0 <= 1e-12:
            aus_.append(p0)
        if (d0 < -1e-12 < d1) or (d1 < -1e-12 < d0):
            t = d0 / (d0 - d1)
            aus_.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
    sauber = []
    for q in aus_:
        if not sauber or abs(q[0] - sauber[-1][0]) + abs(q[1] - sauber[-1][1]) > 1e-9:
            sauber.append(q)
    if len(sauber) > 1 and abs(sauber[0][0] - sauber[-1][0]) + abs(sauber[0][1] - sauber[-1][1]) <= 1e-9:
        sauber.pop()
    return sauber


def _rechteck_clip(poly, u0, u1, v0, v1):
    for a, b, c in ((-1, 0, -u0), (1, 0, u1), (0, -1, -v0), (0, 1, v1)):
        poly = _clip(poly, a, b, c)
        if len(poly) < 3:
            return []
    return poly


def _flaeche2(poly):
    return 0.5 * sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                     for i in range(len(poly)))


def _huelle2(pts):
    """Konvexe Hülle in 2D (gegen den Uhrzeigersinn)."""
    P = sorted(set(pts))
    if len(P) < 3:
        return P

    def kreuz(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    unten, oben = [], []
    for q in P:
        while len(unten) >= 2 and kreuz(unten[-2], unten[-1], q) <= 0:
            unten.pop()
        unten.append(q)
    for q in reversed(P):
        while len(oben) >= 2 and kreuz(oben[-2], oben[-1], q) <= 0:
            oben.pop()
        oben.append(q)
    return unten[:-1] + oben[:-1]


def streifen_polys(u0, u1, v0, v1, breite, neigung=45.0, versatz=0.0):
    """Schräge Warnstreifen im Rechteck [u0, u1] × [v0, v1]: Liste (polygon, nummer); gerade Nummern = Farbe 1."""
    k = math.tan(math.radians(neigung))      # Streifenkante: u − v / k = const
    inv = 1.0 / k if abs(k) > 1e-9 else 0.0
    q_min = u0 - v1 * inv
    q_max = u1 - v0 * inv
    i0 = int(math.floor((q_min - versatz) / breite)) - 1
    aus_ = []
    i = i0
    while versatz + i * breite < q_max + breite:
        qa, qb = versatz + i * breite, versatz + (i + 1) * breite
        poly = [(u0 - 10, v0), (u1 + 10, v0), (u1 + 10, v1), (u0 - 10, v1)]
        poly = _clip(poly, -1, inv, -qa)      # u − v·inv >= qa
        if len(poly) >= 3:
            poly = _clip(poly, 1, -inv, qb)   # u − v·inv <= qb
        poly = _rechteck_clip(poly, u0, u1, v0, v1) if len(poly) >= 3 else []
        if len(poly) >= 3 and abs(_flaeche2(poly)) > 1e-6:
            aus_.append((poly, i))
        i += 1
    return aus_


class _Rund:
    """Polygonaler Drehkörper als Unterlage für Abziehbilder: Punkte auf den echten Facetten (eben), Normale der
    Facette. Koordinaten (phi in Grad, Höhe) für senkrechte Flächen bzw. (phi, Radius) fürs Dach."""

    def __init__(self, seg):
        self.seg = seg
        self.d = 360.0 / seg

    def facetten(self, phi_a, phi_b):
        k0 = int(math.floor(phi_a / self.d))
        k1 = int(math.floor(phi_b / self.d))
        return range(k0, k1 + 1)

    def punkt(self, phi, r, z, k):
        a0 = math.radians(k * self.d)
        a1 = math.radians((k + 1) * self.d)
        u = (phi - k * self.d) / self.d
        x = r * ((1 - u) * math.cos(a0) + u * math.cos(a1))
        y = r * ((1 - u) * math.sin(a0) + u * math.sin(a1))
        return (x, y, z)


def _newell(pts):
    n = [0.0, 0.0, 0.0]
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return bs.v_norm(tuple(n)) if bs.v_len(tuple(n)) > 1e-12 else (0.0, 0.0, 1.0)


class _Bilder:
    """Sammelt Abziehbilder (einzelne ebene Flächen knapp über der Unterlage) mit Vertexfarbe."""

    def __init__(self, netz, seg, abstand=0.012):
        self.netz = netz
        self.rund = _Rund(seg)
        self.abstand = abstand
        self.farben = {}          # Vertexindex -> Grauwert
        self.gesperrt = []        # [(k, z_lo, z_hi)] Facetten mit verschobenen Ecken (Dellen): dort nichts kleben
        self.dreiecke = 0

    def _flaeche(self, pts3, normale, material, farbwerte):
        if len(pts3) < 3:
            return
        n = _newell(pts3)
        if bs.v_dot(n, normale) < 0:
            pts3 = pts3[::-1]
            farbwerte = farbwerte[::-1]
        b = len(self.netz.verts)
        for q, f in zip(pts3, farbwerte):
            self.netz.verts.append(tuple(bs.v_add(q, bs.v_mul(normale, self.abstand))))
            self.farben[len(self.netz.verts) - 1] = f
        idx = tuple(range(b, b + len(pts3)))
        self._soll(len(self.netz.faces), normale)
        self.netz.faces.append((idx, self.netz._mat(material), False))
        self.dreiecke += len(idx) - 2

    def _soll(self, i_flaeche, normale):
        """Gewünschte Normale merken: die Objekt-Erzeugung richtet Einzelflächen nicht zuverlässig aus."""
        if not hasattr(self.netz, "normalen_soll"):
            self.netz.normalen_soll = {}
        self.netz.normalen_soll[i_flaeche] = tuple(normale)

    def senkrecht(self, r, poly, material, farbe=None, abstand=None):
        """poly [(phi_grad, z)] auf dem senkrechten Drehflächen-Ring mit Radius r (auf Facetten zerlegt)."""
        if len(poly) < 3:
            return
        if abstand is not None:
            alt, self.abstand = self.abstand, abstand
        phis = [q[0] for q in poly]
        for k in self.rund.facetten(min(phis), max(phis)):
            a0, a1 = k * self.rund.d, (k + 1) * self.rund.d
            teil = _clip(_clip(list(poly), -1, 0, -a0), 1, 0, a1)
            if len(teil) < 3 or abs(_flaeche2(teil)) < 1e-7:
                continue
            zs = [q[1] for q in teil]
            km = k % self.rund.seg
            if any(g[0] == km and min(zs) < g[2] and max(zs) > g[1] for g in self.gesperrt):
                continue
            am = math.radians((k + 0.5) * self.rund.d)
            pts3 = [self.rund.punkt(q[0], r, q[1], k) for q in teil]
            fw = [farbe(q[0], q[1]) if callable(farbe) else (farbe if farbe is not None else 1.0) for q in teil]
            self._flaeche(pts3, (math.cos(am), math.sin(am), 0.0), material, fw)
        if abstand is not None:
            self.abstand = alt

    def senkrecht_dreiecke(self, r, dreiecke, material):
        """[(drei Punkte (phi_grad, z), drei Grauwerte)] – Farbe innerhalb jedes Dreiecks baryzentrisch verteilt
        (weiche Übergänge ohne harte Kante, z. B. Läufer, die in die Fläche auslaufen)."""
        for tri, werte in dreiecke:
            (x0, y0), (x1, y1), (x2, y2) = tri
            det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(det) < 1e-12:
                continue

            def fw(ph, zz, tri=tri, werte=werte, det=det):
                (x0, y0), (x1, y1), (x2, y2) = tri
                l0 = ((y1 - y2) * (ph - x2) + (x2 - x1) * (zz - y2)) / det
                l1 = ((y2 - y0) * (ph - x2) + (x0 - x2) * (zz - y2)) / det
                return l0 * werte[0] + l1 * werte[1] + (1 - l0 - l1) * werte[2]
            self.senkrecht(r, list(tri), material, fw)

    def dach(self, ringe_rz, poly, material, farbe=None):
        """poly [(phi_grad, r)] auf der Dachfläche; ringe_rz = Profilpunkte [(r, z)] von außen nach innen."""
        phis = [q[0] for q in poly]
        for k in self.rund.facetten(min(phis), max(phis)):
            a0, a1 = k * self.rund.d, (k + 1) * self.rund.d
            teil0 = _clip(_clip(list(poly), -1, 0, -a0), 1, 0, a1)
            if len(teil0) < 3:
                continue
            for j in range(len(ringe_rz) - 1):
                (ra, za), (rb, zb) = ringe_rz[j], ringe_rz[j + 1]
                teil = _clip(_clip(teil0, 0, 1, ra), 0, -1, -rb)
                if len(teil) < 3 or abs(_flaeche2(teil)) < 1e-7:
                    continue

                def z_an(r, ra=ra, za=za, rb=rb, zb=zb):
                    return za + (zb - za) * (ra - r) / max(ra - rb, 1e-9)
                pts3 = [self.rund.punkt(q[0], q[1], z_an(q[1]), k) for q in teil]
                # Facettennormale aus den Eckpunkten der Dachfacette
                A0 = self.rund.punkt(a0, ra, za, k)
                A1 = self.rund.punkt(a1, ra, za, k)
                B0 = self.rund.punkt(a0, max(rb, 1e-6), zb, k)
                nrm = bs.v_norm(bs.v_cross(bs.v_sub(A1, A0), bs.v_sub(B0, A0)))
                if nrm[2] < 0:
                    nrm = bs.v_mul(nrm, -1)
                fw = [farbe(q[0], q[1]) if callable(farbe) else (farbe if farbe is not None else 1.0) for q in teil]
                self._flaeche(pts3, nrm, material, fw)

    def eben(self, mitte, achse_u, achse_v, normale, poly, material, farbe=1.0):
        pts3 = [bs.v_add(mitte, bs.v_add(bs.v_mul(achse_u, q[0]), bs.v_mul(achse_v, q[1]))) for q in poly]
        self._flaeche(pts3, normale, material, [farbe] * len(pts3))

    def niet(self, mitte, achse_u, achse_v, normale, groesse, material, farbe=1.0, auf=0.0):
        """Flache Pyramide (4 Dreiecke) – ein Niet- oder Schraubenkopf."""
        g = groesse / 2
        basis = bs.v_add(mitte, bs.v_mul(normale, self.abstand + auf))
        ecken = [bs.v_add(basis, bs.v_add(bs.v_mul(achse_u, su * g), bs.v_mul(achse_v, sv * g)))
                 for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        spitze = bs.v_add(basis, bs.v_mul(normale, groesse * 0.45))
        b = len(self.netz.verts)
        self.netz.verts.extend(ecken + [spitze])
        for i in range(4):
            self.farben[b + i] = farbe
        self.farben[b + 4] = farbe
        m = self.netz._mat(material)
        for i in range(4):
            fn = _newell([ecken[i], ecken[(i + 1) % 4], spitze])
            self._soll(len(self.netz.faces), fn if bs.v_dot(fn, normale) > 0 else bs.v_mul(fn, -1))
            self.netz.faces.append(((b + i, b + (i + 1) % 4, b + 4), m, False))
        self.dreiecke += 4


def _rauschen(seed):
    """Glatte, periodische Zufallsfunktion des Winkels (Grad) mit Werten 0..1."""
    rnd = random.Random(seed)
    teile = [(f, rnd.uniform(0, 2 * math.pi), a) for f, a in ((2, 0.30), (5, 0.30), (11, 0.25), (17, 0.15))]

    def n(phi):
        x = math.radians(phi)
        return 0.5 + 0.5 * sum(a * math.sin(f * x + ph) for f, ph, a in teile)
    return n


def _abnutzung_wert(p, geo, a, n, n2):
    """Grauwert (0..1, wirkt wie Helligkeit) für einen Punkt auf dem Drehkörper – Rückgabe f(phi, r, z, zone)."""
    hs = float(p["sockel_hoehe"])
    zk0, H = geo["z_kragen_unten"], float(p["hoehe"])
    oben_kanten = [zb - float(p["band_hoehe"]) / 2 for zb in geo["baender"]] + [zk0]

    def f(phi, r, z, zone):
        w = 1.0
        if zone == "sockel":
            w -= a * (0.12 + 0.25 * n2(phi)) * (0.6 if z > 0.01 else 1.0)
        elif zone == "mantel":
            w -= a * 0.38 * max(0.0, 1.0 - (z - hs) / 2.2)                  # Spritzwasser, Erde
            for zo in oben_kanten:                                           # unter Band/Kragen läuft Wasser ab
                if -1e-6 <= zo - z < 0.05:
                    w -= a * (0.16 + 0.28 * n(phi + 40))
            w -= a * 0.36 * n(phi)                                           # senkrechte Schlieren
        elif zone == "kragen":
            w -= a * (0.10 + 0.28 * n(phi + 90))
            if z > H - 1e-6:
                w -= a * 0.18                                                # Schmutz auf der Oberkante
            elif z < zk0 + 1e-6:
                w -= a * 0.14                                                # Tropfkante unten
        elif zone == "dach":
            rd = geo["r_dachrand"]
            w -= a * (0.40 * max(0.0, (r - 0.5 * rd) / (0.5 * rd)) + 0.18 * n2(phi + 15))
        return max(0.35, min(1.0, w))
    return f


def baue_behaelter(p):
    seg = max(8, int(p["segmente"]))
    profil, geo = behaelter_profil(p)
    netz = _netz(p["name"], p)
    ringe = drehkoerper(netz, profil, seg)
    n_koerper = len(netz.verts)
    R = float(p["radius"])
    hs = float(p["sockel_hoehe"])
    H = float(p["hoehe"])
    hinweise = []
    a = max(0.0, min(1.0, float(p["abnutzung"] or 0.0)))
    seed = int(p["seed"])
    rnd = random.Random(seed)
    n1, n2 = _rauschen(seed), _rauschen(seed + 101)
    wert = _abnutzung_wert(p, geo, a, n1, n2)
    bilder = _Bilder(netz, seg)
    d_seg = 360.0 / seg

    # --- Dellen: Eckpunkte eines Zwischenrings nach innen drücken (die Facetten daneben bekommen keine Bilder)
    zw = geo["zwischenringe"]
    ring_z = [z for (_, z, _, _) in profil]
    dellen_ecken = {}
    for dl in p["dellen"] or []:
        zd = float(dl.get("hoehe", zw[0] if zw else 0.0))
        i_ring = next((i for i, (r, z, _, _) in enumerate(profil) if abs(r - R) < 1e-9 and abs(z - zd) < 0.06
                       and z in zw), None)
        if i_ring is None:
            raise ValueError(f"dellen: Höhe {zd} m ist kein Zwischenring (zwischenringe = {zw})")
        k = int(round(float(dl.get("winkel", 0.0)) / d_seg)) % seg
        t = float(dl.get("tiefe", 0.05))
        vi = ringe[i_ring][k]
        x, y, z = netz.verts[vi]
        rr = math.hypot(x, y)
        netz.verts[vi] = (x * (rr - t) / rr, y * (rr - t) / rr, z)
        dellen_ecken[vi] = t
        z_lo, z_hi = ring_z[i_ring - 1], ring_z[i_ring + 1]
        for kk in (k - 1, k):
            bilder.gesperrt.append((kk % seg, z_lo, z_hi))

    # --- Stutzen, Mannlöcher, Dachaufbauten (wie bisher), dazu Warnstreifen an der Stutzenstütze
    for s_ in p["stutzen"] or []:
        phi = math.radians(float(s_.get("winkel", 0.0)))
        z = float(s_.get("hoehe", 1.0))
        d = float(s_.get("durchmesser", 0.4))
        L = float(s_.get("laenge", 1.0))
        r_end = R + L
        _radial(netz, phi, z, R - 0.05, r_end, d / 2, 12, p["material_rohr"])
        _radial(netz, phi, z, R - 0.02, R + 0.04, d / 2 + 0.12, 12, p["material_aufbau"])
        if s_.get("flansch", True):
            _radial(netz, phi, z, r_end - 0.06, r_end, d / 2 + 0.09, 12,
                    p["material_warnung"] if s_.get("warnung") else p["material_aufbau"])
        if s_.get("stuetze", True) and z - d / 2 > 0.2:
            rm = r_end - 0.35
            c = (rm * math.cos(phi), rm * math.sin(phi))
            t = (-math.sin(phi), math.cos(phi))
            b2 = d / 2 + 0.05
            zo = z - d / 2 + 0.02
            pts = []
            for u in (-b2, b2):
                for v in (-0.15, 0.15):
                    for zz in (0.0, zo):
                        pts.append((c[0] + t[0] * u + math.cos(phi) * v, c[1] + t[1] * u + math.sin(phi) * v, zz))
            koerper(netz, pts, p["material_sockel"])
            if s_.get("warnung"):
                nrm = (math.cos(phi), math.sin(phi), 0.0)
                mitte = (c[0] + nrm[0] * 0.15, c[1] + nrm[1] * 0.15, 0.0)
                for poly, i in streifen_polys(-b2, b2, 0.02, zo - 0.02, 0.12, 45.0):
                    bilder.eben(mitte, (t[0], t[1], 0.0), (0.0, 0.0, 1.0), nrm, poly,
                                p["material_warnung"] if i % 2 == 0 else p["material_warnung2"], 1.0)
    for m in p["mannloecher"] or []:
        phi = math.radians(float(m.get("winkel", 0.0)))
        z = float(m.get("hoehe", 1.2))
        d = float(m.get("durchmesser", 0.7))
        _radial(netz, phi, z, R - 0.03, R + 0.06, d / 2 + 0.08, 16, p["material_aufbau"])
        _radial(netz, phi, z, R + 0.05, R + 0.1, d / 2 - 0.02, 16, p["material_aufbau"])
    for a_ in p["dachaufbauten"] or []:
        phi = math.radians(float(a_.get("winkel", 45.0)))
        r = float(a_.get("abstand", R * 0.5))
        x, y = r * math.cos(phi), r * math.sin(phi)
        zb = dach_z(geo, p, r)
        art = a_.get("art", "luefter")
        if art == "luefter":
            d = float(a_.get("durchmesser", 0.8))
            h = float(a_.get("hoehe", 0.8))
            _senkrecht(netz, x, y, zb - 0.15, zb + h, d / 2, 12, p["material_aufbau"])
            _senkrecht(netz, x, y, zb + h, zb + h + 0.12, d / 2 * 0.8, 12, p["material_aufbau"])
            _senkrecht(netz, x, y, zb + h + 0.12, zb + h + 0.2, d / 2 * 1.3, 12, p["material_aufbau"])
        elif art == "luke":
            g = float(a_.get("groesse", 0.8))
            h = float(a_.get("hoehe", 0.15))
            t = (-math.sin(phi), math.cos(phi))
            ra = (math.cos(phi), math.sin(phi))
            z_lo = min(dach_z(geo, p, r - g / 2), dach_z(geo, p, r + g / 2)) - 0.08
            z_hi = max(dach_z(geo, p, r - g / 2), dach_z(geo, p, r + g / 2)) + h
            pts = [(x + t[0] * u + ra[0] * v, y + t[1] * u + ra[1] * v, zz)
                   for u in (-g / 2, g / 2) for v in (-g / 2, g / 2) for zz in (z_lo, z_hi)]
            koerper(netz, pts, p["material_aufbau"])
        else:
            raise ValueError(f"dachaufbauten: unbekannte Art „{art}“ (luefter | luke)")
    # Konsolen (Halter) und Typschilder
    for ko in p["konsolen"] or []:
        phi = math.radians(float(ko.get("winkel", 0.0)))
        z = float(ko.get("hoehe", 2.0))
        ab = float(ko.get("abstand", 0.3))
        t = (-math.sin(phi), math.cos(phi))
        pts = [((R - 0.02 + v) * math.cos(phi) + t[0] * u, (R - 0.02 + v) * math.sin(phi) + t[1] * u, z + w)
               for u in (-0.03, 0.03) for v in (0.0, ab + 0.02) for w in (-0.03, 0.03)]
        koerper(netz, pts, p["material_aufbau"])
    for sc in p["schilder"] or []:
        phi = float(sc.get("winkel", 0.0))
        z = float(sc.get("hoehe", 1.6))
        b, h = float(sc.get("breite", 0.5)), float(sc.get("hoehe_platte", 0.35))
        k = int(math.floor(phi / d_seg))
        # Schild eben auf die Facette (in deren Mitte), damit es nirgends absteht oder einsinkt
        am = math.radians((k + 0.5) * d_seg)
        nrm = (math.cos(am), math.sin(am), 0.0)
        tt = (-math.sin(am), math.cos(am), 0.0)
        c = bilder.rund.punkt(phi, R, z, k)
        pts = [bs.v_add(c, bs.v_add(bs.v_mul(tt, u), bs.v_add(bs.v_mul(nrm, w), (0.0, 0.0, v))))
               for u in (-b / 2, b / 2) for v in (-h / 2, h / 2) for w in (-0.01, 0.02)]
        koerper(netz, pts, p["material_schild"])
        for su in (-1, 1):
            for sv in (-1, 1):
                q = bs.v_add(c, bs.v_add(bs.v_mul(tt, su * (b / 2 - 0.04)), (0.0, 0.0, sv * (h / 2 - 0.04))))
                bilder.niet(bs.v_add(q, bs.v_mul(nrm, 0.02 - bilder.abstand)), tt, (0.0, 0.0, 1.0), nrm, 0.03,
                            p["material_naehte"])

    # --- Plattenstöße (senkrechte Nähte) je Mantelschuss, versetzt; Nietreihen darauf
    def mantel_wert(phi, z):
        return wert(phi, R, z, "mantel")

    def flaeche_wert(phi, z):     # Wert der Unterlage, wie die Fläche ihn zwischen den Ringen interpoliert
        zs = [zz for (r, zz, _, _) in profil if abs(r - R) < 1e-9]
        lo = max([zz for zz in zs if zz <= z + 1e-9], default=zs[0])
        hi = min([zz for zz in zs if zz >= z - 1e-9], default=zs[-1])
        k = math.floor(phi / d_seg)
        u = phi / d_seg - k

        def am(pp, zz):
            return mantel_wert(pp, zz)
        w_lo = (1 - u) * am(k * d_seg, lo) + u * am((k + 1) * d_seg, lo)
        w_hi = (1 - u) * am(k * d_seg, hi) + u * am((k + 1) * d_seg, hi)
        t = 0.0 if hi - lo < 1e-9 else (z - lo) / (hi - lo)
        return w_lo + (w_hi - w_lo) * t

    n_st = int(p["stoesse"] or 0)
    sb = float(p["stoss_breite"])
    nab = float(p["niet_abstand"] or 0.0)
    nber = p["niet_bereiche"]

    def niet_erlaubt(phi):
        if nber is None:
            return True
        for w0, w1 in nber:
            w0, w1 = float(w0) % 360, float(w1) % 360
            x = phi % 360
            if (w0 <= x <= w1) if w0 <= w1 else (x >= w0 or x <= w1):
                return True
        return False

    if n_st > 0:
        for i_s, (z0, z1) in enumerate(geo["schuesse"]):
            for j in range(n_st):
                phi = float(p["stoss_winkel"]) + (j + 0.5 * (i_s % 2)) * 360.0 / n_st
                dw = math.degrees(sb / 2 / R)
                poly = [(phi - dw, z0 + 0.01), (phi + dw, z0 + 0.01), (phi + dw, z1 - 0.01), (phi - dw, z1 - 0.01)]
                bilder.senkrecht(R, poly, p["material_naehte"], lambda ph, zz: flaeche_wert(ph, zz) * 0.9)
                if nab > 0 and niet_erlaubt(phi):
                    k = int(math.floor(phi / d_seg))
                    am_ = math.radians((k + 0.5) * d_seg)
                    nrm = (math.cos(am_), math.sin(am_), 0.0)
                    tt = (-math.sin(am_), math.cos(am_), 0.0)
                    anz = max(1, int((z1 - z0 - 0.2) / nab))
                    for q_ in range(anz + 1):
                        zz = z0 + 0.1 + (z1 - z0 - 0.2) * q_ / max(anz, 1)
                        if any(g[0] == k % seg and g[1] < zz < g[2] for g in bilder.gesperrt):
                            continue
                        bilder.niet(bilder.rund.punkt(phi, R, zz, k), tt, (0.0, 0.0, 1.0), nrm,
                                    float(p["niet_groesse"]), p["material_naehte"],
                                    flaeche_wert(phi, zz) * 0.85, auf=0.002)

    # --- Läufer (Rost-/Schmutzfahnen): oben dunkel, nach unten in die Fläche auslaufend
    r_fl = {"mantel": R, "kragen": geo["r_kragen"], "sockel": geo["r_sockel"]}
    zone_grenzen = {"mantel": None, "kragen": (geo["z_kragen_unten"], H), "sockel": (0.0, hs - geo["sockel_fase"])}

    def laeufer(phi, z_top, laenge, breite, flaeche="mantel", material=None, staerke=0.5):
        r = r_fl[flaeche]
        if flaeche == "mantel":
            sch = next(((z0, z1) for z0, z1 in geo["schuesse"] if z0 - 1e-6 <= z_top <= z1 + 1e-6), None)
            if sch is None:
                return
            z_lo = max(sch[0] + 0.02, z_top - laenge)
            z_top = min(z_top, sch[1] - 0.005)
        else:
            g0, g1 = zone_grenzen[flaeche]
            z_lo = max(g0 + 0.02, z_top - laenge)
            z_top = min(z_top, g1 - 0.005)
        if z_top - z_lo < 0.1:
            return
        dw = math.degrees(breite / 2 / r)
        drift = rnd.uniform(-0.3, 0.3) * dw
        zm = z_top - (z_top - z_lo) * 0.3
        TL, TC, TR = (phi - dw, z_top), (phi, z_top), (phi + dw, z_top)
        M, B = (phi + drift * 0.4, zm), (phi + drift, z_lo)
        mat = material or p["material_laeufer"]
        if flaeche == "mantel":     # gleiches Material wie die Fläche: dunkler Kern, Ränder = Wert der Fläche
            def w(q, k):
                return flaeche_wert(q[0], q[1]) * (1.0 - staerke * k)
            wTL, wTC, wTR, wM, wB = w(TL, 0.15), w(TC, 1.0), w(TR, 0.15), w(M, 0.75), w(B, 0.0)
        else:                       # Rost über Farbe: eigene Farbe, unten heller auslaufend
            wTL, wTC, wTR, wM, wB = 0.8, 0.62, 0.8, 0.72, 0.95
        bilder.senkrecht_dreiecke(r, [((TL, M, TC), (wTL, wM, wTC)), ((TC, M, TR), (wTC, wM, wTR)),
                                      ((TR, M, B), (wTR, wM, wB)), ((B, M, TL), (wB, wM, wTL))], mat)

    for l_ in p["laeufer"] or []:
        laeufer(float(l_.get("winkel", 0.0)), float(l_.get("hoehe", 2.0)), float(l_.get("laenge", 1.0)),
                float(l_.get("breite", 0.2)), l_.get("flaeche", "mantel"), l_.get("material"),
                float(l_.get("staerke", 0.5)))
    oben_kanten = [zb - float(p["band_hoehe"]) / 2 for zb in geo["baender"]] + [geo["z_kragen_unten"]]
    for i in range(int(p["laeufer_zufall"] or 0)):
        art = rnd.random()
        phi = rnd.uniform(0, 360)
        if art < 0.6:       # unter Bändern und unter dem Kragen auf dem Mantel
            zo = rnd.choice(oben_kanten)
            laeufer(phi, zo - 0.005, rnd.uniform(0.7, 2.0), rnd.uniform(0.14, 0.42), "mantel",
                    staerke=rnd.uniform(0.5, 0.8))
        else:               # Rost läuft über den lackierten Kragen
            laeufer(phi, H - 0.01, rnd.uniform(0.35, 0.86), rnd.uniform(0.06, 0.2), "kragen")

    # --- Abgeplatzte Farbe: Flecken am Kragen und auf dem Dach
    def fleck(groesse):
        pts = []
        for j in range(7):
            w = 2 * math.pi * (j + rnd.uniform(-0.3, 0.3)) / 7
            rr = groesse * rnd.uniform(0.55, 1.0)
            pts.append((math.cos(w) * rr, math.sin(w) * rr * rnd.uniform(0.6, 1.0)))
        return _huelle2(pts)

    rk = geo["r_kragen"]
    for i in range(int(p["abplatzer"] or 0)):
        g = rnd.uniform(0.07, 0.22)
        phi = rnd.uniform(0, 360)
        lo_, hi_ = geo["z_kragen_unten"] + g + 0.04, H - g - 0.03
        if hi_ <= lo_:
            continue
        zc = rnd.uniform(lo_, hi_)
        poly = [(phi + math.degrees(u / rk), zc + v) for u, v in fleck(g)]
        bilder.senkrecht(rk, _huelle2(poly), p["material_abplatzer"], 0.8)
    dach_rz = [(r, z) for (r, z, _, _) in profil if z >= geo["z_dachrand"] - 1e-9 and r <= geo["r_dachrand"] + 1e-9
               and not (abs(r - geo["r_dachrand"]) < 1e-9 and z > geo["z_dachrand"] + 1e-9)]
    dach_rz.sort(key=lambda q: -q[0])
    for i in range(int(p["abplatzer_dach"] or 0)):
        g = rnd.uniform(0.1, 0.32)
        rr = geo["r_dachrand"] * math.sqrt(rnd.uniform(0.15, 0.9))
        phi = rnd.uniform(0, 360)
        poly = [(phi + math.degrees(u / max(rr, 0.3)), min(geo["r_dachrand"] - 0.02, max(0.05, rr + v)))
                for u, v in fleck(g)]
        bilder.dach(dach_rz, _huelle2(poly), p["material_abplatzer"],
                    lambda ph, r_: 0.62 * wert(ph, r_, 0.0, "dach"))

    # --- Warnstreifen (schräg, zweifarbig) auf Sockel, Mantel oder Kragen
    for ws in p["warnstreifen"] or []:
        fl = ws.get("flaeche", "sockel")
        r = r_fl[fl]
        w0, w1 = float(ws.get("winkel_von", 0.0)), float(ws.get("winkel_bis", 20.0))
        if w1 < w0:
            w1 += 360
        if fl == "sockel":
            v0, v1 = 0.01, hs - geo["sockel_fase"] - 0.01
        elif fl == "kragen":
            v0, v1 = geo["z_kragen_unten"] + 0.01, H - 0.01
        else:
            v0, v1 = float(ws.get("hoehe_von", hs + 0.5)), float(ws.get("hoehe_bis", hs + 1.0))
        v0 = float(ws.get("hoehe_von", v0)) if fl != "mantel" else v0
        v1 = float(ws.get("hoehe_bis", v1)) if fl != "mantel" else v1
        b = float(ws.get("breite", 0.15))
        u0, u1 = math.radians(w0) * r, math.radians(w1) * r            # Bogenlänge
        for poly, i in streifen_polys(u0, u1, v0, v1, b, float(ws.get("neigung", 45.0))):
            pp = [(math.degrees(u / r), v) for u, v in poly]
            bilder.senkrecht(r, pp, p["material_warnung"] if i % 2 == 0 else p["material_warnung2"],
                             0.9 if fl == "sockel" else 1.0, abstand=0.006)

    _material_defs_kuerzen(netz)
    # --- Vertexfarben (Abnutzung)
    if a > 1e-6:
        farben = []
        zk0 = geo["z_kragen_unten"]
        for i, v in enumerate(netz.verts):
            if i >= n_koerper:
                farben.append(bilder.farben.get(i, 1.0 - 0.15 * a))
                continue
            x, y, z = v
            r = math.hypot(x, y)
            phi = math.degrees(math.atan2(y, x)) % 360
            if z < hs + 1e-6 and r > R + 1e-6 or z < 1e-6:
                zone = "sockel"
            elif z >= geo["z_dachrand"] - 1e-6 and r <= geo["r_dachrand"] + 1e-6:
                zone = "dach"
            elif z >= zk0 + 1e-6 or (z >= zk0 - 1e-6 and r > R + 1e-6):
                zone = "kragen"
            else:
                zone = "mantel"
            w = wert(phi, r, z, zone)
            if i in dellen_ecken:
                w -= 0.12 * a
            farben.append(max(0.3, w))
        netz.farben = [(f ** 2.2,) * 3 for f in farben]     # Helligkeit wirkt wie sRGB; COLOR_0 ist linear
    if bilder.dreiecke:
        hinweise.append(f"Details/Abziehbilder: {bilder.dreiecke} Dreiecke")

    kol = None
    if p["kollision"]:
        ks = max(8, int(p["kollision_segmente"]))
        if p["kollision_form"] == "huelle":
            # konvexe Hülle des Profils (r, z) gedreht: ein konvexer Körper (Godot: -convcolonly)
            pts = [(geo["r_sockel"], 0.0), (geo["r_sockel"], hs), (geo["r_kragen"], geo["z_kragen_unten"]),
                   (geo["r_kragen"], H)] + [(r, z) for (r, z, _, _) in profil if z >= geo["z_dachrand"] - 1e-9]
            pts += [(0.0, 0.0)]
            h2 = _huelle2([(round(r, 6), round(z, 6)) for r, z in pts])
            # gegen den Uhrzeigersinn ab (0, 0): rechte Kette von unten nach oben
            start = h2.index(min(h2, key=lambda q: (q[1], q[0])))
            h2 = h2[start:] + h2[:start]
            prof = [(r, z, None, True) for r, z in h2 if r > 1e-9 or z < 1e-9]
            if prof[-1][0] > 1e-9:
                prof.append((0.0, max(z for _, z in h2), None, True))
            prof = [(r, z, m_, sc_) for (r, z, m_, sc_) in prof]
            if prof[0][0] > 1e-9:
                prof.insert(0, (0.0, 0.0, None, True))
            kol = bs.Netz(p["name"] + "-convcolonly")
            drehkoerper(kol, prof, ks)
        elif p["kollision_form"] == "genau":
            kol = bs.Netz(p["name"] + "-colonly")
            einfach = [(0.0, 0.0, None, True), (geo["r_sockel"], 0.0, None, True),
                       (geo["r_sockel"], hs, None, True), (R, hs, None, True),
                       (R, geo["z_kragen_unten"], None, True), (geo["r_kragen"], geo["z_kragen_unten"], None, True),
                       (geo["r_kragen"], H, None, True), (geo["r_dachrand"], H, None, True),
                       (geo["r_dachrand"], geo["z_dachrand"], None, True)]
            if p["dach"] == "kuppel":
                einfach.append((geo["r_dachrand"] * 0.5, dach_z(geo, p, geo["r_dachrand"] * 0.5), None, True))
            einfach.append((0.0, geo["z_spitze"], None, True))
            drehkoerper(kol, einfach, ks)
        else:
            raise ValueError("kollision_form: genau | huelle")
    anker = {
        "achse_unten": (0.0, 0.0, 0.0),
        "dach_mitte": (0.0, 0.0, geo["z_spitze"]),
        "dachrand_vorne": (0.0, geo["r_dachrand"], geo["z_dachrand"]),
        "sockel_vorne": (0.0, geo["r_sockel"], hs),
    }
    richtung = {"achse_unten": (0.0, 0.0, 1.0), "dach_mitte": (0.0, 0.0, 1.0),
                "dachrand_vorne": (0.0, 1.0, 0.0), "sockel_vorne": (0.0, 1.0, 0.0)}
    info = {"radius_mantel": R, "radius_sockel": round(geo["r_sockel"], 5), "radius_kragen": round(geo["r_kragen"], 5),
            "radius_dachrand": round(geo["r_dachrand"], 5), "hoehe_dachrand": round(geo["z_dachrand"], 5),
            "hoehe_aufkantung": H, "hoehe_spitze": round(geo["z_spitze"], 5),
            "hoehe_kragen_unten": round(geo["z_kragen_unten"], 5), "baender": [round(b, 4) for b in geo["baender"]],
            "schuesse": [[round(z0, 4), round(z1, 4)] for z0, z1 in geo["schuesse"]],
            "dreiecke_details": bilder.dreiecke}
    return netz, kol, anker, richtung, info, hinweise


# ----------------------------------------------------------------------------
# mauerfeld
# ----------------------------------------------------------------------------
def _wand_profil(p):
    """Querschnitt (z_datei, y) des Wandkörpers mit Fuß: vorne unten -> hinten unten -> hinten oben -> vorne oben."""
    t = float(p["staerke"]) / 2
    fb = float(p["fuss_breite"]) / 2
    fh, fs = float(p["fuss_hoehe"]), float(p["fuss_sockel"])
    hw = float(p["hoehe_wand"])
    if not (0 <= fs < fh < hw) or fb < t:
        raise ValueError("mauerfeld: fuss_sockel < fuss_hoehe < hoehe_wand und fuss_breite ≥ staerke nötig")
    seiten = _seiten(p["fuss_seiten"])
    vorne = [(-fb, 0.0), (-fb, fs), (-t, fh)] if -1 in seiten else [(-t, 0.0)]
    hinten = [(fb, 0.0), (fb, fs), (t, fh)] if 1 in seiten else [(t, 0.0)]
    pts = [vorne[0]] + hinten + [(t, hw), (-t, hw)] + vorne[1:][::-1]
    sauber = []
    for q in pts:
        if not sauber or abs(q[0] - sauber[-1][0]) + abs(q[1] - sauber[-1][1]) > 1e-9:
            sauber.append(q)
    return sauber


def _unterteilen(profil, hoehen):
    """Senkrechte Kanten eines Querschnitts (z, y) an den angegebenen Höhen teilen (Punkte auf der Kante)."""
    aus = []
    n = len(profil)
    for i in range(n):
        a, b = profil[i], profil[(i + 1) % n]
        aus.append(a)
        if abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) > 1e-9:
            zw = [y for y in hoehen if min(a[1], b[1]) + 1e-6 < y < max(a[1], b[1]) - 1e-6]
            aus += [(a[0], y) for y in sorted(zw, reverse=b[1] < a[1])]
    return aus


def baue_mauerfeld(p):
    o = p["_oben"]

    def F(x, y, z):            # Datei -> Blender
        return bs.ein((x, y, z), o)

    L = float(p["laenge"])
    x0, x1 = -L / 2, L / 2
    t = float(p["staerke"]) / 2
    hw = float(p["hoehe_wand"])
    ah, au = float(p["abdeckung_hoehe"]), float(p["abdeckung_ueberstand"])
    fase = float(p["fase"])
    netz = _netz(p["name"], p)
    kol = bs.Netz(p["name"] + "-colonly") if p["kollision"] else None

    # Wandkörper mit Fuß: Prisma entlang X (Stoßflächen eben, ohne Fase)
    prof = _wand_profil(p)
    ab = float(p["abnutzung"])
    if ab > 1e-6:   # Zwischenlinien auf den Wandflächen, damit der Farbverlauf (Vertexfarbe) dort enden kann
        prof = _unterteilen(prof, [float(p["fuss_hoehe"]) + 0.6, hw - 0.9])
    m_wand = p["material_wand"]
    netz.ringe([[F(x, y, z) for (z, y) in prof] for x in (x0, x1)], m_wand, laengs_scharf=True)
    # Material des Fußes: die schrägen und senkrechten Flächen unterhalb fuss_hoehe
    if p["material_fuss"] != m_wand:
        mf = netz._mat(p["material_fuss"])
        neu = []
        for idx, m, g in netz.faces:
            ys = [netz.verts[i][2] for i in idx]
            neu.append((idx, mf if max(ys) <= float(p["fuss_hoehe"]) + 1e-6 and len(idx) == 4 else m, g))
        netz.faces = neu
    if kol is not None:
        kol.ringe([[F(x, y, z) for (z, y) in prof] for x in (x0, x1)], None, laengs_scharf=True)

    # Abdeckung (Stahl) mit Überstand; Stoßflächen ohne Fase
    mn, mx = F(x0, hw, t + au), F(x1, hw + ah, -t - au)
    lo = [min(a, b) for a, b in zip(mn, mx)]
    hi = [max(a, b) for a, b in zip(mn, mx)]
    koerper(netz, fase_quader_punkte(lo, hi, fase * 0.5, ohne=("-x", "+x")), p["material_abdeckung"])
    if kol is not None:
        koerper(kol, fase_quader_punkte(lo, hi, 0.0), None)
    top = hw + ah

    # Zinnen (Aufsätze) auf der Abdeckung
    nz = int(p["zinnen"])
    if nz > 0:
        za = float(p["zinnen_abstand"]) if p["zinnen_abstand"] else L / nz
        zl, zt, zh = float(p["zinne_laenge"]), float(p["zinne_tiefe"]) / 2, float(p["zinne_hoehe"])
        for i in range(nz):
            xc = (i - (nz - 1) / 2) * za
            a, b = F(xc - zl / 2, top - 0.02, zt), F(xc + zl / 2, top + zh, -zt)
            lo_ = [min(u, v) for u, v in zip(a, b)]
            hi_ = [max(u, v) for u, v in zip(a, b)]
            koerper(netz, fase_quader_punkte(lo_, hi_, fase * 1.5, ohne=("-z",)), p["material_zinnen"])
            if kol is not None:
                koerper(kol, fase_quader_punkte(lo_, hi_, 0.0), None)

    # Mittelstütze (Pilaster) bei x = 0
    sb = float(p["stuetze_breite"]) / 2
    sv = float(p["stuetze_vorsprung"])
    st_seiten = _seiten(p["stuetze_seiten"]) if p["stuetze"] else ()
    if p["stuetze"]:
        zv = -(t + sv) if -1 in st_seiten else -t + 0.01
        zh_ = (t + sv) if 1 in st_seiten else t - 0.01
        a, b = F(-sb, 0.0, zh_), F(sb, top + float(p["stuetze_ueber"]), zv)
        lo_ = [min(u, v) for u, v in zip(a, b)]
        hi_ = [max(u, v) for u, v in zip(a, b)]
        koerper(netz, fase_quader_punkte(lo_, hi_, fase, ohne=("-z",)), p["material_stuetze"])
        if kol is not None:
            koerper(kol, fase_quader_punkte(lo_, hi_, 0.0), None)

    # Lisenen an beiden Stößen (je Seite), unten in die Böschung eingebunden
    if p["lisenen"]:
        lb_, lv = float(p["lisene_breite"]), float(p["lisene_vorsprung"])
        y0 = float(p["fuss_hoehe"]) - 0.1
        for s in (-1, 1):
            for xs in (x0, x1 - lb_):
                a, b = F(xs, y0, s * (t - 0.02)), F(xs + lb_, hw, s * (t + lv))
                lo_ = [min(u, v) for u, v in zip(a, b)]
                hi_ = [max(u, v) for u, v in zip(a, b)]
                ohne = ("-x",) if xs == x0 else ("+x",)
                koerper(netz, fase_quader_punkte(lo_, hi_, min(fase * 0.5, lv * 0.5), ohne=ohne),
                        p["material_lisenen"])

    # Streifen (Teamfarbe) links und rechts der Stütze, je Seite
    if p["streifen"]:
        y0, y1 = (float(v) for v in p["streifen_hoehe"])
        rv = float(p["streifen_vorsprung"])
        innen = (sb if p["stuetze"] else 0.0) + float(p["streifen_abstand"])
        aussen = L / 2 - float(p["streifen_rand"])
        for s in _seiten(p["streifen_seiten"]):
            for xa, xb in ((-aussen, -innen), (innen, aussen)):
                a, b = F(xa, y0, s * (t - 0.02)), F(xb, y1, s * (t + rv))
                lo_ = [min(u, v) for u, v in zip(a, b)]
                hi_ = [max(u, v) for u, v in zip(a, b)]
                koerper(netz, fase_quader_punkte(lo_, hi_, min(fase * 0.3, rv * 0.6)), p["material_streifen"])

    # Leuchte an der Stütze: Gehäuse + Leuchtfläche, je Seite
    anker = {"stoss_links": F(x0, 0.0, 0.0), "stoss_rechts": F(x1, 0.0, 0.0), "krone_mitte": F(0.0, top, 0.0)}
    richtung = {"stoss_links": F(-1, 0, 0), "stoss_rechts": F(1, 0, 0), "krone_mitte": F(0, 1, 0)}
    if p["leuchte"]:
        lw, lh = (float(v) for v in p["leuchte_groesse"])
        yc = float(p["leuchte_hoehe"])
        for s in _seiten(p["leuchte_seiten"]):
            zf = s * (t + sv) if s in st_seiten else s * t
            a, b = F(-lw / 2 - 0.05, yc - lh / 2 - 0.05, zf - s * 0.02), F(lw / 2 + 0.05, yc + lh / 2 + 0.05, zf + s * 0.05)
            lo_ = [min(u, v) for u, v in zip(a, b)]
            hi_ = [max(u, v) for u, v in zip(a, b)]
            koerper(netz, fase_quader_punkte(lo_, hi_, min(fase * 0.3, 0.015)), p["material_gehaeuse"])
            a, b = F(-lw / 2, yc - lh / 2, zf + s * 0.04), F(lw / 2, yc + lh / 2, zf + s * 0.08)
            lo_ = [min(u, v) for u, v in zip(a, b)]
            hi_ = [max(u, v) for u, v in zip(a, b)]
            koerper(netz, fase_quader_punkte(lo_, hi_, 0.0), p["material_leuchte"])
            name = "leuchte_aussen" if s < 0 else "leuchte_innen"
            anker[name] = F(0.0, yc, zf + s * 0.08)
            richtung[name] = F(0, 0, s)

    if ab > 1e-6:
        netz.farben = abnutzung_farben(netz, p, ab, F)
    _material_defs_kuerzen(netz)
    info = {"laenge_m": L, "hoehe_m": round(top + (float(p["zinne_hoehe"]) if nz > 0 else 0.0), 5),
            "hoehe_abdeckung": round(top, 5), "breite_fuss_m": float(p["fuss_breite"]), "fase_m": fase}
    return netz, kol, anker, richtung, info, []


def abnutzung_farben(netz, p, staerke, F):
    """Vertexfarbe je Eckpunkt (Grau 0..1) nur auf Betonflächen: unten dunkler (Spritzwasser), unter der Abdeckung
    leicht dunkler (Laufspuren). Eine Schicht, die die Engine mit der Materialfarbe multipliziert; Stahl, Streifen und
    Leuchte bleiben 1,0."""
    hw = float(p["hoehe_wand"])
    beton = {p[k] for k in ("material_wand", "material_fuss", "material_stuetze", "material_lisenen", "material_zinnen")}
    idx_beton = {i for i, n in enumerate(netz.materialien) if n in beton}
    nur_beton = set(range(len(netz.verts)))
    for idx, m, _ in netz.faces:
        if m not in idx_beton:
            nur_beton.difference_update(idx)
    farben = []
    for i, v in enumerate(netz.verts):
        if i not in nur_beton:          # Stahl, Streifen, Leuchte bleiben unverändert
            farben.append((1.0, 1.0, 1.0))
            continue
        z = v[2]   # Blender-z = Datei-y
        f = 1.0
        f -= staerke * 0.35 * max(0.0, 1.0 - z / 1.8)                 # Spritzwasser am Fuß
        if hw - 0.9 < z <= hw + 1e-6:
            f -= staerke * 0.15 * (1.0 - (hw - z) / 0.9)               # unter der Abdeckung
        f = max(0.4, min(1.0, f)) ** 2.2   # Helligkeit wirkt wie sRGB; COLOR_0 ist linear
        farben.append((f, f, f))
    return farben


BAUER = {"behaelter": baue_behaelter, "mauerfeld": baue_mauerfeld}


# ----------------------------------------------------------------------------
# Blender-Teil: Vertexfarben (Abnutzung) ergänzen und mit exportieren
# ----------------------------------------------------------------------------
def _normalen_ausrichten(obj, netz):
    """Flächen mit gemerkter Soll-Normale (einzelne Abziehbilder) nach dem automatischen Ausrichten nachprüfen und
    falls nötig umdrehen. Die Fläche wird über ihre Eckpunkte gefunden (Reihenfolge wie im Netz)."""
    import bmesh
    import mathutils
    soll = getattr(netz, "normalen_soll", None)
    if not soll:
        return 0
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    bm.normal_update()
    nach_ecken = None
    umdrehen = []
    for i, n in soll.items():
        idx = set(netz.faces[i][0])
        f = bm.faces[i] if i < len(bm.faces) else None
        if f is None or {v.index for v in f.verts} != idx:
            if nach_ecken is None:
                nach_ecken = {frozenset(v.index for v in g.verts): g for g in bm.faces}
            f = nach_ecken.get(frozenset(idx))
        if f is not None and f.normal.dot(mathutils.Vector(n)) < 0:
            umdrehen.append(f)
    if umdrehen:
        bmesh.ops.reverse_faces(bm, faces=umdrehen)
    bm.to_mesh(obj.data)
    bm.free()
    return len(umdrehen)


def _farben_setzen(obj, farben):
    me = obj.data
    attr = me.color_attributes.new("Abnutzung", "FLOAT_COLOR", "POINT")
    for i, c in enumerate(farben[:len(me.vertices)]):
        attr.data[i].color = (c[0], c[1], c[2], 1.0)
    me.color_attributes.active_color = attr
    try:
        me.color_attributes.render_color_index = me.color_attributes.active_color_index
    except Exception:  # noqa: BLE001
        pass


def registrieren(modul) -> None:
    global bs
    bs = modul
    modul.STANDARD.update(STANDARD)
    modul.BAUER.update(BAUER)
    modul.URSPRUNG.update(URSPRUNG)
    for k, v in MATERIALIEN.items():
        modul.MATERIALIEN.setdefault(k, v)
    if not getattr(modul, "_bau_objekte", False):
        vorher = modul.netz_zu_objekt
        export_vorher = modul.exportieren

        def netz_zu_objekt(netz, extras):
            obj = vorher(netz, extras)
            _normalen_ausrichten(obj, netz)
            farben = getattr(netz, "farben", None)
            if farben:
                _farben_setzen(obj, farben)
            return obj

        def exportieren(pfad, oben="+Y"):
            import bpy
            if not any(o.type == "MESH" and o.data.color_attributes for o in bpy.context.scene.objects):
                return export_vorher(pfad, oben)
            bpy.ops.object.select_all(action="DESELECT")
            for o in bpy.context.scene.objects:
                if o.type == "MESH":
                    o.select_set(True)
            kw = dict(filepath=pfad, export_format="GLB", use_selection=True, export_yup=(oben == "+Y"),
                      export_apply=False, export_extras=True)
            eig = bpy.ops.export_scene.gltf.get_rna_type().properties
            if "export_normals" in eig:
                kw["export_normals"] = True
            if "export_vertex_color" in eig:
                kw["export_vertex_color"] = "ACTIVE"
            bpy.ops.export_scene.gltf(**kw)

        modul.netz_zu_objekt = netz_zu_objekt
        modul.exportieren = exportieren
        modul._bau_objekte = True
