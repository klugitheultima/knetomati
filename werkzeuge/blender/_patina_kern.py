"""Gemeinsamer Rechenkern für Abnutzung und Verschmutzung (nur numpy, ohne bpy).

Hier liegen die Hilfen, die es vorher doppelt gab (``abnutzung.py`` und ``verschmutzung.py``):

- ``wertrauschen`` / ``rauschen``: glattes 3D-Wertrauschen, fraktal mit gedrehten Oktaven. Zwei Arten, damit
  vorhandene Modelle bei erneutem Rechnen exakt gleich aussehen:
  ``art="quintisch"`` (Standard, Glättung 6t⁵−15t⁴+10t³, Hash wie bisher in ``abnutzung``) und
  ``art="kubisch"`` (Glättung 3t²−2t³, Hash wie bisher in ``verschmutzung``).
- ``scharfe_kanten``: scharfe Kanten eines Netzes, getrennt in konvex (Außenkante: Abrieb) und konkav (Innenecke:
  Schmutz). Optional werden Eckpunkte gleicher Lage vorher zusammengelegt (glTF-Netze sind an harten Kanten
  getrennt; Stöße zwischen Teilnetzen zählen dann mit).
- ``abstand_zu_strecken``: kleinster Abstand je Punkt zu Kantenstrecken, nach oben begrenzt (Hüllquader-Vorfilter).

Die alten Namen in ``abnutzung`` und ``verschmutzung`` sind dünne Weiterleitungen hierher und liefern dieselben
Werte wie vorher. Koordinaten: Dateiachsen (glTF), **Y oben**.
"""
from __future__ import annotations

import math

import numpy as np

# Hash-Konstanten je Rauschart: (Faktor z, Faktor Mischschritt). x/y/seed-Faktoren sind gleich.
_HASH = {"quintisch": (2147483647, 1274126177), "kubisch": (1274126177, 1103515245)}
RAUSCHARTEN = tuple(_HASH)


def hash01(ix, iy, iz, seed, art="quintisch"):
    """Ganzzahliger Hash je Gitterpunkt -> 0..1 (uint32-Arithmetik, deterministisch)."""
    fz, fm = _HASH[art]
    ix, iy, iz = (np.asarray(v).astype(np.int64) for v in (ix, iy, iz))
    h = (ix * 374761393 + iy * 668265263 + iz * fz + int(seed) * 974634521) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * fm) & 0xFFFFFFFF
    h = h ^ (h >> 16)
    return (h & 0xFFFFFF).astype(np.float64) / float(0xFFFFFF)


def _glatt(t, art):
    if art == "kubisch":
        return t * t * (3 - 2 * t)
    return t * t * t * (t * (t * 6 - 15) + 10)


def wertrauschen(p, seed=0, art="quintisch"):
    """Glattes 3D-Wertrauschen 0..1 an Punkten p (N, 3), Gitterweite 1."""
    if art not in _HASH:
        raise ValueError(f"unbekannte Rauschart {art!r} (erlaubt: {', '.join(RAUSCHARTEN)})")
    p = np.asarray(p, dtype=np.float64).reshape(-1, 3)
    i = np.floor(p)
    f = p - i
    i = i.astype(np.int64)
    u = _glatt(f, art)
    out = np.zeros(len(p))
    for dx in (0, 1):
        wx = u[:, 0] if dx else 1 - u[:, 0]
        for dy in (0, 1):
            wy = u[:, 1] if dy else 1 - u[:, 1]
            for dz in (0, 1):
                wz = u[:, 2] if dz else 1 - u[:, 2]
                out = out + wx * wy * wz * hash01(i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz, seed, art)
    return out


def _drehung(a, b, c):
    ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
    rx = np.array([[1, 0, 0], [0, ca, -sa], [0, sa, ca]])
    ry = np.array([[cb, 0, sb], [0, 1, 0], [-sb, 0, cb]])
    rz = np.array([[cc, -sc, 0], [sc, cc, 0], [0, 0, 1]])
    return rz @ ry @ rx


