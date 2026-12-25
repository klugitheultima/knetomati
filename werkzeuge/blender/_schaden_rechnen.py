"""Schadenszustände – Rechenteil ohne bpy (numpy): Verformungen, Bruch-Keime, Ruhelage der Bruchstücke.

Alles in **Dateiachsen** (X quer, Y oben, Front −Z), Meter. Die Verformungen bekommen eine feste Referenz-Hülle
(``ref = (min, max)`` des intakten Modells in LOD0), damit dieselben Parameter auf jede Detailstufe genau gleich wirken.
Zufall nur über ``np.random.default_rng(seed)`` – gleicher Seed, gleiches Ergebnis.

Operationen (Felder siehe ``STANDARD``; Beschreibung in planung/technik/schaden.md):
  stauchen (Alias platt)  Höhe × hoehe_faktor, seitlich ausbeulen, Knickfalten
  umknicken               oberhalb knick_hoehe um eine waagrechte Achse umbiegen (Winkel, Biegeradius)
  eindruecken             Delle: Punkt, Richtung, Radius, Tiefe
  zerbrechen              Schnittebenen oder Voronoi-Zellen (nur Planung hier; das Schneiden macht schaden.py)
"""
from __future__ import annotations

import math

import numpy as np

ZUSTAENDE = ("beschaedigt", "eingedrueckt", "umgeknickt", "platt", "zerbrochen")
OPERATIONEN = ("stauchen", "umknicken", "eindruecken", "zerbrechen")
ALIAS = {"platt": "stauchen", "stauchung": "stauchen", "delle": "eindruecken", "knicken": "umknicken",
         "brechen": "zerbrechen"}

STANDARD = {
    "stauchen": {
        "hoehe_faktor": 0.35,      # neue Höhe = Faktor × alte Höhe (Boden bleibt)
        "ausbeulen": 0.04,         # m: größte seitliche Ausbeulung (in halber Höhe, nach außen)
        "falten": 2,               # Zahl der Knickfalten über die Höhe (0 = keine)
        "falten_tiefe": 0.02,      # m: Ausschlag der Falten (Richtung aus dem Seed)
        "schraeg": 0.0,            # m: oben seitlich versetzt (Richtung aus dem Seed)
        "rauschen": 0.004,         # m: kleine unregelmäßige Verbeulung
        "scheiben": 6,             # zusätzliche waagrechte Schnitte für die Auflösung (nur mit Ausbeulen/Falten)
    },
    "umknicken": {
        "knick_hoehe": None,       # m über dem Boden bzw. ab dem Anfang des Bauteils (None = knick_rel × Länge)
        "knick_rel": 0.3,
        "achse": "x",              # Knickachse: x | y | z | [x, z] | [x, y, z] (quer zu „laengs“)
        "laengs": [0.0, 1.0, 0.0], # Richtung des Bauteils, das umknickt (Standard: senkrecht; Schrankenarm: [1, 0, 0])
        "winkel": 75.0,            # Grad
        "richtung": 1,             # +1 / −1: nach welcher Seite das Oberteil fällt
        "radius": 0.05,            # m Biegeradius (0 = scharfer Knick)
        "scheiben": None,          # Schnitte in der Biegezone (None = automatisch)
        "boden_klemmen": True,     # nichts unter den Boden biegen
    },
    "eindruecken": {
        "punkt": "vorn",           # [x, y, z] | oben | vorn | hinten | links | rechts
        "hoehe_rel": 0.6,          # bei vorn/hinten/links/rechts: Höhe des Punkts (Anteil)
        "versatz": [0.0, 0.0, 0.0],
        "richtung": None,          # Druckrichtung [x, y, z]; None = von der Seite nach innen
        "radius": 0.25,            # m
        "tiefe": 0.06,             # m
        "raster": 6,               # Schnitte je Richtung im Dellenbereich (Auflösung)
    },
    "zerbrechen": {
        "modus": "voronoi",        # voronoi | ebenen | teile (nur in vorhandene Bauteile zerfallen, ohne Schnitte)
        "stuecke": 5,
        "ebenen": None,            # feste Schnittebenen [{punkt, normale}] (statt Zufall)
        "zentrum": None,           # Einschlagpunkt [x, y, z]: Keime dort dichter (voronoi)
        "streuung": 0.08,          # m: Bruchstücke so weit zusätzlich nach außen
        "kippen": True,            # auf die größte stabile Fläche legen
        "aufrecht": 0.5,           # alte Unterseite behalten, wenn sie stabil und ≥ Anteil der größten Fläche ist
        "drehen": 25.0,            # Grad: zufällige Drehung um die Hochachse beim Ablegen
        "abstand": 0.01,           # m: Mindestabstand der Bruchstücke (Hüllen)
        "stehen_lassen": False,    # Stücke, die schon auf dem Boden stehen (Stumpf, Pfosten), bleiben, wo sie sind
        "lose_teile": "behalten",  # behalten | abtrennen: Bauteile ohne Kontakt im Stück werden eigene Stücke
        "kleinteile_weg": 0.0,     # m: Netzinseln kleiner als das (Nagelköpfe, Aufkleber) entfallen im Bruchzustand
    },
}


