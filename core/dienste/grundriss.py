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
     "dach": {"knoten": "Roof", "ausblendbar": false},
     "buehne": [{"id": "Podest_1", "boden_y": 6.8, "polygon": [[x, z], …], "knoten": "Body/Tank"}],
     "ladders": [{"id": "Ladder_01", "units": ["commander"], "leiter_xz": [x, z],
                  "marker": {"bottom": "Ladder_01_Bottom", "top": "Ladder_01_Top"},
                  "stops": [{"pos": [x, z], "height_m": 0.0, "perch": ""},
                            {"pos": [x, z], "height_m": 6.8, "perch": "Perch_01"}]}],
     "perches": [{"id": "Perch_01", "pos": [x, z], "height_m": 6.8, "access": "leiter", "places": 1,
                  "ladder": "Ladder_01", "buehne": "Podest_1", "marker": "Perch_01"}],
     "marker": {"Pipe_Port_01": {"pos": [x, z], "height_m": 1.2}}}

Lokale Modellmeter (Y oben), Wandindizes ab 0 je Geschoss, ``boden_y`` absolut, ``bruestung`` relativ zum
Geschossboden, ``mitte`` auf der Wandachse, Polygone ohne doppelten Schlusspunkt, Knotenpfade relativ zur Wurzel.

