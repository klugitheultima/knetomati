"""Baugruppen: ein Modell aus mehreren Teilen (KI-Form, prozedurale Bausteine, abgetrennte bewegliche Teile).

Konzept: planung/technik/baugruppen.md. Ablauf von `baugruppe_bauen`:
  Quell-Version (KI) -> Trennen (BG3: Teile herauslösen / KI-Fassungen entfernen) -> Bausteine (BG2: prozedural)
  -> Zusammenbauen (eine GLB, je Teil ein Knoten, Gelenke, extras) -> Vorschau -> Messen -> neue Version + Manifest.
Koordinaten in Metern, Dateiachsen (Projekt-Einheit „oben“, Standard +Y).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import tempfile
import tomllib
from pathlib import Path

from core.dienste import _datei as d
from core.dienste import projekte

ARTEN = ("ki", "prozedural", "abgetrennt", "anker", "datei")   # anker = leerer Knoten (Licht, Auspuff, Kamera …);
# datei = fertiges Teil aus einer GLB (Modellkoordinaten wie die KI-Form, z. B. extern nachmodelliert), zählt als fest
ZIELE = ("godot", "threejs")
BEWEGUNGEN = ("scharnier", "schiene", "drehen")
KOLLISIONEN = ("einfach", "genau")
GELENK = "_Gelenk"          # Name des Drehpunkt-Knotens: <Teil>_Gelenk (gleich wie in zusammenbauen.py)
STANDARD_GRENZEN = {"scharnier": [0.0, 90.0], "schiene": [0.0, 1.0], "drehen": None}
# Godot wertet diese Endungen (mit -, _ oder $; Groß/Klein egal) als Importbefehl – Teilnamen dürfen nicht so enden
_GODOT_SUFFIXE = ("noimp", "col", "convcol", "colonly", "convcolonly", "occ", "occonly", "navmesh", "vehicle", "wheel",
                  "rigid", "loop", "cycle", "alpha", "vcol")
_UMLAUTE = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"}
WISSEN_DATEI = Path(__file__).resolve().parents[2] / "daten" / "baugruppen_wissen.toml"


# ----------------------------------------------------------------------------
# Spec prüfen und normalisieren
# ----------------------------------------------------------------------------
def name_normal(text: str) -> str:
    """Knotenname für Godot: Umlaute ersetzt, Leerzeichen/Bindestriche -> _, nur A-Z a-z 0-9 _ (Groß/Klein bleibt)."""
    s = str(text or "").strip()
    for k, v in _UMLAUTE.items():
        s = s.replace(k, v)
    s = re.sub(r"[\s\-]+", "_", s)
    s = re.sub(r"[^A-Za-z0-9_]", "", s).strip("_")
    return s


def _vektor(v, feld: str, teil: str, standard=None) -> list[float]:
    if v is None:
        if standard is None:
            raise ValueError(f"Teil „{teil}“: {feld} fehlt")
        return list(standard)
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ValueError(f"Teil „{teil}“: {feld} braucht drei Zahlen [x, y, z]")
    try:
        out = [float(x) for x in v]
    except (TypeError, ValueError):
        raise ValueError(f"Teil „{teil}“: {feld} braucht drei Zahlen [x, y, z]") from None
    if not all(math.isfinite(x) for x in out):
        raise ValueError(f"Teil „{teil}“: {feld} enthält ungültige Zahlen")
    return out


ANKER = ("mitte", "unten", "oben")


def _position(v, teil: str):
    """[x, y, z] oder Bezug auf ein Trennergebnis:
    {"von_trennung": "<Regelname>", "index": 0, "anker": "mitte|unten|oben", "versatz": [dx, dy, dz]}."""
    if isinstance(v, dict):
        if not v.get("von_trennung"):
            raise ValueError(f"Teil „{teil}“: position als Objekt braucht „von_trennung“ (Name einer Trennregel)")
        anker = v.get("anker") or "mitte"
        if anker not in ANKER:
            raise ValueError(f"Teil „{teil}“: anker „{anker}“ unbekannt (mitte, unten, oben)")
        try:
            index = int(v.get("index") or 0)
        except (TypeError, ValueError):
            raise ValueError(f"Teil „{teil}“: index muss eine ganze Zahl sein") from None
        return {"von_trennung": name_normal(v["von_trennung"]), "index": index, "anker": anker,
                "versatz": _vektor(v.get("versatz"), "position.versatz", teil, (0, 0, 0))}
    return _vektor(v, "position", teil, (0, 0, 0))


def _beweglich(b, teil: str) -> dict | None:
    if not b:
        return None
    if not isinstance(b, dict):
        raise ValueError(f"Teil „{teil}“: beweglich muss ein Objekt sein")
    art = b.get("art")
    if art not in BEWEGUNGEN:
        raise ValueError(f"Teil „{teil}“: Bewegungsart „{art}“ unbekannt (erlaubt: {', '.join(BEWEGUNGEN)})")
    achse = _vektor(b.get("achse"), "beweglich.achse", teil)
    laenge = math.sqrt(sum(x * x for x in achse))
    if laenge < 1e-9:
        raise ValueError(f"Teil „{teil}“: beweglich.achse darf nicht (0, 0, 0) sein")
    achse = [round(x / laenge, 6) for x in achse]
    punkt = _vektor(b.get("punkt"), "beweglich.punkt", teil)
    grenzen = b.get("grenzen", STANDARD_GRENZEN[art])
    if grenzen is not None:
        if not isinstance(grenzen, (list, tuple)) or len(grenzen) != 2:
            raise ValueError(f"Teil „{teil}“: beweglich.grenzen braucht [von, bis]")
        grenzen = sorted(float(x) for x in grenzen)
    return {"art": art, "achse": achse, "punkt": punkt, "grenzen": grenzen}


def _quat_mal(a, b):
    """Hamilton-Produkt zweier Quaternionen [x, y, z, w] (erst b, dann a drehen)."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]


def _quat_achse(achse, winkel_rad: float) -> list[float]:
    s = math.sin(winkel_rad / 2)
    return [achse[0] * s, achse[1] * s, achse[2] * s, math.cos(winkel_rad / 2)]


def drehung_lokal_normal(v, teil: str = "") -> list[float] | None:
    """Absolute lokale Grunddrehung (Ruhepose) eines Teilknotens als Quaternion [x, y, z, w] (Dateiachsen, relativ zum
    Eltern-Knoten). Erlaubt: [x, y, z, w] (Quaternion), [rx, ry, rz] (Euler XYZ in Grad wie `drehung`) oder
    {"achse": [x, y, z], "winkel": Grad | "winkel_rad": Radiant}. None = keine eigene Drehung."""
    if v is None:
        return None
    if isinstance(v, dict):
        achse = _vektor(v.get("achse"), "drehung_lokal.achse", teil)
        laenge = math.sqrt(sum(x * x for x in achse))
        if laenge < 1e-9:
            raise ValueError(f"Teil „{teil}“: drehung_lokal.achse darf nicht (0, 0, 0) sein")
        if v.get("winkel_rad") is not None:
            w = float(v["winkel_rad"])
        elif v.get("winkel") is not None:
            w = math.radians(float(v["winkel"]))
        else:
            raise ValueError(f"Teil „{teil}“: drehung_lokal braucht winkel (Grad) oder winkel_rad")
        q = _quat_achse([x / laenge for x in achse], w)
    elif isinstance(v, (list, tuple)) and len(v) == 4:
        try:
            q = [float(x) for x in v]
        except (TypeError, ValueError):
            raise ValueError(f"Teil „{teil}“: drehung_lokal als Quaternion braucht vier Zahlen [x, y, z, w]") from None
        n = math.sqrt(sum(x * x for x in q))
        if not math.isfinite(n) or n < 1e-9:
            raise ValueError(f"Teil „{teil}“: drehung_lokal ist keine gültige Quaternion")
        q = [x / n for x in q]
    elif isinstance(v, (list, tuple)) and len(v) == 3:
        rx, ry, rz = (math.radians(x) for x in _vektor(v, "drehung_lokal", teil))
        # Euler XYZ: erst X, dann Y, dann Z (wie Blender/„drehung“)
        q = _quat_mal(_quat_achse([0, 0, 1], rz), _quat_mal(_quat_achse([0, 1, 0], ry), _quat_achse([1, 0, 0], rx)))
    else:
        raise ValueError(f"Teil „{teil}“: drehung_lokal braucht [x, y, z, w], [rx, ry, rz] (Grad) oder "
                         "{achse, winkel|winkel_rad}")
    if q[3] < 0:   # eindeutige Schreibweise (w ≥ 0)
        q = [-x for x in q]
    return [round(x, 9) + 0.0 for x in q]


