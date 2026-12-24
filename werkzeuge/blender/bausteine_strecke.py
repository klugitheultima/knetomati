"""Strecken-Bausteine: allgemeiner Profilzug und Voreinstellungen (Leitplanke, Betonwand, Bordstein, Reifenstapel,
Fahrbahnband). Wird von bausteine.py über `registrieren(modul)` eingehängt (STANDARD, BAUER, URSPRUNG, Materialien).

profil_zug: ein 2D-Profil (u quer, v hoch, in Metern) wird entlang eines Weges gezogen. u > 0 liegt rechts in
Laufrichtung (von oben gesehen), v > 0 oben. Der Weg ist eine Polylinie, eine Gerade (Länge + Richtung) oder ein
Kreisbogen (Radius + Winkel). Dazu optional Wiederholteile in festem Abstand (Pfosten, Reifen), abgetauchte
Endstücke, Wechsel des Materials je Abschnitt, UV entlang der Länge in ganzzahligen Wiederholungen und eine
Kollisionsform „<Name>-colonly“ (Quader-Zug, optional höher als die Optik).

Rechenteil ohne bpy (Netz als Listen); nur die Umwandlung in ein Blender-Objekt mit UV braucht bpy.
Winkel: 0° = +X, 90° = Datei −Z (vorne), von oben gesehen gegen den Uhrzeigersinn. Positive Bogenwinkel = Linkskurve.
"""
from __future__ import annotations

import math

# Aus bausteine.py übernommen (siehe registrieren); so gibt es nur eine Kopie der Vektorrechnung.
zug_ringe = v_add = v_sub = v_mul = v_norm = v_len = ein = bogen_polylinie = None

MATERIALIEN_STRECKE = {
    "Concrete": ("#a8a6a0", 0.0, 0.9),
    "Zink": ("#a9aeb3", 0.75, 0.45),
    "Warnrot": ("#c8312a", 0.0, 0.7),
    "Weiss": ("#eeece6", 0.0, 0.7),
    "Gummi": ("#1e1e20", 0.0, 0.85),
    "Asphalt": ("#4a4a4c", 0.0, 0.9),
    "Markierung": ("#f2f0e8", 0.0, 0.7),
}

WECHSEL = "@wechsel"      # Platzhalter in profil_materialien: nimmt je Abschnitt das nächste Material von wechsel_materialien

PFAD = {
    "pfad": "gerade",            # gerade | bogen | punkte
    "start": [0.0, 0.0, 0.0],    # gerade/bogen: Anfangspunkt (Dateikoordinaten)
    "richtung": 0.0,             # gerade/bogen: Anfangsrichtung in Grad (0 = +X, 90 = vorne/−Z)
    "laenge": 10.0,              # gerade
    "radius": 20.0,              # bogen (Mittellinie)
    "winkel": 90.0,              # bogen: Bogenwinkel in Grad, positiv = Linkskurve
    "punkte": [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]],   # punkte: Polylinie [[x, y, z], …]
    "rundung": 0.0,              # punkte: Ecken mit diesem Radius ausrunden (0 = scharf)
    "steigung_prozent": 0.0,     # gerade/bogen: Anstieg je Weglänge
}

