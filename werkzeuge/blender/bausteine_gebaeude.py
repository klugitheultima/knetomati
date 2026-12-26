"""Gebäude-Baukasten: Wände mit Öffnungen, Fenster, Türen, Tore, Dach, Innenraum und die Grundriss-Beilage aus EINEM Plan.

Reiner Rechenteil (numpy, json, struct), braucht kein bpy; läuft mit dem App-Python und in Blender. Die GLB schreibt das
Modul selbst (wie ``bausteine_baum.py``), damit Tests und die Grundriss-Prüfung ohne Blender laufen.

Aufruf:  python bausteine_gebaeude.py <plan.json> <ausgabeordner>
         (schreibt modell.glb, modell_lod1.glb, beilagen/grundriss.json und gebaeude_info.json)
Aus Python:  liefern(plan, ordner)  oder  bauen(plan, lod=0) -> Bau (Knoten mit Netzen)  und  grundriss(plan)

Plan (Meter, Grad; Dateiachsen: X quer, Y oben, Front −Z; Grundriss-Punkte sind [x, z]; Ursprung Bodenmitte):
- ``waende``: [{von, nach, dicke, name?, oberflaeche, innen, sockel?, freigelegt?, innenwand?}]. Außenwände bilden einen
  geschlossenen Zug (Ecken werden auf Gehrung geschnitten), Innenwände (``innenwand: true``) stehen frei darin.
  ``oberflaeche``: putz | ziegel | klinker | bretter | wellblech; ``innen``: Oberfläche der Innenseite (Standard putz).
  ``sockel``: {hoehe, oberflaeche, vor} (Bretter auf Ziegelsockel: oberflaeche bretter + sockel ziegel).
  ``freigelegt``: Stellen mit abgeplatztem Putz und Ziegel darunter: "auto" (nach Gründen: Spritzwasserzone, unter
  Fensterbänken, an Türlaibungen), eine Zahl (so viele, nach Gründen) oder [{abstand, hoehe, breite, hoehe_feld}].
- ``oeffnungen``: [{art, wand (Index oder Name), abstand (Mitte ab ``von``), breite, hoehe, bruestung, …}].
  art: fenster | tuer | tor | rolltor | schaufenster | durchgang. ``breite``/``hoehe`` sind lichte Maße
  (bei Fenstern die Maueröffnung). Fenster: ``sprossen`` [senkrecht, waagerecht], ``glas`` heil | gesprungen | fehlt,
  ``laeden`` offen | zu | versetzt | einer | keine, ``fasche`` (Faschen/Sturz), ``fensterbank``. Türen/Tore:
  ``fluegel`` 1 | 2, ``offen`` (Grad, nach innen), ``anschlag`` links | rechts. Rolltor: ``offen`` 0..1.
  Schaufenster: ``auslage`` (Tiefe der leeren Auslage). ``markise``: {tiefe, neigung, durchhang, volant}.
- ``dach``: {form: sattel | pult | flach, first: "z" | "x" (Firstrichtung), traufe (Unterkante an der Außenwand),
  hoehe (Oberkante First bzw. hohe Kante), schief (Grad, Pultdach längs geneigt), ueberstand_traufe,
  ueberstand_ortgang, dicke, deckung: blech | wellblech | pappe | ziegel, rinne, fallrohre, rost (Anteil
  rostiger Bleche)}. Knoten ``Roof``, unten geschlossen (Untersicht), Ortgang, Firstblech, Dachrinne.
- ``decke`` (lichte Raumhöhe, geschlossene Decke; None = Dachunterseite), ``boden`` (Material), ``abnutzung``
  neu | gebraucht | alt, ``seed``, ``materialien`` {Platz: neuer Name}, ``eingang`` (Index der Tür für ``Entry``).
- ``scheiben``: klar (Standard) | dunkel. klar = durchsichtige Scheiben: je Fenster ein Knoten ``Window_<nn>``
  (Rahmen, Sprossen) mit Kind ``Glass`` (EINE dünne Scheibenfläche je Feld, Platz ``Glass``: alphaMode BLEND,
  doubleSided, Alpha in der Mitte ≈ 0,27, Schmutz über COLOR_0 vorwiegend am Rand). Die Scheibe ist getrennt
  schaltbar, der Rahmen bleibt stehen. ``gesprungen`` = durchsichtig mit hellen Sprunglinien. dunkel = alte Form
  (GlassDark, zwei Flächen, alles in ``Body``). ``glas_bruch``: true = zusätzlich ``Window_<nn>/Glass_Broken``
  (Randreste, versteckt über KHR_node_visibility visible=false) – Sicht und Beschuss regelt das Spiel.
- ``innenwaende``: [{x: Wert} | {z: Wert} | {von, nach}, dicke?, name?, oberflaeche?, innen?] – Innenwände ohne eigene
  Wandliste: {x: 0.5} ist eine Wand quer über den lichten Umriss bei x = 0,5 (Achse), {z: …} entsprechend. Türöffnungen
  darin wie bei Außenwänden über ``oeffnungen`` (wand = Name, Standard ``Innen_<n>``; art tuer | durchgang).
  Ohne ``raeume`` teilt der Baukasten den lichten Umriss an durchgehenden Innenwänden selbst in Räume.
  Richtwert (mit der Spiel-Seite abgestimmt): ab etwa 60 m² begehbarer Fläche je Geschoss oder bei getrennten
  Funktionen (z. B. Laden und Lager) Innenwände mit Türöffnungen vorsehen; darunter darf ein Haus ein Raum bleiben
  (ohne Innenwand meldet ``bauen`` über 60 m² einen Hinweis).
- Gewachsenes Dach und Klappläden (Ergänzung, Einzelheiten in ``bausteine_gebaeude_dach.py``): ``dach.organisch``
  (Durchhang und Unruhe), ``dach.sparren`` (offene Traufe mit Sparren- und Pfettenköpfen), ``dach.firstziegel``,
  ``dach.schornstein`` {x, z, breite, tiefe, ueber_first}, ``dach.lose_ziegel``, ``dach.flicken``, ``dach.textur``
  (Ziegeltextur ``<name>_Dach``, nur Deckung ziegel); ``laeden_gelenk`` (Läden als Knoten ``Window_<nn>/Laden_L|_R``
  mit Scharnier, Stellungen zu/halb/offen; Fenster-Schlüssel ``laeden`` zusätzlich halb | gemischt, ``laeden_offen``),
  ``holz_textur`` (``<name>_Holz`` für Läden, Türblätter und Dachhölzer), ``kanten_fase`` (gebrochene Hausecken),
  Öffnungs-Schlüssel ``schwelle`` (Schwellenstein vor einer Tür, bündig).
- ``einrichtung``: [{art: ofen, wand (Name/Index), abstand (Mitte ab ``von``), breite?}] – schlichter Küchenherd an
  der Innenseite einer Wand, Ofenrohr hoch und in die Wand (Steel/SteelDark, im Body, ~150 Dreiecke, nur LOD0).

Knoten: ``Body`` (Wände, Boden, Decke, Fensterbänke, Läden, Zargen, Sockel, Fallrohre) mit Kindern
``Window_<nn>`` (Rahmen) / ``Window_<nn>/Glass`` (Scheibe, bei ``scheiben: klar``), ``Tuer_<n>`` /
``Tor_<n>`` (Türblätter als eigene Knoten mit Drehpunkt am Scharnier und ``extras.knetomati.beweglich``),
``Rolltor_<n>`` (Panzer, Schiene), ``Roof`` und ``Entry`` (Marker an der Schwelle der Eingangstür).
LOD1 entsteht aus demselben Plan: ohne Laibungen, Sprossen, Faschen und Dachprofil, Fenster als dunkle Fläche;
Türöffnungen, Drehpunkte, Bodenlage und Knoten bleiben gleich.

Abnutzung ausschließlich über ``verschmutzung.py`` und ``abnutzung.py`` (gekapselt in ``_patina``).
"""
from __future__ import annotations

import copy
import json
import math
import os
import struct
import sys

import numpy as np

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path:
    sys.path.insert(0, HIER)

# ----------------------------------------------------------------------------------------------------------------------
# Materialplätze (gemeinsame Plätze + Katalogplätze), Farbe sRGB, Metall, Rauheit
# ----------------------------------------------------------------------------------------------------------------------
MATERIALIEN = {
    "Plaster": ("#b8ab94", 0.0, 0.95),
    "Brick": ("#8c4a35", 0.0, 0.9),
    "Stone": ("#8d8a83", 0.0, 0.9),
    "Concrete": ("#9b9a96", 0.0, 0.9),
    "Wood": ("#6e543b", 0.0, 0.85),
    "Steel": ("#8a9099", 0.75, 0.45),
    "SteelDark": ("#3b3e43", 0.7, 0.55),
    "Rust": ("#7a4127", 0.3, 0.85),
    "GlassDark": ("#1b2328", 0.1, 0.08),
    "Glass": ("#a9bec4", 0.1, 0.05),   # leicht kühl getönt; Alpha über DURCHSICHTIG × COLOR_0
    "Fabric": ("#7d6a4a", 0.0, 0.95),
    "Rubber": ("#2a2a2a", 0.0, 0.9),
    "RoofTile": ("#8a3f2c", 0.0, 0.85),
}

# Oberflächen: Platz, Tönung (Vertexfarbe, wirkt multiplikativ), Haut (Verkleidung vor dem Mauerkern)
OBERFLAECHEN = {
    "putz": {"material": "Plaster", "ton": (1.0, 1.0, 1.0), "haut": 0.0},
    "ziegel": {"material": "Brick", "ton": (1.0, 1.0, 1.0), "haut": 0.0},
    "klinker": {"material": "Brick", "ton": (0.52, 0.42, 0.40), "haut": 0.0},
    "bretter": {"material": "Wood", "ton": (1.0, 1.0, 1.0), "haut": 0.025},
    "wellblech": {"material": "Steel", "ton": (1.0, 1.0, 1.0), "haut": 0.03},
    "beton": {"material": "Concrete", "ton": (1.0, 1.0, 1.0), "haut": 0.0},
    "stein": {"material": "Stone", "ton": (1.0, 1.0, 1.0), "haut": 0.0},
}
DECKUNGEN = {"blech": "Steel", "wellblech": "Steel", "pappe": "Rubber", "ziegel": "RoofTile"}
ARTEN = ("fenster", "tuer", "tor", "rolltor", "schaufenster", "durchgang")
GRUNDRISS_ART = {"fenster": "fenster", "schaufenster": "fenster", "tuer": "tuer", "tor": "tor", "rolltor": "tor",
                 "durchgang": "durchgang"}
EGO_DURCHGANG = (1.4, 2.2)
INNENWAND_AB_M2 = 60.0            # Richtwert: ab dieser begehbaren Fläche je Geschoss Innenwände vorsehen
# Durchsichtige Plätze: Alpha-Faktor des Materials (alphaMode BLEND, doubleSided). Die Scheibe trägt dazu COLOR_0 mit
# Alpha: Mitte GLAS_ALPHA["klar"] (× Faktor ≈ 0,27), Rand bis GLAS_ALPHA["rand_unten"] (Schmutz sammelt sich unten).
DURCHSICHTIG = {"Glass": 0.65}
GLAS_ALPHA = {"klar": 0.42, "rand_oben": 0.72, "rand_unten": 0.95, "sprung": 1.0}
GLAS_RAND = 0.08                  # Breite des Schmutzrands je Scheibenfeld (m)
GLAS_SCHMUTZ = (0.5, 0.45, 0.36)  # Farbe des Randschmutzes (COLOR_0, wirkt multiplikativ)

STANDARD_PLAN = {
    "name": "Gebaeude",
    "waende": None,                 # None = rechteckiger Grundriss aus breite/tiefe
    "breite": 6.0,                  # Außenmaß der Wände in X (nur ohne ``waende``)
    "tiefe": 5.0,                   # Außenmaß in Z
    "dicke": 0.3,
    "oberflaeche": "putz",
    "innen": "putz",
    "sockel": {"hoehe": 0.35, "oberflaeche": "beton", "vor": 0.02},
    "freigelegt": None,
    "oeffnungen": [],
    "dach": {"form": "sattel"},
    "wand_hoehe": 3.2,              # ohne Dach: Höhe der Wände
    "decke": 2.8,                   # lichte Raumhöhe (geschlossene Decke), None = keine Decke
    "boden": "Wood",
    "boden_y": 0.0,
    "raeume": None,                 # None = Raum_1 aus dem lichten Umriss
    "eingang": None,                # Index in ``oeffnungen`` der Eingangstür (None = erste Tür)
    "abnutzung": "alt",
    "seed": 1,
    "materialien": {},
    "schalter": True,               # Lichtschalter neben der Eingangstür (Augenhöhe-Detail)
    "fassade": None,                # Putz-Textur (fassade.py): None | True | {groesse, material, innen, decke, …}
    "scheiben": "klar",             # klar (durchsichtig, Window_<nn>/Glass) | dunkel (GlassDark wie früher)
    "glas_bruch": False,            # Window_<nn>/Glass_Broken (Randreste, versteckt) zusätzlich anlegen
    "innenwaende": [],              # [{x|z|von+nach, dicke?, name?}] Innenwände ohne eigene Wandliste
    "einrichtung": [],              # [{art: ofen, wand, abstand, breite?}] schlichte feste Einrichtung (Body)
    "laeden_gelenk": False,         # Fensterläden als Knoten Window_<nn>/Laden_L|_R mit Scharnier (nur scheiben klar)
    "kanten_fase": 0.0,             # Außenecken der Wände gebrochen (Fase in m, 0 = scharf)
    "holz_textur": None,            # eigene Holztextur für Läden, Türblätter und Dachhölzer: None | True | {groesse,
                                    # material, farbe} (Platz <name>_Holz, Faktor 1, Alterung im Bild)
}
STANDARD_FASSADE = {"groesse": 1024, "material": None, "innen": True, "decke": True, "boden": True,
                    "dichte_innen": 0.45,
                    "dichte_feld": 2.0, "feld_skala": 1.6, "rand_px": 8, "flach": 0}
STANDARD_DACH = {
    "form": "sattel", "first": "z", "traufe": None, "hoehe": None, "neigung": 30.0, "schief": 0.0, "hoch": "+z",
    "ueberstand_traufe": 0.3, "ueberstand_ortgang": 0.2, "dicke": 0.16, "deckung": "blech", "rinne": True,
    "fallrohre": "auto", "rost": None, "firstblech": True, "ortgang": True,
    "raster": 0.6, "bahn_teilung": 0,     # Teilung der Deckung (Gefälle in m, Zusatzpunkte je Blechbahn) für Rost
    # Ergänzung gewachsenes Dach (bausteine_gebaeude_dach.py), alles aus = wie bisher
    "organisch": None, "sparren": None, "firstziegel": False, "schornstein": None, "lose_ziegel": 0, "flicken": 0,
    "textur": None,
}
STANDARD_OEFFNUNG = {
    "fenster": {"breite": 1.0, "hoehe": 1.2, "bruestung": 1.0, "sprossen": [1, 1], "glas": "heil", "laeden": "keine",
                "fasche": True, "fensterbank": True, "rahmen": "Wood"},
    "schaufenster": {"breite": 2.4, "hoehe": 1.9, "bruestung": 0.45, "sprossen": [1, 0], "glas": "heil",
                     "laeden": "keine", "fasche": False, "fensterbank": True, "rahmen": "SteelDark", "auslage": 0.6},
    "tuer": {"breite": 1.4, "hoehe": 2.2, "bruestung": 0.0, "fluegel": 2, "offen": 0.0, "anschlag": "links",
             "fasche": False, "zarge": "Wood", "blatt": "Wood"},
    "tor": {"breite": 2.6, "hoehe": 2.6, "bruestung": 0.0, "fluegel": 2, "offen": 0.0, "anschlag": "links",
            "fasche": False, "zarge": "Wood", "blatt": "Wood"},
    "rolltor": {"breite": 2.6, "hoehe": 2.35, "bruestung": 0.0, "offen": 0.0, "fasche": False},
    "durchgang": {"breite": 1.4, "hoehe": 2.2, "bruestung": 0.0, "fasche": False},
}
OEFFNUNG_SCHLUESSEL = {"art", "wand", "abstand", "breite", "hoehe", "bruestung", "sprossen", "glas", "laeden",
                       "fasche", "fensterbank", "rahmen", "fluegel", "offen", "anschlag", "zarge", "blatt", "auslage",
                       "markise", "name", "laeden_winkel", "schwelle", "laeden_offen"}
WAND_SCHLUESSEL = {"von", "nach", "dicke", "name", "oberflaeche", "innen", "sockel", "freigelegt", "innenwand"}


# ----------------------------------------------------------------------------------------------------------------------
# Plan prüfen und ergänzen
# ----------------------------------------------------------------------------------------------------------------------
def plan_vollstaendig(plan: dict | None) -> dict:
    """Plan mit Standardwerten; unbekannte Schlüssel führen zu ValueError (wie bei den anderen Bausteinen)."""
    plan = copy.deepcopy(plan or {})
    if plan.get("_voll"):                 # schon vervollständigt (liefern → bauen)
        return plan
    unbekannt = set(plan) - set(STANDARD_PLAN)
    if unbekannt:
        raise ValueError(f"unbekannter Parameter: {', '.join(sorted(unbekannt))}")
    p = copy.deepcopy(STANDARD_PLAN)
    p.update(plan)
    if p["abnutzung"] not in ("neu", "gebraucht", "alt") and not isinstance(p["abnutzung"], (int, float)):
        raise ValueError(f"abnutzung muss neu|gebraucht|alt oder 0..1 sein (ist {p['abnutzung']!r})")
    if p["waende"] is None:
        bx, bz, d = p["breite"] / 2 - p["dicke"] / 2, p["tiefe"] / 2 - p["dicke"] / 2, p["dicke"]
        ecken = [(-bx, -bz), (bx, -bz), (bx, bz), (-bx, bz)]
        namen = ["vorn", "rechts", "hinten", "links"]
        p["waende"] = [{"von": list(ecken[i]), "nach": list(ecken[(i + 1) % 4]), "dicke": d, "name": namen[i]}
                       for i in range(4)]
    if p["scheiben"] not in ("klar", "dunkel"):
        raise ValueError(f"scheiben muss klar|dunkel sein (ist {p['scheiben']!r})")
    if p["laeden_gelenk"] and p["scheiben"] != "klar":
        raise ValueError("laeden_gelenk braucht scheiben: klar (Läden hängen am Knoten Window_<nn>)")
    if p["innenwaende"]:
        p["waende"] = list(p["waende"]) + _innenwaende_aus_kurzform(p)
    for i, e in enumerate(p["einrichtung"]):
        if set(e) - {"art", "wand", "abstand", "breite"} or e.get("art") not in ("ofen",) or "wand" not in e:
            raise ValueError(f"einrichtung {i}: {{art: ofen, wand, abstand, breite?}} erwartet (ist {e!r})")
    waende = []
    for i, w in enumerate(p["waende"]):
        unbekannt = set(w) - WAND_SCHLUESSEL
        if unbekannt:
            raise ValueError(f"Wand {i}: unbekannter Parameter: {', '.join(sorted(unbekannt))}")
        w = dict(w)
        w.setdefault("dicke", p["dicke"])
        w.setdefault("name", f"Wand_{i}")
        w.setdefault("innenwand", False)
        w.setdefault("oberflaeche", p["innen"] if w["innenwand"] else p["oberflaeche"])
        w.setdefault("innen", p["innen"])
        w.setdefault("sockel", None if w["innenwand"] else p["sockel"])
        w.setdefault("freigelegt", None if w["innenwand"] else p["freigelegt"])
        for k in ("oberflaeche", "innen"):
            if w[k] not in OBERFLAECHEN:
                raise ValueError(f"Wand {i}: {k} muss {'|'.join(OBERFLAECHEN)} sein (ist {w[k]!r})")
        if w["sockel"]:
            s = {"hoehe": 0.35, "oberflaeche": "beton", "vor": 0.02}
            s.update(w["sockel"])
            w["sockel"] = s
        waende.append(w)
    p["waende"] = waende
    namen = {w["name"]: i for i, w in enumerate(waende)}
    oe = []
    for i, o in enumerate(p["oeffnungen"]):
        unbekannt = set(o) - OEFFNUNG_SCHLUESSEL
        if unbekannt:
            raise ValueError(f"Öffnung {i}: unbekannter Parameter: {', '.join(sorted(unbekannt))}")
        if o.get("art") not in ARTEN:
            raise ValueError(f"Öffnung {i}: art muss {'|'.join(ARTEN)} sein (ist {o.get('art')!r})")
        q = copy.deepcopy(STANDARD_OEFFNUNG[o["art"]])
        q.update(o)
        if isinstance(q["wand"], str) and q["wand"] not in namen:
            raise ValueError(f"Öffnung {i}: Wand {q['wand']!r} gibt es nicht ({', '.join(namen)})")
        q["wand"] = namen[q["wand"]] if isinstance(q["wand"], str) else int(q["wand"])
        if not 0 <= q["wand"] < len(waende):
            raise ValueError(f"Öffnung {i}: Wand {q['wand']} gibt es nicht")
        if "abstand" not in q:
            a, b = np.asarray(waende[q["wand"]]["von"], float), np.asarray(waende[q["wand"]]["nach"], float)
            q["abstand"] = float(np.linalg.norm(b - a)) / 2
        q.setdefault("name", f"{q['art'].capitalize()}_{i}")
        q["index"] = i
        oe.append(q)
    p["oeffnungen"] = oe
    for e in p["einrichtung"]:
        if isinstance(e["wand"], str) and e["wand"] not in namen:
            raise ValueError(f"einrichtung: Wand {e['wand']!r} gibt es nicht ({', '.join(namen)})")
    p["einrichtung"] = [dict(e, wand=namen[e["wand"]] if isinstance(e["wand"], str) else int(e["wand"]))
                        for e in p["einrichtung"]]
    if p["dach"] is not None:
        d = copy.deepcopy(STANDARD_DACH)
        d.update(p["dach"])
        unbekannt = set(p["dach"]) - set(STANDARD_DACH)
        if unbekannt:
            raise ValueError(f"dach: unbekannter Parameter: {', '.join(sorted(unbekannt))}")
        if d["form"] not in ("sattel", "pult", "flach"):
            raise ValueError(f"dach.form muss sattel|pult|flach sein (ist {d['form']!r})")
        if d["deckung"] not in DECKUNGEN:
            raise ValueError(f"dach.deckung muss {'|'.join(DECKUNGEN)} sein (ist {d['deckung']!r})")
        import bausteine_gebaeude_dach as GD
        d["organisch"] = GD.plan_organisch(d)
        d["sparren"] = GD.plan_teil(d["sparren"], GD.STANDARD_SPARREN, "sparren")
        d["schornstein"] = GD.plan_teil(d["schornstein"], GD.STANDARD_SCHORNSTEIN, "schornstein")
        if d["textur"]:
            tx = {"groesse": 1024, "material": None}
            if isinstance(d["textur"], dict):
                if set(d["textur"]) - set(tx):
                    raise ValueError("dach.textur: {groesse, material} erwartet")
                tx.update(d["textur"])
            if not 64 <= int(tx["groesse"]) <= 1024:
                raise ValueError("dach.textur.groesse muss 64..1024 sein (Texturen höchstens 1024²)")
            if d["deckung"] != "ziegel":
                raise ValueError("dach.textur gibt es nur für deckung ziegel")
            tx["material"] = tx["material"] or f"{p['name']}_Dach"
            if tx["material"] in MATERIALIEN:
                raise ValueError("dach.textur.material braucht einen eindeutigen Namen (nicht einen gemeinsamen Platz)")
            d["textur"] = tx
        if d["firstziegel"] and d["deckung"] != "ziegel":
            raise ValueError("dach.firstziegel gibt es nur für deckung ziegel")
        p["dach"] = d
    if p["holz_textur"]:
        ht = {"groesse": 1024, "material": None, "farbe": "#5b3a2c"}
        if isinstance(p["holz_textur"], dict):
            if set(p["holz_textur"]) - set(ht):
                raise ValueError("holz_textur: {groesse, material, farbe} erwartet")
            ht.update(p["holz_textur"])
        if not 64 <= int(ht["groesse"]) <= 1024:
            raise ValueError("holz_textur.groesse muss 64..1024 sein (Texturen höchstens 1024²)")
        ht["material"] = ht["material"] or f"{p['name']}_Holz"
        if ht["material"] in MATERIALIEN:
            raise ValueError("holz_textur.material braucht einen eindeutigen Namen (nicht einen gemeinsamen Platz)")
        p["holz_textur"] = ht
    if p["fassade"]:
        fa = dict(STANDARD_FASSADE)
        if isinstance(p["fassade"], dict):
            unbekannt = set(p["fassade"]) - set(STANDARD_FASSADE)
            if unbekannt:
                raise ValueError(f"fassade: unbekannter Parameter: {', '.join(sorted(unbekannt))}")
            fa.update(p["fassade"])
        if not 64 <= int(fa["groesse"]) <= 1024:
            raise ValueError("fassade.groesse muss 64..1024 sein (Texturen höchstens 1024²)")
        fa["material"] = fa["material"] or f"{p['name']}_Atlas"
        if fa["material"] in MATERIALIEN:
            raise ValueError("fassade.material braucht einen eindeutigen Namen (nicht einen gemeinsamen Platz)")
        p["fassade"] = fa
    else:
        p["fassade"] = None
    p["_voll"] = True
    return p


INNENWAND_SCHLUESSEL = {"x", "z", "von", "nach", "dicke", "name", "oberflaeche", "innen"}


