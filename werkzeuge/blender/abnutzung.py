"""Abnutzung und Verwitterung (Stufe 0..1) für prozedurale Modelle – als Vertexfarbe oder als gebackene Textur.

Zwei Teile:
1. **Rechenkern (nur numpy, ohne bpy, getestet):** glattes 3D-Rauschen, Laufspur-Rauschen, Kantenmaß aus dem Netz,
   Abstand zu scharfen Kanten (konvex = Abrieb, konkav = Schmutz), Laufspuren unter Tropfkanten, Masken je Stufe,
   Mischen zu einer Farbe (Lack mit Abrieb, Abplatzern, Rost, Schmutz), UV-Rasterung (Texel -> Dreieck, Baryzentrik),
   Ausdehnen über UV-Nähte, Höhe -> Normalenkarte.
2. **Blender-Teil (bpy wird erst beim Aufruf importiert):** Vertexfarben auf ein Objekt schreiben, UV-Atlas über
   mehrere Objekte (auch LOD und Zerstört-Fassung zusammen, damit alle Dateien dieselbe Textur teilen), Textur je
   Material backen und als Bildtextur ins Material hängen.

Koordinaten im Rechenkern: Dateiachsen (glTF): X quer, **Y oben**, Z. Der Blender-Teil rechnet selbst um.
Farben linear 0..1. Alles ist deterministisch über ``seed``.

Stufen: ``STUFEN = {"neu": 0.08, "gebraucht": 0.5, "alt": 0.92}``. Eine Stufe steuert gleichzeitig Breite des
Kantenabriebs, Dichte der Abplatzer, Rostanteil, Schmutz und Laufspuren – alle Übergänge sind weich (Rauschen +
glatte Schwellen statt harter Flecken je Facette).
"""
from __future__ import annotations

import math

import numpy as np

STUFEN = {"neu": 0.08, "gebraucht": 0.5, "alt": 0.92}


# ----------------------------------------------------------------------------------------------------------------------
# Rauschen
# ----------------------------------------------------------------------------------------------------------------------
def _hash(ix, iy, iz, seed):
    """Ganzzahliger Hash je Gitterpunkt -> 0..1 (uint32-Arithmetik, deterministisch)."""
    h = (ix.astype(np.int64) * 374761393 + iy.astype(np.int64) * 668265263 + iz.astype(np.int64) * 2147483647
         + int(seed) * 974634521) & 0xFFFFFFFF
    h = (h ^ (h >> 13)) * 1274126177 & 0xFFFFFFFF
    h = h ^ (h >> 16)
    return (h & 0xFFFFFF).astype(np.float64) / float(0xFFFFFF)


def _glatt(t):
    return t * t * t * (t * (t * 6 - 15) + 10)


def wertrauschen(p, seed=0):
    """Glattes 3D-Wertrauschen 0..1 an Punkten p (N, 3), Gitterweite 1."""
    p = np.asarray(p, dtype=np.float64)
    i = np.floor(p)
    f = p - i
    i = i.astype(np.int64)
    u = _glatt(f)
    out = 0.0
    for dx in (0, 1):
        wx = u[:, 0] if dx else 1 - u[:, 0]
        for dy in (0, 1):
            wy = u[:, 1] if dy else 1 - u[:, 1]
            for dz in (0, 1):
                wz = u[:, 2] if dz else 1 - u[:, 2]
                out = out + wx * wy * wz * _hash(i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz, seed)
    return out


def _drehung(a, b, c):
    ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
    rx = np.array([[1, 0, 0], [0, ca, -sa], [0, sa, ca]])
    ry = np.array([[cb, 0, sb], [0, 1, 0], [-sb, 0, cb]])
    rz = np.array([[cc, -sc, 0], [sc, cc, 0], [0, 0, 1]])
    return rz @ ry @ rx


# Jede Oktave gedreht, damit das Wertrauschen keine achsparallelen Kanten zeigt
_DREH = [_drehung(0.0, 0.0, 0.0), _drehung(0.61, 0.37, 0.83), _drehung(-0.42, 0.95, 0.27), _drehung(1.13, -0.58, 0.71),
         _drehung(0.33, 1.21, -0.92), _drehung(-1.02, 0.44, 1.37)]


def rauschen(p, skala=1.0, seed=0, oktaven=4, streckung=(1.0, 1.0, 1.0)):
    """Fraktales Rauschen 0..1 (Summe von Oktaven). ``skala`` = Merkmale je Meter, ``streckung`` dehnt je Achse
    (z. B. (1, 0.12, 1) = senkrechte Schlieren). Werte sind um 0,5 verteilt."""
    p = np.asarray(p, dtype=np.float64).reshape(-1, 3) * (np.asarray(streckung, dtype=np.float64) * float(skala))
    summe, amp, norm = 0.0, 1.0, 0.0
    for o in range(int(oktaven)):
        q = p @ _DREH[o % len(_DREH)].T if o else p
        summe = summe + amp * wertrauschen(q * (2.0 ** o) + 17.31 * o, seed + 101 * o)
        norm += amp
        amp *= 0.5
    return summe / norm