# Jede Oktave gedreht, damit das Wertrauschen keine achsparallelen Kanten zeigt
DREHUNGEN = [_drehung(0.0, 0.0, 0.0), _drehung(0.61, 0.37, 0.83), _drehung(-0.42, 0.95, 0.27),
             _drehung(1.13, -0.58, 0.71), _drehung(0.33, 1.21, -0.92), _drehung(-1.02, 0.44, 1.37)]


def rauschen(p, skala=1.0, seed=0, oktaven=4, streckung=(1.0, 1.0, 1.0), art="quintisch"):
    """Fraktales Rauschen 0..1 (Summe von Oktaven, um 0,5 verteilt).

    skala:     Merkmale je Meter (alle Achsen).
    streckung: Faktor je Achse, z. B. (1, 0.12, 1) = senkrechte Schlieren. Frequenz je Achse = skala × streckung.
    oktaven:   1 = einfaches Wertrauschen; jede weitere Oktave doppelte Frequenz, halbe Amplitude, gedreht.
    art:       ``"quintisch"`` oder ``"kubisch"`` (siehe Modulbeschreibung)."""
    p = np.asarray(p, dtype=np.float64).reshape(-1, 3) * (np.asarray(streckung, dtype=np.float64) * float(skala))
    summe, amp, norm = 0.0, 1.0, 0.0
    for o in range(int(oktaven)):
        q = p @ DREHUNGEN[o % len(DREHUNGEN)].T if o else p
        summe = summe + amp * wertrauschen(q * (2.0 ** o) + 17.31 * o, seed + 101 * o, art)
        norm += amp
        amp *= 0.5
    return summe / norm