STANDARD = {
    "profil_zug": dict(PFAD, **{
        "profil": [[-0.1, 0.0], [0.1, 0.0], [0.1, 0.2], [-0.1, 0.2]],   # geschlossenes Polygon [[u, v], …]
        "profil_materialien": None,       # je Profilkante (Punkt j → j+1) ein Material; None = `material`; "@wechsel" möglich
        "material": "Concrete",
        "wechsel_materialien": ["Warnrot", "Weiss"],
        "abschnitt_laenge": 0.0,          # > 0: Weg in ganzzahlig viele gleich lange Abschnitte teilen (Materialwechsel)
        "kachel_laenge": 4.0,             # UV längs: Wiederholungen = max(1, rund(Länge / kachel_laenge)), ganzzahlig
        "uv_quer": "umfang",              # umfang (0..1 um das Profil) | breite (0..1 über die Profilbreite)
        "enden": "keine",                 # keine | anfang | ende | beide: Ende taucht zum Weg hin ab
        "ende_laenge": 0.5,
        "ende_faktor": 0.25,              # Größe des Profils ganz am Ende (Anteil)
        "teile": [],                      # Wiederholteile, siehe TEIL_STANDARD
        "kollision": True,
        "kollision_hoehe": None,          # absolute Höhe v der Kollisionsform; None = Oberkante der Optik
        "kollision_breite": None,         # Breite quer; None = Umfang von Profil und Teilen
        "name": "Profilzug",
    }),
    "leitplanke": dict(PFAD, **{
        "pfosten_abstand": 4.0, "pfosten_einrueckung": 0.3, "pfosten_hoehe": 0.85,
        "pfosten_laenge": 0.14, "pfosten_tiefe": 0.16,
        "enden": "beide", "ende_laenge": 0.8, "ende_faktor": 0.2,
        "material": "Zink", "material_pfosten": "SteelDark",
        "kollision": True, "kollision_hoehe": 1.5, "name": "Leitplanke",
    }),
    "betonwand": dict(PFAD, **{
        "hoehe": 1.0, "breite": 0.6, "warnstreifen": True, "abschnitt_laenge": 1.0,
        "enden": "keine", "ende_laenge": 0.5, "ende_faktor": 0.3,
        "material": "Concrete", "kollision": True, "kollision_hoehe": 1.5, "name": "Betonwand",
    }),
    "bordstein": dict(PFAD, **{
        "typ": "rand",                    # rand (flach, abgeschrägt) | hoch (Hochbord)
        "breite": None, "hoehe": None,    # None = Standard je Typ (rand 0,5 × 0,06 m; hoch 0,15 × 0,15 m)
        "wechsel": None,                  # rot/weiß je Abschnitt; None = bei „rand“ an, bei „hoch“ aus
        "abschnitt_laenge": 2.0,
        "material": "Concrete", "wechsel_materialien": ["Warnrot", "Weiss"],
        "kollision": True, "kollision_hoehe": None, "name": "Bordstein",
    }),
    "reifenstapel": dict(PFAD, **{
        "radius": 0.44, "hoehe_reifen": 0.3, "stapel": 3, "abstand": 0.92, "seiten": 12,
        "loch_radius": 0.2, "fase": 0.03, "weiss_jeder": 6, "quer": 0.0,
        "material": "Gummi", "material_weiss": "Weiss",
        "kollision": True, "kollision_hoehe": 1.5, "name": "Reifenstapel",
    }),
    "fahrbahnband": dict(PFAD, **{
        "breite": 8.0, "dicke": 0.1,
        "randlinien": True, "randlinie_breite": 0.15, "randlinie_abstand": 0.25,
        "mittellinie": False, "mittellinie_breite": 0.12, "versatz": 0.004,
        "kachel_laenge": 16.0,
        "material": "Asphalt", "material_linie": "Markierung",
        "kollision": True, "name": "Fahrbahnband",
    }),
}
# Bei reifenstapel ist `radius` der Reifenradius; der Bogenradius des Wegs heißt dort `bogen_radius`.
STANDARD["reifenstapel"]["bogen_radius"] = 20.0

PFAD_SCHLUESSEL = tuple(PFAD)

TEIL_STANDARD = {
    "quader": {"art": "quader", "laenge": 0.14, "breite": 0.16, "hoehe": 0.85, "u": 0.0, "v0": 0.0,
               "abstand": 4.0, "einrueckung": 0.3, "material": None, "jeder": 0, "material_jeder": None},
    "zylinder": {"art": "zylinder", "radius": 0.44, "hoehe": 0.3, "stapel": 1, "seiten": 12, "loch_radius": 0.0, "fase": 0.0,
                 "u": 0.0, "v0": 0.0, "abstand": 1.0, "einrueckung": 0.0, "material": None, "jeder": 0,
                 "material_jeder": None},
}

URSPRUNG = {
    "profil_zug": "Wegbeginn (bei „punkte“ der erste Punkt, sonst `start`)",
    "leitplanke": "Wegbeginn am Boden; Straße links vom Lauf, Pfosten rechts hinter der Planke",
    "betonwand": "Wegbeginn am Boden, Mitte der Wand",
    "bordstein": "Wegbeginn am Boden, Mitte des Steins",
    "reifenstapel": "Wegbeginn am Boden, Mitte der Reihe (die Reifen beginnen einen Radius dahinter)",
    "fahrbahnband": "Wegbeginn auf der Fahrbahnoberfläche, Mitte der Breite",
}

