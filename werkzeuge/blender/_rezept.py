"""Kleine Hilfen für die Vorlagen des Rezeptbuchs (``programm/rezepte/<id>/vorlage.py``).

Eine Vorlage läuft headless in Blender (nur CPU):

    blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]

und schreibt ``<ausgabeordner>/modell.glb`` (ggf. weitere Stufen) sowie ``rezept_ergebnis.json``; die letzte Zeile der
Ausgabe ist ``ERGEBNIS {json}`` (Dreiecke je Datei, Budget eingehalten?). Die Vorlagen nutzen nur Bausteine:

- Registry-Bausteine aus ``bausteine.py`` (Treppe, Podest, Rad, Kiste, Gleis, …) über ``teil(art, parameter, pos,
  drehung)`` – mehrere Teile landen gemeinsam in einer GLB (``ende``).
- Rechen-Baukästen (``bausteine_baum``, ``bausteine_gebaeude``, ``bausteine_karosserie``) schreiben ihre GLB selbst;
  danach meldet ``ergebnis`` die Kennzahlen.
"""
from __future__ import annotations

import json
import math
import os
import struct
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path:
    sys.path.insert(0, HIER)
PROGRAMM = os.path.dirname(os.path.dirname(HIER))
if PROGRAMM not in sys.path:
    sys.path.append(PROGRAMM)


def argumente() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def start(standard: dict, leeren: bool = True) -> tuple[str, dict]:
    """Ausgabeordner und Parameter (``standard``, überschrieben aus einer JSON-Datei als 2. Argument).
    In Blender wird die Szene geleert."""
    a = argumente()
    if not a:
        raise SystemExit("Aufruf: blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]")
    aus = os.path.abspath(a[0])
    os.makedirs(aus, exist_ok=True)
    p = json.loads(json.dumps(standard))
    if len(a) > 1 and a[1]:
        with open(a[1], encoding="utf-8") as f:
            p.update(json.load(f))
    if leeren:
        try:
            import bpy
            bpy.ops.wm.read_factory_settings(use_empty=True)
        except ImportError:
            pass
    return aus, p


def _drehen(punkt, grad):
    """Dateipunkt um die Hochachse (Datei-Y) drehen (positiv = von oben gesehen gegen den Uhrzeigersinn)."""
    x, y, z = punkt
    w = math.radians(grad)
    return (x * math.cos(w) + z * math.sin(w), y, -x * math.sin(w) + z * math.cos(w))


def teil(art: str, parameter: dict | None = None, pos=(0.0, 0.0, 0.0), drehung: float = 0.0, name: str | None = None,
         kollision: bool = False) -> dict:
    """Einen Registry-Baustein bauen und in die Szene setzen. ``pos`` in Dateiachsen (Meter, Y oben, vorne −Z),
    ``drehung`` in Grad um die Hochachse. ``kollision=True`` legt die Kollisionsform ``<Name>-colonly`` mit an
    (Standard aus: viele Projekte bauen Kollision im Spiel selbst).
    Rückgabe {objekte, anker (Dateiachsen, schon verschoben), info, hinweise}."""
    import bausteine as B
    p = dict(parameter or {})
    if name:
        p["name"] = name
    if "kollision" in B.STANDARD.get(art, {}):
        p.setdefault("kollision", bool(kollision))
    netz, kol, anker, richtung, info, hinweise, pv = B.bauen(art, p)
    anker_d = {k: B.aus(v) for k, v in anker.items()}
    extras = {"baustein": art, "parameter": pv, "anker": anker_d,
              "anker_richtung": {k: B.aus(v) for k, v in richtung.items()}}
    objs = [B.netz_zu_objekt(netz, extras)]
    if kollision and kol is not None and kol.verts:
        objs.append(B.netz_zu_objekt(kol, dict(extras, kollision=True)))
    for o in objs:
        o.location = B.ein(pos)
        o.rotation_euler[2] = math.radians(drehung)
    verschoben = {k: [round(c + pos[i], 4) for i, c in enumerate(_drehen(v, drehung))] for k, v in anker_d.items()}
    return {"objekte": objs, "anker": verschoben, "info": info, "hinweise": hinweise}


def verschieben(t: dict, delta) -> dict:
    """Ein mit ``teil`` gebautes Teil nachträglich verschieben (Dateiachsen); Anker ziehen mit."""
    import bausteine as B
    dx = B.ein(delta)
    for o in t["objekte"]:
        o.location = (o.location[0] + dx[0], o.location[1] + dx[1], o.location[2] + dx[2])
    t["anker"] = {k: [round(v[i] + delta[i], 4) for i in range(3)] for k, v in t["anker"].items()}
    return t


def leeren() -> None:
    """Szene leeren (zwischen zwei Detailstufen, die je eine eigene GLB bekommen)."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)


def glb_dreiecke(pfad: str) -> int:
    """Sichtbare Dreiecke einer GLB wie in der Prüfliste: ohne Kollisionsknoten (``-colonly``) und ohne versteckte
    Zustandsknoten (``KHR_node_visibility.visible = false``, samt Kindern), je Knoten-Instanz gezählt."""
    with open(pfad, "rb") as f:
        daten = f.read()
    laenge = struct.unpack_from("<I", daten, 12)[0]
    j = json.loads(daten[20:20 + laenge])
    acc = j.get("accessors") or []
    knoten = j.get("nodes") or []
    kinder = {c for nd in knoten for c in nd.get("children") or []}
    szene = (j.get("scenes") or [{}])[j.get("scene", 0)] if j.get("scenes") else {}
    wurzeln = szene.get("nodes") or [i for i in range(len(knoten)) if i not in kinder]
    n = 0
    stapel = list(wurzeln)
    while stapel:
        nd = knoten[stapel.pop()]
        if ((nd.get("extensions") or {}).get("KHR_node_visibility") or {}).get("visible") is False:
            continue
        if str(nd.get("name", "")).endswith("-colonly"):
            continue
        stapel += nd.get("children") or []
        if "mesh" not in nd:
            continue
        for prim in j["meshes"][nd["mesh"]].get("primitives") or []:
            if prim.get("mode", 4) != 4:
                continue
            if "indices" in prim:
                n += acc[prim["indices"]]["count"] // 3
            else:
                n += acc[prim["attributes"]["POSITION"]]["count"] // 3
    return n


def ergebnis(aus: str, budgets: dict | None = None, extra: dict | None = None) -> dict:
    """Kennzahlen aller GLBs im Ausgabeordner gegen ``budgets`` ({datei: Dreiecke}) melden."""
    dateien = {}
    for name in sorted(os.listdir(aus)):
        if name.endswith(".glb"):
            dateien[name] = glb_dreiecke(os.path.join(aus, name))
    budgets = budgets or {}
    im_budget = all(dateien.get(k, 0) <= v for k, v in budgets.items())
    erg = {"dateien": dateien, "budgets": budgets, "im_budget": im_budget, **(extra or {})}
    with open(os.path.join(aus, "rezept_ergebnis.json"), "w", encoding="utf-8") as f:
        json.dump(erg, f, ensure_ascii=False, indent=1)
    print("ERGEBNIS " + json.dumps(erg, ensure_ascii=False), flush=True)
    return erg


def ende(aus: str, budgets: dict | None = None, datei: str = "modell.glb", extra: dict | None = None) -> dict:
    """Alle Teile der Szene als eine GLB exportieren (Y oben, extras an) und Kennzahlen melden."""
    import bausteine as B
    B.exportieren(os.path.join(aus, datei), "+Y")
    return ergebnis(aus, budgets, extra)
