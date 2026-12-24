"""Zustandskennzeichen nach den Konventionen eines Projekts: Sichtbarkeit über extras bzw. Knotennamen statt
KHR_node_visibility.

Unser Format (``<name>_<zustand>`` + ``extras.zustand`` + KHR_node_visibility, siehe core/dienste/schaden.py) ist der
Standard und braucht keine Regeln. Bringt ein Projekt eigene Kennzeichen mit (vorhandene Konventionen haben Vorrang),
stehen sie als Regelsatz in den Projekteinstellungen ``projekt.toml``::

    [[konventionen.zustaende.regeln]]
    id = "wrack"
    extras = "nur_wrack"            # extras-Schlüssel (Wert wahr) …
    art = "schaden"
    zustand = "zerstoert"
    wirkung = "ersetzt"
    ersetzt_aus = "ersetzt"         # extras-Schlüssel mit den ersetzten Knotenpfaden („A/B,C“)

    [[konventionen.zustaende.regeln]]
    id = "schaden_name"
    knoten = "schaden|beschaedigt"  # … oder Knotennamen-Muster (Regex auf den ganzen Namen, ohne Groß/klein)
    art = "schaden"
    zustand = "beschaedigt"

Felder einer Regel: ``id``, ``extras`` | ``knoten``, ``art`` (schaden|bau|betrieb|phase), ``zustand`` (Name),
``zustand_aus`` (extras-Schlüssel, dessen Wert der Zustandsname ist), ``namen`` ({Wert: Zustandsname}),
``text_aus`` (extras-Schlüssel für die Anzeige), ``wirkung`` (zusaetzlich|ersetzt; ersetzt ohne Liste = ersetzt das
übrige Modell), ``ersetzt_aus``, ``verborgen`` (Standard true; Bauphasen: false), ``ordnung_aus`` (Reihenfolge der
Bauphasen). Die erste passende Regel gilt. Ein anderes Spiel bringt so seine eigenen Regeln mit.

Ohne Regeln ändert sich nichts. Mit Regeln sind die Knoten im Grundzustand ausgeblendet (``glb.info`` und
``glb.ausgeblendet`` mit Regeln), zählen nicht zu Dreiecken und Hülle; jeder Zustand wird einzeln gemessen
(``zustaende``), die Prüfliste prüft das Budget je sichtbarem Zustand (``pruefpunkte``).

Welche Regeln gelten: ``regeln(quelle)`` – ``quelle`` ist eine Datei im Projekt (der nächste Ordner darüber mit
``projekt.toml``) oder eine Projekt-id. ``regeln_setzen([...])`` legt sie für den Prozess fest (Tests, Werkzeuge).

Schnittstelle für die Anzeige (Prüfstand, 3D-Ansicht): ``zustaende(glb)`` bzw. ``chips(glb)`` – siehe dort.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

# allgemeine englische Werte → unsere Zustandsnamen (eine Regel kann eigene ``namen`` mitbringen)
NAMEN = {"damaged": "beschaedigt", "damage": "beschaedigt", "destroyed": "zerstoert", "wreck": "zerstoert",
         "intact": "intakt", "scaffold": "geruest", "loading": "laden"}
TEXTE = {"zerstoert": "Zerstört", "beschaedigt": "Beschädigt", "geruest": "Gerüst", "betrieb": "Betrieb",
         "laden": "Laden", "besetzt": "Besetzt", "intakt": "Intakt"}
ARTEN = {"schaden": "Schaden", "bau": "Bau", "betrieb": "Betrieb", "phase": "Bauphase"}

_REGELN: list[dict] | None = None        # gesetzt per regeln_setzen
_CACHE: dict = {}


def _projekt_toml(quelle) -> Path | None:
    if quelle is None or isinstance(quelle, dict):
        return None
    q = str(quelle)
    if "/" not in q and "\\" not in q and not q.endswith((".glb", ".gltf")):
        try:
            from core.dienste import projekte
            p = projekte.projekt_pfad(q) / "projekt.toml"
            return p if p.is_file() else None
        except Exception:  # noqa: BLE001
            return None
    p = Path(q).resolve()
    for d in [p] + list(p.parents):
        if (d / "projekt.toml").is_file():
            return d / "projekt.toml"
    return None


def regeln_projekt(projekt_toml) -> list[dict]:
    """Regelsatz aus ``[konventionen.zustaende]`` einer projekt.toml (leer, wenn keiner da ist)."""
    p = Path(projekt_toml)
    try:
        key = (str(p), p.stat().st_mtime_ns)
    except OSError:
        return []
    if key not in _CACHE:
        try:
            with open(p, "rb") as f:
                t = tomllib.load(f)
        except (OSError, ValueError):
            t = {}
        z = ((t.get("konventionen") or {}).get("zustaende") or {})
        if len(_CACHE) > 32:
            _CACHE.clear()
        _CACHE[key] = [r for r in (z.get("regeln") or []) if isinstance(r, dict) and (r.get("extras") or r.get("knoten"))]
    return _CACHE[key]


def regeln(quelle=None) -> list[dict]:
    """Gültige Regeln: per ``regeln_setzen`` festgelegt, sonst der Regelsatz des Projekts, zu dem ``quelle`` gehört
    (Dateipfad oder Projekt-id), sonst keine (nur unser Format)."""
    if _REGELN is not None:
        return _REGELN
    p = _projekt_toml(quelle)
    return regeln_projekt(p) if p else []


def regeln_setzen(liste: list[dict] | None) -> None:
    """Regeln für diesen Prozess festlegen (None = wieder aus dem Projekt)."""
    global _REGELN
    _REGELN = list(liste) if liste is not None else None


def _wahr(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() not in ("", "0", "false", "nein", "no")
    return bool(v)


def regel_fuer(knoten: dict, regeln_liste: list[dict] | None = None) -> dict | None:
    """Erste passende Regel für einen Knoten (oder None). Ohne ``regeln_liste``: nur per ``regeln_setzen`` gesetzte."""
    liste = regeln_liste if regeln_liste is not None else (_REGELN or [])
    if not liste:
        return None
    ex = (knoten or {}).get("extras") or {}
    if ex.get("kennzeichen_aus"):                       # in einer Zustandskopie bewusst sichtbar (nur_sichtbar)
        return None
    name = (knoten or {}).get("name") or ""
    for r in liste:
        if r.get("extras"):
            if r["extras"] in ex and _wahr(ex[r["extras"]]):
                return r
        elif r.get("knoten"):
            if name and re.fullmatch(r["knoten"], name, flags=re.IGNORECASE):
                return r
    return None


def verborgen(knoten: dict, regeln_liste: list[dict] | None = None) -> bool:
    """True, wenn der Knoten nach einer Kennzeichen-Regel im Grundzustand nicht sichtbar ist."""
    r = regel_fuer(knoten, regeln_liste)
    return bool(r) and r.get("verborgen", True) is not False


def _slug(s: str, namen: dict | None = None) -> str:
    if namen and str(s) in namen:
        return str(namen[str(s)])
    s = str(s).strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return (namen or {}).get(s) or NAMEN.get(s, s) or "zustand"


def _zustand_von(r: dict, knoten: dict) -> tuple[str, str]:
    ex = knoten.get("extras") or {}
    wert = ex.get(r["zustand_aus"]) if r.get("zustand_aus") else None
    namen = r.get("namen") if isinstance(r.get("namen"), dict) else None
    z = _slug(wert, namen) if isinstance(wert, str) and wert.strip() else r.get("zustand") or _slug(knoten.get("name", ""))
    text = ex.get(r["text_aus"]) if r.get("text_aus") else None
    if not (isinstance(text, str) and text.strip()):
        text = TEXTE.get(z, z.replace("_", " ").capitalize())
    return z, text


# ---------------------------------------------------------------------------------------------------------------------
# Zustände einer GLB

def _khr_aus(n: dict) -> bool:
    s = ((n or {}).get("extensions") or {}).get("KHR_node_visibility")
    return isinstance(s, dict) and s.get("visible", True) is False


def _json(glb_oder_j):
    if isinstance(glb_oder_j, dict):
        return glb_oder_j
    from core.dienste import glb as glb_info
    return glb_info._json_chunk(Path(glb_oder_j))


def _regeln_fuer(glb_oder_j, regeln_liste):
    if regeln_liste is not None:
        return regeln_liste
    return regeln(None if isinstance(glb_oder_j, dict) else glb_oder_j)


def analysieren(glb_oder_j, regeln_liste: list[dict] | None = None) -> dict:
    """Rohdaten: {standard: set[int], gruppen: [...], phasen: [...], pfad: {index: pfad}, hinweise: [...]}."""
    from werkzeuge.blender import _glb_bau as gb
    j = _json(glb_oder_j)
    rl = _regeln_fuer(glb_oder_j, regeln_liste)
    nodes = j.get("nodes", [])
    pfad = {i: p for p, i in gb.pfade(j).items()}
    kinder = {i: list(n.get("children", [])) for i, n in enumerate(nodes)}
    eltern = gb.eltern(j)
    wurzeln = [i for i in gb.wurzeln(j) if i < len(nodes)]

    def unterbaum(i: int) -> set[int]:                 # ohne per KHR ausgeblendete Teile (eigene Zustände)
        out, stapel = set(), [i]
        while stapel:
            k = stapel.pop()
            if k in out or k >= len(nodes) or (k != i and _khr_aus(nodes[k])):
                continue
            out.add(k)
            stapel += kinder.get(k, [])
        return out

    def vorfahren(i: int) -> set[int]:
        out = set()
        while i in eltern and eltern[i] not in out:
            i = eltern[i]
            out.add(i)
        return out

    standard: set[int] = set()
    stapel = list(wurzeln)
    while stapel:
        k = stapel.pop()
        if k in standard or _khr_aus(nodes[k]) or verborgen(nodes[k], rl):
            continue
        standard.add(k)
        stapel += kinder.get(k, [])

    gruppen: dict[tuple, dict] = {}
    phasen: list[dict] = []
    hinweise: list[str] = []
    for i, n in enumerate(nodes):
        r = regel_fuer(n, rl)
        if not r or _khr_aus(n):
            continue
        if any(verborgen(nodes[v], rl) or _khr_aus(nodes[v]) for v in vorfahren(i)):
            continue                                    # liegt schon in einem markierten Unterbaum
        z, text = _zustand_von(r, n)
        if r.get("art") == "phase" or r.get("verborgen", True) is False:
            ex = n.get("extras") or {}
            try:
                ordnung = float(ex.get(r.get("ordnung_aus") or "", len(phasen)))
            except (TypeError, ValueError):
                ordnung = float(len(phasen))
            phasen.append({"index": i, "pfad": pfad.get(i, n.get("name", "")), "zustand": z, "text": text,
                           "ordnung": ordnung, "regel": r.get("id")})
            continue
        g = gruppen.setdefault((r.get("art", "schaden"), z), {
            "art": r.get("art", "schaden"), "zustand": z, "text": text, "regel": r.get("id"), "knoten": [],
            "wirkung": r.get("wirkung", "zusaetzlich"), "ersetzt": set(), "ersetzt_pfade": []})
        g["knoten"].append(i)
        liste = (n.get("extras") or {}).get(r["ersetzt_aus"]) if r.get("ersetzt_aus") else None
        if isinstance(liste, str):
            liste = [x for x in (s.strip() for s in liste.split(",")) if x]
        for p in liste or []:
            try:
                k = gb.suchen(j, str(p))
            except (KeyError, ValueError):
                hinweise.append(f"{pfad.get(i)}: ersetzter Knoten „{p}“ fehlt")
                continue
            g["ersetzt"].add(k)
            g["ersetzt_pfade"].append(pfad.get(k, str(p)))
        if g["wirkung"] == "ersetzt" and not liste:
            g["ersetzt_alles"] = True
    phasen.sort(key=lambda p: p["ordnung"])
    return {"j": j, "nodes": nodes, "standard": standard, "gruppen": list(gruppen.values()), "phasen": phasen,
            "pfad": pfad, "hinweise": hinweise, "unterbaum": unterbaum, "vorfahren": vorfahren}


def _wurzeln_von(menge: set[int], eltern: dict) -> list[int]:
    return sorted(i for i in menge if eltern.get(i) not in menge)


def zustaende(glb_oder_j, messen: bool = True, regeln_liste: list[dict] | None = None) -> dict:
    """Alle Sichtbarkeitszustände nach Kennzeichen.

    Rückgabe ``{"standard": Z, "zustaende": [Z, …], "hinweise": [str]}`` mit je Zustand Z::

        {"id": "kennzeichen:schaden:zerstoert", "name": "Zerstört", "art": "sichtbarkeit", "gruppe": "schaden",
         "zustand": "zerstoert", "knoten": ["Zerstoert"], "zeigen": ["Zerstoert"],
         "verbergen": ["Weiche/Gleis", …], "sichtbar": [Knotenindizes], "regel": "damage_only",
         "dreiecke": 2109, "bbox_min": […], "bbox_max": […], "masse": […], "abspielen": None, "abweichung": 0.0,
         "tip": "…"}

    Anzeigen: alle Knoten sichtbar schalten, dann die Unterbäume in ``verbergen`` ausblenden (Pfade wie
    freilauf._pfade). ``sichtbar`` sind die Indizes, deren Netze in diesem Zustand gezählt werden.
    ``standard`` ist der Grundzustand (alle Kennzeichen-Knoten aus). Gruppen: schaden (zusätzlich oder ersetzend),
    bau (Gerüst), betrieb (``state_only``), phase (Bauphase k = Phasen bis k + Gerüst). ``zustaende`` ist leer, wenn
    das Modell keine Kennzeichen hat."""
    a = analysieren(glb_oder_j, regeln_liste)
    nodes, standard, pfad = a["nodes"], a["standard"], a["pfad"]
    unterbaum, vorfahren = a["unterbaum"], a["vorfahren"]
    from werkzeuge.blender import _glb_bau as gb
    eltern = gb.eltern(a["j"])
    alle = set(range(len(nodes)))
    khr = set().union(*(unterbaum(i) for i, n in enumerate(nodes) if _khr_aus(n)))

    def eintrag(zid, name, gruppe, zustand, sichtbar, knoten, regel, tip):
        sichtbar = set(sichtbar) - khr
        aus = alle - sichtbar
        # Knoten mit sichtbaren Nachfahren bleiben stehen (nur ihr Netz zählt nicht)
        aus_baum = {i for i in aus if not (unterbaum(i) & sichtbar)}
        z = {"id": zid, "name": name, "art": "sichtbarkeit", "gruppe": gruppe, "zustand": zustand,
             "knoten": [pfad.get(k, "") for k in knoten], "zeigen": [pfad.get(k, "") for k in knoten],
             "verbergen": [pfad.get(k, "") for k in _wurzeln_von(aus_baum, eltern)],
             "netz_verbergen": [pfad.get(k, "") for k in sorted(aus - aus_baum) if "mesh" in nodes[k]],
             "sichtbar": sorted(sichtbar), "regel": regel, "abspielen": None, "abweichung": 0.0, "tip": tip}
        return z

    out = []
    phasen = a["phasen"]
    bau = [g for g in a["gruppen"] if g["art"] == "bau"]
    for g in a["gruppen"]:
        if g["art"] == "bau" and phasen:
            continue                                    # Gerüst gehört zu den Bauphasen
        zeigen = set().union(*(unterbaum(k) for k in g["knoten"]))
        if g.get("ersetzt_alles"):
            basis = {i for i in standard if "mesh" not in nodes[i]}
            weg = set()
        else:
            basis = set(standard)
            weg = set().union(*(unterbaum(k) for k in g["ersetzt"])) if g["ersetzt"] else set()
        sichtbar = (basis - weg) | zeigen | set().union(*(vorfahren(k) for k in g["knoten"]))
        art_text = ARTEN.get(g["art"], g["art"])
        tip = f"{art_text}: {g['text']} – Knoten {', '.join(pfad.get(k, '') for k in g['knoten'])}"
        if g.get("ersetzt_alles"):
            tip += ", ersetzt das übrige Modell"
        elif g["ersetzt_pfade"]:
            tip += f", ersetzt {', '.join(g['ersetzt_pfade'])}"
        out.append(eintrag(f"kennzeichen:{g['art']}:{g['zustand']}", g["text"], g["art"], g["zustand"], sichtbar,
                           g["knoten"], g["regel"], tip + f" (Kennzeichen {g['regel']})."))
    gerueste = set().union(*(unterbaum(k) for g in bau for k in g["knoten"])) if bau else set()
    for k, ph in enumerate(phasen):
        spaeter = set().union(*(unterbaum(p["index"]) for p in phasen[k + 1:])) if k + 1 < len(phasen) else set()
        sichtbar = (standard - spaeter) | gerueste | set().union(*(vorfahren(x) for x in gerueste))
        out.append(eintrag(f"kennzeichen:phase:{ph['zustand']}", f"Bauphase {k + 1}: {ph['text']}", "phase",
                           ph["zustand"], sichtbar, [ph["index"]], ph["regel"],
                           f"Bauphase {k + 1} von {len(phasen)} ({ph['text']}): Phasen bis {ph['pfad']}"
                           + (" mit Gerüst" if gerueste else "") + "."))
    std = eintrag("kennzeichen:standard", "Grundzustand", "standard", "standard", standard, [], None,
                  "Grundzustand: alle Kennzeichen-Knoten ausgeblendet.")
    if messen and not isinstance(glb_oder_j, dict):
        from core.dienste import glb as glb_info
        for z in [std] + out:
            gi = glb_info.info(glb_oder_j, sichtbar=set(z["sichtbar"]))
            z.update({k: gi[k] for k in ("dreiecke", "surfaces", "bbox_min", "bbox_max", "masse")})
    return {"standard": std, "zustaende": out, "hinweise": a["hinweise"]}


def chips(glb_pfad) -> list[dict]:
    """Zustände für die Chips der 3D-Ansicht/des Prüfstands (ohne Grundzustand = Ruhe). Leer ohne Kennzeichen."""
    try:
        return zustaende(glb_pfad)["zustaende"]
    except Exception:  # noqa: BLE001 – Zustände sind eine Hilfe, kein Muss
        return []


def hat_kennzeichen(glb_oder_j, regeln_liste: list[dict] | None = None) -> bool:
    rl = _regeln_fuer(glb_oder_j, regeln_liste)
    if not rl:
        return False
    j = _json(glb_oder_j)
    return any(regel_fuer(n, rl) for n in j.get("nodes", []))


def nur_sichtbar(j: dict, sichtbar: set[int], regeln_liste: list[dict] | None = None) -> dict:
    """GLB-JSON (Kopie) für Vorschaubilder: Netze außerhalb von ``sichtbar`` entfernt (Knoten bleiben leer stehen),
    sichtbare Kennzeichen-Knoten bekommen ``extras.kennzeichen_aus = true`` und gelten in der Kopie als normal."""
    j = json.loads(json.dumps(j))
    for i, n in enumerate(j.get("nodes", [])):
        if i not in sichtbar:
            n.pop("mesh", None)
            n.pop("skin", None)
        elif regel_fuer(n, regeln_liste):
            n.setdefault("extras", {})["kennzeichen_aus"] = True
        ext = n.get("extensions") or {}
        if "KHR_node_visibility" in ext and i in sichtbar:
            ext.pop("KHR_node_visibility")
    return j


def sichtbar_fuer(glb_oder_j, zustand_id: str, regeln_liste: list[dict] | None = None) -> set[int]:
    """Sichtbare Knotenindizes eines Zustands (``kennzeichen:…``-id oder ``kennzeichen:standard``)."""
    d = zustaende(glb_oder_j, messen=False, regeln_liste=regeln_liste)
    for z in [d["standard"]] + d["zustaende"]:
        if z["id"] == zustand_id:
            return set(z["sichtbar"])
    raise KeyError(f"Zustand „{zustand_id}“ nicht gefunden")


# ---------------------------------------------------------------------------------------------------------------------
# Prüfliste

def pruefpunkte(version_dir, budget: int | None = None, budget_zustaende: dict | None = None) -> list[dict]:
    """Einträge für ``versionen.pruefliste``: Dreiecke und Hülle je sichtbarem Zustand (LOD0), fehlende ersetzte
    Knoten. Leer, wenn das Modell keine Kennzeichen hat. ``budget_zustaende``: {zustand: höchstens} (z. B. aus dem
    Auftrag ``max_dreiecke_zustaende``), sonst gilt ``budget`` für jeden Zustand."""
    vd = Path(version_dir)
    glb = vd / "modell.glb"
    if not glb.is_file() or not hat_kennzeichen(glb):
        return []
    d = zustaende(glb)
    if not d["zustaende"]:
        return []
    budget_zustaende = budget_zustaende or {}
    teile, ok = [], True
    for z in [d["standard"]] + d["zustaende"]:
        grenze = budget_zustaende.get(z["zustand"], budget_zustaende.get(z["id"], budget))
        zu_viel = bool(grenze) and z["dreiecke"] > int(grenze)
        ok = ok and not zu_viel
        m = " × ".join(f"{x:.2f}".replace(".", ",") for x in z["masse"])
        teile.append(f"{z['name']} {z['dreiecke']}" + (f"/{int(grenze)}" if grenze else "")
                     + (" (zu viel)" if zu_viel else "") + f" [{m} m]")
    out = [{"punkt": "Zustände: Dreiecke je Zustand", "ok": ok if budget or budget_zustaende else None,
            "text": "; ".join(teile)}]
    if d["hinweise"]:
        out.append({"punkt": "Zustände: Kennzeichen", "ok": False, "text": "; ".join(d["hinweise"])})
    return out


__all__ = ["regeln", "regeln_projekt", "regeln_setzen", "regel_fuer", "verborgen", "analysieren", "zustaende",
           "chips", "hat_kennzeichen", "nur_sichtbar", "sichtbar_fuer", "pruefpunkte"]
