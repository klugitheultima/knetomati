"""Putz-Textur für Gebäude (Fassade außen, Innenwände, Decke, Dielenboden) – EIN Bild bis 1024², reiner numpy-Rechenteil.

Der Gebäude-Baukasten (``bausteine_gebaeude.py``, Plan-Schlüssel ``fassade``) legt alle Putzflächen eines Hauses als
Inseln in einen gemeinsamen Atlas: die Außenwände, ausgewählte Ausbruchstellen mit freigelegtem Ziegel in höherer
Auflösung (``feld``), die Innenwände und die Decke in geringerer Auflösung. Jede Insel ist eine Ebene mit eigenen
Koordinaten (s waagerecht, y oben, Meter); die Farbe wird je Texel aus der Weltlage berechnet. Darum passen Kanten
zwischen Inseln und LOD-Stufen zusammen, und LOD1 nutzt dasselbe Bild.

**Kein Fleck ohne Grund** (wie ``patina``): Jede Spur hat eine Ursache aus dem Plan.

| Spur | Ursache |
|---|---|
| Feuchtezone mit Salzrand, Spritzschmutz | Boden, Sockel, Fallrohr-Auslauf |
| Laufspuren (grau) | Fensterbank (ganze Breite schwach, Enden stark), Ortgang |
| Laufspuren (nass, breit) | Dachrinne: Überlauf an Stößen, am Auslauf und an den Enden |
| Rostläufer | Fallrohrschellen |
| Staubband | unter dem Dachüberstand (kein Regen wäscht ab) |
| abgeplatzter Putz mit Ziegel | unter Fensterbank, an der Türlaibung, Spritzwasserzone, Ecke oben (``felder``) |
| flache Abplatzer (nur Oberputz) | übrige Gründe derselben Liste, Hauskanten unten |
| Risse | Ecken von Fenster- und Türöffnungen |
| Griffspuren | neben der Türlaibung, am Lichtschalter |
| innen: Schattenbilder, Wasserfleck | entfernte Möbel/Bild, undichtes Dach |
| Dielenboden: Laufweg, Schmutz und Laub an den Türen, Staub an den Wänden | Weg Eingang → Hoftür, offene Türen |

Farbregel (glTF, Godot): Material mit dieser Textur hat ``baseColorFactor = 1`` und COLOR_0 neutral; die ganze Alterung
steht im Bild.
"""
from __future__ import annotations

import io
import math

import numpy as np

import _patina_kern as K

# Grundfarben linear
PUTZ_AUSSEN = (0.479, 0.412, 0.296)      # = Materialplatz Plaster (#b8ab94), Laibungen passen dazu
PUTZ_INNEN = (0.56, 0.53, 0.46)          # gekalkt, vergilbt
UNTERPUTZ = (0.26, 0.235, 0.195)         # grauer Grobputz unter dem Oberputz
MOERTEL = (0.30, 0.28, 0.24)
ZIEGEL = (0.21, 0.068, 0.036)
SCHMUTZ = (0.46, 0.42, 0.35)             # Faktor (Multiplikation)
NASS = (0.62, 0.62, 0.56)
ROST = (0.95, 0.62, 0.40)

STANDARD = {"groesse": 1024, "rand_px": 8, "dichte_innen": 0.45, "dichte_feld": 2.6}


# ----------------------------------------------------------------------------------------------------------------------
# Atlas
# ----------------------------------------------------------------------------------------------------------------------
def atlas_planen(inseln: dict, groesse=1024, rand_px=8) -> dict:
    """Inseln {key: {"s": (lo, hi), "y": (lo, hi), "dichte": f}} in ein Quadrat packen (Regalverfahren).
    Gleiche Grunddichte k (Texel je Meter) für alle, je Insel mal ``dichte``; k so groß wie möglich.
    Rückgabe {key: {"x0", "y0", "k", "w", "h"}} in Pixeln (y0 = Zeile von oben) und ``_k``."""
    keys = sorted(inseln, key=lambda q: str(q))
    if not keys:
        return {"_k": 0.0}

    def packen(k):
        plaetze, x, y, zeile = {}, 0, 0, 0
        maße = []
        for q in keys:
            i = inseln[q]
            kk = k * float(i.get("dichte", 1.0))
            w = int(math.ceil((i["s"][1] - i["s"][0]) * kk)) + 2 * rand_px
            h = int(math.ceil((i["y"][1] - i["y"][0]) * kk)) + 2 * rand_px
            maße.append((h, w, q, kk))
        maße.sort(key=lambda m: (-m[0], -m[1], str(m[2])))
        for h, w, q, kk in maße:
            if w > groesse:
                return None
            if x + w > groesse:
                x, y, zeile = 0, y + zeile, 0
            if y + h > groesse:
                return None
            plaetze[q] = {"x0": x + rand_px, "y0": y + rand_px, "k": kk, "w": w - 2 * rand_px, "h": h - 2 * rand_px}
            x += w
            zeile = max(zeile, h)
        return plaetze

    lo, hi = 1.0, 4096.0
    best = None
    for _ in range(40):
        mid = (lo + hi) / 2
        r = packen(mid)
        if r is None:
            hi = mid
        else:
            lo, best = mid, r
    if best is None:
        raise ValueError("Atlas: Inseln passen nicht in die Textur")
    best["_k"] = lo
    return best


