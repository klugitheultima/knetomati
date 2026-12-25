"""Baum-Baustein: Laub- und Nadelbäume mit Blattkarten sowie Totholz, als GLB mit Detailstufen, Jungform und
Zerstört-Fassung. Reiner Rechenteil (numpy, zlib, struct), braucht kein bpy; läuft mit dem App-Python und in Blender.

Aufruf:  python bausteine_baum.py <art> <ausgabeordner> [parameter.json]
         (art: birke | kiefer | totholz; schreibt modell.glb, modell_lod1.glb, modell_lod2.glb, modell_jung*.glb,
         blattmaske*.png bzw. rinde*.png und baum_info.json)
Aus Python:  liefern(art, ordner, parameter)  oder  baue(art, parameter, stufe, groesse) -> Netz

Aufbau (Leitfaden: planung/technik/baeume.md):
1. Skelett: Stamm und Äste als fein abgetastete Mittellinien mit Radius je Punkt (`Ast`). Erzeugt durch Wachstum je
   Ordnung (Stamm 0, Hauptäste 1, Zweige 2, Feinzweige 3) nach den Parametern der Art (Kronenhülle, Winkel, Schwerkraft,
   Aufbiegen, Quirle, Einseitigkeit, Bruchenden).
2. Röhren: jede Achse ist EINE glatte Röhre (Ringe mit Parallel-Transport, weiche Normalen, Ringabstand nach Radius und
   Krümmung). Gabeln sind sympodial: die stärkere Fortsetzung bleibt dieselbe Röhre, der Seitenast beginnt im
   Elternast mit verdicktem Kragen. So gibt es keine Knicke und keine offenen Gabelenden.
3. Laub: Blatt- bzw. Nadelbüschel als gekreuzte Karten (UV2 0..1 je Karte) entlang der Zweige, mit Lücken zwischen
   den Zweigvorhängen. Normalen der Karten zeigen aus der Krone heraus (weiche Kronenschattierung).
4. Detailstufen aus demselben Skelett: weniger Seiten/Ringe, weniger und größere Karten, Fernstufe als wenige
   Kreuzkarten. Danach Einpassen in die Zielhülle (Breite/Tiefe/Höhe, optional exakte min/max je Achse).
5. Zerstört-Fassung: Stamm bricht in `bruch_hoehe`, der Stumpf bleibt mit gezackter Bruchkante stehen, das Oberteil
   liegt am Boden (Laub gequetscht und ausgedünnt).

Kodierung für einen Laub-Shader (eine Surface, ein Material):
- TEXCOORD_1 (UV2): Rinde (−2, −2), Blattkarte 0..1 (u quer, v = 1 an der Kartenbasis, 0 an der Spitze).
- TEXCOORD_0: Laub y = Kronenhöhe (0 Kronenunterkante … 1 Spitze), Rinde y = Höhe relativ zum Baum.
  Bei Totholz ist TEXCOORD_0 die Rinden-UV (u rundum, v längs, gekachelt) für die Rindentextur.
- COLOR_0 (RGBA, linear): Rinde = Rindenfarbe, a = 1. Laub rgb = 0,5 neutral, a = konstanter Zufallswert je Karte < 1.
- Material „Vegetation“: Blattmaske als Basisfarbe/Alpha über TEXCOORD_1 (alphaMode MASK, kleiner Schwellwert, da
  COLOR_0.a mit multipliziert wird). Das Eckpixel (0, 0) der Maske ist deckend weiß – dort landet die Rinde (−2, −2)
  mit CLAMP_TO_EDGE, die Rindenfarbe kommt so unverfälscht aus COLOR_0. Wer die Maske nicht will:
  `blattmaske_im_glb = False`.
- Material „DeadWood“ (Totholz): Grundfarbe helles Holz, Borke per COLOR_0 abgedunkelt, Bruchenden hell; dazu eine
  kachelbare Rindentextur (Graustufen) und Normalenkarte über TEXCOORD_0.

Achsen: Datei-Achsen direkt (X quer, Y oben, Front −Z), Meter. Ursprung am Stammfuß.
"""
from __future__ import annotations

import json
import math
import os
import struct
import sys
import zlib

import numpy as np

# ----------------------------------------------------------------------------
# Parameter je Art
# ----------------------------------------------------------------------------
_GEMEINSAM = {
    "hoehe": 10.0,
    "breite": None,          # Zielausdehnung X (None = wie gewachsen)
    "tiefe": None,           # Zielausdehnung Z
    "huelle_min": None,      # exakte Hülle [x, z] min (überschreibt breite/tiefe), z. B. aus einem Bestand
    "huelle_max": None,
    "drehung_max": 180.0,    # nur mit huelle_min/max: Skelett um die Stammachse drehen (±Grad), bis es am besten passt
    "seed": 1,
    "budget": [6500, 610, 104],          # Dreiecke je Stufe (nah, mittel, fern) für den sichtbaren Knoten
    "budget_zerstoert": None,            # None = wie budget
    "groessen": [1.0, 0.65],
    "jung": {},                          # Überschreibungen für die Jungform (Faktor 0,65)
    "zerstoert": True,
    "zerstoert_zustand": "umgeknickt",   # extras.zustand des Knotens <name>_zerstoert (Schadenszustand-Format)
    "bruch_hoehe": 0.34,                 # relativ zur Höhe
    "fall_richtung": None,               # Grad (0 = +X, 90 = vorn −Z); None = so, dass das Oberteil flach liegt
    "blattmaske_im_glb": True,
    "material": "Vegetation",
    # Hängeform (Trauerwuchs, z. B. Hängebirke); aus = bisheriges Verhalten
    "haengezweige": False,               # Zweige wachsen kurz bogenförmig nach außen und hängen dann senkrecht herab
    "haenge_bogen": [0.2, 0.5],          # Bogenlänge (m) bis der Zweig senkrecht hängt
    "haenge_tief": 0.27,                 # Zweigspitzen nicht tiefer als dieser Anteil der Höhe
    "wipfel_zweige": 0,                  # Hängezweige am Leittrieb
    "zweig_laub_ab": 0.25,               # Laub an Zweigen ab diesem Anteil der Zweiglänge
    "karten_haengen": 0.0,               # Kartenachse 0 = längs des Zweigs … 1 = senkrecht nach unten (Nahstufe)
    "karten_haengen_mittel": None,       # dasselbe für die Mittelstufe (None = wie Nahstufe)
    "karte_mittel": None,                # Kartengröße [Länge, Breite] der Mittelstufe (None = aus karte abgeleitet)
    "karten_mittel_je_bueschel": 2,      # Karten je Büschel in der Mittelstufe (1 = Vorhangkarte nach außen)
    "mittel_vorhang": False,             # Mittelstufe: je Hängezweig eine lange Vorhangkarte (Hängeform)
    "mittel_ohne_aeste": False,          # Mittelstufe: Äste nicht als Röhre (Budget ganz für die Vorhangkarten)
    "zweig_roehre_anteil": 1.0,          # Anteil der Laubzweige mit Röhrenansatz (Rest zeigen nur die Karten)
    "karten_normal_oben": 0.7,           # Aufwärtsanteil der Kartennormalen (Kronenschattierung)
    "fern_volumen": False,               # Fernstufe als geschlossenes Kronenvolumen statt Kreuzkarten
    "volumen_seiten": 8,
    "volumen_saum": [0.55, 0.3],         # Fernvolumen: gezackter Saum (Anhebung jeder zweiten Ecke, Zufall) × Saumhöhe
    "volumen_ei": True,                  # Fernvolumen oben schmaler (eiförmig); False = Schirm
    "mittel_volumen": False,             # Mittelstufe als gelapptes Kronenvolumen statt Karten
    "volumen_zipfel": 0.0,               # Mittelvolumen: 0 = Polster, 1 = lange, nach unten zipfelnde Lappen
}

ARTEN = {
    "birke": {
        **_GEMEINSAM,
        "hoehe": 11.0, "breite": 3.9, "tiefe": 3.2, "seed": 7,
        "stamm_radius": 0.17, "stamm_spitze": 0.012, "stamm_neigung": 2.0, "stamm_schwung": 0.012,
        "wurzelanlauf": 0.35, "stamm_bis": 1.0,
        "rinde": "birke",
        "kronenansatz": 0.38, "kronenform": "haenge", "kronen_bauch": 0.42,
        "aeste": 17, "quirl": 1, "ast_von": 0.39, "ast_bis": 0.92,
        "ast_winkel": [50.0, 24.0],          # Grad gegen die Senkrechte unten / oben: schräg aufwärts
        "ast_laenge": 2.3, "ast_radius": 0.40, "ast_schwerkraft": 0.30, "ast_aufbiegen": 0.0, "ast_zufall": 0.10,
        "einseitig": [0.0, 0.0],
        "zweige": 10, "zweig_von": 0.22, "zweig_laenge": [1.3, 3.0], "zweig_winkel": 70.0, "zweig_schwerkraft": 2.6,
        "zweig_radius": 0.014, "zweig_aufbiegen": 0.0,
        "feinzweige": 0,
        "haengezweige": True, "haenge_bogen": [0.2, 0.5], "haenge_tief": 0.27, "wipfel_zweige": 9,
        "zweig_laub_ab": 0.06, "karten_haengen": 0.55, "karten_haengen_mittel": 0.9, "karte_mittel": [1.7, 0.8],
        "fern_volumen": True, "zweig_roehre_anteil": 0.45, "karten_mittel_je_bueschel": 1, "mittel_ohne_aeste": True, "mittel_vorhang": True,
        "mittel_volumen": True, "volumen_zipfel": 1.0, "karten_normal_oben": 1.4,
        "laub": "blatt", "karte": [0.66, 0.44], "karten_abstand": 0.30, "karten_je_bueschel": 2, "zweig_roehre": 0.25,
        "laub_ab": 0.0, "laub_ast_ab": 0.7, "karten_neigung": 0.0,
        "bruch_hoehe": 0.336,
        "jung": {"seed": 21, "breite": 2.42, "tiefe": 1.98, "aeste": 12, "ast_winkel": [40.0, 20.0],
                 "ast_schwerkraft": 0.25, "kronenansatz": 0.36, "ast_von": 0.34, "zweige": 8,
                 "zweig_laenge": [0.7, 1.8], "haenge_tief": 0.24, "wipfel_zweige": 6, "bruch_hoehe": 0.36},
    },
    "kiefer": {
        **_GEMEINSAM,
        "hoehe": 12.0, "breite": 6.6, "tiefe": 5.8, "seed": 11,
        "stamm_radius": 0.21, "stamm_spitze": 0.03, "stamm_neigung": 3.0, "stamm_schwung": 0.015,
        "wurzelanlauf": 0.30, "stamm_bis": 0.97,
        "rinde": "kiefer", "rot_ab": 0.42,
        "kronenansatz": 0.62, "kronenform": "schirm", "kronen_bauch": 0.55,
        "aeste": 18, "quirl": 3, "ast_von": 0.60, "ast_bis": 0.95,
        "ast_winkel": [82.0, 52.0],
        "ast_laenge": 3.1, "ast_radius": 0.38, "ast_schwerkraft": 0.12, "ast_aufbiegen": 0.55, "ast_zufall": 0.12,
        "einseitig": [0.45, -0.12],
        "zweige": 5, "zweig_von": 0.35, "zweig_laenge": [0.55, 1.1], "zweig_winkel": 55.0, "zweig_schwerkraft": 0.0,
        "zweig_radius": 0.022, "zweig_aufbiegen": 0.6,
        "feinzweige": 0,
        "stummel": 6,                        # tote Aststummel am kahlen Stamm
        "fern_volumen": True, "mittel_volumen": True, "mittel_ohne_aeste": True, "volumen_saum": [0.0, 0.15],
        "volumen_ei": False, "volumen_zipfel": 0.0,
        "laub": "nadel", "karte": [0.82, 0.68], "karten_abstand": 0.22, "karten_je_bueschel": 2, "zweig_roehre": 0.6,
        "laub_ab": 0.0, "laub_ast_ab": 0.6, "karten_neigung": 0.7,
        "bruch_hoehe": 0.43,
        "jung": {"seed": 5, "breite": 4.09, "tiefe": 3.60, "kronenansatz": 0.42, "ast_von": 0.40, "aeste": 15,
                 "kronenform": "kegel", "einseitig": [0.12, 0.0], "ast_winkel": [75.0, 45.0], "stummel": 3,
                 "bruch_hoehe": 0.37},
    },
    "totholz": {
        **_GEMEINSAM,
        "hoehe": 8.763, "seed": 3, "material": "DeadWood",
        "huelle_min": [-3.6378, -3.3594], "huelle_max": [3.2022, 3.5858],
        "budget": [2000, 400, 150],
        "stamm_radius": 0.28, "stamm_spitze": 0.03, "stamm_neigung": 3.0, "stamm_schwung": 0.02,
        "wurzelanlauf": 0.55, "stamm_bis": 0.80,
        "rinde": "totholz",
        "spalt": [0.12, 0.40, 200.0],         # dunkler Längsriss im Stamm: von/bis (relativ zur Höhe), Winkel (Grad)
        "gabel": 0.41,                       # Hauptgabel (relativ): Stamm läuft als Stämmling A weiter, B zweigt ab
        "gabel_winkel": [28.0, 36.0],        # A, B gegen die Senkrechte
        "gabel_richtung": 180.0,             # Azimut von A (Grad, 0 = +X); B gegenüber
        "gabel_b_radius": 0.78,
        "drehung_max": 40.0,                 # Einpassen darf das Skelett nur so weit drehen (Gabel bleibt quer zur Front)
        "kronenansatz": 0.41, "kronenform": "vase",
        "aeste": 4, "quirl": 1, "ast_von": 0.12, "ast_bis": 0.8,
        "ast_winkel": [55.0, 40.0], "ast_laenge": 2.5, "ast_radius": 0.5, "ast_schwerkraft": 0.04,
        "ast_aufbiegen": 0.12, "ast_zufall": 0.08,
        "einseitig": [0.0, 0.0],
        "zweige": 4, "zweig_von": 0.3, "zweig_laenge": [0.7, 1.6], "zweig_winkel": 38.0, "zweig_schwerkraft": 0.0,
        "zweig_radius": 0.03, "zweig_aufbiegen": 0.25,
        "feinzweige": 2, "feinzweig_laenge": [0.35, 0.8],
        "bruch_anteil": 0.35,               # Anteil abrupt abgebrochener Enden (hell)
        "stummel": 3,
        "laub": None,
        "bruch_hoehe": 0.26,
        "jung": {"seed": 8, "huelle_min": [-2.30, -2.02], "huelle_max": [1.96, 2.24], "gabel": 0.36,
                 "gabel_winkel": [27.0, 35.0], "zweige": 3, "stummel": 2},
    },
}

# Detailstufen: Röhrenseiten und Ringabstand (m) je Ordnung (Stamm, Hauptast, Zweig, Feinzweig), Kartengröße
STUFEN = {
    0: {"seiten": (12, 5, 3, 3), "ring": (0.45, 0.65, 9, 9), "zweige": True, "fein": True, "karten_faktor": 1.0},
    1: {"seiten": (5, 3, 3, 3), "ring": (1.6, 2.0, 9, 9), "zweige": False, "fein": False, "karten_faktor": 2.4},
    2: {"seiten": (3, 3, 3, 3), "ring": (4.0, 9, 9, 9), "zweige": False, "fein": False, "karten_faktor": 0.0},
}
STUFEN_TOTHOLZ = {
    0: {"seiten": (10, 8, 5, 3), "ring": (0.38, 0.4, 0.45, 0.9), "zweige": True, "fein": True},
    1: {"seiten": (5, 4, 3, 3), "ring": (1.6, 1.4, 1.8, 9), "zweige": True, "fein": False},
    2: {"seiten": (4, 3, 3, 3), "ring": (3.0, 2.5, 9, 9), "zweige": True, "fein": False},
}