def _innenwaende_aus_kurzform(p) -> list[dict]:
    """``innenwaende`` ({x: …} | {z: …} | {von, nach}) in Wandeinträge mit ``innenwand: true`` umsetzen. Eine Kurzform
    {x: a} läuft über den ganzen Umriss: von der ersten bis zur letzten Außenwand-Achse, die die Linie x = a schneidet
    (die Enden ragen dann wie jede Innenwand 2 cm in die Außenwand)."""
    aussen = [w for w in p["waende"] if not w.get("innenwand")]
    out = []
    for i, iw in enumerate(p["innenwaende"]):
        unbekannt = set(iw) - INNENWAND_SCHLUESSEL
        if unbekannt:
            raise ValueError(f"Innenwand {i}: unbekannter Parameter: {', '.join(sorted(unbekannt))}")
        w = {k: v for k, v in iw.items() if k not in ("x", "z")}
        w["innenwand"] = True
        w.setdefault("name", f"Innen_{i + 1}")
        w.setdefault("dicke", 0.12)
        if "von" in iw or "nach" in iw:
            if not ("von" in iw and "nach" in iw):
                raise ValueError(f"Innenwand {i}: von und nach gehören zusammen")
        elif ("x" in iw) == ("z" in iw):
            raise ValueError(f"Innenwand {i}: genau eines von x, z oder von/nach angeben")
        else:
            k = 0 if "x" in iw else 1          # feste Koordinate (Index in [x, z])
            wert = float(iw["x" if k == 0 else "z"])
            treffer = []
            for a in aussen:
                A, B = np.asarray(a["von"], float), np.asarray(a["nach"], float)
                if abs(B[k] - A[k]) < 1e-9:
                    continue
                f = (wert - A[k]) / (B[k] - A[k])
                if -1e-9 <= f <= 1 + 1e-9:
                    treffer.append(float(A[1 - k] + f * (B[1 - k] - A[1 - k])))
            if len(treffer) < 2:
                raise ValueError(f"Innenwand {i}: Linie {'xz'[k]} = {wert} schneidet den Umriss nicht")
            lo, hi = min(treffer), max(treffer)
            w["von"] = [wert, lo] if k == 0 else [lo, wert]
            w["nach"] = [wert, hi] if k == 0 else [hi, wert]
        out.append(w)
    return out


def _raeume_auto(p, R) -> tuple[list[dict], list[str]]:
    """Räume aus dem lichten Umriss, an jeder durchgehenden Innenwand (beide Wandflächen) geteilt.
    Rückgabe (raeume, hinweise). Innenwände, die einen Raum nicht ganz durchqueren, teilen ihn nicht (Hinweis)."""
    um = _innenumriss(R)
    if um is None:
        return [], []
    polys = [[(float(q[0]), float(q[1])) for q in um]]
    hinweise = []
    for r in R:
        if not r.w["innenwand"]:
            continue
        neu = []
        geteilt = False
        for poly in polys:
            P = np.asarray(poly)
            rel = P - r.a
            s_pts = rel @ r.u
            t_pts = rel @ r.n
            # Sehne der Wandlinie durch das Vieleck: s-Bereich der Schnittpunkte
            ss = []
            for i in range(len(P)):
                ta, tb = t_pts[i], t_pts[(i + 1) % len(P)]
                if (ta >= 0) != (tb >= 0) and abs(tb - ta) > 1e-12:
                    f = ta / (ta - tb)
                    ss.append(s_pts[i] + f * (s_pts[(i + 1) % len(P)] - s_pts[i]))
            if len(ss) < 2:
                neu.append(poly)
                continue
            if min(ss) < -r.d - 0.05 or max(ss) > r.L + r.d + 0.05:
                neu.append(poly)            # Wand endet im Raum: nicht teilen
                hinweise.append(f"Innenwand {r.w['name']}: teilt den Raum nicht ganz (Räume bitte angeben)")
                continue
            a, n, h = r.a, r.n, r.d / 2
            links = _clip_halbebene(poly, lambda q: (q[0] - a[0]) * n[0] + (q[1] - a[1]) * n[1] - h)
            rechts = _clip_halbebene(poly, lambda q: -((q[0] - a[0]) * n[0] + (q[1] - a[1]) * n[1]) - h)
            for teil in (links, rechts):
                if len(teil) >= 3 and abs(_flaeche2(teil)) > 0.25:
                    neu.append(teil)
            geteilt = True
        polys = neu if geteilt or neu else polys
    raeume = [{"name": f"Raum_{i + 1}", "polygon": [[round(x, 4), round(z, 4)] for x, z in poly], "begehbar": True}
              for i, poly in enumerate(polys)]
    return raeume, hinweise


def _flaeche2(poly) -> float:
    P = np.asarray(poly, float)
    return 0.5 * float(np.dot(P[:, 0], np.roll(P[:, 1], -1)) - np.dot(P[:, 1], np.roll(P[:, 0], -1)))


def _stufe(p) -> float:
    import abnutzung as A
    a = p["abnutzung"]
    return float(A.STUFEN[a]) if isinstance(a, str) else float(np.clip(a, 0.0, 1.0))


def _mat(p, name):
    return p["materialien"].get(name, name)


# ----------------------------------------------------------------------------------------------------------------------
# Netz: Flächen mit eigenen Punkten (flach schattiert), je Material; UV in Metern (planar), Tönung als Vertexfarbe
# ----------------------------------------------------------------------------------------------------------------------
def _newell(pts):
    n = np.zeros(3)
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        n += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])])
    return n


def _uv(pts, n):
    """Planare UV in Metern: waagerechte Flächen (x, z), sonst u entlang der Fläche waagerecht, v nach oben/Gefälle."""
    if abs(n[1]) > 0.7:
        return np.c_[pts[:, 0], pts[:, 2]]
    t = np.array([n[2], 0.0, -n[0]])
    t /= max(np.linalg.norm(t), 1e-12)
    b = np.cross(n, t)
    if b[1] < 0:
        b = -b
    return np.c_[pts @ t, pts @ b]


class Netz:
    def __init__(self):
        self.teile: dict[str, dict] = {}

    def _teil(self, mat):
        if mat not in self.teile:
            self.teile[mat] = {"P": [], "N": [], "UV": [], "C": [], "A": [], "I": [], "n": 0, "INSEL": []}
        return self.teile[mat]

    def flaeche(self, pts, mat, hint=None, ton=None, uv=None, insel=None, alpha=None, toene=None):
        """Ebenes, konvexes Vieleck (Fächer). ``hint``: gewünschte Normalenrichtung (dreht die Reihenfolge um).
        ``uv``/``insel``: eigene Koordinaten je Punkt und Atlas-Insel (Putz-Textur, wird später umgerechnet).
        ``alpha`` (Zahl oder je Punkt) und ``toene`` (Farbe je Punkt): COLOR_0 je Punkt (durchsichtige Scheiben)."""
        pts = np.asarray(pts, float)
        if len(pts) < 3:
            return
        n = _newell(pts)
        ln = np.linalg.norm(n)
        if ln < 1e-10:
            return
        n = n / ln
        if uv is not None:
            uv = np.asarray(uv, float)
        al = np.broadcast_to(np.asarray(1.0 if alpha is None else alpha, float), (len(pts),)).copy()
        tn = None if toene is None else np.asarray(toene, float).reshape(len(pts), 3)
        if hint is not None and np.dot(n, hint) < 0:
            pts = pts[::-1]
            n = -n
            al = al[::-1]
            if tn is not None:
                tn = tn[::-1]
            if uv is not None:
                uv = uv[::-1]
        t = self._teil(mat)
        k = t["n"]
        t["P"].append(pts)
        t["N"].append(np.tile(n, (len(pts), 1)))
        t["UV"].append(_uv(pts, n) if uv is None else uv)
        t["INSEL"].append(insel)
        t["C"].append(tn if tn is not None else
                      np.tile(np.asarray(ton if ton is not None else (1, 1, 1), float), (len(pts), 1)))
        t["A"].append(al)
        t["I"].extend([(k, k + i, k + i + 1) for i in range(1, len(pts) - 1)])
        t["n"] = k + len(pts)

    def quader(self, mitte, achsen, halb, mat, ohne=(), ton=None):
        """Quader mit Achsen (3 Zeilen u, v, w) und halben Kanten; ``ohne`` aus {+u,-u,+v,-v,+w,-w}."""
        m = np.asarray(mitte, float)
        A = np.asarray(achsen, float)
        h = np.asarray(halb, float)
        ecken = {}
        for i in (-1, 1):
            for j in (-1, 1):
                for k in (-1, 1):
                    ecken[(i, j, k)] = m + i * h[0] * A[0] + j * h[1] * A[1] + k * h[2] * A[2]
        self.koerper8(ecken, mat, ohne, A, ton)

    def koerper8(self, ecken, mat, ohne=(), achsen=None, ton=None):
        """Sechsflächner aus 8 Ecken {(±1, ±1, ±1): Punkt} (Achsen u, v, w); Flächen nach außen gerichtet."""
        A = np.eye(3) if achsen is None else np.asarray(achsen, float)
        mitte = np.mean(list(ecken.values()), axis=0)
        for ax, name in ((0, "u"), (1, "v"), (2, "w")):
            for s in (-1, 1):
                if f"{'+' if s > 0 else '-'}{name}" in ohne:
                    continue
                idx = []
                for a in (-1, 1):
                    for b in (-1, 1):
                        key = [0, 0, 0]
                        key[ax] = s
                        o = [i for i in range(3) if i != ax]
                        key[o[0]], key[o[1]] = a, (b if a < 0 else -b)
                        idx.append(tuple(key))
                pts = np.array([ecken[k] for k in idx])
                fm = pts.mean(0)
                self.flaeche(pts, mat, hint=fm - mitte, ton=ton)

    def anhaengen(self, anderes: "Netz"):
        for mat, t in anderes.teile.items():
            z = self._teil(mat)
            k = z["n"]
            z["P"] += t["P"]
            z["N"] += t["N"]
            z["UV"] += t["UV"]
            z["C"] += t["C"]
            z["A"] += t.get("A") or [np.ones(len(q)) for q in t["P"]]
            z["INSEL"] += t.get("INSEL", [None] * len(t["P"]))
            z["I"] += [(a + k, b + k, c + k) for a, b, c in t["I"]]
            z["n"] = k + t["n"]

    def daten(self):
        """{Material: {P, N, UV, C, I}} als Arrays."""
        out = {}
        for mat, t in self.teile.items():
            if not t["I"]:
                continue
            out[mat] = {"P": np.concatenate(t["P"]), "N": np.concatenate(t["N"]), "UV": np.concatenate(t["UV"]),
                        "C": np.concatenate(t["C"]), "A": np.concatenate(t["A"]),
                        "I": np.asarray(t["I"], np.int64)}
        return out

    def verschieben(self, d):
        """Alle Punkte um −d verschieben (Netz in die Lage eines Kindknotens bei ``d`` bringen)."""
        d = np.asarray(d, float)
        for t in self.teile.values():
            t["P"] = [q - d for q in t["P"]]

    def dreiecke(self):
        return sum(len(t["I"]) for t in self.teile.values())

    def atlas_uv(self, mat, inseln, atlas, groesse):
        """UV der Flächen mit Insel-Kennung (Material ``mat``) in Atlas-Koordinaten umrechnen."""
        import fassade
        t = self.teile.get(mat)
        if not t:
            return
        for i, key in enumerate(t["INSEL"]):
            if key is None:
                raise ValueError(f"{mat}: Fläche ohne Atlas-Insel")
            q = t["UV"][i]
            t["UV"][i] = fassade.uv(inseln[key], atlas[key], groesse, q[:, 0], q[:, 1])


# ----------------------------------------------------------------------------------------------------------------------
# Kleine Geometrie-Helfer
# ----------------------------------------------------------------------------------------------------------------------
def _v3(xz, y):
    return np.array([xz[0], y, xz[1]], float)


def _schnitt2(p1, d1, p2, d2):
    m = np.array([d1, -np.asarray(d2)]).T
    if abs(np.linalg.det(m)) < 1e-9:
        return None
    t = np.linalg.solve(m, np.asarray(p2, float) - np.asarray(p1, float))
    return t[0]


def _clip_halbebene(poly, f):
    """Sutherland–Hodgman: behält den Teil mit f(p) ≥ 0 (f linear)."""
    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        fa, fb = f(a), f(b)
        if fa >= -1e-9:
            out.append(a)
        if (fa >= -1e-9) != (fb >= -1e-9):
            t = fa / (fa - fb)
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
    return out


def _brueche(werte, a, b, max_schritt=None):
    """Sortierte, eindeutige Teilungen in [a, b] (inkl. Enden), Lücken > max_schritt gleichmäßig unterteilt."""
    w = sorted({float(x) for x in werte if a - 1e-6 <= x <= b + 1e-6} | {float(a), float(b)})
    out = [w[0]]
    for x in w[1:]:
        if x - out[-1] <= 1e-4:
            continue
        if max_schritt:
            start = out[-1]
            n = int(math.ceil((x - start) / max_schritt - 1e-9))
            for k in range(1, n):
                out.append(start + (x - start) * k / n)
        out.append(x)
    return out


class _Zufall:
    def __init__(self, seed):
        self.r = np.random.default_rng(int(seed) & 0xFFFFFFFF)

    def u(self, a=0.0, b=1.0):
        return float(self.r.uniform(a, b))


# ----------------------------------------------------------------------------------------------------------------------
# Wandrahmen: Achse, Gehrung, Außen/Innen
# ----------------------------------------------------------------------------------------------------------------------
class WandRahmen:
    """Lokale Wandkoordinaten (s entlang der Achse ab ``von``, y oben, t quer: +t = außen)."""

    def __init__(self, w, mitte_xz):
        self.w = w
        self.a = np.asarray(w["von"], float)
        b = np.asarray(w["nach"], float)
        d = b - self.a
        self.L = float(np.linalg.norm(d))
        self.u = d / max(self.L, 1e-12)
        n = np.array([-self.u[1], self.u[0]])
        m = (self.a + b) / 2
        if not w["innenwand"] and np.dot(n, m - mitte_xz) < 0:
            n = -n
        self.n = n
        self.d = float(w["dicke"])
        self.so = [0.0, self.L]      # Außenfläche s-Bereich (Gehrung)
        self.si = [0.0, self.L]      # Innenfläche
        self.ende_frei = [True, True]

    def xz(self, s, t):
        return self.a + self.u * s + self.n * t

    def p(self, s, y, t):
        q = self.xz(s, t)
        return np.array([q[0], y, q[1]])

    def nrm(self, sign=1.0):
        return np.array([self.n[0] * sign, 0.0, self.n[1] * sign])

    def dir3(self, sign=1.0):
        return np.array([self.u[0] * sign, 0.0, self.u[1] * sign])


def _rahmen(p):
    aussen = [w for w in p["waende"] if not w["innenwand"]]
    pts = np.array([w["von"] for w in aussen] or [[0.0, 0.0]], float)
    mitte = pts.mean(0)
    R = [WandRahmen(w, mitte) for w in p["waende"]]
    for i, r in enumerate(R):
        if r.w["innenwand"]:
            continue
        for j, q in enumerate(R):
            if i == j or q.w["innenwand"]:
                continue
            for ende, mein, sein in ((1, r.w["nach"], q.w["von"]), (0, r.w["von"], q.w["nach"])):
                if np.allclose(mein, sein, atol=1e-4):
                    for k, (t_r, t_q) in enumerate(((r.d / 2, q.d / 2), (-r.d / 2, -q.d / 2))):
                        s = _schnitt2(r.a + r.n * t_r, r.u, q.a + q.n * t_q, q.u)
                        if s is not None:
                            (r.so if k == 0 else r.si)[ende] = s
                    r.ende_frei[ende] = False
    for r in R:                       # Innenwände ragen 2 cm in die Wand, an die sie stoßen (Stirn verborgen)
        if not r.w["innenwand"]:
            continue
        for ende, pkt in ((0, r.a), (1, r.a + r.u * r.L)):
            for q in R:
                if q is r or q.w["innenwand"]:
                    continue
                rel = pkt - q.a
                if abs(rel @ q.n) <= q.d / 2 + 1e-3 and -1e-3 <= rel @ q.u <= q.L + 1e-3:
                    sgn = -1 if ende == 0 else 1
                    for arr in (r.so, r.si):
                        arr[ende] -= sgn * (q.d / 2 - 0.02)
                    r.ende_frei[ende] = False
    return R


# ----------------------------------------------------------------------------------------------------------------------
# Dach: Unterseite als Funktion, Platten
# ----------------------------------------------------------------------------------------------------------------------
class DachForm:
    """Unterseite (Höhe über x, z) und die Platten eines Sattel-, Pult- oder Flachdachs über dem Außenumriss."""

    def __init__(self, p, R):
        d = p["dach"]
        self.d = d
        aussen = [r for r in R if not r.w["innenwand"]]
        pk = []
        for r in aussen:
            haut = OBERFLAECHEN[r.w["oberflaeche"]]["haut"]
            for s in r.so:
                pk.append(r.xz(s, r.d / 2 + haut))
        pk = np.array(pk)
        self.xmin, self.zmin = pk.min(0)
        self.xmax, self.zmax = pk.max(0)
        self.first_z = d["first"] == "z"
        # a = entlang First, b = quer (Gefälle)
        if self.first_z:
            self.a_rng = (self.zmin, self.zmax)
            self.b_rng = (self.xmin, self.xmax)
        else:
            self.a_rng = (self.xmin, self.xmax)
            self.b_rng = (self.zmin, self.zmax)
        B = (self.b_rng[1] - self.b_rng[0]) / 2
        self.bm = (self.b_rng[1] + self.b_rng[0]) / 2
        self.B = B
        traufe = d["traufe"] if d["traufe"] is not None else p["wand_hoehe"]
        self.traufe = float(traufe)
        dicke = float(d["dicke"])
        form = d["form"]
        if form == "sattel":
            breite = B
        elif form == "pult":
            breite = 2 * B
        else:
            breite = 2 * B
        if d["hoehe"] is not None and form != "flach":
            # Oberkante First (ohne Firstblech) = traufe + dicke/cos + breite·tan  → Neigung lösen
            prof = {"blech": 0.03, "wellblech": 0.032, "pappe": 0.035, "ziegel": 0.03}[d["deckung"]]
            ziel = float(d["hoehe"]) - (prof + 0.028 if form == "sattel" and d["firstblech"] else prof)
            lo, hi = 0.5, 75.0
            for _ in range(60):
                mid = (lo + hi) / 2
                al = math.radians(mid)
                h = self.traufe + dicke / math.cos(al) + breite * math.tan(al)
                lo, hi = (mid, hi) if h < ziel else (lo, mid)
            self.alpha = math.radians((lo + hi) / 2)
        elif form == "flach":
            self.alpha = math.radians(1.5)
        else:
            self.alpha = math.radians(float(d["neigung"]))
        self.beta = math.radians(float(d["schief"])) if form == "pult" else 0.0
        self.dicke = dicke
        self.form = form
        # Pult: hohe Seite
        self.hoch_minus = str(d.get("hoch", "+z")).startswith("-")
        # gewachsenes Dach: leichter Durchhang und Unruhe (Wandkronen, Deckung, Rinne folgen über unterseite)
        self.durchhang = None
        if d.get("organisch"):
            import bausteine_gebaeude_dach as GD
            uo = float(d["ueberstand_ortgang"])
            self.durchhang = GD.Durchhang(d["organisch"], self.a_rng[0] - uo, self.a_rng[1] + uo, self.bm, self.B,
                                          float(d["ueberstand_traufe"]), form, p["seed"])

    def _xz_ab(self, x, z):
        return (z, x) if self.first_z else (x, z)

    def unterseite(self, x, z):
        y = self._unterseite_glatt(x, z)
        if self.durchhang is not None:
            a, b = self._xz_ab(x, z)
            y += self.durchhang(a, b)
        return y

    def _unterseite_glatt(self, x, z):
        a, b = self._xz_ab(x, z)
        t = math.tan(self.alpha)
        if self.form == "sattel":
            return self.traufe + (self.B - abs(b - self.bm)) * t
        if self.form == "pult":
            # Abstand von der tiefen Außenkante
            ab = (self.b_rng[1] - b) if self.hoch_minus else (b - self.b_rng[0])   # Abstand von der tiefen Kante
            return self.traufe + ab * t + (a - self.a_rng[0]) * math.tan(self.beta)
        return self.traufe + (self.b_rng[1] - b) * t

    def scheitel(self):
        """Grundriss-Linie des Firsts (für Teilungen in Giebelwänden), None wenn kein Knick."""
        return self.bm if self.form == "sattel" else None


# ----------------------------------------------------------------------------------------------------------------------
# Bau: Knoten mit Netzen
# ----------------------------------------------------------------------------------------------------------------------
class Knoten:
    def __init__(self, name, netz=None, t=(0, 0, 0), r=(0, 0, 0, 1), extras=None, kinder=None, sichtbar=True):
        self.name, self.netz, self.t, self.r = name, netz, list(map(float, t)), list(map(float, r))
        self.sichtbar = sichtbar          # False: KHR_node_visibility visible=false (getrennt schaltbar)
        self.extras = extras or {}
        self.kinder = kinder or []

    def welt(self, eltern=np.eye(4)):
        return eltern @ _matrix(self.t, self.r)

    def alle(self, M=np.eye(4)):
        W = M @ _matrix(self.t, self.r)
        yield self, W
        for k in self.kinder:
            yield from k.alle(W)


def _quat_y(winkel_rad):
    return [0.0, math.sin(winkel_rad / 2), 0.0, math.cos(winkel_rad / 2)]


def _quat_mal(a, b):
    x1, y1, z1, w1 = a
    x2, y2, z2, w2 = b
    return [w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2, w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2, w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2]