# ----------------------------------------------------------------------------
# Netz mit UV (Listen); passt zum Netz aus bausteine.py (verts, faces, scharf, materialien)
# ----------------------------------------------------------------------------
class StreckenNetz:
    def __init__(self, name, mit_uv=True):
        self.name = name
        self.verts = []
        self.faces = []          # (indices, material, glatt)
        self.scharf = set()
        self.materialien = []
        self.uv = [] if mit_uv else None   # je Fläche eine Liste (u, v) je Eckpunkt

    def _mat(self, name):
        if name is None:
            return 0
        if name not in self.materialien:
            self.materialien.append(name)
        return self.materialien.index(name)

    def punkt(self, p):
        self.verts.append(tuple(p))
        return len(self.verts) - 1

    def flaeche(self, idx, material, uv=None):
        self.faces.append((tuple(idx), self._mat(material), False))
        if self.uv is not None:
            self.uv.append(list(uv) if uv is not None else self._planar(idx))

    def _planar(self, idx):
        """UV einer Fläche durch Projektion auf die Ebene ihrer dominanten Achse (Meter)."""
        pts = [self.verts[i] for i in idx]
        n = [0.0, 0.0, 0.0]
        for a in range(len(pts)):
            p, q = pts[a], pts[(a + 1) % len(pts)]
            n[0] += (p[1] - q[1]) * (p[2] + q[2])
            n[1] += (p[2] - q[2]) * (p[0] + q[0])
            n[2] += (p[0] - q[0]) * (p[1] + q[1])
        ach = max(range(3), key=lambda i: abs(n[i]))
        i0, i1 = [i for i in range(3) if i != ach]
        return [(p[i0], p[i1]) for p in pts]

    def dreiecke(self):
        return sum(len(f[0]) - 2 for f in self.faces)

    def bbox(self):
        mn = [min(v[i] for v in self.verts) for i in range(3)]
        mx = [max(v[i] for v in self.verts) for i in range(3)]
        return mn, mx

    def ringe(self, ringe, material, geschlossen=False, deckel=True):
        """Gleich lange Ringe zu einem Körper verbinden (UV planar je Fläche), wie Netz.ringe."""
        k = len(ringe[0])
        basis = len(self.verts)
        for r in ringe:
            for v in r:
                self.punkt(v)
        n = len(ringe)
        for i in range(n if geschlossen else n - 1):
            a, b = basis + i * k, basis + ((i + 1) % n) * k
            for j in range(k):
                j2 = (j + 1) % k
                self.flaeche((a + j, a + j2, b + j2, b + j), material)
        if deckel and not geschlossen:
            for ring_i in (0, n - 1):
                idx = [basis + ring_i * k + j for j in range(k)]
                self.flaeche(idx[::-1] if ring_i == 0 else idx, material)


# ----------------------------------------------------------------------------
# Weg
# ----------------------------------------------------------------------------
def _sauber(pts, eps=1e-6):
    aus_ = [tuple(float(c) for c in pts[0])]
    for p in pts[1:]:
        p = tuple(float(c) for c in p)
        if v_len(v_sub(p, aus_[-1])) > eps:
            aus_.append(p)
    return aus_


def pfad_punkte(p, oben, max_grad=7.5):
    """Weg als Blender-Punkte (Z oben) nach den Pfad-Parametern."""
    art = p["pfad"]
    if art == "punkte":
        roh = p["punkte"]
        if not roh or len(roh) < 2:
            raise ValueError("pfad „punkte“ braucht mindestens zwei Punkte.")
        pts = [ein(q, oben) for q in roh]
        if float(p["rundung"]) > 0:
            pts = bogen_polylinie(pts, float(p["rundung"]), grad_je_schritt=max_grad)
        return _sauber(pts)
    start = ein(p["start"], oben)
    phi = math.radians(float(p["richtung"]))
    anstieg = float(p["steigung_prozent"]) / 100.0
    if art == "gerade":
        L = float(p["laenge"])
        if L <= 0:
            raise ValueError("laenge muss größer als 0 sein.")
        pts = [start, (start[0] + L * math.cos(phi), start[1] + L * math.sin(phi), start[2])]
    elif art == "bogen":
        R, w = float(p["radius"]), float(p["winkel"])
        if R <= 0 or abs(w) < 1e-6:
            raise ValueError("bogen braucht radius > 0 und winkel ≠ 0.")
        s = 1.0 if w > 0 else -1.0
        mitte = (start[0] - s * R * math.sin(phi), start[1] + s * R * math.cos(phi))
        th0 = math.atan2(start[1] - mitte[1], start[0] - mitte[0])
        n = max(2, int(math.ceil(abs(w) / max_grad)))
        pts = [(mitte[0] + R * math.cos(th0 + s * math.radians(abs(w)) * k / n),
                mitte[1] + R * math.sin(th0 + s * math.radians(abs(w)) * k / n), start[2]) for k in range(n + 1)]
    else:
        raise ValueError("pfad: gerade | bogen | punkte")
    if art != "punkte" and anstieg:
        acc, neu = 0.0, [pts[0]]
        for i in range(1, len(pts)):
            acc += math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
            neu.append((pts[i][0], pts[i][1], start[2] + acc * anstieg))
        pts = neu
    return _sauber(pts)


