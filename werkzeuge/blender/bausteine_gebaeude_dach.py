"""Gebäude-Baukasten, Ergänzung „gewachsenes Dach und Klappläden“ (wird von ``bausteine_gebaeude`` aufgerufen).

Alles hier ist optional und nur aktiv, wenn der Plan es verlangt (ältere Pläne bauen unverändert):

- ``dach.organisch`` (True oder {durchhang_first, durchhang_flaeche, traufe_haengt, unruhe}): Dachfläche hängt leicht
  durch (First nicht mathematisch gerade, Fläche zwischen First und Traufe gemuldet, Überstand an der Traufe leicht
  abgesackt) plus weiche Unruhe. Wirkt über ``DachForm.unterseite`` – Wandkronen, Deckung, Rinne und First folgen.
- ``dach.sparren`` (True oder {abstand, breite, hoehe, pfetten}): offene Traufe mit sichtbaren Sparrenköpfen und
  Pfettenköpfe unter dem Ortgang (Holz).
- ``dach.firstziegel`` (bool, nur Deckung ziegel): Firstreihe aus halbrunden Firstziegeln statt Firstblech.
- ``dach.schornstein`` ({x, z, breite, tiefe, ueber_first}): gemauerter Schornstein mit Abdeckplatte und Verwahrung.
- ``dach.lose_ziegel`` (Anzahl) und ``dach.flicken`` (Anzahl): verrutschte Einzelziegel, Blechflicken.
- ``dach.textur`` (True oder {groesse, material}): eigene Dachtextur (Ziegelreihen mit Versatz, Farbstreuung,
  ersetzte/fehlende/gebrochene Ziegel, Moos, Flechten, Schmutzfahnen; Firstziegel- und Mauerwerksfeld für den
  Schornstein). Material ``<name>_Dach`` (eindeutig, Faktor 1, Alterung im Bild).
- Rinne mit ``organisch``: offene Halbrundrinne mit Wulst, Rinnenhaltern und Böden, folgt dem Durchhang.
- Klappläden (Plan ``laeden_gelenk: true``, nur mit ``scheiben: klar``): je Fenster und Seite ein Knoten
  ``Window_<nn>/Laden_L`` / ``Laden_R`` (L/R von außen gesehen), Drehpunkt am Scharnier (Kloben vor der Wand),
  Brettladen mit Querleisten, Strebe und Langbändern. ``extras.knetomati.winkel`` = {zu, halb, offen} in Grad um die
  lokale Y-Achse relativ zur geschlossenen Lage, ``stellung`` = aktuelle Stellung, ``beweglich`` wie bei Türblättern.

Reiner Rechenteil (numpy), kein bpy.
"""
from __future__ import annotations

import math

import numpy as np

STANDARD_ORGANISCH = {"durchhang_first": 0.06, "durchhang_flaeche": 0.03, "traufe_haengt": 0.025, "unruhe": 0.01}
STANDARD_SPARREN = {"abstand": 0.85, "breite": 0.08, "hoehe": 0.14, "pfetten": True}
STANDARD_SCHORNSTEIN = {"x": 0.0, "z": 0.0, "breite": 0.5, "tiefe": 0.5, "ueber_first": 0.6}
LADEN_WINKEL = {"zu": 0.0, "halb": 85.0, "offen": 172.0}
# Dachtextur: Lage der Felder (Anteile der Bildhöhe): zwei Dachflächen, darunter Mauerwerk (links) und Firstziegel
TEX_SEITE = 0.43           # Höhe je Dachfläche (zwei Flächen = 0,86)
TEX_UNTEN = 0.86           # ab hier: Mauerwerk (u 0..0,5) und Firstziegel (u 0,5..1)
ZIEGEL_BREITE = 0.21       # Deckbreite eines Falzziegels (m)
FIRST_STUECK = 0.42        # Länge eines Firstziegels (m)


def _lin(h):
    h = h.lstrip("#")
    c = np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def plan_organisch(d):
    o = d.get("organisch")
    if not o:
        return None
    out = dict(STANDARD_ORGANISCH)
    if isinstance(o, dict):
        unbekannt = set(o) - set(STANDARD_ORGANISCH)
        if unbekannt:
            raise ValueError(f"dach.organisch: unbekannter Parameter: {', '.join(sorted(unbekannt))}")
        out.update(o)
    return out


def plan_teil(wert, standard, name):
    if not wert:
        return None
    out = dict(standard)
    if isinstance(wert, dict):
        unbekannt = set(wert) - set(standard)
        if unbekannt:
            raise ValueError(f"dach.{name}: unbekannter Parameter: {', '.join(sorted(unbekannt))}")
        out.update(wert)
    return out


