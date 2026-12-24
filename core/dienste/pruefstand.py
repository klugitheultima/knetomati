"""Prüfstand: Schadenszustände einer Version lesen und prüfen (numpy, ohne Qt, ohne Blender).

Format: ``planung/technik/schadenszustaende_format.md``. Kurz:

* Basisknoten ``<name>`` = Zustand **intakt** (``extras.zustand = "intakt"``), sichtbar.
* Geschwister ``<name>_<zustand>`` (beschaedigt | eingedrueckt | umgeknickt | platt | zerbrochen), ausgeblendet über
  ``KHR_node_visibility`` (visible = false) und mit ``extras.zustand``. Ein alter ``<name>_zerstoert`` trägt
  ``extras.zerstoert = true`` und ``extras.zustand = <endzustand>``.
* Bruchstücke hängen als Kinder unter der Zustandsgruppe (``extras.bruchstueck``, ``extras.masse_anteil``).
* Beilage ``beilagen/zustaende.json`` in der Version: je Zustand Dreiecke je LOD, Hülle, Höhe, Kollisionsboxen.

``schaden_lesen`` ist die Schnittstelle, die der Prüfstand nutzt. Dieses Modul liest selbst (dünne Lesefunktion nach
dem Format, auch mehrere Objekte mit Zuständen je Modell) und zeigt je Zustand Dreiecke, Höhe und Prüfungen. Gibt es
das Schaden-Werkzeug (``core.dienste.schaden``), kommen dessen Gesamtprüfung (alle LODs, Ursprung, Budget) und – ohne
Beilage – sein Kollisionsvorschlag dazu.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from core.dienste import glb as glb_info
from core.dienste import glb_geometrie as gg

ZUSTAENDE = ("intakt", "beschaedigt", "eingedrueckt", "umgeknickt", "platt", "zerbrochen")
TEXT = {"intakt": "intakt", "beschaedigt": "beschädigt", "eingedrueckt": "eingedrückt", "umgeknickt": "umgeknickt",
        "platt": "platt", "zerbrochen": "zerbrochen", "zerstoert": "zerstört"}
TOL_BODEN = 0.01            # Unterkante ≈ 0 (m)
TOL_WACHSEN = 0.01          # Höhe/Grundfläche dürfen gegenüber intakt um so viel wachsen, ohne dass es gemeldet wird
LOD_DATEIEN = (("lod0", ""), ("lod1", "_lod1"), ("lod2", "_lod2"))


def text(zustand: str) -> str:
    return TEXT.get(zustand, str(zustand).replace("_", " "))


# ---------------------------------------------------------------------------------------------------------------------
# Knoten

def _eltern(nodes) -> dict[int, int]:
    return {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}


def _pfade(nodes, eltern) -> dict[int, str]:
    out = {}
    for i in range(len(nodes)):
        k, n = [], i
        while True:
            k.append(nodes[n].get("name", f"node{n}"))
            if n not in eltern:
                break
            n = eltern[n]
        out[i] = "/".join(reversed(k))
    return out


def _zustand_von(n: dict) -> str | None:
    ex = n.get("extras") or {}
    z = ex.get("zustand")
    if isinstance(z, str) and z:
        return z
    name = str(n.get("name", ""))
    if name.endswith("_zerstoert") or ex.get("zerstoert") is True:
        return "zerstoert"
    return None


def _basis(name: str, zustand: str, zerstoert: bool) -> str:
    for endung in (f"_{zustand}", "_zerstoert") if zerstoert else (f"_{zustand}",):
        if zustand != "intakt" and name.endswith(endung):
            return name[: -len(endung)]
    return name


def gruppen(j: dict) -> list[dict]:
    """Objekte mit Zuständen: [{name, eltern, zustaende: {zustand: knotenindex}}] (Reihenfolge der Datei)."""
    nodes = j.get("nodes", [])
    eltern = _eltern(nodes)
    out: dict[tuple, dict] = {}
    for i, n in enumerate(nodes):
        z = _zustand_von(n)
        if z is None:
            continue
        name = str(n.get("name", f"node{i}"))
        ex = n.get("extras") or {}
        zerstoert = bool(ex.get("zerstoert")) or name.endswith("_zerstoert")
        basis = name if z == "intakt" else _basis(name, z, zerstoert)
        key = (eltern.get(i), basis)
        g = out.setdefault(key, {"name": basis, "eltern": eltern.get(i), "zustaende": {}})
        g["zustaende"].setdefault(z, i)
    # Basisknoten ohne extras.zustand, deren Geschwister Zustände tragen: gelten als intakt
    for (e, basis), g in out.items():
        if "intakt" not in g["zustaende"]:
            kand = [i for i, n in enumerate(nodes) if n.get("name") == basis and eltern.get(i) == e]
            if kand:
                g["zustaende"]["intakt"] = kand[0]
                g["intakt_ohne_extras"] = True
    return [g for g in out.values() if len(g["zustaende"]) >= 2 or set(g["zustaende"]) - {"intakt"}]


def _reihenfolge(namen) -> list[str]:
    bekannt = [z for z in ZUSTAENDE if z in namen]
    return bekannt + sorted(z for z in namen if z not in ZUSTAENDE)


# ---------------------------------------------------------------------------------------------------------------------
# Geometrie je Zustand

def _lokal(n: dict) -> np.ndarray:
    return np.array(glb_info._matrix(n), float).reshape(4, 4).T


def _tris_prim(j, bin_, prim, m) -> np.ndarray:
    if prim.get("mode", 4) != 4 or prim.get("attributes", {}).get("POSITION") is None:
        return np.zeros((0, 3, 3))
    p = gg._accessor(j, bin_, prim["attributes"]["POSITION"]).astype(np.float64).reshape(-1, 3)
    idx = gg._accessor(j, bin_, prim["indices"]).reshape(-1).astype(np.int64) if "indices" in prim else np.arange(len(p))
    idx = idx[: len(idx) // 3 * 3]
    pw = p @ m[:3, :3].T + m[:3, 3]
    return pw[idx].reshape(-1, 3, 3)


def _sichtbare_netze(j: dict, zeigen: set[int], verstecken: set[int]) -> list[tuple[int, np.ndarray]]:
    """(Knotenindex, Weltmatrix) aller sichtbaren Mesh-Knoten, wenn ``zeigen`` eingeblendet und ``verstecken``
    ausgeblendet sind (sonst gilt KHR_node_visibility). Kollisionskörper zählen nicht."""
    from core.dienste.gelenke import ist_kollision
    nodes = j.get("nodes", [])
    eltern = _eltern(nodes)
    szenen = j.get("scenes", [])
    wurzeln = szenen[j.get("scene", 0)].get("nodes", []) if szenen else [i for i in range(len(nodes)) if i not in eltern]
    out = []

    def gehe(i, m, tiefe=0):
        if tiefe > 64 or i >= len(nodes):
            return
        n = nodes[i]
        if i in verstecken or (glb_info.ausgeblendet(n) and i not in zeigen):
            return
        if ist_kollision(n.get("name", ""), n.get("extras")):
            return
        mw = m @ _lokal(n)
        if "mesh" in n:
            out.append((i, mw))
        for k in n.get("children", []):
            gehe(k, mw, tiefe + 1)
    for w in wurzeln:
        gehe(w, np.eye(4))
    return out


def _dreiecke(j, bin_, netze) -> tuple[int, np.ndarray]:
    n, alle = 0, []
    for i, m in netze:
        for prim in j["meshes"][j["nodes"][i]["mesh"]].get("primitives", []):
            n += glb_info._dreiecke_prim(j, prim)
            alle.append(_tris_prim(j, bin_, prim, m))
    return n, (np.concatenate(alle) if alle else np.zeros((0, 3, 3)))


def _objekt_dreiecke(j: dict, gr: list[dict], zustand: str) -> int:
    """Dreiecke der Zustandsknoten (samt Kindern) aller Objekte im Zustand – Objekte ohne ihn zählen intakt."""
    nodes = j.get("nodes", [])
    n = 0
    for g in gr:
        i = g["zustaende"].get(zustand, g["zustaende"].get("intakt"))
        if i is None:
            continue
        for k, _m in _unter_netze(nodes, i, np.eye(4)):
            for prim in j["meshes"][nodes[k]["mesh"]].get("primitives", []):
                n += glb_info._dreiecke_prim(j, prim)
    return n


def _auswahl(gr: list[dict], zustand: str) -> tuple[set[int], set[int]]:
    """Welche Knoten im Zustand sichtbar bzw. versteckt sind. Objekte ohne diesen Zustand bleiben intakt."""
    zeigen, verst = set(), set()
    for g in gr:
        ziel = g["zustaende"].get(zustand, g["zustaende"].get("intakt"))
        for z, i in g["zustaende"].items():
            (zeigen if i == ziel else verst).add(i)
    return zeigen, verst


def _bruchstuecke(j, bin_, gr, zustand) -> list[dict]:
    from core.dienste.gelenke import _unterbaum
    nodes = j.get("nodes", [])
    eltern = _eltern(nodes)
    pfade = _pfade(nodes, eltern)
    out = []
    for g in gr:
        i = g["zustaende"].get(zustand)
        if i is None:
            continue
        for k in sorted(_unterbaum(nodes, i) - {i}):
            ex = nodes[k].get("extras") or {}
            if not ex.get("bruchstueck"):
                continue
            m = np.eye(4)
            kette, x = [], k
            while True:
                kette.append(x)
                if x not in eltern:
                    break
                x = eltern[x]
            for x in reversed(kette):
                m = m @ _lokal(nodes[x])
            netze = _unter_netze(nodes, k, m)
            _n, tris = _dreiecke(j, bin_, netze)
            out.append({"knoten": pfade[k], "name": nodes[k].get("name", f"node{k}"),
                        "masse_anteil": ex.get("masse_anteil"),
                        "schwerpunkt": m[:3, 3].round(4).tolist(),
                        "unterkante": float(tris[:, :, 1].min()) if len(tris) else None, "_tris": tris})
    return out


def _welt(nodes, i) -> np.ndarray:
    eltern = _eltern(nodes)
    m = _lokal(nodes[i])
    while i in eltern:
        i = eltern[i]
        m = _lokal(nodes[i]) @ m
    return m


def _unter_netze(nodes, k, m) -> list[tuple[int, np.ndarray]]:
    out = []

    def gehe(i, mm, tiefe=0):
        if tiefe > 64:
            return
        if "mesh" in nodes[i]:
            out.append((i, mm))
        for c in nodes[i].get("children", []):
            gehe(c, mm @ _lokal(nodes[c]), tiefe + 1)
    gehe(k, m)
    return out


def _cm(m: float) -> str:
    return f"{m * 100:.1f} cm".replace(".", ",")


def _pruefen(e: dict, intakt: dict | None, gr, j, beilage_z: dict | None) -> list[dict]:
    """Prüfungen nach dem Format. ok: True (gut), False (Fehler), None (Hinweis)."""
    p = []
    if e["unterkante"] is not None:
        u = e["unterkante"]
        if abs(u) <= TOL_BODEN:
            p.append({"ok": True, "text": "Unterkante ≈ 0 (steht auf dem Boden)"})
        elif u > 0:
            p.append({"ok": False, "text": f"schwebt {_cm(u)} über dem Boden"})
        else:
            p.append({"ok": None, "text": f"steckt {_cm(-u)} im Boden"})
    if intakt is not None and e["name"] != "intakt" and e["huelle"] and intakt["huelle"]:
        if e["hoehe_max"] > intakt["hoehe_max"] + TOL_WACHSEN:
            p.append({"ok": None, "text": f"höher als intakt (+{_cm(e['hoehe_max'] - intakt['hoehe_max'])})"})
        gi, ge = intakt["grundflaeche"], e["grundflaeche"]
        if ge[0] > gi[0] + TOL_WACHSEN or ge[1] > gi[1] + TOL_WACHSEN:
            p.append({"ok": None, "text": "Grundfläche größer als intakt ("
                      + f"{ge[0]:.2f} × {ge[1]:.2f} m statt {gi[0]:.2f} × {gi[1]:.2f} m)".replace(".", ",")})
    nodes = j.get("nodes", [])
    for g in gr:
        i = g["zustaende"].get(e["name"])
        if i is None:
            continue
        n = nodes[i]
        ex = n.get("extras") or {}
        name = n.get("name", "")
        if e["name"] == "intakt":
            if g.get("intakt_ohne_extras"):
                p.append({"ok": None, "text": f"„{name}“: extras.zustand = \"intakt\" fehlt"})
            if glb_info.ausgeblendet(n):
                p.append({"ok": False, "text": f"„{name}“ (intakt) ist ausgeblendet"})
        else:
            if not glb_info.ausgeblendet(n):
                p.append({"ok": False, "text": f"„{name}“ ist nicht über KHR_node_visibility ausgeblendet"})
            erwartet = {f"{g['name']}_{e['name']}"} | ({f"{g['name']}_zerstoert"} if ex.get("zerstoert") else set())
            if name not in erwartet:
                p.append({"ok": None, "text": f"Knotenname „{name}“ statt „{g['name']}_{e['name']}“"})
            if ex.get("zerstoert") and not ex.get("zustand"):
                p.append({"ok": None, "text": f"„{name}“: extras.zustand fehlt (Endzustand?)"})
    teile = e.get("bruchstuecke") or []
    if teile:
        summe = sum(float(b.get("masse_anteil") or 0) for b in teile)
        p.append({"ok": abs(summe - 1) <= 0.01, "text": f"{len(teile)} Bruchstücke, Masseanteile zusammen "
                  + f"{summe:.2f}".replace(".", ",") + ("" if abs(summe - 1) <= 0.01 else " (soll 1)")})
        schwebend = [b["name"] for b in teile if b.get("unterkante") is not None and b["unterkante"] > 0.05]
        if schwebend:
            p.append({"ok": None, "text": "liegt nicht am Boden: " + ", ".join(schwebend)})
        from core.dienste import freilauf as fl
        schnitte = []
        for a in range(len(teile)):
            for b in range(a + 1, len(teile)):
                ta, tb = teile[a]["_tris"], teile[b]["_tris"]
                if len(ta) and len(tb) and fl.abstand(ta, tb, 0.0)["schnitt"]:
                    schnitte.append(f"{teile[a]['name']} ↔ {teile[b]['name']}")
        p.append({"ok": not schnitte, "text": "Bruchstücke durchdringen sich nicht" if not schnitte else
                  "durchdringen sich: " + ", ".join(schnitte[:6])})
    if beilage_z is not None:
        d0 = (beilage_z.get("dreiecke") or {}).get("lod0")
        if d0 and e["dreiecke"].get("lod0") is not None and int(d0) != int(e["dreiecke"]["lod0"]):
            p.append({"ok": None, "text": f"zustaende.json nennt {d0} Dreiecke (LOD0), die GLB hat {e['dreiecke']['lod0']}"})
        kn = beilage_z.get("knoten")
        if kn and not any(nodes[i].get("name") == kn for g in gr for z, i in g["zustaende"].items() if z == e["name"]):
            p.append({"ok": None, "text": f"zustaende.json: Knoten „{kn}“ passt nicht zur GLB"})
    elif e["name"] != "intakt":
        p.append({"ok": None, "text": "fehlt in beilagen/zustaende.json"})
    return p


def beilage_lesen(version_dir) -> tuple[dict | None, str | None]:
    """``beilagen/zustaende.json`` der Version: (Inhalt, Fehlertext)."""
    f = Path(version_dir) / "beilagen" / "zustaende.json"
    if not f.is_file():
        return None, None
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"zustaende.json nicht lesbar: {e}"
    if not isinstance(d, dict) or not isinstance(d.get("zustaende"), list):
        return None, "zustaende.json: Liste „zustaende“ fehlt"
    return d, None


def _eigen_lesen(glb_pfad: Path) -> dict:
    j, bin_ = gg._chunks(glb_pfad)
    gr = gruppen(j)
    beilage, beilage_fehler = beilage_lesen(glb_pfad.parent)
    namen = _reihenfolge({z for g in gr for z in g["zustaende"]})
    if gr and "intakt" not in namen:
        namen = ["intakt"] + namen
    lods = []
    for lod, endung in LOD_DATEIEN[1:]:
        f = glb_pfad.with_name(glb_pfad.stem + endung + glb_pfad.suffix)
        if f.is_file():
            try:
                jl, bl = gg._chunks(f)
                lods.append((lod, jl, bl, gruppen(jl)))
            except Exception:  # noqa: BLE001 – eine kaputte LOD-Datei kostet nur ihre Zahl
                pass
    b_zust = {z.get("name"): z for z in (beilage or {}).get("zustaende", []) if isinstance(z, dict)}
    zust = []
    for z in namen:
        zeigen, verst = _auswahl(gr, z)
        n_modell, tris = _dreiecke(j, bin_, _sichtbare_netze(j, zeigen, verst))
        dreiecke = {"lod0": _objekt_dreiecke(j, gr, z)}           # wie zustaende.json: nur die Zustandsknoten
        modell = {"lod0": n_modell}                                # das ganze Modell, so wie es sichtbar ist
        for lod, jl, bl, grl in lods:
            zl, vl = _auswahl(grl, z)
            dreiecke[lod] = _objekt_dreiecke(jl, grl, z)
            modell[lod] = _dreiecke(jl, bl, _sichtbare_netze(jl, zl, vl))[0]
        # Hülle, Höhe und Grundfläche: nur die Objekte mit Zuständen (im gewählten Zustand), nicht das ganze Modell
        objekt_netze = []
        for g in gr:
            i = g["zustaende"].get(z, g["zustaende"].get("intakt"))
            if i is not None:
                objekt_netze += _unter_netze(j["nodes"], i, _welt(j["nodes"], i))
        tris = _dreiecke(j, bin_, objekt_netze)[1] if objekt_netze else tris
        if len(tris):
            pts = tris.reshape(-1, 3)
            lo, hi = pts.min(0), pts.max(0)
            huelle = {"min": lo.round(4).tolist(), "max": hi.round(4).tolist()}
        else:
            lo = hi = None
            huelle = None
        e = {"name": z, "text": text(z), "knoten": [p for p in (_pfade(j["nodes"], _eltern(j["nodes"]))[g["zustaende"][z]]
                                                             for g in gr if z in g["zustaende"])],
             "objekte": sum(1 for g in gr if z in g["zustaende"]),
             "dreiecke": dreiecke, "dreiecke_modell": modell, "huelle": huelle,
             "hoehe_max": round(float(hi[1]), 4) if hi is not None else 0.0,
             "unterkante": round(float(lo[1]), 4) if lo is not None else None,
             "grundflaeche": [round(float(hi[0] - lo[0]), 4), round(float(hi[2] - lo[2]), 4)] if hi is not None else [0, 0],
             "bruchstuecke": _bruchstuecke(j, bin_, gr, z) if z != "intakt" else [],
             "kollision": list((b_zust.get(z) or {}).get("kollision") or [])}
        zust.append(e)
    intakt = next((e for e in zust if e["name"] == "intakt"), None)
    for e in zust:
        e["pruefung"] = _pruefen(e, intakt, gr, j, b_zust.get(e["name"]) if beilage is not None else None)
        e["ok"] = all(x["ok"] is not False for x in e["pruefung"])
        for b in e["bruchstuecke"]:
            b.pop("_tris", None)
    return {"quelle": "eigen", "glb": str(glb_pfad), "zustaende": zust if gr else [],
            "objekte": [{"name": g["name"], "zustaende": _reihenfolge(g["zustaende"])} for g in gr],
            "beilage": beilage is not None, "beilage_fehler": beilage_fehler,
            "ursprung": (beilage or {}).get("ursprung"), "uebergaenge": (beilage or {}).get("uebergaenge") or []}


def _werkzeug():
    """Datendienst des Schaden-Werkzeugs (``core.dienste.schaden``: messen, pruefen, lod_dateien), falls vorhanden."""
    import importlib
    try:
        m = importlib.import_module("core.dienste.schaden")
    except Exception:  # noqa: BLE001 – fehlt oder lässt sich nicht laden: dann nur die eigene Lesefunktion
        return None
    return m if all(callable(getattr(m, f, None)) for f in ("messen", "pruefen", "lod_dateien", "lesen")) else None


def _mit_werkzeug(d: dict, glb_pfad: Path) -> dict:
    """Ergänzt die eigene Sicht um die Gesamtprüfung des Werkzeugs (je LOD, Ursprung, Budget aus dem Manifest …) und,
    falls die Beilage fehlt, um seinen Kollisionsvorschlag je Zustand."""
    w = _werkzeug()
    if w is None or not d.get("zustaende"):
        return d
    try:
        if w.lesen(glb_pfad) is None:
            return d
        lods = w.lod_dateien(glb_pfad.parent) if glb_pfad.name == "modell.glb" else {"lod0": glb_pfad}
        lods = lods if "lod0" in lods else {"lod0": glb_pfad}
        if glb_pfad.name == "modell.glb" and callable(getattr(w, "version_pruefen", None)):
            erg = w.version_pruefen(glb_pfad.parent)
        else:
            erg = w.pruefen(lods, beilage_lesen(glb_pfad.parent)[0], None)
        d["pruefung_gesamt"] = [{"ok": p.get("ok"), "text": (f"{p['punkt']}: " if p.get("punkt") else "") + str(p.get("text", ""))}
                                for p in erg.get("punkte", [])]
        d["ok_gesamt"] = erg.get("ok")
        if not d.get("beilage"):
            vorschlag = {z["name"]: z.get("kollision") or [] for z in w.messen(lods).get("zustaende", [])}
            for e in d["zustaende"]:
                if not e.get("kollision") and vorschlag.get(e["name"]):
                    e["kollision"] = vorschlag[e["name"]]
                    e["kollision_vorschlag"] = True
        d["quelle"] = "eigen+werkzeug"
    except Exception as e:  # noqa: BLE001 – das Werkzeug ist eine Ergänzung, kein Muss
        d["werkzeug_fehler"] = f"{type(e).__name__}: {e}"
    return d


def schaden_lesen(glb_pfad) -> dict:
    """Schadenszustände einer GLB (und ihrer Beilage) für den Prüfstand.

    Rückgabe: {quelle, glb, zustaende: [{name, text, knoten: [pfad], objekte, dreiecke: {lod0, lod1?, lod2?} (nur die
    Zustandsknoten, wie in zustaende.json), dreiecke_modell: {…} (ganzes sichtbares Modell),
    huelle, hoehe_max, unterkante, grundflaeche: [B, T], bruchstuecke: [{knoten, name, masse_anteil, schwerpunkt,
    unterkante}], kollision: [{mitte, groesse, drehung_y}], pruefung: [{ok, text}], ok}], objekte, beilage,
    beilage_fehler, ursprung, uebergaenge}. Ohne Zustände ist ``zustaende`` leer. Gibt es das Schaden-Werkzeug
    (``core.dienste.schaden``), kommen ``pruefung_gesamt`` (seine Prüfpunkte über alle Zustände und LODs) und
    ``ok_gesamt`` dazu; fehlt die Beilage, nimmt der Prüfstand seinen Kollisionsvorschlag (``kollision_vorschlag``)."""
    glb_pfad = Path(glb_pfad)
    return _mit_werkzeug(_eigen_lesen(glb_pfad), glb_pfad)


# ---------------------------------------------------------------------------------------------------------------------
# Wunsch-Markierungen aus dem Prüfstand

def pose_text(pose: dict | None, zustand: str | None = None) -> str:
    """Kurzbeschreibung für Wunschkarte und Nachbesserungs-Text: „Zustand platt · Turm +45° · Clip Schwenk bei 0,50 s“."""
    teile = []
    if zustand and zustand != "intakt":
        teile.append(f"Zustand {text(zustand)}")
    p = pose or {}
    if p.get("art") == "clip" and p.get("clip"):
        if p.get("stelle") in ("ende", "mitte", "anfang") and p.get("zeit") is None:
            teile.append(f"Clip {p['clip']} ({p['stelle']})")
        else:
            teile.append(f"Clip {p['clip']} bei {float(p.get('zeit') or 0):.2f} s".replace(".", ","))
    elif p.get("gelenke"):
        for n, w in p["gelenke"].items():
            if abs(float(w)) > 1e-9:
                teile.append(f"{n} {float(w):+.1f}°".replace(".", ",").replace("-", "−"))
    elif p.get("name") and p.get("quelle") != "pruefstand":
        teile.append(str(p["name"]))
    return " · ".join(teile)


def pose_aus_stand(gelenke: dict[str, float] | None, clip: dict | None) -> dict | None:
    """Pose einer Prüfstand-Markierung (Format wie UI8: art gelenke|clip), None = Grundstellung."""
    if clip and clip.get("name"):
        p = {"art": "clip", "clip": clip["name"], "zeit": round(float(clip.get("zeit") or 0), 4), "quelle": "pruefstand"}
    else:
        g = {n: round(float(w), 4) for n, w in (gelenke or {}).items() if abs(float(w)) > 1e-6}
        if not g:
            return None
        p = {"art": "gelenke", "gelenke": g, "quelle": "pruefstand"}
    p["name"] = "Prüfstand: " + (pose_text(p) or "Grundstellung")
    return p


def kollision_welt(box: dict) -> dict | None:
    """Kollisionsbox aus zustaende.json geprüft und vereinheitlicht: {mitte, groesse, drehung_y} oder None."""
    try:
        m = [float(x) for x in box.get("mitte", [])][:3]
        g = [float(x) for x in box.get("groesse", [])][:3]
        d = float(box.get("drehung_y") or 0.0)
    except (TypeError, ValueError, AttributeError):
        return None
    if len(m) != 3 or len(g) != 3 or not all(math.isfinite(x) for x in m + g + [d]):
        return None
    return {"mitte": m, "groesse": [abs(x) for x in g], "drehung_y": d}


__all__ = ["ZUSTAENDE", "TEXT", "text", "gruppen", "beilage_lesen", "schaden_lesen", "pose_text", "pose_aus_stand",
           "kollision_welt"]