UV2_RINDE = (-2.0, -2.0)
LAUB_RGB = 0.5
ALPHA_CUTOFF = 0.1
ALPHA_BEREICH = (0.2, 0.98)          # COLOR_0.a je Karte (× Maske ≥ 0,5 → sichtbar bei Schwellwert 0,1)


def parameter(art: str, ueberschreiben: dict | None = None, jung: bool = False) -> dict:
    if art not in ARTEN:
        raise ValueError(f"unbekannte Baumart: {art} (bekannt: {', '.join(ARTEN)})")
    p = json.loads(json.dumps(ARTEN[art]))
    for k, v in (ueberschreiben or {}).items():
        if k not in p:
            raise ValueError(f"unbekannter Parameter für {art}: {k}")
        p[k] = v
    if jung:
        f = p["groessen"][1] if len(p["groessen"]) > 1 else 0.65
        j = p.get("jung") or {}
        p["hoehe"] = round(p["hoehe"] * f, 4)
        p["stamm_radius"] *= 0.72
        p["ast_laenge"] *= 0.72
        for k in ("breite", "tiefe"):
            if p.get(k) and k not in j:
                p[k] = round(p[k] * 0.62, 3)
        for k, v in j.items():
            p[k] = v
        p["_faktor"] = f
    else:
        p["_faktor"] = 1.0
    p["_art"] = art
    return p


# ----------------------------------------------------------------------------
# Netz (Dateiachsen) mit allen Attributen
# ----------------------------------------------------------------------------
class Netz:
    """Dreiecksnetz in Teilen (numpy). art je Ecke: 0 Rinde, 1 Laubkarte, 2 Bruchfläche, 3 Laubvolumen."""

    def __init__(self):
        self.teile = []

    def teil(self, P, N, uv0, uv1, C, I, art):
        P = np.asarray(P, float)
        k = len(P)
        self.teile.append({"P": P, "N": np.asarray(N, float), "uv0": np.asarray(uv0, float),
                           "uv1": np.asarray(uv1, float), "C": np.asarray(C, float),
                           "I": np.asarray(I, np.int64).reshape(-1, 3), "art": np.full(k, art, np.int8)})

    def zusammen(self):
        if not self.teile:
            z = np.zeros((0, 3))
            return {"P": z, "N": z, "uv0": np.zeros((0, 2)), "uv1": np.zeros((0, 2)), "C": np.zeros((0, 4)),
                    "I": np.zeros((0, 3), np.int64), "art": np.zeros(0, np.int8)}
        off, I = 0, []
        for t in self.teile:
            I.append(t["I"] + off)
            off += len(t["P"])
        d = {k: np.concatenate([t[k] for t in self.teile]) for k in ("P", "N", "uv0", "uv1", "C", "art")}
        d["I"] = np.concatenate(I)
        self.teile = [d]
        return d

    def dreiecke(self):
        return int(sum(len(t["I"]) for t in self.teile))

    def anhaengen(self, anderes):
        self.teile.extend(anderes.teile)

    def bbox(self):
        d = self.zusammen()
        return d["P"].min(0), d["P"].max(0)


def _norm(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def _rot(v, achse, w):
    """Rodrigues: v um achse (Einheitsvektor) um w drehen; v (…,3)."""
    a = _norm(achse)
    c, s = math.cos(w), math.sin(w)
    return v * c + np.cross(a, v) * s + np.outer(v @ a, a).reshape(np.shape(v)) * (1 - c)


def _senkrecht(d):
    if abs(d[1]) < 0.9:
        v = np.array((-d[2], 0.0, d[0]))            # d × (0, 1, 0)
    else:
        v = np.array((0.0, d[2], -d[1]))            # d × (1, 0, 0)
    n = math.sqrt(float(v @ v)) or 1e-12
    return v / n


def _hash01(*werte):
    x = 0x9E3779B1
    for w in werte:
        x = (x ^ (int(w * 1000003) & 0xFFFFFFFF)) * 0x85EBCA6B & 0xFFFFFFFF
        x ^= x >> 13
    return (x & 0xFFFFFF) / float(0x1000000)


# ----------------------------------------------------------------------------
# Skelett
# ----------------------------------------------------------------------------
class Ast:
    def __init__(self, pts, r, ordnung, ende="spitz", eltern=None, t_eltern=0.0, laub=False):
        self.pts = np.asarray(pts, float)
        self.r = np.asarray(r, float)
        self.ordnung = ordnung
        self.ende = ende           # spitz | bruch | offen
        self.eltern = eltern
        self.t_eltern = t_eltern
        self.laub = laub
        self.kinder = []
        self.fern = True           # in Mittel-/Fernstufe mitbauen
        self.baender = []          # (s_von, s_bis, winkel, breite): scharfe Farbbänder (Birke)
        self.id = 0

    def laenge(self):
        return float(np.linalg.norm(np.diff(self.pts, axis=0), axis=1).sum())

    def s_werte(self):
        if getattr(self, "_s_von", None) is not self.pts:
            self._s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(self.pts, axis=0), axis=1))])
            self._s_von = self.pts
        return self._s

    def an(self, t):
        """Punkt, Richtung, Radius bei Anteil t der Länge."""
        s = self.s_werte()
        L = s[-1]
        x = min(max(t, 0.0), 1.0) * L
        i = int(np.clip(np.searchsorted(s, x) - 1, 0, len(s) - 2))
        u = (x - s[i]) / max(s[i + 1] - s[i], 1e-9)
        p = self.pts[i] * (1 - u) + self.pts[i + 1] * u
        d = _norm(self.pts[i + 1] - self.pts[i])
        r = self.r[i] * (1 - u) + self.r[i + 1] * u
        return p, d, r


def _wachsen(start, richtung, laenge, r0, r1, rng, schwerkraft=0.0, aufbiegen=0.0, zufall=0.1, schritt=0.2,
             spitze_exp=1.0, aussen=None):
    """Mittellinie wachsen lassen: Richtung biegt sich je Schritt (Schwerkraft nach unten, Aufbiegen nach oben,
    Zufall seitlich). Radius verjüngt sich von r0 nach r1."""
    n = max(3, int(math.ceil(laenge / schritt)) + 1)
    d = _norm(richtung)
    p = np.array(start, float)
    pts, rs = [p.copy()], [r0]
    ds = laenge / (n - 1)
    phase = rng.uniform(0, 6.28, 2)
    for i in range(1, n):
        t = i / (n - 1)
        g = np.array([0.0, -1.0, 0.0]) * schwerkraft * ds * (0.4 + 1.6 * t)
        a = np.array([0.0, 1.0, 0.0]) * aufbiegen * ds * max(0.0, t - 0.35) * 2.2
        q = _senkrecht(d)
        w = np.cross(d, q)
        z = (q * math.sin(phase[0] + t * 7.0) + w * math.cos(phase[1] + t * 5.0)) * zufall * ds * 1.6
        d = _norm(d + g + a + z)
        p = p + d * ds
        pts.append(p.copy())
        rs.append(r0 + (r1 - r0) * (t ** spitze_exp))
    return np.array(pts), np.array(rs)


def _huelle_faktor(form, u):
    """Relative Astlänge nach Höhe in der Krone (u = 0 unten … 1 oben)."""
    u = min(max(u, 0.0), 1.0)
    if form == "oval":
        return max(0.15, math.sin(math.pi * (0.12 + 0.88 * u) ** 0.85)) * (1.0 - 0.35 * u)
    if form == "schirm":
        return 0.55 + 0.45 * math.sin(math.pi * min(1.0, 0.25 + 0.85 * u)) - 0.35 * max(0.0, u - 0.85) / 0.15
    if form == "kegel":
        return max(0.2, 1.0 - 0.8 * u)
    if form == "vase":
        return 0.7 + 0.3 * u
    if form == "haenge":
        # Hängebirke: locker hochoval, längste Äste im unteren Drittel bis zur Mitte, oben rundlich-spitz
        return max(0.2, math.sin(math.pi * (0.15 + 0.85 * u)) ** 0.7 * (1.0 - 0.3 * u))
    return 1.0


def _haengelinie(start, aussen, L, bogen, e0, rng, schritt=0.12, neigung=0.14):
    """Mittellinie eines Hängezweigs: startet in Richtung `aussen` (waagrecht, Einheitsvektor), um e0 (rad)
    angehoben, biegt sich auf der Bogenlänge `bogen` weich nach unten und hängt dann fast senkrecht (um `neigung`
    nach außen geneigt), mit leichtem seitlichem Pendeln."""
    n = max(4, int(math.ceil(L / schritt)))
    ds = L / n
    oben = np.array([0.0, 1.0, 0.0])
    seit = _n3(_x3(oben, aussen))
    ph = rng.uniform(0, 6.28, 2)
    amp = rng.uniform(0.03, 0.1)
    e1 = -math.pi / 2 + neigung
    p = np.array(start, float)
    pts = [p.copy()]
    for i in range(1, n + 1):
        s = (i - 0.5) * ds
        k = min(1.0, s / max(bogen, 1e-3))
        k = k * k * (3 - 2 * k)
        e = e0 + (e1 - e0) * k
        w = amp * math.sin(ph[0] + s * 2.3)
        h = aussen * math.cos(w) + seit * math.sin(w)
        d = h * math.cos(e) + oben * math.sin(e) + seit * (0.05 * math.sin(ph[1] + s * 3.1))
        p = p + _n3(d) * ds
        pts.append(p.copy())
    return np.array(pts)


def _haengezweige(p, aeste, haupt, stamm, rng):
    """Hängeform: an jedem Hauptast viele lange, dünne Zweige, die kurz nach außen bogen und dann wie ein Vorhang
    senkrecht herabhängen (Spitzen nicht tiefer als `haenge_tief` × Höhe); dazu einige am Leittrieb."""
    H = p["hoehe"]
    y_min = p["haenge_tief"] * H
    oben = np.array([0.0, 1.0, 0.0])

    def zweig(eltern, t, aussen, L):
        pe, de, re = eltern.an(t)
        bogen = rng.uniform(*p["haenge_bogen"])
        e0 = math.radians(rng.uniform(5, 35))
        tief = y_min * rng.uniform(1.0, 1.3)
        L = min(L, max(0.35, pe[1] - tief + bogen * 0.5))
        pts = _haengelinie(pe, aussen, L, bogen, e0, rng)
        r0 = min(p["zweig_radius"] * rng.uniform(0.8, 1.2), re * 0.8)
        tt = np.linspace(0, 1, len(pts))
        a = Ast(pts, r0 + (max(0.004, r0 * 0.3) - r0) * tt, 2, ende="spitz", eltern=eltern, t_eltern=t,
                laub=p["laub"] is not None)
        eltern.kinder.append(a)
        aeste.append(a)

    for (a, _, u) in haupt:
        nz = max(3, int(round(p["zweige"] * min(1.4, a.laenge() / p["ast_laenge"] + 0.3))))
        basis = a.pts[0]
        for i in range(nz):
            tz = p["zweig_von"] + (1 - p["zweig_von"]) * (i + rng.uniform(0.15, 0.85)) / nz
            pe, de, re = a.an(tz)
            hz = np.array([pe[0] - basis[0], 0.0, pe[2] - basis[2]])
            if float(hz @ hz) < 1e-4:
                hz = np.array([de[0], 0.0, de[2]])
            hz = _n3(hz) if float(hz @ hz) > 1e-8 else np.array([1.0, 0.0, 0.0])
            seite = 1 if i % 2 == 0 else -1
            aussen = _n3(_rot3(hz, oben, seite * rng.uniform(0.25, 1.15)))
            L = rng.uniform(*p["zweig_laenge"]) * (0.55 + 0.6 * tz)
            zweig(a, tz, aussen, L)
        # Astspitze: ein Zweig hängt direkt vom Astende (keine kahlen Spitzen, die wie Nadelbaumäste abstehen)
        pe, de, re = a.an(1.0)
        hz = np.array([de[0], 0.0, de[2]])
        hz = _n3(hz) if float(hz @ hz) > 1e-6 else np.array([1.0, 0.0, 0.0])
        zweig(a, 0.985, hz, rng.uniform(*p["zweig_laenge"]) * 0.9)
    # Leittrieb: Wipfel mit kürzeren Hängezweigen rundum
    nw = int(p.get("wipfel_zweige", 0))
    k = p["kronenansatz"]
    az0 = rng.uniform(0, 2 * math.pi)
    for i in range(nw):
        t = (k + 0.45 * (1 - k)) + (0.985 - (k + 0.45 * (1 - k))) * (i + rng.uniform(0.2, 0.8)) / max(nw, 1)
        az = az0 + i * math.radians(137.5)
        aussen = np.array([math.cos(az), 0.0, -math.sin(az)])
        L = rng.uniform(*p["zweig_laenge"]) * 0.55 * (1.15 - 0.6 * (i / max(nw, 1)))
        zweig(stamm, t, aussen, L)