# ----------------------------------------------------------------------------------------------------------------------
# Durchhang (über DachForm.unterseite)
# ----------------------------------------------------------------------------------------------------------------------
class Durchhang:
    """Abweichung der Dachunterseite (m, negativ = tiefer) über (a entlang First, b quer)."""

    def __init__(self, org, a_lo, a_hi, bm, B, ue, form, seed):
        self.o, self.a_lo, self.a_hi, self.bm, self.B, self.ue, self.form = org, a_lo, a_hi, bm, B, ue, form
        rng = np.random.default_rng(int(seed) * 977 + 5)
        self.wellen = [(rng.uniform(0.5, 1.4), rng.uniform(0.5, 1.4), rng.uniform(0, 2 * math.pi),
                        rng.uniform(0, 2 * math.pi), rng.uniform(0.6, 1.0)) for _ in range(4)]

    def __call__(self, a, b):
        o = self.o
        ta = min(max((a - self.a_lo) / max(self.a_hi - self.a_lo, 1e-9), 0.0), 1.0)
        s = math.sin(math.pi * ta)
        if self.form == "sattel":
            db = abs(b - self.bm)
            tb = min(db / max(self.B, 1e-9), 1.0)
            ueber = max(db - self.B, 0.0) / max(self.ue, 1e-9) if self.ue > 0 else 0.0
        else:
            tb, ueber = 0.5, 0.0
        d = -o["durchhang_first"] * s * (1.0 - 0.45 * tb)
        d -= o["durchhang_flaeche"] * math.sin(math.pi * tb) * (0.35 + 0.65 * s)
        d -= o["traufe_haengt"] * ueber ** 2
        n = 0.0
        for fa, fb, pa, pb, g in self.wellen:
            n += g * math.sin(fa * a + pa) * math.sin(fb * b + pb)
        d += o["unruhe"] * n / 2.2 * (0.3 + 0.7 * s)
        return d


# ----------------------------------------------------------------------------------------------------------------------
# Dachtextur
# ----------------------------------------------------------------------------------------------------------------------
def _rs(K, x, y, freq, seed, okt=3):
    p = np.c_[x.ravel() * freq[0], y.ravel() * freq[1], np.zeros(x.size)]
    s, a, n = 0.0, 1.0, 0.0
    for k in range(okt):
        s = s + a * K.wertrauschen(p * (2.0 ** k) + 17.3 * k, seed + 31 * k)
        n += a
        a *= 0.5
    return (s / n).reshape(x.shape)


def _sst(a, b, x):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _mix(c, ziel, t):
    t = np.asarray(t, float)[..., None]
    return c * (1 - t) + np.asarray(ziel, float) * t