def uv(insel: dict, platz: dict, groesse, s, y):
    """Atlas-UV (glTF: v von oben) für Insel-Koordinaten s, y (Meter)."""
    s = np.asarray(s, float)
    y = np.asarray(y, float)
    col = platz["x0"] + (s - insel["s"][0]) * platz["k"]
    row = platz["y0"] + (insel["y"][1] - y) * platz["k"]
    return np.c_[col / groesse, row / groesse]


# ----------------------------------------------------------------------------------------------------------------------
# Rauschen-Helfer
# ----------------------------------------------------------------------------------------------------------------------
def _rs(p, freq, seed, oktaven=2):
    """Gestrecktes Rauschen 0..1 ohne Drehung der Oktaven (Schlieren bleiben senkrecht)."""
    p = np.asarray(p, float) * np.asarray(freq, float)
    s, a, n = 0.0, 1.0, 0.0
    for o in range(oktaven):
        s = s + a * K.wertrauschen(p * (2.0 ** o) + 31.7 * o, seed + 57 * o)
        n += a
        a *= 0.5
    return s / n


def _sst(a, b, x):
    """smoothstep von a nach b (a > b erlaubt)."""
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _mix(c, ziel, t):
    t = np.asarray(t, float)[..., None]
    return c * (1 - t) + np.asarray(ziel, float) * t


def _mul(c, faktor, t):
    """Farbe mit einem Faktor (RGB) teilweise multiplizieren."""
    t = np.asarray(t, float)[..., None]
    return c * (1 - t + t * np.asarray(faktor, float))


def _hash2(a, b, seed):
    return K.hash01(a, b, np.zeros_like(a), seed)


def _strecke_abstand(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    l2 = max(dx * dx + dy * dy, 1e-12)
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / l2, 0, 1)
    return np.hypot(px - (ax + t * dx), py - (ay + t * dy))


# ----------------------------------------------------------------------------------------------------------------------
# Bausteine der Bemalung
# ----------------------------------------------------------------------------------------------------------------------
def ziegel(S, Y, by, texel, seed, P=None):
    """Läuferverband (NF 240 × 71 mm, Fuge 11 mm). Rückgabe Farbe (N, 3) und Fugenmaske 0..1."""
    h, L, fuge = 0.0833, 0.25, 0.011
    yy = Y - by
    row = np.floor(yy / h)
    off = (row % 2) * L / 2
    sx = S + off
    col = np.floor(sx / L)
    fy = yy - row * h
    fx = sx - col * L
    dj = np.minimum(np.minimum(fy, h - fy), np.minimum(fx, L - fx))
    aa = max(texel * 0.6, 1e-4)
    fm = _sst(fuge / 2 - aa, fuge / 2 + aa, dj)          # 0 = Fuge, 1 = Stein
    hb = _hash2(row.astype(np.int64), col.astype(np.int64), seed)
    hb2 = _hash2(row.astype(np.int64) + 7, col.astype(np.int64) - 3, seed + 1)
    stein = np.asarray(ZIEGEL)[None, :] * (0.7 + 0.6 * hb)[:, None]
    stein = _mix(stein, (0.16, 0.085, 0.06), 0.5 * _hash2(row.astype(np.int64) - 5, col.astype(np.int64) + 2,
                                                           seed + 2))
    gebrannt = hb2 > 0.86                                   # einzelne dunkel gebrannte Steine
    stein[gebrannt] *= np.array([0.55, 0.6, 0.75])
    hell = hb2 < 0.1
    stein[hell] *= np.array([1.25, 1.45, 1.4])
    if P is not None:
        stein *= (0.86 + 0.28 * K.rauschen(P, 55.0, seed + 3, 2))[:, None]
    stein *= (0.80 + 0.20 * _sst(0.0, 0.012, dj - fuge / 2))[:, None]      # Kanten abgewittert
    moertel = np.asarray(MOERTEL)[None, :] * (0.55 + 0.2 * (hb2[:, None] if P is None else
                                                             K.rauschen(P, 80.0, seed + 5, 2)[:, None]))
    return stein * fm[:, None] + moertel * (1 - fm[:, None]), fm


