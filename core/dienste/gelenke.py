"""Gelenke und Bewegungen eines Modells lesen und prüfen (numpy, ohne Blender, ohne Qt).

Quellen, in dieser Reihenfolge:
1. GLB-Knoten mit ``extras.knetomati.beweglich`` (Baugruppen-Export „gelenke: im_teil“) oder Gelenk-Knoten mit
   ``extras.knetomati.gelenk_fuer`` (Export „eigener_knoten“). Achse und Drehpunkt sind in Dateikoordinaten
   (Ruhestellung), Grenzen bei Drehungen in Grad, bei Schienen in Metern.
2. ``teile.json`` neben der GLB (Teileliste der Baugruppe): bewegliche Teile, die in der GLB nicht beschrieben sind.
3. Skelett (glTF-Skins): jeder Knochen ist ein Gelenk ohne feste Achse und ohne Grenzen.
4. Sockel mit ``extras.yaw_min_deg/yaw_max_deg`` bzw. ``pitch_min_deg/pitch_max_deg`` (z. B. Geschützstationen):
   Drehung um die eigene +Y bzw. +X, Grenzen aus den extras.
5. Teile, die nur in Clips bewegt werden: Achse und Bereich aus den Clips abgeleitet (``quelle = "clip"``).

Dazu die Animations-Clips (Name, Dauer, bewegte Knoten). ``gelenk_pruefen`` und ``clip_pruefen`` messen, ob sich
Teile beim Bewegen durchdringen (über ``freilauf``). Für geskinnte Figuren gibt es noch keine Durchdringungsprüfung.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from core.dienste import freilauf as fl
from core.dienste import glb as glb_info
from core.dienste import glb_geometrie as gg

ART_EINHEIT = {"drehen": "grad", "scharnier": "grad", "schiene": "m", "knochen": "grad"}
VOLLKREIS = (-180.0, 180.0)        # Schieberbereich für Drehteile ohne Grenzen (z. B. Räder, Turm)


# ---------------------------------------------------------------------------------------------------------------------
# Hilfen

def _eltern(nodes: list[dict]) -> dict[int, int]:
    return {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}


def ist_kollision(name: str, extras: dict | None = None) -> bool:
    """Kollisionskörper (Godot-Suffixe, „…_Kollision“, extras.knetomati.kollision_fuer) – wie im 3D-Viewer."""
    n = (name or "").lower()
    if n.endswith(("-col", "-colonly", "-convcol", "-convcolonly")) or "_kollision" in n or glb_info.nur_kollision(name):
        return True
    return bool(((extras or {}).get("knetomati") or {}).get("kollision_fuer"))


def _vektor(v, n=3):
    try:
        out = [float(x) for x in v][:n]
        return out if len(out) == n and all(math.isfinite(x) for x in out) else None
    except (TypeError, ValueError):
        return None


def _norm(a):
    a = np.asarray(a, float)
    ln = float(np.linalg.norm(a))
    return (a / ln).round(6).tolist() if ln > 1e-12 else None


def _achsname(a) -> str:
    """„X“, „−Y“ … für Hauptachsen, sonst die Zahlen."""
    if a is None:
        return "frei"
    for i, n in enumerate("XYZ"):
        e = [0.0, 0.0, 0.0]
        e[i] = 1.0
        if np.allclose(a, e, atol=1e-4):
            return n
        e[i] = -1.0
        if np.allclose(a, e, atol=1e-4):
            return "−" + n
    return "(" + ", ".join(f"{x:.2f}" for x in a) + ")"


# ---------------------------------------------------------------------------------------------------------------------
# Gelenke lesen

def _abhaengig(extras: dict, eltern_gelenk: str | None) -> dict | None:
    """Untergrenze, die vom Winkel des Elterngelenks abhängt (extras.senkung_grenzen: je_grad_min_rad, 0 … 359°)."""
    sg = extras.get("senkung_grenzen")
    if not isinstance(sg, dict):
        return None
    je = sg.get("je_grad_min_rad")
    if not isinstance(je, list) or len(je) < 2:
        return None
    try:
        werte = [round(math.degrees(float(x)), 4) for x in je]
    except (TypeError, ValueError):
        return None
    out = {"art": "untergrenze_je_grad", "von": eltern_gelenk, "je_grad_min": werte,
           "bedeutung": str(sg.get("bedeutung") or ""), "luft_m": sg.get("luft_m")}
    if sg.get("max_rad") is not None:
        out["max"] = round(math.degrees(float(sg["max_rad"])), 4)
    return out


def _folgt_setzen(e: dict, extras: dict) -> None:
    """``extras.folgt`` (bzw. ``extras.knetomati.folgt``): Das Gelenk folgt einem anderen (z. B. Hydraulikzylinder
    TipRam/TipRamRod folgen der Mulde CargoBin). ``partner`` nennt das Gegenstück, auf dessen Drehpunkt es zielt."""
    kn = extras.get("knetomati") if isinstance(extras.get("knetomati"), dict) else {}
    for k in ("folgt", "partner"):
        v = extras.get(k, kn.get(k))
        if isinstance(v, str) and v.strip():
            e[k] = v.strip()


def untergrenze_bei(gelenk: dict, eltern_winkel: float) -> float | None:
    """Abhängige Untergrenze des Gelenks bei diesem Winkel des Elterngelenks (Grad) – oder None."""
    ab = gelenk.get("abhaengig") or {}
    je = ab.get("je_grad_min") or []
    if not je:
        return None
    return je[int(math.floor(eltern_winkel)) % len(je)]


def lesen(glb_pfad, teile_json=None, aus_clips: bool = True) -> dict:
    """Alle Gelenke und Clips einer GLB.

    Rückgabe: {gelenke: [{name, knoten, pfad, art, einheit, achse, achse_text, punkt, grenzen, eltern_teil,
    eltern_gelenk, quelle, grenzen_quelle, abhaengig?}], clips: [{name, dauer_s, kanaele, knoten}], figur, knochen}.
    ``knoten`` ist der Knoten, der sich bewegt (Name; bei doppelten Namen in der Datei der Pfad „A/B“).
    ``quelle``: glb | teile.json | extras (Sockel mit yaw_/pitch_min_deg …) | clip (nur in Clips bewegt, mit
    ``aus_clips``) | skelett. ``grenzen_quelle``: glb | extras | clip | None (frei)."""
    glb_pfad = Path(glb_pfad)
    j, bin_ = gg._chunks(glb_pfad)
    nodes = j.get("nodes", [])
    eltern = _eltern(nodes)
    pfade = {i: p for p, i in fl._pfade(j).items()}
    name_idx: dict[str, int] = {}
    for i, n in enumerate(nodes):
        name_idx.setdefault(n.get("name", f"node{i}"), i)

    roh: list[tuple[int, dict, dict]] = []        # (Index des bewegten Knotens, beweglich, Zusatz)
    gesehen: set[int] = set()
    for i, n in enumerate(nodes):
        ex = n.get("extras") or {}
        kn = ex.get("knetomati") or {}
        if kn.get("gelenk_fuer"):                 # eigener Gelenk-Knoten „<Teil>_Gelenk“
            b = {k: kn.get(k) for k in ("art", "achse", "punkt", "grenzen")}
            roh.append((i, b, {"name": kn["gelenk_fuer"], "extras": ex}))
            gesehen.add(i)
    for i, n in enumerate(nodes):
        ex = n.get("extras") or {}
        kn = ex.get("knetomati") or {}
        b = kn.get("beweglich")
        if not isinstance(b, dict):
            continue
        ziel = b.get("gelenk") or kn.get("teil") or n.get("name")
        k = name_idx.get(ziel, i)
        if k in gesehen:                          # schon über den Gelenk-Knoten erfasst
            continue
        roh.append((k, b, {"name": kn.get("teil") or n.get("name", f"node{i}"), "extras": ex,
                           "eltern_teil": kn.get("eltern")}))
        gesehen.add(k)

    gelenk_knoten = {i: z["name"] for i, _, z in roh}

    def eltern_gelenk(i):
        while i in eltern:
            i = eltern[i]
            if i in gelenk_knoten:
                return gelenk_knoten[i]
        return None

    gelenke = []
    for i, b, z in roh:
        art = b.get("art") if b.get("art") in ART_EINHEIT else "drehen"
        achse = _norm(_vektor(b.get("achse")) or [0, 1, 0])
        punkt = _vektor(b.get("punkt"))
        if punkt is None:
            punkt = fl._weltmatrix(j, i)[:3, 3].round(6).tolist()
        gr = b.get("grenzen")
        grenzen = sorted(float(x) for x in gr) if isinstance(gr, (list, tuple)) and len(gr) == 2 else None
        eg = eltern_gelenk(i)
        e = {"name": z["name"], "knoten": nodes[i].get("name", f"node{i}"), "pfad": pfade.get(i, ""), "art": art,
             "einheit": ART_EINHEIT[art], "achse": achse, "achse_text": _achsname(achse), "punkt": punkt,
             "grenzen": grenzen, "eltern_teil": z.get("eltern_teil") or (nodes[eltern[i]].get("name") if i in eltern else None),
             "eltern_gelenk": eg, "quelle": "glb"}
        ab = _abhaengig(z.get("extras") or {}, eg)
        if ab:
            e["abhaengig"] = ab
        _folgt_setzen(e, z.get("extras") or {})
        gelenke.append(e)

    for g in gelenke:
        g["grenzen_quelle"] = "glb" if g.get("grenzen") else None
    _aus_winkel_extras(j, gelenke, pfade, eltern)         # Sockel mit yaw_/pitch_min_deg … (ohne „beweglich“)

    gelenke.sort(key=lambda g: g["pfad"] or g["name"])     # Baumreihenfolge: Eltern vor Kindern (Lenkung vor Rad)

    # Teileliste (teile.json): bewegliche Teile, die die GLB nicht selbst beschreibt
    tj = Path(teile_json) if teile_json else glb_pfad.with_name("teile.json")
    namen = {g["name"] for g in gelenke}
    if tj.is_file():
        try:
            teile = json.loads(tj.read_text(encoding="utf-8")).get("teile", [])
        except (OSError, ValueError, AttributeError):
            teile = []
        for t in teile:
            b = t.get("beweglich") if isinstance(t, dict) else None
            if not isinstance(b, dict) or t.get("name") in namen:
                continue
            art = b.get("art") if b.get("art") in ART_EINHEIT else "drehen"
            achse = _norm(_vektor(b.get("achse")) or [0, 1, 0])
            gr = b.get("grenzen")
            k = name_idx.get(t["name"])
            gelenke.append({"name": t["name"], "knoten": t["name"] if k is not None else None,
                            "pfad": pfade.get(k, "") if k is not None else "", "art": art, "einheit": ART_EINHEIT[art],
                            "achse": achse, "achse_text": _achsname(achse), "punkt": _vektor(b.get("punkt")),
                            "grenzen": sorted(float(x) for x in gr) if isinstance(gr, (list, tuple)) and len(gr) == 2 else None,
                            "eltern_teil": t.get("eltern"), "eltern_gelenk": None, "quelle": "teile.json",
                            "fehlt_in_glb": k is None})
            _folgt_setzen(gelenke[-1], t.get("extras") if isinstance(t.get("extras"), dict) else {})
            namen.add(t["name"])

    # Skelett
    knochen = []
    for s in j.get("skins", []):
        for ji in s.get("joints", []):
            if ji >= len(nodes) or nodes[ji].get("name") in namen:
                continue
            nm = nodes[ji].get("name", f"node{ji}")
            e_i = eltern.get(ji)
            knochen.append({"name": nm, "knoten": nm, "pfad": pfade.get(ji, ""), "art": "knochen", "einheit": "grad",
                            "achse": None, "achse_text": "frei (Kugelgelenk)",
                            "punkt": fl._weltmatrix(j, ji)[:3, 3].round(5).tolist(), "grenzen": None,
                            "eltern_teil": nodes[e_i].get("name") if e_i is not None else None,
                            "eltern_gelenk": nodes[e_i].get("name") if e_i in set(s.get("joints", [])) else None,
                            "quelle": "skelett"})
            namen.add(nm)

    abgeleitet = _aus_clips(j, bin_, gelenke + knochen, pfade, eltern) if aus_clips else []
    return {"gelenke": gelenke + abgeleitet + knochen, "clips": clips(j), "figur": bool(j.get("skins")),
            "knochen": len(knochen)}


def _eindeutig(nodes, pfade_von: dict, i: int, schon: set) -> tuple[str, str]:
    """(Gelenkname, Knoten) für Knoten i: der Name, bei doppelten Namen der Pfad (z. B. „MG/Pitch“)."""
    nm = nodes[i].get("name", f"node{i}")
    doppelt = sum(1 for n in nodes if n.get("name") == nm) > 1
    if not doppelt and nm not in schon:
        return nm, nm
    pf = pfade_von.get(i, nm)
    teile = pf.split("/")
    kurz = "/".join(teile[-2:]) if len(teile) > 1 else pf
    return (kurz if kurz not in schon else pf), pf


def _welt_drehung(j: dict, i: int) -> tuple[np.ndarray, np.ndarray]:
    """(3x3-Drehung ohne Skalierung, Ursprung) des Knotens i in Dateikoordinaten."""
    m = fl._weltmatrix(j, i)
    r = m[:3, :3].copy()
    for c in range(3):
        ln = float(np.linalg.norm(r[:, c]))
        if ln > 1e-12:
            r[:, c] /= ln
    return r, m[:3, 3]


_WINKEL_EXTRAS = (("yaw", [0.0, 1.0, 0.0]), ("pitch", [1.0, 0.0, 0.0]))


def _winkel_extras(n: dict) -> dict:
    ex = n.get("extras") or {}
    kn = ex.get("knetomati") or {}
    out = {}
    for art, _a in _WINKEL_EXTRAS:
        for quelle in (ex, kn):
            lo, hi = quelle.get(f"{art}_min_deg"), quelle.get(f"{art}_max_deg")
            if lo is not None or hi is not None:
                try:
                    lo = float(lo) if lo is not None else -180.0
                    hi = float(hi) if hi is not None else 180.0
                except (TypeError, ValueError):
                    continue
                out[art] = sorted((lo, hi))
                break
    return out


def _aus_winkel_extras(j: dict, gelenke: list[dict], pfade: dict, eltern: dict) -> None:
    """Sockel mit ``extras.yaw_min_deg/yaw_max_deg`` (Drehung um die eigene +Y) und ``pitch_min_deg/pitch_max_deg``
    (Höhenrichtung um +X, am Kindknoten „Pitch“, wenn der Sockel selbst schon schwenkt) werden Gelenke mit diesen
    Grenzen. Ist der Knoten schon ein Gelenk ohne Grenzen, bekommt es die Grenzen."""
    nodes = j.get("nodes", [])
    namen = {g["name"] for g in gelenke}
    nach_knoten = {g["knoten"]: g for g in gelenke if g.get("knoten")}
    for i, n in enumerate(nodes):
        w = _winkel_extras(n)
        if not w:
            continue
        for art, achse_lokal in _WINKEL_EXTRAS:
            if art not in w:
                continue
            ziel = i
            if art == "pitch" and "yaw" in w:          # Sockel schwenkt selbst: die Höhe sitzt am Kind „Pitch“
                stapel = list(n.get("children", []))
                ziel = None
                while stapel:
                    k = stapel.pop(0)
                    if "pitch" in str(nodes[k].get("name", "")).lower():
                        ziel = k
                        break
                    stapel.extend(nodes[k].get("children", []))
                if ziel is None:
                    continue
            vorhanden = nach_knoten.get(nodes[ziel].get("name")) or nach_knoten.get(pfade.get(ziel))
            if vorhanden is not None:
                if not vorhanden.get("grenzen") and vorhanden["art"] != "schiene":
                    vorhanden["grenzen"] = list(w[art])
                    vorhanden["grenzen_quelle"] = "extras"
                continue
            r, ursprung = _welt_drehung(j, ziel)
            achse = _norm(r @ np.asarray(achse_lokal))
            name, knoten = _eindeutig(nodes, pfade, ziel, namen)
            e = {"name": name, "knoten": knoten, "pfad": pfade.get(ziel, ""), "art": "drehen", "einheit": "grad",
                 "achse": achse, "achse_text": _achsname(achse), "punkt": ursprung.round(6).tolist(),
                 "grenzen": list(w[art]), "grenzen_quelle": "extras", "eltern_teil": None, "eltern_gelenk": None,
                 "quelle": "extras", "winkel": art}
            k = eltern.get(ziel)
            e["eltern_teil"] = nodes[k].get("name") if k is not None else None
            gelenke.append(e)
            namen.add(name)
            nach_knoten[knoten] = e
    # Elterngelenke nachtragen (Pitch hängt am Yaw-Sockel)
    idx = {g["pfad"]: g["name"] for g in gelenke if g.get("pfad")}
    for g in gelenke:
        if g.get("quelle") == "extras" and g.get("pfad") and not g.get("eltern_gelenk"):
            teile = g["pfad"].split("/")
            for k in range(len(teile) - 1, 0, -1):
                p = "/".join(teile[:k])
                if p in idx:
                    g["eltern_gelenk"] = idx[p]
                    break


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])


def _aus_clips(j: dict, bin_: bytes, gelenke: list[dict], pfade: dict, eltern: dict) -> list[dict]:
    """Teile, die nur in Clips bewegt werden (ohne Gelenkangabe in der Datei): dreht ein Knoten in allen Clips um
    dieselbe Achse (oder schiebt entlang einer Richtung), wird er ein Gelenk; die Grenzen sind der Bereich, den die
    Clips nutzen (die Ruhe, 0, immer eingeschlossen). ``grenzen_quelle = "clip"``."""
    anims = j.get("animations") or []
    if not anims:
        return []
    from core.dienste import zustaende as zu
    nodes = j.get("nodes", [])
    knochen = {ji for s in j.get("skins", []) for ji in s.get("joints", [])}
    belegt = {g.get("knoten") for g in gelenke} | {g.get("pfad") for g in gelenke}
    netze = set(_netz_knoten(j))
    proben: dict[int, dict] = {}
    for a in anims:
        kan, _d = zu._kanaele(j, bin_, a)
        for ni, slot, pfad, zt, wt, art in kan:
            if ni >= len(nodes) or ni in knochen or pfad == "scale":
                continue
            if art == "CUBICSPLINE":
                wt = wt.reshape(len(zt), 3, -1)[:, 1]
            wt = wt.reshape(len(zt), -1)
            e = proben.setdefault(ni, {"rotation": [], "translation": [], "clips": []})
            e[pfad].extend(wt.tolist())
            if a.get("name") not in e["clips"]:
                e["clips"].append(a.get("name") or "Clip")
    out = []
    namen = {g["name"] for g in gelenke}
    for ni, e in proben.items():
        n = nodes[ni]
        if n.get("name") in belegt or pfade.get(ni) in belegt or ist_kollision(n.get("name", ""), n.get("extras")):
            continue
        if not (_unterbaum(nodes, ni) & netze):
            continue                                   # bewegt nichts Sichtbares (z. B. Antriebswelle ohne Netz)
        q0 = np.asarray(n.get("rotation", (0, 0, 0, 1)), float)
        t0 = np.asarray(n.get("translation", (0, 0, 0)), float)
        q0i = np.array([-q0[0], -q0[1], -q0[2], q0[3]])
        drehungen = []
        for q in e["rotation"]:
            d = _qmul(np.asarray(q, float), q0i)
            if d[3] < 0:
                d = -d
            drehungen.append(d)
        winkel = [2 * math.degrees(math.acos(min(1.0, abs(float(d[3]))))) for d in drehungen]
        schuebe = [np.asarray(t, float) - t0 for t in e["translation"]]
        weg = [float(np.linalg.norm(s)) for s in schuebe]
        dreht = bool(winkel) and max(winkel) > 0.5
        schiebt = bool(weg) and max(weg) > 1e-4
        if dreht == schiebt:                           # ruht oder bewegt sich frei (drehen und schieben): kein Gelenk
            continue
        k = eltern.get(ni)
        r_e = _welt_drehung(j, k)[0] if k is not None else np.eye(3)
        m_e = fl._weltmatrix(j, k) if k is not None else np.eye(4)
        if dreht:
            ref = drehungen[int(np.argmax(winkel))]
            a = ref[:3] / max(float(np.linalg.norm(ref[:3])), 1e-12)
            werte = []
            gut = True
            for d, w in zip(drehungen, winkel):
                if w > 0.5:
                    v = d[:3] / max(float(np.linalg.norm(d[:3])), 1e-12)
                    if abs(float(np.dot(v, a))) < 0.995:
                        gut = False
                        break
                werte.append(math.degrees(2 * math.atan2(float(np.dot(d[:3], a)), float(d[3]))))
            if not gut:
                continue
            art = "drehen"
            achse = _norm(r_e @ a)
            punkt = (m_e @ np.append(t0, 1.0))[:3]
        else:
            ref = schuebe[int(np.argmax(weg))]
            a = ref / max(float(np.linalg.norm(ref)), 1e-12)
            if any(w > 1e-4 and abs(float(np.dot(s / w, a))) < 0.995 for s, w in zip(schuebe, weg)):
                continue
            welt = m_e[:3, :3] @ a
            f = float(np.linalg.norm(welt)) or 1.0
            werte = [float(np.dot(s, a)) * f for s in schuebe]
            art = "schiene"
            achse = _norm(welt)
            punkt = (m_e @ np.append(t0, 1.0))[:3]
        if achse is None:
            continue
        lo, hi = min(0.0, min(werte)), max(0.0, max(werte))
        nd = 1 if art == "drehen" else 4
        name, knoten = _eindeutig(nodes, pfade, ni, namen)
        kn = (n.get("extras") or {}).get("knetomati") or {}
        out.append({"name": kn.get("teil") or name, "knoten": knoten, "pfad": pfade.get(ni, ""), "art": art,
                    "einheit": ART_EINHEIT[art], "achse": achse, "achse_text": _achsname(achse),
                    "punkt": np.asarray(punkt).round(6).tolist(), "grenzen": [round(lo, nd) + 0.0, round(hi, nd) + 0.0],
                    "grenzen_quelle": "clip", "clips": list(e["clips"]),
                    "eltern_teil": nodes[k].get("name") if k is not None else None, "eltern_gelenk": None,
                    "quelle": "clip"})
        namen.add(out[-1]["name"])
    alle = {g["pfad"]: g["name"] for g in gelenke + out if g.get("pfad")}
    for g in out:
        teile = g["pfad"].split("/")
        for k in range(len(teile) - 1, 0, -1):
            p = "/".join(teile[:k])
            if p in alle:
                g["eltern_gelenk"] = alle[p]
                break
    out.sort(key=lambda g: g["pfad"] or g["name"])
    return out


def clips(j: dict) -> list[dict]:
    nodes = j.get("nodes", [])
    out = []
    for a in j.get("animations", []):
        dauer = 0.0
        ziele = set()
        for s in a.get("samplers", []):
            acc = j["accessors"][s["input"]]
            if acc.get("max"):
                dauer = max(dauer, float(acc["max"][0]))
        for c in a.get("channels", []):
            n = c.get("target", {}).get("node")
            if n is not None and n < len(nodes):
                ziele.add(nodes[n].get("name", f"node{n}"))
        out.append({"name": a.get("name", f"Clip {len(out) + 1}"), "dauer_s": round(dauer, 4),
                    "kanaele": len(a.get("channels", [])), "knoten": sorted(ziele)})
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Gemeinsame Messung: bewegte Teile gegen ruhende, ohne Paare, die sich schon in der Grundstellung berühren

def _netz_knoten(j: dict, regeln: list[dict] | None = None) -> list[int]:
    """Sichtbare Mesh-Knoten (ohne Kollisionskörper und ohne per KHR_node_visibility ausgeblendete Knoten, jeweils
    auch nicht deren Kinder)."""
    from core.dienste import glb as glb_info
    nodes = j.get("nodes", [])
    eltern = _eltern(nodes)
    out = []
    for i, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        k, koll = i, False
        while True:
            if ist_kollision(nodes[k].get("name", ""), nodes[k].get("extras")) or glb_info.ausgeblendet(nodes[k], regeln):
                koll = True
                break
            if k not in eltern:
                break
            k = eltern[k]
        if not koll:
            out.append(i)
    return out


def _unterbaum(nodes, i) -> set[int]:
    out, stapel = set(), [i]
    while stapel:
        k = stapel.pop()
        out.add(k)
        stapel.extend(nodes[k].get("children", []))
    return out


def _teil_name(nodes, i) -> str:
    kn = ((nodes[i].get("extras") or {}).get("knetomati") or {})
    return kn.get("teil") or nodes[i].get("name", f"node{i}")


class _Modell:
    """Dreiecke je Teil in Ruhestellung (Weltkoordinaten), dazu Knotenbaum – einmal lesen, oft messen."""

    def __init__(self, glb_pfad):
        self.pfad = Path(glb_pfad)
        self.j, self.bin = gg._chunks(self.pfad)
        self.nodes = self.j.get("nodes", [])
        self.eltern = _eltern(self.nodes)
        pf = fl._pfade(self.j)
        self.pfad_von = {i: p for p, i in pf.items()}
        self.pfade = pf
        from core.dienste import kennzeichen
        self.netze = [i for i in _netz_knoten(self.j, kennzeichen.regeln(self.pfad))]
        self.ruhe = {i: fl.dreiecke(self.pfad, [self.pfad_von[i]], unterbaum=False) for i in self.netze}
        self.netze = [i for i in self.netze if len(self.ruhe[i])]

    def teile(self, knoten: list[int], matrizen: dict[int, np.ndarray] | None = None) -> dict[str, np.ndarray]:
        """Dreiecke je Teilname (mehrere Knoten eines Teils zusammen), optional je Knoten bewegt."""
        out: dict[str, list] = {}
        for i in knoten:
            t = self.ruhe[i] if matrizen is None or i not in matrizen else fl.anwenden(self.ruhe[i], matrizen[i])
            out.setdefault(_teil_name(self.nodes, i), []).append(t)
        return {k: np.concatenate(v) for k, v in out.items()}


def _verbunden(bewegt: dict[str, np.ndarray], fest: dict[str, np.ndarray]) -> set[tuple[str, str]]:
    """Paare, die sich schon in der Grundstellung schneiden: Gelenkverbindung (z. B. Rohrwurzel im Turm) – nicht werten."""
    out = set()
    for a, ta in bewegt.items():
        for b, tb in fest.items():
            if a != b and fl.abstand(ta, tb, 0.0)["schnitt"]:
                out.add((a, b))
    return out


def _messen(bewegt: dict[str, np.ndarray], fest: dict[str, np.ndarray], ausnahmen: set, grenze: float) -> dict:
    """Kleinster Abstand bewegte ↔ ruhende Teile (ohne Ausnahmen). Schnitt zählt als Abstand 0."""
    best = {"abstand_m": None, "schnitt": False, "schnittpaare": 0, "punkt": None, "teil": None}
    bd = math.inf
    for a, ta in bewegt.items():
        gegen = [tb for b, tb in fest.items() if b != a and (a, b) not in ausnahmen]
        if not gegen:
            continue
        r = fl.abstand(ta, np.concatenate(gegen), grenze)
        best["schnittpaare"] += r["schnittpaare"]
        d = 0.0 if r["schnitt"] else (r["abstand_m"] if r["abstand_m"] is not None else math.inf)
        if r["schnitt"]:
            best["schnitt"] = True
        if d < bd:
            bd = d
            best.update(abstand_m=r["abstand_m"], punkt=r["punkt_a"], teil=a)
    return best


def _betroffen(bewegt: dict[str, np.ndarray], fest: dict[str, np.ndarray], ausnahmen: set, grenze: float,
               luft: float) -> list[dict]:
    """Welche Teile berühren sich (Schnitt oder Abstand unter Luft)? [{teil, gegen, schnitt, abstand_m, punkt}]"""
    out = []
    for a, ta in bewegt.items():
        for b, tb in fest.items():
            if a == b or (a, b) in ausnahmen:
                continue
            r = fl.abstand(ta, tb, grenze)
            if r["schnitt"] or (r["abstand_m"] is not None and r["abstand_m"] < max(luft, 1e-6)):
                out.append({"teil": b, "gegen": a, "schnitt": r["schnitt"], "abstand_m": r["abstand_m"],
                            "punkt": r["punkt_a"]})
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Gelenkstellungen → Weltmatrizen

def gelenk_matrix(g: dict, wert: float) -> np.ndarray:
    """Bewegung eines Gelenks in Ruhe-Weltkoordinaten: Drehung (Grad) um achse durch punkt, Schiene (m) entlang achse."""
    if g["art"] == "schiene":
        m = np.eye(4)
        m[:3, 3] = np.asarray(g["achse"], float) * float(wert)
        return m
    return fl.drehmatrix(g["achse"], g["punkt"], math.radians(float(wert)))


def _knoten_gelenk(mod: _Modell, gelenke: list[dict], stellung: dict[str, float]) -> dict[int, dict]:
    """Knotenindex → Gelenk (nur Gelenke mit Wert in ``stellung``)."""
    out = {}
    for g in gelenke:
        if g.get("knoten") and g["art"] != "knochen" and g["name"] in stellung:
            i = mod.pfade.get(g["pfad"]) if g.get("pfad") else None
            if i is not None:
                out[i] = g
    return out


def _kette(mod: _Modell, knoten_gelenk: dict[int, dict], i: int | None, stellung: dict[str, float]) -> np.ndarray:
    """Bewegung des Knotens i aus allen Gelenken auf dem Weg zur Wurzel (i selbst eingeschlossen; None = Wurzel)."""
    kette, k = [], i
    while k is not None:
        if k in knoten_gelenk:
            kette.append(knoten_gelenk[k])
        k = mod.eltern.get(k)
    m = np.eye(4)
    for g in reversed(kette):                      # Wurzel zuerst: M_wurzel · … · M_blatt
        m = m @ gelenk_matrix(g, stellung[g["name"]])
    return m


def _stellungs_matrizen(mod: _Modell, gelenke: list[dict], stellung: dict[str, float]) -> dict[int, np.ndarray]:
    """Je Mesh-Knoten die Bewegung aus allen Gelenken darüber (von der Wurzel her verkettet)."""
    kg = _knoten_gelenk(mod, gelenke, stellung)
    return {i: _kette(mod, kg, i, stellung) for i in mod.netze}


# ---------------------------------------------------------------------------------------------------------------------
# Gekoppelte Gelenke: Hydraulikzylinder mit ``folgt`` (Rohr und Stange zielen aufeinander)

_STANGE = ("Rod", "_Rod", "Stange", "_Stange")


def kopplungen(gelenke: list[dict]) -> list[dict]:
    """Gelenke mit ``folgt`` und ihr Gegenstück: [{gelenk, folgt, partner}] (Baumreihenfolge).

    Gegenstück: ``partner`` aus den extras, sonst der Name mit/ohne Endung „Rod“/„Stange“ (TipRam ↔ TipRamRod), sonst
    das einzige andere Gelenk, das demselben Gelenk folgt. Ohne Gegenstück steht ``partner`` auf None (nicht
    nachführbar). Rohr und Stange drehen je um den eigenen Drehpunkt so, dass sie auf den Drehpunkt des anderen zielen –
    wie ein Spiel, das die Zylinder nachführt."""
    nach_name = {g["name"]: g for g in gelenke if g.get("art") in ("drehen", "scharnier")}
    out = []
    for g in gelenke:
        if not g.get("folgt") or g["name"] not in nach_name:
            continue
        p = g.get("partner") if g.get("partner") in nach_name else None
        if p is None:
            for e in _STANGE:
                kand = g["name"][: -len(e)] if g["name"].endswith(e) else g["name"] + e
                if kand in nach_name and kand != g["name"]:
                    p = kand
                    break
        if p is None:
            gleich = [x["name"] for x in nach_name.values() if x.get("folgt") == g["folgt"] and x["name"] != g["name"]]
            p = gleich[0] if len(gleich) == 1 else None
        out.append({"gelenk": g["name"], "folgt": g["folgt"], "partner": p})
    return out


def _zielwinkel(g: dict, von: np.ndarray, nach: np.ndarray) -> float:
    """Winkel (Grad) um die Achse von g, der die Ruherichtung ``von`` auf ``nach`` dreht (beide in Ruhe-Koordinaten
    des Elternteils, senkrecht zur Achse projiziert)."""
    a = np.asarray(g["achse"], float)
    u, v = von - a * float(von @ a), nach - a * float(nach @ a)
    if np.linalg.norm(u) < 1e-9 or np.linalg.norm(v) < 1e-9:
        return 0.0
    return math.degrees(math.atan2(float(a @ np.cross(u, v)), float(u @ v)))


def _nachfuehren(mod: _Modell, gelenke: list[dict], stellung: dict[str, float], kopp: list[dict],
                 ausser: set[str] = frozenset()) -> dict[str, float]:
    """Stellung mit nachgeführten Zylindern (Werte der gekoppelten Gelenke werden berechnet, nicht übernommen)."""
    nach_name = {g["name"]: g for g in gelenke}
    st = dict(stellung)
    aktiv = [k for k in kopp if k["partner"] and k["gelenk"] not in ausser]
    for k in aktiv:
        st[k["gelenk"]] = 0.0
    for k in aktiv:                                 # Baumreihenfolge: Eltern zuerst
        g, p = nach_name[k["gelenk"]], nach_name[k["partner"]]
        if g.get("punkt") is None or p.get("punkt") is None:
            continue
        kg = _knoten_gelenk(mod, gelenke, st)
        gi, pi = mod.pfade.get(g.get("pfad")), mod.pfade.get(p.get("pfad"))
        if gi is None or pi is None:
            continue
        m_g = _kette(mod, kg, mod.eltern.get(gi), st)          # Elternteil von g (ohne g selbst)
        m_p = _kette(mod, kg, mod.eltern.get(pi), st)          # Drehpunkt von p bewegt sich mit seinem Elternteil
        ziel = (np.linalg.inv(m_g) @ (m_p @ np.append(np.asarray(p["punkt"], float), 1.0)))[:3]
        g0, p0 = np.asarray(g["punkt"], float), np.asarray(p["punkt"], float)
        st[k["gelenk"]] = round(_zielwinkel(g, p0 - g0, ziel - g0), 6)
    return st


def bereich(g: dict) -> tuple[float, float]:
    """Schieberbereich eines Gelenks: Grenzen, sonst ganze Drehung (Schiene: 0 … 1 m)."""
    if g.get("grenzen"):
        return float(g["grenzen"][0]), float(g["grenzen"][1])
    return (0.0, 1.0) if g["art"] == "schiene" else VOLLKREIS


def gelenk_pruefen(glb_pfad, gelenk: str, schritt: float | None = None, luft: float = 0.0, grenze: float = 0.3,
                   von: float | None = None, bis: float | None = None, stellung: dict | None = None,
                   gekoppelt: bool = True) -> dict:
    """Bewegt ein Gelenk über seinen Bereich (Grenzen, sonst ganze Drehung) und misst gegen alle anderen Teile.

    stellung: Werte anderer Gelenke {name: wert}, in denen geprüft wird (z. B. Turm auf 180°, dann das Rohr senken).
    gekoppelt: Zylinder mit ``folgt`` (Rohr und Stange, siehe ``kopplungen``) in jeder Stellung nachführen; ihre Werte
    aus ``stellung`` gelten dann nicht. Das geprüfte Gelenk selbst wird nie nachgeführt.
    Teile, die sich schon in der Grundstellung berühren (Gelenkverbindung), werden nicht gewertet (``verbunden``).
    Rückgabe: posen [{pose, abstand_m, schnitt, schnittpaare, punkt, teil, nachgefuehrt?}], kleinster_abstand_m,
    schlechteste_pose, posen_mit_schnitt, frei, beruehrt_bei, betroffen (an der schlechtesten Stellung), bewegte_teile,
    verbunden, gekoppelt ([{gelenk, folgt, partner}] – nachgeführte Zylinder), nicht_nachgefuehrt (ohne Gegenstück)."""
    mod = _Modell(glb_pfad)
    info = lesen(glb_pfad)
    g = next((x for x in info["gelenke"] if x["name"] == gelenk or x["knoten"] == gelenk), None)
    if g is None:
        raise ValueError(f"Gelenk „{gelenk}“ nicht gefunden")
    if g["art"] == "knochen":
        raise ValueError("Für Skelett-Gelenke (Figuren) gibt es noch keine Durchdringungsprüfung")
    if not g.get("knoten") or g.get("fehlt_in_glb"):
        raise ValueError(f"Gelenk „{gelenk}“ hat keinen Knoten in der GLB")
    ki = fl._suche(mod.pfade, g["pfad"] or g["knoten"])
    sub = _unterbaum(mod.nodes, ki)
    bew = [i for i in mod.netze if i in sub]
    fest = [i for i in mod.netze if i not in sub]
    if not bew:
        raise ValueError(f"Am Gelenk „{gelenk}“ hängt keine sichtbare Geometrie")
    ausnahmen = _verbunden(mod.teile(bew), mod.teile(fest))
    lo, hi = bereich(g)
    lo = lo if von is None else float(von)
    hi = hi if bis is None else float(bis)
    st = float(schritt) if schritt else max(abs(hi - lo) / 24, 1e-4)
    basis = {k: float(v) for k, v in (stellung or {}).items() if k != g["name"]}
    kopp = [k for k in kopplungen(info["gelenke"]) if k["gelenk"] != g["name"]] if gekoppelt else []
    aktiv = [k for k in kopp if k["partner"]]

    def voll(w):
        s = {**basis, g["name"]: w}
        return _nachfuehren(mod, info["gelenke"], s, aktiv) if aktiv else s

    posen = []
    schlecht = (math.inf, None)
    for w in (fl.winkel_liste(lo, hi, st) if hi > lo else [lo]):
        s = voll(w)
        mats = _stellungs_matrizen(mod, info["gelenke"], s)
        r = _messen(mod.teile(bew, mats), mod.teile(fest, mats), ausnahmen, grenze)
        posen.append({"pose": round(w, 6), **r})
        if aktiv:
            posen[-1]["nachgefuehrt"] = {k["gelenk"]: s[k["gelenk"]] for k in aktiv}
        d = 0.0 if r["schnitt"] else (r["abstand_m"] if r["abstand_m"] is not None else math.inf)
        if d < schlecht[0] or schlecht[1] is None:
            schlecht = (d, w)
    mats = _stellungs_matrizen(mod, info["gelenke"], voll(schlecht[1]))
    betroffen = _betroffen(mod.teile(bew, mats), mod.teile(fest, mats), ausnahmen, grenze, luft)
    schnitte = sum(1 for z in posen if z["schnitt"])
    kleinster = None if math.isinf(schlecht[0]) else schlecht[0]
    return {"gelenk": g["name"], "knoten": g["knoten"], "art": g["art"], "einheit": g["einheit"], "von": lo, "bis": hi,
            "schritt": st, "stellung": basis, "posen": posen, "kleinster_abstand_m": kleinster,
            "schlechteste_pose": round(schlecht[1], 6), "posen_mit_schnitt": schnitte, "luft_m": luft, "grenze_m": grenze,
            "frei": schnitte == 0 and (kleinster is None or kleinster >= luft),
            "beruehrt_bei": [z["pose"] for z in posen if z["schnitt"] or (z["abstand_m"] is not None and z["abstand_m"] < luft)],
            "betroffen": betroffen, "bewegte_teile": sorted(mod.teile(bew)),
            "verbunden": [{"teil": a, "mit": b} for a, b in sorted(ausnahmen)],
            "gekoppelt": aktiv, "nicht_nachgefuehrt": [k["gelenk"] for k in kopp if not k["partner"]]}


# ---------------------------------------------------------------------------------------------------------------------
# Durchdringung in einem Animations-Clip (starre Teile; Figuren mit Skin noch nicht)

def _abtasten(zeiten: np.ndarray, werte: np.ndarray, art: str, t: float, pfad: str):
    if art == "CUBICSPLINE":                      # [in-Tangente, Wert, out-Tangente] je Schlüssel: nur den Wert nehmen
        werte = werte.reshape(len(zeiten), 3, -1)[:, 1]
    else:
        werte = werte.reshape(len(zeiten), -1)
    if t <= zeiten[0]:
        return werte[0]
    if t >= zeiten[-1]:
        return werte[-1]
    k = int(np.searchsorted(zeiten, t, side="right") - 1)
    if art == "STEP":
        return werte[k]
    a, b = werte[k], werte[k + 1]
    f = (t - zeiten[k]) / max(zeiten[k + 1] - zeiten[k], 1e-12)
    if pfad == "rotation":
        if float(np.dot(a, b)) < 0:
            b = -b
        q = a * (1 - f) + b * f
        return q / max(np.linalg.norm(q), 1e-12)
    return a * (1 - f) + b * f


def _weltmatrizen(nodes, eltern, trs) -> dict[int, np.ndarray]:
    lok = [np.array(glb_info._matrix(nodes[i] if "matrix" in nodes[i] else
                                     {"translation": trs[i][0], "rotation": trs[i][1], "scale": trs[i][2]}),
                    float).reshape(4, 4).T for i in range(len(nodes))]
    out: dict[int, np.ndarray] = {}

    def w(i, tiefe=0):
        if i not in out:
            out[i] = (w(eltern[i], tiefe + 1) if i in eltern and tiefe < 64 else np.eye(4)) @ lok[i]
        return out[i]
    for i in range(len(nodes)):
        w(i)
    return out


def clip_pruefen(glb_pfad, clip: str, schritte: int = 24, luft: float = 0.0, grenze: float = 0.3,
                 untereinander: bool = False) -> dict:
    """Spielt einen Clip in ``schritte`` Bildern ab und misst je Bild die bewegten gegen die ruhenden Teile.

    Paare, die sich schon in der Grundstellung schneiden, zählen nicht (Gelenkverbindung). Bewegte Teile werden nur
    mit ``untereinander=True`` auch gegeneinander gemessen (z. B. Klappteile, die alle zugleich laufen); dabei zählt
    ein Paar nur dann als Gelenkverbindung, wenn ein Teil am anderen hängt (Eltern/Kind im Knotenbaum) und beide sich
    schon in der Grundstellung schneiden. Rückgabe: {clip, dauer_s, bilder: [{zeit_s, abstand_m, schnitt,
    schnittpaare, punkt, teil, bewegt}], kleinster_abstand_m, schlechteste_zeit_s, bilder_mit_schnitt, frei,
    betroffen, bewegte_teile, verbunden}; mit ``untereinander`` dazu je Bild ``untereinander`` ({abstand_m, schnitt,
    paare: [[teil, teil], …]}) und gesamt ``untereinander`` ({bilder_mit_schnitt, kleinster_abstand_m,
    schlechteste_zeit_s, paare, verbunden, starr}); ``frei`` gilt dann für beides. Paare, die sich in jedem Bild
    gleich bewegen (``starr``, z. B. Geschwister unter einem bewegten Elternteil), werden nicht gegeneinander gemessen."""
    mod = _Modell(glb_pfad)
    j, nodes = mod.j, mod.nodes
    if j.get("skins"):
        raise ValueError("Für Figuren mit Skelett (Skin) gibt es noch keine Durchdringungsprüfung im Clip")
    anim = next((a for a in j.get("animations", []) if a.get("name") == clip), None)
    if anim is None:
        raise ValueError(f"Clip „{clip}“ nicht gefunden")
    kanaele, dauer = [], 0.0
    for c in anim.get("channels", []):
        s = anim["samplers"][c["sampler"]]
        pfad = c.get("target", {}).get("path")
        if pfad not in ("translation", "rotation", "scale") or c["target"].get("node") is None:
            continue
        zt = gg._accessor(j, mod.bin, s["input"]).reshape(-1).astype(np.float64)
        wt = gg._accessor(j, mod.bin, s["output"]).astype(np.float64)
        if len(zt):
            kanaele.append((c["target"]["node"], {"translation": 0, "rotation": 1, "scale": 2}[pfad], pfad, zt, wt,
                            s.get("interpolation", "LINEAR")))
            dauer = max(dauer, float(zt[-1]))
    ruhe_trs = [[list(n.get("translation", (0, 0, 0))), list(n.get("rotation", (0, 0, 0, 1))), list(n.get("scale", (1, 1, 1)))]
                for n in nodes]
    ruhe = _weltmatrizen(nodes, mod.eltern, ruhe_trs)
    inv = {i: np.linalg.inv(ruhe[i]) for i in mod.netze}
    n_bilder = max(1, int(schritte))
    zeiten = [dauer * b / n_bilder for b in range(n_bilder + 1)] if dauer > 0 else [0.0]
    stand = []
    alle_bewegt: set[int] = set()
    for t in zeiten:
        trs = [[list(x) for x in r] for r in ruhe_trs]
        for ni, slot, pfad, zt, wt, art in kanaele:
            trs[ni][slot] = _abtasten(zt, wt, art, t, pfad).tolist()
        welt = _weltmatrizen(nodes, mod.eltern, trs)
        mats = {i: welt[i] @ inv[i] for i in mod.netze}
        bewegt = [i for i in mod.netze if not np.allclose(mats[i], np.eye(4), atol=1e-6)]
        alle_bewegt.update(bewegt)
        stand.append((t, mats, bewegt))
    alle_b = sorted(alle_bewegt)
    ausnahmen = _verbunden(mod.teile(alle_b), mod.teile(mod.netze)) if alle_b else set()
    bilder, schlecht = [], (math.inf, None)
    for t, mats, bewegt in stand:
        ruhend = [i for i in mod.netze if i not in bewegt]
        r = _messen(mod.teile(bewegt, mats), mod.teile(ruhend, mats), ausnahmen, grenze) if bewegt and ruhend else \
            {"abstand_m": None, "schnitt": False, "schnittpaare": 0, "punkt": None, "teil": None}
        bilder.append({"zeit_s": round(t, 4), **r, "bewegt": sorted(mod.teile(bewegt)) if bewegt else []})
        d = 0.0 if r["schnitt"] else (r["abstand_m"] if r["abstand_m"] is not None else math.inf)
        if bewegt and d < schlecht[0]:
            schlecht = (d, (t, mats, bewegt))
    betroffen = []
    if schlecht[1] is not None:
        t, mats, bewegt = schlecht[1]
        ruhend = [i for i in mod.netze if i not in bewegt]
        betroffen = _betroffen(mod.teile(bewegt, mats), mod.teile(ruhend, mats), ausnahmen, grenze, luft)
    mit_schnitt = sum(1 for z in bilder if z["schnitt"])
    kleinster = None if math.isinf(schlecht[0]) else schlecht[0]
    frei = mit_schnitt == 0 and (kleinster is None or kleinster >= luft)
    out = {"clip": clip, "dauer_s": round(dauer, 4), "bilder": bilder, "kleinster_abstand_m": kleinster,
           "schlechteste_zeit_s": None if schlecht[1] is None else round(schlecht[1][0], 4),
           "bilder_mit_schnitt": mit_schnitt, "luft_m": luft, "grenze_m": grenze,
           "frei": frei, "betroffen": betroffen,
           "bewegte_teile": sorted(mod.teile(alle_b)) if alle_b else [],
           "verbunden": [{"teil": a, "mit": b} for a, b in sorted(ausnahmen)]}
    if untereinander:
        u = _untereinander(mod, stand, alle_b, grenze)
        for z, zu in zip(bilder, u["bilder"]):
            z["untereinander"] = zu
        del u["bilder"]
        out["untereinander"] = u
        out["frei"] = frei and u["bilder_mit_schnitt"] == 0 and (u["kleinster_abstand_m"] is None
                                                                 or u["kleinster_abstand_m"] >= luft)
    return out


def _vorfahren(nodes, eltern, i) -> set[int]:
    out = set()
    while i in eltern and len(out) < 64:
        i = eltern[i]
        out.add(i)
    return out


def _untereinander(mod: _Modell, stand: list, alle_b: list[int], grenze: float) -> dict:
    """Bewegte Teile paarweise je Bild messen (Hüllquader zuerst, dann Dreiecke)."""
    name = {i: _teil_name(mod.nodes, i) for i in alle_b}
    knoten_von: dict[str, list[int]] = {}
    for i in alle_b:
        knoten_von.setdefault(name[i], []).append(i)
    teile = sorted(knoten_von)
    vorfahren = {i: _vorfahren(mod.nodes, mod.eltern, i) for i in alle_b}

    def haengen(a: str, b: str) -> bool:
        return any(x in vorfahren[y] or y in vorfahren[x] for x in knoten_von[a] for y in knoten_von[b])

    ruhe = mod.teile(alle_b)
    verbunden = {(a, b) for ai, a in enumerate(teile) for b in teile[ai + 1:]
                 if haengen(a, b) and fl.abstand(ruhe[a], ruhe[b], 0.0)["schnitt"]}
    # Starr gekoppelt: beide Teile bewegen sich in jedem Bild gleich (z. B. Geschwister unter einem bewegten
    # Elternteil) – zwischen ihnen kann keine neue Berührung entstehen, daher nicht messen
    def starr(a: str, b: str) -> bool:
        ks = knoten_von[a] + knoten_von[b]
        return all(np.allclose(mats[k], mats[ks[0]], atol=1e-7) for _t, mats, _b in stand for k in ks[1:])

    starr_paare = {(a, b) for ai, a in enumerate(teile) for b in teile[ai + 1:]
                   if (a, b) not in verbunden and starr(a, b)}
    paare = [(a, b) for ai, a in enumerate(teile) for b in teile[ai + 1:]
             if (a, b) not in verbunden and (a, b) not in starr_paare]
    bilder, schlecht, alle_paare = [], (math.inf, None), set()
    for t, mats, _bewegt in stand:
        tris = mod.teile(alle_b, mats)
        box = {k: (v.reshape(-1, 3).min(0), v.reshape(-1, 3).max(0)) for k, v in tris.items()}
        best, schnitt, sp = math.inf, False, []
        for a, b in paare:
            (alo, ahi), (blo, bhi) = box[a], box[b]
            if np.any(alo - grenze > bhi) or np.any(blo - grenze > ahi):
                continue
            r = fl.abstand(tris[a], tris[b], grenze)
            if r["schnitt"]:
                schnitt = True
                sp.append([a, b])
                alle_paare.add((a, b))
                best = 0.0
            elif r["abstand_m"] is not None:
                best = min(best, r["abstand_m"])
        bilder.append({"abstand_m": None if math.isinf(best) else best, "schnitt": schnitt, "paare": sp})
        if best < schlecht[0]:
            schlecht = (best, t)
    return {"bilder": bilder, "bilder_mit_schnitt": sum(1 for z in bilder if z["schnitt"]),
            "kleinster_abstand_m": None if math.isinf(schlecht[0]) else schlecht[0],
            "schlechteste_zeit_s": None if schlecht[1] is None else round(schlecht[1], 4),
            "paare": [list(p) for p in sorted(alle_paare)],
            "verbunden": [{"teil": a, "mit": b} for a, b in sorted(verbunden)],
            "starr": [list(p) for p in sorted(starr_paare)]}