def skelett(p: dict) -> list[Ast]:
    rng = np.random.default_rng(p["seed"])
    H = p["hoehe"]
    art = p["_art"]
    aeste = []

    # --- Stamm -------------------------------------------------------------
    H_st = H * p["stamm_bis"]
    n = max(8, int(H_st / 0.25))
    t = np.linspace(0, 1, n + 1)
    neig = math.radians(p["stamm_neigung"])
    az = rng.uniform(0, 2 * math.pi)
    ph = rng.uniform(0, 6.28, 4)
    sw = p["stamm_schwung"] * H
    x = math.sin(neig) * H_st * t ** 1.4 * math.cos(az) + sw * (np.sin(ph[0] + t * 5.1) - math.sin(ph[0])) * t
    z = math.sin(neig) * H_st * t ** 1.4 * math.sin(az) + sw * (np.sin(ph[1] + t * 4.3) - math.sin(ph[1])) * t
    y = H_st * t
    pts = np.c_[x, y, z]
    r0, r1 = p["stamm_radius"], p["stamm_spitze"]
    r = r1 + (r0 - r1) * (1 - t) ** 0.9
    ende = "spitz" if art != "totholz" else "bruch"
    stamm = Ast(pts, r, 0, ende=ende)
    stamm.wurzel = p["wurzelanlauf"]
    if p["rinde"] == "birke":
        stamm.baender = _birke_baender(p, np.random.default_rng(p["seed"] + 99))
    aeste.append(stamm)

    def kind(eltern, t_e, richtung, L, r_basis, ordnung, schwer, auf, zuf, ende="spitz", laub=False,
             schritt=None):
        pe, de, re = eltern.an(t_e)
        r_basis = min(r_basis, re * 0.92)
        r_ende = max(0.006, r_basis * (0.18 if ende == "spitz" else 0.55))
        pts, rs = _wachsen(pe, richtung, L, r_basis, r_ende, rng, schwer, auf, zuf,
                           schritt=schritt or (0.22 if ordnung <= 1 else 0.14))
        a = Ast(pts, rs, ordnung, ende=ende, eltern=eltern, t_eltern=t_e, laub=laub)
        eltern.kinder.append(a)
        aeste.append(a)
        return a

    def richtung_aus(az, winkel_v):
        w = math.radians(winkel_v)
        return np.array([math.sin(w) * math.cos(az), math.cos(w), -math.sin(w) * math.sin(az)])

    eins = np.array([p["einseitig"][0], 0.0, -p["einseitig"][1]])
    bruch_anteil = p.get("bruch_anteil", 0.0)

    # --- Totholz: Hauptgabel (Stamm läuft als Stämmling A weiter, B zweigt ab) ---------------------------
    haupt = []
    if art == "totholz":
        g = p["gabel"]
        azA = math.radians(p["gabel_richtung"])
        # Stamm bis zur Gabel kürzen und als Stämmling A fortsetzen
        sg = stamm.s_werte()
        k = int(np.searchsorted(sg / sg[-1], g))
        basis_pts, basis_r = stamm.pts[:k + 1], stamm.r[:k + 1]
        pg, dg, rg = stamm.an(g)
        LA = H * 0.66
        zs = p.get("staemmling_zufall", 0.04)
        ptsA, rsA = _wachsen(pg, richtung_aus(azA, p["gabel_winkel"][0]), LA, rg, 0.03, rng,
                             schwerkraft=0.05, aufbiegen=0.0, zufall=zs, schritt=0.22)
        stamm.pts = np.vstack([basis_pts, ptsA[1:]])
        stamm.r = np.concatenate([basis_r, rsA[1:] * (rg / rsA[0]) * np.linspace(1.0, 0.8, len(rsA) - 1)])
        stamm.r[-1] = 0.03
        tg = sg[k] / stamm.laenge()
        B = kind(stamm, tg * 0.985, richtung_aus(azA + math.pi + rng.uniform(-0.25, 0.25), p["gabel_winkel"][1]),
                 H * 0.6, rg * p["gabel_b_radius"], 1, 0.06, 0.0, zs, ende="spitz")
        haupt = [(stamm, tg, 1.0), (B, 0.0, 1.0)]

        def gabel_ende(achse, t, ordnung, n, spreiz, laenge, radius_fak):
            """Endgabel: n Zweige fächern um die Achsrichtung (V-Form), manche brechen ab."""
            pe, de, re = achse.an(t)
            q = _senkrecht(de)
            q = _rot(q[None], de, rng.uniform(0, 2 * math.pi))[0]
            for kk in range(n):
                w = (kk - (n - 1) / 2) * spreiz + rng.uniform(-0.12, 0.12)
                qq = _rot(q[None], de, kk * 2.2)[0] if n > 2 else q
                dirn = _norm(de * math.cos(w) + qq * math.sin(w) + np.array([0, 0.12, 0]))
                e = "bruch" if rng.random() < bruch_anteil else "spitz"
                f = kind(achse, t, dirn, laenge * rng.uniform(0.75, 1.15), re * radius_fak, ordnung, 0.0, 0.1, 0.15,
                         ende=e)
                if ordnung >= 3:
                    f.fern = False
        # Seitenäste an den Stämmlingen (nach außen, wechselnd), jeder mit Endgabel
        mitte = stamm.pts[k]
        for (achse, t0, _) in haupt:
            na = p["aeste"]
            phi0 = rng.uniform(0, 2 * math.pi)
            for i in range(na):
                ta = t0 + (1 - t0) * (p["ast_von"] + (p["ast_bis"] - p["ast_von"]) * (i + rng.uniform(0.2, 0.8)) / na)
                pe, de, re = achse.an(ta)
                # abwechselnd nach vorn/hinten (quer zur Gabelebene), damit die Krone auch in der Tiefe steht
                hz = np.array([de[0], 0.0, de[2]])
                hz = _n3(hz) if float(hz @ hz) > 1e-6 else np.array([1.0, 0.0, 0.0])
                quer = np.array([-hz[2], 0.0, hz[0]]) * (1 if (i + (0 if achse is stamm else 1)) % 2 else -1)
                q = _n3(_rot3(quer, np.array([0.0, 1.0, 0.0]), rng.uniform(-0.45, 0.45)) + hz * 0.35)
                w = math.radians(rng.uniform(38, 58))
                dirn = _norm(de * math.cos(w) + q * math.sin(w) + np.array([0, 0.1, 0]))
                L = p["ast_laenge"] * rng.uniform(0.75, 1.2) * (1.15 - 0.4 * (ta - t0) / (1 - t0 + 1e-6))
                e = "bruch" if rng.random() < bruch_anteil * 0.6 else "offen"
                a = kind(achse, ta, dirn, L, re * p["ast_radius"], 2, p["ast_schwerkraft"], p["ast_aufbiegen"],
                         p["ast_zufall"], ende=e)
                if e == "offen":
                    a.ende = "spitz"
                    gabel_ende(a, 0.82, 3, 2, 0.45, L * 0.45, 0.8)
            gabel_ende(achse, 0.88, 2, 3, 0.4, p["ast_laenge"] * 0.75, 0.85)
    else:
        # --- Hauptäste am Stamm ---------------------------------------------------------------------
        na = p["aeste"]
        quirl = max(1, int(p["quirl"]))
        n_ebenen = int(math.ceil(na / quirl))
        gold = math.radians(137.5)
        az0 = rng.uniform(0, 2 * math.pi)
        k = 0
        for e in range(n_ebenen):
            u = (e + rng.uniform(0.25, 0.75)) / n_ebenen if quirl > 1 else (e + 0.5) / n_ebenen
            ta = p["ast_von"] + (p["ast_bis"] - p["ast_von"]) * u
            ta = ta / p["stamm_bis"]
            if ta >= 0.985:
                continue
            for j in range(quirl):
                if k >= na:
                    break
                k += 1
                if quirl > 1:
                    az = az0 + e * 0.9 + j * 2 * math.pi / quirl + rng.uniform(-0.35, 0.35)
                else:
                    az = az0 + k * gold + rng.uniform(-0.25, 0.25)
                wv = p["ast_winkel"][0] + (p["ast_winkel"][1] - p["ast_winkel"][0]) * u + rng.uniform(-6, 6)
                d = richtung_aus(az, wv)
                horiz = np.array([d[0], 0, d[2]])
                horiz = horiz / max(np.linalg.norm(horiz), 1e-6)
                L = p["ast_laenge"] * _huelle_faktor(p["kronenform"], u) * rng.uniform(0.82, 1.12)
                L *= max(0.35, 1.0 + float(horiz @ eins))
                pe, de, re = stamm.an(ta)
                rb = re * p["ast_radius"] * (0.75 + 0.35 * min(1.0, L / p["ast_laenge"]))
                a = kind(stamm, ta, d, L, rb, 1, p["ast_schwerkraft"], p["ast_aufbiegen"], p["ast_zufall"],
                         laub=p["laub"] is not None)
                haupt.append((a, 0.0, u))

        # Wipfel: Stammspitze trägt Laub (Birke: Leittrieb)
        stamm.laub = p["laub"] is not None

    # --- Zweige (Ordnung 2) an Hauptästen ------------------------------------------------------------
    if art != "totholz" and p.get("haengezweige"):
        _haengezweige(p, aeste, haupt, stamm, rng)
    elif art != "totholz":
        for (a, _, u) in haupt:
            nz = max(2, int(round(p["zweige"] * min(1.3, a.laenge() / p["ast_laenge"] + 0.3))))
            for i in range(nz):
                tz = p["zweig_von"] + (1 - p["zweig_von"]) * (i + rng.uniform(0.2, 0.8)) / nz
                pe, de, re = a.an(tz)
                seite = 1 if i % 2 == 0 else -1
                q = _norm(np.cross(de, [0, 1, 0]))
                if np.linalg.norm(q) < 1e-6:
                    q = _senkrecht(de)
                w = math.radians(p["zweig_winkel"] + rng.uniform(-12, 12))
                dirn = _norm(de * math.cos(w) + q * seite * math.sin(w) + np.array([0, rng.uniform(-0.2, 0.25), 0]))
                L = rng.uniform(*p["zweig_laenge"]) * (1.0 - 0.35 * tz)
                kind(a, tz, dirn, L, p["zweig_radius"] * rng.uniform(0.8, 1.2), 2, p["zweig_schwerkraft"],
                     p["zweig_aufbiegen"], 0.25, laub=p["laub"] is not None)
        # Stummel am kahlen Stamm (Kiefer): kurze, tote, abgebrochene Äste
        for i in range(int(p.get("stummel", 0))):
            ta = rng.uniform(0.18, p["kronenansatz"] * 0.95)
            az = rng.uniform(0, 2 * math.pi)
            pe, de, re = stamm.an(ta)
            st = kind(stamm, ta, richtung_aus(az, rng.uniform(70, 95)), rng.uniform(0.12, 0.35), re * 0.22, 1,
                      0.05, 0.0, 0.05, ende="bruch")
            st.fern = False
            st.stummel = True
    else:
        # Feinzweige an den Endgabeln der Stämmlinge (Totholz)
        for a in [x for x in aeste if x.ordnung == 2 and x.eltern is not None and x.eltern.ordnung <= 1
                  and x.t_eltern > 0.85]:
            for i in range(p["feinzweige"]):
                tz = 0.45 + 0.4 * (i + rng.uniform(0.2, 0.8)) / p["feinzweige"]
                pe, de, re = a.an(tz)
                q = _senkrecht(de)
                q = _rot(q[None], de, rng.uniform(0, 2 * math.pi))[0]
                dirn = _norm(de * 0.75 + q * 0.6 + np.array([0, 0.2, 0]))
                e = "bruch" if rng.random() < bruch_anteil * 0.7 else "spitz"
                f = kind(a, tz, dirn, rng.uniform(*p["feinzweig_laenge"]), re * 0.6, 3, 0.0, 0.15, 0.2, ende=e)
                f.fern = False
        for i in range(int(p.get("stummel", 0))):
            ta = rng.uniform(0.2, p["gabel"] * 0.9) / 1.0
            pe, de, re = stamm.an(ta * 0.5)
            az = rng.uniform(0, 2 * math.pi)
            st = kind(stamm, ta * 0.5, richtung_aus(az, rng.uniform(50, 70)), rng.uniform(0.12, 0.3), re * 0.4, 1,
                      0.0, 0.0, 0.05, ende="bruch")
            st.fern = False
            st.stummel = True

    for i, a in enumerate(aeste):
        a.id = i
        if not hasattr(a, "stummel"):
            a.stummel = False
    return aeste


# ----------------------------------------------------------------------------
# Rindenfarben (linear, je Ecke)
# ----------------------------------------------------------------------------
def _birke_baender(p, rng):
    """Dunkle Querstriche der Birke: (s_von, s_bis, winkel_mitte, winkel_breite) längs des Stamms."""
    out = []
    s = 0.9
    H = p["hoehe"] * p["stamm_bis"]
    while s < H * p.get("baender_bis", 0.72):
        h = rng.uniform(0.025, 0.06) * (1.0 - 0.4 * s / H)
        for _ in range(rng.integers(1, 4)):                     # 1–3 Striche je Band, versetzt rundum
            out.append((s, s + h, rng.uniform(0, 2 * math.pi), rng.uniform(0.5, 1.9)))
        s += rng.uniform(0.18, 0.42)
    return out


def _farbe(p, ast, s, y, theta, r, rng_wert, s_band=None):
    art = p["rinde"]
    H = p["hoehe"]
    if art == "birke":
        if ast.ordnung >= 2 or r < 0.025:
            return np.array([0.10, 0.065, 0.05])                  # dünne Zweige rotbraun-dunkel
        weiss = np.array([0.80, 0.80, 0.76]) * (0.92 + 0.08 * rng_wert)
        if ast.ordnung == 0:
            fuss = 0.9
            if y < fuss:                                          # dunkler rissiger Fuß
                k = (1 - y / fuss) ** 0.7
                riss = 0.5 + 0.5 * math.sin(theta * 7 + y * 9)
                dunkel = np.array([0.07, 0.065, 0.06]) * (0.8 + 0.4 * riss)
                return weiss * (1 - k) + dunkel * k
            sb = s if s_band is None else s_band
            for (a, b, wm, wb) in ast.baender:
                if a - 1e-4 <= sb <= b + 1e-4:
                    dw = abs((theta - wm + math.pi) % (2 * math.pi) - math.pi)
                    if dw < wb / 2:
                        return np.array([0.035, 0.033, 0.03])
            # feine Lentizellen-Schatten
            return weiss * (0.9 + 0.1 * math.sin(theta * 3 + s * 2.3))
        # Hauptäste: zur Spitze hin grauer/dunkler
        k = min(1.0, max(0.0, (0.06 - r) / 0.04))
        return weiss * (1 - k) + np.array([0.12, 0.09, 0.07]) * k
    if art == "kiefer":
        rot_ab = p.get("rot_ab", 0.5) * H
        grau = np.array([0.20, 0.155, 0.12]) * (0.75 + 0.5 * rng_wert)
        platte = 0.5 + 0.5 * math.sin(theta * 5 + math.sin(y * 3.1) * 2 + y * 1.7)
        grau = grau * (0.7 + 0.45 * platte)
        rot = np.array([0.52, 0.17, 0.055]) * (0.85 + 0.25 * rng_wert)
        if ast.ordnung >= 1:
            if getattr(ast, "stummel", False):
                return grau * 0.9
            return np.array([0.36, 0.13, 0.05]) * (0.85 + 0.2 * rng_wert) if r > 0.012 else np.array([0.2, 0.1, 0.05])
        k = min(1.0, max(0.0, (y - rot_ab) / (0.12 * H)))
        return grau * (1 - k) + rot * k * (0.85 + 0.3 * platte)
    # totholz: Borke dunkel (multipliziert helles Holz), Längsrisse etwas dunkler
    riss = 0.5 + 0.5 * math.sin(theta * 9 + 0.7 * math.sin(s * 2.0))
    v = 0.16 + 0.06 * rng_wert + 0.04 * riss
    if y < 0.5 and ast.ordnung == 0:
        v *= 0.8 + 0.4 * (y / 0.5)                                # Fuß etwas dunkler (Erde)
    return np.array([v, v * 0.97, v * 0.93])


# ----------------------------------------------------------------------------
# Röhren
# ----------------------------------------------------------------------------
def _abtasten(ast, ringabstand, extra=(), kragen=True):
    """Ringpositionen (s) längs der Achse: nach Radius, Krümmung und erzwungenen Stellen (Farbbänder)."""
    s = ast.s_werte()
    L = s[-1]
    out = [0.0]
    x = 0.0
    step = ringabstand
    n = max(2, int(math.ceil(L / step)))
    step = L / n
    # Kragen am Ast-Ansatz: ein zusätzlicher kurzer Ring
    if kragen and ast.eltern is not None and ast.ordnung <= 1:
        _, _, re = ast.eltern.an(ast.t_eltern)
        if re * 1.6 < step:
            out.append(re * 1.6)
    while True:
        x += step
        if x >= L - step * 0.35:
            break
        out.append(x)
    out.append(L)
    if ast.baender:
        # Farbbänder liegen auf eigenen Ringpaaren: reguläre Ringe direkt daneben sind überflüssig
        kanten = np.array([e for e in extra if 0 < e < L])
        if len(kanten):
            out = [v for v in out if v in (0.0, L) or np.abs(kanten - v).min() > 0.45 * step]
    out = sorted(set(round(v, 5) for v in list(out) + [e for e in extra if 0 < e < L]))
    # Krümmung: zusätzliche Ringe, wo die Achse stark knickt
    return np.array(out)


def _frames(pts):
    """Tangenten und Parallel-Transport-Normalen."""
    n = len(pts)
    T = np.zeros((n, 3))
    T[0] = pts[1] - pts[0]
    T[-1] = pts[-1] - pts[-2]
    T[1:-1] = pts[2:] - pts[:-2]
    T = _norm(T)
    N = np.zeros((n, 3))
    N[0] = _senkrecht(T[0])
    for i in range(1, n):
        b = np.cross(T[i - 1], T[i])
        bl = np.linalg.norm(b)
        if bl < 1e-9:
            N[i] = N[i - 1]
        else:
            w = math.atan2(bl, float(T[i - 1] @ T[i]))
            N[i] = _rot(N[i - 1][None], b / bl, w)[0]
        N[i] = _norm(N[i] - T[i] * (N[i] @ T[i]))
    return T, N