def operation_normalisieren(op: dict) -> dict:
    """{"art": …, …} mit Standardwerten; unbekannte Felder sind ein Fehler (Tippfehler fallen sofort auf)."""
    if not isinstance(op, dict):
        raise ValueError("Operation muss ein Objekt sein")
    art = ALIAS.get(str(op.get("art", "")).lower(), str(op.get("art", "")).lower())
    if art not in STANDARD:
        raise ValueError(f"Unbekannte Operation „{op.get('art')}“ (bekannt: {', '.join(OPERATIONEN)})")
    p = dict(STANDARD[art])
    unbekannt = [k for k in op if k not in p and k != "art"]
    if unbekannt:
        raise ValueError(f"{art}: unbekannte Felder {unbekannt}")
    p.update({k: v for k, v in op.items() if k != "art" and v is not None})
    p["art"] = art
    return p


def spec_normalisieren(spec: dict) -> dict:
    """Spezifikation prüfen und vervollständigen (ohne Dateien zu lesen)."""
    if not isinstance(spec, dict):
        raise ValueError("Spezifikation muss ein Objekt sein")
    zs = spec.get("zustaende")
    if not isinstance(zs, list) or not zs:
        raise ValueError("zustaende: Liste mit mindestens einem Zustand fehlt")
    namen = set()
    out = []
    for i, z in enumerate(zs):
        name = str(z.get("name", "")).strip().lower()
        if name not in ZUSTAENDE:
            raise ValueError(f"Zustand {i + 1}: Name „{z.get('name')}“ – erlaubt sind {', '.join(ZUSTAENDE)}")
        if name in namen:
            raise ValueError(f"Zustand „{name}“ doppelt")
        namen.add(name)
        ops = [operation_normalisieren(o) for o in (z.get("operationen") or [])]
        if not ops:
            raise ValueError(f"Zustand „{name}“: keine operationen")
        if any(o["art"] == "zerbrechen" for o in ops[:-1]):
            raise ValueError(f"Zustand „{name}“: zerbrechen muss die letzte Operation sein")
        out.append({"name": name, "seed": int(z.get("seed", i + 1)), "operationen": ops,
                    "budget": z.get("budget")})
    kante = dict({"art": "auto", "farbe": "#6e6253", "material": None}, **(spec.get("bruchkante") or {}))
    if kante["art"] not in ("auto", "vertexfarbe", "material", "keine"):
        raise ValueError("bruchkante.art: auto | vertexfarbe | material | keine")
    return {**spec, "zustaende": out, "bruchkante": kante,
            "zerstoert_zustand": str(spec.get("zerstoert_zustand") or "zerbrochen")}


def budget_von(spec_budget, lod: int) -> int | None:
    """Budget einer LOD aus {"lod0": 1450, "lod1": 220} oder [1450, 220]."""
    if spec_budget is None:
        return None
    if isinstance(spec_budget, (list, tuple)):
        return int(spec_budget[lod]) if lod < len(spec_budget) and spec_budget[lod] else None
    if isinstance(spec_budget, dict):
        v = spec_budget.get(f"lod{lod}", spec_budget.get(str(lod)))
        return int(v) if v else None
    return int(spec_budget) if lod == 0 else None