def _ausbruch_r(S, Y, P, f, seed):
    """Abstandsmaß einer Ausbruchstelle: < 1 innen. Unregelmäßiger, zackiger Rand (Putz bricht in Schollen)."""
    u = (S - f["s"]) / (f["b"] / 2)
    v = (Y - f["y"]) / (f["h"] / 2)
    r = (np.abs(u) ** 2.0 + np.abs(v) ** 2.0) ** 0.5
    r = r + 0.42 * (K.rauschen(P, 2.6, seed, 1) - 0.5) + 0.24 * (K.rauschen(P, 7.5, seed + 1, 1) - 0.5) \
        + 0.12 * (K.rauschen(P, 22.0, seed + 2, 1) - 0.5)
    return r


def ausbruch(c, S, Y, P, f, texel, seed, by, u3):
    """Abgeplatzter Putz: grauer Grobputz, bei ``tief`` ganze Ziegel freigelegt (Kontur folgt den Fugen, wie
    abfallende Putzschollen), Schatten unter der oberen Putzkante, heller Bruchrand, feuchter Hof."""
    bx = 0.8 * max(f["b"], f["h"]) + 0.12
    m = (np.abs(S - f["s"]) < bx) & (np.abs(Y - f["y"]) < bx)
    if not m.any():
        return c
    Sm, Ym, Pm = S[m], Y[m], P[m]
    r = _ausbruch_r(Sm, Ym, Pm, f, seed)
    d = 0.018
    r_oben = _ausbruch_r(Sm, Ym + d, Pm + np.array([0.0, d, 0.0]), f, seed)
    r_unten = _ausbruch_r(Sm, Ym - 0.01, Pm - np.array([0.0, 0.01, 0.0]), f, seed)
    e = max(1.2 * texel / (min(f["b"], f["h"]) / 2), 0.01)
    innen = _sst(1 + e, 1 - e, r)
    cm = c[m].copy()
    cm = _mul(cm, (0.86, 0.85, 0.82), _sst(1.3, 1.0, r) * (1 - innen) * 0.8)          # feuchter Hof
    # Grobputz dunkler als die Oberfläche ringsum (rau, feucht), körnig
    korn = (0.72 + 0.5 * K.rauschen(Pm, 30.0, seed + 3, 3)) * (1 - 0.2 * _sst(0.7, 0.8, K.rauschen(Pm, 90.0, seed + 4, 2)))
    grob = np.minimum(cm * np.array([0.66, 0.64, 0.62]), np.asarray(UNTERPUTZ)) * korn[:, None]
    if not f.get("tief"):        # flach: nur der Oberputz fehlt
        grob = cm * np.array([0.8, 0.79, 0.77]) * korn[:, None]
    neu = grob
    if f.get("tief"):
        # Ziegel nur ganz: Mitte des Steins entscheidet (gestufte Kontur entlang der Fugen)
        h, L = 0.0833, 0.25
        yy = Ym - by
        row = np.floor(yy / h)
        off = (row % 2) * L / 2
        col = np.floor((Sm + off) / L)
        sc = col * L + L / 2 - off
        yc = by + row * h + h / 2
        Pc = Pm + np.outer(sc - Sm, u3) + np.outer(yc - Ym, (0.0, 1.0, 0.0))
        rc = _ausbruch_r(sc, yc, Pc, f, seed)
        grenze = 0.86 + 0.14 * (_hash2(row.astype(np.int64), col.astype(np.int64), seed + 9) - 0.5)
        frei = (rc < grenze) & (r < 1 - 0.5 * e)
        zf, fm = ziegel(Sm, Ym, by, texel, seed + 11, Pm)
        reste = _sst(0.64, 0.72, K.rauschen(Pm, 26.0, seed + 5, 2))      # Mörtelreste auf den Steinen
        zf = _mix(zf, np.asarray(UNTERPUTZ) * 1.05, reste * 0.8)
        # Fuge am Rand des freien Bereichs: Schatten der Putzkante auf dem Stein
        neu = np.where(frei[:, None], zf, grob)
    k = 1.0 if f.get("tief") else 0.8
    schatten = innen * _sst(1 - e, 1 + e, r_oben)
    neu = neu * (1 - 0.5 * k * schatten)[:, None]
    bruch = innen * _sst(1 - 3 * e, 1 - e, r) * (1 - schatten)        # heller Bruchrand
    neu = _mix(neu, cm * 1.03, bruch * 0.3 * k)
    licht = (1 - innen) * _sst(1 + e, 1 - e, r_unten)
    cm = cm * (1 + 0.08 * k * licht)[:, None]
    cm = _mix(cm, neu, innen)
    c = c.copy()
    c[m] = cm
    return c