Fenster mit festen, schaltbaren Scheiben nennen ihre Knoten in ``knoten_fenster`` (Rahmen), ``knoten_glas`` (Scheibe)
und ``knoten_bruch`` (zerbrochene Scheibe, im Grundzustand verborgen). Das sind keine beweglichen Öffnungen; ``knoten``
bleibt für Türen, Tore und Klappen mit Clip oder Gelenk. Klappläden stehen als Liste in ``knoten_laeden``; wie Glas
zählen sie bei „Öffnungen frei“ nicht als Hindernis (sie lassen sich öffnen). Offene Anlagen ohne Dach: ``"dach": null``.
Begehbares außerhalb der Geschosse (optional): ``buehne`` (Liste; ein einzelnes Objekt wird zur Liste, Schlüssel ``id``
oder ``name``), ``ladders`` (``stops`` von unten nach oben, Fuß ohne Perch, ``art`` leiter|treppe), ``perches`` (eindeutige
``id``) und ``marker`` (Name → {pos, height_m} oder Liste von Namen; die Knoten müssen im GLB stehen).
"""
from __future__ import annotations

import hashlib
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
STAND = (0.4, 1.7)                       # m: Person auf einem Halt/Standplatz (Breite = Tiefe, Höhe)
BUEHNE_ANTEIL = 0.8                      # Anteil der Bühnenproben mit Boden auf boden_y
TOL_MARKER = 0.10                        # m: Marker höchstens so weit neben der angegebenen Lage
LEITER_ABSTAND = 0.45                    # m: Fuß (Standpunkt) vor den Sprossen, wenn leiter_xz fehlt
STEIGRAUM = (0.06, 0.52, 0.17)           # m: Körper vor den Sprossen (von, bis vor der Leiter; halbe Breite)
STEIGRAUM_UNTEN = 0.6                    # m über dem Fuß: darunter stehen die Füße (Sockel/Fundament erlaubt)
FENSTER_FELDER = ("knoten_fenster", "knoten_glas", "knoten_bruch")
FENSTER_ALT = {"fenster_knoten": "knoten_fenster", "glas": "knoten_glas", "glas_bruch": "knoten_bruch"}

FARBEN = {"wand": "#3a3f47", "tuer": "#e8862a", "tor": "#c03fd0", "fenster": "#2fb4e0", "durchgang": "#3fb950",
          "raum": "#d9e4f0", "treppe": "#8a63d2", "fehler": "#e0303a", "text": "#1d2228",
          "buehne": "#d4a017", "leiter": "#f0f0f0", "perch": "#ff5fa2", "marker": "#00d0c0"}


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


def normalisieren(daten: dict) -> dict:
    """Einheitliche Form (Kopie): ``buehne`` als Liste (ein einzelnes Objekt wird zur Liste), Fenster-Felder der
    älteren Schreibweise (``fenster_knoten``, ``glas``, ``glas_bruch``) als ``knoten_fenster``/``knoten_glas``/
    ``knoten_bruch``. Alles andere bleibt, wie es ist."""
    if not isinstance(daten, dict):
        return daten
    out = dict(daten)
    if isinstance(out.get("buehne"), dict):
        out["buehne"] = [out["buehne"]]
    gs = out.get("geschosse")
    if isinstance(gs, list):
        neu_gs = []
        for g in gs:
            if isinstance(g, dict) and isinstance(g.get("oeffnungen"), list):
                g = dict(g)
                oe = []
                for o in g["oeffnungen"]:
                    if isinstance(o, dict) and any(k in o for k in FENSTER_ALT):
                        o = dict(o)
                        for alt, neu in FENSTER_ALT.items():
                            if alt in o and neu not in o:
                                o[neu] = o.pop(alt)
                    oe.append(o)
                g["oeffnungen"] = oe
            neu_gs.append(g)
        out["geschosse"] = neu_gs
    return out


def _schluessel(e: dict) -> str | None:
    """Kennung einer Bühne/Leiter/Perch: ``id``, sonst ``name``."""
    for k in ("id", "name"):
        if isinstance(e.get(k), str) and e[k].strip():
            return e[k].strip()
    return None


def _ist_pfad(v) -> bool:
    return isinstance(v, str) and bool(v.strip("/"))


def marker_namen(daten: dict) -> list[tuple[str, str, dict | None]]:
    """Alle Marker, die der Grundriss nennt: [(Name, wo, Soll-Lage {pos, height_m} oder None)]."""
    out = []
    for L in daten.get("ladders") or []:
        if not isinstance(L, dict):
            continue
        st = [s for s in L.get("stops") or [] if isinstance(s, dict)]
        mk = L.get("marker")
        if isinstance(mk, str):
            mk = {"top": mk}
        if isinstance(mk, dict):
            for k, v in mk.items():
                ziele = v if isinstance(v, list) else [v]
                for ni, n in enumerate(ziele):
                    if not isinstance(n, str) or not n:
                        continue
                    soll = None
                    if k == "bottom" and st:
                        soll = st[0]
                    elif k == "top" and st:
                        soll = st[-1]
                    elif k == "stops" and isinstance(v, list) and len(v) == len(st) - 2:
                        soll = st[ni + 1]
                    out.append((n, f"Leiter {_schluessel(L)} ({k})", soll))
    for pe in daten.get("perches") or []:
        if isinstance(pe, dict) and isinstance(pe.get("marker"), str) and pe["marker"]:
            out.append((pe["marker"], f"Perch {_schluessel(pe)}", pe))
    mk = daten.get("marker")
    if isinstance(mk, dict):
        for n, v in mk.items():
            out.append((n, "marker", v if isinstance(v, dict) and "pos" in v else None))
    elif isinstance(mk, list):
        out += [(n, "marker", None) for n in mk if isinstance(n, str)]
    return out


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
            for k in FENSTER_FELDER:
                if k in o and not _ist_pfad(o[k]):
                    fehler.append(f"{ow}: {k} muss ein Knotenpfad sein")
            if "knoten_laeden" in o and not (isinstance(o["knoten_laeden"], list)
                                             and all(_ist_pfad(x) for x in o["knoten_laeden"])):
                fehler.append(f"{ow}: knoten_laeden muss eine Liste von Knotenpfaden sein")
            if any(k in o for k in FENSTER_FELDER) and o.get("art") != "fenster":
                hinweise.append(f"{ow}: {', '.join(k for k in FENSTER_FELDER if k in o)} nur bei Fenstern üblich")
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
    dach = daten.get("dach", ...)
    if dach is None:
        pass                                    # offene Anlage ohne Dach
    elif not isinstance(dach, dict) or not isinstance(dach.get("knoten"), str) or not dach["knoten"].strip("/"):
        fehler.append("dach.knoten fehlt (z. B. \"Roof\"; offene Anlage ohne Dach: \"dach\": null)")
    elif dach.get("ausblendbar", False) is not False:
        fehler.append("dach.ausblendbar muss false sein (das Dach bleibt immer sichtbar)")
    _begehbar_schema(daten, fehler, hinweise)
    return {"ok": False if fehler else (None if hinweise else True), "fehler": fehler, "hinweise": hinweise}


def _liste(daten: dict, k: str, fehler: list[str]) -> list:
    v = daten.get(k)
    if v is None:
        return []
    if k == "buehne" and isinstance(v, dict):
        return [v]
    if not isinstance(v, list):
        fehler.append(f"{k} muss eine Liste sein")
        return []
    return v


def _begehbar_schema(daten: dict, fehler: list[str], hinweise: list[str]) -> None:
    """Schema für ``buehne``, ``ladders``, ``perches`` und ``marker`` (siehe Moduldoku)."""
    for gi, g in enumerate(daten.get("geschosse") or []):
        for oi, o in enumerate((g.get("oeffnungen") or []) if isinstance(g, dict) else []):
            alt = [k for k in FENSTER_ALT if isinstance(o, dict) and k in o]
            if alt:
                hinweise.append(f"Geschoss {gi}, Öffnung {oi}: {', '.join(alt)} heißen jetzt "
                                f"{', '.join(FENSTER_ALT[k] for k in alt)}")
    buehnen = _liste(daten, "buehne", fehler)
    ladders = _liste(daten, "ladders", fehler)
    perches = _liste(daten, "perches", fehler)
    b_ids: set[str] = set()
    for i, b in enumerate(buehnen):
        wo = f"Bühne {i}"
        if not isinstance(b, dict):
            fehler.append(f"{wo}: kein Objekt")
            continue
        k = _schluessel(b)
        if k is None:
            fehler.append(f"{wo}: id (oder name) fehlt")
        elif k in b_ids:
            fehler.append(f"{wo}: id „{k}“ doppelt")
        else:
            b_ids.add(k)
            wo = f"Bühne „{k}“"
        if not _zahl(b.get("boden_y")):
            fehler.append(f"{wo}: boden_y fehlt oder ist keine Zahl")
        poly = b.get("polygon")
        if not isinstance(poly, list) or len(poly) < 3 or not all(_vek(p, 2) for p in poly):
            fehler.append(f"{wo}: polygon braucht mindestens 3 Punkte [x, z]")
        elif abs(_flaeche(np.asarray(poly, float))) < 1e-6:
            fehler.append(f"{wo}: polygon hat keine Fläche")
        if "knoten" in b and not _ist_pfad(b["knoten"]):
            fehler.append(f"{wo}: knoten muss ein Knotenpfad sein")
        if "tiefe_m" in b and (not _zahl(b["tiefe_m"]) or b["tiefe_m"] <= 0):
            fehler.append(f"{wo}: tiefe_m muss > 0 sein")
    p_ids: dict[str, dict] = {}
    for i, pe in enumerate(perches):
        wo = f"Perch {i}"
        if not isinstance(pe, dict):
            fehler.append(f"{wo}: kein Objekt")
            continue
        k = _schluessel(pe)
        if k is None:
            fehler.append(f"{wo}: id fehlt")
        elif k in p_ids:
            fehler.append(f"{wo}: id „{k}“ doppelt (Perch-IDs müssen eindeutig sein)")
        else:
            p_ids[k] = pe
            wo = f"Perch „{k}“"
        if not _vek(pe.get("pos"), 2):
            fehler.append(f"{wo}: pos muss [x, z] sein")
        if not _zahl(pe.get("height_m")):
            fehler.append(f"{wo}: height_m fehlt oder ist keine Zahl")
        if "places" in pe and (not isinstance(pe["places"], int) or isinstance(pe["places"], bool) or pe["places"] < 1):
            fehler.append(f"{wo}: places muss eine ganze Zahl ≥ 1 sein")
        if pe.get("buehne") not in (None, "") and pe["buehne"] not in b_ids:
            fehler.append(f"{wo}: Bühne „{pe['buehne']}“ gibt es nicht")
        if "marker" in pe and not isinstance(pe["marker"], str):
            fehler.append(f"{wo}: marker muss ein Knotenname sein")
    l_ids: dict[str, dict] = {}
    benutzt: dict[str, str] = {}
    for i, L in enumerate(ladders):
        wo = f"Leiter {i}"
        if not isinstance(L, dict):
            fehler.append(f"{wo}: kein Objekt")
            continue
        k = _schluessel(L)
        if k is None:
            fehler.append(f"{wo}: id fehlt")
        elif k in l_ids:
            fehler.append(f"{wo}: id „{k}“ doppelt")
        else:
            l_ids[k] = L
            wo = f"Leiter „{k}“"
        if L.get("art", "leiter") not in ("leiter", "treppe"):
            fehler.append(f"{wo}: art muss leiter|treppe sein (ist {L.get('art')!r})")
        if "leiter_xz" in L and not _vek(L["leiter_xz"], 2):
            fehler.append(f"{wo}: leiter_xz muss [x, z] sein")
        if "knoten" in L and not _ist_pfad(L["knoten"]):
            fehler.append(f"{wo}: knoten muss ein Knotenpfad sein")
        if "units" in L and (not isinstance(L["units"], list) or not all(isinstance(u, str) for u in L["units"])):
            fehler.append(f"{wo}: units muss eine Liste von Namen sein")
        mk = L.get("marker")
        if mk is not None and not isinstance(mk, (str, dict)):
            fehler.append(f"{wo}: marker muss ein Objekt {{bottom, top}} sein")
        stops = L.get("stops")
        if not isinstance(stops, list) or len(stops) < 2:
            fehler.append(f"{wo}: stops braucht mindestens Fuß und einen Halt")
            continue
        hoehen = []
        for si, st in enumerate(stops):
            sw = f"{wo}, Stop {si}"
            if not isinstance(st, dict) or not _vek(st.get("pos"), 2) or not _zahl(st.get("height_m")):
                fehler.append(f"{sw}: pos [x, z] und height_m nötig")
                continue
            hoehen.append(float(st["height_m"]))
            pe = st.get("perch", "")
            if pe is None:
                pe = ""
            if not isinstance(pe, str):
                fehler.append(f"{sw}: perch muss eine Perch-ID oder \"\" sein")
            elif si == 0 and pe:
                hinweise.append(f"{sw}: Fuß mit Perch „{pe}“ (üblich: \"\")")
            elif pe:
                if pe not in p_ids:
                    fehler.append(f"{sw}: Perch „{pe}“ gibt es nicht in perches")
                else:
                    if pe in benutzt:
                        hinweise.append(f"{sw}: Perch „{pe}“ schon an {benutzt[pe]}")
                    benutzt[pe] = sw
                    ph = p_ids[pe].get("height_m")
                    if _zahl(ph) and abs(float(ph) - float(st["height_m"])) > TOL_BODEN:
                        fehler.append(f"{sw}: height_m {st['height_m']} passt nicht zu Perch „{pe}“ ({ph})")
                    pl = p_ids[pe].get("ladder")
                    if pl not in (None, "") and k is not None and pl != k:
                        fehler.append(f"{sw}: Perch „{pe}“ gehört laut perches zu Leiter „{pl}“")
            elif si > 0:
                hinweise.append(f"{sw}: Halt ohne Perch")
        if len(hoehen) == len(stops) and any(b <= a for a, b in zip(hoehen, hoehen[1:])):
            fehler.append(f"{wo}: stops müssen von unten nach oben stehen (height_m steigend: "
                          f"{', '.join(f'{h:g}' for h in hoehen)})")
    for k, pe in p_ids.items():
        if pe.get("ladder") not in (None, "") and pe["ladder"] not in l_ids:
            fehler.append(f"Perch „{k}“: Leiter „{pe['ladder']}“ gibt es nicht")
        elif ladders and k not in benutzt and pe.get("access", "leiter") == "leiter":
            hinweise.append(f"Perch „{k}“: von keiner Leiter erreicht")
    mk = daten.get("marker")
    if mk is not None:
        if isinstance(mk, dict):
            for n, v in mk.items():
                if v is None:
                    continue
                if not isinstance(v, dict):
                    fehler.append(f"marker „{n}“: Objekt {{pos, height_m}} oder null erwartet")
                elif "pos" in v and (not _vek(v["pos"], 2) or not _zahl(v.get("height_m"))):
                    fehler.append(f"marker „{n}“: pos [x, z] und height_m nötig")
        elif not (isinstance(mk, list) and all(isinstance(n, str) for n in mk)):
            fehler.append("marker muss ein Objekt {Name: {pos, height_m}} oder eine Liste von Namen sein")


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
    """Sichtbare Dreiecke eines GLB in Modellkoordinaten (ohne ausgeblendete Knoten, ohne Zustandsknoten nach den
    Kennzeichen-Regeln des Projekts wie ``damage_only`` und ohne Kollisionskörper), je Dreieck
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
        from core.dienste import kennzeichen        # Zustandsknoten nach Projekt-Kennzeichen (z. B. Wrack) zählen nicht
        regeln = kennzeichen.regeln(self.pfad)

        def gehe(i, m, tiefe=0):
            if tiefe > 64 or i >= len(self.nodes):
                return
            n = self.nodes[i]
            if glb_info.ausgeblendet(n, regeln) or gelenke.ist_kollision(n.get("name", ""), n.get("extras")) \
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
    fenster_info = _fenster_knoten(netz, o) if any(o.get(k) for k in FENSTER_FELDER) else None
    for k in ("knoten_glas", "knoten_bruch"):                 # Scheiben zählen nicht als Hindernis
        i = netz.suche(o[k]) if o.get(k) else None
        if i is not None:
            ohne = ohne | netz.unterbaum(i)
    for pfad in o.get("knoten_laeden") or []:                 # Klappläden auch nicht (sie lassen sich öffnen)
        i = netz.suche(pfad)
        if i is not None:
            ohne = ohne | netz.unterbaum(i)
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
    if fenster_info is not None:
        erg["fensterknoten"] = fenster_info
    return erg