def textur_seite(K, W, H, breite, laenge, reihen, seed, stufe, moos=1.0, kaputt=None):
    """Eine Dachfläche (W × H Pixel, Zeile 0 = First). breite = Länge entlang des Firsts (m), laenge = Abstand
    First → Traufkante (waagerecht, m), reihen = Anzahl Ziegelreihen (gleich breit in b). ``kaputt``: Liste
    (reihe, spalte, art) mit art fehlt | gebrochen | ersetzt | grau. Rückgabe lineares RGB (H, W, 3)."""
    u = (np.arange(W) + 0.5) / W * breite
    v = (np.arange(H) + 0.5) / H * laenge
    A, D = np.meshgrid(u, v)
    reihe = laenge / reihen
    k = np.floor(D / reihe).astype(np.int64)
    fy = D / reihe - k                                     # 0 = Kopf (unter der Reihe darüber), 1 = Fuß
    # leichter, unregelmäßiger Versatz je Reihe; Spalten leicht schwankend breit
    off = K.hash01(k, np.zeros_like(k), np.zeros_like(k), seed + 3) * 0.09 + (k % 2) * 0.035
    ax = A + off
    col = np.floor(ax / ZIEGEL_BREITE).astype(np.int64)
    fx = ax / ZIEGEL_BREITE - col
    h1 = K.hash01(k, col, np.zeros_like(k), seed + 11)
    h2 = K.hash01(k, col, np.ones_like(k), seed + 12)
    h3 = K.hash01(k + 5, col - 2, np.zeros_like(k), seed + 13)
    # Grundfarbe je Ziegel: Ton gebrannt, von orange-rot bis braun
    pal = np.array([_lin("#8c3d27"), _lin("#7a3523"), _lin("#6b3425"), _lin("#984a2e"), _lin("#5e2f22"),
                    _lin("#7d4a35")])
    i0 = np.minimum((h1 * len(pal)).astype(int), len(pal) - 1)
    c = pal[i0] * (0.9 + 0.17 * h2)[..., None]
    c = _mix(c, np.mean(pal, 0), 0.3)                       # Streuung gedämpft (kein Schachbrett)
    ers = h3 > 0.955                                        # ersetzte, neuere Ziegel (heller)
    c[ers] = _lin("#c06a43") * (0.9 + 0.2 * h2[ers])[..., None]
    grau = (h3 < 0.008)                                     # einzelne graue Betonziegel als Ersatz
    c[grau] = _lin("#6f6c66") * (0.9 + 0.2 * h2[grau])[..., None]
    # großflächige Farbschwankung (Brand, Sonne)
    gross = _rs(K, A, D, (0.45, 0.45), seed + 21)
    c *= (0.82 + 0.36 * gross)[..., None]
    # Falzziegel-Profil: Welle quer, Falzrand rechts, Kopf liegt im Schatten der Reihe darüber (leicht)
    welle = 0.5 + 0.5 * np.cos(2 * math.pi * (fx - 0.32))
    c *= (0.8 + 0.3 * welle ** 0.8)[..., None]
    falz = _sst(0.86, 0.9, fx) * (1 - _sst(0.93, 0.97, fx))
    c *= (1 - 0.25 * falz)[..., None]
    fuge = np.minimum(fx, 1 - fx) * ZIEGEL_BREITE
    c *= (0.35 + 0.65 * _sst(0.0, 0.006, fuge))[..., None]
    c *= (0.72 + 0.28 * _sst(0.0, 0.14, fy))[..., None]     # Überdeckung oben
    fuss = _sst(0.93, 0.99, fy)
    c *= (1 - 0.35 * fuss)[..., None]                       # Fußkante (abgerundet, Schmutzrand)
    # Schmutzfahnen in Gefällerichtung, unten mehr
    fahne = _rs(K, A, D, (7.0, 0.35), seed + 31, 2)
    c *= (1 - 0.32 * _sst(0.5, 0.8, fahne) * (0.4 + 0.6 * D / laenge))[..., None]
    # Moos: in den Fugen und an den Fußkanten, zur Traufe hin und fleckig mehr
    mn = _rs(K, A, D, (1.1, 1.1), seed + 41)
    mn2 = _rs(K, A, D, (9.0, 9.0), seed + 42, 2)
    ort = mn + 0.3 * (D / laenge) ** 2 + 0.2 * fuss + 0.14 * (1 - _sst(0.0, 0.02, fuge)) - 0.13
    m = _sst(0.6 - 0.08 * moos * stufe, 0.8 - 0.06 * moos * stufe, ort) * _sst(0.3, 0.6, mn2) * moos * 0.9
    mfarbe = _mix(np.broadcast_to(_lin("#353a1d"), c.shape), _lin("#5a5f2a"), mn2)
    c = c * (1 - m[..., None]) + mfarbe * m[..., None] * (0.7 + 0.45 * mn2[..., None])
    # dunkle Krustenflechte / Algen als Schleier (alter Ziegel wird grau-schwarz)
    alg = _rs(K, A, D, (2.2, 1.6), seed + 45)
    c = _mix(c, _lin("#3a3530"), 0.45 * _sst(0.45, 0.75, alg) * stufe)
    # Flechten: kleine helle Tupfen
    gx, gy = np.floor(A / 0.035).astype(np.int64), np.floor(D / 0.035).astype(np.int64)
    hf = K.hash01(gx, gy, np.zeros_like(gx), seed + 51)
    cx = (gx + 0.2 + 0.6 * K.hash01(gx, gy, np.ones_like(gx), seed + 52)) * 0.035
    cy = (gy + 0.2 + 0.6 * K.hash01(gx, gy, np.ones_like(gx) * 2, seed + 53)) * 0.035
    r = np.hypot(A - cx, D - cy)
    dichte = _rs(K, A, D, (0.8, 0.8), seed + 54, 2)
    fl = (hf > 0.985 - 0.05 * _sst(0.5, 0.8, dichte) * stufe) * _sst(0.009, 0.004, r)
    c = _mix(c, _lin("#99947a"), 0.6 * fl)
    # Kaputtes: fehlende Ziegel (Lattung + Unterdach sichtbar), gebrochene Ecken
    for kk, cc, art in (kaputt or []):
        sel = (k == kk) & (col == cc)
        if not sel.any():
            continue
        if art == "fehlt":
            latte = (fy < 0.22) | ((fy > 0.55) & (fy < 0.7))
            c[sel] = np.where(latte[sel][:, None], _lin("#4d3b28") * 1.1, _lin("#1d1a16"))
            # Reihe darunter schaut am Kopf heraus
            c[sel & (fy > 0.78)] = _lin("#7c3a26") * 0.7
        elif art == "gebrochen":
            ecke = sel & (fx + (1 - fy) * 0.8 < 0.55)
            c[ecke] = _lin("#2a221c")
            riss = sel & (np.abs((fx - 0.15) - 0.7 * (fy - 0.2)) < 0.015)
            c[riss] = _lin("#2a1c16")
    # Gesamtalter: leicht ausgeblichen/verschmutzt
    c = _mix(c, _lin("#554a42"), 0.22 * stufe)
    return np.clip(c, 0.0, 1.0)


def textur_mauer(K, W, H, breite, hoehe, seed, stufe):
    """Mauerwerk des Schornsteins (Läuferverband), oben verrußt, Kalkfahnen."""
    import fassade as FS
    u = (np.arange(W) + 0.5) / W * breite
    v = (np.arange(H) + 0.5) / H * hoehe
    S, Y = np.meshgrid(u, v)
    Yh = hoehe - Y                                          # Zeile 0 = oben
    P = np.c_[S.ravel(), Yh.ravel(), np.zeros(S.size)]
    c, _ = FS.ziegel(S.ravel(), Yh.ravel(), 0.0, breite / W, seed, P)
    c = c.reshape(H, W, 3) * 1.1
    russ = _sst(hoehe * 0.55, hoehe, Yh) * (0.6 + 0.4 * _rs(K, S, Yh, (3.0, 1.0), seed + 7))
    c = _mix(c, _lin("#1e1c1a"), np.clip(0.85 * russ, 0, 1))
    kalk = _rs(K, S, Yh, (9.0, 0.6), seed + 8, 2)
    c = _mix(c, _lin("#9d988c"), 0.35 * _sst(0.62, 0.8, kalk) * stufe)
    return np.clip(c, 0, 1)


