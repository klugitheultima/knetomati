"""Reine Rechenlogik für `teile_trennen.py` (nur numpy, kein bpy): Regeln prüfen, Bereiche als Flächenmasken.

Alle Bereiche werden im Datei-Koordinatensystem ausgewertet (bei oben="+Y": Y oben, wie in der GLB), damit die
Regeln genau die Zahlen benutzen, die man in der Datei/Vorschau/`markierungen.json` sieht. Blender rechnet innen mit
Z oben; die Umrechnung macht `zu_datei` / `zu_blender`.

Regel (dict):
  art     box | ebene | zylinderschale | kugel (Alias punkte) | lose_teile | material | farbe
  aktion  entfernen (Standard) | abtrennen
  name    Dateiname des abgetrennten Teils (ohne .glb)
  relativ True: Punkte/Min/Max als Anteil 0…1 der Bounding-Box, Längen (Radius, Abstand, Dicke) als Anteil der halben
          größeren Grundrisskante
  und     [Bereich, …]  zusätzlich müssen alle diese Bereiche zutreffen (Schnittmenge)
  ohne    [Bereich, …]  diese Bereiche werden ausgenommen
  auswahl mitte (Standard: Flächenmitte im Bereich) | ein_eckpunkt (mindestens ein Eckpunkt) | alle_eckpunkte
  loecher_schliessen  True (Standard): Schnittöffnungen schließen; False: offen lassen (z. B. wenn ein Baustein die
          Stelle abdeckt und eine Füllfläche quer durch den Raum stören würde)
  Bereich = dict mit art und den Feldern unten (ohne aktion/name).
"""
from __future__ import annotations

import json
import math
import re

import numpy as np

ARTEN = ("box", "ebene", "zylinderschale", "kugel", "punkte", "lose_teile", "material", "farbe")
AKTIONEN = ("entfernen", "abtrennen")
UNENDLICH = float("inf")


class RegelFehler(ValueError):
    pass


# ----------------------------------------------------------------------------
# Koordinaten
# ----------------------------------------------------------------------------
def zu_datei(p, oben: str = "+Y") -> np.ndarray:
    """Blender (X, Y, Z oben) -> Datei. +Y: (X, Z, -Y)."""
    p = np.asarray(p, dtype=np.float64)
    if oben != "+Y":
        return p.copy()
    return np.stack([p[..., 0], p[..., 2], -p[..., 1]], axis=-1)


def zu_blender(p, oben: str = "+Y") -> np.ndarray:
    """Datei -> Blender. +Y: (x, -z, y). Gilt auch für Richtungen (Normalen)."""
    p = np.asarray(p, dtype=np.float64)
    if oben != "+Y":
        return p.copy()
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], axis=-1)


def hochachse(oben: str = "+Y") -> str:
    return "y" if oben == "+Y" else "z"


ACHSE = {"x": 0, "y": 1, "z": 2}


# ----------------------------------------------------------------------------
# Regeln prüfen und auf absolute Datei-Koordinaten bringen
# ----------------------------------------------------------------------------
def dateiname(name: str) -> str:
    n = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name or "").strip()).strip("._")
    return n[:80]


def _vec(v, n=3, feld="Wert") -> np.ndarray:
    try:
        a = np.asarray(v, dtype=np.float64).reshape(-1)
    except (TypeError, ValueError):
        raise RegelFehler(f"{feld}: Zahlenliste erwartet, bekommen {v!r}")
    if len(a) != n:
        raise RegelFehler(f"{feld}: {n} Zahlen erwartet, bekommen {v!r}")
    return a


