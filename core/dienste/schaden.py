"""Schadenszustände eines Modells (intakt, beschaedigt, eingedrueckt, umgeknickt, platt, zerbrochen) – lesen,
vermessen, ``beilagen/zustaende.json`` schreiben und prüfen, Einträge für die Prüfliste, Chips für die 3D-Ansicht,
neue Version über das Blender-Werkzeug ``werkzeuge/blender/schaden.py``. Rechnet nur mit numpy (kein Qt, kein bpy).

Format (verbindlich): planung/technik/schadenszustaende_format.md. Kurz:
* Basisknoten ``<name>`` = intakt (sichtbar, ``extras.zustand = "intakt"``),
* Geschwister ``<name>_<zustand>`` (ausgeblendet über KHR_node_visibility, ``extras.zustand``),
* ``<name>_zerstoert`` bleibt als kompatibler Endzustand (``extras.zerstoert = true`` und ``extras.zustand``),
* Bruchstücke ``<name>_zerbrochen/Bruch_01 …`` mit ``extras.bruchstueck`` und ``extras.masse_anteil`` (Summe 1).
* Zusatz-Gruppen (``extras.zusatz = true`` bzw. ``extras.wirkung = "zusaetzlich"``): Der Zustandsknoten kommt zum
  sichtbaren Modell **dazu** statt es zu ersetzen (z. B. ein Schadensnetz mit Dellen und Einschüssen unter dem Körper,
  der Körper bleibt sichtbar). Die Basis darf dann ein leerer Knoten sein. Hülle, Boden und Budget eines solchen
  Zustands gelten für das ganze sichtbare Modell (Basis plus Zusatz).
* Modellspezifische Zustandsnamen sind erlaubt (z. B. aus / aktiv / beschaedigt / zerstoert, Standard „aus“): Der
  Grundzustand kommt aus ``zustaende.json`` (``grundzustand``/``standard``/``default``) bzw. vom sichtbaren
  Basisknoten; mehrere Gruppen ``<basis>`` + ``<basis>_<zustand>`` bilden zusammen einen Zustand.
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


def ist_zusatz(n: dict) -> bool:
    """Ist der Knoten ein Zusatz (kommt zum sichtbaren Modell dazu, ersetzt nichts)? ``extras.zusatz = true`` oder
    ``extras.wirkung = "zusaetzlich"``."""
    e = _extras(n)
    return e.get("zusatz") is True or e.get("wirkung") == "zusaetzlich"


def _zustand_aus_name(basis: str, name: str, erlaubt=None) -> str | None:
    if not name.startswith(basis + "_"):
        return None
    rest = name[len(basis) + 1:]
    return rest if rest in (erlaubt if erlaubt is not None else set(ZUSTAENDE) | {"zerstoert"}) else None


_GRUND_SCHLUESSEL = ("grundzustand", "standard", "default")


def _grund_aus(d) -> str | None:
    """Grundzustand aus einem Wörterbuch (zustaende.json bzw. extras): grundzustand | standard | default, auch unter
    ``zusatz`` oder ``knetomati``; sonst ein Eintrag der Zustandsliste mit ``standard``/``default`` = true."""
    if not isinstance(d, dict):
        return None
    for quelle in (d, d.get("zusatz"), d.get("knetomati")):
        if isinstance(quelle, dict):
            for k in _GRUND_SCHLUESSEL:
                if isinstance(quelle.get(k), str) and quelle[k].strip():
                    return quelle[k].strip()
            for z in quelle.get("zustaende") or []:
                if isinstance(z, dict) and isinstance(z.get("name"), str) and any(z.get(k) is True for k in _GRUND_SCHLUESSEL):
                    return z["name"]
    return None


def _extras_quellen(j: dict) -> list[dict]:
    qs = [_extras(j.get("asset") or {})]
    for s in j.get("scenes") or []:
        qs.append(_extras(s))
    return [q for q in qs if q]


def _erklaerte_namen(j: dict, daten: dict | None) -> set[str]:
    """Zustandsnamen, die das Modell selbst erklärt: Einträge in zustaende.json und ``extras.zustaende`` (Szene/Asset,
    auch unter ``extras.knetomati``)."""
    out = set()
    listen = [(daten or {}).get("zustaende")] if isinstance(daten, dict) else []
    for q in _extras_quellen(j):
        listen += [q.get("zustaende"), (q.get("knetomati") or {}).get("zustaende") if isinstance(q.get("knetomati"), dict) else None]
    for liste in listen:
        for z in liste or []:
            name = z.get("name") if isinstance(z, dict) else z
            if isinstance(name, str) and name.strip():
                out.add(name.strip())
    return out


def grundzustand(j: dict, daten: dict | None = None) -> str:
    """Name des Grundzustands (Standard, sichtbar ohne Umschalten): aus ``zustaende.json`` (grundzustand/standard/
    default), sonst „intakt“, wenn ein Knoten ``extras.zustand = "intakt"`` trägt, sonst aus den Szenen-extras, sonst
    ``extras.zustand`` des sichtbaren Basisknotens (ein Knoten mit ausgeblendeten Geschwistern ``<name>_<x>``),
    sonst „intakt“."""
    g = _grund_aus(daten)
    if g:
        return g
    nodes = j.get("nodes", [])
    if any(_extras(n).get("zustand") == "intakt" for n in nodes):
        return "intakt"
    for q in _extras_quellen(j):
        g = _grund_aus(q)
        if g:
            return g
    e = gb.eltern(j)
    wurzeln = gb.wurzeln(j)
    for i, n in enumerate(nodes):
        z, name = _extras(n).get("zustand"), n.get("name") or ""
        if not isinstance(z, str) or not name or gb.ausgeblendet(n):
            continue
        geschw = nodes[e[i]].get("children", []) if i in e else wurzeln
        for k in geschw:
            nk = nodes[k]
            if k != i and (nk.get("name") or "").startswith(name + "_") and gb.ausgeblendet(nk) \
                    and _extras(nk).get("zustand") != z:
                return z
    return "intakt"


def struktur(j: dict, daten: dict | None = None) -> dict | None:
    """Zustände aus dem GLB-JSON: {basis: {name, pfad, index}, grundzustand, zustaende: [{name, knoten, index, sichtbar,
    zerstoert, bruchstuecke: [{knoten, index, masse_anteil}], knoten_alle, indizes}], gruppen: [{basis, pfad,
    zustaende: {name: index}, knoten: [(name, index)]}]} oder None, wenn das Modell keine Schadenszustände hat.

    Der erste Eintrag ist der Grundzustand (``grundzustand``; Standard „intakt“, modellspezifisch z. B. „aus“ – aus
    ``daten`` = zustaende.json bzw. vom sichtbaren Basisknoten). Eine **Gruppe** ist ein Basisknoten ``<name>`` mit
    Geschwistern ``<name>_<zustand>``; ein Modell kann mehrere Gruppen haben (z. B. ``Body`` und ``Mast_zerstoert``),
    auch verschachtelt. Ein Zustand fasst die Knoten aller Gruppen zusammen (``knoten_alle``); ``knoten`` ist der aus
    der Hauptgruppe (Basis mit ``extras.zustand`` = Grundzustand), sonst der erste. Gültige Zustandsnamen: die Liste
    ``ZUSTAENDE``, „zerstoert“ und alle Namen, die das Modell erklärt (zustaende.json, ``extras.zustaende``)."""
    nodes = j.get("nodes", [])
    e = gb.eltern(j)
    ps = {i: p for p, i in gb.pfade(j).items()}
    grund = grundzustand(j, daten)
    erlaubt = (set(ZUSTAENDE) | {"zerstoert"} | _erklaerte_namen(j, daten)) - {grund}

    def geschwister(i):
        if i in e:
            return nodes[e[i]].get("children", [])
        return gb.wurzeln(j)

    def zustand_von(bname: str, k: int) -> tuple[str | None, bool]:
        n = nodes[k]
        ex = _extras(n)
        aus_name = _zustand_aus_name(bname, n.get("name") or "", erlaubt)
        zerstoert = aus_name == "zerstoert" or ex.get("zerstoert") is True
        name = ex.get("zustand") if ex.get("zustand") in erlaubt else aus_name
        if zerstoert and (name is None or name == "zerstoert") and ex.get("zustand") not in erlaubt:
            name = "zerstoert"                # alter Endzustand ohne extras.zustand (wird beim Prüfen gemeldet)
        return name, bool(zerstoert)

    # Gruppen: Basisknoten (extras.zustand fehlt oder = Grundzustand) mit Geschwistern <name>_<zustand>
    gruppen = []
    for i, n in enumerate(nodes):
        bname = n.get("name") or ""
        if not bname or i not in ps or _extras(n).get("zustand") in erlaubt:
            continue
        eintraege = []
        for k in geschwister(i):
            if k == i or not (nodes[k].get("name") or "").startswith(bname + "_"):
                continue
            name, zerst = zustand_von(bname, k)
            if name is not None:
                eintraege.append((name, k, zerst))
        if eintraege or _extras(n).get("zustand") == grund:
            gruppen.append({"basis": i, "eintraege": eintraege})
    gruppen = [g for g in gruppen if g["basis"] not in {k for h in gruppen for _n, k, _z in h["eintraege"]}]
    if not gruppen:
        return None
    haupt = next((g for g in gruppen if _extras(nodes[g["basis"]]).get("zustand") == grund), gruppen[0])
    gruppen.remove(haupt)
    gruppen.insert(0, haupt)
    belegt = {k for g in gruppen for _n, k, _z in g["eintraege"]}
    # Geschwister der Hauptbasis mit gültigem extras.zustand, aber fremdem Namen (Namensfehler wird gemeldet)
    b0 = haupt["basis"]
    for k in geschwister(b0):
        if k != b0 and k not in belegt and _extras(nodes[k]).get("zustand") in erlaubt \
                and not any(k == g["basis"] for g in gruppen):
            haupt["eintraege"].append((_extras(nodes[k])["zustand"], k, _extras(nodes[k]).get("zerstoert") is True))
    haupt["eintraege"].sort(key=lambda t: geschwister(b0).index(t[1]))

    def bruch(k):
        out = []
        for c in sorted(gb.unterbaum(j, k)[1:]):
            cx = _extras(nodes[c])
            if cx.get("bruchstueck"):
                out.append({"knoten": ps[c], "index": c, "masse_anteil": cx.get("masse_anteil")})
        return out

    bname0 = nodes[b0].get("name") or ""
    zs = [{"name": grund, "knoten": ps[b0], "index": b0, "sichtbar": not gb.ausgeblendet(nodes[b0]),
           "zerstoert": False, "bruchstuecke": [], "extras_zustand": _extras(nodes[b0]).get("zustand"),
           "knoten_alle": [ps[g["basis"]] for g in gruppen], "indizes": [g["basis"] for g in gruppen],
           "zusatz": False}]
    nach_name = {}
    for g in gruppen:
        for name, k, zerst in g["eintraege"]:
            z = nach_name.get(name)             # gleicher Name in mehreren Gruppen = ein Zustand
            if z is None:
                z = {"name": name, "knoten": ps[k], "index": k, "sichtbar": not gb.ausgeblendet(nodes[k]),
                     "zerstoert": zerst, "bruchstuecke": [], "extras_zustand": _extras(nodes[k]).get("zustand"),
                     "knoten_alle": [], "indizes": [], "zusatz": False}
                zs.append(z)
                nach_name[name] = z
            z["knoten_alle"].append(ps[k])
            z["indizes"].append(k)
            z["zusatz"] = z["zusatz"] or ist_zusatz(nodes[k])
            z["bruchstuecke"] += bruch(k)
    aus_gruppen = [{"basis": g["basis"], "pfad": ps[g["basis"]],
                    "zustaende": {n: k for n, k, _z in reversed(g["eintraege"])},
                    "knoten": [(n, k) for n, k, _z in g["eintraege"]],
                    "zerstoert": {k: z for _n, k, z in g["eintraege"]},
                    "zusatz": ist_zusatz(nodes[g["basis"]]) or any(ist_zusatz(nodes[k]) for _n, k, _z in g["eintraege"])}
                   for g in gruppen]
    return {"basis": {"name": bname0, "pfad": ps[b0], "index": b0}, "grundzustand": grund, "zustaende": zs,
            "gruppen": aus_gruppen}


def zustand_knoten(j: dict, s: dict, name: str) -> list[int]:
    """Knoten, die im Zustand ``name`` sichtbar sind und zu einer Zustandsgruppe gehören (Basis- oder Zustandsknoten
    samt Unterbaum): je Gruppe ``<basis>_<name>`` statt der Basis, ohne diesen Zustandsknoten die Basis; andere
    Zustandsknoten aus. Was sonst per KHR_node_visibility ausgeblendet ist, bleibt aus. Immer sichtbare Teile
    außerhalb der Gruppen (Fundament, Marker …) zählen nicht mit. Hat das Modell eine Zusatz-Gruppe, zählt das ganze
    sichtbare Modell (Basis plus Zusatz), siehe ``modell_knoten``."""
    if any(g.get("zusatz") for g in s["gruppen"]):
        return modell_knoten(j, s, name)
    relevant = set()
    for g in s["gruppen"]:
        for k in [g["basis"]] + [k for _n, k in g["knoten"]]:
            relevant |= set(gb.unterbaum(j, k))
    return [i for i in modell_knoten(j, s, name) if i in relevant]


def zustand_dreiecke(j: dict, s: dict, name: str) -> int:
    """Dreiecke eines Zustands wie in ``zustaende.json`` (und im Prüfstand): je Gruppe der gezeigte Knoten
    (``<basis>_<name>``, sonst die Basis) samt Unterbaum. Für ein Modell mit einer Gruppe ist das genau der
    Zustandsknoten. Mit einer Zusatz-Gruppe: das ganze sichtbare Modell (Budget je sichtbarem Zustand)."""
    if any(g.get("zusatz") for g in s["gruppen"]):
        return _tri_zahl(j, modell_knoten(j, s, name))
    n = 0
    for g in s["gruppen"]:
        n += _tri_zahl(j, gb.unterbaum(j, g["zustaende"].get(name, g["basis"])))
    return n


def modell_knoten(j: dict, s: dict, name: str) -> list[int]:
    """Alle Knoten, die im Zustand ``name`` sichtbar sind – das ganze Modell samt immer sichtbarer Teile."""
    nodes = j.get("nodes", [])
    an, aus = set(), set()
    for g in s["gruppen"]:
        zeig = g["zustaende"].get(name, g["basis"])
        an.add(zeig)
        aus |= ({g["basis"]} | {k for _n, k in g["knoten"]}) - {zeig}
    out, stapel = [], list(reversed(gb.wurzeln(j)))
    while stapel:
        i = stapel.pop()
        if i in aus or (i not in an and gb.ausgeblendet(nodes[i])):
            continue
        out.append(i)
        stapel += list(reversed(nodes[i].get("children", [])))
    return out


def lesen(glb_pfad, daten: dict | None = None) -> dict | None:
    """Zustände einer GLB-Datei (siehe ``struktur``). ``daten`` = zustaende.json (für den Grundzustand); fehlt sie,
    wird ``beilagen/zustaende.json`` neben der Datei gesucht."""
    j, _ = gb.lesen(glb_pfad)
    return struktur(j, daten if daten is not None else _beilage_neben(glb_pfad))


def _beilage_neben(glb_pfad) -> dict | None:
    p = Path(glb_pfad).parent / "beilagen" / "zustaende.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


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

_GEMESSEN = {"name", "knoten", "knoten_alle", "zerstoert", "zusatz", "wirkung", "haengt_an", "dreiecke", "huelle",
             "hoehe_max", "kollision", "bruchstuecke"}


def messen(lods: dict[str, Path], uebergaenge: list[dict] | None = None, vorlage: dict | None = None) -> dict:
    """Inhalt von ``zustaende.json`` aus den GLBs je Detailstufe ({"lod0": pfad, …}). Hülle, Höhe, Kollisionsvorschlag
    und Bruchstücke kommen aus lod0, die Dreiecke aus jeder Stufe – je Zustand alle dann sichtbaren Knoten der
    Zustandsgruppen (siehe ``zustand_knoten``). ``vorlage`` = bisherige zustaende.json (liefert den Grundzustand)."""
    if "lod0" not in lods:
        raise ValueError("lod0 (modell.glb) fehlt")
    daten = {}
    for lod, pfad in lods.items():
        j, b = gb.lesen(pfad)
        s = struktur(j, vorlage)
        if s is None:
            raise ValueError(f"{Path(pfad).name}: keine Schadenszustände gefunden")
        daten[lod] = (j, b, s)
    j0, b0, s0 = daten["lod0"]
    w0 = gb.welt(j0)
    ursprung = w0[s0["basis"]["index"]][:3, 3]
    zs = []
    for z in s0["zustaende"]:
        knoten = zustand_knoten(j0, s0, z["name"])
        T = _dreiecke(j0, b0, knoten, w0)
        lo, hi = _huelle(T)
        e = {"name": z["name"], "knoten": z["knoten"]}
        if len(z["knoten_alle"]) > 1:
            e["knoten_alle"] = list(z["knoten_alle"])
        if z["zerstoert"]:
            e["zerstoert"] = True
        if z.get("zusatz"):
            e["zusatz"] = True
            e["wirkung"] = "zusaetzlich"
            eltern_pfade = sorted({k.rsplit("/", 1)[0] for k in z["knoten_alle"] if "/" in k})
            if eltern_pfade:
                e["haengt_an"] = eltern_pfade[0] if len(eltern_pfade) == 1 else eltern_pfade
        e["dreiecke"] = {}
        for lod, (j, _b, s) in daten.items():
            gleich = next((x for x in s["zustaende"] if x["knoten"] == z["knoten"]), None)
            e["dreiecke"][lod] = zustand_dreiecke(j, s, gleich["name"]) if gleich else None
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
        # Angaben aus der bisherigen Beilage, die hier nicht gemessen werden (z. B. ``bleibt_sichtbar`` bei einem
        # Zusatz oder ein ``tip``), bleiben erhalten
        alt = next((x for x in (vorlage or {}).get("zustaende") or [] if isinstance(x, dict) and x.get("name") == z["name"]), None)
        for k, v in (alt or {}).items():
            if k not in _GEMESSEN:
                e.setdefault(k, v)
        zs.append(e)
    grund = s0["grundzustand"]
    ue = uebergaenge if uebergaenge is not None else [
        {"von": grund, "nach": z["name"], "ausloeser": AUSLOESER.get(z["name"], "treffer")}
        for z in zs[1:] if z["name"] in ZUSTAENDE]
    out = {"format": FORMAT, "ursprung": _r(ursprung), "zustaende": zs, "uebergaenge": ue}
    if grund != "intakt":
        out["grundzustand"] = grund
    return out


def json_schreiben(ziel, daten: dict) -> Path:
    """Beilage schreiben. In einer schon abgelegten Version als Nachtrag (VS1: Schutz kurz aufheben, Prüfsumme im
    Manifest nachziehen; abgenommene Versionen verweigern)."""
    from core.dienste import versionsschutz
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with versionsschutz.nachtrag(ziel):
        ziel.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ziel


def beilage_schreiben(version_dir, uebergaenge: list[dict] | None = None) -> Path:
    """``beilagen/zustaende.json`` einer Version aus ihren GLBs schreiben (die Lieferung nimmt ``beilagen/`` mit)."""
    vd = Path(version_dir)
    return json_schreiben(vd / "beilagen" / "zustaende.json",
                          messen(lod_dateien(vd), uebergaenge, _beilage_neben(vd / "modell.glb")))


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
        geladen[lod] = (j, b, struktur(j, daten), gb.welt(j))
    if "lod0" not in geladen or geladen["lod0"][2] is None:
        return {"ok": None, "punkte": [_p("Zustände", None, "keine Schadenszustände im Modell")], "fehler": [],
                "hinweise": []}

    # 1) Aufbau: Namen, extras, Sichtbarkeit, alter Endzustand – je Gruppe (Basis + Geschwister <basis>_<zustand>)
    f_aufbau = []
    for lod, (j, _b, s, _w) in geladen.items():
        if s is None:
            f_aufbau.append(f"{lod}: keine Zustände")
            continue
        nodes = j["nodes"]
        ps = {i: p for p, i in gb.pfade(j).items()}
        grund = s["grundzustand"]
        erlaubt = (set(ZUSTAENDE) | {"zerstoert"} | _erklaerte_namen(j, daten)) - {grund}
        for g in s["gruppen"]:
            b = g["basis"]
            if b == s["basis"]["index"] and _extras(nodes[b]).get("zustand") != grund:
                f_aufbau.append(f"{lod}: {ps[b]} ohne extras.zustand = \"{grund}\"")
            if gb.ausgeblendet(nodes[b]):
                f_aufbau.append(f"{lod}: {grund} ({ps[b]}) ist ausgeblendet")
            bn = nodes[b].get("name") or ""
            for name, k in g["knoten"]:
                n = nodes[k]
                ex = _extras(n)
                if ex.get("zustand") not in erlaubt:
                    f_aufbau.append(f"{lod}: {ps[k]} ohne gültiges extras.zustand")
                if not gb.ausgeblendet(n):
                    f_aufbau.append(f"{lod}: {ps[k]} ist nicht ausgeblendet (KHR_node_visibility)")
                kname = n.get("name") or ""
                if g["zerstoert"].get(k):
                    if ex.get("zerstoert") is not True:
                        f_aufbau.append(f"{lod}: {kname} ohne extras.zerstoert = true")
                elif kname != f"{bn}_{name}":
                    f_aufbau.append(f"{lod}: Knoten „{kname}“ passt nicht zu Zustand „{name}“ (erwartet {bn}_{name})")
            namen = [x for x, _k in g["knoten"]]
            doppelt = sorted({x for x in namen if namen.count(x) > 1})
            if doppelt:
                f_aufbau.append(f"{lod}: Zustand doppelt: {', '.join(doppelt)}")
    # LODs gleich aufgebaut
    def _aufbau(s):
        return {z["name"]: (sorted(z["knoten_alle"]), sorted(f["knoten"] for f in z["bruchstuecke"]))
                for z in s["zustaende"]}
    s0 = geladen["lod0"][2]
    struktur0 = _aufbau(s0)
    for lod, (_j, _b, s, _w) in geladen.items():
        if lod == "lod0" or s is None:
            continue
        if _aufbau(s) != struktur0:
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
        ps = {i: p for p, i in gb.pfade(j).items()}
        lage = {}
        for g in s["gruppen"]:
            b = g["basis"]
            Mb = gb.lokal(j["nodes"][b])
            lage[ps[b]] = w[b][:3, 3]
            haupt = b == s["basis"]["index"]
            for _name, i in g["knoten"]:
                if e.get(i) != e.get(b):
                    f_urs.append(f"{lod}: {ps[i]} hängt nicht neben dem Basisknoten")
                # weitere Gruppen (bewegte Teile, Masten …) dürfen eine eigene Lage haben, z. B. ein abgestürzter
                # Balken mit anderem Drehpunkt; der Ursprung des Modells ist der der Hauptgruppe
                elif haupt and not np.allclose(gb.lokal(j["nodes"][i]), Mb, atol=TOL_URSPRUNG):
                    f_urs.append(f"{lod}: {ps[i]} hat einen anderen Ursprung als {s['grundzustand']}")
                lage[ps[i]] = w[i][:3, 3]
        for z in s["zustaende"]:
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
            n = zustand_dreiecke(j, s, z["name"])
            teile.append(f"{z['name']} {n}")
            if grenze and n > int(grenze):
                f_bud.append(f"{lod} {z['name']}: {n} > {grenze}")
        t_bud.append(f"{lod}: " + ", ".join(teile) + (f" (Budget {grenze})" if grenze else ""))
    ok_bud = (not f_bud) if budget else (None if not f_bud else False)
    punkte.append(_p("Zustände: Budget", ok_bud if budget else None,
                     ("; ".join(f_bud) + " | " if f_bud else "") + " · ".join(t_bud)
                     + ("" if budget else " – kein Budget je Stufe gefunden (Manifest lodN.budget, Auftrag "
                                          "max_dreiecke, projekt.toml [budgets])")))
    fehler += f_bud

    # 4) Boden, Bruchstücke, Wachsen (aus jeder Stufe; Wachsen nur lod0)
    f_boden, f_bruch, h_wachs = [], [], []
    for lod, (j, b, s, w) in geladen.items():
        if s is None:
            continue
        intakt_lo = intakt_hi = None
        grund = s["grundzustand"]
        for z in s["zustaende"]:
            T = _dreiecke(j, b, zustand_knoten(j, s, z["name"]), w)
            if not len(T):
                f_boden.append(f"{lod} {z['name']}: keine Geometrie")
                continue
            lo, hi = _huelle(T)
            # Größe: das ganze sichtbare Modell samt immer sichtbarer Teile (Fundament, Platte …); besteht das Modell
            # nur aus Basis und Zustandsknoten, ist das genau der Zustandsknoten
            m_lo, m_hi = _huelle(_dreiecke(j, b, modell_knoten(j, s, z["name"]), w))
            if z["name"] == grund:
                intakt_lo, intakt_hi = m_lo, m_hi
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
            if lod == "lod0" and intakt_lo is not None and z["name"] != grund:
                g_i = intakt_hi - intakt_lo
                g_z = m_hi - m_lo
                was = []
                if g_z[0] > g_i[0] + TOL_WACHSEN or g_z[2] > g_i[2] + TOL_WACHSEN:
                    was.append(f"Grundfläche {g_z[0]:.2f} × {g_z[2]:.2f} m ({grund} {g_i[0]:.2f} × {g_i[2]:.2f})")
                if g_z[1] > g_i[1] + TOL_WACHSEN:
                    was.append(f"Höhe {g_z[1]:.2f} m ({grund} {g_i[1]:.2f})")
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
            passt = set(z["knoten_alle"]) | {z["knoten"]} | {k.rsplit("/", 1)[-1] for k in z["knoten_alle"]}
            if e.get("knoten") not in passt:
                f.append(f"{name}: knoten {e.get('knoten')} ≠ {z['knoten']}")
            n = zustand_dreiecke(j, s, name)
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
            if bool(e.get("zusatz") or e.get("wirkung") == "zusaetzlich") != bool(z.get("zusatz")):
                f.append(f"{name}: zusatz-Kennung in zustaende.json passt nicht zum GLB")
            soll_z = e["zerstoert"] if "zerstoert" in e else name == "zerstoert"   # „zerstoert“ ist Endzustand
            if bool(soll_z) != bool(z["zerstoert"]):
                f.append(f"{name}: zerstoert-Kennung in zustaende.json passt nicht")
    for z in daten.get("zustaende", []):
        for k in z.get("kollision") or []:
            if len(k.get("mitte", [])) != 3 or len(k.get("groesse", [])) != 3:
                f.append(f"{z.get('name')}: kollision braucht mitte und groesse (je 3 Werte)")
    return sorted(set(f), key=f.index)


# PW1: Budget je LOD-Stufe aus den Angaben der Version ----------------------------------------------------------------
_QUELLE_TEXT = {"angegeben": "Angabe", "schaden": "Manifest schaden.budget", "manifest_lod": "Manifest",
                "manifest_budget": "Manifest budget", "auftrag": "Auftrag max_dreiecke",
                "export": "Manifest export.max_dreiecke", "projekt": "projekt.toml [budgets]"}
_BUDGET_SPEICHER: dict = {}                # (Version, Angabe, Manifest-Stand) -> (Zeit, Ergebnis); 10 s gültig


def _zahl_budget(v) -> int | None:
    if isinstance(v, bool):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def budget_der_version(version_dir, budget: dict | None = None) -> tuple[dict, dict]:
    """Dreiecks-Budget je LOD-Stufe einer Version und woher es kommt: ({"lod0": 22000, "lod1": 10000, …},
    {"lod0": "Auftrag max_dreiecke", …}). Je Stufe gilt die erste Angabe in dieser Reihenfolge:

    1. ``budget`` (Angabe beim Aufruf, z. B. {"lod0": 1450}),
    2. Manifest ``schaden.budget`` ({"lod0": …, "lod1": …}),
    3. Manifest je Stufe: ``lod1.budget``, ``lod2.budget`` … (auch ``lod0.budget``),
    4. Manifest ``budget``: {nah, mittel, fern} (nah = lod0, mittel = lod1, fern = letzte Stufe), Liste je Stufe
       oder eine Zahl (lod0),
    5. nur lod0: Auftrag ``max_dreiecke`` (der Auftrag, der die Version gebaut hat, sonst der führende des Modells),
       dann Manifest ``parameter.export.max_dreiecke`` (Baugruppe), dann ``projekt.toml`` ``[budgets]`` des Bereichs."""
    import time
    vd = Path(version_dir)
    schl = (str(vd), json.dumps(budget, sort_keys=True, default=str), _datei_stand(vd / "manifest.json"))
    jetzt = time.monotonic()
    if schl in _BUDGET_SPEICHER and jetzt - _BUDGET_SPEICHER[schl][0] < 10.0:
        b, q = _BUDGET_SPEICHER[schl][1]
        return dict(b), dict(q)
    lods = list(lod_dateien(vd)) or ["lod0"]
    out: dict[str, int] = {}
    quelle: dict[str, str] = {}

    def setze(lod, wert, q):
        n = _zahl_budget(wert)
        if n and lod not in out:
            out[lod] = n
            quelle[lod] = _QUELLE_TEXT[q]

    for lod, v in (budget or {}).items():
        setze(str(lod), v, "angegeben")
    try:
        from core.dienste import versionen
        man = versionen.manifest_lesen(vd)
    except (FileNotFoundError, ValueError, OSError):
        man = {}
    for lod, v in ((man.get("schaden") or {}).get("budget") or {}).items():
        setze(str(lod), v, "schaden")
    for lod in lods:
        if isinstance(man.get(lod), dict):
            setze(lod, man[lod].get("budget"), "manifest_lod")
    mb = man.get("budget")
    if isinstance(mb, dict):
        setze("lod0", mb.get("nah"), "manifest_budget")
        if "mittel" in mb:
            setze("lod1", mb.get("mittel"), "manifest_budget")
        if len(lods) > 1:
            setze(lods[-1], mb.get("fern"), "manifest_budget")
    elif isinstance(mb, list):
        for i, v in enumerate(mb):
            setze(f"lod{i}", v, "manifest_budget")
    elif mb is not None:
        setze("lod0", mb, "manifest_budget")
    im_projekt = vd.parent.name == "versionen" and len(vd.parents) > 4 and vd.parents[3].name == "bereiche"
    if "lod0" not in out and im_projekt:
        modell, bereich, pdir = vd.parent.parent.name, vd.parents[2].name, vd.parents[4]
        try:
            from core.dienste import auftraege, projekte
            if projekte.projekt_pfad(pdir.name).resolve() == pdir.resolve():
                m = re.match(r"v(\d+)$", vd.name)
                aid = auftraege.auftrag_der_version(pdir.name, modell, int(m.group(1)) if m else None, man)
                a = (auftraege.verfolgen(pdir.name, aid) if aid else None) or \
                    auftraege.fuehrender(pdir.name, bereich, modell)
                setze("lod0", (a or {}).get("max_dreiecke"), "auftrag")
        except (FileNotFoundError, ValueError, OSError):
            pass
    setze("lod0", ((man.get("parameter") or {}).get("export") or {}).get("max_dreiecke"), "export")
    if "lod0" not in out and im_projekt and (vd.parents[4] / "projekt.toml").is_file():
        try:
            import tomllib
            with open(vd.parents[4] / "projekt.toml", "rb") as f:
                setze("lod0", (tomllib.load(f).get("budgets") or {}).get(vd.parents[2].name), "projekt")
        except (OSError, ValueError):
            pass
    if len(_BUDGET_SPEICHER) > 300:
        _BUDGET_SPEICHER.clear()
    _BUDGET_SPEICHER[schl] = (jetzt, (dict(out), dict(quelle)))
    return out, quelle


_PRUEF_SPEICHER: dict = {}                 # CH1: (Version, Budget, Dateistände) -> Ergebnis von version_pruefen


def _datei_stand(p: Path):
    try:
        st = p.stat()
        return (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return None


def version_pruefen(version_dir, budget: dict | None = None) -> dict:
    """``pruefen`` für eine Version: GLBs je Stufe, ``beilagen/zustaende.json``, Budget aus dem Manifest
    (``schaden.budget``) bzw. ``budget``.

    CH1: Das Ergebnis wird gemerkt, solange sich GLBs, ``zustaende.json``, Manifest und Budget nicht ändern – die
    Geometrieprüfung kostete in „Entscheiden“ bei jeder Datenänderung ~40 ms je Kachel."""
    import copy
    vd = Path(version_dir)
    budget, quelle = budget_der_version(vd, budget)       # PW1: Budget je Stufe (Manifest, Auftrag, projekt.toml)
    lods = lod_dateien(vd)
    schl = (str(vd), json.dumps([budget, quelle], sort_keys=True, default=str),
            tuple((k, str(v), _datei_stand(v)) for k, v in lods.items()),
            _datei_stand(vd / "beilagen" / "zustaende.json"), _datei_stand(vd / "manifest.json"))
    if schl in _PRUEF_SPEICHER:
        return copy.deepcopy(_PRUEF_SPEICHER[schl])
    erg = _version_pruefen(vd, budget or None, lods, quelle)
    erg["budget"] = {"je_stufe": budget, "quelle": quelle}
    if len(_PRUEF_SPEICHER) > 300:
        _PRUEF_SPEICHER.clear()
    _PRUEF_SPEICHER[schl] = copy.deepcopy(erg)
    return erg


def _version_pruefen(vd: Path, budget, lods, quelle: dict | None = None) -> dict:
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
    erg = pruefen(lods, daten, budget)
    for p in erg.get("punkte", []):                # PW1: Quelle des Budgets im Text nennen
        if p.get("punkt") == "Zustände: Budget" and budget and quelle:
            teile = p["text"].split(" · ")
            for i, t in enumerate(teile):
                for lod, q in quelle.items():
                    alt = f"(Budget {budget.get(lod)})"
                    if lod in budget and (t.startswith(f"{lod}: ") or f" | {lod}: " in t) and t.endswith(alt):
                        teile[i] = t[: -len(alt)] + f"(Budget {budget[lod]} aus {q})"
            p["text"] = " · ".join(teile)
    return erg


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
    # PW1: Angaben der Version (Manifest je Stufe, Auftrag …) gehen vor; budget_lod0 (Prüfliste) ergänzt lod0
    budget = None
    try:
        b, _q = budget_der_version(vd)
        if "lod0" not in b and _zahl_budget(budget_lod0):
            budget = {"lod0": int(budget_lod0)}
    except Exception:  # noqa: BLE001
        budget = {"lod0": int(budget_lod0)} if _zahl_budget(budget_lod0) else None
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
    „Ruhe“ (Grundzustand, z. B. intakt oder aus) = Basisknoten sichtbar, alle Zustandsknoten unsichtbar. Bei mehreren
    Gruppen steht in ``zeigen`` je Gruppe der Zustandsknoten bzw. – ohne ihn – die Basis."""
    try:
        s = lesen(glb_pfad)
    except (OSError, ValueError):
        return []
    if not s:
        return []
    ps = {g["basis"]: g["pfad"] for g in s["gruppen"]}
    for z in s["zustaende"]:
        for k, p in zip(z["indizes"], z["knoten_alle"]):
            ps[k] = p
    out = []
    for z in s["zustaende"][1:]:
        name = z["name"] or "zerstoert"
        text = TEXTE.get(name) or ("Zerstört" if name == "zerstoert" else name.replace("_", " ").capitalize())
        zeigen, verbergen = [], []
        for g in s["gruppen"]:
            zeig = g["zustaende"].get(name, g["basis"])
            for k in [g["basis"]] + [k for _n, k in g["knoten"]]:
                (zeigen if k == zeig else verbergen).append(ps[k])
        tip = f"Schadenszustand „{text}“: Knoten {z['knoten']}"
        if z["zerstoert"]:
            tip += " (alte Zerstört-Fassung)"
        if z["bruchstuecke"]:
            tip += f", {len(z['bruchstuecke'])} Bruchstücke"
        out.append({"id": f"schaden:{name}", "name": text, "art": "schaden", "zustand": name, "knoten": z["knoten"],
                    "basis": s["basis"]["pfad"], "zeigen": zeigen,
                    "verbergen": verbergen, "zerstoert": z["zerstoert"],
                    "bruchstuecke": [f["knoten"] for f in z["bruchstuecke"]], "abspielen": None,
                    "abweichung": 0.0, "tip": tip + "."})
    return out


