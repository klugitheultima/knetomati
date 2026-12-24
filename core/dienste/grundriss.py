"""Grundriss-Beilage für Gebäude (``beilagen/grundriss.json``): lesen, Schema prüfen, gegen das GLB prüfen,
Einträge für die Prüfliste, Draufsicht als PNG und Linien für ein späteres 3D-Overlay. Rechnet nur mit numpy
(kein Qt, kein bpy); die Draufsicht zeichnet Pillow.

Format 1 (mit dem Spiel abgestimmt, planung/technik/grundriss.md)::

    {"format": 1,
     "geschosse": [{"name": "EG", "boden_y": 0.0, "hoehe": 2.6,
                    "waende": [{"von": [x, z], "nach": [x, z], "dicke": 0.3}],
                    "oeffnungen": [{"art": "tuer|tor|fenster|durchgang", "wand": 0, "mitte": [x, z],
                                    "breite": 1.4, "hoehe": 2.2, "bruestung": 0.0, "knoten": "Door_Hinge"}],
                    "raeume": [{"name": "Raum_1", "polygon": [[x, z], …], "begehbar": true}],
                    "treppen": [{"von": [x, y, z], "nach": [x, y, z], "breite": 1.0}]}],
     "dach": {"knoten": "Roof", "ausblendbar": false}}

Lokale Modellmeter (Y oben), Wandindizes ab 0 je Geschoss, ``boden_y`` absolut, ``bruestung`` relativ zum
Geschossboden, ``mitte`` auf der Wandachse, Polygone ohne doppelten Schlusspunkt, Knotenpfade relativ zur Wurzel.
"""
from __future__ import annotations

import io
import json
import math
from pathlib import Path

import numpy as np

from core.dienste import glb as glb_info
from core.dienste import glb_geometrie as gg

FORMAT = 1
ARTEN = ("tuer", "tor", "fenster", "durchgang")
DATEI = "grundriss.json"                 # in beilagen/ einer Version
MINDEST_DURCHGANG = (1.4, 2.2)           # m, lichte Breite × Höhe für Ego (Konzept 2.1) – nur Hinweis
RAND = 0.03                              # m: Kastenprobe so weit innerhalb des Lichtmaßes (Zarge, Boden)
TOL_ACHSE = 0.05                         # m: ``mitte`` höchstens so weit neben der Wandachse
TOL_BODEN = 0.06                         # m: Boden/Treppenende höchstens so weit über/unter boden_y
TOL_HOEHE = 0.02                         # m: lichte Höhe darf so viel kürzer sein
FENSTER_FREI = 0.7                       # Anteil freier Strahlen im Fenster (Sprossen und Rahmen erlaubt)
WAND_ANTEIL = 0.8                        # Anteil der Wandproben mit Geometrie
RAUM_ANTEIL = 0.9                        # Anteil der Raumproben mit Boden
HOEHE_ANTEIL = 0.8                       # Anteil der Raumproben mit voller lichter Höhe
PERSON = (0.5, 2.0)                      # m: Kastenprobe in der Raummitte (Breite = Tiefe, Höhe)

FARBEN = {"wand": "#3a3f47", "tuer": "#e8862a", "tor": "#c03fd0", "fenster": "#2fb4e0", "durchgang": "#3fb950",
          "raum": "#d9e4f0", "treppe": "#8a63d2", "fehler": "#e0303a", "text": "#1d2228"}


# ---------------------------------------------------------------------------------------------------------------------
# Lesen und Schema

def lesen(quelle) -> dict:
    """Grundriss aus einer Datei, einem Versionsordner (``beilagen/grundriss.json``), JSON-Text oder dict."""
    if isinstance(quelle, dict):
        return quelle
    if isinstance(quelle, (str, Path)):
        p = Path(quelle)
        if isinstance(quelle, str) and quelle.lstrip().startswith("{"):
            return json.loads(quelle)
        if p.is_dir():
            p = p / "beilagen" / DATEI
        return json.loads(p.read_text(encoding="utf-8"))
    raise ValueError("Grundriss: dict, JSON-Text oder Pfad erwartet")