# ---------------------------------------------------------------------------------------------------------------------
# Hilfen

def _rng(seed: int, salz: int = 0) -> np.random.Generator:
    return np.random.default_rng([int(seed) & 0xFFFFFFFF, int(salz)])


def _waagrecht(v) -> np.ndarray:
    v = np.asarray(v, float).copy()
    v[1] = 0.0
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else np.array([1.0, 0.0, 0.0])


def _achse(a) -> np.ndarray:
    if isinstance(a, str):
        a = {"x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1], "-x": [-1, 0, 0], "-y": [0, -1, 0],
             "-z": [0, 0, -1]}.get(a.lower())
        if a is None:
            raise ValueError("achse: x | y | z | [x, z] | [x, y, z]")
        return np.asarray(a, float)
    a = list(a)
    if len(a) == 2:
        return _waagrecht([a[0], 0.0, a[1]])
    v = np.asarray(a, float)
    return v / (np.linalg.norm(v) or 1.0)


def _glatt_rauschen(P: np.ndarray, rng: np.random.Generator, skala: float, terme: int = 4) -> np.ndarray:
    """Glattes Rauschen (Summe von Sinuswellen) je Punkt in [-1, 1]^3 – deterministisch über rng."""
    out = np.zeros_like(P)
    for _ in range(terme):
        k = rng.normal(size=(3, 3)) / max(skala, 1e-6)
        ph = rng.uniform(0, 2 * math.pi, size=3)
        out += np.sin(P @ k + ph)
    return out / terme


# ---------------------------------------------------------------------------------------------------------------------
# Verformungen (Punkte n×3 in Dateiachsen)

def stauchen(P: np.ndarray, p: dict, ref, seed: int) -> np.ndarray:
    mn, mx = (np.asarray(x, float) for x in ref)
    H = max(mx[1] - mn[1], 1e-9)
    mitte = (mn + mx) / 2
    halb = np.maximum((mx - mn) / 2, 1e-6)
    rng = _rng(seed, 11)
    t = np.clip((P[:, 1] - mn[1]) / H, 0.0, 1.0)
    Q = P.copy()
    Q[:, 1] = mn[1] + (P[:, 1] - mn[1]) * float(p["hoehe_faktor"])
    # Ausbeulen: in halber Höhe am stärksten, nach außen (relativ zur Lage in der Hülle)
    rel = np.stack([(P[:, 0] - mitte[0]) / halb[0], np.zeros(len(P)), (P[:, 2] - mitte[2]) / halb[2]], axis=1)
    beule = np.sin(math.pi * t)
    Q += rel * (float(p["ausbeulen"]) * beule)[:, None] * np.array([1.0, 0.0, 1.0])
    # Knickfalten: Zickzack über die Höhe in einer zufälligen waagrechten Richtung
    if int(p["falten"]) > 0 and float(p["falten_tiefe"]):
        w = rng.uniform(0, 2 * math.pi)
        d = np.array([math.cos(w), 0.0, math.sin(w)])
        Q += d * (float(p["falten_tiefe"]) * np.sin(math.pi * int(p["falten"]) * t))[:, None]
    if float(p["schraeg"]):
        w = rng.uniform(0, 2 * math.pi)
        Q += np.array([math.cos(w), 0.0, math.sin(w)]) * (float(p["schraeg"]) * t)[:, None]
    if float(p["rauschen"]):
        Q += _glatt_rauschen(P, rng, float(np.linalg.norm(mx - mn)) / 3) * float(p["rauschen"]) \
            * np.sin(math.pi * t)[:, None]
    Q[:, 1] = np.maximum(Q[:, 1], mn[1])
    return Q


