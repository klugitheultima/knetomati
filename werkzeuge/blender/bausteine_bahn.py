"""Bahn-Bausteine für die Bauteil-Bibliothek: radsatz, drehgestell, mittelpufferkupplung, untergestell.

Gemeinsame Teile für Schienenfahrzeuge, damit alle Wagen einer Reihe gleich auf dem Gleis stehen und gleich kuppeln.
Wird von `bausteine.py` geladen und registriert (`registrieren(bausteine_modul)`). Reiner Rechenteil ohne bpy.
Innen Blender-Koordinaten (Z oben, vorne = +Y); Dateiachsen (Y oben, vorne −Z) gelten für Anker und Info.

Bahn-Vertrag:
- Schienenoberkante (SOK) liegt bei Datei-y = 0. Der Radaufstand liegt bei x = ±`aufstand_x`, dort hat die Lauffläche
  genau den Radius `radius`. Der Spurkranz sitzt innen (zur Gleismitte) und reicht `kranz_hoehe` unter die SOK.
- radsatz: Ursprung = Achsmitte, Drehachse lokal X (Fahrclip dreht um X).
- drehgestell: Ursprung = Drehzapfen auf SOK (Drehachse Y). Die Achsen liegen bei y = `radius`, gleichmäßig um z = 0
  (Anker `achse_1` … `achse_n`, von vorn nach hinten). Rahmen und Radsätze berühren sich nicht (Luft `luft`), damit
  Bewegungsprüfungen echte Abstände messen.
- mittelpufferkupplung: Ursprung = Kupplungspunkt (Berührebene zweier Köpfe, Mitte auf Pufferhöhe); der Kopf liegt
  ganz hinter der Ebene, der Schaft führt `schaft_laenge` weit zurück in den Wagenkasten.
"""
from __future__ import annotations

import math

bs = None   # das Modul bausteine (wird in registrieren gesetzt)

STANDARD = {
    "radsatz": {
        "radius": 0.42,               # Laufkreisradius am Aufstandspunkt
        "aufstand_x": 0.835,          # Radaufstand (Laufkreis) quer, je Seite
        "kranz_hoehe": 0.03,          # Spurkranz über den Laufkreis hinaus (reicht so weit unter die SOK)
        "kranz_breite": 0.028,
        "lauf_breite": 0.13,          # Lauffläche vom Spurkranz nach außen
        "kranz_spiel": 0.045,         # Abstand Aufstand -> Spurkranz-Außenseite (Schienenkopf + Spiel)
        "scheibe_tiefe": 0.05,        # wie weit die Radscheibe außen eingezogen ist
        "nabe_radius": None,          # None = 0,26 × radius (mind. 0,1)
        "achse_radius": 0.075,
        "achse_ueberstand": 0.015,    # Achsschenkel außen über die Radaußenseite hinaus
        "segmente": 12,               # um die Achse (Vielfaches von 4: ein Eckpunkt liegt genau unten)
        "detail": "voll",             # voll | einfach (Fernstufe: 5 Profilpunkte, keine eingezogene Scheibe)
        "markierung": True,           # Ausgleichsgewicht außen auf der Scheibe: Drehung im Bild erkennbar
        "material_lauf": "Steel",
        "material_scheibe": "SteelDark",
        "material_achse": "SteelDark",
        "kollision": False,
        "name": "Radsatz",
    },
    "drehgestell": {
        "achsen": 2,
        "achsabstand": 1.8,
        "radius": 0.42,               # Radradius (Achshöhe über SOK)
        "aufstand_x": 0.835,
        "rad_aussen_x": None,         # Außenseite der Räder; None = wie radsatz (aufstand + lauf_breite - kranz_spiel …)
        "kranz_hoehe": 0.03,
        "luft": 0.02,                 # Abstand Rahmen/Bremsklotz <-> Rad
        "rahmen_x": 1.08,             # Mitte der Seitenwangen
        "rahmen_breite": 0.14,        # Seitenwange quer
        "rahmen_ueberstand": None,    # Wange über die äußeren Achsen hinaus (je Ende); None = Radhülle + 0,13; Minimum: Radhülle in Kopfstückhöhe + Luft
        "oberkante": None,            # Drehpfanne oben (über SOK); None = radius + 0,44 (gerade Achszahl) bzw.
                                      # über der mittleren Radhülle + 0,15 (ungerade: Wiege liegt über dem Rad)
        "pfanne_radius": 0.3,
        "bremsen": True,              # Bremsklötze mit Bremsbalken zwischen den Achsen
        "federn": True,               # Federpakete über den Achslagern
        "federn_je_lager": 2,
        "nieten_abstand": 0.0,        # > 0: Nietreihe auf den Wangen (Abstand in m)
        "segmente": 6,                # Rundteile (Federn, Lagerdeckel)
        "detail": "voll",             # voll | einfach (Fernstufe: Wangen, Wiege, Pfanne, Lager ohne Deckel)
        "material_rahmen": "ArmorTankDark",
        "material_teile": "SteelDark",
        "material_feder": "Steel",
        "kollision": False,
        "name": "Drehgestell",
    },
    "untergestell": {
        "kasten_laenge": 16.0,        # über die Kopfstücke
        "breite": 3.2,                # über die Langträger außen
        "kupplung_z": 8.5,            # Kupplungspunkte bei z = ±kupplung_z (halbe Länge über Kupplung)
        "pufferhoehe": 1.05,          # Mitte Kupplungskopf über SOK
        "boden_oben": 1.2,            # Oberkante Boden (tragende Ebene)
        "boden": True,                # Bodenblech zwischen den Langträgern
        "boden_dicke": 0.04,
        "langtraeger_hoehe": 0.3,
        "langtraeger_breite": 0.2,    # Flanschbreite des I-Profils
        "drehzapfen_z": 5.25,         # Drehzapfen bei z = ±drehzapfen_z
        "drehgestell_oberkante": 0.86,  # Drehpfanne des Drehgestells (der Kasten bleibt `luft` darüber)
        "drehgestell_laenge": 3.0,    # Länge des Drehgestells (für den Fischbauch-Abstand)
        "luft": 0.02,
        "fischbauch": 0.5,            # Unterkante des Mittelträgers zwischen den Drehgestellen; None = kein Fischbauch
        "fischbauch_breite": 0.8,
        "quertraeger": 4,             # Querträger zwischen den Hauptquerträgern
        "kopfstueck_hoehe": 0.4,
        "kupplungen": True,
        "nieten_abstand": 0.0,        # > 0: Nietreihe auf den Langträger-Stegen
        "material_rahmen": "ArmorTankDark",
        "material_boden": "SteelDark",
        "material_teile": "SteelDark",
        "material_kupplung": "Steel",
        "kollision": False,
        "name": "Untergestell",
    },
    "mittelpufferkupplung": {
        "richtung": "vorn",           # vorn: Kopf zeigt nach −Z (Datei) | hinten: nach +Z
        "schaft_laenge": 0.6,         # vom Kupplungspunkt zurück (reicht in den Kasten)
        "kopf_breite": 0.34,
        "kopf_hoehe": 0.3,
        "kopf_laenge": 0.28,
        "klaue": True,                # Klaue auf der rechten Seite, Aussparung links (Gegenstück greift hinein)
        "hebel": True,                # Entkupplungshebel seitlich
        "traeger": True,              # Führungsplatte am Schaftende (Anschluss an die Kopfschwelle)
        "material": "SteelDark",
        "material_kopf": "Steel",
        "kollision": False,
        "name": "Kupplung",
    },
}