def _quat_aus_matrix(R):
    tr = R[0, 0] + R[1, 1] + R[2, 2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        return [(R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s, 0.25 * s]
    i = int(np.argmax([R[0, 0], R[1, 1], R[2, 2]]))
    if i == 0:
        s = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        return [0.25 * s, (R[0, 1] + R[1, 0]) / s, (R[0, 2] + R[2, 0]) / s, (R[2, 1] - R[1, 2]) / s]
    if i == 1:
        s = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        return [(R[0, 1] + R[1, 0]) / s, 0.25 * s, (R[1, 2] + R[2, 1]) / s, (R[0, 2] - R[2, 0]) / s]
    s = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
    return [(R[0, 2] + R[2, 0]) / s, (R[1, 2] + R[2, 1]) / s, 0.25 * s, (R[1, 0] - R[0, 1]) / s]


def _matrix(t, r):
    x, y, z, w = r
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = t
    return M


class Bau:
    """Ergebnis von ``bauen``: Wurzelknoten, Hinweise, Infos und die Sammlungen für die Patina."""

    def __init__(self):
        self.wurzeln: list[Knoten] = []
        self.hinweise: list[str] = []
        self.info: dict = {}
        self.tropfkanten: list = []      # Strecken [(a, b)] in Weltlage, unter denen Wasser abläuft (stark)
        self.tropfkanten_schwach: list = []   # schwächere Quellen (ganze Fensterbank-Vorderkante)
        self.griffe: list = []           # (x, y, z, radius)
        self.rostkanten: list = []       # Strecken unter Stahlteilen (Fallrohrschellen): Rostläufer
        self.fallrohr_fuesse: list = []  # (x, z) Auslauf der Fallrohre
        self.fassade = None              # Putz-Textur: Inseln und Wanddaten (nur mit Plan-Schlüssel ``fassade``)
        self.texturen: dict = {}         # Materialname -> PNG (eingebettet beim Schreiben)
        self.durchsichtig: dict = {}     # Materialname -> Alpha-Faktor (alphaMode BLEND, doubleSided)
        self.textur_art: dict = {}       # Materialname -> Art der eigenen Textur (putz | dach) für extras
        self.scheiben: list = []         # durchsichtige Scheiben: {oeffnung, felder [(s0, s1, y0, y1)], t, wand}

    def knoten(self):
        for w in self.wurzeln:
            yield from w.alle()

    def dreiecke(self):
        return sum(k.netz.dreiecke() for k, _ in self.knoten() if k.netz is not None)


# ----------------------------------------------------------------------------------------------------------------------
# Wände
# ----------------------------------------------------------------------------------------------------------------------
def _roh(o):
    """Maueröffnung (s-Bereich relativ zur Mitte, Unterkante, Oberkante) aus dem lichten Maß."""
    b, h, br = float(o["breite"]), float(o["hoehe"]), float(o["bruestung"])
    if o["art"] in ("tuer", "tor") and o.get("zarge"):
        z = 0.06 if o["art"] == "tuer" else 0.08
        return b + 2 * z, br, br + h + z
    return b, br, br + h


def _loecher(p, ri, R):
    out = []
    r = R[ri]
    for o in p["oeffnungen"]:
        if o["wand"] != ri:
            continue
        bw, y0, y1 = _roh(o)
        s = float(o["abstand"])
        out.append({"o": o, "s0": s - bw / 2, "s1": s + bw / 2, "y0": p["boden_y"] + y0, "y1": p["boden_y"] + y1,
                    "fasche": 0.015 if (o.get("fasche") and OBERFLAECHEN[r.w["oberflaeche"]]["haut"] == 0) else 0.0})
    return out


def _wand_oben(p, r, dach, t):
    """Oberkante der Wand als Funktion von s (an der Linie t)."""
    if r.w["innenwand"]:
        if p["decke"] is not None:
            y = p["boden_y"] + float(p["decke"]) + 0.02
            return lambda s: y
        if dach is not None:
            return lambda s: dach.unterseite(*r.xz(s, 0.0)) + 0.02
        return lambda s: p["boden_y"] + p["wand_hoehe"]
    if dach is None:
        return lambda s: p["boden_y"] + p["wand_hoehe"]
    return lambda s: dach.unterseite(*r.xz(s, t)) + 0.03


def _scheitel_s(r, dach, t):
    """s-Werte, an denen die Oberkante knickt (First über einer Giebelwand)."""
    if dach is None or dach.scheitel() is None:
        return []
    bm = dach.scheitel()
    # Linie: a + u s + n t ; b-Koordinate = x (first z) oder z
    k = 0 if dach.first_z else 1
    if abs(r.u[k]) < 1e-9:
        return []
    s = (bm - (r.a[k] + r.n[k] * t)) / r.u[k]
    return [s] if 0 < s < r.L else []


def _wandflaeche(netz, r, t, s_rng, oben, us, vs, loecher, material_fn, sign, ton_fn=None):
    """Gitter einer Wandseite (Ebene t) mit Löchern; Zellen oben an der (schrägen) Oberkante abgeschnitten."""
    hint = r.nrm(sign)
    y0 = vs[0]
    for i in range(len(us) - 1):
        s0, s1 = us[i], us[i + 1]
        t0, t1 = oben(s0), oben(s1)
        hmax = max(t0, t1)
        for j in range(len(vs) - 1):
            v0, v1 = vs[j], vs[j + 1]
            if v0 >= hmax - 1e-6:
                break
            poly = [(s0, v0), (s1, v0), (s1, v1), (s0, v1)]
            if v1 > min(t0, t1) - 1e-6:
                poly = _clip_halbebene(poly, lambda q: (t0 + (t1 - t0) * (q[0] - s0) / (s1 - s0)) - q[1])
                if len(poly) < 3:
                    continue
            cs = sum(q[0] for q in poly) / len(poly)
            cy = sum(q[1] for q in poly) / len(poly)
            if any(l["s0"] - 1e-6 <= cs <= l["s1"] + 1e-6 and l["y0"] - 1e-6 <= cy <= l["y1"] + 1e-6 for l in loecher):
                continue
            erg = material_fn(cs, cy)
            mat, ton = erg[0], erg[1]
            insel = erg[2] if len(erg) > 2 else None
            pts = [r.p(q[0], q[1], t) for q in poly]
            netz.flaeche(pts, mat, hint, ton=ton, uv=[(q[0], q[1]) for q in poly] if insel else None, insel=insel)


def _wand(bau, netz, p, ri, R, dach, lod, zufall):
    r = R[ri]
    w = r.w
    by = p["boden_y"]
    ob = OBERFLAECHEN[w["oberflaeche"]]
    oi = OBERFLAECHEN[w["innen"]]
    haut = ob["haut"]
    t_out, t_in = r.d / 2, -r.d / 2
    loecher = _loecher(p, ri, R)
    oben_a = _wand_oben(p, r, dach, t_out)
    oben_i = _wand_oben(p, r, dach, t_in)
    sock = w["sockel"]
    sock_h = by + float(sock["hoehe"]) if sock else by
    mat_aussen = _mat(p, ob["material"])
    mat_innen = _mat(p, oi["material"])
    mat_sockel = _mat(p, OBERFLAECHEN[sock["oberflaeche"]]["material"]) if sock else mat_aussen
    ton_sockel = OBERFLAECHEN[sock["oberflaeche"]]["ton"] if sock else ob["ton"]

    # Teilungen
    kanten_s = [x for l in loecher for x in (l["s0"], l["s1"])]
    kanten_y = [x for l in loecher for x in (l["y0"], l["y1"])]
    ymax = max(oben_a(r.so[0]), oben_a(r.so[1]), *(oben_a(s) for s in _scheitel_s(r, dach, t_out)))
    ymax_i = max(oben_i(r.si[0]), oben_i(r.si[1]), *(oben_i(s) for s in _scheitel_s(r, dach, t_in)))
    # Putz-Textur (fassade.py): Außenputz, Ausbruchstellen und Innenputz als Inseln eines Atlas
    fa = getattr(bau, "fassade", None)
    putz_tex = fa is not None and w["oberflaeche"] == "putz" and haut == 0 and not w["innenwand"]
    innen_tex = fa is not None and fa["plan"]["innen"] and w["innen"] == "putz"
    decke_y = by + float(p["decke"]) if p["decke"] is not None else None
    felder, feld_rect = [], []
    if putz_tex:
        if w.get("freigelegt"):
            felder = _freigelegt(netz, p, r, loecher, oben_a, sock_h, zufall, lod, felder_nur=True,
                                 flach=fa["plan"]["flach"], skala=fa["plan"]["feld_skala"])
        welt = (r.a.tolist(), r.u.tolist(), r.n.tolist(), t_out)
        fa["inseln"][("aussen", ri)] = {"s": (r.so[0], r.so[1]), "y": (sock_h, ymax), "dichte": 1.0, "art": "aussen",
                                        "welt": welt, "wand": ri}
        for k, f in enumerate(felder):
            if not f["tief"]:
                continue
            bw, bh = f["s1"] - f["s0"], f["y1"] - f["y0"]
            q = (max(f["s0"] - 0.12 * bw - 0.05, r.so[0]), min(f["s1"] + 0.12 * bw + 0.05, r.so[1]),
                 max(f["y0"] - 0.12 * bh - 0.05, sock_h), min(f["y1"] + 0.12 * bh + 0.05, ymax))
            feld_rect.append((k, q))
            fa["inseln"][("feld", ri, k)] = {"s": q[:2], "y": q[2:], "dichte": float(fa["plan"]["dichte_feld"]),
                                             "art": "feld", "welt": welt, "wand": ri}
    if innen_tex:
        seiten = (("innen", -1, t_in, r.si),) + ((("innen", 1, t_out, r.so),) if w["innenwand"] else ())
        for art, sg, tt, rng in seiten:
            fa["inseln"][(art, ri, sg)] = {"s": (rng[0], rng[1]), "y": (by, decke_y if decke_y else ymax_i),
                                           "dichte": float(fa["plan"]["dichte_innen"]), "art": "innen",
                                           "welt": (r.a.tolist(), r.u.tolist(), r.n.tolist(), tt), "wand": ri,
                                           "seite": sg}
    if putz_tex or innen_tex:
        fa["waende"][ri] = {"rahmen": r, "loecher": loecher, "sock_h": sock_h, "oben": oben_a, "ymax": ymax,
                            "felder": felder, "putz": putz_tex}
    feld_s = [x for _, q in feld_rect for x in q[:2]]
    feld_y = [x for _, q in feld_rect for x in q[2:]]
    if lod == 0 and (putz_tex or innen_tex):
        # Textur trägt die Alterung: grobe Teilung genügt (Vertexfarbe nur noch für Sockel und Laibungen)
        if putz_tex:
            us_a = _brueche(kanten_s + _scheitel_s(r, dach, t_out) + feld_s, r.so[0], r.so[1], 2.5)
            vs_a = _brueche(kanten_y + [sock_h] + feld_y, by, ymax, 2.5)
        else:
            us_a = _brueche(kanten_s + _scheitel_s(r, dach, t_out)
                            + [x for l in loecher for x in np.linspace(l["s0"], l["s1"], 4)[1:-1]],
                            r.so[0], r.so[1], 0.6)
            vs_a = _brueche(kanten_y + [sock_h, by + 0.15, by + 0.45, by + 0.9, by + 1.6]
                            + [l["y0"] - d for l in loecher for d in (0.25, 0.7)], by, ymax, 0.55)
        us_i = _brueche(kanten_s + _scheitel_s(r, dach, t_in), r.si[0], r.si[1], 3.0 if innen_tex else 1.6)
        vs_i = _brueche(kanten_y + ([decke_y] if decke_y else []) + ([] if innen_tex else [by + 0.3]), by, ymax_i,
                        3.0 if innen_tex else 1.4)
    elif lod == 0:
        us_a = _brueche(kanten_s + _scheitel_s(r, dach, t_out)
                        + [x for l in loecher for x in np.linspace(l["s0"], l["s1"], 4)[1:-1]],
                        r.so[0], r.so[1], 0.6)
        vs_a = _brueche(kanten_y + [sock_h, by + 0.15, by + 0.45, by + 0.9, by + 1.6]
                        + [l["y0"] - d for l in loecher for d in (0.25, 0.7)], by, ymax, 0.55)
        us_i = _brueche(kanten_s + _scheitel_s(r, dach, t_in), r.si[0], r.si[1], 1.6)
        vs_i = _brueche(kanten_y + [by + 0.3, by + float(p["decke"] or 0) if p["decke"] else by],
                        by, max(oben_i(r.si[0]), oben_i(r.si[1]), *(oben_i(s) for s in _scheitel_s(r, dach, t_in))),
                        1.4)
    else:
        us_a = _brueche(kanten_s + _scheitel_s(r, dach, t_out), r.so[0], r.so[1])
        vs_a = _brueche(kanten_y + [sock_h], by, ymax)
        us_i = _brueche(kanten_s + _scheitel_s(r, dach, t_in), r.si[0], r.si[1])
        vs_i = _brueche(kanten_y + ([decke_y] if (innen_tex and decke_y) else []), by,
                        max(oben_i(r.si[0]), oben_i(r.si[1]), *(oben_i(s) for s in _scheitel_s(r, dach, t_in))))
    # gebrochene Außenecken: Außenfläche endet um die Fase vor der Gehrung (Fasenfläche: _fasen)
    fase = float(p.get("kanten_fase") or 0.0)
    if fase > 0 and lod == 0 and not w["innenwand"]:
        if not r.ende_frei[0]:
            us_a = [r.so[0] + fase] + [x for x in us_a if x > r.so[0] + fase + 1e-4]
        if not r.ende_frei[1]:
            us_a = [x for x in us_a if x < r.so[1] - fase - 1e-4] + [r.so[1] - fase]
    # LOD1: Fenster schließen die Wand (dunkle Fläche davor), nur begehbare Öffnungen bleiben offen
    loecher_geo = loecher if lod == 0 else [l for l in loecher if l["o"]["art"] not in ("fenster", "schaufenster")]

    def mat_a(s, y):
        if y < sock_h - 1e-6:
            return mat_sockel, ton_sockel
        if putz_tex:
            if lod == 0:
                for k, (a, b, c, d) in feld_rect:
                    if a - 1e-6 <= s <= b + 1e-6 and c - 1e-6 <= y <= d + 1e-6:
                        return fa["material"], (1.0, 1.0, 1.0), ("feld", ri, k)
            return fa["material"], (1.0, 1.0, 1.0), ("aussen", ri)
        return (mat_aussen if haut == 0 else _mat(p, "Concrete")), ob["ton"] if haut == 0 else (0.5, 0.5, 0.5)

    def innen_fn(sg):
        def mat_i(s, y):
            if innen_tex and (decke_y is None or y < decke_y - 1e-6):
                return fa["material"], (1.0, 1.0, 1.0), ("innen", ri, sg)
            return mat_innen, oi["ton"]
        return mat_i
    mat_i = innen_fn(-1)

    if w["innenwand"]:
        mat_a = innen_fn(1)  # noqa: F811 – beide Seiten innen
    _wandflaeche(netz, r, t_out, r.so, oben_a, us_a, vs_a, loecher_geo, mat_a, +1)
    _wandflaeche(netz, r, t_in, r.si, oben_i, us_i, vs_i, loecher_geo, mat_i, -1)

    # Oberseite (Streifen zwischen Außen- und Innenlinie), Stirnseiten an freien Enden
    ks = sorted(set([0.0, 1.0] + [(s - r.so[0]) / max(r.so[1] - r.so[0], 1e-9)
                                  for s in _scheitel_s(r, dach, t_out)]))
    for k in range(len(ks) - 1):
        qa = [r.so[0] + (r.so[1] - r.so[0]) * ks[k], r.so[0] + (r.so[1] - r.so[0]) * ks[k + 1]]
        qi = [r.si[0] + (r.si[1] - r.si[0]) * ks[k], r.si[0] + (r.si[1] - r.si[0]) * ks[k + 1]]
        pts = [r.p(qa[0], oben_a(qa[0]), t_out), r.p(qa[1], oben_a(qa[1]), t_out),
               r.p(qi[1], oben_i(qi[1]), t_in), r.p(qi[0], oben_i(qi[0]), t_in)]
        netz.flaeche(pts, mat_innen, hint=np.array([0, 1.0, 0]), ton=oi["ton"])
    for ende in (0, 1):
        if not r.ende_frei[ende]:
            continue
        s_o, s_i = r.so[ende], r.si[ende]
        pts = [r.p(s_o, by, t_out), r.p(s_i, by, t_in), r.p(s_i, oben_i(s_i), t_in), r.p(s_o, oben_a(s_o), t_out)]
        netz.flaeche(pts, mat_innen, hint=r.dir3(-1 if ende == 0 else 1), ton=oi["ton"])

    # Laibungen (bei Fenstern in LOD1 keine)
    for l in loecher_geo:
        o = l["o"]
        vor = l["fasche"] if lod == 0 else 0.0
        ta, ti = t_out + vor, t_in
        hat_zarge = o["art"] in ("tuer", "tor") and o.get("zarge")
        mat_l = mat_aussen if haut == 0 else _mat(p, "Wood")
        ton_l = ob["ton"] if haut == 0 else (0.8, 0.8, 0.8)
        mat_sturz = _mat(p, "Concrete")
        if not hat_zarge or lod == 1:
            for s, sg in ((l["s0"], +1), (l["s1"], -1)):
                pts = [r.p(s, l["y0"], ta), r.p(s, l["y0"], ti), r.p(s, l["y1"], ti), r.p(s, l["y1"], ta)]
                netz.flaeche(pts, mat_l, hint=r.dir3(sg), ton=ton_l)
            tt = t_out if vor > 0 else ta          # davor schließt die Unterseite des Sturzes
            pts = [r.p(l["s0"], l["y1"], tt), r.p(l["s1"], l["y1"], tt), r.p(l["s1"], l["y1"], ti),
                   r.p(l["s0"], l["y1"], ti)]
            netz.flaeche(pts, mat_sturz, hint=np.array([0, -1.0, 0]))
        hat_baenke = lod == 0 and o["art"] in ("fenster", "schaufenster") and o.get("fensterbank", True)
        if l["y0"] > by + 1e-6 and hat_baenke and o["art"] == "fenster":
            pass                                   # äußere und innere Fensterbank decken die Brüstung ab
        elif l["y0"] > by + 1e-6:
            pts = [r.p(l["s0"], l["y0"], ta), r.p(l["s1"], l["y0"], ta), r.p(l["s1"], l["y0"], ti),
                   r.p(l["s0"], l["y0"], ti)]
            netz.flaeche(pts, _mat(p, "Concrete"), hint=np.array([0, 1.0, 0]))
        else:
            # schwellenfreier Boden in der Öffnung (bündig mit dem Raumboden, 2 cm vor der Innenfläche beginnend)
            pts = [r.p(l["s0"], by, t_out + (haut if haut else 0.0)), r.p(l["s1"], by, t_out + haut),
                   r.p(l["s1"], by, t_in + 0.02), r.p(l["s0"], by, t_in + 0.02)]
            netz.flaeche(pts, _mat(p, "Concrete"), hint=np.array([0, 1.0, 0]), ton=(0.85, 0.85, 0.85))

    # Verkleidung (Bretter / Wellblech) vor dem Kern
    if haut > 0 and lod == 0:
        _haut(netz, p, r, w, loecher, oben_a, sock_h, zufall)
    elif haut > 0:
        # LOD1: ebene Haut als eine Fläche je Zelle vor dem Kern
        def mat_h(s, y):
            return (mat_aussen, ob["ton"]) if y >= sock_h - 1e-6 else mat_a(s, y)
        _wandflaeche(netz, r, t_out + haut, [r.so[0], r.so[1] + haut], lambda s: oben_a(s) - 0.01,
                     _brueche(kanten_s + [r.so[1] + haut], r.so[0], r.so[1] + haut), vs_a, loecher_geo, mat_h, +1)

    # Sockel als vorstehendes Band
    if sock and float(sock.get("vor") or 0) > 0 and not w["innenwand"]:
        _sockel_band(netz, p, r, loecher_geo, sock_h, float(sock["vor"]) + haut, mat_sockel, ton_sockel)

    # Faschen (Sturz und seitliche Bänder) um Fenster/Türen
    if lod == 0:
        for l in loecher:
            if l["fasche"] > 0:
                _fasche(netz, p, r, l)

    # Freigelegter Ziegel unter abgeplatztem Putz (mit Putz-Textur: gemalt, keine Geometrie)
    if w["oberflaeche"] == "putz" and w.get("freigelegt") and not w["innenwand"] and not putz_tex:
        _freigelegt(netz, p, r, loecher, oben_a, sock_h, zufall, lod)
    return loecher


def _fasen(bau, netz, p, R, dach):
    """Fasenflächen an den Außenecken (``kanten_fase``): schräge Fläche zwischen den gekürzten Außenflächen zweier
    Wände, unten Sockel, darüber Putz (gleiche Atlas-Insel wie die Wand davor)."""
    fase = float(p["kanten_fase"])
    by = p["boden_y"]
    fa = getattr(bau, "fassade", None)
    for i, r in enumerate(R):
        if r.w["innenwand"] or r.ende_frei[1]:
            continue
        for j, q in enumerate(R):
            if q is r or q.w["innenwand"] or not np.allclose(r.w["nach"], q.w["von"], atol=1e-4):
                continue
            sa, sb = r.so[1] - fase, q.so[0] + fase
            oa, ob = _wand_oben(p, r, dach, r.d / 2)(sa), _wand_oben(p, q, dach, q.d / 2)(sb)
            sock = r.w["sockel"]
            sh = by + float(sock["hoehe"]) if sock else by
            hint = r.nrm(1) + q.nrm(1)
            ms = _mat(p, OBERFLAECHEN[sock["oberflaeche"]]["material"]) if sock else None
            if sock:
                netz.flaeche([r.p(sa, by, r.d / 2), q.p(sb, by, q.d / 2), q.p(sb, sh, q.d / 2), r.p(sa, sh, r.d / 2)],
                             ms, hint, ton=OBERFLAECHEN[sock["oberflaeche"]]["ton"])
            pts = [r.p(sa, sh, r.d / 2), q.p(sb, sh, q.d / 2), q.p(sb, ob, q.d / 2), r.p(sa, oa, r.d / 2)]
            if fa is not None and ("aussen", i) in fa["inseln"]:
                netz.flaeche(pts, fa["material"], hint, ton=(1.0, 1.0, 1.0), insel=("aussen", i),
                             uv=[(sa, sh), (r.so[1], sh), (r.so[1], ob), (sa, oa)])
            else:
                ob_ = OBERFLAECHEN[r.w["oberflaeche"]]
                netz.flaeche(pts, _mat(p, ob_["material"]), hint, ton=ob_["ton"])


def _schwelle(netz, p, r, l):
    """Schwellenstein vor einer Tür: bündig mit dem Boden (schwellenfrei), Vorderkante gebrochen, leicht abgetreten."""
    by = p["boden_y"]
    t0, t1 = r.d / 2 - 0.02, r.d / 2 + 0.34
    e = {}
    for i, s in ((-1, l["s0"] + 0.005), (1, l["s1"] - 0.005)):
        for j, y in ((-1, by), (1, by + 0.012)):
            for k, t in ((-1, t0), (1, t1)):
                yy = y - (0.012 if (j > 0 and k > 0) else 0.0)
                tt = t - (0.015 if (j > 0 and k > 0) else 0.0)
                e[(i, j, k)] = r.p(s, yy, tt)
    netz.koerper8(e, _mat(p, "Concrete"), achsen=np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)]), ton=(0.78, 0.76, 0.72))


def _sockel_band(netz, p, r, loecher, sock_h, vor, mat, ton):
    """Vorstehender Sockel (Band vor der Außenfläche), an Ecken auf Gehrung, an Türen unterbrochen."""
    by = p["boden_y"]
    t0, t1 = r.d / 2, r.d / 2 + vor
    s_lo, s_hi = r.so[0], r.so[1]
    stuecke = [[s_lo, s_hi]]
    for l in loecher:
        if l["y0"] < sock_h - 1e-6:
            neu = []
            for a, b in stuecke:
                if l["s1"] <= a or l["s0"] >= b:
                    neu.append([a, b])
                    continue
                if l["s0"] > a:
                    neu.append([a, l["s0"]])
                if l["s1"] < b:
                    neu.append([l["s1"], b])
            stuecke = neu
    for a, b in stuecke:
        ecke_a = abs(a - s_lo) < 1e-6 and not r.ende_frei[0]
        ecke_b = abs(b - s_hi) < 1e-6 and not r.ende_frei[1]
        fa = a - (vor if ecke_a else 0.0)
        fb = b + (vor if ecke_b else 0.0)
        hint_v = r.nrm(1)
        netz.flaeche([r.p(fa, by, t1), r.p(fb, by, t1), r.p(fb, sock_h, t1), r.p(fa, sock_h, t1)], mat, hint_v, ton)
        netz.flaeche([r.p(a, sock_h, t0), r.p(b, sock_h, t0), r.p(fb, sock_h, t1), r.p(fa, sock_h, t1)], mat,
                     np.array([0, 1.0, 0]), ton)
        if not ecke_a:
            netz.flaeche([r.p(a, by, t0), r.p(a, by, t1), r.p(a, sock_h, t1), r.p(a, sock_h, t0)], mat, r.dir3(-1), ton)
        if not ecke_b:
            netz.flaeche([r.p(b, by, t0), r.p(b, by, t1), r.p(b, sock_h, t1), r.p(b, sock_h, t0)], mat, r.dir3(1), ton)


def _fasche(netz, p, r, l):
    """Faschen: vorstehende Bänder um die Öffnung, oben als Sturz (Beton). Innenkanten bündig mit der Laibung."""
    vor, b = l["fasche"], 0.12
    t0, t1 = r.d / 2, r.d / 2 + vor
    A = np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)])
    sturz_h = 0.16
    mat_s, mat_b = _mat(p, "Concrete"), _mat(p, "Plaster")
    ton_b = tuple(x * (1 - 0.22 * _stufe(p)) for x in (0.92, 0.9, 0.86))     # alte Faschen sind nachgedunkelt
    unten = l["y0"] - (0.0 if l["y0"] <= p["boden_y"] + 1e-6 else 0.0)

    def kasten(s0, s1, y0, y1, mat, ohne, ton=None):
        m = r.p((s0 + s1) / 2, (y0 + y1) / 2, (t0 + t1) / 2)
        netz.quader(m, A, [(s1 - s0) / 2, (y1 - y0) / 2, (t1 - t0) / 2], mat, ohne=ohne, ton=ton)
    kasten(l["s0"] - b, l["s1"] + b, l["y1"], l["y1"] + sturz_h, mat_s, ("-w",))
    kasten(l["s0"] - b, l["s0"], unten, l["y1"], mat_b, ("-w", "+u", "+v"), ton_b)
    kasten(l["s1"], l["s1"] + b, unten, l["y1"], mat_b, ("-w", "-u", "+v"), ton_b)


def _haut(netz, p, r, w, loecher, oben, sock_h, zufall):
    """Bretter (senkrecht, mit Fugen und leichtem Versatz) oder Wellblech vor dem Kern."""
    art = w["oberflaeche"]
    ob = OBERFLAECHEN[art]
    h = ob["haut"]
    t0 = r.d / 2
    mat = _mat(p, ob["material"])
    s_lo, s_hi = r.so[0], r.so[1] + (h if not r.ende_frei[1] else 0.0)
    y_lo = sock_h if w["sockel"] else p["boden_y"]
    oben_h = lambda s: oben(min(max(s, r.so[0]), r.so[1])) - 0.01  # noqa: E731
    kanten = sorted({x for l in loecher for x in (l["s0"], l["s1"])})

    def frei_bereiche(s0, s1):
        """senkrechte Bereiche [y0, y1] zwischen den Öffnungen, die [s0, s1] überdecken."""
        top = min(oben_h(s0), oben_h(s1))
        stuecke = [[y_lo, top]]
        for l in loecher:
            if l["s1"] <= s0 + 1e-6 or l["s0"] >= s1 - 1e-6:
                continue
            neu = []
            for a, b in stuecke:
                if l["y1"] <= a or l["y0"] >= b:
                    neu.append([a, b])
                    continue
                if l["y0"] > a:
                    neu.append([a, l["y0"]])
                if l["y1"] < b:
                    neu.append([l["y1"], b])
            stuecke = neu
        return [s for s in stuecke if s[1] - s[0] > 0.02]

    A = np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)])
    if art == "bretter":
        bb = 0.19
        n = max(1, int(round((s_hi - s_lo) / bb)))
        grenzen = list(np.linspace(s_lo, s_hi, n + 1))
        teile = []
        for i in range(n):
            a, b = grenzen[i], grenzen[i + 1]
            innen = [k for k in kanten if a + 1e-4 < k < b - 1e-4]
            pts = [a] + innen + [b]
            for k in range(len(pts) - 1):
                teile.append((pts[k], pts[k + 1], i))
        for a, b, i in teile:
            fuge = 0.006
            versatz = zufall.u(-0.004, 0.004)
            ton = (zufall.u(0.78, 1.0),) * 3
            for y0, y1 in frei_bereiche(a, b):
                tt = t0 + h + versatz
                m = r.p((a + b) / 2, (y0 + y1) / 2, (t0 + tt) / 2)
                netz.quader(m, A, [(b - a) / 2 - fuge / 2, (y1 - y0) / 2, (tt - t0) / 2], mat, ohne=("-w",), ton=ton)
    else:
        teilung, tief = 0.18, h * 0.8
        us = _brueche(list(np.arange(s_lo, s_hi, teilung / 4)) + kanten, s_lo, s_hi)

        def f(s):
            return t0 + h - tief + tief * (0.5 - 0.5 * math.cos(2 * math.pi * (s - s_lo) / teilung))
        spalten = [(us[i], us[i + 1]) for i in range(len(us) - 1)]
        rost = zufall.u(0, 1)
        for a, b in spalten:
            for y0, y1 in frei_bereiche(a, b):
                vs = _brueche([y_lo + 0.4, y_lo + 1.2], y0, y1, 0.9)
                for j in range(len(vs) - 1):
                    netz.flaeche([r.p(a, vs[j], f(a)), r.p(b, vs[j], f(b)), r.p(b, vs[j + 1], f(b)),
                                  r.p(a, vs[j + 1], f(a))], mat, r.nrm(1))
                # Kanten unten/oben (Profil zur Wand zurück)
                for y, sg in ((y0, -1), (y1, 1)):
                    netz.flaeche([r.p(a, y, t0), r.p(b, y, t0), r.p(b, y, f(b)), r.p(a, y, f(a))], mat,
                                 np.array([0, sg, 0.0]))
        # senkrechte Stirnkanten an Öffnungen und Enden
        for s in [s_lo, s_hi] + kanten:
            for sg in (-1, 1):
                a, b = (s - 1e-3, s) if sg > 0 else (s, s + 1e-3)
                for y0, y1 in frei_bereiche(a, b):
                    netz.flaeche([r.p(s, y0, t0), r.p(s, y0, f(s)), r.p(s, y1, f(s)), r.p(s, y1, t0)], mat,
                                 r.dir3(sg))
        del rost