def textur_first(K, W, H, varianten, seed, stufe):
    """Firstziegel-Feld: ``varianten`` Streifen nebeneinander; je Streifen u = Länge (Kopf → Fuß), v = Umfang
    (0 und 1 = Mörtelbett an den Seiten)."""
    c = np.zeros((H, W, 3))
    sw = W // varianten
    v = (np.arange(H) + 0.5) / H
    for i in range(varianten):
        u = (np.arange(sw) + 0.5) / sw
        U, V = np.meshgrid(u, v)
        h = (i * 7919 + seed) % 97 / 97.0
        basis = _lin("#83392a") * (0.8 + 0.3 * h)
        cc = np.broadcast_to(basis, (H, sw, 3)).copy()
        cc *= (0.75 + 0.35 * np.sin(math.pi * V) ** 0.6)[..., None]      # Rundung
        cc *= (0.75 + 0.25 * _sst(0.0, 0.18, U))[..., None]             # Kopf unter dem nächsten Stück
        cc *= (1 - 0.3 * _sst(0.9, 1.0, U))[..., None]
        mo = _rs(K, U * 0.42 + i, V * 0.35, (14.0, 14.0), seed + 60 + i, 2)
        moos = _sst(0.58 - 0.1 * stufe, 0.7, mo + 0.2 * np.abs(V - 0.5))
        cc = _mix(cc, _lin("#3d4220"), 0.75 * moos)
        cc = _mix(cc, _lin("#4a423b"), 0.25 * stufe)
        moertel = (V < 0.07) | (V > 0.93)
        cc[moertel] = _lin("#8b867b") * (0.7 + 0.3 * mo[moertel])[..., None]
        c[:, i * sw:(i + 1) * sw] = cc
    return np.clip(c, 0, 1)