def _laengen(pts):
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + v_len(v_sub(pts[i], pts[i - 1])))
    return cum


def _einfuegen(pts, stellen):
    """Zusätzliche Punkte bei Weglängen `stellen` (lineare Zwischenwerte)."""
    cum = _laengen(pts)
    L = cum[-1]
    st = sorted({round(s, 9) for s in stellen if 1e-6 < s < L - 1e-6})
    neu = [pts[0]]
    for i in range(len(pts) - 1):
        for s in st:
            if cum[i] + 1e-6 < s < cum[i + 1] - 1e-6:
                t = (s - cum[i]) / (cum[i + 1] - cum[i])
                neu.append(v_add(pts[i], v_mul(v_sub(pts[i + 1], pts[i]), t)))
        neu.append(pts[i + 1])
    return neu


def _an_stelle(pts, cum, s):
    """Punkt und waagrechte Tangente bei Weglänge s."""
    s = min(max(s, 0.0), cum[-1])
    i = 0
    while i < len(pts) - 2 and cum[i + 1] < s:
        i += 1
    d = v_sub(pts[i + 1], pts[i])
    t = (s - cum[i]) / (cum[i + 1] - cum[i]) if cum[i + 1] > cum[i] else 0.0
    ph = v_norm((d[0], d[1], 0.0))
    return v_add(pts[i], v_mul(d, t)), ph


# ----------------------------------------------------------------------------
# Wiederholteile
# ----------------------------------------------------------------------------
def _teil_pruefen(t):
    art = t.get("art")
    if art not in TEIL_STANDARD:
        raise ValueError("teile.art: quader | zylinder")
    q = dict(TEIL_STANDARD[art])
    unbekannt = [k for k in t if k not in q]
    if unbekannt:
        raise ValueError(f"teile ({art}): unbekannte Parameter {unbekannt}")
    q.update({k: v for k, v in t.items() if v is not None})
    return q


def _stationen(L, abstand, einrueckung):
    if abstand <= 0:
        raise ValueError("teile.abstand muss größer als 0 sein.")
    nutz = L - 2 * einrueckung
    if nutz <= 1e-6:
        return [L / 2]
    n = max(1, int(round(nutz / abstand)))
    return [einrueckung + nutz * k / n for k in range(n + 1)]


def _teile_bauen(netz, teile, pts, cum, standard_material):
    L = cum[-1]
    ext = [None, None, None, None]    # u_min, u_max, v_min, v_max
    anzahl = 0

    def merke(u0, u1, v0, v1):
        neu = (u0, u1, v0, v1)
        for i in range(4):
            if ext[i] is None or (neu[i] < ext[i] if i in (0, 2) else neu[i] > ext[i]):
                ext[i] = neu[i]

    for t0 in teile:
        t = _teil_pruefen(t0)
        stat = _stationen(L, float(t["abstand"]), float(t["einrueckung"]))
        for k, s in enumerate(stat):
            p, T = _an_stelle(pts, cum, s)
            U = (T[1], -T[0], 0.0)
            mat = t["material"] or standard_material
            if t["jeder"] and (k + 1) % int(t["jeder"]) == 0 and t["material_jeder"]:
                mat = t["material_jeder"]
            u, v0 = float(t["u"]), float(t["v0"])
            if t["art"] == "quader":
                l2, b2, h = float(t["laenge"]) / 2, float(t["breite"]) / 2, float(t["hoehe"])
                ringe = []
                for sl in (-l2, l2):
                    ringe.append([v_add(v_add(v_add(p, v_mul(U, u + sb)), v_mul(T, sl)), (0.0, 0.0, v0 + sv))
                                  for sb, sv in ((-b2, 0.0), (b2, 0.0), (b2, h), (-b2, h))])
                netz.ringe(ringe, mat)
                merke(u - b2, u + b2, v0, v0 + h)
            else:
                r, h, n = float(t["radius"]), float(t["hoehe"]), max(3, int(t["seiten"]))
                lr, st = float(t["loch_radius"]), max(1, int(t["stapel"]))
                c = v_add(p, v_mul(U, u))
                for j in range(st):
                    z0 = v0 + j * h
                    if lr > 0:
                        fa = min(float(t["fase"]), (r - lr) / 2, h / 2)
                        if fa > 1e-6:
                            prof = [(lr, z0), (r - fa, z0), (r, z0 + fa), (r, z0 + h - fa), (r - fa, z0 + h), (lr, z0 + h)]
                        else:
                            prof = [(lr, z0), (r, z0), (r, z0 + h), (lr, z0 + h)]
                        ringe = [[(c[0] + rr * math.cos(2 * math.pi * a / n), c[1] + rr * math.sin(2 * math.pi * a / n),
                                   c[2] + zz) for rr, zz in prof] for a in range(n)]
                        netz.ringe(ringe, mat, geschlossen=True)
                    else:
                        ringe = [[(c[0] + r * math.cos(2 * math.pi * a / n), c[1] + r * math.sin(2 * math.pi * a / n),
                                   c[2] + zz) for a in range(n)] for zz in (z0, z0 + h)]
                        netz.ringe(ringe, mat)
                merke(u - r, u + r, v0, v0 + st * h)
            anzahl += 1
    return anzahl, ext


