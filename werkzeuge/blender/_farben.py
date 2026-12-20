"""Reine Rechenlogik für die Materialplätze (nur numpy, kein bpy): Farbräume, k-means, Zuordnung, Glättung.

Wird vom Blender-Skript `materialien.py` und von den Tests benutzt.
Farben nach außen: sRGB-Hex ("#d9661a"). Gerechnet wird im Lab-Raum (CIE76, D65).
"""
from __future__ import annotations

import numpy as np

NORM_OHNE_ZIEL = 4.0       # normierter Farbabstand (Abstand / Toleranz) für Plätze ohne Erkennungsfarbe oder sehr weit weg
STANDARD_TOLERANZ = 22.0   # Lab-Abstand, innerhalb dessen ein Cluster als „Platz gefunden“ gilt


# ----------------------------------------------------------------------------
# Farbräume
# ----------------------------------------------------------------------------
def hex_zu_srgb(h: str) -> np.ndarray:
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])


def srgb_zu_hex(c) -> str:
    c = np.clip(np.asarray(c, dtype=float)[:3], 0, 1)
    return "#" + "".join(f"{int(round(v * 255)):02x}" for v in c)


def srgb_zu_linear(c):
    c = np.asarray(c, dtype=float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_zu_srgb(c):
    c = np.clip(np.asarray(c, dtype=float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


_M = np.array([[0.4124564, 0.3575761, 0.1804375],
               [0.2126729, 0.7151522, 0.0721750],
               [0.0193339, 0.1191920, 0.9503041]])
_WEISS = np.array([0.95047, 1.0, 1.08883])


def linear_zu_lab(rgb) -> np.ndarray:
    """Lineares RGB (…,3) -> Lab (…,3)."""
    xyz = np.asarray(rgb, dtype=float) @ _M.T / _WEISS
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def srgb_zu_lab(rgb) -> np.ndarray:
    return linear_zu_lab(srgb_zu_linear(rgb))


def hex_zu_lab(h: str) -> np.ndarray:
    return srgb_zu_lab(hex_zu_srgb(h))


def lab_zu_srgb(lab) -> np.ndarray:
    lab = np.asarray(lab, dtype=float)
    fy = (lab[..., 0] + 16) / 116
    fx = fy + lab[..., 1] / 500
    fz = fy - lab[..., 2] / 200
    def finv(t):
        return np.where(t ** 3 > 216 / 24389, t ** 3, (116 * t - 16) / (24389 / 27))
    xyz = np.stack([finv(fx), finv(fy), finv(fz)], axis=-1) * _WEISS
    return linear_zu_srgb(xyz @ np.linalg.inv(_M).T)


def abstand(a, b) -> np.ndarray:
    """ΔE76 (euklidisch im Lab-Raum)."""
    return np.linalg.norm(np.asarray(a, dtype=float) - np.asarray(b, dtype=float), axis=-1)


# ----------------------------------------------------------------------------
# k-means (gewichtet, deterministisch)
# ----------------------------------------------------------------------------
def kmeans(punkte: np.ndarray, gewichte: np.ndarray, k: int, seed: int = 1, runden: int = 40):
    """Gewichtetes k-means++ mit festem Seed. Liefert (zentren (k',3), labels (n,)); k' <= k, wenn es weniger
    verschiedene Punkte gibt. Leere Cluster werden entfernt."""
    p = np.asarray(punkte, dtype=float)
    w = np.asarray(gewichte, dtype=float)
    n = len(p)
    if n == 0:
        return np.zeros((0, 3)), np.zeros(0, dtype=int)
    k = max(1, min(int(k), n))
    rng = np.random.default_rng(seed)
    w = np.where(w > 0, w, 1e-12)
    # k-means++: erster Mittelpunkt nach Gewicht, weitere nach Gewicht × Abstand²
    z = [p[rng.choice(n, p=w / w.sum())]]
    d2 = ((p - z[0]) ** 2).sum(1)
    for _ in range(1, k):
        s = w * d2
        if s.sum() <= 1e-12:
            break
        z.append(p[rng.choice(n, p=s / s.sum())])
        d2 = np.minimum(d2, ((p - z[-1]) ** 2).sum(1))
    z = np.array(z)
    labels = np.zeros(n, dtype=int)
    for _ in range(runden):
        d = ((p[:, None, :] - z[None, :, :]) ** 2).sum(2)
        neu = d.argmin(1)
        if _ and (neu == labels).all():
            break
        labels = neu
        for j in range(len(z)):
            m = labels == j
            if m.any():
                z[j] = (p[m] * w[m, None]).sum(0) / w[m].sum()
    benutzt = np.unique(labels)
    umbenennen = {int(a): i for i, a in enumerate(benutzt)}
    labels = np.array([umbenennen[int(a)] for a in labels])
    return z[benutzt], labels


def cluster_verschmelzen(zentren: np.ndarray, labels: np.ndarray, gewichte: np.ndarray, grenze: float = 7.0):
    """k-means zerlegt eine gleichmäßige Farbe gern in Scheiben. Cluster, deren Mitten näher als `grenze`
    (Lab) beieinander liegen, werden zu einem vereinigt (nach Gewicht gemittelt). Gibt (zentren, labels) zurück."""
    z = [np.array(c, dtype=float) for c in zentren]
    gew = [float(gewichte[labels == i].sum()) for i in range(len(z))]
    karte = list(range(len(z)))
    while len(z) > 1:
        best = None
        for i in range(len(z)):
            for j in range(i + 1, len(z)):
                dist = float(abstand(z[i], z[j]))
                if dist < grenze and (best is None or dist < best[0]):
                    best = (dist, i, j)
        if best is None:
            break
        _, i, j = best
        w = gew[i] + gew[j] or 1.0
        z[i] = (z[i] * gew[i] + z[j] * gew[j]) / w
        gew[i] = w
        del z[j], gew[j]
        karte = [i if k == j else (k - 1 if k > j else k) for k in karte]
    return np.array(z), np.array([karte[int(l)] for l in labels], dtype=int)


# ----------------------------------------------------------------------------
# Zuordnung Cluster -> Plätze
# ----------------------------------------------------------------------------
def _ziele(platz: dict) -> list[tuple[np.ndarray, float]]:
    """Erkennungsziele eines Platzes: [(Lab-Mitte, Toleranz)]. Fehlt `erkennung`, gilt die Standardfarbe."""
    ziele = []
    for e in platz.get("erkennung") or []:
        tol = float(e.get("toleranz") or STANDARD_TOLERANZ)
        if e.get("lab"):
            ziele.append((np.array(e["lab"], dtype=float), tol))
        elif e.get("farbe"):
            ziele.append((hex_zu_lab(e["farbe"]), tol))
    if not ziele and platz.get("farbe"):
        ziele.append((hex_zu_lab(platz["farbe"]), STANDARD_TOLERANZ))
    return ziele


def platz_abstand(zentrum_lab, platz: dict) -> tuple[float, float]:
    """(kleinster Abstand zu einem Ziel des Platzes, Toleranz dieses Ziels). Ohne Ziel: (inf, Standard)."""
    best, tol = float("inf"), STANDARD_TOLERANZ
    for lab, t in _ziele(platz):
        d = float(abstand(zentrum_lab, lab))
        if d < best:
            best, tol = d, t
    return best, tol


def zuordnen(zentren_lab: np.ndarray, anteile: np.ndarray, plaetze: list[dict]) -> dict:
    """Ordnet Cluster den Plätzen zu.

    1. Jeder Platz bekommt höchstens einen „eigenen“ Cluster: das billigste Paar zuerst, nur wenn der Abstand
       innerhalb der Toleranz des Platzes liegt (Platz gefunden).
    2. Übrige Cluster gehen an den nächstgelegenen gefundenen Platz (so ist jede Fläche versorgt);
       liegt der Abstand über dessen Toleranz, gibt es eine Warnung.
    Gibt {"cluster_platz": [index je Cluster], "gefunden": [bool je Platz], "abstand": [je Cluster],
          "warnungen": [text]} zurück."""
    nc, npl = len(zentren_lab), len(plaetze)
    warn: list[str] = []
    if npl == 0:
        return {"cluster_platz": [-1] * nc, "gefunden": [], "abstand": [0.0] * nc, "warnungen": ["Keine Materialplätze angegeben."]}
    kosten = np.full((nc, npl), np.inf)
    tol = np.full((nc, npl), STANDARD_TOLERANZ)
    for c in range(nc):
        for p in range(npl):
            kosten[c, p], tol[c, p] = platz_abstand(zentren_lab[c], plaetze[p])
    cluster_platz = [-1] * nc
    gefunden = [False] * npl
    eigen: list[tuple[int, int]] = []
    paare = sorted(((kosten[c, p], c, p) for c in range(nc) for p in range(npl) if np.isfinite(kosten[c, p])))
    for d, c, p in paare:
        if cluster_platz[c] != -1 or gefunden[p]:
            continue
        if d <= tol[c, p]:
            cluster_platz[c] = p
            gefunden[p] = True
            eigen.append((c, p))
    abst = [0.0] * nc
    for c in range(nc):
        if cluster_platz[c] != -1:
            abst[c] = float(kosten[c, cluster_platz[c]])
            continue
        # Rest: nächster gefundener Platz (sonst irgendein Platz mit Ziel, sonst der erste)
        kandidaten = [p for p in range(npl) if gefunden[p]] or [p for p in range(npl) if np.isfinite(kosten[c, p])] or [0]
        p = min(kandidaten, key=lambda q: kosten[c, q])
        cluster_platz[c] = p
        abst[c] = float(kosten[c, p]) if np.isfinite(kosten[c, p]) else 0.0
        if np.isfinite(kosten[c, p]) and kosten[c, p] > tol[c, p]:
            warn.append(f"{anteile[c] * 100:.1f} % der Fläche passen farblich zu keinem Platz (Abstand {kosten[c, p]:.0f}); "
                        f"gehen an „{plaetze[p]['name']}“.")
    for p in range(npl):
        if not gefunden[p]:
            warn.append(f"„{plaetze[p]['name']}“ nicht gefunden: keine Farbe im Modell liegt in seinem Erkennungsbereich.")
    norm = np.where(np.isfinite(kosten), kosten / np.maximum(tol, 1e-6), NORM_OHNE_ZIEL)
    return {"cluster_platz": cluster_platz, "gefunden": gefunden, "abstand": abst, "warnungen": warn,
            "norm": np.minimum(norm, NORM_OHNE_ZIEL), "eigen": eigen}


# ----------------------------------------------------------------------------
# Flächen: Nachbarschaft und Glättung
# ----------------------------------------------------------------------------
def schweissen(pos: np.ndarray, genauigkeit: float = 1e-5) -> np.ndarray:
    """Eckpunkte gleicher Lage bekommen dieselbe Nummer (glTF-Nähte). Gibt die Nummer je Eckpunkt zurück."""
    q = np.round(np.asarray(pos) / genauigkeit).astype(np.int64)
    _, schweiss = np.unique(q, axis=0, return_inverse=True)
    return schweiss.reshape(-1)


def flaechen_nachbarn(pos: np.ndarray, schleifen_vertex: np.ndarray, flaeche_von_schleife: np.ndarray,
                      schleife_start: np.ndarray, n_flaechen: int, genauigkeit: float = 1e-5) -> list[np.ndarray]:
    """Nachbarflächen über gemeinsame Kanten. Eckpunkte gleicher Lage gelten als dieselben (glTF-Nähte).
    pos (nv,3), schleifen_vertex (nl,), flaeche_von_schleife (nl,), schleife_start (nf,) = erste Schleife je Fläche."""
    schweiss = schweissen(pos, genauigkeit)
    v = schweiss[schleifen_vertex]
    nl = len(v)
    idx = np.arange(nl)
    nxt = idx + 1
    ende = np.append(schleife_start[1:], nl)[flaeche_von_schleife]
    nxt = np.where(nxt >= ende, schleife_start[flaeche_von_schleife], nxt)
    a, b = v, v[nxt]
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    ok = lo != hi
    schluessel = lo[ok].astype(np.int64) * (int(schweiss.max()) + 1) + hi[ok]
    fl = flaeche_von_schleife[ok]
    ordnung = np.argsort(schluessel, kind="stable")
    schluessel, fl = schluessel[ordnung], fl[ordnung]
    nachbarn: list[list[int]] = [[] for _ in range(n_flaechen)]
    i = 0
    n = len(schluessel)
    while i < n:
        j = i
        while j + 1 < n and schluessel[j + 1] == schluessel[i]:
            j += 1
        if j > i and j - i < 4:   # nicht-mannigfaltige Kanten (>2 Flächen) ignorieren wir nicht, aber begrenzen
            grp = fl[i:j + 1]
            for x in grp:
                for y in grp:
                    if x != y:
                        nachbarn[x].append(int(y))
        i = j + 1
    return [np.array(sorted(set(x)), dtype=int) for x in nachbarn]


def glaetten(labels: np.ndarray, nachbarn: list[np.ndarray], durchgaenge: int = 2, anteil: float = 1.0) -> tuple[np.ndarray, int]:
    """Einzelne Sprenkel entfernen: Eine Fläche wechselt zum Platz ihrer Nachbarn, wenn mindestens der Anteil
    `anteil` der Nachbarn (mindestens zwei) denselben anderen Platz hat und mehr als Nachbarn mit eigenem Platz.
    anteil=1.0 (Standard): nur echte Inseln, schmale Streifen bleiben. anteil=0.66: Mehrheit (2 von 3), glatter,
    frisst aber sehr schmale Streifen.
    Gibt (neue Labels, Anzahl geänderter Flächen) zurück."""
    labels = np.array(labels, copy=True)
    gesamt = 0
    for _ in range(durchgaenge):
        neu = labels.copy()
        for f, nb in enumerate(nachbarn):
            if len(nb) < 2:
                continue
            l = labels[nb]
            werte, zahl = np.unique(l, return_counts=True)
            i = int(zahl.argmax())
            eigene = int((l == labels[f]).sum())
            if werte[i] != labels[f] and zahl[i] >= anteil * len(nb) - 1e-9 and zahl[i] > eigene:
                neu[f] = werte[i]
        geaendert = int((neu != labels).sum())
        labels = neu
        gesamt += geaendert
        if not geaendert:
            break
    return labels, gesamt


# ----------------------------------------------------------------------------
# Geometrie als Merkmal: Inseln, Bereiche, Hinweise, Kosten, Mehrheit
# ----------------------------------------------------------------------------
# Gewichte der Katalog-Hinweise (in Einheiten „normierter Farbabstand“: 1.0 = Toleranz des Platzes).
# Die Farbe bleibt das Hauptmerkmal; ein einzelner Hinweis kann höchstens ±0.5·Gewicht verschieben.
GEO_GEWICHT = {"duenn": 0.8, "flaechig": 0.4, "hoehe": 0.6, "normale": 0.5}
EIGEN_BONUS = 0.35          # kleiner Bonus für das 1:1-Farbpaar (Cluster, Platz): Tie-Breaker bei gleicher Farbe
DUENN_VON, DUENN_BIS = 0.03, 0.10   # Dicke relativ zur Modelldiagonale: ≤ VON ist dünn (1.0), ≥ BIS ist dick (0.0)


def vereinigen(n: int, paare) -> np.ndarray:
    """Union-Find: Gruppennummer (0…g-1) je Element, Paare = Iterable[(a, b)]."""
    eltern = list(range(n))

    def wurzel(x):
        while eltern[x] != x:
            eltern[x] = eltern[eltern[x]]
            x = eltern[x]
        return x
    for a, b in paare:
        ra, rb = wurzel(int(a)), wurzel(int(b))
        if ra != rb:
            eltern[max(ra, rb)] = min(ra, rb)
    w = np.array([wurzel(i) for i in range(n)], dtype=np.int64)
    _, nr = np.unique(w, return_inverse=True)
    return nr.reshape(-1)


def inseln(schweiss_je_schleife: np.ndarray, flaeche_von_schleife: np.ndarray, n_flaechen: int) -> np.ndarray:
    """Zusammenhängende Teile: Flächen, die einen (verschweißten) Eckpunkt teilen, gehören zur selben Insel."""
    erste: dict[int, int] = {}
    paare = []
    for v, f in zip(schweiss_je_schleife.tolist(), flaeche_von_schleife.tolist()):
        g = erste.setdefault(v, f)
        if g != f:
            paare.append((g, f))
    return vereinigen(n_flaechen, paare)


def bereiche(nachbarn: list[np.ndarray], normalen: np.ndarray, grenzwinkel: float = 40.0) -> np.ndarray:
    """Flache Paneele: Nachbarflächen mit Knickwinkel unter `grenzwinkel` (Grad) gehören zusammen."""
    c = np.cos(np.radians(grenzwinkel))
    paare = [(f, g) for f, nb in enumerate(nachbarn) for g in nb if g > f and float(normalen[f] @ normalen[g]) > c]
    return vereinigen(len(nachbarn), paare)


def duenn_wert(dicke_rel: np.ndarray) -> np.ndarray:
    """Dicke relativ zur Modelldiagonale -> 0 (dick) … 1 (dünn)."""
    return np.clip((DUENN_BIS - np.asarray(dicke_rel, dtype=float)) / (DUENN_BIS - DUENN_VON), 0.0, 1.0)


def hinweise(platz: dict) -> dict:
    """Geometrie-Hinweise eines Platzes (alle optional): {"duenn": bool, "flaechig": bool, "hoehe": (lo, hi),
    "normale": "oben"|"seite"|"unten", "gewicht": float}. Leeres Dict = keine Hinweise."""
    h = {}
    if platz.get("bevorzugt_duenn"):
        h["duenn"] = True
    if platz.get("flaechig"):
        h["flaechig"] = True
    ho = platz.get("hoehe")
    if ho and len(ho) == 2:
        h["hoehe"] = (float(min(ho)), float(max(ho)))
    nm = str(platz.get("normale") or "").strip().lower()
    if nm in ("oben", "seite", "unten"):
        h["normale"] = nm
    if h:
        h["gewicht"] = float(platz.get("geo_gewicht", 1.0))
    return h


def geo_passung(h: dict, duenn: np.ndarray, hoehe: np.ndarray, nz: np.ndarray) -> np.ndarray:
    """Zusatzkosten eines Platzes je Fläche aus seinen Hinweisen, jeder Hinweis in [-0.5·w, +0.5·w]
    (Treffer belohnt, Verfehlen bestraft). Ohne Hinweise: 0."""
    n = len(duenn)
    k = np.zeros(n)
    if not h:
        return k
    g = h.get("gewicht", 1.0)
    if h.get("duenn"):
        k += GEO_GEWICHT["duenn"] * g * (0.5 - duenn)
    if h.get("flaechig"):
        k += GEO_GEWICHT["flaechig"] * g * (0.5 - (1.0 - duenn))
    if "hoehe" in h:
        lo, hi = h["hoehe"]
        aussen = np.maximum(np.maximum(lo - hoehe, hoehe - hi), 0.0)
        passt = 1.0 - np.clip(aussen / 0.15, 0.0, 1.0)
        k += GEO_GEWICHT["hoehe"] * g * (0.5 - passt)
    if "normale" in h:
        nm = h["normale"]
        if nm == "oben":
            passt = np.clip((nz - 0.2) / 0.5, 0.0, 1.0)
        elif nm == "unten":
            passt = np.clip((-nz - 0.2) / 0.5, 0.0, 1.0)
        else:
            passt = np.clip((0.7 - np.abs(nz)) / 0.4, 0.0, 1.0)
        k += GEO_GEWICHT["normale"] * g * (0.5 - passt)
    return k


def flaechen_kosten(cluster_labels: np.ndarray, zuo: dict, plaetze: list[dict], duenn: np.ndarray,
                    hoehe: np.ndarray, nz: np.ndarray, geometrie: bool = True) -> np.ndarray:
    """Kosten (nf, nplaetze): normierter Farbabstand des Clusters der Fläche plus Geometrie-Passung,
    minus Bonus für das 1:1-Farbpaar. Die Fläche geht an den billigsten Platz."""
    norm = zuo["norm"]
    kosten = norm[cluster_labels].astype(float).copy()
    for c, p in zuo["eigen"]:
        kosten[cluster_labels == c, p] -= EIGEN_BONUS
    if geometrie:
        for p, pl in enumerate(plaetze):
            kosten[:, p] += geo_passung(hinweise(pl), duenn, hoehe, nz)
    return kosten


def _lg(lab: np.ndarray, l_gewicht: float) -> np.ndarray:
    return np.asarray(lab, dtype=float) * np.array([l_gewicht, 1.0, 1.0])


def bereich_mehrheit(gruppen: np.ndarray, kosten: np.ndarray, labels: np.ndarray, lab: np.ndarray, flaeche: np.ndarray,
                     schuetz: np.ndarray | None = None, verwandt: float = 15.0, ausreisser: float = 20.0,
                     l_gewicht: float = 0.4, mindest_flaechen: int = 4, nur: np.ndarray | None = None) -> tuple[np.ndarray, int, int]:
    """Glättung nach Bereichen (Paneele) oder Inseln. Je Gruppe gewinnt das Material mit den kleinsten mittleren
    Kosten (Fläche gewichtet, Farbe und Geometrie). Eine Fläche wechselt zu ihm nur, wenn die Gruppe dort
    „farblich einheitlich“ ist, also (1) ihr bisheriges Material farblich mit dem Gewinner verwandt ist (Abstand
    der mittleren Materialfarben <= `verwandt`) und (2) ihre eigene Farbe nicht mehr als `ausreisser` vom
    Gewinnerfarbton abweicht. Andersfarbiges (Warnstreifen, Licht) behält die Flächenzuweisung. Der Abstand zählt
    die Helligkeit nur mit `l_gewicht`: TRELLIS backt Schatten in die Farbe, Farbton und Sättigung sind
    verlässlicher. `schuetz` (bool je Fläche): geometrisch eigenständige Flächen (dünne Teile) bleiben, wie sie sind.
    `nur` (bool je Gruppennummer) begrenzt auf bestimmte Gruppen.
    Gibt (neue Labels, geänderte Flächen, vereinheitlichte Gruppen) zurück."""
    neu = np.array(labels, copy=True)
    lg = _lg(lab, l_gewicht)
    zentren = {}
    for p in np.unique(labels):
        m = labels == p
        zentren[int(p)] = (lg[m] * flaeche[m, None]).sum(0) / max(flaeche[m].sum(), 1e-12)
    geaendert = 0
    gruppen_n = 0
    for gid in np.unique(gruppen):
        if nur is not None and not nur[gid]:
            continue
        idx = np.flatnonzero(gruppen == gid)
        if len(idx) < mindest_flaechen or len(np.unique(labels[idx])) < 2:
            continue
        w = flaeche[idx]
        sw = w.sum()
        if sw <= 0:
            continue
        gewinner = int(((kosten[idx] * w[:, None]).sum(0) / sw).argmin())
        zg = zentren.get(gewinner)
        if zg is None:
            continue
        n_vorher = geaendert
        for f in idx:
            l = int(labels[f])
            if l == gewinner or (schuetz is not None and schuetz[f]):
                continue
            if float(np.linalg.norm(zentren[l] - zg)) <= verwandt and float(np.linalg.norm(lg[f] - zg)) <= ausreisser:
                neu[f] = gewinner
                geaendert += 1
        if geaendert > n_vorher:
            gruppen_n += 1
    return neu, geaendert, gruppen_n