URSPRUNG = {
    "radsatz": "Achsmitte; Drehachse lokal X, Radaufstand bei (±aufstand_x, −radius, 0)",
    "drehgestell": "Drehzapfen auf Schienenoberkante (Drehachse Y); Achsen bei y = radius, gleichmäßig um z = 0",
    "mittelpufferkupplung": "Kupplungspunkt (Berührebene der Köpfe) auf Pufferhöhe; Kopf liegt hinter der Ebene",
    "untergestell": "Wagenmitte auf Schienenoberkante (wie der Wagenkasten); Kupplungspunkte bei z = ±kupplung_z",
}


# ----------------------------------------------------------------------------
# radsatz
# ----------------------------------------------------------------------------
def rad_profil(p):
    """Querschnitt eines rechten Rads (x > 0) als (x, r)-Schleife, dazu wichtige Maße.
    Lauffläche flach mit Radius genau `radius` von der Spurkranzwurzel bis kurz vor die Außenkante."""
    R = float(p["radius"])
    xa = float(p["aufstand_x"])
    kh, kb = float(p["kranz_hoehe"]), float(p["kranz_breite"])
    lb = float(p["lauf_breite"])
    spiel = float(p["kranz_spiel"])
    if R < 0.15 or R > 1.5:
        raise ValueError("radsatz.radius: 0,15 bis 1,5 m")
    if not 0.005 <= kh <= 0.08:
        raise ValueError("radsatz.kranz_hoehe: 0,005 bis 0,08 m")
    x_kranz_aussen = xa - spiel             # Spurkranz-Außenseite (zur Lauffläche)
    xi = x_kranz_aussen - kb                # Radinnenseite (Spurkranzrücken)
    xo = x_kranz_aussen + lb                # Radaußenseite
    if not xi < xa < xo:
        raise ValueError("radsatz: Aufstand liegt nicht auf der Lauffläche (kranz_spiel/lauf_breite prüfen)")
    rn = float(p["nabe_radius"]) if p.get("nabe_radius") else max(0.1, 0.26 * R)
    if rn <= float(p["achse_radius"]) or rn > 0.6 * R:
        raise ValueError("radsatz.nabe_radius: größer als achse_radius und höchstens 0,6 × radius")
    st = float(p["scheibe_tiefe"])
    fase = min(0.012, 0.15 * lb)
    xm = xo - st                            # eingezogene Scheibe außen
    kranz = 0.55 * kb
    if p.get("detail", "voll") not in ("voll", "einfach"):
        raise ValueError("radsatz.detail: voll | einfach")
    if p.get("detail", "voll") == "einfach":    # Fernstufe: Spurkranz, Lauffläche, glatte Außenseite
        profil = [(xi, rn), (xi, R + kh), (x_kranz_aussen, R), (xo, R), (xo, rn)]
    else:
        profil = [
            (xi, rn),
            (xi, R + 0.7 * kh),
            (xi + 0.5 * kb, R + kh),            # Spurkranzkuppe
            (x_kranz_aussen + 0.008, R),        # Wurzel: ab hier Laufkreis (flach bis zur Außenkante)
            (xo, R),
            (xo, R - max(0.035, 0.1 * R)),      # Radkranz außen
            (xm, R - max(0.06, 0.16 * R)),      # eingezogene Scheibe
            (xm, rn),
        ]
    masse = {"xi": xi, "xo": xo, "xm": xm, "rn": rn, "R": R, "kh": kh, "x_kranz": x_kranz_aussen}
    return profil, masse