def _sichtbar(netz: Netz, k: int) -> bool:
    i = k
    while True:
        if glb_info.ausgeblendet(netz.nodes[i]):
            return False
        if i not in netz.eltern:
            return True
        i = netz.eltern[i]


def _fenster_knoten(netz: Netz, o: dict) -> dict:
    """Feste, schaltbare Scheiben (``knoten_fenster``/``knoten_glas``/``knoten_bruch``): Knoten vorhanden? Bruch im
    Grundzustand verborgen, Glas sichtbar? Keine bewegliche Öffnung – Clip oder Gelenk werden nicht verlangt."""
    fehlt, hinweise = [], []
    for k in FENSTER_FELDER:
        if not o.get(k):
            continue
        i = netz.suche(o[k])
        if i is None:
            fehlt.append(f"{k} „{o[k]}“ fehlt")
        elif k == "knoten_bruch" and _sichtbar(netz, i):
            hinweise.append(f"Bruch „{o[k]}“ ist im Grundzustand sichtbar")
        elif k == "knoten_glas" and not _sichtbar(netz, i):
            hinweise.append(f"Glas „{o[k]}“ ist im Grundzustand verborgen")
    ok = False if fehlt else (None if hinweise else True)
    return {"ok": ok, "pfade": {k: o[k] for k in FENSTER_FELDER if o.get(k)},
            "text": "; ".join(fehlt + hinweise) if (fehlt or hinweise) else "Rahmen, Glas und Bruch vorhanden"}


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