def _freigelegt(netz, p, r, loecher, oben, sock_h, zufall, lod, felder_nur=False, flach=0, skala=1.0):
    """Abgeplatzter Putz mit Ziegel darunter: Stellen mit Grund (Spritzwasserzone über dem Sockel, unter
    Fensterbänken, neben Türlaibungen, an Hausecken). Ziegel als einzelne Steine im Verband vor einer Mörtelfläche.
    ``felder_nur``: nur die Stellen planen (für die Putz-Textur, Ziegelfelder um ``skala`` größer), dazu bis ``flach``
    flache Abplatzer."""
    spec = r.w["freigelegt"]
    t = r.d / 2
    by = p["boden_y"]
    kandidaten = []
    for l in loecher:
        o = l["o"]
        if o["art"] in ("fenster", "schaufenster") and l["y0"] > sock_h + 0.6:
            # unter der Fensterbank: Tropfwasser durchfeuchtet den Putz
            kandidaten.append(("unter_fensterbank", (l["s0"] + l["s1"]) / 2 + zufall.u(-0.2, 0.2),
                               l["y0"] - 0.32 - zufall.u(0, 0.12), (l["s1"] - l["s0"]) * zufall.u(0.45, 0.75),
                               zufall.u(0.28, 0.42)))
        if o["art"] in ("tuer", "tor", "durchgang"):
            # neben der Türlaibung: Stöße und Abrieb
            seite = l["s1"] + 0.16 + zufall.u(0.05, 0.2) if zufall.u() > 0.5 else l["s0"] - 0.16 - zufall.u(0.05, 0.2)
            kandidaten.append(("tuerlaibung", seite, by + 0.9 + zufall.u(0, 0.6), zufall.u(0.3, 0.45),
                               zufall.u(0.45, 0.75)))
    for s_e in (r.so[0] + 0.5, r.so[1] - 0.5):
        # Spritzwasserzone über dem Sockel an der Hausecke
        kandidaten.append(("spritzwasser", s_e + zufall.u(-0.25, 0.25), sock_h + 0.2 + zufall.u(0, 0.15),
                           zufall.u(0.5, 0.9), zufall.u(0.25, 0.4)))
        # Ecke oben: Wasser von der Rinne bzw. vom Ortgang
        top = min(oben(r.so[0]), oben(r.so[1]))
        if top - by > 2.6:
            kandidaten.append(("ecke_oben", s_e + zufall.u(-0.15, 0.15), top - 0.75 - zufall.u(0, 0.35),
                               zufall.u(0.35, 0.6), zufall.u(0.3, 0.5)))
    rest = []
    if isinstance(spec, list):
        felder = [("vorgabe", float(f["abstand"]), float(f.get("hoehe", sock_h + 0.4)), float(f.get("breite", 0.7)),
                   float(f.get("hoehe_feld", 0.5))) for f in spec]
    else:
        anzahl = len(kandidaten) if spec in ("auto", True) else int(spec)
        reihenfolge = sorted(range(len(kandidaten)), key=lambda i: zufall.u())
        felder = [kandidaten[i] for i in reihenfolge[:anzahl]]
        rest = [kandidaten[i] for i in reihenfolge[anzahl:]]
    belegt = [(l["s0"] - 0.14, l["s1"] + 0.14, l["y0"] - 0.08, l["y1"] + 0.2) for l in loecher]
    out = []

    def setzen(grund, sc, yc, bw, bh, tief):
        s0, s1 = sc - bw / 2, sc + bw / 2
        y0, y1 = max(yc - bh / 2, sock_h + 0.03), yc + bh / 2
        s0, s1 = max(s0, r.so[0] + 0.08), min(s1, r.so[1] - 0.08)
        y1 = min(y1, min(oben(s0), oben(s1)) - 0.3)
        if s1 - s0 < (0.25 if tief else 0.12) or y1 - y0 < (0.18 if tief else 0.1):
            return
        if any(not (s1 < a or s0 > b or y1 < c or y0 > d) for a, b, c, d in belegt):
            return
        belegt.append((s0, s1, y0, y1))
        out.append({"grund": grund, "s0": s0, "s1": s1, "y0": y0, "y1": y1, "tief": tief})
    for grund, sc, yc, bw, bh in felder:
        k = float(skala) if felder_nur else 1.0
        setzen(grund, sc, yc, bw * k, bh * k, True)
    if felder_nur:
        # flache Abplatzer (nur der Oberputz fehlt) an den übrigen Gründen, kleiner
        for grund, sc, yc, bw, bh in rest[:int(flach)]:
            setzen(grund, sc, yc, bw * 0.55, bh * 0.6, False)
        return out
    for f in out:
        _ziegelfeld(netz, p, r, t, f["s0"], f["s1"], f["y0"], f["y1"], zufall, lod)
    return out


def _ziegelfeld(netz, p, r, t, s0, s1, y0, y1, zufall, lod):
    """Ziegel im Läuferverband innerhalb einer unregelmäßigen Ausbruchkontur (je Schicht eigene Länge)."""
    schicht, stein, fuge = 0.0833, 0.25, 0.012
    mb, mz = _mat(p, "Brick"), _mat(p, "Plaster")
    hint = r.nrm(1)
    cs, cy = (s0 + s1) / 2, (y0 + y1) / 2
    hb, hh = (s1 - s0) / 2, (y1 - y0) / 2
    n = max(2, int((y1 - y0) / schicht))
    yb = cy - n * schicht / 2
    # unregelmäßige Kontur: Ränder als Zufallsweg (Putz bricht entlang der Schichten aus), schräge Grundform
    rl, rr = 0.0, 0.0
    schraeg = zufall.u(-0.35, 0.35)
    for k in range(n):
        ya, ye = yb + k * schicht, yb + (k + 1) * schicht
        rel = ((ya + ye) / 2 - cy) / max(hh, 1e-6)
        form = max(0.0, 1 - abs(rel) ** 1.8) ** 0.6
        rl = 0.6 * rl + zufall.u(-0.09, 0.09)
        rr = 0.6 * rr + zufall.u(-0.09, 0.09)
        mitte = cs + schraeg * rel * hb
        links = mitte - hb * form + rl
        rechts = mitte + hb * form + rr
        if rechts - links < stein * 0.7:
            continue
        # Mörtel hinter der Schicht (etwas weiter als die Steine: ausgebrochener Putzrand)
        netz.flaeche([r.p(links - 0.02, ya, t + 0.004), r.p(rechts + 0.02, ya, t + 0.004),
                      r.p(rechts + 0.02, ye, t + 0.004), r.p(links - 0.02, ye, t + 0.004)], mz, hint,
                     ton=(0.55, 0.53, 0.5))
        # rauer, feuchter Putzrand um die Ausbruchstelle (dunkler, unregelmäßig breit)
        for a, b in ((links - 0.02 - zufall.u(0.03, 0.07), links - 0.02),
                     (rechts + 0.02, rechts + 0.02 + zufall.u(0.03, 0.07))) if lod == 0 else ():
            netz.flaeche([r.p(a, ya, t + 0.002), r.p(b, ya, t + 0.002), r.p(b, ye, t + 0.002), r.p(a, ye, t + 0.002)],
                         mz, hint, ton=(0.8, 0.77, 0.72))
        if lod == 1:
            netz.flaeche([r.p(links, ya + fuge / 2, t + 0.007), r.p(rechts, ya + fuge / 2, t + 0.007),
                          r.p(rechts, ye - fuge / 2, t + 0.007), r.p(links, ye - fuge / 2, t + 0.007)], mb, hint)
            continue
        versatz = (stein / 2) * (k % 2)
        x = cs - math.ceil((cs - links + versatz) / stein) * stein - versatz
        while x < rechts:
            a, b = max(x + fuge / 2, links), min(x + stein - fuge / 2, rechts)
            if b - a > 0.05:
                tt = t + 0.007 + zufall.u(-0.0015, 0.0015)
                rand = min(a - links, rechts - b, ya - yb, (yb + n * schicht) - ye)
                ton = np.array([zufall.u(0.72, 1.0), zufall.u(0.68, 0.95), zufall.u(0.66, 0.9)])
                if rand < 0.05:
                    ton = ton * 0.8          # Schatten der Putzkante
                netz.flaeche([r.p(a, ya + fuge / 2, tt), r.p(b, ya + fuge / 2, tt), r.p(b, ye - fuge / 2, tt),
                              r.p(a, ye - fuge / 2, tt)], mb, hint, ton=tuple(ton))
            x += stein


# ----------------------------------------------------------------------------------------------------------------------
# Fenster, Läden, Fensterbänke, Schaufenster, Markise
# ----------------------------------------------------------------------------------------------------------------------
def _fenster(bau, netz, p, r, l, lod, zufall, fn=None, gn=None):
    """Fenster in der Maueröffnung. ``fn``/``gn``: eigene Netze für Rahmen/Sprossen und Scheibe (``scheiben: klar``,
    Knoten ``Window_<nn>`` und ``Window_<nn>/Glass``); ohne sie landet alles in ``netz`` (Body, alte Form)."""
    o = l["o"]
    klar = gn is not None
    rn = fn if fn is not None else netz
    s0, s1, y0, y1 = l["s0"], l["s1"], l["y0"], l["y1"]
    t_out, t_in = r.d / 2 + l["fasche"], -r.d / 2
    A = np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)])
    glas_mat = _mat(p, "Glass" if (klar and lod == 0) else "GlassDark")
    if klar and lod == 0:
        bau.durchsichtig[glas_mat] = DURCHSICHTIG["Glass"]
    schau = o["art"] == "schaufenster"
    rahmen_mat = _mat(p, o.get("rahmen") or "Wood")
    if lod == 1:
        # Fernstufe: Öffnung beidseitig mit dunkler Fläche geschlossen (ohne Laibung); bei klar im Glass-Knoten
        ziel = gn if (klar and o.get("glas") != "fehlt") else rn
        for t, sg in ((r.d / 2 + 0.006, 1), (-r.d / 2 - 0.006, -1)):
            ziel.flaeche([r.p(s0, y0, t), r.p(s1, y0, t), r.p(s1, y1, t), r.p(s0, y1, t)], glas_mat, r.nrm(sg))
    else:
        tf = r.d / 2 - (0.10 if not schau else 0.06)     # Rahmenebene (außen bündig mit tf)
        rt = 0.07
        rb = 0.06 if not schau else 0.05
        tm = tf - rt / 2

        def kasten(a, b, c, d, t0, t1, mat, ohne=(), ton=None, ziel=None):
            m = r.p((a + b) / 2, (c + d) / 2, (t0 + t1) / 2)
            (ziel or netz).quader(m, A, [(b - a) / 2, (d - c) / 2, (t1 - t0) / 2], mat, ohne=ohne, ton=ton)
        # Blendrahmen
        kasten(s0, s0 + rb, y0, y1, tf - rt, tf, rahmen_mat, ("-u",), ziel=rn)
        kasten(s1 - rb, s1, y0, y1, tf - rt, tf, rahmen_mat, ("+u",), ziel=rn)
        kasten(s0 + rb, s1 - rb, y1 - rb, y1, tf - rt, tf, rahmen_mat, ("+v",), ziel=rn)
        kasten(s0 + rb, s1 - rb, y0, y0 + rb, tf - rt, tf, rahmen_mat, ("-v",), ziel=rn)
        # Sprossen
        nv, nh = (o.get("sprossen") or [0, 0]) + [0, 0][:max(0, 2 - len(o.get("sprossen") or []))]
        sb = 0.035
        for k in range(int(nv)):
            sx = s0 + rb + (s1 - s0 - 2 * rb) * (k + 1) / (nv + 1)
            kasten(sx - sb / 2, sx + sb / 2, y0 + rb, y1 - rb, tm - 0.02, tm + 0.02, rahmen_mat, ("-v", "+v"), ziel=rn)
        for k in range(int(nh)):
            sy = y0 + rb + (y1 - y0 - 2 * rb) * (k + 1) / (nh + 1)
            # zwischen den senkrechten Sprossen teilen (keine Durchdringung)
            xs = [s0 + rb] + [s0 + rb + (s1 - s0 - 2 * rb) * (j + 1) / (nv + 1) for j in range(int(nv))] + [s1 - rb]
            for j in range(len(xs) - 1):
                a = xs[j] + (sb / 2 if j > 0 else 0)
                b = xs[j + 1] - (sb / 2 if j < len(xs) - 2 else 0)
                kasten(a, b, sy - sb / 2, sy + sb / 2, tm - 0.02, tm + 0.02, rahmen_mat, ("-u", "+u"), ziel=rn)
        if o.get("glas") != "fehlt" and klar:
            # EINE Scheibenfläche je Feld zwischen den Sprossen, durchsichtig mit Randschmutz
            xs = [s0 + rb] + [s0 + rb + (s1 - s0 - 2 * rb) * (j + 1) / (nv + 1) for j in range(int(nv))] + [s1 - rb]
            ys = [y0 + rb] + [y0 + rb + (y1 - y0 - 2 * rb) * (j + 1) / (nh + 1) for j in range(int(nh))] + [y1 - rb]
            felder = [(xs[i] + (sb / 2 if i > 0 else 0), xs[i + 1] - (sb / 2 if i < len(xs) - 2 else 0),
                       ys[j] + (sb / 2 if j > 0 else 0), ys[j + 1] - (sb / 2 if j < len(ys) - 2 else 0))
                      for j in range(len(ys) - 1) for i in range(len(xs) - 1)]
            sprung = int(zufall.u(0, len(felder))) if o.get("glas") == "gesprungen" else -1
            for k, (a, b, c, d) in enumerate(felder):
                _scheibe_klar(gn, r, a, b, c, d, tm, glas_mat, zufall, gesprungen=(k == sprung))
            bau.scheiben.append({"oeffnung": o["index"], "felder": felder, "t": tm, "wand": r})
        elif o.get("glas") != "fehlt":
            # Glas (zwei Seiten, alte Form)
            _glas(netz, r, s0 + rb, s1 - rb, y0 + rb, y1 - rb, tm, glas_mat, o.get("glas") == "gesprungen", zufall)
        # Fensterbank außen (Beton bzw. Blech beim Schaufenster), innen (Holz)
        if o.get("fensterbank", True) and y0 > p["boden_y"] + 0.05:
            vor = 0.05
            fb_mat = _mat(p, "Concrete") if not schau else _mat(p, "SteelDark")
            dick = 0.05 if not schau else 0.02
            e = {}
            for i, s in ((-1, s0 - 0.04), (1, s1 + 0.04)):
                for j, y in ((-1, y0 - dick), (1, y0 + 0.022)):
                    for k, t in ((-1, tf - rt), (1, t_out + vor)):
                        yy = y - (0.014 if (j > 0 and k > 0) else 0.0)   # Gefälle nach außen
                        e[(i, j, k)] = r.p(s, yy, t)
            netz.koerper8(e, fb_mat, achsen=A)
            tw = r.d / 2 + l["fasche"] + 0.001
            yt = y0 - dick - 0.002
            bau.tropfkanten_schwach.append((r.p(s0 - 0.04, yt, tw), r.p(s1 + 0.04, yt, tw)))
            for se in (s0 - 0.04, s1 + 0.04):     # Schmutznasen an den Enden der Fensterbank
                bau.tropfkanten.append((r.p(se - 0.06, yt, tw), r.p(se + 0.06, yt, tw)))
            if not schau:
                kasten(s0 - 0.03, s1 + 0.03, y0, y0 + 0.025, t_in - 0.03, tf - rt, _mat(p, "Wood"), ("+w",),
                       ton=(0.8, 0.75, 0.7))
    # Läden (mit ``laeden_gelenk`` als eigene Knoten am Fensterknoten, siehe _laeden_knoten)
    if o.get("laeden") not in (None, "keine") and not schau and not (p["laeden_gelenk"] and klar):
        _laeden(netz, p, r, l, lod, zufall)
    if schau and o.get("auslage"):
        tief = float(o["auslage"])
        A2 = A
        m = r.p((s0 + s1) / 2, (p["boden_y"] + y0 - 0.02) / 2, t_in - tief / 2)
        netz.quader(m, A2, [(s1 - s0) / 2 - 0.05, (y0 - 0.02 - p["boden_y"]) / 2, tief / 2], _mat(p, "Wood"),
                    ohne=("+w", "-v"), ton=(0.7, 0.66, 0.6))
    if o.get("markise"):
        _markise(netz, p, r, l, lod, zufall)


def _glas(netz, r, s0, s1, y0, y1, t, mat, gesprungen, zufall):
    """Scheibe als zwei Flächen (außen/innen). Gesprungen: Scherben um einen Bruchpunkt, leicht verkippt, eine fehlt."""
    if not gesprungen:
        for dt, sg in ((0.003, 1), (-0.003, -1)):
            netz.flaeche([r.p(s0, y0, t + dt), r.p(s1, y0, t + dt), r.p(s1, y1, t + dt), r.p(s0, y1, t + dt)], mat,
                         r.nrm(sg))
        return
    cs, cy = s0 + (s1 - s0) * zufall.u(0.3, 0.7), y0 + (y1 - y0) * zufall.u(0.35, 0.75)
    rand = [(s0, y0), (s1, y0), (s1, y1), (s0, y1)]
    pkte = []
    for i in range(4):
        a, b = rand[i], rand[(i + 1) % 4]
        for k in range(3):
            f = (k + zufall.u(0.1, 0.9)) / 3 if k else 0.0
            pkte.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
    fehlt = int(zufall.u(0, len(pkte)))
    dt = 0.003
    for i in range(len(pkte)):
        if i == fehlt:
            continue
        a, b = pkte[i], pkte[(i + 1) % len(pkte)]
        kipp = zufall.u(-0.004, 0.004)
        vorn = [r.p(cs, cy, t + dt), r.p(a[0], a[1], t + dt + kipp), r.p(b[0], b[1], t + dt + kipp)]
        hinten = [r.p(cs, cy, t - dt), r.p(a[0], a[1], t - dt + kipp), r.p(b[0], b[1], t - dt + kipp)]
        netz.flaeche(vorn, mat, r.nrm(1))
        netz.flaeche(hinten, mat, r.nrm(-1))
        mitte = (sum(vorn) + sum(hinten)) / 6
        for k in range(3):        # Bruchkanten: Scherbe ist ein dünner geschlossener Körper
            q = [vorn[k], vorn[(k + 1) % 3], hinten[(k + 1) % 3], hinten[k]]
            netz.flaeche(q, mat, np.mean(q, 0) - mitte)


def _glas_ton(f_rand, unten, zufall):
    """COLOR_0 (Farbe, Alpha) einer Scheibenecke: f_rand 0 = Feldmitte, 1 = am Rahmen; unten sammelt sich mehr Schmutz."""
    a_rand = GLAS_ALPHA["rand_unten"] if unten else GLAS_ALPHA["rand_oben"]
    a_rand = min(1.0, a_rand * zufall.u(0.88, 1.05))
    a = GLAS_ALPHA["klar"] + (a_rand - GLAS_ALPHA["klar"]) * f_rand
    c = np.ones(3) + (np.asarray(GLAS_SCHMUTZ) - 1.0) * f_rand * (1.0 if unten else 0.7)
    return c, a


def _scheibe_klar(netz, r, s0, s1, y0, y1, t, mat, zufall, gesprungen=False):
    """EINE dünne Scheibenfläche (Ebene t, Normale nach außen; Material doubleSided + BLEND). Rand als Ring mit
    COLOR_0-Schmutz (unten stärker), Mitte klar. Gesprungen: Scherbenfächer um einen Bruchpunkt, jede Scherbe
    durchsichtig, darüber helle Sprunglinien (2 mm vor der Scheibe)."""
    hint = r.nrm(1)
    rand = min(GLAS_RAND, 0.3 * (s1 - s0), 0.3 * (y1 - y0))
    if not gesprungen:
        aussen = [(s0, y0), (s1, y0), (s1, y1), (s0, y1)]
        innen = [(s0 + rand, y0 + rand), (s1 - rand, y0 + rand), (s1 - rand, y1 - rand), (s0 + rand, y1 - rand)]
        ta = [_glas_ton(1.0, q[1] < (y0 + y1) / 2, zufall) for q in aussen]
        ti = [_glas_ton(0.0, False, zufall) for _ in innen]
        for i in range(4):
            j = (i + 1) % 4
            pts = [aussen[i], aussen[j], innen[j], innen[i]]
            tt = [ta[i], ta[j], ti[j], ti[i]]
            netz.flaeche([r.p(q[0], q[1], t) for q in pts], mat, hint, toene=[x[0] for x in tt],
                         alpha=[x[1] for x in tt])
        netz.flaeche([r.p(q[0], q[1], t) for q in innen], mat, hint, toene=[x[0] for x in ti],
                     alpha=[x[1] for x in ti])
        return
    cs, cy = s0 + (s1 - s0) * zufall.u(0.3, 0.7), y0 + (y1 - y0) * zufall.u(0.35, 0.7)
    eck = [(s0, y0), (s1, y0), (s1, y1), (s0, y1)]
    pkte = []
    for i in range(4):
        a, b = eck[i], eck[(i + 1) % 4]
        for k in range(2):
            f = (k + zufall.u(0.15, 0.85)) / 2 if k else 0.0
            pkte.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))

    def ton(q):
        d = min(q[0] - s0, s1 - q[0], q[1] - y0, y1 - q[1])
        return _glas_ton(float(np.clip(1.0 - d / max(rand, 1e-6), 0, 1)), q[1] < (y0 + y1) / 2, zufall)
    tc = _glas_ton(0.0, False, zufall)
    for i in range(len(pkte)):
        a, b = pkte[i], pkte[(i + 1) % len(pkte)]
        tq = [tc, ton(a), ton(b)]
        netz.flaeche([r.p(cs, cy, t), r.p(a[0], a[1], t), r.p(b[0], b[1], t)], mat, hint,
                     toene=[x[0] for x in tq], alpha=[x[1] for x in tq])
    # Sprunglinien: schmale helle Streifen vom Bruchpunkt zu den Scherbenecken, dazu ein kurzer Ring
    w, dt = 0.004, 0.002
    hell = (0.95, 0.97, 0.98)
    for a in pkte:
        v = np.array([a[0] - cs, a[1] - cy])
        lg = float(np.linalg.norm(v))
        if lg < 1e-6:
            continue
        q = np.array([-v[1], v[0]]) / lg * w / 2
        pts = [(cs + q[0], cy + q[1]), (a[0] + q[0], a[1] + q[1]), (a[0] - q[0], a[1] - q[1]), (cs - q[0], cy - q[1])]
        netz.flaeche([r.p(x, y, t + dt) for x, y in pts], mat, hint, ton=hell, alpha=GLAS_ALPHA["sprung"])
    rad = 0.35 * min(s1 - s0, y1 - y0)
    for i in range(len(pkte)):
        if i % 2:
            continue
        w0 = math.atan2(pkte[i][1] - cy, pkte[i][0] - cs)
        w1 = math.atan2(pkte[(i + 1) % len(pkte)][1] - cy, pkte[(i + 1) % len(pkte)][0] - cs)
        if w1 < w0:
            w1 += 2 * math.pi
        if w1 - w0 > math.pi:
            continue
        r0, r1 = rad * zufall.u(0.8, 1.1), rad * zufall.u(0.8, 1.1)
        p0 = (cs + r0 * math.cos(w0), cy + r0 * math.sin(w0))
        p1 = (cs + r1 * math.cos(w1), cy + r1 * math.sin(w1))
        v = np.array([p1[0] - p0[0], p1[1] - p0[1]])
        lg = float(np.linalg.norm(v))
        if lg < 1e-6:
            continue
        q = np.array([-v[1], v[0]]) / lg * w / 2
        pts = [(p0[0] + q[0], p0[1] + q[1]), (p1[0] + q[0], p1[1] + q[1]), (p1[0] - q[0], p1[1] - q[1]),
               (p0[0] - q[0], p0[1] - q[1])]
        netz.flaeche([r.p(x, y, t + dt) for x, y in pts], mat, hint, ton=hell, alpha=GLAS_ALPHA["sprung"])


def _glas_bruch(netz, r, felder, t, mat, zufall):
    """Randreste einer zerbrochenen Scheibe (für ``Glass_Broken``): je Feld an jeder Kante 2–3 spitze Scherben,
    die im Rahmen stecken. Eine Fläche je Scherbe (doubleSided)."""
    hint = r.nrm(1)
    for (s0, s1, y0, y1) in felder:
        eck = [(s0, y0), (s1, y0), (s1, y1), (s0, y1)]
        for i in range(4):
            a, b = np.array(eck[i]), np.array(eck[(i + 1) % 4])
            lg = float(np.linalg.norm(b - a))
            innen = np.array([(s0 + s1) / 2, (y0 + y1) / 2]) - (a + b) / 2
            innen = innen / max(float(np.linalg.norm(innen)), 1e-9)
            n = 2 if lg < 0.5 else 3
            for k in range(n):
                f0, f1 = k / n, (k + 1) / n
                q0, q1 = a + (b - a) * f0, a + (b - a) * f1
                spitze = a + (b - a) * zufall.u(f0 + 0.2 / n, f1 - 0.2 / n) + innen * zufall.u(0.04, 0.16) * min(
                    1.0, lg)
                pts = [q0, q1, spitze]
                tq = [_glas_ton(1.0, q[1] < (y0 + y1) / 2, zufall) for q in pts[:2]] + [_glas_ton(0.4, False, zufall)]
                netz.flaeche([r.p(x, y, t) for x, y in pts], mat, hint, toene=[x[0] for x in tq],
                             alpha=[x[1] for x in tq])