def baue_radsatz(p):
    from bausteine_fahrzeug import drehkoerper, _quader_frei
    seg = int(p["segmente"])
    if seg < 8 or seg % 4:
        raise ValueError("radsatz.segmente: mindestens 8 und durch 4 teilbar (ein Eckpunkt liegt genau unten)")
    profil, m = rad_profil(p)
    R, xi, xo, xm, rn = m["R"], m["xi"], m["xo"], m["xm"], m["rn"]
    ml, ms, ma = p["material_lauf"], p["material_scheibe"], p["material_achse"]
    netz = bs.Netz(p["name"])
    # Lauffläche + Spurkranz (Punkte 1..6) in material_lauf, Rest Scheibe: zwei Drehkörper teilen sich die Kante nicht,
    # deshalb ein Körper je Rad mit Materialwechsel je Fläche
    idx_lauf = None
    for sx in (1.0, -1.0):
        n0 = len(netz.faces)
        pr = [(sx * x, r) for (x, r) in profil]
        drehkoerper(netz, pr, ms, seg, scharf_j=range(len(pr)), glatt=False)
        k = len(pr)
        idx_lauf = netz._mat(ml)
        for fi in range(n0, len(netz.faces)):
            if 1 <= (fi - n0) % k <= (3 if k > 5 else 2):   # Spurkranz und Lauffläche: Lauf-Material
                idx, _m, gl = netz.faces[fi]
                netz.faces[fi] = (idx, idx_lauf, gl)
        if p["markierung"] and xo - xm > 0.01:
            # Ausgleichsgewicht auf der eingezogenen Scheibe (bleibt hinter der Radaußenseite)
            t = math.radians(90.0)
            rad_ = (0.0, math.cos(t), math.sin(t))
            tang = (0.0, -math.sin(t), math.cos(t))
            rm = 0.5 * (rn + R - max(0.06, 0.16 * R))
            dicke = min(0.03, 0.6 * (xo - xm))
            mitte = (sx * (xm + dicke / 2), rm * rad_[1], rm * rad_[2])
            _quader_frei(netz, mitte, ((1.0, 0.0, 0.0), tang, rad_), (dicke / 2, 0.09 * R, 0.07 * R), ma)
    # Welle zwischen den Rädern und Achsschenkel außen
    ra = float(p["achse_radius"])
    xu = xo + float(p["achse_ueberstand"])
    netz.rohr([(-xu, 0.0, 0.0), (xu, 0.0, 0.0)], ra, ma, seiten=8)
    kol = None
    if p["kollision"]:
        kol = bs.Netz(p["name"] + "-colonly")
        kol.rohr([(-xo, 0.0, 0.0), (xo, 0.0, 0.0)], R, None, seiten=12)
    xa = float(p["aufstand_x"])
    anker = {"nabe": (0.0, 0.0, 0.0), "aufstand_r": (xa, 0.0, -R), "aufstand_l": (-xa, 0.0, -R)}
    richtung = {"nabe": (1.0, 0.0, 0.0), "aufstand_r": (0.0, 0.0, -1.0), "aufstand_l": (0.0, 0.0, -1.0)}
    info = {"radius_m": round(R, 5), "aufstand_x_m": round(xa, 5), "rad_innen_x_m": round(xi, 5),
            "rad_aussen_x_m": round(xo, 5), "achse_ende_x_m": round(xu, 5),
            "kranz_unter_sok_m": round(m["kh"], 5), "spurkranz_aussen_x_m": round(m["x_kranz"], 5),
            "abweichung_kreis_m": round(R * (1 - math.cos(math.pi / seg)), 5), "achse": "x",
            "dreiecke": netz.dreiecke()}
    return netz, kol, anker, richtung, info, []