def _dach_pruefen(netz: Netz, dach: dict | None) -> dict:
    if dach is None:
        return {"knoten": None, "ok": True, "text": "kein Dach (offene Anlage, dach: null)"}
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
    daten = normalisieren(daten)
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
    alle_o, alle_w, alle_r, alle_t, knoten_o, fenster_o = [], [], [], [], [], []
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
            if "fensterknoten" in o:
                fenster_o.append(o)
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
    if fenster_o:
        schlecht = [o for o in fenster_o if o["fensterknoten"]["ok"] is not True]
        punkte.append(_p("Grundriss: Fensterknoten", _ampel(o["fensterknoten"]["ok"] for o in fenster_o),
                         f"{len(fenster_o)} Fenster mit Rahmen/Glas/Bruch (feste Scheiben, keine beweglichen Öffnungen)"
                         if not schlecht else
                         "; ".join(f"{bez(o)}: {o['fensterknoten']['text']}" for o in schlecht[:4])))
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
    erg["dach"] = _dach_pruefen(netz, daten.get("dach"))
    punkte.append(_p("Grundriss: Dach", erg["dach"]["ok"], erg["dach"]["text"]))
    if any(daten.get(k) for k in ("buehne", "ladders", "perches", "marker")):
        erg["begehbar"] = _begehbar_pruefen(netz, daten)
        punkte += erg["begehbar"].pop("punkte")
    erg.update({"ok": _ampel(p["ok"] for p in punkte), "punkte": punkte})
    return erg


# ---------------------------------------------------------------------------------------------------------------------
# Bühnen, Leitern, Standplätze (Perches) und Marker

def _boden_bei(netz: Netz, x: float, y: float, z: float, tol: float = TOL_BODEN) -> float | None:
    """Gemessene Bodenhöhe unter (x, z) nahe y (Strahl von y + 0,3 m nach unten, 0,3 m + tol tief) – oder None."""
    t = strahlen(np.array([[x, y + 0.3, z]]), np.array([[0.0, -1.0, 0.0]]), netz.tris, 0.3 + tol)[0]
    return None if not np.isfinite(t) else round(float(y + 0.3 - t), 3)


def _person_frei(netz: Netz, x: float, y: float, z: float) -> list[str]:
    """Teile im Personenkasten (STAND) ab 10 cm über y."""
    b, h = STAND
    hit = kasten_treffer(netz.tris, [x, y + 0.1 + h / 2, z], [b / 2, h / 2, b / 2])
    return sorted({netz.name(int(i)) for i in netz.knoten[hit]})


def _leiter_lage(netz: Netz, L: dict) -> tuple[np.ndarray, np.ndarray] | None:
    """(Leiterpunkt an den Sprossen [x, z], Richtung vom Fuß zur Leiter) – aus ``leiter_xz``, sonst aus dem Marker
    ``bottom`` (lokale −Z zeigt zur Leiter), sonst vom Fuß Richtung oberster Halt im Abstand LEITER_ABSTAND."""
    st = L["stops"]
    fuss = np.asarray(st[0]["pos"], float)
    if _vek(L.get("leiter_xz"), 2):
        lp = np.asarray(L["leiter_xz"], float)
        d = lp - fuss
        n = float(np.linalg.norm(d))
        if n > 1e-6:
            return lp, d / n
    mk = L.get("marker")
    if isinstance(mk, dict) and isinstance(mk.get("bottom"), str):
        k = netz.suche(mk["bottom"])
        if k is not None:
            from core.dienste import freilauf as fl
            r = -fl._weltmatrix(netz.j, k)[:3, 2]
            d = np.array([r[0], r[2]])
            n = float(np.linalg.norm(d))
            if n > 1e-6:
                d = d / n
                return fuss + d * LEITER_ABSTAND, d
    d = np.asarray(st[-1]["pos"], float) - fuss
    n = float(np.linalg.norm(d))
    if n < 1e-6:
        return None
    d = d / n
    return fuss + d * LEITER_ABSTAND, d


def _leiter_pruefen(netz: Netz, L: dict) -> dict:
    st = L["stops"]
    erg = {"id": _schluessel(L), "art": L.get("art", "leiter"), "stops": [], "steigraum": None, "ausstiege": []}
    fehler, hinweise = [], []
    for si, s in enumerate(st):
        x, z = s["pos"]
        y = float(s["height_m"])
        e = {"stop": si, "height_m": y, "perch": s.get("perch") or ""}
        if si > 0 or y > TOL_BODEN:          # der Fuß darf auf dem Gelände stehen (ohne Boden im Modell)
            e["boden_gemessen"] = _boden_bei(netz, x, y, z)
            if e["boden_gemessen"] is None:
                fehler.append(f"Stop {si}: kein Boden auf {y:.2f} m")
        if si > 0:
            e["im_weg"] = _person_frei(netz, x, y, z)
            if e["im_weg"]:
                fehler.append(f"Stop {si}: Person stößt an {', '.join(e['im_weg'][:3])}")
        erg["stops"].append(e)
    lage = _leiter_lage(netz, L) if erg["art"] == "leiter" else None
    if lage is not None:
        lp, d = lage
        q = np.array([-d[1], d[0]])
        y0, y1 = float(st[0]["height_m"]) + STEIGRAUM_UNTEN, float(st[-1]["height_m"])
        if y1 > y0:
            # Körper vor den Sprossen, vom Fuß (ab STEIGRAUM_UNTEN) bis zum obersten Halt
            a, b, hb = STEIGRAUM
            mitte2 = lp - d * (a + b) / 2
            A = np.array([[d[0], 0.0, d[1]], [0.0, 1.0, 0.0], [q[0], 0.0, q[1]]])
            hit = kasten_treffer(netz.tris, [mitte2[0], (y0 + y1) / 2, mitte2[1]], [(b - a) / 2, (y1 - y0) / 2, hb], A)
            im_weg = sorted({netz.name(int(i)) for i in netz.knoten[hit]})
            erg["steigraum"] = {"treffer": int(len(hit)), "im_weg": im_weg, "ok": not len(hit)}
            if len(hit):
                fehler.append(f"Steigraum: {len(hit)} Dreiecke ({', '.join(im_weg[:3])})")
        for si, s in enumerate(st[1:], 1):
            y = float(s["height_m"])
            ziel = np.asarray(s["pos"], float)
            weg = ziel - lp
            laenge = float(np.linalg.norm(weg))
            treffer, im_weg = 0, set()
            for u in np.linspace(min(1.0, LEITER_ABSTAND / max(laenge, LEITER_ABSTAND)), 1.0, 6):
                p = lp + weg * u
                hit = kasten_treffer(netz.tris, [p[0], y + 0.95, p[1]], [0.15, 0.8, 0.15])
                treffer += int(len(hit))
                im_weg |= {netz.name(int(i)) for i in netz.knoten[hit]}
            erg["ausstiege"].append({"stop": si, "treffer": treffer, "im_weg": sorted(im_weg), "ok": not treffer})
            if treffer:
                fehler.append(f"Ausstieg Stop {si}: {', '.join(sorted(im_weg)[:3])} im Weg")
    elif erg["art"] == "leiter":
        hinweise.append("Leiterlage unbekannt (leiter_xz fehlt) – Steigraum nicht geprüft")
    erg["ok"] = False if fehler else (None if hinweise else True)
    erg["text"] = "; ".join(fehler + hinweise) if (fehler or hinweise) else \
        f"{len(st)} Halte mit Boden, Steigraum und Ausstieg frei" if erg["art"] == "leiter" else \
        f"{len(st)} Halte mit Boden ({erg['art']})"
    return erg


