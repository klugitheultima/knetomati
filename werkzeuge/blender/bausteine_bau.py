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
        flaechen.append(idx)
    return P, flaechen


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
    for zb in baender:
        z0, z1 = zb - bh / 2, zb + bh / 2
        if z0 <= hs + sh + 0.01 or z1 >= zk0 - 0.01:
            raise ValueError(f"behaelter: Band bei {zb:.2f} m liegt nicht frei am Mantel")
        pr += [(R, z0, mB, True), (R + bt, z0, mB, True), (R + bt, z1, mB, True), (R, z1, mM, True)]
    pr += [(R, zk0, mK, True), (rk, zk0, mK, True), (rk, H, mK, True), (rd, H, mK, True), (rd, zd, mD, True)]
    # Dach
    st = float(p["dach_hoehe"]) if p["dach"] != "flach" else 0.0
    if p["dach"] == "kuppel" and st > 0:
        n = max(1, int(p["dach_ringe"]))
        for i in range(1, n + 1):
            r = rd * (1 - i / (n + 1))
            pr.append((r, zd + st * (1 - (r / rd) ** 2), mD, False))
    pr.append((0.0, zd + st, mD, False))
    return pr, {"r_sockel": rs, "r_kragen": rk, "r_dachrand": rd, "z_dachrand": zd, "z_spitze": zd + st,
                "z_kragen_unten": zk0, "baender": baender}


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


def _radial(netz, phi, z, r0, r1, radius, seiten, material):
    a = (r0 * math.cos(phi), r0 * math.sin(phi), z)
    b = (r1 * math.cos(phi), r1 * math.sin(phi), z)
    netz.zug([a, b], bs.kreis_profil(radius, seiten), material, oben=(0.0, 0.0, 1.0), glatt=True)


def _senkrecht(netz, x, y, z0, z1, radius, seiten, material):
    netz.zug([(x, y, z0), (x, y, z1)], bs.kreis_profil(radius, seiten), material, oben=(1.0, 0.0, 0.0), glatt=True)


