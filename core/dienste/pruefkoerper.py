"""Prüfkörper für das Begehen (Ego-Kamera) aus den Beilagen einer Version (numpy-frei, ohne Qt).

Liefer-GLBs tragen keine Kollisionsknoten (Absprache mit dem Spiel, 25.12.2026): Die Kollision steht als Vorschlagsboxen
in den Beilagen. Die Werkstatt baut daraus vorübergehende Prüfkörper, an denen man im Ego-Modus abprallt.

Quellen (die erste, die etwas hergibt):

1. ``beilagen/zustaende.json`` – je Zustand ``kollision: [{mitte, groesse, drehung_y, knoten?}]`` in lokalen
   Modellmetern (Box um ``mitte``, gedreht um Y wie three.js ``rotation.y``). Eine Box mit ``knoten`` (beweglicher
   Türflügel) gilt für die Ruhestellung und folgt der Bewegung dieses Knotens (Clip oder Gelenk).
2. ``beilagen/grundriss.json`` – ohne Boxen in zustaende.json: Wandboxen aus ``waende`` (Dicke, Geschosshöhe),
   Türen, Tore und Durchgänge bleiben frei, Fenster sind zu (Scheibe = Wand). Öffnungen mit ``knoten`` (Tür, Tor)
   bekommen Flügel-Prüfkörper aus den Netzen dieses Knotens (``fluegel``), die sich mit ihm bewegen.

Begehbare Flächen aus grundriss.json (Räume mit ``begehbar``, ``buehne``) zählen als Boden auf ihrer Höhe (``boeden``),
dazu Türschwellen quer durch die Wand (``schwellen``).
EG3: Treppen (``ladders`` mit ``art: "treppe"`` zwischen ihren Stops, ``geschosse[].treppen`` von/nach) werden begehbare
Rampen (``treppen``, Breite aus den Daten, sonst 0,9 m); Leitern (``art: "leiter"`` bzw. ohne art) kann man im Ego-Modus
hinaufklettern (``leitern``). Beide gelten auch ohne Prüfkörper (an der sichtbaren Form bzw. an Kollisionsknoten).
Schnittstelle: ``lesen(version_dir, zustand=None)``.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

OFFEN = ("tuer", "tor", "durchgang")       # in den Wandboxen frei
LICHT_MIN = 0.05                           # m: kürzere Wandstücke entfallen


def _json(p: Path) -> dict | None:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def _zahl(v, std=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return std


def _box_ok(b) -> bool:
    return (isinstance(b, dict) and isinstance(b.get("mitte"), list) and len(b["mitte"]) == 3
            and isinstance(b.get("groesse"), list) and len(b["groesse"]) == 3)


def grundzustand(zdaten: dict) -> str | None:
    """Name des Grundzustands in zustaende.json: ``zusatz.grundzustand``, sonst intakt, sonst der erste."""
    namen = [z.get("name") for z in zdaten.get("zustaende") or [] if isinstance(z, dict)]
    g = (zdaten.get("zusatz") or {}).get("grundzustand") if isinstance(zdaten.get("zusatz"), dict) else None
    if g in namen:
        return g
    if "intakt" in namen:
        return "intakt"
    return namen[0] if namen else None


def boxen_aus_zustaenden(zdaten: dict, zustand: str | None = None) -> tuple[str | None, list[dict]]:
    """(Zustand, Boxen) aus zustaende.json; unbekannter Zustand → Grundzustand."""
    zs = {z.get("name"): z for z in zdaten.get("zustaende") or [] if isinstance(z, dict)}
    name = zustand if zustand in zs else grundzustand(zdaten)
    z = zs.get(name) or {}
    out = []
    for b in z.get("kollision") or []:
        if not _box_ok(b):
            continue
        e = {"mitte": [_zahl(x) for x in b["mitte"]], "groesse": [abs(_zahl(x)) for x in b["groesse"]],
             "drehung_y": _zahl(b.get("drehung_y"))}
        if isinstance(b.get("knoten"), str) and b["knoten"]:
            e["knoten"] = b["knoten"]
        if b.get("name"):
            e["name"] = str(b["name"])
        out.append(e)
    return name, out


def wandboxen(geschoss: dict) -> list[dict]:
    """Wandboxen eines Geschosses: jede Wand als Quader (Länge + Dicke an beiden Enden halb, damit die Ecken zu sind),
    Türen/Tore/Durchgänge ausgespart (bis Oberkante Öffnung; der Sturz darüber bleibt), Fenster bleiben zu."""
    y0 = _zahl(geschoss.get("boden_y"))
    h = _zahl(geschoss.get("hoehe"), 2.6)
    oeff = [o for o in geschoss.get("oeffnungen") or [] if isinstance(o, dict)]
    out = []
    for wi, w in enumerate(geschoss.get("waende") or []):
        try:
            (ax, az), (bx, bz) = w["von"], w["nach"]
        except (KeyError, TypeError, ValueError):
            continue
        d = _zahl(w.get("dicke"), 0.2)
        L = math.hypot(bx - ax, bz - az)
        if L < 1e-6:
            continue
        ux, uz = (bx - ax) / L, (bz - az) / L
        dreh = math.atan2(-uz, ux)                        # lokale x-Achse der Box entlang der Wand (three.js rotation.y)
        loecher = []
        for o in oeff:
            if o.get("wand") != wi or o.get("art") not in OFFEN:
                continue
            try:
                mx, mz = o["mitte"]
            except (KeyError, TypeError, ValueError):
                continue
            s = (mx - ax) * ux + (mz - az) * uz
            br = _zahl(o.get("breite"), 1.0)
            unten = _zahl(o.get("bruestung"))
            loecher.append((s - br / 2, s + br / 2, unten, unten + _zahl(o.get("hoehe"), 2.1)))
        stuecke, s = [], -d / 2
        for s0, s1, ya, yb in sorted(loecher):
            stuecke.append((s, s0, 0.0, h))                # Wand bis zur Öffnung
            if ya > LICHT_MIN:
                stuecke.append((s0, s1, 0.0, ya))           # Brüstung (bei Türen meist keine)
            if yb < h - LICHT_MIN:
                stuecke.append((s0, s1, yb, h))             # Sturz
            s = max(s, s1)
        stuecke.append((s, L + d / 2, 0.0, h))
        for sa, sb, ya, yb in stuecke:
            if sb - sa < LICHT_MIN or yb - ya < LICHT_MIN:
                continue
            sm = (sa + sb) / 2
            out.append({"mitte": [round(ax + ux * sm, 4), round(y0 + (ya + yb) / 2, 4), round(az + uz * sm, 4)],
                        "groesse": [round(sb - sa, 4), round(yb - ya, 4), round(d, 4)], "drehung_y": round(dreh, 6),
                        "name": f"{geschoss.get('name') or 'Geschoss'}/{w.get('name') or f'Wand{wi}'}"})
    return out


def boeden(grundriss: dict) -> list[dict]:
    """Begehbare Flächen mit Höhe: Räume (``begehbar`` nicht false) auf ``boden_y`` ihres Geschosses, Bühnen."""
    out = []
    for g in grundriss.get("geschosse") or []:
        if not isinstance(g, dict):
            continue
        for r in g.get("raeume") or []:
            if isinstance(r, dict) and r.get("begehbar", True) is not False and len(r.get("polygon") or []) >= 3:
                out.append({"name": r.get("name") or g.get("name") or "Raum", "boden_y": _zahl(g.get("boden_y")),
                            "polygon": [[_zahl(p[0]), _zahl(p[1])] for p in r["polygon"]]})
    bue = grundriss.get("buehne")
    for b in ([bue] if isinstance(bue, dict) else bue or []):
        if isinstance(b, dict) and len(b.get("polygon") or []) >= 3:
            out.append({"name": b.get("id") or b.get("name") or "Bühne", "boden_y": _zahl(b.get("boden_y")),
                        "polygon": [[_zahl(p[0]), _zahl(p[1])] for p in b["polygon"]], "buehne": True})
    return out


SCHWELLE_UEBERSTAND = 0.3              # m: Türschwelle reicht so weit vor die Wand (Anschluss an Podest/Raum)


def schwellen(grundriss: dict) -> list[dict]:
    """Türschwellen als Boden: je Tür/Tor/Durchgang ohne Brüstung ein Streifen in Öffnungsbreite quer durch die Wand
    (Dicke + je ``SCHWELLE_UEBERSTAND``), damit man von Podest oder Raum ohne Lücke hindurchgeht."""
    out = []
    for g in grundriss.get("geschosse") or []:
        if not isinstance(g, dict):
            continue
        waende = g.get("waende") or []
        for o in g.get("oeffnungen") or []:
            if not isinstance(o, dict) or o.get("art") not in OFFEN or _zahl(o.get("bruestung")) > LICHT_MIN:
                continue
            try:
                w = waende[o["wand"]]
                (ax, az), (bx, bz) = w["von"], w["nach"]
                mx, mz = o["mitte"]
            except (KeyError, IndexError, TypeError, ValueError):
                continue
            L = math.hypot(bx - ax, bz - az)
            if L < 1e-6:
                continue
            ux, uz = (bx - ax) / L, (bz - az) / L
            b2 = _zahl(o.get("breite"), 1.0) / 2
            t2 = _zahl(w.get("dicke"), 0.2) / 2 + SCHWELLE_UEBERSTAND
            poly = [[round(mx + ux * a - uz * t, 4), round(mz + uz * a + ux * t, 4)]
                    for a, t in ((-b2, -t2), (b2, -t2), (b2, t2), (-b2, t2))]
            out.append({"name": f"{g.get('name') or 'Geschoss'}/Schwelle", "boden_y": _zahl(g.get("boden_y")),
                        "polygon": poly, "schwelle": True})
    return out


def fluegel(grundriss: dict) -> list[dict]:
    """Bewegliche Öffnungen (Tür, Tor mit ``knoten``): Flügel-Prüfkörper aus den Netzen des Knotens."""
    out = []
    for g in grundriss.get("geschosse") or []:
        for o in (g.get("oeffnungen") or []) if isinstance(g, dict) else []:
            if isinstance(o, dict) and o.get("art") in ("tuer", "tor") and isinstance(o.get("knoten"), str) and o["knoten"]:
                out.append({"knoten": o["knoten"], "art": o["art"]})
    return out


TREPPE_BREITE = 0.9                     # m, wenn die Daten keine Breite nennen
LEITER_ABSTAND = 0.45                   # m: Fuß (Standpunkt) vor den Sprossen, wenn leiter_xz fehlt


def _stops(L: dict) -> list[list[float]]:
    out = []
    for st in L.get("stops") or []:
        try:
            x, z = st["pos"]
            out.append([_zahl(x), _zahl(st.get("height_m")), _zahl(z)])
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out, key=lambda p: p[1])


def _marker(L: dict) -> dict:
    m = L.get("marker")
    if isinstance(m, dict):
        return {k: v for k, v in (("unten", m.get("bottom")), ("oben", m.get("top"))) if isinstance(v, str) and v}
    return {}


def aufstiege(grundriss: dict) -> tuple[list[dict], list[dict]]:
    """(treppen, leitern) aus grundriss.json.

    Treppe: {id, von: [x, y, z], nach: [x, y, z], breite, marker?} – eine gerade Rampe von unten nach oben (bei
    mehreren Stops je Abschnitt eine). Leiter: {id, unten: [x, y, z], oben: [x, y, z], achse: [x, z], halte, marker?} –
    ``unten``/``oben`` sind die Standpunkte (Fuß, oberster Halt), ``halte`` alle Stops von unten nach oben (man steigt
    an jedem aus), ``achse`` die Lage der Sprossen."""
    treppen, leitern = [], []
    for i, L in enumerate(grundriss.get("ladders") or []):
        if not isinstance(L, dict):
            continue
        st = _stops(L)
        if len(st) < 2:
            continue
        lid = str(L.get("id") or L.get("name") or f"Leiter_{i}")
        mk = _marker(L)
        if L.get("art") == "treppe":
            br = _zahl(L.get("breite"), TREPPE_BREITE) or TREPPE_BREITE
            for k, (a, b) in enumerate(zip(st, st[1:])):
                e = {"id": lid if len(st) == 2 else f"{lid}_{k}", "von": a, "nach": b, "breite": br}
                m = {**({"unten": mk["unten"]} if k == 0 and "unten" in mk else {}),
                     **({"oben": mk["oben"]} if k == len(st) - 2 and "oben" in mk else {})}
                if m:
                    e["marker"] = m
                treppen.append(e)
            continue
        a, b = st[0], st[-1]
        lx = L.get("leiter_xz")
        if isinstance(lx, list) and len(lx) == 2:
            achse = [_zahl(lx[0]), _zahl(lx[1])]
        else:
            dx, dz = b[0] - a[0], b[2] - a[2]
            d = math.hypot(dx, dz)
            achse = [a[0] + dx / d * LEITER_ABSTAND, a[2] + dz / d * LEITER_ABSTAND] if d > 1e-6 else [a[0], a[2]]
        e = {"id": lid, "unten": a, "oben": b, "achse": achse, "halte": st}
        if mk:
            e["marker"] = mk
        leitern.append(e)
    for g in grundriss.get("geschosse") or []:
        for k, t in enumerate((g.get("treppen") or []) if isinstance(g, dict) else []):
            try:
                von = [_zahl(x) for x in t["von"]]
                nach = [_zahl(x) for x in t["nach"]]
            except (KeyError, TypeError, ValueError):
                continue
            if len(von) == 3 and len(nach) == 3:
                a, b = sorted((von, nach), key=lambda p: p[1])
                treppen.append({"id": f"{g.get('name') or 'Geschoss'}/Treppe_{k}", "von": a, "nach": b,
                                "breite": _zahl(t.get("breite"), TREPPE_BREITE) or TREPPE_BREITE})
    return treppen, leitern


def lesen(version_dir, zustand: str | None = None) -> dict:
    """Prüfkörper einer Version: {quelle: beilage|grundriss|None, zustand, boxen, fluegel, boeden, text}.

    ``quelle`` None heißt: keine Beilagen-Boxen – der Viewer nimmt Kollisionsknoten im GLB (Altbestand) oder die
    sichtbare Form. ``boeden`` kommen aus grundriss.json, sobald es eine Quelle gibt."""
    vd = Path(version_dir) if version_dir else None
    leer = {"quelle": None, "zustand": None, "boxen": [], "fluegel": [], "boeden": [], "schwellen": [], "text": "",
            "treppen": [], "leitern": []}
    if vd is None:
        return leer
    bl = vd / "beilagen"
    zd = _json(bl / "zustaende.json")
    gd = _json(bl / "grundriss.json")
    name, boxen = boxen_aus_zustaenden(zd, zustand) if zd else (None, [])
    if gd:
        leer["treppen"], leer["leitern"] = aufstiege(gd)
    fl: list[dict] = []
    if boxen:
        quelle = "beilage"
        n_kn = sum(1 for b in boxen if b.get("knoten"))
        text = (f"Kollision aus Beilage ({len(boxen)} {'Box' if len(boxen) == 1 else 'Boxen'}"
                + (f", davon {n_kn} Türflügel" if n_kn else "") + ")")
    elif gd:
        for g in gd.get("geschosse") or []:
            if isinstance(g, dict):
                boxen += wandboxen(g)
        fl = fluegel(gd)
        if not boxen and not fl:
            return leer
        quelle = "grundriss"
        text = f"Prüfkörper aus grundriss.json ({len(boxen)} Wandboxen" + (f", {len(fl)} Türflügel" if fl else "") + ")"
    else:
        return leer
    return {"quelle": quelle, "zustand": name, "boxen": boxen, "fluegel": fl,
            "boeden": boeden(gd) if gd else [], "schwellen": schwellen(gd) if gd else [], "text": text,
            "treppen": leer["treppen"], "leitern": leer["leitern"]}