def _begehbar_pruefen(netz: Netz, daten: dict) -> dict:
    """Bühnen (Boden auf boden_y), Leitern (Halte, Steigraum, Ausstieg), Perches (Boden, Person frei), Marker im GLB.
    Geprüft wird der Grundzustand (sichtbare Geometrie)."""
    from core.dienste import freilauf as fl
    punkte = []
    erg = {"buehnen": [], "leitern": [], "perches": [], "marker": []}
    for b in daten.get("buehne") or []:
        poly = np.asarray(b["polygon"], float)
        by = float(b["boden_y"])
        pk = _raster(poly, 0.12, 0.04)
        if not len(pk):
            pk = poly.mean(0)[None]
        start = np.column_stack([pk[:, 0], np.full(len(pk), by + 0.3), pk[:, 1]])
        t = strahlen(start, np.tile([0.0, -1.0, 0.0], (len(pk), 1)), netz.tris, 0.3 + TOL_BODEN)
        anteil = float(np.isfinite(t).mean())
        erg["buehnen"].append({"id": _schluessel(b), "boden_y": by, "proben": int(len(pk)),
                               "boden_anteil": round(anteil, 3), "ok": anteil >= BUEHNE_ANTEIL,
                               "text": f"Boden an {round(anteil * 100)} % der {len(pk)} Proben"})
    if erg["buehnen"]:
        schlecht = [b for b in erg["buehnen"] if not b["ok"]]
        punkte.append(_p("Grundriss: Bühnen", not schlecht,
                         f"alle {len(erg['buehnen'])} Bühnen mit Boden auf boden_y" if not schlecht else
                         "; ".join(f"{b['id']}: {b['text']} (boden_y {b['boden_y']:.2f})" for b in schlecht[:4])))
    for L in daten.get("ladders") or []:
        erg["leitern"].append(_leiter_pruefen(netz, L))
    if erg["leitern"]:
        schlecht = [L for L in erg["leitern"] if L["ok"] is not True]
        punkte.append(_p("Grundriss: Leitern", _ampel(L["ok"] for L in erg["leitern"]),
                         f"{len(erg['leitern'])} Leitern: Halte mit Boden, Steigraum und Ausstieg frei" if not schlecht
                         else "; ".join(f"{L['id']}: {L['text']}" for L in schlecht[:3])))
    for pe in daten.get("perches") or []:
        x, z = pe["pos"]
        y = float(pe["height_m"])
        boden = _boden_bei(netz, x, y, z)
        im_weg = _person_frei(netz, x, y, z)
        ok = boden is not None and not im_weg
        txt = ("Boden fehlt" if boden is None else f"Boden {boden:.2f} m") + \
              (f", Person stößt an {', '.join(im_weg[:3])}" if im_weg else ", Platz frei")
        erg["perches"].append({"id": _schluessel(pe), "height_m": y, "boden_gemessen": boden, "im_weg": im_weg,
                               "ok": ok, "text": txt})
    if erg["perches"]:
        schlecht = [pe for pe in erg["perches"] if not pe["ok"]]
        punkte.append(_p("Grundriss: Standplätze", not schlecht,
                         f"{len(erg['perches'])} Perches mit Boden und freiem Platz" if not schlecht else
                         "; ".join(f"{pe['id']}: {pe['text']}" for pe in schlecht[:4])))
    for name, wo, soll in marker_namen(daten):
        k = netz.suche(name)
        e = {"name": name, "wo": wo, "vorhanden": k is not None}
        if k is None:
            e.update(ok=False, text=f"„{name}“ ({wo}) fehlt im GLB")
        else:
            w = fl._weltmatrix(netz.j, k)[:3, 3]
            e["lage"] = [round(float(v), 4) for v in w]
            e.update(ok=True, text=f"„{name}“ vorhanden")
            if soll and _vek(soll.get("pos"), 2) and _zahl(soll.get("height_m")):
                ziel = np.array([soll["pos"][0], soll["height_m"], soll["pos"][1]], float)
                ab = float(np.linalg.norm(w - ziel))
                e["abweichung_m"] = round(ab, 3)
                if ab > TOL_MARKER:
                    e.update(ok=False, text=f"„{name}“ ({wo}) liegt {ab:.2f} m neben der angegebenen Lage")
        erg["marker"].append(e)
    if erg["marker"]:
        schlecht = [m for m in erg["marker"] if not m["ok"]]
        punkte.append(_p("Grundriss: Marker", not schlecht,
                         f"alle {len(erg['marker'])} Marker im GLB" if not schlecht else
                         "; ".join(m["text"] for m in schlecht[:4])))
    erg["punkte"] = punkte
    return erg


_CACHE: dict = {}
CACHE_MAX = 512                 # AB1: vorher 16 – bei > 16 Beilagen im Projekt wurde bei JEDEM Neuaufbau alles neu geprüft
try:                            # Stand des Prüfcodes: ändert sich diese Datei, gelten gespeicherte Ergebnisse nicht mehr
    _CODE_STAND = (Path(__file__).stat().st_mtime_ns, Path(__file__).stat().st_size)
except OSError:
    _CODE_STAND = (0, 0)


def _platten_datei(schluessel: tuple) -> Path | None:
    """AB1: Ergebnisse liegen zusätzlich in ``werkstatt/cache/grundriss_pruefung`` (je ~5 KB) – die Prüfung eines
    Grundrisses dauert bis zu ~0,4 s, für ein Projekt mit ~50 Beilagen also Sekunden; so auch nicht nach jedem Start."""
    try:
        from core import pfade
        h = hashlib.sha1(repr((schluessel, _CODE_STAND)).encode()).hexdigest()[:24]
        return pfade.werkstatt() / "cache" / "grundriss_pruefung" / f"{h}.json"
    except Exception:  # noqa: BLE001
        return None


def _von_platte(schluessel: tuple) -> dict | None:
    f = _platten_datei(schluessel)
    try:
        erg = json.loads(f.read_text(encoding="utf-8")) if f is not None and f.is_file() else None
    except (OSError, ValueError):
        return None
    return erg if isinstance(erg, dict) and "punkte" in erg else None


def _auf_platte(schluessel: tuple, erg: dict) -> None:
    f = _platten_datei(schluessel)
    if f is None:
        return
    try:
        text = json.dumps(erg, ensure_ascii=False)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(f)
    except (OSError, TypeError, ValueError):
        pass                                    # Zwischenspeicher ist nur eine Abkürzung – Fehler stören nie


