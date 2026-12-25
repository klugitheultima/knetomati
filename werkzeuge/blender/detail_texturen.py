"""Kachelnde Detailtexturen (nur numpy): Schotter, Rost, Beton – Farbe, Rauheit, Höhe/Normalen. Dazu zwei
Atlas-Texturen mit Lagebezug: ``holz_atlas`` (Brettstreifen mit Maserung + Stirnholz-Kacheln) und ``rost_atlas``
(lackierter Stahl mit organischem Rost je Wandfläche, Lage über eine planare UV).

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

**UV-Konvention (gilt für das ganze Modul):**

- Bilder: Bildzeile 0 = **Oberkante** des Bildes (numpy ``[zeile, spalte]``), Spalte 0 = links.
- UV-Angaben dieses Moduls (``holz_layout``, ``rost_atlas``-Regionen) sind **Blender-UV**: ``v = 0`` unten,
  ``v = 1`` oben = Bildzeile 0. Das ist die Vorgabe (``richtung="blender"``), passend für Netze, die über Blender
  (bmesh-UV-Schicht, glTF-Exporter) in die GLB kommen – z. B. ``bausteine_kisten``.
- **glTF** (``TEXCOORD_0`` in der Datei) zählt umgekehrt: ``v = 0`` = Bildzeile 0 (oben). Der Blender-glTF-Exporter
  rechnet ``v_gltf = 1 − v_blender`` (der Import zurück). Wer UVs **ohne Blender** direkt in eine GLB schreibt
  (numpy-Schreiber wie ``bausteine_gebaeude``, ``glb_skin.mesh_ersetzen``), muss deshalb ``v`` umdrehen – sonst liegt
  das Bild auf dem Kopf (Holz: Stirnholz-Kacheln statt Maserung, Streifen vertauscht).
- Der Ausgleich steht an **einer** Stelle: ``uv_richtung(uv, von, nach)`` bzw. ``richtung="gltf"`` bei
  ``holz_layout`` / ``holz_atlas`` (Layout gleich in glTF-UV) und ``richtung="gltf"`` bei ``rost_atlas``
  (Regionen in glTF-UV angegeben). Die **Bilder** sind in beiden Richtungen pixelgleich; nur die UV-Zahlen ändern sich.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np


# ----------------------------------------------------------------------------------------------------------------------
# UV-Richtung (siehe Moduldoku): Blender v = 0 unten, glTF v = 0 oben
# ----------------------------------------------------------------------------------------------------------------------
UV_RICHTUNGEN = ("blender", "gltf")


def _richtung_pruefen(richtung):
    if richtung not in UV_RICHTUNGEN:
        raise ValueError(f"UV-Richtung {richtung!r} unbekannt (erlaubt: {', '.join(UV_RICHTUNGEN)})")
    return richtung


def uv_richtung(uv, von="blender", nach="gltf"):
    """UVs zwischen Blender-UV (v = 0 unten) und glTF-UV (v = 0 oben = Bildzeile 0) umrechnen: ``v -> 1 − v``.
    ``uv``: Array (..., 2) oder Liste von (u, v); Rückgabe in derselben Form (Liste bleibt Liste von Tupeln).
    Bei ``von == nach`` unverändert. Für Rechtecke (u0, v0, u1, v1) siehe ``uv_rechteck_richtung``."""
    if _richtung_pruefen(von) == _richtung_pruefen(nach):
        return uv
    if isinstance(uv, np.ndarray):
        out = np.array(uv, dtype=np.float64, copy=True)
        out[..., 1] = 1.0 - out[..., 1]
        return out
    return [(float(u), 1.0 - float(v)) for u, v in uv]


def uv_rechteck_richtung(r, von="blender", nach="gltf"):
    """Rechteck (u0, v0, u1, v1) mit v0 < v1 in die andere UV-Richtung; bleibt geordnet (v0 < v1)."""
    if _richtung_pruefen(von) == _richtung_pruefen(nach):
        return tuple(r)
    u0, v0, u1, v1 = r
    return (u0, 1.0 - v1, u1, 1.0 - v0)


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
    n = np.stack([-gx, gy, np.ones_like(hoehe)], -1)          # +Y (grün) zeigt zur Bildzeile 0 (oben im Bild)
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
# Holz-Atlas: Brettstreifen (Längsholz mit Jahresringen und Fasern) und Stirnholz-Kacheln
# ----------------------------------------------------------------------------------------------------------------------
def holz_layout(streifen=6, stirn=(8, 2), laenge_m=1.2, richtung="blender"):
    """Aufteilung des Holz-Atlas (ohne numpy, auch für den Netzbau): ``streifen`` waagrechte Brettstreifen über die
    volle Breite (Länge ``laenge_m``), darunter ``stirn`` = (Spalten, Zeilen) quadratische Stirnholz-Kacheln. Alle
    Zeilen sind gleich hoch. Im **Bild** liegt Streifen 0 oben (Bildzeile 0), die Stirnholz-Kacheln unten; die Fasern
    laufen entlang u (Bildbreite).

    ``richtung`` (siehe Moduldoku „UV-Konvention“): ``"blender"`` (Vorgabe, wie bisher) = Blender-UV, v = 0 unten,
    Bildzeile 0 = v 1 – für Netze, die über Blender exportiert werden. ``"gltf"`` = UV direkt für ``TEXCOORD_0``
    (v = 0 = Bildzeile 0) – für numpy-Schreiber ohne Blender; dann ist kein eigener v-Ausgleich nötig.
    Rückgabe: {streifen: [(v0, v1)], stirn: [(u0, v0, u1, v1)], laenge_m, breite_m, stirn_m, zeilen, spalten}, je
    Bereich v0 < v1; bei ``richtung="gltf"`` zusätzlich ``richtung``."""
    _richtung_pruefen(richtung)
    sp, zs = int(stirn[0]), int(stirn[1])
    zeilen = int(streifen) + zs
    if streifen < 1 or sp < 1 or zs < 0:
        raise ValueError("holz_layout: streifen >= 1, stirn = (Spalten >= 1, Zeilen >= 0)")
    dz = 1.0 / zeilen
    breite_m = laenge_m * dz                               # Streifenhöhe in Metern bei gleichem Pixelmaß
    st = [(1.0 - (k + 1) * dz, 1.0 - k * dz) for k in range(int(streifen))]
    ki = []
    for r in range(zs):
        v1 = 1.0 - (int(streifen) + r) * dz
        for c in range(sp):
            ki.append((c / sp, v1 - dz, (c + 1) / sp, v1))
    lay = {"streifen": st, "stirn": ki, "laenge_m": float(laenge_m), "breite_m": breite_m,
           "stirn_m": float(laenge_m) / sp, "zeilen": zeilen, "spalten": sp}
    if richtung != "blender":
        lay["streifen"] = [(1.0 - v1, 1.0 - v0) for v0, v1 in st]
        lay["stirn"] = [uv_rechteck_richtung(r, "blender", richtung) for r in ki]
        lay["richtung"] = richtung
    return lay


def _glatt_1d(n, punkte, rng):
    """Glatte 1D-Kurve (n Werte, 0..1) aus ``punkte`` Zufalls-Stützstellen (kubisch geglättet)."""
    k = max(2, int(punkte))
    st = rng.random(k + 3)
    x = np.linspace(0, k, n)
    i = np.floor(x).astype(int)
    t = x - i
    t = t * t * (3 - 2 * t)
    return st[i] * (1 - t) + st[i + 1] * t


def _holz_farben(art, rng):
    """(früh, spät) linear für eine Brett-Art: ``grau`` (verwittert), ``frisch`` (hell, frisch gebrochen)."""
    if art == "frisch":
        frueh, spaet = (206, 184, 142), (170, 136, 94)
    else:
        # verwitterte Fichte: hell graubeige, Spätholz dunkler; je Brett etwas wärmer oder grauer
        w = rng.uniform(0.0, 1.0)
        frueh = tuple(np.array([150, 144, 133]) * (1 - w) + np.array([174, 152, 118]) * w)
        spaet = tuple(np.array([98, 92, 84]) * (1 - w) + np.array([120, 98, 72]) * w)
    hell = rng.uniform(0.86, 1.03) if art != "frisch" else 1.0
    return srgb_zu_linear(np.array(frueh) / 255.0) * hell, srgb_zu_linear(np.array(spaet) / 255.0) * hell


def holz_streifen(w, h, laenge_m, breite_m, seed=1, art="grau", aeste=None, risse=None):
    """Ein Brett (Längsholz, Fasern entlang der Bildbreite) als (rgb, rauheit, hoehe), Bildzeile 0 = oben.
    Fladerschnitt: Jahresringe als Schnitt eines leicht schiefen Stammzylinders mit der Brettfläche (Bögen und
    lange Streifen), dunkle Spätholzlinien, feine Fasern, wenige Äste mit umlaufenden Ringen, Trockenrisse, Schmutz in
    den Kanten. ``art``: grau (verwittert) | frisch."""
    rng = np.random.default_rng(seed)
    x = (np.arange(w) + 0.5) / w * laenge_m
    y = (np.arange(h)[::-1] + 0.5) / h * breite_m            # y nach oben, Zeile 0 oben
    X, Y = np.meshgrid(x, y)
    # Lage der Markröhre (Stammachse) und Abstand zur Brettfläche, entlang des Bretts wandernd
    yc = rng.uniform(-0.12, 0.27) + rng.uniform(-0.05, 0.05) * x / laenge_m + 0.03 * (_glatt_1d(w, 3, rng) - 0.5)
    hc = rng.uniform(0.015, 0.09) + 0.03 * (_glatt_1d(w, 2, rng) - 0.5)
    hc = np.maximum(0.004, hc)
    R = np.sqrt((Y - yc[None, :]) ** 2 + hc[None, :] ** 2)
    R += 0.0016 * (rauschen(h, w, max(1, round(laenge_m / 0.3)), 2, seed + 1, 3) - 0.5)
    n_aeste = int(rng.integers(0, 3)) if aeste is None else int(aeste)
    ast = np.zeros_like(X)
    ast_rand = np.zeros_like(X)
    for _ in range(n_aeste):
        ax, ay = rng.uniform(0.08, laenge_m - 0.08), rng.uniform(0.2, 0.8) * breite_m
        ra = rng.uniform(0.007, 0.016)
        d = np.sqrt(((X - ax) / rng.uniform(1.2, 1.8)) ** 2 + (Y - ay) ** 2)
        R += 0.006 * np.exp(-(d / (ra * 2.8)) ** 2)        # Ringe weichen dem Ast aus
        ast = np.maximum(ast, 1.0 - _glatt(ra * 0.55, ra, d))
        ast_rand = np.maximum(ast_rand, np.exp(-((d - ra) / (ra * 0.25)) ** 2))
    abst = rng.uniform(0.0045, 0.0075)                     # Jahrringbreite (schnell gewachsene Palettenfichte)
    phase = R / (abst * (0.8 + 0.4 * _glatt_1d(w, 4, rng)[None, :]))
    phase += 0.45 * rauschen(h, w, max(1, round(laenge_m / 0.5)), 2, seed + 9, 2)     # ungleich breite Ringe
    fr = phase % 1.0
    spaet = _glatt(0.62, 0.88, fr) * (1.0 - _glatt(0.95, 1.0, fr))
    spaet *= 0.55 + 0.45 * rauschen(h, w, max(1, round(laenge_m / 0.2)), 3, seed + 10, 2)
    faser = rauschen(h, w, max(2, round(laenge_m / 0.4)), max(8, round(breite_m / 0.0015)), seed + 2, 2)
    wolke = rauschen(h, w, max(1, round(laenge_m / 0.35)), 2, seed + 3, 3)
    frueh_c, spaet_c = _holz_farben(art, rng)
    t = np.clip(spaet * (0.75 + 0.5 * faser), 0, 1)[..., None]
    rgb = frueh_c * (1 - t) + spaet_c * t
    rgb = rgb * (0.93 + 0.12 * faser)[..., None] * (0.94 + 0.10 * wolke)[..., None]
    if art != "frisch":
        # Vergrauung in Flecken entlang der Fasern (Regen, Sonne), Gerbstoff-Schlieren etwas brauner
        grau = srgb_zu_linear(np.array([146, 144, 138]) / 255.0)
        g_ = rng.uniform(0.05, 0.4)
        g = (g_ + 0.3 * _glatt(0.35, 0.8, rauschen(h, w, max(1, round(laenge_m / 0.25)), 3, seed + 4, 3)))[..., None]
        # Wasserränder/Schmutzschlieren: wenige große, weiche, dunklere Bereiche
        fleck = _glatt(0.62, 0.85, rauschen(h, w, max(1, round(laenge_m / 0.3)), 2, seed + 8, 3))
        rgb = rgb * (1.0 - 0.18 * fleck)[..., None]
        rgb = rgb * (1 - g) + grau * g * (0.9 + 0.2 * faser)[..., None]
        # Schmutz in den Kanten (Brettränder) und in den Spätholzrillen
        kante = np.minimum(Y, breite_m - Y)
        k = (1.0 - _glatt(0.0, 0.006, kante + 0.002 * (wolke - 0.5)))[..., None]
        rgb *= 1.0 - 0.28 * k
        rgb *= (1.0 - 0.08 * spaet)[..., None]
    astf = srgb_zu_linear(np.array([92, 70, 50] if art != "frisch" else [150, 104, 60]) / 255.0)
    rgb = rgb * (1 - 0.35 * ast_rand[..., None])
    rgb = rgb * (1 - 0.85 * ast[..., None]) + astf * 0.85 * ast[..., None]
    hoehe = 0.00025 * spaet + 0.00005 * (faser - 0.5) + 0.0001 * ast
    n_risse = (int(rng.integers(0, 3)) if art != "frisch" else 0) if risse is None else int(risse)
    for _ in range(n_risse):
        ry = rng.uniform(0.2, 0.8) * breite_m
        x0 = rng.uniform(0, laenge_m * 0.6)
        lg = rng.uniform(0.08, 0.35)
        pfad = ry + 0.002 * (_glatt_1d(w, 6, rng) - 0.5)
        breite_px = breite_m / h * 0.9
        lauf = _glatt(x0, x0 + 0.02, X) * (1 - _glatt(x0 + lg - 0.03, x0 + lg, X))
        r_ = (1.0 - _glatt(0.0, breite_px, np.abs(Y - pfad[None, :]))) * lauf
        rgb *= (1.0 - 0.6 * r_)[..., None]
        hoehe = hoehe - 0.0008 * r_
    rau = np.clip(0.84 + 0.08 * spaet + 0.04 * (faser - 0.5) - (0.1 if art == "frisch" else 0.0), 0.5, 1.0)
    return np.clip(rgb, 0, 1), rau, hoehe


def holz_stirn(s, groesse_m, seed=1, art="grau"):
    """Stirnholz-Kachel (s × s Pixel, ``groesse_m`` Meter): Jahresringe um eine Markröhre (meist außerhalb der Kachel,
    wie am Ende eines Bretts), Spätholzringe, Schwundrisse radial, Sägespuren, dunkler und rauer als Längsholz."""
    rng = np.random.default_rng(seed)
    c = (np.arange(s) + 0.5) / s * groesse_m
    X, Y = np.meshgrid(c, c[::-1])
    cx = rng.uniform(-0.3, 1.3) * groesse_m
    cy = rng.uniform(-1.4, -0.15) * groesse_m if rng.random() < 0.75 else rng.uniform(0.2, 0.8) * groesse_m
    dx, dy = X - cx, Y - cy
    R = np.sqrt(dx * dx + dy * dy) + 0.0012 * (rauschen(s, s, 3, 3, seed + 1, 3) - 0.5)
    abst = rng.uniform(0.0045, 0.0075)
    fr = (R / abst + 0.4 * rauschen(s, s, 2, 2, seed + 4, 2)) % 1.0
    spaet = _glatt(0.62, 0.88, fr) * (1.0 - _glatt(0.95, 1.0, fr))
    frueh_c, spaet_c = _holz_farben(art, rng)
    dunkel = 0.72 if art != "frisch" else 0.9                # Stirnholz saugt Schmutz und Wasser
    rgb = (frueh_c * (1 - spaet[..., None]) + spaet_c * spaet[..., None]) * dunkel
    korn = rauschen(s, s, 40, 40, seed + 2, 2)
    rgb *= (0.9 + 0.2 * korn)[..., None]
    saege = 0.5 + 0.5 * np.cos((X * 0.8 + Y * 0.6) / 0.0016 + 3 * rauschen(s, s, 2, 2, seed + 3, 2))
    rgb *= (0.95 + 0.06 * saege)[..., None]
    hoehe = 0.0002 * spaet + 0.00008 * (saege - 0.5)
    if art != "frisch":
        th = np.arctan2(dy, dx)
        for _ in range(int(rng.integers(1, 3))):
            t0 = np.arctan2(groesse_m / 2 - cy, groesse_m / 2 - cx) + rng.uniform(-0.35, 0.35)
            d = np.abs(np.angle(np.exp(1j * (th - t0)))) * R
            r_mitte = np.sqrt((groesse_m / 2 - cx) ** 2 + (groesse_m / 2 - cy) ** 2) + rng.uniform(-0.03, 0.03)
            r_lg = rng.uniform(0.015, 0.045)
            lauf = _glatt(r_mitte - r_lg, r_mitte - r_lg * 0.6, R) * (1 - _glatt(r_mitte + r_lg * 0.6, r_mitte + r_lg, R))
            riss = (1.0 - _glatt(0.0, groesse_m / s * 1.3, d)) * lauf
            rgb *= (1.0 - 0.5 * riss)[..., None]
            hoehe = hoehe - 0.001 * riss
        schmutz = srgb_zu_linear(np.array([70, 62, 54]) / 255.0)
        m = (0.15 + 0.2 * rauschen(s, s, 3, 3, seed + 6, 3))[..., None]
        rgb = rgb * (1 - m) + schmutz * m
    rau = np.clip(0.92 + 0.05 * korn, 0, 1)
    return np.clip(rgb, 0, 1), rau, hoehe


def holz_atlas(groesse=1024, streifen=6, stirn=(8, 2), laenge_m=1.2, seed=1, frisch=1, richtung="blender"):
    """Holz-Atlas (Layout siehe ``holz_layout``): die ersten ``streifen - frisch`` Streifen sind verwitterte Bretter
    (jedes anders: Ringlage, Farbe, Äste, Risse), die letzten ``frisch`` Streifen helles frisch gebrochenes Holz (für
    Ausbrüche), dazu Stirnholz-Kacheln. Rückgabe wie die übrigen Texturen plus ``layout``; ``kachel_m`` = Meter je
    Bildbreite/-höhe (für die Normalen). ``richtung`` betrifft nur die UV-Zahlen in ``layout`` (die Pixel sind in
    beiden Richtungen gleich)."""
    lay = holz_layout(streifen, stirn, laenge_m)
    W = H = int(groesse)
    zh = H // lay["zeilen"]
    if zh * lay["zeilen"] != H or W % lay["spalten"]:
        raise ValueError("holz_atlas: groesse muss durch Zeilen- und Spaltenzahl teilbar sein")
    rgb = np.zeros((H, W, 3))
    rau = np.zeros((H, W))
    hoehe = np.zeros((H, W))
    for k in range(int(streifen)):
        art = "frisch" if k >= int(streifen) - int(frisch) else "grau"
        c, r, hh = holz_streifen(W, zh, laenge_m, lay["breite_m"], seed=seed * 101 + k * 7, art=art)
        rgb[k * zh:(k + 1) * zh], rau[k * zh:(k + 1) * zh], hoehe[k * zh:(k + 1) * zh] = c, r, hh
    tw = W // lay["spalten"]
    for i, (u0, v0, u1, v1) in enumerate(lay["stirn"]):
        r0 = int(round((1.0 - v1) * H))
        c0 = int(round(u0 * W))
        c, r, hh = holz_stirn(tw, lay["stirn_m"], seed=seed * 211 + i * 13, art="grau")
        rgb[r0:r0 + zh, c0:c0 + tw], rau[r0:r0 + zh, c0:c0 + tw], hoehe[r0:r0 + zh, c0:c0 + tw] = c, r, hh
    return {"name": "holz", "rgb": rgb, "rauheit": rau, "metall": np.zeros((H, W)), "hoehe": hoehe,
            "kachel_m": (laenge_m, laenge_m * H / W),
            "layout": lay if richtung == "blender" else holz_layout(streifen, stirn, laenge_m, richtung)}


# ----------------------------------------------------------------------------------------------------------------------
# Rost-Atlas: lackierter Stahl mit Rost aus Gründen (Schweißpunkte, Kanten, Bodennähe, Laufspuren)
# ----------------------------------------------------------------------------------------------------------------------
def _bilinear(feld, py, px):
    """Feld an Bruchteil-Pixeln (py, px) abtasten (periodisch)."""
    h, w = feld.shape
    y0, x0 = np.floor(py).astype(int), np.floor(px).astype(int)
    ty, tx = py - y0, px - x0
    y0, x0 = y0 % h, x0 % w
    y1, x1 = (y0 + 1) % h, (x0 + 1) % w
    return (feld[y0, x0] * (1 - tx) + feld[y0, x1] * tx) * (1 - ty) + (feld[y1, x0] * (1 - tx) + feld[y1, x1] * tx) * ty


def _organisch(h, w, fx, fy, seed, oktaven=5, verzug=0.6):
    """Verzerrtes Mehrskalen-Rauschen (Domain-Warping): weiche, unregelmäßige Flecken ohne Raster- oder Blockform."""
    basis = rauschen(h, w, fx, fy, seed, oktaven)
    wx = (rauschen(h, w, max(1, fx // 2), max(1, fy // 2), seed + 1, 3) - 0.5) * verzug * w / max(fx, 1)
    wy = (rauschen(h, w, max(1, fx // 2), max(1, fy // 2), seed + 2, 3) - 0.5) * verzug * h / max(fy, 1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    return _bilinear(basis, yy + wy, xx + wx)


def _abwaerts(quelle, laenge_px, seed):
    """Laufspuren: Quelle nach unten (Bildzeile wächst) verschmieren, mit je Spalte schwankender Lauflänge und
    feinen Rinnsalen (Spur wird schmaler und lückig)."""
    h, w = quelle.shape
    rng = np.random.default_rng(seed)
    lg = laenge_px * (0.4 + 1.2 * _glatt_1d(w, max(4, w // 12), rng))
    abfall = np.exp(-1.0 / np.maximum(lg, 1.0))
    rinne = _glatt(0.35, 0.75, rauschen(h, w, max(2, w // 6), 3, seed + 1, 2))
    out = np.zeros_like(quelle)
    lauf = np.zeros(w)
    for r in range(h):
        lauf = np.maximum(quelle[r], lauf * abfall)
        out[r] = lauf
    return out * (0.35 + 0.65 * rinne)


def rost_atlas(regionen, groesse=1024, seed=1, stahl_srgb=(120, 126, 130), dunkel_srgb=(59, 62, 67), staerke=1.0,
               metall=(0.55, 0.45, 0.15), rauheit=(0.5, 0.7, 0.92), richtung="blender"):
    """Atlas für lackierten/verzinkten Stahl mit Rost (z. B. Gitterboxen, Geländer, Rahmen). Jede Region ist eine
    planare Projektion einer Wand oder Deckfläche; Pixel kennen dadurch ihre Lage im Modell (Meter).

    regionen: Liste von dicts mit
      ``uv`` (u0, v0, u1, v1) Blender-UV (bei ``richtung="gltf"``: glTF-UV, v = 0 oben), ``groesse_m`` (Breite a,
      Höhe b), ``schwerkraft`` (b ist die Höhe über dem Boden: Rost unten stärker, Laufspuren nach unten), ``dunkel`` [(a0, b0, a1, b1)] dunkel lackierte Bereiche,
      ``schweiss`` [(a, b)] Schweißpunkte (Rost sammelt sich dort, nicht an jedem), ``kanten`` [(a0, b0, a1, b1)]
      Kanten/Stöße als Strecken (Rost am Stoß, abschnittsweise), ``scheuer`` [(a0, b0, a1, b1)] Flächen mit
      Scheuerstellen (Stapeln: blankes Metall mit Rostkern, länglich), ``boden_b`` Höhe des Bodens (Standard 0),
      ``grundrost`` 0..1 zusätzlicher Flächenrost (z. B. Unterseiten in Bodennähe).
    Rost entsteht nur aus diesen Gründen plus wenigen weichen Flecken in Bodennähe; Ränder sind verzerrtes Rauschen
    (organisch, keine Blöcke), Laufspuren laufen weich aus. Rückgabe wie die übrigen Texturen (``metall`` je Pixel)."""
    W = H = int(groesse)
    rng = np.random.default_rng(seed)
    stahl = srgb_zu_linear(np.asarray(stahl_srgb, float) / 255.0)
    dunkel_c = srgb_zu_linear(np.asarray(dunkel_srgb, float) / 255.0)
    rost_d = srgb_zu_linear(np.array([62, 36, 24]) / 255.0)
    rost_o = srgb_zu_linear(np.array([140, 72, 34]) / 255.0)
    rost_l = srgb_zu_linear(np.array([118, 70, 42]) / 255.0)
    blank = srgb_zu_linear(np.array([146, 148, 150]) / 255.0)
    rgb = np.ones((H, W, 3)) * stahl
    met = np.full((H, W), metall[0])
    rau = np.full((H, W), rauheit[0])
    hoehe = np.zeros((H, W))
    _richtung_pruefen(richtung)
    for ri, reg in enumerate(regionen):
        u0, v0, u1, v1 = uv_rechteck_richtung(reg["uv"], richtung, "blender")
        c0, c1 = int(round(u0 * W)), int(round(u1 * W))
        r0, r1 = int(round((1 - v1) * H)), int(round((1 - v0) * H))
        w, h = max(1, c1 - c0), max(1, r1 - r0)
        A, B = float(reg["groesse_m"][0]), float(reg["groesse_m"][1])
        a = (np.arange(w) + 0.5) / w * A
        b = (np.arange(h)[::-1] + 0.5) / h * B                 # Zeile 0 = oben
        AA, BB = np.meshgrid(a, b)
        sd = seed * 1009 + ri * 31
        fx, fy = max(2, int(round(A / 0.12))), max(2, int(round(B / 0.12)))
        org = _organisch(h, w, fx, fy, sd)
        mittel = _organisch(h, w, fx * 3, fy * 3, sd + 5, 3)
        fein = rauschen(h, w, max(4, int(A / 0.008)), max(4, int(B / 0.008)), sd + 7, 2)
        # Lack: Grundton, dunkle Bereiche, leichte Wolken
        dm = np.zeros((h, w))
        for (a0, b0, a1, b1) in reg.get("dunkel", []):
            dm = np.maximum(dm, ((AA >= a0) & (AA <= a1) & (BB >= b0) & (BB <= b1)).astype(float))
        lack = stahl * (1 - dm[..., None]) + dunkel_c * dm[..., None]
        lack = lack * (0.93 + 0.1 * mittel)[..., None] * (0.97 + 0.06 * fein)[..., None]
        m_lack = metall[0] * (1 - dm) + metall[1] * dm
        r_lack = rauheit[0] * (1 - dm) + rauheit[1] * dm
        # Schweißpunkte: an jedem Punkt ein kleiner Hof; ob er rostet, entscheidet ein organisches Feld (Gruppen von
        # Knoten rosten zusammen, unten häufiger) – keine gleichmäßigen Punktraster
        schw = np.zeros((h, w))
        px_m = w / A
        for (sa, sb) in reg.get("schweiss", []):
            rad = rng.uniform(0.005, 0.012) * (1.0 + 0.8 * rng.random() ** 3)
            if rng.random() < 0.45:                              # nicht jeder Knoten rostet
                continue
            ci, cj = int((sa / A) * w), int((1 - sb / B) * h)
            k = int(rad * 7 * px_m) + 2
            ia, ib = max(0, ci - k), min(w, ci + k + 1)
            ja, jb = max(0, cj - k), min(h, cj + k + 1)
            if ia >= ib or ja >= jb:
                continue
            db = BB[ja:jb, ia:ib] - sb
            db = np.where(db < 0, db * rng.uniform(0.3, 0.55), db * 1.3)   # Rost zieht am Draht nach unten
            d = np.sqrt((AA[ja:jb, ia:ib] - sa) ** 2 + db ** 2)
            d = d * (0.6 + 0.8 * fein[ja:jb, ia:ib])
            schw[ja:jb, ia:ib] = np.maximum(schw[ja:jb, ia:ib], rng.uniform(0.6, 1.0) * np.exp(-(d / rad) ** 2))
        gruppe = _glatt(0.42, 0.72, org)
        quelle = schw * gruppe * 1.1
        # Kanten/Stöße: abschnittsweise Rost, wo der Lack an der Kante bricht
        for (a0, b0, a1, b1) in reg.get("kanten", []):
            la, lb = a1 - a0, b1 - b0
            ln = max(1e-6, (la * la + lb * lb) ** 0.5)
            t = np.clip(((AA - a0) * la + (BB - b0) * lb) / (ln * ln), 0, 1)
            d = np.sqrt((AA - (a0 + t * la)) ** 2 + (BB - (b0 + t * lb)) ** 2)
            abschnitt = _glatt(0.5, 0.75, mittel) * (0.4 + 0.6 * gruppe)
            quelle = np.maximum(quelle, np.exp(-(d / 0.008) ** 2) * abschnitt * 0.9)
        rost = quelle * 0.9
        if reg.get("schwerkraft"):
            bb0 = float(reg.get("boden_b", 0.0))
            unten = 1.0 - _glatt(0.10, 0.40, BB - bb0 + 0.14 * (org - 0.5))
            rost = rost + 0.5 * unten * _glatt(0.4, 0.7, org) + 0.25 * unten * schw
        # wenige weiche Flecken mit Grund-Wahrscheinlichkeit (Regen sammelt sich auf waagrechten Teilen)
        rost = rost + 0.5 * _glatt(0.76, 0.9, org) * _glatt(0.45, 0.75, mittel)
        rost = rost + float(reg.get("grundrost", 0.0)) * _glatt(0.3, 0.7, org)
        rost = _glatt(0.34, 0.64, rost + 0.18 * (fein - 0.5) + 0.12 * (mittel - 0.5)) * staerke
        rost = np.clip(rost, 0, 1)
        lauf = np.zeros((h, w))
        if reg.get("schwerkraft"):
            lauf = _abwaerts(rost * _glatt(0.3, 0.7, rost), 0.2 * h / B, sd + 11)
            lauf = np.clip(lauf * 0.9 - rost, 0, 1)
        hof = np.clip(_glatt(0.1, 0.4, rost + 0.15 * (mittel - 0.5)) - rost, 0, 1)   # Lack unterwandert, bräunlich
        mo = (mittel ** 1.6)[..., None]                       # überwiegend braun, Orange nur in frischen Kernen
        farbe_rost = rost_d * (1 - mo) + rost_o * mo
        farbe_rost = farbe_rost * (0.8 + 0.4 * fein)[..., None]
        c = lack * (1 - 0.35 * hof[..., None]) + rost_l * 0.35 * hof[..., None]
        c = c * (1 - 0.65 * lauf[..., None]) + rost_l * 0.65 * lauf[..., None]
        m = m_lack * (1 - 0.5 * lauf) + metall[2] * 0.5 * lauf
        r = r_lack * (1 - 0.6 * lauf) + rauheit[2] * 0.6 * lauf
        # Scheuerstellen: blankes Metall, länglich, mit Rostkern
        for (a0, b0, a1, b1) in reg.get("scheuer", []):
            for _ in range(int(rng.integers(1, 3))):
                lang = (a1 - a0) >= (b1 - b0)
                ma, mb = rng.uniform(a0, a1), rng.uniform(b0, b1)
                la_ = rng.uniform(0.04, 0.12)
                q = (((AA - ma) / (la_ if lang else (b1 - b0) * 0.25)) ** 2 +
                     ((BB - mb) / ((b1 - b0) * 0.25 if lang else la_)) ** 2)
                q = q * (0.7 + 0.6 * mittel)
                s_ = np.exp(-q * 2.5)
                kern = _glatt(0.55, 0.85, s_ * (0.7 + 0.6 * fein))
                bl = _glatt(0.25, 0.55, s_ * (0.6 + 0.8 * fein)) * 0.8
                c = c * (1 - bl[..., None]) + blank * (0.85 + 0.3 * fein)[..., None] * bl[..., None]
                m = m * (1 - bl) + 0.9 * bl
                r = r * (1 - bl) + 0.35 * bl
                rost = np.maximum(rost, kern * 0.8)
        c = c * (1 - rost[..., None]) + farbe_rost * rost[..., None]
        m = m * (1 - rost) + metall[2] * rost
        r = r * (1 - rost) + rauheit[2] * rost
        hz = 0.0003 * rost * (0.5 + fein) - 0.0002 * hof
        rgb[r0:r0 + h, c0:c0 + w] = c
        met[r0:r0 + h, c0:c0 + w] = m
        rau[r0:r0 + h, c0:c0 + w] = r
        hoehe[r0:r0 + h, c0:c0 + w] = hz
    return {"name": "rost_atlas", "rgb": np.clip(rgb, 0, 1), "rauheit": np.clip(rau, 0, 1), "metall": np.clip(met, 0, 1),
            "hoehe": hoehe, "kachel_m": (2.0, 2.0)}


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