def _absolut_bereich(b: dict, bmin, bmax, oben: str) -> dict:
    """Relative Angaben (Anteil der Bounding-Box) in Meter umrechnen. Gibt eine neue dict zurück."""
    b = dict(b)
    art = b.get("art")
    if art == "punkte":
        art = b["art"] = "kugel"
    if art not in ARTEN:
        raise RegelFehler(f"Unbekannte Regel-Art {art!r} (erlaubt: {', '.join(ARTEN)})")
    if not b.get("relativ"):
        return b
    bmin, bmax = np.asarray(bmin, float), np.asarray(bmax, float)
    groesse = bmax - bmin
    h = ACHSE[hochachse(oben)]
    laenge = 0.5 * max(groesse[i] for i in range(3) if i != h)

    def punkt(v):
        return (bmin + _vec(v) * groesse).tolist()

    def lang(v):
        if v is None:
            return None
        if isinstance(v, (list, tuple)):
            return [float(x) * laenge for x in v]
        return float(v) * laenge

    for k in ("min", "max", "punkt", "mitte"):
        if k in b and b[k] is not None and len(b[k]) == 3:
            b[k] = punkt(b[k])
    if "punkte" in b and b["punkte"] is not None:
        b["punkte"] = [punkt(p) for p in b["punkte"]]
    if "ebenen" in b:
        b["ebenen"] = [dict(e, punkt=punkt(e["punkt"])) for e in b["ebenen"]]
    for k in ("radius", "radius_innen", "radius_aussen", "abstand_innen", "abstand_aussen", "dicke", "nachfaerben", "profil_max_hub"):
        if k in b and b[k] is not None and b[k] != "auto":
            b[k] = lang(b[k])
    for k in ("hoehe", "referenz_hoehe"):
        if b.get(k) is not None:
            ax = ACHSE[b.get("achse") or hochachse(oben)]
            b[k] = [bmin[ax] + float(x) * groesse[ax] for x in b[k]]
    b["relativ"] = False
    for k in ("und", "ohne"):
        if b.get(k):
            b[k] = [_absolut_bereich(x, bmin, bmax, oben) for x in b[k]]
    return b


def regeln_vorbereiten(regeln: list[dict], bmin, bmax, oben: str = "+Y") -> list[dict]:
    """Prüft die Regeln, ergänzt Standardwerte und rechnet relative Angaben um."""
    if not isinstance(regeln, list) or not regeln:
        raise RegelFehler("Keine Regeln angegeben.")
    aus, namen = [], set()
    for i, r in enumerate(regeln):
        if not isinstance(r, dict):
            raise RegelFehler(f"Regel {i + 1}: dict erwartet")
        r = _absolut_bereich(r, bmin, bmax, oben)
        aktion = r.get("aktion", "entfernen")
        if aktion not in AKTIONEN:
            raise RegelFehler(f"Regel {i + 1}: unbekannte Aktion {aktion!r} (entfernen | abtrennen)")
        r["aktion"] = aktion
        name = dateiname(r.get("name") or f"regel_{i + 1}")
        if not name:
            name = f"regel_{i + 1}"
        if aktion == "abtrennen":
            if name == "rest":
                raise RegelFehler("Der Name „rest“ ist für den Rest vergeben.")
            if name in namen:
                raise RegelFehler(f"Teilname doppelt: {name}")
            namen.add(name)
        r["name"] = name
        r.setdefault("schneiden", r["art"] in ("box", "ebene"))
        r.setdefault("warnen_ab", 0.5)
        r["loecher_schliessen"] = bool(r.get("loecher_schliessen", True))
        r.setdefault("auswahl", "mitte")
        if r["auswahl"] not in ("mitte", "ein_eckpunkt", "alle_eckpunkte"):
            raise RegelFehler(f"Regel {i + 1}: auswahl mitte | ein_eckpunkt | alle_eckpunkte")
        if r["auswahl"] != "mitte" and any(x.get("art") in ("material", "farbe")
                                          for x in [r] + (r.get("und") or []) + (r.get("ohne") or [])):
            raise RegelFehler(f"Regel {i + 1}: material/farbe wirken je Fläche – auswahl muss „mitte“ sein")
        _pruefen(r, i)
        for b in (r.get("und") or []) + (r.get("ohne") or []):
            _pruefen(b, i)
        aus.append(r)
    return aus