def laufspur(c, S, Y, P, q, w, seed, feucht=None):
    """Laufspur unter einer Quelle q = {s0, s1, y, laenge, staerke, farbe}: einzelne Schlieren mit eigener Länge,
    weich auslaufend, seitlich ohne harte Kante. ``feucht`` (optional) sammelt die Nässe für abblätternde Farbe."""
    rand = 0.07 + 0.2 * (q["s1"] - q["s0"])
    m = (S > q["s0"] - rand) & (S < q["s1"] + rand) & (Y < q["y"] + 0.02) & (Y > q["y"] - 2.2 * q["laenge"])
    if not m.any():
        return c
    Sm, Ym, Pm = S[m], Y[m], P[m]
    d = q["y"] - Ym
    quer = _sst(q["s0"] - rand, q["s0"] + rand * 0.6, Sm) * _sst(q["s1"] + rand, q["s1"] - rand * 0.6, Sm)
    lage = Pm * np.array([1.0, 0.0, 1.0])
    lang = q["laenge"] * (0.25 + 1.5 * _rs(lage, (16.0, 0, 16.0), seed + 1, 2) ** 1.5)
    fall = np.clip(1 - d / np.maximum(lang, 1e-3), 0, 1) ** 1.2 * _sst(-0.004, 0.025, d)
    schl = _sst(0.3, 0.8, _rs(Pm, (55.0, 1.2, 55.0), seed + 2, 3))
    t = np.clip(quer * fall * (0.12 + 0.88 * schl) * q["staerke"] * w, 0, 0.95)
    if feucht is not None:
        feucht[m] = np.maximum(feucht[m], t)
    c = c.copy()
    c[m] = _mul(c[m], q.get("farbe", SCHMUTZ), t)
    return c


def riss(c, S, Y, punkte, texel, staerke=0.55):
    """Haarriss als Polylinie [(s, y)], 1–2 mm, kantengeglättet."""
    pts = np.asarray(punkte, float)
    lo, hi = pts.min(0) - 0.02, pts.max(0) + 0.02
    m = (S > lo[0]) & (S < hi[0]) & (Y > lo[1]) & (Y < hi[1])
    if not m.any():
        return c
    d = np.full(int(m.sum()), np.inf)
    for i in range(len(pts) - 1):
        d = np.minimum(d, _strecke_abstand(S[m], Y[m], *pts[i], *pts[i + 1]))
    breite = 0.0012
    a = np.clip((breite + texel * 0.7 - d) / (texel * 1.4), 0, 1)
    hof = np.clip(1 - d / 0.012, 0, 1) * 0.12
    c = c.copy()
    c[m] = c[m] * (1 - staerke * a - hof)[:, None]
    return c


def riss_weg(start, richtung, laenge, rng):
    """Zufallsweg eines Risses ab einer Ecke (richtung in Grad, 0 = +s)."""
    pts = [np.asarray(start, float)]
    n = 14
    w0 = math.radians(richtung)
    for _ in range(n):
        w = w0 + rng.uniform(-0.7, 0.7)          # zackig um die Grundrichtung, ohne Bogen
        w0 += rng.uniform(-0.08, 0.08)
        pts.append(pts[-1] + laenge / n * np.array([math.cos(w), math.sin(w)]))
    return pts