def _pruefen_version(vd: Path) -> dict:
    """``pruefen`` für die Beilage einer Version, zwischengespeichert je (GLB, Beilage, Änderungszeit) – im Speicher
    und auf der Platte. Ist der Speicher voll, fliegt nur der älteste Eintrag (nicht alle)."""
    gp, mp = vd / "beilagen" / DATEI, vd / "modell.glb"
    sg, sm = gp.stat(), mp.stat()
    schluessel = (str(vd.resolve()), sg.st_mtime_ns, sg.st_size, sm.st_mtime_ns, sm.st_size)
    if schluessel not in _CACHE:
        erg = _von_platte(schluessel)
        if erg is None:
            erg = pruefen(mp, gp)
            _auf_platte(schluessel, erg)
        while len(_CACHE) >= CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[schluessel] = erg
    return _CACHE[schluessel]


def overlay_der_version(version_dir) -> dict | None:
    """Overlay für den Prüfstand: ``{linien: overlay_linien(…), ok, fehler: Zahl roter Linienzüge}`` aus
    ``beilagen/grundriss.json`` der Version, Fehler der Prüfung rot. None, wenn die Version keine Beilage hat."""
    vd = Path(version_dir)
    gp = vd / "beilagen" / DATEI
    if not gp.is_file():
        return None
    daten = normalisieren(lesen(gp))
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
    grundriss = normalisieren(grundriss)
    ziel = Path(version_dir) / "beilagen" / DATEI
    ziel.parent.mkdir(parents=True, exist_ok=True)
    from core.dienste import versionsschutz
    with versionsschutz.nachtrag(ziel):              # VS1: Beilage ergänzen in einer abgelegten Version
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
                          name: str = "EG", dach_knoten: str | None = "Roof",
                          geschosse: list[dict] | None = None) -> dict:
    """Vollständige Beilage (Format 1). Einfach: ein Geschoss aus ``waende``/``oeffnungen``/``raeume``
    (siehe geschoss_aus_waenden). Mehrere Geschosse: ``geschosse`` = Liste fertiger Geschosse
    (geschoss_aus_waenden(...)); dann werden ``waende`` usw. ignoriert. ``dach_knoten=None``: offene Anlage
    (``"dach": null``)."""
    gs = geschosse if geschosse is not None else [geschoss_aus_waenden(waende, oeffnungen, raeume, name=name,
                                                                        boden_y=boden_y, hoehe=hoehe)]
    return {"format": FORMAT, "geschosse": gs,
            "dach": {"knoten": dach_knoten, "ausblendbar": False} if dach_knoten else None}


# ---------------------------------------------------------------------------------------------------------------------
# Anzeige: Linien fürs 3D-Overlay und Draufsicht als PNG

def _ok_index(ergebnis: dict | None) -> dict:
    """(geschoss, art, index) → ok aus einem pruefen()-Ergebnis; Bühnen, Leitern, Perches und Marker unter
    (None, art, index)."""
    out = {}
    for gi, g in enumerate((ergebnis or {}).get("geschosse", [])):
        for k in ("oeffnungen", "waende", "raeume", "treppen"):
            for i, e in enumerate(g.get(k, [])):
                out[(gi, k, i)] = e.get("ok")
    bg = (ergebnis or {}).get("begehbar") or {}
    for k in ("buehnen", "leitern", "perches", "marker"):
        for i, e in enumerate(bg.get(k, [])):
            out[(None, k, i)] = e.get("ok")
    return out


def _begehbar_linien(daten: dict, oks: dict) -> list[dict]:
    """Overlay-Linien für Bühnen (Umriss auf boden_y), Leitern (Fuß → Halte, Linie durch die Stops), Perches
    (Quadrat 0,4 m auf height_m) und Marker mit Lage (Kreuz)."""
    out = []

    def farbe(art, ok):
        return FARBEN["fehler"] if ok is False else FARBEN[art]

    for i, b in enumerate(daten.get("buehne") or []):
        if not isinstance(b, dict) or not _zahl(b.get("boden_y")) or not isinstance(b.get("polygon"), list):
            continue
        y = float(b["boden_y"]) + 0.02
        ok = oks.get((None, "buehnen", i))
        out.append({"art": "buehne", "geschoss": None, "index": i, "name": _schluessel(b) or f"Bühne {i}",
                    "farbe": farbe("buehne", ok), "punkte": [[float(p[0]), y, float(p[1])] for p in b["polygon"]],
                    "geschlossen": True, "ok": ok})
    for i, L in enumerate(daten.get("ladders") or []):
        st = [s for s in (L.get("stops") or []) if isinstance(s, dict) and _vek(s.get("pos"), 2)
              and _zahl(s.get("height_m"))] if isinstance(L, dict) else []
        if len(st) < 2:
            continue
        ok = oks.get((None, "leitern", i))
        pk = [[float(st[0]["pos"][0]), float(st[0]["height_m"]) + 0.02, float(st[0]["pos"][1])]]
        lp = L.get("leiter_xz") if _vek(L.get("leiter_xz"), 2) else None
        for s in st[1:]:
            if lp is not None:               # senkrecht an der Leiter hoch, dann zum Halt
                pk.append([float(lp[0]), float(s["height_m"]), float(lp[1])])
            pk.append([float(s["pos"][0]), float(s["height_m"]) + 0.02, float(s["pos"][1])])
        if lp is not None:
            pk.insert(1, [float(lp[0]), float(st[0]["height_m"]) + 0.02, float(lp[1])])
        out.append({"art": "leiter", "geschoss": None, "index": i, "name": _schluessel(L) or f"Leiter {i}",
                    "farbe": farbe("leiter", ok), "punkte": [[round(v, 4) for v in p] for p in pk],
                    "geschlossen": False, "ok": ok})
    for i, pe in enumerate(daten.get("perches") or []):
        if not isinstance(pe, dict) or not _vek(pe.get("pos"), 2) or not _zahl(pe.get("height_m")):
            continue
        x, z = map(float, pe["pos"])
        y = float(pe["height_m"]) + 0.03
        h = STAND[0] / 2
        ok = oks.get((None, "perches", i))
        out.append({"art": "perch", "geschoss": None, "index": i, "name": _schluessel(pe) or f"Perch {i}",
                    "farbe": farbe("perch", ok),
                    "punkte": [[x - h, y, z - h], [x + h, y, z - h], [x + h, y, z + h], [x - h, y, z + h]],
                    "geschlossen": True, "ok": ok})
    mk = daten.get("marker")
    if isinstance(mk, dict):
        for i, (n, v) in enumerate(mk.items()):
            if not isinstance(v, dict) or not _vek(v.get("pos"), 2) or not _zahl(v.get("height_m")):
                continue
            x, z = map(float, v["pos"])
            y = float(v["height_m"])
            for k, (dx, dz) in enumerate(((0.25, 0.0), (0.0, 0.25))):
                out.append({"art": "marker", "geschoss": None, "index": i, "name": n, "farbe": FARBEN["marker"],
                            "punkte": [[x - dx, y, z - dz], [x + dx, y, z + dz]], "geschlossen": False, "ok": None})
    return out