def roehre(netz, p, ast, seiten, ringabstand, H_baum, uv_kachel=None, ab_s=0.0, bis_s=None, ende=None,
           bruch_rng=None, kragen=True, wurzel=0.0, baender=True):
    """Eine Achse als glatte Röhre. ab_s/bis_s schneiden einen Abschnitt (für den Bruch), ende überschreibt die
    Endform ('spitz' | 'bruch' | 'offen')."""
    s_all = ast.s_werte()
    L = s_all[-1]
    bis_s = L if bis_s is None else bis_s
    ende = ende or ast.ende
    extra = []
    for (a, b, _, _) in (ast.baender if baender else []):
        extra += [a, b]
    # Ansatzstellen kräftiger Kinder (Gabeln) immer als Ring, sonst knickt die grobe Stufe an der Gabel vorbei
    for kd in ast.kinder:
        _, _, rp = ast.an(kd.t_eltern)
        if kd.ordnung <= 1 and kd.r[0] > 0.6 * rp and not getattr(kd, "stummel", False):
            extra.append(kd.t_eltern * L)
    sv = _abtasten(ast, ringabstand, extra, kragen=baender)
    sv = sv[(sv >= ab_s - 1e-6) & (sv <= bis_s + 1e-6)]
    if len(sv) == 0 or sv[0] > ab_s + 1e-6:
        sv = np.concatenate([[ab_s], sv])
    if sv[-1] < bis_s - 1e-6:
        sv = np.concatenate([sv, [bis_s]])
    if len(sv) < 2:
        return
    C_ = [ast.an(x / L) for x in sv]
    pts = np.array([c[0] for c in C_])
    rad = np.array([c[2] for c in C_])
    T, N = _frames(pts)
    # Kragen: Seitenast beginnt im Elternast und ist am Ansatz verdickt
    if ast.eltern is not None and kragen and ab_s == 0.0:
        _, _, re = ast.eltern.an(ast.t_eltern)
        for i, x in enumerate(sv):
            if x < re * 2.2:
                rad[i] *= 1.0 + 0.35 * (1 - x / (re * 2.2)) ** 2
    m = seiten
    th = np.linspace(0, 2 * math.pi, m + 1)
    B = np.cross(T, N)
    P, Nn, uv0, uv1, C = [], [], [], [], []
    rng = np.random.default_rng(1000 + ast.id)
    rw = rng.random(m + 1)
    rw[-1] = rw[0]
    umfang_k = max(1, int(round(2 * math.pi * rad[0] / 0.45))) if uv_kachel else 1
    scharf = bool(baender and ast.baender)      # Farbbänder mit harter Kante: Ringe doppelt (unten/oben)
    C2 = []
    for i, x in enumerate(sv):
        r = rad[i]
        y_ring = pts[i][1]
        lap = 0.0
        if wurzel > 0 and ast.ordnung == 0 and y_ring < 1.2:
            lap = wurzel * math.exp(-y_ring / 0.32)
        s_ob = (x + sv[min(i + 1, len(sv) - 1)]) / 2
        s_un = (x + sv[max(i - 1, 0)]) / 2
        for j, t in enumerate(th):
            rr = r
            if lap > 0:
                lobe = max(0.0, math.cos(5 * t + 0.7)) ** 3 + 0.5 * max(0.0, math.cos(3 * t + 2.1)) ** 2
                rr = r * (1 + lap * (0.45 + 0.9 * lobe))
            spalt = False
            if ast.ordnung == 0 and p.get("spalt"):
                sv0, sv1, sw = p["spalt"]
                if sv0 * H_baum <= y_ring <= sv1 * H_baum and j % m == int(round(math.radians(sw) / (2 * math.pi)
                                                                                * m)) % m:
                    rr *= 0.72
                    spalt = True
            dirv = N[i] * math.cos(t) + B[i] * math.sin(t)
            pos = pts[i] + dirv * rr
            if i == 0 and ast.ordnung == 0 and ab_s == 0.0:
                pos[1] = 0.0
            P.append(pos)
            dr = (rad[min(i + 1, len(sv) - 1)] - rad[max(i - 1, 0)]) / max(sv[min(i + 1, len(sv) - 1)]
                                                                         - sv[max(i - 1, 0)], 1e-6)
            Nn.append(_n3(dirv - T[i] * dr))
            if uv_kachel:
                uv0.append((t / (2 * math.pi) * umfang_k, x / uv_kachel))
            else:
                uv0.append((t / (2 * math.pi), y_ring / H_baum))
            uv1.append(UV2_RINDE)
            if spalt:
                C.append(np.array([0.025, 0.022, 0.02, 1.0]))
                if scharf:
                    C2.append(np.array([0.025, 0.022, 0.02, 1.0]))
            elif scharf:
                C.append(np.r_[_farbe(p, ast, x, pos[1], t, r, rw[j], s_band=s_ob), 1.0])
                C2.append(np.r_[_farbe(p, ast, x, pos[1], t, r, rw[j], s_band=s_un), 1.0])
            else:
                C.append(np.r_[_farbe(p, ast, x, pos[1], t, r, rw[j]), 1.0])
    I = []
    k = m + 1
    nR = len(sv)
    oben = lambda i: i * k                       # noqa: E731
    unten = oben
    if scharf:
        P = P + P
        Nn = Nn + Nn
        uv0 = uv0 + uv0
        uv1 = uv1 + uv1
        C = C + C2
        unten = lambda i: (nR + i) * k           # noqa: E731
    for i in range(nR - 1):
        for j in range(m):
            a, b = oben(i) + j, oben(i) + j + 1
            c, d = unten(i + 1) + j, unten(i + 1) + j + 1
            I += [(a, b, d), (a, d, c)]
    netz.teil(P, Nn, uv0, uv1, C, I, 0)
    # Ende
    pe, te, re_ = pts[-1], T[-1], rad[-1]
    ringstart = unten(nR - 1)
    if ende == "spitz":
        tip = pe + te * max(re_ * 4, 0.03)
        Pn = [tip]
        col = C[ringstart][:3] if C else np.array([0.2, 0.2, 0.2])
        uvt = (0.5, tip[1] / H_baum) if not uv_kachel else (0.5, (sv[-1] + re_ * 4) / uv_kachel)
        netz.teil(Pn, [te], [uvt], [UV2_RINDE], [np.r_[col, 1.0]], [], 0)
        # Fächer zur Spitze als eigener Teil mit kopierten Ringpunkten (weiche Normalen bleiben)
        ring = np.array(P[ringstart:ringstart + k])
        Pf = np.vstack([ring, tip[None]])
        Nf = np.vstack([Nn[ringstart:ringstart + k], te[None]])
        Nf = _norm(Nf + te * 0.3)
        uf = uv0[ringstart:ringstart + k] + [uvt]
        Cf = C[ringstart:ringstart + k] + [np.r_[col, 1.0]]
        If = [(j, j + 1, k) for j in range(m)]
        netz.teile.pop()   # den Einzelpunkt wieder verwerfen
        netz.teil(Pf, Nf, uf, [UV2_RINDE] * (k + 1), Cf, If, 0)
    elif ende == "bruch":
        rng2 = bruch_rng or np.random.default_rng(77 + ast.id)
        ring = np.array(P[ringstart:ringstart + k])
        zack = rng2.uniform(-1, 1, k) * re_ * 0.9
        zack[-1] = zack[0]
        ring2 = ring + te * zack[:, None]
        # Ringpunkte des Röhrenendes mitzacken (sonst Spalt)
        d = netz.teile[-1]
        d["P"][ringstart:ringstart + k] = ring2
        mitte = pe + te * (re_ * rng2.uniform(-0.2, 0.6))
        Pc = np.vstack([ring2, mitte[None]])
        hell = np.array([0.95, 0.92, 0.85]) if p["rinde"] == "totholz" else np.array([0.55, 0.45, 0.33])
        if p["rinde"] != "totholz" and ast.ordnung == 0:
            hell = np.array([0.05, 0.045, 0.04])                 # angekohlter Stammbruch
        Cc = [np.r_[hell * (0.9 + 0.1 * rng2.random()), 1.0] for _ in range(k + 1)]
        if uv_kachel:
            uc = [(0.02, 0.02)] * (k + 1)                         # Bruchfläche: heller Fleck der Rindentextur
        else:
            uc = [(0.5, q[1] / H_baum) for q in Pc]
        Ic = [(j, j + 1, k) for j in range(m)]
        netz.teil(Pc, [te] * (k + 1), uc, [UV2_RINDE] * (k + 1), Cc, Ic, 2)
    # Ansatzdeckel bei dicken Seitenästen (falls der Ring aus dem Elternast ragt)
    if ast.eltern is not None and ab_s == 0.0:
        _, _, re = ast.eltern.an(ast.t_eltern)
        if rad[0] > 0.5 * re:
            ring = np.array(P[0:k])
            Pc = np.vstack([ring, pts[0][None]])
            Ic = [(k, j + 1, j) for j in range(m)]
            netz.teil(Pc, [-T[0]] * (k + 1), uv0[0:k] + [uv0[0]], [UV2_RINDE] * (k + 1), C[0:k] + [C[0]], Ic, 0)


# ----------------------------------------------------------------------------
# Laubkarten
# ----------------------------------------------------------------------------
def _n3(v):
    x, y, z = float(v[0]), float(v[1]), float(v[2])
    n = math.sqrt(x * x + y * y + z * z) or 1e-12
    return np.array((x / n, y / n, z / n))


def _x3(a, b):
    return np.array((a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]))


def _rot3(v, a, w):
    """Einen 3-Vektor v um die Einheitsachse a drehen (schnell, ohne Matrix)."""
    c, s_ = math.cos(w), math.sin(w)
    return v * c + _x3(a, v) * s_ + a * (float(v @ a) * (1 - c))


def _karte(Pl, Nl, U1, Cl, Il, basis, achse, seite, L, W, normal_aussen, alpha, flip):
    """Eine Karte (2 Dreiecke). Vorderseite zeigt aus der Krone; Normale = Kartennormale + Kronen-Außenrichtung."""
    i0 = len(Pl)
    a = _n3(achse)
    s = _n3(seite)
    hw = s * (W / 2)
    spitze = basis + a * L
    ecken = [basis - hw, basis + hw, spitze + hw, spitze - hw]
    uv = [(0, 1), (1, 1), (1, 0), (0, 0)]
    if flip:
        uv = [(1 - u, v) for (u, v) in uv]
    ng = _n3(_x3(s, a))
    if float(ng @ normal_aussen) < 0:
        ng = -ng
        ecken = [ecken[1], ecken[0], ecken[3], ecken[2]]
        uv = [uv[1], uv[0], uv[3], uv[2]]
    nn = _n3(ng * 0.45 + normal_aussen)
    Pl.extend(ecken)
    Nl.extend([nn] * 4)
    U1.extend(uv)
    Cl.extend([(LAUB_RGB, LAUB_RGB, LAUB_RGB, alpha)] * 4)
    Il += [(i0, i0 + 1, i0 + 2), (i0, i0 + 2, i0 + 3)]


def laub(netz, p, aeste, stufe, dichte, rng, mitte_krone, nur=None):
    """Blatt-/Nadelbüschel entlang der laubtragenden Achsen. dichte skaliert die Anzahl (Budget)."""
    if p["laub"] is None:
        return
    st = STUFEN[stufe]
    Pl, Nl, U1, Cl, Il = [], [], [], [], []
    Lk, Wk = p["karte"]
    kf = st["karten_faktor"]
    if stufe == 2:
        return
    abstand = p["karten_abstand"] * (kf ** 1.15) / max(dichte, 1e-3)
    Lk, Wk = Lk * kf ** 0.8, Wk * kf ** 0.8
    if stufe == 1 and p.get("karte_mittel"):
        Lk, Wk = p["karte_mittel"]
    haengen = p.get("karten_haengen", 0.0)
    if stufe == 1 and p.get("karten_haengen_mittel") is not None:
        haengen = p["karten_haengen_mittel"]
    unten = np.array([0.0, -1.0, 0.0])
    vorhang = stufe == 1 and p.get("mittel_vorhang")
    for a in aeste:
        if not a.laub or (nur is not None and a.id not in nur) or stufe in getattr(a, "ohne_stufen", ()):
            continue
        if vorhang and a.ordnung >= 2:
            # Mittelstufe Hängeform: je Hängezweig eine lange Vorhangkarte vom Ansatz bis zur Spitze (Anteil = dichte)
            if _hash01(a.id, 9.1) >= dichte:
                continue
            p0, p1 = a.pts[0], a.pts[-1]
            d = _n3(p1 - p0 + rng.normal(0, 0.05, 3))
            rad = np.array([p0[0] - mitte_krone[0], 0.0, p0[2] - mitte_krone[2]])
            rad = _n3(rad) if float(rad @ rad) > 1e-6 else np.array([1.0, 0.0, 0.0])
            q = _n3(_x3(np.array([0.0, 1.0, 0.0]), rad) + rng.normal(0, 0.25, 3))
            aussen = _n3(rad + np.array([0, p.get("karten_normal_oben", 0.7), 0]))
            Lv = float(np.linalg.norm(p1 - p0)) * 1.08 + 0.25
            _karte(Pl, Nl, U1, Cl, Il, p0 - d * 0.12, d, q, Lv, Wk * rng.uniform(0.8, 1.15), aussen,
                   rng.uniform(*ALPHA_BEREICH), rng.random() < 0.5)
            continue
        if vorhang and a.ordnung == 1:
            continue
        if stufe > 0 and a.ordnung >= 2:
            continue
        L = a.laenge()
        if a.ordnung == 0:
            von = (p["kronenansatz"] + 0.6 * (1 - p["kronenansatz"])) * L
        elif a.ordnung == 1 and stufe == 0:
            von = L * p["laub_ast_ab"]
        else:
            von = L * (p.get("zweig_laub_ab", 0.25) if a.ordnung >= 2 else 0.3)
        x = von + rng.uniform(0, abstand)
        while x < L + abstand * 0.3:
            t = min(x / L, 1.0)
            pe, de, re = a.an(t)
            # Büschel: Achse = Zweigrichtung, leicht zufällig, Laub hängt/steht nach Art
            d = _n3(de + rng.normal(0, 0.25, 3))
            if haengen > 0:
                h = haengen * (0.3 if a.ordnung == 0 and stufe == 0 else 1.0)   # Leittrieb: Wipfel steht eher
                d = _n3(d * (1 - h) + unten * h)                     # Büschel hängt (Trauerform)
            if p["laub"] == "nadel":
                d = _n3(d + np.array([0, 0.25, 0]))
            aussen = (pe - mitte_krone) * np.array([1.0, 0.5, 1.0])
            aussen = _n3(_n3(aussen) + np.array([0, p.get("karten_normal_oben", 0.7), 0]))   # aus der Krone, nach oben
            q0 = _rot3(_senkrecht(d), d, rng.uniform(0, math.pi))
            if p["laub"] == "nadel" and p["karten_neigung"] > 0:
                # eine Karte möglichst waagrecht (Schirm), die zweite senkrecht dazu
                hq = _x3(d, np.array([0.0, 1.0, 0.0]))
                if float(hq @ hq) > 0.04:
                    q0 = _n3(_n3(hq) * p["karten_neigung"] + q0 * (1 - p["karten_neigung"]))
            n_k = p["karten_je_bueschel"] if stufe == 0 else p.get("karten_mittel_je_bueschel", 2)
            if n_k == 1:
                # Einzelkarte als Vorhang: Fläche quer zur Richtung aus der Krone (zeigt nach außen)
                rad = np.array([pe[0] - mitte_krone[0], 0.0, pe[2] - mitte_krone[2]])
                if float(rad @ rad) > 1e-6:
                    q0 = _n3(_x3(np.array([0.0, 1.0, 0.0]), _n3(rad)) + rng.normal(0, 0.2, 3))
            sc = rng.uniform(0.8, 1.2) * (0.75 + 0.25 * min(1.0, t + 0.3))
            alpha = rng.uniform(*ALPHA_BEREICH)
            versatz = -d * Lk * sc * 0.18
            for kk in range(n_k):
                q = _rot3(q0, d, kk * math.pi / n_k)
                _karte(Pl, Nl, U1, Cl, Il, pe + versatz, d, q, Lk * sc, Wk * sc, aussen, alpha, rng.random() < 0.5)
            x += abstand * rng.uniform(0.75, 1.25)
    if not Pl:
        return
    Pl = np.array(Pl)
    uv0 = np.c_[np.array(U1)[:, 0], np.zeros(len(Pl))]      # y wird nach dem Einpassen als Kronenhöhe gesetzt
    netz.teil(Pl, Nl, uv0, U1, Cl, Il, 1)