def _fenster_knoten(bau, body, p, r, l, lod, kinder, nr):
    """Fenster als eigener Knoten ``Window_<nn>`` (Ursprung: Öffnungsmitte auf der Wandachse; Rahmen und Sprossen)
    mit Kind ``Glass`` (Scheibe, getrennt schaltbar) und auf Wunsch ``Glass_Broken`` (Randreste, versteckt).
    Fensterbänke und Läden bleiben im Body. Gibt die Knotenpfade zurück."""
    o = l["o"]
    fn, gn = Netz(), Netz()
    n_vorher = len(bau.scheiben)
    _fenster(bau, body, p, r, l, lod, _Zufall(p["seed"] * 101 + o["index"]), fn=fn, gn=gn)
    mitte = r.p(float(o["abstand"]), (l["y0"] + l["y1"]) / 2, 0.0)
    fn.verschieben(mitte)
    gn.verschieben(mitte)
    name = f"Window_{nr:02d}"
    ex = {"baustein": "gebaeude", "teil": "fenster", "oeffnung": o["index"], "glas": o.get("glas", "heil"),
          "breite": float(o["breite"]), "hoehe": float(o["hoehe"]), "bruestung": float(o["bruestung"])}
    win = Knoten(name, fn if fn.dreiecke() else None, t=mitte.tolist(), extras={"knetomati": ex})
    pfade = {"fenster": f"Body/{name}"}
    if o.get("glas") != "fehlt":
        bruch = bool(p["glas_bruch"])
        win.kinder.append(Knoten("Glass", gn, extras={"knetomati": {
            "baustein": "gebaeude", "teil": "scheibe", "schaltbar": True, "oeffnung": o["index"],
            "bruch_knoten": "Glass_Broken" if bruch else None}}))
        pfade["glas"] = f"Body/{name}/Glass"
        if bruch:
            bn = Netz()
            if lod == 0 and len(bau.scheiben) > n_vorher:
                sc = bau.scheiben[-1]
                _glas_bruch(bn, r, sc["felder"], sc["t"], _mat(p, "Glass"), _Zufall(p["seed"] * 211 + o["index"]))
                bn.verschieben(mitte)
            win.kinder.append(Knoten("Glass_Broken", bn if bn.dreiecke() else None, sichtbar=False, extras={
                "knetomati": {"baustein": "gebaeude", "teil": "scheibe_bruch", "oeffnung": o["index"],
                              "ersetzt": "Glass"}}))
            pfade["bruch"] = f"Body/{name}/Glass_Broken"
    if p["laeden_gelenk"] and o.get("laeden") not in (None, "keine") and o["art"] == "fenster":
        lk = _laeden_knoten(bau, body, p, r, l, lod, _Zufall(p["seed"] * 307 + o["index"]), mitte, name)
        win.kinder += lk
        pfade["laeden"] = [f"Body/{name}/{k.name}" for k in lk]
    kinder.append(win)
    return pfade


LADEN_STELLUNGEN = {"offen": [172, 172], "zu": [0, 0], "halb": [78, 96], "versetzt": [172, 88],
                    "einer": [170, None], "gemischt": [0, 84]}


def _laeden_knoten(bau, body, p, r, l, lod, zufall, mitte, fenster):
    """Klappläden als Knoten ``Laden_L`` / ``Laden_R`` (von außen gesehen) unter dem Fensterknoten. Drehpunkt auf
    der Scharnierachse vor der Wand (Kloben), geschlossen decken beide Läden die Öffnung (je 4 cm Anschlag).
    ``laeden``: offen | zu | halb | versetzt | einer | gemischt oder ``laeden_winkel`` [links, rechts] (Grad nach
    außen, None = Laden fehlt); ``laeden_offen`` [links, rechts]: größter Öffnungswinkel (Standard 172°)."""
    import bausteine_gebaeude_dach as GD
    o = l["o"]
    s0, s1, y0, y1 = l["s0"], l["s1"], l["y0"], l["y1"]
    winkel = o.get("laeden_winkel") or LADEN_STELLUNGEN.get(o["laeden"], [172, 172])
    offen_max = o.get("laeden_offen") or [GD.LADEN_WINKEL["offen"]] * 2
    anschlag, dick = 0.04, 0.032
    bl = (s1 - s0) / 2 + anschlag - 0.004
    yb, ye = y0 + 0.03, y1 + 0.025
    h = ye - yb
    t_face = r.d / 2 + l["fasche"]
    t_ach = t_face + 0.03 + dick                     # Leisten und Bänder liegen zwischen Laden und Wand
    vorwaerts = -r.nrm(1)
    rechts = np.cross(vorwaerts, np.array([0, 1.0, 0]))
    holz, eisen = _mat(p, "Wood"), _mat(p, "SteelDark")
    out = []
    for seite, (sh, sg) in enumerate(((s0 - anschlag, +1), (s1 + anschlag, -1))):
        wi = winkel[seite]
        if wi is None:
            continue
        ex = r.dir3(sg)
        ey = np.array([0, 1.0, 0])
        ez = np.cross(ex, ey)
        vz = 1.0 if np.dot(ez, r.nrm(1)) > 0 else -1.0
        R = np.array([ex, ey, ez]).T
        q_rahmen = _quat_aus_matrix(R)

        def rot(phi):
            return [round(float(x), 6) for x in _quat_mal(q_rahmen, _quat_y(-vz * math.radians(phi)))]
        gelenk = r.p(sh, yb, t_ach)
        name = "Laden_L" if np.dot(r.dir3(-sg), rechts) < 0 else "Laden_R"
        nz = Netz()
        GD.laden_netz(nz, holz, eisen, bl, h, dick, vz, lod, zufall, sg)
        om = float(offen_max[seite] if offen_max[seite] is not None else GD.LADEN_WINKEL["offen"])
        stufen = {"zu": 0.0, "halb": GD.LADEN_WINKEL["halb"], "offen": om}
        stellung = min(stufen, key=lambda k: abs(stufen[k] - float(wi)))
        th_c = -vz * float(wi)
        th_o = -vz * om
        grenzen = sorted([-th_c, th_o - th_c])
        welt_gelenk = gelenk
        kn = Knoten(name, nz, t=(gelenk - mitte).tolist(), r=rot(float(wi)), extras={"knetomati": {
            "baustein": "gebaeude", "teil": "laden", "fenster": fenster, "seite": name[-1],
            "winkel": {k: round(v, 2) for k, v in stufen.items()}, "winkel_aktuell": round(float(wi), 2),
            "stellung": stellung if abs(stufen[stellung] - float(wi)) < 12 else "frei",
            "rotation": {k: rot(v) for k, v in stufen.items()},
            "hinweis": "winkel = Öffnung nach außen in Grad ab geschlossen; rotation = Knotenrotation je Stellung",
            "beweglich": {"art": "scharnier", "achse": [0.0, 1.0, 0.0], "gelenk": f"{fenster}_{name}",
                          "punkt": [round(float(x), 5) for x in welt_gelenk],
                          "grenzen": [round(grenzen[0], 3), round(grenzen[1], 3)]}}})
        out.append(kn)
        # Kloben (Wandhaken) an der Wand, nur LOD0, im Body
        if lod == 0:
            A = np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)])
            for y in (yb + 0.16, ye - 0.2):
                m = r.p(sh, y, (t_face - 0.01 + t_ach) / 2)
                body.quader(m, A, [0.012, 0.014, (t_ach - t_face + 0.01) / 2], eisen, ohne=("-w", "-v"),
                            ton=(0.55, 0.5, 0.45))
    return out


def _laeden(netz, p, r, l, lod, zufall):
    """Fensterläden aus Brettern, am Außenrand angeschlagen. offen = flach an der Wand, versetzt = einer offen,
    einer halb offen und schief (Scharnier ausgerissen), einer = ein Laden fehlt, zu = geschlossen."""
    o = l["o"]
    art = o["laeden"]
    s0, s1, y0, y1 = l["s0"], l["s1"], l["y0"], l["y1"]
    bl = (s1 - s0) / 2
    dick = 0.03
    t_wand = r.d / 2 + l["fasche"] + 0.01
    mat = _mat(p, "Wood")
    winkel = o.get("laeden_winkel")
    if winkel is None:
        winkel = {"offen": [175, 175], "zu": [0, 0], "versetzt": [172, 115], "einer": [170, None]}.get(art, [175, 175])
    schief = [0.0, 0.0]
    if art == "versetzt":
        schief = [0.0, zufall.u(3.0, 6.0)]
    for seite, (sh, sg) in enumerate(((s0, -1), (s1, +1))):
        wi = winkel[seite]
        if wi is None:
            continue
        phi = math.radians(wi)
        # Scharnier am Außenrand der Öffnung, Laden zeigt geschlossen zur Mitte (−sg), öffnet nach außen (+t)
        ex = r.dir3(-sg)                 # Richtung zur Mitte
        en = r.nrm(1)
        richtung = math.cos(phi) * ex + math.sin(phi) * en
        dick_r = -math.sin(phi) * ex + math.cos(phi) * en
        if math.cos(phi) < 0:            # offen: Dicke zur Wand hin nicht in die Wand
            dick_r = -dick_r
        haengen = math.radians(schief[seite])
        dy = 0.0 if not schief[seite] else -0.04
        bretter = 3 if lod == 0 else 1
        gelenk = r.p(sh, 0.0, t_wand)
        for k in range(bretter):
            a = bl * k / bretter + (0.004 if lod == 0 else 0)
            b = bl * (k + 1) / bretter - (0.004 if lod == 0 else 0)
            e = {}
            for i, x in ((-1, a), (1, b)):
                for j, y in ((-1, y0 + 0.01), (1, y1 - 0.01)):
                    for kk, d in ((-1, 0.0), (1, dick)):
                        yy = y + dy - math.sin(haengen) * x
                        e[(i, j, kk)] = gelenk + richtung * x + np.array([0, yy, 0]) + dick_r * d
            netz.koerper8(e, mat, ton=(0.62, 0.72, 0.6) if lod == 0 else (0.62, 0.72, 0.6))


def _markise(netz, p, r, l, lod, zufall):
    """Markise: Stoffbahn zwischen Wandleiste und Vorderstange, weich durchhängend, mit Volant (welliger Saum)."""
    m = {"tiefe": 1.2, "neigung": 20.0, "durchhang": 0.06, "volant": 0.22, "ueber": 0.25, "breite_extra": 0.25}
    m.update(l["o"]["markise"] if isinstance(l["o"]["markise"], dict) else {})
    s0, s1 = l["s0"] - m["breite_extra"], l["s1"] + m["breite_extra"]
    yw = l["y1"] + m["ueber"] + 0.16
    t0 = r.d / 2 + l["fasche"] + 0.06
    neig = math.radians(m["neigung"])
    tv = t0 + m["tiefe"] * math.cos(neig)
    yv = yw - m["tiefe"] * math.sin(neig)
    A = np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)])
    stahl = _mat(p, "SteelDark")
    netz.quader(r.p((s0 + s1) / 2, yw, r.d / 2 + l["fasche"] + 0.03), A, [(s1 - s0) / 2, 0.04, 0.03], stahl,
                ohne=("-w",))
    netz.quader(r.p((s0 + s1) / 2, yv, tv), A, [(s1 - s0) / 2, 0.02, 0.02], stahl)
    for s in (s0 + 0.05, s1 - 0.05):        # Arme
        a, b = r.p(s, yw - 0.05, t0), r.p(s, yv - 0.02, tv)
        d = b - a
        L = np.linalg.norm(d)
        ax = np.array([d / L, np.cross(d / L, r.dir3()), r.dir3()])
        if ax[1][1] < 0:
            ax[1] = -ax[1]
        netz.quader((a + b) / 2, ax, [L / 2, 0.015, 0.015], stahl)
    nu, nv = (12, 5) if lod == 0 else (3, 2)
    stoff = _mat(p, "Fabric")
    P = np.zeros((nu + 1, nv + 1, 3))
    for i in range(nu + 1):
        fu = i / nu
        for j in range(nv + 1):
            fv = j / nv
            s = s0 + (s1 - s0) * fu
            t = t0 + (tv - t0) * fv
            y = yw + (yv - yw) * fv - m["durchhang"] * math.sin(math.pi * fv) * (0.6 + 0.4 * math.sin(math.pi * fu))
            y -= 0.012 * math.sin(fu * math.pi * (nu / 2)) * math.sin(math.pi * fv)
            P[i, j] = r.p(s, y + 0.02, t)
    for dy, sg in ((0.003, 1), (-0.003, -1)):
        for i in range(nu):
            for j in range(nv):
                q = [P[i, j], P[i + 1, j], P[i + 1, j + 1], P[i, j + 1]]
                q = [x + np.array([0, dy, 0]) for x in q]
                for tri in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                    netz.flaeche(tri, stoff, np.array([0, sg, 0.0]))
    # Volant: welliger Saum vorn
    n = nu * 2 if lod == 0 else 2
    for i in range(n):
        fa, fb = i / n, (i + 1) / n
        a = r.p(s0 + (s1 - s0) * fa, yv + 0.01, tv + 0.025)
        b = r.p(s0 + (s1 - s0) * fb, yv + 0.01, tv + 0.025)
        tief_a = m["volant"] * (1 - 0.18 * (i % 2))
        tief_b = m["volant"] * (1 - 0.18 * ((i + 1) % 2))
        for dt, sg in ((0.003, 1), (-0.003, -1)):
            off = r.nrm(1) * dt
            netz.flaeche([a + off, b + off, b + off - np.array([0, tief_b, 0]), a + off - np.array([0, tief_a, 0])],
                         stoff, r.nrm(sg))


# ----------------------------------------------------------------------------------------------------------------------
# Türen, Tore, Rolltore
# ----------------------------------------------------------------------------------------------------------------------
def _tuer(bau, netz, p, r, l, lod, body_kinder, idx):
    o = l["o"]
    b, h = float(o["breite"]), float(o["hoehe"])
    by = p["boden_y"] + float(o["bruestung"])
    sm = float(o["abstand"])
    cs0, cs1 = sm - b / 2, sm + b / 2         # lichte Kanten
    t_in, t_out = -r.d / 2, r.d / 2
    A = np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)])
    zb = l["s1"] - cs1                         # Zargenbreite
    zmat = _mat(p, o.get("zarge") or "Wood")
    if o.get("zarge") and lod == 0:
        # Futterzarge über die ganze Laibung (Rückseiten zur Wand weggelassen)
        tz0, tz1 = t_in, t_out + l["fasche"]
        for a, c in ((l["s0"], cs0), (cs1, l["s1"])):
            m = r.p((a + c) / 2, (by + by + h) / 2, (tz0 + tz1) / 2)
            netz.quader(m, A, [(c - a) / 2, h / 2, (tz1 - tz0) / 2], zmat,
                        ohne=("-u" if a == l["s0"] else "+u", "-v"), ton=(0.7, 0.66, 0.62))
        m = r.p(sm, by + h + zb / 2, (tz0 + tz1) / 2)
        netz.quader(m, A, [(l["s1"] - l["s0"]) / 2, zb / 2, (tz1 - tz0) / 2], zmat, ohne=("+v",),
                    ton=(0.7, 0.66, 0.62))
    elif o.get("zarge"):
        # LOD1: Laibungen sind schon da (Wand), Zarge entfällt
        pass
    # Flügel
    n = int(o.get("fluegel", 1))
    offen = float(o.get("offen", 0.0))
    th = 0.045 if o["art"] == "tuer" else 0.06
    gruppe = Knoten(f"{'Tuer' if o['art'] == 'tuer' else 'Tor'}_{idx}", extras={"knetomati": {
        "baustein": "gebaeude", "teil": o["art"], "oeffnung": o["index"], "lichte_breite": b, "lichte_hoehe": h}})
    if n == 2:
        fluegel = [(cs0, +1, b / 2 - 0.002), (cs1, -1, b / 2 - 0.002)]
    else:
        links = o.get("anschlag", "links") == "links"
        fluegel = [(cs0, +1, b - 0.004)] if links else [(cs1, -1, b - 0.004)]
    for k, (sh, sg, bw) in enumerate(fluegel):
        ex = r.dir3(sg)                    # vom Scharnier zur Mitte
        ey = np.array([0, 1.0, 0])
        ez = np.cross(ex, ey)              # rechtshändig
        vz = 1.0 if np.dot(ez, r.nrm(1)) > 0 else -1.0     # +t in lokalen z
        R = np.array([ex, ey, ez]).T
        theta = vz * math.radians(offen)   # nach innen: x dreht Richtung −t
        q = _quat_mal(_quat_aus_matrix(R), _quat_y(theta))
        gelenk = r.p(sh, by, t_in)
        netz_f = Netz()
        _tuerblatt(netz_f, p, o, bw, h - 0.005, th, vz, lod, sg)
        name = f"{gruppe.name}_{'L' if sg > 0 else 'R'}" if n == 2 else f"{gruppe.name}_Blatt"
        grenzen = sorted([-math.degrees(theta), vz * 105.0 - math.degrees(theta)])
        kn = Knoten(name, netz_f, t=gelenk.tolist(), r=q, extras={"knetomati": {
            "baustein": "gebaeude", "teil": "tuerblatt",
            "beweglich": {"art": "scharnier", "achse": [0.0, 1.0, 0.0], "punkt": [round(float(x), 5) for x in gelenk],
                          "grenzen": [round(grenzen[0], 3), round(grenzen[1], 3)]},
            "offen_grad": offen}})
        gruppe.kinder.append(kn)
        # Griff (für Abrieb): Lage im Weltraum
        M = _matrix(kn.t, kn.r)
        for zz in (-0.02, th + 0.02):
            g_lok = np.array([bw - 0.08, 1.05, vz * zz, 1.0])
            g = (M @ g_lok)[:3]
            bau.griffe.append((float(g[0]), float(g[1]), float(g[2]), 0.18))
    body_kinder.append(gruppe)
    return f"Body/{gruppe.name}"


def _tuerblatt(netz, p, o, bw, h, th, vz, lod, sg):
    """Türblatt im Gelenkraum: x vom Scharnier zur Mitte, y oben, z quer (vz·z = außen)."""
    mat = _mat(p, o.get("blatt") or "Wood")
    A = np.eye(3)

    def kasten(x0, x1, y0, y1, z0, z1, m, ohne=(), ton=None):
        z0, z1 = sorted((vz * z0, vz * z1))
        netz.quader([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2], A, [(x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2],
                    m, ohne=ohne, ton=ton)
    if o["art"] == "tor" and lod == 0:
        # Tor aus senkrechten Brettern mit zwei Riegeln innen
        n = max(3, int(bw / 0.16))
        for k in range(n):
            a, b = bw * k / n + 0.003, bw * (k + 1) / n - 0.003
            kasten(a, b, 0.02, h, 0.0, th, mat, ton=(0.85 + 0.15 * ((k * 7) % 3) / 2,) * 3)
        for y in (0.4, h - 0.4):
            kasten(0.05, bw - 0.05, y - 0.08, y + 0.08, -0.03, 0.0, mat, ton=(0.7, 0.7, 0.7))
        return
    kasten(0.0, bw, 0.01, h, 0.0, th, mat, ton=(0.82, 0.78, 0.72))
    if lod == 1:
        return
    # Füllungen als flache Felder auf beiden Seiten
    for z0, z1 in ((th, th + 0.006), (-0.006, 0.0)):
        for y0, y1 in ((0.15, h * 0.42), (h * 0.5, h - 0.15)):
            kasten(0.1, bw - 0.1, y0, y1, z0, z1, mat, ton=(0.62, 0.58, 0.52))
    stahl = _mat(p, "Steel")
    for z0, z1, z2 in ((th, th + 0.05, th + 0.065), (0.0, -0.05, -0.065)):
        kasten(bw - 0.1, bw - 0.06, 1.0, 1.1, min(z0, z1), max(z0, z1), stahl)            # Rosette/Hals
        kasten(bw - 0.22, bw - 0.06, 1.035, 1.065, min(z1, z2), max(z1, z2), stahl)       # Drücker
    # Bänder (Scharniere)
    for y in (0.25, h - 0.3):
        kasten(-0.01, 0.05, y, y + 0.12, -0.012, 0.0, _mat(p, "SteelDark"))


def _rolltor(bau, netz, p, r, l, lod, body_kinder, idx):
    o = l["o"]
    b, h = float(o["breite"]), float(o["hoehe"])
    by = p["boden_y"]
    sm = float(o["abstand"])
    t_in = -r.d / 2
    A = np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)])
    stahl, dunkel = _mat(p, "Steel"), _mat(p, "SteelDark")
    # Kasten innen über der Öffnung, Führungsschienen links/rechts
    kt = 0.34
    netz.quader(r.p(sm, by + h + 0.2, t_in - kt / 2), A, [b / 2 + 0.1, 0.2, kt / 2], dunkel, ohne=("+w",))
    for s in (sm - b / 2 - 0.04, sm + b / 2 + 0.04):
        netz.quader(r.p(s, by + h / 2, t_in - 0.05), A, [0.04, h / 2, 0.05], dunkel, ohne=("+w",))
    offen = float(np.clip(o.get("offen", 0.0), 0, 1))
    unterkante = by + h * offen
    panzer = Netz()
    gruppe = Knoten(f"Rolltor_{idx}", extras={"knetomati": {"baustein": "gebaeude", "teil": "rolltor",
                                                            "oeffnung": o["index"], "offen": offen}})
    tp = t_in - 0.05
    lam = 0.1 if lod == 0 else (h + 0.2)
    ys = list(np.arange(unterkante, by + h + 0.15, lam)) + [by + h + 0.15]
    ys = sorted(set(round(y, 4) for y in ys))
    for j in range(len(ys) - 1):
        y0, y1 = ys[j], ys[j + 1]
        tief = 0.012 if lod == 0 else 0.0
        for sg, dt in ((1, 0.01), (-1, -0.01)):
            e0 = r.p(sm - b / 2 - 0.03, y0, tp + dt)
            e1 = r.p(sm + b / 2 + 0.03, y0, tp + dt)
            m = r.nrm(sg) * tief
            panzer.flaeche([e0, e1, e1 + np.array([0, (y1 - y0) / 2, 0]) + m, e0 + np.array([0, (y1 - y0) / 2, 0]) + m],
                           stahl, r.nrm(sg))
            panzer.flaeche([e0 + np.array([0, (y1 - y0) / 2, 0]) + m, e1 + np.array([0, (y1 - y0) / 2, 0]) + m,
                            e1 + np.array([0, y1 - y0, 0]), e0 + np.array([0, y1 - y0, 0])], stahl, r.nrm(sg))
    # Endleiste unten
    panzer.quader(r.p(sm, unterkante + 0.03, tp), A, [b / 2 + 0.03, 0.03, 0.025], dunkel)
    gruppe.netz = panzer
    gruppe.extras["knetomati"]["beweglich"] = {"art": "schiene", "achse": [0.0, 1.0, 0.0],
                                               "grenzen": [round(-h * offen, 3), round(h * (1 - offen), 3)]}
    body_kinder.append(gruppe)
    return f"Body/{gruppe.name}"


def _ofen(netz, p, r, e):
    """Schlichter Küchenherd an der Innenseite der Wand ``r`` (Mitte bei s = abstand), Front zum Raum. Korpus,
    Herdplatte, Feuer- und Backofentür mit Griffleiste, Ofenrohr senkrecht hoch und waagerecht in die Wand."""
    by = p["boden_y"]
    b = float(e.get("breite", 0.75))
    tief, h = 0.55, 0.78
    s = float(e.get("abstand", r.L / 2))
    t_hinten = -r.d / 2 - 0.05               # 5 cm Luft zur Wand
    t_vorn = t_hinten - tief
    A = np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)])
    dunkel, hell = _mat(p, "SteelDark"), _mat(p, "Steel")

    def kasten(s0, s1, y0, y1, t0, t1, mat, ohne=()):
        m = r.p((s0 + s1) / 2, (y0 + y1) / 2, (t0 + t1) / 2)
        netz.quader(m, A, [(s1 - s0) / 2, (y1 - y0) / 2, abs(t1 - t0) / 2], mat, ohne=ohne)
    kasten(s - b / 2, s + b / 2, by, by + h, t_vorn, t_hinten, dunkel, ("-v",))
    kasten(s - b / 2 - 0.02, s + b / 2 + 0.02, by + h, by + h + 0.04, t_vorn - 0.02, t_hinten + 0.01, hell)
    f = t_vorn - 0.012                       # Türen 12 mm vor der Front
    kasten(s - b / 2 + 0.05, s - 0.02, by + 0.45, by + h - 0.06, f, t_vorn, dunkel, ("+w",))       # Feuertür
    kasten(s + 0.02, s + b / 2 - 0.05, by + 0.1, by + h - 0.06, f, t_vorn, dunkel, ("+w",))        # Backofen
    kasten(s - b / 2 + 0.03, s + b / 2 - 0.03, by + h - 0.045, by + h - 0.025, f - 0.02, t_vorn, hell, ("+w",))
    # Ofenrohr: hinten aus der Platte hoch, auf 2,1 m waagerecht in die Wand (Kaminzug)
    tr = t_hinten - 0.12
    y_rohr = by + min(2.1, (float(p["decke"]) - 0.3) if p["decke"] is not None else 2.1)
    _rohrzug(netz, [r.p(s, by + h + 0.04, tr), r.p(s, y_rohr, tr), r.p(s, y_rohr, -r.d / 2 + 0.08)], 0.065, 8, dunkel)


def _schalter(netz, p, r, l):
    """Lichtschalter innen neben der Tür in 1,05 m (Detail auf Augenhöhe)."""
    s = l["s1"] + 0.18
    A = np.array([r.dir3(), [0, 1.0, 0], r.nrm(1)])
    netz.quader(r.p(s, p["boden_y"] + 1.05, -r.d / 2 - 0.012), A, [0.04, 0.04, 0.012], _mat(p, "SteelDark"),
                ohne=("+w",), ton=(0.9, 0.88, 0.85))