WURZEL = "/"   # eltern = "/" (oder Name mit führendem „/“): Teil liegt ganz oben (Wurzel bzw. Szene), nicht am KI-Teil


def _pfad_teilen(roh) -> tuple[str, str | None, bool]:
    """Name mit Knotenpfad: „Turret/BarrelPivot“ -> ("BarrelPivot", "Turret", False); „/Axle_F“ -> ("Axle_F", None, True).
    Ohne „/“: (Name, None, False). Jeder Pfadteil wird wie ein Name normalisiert."""
    text = str(roh or "").strip()
    if "/" not in text:
        return name_normal(text), None, False
    oben = text.startswith("/")
    teile = [name_normal(x) for x in text.strip("/").split("/") if x.strip()]
    if not teile:
        return "", None, oben
    return teile[-1], (teile[-2] if len(teile) > 1 else None), (oben and len(teile) == 1) or (len(teile) == 1)


def normalisieren(teile_spec) -> list[dict]:
    """Teile-Spec prüfen und vervollständigen. Nimmt eine Liste oder {"teile": [...]}.

    Regeln: Namen eindeutig und Godot-tauglich; höchstens ein Teil „ki“ (der Rest der KI-Form);
    „abgetrennt“ braucht `quelle` (Trennregel) und ein KI-Teil; „prozedural“ braucht `baustein`;
    `ersetzt` (Trennregel oder Liste) schneidet die KI-Fassung aus der KI-Form heraus und verwirft sie;
    `eltern` muss ein anderes Teil sein (Standard: das KI-Teil), keine Kreise."""
    if isinstance(teile_spec, dict):
        teile_spec = teile_spec.get("teile")
    if not isinstance(teile_spec, list) or not teile_spec:
        raise ValueError("Keine Teile angegeben (Liste von Teilen erwartet)")
    out: list[dict] = []
    an_wurzel: set[str] = set()
    for i, roh in enumerate(teile_spec):
        if not isinstance(roh, dict):
            raise ValueError(f"Teil {i + 1}: Objekt erwartet")
        name, pfad_eltern, oben_an = _pfad_teilen(roh.get("name", ""))
        if roh.get("eltern") is not None and pfad_eltern is not None and name_normal(roh["eltern"]) != pfad_eltern:
            raise ValueError(f"Teil „{name}“: eltern „{roh['eltern']}“ passt nicht zum Pfad „{roh.get('name')}“")
        if not name or not name[0].isalpha():
            raise ValueError(f"Teil {i + 1}: Name fehlt oder beginnt nicht mit einem Buchstaben ({roh.get('name')!r})")
        for s in _GODOT_SUFFIXE:
            if name.lower().endswith("_" + s):
                raise ValueError(f"Teil „{name}“: Name darf nicht auf „_{s}“ enden (Godot liest das als Importbefehl)")
        if name.endswith(GELENK) or "_Kollision" in name:
            raise ValueError(f"Teil „{name}“: Endungen „{GELENK}“ und „_Kollision“ sind für Hilfsknoten reserviert")
        art = roh.get("art")
        if art not in ARTEN:
            raise ValueError(f"Teil „{name}“: Art „{art}“ unbekannt (erlaubt: {', '.join(ARTEN)})")
        eltern_roh = roh.get("eltern")
        if eltern_roh == WURZEL or oben_an:
            an_wurzel.add(name)
            eltern = None
        else:
            eltern = pfad_eltern or (name_normal(eltern_roh) if eltern_roh else None)
        t = {"name": name, "art": art,
             "position": _position(roh.get("position"), name),
             "drehung": _vektor(roh.get("drehung"), "drehung", name, (0, 0, 0)),
             "eltern": eltern,
             "beweglich": _beweglich(roh.get("beweglich"), name),
             "material": str(roh["material"]).strip() if roh.get("material") else None,
             "kollision": roh.get("kollision") or None,
             "umfaerbbar": bool(roh.get("umfaerbbar", False))}
        if "/" in str(roh.get("name", "")):
            t["pfad"] = str(roh["name"]).strip().strip("/")
        if roh.get("verbinden"):
            # Geometrie geht in das Netz des Eltern-Teils über (kein eigener Knoten, z. B. Antennen am Rumpf)
            if art not in ("prozedural", "abgetrennt", "datei") or roh.get("beweglich"):
                raise ValueError(f"Teil „{name}“: verbinden geht nur bei festen prozeduralen/abgetrennten Teilen")
            t["verbinden"] = True
        if roh.get("ursprung") is not None:
            t["ursprung"] = _vektor(roh["ursprung"], "ursprung", name)
        if roh.get("drehung_lokal") is not None:
            # Grunddrehung des Knotens (z. B. Ruhepose eines Arms): bleibt als lokale Drehung im Export stehen
            t["drehung_lokal"] = drehung_lokal_normal(roh["drehung_lokal"], name)
        if roh.get("extras") is not None:
            if not isinstance(roh["extras"], dict) or "knetomati" in roh["extras"]:
                raise ValueError(f"Teil „{name}“: extras muss ein Objekt sein (ohne Schlüssel „knetomati“)")
            try:
                t["extras"] = json.loads(json.dumps(roh["extras"]))
            except (TypeError, ValueError):
                raise ValueError(f"Teil „{name}“: extras muss JSON-tauglich sein") from None
        if t["kollision"] not in (None, *KOLLISIONEN):
            raise ValueError(f"Teil „{name}“: Kollision „{t['kollision']}“ unbekannt (einfach, genau oder leer)")
        if art == "anker":
            if roh.get("baustein") or roh.get("quelle") or roh.get("ersetzt"):
                raise ValueError(f"Teil „{name}“: Anker sind leere Knoten (ohne baustein, quelle, ersetzt)")
            t["kollision"] = None
            t["material"] = None
            if roh.get("anker_art"):
                t["anker_art"] = name_normal(roh["anker_art"]).lower()
        for k in ("rad", "fahrzeug"):   # freie Fahrzeugdaten (z. B. Raddurchmesser) landen in den extras des Teils
            if isinstance(roh.get(k), dict):
                t[k] = dict(roh[k])
        if art == "prozedural":
            if not roh.get("baustein"):
                raise ValueError(f"Teil „{name}“: prozedurale Teile brauchen `baustein` (z. B. wendeltreppe)")
            par = roh.get("parameter") or {}
            if not isinstance(par, dict):
                raise ValueError(f"Teil „{name}“: parameter muss ein Objekt sein")
            t["baustein"] = str(roh["baustein"])
            t["parameter"] = dict(par)
        if art == "datei":
            glb_pfad = Path(str(roh.get("glb") or ""))
            if not roh.get("glb") or glb_pfad.suffix.lower() != ".glb" or not glb_pfad.is_file():
                raise ValueError(f"Teil „{name}“: Art „datei“ braucht `glb` (Pfad zu einer vorhandenen .glb)")
            t["glb"] = str(glb_pfad)
        if art == "abgetrennt":
            if not isinstance(roh.get("quelle"), dict) or not roh["quelle"]:
                raise ValueError(f"Teil „{name}“: abgetrennte Teile brauchen `quelle` (Trennregel)")
            t["quelle"] = dict(roh["quelle"])
        ersetzt = roh.get("ersetzt")
        if ersetzt:
            liste = ersetzt if isinstance(ersetzt, list) else [ersetzt]
            if not all(isinstance(r, dict) and r for r in liste):
                raise ValueError(f"Teil „{name}“: ersetzt muss eine Trennregel oder eine Liste davon sein")
            t["ersetzt"] = [dict(r) for r in liste]
        out.append(t)

    namen = [t["name"] for t in out]
    doppelt = sorted({n for n in namen if namen.count(n) > 1})
    if doppelt:
        raise ValueError("Teilenamen nicht eindeutig: " + ", ".join(doppelt))
    ki = [t for t in out if t["art"] == "ki"]
    if len(ki) > 1:
        raise ValueError("Höchstens ein Teil der Art „ki“ (der Rest der KI-Form): " + ", ".join(t["name"] for t in ki))
    braucht_ki = [t["name"] for t in out if t["art"] == "abgetrennt" or t.get("ersetzt")]
    if braucht_ki and not ki:
        raise ValueError("Abtrennen/Ersetzen braucht ein Teil der Art „ki“ (die KI-Form): " + ", ".join(braucht_ki))
    wurzel_ki = ki[0]["name"] if ki else None
    for t in out:
        if t["eltern"] is None and t["art"] != "ki" and wurzel_ki and t["name"] not in an_wurzel:
            t["eltern"] = wurzel_ki
        if t["eltern"] == t["name"]:
            raise ValueError(f"Teil „{t['name']}“ kann nicht sein eigenes Eltern-Teil sein")
        if t["eltern"] and t["eltern"] not in namen:
            raise ValueError(f"Teil „{t['name']}“: Eltern-Teil „{t['eltern']}“ gibt es nicht")
    regelnamen = [r["name"] for r in trennregeln(out)]
    doppelt = sorted({n for n in regelnamen if regelnamen.count(n) > 1})
    if doppelt:
        raise ValueError("Namen der Trennregeln nicht eindeutig: " + ", ".join(doppelt))
    for t in out:
        if isinstance(t["position"], dict) and t["position"]["von_trennung"] not in regelnamen:
            raise ValueError(f"Teil „{t['name']}“: position.von_trennung „{t['position']['von_trennung']}“ ist keine "
                             f"Trennregel (vorhanden: {', '.join(regelnamen) or 'keine'})")
    eltern = {t["name"]: t["eltern"] for t in out}
    for n in namen:   # Kreise
        gesehen, x = set(), n
        while x:
            if x in gesehen:
                raise ValueError(f"Kreis in der Eltern-Kette bei „{n}“")
            gesehen.add(x)
            x = eltern.get(x)
    return out


