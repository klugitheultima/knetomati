"""Kachelnde Detailtexturen (nur numpy): Schotter, Rost, Beton – Farbe, Rauheit, Höhe/Normalen.

Gedacht für große, oft wiederholte Flächen, deren Feinheit kein Dreiecksbudget hergibt (Schotterkörnung, Rostnarben,
Betonporen). Die Texturen kacheln nahtlos (alle Rauschfelder und Zellen sind periodisch) und tragen **nur Feinheit
ohne Lagebezug** – Wirkungen mit Grund (Schmutz am Fuß, Tropfspur, Ölstreifen, Schulter) stehen in der Vertexfarbe
oder werden ausdrücklich als Quer-Bänder (``baender``) angegeben, deren Lage über die planare UV festliegt.

    import detail_texturen as dt
    t = dt.schotter(groesse=2048, kachel_m=5.0, seed=3, baender=[dt.Band(0.0, 0.55, "oel")])
    dt.auf_glb(glb, "Ballast", t)             # core.dienste.glb_skin.Glb: Farbe, ORM, Normalen einbetten

Farbregel (siehe patina.py): ``Endfarbe = baseColorFactor × baseColorTexture × COLOR_0``. ``auf_glb`` setzt den
Faktor auf 1 (die Textur trägt die absolute Farbe). Eine vorhandene COLOR_0 bleibt als Multiplikator für
Lage-Wirkungen erhalten; sie darf deshalb **keine** Feinheit doppeln, die schon in der Textur steht.

Ergebnis jeder Textur: dict mit ``rgb`` (H, W, 3 linear 0..1), ``rauheit`` (H, W), ``metall`` (H, W), ``hoehe``
(H, W, Meter), ``kachel_m`` (Breite, Höhe der Kachel in Metern) und ``name``.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np


# ----------------------------------------------------------------------------------------------------------------------
# Grundlagen: periodisches Rauschen, Zellen, Farbräume
# ----------------------------------------------------------------------------------------------------------------------
def srgb_zu_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_zu_srgb(c):
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def _glatt(a, b, x):
    t = np.clip((np.asarray(x, dtype=np.float64) - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def rauschen(h, w, fx, fy, seed, oktaven=1, abfall=0.5):
    """Periodisches Wertrauschen (H, W) in 0..1 mit ``fx``×``fy`` Gitterzellen in der ersten Oktave (ganzzahlig, damit
    die Kachel nahtlos bleibt); jede weitere Oktave verdoppelt die Frequenz."""
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w))
    amp, summe = 1.0, 0.0
    for o in range(oktaven):
        gx, gy = max(1, int(round(fx * 2 ** o))), max(1, int(round(fy * 2 ** o)))
        gitter = rng.random((gy, gx))
        x = np.arange(w) * gx / w
        y = np.arange(h) * gy / h
        x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
        tx, ty = x - x0, y - y0
        tx, ty = tx * tx * tx * (tx * (tx * 6 - 15) + 10), ty * ty * ty * (ty * (ty * 6 - 15) + 10)
        x1, y1 = (x0 + 1) % gx, (y0 + 1) % gy
        x0, y0 = x0 % gx, y0 % gy
        a = gitter[np.ix_(y0, x0)]
        b = gitter[np.ix_(y0, x1)]
        c = gitter[np.ix_(y1, x0)]
        d = gitter[np.ix_(y1, x1)]
        top = a + (b - a) * tx[None, :]
        bot = c + (d - c) * tx[None, :]
        out += amp * (top + (bot - top) * ty[:, None])
        summe += amp
        amp *= abfall
    return out / summe


def zellen(h, w, nx, ny, seed, jitter=0.9, gewicht=0.0, verzerrung=0.0, block=256):
    """Periodische Voronoi-Zellen auf einem Gitter aus ``nx``×``ny`` Zellen (gezittert). ``gewicht`` > 0 verschiebt die
    Grenzen je Zelle zufällig (ungleich große Körner), ``verzerrung`` (in Zellbreiten) biegt die Grenzen über ein
    periodisches Rauschfeld (keine geraden Polygonkanten). Rückgabe: F1, F2 (in Zellbreiten), Zell-Id, Abstand des
    Pixels zum Zellpunkt als Vektor (dx, dy) in Zellbreiten."""
    rng = np.random.default_rng(seed)
    jx = (rng.random((ny, nx)) - 0.5) * jitter
    jy = (rng.random((ny, nx)) - 0.5) * jitter
    gw = rng.random((ny, nx)) * gewicht
    if verzerrung:
        fx, fy = max(1, nx // 3), max(1, ny // 3)
        wx = (rauschen(h, w, fx, fy, seed + 901, 3) - 0.5) * 2 * verzerrung
        wy = (rauschen(h, w, fx, fy, seed + 902, 3) - 0.5) * 2 * verzerrung
    F1 = np.full((h, w), np.inf)
    F2 = np.full((h, w), np.inf)
    ID = np.zeros((h, w), dtype=np.int64)
    DX = np.zeros((h, w))
    DY = np.zeros((h, w))
    px0 = (np.arange(w) + 0.5) * nx / w
    for r0 in range(0, h, block):
        r1 = min(h, r0 + block)
        py0 = (np.arange(r0, r1) + 0.5) * ny / h
        px = np.broadcast_to(px0[None, :], (r1 - r0, w)).copy()
        py = np.broadcast_to(py0[:, None], (r1 - r0, w)).copy()
        if verzerrung:
            px += wx[r0:r1]
            py += wy[r0:r1]
        ix = np.floor(px).astype(int)
        iy = np.floor(py).astype(int)
        f1 = np.full((r1 - r0, w), np.inf)
        f2 = np.full((r1 - r0, w), np.inf)
        idb = np.zeros((r1 - r0, w), dtype=np.int64)
        dxb = np.zeros((r1 - r0, w))
        dyb = np.zeros((r1 - r0, w))
        for dj in (-1, 0, 1):
            cx = ix + dj
            cxm = cx % nx
            for di in (-1, 0, 1):
                cy = iy + di
                cym = cy % ny
                ddx = px - (cx + 0.5 + jx[cym, cxm])
                ddy = py - (cy + 0.5 + jy[cym, cxm])
                d = np.sqrt(ddx * ddx + ddy * ddy) - gw[cym, cxm]
                neu1 = d < f1
                f2 = np.where(neu1, f1, np.minimum(f2, d))
                f1 = np.where(neu1, d, f1)
                idb = np.where(neu1, cym * nx + cxm, idb)
                dxb = np.where(neu1, ddx, dxb)
                dyb = np.where(neu1, ddy, dyb)
        F1[r0:r1], F2[r0:r1], ID[r0:r1], DX[r0:r1], DY[r0:r1] = f1, f2, idb, dxb, dyb
    return F1, F2, ID, DX, DY


def normalen(hoehe, kachel_m, staerke=1.0):
    """Tangentenraum-Normalen (OpenGL/glTF: +Y = grün oben) aus einer periodischen Höhenkarte in Metern."""
    h, w = hoehe.shape
    sx = kachel_m[0] / w
    sy = kachel_m[1] / h
    gx = (np.roll(hoehe, -1, 1) - np.roll(hoehe, 1, 1)) / (2 * sx) * staerke
    gy = (np.roll(hoehe, -1, 0) - np.roll(hoehe, 1, 0)) / (2 * sy) * staerke
    n = np.stack([-gx, gy, np.ones_like(hoehe)], -1)          # Bildzeile 0 = oben (v = 1 im glTF)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def _palette(ids, farben_srgb, gewichte, seed):
    rng = np.random.default_rng(seed)
    n = int(ids.max()) + 1
    wahl = rng.choice(len(farben_srgb), size=n, p=np.asarray(gewichte, float) / np.sum(gewichte))
    hell = rng.uniform(0.82, 1.15, size=n)
    lin = srgb_zu_linear(np.asarray(farben_srgb, float) / 255.0)
    return lin[wahl][ids] * hell[ids][..., None], rng


# ----------------------------------------------------------------------------------------------------------------------
# Bänder quer zur Kachel (Lage über die planare UV, z. B. Gleismitte bei u = 0)
# ----------------------------------------------------------------------------------------------------------------------
@dataclass
class Band:
    """Ein Band parallel zur Bildhöhe (konstantes u). ``mitte_m``/``halb_m`` in Metern quer (u·kachel, periodisch),
    ``art``: ``oel`` (dunkel, glänzender, vor allem in den Fugen) | ``rost`` (Bremsstaub, rotbraun) |
    ``staub`` (heller, erdig). ``staerke`` 0..1, ``rand_m`` = weicher Auslauf."""
    mitte_m: float
    halb_m: float
    art: str = "oel"
    staerke: float = 1.0
    rand_m: float = 0.25


def _band_maske(w, h, kachel_x, band, seed):
    u_m = (np.arange(w) + 0.5) / w * kachel_x
    d = np.abs(((u_m - band.mitte_m) + kachel_x / 2) % kachel_x - kachel_x / 2)
    # unregelmäßiger Rand: der Abstand schwankt längs (v) und quer
    wackel = (rauschen(h, w, 3, 9, seed, 3) - 0.5) * 2 * band.rand_m
    m = 1.0 - _glatt(band.halb_m - band.rand_m, band.halb_m + band.rand_m, d[None, :] + wackel)
    flecken = _glatt(0.30, 0.72, rauschen(h, w, 6, 20, seed + 1, 4))
    return np.clip(m * (0.45 + 0.55 * flecken) * band.staerke, 0.0, 1.0)


# ----------------------------------------------------------------------------------------------------------------------
# Texturen
# ----------------------------------------------------------------------------------------------------------------------
SCHOTTER_FARBEN = [(100, 100, 101), (114, 111, 107), (118, 108, 97), (128, 125, 119), (86, 85, 84), (106, 101, 95)]
SCHOTTER_GEWICHTE = [0.24, 0.26, 0.10, 0.12, 0.16, 0.12]


def _steine(h, w, n, seed, verzerrung, gewicht):
    """Eine Lage gebrochener Steine: Höhe 0..~1 (Kuppe), Kantenmaß, Id, Bruchflächen-Neigung."""
    F1, F2, ID, DX, DY = zellen(h, w, n, n, seed, jitter=0.95, gewicht=gewicht, verzerrung=verzerrung)
    kante = F2 - F1                                       # 0 an der Zellgrenze
    rng = np.random.default_rng(seed + 7)
    nz = int(ID.max()) + 1
    # Bruchflächen: je Stein 2 zufällige Ebenen, das Minimum ergibt einen Grat (kantig, nicht kuppelförmig)
    a1 = rng.normal(0, 1, (nz, 2))
    a2 = rng.normal(0, 1, (nz, 2))
    e1 = a1[ID, 0] * DX + a1[ID, 1] * DY
    e2 = a2[ID, 0] * DX + a2[ID, 1] * DY
    grat = np.minimum(e1, e2) * 0.35
    form = _glatt(0.0, 0.5, kante) ** 0.6
    hoch = rng.uniform(0.55, 1.0, nz)[ID]
    hoehe = (hoch + grat) * form
    return hoehe, kante, ID, form, (e1 < e2)


def schotter(groesse=2048, kachel_m=5.0, korn_m=0.05, seed=1, baender=(), helligkeit=1.0, steinhoehe_m=0.02,
             fugen=0.13):
    """Gleisschotter: gebrochene, kantige Steine in zwei Korngrößen (verzerrte, gewichtete Voronoi-Zellen; je Stein
    zwei Bruchflächen mit Grat, eigene Farbe aus einer Granit-/Basaltpalette und Mineralkorn), Eigenschatten zur
    Fuge hin, unregelmäßige dunkle Fugen mit Feinkorn, großflächige Staubschwankung. ``korn_m`` = mittlere
    Korngröße, ``baender`` = Quer-Bänder (z. B. Ölstreifen in Gleismitte, Bremsstaub an den Schienen),
    ``fugen`` = Fugenbreite (Anteil der Zellbreite)."""
    h = w = int(groesse)
    n = max(4, int(round(kachel_m / korn_m)))
    hg, kg, idg, fg, seite_g = _steine(h, w, n, seed, 0.28, 0.25)
    nk = int(round(n * 2.3))
    hk, kk, idk, fk, seite_k = _steine(h, w, nk, seed + 31, 0.3, 0.2)
    # kleine Steine liegen in den Fugen der großen (und schauen dort heraus)
    klein = (hk * 0.55 > hg) & (fk > 0.05)
    hoehe = np.where(klein, hk * 0.55, hg)
    form = np.where(klein, fk, fg)
    kante = np.where(klein, kk, kg)
    seite = np.where(klein, seite_k, seite_g)
    rgb_g, _ = _palette(idg, SCHOTTER_FARBEN, SCHOTTER_GEWICHTE, seed + 11)
    rgb_k, _ = _palette(idk, SCHOTTER_FARBEN, SCHOTTER_GEWICHTE, seed + 12)
    rgb = np.where(klein[..., None], rgb_k * 0.92, rgb_g)
    korn = rauschen(h, w, n * 5.0, n * 5.0, seed + 5, 2)  # Mineralkorn im Stein
    rgb *= (0.82 + 0.36 * korn)[..., None]
    # zwei Bruchflächen je Stein unterschiedlich hell (Licht von oben links), Eigenschatten zur Fuge
    rgb *= np.where(seite, 1.04, 0.93)[..., None]
    schatten = (0.55 + 0.45 * _glatt(0.0, 0.7, hoehe)) * (0.8 + 0.2 * _glatt(0.05, 0.9, kante))
    rgb *= schatten[..., None]
    fbreite = fugen * (0.35 + 1.4 * rauschen(h, w, 9, 9, seed + 21, 3) ** 1.5)
    fuge = 1.0 - _glatt(fbreite * 0.2, fbreite, kante)
    # Hohlräume: hier liegen die Steine nicht dicht, man sieht in die Tiefe (dunkel, unregelmäßig)
    hohl = _glatt(0.6, 0.78, rauschen(h, w, n * 0.45, n * 0.45, seed + 23, 3)) * (1 - _glatt(0.15, 0.45, kante))
    fuge = np.maximum(fuge, hohl)
    sprenkel = rauschen(h, w, n * 3.0, n * 3.0, seed + 3, 2)
    fein = srgb_zu_linear(np.array([40, 37, 34]) / 255.0) * (0.6 + 0.8 * sprenkel)[..., None]
    rgb = rgb * (1 - fuge[..., None]) + fein * fuge[..., None]
    staub = rauschen(h, w, 5, 5, seed + 13, 4)
    rgb *= (0.86 + 0.26 * staub)[..., None]
    # Staubschleier (Abrieb, Erde): nimmt den Steinen Kontrast, wie bei liegendem Schotter
    schleier = srgb_zu_linear(np.array([112, 104, 94]) / 255.0)
    sm = (0.18 + 0.22 * staub)[..., None]
    rgb = rgb * (1 - sm) + schleier * sm
    hoehe = (hoehe * (1 - fuge) + 0.04 * sprenkel * fuge) * steinhoehe_m
    rau = 0.9 + 0.08 * korn
    for k, b in enumerate(baender):
        m = _band_maske(w, h, kachel_m, b, seed + 100 + k)
        if b.art == "oel":
            # Öl und Bremsstaub sitzen zuerst in den Fugen und unten an den Steinen, auf den Kuppen weniger
            tief = 1.0 - 0.5 * _glatt(0.1, 0.8, hoehe / steinhoehe_m)
            mm = np.clip(m * (0.65 + 0.6 * tief), 0, 1)[..., None]
            oel = srgb_zu_linear(np.array([30, 25, 20]) / 255.0) * (0.8 + 0.4 * korn)[..., None]
            rgb = rgb * (1 - 0.9 * mm) + oel * 0.9 * mm
            rau = rau - 0.3 * mm[..., 0]
        elif b.art == "rost":
            mm = (m * (0.5 + 0.5 * (1 - form)))[..., None]
            rostf = srgb_zu_linear(np.array([92, 58, 38]) / 255.0) * (0.8 + 0.4 * sprenkel)[..., None]
            rgb = rgb * (1 - 0.6 * mm) + rostf * 0.6 * mm
        elif b.art == "staub":
            mm = m[..., None]
            staubf = srgb_zu_linear(np.array([140, 128, 110]) / 255.0)
            rgb = rgb * (1 - 0.35 * mm) + staubf * 0.35 * mm
        else:
            raise ValueError(f"Band-Art {b.art!r}: oel | rost | staub")
    rgb = np.clip(rgb * helligkeit, 0, 1)
    return {"name": "schotter", "rgb": rgb, "rauheit": np.clip(rau, 0.3, 1.0), "metall": np.zeros((h, w)),
            "hoehe": hoehe, "kachel_m": (kachel_m, kachel_m)}


def rost(groesse=1024, kachel_m=1.0, seed=1, basis_srgb=(82, 46, 30), streifen=True, narben=True):
    """Rost auf Walzstahl (Schienensteg/-fuß, Platten): fleckige Oxidschicht (verzerrtes Mehrskalen-Rauschen) mit
    dunkelbraunen und orangen Partien, feinem Korn, wenigen kleinen Narben und (``streifen``) schwachen
    Ablaufspuren entlang v. Kachel quadratisch."""
    h = w = int(groesse)
    basis = srgb_zu_linear(np.asarray(basis_srgb, float) / 255.0)
    wx = (rauschen(h, w, 4, 4, seed + 7, 3) - 0.5) * 0.25
    gross = rauschen(h, w, 3, 3, seed, 5)
    # verzerrte Flecken: Rauschen an verschobenen Stellen (über np.roll je Zeile genähert)
    mittel = rauschen(h, w, 10, 10, seed + 1, 4)
    mittel = np.array([np.roll(mittel[i], int(wx[i, 0] * w)) for i in range(h)])
    fein = rauschen(h, w, 90, 90, seed + 2, 2)
    rgb = basis * (0.72 + 0.5 * gross)[..., None] * (0.86 + 0.28 * fein)[..., None]
    orange = srgb_zu_linear(np.array([138, 72, 32]) / 255.0)
    bluete = _glatt(0.55, 0.78, mittel * 0.7 + gross * 0.3)[..., None]
    rgb = rgb * (1 - 0.6 * bluete) + orange * 0.6 * bluete * (0.85 + 0.3 * fein)[..., None]
    dunkel = srgb_zu_linear(np.array([44, 30, 22]) / 255.0)
    schorf = _glatt(0.6, 0.8, 1 - mittel)[..., None] * 0.5
    rgb = rgb * (1 - schorf) + dunkel * schorf
    if streifen:
        lauf = _glatt(0.6, 0.9, rauschen(h, w, 20, 2, seed + 3, 3))[..., None] * 0.3
        rgb = rgb * (1 - lauf) + dunkel * lauf
    hoehe = 0.0006 * (gross - 0.5) + 0.0003 * (fein - 0.5) + 0.0004 * (bluete[..., 0] - 0.5)
    if narben:
        F1, F2, ID, _, _ = zellen(h, w, 110, 110, seed + 4, gewicht=0.3, verzerrung=0.35)
        rng = np.random.default_rng(seed + 5)
        aktiv = (rng.random(int(ID.max()) + 1) < 0.12)[ID]
        narbe = (1.0 - _glatt(0.04, 0.16, F1)) * aktiv
        rgb = rgb * (1 - 0.5 * narbe[..., None]) + dunkel * 0.5 * narbe[..., None]
        hoehe = hoehe - 0.0006 * narbe
    rau = 0.8 + 0.16 * gross
    return {"name": "rost", "rgb": np.clip(rgb, 0, 1), "rauheit": np.clip(rau, 0, 1), "metall": np.full((h, w), 0.1),
            "hoehe": hoehe, "kachel_m": (kachel_m, kachel_m)}


def beton(groesse=1024, kachel_m=1.0, seed=1, basis_srgb=(128, 129, 127), poren=True, baender=()):
    """Spannbeton/Sichtbeton: feine Zuschlag-Sprenkel, Poren (kleine dunkle Löcher), leichte Wolkigkeit.
    ``baender``: Quer-Bänder mit Grund, z. B. ``rost`` = Rostfahne unter einer Stahlplatte (Lage über die UV: die
    Fläche muss u fest an die Querlage binden), ``oel`` = Tropfspur, ``staub`` = Schotterstaub."""
    h = w = int(groesse)
    basis = srgb_zu_linear(np.asarray(basis_srgb, float) / 255.0)
    wolke = rauschen(h, w, 4, 4, seed, 4)
    korn = rauschen(h, w, 180, 180, seed + 1, 2)
    rgb = basis * (0.88 + 0.22 * wolke)[..., None] * (0.90 + 0.2 * korn)[..., None]
    hoehe = 0.0004 * (korn - 0.5)
    if poren:
        F1, _, ID, _, _ = zellen(h, w, 120, 120, seed + 2, gewicht=0.25, verzerrung=0.3)
        rng = np.random.default_rng(seed + 3)
        aktiv = (rng.random(int(ID.max()) + 1) < 0.12)[ID]
        r = rng.uniform(0.04, 0.10, int(ID.max()) + 1)[ID]
        pore = (1.0 - _glatt(r * 0.6, r, F1)) * aktiv
        rgb *= (1 - 0.35 * pore)[..., None]
        hoehe = hoehe - 0.0015 * pore
    rau = 0.86 + 0.1 * korn
    for k, b in enumerate(baender):
        m = _band_maske(w, h, kachel_m, b, seed + 100 + k)
        lauf = 0.6 + 0.4 * rauschen(h, w, 30, 3, seed + 120 + k, 3)        # Fahne läuft in Streifen aus
        mm = (m * lauf)[..., None]
        farbe = {"rost": (120, 68, 38), "oel": (40, 34, 28), "staub": (120, 110, 96)}.get(b.art)
        if farbe is None:
            raise ValueError(f"Band-Art {b.art!r}: oel | rost | staub")
        f = srgb_zu_linear(np.array(farbe) / 255.0) * (0.85 + 0.3 * korn)[..., None]
        a = {"rost": 0.7, "oel": 0.6, "staub": 0.35}[b.art]
        rgb = rgb * (1 - a * mm) + f * a * mm
    return {"name": "beton", "rgb": np.clip(rgb, 0, 1), "rauheit": np.clip(rau, 0, 1), "metall": np.zeros((h, w)),
            "hoehe": hoehe, "kachel_m": (kachel_m, kachel_m)}


ARTEN = {"schotter": schotter, "rost": rost, "beton": beton}


# ----------------------------------------------------------------------------------------------------------------------
# Kodieren und in eine GLB einbetten
# ----------------------------------------------------------------------------------------------------------------------
def _kodieren(arr01, jpeg=True, qualitaet=90, teiler=1):
    from PIL import Image
    a = np.round(np.clip(arr01, 0, 1) * 255).astype(np.uint8)
    b = io.BytesIO()
    if teiler > 1:
        bild = Image.fromarray(a, "RGB")
        a = np.asarray(bild.resize((max(1, a.shape[1] // teiler), max(1, a.shape[0] // teiler)), Image.LANCZOS))
    if jpeg:
        Image.fromarray(a, "RGB").save(b, "JPEG", quality=qualitaet, subsampling=0)
        return b.getvalue(), "image/jpeg"
    Image.fromarray(a, "RGB").save(b, "PNG", optimize=True)
    return b.getvalue(), "image/png"


def bilder(t, normal_staerke=1.0, jpeg=True, qualitaet=90, neben_teiler=2):
    """(farbe, orm, normal) als (bytes, mime); Farbe in sRGB, ORM (R = 1, G = Rauheit, B = Metall) und Normalen linear.
    ``neben_teiler``: ORM und Normalen in 1/teiler der Auflösung (spart Speicher, kaum sichtbar)."""
    farbe = _kodieren(linear_zu_srgb(t["rgb"]), jpeg, qualitaet)
    orm = _kodieren(np.stack([np.ones_like(t["rauheit"]), t["rauheit"], t["metall"]], -1), jpeg, qualitaet,
                    neben_teiler)
    nrm = _kodieren(normalen(t["hoehe"], t["kachel_m"], normal_staerke), jpeg, qualitaet, neben_teiler)
    return farbe, orm, nrm


def auf_glb(g, material, t, normal_staerke=1.0, jpeg=True, qualitaet=90, texcoord=0, neben_teiler=2):
    """Textur ``t`` in das Material ``material`` einer ``glb_skin.Glb`` einbetten (Farbe, Metall/Rauheit, Normalen;
    Sampler REPEAT, Mipmaps). ``baseColorFactor``, ``metallicFactor`` und ``roughnessFactor`` werden 1 (die Textur trägt
    die Werte). Name, ``doubleSided``, ``alphaMode`` und extras des Materials bleiben. Gibt den Materialindex zurück.
    Fehler, wenn das Material schon eine Grundfarb-Textur hat (z. B. Läufer der Patina)."""
    mi = g.material_index(material)
    m = g.j["materials"][mi]
    pbr = m.setdefault("pbrMetallicRoughness", {})
    if "baseColorTexture" in pbr:
        raise ValueError(f"{material}: hat schon eine Grundfarb-Textur")
    (fb, fm), (ob, om), (nb, nm) = bilder(t, normal_staerke, jpeg, qualitaet, neben_teiler)
    g.j.setdefault("samplers", []).append({"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497})
    smp = len(g.j["samplers"]) - 1
    idx = []
    for daten, mime, art in ((fb, fm, "farbe"), (ob, om, "orm"), (nb, nm, "normal")):
        bi = g.bild_neu(daten, mime=mime, name=f"{material}_{t['name']}_{art}")
        g.j.setdefault("textures", []).append({"sampler": smp, "source": bi, "name": f"{material}_{art}"})
        idx.append(len(g.j["textures"]) - 1)
    pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
    pbr["baseColorTexture"] = {"index": idx[0], "texCoord": texcoord}
    pbr["metallicFactor"] = 1.0
    pbr["roughnessFactor"] = 1.0
    pbr["metallicRoughnessTexture"] = {"index": idx[1], "texCoord": texcoord}
    m["normalTexture"] = {"index": idx[2], "texCoord": texcoord, "scale": 1.0}
    ex = m.setdefault("extras", {}).setdefault("knetomati", {})
    ex["detailtextur"] = {"art": t["name"], "kachel_m": list(t["kachel_m"]), "groesse": list(t["rgb"].shape[:2]),
                          "farbregel": "Faktor 1; Textur = Feinheit ohne Lagebezug; COLOR_0 = Lage-Wirkungen"}
    return mi


def mittelfarbe(t):
    """Mittlere lineare Farbe einer Textur (zum Abgleich mit dem bisherigen baseColorFactor)."""
    return t["rgb"].reshape(-1, 3).mean(0)