# ----------------------------------------------------------------------------------------------------------------------
# Boden, Decke
# ----------------------------------------------------------------------------------------------------------------------
def _innenumriss(R):
    aussen = [r for r in R if not r.w["innenwand"]]
    if len(aussen) < 3:
        return None
    return [r.xz(r.si[0], -r.d / 2) for r in aussen]


def _konvex(poly):
    poly = np.asarray(poly)
    s = None
    for i in range(len(poly)):
        a, b, c = poly[i], poly[(i + 1) % len(poly)], poly[(i + 2) % len(poly)]
        z = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(z) < 1e-12:
            continue
        if s is None:
            s = z > 0
        elif (z > 0) != s:
            return False
    return True


def _versetzt(poly, d):
    """Umriss um d nach außen versetzt (für konvexe Umrisse: Kanten parallel verschieben, Ecken schneiden)."""
    P = np.asarray(poly, float)
    n = len(P)
    flaeche = 0.5 * float(np.dot(P[:, 0], np.roll(P[:, 1], -1)) - np.dot(P[:, 1], np.roll(P[:, 0], -1)))
    sg = 1.0 if flaeche > 0 else -1.0
    linien = []
    for i in range(n):
        a, b = P[i], P[(i + 1) % n]
        u = (b - a) / max(np.linalg.norm(b - a), 1e-12)
        nn = np.array([u[1], -u[0]]) * sg        # nach außen
        linien.append((a + nn * d, u))
    out = []
    for i in range(n):
        (p1, d1), (p2, d2) = linien[i - 1], linien[i]
        t = _schnitt2(p1, d1, p2, d2)
        out.append(p1 + d1 * t if t is not None else p2)
    return out


def _flaeche_raster(netz, poly, y, mat, hint, schritt, ton=None, insel=None):
    """Waagerechte Fläche über ``poly`` (x, z) in Rasterzellen (für weiche Schmutzverläufe).
    ``insel``: Atlas-Insel der Putz-Textur (UV = x, z)."""
    P = np.asarray(poly, float)
    if not _konvex(P) or schritt is None:
        netz.flaeche([_v3(q, y) for q in P], mat, hint, ton, uv=P if insel else None, insel=insel)
        return
    lo, hi = P.min(0), P.max(0)
    xs = _brueche([], lo[0], hi[0], schritt)
    zs = _brueche([], lo[1], hi[1], schritt)
    flaeche = 0.5 * float(np.dot(P[:, 0], np.roll(P[:, 1], -1)) - np.dot(P[:, 1], np.roll(P[:, 0], -1)))
    sg = 1.0 if flaeche > 0 else -1.0
    for i in range(len(xs) - 1):
        for j in range(len(zs) - 1):
            zelle = [(xs[i], zs[j]), (xs[i + 1], zs[j]), (xs[i + 1], zs[j + 1]), (xs[i], zs[j + 1])]
            for k in range(len(P)):
                a, b = P[k], P[(k + 1) % len(P)]
                zelle = _clip_halbebene(zelle, lambda q, a=a, b=b: sg * ((b[0] - a[0]) * (q[1] - a[1])
                                                                       - (b[1] - a[1]) * (q[0] - a[0])))
                if len(zelle) < 3:
                    break
            if len(zelle) >= 3:
                netz.flaeche([_v3(q, y) for q in zelle], mat, hint, ton, uv=zelle if insel else None, insel=insel)


# ----------------------------------------------------------------------------------------------------------------------
# Dach bauen
# ----------------------------------------------------------------------------------------------------------------------
def _profil_quer(deckung, a0, a1, lod, teilung=0):
    """Querprofil der Deckung entlang a: Liste (a, Höhe über der Platte). ``teilung``: Zusatzpunkte je Bahn
    (feinere Vertexfarbe für Rost, nur Blech/Pappe)."""
    if lod == 1 or deckung == "ziegel":
        return [(a0, 0.0), (a1, 0.0)]
    pk = []
    if deckung == "wellblech":
        teil, h = 0.177, 0.032
        n = max(1, int(round((a1 - a0) / teil)))
        teil = (a1 - a0) / n
        for k in range(n * 4 + 1):
            a = a0 + teil * k / 4
            pk.append((a, h * (0.5 - 0.5 * math.cos(2 * math.pi * k / 4))))
        return pk
    abst, h, b = (0.52, 0.03, 0.025) if deckung == "blech" else (0.95, 0.035, 0.05)
    n = max(1, int(round((a1 - a0) / abst)))
    abst = (a1 - a0) / n
    pk.append((a0, 0.0))
    for k in range(1, n + 1):
        m = a0 + abst * k
        for j in range(1, int(teilung) + 1):            # flache Zwischenpunkte in der Bahn
            pk.append((m - abst + abst * j / (int(teilung) + 1), 0.0))
        if k == n:
            break
        if deckung == "blech":
            pk += [(m - b / 2, 0.0), (m, h), (m + b / 2, 0.0)]
        else:     # Pappe: Leisten mit Pappe darüber (Trapez)
            pk += [(m - b / 2 - 0.02, 0.0), (m - b / 2, h), (m + b / 2, h), (m + b / 2 + 0.02, 0.0)]
    pk.append((a1, 0.0))
    return pk


def _profil_laengs(deckung, b0, b1, lod, schritt, zufall=None):
    """Längsprofil (Gefälle) entlang b: Liste (b, Höhe). Ziegel: Sägezahn mit senkrechten Stufen.
    ``zufall``: Reihen liegen unterschiedlich hoch (gewachsenes Dach)."""
    if deckung == "ziegel" and lod == 0:
        reihe, h = 0.33, 0.03
        n = max(1, int(round((b1 - b0) / reihe)))
        reihe = (b1 - b0) / n
        pk = []
        for k in range(n):
            a = b0 + reihe * k
            hk = h * (zufall.u(0.75, 1.35) if zufall is not None else 1.0)
            pk += [(a, 0.0 if k == 0 else h * 0.15), (a + reihe, hk)]
        out = [pk[0]]
        for q in pk[1:]:
            out.append(q)
        # senkrechte Stufe: gleiche Lage zweimal (oben h, dann unten 0.15 h)
        res = []
        for i, q in enumerate(out):
            res.append(q)
        return res
    n = 1 if (lod == 1 or not schritt) else max(1, int(math.ceil((b1 - b0) / schritt)))
    return [(b0 + (b1 - b0) * k / n, 0.0) for k in range(n + 1)]


def _dach(bau, p, dach: DachForm, lod, zufall):
    import bausteine_gebaeude_dach as GD
    d = dach.d
    netz = Netz()
    deck = _mat(p, DECKUNGEN[d["deckung"]])
    tex = d.get("textur")
    if tex:
        deck = tex["material"]
        bau.textur_art[deck] = "dach"
    G = int(tex["groesse"]) if tex else 0
    holz = _mat(p, "Wood")
    org = dach.durchhang is not None
    z_reihen = _Zufall(p["seed"] * 53 + 7)          # gleiche Reihenlage in LOD0 und LOD1 (Textur passt)
    tex_seiten = []
    t = math.tan(dach.alpha)
    a0, a1 = dach.a_rng[0] - d["ueberstand_ortgang"], dach.a_rng[1] + d["ueberstand_ortgang"]
    ue = float(d["ueberstand_traufe"])
    platten = []
    if dach.form == "sattel":
        platten.append((dach.bm, dach.bm - dach.B - ue, True))      # (b am First, b an der Traufe, First offen)
        platten.append((dach.bm, dach.bm + dach.B + ue, True))
    elif dach.form == "pult":
        lo, hi = dach.b_rng
        if dach.hoch_minus:
            platten.append((lo - ue, hi + ue, False))
        else:
            platten.append((hi + ue, lo - ue, False))
    else:
        lo, hi = dach.b_rng
        platten.append((lo - ue, hi + ue, False))

    def welt(a, b, y):
        return np.array([b, y, a]) if dach.first_z else np.array([a, y, b])

    rost_anteil = float(d["rost"] or 0.0)        # Anteil ganz rostiger Bahnen (Standard 0: Rost über die Patina)
    for pi_, (bf, bt, first_offen) in enumerate(platten):
        richt = 1.0 if bt > bf else -1.0          # b wächst von First zur Traufe in diese Richtung

        def unten(a, b):
            return dach.unterseite(*((b, a) if dach.first_z else (a, b)))

        cosa = math.cos(dach.alpha)
        dz = dach.dicke / cosa

        def oben(a, b):
            return unten(a, b) + dz
        pa = _profil_quer(d["deckung"], a0, a1, lod, d["bahn_teilung"] if lod == 0 else 0)
        if org and len(pa) == 2:                   # Durchhang sichtbar machen: entlang des Firsts teilen
            pa = [(x, 0.0) for x in _brueche([], a0, a1, 0.6 if lod == 0 else 2.6)]
        L = abs(bt - bf)
        pb_rel = _profil_laengs(d["deckung"], 0.0, L, lod, float(d["raster"]) if not (org and lod == 1) else 1.6,
                                zufall=z_reihen if org else None)
        pb = [(bf + richt * x, h) for x, h in pb_rel]
        n_reihen = max(1, int(round(L / 0.33)))

        def uv_deck(a, b, hoch=True):
            fb = abs(b - bf) / L
            return GD.uv_seite(pi_, (a - a0) / (a1 - a0), fb, G)
        if tex:
            tex_seiten.append({"breite": a1 - a0, "laenge": L, "reihen": n_reihen, "seite": pi_})
        # Deckung: Gitter (a-Profil × b-Profil), Rost je Blechbahn
        bahnen = {}
        if d["deckung"] in ("blech", "wellblech"):
            breite_bahn = 0.52 if d["deckung"] == "blech" else 0.9
            for i in range(len(pa) - 1):
                k = int((0.5 * (pa[i][0] + pa[i + 1][0]) - a0) / breite_bahn)
                if k not in bahnen:
                    bahnen[k] = zufall.u() < rost_anteil
        hint_oben = np.array([0, 1.0, 0])
        for i in range(len(pa) - 1):
            k = int((0.5 * (pa[i][0] + pa[i + 1][0]) - a0) / (0.52 if d["deckung"] == "blech" else 0.9))
            mat = _mat(p, "Rust") if bahnen.get(k) else deck
            for j in range(len(pb) - 1):
                (ba, ga), (bb, gb) = pb[j], pb[j + 1]
                (aa, fa), (ab, fb) = pa[i], pa[i + 1]
                q = [welt(aa, ba, oben(aa, ba) + fa + ga), welt(ab, ba, oben(ab, ba) + fb + ga),
                     welt(ab, bb, oben(ab, bb) + fb + gb), welt(aa, bb, oben(aa, bb) + fa + gb)]
                uv = None
                if abs(ba - bb) < 1e-9:      # senkrechte Stufe (Ziegel): Fußkante der Reihe darüber
                    if tex:
                        e1, e2 = richt * 0.002, richt * 0.012
                        uv = [uv_deck(aa, ba - e1), uv_deck(ab, ba - e1), uv_deck(ab, bb - e2), uv_deck(aa, bb - e2)]
                    netz.flaeche(q, mat, welt(0, richt, 0) - welt(0, 0, 0), uv=uv)
                else:
                    if tex:
                        uv = [uv_deck(aa, ba), uv_deck(ab, ba), uv_deck(ab, bb), uv_deck(aa, bb)]
                    netz.flaeche(q, mat, hint_oben, uv=uv)
        # Unterseite (geschlossene Untersicht aus Brettern)
        a_br = _brueche([], a0, a1, 2.0 if lod == 0 else None)
        b_br = _brueche([], min(bf, bt), max(bf, bt), 1.5 if lod == 0 else None)
        for i in range(len(a_br) - 1):
            for j in range(len(b_br) - 1):
                aa, ab, ba, bb = a_br[i], a_br[i + 1], b_br[j], b_br[j + 1]
                q = [welt(aa, ba, unten(aa, ba)), welt(ab, ba, unten(ab, ba)), welt(ab, bb, unten(ab, bb)),
                     welt(aa, bb, unten(aa, bb))]
                netz.flaeche(q, holz, np.array([0, -1.0, 0]), ton=(0.75, 0.72, 0.68))
        # Stirnseiten: Traufe (und bei Pult/Flach auch die hohe Seite)
        enden = [(bt, richt)] + ([] if first_offen else [(bf, -richt)])
        for b_e, sg in enden:
            g_e = pb[-1][1] if b_e == bt else pb[0][1]
            for i in range(len(pa) - 1):
                (aa, fa), (ab, fb) = pa[i], pa[i + 1]
                q = [welt(aa, b_e, unten(aa, b_e)), welt(ab, b_e, unten(ab, b_e)),
                     welt(ab, b_e, oben(ab, b_e) + fb + g_e), welt(aa, b_e, oben(aa, b_e) + fa + g_e)]
                netz.flaeche(q, holz, welt(0, sg, 0) - welt(0, 0, 0), ton=(0.7, 0.66, 0.6))
        # Ortgang-Stirnseiten (a-Enden)
        for a_e, sg in ((a0, -1.0), (a1, 1.0)):
            f_e = pa[0][1] if a_e == a0 else pa[-1][1]
            for j in range(len(pb) - 1):
                (ba, ga), (bb, gb) = pb[j], pb[j + 1]
                if abs(ba - bb) < 1e-9:
                    continue
                q = [welt(a_e, ba, unten(a_e, ba)), welt(a_e, bb, unten(a_e, bb)),
                     welt(a_e, bb, oben(a_e, bb) + f_e + gb), welt(a_e, ba, oben(a_e, ba) + f_e + ga)]
                netz.flaeche(q, holz, welt(sg, 0, 0) - welt(0, 0, 0), ton=(0.7, 0.66, 0.6))
            if d["ortgang"] and lod == 0:
                # Ortgangbrett vor der Stirn, oben 3 cm über der Deckung
                e = {}
                for i, (b_, g_) in ((-1, pb[0]), (1, pb[-1])):
                    for j, dy in ((-1, -0.11 if d["sparren"] else -0.04), (1, 0.05)):
                        for k, da in ((-1, 0.0), (1, 0.025)):
                            aa = a_e + sg * da
                            y = (unten(a_e, b_) + dy) if j < 0 else (oben(a_e, b_) + dy + max(f for _, f in pa))
                            e[(i, j, k)] = welt(aa, b_, y)
                netz.koerper8(e, holz, ton=(0.62, 0.58, 0.52))
        # Dachrinne an der Traufe + Fallrohr
        if d["rinne"] and (dach.form != "pult" or True):
            _rinne(bau, netz, p, dach, welt, unten, oben, a0, a1, bt, richt, lod, pb[-1][1])
        # offene Traufe: Sparrenköpfe von der Wand bis unter die Traufkante
        if d["sparren"]:
            b_wand = (dach.bm + richt * dach.B) if dach.form == "sattel" else (bt - richt * ue)
            GD.sparren(netz, holz, d["sparren"], welt, unten, dach.a_rng, b_wand, bt, richt, lod)
        # verrutschte Ziegel, Blechflicken
        if lod == 0 and d["deckung"] == "ziegel":
            zl = _Zufall(p["seed"] * 61 + pi_)
            n_lose = int(d["lose_ziegel"]) // len(platten) + (1 if pi_ < int(d["lose_ziegel"]) % len(platten) else 0)
            GD.lose_ziegel(netz, _mat(p, "RoofTile"), welt, lambda a, b: oben(a, b) + 0.015, a0, a1, bf, bt, n_lose,
                           zl)
            for k in range(int(d["flicken"])):
                if k % len(platten) != (pi_ + 1) % len(platten):
                    continue
                GD.flicken(netz, _mat(p, "Steel"), welt, oben, a0 + (a1 - a0) * zl.u(0.2, 0.8),
                           bf + richt * L * zl.u(0.45, 0.7), richt, zl.u(0.55, 0.8), zl.u(0.45, 0.7))
    # Pfettenköpfe unter dem Ortgang (offene Traufe)
    if d["sparren"] and dach.form == "sattel":
        bl = [(dach.bm, (0.16, 0.2)), (dach.bm - dach.B * 0.52, (0.14, 0.17)), (dach.bm + dach.B * 0.52, (0.14, 0.17))]
        for a_w, a_e, sg in ((dach.a_rng[0], a0, -1.0), (dach.a_rng[1], a1, 1.0)):
            GD.pfetten(netz, holz, d["sparren"], welt, lambda a, b: dach.unterseite(*((b, a) if dach.first_z
                                                                                     else (a, b))),
                       a_w, a_e, bl, sg, lod)
    cosa = math.cos(dach.alpha)
    dz = dach.dicke / cosa

    def deck_oben(x, z):
        return dach.unterseite(x, z) + dz
    # Firstziegel (halbrund) statt Firstblech
    if dach.form == "sattel" and d["firstziegel"]:
        def y_first(a):
            return deck_oben(*((dach.bm, a) if dach.first_z else (a, dach.bm))) + 0.03

        def y_deck(a, b):
            return deck_oben(*((b, a) if dach.first_z else (a, b))) + 0.012
        GD.firstziegel(netz, deck if tex else _mat(p, "RoofTile"), welt, y_first, y_deck, a0 - 0.02, a1 + 0.02,
                       dach.bm, lod, _Zufall(p["seed"] * 71 + 3), GD.uv_first if tex else None)
    # Schornstein
    if d["schornstein"]:
        sc = d["schornstein"]
        y_top = dach._unterseite_glatt(*((dach.bm, 0.0) if dach.first_z else (0.0, dach.bm))) + dz \
            + float(sc["ueber_first"])
        bau._schornstein = {"umfang": 2 * (float(sc["breite"]) + float(sc["tiefe"])),
                            "hoehe": y_top - min(deck_oben(float(sc["x"]) + i * float(sc["breite"]) / 2,
                                                           float(sc["z"]) + j * float(sc["tiefe"]) / 2)
                                                 for i in (-1, 1) for j in (-1, 1)) + 0.08}
        um, hh = bau._schornstein["umfang"], bau._schornstein["hoehe"]
        GD.schornstein(netz, deck if tex else _mat(p, "Brick"), _mat(p, "Concrete"), _mat(p, "Steel"), sc,
                       lambda x, z: deck_oben(x, z) + 0.02, y_top, lod,
                       (lambda s_, y_: GD.uv_mauer(s_, y_, um, hh)) if tex else None)
    bau._dach_tex = tex_seiten
    # Firstblech
    if dach.form == "sattel" and d["firstblech"] and lod == 0 and not d["firstziegel"]:
        hb, hl = 0.17, max(f for _, f in _profil_quer(d["deckung"], a0, a1, lod)) + 0.008
        stahl = _mat(p, "Steel")

        def y_top(b):
            return dach.unterseite(*((b, a0) if dach.first_z else (a0, b))) + dach.dicke / math.cos(dach.alpha) + hl
        prof = [(dach.bm - hb, y_top(dach.bm - hb)), (dach.bm, y_top(dach.bm) + 0.02), (dach.bm + hb,
                                                                                       y_top(dach.bm + hb))]
        dick = 0.006
        for i in range(2):
            (ba, ya), (bb, yb) = prof[i], prof[i + 1]
            netz.flaeche([welt(a0 - 0.02, ba, ya), welt(a1 + 0.02, ba, ya), welt(a1 + 0.02, bb, yb),
                          welt(a0 - 0.02, bb, yb)], stahl, np.array([0, 1.0, 0]))
            netz.flaeche([welt(a0 - 0.02, ba, ya - dick), welt(a1 + 0.02, ba, ya - dick),
                          welt(a1 + 0.02, bb, yb - dick), welt(a0 - 0.02, bb, yb - dick)], stahl,
                         np.array([0, -1.0, 0]))
        for (b_, y_), sgb in ((prof[0], -1), (prof[2], 1)):
            netz.flaeche([welt(a0 - 0.02, b_, y_ - dick), welt(a1 + 0.02, b_, y_ - dick), welt(a1 + 0.02, b_, y_),
                          welt(a0 - 0.02, b_, y_)], stahl, welt(0, sgb, 0) - welt(0, 0, 0))
        for a_e, sg in ((a0 - 0.02, -1), (a1 + 0.02, 1)):
            for i in range(2):
                (ba, ya), (bb, yb) = prof[i], prof[i + 1]
                netz.flaeche([welt(a_e, ba, ya - dick), welt(a_e, bb, yb - dick), welt(a_e, bb, yb),
                              welt(a_e, ba, ya)], stahl, welt(sg, 0, 0) - welt(0, 0, 0))
    return netz


def _rinne(bau, netz, p, dach, welt, unten, oben, a0, a1, bt, richt, lod, g_e):
    """Kastenförmig geschlossene Rinne (halbrundes Profil mit Deckel) vor dem Traufbrett, Fallrohr am Ende."""
    stahl = _mat(p, "Steel")
    rr = 0.07
    seg = 5 if lod == 0 else 2
    def ring(a):
        yt = oben(a, bt) + g_e - 0.03
        bc = bt + richt * rr
        pk = []
        for k in range(seg + 1):
            w = math.pi * k / seg
            pk.append(welt(a, bc - richt * rr * math.cos(w), yt - rr * math.sin(w)))
        return pk          # geschlossenes Profil: Rücken, Bogen, (Deckel zurück zum Rücken)
    if dach.durchhang is not None:
        # gewachsenes Dach: offene Rinne folgt der Traufe, mit Haltern
        import bausteine_gebaeude_dach as GD
        GD.rinne_organisch(netz, stahl, _mat(p, "SteelDark"), welt, oben, _brueche([], a0, a1, 1.0 if lod == 0
                                                                                   else 3.0),
                           bt, richt, g_e, lod, _Zufall(p["seed"] * 83 + int(richt > 0)))
    else:
        r0, r1 = ring(a0), ring(a1)
        n = len(r0)
        mitte = (np.mean(r0, 0) + np.mean(r1, 0)) / 2
        for k in range(n):
            q = [r0[k], r0[(k + 1) % n], r1[(k + 1) % n], r1[k]]
            fm = np.mean(q, 0)
            netz.flaeche(q, stahl, fm - mitte + (np.array([0, 0.0, 0])))
        for rg, sg in ((r0, -1), (r1, 1)):
            netz.flaeche(rg, stahl, welt(sg, 0, 0) - welt(0, 0, 0))
    d = dach.d
    if d["fallrohre"] in (None, False, "keine"):
        return
    ys = []
    lage = [a1 - float(d["ueberstand_ortgang"]) - 0.22] if d["fallrohre"] == "auto" else [float(x) for x in d["fallrohre"]]
    for a in lage:
        yt = oben(a, bt) + g_e - 0.03
        b_r = bt + richt * rr
        y_unten = yt - rr
        # Wandfläche (Außenfläche) in b
        b_wand = bt - richt * float(d["ueberstand_traufe"])
        b_rohr = b_wand + richt * 0.07
        pts = [welt(a, b_r, y_unten + 0.03), welt(a, b_r, y_unten - 0.12),
               welt(a, b_rohr, y_unten - 0.12 - abs(b_r - b_rohr) * 1.2), welt(a, b_rohr, p["boden_y"] + 0.28),
               welt(a, b_rohr + richt * 0.18, p["boden_y"] + 0.1)]
        rohr = Netz()
        _rohrzug(rohr, pts, 0.045, 6 if lod == 0 else 4, stahl)
        bau._fallrohre.append(rohr)
        if lod == 0:
            for y in (1.2, max(1.3, pts[3][1] + 0.6 * (pts[2][1] - pts[3][1]))):
                m = (welt(a, b_wand, y) + welt(a, b_rohr, y)) / 2
                ax = np.array([welt(0, richt, 0) - welt(0, 0, 0), [0, 1.0, 0], welt(1, 0, 0) - welt(0, 0, 0)])
                rohr.quader(m, ax, [abs(b_rohr - b_wand) / 2, 0.015, 0.05], _mat(p, "SteelDark"))
                bau.tropfkanten.append((welt(a - 0.03, b_wand + richt * 0.001, y - 0.02),
                                        welt(a + 0.03, b_wand + richt * 0.001, y - 0.02)))
                bau.rostkanten.append(bau.tropfkanten[-1])
        bau.fallrohr_fuesse.append(tuple(float(x) for x in welt(a, b_wand, 0.0)[[0, 2]]))
        ys.append(a)


def _rohrzug(netz, pts, rad, seiten, mat):
    """Rohr entlang eines Polygonzugs mit Gehrungsringen und Deckeln."""
    P = [np.asarray(x, float) for x in pts]
    ringe = []
    for i, c in enumerate(P):
        if i == 0:
            t = P[1] - P[0]
        elif i == len(P) - 1:
            t = P[-1] - P[-2]
        else:
            t1 = (P[i] - P[i - 1]) / np.linalg.norm(P[i] - P[i - 1])
            t2 = (P[i + 1] - P[i]) / np.linalg.norm(P[i + 1] - P[i])
            t = t1 + t2
        t = t / np.linalg.norm(t)
        if i == 0:
            ref = np.array([1.0, 0, 0]) if abs(t[0]) < 0.9 else np.array([0, 0, 1.0])
            e1 = np.cross(t, ref)
        else:                                 # Paralleltransport: Ringe verdrehen sich nicht
            e1 = e1 - np.dot(e1, t) * t
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(t, e1)
        ringe.append([c + rad * (math.cos(2 * math.pi * k / seiten) * e1 + math.sin(2 * math.pi * k / seiten) * e2)
                      for k in range(seiten)])
    for i in range(len(ringe) - 1):
        c = (P[i] + P[i + 1]) / 2
        for k in range(seiten):
            q = [ringe[i][k], ringe[i][(k + 1) % seiten], ringe[i + 1][(k + 1) % seiten], ringe[i + 1][k]]
            netz.flaeche(q, mat, np.mean(q, 0) - c)
    netz.flaeche(ringe[0], mat, P[0] - P[1])
    netz.flaeche(ringe[-1], mat, P[-1] - P[-2])


# ----------------------------------------------------------------------------------------------------------------------
# Patina: EINE Stelle für Abnutzung und Verschmutzung – über den gemeinsamen Einstieg ``patina(...)``
# ----------------------------------------------------------------------------------------------------------------------
PATINA_REGELN = {"GlassDark": 0.25, "Glass": 0.25, "Steel": 0.8, "SteelDark": 0.6, "Rust": 0.5, "Fabric": 0.7,
                 "_standard": 1.0}


