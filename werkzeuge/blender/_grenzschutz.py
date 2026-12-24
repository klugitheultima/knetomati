"""Reine Rechenlogik für den Grenzschutz beim Reduzieren (nur numpy, kein bpy).

Problem: Der Decimate-Kollaps rechnet nur mit der Form. In ebenen Flächen kostet es nichts, eine Kante über eine
Material- oder Farbgrenze hinweg zusammenzufassen – die Grenze zerfranst (Zweifarb-Lack, Zierstreifen, Warnmarkierung).
Lösung: Bereiche je Fläche bestimmen (Material, sonst Farbbereich aus den Vertexfarben), die Eckpunkte auf den
Grenzen in eine Gruppe mit Gewicht 0 legen (Blender-Decimate: Gewicht 0 = nicht anfassen) und den Rest normal
reduzieren. Die Grenzlinien bleiben dadurch exakt; dafür kosten sie Eckpunkte. Wird das zu teuer für das Ziel,
schützt man nur die deutlichen Grenzen (größerer Farbabstand) oder gibt den Schutz auf (mit Hinweis).
"""
from __future__ import annotations

import numpy as np

try:
    import _farben as fb
except ImportError:   # Import als Paket (Tests)
    from . import _farben as fb

SCHWELLEN = (12.0, 20.0, 30.0)   # Lab-Abstand, ab dem zwei Farbbereiche getrennt bleiben (Stufen bei knappem Budget)
ANTEIL_MAX = 0.5                 # geschützte Punkte höchstens so viel vom Punkte-Ziel (≈ Dreiecksziel / 2)


def nachbarn_aus_kanten(kante_je_schleife: np.ndarray, flaeche_je_schleife: np.ndarray, n_flaechen: int,
                        max_nachbarn: int = 8) -> np.ndarray:
    """Nachbarflächen über gemeinsame Kanten (geschweißtes Netz) als Tabelle (n_flaechen, max_nachbarn), leer = -1.
    Nur Kanten mit genau zwei Flächen zählen (Ränder und nicht-mannigfaltige Kanten trennen keine Bereiche)."""
    k = np.asarray(kante_je_schleife, dtype=np.int64)
    f = np.asarray(flaeche_je_schleife, dtype=np.int64)
    ordnung = np.argsort(k, kind="stable")
    k, f = k[ordnung], f[ordnung]
    tab = np.full((n_flaechen, max_nachbarn), -1, dtype=np.int64)
    if len(k) < 2:
        return tab
    gleich = k[1:] == k[:-1]
    davor = np.concatenate([[False], gleich[:-1]])
    danach = np.concatenate([gleich[1:], [False]])
    paar = gleich & ~davor & ~danach           # Kante mit genau zwei Schleifen
    a, b = f[:-1][paar], f[1:][paar]
    ok = a != b
    a, b = a[ok], b[ok]
    von = np.concatenate([a, b])
    zu = np.concatenate([b, a])
    o = np.argsort(von, kind="stable")
    von, zu = von[o], zu[o]
    anfang = np.searchsorted(von, von, side="left")
    platz = np.arange(len(von)) - anfang
    m = platz < max_nachbarn
    tab[von[m], platz[m]] = zu[m]
    return tab


def glaetten(labels: np.ndarray, nachbarn: np.ndarray, durchgaenge: int = 3) -> np.ndarray:
    """Sprenkel entfernen (vektorisiert): Eine Fläche übernimmt den Bereich, den die Mehrheit (≥ 2 und mehr als der
    eigene) ihrer Nachbarn hat."""
    labels = np.array(labels, copy=True)
    gueltig = nachbarn >= 0
    for _ in range(durchgaenge):
        nl = np.where(gueltig, labels[np.maximum(nachbarn, 0)], -1)
        eigen = (nl == labels[:, None]).sum(1)
        bester, beste_zahl = labels.copy(), np.zeros(len(labels), dtype=int)
        for j in range(nachbarn.shape[1]):
            kand = nl[:, j]
            zahl = (nl == kand[:, None]).sum(1)
            besser = (kand >= 0) & (kand != labels) & (zahl > beste_zahl)
            bester = np.where(besser, kand, bester)
            beste_zahl = np.where(besser, zahl, beste_zahl)
        wechsel = (beste_zahl >= 2) & (beste_zahl > eigen)
        if not wechsel.any():
            break
        labels = np.where(wechsel, bester, labels)
    return labels


def farbbereiche(lab: np.ndarray, flaeche: np.ndarray, nachbarn: np.ndarray, schwelle: float = 12.0,
                 k: int = 8, seed: int = 1, stichprobe: int = 30000) -> np.ndarray:
    """Farbbereich je Fläche: gewichtetes k-means im Lab-Raum (auf einer Stichprobe, dann jede Fläche zur nächsten
    Mitte), Cluster näher als `schwelle` vereinigt, Sprenkel geglättet (sonst wäre jedes Rauschpixel eine Grenze)."""
    n = len(lab)
    if n == 0:
        return np.zeros(0, dtype=int)
    rng = np.random.default_rng(seed)
    idx = rng.choice(n, stichprobe, replace=False) if n > stichprobe else np.arange(n)
    zentren, lab_s = fb.kmeans(lab[idx], flaeche[idx], k, seed=seed)
    zentren, _ = fb.cluster_verschmelzen(zentren, lab_s, flaeche[idx], schwelle)
    labels = np.zeros(n, dtype=int)
    best = np.full(n, np.inf)
    for j, z in enumerate(zentren):
        d = ((lab - z) ** 2).sum(1)
        besser = d < best
        labels[besser], best[besser] = j, d[besser]
    return glaetten(labels, nachbarn)


def grenzpunkte(flaeche_je_schleife: np.ndarray, vertex_je_schleife: np.ndarray, labels: np.ndarray,
                n_punkte: int) -> np.ndarray:
    """Eckpunkte, an denen Flächen verschiedener Bereiche zusammenstoßen (bool je Punkt)."""
    lab_schleife = labels[flaeche_je_schleife]
    lo = np.full(n_punkte, np.iinfo(np.int64).max, dtype=np.int64)
    hi = np.full(n_punkte, np.iinfo(np.int64).min, dtype=np.int64)
    np.minimum.at(lo, vertex_je_schleife, lab_schleife)
    np.maximum.at(hi, vertex_je_schleife, lab_schleife)
    benutzt = hi >= lo
    return benutzt & (lo != hi)


def budget(ziel_dreiecke: int, n_geschuetzt: int, anteil: float = ANTEIL_MAX) -> bool:
    """Passt der Schutz ins Ziel? Ein geschlossenes Dreiecksnetz hat etwa halb so viele Punkte wie Dreiecke."""
    return n_geschuetzt <= anteil * max(ziel_dreiecke, 1) / 2.0