def trennregeln(teile: list[dict]) -> list[dict]:
    """Regeln für BG3 (`blender.teile_trennen`): je abgetrenntem Teil eine behaltene Regel (Name = Teilname),
    je `ersetzt` eine verworfene Regel (Name aus der Regel, sonst <Teil>_ersetzt_<n>).
    Reihenfolge: erst abtrennen, dann entfernen."""
    regeln = [{**t["quelle"], "name": t["name"], "aktion": "abtrennen"} for t in teile if t["art"] == "abgetrennt"]
    for t in teile:
        for i, r in enumerate(t.get("ersetzt") or [], 1):
            regeln.append({**r, "name": name_normal(r.get("name") or "") or f"{t['name']}_ersetzt_{i}", "aktion": "entfernen"})
    return regeln


GELENK_ARTEN = ("eigener_knoten", "im_teil")
EXPORT_SCHLUESSEL = ("wurzel", "gelenke", "kollision", "szene_extras", "max_dreiecke", "max_surfaces", "ausrichtung",
                     "grenzschutz", "reduktion_gewichte")


def reduktion_gewichte_normal(roh) -> list[dict]:
    """Bereichsgewichte für das Nachreduzieren: [{min: [x,y,z], max: [x,y,z], gewicht: 0…1}] (Dateiachsen).
    Kleines Gewicht = dort weniger reduzieren (0 = Punkte bleiben stehen), 1 = normal."""
    if not isinstance(roh, list):
        raise ValueError("reduktion_gewichte muss eine Liste von Quadern sein")
    out = []
    for i, b in enumerate(roh, 1):
        if not isinstance(b, dict):
            raise ValueError(f"reduktion_gewichte[{i}]: Objekt erwartet")
        mn = _vektor(b.get("min"), "reduktion_gewichte.min", "Export")
        mx = _vektor(b.get("max"), "reduktion_gewichte.max", "Export")
        if any(a > c for a, c in zip(mn, mx)):
            raise ValueError(f"reduktion_gewichte[{i}]: min muss kleiner als max sein")
        w = float(b.get("gewicht", 1.0))
        if not 0.0 <= w <= 1.0:
            raise ValueError(f"reduktion_gewichte[{i}]: gewicht muss zwischen 0 und 1 liegen")
        out.append({"min": mn, "max": mx, "gewicht": w})
    return out


def export_normal(roh: dict | None) -> dict:
    """Exportoptionen einer Baugruppe prüfen: wurzel (bool, Standard true), gelenke (eigener_knoten | im_teil),
    kollision (bool, false = Projektregel „keine Kollisionsknoten“), szene_extras (Objekt), max_dreiecke (Budget für
    das ganze Modell: der KI-Rest wird nach dem Trennen nachreduziert), max_surfaces (nur Prüfung), grenzschutz (bool,
    Standard true: Material-/Farbgrenzen beim Nachreduzieren festhalten; false = freie Reduktion, hält dünne Teile
    und den Umriss besser, verschmiert aber Materialgrenzen)."""
    roh = dict(roh or {})
    unbekannt = sorted(set(roh) - set(EXPORT_SCHLUESSEL))
    if unbekannt:
        raise ValueError("Unbekannte Exportoptionen: " + ", ".join(unbekannt))
    out: dict = {}
    for k in ("wurzel", "kollision", "grenzschutz"):
        if k in roh and roh[k] is not None:
            out[k] = bool(roh[k])
    if roh.get("gelenke") is not None:
        if roh["gelenke"] not in GELENK_ARTEN:
            raise ValueError(f"gelenke: {' | '.join(GELENK_ARTEN)}")
        out["gelenke"] = roh["gelenke"]
    if roh.get("szene_extras") is not None:
        if not isinstance(roh["szene_extras"], dict):
            raise ValueError("szene_extras muss ein Objekt sein")
        out["szene_extras"] = json.loads(json.dumps(roh["szene_extras"]))
    for k in ("max_dreiecke", "max_surfaces"):
        if roh.get(k) is not None:
            v = int(roh[k])
            if v <= 0:
                raise ValueError(f"{k} muss größer als 0 sein")
            out[k] = v
    if roh.get("reduktion_gewichte") is not None:
        out["reduktion_gewichte"] = reduktion_gewichte_normal(roh["reduktion_gewichte"])
    if roh.get("ausrichtung") is not None:
        a = roh["ausrichtung"]
        if not isinstance(a, dict):
            raise ValueError("ausrichtung braucht {drehung, versatz}")
        out["ausrichtung"] = {"drehung": _vektor(a.get("drehung"), "ausrichtung.drehung", "Export", (0, 0, 0)),
                              "versatz": _vektor(a.get("versatz"), "ausrichtung.versatz", "Export", (0, 0, 0))}
    return out


def clips_normal(roh, teile: list[dict]) -> list[dict]:
    """Clips (Drehspuren) prüfen: [{name, dauer (s), fps, spuren: [{teil, achse, werte: [[t, winkel_rad], …],
    absolut}]}]. absolut: true = die Winkel sind die ganze lokale Drehung um die Achse (Grunddrehung wird ersetzt),
    sonst kommen sie zur Grunddrehung (`drehung_lokal`) dazu."""
    if not roh:
        return []
    if not isinstance(roh, list):
        raise ValueError("clips muss eine Liste sein")
    namen = {t["name"] for t in teile}
    out = []
    for c in roh:
        if not isinstance(c, dict) or not str(c.get("name") or "").strip():
            raise ValueError("Clip braucht einen Namen")
        name = str(c["name"]).strip()
        dauer = float(c.get("dauer") or 0)
        if dauer <= 0:
            raise ValueError(f"Clip „{name}“: dauer muss größer als 0 sein")
        spuren = []
        for sp in c.get("spuren") or []:
            teil = _pfad_teilen(sp.get("teil", ""))[0]
            if teil not in namen:
                raise ValueError(f"Clip „{name}“: Teil „{sp.get('teil')}“ gibt es nicht")
            achse = _vektor(sp.get("achse"), "achse", teil)
            laenge = math.sqrt(sum(x * x for x in achse))
            if laenge < 1e-9:
                raise ValueError(f"Clip „{name}“: Achse von „{teil}“ ist (0, 0, 0)")
            werte = sp.get("werte") or []
            if len(werte) < 2 or not all(isinstance(w, (list, tuple)) and len(w) == 2 for w in werte):
                raise ValueError(f"Clip „{name}“, Teil „{teil}“: werte braucht mindestens zwei Paare [zeit, winkel]")
            spuren.append({"teil": teil, "achse": [round(x / laenge, 6) for x in achse],
                           "werte": sorted([[float(t), float(w)] for t, w in werte]),
                           **({"absolut": True} if sp.get("absolut") else {})})
        if not spuren:
            raise ValueError(f"Clip „{name}“ hat keine Spur")
        out.append({"name": name, "dauer": dauer, "fps": int(c.get("fps") or 24), "spuren": spuren,
                    **({"schleife": bool(c["schleife"])} if "schleife" in c else {})})
    if len({c["name"] for c in out}) != len(out):
        raise ValueError("Clipnamen nicht eindeutig")
    return out