def _patina(bau, stufe, seed, regeln=None, hoehe=None):
    """Vertexfarbe (COLOR_0) für alle Netze eines Baus in Weltlage über ``patina.patina(stufe, regeln)``:
    - Vertexschicht (``verschmutzung.farben`` mit den Faktoren der Stufe): Spritzschmutz unten, Unterseiten,
      Ablagerung, Schmutz an Kanten, Griffstellen (Türgriffe), Staub unter dem Dachüberstand,
    - Texturmasken mit Grundfeld (``Patina.masken``, kein Fleck ohne Grund): Laufspuren unter Fensterbänken und
      Fallrohrschellen (Tropfkanten), Rost auf Stahl mit dem Alter.
    Materialien mit eigener Textur (Putz-Textur, Regel ``art: textur``) bekommen COLOR_0 = 1 (Farbregel: jede
    Wirkung in genau einer Schicht). Die Tönungen der Bausteine (Klinker, Ziegel, Bretter) bleiben erhalten.
    ``stufe``: neu | gebraucht | alt | Zahl 0..1."""
    import abnutzung as A
    import patina as PT
    import verschmutzung as V
    regeln = dict(PATINA_REGELN, **(regeln or {}))
    for mat in bau.texturen:
        regeln[mat] = {"art": "textur"}
    pt0 = PT.patina(stufe, regeln, seed=int(seed))
    sd = pt0.stufe
    # Gebäudemaßstab: Spritzschmutz bis gut 1 m, Kantenwirkung schmal (sonst werden ganze Laibungen dunkel)
    par = {"boden_y": 0.0, "schmutz_hoehe": 0.9 * sd["hoehe"], "kanten_breite": 0.12,
           "griffstellen": [list(g) for g in bau.griffe]}
    pt = PT.patina(stufe, regeln, parameter=par, seed=int(seed))
    w = pt.wert
    teile = []
    for k, M in bau.knoten():
        if k.netz is None:
            continue
        for mat, t in k.netz.teile.items():
            if not t["I"]:
                continue
            teile.append((k, M, mat, t))
    if not teile:
        return pt
    alle = []
    for k, M, mat, t in teile:
        P = np.concatenate(t["P"])
        W = P @ M[:3, :3].T + M[:3, 3]
        alle.append(W[np.asarray(t["I"])])
    tris = np.concatenate(alle)
    kanten = V.scharfe_kanten(tris, 35.0)
    H = hoehe or float(tris[..., 1].max())
    P_v = dict(pt.parameter)
    di = getattr(bau, "dach_info", None)
    par_staub = None
    if di:   # unter dem Dachüberstand kein Regen: Staub und Ruß setzen sich an den Wänden ab
        par_staub = dict(P_v, staub_oben_y=di["traufe"], staub_band=0.9, staub_staerke=0.25 * w,
                         staub_farbe=(0.62, 0.58, 0.52))
    tropf = np.asarray(bau.tropfkanten, float).reshape(-1, 2, 3) if bau.tropfkanten else np.zeros((0, 2, 3))
    tropf_s = np.asarray(bau.tropfkanten_schwach, float).reshape(-1, 2, 3) if bau.tropfkanten_schwach \
        else np.zeros((0, 2, 3))
    for k, M, mat, t in teile:
        r = pt.regel(mat)
        alt = np.concatenate(t["C"])
        if r["art"] != "vertex":
            neu = np.ones_like(alt) if r["art"] == "textur" else alt
        else:
            P = np.concatenate(t["P"])
            N = np.concatenate(t["N"])
            W = P @ M[:3, :3].T + M[:3, 3]
            WN = N @ M[:3, :3].T
            st = r["staerke"]
            c = V.farben(W, WN, P_v, kanten=kanten, staerke=st, mit_kanten=r["kanten"])
            if par_staub is not None and k.name == "Body":
                unter = W[:, 1] <= di["traufe"]
                if unter.any():
                    c[unter] = V.farben(W[unter], WN[unter], par_staub, kanten=kanten, staerke=st,
                                        mit_kanten=r["kanten"])
            tr = A.unter_kanten(W, WN, tropf, laenge=0.7 + 0.7 * w, quer=0.04) if len(tropf) else np.zeros(len(W))
            if len(tropf_s):
                tr = np.maximum(tr, 0.35 * A.unter_kanten(W, WN, tropf_s, laenge=0.5 + 0.4 * w, quer=0.04))
            mk = pt.masken(W, WN, tropf=tr, boden=0.0, hoehe=H, seed=int(seed), massstab=4.0)
            # Laufspur weich auslaufend (Quelle: Tropfkante), leicht in senkrechten Schlieren gebrochen
            schliere = A.rauschen(W, 4.0, int(seed) + 33, 2, streckung=(1.0, 0.12, 1.0))
            lauf = np.clip(tr ** 1.3 * (0.7 + 0.6 * (schliere - 0.5)), 0, 1) * st * A.schwelle(w, 0.05, 0.5)
            c = c * (1.0 - 0.5 * lauf)[:, None]
            c = c * (1.0 + 0.07 * np.asarray(mk["flecken"]) * st)[:, None]          # leichte Tonschwankung
            rost = np.zeros(len(W))
            if k.name == "Roof" and mat in ("Steel", "Rust") and di:
                # Rost auf dem Blechdach: Fahnen in Gefällerichtung, zur Traufe hin mehr (dort bleibt Wasser stehen)
                strk = (0.2, 0.2, 1.0) if di["first_z"] else (1.0, 0.2, 0.2)
                rn = A.rauschen(W, 2.2, int(seed) + 21, 3, streckung=strk)
                unten = np.clip((di["oben"] - W[:, 1]) / max(di["oben"] - di["traufe"], 1e-6), 0, 1)
                rost = A.schwelle(rn + 0.25 * unten ** 2 - 0.1, 0.56 - 0.14 * w, 0.72 - 0.12 * w) \
                    * A.schwelle(w, 0.3, 0.9)
                if getattr(bau, "lod", 0) > 0:
                    # wenige Eckpunkte: mittlere Rostdichte gleichmäßig statt Zufall an 4 Ecken (passt zu LOD0)
                    flach = np.abs(WN[:, 1]) > 0.3
                    rost = np.where(flach, 0.45 * A.schwelle(w, 0.3, 0.9), rost)
            elif mat in ("Steel", "SteelDark"):
                rost = np.asarray(mk["rost"]) * st * 0.6
            if rost.any():
                c = c * (1 - rost[:, None]) + c * np.array([0.62, 0.36, 0.22])[None, :] * rost[:, None]
            neu = np.clip(alt * c, 0.0, 1.0)
        # zurück in die Flächenlisten schreiben
        pos = 0
        for i, blk in enumerate(t["C"]):
            n = len(blk)
            t["C"][i] = neu[pos:pos + n]
            pos += n
    bau.patina = pt
    return pt


# ----------------------------------------------------------------------------------------------------------------------
# Putz-Textur (fassade.py): Wanddaten sammeln, Atlas planen, backen, UV umrechnen
# ----------------------------------------------------------------------------------------------------------------------
_FASSADE_CACHE: dict = {}


def _wand_st(r, A, B, t_soll, toleranz=0.12):
    """Strecke (Weltlage) in Wandkoordinaten (s0, s1, y), wenn sie vor der Fläche t_soll liegt, sonst None."""
    xa, xb = np.asarray(A, float)[[0, 2]], np.asarray(B, float)[[0, 2]]
    ta, tb = (xa - r.a) @ r.n, (xb - r.a) @ r.n
    if abs(ta - t_soll) > toleranz or abs(tb - t_soll) > toleranz:
        return None
    sa, sb = (xa - r.a) @ r.u, (xb - r.a) @ r.u
    return min(sa, sb), max(sa, sb), float(min(A[1], B[1]))


def _frei(lo, hi, belegt, rand=0.15):
    """Freie Abschnitte von [lo, hi] ohne die belegten Bereiche (± rand)."""
    stuecke = [[lo, hi]]
    for a, b in belegt:
        neu = []
        for x, y in stuecke:
            if b + rand <= x or a - rand >= y:
                neu.append([x, y])
                continue
            if a - rand > x:
                neu.append([x, a - rand])
            if b + rand < y:
                neu.append([b + rand, y])
        stuecke = neu
    return [q for q in stuecke if q[1] - q[0] > 1e-3]


def _fassade_daten(bau, p, R, dach):
    """Malerdaten je Insel aus dem fertigen Bau (Tropfkanten, Schellen, Fallrohre, Öffnungen, Felder)."""
    import fassade as FS
    fa = bau.fassade
    rng = np.random.default_rng(int(p["seed"]) * 977 + 5)
    by = float(p["boden_y"])
    daten = {}
    traufwaende = []
    for ri, wd in sorted(fa["waende"].items()):
        r = wd["rahmen"]
        t_out = r.d / 2
        ss = np.linspace(r.so[0], r.so[1], 161)
        ob = np.array([wd["oben"](x) for x in ss])
        traufe = dach is not None and float(ob.max() - ob.min()) < 0.1
        if traufe:
            traufwaende.append(ri)
        lo_s, hi_s = r.so
        tueren = [(l["s0"], l["s1"]) for l in wd["loecher"] if l["o"]["art"] in ("tuer", "tor", "durchgang")]
        quellen = []
        rost = {tuple(np.round(np.ravel(q), 4)) for q in bau.rostkanten}
        for A_, B_ in bau.tropfkanten_schwach:
            st = _wand_st(r, A_, B_, t_out)
            if st:
                quellen.append({"s0": st[0], "s1": st[1], "y": st[2], "laenge": 1.0, "staerke": 0.3,
                                "farbe": FS.SCHMUTZ})
        for A_, B_ in bau.tropfkanten:
            st = _wand_st(r, A_, B_, t_out)
            if not st:
                continue
            if tuple(np.round(np.ravel([A_, B_]), 4)) in rost:
                quellen.append({"s0": st[0], "s1": st[1], "y": st[2], "laenge": 0.45, "staerke": 0.8,
                                "farbe": FS.ROST})
            else:
                quellen.append({"s0": st[0], "s1": st[1], "y": st[2], "laenge": 1.3, "staerke": 0.95,
                                "farbe": FS.SCHMUTZ})
        rohre = []
        for x, z in bau.fallrohr_fuesse:
            st = _wand_st(r, (x, 0.0, z), (x, 0.0, z), t_out, 0.2)
            if st and lo_s - 0.3 <= st[0] <= hi_s + 0.3:
                rohre.append((st[0], 0.35))
        if wd["putz"] and dach is not None:
            nass = (0.50, 0.50, 0.45)
            if traufe:
                # Dachrinne: Überlauf an den Enden (Endkappen), am Auslauf und an Stößen
                yt = float(ob.min()) - 0.01
                for a, b in ((lo_s + 0.02, lo_s + 0.25 + 0.2 * rng.uniform()),
                             (hi_s - 0.25 - 0.2 * rng.uniform(), hi_s - 0.02)):
                    quellen.append({"s0": a, "s1": b, "y": yt, "laenge": rng.uniform(1.6, 2.6), "staerke": 0.8,
                                    "farbe": nass})
                for sr, _ in rohre:
                    a = sr + rng.choice([-1, 1]) * rng.uniform(0.15, 0.3)
                    quellen.append({"s0": a - 0.12, "s1": a + 0.12, "y": yt, "laenge": rng.uniform(1.0, 1.6),
                                    "staerke": 0.7, "farbe": nass})
                for _ in range(int(rng.integers(1, 3))):
                    a = rng.uniform(lo_s + 1.0, hi_s - 1.0)
                    b = rng.uniform(0.06, 0.18)
                    quellen.append({"s0": a - b, "s1": a + b, "y": yt, "laenge": rng.uniform(0.8, 1.8),
                                    "staerke": 0.6, "farbe": nass})
            else:
                # Giebel: kurze Läufer unter dem Ortgang, längere an den Traufecken
                for _ in range(3):
                    a = rng.uniform(lo_s + 0.6, hi_s - 0.6)
                    b = rng.uniform(0.05, 0.16)
                    quellen.append({"s0": a - b, "s1": a + b, "y": float(np.interp(a, ss, ob)) - 0.02,
                                    "laenge": rng.uniform(0.4, 0.9), "staerke": 0.45, "farbe": nass})
                for a, b in ((lo_s + 0.02, lo_s + 0.3), (hi_s - 0.3, hi_s - 0.02)):
                    quellen.append({"s0": a, "s1": b, "y": float(np.interp((a + b) / 2, ss, ob)) - 0.02,
                                    "laenge": rng.uniform(1.0, 1.6), "staerke": 0.6, "farbe": nass})
        risse = []
        for l in wd["loecher"]:
            o = l["o"]
            fs = 0.12 if l["fasche"] > 0 else 0.0
            ecken = [((l["s0"] - fs, l["y1"] + (0.16 if fs else 0.0)), 125), ((l["s1"] + fs, l["y1"] + (0.16 if fs
                                                                                                     else 0.0)), 55)]
            if o["art"] in ("fenster", "schaufenster") and l["y0"] > by + 0.3:
                ecken += [((l["s0"] - 0.04 - fs, l["y0"] - 0.06), 235), ((l["s1"] + 0.04 + fs, l["y0"] - 0.06), -55)]
            for (sx, sy), wkl in ecken:
                if rng.uniform() < 0.4:
                    risse.append(FS.riss_weg((sx, sy), wkl + rng.uniform(-15, 15), rng.uniform(0.25, 0.8), rng))
        felder = [{"s": (f["s0"] + f["s1"]) / 2, "y": (f["y0"] + f["y1"]) / 2, "b": f["s1"] - f["s0"],
                   "h": f["y1"] - f["y0"], "tief": f["tief"]} for f in wd["felder"]]
        oben_fn = (lambda ss_, ob_: (lambda s: np.interp(s, ss_, ob_)))(ss, ob)
        aussen = {"by": by, "sock_h": wd["sock_h"], "oben": oben_fn, "traufe": traufe, "s_lo": lo_s, "s_hi": hi_s,
                  "u3": (float(r.u[0]), 0.0, float(r.u[1])),
                  "quellen": quellen, "felder": felder, "risse": [r_ for r_ in risse if wd["putz"]],
                  "tueren": tueren, "fallrohre_s": rohre}
        daten[("aussen", ri)] = aussen
        for k, f in enumerate(wd["felder"]):
            daten[("feld", ri, k)] = aussen
        decke_y = by + float(p["decke"]) if p["decke"] is not None else None
        for sg in (-1, 1):
            if ("innen", ri, sg) in fa["inseln"]:
                ins = fa["inseln"][("innen", ri, sg)]
                daten[("innen", ri, sg)] = {"by": by, "decke": ins["y"][1], "s_lo": ins["s"][0], "s_hi": ins["s"][1],
                                            "aussenwand": not r.w["innenwand"], "tueren": tueren, "schalter": [],
                                            "schatten": [], "wasser": [], "risse": [], "_frei": _frei(
                                                ins["s"][0], ins["s"][1], [(l["s0"], l["s1"]) for l in wd["loecher"]])}
        del decke_y
    # Lichtschalter (Innenseite der Eingangswand)
    for x, y, z, ri in getattr(bau, "schalter_lagen", []):
        d = daten.get(("innen", ri, -1))
        if d is not None:
            r = R[ri]
            d["schalter"].append((float((np.array([x, z]) - r.a) @ r.u), y))
    # Schattenbilder entfernter Möbel: Schrank an der längsten freien Wand, Bild an der nächsten
    innen = sorted([k for k in daten if k[0] == "innen"], key=lambda k: str(k))
    frei = sorted(((q[1] - q[0], k, q) for k in innen for q in daten[k]["_frei"]), key=lambda e: (-e[0], str(e[1])))
    if frei and frei[0][0] >= 1.3:
        L, k, q = frei[0]
        b = min(1.15, L - 0.15)
        a = rng.uniform(q[0] + 0.05, q[1] - b - 0.05)
        daten[k]["schatten"].append((a, a + b, by + 0.02, by + rng.uniform(1.75, 1.95)))
        r = R[k[1]]
        ecken = np.array([r.a + r.u * s_ + r.n * (k[2] * r.d / 2 + k[2] * t_) for s_ in (a, a + b) for t_ in (0.0, 0.5)])
        fa["moebel"] = [(float(ecken[:, 0].min()), float(ecken[:, 0].max()), float(ecken[:, 1].min()),
                         float(ecken[:, 1].max()))]
        andere = [e for e in frei[1:] if e[1] != k and e[0] >= 0.7]
        if andere:
            L2, k2, q2 = andere[0]
            m = rng.uniform(q2[0] + 0.3, q2[1] - 0.3)
            daten[k2]["schatten"].append((m - 0.19, m + 0.19, by + 1.38, by + 1.86))
    # Wasserfleck vom undichten Dach: an einer Traufwand innen und darüber an der Decke
    if traufwaende and ("decke",) in fa["inseln"]:
        ri = traufwaende[int(rng.integers(len(traufwaende)))]
        d = daten.get(("innen", ri, -1))
        if d is not None and d["_frei"]:
            q = max(d["_frei"], key=lambda e: e[1] - e[0])
            sm = rng.uniform(q[0] + 0.3, max(q[0] + 0.31, q[1] - 0.3))
            d["wasser"].append({"s": sm, "b": rng.uniform(0.35, 0.55), "h": rng.uniform(0.7, 1.3)})
            r = R[ri]
            xz = r.a + r.u * sm + r.n * (-r.d / 2 - 0.45)
            fa.setdefault("decke_daten", {})["wasser"] = [{"x": float(xz[0]), "z": float(xz[1]), "r": 0.55}]
    for k in innen:
        daten[k].pop("_frei", None)
    if ("boden",) in fa["inseln"]:
        ins = fa["inseln"][("boden",)]
        tueren, wege = [], []
        for o in p["oeffnungen"]:
            if o["art"] not in ("tuer", "tor", "durchgang", "rolltor"):
                continue
            r = R[o["wand"]]
            xz = r.a + r.u * float(o["abstand"]) + r.n * (-r.d / 2)
            tueren.append((float(xz[0]), float(xz[1]), float(-r.n[0]), float(-r.n[1])))
        for i in range(1, len(tueren)):
            wege.append(((tueren[0][0], tueren[0][1]), (tueren[i][0], tueren[i][1])))
        lang_x = (ins["s"][1] - ins["s"][0]) > (ins["y"][1] - ins["y"][0]) * 1.4
        daten[("boden",)] = {"s": ins["s"], "y": ins["y"], "richtung": "x" if lang_x else "z", "tueren": tueren,
                             "wege": wege, "moebel": fa.get("moebel", []),
                             "wasser": [dict(q, r=0.45) for q in fa.get("decke_daten", {}).get("wasser", [])]}
    if ("decke",) in fa["inseln"]:
        ins = fa["inseln"][("decke",)]
        dd = {"s": ins["s"], "y": ins["y"], "wasser": fa.get("decke_daten", {}).get("wasser", []), "risse": []}
        for _ in range(2):
            x0 = rng.uniform(ins["s"][0] + 0.8, ins["s"][1] - 0.8)
            dd["risse"].append(FS.riss_weg((x0, ins["y"][0] + 0.05), rng.uniform(70, 110),
                                           rng.uniform(1.2, 2.5), rng))
        daten[("decke",)] = dd
    return daten


def _fassade_backen(bau, p, R, dach, body):
    """Atlas planen, Putz-Textur backen (zwischengespeichert: LOD0 und LOD1 teilen dasselbe Bild), UV umrechnen."""
    import fassade as FS
    fa = bau.fassade
    pl = fa["plan"]
    inseln = fa["inseln"]
    atlas = FS.atlas_planen(inseln, int(pl["groesse"]), int(pl["rand_px"]))
    schluessel = json.dumps({k: v for k, v in p.items() if not k.startswith("_")}, sort_keys=True, default=str)
    if schluessel not in _FASSADE_CACHE:
        daten = _fassade_daten(bau, p, R, dach)
        for k in inseln:
            inseln[k]["daten"] = daten[k]
        bild = FS.backen(inseln, atlas, int(pl["groesse"]), _stufe(p), int(p["seed"]), int(pl["rand_px"]))
        if len(_FASSADE_CACHE) > 8:
            _FASSADE_CACHE.clear()
        _FASSADE_CACHE[schluessel] = (FS.png(bild), {str(k): v for k, v in atlas.items() if k != "_k"},
                                      atlas["_k"])
    png, _, k = _FASSADE_CACHE[schluessel]
    body.atlas_uv(fa["material"], inseln, atlas, int(pl["groesse"]))
    bau.texturen[fa["material"]] = png
    fa["texel_m"] = 1.0 / k
    fa["atlas"] = atlas


def _teil_umhaengen(netz, alt, neu, uv_fn):
    """Flächen des Platzes ``alt`` auf den Platz ``neu`` legen, UV je Fläche über uv_fn (Meter-UV -> Bild-UV)."""
    t = netz.teile.pop(alt, None)
    if not t or not t["I"]:
        return
    t["UV"] = [uv_fn(np.asarray(q, float)) for q in t["UV"]]
    t["INSEL"] = [None] * len(t["P"])
    if neu not in netz.teile:
        netz.teile[neu] = t
        return
    z = netz.teile[neu]
    k = z["n"]
    for key in ("P", "N", "UV", "C", "A", "INSEL"):
        z[key] += t[key]
    z["I"] += [(a + k, b + k, c + k) for a, b, c in t["I"]]
    z["n"] = k + t["n"]


def _holz_textur(bau, p):
    """Holztextur: Läden und Türblätter (gestrichen, abblätternd) sowie Dachhölzer (roh) auf den Platz
    ``<name>_Holz`` legen; Bild je Plan zwischengespeichert."""
    import bausteine_gebaeude_dach as GD
    ht = p["holz_textur"]
    mat, holz = ht["material"], _mat(p, "Wood")
    benutzt = False
    for k, M in bau.knoten():
        if k.netz is None or holz not in k.netz.teile:
            continue
        teil = (k.extras.get("knetomati") or {}).get("teil")
        if teil in ("laden", "tuerblatt"):
            vers = (int(abs(M[0, 3]) * 131 + abs(M[2, 3]) * 71 + abs(M[1, 3]) * 17) % 6) / 6 * 0.38

            def fn(uv, vers=vers):
                return GD.uv_holz_lack(uv[:, 0], uv[:, 1], vers)
        elif k.name == "Roof":
            def fn(uv):
                return GD.uv_holz_roh(uv[:, 0], uv[:, 1])
        else:
            continue
        _teil_umhaengen(k.netz, holz, mat, fn)
        benutzt = True
    if not benutzt:
        return
    schluessel = "holz:" + json.dumps([ht, _stufe(p), int(p["seed"])], sort_keys=True, default=str)
    if schluessel not in _FASSADE_CACHE:
        import fassade as FS
        if len(_FASSADE_CACHE) > 8:
            _FASSADE_CACHE.clear()
        _FASSADE_CACHE[schluessel] = FS.png(GD.holz_textur(int(ht["groesse"]), _stufe(p), int(p["seed"]),
                                                           ht["farbe"]))
    bau.texturen[mat] = _FASSADE_CACHE[schluessel]
    bau.textur_art[mat] = "holz"


def _dach_textur_backen(bau, p):
    """Dachtextur (bausteine_gebaeude_dach.dach_textur) backen, zwischengespeichert je Plan (LOD0/LOD1 gleich)."""
    import bausteine_gebaeude_dach as GD
    tx = p["dach"]["textur"]
    schluessel = "dach:" + json.dumps({k: v for k, v in p.items() if not k.startswith("_")}, sort_keys=True,
                                      default=str)
    if schluessel not in _FASSADE_CACHE:
        rng = np.random.default_rng(int(p["seed"]) * 4099 + 17)
        seiten = []
        for i, sd in enumerate(sorted(bau._dach_tex, key=lambda x: x["seite"])):
            n_sp = int(sd["breite"] / GD.ZIEGEL_BREITE)
            kaputt = []
            for art, anz in (("fehlt", 1 + i), ("gebrochen", 3), ("fehlt", 0)):
                for _ in range(anz):
                    kaputt.append((int(rng.integers(2, max(3, sd["reihen"] - 1))), int(rng.integers(2, max(3, n_sp - 2))),
                                   art))
            seiten.append((sd["breite"], sd["laenge"], sd["reihen"], 0.65 if i == 0 else 1.0, kaputt))
        sc = getattr(bau, "_schornstein", None) or {"umfang": 2.0, "hoehe": 1.6}
        bild = GD.dach_textur(seiten, int(tx["groesse"]), _stufe(p), int(p["seed"]), (sc["umfang"], sc["hoehe"]))
        import fassade as FS
        if len(_FASSADE_CACHE) > 8:
            _FASSADE_CACHE.clear()
        _FASSADE_CACHE[schluessel] = FS.png(bild)
    bau.texturen[tx["material"]] = _FASSADE_CACHE[schluessel]