def _pruefen(b: dict, i: int) -> None:
    art = b["art"]
    try:
        if art == "box":
            mn, mx = _vec(b["min"], feld="min"), _vec(b["max"], feld="max")
            if np.any(mx < mn):
                raise RegelFehler("box: max muss ≥ min sein")
            if b.get("profil_bruecke") is not None and b["profil_bruecke"] not in ("x", "y", "z"):
                raise RegelFehler("box: profil_bruecke x | y | z")
        elif art == "ebene":
            for e in plane_liste(b):
                _vec(e["punkt"], feld="punkt")
                n = _vec(e["normale"], feld="normale")
                if np.linalg.norm(n) < 1e-12:
                    raise RegelFehler("ebene: Normale ist null")
        elif art == "kugel":
            if not punkte_von(b):
                raise RegelFehler("kugel: keine Punkte (punkte oder markierungen)")
            if float(b.get("radius", 0) or 0) <= 0:
                raise RegelFehler("kugel: radius > 0 nötig")
        elif art == "material":
            if not (b.get("namen") or b.get("name_material")):
                raise RegelFehler("material: namen [..] nötig")
        elif art == "farbe":
            if not b.get("farbe"):
                raise RegelFehler("farbe: farbe (#rrggbb) nötig")
        elif art == "zylinderschale":
            if (b.get("achse") or "y") not in ACHSE:
                raise RegelFehler("zylinderschale: achse x | y | z")
    except KeyError as e:
        raise RegelFehler(f"Regel {i + 1} ({art}): Feld {e} fehlt")
    except RegelFehler as e:
        raise RegelFehler(f"Regel {i + 1}: {e}")


def plane_liste(b: dict) -> list[dict]:
    if b.get("ebenen"):
        return list(b["ebenen"])
    return [{"punkt": b["punkt"], "normale": b["normale"]}]


def box_ebenen(b: dict) -> list[dict]:
    """Die sechs Ebenen einer Box (Normale zeigt nach innen)."""
    mn, mx = _vec(b["min"]), _vec(b["max"])
    out = []
    for a in range(3):
        n = np.zeros(3)
        n[a] = 1.0
        out.append({"punkt": mn.tolist(), "normale": n.tolist()})
        out.append({"punkt": mx.tolist(), "normale": (-n).tolist()})
    return out


def punkte_von(b: dict) -> list[list[float]]:
    """Punkte einer Kugel-Regel: `punkte` [[x,y,z],…] und/oder `markierungen` (Liste wie markierungen.json
    oder Pfad dazu). Markierungen mit `erledigt: true` zählen nur mit `auch_erledigte: true`. `nummern` filtert."""
    pts = [list(map(float, p)) for p in (b.get("punkte") or [])]
    m = b.get("markierungen")
    if isinstance(m, str):
        with open(m, encoding="utf-8") as f:
            m = json.load(f)
    if m:
        nummern = set(b.get("nummern") or [])
        for x in m:
            if not isinstance(x, dict) or not x.get("punkt"):
                continue
            if x.get("erledigt") and not b.get("auch_erledigte"):
                continue
            if nummern and x.get("nr") not in nummern:
                continue
            pts.append(list(map(float, x["punkt"])))
    return pts


# ----------------------------------------------------------------------------
# Bereiche als Masken (P = Punkte in Datei-Koordinaten, N×3)
# ----------------------------------------------------------------------------
def gewichteter_median(werte: np.ndarray, gewichte: np.ndarray) -> float:
    if len(werte) == 0:
        return float("nan")
    o = np.argsort(werte)
    w = np.cumsum(gewichte[o])
    return float(werte[o][np.searchsorted(w, w[-1] * 0.5)])