# ----------------------------------------------------------------------------
# drehgestell
# ----------------------------------------------------------------------------
def achs_lagen(achsen, achsabstand):
    """Achslagen längs (Datei-z, von vorn = −z nach hinten), gleichmäßig um 0."""
    n = int(achsen)
    return [(k - (n - 1) / 2) * float(achsabstand) for k in range(n)]


def _prisma_x(netz, x0, x1, umriss_yz, material):
    """Prisma quer (x0..x1) aus einem Umriss in der Y-Z-Ebene (Blender), Kanten hart."""
    r0 = [(x0, y, z) for (y, z) in umriss_yz]
    r1 = [(x1, y, z) for (y, z) in umriss_yz]
    netz.ringe([r0, r1], material, laengs_scharf=True)


def _niete(netz, mitte, normale, groesse, material):
    """Nietkopf als flacher, offener Würfel (10 Dreiecke) auf einer Fläche mit Normale ±X/±Y/±Z (Blender)."""
    from bausteine_fahrzeug import _block_offen
    nx, ny, nz = normale
    if abs(nx) > 0.5:
        a = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (math.copysign(1.0, nx), 0.0, 0.0))
    elif abs(ny) > 0.5:
        a = ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, math.copysign(1.0, ny), 0.0))
    else:
        a = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, math.copysign(1.0, nz)))
    h = groesse * 0.45
    m = bs.v_add(mitte, bs.v_mul(a[2], h / 2 - 0.002))
    _block_offen(netz, m, a, (groesse / 2, groesse / 2, h / 2), material)