def _zahl(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _vek(v, n) -> bool:
    return isinstance(v, (list, tuple)) and len(v) == n and all(_zahl(x) for x in v)


def _wand_rahmen(w: dict):
    """(Anfang a, Richtung u (Einheit), Normale n, Länge) einer Wand im Grundriss (x, z)."""
    a, b = np.asarray(w["von"], float), np.asarray(w["nach"], float)
    d = b - a
    laenge = float(np.linalg.norm(d))
    u = d / max(laenge, 1e-12)
    return a, u, np.array([-u[1], u[0]]), laenge


def schema_pruefen(daten: dict) -> dict:
    """Format prüfen. Rückgabe {ok, fehler: [..], hinweise: [..]} – ok False bei Fehlern, None bei nur Hinweisen."""
    fehler: list[str] = []
    hinweise: list[str] = []
    if not isinstance(daten, dict):
        return {"ok": False, "fehler": ["Grundriss ist kein JSON-Objekt"], "hinweise": []}
    if daten.get("format") != FORMAT:
        fehler.append(f"format muss {FORMAT} sein (ist {daten.get('format')!r})")
    gs = daten.get("geschosse")
    if not isinstance(gs, list) or not gs:
        fehler.append("geschosse fehlt oder ist leer")
        gs = []
    boeden = []
    for gi, g in enumerate(gs):
        wo = f"Geschoss {gi}"
        if not isinstance(g, dict):
            fehler.append(f"{wo}: kein Objekt")
            continue
        if isinstance(g.get("name"), str) and g["name"]:
            wo = f"Geschoss „{g['name']}“"
        else:
            fehler.append(f"{wo}: name fehlt")
        if not _zahl(g.get("boden_y")):
            fehler.append(f"{wo}: boden_y fehlt oder ist keine Zahl")
        else:
            boeden.append(float(g["boden_y"]))
        if not _zahl(g.get("hoehe")) or g["hoehe"] <= 0:
            fehler.append(f"{wo}: hoehe muss > 0 sein")
        hoehe = float(g["hoehe"]) if _zahl(g.get("hoehe")) else None
        waende = g.get("waende")
        if not isinstance(waende, list):
            fehler.append(f"{wo}: waende fehlt")
            waende = []
        gute_waende: dict[int, dict] = {}
        for wi, w in enumerate(waende):
            if not isinstance(w, dict) or not _vek(w.get("von"), 2) or not _vek(w.get("nach"), 2):
                fehler.append(f"{wo}, Wand {wi}: von/nach müssen [x, z] sein")
                continue
            if not _zahl(w.get("dicke")) or w["dicke"] <= 0:
                fehler.append(f"{wo}, Wand {wi}: dicke muss > 0 sein")
                continue
            if np.hypot(w["nach"][0] - w["von"][0], w["nach"][1] - w["von"][1]) < 1e-6:
                fehler.append(f"{wo}, Wand {wi}: von und nach sind gleich")
                continue
            gute_waende[wi] = w
        for oi, o in enumerate(g.get("oeffnungen") or []):
            ow = f"{wo}, Öffnung {oi}"
            if not isinstance(o, dict):
                fehler.append(f"{ow}: kein Objekt")
                continue
            if o.get("art") not in ARTEN:
                fehler.append(f"{ow}: art muss {'|'.join(ARTEN)} sein (ist {o.get('art')!r})")
            if not isinstance(o.get("wand"), int) or isinstance(o.get("wand"), bool) or not 0 <= o["wand"] < len(waende):
                fehler.append(f"{ow}: wand {o.get('wand')!r} ist kein Wandindex (0 … {len(waende) - 1})")
                continue
            if not _vek(o.get("mitte"), 2):
                fehler.append(f"{ow}: mitte muss [x, z] sein")
                continue
            ok_mass = True
            for k in ("breite", "hoehe"):
                if not _zahl(o.get(k)) or o[k] <= 0:
                    fehler.append(f"{ow}: {k} muss > 0 sein")
                    ok_mass = False
            if not _zahl(o.get("bruestung", 0.0)) or o.get("bruestung", 0.0) < 0:
                fehler.append(f"{ow}: bruestung muss ≥ 0 sein")
                ok_mass = False
            if "knoten" in o and (not isinstance(o["knoten"], str) or not o["knoten"].strip("/")):
                fehler.append(f"{ow}: knoten muss ein Knotenpfad sein")
            if not ok_mass:
                continue
            if hoehe is not None and o.get("bruestung", 0.0) + o["hoehe"] > hoehe + 1e-6:
                hinweise.append(f"{ow}: Oberkante {o.get('bruestung', 0.0) + o['hoehe']:.2f} m über der "
                                f"Geschosshöhe {hoehe:.2f} m")
            w = gute_waende.get(o["wand"])
            if w is None:
                continue
            a, u, n, laenge = _wand_rahmen(w)
            r = np.asarray(o["mitte"], float) - a
            quer, laengs = abs(float(r @ n)), float(r @ u)
            if quer > TOL_ACHSE:
                fehler.append(f"{ow}: mitte liegt {quer:.3f} m neben der Achse von Wand {o['wand']}")
            rand = w["dicke"] / 2 + 1e-6
            if laengs - o["breite"] / 2 < -rand or laengs + o["breite"] / 2 > laenge + rand:
                fehler.append(f"{ow}: ragt über das Ende von Wand {o['wand']} hinaus")
            if o["art"] in ("tuer", "tor", "durchgang") and o.get("bruestung", 0.0) > 0.0:
                hinweise.append(f"{ow}: {o['art']} mit Brüstung {o['bruestung']:.2f} m")
        for ri, ra in enumerate(g.get("raeume") or []):
            rw = f"{wo}, Raum {ri}"
            if not isinstance(ra, dict):
                fehler.append(f"{rw}: kein Objekt")
                continue
            if not isinstance(ra.get("name"), str) or not ra["name"]:
                fehler.append(f"{rw}: name fehlt")
            poly = ra.get("polygon")
            if not isinstance(poly, list) or len(poly) < 3 or not all(_vek(p, 2) for p in poly):
                fehler.append(f"{rw}: polygon braucht mindestens 3 Punkte [x, z]")
                continue
            if np.allclose(poly[0], poly[-1]):
                fehler.append(f"{rw}: polygon mit doppeltem Schlusspunkt (erster = letzter Punkt weglassen)")
            elif abs(_flaeche(np.asarray(poly, float))) < 1e-6:
                fehler.append(f"{rw}: polygon hat keine Fläche")
            if "begehbar" in ra and not isinstance(ra["begehbar"], bool):
                fehler.append(f"{rw}: begehbar muss true/false sein")
            if "lichte_hoehe" in ra and (not _zahl(ra["lichte_hoehe"]) or ra["lichte_hoehe"] <= 0):
                fehler.append(f"{rw}: lichte_hoehe muss > 0 sein")
        for ti, t in enumerate(g.get("treppen") or []):
            tw = f"{wo}, Treppe {ti}"
            if not isinstance(t, dict) or not _vek(t.get("von"), 3) or not _vek(t.get("nach"), 3):
                fehler.append(f"{tw}: von/nach müssen [x, y, z] sein")
                continue
            if not _zahl(t.get("breite")) or t["breite"] <= 0:
                fehler.append(f"{tw}: breite muss > 0 sein")
    for gi, g in enumerate(gs):
        for ti, t in enumerate((g.get("treppen") or []) if isinstance(g, dict) else []):
            if not isinstance(t, dict) or not _vek(t.get("von"), 3) or not _vek(t.get("nach"), 3):
                continue
            ev = _geschoss_bei(boeden, t["von"][1])
            en = _geschoss_bei(boeden, t["nach"][1])
            if ev is None or en is None:
                fehler.append(f"Geschoss {gi}, Treppe {ti}: von/nach liegen nicht auf einem boden_y")
            elif ev == en:
                fehler.append(f"Geschoss {gi}, Treppe {ti}: kein Geschosswechsel (beide Enden auf demselben Boden)")
    if len(set(round(b, 4) for b in boeden)) != len(boeden):
        fehler.append("zwei Geschosse haben denselben boden_y")
    dach = daten.get("dach")
    if not isinstance(dach, dict) or not isinstance(dach.get("knoten"), str) or not dach["knoten"].strip("/"):
        fehler.append("dach.knoten fehlt (z. B. \"Roof\")")
    elif dach.get("ausblendbar", False) is not False:
        fehler.append("dach.ausblendbar muss false sein (das Dach bleibt immer sichtbar)")
    return {"ok": False if fehler else (None if hinweise else True), "fehler": fehler, "hinweise": hinweise}


def _geschoss_bei(boeden: list[float], y: float) -> int | None:
    for i, b in enumerate(boeden):
        if abs(b - y) <= TOL_BODEN:
            return i
    return None


def _flaeche(poly: np.ndarray) -> float:
    x, z = poly[:, 0], poly[:, 1]
    return 0.5 * float(np.dot(x, np.roll(z, -1)) - np.dot(z, np.roll(x, -1)))


def _im_polygon(pkte: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """Punkt-in-Polygon (gerade/ungerade) für (n, 2)-Punkte."""
    x, z = pkte[:, 0][:, None], pkte[:, 1][:, None]
    x1, z1 = poly[:, 0][None, :], poly[:, 1][None, :]
    x2, z2 = np.roll(poly[:, 0], -1)[None, :], np.roll(poly[:, 1], -1)[None, :]
    kreuzt = (z1 > z) != (z2 > z)
    xs = x1 + (z - z1) * (x2 - x1) / np.where(z2 - z1 == 0, 1e-30, z2 - z1)
    return (kreuzt & (x < xs)).sum(1) % 2 == 1


def _abstand_rand(pkte: np.ndarray, poly: np.ndarray) -> np.ndarray:
    a, b = poly, np.roll(poly, -1, axis=0)
    ab = b - a
    t = np.clip(np.einsum("pkj,kj->pk", pkte[:, None, :] - a[None], ab) / np.maximum((ab * ab).sum(1), 1e-30), 0, 1)
    q = a[None] + t[..., None] * ab[None]
    return np.linalg.norm(pkte[:, None, :] - q, axis=2).min(1)


def raum_mitte(poly) -> list[float]:
    """Schwerpunkt des Polygons, bei konkaven Räumen der nächste innere Punkt mit Abstand zu den Wänden."""
    p = np.asarray(poly, float)
    a = _flaeche(p)
    if abs(a) > 1e-9:
        x, z = p[:, 0], p[:, 1]
        k = x * np.roll(z, -1) - np.roll(x, -1) * z
        c = np.array([((x + np.roll(x, -1)) * k).sum(), ((z + np.roll(z, -1)) * k).sum()]) / (6 * a)
    else:
        c = p.mean(0)
    if _im_polygon(c[None], p)[0] and _abstand_rand(c[None], p)[0] > 0.3:
        return c.tolist()
    proben = _raster(p, 0.1, 0.0)
    if not len(proben):
        return c.tolist()
    d = _abstand_rand(proben, p)
    wert = d - 0.2 * np.linalg.norm(proben - c, axis=1)
    return proben[int(np.argmax(wert))].tolist()


def _raster(poly: np.ndarray, schritt: float, abstand: float) -> np.ndarray:
    lo, hi = poly.min(0), poly.max(0)
    xs = np.arange(lo[0] + schritt / 2, hi[0], schritt)
    zs = np.arange(lo[1] + schritt / 2, hi[1], schritt)
    if not len(xs) or not len(zs):
        return np.zeros((0, 2))
    g = np.stack(np.meshgrid(xs, zs), -1).reshape(-1, 2)
    g = g[_im_polygon(g, poly)]
    if abstand > 0 and len(g):
        g = g[_abstand_rand(g, poly) >= abstand]
    return g


# ---------------------------------------------------------------------------------------------------------------------
# Netz aus der GLB

class Netz:
    """Sichtbare Dreiecke eines GLB in Modellkoordinaten (ohne ausgeblendete Knoten und Kollisionskörper), je Dreieck
    der Knotenindex und ob das Material Glas ist; dazu Knotenpfade, Eltern und Clips."""

    def __init__(self, glb_pfad):
        from core.dienste import freilauf as fl
        from core.dienste import gelenke
        self.pfad = Path(glb_pfad)
        self.j, bin_ = gg._chunks(self.pfad)
        self.nodes = self.j.get("nodes", [])
        self.pfade = fl._pfade(self.j)
        self.eltern = {c: i for i, n in enumerate(self.nodes) for c in n.get("children", [])}
        mats = [(m.get("name") or "").lower() for m in self.j.get("materials", [])]
        tris, knoten, glas = [], [], []
        ident = np.eye(4)

        def gehe(i, m, tiefe=0):
            if tiefe > 64 or i >= len(self.nodes):
                return
            n = self.nodes[i]
            if glb_info.ausgeblendet(n) or gelenke.ist_kollision(n.get("name", ""), n.get("extras")) \
                    or glb_info.nur_kollision(n.get("name", "")):
                return
            m = m @ np.array(glb_info._matrix(n), float).reshape(4, 4).T
            if "mesh" in n:
                for prim in self.j["meshes"][n["mesh"]].get("primitives", []):
                    if prim.get("mode", 4) != 4:
                        continue
                    pos = gg._accessor(self.j, bin_, prim["attributes"]["POSITION"]).astype(np.float64)
                    pos = pos @ m[:3, :3].T + m[:3, 3]
                    idx = (gg._accessor(self.j, bin_, prim["indices"]).reshape(-1).astype(np.int64)
                           if "indices" in prim else np.arange(len(pos)))
                    idx = idx[: len(idx) // 3 * 3].reshape(-1, 3)
                    tris.append(pos[idx])
                    knoten.append(np.full(len(idx), i, np.int64))
                    mn = mats[prim["material"]] if prim.get("material") is not None and prim["material"] < len(mats) else ""
                    ist_glas = "glas" in mn or "glass" in mn or "glas" in (n.get("name") or "").lower()
                    glas.append(np.full(len(idx), ist_glas, bool))
            for k in n.get("children", []):
                gehe(k, m, tiefe + 1)

        szenen = self.j.get("scenes", [])
        wurzeln = szenen[self.j.get("scene", 0)].get("nodes", []) if szenen else []
        if not wurzeln:
            wurzeln = [i for i in range(len(self.nodes)) if i not in self.eltern]
        for w in wurzeln:
            gehe(w, ident)
        self.tris = np.concatenate(tris) if tris else np.zeros((0, 3, 3))
        self.knoten = np.concatenate(knoten) if knoten else np.zeros(0, np.int64)
        self.glas = np.concatenate(glas) if glas else np.zeros(0, bool)
        self.clips = gelenke.clips(self.j)

    def suche(self, name: str) -> int | None:
        from core.dienste import freilauf as fl
        try:
            return fl._suche(self.pfade, name)
        except ValueError:
            return None

    def unterbaum(self, i: int) -> set[int]:
        out, st = set(), [i]
        while st:
            k = st.pop()
            out.add(k)
            st.extend(self.nodes[k].get("children", []))
        return out

    def name(self, i: int) -> str:
        return self.nodes[i].get("name", f"node{i}")

    def auswahl(self, ohne_knoten: set[int] | None = None, ohne_glas: bool = False) -> np.ndarray:
        m = np.ones(len(self.tris), bool)
        if ohne_knoten:
            m &= ~np.isin(self.knoten, list(ohne_knoten))
        if ohne_glas:
            m &= ~self.glas
        return m


# ---------------------------------------------------------------------------------------------------------------------
# Geometrie-Proben

def strahlen(orig: np.ndarray, richtung: np.ndarray, tris: np.ndarray, laenge: float | np.ndarray) -> np.ndarray:
    """Erster Treffer je Strahl (Möller–Trumbore, beidseitig). orig/richtung (R, 3), richtung normiert;
    Rückgabe t (R,) in Metern, inf ohne Treffer innerhalb von ``laenge``."""
    R = len(orig)
    out = np.full(R, np.inf)
    if not len(tris) or not R:
        return out
    laenge = np.broadcast_to(np.asarray(laenge, float), (R,))
    ende = orig + richtung * laenge[:, None]
    lo, hi = np.minimum(orig, ende).min(0) - 1e-6, np.maximum(orig, ende).max(0) + 1e-6
    tmn, tmx = tris.min(1), tris.max(1)
    tris = tris[np.all((tmx >= lo) & (tmn <= hi), axis=1)]
    if not len(tris):
        return out
    v0 = tris[:, 0]
    e1, e2 = tris[:, 1] - v0, tris[:, 2] - v0
    schritt = max(1, 300_000 // max(len(tris), 1))      # Speicher je Block klein halten
    for s in range(0, R, schritt):
        o, d, L = orig[s:s + schritt], richtung[s:s + schritt], laenge[s:s + schritt]
        p = np.cross(d[:, None, :], e2[None])                       # (r, t, 3)
        det = np.einsum("tj,rtj->rt", e1, p)
        gut = np.abs(det) > 1e-12
        inv = np.where(gut, 1.0 / np.where(gut, det, 1.0), 0.0)
        tv = o[:, None, :] - v0[None]
        u = np.einsum("rtj,rtj->rt", tv, p) * inv
        q = np.cross(tv, e1[None])
        v = np.einsum("rj,rtj->rt", d, q) * inv
        t = np.einsum("tj,rtj->rt", e2, q) * inv
        treffer = gut & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t >= 0) & (t <= L[:, None])
        out[s:s + schritt] = np.where(treffer, t, np.inf).min(1)
    return out


def kasten_treffer(tris: np.ndarray, mitte, halb, achsen=None) -> np.ndarray:
    """Indizes der Dreiecke, die einen (gedrehten) Kasten schneiden (Trennachsen-Test nach Akenine-Möller).
    ``achsen``: 3×3, Zeilen = Kastenachsen in Modellkoordinaten (Standard: X, Y, Z)."""
    if not len(tris):
        return np.zeros(0, np.int64)
    A = np.eye(3) if achsen is None else np.asarray(achsen, float)
    h = np.asarray(halb, float)
    v = (tris - np.asarray(mitte, float)) @ A.T                    # in Kastenkoordinaten
    idx = np.nonzero(np.all((v.min(1) <= h) & (v.max(1) >= -h), axis=1))[0]
    v = v[idx]
    if not len(idx):
        return idx
    e = [v[:, 1] - v[:, 0], v[:, 2] - v[:, 1], v[:, 0] - v[:, 2]]
    nrm = np.cross(e[0], e[1])
    ok = np.abs(np.einsum("ij,ij->i", nrm, v[:, 0])) <= (np.abs(nrm) * h).sum(1) + 1e-12
    for k in range(3):
        ek = np.zeros(3)
        ek[k] = 1.0
        for kante in e:
            a = np.cross(ek[None], kante)
            p = np.einsum("nvj,nj->nv", v, a)
            r = (np.abs(a) * h).sum(1)
            ok &= ~((p.min(1) > r + 1e-12) | (p.max(1) < -r - 1e-12))
    return idx[ok]


def _wand_achsen(u2: np.ndarray, n2: np.ndarray) -> np.ndarray:
    """Zeilen: Wandrichtung, oben, Wandnormale (3D, Y oben)."""
    return np.array([[u2[0], 0.0, u2[1]], [0.0, 1.0, 0.0], [n2[0], 0.0, n2[1]]])


# ---------------------------------------------------------------------------------------------------------------------
# Prüfungen gegen das GLB

def _p(punkt: str, ok, text: str) -> dict:
    return {"punkt": punkt, "ok": ok, "text": text}


def _oeffnung_pruefen(netz: Netz, g: dict, o: dict, w: dict, rand: float) -> dict:
    a, u, n, _ = _wand_rahmen(w)
    by = float(g["boden_y"])
    br = float(o.get("bruestung", 0.0))
    m2 = np.asarray(o["mitte"], float)
    mitte = np.array([m2[0], by + br + o["hoehe"] / 2, m2[1]])
    A = _wand_achsen(u, n)
    tiefe = w["dicke"] / 2 + 0.05
    ohne: set[int] = set()
    knoten_info = None
    if o.get("knoten"):
        k = netz.suche(o["knoten"])
        if k is None:
            knoten_info = {"ok": False, "text": f"Knoten „{o['knoten']}“ fehlt"}
        else:
            ohne = netz.unterbaum(k)
            knoten_info = _knoten_beweglich(netz, k)
    fenster = o["art"] == "fenster"
    maske = netz.auswahl(ohne, ohne_glas=fenster)
    tris, kn = netz.tris[maske], netz.knoten[maske]
    erg = {"art": o["art"], "wand": o["wand"], "mitte": [round(float(x), 4) for x in m2], "breite": o["breite"],
           "hoehe": o["hoehe"], "bruestung": br}
    if fenster:
        # Strahlen quer durch die Wand, Raster zwischen den Mitten (Sprossen in der Mitte fallen dazwischen)
        nb, nh = 8, 6
        su = (np.arange(nb) + 0.5) / nb - 0.5
        sh = (np.arange(nh) + 0.5) / nh - 0.5
        U, H = np.meshgrid(su * (o["breite"] - 2 * rand), sh * (o["hoehe"] - 2 * rand))
        start = mitte[None] + U.reshape(-1, 1) * A[0] + H.reshape(-1, 1) * A[1] - tiefe * A[2]
        t = strahlen(start, np.broadcast_to(A[2], start.shape).copy(), tris, 2 * tiefe)
        frei = float((~np.isfinite(t)).mean())
        erg.update({"frei_anteil": round(frei, 3), "ok": frei >= FENSTER_FREI,
                    "text": f"{round(frei * 100)} % der Strahlen frei (Glas zählt nicht)"})
    else:
        halb = [o["breite"] / 2 - rand, o["hoehe"] / 2 - rand, tiefe]
        hit = kasten_treffer(tris, mitte, halb, A)
        im_weg = sorted({netz.name(int(i)) for i in kn[hit]})
        erg.update({"ok": not len(hit), "im_weg": im_weg,
                    "text": "frei" if not len(hit) else f"{len(hit)} Dreiecke im Lichtmaß ({', '.join(im_weg[:4])})"})
        erg["gemessen"] = _lichtmass(tris, mitte, A, o, tiefe)
    if knoten_info is not None:
        erg["knoten"] = {"pfad": o["knoten"], **knoten_info}
    return erg


def _lichtmass(tris: np.ndarray, mitte: np.ndarray, A: np.ndarray, o: dict, tiefe: float) -> dict:
    """Lichte Breite und Höhe ab Brüstung, gemessen mit Strahlen quer durch die Wand (1-cm-Schritte)."""
    schritt = 0.01
    b2 = o["breite"] / 2 + 0.5
    us = np.arange(0.0, b2, schritt)
    hoehen = np.array([0.15, 0.5, 0.85]) * o["hoehe"] - o["hoehe"] / 2
    breiten = []
    for hy in hoehen:
        seiten = []
        for vz in (1.0, -1.0):
            start = mitte[None] + (vz * us)[:, None] * A[0] + hy * A[1] - tiefe * A[2]
            t = strahlen(start, np.broadcast_to(A[2], start.shape).copy(), tris, 2 * tiefe)
            zu = np.nonzero(np.isfinite(t))[0]
            seiten.append(us[zu[0]] if len(zu) else None)
        breiten.append(None if None in seiten else seiten[0] + seiten[1])
    unten = mitte - o["hoehe"] / 2 * A[1]
    ys = np.arange(schritt, o["hoehe"] + 0.5, schritt)
    hoehen_m = []
    for fu in (-0.25, 0.0, 0.25):
        start = unten[None] + fu * o["breite"] * A[0] + ys[:, None] * A[1] - tiefe * A[2]
        t = strahlen(start, np.broadcast_to(A[2], start.shape).copy(), tris, 2 * tiefe)
        zu = np.nonzero(np.isfinite(t))[0]
        hoehen_m.append(float(ys[zu[0]]) if len(zu) else None)
    b = [x for x in breiten if x is not None]
    h = [x for x in hoehen_m if x is not None]
    return {"breite": round(float(min(b)), 3) if len(b) == len(breiten) else None,
            "hoehe": round(float(min(h)), 3) if len(h) == len(hoehen_m) else None}


def _knoten_beweglich(netz: Netz, k: int) -> dict:
    """Hat der Knoten (oder sein Unterbaum oder direkter Elternknoten) einen Clip oder ein Gelenk?"""
    from core.dienste import gelenke
    kreis = netz.unterbaum(k) | ({netz.eltern[k]} if k in netz.eltern else set())
    namen = {netz.name(i) for i in kreis}
    clips = [c["name"] for c in netz.clips if namen & set(c["knoten"])]
    gl = []
    for i in kreis:
        kn = ((netz.nodes[i].get("extras") or {}).get("knetomati") or {})
        if isinstance(kn.get("beweglich"), dict) or kn.get("gelenk_fuer"):
            gl.append(netz.name(i))
    try:
        for g in gelenke.lesen(netz.pfad).get("gelenke", []):
            if g.get("knoten") in namen and g.get("art") != "knochen":
                gl.append(g["name"])
    except Exception:  # noqa: BLE001 – Gelenke sind nur ein Zusatz
        pass
    gl = sorted(set(gl))
    ok = bool(clips or gl)
    teile = ([f"Clip {', '.join(clips)}"] if clips else []) + ([f"Gelenk {', '.join(gl)}"] if gl else [])
    return {"ok": ok, "clips": clips, "gelenke": gl,
            "text": "; ".join(teile) if ok else "weder Clip noch Gelenk"}


def _wand_pruefen(netz: Netz, g: dict, wi: int, w: dict, oeffnungen: list[dict]) -> dict:
    a, u, n, laenge = _wand_rahmen(w)
    by, gh = float(g["boden_y"]), float(g["hoehe"])
    A = _wand_achsen(u, n)
    s_liste = np.linspace(0.0, laenge, max(3, int(laenge / 0.5) + 1))[1:-1] if laenge > 0.4 else np.array([laenge / 2])
    h_liste = by + np.array([0.3, 0.5, 0.8]) * gh
    lo = [o for o in oeffnungen if o.get("wand") == wi]
    proben = []
    for s in s_liste:
        p2 = a + u * s
        for y in h_liste:
            frei = False
            for o in lo:
                r = float((np.asarray(o["mitte"], float) - a) @ u)
                y0 = by + o.get("bruestung", 0.0)
                if abs(s - r) <= o["breite"] / 2 + 0.05 and y0 - 0.05 <= y <= y0 + o["hoehe"] + 0.05:
                    frei = True
            if not frei:
                proben.append([p2[0], y, p2[1]])
    if not proben:
        return {"wand": wi, "ok": None, "anteil": None, "dicke_gemessen": None, "text": "keine Probe möglich"}
    P = np.asarray(proben, float)
    tol = 0.1
    weite = w["dicke"] / 2 + tol
    tris = netz.tris
    d = np.broadcast_to(A[2], P.shape).copy()
    t1 = strahlen(P - weite * A[2], d, tris, 2 * weite)
    t2 = strahlen(P + weite * A[2], -d, tris, 2 * weite)
    treffer = np.isfinite(t1) & np.isfinite(t2)
    anteil = float(treffer.mean())
    dicke = float(np.median(2 * weite - t1[treffer] - t2[treffer])) if treffer.any() else None
    ok = anteil >= WAND_ANTEIL
    text = f"{round(anteil * 100)} % der Proben auf Geometrie"
    if dicke is not None:
        text += f", Dicke gemessen ≈ {dicke:.2f} m (angegeben {w['dicke']:.2f} m)"
        if ok and abs(dicke - w["dicke"]) > max(0.05, 0.5 * w["dicke"]):
            ok = None
            text += " – weicht deutlich ab"
    return {"wand": wi, "ok": ok, "anteil": round(anteil, 3),
            "dicke_gemessen": round(dicke, 3) if dicke is not None else None, "text": text}


def _raum_pruefen(netz: Netz, g: dict, ra: dict) -> dict:
    poly = np.asarray(ra["polygon"], float)
    by = float(g["boden_y"])
    soll = float(ra.get("lichte_hoehe", g["hoehe"]))
    mitte = raum_mitte(poly)
    erg = {"name": ra.get("name"), "begehbar": ra.get("begehbar", True), "mitte": [round(x, 3) for x in mitte],
           "lichte_hoehe_soll": soll}
    if not ra.get("begehbar", True):
        erg.update({"ok": True, "text": "nicht begehbar – nicht geprüft"})
        return erg
    flaeche = abs(_flaeche(poly))
    schritt = max(0.25, math.sqrt(flaeche / 150.0))
    pk = _raster(poly, schritt, 0.15)
    pk = np.vstack([np.asarray(mitte)[None], pk]) if len(pk) else np.asarray(mitte)[None]
    tris = netz.tris
    hoch = np.tile([0.0, 1.0, 0.0], (len(pk), 1))
    # Boden: kurzer Strahl von knapp über boden_y nach unten
    oben = np.column_stack([pk[:, 0], np.full(len(pk), by + TOL_BODEN), pk[:, 1]])
    tb = strahlen(oben, -hoch, tris, 2 * TOL_BODEN)
    boden = np.isfinite(tb)
    # Lichte Höhe: vom Boden (knapp darüber) nach oben bis zur ersten Fläche
    start = np.column_stack([pk[:, 0], np.full(len(pk), by + TOL_BODEN), pk[:, 1]])
    th = strahlen(start, hoch, tris, soll + 1.0) + TOL_BODEN
    licht = np.minimum(th, soll + 1.0)
    voll = th >= soll - TOL_HOEHE
    # Mitte: Person (Kasten) frei?
    ph = min(PERSON[1], soll - 0.05)
    kmitte = [mitte[0], by + 0.1 + (ph - 0.1) / 2, mitte[1]]
    hit = kasten_treffer(tris, kmitte, [PERSON[0] / 2, (ph - 0.1) / 2, PERSON[0] / 2])
    im_weg = sorted({netz.name(int(i)) for i in netz.knoten[hit]})
    a_boden, a_voll = float(boden.mean()), float(voll.mean())
    ok = a_boden >= RAUM_ANTEIL and a_voll >= HOEHE_ANTEIL and not len(hit) and bool(boden[0])
    teile = [f"Boden an {round(a_boden * 100)} % der {len(pk)} Proben",
             f"lichte Höhe ≥ {soll:.2f} m an {round(a_voll * 100)} % (Mitte {min(float(licht[0]), soll + 1):.2f} m)"]
    if len(hit):
        teile.append(f"Hindernis in der Mitte: {', '.join(im_weg[:4])}")
    if not boden[0]:
        teile.append("kein Boden in der Mitte")
    erg.update({"ok": ok, "proben": int(len(pk)), "boden_anteil": round(a_boden, 3), "hoehe_anteil": round(a_voll, 3),
                "lichte_hoehe_mitte": round(float(licht[0]), 3), "hindernis": im_weg, "text": "; ".join(teile)})
    return erg


def _treppe_pruefen(netz: Netz, boeden: list[float], t: dict) -> dict:
    out = {"von": t["von"], "nach": t["nach"], "breite": t["breite"]}
    teile, ok = [], True
    for ende in ("von", "nach"):
        x, y, z = t[ende]
        if _geschoss_bei(boeden, y) is None:
            teile.append(f"{ende} (y {y:.2f}) auf keinem Geschossboden")
            ok = False
            continue
        ring = np.array([[0, 0], [0.15, 0], [-0.15, 0], [0, 0.15], [0, -0.15]], float)
        P = np.column_stack([x + ring[:, 0], np.full(5, y + TOL_BODEN), z + ring[:, 1]])
        tb = strahlen(P, np.tile([0.0, -1.0, 0.0], (5, 1)), netz.tris, 2 * TOL_BODEN)
        if not np.isfinite(tb).any():
            teile.append(f"{ende}: kein Boden bei y {y:.2f}")
            ok = False
    out.update({"ok": ok, "text": "beide Enden auf Geschossböden" if ok else "; ".join(teile)})
    return out


def _dach_pruefen(netz: Netz, dach: dict) -> dict:
    name = dach.get("knoten", "Roof")
    k = netz.suche(name)
    if k is None:
        return {"knoten": name, "ok": False, "text": f"Dachknoten „{name}“ fehlt"}
    i, versteckt = k, False
    while True:
        if glb_info.ausgeblendet(netz.nodes[i]):
            versteckt = True
        if i not in netz.eltern:
            break
        i = netz.eltern[i]
    if versteckt:
        return {"knoten": name, "ok": False, "text": f"Dachknoten „{name}“ ist ausgeblendet"}
    n = int(np.isin(netz.knoten, list(netz.unterbaum(k))).sum())
    if not n:
        return {"knoten": name, "ok": False, "text": f"Dachknoten „{name}“ hat keine sichtbare Geometrie"}
    return {"knoten": name, "ok": True, "dreiecke": n, "text": f"„{name}“ sichtbar, {n} Dreiecke"}


def _ampel(werte) -> bool | None:
    werte = list(werte)
    if any(v is False for v in werte):
        return False
    if any(v is None for v in werte):
        return None
    return True


def pruefen(glb_pfad, grundriss, rand: float = RAND, mindest: tuple[float, float] | None = MINDEST_DURCHGANG) -> dict:
    """Grundriss gegen das GLB prüfen.

    Rückgabe {ok, punkte: [{punkt, ok, text}] (für die Prüfliste), schema: {ok, fehler, hinweise},
    geschosse: [{name, oeffnungen: [..], waende: [..], raeume: [..], treppen: [..]}], dach: {..}}.
    ok: True = alles gut, None = nur Hinweise, False = mindestens ein Fehler."""
    daten = lesen(grundriss)
    schema = schema_pruefen(daten)
    punkte = [_p("Grundriss: Format", schema["ok"],
                 "Format 1 in Ordnung" if schema["ok"] is True
                 else "; ".join((schema["fehler"] + schema["hinweise"])[:6]))]
    erg = {"schema": schema, "geschosse": [], "dach": None}
    if schema["ok"] is False:
        erg.update({"ok": False, "punkte": punkte})
        return erg
    netz = Netz(glb_pfad)
    if not len(netz.tris):
        punkte.append(_p("Grundriss: Geometrie", False, "keine sichtbaren Dreiecke im GLB"))
        erg.update({"ok": False, "punkte": punkte})
        return erg
    boeden = [float(g["boden_y"]) for g in daten["geschosse"]]
    alle_o, alle_w, alle_r, alle_t, knoten_o = [], [], [], [], []
    for g in daten["geschosse"]:
        oe = g.get("oeffnungen") or []
        eg = {"name": g["name"], "boden_y": g["boden_y"],
              "oeffnungen": [_oeffnung_pruefen(netz, g, o, g["waende"][o["wand"]], rand) for o in oe],
              "waende": [_wand_pruefen(netz, g, wi, w, oe) for wi, w in enumerate(g["waende"])],
              "raeume": [_raum_pruefen(netz, g, r) for r in g.get("raeume") or []],
              "treppen": [_treppe_pruefen(netz, boeden, t) for t in g.get("treppen") or []]}
        for o in eg["oeffnungen"]:
            o["geschoss"] = g["name"]
            if mindest and o["art"] in ("tuer", "tor", "durchgang") and \
                    (o["breite"] < mindest[0] - 1e-6 or o["hoehe"] < mindest[1] - 1e-6):
                o["hinweis"] = f"unter {mindest[0]:.1f} × {mindest[1]:.1f} m (Ego)"
            if "knoten" in o:
                knoten_o.append(o)
        alle_o += eg["oeffnungen"]
        alle_w += [dict(w, geschoss=g["name"]) for w in eg["waende"]]
        alle_r += [dict(r, geschoss=g["name"]) for r in eg["raeume"]]
        alle_t += [dict(t, geschoss=g["name"]) for t in eg["treppen"]]
        erg["geschosse"].append(eg)

    def bez(o):
        return f"{o['geschoss']}/{o['art']} an Wand {o['wand']}"

    if alle_o:
        schlecht = [o for o in alle_o if not o["ok"]]
        klein = [o for o in alle_o if o.get("hinweis")]
        ok = False if schlecht else (None if klein else True)
        if schlecht:
            txt = "nicht frei: " + "; ".join(f"{bez(o)} ({o['text']})" for o in schlecht[:4])
        else:
            txt = f"alle {len(alle_o)} Öffnungen frei"
            gm = [o for o in alle_o if (o.get("gemessen") or {}).get("breite")]
            if gm:
                txt += " (gemessen " + ", ".join(f"{o['art']} {o['gemessen']['breite']:.2f} × "
                                                  f"{o['gemessen']['hoehe'] or 0:.2f} m" for o in gm[:4]) + ")"
        if klein:
            txt += "; " + "; ".join(f"{bez(o)} {o['hinweis']}" for o in klein[:3])
        punkte.append(_p("Grundriss: Öffnungen frei", ok, txt))
    else:
        punkte.append(_p("Grundriss: Öffnungen frei", None, "keine Öffnungen angegeben"))
    if knoten_o:
        schlecht = [o for o in knoten_o if not o["knoten"]["ok"]]
        punkte.append(_p("Grundriss: bewegliche Öffnungen", not schlecht,
                         "; ".join(f"{o['knoten']['pfad']}: {o['knoten']['text']}" for o in (schlecht or knoten_o)[:4])))
    schlecht = [w for w in alle_w if w["ok"] is not True]
    punkte.append(_p("Grundriss: Wände auf Geometrie", _ampel(w["ok"] for w in alle_w),
                     f"alle {len(alle_w)} Wände getroffen" if not schlecht else
                     "; ".join(f"{w['geschoss']}/Wand {w['wand']}: {w['text']}" for w in schlecht[:4])))
    if alle_r:
        schlecht = [r for r in alle_r if not r["ok"]]
        punkte.append(_p("Grundriss: Räume begehbar", not schlecht,
                         "begehbar: " + ", ".join(f"{r['geschoss']}/{r['name']}" for r in alle_r[:6]) if not schlecht else
                         "; ".join(f"{r['geschoss']}/{r['name']}: {r['text']}" for r in schlecht[:3])))
    if alle_t:
        schlecht = [t for t in alle_t if not t["ok"]]
        punkte.append(_p("Grundriss: Treppen", not schlecht,
                         f"alle Treppenenden auf Geschossböden ({len(alle_t)} Treppen)" if not schlecht else
                         "; ".join(f"{t['geschoss']}: {t['text']}" for t in schlecht[:3])))
    erg["dach"] = _dach_pruefen(netz, daten["dach"])
    punkte.append(_p("Grundriss: Dach", erg["dach"]["ok"], erg["dach"]["text"]))
    erg.update({"ok": _ampel(p["ok"] for p in punkte), "punkte": punkte})
    return erg


_CACHE: dict = {}


def _pruefen_version(vd: Path) -> dict:
    """``pruefen`` für die Beilage einer Version, zwischengespeichert je (GLB, Beilage, Änderungszeit)."""
    gp, mp = vd / "beilagen" / DATEI, vd / "modell.glb"
    sg, sm = gp.stat(), mp.stat()
    schluessel = (str(vd.resolve()), sg.st_mtime_ns, sg.st_size, sm.st_mtime_ns, sm.st_size)
    if schluessel not in _CACHE:
        if len(_CACHE) > 16:
            _CACHE.clear()
        _CACHE[schluessel] = pruefen(mp, gp)
    return _CACHE[schluessel]


def overlay_der_version(version_dir) -> dict | None:
    """Overlay für den Prüfstand: ``{linien: overlay_linien(…), ok, fehler: Zahl roter Linienzüge}`` aus
    ``beilagen/grundriss.json`` der Version, Fehler der Prüfung rot. None, wenn die Version keine Beilage hat."""
    vd = Path(version_dir)
    gp = vd / "beilagen" / DATEI
    if not gp.is_file():
        return None
    daten = lesen(gp)
    erg = _pruefen_version(vd) if (vd / "modell.glb").is_file() else None
    linien = overlay_linien(daten, erg if erg and erg.get("geschosse") else None)
    return {"linien": linien, "ok": (erg or {}).get("ok"), "fehler": sum(1 for x in linien if x.get("ok") is False)}


def pruefpunkte(version_dir) -> list[dict]:
    """Einträge für ``versionen.pruefliste`` – leer, wenn die Version keine ``beilagen/grundriss.json`` hat.
    Ergebnis wird je (GLB, Beilage, Änderungszeit) zwischengespeichert, weil die Prüfliste oft neu gezeichnet wird."""
    vd = Path(version_dir)
    gp, mp = vd / "beilagen" / DATEI, vd / "modell.glb"
    if not gp.is_file():
        return []
    if not mp.is_file():
        return [_p("Grundriss", False, "beilagen/grundriss.json vorhanden, aber modell.glb fehlt")]
    try:
        return [dict(p) for p in _pruefen_version(vd)["punkte"]]
    except json.JSONDecodeError as e:
        return [_p("Grundriss: Format", False, f"beilagen/grundriss.json ist kein gültiges JSON: {e}")]
    except Exception as e:  # noqa: BLE001
        return [_p("Grundriss", False, f"Grundriss nicht prüfbar: {e}")]


def schreiben(version_dir, grundriss: dict) -> Path:
    """``beilagen/grundriss.json`` schreiben (nur wenn das Schema stimmt; die Lieferung nimmt beilagen/ mit)."""
    s = schema_pruefen(grundriss)
    if s["ok"] is False:
        raise ValueError("Grundriss fehlerhaft: " + "; ".join(s["fehler"][:6]))
    ziel = Path(version_dir) / "beilagen" / DATEI
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(json.dumps(grundriss, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ziel


# ---------------------------------------------------------------------------------------------------------------------
# Erzeugen (Schnittstelle für den Gebäude-Baukasten)

def _schnitt(p1, d1, p2, d2):
    m = np.array([d1, -d2]).T
    if abs(np.linalg.det(m)) < 1e-9:
        return None
    t = np.linalg.solve(m, np.asarray(p2) - np.asarray(p1))
    return np.asarray(p1) + t[0] * np.asarray(d1)


def innenumriss(waende: list[dict]) -> list[list[float]] | None:
    """Lichter Umriss eines geschlossenen Wandzugs (jede Wand endet, wo die nächste beginnt): Achsen um die halbe
    Dicke nach innen versetzt und an den Ecken geschnitten. None, wenn die Wände keinen geschlossenen Zug bilden."""
    if len(waende) < 3:
        return None
    for i, w in enumerate(waende):
        if not np.allclose(w["nach"], waende[(i + 1) % len(waende)]["von"], atol=1e-4):
            return None
    achse = np.asarray([w["von"] for w in waende], float)
    innen_links = _flaeche(achse) > 0           # gegen den Uhrzeigersinn (in x/z) → innen links der Richtung
    linien = []
    for w in waende:
        a, u, n, _ = _wand_rahmen(w)
        nn = n if innen_links else -n
        linien.append((a + nn * w["dicke"] / 2, u))
    pkte = []
    for i in range(len(linien)):
        s = _schnitt(*linien[i - 1], *linien[i])
        if s is None:
            s = linien[i][0]
        pkte.append([round(float(s[0]), 4), round(float(s[1]), 4)])
    return pkte


def geschoss_aus_waenden(waende, oeffnungen=(), raeume=None, *, name: str = "EG", boden_y: float = 0.0,
                         hoehe: float = 2.6, treppen=None) -> dict:
    """Ein Geschoss aus Bausteindaten.

    waende: [{von: [x, z], nach: [x, z], dicke, name?}] (Bausteinmaße, Achse = Wandmitte).
    oeffnungen: [{art, wand: Index oder Wandname, abstand: Meter ab ``von`` bis zur Öffnungsmitte (oder mitte: [x, z]),
    breite, hoehe, bruestung?, knoten?}].
    raeume: [{name, polygon, begehbar?}] oder None = ein Raum „Raum_1“ aus dem lichten Umriss, wenn die Wände einen
    geschlossenen Zug bilden (sonst keine Räume)."""
    ws = []
    namen = {}
    for i, w in enumerate(waende):
        ws.append({"von": [float(w["von"][0]), float(w["von"][1])], "nach": [float(w["nach"][0]), float(w["nach"][1])],
                   "dicke": float(w["dicke"])})
        if w.get("name"):
            namen[w["name"]] = i
    os_ = []
    for o in oeffnungen:
        wi = namen[o["wand"]] if isinstance(o["wand"], str) else int(o["wand"])
        if "mitte" in o:
            m = [float(o["mitte"][0]), float(o["mitte"][1])]
        else:
            a, u, _, _ = _wand_rahmen(ws[wi])
            m = (a + u * float(o["abstand"])).round(4).tolist()
        e = {"art": o["art"], "wand": wi, "mitte": m, "breite": float(o["breite"]), "hoehe": float(o["hoehe"]),
             "bruestung": float(o.get("bruestung", 0.0))}
        if o.get("knoten"):
            e["knoten"] = o["knoten"]
        os_.append(e)
    if raeume is None:
        um = innenumriss(ws)
        raeume = [{"name": "Raum_1", "polygon": um, "begehbar": True}] if um else []
    g = {"name": name, "boden_y": float(boden_y), "hoehe": float(hoehe), "waende": ws, "oeffnungen": os_,
         "raeume": [dict(r, begehbar=r.get("begehbar", True)) for r in raeume]}
    if treppen:
        g["treppen"] = [{"von": list(map(float, t["von"])), "nach": list(map(float, t["nach"])),
                         "breite": float(t["breite"])} for t in treppen]
    return g


def grundriss_aus_waenden(waende, oeffnungen=(), raeume=None, *, boden_y: float = 0.0, hoehe: float = 2.6,
                          name: str = "EG", dach_knoten: str = "Roof", geschosse: list[dict] | None = None) -> dict:
    """Vollständige Beilage (Format 1). Einfach: ein Geschoss aus ``waende``/``oeffnungen``/``raeume``
    (siehe geschoss_aus_waenden). Mehrere Geschosse: ``geschosse`` = Liste fertiger Geschosse
    (geschoss_aus_waenden(...)); dann werden ``waende`` usw. ignoriert."""
    gs = geschosse if geschosse is not None else [geschoss_aus_waenden(waende, oeffnungen, raeume, name=name,
                                                                        boden_y=boden_y, hoehe=hoehe)]
    return {"format": FORMAT, "geschosse": gs, "dach": {"knoten": dach_knoten, "ausblendbar": False}}


# ---------------------------------------------------------------------------------------------------------------------
# Anzeige: Linien fürs 3D-Overlay und Draufsicht als PNG

def _ok_index(ergebnis: dict | None) -> dict:
    """(geschoss, art, index) → ok aus einem pruefen()-Ergebnis."""
    out = {}
    for gi, g in enumerate((ergebnis or {}).get("geschosse", [])):
        for k in ("oeffnungen", "waende", "raeume", "treppen"):
            for i, e in enumerate(g.get(k, [])):
                out[(gi, k, i)] = e.get("ok")
    return out


def overlay_linien(grundriss, ergebnis: dict | None = None) -> list[dict]:
    """Linienzüge in Modellkoordinaten (Meter, Y oben) für ein Overlay in der 3D-Ansicht.

    Je Eintrag: {art: wand|oeffnung|raum|treppe, geschoss: Name, index, name, farbe: "#rrggbb",
    punkte: [[x, y, z], …], geschlossen: bool, ok: True|False|None}.
    * wand: Grundfläche der Wand (Rechteck aus Achse und Dicke) 2 cm über dem Geschossboden,
    * oeffnung: Lichtmaß als senkrechtes Rechteck auf der Wandachse (Farbe je Art, rot bei ok False),
    * raum: Polygon 2 cm über dem Boden, * treppe: Rechteck von ``von`` nach ``nach`` in Treppenbreite (schräg).
    ``ergebnis`` (aus pruefen) färbt Fehlerhaftes rot."""
    daten = lesen(grundriss)
    oks = _ok_index(ergebnis)
    out = []
    for gi, g in enumerate(daten.get("geschosse", [])):
        by = float(g["boden_y"]) + 0.02
        gn = g.get("name", str(gi))
        for i, w in enumerate(g.get("waende", [])):
            a, u, n, L = _wand_rahmen(w)
            h = n * w["dicke"] / 2
            ecken = [a + h, a + u * L + h, a + u * L - h, a - h]
            ok = oks.get((gi, "waende", i))
            out.append({"art": "wand", "geschoss": gn, "index": i, "name": f"Wand {i}",
                        "farbe": FARBEN["fehler"] if ok is False else FARBEN["wand"],
                        "punkte": [[round(float(p[0]), 4), by, round(float(p[1]), 4)] for p in ecken],
                        "geschlossen": True, "ok": ok})
        for i, o in enumerate(g.get("oeffnungen", [])):
            w = g["waende"][o["wand"]]
            _, u, _, _ = _wand_rahmen(w)
            m = np.asarray(o["mitte"], float)
            y0 = float(g["boden_y"]) + float(o.get("bruestung", 0.0))
            y1 = y0 + float(o["hoehe"])
            l, r = m - u * o["breite"] / 2, m + u * o["breite"] / 2
            ok = oks.get((gi, "oeffnungen", i))
            out.append({"art": "oeffnung", "geschoss": gn, "index": i, "name": o["art"],
                        "farbe": FARBEN["fehler"] if ok is False else FARBEN[o["art"]],
                        "punkte": [[round(float(p[0]), 4), round(y, 4), round(float(p[1]), 4)]
                                   for p, y in ((l, y0), (r, y0), (r, y1), (l, y1))],
                        "geschlossen": True, "ok": ok})
        for i, ra in enumerate(g.get("raeume", [])):
            ok = oks.get((gi, "raeume", i))
            out.append({"art": "raum", "geschoss": gn, "index": i, "name": ra.get("name", f"Raum {i}"),
                        "farbe": FARBEN["fehler"] if ok is False else "#6f8fb3",
                        "punkte": [[float(p[0]), by, float(p[1])] for p in ra["polygon"]],
                        "geschlossen": True, "ok": ok})
        for i, t in enumerate(g.get("treppen") or []):
            v, n_ = np.asarray(t["von"], float), np.asarray(t["nach"], float)
            d = np.array([n_[0] - v[0], n_[2] - v[2]])
            q = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-12) * t["breite"] / 2
            q3 = np.array([q[0], 0.0, q[1]])
            ok = oks.get((gi, "treppen", i))
            out.append({"art": "treppe", "geschoss": gn, "index": i, "name": f"Treppe {i}",
                        "farbe": FARBEN["fehler"] if ok is False else FARBEN["treppe"],
                        "punkte": [np.round(p, 4).tolist() for p in (v + q3, n_ + q3, n_ - q3, v - q3)],
                        "geschlossen": True, "ok": ok})
    return out


def draufsicht(grundriss, ergebnis: dict | None = None, ziel=None, px_pro_m: float = 60.0):
    """Draufsicht als PNG (je Geschoss ein Feld nebeneinander): Räume flächig mit Namen, Wände dunkel in echter
    Dicke, Öffnungen farbig (Tür orange, Tor violett, Fenster blau, Durchgang grün, rot = Prüfung fehlgeschlagen),
    Treppen als Pfeil. Blick von oben: +X nach rechts, +Z nach unten. Rückgabe PNG-Bytes; mit ``ziel`` auch gespeichert."""
    from PIL import Image, ImageDraw, ImageFont
    daten = lesen(grundriss)
    oks = _ok_index(ergebnis)
    gs = daten.get("geschosse", [])
    pkte = [p for g in gs for w in g.get("waende", []) for p in (w["von"], w["nach"])]
    pkte += [p for g in gs for r in g.get("raeume", []) for p in r.get("polygon", [])]
    pkte += [[t[e][0], t[e][2]] for g in gs for t in g.get("treppen") or [] for e in ("von", "nach")]
    if not pkte:
        pkte = [[0, 0], [1, 1]]
    P = np.asarray(pkte, float)
    lo, hi = P.min(0) - 0.8, P.max(0) + 0.8
    s = float(px_pro_m)
    fb, fh = int((hi[0] - lo[0]) * s), int((hi[1] - lo[1]) * s)
    kopf = 28
    bild = Image.new("RGB", (max(1, len(gs)) * (fb + 10) + 10, fh + kopf + 26), "white")
    dr = ImageDraw.Draw(bild)
    try:                                                # DejaVu kann Umlaute und Pfeile
        schrift = ImageFont.truetype("DejaVuSans.ttf", 14)
        klein = ImageFont.truetype("DejaVuSans.ttf", 11)
        ascii_ = False
    except OSError:
        schrift = klein = ImageFont.load_default()
        ascii_ = True

    def tx(t: str) -> str:
        if not ascii_:
            return t
        for a, b in (("ö", "oe"), ("ä", "ae"), ("ü", "ue"), ("ß", "ss"), ("→", ">"), ("↓", "v")):
            t = t.replace(a, b)
        return t.encode("ascii", "replace").decode()

    for gi, g in enumerate(gs):
        ox = 10 + gi * (fb + 10)

        def px(x, z):
            return (ox + (x - lo[0]) * s, kopf + (z - lo[1]) * s)

        dr.rectangle([ox, kopf, ox + fb, kopf + fh], outline="#c8ccd2")
        dr.text((ox + 4, 6), tx(f"{g.get('name', gi)}  (boden_y {g['boden_y']:.2f} m, Höhe {g['hoehe']:.2f} m)"),
                fill=FARBEN["text"], font=schrift)
        for i, ra in enumerate(g.get("raeume", [])):
            ok = oks.get((gi, "raeume", i))
            fuell = "#f6d5d7" if ok is False else (FARBEN["raum"] if ra.get("begehbar", True) else "#e4e4e4")
            dr.polygon([px(*p) for p in ra["polygon"]], fill=fuell, outline="#8aa0b8")
        for i, w in enumerate(g.get("waende", [])):
            a, u, n, L = _wand_rahmen(w)
            h = n * w["dicke"] / 2
            ok = oks.get((gi, "waende", i))
            dr.polygon([px(*p) for p in (a + h, a + u * L + h, a + u * L - h, a - h)],
                       fill=FARBEN["fehler"] if ok is False else FARBEN["wand"])
            mt = a + u * L / 2
            dr.text(px(*(mt + n * (w["dicke"] / 2 + 0.25))), str(i), fill="#7a808a", font=klein, anchor="mm")
        for i, o in enumerate(g.get("oeffnungen", [])):
            w = g["waende"][o["wand"]]
            _, u, n, _ = _wand_rahmen(w)
            m = np.asarray(o["mitte"], float)
            h = n * (w["dicke"] / 2 + 0.04)
            l, r = m - u * o["breite"] / 2, m + u * o["breite"] / 2
            ok = oks.get((gi, "oeffnungen", i))
            farbe = FARBEN["fehler"] if ok is False else FARBEN[o["art"]]
            dr.polygon([px(*p) for p in (l + h, r + h, r - h, l - h)], fill="white")
            dr.polygon([px(*p) for p in (l + h, r + h, r - h, l - h)], outline=farbe, width=3)
            if o["art"] in ("tuer", "tor"):                       # Schwenkbogen andeuten
                dr.line([px(*l), px(*(l + n * o["breite"] * 0.8))], fill=farbe, width=2)
            elif o["art"] == "fenster":
                dr.line([px(*l), px(*r)], fill=farbe, width=2)
        for i, ra in enumerate(g.get("raeume", [])):
            c = raum_mitte(ra["polygon"])
            dr.text(px(*c), tx(ra.get("name", "")), fill=FARBEN["text"], font=schrift, anchor="mm")
        for i, t in enumerate(g.get("treppen") or []):
            ok = oks.get((gi, "treppen", i))
            farbe = FARBEN["fehler"] if ok is False else FARBEN["treppe"]
            a, b = np.array([t["von"][0], t["von"][2]]), np.array([t["nach"][0], t["nach"][2]])
            d = b - a
            q = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-12)
            hb = q * t["breite"] / 2
            dr.polygon([px(*p) for p in (a + hb, b + hb, b - hb, a - hb)], outline=farbe, width=2)
            for k in range(1, 8):
                m = a + d * k / 8
                dr.line([px(*(m + hb)), px(*(m - hb))], fill=farbe, width=1)
            spitze = b - d / max(np.linalg.norm(d), 1e-12) * 0.3
            dr.line([px(*a), px(*b)], fill=farbe, width=2)
            dr.polygon([px(*b), px(*(spitze + q * 0.15)), px(*(spitze - q * 0.15))], fill=farbe)
        # Maßstab 1 m und Achsen
        y = kopf + fh + 8
        dr.line([(ox + 6, y + 6), (ox + 6 + s, y + 6)], fill=FARBEN["text"], width=2)
        dr.text((ox + 12 + s, y), tx("1 m   +X →   +Z ↓"), fill=FARBEN["text"], font=klein)
    leg_x = bild.width - 10
    for art in reversed(ARTEN):
        breite = dr.textlength(art, font=klein) + 22
        leg_x -= breite
        dr.rectangle([leg_x, bild.height - 18, leg_x + 12, bild.height - 8], fill=FARBEN[art])
        dr.text((leg_x + 15, bild.height - 20), art, fill=FARBEN["text"], font=klein)
    puffer = io.BytesIO()
    bild.save(puffer, "PNG")
    roh = puffer.getvalue()
    if ziel:
        Path(ziel).parent.mkdir(parents=True, exist_ok=True)
        Path(ziel).write_bytes(roh)
    return roh


__all__ = ["FORMAT", "ARTEN", "DATEI", "lesen", "schema_pruefen", "pruefen", "pruefpunkte", "schreiben",
           "Netz", "strahlen", "kasten_treffer", "raum_mitte", "innenumriss", "geschoss_aus_waenden",
           "grundriss_aus_waenden", "overlay_linien", "draufsicht"]
