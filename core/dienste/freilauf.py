"""Freilauf- und Kollisionsprüfung für Gelenkteile (numpy, ohne Blender).

Ein bewegliches Teil (Dreiecke) wird schrittweise um eine Achse gedreht. Je Stellung werden der kleinste Abstand zu
festen Teilen und echte Flächendurchdringungen gemessen. So lässt sich prüfen, ob ein Drehteil über seinen ganzen
Bereich frei läuft (z. B. Aufbau über einem Deck, gelenktes Rad im Radkasten, Klappe am Rahmen).

Grenzen: Gemessen wird zwischen den Oberflächen. Ein Teil, das in jeder Stellung ganz in einem anderen steckt, ohne
eine Fläche zu schneiden, wird nicht erkannt. Abstände über `grenze` werden nicht genau bestimmt (Wert = None).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from core.dienste import glb as glb_info
from core.dienste import glb_geometrie as gg

_EPS = 1e-12


# ---------------------------------------------------------------------------------------------------------------------
# Dreiecke aus einer GLB nach Knotenpfaden

def knoten_pfade(pfad) -> dict[str, int]:
    """Knotenpfad „A/B/C“ (Namen von der Wurzel her) → Knotenindex."""
    j, _ = gg._chunks(Path(pfad))
    return _pfade(j)


def _pfade(j: dict) -> dict[str, int]:
    nodes = j.get("nodes", [])
    eltern = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    out = {}
    for i in range(len(nodes)):
        k, n = [], i
        while True:
            k.append(nodes[n].get("name", f"node{n}"))
            if n not in eltern:
                break
            n = eltern[n]
        out["/".join(reversed(k))] = i
    return out


def _suche(pfade: dict[str, int], name: str) -> int:
    name = name.strip("/")
    if name in pfade:
        return pfade[name]
    treffer = [i for p, i in pfade.items() if p.endswith("/" + name)]
    if len(treffer) == 1:
        return treffer[0]
    if not treffer:
        raise ValueError(f"Knoten „{name}“ nicht gefunden")
    raise ValueError(f"Knoten „{name}“ ist nicht eindeutig, bitte den ganzen Pfad angeben")


def _weltmatrix(j: dict, i: int) -> np.ndarray:
    nodes = j["nodes"]
    eltern = {c: k for k, n in enumerate(nodes) for c in n.get("children", [])}
    m = np.array(glb_info._matrix(nodes[i]), float).reshape(4, 4).T
    while i in eltern:
        i = eltern[i]
        m = np.array(glb_info._matrix(nodes[i]), float).reshape(4, 4).T @ m
    return m


def knoten_lage(pfad, name: str) -> list[float]:
    """Weltlage (Ruhe) des Knotens `name`."""
    j, _ = gg._chunks(Path(pfad))
    return _weltmatrix(j, _suche(_pfade(j), name))[:3, 3].tolist()


def dreiecke(pfad, knoten: list[str] | None = None, ohne: list[str] | None = None,
             unterbaum: bool = True) -> np.ndarray:
    """Dreiecke (n, 3, 3) in Weltkoordinaten (Ruhestellung).

    knoten: Knotenpfade oder eindeutige Namen; None = alle Meshes. unterbaum: Kinder mit einschließen.
    ohne: Knoten (samt Unterbaum), die nicht dazugehören (z. B. das bewegliche Teil bei „alles andere“)."""
    j, bin_ = gg._chunks(Path(pfad))
    pfade = _pfade(j)
    nodes = j.get("nodes", [])

    def sammeln(i, out, tief):
        out.add(i)
        if tief:
            for c in nodes[i].get("children", []):
                sammeln(c, out, tief)

    if knoten is None:
        auswahl = set(range(len(nodes)))
    else:
        auswahl = set()
        for k in knoten:
            sammeln(_suche(pfade, k), auswahl, unterbaum)
    weg = set()
    for k in ohne or []:
        sammeln(_suche(pfade, k), weg, True)
    teile = []
    for i in sorted(auswahl - weg):
        if "mesh" not in nodes[i]:
            continue
        m = _weltmatrix(j, i)
        for prim in j["meshes"][nodes[i]["mesh"]].get("primitives", []):
            if prim.get("mode", 4) != 4:
                continue
            pos = gg._accessor(j, bin_, prim["attributes"]["POSITION"]).astype(np.float64)
            pos = pos @ m[:3, :3].T + m[:3, 3]
            idx = (gg._accessor(j, bin_, prim["indices"]).reshape(-1).astype(np.int64) if "indices" in prim
                   else np.arange(len(pos)))
            idx = idx[: len(idx) // 3 * 3].reshape(-1, 3)
            teile.append(pos[idx])
    if not teile:
        return np.zeros((0, 3, 3))
    return np.concatenate(teile)


# ---------------------------------------------------------------------------------------------------------------------
# Drehungen

def drehmatrix(achse, punkt, winkel_rad: float) -> np.ndarray:
    """4x4-Matrix: Drehung um die Achse durch `punkt` (rechte Hand)."""
    a = np.asarray(achse, float)
    a = a / max(np.linalg.norm(a), _EPS)
    x, y, z = a
    c, s = math.cos(winkel_rad), math.sin(winkel_rad)
    r = np.array([[c + x * x * (1 - c), x * y * (1 - c) - z * s, x * z * (1 - c) + y * s],
                  [y * x * (1 - c) + z * s, c + y * y * (1 - c), y * z * (1 - c) - x * s],
                  [z * x * (1 - c) - y * s, z * y * (1 - c) + x * s, c + z * z * (1 - c)]])
    p = np.asarray(punkt, float)
    m = np.eye(4)
    m[:3, :3] = r
    m[:3, 3] = p - r @ p
    return m


def winkel_liste(von_grad: float, bis_grad: float, schritt_grad: float) -> list[float]:
    """Winkel von … bis (einschließlich) in Grad; bei vollem Kreis ohne doppelten Endwert."""
    if schritt_grad <= 0:
        raise ValueError("schritt muss größer als 0 sein")
    n = int(math.floor((bis_grad - von_grad) / schritt_grad + 1e-9))
    w = [von_grad + i * schritt_grad for i in range(n + 1)]
    if abs(w[-1] - bis_grad) > 1e-9:
        w.append(bis_grad)
    if abs((bis_grad - von_grad) - 360) < 1e-9 and len(w) > 1:
        w.pop()
    return w


def anwenden(tris: np.ndarray, m: np.ndarray) -> np.ndarray:
    return tris @ m[:3, :3].T + m[:3, 3]


# ---------------------------------------------------------------------------------------------------------------------
# Abstand Dreieck–Dreieck (vektorisiert über Paare)

def _punkt_segment(p, a, b):
    ab = b - a
    t = np.clip(np.einsum("ij,ij->i", p - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), _EPS), 0, 1)
    q = a + ab * t[:, None]
    return np.linalg.norm(p - q, axis=1), q


def _punkt_dreieck(p, a, b, c):
    """Exakter Abstand Punkt–Dreieck und nächster Punkt (je Zeile)."""
    n = np.cross(b - a, c - a)
    nn = np.einsum("ij,ij->i", n, n)
    ok = nn > _EPS
    nn = np.maximum(nn, _EPS)
    d = np.einsum("ij,ij->i", p - a, n) / nn
    f = p - n * d[:, None]
    innen = ok.copy()
    for u, v in ((a, b), (b, c), (c, a)):
        innen &= np.einsum("ij,ij->i", np.cross(v - u, f - u), n) >= 0
    best = np.where(innen, np.linalg.norm(p - f, axis=1), np.inf)
    bq = np.where(innen[:, None], f, 0.0)
    for u, v in ((a, b), (b, c), (c, a)):
        dd, q = _punkt_segment(p, u, v)
        neu = dd < best
        best = np.where(neu, dd, best)
        bq = np.where(neu[:, None], q, bq)
    return best, bq


def _segment_segment(p1, q1, p2, q2):
    """Kleinster Abstand zweier Strecken (Ericson, vektorisiert) und die beiden nächsten Punkte."""
    d1, d2, r = q1 - p1, q2 - p2, p1 - p2
    a = np.einsum("ij,ij->i", d1, d1)
    e = np.einsum("ij,ij->i", d2, d2)
    f = np.einsum("ij,ij->i", d2, r)
    c = np.einsum("ij,ij->i", d1, r)
    b = np.einsum("ij,ij->i", d1, d2)
    den = a * e - b * b
    s = np.where(den > _EPS, np.clip((b * f - c * e) / np.maximum(den, _EPS), 0, 1), 0.0)
    t = (b * s + f) / np.maximum(e, _EPS)
    t_neg, t_pos = t < 0, t > 1
    t = np.clip(t, 0, 1)
    s = np.where(t_neg, np.clip(-c / np.maximum(a, _EPS), 0, 1), s)
    s = np.where(t_pos, np.clip((b - c) / np.maximum(a, _EPS), 0, 1), s)
    s = np.where(a <= _EPS, 0.0, s)
    t = np.where(e <= _EPS, 0.0, t)
    c1 = p1 + d1 * s[:, None]
    c2 = p2 + d2 * t[:, None]
    return np.linalg.norm(c1 - c2, axis=1), c1, c2


def _strecke_schneidet(p, q, a, b, c):
    """Schneidet die Strecke p→q das Dreieck abc? (Möller–Trumbore, Rand eingeschlossen)"""
    d = q - p
    e1, e2 = b - a, c - a
    h = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(det) > 1e-14
    inv = 1.0 / np.where(ok, det, 1.0)
    s = p - a
    u = np.einsum("ij,ij->i", s, h) * inv
    qv = np.cross(s, e1)
    v = np.einsum("ij,ij->i", d, qv) * inv
    t = np.einsum("ij,ij->i", e2, qv) * inv
    return ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= 1)


def dreieck_abstaende(A: np.ndarray, B: np.ndarray):
    """Je Paar (A[k], B[k]): Abstand (0 bei Schnitt), Schnitt (bool), nächster Punkt auf A und auf B."""
    best = np.full(len(A), np.inf)
    pa = np.zeros((len(A), 3))
    pb = np.zeros((len(A), 3))
    schnitt = np.zeros(len(A), bool)
    for i in range(3):
        for X, Y, umk in ((A, B, False), (B, A, True)):
            p, q = X[:, i], X[:, (i + 1) % 3]
            schnitt |= _strecke_schneidet(p, q, Y[:, 0], Y[:, 1], Y[:, 2])
            d, nq = _punkt_dreieck(p, Y[:, 0], Y[:, 1], Y[:, 2])
            neu = d < best
            best = np.where(neu, d, best)
            if umk:
                pa = np.where(neu[:, None], nq, pa); pb = np.where(neu[:, None], p, pb)
            else:
                pa = np.where(neu[:, None], p, pa); pb = np.where(neu[:, None], nq, pb)
        for k in range(3):
            d, c1, c2 = _segment_segment(A[:, i], A[:, (i + 1) % 3], B[:, k], B[:, (k + 1) % 3])
            neu = d < best
            best = np.where(neu, d, best)
            pa = np.where(neu[:, None], c1, pa); pb = np.where(neu[:, None], c2, pb)
    best = np.where(schnitt, 0.0, best)
    return best, schnitt, pa, pb


def _paare(A: np.ndarray, B: np.ndarray, grenze: float, block: int = 2048):
    """Kandidatenpaare (i, k), deren Hüllquader sich bis auf `grenze` nähern."""
    amin, amax = A.min(1) - grenze, A.max(1) + grenze
    bmin, bmax = B.min(1), B.max(1)
    gmin, gmax = amin.min(0), amax.max(0)
    bsel = np.nonzero(np.all((bmax >= gmin) & (bmin <= gmax), axis=1))[0]
    if not len(bsel):
        return np.zeros(0, int), np.zeros(0, int)
    bmin, bmax = bmin[bsel], bmax[bsel]
    ii, kk = [], []
    for s in range(0, len(A), block):
        lo, hi = amin[s:s + block, None, :], amax[s:s + block, None, :]
        m = np.all((bmax[None] >= lo) & (bmin[None] <= hi), axis=2)
        i, k = np.nonzero(m)
        ii.append(i + s); kk.append(bsel[k])
    return np.concatenate(ii), np.concatenate(kk)


def abstand(A: np.ndarray, B: np.ndarray, grenze: float = 0.5) -> dict:
    """Kleinster Abstand zwischen zwei Dreiecksmengen bis `grenze` (darüber None) und Zahl der Schnittpaare."""
    if not len(A) or not len(B):
        return {"abstand_m": None, "schnitt": False, "schnittpaare": 0, "punkt_a": None, "punkt_b": None}
    i, k = _paare(A, B, grenze)
    if not len(i):
        return {"abstand_m": None, "schnitt": False, "schnittpaare": 0, "punkt_a": None, "punkt_b": None}
    d, s, pa, pb = dreieck_abstaende(A[i], B[k])
    n_s = int(s.sum())
    if n_s:
        # Mitte der Schnittzone als Ort
        sa = A[i[s]].mean(1)
        sb = B[k[s]].mean(1)
        return {"abstand_m": 0.0, "schnitt": True, "schnittpaare": n_s,
                "punkt_a": sa.mean(0).round(4).tolist(), "punkt_b": sb.mean(0).round(4).tolist()}
    j = int(np.argmin(d))
    if d[j] > grenze:
        return {"abstand_m": None, "schnitt": False, "schnittpaare": 0, "punkt_a": None, "punkt_b": None}
    return {"abstand_m": round(float(d[j]), 4), "schnitt": False, "schnittpaare": 0,
            "punkt_a": pa[j].round(4).tolist(), "punkt_b": pb[j].round(4).tolist()}


# ---------------------------------------------------------------------------------------------------------------------
# Freilauf über einen Drehbereich

def freilauf(beweglich: np.ndarray, fest: np.ndarray, posen: list[tuple[str | float, np.ndarray]],
             grenze: float = 0.5, luft: float = 0.0) -> dict:
    """Bewegliche Dreiecke je Pose (4x4) gegen feste Dreiecke messen.

    luft: geforderter Mindestabstand. Ergebnis: je Pose {pose, abstand_m (None = mehr als grenze), schnitt, …},
    dazu kleinster Abstand, schlechteste Pose, Zahl der Posen mit Schnitt und `frei` (keine Pose unter `luft`)."""
    zeilen = []
    for name, m in posen:
        r = abstand(anwenden(beweglich, m), fest, grenze)
        zeilen.append({"pose": name, **r})
    werte = [(z["abstand_m"] if z["abstand_m"] is not None else math.inf) for z in zeilen]
    i = int(np.argmin(werte)) if werte else 0
    kleinster = werte[i] if werte else math.inf
    schnitte = sum(1 for z in zeilen if z["schnitt"])
    return {"posen": zeilen, "kleinster_abstand_m": None if math.isinf(kleinster) else kleinster,
            "schlechteste_pose": zeilen[i]["pose"] if zeilen else None, "posen_mit_schnitt": schnitte,
            "luft_m": luft, "grenze_m": grenze, "frei": schnitte == 0 and kleinster >= luft,
            "dreiecke_beweglich": int(len(beweglich)), "dreiecke_fest": int(len(fest))}


def drehbereich(beweglich: np.ndarray, fest: np.ndarray, achse, punkt, von_grad: float, bis_grad: float,
                schritt_grad: float, grenze: float = 0.5, luft: float = 0.0,
                vorher: list[tuple[str, np.ndarray]] | None = None) -> dict:
    """Freilauf beim Drehen um `achse` durch `punkt` von … bis (Grad).

    vorher: optionale Zusatzposen, die vor der Hauptdrehung angewendet werden (z. B. Raddrehung um die eigene Achse
    bei jedem Lenkwinkel). Jede Kombination wird geprüft; die Pose heißt dann „<winkel>|<name>“."""
    posen = []
    for w in winkel_liste(von_grad, bis_grad, schritt_grad):
        m = drehmatrix(achse, punkt, math.radians(w))
        for n, mv in (vorher or [("", np.eye(4))]):
            posen.append((round(w, 6) if not n else f"{round(w, 6)}|{n}", m @ mv))
    erg = freilauf(beweglich, fest, posen, grenze, luft)
    erg.update({"achse": [float(v) for v in achse], "punkt": [float(v) for v in punkt],
                "von_grad": von_grad, "bis_grad": bis_grad, "schritt_grad": schritt_grad})
    return erg


def glb_freilauf(pfad, beweglich: list[str] | str, achse, punkt=None, von_grad: float = 0.0, bis_grad: float = 360.0,
                 schritt_grad: float = 10.0, fest: list[str] | None = None, ohne: list[str] | None = None,
                 grenze: float = 0.5, luft: float = 0.0) -> dict:
    """Freilaufprüfung direkt an einer GLB.

    beweglich: Knoten (mit Unterbaum), die sich drehen; punkt: Drehpunkt (Standard: Weltlage des ersten Knotens);
    fest: Knoten, gegen die gemessen wird (Standard: alle anderen Meshes); ohne: Knoten, die ganz ausgelassen werden."""
    bew = [beweglich] if isinstance(beweglich, str) else list(beweglich)
    if not bew:
        raise ValueError("beweglich fehlt")
    if punkt is None:
        punkt = knoten_lage(pfad, bew[0])
    A = dreiecke(pfad, bew, ohne=ohne)
    B = dreiecke(pfad, fest, ohne=(list(ohne or []) + bew)) if fest else dreiecke(pfad, None, ohne=list(ohne or []) + bew)
    if not len(A):
        raise ValueError("Das bewegliche Teil hat keine Dreiecke")
    erg = drehbereich(A, B, achse, punkt, von_grad, bis_grad, schritt_grad, grenze, luft)
    erg["beweglich"] = bew
    erg["fest"] = fest or "alle anderen"
    return erg


# ---------------------------------------------------------------------------------------------------------------------
# Zwei Gelenke hintereinander (z. B. Drehteil mit Ausleger, Kran mit Arm, Aufbau mit Klappe)

def zwei_gelenke(teil1: np.ndarray, teil2: np.ndarray, fest: np.ndarray, achse1, punkt1, winkel1: list[float],
                 achse2, punkt2, winkel2: list[float], grenze: float = 0.5, luft: float = 0.0) -> dict:
    """Freilauf über zwei verkettete Drehgelenke: jede Kombination winkel1 × winkel2 (Grad).

    teil1 dreht nur mit Gelenk 1. teil2 hängt an Gelenk 2, das selbst an Gelenk 1 sitzt (achse2/punkt2 in Ruhelage);
    teil2 bekommt also erst Drehung 2, dann Drehung 1. Beide werden gegen `fest` gemessen, nicht gegeneinander.
    Ergebnis: je Kombination {winkel1, winkel2, abstand_m, schnitt, schnittpaare, teil (1/2), punkt_a, punkt_b},
    dazu kleinster Abstand, schlechteste Kombination, Zahl mit Schnitt, `frei`, und je winkel1 die freien und die
    berührenden winkel2 (Berührung = Schnitt oder Abstand unter `luft`)."""
    if not len(winkel1) or not len(winkel2):
        raise ValueError("winkel1 und winkel2 dürfen nicht leer sein")
    posen, je1 = [], []
    for w1 in winkel1:
        m1 = drehmatrix(achse1, punkt1, math.radians(w1))
        r1 = abstand(anwenden(teil1, m1), fest, grenze) if len(teil1) else None
        frei2, beruehrt2 = [], []
        for w2 in winkel2:
            m = m1 @ drehmatrix(achse2, punkt2, math.radians(w2))
            r2 = abstand(anwenden(teil2, m), fest, grenze) if len(teil2) else None
            kand = [(k, r) for k, r in ((1, r1), (2, r2)) if r is not None]
            werte = [(0.0 if r["schnitt"] else (r["abstand_m"] if r["abstand_m"] is not None else math.inf), k, r)
                     for k, r in kand]
            d, k, r = min(werte, key=lambda t: t[0]) if werte else (math.inf, None, None)
            z = {"winkel1": round(float(w1), 6), "winkel2": round(float(w2), 6),
                 "abstand_m": None if math.isinf(d) else d,
                 "schnitt": any(rr["schnitt"] for _, rr in kand),
                 "schnittpaare": sum(rr["schnittpaare"] for _, rr in kand), "teil": k,
                 "punkt_a": r["punkt_a"] if r else None, "punkt_b": r["punkt_b"] if r else None}
            posen.append(z)
            (beruehrt2 if (z["schnitt"] or d < luft) else frei2).append(z["winkel2"])
        je1.append({"winkel1": round(float(w1), 6), "frei_winkel2": frei2, "beruehrt_winkel2": beruehrt2})
    werte = [(z["abstand_m"] if z["abstand_m"] is not None else math.inf) for z in posen]
    i = int(np.argmin(werte))
    kleinster = werte[i]
    schnitte = sum(1 for z in posen if z["schnitt"])
    return {"posen": posen, "je_winkel1": je1,
            "kleinster_abstand_m": None if math.isinf(kleinster) else kleinster,
            "schlechteste_pose": [posen[i]["winkel1"], posen[i]["winkel2"]], "posen_mit_schnitt": schnitte,
            "posen_unter_luft": sum(1 for z in posen if z["schnitt"] or (z["abstand_m"] is not None
                                                                          and z["abstand_m"] < luft)),
            "luft_m": luft, "grenze_m": grenze, "frei": schnitte == 0 and kleinster >= luft,
            "achse1": [float(v) for v in achse1], "punkt1": [float(v) for v in punkt1],
            "achse2": [float(v) for v in achse2], "punkt2": [float(v) for v in punkt2],
            "dreiecke_teil1": int(len(teil1)), "dreiecke_teil2": int(len(teil2)), "dreiecke_fest": int(len(fest))}


def glb_zwei_gelenke(pfad, gelenk1: str, gelenk2: str, achse1, achse2, winkel1: list[float], winkel2: list[float],
                     punkt1=None, punkt2=None, fest: list[str] | None = None, ohne: list[str] | None = None,
                     grenze: float = 0.5, luft: float = 0.0) -> dict:
    """Zwei-Gelenk-Freilauf direkt an einer GLB. gelenk1: Knoten des ersten Gelenks (samt Unterbaum, ohne gelenk2);
    gelenk2: Knoten des zweiten Gelenks (samt Unterbaum), muss unter gelenk1 hängen. Drehpunkte: Standard Weltlage
    der Knoten. fest: Knoten, gegen die gemessen wird (Standard: alle anderen Netze); ohne: ganz auslassen."""
    j, _ = gg._chunks(Path(pfad))
    pf = _pfade(j)
    i1, i2 = _suche(pf, gelenk1), _suche(pf, gelenk2)
    nodes = j.get("nodes", [])
    eltern = {c: k for k, n in enumerate(nodes) for c in n.get("children", [])}
    k = i2
    while k in eltern and k != i1:
        k = eltern[k]
    if k != i1:
        raise ValueError(f"„{gelenk2}“ hängt nicht unter „{gelenk1}“")
    if punkt1 is None:
        punkt1 = knoten_lage(pfad, gelenk1)
    if punkt2 is None:
        punkt2 = knoten_lage(pfad, gelenk2)
    weg = list(ohne or [])
    t1 = dreiecke(pfad, [gelenk1], ohne=weg + [gelenk2])
    t2 = dreiecke(pfad, [gelenk2], ohne=weg)
    if not len(t1) and not len(t2):
        raise ValueError("Die Gelenkteile haben keine Dreiecke")
    B = dreiecke(pfad, fest, ohne=weg + [gelenk1]) if fest else dreiecke(pfad, None, ohne=weg + [gelenk1])
    erg = zwei_gelenke(t1, t2, B, achse1, punkt1, winkel1, achse2, punkt2, winkel2, grenze, luft)
    erg.update({"gelenk1": gelenk1, "gelenk2": gelenk2, "fest": fest or "alle anderen"})
    return erg