def _zyl_koord(P, b: dict, oben: str, mitte_standard):
    ax = ACHSE[b.get("achse") or hochachse(oben)]
    u_ax, v_ax = [i for i in range(3) if i != ax]
    m = b.get("mitte")
    if m is None:
        m = mitte_standard
    m = np.asarray(m, dtype=np.float64).reshape(-1)
    if len(m) == 2:
        mu, mv = m
    else:
        mu, mv = m[u_ax], m[v_ax]
    u, v = P[:, u_ax] - mu, P[:, v_ax] - mv
    return u, v, P[:, ax]


def mantel_profil(P, A, b: dict, oben: str, mitte_standard, sektoren: int = 36, kontext_normalen=None) -> np.ndarray:
    """Radius der Mantelfläche je Winkelsektor: flächengewichteter Median der Flächenradien im Referenz-Höhenband.
    Mit Normalen (Datei-Koordinaten) zählen nur nach außen zeigende Flächen. Leere Sektoren werden aus den Nachbarn aufgefüllt, danach leicht geglättet (Median aus 3)."""
    u, v, h = _zyl_koord(P, b, oben, mitte_standard)
    band = b.get("referenz_hoehe") or b.get("hoehe")
    ok = np.ones(len(P), bool)
    if band:
        ok &= (h >= band[0]) & (h <= band[1])
    r = np.hypot(u, v)
    N = (kontext_normalen if kontext_normalen is not None else None)
    if N is not None:   # nur Flächen, die nach außen zeigen (Mantel), nicht Deckel, Böden, Stufenseiten
        ax = ACHSE[b.get("achse") or hochachse(oben)]
        u_ax, v_ax = [i for i in range(3) if i != ax]
        radial = (N[:, u_ax] * u + N[:, v_ax] * v) / np.maximum(r, 1e-12)
        ok &= radial > 0.5
    t = (np.degrees(np.arctan2(v, u)) % 360.0)
    s = np.minimum((t / (360.0 / sektoren)).astype(int), sektoren - 1)
    prof = np.full(sektoren, np.nan)
    for k in range(sektoren):
        m = ok & (s == k)
        if m.any():
            prof[k] = gewichteter_median(r[m], A[m])
    if np.all(np.isnan(prof)):
        raise RegelFehler("zylinderschale mantel=auto: keine Flächen im Referenz-Höhenband")
    idx = np.arange(sektoren)
    gut = ~np.isnan(prof)
    prof = np.interp(idx, idx[gut], prof[gut], period=sektoren)
    glatt = np.array([np.median([prof[(k - 1) % sektoren], prof[k], prof[(k + 1) % sektoren]]) for k in idx])
    return glatt


def _profil_bei(prof: np.ndarray, t_grad: np.ndarray) -> np.ndarray:
    n = len(prof)
    x = t_grad / (360.0 / n) - 0.5   # Sektormitte
    i0 = np.floor(x).astype(int)
    f = x - i0
    return prof[i0 % n] * (1 - f) + prof[(i0 + 1) % n] * f


def _radius_norm(u, v, rad):
    """Normierter Ellipsenradius: <1 innen, >1 außen. rad = Zahl oder [ru, rv]."""
    if isinstance(rad, (list, tuple, np.ndarray)):
        ru, rv = float(rad[0]), float(rad[1])
    else:
        ru = rv = float(rad)
    ru, rv = max(ru, 1e-12), max(rv, 1e-12)
    return np.sqrt((u / ru) ** 2 + (v / rv) ** 2)


