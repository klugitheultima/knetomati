"""Prüfbilder für die Abnahme: Ego-Bilder aus 1,7 m, Rückseiten-Probe, Schwebe-/Verbindungsprobe, Kontaktbogen.

Aufruf aus Python (App-Python, ruft Blender selbst auf)::

    import pruefbilder
    b = pruefbilder.pruefbilder("modell.glb", "ziel_ordner", name="haus")   # -> Bericht (dict), PNGs, JSON

Kommandozeile: ``python pruefbilder.py <glb> <ziel_ordner> [--name N] [--grundriss datei] [--px 640] [--samples 24]
[--abstand 3] [--toleranz 0.01] [--ohne-rueckseiten] [--alle]``.

Was entsteht (``<name>_…`` in ``ziel_ordner``):
- **Ego außen** je Seite (vorn = −Z, rechts = +X, hinten = +Z, links = −X): Kamera in 1,7 m Augenhöhe über dem
  Boden, ``abstand`` (3 m) vor der Hüllfläche, Blick waagerecht bis leicht geneigt zur Seitenmitte, 24-mm-Objektiv.
- **Ego innen** je Raum aus ``beilagen/grundriss.json`` (oder ``grundriss=``): Kamera in der Raummitte, 1,7 m über
  ``boden_y`` des Geschosses, zwei Blicke (zur entferntesten Ecke und zurück), 16 mm, Lampe an der Kamera.
- **Übersicht** (Dreiviertel von vorn rechts oben).
- **Rückseiten-Probe**: dieselben Ego-Blicke, alle Flächen, die die Kamera von hinten sieht, leuchten magenta (im
  Spiel mit Backface-Culling wären sie unsichtbar = Loch). Der Anteil magentafarbener Pixel wird gemessen.
  Doppelseitige Materialien (glTF ``doubleSided``, z. B. Glas oder Blattkarten) werden auch im Spiel von hinten
  gezeichnet und sind von der Probe ausgenommen (Bericht: ``rueckseiten_ausgenommen``).
- **Schwebe- und Verbindungsprobe** (ohne Blender): das sichtbare Netz zerfällt in zusammenhängende Teile; Teile mit
  Kontakt (Abstand ≤ ``toleranz`` oder Durchdringung) bilden Gruppen. Jede Gruppe außer der größten wird gemeldet –
  als „schwebt“ (ohne Bodenkontakt) oder „getrennt“ (liegt am Boden, hat aber keinen Kontakt zum Rest).
  Dazu eine Ansicht (vorn/seitlich/oben) mit gemeldeten Teilen in Rot.
- **Kontaktbogen** ``<name>_kontaktbogen.png`` und Bericht ``<name>_pruefbilder.json``.

Sichtbar ist, was im Grundzustand sichtbar ist: ohne ``KHR_node_visibility = false``, ohne Knoten, die nach den
Kennzeichen-Regeln des Projekts verborgen sind, ohne Kollisionskörper (``--alle`` zeigt alles).
Rendern mit Cycles auf der CPU (keine GPU nötig).
"""
from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HIER = Path(__file__).resolve().parent
PROG = HIER.parents[1]
AUGEN = 1.7
SEITEN = {"vorn": (0.0, -1.0), "rechts": (1.0, 0.0), "hinten": (0.0, 1.0), "links": (-1.0, 0.0)}   # Richtung (x, z)
MAGENTA_GRENZE = 0.002          # Anteil magentafarbener Pixel, ab dem ein Blick als auffällig gilt


def _prog_pfad():
    if str(PROG) not in sys.path:
        sys.path.insert(0, str(PROG))


# ----------------------------------------------------------------------------------------------------------------------
# GLB lesen (ohne Blender)
# ----------------------------------------------------------------------------------------------------------------------
def _lesen(p):
    d = Path(p).read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n]), d[20 + n:]


def _schreiben(p, j, rest):
    s = json.dumps(j, separators=(",", ":"), ensure_ascii=False).encode()
    s += b" " * ((4 - len(s) % 4) % 4)
    Path(p).write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(s) + len(rest))
                        + struct.pack("<II", len(s), 0x4E4F534A) + s + rest)


def verborgene_knoten(glb_pfad, alle=False) -> set[int]:
    """Knoten, die im Grundzustand nicht zu sehen sind (samt Unterbaum)."""
    if alle:
        return set()
    _prog_pfad()
    from core.dienste import gelenke, kennzeichen
    from core.dienste import glb as glb_info
    j, _ = _lesen(glb_pfad)
    nodes = j.get("nodes", [])
    try:
        regeln = kennzeichen.regeln(str(glb_pfad))
    except Exception:  # noqa: BLE001
        regeln = []
    weg = set()

    def rein(i):
        st = [i]
        while st:
            k = st.pop()
            if k not in weg:
                weg.add(k)
                st.extend(nodes[k].get("children", []))
    for i, n in enumerate(nodes):
        if glb_info.ausgeblendet(n, regeln) or gelenke.ist_kollision(n.get("name", ""), n.get("extras")):
            rein(i)
    return weg