# ----------------------------------------------------------------------------------------------------------------------
# Flächen bemalen
# ----------------------------------------------------------------------------------------------------------------------
def putz_aussen(S, Y, P, wand, w, texel, seed):
    """Außenputz einer Wand. ``wand``: {by, sock_h, oben(s), traufe (bool), s_lo, s_hi, u3, quellen, felder, risse,
    tueren, fallrohre_s}. w = Abnutzungswert 0..1."""
    N = len(S)
    c = np.tile(np.asarray(PUTZ_AUSSEN), (N, 1))
    by, sh = wand["by"], wand["sock_h"]
    oben = wand["oben"](S)
    hoch = np.clip((Y - sh) / max(float(np.max(oben)) - sh, 1.0), 0, 1)
    # alter Kalkanstrich: großflächig fleckig, nach unten schmutziger; Körnung
    g1 = K.rauschen(P, 0.4, seed + 1, 3)
    c = _mix(c, (0.40, 0.37, 0.31), 0.3 * w)
    c = c * (1 + 0.3 * w * (g1 - 0.5))[:, None]
    c = _mix(c, (0.33, 0.31, 0.27), 0.35 * w * _sst(0.5, 0.75, K.rauschen(P, 1.3, seed + 2, 3)))
    c = c * (1 - 0.2 * w * (1 - hoch) ** 1.5)[:, None]
    c = c * (1 + 0.08 * (K.rauschen(P, 6.0, seed + 3, 2) - 0.5) + 0.07 * (K.rauschen(P, 55.0, seed + 4, 2) - 0.5))[:, None]
    # Regen wäscht senkrechte Schlieren aus (auf freien Flächen schwach, unter dem Giebelrand stärker)
    regen = _rs(P, (9.0, 0.35, 9.0), seed + 12, 3)
    frei_oben = 0.0 if wand.get("traufe") else np.clip(1 - (oben - Y) / 2.0, 0, 1)
    c = c * (1 - (0.05 + 0.08 * frei_oben) * w * (regen - 0.5) * 2)[:, None]
    # Staubband unter dem Dachüberstand (kein Regen)
    band = 0.75 if wand.get("traufe") else 0.3
    st = np.clip(1 - (oben - Y) / band, 0, 1) ** 1.4 * (0.6 + 0.4 * _rs(P, (6, 0.6, 6), seed + 5))
    c = _mul(c, (0.68, 0.66, 0.62), st * 0.7 * w)
    feucht = np.zeros(N)
    # Feuchtezone über dem Sockel mit Salzrand (Wasser zieht aus dem Boden hoch)
    lage = P * np.array([1.0, 0.0, 1.0])
    hd = sh + (0.2 + 0.7 * K.rauschen(lage, 0.8, seed + 6, 4)) * (0.4 + 0.6 * w) \
        + 0.04 * (K.rauschen(P, 9.0, seed + 15, 2) - 0.5)
    for fs, fh in wand.get("fallrohre_s", []):          # am Fallrohr-Auslauf höher
        hd = hd + fh * np.exp(-((S - fs) / 0.5) ** 2)
    nass = _sst(hd + 0.03, hd - 0.2, Y) * (0.7 + 0.3 * K.rauschen(P, 3.0, seed + 13, 2))
    feucht = np.maximum(feucht, nass)
    c = _mul(c, (0.52, 0.51, 0.47), nass * 0.9 * w)
    gruen = nass * _sst(0.6, 0.78, K.rauschen(P, 2.2, seed + 7, 2)) * _sst(sh + 0.35, sh, Y)
    c = _mul(c, (0.86, 0.92, 0.80), gruen * 0.7 * w)
    salz = np.exp(-((Y - hd - 0.01) / 0.022) ** 2) * _sst(0.45, 0.7, K.rauschen(P, 7.0, seed + 8, 3))
    c = _mix(c, (0.52, 0.50, 0.46), salz * 0.22 * w)
    # Spritzschmutz direkt über dem Sockel (Regen schlägt Erde hoch): dunkle, senkrecht gezogene Tupfen
    hs = np.clip(1 - (Y - sh) / (0.22 + 0.18 * w), 0, 1) ** 1.8
    zug = _rs(P, (34.0, 5.0, 34.0), seed + 9, 3)
    c = _mul(c, (0.50, 0.46, 0.40), np.clip(hs * (0.45 + 0.4 * zug), 0, 1) * w)
    # Laufspuren mit Quelle (Fensterbank, Rinne, Ortgang, Schellen)
    for i, q in enumerate(wand.get("quellen", [])):
        c = laufspur(c, S, Y, P, q, w, seed + 100 + 7 * i, feucht)
    # abblätternder Anstrich, wo es oft nass wird (Feuchtezone, unter Läufern)
    blatt = _sst(0.66, 0.69, K.rauschen(P, 11.0, seed + 14, 3) + 0.25 * feucht) * _sst(0.2, 0.6, feucht)
    c = c * (1 + 0.1 * blatt * w)[:, None]
    # Griffspuren neben der Tür (Hand an der Laibung)
    for s0, s1 in wand.get("tueren", []):
        for sc in (s0 - 0.12, s1 + 0.12):
            d = np.hypot((S - sc) / 0.15, (Y - by - 1.2) / 0.45)
            c = _mul(c, (0.7, 0.66, 0.6), np.clip(1 - d, 0, 1) ** 1.5 * 0.55 * w
                     * (0.6 + 0.4 * K.rauschen(P, 20.0, seed + 10, 2)))
    # Hauskanten unten abgestoßen (Kante)
    for se in (wand["s_lo"], wand["s_hi"]):
        nahe = np.clip(1 - np.abs(S - se) / 0.05, 0, 1) * _sst(sh + 1.9, sh + 1.0, Y)
        chip = _sst(0.74, 0.77, K.rauschen(P, 24.0, seed + 11, 3) + 0.2 * nahe) * (nahe > 0)
        c = _mix(c, np.asarray(UNTERPUTZ) * 1.1, np.clip(chip, 0, 1) * w)
    # Risse an Öffnungsecken
    for pts in wand.get("risse", []):
        c = riss(c, S, Y, pts, texel, 0.4)
    # Abplatzer (flach) und Ausbruchstellen mit Ziegel
    u3 = np.asarray(wand.get("u3", (1.0, 0.0, 0.0)), float)
    for i, f in enumerate(wand.get("felder", [])):
        c = ausbruch(c, S, Y, P, f, texel, seed + 300 + 13 * i, by, u3)
    return c