def spec_normalisieren(spec) -> dict:
    """Ganze Spec: Liste von Teilen oder {"teile": [...], "clips": [...], "export": {...}} -> {teile, clips, export}."""
    teile = normalisieren(spec)
    roh = spec if isinstance(spec, dict) else {}
    return {"teile": teile, "clips": clips_normal(roh.get("clips"), teile), "export": export_normal(roh.get("export"))}


def export_regeln(projekt: str | None, bereich: str | None = None) -> dict:
    """Projekt-/Bereichsregeln für den Export: projekt.toml [baugruppen] (flache Schlüssel), darüber bereich.json
    „baugruppen“ (z. B. Fahrzeuge: {"kollision": false, "wurzel": false, "gelenke": "im_teil"})."""
    out: dict = {}
    if not projekt:
        return out
    try:
        out.update(projekte.lade(projekt).get("baugruppen") or {})
    except FileNotFoundError:
        return out
    if bereich:
        try:
            out.update(projekte.bereich_lade(projekt, bereich).get("baugruppen") or {})
        except FileNotFoundError:
            pass
    return export_normal({k: v for k, v in out.items() if k in EXPORT_SCHLUESSEL})


def _pfad_aus(eintrag) -> Path | None:
    if not eintrag:
        return None
    if isinstance(eintrag, (str, Path)):
        return Path(eintrag)
    if isinstance(eintrag, dict):
        for k in ("glb", "datei", "teil", "teil_glb", "pfad"):
            if eintrag.get(k):
                return Path(eintrag[k])
    return None


def trennen_auswerten(erg: dict, regeln: list[dict]) -> tuple[Path, dict[str, Path]]:
    """Ergebnis von `blender.teile_trennen` lesen. Erwartet (vereinbart):
    {"rest": <glb>, "teile": [{"name", "glb", ...}]}; verträgt auch {"teile": {name: glb}} und je Teil ein „rest“
    (dann gilt der letzte – Regeln laufen nacheinander)."""
    eintraege = erg.get("teile") or erg.get("regeln") or erg.get("ergebnisse") or []
    if isinstance(eintraege, dict):
        eintraege = [{"name": k, **(v if isinstance(v, dict) else {"glb": v})} for k, v in eintraege.items()]
    rest = _pfad_aus(erg.get("rest") or erg.get("rest_glb"))
    teile: dict[str, Path] = {}
    for i, e in enumerate(eintraege):
        name = (e.get("name") if isinstance(e, dict) else None) or (regeln[i]["name"] if i < len(regeln) else None)
        p = _pfad_aus(e)
        if name and p:
            teile[name] = p
        if isinstance(e, dict) and e.get("rest"):
            rest = _pfad_aus(e["rest"])
    if rest is None:
        raise RuntimeError("Trennen lieferte keinen Rest (KI-Form ohne die abgetrennten Teile)")
    fehlen = [r["name"] for r in regeln if r.get("aktion") == "abtrennen" and r["name"] not in teile]
    if fehlen:
        raise RuntimeError("Trennen lieferte diese Teile nicht: " + ", ".join(fehlen))
    return rest, teile


def _punkt(v):
    if isinstance(v, (list, tuple)) and len(v) == 3:
        try:
            return [float(x) for x in v]
        except (TypeError, ValueError):
            return None
    return None


def _stueck(e: dict) -> dict | None:
    """Ein Stück aus dem Trennergebnis: {mitte, unten, oben} (unten/oben = Mitte der Unter-/Oberseite der Box)."""
    mn, mx = _punkt(e.get("bbox_min")), _punkt(e.get("bbox_max"))
    mitte = next((_punkt(e.get(k)) for k in ("mitte", "position", "schwerpunkt", "zentrum", "punkt") if _punkt(e.get(k))), None)
    if mn and mx:
        m = [(a + b) / 2 for a, b in zip(mn, mx)]
        return {"mitte": mitte or m, "unten": [m[0], mn[1], m[2]], "oben": [m[0], mx[1], m[2]], "bbox": True}
    if mitte:
        return {"mitte": mitte, "unten": mitte, "oben": mitte, "bbox": False}
    return None


def _aus_regel(r: dict) -> list[dict]:
    """Notlösung, wenn das Trennergebnis keine Lagen liefert: Lage aus der Regel selbst (nur absolute Angaben):
    kugel/punkte -> je Punkt eine Lage, box -> Mitte der Box."""
    if r.get("relativ"):
        return []
    out = []
    if r.get("art") in ("kugel", "punkte"):
        for p in r.get("punkte") or ([r["mitte"]] if r.get("mitte") else []):
            s = _stueck({"mitte": p})
            if s:
                out.append(s)
    elif r.get("art") == "box" and _punkt(r.get("min")) and _punkt(r.get("max")):
        s = _stueck({"bbox_min": r["min"], "bbox_max": r["max"]})
        if s:
            out.append(s)
    return out


def trenn_positionen(erg: dict, regeln: list[dict] | None = None) -> dict[str, list[dict]]:
    """Lagen der herausgelösten/entfernten Stücke je Regelname, aus dem Ergebnis von `teile_trennen`.
    Verträgt je Regel-Eintrag: mitte/position/schwerpunkt [x,y,z], bbox_min/bbox_max, oder eine Liste
    „positionen“ / „stuecke“ (z. B. bei „lose Teile“ mehrere Zapfen). Dateiachsen, Meter."""
    out: dict[str, list[dict]] = {}
    quellen = []
    for k in ("teile", "regeln", "ergebnisse", "entfernt"):
        v = erg.get(k)
        if isinstance(v, dict):
            v = [{"name": n, **(x if isinstance(x, dict) else {})} for n, x in v.items()]
        if isinstance(v, list):
            quellen += [e for e in v if isinstance(e, dict)]
    for e in quellen:
        name = name_normal(e.get("name") or "")
        if not name:
            continue
        stuecke = []
        for x in (e.get("positionen") or e.get("stuecke") or []):
            s = _stueck(x) if isinstance(x, dict) else _stueck({"mitte": x})
            if s:
                stuecke.append(s)
        if not stuecke:
            s = _stueck(e)
            if s:
                stuecke.append(s)
        if stuecke:
            out.setdefault(name, []).extend(stuecke)
    for r in regeln or []:
        n = name_normal(r.get("name") or "")
        if n and n not in out:
            stuecke = _aus_regel(r)
            if stuecke:
                out[n] = stuecke
    return out


def position_aufloesen(pos, positionen: dict[str, list[dict]], teil: str) -> list[float]:
    """Position aus der Spec in Zahlen: Liste bleibt, {"von_trennung": …} wird aus `positionen` genommen."""
    if not isinstance(pos, dict):
        return list(pos)
    stuecke = positionen.get(pos["von_trennung"]) or []
    if pos["index"] >= len(stuecke) or pos["index"] < 0:
        raise RuntimeError(f"Teil „{teil}“: Trennregel „{pos['von_trennung']}“ lieferte {len(stuecke)} Lage(n), "
                           f"gebraucht wird Nr. {pos['index']} (Zählung ab 0)")
    p = stuecke[pos["index"]][pos["anker"]]
    return [round(a + b, 6) for a, b in zip(p, pos["versatz"])]