def baue_drehgestell(p):
    from bausteine_fahrzeug import drehkoerper
    n = int(p["achsen"])
    if n < 1 or n > 4:
        raise ValueError("drehgestell.achsen: 1 bis 4")
    a = float(p["achsabstand"])
    R = float(p["radius"])
    if n > 1 and a < 2 * R + 0.12:
        raise ValueError("drehgestell.achsabstand: Räder würden sich berühren (mind. 2 × radius + 0,12 m)")
    luft = float(p["luft"])
    # Radmaße wie im radsatz (gleiche Standardwerte), damit Rahmen und Rad zusammenpassen
    rp = dict(STANDARD["radsatz"], radius=R, aufstand_x=float(p["aufstand_x"]), kranz_hoehe=float(p["kranz_hoehe"]))
    _, rm = rad_profil(rp)
    xo = float(p["rad_aussen_x"]) if p.get("rad_aussen_x") else rm["xo"]
    xi = rm["xi"]
    x_achse_ende = xo + STANDARD["radsatz"]["achse_ueberstand"]
    rk = R + float(p["kranz_hoehe"])        # Hüllradius des Rads
    xs, bw = float(p["rahmen_x"]), float(p["rahmen_breite"])
    xw0, xw1 = xs - bw / 2, xs + bw / 2      # Wange innen/außen
    xl0 = x_achse_ende + luft               # Achslager innen
    if xl0 >= xw1 - 0.02:
        raise ValueError("drehgestell.rahmen_x: Wange liegt nicht außerhalb der Achslager")
    ungerade = n % 2 == 1
    wiege_unten_min = R + rk + luft if ungerade else 0.0        # bei ungerader Achszahl läuft ein Rad unter der Wiege
    ok_min = max(R + 0.22, wiege_unten_min + 0.12)
    ok = float(p["oberkante"]) if p.get("oberkante") else max(R + 0.44, wiege_unten_min + 0.15)
    if ok < ok_min - 1e-9:
        raise ValueError(f"drehgestell.oberkante: mindestens {ok_min:.3f} m")
    ys = [-z for z in achs_lagen(n, a)]     # Blender-y (vorne +), Reihenfolge vorn -> hinten
    span = (n - 1) * a
    # Höhen: Achslager, Federn, Wange. Die Wange (mit Obergurt) bleibt unter der Oberkante; bei niedriger
    # Oberkante werden die Federn kürzer (oder entfallen) statt die Wange über die Drehpfanne zu heben.
    lh, ll = 0.15, 0.17                     # Achslager: halbe Höhe / halbe Länge
    lager_oben = R + lh
    gurt = 0.035                            # Obergurt der Wange
    w_oben = min(ok - gurt, lager_oben + 0.16 + 0.24)
    w_unten = min(lager_oben + 0.16, w_oben - 0.1)
    feder_oben = w_unten
    kopf_unten = w_unten + min(0.08, 0.4 * (w_oben - w_unten))
    # Kopfstück hinter der Radhülle: es sitzt über den Federn, dort ist die Radhülle schon schmaler
    # (Kreis mit Radius rk um die Achse in der Höhe des Kopfstücks); die Wange deckt mindestens die Achslager ab
    kopf_dh = max(0.0, kopf_unten - R)       # Kopfstück-Unterkante über der Achse
    huelle_x = math.sqrt(max(0.0, rk * rk - kopf_dh * kopf_dh))
    ue_min = max(ll + 0.02, huelle_x + luft + 0.06)
    ue = float(p["rahmen_ueberstand"]) if p.get("rahmen_ueberstand") else rk + 0.13
    if ue < ue_min - 1e-9:
        raise ValueError(f"drehgestell.rahmen_ueberstand: mindestens {ue_min:.3f} m (Radhülle + Luft + Kopfstück)")
    L2 = span / 2 + ue
    mr, mt, mf = p["material_rahmen"], p["material_teile"], p["material_feder"]
    seg = max(6, int(p["segmente"]))
    if p["detail"] not in ("voll", "einfach"):
        raise ValueError("drehgestell.detail: voll | einfach")
    einfach = p["detail"] == "einfach"
    netz = bs.Netz(p["name"])

    # --- Achslager je Achse und Seite (feste Gehäuse außen neben dem Rad, mit Deckel)
    for y in ys:
        for sx in (1.0, -1.0):
            x0, x1 = sx * xl0, sx * xw1
            netz.quader((min(x0, x1), y - ll, R - lh), (max(x0, x1), y + ll, R + lh), mt)
            # Lagerdeckel (rund) außen an der Wange
            xd0, xd1 = sx * xw1, sx * (xw1 + 0.05)
            if not einfach:
                netz.rohr([(xd0, y, R), (xd1, y, R)], 0.12, mt, seiten=seg)
    # --- Federpakete über den Lagern (entfallen, wenn unter der Wange kein Platz ist)
    if p["federn"] and not einfach and feder_oben - lager_oben >= 0.03:
        for y in ys:
            for sx in (1.0, -1.0):
                for dy in ((-0.08, 0.08) if int(p["federn_je_lager"]) >= 2 else (0.0,)):
                    xm = sx * xs
                    rf = 0.055 if int(p["federn_je_lager"]) >= 2 else 0.075
                    netz.rohr([(xm, y + dy, lager_oben), (xm, y + dy, feder_oben)], rf, mf, seiten=seg)
    # --- Seitenwangen: Kastenträger mit abgeschrägten Enden und Bauch zwischen den Achsen
    bauch = max(R - 0.05, lager_oben - 0.1)  # Bauch zwischen den Achsen (unter der Wange)
    umriss = [(L2, w_unten + 0.06), (L2, w_oben), (-L2, w_oben), (-L2, w_unten + 0.06)]
    # Unterkante von hinten nach vorn: über den Lagern hoch, dazwischen Bauch
    unten = []
    for k, y in enumerate(sorted(ys)):
        unten.append((y - ll - 0.02, w_unten))
        unten.append((y + ll + 0.02, w_unten))
        if k < n - 1:
            yn = sorted(ys)[k + 1]
            mitte_y = (y + yn) / 2
            breit = max(0.05, (yn - y) / 2 - ll - 0.12)
            unten += [(mitte_y - breit, bauch), (mitte_y + breit, bauch)]
    unten = sorted(unten, key=lambda t: t[0])
    umriss = [(-L2, w_unten + 0.06)] + unten + [(L2, w_unten + 0.06), (L2, w_oben), (-L2, w_oben)]
    for sx in (1.0, -1.0):
        _prisma_x(netz, sx * xw0, sx * xw1, umriss if sx > 0 else umriss, mr)
    # Wangen-Obergurt (breiter Flansch, „breite Stahlprofile“)
    for sx in (1.0, -1.0):
        x0, x1 = sx * (xw0 - 0.03), sx * (xw1 + 0.03)
        netz.quader((min(x0, x1), -L2 - 0.02, w_oben), (max(x0, x1), L2 + 0.02, w_oben + gurt), mr)
    # --- Wiege (Querträger) mit Drehpfanne und Gleitstücken
    wb = 0.25
    wiege_unten = max(w_unten + 0.02, wiege_unten_min)
    netz.quader((-xw0, -wb, wiege_unten), (xw0, wb, ok - 0.07), mr)
    drehkoerper_z(netz, 0.0, 0.0, ok - 0.07, ok, float(p["pfanne_radius"]), mt, max(8, seg + 4))
    for sx in (1.0, -1.0):
        netz.quader((sx * 0.68 - 0.09, -0.12, ok - 0.07), (sx * 0.68 + 0.09, 0.12, ok - 0.012), mt)
    # --- Kopfstücke an den Enden
    for sy in (1.0, -1.0):
        y0 = sy * (L2 - 0.06)
        y1 = sy * L2
        netz.quader((-xw0, min(y0, y1), kopf_unten), (xw0, max(y0, y1), w_oben - 0.02), mr)
    # --- Bremsklötze und Bremsbalken zwischen benachbarten Achsen
    if p["bremsen"] and n > 1 and not einfach:
        sy_sorted = sorted(ys)
        for k in range(n - 1):
            y_a, y_b = sy_sorted[k], sy_sorted[k + 1]
            for y_rad, sgn in ((y_a, 1.0), (y_b, -1.0)):
                yk = y_rad + sgn * (rk + luft + 0.03)       # Klotzmitte vor der Lauffläche
                for sx in (1.0, -1.0):
                    xm0, xm1 = sx * (rm["x_kranz"] + 0.02), sx * (xo - 0.01)
                    netz.quader((min(xm0, xm1), yk - 0.03, R - 0.14), (max(xm0, xm1), yk + 0.03, R + 0.14), mt)
                netz.quader((-(rm["x_kranz"] + 0.02), yk - 0.025, R - 0.035), (rm["x_kranz"] + 0.02, yk + 0.025,
                                                                              R + 0.035), mt)
                # Hängeeisen zur Wange (Lasche oben)
                for sx in (1.0, -1.0):
                    netz.quader((min(sx * (xo - 0.01), sx * xw0), yk - 0.02, R + 0.1),
                                (max(sx * (xo - 0.01), sx * xw0), yk + 0.02, R + 0.14), mt)
    # --- Nieten auf den Wangen-Außenseiten
    nieten = 0
    na = float(p["nieten_abstand"])
    if na > 0 and not einfach:
        zr = (w_unten + 0.06 + w_oben) / 2 if n > 1 else w_oben - 0.06
        anz = max(2, int(2 * L2 / na))
        for sx in (1.0, -1.0):
            for k in range(anz):
                y = -L2 + (k + 0.5) * 2 * L2 / anz
                _niete(netz, (sx * xw1, y, zr + 0.06), (sx, 0.0, 0.0), 0.04, mr)
                nieten += 1
    kol = None
    if p["kollision"]:
        kol = bs.Netz(p["name"] + "-colonly")
        kol.quader((-xw1, -L2, R - lh), (xw1, L2, ok), None)
    anker = {"drehzapfen": (0.0, 0.0, ok)}
    richtung = {"drehzapfen": (0.0, 0.0, 1.0)}
    for k, y in enumerate(ys):
        anker[f"achse_{k + 1}"] = (0.0, y, R)
        richtung[f"achse_{k + 1}"] = (1.0, 0.0, 0.0)
    # kleinster Abstand Rahmen <-> Radhülle (konstruktiv): Bremsklotz-Luft und Lager/Wange quer
    frei_quer = min(xl0 - x_achse_ende, xw0 - xo)
    info = {"achsen": n, "achsabstand_m": a, "achs_z_m": [round(-y, 5) for y in ys], "achs_y_m": round(R, 5),
            "oberkante_m": round(ok, 5), "laenge_m": round(2 * L2 + 0.04, 5), "breite_m": round(2 * (xw1 + 0.05), 5),
            "rad_luft_m": round(min(luft, frei_quer), 5), "nieten": nieten, "dreiecke": netz.dreiecke(),
            "wange_oben_m": round(w_oben + gurt, 5)}
    return netz, kol, anker, richtung, info, []