def fernkrone(netz, p, aeste, rng, mitte_krone, anzahl):
    """Fernstufe: wenige große Kreuzkarten an den Hauptästen und im Wipfel."""
    Pl, Nl, U1, Cl, Il = [], [], [], [], []
    haupt = [a for a in aeste if a.ordnung == 1 and a.laub]
    stamm = aeste[0]
    orte = []
    for a in haupt:
        orte.append(a.an(0.75))
    rng.shuffle(orte)
    orte = orte[:max(1, anzahl - 2)]
    orte.append(stamm.an(0.93))
    orte.append(stamm.an(0.78))
    Lk, Wk = p["karte"]
    groesse = max(p.get("breite") or 3.0, p.get("tiefe") or 3.0) * 0.55
    for (pe, de, re) in orte:
        aussen = _norm((pe - mitte_krone) * np.array([1, 0.5, 1]) + np.array([0, 0.3, 0]))
        d = _norm(np.array([0, 1.0, 0]) + rng.normal(0, 0.15, 3))
        L = groesse * rng.uniform(0.85, 1.1)
        if p["laub"] == "nadel":
            L *= 0.85
        basis = pe - d * L * 0.5
        q0 = _rot(np.array([[1.0, 0, 0]]), d, rng.uniform(0, math.pi))[0]
        alpha = rng.uniform(*ALPHA_BEREICH)
        for kk in range(2):
            q = _rot(q0[None], d, kk * math.pi / 2)[0]
            _karte(Pl, Nl, U1, Cl, Il, basis, d, q, L, L * 0.95, aussen, alpha, rng.random() < 0.5)
    Pl = np.array(Pl)
    netz.teil(Pl, Nl, np.c_[np.array(U1)[:, 0], np.zeros(len(Pl))], U1, Cl, Il, 1)


UV2_LAUBVOLUMEN = (-1.0, -1.0)


def fernvolumen(netz, p, aeste, rng, ringe=4, seiten=None):
    """Fernstufe als geschlossenes Kronenvolumen (keine Kreuzkarten): ein glockenförmiger Körper um das Skelett der
    laubtragenden Achsen. Radius je Höhe und Richtung aus dem Skelett; der untere Rand ist gezackt (Vorhang der
    Hängezweige), die Unterseite ist zum Stamm hin hohl gewölbt. Kodierung: UV2 (−1, −1), COLOR_0 rgb 0,5 und
    a = ein Zufallswert je Volumen, UV.y = Kronenhöhe (wird nach dem Einpassen gesetzt). Netzart 3."""
    m = int(seiten or p.get("volumen_seiten", 8))
    stamm = aeste[0]
    Q = [a.pts for a in aeste if a.laub and a.ordnung >= 1]
    k = p["kronenansatz"]
    Q.append(stamm.pts[stamm.pts[:, 1] >= stamm.pts[:, 1].max() * (k + 0.4 * (1 - k))])
    Q = np.vstack(Q)
    y_top = float(Q[:, 1].max()) + 0.25
    y_bot = float(Q[:, 1].min())
    if y_top - y_bot < 0.5:
        return

    def achse(y):
        return np.array([float(np.interp(y, stamm.pts[:, 1], stamm.pts[:, 0])), 0.0,
                         float(np.interp(y, stamm.pts[:, 1], stamm.pts[:, 2]))])
    rel = Q - np.array([achse(y) for y in Q[:, 1]])
    az = np.arctan2(-rel[:, 2], rel[:, 0])
    rr = np.hypot(rel[:, 0], rel[:, 2])
    u_q = (Q[:, 1] - y_bot) / (y_top - y_bot)
    sek = ((az % (2 * math.pi)) / (2 * math.pi) * m + 0.5).astype(int) % m
    us = list(np.linspace(0.9, 0.2, max(1, ringe))) if ringe > 1 else [0.5]

    def radius(u, j, band):
        sel = (np.abs(u_q - u) < band) & ((sek == j) | (sek == (j + 1) % m) | (sek == (j - 1) % m))
        r = float(np.percentile(rr[sel], 92)) if sel.sum() >= 3 else 0.0
        return r
    R = np.zeros((len(us), m))
    for i, u in enumerate(us):
        for j in range(m):
            R[i, j] = radius(u, j, 0.16)
    R = np.maximum(R, 0.25)
    if p.get("volumen_ei", True):
        R *= np.clip(1.12 - 0.4 * np.array(us) ** 2, 0.6, 1.0)[:, None]                  # eiförmig: oben schmaler
    R = (R + np.roll(R, 1, 1) * 0.5 + np.roll(R, -1, 1) * 0.5) / 2.0 * 1.08        # glätten, Kartenüberstand
    # Ringe: Spitze, Zwischenringe, gezackter Saum (Vorhang); innen hohler Scheitel über dem Kronenansatz
    P, ring_idx = [], []
    y_ap = y_top - 0.15
    P.append(achse(y_ap) + np.array([0.0, y_ap, 0.0]))
    for i, u in enumerate(us):
        y = y_bot + u * (y_top - y_bot)
        idx = []
        for j in range(m):
            w = 2 * math.pi * j / m + 0.25 * (i % 2)
            f = R[i, j] * rng.uniform(0.85, 1.1)
            idx.append(len(P))
            P.append(achse(y) + np.array([math.cos(w) * f, y, -math.sin(w) * f]))
        ring_idx.append(idx)
    saum = []
    y_s1 = y_bot + us[-1] * (y_top - y_bot)
    for j in range(m):
        w = 2 * math.pi * j / m + 0.25 * (len(us) % 2)
        sa, sz = p.get("volumen_saum", [0.55, 0.3])
        y = y_bot + ((0.0 if j % 2 == 0 else sa) + rng.uniform(0, sz)) * (y_s1 - y_bot)
        f = R[-1, j] * rng.uniform(0.88, 1.0)
        saum.append(len(P))
        P.append(achse(y) + np.array([math.cos(w) * f, y, -math.sin(w) * f]))
    ring_idx.append(saum)
    y_innen = min(y_s1, y_bot + 0.55 * (y_s1 - y_bot) + 0.6)
    innen = len(P)
    P.append(achse(y_innen) + np.array([0.0, y_innen, 0.0]))
    P = np.array(P)
    I = [(0, ring_idx[0][(j + 1) % m], ring_idx[0][j]) for j in range(m)]
    for a_, b_ in zip(ring_idx[:-1], ring_idx[1:]):
        for j in range(m):
            j1 = (j + 1) % m
            I += [(a_[j], a_[j1], b_[j1]), (a_[j], b_[j1], b_[j])]
    I += [(innen, saum[j], saum[(j + 1) % m]) for j in range(m)]
    I = np.array(I)
    # Umlauf nach außen (Vorderseite zeigt aus dem Volumen): an der Mitte prüfen
    mitte = P[:-1].mean(0)
    t = P[I]
    fn = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    if float((fn * (t.mean(1) - mitte)).sum(1)[:len(I) - m].mean()) < 0:
        I = I[:, ::-1]
        t = P[I]
        fn = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    N = np.zeros_like(P)
    for c in range(3):
        np.add.at(N, I[:, c], fn)
    N = _norm(N)
    N[innen] = (0.0, -1.0, 0.0)
    alpha = rng.uniform(*ALPHA_BEREICH)
    C = np.tile([LAUB_RGB, LAUB_RGB, LAUB_RGB, alpha], (len(P), 1))
    w_uv = np.arctan2(-(P[:, 2] - mitte[2]), P[:, 0] - mitte[0]) / (2 * math.pi) % 1.0
    uv0 = np.c_[w_uv, np.zeros(len(P))]
    netz.teil(P, N, uv0, np.tile(UV2_LAUBVOLUMEN, (len(P), 1)), C, I, 3)


# Stufen des Mittelvolumens (Seiten, Ringe): Dreiecke = 2 × Seiten × Ringe
MITTEL_VOLUMEN = [(8, 3), (10, 4), (12, 5), (14, 6), (16, 7), (18, 8), (20, 9), (22, 10), (24, 10), (24, 11)]


def mittelvolumen(netz, p, aeste, rng, stufe_vol=None, m=None, r=None):
    """Mittelstufe als gelapptes, geschlossenes Kronenvolumen (keine Karten). Je Richtung (Sektor) folgen Radius und
    Unterkante dem Skelett der laubtragenden Achsen; so entstehen Lappen dort, wo Äste bzw. Hängezweige sind, und
    Kerben dazwischen. Mit `volumen_zipfel` > 0 (Hängeform) hängt jeder zweite Lappen deutlich tiefer und läuft
    unten spitz zu (Vorhang-Eindruck). Unterseite hohl zum Stamm. Kodierung wie fernvolumen (UV2 −1, −1; Netzart 3)."""
    if m is None:
        m, r = MITTEL_VOLUMEN[max(0, min(len(MITTEL_VOLUMEN) - 1, int(stufe_vol)))]
    stamm = aeste[0]
    k = p["kronenansatz"]
    Q = [a.pts for a in aeste if a.laub and a.ordnung >= 1]
    Q.append(stamm.pts[stamm.pts[:, 1] >= stamm.pts[:, 1].max() * (k + 0.4 * (1 - k))])
    Q = np.vstack(Q)
    y_top = float(Q[:, 1].max()) + 0.25
    if y_top - float(Q[:, 1].min()) < 0.5:
        return

    def achse(y):
        return np.array([float(np.interp(y, stamm.pts[:, 1], stamm.pts[:, 0])), 0.0,
                         float(np.interp(y, stamm.pts[:, 1], stamm.pts[:, 2]))])
    rel = Q - np.array([achse(y) for y in Q[:, 1]])
    az = np.arctan2(-rel[:, 2], rel[:, 0]) % (2 * math.pi)
    rr = np.hypot(rel[:, 0], rel[:, 2])
    sek = ((az / (2 * math.pi) * m + 0.5).astype(int)) % m
    zipfel = float(p.get("volumen_zipfel", 0.0))
    y_glob = float(np.percentile(Q[:, 1], 2))
    y_bot = np.zeros(m)
    for j in range(m):
        sel = (sek == j) | (sek == (j + 1) % m) | (sek == (j - 1) % m)
        y_bot[j] = float(np.percentile(Q[sel, 1], 3)) if sel.sum() >= 3 else y_glob
    if zipfel > 0:
        y_bot[1::2] += zipfel * 0.3 * (y_top - y_bot[1::2])            # Kerben zwischen den Zipfeln
    y_bot -= 0.15
    us = np.linspace(0.9, 0.0, r)
    P = [achse(y_top - 0.15) + np.array([0.0, y_top - 0.15, 0.0])]
    ringe = []
    for i, u in enumerate(us):
        idx = []
        for j in range(m):
            y = y_bot[j] + u * (y_top - y_bot[j])
            band = 0.6 + 0.12 * (y_top - y_bot[j]) / max(r, 1)
            w = 2 * math.pi * j / m
            sel = (np.abs(Q[:, 1] - y) < band) & ((sek == j) | (sek == (j + 1) % m) | (sek == (j - 1) % m))
            rad = float(np.percentile(rr[sel], 90)) if sel.sum() >= 3 else 0.0
            rad = max(rad * 1.08, 0.2) * rng.uniform(0.93, 1.07)
            if i > 0 and j % 2 == 1:
                rad *= 1.0 - 0.28 * zipfel                                 # senkrechte Kerben: Vorhangfalten
            if i == len(us) - 1:
                rad *= 1.0 - 0.35 * zipfel if j % 2 == 0 else 0.85        # Zipfel unten spitz
            idx.append(len(P))
            P.append(achse(y) + np.array([math.cos(w) * rad, y, -math.sin(w) * rad]))
        ringe.append(idx)
    # Radien je Ring leicht glätten (Lappen bleiben)
    P = np.array(P)
    glatt = 0.2 if zipfel > 0 else 0.3
    V = []
    for idx in ringe:
        c = P[idx]
        a0 = np.array([achse(y) for y in c[:, 1]])
        v = c - a0
        v[:, 1] = 0
        V.append(v * (1 - 2 * glatt) + (np.roll(v, 1, 0) + np.roll(v, -1, 0)) * glatt)
    if zipfel == 0:                                                       # Polster: auch senkrecht glätten
        V = [V[i] * 0.5 + (V[max(i - 1, 0)] + V[min(i + 1, len(V) - 1)]) * 0.25 for i in range(len(V))]
    for idx, v in zip(ringe, V):
        c = P[idx].copy()
        a0 = np.array([achse(y) for y in c[:, 1]])
        P[idx] = a0 + v + np.c_[np.zeros(len(c)), c[:, 1], np.zeros(len(c))]
    basen = [a.pts[0][1] for a in aeste if a.ordnung == 1 and a.laub]
    y_innen = (min(basen) if basen else y_top * k) + 0.3
    y_innen = min(y_innen, float(P[ringe[-1], 1].min()) + 0.5 * (y_top - float(P[ringe[-1], 1].min())))
    innen = len(P)
    P = np.vstack([P, achse(y_innen) + np.array([0.0, y_innen, 0.0])])
    I = [(0, ringe[0][(j + 1) % m], ringe[0][j]) for j in range(m)]
    for a_, b_ in zip(ringe[:-1], ringe[1:]):
        for j in range(m):
            j1 = (j + 1) % m
            I += [(a_[j], a_[j1], b_[j1]), (a_[j], b_[j1], b_[j])]
    saum = ringe[-1]
    I += [(innen, saum[j], saum[(j + 1) % m]) for j in range(m)]
    I = np.array(I)
    mitte = P[:-1].mean(0)
    t = P[I]
    fn = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    if float((fn * (t.mean(1) - mitte)).sum(1)[:len(I) - m].mean()) < 0:
        I = I[:, ::-1]
        t = P[I]
        fn = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    N = np.zeros_like(P)
    for c in range(3):
        np.add.at(N, I[:, c], fn)
    N = _norm(N)
    N[innen] = (0.0, -1.0, 0.0)
    alpha = rng.uniform(*ALPHA_BEREICH)
    C = np.tile([LAUB_RGB, LAUB_RGB, LAUB_RGB, alpha], (len(P), 1))
    w_uv = np.arctan2(-(P[:, 2] - mitte[2]), P[:, 0] - mitte[0]) / (2 * math.pi) % 1.0
    netz.teil(P, N, np.c_[w_uv, np.zeros(len(P))], np.tile(UV2_LAUBVOLUMEN, (len(P), 1)), C, I, 3)


# ----------------------------------------------------------------------------
# Bauen
# ----------------------------------------------------------------------------
def _stufe_p(p):
    return STUFEN_TOTHOLZ if p["_art"] == "totholz" else STUFEN


def _gebaut(p, a, stufe):
    """Wird diese Achse in dieser Stufe als Röhre gebaut?"""
    st = _stufe_p(p)[stufe]
    if a.ordnung >= 2 and not st["zweige"]:
        return False
    if a.ordnung >= 3 and not st["fein"]:
        return False
    if stufe > 0 and not a.fern:
        return False
    if stufe in getattr(a, "ohne_stufen", ()):
        return False
    if stufe == 2 and a.ordnung >= 1 and p["_art"] != "totholz":
        return False
    if stufe == 1 and a.ordnung >= 1 and p.get("mittel_ohne_aeste"):
        return False
    if stufe == 2 and p["_art"] == "totholz" and a.ordnung >= 2 and a.laenge() < 1.2:
        return False
    return True