def dach_textur(seiten, groesse, stufe, seed, mauer=(2.0, 1.6)):
    """Ganzes Dachbild (lineares RGB, groesse²). ``seiten``: je Dachfläche (breite, laenge, reihen, moos, kaputt)."""
    import _patina_kern as K
    G = int(groesse)
    bild = np.zeros((G, G, 3))
    hs = int(round(G * TEX_SEITE))
    for i, (br, la, n, moos, kaputt) in enumerate(seiten[:2]):
        bild[i * hs:(i + 1) * hs] = textur_seite(K, G, hs, br, la, n, seed + 100 * i, stufe, moos, kaputt)
    y0 = int(round(G * TEX_UNTEN))
    bild[y0:, :G // 2] = textur_mauer(K, G // 2, G - y0, mauer[0], mauer[1], seed + 7, stufe)
    bild[y0:, G // 2:] = textur_first(K, G - G // 2, G - y0, 8, seed + 9, stufe)
    return bild


def holz_textur(groesse, stufe, seed, farbe="#5b3a2c"):
    """Holzbild (lineares RGB, groesse²): obere Hälfte gestrichene, verwitterte Bretter (Farbe blättert ab, graues
    Holz darunter, Maserung senkrecht = v), untere Hälfte rohes, dunkles Bauholz (Maserung waagerecht = u, Brettfugen
    alle ~18 cm). Läden/Türblätter nutzen die obere, Dachhölzer die untere Hälfte."""
    import _patina_kern as K
    G = int(groesse)
    H2 = G // 2
    u = (np.arange(G) + 0.5) / G * 2.4
    v = (np.arange(H2) + 0.5) / H2 * 2.4
    U, V = np.meshgrid(u, v)
    holz = _mix(np.broadcast_to(_lin("#7d766b"), (H2, G, 3)), _lin("#5a5249"), _rs(K, U, V, (40.0, 1.2), seed + 1))
    holz *= (0.8 + 0.3 * _rs(K, U, V, (160.0, 3.0), seed + 2, 2))[..., None]
    lack = np.broadcast_to(_lin(farbe), (H2, G, 3)) * (0.85 + 0.3 * _rs(K, U, V, (3.0, 1.5), seed + 3))[..., None]
    lack = _mix(lack, _lin("#6e5f52"), 0.35 * stufe)                  # ausgeblichen
    ab = 0.75 * _rs(K, U, V, (7.0, 2.0), seed + 4) + 0.35 * _rs(K, U, V, (45.0, 12.0), seed + 5, 2) \
        + 0.12 * _sst(1.2, 0.0, V % 1.6)                                # unten (Spritzwasser) mehr
    blank = _sst(0.75 - 0.06 * stufe, 0.77 - 0.06 * stufe, ab)        # abgeblättert, scharfkantig
    rand = _sst(0.69 - 0.06 * stufe, 0.75 - 0.06 * stufe, ab) * (1 - blank)
    lack = lack * (1 - 0.35 * rand[..., None])                         # dunkler Rand um die Fehlstellen
    oben = lack * (1 - blank[..., None]) + holz * blank[..., None]
    oben *= (1 - 0.25 * _sst(0.6, 0.8, _rs(K, U, V, (2.0, 0.5), seed + 6)))[..., None]   # Wasserflecken
    u2 = (np.arange(G) + 0.5) / G * 9.0
    v2 = (np.arange(G - H2) + 0.5) / (G - H2) * 4.5
    U2, V2 = np.meshgrid(u2, v2)
    roh = _mix(np.broadcast_to(_lin("#5e4a38"), U2.shape + (3,)), _lin("#7d756b"),
               0.7 * stufe * _rs(K, U2, V2, (0.8, 3.0), seed + 7))
    roh *= (0.78 + 0.32 * _rs(K, U2, V2, (1.0, 45.0), seed + 8, 3))[..., None]
    fuge = np.abs(((V2 / 0.18) % 1.0) - 0.5) * 0.18
    roh *= (0.45 + 0.55 * _sst(0.083, 0.088, fuge))[..., None]
    bild = np.zeros((G, G, 3))
    bild[:H2] = oben
    bild[H2:] = roh
    return np.clip(bild, 0, 1)


def uv_holz_lack(U, V, versatz):
    """Meter-UV (Laden/Türblatt im eigenen Knotenraum) in die obere Bildhälfte (2,4 × 2,4 m)."""
    return np.c_[np.clip(versatz + np.abs(U) / 2.4, 0.001, 0.999), np.clip(V / 2.4, 0.001, 0.999) * 0.5]


def uv_holz_roh(U, V):
    """Meter-UV (Dachhölzer in Weltlage, waagerecht x/z oder Fläche/Höhe) in die untere Bildhälfte."""
    return np.c_[np.clip((U + 4.5) / 9.0, 0.001, 0.999), 0.5 + np.clip((V + 5.0) / 11.0, 0.001, 0.999) * 0.5]


def uv_seite(i, frac_a, frac_b, G):
    """UV (glTF, v nach unten) in Dachfläche i: frac_a entlang des Firsts, frac_b First (0) → Traufe (1)."""
    hs = round(G * TEX_SEITE) / G
    return (float(np.clip(frac_a, 0, 1)), float(i * hs + np.clip(frac_b, 0.0015, 0.9985) * hs))


def uv_mauer(s_m, y_m, breite, hoehe):
    """UV im Mauerwerksfeld: s_m Umfang (m), y_m Höhe ab Unterkante (m)."""
    return (float(np.clip(s_m / breite, 0, 1) * 0.5), float(1.0 - np.clip(y_m / hoehe, 0, 1) * (1 - TEX_UNTEN)))


def uv_first(var, fu, fv):
    return (0.5 + (var + float(np.clip(fu, 0.01, 0.99))) / 8 * 0.5, TEX_UNTEN + float(np.clip(fv, 0, 1)) *
            (1 - TEX_UNTEN))


# ----------------------------------------------------------------------------------------------------------------------
# Teile am Dach
# ----------------------------------------------------------------------------------------------------------------------
def sparren(netz, holz, sp, welt, unten, a_wand, b_wand, b_traufe, richt, lod):
    """Sparrenköpfe unter der offenen Traufe: von der Wand (b_wand) bis kurz vor die Traufkante, oben bündig mit der
    Unterseite, unten waagerecht abgeschnitten (senkrechter Schnitt am Kopf)."""
    if lod != 0:
        return
    a_lo, a_hi = a_wand
    n = max(2, int(round((a_hi - a_lo) / sp["abstand"])))
    bw, h = sp["breite"] / 2, sp["hoehe"]
    for k in range(n + 1):
        a = a_lo + 0.12 + (a_hi - a_lo - 0.24) * k / n
        e = {}
        b_in = b_wand - richt * 0.04                        # in die Wand
        b_aus = b_traufe - richt * 0.035
        for i, aa in ((-1, a - bw), (1, a + bw)):
            for j, bb in ((-1, b_in), (1, b_aus)):
                yo = unten(aa, bb) - 0.002
                for kk, y in ((-1, yo - h), (1, yo)):
                    e[(i, j * (1 if richt > 0 else -1), kk)] = welt(aa, bb, y)
        netz.koerper8(e, holz, ohne=("+w",), ton=(0.55, 0.49, 0.42))


def pfetten(netz, holz, sp, welt, unten, a_wand_ende, a_ende, b_liste, sg, lod):
    """Pfettenköpfe unter dem Ortgang: ragen aus der Giebelwand (a_wand_ende) bis kurz vor das Ortgangbrett."""
    if lod != 0 or not sp.get("pfetten"):
        return
    for b, bh in b_liste:
        e = {}
        for i, aa in ((-1, a_wand_ende - sg * 0.05), (1, a_ende - sg * 0.04)):
            for j, bb in ((-1, b - bh[0] / 2), (1, b + bh[0] / 2)):
                yo = unten(aa, b) - 0.002
                for kk, y in ((-1, yo - bh[1]), (1, yo)):
                    e[(i * (1 if sg > 0 else -1), j, kk)] = welt(aa, bb, y)
        netz.koerper8(e, holz, ohne=("+w",), ton=(0.5, 0.45, 0.39))


def firstziegel(netz, mat, welt, y_first, y_deck, a0, a1, bm, lod, zufall, tex):
    """Halbrunde Firstziegel, jeder ein kurzes Stück mit Stufe zum nächsten (überlappend), Mörtelbett an den Seiten
    (die Ränder reichen bis auf die Deckung). ``y_first(a)``: Oberkante der Deckung am First, ``y_deck(a, b)``:
    Oberkante der Deckung neben dem First."""
    n = max(1, int(round((a1 - a0) / FIRST_STUECK)))
    L = (a1 - a0) / n
    seg = 6 if lod == 0 else 3
    for k in range(n):
        aa, ab = a0 + L * k - (0.03 if k else 0.0), a0 + L * (k + 1)
        r0, r1 = 0.125, 0.115                           # Kopf (unter dem nächsten) etwas schmaler
        if lod == 0:
            r0, r1 = r0 + zufall.u(-0.004, 0.004), r1 + zufall.u(-0.004, 0.004)
        var = int(zufall.u(0, 8)) % 8
        dy = zufall.u(-0.006, 0.008) if lod == 0 else 0.0

        def ring(a, rad, yoff):
            yc = y_first(a) - 0.02 + yoff
            out = []
            for j in range(seg + 1):
                b = bm - rad * math.cos(math.pi * j / seg)
                y = yc + 0.85 * rad * math.sin(math.pi * j / seg)
                if j in (0, seg):
                    y = min(y, y_deck(a, b) - 0.004)          # Mörtelbett bis auf die Ziegel
                out.append(welt(a, b, y))
            return out
        # Fuß (Richtung a1) breiter als Kopf: Stück wächst zum Fuß hin
        A, B = ring(aa, r1, dy), ring(ab, r0, dy)
        for j in range(seg):
            q = [A[j], A[j + 1], B[j + 1], B[j]]
            if tex:
                uv = [tex(var, 0.0, j / seg), tex(var, 0.0, (j + 1) / seg), tex(var, 1.0, (j + 1) / seg),
                      tex(var, 1.0, j / seg)]
            else:
                uv = None
            mitte = welt((aa + ab) / 2, bm, y_first((aa + ab) / 2) - 0.2)
            netz.flaeche(q, mat, np.mean(q, 0) - mitte, uv=uv)
        # Stirn am Fuß (Halbring zur Deckung hin geschlossen)
        stirn = B + [welt(ab, bm, B[0][1])]
        uv = [tex(var, 0.97, 0.5)] * len(stirn) if tex else None
        netz.flaeche(stirn, mat, welt(1.0, 0, 0) - welt(0, 0, 0), uv=uv)
        if k == 0:
            st = A + [welt(aa, bm, A[0][1])]
            netz.flaeche(st, mat, welt(-1.0, 0, 0) - welt(0, 0, 0), uv=[tex(var, 0.05, 0.5)] * len(st) if tex else None)


def schornstein(netz, mat, mat_deckel, mat_blech, sc, dach_oben, y_top, lod, tex_mauer=None):
    """Gemauerter Schornstein (x, z, breite, tiefe) vom Dach (dach_oben(x, z): Oberkante Deckung) bis y_top,
    Abdeckplatte mit Überstand, Verwahrung (Blechkragen) am Fuß."""
    x, z, bx, bz = float(sc["x"]), float(sc["z"]), float(sc["breite"]) / 2, float(sc["tiefe"]) / 2
    ecken = [(x - bx, z - bz), (x + bx, z - bz), (x + bx, z + bz), (x - bx, z + bz)]
    y_fuss = min(dach_oben(cx, cz) for cx, cz in ecken) - 0.08
    umfang = 0.0
    for i in range(4):
        (xa, za), (xb, zb) = ecken[i], ecken[(i + 1) % 4]
        L = math.hypot(xb - xa, zb - za)
        q = [np.array([xa, y_fuss, za]), np.array([xb, y_fuss, zb]), np.array([xb, y_top, zb]),
             np.array([xa, y_top, za])]
        n = np.array([(zb - za), 0.0, -(xb - xa)])
        if np.dot(n, np.array([(xa + xb) / 2 - x, 0, (za + zb) / 2 - z])) < 0:
            n = -n
        uv = None
        if tex_mauer:
            h = y_top - y_fuss
            uv = [tex_mauer(umfang, 0.0), tex_mauer(umfang + L, 0.0), tex_mauer(umfang + L, h), tex_mauer(umfang, h)]
        netz.flaeche(q, mat, n, uv=uv)
        umfang += L
    # Abdeckplatte
    ue, d = 0.05, 0.07
    e = {}
    for i, xx in ((-1, x - bx - ue), (1, x + bx + ue)):
        for j, yy in ((-1, y_top), (1, y_top + d)):
            for k, zz in ((-1, z - bz - ue), (1, z + bz + ue)):
                e[(i, j, k)] = np.array([xx, yy, zz])
    netz.koerper8(e, mat_deckel, ton=(0.62, 0.6, 0.57))
    if lod == 0:
        # Rauchrohr-Aufsatz (kurz, Blech) und Verwahrung
        e = {}
        for i, xx in ((-1, x - 0.08), (1, x + 0.08)):
            for j, yy in ((-1, y_top + d), (1, y_top + d + 0.16)):
                for k, zz in ((-1, z - 0.08), (1, z + 0.08)):
                    e[(i, j, k)] = np.array([xx, yy, zz])
        netz.koerper8(e, mat_blech, ohne=("+v",), ton=(0.35, 0.33, 0.31))
        u2 = 0.025
        for i in range(4):
            (xa, za), (xb, zb) = ecken[i], ecken[(i + 1) % 4]
            m = np.array([(xa + xb) / 2 - x, 0, (za + zb) / 2 - z])
            m = m / np.linalg.norm(m)
            pa = np.array([xa, 0, za]) + u2 * m + u2 * np.sign(np.array([xa - x, 0, za - z])) * (1 - np.abs(m))
            pb = np.array([xb, 0, zb]) + u2 * m + u2 * np.sign(np.array([xb - x, 0, zb - z])) * (1 - np.abs(m))
            ya, yb = dach_oben(pa[0], pa[2]) - 0.01, dach_oben(pb[0], pb[2]) - 0.01
            q = [np.array([pa[0], ya, pa[2]]), np.array([pb[0], yb, pb[2]]), np.array([pb[0], yb + 0.17, pb[2]]),
                 np.array([pa[0], ya + 0.17, pa[2]])]
            netz.flaeche(q, mat_blech, m, ton=(0.55, 0.52, 0.5))
            # Oberkante umgekantet bis an das Mauerwerk (schließt den Spalt)
            q2 = [q[3], q[2], np.array([xb, yb + 0.17, zb]), np.array([xa, ya + 0.17, za])]
            netz.flaeche(q2, mat_blech, np.array([0, 1.0, 0]), ton=(0.55, 0.52, 0.5))


def lose_ziegel(netz, mat, welt, oben, a0, a1, b_first, b_traufe, anzahl, zufall, tex_ziegel=None):
    """Verrutschte Einzelziegel: dünne Platten, etwas angehoben und verdreht auf der Deckung."""
    richt = 1.0 if b_traufe > b_first else -1.0
    L = abs(b_traufe - b_first)
    for _ in range(int(anzahl)):
        a = zufall.u(a0 + 0.6, a1 - 0.6)
        b = b_first + richt * zufall.u(0.25, 0.85) * L
        w, l, d = 0.12, 0.2, 0.016
        dreh = math.radians(zufall.u(-14, 14))
        heb = zufall.u(0.0, 0.006)                         # liegt unten auf, oben auf der Reihe darüber
        ca, sa = math.cos(dreh), math.sin(dreh)
        e = {}
        for i, x in ((-1, -w), (1, w)):
            for k, y in ((-1, -l), (1, l)):
                aa = a + ca * x - sa * y
                bb = b + richt * (sa * x + ca * y)
                yy = oben(aa, bb) + heb + (0.03 if k > 0 else -0.004) * (1 if i > 0 else 0.8)
                for j, dz in ((-1, 0.0), (1, d)):
                    e[(i, j, k)] = welt(aa, bb, yy + dz)
        ton = (0.6 + zufall.u(-0.06, 0.06), 0.42 + zufall.u(-0.05, 0.05), 0.36)
        netz.koerper8(e, mat, ton=ton)


def flicken(netz, mat, welt, oben, a, b, richt, w, l):
    """Blechflicken über einer schadhaften Stelle (leicht gewölbt, liegt auf den Ziegelstufen auf)."""
    e = {}
    for i, x in ((-1, a - w / 2), (1, a + w / 2)):
        for k, y in ((-1, b - richt * l / 2), (1, b + richt * l / 2)):
            yy = oben(x, y) + 0.035
            for j, dz in ((-1, 0.0), (1, 0.004)):
                e[(i, j, k)] = welt(x, y, yy + dz)
    netz.koerper8(e, mat, ton=(0.5, 0.42, 0.36))


def rinne_organisch(netz, stahl, stahl_dunkel, welt, oben, a_liste, bt, richt, g_e, lod, zufall, halter_abstand=0.9):
    """Offene Halbrundrinne (Außen- und Innenfläche, Rand oben) entlang a_liste, folgt dem Durchhang der Traufe
    (leicht verbeult), Böden an den Enden, Rinnenhalter (Flacheisen) im Abstand ``halter_abstand``."""
    rr = 0.075
    seg = 5 if lod == 0 else 3
    dicke = 0.006

    def ring(a, rad, beul):
        yt = oben(a, bt) + g_e - 0.035 + beul
        bc = bt + richt * (rr + 0.01)
        pts = [welt(a, bc - richt * rad * math.cos(math.pi * j / seg), yt - rad * math.sin(math.pi * j / seg))
               for j in range(seg + 1)]
        return pts, bc, yt
    beulen = [zufall.u(-0.008, 0.008) if (lod == 0 and 0 < i < len(a_liste) - 1) else 0.0
              for i in range(len(a_liste))]
    ra = [ring(a, rr, beulen[i])[0] for i, a in enumerate(a_liste)]
    ri = [ring(a, rr - dicke, beulen[i])[0] for i, a in enumerate(a_liste)]
    for i in range(len(a_liste) - 1):
        A, B, Ai, Bi = ra[i], ra[i + 1], ri[i], ri[i + 1]
        achse = (np.mean([A[0], A[-1]], 0) + np.mean([B[0], B[-1]], 0)) / 2
        for j in range(seg):
            q = [A[j], A[j + 1], B[j + 1], B[j]]
            netz.flaeche(q, stahl, np.mean(q, 0) - achse, ton=(0.9, 0.9, 0.9))
            qi = [Ai[j], Ai[j + 1], Bi[j + 1], Bi[j]]
            netz.flaeche(qi, stahl, achse - np.mean(qi, 0), ton=(0.42, 0.38, 0.33))   # innen: Laub, Schlamm
        for idx in (0, -1):                                    # Rand oben (Rückkante und Wulst vorn)
            netz.flaeche([Ai[idx], A[idx], B[idx], Bi[idx]], stahl, np.array([0, 1.0, 0]), ton=(0.8, 0.8, 0.8))
    for R, Ri, sg in ((ra[0], ri[0], -1.0), (ra[-1], ri[-1], 1.0)):
        netz.flaeche(R, stahl, welt(sg, 0, 0) - welt(0, 0, 0), ton=(0.85, 0.85, 0.85))
        netz.flaeche(Ri, stahl, welt(-sg, 0, 0) - welt(0, 0, 0), ton=(0.45, 0.42, 0.38))
    if lod != 0:
        return
    a_lo, a_hi = a_liste[0], a_liste[-1]
    n = max(2, int(round((a_hi - a_lo) / halter_abstand)))
    ax_a = welt(1.0, 0, 0) - welt(0, 0, 0)
    for k in range(n + 1):
        a = a_lo + 0.15 + (a_hi - a_lo - 0.3) * k / n
        R, bc, yt = ring(a, rr + 0.003, 0.0)
        pts = [welt(a, bt - richt * 0.002, yt + 0.004), R[0], R[seg // 2], R[seg]]
        for i in range(len(pts) - 1):
            pa, pb = pts[i], pts[i + 1]
            d = pb - pa
            if np.linalg.norm(d) < 1e-6:
                continue
            n_ = np.cross(d, ax_a)
            n_ = n_ / max(np.linalg.norm(n_), 1e-9)
            mitte = np.array(welt(a, bc, yt - rr * 0.4))
            if np.dot(n_, (pa + pb) / 2 - mitte) < 0:
                n_ = -n_
            e = {}
            for ii, pp in ((-1, pa), (1, pb)):
                for jj, s_ in ((-1, -0.012), (1, 0.012)):
                    for kk, t_ in ((-1, 0.0), (1, 0.005)):
                        e[(ii, jj, kk)] = pp + ax_a * s_ + n_ * t_
            netz.koerper8(e, stahl_dunkel, ohne=("-u", "+u"), ton=(0.6, 0.55, 0.5))


# ----------------------------------------------------------------------------------------------------------------------
# Klappläden
# ----------------------------------------------------------------------------------------------------------------------
def laden_netz(netz, holz, eisen, bw, h, dick, vz, lod, zufall, sg_strebe):
    """Brettladen im Gelenkraum (geschlossene Lage): x vom Scharnier zur Fenstermitte (0..bw), y oben (0..h),
    vz·z = außen. Bretter liegen HINTER der Drehachse (z von −dick bis 0, Richtung Wand), Querleisten, Strebe und
    Langbänder auf der Innenseite (Richtung Wand). So schwenkt der Laden geöffnet ohne Wanddurchdringung vor die Wand."""
    A = np.eye(3)

    def kasten(x0, x1, y0, y1, z0, z1, m, ohne=(), ton=None):
        z0, z1 = sorted((vz * z0, vz * z1))
        netz.quader([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2], A,
                    [(x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2], m, ohne=ohne, ton=ton)
    if lod == 1:
        kasten(0.0, bw, 0.0, h, -dick, 0.0, holz, ton=(0.62, 0.72, 0.6))
        return
    n = 3 if bw < 0.75 else 4
    for k in range(n):
        a = bw * k / n + (0.003 if k else 0.0)
        b = bw * (k + 1) / n - (0.003 if k < n - 1 else 0.0)
        hb = h - zufall.u(0.0, 0.025) if k == n - 1 else h - zufall.u(0.0, 0.012)   # Bretter unterschiedlich lang
        ton = tuple(c * (0.88 + zufall.u(0.0, 0.18)) for c in (0.62, 0.72, 0.6))
        kasten(a, b, zufall.u(0.0, 0.01), hb, -dick, 0.0, holz, ton=ton)
    leiste = 0.02
    zum_laden = ("+w",) if vz > 0 else ("-w",)             # Seite, die am Laden anliegt (verdeckt)
    for y in (0.16, h - 0.2):
        kasten(0.03, bw - 0.03, y - 0.05, y + 0.05, -dick - leiste, -dick, holz, ohne=zum_laden, ton=(0.5, 0.58, 0.48))
        # Langband (Eisen) über der Leiste, vom Scharnier bis 2/3 der Breite
        kasten(-0.02, bw * 0.66, y - 0.018, y + 0.018, -dick - leiste - 0.004, -dick - leiste, eisen,
               ohne=zum_laden, ton=(0.55, 0.5, 0.46))
    # Strebe (Z): von unten am Scharnier nach oben zur Mitte (schräg, flacher Kasten mit gedrehten Achsen)
    ya, yb = 0.21, h - 0.25
    xa, xb = 0.08, bw - 0.08
    d = np.array([xb - xa, yb - ya, 0.0])
    Ln = float(np.linalg.norm(d))
    ex = d / Ln
    ey = np.array([-ex[1], ex[0], 0.0])
    ez = np.array([0, 0, 1.0])
    m = np.array([(xa + xb) / 2, (ya + yb) / 2, vz * (-dick - leiste / 2)])
    netz.quader(m, np.array([ex, ey, ez]), [Ln / 2 - 0.04, 0.04, leiste / 2], holz, ohne=zum_laden,
                ton=(0.5, 0.58, 0.48))