def putz_innen(S, Y, P, wand, w, texel, seed):
    """Innenputz (gekalkt): Scheuerband am Boden, Feuchte an Außenwänden, Ruß unter der Decke, Innenecken,
    Griffspuren an Türen und Schalter, Schattenbilder entfernter Möbel, Wasserfleck vom undichten Dach."""
    N = len(S)
    by, top = wand["by"], wand["decke"]
    c = np.tile(np.asarray(PUTZ_INNEN), (N, 1))
    c = c * (1 + 0.12 * w * (K.rauschen(P, 0.8, seed + 1, 3) - 0.5)
             + 0.05 * (K.rauschen(P, 45.0, seed + 2, 2) - 0.5))[:, None]
    # Ruß/Staub unter der Decke, außer hinter entfernten Möbeln (Schattenbild)
    russ = np.clip(1 - (top - Y) / 0.9, 0, 1) ** 1.3
    c = _mul(c, (0.82, 0.8, 0.76), russ * 0.6 * w)
    for (s0, s1, y0, y1) in wand.get("schatten", []):
        innen = _sst(s0 - 0.01, s0 + 0.02, S) * _sst(s1 + 0.01, s1 - 0.02, S) * _sst(y0 - 0.01, y0 + 0.02, Y) \
            * _sst(y1 + 0.01, y1 - 0.02, Y)
        c = _mul(c, (1.12, 1.12, 1.13), innen * 0.85 * w)
        rand = innen * (1 - _sst(0.0, 0.04, np.minimum(np.minimum(S - s0, s1 - S), np.minimum(Y - y0, y1 - Y))))
        c = _mul(c, (0.9, 0.88, 0.85), rand * 0.5 * w)
    # Scheuerband und Schmutz am Boden
    hb = np.clip(1 - (Y - by) / 0.35, 0, 1) ** 1.5
    c = _mul(c, (0.72, 0.68, 0.62), hb * 0.7 * w)
    scheuer = _sst(0.7, 0.76, K.rauschen(P * np.array([1, 3, 1]), 18.0, seed + 3, 2)) * (Y - by < 0.14)
    c = _mul(c, (0.6, 0.57, 0.52), scheuer * 0.6 * w)
    # Feuchte an Außenwänden (unten fleckig, Salzrand, abblätternde Kalkfarbe)
    if wand.get("aussenwand"):
        lage = P * np.array([1.0, 0.0, 1.0])
        hd = by + 0.25 + 0.35 * K.rauschen(lage, 1.1, seed + 4, 3)
        nass = _sst(hd + 0.04, hd - 0.1, Y)
        c = _mul(c, (0.74, 0.74, 0.68), nass * 0.8 * w)
        salz = np.exp(-((Y - hd - 0.01) / 0.02) ** 2)
        c = _mix(c, (0.70, 0.69, 0.64), salz * 0.5 * w)
        blatt = _sst(0.66, 0.69, K.rauschen(P, 9.0, seed + 5, 3)) * _sst(hd + 0.35, hd, Y)
        c = _mix(c, np.asarray(UNTERPUTZ) * 1.3, blatt * w)
    # Innenecken
    for se in (wand["s_lo"], wand["s_hi"]):
        ecke = np.clip(1 - np.abs(S - se) / 0.25, 0, 1) ** 2
        c = _mul(c, (0.78, 0.76, 0.72), ecke * 0.6 * w)
    # Griffspuren an Türlaibungen und am Lichtschalter
    for s0, s1 in wand.get("tueren", []):
        for sc in (s0 - 0.1, s1 + 0.1):
            d = np.hypot((S - sc) / 0.13, (Y - by - 1.25) / 0.4)
            c = _mul(c, (0.66, 0.62, 0.56), np.clip(1 - d, 0, 1) ** 1.5 * 0.6 * w)
    for ss, ys in wand.get("schalter", []):
        d = np.hypot(S - ss, Y - ys) / 0.13
        c = _mul(c, (0.6, 0.57, 0.52), np.clip(1 - d, 0, 1) ** 1.2 * 0.7 * w)
    # Wasserfleck vom undichten Dach: Tropfform von der Decke, braune Ränder (Wasserränder)
    for fl in wand.get("wasser", []):
        u = (S - fl["s"]) / fl["b"]
        v = (top - Y) / fl["h"]
        form = np.hypot(u / (1.0 - 0.55 * np.clip(v, 0, 1)), v)
        form = form + 0.18 * (K.rauschen(P, 6.0, seed + 6, 2) - 0.5)
        drin = _sst(1.0, 0.94, form)
        c = _mul(c, (0.86, 0.78, 0.62), drin * 0.8 * w)
        for rr in (0.97, 0.75, 0.52):
            c = _mul(c, (0.62, 0.52, 0.38), np.exp(-((form - rr) / 0.025) ** 2) * 0.7 * w)
    for pts in wand.get("risse", []):
        c = riss(c, S, Y, pts, texel, 0.45)
    return c


