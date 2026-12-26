"""Zustände eines Modells: Ruhe, ausgefahren, ausgeklappt … – gewonnen aus Animations-Clips und Gelenken (numpy, ohne Qt).

Ein Klappteil liegt in der Datei meist zusammengeklappt (Ruhelage); wie es ausgeklappt aussieht, zeigt erst ein Clip.
``ermitteln`` macht daraus eine kurze Liste von Zuständen, die die 3D-Ansicht als Chips anbietet:

* **Ruhe** – die Stellung aus der Datei.
* je Clip seine **markante Stellung**: das Ende, bei Schleifen (Anfang = Ende) die Mitte, bei reinen Posen-Clips
  (bewegt sich nicht) die Pose selbst. Gleiche Stellungen werden zusammengefasst („ausfahren“ endet dort, wo die Pose
  „ausgefahren“ steht → ein Zustand „Ausgefahren“, abgespielt wird „ausfahren“).
* ohne Clips: je Gelenk die weiteste Stellung (Grenze, sonst 90°).
* ``extras.zustaende`` (Szene, Asset oder Wurzelknoten, auch unter ``extras.knetomati``) ersetzt die Automatik:
  ``[{"name": "Offen", "clip": "oeffnen", "stelle": "ende"}, {"name": "Turm quer", "gelenke": {"Turm": 90}}]``.

Dazu: ``hauptzustand`` (die „ausgefahrene“ Stellung für Vorschaubilder), ``posiertes_glb`` (Kopie der GLB in einer
Stellung, z. B. für Blender-Vorschauen) und ein neutraler Bild-Cache unter ``<werkstatt>/cache/zustand_vorschau``
für Vorschaubilder bestehender Versionen (die Versionsordner bleiben unberührt).
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
from pathlib import Path

import numpy as np

from core.dienste import glb as glb_info
from core.dienste import glb_geometrie as gg

RUHE_ID = "ruhe"
MAX_GELENK_ZUSTAENDE = 6
_PFAD_SLOT = {"translation": 0, "rotation": 1, "scale": 2}
_HAUPT_WORT = re.compile(r"aus|offen|auf|open|deploy|extend|unfold", re.I)


# ---------------------------------------------------------------------------------------------------------------------
# Namen

_PRAEFIXE = ("zurueck", "zurück", "hinaus", "heraus", "runter", "hoch", "weg", "aus", "ein", "auf", "vor", "ab", "an",
             "zu", "um")
_STARK = {"fahren": "fahren", "ziehen": "zogen", "schieben": "schoben", "heben": "hoben", "werfen": "worfen",
          "nehmen": "nommen", "schliessen": "schlossen", "schließen": "schlossen", "laufen": "laufen", "biegen": "bogen",
          "brechen": "brochen", "steigen": "stiegen", "springen": "sprungen", "gehen": "gangen", "fallen": "fallen",
          "lassen": "lassen", "halten": "halten", "schlagen": "schlagen", "spannen": "spannt"}


def _schoen(name: str) -> str:
    t = re.sub(r"[_\s]+", " ", str(name or "")).strip()
    return t[:1].upper() + t[1:] if t else "Zustand"


def partizip(name: str) -> str | None:
    """„ausklappen“ → „ausgeklappt“, „Ausfahren“ → „Ausgefahren“ (kleine Faustregel für Clipnamen; sonst None)."""
    worte = re.sub(r"[_\s]+", " ", str(name or "")).strip().split(" ")
    if not worte or not worte[-1]:
        return None
    w = worte[-1]
    low = w.lower()
    for p in _PRAEFIXE:
        if low.startswith(p) and low.endswith("en") and len(low) >= len(p) + 4:
            stamm = low[len(p):]
            if stamm in _STARK:
                rest = _STARK[stamm]
            else:
                s = stamm[:-2]
                rest = s + ("et" if s.endswith(("t", "d")) else "t")
            neu = p + "ge" + rest
            if w[:1].isupper():
                neu = neu[:1].upper() + neu[1:]
            return " ".join(worte[:-1] + [neu])
    return None


def slug(name: str) -> str:
    s = re.sub(r"[^0-9a-zäöüß]+", "_", str(name or "").lower()).strip("_")
    return s[:40] or "zustand"


# ---------------------------------------------------------------------------------------------------------------------
# GLB lesen: Ruhe-TRS, Clips abtasten, Messpunkte

def _eltern(nodes) -> dict[int, int]:
    return {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}


def _ruhe_trs(nodes) -> list[list[list[float]]]:
    return [[list(n.get("translation", (0, 0, 0))), list(n.get("rotation", (0, 0, 0, 1))), list(n.get("scale", (1, 1, 1)))]
            for n in nodes]


def _kanaele(j, bin_, anim) -> tuple[list, float]:
    out, dauer = [], 0.0
    for c in anim.get("channels", []):
        ziel = c.get("target", {})
        pfad = ziel.get("path")
        if pfad not in _PFAD_SLOT or ziel.get("node") is None:
            continue
        s = anim["samplers"][c["sampler"]]
        zt = gg._accessor(j, bin_, s["input"]).reshape(-1).astype(np.float64)
        wt = gg._accessor(j, bin_, s["output"]).astype(np.float64)
        if len(zt):
            out.append((ziel["node"], _PFAD_SLOT[pfad], pfad, zt, wt, s.get("interpolation", "LINEAR")))
            dauer = max(dauer, float(zt[-1]))
    return out, dauer


def _abtasten(kanaele, ruhe, t: float):
    from core.dienste.gelenke import _abtasten as abt
    trs = [[list(x) for x in r] for r in ruhe]
    for ni, slot, pfad, zt, wt, art in kanaele:
        if ni < len(trs):
            trs[ni][slot] = [float(v) for v in abt(zt, wt, art, t, pfad)]
    return trs


def _welt(nodes, eltern, trs) -> dict[int, np.ndarray]:
    from core.dienste.gelenke import _weltmatrizen
    return _weltmatrizen(nodes, eltern, trs)


def _punkte_quellen(j, bin_) -> list[tuple[int, np.ndarray]]:
    """Je sichtbarem Mesh-Knoten die 8 Ecken seiner Hülle (lokal), bei Skins dazu die Knochen als Punkt."""
    from core.dienste.gelenke import _netz_knoten
    nodes = j.get("nodes", [])
    out = []
    for i in _netz_knoten(j):
        lo, hi = None, None
        for p in j["meshes"][nodes[i]["mesh"]].get("primitives", []):
            a = j["accessors"][p.get("attributes", {}).get("POSITION", -1)] if p.get("attributes", {}).get("POSITION") is not None else None
            if not a or not a.get("min") or not a.get("max"):
                continue
            mn, mx = np.asarray(a["min"][:3], float), np.asarray(a["max"][:3], float)
            lo = mn if lo is None else np.minimum(lo, mn)
            hi = mx if hi is None else np.maximum(hi, mx)
        if lo is None or "skin" in nodes[i]:
            continue
        ecken = np.array([[x, y, z, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        out.append((i, ecken))
    for s in j.get("skins", []):
        for ji in s.get("joints", []):
            if ji < len(nodes):
                out.append((ji, np.array([[0.0, 0.0, 0.0, 1.0]])))
    return out


def _punkte(quellen, welt) -> np.ndarray:
    if not quellen:
        return np.zeros((0, 3))
    return np.concatenate([(welt[i] @ e.T).T[:, :3] for i, e in quellen])


def _abstand(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.max(np.linalg.norm(a - b, axis=1))) if len(a) else 0.0


# ---------------------------------------------------------------------------------------------------------------------
# Zustände ermitteln

_CACHE: dict = {}


def ermitteln(glb_pfad, mit_schaden: bool = False) -> dict:
    """Zustände einer GLB.

    Rückgabe: {zustaende: [{id, name, art: ruhe|clip|gelenke, clip?, zeit?, stelle?, gelenke?, abspielen?, zusatz?,
    abweichung, tip}], gelenke: [{name, knoten, art, achse, punkt}] (für die Ansicht), haupt: id|None, quelle:
    auto|datei|keine, schaden: [...]}. Ohne Clips und Gelenke enthält die Liste nur „Ruhe“ (die Ansicht blendet die
    Auswahl dann aus).

    ``schaden`` sind die Sichtbarkeitszustände (Schadenszustände platt, zerbrochen …, siehe ``schaden_zustaende``) –
    eine eigene Art neben Clip und Gelenk. Mit ``mit_schaden=True`` stehen sie zusätzlich hinten in ``zustaende``
    (Art „schaden“: Knoten in ``zeigen`` einblenden, in ``verbergen`` ausblenden; „Ruhe“ = intakt). Dazu kommen die
    Zustände nach vorhandenen Kennzeichen (Art „sichtbarkeit“, siehe ``kennzeichen_zustaende``)."""
    p = Path(glb_pfad)
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns, json.dumps(_kennzeichen_regeln(p), sort_keys=True))
    if key in _CACHE:
        erg = json.loads(_CACHE[key])
    else:
        erg = _ermitteln(p)
        erg["schaden"] = schaden_zustaende(p) + kennzeichen_zustaende(p)
        if len(_CACHE) > 64:
            _CACHE.clear()
        _CACHE[key] = json.dumps(erg)
    if mit_schaden and erg.get("schaden"):
        erg["zustaende"] = erg["zustaende"] + erg["schaden"]
    return erg


def schaden_zustaende(glb_pfad) -> list[dict]:
    """Sichtbarkeitszustände (Schadenszustände) einer GLB als Chips – Art „schaden“:

    ``{"id": "schaden:platt", "name": "Platt", "art": "schaden", "zustand": "platt", "knoten": "Body_platt",
    "basis": "Body", "zeigen": ["Body_platt"], "verbergen": ["Body", "Body_zerbrochen", …], "zerstoert": false,
    "bruchstuecke": [], "abspielen": null, "abweichung": 0.0, "tip": "…"}``

    Ruhe/intakt ist der Basisknoten (die übrigen Zustandsknoten sind in der Datei per KHR_node_visibility
    ausgeblendet). Leer, wenn das Modell keine Schadenszustände hat. Details: core/dienste/schaden.py ``chips``."""
    from core.dienste import schaden
    try:
        return schaden.chips(glb_pfad)
    except Exception:  # noqa: BLE001 – Zustände sind eine Hilfe, kein Muss
        return []


def _kennzeichen_regeln(glb_pfad) -> list[dict]:
    from core.dienste import kennzeichen
    try:
        return kennzeichen.regeln(glb_pfad)
    except Exception:  # noqa: BLE001
        return []


def kennzeichen_zustaende(glb_pfad) -> list[dict]:
    """Zustände nach Kennzeichen, die ein Modell selbst mitbringt (extras-Schlüssel bzw. Knotennamen
    nach dem Regelsatz des Projekts ``[konventionen.zustaende]`` in projekt.toml) – Art „sichtbarkeit“:

    ``{"id": "kennzeichen:schaden:zerstoert", "name": "Zerstört", "art": "sichtbarkeit", "gruppe": "schaden",
    "zustand": "zerstoert", "knoten": ["Zerstoert"], "zeigen": ["Zerstoert"], "verbergen": ["Weiche/Gleis", …],
    "netz_verbergen": [], "sichtbar": [Indizes], "dreiecke": 2109, "masse": […], "tip": "…"}``

    Anzeigen: alles einblenden, dann die Unterbäume in ``verbergen`` (und nur die Netze in ``netz_verbergen``)
    ausblenden. „Ruhe“ ist der Grundzustand: ``kennzeichen.zustaende(glb)["standard"]["verbergen"]`` – diese Knoten
    muss die Ansicht auch in Ruhe ausblenden, weil Betrachter die Konvention nicht kennen. Regeln und Einstellungen:
    core/dienste/kennzeichen.py."""
    from core.dienste import kennzeichen
    return kennzeichen.chips(glb_pfad)


def ruhe_verbergen(glb_pfad) -> list[str]:
    """Knotenpfade, die in der Ruhe-Stellung ausgeblendet sein müssen (Kennzeichen-Knoten wie Wrack, Gerüst,
    Betriebsfahne). Leer, wenn das Modell keine Kennzeichen hat."""
    from core.dienste import kennzeichen
    try:
        if not kennzeichen.hat_kennzeichen(glb_pfad):
            return []
        return kennzeichen.zustaende(glb_pfad, messen=False)["standard"]["verbergen"]
    except Exception:  # noqa: BLE001
        return []


def _ruhe_eintrag(zusatz: str = "", abspielen: str | None = None) -> dict:
    return {"id": RUHE_ID, "name": "Ruhe", "art": "ruhe", "zusatz": zusatz, "abspielen": abspielen, "abweichung": 0.0,
            "tip": "Die Stellung, in der das Modell in der Datei liegt" + (f" ({zusatz})." if zusatz else ".")}


def _gelenk_defs(glb_pfad: Path) -> list[dict]:
    from core.dienste import gelenke
    try:
        info = gelenke.lesen(glb_pfad)
    except Exception:  # noqa: BLE001 – Zustände sind eine Hilfe, kein Muss
        return []
    return [g for g in info.get("gelenke", []) if g.get("knoten") and g["art"] != "knochen" and not g.get("fehlt_in_glb")]


def _ermitteln(glb_pfad: Path) -> dict:
    j, bin_ = gg._chunks(glb_pfad)
    nodes = j.get("nodes", [])
    anims = j.get("animations", []) or []
    defs = _gelenk_defs(glb_pfad)
    js_defs = [{k: g.get(k) for k in ("name", "knoten", "art", "achse", "punkt", "grenzen")} for g in defs]
    datei = _aus_extras(j, anims, defs)
    if datei is not None:
        return {"zustaende": datei, "gelenke": js_defs, "haupt": _haupt_id(datei), "quelle": "datei", "clips": _clipliste(j)}
    clip_ende = {}
    if anims:
        zs = _aus_clips(j, bin_, nodes, anims)
        clip_ende = zs[0].pop("_clip_ende", {}) if zs else {}
    elif defs:
        zs = [_ruhe_eintrag()] + _aus_gelenken(defs)
    else:
        zs = [_ruhe_eintrag()]
    quelle = "auto" if len(zs) > 1 else "keine"
    return {"zustaende": zs, "gelenke": js_defs, "haupt": _haupt_id(zs), "quelle": quelle, "clips": _clipliste(j),
            "clip_ende": clip_ende}


def _clipliste(j) -> list[dict]:
    out = []
    for a in j.get("animations", []) or []:
        d = 0.0
        for s in a.get("samplers", []):
            acc = j["accessors"][s["input"]]
            if acc.get("max"):
                d = max(d, float(acc["max"][0]))
        out.append({"name": a.get("name") or f"Clip {len(out) + 1}", "dauer": round(d, 4)})
    return out


def _aus_clips(j, bin_, nodes, anims) -> list[dict]:
    eltern = _eltern(nodes)
    ruhe = _ruhe_trs(nodes)
    quellen = _punkte_quellen(j, bin_)
    p_ruhe = _punkte(quellen, _welt(nodes, eltern, ruhe))
    groesse = float(np.linalg.norm(p_ruhe.max(0) - p_ruhe.min(0))) if len(p_ruhe) else 1.0
    eps = max(groesse * 0.004, 1e-4)

    def pose(kan, t):
        return _punkte(quellen, _welt(nodes, eltern, _abtasten(kan, ruhe, t)))

    clips = []
    for a in anims:
        kan, dauer = _kanaele(j, bin_, a)
        name = a.get("name") or f"Clip {len(clips) + 1}"
        if not kan:
            continue
        proben = [pose(kan, dauer * k / 8) for k in range(9)] if dauer > 0 else [pose(kan, 0.0)]
        anfang, ende = proben[0], proben[-1]
        statisch = all(_abstand(x, anfang) < eps for x in proben)
        posen_clip = all(float(np.ptp(k[4], axis=0).max(initial=0.0)) < 1e-5 for k in kan)   # Schlüssel überall gleich
        if statisch and not posen_clip:
            continue                     # bewegt nur Unsichtbares (z. B. Antriebsrad ohne Netz): kein eigener Zustand
        schleife = not statisch and _abstand(anfang, ende) < eps
        if statisch or not schleife:
            stelle, zeit, p = "ende", dauer, ende
        else:
            stelle, zeit, p = "mitte", dauer / 2, pose(kan, dauer / 2)
        clips.append({"name": name, "dauer": dauer, "statisch": statisch, "schleife": schleife, "stelle": stelle,
                      "zeit": zeit, "p": p, "anfang": anfang})

    # Gruppen gleicher Stellung (Ruhe zuerst)
    gruppen: list[dict] = [{"p": p_ruhe, "ruhe": True, "clips": []}]
    for c in clips:
        g = next((g for g in gruppen if _abstand(g["p"], c["p"]) < eps), None)
        if g is None:
            g = {"p": c["p"], "ruhe": False, "clips": []}
            gruppen.append(g)
        g["clips"].append(c)

    def startet_in_ruhe(c):
        return _abstand(c["anfang"], p_ruhe) < eps

    def abspiel_clip(g):
        bew = [c for c in g["clips"] if not c["statisch"] and not c["schleife"]]
        namen = {_schoen(c["name"]).lower() for c in g["clips"] if c["statisch"]}
        bew.sort(key=lambda c: (0 if (partizip(c["name"]) or "").lower() in namen else 1,
                                0 if (startet_in_ruhe(c) != g["ruhe"]) else 1))
        if bew:
            return bew[0]["name"]
        sch = [c for c in g["clips"] if c["schleife"]]
        return sch[0]["name"] if sch else None

    out, ids = [], []
    for g in gruppen:
        statisch = [c for c in g["clips"] if c["statisch"]]
        bewegung = [c for c in g["clips"] if not c["statisch"] and not c["schleife"]]
        schleife = [c for c in g["clips"] if c["schleife"]]
        if statisch:
            name = _schoen(statisch[0]["name"])
        elif bewegung:
            name = _schoen(partizip(bewegung[0]["name"]) or f"{_schoen(bewegung[0]['name'])} – Ende")
        elif schleife:
            name = f"{_schoen(schleife[0]['name'])} (Mitte)"
        else:
            name = "Ruhe"
        clipnamen = [c["name"] for c in g["clips"]]
        if g["ruhe"]:
            zusatz = name if g["clips"] and name != "Ruhe" else ""
            e = _ruhe_eintrag(zusatz.lower() if zusatz else "", abspiel_clip(g))
            if clipnamen:
                e["tip"] += " Gleiche Stellung wie: " + ", ".join(clipnamen) + "."
            out.append(e)
            ids.append(e["id"])
            continue
        rep = (statisch or bewegung or schleife)[0]
        art_text = ("Pose aus dem Clip" if rep["statisch"] else
                    "Mitte der Schleife" if rep["schleife"] else "Endstellung von")
        out.append({"id": f"clip:{rep['name']}:{rep['stelle']}", "name": name, "art": "clip", "clip": rep["name"],
                    "zeit": round(rep["zeit"], 5), "stelle": rep["stelle"], "abspielen": abspiel_clip(g),
                    "abweichung": round(_abstand(g["p"], p_ruhe) / (groesse or 1.0), 4),
                    "tip": f"{art_text} „{rep['name']}“" + (f" – gleiche Stellung wie {', '.join(n for n in clipnamen if n != rep['name'])}"
                                                             if len(clipnamen) > 1 else "") + "."})
        ids.append(out[-1]["id"])
    # Wo endet jeder Clip? (fürs Abspielen aus dem Menü: danach steht der passende Zustand)
    ende = {}
    for c in clips:
        if c["schleife"]:
            ziel_p = c["anfang"]
        else:
            ziel_p = c["p"] if c["stelle"] == "ende" else None
        if ziel_p is None:
            continue
        k = next((i for i, g in enumerate(gruppen) if _abstand(g["p"], ziel_p) < eps), None)
        if k is not None:
            ende[c["name"]] = ids[k]
    if out:
        out[0]["_clip_ende"] = ende
    return out


def _gelenk_text(g: dict, wert: float) -> str:
    if g["art"] == "schiene":
        return f"{wert * 1000:+.0f} mm".replace("-", "−")
    t = f"{wert:+.1f}".rstrip("0").rstrip(".").replace(".", ",").replace("-", "−")
    return t + "°"


def _aus_gelenken(defs: list[dict]) -> list[dict]:
    out = []
    for g in defs:
        gr = g.get("grenzen")
        if gr:
            lo, hi = float(gr[0]), float(gr[1])
            wert = hi if abs(hi) >= abs(lo) else lo
        elif g["art"] == "schiene":
            continue
        else:
            wert = 90.0
        if abs(wert) < 1e-6:
            continue
        out.append({"id": f"gelenk:{g['name']}", "name": f"{g['name']} {_gelenk_text(g, wert)}", "art": "gelenke",
                    "gelenke": {g["name"]: wert}, "abspielen": "gelenke", "abweichung": 0.0,
                    "tip": f"Gelenk „{g['name']}“ auf {_gelenk_text(g, wert)}" + (" (Grenze)." if gr else " (zum Ansehen).")})
        if len(out) >= MAX_GELENK_ZUSTAENDE:
            break
    return out


def _aus_extras(j, anims, defs) -> list[dict] | None:
    """``zustaende`` aus extras (Szene, Asset, Wurzelknoten; auch unter ``knetomati``) – None, wenn keine da sind."""
    orte = [j.get("asset", {}).get("extras")]
    szenen = j.get("scenes", [])
    if szenen:
        sz = szenen[j.get("scene", 0) if j.get("scene", 0) < len(szenen) else 0]
        orte.append(sz.get("extras"))
        orte += [j["nodes"][i].get("extras") for i in sz.get("nodes", []) if i < len(j.get("nodes", []))]
    liste = None
    for ex in orte:
        if not isinstance(ex, dict):
            continue
        for k in (ex.get("zustaende"), (ex.get("knetomati") or {}).get("zustaende")):
            if isinstance(k, list) and k:
                liste = k
                break
        if liste:
            break
    if not liste:
        return None
    dauer = {}
    for a in anims:
        d = 0.0
        for s in a.get("samplers", []):
            acc = j["accessors"][s["input"]]
            if acc.get("max"):
                d = max(d, float(acc["max"][0]))
        dauer[a.get("name")] = d
    gnamen = {g["name"] for g in defs}
    out, ruhe_da = [], False
    for i, z in enumerate(liste):
        if not isinstance(z, dict):
            continue
        name = _schoen(z.get("name") or f"Zustand {i + 1}")
        clip = z.get("clip")
        gel = {k: float(v) for k, v in (z.get("gelenke") or {}).items() if k in gnamen} if isinstance(z.get("gelenke"), dict) else {}
        tip = str(z.get("tip") or z.get("beschreibung") or "Zustand aus der Datei.")
        if clip in dauer:
            stelle = z.get("stelle") if z.get("stelle") in ("anfang", "mitte", "ende") else ("zeit" if "zeit" in z else "ende")
            zeit = float(z["zeit"]) if stelle == "zeit" else {"anfang": 0.0, "mitte": dauer[clip] / 2, "ende": dauer[clip]}[stelle]
            out.append({"id": f"datei:{i}", "name": name, "art": "clip", "clip": clip, "zeit": round(zeit, 5), "stelle": stelle,
                        "abspielen": z.get("abspielen") if z.get("abspielen") in dauer else clip, "abweichung": 0.0, "tip": tip})
        elif gel:
            out.append({"id": f"datei:{i}", "name": name, "art": "gelenke", "gelenke": gel, "abspielen": "gelenke",
                        "abweichung": 0.0, "tip": tip})
        elif not ruhe_da and not clip and not z.get("gelenke"):     # unbekannter Clip/Gelenk: auslassen
            e = _ruhe_eintrag()
            e.update(name=name, tip=tip)
            out.insert(0, e)
            ruhe_da = True
    if not out:
        return None
    if not ruhe_da:
        out.insert(0, _ruhe_eintrag())
    return out


def _haupt_id(zs: list[dict], nur_clips: bool = False) -> str | None:
    kand = [z for z in zs if z["art"] != "ruhe" and (z["art"] == "clip" or not nur_clips)]
    if not kand:
        return None
    wort = [z for z in kand if _HAUPT_WORT.search(z["name"]) or _HAUPT_WORT.search(z.get("clip") or "")]
    if wort:
        return max(wort, key=lambda z: z.get("abweichung", 0))["id"]
    return max(kand, key=lambda z: z.get("abweichung", 0))["id"]


def hauptzustand(daten: dict, nur_clips: bool = False) -> dict | None:
    """Die markanteste Stellung (für Vorschaubilder): bevorzugt „aus…/offen/auf…“, sonst die mit der größten Abweichung."""
    hid = _haupt_id(daten.get("zustaende", []), nur_clips) if nur_clips else daten.get("haupt")
    return next((z for z in daten.get("zustaende", []) if z["id"] == hid), None)


def finden(daten: dict, pose: dict | None) -> dict | None:
    """Den Zustand zu einer gespeicherten Pose (Markierung) finden: über id, sonst Clip+Stelle, sonst Name."""
    if not pose:
        return next((z for z in daten.get("zustaende", []) if z["art"] == "ruhe"), None)
    zs = daten.get("zustaende", [])
    for z in zs:
        if z["id"] == pose.get("id"):
            return z
    for z in zs:
        if pose.get("clip") and z.get("clip") == pose.get("clip") and z.get("stelle") == pose.get("stelle"):
            return z
    return next((z for z in zs if z["name"] == pose.get("name")), None)


def pose_von(zustand: dict | None) -> dict | None:
    """Was eine Markierung von ihrem Zustand speichert (None = Ruhe, dann kein Feld ``pose``)."""
    if not zustand or zustand.get("art") == "ruhe":
        return None
    p = {k: zustand[k] for k in ("id", "name", "art", "clip", "zeit", "stelle", "gelenke", "zustand", "knoten")
         if zustand.get(k) is not None}
    return p


# ---------------------------------------------------------------------------------------------------------------------
# GLB in einer Stellung schreiben (für Vorschaubilder)

def _spalten(m: np.ndarray) -> list[float]:
    return [float(x) for x in np.asarray(m, float).T.reshape(-1)]


def posiertes_glb(glb_pfad, zustand: dict, ziel) -> Path:
    """Kopie der GLB, deren Knoten in der Stellung ``zustand`` stehen (Animationen entfernt). Das Original bleibt unberührt."""
    glb_pfad, ziel = Path(glb_pfad), Path(ziel)
    j, bin_ = gg._chunks(glb_pfad)
    nodes = j.get("nodes", [])
    ruhe = _ruhe_trs(nodes)
    if zustand.get("art") == "clip":
        anim = next((a for a in j.get("animations", []) if a.get("name") == zustand.get("clip")), None)
        if anim is None:
            raise ValueError(f"Clip „{zustand.get('clip')}“ nicht gefunden")
        kan, dauer = _kanaele(j, bin_, anim)
        t = {"ende": dauer, "mitte": dauer / 2, "anfang": 0.0}.get(zustand.get("stelle"), float(zustand.get("zeit") or 0))
        trs = _abtasten(kan, ruhe, t)
        for ni in {k[0] for k in kan}:
            if ni < len(nodes):
                n = nodes[ni]
                n.pop("matrix", None)
                n["translation"], n["rotation"], n["scale"] = trs[ni]
    elif zustand.get("art") == "gelenke":
        _gelenke_setzen(glb_pfad, j, zustand.get("gelenke") or {})
    elif zustand.get("art") == "sichtbarkeit" or str(zustand.get("id", "")).startswith("kennzeichen:"):
        from core.dienste import kennzeichen
        rl = kennzeichen.regeln(glb_pfad)              # Regelsatz des Projekts, zu dem die Datei gehört
        j = kennzeichen.nur_sichtbar(j, kennzeichen.sichtbar_fuer(j, zustand["id"], rl), rl)
    elif zustand.get("art") == "schaden":
        # nur den Zustandsknoten behalten (Blender kennt KHR_node_visibility nicht und zeigte sonst alles)
        from werkzeuge.blender import _glb_bau as gb
        j = gb.nur_unterbaum(j, gb.suchen(j, zustand["knoten"]))
    j.pop("animations", None)
    _glb_schreiben(ziel, j, bin_)
    return ziel


def _gelenke_setzen(glb_pfad, j, werte: dict):
    from core.dienste import freilauf as fl
    from core.dienste.gelenke import gelenk_matrix
    nodes = j.get("nodes", [])
    eltern = _eltern(nodes)
    welt = _welt(nodes, eltern, _ruhe_trs(nodes))
    pfade = fl._pfade(j)
    gel_knoten = {}
    for g in _gelenk_defs(Path(glb_pfad)):
        if g["name"] in werte:
            i = pfade.get(g.get("pfad")) if g.get("pfad") else None
            if i is None:
                i = next((k for k, n in enumerate(nodes) if n.get("name") == g["knoten"]), None)
            if i is not None:
                gel_knoten[i] = gelenk_matrix(g, werte[g["name"]])

    def kette(i):                                  # Bewegung aus allen Gelenken über i (Wurzel zuerst), i eingeschlossen
        m, k, liste = np.eye(4), i, []
        while True:
            if k in gel_knoten:
                liste.append(gel_knoten[k])
            if k not in eltern:
                break
            k = eltern[k]
        for g in reversed(liste):
            m = m @ g
        return m
    for i in gel_knoten:
        neu = kette(i) @ welt[i]
        eltern_neu = kette(eltern[i]) @ welt[eltern[i]] if i in eltern else np.eye(4)
        lokal = np.linalg.inv(eltern_neu) @ neu
        n = nodes[i]
        for k in ("translation", "rotation", "scale"):
            n.pop(k, None)
        n["matrix"] = _spalten(lokal)


def _glb_schreiben(ziel: Path, j: dict, bin_: bytes):
    jb = json.dumps(j, ensure_ascii=False).encode("utf-8")
    jb += b" " * (-len(jb) % 4)
    bb = bytes(bin_) + b"\0" * (-len(bin_) % 4)
    teile = [struct.pack("<I4s", len(jb), b"JSON"), jb]
    if bb:
        teile += [struct.pack("<I4s", len(bb), b"BIN\0"), bb]
    rumpf = b"".join(teile)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(rumpf)) + rumpf)


# ---------------------------------------------------------------------------------------------------------------------
# Vorschaubilder der Zustände: in neuen Versionen von Blender (vorschau/zustand_<name>_0.png), für bestehende aus der
# 3D-Ansicht in einen neutralen Cache (die Versionsordner bleiben unverändert)

def cache_dir() -> Path:
    from core import pfade
    return pfade.werkstatt() / "cache" / "zustand_vorschau"


def _schluessel(glb_pfad) -> str:
    p = Path(glb_pfad)
    st = p.stat()
    return hashlib.sha1(f"{p.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:20]


def cache_bild(glb_pfad, zustand_name: str) -> Path:
    """Wohin die 3D-Ansicht das Bild der Stellung ``zustand_name`` dieser GLB legt (ändert sich mit der Datei)."""
    return cache_dir() / f"{_schluessel(glb_pfad)}__{slug(zustand_name)}.png"


def bild_name(pfad: Path) -> str:
    """Zustandsname aus dem Dateinamen eines Zustandsbildes („zustand_ausgefahren_0.png“ → „Ausgefahren“)."""
    n = Path(pfad).stem
    n = n.split("__", 1)[1] if "__" in n else re.sub(r"^zustand_", "", re.sub(r"_\d+$", "", n))
    return _schoen(n)


def vorschau_bilder(version_dir) -> list[Path]:
    """Bilder der Zustände einer Version: zuerst die aus ``vorschau/zustand_*.png``, sonst das aus dem Cache."""
    vd = Path(version_dir)
    eigene = sorted((vd / "vorschau").glob("zustand_*.png")) if (vd / "vorschau").is_dir() else []
    if eigene:
        return eigene
    glb = vd / "modell.glb"
    if not glb.is_file() or not cache_dir().is_dir():
        return []
    try:
        return sorted(cache_dir().glob(f"{_schluessel(glb)}__*.png"))
    except OSError:
        return []


def hat_zustaende(glb_pfad) -> bool:
    """Schnell: hat die GLB überhaupt Clips oder bewegliche Knoten? (nur der JSON-Teil wird gelesen)"""
    try:
        j = glb_info._json_chunk(Path(glb_pfad))
    except (OSError, ValueError):
        return False
    if j.get("animations"):
        return True
    return any(((n.get("extras") or {}).get("knetomati") or {}).get(k) for n in j.get("nodes", [])
               for k in ("beweglich", "gelenk_fuer"))


def gleich(a: dict | None, b: dict | None) -> bool:
    """Zwei Posen gleich? (für Markierungen: None/Ruhe zählen als gleich)"""
    a = a or {}
    b = b or {}
    if not a or not b:
        return not a and not b
    if a.get("id") and a.get("id") == b.get("id"):
        return True

    def zeit(p):                       # Clip an einer Stelle (ohne „stelle“): die Zeit zählt mit (CL1, auf 0,01 s)
        return round(float(p["zeit"]), 2) if p.get("clip") and not p.get("stelle") and p.get("zeit") is not None else None
    return (a.get("clip"), a.get("stelle"), zeit(a), json.dumps(a.get("gelenke"), sort_keys=True)) == \
        (b.get("clip"), b.get("stelle"), zeit(b), json.dumps(b.get("gelenke"), sort_keys=True)) and a.get("art") == b.get("art")


__all__ = ["ermitteln", "schaden_zustaende", "kennzeichen_zustaende", "ruhe_verbergen", "hauptzustand", "finden",
           "pose_von", "posiertes_glb", "cache_bild", "vorschau_bilder", "hat_zustaende", "partizip", "slug", "bild_name",
           "gleich", "RUHE_ID"]
