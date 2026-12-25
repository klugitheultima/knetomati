"""Gleis-Module prüfen (numpy, ohne Qt und ohne Blender): Kurvenbauer, Stoß zweier Module, Lichtraum,
Schienenmitten, Anschlussmarker gegen einen Bestand.

Achsen wie in der Datei (glTF): y oben, Fahrtrichtung −z, x rechts. Ein Modul liegt von z = +L/2 (Anschluss A) bis
z = −L/2 (Anschluss B), Ursprung auf der Schienenoberkante (SO) in Gleismitte. Der Kurvenbauer biegt ein gerades
Modul entlang −z auf einen Bogen mit Radius R (Gleismitte): der Punkt (u, y, z) mit Weglänge s = L/2 − z landet auf
dem Kreis um den Bogenmittelpunkt im Abstand R ± u.
Alle Längen in Metern.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from core.dienste import freilauf as fl
from core.dienste import glb_geometrie as gg


# ---------------------------------------------------------------------------------------------------------------------
# Kurvenbauer

def biegen_punkte(p, radius: float, seite: str = "links", laenge: float = 25.0) -> np.ndarray:
    """Punkte (…, 3) eines geraden Moduls auf einen Bogen biegen (radius <= 0: unverändert)."""
    p = np.asarray(p, dtype=np.float64)
    if radius <= 0:
        return p.copy()
    u, y, z = p[..., 0], p[..., 1], p[..., 2]
    s = laenge / 2 - z
    th = s / radius
    if seite == "links":
        r = radius + u
        x = -radius + r * np.cos(th)
    elif seite == "rechts":
        r = radius - u
        x = radius - r * np.cos(th)
    else:
        raise ValueError("seite: links | rechts")
    return np.stack([x, y, laenge / 2 - r * np.sin(th)], axis=-1)


def entbiegen_punkte(p, radius: float, seite: str = "links", laenge: float = 25.0) -> np.ndarray:
    """Umkehrung von :func:`biegen_punkte`: Punkte in Bogenlage zurück in die gerade Grundlage (u, y, z)."""
    p = np.asarray(p, dtype=np.float64)
    if radius <= 0:
        return p.copy()
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    dz = laenge / 2 - z
    if seite == "links":
        dx = x + radius
        u = np.hypot(dx, dz) - radius
    elif seite == "rechts":
        dx = radius - x
        u = radius - np.hypot(dx, dz)
    else:
        raise ValueError("seite: links | rechts")
    th = np.arctan2(dz, dx)
    return np.stack([u, y, laenge / 2 - radius * th], axis=-1)


def bogen_ende(radius: float, seite: str = "links", laenge: float = 25.0) -> dict:
    """Lage und Richtung (Drehung um y, Grad; links positiv) des Endes B eines gebogenen Moduls."""
    if radius <= 0:
        return {"x": 0.0, "z": -laenge / 2, "drehung_grad": 0.0}
    b = biegen_punkte([0.0, 0.0, -laenge / 2], radius, seite, laenge)
    w = math.degrees(laenge / radius) * (1 if seite == "links" else -1)
    return {"x": float(b[0]), "z": float(b[2]), "drehung_grad": w}


def _dreh_y(grad: float) -> np.ndarray:
    w = math.radians(grad)
    c, s = math.cos(w), math.sin(w)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def anlegen(p, an_lage: dict, laenge: float = 25.0) -> np.ndarray:
    """Punkte eines Moduls so verschieben/drehen, dass sein Anschluss A (0, 0, L/2) auf ``an_lage`` liegt
    ({x, z, drehung_grad} wie aus :func:`bogen_ende`; Drehung links positiv = um +y)."""
    p = np.asarray(p, dtype=np.float64)
    q = p - np.array([0.0, 0.0, laenge / 2])
    m = _dreh_y(an_lage.get("drehung_grad", 0.0))
    return q @ m.T + np.array([an_lage["x"], an_lage.get("y", 0.0), an_lage["z"]])


# ---------------------------------------------------------------------------------------------------------------------
# GLB lesen (mit Materialnamen)

def dreiecke_nach_material(pfad, knoten: list[str] | None = None, ohne: list[str] | None = None) -> dict:
    """{materialname: Dreiecke (n, 3, 3)} in Weltkoordinaten; knoten/ohne wie freilauf.dreiecke (mit Unterbaum)."""
    j, bin_ = gg._chunks(Path(pfad))
    pfade = fl._pfade(j)
    nodes = j.get("nodes", [])
    mats = [m.get("name", f"mat{i}") for i, m in enumerate(j.get("materials", []))]

    def sammeln(i, out):
        out.add(i)
        for c in nodes[i].get("children", []):
            sammeln(c, out)

    if knoten is None:
        auswahl = set(range(len(nodes)))
    else:
        auswahl = set()
        for k in knoten:
            sammeln(fl._suche(pfade, k), auswahl)
    weg = set()
    for k in ohne or []:
        sammeln(fl._suche(pfade, k), weg)
    out: dict[str, list] = {}
    for i in sorted(auswahl - weg):
        if "mesh" not in nodes[i]:
            continue
        m = fl._weltmatrix(j, i)
        for prim in j["meshes"][nodes[i]["mesh"]].get("primitives", []):
            if prim.get("mode", 4) != 4:
                continue
            pos = gg._accessor(j, bin_, prim["attributes"]["POSITION"]).astype(np.float64)
            pos = pos @ m[:3, :3].T + m[:3, 3]
            idx = (gg._accessor(j, bin_, prim["indices"]).reshape(-1).astype(np.int64) if "indices" in prim
                   else np.arange(len(pos)))
            idx = idx[: len(idx) // 3 * 3].reshape(-1, 3)
            name = mats[prim["material"]] if "material" in prim and prim["material"] < len(mats) else "ohne"
            out.setdefault(name.split(".")[0], []).append(pos[idx])
    return {k: np.concatenate(v) for k, v in out.items()}


def anschluesse(pfad) -> dict:
    """{name: {"lage": [x, y, z], "drehung_grad": Winkel um y}} aller Knoten „Anschluss_*“ (Weltkoordinaten)."""
    j, _ = gg._chunks(Path(pfad))
    out = {}
    for i, n in enumerate(j.get("nodes", [])):
        name = n.get("name", "")
        if not name.startswith("Anschluss"):
            continue
        m = fl._weltmatrix(j, i)
        vorn = m[:3, :3] @ np.array([0.0, 0.0, -1.0])      # Fahrtrichtung −z
        w = math.degrees(math.atan2(-vorn[0], -vorn[2]))
        out[name] = {"lage": [round(float(c), 6) for c in m[:3, 3]], "drehung_grad": round(w, 6)}
    return out


def marker_vergleich(pfad_neu, pfad_bestand, toleranz: float = 1e-4, toleranz_grad: float = 1e-3) -> dict:
    """Anschlussmarker zweier GLBs vergleichen (Lage in m, Drehung in Grad)."""
    a, b = anschluesse(pfad_neu), anschluesse(pfad_bestand)
    zeilen, ok = {}, set(a) == set(b)
    for name in sorted(set(a) | set(b)):
        if name not in a or name not in b:
            zeilen[name] = {"fehlt_in": "neu" if name not in a else "bestand"}
            continue
        d = float(np.linalg.norm(np.subtract(a[name]["lage"], b[name]["lage"])))
        dw = abs(a[name]["drehung_grad"] - b[name]["drehung_grad"])
        zeilen[name] = {"abstand_m": round(d, 7), "drehung_diff_grad": round(dw, 7)}
        ok = ok and d <= toleranz and dw <= toleranz_grad
    return {"marker": zeilen, "ok": ok}


# ---------------------------------------------------------------------------------------------------------------------
# Stoß

def _stirn_kanten(tris: np.ndarray, ebene_p, ebene_n, toleranz: float) -> np.ndarray:
    """Dreieckskanten, deren beide Enden in der Stirnebene liegen: (n, 2, 3)."""
    t = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    d = np.abs((t - np.asarray(ebene_p)) @ np.asarray(ebene_n)) < toleranz
    kanten = []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        m = d[:, a] & d[:, b]
        kanten.append(np.stack([t[m, a], t[m, b]], axis=1))
    k = np.concatenate(kanten) if kanten else np.zeros((0, 2, 3))
    return k[np.linalg.norm(k[:, 1] - k[:, 0], axis=1) > 1e-9]


def _punkt_kanten_abstand(p: np.ndarray, k: np.ndarray) -> np.ndarray:
    """Kleinster Abstand jedes Punktes (n, 3) zu den Strecken k (m, 2, 3)."""
    a, b = k[:, 0][None], k[:, 1][None]
    ab = b - a
    t = np.clip(((p[:, None] - a) * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-18), 0.0, 1.0)
    q = a + t[..., None] * ab
    return np.sqrt(((p[:, None] - q) ** 2).sum(-1)).min(1)


def stoss(tris_a: np.ndarray, tris_b: np.ndarray, ende_a: dict, laenge: float = 25.0,
          toleranz: float = 1e-3) -> dict:
    """Zwei Module am Stoß vergleichen: ``tris_a`` (Dreiecke (n, 3, 3) des ersten Moduls, schon gebogen o. ä.) endet
    an ``ende_a`` ({x, z, drehung_grad}); ``tris_b`` ist das zweite Modul in Grundlage (A bei z = +L/2) und wird dort
    angelegt. Verglichen werden die offenen Stirnquerschnitte: Abstand jedes Stirnpunktes der einen Seite zum
    Querschnitt (Kantenzug) der anderen – zusätzliche Punkte auf denselben Kanten zählen nicht. Bündig = beide
    Maxima < toleranz. ``abweichungen`` nennt die schlechtesten Punkte von B (Lage in Grundlage A)."""
    ta = np.asarray(tris_a, dtype=np.float64).reshape(-1, 3, 3)
    tb = anlegen(np.asarray(tris_b, dtype=np.float64).reshape(-1, 3), ende_a, laenge).reshape(-1, 3, 3)
    n = _dreh_y(ende_a.get("drehung_grad", 0.0)) @ np.array([0.0, 0.0, -1.0])
    e = np.array([ende_a["x"], ende_a.get("y", 0.0), ende_a["z"]])
    ka = _stirn_kanten(ta, e, n, toleranz)
    kb = _stirn_kanten(tb, e, n, toleranz)
    if len(ka) == 0 or len(kb) == 0:
        return {"stirn_kanten_a": len(ka), "stirn_kanten_b": len(kb), "ok": False}
    pa = np.unique(ka.reshape(-1, 3).round(7), axis=0)
    pb = np.unique(kb.reshape(-1, 3).round(7), axis=0)
    da = _punkt_kanten_abstand(pa, kb)
    db = _punkt_kanten_abstand(pb, ka)
    m1, m2 = float(da.max()), float(db.max())
    return {"stirn_punkte_a": len(pa), "stirn_punkte_b": len(pb), "max_a_zu_b_m": round(m1, 7),
            "max_b_zu_a_m": round(m2, 7), "ok": max(m1, m2) < toleranz,
            "abweichungen_a": [[*pa[i].round(4).tolist(), round(float(da[i]), 4)] for i in np.argsort(-da)[:3]
                               if da[i] >= toleranz]}


# ---------------------------------------------------------------------------------------------------------------------
# Lichtraum

def _clip(poly: list, achse: int, wert: float, unten: bool) -> list:
    out = []
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        ip = (p[achse] >= wert) if unten else (p[achse] <= wert)
        iq = (q[achse] >= wert) if unten else (q[achse] <= wert)
        if ip:
            out.append(p)
        if ip != iq:
            t = (wert - p[achse]) / (q[achse] - p[achse])
            out.append(p + t * (q - p))
    return out


def lichtraum(tris: np.ndarray, breite: float = 4.2, hoehe: float = 5.2, y_ab: float = 0.005,
              z_bereich: tuple[float, float] | None = None) -> dict:
    """Ragt Geometrie in den Lichtraum |x| < breite/2, y_ab < y < hoehe (über SO; Schienenköpfe auf y = 0 zählen
    nicht)? Dreiecke werden an der Box geschnitten (exakt, nicht nur Ecken). Ausgabe: Zahl der Dreiecke in der Box,
    der kleinste seitliche Abstand |x| aller Geometrie oberhalb y_ab und die Höhe darüber."""
    tris = np.asarray(tris, dtype=np.float64)
    h = breite / 2
    grenzen = [(0, -h, True), (0, h, False), (1, y_ab, True), (1, hoehe, False)]
    if z_bereich:
        grenzen += [(2, min(z_bereich), True), (2, max(z_bereich), False)]
    mn, mx = tris.min(1), tris.max(1)
    kand = (mn[:, 0] < h) & (mx[:, 0] > -h) & (mx[:, 1] > y_ab) & (mn[:, 1] < hoehe)
    treffer = []
    for k in np.nonzero(kand)[0]:
        poly = [tris[k, 0], tris[k, 1], tris[k, 2]]
        for a, w, u in grenzen:
            poly = _clip(poly, a, w, u)
            if len(poly) < 3:
                break
        if len(poly) >= 3:
            flaeche = 0.5 * np.linalg.norm(sum(np.cross(poly[i] - poly[0], poly[i + 1] - poly[0])
                                               for i in range(1, len(poly) - 1)))
            if flaeche > 1e-9:
                treffer.append(int(k))
    ueber = tris[mx[:, 1] > y_ab]
    innen_x = None
    if len(ueber):
        # kleinster |x| der Teile oberhalb y_ab (an der Höhe y_ab geschnitten)
        xs = []
        for t in ueber:
            poly = _clip([t[0], t[1], t[2]], 1, y_ab, True)
            xs.extend(abs(p[0]) for p in poly)
        innen_x = round(float(min(xs)), 4) if xs else None
    return {"im_lichtraum": len(treffer), "beispiele": [tris[k].round(3).tolist() for k in treffer[:3]],
            "kleinster_abstand_x_m": innen_x, "ok": not treffer}


# ---------------------------------------------------------------------------------------------------------------------
# Schienenmitten

def schienenmitten(kopf_tris: np.ndarray, z: float, y_min: float = -0.01, verschmelzen: float = 0.03) -> list[float]:
    """x-Mitten der Schienenköpfe im Schnitt z = const: Fahrflächen-Dreiecke (oberhalb y_min, nach oben zeigend)
    werden geschnitten, überlappende Intervalle verschmolzen, je Intervall die Mitte."""
    t = np.asarray(kopf_tris, dtype=np.float64)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    oben = (np.abs(n[:, 1]) > 0.7 * np.linalg.norm(n, axis=1)) & (t[:, :, 1].min(1) > y_min)
    t = t[oben]
    ivs = []
    for tri in t:
        xs = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            pa, pb = tri[a], tri[b]
            da, db = pa[2] - z, pb[2] - z
            if da * db <= 0 and abs(da - db) > 1e-12:
                s = da / (da - db)
                xs.append(pa[0] + s * (pb[0] - pa[0]))
        if len(xs) >= 2:
            ivs.append((min(xs), max(xs)))
    ivs.sort()
    zus = []
    for a, b in ivs:
        if zus and a <= zus[-1][1] + verschmelzen:
            zus[-1][1] = max(zus[-1][1], b)
        else:
            zus.append([a, b])
    return [round((a + b) / 2, 4) for a, b in zus]


# ---------------------------------------------------------------------------------------------------------------------
# Kennzahlen

def kennzahlen(pfad, knoten: list[str] | None = None, ohne: list[str] | None = None) -> dict:
    """Dreiecke und Hülle (min, max) eines Teilbaums."""
    t = fl.dreiecke(pfad, knoten, ohne)
    if len(t) == 0:
        return {"dreiecke": 0, "min": None, "max": None}
    p = t.reshape(-1, 3)
    return {"dreiecke": int(len(t)), "min": p.min(0).round(4).tolist(), "max": p.max(0).round(4).tolist()}