# ----------------------------------------------------------------------------------------------------------------------
# Kanten
# ----------------------------------------------------------------------------------------------------------------------
def scharfe_kanten(pos, tris=None, winkel_grad=30.0, genau=None, getrennt=True):
    """Scharfe Kanten eines Dreiecksnetzes als Strecken.

    pos, tris: Eckpunkte (N, 3) und Dreiecke (T, 3) – oder ``tris=None`` und ``pos`` als Dreiecke (T, 3, 3).
    genau:     Eckpunkte mit gleicher Lage (auf ``genau`` m gerundet) zusammenlegen; None = Indizes wie gegeben.
    Scharf ist eine Kante mit nur einer Fläche (Rand oder Stoß an ein anderes Teil) oder deren Flächen sich in der
    Normale um mehr als ``winkel_grad`` unterscheiden (verglichen mit der ersten Fläche der Kante). Ebene Teilungen
    zählen nicht. Konvex = die zweite Fläche liegt hinter der Ebene der ersten (Außenkante); Randkanten zählen als
    konvex.

    Rückgabe: ``(konvex, konkav)`` je (K, 2, 3), oder bei ``getrennt=False`` alle Strecken in einem Array."""
    if tris is None:
        T = np.asarray(pos, dtype=np.float64).reshape(-1, 3, 3)
        pos = T.reshape(-1, 3)
        tris = np.arange(len(pos)).reshape(-1, 3)
    pos = np.asarray(pos, dtype=np.float64).reshape(-1, 3)
    tris = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
    leer = np.zeros((0, 2, 3))
    if len(tris) == 0:
        return (leer, leer) if getrennt else leer
    if genau:
        q = np.round(pos / float(genau)).astype(np.int64)
        _, erst, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
        pos = pos[erst]
        tris = inv.reshape(-1)[tris]
    a, b, c = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n, axis=1)
    gut = ln > 1e-12
    tris, n = tris[gut], n[gut] / ln[gut][:, None]
    mitte = (a[gut] + b[gut] + c[gut]) / 3
    if len(tris) == 0:
        return (leer, leer) if getrennt else leer
    e = np.sort(tris[:, [[0, 1], [1, 2], [2, 0]]], axis=2).reshape(-1, 2)
    fi = np.repeat(np.arange(len(tris)), 3)
    ek, inv = np.unique(e, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    anzahl = np.bincount(inv, minlength=len(ek))
    # erste und zweite Fläche je Kante (in Flächenreihenfolge)
    ordnung = np.lexsort((fi, inv))
    inv_s, fi_s = inv[ordnung], fi[ordnung]
    start = np.searchsorted(inv_s, np.arange(len(ek)))
    erst = fi_s[start]
    zweit = fi_s[np.minimum(start + 1, len(fi_s) - 1)]
    dots = (n[fi] * n[erst[inv]]).sum(1)
    mind = np.ones(len(ek))
    np.minimum.at(mind, inv, dots)
    scharf = (anzahl == 1) | (mind < math.cos(math.radians(winkel_grad)))
    konvex = (anzahl == 1) | ((n[erst] * (mitte[zweit] - mitte[erst])).sum(1) < 0)
    seg = np.stack([pos[ek[:, 0]], pos[ek[:, 1]]], axis=1)
    if not getrennt:
        return seg[scharf]
    return seg[scharf & konvex], seg[scharf & ~konvex]


def abstand_zu_strecken(p, strecken, grenze=1.0, block=4096):
    """Kleinster Abstand jedes Punkts (N, 3) zu Strecken (K, 2, 3), höchstens ``grenze`` (darüber -> ``grenze``).
    Strecken werden je Punktblock per Hüllquader vorgefiltert, damit auch große Mengen schnell gehen."""
    p = np.asarray(p, dtype=np.float64).reshape(-1, 3)
    out = np.full(len(p), float(grenze))
    s = np.asarray(strecken, dtype=np.float64).reshape(-1, 2, 3)
    if len(s) == 0 or len(p) == 0:
        return out
    a, ab = s[:, 0], s[:, 1] - s[:, 0]
    lo = np.minimum(s[:, 0], s[:, 1]) - grenze
    hi = np.maximum(s[:, 0], s[:, 1]) + grenze
    l2 = np.maximum((ab * ab).sum(1), 1e-18)
    for k in range(0, len(p), block):
        q = p[k:k + block]
        sel = np.nonzero(np.all(hi >= q.min(0), axis=1) & np.all(lo <= q.max(0), axis=1))[0]
        if len(sel) == 0:
            continue
        best = out[k:k + block].copy()
        for i in range(0, len(sel), 64):
            j = sel[i:i + 64]
            t = np.clip(((q[:, None, :] - a[j][None]) * ab[j][None]).sum(2) / l2[j][None], 0.0, 1.0)
            nah = a[j][None] + t[..., None] * ab[j][None]
            best = np.minimum(best, np.linalg.norm(q[:, None, :] - nah, axis=2).min(1))
        out[k:k + block] = best
    return out


# ----------------------------------------------------------------------------------------------------------------------
# Farbraum: Texturen werden als 8-Bit-sRGB gespeichert, gerechnet wird linear
# ----------------------------------------------------------------------------------------------------------------------


def linear_zu_srgb(c):
    """Linear 0..1 -> sRGB 0..1 (IEC 61966-2-1)."""
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def srgb_zu_linear(s):
    """sRGB 0..1 -> linear 0..1 (so liest eine Engine eine sRGB-Grundfarbtextur)."""
    s = np.clip(np.asarray(s, dtype=np.float64), 0.0, 1.0)
    return np.where(s <= 0.04045, s / 12.92, np.power((s + 0.055) / 1.055, 2.4))


def srgb8(c):
    """Linear 0..1 -> 8-Bit-sRGB (gerundet), wie es in einer PNG-Grundfarbtextur steht."""
    return np.round(linear_zu_srgb(c) * 255).astype(np.uint8)


def neutral_gespeichert(neutral):
    """Neutralwert einer Grundfarbtextur, wie er nach dem Speichern als 8-Bit-sRGB wirklich gelesen wird.

    Gibt ``(code, linear)`` zurück: ``code`` = kleinster 8-Bit-sRGB-Wert, dessen linearer Wert **mindestens**
    ``neutral`` ist (aufgerundet, damit ein daraus berechneter Faktor ``alt / linear`` nie über ``alt / neutral``
    liegt), ``linear`` = dessen linearer Wert. Beispiel: 0,5 linear -> sRGB 188 -> 0,5029 linear."""
    n = float(np.clip(neutral, 0.0, 1.0))
    code = int(np.clip(math.ceil(float(linear_zu_srgb(n)) * 255 - 1e-6), 0, 255))
    lin = float(srgb_zu_linear(code / 255))
    if lin < n - 1e-12 and code < 255:          # Rundungsschutz
        code += 1
        lin = float(srgb_zu_linear(code / 255))
    return code, lin
