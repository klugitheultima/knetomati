"""Schadenszustände eines Modells (intakt, beschaedigt, eingedrueckt, umgeknickt, platt, zerbrochen) – lesen,
vermessen, ``beilagen/zustaende.json`` schreiben und prüfen, Einträge für die Prüfliste, Chips für die 3D-Ansicht,
neue Version über das Blender-Werkzeug ``werkzeuge/blender/schaden.py``. Rechnet nur mit numpy (kein Qt, kein bpy).

Format (verbindlich): planung/technik/schadenszustaende_format.md. Kurz:
* Basisknoten ``<name>`` = intakt (sichtbar, ``extras.zustand = "intakt"``),
* Geschwister ``<name>_<zustand>`` (ausgeblendet über KHR_node_visibility, ``extras.zustand``),
* ``<name>_zerstoert`` bleibt als kompatibler Endzustand (``extras.zerstoert = true`` und ``extras.zustand``),
* Bruchstücke ``<name>_zerbrochen/Bruch_01 …`` mit ``extras.bruchstueck`` und ``extras.masse_anteil`` (Summe 1).
Detailstufen: ``modell.glb`` = lod0, ``modell_lod1.glb`` = lod1, ``modell_lod2.glb`` = lod2 – gleich aufgebaut.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

import numpy as np

from core.dienste import glb_geometrie as gg

try:                                    # im App-Python: über das Paket; in Blender liegt werkzeuge/blender im Pfad
    from werkzeuge.blender import _glb_bau as gb
except ImportError:                     # pragma: no cover
    import _glb_bau as gb  # type: ignore

ZUSTAENDE = ("beschaedigt", "eingedrueckt", "umgeknickt", "platt", "zerbrochen")
ALLE = ("intakt",) + ZUSTAENDE
FORMAT = 1
TOL_BODEN = 0.01            # m: Unterkante ≈ 0
TOL_WACHSEN = 0.01          # m: erst darüber gilt Grundfläche/Höhe als gewachsen
TOL_URSPRUNG = 1e-4
TEXTE = {"intakt": "Intakt", "beschaedigt": "Beschädigt", "eingedrueckt": "Eingedrückt", "umgeknickt": "Umgeknickt",
         "platt": "Platt", "zerbrochen": "Zerbrochen"}
AUSLOESER = {"beschaedigt": "treffer", "eingedrueckt": "aufprall", "umgeknickt": "anfahren", "platt": "ueberfahren",
             "zerbrochen": "explosion"}
_LOD_DATEI = re.compile(r"^modell(?:_lod(\d+))?\.glb$")


# ---------------------------------------------------------------------------------------------------------------------
# Lesen

def _extras(n: dict) -> dict:
    e = n.get("extras")
    return e if isinstance(e, dict) else {}


def _zustand_aus_name(basis: str, name: str) -> str | None:
    if not name.startswith(basis + "_"):
        return None
    rest = name[len(basis) + 1:]
    return rest if rest in ZUSTAENDE or rest == "zerstoert" else None


def struktur(j: dict) -> dict | None:
    """Zustände aus dem GLB-JSON: {basis: {name, pfad, index}, zustaende: [{name, knoten, index, sichtbar,
    zerstoert, bruchstuecke: [{knoten, index, masse_anteil}]}]} oder None, wenn das Modell keine Schadenszustände hat.
    Gefunden wird der Basisknoten über ``extras.zustand = "intakt"``, sonst über Geschwister ``<name>_<zustand>``
    bzw. ``<name>_zerstoert``."""
    nodes = j.get("nodes", [])
    e = gb.eltern(j)
    ps = {i: p for p, i in gb.pfade(j).items()}

    def geschwister(i):
        if i in e:
            return nodes[e[i]].get("children", [])
        return gb.wurzeln(j)

    basis = next((i for i, n in enumerate(nodes) if _extras(n).get("zustand") == "intakt"), None)
    if basis is None:
        for i, n in enumerate(nodes):
            name = n.get("name") or ""
            if name and any(_zustand_aus_name(name, nodes[k].get("name") or "") for k in geschwister(i) if k != i):
                basis = i
                break
    if basis is None:
        return None
    bname = nodes[basis].get("name") or ""
    zs = [{"name": "intakt", "knoten": ps[basis], "index": basis, "sichtbar": not gb.ausgeblendet(nodes[basis]),
           "zerstoert": False, "bruchstuecke": [], "extras_zustand": _extras(nodes[basis]).get("zustand")}]
    for k in geschwister(basis):
        if k == basis:
            continue
        n = nodes[k]
        ex = _extras(n)
        aus_name = _zustand_aus_name(bname, n.get("name") or "")
        if aus_name is None and ex.get("zustand") not in ZUSTAENDE:
            continue
        zerstoert = aus_name == "zerstoert" or ex.get("zerstoert") is True
        name = ex.get("zustand") if ex.get("zustand") in ZUSTAENDE else (aus_name if aus_name in ZUSTAENDE else None)
        if zerstoert and name is None:
            name = "zerstoert"                # alter Endzustand ohne extras.zustand (wird beim Prüfen gemeldet)
        bruch = []
        for c in sorted(gb.unterbaum(j, k)[1:]):
            cx = _extras(nodes[c])
            if cx.get("bruchstueck"):
                bruch.append({"knoten": ps[c], "index": c, "masse_anteil": cx.get("masse_anteil")})
        zs.append({"name": name, "knoten": ps[k], "index": k, "sichtbar": not gb.ausgeblendet(n),
                   "zerstoert": bool(zerstoert), "bruchstuecke": bruch, "extras_zustand": ex.get("zustand")})
    return {"basis": {"name": bname, "pfad": ps[basis], "index": basis}, "zustaende": zs}


def lesen(glb_pfad) -> dict | None:
    """Zustände einer GLB-Datei (siehe ``struktur``)."""
    j, _ = gb.lesen(glb_pfad)
    return struktur(j)


def lod_dateien(version_dir) -> dict[str, Path]:
    """{"lod0": modell.glb, "lod1": modell_lod1.glb, …} einer Version (nur vorhandene)."""
    out = {}
    for p in sorted(Path(version_dir).glob("modell*.glb")):
        m = _LOD_DATEI.match(p.name)
        if m:
            out[f"lod{int(m.group(1) or 0)}"] = p
    return dict(sorted(out.items(), key=lambda kv: int(kv[0][3:])))


# ---------------------------------------------------------------------------------------------------------------------
# Geometrie

def _dreiecke(j: dict, bin_, knoten: list[int], welt: dict) -> np.ndarray:
    """Dreiecke (n, 3, 3) der Knoten in Weltlage (Sichtbarkeit egal)."""
    out = []
    for i in knoten:
        n = j["nodes"][i]
        if "mesh" not in n:
            continue
        M = welt[i]
        for p in j["meshes"][n["mesh"]].get("primitives", []):
            if p.get("mode", 4) != 4 or "POSITION" not in p.get("attributes", {}):
                continue
            pos = gg._accessor(j, bin_, p["attributes"]["POSITION"]).astype(np.float64)[:, :3]
            pos = pos @ M[:3, :3].T + M[:3, 3]
            idx = (gg._accessor(j, bin_, p["indices"]).reshape(-1).astype(np.int64) if "indices" in p
                   else np.arange(len(pos)))
            idx = idx[: len(idx) // 3 * 3].reshape(-1, 3)
            out.append(pos[idx])
    return np.concatenate(out) if out else np.zeros((0, 3, 3))


def _tri_zahl(j: dict, knoten: list[int]) -> int:
    from core.dienste import glb as glb_info
    n = 0
    for i in knoten:
        nd = j["nodes"][i]
        if "mesh" in nd:
            n += sum(glb_info._dreiecke_prim(j, p) for p in j["meshes"][nd["mesh"]].get("primitives", []))
    return n


def _huelle(T: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if not len(T):
        return np.zeros(3), np.zeros(3)
    P = T.reshape(-1, 3)
    return P.min(0), P.max(0)


def _r(v, n=4):
    return [round(float(x), n) for x in v]


def _box(lo, hi) -> dict:
    return {"mitte": _r((lo + hi) / 2), "groesse": _r(hi - lo), "drehung_y": 0.0}


def _volumen_schwerpunkt(T: np.ndarray) -> tuple[float, np.ndarray]:
    if not len(T):
        return 0.0, np.zeros(3)
    o = T.reshape(-1, 3).mean(0)
    a, b, c = T[:, 0] - o, T[:, 1] - o, T[:, 2] - o
    v6 = np.einsum("ij,ij->i", a, np.cross(b, c))
    vol = v6.sum() / 6
    lo, hi = _huelle(T)
    if abs(vol) > 1e-12:
        cen = (v6[:, None] * (a + b + c) / 4).sum(0) / v6.sum() + o
        if np.all(cen >= lo - 1e-6) and np.all(cen <= hi + 1e-6):
            return float(abs(vol)), cen
    fl = 0.5 * np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    return float(fl.sum() * 1e-3), (fl[:, None] * T.mean(1)).sum(0) / max(fl.sum(), 1e-12)


# ---------------------------------------------------------------------------------------------------------------------
# Vermessen und zustaende.json

def messen(lods: dict[str, Path], uebergaenge: list[dict] | None = None) -> dict:
    """Inhalt von ``zustaende.json`` aus den GLBs je Detailstufe ({"lod0": pfad, …}). Hülle, Höhe, Kollisionsvorschlag
    und Bruchstücke kommen aus lod0, die Dreiecke aus jeder Stufe."""
    if "lod0" not in lods:
        raise ValueError("lod0 (modell.glb) fehlt")
    daten = {}
    for lod, pfad in lods.items():
        j, b = gb.lesen(pfad)
        s = struktur(j)
        if s is None:
            raise ValueError(f"{Path(pfad).name}: keine Schadenszustände gefunden")
        daten[lod] = (j, b, s)
    j0, b0, s0 = daten["lod0"]
    w0 = gb.welt(j0)
    ursprung = w0[s0["basis"]["index"]][:3, 3]
    zs = []
    for z in s0["zustaende"]:
        knoten = gb.unterbaum(j0, z["index"])
        T = _dreiecke(j0, b0, knoten, w0)
        lo, hi = _huelle(T)
        e = {"name": z["name"], "knoten": z["knoten"]}
        if z["zerstoert"]:
            e["zerstoert"] = True
        e["dreiecke"] = {}
        for lod, (j, _b, s) in daten.items():
            gleich = next((x for x in s["zustaende"] if x["knoten"] == z["knoten"]), None)
            e["dreiecke"][lod] = _tri_zahl(j, gb.unterbaum(j, gleich["index"])) if gleich else None
        e["huelle"] = {"min": _r(lo), "max": _r(hi)}
        e["hoehe_max"] = round(float(hi[1] - lo[1]) if len(T) else 0.0, 4)
        bruch = []
        if z["bruchstuecke"]:
            vols, kol = [], []
            for f in z["bruchstuecke"]:
                Tf = _dreiecke(j0, b0, gb.unterbaum(j0, f["index"]), w0)
                v, c = _volumen_schwerpunkt(Tf)
                flo, fhi = _huelle(Tf)
                kol.append(_box(flo, fhi))
                vols.append(v)
                bruch.append({"knoten": f["knoten"], "schwerpunkt": _r(c),
                              "masse_anteil": f.get("masse_anteil")})
            summe = sum(vols) or 1.0
            for f, v in zip(bruch, vols):
                if f["masse_anteil"] is None:
                    f["masse_anteil"] = round(v / summe, 4)
            e["kollision"] = kol
        else:
            e["kollision"] = [_box(lo, hi)] if len(T) else []
        e["bruchstuecke"] = bruch
        zs.append(e)
    ue = uebergaenge if uebergaenge is not None else [
        {"von": "intakt", "nach": z["name"], "ausloeser": AUSLOESER.get(z["name"], "treffer")}
        for z in zs if z["name"] in ZUSTAENDE]
    return {"format": FORMAT, "ursprung": _r(ursprung), "zustaende": zs, "uebergaenge": ue}


def json_schreiben(ziel, daten: dict) -> Path:
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ziel


def beilage_schreiben(version_dir, uebergaenge: list[dict] | None = None) -> Path:
    """``beilagen/zustaende.json`` einer Version aus ihren GLBs schreiben (die Lieferung nimmt ``beilagen/`` mit)."""
    vd = Path(version_dir)
    return json_schreiben(vd / "beilagen" / "zustaende.json", messen(lod_dateien(vd), uebergaenge))


# ---------------------------------------------------------------------------------------------------------------------
# Prüfen

def _punkt_in_netz(P: np.ndarray, T: np.ndarray) -> np.ndarray:
    """Liegt der Punkt im geschlossenen Netz T? (Strahl zählen, Möller-Trumbore, vektorisiert)."""
    if not len(P) or not len(T):
        return np.zeros(len(P), bool)
    d = np.array([0.5773, 0.5774, 0.5775])
    d /= np.linalg.norm(d)
    v0, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    h = np.cross(d, e2)
    a = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(a) > 1e-14
    f = np.where(ok, 1.0 / np.where(ok, a, 1.0), 0.0)
    out = np.zeros(len(P), bool)
    for k in range(0, len(P), 64):
        s = P[k:k + 64, None, :] - v0[None]                       # (p, t, 3)
        u = f[None] * np.einsum("ptj,tj->pt", s, h)
        q = np.cross(s, e1[None])
        v = f[None] * np.einsum("j,ptj->pt", d, q)
        t = f[None] * np.einsum("tj,ptj->pt", e2, q)
        treffer = ok[None] & (u >= 0) & (u <= 1) & (v >= 0) & (u + v <= 1) & (t > 1e-9)
        out[k:k + 64] = treffer.sum(1) % 2 == 1
    return out


def durchdringung(Ta: np.ndarray, Tb: np.ndarray, tol: float = 0.003, proben: int = 300) -> bool:
    """Durchdringen sich zwei (geschlossene) Netze? Hüllen-Vortest, dann Eckpunkte (leicht zur eigenen Mitte
    eingerückt, damit Berühren nicht zählt) im jeweils anderen Netz."""
    alo, ahi = _huelle(Ta)
    blo, bhi = _huelle(Tb)
    if np.any(alo > bhi - tol) or np.any(blo > ahi - tol):
        return False
    rng = np.random.default_rng(0)
    for X, Y in ((Ta, Tb), (Tb, Ta)):
        P = np.unique(X.reshape(-1, 3).round(6), axis=0)
        if len(P) > proben:
            P = P[rng.choice(len(P), proben, replace=False)]
        m = P.mean(0)
        r = P - m
        ln = np.linalg.norm(r, axis=1, keepdims=True)
        P = P - r / np.maximum(ln, 1e-12) * np.minimum(ln, tol)
        ylo, yhi = _huelle(Y)
        drin = np.all((P > ylo) & (P < yhi), axis=1)
        if drin.any() and _punkt_in_netz(P[drin], Y).any():
            return True
    return False


def _p(punkt: str, ok, text: str) -> dict:
    return {"punkt": punkt, "ok": ok, "text": text}


def pruefen(lods: dict[str, Path], daten: dict | None = None, budget: dict | None = None) -> dict:
    """Alle Prüfungen aus dem Format, je Zustand und je LOD. ``daten`` = Inhalt von zustaende.json (None: nicht
    vorhanden → nur die GLB-Prüfungen und ein Hinweis), ``budget`` = {"lod0": 1450, "lod1": 220} (je Zustand).
    Rückgabe: {ok: True|False|None, punkte: [{punkt, ok, text}], fehler: [..], hinweise: [..]}.
    ok None = keine Fehler, aber Hinweise (z. B. Grundfläche gewachsen)."""
    punkte: list[dict] = []
    fehler: list[str] = []
    hinweise: list[str] = []
    geladen = {}
    for lod, pfad in lods.items():
        j, b = gb.lesen(pfad)
        geladen[lod] = (j, b, struktur(j), gb.welt(j))
    if "lod0" not in geladen or geladen["lod0"][2] is None:
        return {"ok": None, "punkte": [_p("Zustände", None, "keine Schadenszustände im Modell")], "fehler": [],
                "hinweise": []}

    # 1) Aufbau: Namen, extras, Sichtbarkeit, alter Endzustand
    f_aufbau = []
    for lod, (j, _b, s, _w) in geladen.items():
        if s is None:
            f_aufbau.append(f"{lod}: keine Zustände")
            continue
        nodes = j["nodes"]
        bn = s["basis"]["name"]
        for z in s["zustaende"]:
            n = nodes[z["index"]]
            ex = _extras(n)
            if z["name"] == "intakt":
                if ex.get("zustand") != "intakt":
                    f_aufbau.append(f"{lod}: {z['knoten']} ohne extras.zustand = \"intakt\"")
                if not z["sichtbar"]:
                    f_aufbau.append(f"{lod}: intakt ({z['knoten']}) ist ausgeblendet")
                continue
            if z["name"] == "zerstoert" or ex.get("zustand") not in ZUSTAENDE:
                f_aufbau.append(f"{lod}: {z['knoten']} ohne gültiges extras.zustand")
            if z["sichtbar"]:
                f_aufbau.append(f"{lod}: {z['knoten']} ist nicht ausgeblendet (KHR_node_visibility)")
            name = n.get("name") or ""
            if z["zerstoert"]:
                if ex.get("zerstoert") is not True:
                    f_aufbau.append(f"{lod}: {name} ohne extras.zerstoert = true")
            elif name != f"{bn}_{z['name']}":
                f_aufbau.append(f"{lod}: Knoten „{name}“ passt nicht zu Zustand „{z['name']}“ (erwartet {bn}_{z['name']})")
        namen = [z["name"] for z in s["zustaende"]]
        doppelt = sorted({x for x in namen if namen.count(x) > 1})
        if doppelt:
            f_aufbau.append(f"{lod}: Zustand doppelt: {', '.join(doppelt)}")
    # LODs gleich aufgebaut
    s0 = geladen["lod0"][2]
    struktur0 = {z["knoten"]: [f["knoten"] for f in z["bruchstuecke"]] for z in s0["zustaende"]}
    for lod, (_j, _b, s, _w) in geladen.items():
        if lod == "lod0" or s is None:
            continue
        sl = {z["knoten"]: [f["knoten"] for f in z["bruchstuecke"]] for z in s["zustaende"]}
        if sl != struktur0:
            f_aufbau.append(f"{lod}: Zustandsknoten/Bruchstücke anders als in lod0")
    # zustaende.json
    if daten is None:
        hinweise.append("beilagen/zustaende.json fehlt")
        punkte.append(_p("Zustände: Beilage", None, "beilagen/zustaende.json fehlt (wird mit schaden.beilage_schreiben erzeugt)"))
    else:
        f_json = _json_vergleichen(daten, geladen)
        punkte.append(_p("Zustände: Beilage", not f_json, "; ".join(f_json) if f_json else
                         f"zustaende.json passt zu den Knoten ({len(daten.get('zustaende', []))} Zustände)"))
        fehler += f_json
    punkte.insert(0, _p("Zustände: Aufbau", not f_aufbau, "; ".join(f_aufbau) if f_aufbau else
                        "Knoten " + ", ".join(z["name"] for z in s0["zustaende"]) + " – Namen, extras und Sichtbarkeit stimmen"))
    fehler += f_aufbau

    # 2) Ursprung identisch (gleicher Eltern, gleiche lokale Lage wie der Basisknoten; in allen LODs gleich)
    f_urs = []
    lage0 = None
    for lod, (j, _b, s, w) in geladen.items():
        if s is None:
            continue
        e = gb.eltern(j)
        b = s["basis"]["index"]
        Mb = gb.lokal(j["nodes"][b])
        lage = {}
        for z in s["zustaende"]:
            i = z["index"]
            if e.get(i) != e.get(b):
                f_urs.append(f"{lod}: {z['knoten']} hängt nicht neben dem Basisknoten")
            elif not np.allclose(gb.lokal(j["nodes"][i]), Mb, atol=TOL_URSPRUNG):
                f_urs.append(f"{lod}: {z['knoten']} hat einen anderen Ursprung als intakt")
            lage[z["knoten"]] = w[i][:3, 3]
            for f in z["bruchstuecke"]:
                lage[f["knoten"]] = w[f["index"]]
        if lage0 is None:
            lage0 = lage
        else:
            for k, M in lage.items():
                if k in lage0 and not np.allclose(M, lage0[k], atol=1e-3):
                    f_urs.append(f"{lod}: {k} liegt anders als in lod0")
    punkte.append(_p("Zustände: Ursprung", not f_urs, "; ".join(f_urs) if f_urs else "gleicher Ursprung in allen Zuständen und Stufen"))
    fehler += f_urs

    # 3) Budget je Zustand und Stufe
    f_bud, t_bud = [], []
    for lod, (j, _b, s, _w) in geladen.items():
        if s is None:
            continue
        grenze = (budget or {}).get(lod)
        teile = []
        for z in s["zustaende"]:
            n = _tri_zahl(j, gb.unterbaum(j, z["index"]))
            teile.append(f"{z['name']} {n}")
            if grenze and n > int(grenze):
                f_bud.append(f"{lod} {z['name']}: {n} > {grenze}")
        t_bud.append(f"{lod}: " + ", ".join(teile) + (f" (Budget {grenze})" if grenze else ""))
    ok_bud = (not f_bud) if budget else (None if not f_bud else False)
    punkte.append(_p("Zustände: Budget", ok_bud if budget else None,
                     ("; ".join(f_bud) + " | " if f_bud else "") + " · ".join(t_bud)
                     + ("" if budget else " – kein Budget je Stufe angegeben")))
    fehler += f_bud

    # 4) Boden, Bruchstücke, Wachsen (aus jeder Stufe; Wachsen nur lod0)
    f_boden, f_bruch, h_wachs = [], [], []
    for lod, (j, b, s, w) in geladen.items():
        if s is None:
            continue
        intakt_lo = intakt_hi = None
        for z in s["zustaende"]:
            T = _dreiecke(j, b, gb.unterbaum(j, z["index"]), w)
            if not len(T):
                f_boden.append(f"{lod} {z['name']}: keine Geometrie")
                continue
            lo, hi = _huelle(T)
            if z["name"] == "intakt":
                intakt_lo, intakt_hi = lo, hi
            if abs(lo[1]) > TOL_BODEN:
                f_boden.append(f"{lod} {z['name']}: Unterkante {lo[1]:+.3f} m")
            if z["bruchstuecke"]:
                Ts = []
                for f in z["bruchstuecke"]:
                    Tf = _dreiecke(j, b, gb.unterbaum(j, f["index"]), w)
                    Ts.append((f["knoten"], Tf))
                    if len(Tf) and abs(_huelle(Tf)[0][1]) > TOL_BODEN:
                        f_bruch.append(f"{lod} {f['knoten']}: schwebt/steckt im Boden ({_huelle(Tf)[0][1]:+.3f} m)")
                anteile = [f.get("masse_anteil") for f in z["bruchstuecke"]]
                if any(a is None for a in anteile) or abs(sum(a or 0 for a in anteile) - 1.0) > 0.01:
                    f_bruch.append(f"{lod} {z['name']}: masse_anteil fehlt oder Summe ≠ 1")
                for x in range(len(Ts)):
                    for y in range(x + 1, len(Ts)):
                        if len(Ts[x][1]) and len(Ts[y][1]) and durchdringung(Ts[x][1], Ts[y][1]):
                            f_bruch.append(f"{lod}: {Ts[x][0]} durchdringt {Ts[y][0]}")
            if lod == "lod0" and intakt_lo is not None and z["name"] != "intakt":
                g_i = intakt_hi - intakt_lo
                g_z = hi - lo
                was = []
                if g_z[0] > g_i[0] + TOL_WACHSEN or g_z[2] > g_i[2] + TOL_WACHSEN:
                    was.append(f"Grundfläche {g_z[0]:.2f} × {g_z[2]:.2f} m (intakt {g_i[0]:.2f} × {g_i[2]:.2f})")
                if g_z[1] > g_i[1] + TOL_WACHSEN:
                    was.append(f"Höhe {g_z[1]:.2f} m (intakt {g_i[1]:.2f})")
                if was:
                    h_wachs.append(f"{z['name']}: " + ", ".join(was))
    punkte.append(_p("Zustände: Boden", not f_boden, "; ".join(f_boden) if f_boden else "Unterkante ≈ 0 in allen Zuständen"))
    fehler += f_boden
    if any(z["bruchstuecke"] for z in s0["zustaende"]):
        n_b = sum(len(z["bruchstuecke"]) for z in s0["zustaende"])
        punkte.append(_p("Zustände: Bruchstücke", not f_bruch, "; ".join(f_bruch) if f_bruch else
                         f"{n_b} Bruchstücke liegen am Boden, ohne Durchdringung, Massenanteile ergeben 1"))
        fehler += f_bruch
    punkte.append(_p("Zustände: Größe", None if h_wachs else True, ("gewachsen (Hinweis): " + "; ".join(h_wachs))
                     if h_wachs else "Grundfläche und Höhe wachsen in keinem Zustand"))
    hinweise += h_wachs
    ok = False if fehler else (None if hinweise else True)
    return {"ok": ok, "punkte": punkte, "fehler": fehler, "hinweise": hinweise}


def _json_vergleichen(daten: dict, geladen: dict) -> list[str]:
    f = []
    if daten.get("format") != FORMAT:
        f.append(f"format {daten.get('format')} (erwartet {FORMAT})")
    j0, _b0, s0, w0 = geladen["lod0"]
    urs = w0[s0["basis"]["index"]][:3, 3]
    if not np.allclose(daten.get("ursprung") or [0, 0, 0], urs, atol=1e-3):
        f.append(f"ursprung {daten.get('ursprung')} ≠ Basisknoten {_r(urs)}")
    js = {z.get("name"): z for z in daten.get("zustaende", [])}
    for lod, (j, _b, s, _w) in geladen.items():
        if s is None:
            continue
        gs = {z["name"]: z for z in s["zustaende"]}
        for name, z in gs.items():
            if name not in js:
                f.append(f"{lod}: Knoten {z['knoten']} ({name}) fehlt in zustaende.json")
        for name, e in js.items():
            z = gs.get(name)
            if z is None:
                f.append(f"{lod}: Zustand „{name}“ aus zustaende.json fehlt im GLB")
                continue
            if e.get("knoten") != z["knoten"]:
                f.append(f"{name}: knoten {e.get('knoten')} ≠ {z['knoten']}")
            n = _tri_zahl(j, gb.unterbaum(j, z["index"]))
            soll = (e.get("dreiecke") or {}).get(lod)
            if soll is not None and int(soll) != n:
                f.append(f"{lod} {name}: dreiecke {soll} in zustaende.json, im GLB {n}")
            jb = sorted(b.get("knoten") for b in e.get("bruchstuecke") or [])
            gbr = sorted(b["knoten"] for b in z["bruchstuecke"])
            if jb != gbr:
                f.append(f"{lod} {name}: Bruchstücke in zustaende.json ≠ GLB")
            elif lod == "lod0":
                ext = {b["knoten"]: b.get("masse_anteil") for b in z["bruchstuecke"]}
                for b in e.get("bruchstuecke") or []:
                    if ext.get(b["knoten"]) is not None and b.get("masse_anteil") is not None \
                            and abs(float(ext[b["knoten"]]) - float(b["masse_anteil"])) > 1e-3:
                        f.append(f"{b['knoten']}: masse_anteil in zustaende.json ≠ extras")
            if bool(e.get("zerstoert")) != bool(z["zerstoert"]):
                f.append(f"{name}: zerstoert-Kennung in zustaende.json passt nicht")
    for z in daten.get("zustaende", []):
        for k in z.get("kollision") or []:
            if len(k.get("mitte", [])) != 3 or len(k.get("groesse", [])) != 3:
                f.append(f"{z.get('name')}: kollision braucht mitte und groesse (je 3 Werte)")
    return sorted(set(f), key=f.index)


def version_pruefen(version_dir, budget: dict | None = None) -> dict:
    """``pruefen`` für eine Version: GLBs je Stufe, ``beilagen/zustaende.json``, Budget aus dem Manifest
    (``schaden.budget``) bzw. ``budget``."""
    vd = Path(version_dir)
    daten = None
    p = vd / "beilagen" / "zustaende.json"
    if p.is_file():
        daten = json.loads(p.read_text(encoding="utf-8"))
    if budget is None:
        try:
            from core.dienste import versionen
            budget = (versionen.manifest_lesen(vd).get("schaden") or {}).get("budget")
        except (FileNotFoundError, ValueError):
            budget = None
    return pruefen(lod_dateien(vd), daten, budget)


def hat_zustaende(glb_pfad) -> bool:
    """Schnell (nur JSON-Teil): hat die GLB Schadenszustände?"""
    from core.dienste import glb as glb_info
    try:
        j = glb_info._json_chunk(Path(glb_pfad))
    except (OSError, ValueError):
        return False
    return struktur(j) is not None


def pruefpunkte(version_dir, budget_lod0: int | None = None) -> list[dict]:
    """Einträge für ``versionen.pruefliste`` (leer, wenn das Modell keine Schadenszustände hat)."""
    vd = Path(version_dir)
    if not (vd / "modell.glb").is_file() or not hat_zustaende(vd / "modell.glb"):
        return []
    budget = None
    try:
        from core.dienste import versionen
        budget = (versionen.manifest_lesen(vd).get("schaden") or {}).get("budget")
    except (FileNotFoundError, ValueError):
        pass
    if budget is None and budget_lod0:
        budget = {"lod0": int(budget_lod0)}
    try:
        return version_pruefen(vd, budget)["punkte"]
    except Exception as e:  # noqa: BLE001
        return [_p("Zustände", False, f"Schadenszustände nicht prüfbar: {e}")]


# ---------------------------------------------------------------------------------------------------------------------
# Für die 3D-Ansicht (Chips)

def chips(glb_pfad) -> list[dict]:
    """Sichtbarkeitszustände für die Zustands-Chips der 3D-Ansicht (ohne intakt – das ist die Ruhe-Stellung):

    [{id: "schaden:platt", name: "Platt", art: "schaden", zustand: "platt", knoten: "Body_platt", basis: "Body",
      zeigen: ["Body_platt"], verbergen: ["Body", …alle anderen Zustandsknoten], zerstoert: bool,
      bruchstuecke: ["Body_zerbrochen/Bruch_01", …], abspielen: None, abweichung: 0.0, tip: "…"}]

    Anzeigen heißt: Knoten in ``zeigen`` sichtbar, Knoten in ``verbergen`` unsichtbar (Pfade wie freilauf._pfade).
    „Ruhe“ (intakt) = Basisknoten sichtbar, alle Zustandsknoten unsichtbar."""
    try:
        s = lesen(glb_pfad)
    except (OSError, ValueError):
        return []
    if not s:
        return []
    alle = [z["knoten"] for z in s["zustaende"]]
    out = []
    for z in s["zustaende"]:
        if z["name"] == "intakt":
            continue
        name = z["name"] if z["name"] in TEXTE else "zerstoert"
        text = TEXTE.get(name, "Zerstört")
        tip = f"Schadenszustand „{text}“: Knoten {z['knoten']}"
        if z["zerstoert"]:
            tip += " (alte Zerstört-Fassung)"
        if z["bruchstuecke"]:
            tip += f", {len(z['bruchstuecke'])} Bruchstücke"
        out.append({"id": f"schaden:{name}", "name": text, "art": "schaden", "zustand": name, "knoten": z["knoten"],
                    "basis": s["basis"]["pfad"], "zeigen": [z["knoten"]],
                    "verbergen": [k for k in alle if k != z["knoten"]], "zerstoert": z["zerstoert"],
                    "bruchstuecke": [f["knoten"] for f in z["bruchstuecke"]], "abspielen": None,
                    "abweichung": 0.0, "tip": tip + "."})
    return out


def zustand_glb(glb_pfad, knoten: str, ziel) -> Path:
    """Kopie der GLB, in der nur der Zustandsknoten ``knoten`` (samt Vorfahren) übrig und sichtbar ist – für
    Vorschaubilder mit Blender (der Import kennt KHR_node_visibility nicht und zeigte sonst alles übereinander)."""
    j, b = gb.lesen(glb_pfad)
    i = gb.suchen(j, knoten)
    return gb.schreiben(ziel, gb.nur_unterbaum(j, i), b)


# ---------------------------------------------------------------------------------------------------------------------
# Neue Version über Blender

def _vorschau(glb: Path, struktur_: dict, ordner: Path, oben: str) -> list[Path]:
    from core.motoren import blender
    out = []
    with tempfile.TemporaryDirectory(prefix="schaden_vorschau_") as tmp:
        for z in struktur_["zustaende"]:
            kopie = zustand_glb(glb, z["knoten"], Path(tmp) / f"{z['name']}.glb")
            if z["name"] == "intakt":
                erg = blender.ausfuehren("vorschau.py", kopie, ordner / "ansicht", "30,150", 768, oben)
            else:
                erg = blender.ausfuehren("vorschau.py", kopie, ordner / f"zustand_{z['name']}", "30", 768, oben)
            out += [Path(p) for p in erg["dateien"]]
    return out


def erzeugen(projekt: str, bereich: str, modell: str, spec: dict, quell_version: int | None = None,
             fortschritt=None) -> dict:
    """Spezifikation → neue Version: nimmt modell.glb und modell_lod*.glb der Quellversion (Standard: neueste),
    baut die Zustände mit ``werkzeuge/blender/schaden.py``, schreibt ``beilagen/zustaende.json``, Vorschaubilder
    je Zustand und das Manifest (Status abnahme). spec: {basis?, budget?, bruchkante?, zerstoert_zustand?,
    uebergaenge?, zustaende: [{name, seed, operationen: [...]}]} (siehe planung/technik/schaden.md)."""
    from core.dienste import _datei as d
    from core.dienste import glb as glb_info
    from core.dienste import projekte, versionen
    from core.motoren import blender

    def melde(t, a):
        if fortschritt:
            fortschritt(t, a)

    md = projekte.modell_pfad(projekt, bereich, modell)
    vs = projekte.versionen_liste(md)
    if not vs:
        raise FileNotFoundError(f"Modell {modell} hat noch keine Version")
    qn = int(quell_version or vs[-1])
    qdir = projekte.version_pfad(projekt, bereich, modell, qn)
    lods = lod_dateien(qdir)
    if "lod0" not in lods:
        raise FileNotFoundError(f"modell.glb fehlt in v{qn}")
    try:
        qman = versionen.manifest_lesen(qdir)
    except FileNotFoundError:
        qman = {}
    oben = spec.get("oben") or (qman.get("parameter") or {}).get("oben") or "+Y"
    n, vdir = projekte.neue_version(projekt, bereich, modell)
    try:
        with tempfile.TemporaryDirectory(prefix="schaden_") as tmp:
            s = dict(spec)
            s["eingabe"] = {k: str(v) for k, v in lods.items()}
            s["ausgabe"] = str(Path(tmp) / "aus")
            s["oben"] = oben
            sp = Path(tmp) / "spec.json"
            sp.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
            melde("Schadenszustände werden in Blender gebaut …", 0.1)
            erg = blender.ausfuehren("schaden.py", sp, timeout=3600)
            for lod, p in lods.items():
                d.kopieren(Path(tmp) / "aus" / p.name, vdir / p.name)
        melde("Zustände werden vermessen …", 0.7)
        beilage = beilage_schreiben(vdir, spec.get("uebergaenge"))
        st = lesen(vdir / "modell.glb")
        melde("Vorschaubilder je Zustand …", 0.8)
        (vdir / "vorschau").mkdir(exist_ok=True)
        _vorschau(vdir / "modell.glb", st, vdir / "vorschau", oben)
        pr = version_pruefen(vdir, spec.get("budget"))
    except BaseException:
        shutil.rmtree(vdir, ignore_errors=True)
        raise
    gi = glb_info.info(vdir / "modell.glb")
    man = {k: v for k, v in qman.items() if k not in ("dateien", "status", "erstellt", "version", "hinweise")}
    man.update({
        "modell": modell, "version": n, "quelle": "schaden", "erstellt": d.jetzt(), "quell_version": qn,
        "dreiecke": gi["dreiecke"], "surfaces": gi.get("surfaces"), "masse_m": gi["masse"],
        "materialien": gi["materialien"],
        "schaden": {"spec": {k: v for k, v in spec.items() if k not in ("eingabe", "ausgabe")},
                    "budget": spec.get("budget"), "zustaende": [z["name"] for z in st["zustaende"]],
                    "pruefung": {"ok": pr["ok"], "fehler": pr["fehler"], "hinweise": pr["hinweise"]}},
        "hinweise": [f"Schadenszustände aus v{qn}: " + ", ".join(z["name"] for z in st["zustaende"][1:])]
                    + [str(h) for h in (erg.get("hinweise") or [])] + pr["fehler"] + pr["hinweise"],
        "dateien": {p.name: d.sha256_datei(p) for p in sorted(vdir.glob("modell*.glb"))}
                   | {"beilagen/zustaende.json": d.sha256_datei(beilage)},
        "status": "abnahme",
    })
    versionen.manifest_schreiben(vdir, man)
    melde("Fertig", 1.0)
    return {"version": n, "pfad": str(vdir), "zustaende": [z["name"] for z in st["zustaende"]],
            "pruefung": pr, "blender": erg}


__all__ = ["struktur", "lesen", "lod_dateien", "messen", "json_schreiben", "beilage_schreiben", "pruefen",
           "version_pruefen", "pruefpunkte", "chips", "zustand_glb", "erzeugen", "hat_zustaende", "durchdringung",
           "ZUSTAENDE", "ALLE"]