def decke(S, Y, P, d, w, texel, seed):
    """Decke von unten (S = x, Y = z): Ruß, dunkle Ränder an den Wänden, Wasserflecken mit Rändern, Risse."""
    N = len(S)
    c = np.tile(np.asarray(PUTZ_INNEN) * 0.9, (N, 1))
    c = c * (1 + 0.14 * w * (K.rauschen(P, 0.9, seed + 1, 3) - 0.5)
             + 0.05 * (K.rauschen(P, 40.0, seed + 2, 2) - 0.5))[:, None]
    rand = np.minimum(np.minimum(S - d["s"][0], d["s"][1] - S), np.minimum(Y - d["y"][0], d["y"][1] - Y))
    c = _mul(c, (0.74, 0.72, 0.68), np.clip(1 - rand / 0.35, 0, 1) ** 2 * 0.7 * w)
    for fl in d.get("wasser", []):
        r = np.hypot((S - fl["x"]) / fl["r"], (Y - fl["z"]) / (fl["r"] * 0.8))
        r = r + 0.2 * (K.rauschen(P, 4.0, seed + 3, 2) - 0.5)
        c = _mul(c, (0.86, 0.78, 0.62), _sst(1.0, 0.92, r) * 0.8 * w)
        for rr in (0.96, 0.7, 0.45):
            c = _mul(c, (0.6, 0.5, 0.36), np.exp(-((r - rr) / 0.03) ** 2) * 0.7 * w)
    for pts in d.get("risse", []):
        c = riss(c, S, Y, pts, texel, 0.4)
    return c


def boden(S, Y, P, d, w, texel, seed):
    """Dielenboden von oben (S = x, Y = z): Dielen längs ``richtung`` (x | z), Fugen, Maserung; Laufweg zwischen den
    Türen (abgetreten), Schmutz und Laub an offenen Türen, Staub an den Wänden, Fußabdruck entfernter Möbel,
    Wasserfleck unter dem undichten Dach."""
    N = len(S)
    breite = 0.16
    langs, quer = (S, Y) if d.get("richtung", "z") == "x" else (Y, S)
    reihe = np.floor(quer / breite)
    versatz = _hash2(reihe.astype(np.int64), np.zeros(N, np.int64), seed + 1) * 3.0
    laenge = 2.4
    stueck = np.floor((langs + versatz) / laenge)
    hb = _hash2(reihe.astype(np.int64), stueck.astype(np.int64), seed + 2)
    c = np.tile(np.array([0.165, 0.105, 0.062]), (N, 1)) * (0.72 + 0.56 * hb)[:, None]
    lage = np.c_[langs, np.zeros(N), quer] if d.get("richtung", "z") == "x" else np.c_[quer, np.zeros(N), langs]
    maser = _rs(lage + (reihe * 3.7)[:, None], (2.5, 0.0, 60.0), seed + 3, 3)
    c = c * (0.82 + 0.36 * maser)[:, None]
    fq = np.minimum(quer - reihe * breite, (reihe + 1) * breite - quer)
    fl = np.abs(((langs + versatz) - stueck * laenge) - laenge / 2) - laenge / 2
    fuge = np.maximum(_sst(0.003 + texel * 0.6, 0.003 - texel * 0.6, fq), _sst(-0.003 - texel, -0.003 + texel, fl))
    c = c * (1 - 0.6 * fuge)[:, None]
    # vergraut, staubig; an den Wänden mehr Staub
    c = _mix(c, (0.20, 0.18, 0.15), 0.35 * w)
    rand = np.minimum(np.minimum(S - d["s"][0], d["s"][1] - S), np.minimum(Y - d["y"][0], d["y"][1] - Y))
    c = _mix(c, (0.24, 0.22, 0.19), np.clip(1 - rand / 0.4, 0, 1) ** 1.5 * 0.55 * w
             * (0.6 + 0.4 * K.rauschen(P, 3.0, seed + 4, 2)))
    # Laufweg zwischen den Türen: abgetreten (heller, grau), Schmutz von draußen an den Türen
    for (ax, az), (bx, bz) in d.get("wege", []):
        dd = _strecke_abstand(S, Y, ax, az, bx, bz)
        weg = np.clip(1 - dd / 0.55, 0, 1) ** 1.3 * (0.6 + 0.4 * K.rauschen(P, 2.0, seed + 5, 2))
        c = _mix(c, (0.23, 0.20, 0.16), weg * 0.45 * w)
    for tx, tz, nx, nz in d.get("tueren", []):
        dd = np.hypot(S - tx, Y - tz)
        schmutz = np.clip(1 - dd / 1.6, 0, 1) ** 1.6
        c = _mul(c, (0.62, 0.56, 0.48), schmutz * 0.7 * w)
        laub = _sst(0.72, 0.76, K.rauschen(P, 14.0, seed + 6, 3) + 0.25 * schmutz) * (dd < 1.4)
        c = _mix(c, (0.13, 0.075, 0.03), laub * 0.85 * w)
    for x0, x1, z0, z1 in d.get("moebel", []):
        drin = _sst(x0 - 0.01, x0 + 0.02, S) * _sst(x1 + 0.01, x1 - 0.02, S) * _sst(z0 - 0.01, z0 + 0.02, Y) \
            * _sst(z1 + 0.01, z1 - 0.02, Y)
        c = _mix(c, np.array([0.165, 0.105, 0.062]) * (0.8 + 0.3 * maser[:, None]), drin * 0.7 * w)
    for fl_ in d.get("wasser", []):
        r = np.hypot((S - fl_["x"]) / fl_["r"], (Y - fl_["z"]) / (fl_["r"] * 0.85))
        r = r + 0.25 * (K.rauschen(P, 3.0, seed + 7, 2) - 0.5)
        c = _mul(c, (0.55, 0.52, 0.5), _sst(1.0, 0.85, r) * 0.8 * w)
        c = _mul(c, (0.45, 0.42, 0.4), np.exp(-((r - 0.95) / 0.05) ** 2) * 0.6 * w)
    return c