def _knick_achsen(p: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(A Knickachse, U Bauteilrichtung, D Fallrichtung) – orthonormal."""
    U = np.asarray(p.get("laengs") or [0.0, 1.0, 0.0], float)
    U = U / (np.linalg.norm(U) or 1.0)
    A = _achse(p["achse"])
    A = A - (A @ U) * U
    if np.linalg.norm(A) < 1e-6:
        raise ValueError("umknicken: achse darf nicht in Richtung „laengs“ liegen")
    A /= np.linalg.norm(A)
    D = np.cross(A, U) * (1 if float(p["richtung"]) >= 0 else -1)
    return A, U, D / np.linalg.norm(D)


def _ecken(ref) -> np.ndarray:
    mn, mx = (np.asarray(x, float) for x in ref)
    return np.array([[x, y, z] for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])])


def knick_hoehe(p: dict, ref) -> float:
    """Lage des Knicks entlang „laengs“ (absolut, als Skalarprodukt mit U)."""
    _, U, _ = _knick_achsen(p)
    proj = _ecken(ref) @ U
    if p.get("knick_hoehe") is not None:
        return float(proj.min() + float(p["knick_hoehe"]))
    return float(proj.min() + float(p["knick_rel"]) * (proj.max() - proj.min()))


def biege_radius(p: dict, ref) -> float:
    """Radius der Mittellinie in der Biegezone: mindestens halbe Dicke (in Fallrichtung) + 5 %, sonst stülpt sich
    die Innenseite um."""
    mn, mx = (np.asarray(x, float) for x in ref)
    _, _, D = _knick_achsen(p)
    halb = float(np.abs((_ecken(ref) - (mn + mx) / 2) @ D).max())
    return max(float(p["radius"]), halb * 1.05 + 1e-4)


def umknicken(P: np.ndarray, p: dict, ref, seed: int) -> np.ndarray:
    """Biegung um die Achse A an der Stelle h entlang der Bauteilrichtung U („laengs“, Standard senkrecht): davor bleibt
    alles, in der Biegezone (Länge R·θ) ein Bogen, danach gerade weiter in der gekippten Richtung. Fallrichtung
    D = A × U (mal Vorzeichen); die Biegemitte liegt im Abstand R (Mittellinie) auf der Fallseite."""
    mn, mx = (np.asarray(x, float) for x in ref)
    h = knick_hoehe(p, ref)
    A, U, D = _knick_achsen(p)
    th = math.radians(float(p["winkel"]))
    R0 = biege_radius(p, ref)
    L = R0 * th
    mitte = (mn + mx) / 2
    a = (P - mitte) @ A                     # entlang der Achse: bleibt
    w = (P - mitte) @ D                     # quer (in Fallrichtung)
    s = P @ U - h                           # Weg über den Knick hinaus
    Q = P.copy()
    zone = s > 0
    if not zone.any():
        return Q
    sz, wz = s[zone], w[zone]
    theta = np.minimum(sz / R0, th)
    rho = R0 - wz
    q_w = R0 - rho * np.cos(theta)
    q_s = rho * np.sin(theta)
    rest = np.maximum(sz - L, 0.0)          # nach der Biegezone: gerade weiter
    q_w += rest * math.sin(th)
    q_s += rest * math.cos(th)
    basis = mitte - (mitte @ U - h) * U
    Q[zone] = basis + a[zone, None] * A + q_w[:, None] * D + q_s[:, None] * U
    if p.get("boden_klemmen", True):
        Q[:, 1] = np.maximum(Q[:, 1], mn[1])
    return Q


def dellen_punkt(p: dict, ref) -> tuple[np.ndarray, np.ndarray]:
    """(Punkt, Druckrichtung) der Delle in Dateiachsen."""
    mn, mx = (np.asarray(x, float) for x in ref)
    c = (mn + mx) / 2
    y = mn[1] + float(p.get("hoehe_rel", 0.6)) * (mx[1] - mn[1])
    seiten = {"oben": (np.array([c[0], mx[1], c[2]]), [0, -1, 0]),
              "vorn": (np.array([c[0], y, mn[2]]), [0, 0, 1]),
              "hinten": (np.array([c[0], y, mx[2]]), [0, 0, -1]),
              "links": (np.array([mn[0], y, c[2]]), [1, 0, 0]),
              "rechts": (np.array([mx[0], y, c[2]]), [-1, 0, 0])}
    pk = p["punkt"]
    if isinstance(pk, str):
        if pk not in seiten:
            raise ValueError("eindruecken.punkt: [x,y,z] | oben | vorn | hinten | links | rechts")
        q, d = seiten[pk]
    else:
        q = np.asarray(pk, float)
        d = c - q
        d[1] = 0.0 if np.linalg.norm(d[[0, 2]]) > 1e-6 else -1.0
    q = q + np.asarray(p.get("versatz") or [0, 0, 0], float)
    if p.get("richtung") is not None:
        d = p["richtung"]
    d = np.asarray(d, float)
    return q, d / (np.linalg.norm(d) or 1.0)


def eindruecken(P: np.ndarray, p: dict, ref, seed: int) -> np.ndarray:
    q, d = dellen_punkt(p, ref)
    r = max(float(p["radius"]), 1e-6)
    t = float(p["tiefe"])
    rel = P - q
    vor = rel @ d                                  # wie weit hinter der Druckstelle (in Druckrichtung)
    quer = np.linalg.norm(rel - vor[:, None] * d, axis=1)
    rad = np.sqrt(quer ** 2 + np.minimum(vor, 0) ** 2)  # vor der Fläche zählt auch der Abstand nach vorn
    f = np.clip(1.0 - (rad / r) ** 2, 0.0, 1.0) ** 2
    f *= np.clip(1.0 - np.maximum(vor, 0) / (r + t), 0.0, 1.0)   # hinten (andere Wand) kaum
    rng = _rng(seed, 23)
    f *= 1.0 + 0.15 * _glatt_rauschen(P, rng, r)[:, 0]
    return P + d * (t * f)[:, None]


VERFORMUNG = {"stauchen": stauchen, "umknicken": umknicken, "eindruecken": eindruecken}


def verformen(P: np.ndarray, op: dict, ref, seed: int) -> np.ndarray:
    return VERFORMUNG[op["art"]](np.asarray(P, float), op, ref, seed)


def schnitte_fuer(op: dict, ref) -> list[tuple[np.ndarray, np.ndarray, tuple]]:
    """Zusätzliche Schnittebenen für die Auflösung vor einer Verformung: [(punkt, normale, (box_min, box_max))].
    Die Box begrenzt, welche Flächen geschnitten werden."""
    mn, mx = (np.asarray(x, float) for x in ref)
    pad = 0.01 * float(np.linalg.norm(mx - mn))
    out = []
    if op["art"] == "stauchen":
        if float(op["ausbeulen"]) or int(op["falten"]) or float(op["schraeg"]):
            n = max(int(op["scheiben"]), 2 * int(op["falten"]) + 1)
            for k in range(1, n + 1):
                y = mn[1] + (mx[1] - mn[1]) * k / (n + 1)
                out.append((np.array([0.0, y, 0.0]), np.array([0.0, 1.0, 0.0]), (mn - pad, mx + pad)))
    elif op["art"] == "umknicken":
        h = knick_hoehe(op, ref)
        _, U, _ = _knick_achsen(op)
        th = math.radians(float(op["winkel"]))
        L = biege_radius(op, ref) * th
        n = op.get("scheiben")
        n = int(n) if n is not None else max(2, int(math.ceil(math.degrees(th) / 12)))
        for t in [h] + ([h + L * k / n for k in range(1, n + 1)] if L > 1e-6 else []):
            out.append((U * t, U.copy(), (mn - pad, mx + pad)))
    elif op["art"] == "eindruecken":
        q, d = dellen_punkt(op, ref)
        r = float(op["radius"])
        # zwei Richtungen quer zur Druckrichtung
        hilf = np.array([0.0, 1.0, 0.0]) if abs(d[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
        e1 = np.cross(d, hilf)
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(d, e1)
        n = max(int(op["raster"]), 1)
        box = (q - r - pad, q + r + pad)
        for e in (e1, e2):
            for k in range(n):
                s = -r + 2 * r * (k + 0.5) / n
                out.append((q + e * s, e, box))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Zerbrechen: Keime / Ebenen

def voronoi_keime(op: dict, ref, seed: int) -> np.ndarray:
    """Keime in der Hülle (etwas eingerückt); mit ``zentrum`` dichter um den Einschlag."""
    mn, mx = (np.asarray(x, float) for x in ref)
    n = max(int(op["stuecke"]), 2)
    rng = _rng(seed, 37)
    span = mx - mn
    innen_mn, innen_mx = mn + 0.12 * span, mx - 0.12 * span
    K = rng.uniform(innen_mn, innen_mx, size=(n, 3))
    if op.get("zentrum") is not None:
        z = np.asarray(op["zentrum"], float)
        f = rng.uniform(0.25, 1.0, size=(n, 1)) ** 1.5
        K = z + (K - z) * f
    # Keime nicht zu nah beieinander (sonst Splitter): einfache Abstoßung
    dmin = 0.35 * float(np.linalg.norm(span)) / n ** (1 / 3)
    for _ in range(30):
        bew = False
        for i in range(n):
            for j in range(i + 1, n):
                v = K[j] - K[i]
                d = float(np.linalg.norm(v))
                if d < dmin:
                    v = v / d if d > 1e-9 else rng.normal(size=3)
                    K[i] -= v * (dmin - d) / 2
                    K[j] += v * (dmin - d) / 2
                    bew = True
        K = np.clip(K, innen_mn, innen_mx)
        if not bew:
            break
    return K


def voronoi_ebenen(K: np.ndarray, i: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """Halbräume der Zelle i: (punkt, normale) – behalten wird die Seite (p − punkt)·normale ≤ 0."""
    out = []
    for j in range(len(K)):
        if j == i:
            continue
        n = K[j] - K[i]
        ln = np.linalg.norm(n)
        if ln < 1e-9:
            continue
        out.append(((K[i] + K[j]) / 2, n / ln))
    return out


def zufalls_ebene(mitte: np.ndarray, rng: np.random.Generator, steil: float = 0.75) -> tuple[np.ndarray, np.ndarray]:
    """Zufällige Schnittebene durch ``mitte``; meist steil (Normale eher waagrecht), damit Brocken entstehen."""
    w = rng.uniform(0, 2 * math.pi)
    neig = rng.uniform(-1, 1) * (1 - steil)
    n = np.array([math.cos(w), neig, math.sin(w)])
    return np.asarray(mitte, float), n / np.linalg.norm(n)


# ---------------------------------------------------------------------------------------------------------------------
# Masse, Schwerpunkt, Ruhelage

def volumen_schwerpunkt(V: np.ndarray, F: np.ndarray) -> tuple[float, np.ndarray]:
    """(Volumen, Schwerpunkt) eines geschlossenen Dreiecksnetzes (Tetraeder zum Ursprung). Bei (fast) offenem/flachem
    Netz: Flächen-Schwerpunkt und Fläche × 1 mm als Ersatzvolumen."""
    V = np.asarray(V, float)
    F = np.asarray(F, np.int64).reshape(-1, 3)
    if not len(F):
        return 0.0, V.mean(0) if len(V) else np.zeros(3)
    o = V[F].mean(axis=(0, 1))
    a, b, c = V[F[:, 0]] - o, V[F[:, 1]] - o, V[F[:, 2]] - o
    vol6 = np.einsum("ij,ij->i", a, np.cross(b, c))
    vol = vol6.sum() / 6.0
    flaeche = 0.5 * np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1)
    if abs(vol) > 1e-9 and abs(vol) > 1e-4 * flaeche.sum() * 1e-3:
        cen = (vol6[:, None] * (a + b + c) / 4.0).sum(0) / vol6.sum() + o
        # Plausibel? Schwerpunkt muss in der Hülle liegen (sonst offenes Netz mit Zufallsvolumen)
        if np.all(cen >= V.min(0) - 1e-6) and np.all(cen <= V.max(0) + 1e-6):
            return float(abs(vol)), cen
    fs = flaeche.sum()
    cen = (flaeche[:, None] * V[F].mean(1)).sum(0) / fs if fs > 0 else V.mean(0)
    return float(fs * 1e-3), cen


def drehung_zwischen(a, b) -> np.ndarray:
    """3×3-Drehung, die Einheitsvektor a auf b dreht."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(a @ b)
    if c < -1 + 1e-9:
        h = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 0, 1.0])
        ax = np.cross(a, h)
        ax /= np.linalg.norm(ax)
        return 2 * np.outer(ax, ax) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def dreh_y(w_grad: float) -> np.ndarray:
    w = math.radians(w_grad)
    c, s = math.cos(w), math.sin(w)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def auflageflaeche(hull_V: np.ndarray, hull_F: np.ndarray, schwerpunkt: np.ndarray,
                   aufrecht_anteil: float = 0.5) -> np.ndarray:
    """Normale (nach außen) der größten ebenen Fläche der konvexen Hülle, auf der das Stück stabil liegt
    (Lot des Schwerpunkts trifft die Fläche; sonst einfach die größte). Ist die alte Unterseite (Normale −Y) stabil
    und mindestens ``aufrecht_anteil`` so groß wie die größte, bleibt das Stück aufrecht (flache Dinge wie Paletten
    kippen sonst sinnlos auf eine Bruchfläche)."""
    V = np.asarray(hull_V, float)
    F = np.asarray(hull_F, np.int64).reshape(-1, 3)
    if not len(F):
        return np.array([0.0, -1.0, 0.0])
    N = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    A = np.linalg.norm(N, axis=1) / 2
    ok = A > 1e-12
    N[ok] /= (2 * A[ok])[:, None]
    # Außenrichtung sicherstellen (vom Schwerpunkt weg)
    aussen = np.einsum("ij,ij->i", V[F].mean(1) - schwerpunkt, N) < 0
    N[aussen] *= -1
    gruppen: list[dict] = []
    for i in np.argsort(-A):
        if not ok[i]:
            continue
        d = float(N[i] @ V[F[i, 0]])
        g = next((g for g in gruppen if g["n"] @ N[i] > 0.995 and abs(g["d"] - d) < 1e-3 * (1 + abs(d))), None)
        if g is None:
            gruppen.append({"n": N[i].copy(), "d": d, "a": A[i], "f": [i]})
        else:
            g["a"] += A[i]
            g["f"].append(i)
    gruppen.sort(key=lambda g: -g["a"])
    stabil = []
    for g in gruppen[:12]:
        # Lot des Schwerpunkts auf die Ebene, liegt es in einem der Dreiecke der Gruppe?
        n = g["n"]
        q = schwerpunkt - n * (float(n @ schwerpunkt) - g["d"])
        if any(_im_dreieck(q, *V[F[i]], n) for i in g["f"]):
            stabil.append(g)
    if not stabil:
        return gruppen[0]["n"] if gruppen else np.array([0.0, -1.0, 0.0])
    unten = next((g for g in stabil if g["n"][1] < -0.985), None)
    if unten is not None and aufrecht_anteil and unten["a"] >= aufrecht_anteil * stabil[0]["a"]:
        return np.array([0.0, -1.0, 0.0])
    return stabil[0]["n"]