def sichtbares_netz(glb_pfad, alle=False, verborgen: set[int] | None = None) -> dict:
    """Sichtbare Dreiecke in Modellkoordinaten (Ruhepose): ``tris`` (T, 3, 3), ``knoten`` (T,), ``material`` (T,)
    Namen, ``pfade`` {Knotenindex: Pfad}, ``verborgen`` (Knotenindizes)."""
    _prog_pfad()
    from core.dienste import freilauf as fl
    from core.dienste import glb as glb_info
    from core.dienste import glb_geometrie as gg
    j, bin_ = gg._chunks(Path(glb_pfad))
    nodes = j.get("nodes", [])
    weg = verborgene_knoten(glb_pfad, alle) if verborgen is None else set(verborgen)
    eltern = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    mats = [m.get("name") or f"mat{i}" for i, m in enumerate(j.get("materials", []))]
    tris, knoten, material = [], [], []

    def gehe(i, m, tiefe=0):
        if tiefe > 64 or i >= len(nodes) or i in weg:
            return
        n = nodes[i]
        m = m @ np.array(glb_info._matrix(n), float).reshape(4, 4).T
        if "mesh" in n:
            for prim in j["meshes"][n["mesh"]].get("primitives", []):
                if prim.get("mode", 4) != 4:
                    continue
                pos = gg._accessor(j, bin_, prim["attributes"]["POSITION"]).astype(np.float64)
                pos = pos @ m[:3, :3].T + m[:3, 3]
                idx = (gg._accessor(j, bin_, prim["indices"]).reshape(-1).astype(np.int64)
                       if "indices" in prim else np.arange(len(pos)))
                idx = idx[: len(idx) // 3 * 3].reshape(-1, 3)
                tris.append(pos[idx])
                knoten.append(np.full(len(idx), i, np.int64))
                mi = prim.get("material")
                material.extend([mats[mi] if mi is not None and mi < len(mats) else ""] * len(idx))
        for k in n.get("children", []):
            gehe(k, m, tiefe + 1)

    szenen = j.get("scenes", [])
    wurzeln = szenen[j.get("scene", 0)].get("nodes", []) if szenen else []
    if not wurzeln:
        wurzeln = [i for i in range(len(nodes)) if i not in eltern]
    for w in wurzeln:
        gehe(w, np.eye(4))
    return {"tris": np.concatenate(tris) if tris else np.zeros((0, 3, 3)),
            "knoten": np.concatenate(knoten) if knoten else np.zeros(0, np.int64),
            "material": np.array(material, dtype=object), "pfade": {i: k for k, i in fl._pfade(j).items()},
            "verborgen": weg}


def doppelseitige_materialien(glb_pfad) -> list[str]:
    """Namen der Materialien mit ``doubleSided: true`` (im Spiel ohne Backface-Culling, z. B. Glas, Blattkarten)."""
    j, _ = _lesen(glb_pfad)
    return sorted({m.get("name") or f"Material_{i}" for i, m in enumerate(j.get("materials", []))
                   if m.get("doubleSided") is True})


def pose_zustand(pose) -> dict:
    """Pose für die Prüfbilder als Zustand für ``zustaende.posiertes_glb``: Clipname (Stellung am Clipende),
    {"clip": Name, "zeit": s | "stelle": anfang|mitte|ende} oder {"gelenke": {Gelenk: Wert}}. Andere Zustandsarten
    (Sichtbarkeit, Schaden) ändern den Knotenbaum und gehen hier nicht – dafür die Zustandsdatei selbst prüfen."""
    if isinstance(pose, str):
        return {"art": "clip", "clip": pose, "stelle": "ende"}
    if isinstance(pose, dict):
        z = dict(pose)
        if z.get("art") is None:
            z["art"] = "gelenke" if "gelenke" in z else "clip"
        if z["art"] == "clip" and z.get("clip"):
            if z.get("zeit") is None and z.get("stelle") is None:
                z["stelle"] = "ende"
            return z
        if z["art"] == "gelenke" and isinstance(z.get("gelenke"), dict):
            return z
    raise ValueError("pose: Clipname, {clip, zeit|stelle} oder {gelenke: {…}} erwartet")


def sichtbare_kopie(glb_pfad, ziel, alle=False, verborgen: set[int] | None = None) -> Path:
    """GLB-Kopie, in der verborgene Knoten (samt Unterbaum) kein Netz mehr haben (für den Blender-Import). Animationen
    fallen weg: Blenders glTF-Import stellt sonst das Modell in die Pose des ersten Clips (z. B. Signal auf Fahrt)."""
    j, rest = _lesen(glb_pfad)
    j.pop("animations", None)
    for i in (verborgene_knoten(glb_pfad, alle) if verborgen is None else verborgen):
        n = j["nodes"][i]
        n.pop("mesh", None)
        n.pop("skin", None)
    for n in j.get("nodes", []):
        (n.get("extensions") or {}).pop("KHR_node_visibility", None)
        if n.get("extensions") == {}:
            n.pop("extensions")
    _schreiben(ziel, j, rest)
    return Path(ziel)


# ----------------------------------------------------------------------------------------------------------------------
# Schwebe- und Verbindungsprobe
# ----------------------------------------------------------------------------------------------------------------------
def bauteile(tris, genau=1e-4):
    """Zusammenhängende Teile: Dreiecke mit gemeinsamem Eckpunkt (gleiche Lage auf ``genau``) gehören zusammen.
    Gibt die Teilnummer je Dreieck zurück (0..K-1)."""
    T = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    if len(T) == 0:
        return np.zeros(0, np.int64)
    q = np.round(T.reshape(-1, 3) / genau).astype(np.int64)
    _, vid = np.unique(q, axis=0, return_inverse=True)
    vid = vid.reshape(-1, 3)
    eltern = np.arange(vid.max() + 1)

    def finde(a):
        while eltern[a] != a:
            eltern[a] = eltern[eltern[a]]
            a = eltern[a]
        return a
    for a, b, c in vid:
        ra, rb, rc = finde(a), finde(b), finde(c)
        if rb != ra:
            eltern[rb] = ra
        rc = finde(rc)
        if rc != ra:
            eltern[rc] = ra
    wurzel = np.array([finde(v) for v in vid[:, 0]])
    _, teil = np.unique(wurzel, return_inverse=True)
    return teil.reshape(-1)


def punkt_dreieck_abstand(P, T, block=200000):
    """Kleinster Abstand je Punkt (N, 3) zu einer Dreiecksmenge (M, 3, 3) – (N,) (Ericson, geschlossene Form)."""
    P = np.asarray(P, dtype=np.float64).reshape(-1, 3)
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    out = np.full(len(P), np.inf)
    if len(P) == 0 or len(T) == 0:
        return out
    schritt = max(1, block // max(len(T), 1))
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    ab, ac = b - a, c - a
    for k in range(0, len(P), schritt):
        p = P[k:k + schritt][:, None, :]
        ap = p - a
        d1, d2 = (ab * ap).sum(-1), (ac * ap).sum(-1)
        bp = p - b
        d3, d4 = (ab * bp).sum(-1), (ac * bp).sum(-1)
        cp = p - c
        d5, d6 = (ab * cp).sum(-1), (ac * cp).sum(-1)
        va = d3 * d6 - d5 * d4
        vb = d5 * d2 - d1 * d6
        vc = d1 * d4 - d3 * d2
        den = np.where(np.abs(va + vb + vc) > 1e-30, va + vb + vc, 1e-30)
        v = vb / den
        w = vc / den
        q = a + ab * v[..., None] + ac * w[..., None]                          # innen
        # Kanten und Ecken
        t_ab = np.clip(d1 / np.where(np.abs(d1 - d3) > 1e-30, d1 - d3, 1e-30), 0, 1)
        t_ac = np.clip(d2 / np.where(np.abs(d2 - d6) > 1e-30, d2 - d6, 1e-30), 0, 1)
        nen_bc = (d4 - d3) + (d5 - d6)
        t_bc = np.clip((d4 - d3) / np.where(np.abs(nen_bc) > 1e-30, nen_bc, 1e-30), 0, 1)
        q_ab = a + ab * t_ab[..., None]
        q_ac = a + ac * t_ac[..., None]
        q_bc = b + (c - b) * t_bc[..., None]
        innen = (va >= 0) & (vb >= 0) & (vc >= 0)
        dist = np.where(innen, np.linalg.norm(p - q, axis=-1), np.inf)
        for qq in (q_ab, q_ac, q_bc):
            dist = np.minimum(dist, np.linalg.norm(p - qq, axis=-1))
        out[k:k + schritt] = dist.min(1)
    return out


def strecken_treffen(A, B, T, eps=1e-9):
    """True, wenn irgendeine Strecke A[i]→B[i] ein Dreieck aus T schneidet (Möller–Trumbore)."""
    A = np.asarray(A, dtype=np.float64).reshape(-1, 3)
    B = np.asarray(B, dtype=np.float64).reshape(-1, 3)
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    if len(A) == 0 or len(T) == 0:
        return False
    schritt = max(1, 200000 // len(T))
    e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    for k in range(0, len(A), schritt):
        o = A[k:k + schritt][:, None, :]
        d = (B[k:k + schritt] - A[k:k + schritt])[:, None, :]
        pv = np.cross(d, e2)
        det = (e1 * pv).sum(-1)
        ok = np.abs(det) > eps
        inv = 1.0 / np.where(ok, det, 1.0)
        tv = o - T[:, 0]
        u = (tv * pv).sum(-1) * inv
        qv = np.cross(tv, e1)
        v = (d * qv).sum(-1) * inv
        t = (e2 * qv).sum(-1) * inv
        if np.any(ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= 1)):
            return True
    return False


def _proben(T, schritt=0.05):
    """Probenpunkte eines Teils: Eckpunkte und Punkte entlang der Kanten (höchstens ``schritt`` m Abstand)."""
    ecken = np.unique(np.round(T.reshape(-1, 3), 6), axis=0)
    kanten = np.round(T[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2, 3), 6)
    # Endpunkte je Kante lexikografisch ordnen (Paare bleiben zusammen), dann doppelte Kanten entfernen
    a, b = kanten[:, 0], kanten[:, 1]
    d = b - a
    erste = np.argmax(d != 0, axis=1)
    tausch = (d[np.arange(len(d)), erste] < 0) & np.any(d != 0, axis=1)
    kanten = np.where(tausch[:, None, None], kanten[:, ::-1], kanten)
    kanten = np.unique(kanten.reshape(-1, 6), axis=0).reshape(-1, 2, 3)
    laenge = np.linalg.norm(kanten[:, 1] - kanten[:, 0], axis=1)
    n = np.clip(np.ceil(laenge / schritt).astype(int), 1, 200)
    pkte = [ecken]
    for m in np.unique(n[n > 1]):
        sel = kanten[n == m]
        t = (np.arange(1, m) / m)[None, :, None]
        pkte.append((sel[:, None, 0] + t * (sel[:, None, 1] - sel[:, None, 0])).reshape(-1, 3))
    return np.concatenate(pkte), kanten


def verbindungsprobe(glb_pfad=None, toleranz=0.01, boden_y=None, netz=None, alle=False, ignorieren=(),
                     max_abstand=0.5):
    """Schwebe- und Verbindungsprobe auf dem sichtbaren Netz.

    toleranz:   Abstand in m, bis zu dem zwei Teile als verbunden gelten (Standard 1 cm; Aufkleber liegen
                1,5 mm über der Fläche, Abziehbilder oft einige Millimeter).
    boden_y:    Bodenhöhe (Standard: Unterkante des Modells); Teile, die bis ``toleranz`` an den Boden reichen,
                haben Bodenkontakt.
    ignorieren: Knotennamen oder Pfade (fnmatch-Muster), deren Teile nicht gemeldet werden.
    Rückgabe: {ok, teile, gruppen, boden_y, toleranz, gemeldet: [{art: schwebt|getrennt, knoten, materialien,
    dreiecke, mitte, groesse, abstand_zum_rest, teile}], teil_je_dreieck, gruppe_je_teil, haupt}."""
    import fnmatch
    netz = netz or sichtbares_netz(glb_pfad, alle)
    T = netz["tris"]
    leer = {"ok": True, "teile": 0, "gruppen": 0, "gemeldet": [], "toleranz": toleranz, "boden_y": boden_y}
    if len(T) == 0:
        return leer
    teil = bauteile(T)
    K = int(teil.max()) + 1
    lo = np.array([T[teil == k].reshape(-1, 3).min(0) for k in range(K)])
    hi = np.array([T[teil == k].reshape(-1, 3).max(0) for k in range(K)])
    flaeche = np.zeros(K)
    np.add.at(flaeche, teil, 0.5 * np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1))
    by = float(T[..., 1].min()) if boden_y is None else float(boden_y)
    proben = {}

    def probe(k):
        if k not in proben:
            proben[k] = _proben(T[teil == k])
        return proben[k]

    # Kontaktgraph
    eltern = list(range(K))

    def finde(a):
        while eltern[a] != a:
            eltern[a] = eltern[eltern[a]]
            a = eltern[a]
        return a

    def abstand(a, b, grenze):
        """Kleinster Abstand zwischen Teil a und b (0 bei Durchdringung), höchstens bis ``grenze`` genau."""
        best = np.inf
        for x, y in ((a, b), (b, a)):
            pk, kanten = probe(x)
            ty = T[teil == y]
            # nur Dreiecke von y, die nahe an x liegen
            tlo, thi = ty.min(1), ty.max(1)
            sel = np.all(thi >= lo[x] - grenze, axis=1) & np.all(tlo <= hi[x] + grenze, axis=1)
            if not sel.any():
                continue
            ty = ty[sel]
            m = np.all(pk >= ty.reshape(-1, 3).min(0) - grenze, axis=1) & \
                np.all(pk <= ty.reshape(-1, 3).max(0) + grenze, axis=1)
            if m.any():
                best = min(best, float(punkt_dreieck_abstand(pk[m], ty).min()))
            if best <= toleranz:
                return best
            if strecken_treffen(kanten[:, 0], kanten[:, 1], ty):
                return 0.0
        return best

    paare = np.nonzero(np.triu(np.all(hi[:, None] + toleranz >= lo[None], axis=2)
                               & np.all(lo[:, None] - toleranz <= hi[None], axis=2), 1))
    for a, b in zip(*paare):
        if finde(a) == finde(b):
            continue
        if abstand(int(a), int(b), toleranz) <= toleranz:
            eltern[finde(b)] = finde(a)
    gruppe = np.array([finde(k) for k in range(K)])
    _, gruppe = np.unique(gruppe, return_inverse=True)
    G = int(gruppe.max()) + 1
    g_flaeche = np.bincount(gruppe, weights=flaeche, minlength=G)
    haupt = int(np.argmax(g_flaeche))
    pfade = netz["pfade"]
    gemeldet = []
    for g in range(G):
        if g == haupt:
            continue
        ks = np.nonzero(gruppe == g)[0]
        sel = np.isin(teil, ks)
        knoten = sorted({pfade.get(int(i), str(i)) for i in np.unique(netz["knoten"][sel])})
        if ignorieren and all(any(fnmatch.fnmatchcase(k, m) or fnmatch.fnmatchcase(k.split("/")[-1], m)
                                  for m in ignorieren) for k in knoten):
            continue
        glo, ghi = lo[ks].min(0), hi[ks].max(0)
        # Abstand zum Rest (nur Teile in der Nähe)
        rest = np.nonzero(gruppe != g)[0]
        nah = rest[np.all(hi[rest] + max_abstand >= glo, axis=1) & np.all(lo[rest] - max_abstand <= ghi, axis=1)]
        d = np.inf
        for a in ks:
            for b in nah:
                if np.all(hi[b] + max_abstand >= lo[a]) and np.all(lo[b] - max_abstand <= hi[a]):
                    d = min(d, abstand(int(a), int(b), max_abstand))
        am_boden = bool(glo[1] <= by + toleranz)
        gemeldet.append({"art": "getrennt" if am_boden else "schwebt", "knoten": knoten,
                         "materialien": sorted({str(m) for m in netz["material"][sel]}),
                         "dreiecke": int(sel.sum()), "teile": int(len(ks)),
                         "mitte": [round(float(v), 3) for v in (glo + ghi) / 2],
                         "groesse": [round(float(v), 3) for v in ghi - glo],
                         "abstand_zum_rest": None if not np.isfinite(d) else round(d, 4)})
    gemeldet.sort(key=lambda e: -e["dreiecke"])
    return {"ok": not gemeldet, "teile": K, "gruppen": G, "boden_y": round(by, 4), "toleranz": toleranz,
            "gemeldet": gemeldet, "teil_je_dreieck": teil, "gruppe_je_teil": gruppe, "haupt": haupt}


def schwebe_ansicht(netz, probe, ziel, px=900):
    """Drei Parallelansichten (vorn, rechts, oben): Netz grau, gemeldete Teile rot, Boden als Linie."""
    from PIL import Image, ImageDraw
    T = netz["tris"]
    img = Image.new("RGB", (px * 3, px), (40, 42, 46))
    if len(T) == 0:
        img.save(ziel)
        return Path(ziel)
    rot = np.zeros(len(T), bool)
    if probe.get("gemeldet"):
        schlecht = np.nonzero(probe["gruppe_je_teil"] != probe["haupt"])[0]
        rot = np.isin(probe["teil_je_dreieck"], schlecht)
    lo, hi = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
    d = ImageDraw.Draw(img, "RGBA")
    # wie gesehen: vorn von −Z (+X erscheint links), rechts von +X, oben mit vorn unten
    ansichten = [("vorn", 0, 1, True), ("rechts", 2, 1, True), ("oben", 0, 2, True)]
    for k, (name, ax, ay, spiegel) in enumerate(ansichten):
        span = max(hi[ax] - lo[ax], hi[ay] - lo[ay], 1e-6) * 1.1
        s = px / span
        cx, cy = (lo[ax] + hi[ax]) / 2, (lo[ay] + hi[ay]) / 2

        def bild(p):
            x = (p[..., ax] - cx) * (-1 if spiegel else 1) * s + px / 2 + k * px
            y = (p[..., ay] - cy) * s
            y = px / 2 - y if name != "oben" else px / 2 + y
            return np.stack([x, y], -1)
        # Maler-Reihenfolge: ferne Dreiecke zuerst
        tiefe = {"vorn": -T[..., 2], "rechts": T[..., 0], "oben": T[..., 1]}[name].mean(1)
        ordnung = np.argsort(tiefe)
        for i in ordnung[~rot[ordnung]]:
            d.polygon([tuple(q) for q in bild(T[i])], fill=(150, 152, 158, 255), outline=(95, 97, 102, 255))
        for i in np.nonzero(rot)[0]:
            d.polygon([tuple(q) for q in bild(T[i])], fill=(235, 40, 40, 255), outline=(255, 120, 120, 255))
        if name != "oben":
            yb = bild(np.array([0.0, probe.get("boden_y", lo[1]), 0.0]))[1]
            d.line([(k * px, yb), ((k + 1) * px, yb)], fill=(90, 200, 90, 255), width=2)
        d.text((k * px + 12, 10), name, fill=(230, 230, 230, 255), font=_schrift(max(14, px // 30)))
    img.save(ziel)
    return Path(ziel)


# ----------------------------------------------------------------------------------------------------------------------
# Kameras
# ----------------------------------------------------------------------------------------------------------------------
def _raeume(grundriss):
    out = []
    for g in (grundriss or {}).get("geschosse", []):
        for r in g.get("raeume", []):
            if r.get("begehbar", True) is False:
                continue
            out.append((g.get("name", ""), float(g.get("boden_y", 0.0)), r))
    return out


def kameras_planen(lo, hi, grundriss=None, abstand=3.0, augen=AUGEN, boden_y=None, innen_blicke=2,
                   uebersicht=True, seiten=tuple(SEITEN), laengs=None, zusatz=()):
    """Kameras in Dateiachsen (Y oben): Liste von {name, art (aussen|innen|uebersicht), pos, ziel, linse_mm, lampe}.
    ``laengs``: Längsblicke für lange, flache Dinge (Gleis, Zaun, Mauer): je Seite steht die Kamera 0,4 m neben der
    Hülle nahe einem Ende in Augenhöhe und schaut schräg die lange Achse entlang. ``None`` = automatisch, wenn die
    lange Grundrissachse mindestens dreimal so lang ist wie die kurze. ``zusatz``: eigene Kameras (dicts wie oben,
    ``art`` Standard „aussen“)."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    if boden_y is None:
        boden_y = 0.0 if lo[1] >= -0.05 else float(lo[1])
    mitte = (lo + hi) / 2
    kams = []
    auge = boden_y + augen
    ziel_y = float(min(mitte[1], auge + 1.0))
    for s in seiten:
        dx, dz = SEITEN[s]
        if dx:
            pos = [hi[0] + abstand if dx > 0 else lo[0] - abstand, auge, mitte[2]]
            ziel = [hi[0] if dx > 0 else lo[0], ziel_y, mitte[2]]
        else:
            pos = [mitte[0], auge, hi[2] + abstand if dz > 0 else lo[2] - abstand]
            ziel = [mitte[0], ziel_y, hi[2] if dz > 0 else lo[2]]
        kams.append({"name": f"ego_{s}", "art": "aussen", "pos": pos, "ziel": ziel, "linse_mm": 24, "lampe": False})
    ausd = hi - lo
    if laengs is None:
        laengs = max(ausd[0], ausd[2]) >= 3 * max(min(ausd[0], ausd[2]), 1e-6)
    if laengs:
        lang, quer = (2, 0) if ausd[2] >= ausd[0] else (0, 2)
        for s, q in (("rechts", 1), ("links", -1)):
            pos, ziel = [0.0, auge, 0.0], [0.0, float(min(mitte[1], auge - 0.6)), 0.0]
            pos[quer] = float(hi[quer] + 0.4 if q > 0 else lo[quer] - 0.4)
            pos[lang] = float(hi[lang] - 0.12 * ausd[lang])
            ziel[quer] = float(mitte[quer])
            ziel[lang] = float(lo[lang] + 0.3 * ausd[lang])
            kams.append({"name": f"ego_laengs_{s}", "art": "aussen", "pos": pos, "ziel": ziel, "linse_mm": 24,
                         "lampe": False})
    for k in zusatz or ():
        kams.append({"art": "aussen", "linse_mm": 24, "lampe": False, **k})
    try:
        _prog_pfad()
        from core.dienste.grundriss import raum_mitte
    except Exception:  # noqa: BLE001
        raum_mitte = None
    benutzt = set()
    for gname, by, r in _raeume(grundriss):
        poly = np.asarray(r["polygon"], float)
        c = np.asarray(raum_mitte(poly) if raum_mitte else poly.mean(0), float)
        far = poly[int(np.argmax(np.linalg.norm(poly - c, axis=1)))]
        richt = far - c
        richt = richt / max(np.linalg.norm(richt), 1e-6)
        basis = "".join(ch if ch.isalnum() else "_" for ch in f"{gname}_{r.get('name', 'raum')}".strip("_")).lower()
        while basis in benutzt:
            basis += "_"
        benutzt.add(basis)
        winkel = [0.0, math.pi] if innen_blicke == 2 else [k * 2 * math.pi / max(innen_blicke, 1)
                                                           for k in range(max(innen_blicke, 1))]
        for k, w in enumerate(winkel):
            rx = richt[0] * math.cos(w) - richt[1] * math.sin(w)
            rz = richt[0] * math.sin(w) + richt[1] * math.cos(w)
            pos = [float(c[0]), by + augen, float(c[1])]
            ziel = [float(c[0] + rx), by + augen - 0.15, float(c[1] + rz)]
            kams.append({"name": f"innen_{basis}_{k + 1}", "art": "innen", "pos": pos, "ziel": ziel, "linse_mm": 16,
                         "lampe": True})
    if uebersicht:
        r = max(float(np.linalg.norm(hi - lo)) / 2, 0.3)
        t, e = math.radians(35), math.radians(22)
        rich = np.array([math.sin(t) * math.cos(e), math.sin(e), -math.cos(t) * math.cos(e)])
        pos = mitte + rich * r * 2.9
        kams.append({"name": "uebersicht", "art": "uebersicht", "pos": pos.tolist(), "ziel": mitte.tolist(),
                     "linse_mm": 50, "lampe": False})
    return kams


# ----------------------------------------------------------------------------------------------------------------------
# Blender-Teil (läuft in Blender: blender -b --python pruefbilder.py -- <auftrag.json>)
# ----------------------------------------------------------------------------------------------------------------------
def _blender_main():
    import bpy
    import mathutils
    a = sys.argv[sys.argv.index("--") + 1:]
    auftrag = json.loads(Path(a[0]).read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=auftrag["glb"])
    sc = bpy.context.scene

    def v(p):
        return mathutils.Vector((p[0], -p[2], p[1]))

    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.render.threads_mode = "FIXED"
    sc.render.threads = int(auftrag.get("threads", 6))
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.36, 0.38, 0.42, 1)
    bg.inputs[1].default_value = 1.0
    sonne = bpy.data.objects.new("sonne", bpy.data.lights.new("sonne", "SUN"))
    sc.collection.objects.link(sonne)
    sonne.data.energy = 3.0
    sonne.data.angle = 0.05
    sonne.rotation_euler = (math.radians(50), 0, math.radians(35))
    by = float(auftrag["boden_y"])
    bpy.ops.mesh.primitive_plane_add(size=400, location=(0, 0, by - 0.002))
    boden = bpy.context.object
    mb = bpy.data.materials.new("_boden")
    mb.use_nodes = True
    mb.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.15, 0.15, 0.14, 1)
    mb.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.95
    boden.data.materials.append(mb)
    cam = bpy.data.objects.new("kamera", bpy.data.cameras.new("kamera"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_start = 0.02
    cam.data.clip_end = 3000
    lampe = bpy.data.objects.new("lampe", bpy.data.lights.new("lampe", "POINT"))
    lampe.data.energy = float(auftrag.get("lampe_w", 250))
    lampe.data.shadow_soft_size = 0.3
    sc.collection.objects.link(lampe)

    def rendern(endung, samples, px, entrauschen):
        sc.cycles.samples = samples
        sc.cycles.use_denoising = entrauschen
        sc.render.resolution_x = sc.render.resolution_y = px
        out = []
        for k in auftrag["kameras"]:
            cam.data.lens = k["linse_mm"]
            cam.location = v(k["pos"])
            cam.rotation_euler = (v(k["ziel"]) - cam.location).to_track_quat("-Z", "Y").to_euler()
            lampe.location = cam.location
            lampe.hide_render = not k.get("lampe")
            pfad = f"{auftrag['prefix']}_{k['name']}{endung}.png"
            sc.render.filepath = pfad
            bpy.ops.render.render(write_still=True)
            out.append(pfad)
        return out

    normal = rendern("", int(auftrag["samples"]), int(auftrag["px"]), True)
    probe = []
    if auftrag.get("rueckseiten", True):
        doppelt = set(auftrag.get("doppelseitig") or [])
        for mat in list(bpy.data.materials):
            if mat.name == "_boden" or not mat.use_nodes:
                continue
            # doppelseitig (glTF doubleSided → Blender ohne Backface-Culling): Rückseite ist gewollt, kein Loch
            if mat.name in doppelt or not mat.use_backface_culling:
                continue
            nt = mat.node_tree
            outp = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial"), None)
            if outp is None or not outp.inputs["Surface"].links:
                continue
            alt = outp.inputs["Surface"].links[0].from_socket
            geo = nt.nodes.new("ShaderNodeNewGeometry")
            em = nt.nodes.new("ShaderNodeEmission")
            em.inputs[0].default_value = (1, 0, 1, 1)
            em.inputs[1].default_value = 1.0
            mix = nt.nodes.new("ShaderNodeMixShader")
            lp = nt.nodes.new("ShaderNodeLightPath")
            mul = nt.nodes.new("ShaderNodeMath")
            mul.operation = "MULTIPLY"
            nt.links.new(geo.outputs["Backfacing"], mul.inputs[0])
            nt.links.new(lp.outputs["Is Camera Ray"], mul.inputs[1])
            nt.links.new(mul.outputs[0], mix.inputs[0])
            nt.links.new(alt, mix.inputs[1])
            nt.links.new(em.outputs[0], mix.inputs[2])
            nt.links.new(mix.outputs[0], outp.inputs["Surface"])
        kams = [k for k in auftrag["kameras"] if k["art"] != "uebersicht"]
        auftrag["kameras"] = kams
        probe = rendern("_rueckseiten", int(auftrag.get("samples_probe", 6)), int(auftrag.get("px_probe", 320)), False)
    print("ERGEBNIS " + json.dumps({"bilder": normal, "rueckseiten": probe}), flush=True)


# ----------------------------------------------------------------------------------------------------------------------
# Auswertung und Kontaktbogen
# ----------------------------------------------------------------------------------------------------------------------
def magenta_anteil(png) -> float:
    """Anteil der Pixel, die (fast) reines Magenta sind (Rückseiten in der Probe)."""
    from PIL import Image
    a = np.asarray(Image.open(png).convert("RGB"), dtype=np.int32)
    m = (a[..., 0] > 200) & (a[..., 2] > 200) & (a[..., 1] < 70)
    return float(m.mean())


def _schrift(groesse):
    from PIL import ImageFont
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        if Path(p).is_file():
            return ImageFont.truetype(p, groesse)
    return ImageFont.load_default()


def kontaktbogen(bericht, ziel, kachel=360):
    """Kontaktbogen als PNG: Kopfzeile mit Befunden, Ego-Bilder, Rückseiten-Probe (mit Anteil), Schwebe-Ansicht."""
    from PIL import Image, ImageDraw
    f_titel, f_text, f_klein = _schrift(26), _schrift(17), _schrift(14)
    spalten = 4
    bilder = [b for b in bericht["bilder"] if b["datei"]]
    probe = [b for b in bericht["bilder"] if b.get("rueckseiten")]
    reihen_b = math.ceil(len(bilder) / spalten)
    reihen_p = math.ceil(len(probe) / spalten)
    vp = bericht["verbindung"]
    zeilen_befund = vp["gemeldet"][:8]
    kopf = 120 + 22 * len(zeilen_befund)
    schwebe_h = kachel * 4 // 3
    H = kopf + reihen_b * (kachel + 30) + (40 + reihen_p * (kachel // 2 + 30) if probe else 0) + 40 + schwebe_h + 20
    W = spalten * (kachel + 10) + 10
    img = Image.new("RGB", (W, H), (28, 29, 33))
    d = ImageDraw.Draw(img)
    d.text((12, 10), f"Prüfbilder: {bericht['name']}", fill=(240, 240, 240), font=f_titel)
    rs = bericht["rueckseiten_auffaellig"]
    ampel = [("Verbindung", vp["ok"], f"{vp['teile']} Teile, {vp['gruppen']} Gruppe(n), {len(vp['gemeldet'])} gemeldet"),
             ("Rückseiten", not rs, ("ohne Befund" if not rs else "auffällig: " + ", ".join(rs[:4]))
              + (" (doppelseitig ausgenommen: " + ", ".join(bericht.get("rueckseiten_ausgenommen", [])[:3]) + ")"
                 if bericht.get("rueckseiten_ausgenommen") else "")),
             ("Ego", True, f"{bericht['ego_aussen']} außen, {bericht['ego_innen']} innen, Augenhöhe {AUGEN} m, "
                           f"Abstand {bericht['abstand_m']:g} m")]
    y = 48
    for k, (t, ok, s) in enumerate(ampel):
        x = 12 + k * (W // 3)
        d.ellipse([x, y + 3, x + 14, y + 17], fill=(70, 190, 90) if ok else (225, 60, 60))
        d.text((x + 22, y), f"{t}: {s}", fill=(225, 225, 225), font=f_klein)
    y = 80
    for i, e in enumerate(zeilen_befund):
        ab = e["abstand_zum_rest"]
        ab = f"{ab * 100:.1f} cm".replace(".", ",") if ab is not None else "> 50 cm"
        text = (f"• {e['art']}: {', '.join(e['knoten'])[:60]} – {e['dreiecke']} Dreiecke, Mitte "
                f"({', '.join(f'{v:.2f}' for v in e['mitte'])}) m, Abstand zum Rest {ab}")
        if i == len(zeilen_befund) - 1 and len(vp["gemeldet"]) > len(zeilen_befund):
            text += f"   … und {len(vp['gemeldet']) - len(zeilen_befund)} weitere (siehe JSON)"
        d.text((12, y), text, fill=(255, 150, 150), font=f_klein)
        y += 22
    y = kopf

    def kachel_setzen(pfad, x, y, groesse, text, farbe=(220, 220, 220)):
        try:
            b = Image.open(pfad).convert("RGB")
            b.thumbnail((groesse, groesse))
            img.paste(b, (x, y))
        except Exception:  # noqa: BLE001
            d.rectangle([x, y, x + groesse, y + groesse], outline=(200, 60, 60))
        d.text((x, y + groesse + 4), text, fill=farbe, font=f_text if groesse >= kachel else f_klein)

    for i, b in enumerate(bilder):
        kachel_setzen(b["datei"], 10 + (i % spalten) * (kachel + 10), y + (i // spalten) * (kachel + 30), kachel,
                      b["name"])
    y += reihen_b * (kachel + 30)
    if probe:
        d.text((12, y + 8), "Rückseiten-Probe (magenta = von hinten gesehene Fläche)", fill=(240, 240, 240),
               font=f_text)
        y += 40
        k2 = (kachel - 10) // 2
        for i, b in enumerate(probe):
            anteil = b["magenta_anteil"]
            kachel_setzen(b["rueckseiten"], 10 + (i % (spalten * 2)) * (k2 + 10),
                          y + (i // (spalten * 2)) * (k2 + 30), k2, f"{b['name'].replace('innen_', '').replace('ego_', '')[:18]} {anteil * 100:.2f} %",
                          (255, 140, 140) if anteil > MAGENTA_GRENZE else (180, 220, 180))
        y += math.ceil(len(probe) / (spalten * 2)) * (k2 + 30)
    d.text((12, y + 8), "Schwebe- und Verbindungsprobe (rot = ohne Kontakt zum Rest; grün = Boden)",
           fill=(240, 240, 240), font=f_text)
    y += 40
    if bericht.get("schwebe_bild"):
        s = Image.open(bericht["schwebe_bild"]).convert("RGB")
        s.thumbnail((W - 20, schwebe_h))
        img.paste(s, (10, y))
    img = img.crop((0, 0, W, min(H, y + schwebe_h + 20)))
    img.save(ziel)
    return Path(ziel)


# ----------------------------------------------------------------------------------------------------------------------
# Einstieg
# ----------------------------------------------------------------------------------------------------------------------
def _grundriss_finden(glb):
    p = Path(glb).parent / "beilagen" / "grundriss.json"
    return json.loads(p.read_text()) if p.is_file() else None


def pruefbilder(glb, ziel_ordner, name=None, grundriss=None, px=640, samples=24, abstand=3.0, toleranz=0.01,
                rueckseiten=True, uebersicht=True, alle=False, boden_y=None, innen_blicke=2, ignorieren=(),
                rendern=True, timeout=3600, threads=6, laengs=None, zusatz_kameras=(), pose=None) -> dict:
    """Alle Prüfbilder für eine GLB. ``grundriss``: dict, Pfad oder None (dann ``beilagen/grundriss.json`` neben
    der GLB, falls vorhanden). ``rendern=False`` rechnet nur die Verbindungsprobe und die Kameras.
    ``laengs``/``zusatz_kameras``: Längsblicke und eigene Kameras (siehe ``kameras_planen``).
    ``pose``: Stellung für die Bilder (siehe ``pose_zustand``, z. B. ein Clip „Fahrt“ für ein Signal auf Grün); ohne
    ``pose`` die Ruhestellung – Animationen werden vor dem Blender-Import immer entfernt.
    Gibt den Bericht zurück und schreibt ``<name>_pruefbilder.json`` und ``<name>_kontaktbogen.png``."""
    glb = Path(glb)
    ziel = Path(ziel_ordner)
    ziel.mkdir(parents=True, exist_ok=True)
    if name is None:
        name = glb.parent.parent.parent.name if glb.parent.parent.name == "versionen" else glb.stem
    if isinstance(grundriss, (str, Path)):
        grundriss = json.loads(Path(grundriss).read_text())
    if grundriss is None:
        grundriss = _grundriss_finden(glb)
    import contextlib
    pz = pose_zustand(pose) if pose is not None else None
    with contextlib.ExitStack() as stapel:
        quelle, weg = glb, None
        if pz is not None:
            _prog_pfad()
            from core.dienste import zustaende
            ptmp = Path(stapel.enter_context(tempfile.TemporaryDirectory(prefix="pruefbilder_pose_")))
            weg = verborgene_knoten(glb, alle)        # Regeln des Projekts gelten für den Pfad der Originaldatei
            quelle = zustaende.posiertes_glb(glb, pz, ptmp / "pose.glb")
        netz = sichtbares_netz(quelle, alle, verborgen=weg)
        if len(netz["tris"]) == 0:
            raise ValueError("Die GLB hat keine sichtbaren Dreiecke")
        lo, hi = netz["tris"].reshape(-1, 3).min(0), netz["tris"].reshape(-1, 3).max(0)
        if boden_y is None:
            boden_y = 0.0 if lo[1] >= -0.05 else float(lo[1])
        vp = verbindungsprobe(netz=netz, toleranz=toleranz, boden_y=boden_y, ignorieren=ignorieren)
        schwebe = schwebe_ansicht(netz, vp, ziel / f"{name}_schwebe.png")
        kams = kameras_planen(lo, hi, grundriss, abstand=abstand, boden_y=boden_y, innen_blicke=innen_blicke,
                              uebersicht=uebersicht, laengs=laengs, zusatz=zusatz_kameras)
        bericht = {"name": name, "glb": str(glb), "abstand_m": abstand, "augenhoehe_m": AUGEN, "boden_y": boden_y,
                   "huelle": {"min": [round(float(x), 4) for x in lo], "max": [round(float(x), 4) for x in hi]},
                   "kameras": kams, "grundriss": grundriss is not None,
                   "ego_aussen": sum(k["art"] == "aussen" for k in kams), "ego_innen": sum(k["art"] == "innen" for k in kams),
                   "verbindung": {k: v for k, v in vp.items() if k not in ("teil_je_dreieck", "gruppe_je_teil", "haupt")},
                   "schwebe_bild": str(schwebe), "bilder": [], "rueckseiten_auffaellig": [],
                   "rueckseiten_ausgenommen": doppelseitige_materialien(glb) if rueckseiten else [],
                   "pose": pz}
        if rendern:
            _prog_pfad()
            from core.motoren import blender
            exe = blender.blender_bin()
            if not exe:
                raise RuntimeError("Blender nicht gefunden")
            with tempfile.TemporaryDirectory(prefix="pruefbilder_") as t:
                kopie = sichtbare_kopie(quelle, Path(t) / "sichtbar.glb", alle, verborgen=weg)
                auftrag = {"glb": str(kopie), "prefix": str(ziel / name), "kameras": kams, "px": px, "samples": samples,
                           "rueckseiten": rueckseiten, "boden_y": boden_y, "px_probe": max(200, px // 2),
                           "threads": threads, "doppelseitig": bericht["rueckseiten_ausgenommen"]}
                ap = Path(t) / "auftrag.json"
                ap.write_text(json.dumps(auftrag))
                r = subprocess.run([exe, "-b", "--factory-startup", "-noaudio", "--python", str(Path(__file__).resolve()),
                                    "--", str(ap)], capture_output=True, text=True, timeout=timeout)
                erg = None
                for zeile in r.stdout.splitlines():
                    if zeile.startswith("ERGEBNIS "):
                        erg = json.loads(zeile[9:])
                if erg is None:
                    raise RuntimeError("Blender lieferte kein Ergebnis:\n" + "\n".join((r.stdout + r.stderr).splitlines()[-20:]))
            probe = {Path(p).name.replace("_rueckseiten", ""): p for p in erg["rueckseiten"]}
            for k, p in zip(kams, erg["bilder"]):
                e = {"name": k["name"], "art": k["art"], "datei": p}
                q = probe.get(Path(p).name)
                if q:
                    e["rueckseiten"] = q
                    e["magenta_anteil"] = round(magenta_anteil(q), 5)
                    if e["magenta_anteil"] > MAGENTA_GRENZE:
                        bericht["rueckseiten_auffaellig"].append(k["name"])
                bericht["bilder"].append(e)
            bericht["kontaktbogen"] = str(kontaktbogen(bericht, ziel / f"{name}_kontaktbogen.png"))
        (ziel / f"{name}_pruefbilder.json").write_text(json.dumps(bericht, indent=1, ensure_ascii=False))
        return bericht


def _cli(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Prüfbilder (Ego, Rückseiten, Verbindung, Kontaktbogen)")
    ap.add_argument("glb")
    ap.add_argument("ziel")
    ap.add_argument("--name")
    ap.add_argument("--grundriss")
    ap.add_argument("--px", type=int, default=640)
    ap.add_argument("--samples", type=int, default=24)
    ap.add_argument("--abstand", type=float, default=3.0)
    ap.add_argument("--toleranz", type=float, default=0.01)
    ap.add_argument("--boden-y", type=float, default=None, help="Bodenhöhe (Standard: Unterkante, bzw. 0)")
    ap.add_argument("--laengs", choices=("auto", "ja", "nein"), default="auto", help="Längsblicke neben der Hülle")
    ap.add_argument("--ohne-rueckseiten", action="store_true")
    ap.add_argument("--alle", action="store_true")
    ap.add_argument("--nur-probe", action="store_true", help="nur Verbindungsprobe, nicht rendern")
    ap.add_argument("--pose", help="Clipname (Stellung am Clipende) oder JSON {clip, zeit} / {gelenke: {…}}")
    a = ap.parse_args(argv)
    b = pruefbilder(a.glb, a.ziel, a.name, a.grundriss, a.px, a.samples, a.abstand, a.toleranz,
                    rueckseiten=not a.ohne_rueckseiten, alle=a.alle, rendern=not a.nur_probe, boden_y=a.boden_y,
                    laengs={"auto": None, "ja": True, "nein": False}[a.laengs],
                    pose=(json.loads(a.pose) if a.pose and a.pose.lstrip().startswith("{") else a.pose))
    schluessel = ["name", "verbindung", "rueckseiten_auffaellig", "ego_aussen", "ego_innen", "kontaktbogen"]
    print(json.dumps({k: b[k] for k in schluessel if k in b}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401
        _IN_BLENDER = True
    except ImportError:
        _IN_BLENDER = False
    if _IN_BLENDER:
        try:
            _blender_main()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            print("ERGEBNIS " + json.dumps({"fehler": f"{type(e).__name__}: {e}"}), flush=True)
            sys.exit(1)
    else:
        _cli(sys.argv[1:])