# ----------------------------------------------------------------------------------------------------------------------
# Backen
# ----------------------------------------------------------------------------------------------------------------------
def backen(inseln: dict, atlas: dict, groesse: int, w: float, seed: int, rand_px=8) -> np.ndarray:
    """Bild (groesse, groesse, 3) linear. ``inseln[key]``: {s, y, dichte, art: aussen|feld|innen|decke,
    welt: (a(2), u(2), n(2), t) bzw. für die Decke {"y": Höhe}, daten: dict für den Maler}."""
    bild = np.tile(np.asarray(PUTZ_AUSSEN), (groesse, groesse, 1)).astype(np.float64)
    for key in sorted(inseln, key=lambda q: str(q)):
        ins, pl = inseln[key], atlas[key]
        x0, y0, k = pl["x0"], pl["y0"], pl["k"]
        c0, c1 = max(0, x0 - rand_px), min(groesse, x0 + pl["w"] + rand_px)
        r0, r1 = max(0, y0 - rand_px), min(groesse, y0 + pl["h"] + rand_px)
        cc, rr = np.meshgrid(np.arange(c0, c1) + 0.5, np.arange(r0, r1) + 0.5)
        S = ins["s"][0] + (cc.ravel() - x0) / k
        Y = ins["y"][1] - (rr.ravel() - y0) / k
        if ins["art"] in ("decke", "boden"):
            P = np.c_[S, np.full(len(S), ins["welt"]["y"]), Y]
        else:
            a, u, n, t = ins["welt"]
            xz = np.asarray(a)[None, :] + np.asarray(u)[None, :] * S[:, None] + np.asarray(n)[None, :] * t
            P = np.c_[xz[:, 0], Y, xz[:, 1]]
        texel = 1.0 / k
        sd = int(seed)          # gleicher Seed für alle Inseln: Wand- und Feld-Insel zeigen dieselbe Stelle gleich
        if ins["art"] in ("aussen", "feld"):
            farbe = putz_aussen(S, Y, P, ins["daten"], w, texel, sd)
        elif ins["art"] == "innen":
            farbe = putz_innen(S, Y, P, ins["daten"], w, texel, sd + 500)
        elif ins["art"] == "boden":
            farbe = boden(S, Y, P, ins["daten"], w, texel, sd + 700)
        else:
            farbe = decke(S, Y, P, ins["daten"], w, texel, sd + 900)
        bild[r0:r1, c0:c1] = np.clip(farbe, 0, 1).reshape(r1 - r0, c1 - c0, 3)
    return bild


def png(bild_linear) -> bytes:
    """Lineares RGB-Bild (Zeile 0 = oben) als sRGB-PNG."""
    from PIL import Image
    c = np.clip(np.asarray(bild_linear, float), 0, 1)
    srgb = np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)
    b = io.BytesIO()
    Image.fromarray(np.round(srgb * 255).astype(np.uint8), "RGB").save(b, "PNG", optimize=True)
    return b.getvalue()
