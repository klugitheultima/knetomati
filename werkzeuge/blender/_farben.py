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


def glaetten(labels: np.ndarray, nachbarn: list[np.ndarray], durchgaenge: int = 2, anteil: float = 1.0,
             fest: np.ndarray | None = None) -> tuple[np.ndarray, int]:
    """Einzelne Sprenkel entfernen: Eine Fläche wechselt zum Platz ihrer Nachbarn, wenn mindestens der Anteil
    `anteil` der Nachbarn (mindestens zwei) denselben anderen Platz hat und mehr als Nachbarn mit eigenem Platz.
    anteil=1.0 (Standard): nur echte Inseln, schmale Streifen bleiben. anteil=0.66: Mehrheit (2 von 3), glatter,
    frisst aber sehr schmale Streifen. `fest` (bool je Fläche, z. B. aus Bereichsregeln): diese Flächen bleiben.
    Gibt (neue Labels, Anzahl geänderter Flächen) zurück."""
    labels = np.array(labels, copy=True)
    gesamt = 0
    for _ in range(durchgaenge):
        neu = labels.copy()
        for f, nb in enumerate(nachbarn):
            if len(nb) < 2 or (fest is not None and fest[f]):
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


# ----------------------------------------------------------------------------
# Glättung nach Materialinseln (Grenzlänge) und Mehrheit je geometrischem Teil
# ----------------------------------------------------------------------------
def flaechen_kanten(pos: np.ndarray, schleifen_vertex: np.ndarray, flaeche_von_schleife: np.ndarray,
                    schleife_start: np.ndarray, n_flaechen: int, genauigkeit: float = 1e-5):
    """Gemeinsame Kanten benachbarter Flächen mit Länge (glTF-Nähte verschweißt).
    Gibt (fa, fb, laenge) zurück, je Flächenpaar einmal (fa < fb); mehrere gemeinsame Kanten werden summiert."""
    pos = np.asarray(pos, dtype=np.float64)
    schweiss = schweissen(pos, genauigkeit)
    # Lage je verschweißtem Punkt (erster Vertreter)
    lage = np.zeros((int(schweiss.max()) + 1 if len(schweiss) else 0, 3))
    lage[schweiss] = pos
    v = schweiss[schleifen_vertex]
    nl = len(v)
    leer = (np.zeros(0, dtype=int), np.zeros(0, dtype=int), np.zeros(0))
    if nl == 0:
        return leer
    idx = np.arange(nl)
    ende = np.append(schleife_start[1:], nl)[flaeche_von_schleife]
    nxt = np.where(idx + 1 >= ende, schleife_start[flaeche_von_schleife], idx + 1)
    a, b = v, v[nxt]
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    ok = lo != hi
    lo, hi, fl = lo[ok], hi[ok], flaeche_von_schleife[ok]
    schluessel = lo.astype(np.int64) * (int(schweiss.max()) + 1) + hi
    ordnung = np.argsort(schluessel, kind="stable")
    schluessel, fl, lo, hi = schluessel[ordnung], fl[ordnung], lo[ordnung], hi[ordnung]
    paare: dict[tuple[int, int], float] = {}
    n = len(schluessel)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and schluessel[j + 1] == schluessel[i]:
            j += 1
        if j > i and j - i < 4:
            laenge = float(np.linalg.norm(lage[lo[i]] - lage[hi[i]]))
            grp = sorted(set(int(x) for x in fl[i:j + 1]))
            for x in range(len(grp)):
                for y in range(x + 1, len(grp)):
                    k = (grp[x], grp[y])
                    paare[k] = paare.get(k, 0.0) + laenge
        i = j + 1
    if not paare:
        return leer
    k = np.array(list(paare.keys()), dtype=int)
    return k[:, 0], k[:, 1], np.array(list(paare.values()), dtype=float)


def material_inseln(labels: np.ndarray, fa: np.ndarray, fb: np.ndarray) -> np.ndarray:
    """Zusammenhängende Flächen gleichen Materials (über gemeinsame Kanten): Inselnummer je Fläche."""
    labels = np.asarray(labels)
    gleich = labels[fa] == labels[fb]
    return vereinigen(len(labels), zip(fa[gleich].tolist(), fb[gleich].tolist()))