# ----------------------------------------------------------------------------------------------------------------------
# Bauen
# ----------------------------------------------------------------------------------------------------------------------
def bauen(plan: dict | None = None, lod: int = 0) -> Bau:
    p = plan_vollstaendig(plan)
    bau = Bau()
    bau.lod = lod
    bau._fallrohre = []
    if p["fassade"]:
        bau.fassade = {"plan": p["fassade"], "material": p["fassade"]["material"], "inseln": {}, "waende": {}}
    zufall = _Zufall(p["seed"] * 7919 + 13)
    R = _rahmen(p)
    dach = DachForm(p, R) if p["dach"] is not None else None
    body = Netz()
    kinder: list[Knoten] = []
    knoten_pfade = {}
    fenster_pfade = {}
    fenster_nr = {o["index"]: i + 1 for i, o in
                  enumerate(o for o in p["oeffnungen"] if o["art"] in ("fenster", "schaufenster"))}
    alle_loecher = []
    for ri in range(len(R)):
        alle_loecher.append(_wand(bau, body, p, ri, R, dach, lod, _Zufall(p["seed"] * 31 + ri)))
    eingang = p["eingang"]
    if eingang is None:
        tueren = [o["index"] for o in p["oeffnungen"] if o["art"] in ("tuer", "tor", "durchgang", "rolltor")]
        eingang = tueren[0] if tueren else None
    entry = None
    for ri, loecher in enumerate(alle_loecher):
        r = R[ri]
        for l in loecher:
            o = l["o"]
            if o["art"] in ("fenster", "schaufenster") and p["scheiben"] == "klar":
                fenster_pfade[o["index"]] = _fenster_knoten(bau, body, p, r, l, lod, kinder, fenster_nr[o["index"]])
            elif o["art"] in ("fenster", "schaufenster"):
                _fenster(bau, body, p, r, l, lod, _Zufall(p["seed"] * 101 + o["index"]))
            elif o["art"] in ("tuer", "tor"):
                knoten_pfade[o["index"]] = _tuer(bau, body, p, r, l, lod, kinder, o["index"])
                if o.get("markise"):
                    _markise(body, p, r, l, lod, zufall)
            elif o["art"] == "rolltor":
                knoten_pfade[o["index"]] = _rolltor(bau, body, p, r, l, lod, kinder, o["index"])
            if o["index"] == eingang:
                e = r.p(float(o["abstand"]), p["boden_y"] + float(o["bruestung"]), r.d / 2)
                entry = e
                if p["schalter"] and lod == 0 and o["art"] in ("tuer", "durchgang"):
                    _schalter(body, p, r, l)
                    q = r.p(l["s1"] + 0.18, p["boden_y"] + 1.05, -r.d / 2)
                    bau.schalter_lagen = [(float(q[0]), float(q[1]), float(q[2]), ri)]
            elif o["art"] == "durchgang" and o.get("markise"):
                _markise(body, p, r, l, lod, zufall)
    if lod == 0:
        for e in p["einrichtung"]:
            _ofen(body, p, R[e["wand"]], e)
        if float(p["kanten_fase"] or 0) > 0:
            _fasen(bau, body, p, R, dach)
        for ri, loecher in enumerate(alle_loecher):
            for l in loecher:
                if l["o"]["art"] in ("tuer", "tor") and l["o"].get("schwelle"):
                    _schwelle(body, p, R[ri], l)
    # Boden und Decke
    um = _innenumriss(R)
    if um is not None:
        boden = _versetzt(um, 0.02)
        if bau.fassade is not None and bau.fassade["plan"]["boden"]:
            B = np.asarray(boden)
            bau.fassade["inseln"][("boden",)] = {"s": (float(B[:, 0].min()), float(B[:, 0].max())),
                                                 "y": (float(B[:, 1].min()), float(B[:, 1].max())),
                                                 "dichte": float(bau.fassade["plan"]["dichte_innen"]),
                                                 "art": "boden", "welt": {"y": float(p["boden_y"])}}
            _flaeche_raster(body, boden, p["boden_y"], bau.fassade["material"], np.array([0, 1.0, 0]), None,
                            ton=(1.0, 1.0, 1.0), insel=("boden",))
        else:
            _flaeche_raster(body, boden, p["boden_y"], _mat(p, p["boden"]), np.array([0, 1.0, 0]),
                            1.0 if lod == 0 else None, ton=(0.85, 0.82, 0.78))
        if p["decke"] is not None:
            yd = p["boden_y"] + float(p["decke"])
            if bau.fassade is not None and bau.fassade["plan"]["decke"]:
                B = np.asarray(boden)
                bau.fassade["inseln"][("decke",)] = {"s": (float(B[:, 0].min()), float(B[:, 0].max())),
                                                     "y": (float(B[:, 1].min()), float(B[:, 1].max())),
                                                     "dichte": float(bau.fassade["plan"]["dichte_innen"]),
                                                     "art": "decke", "welt": {"y": yd}}
                bau.fassade["decke"] = {"umriss": B, "y": yd}
                _flaeche_raster(body, boden, yd, bau.fassade["material"], np.array([0, -1.0, 0]), None,
                                ton=(1.0, 1.0, 1.0), insel=("decke",))
            else:
                _flaeche_raster(body, boden, yd, _mat(p, "Plaster"), np.array([0, -1.0, 0]),
                                2.0 if lod == 0 else None, ton=(0.9, 0.9, 0.88))
            _flaeche_raster(body, boden, yd + 0.12, _mat(p, "Wood"), np.array([0, 1.0, 0]), None,
                            ton=(0.6, 0.6, 0.6))
    roof = None
    if dach is not None:
        roof_netz = _dach(bau, p, dach, lod, zufall)
        bau.dach_info = {"first_z": dach.first_z, "traufe": dach.traufe,
                         "oben": max(float(np.concatenate(t["P"])[:, 1].max()) for t in roof_netz.teile.values())}
        roof = Knoten("Roof", roof_netz, extras={"knetomati": {"baustein": "gebaeude", "teil": "dach",
                                                               "form": dach.form, "deckung": p["dach"]["deckung"],
                                                               "neigung_grad": round(math.degrees(dach.alpha), 2)}})
    for rohr in bau._fallrohre:
        body.anhaengen(rohr)
    body_k = Knoten("Body", body, kinder=kinder, extras={"knetomati": {"baustein": "gebaeude", "lod": lod}})
    bau.wurzeln = [body_k] + ([roof] if roof is not None else [])
    if entry is not None:
        bau.wurzeln.append(Knoten("Entry", None, t=entry.tolist(), extras={"knetomati": {
            "marker": "eingang", "oeffnung": eingang}}))
    else:
        bau.hinweise.append("keine Tür/kein Durchgang: kein Entry-Marker")
    # Ego-Maße (lichte Durchgänge) aus dem Plan
    for o in p["oeffnungen"]:
        if o["art"] in ("tuer", "tor", "durchgang", "rolltor") and (o["breite"] < EGO_DURCHGANG[0] - 1e-6
                                                                    or o["hoehe"] < EGO_DURCHGANG[1] - 1e-6):
            bau.hinweise.append(f"{o['name']}: lichtes Maß {o['breite']:.2f} × {o['hoehe']:.2f} m unter "
                                f"{EGO_DURCHGANG[0]} × {EGO_DURCHGANG[1]} m (Ego)")
    if bau.fassade is not None:
        _fassade_backen(bau, p, R, dach, body)
    if dach is not None and p["dach"].get("textur"):
        _dach_textur_backen(bau, p)
    if p["holz_textur"]:
        _holz_textur(bau, p)
    _patina(bau, p["abnutzung"], p["seed"], hoehe=None)
    # Richtwert Innenwände: große Grundfläche ohne Innenwand melden
    if um is not None and not any(w["innenwand"] for w in p["waende"]):
        flaeche = abs(_flaeche2(um))
        if flaeche > INNENWAND_AB_M2:
            bau.hinweise.append(f"begehbare Fläche {flaeche:.0f} m² über {INNENWAND_AB_M2:.0f} m² ohne Innenwand "
                                f"(Richtwert: Innenwände mit Türöffnungen vorsehen)")
    bau.info = {"knoten_pfade": knoten_pfade, "fenster_pfade": fenster_pfade, "dach_neigung_grad": round(math.degrees(dach.alpha), 2) if dach else None,
                "eingang": eingang, "abnutzung": p["abnutzung"], "lod": lod}
    bau.plan = p
    return bau


# ----------------------------------------------------------------------------------------------------------------------
# Grundriss-Beilage aus demselben Plan
# ----------------------------------------------------------------------------------------------------------------------
def grundriss(plan: dict | None = None, knoten_pfade: dict | None = None, fenster_pfade: dict | None = None) -> dict:
    """``beilagen/grundriss.json`` (Format 1) aus dem Plan – über core.dienste.grundriss.
    Fenster mit eigenem Knoten (``scheiben: klar``) bekommen Zusatzfelder ``knoten_fenster``, ``knoten_glas`` und ggf.
    ``knoten_bruch`` (Knotenpfade relativ zur Wurzel; Brüstung, Breite, Höhe stehen im selben Eintrag). Bewusst nicht
    ``knoten``: der steht im Format für bewegliche Öffnungen (mit Clip oder Gelenk)."""
    prog = os.path.abspath(os.path.join(HIER, "..", ".."))
    if prog not in sys.path:
        sys.path.insert(0, prog)
    from core.dienste import grundriss as gr
    p = plan_vollstaendig(plan)
    if knoten_pfade is None:
        knoten_pfade = bauen_knoten_pfade(p)
    if fenster_pfade is None:
        fenster_pfade = bauen_fenster_pfade(p)
    waende = [{"von": list(map(float, w["von"])), "nach": list(map(float, w["nach"])), "dicke": float(w["dicke"]),
               "name": w["name"]} for w in p["waende"]]
    oe = []
    for o in p["oeffnungen"]:
        e = {"art": GRUNDRISS_ART[o["art"]], "wand": o["wand"], "abstand": float(o["abstand"]),
             "breite": float(o["breite"]), "hoehe": float(o["hoehe"]), "bruestung": float(o["bruestung"])}
        if o["index"] in knoten_pfade:
            e["knoten"] = knoten_pfade[o["index"]]
        oe.append(e)
    hoehe = float(p["decke"]) if p["decke"] is not None else float(p["wand_hoehe"])
    raeume = p["raeume"]
    if raeume is None and any(w["innenwand"] for w in p["waende"]):
        raeume, _ = _raeume_auto(p, _rahmen(p))
    if raeume is None:
        # lichter Umriss nur aus den Außenwänden (Gehrung wie im Modell)
        um = _innenumriss(_rahmen(p))
        raeume = [{"name": "Raum_1", "polygon": [[round(float(x), 4) for x in q] for q in um], "begehbar": True}] \
            if um else []
    g = gr.geschoss_aus_waenden(waende, oe, raeume, name="EG", boden_y=float(p["boden_y"]), hoehe=hoehe)
    for o, e in zip(p["oeffnungen"], g["oeffnungen"]):
        for k, v in (fenster_pfade.get(o["index"]) or {}).items():
            e[f"knoten_{k}"] = v
    return gr.grundriss_aus_waenden(None, geschosse=[g], dach_knoten="Roof")


def bauen_fenster_pfade(p):
    """Knotenpfade der Fenster (wie ``_fenster_knoten``) ohne zu bauen."""
    if p["scheiben"] != "klar":
        return {}
    out = {}
    fenster = [o for o in p["oeffnungen"] if o["art"] in ("fenster", "schaufenster")]
    for i, o in enumerate(fenster):
        name = f"Body/Window_{i + 1:02d}"
        e = {"fenster": name}
        if o.get("glas") != "fehlt":
            e["glas"] = f"{name}/Glass"
            if p["glas_bruch"]:
                e["bruch"] = f"{name}/Glass_Broken"
        if p["laeden_gelenk"] and o.get("laeden") not in (None, "keine") and o["art"] == "fenster":
            w = o.get("laeden_winkel") or LADEN_STELLUNGEN.get(o["laeden"], [172, 172])
            r = WandRahmen(p["waende"][o["wand"]], np.array([0.0, 0.0]))
            mitte_xz = np.mean([q["von"] for q in p["waende"] if not q["innenwand"]], axis=0)
            r = WandRahmen(p["waende"][o["wand"]], mitte_xz)
            rechts = np.cross(-r.nrm(1), np.array([0, 1.0, 0]))
            e["laeden"] = [f"{name}/{'Laden_L' if np.dot(r.dir3(-sg), rechts) < 0 else 'Laden_R'}"
                           for sg, wi in ((1, w[0]), (-1, w[1])) if wi is not None]
        out[o["index"]] = e
    return out


def bauen_knoten_pfade(p):
    out = {}
    for o in p["oeffnungen"]:
        if o["art"] in ("tuer", "tor"):
            out[o["index"]] = f"Body/{'Tuer' if o['art'] == 'tuer' else 'Tor'}_{o['index']}"
        elif o["art"] == "rolltor":
            out[o["index"]] = f"Body/Rolltor_{o['index']}"
    return out


# ----------------------------------------------------------------------------------------------------------------------
# GLB schreiben
# ----------------------------------------------------------------------------------------------------------------------
def _srgb_lin(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c]


def glb_schreiben(pfad, bau: Bau, asset_extras=None, material_werte=None):
    buf = bytearray()
    views, accs = [], []

    def view(daten, ziel=None):
        while len(buf) % 4:
            buf.append(0)
        off = len(buf)
        buf.extend(daten)
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(daten)}
        if ziel:
            v["target"] = ziel
        views.append(v)
        return len(views) - 1

    def acc(arr, typ, ziel=34962, minmax=False):
        arr = np.ascontiguousarray(arr)
        if arr.dtype.kind == "f":
            arr = arr.astype(np.float32)
            ct = 5126
        elif arr.max(initial=0) < 65536:
            arr = arr.astype(np.uint16)
            ct = 5123
        else:
            arr = arr.astype(np.uint32)
            ct = 5125
        a = {"bufferView": view(arr.tobytes(), ziel), "componentType": ct, "count": int(len(arr)), "type": typ}
        if minmax:
            a["min"] = [float(x) for x in arr.min(0)]
            a["max"] = [float(x) for x in arr.max(0)]
        accs.append(a)
        return len(accs) - 1

    materialien, mat_index = [], {}
    werte = dict(MATERIALIEN, **(material_werte or {}))
    images, textures, samplers = [], [], []
    pt = getattr(bau, "patina", None)
    durchsichtig = dict(getattr(bau, "durchsichtig", {}) or {})
    benutzt = []

    def material(name):
        if name not in mat_index:
            farbe, met, rau = werte.get(name, ("#808080", 0.0, 0.8))
            m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": _srgb_lin(farbe) + [1.0],
                                                         "metallicFactor": met, "roughnessFactor": rau},
                 "extras": {"knetomati": {"platz": name}}}
            if name in bau.texturen:
                # eigene Textur (Farbregel: Faktor 1, COLOR_0 neutral, Alterung steht im Bild)
                if not samplers:
                    samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
                images.append({"bufferView": view(bau.texturen[name]), "mimeType": "image/png", "name": name})
                textures.append({"sampler": 0, "source": len(images) - 1, "name": name})
                m["pbrMetallicRoughness"] = {"baseColorFactor": [1.0, 1.0, 1.0, 1.0], "metallicFactor": 0.0,
                                             "roughnessFactor": 0.95, "baseColorTexture": {"index": len(textures) - 1}}
                m["extras"]["knetomati"] = {"textur": getattr(bau, "textur_art", {}).get(name, "putz"), "eigen": True}
            if pt is not None:
                m["extras"]["knetomati"]["patina"] = pt.beschreibung(name)
            if name in ("Fabric",):
                m["doubleSided"] = True
            if name in durchsichtig:
                # EINE dünne Scheibenfläche: BLEND + doubleSided, Alpha = Faktor × COLOR_0.a (kein MASK, kein Shader)
                m["alphaMode"] = "BLEND"
                m["doubleSided"] = True
                m["pbrMetallicRoughness"]["baseColorFactor"][3] = float(durchsichtig[name])
                m["extras"]["knetomati"]["durchsichtig"] = True
            mat_index[name] = len(materialien)
            materialien.append(m)
        return mat_index[name]

    nodes, meshes = [], []

    def knoten(k: Knoten):
        i = len(nodes)
        n = {"name": k.name}
        nodes.append(n)
        if any(abs(x) > 1e-9 for x in k.t):
            n["translation"] = [round(x, 6) for x in k.t]
        if any(abs(x) > 1e-9 for x in k.r[:3]):
            n["rotation"] = [float(x) for x in k.r]
        if k.extras:
            n["extras"] = k.extras
        if not getattr(k, "sichtbar", True):
            n["extensions"] = {"KHR_node_visibility": {"visible": False}}
            if "KHR_node_visibility" not in benutzt:
                benutzt.append("KHR_node_visibility")
        if pt is not None and k.netz is not None and k.netz.dreiecke():
            # Patina nur einmal: patina.glb verweigert einen zweiten Lauf auf diese Knoten
            n.setdefault("extras", {}).setdefault("knetomati", {})["patina"] = pt.beschreibung()
        if k.netz is not None and k.netz.dreiecke():
            prims = []
            for mat, d in sorted(k.netz.daten().items()):
                attr = {"POSITION": acc(d["P"], "VEC3", minmax=True), "NORMAL": acc(d["N"], "VEC3"),
                        "TEXCOORD_0": acc(d["UV"], "VEC2"),
                        "COLOR_0": acc(np.c_[np.clip(d["C"], 0, 1), np.clip(d["A"], 0, 1)], "VEC4")}
                prims.append({"attributes": attr, "indices": acc(d["I"].reshape(-1), "SCALAR", ziel=34963),
                              "material": material(mat), "mode": 4})
            meshes.append({"name": k.name, "primitives": prims})
            n["mesh"] = len(meshes) - 1
        if k.kinder:
            n["children"] = [knoten(c) for c in k.kinder]
        return i

    wurzeln = [knoten(w) for w in bau.wurzeln]
    gltf = {"asset": {"version": "2.0", "generator": "Knet-O-MatI bausteine_gebaeude"},
            "scene": 0, "scenes": [{"nodes": wurzeln}], "nodes": nodes, "meshes": meshes, "materials": materialien}
    if images:
        gltf["images"], gltf["textures"], gltf["samplers"] = images, textures, samplers
    if benutzt:
        gltf["extensionsUsed"] = benutzt
    if asset_extras:
        gltf["asset"]["extras"] = asset_extras
    gltf["bufferViews"] = views
    gltf["accessors"] = accs
    while len(buf) % 4:
        buf.append(0)
    gltf["buffers"] = [{"byteLength": len(buf)}]
    js = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode()
    js += b" " * (-len(js) % 4)
    ges = 12 + 8 + len(js) + 8 + len(buf)
    os.makedirs(os.path.dirname(os.path.abspath(pfad)), exist_ok=True)
    with open(pfad, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, ges))
        f.write(struct.pack("<I4s", len(js), b"JSON") + js)
        f.write(struct.pack("<I4s", len(buf), b"BIN\x00") + bytes(buf))


# ----------------------------------------------------------------------------------------------------------------------
# Messen und Liefern
# ----------------------------------------------------------------------------------------------------------------------
def messen(bau: Bau) -> dict:
    """Hülle, Dreiecke je Knoten, Materialplätze (ohne Blender)."""
    pts, je_knoten, mats = [], {}, set()
    verborgen = 0
    unsichtbar = _verborgene(bau)
    for k, M in bau.knoten():
        if k.netz is None:
            continue
        n = k.netz.dreiecke()
        if not n:
            continue
        if id(k) in unsichtbar:          # Budget gilt je sichtbarem Zustand
            verborgen += n
            continue
        je_knoten[k.name] = je_knoten.get(k.name, 0) + n
        for mat, d in k.netz.daten().items():
            mats.add(mat)
            pts.append(d["P"] @ M[:3, :3].T + M[:3, 3])
    P = np.concatenate(pts)
    mn, mx = P.min(0), P.max(0)
    return {"dreiecke": int(sum(je_knoten.values())), "dreiecke_je_knoten": je_knoten,
            "dreiecke_verborgen": int(verborgen),
            "masse_m": [round(float(x), 4) for x in mx - mn], "bbox_min": [round(float(x), 4) for x in mn],
            "bbox_max": [round(float(x), 4) for x in mx], "materialien": sorted(mats)}


def _verborgene(bau: Bau) -> set:
    """ids der Knoten, die im Grundzustand nicht zu sehen sind (``sichtbar=False`` samt Unterbaum)."""
    out = set()

    def gehe(k, aus):
        aus = aus or not getattr(k, "sichtbar", True)
        if aus:
            out.add(id(k))
        for c in k.kinder:
            gehe(c, aus)
    for w in bau.wurzeln:
        gehe(w, False)
    return out


def _dreiecke_welt(bau: Bau):
    """Alle sichtbaren Dreiecke in Weltlage mit Material und Knotenname (für Proben)."""
    tris, mats, knoten = [], [], []
    unsichtbar = _verborgene(bau)
    for k, M in bau.knoten():
        if k.netz is None or id(k) in unsichtbar:
            continue
        for mat, d in k.netz.daten().items():
            W = d["P"] @ M[:3, :3].T + M[:3, 3]
            tris.append(W[d["I"]])
            mats += [mat] * len(d["I"])
            knoten += [k.name] * len(d["I"])
    return np.concatenate(tris), np.array(mats), np.array(knoten)


def _erster_treffer(orig, richt, tris, block=256):
    """Index des ersten getroffenen Dreiecks je Strahl (−1 ohne Treffer) und Abstand (Möller–Trumbore)."""
    v0 = tris[:, 0]
    e1, e2 = tris[:, 1] - v0, tris[:, 2] - v0
    idx = np.full(len(orig), -1)
    dist = np.full(len(orig), np.inf)
    for s in range(0, len(orig), block):
        o, d = orig[s:s + block], richt[s:s + block]
        p = np.cross(d[:, None, :], e2[None])
        det = np.einsum("tj,rtj->rt", e1, p)
        gut = np.abs(det) > 1e-12
        inv = np.where(gut, 1.0 / np.where(gut, det, 1.0), 0.0)
        tv = o[:, None, :] - v0[None]
        u = np.einsum("rtj,rtj->rt", tv, p) * inv
        q = np.cross(tv, e1[None])
        v = np.einsum("rj,rtj->rt", d, q) * inv
        t = np.einsum("tj,rtj->rt", e2, q) * inv
        hit = gut & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6)
        t = np.where(hit, t, np.inf)
        k = t.argmin(1)
        tk = t[np.arange(len(k)), k]
        idx[s:s + block] = np.where(np.isfinite(tk), k, -1)
        dist[s:s + block] = tk
    return idx, dist


def rueckseiten_probe(bau: Bau, augen, strahlen_je_auge: int = 4000, seed: int = 0, zweiseitig=None) -> dict:
    """Rückseiten-Probe ohne Blender: von jedem Augpunkt Strahlen in alle Richtungen; trifft ein Strahl zuerst die
    Rückseite eines Dreiecks (Normale zeigt vom Auge weg), ist dort eine offene Rückseite sichtbar.
    Rückgabe {strahlen, treffer, rueckseiten, stellen: [{auge, punkt, material, knoten}]}."""
    if zweiseitig is None:            # doubleSided-Plätze: Fabric und die durchsichtigen Scheiben
        zweiseitig = ("Fabric",) + tuple(getattr(bau, "durchsichtig", {}) or {})
    tris, mats, knoten = _dreiecke_welt(bau)
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rng = np.random.default_rng(seed)
    erg = {"strahlen": 0, "treffer": 0, "rueckseiten": 0, "stellen": []}
    for auge in augen:
        d = rng.normal(size=(strahlen_je_auge, 3))
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        o = np.tile(np.asarray(auge, float), (len(d), 1))
        k, t = _erster_treffer(o, d, tris)
        treffer = k >= 0
        rueck = treffer & (np.einsum("ij,ij->i", n[np.maximum(k, 0)], d) > 0)
        rueck &= ~np.isin(mats[np.maximum(k, 0)], list(zweiseitig))
        erg["strahlen"] += len(d)
        erg["treffer"] += int(treffer.sum())
        erg["rueckseiten"] += int(rueck.sum())
        for i in np.nonzero(rueck)[0][:20]:
            erg["stellen"].append({"auge": [round(float(x), 2) for x in auge],
                                   "punkt": [round(float(x), 3) for x in o[i] + d[i] * t[i]],
                                   "material": str(mats[k[i]]), "knoten": str(knoten[k[i]])})
    return erg


def liefern(plan: dict | None, ordner, name: str | None = None, budget=None, log=print) -> dict:
    """modell.glb (LOD0), modell_lod1.glb (LOD1), beilagen/grundriss.json und gebaeude_info.json schreiben.
    budget: (LOD0, LOD1) – nur zum Melden. Rückgabe: Info mit Messwerten je Stufe."""
    p = plan_vollstaendig(plan)
    os.makedirs(ordner, exist_ok=True)
    info = {"name": name or p["name"], "stufen": {}, "hinweise": []}
    pfade = fpfade = None
    for lod, datei in ((0, "modell.glb"), (1, "modell_lod1.glb")):
        bau = bauen(p, lod)
        m = messen(bau)
        glb_schreiben(os.path.join(ordner, datei), bau, asset_extras={"knetomati": {
            "baustein": "gebaeude", "lod": lod, "abnutzung": p["abnutzung"]}})
        m["datei"] = datei
        if budget:
            m["budget"] = budget[lod]
            m["im_budget"] = m["dreiecke"] <= budget[lod]
        info["stufen"][lod] = m
        info["hinweise"] += [h for h in bau.hinweise if h not in info["hinweise"]]
        pfade = pfade or bau.info["knoten_pfade"]
        fpfade = bau.info["fenster_pfade"] if lod == 0 else fpfade
        info["dach_neigung_grad"] = bau.info["dach_neigung_grad"]
        if bau.fassade is not None and lod == 0:
            fa = bau.fassade
            info["fassade"] = {"material": fa["material"], "groesse": fa["plan"]["groesse"],
                               "texel_m": round(fa["texel_m"], 5), "inseln": len(fa["inseln"]),
                               "ziegelfelder": sum(1 for k in fa["inseln"] if k[0] == "feld")}
        log(f"LOD{lod}: {m['dreiecke']} Dreiecke, Maße {m['masse_m']}")
    gr = grundriss(p, pfade, fpfade)
    os.makedirs(os.path.join(ordner, "beilagen"), exist_ok=True)
    with open(os.path.join(ordner, "beilagen", "grundriss.json"), "w", encoding="utf-8") as f:
        json.dump(gr, f, ensure_ascii=False, indent=1)
    info["grundriss"] = "beilagen/grundriss.json"
    with open(os.path.join(ordner, "gebaeude_info.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    return info


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 2:
        print(__doc__.split("\n\n")[1])
        return 2
    with open(a[0], encoding="utf-8") as f:
        plan = json.load(f)
    info = liefern(plan, a[1])
    print(json.dumps({k: v for k, v in info.items() if k != "stufen"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