def schwelle(x, a, b):
    """Weiche Stufe 0..1 von a bis b (smoothstep)."""
    t = np.clip((np.asarray(x, dtype=np.float64) - a) / np.maximum(np.asarray(b, dtype=np.float64) - a, 1e-9), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def kontrast(r, mitte=0.5, breite=0.25):
    """Rauschen (um 0,5 verteilt) auf 0..1 spreizen."""
    return np.clip((np.asarray(r) - mitte) / breite * 0.5 + 0.5, 0.0, 1.0)


# ----------------------------------------------------------------------------------------------------------------------
# Netz: Kanten
# ----------------------------------------------------------------------------------------------------------------------
def verschweissen(pos, tris, genau=1e-5):
    """Eckpunkte mit gleicher Lage zusammenlegen (glTF-Netze sind an harten Kanten getrennt).
    Gibt (pos_neu, tris_neu, abbildung alt->neu) zurück."""
    pos = np.asarray(pos, dtype=np.float64)
    schl = np.round(pos / genau).astype(np.int64)
    _, erst, inv = np.unique(schl, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    return pos[erst], inv[np.asarray(tris)], inv


def scharfe_kanten(pos, tris, winkel_grad=25.0):
    """Scharfe Kanten eines (verschweißten) Dreiecksnetzes.

    Gibt ``(konvex, konkav)`` zurück, je ein Array (K, 2, 3) mit Kantenstrecken. Eine Kante ist scharf, wenn der
    Knickwinkel der Nachbarflächen größer als ``winkel_grad`` ist; konvex, wenn die Nachbarfläche hinter der Ebene
    liegt (Außenkante, Abrieb), sonst konkav (Innenecke, Schmutz). Randkanten (nur eine Fläche) zählen als konvex."""
    pos = np.asarray(pos, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
    a, b, c = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n, axis=1)
    gut = ln > 1e-12
    n[gut] /= ln[gut][:, None]
    mitte = (a + b + c) / 3
    kanten = {}
    for t in np.nonzero(gut)[0]:
        i0, i1, i2 = tris[t]
        for u, v in ((i0, i1), (i1, i2), (i2, i0)):
            kanten.setdefault((min(u, v), max(u, v)), []).append(t)
    cosw = math.cos(math.radians(winkel_grad))
    konvex, konkav = [], []
    for (u, v), fl in kanten.items():
        seg = (pos[u], pos[v])
        if len(fl) == 1:
            konvex.append(seg)
            continue
        f0, f1 = fl[0], fl[1]
        if float(n[f0] @ n[f1]) > cosw:
            continue
        if float(n[f0] @ (mitte[f1] - mitte[f0])) < 0:
            konvex.append(seg)
        else:
            konkav.append(seg)
    leer = np.zeros((0, 2, 3))
    return (np.array(konvex) if konvex else leer), (np.array(konkav) if konkav else leer)


def kantenmass(pos, tris, winkel_grad=25.0):
    """Je Eckpunkt (verschweißt) 0..1: 1 = liegt auf einer konvexen scharfen Kante (für Vertexfarben)."""
    pos = np.asarray(pos, dtype=np.float64)
    konvex, _ = scharfe_kanten(pos, tris, winkel_grad)
    out = np.zeros(len(pos))
    if len(konvex):
        d = abstand_zu_strecken(pos, konvex, radius=1e-4)
        out[d < 1e-4] = 1.0
    return out


def abstand_zu_strecken(p, strecken, radius=0.05, block=4096):
    """Kleinster Abstand jedes Punkts zu einer Menge von Strecken (K, 2, 3). Über ``radius`` -> ``radius``.
    Strecken werden per Hüllquader vorgefiltert, damit auch große Mengen schnell gehen."""
    p = np.asarray(p, dtype=np.float64).reshape(-1, 3)
    out = np.full(len(p), float(radius))
    if len(strecken) == 0 or len(p) == 0:
        return out
    s = np.asarray(strecken, dtype=np.float64)
    a, b = s[:, 0], s[:, 1]
    lo = np.minimum(a, b) - radius
    hi = np.maximum(a, b) + radius
    ab = b - a
    l2 = np.maximum((ab * ab).sum(1), 1e-18)
    for k in range(0, len(p), block):
        q = p[k:k + block]
        qlo, qhi = q.min(0), q.max(0)
        sel = np.nonzero(np.all(hi >= qlo, axis=1) & np.all(lo <= qhi, axis=1))[0]
        if len(sel) == 0:
            continue
        best = out[k:k + block].copy()
        for i in range(0, len(sel), 64):
            j = sel[i:i + 64]
            t = np.clip(((q[:, None, :] - a[j][None]) * ab[j][None]).sum(2) / l2[j][None], 0.0, 1.0)
            nah = a[j][None] + t[..., None] * ab[j][None]
            d = np.linalg.norm(q[:, None, :] - nah, axis=2).min(1)
            best = np.minimum(best, d)
        out[k:k + block] = best
    return out


def unter_kanten(p, n, strecken, laenge=0.4, quer=0.004, block=4096):
    """Laufspur-Maß 0..1: wie stark ein Punkt unterhalb einer (Tropf-)Kante liegt.

    Für Punkte auf steilen Flächen (|n.y| < 0,7) zählt jede Kante, die *über* dem Punkt liegt (Höhenabstand
    0..``laenge``) und waagerecht höchstens ``quer`` von der senkrechten Linie durch den Punkt entfernt ist.
    Wert = 1 direkt unter der Kante, fällt nach unten weich auf 0 ab."""
    p = np.asarray(p, dtype=np.float64).reshape(-1, 3)
    n = np.asarray(n, dtype=np.float64).reshape(-1, 3)
    out = np.zeros(len(p))
    if len(strecken) == 0:
        return out
    s = np.asarray(strecken, dtype=np.float64)
    a, b = s[:, 0], s[:, 1]
    # nur Kanten, die nicht senkrecht verlaufen
    waag = np.abs(b[:, 1] - a[:, 1]) < 0.5 * np.linalg.norm(b - a, axis=1) + 1e-9
    a, b = a[waag], b[waag]
    if len(a) == 0:
        return out
    a2, b2 = a[:, [0, 2]], b[:, [0, 2]]
    ab2 = b2 - a2
    l2 = np.maximum((ab2 * ab2).sum(1), 1e-18)
    steil = np.abs(n[:, 1]) < 0.7
    ylo, yhi = np.minimum(a[:, 1], b[:, 1]), np.maximum(a[:, 1], b[:, 1])
    for k in range(0, len(p), block):
        q = p[k:k + block]
        m = steil[k:k + block]
        if not m.any():
            continue
        qq = q[:, [0, 2]]
        sel = np.nonzero((yhi >= q[:, 1].min()) & (ylo <= q[:, 1].max() + laenge))[0]
        best = np.zeros(len(q))
        for i in range(0, len(sel), 64):
            j = sel[i:i + 64]
            t = np.clip(((qq[:, None, :] - a2[j][None]) * ab2[j][None]).sum(2) / l2[j][None], 0.0, 1.0)
            nah = a2[j][None] + t[..., None] * ab2[j][None]
            dq = np.linalg.norm(qq[:, None, :] - nah, axis=2)
            yk = a[j][None, :, 1] + t * (b[j][None, :, 1] - a[j][None, :, 1])
            dy = yk - q[:, None, 1]
            w = np.where((dq <= quer) & (dy > -1e-4) & (dy <= laenge), 1.0 - np.clip(dy / laenge, 0, 1), 0.0)
            best = np.maximum(best, w.max(1))
        out[k:k + block] = np.where(m, best, 0.0)
    return out


# ----------------------------------------------------------------------------------------------------------------------
# Masken und Farben
# ----------------------------------------------------------------------------------------------------------------------
def masken(p, n, stufe, *, kante=None, innenecke=None, tropf=None, boden=0.0, hoehe=1.0, seed=0, massstab=1.0):
    """Abnutzungsmasken 0..1 je Punkt (Texel oder Eckpunkt).

    p, n:       Lage und Normale (N, 3), Dateiachsen (Y oben).
    stufe:      0 = neu … 1 = stark gebraucht (siehe ``STUFEN``).
    kante:      Abstand zur nächsten konvexen Kante in m (``abstand_zu_strecken``), None = keine Kantenwirkung.
    innenecke:  Abstand zur nächsten konkaven Kante in m (Schmutz in Ecken).
    tropf:      Laufspur-Maß 0..1 (``unter_kanten``), None = nur Rauschschlieren.
    boden, hoehe: Unterkante und Höhe des Objekts (Schmutz unten, Spritzwasser).
    massstab:   Größe der Flecken (1 = für Objekte um 1 m; kleiner = feinere Flecken).

    Rückgabe: dict mit ``abrieb`` (Kantenabrieb, blankes Material), ``abplatzer`` (Lack ab, Grundierung/Metall),
    ``rost``, ``laufspur``, ``schmutz``, ``staub`` (oben liegend), ``flecken`` (großflächige Ton-Schwankung -1..1),
    ``kratzer``."""
    p = np.asarray(p, dtype=np.float64).reshape(-1, 3)
    n = np.asarray(n, dtype=np.float64).reshape(-1, 3)
    s = float(np.clip(stufe, 0.0, 1.0))
    m = 1.0 / max(massstab, 1e-3)
    N = len(p)
    r_fein = rauschen(p, 18.0 * m, seed + 1, 4)
    r_mittel = rauschen(p, 5.0 * m, seed + 2, 4)
    r_grob = rauschen(p, 1.3 * m, seed + 3, 3)
    hoch = np.clip((p[:, 1] - boden) / max(hoehe, 1e-6), 0.0, 1.0)

    # Kantenabrieb: Breite wächst mit der Stufe, Rauschen zerfranst den Rand
    if kante is not None:
        breite = 0.0015 + 0.018 * s ** 1.3
        roh = 1.0 - np.asarray(kante) / max(breite, 1e-6)
        abrieb = schwelle(roh + (r_fein - 0.5) * 1.4, 0.15, 0.55) * schwelle(s, 0.02, 0.12)
    else:
        abrieb = np.zeros(N)

    # Abplatzer: kleine Flecken (2–6 cm), gehäuft an Kanten (1–2 cm) und unten; mit der Stufe größer und dichter
    nah = 0.0 if kante is None else np.exp(-np.asarray(kante) / (0.008 + 0.012 * s))
    r_chip = rauschen(p, 38.0 * m, seed + 4, 3)
    w = 0.5 * r_fein + 0.5 * r_chip + 0.15 * nah + 0.04 * (1 - hoch) + 0.06 * (r_grob - 0.5)
    grenze = 0.76 - 0.17 * s
    abplatzer = schwelle(w, grenze, grenze + 0.03) * schwelle(s, 0.12, 0.35)
    # heller Rand um jeden Abplatzer (aufgeworfener Lack)
    abplatzer_rand = (schwelle(w, grenze - 0.03, grenze) - abplatzer).clip(0, 1) * schwelle(s, 0.12, 0.35)

    # Kratzer: lange dünne Streifen (gestrecktes Rauschen in zwei Richtungen), nur auf Lack
    k1 = rauschen(p, 40.0 * m, seed + 7, 2, streckung=(0.06, 1.0, 1.0))
    k2 = rauschen(p, 40.0 * m, seed + 8, 2, streckung=(1.0, 1.0, 0.06))
    k3 = rauschen(p, 40.0 * m, seed + 9, 2, streckung=(1.0, 0.06, 1.0))
    kratzer = np.maximum(np.maximum(schwelle(k1, 0.80 - 0.10 * s, 0.84 - 0.10 * s),
                                    schwelle(k2, 0.80 - 0.10 * s, 0.84 - 0.10 * s)),
                         schwelle(k3, 0.81 - 0.10 * s, 0.85 - 0.10 * s))
    kratzer = kratzer * schwelle(r_grob, 0.35, 0.6) * schwelle(s, 0.05, 0.3)

    # Rost: vor allem in Abplatzern (Kern) und am Abrieb, ab hoher Stufe auch Flächen in feuchten Zonen
    feucht = 0.55 * (1 - hoch) ** 2 + 0.35 * np.clip(-n[:, 1], 0, 1) + 0.25 * nah
    kern = schwelle(w, grenze + 0.02, grenze + 0.07)
    rost_feld = schwelle(0.55 * r_mittel + 0.45 * r_grob + 0.35 * feucht, 1.25 - 0.35 * s, 1.33 - 0.35 * s)
    rost = np.clip(kern * schwelle(s, 0.3, 0.75) + abrieb * 0.5 * schwelle(s, 0.5, 0.9)
                   + rost_feld * schwelle(s, 0.6, 0.95), 0, 1)

    # Laufspuren: senkrechte Schlieren, verstärkt unter Tropfkanten
    schliere = rauschen(p, 9.0 * m, seed + 11, 3, streckung=(1.0, 0.08, 1.0))
    steil = 1.0 - schwelle(np.abs(n[:, 1]), 0.6, 0.9)
    quelle = 0.25 + 0.75 * (np.asarray(tropf) if tropf is not None else 0.0)
    laufspur = schwelle(schliere * quelle, 0.42 - 0.12 * s, 0.62 - 0.12 * s) * steil * schwelle(s, 0.1, 0.45)

    # Schmutz unten (Spritzwasser) und in Innenecken, Staub auf Oberseiten
    unten = schwelle(1.0 - hoch + (r_mittel - 0.5) * 0.5, 0.55 - 0.35 * s, 1.0)
    ecke = 0.0 if innenecke is None else np.exp(-np.asarray(innenecke) / (0.01 + 0.03 * s))
    schmutz = np.clip((unten * (0.3 + 0.7 * s) + ecke * (0.25 + 0.6 * s)) * (0.6 + 0.4 * r_grob), 0, 1)
    staub = schwelle(n[:, 1], 0.5, 0.9) * (0.15 + 0.6 * s) * (0.5 + 0.5 * r_mittel)

    flecken = (r_grob - 0.5) * 2.0 * (0.25 + 0.75 * s)
    return {"abrieb": abrieb, "abplatzer": abplatzer, "abplatzer_rand": abplatzer_rand, "rost": rost,
            "laufspur": laufspur, "schmutz": schmutz, "staub": staub, "flecken": flecken, "kratzer": kratzer}


FARBEN_STANDARD = {
    "metall": (0.30, 0.30, 0.29),         # blankes Metall am Abrieb
    "grundierung": (0.10, 0.10, 0.095),   # unter dem Lack (dunkel)
    "rost": (0.105, 0.048, 0.024),
    "rost_hell": (0.20, 0.088, 0.035),
    "schmutz": (0.085, 0.070, 0.050),
    "staub": (0.30, 0.27, 0.22),
}


def _mix(a, b, t):
    t = np.asarray(t)[:, None]
    return a * (1 - t) + b * t


def lack_farbe(basis, mk, farben=None, stufe=0.5):
    """Farbe eines lackierten Teils aus den Masken (siehe ``masken``). basis = Lackfarbe (r, g, b) linear.
    Gibt (rgb (N, 3), rauheit (N,), metall (N,), hoehe (N,)) zurück; hoehe ist für eine Normalenkarte gedacht
    (Abplatzer/Rost liegen tiefer als der Lack)."""
    F = dict(FARBEN_STANDARD)
    F.update(farben or {})
    N = len(mk["abrieb"])
    basis = np.asarray(basis, dtype=np.float64)
    # Lack mit großflächiger Ton-Schwankung (verblichen/fleckig), leicht entsättigt bei Alter
    hell = 1.0 + 0.10 * mk["flecken"]
    grau = basis.mean()
    entsatt = 0.25 * stufe
    lack = (basis * (1 - entsatt) + grau * entsatt)[None, :] * hell[:, None]
    rgb = np.broadcast_to(lack, (N, 3)).copy()
    rau = np.full(N, 0.55 + 0.25 * stufe)
    met = np.zeros(N)
    h = np.zeros(N)
    # Kratzer: heller (Lack angeraut) bzw. Grundierung
    rgb = _mix(rgb, rgb * 1.2 + 0.015, mk["kratzer"] * 0.55)
    # Abplatzer: heller Rand, darin Grundierung, im Kern Rost
    rgb = _mix(rgb, rgb * 1.25 + 0.02, mk.get("abplatzer_rand", np.zeros(N)) * 0.6)
    gr = np.asarray(F["grundierung"])[None, :]
    rgb = _mix(rgb, np.broadcast_to(gr, (N, 3)), mk["abplatzer"])
    h -= 0.6 * mk["abplatzer"]
    # Kantenabrieb: blankes Metall
    me = np.asarray(F["metall"])[None, :]
    rgb = _mix(rgb, np.broadcast_to(me, (N, 3)), mk["abrieb"])
    met = np.maximum(met, mk["abrieb"] * 0.8)
    rau = rau * (1 - 0.4 * mk["abrieb"])
    # Rost: zwei Töne, weicher Übergang
    ro = _mix(np.broadcast_to(np.asarray(F["rost"])[None, :], (N, 3)),
              np.broadcast_to(np.asarray(F["rost_hell"])[None, :], (N, 3)), np.clip(mk["flecken"] * 0.5 + 0.5, 0, 1))
    rgb = _mix(rgb, ro, mk["rost"])
    met = met * (1 - mk["rost"])
    rau = np.maximum(rau, 0.95 * mk["rost"])
    h -= 0.3 * mk["rost"]
    # Laufspuren: Rostbraun und dunkler, halbtransparent
    lauf = _mix(rgb, rgb * 0.55 + np.asarray(F["rost"])[None, :] * 0.45, mk["laufspur"] * 0.85)
    rgb = lauf
    # Schmutz und Staub obenauf
    rgb = _mix(rgb, np.broadcast_to(np.asarray(F["schmutz"])[None, :], (N, 3)), mk["schmutz"] * 0.85)
    rgb = _mix(rgb, np.broadcast_to(np.asarray(F["staub"])[None, :], (N, 3)), mk["staub"] * 0.35)
    rau = np.maximum(rau, 0.9 * np.maximum(mk["schmutz"], mk["staub"]))
    return np.clip(rgb, 0, 1), np.clip(rau, 0, 1), np.clip(met, 0, 1), h


def vertex_faktor(mk, staerke=1.0):
    """Graustufen-Faktor (N, 3) für Vertexfarben, die mit einer festen Materialfarbe multipliziert werden:
    Schmutz und Laufspuren dunkeln ab, Rost färbt warm-dunkel, Abrieb hellt nicht auf (Multiplikation kann
    das nicht)."""
    N = len(mk["abrieb"])
    f = np.ones((N, 3))
    f *= (1.0 + 0.12 * mk["flecken"])[:, None]
    f *= (1.0 - 0.55 * mk["schmutz"] * staerke)[:, None]
    f *= (1.0 - 0.35 * mk["laufspur"] * staerke)[:, None]
    f *= (1.0 - 0.25 * mk["staub"] * staerke)[:, None]
    rost = np.asarray(mk["rost"]) * staerke
    f = f * (1 - rost[:, None]) + f * np.array([0.75, 0.45, 0.30])[None, :] * rost[:, None]
    return np.clip(f, 0.0, 1.0)


# ----------------------------------------------------------------------------------------------------------------------
# Textur: UV-Rasterung, Ausdehnen, Normalen
# ----------------------------------------------------------------------------------------------------------------------
def uv_rastern(uv_tris, breite, hoehe=None, erweitern=0.75):
    """Texel den UV-Dreiecken zuordnen.

    uv_tris: (T, 3, 2) UV je Dreiecksecke (0..1, v nach oben; Zeile 0 = unten wie in Blender).
    Gibt (dreieck (H, W) int, -1 = leer; bary (H, W, 3)) zurück. Texelmitte = (i + 0,5) / W. ``erweitern`` nimmt
    Texel bis zu diesem Bruchteil eines Texels außerhalb des Dreiecks mit (Kantenschutz), Baryzentrik wird dann
    auf das Dreieck geklemmt."""
    hoehe = hoehe or breite
    uv = np.asarray(uv_tris, dtype=np.float64) * np.array([breite, hoehe])
    welcher = np.full((hoehe, breite), -1, dtype=np.int64)
    bary = np.zeros((hoehe, breite, 3))
    tiefe = np.full((hoehe, breite), -np.inf)
    for t in range(len(uv)):
        a, b, c = uv[t]
        x0 = max(int(math.floor(min(a[0], b[0], c[0]) - 1)), 0)
        x1 = min(int(math.ceil(max(a[0], b[0], c[0]) + 1)), breite - 1)
        y0 = max(int(math.floor(min(a[1], b[1], c[1]) - 1)), 0)
        y1 = min(int(math.ceil(max(a[1], b[1], c[1]) + 1)), hoehe - 1)
        if x1 < x0 or y1 < y0:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-12:
            continue
        l0 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / d
        l1 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / d
        l2 = 1 - l0 - l1
        # Abstand außerhalb in Texeln (über die kleinste Baryzentrik × Höhe des Dreiecks grob abgeschätzt)
        flaeche2 = abs(d)
        kanten = [np.linalg.norm(b - c), np.linalg.norm(c - a), np.linalg.norm(a - b)]
        aussen = np.minimum(np.minimum(l0 * flaeche2 / max(kanten[0], 1e-9), l1 * flaeche2 / max(kanten[1], 1e-9)),
                            l2 * flaeche2 / max(kanten[2], 1e-9))
        drin = aussen >= -erweitern
        if not drin.any():
            continue
        sub_t = tiefe[y0:y1 + 1, x0:x1 + 1]
        nimm = drin & (aussen > sub_t)
        L = np.stack([l0, l1, l2], -1).clip(0, None)
        L /= np.maximum(L.sum(-1, keepdims=True), 1e-12)
        welcher[y0:y1 + 1, x0:x1 + 1][nimm] = t
        bary[y0:y1 + 1, x0:x1 + 1][nimm] = L[nimm]
        sub_t[nimm] = aussen[nimm]
    return welcher, bary


def ausdehnen(bild, belegt, schritte=8):
    """Belegte Texel schrittweise in leere Nachbarn ausdehnen (gegen dunkle Säume an UV-Nähten beim Filtern)."""
    bild = np.array(bild, dtype=np.float64, copy=True)
    belegt = np.array(belegt, dtype=bool, copy=True)
    for _ in range(int(schritte)):
        if belegt.all():
            break
        summe = np.zeros_like(bild)
        anz = np.zeros(belegt.shape)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            b = np.roll(np.roll(belegt, dy, 0), dx, 1)
            v = np.roll(np.roll(bild, dy, 0), dx, 1)
            summe += v * b[..., None] if bild.ndim == 3 else v * b
            anz += b
        neu = (~belegt) & (anz > 0)
        if not neu.any():
            break
        if bild.ndim == 3:
            bild[neu] = summe[neu] / anz[neu][:, None]
        else:
            bild[neu] = summe[neu] / anz[neu]
        belegt |= neu
    return bild


def hoehe_zu_normalen(h, staerke=2.0):
    """Höhenbild (H, W) -> Normalenkarte (H, W, 3) 0..1 im Tangentenraum (glTF: +Y = v nach oben, OpenGL-Art).
    Zeile 0 = unten (wie Blender-Bildpuffer)."""
    h = np.asarray(h, dtype=np.float64)
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5 * staerke
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5 * staerke
    n = np.stack([-dx, -dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def texel_punkte(welcher, bary, pos_tris, nrm_tris):
    """Lage und Normale je belegtem Texel aus Dreiecksecken (T, 3, 3). Gibt (maske (H, W), p (M, 3), n (M, 3),
    dreieck (M,)) zurück."""
    maske = welcher >= 0
    t = welcher[maske]
    L = bary[maske]
    p = (np.asarray(pos_tris)[t] * L[..., None]).sum(1)
    n = (np.asarray(nrm_tris)[t] * L[..., None]).sum(1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return maske, p, n, t


# ----------------------------------------------------------------------------------------------------------------------
# Kachelbare Oberflächenmuster (2D, nahtlos wiederholbar)
# ----------------------------------------------------------------------------------------------------------------------
def kachel_rauschen_2d(groesse, frequenzen=(2, 4, 8, 16), seed=0, wellen=12):
    """Nahtlos kachelbares Rauschen (H, W) um 0,5: Summe von Wellen mit ganzzahligen Frequenzen je Kachel.
    frequenzen: Grundfrequenzen (Wellen je Kachel) der Oktaven, Amplitude halbiert sich je Oktave."""
    rng = np.random.RandomState(seed)
    u = (np.arange(groesse) + 0.5) / groesse
    U, V = np.meshgrid(u, u)
    out = np.zeros((groesse, groesse))
    amp, norm = 1.0, 0.0
    for f in frequenzen:
        for _ in range(int(wellen)):
            a = rng.randint(-f, f + 1)
            b = rng.randint(-f, f + 1)
            if a == 0 and b == 0:
                continue
            out += amp * np.sin(2 * np.pi * (a * U + b * V) + rng.uniform(0, 2 * np.pi)) / math.sqrt(wellen)
        norm += amp
        amp *= 0.5
    out /= norm
    return np.clip(0.5 + out * 0.35, 0.0, 1.0)


def gewebe(groesse, faeden, seed=0, breite=0.82):
    """Leinwandbindung (Kette/Schuss abwechselnd oben), nahtlos kachelbar. faeden = Fäden je Kachel und Richtung.
    Gibt (hoehe (H, W) 0..1, faden_ton (H, W) um 1) zurück – Ton schwankt je Faden leicht (Garn ungleichmäßig)."""
    rng = np.random.RandomState(seed)
    k = (np.arange(groesse) + 0.5) / groesse * faeden
    U, V = np.meshgrid(k, k)
    iu, iv = np.floor(U).astype(int) % faeden, np.floor(V).astype(int) % faeden
    fu, fv = U - np.floor(U), V - np.floor(V)
    # Querschnitt eines Fadens (rund), Breite < 1 lässt Lücken
    def profil(f):
        d = np.abs(f - 0.5) / (breite / 2)
        return np.sqrt(np.clip(1 - d * d, 0, 1))
    kette = profil(fu)                       # Fäden entlang v (Spalte = Kettfaden)
    schuss = profil(fv)
    oben_kette = ((iu + iv) % 2) == 0
    # Welligkeit: der obenliegende Faden steigt zur Kreuzungsmitte an
    hk = kette * (0.55 + 0.45 * np.where(oben_kette, np.sin(np.pi * fv), 1 - np.sin(np.pi * fv)))
    hs = schuss * (0.55 + 0.45 * np.where(~oben_kette, np.sin(np.pi * fu), 1 - np.sin(np.pi * fu)))
    hoehe = np.maximum(hk, hs)
    ton_k = 1 + 0.08 * (rng.rand(faeden) - 0.5)
    ton_s = 1 + 0.08 * (rng.rand(faeden) - 0.5)
    ton = np.where(hk >= hs, ton_k[iu], ton_s[iv])
    return hoehe, ton


# ----------------------------------------------------------------------------------------------------------------------
# Blender-Teil
# ----------------------------------------------------------------------------------------------------------------------
def _bl_zu_datei(v):
    return np.stack([v[:, 0], v[:, 2], -v[:, 1]], 1)


def netz_daten(obj):
    """Dreiecke eines Blender-Objekts in Dateiachsen (Weltlage): pos (T, 3, 3), nrm (T, 3, 3), uv (T, 3, 2) oder None,
    material_index (T,)."""
    import bpy  # noqa: F401
    me = obj.data
    me.calc_loop_triangles()
    M = np.array(obj.matrix_world)
    co = np.array([v.co for v in me.vertices]).reshape(-1, 3)
    co = (np.c_[co, np.ones(len(co))] @ M.T)[:, :3]
    R = M[:3, :3]
    tri_v = np.array([lt.vertices[:] for lt in me.loop_triangles], dtype=np.int64).reshape(-1, 3)
    tri_l = np.array([lt.loops[:] for lt in me.loop_triangles], dtype=np.int64).reshape(-1, 3)
    mat = np.array([lt.material_index for lt in me.loop_triangles], dtype=np.int64)
    try:
        ln = np.array([l.normal for l in me.corner_normals]).reshape(-1, 3)
    except AttributeError:
        ln = np.array([l.normal for l in me.loops]).reshape(-1, 3)
    ln = ln @ np.linalg.inv(R)  # Normalen mit inverser Transponierter
    ln /= np.maximum(np.linalg.norm(ln, axis=1, keepdims=True), 1e-12)
    pos = _bl_zu_datei(co[tri_v.reshape(-1)]).reshape(-1, 3, 3)
    nrm = _bl_zu_datei(ln[tri_l.reshape(-1)]).reshape(-1, 3, 3)
    uv = None
    if me.uv_layers.active is not None:
        d = me.uv_layers.active.data
        u = np.array([x.uv for x in d]).reshape(-1, 2)
        uv = u[tri_l.reshape(-1)].reshape(-1, 3, 2)
    return pos, nrm, uv, mat


def dreieck_farben(obj, name=None):
    """Vertexfarbe je Dreiecksecke (T, 3, 3) passend zu ``netz_daten`` (Reihenfolge der loop_triangles); ohne
    Farbattribut Weiß."""
    me = obj.data
    me.calc_loop_triangles()
    tri_l = np.array([lt.loops[:] for lt in me.loop_triangles], dtype=np.int64).reshape(-1, 3)
    attr = me.color_attributes.get(name) if name else me.color_attributes.active_color
    if attr is None:
        return np.ones(tri_l.shape + (3,))
    c = np.zeros(len(attr.data) * 4, dtype=np.float32)
    attr.data.foreach_get("color", c)
    c = c.reshape(-1, 4)[:, :3].astype(np.float64)
    if attr.domain == "POINT":
        lv = np.array([l.vertex_index for l in me.loops], dtype=np.int64)
        c = c[lv]
    return c[tri_l.reshape(-1)].reshape(-1, 3, 3)


def vertexfarben_anwenden(obj, farbe_fn, name="Col", multiplizieren=True):
    """Vertexfarbe (Ecken-Domäne) setzen: farbe_fn(p (N, 3), n (N, 3), material_index (N,)) -> rgb (N, 3), je Ecke.
    Bestehende Farbe wird multipliziert (``multiplizieren``)."""
    me = obj.data
    attr = me.color_attributes.get(name)
    if attr is None or attr.domain != "CORNER":
        alt = None
        if attr is not None:
            alt = attr
        attr = me.color_attributes.new(name + ("_ecke" if alt is not None else ""), "FLOAT_COLOR", "CORNER")
    me.color_attributes.active_color = attr
    try:
        me.color_attributes.render_color_index = me.color_attributes.active_color_index
    except Exception:
        pass
    M = np.array(obj.matrix_world)
    co = np.array([v.co for v in me.vertices]).reshape(-1, 3)
    co = (np.c_[co, np.ones(len(co))] @ M.T)[:, :3]
    lv = np.array([l.vertex_index for l in me.loops], dtype=np.int64)
    try:
        ln = np.array([l.normal for l in me.corner_normals]).reshape(-1, 3)
    except AttributeError:
        ln = np.array([l.normal for l in me.loops]).reshape(-1, 3)
    pm = np.zeros(len(lv), dtype=np.int64)
    for poly in me.polygons:
        pm[poly.loop_start:poly.loop_start + poly.loop_total] = poly.material_index
    p = _bl_zu_datei(co[lv])
    n = _bl_zu_datei(ln @ M[:3, :3].T)
    rgb = np.asarray(farbe_fn(p, n, pm), dtype=np.float64)
    if multiplizieren:
        alt = np.array([c.color[:] for c in attr.data]).reshape(-1, 4)
        rgb = rgb * alt[:, :3]
    flach = np.c_[np.clip(rgb, 0, 1), np.ones(len(rgb))].reshape(-1)
    attr.data.foreach_set("color", flach.astype(np.float32))
    return attr


def uv_atlas(objekte, gewichte=None, rand=0.003, winkel_grad=50.0, materialien=None):
    """Gemeinsamen UV-Atlas für mehrere Objekte anlegen (Smart-UV je Objekt, dann zusammen packen).
    gewichte: {objektname: Faktor} – z. B. 0,1 für eine Fernstufe, die weniger Texel braucht.
    materialien: nur Flächen mit diesen Materialnamen bekommen Platz im Atlas (andere bleiben bei UV 0)."""
    import bpy
    gewichte = gewichte or {}

    def waehlen(o):
        ok = [materialien is None or (m is not None and m.name in materialien) for m in o.data.materials] or [True]
        for poly in o.data.polygons:
            poly.select = bool(ok[poly.material_index]) if poly.material_index < len(ok) else materialien is None
        return any(p.select for p in o.data.polygons)

    if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    benutzt = []
    for o in objekte:
        if not o.data.uv_layers:
            o.data.uv_layers.new(name="UVMap")
        if not waehlen(o):
            continue
        benutzt.append(o)
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(winkel_grad), island_margin=rand, scale_to_bounds=False,
                                 correct_aspect=True)
        bpy.ops.object.mode_set(mode="OBJECT")
    # Maßstab angleichen: UV-Fläche je Objekt proportional zur 3D-Fläche × Gewicht
    for o in benutzt:
        me = o.data
        pos, _, uv, mat = netz_daten(o)
        sel = np.array([materialien is None or (o.data.materials[k] is not None and o.data.materials[k].name in
                                                materialien) for k in mat], dtype=bool)
        pos, uv = pos[sel], uv[sel]
        a3 = 0.5 * np.linalg.norm(np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0]), axis=1).sum()
        d = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
        a2 = 0.5 * np.abs(d[0][:, 0] * d[1][:, 1] - d[0][:, 1] * d[1][:, 0]).sum()
        f = math.sqrt(max(a3, 1e-12) / max(a2, 1e-12)) * math.sqrt(gewichte.get(o.name, 1.0))
        lay = me.uv_layers.active.data
        u = np.zeros(len(lay) * 2, dtype=np.float32)
        lay.foreach_get("uv", u)
        u = u.reshape(-1, 2)
        for poly in me.polygons:
            if poly.select:
                u[poly.loop_start:poly.loop_start + poly.loop_total] *= f
        lay.foreach_set("uv", u.reshape(-1).astype(np.float32))
    bpy.ops.object.select_all(action="DESELECT")
    for o in benutzt:
        o.select_set(True)
    bpy.context.view_layer.objects.active = benutzt[0]
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.uv.select_all(action="SELECT")
    kw = dict(margin=rand, rotate=True)
    try:
        bpy.ops.uv.pack_islands(scale=True, shape_method="CONCAVE", **kw)
    except TypeError:
        bpy.ops.uv.pack_islands(**kw)
    bpy.ops.object.mode_set(mode="OBJECT")
    return benutzt


def textur_backen(objekte, material_name, groesse, farbe_fn, rand_texel=6):
    """Textur für alle Dreiecke mit Material ``material_name`` (Name oder Menge von Namen) in ``objekte``
    (gemeinsamer UV-Atlas) rechnen. info["material"] nennt das Material je Texel.

    farbe_fn(p (M, 3), n (M, 3), info) -> dict mit "rgb" (M, 3) und optional "rauheit", "metall", "hoehe" (M,).
    info = {"objekt": [Objektname je Texel], "dreieck": …}. Gibt dict mit Bildern (H, W, …) zurück (Zeile 0 unten)."""
    namen = {material_name} if isinstance(material_name, str) else set(material_name)
    pos_l, nrm_l, uv_l, herkunft, matname = [], [], [], [], []
    for o in objekte:
        mi = [i for i, m in enumerate(o.data.materials) if m is not None and m.name in namen]
        if not mi:
            continue
        pos, nrm, uv, mat = netz_daten(o)
        sel = np.isin(mat, mi)
        pos_l.append(pos[sel])
        nrm_l.append(nrm[sel])
        uv_l.append(uv[sel])
        herkunft += [o.name] * int(sel.sum())
        matname += [o.data.materials[k].name for k in mat[sel]]
    pos = np.concatenate(pos_l)
    nrm = np.concatenate(nrm_l)
    uv = np.concatenate(uv_l)
    welcher, bary = uv_rastern(uv, groesse)
    maske, p, n, t = texel_punkte(welcher, bary, pos, nrm)
    herk = np.array(herkunft)[t]
    erg = farbe_fn(p, n, {"objekt": herk, "material": np.array(matname)[t], "dreieck": t, "pos_tris": pos,
                          "nrm_tris": nrm, "welcher": welcher, "bary": bary})
    bilder = {}
    for k, v in erg.items():
        v = np.asarray(v, dtype=np.float64)
        bild = np.zeros((groesse, groesse) + v.shape[1:])
        bild[maske] = v
        bilder[k] = ausdehnen(bild, maske, rand_texel)
    bilder["_maske"] = maske
    return bilder


def bild_anlegen(name, rgb, linear=False):
    """Blender-Bild aus (H, W, 3|4) 0..1 (Zeile 0 unten). linear=False -> sRGB (Grundfarbe, Werte linear übergeben
    und hier nach sRGB gewandelt); linear=True -> Nicht-Farbdaten (Normalen, Rauheit)."""
    import bpy
    rgb = np.asarray(rgb, dtype=np.float64)
    h, w = rgb.shape[:2]
    if rgb.ndim == 2:
        rgb = np.repeat(rgb[..., None], 3, -1)
    if rgb.shape[-1] == 3:
        rgb = np.concatenate([rgb, np.ones((h, w, 1))], -1)
    if not linear:
        c = rgb[..., :3]
        rgb[..., :3] = np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(np.clip(c, 0, 1), 1 / 2.4) - 0.055)
    img = bpy.data.images.get(name) or bpy.data.images.new(name, w, h, alpha=False)
    if img.size[0] != w or img.size[1] != h:
        img.scale(w, h)
    img.colorspace_settings.name = "Non-Color" if linear else "sRGB"
    img.pixels.foreach_set(np.clip(rgb, 0, 1).astype(np.float32).reshape(-1))
    img.file_format = "PNG"
    img.pack()
    return img


def material_mit_textur(material, farbe_bild, rauheit_metall_bild=None, normal_bild=None, normal_staerke=1.0,
                        vertexfarbe=False):
    """Principled-Material mit Bildtexturen verdrahten (glTF-Export erkennt Grundfarbe, ORM, Normalen).
    rauheit_metall_bild: Kanäle G = Rauheit, B = Metall (glTF-Konvention). vertexfarbe=True multipliziert COLOR_0."""
    import bpy  # noqa: F401
    m = material
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = farbe_bild
    tex.interpolation = "Linear"
    if vertexfarbe:
        vc = nt.nodes.new("ShaderNodeVertexColor")
        mul = nt.nodes.new("ShaderNodeMix")
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs[0].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mul.inputs[6])
        nt.links.new(vc.outputs["Color"], mul.inputs[7])
        nt.links.new(mul.outputs[2], b.inputs["Base Color"])
    else:
        nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Base Color"].default_value = (1, 1, 1, 1)
    if rauheit_metall_bild is not None:
        t2 = nt.nodes.new("ShaderNodeTexImage")
        t2.image = rauheit_metall_bild
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(t2.outputs["Color"], sep.inputs[0])
        nt.links.new(sep.outputs[1], b.inputs["Roughness"])
        nt.links.new(sep.outputs[2], b.inputs["Metallic"])
    if normal_bild is not None:
        t3 = nt.nodes.new("ShaderNodeTexImage")
        t3.image = normal_bild
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = normal_staerke
        nt.links.new(t3.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    return m
