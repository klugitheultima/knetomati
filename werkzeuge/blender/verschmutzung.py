"""Verschmutzung und Gebrauchsspuren für fertige Netze (glTF-Primitive), nach festen Regeln statt Zufallsflecken.

Reiner Rechenteil (numpy, ohne bpy). Er arbeitet auf Primitiven im Format von ``core.dienste.glb_skin.mesh_daten``
(``{"material", "positionen", "normalen", "indizes", "uv"?, "farben"?}``) und lässt sich deshalb nachträglich auf
jede GLB anwenden, ohne das Modell neu zu bauen. Koordinaten: Dateiachsen (glTF), **Y oben**.

Zwei Schichten:

1. **Vertexfarbe** (``COLOR_0``, linear, neutral = 1). Die Engine multipliziert sie mit der Materialfarbe, sie kann
   also nur abdunkeln und tönen. Jede Wirkung hat einen Grund am Objekt:
   - *Bodenschmutz*: Spritzwasser und Erde von unten, nach oben weich auslaufend (``schmutz_hoehe``).
   - *Unterseiten*: nach unten zeigende Flächen dunkler (Ruß, kein Regen wäscht sie ab).
   - *Ablagerung*: waagerechte Oberseiten (Leisten, Stufen, Böden) sammeln Staub.
   - *Kanten*: Schmutz und Rost sammeln sich an Knicken und Stößen (Abstand zur nächsten scharfen Kante).
   - *Griffstellen*: Hand- und Trittstellen (Leiter, Griffe, Laufsteg) werden speckig dunkel.
   - *Staub oben*: Ladungsstaub am oberen Rand (z. B. Schüttgut), mit eigener Farbe.
   - *Schlieren*: sehr schwache, senkrecht gestreckte Tonschwankung, damit große Flächen nicht wie Plastik wirken.
   Damit der Verlauf auf großen Flächen sichtbar wird, teilt ``verfeinern`` lange Kanten (getrennt für waagerechte und
   senkrechte Richtung, konform, ohne T-Stöße).

2. **Läufer-Textur** (optional, ``laeufer_textur`` + ``laeufer_uv``): Rost- und Schmutzläufer, die unter der
   Oberkante jeder Fläche beginnen und nach unten auslaufen. Die Textur wiederholt sich nur waagerecht; ``v`` läuft je
   Fläche von 0 (Oberkante) bis 1 (Unterkante), oben und unten sind neutrale Zeilen. Die Textur hat einen neutralen
   Grauwert ``neutral`` (linear; Standard 0,5 = sRGB 188 in der PNG, **nicht** 128) und kann damit auch heller Rost
   auf dunklem Lack zeigen. ``material_faktor`` gibt den dazu passenden baseColorFactor zurück (alte Farbe / wirklich
   gespeicherter Neutralwert), sodass ungestörte Stellen genau die alte Farbe behalten – nicht heller.

   **Farbregel:** Albedo linear = baseColorFactor × Textur (linear gelesen) × COLOR_0; COLOR_0 nur, wenn die
   Vertexfarbe am Material/in der Engine aktiv ist. Der Faktor bleibt **≤ 1**. Ist die alte Farbe heller als der
   Neutralwert (alt / 0,5 > 1), wird nicht der Faktor gekappt, sondern der Neutralwert angehoben:
   ``laeufer_neutral(alt)`` liefert einen Neutralwert ≥ max(alt), mit dem Faktor ≤ 1 und Ergebnis = alt gilt.

Einstieg: ``verschmutzen(prims, parameter, regeln, welt=None)`` -> neue Primitive mit ``farben`` (und ``uv``, wenn
ein Material Läufer bekommt). ``regeln`` je Materialname: Zahl (Stärke 0..1) oder dict
``{"staerke": 1.0, "kanten": True, "verfeinern": True, "laeufer": False}``; fehlende Materialien nutzen
``regeln["_standard"]`` (Standard 1.0).
"""
from __future__ import annotations

import math

import numpy as np

import _patina_kern as _K