def overlay_linien(grundriss, ergebnis: dict | None = None) -> list[dict]:
    """Linienzüge in Modellkoordinaten (Meter, Y oben) für ein Overlay in der 3D-Ansicht.

    Je Eintrag: {art: wand|oeffnung|raum|treppe, geschoss: Name, index, name, farbe: "#rrggbb",
    punkte: [[x, y, z], …], geschlossen: bool, ok: True|False|None}.
    * wand: Grundfläche der Wand (Rechteck aus Achse und Dicke) 2 cm über dem Geschossboden,
    * oeffnung: Lichtmaß als senkrechtes Rechteck auf der Wandachse (Farbe je Art, rot bei ok False),
    * raum: Polygon 2 cm über dem Boden, * treppe: Rechteck von ``von`` nach ``nach`` in Treppenbreite (schräg),
    * buehne: Umriss auf boden_y, * leiter: Linie Fuß → (Leiter) → Halte, * perch: Quadrat 0,4 m auf height_m,
    * marker: Kreuz an der angegebenen Lage (``geschoss`` ist bei diesen vier None).
    ``ergebnis`` (aus pruefen) färbt Fehlerhaftes rot."""
    daten = normalisieren(lesen(grundriss))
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
    out += _begehbar_linien(daten, oks)
    return out


# Draufsicht: Begehbares wie im Overlay (dunklere Töne, weil das Bild weiß ist)
FARBEN_PNG = {"buehne": "#c8920a", "leiter": "#4b5563", "perch": "#e0407f", "marker": "#00a596"}


def _begehbar_draufsicht(daten: dict) -> dict:
    """Bühnen, Leitern, Perches und Marker mit Lage für die Draufsicht: {art: [(index, eintrag, hoehe), …]}."""
    out = {"buehne": [], "leiter": [], "perch": [], "marker": []}
    for i, b in enumerate(daten.get("buehne") or []):
        if isinstance(b, dict) and _zahl(b.get("boden_y")) and isinstance(b.get("polygon"), list) \
                and len(b["polygon"]) >= 3 and all(_vek(p, 2) for p in b["polygon"]):
            out["buehne"].append((i, b, float(b["boden_y"])))
    for i, L in enumerate(daten.get("ladders") or []):
        st = [x for x in (L.get("stops") or []) if isinstance(x, dict) and _vek(x.get("pos"), 2)
              and _zahl(x.get("height_m"))] if isinstance(L, dict) else []
        if len(st) >= 2:
            out["leiter"].append((i, dict(L, stops=st), float(st[0]["height_m"])))
    for i, pe in enumerate(daten.get("perches") or []):
        if isinstance(pe, dict) and _vek(pe.get("pos"), 2) and _zahl(pe.get("height_m")):
            out["perch"].append((i, pe, float(pe["height_m"])))
    mk = daten.get("marker")
    if isinstance(mk, dict):
        for i, (n, v) in enumerate(mk.items()):
            if isinstance(v, dict) and _vek(v.get("pos"), 2) and _zahl(v.get("height_m")):
                out["marker"].append((i, dict(v, name=n), float(v["height_m"])))
    return out


def _feld_bei(boeden: list[float], y: float) -> int:
    """Geschossfeld für etwas auf Höhe ``y``: das oberste Geschoss, dessen Boden höchstens ``y`` (+Toleranz) ist."""
    unter = [i for i, b in enumerate(boeden) if b <= y + TOL_BODEN]
    return max(unter, key=lambda i: boeden[i]) if unter else 0


def draufsicht(grundriss, ergebnis: dict | None = None, ziel=None, px_pro_m: float = 60.0):
    """Draufsicht als PNG (je Geschoss ein Feld nebeneinander): Räume flächig mit Namen, Wände dunkel in echter
    Dicke, Öffnungen farbig (Tür orange, Tor violett, Fenster blau, Durchgang grün, rot = Prüfung fehlgeschlagen),
    Treppen als Pfeil. Begehbares wie im Overlay, jeweils im Feld des Geschosses darunter (offene Anlage ohne
    Geschosse: ein Feld): Bühnen schraffiert (gelb), Leitern als Pfeil Fuß → Halte mit Höhen (grau), Perches als
    Punkt (rosa), Marker als Kreuz (türkis); rot = Prüfung fehlgeschlagen. Blick von oben: +X nach rechts, +Z nach
    unten. Rückgabe PNG-Bytes; mit ``ziel`` auch gespeichert."""
    from PIL import Image, ImageDraw, ImageFont
    daten = normalisieren(lesen(grundriss))
    oks = _ok_index(ergebnis)
    gs = daten.get("geschosse", [])
    bg = _begehbar_draufsicht(daten)
    pkte = [p for g in gs for w in g.get("waende", []) for p in (w["von"], w["nach"])]
    pkte += [p for g in gs for r in g.get("raeume", []) for p in r.get("polygon", [])]
    pkte += [[t[e][0], t[e][2]] for g in gs for t in g.get("treppen") or [] for e in ("von", "nach")]
    pkte += [p for _i, b, _y in bg["buehne"] for p in b["polygon"]]
    pkte += [x["pos"] for _i, L, _y in bg["leiter"] for x in L["stops"]]
    pkte += [L["leiter_xz"] for _i, L, _y in bg["leiter"] if _vek(L.get("leiter_xz"), 2)]
    pkte += [e["pos"] for k in ("perch", "marker") for _i, e, _y in bg[k]]
    if not pkte:
        pkte = [[0, 0], [1, 1]]
    P = np.asarray(pkte, float)
    lo, hi = P.min(0) - 0.8, P.max(0) + 0.8
    s = float(px_pro_m)
    fb, fh = int((hi[0] - lo[0]) * s), int((hi[1] - lo[1]) * s)
    kopf = 28
    boeden = [float(g["boden_y"]) for g in gs]
    felder = gs or [{"name": "Anlage", "ohne_geschoss": True}]          # offene Anlage: nur Begehbares
    bild = Image.new("RGB", (len(felder) * (fb + 10) + 10, fh + kopf + 26 + 16), "white")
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

    for gi, g in enumerate(felder):
        ox = 10 + gi * (fb + 10)

        def px(x, z, ox=ox):
            return (ox + (x - lo[0]) * s, kopf + (z - lo[1]) * s)

        dr.rectangle([ox, kopf, ox + fb, kopf + fh], outline="#c8ccd2")
        if g.get("ohne_geschoss"):
            dr.text((ox + 4, 6), tx("Anlage ohne Geschosse (Bühnen, Leitern, Perches, Marker)"), fill=FARBEN["text"],
                    font=schrift)
        else:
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
        _begehbar_zeichnen(bild, dr, bg, oks, gi if gs else None, boeden, px, s, klein, tx)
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
    leg_x = bild.width - 10                              # zweite Zeile: Begehbares (nur was vorkommt)
    for art, text in reversed((("buehne", "Bühne"), ("leiter", "Leiter"), ("perch", "Perch"), ("marker", "Marker"))):
        if not bg[art]:
            continue
        breite = dr.textlength(tx(text), font=klein) + 22
        leg_x -= breite
        dr.rectangle([leg_x, bild.height - 34, leg_x + 12, bild.height - 24], fill=FARBEN_PNG[art])
        dr.text((leg_x + 15, bild.height - 36), tx(text), fill=FARBEN["text"], font=klein)
    puffer = io.BytesIO()
    bild.save(puffer, "PNG")
    roh = puffer.getvalue()
    if ziel:
        Path(ziel).parent.mkdir(parents=True, exist_ok=True)
        from core.dienste import versionsschutz
        with versionsschutz.nachtrag(ziel):          # VS1: z. B. vorschau/grundriss.png einer abgelegten Version
            Path(ziel).write_bytes(roh)
    return roh


