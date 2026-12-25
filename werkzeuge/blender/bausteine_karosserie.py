"""Fahrzeug-Wrack-Baukasten: Karosserie als Loft, Fahrwerk, Innenraum, Wrack-Patina, Stapler-Teile.

Reiner Rechenteil (numpy), schreibt die GLB selbst wie ``bausteine_gebaeude.py`` – kein Blender nötig. Aus **einem
Plan** entstehen ``modell.glb`` (LOD0) und ``modell_lod1.glb`` (LOD1) mit demselben Knoten ``Body``, gleicher
Bodenlage und gleichen Öffnungen.

    import bausteine_karosserie as bk
    bau = bk.bauen(plan, lod=0)                      # Bau: Netz, Info (Dreiecke, Hülle, Plätze)
    erg = bk.liefern(plan, "ordner", budget=(6500, 980))   # GLBs + Patina (App-Python, braucht core.dienste)

Achsen wie überall: Meter, Y oben, vorne −Z, rechts +X, Ursprung Bodenmitte.

**Karosserie (Loft).** Seitenriss (``unten`` = Unterkante, ``guertel`` = Gürtellinie/Haube/Kofferraumdeckel,
``dach`` = Dachlinie über der Kabine), Draufsicht (``breite`` = halbe Breite, ``schulter`` = Einzug der Kabine) und ein
Querschnitt (Kanten­radien, Einzug der Seitenscheiben, Bauch) ergeben je Station einen gerundeten Querschnitt mit
fester Punktzahl. Die Kurven werden monoton kubisch (PCHIP) interpoliert, damit nichts überschwingt. Die Kabine wächst
aus der Haube heraus (Kabinenhöhe 0 = Punkte liegen flach auf der Haube) – deshalb ist die Hülle ein einziges
geschlossenes Netz mit gerundeter Front- und Heckfläche (Gitter, leicht gewölbt).
- **Radläufe:** echte Ausschnitte. Je Achse steigt die Unterkante der Seite auf einen Kreisbogen; darunter liegt ein
  geschlossenes Radhaus (Innenwand bei ``x_innen``, Decke).
- **Fenster:** echte Öffnungen (Frontscheibe, Heckscheibe, je zwei Seitenscheiben) mit Gummi-Laibung, dahinter eine
  geschlossene Innenverkleidung (Himmel, Türverkleidung, Boden, Stirnwand, Rückwand). Scheiben sind dünne
  zweiseitige Platten (GlassDark); ``fenster.offen`` lässt eine Scheibe teilweise herunter.
- **Scheinwerfer:** Topf in der Frontfläche; ``scheinwerfer.fehlt`` = Seite, deren Lampe fehlt (echte Öffnung mit
  Fassung), die andere bekommt eine Streuscheibe. Rückleuchten über den Baustein ``leuchte``.
- **Türfugen** auf der Hülle (``fugen.art`` „flach“ = Streifen, 2 Dreiecke je Abschnitt; „leiste“ = Baustein
  ``fuge``), Türgriffe als kleine Körper. **Haube** und **Kofferraumdeckel** (``haube``/``kofferraum``.kante) bekommen
  umlaufende Fugen; der Kofferraum kann mit ``herab`` die Heckfläche hinunter bis über die Stoßstange reichen.
- **Dach:** ``querschnitt.dach_woelbung`` wölbt Dach und Scheiben quer; ``raster.dach_toleranz`` setzt in der Kabine
  zusätzliche Stationen, bis die Dachlinie (A-/C-Säule) ohne sichtbaren Knick verläuft.

**Kabine mit Säulen** (``kabine.art`` = "saeulen", für neue Wracks empfohlen): Die Hülle endet zwischen den
Scheibenunterkanten an der Gürtellinie; darauf sitzen Rahmen (A-Säule → Dachrahmen → Heckscheibenrahmen), B- und
C-Säule und das Dach, gebaut auf der stetigen ``Kabinenflaeche``. Dazwischen je Scheibe **eine** dünne Fläche
(``scheiben.transparent``: alphaMode BLEND, doppelseitig, Alpha in der Textur, Schmutz am Rand), dahinter eine
geschlossene Innenschale (Türverkleidung, Fensterdichtung, Boden, Stirn-/Rückwand, Himmel, Hutablage).
**Scheinwerfer mit Reflektor** (``scheinwerfer.art`` = "reflektor"): Chromschale (Platz ``<name>_Leuchten``),
gewölbte Streuscheibe mit Riffelung (``<name>_Streuscheibe``, BLEND), leere Fassung mit Resten und Scherben,
Rückleuchten und Blinker mit Struktur. Der gemeinsame Platz ``Glass`` ist BLEND (Alpha 0,65).

**Fahrwerk:** ``rad`` (mit Nabenträger) und ``achse`` aus ``bausteine_fahrzeug.py``; die Lagerleisten der Achse
sitzen an der Radhaus-Innenwand und auf einem Längsträger (Rahmen) – Nabe → Achse → Rahmen sichtbar verbunden. Ein
platter Reifen entsteht mit ``schaden.stauchen`` (Rechenkern ``_schaden_rechnen.stauchen``) im Band unter der Felge;
die Felge sinkt um ``platt_tiefe``, die Achsseite geht mit.

**Innenraum:** weiche Polster (Sitze, Rückbank) mit Durchhang, eingerissener Fahrersitz, Armaturenbrett, Lenkrad mit
Säule. Sitze stehen auf dem Boden an ihrer Stelle (der Boden steigt am Radhaus), die Lehne wird gekürzt, wenn die
Kopfstütze sonst an den Himmel stößt.

**Wrack-Patina:** ``patina("alt")``. Die Hülle bekommt eine eigene Lacktextur (``textur.material``), gerechnet aus
``Patina.masken`` + ``abnutzung.lack_farbe`` je Texel; Gründe: Spritzwasser an Schwellern, Radlauf­kanten, Kanten der
Öffnungen, Laufspuren unter den Fensterkanten, Griffstellen an den Türgriffen, Ausbleichen auf den Oberseiten
(Sonne), Rost an Schwellern und Radläufen, Unterboden (``patina.unterboden``: dunkler Unterbodenschutz, Rost in
Flecken, auch an der Radhaus-Innenwand). **Scheiben** (``scheiben.staub`` > 0) bekommen einen eigenen Platz
``<name>_Scheibe`` mit Atlas-Textur (Farbe + Rauheit, je Scheibe ein Feld, LOD1 ein Feld mit gleichmäßigem Staub):
Staub setzt sich unten und am Gummi ab, Wasser hat senkrechte Bahnen ausgewaschen. Alle anderen Plätze bekommen die
Vertexschicht von ``patina``.

**Stapler-Teile:** ``hubmast``, ``gabeln`` (Mittenabstand 0,56 m), ``schutzdach`` (aus ``rohr``), ``sitz``.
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

import _schaden_rechnen as SR  # noqa: E402

# ----------------------------------------------------------------------------------------------------------------------
# Materialplätze (sRGB, Metall, Rauheit)
# ----------------------------------------------------------------------------------------------------------------------
MATERIALIEN = {
    "Steel": ("#8a9099", 0.75, 0.45),
    "SteelDark": ("#3b3e43", 0.7, 0.55),
    "Rust": ("#7a4127", 0.3, 0.85),
    "GlassDark": ("#1b2328", 0.1, 0.08),
    "Glass": ("#a9bec4", 0.1, 0.05),     # gemeinsamer Platz, gleich wie im Gebäude-Baukasten (BLEND, Alpha 0,65)
    "Rubber": ("#2a2a2a", 0.0, 0.9),
    "Fabric": ("#7d6a4a", 0.0, 0.95),
}

STANDARD_PLAN = {
    "name": "Fahrzeug",
    "laenge": 4.2,
    "breite": 1.82,
    "hoehe": 1.55,
    "seitenriss": {
        # [z, y]; vorne −Z
        "unten": [[-2.1, 0.30], [-1.98, 0.22], [-1.7, 0.19], [1.7, 0.19], [1.98, 0.23], [2.1, 0.32]],
        "guertel": [[-2.1, 0.70], [-1.92, 0.79], [-1.3, 0.86], [-0.95, 0.885], [0.92, 0.93], [1.75, 0.945],
                    [2.0, 0.925], [2.1, 0.84]],
        "dach": [[-0.95, 0.885], [-0.42, 1.535], [0.05, 1.55], [0.52, 1.53], [0.92, 0.93]],
    },
    "draufsicht": {
        "breite": [[-2.1, 0.70], [-2.03, 0.835], [-1.85, 0.89], [-1.2, 0.902], [1.3, 0.902], [1.9, 0.885],
                   [2.04, 0.835], [2.1, 0.75]],
        "schulter": 0.08,             # Kabine so viel schmaler als die Karosserie (je Seite, an der Gürtellinie)
    },
    "querschnitt": {
        "unten_radius": 0.10,         # untere Kante (Schweller)
        "schulter_hoehe": 0.18,       # Höhe der oberen Rundung (Schulter bis Haubenmitte)
        "schulter_exponent": 4.0,     # 2 = Ellipse, größer = kastiger
        "einzug": 0.18,               # Seitenscheiben neigen sich nach innen (Anteil der Kabinenbreite oben)
        "bauch": 0.012,               # Seitenwand: so viel schmaler oben/unten als in der Mitte
        "stufe": 0.03,                # Bodenstufe am Radhaus (Schwellerunterkante über der Bodenplatte)
        "dach_woelbung": 0.0,         # Querwölbung von Dach und Scheiben (m in der Mitte bei voller Kabinenhöhe)
    },
    "stationen": None,                # None = automatisch aus den Merkmalen; sonst Liste z
    # Stationsraster: größter Abstand (LOD0/LOD1); dach_toleranz (nur LOD0): zusätzliche Stationen, bis die Dachlinie
    # zwischen zwei Stationen höchstens so weit (m) von der Sehne abweicht (runde A-/C-Säulen ohne Knick); None = aus
    # stirn (nur LOD0): Stationen so weit hinter Nase und Heckende (Rundung der Enden)
    "raster": {"lod0": 0.32, "lod1": 0.7, "dach_toleranz": None, "stirn": [0.04, 0.12, 0.26]},
    "fenster": {
        "frontscheibe": [-0.90, -0.44],     # z-Bereich der Öffnung
        "heckscheibe": [0.56, 0.88],
        "seiten": [[-0.62, -0.05], [0.05, 0.56]],
        "offen": {},                  # {"links_0": 0.45}: Seite_Index -> geöffneter Anteil von oben
        "dicke": 0.035,               # Wandstärke Hülle -> Innenverkleidung
    },
    "tueren": {"kanten": [[-0.90, -0.015], [0.015, 0.90]], "griffe": True},
    # Haube und Kofferraumdeckel: Fugen (None = keine). ``kante`` = z der inneren Kante (an der Scheibe),
    # ``seite`` = Lage der Seitenfugen auf der Schulter (0 = Schulterkante, 1 = Kabinenansatz), ``stirn`` = Abstand
    # der Stirnkante vom Ende; ``herab`` (nur Kofferraum) = [halbe Breite, Höhe] – die Fuge läuft die Heckfläche
    # hinunter (Deckel bis zur Stoßstange), sonst endet der Deckel an der Stirnkante.
    "haube": {"kante": None, "seite": 0.35, "stirn": 0.05},
    "kofferraum": {"kante": None, "seite": 0.35, "stirn": 0.05, "herab": None},
    "fugen": {"art": "flach", "breite": 0.007},   # flach = Streifen auf der Hülle (2 Dreiecke je Abschnitt) | leiste
    # art „einfach“ = Topf mit flacher Streuscheibe (Glass); „reflektor“ = verchromte Reflektorschale (eigener Platz
    # ``<name>_Leuchten`` mit Atlas), gewölbte Streuscheibe mit Riffelung (``<name>_Streuscheibe``, alphaMode BLEND),
    # Blinker (Glass) und strukturierte Rückleuchten; die fehlende Lampe bleibt eine leere Fassung mit Reflektorresten
    "scheinwerfer": {"spalten": [0.52, 0.90], "fehlt": "links", "tiefe": 0.09, "art": "einfach", "textur": 256},
    "ruecklichter": {"breite": 0.24, "hoehe": 0.09, "x": 0.62, "y": None},
    "stossstangen": {"hoehe": 0.075, "tiefe": 0.04, "seitlich": 0.16, "y": None},   # None/False = keine
    "grill": True,
    "fahrwerk": {
        "achsen": [-1.33, 1.30],      # z der Achsen
        "spur": 1.56,
        "rad_d": 0.58,
        "rad_breite": 0.165,
        "segmente": 20,
        "speichen": 4,
        "traeger_d": 0.14,
        "radlauf_luft": 0.055,        # Luft über dem Reifen (Scheitel des Radlaufs)
        "radlauf_breite": None,       # halbe Breite des Radlauf-Bogens; None = Radradius + 0,09
        "lenkbar": [True, False],
        "daempfer": [True, False],
        "platt": "vorn_rechts",       # None | vorn_links | vorn_rechts | hinten_links | hinten_rechts
        "platt_tiefe": 0.075,         # so weit sinkt die Felge
        "rahmen": True,
    },
    "innenraum": {"sitze": True, "lenkrad": "links", "riss": True,
                  "vordersitze_z": None, "rueckbank_z": None},   # Kissenmitte; None = Dachbeginn + 0,85 / Dachende − 0,42
    "patina": {"stufe": "alt", "lack": "#6d8791", "ausbleichen": 0.55, "seed": 3, "rost": 1.0, "unterboden": 1.0},
    "textur": {"groesse": 1024, "material": None},   # None = "<name>_Lack"
    # Staub auf den Scheiben: eigene Scheibentextur (Atlas, je Scheibe ein Feld); staub 0 = GlassDark ohne Textur
    # transparent: Scheibentextur mit Alpha (alphaMode BLEND, doppelseitig, eine Fläche je Scheibe); alpha = [klar,
    # verschmutzt] – durch saubere Stellen sieht man klar, Staub sitzt vor allem am Rand und unten
    "scheiben": {"staub": 0.6, "groesse": 512, "material": None, "farbe": "#8c8270",   # None = "<name>_Scheibe"
                 "transparent": False, "alpha": [0.26, 0.88], "ton": "#33403f"},
    # Kabine: „huelle“ = Fenster als Öffnungen in der Hülle (alt); „saeulen“ = Dachrahmen auf freistehenden A-, B- und
    # C-Säulen, dazwischen gewölbte Einzelscheiben mit Dichtung (Gummi), Innenraum mit Türverkleidung, Himmel,
    # Stirn- und Rückwand. Säulen: [z am Fuß (Gürtellinie), z am Kopf (Dachrahmen)]; a_saeule/b_saeule = Mitte,
    # c_saeule = Vorderkante (Hinterkante = Heckscheibe). None = aus fenster/tueren. breite = [A, B] in m.
    "kabine": {"art": "huelle", "a_saeule": None, "b_saeule": None, "c_saeule": None, "breite": [0.075, 0.085],
               "tiefe": 0.045, "dichtung": 0.014, "glas_einzug": 0.01, "ueberlapp": 0.025, "holm": 0.86},
    "seed": 3,
}

PROFIL_LOD0 = ["boden", "innen_u", "innen_o", "lippe", "seite_u", "seite_o", "schulter_u", "schulter_m",
               "kabine", "fenster_u", "fenster_m", "fenster_o", "holm", "dach", "mitte"]
PROFIL_LOD1 = ["boden", "innen_u", "innen_o", "lippe", "schulter_u", "kabine", "holm", "mitte"]
# Kabinen-Querschnitt: (x-Anteil der Kabinenbreite ohne Einzug, Höhenanteil)
KABINE = {"kabine": (1.0, 0.0), "fenster_u": (None, 0.08), "fenster_m": (None, 0.5), "fenster_o": (None, 0.86),
          "holm": (0.93, 0.965), "dach": (0.5, 0.996), "mitte": (0.0, 1.0)}
GLAS_STAERKE = (0.28, 0.46)
GLASS_ALPHA = 0.65                   # gemeinsamer Platz Glass: alphaMode BLEND, Faktor-Alpha (wie bausteine_gebaeude)
STOSS_EINGESTECKT = 0.015            # so tief steckt die Stoßstange in der Hülle
STIRN_WOELBUNG = 0.035               # so weit wölben sich Front- und Heckfläche vor (LOD0)          # Lage der Scheibenflächen zwischen Hülle (0) und Verkleidung (1)


class PlanFehler(ValueError):
    pass


# ----------------------------------------------------------------------------------------------------------------------
# Plan
# ----------------------------------------------------------------------------------------------------------------------
def _mischen(std, ein, pfad="plan"):
    out = copy.deepcopy(std)
    for k, v in (ein or {}).items():
        if k not in std:
            raise PlanFehler(f"{pfad}: unbekannter Schlüssel {k!r}")
        if isinstance(std[k], dict) and isinstance(v, dict) and std[k] and k not in ("offen",):
            out[k] = _mischen(std[k], v, f"{pfad}.{k}")
        else:
            out[k] = copy.deepcopy(v)
    return out


def plan_vollstaendig(plan=None) -> dict:
    p = _mischen(STANDARD_PLAN, plan or {})
    fw = p["fahrwerk"]
    if fw["platt"] not in (None, "vorn_links", "vorn_rechts", "hinten_links", "hinten_rechts"):
        raise PlanFehler("fahrwerk.platt: None | vorn_links | vorn_rechts | hinten_links | hinten_rechts")
    if p["scheinwerfer"]["fehlt"] not in (None, "links", "rechts"):
        raise PlanFehler("scheinwerfer.fehlt: None | links | rechts")
    if p["innenraum"]["lenkrad"] not in ("links", "rechts", None):
        raise PlanFehler("innenraum.lenkrad: links | rechts | None")
    for k in p["fenster"]["offen"]:
        s, _, i = k.partition("_")
        if s not in ("links", "rechts") or not i.isdigit() or int(i) >= len(p["fenster"]["seiten"]):
            raise PlanFehler(f"fenster.offen: Schlüssel {k!r} (links_0, rechts_1, …)")
    if p["textur"]["material"] is None:
        p["textur"]["material"] = f"{p['name']}_Lack"
    if p["scheiben"]["material"] is None:
        p["scheiben"]["material"] = f"{p['name']}_Scheibe" if float(p["scheiben"]["staub"]) > 0 else "GlassDark"
    if p["fugen"]["art"] not in ("flach", "leiste"):
        raise PlanFehler("fugen.art: flach | leiste")
    if not 16 <= int(p["scheiben"]["groesse"]) <= 1024:
        raise PlanFehler("scheiben.groesse: 16 … 1024")
    kb = p["kabine"]
    if kb["art"] not in ("huelle", "saeulen"):
        raise PlanFehler("kabine.art: huelle | saeulen")
    if kb["art"] == "saeulen" and (len(p["fenster"]["seiten"]) != 2 or len(p["tueren"]["kanten"]) != 2):
        raise PlanFehler("kabine.art saeulen: genau zwei Seitenscheiben und zwei Türen je Seite")
    if not 0.5 <= float(kb["holm"]) <= 0.94:
        raise PlanFehler("kabine.holm: 0,5 … 0,94")
    sw = p["scheinwerfer"]
    if sw["art"] not in ("einfach", "reflektor"):
        raise PlanFehler("scheinwerfer.art: einfach | reflektor")
    if not 16 <= int(sw["textur"]) <= 1024:
        raise PlanFehler("scheinwerfer.textur: 16 … 1024")
    if p["scheiben"]["transparent"] and float(p["scheiben"]["staub"]) <= 0:
        raise PlanFehler("scheiben.transparent braucht scheiben.staub > 0 (Textur mit Alpha)")
    return p


# ----------------------------------------------------------------------------------------------------------------------
# Netz in Dateiachsen
# ----------------------------------------------------------------------------------------------------------------------
class KNetz:
    """Flächen (Vielecke) mit Material, Glättung, UV und Farbe je Ecke. Punkte in Dateiachsen."""

    def __init__(self, name="Teil"):
        self.name = name
        self.P = []
        self.F = []            # (idx, material, glatt)
        self.UV = {}           # Flächenindex -> [(u, v), …]
        self.C = {}            # Flächenindex -> [(r, g, b), …]

    def punkt(self, p):
        self.P.append((float(p[0]), float(p[1]), float(p[2])))
        return len(self.P) - 1

    def punkte(self, arr):
        k = len(self.P)
        for p in np.asarray(arr, float).reshape(-1, 3):
            self.P.append((float(p[0]), float(p[1]), float(p[2])))
        return list(range(k, len(self.P)))

    def flaeche(self, idx, mat, glatt=True, uv=None, farbe=None, hint=None):
        idx = list(idx)
        sauber = []
        for i in idx:                      # aufeinanderfolgende doppelte Punkte (zusammengefallene Gitterzeilen)
            if not sauber or (sauber[-1] != i and self.P[sauber[-1]] != self.P[i]):
                sauber.append(i)
        if len(sauber) > 1 and (sauber[0] == sauber[-1] or self.P[sauber[0]] == self.P[sauber[-1]]):
            sauber = sauber[:-1]
        if len(sauber) < 3:
            return None
        if uv is not None:
            uv = [uv[idx.index(i)] for i in sauber]
        if farbe is not None and not isinstance(farbe[0], (int, float)):
            farbe = [farbe[idx.index(i)] for i in sauber]
        if hint is not None and np.dot(self.normale_von(sauber), hint) < 0:
            sauber = sauber[::-1]
            uv = uv[::-1] if uv is not None else None
            if farbe is not None and not isinstance(farbe[0], (int, float)):
                farbe = farbe[::-1]
        self.F.append((tuple(sauber), mat, glatt))
        fi = len(self.F) - 1
        if uv is not None:
            self.UV[fi] = [tuple(map(float, q)) for q in uv]
        if farbe is not None:
            self.C[fi] = [tuple(farbe)] * len(sauber) if isinstance(farbe[0], (int, float)) else [tuple(c) for c in farbe]
        return fi

    def normale_von(self, idx):
        P = np.asarray([self.P[i] for i in idx])
        n = np.zeros(3)
        for k in range(len(P)):
            a, b = P[k], P[(k + 1) % len(P)]
            n += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])])
        return n

    def anhaengen(self, o, versatz=None):
        k = len(self.P)
        d = np.zeros(3) if versatz is None else np.asarray(versatz, float)
        self.P.extend((p[0] + d[0], p[1] + d[1], p[2] + d[2]) for p in o.P)
        f0 = len(self.F)
        for fi, (idx, m, g) in enumerate(o.F):
            self.F.append((tuple(i + k for i in idx), m, g))
            if fi in o.UV:
                self.UV[f0 + fi] = o.UV[fi]
            if fi in o.C:
                self.C[f0 + fi] = o.C[fi]
        return self

    def faerben(self, fn, material=None):
        """Farbe je Ecke mit fn(punkt) -> rgb multiplizieren."""
        for fi, (idx, m, _) in enumerate(self.F):
            if material is not None and m != material:
                continue
            alt = self.C.get(fi, [(1.0, 1.0, 1.0)] * len(idx))
            self.C[fi] = [tuple(a * b for a, b in zip(c, fn(self.P[i]))) for c, i in zip(alt, idx)]
        return self

    def material_ersetzen(self, alt, neu):
        self.F = [(i, neu if m == alt else m, g) for i, m, g in self.F]
        return self

    def dreiecke(self):
        return len(dreiecke_von(self)[0])

    def bbox(self):
        P = np.asarray(self.P) if self.P else np.zeros((1, 3))
        return P.min(0), P.max(0)

    def materialien(self):
        out = []
        for _, m, _ in self.F:
            if m not in out:
                out.append(m)
        return out


def dreiecke_von(netz):
    """Fächer-Triangulation ohne Nullflächen: (tris (T,3) Indizes, fläche_je_tri (T,) Flächenindex)."""
    P = np.asarray(netz.P, float)
    tris, quelle = [], []
    for fi, (idx, _, _) in enumerate(netz.F):
        for k in range(1, len(idx) - 1):
            a, b, c = idx[0], idx[k], idx[k + 1]
            if np.linalg.norm(np.cross(P[b] - P[a], P[c] - P[a])) > 1e-10:
                tris.append((a, b, c))
                quelle.append(fi)
    return np.asarray(tris, np.int64).reshape(-1, 3), np.asarray(quelle, np.int64)


def _orientieren(netz):
    """Umlaufsinn je zusammenhängendem Teil vereinheitlichen und nach außen drehen (für Baustein-Netze, deren
    Flächen erst Blender mit recalc_face_normals ausrichtet)."""
    F = [list(f[0]) for f in netz.F]
    if not F:
        return netz
    kanten = {}
    for fi, idx in enumerate(F):
        for k in range(len(idx)):
            a, b = idx[k], idx[(k + 1) % len(idx)]
            kanten.setdefault((min(a, b), max(a, b)), []).append((fi, a < b))
    gedreht = [None] * len(F)
    P = np.asarray(netz.P, float)
    for start in range(len(F)):
        if gedreht[start] is not None:
            continue
        gedreht[start] = False
        teil, stapel = [start], [start]
        while stapel:
            f = stapel.pop()
            idx = F[f]
            for k in range(len(idx)):
                a, b = idx[k], idx[(k + 1) % len(idx)]
                nb = kanten[(min(a, b), max(a, b))]
                if len(nb) != 2:
                    continue
                for g, vorwaerts in nb:
                    if g == f or gedreht[g] is not None:
                        continue
                    mein = (a < b) != gedreht[f]
                    sein = vorwaerts
                    gedreht[g] = (mein == sein)
                    teil.append(g)
                    stapel.append(g)
        c = np.mean([P[i] for f in teil for i in F[f]], axis=0)
        vol = 0.0
        for f in teil:
            idx = F[f][::-1] if gedreht[f] else F[f]
            for k in range(1, len(idx) - 1):
                vol += np.dot(P[idx[0]] - c, np.cross(P[idx[k]] - c, P[idx[k + 1]] - c))
        if vol < 0:
            for f in teil:
                gedreht[f] = not gedreht[f]
    neu = []
    for fi, (idx, m, g) in enumerate(netz.F):
        if gedreht[fi]:
            neu.append((tuple(reversed(idx)), m, g))
            if fi in netz.UV:
                netz.UV[fi] = netz.UV[fi][::-1]
            if fi in netz.C:
                netz.C[fi] = netz.C[fi][::-1]
        else:
            neu.append((idx, m, g))
    netz.F = neu
    return netz


_BS = None


def _bs():
    """bausteine.py (registriert rad, achse, fuge, leuchte, rohr …) ohne Blender laden."""
    global _BS
    if _BS is None:
        import bausteine
        _BS = bausteine
    return _BS


def baustein(art, parameter, materialien=None, orientieren=True) -> KNetz:
    """Baustein aus bausteine.py bauen und als KNetz in Dateiachsen zurückgeben (Blender (x, y, z) -> Datei
    (x, z, −y)). ``materialien``: {alt: neu} zum Umbenennen."""
    bs = _bs()
    netz = bs.bauen(art, dict(parameter, kollision=False) if "kollision" in bs.STANDARD.get(art, {}) else parameter)[0]
    k = KNetz(netz.name)
    k.P = [(v[0], v[2], -v[1]) for v in netz.verts]
    for idx, mi, glatt in netz.faces:
        name = netz.materialien[mi] if mi < len(netz.materialien) else "SteelDark"
        k.F.append((tuple(idx), (materialien or {}).get(name, name), bool(glatt)))
    return _orientieren(k) if orientieren else k


# ----------------------------------------------------------------------------------------------------------------------
# Interpolation
# ----------------------------------------------------------------------------------------------------------------------
def pchip(punkte):
    """Monotone kubische Interpolation (Fritsch–Carlson) über [[x, y], …]; außerhalb konstant."""
    a = np.asarray(sorted(punkte), float)
    xs, ys = a[:, 0], a[:, 1]
    if len(xs) == 1:
        return lambda x: np.full_like(np.asarray(x, float), ys[0])
    h = np.diff(xs)
    d = np.diff(ys) / h
    m = np.zeros(len(xs))
    m[0], m[-1] = d[0], d[-1]
    for k in range(1, len(xs) - 1):
        if d[k - 1] * d[k] > 0:
            w1, w2 = 2 * h[k] + h[k - 1], h[k] + 2 * h[k - 1]
            m[k] = (w1 + w2) / (w1 / d[k - 1] + w2 / d[k])

    def f(x):
        x = np.asarray(x, float)
        xc = np.clip(x, xs[0], xs[-1])
        k = np.clip(np.searchsorted(xs, xc) - 1, 0, len(xs) - 2)
        t = (xc - xs[k]) / h[k]
        t2, t3 = t * t, t * t * t
        return ((2 * t3 - 3 * t2 + 1) * ys[k] + (t3 - 2 * t2 + t) * h[k] * m[k] + (-2 * t3 + 3 * t2) * ys[k + 1]
                + (t3 - t2) * h[k] * m[k + 1])
    return f


def _schwelle(x, a, b):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


# ----------------------------------------------------------------------------------------------------------------------
# Hülle (Loft)
# ----------------------------------------------------------------------------------------------------------------------
class Huelle:
    """Loft aus Seitenriss, Draufsicht und Querschnitt. Gitter ``G`` (N Stationen × R Ringpunkte × 3); Ring:
    r = 0 Bodenmitte, r = 1…M−1 rechte Hälfte nach oben bis zur Dachmitte, dann linke Hälfte nach unten."""

    def __init__(self, p, lod=0):
        self.p = p
        self.lod = lod
        L = float(p["laenge"])
        self.woelbung = STIRN_WOELBUNG if lod == 0 else 0.0
        st = p.get("stossstangen")
        vor = (float(st["tiefe"]) - STOSS_EINGESTECKT) if (st and lod == 0) else 0.0
        self.z0, self.z1 = -L / 2 + self.woelbung + vor, L / 2 - self.woelbung - vor
        sr, dr, q = p["seitenriss"], p["draufsicht"], p["querschnitt"]
        self.f_unten = pchip(sr["unten"])
        self.f_guertel = pchip(sr["guertel"])
        dach = sorted(sr["dach"])
        self.dach_von, self.dach_bis = dach[0][0], dach[-1][0]
        self.f_dach = pchip(dach)
        self.f_breite = pchip(dr["breite"])
        self.schulter = float(dr["schulter"])
        self.q = q
        fw = p["fahrwerk"]
        self.rad_r = fw["rad_d"] / 2
        self.radlauf_a = float(fw["radlauf_breite"]) if fw["radlauf_breite"] else self.rad_r + 0.09
        self.radlauf_r = self.radlauf_a
        self.x_innen = rumpf_x(p)
        self.woelbung_dach = float(q.get("dach_woelbung") or 0.0)
        zz = np.linspace(self.dach_von, self.dach_bis, 64)
        self.h_max = max(float(np.max(self.f_dach(zz) - self.f_guertel(zz))), 1e-6)
        self.profil = PROFIL_LOD0 if lod == 0 else PROFIL_LOD1
        self.M = len(self.profil)
        self.R = 2 * self.M - 2
        self.v_profil = self._v_werte()
        self.z = np.asarray(self._stationen(), float)
        self.N = len(self.z)
        self.H = np.zeros((self.N, self.M, 2))
        for i, z in enumerate(self.z):
            self.H[i] = self.halbprofil(z)
        self.G = np.zeros((self.N, self.R, 3))
        for r in range(self.R):
            j = self.j_von(r)
            s = 1.0 if r <= self.M - 1 else -1.0
            self.G[:, r, 0] = s * self.H[:, j, 0]
            self.G[:, r, 1] = self.H[:, j, 1]
            self.G[:, r, 2] = self.z

    # -- Ringindex <-> Halbprofil -------------------------------------------------------------------------------------
    def j_von(self, r):
        return r if r <= self.M - 1 else self.R - r

    def r_von(self, j, seite):
        return j if seite > 0 else (self.R - j) % self.R

    # -- Station -------------------------------------------------------------------------------------------------------
    def kabinen_hoehe(self, z):
        z = np.asarray(z, float)
        h = np.where((z >= self.dach_von) & (z <= self.dach_bis), self.f_dach(z) - self.f_guertel(z), 0.0)
        return np.maximum(h, 0.0)

    def radlauf_y(self, z):
        """Unterkante der Seite: Radlauf als Halbellipse (Mitte auf der Schwellerstufe, Scheitel ``radlauf_luft``
        über dem Reifen, senkrechte Tangente an den Enden) oder die Schwellerstufe."""
        stufe = float(self.q["stufe"])
        y = float(self.f_unten(z)) + stufe
        for za in self.p["fahrwerk"]["achsen"]:
            d = z - za
            a = self.radlauf_a
            if abs(d) < a:
                yc = float(self.f_unten(za)) + stufe
                b = 2 * self.rad_r + float(self.p["fahrwerk"]["radlauf_luft"]) - yc
                y = max(y, yc + b * math.sqrt(max(1 - (d / a) ** 2, 0.0)))
        return y

    def _basis(self, z):
        """Grundgrößen des Querschnitts bei z (für ``halbprofil`` und ``kabinen_xy``)."""
        q = self.q
        yu, yg = float(self.f_unten(z)), float(self.f_guertel(z))
        b = float(self.f_breite(z))
        h = float(self.kabinen_hoehe(z))
        yn = self.radlauf_y(z)
        ru = min(float(q["unten_radius"]), 0.35 * (yg - yu))
        rt = min(float(q["schulter_hoehe"]), 0.42 * (yg - yu))
        ysh = yg - rt
        yn = min(yn, ysh - 0.06)
        bauch = float(q["bauch"])

        def x_seite(y):
            m, hh = (yu + ysh) / 2, max((ysh - yu) / 2, 1e-6)
            x = b - bauch * ((y - m) / hh) ** 2
            qq = min(max((yu + ru - y) / max(ru, 1e-6), 0.0), 1.0)
            return x - ru * (1 - math.sqrt(max(1 - qq * qq, 0.0)))

        bt = x_seite(ysh)
        n_o = float(q["schulter_exponent"])

        def deck(x):
            return ysh + rt * max(1 - (min(abs(x) / bt, 1.0)) ** n_o, 0.0) ** (1 / n_o)

        bk = min(b - self.schulter, bt - 0.02)
        return {"yu": yu, "yg": yg, "b": b, "h": h, "yn": yn, "ysh": ysh, "x_seite": x_seite, "bt": bt, "deck": deck,
                "bk": bk}

    def kabinen_xy(self, z, xf, yf):
        """Punkt (x, y) der Kabinenfläche bei z: ``xf`` = Anteil der Kabinenbreite, ``yf`` = Anteil der Kabinenhöhe
        (wie die Tabelle ``KABINE``, mit Dachwölbung)."""
        B = self._basis(z)
        x = B["bk"] * xf
        h = B["h"]
        return x, B["deck"](x) + h * yf + self.woelbung_dach * (1 - xf * xf) * min(h / self.h_max, 1.0)

    def halbprofil(self, z):
        """Halber Querschnitt (M × 2: x, y) von der Bodenmitte bis zur Dachmitte."""
        q = self.q
        B = self._basis(z)
        yu, b, h, yn, ysh = B["yu"], B["b"], B["h"], B["yn"], B["ysh"]
        x_seite, bt, deck, bk = B["x_seite"], B["bt"], B["deck"], B["bk"]
        xi = min(self.x_innen, 0.8 * b)
        e = float(q["einzug"])
        pts = {"boden": (0.0, yu), "innen_u": (xi, yu), "innen_o": (xi, yn)}
        xl = x_seite(yn)
        pts["lippe"] = (xl, yn)
        pts["seite_u"] = (x_seite(yn + 0.3 * (ysh - yn)), yn + 0.3 * (ysh - yn))
        pts["seite_o"] = (x_seite(yn + 0.7 * (ysh - yn)), yn + 0.7 * (ysh - yn))
        pts["schulter_u"] = (bt, ysh)
        xm = 0.5 * (bt + bk)
        pts["schulter_m"] = (xm, deck(xm))
        for name, (xf, yf) in KABINE.items():
            if xf is None:
                xf = 1.0 - e * yf
            elif name == "holm":
                xf = (1.0 - e) * xf
            elif name == "dach":
                xf = (1.0 - e) * xf
            x = bk * xf
            pts[name] = (x, deck(x) + h * yf + self.woelbung_dach * (1 - xf * xf) * min(h / self.h_max, 1.0))
        return np.array([pts[k] for k in self.profil])

    def _v_werte(self):
        """Feste v-Koordinate je Profilpunkt (Bogenlänge an einer Bezugsstation, 0 = Bodenmitte, 0,5 = Dachmitte),
        gleich für alle Stationen und Detailstufen."""
        alt = self.profil
        self.profil = PROFIL_LOD0
        self.M = len(PROFIL_LOD0)
        zr = 0.5 * (self.dach_von + self.dach_bis)
        H = self.halbprofil(zr)
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(H, axis=0), axis=1))])
        v = dict(zip(PROFIL_LOD0, 0.5 * s / s[-1]))
        self.profil = alt
        self.M = len(alt)
        return np.array([v[k] for k in alt])

    def _stationen(self):
        if self.p.get("stationen"):
            return sorted(float(z) for z in self.p["stationen"])
        z0, z1 = self.z0, self.z1
        merk = [z0, z1]
        if self.lod == 0:
            for d in (self.p.get("raster") or {}).get("stirn", [0.04, 0.12, 0.26]):
                merk += [z0 + float(d), z1 - float(d)]
        else:
            merk += [z0 + 0.12, z1 - 0.12]
        for za in self.p["fahrwerk"]["achsen"]:
            n = 7 if self.lod == 0 else 3
            for t in np.linspace(-math.pi / 2, math.pi / 2, n):
                merk.append(za + self.radlauf_a * math.sin(t))
        fe = self.p["fenster"]
        merk += [self.dach_von, self.dach_bis]
        saeulen = self.lod == 0 and self.p["kabine"]["art"] == "saeulen"
        if saeulen:
            # Säulen-Kabine: die Hülle endet oben an der Gürtellinie; Stationen nur an den Scheibenunterkanten
            merk += [fe["frontscheibe"][0], fe["heckscheibe"][1]]
        elif self.lod == 0:
            merk += list(fe["frontscheibe"]) + list(fe["heckscheibe"])
            for a, b in fe["seiten"]:
                merk += [a, b]
        else:
            merk += [0.5 * (self.dach_von + fe["frontscheibe"][1]), fe["heckscheibe"][0]]
        merk = sorted(merk)
        sauber = []
        for z in merk:
            if not sauber or z - sauber[-1] > 0.02:
                sauber.append(z)
        # auffüllen: höchstens raster.lod0 (0,32 m) bzw. raster.lod1 (0,7 m) Abstand
        rs = self.p.get("raster") or {}
        mx = float(rs.get("lod0", 0.32)) if self.lod == 0 else float(rs.get("lod1", 0.7))
        out = [sauber[0]]
        for z in sauber[1:]:
            n = int(math.ceil((z - out[-1]) / mx))
            for k in range(1, n):
                out.append(out[-1] + (z - out[-1]) / (n - k + 1))
            out.append(z)
        tol = rs.get("dach_toleranz")
        if self.lod == 0 and tol and not saeulen:
            out = self._dach_verfeinern(out, float(tol))
        return out

    def _dach_verfeinern(self, zs, tol, min_abstand=0.06):
        """Stationen in der Kabine halbieren, solange die Dachlinie zwischen zwei Stationen mehr als ``tol`` von der
        Sehne abweicht (höchstens vier Runden, nie enger als ``min_abstand``)."""
        def oben(z):
            return self.f_guertel(z) + self.kabinen_hoehe(z)

        for _ in range(4):
            neu = [zs[0]]
            for a, b in zip(zs[:-1], zs[1:]):
                if b > self.dach_von and a < self.dach_bis and b - a > 2 * min_abstand:
                    t = np.linspace(0, 1, 11)
                    z = a + t * (b - a)
                    abw = np.abs(oben(z) - (oben(a) + t * (oben(b) - oben(a))))
                    if float(abw.max()) > tol:
                        neu.append(0.5 * (a + b))
                neu.append(b)
            if len(neu) == len(zs):
                break
            zs = neu
        return zs

    def station_index(self, z):
        return int(np.argmin(np.abs(self.z - z)))

    # -- Fläche auswerten (bilinear auf dem Gitter, liegt damit genau auf dem Netz) --------------------------------
    def punkt(self, z, s, seite=1):
        """Punkt und Normale auf der Hülle bei z und Profil-Parameter s (Index im Halbprofil, gebrochen)."""
        i = int(np.clip(np.searchsorted(self.z, z) - 1, 0, self.N - 2))
        t = (z - self.z[i]) / (self.z[i + 1] - self.z[i])
        j = int(np.clip(math.floor(s), 0, self.M - 2))
        u = s - j

        def P(ii, jj):
            x, y = self.H[ii, jj]
            return np.array([seite * x, y, self.z[ii]])

        a = (1 - u) * P(i, j) + u * P(i, j + 1)
        b = (1 - u) * P(i + 1, j) + u * P(i + 1, j + 1)
        p = (1 - t) * a + t * b
        dz = b - a
        ds = (1 - t) * (P(i, j + 1) - P(i, j)) + t * (P(i + 1, j + 1) - P(i + 1, j))
        n = np.cross(ds, dz) * seite
        n = n / max(np.linalg.norm(n), 1e-12)
        if np.dot(n, [seite * 1.0, 0.3, 0.0]) < 0 and s < self.M - 1.5:
            n = -n
        return p, n

    def profil_index(self, name):
        return self.profil.index(name)


def rumpf_x(p):
    """Größte Lage der Radhaus-Innenwand, an der die Achse noch Platz für die Lenker hat (wie achse prüft)."""
    fw = p["fahrwerk"]
    h = fw["spur"] / 2
    innen = fw["rad_breite"] / 2 + 0.03
    dl = max(0.02, 0.15 * fw["traeger_d"])
    u_knie = -(innen + 0.008 + 0.6 * dl + 0.02)
    return h + u_knie - dl - 0.01


# ----------------------------------------------------------------------------------------------------------------------
# Karosserie bauen
# ----------------------------------------------------------------------------------------------------------------------
class Bau:
    def __init__(self, plan, lod):
        self.plan = plan
        self.lod = lod
        self.netz = KNetz("Body")
        self.huelle = None
        self.info = {}
        self.kanten = []            # Strecken (a, b) für die Lacktextur (Kanten: Radlauf, Schweller, Öffnungen)
        self.tropfkanten = []       # Strecken, unter denen Wasser abläuft (Fensterunterkanten)
        self.griffstellen = []      # (x, y, z, r)
        self.lippe = []             # Strecken der Radlauf-/Schwellerkante (Rost)
        self.stirn = {}             # vorn/hinten -> Flächenindizes der Stirnfläche
        self.textur = None          # PNG-Bytes der Lacktextur (nach ``lack_backen``)
        self.boden_linie = None     # Kabinenboden je Station ([z], [y]) aus der Innenverkleidung
        self.scheiben_felder = []   # je Scheibe ein Atlasfeld {name, breite, hoehe, schraeg}
        self.scheiben_textur = None  # (Farbe-PNG, Rauheit-PNG) nach ``scheiben_backen``
        self.patina = None
        self.kabine = None          # Kabinenflaeche (kabine.art „saeulen“)
        self.kabine_stirn = None    # (z Stirnwand, z Rückwand) der Innenschale
        self.leuchten_textur = None  # {platz: (Farbe-PNG, MR-PNG)} nach ``leuchten_backen``


def _uv_huelle(hu, i, r, u_max=0.82):
    u = u_max * (hu.z[i] - hu.z0) / (hu.z1 - hu.z0)
    v = hu.v_profil[hu.j_von(r)]
    return (u, 1.0 - v if r > hu.M - 1 else v)


def _karosserie(bau: Bau):
    p, lod = bau.plan, bau.lod
    hu = Huelle(p, lod)
    bau.huelle = hu
    netz = bau.netz
    N, R, M = hu.N, hu.R, hu.M
    lack = p["textur"]["material"]
    idx = np.array(netz.punkte(hu.G.reshape(-1, 3))).reshape(N, R)
    fe = p["fenster"]

    def stationen_in(a, b):
        return [i for i in range(N - 1) if hu.z[i] >= a - 1e-6 and hu.z[i + 1] <= b + 1e-6]

    # --- Öffnungen (Quads (i, r)) ---
    oeffnungen = []        # [{name, quads: set, art}]
    saeulen = lod == 0 and p["kabine"]["art"] == "saeulen"
    if saeulen:
        # Kabine oberhalb der Gürtellinie offen (Unterkante Front- bis Unterkante Heckscheibe), dort setzt
        # ``_kabine_saeulen`` Dachrahmen, Säulen und Scheiben auf
        jk = hu.profil_index("kabine")
        i_a, i_b = hu.station_index(fe["frontscheibe"][0]), hu.station_index(fe["heckscheibe"][1])
        oeffnungen.append({"name": "Kabine", "quads": {(i, r) for i in range(i_a, i_b) for r in range(jk, R - jk)},
                           "art": "kabine"})
    elif lod == 0:
        jh = hu.profil_index("holm")
        quads = {(i, r) for i in stationen_in(*fe["frontscheibe"]) for r in range(jh, R - jh)}
        oeffnungen.append({"name": "Frontscheibe", "quads": quads, "art": "front"})
        quads = {(i, r) for i in stationen_in(*fe["heckscheibe"]) for r in range(jh, R - jh)}
        oeffnungen.append({"name": "Heckscheibe", "quads": quads, "art": "heck"})
        ju, jo = hu.profil_index("fenster_u"), hu.profil_index("fenster_o")
        for k, (a, b) in enumerate(fe["seiten"]):
            for seite, sname in ((1, "rechts"), (-1, "links")):
                rs = range(ju, jo) if seite > 0 else range(R - jo, R - ju)
                quads = {(i, r) for i in stationen_in(a, b) for r in rs}
                oeffnungen.append({"name": f"Seite_{sname}_{k}", "quads": quads, "art": "seite",
                                   "offen": float(fe["offen"].get(f"{sname}_{k}", 0.0)), "seite": seite})
    alle_offen = set().union(*[o["quads"] for o in oeffnungen]) if oeffnungen else set()
    # --- Glasflächen in LOD1 (geschlossene dunkle Flächen statt Öffnungen) ---
    glas_lod1 = set()
    if lod == 1:
        jk, jh = hu.profil_index("kabine"), hu.profil_index("holm")
        for i in range(N - 1):
            zm = 0.5 * (hu.z[i] + hu.z[i + 1])
            if hu.kabinen_hoehe(zm) > 0.15:
                glas_lod1 |= {(i, r) for r in list(range(jk, jh)) + list(range(R - jh, R - jk))}
                if zm < fe["frontscheibe"][1] + 0.02 or zm > fe["heckscheibe"][0] - 0.02:
                    glas_lod1 |= {(i, r) for r in range(jh, R - jh)}
    # --- Hülle ---
    for i in range(N - 1):
        for r in range(R):
            if (i, r) in alle_offen:
                continue
            r2 = (r + 1) % R
            q = [idx[i, r], idx[i, r2], idx[i + 1, r2], idx[i + 1, r]]
            uv = [_uv_huelle(hu, i, r), _uv_huelle(hu, i, r2), _uv_huelle(hu, i + 1, r2), _uv_huelle(hu, i + 1, r)]
            if r2 == 0:
                uv[1] = (uv[1][0], 1.0)
                uv[2] = (uv[2][0], 1.0)
            if (i, r) in glas_lod1:
                mat = p["scheiben"]["material"]
                uv = [scheiben_uv(p, None, 0.5, 0.5)] * 4 if mat != "GlassDark" else None
            else:
                mat = lack
            netz.flaeche(q, mat, True, uv=uv)
    # Ausrichtung: Dachmitte muss nach oben zeigen
    ir = int(np.argmax(hu.kabinen_hoehe(hu.z)))
    f_dach = [k for k, f in enumerate(netz.F) if set(f[0]) >= {idx[ir, M - 1], idx[ir + 1, M - 1]}]
    if f_dach and netz.normale_von(netz.F[f_dach[0]][0])[1] < 0:
        for k in range(len(netz.F)):
            ii, m, g = netz.F[k]
            netz.F[k] = (tuple(reversed(ii)), m, g)
            if k in netz.UV:
                netz.UV[k] = netz.UV[k][::-1]
    a, b, c = hu.G[ir, M - 1], hu.G[ir, M], hu.G[ir + 1, M]
    kanon = 1.0 if np.cross(b - a, c - a)[1] > 0 else -1.0     # Gitter-Umlauf (i,r),(i,r+1),(i+1,r+1) zeigt nach außen?
    # --- Front- und Heckfläche ---
    _stirn(bau, hu, idx, vorn=True)
    _stirn(bau, hu, idx, vorn=False)
    # --- Kanten für die Textur: Radlauflippe/Schweller, Stirnkanten ---
    jl = hu.profil_index("lippe")
    for s in (1, -1):
        r = hu.r_von(jl, s)
        for i in range(N - 1):
            bau.kanten.append((hu.G[i, r], hu.G[i + 1, r]))
            bau.lippe.append((hu.G[i, r], hu.G[i + 1, r]))
    for i in (0, N - 1):
        for r in range(R):
            bau.kanten.append((hu.G[i, r], hu.G[i, (r + 1) % R]))
    if saeulen:
        _kabine_saeulen(bau, hu, idx, kanon)
    else:
        if lod == 0:
            _innenverkleidung(bau, hu, idx, oeffnungen, kanon)
        bau.info["oeffnungen"] = {o["name"]: len(o["quads"]) for o in oeffnungen}
    bau.info["stationen"] = int(N)
    bau.info["ringpunkte"] = int(R)
    return hu


def _stirn(bau, hu, idx, vorn=True):
    """Front- bzw. Heckfläche als Gitter: Zeilen = Ringpunkte j (links ↔ rechts), Spalten = Anteile der Breite.
    Vorne mit Scheinwerfertöpfen."""
    p, lod, netz = bau.plan, bau.lod, bau.netz
    lack = p["textur"]["material"]
    i = 0 if vorn else hu.N - 1
    H = hu.H[i]
    M = hu.M
    z_end = hu.z[i]
    sw = p["scheinwerfer"]
    if lod == 0 and vorn:
        spalten = sorted({0.0, 0.28, float(sw["spalten"][0]), float(sw["spalten"][1]), 1.0})
    elif lod == 0:
        spalten = [0.0, 0.5, 1.0]
    else:
        spalten = [0.0, 1.0]
    C = sorted({-c for c in spalten} | set(spalten))
    k0 = C.index(0.0)
    ymin, ymax = H[1:, 1].min(), H[:, 1].max()
    ym, hm = 0.5 * (ymin + ymax), max(0.5 * (ymax - ymin), 1e-6)
    bulge = hu.woelbung
    rich = -1.0 if vorn else 1.0
    u0 = 0.84 if vorn else 0.92
    V = {}

    def uv_von(q):
        return (u0 + 0.075 * (q[1] - ymin) / max(ymax - ymin, 1e-6), 0.5 + 0.48 * q[0] / 0.95)

    # Zeilen: Ringpunkte ab innen_u. innen_o und die Lippe liegen auf gleicher Höhe (Schwellerstufe): zwischen
    # ihnen gibt es keine Zellen (sonst waagrechte Nullstreifen); beide Zeilen liegen auf derselben Linie
    j_io = hu.profil_index("innen_o")
    zeilen = list(range(1, M))
    for j in zeilen:
        x, y = H[j]
        wy = max(1 - ((y - ym) / hm) ** 2, 0.0)
        for k, c in enumerate(C):
            if c == 1.0:
                V[(j, k)] = idx[i, hu.r_von(j, 1)]
            elif c == -1.0:
                V[(j, k)] = idx[i, hu.r_von(j, -1)]
            elif j == M - 1:
                V[(j, k)] = idx[i, M - 1]
            elif j == 1 and k == k0:
                V[(j, k)] = idx[i, 0]
            else:
                V[(j, k)] = netz.punkt((c * x, y, z_end + rich * bulge * (1 - c * c) * wy))
    loch = set()
    if lod == 0 and vorn:
        jl = _lampen_zeile(hu, i)
        for seite in (1, -1):
            ka = C.index(seite * float(sw["spalten"][0]) if seite > 0 else -float(sw["spalten"][1]))
            for jj in (jl, jl + 1):
                loch.add((jj, ka))
            kb = ka + 1
            rand = [V[(jl, ka)], V[(jl, kb)], V[(jl + 1, kb)], V[(jl + 2, kb)], V[(jl + 2, ka)], V[(jl + 1, ka)]]
            if seite < 0:
                rand = rand[::-1]
            fehlt = sw["fehlt"] == ("rechts" if seite > 0 else "links")
            if sw["art"] == "reflektor":
                _scheinwerfer_reflektor(bau, rand, seite, fehlt)
            else:
                _scheinwerfer_topf(bau, rand, seite, fehlt=fehlt)
    flaechen = []
    for j, j2 in zip(zeilen[:-1], zeilen[1:]):
        if j == j_io:
            continue
        for k in range(len(C) - 1):
            if (j, k) in loch:
                continue
            q = [V[(j, k)], V[(j, k + 1)], V[(j2, k + 1)], V[(j2, k)]]
            uv = [uv_von(netz.P[t]) for t in q]
            fi = netz.flaeche(q, lack, True, uv=uv, hint=(0, 0, rich))
            if fi is not None:
                flaechen.append(fi)
    bau.stirn["vorn" if vorn else "hinten"] = flaechen


def _lampen_zeile(hu, i):
    """Unterste Ringzeile der Scheinwerfer (Loch über zwei Zeilen: seite_o bis schulter_m)."""
    return hu.profil_index("seite_o")


def _scheinwerfer_topf(bau, rand, seite, fehlt):
    """Topf hinter einem Loch in der Frontfläche (Wände, Boden), mit Fassung; ohne ``fehlt`` mit Streuscheibe.
    ``rand``: Lochrand (Punktindizes, umlaufend)."""
    netz = bau.netz
    tiefe = float(bau.plan["scheinwerfer"]["tiefe"])
    P = np.array([netz.P[e] for e in rand])
    c = P.mean(0)
    n = len(rand)
    hinten = [netz.punkt(c + 0.8 * (q - c) + np.array([0, 0, tiefe])) for q in P]
    achse = c + np.array([0, 0, tiefe / 2])
    for k in range(n):
        a, b = rand[k], rand[(k + 1) % n]
        qa, qb = hinten[k], hinten[(k + 1) % n]
        mitte = 0.25 * (P[k] + P[(k + 1) % n] + np.array(netz.P[qa]) + np.array(netz.P[qb]))
        netz.flaeche([a, b, qb, qa], "SteelDark", False, hint=achse - mitte)
        bau.kanten.append((P[k], P[(k + 1) % n]))
    netz.flaeche(hinten, "Rust" if fehlt else "Steel", False, hint=(0, 0, -1))
    hc = c + np.array([0, 0, tiefe])
    d = (P[:, 1].max() - P[:, 1].min()) * 0.25
    f = baustein("rohr", {"punkte": [[hc[0], hc[1], hc[2] + 0.002], [hc[0], hc[1], hc[2] - 0.035]],
                          "durchmesser": d, "seiten": 6, "flansche": "keine", "material": "SteelDark"})
    netz.anhaengen(f)
    if not fehlt:
        lin = [netz.punkt(q + np.array([0, 0, 0.006])) for q in P]
        netz.flaeche(lin, "Glass", False, hint=(0, 0, -1))


def _innenverkleidung(bau, hu, idx, oeffnungen, kanon):
    """Innenverkleidung der Kabine (versetzte Hülle, nach innen gerichtet), Boden, Stirn- und Rückwand, Laibungen
    der Öffnungen und Scheiben."""
    p, netz = bau.plan, bau.netz
    d = float(p["fenster"]["dicke"])
    jf = hu.profil_index("seite_u")
    i0 = hu.station_index(hu.dach_von)
    i1 = hu.station_index(hu.dach_bis)
    M, R = hu.M, hu.R
    rs = list(range(jf, R - jf + 1))          # Ringpunkte der Verkleidung (rechts unten -> Dach -> links unten)
    # versetzte Punkte (2D-Normale des Halbprofils nach innen)
    L = {}
    for i in range(i0, i1 + 1):
        H = hu.H[i]
        for r in rs:
            j = hu.j_von(r)
            s = 1.0 if r <= M - 1 else -1.0
            a = H[max(j - 1, 0)]
            b = H[min(j + 1, M - 1)]
            t = b - a
            n = np.array([t[1], -t[0]])          # nach außen (Profil läuft gegen den Uhrzeigersinn)
            n /= max(np.linalg.norm(n), 1e-9)
            x, y = H[j] - d * n
            if j == M - 1:
                x = 0.0
            L[(i, r)] = netz.punkt((s * x, y, hu.z[i]))
    offen = set().union(*[o["quads"] for o in oeffnungen]) if oeffnungen else set()
    stoff, boden_mat, wand = "Fabric", "Rubber", "SteelDark"
    jk = hu.profil_index("kabine")
    for i in range(i0, i1):
        for r in rs[:-1]:
            if (i, r) in offen:
                continue
            j = min(hu.j_von(r), hu.j_von(r + 1))
            mat = stoff if j >= jk else wand
            q = [L[(i, r)], L[(i, r + 1)], L[(i + 1, r + 1)], L[(i + 1, r)]]
            if kanon > 0:
                q = q[::-1]
            netz.flaeche(q, mat, True)
    # Boden (zwischen den unteren Verkleidungspunkten) – nach oben
    rl, rr = rs[-1], rs[0]
    for i in range(i0, i1):
        netz.flaeche([L[(i, rr)], L[(i + 1, rr)], L[(i + 1, rl)], L[(i, rl)]], boden_mat, False, hint=(0, 1, 0))
    bau.info["boden_y"] = round(float(netz.P[L[(i0, rr)]][1]), 4)
    bau.boden_linie = ([float(hu.z[i]) for i in range(i0, i1 + 1)],
                       [float(netz.P[L[(i, rr)]][1]) for i in range(i0, i1 + 1)])     # Boden je Station (z, y)
    # Stirnwand (vorn, Blick nach hinten) und Rückwand
    for i, h in ((i0, (0, 0, 1)), (i1, (0, 0, -1))):
        ring = [L[(i, r)] for r in rs]
        c = np.mean([netz.P[t] for t in ring], axis=0)
        ci = netz.punkt(c)
        for k in range(len(ring)):
            netz.flaeche([ring[k], ring[(k + 1) % len(ring)], ci], wand, False, hint=h)
    # Laibungen und Scheiben
    for o in oeffnungen:
        Q = o["quads"]
        if not Q:
            continue
        mitte = np.mean([hu.G[i, r] for (i, r) in Q], axis=0)
        rand = []
        for (i, r) in Q:
            for (di, dr, a, b) in ((-1, 0, (i, r), (i, r + 1)), (1, 0, (i + 1, r), (i + 1, r + 1)),
                                   (0, -1, (i, r), (i + 1, r)), (0, 1, (i, r + 1), (i + 1, r + 1))):
                if (i + di, r + dr) not in Q:
                    rand.append((a, b))
        for a, b in rand:
            A, B = idx[a[0], a[1] % R], idx[b[0], b[1] % R]
            q = [A, B, L[(b[0], b[1])], L[(a[0], a[1])]]
            pm = np.mean([netz.P[t] for t in q], axis=0)
            netz.flaeche(q, "Rubber", False, hint=mitte - pm)
            # Tropfkante: untere Kante der Seitenscheiben (Wasser läuft vom Gummi die Tür hinunter)
            if o["art"] == "seite" and a[0] != b[0]:
                j = hu.j_von(a[1])
                if j == hu.profil_index("fenster_u"):
                    bau.tropfkanten.append((hu.G[a[0], a[1] % R], hu.G[b[0], b[1] % R]))
                    bau.kanten.append((hu.G[a[0], a[1] % R], hu.G[b[0], b[1] % R]))
        _scheibe(bau, hu, idx, L, o, kanon)


def _scheibe(bau, hu, idx, L, o, kanon):
    """Zweiseitige Scheibe in einer Öffnung (Außen- und Innenfläche zwischen Hülle und Verkleidung)."""
    netz = bau.netz
    Q = sorted(o["quads"])
    offen = float(o.get("offen", 0.0))
    R = hu.R
    mat = bau.plan["scheiben"]["material"]
    mit_uv = mat != "GlassDark"
    # Feld im Scheiben-Atlas: waagrecht = z (Seite) bzw. x (Front/Heck), senkrecht = y über der Öffnung
    ecken = np.array([hu.G[i, r % R] for (i0, r0) in Q for (i, r) in ((i0, r0), (i0 + 1, r0 + 1))])
    k_h = 2 if o["art"] == "seite" else 0
    h0, h1 = float(ecken[:, k_h].min()), float(ecken[:, k_h].max())
    y0, y1 = float(ecken[:, 1].min()), float(ecken[:, 1].max())
    zelle = len(bau.scheiben_felder)
    bau.scheiben_felder.append({"name": o["name"], "breite": h1 - h0, "hoehe": y1 - y0,
                                "schraeg": o["art"] != "seite"})

    def uv_von(ids):
        if not mit_uv:
            return None
        out = []
        for t in ids:
            q = netz.P[t]
            out.append(scheiben_uv(bau.plan, zelle, (q[k_h] - h0) / max(h1 - h0, 1e-6),
                                   (q[1] - y0) / max(y1 - y0, 1e-6)))
        return out

    def lage(i, r, t):
        a = np.array(netz.P[idx[i, r % R]])
        b = np.array(netz.P[L[(i, r)]])
        return a + t * (b - a)

    if o["art"] != "seite" or offen <= 0.0:
        for t, aussen in ((GLAS_STAERKE[0], True), (GLAS_STAERKE[1], False)):
            V = {}
            for (i, r) in Q:
                for key in ((i, r), (i, r + 1), (i + 1, r + 1), (i + 1, r)):
                    if key not in V:
                        V[key] = netz.punkt(lage(key[0], key[1], t))
                q = [V[(i, r)], V[(i, r + 1)], V[(i + 1, r + 1)], V[(i + 1, r)]]
                if (kanon > 0) != aussen:
                    q = q[::-1]
                # Staub sitzt außen: die Innenfläche bleibt sauberes GlassDark
                netz.flaeche(q, mat if aussen else "GlassDark", True, uv=uv_von(q) if aussen else None)
        return
    # teilweise geöffnete Seitenscheibe: Scheibe bis (1 − offen) der Fensterhöhe, mit Oberkante
    rs = sorted({r for _, r in Q})
    i_s = sorted({i for i, _ in Q})
    s = o["seite"]
    r_unten = rs[0] if s > 0 else rs[-1] + 1
    r_oben = rs[-1] + 1 if s > 0 else rs[0]
    hoehe = 1.0 - offen
    reihen = [0.0, hoehe * 0.5, hoehe]

    def pkt(i, f, t):
        rr = r_unten + (r_oben - r_unten) * f
        r0 = int(math.floor(rr)) if s > 0 else int(math.ceil(rr))
        r1 = r0 + 1 if s > 0 else r0 - 1
        u = abs(rr - r0)
        return (1 - u) * lage(i, r0, t) + u * lage(i, r1, t)

    stationen = i_s + [i_s[-1] + 1]
    schichten = {}
    for t in GLAS_STAERKE:
        schichten[t] = {(i, k): netz.punkt(pkt(i, f, t)) for i in stationen for k, f in enumerate(reihen)}
    for t, aussen in ((GLAS_STAERKE[0], True), (GLAS_STAERKE[1], False)):
        V = schichten[t]
        for a, b in zip(stationen[:-1], stationen[1:]):
            for k in range(len(reihen) - 1):
                q = [V[(a, k)], V[(a, k + 1)], V[(b, k + 1)], V[(b, k)]]
                netz.flaeche(q, mat if aussen else "GlassDark", True,
                             hint=np.array([s, 0.0, 0.0]) * (1 if aussen else -1), uv=uv_von(q) if aussen else None)
    A, B = schichten[GLAS_STAERKE[0]], schichten[GLAS_STAERKE[1]]
    k = len(reihen) - 1
    for a, b in zip(stationen[:-1], stationen[1:]):
        q = [A[(a, k)], A[(b, k)], B[(b, k)], B[(a, k)]]
        netz.flaeche(q, mat, False, hint=(0, 1, 0), uv=uv_von(q))


# ----------------------------------------------------------------------------------------------------------------------
# Kabine mit Säulen (kabine.art = "saeulen")
# ----------------------------------------------------------------------------------------------------------------------
class Kabinenflaeche:
    """Kabinenfläche als stetige Funktion ``S(z, t, seite)``: t = 0 Gürtellinie (Kabinenansatz), t = ``t_holm``
    Dachrahmen (Oberkante der Seitenscheiben), t = 1 Dachmitte. t ist die Bogenlänge des Querschnitts an der höchsten
    Station (0…1), ``laenge`` ihre Länge in m. Die Fläche stimmt an den Ringpunkten mit der Hülle überein."""

    def __init__(self, hu, holm=0.86):
        self.hu = hu
        e = float(hu.q["einzug"])
        seite = [(1 - e * yf, yf) for yf in (0.0, 0.08, 0.3, 0.5, 0.7) if yf < holm - 1e-6] + [(1 - e * holm, holm)]
        self.k_holm = len(seite) - 1
        xh = (1 - e) * 0.93
        pfad = seite + [(xh, 0.965)] + [(xh * f, 0.965 + 0.035 * math.sqrt(1 - f * f)) for f in (0.8, 0.6, 0.4, 0.2, 0.0)]
        self.pfad = np.array(pfad)
        zz = np.linspace(hu.dach_von, hu.dach_bis, 41)
        self.z_ref = float(zz[int(np.argmax(hu.kabinen_hoehe(zz)))])
        xy = np.array([hu.kabinen_xy(self.z_ref, a, b) for a, b in self.pfad])
        s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
        self.laenge = float(s[-1])
        self.t = s / s[-1]
        self.t_holm = float(self.t[self.k_holm])
        # v der Hüllen-UV an den Ringpunkten (gleiche Lacktextur-Belegung wie die Hülle)
        tk, vk = [], []
        for name in ("kabine", "fenster_u", "fenster_m", "fenster_o", "holm", "dach", "mitte"):
            xf, yf = KABINE[name]
            if xf is None:
                xf = 1.0 - e * yf
            elif name in ("holm", "dach"):
                xf = (1.0 - e) * xf
            if yf <= holm:
                t = float(np.interp(yf, self.pfad[:self.k_holm + 1, 1], self.t[:self.k_holm + 1]))
            else:
                t = float(np.interp(xf, self.pfad[self.k_holm:, 0][::-1], self.t[self.k_holm:][::-1]))
            tk.append(t)
            vk.append(float(hu.v_profil[PROFIL_LOD0.index(name)]) if hu.lod == 0 else 0.0)
        o = np.argsort(tk)
        self.t_knoten, self.v_knoten = np.array(tk)[o], np.array(vk)[o]
        self._cache = {}

    def m_zu_t(self, m):
        return float(m) / self.laenge

    def S(self, z, t, seite=1):
        key = (round(float(z), 7), round(float(t), 7))
        if key not in self._cache:
            tt = min(max(float(t), 0.0), 1.0)
            xf = float(np.interp(tt, self.t, self.pfad[:, 0]))
            yf = float(np.interp(tt, self.t, self.pfad[:, 1]))
            self._cache[key] = self.hu.kabinen_xy(float(z), xf, yf)
        x, y = self._cache[key]
        return np.array([seite * x, y, float(z)])

    def N(self, z, t, seite=1):
        e = 1e-3
        t0, t1 = max(t - e, 0.0), min(t + e, 1.0)
        n = np.cross(self.S(z, t1, seite) - self.S(z, t0, seite), self.S(z + e, t, seite) - self.S(z - e, t, seite))
        n = n / max(np.linalg.norm(n), 1e-12)
        if np.dot(n, [seite * 1.0, 1.0, 0.0]) < 0:
            n = -n
        return n

    def P(self, z, t, seite=1, ab=0.0):
        return self.S(z, t, seite) + self.N(z, t, seite) * ab

    def uv(self, z, t, seite):
        hu = self.hu
        v = float(np.interp(t, self.t_knoten, self.v_knoten))
        return (0.82 * (z - hu.z0) / (hu.z1 - hu.z0), v if seite > 0 else 1.0 - v)

    def dz_fuer_breite(self, z, t, richtung, breite):
        """Versatz in z (bei festem t), der quer zur Linie ``richtung`` (3D) die Breite ``breite`` ergibt."""
        e = 1e-3
        sz = (self.S(z + e, t) - self.S(z - e, t)) / (2 * e)
        d = np.asarray(richtung, float)
        d = d / max(np.linalg.norm(d), 1e-12)
        quer = sz - d * np.dot(sz, d)
        return float(breite / max(np.linalg.norm(quer), 1e-6))


def _linie(fuss, kopf, t, t_holm, begrenzt=True):
    f = t / t_holm
    if begrenzt:
        f = min(max(f, 0.0), 1.0)
    return fuss + (kopf - fuss) * f


def _t_von_linie(fuss, kopf, z, t_holm):
    """t, bei dem die Linie (fuss → kopf) die Stelle z erreicht (begrenzt auf 0 … t_holm)."""
    if abs(kopf - fuss) < 1e-9:
        return 0.0 if (z - fuss) * 1.0 >= 0 else t_holm
    return float(min(max((z - fuss) / (kopf - fuss), 0.0), 1.0)) * t_holm


def kabine_plan(bau, kf: Kabinenflaeche) -> dict:
    """Aufteilung der Kabinenfläche in (z, t): Rahmen (A-Säule, Dachrahmen und Heckscheibenrahmen längs t = t_holm),
    B-Säule (Mitte z(t)), C-Säule (von der Vorderkante z(t) bis zur Unterkante der Heckscheibe), Dach dazwischen."""
    p, hu = bau.plan, bau.huelle
    kb, fe = p["kabine"], p["fenster"]
    z_front = float(hu.z[hu.station_index(fe["frontscheibe"][0])])      # Unterkante Frontscheibe (Station)
    z_heck = float(hu.z[hu.station_index(fe["heckscheibe"][1])])        # Unterkante Heckscheibe (Station)
    a = kb["a_saeule"] or [z_front, float(fe["frontscheibe"][1])]
    tk = p["tueren"]["kanten"]
    zb = 0.5 * (float(tk[0][1]) + float(tk[1][0]))
    b = kb["b_saeule"] or [zb, zb + 0.02]
    c = kb["c_saeule"] or [float(fe["seiten"][1][1]), float(fe["seiten"][1][1]) - 0.08]
    return {"z_front": z_front, "z_heck": z_heck, "z_dach_v": float(a[1]), "z_dach_h": float(fe["heckscheibe"][0]),
            "b": [float(b[0]), float(b[1])], "c": [float(c[0]), float(c[1])], "t_holm": kf.t_holm,
            "breite": [float(w) for w in kb["breite"]]}


def _gitter(bau, kf, zeilen, ab, mat, hint_innen=False, uv_fn=None, mat_fn=None, glatt=True):
    """Flächengitter auf der Kabinenfläche: ``zeilen`` = Liste von Zeilen [(z, t, seite), …] gleicher Länge.
    ``ab`` = Abstand längs der Normale (Zahl oder fn(z, t)). Gibt (Punktindizes, Normalen) je Zeile zurück."""
    netz = bau.netz
    G, NN = [], []
    for zeile in zeilen:
        gi, gn = [], []
        for z, t, s in zeile:
            a = ab(z, t) if callable(ab) else ab
            n = kf.N(z, t, s)
            gi.append(netz.punkt(kf.S(z, t, s) + n * a))
            gn.append(n)
        G.append(gi)
        NN.append(gn)
    for k in range(len(G) - 1):
        for m in range(len(G[k]) - 1):
            q = [G[k][m], G[k][m + 1], G[k + 1][m + 1], G[k + 1][m]]
            par = [zeilen[k][m], zeilen[k][m + 1], zeilen[k + 1][m + 1], zeilen[k + 1][m]]
            hint = NN[k][m] + NN[k][m + 1] + NN[k + 1][m + 1] + NN[k + 1][m]
            if hint_innen:
                hint = -hint
            m_ = mat_fn(k, m) if mat_fn else mat
            uv = uv_fn(q, par, m_) if uv_fn else None
            netz.flaeche(q, m_, glatt, uv=uv, hint=hint)
    return G, NN


def _quer_zeile(z, t_rand, n):
    """Zeile quer über die Kabine bei z: von links (t_rand) über die Dachmitte (t = 1) nach rechts."""
    ts = [t_rand + (1.0 - t_rand) * f for f in np.linspace(0, 1, n + 1)]
    return [(z, t, -1) for t in ts[:-1]] + [(z, t, 1) for t in ts[::-1]]


def _kasten(bau, kf, zeilen_o, zeilen_i, s, lack, tiefe, rand_innen=True, enden=False):
    """Profil auf der Kabinenfläche (Säule, Rahmen): ``zeilen_o`` = Zeilen [(z, t, ab), …] der Außenhaut (erste und
    letzte Zelle Gummi = Dichtung, dazwischen Lack mit Hüllen-UV), ``zeilen_i`` = Zeilen [(z, t), …] der Innenseite
    (Stoff, Abstand −tiefe). Seitenwände Gummi; ``enden`` schließt Anfang und Ende."""
    netz = bau.netz
    io = [[netz.punkt(kf.P(z, t, s, a)) for (z, t, a) in zeile] for zeile in zeilen_o]
    ii = [[netz.punkt(kf.P(z, t, s, -tiefe)) for (z, t) in zeile] for zeile in zeilen_i]
    for k in range(len(io) - 1):
        za = 0.5 * (zeilen_o[k][0][0] + zeilen_o[k][-1][0])
        ta = 0.5 * (zeilen_o[k][0][1] + zeilen_o[k][-1][1])
        nk = kf.N(za, ta, s)
        mitte = 0.5 * (np.array(netz.P[io[k][0]]) + np.array(netz.P[io[k][-1]]))
        for m in range(len(io[k]) - 1):
            q = [io[k][m], io[k][m + 1], io[k + 1][m + 1], io[k + 1][m]]
            rand = m == 0 or (m == len(io[k]) - 2 and rand_innen)
            uv = None if rand else [kf.uv(zeilen_o[kk][mm][0], zeilen_o[kk][mm][1], s)
                                    for kk, mm in ((k, m), (k, m + 1), (k + 1, m + 1), (k + 1, m))]
            netz.flaeche(q, "Rubber" if rand else lack, True, uv=uv, hint=nk)
        for m in range(len(ii[k]) - 1):
            netz.flaeche([ii[k][m], ii[k][m + 1], ii[k + 1][m + 1], ii[k + 1][m]], "Fabric", True, hint=-nk)
        for o_ in (0, -1):
            q = [io[k][o_], io[k + 1][o_], ii[k + 1][o_], ii[k][o_]]
            pm = np.mean([netz.P[t_] for t_ in q], axis=0)
            netz.flaeche(q, "Rubber", False, hint=pm - mitte)
            bau.kanten.append((np.array(netz.P[io[k][o_]]), np.array(netz.P[io[k + 1][o_]])))
    if enden:
        for k, rich in ((0, -1), (len(io) - 1, 1)):
            ring = io[k] + ii[k][::-1]
            c = np.mean([netz.P[t_] for t_ in ring], axis=0)
            nb = io[k + rich] if 0 <= k + rich < len(io) else io[k - rich]
            weg = c - np.mean([netz.P[t_] for t_ in nb], axis=0)
            ci = netz.punkt(c)
            for e in range(len(ring)):
                netz.flaeche([ring[e], ring[(e + 1) % len(ring)], ci], "Rubber", False, hint=weg)
    return io, ii


def _kabine_saeulen(bau, hu, idx, kanon):
    """Kabine aus Rahmen (A-Säule → Dachrahmen → Heckscheibenrahmen), B- und C-Säule, Dach und Einzelscheiben (je
    Scheibe eine dünne Fläche, Material doppelseitig), dazu Türverkleidung, Fensterdichtung an der Gürtellinie, Boden,
    Stirn- und Rückwand. Die Hülle ist zwischen Unterkante Front- und Unterkante Heckscheibe oberhalb der Gürtellinie
    offen."""
    p, netz = bau.plan, bau.netz
    kb = p["kabine"]
    kf = Kabinenflaeche(hu, float(kb["holm"]))
    kp = kabine_plan(bau, kf)
    bau.kabine = kf
    th = kf.t_holm
    g = float(kb["dichtung"])
    ov = float(kb["ueberlapp"])
    tiefe = float(kb["tiefe"])
    t_in = tiefe - 0.006                    # Säulen innen etwas flacher als das Dach (kein Flimmern am Himmel)
    einzug = float(kb["glas_einzug"])
    lack = p["textur"]["material"]
    schm = p["scheiben"]["material"]
    mit_uv = schm != "GlassDark"
    zf, zh = kp["z_front"], kp["z_heck"]
    zdv, zdh = kp["z_dach_v"], kp["z_dach_h"]
    wa, wb = kp["breite"]
    glasflaechen = {}

    def t_breite(z, w):
        """Breite w (m) quer zum Rahmen als t-Spanne bei z."""
        e = 2e-3
        st = np.linalg.norm(kf.S(z, th + e) - kf.S(z, th - e)) / (2 * e)
        return min(w / max(st, 1e-6), 1.8 * th)

    def glas(name, zeilen, k_h, schraeg):
        """Scheibe als eine Fläche je Gitterzelle (Material doppelseitig), Feld im Scheiben-Atlas."""
        pts = np.array([kf.P(z, t, s, -einzug) for zeile in zeilen for (z, t, s) in zeile])
        h0, h1 = float(pts[:, k_h].min()), float(pts[:, k_h].max())
        y0, y1 = float(pts[:, 1].min()), float(pts[:, 1].max())
        zelle = len(bau.scheiben_felder)
        bau.scheiben_felder.append({"name": name, "breite": h1 - h0, "hoehe": y1 - y0, "schraeg": schraeg})

        def uvf(q, par, m):
            if not mit_uv:
                return None
            return [scheiben_uv(p, zelle, (netz.P[i][k_h] - h0) / max(h1 - h0, 1e-6),
                                (netz.P[i][1] - y0) / max(y1 - y0, 1e-6)) for i in q]
        n0 = len(netz.F)
        _gitter(bau, kf, zeilen, -einzug, schm, uv_fn=uvf)
        glasflaechen[name] = len(netz.F) - n0

    # z-Stationen des Rahmens: dicht an der geneigten Front- und Heckscheibe, locker über den Türen
    z_rahmen = sorted(set([round(z, 5) for z in list(np.linspace(zf, zdv, 6)) +
                           list(np.linspace(zdv, zdh, max(2, int(math.ceil((zdh - zdv) / 0.4)) + 1))) +
                           list(np.linspace(zdh, zh, 4))]))

    # --- Frontscheibe: von der Unterkante bis unter den Dachrahmen, seitlich unter die A-Säule ---
    zs = list(np.linspace(zf, zdv, 6)) + [zdv + ov]
    glas("Frontscheibe", [_quer_zeile(z, max(th - 0.5 * t_breite(z, wa) + kf.m_zu_t(ov), 0.0), 4) for z in zs], 0,
         True)
    # --- Heckscheibe ---
    zs = [zdh - ov] + list(np.linspace(zdh, zh, 5))
    glas("Heckscheibe", [_quer_zeile(z, max(th - 0.5 * t_breite(z, wa) + kf.m_zu_t(ov), 0.0), 4) for z in zs], 0,
         True)
    # --- Seitenscheiben (vorn: Rahmenfuß–B, hinten: B–C), oben unter den Rahmen ---
    fe = p["fenster"]
    bm, cv = kp["b"], kp["c"]
    for k in range(2):
        for s, sname in ((1, "rechts"), (-1, "links")):
            offen = float(fe["offen"].get(f"{sname}_{k}", 0.0))
            zeilen = []
            for f in np.linspace(0.0, 1.0, 4):
                t_o = th + 0.5 * t_breite(zdv, wa) - kf.m_zu_t(ov)
                t = f * (t_o if offen <= 0 else th * (1.0 - offen))
                if k == 0:
                    z0, z1 = zf, _linie(bm[0], bm[1], t, th)
                else:
                    z0, z1 = _linie(bm[0], bm[1], t, th), _linie(cv[0], cv[1], t, th) + ov
                zeilen.append([(z, t, s) for z in np.linspace(z0, z1, 5)])
            glas(f"Seite_{sname}_{k}", zeilen, 2, False)

    for s in (1, -1):
        # --- Rahmen: A-Säule vom Windlauf die Frontscheibe hinauf, Dachrahmen über den Türen, hinunter bis zur
        # Heckablage; außen Lack mit Dichtungsstreifen, Seiten Gummi, innen Stoff ---
        zo, zi = [], []
        zz = [zf - 0.03] + z_rahmen + [zh + 0.03]
        for z in zz:
            w = t_breite(z, wa)
            t0, t1 = max(th - 0.5 * w, 0.0), th + 0.5 * w
            fg = min(0.3, kf.m_zu_t(g) / max(t1 - t0, 1e-6))
            zo.append([(z, t0 + f * (t1 - t0), 0.002) for f in (0.0, fg, 1 - fg, 1.0)])
            zi.append([(z, t0), (z, t1)])
        _kasten(bau, kf, zo, zi, s, lack, t_in, enden=True)
        # --- B-Säule: von der Gürtellinie bis in den Rahmen ---
        zo, zi = [], []
        for t in np.linspace(0.0, th, 3):
            zm = _linie(bm[0], bm[1], t, th)
            d = 0.5 * kf.dz_fuer_breite(zm, t, [0, 1, 0], wb)
            fg = min(0.3, g / wb)
            zo.append([(zm - d + f * 2 * d, t, 0.002) for f in (0.0, fg, 1 - fg, 1.0)])
            zi.append([(zm - d, t), (zm + d, t)])
        _kasten(bau, kf, zo, zi, s, lack, t_in)
        # --- C-Säule: von der Vorderkante (Seitenscheibe) bis zur Heckablage, unter dem Rahmen ---
        zo, zi = [], []
        for t in np.linspace(0.0, th, 4):
            z0 = _linie(cv[0], cv[1], t, th)
            fg = min(0.3, g / max(zh + 0.002 - z0, 1e-6))
            zo.append([(z0 + f * (zh + 0.002 - z0), t, 0.002) for f in (0.0, fg, 0.4, 0.75, 1.0)])
            zi.append([(z0 + f * (zh - z0), t) for f in (0.0, 0.5, 1.0)])
        _kasten(bau, kf, zo, zi, s, lack, t_in, rand_innen=False)

    # --- Dach: Haut (Lack, Dichtungsstreifen vorn/hinten), Himmel (Stoff), Kanten (Gummi); seitlich bis an den Rahmen
    gt = kf.m_zu_t(g)
    zr = [zdv, zdv + g] + list(np.linspace(zdv + g, zdh - g, max(2, int(math.ceil((zdh - zdv) / 0.3)) + 1)))[1:-1] + \
        [zdh - g, zdh]

    def dach_zeile(z):
        t0 = th + 0.5 * t_breite(z, wa) - kf.m_zu_t(0.004)
        tr = [t0] + [t0 + (1 - t0) * f for f in (0.4, 0.75, 1.0)]
        return [(z, t, -1) for t in tr[:-1]] + [(z, t, 1) for t in tr[::-1]]

    zeilen = [dach_zeile(z) for z in zr]
    nz = len(zr) - 1
    del gt

    def dach_mat(k, m):
        return "Rubber" if k in (0, nz - 1) else lack

    def dach_uv(q, par, m_):
        return [kf.uv(z, t, s) for (z, t, s) in par] if m_ == lack else None

    Go, _ = _gitter(bau, kf, zeilen, 0.0, lack, uv_fn=dach_uv, mat_fn=dach_mat)
    Gi, _ = _gitter(bau, kf, zeilen, -tiefe, "Fabric", hint_innen=True)
    nm = len(zeilen[0]) - 1
    umlauf = [(0, m) for m in range(nm + 1)] + [(k, nm) for k in range(1, nz + 1)] + \
             [(nz, m) for m in range(nm - 1, -1, -1)] + [(k, 0) for k in range(nz - 1, 0, -1)]
    c_dach = np.mean([netz.P[i] for zeile in Go for i in zeile], axis=0)
    for e_ in range(len(umlauf)):
        (k1, m1), (k2, m2) = umlauf[e_], umlauf[(e_ + 1) % len(umlauf)]
        q = [Go[k1][m1], Go[k2][m2], Gi[k2][m2], Gi[k1][m1]]
        pm = np.mean([netz.P[i] for i in q], axis=0)
        netz.flaeche(q, "Rubber", False, hint=pm - c_dach)
        if k1 == k2:
            bau.kanten.append((np.array(netz.P[Go[k1][m1]]), np.array(netz.P[Go[k2][m2]])))

    # --- Dichtung unter Front- und Heckscheibe (auf Windlauf bzw. Heckablage) ---
    for z0, z1 in ((zf - g, zf + 0.002), (zh - 0.002, zh + g)):
        _gitter(bau, kf, [_quer_zeile(z, 0.0, 5) for z in (z0, z1)], 0.004, "Rubber")

    _kabine_innen(bau, hu, idx, hu.station_index(zf), hu.station_index(zh))
    bau.info["oeffnungen"] = glasflaechen
    bau.info["kabine"] = {"art": "saeulen", "z_front": round(zf, 4), "z_heck": round(zh, 4),
                          "z_dach": [round(zdv, 4), round(zdh, 4)], "t_holm": round(th, 4),
                          "b_saeule": [round(x, 3) for x in bm], "c_saeule": [round(x, 3) for x in cv],
                          "breite": [wa, wb]}
    return kp


def _kabine_innen(bau, hu, idx, i_a, i_b):
    """Innenschale unter der Gürtellinie: Türverkleidung, Fensterdichtung (Deckel zwischen Hülle und Verkleidung),
    Boden, Stirnwand (unter der Frontscheibe) und Rückwand (unter der Heckscheibe)."""
    p, netz = bau.plan, bau.netz
    d = float(p["fenster"]["dicke"])
    M, R = hu.M, hu.R
    jf, jk = hu.profil_index("seite_u"), hu.profil_index("kabine")
    rechts = list(range(jf, jk + 1))
    links = list(range(R - jk, R - jf + 1))
    L = {}
    for i in range(i_a, i_b + 1):
        H = hu.H[i]
        for r in rechts + links:
            j = hu.j_von(r)
            s = 1.0 if r <= M - 1 else -1.0
            t = H[min(j + 1, M - 1)] - H[max(j - 1, 0)]
            n = np.array([t[1], -t[0]])
            n /= max(np.linalg.norm(n), 1e-9)
            x, y = H[j] - d * n
            L[(i, r)] = netz.punkt((s * x, y, hu.z[i]))
    for i in range(i_a, i_b):
        for rs, s in ((rechts, 1), (links, -1)):
            for r in rs[:-1]:
                netz.flaeche([L[(i, r)], L[(i, r + 1)], L[(i + 1, r + 1)], L[(i + 1, r)]], "SteelDark", True,
                             hint=(-s, 0.15, 0.0))
        # Fensterdichtung: Deckel von der Hülle zur Verkleidung (oben auf der Tür)
        for r, rl in ((jk, jk), (R - jk, R - jk)):
            netz.flaeche([idx[i, r], idx[i + 1, r], L[(i + 1, rl)], L[(i, rl)]], "Rubber", False, hint=(0, 1, 0))
            a_, b_ = hu.G[i, r], hu.G[i + 1, r]
            bau.kanten.append((a_, b_))
            bau.tropfkanten.append((a_, b_))
        netz.flaeche([L[(i, jf)], L[(i + 1, jf)], L[(i + 1, R - jf)], L[(i, R - jf)]], "Rubber", False, hint=(0, 1, 0))
    bau.info["boden_y"] = round(float(netz.P[L[(i_a, jf)]][1]), 4)
    bau.boden_linie = ([float(hu.z[i]) for i in range(i_a, i_b + 1)],
                       [float(netz.P[L[(i, jf)]][1]) for i in range(i_a, i_b + 1)])
    for i, h in ((i_a, (0, 0, 1)), (i_b, (0, 0, -1))):
        ring = [L[(i, r)] for r in rechts] + [idx[i, r] for r in range(jk + 1, R - jk)] + [L[(i, r)] for r in links]
        c = np.mean([netz.P[t] for t in ring], axis=0)
        ci = netz.punkt(c)
        for k in range(len(ring)):
            netz.flaeche([ring[k], ring[(k + 1) % len(ring)], ci], "SteelDark", False, hint=h)
    bau.kabine_stirn = (float(hu.z[i_a]), float(hu.z[i_b]))


# ----------------------------------------------------------------------------------------------------------------------
# Leuchten mit Reflektor (scheinwerfer.art = "reflektor")
# ----------------------------------------------------------------------------------------------------------------------
LEUCHTEN_FELD = {"reflektor": 0, "reflektor_rest": 1, "ruecklicht": 2, "kunststoff": 3}    # 2 × 2 Atlas


def leuchten_namen(p):
    """(Platz der Leuchten-Teile mit Atlas, Platz der Streuscheibe) – eigene Plätze mit Objekt-ID."""
    return f"{p['name']}_Leuchten", f"{p['name']}_Streuscheibe"


def leuchten_uv(feld, h, v):
    """UV im Leuchten-Atlas (2 × 2): ``feld`` Name aus LEUCHTEN_FELD, h/v 0…1 (v = 0 unten). Rand 3 %."""
    k = LEUCHTEN_FELD[feld]
    cx, cy = k % 2, k // 2
    h = min(max(float(h), 0.0), 1.0)
    v = min(max(float(v), 0.0), 1.0)
    return ((cx + 0.03 + 0.94 * h) / 2, (cy + 0.03 + 0.94 * (1.0 - v)) / 2)


def streuscheibe_uv(blinker, h, v):
    """UV der Streuscheibe: linke Hälfte Scheinwerferglas, rechte Hälfte Blinkerglas; h/v 0…1 (v = 0 unten)."""
    h = min(max(float(h), 0.0), 1.0)
    v = min(max(float(v), 0.0), 1.0)
    return ((1.0 if blinker else 0.0) * 0.5 + (0.01 + 0.98 * h) * 0.5, 0.01 + 0.98 * (1.0 - v))


def _zipper(netz, A, B, mitte, mat, hint, uv_fn=None):
    """Zwei geschlossene Punktringe (Indizes) verschiedener Länge mit Dreiecken verbinden (nach Winkel um ``mitte``)."""
    def winkel(ids):
        w = [math.atan2(netz.P[i][1] - mitte[1], netz.P[i][0] - mitte[0]) for i in ids]
        o = np.argsort(w)
        return [ids[k] for k in o], [w[k] for k in o]
    A, wa = winkel(list(A))
    B, wb = winkel(list(B))
    wa, wb = wa + [wa[0] + 2 * math.pi], wb + [wb[0] + 2 * math.pi]
    i = j = 0
    while i < len(A) or j < len(B):
        a0, b0 = A[i % len(A)], B[j % len(B)]
        if j >= len(B) or (i < len(A) and wa[i + 1] < wb[j + 1]):
            q = [a0, A[(i + 1) % len(A)], b0]
            i += 1
        else:
            q = [a0, B[(j + 1) % len(B)], b0]
            j += 1
        netz.flaeche(q, mat, False, uv=uv_fn(q) if uv_fn else None, hint=hint)


def _scheinwerfer_reflektor(bau, rand, seite, fehlt):
    """Scheinwerfer hinter dem Loch der Frontfläche: Blende (SteelDark) → verchromte Reflektorschale (Atlas, leicht
    verschmutzt) mit Lampenfassung, davor eine gewölbte Streuscheibe mit Riffelung (eigener Platz, durchscheinend).
    ``fehlt``: leere Fassung – Reflektorreste (angelaufen, Rost am Grund), Scherben im Rahmen, keine Scheibe."""
    netz, p = bau.netz, bau.plan
    tiefe = float(p["scheinwerfer"]["tiefe"])
    leu, sglas = leuchten_namen(p)
    P = np.array([netz.P[e] for e in rand])
    c = P.mean(0)
    ax, ay = 0.5 * np.ptp(P[:, 0]), 0.5 * np.ptp(P[:, 1])
    kz = np.polyfit(P[:, 0], P[:, 2], 1) if np.ptp(P[:, 0]) > 1e-6 else np.array([0.0, c[2]])

    def z_flaeche(x):
        return float(np.polyval(kz, x))

    n = 12

    def ring(skal, dz, ex=4.0):
        out = []
        for k in range(n):
            w = 2 * math.pi * (k + 0.5) / n
            cw, sw = math.cos(w), math.sin(w)
            x = c[0] + ax * skal * math.copysign(abs(cw) ** (2 / ex), cw)
            y = c[1] + ay * skal * math.copysign(abs(sw) ** (2 / ex), sw)
            out.append(netz.punkt((x, y, z_flaeche(x) + dz)))
        return out

    def uv_feld(feld):
        def fn(q):
            return [leuchten_uv(feld, (netz.P[i][0] - c[0] + ax) / (2 * ax), (netz.P[i][1] - c[1] + ay) / (2 * ay))
                    for i in q]
        return fn

    feld = "reflektor_rest" if fehlt else "reflektor"
    vorn = (0.0, 0.0, -1.0)
    r0 = ring(0.94, 0.004)
    _zipper(netz, rand, r0, c, "SteelDark", vorn)                       # Blende zwischen Lochrand und Schale
    for e in range(len(rand)):
        bau.kanten.append((P[e], P[(e + 1) % len(rand)]))
    ringe = [r0, ring(0.78, 0.34 * tiefe), ring(0.5, 0.68 * tiefe), ring(0.2, 0.9 * tiefe, 2.6)]
    for k in range(len(ringe) - 1):
        mat = "Rust" if (fehlt and k == len(ringe) - 2) else leu
        for e in range(n):
            q = [ringe[k][e], ringe[k][(e + 1) % n], ringe[k + 1][(e + 1) % n], ringe[k + 1][e]]
            netz.flaeche(q, mat, True, uv=uv_feld(feld)(q) if mat == leu else None, hint=vorn)
    grund = netz.punkt((c[0], c[1], z_flaeche(c[0]) + tiefe))
    for e in range(n):
        q = [ringe[-1][e], ringe[-1][(e + 1) % n], grund]
        netz.flaeche(q, "Rust" if fehlt else leu, True, uv=None if fehlt else uv_feld(feld)(q), hint=vorn)
    hc = np.array(netz.P[grund])
    f = baustein("rohr", {"punkte": [[hc[0], hc[1], hc[2] + 0.002], [hc[0], hc[1], hc[2] - 0.04]],
                          "durchmesser": 0.45 * ay, "seiten": 6, "flansche": "keine",
                          "material": "SteelDark" if fehlt else "Steel"})
    netz.anhaengen(f)
    if not fehlt:       # Glühlampe (klares Glas) vor der Fassung
        netz.anhaengen(baustein("rohr", {"punkte": [[hc[0], hc[1], hc[2] - 0.036], [hc[0], hc[1], hc[2] - 0.07]],
                                         "durchmesser": 0.3 * ay, "seiten": 6, "flansche": "keine",
                                         "material": "Glass"}))
    vs = netz.punkte

    def uv_glas(q):
        return [streuscheibe_uv(False, (netz.P[i][0] - c[0] + ax) / (2 * ax), (netz.P[i][1] - c[1] + ay) / (2 * ay))
                for i in q]

    if not fehlt:
        l0, l1 = ring(0.955, -0.003), ring(0.6, -0.011)
        mitte = netz.punkt((c[0], c[1], z_flaeche(c[0]) - 0.015))
        for e in range(n):
            q = [l0[e], l0[(e + 1) % n], l1[(e + 1) % n], l1[e]]
            netz.flaeche(q, sglas, True, uv=uv_glas(q), hint=vorn)
            q = [l1[e], l1[(e + 1) % n], mitte]
            netz.flaeche(q, sglas, True, uv=uv_glas(q), hint=vorn)
    else:
        # Scherben im Rahmen (unten links, oben, rechts): Reste der zerschlagenen Streuscheibe
        l0 = ring(0.985, -0.002)
        for e, tief in ((1, 0.32), (4, 0.18), (8, 0.26)):
            a_, b_ = np.array(netz.P[l0[e]]), np.array(netz.P[l0[(e + 1) % n]])
            spitze = 0.5 * (a_ + b_) + tief * (np.array([c[0], c[1], a_[2]]) - 0.5 * (a_ + b_))
            q = [l0[e], l0[(e + 1) % n], netz.punkt(spitze)]
            netz.flaeche(q, sglas, False, uv=uv_glas(q), hint=vorn)
    del vs


def _rueckleuchte(bau, x, y, breite, hoehe, seite):
    """Rückleuchte: Streuscheibe (Leuchten-Atlas: rot mit Riffelung und Kissenoptik, oben Blinker orange) 12 mm vor
    der Heckfläche, Gehäuse SteelDark, folgt der Wölbung."""
    netz, p = bau.netz, bau.plan
    leu, _ = leuchten_namen(p)
    xs = [x - breite / 2, x + breite / 2]
    ys = [y - hoehe / 2, y + hoehe / 2]
    ecken = [(xs[0], ys[0]), (xs[1], ys[0]), (xs[1], ys[1]), (xs[0], ys[1])]
    vorn, hinten = [], []
    for ex, ey in ecken:
        zf = _stirn_z(bau, "hinten", ex, ey)
        vorn.append(netz.punkt((ex, ey, zf + 0.012)))
        hinten.append(netz.punkt((ex, ey, zf - 0.01)))

    def uv(q):
        out = []
        for i in q:
            h = (netz.P[i][0] - xs[0]) / breite
            out.append(leuchten_uv("ruecklicht", h if seite > 0 else 1 - h, (netz.P[i][1] - ys[0]) / hoehe))
        return out
    netz.flaeche(vorn, leu, False, uv=uv(vorn), hint=(0, 0, 1))
    for k in range(4):
        q = [vorn[k], vorn[(k + 1) % 4], hinten[(k + 1) % 4], hinten[k]]
        pm = np.mean([netz.P[i] for i in q], axis=0)
        netz.flaeche(q, "SteelDark", False, hint=pm - np.array([x, y, pm[2]]))
        bau.kanten.append((np.array(netz.P[vorn[k]]), np.array(netz.P[vorn[(k + 1) % 4]])))


def _blinker(bau, x, y, breite, hoehe):
    """Blinker vorn: Grundplatte mit Reflektor (Atlas) knapp vor der Frontfläche, Rahmen SteelDark, orange
    Streuscheibe (rechte Hälfte der Streuscheiben-Textur, durchscheinend)."""
    netz, p = bau.netz, bau.plan
    leu, sglas = leuchten_namen(p)
    xs = [x - breite / 2, x + breite / 2]
    ys = [y - hoehe / 2, y + hoehe / 2]
    ecken = [(xs[0], ys[0]), (xs[1], ys[0]), (xs[1], ys[1]), (xs[0], ys[1])]
    zf = [_stirn_z(bau, "vorn", ex, ey) for ex, ey in ecken]
    platte = [netz.punkt((ex, ey, z - 0.0015)) for (ex, ey), z in zip(ecken, zf)]
    glas = [netz.punkt((ex, ey, z - 0.008)) for (ex, ey), z in zip(ecken, zf)]
    netz.flaeche(platte, leu, False, uv=[leuchten_uv("reflektor", (ex - xs[0]) / breite, (ey - ys[0]) / hoehe)
                                         for ex, ey in ecken], hint=(0, 0, -1))
    netz.flaeche(glas, sglas, False, uv=[streuscheibe_uv(True, (ex - xs[0]) / breite, (ey - ys[0]) / hoehe)
                                         for ex, ey in ecken], hint=(0, 0, -1))
    for k in range(4):
        q = [glas[k], glas[(k + 1) % 4], platte[(k + 1) % 4], platte[k]]
        pm = np.mean([netz.P[i] for i in q], axis=0)
        netz.flaeche(q, "SteelDark", False, hint=pm - np.array([x, y, pm[2]]))


def leuchten_backen(bau: Bau, groesse=None):
    """Texturen der Leuchten (nur numpy): Atlas ``<name>_Leuchten`` (Farbe + Metall/Rauheit) mit verchromtem
    Reflektor (Facettenringe, Staub unten, angelaufene Flecken), Reflektorresten (Rost, Chromreste), Rückleuchte (rot,
    oben Blinker orange, waagrechte Riffeln, Kissenoptik, Schmutz am Rand) und Kunststoff; Streuscheibe
    ``<name>_Streuscheibe`` (RGBA) leicht vergilbt mit Längsriffeln, Prismenbändern, Kratzern und Staub am Rand.
    Ergebnis ``bau.leuchten_textur`` = {platz: (Farbe-PNG, MR-PNG)}."""
    import io
    import abnutzung as A
    from PIL import Image
    p = bau.plan
    n = int(groesse or p["scheinwerfer"]["textur"])
    seed = int(p["patina"]["seed"])
    m = max(8, n // 2)
    yy, xx = np.mgrid[0:m, 0:m]
    u, v = (xx + 0.5) / m, 1.0 - (yy + 0.5) / m          # v = 0 unten
    rgb = np.zeros((n, n, 3))
    rau = np.zeros((n, n))
    met = np.zeros((n, n))

    def rausch(f, s, okt=3, streck=None, z=0.0):
        pts = np.c_[u.ravel(), v.ravel(), np.full(u.size, z)]
        if streck is None:
            return A.rauschen(pts, f, seed + s, okt).reshape(m, m)
        return A.rauschen(pts, f, seed + s, okt, streckung=streck).reshape(m, m)

    rand = np.minimum.reduce([u, 1 - u, v, 1 - v])
    r = np.hypot(u - 0.5, v - 0.5)
    # Feld 0: Reflektor (Chrom), Staub unten, angelaufene Flecken
    staub = np.clip(0.55 * _schwelle(0.45 - v, 0.0, 0.45) + 0.4 * _schwelle(rausch(9, 51), 0.55, 0.8)
                    + 0.3 * np.exp(-rand / 0.06), 0, 1)
    chrom = (0.62 + 0.08 * np.cos(r * 70.0))[..., None] * np.array([1.0, 0.98, 0.95])
    dreck = np.array([0.22, 0.19, 0.15])
    f0 = chrom * (1 - staub[..., None]) + dreck * staub[..., None]
    # Feld 1: Reflektorreste – Rost mit Chromresten, dunkle Brandspuren
    chromrest = _schwelle(rausch(7, 52, 4), 0.58, 0.66)
    rost = _srgb_lin("#6b3a22") * (0.7 + 0.5 * rausch(30, 53))[..., None]
    f1 = rost * (1 - chromrest[..., None]) + (chrom * 0.85) * chromrest[..., None]
    # Feld 2: Rückleuchte – oben Blinker (orange), darunter rot; Riffeln, Kissenoptik, Trennsteg, Schmutz am Rand
    oben = v > 0.66
    basis = np.where(oben[..., None], _srgb_lin("#c46a12"), _srgb_lin("#8e140c"))
    riffel = 0.8 + 0.2 * np.cos(2 * math.pi * v * 14)
    kissen = 0.85 + 0.3 * np.exp(-(((u * 9) % 1 - 0.5) ** 2 + ((v * 5) % 1 - 0.5) ** 2) / 0.05)
    steg = 1.0 - 0.75 * np.exp(-((v - 0.66) / 0.012) ** 2)
    schmutz2 = np.clip(0.75 * np.exp(-rand / 0.05) + 0.3 * _schwelle(0.3 - v, 0, 0.3) + 0.2 * (rausch(12, 54) - 0.5),
                       0, 1)
    f2 = basis * (riffel * kissen * steg)[..., None]
    f2 = f2 * (1 - 0.7 * schmutz2[..., None]) + dreck * 0.7 * schmutz2[..., None]
    f3 = np.full((m, m, 3), _srgb_lin("#1c1c1c")) * (0.8 + 0.3 * rausch(20, 55))[..., None]
    for k, (fa, ra, me) in enumerate(((f0, 0.12 + 0.6 * staub, 1.0 - 0.75 * staub),
                                      (f1, 0.88 - 0.55 * chromrest, 0.15 + 0.75 * chromrest),
                                      (f2, 0.22 + 0.6 * schmutz2, np.zeros((m, m))),
                                      (f3, np.full((m, m), 0.7), np.zeros((m, m))))):
        cx, cy = k % 2, k // 2
        rgb[cy * m:(cy + 1) * m, cx * m:(cx + 1) * m] = fa
        rau[cy * m:(cy + 1) * m, cx * m:(cx + 1) * m] = ra
        met[cy * m:(cy + 1) * m, cx * m:(cx + 1) * m] = me

    def mr_png(ra, me):
        b = io.BytesIO()
        arr = np.zeros(ra.shape + (3,), np.uint8)
        arr[..., 1] = np.round(np.clip(ra, 0, 1) * 255)
        arr[..., 2] = np.round(np.clip(me, 0, 1) * 255)
        Image.fromarray(arr, "RGB").save(b, "PNG", optimize=True)
        return b.getvalue()

    leu, sglas = leuchten_namen(p)
    out = {leu: (_png(rgb), mr_png(rau, met))}
    # Streuscheibe: links Scheinwerferglas, rechts Blinkerglas (orange); je Hälfte u/v 0…1, v = 0 unten
    yy, xx = np.mgrid[0:n, 0:2 * n]
    uu, v = (xx + 0.5) / n, 1.0 - (yy + 0.5) / n
    blink = uu >= 1.0
    u = np.where(blink, uu - 1.0, uu)
    m = n

    def rausch2(f, s_, okt=3, streck=None):
        pts = np.c_[uu.ravel(), v.ravel(), np.zeros(uu.size)]
        r_ = A.rauschen(pts, f, seed + s_, okt) if streck is None else A.rauschen(pts, f, seed + s_, okt,
                                                                                streckung=streck)
        return r_.reshape(uu.shape)

    rand = np.minimum.reduce([u, 1 - u, v, 1 - v])
    laengs = (0.5 + 0.5 * np.cos(2 * math.pi * u * 18)) ** 4                 # senkrechte Streuriffeln
    baender = np.exp(-(((v * 5) % 1 - 0.5) / 0.06) ** 2)                      # waagrechte Prismenbänder
    riffel = np.clip(0.7 * laengs + 0.5 * baender, 0, 1)
    kratzer = np.clip(_schwelle(rausch2(40, 56, 2, (1.0, 0.04, 1.0)), 0.76, 0.81)
                      + _schwelle(rausch2(55, 57, 2, (0.05, 1.0, 1.0)), 0.79, 0.84), 0, 1)
    staub = np.clip(0.6 * np.exp(-rand / 0.045) + 0.45 * _schwelle(0.3 - v, 0.0, 0.3) ** 1.5
                    + 0.18 * (rausch2(8, 58) - 0.5) + 0.15 * _schwelle(rausch2(25, 59), 0.65, 0.8), 0, 1)
    vergilbt = np.array([0.84, 0.76, 0.48]) - (0.06 * v)[..., None] * np.array([0.0, 0.3, 1.0])
    orange = np.array([0.85, 0.33, 0.04])
    grund = np.where(blink[..., None], orange, vergilbt)
    farbe = grund * (0.88 + 0.24 * riffel)[..., None]
    farbe = farbe * (1 - 0.3 * kratzer[..., None]) + 0.85 * 0.3 * kratzer[..., None]
    farbe = farbe * (1 - staub[..., None]) + np.array([0.30, 0.26, 0.2]) * staub[..., None]
    alpha = np.clip(np.where(blink, 0.45, 0.13) + 0.08 * riffel + 0.18 * kratzer + 0.6 * staub, 0, 0.92)
    rau_g = 0.05 + 0.2 * kratzer + 0.65 * staub
    out[sglas] = (_png(farbe, alpha), mr_png(rau_g, np.zeros_like(rau_g)))
    bau.leuchten_textur = out
    bau.info["leuchten"] = {"groesse": n, "plaetze": [leu, sglas],
                            "streuscheibe_alpha_median": round(float(np.median(alpha[:, :n])), 3)}
    return out


# ----------------------------------------------------------------------------------------------------------------------
# Fahrwerk
# ----------------------------------------------------------------------------------------------------------------------
def _fahrwerk(bau: Bau):
    p, lod, netz, hu = bau.plan, bau.lod, bau.netz, bau.huelle
    fw = p["fahrwerk"]
    R = fw["rad_d"] / 2
    h = fw["spur"] / 2
    xi = hu.x_innen
    info = {"rumpf_x": round(xi, 4), "achsen": []}
    for k, za in enumerate(fw["achsen"]):
        vorn = k == 0
        for s, sname in ((1, "rechts"), (-1, "links")):
            platt = fw["platt"] == f"{'vorn' if vorn else 'hinten'}_{sname}"
            tief = float(fw["platt_tiefe"]) if platt else 0.0
            if lod == 0:
                rad = baustein("rad", {"durchmesser": fw["rad_d"], "breite": fw["rad_breite"],
                                       "segmente": fw["segmente"], "speichen": fw["speichen"], "profil": "glatt",
                                       "detail": "sparsam", "seite": sname,
                                       "nabenkappe": False, "material_reifen": "Rubber", "material_felge": "Steel",
                                       "material_nabe": "SteelDark"})
                rad.anhaengen(_trommel(s, fw["rad_breite"], fw["traeger_d"]))
            else:
                rad = _rad_einfach(fw["rad_d"], fw["rad_breite"], 10)
            if platt:
                _platt(rad, R, tief)
            netz.anhaengen(rad, versatz=(s * h, R, za))
            if lod == 0:
                ach = baustein("achse", {"spur": fw["spur"], "rad_breite": fw["rad_breite"],
                                         "traeger_d": fw["traeger_d"], "traeger_ueberstand": 0.03,
                                         "lenkbar": bool(fw["lenkbar"][k]), "rumpf_x": xi, "spalt": 0.008,
                                         "daempfer": bool(fw["daempfer"][k]), "seiten": sname, "segmente": 6,
                                         "material": "Steel", "material_dunkel": "SteelDark"})
                netz.anhaengen(ach, versatz=(0.0, R - tief, za))
        if lod == 1:   # durchgehende Achse
            _quader(netz, (-h + fw["rad_breite"] / 2 - 0.01, R - 0.035, za - 0.035),
                    (h - fw["rad_breite"] / 2 + 0.01, R + 0.035, za + 0.035), "SteelDark")
        info["achsen"].append({"z": za, "nabe_y": round(R, 4), "lenkbar": bool(fw["lenkbar"][k])})
    # Rahmen: Längsträger an der Radhaus-Innenwand, trägt die Lagerleisten der Achsen
    if lod == 0 and fw["rahmen"]:
        z_a = min(fw["achsen"]) - hu.radlauf_r - 0.12
        z_b = max(fw["achsen"]) + hu.radlauf_r + 0.12
        yu = float(hu.f_unten(0.0))
        y_l = R - 0.08                                   # untere Lagerleiste der Achse (rumpf_y[0])
        for s in (1, -1):
            x0, x1 = sorted((s * (xi - 0.06), s * xi))
            _quader(netz, (x0, min(yu - 0.045, y_l - 0.06), z_a), (x1, max(yu + 0.02, y_l + 0.0), z_b), "SteelDark")
        info["rahmen"] = {"x": round(xi, 4), "z": [round(z_a, 3), round(z_b, 3)]}
    bau.info["fahrwerk"] = info


def _trommel(seite, rad_breite, traeger_d, ueberstand=0.03, seiten=8):
    """Nabenträger-Trommel innen am Rad (wie ``rad.traeger_d``, aber mit wenigen Seiten): reicht von den Speichen
    bis ``ueberstand`` über die Reifenflanke, dort setzt die ``achse`` an. Ursprung = Nabe."""
    w = rad_breite / 2
    wb = 0.86 * w
    x_a = 0.45 * wb - max(0.012, 0.09 * wb) / 2 - 0.004
    x_i = -(w + ueberstand)
    rd = traeger_d / 2 + 0.0035          # Vieleck: Flächenmitten liegen so auf Sollradius, Lager bleiben < 1 cm
    n = KNetz("Trommel")
    ringe = []
    for x in (x_a, x_i):
        ringe.append([n.punkt((seite * x, rd * math.cos(t), rd * math.sin(t)))
                      for t in np.linspace(0, 2 * math.pi, seiten, endpoint=False)])   # Ecke oben/unten (Lager)
    for k in range(seiten):
        k2 = (k + 1) % seiten
        q = [ringe[0][k], ringe[0][k2], ringe[1][k2], ringe[1][k]]
        c = np.mean([n.P[t] for t in q], axis=0)
        n.flaeche(q, "SteelDark", True, hint=(0, c[1], c[2]))
    n.flaeche(ringe[0], "SteelDark", False, hint=(seite, 0, 0))
    n.flaeche(ringe[1], "SteelDark", False, hint=(-seite, 0, 0))
    return n


def _platt(rad: KNetz, R, tief):
    """Platter Reifen: ``schaden.stauchen`` im Band zwischen Boden und Felgenunterkante, alles darüber sinkt starr
    um ``tief`` (Felge, Nabe, Träger)."""
    P = np.asarray(rad.P, float) + np.array([0.0, R, 0.0])
    reifen = np.zeros(len(P), bool)
    for idx, m, _ in rad.F:
        if m == "Rubber":
            reifen[list(idx)] = True
    rf = 0.62 * R
    band = R - rf + 0.01
    f = (band - tief) / band
    lo = P[reifen].min(0)
    hi = P[reifen].max(0)
    ref = (np.array([lo[0], 0.0, lo[2]]), np.array([hi[0], band, hi[2]]))
    op = SR.operation_normalisieren({"art": "stauchen", "hoehe_faktor": f, "ausbeulen": 0.035, "falten": 1,
                                     "falten_tiefe": 0.006, "rauschen": 0.003})
    Q = SR.stauchen(P, op, ref, seed=7)
    unten = reifen & (P[:, 1] < band)
    neu = P.copy()
    neu[:, 1] -= tief
    neu[unten] = Q[unten]
    neu[unten, 1] = np.maximum(neu[unten, 1], 0.0)
    neu -= np.array([0.0, R, 0.0])
    rad.P = [tuple(q) for q in neu]


def _rad_einfach(d, b, seiten):
    n = KNetz("Rad")
    r = d / 2
    ring_a = [n.punkt((-b / 2, r * math.cos(t), r * math.sin(t))) for t in np.linspace(0, 2 * math.pi, seiten, endpoint=False)]
    ring_b = [n.punkt((b / 2, r * math.cos(t), r * math.sin(t))) for t in np.linspace(0, 2 * math.pi, seiten, endpoint=False)]
    for k in range(seiten):
        k2 = (k + 1) % seiten
        q = [ring_a[k], ring_a[k2], ring_b[k2], ring_b[k]]
        c = np.mean([n.P[t] for t in q], axis=0)
        n.flaeche(q, "Rubber", True, hint=(0, c[1], c[2]))
    n.flaeche(ring_a, "Steel", False, hint=(-1, 0, 0))
    n.flaeche(ring_b, "Steel", False, hint=(1, 0, 0))
    return n


def _quader(netz, mn, mx, mat, glatt=False):
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    v = [netz.punkt(q) for q in ((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                                  (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))]
    for q, h in (((0, 1, 2, 3), (0, 0, -1)), ((4, 5, 6, 7), (0, 0, 1)), ((0, 1, 5, 4), (0, -1, 0)),
                 ((3, 2, 6, 7), (0, 1, 0)), ((0, 3, 7, 4), (-1, 0, 0)), ((1, 2, 6, 5), (1, 0, 0))):
        netz.flaeche([v[t] for t in q], mat, glatt, hint=h)


def _kiste(netz, mitte, achsen, halb, mat):
    """Gedrehter Quader (achsen: 3 Einheitsvektoren)."""
    m = np.asarray(mitte, float)
    A = np.asarray(achsen, float)
    hb = np.asarray(halb, float)
    e = {}
    for a in (-1, 1):
        for b in (-1, 1):
            for c in (-1, 1):
                e[(a, b, c)] = netz.punkt(m + a * hb[0] * A[0] + b * hb[1] * A[1] + c * hb[2] * A[2])
    for ax in range(3):
        for s in (-1, 1):
            o = [k for k in range(3) if k != ax]
            q = []
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                key = [0, 0, 0]
                key[ax], key[o[0]], key[o[1]] = s, a, b
                q.append(e[tuple(key)])
            netz.flaeche(q, mat, False, hint=s * A[ax])


# ----------------------------------------------------------------------------------------------------------------------
# Anbauteile: Fugen, Griffe, Rückleuchten
# ----------------------------------------------------------------------------------------------------------------------
def _anbauteile(bau: Bau):
    p, netz, hu = bau.plan, bau.netz, bau.huelle
    jl, ju_s = hu.profil_index("lippe"), hu.profil_index("seite_u")
    jo_s, jk = hu.profil_index("seite_o"), hu.profil_index("kabine")
    s_unten = jl + 0.45
    s_oben = jk - 0.05
    kanten = sorted(z for t in p["tueren"]["kanten"] for z in t)
    zs = []
    for z in kanten:                       # benachbarte Türkanten (B-Säule) zu einer Fuge zusammenfassen
        if zs and z - zs[-1][-1] < 0.06:
            zs[-1].append(z)
        else:
            zs.append([z])
    zs = [sum(g) / len(g) for g in zs]

    def fuge(linie, s):
        pts, nrm = [], []
        for z, ss in linie:
            q, n = hu.punkt(z, ss, s)
            pts.append(q.tolist())
            nrm.append(n.tolist())
        _fuge(bau, pts, nrm)

    senkrecht = [s_oben, jo_s, ju_s, s_unten]
    for s in (1, -1):
        a, b = zs[0], zs[-1]
        fuge([(a, t) for t in senkrecht] + [(b, t) for t in senkrecht[::-1]], s)
        for z in zs[1:-1]:
            fuge([(z, t) for t in senkrecht], s)
        if p["tueren"]["griffe"]:
            for _, b in p["tueren"]["kanten"]:
                q, n = hu.punkt(b - 0.11, jo_s + 0.55, s)
                t = np.array([0.0, 0.0, 1.0])
                t = t - n * np.dot(t, n)
                t /= np.linalg.norm(t)
                o = np.cross(n, t)
                _kiste(netz, q + n * 0.006, (t, o, n), (0.06, 0.012, 0.011), "Steel")
                bau.griffstellen.append((float(q[0]), float(q[1]), float(q[2]), 0.11))
    for vorn, key in ((True, "haube"), (False, "kofferraum")):
        if p.get(key) and p[key].get("kante") is not None:
            _deckel_fuge(bau, p[key], vorn)
    st = p.get("stossstangen")
    if st:
        for vorn in (True, False):
            _stossstange(bau, vorn, float(st["hoehe"]), float(st["tiefe"]), st.get("y"), float(st["seitlich"]))
    if p.get("grill"):
        _grill(bau)
    # Rückleuchten (Baustein leuchte, ohne Strom: Streuscheibe Glass, rot getönt über die Vertexfarbe)
    rl = p["ruecklichter"]
    i = hu.N - 1
    H = hu.H[i]
    y = rl["y"] if rl["y"] is not None else float(H[hu.profil_index("seite_o"), 1]) + 0.06
    reflektor = p["scheinwerfer"]["art"] == "reflektor"
    if reflektor:
        for s in (1, -1):
            _rueckleuchte(bau, s * float(rl["x"]), y, float(rl["breite"]), float(rl["hoehe"]), s)
        # Blinker unter den Scheinwerfern (zwischen Lampe und Stoßstange)
        H0 = hu.H[0]
        jl = _lampen_zeile(hu, 0)
        y_lampe = float(H0[jl, 1])
        st_y = (st.get("y") if st and st.get("y") is not None else float(H0[hu.profil_index("seite_u"), 1]) + 0.01)
        y_st = st_y + (float(st["hoehe"]) / 2 if st else 0.0)
        luecke = y_lampe - y_st
        if luecke > 0.035:
            sp = p["scheinwerfer"]["spalten"]
            yb = 0.5 * (y_lampe + y_st)
            xw = float(np.interp(yb, H0[1:hu.profil_index("schulter_u") + 1, 1],
                                 H0[1:hu.profil_index("schulter_u") + 1, 0]))
            for s in (1, -1):
                _blinker(bau, s * 0.5 * (sp[0] + sp[1]) * xw, yb, 0.55 * (sp[1] - sp[0]) * xw, min(0.042, 0.6 * luecke))
    for s in ((1, -1) if not reflektor else ()):
        x = s * float(rl["x"])
        z = _stirn_z(bau, "hinten", x, y)
        f = baustein("leuchte", {"art": "ruecklicht", "form": "rechteck", "breite": rl["breite"], "hoehe": rl["hoehe"],
                                 "ecken_radius": 0.0, "richtung": [0, 0, 1], "tiefe": 0.02, "material": "Glass",
                                 "material_gehaeuse": "SteelDark"})
        f.faerben(lambda q: (1.0, 0.13, 0.10), material="Glass")
        netz.anhaengen(f, versatz=(x, y, z))


def _fuge(bau, pts, nrm, geschlossen=False, ueberstand=0.0012):
    """Fuge auf der Hülle. ``fugen.art`` „flach“: dunkler Streifen knapp über der Fläche (2 Dreiecke je Abschnitt,
    Gehrung an Ecken), „leiste“: Baustein ``fuge`` (Kastenprofil). Die Fuge zählt als Kante für die Patina."""
    netz = bau.netz
    fg = bau.plan["fugen"]
    breite = float(fg["breite"])
    P = np.asarray(pts, float)
    N = np.asarray(nrm, float)
    N = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
    for k in range(len(P) - 1 + (1 if geschlossen else 0)):
        bau.kanten.append((P[k], P[(k + 1) % len(P)]))
    if fg["art"] == "leiste":
        netz.anhaengen(baustein("fuge", {"punkte": P.tolist(), "normalen": N.tolist(), "breite": breite,
                                         "dicke": 0.004, "ueberstand": ueberstand, "ecken_radius": 0.0,
                                         "geschlossen": geschlossen, "material": "Rubber"}))
        return
    n = len(P)
    links, rechts = [], []
    for k in range(n):
        seg = []
        for a, b in ((k - 1, k), (k, k + 1)):
            if geschlossen:
                a, b = a % n, b % n
            if 0 <= a < n and 0 <= b < n:
                d = P[b] - P[a]
                if np.linalg.norm(d) > 1e-9:
                    seg.append(d / np.linalg.norm(d))
        seiten = [np.cross(N[k], d) for d in seg]
        seiten = [q / max(np.linalg.norm(q), 1e-12) for q in seiten]
        q = np.sum(seiten, axis=0)
        q /= max(np.linalg.norm(q), 1e-12)
        gehrung = 1.0 / max(float(np.dot(q, seiten[0])), 0.35)         # Ecke: Streifen behält seine Breite
        c = P[k] + N[k] * ueberstand
        links.append(netz.punkt(c - q * breite / 2 * gehrung))
        rechts.append(netz.punkt(c + q * breite / 2 * gehrung))
    for k in range(n - 1 + (1 if geschlossen else 0)):
        k2 = (k + 1) % n
        netz.flaeche([links[k], rechts[k], rechts[k2], links[k2]], "Rubber", False,
                     hint=N[k] + N[k2])


def _deckel_fuge(bau, d, vorn):
    """Umlaufende Fuge von Haube (``vorn``) oder Kofferraumdeckel: Querfuge bei ``kante``, Seitenfugen auf der
    Schulter bis zur Stirnkante, dort quer (oder mit ``herab`` die Heckfläche hinunter bis zur Höhe ``herab[1]``)."""
    hu = bau.huelle
    j_su, j_k = hu.profil_index("schulter_u"), hu.profil_index("kabine")
    s_sei = j_su + float(d["seite"]) * (j_k - j_su)
    z_in = float(d["kante"])
    z_end = (hu.z0 + float(d["stirn"])) if vorn else (hu.z1 - float(d["stirn"]))
    herab = d.get("herab") if not vorn else None
    if herab:
        z_end = hu.z1
    lo, hi = sorted((z_in, z_end))
    zwischen = sorted((float(z) for z in hu.z if lo + 1e-4 < z < hi - 1e-4), reverse=z_end < z_in)
    zs = [z_in] + zwischen + [z_end]
    quer = [s_sei] + [float(j) for j in range(int(math.floor(s_sei)) + 1, hu.M - 1)] + [hu.M - 1.0]
    pts, nrm = [], []

    def dazu(z, ss, seite):
        q, n = hu.punkt(z, min(ss, hu.M - 1 - 1e-6), seite)
        if pts and np.linalg.norm(q - pts[-1]) < 1e-5:
            return
        pts.append(q)
        nrm.append(n)

    # rechte Seitenfuge von der Kante zur Stirn, dann quer bzw. die Heckfläche hinunter, linke zurück, Querfuge
    for z in zs:
        dazu(z, s_sei, 1)
    if herab:
        xh, yh = float(herab[0]), float(herab[1])
        q0 = pts[-1]
        rich = 1.0
        weg = [(xh, q0[1] - 0.03)] + [(xh, y) for y in np.linspace(q0[1] - 0.03, yh, 4)[1:]] + \
              [(x, yh) for x in np.linspace(xh, -xh, 7)[1:-1]] + [(-xh, y) for y in np.linspace(yh, q0[1] - 0.03, 4)]
        for x, y in weg:
            pts.append(np.array([x, y, _stirn_z(bau, "hinten", x, y)]))
            nrm.append(np.array([0.0, 0.0, rich]))
        for z in zs[::-1]:
            dazu(z, s_sei, -1)
    else:
        for ss in quer:
            dazu(z_end, ss, 1)
        for ss in quer[::-1]:
            dazu(z_end, ss, -1)
        for z in zs[::-1]:
            dazu(z, s_sei, -1)
    for ss in quer:
        dazu(z_in, ss, -1)
    for ss in quer[::-1][1:-1]:
        dazu(z_in, ss, 1)
    _fuge(bau, pts, nrm, geschlossen=True)


def _s_bei_hoehe(hu, z, y, seite):
    """Profil-Parameter s auf der Seitenwand (zwischen Lippe und Schulter), an dem die Hülle bei z die Höhe y hat."""
    lo, hi = float(hu.profil_index("lippe")), float(hu.profil_index("schulter_u"))
    for _ in range(40):
        m = 0.5 * (lo + hi)
        if hu.punkt(z, m, seite)[0][1] < y:
            lo = m
        else:
            hi = m
    return 0.5 * (lo + hi)


def _stossstange(bau, vorn=True, hoehe=0.075, tiefe=0.04, y=None, seitlich=0.16):
    """Stoßstange als Kastenprofil, das der Hülle von der Seite um die Ecke über die Stirnfläche folgt (steckt
    1,2 cm in der Hülle)."""
    hu, netz = bau.huelle, bau.netz
    i = 0 if vorn else hu.N - 1
    H = hu.H[i]
    if y is None:
        y = float(H[hu.profil_index("seite_u"), 1]) + 0.01
    rich = -1.0 if vorn else 1.0
    z_end = hu.z[i]
    pts, nrm = [], []
    zs = sorted({z_end - rich * seitlich, z_end - rich * min(0.12, 0.6 * seitlich), z_end - rich * 0.04},
                key=lambda t: rich * (t - z_end))
    w = float(np.interp(y, H[1:hu.profil_index("schulter_u") + 1, 1], H[1:hu.profil_index("schulter_u") + 1, 0]))
    for seite in (1, -1):
        seite_pts = []
        for z in zs:
            q, n = hu.punkt(z, _s_bei_hoehe(hu, z, y, seite), seite)
            seite_pts.append((q, n))
        for c in (0.7, 0.3):
            x = seite * c * w
            seite_pts.append((np.array([x, y, _stirn_z(bau, "vorn" if vorn else "hinten", x, y)]),
                              np.array([0.0, 0.0, rich])))
        if seite > 0:
            pts += [q for q, _ in seite_pts]
            nrm += [n for _, n in seite_pts]
        else:
            pts += [q for q, _ in seite_pts[::-1]]
            nrm += [n for _, n in seite_pts[::-1]]
    up = np.array([0.0, 1.0, 0.0])
    ringe = []
    for q, n in zip(pts, nrm):
        n = n - up * np.dot(n, up)
        n /= np.linalg.norm(n)
        c = q + n * (tiefe / 2 - STOSS_EINGESTECKT)
        ringe.append([netz.punkt(c + a * n * tiefe / 2 + b * up * hoehe / 2)
                      for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    mitte = np.array([0.0, y, z_end - rich * 0.4])
    for k in range(len(ringe) - 1):
        for e in range(4):
            q = [ringe[k][e], ringe[k][(e + 1) % 4], ringe[k + 1][(e + 1) % 4], ringe[k + 1][e]]
            pm = np.mean([netz.P[t] for t in q], axis=0)
            ach = np.array([pm[0], y, pm[2]])
            hint = (pm - ach) if e in (0, 2) else (ach - mitte) * (1 if e == 1 else -1)
            netz.flaeche(q, "Steel", False, hint=hint)
    for k, r in ((0, ringe[0]), (-1, ringe[-1])):
        d = np.array(netz.P[ringe[k][0]]) - np.array(netz.P[ringe[1 if k == 0 else -2][0]])
        netz.flaeche(r, "Steel", False, hint=d)


def _grill(bau, breite=0.5, hoehe=0.12, staebe=3):
    """Kühlergrill zwischen den Scheinwerfern: Rahmenplatte (SteelDark) mit waagrechten Stäben (Steel)."""
    hu, netz = bau.huelle, bau.netz
    H = hu.H[0]
    jl = _lampen_zeile(hu, 0)
    y = float(0.5 * (H[jl, 1] + H[jl + 2, 1]))
    z = _stirn_z(bau, "vorn", 0.0, y)
    _quader(netz, (-breite / 2, y - hoehe / 2, z - 0.014), (breite / 2, y + hoehe / 2, z + 0.012), "SteelDark")
    for k in range(staebe):
        yy = y - hoehe / 2 + hoehe * (k + 1) / (staebe + 1)
        _quader(netz, (-breite / 2 + 0.015, yy - 0.007, z - 0.022), (breite / 2 - 0.015, yy + 0.007, z - 0.010), "Steel")


def _stirn_z(bau, welche, x, y):
    """z der Stirnfläche bei (x, y) (Strahl längs Z gegen deren Dreiecke)."""
    netz = bau.netz
    best = None
    for fi in bau.stirn[welche]:
        idx = netz.F[fi][0]
        for k in range(1, len(idx) - 1):
            a, b, c = (np.array(netz.P[t]) for t in (idx[0], idx[k], idx[k + 1]))
            m = np.array([[b[0] - a[0], c[0] - a[0]], [b[1] - a[1], c[1] - a[1]]])
            if abs(np.linalg.det(m)) < 1e-12:
                continue
            u, v = np.linalg.solve(m, [x - a[0], y - a[1]])
            if u >= -1e-6 and v >= -1e-6 and u + v <= 1 + 1e-6:
                z = a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])
                best = z if best is None else (max(best, z) if welche == "hinten" else min(best, z))
    if best is None:
        raise PlanFehler(f"Punkt ({x:.2f}, {y:.2f}) liegt nicht auf der Stirnfläche {welche}")
    return float(best)


# ----------------------------------------------------------------------------------------------------------------------
# Innenraum
# ----------------------------------------------------------------------------------------------------------------------
def polster(netz, mitte, halb, mat="Fabric", runde=0.45, durchhang=0.0, neigung=0.0, nu=8, nv=5, farbe=None):
    """Weiches Polster (Superellipsoid) um ``mitte`` mit halben Maßen (x, y, z); ``runde`` 0 = kastig, 1 = rund;
    ``durchhang`` senkt die Oberseite zur Mitte; ``neigung`` (Grad) kippt um X (Lehne nach hinten)."""
    e = max(0.15, min(1.0, runde))
    a, b, c = halb
    pts = {}
    m = np.asarray(mitte, float)
    w = math.radians(neigung)
    rot = np.array([[1, 0, 0], [0, math.cos(w), -math.sin(w)], [0, math.sin(w), math.cos(w)]])

    def sp(v, ex):
        return math.copysign(abs(v) ** ex, v)

    ids = {}
    for iv in range(nv + 1):
        phi = -math.pi / 2 + math.pi * iv / nv
        for iu in range(nu):
            th = 2 * math.pi * iu / nu + math.pi / nu
            x = a * sp(math.cos(phi), e) * sp(math.cos(th), e)
            z = c * sp(math.cos(phi), e) * sp(math.sin(th), e)
            y = b * sp(math.sin(phi), e)
            if y > 0 and durchhang:
                y -= durchhang * (1 - (x / a) ** 2) * (1 - (z / c) ** 2)
            q = m + rot @ np.array([x, y, z])
            if iv in (0, nv):
                key = (iv, 0)
                if key not in ids:
                    ids[key] = netz.punkt(m + rot @ np.array([0, y, 0]))
                ids[(iv, iu)] = ids[key]
            else:
                ids[(iv, iu)] = netz.punkt(q)
            pts[(iv, iu)] = q
    for iv in range(nv):
        for iu in range(nu):
            q = [ids[(iv, iu)], ids[(iv, (iu + 1) % nu)], ids[(iv + 1, (iu + 1) % nu)], ids[(iv + 1, iu)]]
            pm = np.mean([netz.P[t] for t in dict.fromkeys(q)], axis=0)
            netz.flaeche(q, mat, True, hint=pm - m, farbe=farbe)
    return netz


def sitz(netz, mitte, breite=0.5, tiefe=0.5, hoehe_kissen=0.3, lehne=0.62, neigung=16.0, kopfstuetze=True,
         riss=False, boden_y=0.0, abgenutzt=False):
    """Sitz: Fuß (Konsole bis zum Boden), Kissen und Lehne als Polster, optional Kopfstütze und Riss
    (dunkler Spalt + hochstehender Lappen). ``mitte`` = Kissenmitte (x, y Oberseite, z)."""
    x, y, z = mitte
    dk = 0.12
    _quader(netz, (x - 0.16, boden_y - 0.01, z - 0.16), (x + 0.16, y - dk + 0.02, z + 0.12), "SteelDark")
    durch = 0.035 if abgenutzt or riss else 0.018
    polster(netz, (x, y - dk / 2, z), (breite / 2, dk / 2, tiefe / 2), durchhang=durch, runde=0.4)
    zl = z + tiefe / 2 - 0.02
    w = math.radians(neigung)
    lm = (x, y - 0.02 + lehne / 2 * math.cos(w), zl + lehne / 2 * math.sin(w))
    polster(netz, lm, (breite / 2 * 0.96, lehne / 2, 0.06), neigung=neigung, durchhang=0.0, runde=0.42, nu=6, nv=4)
    if kopfstuetze:
        top = (x, y - 0.02 + lehne * math.cos(w) + 0.06, zl + lehne * math.sin(w) + 0.02)
        polster(netz, top, (0.13, 0.08, 0.05), neigung=neigung, runde=0.55, nu=6, nv=3)
    if riss:
        # Riss im Kissen: dunkler Spalt (fuge) und ein hochstehender Stofflappen
        a_, c_ = breite / 2, tiefe / 2

        def oben(dx, dz):
            return y - durch * (1 - (dx / a_) ** 2) * (1 - (dz / c_) ** 2)

        lin = [(-0.10, -0.12), (-0.02, -0.02), (0.05, 0.06), (0.12, 0.14)]
        pts = [[x + dx, oben(dx, dz) - 0.003, z + dz] for dx, dz in lin]
        f = baustein("fuge", {"punkte": pts, "normale": [0, 1, 0], "breite": 0.018, "dicke": 0.008,
                              "ueberstand": 0.002, "ecken_radius": 0.0, "material": "Rubber"})
        netz.anhaengen(f)
        a = np.array([x - 0.02, oben(-0.02, -0.02) - 0.002, z - 0.02])
        b = np.array([x + 0.05, oben(0.05, 0.06) - 0.002, z + 0.06])
        c = np.array([x + 0.05, oben(0.05, -0.01) + 0.045, z - 0.01])
        for q in ((a, b, c), (a, c, b)):
            netz.flaeche([netz.punkt(t) for t in q], "Fabric", False, farbe=(0.75, 0.7, 0.62))
    return netz


def _innenraum(bau: Bau):
    p, netz, hu = bau.plan, bau.netz, bau.huelle
    ir = p["innenraum"]
    if not ir["sitze"] or bau.lod != 0:
        return
    zv0, zv1 = hu.dach_von, hu.dach_bis

    def boden(z0, z1):
        """Höchster Boden unter einem Teil von z0 bis z1 (der Boden folgt der Seitenwand und steigt am Radhaus)."""
        if bau.boden_linie is None:
            return bau.info.get("boden_y", 0.35)
        zs, ys = bau.boden_linie
        return float(max(np.interp(np.linspace(z0, z1, 9), zs, ys)))

    lenk = {"links": -1, "rechts": 1, None: 0}[ir["lenkrad"]]
    x_s = 0.36
    z_v = zv0 + 0.85 if ir.get("vordersitze_z") is None else float(ir["vordersitze_z"])   # Vordersitze (Kissenmitte)
    by = boden(z_v - 0.16, z_v + 0.12)
    # Lehne so lang, dass die Kopfstütze unter dem Himmel bleibt (6 cm Luft); Kopfstütze ragt 0,42 m + Lehne hoch
    neig = 16.0
    w = math.radians(neig)
    lehne = 0.62
    for _ in range(3):
        z_k = z_v + 0.23 + lehne * math.sin(w) + 0.02
        d_dach = float(p["fenster"]["dicke"])
        if bau.kabine is not None:
            d_dach = max(d_dach, float(p["kabine"]["tiefe"]))
        y_dach = min(_dach_innen_y(hu, z_k, x * x_s, d_dach) for x in (0.6, 1.0, 1.35))
        lehne = max(0.3, min(0.62, (y_dach - 0.06 - by - 0.42) / math.cos(w)))
    for s in (1, -1):
        sitz(netz, (s * x_s, by + 0.30, z_v), lehne=lehne, neigung=neig, riss=bool(ir["riss"]) and s == lenk,
             boden_y=by)
    # Rückbank
    z_h = zv1 - 0.42 if ir.get("rueckbank_z") is None else float(ir["rueckbank_z"])
    by_v, lehne_v = by, lehne
    by = boden(z_h - 0.2, z_h + 0.18)
    _quader(netz, (-0.6, by - 0.01, z_h - 0.2), (0.6, by + 0.17, z_h + 0.18), "SteelDark")
    polster(netz, (0.0, by + 0.23, z_h), (0.66, 0.06, 0.25), durchhang=0.02, runde=0.4, nu=6, nv=4)
    lehne = max(0.25, min(0.5, float(hu.f_guertel(z_h)) - by - 0.22))
    polster(netz, (0.0, by + 0.25 + lehne / 2, z_h + 0.25), (0.66, lehne / 2, 0.06), neigung=18, runde=0.42,
            nu=6, nv=4)
    # Hutablage (Kabine mit Säulen): zwischen Rückbanklehne und Rückwand, in Höhe der Gürtellinie
    if bau.kabine_stirn is not None:
        z_r = bau.kabine_stirn[1]
        z_l = z_h + 0.25 + 0.07
        if z_r - z_l > 0.08:
            i_r = hu.station_index(z_r)
            y_a = float(hu.f_guertel(z_r)) - 0.03
            xb = _innen_breite(hu, i_r, y_a, float(p["fenster"]["dicke"])) + 0.003
            ab = [netz.punkt(q) for q in ((-xb, y_a, z_l), (xb, y_a, z_l), (xb, y_a, z_r), (-xb, y_a, z_r))]
            unten = [netz.punkt(q) for q in ((-xb, y_a - 0.012, z_l), (xb, y_a - 0.012, z_l), (xb, y_a - 0.012, z_r),
                                             (-xb, y_a - 0.012, z_r))]
            netz.flaeche(ab, "SteelDark", False, hint=(0, 1, 0))
            netz.flaeche(unten, "SteelDark", False, hint=(0, -1, 0))
            netz.flaeche([ab[0], ab[1], unten[1], unten[0]], "SteelDark", False, hint=(0, 0, -1))
    # Armaturenbrett an der Stirnwand
    i0 = hu.station_index(zv0 if bau.kabine_stirn is None else bau.kabine_stirn[0])
    za = hu.z[i0]
    yb = float(hu.f_guertel(za)) - 0.05
    breite = _innen_breite(hu, i0, yb + 0.03, float(p["fenster"]["dicke"])) + 0.004
    dp = 0.30
    _armaturen(netz, za - 0.01, yb, breite, dp)
    if lenk:
        zr = za + dp + 0.12
        mitte = np.array([lenk * x_s, yb + 0.12, zr])
        _lenkrad(netz, mitte, (za + dp - 0.02, yb - 0.08))
        if bau.kabine is not None:
            # Abdeckglas des Kombiinstruments (dunkles Glas) auf der Fahrerseite des Armaturenbretts
            x0, x1 = lenk * x_s - 0.13, lenk * x_s + 0.13
            z0, z1 = za - 0.01 + dp + 0.003, za - 0.01 + 0.9 * dp + 0.003
            q = [netz.punkt(v) for v in ((x0, yb - 0.065, z0), (x1, yb - 0.065, z0), (x1, yb - 0.15, z1),
                                         (x0, yb - 0.15, z1))]
            netz.flaeche(q, "GlassDark", False, hint=(0, 0.4, 1))
    bau.info["innenraum"] = {"boden_y": round(by_v, 4), "boden_y_fond": round(by, 4), "vordersitze_z": round(z_v, 3),
                             "rueckbank_z": round(z_h, 3), "lehne": round(lehne_v, 3)}


def _dach_innen_y(hu, z, x, d):
    """Höhe des Himmels (Hülle minus Wandstärke) bei z über der Querlage x (Kabinenpunkte des Halbprofils)."""
    H = hu.H[hu.station_index(z)]
    jk = hu.profil_index("kabine")
    xs, ys = H[jk:, 0][::-1], H[jk:, 1][::-1]          # x steigend (Dachmitte -> Kabinenansatz)
    return float(np.interp(abs(x), xs, ys)) - d


def _innen_breite(hu, i, y, d):
    """Halbe lichte Breite der Kabine an Station i in Höhe y (Hülle minus Wandstärke)."""
    H = hu.H[i]
    jf, jm = hu.profil_index("seite_u"), hu.M - 1
    ys, xs = H[jf:jm + 1, 1], H[jf:jm + 1, 0]
    k = int(np.clip(np.searchsorted(ys, y), 1, len(ys) - 1))
    t = (y - ys[k - 1]) / max(ys[k] - ys[k - 1], 1e-9)
    return float(xs[k - 1] + t * (xs[k] - xs[k - 1])) - d


def _armaturen(netz, z0, y_oben, halb_breite, tiefe):
    """Armaturenbrett: Profil (Seitenansicht) quer extrudiert, Enden geschlossen."""
    prof = [(0.0, -0.26), (0.0, 0.0), (0.06, 0.02), (tiefe * 0.75, 0.0), (tiefe, -0.06), (tiefe * 0.9, -0.16),
            (tiefe * 0.55, -0.26)]
    xs = [-halb_breite, -halb_breite * 0.35, halb_breite * 0.35, halb_breite]
    ids = [[netz.punkt((x, y_oben + dy, z0 + dz)) for dz, dy in prof] for x in xs]
    n = len(prof)
    for a in range(len(xs) - 1):
        for k in range(n):
            k2 = (k + 1) % n
            q = [ids[a][k], ids[a][k2], ids[a + 1][k2], ids[a + 1][k]]
            pm = np.mean([netz.P[t] for t in q], axis=0)
            c = np.array([pm[0], y_oben - 0.1, z0 + tiefe * 0.45])
            netz.flaeche(q, "Rubber", False, hint=pm - c)
    netz.flaeche(ids[0], "Rubber", False, hint=(-1, 0, 0))
    netz.flaeche(ids[-1], "Rubber", False, hint=(1, 0, 0))


def _lenkrad(netz, mitte, ziel):
    """Lenkrad (Kranz als Ring, zwei Speichen) mit Säule zum Armaturenbrett; Kranz zum Fahrer geneigt."""
    w = math.radians(62)
    ax = np.array([0.0, math.sin(math.pi / 2 - w), math.cos(math.pi / 2 - w)])    # Lenkachse (zum Fahrer)
    ax = np.array([0.0, 0.45, 0.89])
    ax /= np.linalg.norm(ax)
    u = np.array([1.0, 0.0, 0.0])
    v = np.cross(ax, u)
    r, d = 0.18, 0.016
    _ring(netz, mitte, u, v, r, d, 10, 4, "Rubber")
    for t in (math.pi * 0.0, math.pi):
        a = mitte + (r - 0.01) * (math.cos(t) * u + math.sin(t) * v)
        _kiste(netz, (a + mitte) / 2, (u * math.cos(t) + v * math.sin(t), ax, np.cross(ax, u * math.cos(t) + v * math.sin(t))),
               (r / 2, 0.008, 0.02), "Rubber")
    ende = np.array([mitte[0], ziel[1], ziel[0]])
    _kiste(netz, mitte - ax * 0.02, (u, v, ax), (0.035, 0.035, 0.03), "Rubber")
    sl = baustein("rohr", {"punkte": [list(mitte - ax * 0.04), list(ende - (mitte - ende) * 0.05)], "durchmesser": 0.045,
                           "seiten": 6, "flansche": "keine", "material": "SteelDark"})
    netz.anhaengen(sl)


# ----------------------------------------------------------------------------------------------------------------------
# Stapler-Teile
# ----------------------------------------------------------------------------------------------------------------------
def _ring(netz, mitte, u, v, R, r, nseg, nseiten, mat):
    """Torus (Kranz) um ``mitte`` in der Ebene (u, v)."""
    w = np.cross(u, v)
    ids = {}
    for a in range(nseg):
        t = 2 * math.pi * a / nseg
        e = math.cos(t) * u + math.sin(t) * v
        for b in range(nseiten):
            f = 2 * math.pi * b / nseiten + math.pi / nseiten
            ids[(a, b)] = netz.punkt(mitte + (R + r * math.cos(f)) * e + r * math.sin(f) * w)
    for a in range(nseg):
        for b in range(nseiten):
            q = [ids[(a, b)], ids[((a + 1) % nseg, b)], ids[((a + 1) % nseg, (b + 1) % nseiten)], ids[(a, (b + 1) % nseiten)]]
            pm = np.mean([netz.P[t] for t in q], axis=0)
            t = 2 * math.pi * (a + 0.5) / nseg
            kern = mitte + R * (math.cos(t) * u + math.sin(t) * v)
            netz.flaeche(q, mat, True, hint=pm - kern)


def hubmast(hoehe=2.2, breite=0.9, profil=0.10, innen=True, hub=0.0, mat="SteelDark"):
    """Hubmast: zwei U-Profile (außen) mit Querträgern, optional innerer Mast (um ``hub`` angehoben), Hubkette
    angedeutet als flacher Streifen. Ursprung: Mitte unten an der Vorderseite des Mastes; Mast steht in −Z vor dem
    Fahrzeug. Rückgabe: KNetz und Anker {gabeltraeger_y}."""
    n = KNetz("Hubmast")
    bx = breite / 2
    for s in (1, -1):
        x0 = s * bx
        # U-Profil: Steg + zwei Flansche (offen nach innen)
        _quader(n, (min(x0, x0 - s * 0.012), 0.0, -profil), (max(x0, x0 - s * 0.012), hoehe, 0.0), mat)
        for zf in (-profil, -0.012):
            _quader(n, (min(x0, x0 - s * profil * 0.7), 0.0, zf), (max(x0, x0 - s * profil * 0.7), hoehe, zf + 0.012), mat)
    for y in (0.08, hoehe * 0.55, hoehe - 0.08):
        _quader(n, (-bx, y - 0.04, -profil + 0.012), (bx, y + 0.04, -0.012), mat)
    if innen:
        bi = bx - profil * 0.7 - 0.005
        for s in (1, -1):
            _quader(n, (min(s * bi, s * (bi - 0.07)), 0.05 + hub, -profil + 0.02),
                    (max(s * bi, s * (bi - 0.07)), hoehe - 0.05 + hub, -0.02), mat)
        _quader(n, (-bi, hoehe - 0.12 + hub, -profil + 0.02), (bi, hoehe - 0.05 + hub, -0.02), mat)
    return n, {"gabeltraeger_y": 0.12 + hub, "vorne_z": -profil}


def gabeln(abstand=0.56, laenge=1.0, breite=0.10, dicke=0.04, ruecken=0.55, traeger_breite=0.9, mat="SteelDark"):
    """Gabelträger mit zwei Gabelzinken (L-Form), Mittenabstand ``abstand`` (Standard 0,56 m). Ursprung: Mitte des
    Trägers an der Rückseite der Zinkenrücken, Höhe = Oberseite der Zinken bei 0. Zinken zeigen nach −Z."""
    n = KNetz("Gabeln")
    tb = traeger_breite / 2
    _quader(n, (-tb, -0.02, 0.0), (tb, 0.10, 0.06), mat)
    _quader(n, (-tb, ruecken - 0.16, 0.0), (tb, ruecken - 0.06, 0.06), mat)
    for s in (1, -1):
        xm = s * abstand / 2
        _quader(n, (xm - breite / 2, -dicke, -dicke), (xm + breite / 2, ruecken, 0.0), mat)        # Rücken
        _quader(n, (xm - breite / 2, -dicke, -laenge), (xm + breite / 2, 0.0, -dicke), mat)          # Zinke
        _quader(n, (xm - breite / 2 * 0.8, -dicke * 0.6, -laenge - 0.04), (xm + breite / 2 * 0.8, -0.004, -laenge), mat)
    return n, {"mittenabstand": abstand, "zinken": [[-abstand / 2, 0, 0], [abstand / 2, 0, 0]]}


def schutzdach(breite=1.0, laenge=1.2, hoehe=2.1, rohr_d=0.06, streben=4, mat="SteelDark"):
    """Fahrerschutzdach aus Rohren (Baustein ``rohr``): zwei Bügel (vorn schräg, hinten senkrecht), Dachrahmen und
    Querstreben. Ursprung: Bodenmitte des Daches; vorne −Z."""
    n = KNetz("Schutzdach")
    bx, lz = breite / 2, laenge / 2
    for s in (1, -1):
        pts = [[s * bx, 0.0, -lz - 0.15], [s * bx, hoehe, -lz + 0.1], [s * bx, hoehe, lz], [s * bx, 0.0, lz]]
        n.anhaengen(baustein("rohr", {"punkte": pts, "durchmesser": rohr_d, "seiten": 8, "flansche": "enden",
                                      "material": mat, "material_flansch": mat, "bogen_radius": 0.12}))
    for k in range(streben):
        z = -lz + 0.1 + (2 * lz - 0.1) * (k + 0.5) / streben
        n.anhaengen(baustein("rohr", {"punkte": [[-bx, hoehe, z], [bx, hoehe, z]], "durchmesser": rohr_d * 0.7,
                                      "seiten": 6, "flansche": "keine", "material": mat}))
    return n, {"fuesse": [[s * bx, 0.0, z] for s in (1, -1) for z in (-lz - 0.15, lz)]}


def stapler_teile(seed=1):
    """Musteraufbau der Stapler-Teile (zum Prüfen): Grundkörper, Hubmast, Gabeln, Schutzdach, abgenutzter Sitz,
    vier Räder. Rückgabe KNetz."""
    n = KNetz("Body")
    _quader(n, (-0.55, 0.15, -0.9), (0.55, 0.85, 0.9), "SteelDark")
    mast, am = hubmast(2.3, 0.86)
    n.anhaengen(mast, versatz=(0, 0.1, -0.9))
    g, _ = gabeln(0.56)
    n.anhaengen(g, versatz=(0, 0.22 + 0.04, -0.9 - 0.10 - 0.06))
    d, _ = schutzdach(1.0, 1.3, 1.25)
    n.anhaengen(d, versatz=(0, 0.85, 0.15))
    sitz(n, (0.0, 1.15, 0.25), breite=0.48, tiefe=0.42, lehne=0.5, kopfstuetze=False, boden_y=0.85, abgenutzt=True,
         riss=True)
    for z in (-0.65, 0.6):
        for s in (1, -1):
            rad = baustein("rad", {"durchmesser": 0.5, "breite": 0.18, "segmente": 12, "speichen": 0, "profil": "glatt",
                                   "detail": "sparsam", "seite": "rechts" if s > 0 else "links",
                                   "material_reifen": "Rubber", "material_felge": "Steel"})
            n.anhaengen(rad, versatz=(s * 0.64, 0.25, z))
            _quader(n, (min(s * 0.55, s * 0.6), 0.2, z - 0.04), (max(s * 0.55, s * 0.6), 0.3, z + 0.04), "SteelDark")
    return n


# ----------------------------------------------------------------------------------------------------------------------
# Bauen, Messen
# ----------------------------------------------------------------------------------------------------------------------
def bauen(plan=None, lod=0) -> Bau:
    p = plan_vollstaendig(plan)
    if lod not in (0, 1):
        raise PlanFehler("lod: 0 | 1")
    bau = Bau(p, lod)
    _karosserie(bau)
    _fahrwerk(bau)
    if lod == 0:
        _anbauteile(bau)
        _innenraum(bau)
    bau.info.update(messen(bau))
    return bau


def messen(bau: Bau) -> dict:
    T, _ = dreiecke_von(bau.netz)
    P = np.asarray(bau.netz.P, float)
    lo, hi = P[T.reshape(-1)].min(0), P[T.reshape(-1)].max(0)
    return {"dreiecke": int(len(T)), "huelle_min": [round(float(v), 4) for v in lo],
            "huelle_max": [round(float(v), 4) for v in hi],
            "masse": {"breite": round(float(hi[0] - lo[0]), 4), "hoehe": round(float(hi[1] - lo[1]), 4),
                      "tiefe": round(float(hi[2] - lo[2]), 4)},
            "materialien": bau.netz.materialien()}


# ----------------------------------------------------------------------------------------------------------------------
# Lacktextur (Wrack-Patina, je Texel aus Patina.masken)
# ----------------------------------------------------------------------------------------------------------------------
def _srgb_lin(h):
    h = h.lstrip("#")
    c = np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lack_backen(bau: Bau, groesse=None):
    """Lacktextur für die Hülle backen (nur numpy): Texel -> Lage/Normale über die UV-Rasterung, dann
    ``Patina.masken`` (Stufe aus ``plan.patina``) mit den Gründen dieses Fahrzeugs und ``abnutzung.lack_farbe``.
    Zusätzlich: Ausbleichen auf Oberseiten (Sonne), Rost an Schwellern und Radläufen. Ergebnis: ``bau.textur``
    (PNG-Bytes) und ``bau.patina``."""
    import abnutzung as A
    import patina as PT
    p = bau.plan
    pa = p["patina"]
    n = int(groesse or p["textur"]["groesse"])
    lack = p["textur"]["material"]
    netz = bau.netz
    T, quelle = dreiecke_von(netz)
    sel = np.array([netz.F[f][1] == lack and f in netz.UV for f in quelle])
    T, quelle = T[sel], quelle[sel]
    P = np.asarray(netz.P, float)
    uv_tris = np.zeros((len(T), 3, 2))
    for k, (t, f) in enumerate(zip(T, quelle)):
        idx = netz.F[f][0]
        for c in range(3):
            uv_tris[k, c] = netz.UV[f][idx.index(t[c])]
    nrm = _normalen(netz, T, quelle, P)
    welcher, bary = A.uv_rastern(uv_tris, n, n)
    maske, pt, nt, _ = A.texel_punkte(welcher, bary, P[T], nrm)
    seed = int(pa["seed"])
    pat = PT.patina(pa["stufe"], {lack: {"art": "textur"}},
                    parameter={"boden_y": 0.0, "griffstellen": bau.griffstellen}, seed=seed)
    kv = np.array([[a, b] for a, b in bau.kanten], float).reshape(-1, 2, 3)
    d_k = A.abstand_zu_strecken(pt, kv, radius=0.15)
    tropf = A.unter_kanten(pt, nt, np.array(bau.tropfkanten, float).reshape(-1, 2, 3), laenge=0.45, quer=0.004) \
        if bau.tropfkanten else None
    hoehe = float(P[:, 1].max())
    mk = pat.masken(pt, nt, kante=d_k, tropf=tropf, boden=0.0, hoehe=hoehe, massstab=0.8)
    # Rost an Schwellern und Radläufen (Spritzwasser, stehende Nässe hinter der Radlauflippe)
    w = pat.wert
    hu = bau.huelle
    lippe = np.array([[a, b] for a, b in bau.lippe], float).reshape(-1, 2, 3)
    d_l = A.abstand_zu_strecken(pt, lippe, radius=0.2)
    r1 = A.rauschen(pt, 7.0, seed + 31, 4)
    r2 = A.rauschen(pt, 22.0, seed + 32, 3)
    schweller = _schwelle(0.42 - pt[:, 1], 0.0, 0.18) * (1 - _schwelle(np.abs(nt[:, 1]), 0.75, 0.95))
    nah = np.exp(-d_l / (0.03 + 0.05 * w))
    rost_feld = np.clip(0.9 * nah + 0.75 * schweller, 0, 1.2)
    rost_x = _schwelle(rost_feld * (0.55 + 0.45 * r1) + 0.25 * (r2 - 0.5), 0.42, 0.62) * float(pa["rost"]) * w
    mk["rost"] = np.maximum(mk["rost"], rost_x)
    # Unterboden: nach unten gewandte Flächen (Spritzwasser, Streusalz, stehende Nässe) rosten flächig in Flecken
    ub = float(pa.get("unterboden") or 0.0)
    if ub > 0:
        unten = _schwelle(-nt[:, 1], 0.2, 0.65)
        r3 = A.rauschen(pt, 11.0, seed + 33, 3)
        rost_u = _schwelle(unten * (0.4 + 0.45 * r1) + 0.45 * (r3 - 0.5), 0.56, 0.7) * ub * w
        mk["rost"] = np.maximum(mk["rost"], rost_u)
    mk["schmutz"] = np.maximum(mk["schmutz"], 0.45 * _schwelle(0.35 - pt[:, 1], 0.0, 0.25) * (0.6 + 0.4 * r1))
    basis = _srgb_lin(pa["lack"])
    rgb, rau, met, _h = A.lack_farbe(basis, mk, stufe=w)
    # Ausbleichen: Sonne auf Oberseiten (Haube, Dach, Kofferraum), heller und entsättigt
    sonne = _schwelle(nt[:, 1], 0.15, 0.85) * (0.75 + 0.25 * r1) * float(pa["ausbleichen"])
    lack_anteil = np.clip(1 - mk["rost"] - mk["abplatzer"] - mk["schmutz"], 0, 1)
    grau = rgb.mean(1, keepdims=True)
    blass = 0.55 * rgb + 0.45 * grau
    blass = blass * 1.45 + 0.025
    rgb = rgb + (blass - rgb) * (sonne * lack_anteil)[:, None]
    if ub > 0:
        # Unterbodenschutz (dunkel, matt) auf Unterseite und Radhaus-Innenwand, darunter blüht der Rost in Flecken
        radhaus = (np.abs(pt[:, 0]) < hu.x_innen + 0.005) & (pt[:, 1] < float(np.max(hu.H[:, :, 1])) * 0.5)
        dunkel = np.maximum(unten, radhaus.astype(float)) * (1 - np.clip(mk["rost"], 0, 1))
        schutz = _srgb_lin("#2c2b29") * (0.8 + 0.4 * r2[:, None])
        rgb = rgb + (schutz - rgb) * (0.9 * dunkel)[:, None]
    bild = np.zeros((n, n, 3))
    bild[maske] = np.clip(rgb, 0, 1)
    bild = A.ausdehnen(bild, maske, schritte=12)
    leer = ~A.ausdehnen(maske[..., None].astype(float), maske, schritte=12)[..., 0].astype(bool)
    bild[leer] = basis
    bau.textur = _png(bild)
    bau.patina = pat
    bau.info["textur"] = {"groesse": n, "belegt": round(float(maske.mean()), 3),
                          "rost_anteil": round(float((mk["rost"] > 0.5).mean()), 3), "material": lack}
    if ub > 0:
        u = unten > 0.5
        bau.info["textur"]["unterboden_rost"] = round(float((mk["rost"][u] > 0.5).mean()) if u.any() else 0.0, 3)
    return bau.textur


def _atlas(p):
    """Raster des Scheiben-Atlas: je Scheibe ein Feld (Front, Heck, je Seite die Seitenscheiben) und ein Feld mit
    gleichmäßigem Staub für LOD1. Rückgabe (spalten, zeilen, felder)."""
    n = 2 + 2 * len(p["fenster"]["seiten"]) + 1
    sp = int(math.ceil(math.sqrt(n * 2)))           # Felder eher hoch als breit (Seiten­scheiben)
    ze = int(math.ceil(n / sp))
    return sp, ze, n


def scheiben_uv(p, zelle, h, v):
    """UV im Scheiben-Atlas: Feld ``zelle`` (None = LOD1-Feld), h/v 0..1 (v = 0 unten). Rand 4 % je Feld."""
    sp, ze, n = _atlas(p)
    k = n - 1 if zelle is None else int(zelle)
    cx, cy = k % sp, k // sp
    h = min(max(float(h), 0.0), 1.0)
    v = min(max(float(v), 0.0), 1.0)
    return ((cx + 0.04 + 0.92 * h) / sp, (cy + 0.04 + 0.92 * (1.0 - v)) / ze)


def scheiben_backen(bau: Bau, groesse=None):
    """Scheibentextur backen (nur numpy): je Atlasfeld dunkles Glas unter einer Staubschicht. Gründe: Staub setzt sich
    unten ab und sammelt sich am Gummi (Rand), Wasser hat von oben senkrechte Bahnen ausgewaschen, flach liegende
    Scheiben (Front, Heck) tragen mehr. Ergebnis ``bau.scheiben_textur`` = (Farbe-PNG, Rauheit/Metall-PNG)."""
    import abnutzung as A
    p = bau.plan
    sc = p["scheiben"]
    staub = float(sc["staub"])
    if staub <= 0:
        return None
    transparent = bool(sc.get("transparent"))
    n = int(groesse or sc["groesse"])
    sp, ze, nf = _atlas(p)
    felder = list(bau.scheiben_felder) + [None] * (nf - len(bau.scheiben_felder))
    yy, xx = np.mgrid[0:n, 0:n]
    u, v = (xx + 0.5) / n, (yy + 0.5) / n
    cx, cy = np.minimum((u * sp).astype(int), sp - 1), np.minimum((v * ze).astype(int), ze - 1)
    k = cy * sp + cx
    h = np.clip(((u * sp - cx) - 0.04) / 0.92, 0, 1)
    vv = 1.0 - np.clip(((v * ze - cy) - 0.04) / 0.92, 0, 1)        # 0 = unten
    d = np.full((n, n), 0.6 * staub)
    seed = int(p["patina"]["seed"])
    for f, feld in enumerate(felder):
        m = k == f
        if feld is None or not m.any():
            continue
        W, H = max(feld["breite"], 0.1), max(feld["hoehe"], 0.1)
        if feld["schraeg"]:
            H *= 1.6                                     # geneigte Scheibe: Bogenlänge größer als die Höhe
        pts = np.c_[h[m] * W, vv[m] * H, np.full(m.sum(), 10.0 * f)]
        rand = np.minimum.reduce([h[m] * W, (1 - h[m]) * W, vv[m] * H, (1 - vv[m]) * H])
        unten = _schwelle(0.4 - vv[m], 0.0, 0.4)
        r1 = A.rauschen(pts, 5.0, seed + 41, 4)
        r2 = A.rauschen(pts, 14.0, seed + 42, 3)
        bahn = A.rauschen(pts, 10.0, seed + 43, 3, streckung=(1.0, 0.07, 1.0))
        gewaschen = _schwelle(bahn, 0.56, 0.72) * (0.35 + 0.4 * vv[m])     # Bahnen von oben, unten verlaufen sie
        if transparent:
            # durchsichtig: Staub sitzt am Rand (Gummi, Wischerkante) und unten, die Mitte bleibt klar; Wasserbahnen
            # waschen von oben senkrechte Streifen aus, feine Flecken (Regentropfen) liegen verstreut
            tropfen = _schwelle(A.rauschen(pts, 60.0, seed + 44, 2), 0.66, 0.8)
            unten_t = _schwelle(0.3 - vv[m], 0.0, 0.3)
            wert = ((0.04 if feld["schraeg"] else 0.0) + 0.45 * unten_t ** 1.5 + 0.9 * np.exp(-rand / 0.04)
                    + 0.2 * (r1 - 0.5) + 0.08 * (r2 - 0.5) + 0.12 * tropfen - 0.25 * gewaschen)
            d[m] = np.clip(wert * staub * 1.4, 0.0, 1.0)
        else:
            wert = (0.42 + (0.18 if feld["schraeg"] else 0.0) + 0.3 * unten + 0.35 * np.exp(-rand / 0.035)
                    + 0.45 * (r1 - 0.5) + 0.15 * (r2 - 0.5) - 0.25 * gewaschen)
            d[m] = np.clip(wert * staub * 1.5, 0.0, 0.95)
    if transparent:
        d[k == nf - 1] = 0.85          # LOD1-Feld: ohne Innenraum fast undurchsichtig (dunkel, staubig)
    glas = _srgb_lin(sc["ton"] if transparent else MATERIALIEN["GlassDark"][0])
    farbe = _srgb_lin(sc["farbe"])
    rgb = glas[None, None, :] * (1 - d[..., None]) + farbe[None, None, :] * d[..., None]
    rau = 0.08 + 0.82 * d
    alpha = None
    if transparent:
        a0, a1 = (float(x) for x in sc["alpha"])
        alpha = a0 + (a1 - a0) * np.clip(d, 0, 1)
        alpha[k == nf - 1] = 0.94
        rau = 0.05 + 0.8 * d
    import io
    from PIL import Image
    b = io.BytesIO()
    mr = np.zeros((n, n, 3), np.uint8)
    mr[..., 1] = np.round(np.clip(rau, 0, 1) * 255).astype(np.uint8)       # glTF: G = Rauheit, B = Metall (0)
    Image.fromarray(mr, "RGB").save(b, "PNG", optimize=True)
    bau.scheiben_textur = (_png(rgb, alpha), b.getvalue())
    bau.info["scheiben"] = {"groesse": n, "felder": nf, "staub_mittel": round(float(d.mean()), 3),
                            "material": sc["material"], "transparent": transparent}
    if transparent:
        felder_a = alpha[k < len(bau.scheiben_felder)]
        bau.info["scheiben"]["alpha"] = {"min": round(float(felder_a.min()), 3),
                                         "median": round(float(np.median(felder_a)), 3),
                                         "anteil_klar": round(float((felder_a <= 0.35).mean()), 3)}
    return bau.scheiben_textur


def _png(rgb_linear, alpha=None):
    """PNG aus linearer Farbe (sRGB-kodiert); ``alpha`` (linear 0…1) ergibt ein RGBA-Bild."""
    import io
    from PIL import Image
    c = np.clip(np.asarray(rgb_linear, dtype=np.float64), 0, 1)
    srgb = np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)
    b = io.BytesIO()
    if alpha is None:
        Image.fromarray(np.round(srgb * 255).astype(np.uint8), "RGB").save(b, "PNG", optimize=True)
    else:
        a = np.round(np.clip(np.asarray(alpha, float), 0, 1) * 255).astype(np.uint8)
        Image.fromarray(np.dstack([np.round(srgb * 255).astype(np.uint8), a]), "RGBA").save(b, "PNG", optimize=True)
    return b.getvalue()


# ----------------------------------------------------------------------------------------------------------------------
# Normalen und GLB
# ----------------------------------------------------------------------------------------------------------------------
def _normalen(netz, T, quelle, P, winkel=38.0):
    """Normale je Dreiecksecke (T, 3, 3): glatte Flächen mitteln die Nachbarn (gleicher Punkt, beide glatt, Winkel
    unter ``winkel``), harte Flächen nehmen ihre Flächennormale."""
    fn = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
    ln = np.linalg.norm(fn, axis=1, keepdims=True)
    fe = fn / np.maximum(ln, 1e-12)
    glatt = np.array([netz.F[f][2] for f in quelle], bool)
    out = np.repeat(fe[:, None, :], 3, axis=1)
    cosg = math.cos(math.radians(winkel))
    an = {}
    for t, tri in enumerate(T):
        if glatt[t]:
            for v in tri:
                an.setdefault(int(v), []).append(t)
    for v, ts in an.items():
        ts = np.asarray(ts)
        N = fe[ts]
        W = fn[ts]
        dots = N @ N.T > cosg
        summe = dots.astype(float) @ W
        summe /= np.maximum(np.linalg.norm(summe, axis=1, keepdims=True), 1e-12)
        for k, t in enumerate(ts):
            c = int(np.nonzero(T[t] == v)[0][0])
            out[t, c] = summe[k]
    return out


def glb_schreiben(pfad, bau: Bau, asset_extras=None):
    netz = bau.netz
    T, quelle = dreiecke_von(netz)
    P = np.asarray(netz.P, float)
    N = _normalen(netz, T, quelle, P)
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

    lack = bau.plan["textur"]["material"]
    schm = bau.plan["scheiben"]["material"]
    transparent = bool(bau.plan["scheiben"].get("transparent"))
    leu, sglas = leuchten_namen(bau.plan)
    lt = bau.leuchten_textur or {}
    mats, mat_index = [], {}
    images, textures, samplers = [], [], []
    pt = bau.patina

    def tex(daten, name):
        samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
        images.append({"bufferView": view(daten), "mimeType": "image/png", "name": name})
        textures.append({"sampler": len(samplers) - 1, "source": len(images) - 1, "name": name})
        return len(textures) - 1

    def material(name):
        if name not in mat_index:
            m = {"name": name, "extras": {"knetomati": {"platz": name}}}
            if name in lt:
                farbe, mr = lt[name]
                m["pbrMetallicRoughness"] = {"baseColorFactor": [1.0, 1.0, 1.0, 1.0], "metallicFactor": 1.0,
                                             "roughnessFactor": 1.0, "baseColorTexture": {"index": tex(farbe, name)},
                                             "metallicRoughnessTexture": {"index": tex(mr, name + "_MR")}}
                m["extras"]["knetomati"] = {"textur": "leuchten" if name == leu else "streuscheibe", "eigen": True}
                if name == sglas:
                    m["alphaMode"] = "BLEND"
                    m["doubleSided"] = True
            elif name == schm and bau.scheiben_textur is not None:
                ids = []
                for k, daten in enumerate(bau.scheiben_textur):
                    samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
                    images.append({"bufferView": view(daten), "mimeType": "image/png",
                                   "name": name + ("" if k == 0 else "_Rauheit")})
                    textures.append({"sampler": len(samplers) - 1, "source": len(images) - 1, "name": images[-1]["name"]})
                    ids.append(len(textures) - 1)
                m["pbrMetallicRoughness"] = {"baseColorFactor": [1.0, 1.0, 1.0, 1.0], "metallicFactor": 1.0,
                                             "roughnessFactor": 1.0, "baseColorTexture": {"index": ids[0]},
                                             "metallicRoughnessTexture": {"index": ids[1]}}
                m["extras"]["knetomati"] = {"textur": "scheibe", "eigen": True}
                if transparent:
                    m["alphaMode"] = "BLEND"
                    m["doubleSided"] = True
            elif name == lack and bau.textur is not None:
                samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
                images.append({"bufferView": view(bau.textur), "mimeType": "image/png", "name": name})
                textures.append({"sampler": len(samplers) - 1, "source": len(images) - 1, "name": name})
                m["pbrMetallicRoughness"] = {"baseColorFactor": [1.0, 1.0, 1.0, 1.0], "metallicFactor": 0.15,
                                             "roughnessFactor": 0.75, "baseColorTexture": {"index": len(textures) - 1}}
                m["extras"]["knetomati"] = {"textur": "lack", "eigen": True}
            else:
                farbe, met, rau = MATERIALIEN.get(name, MATERIALIEN["Steel"] if name == lack else
                                                  MATERIALIEN["GlassDark"] if name == schm else ("#808080", 0, 0.8))
                if name == lack:
                    farbe = bau.plan["patina"]["lack"]
                alpha = GLASS_ALPHA if name == "Glass" else 1.0
                m["pbrMetallicRoughness"] = {"baseColorFactor": [float(c) for c in _srgb_lin(farbe)] + [alpha],
                                             "metallicFactor": met, "roughnessFactor": rau}
                if name == "Glass":            # gemeinsamer Platz: klares Glas, durchscheinend, beidseitig
                    m["alphaMode"] = "BLEND"
                    m["doubleSided"] = True
            if pt is not None:
                m["extras"]["knetomati"]["patina"] = pt.beschreibung(name)
            mat_index[name] = len(mats)
            mats.append(m)
        return mat_index[name]

    prims = []
    mat_t = np.array([netz.F[f][1] for f in quelle], dtype=object)
    for name in netz.materialien():
        s = np.nonzero(mat_t == name)[0]
        if not len(s):
            continue
        pos = P[T[s]].reshape(-1, 3)
        nrm = N[s].reshape(-1, 3)
        uv = np.zeros((len(s), 3, 2))
        col = np.ones((len(s), 3, 3))
        for k, t in enumerate(s):
            f = quelle[t]
            idx = netz.F[f][0]
            for c in range(3):
                pos_i = idx.index(T[t, c])
                if f in netz.UV:
                    uv[k, c] = netz.UV[f][pos_i]
                if f in netz.C:
                    col[k, c] = netz.C[f][pos_i]
        uv = uv.reshape(-1, 2)
        if name not in (lack, schm) and name not in lt:
            uv = _uv_box(pos, nrm)
        col = col.reshape(-1, 3)
        schl = np.round(np.c_[pos, nrm, uv, col] * 1e5).astype(np.int64)
        _, erst, inv = np.unique(schl, axis=0, return_index=True, return_inverse=True)
        inv = inv.reshape(-1)
        attr = {"POSITION": acc(pos[erst], "VEC3", minmax=True), "NORMAL": acc(nrm[erst], "VEC3"),
                "TEXCOORD_0": acc(uv[erst], "VEC2"),
                "COLOR_0": acc(np.c_[np.clip(col[erst], 0, 1), np.ones(len(erst))], "VEC4")}
        prims.append({"attributes": attr, "indices": acc(inv.astype(np.int64), "SCALAR", ziel=34963),
                      "material": material(name), "mode": 4})
    node = {"name": "Body", "mesh": 0, "extras": {"knetomati": {"baustein": "karosserie", "lod": bau.lod}}}
    if pt is not None:
        node["extras"]["knetomati"]["patina"] = pt.beschreibung()
    gltf = {"asset": {"version": "2.0", "generator": "Knet-O-MatI bausteine_karosserie"}, "scene": 0,
            "scenes": [{"nodes": [0]}], "nodes": [node], "meshes": [{"name": "Body", "primitives": prims}],
            "materials": mats}
    if images:
        gltf["images"], gltf["textures"], gltf["samplers"] = images, textures, samplers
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
    return pfad


def glb_aus_netz(pfad, netz: KNetz, name="Body"):
    """Beliebiges KNetz (z. B. ``stapler_teile``) als GLB mit einem Knoten schreiben (ohne Lacktextur)."""
    bau = Bau(plan_vollstaendig({"name": name}), 0)
    bau.netz = netz
    return glb_schreiben(pfad, bau)


def _uv_box(pos, nrm):
    a = np.abs(nrm)
    uv = np.where((a[:, 1] >= np.maximum(a[:, 0], a[:, 2]))[:, None], pos[:, [0, 2]],
                  np.where((a[:, 0] >= a[:, 2])[:, None], pos[:, [2, 1]], pos[:, [0, 1]]))
    return uv


PATINA_REGELN = {"GlassDark": {"staerke": 0.45, "kanten": False, "verfeinern": False},
                 "Glass": {"staerke": 0.4, "kanten": False, "verfeinern": False},
                 "Rubber": {"staerke": 0.7, "verfeinern": False}, "Fabric": {"staerke": 0.8, "verfeinern": False},
                 "_standard": {"staerke": 0.9, "verfeinern": False}}


def liefern(plan, ordner, budget=None, patina_anwenden=True, log=print) -> dict:
    """LOD0 und LOD1 bauen, Lacktextur backen, GLBs schreiben (``modell.glb``, ``modell_lod1.glb``) und die
    Vertexschicht von ``patina`` anwenden. ``budget`` (lod0, lod1) wird geprüft (Fehler bei Überschreitung)."""
    import patina as PT
    os.makedirs(ordner, exist_ok=True)
    erg = {}
    textur, pat, scheiben, leuchten = None, None, None, None
    for lod, datei in ((0, "modell.glb"), (1, "modell_lod1.glb")):
        bau = bauen(plan, lod)
        if lod == 0:
            textur = lack_backen(bau)
            pat = bau.patina
            scheiben = scheiben_backen(bau)
            if bau.plan["scheinwerfer"]["art"] == "reflektor":
                leuchten = leuchten_backen(bau)
        else:
            bau.textur, bau.patina, bau.scheiben_textur = textur, pat, scheiben
            bau.leuchten_textur = leuchten
        pfad = os.path.join(ordner, datei)
        glb_schreiben(pfad, bau)
        if patina_anwenden:
            lack = bau.plan["textur"]["material"]
            regeln = dict(PATINA_REGELN, **{lack: {"art": "textur"}})
            if bau.plan["scheiben"]["material"] != "GlassDark":
                regeln[bau.plan["scheiben"]["material"]] = {"art": "textur"}
            for name in leuchten_namen(bau.plan):
                regeln[name] = {"art": "textur"}
            pv = PT.patina(bau.plan["patina"]["stufe"], regeln,
                           parameter={"boden_y": 0.0, "griffstellen": bau.griffstellen}, seed=bau.plan["patina"]["seed"])
            g = PT._glb_skin().Glb.lesen(pfad)
            gl = g.j["nodes"][0].get("extras", {}).get("knetomati", {})
            gl.pop("patina", None)
            bericht = pv.glb(g)
            g.speichern(pfad)
            bau.info["patina_vertex"] = {"kanten": bericht["kanten"], "knoten": bericht["knoten"]}
        if budget is not None and bau.info["dreiecke"] > budget[lod]:
            raise PlanFehler(f"LOD{lod}: {bau.info['dreiecke']} Dreiecke > Budget {budget[lod]}")
        erg[f"lod{lod}"] = dict(bau.info, datei=pfad)
        log(f"LOD{lod}: {bau.info['dreiecke']} Dreiecke, Maße {bau.info['masse']}")
    return erg


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2:
        print("Aufruf: python bausteine_karosserie.py <plan.json> <ordner> [lod0_budget lod1_budget]")
        return 2
    plan = json.loads(open(argv[0], encoding="utf-8").read())
    budget = (int(argv[2]), int(argv[3])) if len(argv) >= 4 else None
    erg = liefern(plan, argv[1], budget)
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk in ("dreiecke", "masse", "datei")}
                      for k, v in erg.items()}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