def baue_behaelter(p):
    seg = max(8, int(p["segmente"]))
    profil, geo = behaelter_profil(p)
    netz = _netz(p["name"], p)
    drehkoerper(netz, profil, seg)
    R = float(p["radius"])
    hinweise = []
    # Stutzen: Rohr mit Verstärkungsscheibe an der Wand, Flansch am Ende, optional Betonstütze darunter
    for s in p["stutzen"] or []:
        phi = math.radians(float(s.get("winkel", 0.0)))
        z = float(s.get("hoehe", 1.0))
        d = float(s.get("durchmesser", 0.4))
        L = float(s.get("laenge", 1.0))
        r_end = R + L
        _radial(netz, phi, z, R - 0.05, r_end, d / 2, 12, p["material_rohr"])
        _radial(netz, phi, z, R - 0.02, R + 0.04, d / 2 + 0.12, 12, p["material_aufbau"])
        if s.get("flansch", True):
            _radial(netz, phi, z, r_end - 0.06, r_end, d / 2 + 0.09, 12, p["material_aufbau"])
        if s.get("stuetze", True) and z - d / 2 > 0.2:
            rm = r_end - 0.35
            c = (rm * math.cos(phi), rm * math.sin(phi))
            t = (-math.sin(phi), math.cos(phi))
            b2 = d / 2 + 0.05
            pts = []
            for u in (-b2, b2):
                for v in (-0.15, 0.15):
                    for zz in (0.0, z - d / 2 + 0.02):
                        pts.append((c[0] + t[0] * u + math.cos(phi) * v, c[1] + t[1] * u + math.sin(phi) * v, zz))
            koerper(netz, pts, p["material_sockel"])
    for m in p["mannloecher"] or []:
        phi = math.radians(float(m.get("winkel", 0.0)))
        z = float(m.get("hoehe", 1.2))
        d = float(m.get("durchmesser", 0.7))
        _radial(netz, phi, z, R - 0.03, R + 0.06, d / 2 + 0.08, 16, p["material_aufbau"])
        _radial(netz, phi, z, R + 0.05, R + 0.1, d / 2 - 0.02, 16, p["material_aufbau"])
    for a in p["dachaufbauten"] or []:
        phi = math.radians(float(a.get("winkel", 45.0)))
        r = float(a.get("abstand", R * 0.5))
        x, y = r * math.cos(phi), r * math.sin(phi)
        zb = dach_z(geo, p, r)
        art = a.get("art", "luefter")
        if art == "luefter":
            d = float(a.get("durchmesser", 0.8))
            h = float(a.get("hoehe", 0.8))
            _senkrecht(netz, x, y, zb - 0.15, zb + h, d / 2, 12, p["material_aufbau"])
            _senkrecht(netz, x, y, zb + h, zb + h + 0.12, d / 2 * 0.8, 12, p["material_aufbau"])
            _senkrecht(netz, x, y, zb + h + 0.12, zb + h + 0.2, d / 2 * 1.3, 12, p["material_aufbau"])
        elif art == "luke":
            g = float(a.get("groesse", 0.8))
            h = float(a.get("hoehe", 0.15))
            t = (-math.sin(phi), math.cos(phi))
            ra = (math.cos(phi), math.sin(phi))
            z_lo = min(dach_z(geo, p, r - g / 2), dach_z(geo, p, r + g / 2)) - 0.08
            z_hi = max(dach_z(geo, p, r - g / 2), dach_z(geo, p, r + g / 2)) + h
            pts = [(x + t[0] * u + ra[0] * v, y + t[1] * u + ra[1] * v, zz)
                   for u in (-g / 2, g / 2) for v in (-g / 2, g / 2) for zz in (z_lo, z_hi)]
            koerper(netz, pts, p["material_aufbau"])
        else:
            raise ValueError(f"dachaufbauten: unbekannte Art „{art}“ (luefter | luke)")
    _material_defs_kuerzen(netz)
    kol = None
    if p["kollision"]:
        kol = bs.Netz(p["name"] + "-colonly")
        ks = max(8, int(p["kollision_segmente"]))
        einfach = [(0.0, 0.0, None, True), (geo["r_sockel"], 0.0, None, True),
                   (geo["r_sockel"], float(p["sockel_hoehe"]), None, True), (R, float(p["sockel_hoehe"]), None, True),
                   (R, geo["z_kragen_unten"], None, True), (geo["r_kragen"], geo["z_kragen_unten"], None, True),
                   (geo["r_kragen"], float(p["hoehe"]), None, True), (geo["r_dachrand"], float(p["hoehe"]), None, True),
                   (geo["r_dachrand"], geo["z_dachrand"], None, True)]
        if p["dach"] == "kuppel":
            einfach.append((geo["r_dachrand"] * 0.5, dach_z(geo, p, geo["r_dachrand"] * 0.5), None, True))
        einfach.append((0.0, geo["z_spitze"], None, True))
        drehkoerper(kol, einfach, ks)
    anker = {
        "achse_unten": (0.0, 0.0, 0.0),
        "dach_mitte": (0.0, 0.0, geo["z_spitze"]),
        "dachrand_vorne": (0.0, geo["r_dachrand"], geo["z_dachrand"]),
        "sockel_vorne": (0.0, geo["r_sockel"], float(p["sockel_hoehe"])),
    }
    richtung = {"achse_unten": (0.0, 0.0, 1.0), "dach_mitte": (0.0, 0.0, 1.0),
                "dachrand_vorne": (0.0, 1.0, 0.0), "sockel_vorne": (0.0, 1.0, 0.0)}
    info = {"radius_mantel": R, "radius_sockel": round(geo["r_sockel"], 5), "radius_kragen": round(geo["r_kragen"], 5),
            "radius_dachrand": round(geo["r_dachrand"], 5), "hoehe_dachrand": round(geo["z_dachrand"], 5),
            "hoehe_aufkantung": float(p["hoehe"]), "hoehe_spitze": round(geo["z_spitze"], 5),
            "hoehe_kragen_unten": round(geo["z_kragen_unten"], 5), "baender": [round(b, 4) for b in geo["baender"]]}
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