def maske(b: dict, P: np.ndarray, A: np.ndarray, oben: str, bmin, bmax, kontext: dict | None = None) -> np.ndarray:
    """Bool-Maske je Punkt (Flächenmitte) für einen Bereich, inkl. `und`/`ohne`. `lose_teile` liefert hier
    alles (die Auswahl je Insel macht das Blender-Skript). kontext sammelt Zusatzinfos (z. B. Mantelprofil)."""
    art = b["art"]
    mitte_std = (np.asarray(bmin, float) + np.asarray(bmax, float)) / 2
    if art == "box":
        mn, mx = _vec(b["min"]), _vec(b["max"])
        m = np.all((P >= mn) & (P <= mx), axis=1)
    elif art == "ebene":
        m = np.ones(len(P), bool)
        for e in plane_liste(b):
            n = _vec(e["normale"])
            n = n / np.linalg.norm(n)
            m &= (P - _vec(e["punkt"])) @ n >= 0
    elif art == "kugel":
        pts = np.asarray(punkte_von(b), dtype=np.float64)
        rad = float(b["radius"])
        m = np.zeros(len(P), bool)
        for p in pts:
            m |= np.sum((P - p) ** 2, axis=1) <= rad * rad
    elif art == "zylinderschale":
        u, v, h = _zyl_koord(P, b, oben, mitte_std)
        m = np.ones(len(P), bool)
        if b.get("hoehe"):
            m &= (h >= float(b["hoehe"][0])) & (h <= float(b["hoehe"][1]))
        t = np.degrees(np.arctan2(v, u)) % 360.0
        if b.get("winkel"):
            w0, w1 = float(b["winkel"][0]) % 360.0, float(b["winkel"][1]) % 360.0
            m &= ((t >= w0) & (t <= w1)) if w0 <= w1 else ((t >= w0) | (t <= w1))
        if b.get("mantel") == "auto":
            # Profil immer aus den Flächen (auch wenn P Eckpunkte sind, siehe auswahl=ein_eckpunkt)
            fd = (kontext or {}).get("flaechen")
            if fd is not None:
                prof = mantel_profil(fd[0], fd[1], b, oben, mitte_std, kontext_normalen=fd[2])
            else:
                prof = mantel_profil(P, A, b, oben, mitte_std, kontext_normalen=(kontext or {}).get("normalen"))
            if kontext is not None:
                kontext.setdefault("mantel_profil", []).append([round(float(x), 3) for x in prof])
            d = np.hypot(u, v) - _profil_bei(prof, t)
            m &= d >= float(b.get("abstand_innen", 0.0) if b.get("abstand_innen") is not None else -UNENDLICH)
            if b.get("abstand_aussen") is not None:
                m &= d <= float(b["abstand_aussen"])
        else:
            if b.get("radius_innen") is not None:
                m &= _radius_norm(u, v, b["radius_innen"]) >= 1.0
            if b.get("radius_aussen") is not None:
                m &= _radius_norm(u, v, b["radius_aussen"]) <= 1.0
    elif art == "lose_teile":
        m = np.ones(len(P), bool)
    elif art == "material":
        namen = b.get("namen") or [b.get("name_material")]
        namen = {str(x).lower() for x in (namen if isinstance(namen, list) else [namen])}
        mat = (kontext or {}).get("material")
        if mat is None:
            raise RegelFehler("material: Flächenmaterialien fehlen")
        m = np.array([str(x).lower() in namen for x in mat], dtype=bool)
    elif art == "farbe":
        lab = (kontext or {}).get("farbe_lab")
        if lab is None:
            m = np.zeros(len(P), bool)   # Modell ohne Farben: trifft nichts (Warnung kommt über „trifft nichts“)
        else:
            try:
                import _farben as fb
            except ImportError:   # Import als Paket (Tests)
                from . import _farben as fb
            ziel = fb.hex_zu_lab(b["farbe"])
            m = np.linalg.norm(lab - ziel, axis=1) <= float(b.get("toleranz", 22.0))
    else:
        raise RegelFehler(f"Unbekannte Regel-Art {art!r}")
    for x in b.get("und") or []:
        m &= maske(x, P, A, oben, bmin, bmax, kontext)
    for x in b.get("ohne") or []:
        m &= ~maske(x, P, A, oben, bmin, bmax, kontext)
    return m