def drehkoerper_z(netz, x, y, z0, z1, r, material, seiten):
    """Senkrechter Zylinder (Blender-Z) – Drehpfanne, Dome, Stutzen."""
    netz.rohr([(x, y, z0), (x, y, z1)], r, material, seiten=seiten)


# ----------------------------------------------------------------------------
# mittelpufferkupplung
# ----------------------------------------------------------------------------
def baue_mittelpufferkupplung(p):
    ri = p["richtung"]
    if ri not in ("vorn", "hinten"):
        raise ValueError("mittelpufferkupplung.richtung: vorn | hinten")
    s = 1.0 if ri == "vorn" else -1.0       # Blender +y = vorn
    kb, kh, kl = float(p["kopf_breite"]), float(p["kopf_hoehe"]), float(p["kopf_laenge"])
    sl = float(p["schaft_laenge"])
    if sl <= kl + 0.05:
        raise ValueError("mittelpufferkupplung.schaft_laenge muss länger als kopf_laenge + 0,05 m sein")
    m, mk = p["material"], p["material_kopf"]
    netz = bs.Netz(p["name"])

    def q(x0, x1, y0, y1, z0, z1, mat):     # y in Kopfrichtung (0 = Kupplungspunkt, negativ = zurück)
        ya, yb = s * y0, s * y1
        netz.quader((x0, min(ya, yb), z0), (x1, max(ya, yb), z1), mat)

    tief = 0.05 if p["klaue"] else 0.0      # Aussparung links (Gegenstück greift mit seiner Klaue hinein)
    # Kopf: rechte Hälfte bis an die Ebene (Klaue), linke Hälfte zurückgesetzt
    q(0.0, kb / 2, -kl, 0.0, -kh / 2, kh / 2, mk)
    q(-kb / 2, 0.0, -kl, -tief, -kh / 2, kh / 2, mk)
    if p["klaue"]:
        # Klauenwulst oben und unten (lesbare Kontur)
        q(kb / 2 - 0.06, kb / 2 + 0.02, -kl * 0.8, -0.02, -kh / 2 + 0.03, kh / 2 - 0.03, mk)
    # Schaft
    q(-0.08, 0.08, -sl, -kl + 0.01, -0.08, 0.08, m)
    if p["traeger"]:
        q(-0.22, 0.22, -sl, -sl + 0.05, -0.2, 0.2, m)
    if p["hebel"]:
        netz.rohr([(-kb / 2 - 0.02, s * (-kl * 0.5), kh / 2 - 0.02), (-kb / 2 - 0.35, s * (-kl * 0.5 - 0.05),
                                                                       kh / 2 + 0.05)], 0.015, m, seiten=4)
    kol = None
    if p["kollision"]:
        kol = bs.Netz(p["name"] + "-colonly")
        kol.quader((-kb / 2, min(0.0, s * -sl), -kh / 2), (kb / 2, max(0.0, s * -sl), kh / 2), None)
    anker = {"kupplungspunkt": (0.0, 0.0, 0.0), "schaft_ende": (0.0, s * -sl, 0.0)}
    richtung = {"kupplungspunkt": (0.0, s, 0.0), "schaft_ende": (0.0, -s, 0.0)}
    info = {"richtung": ri, "kopf_vorderkante": 0.0, "schaft_laenge_m": sl, "dreiecke": netz.dreiecke()}
    return netz, kol, anker, richtung, info, []