def _rinde(netz, p, aeste, stufe, ab_hoehe=None, bis_hoehe=None, nur=None):
    st = _stufe_p(p)[stufe]
    H = p["hoehe"]
    kachel = 0.9 if p["_art"] == "totholz" else None
    for a in aeste:
        if nur is not None and a.id not in nur:
            continue
        if not _gebaut(p, a, stufe):
            continue
        seiten = st["seiten"][min(a.ordnung, 3)]
        if a.ordnung >= 1 and a.r[0] < 0.02:
            seiten = min(seiten, 4 if stufe == 0 else 3)
        ring = st["ring"][min(a.ordnung, 3)]
        ab, bis, ende = 0.0, None, None
        if a.ordnung >= 2 and p["laub"] and stufe == 0:
            # Laubzweige: nur der kräftige Ansatz als Röhre (1 Segment), den Rest zeigen die Blattkarten
            if _hash01(a.id, 3.7) >= p.get("zweig_roehre_anteil", 1.0):
                continue
            bis, ende = a.laenge() * p.get("zweig_roehre", 0.45), "offen"
        if a.ordnung == 0 and (ab_hoehe is not None or bis_hoehe is not None):
            s = a.s_werte()
            if bis_hoehe is not None:
                bis = float(np.interp(bis_hoehe, a.pts[:, 1], s))
                ende = "bruch"
            if ab_hoehe is not None:
                ab = float(np.interp(ab_hoehe, a.pts[:, 1], s))
        roehre(netz, p, a, seiten, ring, H, uv_kachel=kachel, ab_s=ab, bis_s=bis, ende=ende,
               wurzel=getattr(a, "wurzel", 0.0) if stufe == 0 or p["_art"] == "totholz" else 0.0,
               baender=(stufe == 0))


def _krone_mitte(p, aeste):
    pts = np.vstack([a.pts for a in aeste if a.ordnung >= 1] or [aeste[0].pts])
    m = pts.mean(0)
    m[1] = p["hoehe"] * (p["kronenansatz"] + 1) / 2
    return m


def _einpassen_abbildung(p, bmin, bmax):
    """Abbildung, die die Ist-Hülle auf die Soll-Hülle bringt (Stammfuß x/z = 0 bleibt fest)."""
    H = p["hoehe"]
    fy = H / max(bmax[1], 1e-6)
    if p.get("huelle_min") is not None:
        xmn, zmn = p["huelle_min"]
        xmx, zmx = p["huelle_max"]
        fxn, fxp = xmn / min(bmin[0], -1e-3), xmx / max(bmax[0], 1e-3)
        fzn, fzp = zmn / min(bmin[2], -1e-3), zmx / max(bmax[2], 1e-3)
    else:
        bx = p.get("breite")
        bz = p.get("tiefe")
        fx = bx / max(bmax[0] - bmin[0], 1e-6) if bx else 1.0
        fz = bz / max(bmax[2] - bmin[2], 1e-6) if bz else 1.0
        fxn = fxp = fx
        fzn = fzp = fz
    return (fxn, fxp, fzn, fzp, fy)


def _abbilden(P, f, w=0.6):
    fxn, fxp, fzn, fzp, fy = f
    P = P.copy()
    for ax, (fn, fp) in ((0, (fxn, fxp)), (2, (fzn, fzp))):
        x = P[:, ax]
        s = np.clip((x + w) / (2 * w), 0, 1)
        s = s * s * (3 - 2 * s)
        P[:, ax] = x * (fn + (fp - fn) * s)
    P[:, 1] *= fy
    return P


def _normalen_abbilden(N, f):
    fxn, fxp, fzn, fzp, fy = f
    fx, fz = (fxn + fxp) / 2, (fzn + fzp) / 2
    return _norm(N / np.array([fx, fy, fz]))


def _skelett_abbilden(aeste, f):
    for a in aeste:
        a.pts = _abbilden(a.pts, f)


def _beste_drehung(p, aeste, schritt=5, bereich=None):
    """Skelett um die Stammachse drehen, bis seine Ausdehnung je Halbachse am besten zur Soll-Hülle passt
    (kleinste Verzerrung beim Einpassen)."""
    P = np.vstack([a.pts for a in aeste])
    best, bw = None, 0.0
    xmn, zmn = p["huelle_min"]
    xmx, zmx = p["huelle_max"]
    bereich = p.get("drehung_max", 180) if bereich is None else bereich
    for g in range(-int(bereich), int(bereich) + 1, schritt):
        w = math.radians(g)
        c, s_ = math.cos(w), math.sin(w)
        x = P[:, 0] * c + P[:, 2] * s_
        z = -P[:, 0] * s_ + P[:, 2] * c
        f = [xmn / min(x.min(), -1e-3), xmx / max(x.max(), 1e-3), zmn / min(z.min(), -1e-3), zmx / max(z.max(), 1e-3)]
        kosten = sum(abs(math.log(max(v, 1e-3))) for v in f)
        if best is None or kosten < best:
            best, bw = kosten, w
    c, s_ = math.cos(bw), math.sin(bw)
    for a in aeste:
        neu = a.pts.copy()
        neu[:, 0] = a.pts[:, 0] * c + a.pts[:, 2] * s_
        neu[:, 2] = -a.pts[:, 0] * s_ + a.pts[:, 2] * c
        a.pts = neu
    return math.degrees(bw)


def _kronenhoehe(d, y0=None, y1=None):
    m = (d["art"] == 1) | (d["art"] == 3)
    if not m.any():
        return None
    y = d["P"][m, 1]
    y0 = y.min() if y0 is None else y0
    y1 = y.max() if y1 is None else y1
    d["uv0"][m, 1] = np.clip((y - y0) / max(y1 - y0, 1e-6), 0, 1)
    return (float(y0), float(y1))


def _bauen_intakt(p, aeste, stufe, dichte, seed_laub, rinde=None):
    netz = Netz()
    if rinde is None:
        rinde = Netz()
        _rinde(rinde, p, aeste, stufe)
    netz.anhaengen(rinde)
    rng = np.random.default_rng(seed_laub)
    mk = _krone_mitte(p, aeste)
    if p["laub"]:
        if stufe == 2 and p.get("fern_volumen"):
            fernvolumen(netz, p, aeste, rng, ringe=int(dichte))
        elif stufe == 1 and p.get("mittel_volumen"):
            mittelvolumen(netz, p, aeste, rng, stufe_vol=dichte)
        elif stufe == 2:
            fernkrone(netz, p, aeste, rng, mk, anzahl=int(dichte))
        else:
            laub(netz, p, aeste, stufe, dichte, rng, mk)
    return netz


def baue(art, ueberschreiben=None, stufe=0, jung=False, budget=None):
    """Intakte Fassung einer Stufe, eingepasst. Gibt (netz, info) zurück."""
    p = parameter(art, ueberschreiben, jung)
    budget = budget or p["budget"][stufe]
    aeste = skelett(p)
    if p.get("huelle_min") is not None:
        _beste_drehung(p, aeste)
    # 1. grob bauen, Skelett auf die Hülle strecken (Röhren bleiben rund; zweimal, weil Karten nicht mitwachsen),
    # 2. fein bauen, Netz exakt einpassen
    dichte = 1.0 if stufe < 2 else (2 if p.get("fern_volumen") else 6)
    if stufe == 1 and p.get("mittel_volumen"):
        dichte = 4
    streckung = None
    for _ in range(2):
        # zum Strecken reicht die grobe Stufe (gleiches Skelett, schnell); fein wird danach exakt eingepasst
        st_fit = 1 if (p["laub"] and stufe == 0) else stufe
        p_fit = dict(p, mittel_volumen=False) if stufe == 0 else p      # Nahstufe: Einpassen wie mit Mittelkarten
        netz = _bauen_intakt(p_fit, aeste, st_fit, dichte, p["seed"] + 100 * stufe)
        bmin, bmax = netz.bbox()
        f = _einpassen_abbildung(p, bmin, bmax)
        streckung = streckung or [round(float(v), 3) for v in f]
        _skelett_abbilden(aeste, f)
    netz, dichte = _budget_bauen(p, aeste, stufe, budget, dichte)
    d = netz.zusammen()
    f2 = _einpassen_abbildung(p, d["P"].min(0), d["P"].max(0))
    d["P"] = _abbilden(d["P"], f2)
    d["N"] = _normalen_abbilden(d["N"], f2)
    d["P"][:, 1] = np.maximum(d["P"][:, 1], 0.0)
    krone = _kronenhoehe(d)
    info = {"art": art, "stufe": stufe, "jung": jung, "dreiecke": netz.dreiecke(), "budget": budget,
            "dichte": round(float(dichte), 3), "krone_y": krone, "abbildung": [f, f2],
            "streckung": streckung}
    return netz, info, p, aeste, (f2, krone)


def _budget_bauen(p, aeste, stufe, budget, dichte):
    """Laubdichte so wählen, dass das Budget möglichst ausgeschöpft, aber nie überschritten wird."""
    rinde = Netz()
    _rinde(rinde, p, aeste, stufe)
    nr = rinde.dreiecke()
    # Zu viel Holz: feinste Achsen (hohe Ordnung, kurz) in dieser Stufe weglassen, bis es passt
    reserve = 0 if not p["laub"] else int(budget * 0.35)
    kandidaten = sorted([a for a in aeste if a.ordnung >= 2 and _gebaut(p, a, stufe)],
                        key=lambda a: (-a.ordnung, a.laenge()))
    if nr > budget - reserve and kandidaten:
        def anteil(a):
            n_ = Netz()
            _rinde(n_, p, [a], stufe)
            return n_.dreiecke()
        rest = nr
        while rest > budget - reserve and kandidaten:
            a = kandidaten.pop(0)
            weg = [a] + [k for k in a.kinder if _gebaut(p, k, stufe)]
            rest -= sum(anteil(x) for x in weg)
            for x in weg:
                x.ohne_stufen = getattr(x, "ohne_stufen", set()) | {stufe}
        rinde = Netz()
        _rinde(rinde, p, aeste, stufe)
        nr = rinde.dreiecke()
    rinde.zusammen()
    if nr > budget or (p["laub"] and nr >= budget):
        raise ValueError(f"Rinde allein braucht {nr} Dreiecke > Budget {budget} (Stufe {stufe})")

    def bau(d):
        return _bauen_intakt(p, aeste, stufe, d, p["seed"] + 100 * stufe, rinde)
    if not p["laub"]:
        return bau(dichte), dichte
    if stufe == 1 and p.get("mittel_volumen"):
        d = len(MITTEL_VOLUMEN) - 1
        while d > 0 and bau(d).dreiecke() > budget:
            d -= 1
        return bau(d), d
    if stufe == 2:
        d = 4 if p.get("fern_volumen") else 30
        while d > 1 and bau(d).dreiecke() > budget:
            d -= 1
        return bau(d), d
    netz = bau(dichte)
    for _ in range(10):
        n = netz.dreiecke()
        if budget * 0.95 <= n <= budget:
            break
        dichte = min(8.0, dichte * max(0.4, min(1.8, (budget - nr) / max(n - nr, 1) * 0.985)))
        netz = bau(dichte)
    while netz.dreiecke() > budget:
        dichte *= 0.97
        netz = bau(dichte)
    return netz, dichte


