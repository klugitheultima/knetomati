"""Schienenfahrzeuge prüfen: Bogenlauf (rechnerisch), Drehgestell-Freigang im Bogen und Knotenpfade (numpy, ohne Qt).

Geometrie im Bogen mit Radius R (Gleismitte), Wagen mit zwei Drehgestellen (Drehzapfenabstand p):
- Die Drehzapfen liegen auf dem Gleis, der Kasten ist die Sehne dazwischen. Ein Drehgestell dreht sich gegen den
  Kasten um asin(p / 2R).
- Die Kastenmitte liegt um R − √(R² − p²/4) innen neben der Gleismitte, ein Punkt im Abstand s von der Mitte (längs)
  um √(R_m² + s²) − R außen (R_m = √(R² − p²/4)).
- Zwei gekuppelte Wagen: Die Kupplungspunkte liegen je auf einem Kreis mit Radius √(R_m² + k²) (k = halbe Länge über
  Kupplung). Unterschiedliche Wagen ergeben einen seitlichen Versatz der Kupplungspunkte; der Knickwinkel ist die Summe
  der beiden Winkel atan(k / R_m).
Alle Längen in Metern, Winkel in Grad.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from core.dienste import freilauf as fl
from core.dienste import glb_geometrie as gg


def bogen(radius: float, drehzapfen_abstand: float, kasten_laenge: float, kupplung_abstand: float,
          breite: float) -> dict:
    """Ein Wagen im Bogen. kupplung_abstand = Länge über Kupplung (Kupplungspunkt zu Kupplungspunkt)."""
    R, p = float(radius), float(drehzapfen_abstand)
    if R <= 0 or p <= 0 or p >= 2 * R:
        raise ValueError("bogen: 0 < Drehzapfenabstand < 2 × Radius")
    rm = math.sqrt(R * R - p * p / 4)
    lk2, k2 = kasten_laenge / 2, kupplung_abstand / 2
    b2 = breite / 2
    ende = math.hypot(rm, lk2) - R                 # Kastenende (Achse) außen
    ecke_aussen = math.hypot(rm + b2, lk2) - (R + b2)   # Ecke außen gegenüber der Außenkante im Gleis
    return {
        "radius_m": R,
        "drehwinkel_grad": round(math.degrees(math.asin(p / (2 * R))), 4),
        "mitte_innen_m": round(R - rm, 4),
        "ende_aussen_m": round(ende, 4),
        "ecke_aussen_m": round(ecke_aussen, 4),
        "kupplung_radius_m": round(math.hypot(rm, k2), 4),
        "kupplung_winkel_grad": round(math.degrees(math.atan2(k2, rm)), 4),
        "kasten_mitte_radius_m": round(rm, 4),
    }


def _ecken(rm: float, halb_lang: float, halb_breit: float, ende: int):
    """Kastenecken (x quer nach außen = Radiusrichtung, y längs) am Ende ``ende`` (+1/−1), Wagenmitte bei (rm, 0)."""
    return [(rm + s * halb_breit, ende * halb_lang) for s in (-1, 1)]


def kupplung_bogen(radius: float, a: dict, b: dict) -> dict:
    """Zwei gekuppelte Wagen im Bogen. a, b: {drehzapfen_abstand, kupplung_abstand, kasten_laenge, breite}.

    Wagen a liegt vor Wagen b; beide Kupplungspunkte werden gleichgesetzt (Kupplungsköpfe berühren sich). Rückgabe:
    seitlicher Versatz der Kupplungspunkte bei starrer Kupplung (Differenz der Kupplungsradien), Knickwinkel, kleinster
    Abstand der Kastenenden innen und außen (≤ 0 = Berührung)."""
    R = float(radius)
    werte = []
    for w in (a, b):
        p = float(w["drehzapfen_abstand"])
        rm = math.sqrt(R * R - p * p / 4)
        k2 = float(w["kupplung_abstand"]) / 2
        werte.append({"rm": rm, "k2": k2, "l2": float(w["kasten_laenge"]) / 2, "b2": float(w["breite"]) / 2,
                      "winkel": math.atan2(k2, rm), "rk": math.hypot(rm, k2)})
    wa, wb = werte
    knick = wa["winkel"] + wb["winkel"]

    def kasten_ende(w, drehung, vorz):
        """Eckpunkte des Kastenendes in Weltkoordinaten (Bogenmitte = 0, Kupplungspunkt bei Winkel 0)."""
        pts = []
        for s in (-1, 1):
            x, y = w["rm"] + s * w["b2"], vorz * w["l2"]
            c, si = math.cos(drehung), math.sin(drehung)
            pts.append((x * c - y * si, x * si + y * c))
        return pts

    # Wagen a: Kupplungspunkt (rm, +k2) auf Winkel 0 drehen; Wagen b: (rm, −k2) auf Winkel 0
    ea = kasten_ende(wa, -wa["winkel"], +1)
    eb = kasten_ende(wb, +wb["winkel"], -1)
    innen = math.dist(ea[0], eb[0])
    aussen = math.dist(ea[1], eb[1])
    return {"radius_m": R, "knickwinkel_grad": round(math.degrees(knick), 4),
            "versatz_m": round(abs(wa["rk"] - wb["rk"]), 4),
            "kasten_abstand_innen_m": round(innen, 4), "kasten_abstand_aussen_m": round(aussen, 4),
            "kasten_abstand_gerade_m": round(wa["k2"] - wa["l2"] + wb["k2"] - wb["l2"], 4)}


def pfade_pruefen(glb_pfad, pfade: list[str]) -> dict:
    """Sind alle Knotenpfade („A/B/C“ ab der Szenenwurzel) in der GLB vorhanden?"""
    j, _ = gg._chunks(Path(glb_pfad))
    vorhanden = set(fl._pfade(j))
    fehlt = [p for p in pfade if p.strip("/") not in vorhanden]
    return {"geprueft": len(pfade), "fehlt": fehlt, "ok": not fehlt}


def drehgestell_freigang(glb_pfad, drehgestell: str, winkel_grad: float, fest: list[str] | None = None,
                         schritt_grad: float = 0.5, grenze: float = 0.3, luft: float = 0.0) -> dict:
    """Drehgestell (mit Radsätzen) um seine Hochachse von −winkel bis +winkel drehen und gegen `fest` (Standard:
    alle anderen Meshes außer weiteren Drehgestellen) messen."""
    j, _ = gg._chunks(Path(glb_pfad))
    pf = fl._pfade(j)
    punkt = fl.knoten_lage(glb_pfad, drehgestell)
    achse = fl._weltmatrix(j, fl._suche(pf, drehgestell))[:3, 1]
    return fl.glb_freilauf(glb_pfad, drehgestell, achse, punkt, -abs(winkel_grad), abs(winkel_grad), schritt_grad,
                           fest=fest, grenze=grenze, luft=luft)


def aufstand(glb_pfad, achse: str, aufstand_x: float) -> dict:
    """Radsatz in Ruhe: tiefster Punkt im Schnitt mit der Ebene x = ±aufstand_x (Weltkoordinaten) – soll auf der
    SOK (y = 0) liegen. Rückgabe je Seite die gemessene Höhe (None = kein Schnitt)."""
    tri = fl.dreiecke(glb_pfad, [achse], unterbaum=False)
    out = {}
    for name, sx in (("links", -1.0), ("rechts", 1.0)):
        x0 = sx * float(aufstand_x)
        ys = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            pa, pb = tri[:, a], tri[:, b]
            da, db = pa[:, 0] - x0, pb[:, 0] - x0
            m = (da * db <= 0) & (np.abs(da - db) > 1e-12)
            if m.any():
                t = da[m] / (da[m] - db[m])
                ys.append(pa[m, 1] + t * (pb[m, 1] - pa[m, 1]))
        out[name] = round(float(np.concatenate(ys).min()), 5) if ys else None
    return out