# ----------------------------------------------------------------------------
# untergestell
# ----------------------------------------------------------------------------
def i_profil(b, h, steg=None, flansch=None):
    """Querschnitt eines I-Trägers (u quer, v hoch), Mitte (0, 0)."""
    s = steg or max(0.012, 0.12 * b)
    f = flansch or max(0.014, 0.1 * h)
    return [(-b / 2, -h / 2), (b / 2, -h / 2), (b / 2, -h / 2 + f), (s / 2, -h / 2 + f), (s / 2, h / 2 - f),
            (b / 2, h / 2 - f), (b / 2, h / 2), (-b / 2, h / 2), (-b / 2, h / 2 - f), (-s / 2, h / 2 - f),
            (-s / 2, -h / 2 + f), (-b / 2, -h / 2 + f)]


def baue_untergestell(p):
    L = float(p["kasten_laenge"])
    B = float(p["breite"])
    kz = float(p["kupplung_z"])
    ph = float(p["pufferhoehe"])
    bo = float(p["boden_oben"])
    dz = float(p["drehzapfen_z"])
    dgo = float(p["drehgestell_oberkante"])
    luft = float(p["luft"])
    if kz < L / 2 + 0.2:
        raise ValueError("untergestell.kupplung_z: mindestens kasten_laenge/2 + 0,2 m (Kupplungskopf vor dem Kasten)")
    if not 0 < dz < L / 2 - 0.5:
        raise ValueError("untergestell.drehzapfen_z: zwischen 0 und kasten_laenge/2 − 0,5 m")
    lh, lb = float(p["langtraeger_hoehe"]), float(p["langtraeger_breite"])
    lt_unten = bo - lh
    if lt_unten < dgo + luft - 1e-9:
        lt_unten = dgo + luft
        lh = bo - lt_unten
    if lh < 0.12:
        raise ValueError("untergestell: Langträger zu niedrig – boden_oben liegt zu dicht über dem Drehgestell")
    kh = float(p["kopfstueck_hoehe"])
    k_unten = min(bo - kh, ph - 0.2)
    if not k_unten < ph < bo:
        raise ValueError("untergestell.pufferhoehe muss im Bereich der Kopfstücke liegen (unter boden_oben)")
    mr, mb, mt, mk = p["material_rahmen"], p["material_boden"], p["material_teile"], p["material_kupplung"]
    netz = bs.Netz(p["name"])
    L2 = L / 2
    # Langträger (I-Profil) außen
    xl = B / 2 - lb / 2
    prof = i_profil(lb, lh)
    for sx in (1.0, -1.0):
        netz.zug([(sx * xl, -L2 + 0.02, lt_unten + lh / 2), (sx * xl, L2 - 0.02, lt_unten + lh / 2)], prof, mr,
                 oben=(0.0, 0.0, 1.0), laengs_scharf=True)
    # Kopfstücke (Pufferbohlen) mit Kupplungstasche
    for sy in (1.0, -1.0):
        y0, y1 = sy * (L2 - 0.22), sy * L2
        netz.quader((-B / 2, min(y0, y1), k_unten), (B / 2, max(y0, y1), bo), mr)
    # Hauptquerträger über den Drehzapfen mit Drehpfannen-Oberteil
    q_unten = dgo + luft
    for sy in (1.0, -1.0):
        y = sy * dz
        netz.quader((-xl, y - 0.3, max(q_unten + 0.06, lt_unten)), (xl, y + 0.3, bo - 0.01), mr)
        netz.rohr([(0.0, y, q_unten), (0.0, y, max(q_unten + 0.06, lt_unten))], 0.26, mt, seiten=10)
    # Querträger zwischen den Hauptquerträgern
    nq = int(p["quertraeger"])
    for k in range(nq):
        y = -dz + (k + 1) * 2 * dz / (nq + 1)
        netz.quader((-xl, y - 0.06, lt_unten + 0.05), (xl, y + 0.06, bo - 0.01), mt)
    # Fischbauch-Mittelträger zwischen den Drehgestellen
    fb = p.get("fischbauch")
    fb_info = None
    if fb is not None:
        fb = float(fb)
        dg_innen = dz - float(p["drehgestell_laenge"]) / 2
        y_ende = dg_innen - 0.25                 # Abstand zum Drehgestell (Ausschlag im Bogen)
        if y_ende < 1.0:
            raise ValueError("untergestell: kein Platz für den Fischbauch zwischen den Drehgestellen")
        y_flach = max(0.5, y_ende - 0.9)
        oben = lt_unten + 0.02
        if fb > oben - 0.1:
            raise ValueError("untergestell.fischbauch: Unterkante muss unter dem Langträger liegen")
        umriss = [(-y_ende, oben), (-y_flach, fb), (y_flach, fb), (y_ende, oben), (y_ende, bo - 0.02),
                  (-y_ende, bo - 0.02)]
        fbb = float(p["fischbauch_breite"]) / 2
        _prisma_x(netz, -fbb, fbb, umriss, mr)
        # Gurtplatte unten (breiter Flansch)
        netz.quader((-fbb - 0.05, -y_flach, fb - 0.03), (fbb + 0.05, y_flach, fb), mt)
        fb_info = {"unterkante_m": fb, "ende_z_m": round(y_ende, 4)}
    # Bodenblech
    if p["boden"]:
        d = float(p["boden_dicke"])
        netz.quader((-xl + lb / 2 - 0.01, -L2 + 0.2, bo - d), (xl - lb / 2 + 0.01, L2 - 0.2, bo), mb)
    # Nieten auf den Langträgerstegen
    nieten = 0
    na = float(p["nieten_abstand"])
    if na > 0:
        anz = max(2, int(L / na))
        for sx in (1.0, -1.0):
            xn = sx * (xl + max(0.012, 0.12 * lb) / 2)
            for k in range(anz):
                y = -L2 + (k + 0.5) * L / anz
                _niete(netz, (xn, y, lt_unten + lh / 2), (sx, 0.0, 0.0), 0.035, mr)
                nieten += 1
    # Kupplungen
    anker = {"kupplung_vorn": (0.0, kz, ph), "kupplung_hinten": (0.0, -kz, ph),
             "drehzapfen_vorn": (0.0, dz, q_unten), "drehzapfen_hinten": (0.0, -dz, q_unten)}
    richtung = {"kupplung_vorn": (0.0, 1.0, 0.0), "kupplung_hinten": (0.0, -1.0, 0.0),
                "drehzapfen_vorn": (0.0, 0.0, -1.0), "drehzapfen_hinten": (0.0, 0.0, -1.0)}
    if p["kupplungen"]:
        for ri, sy in (("vorn", 1.0), ("hinten", -1.0)):
            kp = dict(STANDARD["mittelpufferkupplung"], richtung=ri, schaft_laenge=kz - L2 + 0.2,
                      material=mt, material_kopf=mk, name="k")
            kn, *_ = baue_mittelpufferkupplung(kp)
            _anhaengen(netz, kn, (0.0, sy * kz, ph))
    kol = None
    if p["kollision"]:
        kol = bs.Netz(p["name"] + "-colonly")
        kol.quader((-B / 2, -L2, lt_unten), (B / 2, L2, bo), None)
    info = {"kasten_laenge_m": L, "kupplung_z_m": kz, "pufferhoehe_m": ph, "boden_oben_m": bo,
            "langtraeger_unten_m": round(lt_unten, 5), "drehgestell_luft_m": round(q_unten - dgo, 5),
            "fischbauch": fb_info, "nieten": nieten, "dreiecke": netz.dreiecke()}
    return netz, kol, anker, richtung, info, []


def _anhaengen(netz, teil, versatz=(0.0, 0.0, 0.0)):
    """Netz `teil` (verschoben) an `netz` anhängen, Materialien nach Namen zusammenführen."""
    basis = len(netz.verts)
    netz.verts.extend(bs.v_add(v, versatz) for v in teil.verts)
    karte = [netz._mat(m) for m in teil.materialien]
    for idx, m, gl in teil.faces:
        netz.faces.append((tuple(basis + i for i in idx), karte[m] if karte else 0, gl))
    for (i, j) in teil.scharf:
        netz.scharf.add((basis + i, basis + j))


BAUER = {
    "radsatz": baue_radsatz,
    "drehgestell": baue_drehgestell,
    "mittelpufferkupplung": baue_mittelpufferkupplung,
    "untergestell": baue_untergestell,
}


def registrieren(modul) -> None:
    global bs
    bs = modul
    import bausteine_fahrzeug
    if bausteine_fahrzeug.bs is None:
        bausteine_fahrzeug.registrieren(modul)
    modul.STANDARD.update(STANDARD)
    modul.BAUER.update(BAUER)
    modul.URSPRUNG.update(URSPRUNG)