# ----------------------------------------------------------------------------
# Zerstört-Fassung
# ----------------------------------------------------------------------------
def baue_zerstoert(p, aeste, stufe, abbildung, krone, budget, dichte_hint=1.0):
    """Stumpf mit Bruchkante + liegendes Oberteil (aus demselben, schon eingepassten Skelett)."""
    rng = np.random.default_rng(p["seed"] + 500 + stufe)
    H = p["hoehe"]
    hb = H * p["bruch_hoehe"]
    stamm = aeste[0]
    # Achsen dem Stumpf / dem Oberteil zuordnen
    s = stamm.s_werte()
    s_b = float(np.interp(hb, stamm.pts[:, 1], s))
    t_b = s_b / s[-1]

    def wurzel(a):
        while a.eltern is not None and a.eltern.eltern is not None:
            a = a.eltern
        return a

    oben_ids, unten_ids = set(), set()
    for a in aeste[1:]:
        w = wurzel(a)
        (oben_ids if w.t_eltern > t_b else unten_ids).add(a.id)
    stumpf = Netz()
    _rinde(stumpf, p, aeste, stufe, bis_hoehe=hb, nur={0} | {i for i in unten_ids if aeste[i].stummel or
                                                             aeste[i].ordnung == 1 and stufe == 0})
    # Bruchkante des Stumpfs zusätzlich ausfransen: Splitter (nur nah)
    if stufe == 0:
        pe, de, re = stamm.an(t_b)
        _splitter(stumpf, p, pe, de, re, rng, H)
    oben = Netz()
    _rinde(oben, p, aeste, stufe, ab_hoehe=hb + 0.15 * (1 if stufe == 0 else 0), nur={0} | oben_ids)
    # Oberteil: Bruchende unten zackig (eigene Kappe)
    pe, de, re = stamm.an(min(1.0, t_b + 0.15 / s[-1]))
    _kappe(oben, p, pe, -de, re, rng, H, seiten=(8, 5, 4)[stufe])
    if p["laub"]:
        mk = _krone_mitte(p, aeste)
        if stufe == 2 and p.get("fern_volumen"):
            fernvolumen(oben, p, [aeste[0]] + [x for x in aeste if x.id in oben_ids], rng, ringe=2, seiten=6)
        elif stufe == 2:
            fernkrone(oben, p, [x for x in aeste if x.id in oben_ids or x.id == 0], rng, mk, anzahl=3)
        elif stufe == 1 and p.get("mittel_volumen"):
            mittelvolumen(oben, p, [aeste[0]] + [x for x in aeste if x.id in oben_ids], rng,
                          stufe_vol=max(0, int(dichte_hint) - 3))
        else:
            laub(oben, p, aeste, stufe, dichte_hint * 0.55, rng, mk, nur=oben_ids | {0})
    # Einpassen wie die intakte Fassung, Kronenhöhe wie intakt
    for n_ in (stumpf, oben):
        d = n_.zusammen()
        if len(d["P"]):
            d["P"] = _abbilden(d["P"], abbildung)
            d["N"] = _normalen_abbilden(d["N"], abbildung)
            if krone:
                _kronenhoehe(d, *krone)
    # Oberteil umlegen: um waagrechte Achse durch den Bruchpunkt
    d = oben.zusammen()
    bp = _abbilden(stamm.an(t_b)[0][None], abbildung)[0]
    w = math.radians(84 + rng.uniform(-3, 3))
    if p["fall_richtung"] is None:
        # Fallrichtung so wählen, dass das liegende Oberteil möglichst flach liegt (keine Äste senkrecht in die Luft)
        Q = _abbilden(np.vstack([aeste[i].pts for i in oben_ids | {0}]), abbildung)
        Q = Q[Q[:, 1] > bp[1]] - bp
        beste = None
        for g in range(0, 360, 15):
            fr_ = math.radians(g)
            fa = np.array([math.cos(fr_), 0.0, -math.sin(fr_)])
            R = _rot(Q, np.cross([0, 1, 0], fa), w)
            h = float(R[:, 1].max() - R[:, 1].min())
            if beste is None or h < beste[0]:
                beste = (h, g)
        fr = math.radians(beste[1])
    else:
        fr = math.radians(p["fall_richtung"])
    fall = np.array([math.cos(fr), 0.0, -math.sin(fr)])
    achse = np.cross([0, 1, 0], fall)
    P = _rot(d["P"] - bp, achse, w) + bp
    N = _rot(d["N"], achse, w)
    # Oberteil seitlich vom Stumpf weg und auf den Boden
    P += fall * 0.35
    lauf = (d["art"] != 1) & (d["art"] != 3)
    ymin = P[lauf, 1].min() if lauf.any() else P[:, 1].min()
    P[:, 1] -= ymin - 0.01
    # Laub und Äste unter dem Boden flachdrücken (liegt auf)
    unten = P[:, 1] < 0.02
    P[unten, 1] = 0.02 + (P[unten, 1] - 0.02) * 0.05
    m = (d["art"] == 1) | (d["art"] == 3)
    P[m, 1] = 0.03 + (P[m, 1] - 0.03).clip(0) * 0.7
    d["P"], d["N"] = P, N
    netz = Netz()
    netz.anhaengen(stumpf)
    netz.anhaengen(oben)
    # Budget: notfalls Laub weiter ausdünnen
    n = netz.dreiecke()
    if n > budget and p["laub"] and dichte_hint > 0.05:
        return baue_zerstoert(p, aeste, stufe, abbildung, krone, budget, dichte_hint * budget / n * 0.95)
    if n > budget:
        kandidaten = sorted([a for a in aeste if a.ordnung >= 2 and _gebaut(p, a, stufe)],
                            key=lambda a: (-a.ordnung, a.laenge()))
        if not kandidaten:
            raise ValueError(f"Zerstört-Fassung {n} > Budget {budget} (Stufe {stufe})")
        for a in kandidaten[:max(1, (n - budget) // 8)]:
            a.ohne_stufen = getattr(a, "ohne_stufen", set()) | {stufe}
        return baue_zerstoert(p, aeste, stufe, abbildung, krone, budget, dichte_hint)
    return netz


def _splitter(netz, p, pe, de, re, rng, H):
    """Ein paar aufragende Holzsplitter an der Bruchkante (Totholz hell, sonst angekohlt)."""
    hell = np.array([0.9, 0.86, 0.78]) if p["rinde"] == "totholz" else np.array([0.5, 0.42, 0.32])
    P, N, U, C, I = [], [], [], [], []
    for k in range(3):
        w = rng.uniform(0, 2 * math.pi)
        q = _senkrecht(de)
        q = _rot(q[None], de, w)[0]
        b = pe + q * re * 0.55
        h = re * rng.uniform(1.2, 2.6)
        t = b + de * h + q * re * 0.15
        s = _norm(np.cross(de, q)) * re * 0.35
        i0 = len(P)
        P += [b - s, b + s, t, b - q * re * 0.25]
        n = _norm(q)
        N += [n, n, n, -n]
        U += [(0.02, 0.02)] * 4
        C += [np.r_[hell, 1.0]] * 4
        I += [(i0, i0 + 1, i0 + 2), (i0 + 1, i0 + 3, i0 + 2), (i0 + 3, i0, i0 + 2)]
    uv0 = U if p["rinde"] == "totholz" else [(0.5, pe[1] / H)] * len(P)
    netz.teil(P, N, uv0, [UV2_RINDE] * len(P), C, I, 2)


def _kappe(netz, p, pe, de, re, rng, H, seiten=8):
    hell = np.array([0.9, 0.86, 0.78]) if p["rinde"] == "totholz" else np.array([0.06, 0.05, 0.045])
    q = _senkrecht(de)
    w = np.cross(de, q)
    th = np.linspace(0, 2 * math.pi, seiten, endpoint=False)
    ring = [pe + (q * math.cos(t) + w * math.sin(t)) * re * 1.02 + de * rng.uniform(-0.6, 0.8) * re for t in th]
    P = ring + [pe + de * re * 0.3]
    I = [(seiten, (j + 1) % seiten, j) for j in range(seiten)]
    uv0 = [(0.02, 0.02)] * len(P) if p["rinde"] == "totholz" else [(0.5, pe[1] / H)] * len(P)
    netz.teil(P, [de] * len(P), uv0, [UV2_RINDE] * len(P), [np.r_[hell, 1.0]] * len(P), I, 2)


# ----------------------------------------------------------------------------
# Texturen (numpy, supersampled) und PNG
# ----------------------------------------------------------------------------
def _srgb_zu_lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _lin_zu_srgb(c):
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


class _Leinwand:
    def __init__(self, n):
        self.n = n
        self.rgb = np.zeros((n, n, 3), np.float32)
        self.a = np.zeros((n, n), np.float32)

    def _bereich(self, x0, y0, x1, y1):
        n = self.n
        x0, y0 = max(0, int(x0) - 2), max(0, int(y0) - 2)
        x1, y1 = min(n, int(x1) + 3), min(n, int(y1) + 3)
        if x1 <= x0 or y1 <= y0:
            return None
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        return (slice(y0, y1), slice(x0, x1)), xx + 0.5, yy + 0.5

    def malen(self, sl, deckung, farbe):
        d = deckung[..., None]
        self.rgb[sl] = self.rgb[sl] * (1 - d) + np.asarray(farbe, np.float32) * d
        self.a[sl] = np.maximum(self.a[sl], deckung)

    def strich(self, p0, p1, w0, w1, farbe, farbe1=None):
        (x0, y0), (x1, y1) = p0, p1
        wm = max(w0, w1)
        b = self._bereich(min(x0, x1) - wm, min(y0, y1) - wm, max(x0, x1) + wm, max(y0, y1) + wm)
        if b is None:
            return
        sl, xx, yy = b
        dx, dy = x1 - x0, y1 - y0
        ll = dx * dx + dy * dy + 1e-9
        t = np.clip(((xx - x0) * dx + (yy - y0) * dy) / ll, 0, 1)
        dist = np.hypot(xx - (x0 + t * dx), yy - (y0 + t * dy))
        w = (w0 + (w1 - w0) * t) / 2
        cov = np.clip(w - dist + 0.5, 0, 1)
        if farbe1 is not None:
            f = np.asarray(farbe, np.float32) * (1 - t[..., None]) + np.asarray(farbe1, np.float32) * t[..., None]
            d = cov[..., None]
            self.rgb[sl] = self.rgb[sl] * (1 - d) + f * d
            self.a[sl] = np.maximum(self.a[sl], cov)
        else:
            self.malen(sl, cov, farbe)

    def blatt(self, basis, winkel, laenge, breite, farbe, rng, zaehne=11, form=0.38):
        """Birkenblatt: dreieckig-eiförmig, zugespitzt, gesägt; Mittelrippe, Seitennerven, Lichtkante."""
        bx, by = basis
        ca, sa = math.cos(winkel), math.sin(winkel)
        ex = [bx + ca * laenge * u - sa * breite * v for (u, v) in ((0, -0.6), (0, 0.6), (1, -0.6), (1, 0.6))]
        ey = [by + sa * laenge * u + ca * breite * v for (u, v) in ((0, -0.6), (0, 0.6), (1, -0.6), (1, 0.6))]
        b = self._bereich(min(ex), min(ey), max(ex), max(ey))
        if b is None:
            return
        sl, xx, yy = b
        lx = ((xx - bx) * ca + (yy - by) * sa) / laenge
        ly = (-(xx - bx) * sa + (yy - by) * ca)
        u = np.clip(lx, 0, 1)
        k = 1.0 / (form * (1 - form) ** ((1 - form) / form)) if form > 0 else 1
        e = (1 - form) / form
        prof = (u * (1 - u) ** e) * k
        prof = np.clip(prof, 0, 1) ** 0.85
        saege = 1 - 0.07 * ((u * zaehne) % 1.0) * (u > 0.08)
        hw = breite / 2 * prof * saege
        dist = hw - np.abs(ly)
        cov = np.clip(dist + 0.5, 0, 1) * (lx >= 0) * (lx <= 1)
        cov *= np.clip(lx * laenge + 0.5, 0, 1)
        if not cov.any():
            return
        f = np.asarray(farbe, np.float32)
        rel = np.abs(ly) / (breite / 2 + 1e-6)
        licht = np.where(ly > 0, 1.08, 0.9)[..., None]
        nerv = (np.abs(((u * 7 - rel * 1.6) % 1.0) - 0.5) < 0.05) * (rel > 0.08) * (rel < 0.8)
        rippe = (np.abs(ly) < max(0.9, breite * 0.025)) & (u < 0.9)
        rand = np.clip(1 - dist / 2.5, 0, 1)
        c = f * licht * (1 + 0.1 * (1 - u))[..., None]
        c = c * (1 - 0.18 * rand[..., None])
        c = np.where(nerv[..., None], c * 1.06, c)
        c = np.where(rippe[..., None], np.minimum(c * 1.18, 1), c)
        d = cov[..., None]
        self.rgb[sl] = self.rgb[sl] * (1 - d) + c * d
        self.a[sl] = np.maximum(self.a[sl], cov)

    def fertig(self, n_aus, ausgleich=1.0):
        """Herunterrechnen (Mittel), Farbe nach sRGB. ausgleich: Faktor in linearem Licht (Vertexfarbe 0,5 → 2)."""
        f = self.n // n_aus
        a = self.a.reshape(n_aus, f, n_aus, f).mean((1, 3))
        rgb = (self.rgb * self.a[..., None]).reshape(n_aus, f, n_aus, f, 3).mean((1, 3))
        rgb = rgb / np.maximum(a[..., None], 1e-6)
        # Ränder ausbluten (Farbe unter transparenten Pixeln = Nachbarfarbe, sonst dunkle Säume bei Mipmaps)
        rgb = _ausbluten(rgb, a)
        lin = _srgb_zu_lin(rgb) * ausgleich
        out = np.zeros((n_aus, n_aus, 4), np.uint8)
        out[..., :3] = np.round(_lin_zu_srgb(lin) * 255)
        out[..., 3] = np.round(np.clip(a, 0, 1) * 255)
        return out


def _ausbluten(rgb, a, schritte=8):
    rgb = rgb.copy()
    m = a > 0.02
    for _ in range(schritte):
        if m.all():
            break
        acc = np.zeros_like(rgb)
        cnt = np.zeros(a.shape, np.float32)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            r = np.roll(np.roll(rgb, dy, 0), dx, 1)
            mm = np.roll(np.roll(m, dy, 0), dx, 1)
            acc += r * mm[..., None]
            cnt += mm
        neu = (~m) & (cnt > 0)
        rgb[neu] = acc[neu] / cnt[neu][..., None]
        m = m | neu
    mittel = rgb[m].mean(0) if m.any() else np.array([0.2, 0.3, 0.1])
    rgb[~m] = mittel
    return rgb


def _zweig_birke(lw, rng, x0, y0, x1, y1, n_blatt, gr, farben, dicke):
    """Ein Birkenzweig von (x0,y0) nach (x1,y1) mit wechselständigen Blättern."""
    pts = []
    k = 12
    bog = rng.uniform(-0.08, 0.08)
    for i in range(k + 1):
        t = i / k
        x = x0 + (x1 - x0) * t + bog * math.sin(math.pi * t) * (y0 - y1)
        y = y0 + (y1 - y0) * t
        pts.append((x, y))
    holz = _srgb_zu_lin(np.array([0.36, 0.24, 0.18]))
    holz = _lin_zu_srgb(holz)
    blaetter = []
    for i in range(n_blatt):
        t = 0.12 + 0.86 * (i + rng.uniform(0.0, 0.6)) / n_blatt
        j = min(int(t * k), k - 1)
        u = t * k - j
        px = pts[j][0] * (1 - u) + pts[j + 1][0] * u
        py = pts[j][1] * (1 - u) + pts[j + 1][1] * u
        rich = math.atan2(pts[j + 1][1] - pts[j][1], pts[j + 1][0] - pts[j][0])
        seite = 1 if i % 2 == 0 else -1
        w = rich + seite * rng.uniform(0.5, 1.15)
        L = gr * rng.uniform(0.8, 1.15) * (0.75 + 0.25 * (1 - abs(t - 0.6)))
        stiel = L * 0.28
        sx, sy = px + math.cos(w) * stiel, py + math.sin(w) * stiel
        n_ = lw.n
        tx_, ty_ = sx + math.cos(w) * L, sy + math.sin(w) * L
        if not (0.015 * n_ < tx_ < 0.985 * n_ and 0.015 * n_ < ty_ < 0.985 * n_):
            continue
        f = farben[rng.integers(len(farben))] * rng.uniform(0.88, 1.12)
        blaetter.append((rng.random(), (px, py), (sx, sy), w + rng.uniform(-0.25, 0.25), L, f))
    # Zweig zuerst, dann Blätter (hinten → vorn zufällig)
    for i in range(k):
        t = i / k
        lw.strich(pts[i], pts[i + 1], dicke * (1 - 0.6 * t), dicke * (1 - 0.6 * (t + 1 / k)), holz)
    for (_, (px, py), (sx, sy), w, L, f) in sorted(blaetter, key=lambda b: b[0]):
        lw.strich((px, py), (sx, sy), dicke * 0.35, dicke * 0.25, holz * 0.9 + f * 0.1)
        lw.blatt((sx, sy), w, L, L * rng.uniform(0.62, 0.74), np.clip(f, 0, 1), rng)


def _zweig_nadel(lw, rng, x0, y0, x1, y1, nadel_l, farben, dicke, dichte=1.0):
    """Kiefernzweig mit Nadelpaaren (Flaschenbürste von der Seite), Endbüschel an der Spitze."""
    holz = np.array([0.55, 0.36, 0.22])
    lw.strich((x0, y0), (x1, y1), dicke, dicke * 0.5, holz)
    L = math.hypot(x1 - x0, y1 - y0)
    rich = math.atan2(y1 - y0, x1 - x0)
    n = int(L / (nadel_l * 0.06) * dichte)
    nadeln = []
    for i in range(n):
        t = 0.18 + 0.82 * rng.random() ** 0.8
        px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        seite = rng.choice((-1, 1))
        w = rich + seite * rng.uniform(0.35, 1.05) * (1.1 - 0.4 * t)
        l = nadel_l * rng.uniform(0.7, 1.15) * (0.75 + 0.35 * t)
        nadeln.append((rng.random(), px, py, w, l))
    # Endbüschel
    for i in range(int(26 * dichte)):
        w = rich + rng.normal(0, 0.55)
        l = nadel_l * rng.uniform(0.6, 1.0)
        nadeln.append((rng.random(), x1, y1, w, l))
    for (_, px, py, w, l) in sorted(nadeln):
        f = farben[rng.integers(len(farben))] * rng.uniform(0.8, 1.15)
        spitze = np.clip(f * 1.25, 0, 1)
        for dw in (-0.07, 0.07):          # Nadelpaar
            ex, ey = px + math.cos(w + dw) * l, py + math.sin(w + dw) * l
            lw.strich((px, py), (ex, ey), dicke * 0.42, dicke * 0.2, np.clip(f, 0, 1), spitze)


def volumen_textur(art: str = "birke", n: int = 8, ausgleich: float = 2.0):
    """Kleine Textur für die Fernstufe mit Kronenvolumen (Sampler MIRRORED_REPEAT): UV2 (−2, −2) landet auf der Ecke
    (0, 0) = deckend weiß (Rinde zeigt COLOR_0), UV2 (−1, −1) auf der Ecke (1, 1) = deckende Laubfarbe, im linearen
    Licht für die Vertexfarbe 0,5 ausgeglichen. So sieht das Volumen außerhalb des Spiels grün aus, die Kodierung
    bleibt unverändert."""
    farbe = {"birke": (104, 150, 50), "kiefer": (50, 80, 48)}.get(art, (90, 130, 50))
    lin = np.clip(_srgb_zu_lin(np.array(farbe) / 255) * ausgleich, 0, 1)
    out = np.zeros((n, n, 4), np.uint8)
    out[..., :3] = np.round(_lin_zu_srgb(lin) * 255)
    out[..., 3] = 255
    out[:n // 2, :n // 2] = 255
    return out


def blattmaske(art: str, n: int = 1024, stufe: int = 0, seed: int = 4, ausgleich: float = 2.0, ss: int = 2,
               haengend: bool = False):
    """RGBA-Blattmaske (uint8). stufe 0: ein Zweig je Karte; stufe ≥ 1: dichter Büschel für große Karten.
    ausgleich: Farbe wird für die neutrale Vertexfarbe 0,5 im linearen Licht verdoppelt (Vorschau = Zielfarbe).
    Das Eckpixel (0,0) ist deckend weiß (Rinde mit UV2 = (−2, −2) und CLAMP_TO_EDGE)."""
    rng = np.random.default_rng(seed)
    N = n * ss
    lw = _Leinwand(N)
    if art == "birke":
        farben = [np.array(c) / 255 for c in ((96, 146, 44), (118, 165, 52), (86, 132, 40), (132, 174, 64),
                                              (104, 152, 58), (78, 124, 38))]
        if stufe == 0:
            # Hängezweig: Hauptzweig unten Mitte → oben, wechselständige Seitenzweiglein, viele kleine Blätter
            _zweig_birke(lw, rng, N * 0.5, N * 0.995, N * 0.5, N * 0.04, 12, N * 0.1, farben, N * 0.009)
            for i, (t, s_) in enumerate(((0.3, -1), (0.42, 1), (0.55, -1), (0.66, 1), (0.78, -1))):
                y0 = N * (0.995 - 0.95 * t)
                L = N * (0.42 - 0.22 * t)
                w = -math.pi / 2 + s_ * rng.uniform(0.45, 0.75)
                _zweig_birke(lw, rng, N * 0.5, y0, N * 0.5 + math.cos(w) * L, y0 + math.sin(w) * L, 6,
                             N * 0.085, farben, N * 0.005)
        elif haengend:
            # Vorhang für große Karten: viele lange Zweige hängen schmal gefächert von der Kartenbasis herab
            for i in range(13):
                x0 = N * (0.5 + rng.uniform(-0.2, 0.2))
                y0 = N * rng.uniform(0.86, 0.985)
                w = -math.pi / 2 + (x0 / N - 0.5) * 0.9 + rng.uniform(-0.18, 0.18)
                L = N * rng.uniform(0.5, 0.9)
                _zweig_birke(lw, rng, x0, y0, x0 + math.cos(w) * L, max(N * 0.04, y0 + math.sin(w) * L), 10,
                             N * 0.07, farben, N * 0.004)
        else:
            for i in range(11):
                w = -math.pi / 2 + rng.uniform(-1.0, 1.0)
                L = N * rng.uniform(0.3, 0.48)
                x0, y0 = N * 0.5 + rng.uniform(-0.08, 0.08) * N, N * rng.uniform(0.55, 0.97)
                _zweig_birke(lw, rng, x0, y0, x0 + math.cos(w) * L, max(N * 0.05, y0 + math.sin(w) * L), 9,
                             N * 0.075, farben, N * 0.005)
    elif art == "kiefer":
        farben = [np.array(c) / 255 for c in ((44, 74, 44), (56, 88, 50), (38, 64, 42), (66, 96, 56),
                                              (50, 80, 54))]
        if stufe == 0:
            _zweig_nadel(lw, rng, N * 0.5, N * 0.995, N * 0.5, N * 0.16, N * 0.13, farben, N * 0.009, 1.6)
            for (t, s_) in ((0.3, -1), (0.38, 1), (0.52, -1), (0.6, 1)):
                y0 = N * (0.995 - 0.83 * t)
                L = N * (0.42 - 0.25 * t)
                w = -math.pi / 2 + s_ * rng.uniform(0.6, 0.85)
                _zweig_nadel(lw, rng, N * 0.5, y0, N * 0.5 + math.cos(w) * L, y0 + math.sin(w) * L, N * 0.1,
                             farben, N * 0.0075, 1.3)
        else:
            for i in range(9):
                w = -math.pi / 2 + (i - 4) * 0.27 + rng.uniform(-0.1, 0.1)
                L = N * rng.uniform(0.36, 0.48)
                x0, y0 = N * 0.5, N * 0.95
                _zweig_nadel(lw, rng, x0, y0, x0 + math.cos(w) * L, y0 + math.sin(w) * L, N * 0.1, farben,
                             N * 0.0075, 1.2)
    else:
        raise ValueError(f"keine Blattmaske für {art}")
    out = lw.fertig(n, ausgleich)
    out[:4, :4] = 255
    return out


def rindentextur(n: int = 512, seed: int = 2):
    """Kachelbare Totholz-Rinde: Graustufe (Längsrisse, Platten) und Normalenkarte (RGBA uint8, RGB uint8).
    Die Ecke (0..3 %, 0..3 %) ist glatt hell (Bruchflächen zeigen dorthin)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:n, 0:n] / n
    h = np.zeros((n, n))
    # Längsrisse: in u periodisch, in v langsam wandernd
    for k, amp in ((6, 1.0), (11, 0.6), (23, 0.3)):
        ph = rng.uniform(0, 6.28, 3)
        wob = 0.08 * np.sin(2 * math.pi * (yy * 2 + ph[0])) + 0.04 * np.sin(2 * math.pi * (yy * 5 + ph[1]))
        h += amp * np.abs(np.sin(math.pi * k * (xx + wob / k * 3) + ph[2])) ** 0.6
    # Querbrüche der Platten
    for k in (3, 7):
        ph = rng.uniform(0, 6.28)
        h -= 0.25 * (np.abs(np.sin(math.pi * k * yy + np.sin(2 * math.pi * xx * 4 + ph) * 0.6)) < 0.08)
    h += 0.15 * rng.standard_normal((n, n)).cumsum(0).cumsum(1) * 0  # (Platzhalter, absichtlich aus)
    h = (h - h.min()) / (h.max() - h.min())
    grau = 0.45 + 0.55 * h ** 0.8
    c = int(n * 0.03) + 1
    grau[:c, :c] = 1.0
    h2 = h.copy()
    h2[:c, :c] = h.mean()
    gx = (np.roll(h2, -1, 1) - np.roll(h2, 1, 1)) * n / 2 * 0.004
    gy = (np.roll(h2, -1, 0) - np.roll(h2, 1, 0)) * n / 2 * 0.004
    nn = _norm(np.dstack([-gx * 3, gy * 3, np.ones_like(gx)]))
    farbe = np.zeros((n, n, 3), np.uint8)
    farbe[...] = np.round(_lin_zu_srgb(grau)[..., None] * 255)
    nk = np.round((nn * 0.5 + 0.5) * 255).astype(np.uint8)
    return farbe, nk


def png(bild: np.ndarray) -> bytes:
    bild = np.ascontiguousarray(bild, np.uint8)
    h, w = bild.shape[:2]
    kan = 1 if bild.ndim == 2 else bild.shape[2]
    typ = {1: 0, 3: 2, 4: 6}[kan]
    roh = np.zeros((h, 1 + w * kan), np.uint8)
    roh[:, 1:] = bild.reshape(h, w * kan)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, typ, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(roh.tobytes(), 9)) + chunk(b"IEND", b""))


# ----------------------------------------------------------------------------
# GLB schreiben
# ----------------------------------------------------------------------------
def glb_schreiben(pfad, knoten, material, bilder=None, asset_extras=None):
    """knoten: Liste {name, netz (dict aus Netz.zusammen), extras, sichtbar}. material: glTF-Material (dict, ohne
    Texturindizes: 'textur' = {'basis': i, 'normal': i, 'texcoord': n}). bilder: Liste PNG-Bytes."""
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

    meshes, nodes = [], []
    for k in knoten:
        d = k["netz"]
        attr = {"POSITION": acc(d["P"], "VEC3", minmax=True), "NORMAL": acc(_norm(d["N"]), "VEC3"),
                "TEXCOORD_0": acc(d["uv0"], "VEC2"), "TEXCOORD_1": acc(d["uv1"], "VEC2"),
                "COLOR_0": acc(np.clip(d["C"], 0, 1), "VEC4")}
        idx = acc(d["I"].reshape(-1), "SCALAR", ziel=34963)
        meshes.append({"name": k["name"], "primitives": [{"attributes": attr, "indices": idx, "material": 0,
                                                          "mode": 4}]})
        n = {"name": k["name"], "mesh": len(meshes) - 1, "extras": k.get("extras", {})}
        if not k.get("sichtbar", True):
            n["extensions"] = {"KHR_node_visibility": {"visible": False}}
        nodes.append(n)
    gltf = {"asset": {"version": "2.0", "generator": "Knet-O-MatI bausteine_baum"},
            "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes}
    if asset_extras:
        gltf["asset"]["extras"] = asset_extras
    if any("extensions" in n for n in nodes):
        gltf["extensionsUsed"] = ["KHR_node_visibility"]
    mat = {k: v for k, v in material.items() if k != "textur"}
    tex = material.get("textur") or {}
    if bilder:
        imgs = [{"bufferView": view(b), "mimeType": "image/png"} for b in bilder]
        gltf["images"] = imgs
        gltf["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": tex.get("wrap", 33071),
                             "wrapT": tex.get("wrap", 33071)}]
        gltf["textures"] = [{"sampler": 0, "source": i} for i in range(len(imgs))]
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        if "basis" in tex:
            pbr["baseColorTexture"] = {"index": tex["basis"], "texCoord": tex.get("texcoord", 0)}
        if "normal" in tex:
            mat["normalTexture"] = {"index": tex["normal"], "texCoord": tex.get("texcoord", 0), "scale": 1.0}
    gltf["materials"] = [mat]
    gltf["bufferViews"] = views
    gltf["accessors"] = accs
    while len(buf) % 4:
        buf.append(0)
    gltf["buffers"] = [{"byteLength": len(buf)}]
    js = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode()
    js += b" " * (-len(js) % 4)
    ges = 12 + 8 + len(js) + 8 + len(buf)
    with open(pfad, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, ges))
        f.write(struct.pack("<I4s", len(js), b"JSON") + js)
        f.write(struct.pack("<I4s", len(buf), b"BIN\x00") + bytes(buf))


def material_fuer(p, mit_maske=True):
    if p["material"] == "DeadWood":
        return {"name": "DeadWood", "pbrMetallicRoughness": {"baseColorFactor": [0.40, 0.32, 0.22, 1.0],
                                                             "metallicFactor": 0.0, "roughnessFactor": 0.95},
                "textur": {"basis": 0, "normal": 1, "texcoord": 0, "wrap": 10497}}
    m = {"name": p["material"], "pbrMetallicRoughness": {"baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                                                         "metallicFactor": 0.0, "roughnessFactor": 0.9},
         "doubleSided": True}
    if mit_maske:
        m["alphaMode"] = "MASK"
        m["alphaCutoff"] = ALPHA_CUTOFF
        m["textur"] = {"basis": 0, "texcoord": 1, "wrap": 33071}
    return m


# ----------------------------------------------------------------------------
# Lieferung: alle Dateien eines Baums
# ----------------------------------------------------------------------------
DATEIEN = {(1.0, 0): "modell.glb", (1.0, 1): "modell_lod1.glb", (1.0, 2): "modell_lod2.glb",
           (0.65, 0): "modell_jung.glb", (0.65, 1): "modell_jung_lod1.glb", (0.65, 2): "modell_jung_lod2.glb"}


def liefern(art, ordner, ueberschreiben=None, name=None, texturen=True, log=print):
    """Baut Standard und Jungform in drei Stufen, je mit Zerstört-Knoten, und schreibt die GLBs.
    Gibt eine Kennzahlen-Übersicht zurück (auch als baum_info.json)."""
    os.makedirs(ordner, exist_ok=True)
    name = name or art
    p0 = parameter(art, ueberschreiben)
    bilder = {}
    if texturen:
        if p0["material"] == "DeadWood":
            farbe, nk = rindentextur(512)
            bilder = {s: [png(farbe), png(nk)] for s in (0, 1, 2)}
            with open(os.path.join(ordner, "rinde.png"), "wb") as f:
                f.write(png(farbe))
            with open(os.path.join(ordner, "rinde_normal.png"), "wb") as f:
                f.write(png(nk))
        elif p0["blattmaske_im_glb"]:
            for s, n in ((0, 1024), (1, 512), (2, 512)):
                if (s == 2 and p0.get("fern_volumen")) or (s == 1 and p0.get("mittel_volumen")):
                    m = volumen_textur(art)
                elif s >= 1 and p0.get("haengezweige"):
                    m = blattmaske(art, n, stufe=s, haengend=True)
                else:
                    m = blattmaske(art, n, stufe=s)
                bilder[s] = [png(m)]
                with open(os.path.join(ordner, f"blattmaske{'' if s == 0 else '_lod' + str(s)}_vorschau.png"),
                          "wb") as f:
                    f.write(png(m))
            # Maske in echten Farben (ohne Ausgleich für Vertexfarbe 0,5) separat zum Vergleich
            with open(os.path.join(ordner, "blattmaske.png"), "wb") as f:
                f.write(png(blattmaske(art, 1024, stufe=0, ausgleich=1.0)))
    uebersicht = {"art": art, "name": name, "dateien": {}}
    for g in p0["groessen"]:
        jung = g != 1.0
        for stufe in (0, 1, 2):
            netz, info, p, aeste, (abb, krone) = baue(art, ueberschreiben, stufe, jung)
            d = netz.zusammen()
            knoten = [{"name": name, "netz": d, "sichtbar": True,
                       "extras": {"zerstoert": False, "zustand": "intakt",
                                  "knetomati": {"zustand": "intakt", "sichtbar": True,
                                                "groesse_faktor": g, "stufe": stufe,
                                                "budget_dreiecke": info["budget"]}}}]
            ze = None
            if p["zerstoert"]:
                bz = (p["budget_zerstoert"] or p["budget"])[stufe]
                zn = baue_zerstoert(p, aeste, stufe, abb, krone, bz, info["dichte"] if stufe < 2 else 1.0)
                dz = zn.zusammen()
                ze = zn.dreiecke()
                knoten.append({"name": name + "_zerstoert", "netz": dz, "sichtbar": False,
                               "extras": {"zerstoert": True, "zustand": p["zerstoert_zustand"],
                                          "knetomati": {"zustand": "zerstoert", "sichtbar": False,
                                                        "groesse_faktor": g, "stufe": stufe,
                                                        "budget_dreiecke": bz}}})
            datei = DATEIEN[(1.0 if not jung else 0.65, stufe)]
            ax = {"knetomati": {"modell": name, "baustein": "bausteine_baum", "art": art,
                                "zustaende": ["intakt", "zerstoert"],
                                "kodierung": "UV2: Rinde (-2,-2), Blattkarte 0..1; UV.y Laub = Kronenhöhe; "
                                             "COLOR_0.a Laub = Zufallswert je Karte; Rinde COLOR_0 = Rindenfarbe",
                                "hinweis": "Zerstört-Fassung ist der Knoten <modell>_zerstoert (ausgeblendet)."}}
            mat = material_fuer(p, bool(bilder))
            vol = (stufe == 2 and p.get("fern_volumen")) or (stufe == 1 and p.get("mittel_volumen"))
            if vol and "textur" in mat and p["material"] != "DeadWood":
                mat["textur"]["wrap"] = 33648          # MIRRORED_REPEAT: UV2 (−1, −1) → Laubecke der Textur
                ax["knetomati"]["fernstufe" if stufe == 2 else "mittelstufe"] = "Kronenvolumen, UV2 (-1,-1)"
            glb_schreiben(os.path.join(ordner, datei), knoten, mat, bilder.get(stufe), ax)
            mn, mx = d["P"].min(0), d["P"].max(0)
            e = {"stufe": stufe, "groesse": g, "intakt": info["dreiecke"], "zerstoert": ze, "budget": info["budget"],
                 "masse_bth": [round(float(mx[0] - mn[0]), 3), round(float(mx[2] - mn[2]), 3),
                               round(float(mx[1] - mn[1]), 3)],
                 "min": [round(float(v), 4) for v in mn], "max": [round(float(v), 4) for v in mx],
                 "karten": int((d["art"] == 1).sum() // 4), "krone_y": krone}
            if ze is not None:
                zmn, zmx = dz["P"].min(0), dz["P"].max(0)
                e["masse_bth_zerstoert"] = [round(float(zmx[0] - zmn[0]), 3), round(float(zmx[2] - zmn[2]), 3),
                                            round(float(zmx[1] - zmn[1]), 3)]
            uebersicht["dateien"][datei] = e
            log(f"{datei}: intakt {info['dreiecke']}/{info['budget']}, zerstört {ze}, Maße {e['masse_bth']}")
    with open(os.path.join(ordner, "baum_info.json"), "w") as f:
        json.dump(uebersicht, f, indent=1, ensure_ascii=False)
    return uebersicht


def main(argv=None):
    a = list(argv if argv is not None else (sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv
                                            else sys.argv[1:]))
    if len(a) < 2:
        print(__doc__)
        return 2
    par = {}
    if len(a) > 2:
        par = json.load(open(a[2])) if os.path.isfile(a[2]) else json.loads(a[2])
    name = par.pop("name", None)
    liefern(a[0], a[1], par, name=name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