def _im_dreieck(q, a, b, c, n) -> bool:
    """Liegt q (in der Ebene) im Dreieck? Unabhängig von der Umlaufrichtung."""
    w = [float(np.cross(v - u, q - u) @ n) for u, v in ((a, b), (b, c), (c, a))]
    eps = 1e-12 * max(1.0, float(np.linalg.norm(b - a)) ** 2)
    return all(x >= -eps for x in w) or all(x <= eps for x in w)


def ruhelagen(stuecke: list[dict], ref, op: dict, seed: int) -> list[dict]:
    """Ruhelage je Bruchstück. stuecke: [{punkte (n×3, Dateiachsen, Originallage), schwerpunkt, auflage_normale,
    huelle_punkte (optional: zusätzlich für die Abstände, z. B. alle Detailstufen)}].
    Ergebnis je Stück: {R (3×3), t (3)} mit Welt_neu = R @ (p − schwerpunkt) + t. Liegt am Boden (min y = Boden),
    Hüllen (achsparallel, nach dem Drehen) überlappen nicht."""
    mn, mx = (np.asarray(x, float) for x in ref)
    boden = float(mn[1])
    mitte = (mn + mx) / 2
    rng = _rng(seed, 53)
    abstand = float(op.get("abstand", 0.01))
    streu = float(op.get("streuung", 0.0))
    out = []
    for s in stuecke:
        c = np.asarray(s["schwerpunkt"], float)
        if op.get("stehen_lassen") and float(np.asarray(s["punkte"], float)[:, 1].min()) <= boden + 1e-3:
            H = np.asarray(s.get("huelle_punkte", s["punkte"]), float) - c
            out.append({"R": np.eye(3), "t": c.copy(), "lo": H.min(0), "hi": H.max(0), "rich": np.zeros(3), "fest": True})
            continue
        R = np.eye(3)
        if op.get("kippen", True):
            R = drehung_zwischen(s["auflage_normale"], [0.0, -1.0, 0.0])
        if float(op.get("drehen", 0.0)):
            R = dreh_y(rng.uniform(-1, 1) * float(op["drehen"])) @ R
        Q = (np.asarray(s["punkte"], float) - c) @ R.T
        H = (np.asarray(s.get("huelle_punkte", s["punkte"]), float) - c) @ R.T   # auch andere Stufen
        rich = _waagrecht(c - mitte) if np.linalg.norm((c - mitte)[[0, 2]]) > 1e-6 else _waagrecht(rng.normal(size=3))
        t = np.array([c[0], 0.0, c[2]]) + rich * streu
        t[1] = boden - Q[:, 1].min()
        out.append({"R": R, "t": t, "lo": H.min(0), "hi": H.max(0), "rich": rich})
    # Überlappungen der Hüllen (x/z) auflösen: größte Stücke bleiben, kleinere wandern nach außen
    reihenfolge = sorted(range(len(out)), key=lambda i: (not out[i].get("fest"),
                                                         -float(np.prod(np.maximum(out[i]["hi"] - out[i]["lo"], 1e-6)))))
    gesetzt: list[int] = []
    for i in reihenfolge:
        o = out[i]
        schritt = 0.02 * max(float(np.linalg.norm(mx - mn)), 0.1)
        for _ in range(2000):
            if o.get("fest") or not any(_ueberlappt(o, out[k], abstand) for k in gesetzt):
                break
            o["t"] = o["t"] + o["rich"] * schritt
        gesetzt.append(i)
    return [{"R": o["R"], "t": o["t"]} for o in out]