STANDARD = {
    "boden_y": 0.0,               # Unterkante (z. B. Schienenoberkante)
    "schmutz_hoehe": 1.6,         # bis hierhin reicht Spritzschmutz (weich auslaufend)
    "schmutz_staerke": 0.45,
    "schmutz_farbe": (0.66, 0.58, 0.48),   # Multiplikator bei voller Wirkung (wie sRGB-Helligkeit gedacht)
    "unterseite_staerke": 0.35,
    "unterseite_farbe": (0.55, 0.53, 0.50),
    "ablage_staerke": 0.30,
    "ablage_farbe": (0.70, 0.64, 0.55),
    "kanten_breite": 0.30,        # m, so weit wirkt eine scharfe Kante in die Fläche
    "kanten_winkel": 35.0,        # Grad: ab diesem Knick zählt eine Kante als scharf
    "kanten_staerke": 0.30,
    "kanten_farbe": (0.72, 0.56, 0.44),    # rostig-schmutzig
    "griffstellen": [],           # [(x, y, z, radius)] in Dateikoordinaten
    "griff_staerke": 0.45,
    "griff_farbe": (0.55, 0.52, 0.48),
    "staub_oben_y": None,         # Oberkante, von der Ladungsstaub ausgeht (None = aus)
    "staub_band": 0.6,
    "staub_staerke": 0.0,
    "staub_farbe": (0.60, 0.55, 0.50),
    "schlieren": 0.06,            # Stärke der senkrecht gestreckten Tonschwankung
    "max_kante": (0.9, 0.6),      # verfeinern: (waagerecht, senkrecht) in m; None = nicht verfeinern
    "min_breite": 0.35,           # verfeinern nur Flächen, die mindestens so breit sind (keine Leisten/Profile)
    "min_wert": 0.35,
    "seed": 1,
}

# ----------------------------------------------------------------------------------------------------------------------
# Rauschen
# ----------------------------------------------------------------------------------------------------------------------


def _hash(ix, iy, iz, seed):
    """Weiterleitung auf ``_patina_kern.hash01`` (Art ``kubisch``, gleiche Werte wie bisher)."""
    return _K.hash01(ix, iy, iz, seed, "kubisch")


def rauschen(p, frequenz=(1.0, 1.0, 1.0), seed=0):
    """Glattes Wertrauschen 0..1 an Punkten p (N, 3); ``frequenz`` je Achse in 1/m (klein = gestreckt).
    Weiterleitung auf ``_patina_kern.rauschen`` (eine Oktave, Art ``kubisch``)."""
    return _K.rauschen(p, 1.0, seed, 1, frequenz, "kubisch")


# ----------------------------------------------------------------------------------------------------------------------
# Netz: verfeinern, Kanten
# ----------------------------------------------------------------------------------------------------------------------


def _kantenmass(a, b, max_kante):
    d = b - a
    lh = np.hypot(d[..., 0], d[..., 2])
    lv = np.abs(d[..., 1])
    return np.sqrt((lh / max_kante[0]) ** 2 + (lv / max_kante[1]) ** 2)