def _begehbar_zeichnen(bild, dr, bg: dict, oks: dict, gi: int | None, boeden: list[float], px, s: float, klein, tx):
    """Bühnen, Leitern, Perches und Marker des Geschossfelds ``gi`` (None = einziges Feld) in die Draufsicht."""
    from PIL import Image, ImageChops, ImageDraw

    def hier(y: float) -> bool:
        return gi is None or _feld_bei(boeden, y) == gi

    def farbe(art: str, ok) -> str:
        return FARBEN["fehler"] if ok is False else FARBEN_PNG[art]

    belegt: list[tuple] = []

    def schrift(x: float, y: float, text: str, f: str):
        """Beschriftung links oben bei (x, y); weicht nach unten aus, wenn dort schon eine andere steht."""
        t = tx(text)
        for _ in range(12):
            l, o, r, u = dr.textbbox((x, y), t, font=klein)
            if not any(l < b[2] and r > b[0] and o < b[3] and u > b[1] for b in belegt):
                break
            y += u - o + 2
        belegt.append(dr.textbbox((x, y), t, font=klein))
        dr.text((x, y), t, fill=f, font=klein, stroke_width=2, stroke_fill="white")

    for i, b, y in bg["buehne"]:                       # schraffiert: Linien im Abstand von 0,25 m, auf die Fläche begrenzt
        if not hier(y):
            continue
        f = farbe("buehne", oks.get((None, "buehnen", i)))
        poly = [px(*map(float, p)) for p in b["polygon"]]
        maske = Image.new("L", bild.size, 0)
        ImageDraw.Draw(maske).polygon(poly, fill=255)
        schraffur = Image.new("L", bild.size, 0)
        sd = ImageDraw.Draw(schraffur)
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        schritt = max(4.0, 0.25 * s)
        k = x0 - (y1 - y0)
        while k < x1:
            sd.line([(k, y1), (k + (y1 - y0), y0)], fill=255, width=2)
            k += schritt
        bild.paste(Image.new("RGB", bild.size, f), (0, 0), ImageChops.multiply(maske, schraffur))
        dr.polygon(poly, outline=f, width=2)
        oben = min(poly, key=lambda q: (q[1], q[0]))     # Beschriftung am obersten Eckpunkt (Ringe haben ein Loch)
        schrift(oben[0] + 4, oben[1] + 3, f"{_schluessel(b) or f'Bühne {i}'} ({y:.1f} m)", FARBEN["text"])
    for i, L, y in bg["leiter"]:                       # Pfeil Fuß → (Leiter) → Halte, Höhen an den Halten
        if not hier(y):
            continue
        f = farbe("leiter", oks.get((None, "leitern", i)))
        st = L["stops"]
        zug = [px(*map(float, st[0]["pos"]))]
        if _vek(L.get("leiter_xz"), 2):
            zug.append(px(*map(float, L["leiter_xz"])))
        zug += [px(*map(float, x["pos"])) for x in st[1:]]
        breit = 3 if L.get("art", "leiter") == "leiter" else 5
        dr.line(zug, fill=f, width=breit)
        (ax, ay), (bx, by_) = zug[-2], zug[-1]
        lg = max(math.hypot(bx - ax, by_ - ay), 1e-9)
        ux, uy = (bx - ax) / lg, (by_ - ay) / lg
        sp = 0.3 * s
        dr.polygon([(bx, by_), (bx - ux * sp - uy * sp * 0.5, by_ - uy * sp + ux * sp * 0.5),
                    (bx - ux * sp + uy * sp * 0.5, by_ - uy * sp - ux * sp * 0.5)], fill=f)
        fx, fy = zug[0]
        dr.ellipse([fx - 4, fy - 4, fx + 4, fy + 4], outline=f, width=2)
        schrift(fx + 6, fy + 4, _schluessel(L) or f"Leiter {i}", f)
        for x in st[1:]:
            hx, hy = px(*map(float, x["pos"]))
            schrift(hx + 6, hy - 14, f"↑ {float(x['height_m']):.1f} m", f)
    for i, pe, y in bg["perch"]:                       # Punkt in Standplatzgröße
        if not hier(y):
            continue
        f = farbe("perch", oks.get((None, "perches", i)))
        x, z = map(float, pe["pos"])
        r = max(4.0, STAND[0] / 2 * s)
        cx, cy = px(x, z)
        dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=f, outline="white", width=1)
        schrift(cx + r + 3, cy - 6, _schluessel(pe) or f"Perch {i}", f)
    for i, m, y in bg["marker"]:                       # Kreuz wie im Overlay (±0,25 m)
        if not hier(y):
            continue
        f = FARBEN_PNG["marker"]                       # wie im Overlay ohne Ampel (Markerprüfung: Prüfliste)
        x, z = map(float, m["pos"])
        cx, cy = px(x, z)
        h = max(5.0, 0.25 * s)
        dr.line([(cx - h, cy - h), (cx + h, cy + h)], fill=f, width=2)
        dr.line([(cx - h, cy + h), (cx + h, cy - h)], fill=f, width=2)
        schrift(cx + h + 3, cy - 6, m["name"], f)


__all__ = ["FORMAT", "ARTEN", "DATEI", "lesen", "normalisieren", "marker_namen", "schema_pruefen", "pruefen", "pruefpunkte", "schreiben",
           "Netz", "strahlen", "kasten_treffer", "raum_mitte", "innenumriss", "geschoss_aus_waenden",
           "grundriss_aus_waenden", "overlay_linien", "draufsicht"]