def _ueberlappt(a: dict, b: dict, abstand: float) -> bool:
    alo, ahi = a["t"] + a["lo"], a["t"] + a["hi"]
    blo, bhi = b["t"] + b["lo"], b["t"] + b["hi"]
    return all(alo[k] < bhi[k] + abstand and blo[k] < ahi[k] + abstand for k in (0, 2))


def drehung_zu_quat(R: np.ndarray) -> list[float]:
    """3×3 → [x, y, z, w] (glTF)."""
    R = np.asarray(R, float)
    tr = R[0, 0] + R[1, 1] + R[2, 2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        w, x, y, z = 0.25 * s, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        w, x, y, z = (R[2, 1] - R[1, 2]) / s, 0.25 * s, (R[0, 1] + R[1, 0]) / s, (R[0, 2] + R[2, 0]) / s
    elif R[1, 1] > R[2, 2]:
        s = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        w, x, y, z = (R[0, 2] - R[2, 0]) / s, (R[0, 1] + R[1, 0]) / s, 0.25 * s, (R[1, 2] + R[2, 1]) / s
    else:
        s = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        w, x, y, z = (R[1, 0] - R[0, 1]) / s, (R[0, 2] + R[2, 0]) / s, (R[1, 2] + R[2, 1]) / s, 0.25 * s
    q = np.array([x, y, z, w])
    q /= np.linalg.norm(q)
    if q[3] < 0:
        q = -q
    return [float(v) for v in q]