# ----------------------------------------------------------------------------
# Allgemeiner Profilzug
# ----------------------------------------------------------------------------
def baue_profil_zug(p):
    oben = p["_oben"]
    name = p["name"]
    profil = [(float(a), float(b)) for a, b in (p["profil"] or [])]
    if profil and len(profil) < 3:
        raise ValueError("profil braucht mindestens 3 Punkte (geschlossenes Polygon).")
    if p["uv_quer"] not in ("umfang", "breite"):
        raise ValueError("uv_quer: umfang | breite")
    if p["enden"] not in ("keine", "anfang", "ende", "beide"):
        raise ValueError("enden: keine | anfang | ende | beide")
    teile = p["teile"] or []
    if not profil and not teile:
        raise ValueError("profil_zug braucht ein Profil oder Wiederholteile.")
    pts = pfad_punkte(p, oben, 7.5)
    L0 = _laengen(pts)[-1]
    # Haltepunkte: Abschnittsgrenzen und Endstücke
    nsec = max(1, int(round(L0 / float(p["abschnitt_laenge"])))) if float(p["abschnitt_laenge"]) > 0 else 1
    sec_len = L0 / nsec
    halte = [sec_len * k for k in range(1, nsec)]
    el = float(p["ende_laenge"])
    if p["enden"] != "keine":
        if el <= 0 or L0 < 2 * el:
            raise ValueError("ende_laenge muss > 0 sein und der Weg mindestens doppelt so lang.")
        if p["enden"] in ("anfang", "beide"):
            halte.append(el)
        if p["enden"] in ("ende", "beide"):
            halte.append(L0 - el)
    pts = _einfuegen(pts, halte)
    cum = _laengen(pts)
    L = cum[-1]
    n_rep = max(1, int(round(L / float(p["kachel_laenge"]))))
    netz = StreckenNetz(name)
    wechsel = list(p["wechsel_materialien"] or [p["material"]])
    kmat = p["profil_materialien"]
    if kmat is not None and len(kmat) != len(profil):
        raise ValueError("profil_materialien braucht einen Eintrag je Profilpunkt (Kante j → j+1).")
    ext_u = [min(u for u, _ in profil), max(u for u, _ in profil)] if profil else [None, None]
    ext_v = [min(v for _, v in profil), max(v for _, v in profil)] if profil else [None, None]
    wiederholungen_v = n_rep
    if profil:
        netz._mat(p["material"])
        for m in (kmat or []):
            if m == WECHSEL:
                for w in wechsel:
                    netz._mat(w)
            elif m:
                netz._mat(m)
        ringe = zug_ringe(pts, profil, oben=(0.0, 0.0, 1.0))
        if len(ringe) != len(pts):
            raise ValueError("Weg enthält zu nahe Punkte.")

        def faktor(s):
            f = 1.0
            if p["enden"] in ("anfang", "beide") and s < el:
                f = min(f, float(p["ende_faktor"]) + (1 - float(p["ende_faktor"])) * s / el)
            if p["enden"] in ("ende", "beide") and L - s < el:
                f = min(f, float(p["ende_faktor"]) + (1 - float(p["ende_faktor"])) * (L - s) / el)
            return f

        for i, r in enumerate(ringe):
            f = faktor(cum[i])
            if abs(f - 1.0) > 1e-9:
                ringe[i] = [v_add(pts[i], v_mul(v_sub(x, pts[i]), f)) for x in r]
        k = len(profil)
        umfang = [0.0]
        for j in range(k):
            a, b = profil[j], profil[(j + 1) % k]
            umfang.append(umfang[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        du = max(ext_u[1] - ext_u[0], 1e-9)
        if p["uv_quer"] == "umfang":
            qu = [umfang[j] / umfang[-1] for j in range(k + 1)]
        else:
            qu = [(profil[j % k][0] - ext_u[0]) / du for j in range(k + 1)]
        basis = len(netz.verts)
        for r in ringe:
            for x in r:
                netz.punkt(x)
        for i in range(len(pts) - 1):
            sec = min(nsec - 1, int(((cum[i] + cum[i + 1]) / 2) / sec_len))
            v0, v1 = cum[i] / L * n_rep, cum[i + 1] / L * n_rep
            a, b = basis + i * k, basis + (i + 1) * k
            for j in range(k):
                j2 = (j + 1) % k
                m = kmat[j] if kmat else None
                if m == WECHSEL:
                    m = wechsel[sec % len(wechsel)]
                m = m or p["material"]
                netz.flaeche((a + j, a + j2, b + j2, b + j), m,
                             [(qu[j], v0), (qu[j + 1], v0), (qu[j + 1], v1), (qu[j], v1)])
        dv = max(ext_v[1] - ext_v[0], 1e-9)
        cap_uv = [((u - ext_u[0]) / du, (v - ext_v[0]) / dv) for u, v in profil]
        netz.flaeche([basis + j for j in reversed(range(k))], p["material"], cap_uv[::-1])
        e = basis + (len(pts) - 1) * k
        netz.flaeche([e + j for j in range(k)], p["material"], cap_uv)
    n_teile, ext_t = _teile_bauen(netz, teile, pts, cum, p["material"])
    if n_teile:
        for lst, (i0, i1) in ((ext_u, (0, 1)), (ext_v, (2, 3))):
            if lst[0] is None or ext_t[i0] < lst[0]:
                lst[0] = ext_t[i0]
            if lst[1] is None or ext_t[i1] > lst[1]:
                lst[1] = ext_t[i1]
    # Kollision: ein Quader-Zug (Weg etwas gröber getaktet)
    kol = None
    if p["kollision"]:
        kp = pfad_punkte(p, oben, 15.0)
        u0, u1 = ext_u
        if p["kollision_breite"] is not None:
            mi = (u0 + u1) / 2
            u0, u1 = mi - float(p["kollision_breite"]) / 2, mi + float(p["kollision_breite"]) / 2
        v0 = ext_v[0]
        v1 = float(p["kollision_hoehe"]) if p["kollision_hoehe"] is not None else ext_v[1]
        if v1 <= v0:
            raise ValueError("kollision_hoehe liegt unter der Unterkante der Form.")
        kol = StreckenNetz(name + "-colonly", mit_uv=False)
        kol.ringe(zug_ringe(kp, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], oben=(0.0, 0.0, 1.0)), None)
    mitte, tm = _an_stelle(pts, cum, L / 2)
    d0, d1 = v_norm(v_sub(pts[1], pts[0])), v_norm(v_sub(pts[-1], pts[-2]))
    anker = {"anfang": pts[0], "mitte": mitte, "ende": pts[-1]}
    richtung = {"anfang": v_mul(d0, -1.0), "mitte": tm, "ende": d1}
    info = {"laenge_m": round(L, 4), "abschnitte": nsec, "uv_wiederholungen": wiederholungen_v,
            "wiederholteile": n_teile,
            "profil_u_m": [round(ext_u[0], 4), round(ext_u[1], 4)],
            "optik_hoehe_m": round(ext_v[1], 4),
            "kollision_hoehe_m": round(v1, 4) if kol else None}
    return netz, kol, anker, richtung, info, []


# ----------------------------------------------------------------------------
# Voreinstellungen
# ----------------------------------------------------------------------------
def _pfad_teil(p):
    return {k: p[k] for k in PFAD_SCHLUESSEL if k in p}


def _voll(p, **extra):
    q = dict(STANDARD["profil_zug"])
    q.update(_pfad_teil(p))
    q.update({"_oben": p["_oben"], "name": p["name"], "kollision": p["kollision"],
              "kollision_hoehe": p.get("kollision_hoehe")})
    q.update(extra)
    return q


W_PROFIL = [(-0.12, 0.42), (-0.2, 0.5), (-0.12, 0.6), (-0.2, 0.7), (-0.12, 0.78), (-0.04, 0.78), (-0.04, 0.42)]


def baue_leitplanke(p):
    teile = [{"art": "quader", "laenge": p["pfosten_laenge"], "breite": p["pfosten_tiefe"],
              "hoehe": p["pfosten_hoehe"], "u": -0.04 + p["pfosten_tiefe"] / 2, "v0": 0.0,
              "abstand": p["pfosten_abstand"], "einrueckung": p["pfosten_einrueckung"],
              "material": p["material_pfosten"]}]
    return baue_profil_zug(_voll(p, profil=[list(x) for x in W_PROFIL], material=p["material"], teile=teile,
                                 enden=p["enden"], ende_laenge=p["ende_laenge"], ende_faktor=p["ende_faktor"],
                                 kachel_laenge=4.0))


# New-Jersey-Profil; zwischen v 0,82 und 0,98 liegt der Warnstreifen (Kanten bis zum Streifen siehe unten)
def _jersey(hoehe, breite):
    def seite(v):
        return 0.12 - 0.03 * (v - 0.3) / 0.7
    pr = [(-0.3, 0.0), (-0.3, 0.1), (-0.12, 0.3), (-seite(0.82), 0.82), (-seite(0.98), 0.98), (-0.09, 1.0),
          (0.09, 1.0), (seite(0.98), 0.98), (seite(0.82), 0.82), (0.12, 0.3), (0.3, 0.1), (0.3, 0.0)]
    return [(u * breite / 0.6, v * hoehe) for u, v in pr]


def baue_betonwand(p):
    pr = _jersey(float(p["hoehe"]), float(p["breite"]))
    k = len(pr)
    mats = [None] * k
    if p["warnstreifen"]:
        # Kanten j → j+1: (3→4) links, (7→8) rechts liegen im Streifen; Oberseite 5→6 ebenfalls rot/weiß
        for j in (3, 5, 7):
            mats[j] = WECHSEL
    return baue_profil_zug(_voll(p, profil=[list(x) for x in pr], profil_materialien=mats if p["warnstreifen"] else None,
                                 material=p["material"], abschnitt_laenge=p["abschnitt_laenge"] if p["warnstreifen"] else 0.0,
                                 wechsel_materialien=["Warnrot", "Weiss"], enden=p["enden"],
                                 ende_laenge=p["ende_laenge"], ende_faktor=p["ende_faktor"]))


def baue_bordstein(p):
    typ = p["typ"]
    if typ == "rand":
        b = float(p["breite"] or 0.5)
        h = float(p["hoehe"] or 0.06)
        fase = min(0.1, b / 4)
        pr = [(-b / 2, 0.0), (-b / 2 + fase, h), (b / 2 - fase, h), (b / 2, 0.0)]
    elif typ == "hoch":
        b = float(p["breite"] or 0.15)
        h = float(p["hoehe"] or 0.15)
        f = min(0.03, b / 4, h / 4)
        pr = [(-b / 2, 0.0), (-b / 2, h - f), (-b / 2 + f, h), (b / 2, h), (b / 2, 0.0)]
    else:
        raise ValueError("bordstein.typ: rand | hoch")
    wechsel = p["wechsel"] if p["wechsel"] is not None else (typ == "rand")
    return baue_profil_zug(_voll(p, profil=[list(x) for x in pr],
                                 profil_materialien=[WECHSEL] * len(pr) if wechsel else None,
                                 material=p["material"], wechsel_materialien=p["wechsel_materialien"],
                                 abschnitt_laenge=p["abschnitt_laenge"] if wechsel else 0.0, kachel_laenge=2.0))


def baue_reifenstapel(p):
    r = float(p["radius"])
    teile = [{"art": "zylinder", "radius": r, "hoehe": p["hoehe_reifen"], "stapel": p["stapel"],
              "seiten": p["seiten"], "loch_radius": p["loch_radius"], "fase": p["fase"], "u": p["quer"], "v0": 0.0,
              "abstand": p["abstand"], "einrueckung": r, "material": p["material"],
              "jeder": p["weiss_jeder"], "material_jeder": p["material_weiss"]}]
    q = _voll(p, profil=[], teile=teile)
    q["radius"] = p["bogen_radius"]        # Bogen-Radius des Wegs, nicht der Reifen
    return baue_profil_zug(q)


def baue_fahrbahnband(p):
    w, d, vz = float(p["breite"]), float(p["dicke"]), float(p["versatz"])
    if w <= 0 or d <= 0:
        raise ValueError("breite und dicke müssen größer als 0 sein.")
    linien = []     # (u von, u bis)
    if p["randlinien"]:
        a, lb = float(p["randlinie_abstand"]), float(p["randlinie_breite"])
        if 2 * (a + lb) >= w:
            raise ValueError("Randlinien passen nicht in die Breite.")
        linien += [(-w / 2 + a, -w / 2 + a + lb), (w / 2 - a - lb, w / 2 - a)]
    if p["mittellinie"]:
        mb = float(p["mittellinie_breite"])
        linien.append((-mb / 2, mb / 2))
    linien.sort()
    # Profil im Uhrzeigersinn von unten links: Boden, rechte Seite, Oberseite von rechts nach links
    pr = [(-w / 2, -d), (w / 2, -d)]
    pr.append((w / 2, 0.0))
    for (u0, u1) in reversed(linien):
        pr += [(u1, 0.0), (u1, vz), (u0, vz), (u0, 0.0)]
    pr.append((-w / 2, 0.0))
    # Kantenmaterial: Kante j von Punkt j nach j+1 (zyklisch)
    k = len(pr)
    km = []
    for j in range(k):
        a, b = pr[j], pr[(j + 1) % k]
        km.append(p["material_linie"] if (a[1] > 0 or b[1] > 0) else p["material"])
    return baue_profil_zug(_voll(p, profil=[list(x) for x in pr], profil_materialien=km, material=p["material"],
                                 uv_quer="breite", kachel_laenge=p["kachel_laenge"],
                                 kollision_hoehe=p.get("kollision_hoehe") if p.get("kollision_hoehe") is not None else 0.0))


BAUER_STRECKE = {
    "profil_zug": baue_profil_zug,
    "leitplanke": baue_leitplanke,
    "betonwand": baue_betonwand,
    "bordstein": baue_bordstein,
    "reifenstapel": baue_reifenstapel,
    "fahrbahnband": baue_fahrbahnband,
}


# ----------------------------------------------------------------------------
# Blender-Teil: Objekt mit UV
# ----------------------------------------------------------------------------
def netz_zu_objekt_uv(netz, extras, mod):
    import bmesh
    import bpy
    me = bpy.data.meshes.new(netz.name)
    bm = bmesh.new()
    bv = [bm.verts.new(v) for v in netz.verts]
    uvl = bm.loops.layers.uv.new("UVMap")
    paare = []
    for (idx, mat, glatt), uv in zip(netz.faces, netz.uv):
        try:
            f = bm.faces.new([bv[i] for i in idx])
        except ValueError:
            continue
        f.material_index = mat
        f.smooth = glatt
        paare.append((f, {bv[i]: uv[n] for n, i in enumerate(idx)}))
    for f, m in paare:
        for lo in f.loops:
            lo[uvl].uv = m[lo.vert]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    for name in netz.materialien:
        me.materials.append(mod._material(name))
    o = bpy.data.objects.new(netz.name, me)
    bpy.context.scene.collection.objects.link(o)
    o["knetomati"] = mod._json_sauber(extras)
    return o


def registrieren(mod):
    """In bausteine.py einhängen: Vektorrechnung übernehmen, Standardwerte, Bauer, Ursprung, Materialien, UV-Objekt."""
    g = globals()
    for n in ("zug_ringe", "v_add", "v_sub", "v_mul", "v_norm", "v_len", "ein", "bogen_polylinie"):
        g[n] = getattr(mod, n)
    mod.STANDARD.update(STANDARD)
    mod.BAUER.update(BAUER_STRECKE)
    mod.URSPRUNG.update(URSPRUNG)
    for k, v in MATERIALIEN_STRECKE.items():
        mod.MATERIALIEN.setdefault(k, v)
    if not getattr(mod, "_strecke_uv", False):
        orig = mod.netz_zu_objekt

        def netz_zu_objekt(netz, extras):
            if getattr(netz, "uv", None) is not None:
                return netz_zu_objekt_uv(netz, extras, mod)
            return orig(netz, extras)

        mod.netz_zu_objekt = netz_zu_objekt
        mod._strecke_uv = True