def ebenen_fuer_schnitt(b: dict) -> list[dict]:
    """Schnittebenen einer Regel (Datei-Koordinaten): box -> 6 Ebenen, ebene -> ihre Ebenen, sonst keine."""
    if b["art"] == "box":
        return box_ebenen(b)
    if b["art"] == "ebene":
        return plane_liste(b)
    return []


def inseln_waehlen(insel: np.ndarray, A: np.ndarray, n_dreiecke: np.ndarray, in_bereich: np.ndarray, b: dict,
                   gesamt_flaeche: float) -> np.ndarray:
    """Auswahl ganzer Inseln für `lose_teile`. Filter: max_anteil / min_anteil (Flächenanteil am Original),
    max_dreiecke, groesste_behalten (Standard True), und/ohne über `in_bereich` (Insel zählt, wenn ≥ 50 % ihrer
    Fläche im Bereich liegen). Gibt die Flächenmaske zurück."""
    if len(insel) == 0:
        return np.zeros(0, bool)
    n = int(insel.max()) + 1
    fl = np.bincount(insel, weights=A, minlength=n)
    tri = np.bincount(insel, weights=n_dreiecke, minlength=n)
    drin = np.bincount(insel, weights=A * in_bereich, minlength=n)
    ok = np.ones(n, bool)
    g = max(gesamt_flaeche, 1e-12)
    if b.get("max_anteil") is not None:
        ok &= fl / g <= float(b["max_anteil"])
    if b.get("min_anteil") is not None:
        ok &= fl / g >= float(b["min_anteil"])
    if b.get("max_dreiecke") is not None:
        ok &= tri <= float(b["max_dreiecke"])
    ok &= drin >= 0.5 * np.maximum(fl, 1e-30)
    if b.get("groesste_behalten", True):
        ok[int(fl.argmax())] = False
    return ok[insel]


def planaritaet(punkte: np.ndarray) -> float:
    """Abweichung von der Ausgleichsebene relativ zur Größe (0 = eben)."""
    p = np.asarray(punkte, float)
    if len(p) < 4:
        return 0.0
    q = p - p.mean(0)
    s = np.linalg.svd(q, compute_uv=False)
    groesse = float(np.ptp(p, axis=0).max()) or 1.0
    return float(s[-1] / math.sqrt(len(p)) / groesse)


def einfaches_vieleck(punkte: np.ndarray, max_ecken: int = 600) -> bool:
    """True, wenn die Schleife auf ihre Ausgleichsebene projiziert ein einfaches Vieleck ist (keine Selbstschnitte).
    Dann kann sie als Vieleck trianguliert werden (folgt dem Rand besser als ein Fächer)."""
    p = np.asarray(punkte, float)
    n = len(p)
    if n < 3 or n > max_ecken:
        return n == 3
    q = p - p.mean(0)
    _, _, vt = np.linalg.svd(q, full_matrices=False)
    xy = q @ vt[:2].T
    a, b = xy, np.roll(xy, -1, axis=0)
    if abs(0.5 * np.sum(a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1])) < 1e-12:
        return False

    def kreuz(o, u, v):
        return (u[..., 0] - o[..., 0]) * (v[..., 1] - o[..., 1]) - (u[..., 1] - o[..., 1]) * (v[..., 0] - o[..., 0])
    for i in range(n):
        j = np.arange(i + 2, n)
        if i == 0:
            j = j[j != n - 1]
        if not len(j):
            continue
        p1, p2 = a[i], b[i]
        q1, q2 = a[j], b[j]
        d1 = kreuz(p1, p2, q1)
        d2 = kreuz(p1, p2, q2)
        d3 = kreuz(q1, q2, p1[None])
        d4 = kreuz(q1, q2, p2[None])
        if np.any((d1 * d2 < 0) & (d3 * d4 < 0)):
            return False
    return True