# ----------------------------------------------------------------------------
# Wissen: wann zerlegen?
# ----------------------------------------------------------------------------
def _toml(pfad: Path) -> dict:
    try:
        with open(pfad, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        return {}


def wissen(projekt: str | None = None) -> dict:
    """Allgemeines Wissen (programm/daten) + Projektwissen (projekte/<id>/wissen/baugruppen.toml), Feld für Feld."""
    w = _toml(WISSEN_DATEI)
    if projekt:
        try:
            extra = _toml(projekte.projekt_pfad(projekt) / "wissen" / "baugruppen.toml")
        except FileNotFoundError:
            extra = {}
        if extra.get("allgemein", {}).get("regeln"):
            w.setdefault("allgemein", {})["regeln"] = list(w.get("allgemein", {}).get("regeln", [])) + list(extra["allgemein"]["regeln"])
        for k, v in (extra.get("art") or {}).items():
            w.setdefault("art", {}).setdefault(k, {}).update(v)
    return w


def _einfach(text: str) -> str:
    t = str(text or "").lower()
    for k, v in _UMLAUTE.items():
        t = t.replace(k.lower(), v.lower())
    return t


def vorschlag(text: str = "", projekt: str | None = None, modellart: str | None = None) -> dict:
    """Passende Modellarten zu Titel/Beschreibung (Stichworte) und die allgemeinen Regeln – Grundlage für die
    Entscheidung des steuernden LLM. Es wird nichts gebaut."""
    w = wissen(projekt)
    t = _einfach(text)
    arten = []
    for aid, a in (w.get("art") or {}).items():
        treffer = [s for s in a.get("stichworte", []) if _einfach(s) in t]   # Teilwort: „Stahltank“ enthält „tank“
        if modellart == aid or treffer:
            arten.append({"id": aid, "name": a.get("name", aid), "treffer": treffer,
                          "prozedural": a.get("prozedural", []), "abtrennen": a.get("abtrennen", []),
                          "bewegung": a.get("bewegung", {}), "kollision": a.get("kollision"),
                          "anker": a.get("anker", []), "ablauf": a.get("ablauf", []),
                          "hinweise": a.get("hinweise", [])})
    arten.sort(key=lambda a: -len(a["treffer"]))
    return {"regeln": (w.get("allgemein") or {}).get("regeln", []), "modellarten": arten,
            "alle_arten": sorted((w.get("art") or {}).keys())}


# ----------------------------------------------------------------------------
# Bauen
# ----------------------------------------------------------------------------
def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _material(projekt: str, name: str, katalog: dict | None) -> dict:
    from core.dienste import materialien
    try:
        p = materialien.platz_aufloesen(katalog, name) if katalog else {"name": name}
    except Exception:  # noqa: BLE001 – Material ist Beigabe
        p = {"name": name}
    out = {"name": name, "farbe": p.get("farbe") or "#808080", "metall": p.get("metall", 0.0),
           "rauheit": p.get("rauheit", 0.8), "rolle": p.get("rolle", "fest")}
    if p.get("umfaerbbar"):
        out["umfaerbbar"] = p["umfaerbbar"]
    return out


def exportziel(projekt: str | None) -> str:
    """Ziel-Engine für den Zusammenbau: `[projekt] ziel = "godot" | "threejs"` in projekt.toml; sonst aus der Engine
    (web -> threejs, alles andere -> godot)."""
    if not projekt:
        return "godot"
    try:
        pr = projekte.lade(projekt).get("projekt", {})
    except FileNotFoundError:
        return "godot"
    z = str(pr.get("ziel") or "").strip().lower()
    if z in ZIELE:
        return z
    return "threejs" if pr.get("engine") == "web" else "godot"


def baugruppe_bauen(projekt: str, bereich: str, modell: str, quell_version: int | None, teile_spec,
                    fortschritt=None, oben: str | None = None) -> dict:
    """Baut aus einer KI-Version und der Teile-Spec eine neue Version (Baugruppe). Gibt {version, pfad, teile,
    dreiecke, masse_m, hinweise} zurück. Ohne Teil „ki“ wird keine Quell-Version gebraucht (rein prozedural).
    fortschritt(text, anteil) optional."""
    from core.motoren import blender
    from core.dienste import versionen

    def melde(text, anteil):
        if fortschritt:
            fortschritt(text, anteil)

    spec = spec_normalisieren(teile_spec)
    teile, clips = spec["teile"], spec["clips"]
    export = {**export_regeln(projekt, bereich), **spec["export"]}   # Spec gewinnt vor Projekt-/Bereichsregel
    oben = oben or projekte.lade(projekt).get("einheiten", {}).get("oben", "+Y")
    md = projekte.modell_pfad(projekt, bereich, modell)
    hat_ki = any(t["art"] == "ki" for t in teile)
    quelle = None
    quell_manifest: dict = {}
    if hat_ki:
        vs = projekte.versionen_liste(md)
        if quell_version is None:
            if not vs:
                raise FileNotFoundError(f"Modell {modell} hat noch keine Version (KI-Form fehlt)")
            quell_version = vs[-1]
        qdir = projekte.version_pfad(projekt, bereich, modell, int(quell_version))
        quelle = qdir / "modell.glb"
        if not quelle.is_file():
            raise FileNotFoundError(f"modell.glb fehlt in Version v{quell_version}")
        try:
            quell_manifest = versionen.manifest_lesen(qdir)
        except FileNotFoundError:
            quell_manifest = {}
    for t in teile:   # vor dem Anlegen der Version: fehlende Bausteinfunktionen früh melden
        if t["art"] == "prozedural" and not hasattr(blender, "baustein"):
            raise RuntimeError("Die Bauteil-Bibliothek (blender.baustein) ist noch nicht eingebaut.")
    regeln = trennregeln(teile)
    if regeln and not hasattr(blender, "teile_trennen"):
        raise RuntimeError("Das Trennen (blender.teile_trennen) ist noch nicht eingebaut.")

    n, vdir = projekte.neue_version(projekt, bereich, modell)
    tmp = Path(tempfile.mkdtemp(prefix="baugruppe_"))
    hinweise: list[str] = []
    try:
        dateien: dict[str, Path] = {}
        positionen: dict[str, list[dict]] = {}
        rest = quelle
        if quelle is not None and export.get("ausrichtung"):
            # KI-Form vorab drehen/verschieben (z. B. Front nach −Z); alle Angaben der Spec gelten danach
            melde("KI-Form wird ausgerichtet …", 0.05)
            ausgerichtet = tmp / "ausgerichtet.glb"
            a = export["ausrichtung"]
            blender.zusammenbauen([{"name": "KI_Form", "glb": str(quelle), "art": "ki", "drehung": a["drehung"],
                                    "position": a["versatz"], "ursprung": [0, 0, 0]}], ausgerichtet, oben,
                                  wurzel="KI", optionen={"wurzel": False})
            rest = quelle = ausgerichtet
            hinweise.append(f"KI-Form ausgerichtet: Drehung {a['drehung']}°, Versatz {a['versatz']} m")
        if regeln:
            melde("Teile werden aus der KI-Form gelöst …", 0.1)
            erg_t = blender.teile_trennen(quelle, regeln, tmp / "trennen", oben)
            rest, abgetrennt = trennen_auswerten(erg_t, regeln)
            dateien.update(abgetrennt)
            positionen = trenn_positionen(erg_t, regeln)
            hinweise += [str(h) for h in (erg_t.get("warnungen") or [])]
            hinweise += [str(h) for h in (erg_t.get("hinweise") or [])]
        for t in teile:
            if t["art"] == "ki":
                dateien[t["name"]] = Path(rest)
            elif t["art"] == "anker":
                dateien[t["name"]] = None
            elif t["art"] == "datei":
                dateien[t["name"]] = Path(t["glb"])
        prozedural = [t for t in teile if t["art"] == "prozedural"]
        for i, t in enumerate(prozedural):
            melde(f"Baustein „{t['name']}“ ({t['baustein']}) wird gebaut …", 0.3 + 0.3 * i / max(len(prozedural), 1))
            ziel = tmp / "bausteine" / f"{t['name']}.glb"
            ziel.parent.mkdir(parents=True, exist_ok=True)
            erg_b = blender.baustein(t["baustein"], t["parameter"], ziel, oben=oben)
            p = _pfad_aus(erg_b) if isinstance(erg_b, dict) else None
            dateien[t["name"]] = p if p and p.is_file() else ziel
            hinweise += [f"{t['name']}: {h}" for h in ((erg_b or {}).get("hinweise") or [])] if isinstance(erg_b, dict) else []

        if export.get("max_dreiecke") and hat_ki:
            # Budget für das ganze Modell: alle Teile aus der KI-Form (Rest + abgetrennte) gleichmäßig nachreduzieren,
            # damit sie zusammen mit den Bausteinen ins Budget passen (gleiche Dichte, abgetrennte Teile nicht feiner)
            hinweise += budget_einhalten(teile, dateien, int(export["max_dreiecke"]), tmp, oben, melde,
                                         grenzschutz=export.get("grenzschutz", True),
                                         gewichte=export.get("reduktion_gewichte"))
        katalog = None
        if any(t["material"] for t in teile):
            try:
                from core.dienste import materialien
                katalog = materialien.laden(projekt)
            except Exception:  # noqa: BLE001
                katalog = None
        bau = []
        for t in teile:
            eintrag = {k: t[k] for k in ("name", "art", "drehung", "eltern", "beweglich", "kollision", "umfaerbbar")}
            eintrag["position"] = position_aufloesen(t["position"], positionen, t["name"])
            t["position_ist"] = eintrag["position"]
            eintrag["glb"] = str(dateien[t["name"]]) if dateien[t["name"]] else None
            for k in ("baustein", "anker_art", "rad", "fahrzeug", "ursprung", "extras", "verbinden", "drehung_lokal"):
                if t.get(k) is not None:
                    eintrag[k] = t[k]
            if t["material"]:
                eintrag["material"] = _material(projekt, t["material"], katalog)
            bau.append(eintrag)
        melde("Teile werden zusammengebaut …", 0.65)
        ziel = exportziel(projekt)
        bau_optionen = {k: export[k] for k in ("wurzel", "gelenke", "kollision", "szene_extras") if k in export}
        erg = blender.zusammenbauen(bau, vdir / "modell.glb", oben, wurzel=name_normal(modell) or "Modell", ziel=ziel,
                                    optionen=bau_optionen or None, clips=clips or None)
        melde("Vorschau wird gerendert …", 0.8)
        (vdir / "vorschau").mkdir(exist_ok=True)
        blender.vorschau(vdir / "modell.glb", vdir / "vorschau" / "ansicht", oben=oben)
        info = blender.messen(vdir / "modell.glb", oben)
    except BaseException:
        from core.dienste import versionsschutz
        versionsschutz.nur_unfertige_entfernen(vdir)   # keine halbe Version zurücklassen (nie eine abgelegte)
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    from core.dienste import glb as glb_info
    gi = glb_info.info(vdir / "modell.glb")
    # Maße ohne Kollisionsknoten (glb.info lässt -colonly/-convcolonly weg; blender.messen zählt sie mit – bei
    # Geländer-/Treppen-Kollisionswänden wären Grundriss und Höhe sonst zu groß, BG6: Tank 14,18 statt 13,86 m)
    masse_m = gi.get("masse") or info["masse_m"]
    nach_name = {t["name"]: t for t in teile}
    teile_manifest = []
    for b in erg["teile"]:
        t = nach_name[b["name"]]
        teile_manifest.append({"name": b["name"], "art": t["art"], "dreiecke": b["dreiecke"], "eltern": t["eltern"],
                               "pfad": knotenpfad(t["name"], nach_name),
                               "position": t.get("position_ist"),
                               "beweglich": t["beweglich"], "gelenk": b.get("gelenk"), "material": t["material"],
                               "materialien": b.get("materialien", []), "kollision": t["kollision"],
                               "baustein": t.get("baustein"),
                               **({"drehung_lokal": t["drehung_lokal"]} if t.get("drehung_lokal") else {}),
                               **({"verbunden": t["eltern"]} if t.get("verbinden") else {})})
    # vollständige Spec zum Nachbauen (ohne Clips/Export bleibt es die gewohnte Liste)
    d.json_schreiben(vdir / "teile.json", {"teile": teile, "clips": clips, "export": spec["export"]}
                     if (clips or spec["export"]) else teile)
    lizenz = dict(quell_manifest.get("lizenz") or {"art": "eigen", "hinweise": []})
    manifest = {
        "modell": modell, "version": n, "quelle": "baugruppe", "erstellt": d.jetzt(),
        "quell_version": int(quell_version) if hat_ki else None,
        "eingaben": list(quell_manifest.get("eingaben") or []),
        "parameter": {"oben": oben, "ziel": ziel, **({"export": export} if export else {})},
        "dreiecke": gi["dreiecke"], "surfaces": gi.get("surfaces"), "masse_m": masse_m, "materialien": gi["materialien"],
        "teile": teile_manifest,
        "lizenz": lizenz, "anweisung": quell_manifest.get("anweisung", ""),
        "hinweise": hinweise,
        "dateien": {"modell.glb": _sha256(vdir / "modell.glb"), "teile.json": _sha256(vdir / "teile.json")},
        "status": "abnahme",
    }
    for k in ("materialzuordnung", "massanpassung"):
        if quell_manifest.get(k):
            manifest[k] = quell_manifest[k]
    if erg.get("clips"):
        manifest["clips"] = erg["clips"]
    if export.get("max_surfaces") and gi.get("surfaces") and gi["surfaces"] > export["max_surfaces"]:
        manifest["hinweise"].append(f"{gi['surfaces']} Surfaces, erlaubt sind {export['max_surfaces']}")
    versionen.manifest_schreiben(vdir, manifest)
    melde("Fertig", 1.0)
    return {"version": n, "pfad": str(vdir), "teile": teile_manifest, "dreiecke": gi["dreiecke"],
            "surfaces": gi.get("surfaces"), "masse_m": masse_m, "hinweise": manifest["hinweise"],
            "quell_version": manifest["quell_version"], "clips": erg.get("clips") or []}


def budget_einhalten(teile: list[dict], dateien: dict, budget: int, tmp: Path, oben: str, melde=None,
                     grenzschutz: bool = True, gewichte: list[dict] | None = None) -> list[str]:
    """KI-Rest und abgetrennte Teile mit einem gemeinsamen Faktor reduzieren, so dass alles zusammen höchstens
    `budget` Dreiecke hat (Bausteine bleiben, wie sie sind). Ersetzt die Pfade in `dateien`. Gibt Hinweise zurück."""
    from core.dienste import glb as glb_info_
    from core.motoren import blender
    ki_teile = [t["name"] for t in teile if t["art"] in ("ki", "abgetrennt") and dateien.get(t["name"])]
    fest = sum(glb_info_.info(p)["dreiecke"] for k, p in dateien.items() if p and k not in ki_teile)
    ist = {k: glb_info_.info(dateien[k])["dreiecke"] for k in ki_teile}
    frei = budget - fest
    if frei < 200 * max(len(ki_teile), 1) // 2:
        raise ValueError(f"Budget {budget} reicht nicht: die Bausteine haben schon {fest} Dreiecke")
    summe = sum(ist.values())
    if summe <= frei:
        return []
    faktor = frei / summe * 0.995   # kleiner Puffer: Decimate trifft das Ziel nicht ganz genau
    hinweise = []
    for k in ki_teile:
        ziel = max(40, int(ist[k] * faktor))
        if melde:
            melde(f"„{k}“ wird auf {ziel} Dreiecke reduziert …", 0.6)
        red = tmp / f"budget_{k}.glb"
        if gewichte:   # Bereichsgewichte (kleiner = weniger reduzieren); ältere Aufrufer ohne den Parameter bleiben gleich
            blender.reduzieren(dateien[k], red, ziel, oben, grenzschutz=grenzschutz, gewichte=gewichte)
        else:
            blender.reduzieren(dateien[k], red, ziel, oben, grenzschutz=grenzschutz)
        dateien[k] = red
        hinweise.append(f"{k}: {ist[k]} → {glb_info_.info(red)['dreiecke']} Dreiecke")
    return [f"Budget {budget} (Bausteine {fest}): KI-Teile mit Faktor {faktor:.2f} reduziert – " + ", ".join(hinweise)]


def knotenpfad(name: str, nach_name: dict) -> str:
    """Pfad eines Teils über die Eltern-Kette („Axle_F/Steer_FL/Wheel_FL“); Gelenk-Hilfsknoten zählen nicht mit."""
    kette, x = [], name
    while x and x not in kette:
        kette.append(x)
        x = (nach_name.get(x) or {}).get("eltern")
    return "/".join(reversed(kette))


# ----------------------------------------------------------------------------
# Fahrzeuge: KI-Räder durch prozedurale Räder ersetzen
# ----------------------------------------------------------------------------
RAD_NAMEN_4 = (("F", "L"), ("F", "R"), ("R", "L"), ("R", "R"))   # Wheel_FL, Wheel_FR, Wheel_RL, Wheel_RR
_ACHSEN = {"x": 0, "y": 1, "z": 2}


def _gruppen_1d(werte, luecke: float) -> list[tuple[float, float]]:
    """Sortierte Werte in Gruppen trennen, wo der Abstand > luecke ist: [(min, max), …]."""
    import numpy as np
    w = np.sort(np.asarray(werte, dtype=float))
    if not len(w):
        return []
    grenzen = np.where(np.diff(w) > luecke)[0]
    anf = np.concatenate([[0], grenzen + 1])
    end = np.concatenate([grenzen, [len(w) - 1]])
    return [(float(w[a]), float(w[e])) for a, e in zip(anf, end)]


def _radius_aus_huelle(dl, h, r_start: float) -> tuple[float | None, int]:
    """Radius aus der unteren Hülle eines Rads in der Seitenansicht: je Punkt (Abstand dl zur Radmitte, Höhe h über
    dem tiefsten Punkt) ist R = (dl² + h²) / 2h. Mehrfach nachgeschärft auf den Bereich 0,25 R … 0,8 R."""
    import numpy as np
    r = r_start
    n = 0
    for _ in range(4):
        m = (np.abs(dl) > 0.25 * r) & (np.abs(dl) < 0.8 * r) & (h > 0.005)
        n = int(m.sum())
        if n < 4:
            return None, n
        r_neu = float(np.median((dl[m] ** 2 + h[m] ** 2) / (2 * h[m])))
        if abs(r_neu - r) < 0.002:
            r = r_neu
            break
        r = r_neu
    return r, n


def _untere_huelle(L, Y, mitte: float, breite: float, schritt: float):
    """Tiefster Punkt je Streifen entlang der Längsachse (nur Punkte nahe `mitte`): (dl, h_rel)."""
    import numpy as np
    m = np.abs(L - mitte) < breite
    if not m.any():
        return np.zeros(0), np.zeros(0)
    l, y = L[m], Y[m]
    k = np.floor((l - (mitte - breite)) / schritt).astype(int)
    dl, hy = [], []
    for i in np.unique(k):
        s = k == i
        j = np.argmin(y[s])
        dl.append(l[s][j] - mitte)
        hy.append(y[s][j])
    return np.asarray(dl), np.asarray(hy)


def fahrzeug_raeder_vorschlag(glb, vorgaben: dict | None = None, oben: str = "+Y") -> dict:
    """Schätzt bei einem KI-Fahrzeug Lage und Größe der Räder und liefert eine Teile-Spec, die die KI-Räder entfernt
    (Trennregel zylinderschale je Rad) und prozedurale Räder (Baustein „rad“) mit Gelenk (drehen) an ihre Stelle setzt.

    Verfahren (Dateiachsen, Meter): Boden = tiefster Punkt; Längsachse = längere waagrechte Achse; Aufstandsflächen =
    Punkte knapp über dem Boden, entlang der Längsachse in Gruppen (die zwei äußeren = Achsen, dazwischen z. B. ein
    Ständer); quer dazu je Achse eine Gruppe (Zweirad) oder zwei (links/rechts). Radius aus der unteren Hülle in der
    Seitenansicht. Alle Räder stehen in Fahrstellung auf dem Boden (Nabe = Boden + Radius).

    vorgaben (alle optional): raeder 2|4, laengsachse x|z, vorne "+x|-x|+z|-z", radstand, spur, durchmesser, breite,
    gleiche_raeder (Standard true: alle Räder bekommen den Median-Durchmesser), profil, speichen, felge_d,
    rumpf_name ("Karosserie"), rumpf_kollision ("einfach"), ersetzen (Standard true: KI-Räder herausschneiden),
    rand (Zuschlag der Schnittzone, Standard 0,05 = +5 % Radius, +20 % Breite).
    Rückgabe: {teile (Spec für baugruppe_bauen), raeder [{name, mitte, durchmesser, breite, …}], achsen, hinweise}."""
    import numpy as np
    from core.dienste import glb_geometrie
    vg = dict(vorgaben or {})
    T, _ = glb_geometrie.dreiecke_mit_farben(glb)
    V = T.reshape(-1, 3).astype(float)
    hoch = 1 if oben == "+Y" else 2
    waag = [i for i in range(3) if i != hoch]
    mn, mx = V.min(0), V.max(0)
    ausd = mx - mn
    hinweise: list[str] = []
    # --- Achsen
    la = vg.get("laengsachse")
    if la:
        if la not in ("x", "z") or _ACHSEN[la] == hoch:
            raise ValueError("laengsachse: x oder z (waagrecht)")
        li = _ACHSEN[la]
    else:
        li = waag[0] if ausd[waag[0]] >= ausd[waag[1]] else waag[1]
    qi = [i for i in waag if i != li][0]
    achsname = "xyz"
    if oben == "+Y" and achsname[li] == "x":
        hinweise.append("Längsachse ist X; der Fahrzeug-Vertrag sagt vorne = −Z. Für das Spiel das Modell um 90° "
                        "drehen (oder die Drehung im Spiel setzen).")
    L, Q, Y = V[:, li], V[:, qi], V[:, hoch]
    y0 = float(mn[hoch])
    H, LG, QB = float(ausd[hoch]), float(ausd[li]), float(ausd[qi])
    vorne = vg.get("vorne")
    if vorne:
        if vorne not in ("+x", "-x", "+z", "-z") or vorne[1] != achsname[li]:
            raise ValueError(f"vorne: „+{achsname[li]}“ oder „-{achsname[li]}“ (entlang der Längsachse)")
        vorzeichen = 1.0 if vorne[0] == "+" else -1.0
    else:
        vorzeichen = -1.0
        hinweise.append(f"Vorne nicht vorgegeben: angenommen −{achsname[li].upper()} (bitte prüfen, sonst vorne = …).")
    # --- Aufstand: Punkte knapp über dem Boden, Gruppen entlang der Längsachse
    band = max(0.02, 0.06 * H)
    m_auf = Y < y0 + band
    gruppen = _gruppen_1d(L[m_auf], max(0.05, 0.08 * LG))
    if len(gruppen) < 2 and not vg.get("radstand"):
        raise RuntimeError("Weniger als zwei Aufstandsbereiche gefunden – bitte radstand (und durchmesser) vorgeben.")
    if len(gruppen) > 2:
        innen = [f"{(a + b) / 2:+.2f}" for a, b in gruppen[1:-1]]
        hinweise.append(f"Weitere Bodenberührungen bei {achsname[li]} = {', '.join(innen)} m (Ständer, Schürze …) – "
                        "nicht als Rad gewertet.")
    achs_l = []
    for a, b in ([gruppen[0], gruppen[-1]] if len(gruppen) >= 2 else []):
        s = m_auf & (L >= a) & (L <= b)
        tief = Y[s].min()
        s2 = s & (Y < tief + 0.01)
        achs_l.append({"l": float((L[s2].min() + L[s2].max()) / 2), "boden": float(tief - y0), "sel": s})
    if vg.get("radstand"):
        mitte_l = float(np.mean([x["l"] for x in achs_l])) if len(achs_l) == 2 else float((mn[li] + mx[li]) / 2)
        rs = float(vg["radstand"])
        achs_l = [{"l": mitte_l - rs / 2, "boden": 0.0, "sel": None}, {"l": mitte_l + rs / 2, "boden": 0.0, "sel": None}]
    # --- Räder je Achse (quer): Zweirad oder links/rechts
    n_soll = vg.get("raeder")
    if n_soll not in (None, 2, 4):
        raise ValueError("raeder: 2 oder 4")
    raeder = []
    for ai, ax in enumerate(achs_l):
        s = ax["sel"] if ax["sel"] is not None else (np.abs(L - ax["l"]) < 0.1 * LG) & m_auf
        quer = _gruppen_1d(Q[s], max(0.05, 0.12 * QB)) if s.any() else []
        if n_soll == 2 or (n_soll is None and len(quer) <= 1):
            q_lagen = [((min(a for a, _ in quer) + max(b for _, b in quer)) / 2 if quer else float((mn[qi] + mx[qi]) / 2),
                        (max(b for _, b in quer) - min(a for a, _ in quer)) if quer else None, None)]
        else:
            if len(quer) >= 2:
                links, rechts = quer[0], quer[-1]
                q_lagen = [((links[0] + links[1]) / 2, links[1] - links[0], "L"), ((rechts[0] + rechts[1]) / 2, rechts[1] - rechts[0], "R")]
            else:
                mq = float((mn[qi] + mx[qi]) / 2)
                halb = float(vg.get("spur", 0.8 * QB)) / 2
                q_lagen = [(mq - halb, None, "L"), (mq + halb, None, "R")]
        if vg.get("spur") and len(q_lagen) == 2:
            mq = (q_lagen[0][0] + q_lagen[1][0]) / 2
            sp = float(vg["spur"]) / 2
            q_lagen = [(mq - sp, q_lagen[0][1], "L"), (mq + sp, q_lagen[1][1], "R")]
        for qm, qb, seite in q_lagen:
            raeder.append({"achse_i": ai, "l": ax["l"], "q": float(qm), "kontakt_breite": qb, "seite": seite,
                           "boden": ax["boden"]})
    # --- Radius aus der unteren Hülle (nur Punkte im Querstreifen des Rads)
    for r in raeder:
        qb = r["kontakt_breite"] or 0.2 * QB
        streifen = np.abs(Q - r["q"]) < max(0.6 * qb, 0.03)
        dl, hy = _untere_huelle(L[streifen], Y[streifen], r["l"], 0.35 * LG, max(0.005, 0.01 * LG))
        if len(dl):
            r_fit, n = _radius_aus_huelle(dl, hy - hy.min(), 0.25 * H)
        else:
            r_fit, n = None, 0
        r["radius_gemessen"] = r_fit
        # Breite: Ausdehnung quer der Punkte im unteren Radviertel nahe der Radmitte
        rr = r_fit or 0.25 * H
        s = (np.abs(L - r["l"]) < 0.35 * rr) & (Y < y0 + r["boden"] + 0.35 * rr) & (np.abs(Q - r["q"]) < max(qb, 0.05))
        r["breite_gemessen"] = float(Q[s].max() - Q[s].min()) if s.sum() > 3 else None
    gemessen = [r["radius_gemessen"] for r in raeder if r["radius_gemessen"]]
    if vg.get("durchmesser"):
        R_alle = [float(vg["durchmesser"]) / 2] * len(raeder)
    elif not gemessen:
        raise RuntimeError("Radgröße nicht messbar – bitte durchmesser vorgeben.")
    elif vg.get("gleiche_raeder", True):
        streu = (max(gemessen) - min(gemessen)) / max(gemessen)
        if streu > 0.15:
            hinweise.append(f"Gemessene Raddurchmesser streuen um {streu * 100:.0f} % "
                            f"({', '.join(f'{2 * x:.2f}' for x in gemessen)} m) – Median genommen; ggf. durchmesser vorgeben.")
        R_alle = [float(np.median(gemessen))] * len(raeder)
    else:
        med = float(np.median(gemessen))
        R_alle = [r["radius_gemessen"] or med for r in raeder]
    # --- Namen, Lage, Spec
    zweirad = all(r["seite"] is None for r in raeder)
    vorne_l = max(raeder, key=lambda r: vorzeichen * r["l"])["l"]
    rand = float(vg.get("rand", 0.05))
    teile = [{"name": vg.get("rumpf_name") or "Karosserie", "art": "ki",
              "kollision": vg.get("rumpf_kollision", "einfach")}]
    aus = []
    # rechts = vorne × oben (bei vorne −Z, Y oben: rechts = +X)
    v_dir = [0.0, 0.0, 0.0]
    v_dir[li] = vorzeichen
    o_dir = [0.0, 0.0, 0.0]
    o_dir[hoch] = 1.0
    rechts = np.cross(v_dir, o_dir)
    rechts_ist_plus = rechts[qi] > 0
    for r, R in zip(raeder, R_alle):
        vorn = abs(r["l"] - vorne_l) < 1e-6
        if zweirad:
            name = "Wheel_F" if vorn else "Wheel_R"
            seite_rad = "rechts"
        else:
            ist_rechts = (r["seite"] == "R") == rechts_ist_plus
            name = f"Wheel_{'F' if vorn else 'R'}{'R' if ist_rechts else 'L'}"
            seite_rad = "rechts" if ist_rechts else "links"
        b = float(vg["breite"]) if vg.get("breite") else (r["breite_gemessen"] or 0.3 * R)
        b = max(0.03, min(b, 1.2 * R))
        mitte = [0.0, 0.0, 0.0]
        mitte[li], mitte[qi], mitte[hoch] = r["l"], r["q"], y0 + R
        mitte = [round(v, 4) for v in mitte]
        achse = [1.0 if i == qi else 0.0 for i in range(3)]   # Drehachse quer (Vorzeichen egal: drehen ist endlos)
        # lokale Radachse X auf die Querachse drehen (Euler XYZ, Grad, Dateiachsen)
        drehung = [0.0, 0.0, 0.0] if qi == 0 else ([0.0, -90.0, 0.0] if oben == "+Y" else [0.0, 0.0, 90.0])
        if r["boden"] > 0.01 and r["radius_gemessen"]:
            hinweise.append(f"{name}: das KI-Rad schwebt {r['boden'] * 100:.1f} cm über dem Boden – das neue Rad steht auf.")
        if r["radius_gemessen"] and abs(r["radius_gemessen"] - R) / R > 0.1:
            hinweise.append(f"{name}: gemessen Ø {2 * r['radius_gemessen']:.2f} m, gesetzt Ø {2 * R:.2f} m.")
        par = {"durchmesser": round(2 * R, 4), "breite": round(b, 4), "seite": seite_rad}
        for k in ("profil", "speichen", "felge_d", "segmente"):
            if vg.get(k) is not None:
                par[k] = vg[k]
        teil = {"name": name, "art": "prozedural", "baustein": "rad", "parameter": par,
                "position": mitte, "drehung": drehung,
                "beweglich": {"art": "drehen", "achse": achse, "punkt": mitte},
                "rad": {"durchmesser": round(2 * R, 4), "breite": round(b, 4), "nabe": mitte,
                        "achse": achsname[qi], "lenkbar": bool(vorn)}}
        if vg.get("ersetzen", True):
            teil["ersetzt"] = {"name": f"KI_{name}", "art": "zylinderschale", "achse": achsname[qi], "mitte": mitte,
                               "radius_aussen": round(R * (1 + rand), 4),
                               "hoehe": [round(r["q"] - b / 2 * (1 + 4 * rand), 4), round(r["q"] + b / 2 * (1 + 4 * rand), 4)]}
        teile.append(teil)
        aus.append({"name": name, "mitte": mitte, "durchmesser": round(2 * R, 4), "breite": round(b, 4),
                    "durchmesser_gemessen": round(2 * r["radius_gemessen"], 4) if r["radius_gemessen"] else None,
                    "breite_gemessen": round(r["breite_gemessen"], 4) if r["breite_gemessen"] else None,
                    "schwebt_m": round(r["boden"], 4), "seite": seite_rad})
    ls = sorted({r["l"] for r in raeder})
    achsen_info = {"laengsachse": achsname[li], "querachse": achsname[qi], "vorne": f"{'+' if vorzeichen > 0 else '-'}{achsname[li]}",
                   "boden": round(y0, 4), "radstand": round(ls[-1] - ls[0], 4) if len(ls) > 1 else None,
                   "zweirad": zweirad, "masse_m": [round(float(v), 4) for v in ausd]}
    if not zweirad:
        qs = sorted({round(r["q"], 4) for r in raeder})
        achsen_info["spur"] = round(qs[-1] - qs[0], 4) if len(qs) > 1 else None
    return {"teile": teile, "raeder": aus, "achsen": achsen_info, "hinweise": hinweise}


# ----------------------------------------------------------------------------
# Prüfen (für die Prüfliste)
# ----------------------------------------------------------------------------
def teile_pruefen(glb_pfad, teile_manifest: list[dict]) -> dict:
    """Prüft eine Baugruppen-GLB gegen die Teileliste: alle Teile als Knoten vorhanden, Namen eindeutig,
    bewegliche Teile hängen unter einem Gelenk-Knoten (extras.knetomati.gelenk_fuer). {ok, text, fehler}"""
    from core.dienste import glb
    j = glb._json_chunk(Path(glb_pfad))
    nodes = j.get("nodes", [])
    eltern_von = {c: i for i, nd in enumerate(nodes) for c in nd.get("children", [])}
    teil_knoten: dict[str, list[int]] = {}
    for i, nd in enumerate(nodes):
        kn = (nd.get("extras") or {}).get("knetomati") or {}
        if kn.get("teil"):
            teil_knoten.setdefault(kn["teil"], []).append(i)
    namen = [nd.get("name", "") for nd in nodes]
    fehler = []
    doppelt = sorted({n for n in namen if n and namen.count(n) > 1} | {k for k, v in teil_knoten.items() if len(v) > 1})
    if doppelt:
        fehler.append("Namen doppelt: " + ", ".join(doppelt))
    fehlt = [t["name"] for t in teile_manifest if t["name"] not in teil_knoten and not t.get("verbunden")]
    if fehlt:
        fehler.append("fehlen: " + ", ".join(fehlt))
    ohne_gelenk = []
    for t in teile_manifest:
        if not t.get("beweglich") or t["name"] not in teil_knoten:
            continue
        i = teil_knoten[t["name"]][0]
        eigen = ((nodes[i].get("extras") or {}).get("knetomati") or {}).get("beweglich") or {}
        if eigen.get("gelenk") == t["name"]:   # Drehpunkt im Teilknoten selbst (Export „gelenke: im_teil“)
            continue
        e = eltern_von.get(i)
        kn = ((nodes[e].get("extras") or {}).get("knetomati") or {}) if e is not None else {}
        if kn.get("gelenk_fuer") != t["name"]:
            ohne_gelenk.append(t["name"])
    if ohne_gelenk:
        fehler.append("ohne Drehpunkt: " + ", ".join(ohne_gelenk))
    beweglich = sum(1 for t in teile_manifest if t.get("beweglich"))
    if fehler:
        return {"ok": False, "text": "; ".join(fehler), "fehler": fehler}
    return {"ok": True, "fehler": [],
            "text": f"alle {len(teile_manifest)} Teile vorhanden, Namen eindeutig"
                    + (f", {beweglich} bewegliche mit Drehpunkt" if beweglich else "")}