def verfeinern(pos, idx, max_kante, attribute=None, max_runden=14, min_breite=0.0):
    """Lange Kanten konform halbieren (Rot-Grün-Teilung), bis jede Kante kürzer ist als ``max_kante``.

    max_kante: Zahl oder (waagerecht, senkrecht) in m – so wird eine lange, flache Wand vor allem längs geteilt.
    attribute: dict name -> (n, k) je Eckpunkt (z. B. normalen, uv); wird an den neuen Punkten gemittelt.
    min_breite: nur Dreiecke, deren Höhe über der längsten Kante mindestens so groß ist, verlangen eine Teilung
    (schmale Leisten und Profile bleiben grob; Nachbarn werden nur so weit geteilt, wie es die Konformität braucht).
    Gibt (pos, idx, attribute) zurück; Flächen und Ränder bleiben exakt erhalten."""
    if not isinstance(max_kante, (tuple, list)):
        max_kante = (float(max_kante), float(max_kante))
    pos = np.asarray(pos, dtype=np.float64).reshape(-1, 3).copy()
    tri = np.asarray(idx, dtype=np.int64).reshape(-1, 3).copy()
    attr = {k: np.asarray(v, dtype=np.float64).reshape(len(pos), -1).copy() for k, v in (attribute or {}).items()}
    for _ in range(max_runden):
        e = tri[:, [[0, 1], [1, 2], [2, 0]]]                     # (m, 3, 2)
        lang = _kantenmass(pos[e[..., 0]], pos[e[..., 1]], max_kante) > 1.0
        if min_breite > 0:
            a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
            fl = np.linalg.norm(np.cross(b - a, c - a), axis=1)
            lmax = np.max(np.linalg.norm(pos[e[..., 1]] - pos[e[..., 0]], axis=2), axis=1)
            lang &= (fl / np.maximum(lmax, 1e-12) >= min_breite)[:, None]
        if not lang.any():
            break
        schl = np.sort(e, axis=2)
        # eine Kante wird geteilt, wenn sie in irgendeinem Dreieck zu lang ist (symmetrisches Maß -> konform)
        teil = {}
        neu_p, neu_a = [], {k: [] for k in attr}
        for (u, v) in map(tuple, schl[lang]):
            if (u, v) in teil:
                continue
            teil[(u, v)] = len(pos) + len(neu_p)
            neu_p.append((pos[u] + pos[v]) / 2)
            for k in attr:
                neu_a[k].append((attr[k][u] + attr[k][v]) / 2)
        pos = np.vstack([pos, np.array(neu_p)])
        for k in attr:
            w = np.array(neu_a[k])
            if k == "normalen":
                w /= np.maximum(np.linalg.norm(w, axis=1, keepdims=True), 1e-12)
            attr[k] = np.vstack([attr[k], w])
        neu = []
        for t, (a, b, c) in enumerate(tri):
            m = [teil.get((min(a, b), max(a, b))), teil.get((min(b, c), max(b, c))), teil.get((min(c, a), max(c, a)))]
            n = sum(x is not None for x in m)
            if n == 0:
                neu.append((a, b, c))
            elif n == 3:
                ab, bc, ca = m
                neu += [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
            elif n == 1:
                k = next(i for i in range(3) if m[i] is not None)
                p0, p1, p2 = [(a, b, c), (b, c, a), (c, a, b)][k]
                mm = m[k]
                neu += [(p0, mm, p2), (mm, p1, p2)]
            else:
                k = next(i for i in range(3) if m[i] is None)       # ungeteilte Kante p0-p1
                p0, p1, p2 = [(a, b, c), (b, c, a), (c, a, b)][k]
                m12 = m[(k + 1) % 3]
                m20 = m[(k + 2) % 3]
                neu += [(m20, m12, p2)]
                # Viereck p0, p1, m12, m20 über die kürzere Diagonale teilen
                if np.linalg.norm(pos[p0] - pos[m12]) <= np.linalg.norm(pos[p1] - pos[m20]):
                    neu += [(p0, p1, m12), (p0, m12, m20)]
                else:
                    neu += [(p0, p1, m20), (p1, m12, m20)]
        tri = np.array(neu, dtype=np.int64)
    return pos, tri.reshape(-1), attr


def scharfe_kanten(dreiecke, winkel_grad=35.0, genau=1e-4):
    """Scharfe Kanten aus Dreiecken (T, 3, 3) in Weltlage, über alle Teilnetze hinweg (gleiche Lage = gleicher Punkt).

    Scharf ist eine Kante, an der nur eine Fläche hängt (Rand, Stoß an ein anderes Teil) oder an der sich die
    Normalen um mehr als ``winkel_grad`` unterscheiden. Ebene Teilungen (z. B. aus ``verfeinern``) zählen nicht.
    Gibt Strecken (K, 2, 3) zurück. Weiterleitung auf ``_patina_kern.scharfe_kanten`` (konvex und konkav zusammen)."""
    return _K.scharfe_kanten(dreiecke, None, winkel_grad, genau=genau, getrennt=False)


def abstand_zu_strecken(p, strecken, grenze=1.0, block=2048):
    """Kleinster Abstand je Punkt zu den Strecken (K, 2, 3), höchstens ``grenze`` (Weiterleitung auf
    ``_patina_kern.abstand_zu_strecken``)."""
    return _K.abstand_zu_strecken(p, strecken, grenze=grenze, block=block)


# ----------------------------------------------------------------------------------------------------------------------
# Vertexfarbe
# ----------------------------------------------------------------------------------------------------------------------


def _ton(c, s, farbe):
    return c * (1.0 - s[:, None] * (1.0 - np.asarray(farbe, dtype=np.float64)[None, :]))


def farben(pos, nrm, parameter=None, kanten=None, staerke=1.0, mit_kanten=True):
    """Vertexfarbe (N, 3) linear für Punkte ``pos`` mit Normalen ``nrm`` (Weltlage, Dateiachsen).

    kanten: scharfe Kanten (K, 2, 3) aus ``scharfe_kanten`` (None = keine Kantenwirkung).
    staerke: Faktor auf alle Wirkungen (je Material, z. B. 0 für Leuchten)."""
    P = dict(STANDARD)
    P.update(parameter or {})
    p = np.asarray(pos, dtype=np.float64).reshape(-1, 3)
    n = np.asarray(nrm, dtype=np.float64).reshape(-1, 3)
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    c = np.ones((len(p), 3))
    s0 = float(staerke)
    if len(p) == 0 or s0 <= 0:
        return c
    seed = int(P["seed"])
    grob = rauschen(p, (0.9, 0.35, 0.9), seed)                      # langsame Schwankung
    schliere = rauschen(p, (3.5, 0.25, 3.5), seed + 7)               # senkrecht gestreckt
    # Bodenschmutz, Rand zerfasert nach oben (senkrechte Schlieren statt Flecken)
    h = (p[:, 1] - float(P["boden_y"])) / max(float(P["schmutz_hoehe"]), 1e-6)
    h = h - 0.25 * (schliere - 0.5)
    w = np.clip(1.0 - h, 0.0, 1.0) ** 1.6
    c = _ton(c, s0 * float(P["schmutz_staerke"]) * w, P["schmutz_farbe"])
    # Unterseiten
    c = _ton(c, s0 * float(P["unterseite_staerke"]) * np.clip(-n[:, 1], 0, 1) ** 1.5, P["unterseite_farbe"])
    # Ablagerung auf Oberseiten
    oben = np.clip((n[:, 1] - 0.55) / 0.4, 0, 1)
    c = _ton(c, s0 * float(P["ablage_staerke"]) * oben * (0.6 + 0.4 * grob), P["ablage_farbe"])
    # Ladungsstaub vom oberen Rand
    if P["staub_oben_y"] is not None and float(P["staub_staerke"]) > 0:
        d = np.clip((float(P["staub_oben_y"]) - p[:, 1]) / max(float(P["staub_band"]), 1e-6), 0, None)
        w = np.clip(1.0 - d - 0.3 * (schliere - 0.5), 0, 1) ** 1.3 * (0.7 + 0.3 * oben)
        c = _ton(c, s0 * float(P["staub_staerke"]) * w, P["staub_farbe"])
    # Kanten
    if mit_kanten and kanten is not None and len(kanten) and float(P["kanten_staerke"]) > 0:
        br = float(P["kanten_breite"])
        d = abstand_zu_strecken(p, kanten, grenze=br)
        w = np.clip(1.0 - d / br, 0, 1) ** 2 * (0.55 + 0.45 * grob)
        c = _ton(c, s0 * float(P["kanten_staerke"]) * w, P["kanten_farbe"])
    # Griffstellen
    for g in P["griffstellen"] or []:
        x, y, z, r = (float(v) for v in g)
        d = np.linalg.norm(p - np.array([x, y, z]), axis=1) / max(r, 1e-6)
        c = _ton(c, s0 * float(P["griff_staerke"]) * np.clip(1.0 - d, 0, 1) ** 1.2, P["griff_farbe"])
    # Schlieren (sehr schwach)
    c *= (1.0 - s0 * float(P["schlieren"]) * (schliere - 0.5) * 2.0)[:, None]
    c = np.clip(c, float(P["min_wert"]), 1.0)
    return c ** 2.2          # Helligkeit wirkt wie sRGB; COLOR_0 ist linear


# ----------------------------------------------------------------------------------------------------------------------
# Läufer-Textur
# ----------------------------------------------------------------------------------------------------------------------


def laeufer_textur(breite=512, hoehe=512, seed=3, dichte=0.55, neutral=0.5, rost=(2.0, 1.05, 0.62),
                   dunkel=(0.55, 0.50, 0.46), anteil_rost=0.6, start=(0.04, 0.22), laenge=(0.15, 0.65)):
    """Rost-/Schmutzläufer als RGB-Bild (hoehe, breite, 3), Werte 0..1 **linear**, Zeile 0 = Oberkante (v = 0).

    Waagerecht nahtlos wiederholbar. Neutral ist ``neutral`` (Grau, linear); er wird auf den Wert gelegt, der nach dem
    Speichern als 8-Bit-sRGB wirklich gelesen wird (``_patina_kern.neutral_gespeichert``: 0,5 -> sRGB 188 -> 0,5029),
    damit ``material_faktor`` exakt ausgleicht. ``rost`` und ``dunkel`` sind Faktoren auf diesen Wert: Rostläufer
    heller und warm (auf dunklem Lack sichtbar), Schmutzläufer dunkler. Die obersten 3 % und die untersten 3 % bleiben
    neutral. Als PNG mit ``_patina_kern.srgb8`` speichern (sRGB, gerundet)."""
    neutral = _K.neutral_gespeichert(neutral)[1]
    rnd = np.random.default_rng(seed)
    bild = np.ones((hoehe, breite, 3)) * neutral
    v = (np.arange(hoehe) + 0.5) / hoehe
    x = np.arange(breite)
    anzahl = max(1, int(round(dichte * breite / 12)))
    for _ in range(anzahl):
        x0 = rnd.uniform(0, breite)
        bre = rnd.uniform(1.2, 5.0) * breite / 512
        v0 = rnd.uniform(*start)
        lg = rnd.uniform(*laenge)
        st = rnd.uniform(0.35, 1.0)
        ist_rost = rnd.random() < anteil_rost
        ziel = np.clip(np.asarray(rost if ist_rost else dunkel, dtype=np.float64) * neutral, 0, 1)
        dx = (x - x0 + breite / 2) % breite - breite / 2               # nahtlos
        quer = np.exp(-0.5 * (dx / bre) ** 2)
        t = (v - v0) / lg
        laengs = np.where(t < 0, np.exp(-(t * lg / 0.006) ** 2), np.clip(1 - t, 0, 1) ** 1.4)
        # leichtes Pendeln und Abreißen entlang des Läufers
        laengs = laengs * (0.75 + 0.25 * np.sin(v * rnd.uniform(25, 60) + rnd.uniform(0, 6)))
        w = st * laengs[:, None] * quer[None, :]
        bild = bild + w[..., None] * (ziel[None, None, :] - bild)
    rand = max(1, int(0.03 * hoehe))
    bild[:rand] = neutral
    bild[-rand:] = neutral
    return np.clip(bild, 0, 1)


NEUTRAL = 0.5          # Standard-Neutralwert der Läufer-Textur (linear; gespeichert als sRGB 188)


def laeufer_neutral(farben, minimum=NEUTRAL):
    """Neutralwert (linear, so wie er gespeichert gelesen wird) für eine Läufer-Textur, mit dem für alle ``farben``
    (alte baseColorFactor, linear) der Faktor ≤ 1 bleibt und ungestörte Stellen genau die alte Farbe zeigen.

    = gespeicherter Wert von max(``minimum``, hellster Kanal aller Farben). Für dunkle Lacke bleibt es bei 0,5."""
    hell = float(minimum)
    for f in farben:
        hell = max(hell, float(np.max(np.asarray(f[:3], dtype=np.float64))))
    return _K.neutral_gespeichert(min(hell, 1.0))[1]


def material_faktor(faktor, neutral=NEUTRAL):
    """baseColorFactor für ein Material mit Läufer-Textur (Textur neutral = ``neutral`` linear): ungestörte Stellen
    behalten genau die alte Farbe (Faktor × gespeicherter Neutralwert = alt, nicht heller).

    Gerechnet wird mit dem Neutralwert, wie er aus der 8-Bit-sRGB-PNG gelesen wird (0,5 -> 0,5029). Der Faktor ist
    nie größer als 1; wäre er es, ist ``neutral`` zu klein gewählt – dann ``laeufer_neutral(alt)`` nehmen (sonst
    würde hier gekappt und das Material dunkler)."""
    n = _K.neutral_gespeichert(neutral)[1]
    f = np.asarray(faktor[:3], dtype=np.float64) / max(n, 1e-6)
    return [float(min(1.0, x)) for x in f] + [float(faktor[3]) if len(faktor) > 3 else 1.0]


def _komponenten(tri, n):
    """Zusammenhängende Teile über gemeinsame Eckpunkt-Indizes -> Teil-Nr. je Eckpunkt."""
    eltern = np.arange(n)

    def finde(a):
        while eltern[a] != a:
            eltern[a] = eltern[eltern[a]]
            a = eltern[a]
        return a
    for a, b, c in tri:
        ra, rb, rc = finde(a), finde(b), finde(c)
        eltern[rb] = ra
        eltern[finde(rc)] = ra
    return np.array([finde(i) for i in range(n)])


def laeufer_uv(pos, nrm, idx, kachel_m=4.0, seed=0):
    """UV für die Läufer-Textur: u = waagerechte Lage entlang der Fläche / ``kachel_m``, v = 0 an der Oberkante bis 1
    an der Unterkante des zusammenhängenden Teils (je Fläche eines Kastens). Flächen ohne Höhe liegen auf v = 0."""
    p = np.asarray(pos, dtype=np.float64).reshape(-1, 3)
    n = np.asarray(nrm, dtype=np.float64).reshape(-1, 3)
    tri = np.asarray(idx, dtype=np.int64).reshape(-1, 3)
    teil = _komponenten(tri, len(p))
    oben = np.full(len(p), -np.inf)
    unten = np.full(len(p), np.inf)
    ymax = {}
    ymin = {}
    for t in np.unique(teil):
        m = teil == t
        ymax[t], ymin[t] = p[m, 1].max(), p[m, 1].min()
    oben = np.array([ymax[t] for t in teil])
    unten = np.array([ymin[t] for t in teil])
    hoch = oben - unten
    v = np.where(hoch > 1e-4, (oben - p[:, 1]) / np.maximum(hoch, 1e-4), 0.0)
    v = np.clip(v, 0.002, 0.998)
    tang = np.cross(np.array([0.0, 1.0, 0.0])[None, :], n)
    ln = np.linalg.norm(tang, axis=1)
    tang = np.where(ln[:, None] > 0.2, tang / np.maximum(ln, 1e-9)[:, None], np.array([1.0, 0.0, 0.0])[None, :])
    versatz = _hash(teil, teil * 0, teil * 0, seed)                  # jede Fläche anders angesetzt
    u = (p * tang).sum(1) / float(kachel_m) + versatz
    return np.stack([u, v], axis=1)


# ----------------------------------------------------------------------------------------------------------------------
# Einstieg für Primitive
# ----------------------------------------------------------------------------------------------------------------------


def _regel(regeln, name):
    r = (regeln or {}).get(name, (regeln or {}).get("_standard", 1.0))
    if not isinstance(r, dict):
        r = {"staerke": float(r)}
    out = {"staerke": 1.0, "kanten": True, "verfeinern": True, "laeufer": False}
    out.update(r)
    return out


def _flach_normalen(pos, tri):
    n = np.zeros_like(pos)
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    f = np.cross(b - a, c - a)
    for k in range(3):
        np.add.at(n, tri[:, k], f)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def verschmutzen(prims, parameter=None, regeln=None, welt=None, kanten=None, kachel_m=4.0):
    """Primitive (glb_skin-Format) mit Vertexfarbe (und ggf. Läufer-UV) zurückgeben.

    welt: 4x4-Matrix lokal -> Welt (Höhe und Richtung zählen in Weltlage); None = Einheitsmatrix.
    kanten: vorgegebene scharfe Kanten in Weltlage; None = aus diesen Primitiven bestimmen (vor dem Verfeinern).
    Vorhandene ``farben`` werden multipliziert (nur RGB), vorhandene ``uv`` bleiben, außer das Material bekommt
    Läufer. Hat ``farben`` vier Spalten (RGBA), bleibt die Alpha-Spalte unverändert erhalten (Ausgabe RGBA);
    ohne Eingangsfarbe oder mit RGB ist die Ausgabe RGB (n, 3)."""
    P = dict(STANDARD)
    P.update(parameter or {})
    M = np.eye(4) if welt is None else np.asarray(welt, dtype=np.float64)
    R = M[:3, :3]
    Rn = np.linalg.inv(R).T

    def w_pos(x):
        return x @ R.T + M[:3, 3]

    if kanten is None:
        T = [w_pos(np.asarray(q["positionen"], dtype=np.float64))[np.asarray(q["indizes"]).reshape(-1, 3)]
             for q in prims]
        kanten = scharfe_kanten(np.concatenate(T) if T else np.zeros((0, 3, 3)), P["kanten_winkel"])
    out = []
    for q in prims:
        r = _regel(regeln, q["material"])
        pos = np.asarray(q["positionen"], dtype=np.float64).reshape(-1, 3)
        idx = np.asarray(q["indizes"], dtype=np.int64).reshape(-1)
        attr = {}
        for k in ("normalen", "uv", "farben"):
            if q.get(k) is not None:
                attr[k] = np.asarray(q[k], dtype=np.float64).reshape(len(pos), -1)
        if r["staerke"] > 0 and r["verfeinern"] and P["max_kante"]:
            # Verfeinern in Weltlage messen (Skalierung/Drehung des Knotens), Ergebnis lokal
            wp = w_pos(pos)
            wp2, idx, attr2 = verfeinern(wp, idx, P["max_kante"], {**attr, "_lokal": pos},
                                         min_breite=float(P["min_breite"]))
            pos = attr2.pop("_lokal")
            attr = attr2
            del wp2
        tri = idx.reshape(-1, 3)
        nrm = attr.get("normalen")
        if nrm is None:
            nrm = _flach_normalen(pos, tri)
        wp = w_pos(pos)
        wn = nrm @ Rn.T
        c = farben(wp, wn, P, kanten=kanten, staerke=r["staerke"], mit_kanten=r["kanten"])
        if "farben" in attr:
            c = c * attr["farben"][:, :3]
            if attr["farben"].shape[1] >= 4:
                # RGBA rein, RGBA raus: Alpha (Glas, BLEND-/MASK-Abziehbilder) bleibt unverändert, die Patina wirkt
                # nur auf RGB. Neue Punkte beim Verfeinern haben das linear gemittelte Alpha (sieht gleich aus).
                c = np.concatenate([c, attr["farben"][:, 3:4]], axis=1)
        neu = {"material": q["material"], "positionen": pos.astype(np.float32), "indizes": idx.astype(np.int64),
               "normalen": nrm.astype(np.float32), "farben": c.astype(np.float32)}
        if r["laeufer"]:
            neu["uv"] = laeufer_uv(wp, wn, idx, kachel_m, seed=int(P["seed"])).astype(np.float32)
        elif "uv" in attr:
            neu["uv"] = attr["uv"].astype(np.float32)
        for k, v in q.items():
            if k not in neu and k not in ("positionen", "indizes", "normalen", "uv", "farben"):
                neu[k] = v
        out.append(neu)
    return out