def zustand_glb(glb_pfad, knoten: str, ziel) -> Path:
    """Kopie der GLB, in der nur der Zustandsknoten ``knoten`` (samt Vorfahren) übrig und sichtbar ist – für
    Vorschaubilder mit Blender (der Import kennt KHR_node_visibility nicht und zeigte sonst alles übereinander).
    Bei einem Zusatz-Knoten bleibt das ganze sichtbare Modell und der Zusatz kommt dazu."""
    j, b = gb.lesen(glb_pfad)
    i = gb.suchen(j, knoten)
    if ist_zusatz(j["nodes"][i]):
        # Zusatz: das ganze Modell im Grundzustand plus diesen Knoten (der Körper bleibt sichtbar)
        import copy
        j = copy.deepcopy(j)
        gb.sichtbarkeit_setzen(j, i, True)
        return gb.schreiben(ziel, gb.ohne_ausgeblendete(j) or j, b)
    return gb.schreiben(ziel, gb.nur_unterbaum(j, i), b)


# ---------------------------------------------------------------------------------------------------------------------
# Neue Version über Blender

def _vorschau(glb: Path, struktur_: dict, ordner: Path, oben: str) -> list[Path]:
    from core.motoren import blender
    out = []
    with tempfile.TemporaryDirectory(prefix="schaden_vorschau_") as tmp:
        for z in struktur_["zustaende"]:
            kopie = zustand_glb(glb, z["knoten"], Path(tmp) / f"{z['name']}.glb")
            if z is struktur_["zustaende"][0]:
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
        from core.dienste import versionsschutz
        versionsschutz.nur_unfertige_entfernen(vdir)   # VS1: nie eine schon abgelegte Version löschen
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


__all__ = ["ist_zusatz", "struktur", "grundzustand", "zustand_knoten", "zustand_dreiecke", "modell_knoten", "lesen", "lod_dateien", "messen", "json_schreiben", "beilage_schreiben", "pruefen",
           "version_pruefen", "pruefpunkte", "chips", "zustand_glb", "erzeugen", "hat_zustaende", "durchdringung",
           "ZUSTAENDE", "ALLE"]