def kleine_inseln_aufloesen(labels: np.ndarray, fa: np.ndarray, fb: np.ndarray, laenge: np.ndarray, flaeche: np.ndarray,
                            min_flaeche: float = 0.0, min_anteil: float = 0.0, teile: np.ndarray | None = None,
                            teil_anteil: float = 0.0, fest: np.ndarray | None = None, lab: np.ndarray | None = None,
                            verwandt: float | None = None, l_gewicht: float = 0.4, runden: int = 20) -> tuple[np.ndarray, int, int]:
    """Kleine Materialinseln übernehmen das Material des Nachbarn, der sie am längsten umrandet.

    Eine Insel (zusammenhängende Flächen gleichen Materials) ist klein, wenn ihre Fläche unter `min_flaeche`
    (Modelleinheiten²) liegt oder unter `min_anteil` der Gesamtfläche.
    Mit `teile` (Teilnummer je Fläche, z. B. ebene Bereiche nach Knickwinkel) zählen nur Kanten innerhalb eines Teils:
    Inseln sind dann Flecken in einem Teil und gehen an einen Nachbarn im selben Teil. Klein ist ein Fleck dann auch,
    wenn sein Material zusammen weniger als `teil_anteil` der Teilfläche hält (Anteil am Teil).
    Inseln mit einer Fläche aus `fest` (Bereichsregeln) bleiben, wie sie sind; sie dienen aber als Nachbarn.
    Mit `lab` und `verwandt` (Lab-Abstand, Helligkeit mit `l_gewicht`) wechselt eine Insel nur zu einem Material,
    dessen mittlere Farbe ihrer eigenen ähnelt: andersfarbige Kleinteile (Licht, Warnstreifen) bleiben.
    Nachbarn, die selbst nicht klein sind, gehen vor (kein Tauschen zweier Kleininseln); eine Insel, deren Nachbar in
    dieser Runde schon gewechselt hat, wartet auf die nächste Runde. Gibt (Labels, geänderte Flächen, Wechsel) zurück."""
    labels = np.array(labels, copy=True)
    start = labels.copy()
    flaeche = np.asarray(flaeche, dtype=float)
    fa, fb, laenge = np.asarray(fa, dtype=int), np.asarray(fb, dtype=int), np.asarray(laenge, dtype=float)
    nf = len(labels)
    gesamt = float(flaeche.sum()) or 1.0
    lg = _lg(lab, l_gewicht) if (lab is not None and verwandt) else None
    tf = None
    if teile is not None:
        teile = np.asarray(teile, dtype=np.int64)
        innen = teile[fa] == teile[fb]
        fa, fb, laenge = fa[innen], fb[innen], laenge[innen]
        tf = np.bincount(teile, weights=flaeche)
    if nf == 0 or len(fa) == 0:
        return labels, 0, 0
    fest_m = np.zeros(nf, dtype=bool) if fest is None else np.asarray(fest, dtype=bool)
    wechsel = 0
    for _ in range(max(1, int(runden))):
        insel = material_inseln(labels, fa, fb)
        ni = int(insel.max()) + 1
        fl = np.bincount(insel, weights=flaeche, minlength=ni)
        erste = np.zeros(ni, dtype=int)
        erste[insel[::-1]] = np.arange(nf)[::-1]          # eine Fläche je Insel
        lab_i = labels[erste]
        klein = np.zeros(ni, dtype=bool)
        if min_flaeche > 0:
            klein |= fl < float(min_flaeche)
        if min_anteil > 0:
            klein |= fl < float(min_anteil) * gesamt
        if tf is not None and teil_anteil > 0:
            t_i = teile[erste]
            nl = int(labels.max()) + 1
            mat_im_teil = np.bincount(teile * nl + labels, weights=flaeche, minlength=(int(teile.max()) + 1) * nl)
            klein |= mat_im_teil[t_i * nl + lab_i] < float(teil_anteil) * tf[t_i]
        klein[np.unique(insel[fest_m])] = False
        if not klein.any():
            break
        ia, ib = insel[fa], insel[fb]
        g = ia != ib
        # Grenzlänge je (Insel, Nachbarinsel), beide Richtungen
        von = np.concatenate([ia[g], ib[g]])
        zu = np.concatenate([ib[g], ia[g]])
        ll = np.concatenate([laenge[g], laenge[g]])
        k = von.astype(np.int64) * ni + zu
        u, inv = np.unique(k, return_inverse=True)
        summe = np.bincount(inv, weights=ll)
        nachbar: dict[int, list[tuple[int, float]]] = {}
        for key, l_ in zip(u.tolist(), summe.tolist()):
            nachbar.setdefault(key // ni, []).append((key % ni, l_))
        zentren = {}
        if lg is not None:
            for p in np.unique(labels):
                m = labels == p
                zentren[int(p)] = (lg[m] * flaeche[m, None]).sum(0) / max(flaeche[m].sum(), 1e-12)
        neu_lab_i = lab_i.copy()
        beruehrt = np.zeros(ni, dtype=bool)
        n_runde = 0
        for i_ in sorted(np.flatnonzero(klein).tolist(), key=lambda x: fl[x]):
            nb = nachbar.get(i_)
            if not nb or any(beruehrt[j] for j, _l in nb):
                continue
            je_ziel: dict[int, list[float]] = {}
            for j, l_ in nb:
                z = int(lab_i[j])
                if z == lab_i[i_]:
                    continue
                e = je_ziel.setdefault(z, [0.0, 0.0])
                e[0 if klein[j] else 1] += l_
            # stabile Nachbarn zuerst (Grenzlänge zu nicht kleinen Inseln), dann gesamte Grenzlänge
            reihe = sorted(je_ziel.items(), key=lambda kv: (-(kv[1][1] > 0), -(kv[1][1] or kv[1][0])))
            m = None
            for z, _w in reihe:
                if zentren:
                    if m is None:
                        m = insel == i_
                    eig = (lg[m] * flaeche[m, None]).sum(0) / max(flaeche[m].sum(), 1e-12)
                    if float(np.linalg.norm(eig - zentren[z])) > float(verwandt):
                        continue
                neu_lab_i[i_] = z
                beruehrt[i_] = True
                for j, _l in nb:
                    beruehrt[j] = True
                n_runde += 1
                break
        if not n_runde:
            break
        labels = neu_lab_i[insel]
        wechsel += n_runde
    return labels, int((labels != start).sum()), wechsel


def teil_mehrheit(teile: np.ndarray, labels: np.ndarray, flaeche: np.ndarray, min_anteil: float = 0.5,
                  fest: np.ndarray | None = None, schuetz: np.ndarray | None = None,
                  mindest_flaechen: int = 2) -> tuple[np.ndarray, int, int]:
    """Je geometrischem Teil (z. B. ebener Bereich nach Knickwinkel) bekommt jede Fläche das Material, das im Teil
    die meiste Fläche hat – wenn es mindestens `min_anteil` der (nicht festen) Teilfläche hält. Ohne Farbprüfung:
    ein Teil ist danach einheitlich. `fest` (Bereichsregeln) und `schuetz` (z. B. dünne Teile) bleiben, wie sie sind.
    Gibt (neue Labels, geänderte Flächen, vereinheitlichte Teile) zurück."""
    labels = np.array(labels, copy=True)
    teile = np.asarray(teile)
    flaeche = np.asarray(flaeche, dtype=float)
    frei = np.ones(len(labels), dtype=bool)
    if fest is not None:
        frei &= ~np.asarray(fest, dtype=bool)
    if schuetz is not None:
        frei &= ~np.asarray(schuetz, dtype=bool)
    geaendert = n_teile = 0
    for t in np.unique(teile):
        idx = np.flatnonzero((teile == t) & frei)
        if len(idx) < mindest_flaechen or len(np.unique(labels[idx])) < 2:
            continue
        w = np.bincount(labels[idx], weights=flaeche[idx])
        sw = w.sum()
        if sw <= 0:
            continue
        g = int(w.argmax())
        if w[g] / sw < float(min_anteil) - 1e-12:
            continue
        wechsel = idx[labels[idx] != g]
        labels[wechsel] = g
        geaendert += len(wechsel)
        n_teile += 1
    return labels, geaendert, n_teile


# ----------------------------------------------------------------------------
# Bereichsregeln: Box / Ebene / Kugel / Zylinderschale / Material / Farbe -> Platz
# ----------------------------------------------------------------------------
REGEL_ARTEN = ("box", "ebene", "kugel", "punkte", "zylinderschale", "material", "farbe")


def _trennen_modul():
    try:
        import _trennen as tr
    except ImportError:   # Import als Paket (Tests)
        from . import _trennen as tr
    return tr


def bereichsregeln_vorbereiten(regeln: list[dict], platznamen: list[str], bmin, bmax, oben: str = "+Y") -> list[dict]:
    """Prüft Bereichsregeln und rechnet relative Angaben um (Datei-Koordinaten, wie die Trennregeln).

    Regel = Bereich wie in `_trennen` (art box | ebene | kugel | zylinderschale | material | farbe, relativ, und, ohne)
    plus `platz` (Name eines der Plätze) und optional `richtung` [x, y, z] mit `winkel` (Grad, Standard 45): nur
    Flächen, deren Normale höchstens so weit von der Richtung abweicht. Spätere Regeln gewinnen.
    Fehler: ValueError mit Klartext."""
    tr = _trennen_modul()
    if not regeln:
        return []
    if not isinstance(regeln, list):
        raise ValueError("bereichsregeln: Liste erwartet")
    namen = {str(n).casefold(): i for i, n in enumerate(platznamen)}
    aus = []
    for i, r in enumerate(regeln):
        if not isinstance(r, dict):
            raise ValueError(f"Bereichsregel {i + 1}: dict erwartet")
        platz = str(r.get("platz") or "").strip()
        if not platz:
            raise ValueError(f"Bereichsregel {i + 1}: Feld „platz“ fehlt")
        if platz.casefold() not in namen:
            raise ValueError(f"Bereichsregel {i + 1}: Platz „{platz}“ ist nicht unter den Plätzen ({', '.join(platznamen)})")
        if r.get("art") not in REGEL_ARTEN:
            raise ValueError(f"Bereichsregel {i + 1}: Art {r.get('art')!r} (erlaubt: {', '.join(REGEL_ARTEN)})")
        try:
            b = tr._absolut_bereich({k: v for k, v in r.items() if k not in ("platz", "richtung", "winkel", "name")},
                                    bmin, bmax, oben)
            tr._pruefen(b, i)
            for x in (b.get("und") or []) + (b.get("ohne") or []):
                tr._pruefen(x, i)
        except tr.RegelFehler as e:
            raise ValueError(f"Bereichsregel {i + 1}: {e}") from None
        richtung = r.get("richtung")
        if richtung is not None:
            rv = np.asarray(richtung, dtype=float).reshape(-1)
            if len(rv) != 3 or np.linalg.norm(rv) < 1e-12:
                raise ValueError(f"Bereichsregel {i + 1}: richtung braucht drei Zahlen ≠ 0")
            b["_richtung"] = (rv / np.linalg.norm(rv)).tolist()
            b["_winkel"] = float(r.get("winkel", 45.0))
        b["_platz"] = namen[platz.casefold()]
        b["_name"] = str(r.get("name") or f"regel_{i + 1}")
        aus.append(b)
    return aus


def bereichsregeln_anwenden(regeln: list[dict], P: np.ndarray, A: np.ndarray, N: np.ndarray, oben: str, bmin, bmax,
                            kontext: dict | None = None) -> tuple[np.ndarray, list[dict]]:
    """Platz je Fläche aus vorbereiteten Bereichsregeln (-1 = keine Regel). P, N: Flächenmitten und -normalen in
    Datei-Koordinaten. kontext: {"material": [Name je Fläche], "farbe_lab": (n,3)} für die Arten material/farbe.
    Gibt (platz_je_flaeche, bericht [{name, platz, flaechen, anteil}]) zurück."""
    tr = _trennen_modul()
    P = np.asarray(P, dtype=float)
    A = np.asarray(A, dtype=float)
    platz = np.full(len(P), -1, dtype=int)
    gesamt = float(A.sum()) or 1.0
    kx = dict(kontext or {})
    kx.setdefault("normalen", N)
    kx.setdefault("flaechen", (P, A, N))
    bericht = []
    for b in regeln:
        m = tr.maske(b, P, A, oben, bmin, bmax, kx)
        if b.get("_richtung") is not None and len(P):
            nn = np.asarray(N, dtype=float)
            nn = nn / np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-12)
            m &= nn @ np.asarray(b["_richtung"]) >= np.cos(np.radians(b["_winkel"]))
        platz[m] = b["_platz"]
        bericht.append({"name": b["_name"], "platz": int(b["_platz"]), "flaechen": int(m.sum()),
                        "anteil": round(float(A[m].sum() / gesamt), 4)})
    return platz, bericht
